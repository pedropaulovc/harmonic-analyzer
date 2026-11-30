"""Observation-only seat provenance, failure forensics, and seat teardown.

Recipe-inert (listed in ``_buildgraph.RECIPE_INERT_MODULES`` and enforced by
``check:inert`` in ``test_recipe_inert.py``): edits here do not re-key any part,
assembly, or drawing because nothing here can alter a saved artefact. Tracked
code reaches this module only through pinned call sites, and the only COM
mutators allowed are failure exports (``SaveAs3`` copies, ``SaveBMP`` without
moving the camera) and teardown's ``SetCurrentWorkingDirectory``.

Everything here is best-effort so forensics cannot mask a geometry failure. The
only non-capture raise is :func:`await_seat_startup`, which aborts before any
document opens when a seat stays not-ready for the full timeout.
"""

from __future__ import annotations

import contextlib
import ctypes
from ctypes import wintypes
import json
import math
import os
import re
import shutil
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

import _com
import _paths
import _preferences
import _rebuild
import _session
import _sketch_closure
import _telemetry
import _watchdog

# Forensic artefacts of a failed COM step (document copy, seat BMP, optional
# drawing PNG, capture.json), stored per failure label and timestamp so retries
# cannot overwrite earlier evidence (see :func:`capture_com_failure`).
OUT_FAILURES = Path(__file__).resolve().parents[1] / "out" / "reports" / "failures"


def _normal_path(path: str | Path) -> Path:
    """``path`` comparable to another Windows path (case-folded, links resolved)."""

    return Path(os.path.normcase(os.path.realpath(path)))


def _seat_park_directory() -> Path:
    """Return an existing directory outside this checkout and ``FARM_WORK_ROOT``.

    ``tempfile.gettempdir()`` falls back to the process cwd when temp env vars
    are unusable, which under the farm worker is the workspace being torn down.
    Every candidate is checked against both the current checkout and sibling
    checkouts under ``FARM_WORK_ROOT``, falling back to the drive root.
    """

    checkout = _normal_path(_paths.CAD_ROOT.parent)
    disposable = [checkout]
    work_root = os.environ.get("FARM_WORK_ROOT")
    if work_root:
        disposable.append(_normal_path(work_root))
    windows = os.environ.get("SystemRoot") or os.environ.get("windir")
    candidates = [Path(tempfile.gettempdir())]
    if windows:
        candidates.append(Path(windows) / "Temp")
    candidates.append(Path(_normal_path(_paths.CAD_ROOT).anchor))
    for candidate in candidates:
        if not candidate.is_dir():
            continue
        resolved = _normal_path(candidate)
        if any(root == resolved or root in resolved.parents for root in disposable):
            continue
        return candidate
    raise RuntimeError(
        f"no seat working directory outside {disposable}: tried {candidates}"
    )


def release_seat_working_directory(sw: Any) -> str | None:
    """Park the seat's cwd outside disposable workspaces and return it.

    SolidWorks tracks the directory of opened/saved documents as its process
    cwd; closing documents does not release that lock, causing Windows
    ``WinError 32`` during farm workspace cleanup (observed 2026-09-18 on
    swmaker000006). Runs unconditionally at teardown so a seat left in a
    sibling checkout from an earlier crashed leaf is also released.

    Accepts raw ``ISldWorks`` (``adapter.swApp`` or ``package_native`` comtypes
    pointer). Returns the new directory, ``None`` if already parked, or raises
    if the seat refuses to move.
    """

    target = _seat_park_directory()
    before = sw.GetCurrentWorkingDirectory()
    if type(before) is not str or not before:
        raise RuntimeError(f"seat working directory unreadable: {before!r}")
    if _normal_path(before) == _normal_path(target):
        return None
    if sw.SetCurrentWorkingDirectory(str(target)) is not True:
        raise RuntimeError(f"seat refused working directory {target}")
    # Verify via readback. Reject empty strings before normalizing because
    # os.path.realpath("") resolves to our own process cwd.
    after = sw.GetCurrentWorkingDirectory()
    if type(after) is not str or not after:
        raise RuntimeError(f"seat working directory unreadable after move: {after!r}")
    if _normal_path(after) != _normal_path(target):
        raise RuntimeError(f"seat working directory did not move: {after!r}")
    return after


# Seat provenance and best-effort COM failure forensics.
# Captures which sldworks.exe ran a leaf, its age, and its authoring state
# (added after the 2026-09-17 swmaker000005@5 logo ring extrude failure).
# Every probe here is best-effort so forensics cannot mask a geometry failure.

# ``PROCESS_QUERY_LIMITED_INFORMATION``: enough for the start time, memory and
# session of a process this one did not create, and granted where the full
# ``PROCESS_QUERY_INFORMATION`` right is not.
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
# FILETIME counts 100 ns ticks from 1601-01-01; Unix time runs from 1970-01-01.
_FILETIME_UNIX_EPOCH_TICKS = 116_444_736_000_000_000


class _MemoryCounters(ctypes.Structure):
    """``PROCESS_MEMORY_COUNTERS_EX``.

    ``PrivateUsage`` is the process's commit charge (Task Manager's "Commit
    size"), ``WorkingSetSize`` its resident set. A seat that has been up for
    hours across dozens of leaves carries a very different footprint from one
    that just started, which is exactly the axis a "only fails on warm seats"
    hypothesis needs.
    """

    _fields_ = (
        ("cb", ctypes.c_uint32),
        ("PageFaultCount", ctypes.c_uint32),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    )


@contextlib.contextmanager
def _process_handle(pid: int):
    """Open ``pid`` for limited query; yields ``None`` when it cannot be opened."""
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    try:
        yield handle or None
    finally:
        if handle:
            kernel32.CloseHandle(handle)


def _process_started_at(pid: int) -> float | None:
    """Unix timestamp of ``pid``'s creation (``GetProcessTimes``)."""
    created = ctypes.c_uint64()
    exited = ctypes.c_uint64()
    kernel = ctypes.c_uint64()
    user = ctypes.c_uint64()
    with _process_handle(pid) as handle:
        if handle is None:
            return None
        if not ctypes.windll.kernel32.GetProcessTimes(
            handle,
            ctypes.byref(created),
            ctypes.byref(exited),
            ctypes.byref(kernel),
            ctypes.byref(user),
        ):
            return None
    return (created.value - _FILETIME_UNIX_EPOCH_TICKS) / 1e7


def _process_memory(pid: int) -> tuple[int | None, int | None]:
    """``(commit charge, working set)`` bytes of ``pid``, or ``(None, None)``."""
    counters = _MemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    with _process_handle(pid) as handle:
        if handle is None:
            return None, None
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(counters), counters.cb
        ):
            return None, None
    return int(counters.PrivateUsage), int(counters.WorkingSetSize)


def _process_session_id(pid: int) -> int | None:
    """Windows session of ``pid``: 0 is a service-launched seat with no
    interactive desktop, 1+ an RDP/console login. A seat started from a signed-in
    session behaves differently from one a scheduled task launched, so the
    session id is part of "which seat was this"."""
    session = ctypes.c_uint32()
    if not ctypes.windll.kernel32.ProcessIdToSessionId(
        int(pid), ctypes.byref(session)
    ):
        return None
    return int(session.value)


def _sldworks_pids() -> set[int]:
    """Pids of every running ``sldworks.exe`` (the lifecycle library's scan)."""
    import solidworks_mcp.adapters.sw_recovery

    return set(solidworks_mcp.adapters.sw_recovery.pids_of_image("sldworks.exe"))


# Seats running before connect, distinguishing attached vs. newly started seats.
# None means the pre-connect scan did not run (recorded as "unknown").
_seat_pids_at_start: frozenset[int] | None = None
_seat_identity: dict[str, Any] = {}


def note_seats_before_connect() -> None:
    """Sample running SolidWorks PIDs before connecting."""
    global _seat_pids_at_start
    try:
        _seat_pids_at_start = frozenset(_sldworks_pids())
    except Exception as exc:  # noqa: BLE001 - provenance is never fatal
        _telemetry.debug(f"pre-connect seat scan unavailable: {exc}")
        _seat_pids_at_start = None


def _seat_identity_of(adapter: Any) -> dict[str, Any]:
    """Immutable facts about the seat this adapter drives (pid, origin, start)."""
    sw = getattr(adapter, "swApp", None)
    ident: dict[str, Any] = {}
    pid = (
        adapter._attempt(lambda: int(sw.GetProcessID()), default=None)
        if sw is not None
        else None
    )
    if pid is None:
        # No ``ISldWorks.GetProcessID`` answer: one running seat is unambiguous,
        # several are not, and a wrong pid is worse than no pid.
        running = sorted(_sldworks_pids())
        pid = running[0] if len(running) == 1 else None
        ident["seat_pid_source"] = "image-scan" if pid is not None else "unresolved"
    else:
        ident["seat_pid_source"] = "GetProcessID"
    if pid is None:
        return ident
    ident["seat_pid"] = pid
    if _seat_pids_at_start is None:
        ident["seat_origin"] = "unknown"
    elif pid in _seat_pids_at_start:
        ident["seat_origin"] = "attached"
    else:
        ident["seat_origin"] = "started-by-build"
    started = _process_started_at(pid)
    if started is not None:
        ident["seat_started_epoch_s"] = round(started, 3)
        ident["seat_started_at"] = datetime.fromtimestamp(started, UTC).isoformat(
            timespec="seconds"
        )
    session = _process_session_id(pid)
    if session is not None:
        ident["seat_session_id"] = session
    revision = adapter._attempt(lambda: str(sw.RevisionNumber()), default=None)
    if revision:
        ident["seat_revision"] = revision
    commit, working_set = _process_memory(pid)
    if commit is not None:
        ident["seat_commit_bytes_at_start"] = commit
    if working_set is not None:
        ident["seat_working_set_bytes_at_start"] = working_set
    return ident


def _seat_working_directory(adapter: Any) -> dict[str, Any]:
    """Re-read the seat's current working directory.

    SolidWorks moves its process cwd as documents open/save; a seat parked
    inside a farm workspace blocks ``os.rmdir`` with a sharing violation during
    source-root eviction.
    """
    sw = getattr(adapter, "swApp", None)
    if sw is None:
        return {}
    value = adapter._attempt(
        lambda: _com._read_member(sw, "GetCurrentWorkingDirectory"), default=None
    )
    return {"seat_working_directory": str(value)} if value else {}


def _seat_liveness(pid: Any, started: Any) -> dict[str, Any]:
    """Current seat uptime and memory counters, re-read on each call."""
    live: dict[str, Any] = {}
    if not isinstance(pid, int):
        return live
    if isinstance(started, (int, float)):
        live["seat_uptime_s"] = round(time.time() - float(started), 1)
    commit, working_set = _process_memory(pid)
    if commit is not None:
        live["seat_commit_bytes"] = commit
    if working_set is not None:
        live["seat_working_set_bytes"] = working_set
    return live


def seat_provenance(adapter: Any) -> dict[str, Any]:
    """Flat ``seat_*`` attributes identifying the SolidWorks process and its liveness.

    Immutable fields (PID, start time, revision) are cached once per process;
    uptime, memory, working directory, and WTS session state are re-read per call.
    """
    global _seat_identity
    if not _seat_identity:
        try:
            _seat_identity = _seat_identity_of(adapter)
        except Exception as exc:  # noqa: BLE001 - provenance is never fatal
            _seat_identity = {"seat_provenance_error": f"{type(exc).__name__}: {exc}"}
    prov = dict(_seat_identity)
    try:
        prov.update(
            _seat_liveness(prov.get("seat_pid"), prov.get("seat_started_epoch_s"))
        )
        prov.update(_seat_working_directory(adapter))
    except Exception as exc:  # noqa: BLE001 - provenance is never fatal
        prov["seat_liveness_error"] = f"{type(exc).__name__}: {exc}"
    # Re-read per call: an interactive session can disconnect after seat startup.
    # Keep the raw WTS state, including session 0's noninteractive service state.
    session = prov.get("seat_session_id")
    if isinstance(session, int):
        try:
            state = _session_connect_state(session)
        except Exception as exc:  # noqa: BLE001 - provenance is never fatal
            state = f"unreadable ({type(exc).__name__}: {exc})"
        if state:
            prov["seat_session_state"] = state
    return prov


def record_seat_provenance(adapter: Any) -> dict[str, Any]:
    """Resolve seat provenance, wait for :func:`await_seat_startup`, and publish both.

    Called right after ``connect`` before any document opens. Publishes to the
    ``seat.provenance`` span event, an INFO log line (for tasks without a phase
    span), and the watchdog so crash/timeout aborts name the seat.
    """
    prov = seat_provenance(adapter)
    # Register seat with the watchdog before awaiting startup so startup aborts name it.
    _watchdog.set_seat_provenance(prov)
    try:
        await_seat_startup(adapter, prov)
    finally:
        # Published on exit 89 too, so a seat that never finished starting is
        # still named with its startup record.
        if _seat_startup.get("seat_startup") == "ready_after_wait":
            # The seat aged while we waited; the published uptime is the one at
            # which the build actually starts.
            with contextlib.suppress(Exception):
                prov.update(
                    _seat_liveness(prov.get("seat_pid"), prov.get("seat_started_epoch_s"))
                )
        prov.update(_seat_startup)
        _watchdog.set_seat_provenance(prov)
        _telemetry.event("seat.provenance", **prov)
        # Best-effort: a log handler that raises here would replace a pending
        # SeatNotReady with an ordinary exception (exit 1, never retried).
        with contextlib.suppress(Exception):
            _telemetry.info(
                "seat "
                + " ".join(
                    f"{key.removeprefix('seat_')}={value}"
                    for key, value in prov.items()
                ),
                **prov,
            )
    return prov


# Seat startup gate via ISldWorks.StartupProcessCompleted (dispid 311, R2026x).
# Cold seats (~20 s uptime) returned empty custom properties on OpenDoc6
# (crank_hub/cone_pivot_post/pinion_handle, Sept 2026) while add-ins loaded.
# Exits 89 only if observed not-ready/busy for the full timeout without ever
# returning True; missing or initially unreadable members proceed immediately.
_STARTUP_WAIT_S = 60.0
_STARTUP_POLL_S = 0.5
# Watchdog deadline grace past _STARTUP_WAIT_S for a hung COM read (hard-exits 89).
_STARTUP_HANG_GRACE_S = 5.0

# The connect-time startup record, kept for a later failure capture in this
# process (:func:`capture_missing_properties`).
_seat_startup: dict[str, Any] = {}

# HRESULTs (unsigned) that classify a failed read. Busy: the server is alive
# and refusing calls for now, which during startup is exactly "not ready".
# Missing: this seat's interface has no such member, and never will.
_BUSY_HRESULTS = frozenset({0x80010001, 0x8001010A})  # CALL_REJECTED, RETRYLATER
_MISSING_HRESULTS = frozenset({0x80020003, 0x80020006})  # MEMBERNOTFOUND, UNKNOWNNAME


def _hresult(exc: BaseException) -> int | None:
    code = getattr(exc, "hresult", None)
    if not isinstance(code, int) and exc.args and isinstance(exc.args[0], int):
        code = exc.args[0]
    return code & 0xFFFFFFFF if isinstance(code, int) else None


def _startup_state(adapter: Any) -> str:
    """One read of ``ISldWorks.StartupProcessCompleted``, classified: ``ready``
    (True), ``not_ready`` (False), ``busy`` (the call was rejected), ``missing``
    (the member does not exist), or ``unreadable`` (anything else)."""
    try:
        member = getattr(adapter.swApp, "StartupProcessCompleted")
        value = member() if callable(member) else member
    except AttributeError:
        return "missing"
    except Exception as exc:  # noqa: BLE001 - classified, never raised
        code = _hresult(exc)
        if code in _MISSING_HRESULTS:
            return "missing"
        return "busy" if code in _BUSY_HRESULTS else "unreadable"
    if isinstance(value, bool):
        return "ready" if value else "not_ready"
    return "unreadable"


def await_seat_startup(adapter: Any, prov: dict[str, Any]) -> dict[str, Any]:
    """Wait for ``StartupProcessCompleted`` up to ``_STARTUP_WAIT_S``.

    Records a ``sw.startup_wait`` span and returns ``seat_startup``,
    ``seat_startup_completed``, and ``seat_startup_wait_s``. Outcomes are
    ``already_ready``, ``ready_after_wait``, ``timeout`` (raises
    :class:`_watchdog.SeatNotReady`, exit 89), ``unsupported``, or
    ``unreadable`` (both warn and proceed immediately).
    """
    global _seat_startup
    uptime = prov.get("seat_uptime_s")
    origin = prov.get("seat_origin")
    seat = (
        f"seat pid={prov.get('seat_pid')} "
        f"uptime={'unknown' if uptime is None else f'{uptime}s'} origin={origin}"
    )
    hang_bound = _STARTUP_WAIT_S + _STARTUP_HANG_GRACE_S
    with (
        _telemetry.span(
            "sw.startup_wait", uptime_s=uptime, seat_origin=origin, bound_s=_STARTUP_WAIT_S
        ),
        _watchdog.deadline(
            hang_bound,
            reason="seat-not-ready",
            code=_watchdog.EXIT_SEAT_NOT_READY,
            message=(
                f"{seat}: a StartupProcessCompleted read has not returned "
                f"{hang_bound:.0f}s into the startup gate -- the seat is wedged "
                f"while starting; aborting COM task (exit "
                f"{_watchdog.EXIT_SEAT_NOT_READY}) so it is recovered and retried"
            ),
        ),
    ):
        started = time.monotonic()
        state = _startup_state(adapter)
        first, reads = state, 1
        if state in ("not_ready", "busy"):
            _telemetry.info(
                f"{seat} still starting (StartupProcessCompleted {state}); holding "
                f"the session until it completes, up to {_STARTUP_WAIT_S:.0f}s"
            )
        until = started + _STARTUP_WAIT_S
        # Seen not ready, only True (or the bound) ends the hold: a later read
        # that fails or answers garbage says nothing about startup finishing.
        held = state in ("not_ready", "busy")
        while held and state != "ready" and time.monotonic() < until:
            time.sleep(_STARTUP_POLL_S)
            state = _startup_state(adapter)
            reads += 1
            # One record per poll keeps the watchdog's idle clock (log records
            # are its heartbeat) from reading this wait as a wedged COM call.
            _telemetry.debug(
                f"seat startup poll: StartupProcessCompleted {state} after "
                f"{time.monotonic() - started:.1f}s"
            )
        if state == "ready":
            outcome = "already_ready" if first == "ready" else "ready_after_wait"
        elif held:
            outcome = "timeout"
        elif state == "missing":
            outcome = "unsupported"
        else:
            outcome = "unreadable"
        waited = round(time.monotonic() - started, 2)
        _seat_startup = {
            "seat_startup": outcome,
            "seat_startup_completed": {"ready": True, "not_ready": False}.get(
                state, "unknown"
            ),
            "seat_startup_wait_s": waited,
        }
        _telemetry.annotate(waited_s=waited, outcome=outcome, reads=reads, last_read=state)
        if outcome == "timeout":
            answer = {
                "not_ready": "=False",
                "busy": " calls rejected (busy)",
            }.get(state, f" {state} after an earlier not-ready read")
            raise _watchdog.SeatNotReady(
                f"{seat} still reports StartupProcessCompleted{answer} "
                f"after {waited}s ({reads} reads): SolidWorks has not finished "
                "starting (startup add-ins), and a document opened now can read "
                "back blank custom properties -- exit "
                f"{_watchdog.EXIT_SEAT_NOT_READY} so the seat is recovered and "
                "the task retried"
            )
        if outcome == "ready_after_wait":
            _telemetry.info(f"{seat} finished starting after {waited}s ({reads} reads)")
        elif outcome in ("unsupported", "unreadable"):
            _telemetry.warn(
                f"{seat}: StartupProcessCompleted {outcome} ({state} after "
                f"{reads} read(s)); proceeding without the startup gate"
            )
    return dict(_seat_startup)


# swCustomInfoGetResult_e
_CUSTOM_INFO_GET_RESULT = {0: "CachedValue", 1: "NotPresent", 2: "ResolvedValue"}


def _property_manager_state(
    model: Any, configuration: str, names: Sequence[str]
) -> dict[str, Any]:
    """Read property count, names, and ``Get6`` results from ``ICustomPropertyManager``.

    Uses ``UseCached=True`` (current on the file-level and active-configuration
    managers) so SolidWorks does not switch configurations. Early-bound ``[out]``
    values return as a tuple.
    """
    extension = _com._read_member(model, "Extension")
    manager = _com._early_bound(
        extension.CustomPropertyManager(configuration), "ICustomPropertyManager"
    )
    state: dict[str, Any] = {"count": int(_com._read_member(manager, "Count") or 0)}
    state["names"] = [str(name) for name in (_com._read_member(manager, "GetNames") or ())]
    reads: dict[str, Any] = {}
    for name in names:
        try:
            result = manager.Get6(name, True)
            code, value, resolved = int(result[0]), result[1], result[2]
            reads[name] = {
                "result": _CUSTOM_INFO_GET_RESULT.get(code, str(code)),
                "value": str(value or ""),
                "resolved": str(resolved or ""),
            }
        except Exception as exc:  # noqa: BLE001 - one unreadable name is data
            reads[name] = {"capture_error": f"{type(exc).__name__}: {exc}"}
    state["get6"] = reads
    return state


def capture_missing_properties(
    model: Any,
    message: str,
    *,
    missing: Sequence[str],
    values: Mapping[str, str],
    load: Mapping[str, Any],
) -> NoReturn:
    """Log document, configuration, property-manager, and seat state, then raise ``RuntimeError(message)``.

    Cross-checks ``GetCustomInfoValue`` against both file-level and
    active-configuration ``ICustomPropertyManager`` instances so empty property
    sets can be distinguished from blank or config-only values. All probes are
    guarded so the caller's ``RuntimeError`` always propagates.
    """
    report: dict[str, Any] = {
        "api": 'IModelDoc2.GetCustomInfoValue(Configuration="")',
        "missing": list(missing),
        "values": dict(values),
        "load": dict(load),
    }
    probes: dict[str, Callable[[], Any]] = {
        "path": lambda: str(_com._read_member(model, "GetPathName") or ""),
        "title": lambda: str(_com._read_member(model, "GetTitle") or ""),
        "doc_type": lambda: int(_com._read_member(model, "GetType") or 0),
        "read_only": lambda: bool(_com._read_member(model, "IsOpenedReadOnly")),
        "configuration": lambda: _rebuild.active_configuration_name(None, model),
    }
    for key, probe in probes.items():
        try:
            report[key] = probe()
        except Exception as exc:  # noqa: BLE001 - forensics never raise
            report[key] = f"unreadable ({type(exc).__name__}: {exc})"
    names = list(values) or list(missing)
    managers = {"file_properties": ""}
    if isinstance(report.get("configuration"), str) and report["configuration"]:
        managers["configuration_properties"] = report["configuration"]
    for key, configuration in managers.items():
        try:
            report[key] = _property_manager_state(model, configuration, names)
        except Exception as exc:  # noqa: BLE001 - forensics never raise
            report[key] = {"capture_error": f"{type(exc).__name__}: {exc}"}
    with contextlib.suppress(Exception):
        report["seat"] = {
            **_seat_identity,
            **_seat_liveness(_seat_identity.get("seat_pid"), _seat_identity.get("seat_started_epoch_s")),
            **_seat_startup,
        }
    with contextlib.suppress(Exception):
        seat = report.get("seat") or {}
        counts = " ".join(
            f"{key}.count={report[key].get('count', 'unreadable')}"
            for key in managers
            if isinstance(report.get(key), dict)
        )
        _telemetry.error(
            f"[forensics] {message}: document={report.get('path')!r} "
            f"configuration={report.get('configuration')!r} api={report['api']} "
            f"{counts} view_only={report['load'].get('view_only')} "
            f"seat_pid={seat.get('seat_pid')} seat_uptime_s={seat.get('seat_uptime_s')} "
            f"startup_completed={seat.get('seat_startup_completed')}",
            capture=json.dumps(report, default=str, sort_keys=True),
            document=str(report.get("path")),
            configuration=str(report.get("configuration")),
            api=report["api"],
            missing=json.dumps(list(missing)),
            **_session._attributes_of(seat),
        )
    raise RuntimeError(message)


# Seat sketch-authoring preferences (swUserPreferenceToggle_e / IntegerValue_e,
# swconst R2026x), resolved by name at runtime because numeric IDs shift across
# SolidWorks releases. Application-scoped inference/relation settings persist
# across leaves on the same seat; the farm enforces its baseline in
# agent/seat_settings.py and this list is what failure captures read.
SKETCH_AUTHORING_TOGGLE_NAMES = (
    # Inference, automatic relations, and solver: merges coincident endpoints.
    "swSketchInference",
    "swSketchAutomaticRelations",
    "swSketchInferFromModel",
    "swSketchNoSolveMove",
    "swFullyConstrainedSketchMode",
    # Snapping targets (quadrant/nearest snaps drive the circle-snap hazard).
    "swSnapToPoints",
    "swSketchSnapsPoints",
    "swSketchSnapsCenterPoints",
    "swSketchSnapsMidPoints",
    "swSketchSnapsQuadrantPoints",
    "swSketchSnapsIntersections",
    "swSketchSnapsNearest",
    # Grid snapping quantizes coordinates at creation (SeatSettings pins False).
    "swSketchSnapsGrid",
    # Controls whether the solver runs automatically as segments are added.
    "swSketchTurnOffAutomaticSolveModeAndUndo",
    # Dimension entry dialogs and first-dimension sketch rescaling.
    "swInputDimValOnCreate",
    "swSketchAcceptNumericInput",
    "swSketchCreateDimensionOnlyWhenEntered",
    "swScaleSketchOnFirstDimension",
    "swAddDimensionsToSketchEntity",
)

SKETCH_AUTHORING_INTEGER_NAMES = ("swSketch_Auto_Solve_Threshold",)

# Modal-dialog preferences that can stall a headless seat with a #32770 dialog
# invisible to COM reads (pinned by SeatSettings).
MODAL_HAZARD_TOGGLE_NAMES = (
    "swSketchPromptToCloseSketch",
    "swSketchOverdefiningDimsPromptToSetState",
    "swSketchOverdefiningDimsSetDrivenByDefault",
    "swDrawingShowSheetFormatDialog",
    "swShowErrorsEveryRebuild",
    "swSaveReminderEnable",
    "swWhileOpeningAssembliesAutoDismissMessages",
    "swAlwaysUseDefaultTemplates",
    "swOpenLastUsedDocumentAtStart",
)

# Document-scoped toggles read via IModelDocExtension (not ISldWorks; see
# docs/swconst/ToolsSketchEntitiesRectangle.md:11,14). Reading via ISldWorks
# returns stale system values; both radio members are read together.
DOCUMENT_SCOPE_TOGGLE_NAMES = (
    "swSketchAddConstToRectEntity",  # Rectangle Type > Add construction lines > From Midpoint
    "swSketchAddConstLineDiagonalType",  # ... > From Corner (id 585, verified in swconst)
)

# Default template paths (swUserPreferenceStringValue_e). The part template sets
# the initial view scale, which affects inference-dependent sketch snapping.
TEMPLATE_PREFERENCE_NAMES = ("swDefaultTemplatePart", "swDefaultTemplateAssembly")


def sketch_authoring_preferences(adapter: Any) -> dict[str, Any]:
    """Read current seat values for sketch-authoring and modal-hazard preferences.

    Unknown names are recorded as ``"unresolved"`` and failed reads as
    ``"unreadable"`` instead of ``False``, since ``GetUserPreferenceToggle``
    returns ``False`` for unknown IDs. ``preference_ids`` records the resolved
    type-library IDs.
    """
    sw = adapter.swApp
    snapshot: dict[str, Any] = {}
    ids: dict[str, int] = {}
    readers = (
        (SKETCH_AUTHORING_TOGGLE_NAMES, "GetUserPreferenceToggle", bool),
        (MODAL_HAZARD_TOGGLE_NAMES, "GetUserPreferenceToggle", bool),
        (SKETCH_AUTHORING_INTEGER_NAMES, "GetUserPreferenceIntegerValue", int),
        (TEMPLATE_PREFERENCE_NAMES, "GetUserPreferenceStringValue", str),
    )
    for names, accessor, cast in readers:
        read = getattr(sw, accessor, None)
        for name in names:
            pref = _preferences._preference_id(adapter, name)
            if pref is None or read is None:
                snapshot[name] = "unresolved"
                continue
            ids[name] = pref
            value = adapter._attempt(lambda p=pref, r=read: r(p), default=None)
            snapshot[name] = cast(value) if value is not None else "unreadable"
    snapshot["preference_ids"] = ids
    snapshot["document_scope"] = _document_scope_preferences(adapter, ids)
    return snapshot


def _document_scope_preferences(
    adapter: Any, ids: dict[str, int]
) -> dict[str, Any]:
    """Read document-scoped toggles via ``IModelDocExtension`` into a separate bucket.

    System-level reads return stale values that do not govern the active
    document (observed on worker 4).
    """
    model = adapter.currentModel
    extension = _com._read_member(model, "Extension") if model is not None else None
    if extension is None:
        return {"scope": "document", "document": None}
    scoped: dict[str, Any] = {"scope": "document"}
    read = getattr(extension, "GetUserPreferenceToggle", None)
    for name in DOCUMENT_SCOPE_TOGGLE_NAMES:
        pref = _preferences._preference_id(adapter, name)
        if pref is None or read is None:
            scoped[name] = "unresolved"
            continue
        ids[name] = pref
        # The document accessor takes (id, swUserPreferenceOption_e); 0 is
        # swDetailingNoOptionSpecified, i.e. "this document's value".
        value = adapter._attempt(lambda p=pref, r=read: r(p, 0), default=None)
        scoped[name] = bool(value) if value is not None else "unreadable"
    return scoped


def sketch_manager_state(adapter: Any) -> dict[str, Any]:
    """Read sticky per-session ``ISketchManager`` flags (``AddToDB``, etc.).

    These override ``Get/SetUserPreferenceToggle`` (e.g. ``AddToDB=True``
    bypasses inference relations regardless of ``swSketchInference``) and
    persist across leaves on the same seat if a crashing task skips cleanup.
    """
    manager = adapter.currentSketchManager
    if manager is None:
        return {"sketch_manager": None}
    state: dict[str, Any] = {"scope": "session"}
    for name in ("AddToDB", "AutoInference", "AutoSolve", "DisplayWhenAdded"):
        value = adapter._attempt(lambda n=name: _com._read_member(manager, n), default=None)
        state[name] = bool(value) if isinstance(value, (bool, int)) else "unreadable"
    return state


class _Rect(ctypes.Structure):
    """Win32 ``RECT`` (``GetClientRect`` fills it with client-area pixels)."""

    _fields_ = (
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    )


# GetSystemMetrics indices for primary screen pixels and monitor count.
_SM_CXSCREEN, _SM_CYSCREEN, _SM_CMONITORS = 0, 1, 80
# Upper end of SolidWorks' observed 5-8 px sketch-inference snap radius.
# snap_floor_mm = 8 / (px_per_mm) gives the model distance below which two
# points cannot be distinguished (e.g. 0.400 mm on the 91247A720 logo ring).
_SNAP_TOLERANCE_PX = 8

# Win32 prototypes for the display probes. An undeclared ``argtypes`` marshals a
# Python int as a 32-bit C int, which on win64 truncates the HWND before
# ``GetWindowRect`` ever sees it; an undeclared ``restype`` defaults to
# ``c_int`` (harmless for these BOOL/int returns, declared anyway so the
# contract is explicit, per audit-native-binding-contracts). ``GetSystemMetrics``
# is int(int).
_USER32_PROTOTYPES: tuple[tuple[str, tuple[Any, ...], Any], ...] = (
    ("GetWindowRect", (wintypes.HWND, ctypes.POINTER(_Rect)), wintypes.BOOL),
    ("GetClientRect", (wintypes.HWND, ctypes.POINTER(_Rect)), wintypes.BOOL),
    ("IsIconic", (wintypes.HWND,), wintypes.BOOL),
    ("IsZoomed", (wintypes.HWND,), wintypes.BOOL),
    ("GetSystemMetrics", (ctypes.c_int,), ctypes.c_int),
    ("GetForegroundWindow", (), wintypes.HWND),
    (
        "GetWindowThreadProcessId",
        (wintypes.HWND, ctypes.POINTER(wintypes.DWORD)),
        wintypes.DWORD,
    ),
    ("GetClassNameW", (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int), ctypes.c_int),
)


def _user32() -> Any:
    """``user32`` with every function the display probes call prototyped.

    Resolved through ``ctypes.windll`` each call (the function objects are
    cached on the loaded DLL, so re-declaring is idempotent) instead of a
    module-level ``WinDLL``: the probes' tests substitute ``windll.user32``.
    """
    user32 = ctypes.windll.user32
    for name, argtypes, restype in _USER32_PROTOTYPES:
        function = getattr(user32, name)
        function.argtypes = argtypes
        function.restype = restype
    return user32


def _frame_geometry(adapter: Any) -> dict[str, Any]:
    """Read the SolidWorks main window's numeric pixel rect, area, and state.

    Field names match SeatSettings' periodic checks so clean and failure-time
    snapshots join on one query (window size 1024x640 vs. 1278x750+ was the
    root cause of the 2026-09-17 inference snap failure).
    """
    hwnd = _frame_hwnd(adapter)
    if not hwnd:
        return {"frame_hwnd": None}
    user32 = _user32()
    geometry: dict[str, Any] = {"frame_hwnd": hwnd}
    window = _Rect()
    if user32.GetWindowRect(hwnd, ctypes.byref(window)):
        width = window.right - window.left
        height = window.bottom - window.top
        geometry.update(
            frame_left=window.left,
            frame_top=window.top,
            frame_width_px=width,
            frame_height_px=height,
            frame_area_px=width * height,
        )
    client = _Rect()
    if user32.GetClientRect(hwnd, ctypes.byref(client)):
        geometry["frame_client_width_px"] = client.right - client.left
        geometry["frame_client_height_px"] = client.bottom - client.top
    geometry["frame_state"] = (
        "minimised"
        if user32.IsIconic(hwnd)
        else "maximised"
        if user32.IsZoomed(hwnd)
        else "normal"
    )
    try:
        geometry.update(_foreground_window(user32, hwnd))
    except Exception as exc:  # noqa: BLE001 - one probe never loses the rect
        geometry["frame_foreground_error"] = f"{type(exc).__name__}: {exc}"
    return geometry


def _frame_hwnd(adapter: Any) -> int | None:
    """The SolidWorks main window's handle, or ``None`` when it cannot be read."""
    sw = adapter.swApp
    frame = adapter._attempt(lambda: _com._read_member(sw, "Frame"), default=None)
    # ``IFrame::GetHWndx64`` (dispid 16, VT_I8) is the handle; ``GetHWnd``
    # (dispid 11, VT_I4) is the 32-bit form and truncates on win64.
    if frame is None:
        return None
    return adapter._attempt(
        lambda: int(_com._early_bound(frame, "IFrame").GetHWndx64()), default=None
    )


def _foreground_window(user32: Any, frame_hwnd: int) -> dict[str, Any]:
    """Whether the SolidWorks frame is the session's foreground window, and,
    when it is not, which window is: its class and owning process.

    A coordinate pick runs in the document's graphics window; a seat whose
    frame lost the foreground to another top-level window (a dialog, a
    notification, an RDP-era console app) is a state the window rect and the
    WTS session state cannot show (#1667).
    """
    foreground = int(user32.GetForegroundWindow() or 0)
    state: dict[str, Any] = {"frame_foreground": foreground == frame_hwnd}
    if foreground == frame_hwnd:
        return state
    if not foreground:
        state["foreground_window"] = "none"
        return state
    name = ctypes.create_unicode_buffer(256)
    length = int(user32.GetClassNameW(foreground, name, len(name)) or 0)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(foreground, ctypes.byref(pid))
    state["foreground_window"] = name.value[:length] if length > 0 else "unknown"
    state["foreground_pid"] = int(pid.value)
    return state


def _projected_px_per_mm(adapter: Any, view: Any) -> dict[str, Any]:
    """Measure pixels per millimetre via ``IModelView.ProjectModelPoint``.

    Projects the origin and 1 mm along each axis; reports per-axis values and
    their maximum (the unforeshortened sketch-plane scale) plus
    ``snap_floor_mm``. Early-bound ``[out]`` values return in a tuple.
    """
    typed = _com._early_bound(view, "IModelView")
    project = getattr(typed, "ProjectModelPoint", None)
    if project is None:
        return {}
    def screen(x: float, y: float, z: float) -> tuple[float, float] | None:
        out = adapter._attempt(lambda: project(x, y, z), default=None)
        if not isinstance(out, (list, tuple)) or len(out) < 3:
            return None
        values = [v for v in out if isinstance(v, (int, float))]
        return (float(values[0]), float(values[1])) if len(values) >= 2 else None

    origin = screen(0.0, 0.0, 0.0)
    if origin is None:
        return {}
    measured: dict[str, Any] = {}
    for axis, point in (("x", (1e-3, 0.0, 0.0)), ("y", (0.0, 1e-3, 0.0)), ("z", (0.0, 0.0, 1e-3))):
        far = screen(*point)
        if far is None:
            continue
        measured[f"px_per_mm_{axis}"] = round(
            math.dist(origin, far), 3
        )  # 1 mm apart in model space -> pixels on screen
    axes = [value for key, value in measured.items() if key.startswith("px_per_mm_")]
    if axes:
        px_per_mm = max(axes)
        measured["px_per_mm"] = px_per_mm
        if px_per_mm > 0:
            measured["snap_floor_mm"] = round(_SNAP_TOLERANCE_PX / px_per_mm, 4)
            measured["snap_tolerance_px"] = _SNAP_TOLERANCE_PX
    return measured


def display_geometry(adapter: Any) -> dict[str, Any]:
    """Capture screen-space window, display, and view scale state for sketch hit tests.

    Records the main window rect/state (:func:`_frame_geometry`), screen
    metrics, active view ``Scale2``, visible viewport box, projected px/mm, and
    derived ``snap_floor_mm``.
    """
    geometry: dict[str, Any] = dict(_frame_geometry(adapter))
    user32 = _user32()
    screen_w = int(user32.GetSystemMetrics(_SM_CXSCREEN))
    screen_h = int(user32.GetSystemMetrics(_SM_CYSCREEN))
    geometry["screen_width_px"] = screen_w
    geometry["screen_height_px"] = screen_h
    geometry["screen_px"] = f"{screen_w}x{screen_h}"
    geometry["monitors"] = int(user32.GetSystemMetrics(_SM_CMONITORS))
    # 0x0 with no monitors is a session whose RDP client disconnected: screen
    # capture stops and the seat's view geometry stops meaning anything.
    geometry["session_has_display"] = geometry["screen_px"] != "0x0"
    model = adapter.currentModel
    view = (
        adapter._attempt(lambda: _com._read_member(model, "ActiveView"), default=None)
        if model is not None
        else None
    )
    if view is None:
        return geometry
    scale = adapter._attempt(lambda: float(_com._read_member(view, "Scale2")), default=None)
    if scale is not None:
        geometry["view_scale2"] = scale
    geometry.update(_model_view_window(adapter, view))
    geometry.update(_projected_px_per_mm(adapter, view))
    return geometry


def _model_view_window(adapter: Any, view: Any) -> dict[str, Any]:
    """Read the document graphics viewport size in pixels.

    ``IModelView.GetVisibleBox`` returns four screen-pixel longs for the
    graphics area excluding docked panes/FeatureManager; ``FrameWidth``,
    ``FrameHeight``, and ``FrameState`` give the document child frame.
    """
    window: dict[str, Any] = {}
    box = adapter._attempt(
        lambda: list(_com._early_bound(view, "IModelView").GetVisibleBox() or []), default=None
    )
    if box and len(box) == 4:
        left, top, right, bottom = (int(value) for value in box)
        window["view_visible_box_px"] = [left, top, right, bottom]
        window["view_visible_width_px"] = abs(right - left)
        window["view_visible_height_px"] = abs(bottom - top)
    for member, key in (
        ("FrameWidth", "view_frame_width_px"),
        ("FrameHeight", "view_frame_height_px"),
        ("FrameState", "view_frame_state"),
    ):
        value = adapter._attempt(lambda m=member: _com._read_member(view, m), default=None)
        if isinstance(value, (int, float)):
            window[key] = int(value)
    return window


# WTS_INFO_CLASS.WTSConnectState and WTS_CONNECTSTATE_CLASS enum names.
# Disconnected RDP sessions can freeze screen capture while GetSystemMetrics
# stays stale (swmaker00000a@10, 2026-09-29); session 0 is a noninteractive service.
_WTS_CONNECT_STATE = 8
_WTS_CONNECT_STATES = (
    "active",
    "connected",
    "connect_query",
    "shadow",
    "disconnected",
    "idle",
    "listen",
    "reset",
    "down",
    "init",
)


def _session_connect_state(session_id: int) -> str | None:
    """``WTSQuerySessionInformationW(WTSConnectState)`` for ``session_id``."""
    wtsapi32 = ctypes.windll.wtsapi32
    query = wtsapi32.WTSQuerySessionInformationW
    query.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.DWORD),
    )
    query.restype = wintypes.BOOL
    release = wtsapi32.WTSFreeMemory
    release.argtypes = (ctypes.c_void_p,)
    release.restype = None
    buffer = ctypes.c_void_p()
    returned = wintypes.DWORD()
    # WTS_CURRENT_SERVER_HANDLE is NULL: this machine.
    if not query(None, int(session_id), _WTS_CONNECT_STATE, ctypes.byref(buffer), ctypes.byref(returned)):
        return None
    try:
        if not buffer.value or returned.value < ctypes.sizeof(ctypes.c_int):
            return None
        state = int(ctypes.cast(buffer, ctypes.POINTER(ctypes.c_int))[0])
    finally:
        release(buffer)
    if 0 <= state < len(_WTS_CONNECT_STATES):
        return _WTS_CONNECT_STATES[state]
    return f"unknown({state})"



def _display_summary(display: Mapping[str, Any], seat: Mapping[str, Any]) -> str:
    """One console line for the hit-test surface: session, windows, zoom."""
    session = seat.get("seat_session_state", "unknown")
    if seat.get("seat_session_id") == 0:
        session = f"noninteractive_service(id=0,wts={session})"
    foreground = str(display.get("frame_foreground", "unknown"))
    if display.get("frame_foreground") is False:
        foreground += f"({display.get('foreground_window', '?')})"
    return (
        f"session={session} "
        f"screen={display.get('screen_px', '?')} "
        f"frame={display.get('frame_width_px', '?')}x{display.get('frame_height_px', '?')}"
        f"({display.get('frame_state', 'unknown')}) "
        f"foreground={foreground} "
        f"view_window={display.get('view_visible_width_px', '?')}x"
        f"{display.get('view_visible_height_px', '?')} "
        f"px/mm={display.get('px_per_mm', 'unknown')}"
    )


def _display_bags(adapter: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(display_geometry, seat_provenance)``, each unreadable as its own error."""
    bags: list[dict[str, Any]] = []
    for name, probe in (("display", display_geometry), ("seat", seat_provenance)):
        try:
            bags.append(dict(probe(adapter)))
        except Exception as exc:  # noqa: BLE001 - forensics never raise
            bags.append({f"{name}_capture_error": f"{type(exc).__name__}: {exc}"})
    return bags[0], bags[1]


def capture_pick_miss(
    adapter: Any,
    message: str,
    *,
    view: str,
    entity_type: str,
    sheet_xy: Sequence[float],
) -> NoReturn:
    """Capture viewport/display state and a desktop PNG on a missed pick, then raise ``RuntimeError(message)``.

    Writes ``capture.json`` and a desktop screenshot under ``failures/`` (#1667)
    and logs at WARN level since callers may catch ``RuntimeError`` and retry
    another pick coordinate. All probes are guarded.
    """
    display, seat = _display_bags(adapter)
    slug = _slug(f"pick-miss {view}")
    out_dir = _capture_dir(slug)
    report: dict[str, Any] = {
        "message": message,
        "view": view,
        "entity_type": entity_type,
        "sheet_xy": [float(value) for value in sheet_xy[:2]],
        "display": display,
        "seat": seat,
    }
    artefacts = _write_artefacts(
        (("desktop_png", lambda: _grab_screen(out_dir / f"{slug}-desktop.png")),)
    )
    report["artefacts"] = artefacts
    artefacts.update(
        _write_artefacts(
            (("report", lambda: str(_write_failure_report(out_dir, report)["report"])),)
        )
    )
    with contextlib.suppress(Exception):
        _telemetry.event(
            "drawing.pick_miss",
            view=view,
            entity_type=entity_type,
            sheet_x=float(sheet_xy[0]),
            sheet_y=float(sheet_xy[1]),
            **_session._attributes_of(display),
            **_session._attributes_of(seat),
            **_session._attributes_of(artefacts),
        )
        _telemetry.warn(
            f"[forensics] {message}: view={view!r} {_display_summary(display, seat)}",
            capture=json.dumps(report, default=str, sort_keys=True),
            view=view,
            entity_type=entity_type,
            **_session._attributes_of(seat),
        )
    raise RuntimeError(message)


def _capture_dir(slug: str) -> Path:
    """``failures/<slug>/<UTC timestamp to the millisecond>/``: a new directory
    per capture, so a retry's capture never overwrites the miss before it."""
    stamp = datetime.now(UTC)
    return (
        OUT_FAILURES / slug / f"{stamp:%Y%m%dT%H%M%S}{stamp.microsecond // 1000:03d}Z"
    )


def _write_artefacts(
    steps: Sequence[tuple[str, Callable[[], str | None]]],
) -> dict[str, Any]:
    """Run each artefact writer, guarded on its own; map its kind to the file's
    path under ``failures/`` (the farm's upload prefix), or ``<kind>_error`` to
    why there is none."""
    written: dict[str, Any] = {}
    for kind, write in steps:
        try:
            path = write()
        except Exception as exc:  # noqa: BLE001 - forensics never raise
            written[f"{kind}_error"] = f"{type(exc).__name__}: {exc}"
            continue
        if not path:
            written[f"{kind}_error"] = "no file written"
            continue
        relative = Path(path).resolve().relative_to(OUT_FAILURES.resolve()).as_posix()
        written[kind] = f"failures/{relative}"
    return written


def _grab_screen(target: Path, *, window: int | None = None) -> str:
    """Save the session's desktop (or, given ``window``, that window alone)
    as a PNG at ``target``, read from pixels already on screen."""
    from PIL import ImageGrab  # only on a miss: no build pays the import

    if window == 0:
        raise RuntimeError("no SolidWorks main window handle")
    image = (
        ImageGrab.grab(all_screens=True)
        if window is None
        else ImageGrab.grab(window=window)
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target)
    return str(target)


_SAVE_AS_CURRENT_VERSION = 0  # swSaveAsVersion_e.swSaveAsCurrentVersion
# swSaveAsOptions_Silent | swSaveAsOptions_Copy: avoids modal save dialogs and
# keeps the live document's path unchanged for run_build's teardown scan.
_SAVE_AS_SILENT_COPY = 1 | 2
_DOC_SUFFIX = {1: ".SLDPRT", 2: ".SLDASM", 3: ".SLDDRW"}


def _slug(label: str) -> str:
    """Filesystem-safe directory name for a failure label."""
    return re.sub(r"[^a-z0-9._-]+", "-", label.strip().lower()).strip("-.") or "failure"


def _capture_step(report: dict[str, Any], name: str, probe: Callable[[], Any]) -> None:
    """Run one guarded capture probe and emit a ``com.failure.<name>`` span event.

    Both the probe and telemetry emission are guarded so one failing step cannot
    block later steps or prevent ``capture.json`` from being written.
    """
    try:
        value = probe()
    except Exception as exc:  # noqa: BLE001 - forensics never raise (see above)
        error = f"{type(exc).__name__}: {exc}"
        report[name] = {"capture_error": error}
        with contextlib.suppress(Exception):
            _telemetry.event(f"com.failure.{name}", capture_error=error)
        return
    report[name] = value
    attributes = value if isinstance(value, dict) else {"value": value}
    with contextlib.suppress(Exception):
        _telemetry.event(f"com.failure.{name}", **_session._attributes_of(attributes))


def _seat_error_state(adapter: Any) -> dict[str, Any]:
    """Read the active document's What's Wrong table and session message stack.

    Early-bound ``[out]`` parameters return as a tuple (byref VARIANTs stay
    unwritten; see ``_early_bound`` and ``test_out_param_binding``).
    ``GetErrorMessages`` clears the last-20 message stack, which is fine on the
    terminal failure path.
    """
    state: dict[str, Any] = {}
    sw = adapter.swApp
    messages = adapter._attempt(
        lambda: _com._early_bound(sw, "ISldWorks").GetErrorMessages(), default=None
    )
    if isinstance(messages, (list, tuple)) and len(messages) >= 2:
        state["error_messages"] = [str(text) for text in (messages[1] or [])]
    return {**state, **_whats_wrong_table(adapter)}


def _whats_wrong_table(adapter: Any) -> dict[str, Any]:
    """The active document's What's Wrong count and entries (feature name, code,
    its ``swFeatureError_e`` label, warning flag).  Unlike the message stack it
    is not cleared by the read, so it may be read more than once."""
    table: dict[str, Any] = {}
    model = adapter.currentModel
    extension = _com._read_member(model, "Extension") if model is not None else None
    if extension is None:
        return table
    table["whats_wrong_count"] = adapter._attempt(
        lambda: int(_com._early_bound(extension, "IModelDocExtension").GetWhatsWrongCount()),
        default=None,
    )
    faults = adapter._attempt(
        lambda: _com._early_bound(extension, "IModelDocExtension").GetWhatsWrong(),
        default=None,
    )
    if isinstance(faults, (list, tuple)) and len(faults) >= 4:
        _retval, features, codes, warnings = faults[:4]
        table["whats_wrong"] = [
            {
                "feature": str(_com._read_member(feature, "Name")),
                "code": int(code or 0),
                "error": _rebuild._FEATURE_ERROR.get(int(code or 0), "unknown"),
                "warning": bool(warning),
            }
            for feature, code, warning in zip(
                list(features or []),
                list(codes or []),
                list(warnings or []),
                strict=False,
            )
        ]
    return table


def _document_state(adapter: Any) -> dict[str, Any]:
    """Which document was active, whether a sketch was open for edit, and how
    much of it had been built when the call failed."""
    model = adapter.currentModel
    if model is None:
        return {"active_document": None}
    active_sketch = adapter._attempt(
        lambda: _com._read_member(model, "GetActiveSketch2"), default=None
    )
    probes: dict[str, Callable[[], Any]] = {
        "title": lambda: str(_com._read_member(model, "GetTitle") or ""),
        "path": lambda: str(_com._read_member(model, "GetPathName") or ""),
        "doc_type": lambda: int(_com._read_member(model, "GetType") or 0),
        "feature_count": lambda: int(_com._read_member(model, "GetFeatureCount") or 0),
        "needs_save": lambda: bool(_com._read_member(model, "GetSaveFlag")),
        "configuration": lambda: _rebuild.active_configuration_name(adapter, model),
    }
    state: dict[str, Any] = {
        key: adapter._attempt(probe, default=None) for key, probe in probes.items()
    }
    # A feature created while a sketch is still open for edit is the classic
    # cause of a None return, so the edit state is as important as the geometry.
    state["in_sketch_edit"] = active_sketch is not None
    return state


def _save_failure_document(
    adapter: Any,
    out_dir: Path,
    slug: str,
    *,
    sheet_png: bool = False,
    sheet_pdf: bool = False,
) -> dict[str, Any]:
    """Save a silent copy of the active document (or drawing PNG/PDF) into ``out_dir``.

    Uses ``SaveAs3`` with ``Silent|Copy`` so the live document path stays
    unchanged. ``sheet_png`` and ``sheet_pdf`` require an active drawing.
    """
    model = adapter.currentModel
    sheet = ".png" if sheet_png else ".pdf" if sheet_pdf else None
    key = f"sheet_{sheet[1:]}" if sheet else "document_copy"
    if model is None:
        return {key: None}
    if sheet:
        if _com._read_member(model, "GetType") != 3:
            raise RuntimeError(
                f"failure sheet {sheet[1:].upper()} requires an active drawing"
            )
        suffix = sheet
    else:
        suffix = Path(str(_com._read_member(model, "GetPathName") or "")).suffix
        if not suffix:
            doc_type = _com._read_member(model, "GetType")
            suffix = _DOC_SUFFIX.get(
                doc_type if isinstance(doc_type, int) else 0, ".SLDPRT"
            )
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{slug}{suffix}"
    target.unlink(missing_ok=True)
    rc = adapter._attempt(
        lambda: model.SaveAs3(
            str(target), _SAVE_AS_CURRENT_VERSION, _SAVE_AS_SILENT_COPY
        ),
        default=None,
    )
    saved = target.exists()
    if sheet and not saved:
        raise RuntimeError(
            f"failure sheet {sheet[1:].upper()} SaveAs3 produced no file: {target}; save_rc={rc!r}"
        )
    return {
        key: str(target) if saved else None,
        f"{key}_bytes": target.stat().st_size if saved else None,
        "save_rc": _com._scalar(rc),
    }


def _save_seat_image(
    adapter: Any, out_dir: Path, slug: str, *, size: tuple[int, int] = (1600, 1000)
) -> dict[str, Any]:
    """Capture the seat's current viewport with ``IModelDoc2.SaveBMP``.

    No dialog, no camera move and no zoom-to-fit, so the image shows the seat
    exactly as it sat when the call failed, including any modal box parked over
    the graphics area, which is invisible to every COM read. (``export_image``
    would have re-oriented the view and destroyed that evidence.) A ``size``
    of ``(0, 0)`` renders at the window's own size.
    """
    model = adapter.currentModel
    if model is None:
        return {"seat_image": None}
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{slug}.bmp"
    target.unlink(missing_ok=True)
    width, height = size
    adapter._attempt(lambda: model.SaveBMP(str(target), width, height), default=None)
    saved = target.exists()
    return {
        "seat_image": str(target) if saved else None,
        "seat_image_bytes": target.stat().st_size if saved else None,
    }


def _write_failure_report(out_dir: Path, report: dict[str, Any]) -> dict[str, Any]:
    """Write ``capture.json``, the index of everything captured."""
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "capture.json"
    target.write_text(
        json.dumps(report, indent=2, default=str, sort_keys=True), encoding="utf-8"
    )
    return {"report": str(target)}




def capture_com_failure(
    adapter: Any | None,
    label: str,
    message: str,
    *,
    api: str | None = None,
    sketch: Any | None = None,
    expected_points: int | None = None,
    exc_type: type[BaseException] = RuntimeError,
    exception: BaseException | None = None,
    sheet_png: bool = False,
    retained_artifacts: Mapping[str, Path] | None = None,
    **context: Any,
) -> NoReturn:
    """Capture seat, document, and sketch forensics on a COM failure, then raise.

    Every capture step is guarded so ``exception`` (or ``exc_type(message)``)
    always propagates unchanged. Emits ``com.failure.<step>`` span events, one
    ERROR log with the full JSON report, and timestamped files under
    ``cad/out/reports/failures/<label>/<UTC timestamp>/``.

    With ``adapter=None`` (no follow-up COM after a server fault), saves only
    caller context, a desktop PNG, ``capture.json``, and diagnostic copies of
    ``retained_artifacts`` (slddrw/pdf/png/layout_json, never source SLDPRTs,
    generation unproven). ``sheet_png`` exports a partial drawing PNG; ``sketch``
    and ``expected_points`` configure the sketch closure census.
    """
    slug = _slug(label)
    stamp = datetime.now(UTC)
    out_dir = OUT_FAILURES / slug / stamp.strftime("%Y%m%dT%H%M%SZ")
    # Caller context, with any key the telemetry helpers own renamed instead of
    # dropped (see _attributes_of).
    extra = _session._attributes_of(context)
    report: dict[str, Any] = {
        "label": label,
        "message": message,
        "api": api,
        "captured_at": stamp.isoformat(timespec="seconds"),
        "failure_dir": str(out_dir),
        "context": extra,
    }
    try:
        with _telemetry.span(
            f"com.failure {label}", label=label, api=api or "unknown", **extra
        ):
            if adapter is None:
                report["capture_mode"] = "no_followup_com"
                _capture_step(
                    report,
                    "desktop",
                    lambda: {"path": _grab_screen(out_dir / f"{slug}-desktop.png")},
                )
            else:
                _capture_step(report, "seat", lambda: seat_provenance(adapter))
                _capture_step(
                    report, "preferences", lambda: sketch_authoring_preferences(adapter)
                )
                # Read before document/sketch probes touch anything.
                _capture_step(
                    report, "sketch_manager", lambda: sketch_manager_state(adapter)
                )
                _capture_step(report, "display", lambda: display_geometry(adapter))
                _capture_step(report, "error_state", lambda: _seat_error_state(adapter))
                _capture_step(report, "document", lambda: _document_state(adapter))
                _capture_step(
                    report, "sketch", lambda: _sketch_closure._sketch_state(adapter, sketch, expected_points)
                )
                _capture_step(
                    report, "document_copy", lambda: _save_failure_document(adapter, out_dir, slug)
                )
                if sheet_png:
                    _capture_step(
                        report, "sheet_png",
                        lambda: _save_failure_document(adapter, out_dir, slug, sheet_png=True),
                    )
                _capture_step(
                    report, "seat_image", lambda: _save_seat_image(adapter, out_dir, slug)
                )
            for kind, existing in (retained_artifacts or {}).items():

                def retain(
                    kind: str = kind, existing: Path = existing
                ) -> dict[str, Any]:
                    suffix = {
                        "slddrw": ".slddrw",
                        "pdf": ".pdf",
                        "png": ".png",
                        "layout_json": ".json",
                    }.get(kind)
                    existing = Path(existing).resolve()
                    if suffix is None or existing.suffix.lower() != suffix:
                        raise ValueError(
                            f"not a known drawing output: {kind}: {existing}"
                        )
                    if not existing.is_file():
                        return {"source": str(existing), "status": "missing"}
                    before_copy = existing.stat()
                    out_dir.mkdir(parents=True, exist_ok=True)
                    target = out_dir / f"{slug}-retained-{kind}{suffix}"
                    # Exclusive creation also refuses stale capture collisions;
                    # unlike a native SaveAs, this cannot persist a referenced part.
                    with (
                        existing.open("rb") as source,
                        target.open("xb") as destination,
                    ):
                        shutil.copyfileobj(source, destination)
                    return {
                        "source": str(existing),
                        "path": str(target),
                        "bytes": target.stat().st_size,
                        "source_bytes_before_copy": before_copy.st_size,
                        "source_mtime_ns_before_copy": before_copy.st_mtime_ns,
                        "generation": "unproven",
                        "status": "retained_diagnostic",
                    }

                step = f"retained_{kind}"
                _capture_step(report, step, retain)
            _capture_step(report, "artefacts", lambda: _write_failure_report(out_dir, report))
    except Exception as exc:  # noqa: BLE001 - see guarantee 1
        report["capture_aborted"] = f"{type(exc).__name__}: {exc}"
    with contextlib.suppress(Exception):
        _telemetry.error(
            f"[forensics] {label}: {message}",
            **{
                **extra,
                "label": label,
                "api": api or "unknown",
                "failure_dir": str(out_dir),
                "capture": json.dumps(report, default=str, sort_keys=True),
            },
        )
    if retained_artifacts is not None and exception is not None:
        for step, result in report.items():
            if isinstance(result, dict) and "capture_error" in result:
                exception.add_note(
                    f"{step} capture also failed: {result['capture_error']}"
                )
        if "capture_aborted" in report:
            exception.add_note(f"capture also failed: {report['capture_aborted']}")
    raise exception if exception is not None else exc_type(message)


def _describe_rows(rows: list[dict[str, Any]]) -> str:
    return "; ".join(
        f"{row['feature']} ({row['error']}, code {row['code']})" for row in rows
    ) or "none reported"


def capture_rebuild_failure(adapter: Any, message: str) -> NoReturn:
    """Emit a ``rebuild.failed`` event with What's Wrong features, then run :func:`capture_com_failure`.

    ``ForceRebuild3`` only reports a generic failure (#906, 2026-09-26); pulling
    the fault/warning rows up front surfaces the failing features directly in
    telemetry before raising ``RuntimeError(message)``.
    """
    rows: list[dict[str, Any]] = []
    with contextlib.suppress(Exception):
        rows = list(_whats_wrong_table(adapter).get("whats_wrong") or [])
    # What's Wrong also lists warning-only rows; they did not fail the rebuild,
    # so they ride the event apart from the failures.
    faults = [row for row in rows if not row.get("warning")]
    warnings = [row for row in rows if row.get("warning")]
    features = _describe_rows(faults)
    with contextlib.suppress(Exception):
        _telemetry.event(
            "rebuild.failed",
            failing_features=features,
            fault_count=len(faults),
            warning_features=_describe_rows(warnings),
            warning_count=len(warnings),
        )
    title = "document"
    with contextlib.suppress(Exception):
        title = str(_com._read_member(adapter.currentModel, "GetTitle") or title)
    capture_com_failure(
        adapter,
        f"rebuild {title}",
        message,
        api="IModelDoc2.ForceRebuild3",
        failing_features=features,
    )


def teardown_seat(adapter: Any) -> None:
    """Close ``cad/out`` documents, park the seat's cwd, and disconnect.

    SolidWorks keeps touched documents resident with file share locks after a
    COM session ends, which causes the next task's pre-COM cache restore to fail
    with ``PermissionError`` (observed 2026-09-17 on worker 4). Every step is
    warn-only since failures affect the next task, not this one.
    """
    try:
        _session.discard_open_documents(adapter)
        holding = _session._resident_output_documents(adapter)
        if holding:
            _telemetry.warn(
                f"{len(holding)} cad/out document(s) still resident "
                f"after teardown close: {holding}"
            )
        else:
            _telemetry.success("all documents closed (seat left clean)")
    except Exception as exc:  # noqa: BLE001
        _telemetry.warn(f"teardown close failed: {exc}")
    # Also move the seat cwd out of cad/out so farm workspace cleanup does not
    # fail with WinError 32; log under seat_working_directory to pair with connect.
    try:
        left = release_seat_working_directory(adapter.swApp)
        if left is not None:
            _telemetry.success(
                f"seat working directory moved to {left}",
                seat_working_directory=left,
            )
    except Exception as exc:  # noqa: BLE001
        _telemetry.warn(f"seat working directory re-point failed: {exc}")
    try:
        adapter.disconnect()
        _telemetry.success("disconnected")
    except Exception as exc:  # noqa: BLE001
        _telemetry.warn(f"disconnect failed: {exc}")

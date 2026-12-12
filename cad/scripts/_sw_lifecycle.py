"""Ensure SolidWorks is running and connector-ready before a COM session.

Wraps ``solidworks_mcp.adapters.sw_recovery`` with repo policy and
``build-infra`` telemetry spans. Driven from ``dodo.py`` (not COM subprocesses):
``ensure_ready()`` runs before COM builds; ``force_recover()`` unconditionally
stops/restarts SolidWorks between retries after watchdog exits (86/87/88/89) or
disconnects. Also owns the machine-global seat-crash poison record shared across
``dodo._com_seat`` lock handoffs (#381).

Set ``HARMONIC_SW_AUTOSTART=0`` to opt out, or ``HARMONIC_SW_CONNECT_TIMEOUT``
(seconds) to tune the connect wait.
"""

from __future__ import annotations

import contextlib
import enum
import json
import math
import os
import time
from collections.abc import Callable, Iterable
from pathlib import Path

import _telemetry

_DISABLE_ENV = "HARMONIC_SW_AUTOSTART"
_CONNECT_TIMEOUT_ENV = "HARMONIC_SW_CONNECT_TIMEOUT"
# Cold 3DEXPERIENCE starts measured ~420 s to become COM-attachable (2026-07-28:
# 307/309 s + 110/114 s across two crash recoveries). 900 s matches the watchdog
# op timeout and gives ~2x headroom.
_DEFAULT_CONNECT_TIMEOUT = 900.0
# Post-recovery grace window (1/3 of connect budget = 300 s; see wait_until_ready).
_READY_GRACE_FRACTION = 1.0 / 3.0
# Bounded recovery retries inside ensure_ready when a launch wedges on the .NET
# splash, blocks on a modal, or crashes during startup.
_MAX_ENSURE_RECOVERIES = 2
# Callers compare force_recover's return value against CONNECTED_STATE instead
# of re-probing is_connected(), which would re-raise detect_state() failures.
CONNECTED_STATE = "connected"
# States returned when the probe itself failed rather than observing a concrete
# non-connected SolidWorks lifecycle state (#769).
_PROBE_ERROR_STATES = frozenset({"error", "unknown"})
_INFRA = _telemetry.BUILD_INFRA_SERVICE


def is_known_unready(state: str | None) -> bool:
    """True when ``state`` is a concrete non-connected SolidWorks lifecycle state.

    Distinguishes a known unready seat (e.g. ``starting``, ``not_running``,
    ``dotnet_splash_wedge``, ``modal_blocked``, ``running_disconnected``,
    ``crashed``) from ``connected`` and from probe-failure sentinels
    (``error`` / ``unknown``) where best-effort fallback still lets the caller
    attempt COM connect (#769).
    """
    return bool(state) and state != CONNECTED_STATE and state not in _PROBE_ERROR_STATES

# Machine-global crash-poison contract shared across _com_seat lock handoffs (#381).
CRASH_STATE_ENV = "HARMONIC_COM_CRASH_STATE"
CRASH_STATE_SCHEMA = "harmonic-seat-crash/1"
# Pre-startup sldexitapp.exe PIDs snapshotted by dodo before ensure_ready runs
# so the child watchdog never baselines a startup crash as "stale" (#433).
BASELINE_CRASH_PIDS_ENV = "HARMONIC_WATCHDOG_BASELINE_CRASH_PIDS"
# Process start-time tolerance when matching a PID against a poisoned generation.
_START_TIME_TOLERANCE_S = 1.0


class SeatCrashStatus(enum.StrEnum):
    """Whether the machine-global COM seat is currently poisoned by a crash."""

    CLEAR = "clear"
    POISONED = "poisoned"


def _disabled() -> bool:
    return os.environ.get(_DISABLE_ENV, "1").strip().lower() in ("0", "false", "no", "off")


def _connect_timeout() -> float:
    try:
        return float(os.environ.get(_CONNECT_TIMEOUT_ENV, _DEFAULT_CONNECT_TIMEOUT))
    except ValueError:
        return _DEFAULT_CONNECT_TIMEOUT


def _mark_span_error(span, exc: Exception) -> None:
    """Record a swallowed lifecycle error on its span so it does not read OK."""
    with contextlib.suppress(Exception):
        span.record_exception(exc)
        span.set_status(_telemetry.Status(_telemetry.StatusCode.ERROR, str(exc)))


def crash_report_pids() -> set[int]:
    """Return PIDs of running ``sldexitapp.exe`` crash handlers (best-effort)."""
    try:
        from solidworks_mcp.adapters import sw_recovery

        return set(sw_recovery.crash_report_pids())
    except Exception:  # noqa: BLE001 - best-effort health probe
        return set()


def active_crash_pids(
    baseline_crash_pids: set[int] | frozenset[int] = frozenset(),
) -> set[int]:
    """Return running ``sldexitapp.exe`` PIDs that represent an active crash.

    Includes any crash-handler PID not in ``baseline_crash_pids`` (fresh crash),
    plus any baselined crash-handler PID created at or after the newest running
    ``sldworks.exe`` process (zombie crash). Excludes unrelated older crash
    dialogs created before the current healthy ``sldworks.exe`` started.
    Best-effort: returns ``set()`` on probe error.
    """
    try:
        from solidworks_mcp.adapters import sw_recovery

        current_crash = set(sw_recovery.crash_report_pids())
        if not current_crash:
            return set()
        baseline = set(baseline_crash_pids)
        active = current_crash - baseline
        baselined_live = current_crash & baseline
        if not baselined_live:
            return active
        sw_pids = set(sw_recovery.pids_of_image(sw_recovery.SW_MAIN_PROCESS))
        if not sw_pids:
            return active
        sw_starts = [
            ts
            for pid in sw_pids
            if (ts := sw_recovery.process_started_at(pid)) is not None
        ]
        if not sw_starts:
            return active
        newest_sw = max(sw_starts)
        for pid in baselined_live:
            ts = sw_recovery.process_started_at(pid)
            if ts is not None and ts >= newest_sw:
                active.add(pid)
        return active
    except Exception:  # noqa: BLE001 - best-effort health probe
        return set()


def has_active_crash(
    baseline_crash_pids: set[int] | frozenset[int] = frozenset(),
) -> bool:
    """True when ``sldexitapp.exe`` indicates a crash of the current SolidWorks seat.

    Returns ``True`` if :func:`active_crash_pids` is non-empty. Best-effort:
    ``False`` on probe error.
    """
    return bool(active_crash_pids(baseline_crash_pids))


def is_connected() -> bool:
    """True when SolidWorks is running and the connector reports loaded."""
    from solidworks_mcp.adapters import sw_recovery
    from solidworks_mcp.adapters.sw_recovery import SolidWorksState

    return sw_recovery.detect_state() is SolidWorksState.CONNECTED


def is_ready(
    baseline_crash_pids: set[int] | frozenset[int] = frozenset(),
) -> bool:
    """True when SolidWorks is connected AND has no active crash handler."""
    try:
        return is_connected() and not has_active_crash(baseline_crash_pids)
    except Exception:  # noqa: BLE001 - best-effort health probe
        return False


def is_makers_install() -> bool:
    """True when the registered COM server is the 3DEXPERIENCE / Makers edition."""
    try:
        from solidworks_mcp.adapters import sw_install

        return sw_install.is_3dexperience_install(sw_install.resolve_com_server_path())
    except Exception:  # noqa: BLE001 - best-effort edition probe
        return False


# --------------------------------------------------------------------------- #
# Cross-process seat crash poison state (#381).                               #
# --------------------------------------------------------------------------- #


def record_seat_crash(
    path: Path | str,
    *,
    reason: str,
    exit_code: int,
    crash_pids: Iterable[int],
    label: str = "",
    seat_pid: int | None = None,
    seat_started_epoch_s: float | None = None,
    sw_pids: Iterable[int] | None = None,
    sw_started_epoch_s: dict[int, float] | None = None,
    now: float | None = None,
) -> dict[str, object]:
    """Persist a poisoned SolidWorks generation next to the seat lock (atomic).

    A waiting worker that acquires ``_com_seat`` afterward reads this record
    before launching any COM subprocess and refuses to connect while the
    crashed generation is still active.
    """
    target = Path(path)
    recorded_sw_pids: set[int] = set()
    recorded_starts: dict[str, float] = {}

    if sw_pids is None:
        with contextlib.suppress(Exception):
            from solidworks_mcp.adapters import sw_recovery

            recorded_sw_pids.update(sw_recovery.pids_of_image(sw_recovery.SW_MAIN_PROCESS))
            for pid in recorded_sw_pids:
                ts = sw_recovery.process_started_at(pid)
                if ts is not None:
                    recorded_starts[str(pid)] = ts
    else:
        recorded_sw_pids.update(int(p) for p in sw_pids)
        if sw_started_epoch_s:
            for pid, ts in sw_started_epoch_s.items():
                recorded_starts[str(int(pid))] = float(ts)

    if seat_pid is not None:
        recorded_sw_pids.add(int(seat_pid))
        if seat_started_epoch_s is not None:
            recorded_starts[str(int(seat_pid))] = float(seat_started_epoch_s)

    record: dict[str, object] = {
        "schema": CRASH_STATE_SCHEMA,
        "reason": reason,
        "exit_code": int(exit_code),
        "label": label,
        "crash_pids": sorted({int(p) for p in crash_pids}),
        "sw_pids": sorted(recorded_sw_pids),
        "sw_started_epoch_s": recorded_starts,
        "poisoned_at_epoch_s": time.time() if now is None else float(now),
    }
    with contextlib.suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(f"{target.name}.partial.{os.getpid()}")
        partial.write_text(json.dumps(record), encoding="utf-8")
        os.replace(partial, target)
    return record


def read_seat_crash(path: Path | str) -> dict[str, object] | None:
    """Read an existing seat crash poison record, or ``None`` if absent/invalid."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("schema") != CRASH_STATE_SCHEMA:
        return None
    return data


def clear_seat_crash(path: Path | str) -> None:
    """Remove the seat crash poison file if present (best-effort)."""
    with contextlib.suppress(OSError):
        Path(path).unlink(missing_ok=True)


def _clear_active_seat_crash() -> None:
    """Clear the seat crash poison file named by ``HARMONIC_COM_CRASH_STATE``."""
    target = os.environ.get(CRASH_STATE_ENV)
    if target:
        clear_seat_crash(target)


def _coerce_pid_set(raw: object) -> set[int]:
    """Safely parse a JSON PID collection, ignoring malformed entries."""
    if not isinstance(raw, (list, tuple, set)):
        return set()
    pids: set[int] = set()
    for item in raw:
        if isinstance(item, bool):
            continue
        try:
            pids.add(int(item))
        except (TypeError, ValueError):
            continue
    return pids


def _coerce_started_map(raw: object) -> dict[int, float]:
    """Safely parse a JSON ``pid -> epoch_s`` map, ignoring malformed entries."""
    if not isinstance(raw, dict):
        return {}
    starts: dict[int, float] = {}
    for key, value in raw.items():
        if isinstance(key, bool) or isinstance(value, bool):
            continue
        try:
            pid = int(key)
            ts = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(ts):
            starts[pid] = ts
    return starts


def _parse_env_baseline_crash_pids() -> set[int] | None:
    """Parse ``HARMONIC_WATCHDOG_BASELINE_CRASH_PIDS`` if present."""
    raw = os.environ.get(BASELINE_CRASH_PIDS_ENV)
    if raw is None:
        return None
    pids: set[int] = set()
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        try:
            pids.add(int(token))
        except ValueError:
            continue
    return pids


def evaluate_seat_crash(
    path: Path | str,
    *,
    crash_pids_fn: Callable[[], set[int]] | None = None,
    sw_pids_fn: Callable[[], set[int]] | None = None,
    started_at_fn: Callable[[int], float | None] | None = None,
    detect_state_fn: Callable[[], object] | None = None,
) -> tuple[SeatCrashStatus, dict[str, object] | None]:
    """Check whether the seat crash poison at ``path`` still blocks COM work.

    A poison record clears automatically when:
    - Neither any poisoned ``sldworks.exe`` process (same PID + start time) nor
      any recorded ``sldexitapp.exe`` crash dialog remains alive (user cleared
      the crash dialog and relaunched), OR
    - No poisoned ``sldworks.exe`` survives AND a verified healthy *new*
      SolidWorks generation (``SolidWorksState.CONNECTED``, started after the
      crash) is running beside the lingering old crash dialog.

    Otherwise the seat remains :attr:`SeatCrashStatus.POISONED`.
    """
    record = read_seat_crash(path)
    if record is None:
        return SeatCrashStatus.CLEAR, None

    from solidworks_mcp.adapters import sw_recovery
    from solidworks_mcp.adapters.sw_recovery import SolidWorksState

    live_crash = set(
        sw_recovery.crash_report_pids() if crash_pids_fn is None else crash_pids_fn()
    )
    live_sw = set(
        sw_recovery.pids_of_image(sw_recovery.SW_MAIN_PROCESS)
        if sw_pids_fn is None
        else sw_pids_fn()
    )
    get_started = sw_recovery.process_started_at if started_at_fn is None else started_at_fn
    get_state = sw_recovery.detect_state if detect_state_fn is None else detect_state_fn

    poisoned_crash = _coerce_pid_set(record.get("crash_pids"))
    poisoned_sw = _coerce_pid_set(record.get("sw_pids"))
    poisoned_starts = _coerce_started_map(record.get("sw_started_epoch_s"))
    poisoned_at = record.get("poisoned_at_epoch_s")

    # 1. If any crashed sldworks.exe instance is still alive as a zombie, stay poisoned.
    for pid in live_sw & poisoned_sw:
        rec_start = poisoned_starts.get(pid)
        cur_start = get_started(pid)
        if rec_start is None or cur_start is None:
            return SeatCrashStatus.POISONED, record
        if abs(cur_start - rec_start) <= _START_TIME_TOLERANCE_S:
            return SeatCrashStatus.POISONED, record

    # 2. If the crash dialog is gone and no poisoned sldworks.exe survived, clear!
    surviving_crash = live_crash & poisoned_crash
    if not surviving_crash:
        clear_seat_crash(path)
        return SeatCrashStatus.CLEAR, None

    # 3. Crash dialog is still open: allow ONLY if a verified healthy NEW
    #    SolidWorks generation is running beside the old crash dialog.
    if not live_sw:
        return SeatCrashStatus.POISONED, record

    # Fail closed if poisoned_at or any live sldworks.exe start time is
    # missing, non-numeric, non-finite, or predates the crash.
    if (
        not isinstance(poisoned_at, (int, float))
        or isinstance(poisoned_at, bool)
        or not math.isfinite(float(poisoned_at))
    ):
        return SeatCrashStatus.POISONED, record
    poisoned_epoch = float(poisoned_at)
    for pid in live_sw:
        cur_start = get_started(pid)
        if cur_start is None or cur_start < poisoned_epoch - _START_TIME_TOLERANCE_S:
            return SeatCrashStatus.POISONED, record

    try:
        state = get_state()
    except Exception:  # noqa: BLE001 - unverified seat stays poisoned
        return SeatCrashStatus.POISONED, record
    if state is SolidWorksState.CONNECTED or state == CONNECTED_STATE:
        _telemetry.info(
            "[sw] clearing crash poison: verified healthy new SolidWorks "
            f"generation (pids {sorted(live_sw)}) running beside old crash "
            f"dialog (sldexitapp pids {sorted(surviving_crash)})",
            service=_INFRA,
        )
        clear_seat_crash(path)
        return SeatCrashStatus.CLEAR, None

    return SeatCrashStatus.POISONED, record


# --------------------------------------------------------------------------- #
# Lifecycle actions.                                                          #
# --------------------------------------------------------------------------- #


def _try_dismiss_modal(sw_recovery) -> None:
    """Attempt safe ``Cancel`` dismissal if SolidWorks is on a Graphics Issue modal."""
    dismiss = getattr(sw_recovery, "dismiss_startup_dialogs", None)
    if callable(dismiss) and dismiss():
        time.sleep(1.0)


def ensure_ready() -> str:
    """Bring SolidWorks to a connected state before a COM session.

    Returns the final :class:`SolidWorksState` value (a string). Recovers from
    launch-time ``.NET`` splash wedges, blocking modals, or startup crashes with
    bounded retries. Best-effort: unexpected exceptions are recorded as ERROR on
    the ``sw.ensure_ready`` span and returned as ``"error"``.
    """
    from solidworks_mcp.adapters import sw_recovery
    from solidworks_mcp.adapters.sw_recovery import SolidWorksState

    if _disabled():
        _telemetry.info(
            "[sw] autostart disabled (HARMONIC_SW_AUTOSTART=0); skipping ensure_ready",
            service=_INFRA,
        )
        return sw_recovery.detect_state().value

    with _telemetry.span("sw.ensure_ready", service=_INFRA) as span:
        try:
            pre_crash_pids = set(sw_recovery.crash_report_pids())
            state = sw_recovery.detect_state()
            span.set_attribute("initial_state", state.value)
            _telemetry.info(f"[sw] ensure_ready: state={state.value}")

            if state is SolidWorksState.MODAL_BLOCKED:
                _try_dismiss_modal(sw_recovery)
                state = sw_recovery.detect_state()

            if state is SolidWorksState.CONNECTED and not has_active_crash(pre_crash_pids):
                span.set_attribute("action", "none")
                span.set_attribute("recoveries", 0)
                span.set_attribute("final_state", state.value)
                _clear_active_seat_crash()
                return state.value

            timeout = _connect_timeout()
            if state is SolidWorksState.STARTING and not has_active_crash(pre_crash_pids):
                span.set_attribute("action", "wait")
                _wait(sw_recovery, timeout, baseline_crash_pids=pre_crash_pids)
            elif state is SolidWorksState.NOT_RUNNING:
                span.set_attribute("action", "start")
                _start(sw_recovery, timeout, baseline_crash_pids=pre_crash_pids)
            else:  # DOTNET_SPLASH_WEDGE, MODAL_BLOCKED, RUNNING_DISCONNECTED, zombie crash
                span.set_attribute("action", "recover")
                _telemetry.warn(f"[sw] recovering SolidWorks from state={state.value}")
                _kill_crash_handler()
                pre_crash_pids &= set(sw_recovery.crash_report_pids())
                _recover(sw_recovery, timeout, baseline_crash_pids=pre_crash_pids)

            recoveries = 0
            while True:
                final = sw_recovery.detect_state()
                if final is SolidWorksState.MODAL_BLOCKED:
                    _try_dismiss_modal(sw_recovery)
                    final = sw_recovery.detect_state()
                active_crash = active_crash_pids(pre_crash_pids)
                if final is SolidWorksState.CONNECTED and not active_crash:
                    break
                if recoveries >= _MAX_ENSURE_RECOVERIES:
                    break
                recoveries += 1
                _telemetry.warn(
                    f"[sw] launch did not reach connected (state={final.value}, "
                    f"active_crash={sorted(active_crash)}); recovering "
                    f"({recoveries}/{_MAX_ENSURE_RECOVERIES})"
                )
                _kill_crash_handler()
                pre_crash_pids &= set(sw_recovery.crash_report_pids())
                _recover(sw_recovery, timeout, baseline_crash_pids=pre_crash_pids)

            active_crash = active_crash_pids(pre_crash_pids)
            result = (
                "crashed"
                if active_crash and final is SolidWorksState.CONNECTED
                else final.value
            )
            span.set_attribute("recoveries", recoveries)
            span.set_attribute("final_state", result)
            if result == CONNECTED_STATE:
                _clear_active_seat_crash()
                _telemetry.success(f"[sw] ready (state={result})")
            else:
                _telemetry.warn(
                    f"[sw] still not connected after ensure_ready (state={result})"
                )
            return result
        except Exception as exc:  # noqa: BLE001 - autostart must never harden into a new failure
            _mark_span_error(span, exc)
            span.set_attribute("final_state", "error")
            _telemetry.error(
                f"[sw] ensure_ready failed ({exc}); proceeding to connect anyway",
                exc_info=True,
            )
            return "error"


def force_recover() -> str:
    """Unconditionally kill ``sldexitapp.exe``, stop SolidWorks, relaunch, and wait for connect.

    Does not trust ``detect_state()`` because a crashed SolidWorks zombie can
    still read ``CONNECTED``. Best-effort; returns the final state string.
    """
    from solidworks_mcp.adapters import sw_recovery
    from solidworks_mcp.adapters.sw_recovery import SolidWorksState

    timeout = _connect_timeout()
    with _telemetry.span("sw.force_recover", service=_INFRA) as span:
        try:
            pre_crash_pids = set(sw_recovery.crash_report_pids())
            _kill_crash_handler()
            pre_crash_pids &= set(sw_recovery.crash_report_pids())
            with _telemetry.span("sw.stop", service=_INFRA):
                _telemetry.event("sw.stop")
                sw_recovery.stop_solidworks()
            _start(sw_recovery, timeout, baseline_crash_pids=pre_crash_pids)
            final_state = sw_recovery.detect_state()
            if final_state is SolidWorksState.MODAL_BLOCKED:
                _try_dismiss_modal(sw_recovery)
                final_state = sw_recovery.detect_state()
            final = (
                "crashed"
                if final_state is SolidWorksState.CONNECTED
                and has_active_crash(pre_crash_pids)
                else final_state.value
            )
            span.set_attribute("final_state", final)
            if final == CONNECTED_STATE:
                _clear_active_seat_crash()
            return final
        except Exception as exc:  # noqa: BLE001 - recovery must not harden into a new failure
            _mark_span_error(span, exc)
            span.set_attribute("final_state", "error")
            _telemetry.error(f"[sw] force_recover failed ({exc})", exc_info=True)
            return "error"


def wait_until_ready(
    *,
    baseline_crash_pids: set[int] | frozenset[int] | None = None,
) -> str:
    """Wait a short grace window (``_READY_GRACE_FRACTION`` of connect budget) after ``force_recover``.

    Caps extra wait on a dead seat to one grace window per retry instead of a
    second full 900 s budget. Best-effort; returns the final state string.
    """
    from solidworks_mcp.adapters import sw_recovery

    grace = _connect_timeout() * _READY_GRACE_FRACTION
    baseline = (
        _parse_env_baseline_crash_pids()
        if baseline_crash_pids is None
        else set(baseline_crash_pids)
    )
    with _telemetry.span("sw.wait_ready", service=_INFRA) as span:
        span.set_attribute("grace_s", grace)
        try:
            if baseline is None:
                _wait(sw_recovery, grace)
            else:
                _wait(sw_recovery, grace, baseline_crash_pids=baseline)
        except Exception as exc:  # noqa: BLE001 - recovery must never fail the build
            _mark_span_error(span, exc)
            _telemetry.warn(f"[sw] wait_until_ready gave up after {grace:.0f}s ({exc})")
            # Emit an explicit event so traces distinguish abandoned grace waits.
            _telemetry.event("sw.grace_abandoned", grace_s=grace, reason=str(exc))
        if _state_value(sw_recovery) == "modal_blocked":
            _try_dismiss_modal(sw_recovery)
        final = _state_value(sw_recovery)
        if final == CONNECTED_STATE and baseline is not None and has_active_crash(baseline):
            final = "crashed"
        span.set_attribute("final_state", final)
        if final == CONNECTED_STATE:
            _clear_active_seat_crash()
        return final


def _state_value(sw_recovery) -> str:
    try:
        return str(sw_recovery.detect_state().value)
    except Exception:  # noqa: BLE001 - a state read must not fail the build
        return "unknown"


def _kill_crash_handler() -> None:
    """Best-effort taskkill of ``sldexitapp.exe`` (SolidWorks' crash-report dialog),
    so a crashed session doesn't leave a modal that blocks the relaunch."""
    import subprocess

    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", "sldexitapp.exe"],
            capture_output=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        pass


def _wait(
    sw_recovery,
    timeout: float,
    baseline_crash_pids: set[int] | frozenset[int] | None = None,
) -> None:
    with _telemetry.span("sw.wait_connected", service=_INFRA):
        if baseline_crash_pids is None:
            sw_recovery.wait_until_connected(timeout=timeout)
        else:
            sw_recovery.wait_until_connected(
                timeout=timeout, baseline_crash_pids=baseline_crash_pids
            )


def _start(
    sw_recovery,
    timeout: float,
    baseline_crash_pids: set[int] | frozenset[int] | None = None,
) -> None:
    baseline = baseline_crash_pids
    if baseline is None:
        probe = getattr(sw_recovery, "crash_report_pids", None)
        if callable(probe):
            baseline = set(probe())
    with _telemetry.span("sw.start", service=_INFRA):
        _telemetry.event("sw.start", via="connector-launch")
        started = sw_recovery.start_solidworks()
    if started:
        _wait(sw_recovery, timeout, baseline_crash_pids=baseline)


def _recover(
    sw_recovery,
    timeout: float,
    baseline_crash_pids: set[int] | frozenset[int] | None = None,
) -> None:
    baseline = baseline_crash_pids
    if baseline is None:
        probe = getattr(sw_recovery, "crash_report_pids", None)
        if callable(probe):
            baseline = set(probe())
    with _telemetry.span("sw.stop", service=_INFRA):
        _telemetry.event("sw.stop")
        sw_recovery.stop_solidworks()
    _start(sw_recovery, timeout, baseline_crash_pids=baseline)

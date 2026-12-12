"""SolidWorks COM watchdog -- fail loud when the seat process crashes or wedges.

Every COM subprocess (``_session.run_build`` is the single entry) blocks
synchronously inside pywin32 COM calls, so a crashed or hung SolidWorks leaves
the process -- and the machine-global seat it represents -- stuck forever with
no Python-level exception. A daemon thread watches four signals, calibrated
from the telemetry history (2026-07-18 audit of ~3 weeks of ``traces.jsonl``):

* **CRASH (fatal).** ``sldexitapp.exe`` -- SolidWorks' own crash-report
  handler, owner of the ``#32770`` dialog titled "SOLIDWORKS Design" ("...has
  encountered a problem... Generating crash report") -- only ever runs after
  SLDWORKS.exe has crashed. The Windows event log is NOT a usable trigger: the
  handler intercepts WER, and the ``AppCrash_sldworks.exe`` entry lands only
  once the report completes (observed stuck 8.5 h+). Process appearance is the
  earliest reliable event. Pids already alive when the watchdog starts are a
  STALE dialog from a previous crash (the user may run a healthy new SolidWorks
  next to it) -- warned once, then ignored; only a NEW pid is fatal.
* **MODAL DIALOG (fatal).** A visible ``#32770`` message box titled
  "SOLIDWORKS Design", owned by ``sldworks.exe``, whose owner window (the main
  frame) is DISABLED -- the Win32 modal contract. No COM call completes until a
  human clicks, and the one that started this (2026-09-02, mid top-assembly
  build: "Warning! Your system is running critically low on committed
  memory... SOLIDWORKS strongly recommends that you do not continue") precedes
  a crash -- so the safe recovery is kill + relaunch, never clicking Yes. Fatal
  once the box has survived ``_MODAL_CONFIRM_TICKS`` consecutive polls (a
  transient box is only warned about); ``dodo._exec_com`` treats exit 88 like
  a crash: force-recover SolidWorks and retry the task. The start-up .NET splash
  wedge (owner = the ``splash`` window) belongs to the lifecycle library.
* **OP TIMEOUT (fatal).** No telemetry activity -- span boundary or log
  record -- for ``HARMONIC_COM_OP_TIMEOUT`` seconds (default 900). The longest
  single COM operation ever observed is ~230 s (``verify.rebuild``), so 15 min
  is ~4x headroom; whole COM tasks legitimately run ~27 min
  (``assembly:summing``), which is why the timeout keys on per-op activity via
  ``_telemetry.last_activity()``, never on process lifetime.
* **HUNG WINDOW (log-only).** A SLDWORKS.exe top-level window fails
  ``IsHungAppWindow``. Deliberately NOT fatal: SolidWorks legitimately stops
  pumping messages while resolving complex geometry, so this is a noisy
  criterion -- but a throttled ``!!`` line makes a wedge visible in the log
  timeline long before the op timeout fires.

A fatal signal logs ``xx``, flushes telemetry, and hard-exits via
``os._exit`` -- the main thread is blocked inside a COM call on a dead server,
so only a process exit can release it. The doit parent then fails the task and
its ``_com_seat`` context (the seat lock is held by the PARENT, not this
process) releases the machine-global lock: the seat never leaks. Distinct exit
codes make the three fatals diagnosable from the doit console alone.

A fourth seat-health exit, :data:`EXIT_SEAT_NOT_READY` (89), belongs to
``_seat_forensics``' connect-time startup gate: it raises :class:`SeatNotReady`
when a seat still reports ``ISldWorks.StartupProcessCompleted`` False (or
rejects the read) at the end of its bound. That unwinds normally (so the
teardown and the spans still run; ``_telemetry.build_session`` flushes on the
way out) and exits the process with 89, which ``dodo._exec_com`` treats like
86/87/88. A read that never RETURNS cannot unwind at all, so the gate also
arms :func:`deadline`, a one-shot timer that aborts like the fatals above --
log, flush, ``os._exit(89)`` -- if the gate overruns its bound.

A pool that runs the leaf can ask for the fatal exits as a file: with
``HARMONIC_SEAT_VERDICT`` naming a path, :func:`_record_seat_verdict` writes
the exit code, reason, seat pid and last op there before the process exits
(86/87/88 and a ``deadline`` 89 from :func:`_abort`, the startup gate's
raised 89 from :class:`SeatNotReady`). The doit parent turns every one of
these into exit 2, so this file is the only way the farm worker can tell a
wedged seat from a recipe failure and restart the seat (solidworks-pool#238:
four exit-87 leaves on one idle, linked, dialog-free W5 seat, each reported
as a recipe failure). :func:`start` clears it, so a verdict describes the
LAST COM session of the leaf -- an 89 the farm re-ran past is not a verdict
on a later recipe failure. Unset (every local build), nothing is written.

Disable entirely with ``HARMONIC_COM_WATCHDOG=0``; disable just the idle
timeout with ``HARMONIC_COM_OP_TIMEOUT=0``.
"""

from __future__ import annotations

import contextlib
import enum
import json
import math
import os
import re
import threading
import time
from collections.abc import Callable, Iterator

import _telemetry

# The SolidWorks-health detection primitives (crash-handler scan + hung-window
# probe) live in the lifecycle library, next to start/stop/recover, so any
# consumer shares one definition of "is SolidWorks crashed or hung?". This
# module owns only the telemetry-idle timeout, the fatal exit contract, and the
# OTel abort recording — the harmonic-analyzer-specific glue that can't move.
try:
    from solidworks_mcp.adapters import sw_recovery as _sw_recovery
except Exception:  # noqa: BLE001 - lib is always present in the build venv; degrade safely
    _sw_recovery = None

EXIT_CRASH = 86
EXIT_OP_TIMEOUT = 87
EXIT_MODAL_DIALOG = 88
EXIT_SEAT_NOT_READY = 89

# The farm's seat-verdict contract (solidworks-pool ``agent/job_runner.py``
# reads it): where to write, and the document's schema tag.
SEAT_VERDICT_ENV = "HARMONIC_SEAT_VERDICT"
SEAT_VERDICT_SCHEMA = "harmonic-seat-verdict/1"
# Cross-process crash-poison path set by dodo._com_seat (#381) and pre-startup
# crash-PID baseline set before ensure_ready (#433).
CRASH_STATE_ENV = "HARMONIC_COM_CRASH_STATE"
BASELINE_CRASH_PIDS_ENV = "HARMONIC_WATCHDOG_BASELINE_CRASH_PIDS"


class SeatNotReady(SystemExit):
    """A seat that never finished starting: exit :data:`EXIT_SEAT_NOT_READY`.

    A ``SystemExit`` so ``run_build``'s ``except Exception`` cannot turn it
    into an ordinary exit 1, which ``dodo._exec_com`` reads as a recipe failure
    and does not retry. ``str()`` is the message; ``code`` is the exit status.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.code = EXIT_SEAT_NOT_READY
        # Raised, not ``_abort``ed, so this is where the verdict is recorded.
        _record_seat_verdict("seat-not-ready", EXIT_SEAT_NOT_READY)


# Swapped by the offline gate and by the root test session (conftest.py):
# the real one ends the process.
_hard_exit: Callable[[int], None] = os._exit

# How long a block that found its deadline fired waits for the timer's own
# exit (its abort record flushes first) before exiting from the block's thread
# instead: a flush that hangs must not park the gate forever.
_FIRED_EXIT_GRACE_S = 10.0
# Upper bound on best-effort ``_telemetry.shutdown()`` inside ``_abort()``: a
# wedged OTLP exporter must not block a fatal watchdog or deadline hard exit (#1774).
_ABORT_FLUSH_TIMEOUT_S = 5.0


class _Deadline(enum.Enum):
    """Who decides a :func:`deadline`'s outcome. Exactly one transition leaves
    ``ARMED``, under the deadline's lock: the timer's (``FIRED``) or the
    block's exit (``DISARMED``)."""

    ARMED = "armed"
    FIRED = "fired"
    DISARMED = "disarmed"


class _ExitOrigin(enum.Enum):
    """Where a hard exit originated, read by conftest's test-session exit guard (#3182)."""

    DEADLINE_MAIN_ACTIVE = "deadline_main_active"
    DEADLINE_OTHER = "deadline_other"
    WATCHDOG = "watchdog"


_exit_origin = threading.local()


def _disabled() -> bool:
    """The operator kill switch: ``HARMONIC_COM_WATCHDOG=0`` turns off EVERY
    watchdog hard exit -- the signal thread and any ``deadline`` alike."""
    return os.environ.get("HARMONIC_COM_WATCHDOG", "1").lower() in {"0", "off", "false"}


@contextlib.contextmanager
def deadline(
    seconds: float, *, reason: str, message: str, code: int, **fields: object
) -> Iterator[None]:
    """Abort the process with ``code`` if the block is still running after
    ``seconds`` -- the bound for a COM read that may never return.

    A Python-level timeout cannot interrupt a thread blocked inside a COM call,
    and the op-timeout signal waits 900 s, so a bounded wait around such a call
    needs its own clock: a daemon timer that records the abort on both channels
    (``_abort``: error log + ``watchdog.abort`` span, then flush) and
    hard-exits, exactly as the fatal signals do. The record is best-effort: a
    telemetry sink that raises still ends in the exit.

    Firing and leaving the block race; ``timer.cancel()`` cannot stop a
    callback already running. So whichever of the two claims the deadline
    first (see :class:`_Deadline`) decides: a timer that finds the block gone
    does nothing, and a block that finds the timer fired never returns -- it
    waits for the timer's exit, up to ``_FIRED_EXIT_GRACE_S``, then exits with
    ``code`` itself, so the caller cannot open a document meanwhile.
    With the kill switch set (``HARMONIC_COM_WATCHDOG=0``) it arms nothing: the
    block runs unbounded, as every other watchdog exit does in that mode.
    """
    if _disabled():
        yield
        return

    lock = threading.Lock()
    state = _Deadline.ARMED
    owner_thread = threading.current_thread()
    in_block = True
    exit_claimed = False
    exited = threading.Event()
    stop_failsafe = threading.Event()

    def _exit_once() -> None:
        nonlocal exit_claimed
        with lock:
            if exit_claimed:
                return
            exit_claimed = True
            origin_kind = (
                _ExitOrigin.DEADLINE_MAIN_ACTIVE
                if owner_thread is threading.main_thread() and in_block
                else _ExitOrigin.DEADLINE_OTHER
            )
        _exit_origin.kind = origin_kind
        _exit_origin.watchdog = None
        try:
            _hard_exit(code)
        finally:
            _exit_origin.kind = None
            _exit_origin.watchdog = None
            exited.set()

    def _failsafe() -> None:
        if not stop_failsafe.wait(_FIRED_EXIT_GRACE_S):
            _exit_once()

    def _expire() -> None:
        nonlocal state
        with lock:
            if state is not _Deadline.ARMED:
                return
            state = _Deadline.FIRED
        # Secondary hard-exit timer independent of both _abort() completion and
        # return from the guarded call (#1774).
        threading.Thread(
            target=_failsafe,
            name=f"com-deadline-failsafe-{reason}",
            daemon=True,
        ).start()
        try:
            _abort(reason, message, code, deadline_s=seconds, **fields)
        finally:
            stop_failsafe.set()
            _exit_once()

    timer = threading.Timer(seconds, _expire)
    timer.daemon = True
    timer.name = f"com-deadline-{reason}"
    timer.start()
    try:
        yield
    finally:
        with lock:
            in_block = False
            if state is _Deadline.ARMED:
                state = _Deadline.DISARMED
        timer.cancel()
        if state is _Deadline.FIRED:
            # The timer's exit normally ends the process inside this wait. If
            # its abort record stalls, exit from here instead. Only a stubbed
            # exit (the offline gate) gets past both, and even then the caller
            # must not carry on as if the gate had passed. Catch any late
            # KeyboardInterrupt emitted by conftest._refuse_watchdog_exit in
            # the window between _exit_once() releasing lock and setting
            # in_block = False so it never escapes finally (#3182).
            try:
                if not exited.wait(_FIRED_EXIT_GRACE_S):
                    _exit_once()
            except KeyboardInterrupt:
                if not exited.wait(_FIRED_EXIT_GRACE_S):
                    _exit_once()
            raise SystemExit(code)


DEFAULT_OP_TIMEOUT = 900.0
_POLL_INTERVAL = 15.0
_HUNG_WARN_INTERVAL = 300.0
# A modal box must survive this many consecutive polls before it is fatal.
_MODAL_CONFIRM_TICKS = 2
_MODAL_DIALOG_CLASS = "#32770"
_MODAL_DIALOG_TITLE = "SOLIDWORKS Design"
_SOLIDWORKS_YEAR_TITLE_RE = re.compile(r"^SOLIDWORKS\s+\d{4}$", re.IGNORECASE)
_SPLASH_TITLE = "splash"

# Gate for the process-wide ``start()``: the probes are Win32-only. Module-level
# so the offline gate can monkeypatch it and exercise start/stop off-Windows.
_WINDOWS = os.name == "nt"


def _warn(message: str, **fields: object) -> None:
    """A watchdog SELF-log. ``watchdog_signal=True`` exempts it from the
    activity heartbeat (``_telemetry._ActivityFilter``): the periodic
    hung-window warn must never reset the idle clock it is warning about,
    or a permanently wedged SolidWorks would warn forever and never time out.
    The same field also makes every watchdog record findable in ``logs.jsonl``
    with one filter (``attributes.watchdog_signal``)."""
    _telemetry.warn(message, watchdog_signal=True, **fields)


def _error(message: str, **fields: object) -> None:
    _telemetry.error(message, watchdog_signal=True, **fields)


def _info(message: str, **fields: object) -> None:
    _telemetry.info(message, watchdog_signal=True, **fields)


# Provenance of the seat this session drives, pushed in by ``_seat_forensics``
# after connect via ``_session.run_build`` (pushed rather than imported).
# A fatal watchdog signal is the one failure that leaves no build-side record at
# all -- the process is gone before any handler runs -- so the abort must name
# the seat it killed, or "SolidWorks crashed" stays unattributable to a pid,
# a Windows session or a seat uptime.
_seat_fields: dict[str, object] = {}


def set_seat_provenance(fields: dict[str, object]) -> None:
    """Record the ``seat_*`` provenance to attach to any later abort."""
    global _seat_fields
    _seat_fields = {
        key: value for key, value in fields.items() if key.startswith("seat_")
    }


# One writer at a time: an abort can race ``start()``'s clear (a re-run after
# 89) or a second abort from another monitor thread, and the shared
# ``.partial`` sibling must not be interleaved.
_verdict_lock = threading.Lock()


def _record_seat_verdict(reason: str, code: int, **fields: object) -> None:
    """Write the seat verdict to ``HARMONIC_SEAT_VERDICT``, if a pool asked.

    Best-effort and first: it runs on the way to a hard exit, so it must never
    raise and must not wait behind a telemetry flush. Written to a sibling and
    renamed, so a reader never sees half a document.
    """
    target = os.environ.get(SEAT_VERDICT_ENV)
    if not target:
        return
    seat = _seat_fields  # one snapshot: set_seat_provenance rebinds it
    pid = seat.get("seat_pid")
    last_op = fields.get("last_op")
    idle = fields.get("idle_s")
    verdict = {
        "schema": SEAT_VERDICT_SCHEMA,
        "exit_code": code,
        "reason": reason,
        "seat_pid": pid if type(pid) is int else None,
        "seat_started_epoch_s": seat.get("seat_started_epoch_s"),
        "last_op": last_op if isinstance(last_op, str) else None,
        "idle_s": idle if type(idle) is int else None,
    }
    with _verdict_lock, contextlib.suppress(Exception):
        partial = f"{target}.partial"
        with open(partial, "w", encoding="utf-8") as handle:
            json.dump(verdict, handle)
        os.replace(partial, target)


def _clear_seat_verdict() -> None:
    """Drop a verdict an earlier COM session of this leaf recorded."""
    target = os.environ.get(SEAT_VERDICT_ENV)
    if target:
        with _verdict_lock, contextlib.suppress(OSError):
            os.remove(target)


def _record_seat_crash_poison(reason: str, code: int, **fields: object) -> None:
    """Persist crash state beside the seat lock so waiting workers stop (#381).

    Best-effort and non-blocking: runs right before telemetry flush and
    ``os._exit(86)`` when ``HARMONIC_COM_CRASH_STATE`` was set by
    ``dodo._com_seat``.
    """
    if code != EXIT_CRASH:
        return
    target = os.environ.get(CRASH_STATE_ENV)
    if not target:
        return
    with contextlib.suppress(Exception):
        import _sw_lifecycle

        raw_pids = fields.get("crash_pids")
        if isinstance(raw_pids, (list, set, tuple)):
            crash_pids = [int(p) for p in raw_pids]
        else:
            crash_pids = sorted(_crash_pids())
        seat = _seat_fields
        pid = seat.get("seat_pid")
        started = seat.get("seat_started_epoch_s")
        _sw_lifecycle.record_seat_crash(
            target,
            reason=reason,
            exit_code=code,
            crash_pids=crash_pids,
            label=os.environ.get("HARMONIC_COM_SEAT", ""),
            seat_pid=pid if type(pid) is int else None,
            seat_started_epoch_s=float(started) if isinstance(started, (int, float)) else None,
        )


def _poisoned_crash_pids() -> set[int]:
    """Crash PIDs belonging to an actively poisoned seat generation (#381).

    Never baselined as stale if a COM subprocess starts while the poison is active.
    """
    target = os.environ.get(CRASH_STATE_ENV)
    if not target:
        return set()
    with contextlib.suppress(Exception):
        import _sw_lifecycle

        status, record = _sw_lifecycle.evaluate_seat_crash(target)
        if status is _sw_lifecycle.SeatCrashStatus.POISONED and record is not None:
            return {int(p) for p in record.get("crash_pids", [])}
    return set()


def _flush_telemetry() -> None:
    """Run ``_telemetry.shutdown()`` best-effort within ``_ABORT_FLUSH_TIMEOUT_S``.

    A stalled OTLP exporter during shutdown must not keep a fatal watchdog or
    deadline exit from terminating the process (#1774).
    """
    def _run() -> None:
        with contextlib.suppress(Exception):
            _telemetry.shutdown()

    flush = threading.Thread(
        target=_run,
        name="watchdog-telemetry-flush",
        daemon=True,
    )
    flush.start()
    flush.join(_ABORT_FLUSH_TIMEOUT_S)


def _abort(reason: str, message: str, code: int, **fields: object) -> None:
    """Record a fatal watchdog signal on BOTH telemetry channels, then flush.

    The error log (tagged ``watchdog_signal``) is the human-facing line; the
    ``watchdog.abort`` ERROR span makes the abort visible in ``traces.jsonl``
    too -- the watchdog thread has no ambient span context, so without an
    explicit span a fatal exit would leave no trace-side record at all. Both
    carry the same structured attrs (reason / idle_s / last_op / exit code),
    so either channel alone reconstructs what happened. The seat verdict file
    (:func:`_record_seat_verdict`) and seat crash poison
    (:func:`_record_seat_crash_poison`) are written before either."""
    _record_seat_verdict(reason, code, **fields)
    _record_seat_crash_poison(reason, code, **fields)
    telemetry_fields = {k: v for k, v in fields.items() if k != "crash_pids"}
    _error(message, reason=reason, exit_code=code, **_seat_fields, **telemetry_fields)
    with contextlib.suppress(Exception):
        with _telemetry.span(
            "watchdog.abort",
            reason=reason,
            exit_code=code,
            **_seat_fields,
            **telemetry_fields,
        ) as sp:
            sp.set_status(
                _telemetry.Status(_telemetry.StatusCode.ERROR, f"{reason}: {message}")
            )
    _flush_telemetry()

# --------------------------------------------------------------------------- #
# SolidWorks-health probes — delegated to the lifecycle library. Each is        #
# best-effort (benign answer on any error / when the lib is unavailable), so a  #
# probe glitch never takes down a healthy build.                                #
# --------------------------------------------------------------------------- #


def _crash_pids() -> set[int]:
    """Pids of SolidWorks' crash-report handler (``sldexitapp.exe``); a NEW one
    means a crash. Delegated to ``sw_recovery.crash_report_pids``."""
    if _sw_recovery is None:
        return set()
    return _sw_recovery.crash_report_pids()


def _sw_window_hung() -> bool:
    """True when a visible ``sldworks.exe`` top-level window fails IsHungAppWindow.
    Delegated to ``sw_recovery.is_sldworks_window_hung``."""
    if _sw_recovery is None:
        return False
    return _sw_recovery.is_sldworks_window_hung()


def _is_blocking_modal_title(title: str) -> bool:
    """True for ``SOLIDWORKS Design`` or version-stamped ``SOLIDWORKS <year>``."""
    stripped = title.strip()
    return stripped == _MODAL_DIALOG_TITLE or bool(
        _SOLIDWORKS_YEAR_TITLE_RE.fullmatch(stripped)
    )


def _seat_modal_dialog() -> tuple[int, str] | None:
    """``(hwnd, text)`` of a modal message box blocking the SolidWorks seat, or
    ``None``. The hwnd lets the watchdog count consecutive sightings of the SAME
    box (two different transient boxes on consecutive polls are not one
    persistent one).

    Signature (Win32, no UI Automation): a visible ``#32770`` window titled
    exactly "SOLIDWORKS Design", owned by an ``sldworks.exe`` process, whose
    OWNER window is disabled (a modal child is up) and is not the start-up
    ``splash`` (the .NET wedge the lifecycle library recovers at start). The
    crash-report dialog has the same class + title but belongs to
    ``sldexitapp.exe``, so the pid test excludes it. The message text is read
    off every child control: a plain MessageBox exposes it on ``Static``
    children (the low-memory box did), and other controls add ``[class] text``
    (a button's caption names the choice offered). A DirectUI body, the
    TaskDialog kind, has no window text, so the box then reports its child
    classes instead -- still fatal, but the box can be told apart
    (cone-gear, c85a21ec4, logged only "(no readable text)"). Best-effort:
    ``None`` off-Windows, without the lib, or on any error.
    """
    if not _WINDOWS or _sw_recovery is None:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        sw_pids = _sw_recovery.pids_of_image(_sw_recovery.SW_MAIN_PROCESS)
        if not sw_pids:
            return None
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        enum_fn = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [enum_fn, wintypes.LPARAM]
        user32.EnumChildWindows.argtypes = [wintypes.HWND, enum_fn, wintypes.LPARAM]
        user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetWindow.restype = wintypes.HWND
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowEnabled.argtypes = [wintypes.HWND]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

        def text(h) -> str:
            n = user32.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(h, b, n + 1)
            return b.value

        def klass(h) -> str:
            b = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(h, b, 256)
            return b.value

        found: list[tuple[int, str]] = []

        @enum_fn
        def on_window(h, _):
            if not user32.IsWindowVisible(h) or klass(h) != _MODAL_DIALOG_CLASS:
                return True
            title = text(h)
            if not _is_blocking_modal_title(title):
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value not in sw_pids:
                return True
            owner = user32.GetWindow(h, 4)  # GW_OWNER
            is_year_title = bool(_SOLIDWORKS_YEAR_TITLE_RE.fullmatch(title.strip()))
            if is_year_title:
                # Version-stamped modals (e.g. "SOLIDWORKS 2026" Graphics Issue)
                # can be standalone (owner == 0) or modal over a disabled owner.
                if owner and (user32.IsWindowEnabled(owner) or text(owner) == _SPLASH_TITLE):
                    return True
            elif not owner or user32.IsWindowEnabled(owner) or text(owner) == _SPLASH_TITLE:
                return True
            parts: list[str] = []
            classes: dict[str, int] = {}

            @enum_fn
            def on_child(c, _):
                cls = klass(c)
                classes[cls] = classes.get(cls, 0) + 1
                t = text(c).strip()
                if t:
                    parts.append(t if cls == "Static" else f"[{cls}] {t}")
                return True

            user32.EnumChildWindows(h, on_child, 0)
            inventory = ", ".join(
                f"{cls} x{count}" if count > 1 else cls for cls, count in sorted(classes.items())
            )
            found.append(
                (
                    int(h),
                    " ".join(parts) or f"(no readable text; children: {inventory or 'none'})",
                )
            )
            return False

        user32.EnumWindows(on_window, 0)
        return found[0] if found else None
    except Exception:  # noqa: BLE001 - a probe glitch must never take down a healthy build
        return None


# --------------------------------------------------------------------------- #
# The watchdog proper. Probes/clock/exit are injectable so the offline gate    #
# (check:watchdog, test_watchdog.py) drives every branch without SolidWorks.   #
# --------------------------------------------------------------------------- #


class Watchdog:
    def __init__(
        self,
        *,
        op_timeout: float = DEFAULT_OP_TIMEOUT,
        poll_interval: float = _POLL_INTERVAL,
        hung_warn_interval: float = _HUNG_WARN_INTERVAL,
        crash_pids: Callable[[], set[int]] | None = None,
        baseline_crash_pids: set[int] | frozenset[int] | None = None,
        hung_probe: Callable[[], bool] | None = None,
        dialog_probe: Callable[[], tuple[int, str] | None] | None = None,
        modal_confirm_ticks: int = _MODAL_CONFIRM_TICKS,
        activity: Callable[[], float] = _telemetry.last_activity,
        exit_fn: Callable[[int], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not math.isfinite(poll_interval) or poll_interval <= 0:
            raise ValueError(
                f"poll_interval must be finite and positive, got {poll_interval!r}"
            )
        self.op_timeout = op_timeout
        self.poll_interval = poll_interval
        self.hung_warn_interval = hung_warn_interval
        self._crash_pids = (
            crash_pids if crash_pids is not None else lambda: _crash_pids()
        )
        self._hung_probe = (
            hung_probe if hung_probe is not None else lambda: _sw_window_hung()
        )
        self._dialog_probe = (
            dialog_probe if dialog_probe is not None else lambda: _seat_modal_dialog()
        )
        self.modal_confirm_ticks = max(1, int(modal_confirm_ticks))
        self._modal_ticks = 0
        self._modal_hwnd: int | None = None
        self._activity = activity
        # The default resolves ``_hard_exit`` per call, like ``deadline``: a
        # default bound to ``os._exit`` at definition time would bypass the
        # module's one swappable exit, which the test session replaces.
        self._exit = exit_fn if exit_fn is not None else lambda code: _hard_exit(code)
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_hung_warn = -float("inf")
        self._hung_since: float | None = None
        # A dialog already up when we start is a leftover from a PREVIOUS crash;
        # the user may be running a healthy new SolidWorks beside it. Baseline
        # those pids so only a NEW sldexitapp is treated as OUR crash -- UNLESS
        # an explicit pre-startup baseline was supplied (so a crash during
        # ensure_ready is never baselined as stale) or those pids belong to an
        # actively poisoned seat generation (#381).
        if baseline_crash_pids is not None:
            self._baseline_crash_pids = set(baseline_crash_pids) - _poisoned_crash_pids()
        else:
            self._baseline_crash_pids = set(self._crash_pids()) - _poisoned_crash_pids()
        if self._baseline_crash_pids:
            _warn(
                "stale SolidWorks crash dialog present at watchdog start "
                f"(sldexitapp pids {sorted(self._baseline_crash_pids)}) -- "
                "ignoring it; only a NEW crash dialog aborts this task"
            )

    def check_fresh_crash(self) -> str | None:
        """Abort immediately if a non-baselined ``sldexitapp.exe`` is running."""
        fresh_crash = self._crash_pids() - self._baseline_crash_pids
        if not fresh_crash:
            return None
        idle = max(0.0, self._clock() - self._activity())
        last_op = _telemetry.last_activity_op()
        _abort(
            "crash",
            "SolidWorks CRASHED: crash-report handler sldexitapp.exe is "
            f"running (pids {sorted(fresh_crash)}, dialog 'SOLIDWORKS "
            f"Design') -- aborting COM task (exit {EXIT_CRASH}); last "
            f"activity {idle:.0f}s ago: {last_op}",
            EXIT_CRASH,
            pids=str(sorted(fresh_crash)),
            crash_pids=sorted(fresh_crash),
            idle_s=round(idle),
            last_op=last_op,
        )
        self._exit(EXIT_CRASH)
        return "crash"

    def tick(self) -> str | None:
        """One evaluation of all signals. Returns which signal fired (tests)."""
        if self.check_fresh_crash() == "crash":
            return "crash"

        idle = self._clock() - self._activity()
        last_op = _telemetry.last_activity_op()

        dialog = self._dialog_probe()
        if dialog is not None:
            hwnd, dialog = dialog
            if hwnd != self._modal_hwnd:
                # a different box than last poll: start its own count
                self._modal_hwnd = hwnd
                self._modal_ticks = 0
            self._modal_ticks += 1
            if self._modal_ticks >= self.modal_confirm_ticks:
                _abort(
                    "modal-dialog",
                    f"SolidWorks MODAL DIALOG is blocking the seat: {dialog!r} -- no "
                    "COM call completes until a human clicks, and SolidWorks' own "
                    "low-memory warning precedes a crash, so the safe recovery is "
                    "kill + relaunch (doit retries the task) -- aborting COM task "
                    f"(exit {EXIT_MODAL_DIALOG}); last activity {idle:.0f}s ago: {last_op}",
                    EXIT_MODAL_DIALOG,
                    dialog_text=dialog,
                    idle_s=round(idle),
                    last_op=last_op,
                )
                self._exit(EXIT_MODAL_DIALOG)
                return "modal-dialog"
            _warn(
                f"SolidWorks modal dialog up: {dialog!r} -- fatal if still up next "
                f"poll ({self._modal_ticks}/{self.modal_confirm_ticks})",
                dialog_text=dialog,
                idle_s=round(idle),
                last_op=last_op,
            )
            return "modal-pending"
        self._modal_ticks = 0
        self._modal_hwnd = None

        if self.op_timeout > 0 and idle > self.op_timeout:
            _abort(
                "op-timeout",
                f"COM operation timed out: no telemetry activity for {idle:.0f}s "
                f"(> HARMONIC_COM_OP_TIMEOUT={self.op_timeout:.0f}s; longest "
                f"healthy single op on record is ~230s) -- SolidWorks is wedged "
                f"inside: {last_op} -- aborting COM task (exit {EXIT_OP_TIMEOUT})",
                EXIT_OP_TIMEOUT,
                idle_s=round(idle),
                timeout_s=round(self.op_timeout),
                last_op=last_op,
            )
            self._exit(EXIT_OP_TIMEOUT)
            return "timeout"

        if self._hung_probe():
            now = self._clock()
            if self._hung_since is None:
                self._hung_since = now
            if now - self._last_hung_warn >= self.hung_warn_interval:
                self._last_hung_warn = now
                _warn(
                    f"SolidWorks window not responding for {now - self._hung_since:.0f}s "
                    f"(idle {idle:.0f}s, in: {last_op}) -- normal while resolving "
                    f"complex geometry; the op timeout aborts at {self.op_timeout:.0f}s",
                    hung_s=round(now - self._hung_since),
                    idle_s=round(idle),
                    last_op=last_op,
                )
            return "hung"

        if self._hung_since is not None:
            # Episode over -- close the loop so a log reader can bound every
            # hung window without inferring it from warn silence.
            _info(
                f"SolidWorks window responsive again after "
                f"{self._clock() - self._hung_since:.0f}s hung",
                hung_s=round(self._clock() - self._hung_since),
            )
            self._hung_since = None
            self._last_hung_warn = -float("inf")
        return None

    def _loop(self) -> None:
        _exit_origin.kind = _ExitOrigin.WATCHDOG
        _exit_origin.watchdog = self
        try:
            while not self._stop.wait(self.poll_interval):
                with contextlib.suppress(Exception):
                    self.tick()
        finally:
            _exit_origin.kind = None
            _exit_origin.watchdog = None

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._loop, name="com-watchdog", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


_active: Watchdog | None = None


def _parse_op_timeout() -> float:
    raw = os.environ.get("HARMONIC_COM_OP_TIMEOUT")
    if raw is None or not raw.strip():
        return DEFAULT_OP_TIMEOUT
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_OP_TIMEOUT
    if not math.isfinite(value) or value < 0:
        return DEFAULT_OP_TIMEOUT
    return value


def _parse_poll_interval(op_timeout: float) -> float:
    raw = os.environ.get("HARMONIC_COM_POLL_INTERVAL")
    if raw is None or not raw.strip():
        poll = _POLL_INTERVAL
    else:
        try:
            poll = float(raw)
        except ValueError:
            _warn(
                f"invalid HARMONIC_COM_POLL_INTERVAL={raw!r} -- falling back to "
                f"{_POLL_INTERVAL}s"
            )
            poll = _POLL_INTERVAL
        else:
            if not math.isfinite(poll) or poll <= 0:
                _warn(
                    f"non-positive HARMONIC_COM_POLL_INTERVAL={raw!r} -- falling "
                    f"back to {_POLL_INTERVAL}s"
                )
                poll = _POLL_INTERVAL
    if op_timeout > 0 and poll > op_timeout:
        _warn(
            f"HARMONIC_COM_POLL_INTERVAL={poll:g}s exceeds op timeout "
            f"{op_timeout:g}s -- capping poll interval to {op_timeout:g}s"
        )
        poll = op_timeout
    return poll


def _parse_baseline_crash_pids() -> set[int] | None:
    """Parse ``HARMONIC_WATCHDOG_BASELINE_CRASH_PIDS`` if supplied by dodo."""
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


def start() -> Watchdog | None:
    """Start the process-wide watchdog (idempotent). Call right before the COM
    session opens (``run_build`` does); ``stop()`` it once the session closes so
    a long SolidWorks-free tail (pure-python post-processing) can't trip the
    idle timeout. Returns ``None`` when disabled (``HARMONIC_COM_WATCHDOG=0``)
    or off-Windows."""
    global _active
    # Unconditionally first: the verdict file describes the latest session.
    _clear_seat_verdict()
    if not _WINDOWS:
        return None
    if _disabled():
        return None
    if _active is not None:
        return _active
    timeout = _parse_op_timeout()
    # Poll cadence is the detection granularity: an op timeout is only noticed on
    # a tick, so validate positive/finite and cap poll <= timeout (#433).
    poll = _parse_poll_interval(timeout)
    baseline = _parse_baseline_crash_pids()
    dog = Watchdog(
        op_timeout=timeout,
        poll_interval=poll,
        baseline_crash_pids=baseline,
    )
    # If SolidWorks already crashed during ensure_ready() or the seat is
    # poisoned from the previous holder (#381/#433), abort immediately before
    # sw.connect instead of waiting one poll interval or blocking to op timeout.
    dog.check_fresh_crash()
    _active = dog
    _active.start()
    # One armed line per COM session so any post-hoc read of logs.jsonl can
    # tell whether -- and with what limits -- the session was protected.
    _info(
        f"COM watchdog armed: crash detect (sldexitapp.exe), modal-dialog "
        f"detect ({_active.modal_confirm_ticks} polls), op timeout "
        f"{timeout:.0f}s, poll {_active.poll_interval:.0f}s, hung-window "
        f"warns throttled to {_active.hung_warn_interval:.0f}s",
        timeout_s=round(timeout),
        poll_s=round(_active.poll_interval),
        baseline_crash_pids=str(sorted(_active._baseline_crash_pids)),
    )
    return _active


def stop() -> None:
    global _active
    if _active is not None:
        _active.stop()
        _active = None

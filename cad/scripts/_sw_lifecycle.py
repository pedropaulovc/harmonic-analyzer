"""Ensure SolidWorks is running and connector-ready before a COM session.

Wraps ``solidworks_mcp.adapters.sw_recovery`` with repo policy and
``build-infra`` telemetry spans. Driven from ``dodo.py`` (not COM subprocesses):
``ensure_ready()`` runs once per worker before the first COM task;
``force_recover()`` unconditionally stops/restarts SolidWorks between retries
after watchdog exits (86/87/88) or disconnects.

Set ``HARMONIC_SW_AUTOSTART=0`` to opt out, or ``HARMONIC_SW_CONNECT_TIMEOUT``
(seconds) to tune the connect wait.
"""

from __future__ import annotations

import os

import _telemetry

_DISABLE_ENV = "HARMONIC_SW_AUTOSTART"
_CONNECT_TIMEOUT_ENV = "HARMONIC_SW_CONNECT_TIMEOUT"
# Cold 3DEXPERIENCE starts measured ~420 s to become COM-attachable (2026-07-28:
# 307/309 s + 110/114 s across two crash recoveries). 900 s matches the watchdog
# op timeout and gives ~2x headroom.
_DEFAULT_CONNECT_TIMEOUT = 900.0
# Post-recovery grace window (1/3 of connect budget = 300 s; see wait_until_ready).
_READY_GRACE_FRACTION = 1.0 / 3.0
# Callers compare force_recover's return value against CONNECTED_STATE instead
# of re-probing is_connected(), which would re-raise detect_state() failures.
CONNECTED_STATE = "connected"
_INFRA = _telemetry.BUILD_INFRA_SERVICE


def _disabled() -> bool:
    return os.environ.get(_DISABLE_ENV, "1").strip().lower() in ("0", "false", "no", "off")


def _connect_timeout() -> float:
    try:
        return float(os.environ.get(_CONNECT_TIMEOUT_ENV, _DEFAULT_CONNECT_TIMEOUT))
    except ValueError:
        return _DEFAULT_CONNECT_TIMEOUT


def ensure_ready() -> str:
    """Bring SolidWorks to a connected state before a COM session.

    Returns the final :class:`SolidWorksState` value (a string). Best-effort: any
    failure is logged and swallowed so the caller still proceeds to
    ``adapter.connect()`` (which has its own attach/launch path and the watchdog
    behind it) instead of turning autostart into a new hard failure mode.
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
            state = sw_recovery.detect_state()
            span.set_attribute("initial_state", state.value)
            _telemetry.info(f"[sw] ensure_ready: state={state.value}")

            if state is SolidWorksState.CONNECTED:
                span.set_attribute("action", "none")
                span.set_attribute("final_state", state.value)
                return state.value

            timeout = _connect_timeout()
            if state is SolidWorksState.STARTING:
                span.set_attribute("action", "wait")
                _wait(sw_recovery, timeout)
            elif state is SolidWorksState.NOT_RUNNING:
                span.set_attribute("action", "start")
                _start(sw_recovery, timeout)
            else:  # DOTNET_SPLASH_WEDGE, RUNNING_DISCONNECTED
                span.set_attribute("action", "recover")
                _telemetry.warn(f"[sw] recovering SolidWorks from state={state.value}")
                _recover(sw_recovery, timeout)

            final = sw_recovery.detect_state()
            span.set_attribute("final_state", final.value)
            if final is SolidWorksState.CONNECTED:
                _telemetry.success(f"[sw] ready (state={final.value})")
            else:
                _telemetry.warn(f"[sw] still not connected after ensure_ready (state={final.value})")
            return final.value
        except Exception as exc:  # noqa: BLE001 - autostart must never harden into a new failure
            _telemetry.error(f"[sw] ensure_ready failed ({exc}); proceeding to connect anyway",
                             exc_info=True)
            return "error"


def is_connected() -> bool:
    """True when SolidWorks is running and the connector reports loaded."""
    from solidworks_mcp.adapters import sw_recovery
    from solidworks_mcp.adapters.sw_recovery import SolidWorksState

    return sw_recovery.detect_state() is SolidWorksState.CONNECTED


def force_recover() -> str:
    """Unconditionally kill ``sldexitapp.exe``, stop SolidWorks, relaunch, and wait for connect.

    Does not trust ``detect_state()`` because a crashed SolidWorks zombie can
    still read ``CONNECTED``. Best-effort; returns the final state string.
    """
    from solidworks_mcp.adapters import sw_recovery

    timeout = _connect_timeout()
    with _telemetry.span("sw.force_recover", service=_INFRA) as span:
        try:
            _kill_crash_handler()
            with _telemetry.span("sw.stop", service=_INFRA):
                _telemetry.event("sw.stop")
                sw_recovery.stop_solidworks()
            _start(sw_recovery, timeout)
            final = sw_recovery.detect_state().value
            span.set_attribute("final_state", final)
            return final
        except Exception as exc:  # noqa: BLE001 - recovery must not harden into a new failure
            _telemetry.error(f"[sw] force_recover failed ({exc})", exc_info=True)
            return "error"


def wait_until_ready() -> str:
    """Wait a short grace window (``_READY_GRACE_FRACTION`` of connect budget) after ``force_recover``.

    Caps extra wait on a dead seat to one grace window per retry instead of a
    second full 900 s budget. Best-effort; returns the final state string.
    """
    from solidworks_mcp.adapters import sw_recovery

    grace = _connect_timeout() * _READY_GRACE_FRACTION
    with _telemetry.span("sw.wait_ready", service=_INFRA) as span:
        span.set_attribute("grace_s", grace)
        try:
            _wait(sw_recovery, grace)
        except Exception as exc:  # noqa: BLE001 - recovery must never fail the build
            _telemetry.warn(f"[sw] wait_until_ready gave up after {grace:.0f}s ({exc})")
            # Emit an explicit event so traces distinguish abandoned grace waits.
            _telemetry.event("sw.grace_abandoned", grace_s=grace, reason=str(exc))
        final = _state_value(sw_recovery)
        span.set_attribute("final_state", final)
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
            capture_output=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        pass


def _wait(sw_recovery, timeout: float) -> None:
    with _telemetry.span("sw.wait_connected", service=_INFRA):
        sw_recovery.wait_until_connected(timeout=timeout)


def _start(sw_recovery, timeout: float) -> None:
    with _telemetry.span("sw.start", service=_INFRA):
        _telemetry.event("sw.start", via="connector-launch")
        if sw_recovery.start_solidworks():
            sw_recovery.wait_until_connected(timeout=timeout)


def _recover(sw_recovery, timeout: float) -> None:
    with _telemetry.span("sw.stop", service=_INFRA):
        _telemetry.event("sw.stop")
        sw_recovery.stop_solidworks()
    _start(sw_recovery, timeout)

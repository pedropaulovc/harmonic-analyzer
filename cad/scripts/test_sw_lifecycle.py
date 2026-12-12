"""Offline contract for SolidWorks lifecycle & recovery (#381, #433, #453).

Pins:
- #453: generalised post-launch ``#32770`` modal detection (including
  version-stamped ``SOLIDWORKS <year>`` "Graphics Issue" modals) and safe
  ``Cancel``-only dismissal (never clicking ``Disable Enhanced Graphics
  Performance`` or ``Launch Rx System Diagnostics``).
- #433: launch-time ``.NET`` splash wedge recovery retry in ``ensure_ready``,
  ``sw.wait_connected`` sibling span on ``NOT_RUNNING``/recover paths, ERROR
  status recorded on spans for swallowed lifecycle exceptions, and active
  zombie-crash discrimination vs unrelated older crash dialogs.
- #381: cross-process seat crash poison evaluation (poisoned on exit/zombie,
  cleared after manual relaunch, and cleared when a verified healthy new
  SolidWorks generation runs beside an unrelated old crash dialog).
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from types import SimpleNamespace

import pytest

import _sw_lifecycle
from solidworks_mcp.adapters import sw_recovery
from solidworks_mcp.adapters.sw_recovery import (
    DialogControl,
    SolidWorksState,
    StartupDialog,
    StartupDialogKind,
)


# --------------------------------------------------------------------------- #
# #453: post-launch modal classification, Cancel-only dismissal, wait/detect  #
# --------------------------------------------------------------------------- #


def _graphics_issue_dialog(
    *,
    title: str = "SOLIDWORKS 2026",
    hwnd: int = 0x9001,
    with_buttons: bool = True,
) -> StartupDialog:
    if with_buttons:
        controls = (
            DialogControl(0x101, "Button", "Launch Rx System Diagnostics", 1001),
            DialogControl(0x102, "Button", "Disable Enhanced Graphics Performance", 1002),
            DialogControl(0x103, "Button", "&Cancel", 2),
        )
    else:
        controls = (
            DialogControl(0x200, "Static", "Graphics Issue detected on startup", 0),
            DialogControl(0x201, "DirectUIHWND", "", 0),
        )
    dialog = sw_recovery._classify_startup_dialog(
        hwnd=hwnd,
        pid=44808,
        title=title,
        owner_hwnd=0,
        owner_title="",
        owner_enabled=False,
        controls=controls,
    )
    assert dialog is not None
    return dialog


def test_classify_startup_dialog_detects_dotnet_wedge_graphics_issue_and_unknown() -> None:
    dotnet = sw_recovery._classify_startup_dialog(
        hwnd=0x1000,
        pid=100,
        title="SOLIDWORKS Design",
        owner_hwnd=0x999,
        owner_title="splash",
        owner_enabled=False,
        controls=(DialogControl(0x1001, "Button", "OK", 1),),
    )
    assert dotnet is not None
    assert dotnet.kind is StartupDialogKind.DOTNET_SPLASH_WEDGE

    for year_title in ("SOLIDWORKS 2026", "SOLIDWORKS 2027"):
        gfx = _graphics_issue_dialog(title=year_title, with_buttons=True)
        assert gfx.kind is StartupDialogKind.GRAPHICS_ISSUE
        assert gfx.cancel_button is not None
        assert gfx.cancel_button.hwnd == 0x103

    gfx_directui = _graphics_issue_dialog(title="SOLIDWORKS 2026", with_buttons=False)
    assert gfx_directui.kind is StartupDialogKind.GRAPHICS_ISSUE
    assert gfx_directui.cancel_button is None

    unknown = sw_recovery._classify_startup_dialog(
        hwnd=0x2000,
        pid=100,
        title="SOLIDWORKS Design",
        owner_hwnd=0x888,
        owner_title="SOLIDWORKS",
        owner_enabled=False,
        controls=(
            DialogControl(0x2001, "Static", "Critically low on committed memory", 0),
            DialogControl(0x2002, "Button", "&Yes", 6),
            DialogControl(0x2003, "Button", "&No", 7),
        ),
    )
    assert unknown is not None
    assert unknown.kind is StartupDialogKind.UNKNOWN_MODAL

    # Modeless tool dialog with an enabled owner is ignored.
    modeless = sw_recovery._classify_startup_dialog(
        hwnd=0x3000,
        pid=100,
        title="Properties",
        owner_hwnd=0x888,
        owner_title="SOLIDWORKS",
        owner_enabled=True,
        controls=(),
    )
    assert modeless is None

    # Unowned #32770 windows with unrelated titles (e.g. Welcome / floating UI)
    # must NOT be classified as UNKNOWN_MODAL.
    for unrelated_title in ("Welcome - SOLIDWORKS", "Properties", ""):
        assert (
            sw_recovery._classify_startup_dialog(
                hwnd=0x3100,
                pid=100,
                title=unrelated_title,
                owner_hwnd=0,
                owner_title="",
                owner_enabled=False,
                controls=(),
            )
            is None
        )

    # Unowned "SOLIDWORKS Design" (no disabled owner) is not matched, mirroring
    # _watchdog._seat_modal_dialog.
    assert (
        sw_recovery._classify_startup_dialog(
            hwnd=0x3200,
            pid=100,
            title="SOLIDWORKS Design",
            owner_hwnd=0,
            owner_title="",
            owner_enabled=False,
            controls=(),
        )
        is None
    )

    # Modeless SOLIDWORKS <year> dialog with an enabled owner is skipped.
    assert (
        sw_recovery._classify_startup_dialog(
            hwnd=0x3300,
            pid=100,
            title="SOLIDWORKS 2026",
            owner_hwnd=0x888,
            owner_title="SOLIDWORKS",
            owner_enabled=True,
            controls=(
                DialogControl(0x3301, "Static", "Graphics Issue", 0),
                DialogControl(0x3302, "Button", "&Cancel", 2),
            ),
        )
        is None
    )

    # Splash-owned non-wedge SOLIDWORKS <year> dialog is skipped.
    assert (
        sw_recovery._classify_startup_dialog(
            hwnd=0x3400,
            pid=100,
            title="SOLIDWORKS 2026",
            owner_hwnd=0x999,
            owner_title="splash",
            owner_enabled=False,
            controls=(
                DialogControl(0x3401, "Static", "Graphics Issue", 0),
                DialogControl(0x3402, "Button", "&Cancel", 2),
            ),
        )
        is None
    )

    # Non-Graphics-Issue SOLIDWORKS <year> modal with Cancel button or bare
    # DirectUIHWND must stay UNKNOWN_MODAL (never auto-clicked).
    non_graphics_cancel = sw_recovery._classify_startup_dialog(
        hwnd=0x3500,
        pid=100,
        title="SOLIDWORKS 2026",
        owner_hwnd=0,
        owner_title="",
        owner_enabled=False,
        controls=(
            DialogControl(0x3501, "Static", "Save changes to Part1?", 0),
            DialogControl(0x3502, "Button", "&Yes", 6),
            DialogControl(0x3503, "Button", "&Cancel", 2),
        ),
    )
    assert non_graphics_cancel is not None
    assert non_graphics_cancel.kind is StartupDialogKind.UNKNOWN_MODAL

    bare_directui = sw_recovery._classify_startup_dialog(
        hwnd=0x3600,
        pid=100,
        title="SOLIDWORKS 2026",
        owner_hwnd=0,
        owner_title="",
        owner_enabled=False,
        controls=(DialogControl(0x3601, "DirectUIHWND", "", 0),),
    )
    assert bare_directui is not None
    assert bare_directui.kind is StartupDialogKind.UNKNOWN_MODAL


def test_dismiss_startup_dialog_clicks_only_cancel_never_disable_graphics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posted: list[tuple[int, int, int, int]] = []
    fake_user32 = SimpleNamespace(
        PostMessageW=lambda hwnd, msg, wparam, lparam: (
            posted.append((hwnd, msg, wparam, lparam)),
            1,
        )[1]
    )
    monkeypatch.setattr(sw_recovery.os, "name", "nt")
    monkeypatch.setattr(sw_recovery, "_declared_user32", lambda: fake_user32)

    # Standard Graphics Issue dialog with three buttons: MUST post WM_COMMAND
    # to dialog.hwnd for Cancel (control_id=2, lParam=cancel_button.hwnd),
    # never BM_CLICK on an inactive button and never touching 0x101/0x102.
    gfx = _graphics_issue_dialog(hwnd=0x9001, with_buttons=True)
    assert sw_recovery.dismiss_startup_dialog(gfx) is True
    assert posted == [(0x9001, sw_recovery._WM_COMMAND, 2, 0x103)]
    assert all(lparam not in (0x101, 0x102) for *_h, lparam in posted)

    # DirectUI-only Graphics Issue TaskDialog: MUST post WM_COMMAND IDCANCEL (2).
    posted.clear()
    gfx_directui = _graphics_issue_dialog(hwnd=0x9002, with_buttons=False)
    assert sw_recovery.dismiss_startup_dialog(gfx_directui) is True
    assert posted == [(0x9002, sw_recovery._WM_COMMAND, sw_recovery._IDCANCEL, 0)]

    # Refuses to dismiss .NET splash wedge or unknown modals.
    posted.clear()
    dotnet = StartupDialog(
        hwnd=0x1000,
        pid=100,
        title="SOLIDWORKS Design",
        owner_title="splash",
        owner_enabled=False,
        kind=StartupDialogKind.DOTNET_SPLASH_WEDGE,
    )
    unknown = StartupDialog(
        hwnd=0x2000,
        pid=100,
        title="SOLIDWORKS Design",
        owner_title="SOLIDWORKS",
        owner_enabled=False,
        kind=StartupDialogKind.UNKNOWN_MODAL,
        cancel_button=DialogControl(0x2009, "Button", "Cancel", 2),
    )
    assert sw_recovery.dismiss_startup_dialog(dotnet) is False
    assert sw_recovery.dismiss_startup_dialog(unknown) is False
    assert posted == []


def test_wait_until_connected_dismisses_graphics_issue_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gfx = _graphics_issue_dialog()
    polls = iter([[gfx], []])
    dismissed: list[int] = []

    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: set())
    monkeypatch.setattr(sw_recovery, "find_startup_dialogs", lambda: next(polls))
    monkeypatch.setattr(
        sw_recovery,
        "dismiss_startup_dialog",
        lambda d: dismissed.append(d.hwnd) or True,
    )
    monkeypatch.setattr(sw_recovery, "is_connector_loaded", lambda: True)
    monkeypatch.setattr(sw_recovery, "is_com_attachable", lambda: True)
    monkeypatch.setattr(sw_recovery.time, "sleep", lambda _s: None)

    assert sw_recovery.wait_until_connected(timeout=30.0) is True
    assert dismissed == [gfx.hwnd]


def test_wait_until_connected_polls_for_com_attachability_after_connector_loads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#443: connector CONNECTED_LOAD_STATUS=2 does not end wait until COM attaches."""
    attach_seq = iter([False, False, True])
    attach_calls = 0

    def fake_attachable() -> bool:
        nonlocal attach_calls
        attach_calls += 1
        return next(attach_seq)

    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: set())
    monkeypatch.setattr(sw_recovery, "find_startup_dialogs", lambda: [])
    monkeypatch.setattr(sw_recovery, "is_connector_loaded", lambda: True)
    monkeypatch.setattr(sw_recovery, "is_com_attachable", fake_attachable)
    monkeypatch.setattr(sw_recovery.time, "sleep", lambda _s: None)

    assert sw_recovery.wait_until_connected(timeout=30.0) is True
    assert attach_calls == 3


def test_wait_until_connected_times_out_and_detect_state_stays_starting_when_not_com_attachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#443: if COM never attaches, wait times out and detect_state reports STARTING."""
    now = [0.0]

    def fake_monotonic() -> float:
        return now[0]

    def fake_sleep(seconds: float) -> None:
        now[0] += seconds

    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: set())
    monkeypatch.setattr(sw_recovery, "find_startup_dialogs", lambda: [])
    monkeypatch.setattr(sw_recovery, "_running_images", lambda _c: {"sldworks.exe"})
    monkeypatch.setattr(sw_recovery, "is_connector_loaded", lambda: True)
    monkeypatch.setattr(sw_recovery, "is_com_attachable", lambda: False)
    monkeypatch.setattr(sw_recovery.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(sw_recovery.time, "sleep", fake_sleep)

    assert sw_recovery.wait_until_connected(timeout=5.0) is False
    assert sw_recovery.detect_state() is SolidWorksState.STARTING

    # Once COM becomes attachable, detect_state flips to CONNECTED.
    monkeypatch.setattr(sw_recovery, "is_com_attachable", lambda: True)
    assert sw_recovery.detect_state() is SolidWorksState.CONNECTED


def test_is_com_attachable_initializes_and_balances_com_apartment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#443: is_com_attachable probes GetActiveObject with balanced CoInitialize/CoUninitialize."""
    import sys

    events: list[str] = []
    fake_pythoncom = SimpleNamespace(
        CoInitialize=lambda: events.append("CoInitialize"),
        CoUninitialize=lambda: events.append("CoUninitialize"),
    )
    fake_win32com_client = SimpleNamespace(
        GetActiveObject=lambda prog_id: (events.append(f"GetActiveObject:{prog_id}"), object())[1]
    )
    fake_win32com = SimpleNamespace(client=fake_win32com_client)

    monkeypatch.setattr(sw_recovery.os, "name", "nt")
    monkeypatch.setitem(sys.modules, "pythoncom", fake_pythoncom)
    monkeypatch.setitem(sys.modules, "win32com", fake_win32com)
    monkeypatch.setitem(sys.modules, "win32com.client", fake_win32com_client)

    assert sw_recovery.is_com_attachable() is True
    assert events == [
        "CoInitialize",
        "GetActiveObject:SldWorks.Application",
        "CoUninitialize",
    ]

    # When GetActiveObject raises (not yet registered), returns False and still uninitializes.
    events.clear()
    fake_win32com_client.GetActiveObject = lambda _prog_id: (_ for _ in ()).throw(
        RuntimeError("MK_E_UNAVAILABLE")
    )
    assert sw_recovery.is_com_attachable() is False
    assert events == ["CoInitialize", "CoUninitialize"]


def test_wait_until_connected_aborts_if_graphics_issue_persists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gfx = _graphics_issue_dialog()
    dismissed: list[int] = []

    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: set())
    monkeypatch.setattr(sw_recovery, "find_startup_dialogs", lambda: [gfx])
    monkeypatch.setattr(
        sw_recovery,
        "dismiss_startup_dialog",
        lambda d: dismissed.append(d.hwnd) or True,
    )
    monkeypatch.setattr(sw_recovery, "is_connector_loaded", lambda: True)
    monkeypatch.setattr(sw_recovery.time, "sleep", lambda _s: None)

    assert sw_recovery.wait_until_connected(timeout=30.0) is False
    assert len(dismissed) == sw_recovery._MAX_CANCEL_ATTEMPTS


def test_wait_until_connected_aborts_early_on_startup_crash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #433: crash during startup must abort wait_until_connected immediately.
    crash_seq = iter([set(), {29684}])
    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: next(crash_seq))
    monkeypatch.setattr(sw_recovery, "find_startup_dialogs", lambda: [])
    monkeypatch.setattr(sw_recovery, "is_connector_loaded", lambda: False)
    monkeypatch.setattr(sw_recovery.time, "sleep", lambda _s: None)

    assert sw_recovery.wait_until_connected(timeout=30.0) is False


def test_detect_state_reports_modal_blocked_even_when_connector_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #453: Graphics Issue modal can appear after connector load; detect_state
    # must report MODAL_BLOCKED, never CONNECTED.
    monkeypatch.setattr(sw_recovery, "_running_images", lambda _c: {"sldworks.exe"})
    monkeypatch.setattr(
        sw_recovery, "find_startup_dialogs", lambda: [_graphics_issue_dialog()]
    )
    monkeypatch.setattr(sw_recovery, "is_connector_loaded", lambda: True)

    assert sw_recovery.detect_state() is SolidWorksState.MODAL_BLOCKED


# --------------------------------------------------------------------------- #
# #433: _sw_lifecycle launch-wedge recovery, span structure, ERROR status     #
# --------------------------------------------------------------------------- #


def test_ensure_ready_recovers_launch_time_dotnet_splash_wedge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #433 P1: initial state NOT_RUNNING -> start wedges on DOTNET_SPLASH_WEDGE
    # -> ensure_ready must run _recover (bounded) until CONNECTED.
    states = iter(
        [
            SolidWorksState.NOT_RUNNING,
            SolidWorksState.DOTNET_SPLASH_WEDGE,
            SolidWorksState.CONNECTED,
        ]
    )
    actions: list[str] = []

    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: set())
    monkeypatch.setattr(sw_recovery, "detect_state", lambda: next(states))
    monkeypatch.setattr(
        _sw_lifecycle,
        "_start",
        lambda _r, _t, **_kw: actions.append("start"),
    )
    monkeypatch.setattr(
        _sw_lifecycle,
        "_recover",
        lambda _r, _t, **_kw: actions.append("recover"),
    )
    monkeypatch.setattr(_sw_lifecycle, "_kill_crash_handler", lambda: None)

    assert _sw_lifecycle.ensure_ready() == SolidWorksState.CONNECTED.value
    assert actions == ["start", "recover"]


def test_ensure_ready_bounds_launch_wedge_recovery_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actions: list[str] = []
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: set())
    monkeypatch.setattr(
        sw_recovery, "detect_state", lambda: SolidWorksState.DOTNET_SPLASH_WEDGE
    )
    monkeypatch.setattr(
        _sw_lifecycle,
        "_recover",
        lambda _r, _t, **_kw: actions.append("recover"),
    )
    monkeypatch.setattr(_sw_lifecycle, "_kill_crash_handler", lambda: None)

    final = _sw_lifecycle.ensure_ready()
    assert final == SolidWorksState.DOTNET_SPLASH_WEDGE.value
    # 1 initial recover + _MAX_ENSURE_RECOVERIES bounded retries.
    assert len(actions) == 1 + _sw_lifecycle._MAX_ENSURE_RECOVERIES


def test_start_routes_wait_through_wait_connected_span(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #433 P2: sw.start must not swallow the slow wait_until_connected phase.
    spans: list[tuple[str, int]] = []
    depth = 0

    @contextlib.contextmanager
    def record_span(name: str, **_attrs):
        nonlocal depth
        spans.append((name, depth))
        depth += 1
        try:
            yield SimpleNamespace(set_attribute=lambda *_a: None)
        finally:
            depth -= 1

    monkeypatch.setattr(_sw_lifecycle._telemetry, "span", record_span)
    monkeypatch.setattr(_sw_lifecycle._telemetry, "event", lambda *_a, **_kw: None)
    fake_recovery = SimpleNamespace(
        start_solidworks=lambda: True,
        wait_until_connected=lambda timeout: True,
    )

    _sw_lifecycle._start(fake_recovery, 300.0)

    # sw.start and sw.wait_connected are sibling spans at depth 0.
    assert spans == [("sw.start", 0), ("sw.wait_connected", 0)]


def test_swallowed_lifecycle_errors_mark_span_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #433 P2: swallowed exceptions in ensure_ready / force_recover / wait_until_ready
    # must record_exception and set StatusCode.ERROR on their span.
    recorded: list[tuple[str, list[Exception], list[object]]] = []

    @contextlib.contextmanager
    def capture_span(name: str, **_attrs):
        excs: list[Exception] = []
        statuses: list[object] = []
        span = SimpleNamespace(
            set_attribute=lambda *_a: None,
            record_exception=excs.append,
            set_status=statuses.append,
        )
        recorded.append((name, excs, statuses))
        yield span

    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.setattr(_sw_lifecycle._telemetry, "span", capture_span)
    monkeypatch.setattr(_sw_lifecycle._telemetry, "error", lambda *_a, **_kw: None)
    monkeypatch.setattr(_sw_lifecycle._telemetry, "warn", lambda *_a, **_kw: None)
    monkeypatch.setattr(_sw_lifecycle._telemetry, "event", lambda *_a, **_kw: None)
    monkeypatch.setattr(_sw_lifecycle, "_kill_crash_handler", lambda: None)
    monkeypatch.setattr(
        sw_recovery, "detect_state", lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    monkeypatch.setattr(
        sw_recovery, "stop_solidworks", lambda: (_ for _ in ()).throw(RuntimeError("stop-boom"))
    )
    monkeypatch.setattr(
        _sw_lifecycle,
        "_wait",
        lambda _r, _t, **_kw: (_ for _ in ()).throw(RuntimeError("wait-boom")),
    )

    assert _sw_lifecycle.ensure_ready() == "error"
    assert _sw_lifecycle.force_recover() == "error"
    assert _sw_lifecycle.wait_until_ready() == "unknown"

    by_name = {name: (excs, statuses) for name, excs, statuses in recorded}
    for span_name in ("sw.ensure_ready", "sw.force_recover", "sw.wait_ready"):
        excs, statuses = by_name[span_name]
        assert len(excs) == 1, span_name
        assert len(statuses) == 1, span_name
        assert statuses[0].status_code is _sw_lifecycle._telemetry.StatusCode.ERROR


def test_has_active_crash_distinguishes_zombie_crash_from_unrelated_old_dialog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Fresh crash PID (not in baseline): active.
    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: {29684})
    assert _sw_lifecycle.has_active_crash(frozenset()) is True

    # Baselined crash PID spawned AFTER current sldworks.exe (zombie crash): active.
    monkeypatch.setattr(sw_recovery, "pids_of_image", lambda _img: {12345})
    monkeypatch.setattr(
        sw_recovery,
        "process_started_at",
        lambda pid: {12345: 100.0, 29684: 200.0}.get(pid),
    )
    assert _sw_lifecycle.has_active_crash(frozenset({29684})) is True

    # Baselined crash PID spawned BEFORE current healthy sldworks.exe (old dialog): not active.
    monkeypatch.setattr(
        sw_recovery,
        "process_started_at",
        lambda pid: {12345: 300.0, 29684: 200.0}.get(pid),
    )
    assert _sw_lifecycle.has_active_crash(frozenset({29684})) is False


# --------------------------------------------------------------------------- #
# #381: seat crash poison evaluation across COM seat handoff                  #
# --------------------------------------------------------------------------- #


def test_seat_crash_poison_lifecycle_and_healthy_new_generation(
    tmp_path: Path,
) -> None:
    poison = tmp_path / "com-seat.crash.json"
    _sw_lifecycle.record_seat_crash(
        poison,
        reason="crash",
        exit_code=86,
        crash_pids=[29684],
        label="drawing:dt_pinion_arbor",
        sw_pids=[12345],
        sw_started_epoch_s={12345: 100.0},
        now=500.0,
    )

    # 1. Crashed sldworks exited; sldexitapp 29684 still running -> POISONED.
    status, rec = _sw_lifecycle.evaluate_seat_crash(
        poison,
        crash_pids_fn=lambda: {29684},
        sw_pids_fn=lambda: set(),
        started_at_fn=lambda _p: None,
        detect_state_fn=lambda: SolidWorksState.NOT_RUNNING,
    )
    assert status is _sw_lifecycle.SeatCrashStatus.POISONED
    assert rec is not None and rec["crash_pids"] == [29684]

    # 2. Crashed sldworks 12345 still alive as zombie (even if crash dialog closed) -> POISONED.
    status, _ = _sw_lifecycle.evaluate_seat_crash(
        poison,
        crash_pids_fn=lambda: set(),
        sw_pids_fn=lambda: {12345},
        started_at_fn=lambda pid: 100.0 if pid == 12345 else None,
        detect_state_fn=lambda: SolidWorksState.CONNECTED,
    )
    assert status is _sw_lifecycle.SeatCrashStatus.POISONED

    # 3. New sldworks 55555 launched beside old 29684, but NOT yet connected -> still POISONED.
    status, _ = _sw_lifecycle.evaluate_seat_crash(
        poison,
        crash_pids_fn=lambda: {29684},
        sw_pids_fn=lambda: {55555},
        started_at_fn=lambda pid: 600.0 if pid == 55555 else None,
        detect_state_fn=lambda: SolidWorksState.STARTING,
    )
    assert status is _sw_lifecycle.SeatCrashStatus.POISONED

    # 4. Verified healthy NEW sldworks 55555 (started after crash, CONNECTED)
    #    running beside unrelated old crash dialog 29684 -> CLEAR!
    status, _ = _sw_lifecycle.evaluate_seat_crash(
        poison,
        crash_pids_fn=lambda: {29684},
        sw_pids_fn=lambda: {55555},
        started_at_fn=lambda pid: 600.0 if pid == 55555 else None,
        detect_state_fn=lambda: SolidWorksState.CONNECTED,
    )
    assert status is _sw_lifecycle.SeatCrashStatus.CLEAR
    assert not poison.exists()

    # 5. Re-poison, then clear crash dialog (29684 gone) + relaunch -> CLEAR!
    _sw_lifecycle.record_seat_crash(
        poison,
        reason="crash",
        exit_code=86,
        crash_pids=[29684],
        sw_pids=[12345],
        sw_started_epoch_s={12345: 100.0},
        now=500.0,
    )
    status, _ = _sw_lifecycle.evaluate_seat_crash(
        poison,
        crash_pids_fn=lambda: set(),
        sw_pids_fn=lambda: {77777},
        started_at_fn=lambda pid: 700.0 if pid == 77777 else None,
        detect_state_fn=lambda: SolidWorksState.CONNECTED,
    )
    assert status is _sw_lifecycle.SeatCrashStatus.CLEAR
    assert not poison.exists()


def test_evaluate_seat_crash_fails_closed_on_missing_start_time_or_poisoned_at(
    tmp_path: Path,
) -> None:
    import json

    poison = tmp_path / "com-seat.crash.json"
    _sw_lifecycle.record_seat_crash(
        poison,
        reason="crash",
        exit_code=86,
        crash_pids=[29684],
        sw_pids=[12345],
        sw_started_epoch_s={12345: 100.0},
        now=500.0,
    )

    # 1. process_started_at returns None for live sldworks.exe while crash dialog
    #    is still open -> MUST stay POISONED (never fail open).
    status, _ = _sw_lifecycle.evaluate_seat_crash(
        poison,
        crash_pids_fn=lambda: {29684},
        sw_pids_fn=lambda: {55555},
        started_at_fn=lambda _pid: None,
        detect_state_fn=lambda: SolidWorksState.CONNECTED,
    )
    assert status is _sw_lifecycle.SeatCrashStatus.POISONED
    assert poison.is_file()

    # 2. Missing, non-numeric, or boolean poisoned_at_epoch_s -> MUST stay POISONED.
    for bad_ts in (None, "not-a-timestamp", True, False):
        payload = {
            "schema": _sw_lifecycle.CRASH_STATE_SCHEMA,
            "reason": "crash",
            "exit_code": 86,
            "crash_pids": [29684],
            "sw_pids": [12345],
            "sw_started_epoch_s": {"12345": 100.0},
        }
        if bad_ts is not None:
            payload["poisoned_at_epoch_s"] = bad_ts
        poison.write_text(json.dumps(payload), encoding="utf-8")
        status, _ = _sw_lifecycle.evaluate_seat_crash(
            poison,
            crash_pids_fn=lambda: {29684},
            sw_pids_fn=lambda: {55555},
            started_at_fn=lambda _pid: 9999.0,
            detect_state_fn=lambda: SolidWorksState.CONNECTED,
        )
        assert status is _sw_lifecycle.SeatCrashStatus.POISONED, bad_ts

    # 3. Malformed field types in com-seat.crash.json must not raise TypeError/ValueError.
    poison.write_text(
        json.dumps(
            {
                "schema": _sw_lifecycle.CRASH_STATE_SCHEMA,
                "crash_pids": [29684, "bad", None, True],
                "sw_pids": None,
                "sw_started_epoch_s": {"not-int": 1.0, "123": None},
                "poisoned_at_epoch_s": 500.0,
            }
        ),
        encoding="utf-8",
    )
    status, _ = _sw_lifecycle.evaluate_seat_crash(
        poison,
        crash_pids_fn=lambda: {29684},
        sw_pids_fn=lambda: set(),
        started_at_fn=lambda _pid: None,
        detect_state_fn=lambda: SolidWorksState.NOT_RUNNING,
    )
    assert status is _sw_lifecycle.SeatCrashStatus.POISONED


def test_ensure_ready_recovery_loop_does_not_exit_connected_on_surviving_zombie_crash(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Surviving zombie crash: pre-existing sldexitapp (started >= sldworks)
    # persists even after _kill_crash_handler/_recover fail to clear it, while
    # registry detect_state() stays stale CONNECTED. Must never return "connected"
    # or clear the seat crash poison.
    poison = tmp_path / "com-seat.crash.json"
    _sw_lifecycle.record_seat_crash(
        poison,
        reason="crash",
        exit_code=86,
        crash_pids=[29684],
        sw_pids=[12345],
        sw_started_epoch_s={12345: 100.0},
        now=200.0,
    )
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.setenv(_sw_lifecycle.CRASH_STATE_ENV, str(poison))
    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: {29684})
    monkeypatch.setattr(sw_recovery, "pids_of_image", lambda _img: {12345})
    monkeypatch.setattr(
        sw_recovery,
        "process_started_at",
        lambda pid: {12345: 100.0, 29684: 200.0}.get(pid),
    )
    monkeypatch.setattr(sw_recovery, "detect_state", lambda: SolidWorksState.CONNECTED)
    monkeypatch.setattr(_sw_lifecycle, "_kill_crash_handler", lambda: None)

    recover_calls: list[set[int] | None] = []
    monkeypatch.setattr(
        _sw_lifecycle,
        "_recover",
        lambda _r, _t, baseline_crash_pids=None: recover_calls.append(
            set(baseline_crash_pids) if baseline_crash_pids is not None else None
        ),
    )

    result = _sw_lifecycle.ensure_ready()
    assert result == "crashed"
    assert len(recover_calls) == 1 + _sw_lifecycle._MAX_ENSURE_RECOVERIES
    assert poison.is_file()


def test_baseline_crash_pids_threaded_through_start_and_recover_solidworks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A crash spawned DURING start_solidworks() (before wait_until_connected enters)
    # must NOT be baselined as stale in either _sw_lifecycle.ensure_ready(),
    # _sw_lifecycle.force_recover(), or sw_recovery.recover_solidworks().
    import importlib.util
    import sys

    live_crashes: set[int] = set()
    observed_baselines: list[set[int] | None] = []

    def fake_start() -> bool:
        # Crash happens during launch, before wait_until_connected is entered!
        live_crashes.add(44444)
        return True

    def fake_wait(timeout: float = 300.0, *, baseline_crash_pids=None) -> bool:
        observed_baselines.append(
            None if baseline_crash_pids is None else set(baseline_crash_pids)
        )
        baseline = (
            set(live_crashes) if baseline_crash_pids is None else set(baseline_crash_pids)
        )
        return not bool(live_crashes - baseline)

    # 1. sw_recovery.recover_solidworks() threads pre-launch baseline.
    #    Load an isolated module copy so conftest's launch guard on the shared
    #    module stays intact, and stub every lifecycle collaborator on the copy.
    spec = importlib.util.spec_from_file_location(
        "_isolated_sw_recovery", sw_recovery.__file__
    )
    assert spec is not None and spec.loader is not None
    isolated = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = isolated
    try:
        spec.loader.exec_module(isolated)
    finally:
        sys.modules.pop(spec.name, None)
    isolated.detect_state = lambda: isolated.SolidWorksState.NOT_RUNNING
    isolated.stop_solidworks = lambda timeout=60.0: True
    isolated.crash_report_pids = lambda: set(live_crashes)
    isolated.start_solidworks = fake_start
    isolated.wait_until_connected = fake_wait

    isolated.recover_solidworks(connect_timeout=10.0)
    assert observed_baselines == [set()]

    # 2. _sw_lifecycle.ensure_ready() threads pre_crash_pids into _start -> _wait ->
    #    wait_until_connected, and prunes killed PIDs before initial _recover.
    live_crashes.clear()
    observed_baselines.clear()
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.setattr(_sw_lifecycle, "_kill_crash_handler", lambda: live_crashes.clear())
    monkeypatch.setattr(sw_recovery, "stop_solidworks", lambda timeout=60.0: True)
    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: set(live_crashes))
    monkeypatch.setattr(sw_recovery, "wait_until_connected", fake_wait)
    states = iter(
        [
            SolidWorksState.NOT_RUNNING,
            SolidWorksState.STARTING,
            SolidWorksState.CONNECTED,
        ]
    )
    monkeypatch.setattr(sw_recovery, "detect_state", lambda: next(states))
    # First launch crashes (adds 44444), retry recovery succeeds cleanly.
    launch_count = 0

    def start_crash_then_ok() -> bool:
        nonlocal launch_count
        launch_count += 1
        if launch_count == 1:
            live_crashes.add(44444)
        return True

    monkeypatch.setattr(sw_recovery, "start_solidworks", start_crash_then_ok)

    assert _sw_lifecycle.ensure_ready() == SolidWorksState.CONNECTED.value
    # Both initial _start and retry _recover passed empty baseline (not {44444}).
    assert observed_baselines == [set(), set()]

    # 3. _sw_lifecycle.ensure_ready() in STARTING with an active zombie crash
    #    recovers directly instead of waiting for the full connect timeout.
    live_crashes.clear()
    live_crashes.add(55555)
    observed_baselines.clear()
    monkeypatch.setattr(sw_recovery, "pids_of_image", lambda _img: {12345})
    monkeypatch.setattr(
        sw_recovery,
        "process_started_at",
        lambda pid: {12345: 100.0, 55555: 200.0}.get(pid),
    )
    starting_states = iter([SolidWorksState.STARTING, SolidWorksState.CONNECTED])
    monkeypatch.setattr(sw_recovery, "detect_state", lambda: next(starting_states))
    monkeypatch.setattr(sw_recovery, "start_solidworks", lambda: True)

    assert _sw_lifecycle.ensure_ready() == SolidWorksState.CONNECTED.value
    # _kill_crash_handler cleared 55555 before _recover -> wait saw empty baseline.
    assert observed_baselines == [set()]

    # 4. _sw_lifecycle.force_recover() threads pruned baseline and reports "crashed"
    #    if a crash spawns during relaunch while detect_state reads stale CONNECTED.
    live_crashes.clear()
    live_crashes.add(66666)
    observed_baselines.clear()
    monkeypatch.setattr(sw_recovery, "detect_state", lambda: SolidWorksState.CONNECTED)
    monkeypatch.setattr(sw_recovery, "start_solidworks", fake_start)

    assert _sw_lifecycle.force_recover() == "crashed"
    assert observed_baselines == [set()]


def test_is_known_unready_distinguishes_concrete_states_from_connected_and_probe_errors():
    """#769: concrete non-connected states fail fast; connected and probe errors do not."""
    for unready in (
        SolidWorksState.STARTING.value,
        SolidWorksState.NOT_RUNNING.value,
        SolidWorksState.DOTNET_SPLASH_WEDGE.value,
        SolidWorksState.MODAL_BLOCKED.value,
        SolidWorksState.RUNNING_DISCONNECTED.value,
        "crashed",
    ):
        assert _sw_lifecycle.is_known_unready(unready), unready

    for allowed in (SolidWorksState.CONNECTED.value, "error", "unknown", "", None):
        assert not _sw_lifecycle.is_known_unready(allowed), allowed

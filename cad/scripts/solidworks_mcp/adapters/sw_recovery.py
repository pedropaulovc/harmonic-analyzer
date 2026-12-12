"""Start, stop, and recover the 3DEXPERIENCE ("for Makers") SolidWorks connector.

Complements :mod:`solidworks_mcp.adapters.sw_install` with lifecycle control and
recovery when SolidWorks stalls on its splash behind the "Failed to load
Microsoft .NET Framework." modal and never becomes COM-attachable.

Matches SOLIDWORKS Rx's connector-restart flow (Sysmon capture):
1. :func:`start_solidworks`: runs ``CATSTART.exe -run "SWXDesktopLauncher.exe"``
   with registry tenant URLs, bypassing the Platform launch dialog.
2. :func:`kill_connector_processes`: kills :data:`CONNECTOR_AGENTS` without
   touching persistent login/CAS daemons.
3. :func:`wait_until_connected`: polls HKCU ``Last Run SolidWorks`` for
   ``CONNECTED_LOAD_STATUS == 2`` and ``SOLIDWORKS_ISCONNECTED == 1``."""

from __future__ import annotations

import contextlib
import ctypes
import os
import re
import subprocess
import time
from ctypes import wintypes
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from loguru import logger

try:
    import winreg
except ImportError:  # pragma: no cover - winreg only exists on Windows
    winreg = None  # type: ignore[assignment]

from solidworks_mcp.adapters import sw_install

# --------------------------------------------------------------------------- #
# Process sets (image names, case-insensitive) from the Sysmon launch capture.
# --------------------------------------------------------------------------- #

#: The SolidWorks main process.
SW_MAIN_PROCESS = "sldworks.exe"

#: SolidWorks' own crash-report handler. Runs only after ``sldworks.exe``
#: crashes (owns the ``#32770`` "SOLIDWORKS Design" / "…encountered a
#: problem… Generating crash report" dialog), so a new instance appearing is the
#: earliest reliable crash signal; see :func:`crash_report_pids`.
SW_CRASH_HANDLER = "sldexitapp.exe"

#: SolidWorks' own session children (die with the main process, swept for safety).
SW_SESSION_PROCESSES: tuple[str, ...] = (
    "sldworks.exe",
    "sldProcMon.exe",
    "swCefSubProc.exe",
    "sldsurfacing.exe",
)

#: 3DEXPERIENCE connector agents spawned per SolidWorks session. These are what
#: Rx's "Restart connector processes" cycles; they are recreated on next launch.
CONNECTOR_AGENTS: tuple[str, ...] = (
    "SWXDesktopLauncher.exe",
    "CATSTART.exe",
    "ENOUSWCStart2.exe",
    "ENOUSWCStart3.exe",
    "ENOPLMCSAClient.exe",
    "SWConnectorTasksAgent.exe",
    "EdmServerV6.exe",
)

#: Persistent platform daemons holding the login/CAS session. Left running by
#: recovery (matching Rx).
PERSISTENT_PLATFORM_PROCESSES: tuple[str, ...] = (
    "3DEXPERIENCELauncher.exe",
    "3DEXPERIENCELauncherBackbone.exe",
    "3DEXPERIENCELauncherSysTray.exe",
    "sldworks_fs.exe",
)

# --------------------------------------------------------------------------- #
# Registry locations.
# --------------------------------------------------------------------------- #

#: Per-user connector connection parameters (tenant/URLs) written by the login.
_SERVERS_KEY = r"Software\Dassault Systemes\SOLIDWORKSPDM\Servers\3DEXPERIENCE"

#: Per-user connector load status written by sldworks.exe during startup. The
#: product key is named by the installed release's year (``SOLIDWORKS 2027`` on
#: R2027x), so ``{year}`` is filled by :func:`_last_run_key`, never hard-coded.
_LAST_RUN_KEY = r"Software\SolidWorks\SOLIDWORKS {year}\General\Last Run SolidWorks"

#: Constant connector application name in the launch command.
_APP_NAME = "SWXCSWK_AP"

#: ``CONNECTED_LOAD_STATUS`` value meaning the connector finished loading.
_CONNECTED_OK = 2

# --------------------------------------------------------------------------- #
# Post-launch modal / wedge dialog signatures (Win32-only, no UI Automation).
# --------------------------------------------------------------------------- #

_DIALOG_CLASS = "#32770"
_DIALOG_TITLE = (
    "SOLIDWORKS Design"  # not "...Error Report" (that's the SLDEXITAPP crash handler)
)
_SOLIDWORKS_YEAR_TITLE_RE = re.compile(r"^SOLIDWORKS\s+\d{4}$", re.IGNORECASE)
_SPLASH_TITLE = "splash"
_GW_OWNER = 4
_PROC_QUERY = 0x1000
_FILETIME_UNIX_EPOCH_TICKS = 116_444_736_000_000_000
_WM_COMMAND = 0x0111
_BN_CLICKED = 0
_IDCANCEL = 2
_MAX_CANCEL_ATTEMPTS = 3
_MODAL_CONFIRM_POLLS = 2
_GRAPHICS_ISSUE_MARKERS: tuple[str, ...] = (
    "graphics issue",
    "disable enhanced graphics performance",
    "enhanced graphics performance",
    "launch rx system diagnostics",
    "rx system diagnostics",
)


class StartupDialogKind(StrEnum):
    """Classification of a visible ``#32770`` dialog owned by ``sldworks.exe``."""

    DOTNET_SPLASH_WEDGE = "dotnet_splash_wedge"
    GRAPHICS_ISSUE = "graphics_issue"
    UNKNOWN_MODAL = "unknown_modal"


@dataclass(frozen=True)
class DialogControl:
    """Child Win32 control inside a top-level ``#32770`` dialog."""

    hwnd: int
    class_name: str
    text: str
    control_id: int


@dataclass(frozen=True)
class StartupDialog:
    """A visible ``#32770`` dialog owned by ``sldworks.exe``."""

    hwnd: int
    pid: int
    title: str
    owner_title: str
    owner_enabled: bool
    kind: StartupDialogKind
    controls: tuple[DialogControl, ...] = ()
    cancel_button: DialogControl | None = None


class SolidWorksState(StrEnum):
    """Coarse SolidWorks lifecycle state, resolved from processes + registry.

    Attributes:
        NOT_RUNNING: No ``sldworks.exe`` process exists.
        DOTNET_SPLASH_WEDGE: Running but stuck on the splash behind the
            "Failed to load Microsoft .NET Framework." modal (never usable).
        MODAL_BLOCKED: Running but blocked behind a visible ``#32770`` modal
            owned by ``sldworks.exe`` (e.g. post-crash "Graphics Issue" dialog).
        STARTING: Running, no wedge, but the connector has not reported loaded
            yet (``CONNECTED_LOAD_STATUS`` != 2).
        CONNECTED: Running and the connector reports loaded (the healthy state).
        RUNNING_DISCONNECTED: Running, not wedged, but the connector reports a
            non-loaded/failed status after startup should have completed.
    """

    NOT_RUNNING = "not_running"
    DOTNET_SPLASH_WEDGE = "dotnet_splash_wedge"
    MODAL_BLOCKED = "modal_blocked"
    STARTING = "starting"
    CONNECTED = "connected"
    RUNNING_DISCONNECTED = "running_disconnected"


@dataclass(frozen=True)
class ConnectorParams:
    """Tenant connection parameters for a connector launch (read from the registry)."""

    space_url: str
    my_apps_url: str
    registry_url: str
    tenant: str


# --------------------------------------------------------------------------- #
# Registry reads.
# --------------------------------------------------------------------------- #


def _read_key_values(subkey: str) -> dict[str, object]:
    """Return all values of an ``HKCU`` subkey as a name→value dict (empty on miss)."""
    if winreg is None:
        return {}
    out: dict[str, object] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as key:
            index = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, index)
                except OSError:
                    break
                out[name] = value
                index += 1
    except OSError:
        return {}
    return out


def read_connector_params() -> ConnectorParams | None:
    """Read the tenant connection parameters the connector launch needs.

    Source: ``HKCU\\...\\SOLIDWORKSPDM\\Servers\\3DEXPERIENCE`` (written by the
    3DEXPERIENCE login). Reading them keeps the launch portable: no tenant/URL
    is ever hardcoded.

    Returns:
        ConnectorParams | None: The parameters, or ``None`` if the seat has never
        logged in (key/values absent).
    """
    v = _read_key_values(_SERVERS_KEY)
    space = str(v.get("SpaceURL") or v.get("Address") or "").strip()
    my_apps = str(v.get("MyAppsURL") or "").strip()
    registry = str(v.get("RegistryURL") or "").strip()
    tenant = str(v.get("TenantId") or v.get("Tenant") or "").strip()
    if not (space and registry and tenant):
        logger.warning(
            "Connector params incomplete under {} (never logged in?)", _SERVERS_KEY
        )
        return None
    return ConnectorParams(space, my_apps, registry, tenant)


def _last_run_key() -> str | None:
    """Return the installed release's ``Last Run SolidWorks`` key, or ``None``.

    The year comes from the registered COM server's file version
    (:func:`sw_install.installed_release_year`); ``None`` when SolidWorks is not
    registered.
    """
    year = sw_install.installed_release_year()
    return None if year is None else _LAST_RUN_KEY.format(year=year)


def read_last_run_status() -> dict[str, object]:
    """Return the ``Last Run SolidWorks`` connector-status values (empty on miss).

    Notable keys: ``CONNECTED_LOAD_STATUS`` (2 == loaded), ``SOLIDWORKS_ISCONNECTED``
    (1 == connected), ``CONNECTOR_LOAD_STATUS``, ``SW_3DEXPERIENCE_ADDIN``.
    """
    key = _last_run_key()
    return {} if key is None else _read_key_values(key)


def is_connector_loaded() -> bool:
    """Report whether SolidWorks is running and the connector finished loading.

    Checks ``sldworks.exe`` liveness because ``CONNECTED_LOAD_STATUS`` and
    ``SOLIDWORKS_ISCONNECTED`` persist across kills and hold the previous
    session's values until :func:`reset_connector_status` clears them on launch.
    """
    if not _running_images((SW_MAIN_PROCESS,)):
        return False
    s = read_last_run_status()
    try:
        connected = int(s.get("CONNECTED_LOAD_STATUS", -1))
        is_conn = int(s.get("SOLIDWORKS_ISCONNECTED", 0))
    except (TypeError, ValueError):
        return False
    return connected == _CONNECTED_OK and is_conn == 1


def is_com_attachable() -> bool:
    """Return ``True`` when ``GetActiveObject('SldWorks.Application')`` binds.

    Probes the Running Object Table (ROT) directly so recovery does not declare
    a seat ready when the connector registry flag has flipped to ``CONNECTED``
    before ``sldworks.exe`` finishes registering its COM server (#443).
    Initializes and balances a thread-local STA COM apartment when needed, and
    releases the COM proxy before ``CoUninitialize``. Returns ``False`` off
    Windows or when ``pywin32`` is unavailable.
    """
    if os.name != "nt":
        return False
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        return False
    initialized = False
    obj = None
    try:
        try:
            pythoncom.CoInitialize()
            initialized = True
        except Exception:  # noqa: BLE001 - e.g. RPC_E_CHANGED_MODE when already MTA
            initialized = False
        obj = win32com.client.GetActiveObject("SldWorks.Application")
        return obj is not None
    except Exception:  # noqa: BLE001 - not yet registered / unavailable
        return False
    finally:
        obj = None
        if initialized:
            with contextlib.suppress(Exception):
                pythoncom.CoUninitialize()


def reset_connector_status() -> None:
    """Clear the persistent connector-load flags so the next connect is detectable.

    Sets ``CONNECTED_LOAD_STATUS`` and ``SOLIDWORKS_ISCONNECTED`` to 0. These are
    values SolidWorks itself rewrites on every launch (it writes 0 early in
    startup, then 2 once connected), so zeroing them is benign; it just makes
    "not connected yet" true immediately after a stop, which it is. Best-effort.
    """
    if winreg is None:
        return
    subkey = _last_run_key()
    if subkey is None:
        logger.warning("Could not reset connector status flags: SolidWorks not registered")
        return
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, "CONNECTED_LOAD_STATUS", 0, winreg.REG_DWORD, 0)
            winreg.SetValueEx(key, "SOLIDWORKS_ISCONNECTED", 0, winreg.REG_DWORD, 0)
    except OSError as exc:
        logger.warning("Could not reset connector status flags: {}", exc)


# --------------------------------------------------------------------------- #
# Post-launch modal / .NET-splash-wedge detection (structural Win32 signature).
# --------------------------------------------------------------------------- #

if os.name == "nt":
    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _normalize_button_label(text: str) -> str:
    """Strip Win32 mnemonic ampersands and surrounding whitespace, lowercased."""
    return text.replace("&", "").strip().lower()


def _find_cancel_button(controls: tuple[DialogControl, ...]) -> DialogControl | None:
    """Return the explicit ``Cancel`` button control, or ``None``.

    Only an exact ``Cancel`` button matches. Persistent-preference buttons like
    ``Disable Enhanced Graphics Performance`` and diagnostics launchers like
    ``Launch Rx System Diagnostics`` are never selected.
    """
    for control in controls:
        if control.class_name.lower() != "button":
            continue
        if _normalize_button_label(control.text) == "cancel":
            return control
    return None


def _is_version_stamped_solidworks_title(title: str) -> bool:
    return bool(_SOLIDWORKS_YEAR_TITLE_RE.fullmatch(title.strip()))


def _classify_startup_dialog(
    *,
    hwnd: int,
    pid: int,
    title: str,
    owner_hwnd: int,
    owner_title: str,
    owner_enabled: bool,
    controls: tuple[DialogControl, ...],
) -> StartupDialog | None:
    """Classify a visible ``#32770`` dialog owned by ``sldworks.exe``.

    Matches the same SolidWorks modal titles and modality contract as
    ``_watchdog._seat_modal_dialog``:

    - ``SOLIDWORKS Design`` owned by a disabled ``splash`` window ->
      :attr:`StartupDialogKind.DOTNET_SPLASH_WEDGE`.
    - ``SOLIDWORKS Design`` with a disabled non-splash owner, or version-stamped
      ``SOLIDWORKS <year>`` either standalone (``owner_hwnd == 0``) or with a
      disabled non-splash owner -> :attr:`StartupDialogKind.GRAPHICS_ISSUE` when
      dialog content matches Graphics Issue markers (and offers Cancel or a
      DirectUI body), otherwise :attr:`StartupDialogKind.UNKNOWN_MODAL`.
    - Unrelated titles, modeless dialogs (``owner_enabled=True``), unowned
      non-version-stamped dialogs, and splash-owned non-wedge dialogs return
      ``None``.
    """
    stripped_title = title.strip()
    if (
        stripped_title == _DIALOG_TITLE
        and owner_hwnd
        and owner_title == _SPLASH_TITLE
        and not owner_enabled
    ):
        return StartupDialog(
            hwnd=hwnd,
            pid=pid,
            title=title,
            owner_title=owner_title,
            owner_enabled=owner_enabled,
            kind=StartupDialogKind.DOTNET_SPLASH_WEDGE,
            controls=controls,
            cancel_button=None,
        )

    is_design_title = stripped_title == _DIALOG_TITLE
    is_year_title = _is_version_stamped_solidworks_title(stripped_title)
    if not is_design_title and not is_year_title:
        return None

    if owner_hwnd:
        if owner_enabled or owner_title == _SPLASH_TITLE:
            return None
    elif not is_year_title:
        return None

    cancel_button = _find_cancel_button(controls)
    joined_text = " ".join(c.text for c in controls if c.text).lower()
    has_directui = any(c.class_name == "DirectUIHWND" for c in controls)
    has_graphics_marker = any(
        marker in joined_text for marker in _GRAPHICS_ISSUE_MARKERS
    )
    is_graphics_issue = has_graphics_marker and (
        cancel_button is not None or has_directui
    )

    kind = (
        StartupDialogKind.GRAPHICS_ISSUE
        if is_graphics_issue
        else StartupDialogKind.UNKNOWN_MODAL
    )
    return StartupDialog(
        hwnd=hwnd,
        pid=pid,
        title=title,
        owner_title=owner_title,
        owner_enabled=owner_enabled,
        kind=kind,
        controls=controls,
        cancel_button=cancel_button,
    )


def _win_text(user32, hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    b = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, b, n + 1)
    return b.value


def _win_class(user32, hwnd: int) -> str:
    b = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, b, 256)
    return b.value


def find_startup_dialogs(
    *, sw_pids: set[int] | None = None
) -> list[StartupDialog]:
    """Return every visible blocking ``#32770`` dialog owned by ``sldworks.exe``.

    Generalises the original ``find_dotnet_splash_dialog`` probe to detect both
    the ``.NET Framework`` splash wedge (title ``SOLIDWORKS Design``, owner
    disabled ``splash``) and post-crash/startup modals such as the version-
    stamped ``SOLIDWORKS <year>`` "Graphics Issue" dialog. Excludes
    ``sldexitapp.exe`` crash dialogs via the ``sldworks.exe`` PID filter.
    """
    if os.name != "nt":
        return []
    try:
        pids = pids_of_image(SW_MAIN_PROCESS) if sw_pids is None else set(sw_pids)
        if not pids:
            return []
        user32 = _declared_user32()
        dialogs: list[StartupDialog] = []

        @_WNDENUMPROC
        def _cb(hwnd, _):
            if not user32.IsWindowVisible(hwnd):
                return True
            if _win_class(user32, hwnd) != _DIALOG_CLASS:
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value not in pids:
                return True
            title = _win_text(user32, hwnd)
            owner = int(user32.GetWindow(hwnd, _GW_OWNER) or 0)
            owner_title = _win_text(user32, owner) if owner else ""
            owner_enabled = bool(user32.IsWindowEnabled(owner)) if owner else False

            controls: list[DialogControl] = []

            @_WNDENUMPROC
            def _on_child(child_hwnd, _child_lparam):
                controls.append(
                    DialogControl(
                        hwnd=int(child_hwnd),
                        class_name=_win_class(user32, child_hwnd),
                        text=_win_text(user32, child_hwnd),
                        control_id=int(user32.GetDlgCtrlID(child_hwnd)),
                    )
                )
                return True

            user32.EnumChildWindows(hwnd, _on_child, 0)
            classified = _classify_startup_dialog(
                hwnd=int(hwnd),
                pid=int(pid.value),
                title=title,
                owner_hwnd=owner,
                owner_title=owner_title,
                owner_enabled=owner_enabled,
                controls=tuple(controls),
            )
            if classified is not None:
                dialogs.append(classified)
            return True

        user32.EnumWindows(_cb, 0)
        return dialogs
    except Exception:  # noqa: BLE001 - best-effort Win32 probe
        return []


def dismiss_startup_dialog(dialog: StartupDialog) -> bool:
    """Safely dismiss a post-crash ``Graphics Issue`` modal by clicking ``Cancel``.

    Only acts on :attr:`StartupDialogKind.GRAPHICS_ISSUE`. Never clicks
    ``Disable Enhanced Graphics Performance`` (which mutates a persistent user
    preference), ``Launch Rx System Diagnostics``, or any unknown modal.
    Returns ``True`` when a ``Cancel`` action was posted.
    """
    if dialog.kind is not StartupDialogKind.GRAPHICS_ISSUE:
        return False
    if os.name != "nt":
        return False
    try:
        user32 = _declared_user32()
        if dialog.cancel_button is not None:
            if _normalize_button_label(dialog.cancel_button.text) != "cancel":
                return False
            # Post WM_COMMAND directly to the dialog rather than BM_CLICK on
            # the button HWND: Win32 BM_CLICK can silently fail when the dialog
            # is not the active foreground window (common on unattended relaunches).
            control_id = (
                dialog.cancel_button.control_id
                if dialog.cancel_button.control_id > 0
                else _IDCANCEL
            )
            wparam = (_BN_CLICKED << 16) | (control_id & 0xFFFF)
            return bool(
                user32.PostMessageW(
                    dialog.hwnd, _WM_COMMAND, wparam, dialog.cancel_button.hwnd
                )
            )
        # DirectUI TaskDialog without an enumerated Button child: IDCANCEL (2)
        # triggers only the standard Cancel button, never custom command links.
        return bool(user32.PostMessageW(dialog.hwnd, _WM_COMMAND, _IDCANCEL, 0))
    except Exception:  # noqa: BLE001 - best-effort UI message
        return False


def dismiss_startup_dialogs() -> list[StartupDialog]:
    """Attempt safe ``Cancel`` dismissal for any visible Graphics Issue modals.

    Returns the dialogs for which a ``Cancel`` dismissal was posted.
    """
    dismissed: list[StartupDialog] = []
    for dialog in find_startup_dialogs():
        if dialog.kind is not StartupDialogKind.GRAPHICS_ISSUE:
            continue
        logger.warning(
            "Post-launch SOLIDWORKS modal detected (title={!r}, hwnd={}, pid={}) "
            "— clicking Cancel only (never Disable Enhanced Graphics Performance)",
            dialog.title,
            dialog.hwnd,
            dialog.pid,
        )
        if dismiss_startup_dialog(dialog):
            dismissed.append(dialog)
    return dismissed


def find_dotnet_splash_dialog() -> int | None:
    """Return the hwnd of the ".NET Framework" splash-wedge modal, or ``None``.

    Matches structurally without UI Automation: a visible ``#32770`` window
    titled "SOLIDWORKS Design", owned by ``sldworks.exe``, whose owner is a
    disabled ``'splash'`` window. This excludes the ``SLDEXITAPP.exe``
    "SOLIDWORKS Design Error Report" crash dialog without needing to read the
    DirectUIHWND body text ("Failed to load Microsoft .NET Framework.").
    """
    for dialog in find_startup_dialogs():
        if dialog.kind is StartupDialogKind.DOTNET_SPLASH_WEDGE:
            return dialog.hwnd
    return None


def is_dotnet_splash_wedged() -> bool:
    """True when SolidWorks is stuck on the ".NET Framework" splash modal."""
    return find_dotnet_splash_dialog() is not None


# --------------------------------------------------------------------------- #
# Process helpers.
# --------------------------------------------------------------------------- #

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _running_images(candidates: tuple[str, ...]) -> set[str]:
    """Return the subset of ``candidates`` (image names) currently running."""
    if os.name != "nt":
        return set()
    running: set[str] = set()
    try:
        result = subprocess.run(
            ["tasklist", "/NH", "/FO", "CSV"],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):  # pragma: no cover - defensive
        return set()
    low = result.stdout.lower()
    for image in candidates:
        if image.lower() in low:
            running.add(image)
    return running


def _taskkill(image: str, *, tree: bool = False) -> None:
    """Force-kill every process with ``image`` (optionally its child tree)."""
    args = ["taskkill", "/F", "/IM", image]
    if tree:
        args.append("/T")
    try:
        subprocess.run(
            args, capture_output=True, text=True, timeout=30, creationflags=_NO_WINDOW
        )
    except (OSError, subprocess.SubprocessError):  # pragma: no cover - defensive
        logger.warning("taskkill {} failed", image)


def _wait_gone(image: str, timeout: float) -> bool:
    """Poll until no process named ``image`` remains, up to ``timeout`` seconds."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _running_images((image,)):
            return True
        time.sleep(0.5)
    return not _running_images((image,))


# Health probes for cad/scripts/_watchdog.py (crash handler + hung top-level window).
# Pure ctypes, best-effort (return benign values on error so a probe glitch does not
# kill a healthy build). Uses private WinDLL instances with explicit argtypes/restype
# so 64-bit HANDLE/HWND values are not truncated to ctypes' default c_int (codex #344).


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


_INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
_kernel32_declared = None
_user32_declared = None


def _toolhelp():
    """Return a cached private kernel32 WinDLL with Toolhelp + process-time signatures declared."""
    global _kernel32_declared
    if _kernel32_declared is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k32.Process32FirstW.restype = wintypes.BOOL
        k32.Process32FirstW.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
        k32.Process32NextW.restype = wintypes.BOOL
        k32.Process32NextW.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.GetProcessTimes.restype = wintypes.BOOL
        k32.GetProcessTimes.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.POINTER(ctypes.c_uint64),
        ]
        k32.CloseHandle.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        _kernel32_declared = k32
    return _kernel32_declared


def process_started_at(pid: int) -> float | None:
    """Return the Unix creation timestamp of ``pid``, or ``None`` if unavailable."""
    if os.name != "nt":
        return None
    try:
        kernel32 = _toolhelp()
        handle = kernel32.OpenProcess(_PROC_QUERY, False, int(pid))
        if not handle:
            return None
        try:
            created = ctypes.c_uint64()
            exited = ctypes.c_uint64()
            kernel = ctypes.c_uint64()
            user = ctypes.c_uint64()
            if not kernel32.GetProcessTimes(
                handle,
                ctypes.byref(created),
                ctypes.byref(exited),
                ctypes.byref(kernel),
                ctypes.byref(user),
            ):
                return None
            return (created.value - _FILETIME_UNIX_EPOCH_TICKS) / 1e7
        finally:
            kernel32.CloseHandle(handle)
    except Exception:  # noqa: BLE001 - best-effort probe
        return None


def pids_of_image(image_name: str) -> set[int]:
    """Pids of every running process whose image name matches (case-insensitive).

    Uses a Toolhelp process snapshot (in-process, no ``tasklist`` spawn), cheap
    enough for a watchdog to poll on a short interval. ``set()`` off-Windows or on
    any probe error.
    """
    pids: set[int] = set()
    if os.name != "nt":
        return pids
    with contextlib.suppress(Exception):
        TH32CS_SNAPPROCESS = 0x2
        kernel32 = _toolhelp()
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if not snap or snap == _INVALID_HANDLE_VALUE:
            return pids
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            wanted = image_name.lower()
            ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                if entry.szExeFile.lower() == wanted:
                    pids.add(int(entry.th32ProcessID))
                ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snap)
    return pids


def crash_report_pids() -> set[int]:
    """Return PIDs of SolidWorks' crash-report handler (:data:`SW_CRASH_HANDLER`).

    ``sldexitapp.exe`` runs only after ``sldworks.exe`` crashes. Callers should
    baseline existing PIDs at startup (to ignore leftover crash dialogs) and
    treat any new PID as a fresh crash. Waiting on the Windows event log is
    unreliable because sldexitapp intercepts WER and may stall for hours before
    writing ``AppCrash_sldworks.exe``.
    """
    return pids_of_image(SW_CRASH_HANDLER)


def _declared_user32():
    """Return a cached private user32 WinDLL with HWND signatures declared."""
    global _user32_declared
    if _user32_declared is None:
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        u32.IsWindowVisible.restype = wintypes.BOOL
        u32.IsWindowVisible.argtypes = [wintypes.HWND]
        u32.IsWindowEnabled.restype = wintypes.BOOL
        u32.IsWindowEnabled.argtypes = [wintypes.HWND]
        u32.IsHungAppWindow.restype = wintypes.BOOL
        u32.IsHungAppWindow.argtypes = [wintypes.HWND]
        u32.GetWindow.restype = wintypes.HWND
        u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        u32.GetWindowThreadProcessId.restype = wintypes.DWORD
        u32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u32.GetWindowTextLengthW.restype = ctypes.c_int
        u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u32.GetWindowTextW.restype = ctypes.c_int
        u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetClassNameW.restype = ctypes.c_int
        u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetDlgCtrlID.restype = ctypes.c_int
        u32.GetDlgCtrlID.argtypes = [wintypes.HWND]
        u32.PostMessageW.restype = wintypes.BOOL
        u32.PostMessageW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u32.EnumWindows.restype = wintypes.BOOL
        u32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
        u32.EnumChildWindows.restype = wintypes.BOOL
        u32.EnumChildWindows.argtypes = [wintypes.HWND, _WNDENUMPROC, wintypes.LPARAM]
        _user32_declared = u32
    return _user32_declared


def is_sldworks_window_hung() -> bool:
    """Return True when a visible ``sldworks.exe`` top-level window fails ``IsHungAppWindow``.

    Advisory signal only: SolidWorks stops pumping window messages while
    resolving heavy geometry, so treat this as a logging signal, not a hard
    failure. Returns ``False`` off-Windows or on probe error.
    """
    if os.name != "nt":
        return False
    try:
        sw_pids = pids_of_image(SW_MAIN_PROCESS)
        if not sw_pids:
            return False
        user32 = _declared_user32()
        hung = False

        @_WNDENUMPROC
        def _on_window(hwnd, _lparam):
            nonlocal hung
            if not user32.IsWindowVisible(hwnd):
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in sw_pids and user32.IsHungAppWindow(hwnd):
                hung = True
                return False
            return True

        user32.EnumWindows(_on_window, 0)
        return hung
    except Exception:  # noqa: BLE001 - probe is best-effort, never fatal
        return False


# --------------------------------------------------------------------------- #
# Stop / restart connector processes.
# --------------------------------------------------------------------------- #


def kill_connector_processes() -> set[str]:
    """Kill running session-scoped 3DEXPERIENCE connector agents.

    Leaves persistent platform daemons running. Returns the image names that
    were running and targeted for kill.
    """
    were_running = _running_images(CONNECTOR_AGENTS)
    for image in were_running:
        logger.info("Killing connector agent {}", image)
        _taskkill(image)
    return were_running


def stop_solidworks(timeout: float = 60.0) -> bool:
    """Stop SolidWorks and its connector agents, waiting up to ``timeout`` seconds.

    Kills the main process tree, sweeps lingering session and connector
    processes, and blocks until ``sldworks.exe`` exits. Relaunching before
    termination completes triggers the "SOLIDWORKS is already running" guard.
    Returns ``True`` when ``sldworks.exe`` has exited, ``False`` on timeout.
    """
    if not _running_images((SW_MAIN_PROCESS,)) and not _running_images(
        CONNECTOR_AGENTS
    ):
        logger.info("SolidWorks already stopped")
        return True

    logger.info("Stopping SolidWorks (main tree + connector agents)")
    _taskkill(SW_MAIN_PROCESS, tree=True)
    for image in _running_images(SW_SESSION_PROCESSES + CONNECTOR_AGENTS):
        if image.lower() != SW_MAIN_PROCESS.lower():
            _taskkill(image)

    if not _wait_gone(SW_MAIN_PROCESS, timeout):
        logger.error("sldworks.exe still present {}s after kill", timeout)
        return False
    logger.info("SolidWorks stopped")
    return True


# --------------------------------------------------------------------------- #
# Start (connector launch).
# --------------------------------------------------------------------------- #


def resolve_install_root() -> Path | None:
    """Resolve the ``SOLIDWORKS 3DEXPERIENCE R<year>x`` install root, or ``None``.

    Derived from the registered COM server path
    (``...\\<root>\\SOLIDWORKS\\sldworks.exe`` → ``<root>``).
    """
    server = sw_install.resolve_com_server_path()
    if not server:
        return None
    root = Path(server).parent.parent
    return root if root.exists() else None


def build_connector_launch_command(params: ConnectorParams, root: Path) -> str:
    """Build the exact CATSTART connector-launch command line Rx uses.

    Args:
        params: Tenant connection parameters from :func:`read_connector_params`.
        root: Install root from :func:`resolve_install_root`.

    Returns:
        str: A ready-to-spawn command line. Returned as a string (not a list) so
        Windows ``CreateProcess`` receives the nested ``-object "..."`` token
        verbatim without Python re-quoting the embedded arguments.
    """
    catstart = root / "win_b64" / "code" / "bin" / "CATSTART.exe"
    obj = (
        f"-Url={params.space_url} "
        f"--AppName={_APP_NAME} "
        f"-MyAppsURL={params.my_apps_url} "
        f"-tenant={params.tenant} "
        f"-3DRegistryURL={params.registry_url}"
    )
    return f'"{catstart}" -run "SWXDesktopLauncher.exe" -object "{obj}"'


def start_solidworks() -> bool:
    """Launch SolidWorks connected to the 3DEXPERIENCE platform (Rx-equivalent).

    Spawns the ``CATSTART.exe -run SWXDesktopLauncher.exe`` connector launch
    (detached), which is the exact chain Rx's "Launch SOLIDWORKS" uses. Falls
    back to the Platform Start-menu shortcut (:mod:`sw_install`) when the connector
    params or CATSTART are unavailable.

    Refuses to launch when an ``sldworks.exe`` is already running (mirrors the
    "already running" guard); stop it first.

    Returns:
        bool: ``True`` when a launch was initiated, ``False`` otherwise.
    """
    if _running_images((SW_MAIN_PROCESS,)):
        logger.warning("sldworks.exe already running; not launching a second instance")
        return False

    # Clear the previous session's persistent health flags so wait_until_connected
    # only sees a fresh "connected" from this launch, not a stale one.
    reset_connector_status()

    params = read_connector_params()
    root = resolve_install_root()
    if params and root:
        cmd = build_connector_launch_command(params, root)
        bin_dir = root / "win_b64" / "code" / "bin"
        logger.info("Launching SolidWorks via connector: {}", cmd)
        launch_environment = sw_install.solidworks_launch_environment(os.environ)
        try:
            subprocess.Popen(
                cmd,
                cwd=str(bin_dir),
                env=launch_environment,
                creationflags=_NO_WINDOW
                | getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
                close_fds=True,
            )
            return True
        except (OSError, subprocess.SubprocessError) as exc:
            logger.error(
                "Connector launch failed ({}); falling back to Platform shortcut", exc
            )

    strategy, shortcut = sw_install.resolve_launch_strategy()
    if strategy is sw_install.LaunchStrategy.PLATFORM_SHORTCUT and shortcut is not None:
        sw_install.launch_via_platform_shortcut(shortcut)
        return True
    logger.error(
        "No usable launch path (connector params missing and no Platform shortcut)"
    )
    return False


def wait_until_connected(
    timeout: float = 300.0,
    *,
    baseline_crash_pids: set[int] | frozenset[int] | None = None,
) -> bool:
    """Block until the connector reports loaded, or a wedge/crash/timeout ends the wait.

    Polls :func:`is_connector_loaded` (registry ``CONNECTED_LOAD_STATUS == 2`` and
    ``SOLIDWORKS_ISCONNECTED == 1``) and :func:`find_startup_dialogs`:

    - Aborts early and returns ``False`` on the ``.NET Framework`` splash wedge
      or a fresh ``sldexitapp.exe`` crash dialog.
    - Safely dismisses the post-crash ``SOLIDWORKS <year>`` "Graphics Issue"
      modal by clicking ONLY ``Cancel`` (never ``Disable Enhanced Graphics
      Performance``), aborting if it persists past ``_MAX_CANCEL_ATTEMPTS``.
    - Aborts early if an unknown blocking ``#32770`` modal persists across
      ``_MODAL_CONFIRM_POLLS`` polls, and never returns ``True`` while any
      blocking modal is visible.

    Args:
        timeout: Seconds to wait for a connected state.
        baseline_crash_pids: Pre-existing ``sldexitapp.exe`` PIDs to ignore as
            stale; defaults to a snapshot taken at entry.

    Returns:
        bool: ``True`` if connected without a blocking modal within ``timeout``,
        ``False`` otherwise.
    """
    baseline = (
        set(crash_report_pids())
        if baseline_crash_pids is None
        else set(baseline_crash_pids)
    )
    cancel_attempts: dict[int, int] = {}
    unknown_polls: dict[int, int] = {}
    connector_loaded_at: float | None = None
    logged_waiting_com = False
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        fresh_crash = crash_report_pids() - baseline
        if fresh_crash:
            logger.error(
                "SolidWorks crashed during startup (sldexitapp.exe pids {})",
                sorted(fresh_crash),
            )
            return False

        dialogs = find_startup_dialogs()
        if any(d.kind is StartupDialogKind.DOTNET_SPLASH_WEDGE for d in dialogs):
            logger.error(".NET Framework splash wedge during startup — launch failed")
            return False

        graphics_dialogs = [
            d for d in dialogs if d.kind is StartupDialogKind.GRAPHICS_ISSUE
        ]
        if graphics_dialogs:
            for dialog in graphics_dialogs:
                attempts = cancel_attempts.get(dialog.hwnd, 0)
                if attempts >= _MAX_CANCEL_ATTEMPTS:
                    logger.error(
                        "Post-launch SOLIDWORKS modal {!r} (hwnd={}) persisted after "
                        "{} Cancel attempts — aborting wait",
                        dialog.title,
                        dialog.hwnd,
                        attempts,
                    )
                    return False
                logger.warning(
                    "Post-launch SOLIDWORKS modal {!r} (hwnd={}) detected during "
                    "startup — clicking Cancel (attempt {}/{}; never Disable Enhanced "
                    "Graphics Performance)",
                    dialog.title,
                    dialog.hwnd,
                    attempts + 1,
                    _MAX_CANCEL_ATTEMPTS,
                )
                dismiss_startup_dialog(dialog)
                cancel_attempts[dialog.hwnd] = attempts + 1
            time.sleep(1.0)
            continue

        unknown_dialogs = [
            d for d in dialogs if d.kind is StartupDialogKind.UNKNOWN_MODAL
        ]
        if unknown_dialogs:
            live_unknown = {d.hwnd for d in unknown_dialogs}
            for stale_hwnd in list(unknown_polls):
                if stale_hwnd not in live_unknown:
                    del unknown_polls[stale_hwnd]
            for dialog in unknown_dialogs:
                count = unknown_polls.get(dialog.hwnd, 0) + 1
                unknown_polls[dialog.hwnd] = count
                if count >= _MODAL_CONFIRM_POLLS:
                    logger.error(
                        "Blocking SOLIDWORKS startup modal {!r} (hwnd={}) persisted "
                        "for {} polls — aborting wait",
                        dialog.title,
                        dialog.hwnd,
                        count,
                    )
                    return False
            time.sleep(2.0)
            continue

        unknown_polls.clear()
        if is_connector_loaded():
            if connector_loaded_at is None:
                connector_loaded_at = time.monotonic()
            if is_com_attachable():
                attach_lag = max(0.0, time.monotonic() - connector_loaded_at)
                logger.info(
                    "Connector loaded (CONNECTED_LOAD_STATUS=2) and COM-attachable "
                    "(attach lag {:.2f}s)",
                    attach_lag,
                )
                return True
            if not logged_waiting_com:
                logger.info(
                    "Connector loaded (CONNECTED_LOAD_STATUS=2) but "
                    "SldWorks.Application not yet COM-attachable; continuing to poll"
                )
                logged_waiting_com = True
        time.sleep(2.0)
    if connector_loaded_at is not None:
        logger.error(
            "Connector loaded but SldWorks.Application did not become "
            "COM-attachable within {}s",
            timeout,
        )
    else:
        logger.error("Connector not loaded within {}s", timeout)
    return False


# --------------------------------------------------------------------------- #
# State + recovery orchestration.
# --------------------------------------------------------------------------- #


def detect_state() -> SolidWorksState:
    """Resolve the current SolidWorks lifecycle state from processes, registry, and COM."""
    if not _running_images((SW_MAIN_PROCESS,)):
        return SolidWorksState.NOT_RUNNING
    dialogs = find_startup_dialogs()
    if any(d.kind is StartupDialogKind.DOTNET_SPLASH_WEDGE for d in dialogs):
        return SolidWorksState.DOTNET_SPLASH_WEDGE
    if dialogs:
        return SolidWorksState.MODAL_BLOCKED
    if is_connector_loaded():
        return (
            SolidWorksState.CONNECTED
            if is_com_attachable()
            else SolidWorksState.STARTING
        )
    # Running, not wedged, connector not (yet) loaded.
    s = read_last_run_status()
    if str(s.get("CONNECTED_LOAD_STATUS", "")) in ("", "0", "1"):
        return SolidWorksState.STARTING
    return SolidWorksState.RUNNING_DISCONNECTED


def recover_solidworks(
    *,
    stop_timeout: float = 60.0,
    connect_timeout: float = 300.0,
    baseline_crash_pids: set[int] | frozenset[int] | None = None,
) -> SolidWorksState:
    """Recover SolidWorks to a connected state (the ".NET splash wedge" fix).

    No-op if already :attr:`SolidWorksState.CONNECTED`. Otherwise stops
    SolidWorks and its connector agents, relaunches via the connector, and
    waits up to ``connect_timeout`` seconds for the connector to report loaded.
    Returns the resulting :class:`SolidWorksState`.
    """
    state = detect_state()
    logger.info("recover_solidworks: initial state = {}", state)
    if state is SolidWorksState.CONNECTED:
        return state
    if state is SolidWorksState.MODAL_BLOCKED and dismiss_startup_dialogs():
        time.sleep(1.0)
        state = detect_state()
        if state is SolidWorksState.CONNECTED:
            return state

    if not stop_solidworks(timeout=stop_timeout):
        logger.error("Stop did not complete; aborting recovery")
        return detect_state()

    # Snapshot pre-launch crash PIDs before starting SolidWorks so a crash
    # during launch (before wait_until_connected enters) is never baselined.
    baseline = (
        set(crash_report_pids())
        if baseline_crash_pids is None
        else set(baseline_crash_pids)
    )

    if not start_solidworks():
        logger.error("Launch could not be initiated; aborting recovery")
        return detect_state()

    wait_until_connected(
        timeout=connect_timeout,
        baseline_crash_pids=baseline,
    )
    final = detect_state()
    logger.info("recover_solidworks: final state = {}", final)
    return final


# --------------------------------------------------------------------------- #
# CLI: manual driving / testing via python -m solidworks_mcp.adapters.sw_recovery <cmd>
# --------------------------------------------------------------------------- #


def _main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Start/stop/recover 3DEXPERIENCE SolidWorks."
    )
    parser.add_argument(
        "command",
        choices=["status", "stop", "restart-connectors", "start", "recover"],
    )
    args = parser.parse_args(argv)

    if args.command == "status":
        print("state:", detect_state().value)
        print("dotnet_splash_wedge:", is_dotnet_splash_wedged())
        print("connector_loaded:", is_connector_loaded())
        print("com_attachable:", is_com_attachable())
        print(
            "last_run:",
            {
                k: read_last_run_status().get(k)
                for k in (
                    "CONNECTED_LOAD_STATUS",
                    "SOLIDWORKS_ISCONNECTED",
                    "CONNECTOR_LOAD_STATUS",
                )
            },
        )
        return 0
    if args.command == "stop":
        return 0 if stop_solidworks() else 1
    if args.command == "restart-connectors":
        print("killed:", sorted(kill_connector_processes()))
        return 0
    if args.command == "start":
        return 0 if start_solidworks() else 1
    if args.command == "recover":
        return 0 if recover_solidworks() is SolidWorksState.CONNECTED else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(_main())

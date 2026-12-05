"""The installed SOLIDWORKS release is the registered COM server's file-version
major plus 1992, read through the 8.3 path some workers register, and it names
the per-user ``Last Run SolidWorks`` hive and the release notes' platform.

Nothing here starts SolidWorks: the registered "server" is a copy of this
interpreter's own executable, whose version resource is known.
"""

import ctypes
import shutil
import sys
from ctypes import wintypes

import pytest

import cut_release
import package_native
from solidworks_mcp.adapters import sw_install, sw_recovery

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="the COM registration and PE versions are Windows-only"
)

_CLSID = "{668F4C71-69F3-4A31-9A49-4F98FD4BD495}"  # SldWorks.Application on R2027x


def _short_path(path: str) -> str:
    get_short = ctypes.WinDLL("kernel32").GetShortPathNameW
    get_short.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    get_short.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(4096)
    assert get_short(path, buffer, len(buffer))
    return buffer.value


@pytest.fixture
def registered_server(tmp_path, monkeypatch):
    """An install tree whose server is registered by its 8.3 path when the
    volume has 8.3 names, as W4 registers R2027x
    (``C:\\PROGRA~1\\DASSAU~1\\SOLIDW~1\\SOLIDW~1\\SLDWORKS.exe``), with no
    ``CurVer`` key, as 2027 has none."""
    install = tmp_path / "SOLIDWORKS 3DEXPERIENCE R2027x" / "SOLIDWORKS"
    install.mkdir(parents=True)
    exe = install / "SLDWORKS.exe"
    shutil.copyfile(sys._base_executable, exe)
    registered = _short_path(str(exe))
    registry = {
        r"SldWorks.Application\CLSID": _CLSID,
        rf"CLSID\{_CLSID}\LocalServer32": f"{registered} /automation",
    }
    monkeypatch.setattr(
        sw_install, "_read_default_value", lambda _root, subkey: registry.get(subkey)
    )
    return exe, registered


@pytest.mark.parametrize(("major", "year"), [(34, 2026), (35, 2027)])
def test_release_year_is_file_version_major_plus_1992(major, year):
    assert sw_install.release_year(major) == year


def test_short_registered_server_path_resolves_to_its_long_form(registered_server):
    exe, registered = registered_server
    if registered == str(exe):
        pytest.skip("8.3 names are disabled on the tmp volume")

    path = sw_install.resolve_com_server_path()

    assert path == str(exe)
    assert sw_install.is_3dexperience_install(path)


def test_type_library_is_found_beside_the_registered_server(registered_server):
    exe, _registered = registered_server
    assert sw_install.server_type_library() is None
    with pytest.raises(RuntimeError, match="no sldworks.tlb"):
        package_native.sldworks_type_library()

    tlb = exe.with_name("sldworks.tlb")
    tlb.write_bytes(b"")

    assert sw_install.server_type_library() == tlb
    assert package_native.sldworks_type_library() == str(tlb)


def test_installed_year_is_read_off_the_registered_servers_version(registered_server):
    # python.exe's FILEVERSION leads with the interpreter's major version.
    expected = sw_install.release_year(sys.version_info.major)

    assert sw_install.installed_release_year() == expected


def test_last_run_status_reads_the_installed_releases_hive(registered_server, monkeypatch):
    year = sw_install.release_year(sys.version_info.major)
    read: list[str] = []
    monkeypatch.setattr(
        sw_recovery, "_read_key_values", lambda subkey: read.append(subkey) or {}
    )

    sw_recovery.read_last_run_status()

    assert read == [rf"Software\SolidWorks\SOLIDWORKS {year}\General\Last Run SolidWorks"]


def test_unregistered_solidworks_reads_and_resets_no_hive(monkeypatch):
    monkeypatch.setattr(sw_install, "_read_default_value", lambda _root, _subkey: None)
    touched: list[str] = []
    monkeypatch.setattr(
        sw_recovery, "_read_key_values", lambda subkey: touched.append(subkey) or {}
    )
    monkeypatch.setattr(
        sw_recovery.winreg, "OpenKey", lambda *args: touched.append(args[1])
    )

    assert sw_recovery.read_last_run_status() == {}
    sw_recovery.reset_connector_status()

    assert touched == []


@pytest.mark.parametrize(
    ("revision", "platform"),
    [("34.4.0", "R2026x"), ("35.0.0", "R2027x"), ("35", "R2027x")],
)
def test_release_notes_name_the_platform_of_the_recorded_revision(revision, platform):
    facts = {
        "sw_revision": revision,
        "provenance": {"git": {"commit": "0123456789abcdef", "tree_clean": True}},
    }

    notes = cut_release._provenance_section(facts)

    assert f"Built with SOLIDWORKS 3DEXPERIENCE {platform}, revision `{revision}`" in notes

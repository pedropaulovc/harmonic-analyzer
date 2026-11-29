"""The root conftest refuses the cloud from a test process and, through
``tests/_child_guard``, from every Python child it starts (#3822).

Every refused call is harmless were the guard broken: connections go to
192.0.2.1 (TEST-NET-1, never routed) with a short timeout, the "Azure CLI" is a
stand-in script that only echoes, declared the real one, and the credential
store is a scratch directory.
"""

import asyncio
import base64
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import harmonic_cloud_guard as guard
import pytest
from harmonic_cloud_guard import (
    BLOCKED,
    MARKER,
    REFUSED_EXIT,
    CloudAccessBlocked,
    is_local_address,
)

UNROUTED = ("192.0.2.1", 443)
REPO_ROOT = Path(__file__).resolve().parents[1]


def _expect_refused(refusals, route, call):
    with pytest.raises(CloudAccessBlocked, match=BLOCKED):
        call()
    recorded = "".join(refusals())
    assert f"via {route}" in recorded, recorded


def _connect_unrouted():
    with socket.socket() as sock:
        sock.settimeout(0.5)
        sock.connect(UNROUTED)


def test_a_non_local_connection_is_refused(cloud_access_refusals):
    _expect_refused(cloud_access_refusals, "socket.connect", _connect_unrouted)


def test_a_loopback_connection_passes(cloud_access_refusals):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        with socket.create_connection(server.getsockname(), timeout=5):
            pass
    assert cloud_access_refusals() == []


def test_a_swallowed_refusal_is_still_recorded(cloud_access_refusals):
    """Code that swallows even a ``BaseException`` still fails the test."""
    try:
        _connect_unrouted()
    except BaseException:
        pass
    assert "via socket.connect" in "".join(cloud_access_refusals())


def test_a_proactor_connection_is_refused(cloud_access_refusals):
    async def connect():
        await asyncio.wait_for(asyncio.open_connection(*UNROUTED), timeout=0.5)

    _expect_refused(
        cloud_access_refusals,
        "asyncio.IocpProactor.connect" if sys.platform == "win32" else "socket.connect",
        lambda: asyncio.run(connect()),
    )


@pytest.fixture
def stand_in_az(tmp_path, monkeypatch):
    """An ``az`` that only echoes, declared this machine's real CLI."""
    if sys.platform == "win32":
        script = tmp_path / "az.cmd"
        script.write_text("@echo stand-in az %*\n", encoding="ascii")
    else:
        script = tmp_path / "az"
        script.write_text('#!/bin/sh\necho stand-in az "$@"\n', encoding="ascii")
        script.chmod(0o755)
    monkeypatch.setattr(guard, "REAL_CLIS", frozenset({guard._real(script)}))
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    return script


def test_the_real_az_is_refused(cloud_access_refusals, stand_in_az):
    _expect_refused(
        cloud_access_refusals,
        "subprocess.Popen",
        lambda: subprocess.run(
            [str(stand_in_az), "account", "get-access-token"], check=False, timeout=30
        ),
    )


@pytest.mark.skipif(sys.platform != "win32", reason="cmd.exe is Windows-only")
def test_the_real_az_through_a_shell_is_refused(cloud_access_refusals, stand_in_az):
    _expect_refused(
        cloud_access_refusals,
        "subprocess.Popen",
        lambda: subprocess.run("cmd /c az storage blob list", check=False, timeout=30),
    )


@pytest.mark.parametrize(
    "command",
    [
        'cmd /c "az storage blob list"',
        "sh -c 'az account get-access-token'",
        'cmd /c "python -m azure.cli account show"',
    ],
)
def test_a_quoted_shell_command_counts(stand_in_az, command):
    assert guard.runs_the_cloud(command)


def test_an_extensionless_path_to_the_real_az_counts(stand_in_az):
    assert guard.runs_the_cloud([str(stand_in_az.with_suffix("")), "account", "show"])


def _fake_az_first_on_a_childs_path(stand_in_az, tmp_path):
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / stand_in_az.name).write_bytes(stand_in_az.read_bytes())
    (fake / stand_in_az.name).chmod(0o755)
    env = {key: value for key, value in os.environ.items() if key.upper() != "PATH"}
    env["Path" if sys.platform == "win32" else "PATH"] = (
        str(fake) + os.pathsep + os.environ["PATH"]
    )
    return env


def test_a_fake_az_first_on_a_childs_path_runs(stand_in_az, tmp_path):
    """The child's own PATH decides what a shell's ``az`` is."""
    env = _fake_az_first_on_a_childs_path(stand_in_az, tmp_path)
    assert not guard.runs_the_cloud(["sh", "-c", "az account show"], env=env)
    assert guard.runs_the_cloud(["sh", "-c", "az account show"])


@pytest.mark.skipif(sys.platform != "win32", reason="cmd.exe is Windows-only")
def test_a_shell_finding_a_fake_az_on_its_path_runs_end_to_end(
    cloud_access_refusals, stand_in_az, tmp_path
):
    """Popen's CreateProcess carries no env; Popen's own check covers it."""
    env = _fake_az_first_on_a_childs_path(stand_in_az, tmp_path)
    for command in (["cmd", "/c", "az account show"], "az account show"):
        result = subprocess.run(
            command, env=env, shell=isinstance(command, str), capture_output=True,
            text=True, check=False, timeout=30,
        )
        assert "stand-in az" in result.stdout, result.stdout + result.stderr
    assert cloud_access_refusals() == []


def test_createprocess_after_popen_keeps_popens_env(stand_in_az, tmp_path):
    """``_winapi.CreateProcess``'s event carries no env: Popen already checked it."""
    env = _fake_az_first_on_a_childs_path(stand_in_az, tmp_path)
    refused = []
    audit = guard.make_audit_hook(lambda route, detail: refused.append(route))
    line = 'cmd /c "az account show"'
    audit("subprocess.Popen", (None, line, None, env))
    audit("_winapi.CreateProcess", (None, line, None))
    assert refused == []
    # A CreateProcess of its own is checked, on this process's PATH, also
    # when it names only the application.
    audit("_winapi.CreateProcess", (None, line, None))
    audit("_winapi.CreateProcess", (str(stand_in_az), None, None))
    assert refused == ["_winapi.CreateProcess"] * 2


def test_an_encoded_script_resolves_on_the_childs_path(stand_in_az, tmp_path):
    env = _fake_az_first_on_a_childs_path(stand_in_az, tmp_path)
    command = ["pwsh", "-e", _encoded("az account show")]
    assert not guard.runs_the_cloud(command, env=env)
    assert guard.runs_the_cloud(command)


def test_a_spaced_real_az_quoted_inside_a_shell_command_counts(tmp_path, monkeypatch):
    spaced = tmp_path / "Program Files (x86)" / "wbin"
    spaced.mkdir(parents=True)
    script = spaced / "az.cmd"
    script.write_text("@echo stand-in az %*\n", encoding="ascii")
    monkeypatch.setattr(guard, "REAL_CLIS", frozenset({guard._real(script)}))
    assert guard.runs_the_cloud(f'cmd.exe /c "call "{script}" account show"')
    assert guard.runs_the_cloud(f'cmd.exe /c "set X=1 && "{script}" account show"')


@pytest.mark.skipif(sys.platform != "win32", reason="cmd.exe is Windows-only")
def test_the_real_az_under_a_spaced_path_through_a_shell_is_refused(
    cloud_access_refusals, tmp_path, monkeypatch
):
    spaced = tmp_path / "Program Files (x86)" / "wbin"
    spaced.mkdir(parents=True)
    script = spaced / "az.cmd"
    script.write_text("@echo stand-in az %*\n", encoding="ascii")
    monkeypatch.setattr(guard, "REAL_CLIS", frozenset({guard._real(script)}))
    _expect_refused(
        cloud_access_refusals,
        "subprocess.Popen",
        lambda: subprocess.run(
            [str(script), "account", "show"], shell=True, check=False, timeout=30
        ),
    )


def test_the_azure_cli_credential_is_refused(cloud_access_refusals, stand_in_az):
    from azure.identity import AzureCliCredential

    _expect_refused(
        cloud_access_refusals,
        "subprocess.Popen",
        lambda: AzureCliCredential().get_token("https://storage.azure.com/.default"),
    )


def test_a_fake_az_first_on_path_runs(cloud_access_refusals, tmp_path, monkeypatch):
    """A test's own ``az`` is a fake collaborator, not the machine's CLI."""
    script = tmp_path / ("az.cmd" if sys.platform == "win32" else "az")
    script.write_text(
        "@echo fake\n" if sys.platform == "win32" else "#!/bin/sh\necho fake\n",
        encoding="ascii",
    )
    script.chmod(0o755)
    assert not guard.runs_the_cloud([str(script), "account", "show"])
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    assert not guard.runs_the_cloud(["az", "account", "show"])
    assert cloud_access_refusals() == []


def _encoded(script):
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


@pytest.mark.parametrize(
    "args",
    [
        ["python", "-m", "azure.cli", "account", "show"],
        ["pwsh", "-Command", "Get-AzAccessToken -ResourceUrl x"],
        ["powershell", "-NoProfile", "-c", "Invoke-AzVMRunCommand -Name w15"],
        ["pwsh", "-NoProfile", "-EncodedCommand", _encoded("Get-AzAccessToken")],
        ["pwsh", "-e", _encoded("$t = Get-AzAccessToken; $t.Token")],
        "powershell -c connect-azaccount -Identity",
    ],
)
def test_azure_command_lines_count(args):
    assert guard.runs_the_cloud(args)


@pytest.mark.parametrize(
    "args",
    [
        ["git", "status"],
        [sys.executable, "-m", "pytest", "-k", "lazy"],
        ["cmd", "/c", "echo hazard"],
        ["pwsh", "-Command", "Get-ChildItem; Set-Azimuth"],
        ["pwsh", "-EncodedCommand", _encoded("Get-Date")],
    ],
)
def test_other_command_lines_do_not_count(args):
    assert not guard.runs_the_cloud(args)


@pytest.mark.parametrize(
    "address,local",
    [
        (("127.0.0.1", 80), True),
        (("127.8.9.10", 80), True),
        (("::1", 80, 0, 0), True),
        (("::ffff:127.0.0.1", 80, 0, 0), True),
        (("localhost", 80), True),
        (("0.0.0.0", 80), True),
        (r"\\.\pipe\x", True),
        (("169.254.169.254", 80), False),
        (("10.0.0.4", 7233), False),
        (("stswbuildcache07aba2.blob.core.windows.net", 443), False),
        (("2001:db8::1", 443, 0, 0), False),
    ],
)
def test_local_addresses(address, local):
    assert is_local_address(address) is local


@pytest.mark.parametrize(
    "target,host",
    [
        ("10.0.0.4:7233", "10.0.0.4"),
        ("temporal.example:7233", "temporal.example"),
        ("[::1]:7233", "::1"),
        ("::1", "::1"),
        ("localhost", "localhost"),
    ],
)
def test_temporal_targets(target, host):
    assert guard._target_host(target) == host


@pytest.mark.skipif(sys.platform != "win32", reason="the proactor is Windows-only")
def test_a_proactor_datagram_is_refused(cloud_access_refusals):
    async def send():
        transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            asyncio.DatagramProtocol, local_addr=("0.0.0.0", 0)
        )
        try:
            transport.sendto(b"x", UNROUTED)
            await asyncio.sleep(0.2)
        finally:
            transport.close()

    try:
        asyncio.run(send())
    except BaseException:
        pass
    assert "via asyncio.IocpProactor.sendto" in "".join(cloud_access_refusals())


def test_a_credential_store_is_refused(cloud_access_refusals, tmp_path, monkeypatch):
    store = tmp_path / ".azure"
    store.mkdir()
    monkeypatch.setattr(guard, "CREDENTIAL_STORES", tuple(guard._forms(store)))
    _expect_refused(
        cloud_access_refusals,
        "open",
        lambda: (store / "msal_token_cache.bin").write_bytes(b"x"),
    )
    (tmp_path / "elsewhere.bin").write_bytes(b"x")
    assert cloud_access_refusals() == []


def test_the_session_knows_this_machines_credential_stores():
    assert any(store.endswith(".azure") for store in guard.CREDENTIAL_STORES)
    assert os.environ[guard.IDENTITY]


def test_a_real_sdk_credential_with_a_fake_transport_runs(cloud_access_refusals):
    from azure.core.credentials import AccessToken
    from azure.identity import ChainedTokenCredential

    class Fake:
        def get_token(self, *scopes, **kwargs):
            return AccessToken("fake", 0)

    assert ChainedTokenCredential(Fake()).get_token("scope").token == "fake"
    assert cloud_access_refusals() == []


def test_a_farm_connection_is_refused(cloud_access_refusals):
    from temporalio.service import ConnectConfig, ServiceClient

    async def connect():
        await asyncio.wait_for(
            ServiceClient.connect(ConnectConfig(target_host="192.0.2.1:7233")), 2
        )

    _expect_refused(
        cloud_access_refusals, "temporalio.service.connect", lambda: asyncio.run(connect())
    )


def test_the_remote_cache_in_rw_mode_is_refused(cloud_access_refusals, monkeypatch):
    """#3822's shape: rw without a fake backend, on a machine that may be logged in."""
    monkeypatch.syspath_prepend(str(REPO_ROOT / "cad" / "scripts"))
    import _artifact_cache as cache

    monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "rw")
    monkeypatch.setattr(cache, "_BACKEND", cache._UNSET)
    monkeypatch.setattr(cache, "_PREWARMED", None)
    with pytest.raises(CloudAccessBlocked):
        cache.list_sidecars("machinist-review/probe/")
    assert BLOCKED in "".join(cloud_access_refusals())


_CHILD_CONNECTS = (
    "import socket\n"
    "socket.create_connection(('192.0.2.1', 443), timeout=0.5)\n"
)


def test_a_python_child_reaching_the_cloud_is_refused(cloud_access_refusals):
    result = subprocess.run(
        [sys.executable, "-c", _CHILD_CONNECTS],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == REFUSED_EXIT, result.stderr
    assert MARKER in os.environ
    assert "child process of" in "".join(cloud_access_refusals())


@pytest.mark.parametrize(
    "mode", ["test", "collection", "xdist", "xdist-maxfail", "consumed", "xdist-consumed"]
)
def test_nested_pytest_forwards_only_unconsumed_refusals(
    tmp_path, cloud_access_refusals, mode
):
    # A private pytest project uses the real hooks without collecting this suite.
    shutil.copy2(REPO_ROOT / "conftest.py", tmp_path / "conftest.py")
    guard_dir = tmp_path / "tests" / "_child_guard"
    guard_dir.mkdir(parents=True)
    for name in (
        "sitecustomize.py", "harmonic_solidworks_guard.py", "harmonic_cloud_guard.py"
    ):
        shutil.copy2(REPO_ROOT / "tests" / "_child_guard" / name, guard_dir / name)
    probe = (
        "try:\n"
        "    socket.create_connection(('192.0.2.1', 443), timeout=0.5)\n"
        "except BaseException:\n"
        "    pass\n"
    )
    if mode == "collection":
        source = "import socket\n" + probe
    else:
        source = "import socket\n\ndef test_probe(cloud_access_refusals):\n"
        source += "".join("    " + line + "\n" for line in probe.splitlines())
        if mode in {"consumed", "xdist-consumed"}:
            source += "    assert cloud_access_refusals()\n"
    (tmp_path / "test_probe.py").write_text(source, encoding="utf-8")
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    if mode.startswith("xdist"):
        command.extend(["-n", "2", "--dist", "loadfile"])
        if mode == "xdist-maxfail":
            command.append("--maxfail=1")
    else:
        command.extend(["-p", "no:xdist"])
    result = subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True, check=False, timeout=300
    )
    assert "INTERNALERROR" not in result.stdout + result.stderr
    # Ignoring the nested status must not hide a refusal from the caller.
    recorded = "".join(cloud_access_refusals())
    if mode in {"consumed", "xdist-consumed"}:
        assert result.returncode == 0, result.stdout + result.stderr
        assert recorded == ""
    else:
        assert "via socket.connect" in recorded, result.stdout + result.stderr
        assert "test_probe.py" in recorded or mode == "collection"
        assert result.returncode != 0

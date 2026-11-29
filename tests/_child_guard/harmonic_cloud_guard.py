"""Refuse the cloud from a pytest session and every Python child it starts.

A test never reaches the shared remote artifact cache, an Azure credential or
the build farm. On 2026-11-29 a test that switched the cache to ``rw`` without
faking its backend ran the real ``DefaultAzureCredential`` (``az account
get-access-token``), listed the shared cache and uploaded its fixture PDF to it
(#3822). Environment defaults alone (``HARMONIC_REMOTE_CACHE_MODE=off``, no
``AZURE_*`` variables) cannot stop a test that sets the mode itself on a
machine with an active ``az login``.

Refused, whatever the code under test patched above them:

* a connection to anything but this machine: ``socket.connect``/``sendto``
  audit events, which no test can unregister, and the Windows proactor's
  ``ConnectEx``, which raises no audit event;
* a process that runs this machine's real Azure CLI (``az``, ``azd``,
  ``azcopy``, as found on the session's ``PATH`` when it started), directly or
  through ``cmd /c``, or ``python -m azure.cli``, or an Az PowerShell cmdlet
  (also inside ``-EncodedCommand``, as ``AzurePowerShellCredential`` sends it);
* opening anything in this user's Azure credential stores (the Azure CLI's
  ``~/.azure``, azd's ``~/.azd`` and the shared MSAL cache in
  ``%LOCALAPPDATA%\\.IdentityService``);
* a Temporal connection to anything but this machine: the farm's client
  connects from Rust, below Python's sockets.

Collaborator identity decides, not the call: a test that puts a fake ``az``
first on ``PATH`` or gives a real SDK credential a fake transport is hermetic
and keeps running.

The root conftest installs this in the pytest process and puts this directory
on ``PYTHONPATH``; ``sitecustomize`` installs it in each Python child when
:data:`MARKER` is set. Every refusal is appended to the log :data:`MARKER`
names, so the test that caused it fails even if the code under test swallowed
the exception or the child's exit code hid it. Real builds never set it.
"""

import base64
import binascii
import ipaddress
import json
import ntpath
import os
import re
import shutil
import sys

MARKER = "HARMONIC_TEST_FORBID_CLOUD"
# The real CLIs and credential stores, resolved once by the outermost pytest
# session: a test may put a fake ``az`` first on the PATH its children inherit.
IDENTITY = "HARMONIC_TEST_CLOUD_IDENTITY"
# Distinct from the SolidWorks guard's 97.
REFUSED_EXIT = 96
BLOCKED = "Cloud access blocked"

# Set by the root conftest in a pytest process: refuse by raising and recording
# rather than ending the process (an xdist worker loads sitecustomize first).
_pytest_refuse = None
_installed = False

CLI_NAMES = frozenset({"az", "azd", "azcopy"})
_CLI_SUFFIXES = ("", ".cmd", ".exe", ".bat", ".ps1")
# Real paths (normcased) of this machine's Azure CLIs, and its credential stores.
REAL_CLIS: frozenset[str] = frozenset()
CREDENTIAL_STORES: tuple[str, ...] = ()

_TOKEN = re.compile(r'"([^"]*)"|\'([^\']*)\'|([^\s&|();<>^`,]+)')
# Az PowerShell cmdlets are Verb-AzNoun (Get-AzAccessToken, Invoke-AzVMRunCommand).
_AZ_CMDLET_STRICT = re.compile(r"\b[A-Z][a-z]+-Az[A-Z]\w*")
_AZ_CMDLET_LOWER = re.compile(r"\b(?:get-azaccesstoken|connect-azaccount)\b")


class CloudAccessBlocked(BaseException):
    """A test reached for the cloud: the remote cache, Azure or the farm.

    Not an ``Exception``: the cache's retries and its every-error-is-a-miss
    fallback, and a credential chain's ``except Exception``, would otherwise
    absorb it and spend their backoffs before the test fails."""


def _real(path):
    return os.path.normcase(os.path.realpath(path))


def snapshot_identity():
    """Resolve the real CLIs and stores, unless an outer session already did."""
    if os.environ.get(IDENTITY):
        return
    clis = set()
    for name in CLI_NAMES:
        for suffix in _CLI_SUFFIXES:
            found = shutil.which(name + suffix)
            if found:
                clis.add(_real(found))
    home = os.path.expanduser("~")
    stores = {
        os.environ.get("AZURE_CONFIG_DIR") or os.path.join(home, ".azure"),
        os.path.join(home, ".azd"),
    }
    if os.environ.get("LOCALAPPDATA"):
        stores.add(os.path.join(os.environ["LOCALAPPDATA"], ".IdentityService"))
    os.environ[IDENTITY] = json.dumps(
        {"clis": sorted(clis), "stores": sorted(_real(store) for store in stores)}
    )


def _load_identity():
    global REAL_CLIS, CREDENTIAL_STORES
    identity = json.loads(os.environ.get(IDENTITY) or "{}")
    REAL_CLIS = frozenset(identity.get("clis", ()))
    CREDENTIAL_STORES = tuple(identity.get("stores", ()))


def _words(args, executable=None):
    parts = args if isinstance(args, (list, tuple)) else [args]
    for part in [executable, *parts]:
        if part is None:
            continue
        text = os.fsdecode(part) if isinstance(part, (str, bytes, os.PathLike)) else str(part)
        # An argv element is one word, however many spaces its path holds.
        yield text.strip()
        for match in _TOKEN.finditer(text):
            yield next(group for group in match.groups() if group is not None)


def _is_real_cli(word, path):
    stem = ntpath.basename(word).lower()
    for suffix in _CLI_SUFFIXES[1:]:
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    if stem not in CLI_NAMES:
        return False
    if "/" in word or "\\" in word:
        found = word
    else:
        found = shutil.which(word, path=path)
    return bool(found) and _real(found) in REAL_CLIS


def _encoded_commands(words):
    """The text of a PowerShell ``-EncodedCommand`` (any accepted prefix)."""
    words = list(words)
    for flag, value in zip(words, words[1:]):
        if flag.lower().startswith("-e") and "-encodedcommand".startswith(flag.lower()):
            try:
                yield base64.b64decode(value, validate=True).decode("utf-16-le")
            except (binascii.Error, ValueError):
                continue


def runs_the_cloud(args, executable=None, env=None):
    """Does this command line run a real Azure CLI or an Az PowerShell cmdlet?"""
    path = env.get("PATH") if env is not None else None
    words = list(_words(args, executable))
    texts = [*words, *_encoded_commands(words)]
    for text in texts:
        if _AZ_CMDLET_STRICT.search(text) or _AZ_CMDLET_LOWER.search(text.lower()):
            return True
    for word in words:
        if word.lower() == "azure.cli" or _is_real_cli(word, None):
            return True
        if path is not None and _is_real_cli(word, path):
            return True
    return False


def opens_a_credential_store(path):
    if isinstance(path, int) or not CREDENTIAL_STORES:
        return False
    try:
        target = os.path.normcase(os.path.abspath(os.fsdecode(path)))
    except (TypeError, ValueError):
        return False
    return any(
        target == store or target.startswith(store + os.sep) for store in CREDENTIAL_STORES
    )


def is_local_host(host):
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).strip().strip("[]").lower()
    if host in ("", "localhost") or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        # Any other name resolves to who knows where: refuse it.
        return False
    if address.version == 6 and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_loopback or address.is_unspecified


def is_local_address(address):
    """A socket address on this machine: loopback, unspecified or a local socket."""
    if isinstance(address, tuple):
        return bool(address) and is_local_host(address[0])
    # AF_UNIX paths and the like never leave the machine.
    return True


def _target_host(target):
    host, separator, port = str(target).rpartition(":")
    if not separator or not port.isdigit():
        host = str(target)
    return host


def make_audit_hook(refuse):
    def audit(event, args):
        if event == "open":
            if opens_a_credential_store(args[0]):
                refuse(event, args[0])
        elif event in ("socket.connect", "socket.sendto"):
            if not is_local_address(args[1]):
                refuse(event, args[1])
        elif event == "os.system":
            if runs_the_cloud(args[0]):
                refuse(event, args[0])
        elif event in ("os.spawn", "os.exec", "subprocess.Popen"):
            env = None
            if event == "os.spawn":
                executable, argv = args[1], args[2]
            else:
                executable, argv = args[0], args[1]
                env = args[3] if event == "subprocess.Popen" else args[2]
            if not isinstance(argv, (str, bytes, os.PathLike)):
                argv = list(argv)
            if runs_the_cloud(argv, executable, env if isinstance(env, dict) else None):
                refuse(event, argv)
        elif event == "_winapi.CreateProcess":
            if runs_the_cloud(args[1], args[0]):
                refuse(event, args[1])

    return audit


def guard_temporal(module, refuse):
    """Refuse a Temporal connection to anything but this machine."""
    bridge = getattr(module, "_BridgeServiceClient", None)
    original = getattr(bridge, "connect", None)
    if original is None or getattr(original, "_harmonic_cloud_guard", False):
        return

    async def connect(config):
        if not is_local_host(_target_host(config.target_host)):
            refuse("temporalio.service.connect", config.target_host)
        return await original(config)

    connect._harmonic_cloud_guard = True
    bridge.connect = staticmethod(connect)


def guard_proactor(module, refuse):
    """``asyncio``'s Windows proactor connects through ``ConnectEx``, unaudited."""
    proactor = getattr(module, "IocpProactor", None)
    original = getattr(proactor, "connect", None)
    if original is None or getattr(original, "_harmonic_cloud_guard", False):
        return

    def connect(self, conn, address):
        if not is_local_address(address):
            refuse("asyncio.IocpProactor.connect", address)
        return original(self, conn, address)

    connect._harmonic_cloud_guard = True
    proactor.connect = connect


_MODULE_GUARDS = {
    "temporalio.service": guard_temporal,
    "asyncio.windows_events": guard_proactor,
}


def install(refuse):
    """Install every refusal in this process, once; later loads are guarded too."""
    global _installed
    if _installed:
        return
    _installed = True
    _load_identity()
    from importlib.machinery import ExtensionFileLoader, SourceFileLoader

    def guard_loaded(module):
        guard = _MODULE_GUARDS.get(module.__name__)
        if guard is not None:
            guard(module, refuse)

    for loader_class in (SourceFileLoader, ExtensionFileLoader):
        original = loader_class.exec_module

        def exec_module(self, module, original=original):
            original(self, module)
            guard_loaded(module)

        loader_class.exec_module = exec_module
    for name in _MODULE_GUARDS:
        if name in sys.modules:
            guard_loaded(sys.modules[name])
    sys.addaudithook(make_audit_hook(refuse))


def message(route, detail, where):
    test = os.environ.get("PYTEST_CURRENT_TEST", "<no test>")
    return (
        f"{BLOCKED} in {where}{test} via {route}: {str(detail)[:300]}\n"
        "A test must never reach the shared remote cache, an Azure credential "
        "or the build farm: install a fake (for the cache, a fake "
        "_artifact_cache._BACKEND or patch _artifact_cache._backend).\n"
    )


def record(text):
    try:
        with open(os.environ.get(MARKER, ""), "a", encoding="utf-8") as log:
            log.write(text)
    except OSError:
        pass


def _child_refuse(route, detail):
    if _pytest_refuse is not None:
        return _pytest_refuse(route, detail)
    text = message(route, detail, "a child process of ")
    record(text)
    try:
        os.write(2, text.encode("utf-8", "replace"))
    finally:
        os._exit(REFUSED_EXIT)


def install_child_guard():
    """Refuse the cloud in this process; any refusal ends it."""
    install(_child_refuse)

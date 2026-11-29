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
import collections.abc
import functools
import ipaddress
import json
import ntpath
import os
import re
import shutil
import sys
import threading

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
# This process's refusal log, pinned when the guard is installed: a test may
# change or drop MARKER in os.environ.
_log = None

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


def _forms(path):
    """``path`` as written and with links, junctions and 8.3 names resolved."""
    return {os.path.normcase(os.path.abspath(path)), _real(path)}


def snapshot_identity():
    """Resolve the real CLIs and stores, unless an outer session already did."""
    if not os.environ.get(IDENTITY):
        clis = set()
        for name in CLI_NAMES:
            for suffix in _CLI_SUFFIXES:
                found = shutil.which(name + suffix)
                if found:
                    clis.add(_real(found))
        home = os.path.expanduser("~")
        stores = [os.path.join(home, ".azure"), os.path.join(home, ".azd")]
        if os.environ.get("AZURE_CONFIG_DIR"):
            stores.append(os.environ["AZURE_CONFIG_DIR"])
        if os.environ.get("LOCALAPPDATA"):
            stores.append(os.path.join(os.environ["LOCALAPPDATA"], ".IdentityService"))
        os.environ[IDENTITY] = json.dumps(
            {
                "clis": sorted(clis),
                "stores": sorted({form for store in stores for form in _forms(store)}),
            }
        )
    _load_identity()


def _load_identity():
    global REAL_CLIS, CREDENTIAL_STORES
    identity = json.loads(os.environ.get(IDENTITY) or "{}")
    REAL_CLIS = frozenset(identity.get("clis", ()))
    CREDENTIAL_STORES = tuple(identity.get("stores", ()))


def _tokens(text, depth=0):
    """Shell words of ``text``; a quoted word is also split, as a shell would."""
    for match in _TOKEN.finditer(text):
        quoted = match.group(1) if match.group(1) is not None else match.group(2)
        if quoted is None:
            yield match.group(3)
            continue
        yield quoted
        if depth < 3:
            yield from _tokens(quoted, depth + 1)


def _argv(args, executable=None):
    """``(program, words)``: what the OS starts, and every word of the line.

    Windows hands ``Popen``'s audit event, and ``CreateProcess``, one command
    string, so the program is its first token unless ``executable`` names it.
    """
    parts = args if isinstance(args, (list, tuple)) else [args]
    texts = [
        os.fsdecode(part) if isinstance(part, (str, bytes, os.PathLike)) else str(part)
        for part in parts
        if part is not None
    ]
    if executable is not None:
        texts.insert(0, os.fsdecode(executable))
    words = []
    program = None
    for text in texts:
        # An argv element is one word, however many spaces its path holds.
        words.append(text.strip())
        tokens = list(_tokens(text))
        if program is None:
            program = (
                text.strip() if isinstance(args, (list, tuple)) or executable else None
            ) or (tokens[0] if tokens else None)
        words.extend(tokens)
        # ``cmd /c "call "C:\Program Files\...\az.cmd" args"`` (or ``""C:\...``):
        # cmd strips the outermost pair, which pairs wrongly with the path's own.
        first, last = text.find('"'), text.rfind('"')
        if first < last:
            words.extend(_tokens(text[first + 1 : last]))
    return program, words


def _is_real_cli(word, path):
    stem = ntpath.basename(word).lower()
    for suffix in _CLI_SUFFIXES[1:]:
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    if stem not in CLI_NAMES:
        return False
    if "/" in word or "\\" in word:
        # A qualified path still takes PATHEXT: ``...\wbin\az`` runs az.cmd.
        found = shutil.which(word) or word
    else:
        found = shutil.which(word, path=path)
    return bool(found) and _real(found) in REAL_CLIS


def _encoded_commands(words):
    """The text of a PowerShell ``-EncodedCommand`` (any accepted prefix)."""
    for flag, value in zip(words, words[1:]):
        if flag.lower().startswith("-e") and "-encodedcommand".startswith(flag.lower()):
            try:
                yield base64.b64decode(value, validate=True).decode("utf-16-le")
            except (binascii.Error, ValueError):
                continue


def _env_path(env):
    if env is None:
        return None
    if sys.platform == "win32":
        return next((value for key, value in env.items() if key.upper() == "PATH"), None)
    return env.get("PATH")


def runs_the_cloud(args, executable=None, env=None, *, script=False):
    """Does this command line run a real Azure CLI or an Az PowerShell cmdlet?

    A bare name resolves as the child would find it: through ``env``'s PATH
    (a shell's words; a POSIX program), except that Windows looks up the
    program it starts on this process's PATH whatever ``env`` says.
    """
    child_path = _env_path(env)
    program, words = _argv(args, executable)
    if script:
        # A shell script's words: the OS starts none of them directly.
        program = None
    encoded = list(_encoded_commands(words))
    for text in [*words, *encoded]:
        if _AZ_CMDLET_STRICT.search(text) or _AZ_CMDLET_LOWER.search(text.lower()):
            return True
    for text in encoded:
        if runs_the_cloud(text, env=env, script=True):
            return True
    if program is not None and _is_real_cli(
        program, None if sys.platform == "win32" else child_path
    ):
        return True
    for word in words:
        if word.lower() == "azure.cli":
            return True
        if word != program and _is_real_cli(word, child_path):
            return True
    return False


def opens_a_credential_store(path):
    if isinstance(path, int) or not CREDENTIAL_STORES:
        return False
    try:
        target = os.path.normcase(os.path.abspath(os.fsdecode(path)))
    except (TypeError, ValueError):
        return False
    if _in_a_store(target):
        return True
    # The stores are listed as written and resolved. Another spelling (an 8.3
    # short name such as ``RUNNER~1``, or a link to the home or the store) is
    # resolved too; resolving every open would cost a handle each, so only a
    # path that has a ``~`` or names a store's directory.
    if "~" in target or any(name in target for name in _store_names(CREDENTIAL_STORES)):
        return _in_a_store(_real(target))
    return False


@functools.lru_cache(maxsize=4)
def _store_names(stores):
    return frozenset(os.path.basename(store) for store in stores)


def _in_a_store(target):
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
    """The host of ``host:port``, ``[v6]:port``, or a bare host or v6 literal."""
    target = str(target)
    if target.startswith("["):
        return target[1 : target.find("]")] if "]" in target else target
    host, separator, port = target.rpartition(":")
    if separator and port.isdigit() and ":" not in host:
        return host
    return target


def make_audit_hook(refuse):
    # The ``(executable, command line)`` this thread's last ``subprocess.Popen``
    # event checked, for the ``_winapi.CreateProcess`` that follows it.
    popen = threading.local()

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
            if event == "os.spawn":
                executable, argv, env = args[1], args[2], args[3]
            elif event == "os.exec":
                executable, argv, env = args[0], args[1], args[2]
            else:
                executable, argv, env = args[0], args[1], args[3]
            if not isinstance(argv, (str, bytes, os.PathLike)):
                argv = list(argv)
            if not isinstance(env, collections.abc.Mapping):
                env = None
            if runs_the_cloud(argv, executable, env):
                refuse(event, argv)
            if event == "subprocess.Popen":
                popen.checked = (executable, argv)
        elif event == "_winapi.CreateProcess":
            # Popen's own CreateProcess was checked above, with the env this
            # event does not carry.
            checked, popen.checked = getattr(popen, "checked", None), None
            if checked != (args[0], args[1]) and runs_the_cloud(args[1], args[0]):
                refuse(event, args[1] or args[0])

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
    """``asyncio``'s Windows proactor connects and sends through ``ConnectEx``
    and ``WSASendTo``, which raise no audit event."""
    proactor = getattr(module, "IocpProactor", None)
    original = getattr(proactor, "connect", None)
    if original is None or getattr(original, "_harmonic_cloud_guard", False):
        return

    def connect(self, conn, address):
        if not is_local_address(address):
            refuse("asyncio.IocpProactor.connect", address)
        return original(self, conn, address)

    original_sendto = proactor.sendto

    def sendto(self, conn, buf, flags=0, addr=None):
        if addr is not None and not is_local_address(addr):
            refuse("asyncio.IocpProactor.sendto", addr)
        return original_sendto(self, conn, buf, flags, addr)

    connect._harmonic_cloud_guard = True
    proactor.connect = connect
    proactor.sendto = sendto


_MODULE_GUARDS = {
    "temporalio.service": guard_temporal,
    "asyncio.windows_events": guard_proactor,
}


def install(refuse):
    """Install every refusal in this process, once; later loads are guarded too."""
    global _installed, _log
    # A worker's sitecustomize installed first, possibly before the identity
    # was known; the session's own install refreshes what it refuses.
    _log = os.environ.get(MARKER)
    _load_identity()
    if _installed:
        return
    _installed = True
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
        with open(_log or "", "a", encoding="utf-8") as log:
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

"""Suite-wide test isolation for the whole repository (``cad/scripts`` and ``tests``)."""

import _thread
import atexit
import ctypes
import hashlib
import importlib
import importlib.util
import os
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import traceback
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent


def _pid_is_alive(pid: int) -> bool:
    """Return True if ``pid`` is currently running (used to prune dead test temp dirs)."""
    if pid <= 0 or pid > 0xFFFFFFFF:
        return False
    if sys.platform == "win32":
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        process_query_limited_information = 0x1000
        still_active = 259
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _is_writable_dir_candidate(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".probe-{os.getpid()}-{secrets.token_hex(4)}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def _repo_temp_bucket_name(repo_root: Path) -> str:
    resolved = os.path.normcase(os.path.realpath(repo_root))
    digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:8]
    slug = (
        "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in repo_root.name)
        or "repo"
    )
    return f"{slug}-{digest}"


def _resolve_test_temp_bucket(repo_root: Path) -> Path:
    """Pick a Defender-excluded, checkout-external temp root for pytest (#885).

    On Windows workstations where ``C:\\src`` exists (Defender-excluded), test
    temp output lands under ``C:\\src\\.test-tmp\\<repo>-<hash>`` so neither
    ``%TEMP%`` (Defender churn) nor the checkout itself (which breaks archive
    cache, blind machinist-review, and seat-parking isolation checks) holds
    test churn. Elsewhere, prefer a sibling ``.harmonic-test-tmp`` directory
    outside both the checkout and the ambient ``%TEMP%``, falling back to the
    gitignored ``<repo>/.test-tmp``.
    """
    override = os.environ.get("HARMONIC_TEST_TMP_ROOT", "").strip()
    if override:
        bucket = Path(override)
        bucket.mkdir(parents=True, exist_ok=True)
        return bucket

    repo_resolved = repo_root.resolve()
    bucket_name = _repo_temp_bucket_name(repo_resolved)
    candidates: list[Path] = []
    if sys.platform == "win32":
        c_src = Path("C:/src")
        if c_src.is_dir():
            c_src_tmp = c_src / ".test-tmp" / bucket_name
            if not c_src_tmp.resolve().is_relative_to(repo_resolved):
                candidates.append(c_src_tmp)

    ambient_temps = [
        Path(val).resolve()
        for key in ("TMP", "TEMP", "TMPDIR")
        if (val := os.environ.get(key))
    ]
    sibling_base = repo_resolved.parent / ".harmonic-test-tmp"
    sibling_outside_repo = (
        repo_resolved.parent != repo_resolved
        and not sibling_base.is_relative_to(repo_resolved)
    )
    if sibling_outside_repo and not any(
        sibling_base == temp or sibling_base.is_relative_to(temp)
        for temp in ambient_temps
    ):
        candidates.append(sibling_base / bucket_name)
    elif sibling_outside_repo:
        # Even when the checkout itself lives inside an ambient temp root
        # (e.g. /tmp/work/repo), keep the sibling bucket outside REPO_ROOT so
        # checkout-external isolation checks still hold.
        candidates.append(sibling_base / bucket_name)

    candidates.append(repo_resolved / ".test-tmp")
    for candidate in candidates:
        if _is_writable_dir_candidate(candidate):
            return candidate
    return candidates[-1]


def _prune_stale_session_dirs(bucket: Path) -> None:
    """Remove session temp dirs left by dead processes so the bucket stays bounded."""
    try:
        entries = list(bucket.iterdir())
    except OSError:
        return
    for entry in entries:
        if not entry.is_dir() or not entry.name.startswith("s-"):
            continue
        parts = entry.name.split("-")
        if len(parts) < 3 or not parts[1].isdigit():
            continue
        if _pid_is_alive(int(parts[1])):
            continue
        _cleanup_tree(entry)


def _remove_readonly(func, path, _exc) -> None:
    try:
        mode = stat.S_IRWXU if os.path.isdir(path) else (stat.S_IWRITE | stat.S_IREAD)
        os.chmod(path, mode)
        func(path)
    except OSError:
        pass


def _cleanup_tree(path: Path) -> None:
    if not path.exists():
        return
    try:
        shutil.rmtree(path, onexc=_remove_readonly)
    except OSError:
        pass


def _setup_session_temp() -> tuple[Path | None, Path]:
    """Redirect session temp files out of ``%TEMP%`` before any scratch is created."""
    worker_id = os.environ.get("PYTEST_XDIST_WORKER")
    controller_tmp = os.environ.get("_HARMONIC_SESSION_TMP_DIR")
    if controller_tmp and Path(controller_tmp).is_dir():
        # Reuse the outer pytest session root for both xdist workers and nested
        # pytest subprocesses (e.g. copied conftest.py tests) so nested runs do
        # not leak orphan per-tmp_path buckets under C:\src\.test-tmp\.
        prefix = f"w-{worker_id}" if worker_id else "n"
        child_tmp = (
            Path(controller_tmp)
            / f"{prefix}-{os.getpid()}-{secrets.token_hex(3)}"
        )
        child_tmp.mkdir(parents=True, exist_ok=True)
        for var in ("TMP", "TEMP", "TMPDIR"):
            os.environ[var] = str(child_tmp)
        tempfile.tempdir = str(child_tmp)
        # Clean only this child's subdir; the outer controller owns the session root.
        atexit.register(_cleanup_tree, child_tmp)
        return None, child_tmp

    bucket = _resolve_test_temp_bucket(_REPO_ROOT)
    _prune_stale_session_dirs(bucket)
    session_root = bucket / f"s-{os.getpid()}-{secrets.token_hex(4)}"
    session_tmp = session_root / "tmp"
    session_tmp.mkdir(parents=True, exist_ok=True)
    for var in ("TMP", "TEMP", "TMPDIR"):
        os.environ[var] = str(session_tmp)
    os.environ["_HARMONIC_SESSION_TMP_DIR"] = str(session_tmp)
    tempfile.tempdir = str(session_tmp)
    # Registered first so LIFO atexit runs it after _SCRATCH and telemetry close.
    atexit.register(_cleanup_tree, session_root)
    return session_root, session_tmp


_SESSION_TMP_ROOT, _SESSION_TMP_DIR = _setup_session_temp()

# Isolate the session's environment before anything imports product code:
# collection imports test modules (and through them dodo, _artifact_cache,
# _telemetry, _farm), which read these at import or first use, before any
# autouse fixture runs. Every child a test starts inherits the same settings.
# Tests of these variables set them explicitly with monkeypatch.
_SCRATCH = tempfile.TemporaryDirectory(
    prefix="harmonic-tests-", ignore_cleanup_errors=True
)
# Registered before anything imports _telemetry, so it runs after telemetry's
# own exit hook has closed the capture files it keeps in this directory.
atexit.register(_SCRATCH.cleanup)
# Never pull from or publish to the shared remote cache (the default mode is rw).
os.environ["HARMONIC_REMOTE_CACHE_MODE"] = "off"
# CI splits check:recipe across jobs (.github/workflows/offline-gates.yml):
# HARMONIC_TEST_SHARD="i/N" keeps only the tests whose node id hashes to shard
# i of N (pytest_collection_modifyitems). Read once and removed, so a pytest
# that a test starts runs its whole selection; xdist workers get it from the
# controller instead (pytest_configure_node).
_TEST_SHARD = os.environ.pop("HARMONIC_TEST_SHARD", None)
# Never reach the real build farm: no inherited executor or farm run identity,
# and a pool configuration path that does not exist.
for _name in [*os.environ]:
    if _name == "HARMONIC_EXECUTOR" or _name.startswith("HARMONIC_FARM_"):
        del os.environ[_name]
os.environ["SOLIDWORKS_POOL_CONFIG"] = str(Path(_SCRATCH.name) / "no-pool-config.json")
# The pool marks a farm leaf's process with ``farm.execution``; a test never is one.
_attributes = os.environ.get("OTEL_RESOURCE_ATTRIBUTES")
if _attributes is not None:
    os.environ["OTEL_RESOURCE_ATTRIBUTES"] = ",".join(
        entry
        for entry in _attributes.split(",")
        if entry.partition("=")[0].strip() != "farm.execution"
    )
os.environ["HARMONIC_SW_AUTOSTART"] = "0"
# No inherited opt-in to the machine's SolidWorks seat (dodo._com_seat).
os.environ.pop("HARMONIC_LOCAL_SEAT", None)
# A farm leaf's seat-verdict target: a test watchdog that aborts must never
# write the pool's file and make it condemn the leaf's live seat.
os.environ.pop("HARMONIC_SEAT_VERDICT", None)
# Cross-process COM seat crash-poison path and pre-startup crash baseline set by
# dodo._com_seat: a test watchdog must never write to a live seat's poison file
# or inherit a host seat's crash-PID baseline.
os.environ.pop("HARMONIC_COM_CRASH_STATE", None)
os.environ.pop("HARMONIC_WATCHDOG_BASELINE_CRASH_PIDS", None)
# No credentials for the cache or any other Azure resource.
for _name in (
    "HARMONIC_CACHE_SAS",
    "AZURE_CLIENT_ID",
    "AZURE_CLIENT_SECRET",
    "AZURE_TENANT_ID",
    "AZURE_CLIENT_CERTIFICATE_PATH",
    "AZURE_CLIENT_CERTIFICATE_PASSWORD",
    "AZURE_FEDERATED_TOKEN_FILE",
    "AZURE_STORAGE_CONNECTION_STRING",
    "AZURE_STORAGE_KEY",
    "AZURE_STORAGE_SAS_TOKEN",
    # A host's narrowing of DefaultAzureCredential's chain.
    "AZURE_TOKEN_CREDENTIALS",
):
    os.environ.pop(_name, None)
# Export no telemetry (an empty endpoint disables its signal), and capture the
# JSONL files in scratch rather than the checkout's cad/out/reports/telemetry.
for _name in (
    "OTEL_EXPORTER_OTLP_ENDPOINT",
    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT",
    "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT",
):
    os.environ[_name] = ""
os.environ["HARMONIC_TELEMETRY_DIR"] = str(Path(_SCRATCH.name) / "telemetry")

# A test process never starts (or kills) SolidWorks. On amet a start takes the
# licence farm worker w15 shares; on a worker it takes the seat from the build.
# NOSW_GUARD=0 turns this off for deliberate operator work, matching the shared
# sitecustomize guard agents load with PYTHONPATH.
#
# What counts as a start lives in one module, shared with the guard every
# Python child of this session loads through ``sitecustomize``: a child
# (``python -m doit``, ``build.py``, a git diff helper) is past every patch in
# this process. On 2026-10-11 orphaned ``doit -n`` workers ran a COM build
# script that started sldworks.exe on the licence w15 shares.
_CHILD_GUARD_DIR = Path(__file__).resolve().parent / "tests" / "_child_guard"


def _load_child_guard(name):
    # A worker already loaded this module through sitecustomize. Keep that same
    # module so its installed wrappers and audit hooks see the pytest handoff.
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, _CHILD_GUARD_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_guard = _load_child_guard("harmonic_solidworks_guard")
_cloud = _load_child_guard("harmonic_cloud_guard")
# The log every refusal of the cloud is recorded in (this process's and its
# children's), how much of it has been reported, and an xdist controller's log
# a worker hands its leftovers to.
_cloud_log: str | None = None
_cloud_log_read = 0
_cloud_parent_log: str | None = None
_refused: list[str] = []
# The log this session's guarded children record their refusals in, and how
# much of it has been reported.
_child_log: str | None = None
_child_log_read = 0
_parent_child_log: str | None = None


class SolidWorksLaunchBlocked(RuntimeError):
    """A test tried to start or kill SolidWorks."""


def _guard_disabled() -> bool:
    return os.environ.get("NOSW_GUARD", "1").strip().lower() in {
        "0",
        "false",
        "no",
        "off",
    }


def _refuse(route, detail):
    stack = "".join(traceback.format_stack(limit=25)[:-2])
    test = os.environ.get("PYTEST_CURRENT_TEST", "<no test>")
    message = (
        f"SolidWorks launch blocked in {test} via {route}: {str(detail)[:300]}\n"
        "A test must never start SolidWorks or a COM build on the machine "
        "running it: inject a fake runner, adapter or subprocess instead "
        "(NOSW_GUARD=0 only for deliberate operator work).\n"
        f"Caller stack:\n{stack}"
    )
    _refused.append(message)
    raise SolidWorksLaunchBlocked(message)


def _install_launch_guard():
    original_init = subprocess.Popen.__init__

    def guarded_init(self, args, *rest, **kwargs):
        if _guard.launches_solidworks(args, kwargs.get("executable")):
            _refuse("subprocess.Popen", args)
        original_init(self, args, *rest, **kwargs)

    subprocess.Popen.__init__ = guarded_init

    if hasattr(os, "startfile"):

        def refuse_startfile(path, *args, **kwargs):
            _refuse("os.startfile", path)

        os.startfile = refuse_startfile

    original_system = os.system

    def guarded_system(command):
        if _guard.launches_solidworks(command):
            _refuse("os.system", command)
        return original_system(command)

    os.system = guarded_system
    # Below these: ``nt.spawn*``/``exec*``/``system``/``startfile``, the shell
    # ``cmd /c`` line Popen and os.system compose, and a ctypes binding of a
    # native process or shell launcher.
    sys.addaudithook(_guard.make_audit_hook(_refuse))


def _install_activation_guard():
    """Every entry point in the shared tables, for the session.

    COM activation, the native process creators (``_winapi``/``win32process``
    ``CreateProcess``, below ``Popen``), shell command runners and the launch
    entry points refused outright. The process guard above cannot see most of
    these: ``SldWorks.Application``'s LocalServer32 is SLDWORKS.exe itself, so
    a Dispatch starts SolidWorks without any Popen. Collection is covered too.
    """
    class_ids = _guard.launcher_class_ids()
    # The vendored adapter imports only from cad/scripts; append it so its
    # launch entry points are bound here, before any test imports them. A
    # private nested project (a copy of this conftest) has no adapter to guard.
    scripts = Path(__file__).resolve().parent / "cad" / "scripts"
    if scripts.is_dir() and str(scripts) not in sys.path:
        sys.path.append(str(scripts))
    for module_name in _guard.GUARDED_MODULES:
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            if module_name.startswith("solidworks_mcp.") and scripts.is_dir():
                raise
            continue
        _guard.guard_module(module_name, module, _refuse, class_ids)


def _put_child_guards_on_pythonpath():
    entries = os.environ.get("PYTHONPATH", "").split(os.pathsep)
    if str(_CHILD_GUARD_DIR) not in entries:
        os.environ["PYTHONPATH"] = os.pathsep.join(
            [str(_CHILD_GUARD_DIR), *filter(None, entries)]
        )


def _guard_child_processes(config):
    """Give a worker its own log; its nested descendants keep that same log."""
    global _child_log, _child_log_read
    if hasattr(config, "workerinput") or not os.environ.get(_guard.MARKER):
        handle, path = tempfile.mkstemp(prefix="solidworks-refusals-", suffix=".log")
        os.close(handle)
        os.environ[_guard.MARKER] = path
    _child_log = os.environ[_guard.MARKER]
    _child_log_read = os.path.getsize(_child_log)
    _put_child_guards_on_pythonpath()


def _refuse_cloud(route, detail):
    stack = "".join(traceback.format_stack(limit=25)[:-2])
    text = _cloud.message(route, detail, "") + f"Caller stack:\n{stack}"
    _cloud.record(text)
    raise _cloud.CloudAccessBlocked(text)


def _install_cloud_guard(config):
    """Refuse the remote cache, Azure and the farm here and in every Python child.

    On every platform and whatever ``NOSW_GUARD`` says: see
    ``tests/_child_guard/harmonic_cloud_guard.py``. Each session records in a
    log of its own, so sibling workers never fail each other's tests and a
    refusal a guard test consumes stays consumed. What a session did not
    consume goes up: an xdist worker's through ``workeroutput`` to its
    controller, a nested session's into the log of the session that started
    it, so the outer test fails too.
    """
    global _cloud_log, _cloud_log_read, _cloud_parent_log
    if not hasattr(config, "workerinput"):
        _cloud_parent_log = os.environ.get(_cloud.MARKER) or None
    handle, _cloud_log = tempfile.mkstemp(
        prefix="cloud-refusals-", suffix=".log", dir=_SCRATCH.name
    )
    os.close(handle)
    _cloud_log_read = 0
    os.environ[_cloud.MARKER] = _cloud_log
    _put_child_guards_on_pythonpath()
    # Inherited hooks must raise/record in this pytest host, not end the worker.
    _cloud._pytest_refuse = _refuse_cloud
    _cloud.snapshot_identity()
    _cloud.install(_refuse_cloud)


def _publish_cloud_refusals(refusals, config):
    """Hand refusals this session did not consume to the session above it."""
    if not refusals:
        return
    if hasattr(config, "workerinput"):
        _cloud_published.extend(refusals)
    elif _cloud_parent_log is not None:
        with open(_cloud_parent_log, "a", encoding="utf-8") as log:
            log.write("".join(refusals))


def _take_cloud_refusals():
    """Refusals of the cloud recorded here or in a child since the last call."""
    global _cloud_log_read
    if _cloud_log is None:
        return []
    try:
        with open(_cloud_log, encoding="utf-8") as log:
            log.seek(_cloud_log_read)
            text = log.read()
            _cloud_log_read = log.tell()
    except OSError:
        return []
    return [text] if text else []


# A worker's unconsumed refusals, for its controller; a controller's workers'
# refusals that no test failed on.
_cloud_published: list[str] = []
_cloud_unattributed: list[str] = []


def _child_refusals():
    """Refusals guarded children recorded since the last call."""
    global _child_log_read
    if _child_log is None:
        return []
    try:
        with open(_child_log, encoding="utf-8") as log:
            log.seek(_child_log_read)
            text = log.read()
            _child_log_read = log.tell()
    except OSError:
        return []
    return [text] if text else []


# dodo's COM chokepoint. Tests load dodo both by ``import dodo`` and as fresh
# ``spec_from_file_location`` copies, so every load of a ``dodo.py`` is guarded
# as it finishes executing. Collaborator identity, not the call, decides: a
# test that fakes ``_run_subprocess`` or dodo's ``subprocess.run``/``Popen`` is
# already hermetic and keeps exercising the real ``_exec_com``.
def _install_dodo_guard():
    original_exec_module = SourceFileLoader.exec_module

    def exec_module(self, module):
        original_exec_module(self, module)
        if os.path.basename(self.path).lower() == "dodo.py":
            _guard._guard_dodo(module, _refuse)

    SourceFileLoader.exec_module = exec_module
    if "dodo" in sys.modules:
        _guard._guard_dodo(sys.modules["dodo"], _refuse)


def _memoize_doit_plugin_entry_points():
    """Scan installed entry points once per session for doit's plugin lookups.

    Every in-process ``DoitMain`` asks ``importlib.metadata`` for each plugin
    category, and each ask reads the metadata of every installed distribution.
    Tests build many doit mains (``tests/test_farm_mode.py`` alone made 1,298
    such scans), and the installed distributions cannot change mid-session.
    The result is keyed by the exact query, so each group is still answered by
    the real lookup the first time.
    """
    try:
        import doit.plugin
    except ImportError:
        return
    lookup = doit.plugin.entry_points_impl()
    answers = {}

    def entry_points(**query):
        key = tuple(sorted(query.items()))
        if key not in answers:
            answers[key] = lookup(**query)
        return answers[key]

    doit.plugin.entry_points_impl = lambda: entry_points


class WatchdogExitBlocked(RuntimeError):
    """A test let the COM watchdog's hard exit fire."""


def _refuse_watchdog_exit(code):
    stack = "".join(traceback.format_stack(limit=25)[:-1])
    test = os.environ.get("PYTEST_CURRENT_TEST", "<no test>")
    message = (
        f"COM watchdog hard exit {code} refused in {test}: a watchdog or "
        "deadline fired, and the real exit would end pytest. A test that "
        "exercises an exit injects exit_fn or patches _watchdog._hard_exit.\n"
        f"Caller stack:\n{stack}"
    )
    _refused.append(message)
    if threading.current_thread() is threading.main_thread():
        raise WatchdogExitBlocked(message)
    watchdog = sys.modules.get("_watchdog")
    origin = getattr(watchdog, "_exit_origin", None)
    origin_kind = getattr(origin, "kind", None)
    origin_enum = getattr(watchdog, "_ExitOrigin", None)
    if origin_enum is not None and origin_kind is origin_enum.WATCHDOG:
        # Stop the firing watchdog so its loop does not re-refuse every poll,
        # and do not interrupt the main thread (#3182).
        dog = getattr(origin, "watchdog", None)
        if dog is not None:
            dog.stop()
        raise WatchdogExitBlocked(message)
    if origin_enum is not None and origin_kind is origin_enum.DEADLINE_MAIN_ACTIVE:
        # Interrupt main only when the deadline's guarded block is actually
        # running on the main thread (#3182).
        _thread.interrupt_main()
        return
    if origin_enum is not None and origin_kind is origin_enum.DEADLINE_OTHER:
        # Worker-thread block or FIRED/leave race: record without interrupting
        # the pytest main thread (#3182).
        return
    raise WatchdogExitBlocked(message)


def _install_watchdog_exit_guard():
    """Replace the watchdog's one hard exit for the session, collection included.

    ``_watchdog._hard_exit`` is ``os._exit``: a deadline or a default-exit
    ``Watchdog`` firing in a test would end pytest itself, with no report.
    The refusal is recorded like a launch, so it fails the test. On the main
    thread it raises; from a watchdog or deadline thread it interrupts the
    main thread instead, which a block stuck in Python code cannot ignore.
    Tests that exercise an exit patch ``_hard_exit`` or inject ``exit_fn``
    themselves. Importing the module here makes every later ``import
    _watchdog`` in this process return the guarded one.
    """
    scripts = Path(__file__).resolve().parent / "cad" / "scripts"
    if not (scripts / "_watchdog.py").is_file():
        return  # A private nested project (a copy of this conftest) has none.
    if "_watchdog" not in sys.modules:
        sys.path.insert(0, str(scripts))
        try:
            importlib.import_module("_watchdog")
        finally:
            sys.path.remove(str(scripts))
    sys.modules["_watchdog"]._hard_exit = _refuse_watchdog_exit


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    """Isolate the test session from the machine it runs on.

    Point the machine-wide build-graph syntax-facts store at a throwaway
    directory. ``_buildgraph`` persists parse results in ``%LOCALAPPDATA%`` so
    real graph loads skip re-parsing unchanged sources. A test may patch
    analyzer internals; were its results saved to the real store they would be
    served, under a genuine content key, to every later build on this machine.
    Tests therefore never read or write the real store. An explicit setting
    (``off`` or a path) is respected.

    Refuse every SolidWorks start from this process, as
    ``tests/_child_guard/harmonic_solidworks_guard.py`` defines it: a process
    (``subprocess`` down to ``_winapi``/``win32process`` ``CreateProcess``,
    ``os.system``, ``os.spawn*``/``exec*``, ``win32pipe.popen``) whose command
    line names SolidWorks or its launchers, is a shell-open helper or is a
    shell told to open something (``tasklist`` still reads the process
    table); ``os.startfile``, ``ShellExecute(Ex)``, ``WinExec``, services,
    other-user processes and ctypes process launchers; COM activation of, or
    binding to, SolidWorks, a SolidWorks document or a launcher class; the
    SolidworksMCP start/stop/launch entry points; and dodo's ``_exec_com``
    with a real runner. A refusal raises with the caller's stack and fails the
    test even if the code under test swallowed it. Every Python child loads
    the same refusals through ``tests/_child_guard/sitecustomize.py`` and
    exits on one, which fails the test that started it. On every platform,
    and whatever ``NOSW_GUARD`` says, the watchdog's hard exit is refused the
    same way instead of ending pytest.
    """
    if (
        _SESSION_TMP_ROOT is not None
        and not hasattr(config, "workerinput")
        and getattr(config.option, "basetemp", None) is None
    ):
        config.option.basetemp = str(_SESSION_TMP_ROOT / "basetemp")
    if _TEST_SHARD:
        _test_shard(_TEST_SHARD)  # a bad value fails before any worker starts
    _install_cloud_guard(config)
    _memoize_doit_plugin_entry_points()
    if "HARMONIC_BUILDGRAPH_CACHE" not in os.environ:
        os.environ["HARMONIC_BUILDGRAPH_CACHE"] = tempfile.mkdtemp(
            prefix="buildgraph-facts-"
        )
    # The OpenTelemetry SDK drops every span and log record when this is set,
    # and _telemetry builds its global providers once, on first use. Telemetry
    # tests read real records from in-memory exporters, so a shell exporting
    # it must not reach that first use or the children that inherit it.
    os.environ.pop("OTEL_SDK_DISABLED", None)
    # SolidWorks runs only on Windows; elsewhere there is nothing to start.
    if sys.platform == "win32" and not _guard_disabled():
        global _parent_child_log
        _parent_child_log = (
            None if hasattr(config, "workerinput") else os.environ.get(_guard.MARKER)
        )
        # Inherited hooks must raise/record in this pytest host, not terminate
        # the worker. Fresh Python descendants still use the hard-exit handler.
        _guard._pytest_refuse = _refuse
        _guard_child_processes(config)
        _install_launch_guard()
        _install_activation_guard()
        _install_dodo_guard()
    _install_watchdog_exit_guard()


@pytest.fixture
def solidworks_launch_refusals():
    """The refusals recorded so far in this test; a guard test clears them."""
    if _guard_disabled():
        pytest.skip("NOSW_GUARD=0: the SolidWorks launch guard is off")
    return _refused


@pytest.fixture
def solidworks_child_refusals():
    """Take the refusals guarded children recorded; a guard test consumes them."""
    if _guard_disabled():
        pytest.skip("NOSW_GUARD=0: the SolidWorks launch guard is off")
    return _child_refusals


def _take_refusals():
    taken = [*_refused, *_child_refusals()]
    _refused.clear()
    return taken


def _publish_nested_refusals(refusals, config):
    """Keep unconsumed refusals visible to the pytest session that launched us."""
    global _child_log_read
    if not refusals:
        return
    if hasattr(config, "workerinput"):
        # Return evidence through xdist, never through a sibling/controller log.
        config.workeroutput.setdefault("solidworks_refusals", []).extend(refusals)
    elif _parent_child_log is not None:
        with open(_parent_child_log, "a", encoding="utf-8") as log:
            log.write("\n".join(refusals) + "\n")
            if _parent_child_log == _child_log:
                _child_log_read = log.tell()


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error):
    # A crashed worker has no workeroutput. Publish completed workers' evidence
    # immediately: maxfail can finish the session before the final node exits.
    output = getattr(node, "workeroutput", {})
    _publish_nested_refusals(output.get("solidworks_refusals", []), node.config)
    _publish_cloud_refusals(output.get("cloud_refusals", []), node.config)
    _cloud_unattributed.extend(output.get("cloud_unattributed", []))


def pytest_sessionfinish(session, exitstatus):
    # Collection can abort before any autouse fixture gets to enforce the guard.
    _publish_nested_refusals(_take_refusals(), session.config)
    leftover = _take_cloud_refusals()
    _publish_cloud_refusals(leftover, session.config)
    workeroutput = getattr(session.config, "workeroutput", None)
    if workeroutput is not None:
        workeroutput["cloud_refusals"] = list(_cloud_published)
        workeroutput["cloud_unattributed"] = leftover
        return
    unattributed = [*_cloud_unattributed, *leftover]
    if unattributed:
        sys.stderr.write("Cloud access refused outside any test:\n" + "".join(unattributed))
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture
def cloud_access_refusals():
    """Take the refusals of the cloud so far; a guard test consumes them."""
    return _take_cloud_refusals


@pytest.fixture(autouse=True)
def _no_cloud_access(request):
    """Fail a test that reached for the remote cache, Azure or the farm.

    Even when the code under test swallowed the refusal (the cache treats a
    backend error as a miss) or a child's exit code hid it. A refusal outside
    any test body fails the next test rather than vanishing.
    """
    earlier = _take_cloud_refusals()
    if earlier:
        _publish_cloud_refusals(earlier, request.config)
        pytest.fail(
            "Cloud access refused before this test:\n" + "\n".join(earlier),
            pytrace=False,
        )
    yield
    refused = _take_cloud_refusals()
    if refused:
        _publish_cloud_refusals(refused, request.config)
        pytest.fail("Cloud access refused:\n" + "\n".join(refused), pytrace=False)


@pytest.fixture(autouse=True)
def _no_swallowed_solidworks_launch(request):
    """Fail a test whose code caught a refused launch instead of surfacing it.

    A child's refusal counts too, whatever its exit code did to the test. A
    refusal recorded outside any test body (collection, a wider-scoped
    fixture, an earlier teardown) fails the next test rather than vanishing.
    """
    earlier = _take_refusals()
    if earlier:
        _publish_nested_refusals(earlier, request.config)
        attempts = "\n".join(earlier)
        pytest.fail(
            f"SolidWorks launch attempt(s) refused before this test:\n{attempts}",
            pytrace=False,
        )
    yield
    refused = _take_refusals()
    if refused:
        _publish_nested_refusals(refused, request.config)
        attempts = "\n".join(refused)
        pytest.fail(f"SolidWorks launch attempt(s) refused:\n{attempts}", pytrace=False)


@pytest.fixture(autouse=True)
def _solidworks_autostart_off(monkeypatch):
    """Keep dodo's autostart and recovery paths off unless a test opts in.

    ``HARMONIC_SW_AUTOSTART`` defaults to on, so a test that reaches
    ``dodo._sw_ensure_once`` or ``dodo._exec_com`` without patching them would
    otherwise try to start or recover SolidWorks. A test that exercises that
    logic sets the variable itself and patches the lifecycle calls it reaches.
    Likewise no test inherits the local-seat opt-in (``HARMONIC_LOCAL_SEAT``);
    a test of the real ``dodo._com_seat`` sets it.
    """
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "0")
    monkeypatch.delenv("HARMONIC_LOCAL_SEAT", raising=False)


@pytest.fixture(autouse=True)
def _cache_refresh_isolated(monkeypatch):
    """Build refreshes must not change the synthetic graphs exercised by checks.

    check:* subprocesses inherit their build's carrier, but a test's fake tasks
    and cache modes are independent invocations. Tests of refresh set it explicitly.
    """
    monkeypatch.delenv("HARMONIC_CACHE_REFRESH", raising=False)


@pytest.fixture(autouse=True)
def _farm_run_isolated(monkeypatch):
    """A farm build's identity must not reach the tests its check:* gates run.

    ``farm_build.py _build`` exports the run's executor, commit, display name,
    leaf timeout, run id and run directory, and the producer adds the build id
    and admitted leaves; every check:* subprocess inherits them. A test that
    dispatches a fake leaf would then use the real budget in its workflow ID and
    record that fake leaf in the real run's directory, where ``farm_build.py
    cancel`` can never close it. Tests of these variables set them explicitly.
    """
    for name in list(os.environ):
        if name == "HARMONIC_EXECUTOR" or name.startswith("HARMONIC_FARM_"):
            monkeypatch.delenv(name)


@pytest.fixture
def saved_native_bytes():
    """Build the observed native DisplayLists envelope for parser-backed tests."""
    import struct
    import zlib

    def native(*flags):
        records = []
        for index, flag in enumerate(flags or (1,)):
            path = rf"C:\parts\part-{index}.SLDPRT".encode("utf-16le")
            records.append(
                b"\xff\xfe\xff"
                + bytes([len(path) // 2])
                + path
                + b"\x00" * 8
                + struct.pack("<IdI", 6, 1000.0, flag)
            )
        data = b"".join(records)
        compressor = zlib.compressobj(wbits=-15)
        payload = compressor.compress(data) + compressor.flush()
        name = b"Contents/DisplayLists"
        swapped = bytes(((byte << 4) & 0xF0) | (byte >> 4) for byte in name)
        return (
            bytes.fromhex("140006000800")
            + b"\x00" * 4
            + struct.pack("<4I", zlib.crc32(data), len(payload), len(data), len(name))
            + swapped
            + payload
        )

    return native


def _test_shard(shard: str) -> tuple[int, int]:
    """``(i, N)`` from ``HARMONIC_TEST_SHARD`` (``i/N``, ``1 <= i <= N``)."""
    index, _, count = shard.partition("/")
    if not all(part.isascii() and part.isdigit() for part in (index, count)) or not (
        1 <= int(index) <= int(count)
    ):
        raise pytest.UsageError(f"HARMONIC_TEST_SHARD must be i/N with 1 <= i <= N, not {shard!r}")
    return int(index), int(count)


@pytest.hookimpl(optionalhook=True)
def pytest_configure_node(node):
    """xdist controller: hand this session's test shard to each worker."""
    node.workerinput["harmonic_test_shard"] = _TEST_SHARD


def pytest_collection_modifyitems(config, items):
    """Keep only this session's test shard (``HARMONIC_TEST_SHARD``, ``i/N``).

    A test's shard is a hash of its node id, so the N shards partition every
    selection exactly: each test runs in one shard, whatever else is added or
    removed, and xdist workers collecting the same files agree on it."""
    shard = getattr(config, "workerinput", {}).get("harmonic_test_shard", _TEST_SHARD)
    if not shard:
        return
    index, count = _test_shard(shard)
    keep, drop = [], []
    for item in items:
        bucket = int.from_bytes(hashlib.sha256(item.nodeid.encode()).digest()[:8], "big")
        (keep if bucket % count == index - 1 else drop).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
    items[:] = keep

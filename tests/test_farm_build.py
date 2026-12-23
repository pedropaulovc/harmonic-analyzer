"""farm_build.py: launch refusals, fleet protocol gate, and the run lifecycle.

The lifecycle tests launch real detached supervisors against a throwaway Git
repository whose committed ``farm_build.py`` is a stub ``_build``: no doit
graph, no fleet, no Temporal. They prove the contracts a caller relies on --
``run`` returns once the build registers, ``watch`` exit codes, and that
``cancel`` or a dead supervisor takes the whole process tree with it.
"""

import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "cad" / "scripts"))

import farm_build  # noqa: E402

PROTOCOL = 7
windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="farm runs are Windows-only"
)


# --- fleet protocol gate -------------------------------------------------------


def _worker(*, protocol=PROTOCOL, fresh=True, age_s=30, worker_id="swmaker000004@4"):
    return {
        "worker_id": worker_id,
        "farm_protocol_version": protocol,
        "agent_version": "7" * 16,
        "observed_at": "2026-09-18T10:39:07Z",
        "age_s": age_s,
        "written_age_s": None,
        "fresh": fresh,
    }


def _agents_summary(**overrides):
    """``farm.py agents --json``: one worker freshly reporting protocol 7."""
    summary = {
        "farm_protocol_version": PROTOCOL,
        "verdict": "matched",
        "report": None,
        "fresh_within_s": 120,
        "evidence_horizon_s": 1209600,
        "listed": 1,
        "workers": [_worker()],
        "ignored": [],
        "unreadable": [],
        "mismatch": [],
    }
    summary.update(overrides)
    return json.dumps(summary) + "\n"


def _fleet(monkeypatch, agents):
    def pool_farm(_pool, *args):
        assert args == ("agents", "--json")
        if isinstance(agents, BaseException):
            raise agents
        return subprocess.CompletedProcess(args, 0, agents, "")

    monkeypatch.setattr(farm_build, "_pool_farm", pool_farm)


@pytest.mark.parametrize(
    ("agents", "message"),
    [
        (
            farm_build.FarmPreflightError("agents could not start (uv): gone"),
            "agents could not start (uv): gone",
        ),
        ("reading seat reports\nnot json at all\n", "not json at all"),
        (
            _agents_summary(farm_protocol_version="6"),
            "pool CLI supports farm protocol '6', but this client requires 7",
        ),
        (
            _agents_summary(farm_protocol_version=3),
            "pool CLI supports farm protocol 3, but this client requires 7",
        ),
        (_agents_summary(verdict="probably-fine"), "verdict 'probably-fine'"),
        (_agents_summary(verdict="mismatch"), "verdict 'mismatch'"),
        (
            _agents_summary(verdict="mismatch", report="farm protocol 7 is required"),
            "farm protocol 7 is required",
        ),
        (
            _agents_summary(
                verdict="unreadable", workers=[], report="seat report unreadable"
            ),
            "seat report unreadable",
        ),
    ],
)
def test_fleet_faults_refuse_the_build(agents, message, monkeypatch):
    _fleet(monkeypatch, agents)
    with pytest.raises(farm_build.FarmPreflightError) as refusal:
        farm_build.require_fleet_protocol(Path("pool"), PROTOCOL)
    assert message in str(refusal.value)


@pytest.mark.parametrize("verdict", ["matched", "unverified"])
def test_compatible_or_silent_fleets_are_admitted_and_named(
    verdict, monkeypatch, capsys
):
    _fleet(monkeypatch, _agents_summary(verdict=verdict))
    farm_build.require_fleet_protocol(Path("pool"), PROTOCOL)
    assert f"fleet verdict {verdict}" in capsys.readouterr().out


def test_unadmissible_refresh_stops_before_the_fleet(monkeypatch, capsys):
    import _artifact_cache

    @_artifact_cache.keyed_action
    def leaf():
        pytest.fail("ran a task")

    monkeypatch.setattr(
        farm_build,
        "require_fleet_protocol",
        lambda *_a: pytest.fail("fleet before refresh check"),
    )
    record = {
        "targets": ["leaf:x"],
        "pool_home": "no-pool",
        "display_name": "Refresh refusal",
        "force_cache_refresh": ["leaf:other"],
        "force_cache_refresh_reason": "Re-evaluate",
    }
    namespace = {
        "task_leaf": lambda: ({"name": n, "actions": [leaf]} for n in ("x", "other"))
    }
    assert farm_build.run_farm_build(record, namespace) == 2
    assert (
        "task 'leaf:other' is not in the selected task closure"
        in capsys.readouterr().err
    )


# --- launch refusals -------------------------------------------------------------


@windows_only
@pytest.mark.parametrize(
    ("argv", "diagnostic"),
    [
        (["part:x,,part:y"], "empty component"),
        (["profile=ci"], "not doit variables"),
        (["release"], "release publishes from the owning worktree"),
        (["part:x", "--leaf-timeout", "181"], "--leaf-timeout must be 1-180"),
        (["part:x", "--display-name", "bad\nlabel"], "HARMONIC_FARM_DISPLAY_NAME"),
        (
            ["part:x", "--force-cache-refresh-reason", "Why"],
            "requires --force-cache-refresh",
        ),
        (["part:x", "--force-cache-refresh", "part:x"], "--force-cache-refresh-reason"),
        (["part:x", "--tag", "two words"], "--tag takes"),
        (["part:x", "--tag", ""], "--tag takes"),
        ([], "name at least one target"),
        (["part:x", "--ci-prereqs"], "--ci-prereqs computes the targets"),
        (
            ["--ci-prereqs", "--force-cache-refresh", "part:x"],
            "--ci-prereqs builds missing leaves",
        ),
    ],
)
def test_invalid_launch_is_refused_before_any_record(
    argv, diagnostic, tmp_path, capsys
):
    argv = list(argv)
    root = tmp_path / "runs"
    options = {"--display-name": "Refusal test", "--leaf-timeout": "5"}
    for flag in options:
        if flag in argv:
            options[flag] = argv[argv.index(flag) + 1]
            del argv[argv.index(flag) : argv.index(flag) + 2]
    flags = [item for pair in options.items() for item in pair]
    assert farm_build.main(["run", *argv, *flags, "--runs-dir", str(root)]) == 2
    assert diagnostic in capsys.readouterr().err
    assert not root.exists()


@pytest.mark.parametrize(
    ("value", "diagnostic"),
    [("off", "build.py --local-seat"), ("0", "must be on or off")],
)
def test_run_is_refused_while_farm_dispatch_is_off(
    value, diagnostic, tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("HARMONIC_FARM_DISPATCH", value)
    root = tmp_path / "runs"
    run = ["run", "part:x", "--display-name", "Refusal test", "--leaf-timeout", "5"]
    assert farm_build.main([*run, "--runs-dir", str(root)]) == 2
    assert diagnostic in capsys.readouterr().err
    assert not root.exists()


# --- the run lifecycle -------------------------------------------------------------

_STUB = textwrap.dedent('''\
    """Stub ``farm_build.py _build``: behaviour from the committed mode.txt."""
    import json, os, subprocess, sys, time
    from pathlib import Path

    run_dir = Path(sys.argv[2])
    mode = Path("mode.txt").read_text(encoding="utf-8").strip()
    Path("cad/out").mkdir(parents=True, exist_ok=True)
    Path("cad/out/marker.txt").write_text("built", encoding="utf-8")
    Path("cad/out/pythonpath.txt").write_text(
        os.environ.get("PYTHONPATH", "<unset>"), encoding="utf-8"
    )
    if mode == "fail":
        sys.exit(3)
    if mode == "hang":
        # Wait until the grandchild's real Python process is running before
        # publishing build.json: on Windows sys.executable inside a venv is a
        # launcher shim that spawns the base interpreter asynchronously (~9 ms),
        # which otherwise races with _slow_to_exit's job_members snapshot (#4380, #4438).
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import os, time; print(os.getpid(), flush=True); time.sleep(600)",
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        leaf_pid = int(child.stdout.readline())
        (run_dir / "grandchild.json").write_text(json.dumps(leaf_pid), encoding="utf-8")
    (run_dir / "build.json").write_text(json.dumps({"build_id": "fake-build"}), encoding="utf-8")
    if mode == "hang":
        time.sleep(600)
''')


def _git(repo, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture(scope="module")
def farm(tmp_path_factory):
    """A runs root, a pool home, and a locked dependency-free stub project."""
    base = tmp_path_factory.mktemp("farm")
    pool = base / "pool"
    (pool / "agent").mkdir(parents=True)
    (pool / "farm.py").write_text("", encoding="utf-8")
    (pool / "agent" / "protocol.py").write_text("", encoding="utf-8")
    project = base / "project"
    project.mkdir()
    (project / "pyproject.toml").write_text(
        '[project]\nname = "stub"\nversion = "0"\ndependencies = []\n',
        encoding="utf-8",
    )
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    subprocess.run(
        ["uv", "lock", "--offline", "--quiet"], cwd=project, env=env, check=True
    )
    return base / "runs", pool, project


@pytest.fixture
def launch(farm, tmp_path):
    root, pool, project = farm

    def start(mode):
        origin = tmp_path / f"{mode}-origin.git"
        repo = tmp_path / f"{mode}-repo"
        subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
        repo.mkdir()
        _git(repo, "init", "-q")
        (repo / "farm_build.py").write_text(_STUB, encoding="utf-8")
        for name in ("pyproject.toml", "uv.lock"):
            (repo / name).write_bytes((project / name).read_bytes())
        (repo / "mode.txt").write_text(mode, encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-q", "-m", mode)
        _git(repo, "remote", "add", "origin", str(origin))
        _git(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
        _git(repo, "fetch", "-q", "origin")
        root.mkdir(exist_ok=True)
        before = set(root.iterdir())
        code = farm_build.main(
            [
                "run",
                "part:x",
                "--display-name",
                f"Lifecycle {mode}",
                "--leaf-timeout",
                "5",
                "--worktree",
                str(repo),
                "--runs-dir",
                str(root),
                "--pool-home",
                str(pool),
            ]
        )
        [run_dir] = [
            path
            for path in set(root.iterdir()) - before
            if farm_build.RUN_ID_PATTERN.fullmatch(path.name)
        ]
        return code, run_dir

    return root, start


_PROBE_STUB = textwrap.dedent('''\
    """Stub ``cam_ci.py --probe-only --json PATH``: outcome from mode.txt."""
    import json, sys
    from pathlib import Path

    mode = Path("mode.txt").read_text(encoding="utf-8").strip()
    # Untracked output, as the real preflight restores parts into cad/out.
    Path("cad/out").mkdir(parents=True, exist_ok=True)
    if mode == "crash":
        sys.exit(2)
    rebuild = ["package:features:a"] if mode == "missing" else []
    # A result without the selection: exit 0 must not read as "nothing to build".
    result = {} if mode == "shapeless" else {"leaves": [], "missing": rebuild, "rebuild": rebuild}
    Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(result))
    sys.exit(1 if rebuild else 0)
''')


@windows_only
@pytest.mark.parametrize(
    ("mode", "expected"),
    [("missing", ["package:features:a"]), ("warm", []), ("crash", None), ("shapeless", None)],
)
def test_ci_prereqs_probe_runs_on_a_snapshot_it_removes(
    mode, expected, farm, tmp_path, monkeypatch
):
    _root, _pool, project = farm
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for name in ("pyproject.toml", "uv.lock"):
        (repo / name).write_bytes((project / name).read_bytes())
    (repo / "mode.txt").write_text(mode, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", mode)
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()
    tool = tmp_path / "tool"
    (tool / ".github" / "scripts").mkdir(parents=True)
    (tool / ".github" / "scripts" / "cam_ci.py").write_text(_PROBE_STUB, encoding="utf-8")
    monkeypatch.setattr(farm_build, "REPO_ROOT", tool)
    runs = tmp_path / "runs"
    if expected is None:
        with pytest.raises(farm_build.LaunchError, match="preflight failed"):
            farm_build.ci_prereq_targets(runs, repo / ".git", commit)
    else:
        assert farm_build.ci_prereq_targets(runs, repo / ".git", commit) == expected
    assert list((runs / "snapshots").iterdir()) == []


def _watch(root, run_dir):
    return farm_build.main(
        ["watch", run_dir.name, "--runs-dir", str(root), "--poll-seconds", "0.2"]
    )


def _grandchild(run_dir):
    pid = json.loads((run_dir / "grandchild.json").read_text(encoding="utf-8"))
    identity = {"pid": pid, "created": farm_build.process_identity(pid)}
    assert farm_build.process_alive(identity)
    return identity


if sys.platform == "win32":
    import ctypes
    import threading
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.DebugActiveProcess.argtypes = (wintypes.DWORD,)
    _kernel32.DebugSetProcessKillOnExit.argtypes = (wintypes.BOOL,)
    _kernel32.WaitForDebugEvent.argtypes = (wintypes.LPVOID, wintypes.DWORD)
    _kernel32.ContinueDebugEvent.argtypes = (wintypes.DWORD,) * 3
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    class _DebugEvent(ctypes.Structure):
        # DEBUG_EVENT; ``first`` is the union's first member: the image or DLL
        # file handle, or the exception code in its low 32 bits.
        _fields_ = [
            ("code", wintypes.DWORD),
            ("pid", wintypes.DWORD),
            ("tid", wintypes.DWORD),
            ("first", ctypes.c_void_p),
            ("rest", ctypes.c_byte * 152),
        ]


def _slow_to_exit(run_dir, seconds):
    """Hold every process of the run but its supervisor ``seconds`` at its exit.

    A debugger sees a terminated process's exit before the process releases its
    handles, and the process waits for it: its exit code is set, so
    ``process_alive`` calls it dead, yet it still holds the snapshot -- what a
    loaded box does to a terminated tree for longer than an unloaded one.
    Returns the members and the list each holder appends its pid to as it lets go.
    """
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    supervisor = json.loads((run_dir / "supervisor.json").read_text(encoding="utf-8"))
    members = [
        member
        for member in farm_build.job_members(record["job"])
        if member["pid"] != supervisor["pid"]
    ]
    released = []

    def hold(pid, attached):
        if not _kernel32.DebugActiveProcess(pid):
            attached.append(ctypes.WinError(ctypes.get_last_error()))
            return
        _kernel32.DebugSetProcessKillOnExit(False)
        attached.append(None)
        event = _DebugEvent()
        while _kernel32.WaitForDebugEvent(ctypes.byref(event), 120_000):
            status = 0x00010002  # DBG_CONTINUE
            if event.code in (3, 6) and event.first:  # process, DLL: its file
                _kernel32.CloseHandle(event.first)
            elif event.code == 1 and (event.first or 0) & 0xFFFFFFFF != 0x80000003:
                status = 0x80010001  # an exception but the attach breakpoint
            elif event.code == 5:  # EXIT_PROCESS_DEBUG_EVENT
                time.sleep(seconds)
                released.append(pid)
                _kernel32.ContinueDebugEvent(event.pid, event.tid, status)
                return
            _kernel32.ContinueDebugEvent(event.pid, event.tid, status)

    for member in members:
        attached = []
        threading.Thread(
            target=hold, args=(member["pid"], attached), daemon=True
        ).start()
        deadline = time.monotonic() + 10
        while not attached and time.monotonic() < deadline:
            time.sleep(0.01)
        assert attached == [None]
    return members, released


@windows_only
def test_a_run_returns_at_registration_and_keeps_its_outputs(launch, monkeypatch, tmp_path):
    # A caller's PYTHONPATH (an agent harness's import hook) never reaches the
    # trampoline, supervisor, or build (#4143).
    hook_dir = tmp_path / "caller-hook"
    hook_dir.mkdir()
    sentinel = hook_dir / "sitecustomize_ran"
    (hook_dir / "sitecustomize.py").write_text(
        f"from pathlib import Path\n"
        f"Path({str(sentinel)!r}).write_text('ran', encoding='utf-8')\n"
        f"raise SystemExit(99)\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", str(hook_dir))
    root, start = launch
    code, run_dir = start("ok")
    assert code == 0
    assert not sentinel.exists()
    assert _watch(root, run_dir) == 0
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    assert status["state"] == "succeeded"
    assert status["snapshot_removed"] is True
    assert (run_dir / "out" / "marker.txt").read_text(encoding="utf-8") == "built"
    assert (run_dir / "out" / "pythonpath.txt").read_text(encoding="utf-8") == "<unset>"
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["elevation"] == farm_build.current_token_elevation().value
    assert not Path(record["snapshot"]).exists()


def test_pool_farm_strips_pythonpath(monkeypatch, tmp_path):
    captured = {}

    def fake_run(argv, *, cwd, env, stdout, text):
        captured["env"] = env
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "caller-hook"))
    monkeypatch.setattr(farm_build.subprocess, "run", fake_run)
    farm_build._pool_farm(tmp_path, "agents", "--json")
    assert "PYTHONPATH" not in captured["env"]


@windows_only
def test_a_build_that_stops_before_registering_returns_its_exit_code(launch):
    root, start = launch
    code, run_dir = start("fail")
    assert code == 3
    assert _watch(root, run_dir) == 20
    assert not (run_dir / "build.json").exists()


@windows_only
def test_cancel_stops_the_whole_tree_and_settles_remote_work(
    launch, monkeypatch, capsys
):
    root, start = launch
    settled = []

    async def reconcile(build_id, leaves, reason, binding_wait_s):
        settled.append((build_id, reason))
        return [], []

    monkeypatch.setattr(farm_build, "reconcile_remote", reconcile)
    code, run_dir = start("hang")
    assert code == 0
    grandchild = _grandchild(run_dir)
    members, released = _slow_to_exit(run_dir, 2)
    assert grandchild in members
    assert (
        farm_build.main(
            [
                "cancel",
                run_dir.name,
                "--why",
                "test",
                "--runs-dir",
                str(root),
            ]
        )
        == 0
    )
    # Every process of the run had finished exiting before cancel removed the
    # snapshot it ran in.
    assert sorted(released) == sorted(member["pid"] for member in members)
    assert all(farm_build.await_exit(member, 0) for member in members)
    supervisor = json.loads((run_dir / "supervisor.json").read_text(encoding="utf-8"))
    terminated = json.loads((run_dir / "terminated.json").read_text(encoding="utf-8"))
    assert sorted(map(json.dumps, terminated)) == sorted(
        map(json.dumps, [supervisor, *members])
    )
    assert settled == [("fake-build", f"test (farm_build.py cancel {run_dir.name})")]
    assert _watch(root, run_dir) == 22
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    assert status["cancel"]["supervisor"] == "running"


@windows_only
def test_a_cancel_out_waited_by_its_tree_is_retried_until_the_tree_is_out(
    launch, monkeypatch
):
    root, start = launch

    async def settled(build_id, leaves, reason, binding_wait_s):
        return [], []

    monkeypatch.setattr(farm_build, "reconcile_remote", settled)
    code, run_dir = start("hang")
    assert code == 0
    _grandchild(run_dir)
    members, released = _slow_to_exit(run_dir, 4)
    cancel = ["cancel", run_dir.name, "--why", "test", "--runs-dir", str(root)]
    monkeypatch.setattr(farm_build, "_STOP_WAIT_S", 1)
    assert farm_build.main(cancel) == 1
    assert not (run_dir / "status.json").exists()
    # The stopped supervisor no longer reads as running; the retry still waits
    # for the tree the first attempt terminated.
    monkeypatch.setattr(farm_build, "_STOP_WAIT_S", 60)
    assert farm_build.main(cancel) == 0
    assert sorted(released) == sorted(member["pid"] for member in members)
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    assert status["state"] == "cancelled"
    assert status["snapshot_removed"] is True
    assert status["cancel"]["supervisor"] == "running"


def test_a_cancel_before_the_supervisor_joined_its_job_still_waits_for_it(
    tmp_path, monkeypatch
):
    """#3824: a supervisor still starting is in no job, so the job lists nothing."""
    run_dir = tmp_path / "run"
    supervisor = {"pid": 4242, "created": 1234}
    farm_build.write_json(run_dir / "run.json", {"run_id": "r", "job": "no-such-job"})
    farm_build.write_json(run_dir / "supervisor.json", supervisor)
    states = iter(["running", "launcher-died"])
    monkeypatch.setattr(
        farm_build, "_run_state", lambda run_dir: (None, False, next(states))
    )
    monkeypatch.setattr(farm_build, "terminate_job", lambda name: [])
    monkeypatch.setattr(farm_build, "_stop_process", lambda identity: False)
    awaited = []
    monkeypatch.setattr(
        farm_build,
        "await_exit",
        lambda identity, timeout_s: awaited.append(identity) or False,
    )
    # The stop times out; the operator's retry must wait for the supervisor.
    assert farm_build.cancel(run_dir, "test", 0) == 1
    assert farm_build.read_json(run_dir / "terminated.json") == [supervisor]
    assert farm_build.cancel(run_dir, "test", 0) == 1
    assert awaited == [supervisor]


def test_a_retry_while_still_running_keeps_what_the_first_attempt_terminated(
    tmp_path, monkeypatch
):
    """The job drops a terminated child at once; the retry must still wait for it."""
    run_dir = tmp_path / "run"
    supervisor = {"pid": 4242, "created": 1234}
    child = {"pid": 4343, "created": 1235}
    farm_build.write_json(run_dir / "run.json", {"run_id": "r", "job": "job"})
    farm_build.write_json(run_dir / "supervisor.json", supervisor)
    monkeypatch.setattr(farm_build, "_run_state", lambda run_dir: (None, True, "running"))
    listings = iter([[supervisor, child], []])
    monkeypatch.setattr(farm_build, "terminate_job", lambda name: next(listings))
    monkeypatch.setattr(farm_build, "_stop_process", lambda identity: False)
    for _attempt in range(2):
        assert farm_build.cancel(run_dir, "test", 0) == 1
        assert farm_build.read_json(run_dir / "terminated.json") == [supervisor, child]


@windows_only
def test_a_dead_supervisor_takes_its_tree_and_is_never_called_cancelled(
    launch, monkeypatch
):
    root, start = launch
    code, run_dir = start("hang")
    assert code == 0
    grandchild = _grandchild(run_dir)
    members, released = _slow_to_exit(run_dir, 2)
    assert grandchild in members
    supervisor = json.loads((run_dir / "supervisor.json").read_text(encoding="utf-8"))
    assert farm_build._stop_process(supervisor)
    # Its death closed the job, and Windows terminated the tree. A run is
    # cancelled after its tree has finished exiting: until then the snapshot is
    # in use, and the job that could have listed the tree is already gone.
    assert all(farm_build.await_exit(member, 30) for member in members)
    assert sorted(released) == sorted(member["pid"] for member in members)
    assert _watch(root, run_dir) == 21

    async def unresolved(build_id, leaves, reason, binding_wait_s):
        return [], ["leaf:x: unresolved: no exact binding"]

    monkeypatch.setattr(farm_build, "reconcile_remote", unresolved)
    cancel = ["cancel", run_dir.name, "--why", "test", "--runs-dir", str(root)]
    assert farm_build.main(cancel) == 1
    assert not (run_dir / "status.json").exists()

    async def settled(build_id, leaves, reason, binding_wait_s):
        return [], []

    monkeypatch.setattr(farm_build, "reconcile_remote", settled)
    assert farm_build.main(cancel) == 0
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    assert status["state"] == "cancelled"
    assert status["cancel"]["supervisor"] == "launcher-died"
    assert os.path.isdir(run_dir / "out")


# --- a recorded PID now names a process this user cannot open ---------------------


def _recorded_run(root, name, *, final_state=None, elevation=None):
    """A run record whose supervisor PID 8396 now names someone else's process."""
    run_dir = root / name
    (run_dir / "leaves").mkdir(parents=True)
    record = {
        "run_id": name,
        "tag": "run",
        "display_name": "Reused PID test",
        "commit": "0" * 40,
        "targets": ["part:x"],
        "leaf_timeout_minutes": 5,
        "force_cache_refresh": [],
        "force_cache_refresh_reason": None,
        "cache_environment": {},
        "started_at": "2026-12-01T02:40:39.799000+00:00",
        "snapshot": str(run_dir / "snapshot"),
        "job": f"farm-run-{name}",
    }
    if elevation is not None:
        record["elevation"] = elevation
    farm_build.write_json(run_dir / "run.json", record)
    farm_build.write_json(run_dir / "supervisor.json", {"pid": 8396, "created": 1})
    if final_state:
        farm_build.write_json(
            run_dir / "status.json",
            {
                "state": final_state,
                "exit_code": 0,
                "finished_at": "2026-12-01T03:00:00+00:00",
                "elapsed_s": 1200.0,
                "outputs": None,
            },
        )
    return run_dir


@pytest.fixture
def unopenable(monkeypatch):
    """Every OpenProcess is refused, as for another user's process; counts calls."""
    opened = []

    def refuse(pid, access):
        opened.append(pid)
        raise ctypes.WinError(5)

    monkeypatch.setattr(farm_build, "_open_process", refuse)
    return opened


@windows_only
def test_list_reads_an_unopenable_recorded_pid_as_a_dead_supervisor(
    tmp_path, unopenable, capsys
):
    root = tmp_path / "runs"
    finished = _recorded_run(
        root, "20261201T024039799Z-" + "a" * 32, final_state="succeeded"
    )
    orphaned = _recorded_run(root, "20261201T024039799Z-" + "b" * 32)
    listing = ["list", "--runs-dir", str(root)]

    assert farm_build.main([*listing, "--state", "running"]) == 0
    assert capsys.readouterr().out == ""
    assert farm_build.main(listing) == 0
    rows = {
        row["run_id"]: row["state"]
        for row in map(json.loads, capsys.readouterr().out.splitlines())
    }
    assert rows == {finished.name: "succeeded", orphaned.name: "launcher-died"}
    # A finished run never probes its supervisor's PID.
    assert len(unopenable) == 2


@windows_only
def test_status_reads_an_unopenable_recorded_pid_as_a_dead_supervisor(
    tmp_path, unopenable, capsys
):
    root = tmp_path / "runs"
    run_dir = _recorded_run(root, "20261201T024039799Z-" + "c" * 32)
    assert farm_build.main(["status", run_dir.name, "--runs-dir", str(root)]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["state"] == "launcher-died"
    assert status["supervisor"] == {"pid": 8396, "created": 1, "alive": False}


@windows_only
def test_stop_refuses_a_pid_it_cannot_identify(unopenable):
    with pytest.raises(PermissionError):
        farm_build._stop_process({"pid": 8396, "created": 1})


@windows_only
def test_an_opened_pid_is_the_recorded_process_only_at_its_creation_time():
    created = farm_build.process_identity(os.getpid())
    assert farm_build.process_alive({"pid": os.getpid(), "created": created})
    assert not farm_build.process_alive({"pid": os.getpid(), "created": created + 1})


@windows_only
def test_current_token_elevation_returns_token_elevation_enum():
    assert farm_build.current_token_elevation() in (
        farm_build.TokenElevation.STANDARD,
        farm_build.TokenElevation.ELEVATED,
    )


@windows_only
def test_await_exit_treats_unopenable_reused_pid_as_exited(unopenable):
    member = {"pid": 8396, "created": 1}
    assert farm_build.await_exit(member, 0) is True
    with pytest.raises(PermissionError):
        farm_build.await_exit(
            member, 0, on_access_denied=farm_build.AccessDeniedOutcome.RAISE
        )


@windows_only
def test_cancel_retry_handles_unopenable_reused_terminated_pid(
    tmp_path, unopenable, monkeypatch
):
    root = tmp_path / "runs"
    run_dir = _recorded_run(
        root,
        "20261201T024039799Z-" + "d" * 32,
        elevation=farm_build.TokenElevation.STANDARD.value,
    )
    farm_build.write_json(run_dir / "terminated.json", [{"pid": 8396, "created": 1}])
    monkeypatch.setattr(
        farm_build,
        "current_token_elevation",
        lambda: farm_build.TokenElevation.STANDARD,
    )
    assert (
        farm_build.main(
            ["cancel", run_dir.name, "--why", "retry", "--runs-dir", str(root)]
        )
        == 0
    )
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    assert status["state"] == "cancelled"
    assert status["cancel"]["supervisor"] == "running"


@windows_only
def test_mixed_uac_elevation_refuses_cancel_status_and_watch_loudly(
    tmp_path, unopenable, monkeypatch, capsys
):
    root = tmp_path / "runs"
    run_dir = _recorded_run(
        root,
        "20261201T024039799Z-" + "e" * 32,
        elevation=farm_build.TokenElevation.ELEVATED.value,
    )
    farm_build.write_json(run_dir / "build.json", {"build_id": "elevated-build"})
    monkeypatch.setattr(
        farm_build,
        "current_token_elevation",
        lambda: farm_build.TokenElevation.STANDARD,
    )
    monkeypatch.setattr(
        farm_build,
        "reconcile_remote",
        lambda *_a: pytest.fail("must not reconcile while elevated supervisor is unprobeable"),
    )

    assert (
        farm_build.main(
            ["cancel", run_dir.name, "--why", "test", "--runs-dir", str(root)]
        )
        == 1
    )
    assert "started elevated" in capsys.readouterr().err
    assert not (run_dir / "status.json").exists()
    assert not (run_dir / "terminated.json").exists()

    assert farm_build.main(["status", run_dir.name, "--runs-dir", str(root)]) == 1
    assert "started elevated" in capsys.readouterr().err

    assert farm_build.main(["watch", run_dir.name, "--runs-dir", str(root)]) == 1
    assert "started elevated" in capsys.readouterr().err


@windows_only
def test_mixed_uac_elevation_cancel_refuses_before_writing_terminated_json(
    tmp_path, monkeypatch, capsys
):
    root = tmp_path / "runs"
    run_dir = _recorded_run(
        root,
        "20261201T024039799Z-" + "d" * 32,
        elevation=farm_build.TokenElevation.ELEVATED.value,
    )
    monkeypatch.setattr(
        farm_build,
        "current_token_elevation",
        lambda: farm_build.TokenElevation.STANDARD,
    )
    monkeypatch.setattr(
        farm_build, "_run_state", lambda _dir: (None, True, "running")
    )
    monkeypatch.setattr(
        farm_build,
        "terminate_job",
        lambda _job: pytest.fail("must not terminate job before elevation check"),
    )

    assert (
        farm_build.main(
            ["cancel", run_dir.name, "--why", "test", "--runs-dir", str(root)]
        )
        == 1
    )
    assert "started elevated" in capsys.readouterr().err
    assert not (run_dir / "terminated.json").exists()
    assert not (run_dir / "status.json").exists()


@windows_only
def test_mixed_uac_elevation_refuses_cancel_retry_on_unopenable_terminated_member(
    tmp_path, unopenable, monkeypatch, capsys
):
    root = tmp_path / "runs"
    run_dir = _recorded_run(
        root,
        "20261201T024039799Z-" + "f" * 32,
        elevation=farm_build.TokenElevation.ELEVATED.value,
    )
    farm_build.write_json(run_dir / "terminated.json", [{"pid": 9001, "created": 1}])
    monkeypatch.setattr(
        farm_build,
        "current_token_elevation",
        lambda: farm_build.TokenElevation.STANDARD,
    )
    monkeypatch.setattr(
        farm_build, "_run_state", lambda _dir: (None, False, "launcher-died")
    )

    assert (
        farm_build.main(
            ["cancel", run_dir.name, "--why", "retry", "--runs-dir", str(root)]
        )
        == 1
    )
    assert "started elevated" in capsys.readouterr().err
    assert not (run_dir / "status.json").exists()


@windows_only
def test_list_warns_without_crashing_on_mixed_uac_elevation(
    tmp_path, unopenable, monkeypatch, capsys
):
    root = tmp_path / "runs"
    finished_elevated = _recorded_run(
        root,
        "20261201T024039799Z-" + "1" * 32,
        final_state="succeeded",
        elevation=farm_build.TokenElevation.ELEVATED.value,
    )
    live_elevated = _recorded_run(
        root,
        "20261201T024039799Z-" + "2" * 32,
        elevation=farm_build.TokenElevation.ELEVATED.value,
    )
    orphaned_standard = _recorded_run(
        root,
        "20261201T024039799Z-" + "3" * 32,
        elevation=farm_build.TokenElevation.STANDARD.value,
    )
    monkeypatch.setattr(
        farm_build,
        "current_token_elevation",
        lambda: farm_build.TokenElevation.STANDARD,
    )

    assert farm_build.main(["list", "--runs-dir", str(root)]) == 0
    captured = capsys.readouterr()
    assert "started elevated" in captured.err
    rows = {
        row["run_id"]: row["state"]
        for row in map(json.loads, captured.out.splitlines())
    }
    assert rows == {
        finished_elevated.name: "succeeded",
        live_elevated.name: "elevation-required",
        orphaned_standard.name: "launcher-died",
    }

    assert (
        farm_build.main(
            ["list", "--state", "elevation-required", "--runs-dir", str(root)]
        )
        == 0
    )
    filtered = [
        json.loads(line)["run_id"] for line in capsys.readouterr().out.splitlines()
    ]
    assert filtered == [live_elevated.name]


@windows_only
def test_elevated_caller_treats_unopenable_pid_on_elevated_run_as_dead(
    tmp_path, unopenable, monkeypatch, capsys
):
    root = tmp_path / "runs"
    run_dir = _recorded_run(
        root,
        "20261201T024039799Z-" + "4" * 32,
        elevation=farm_build.TokenElevation.ELEVATED.value,
    )
    monkeypatch.setattr(
        farm_build,
        "current_token_elevation",
        lambda: farm_build.TokenElevation.ELEVATED,
    )

    assert farm_build.main(["status", run_dir.name, "--runs-dir", str(root)]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["state"] == "launcher-died"
    assert status["supervisor"] == {"pid": 8396, "created": 1, "alive": False}

"""The root conftest isolates a test session from the machine it runs on.

Its environment settings are made when conftest is imported, before collection
imports any product module, and its watchdog exit refusal keeps a firing
watchdog from ending pytest itself.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

_CREDENTIALS = (
    "HARMONIC_CACHE_SAS",
    "AZURE_CLIENT_SECRET",
    "AZURE_STORAGE_KEY",
    "AZURE_TOKEN_CREDENTIALS",
)
_OTLP_ENDPOINTS = (
    "OTEL_EXPORTER_OTLP_ENDPOINT",
    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT",
)


def test_conftest_import_scrubs_an_inherited_build_environment(tmp_path):
    """A shell or farm leaf's settings are gone the moment conftest is imported."""
    live_pool_config = tmp_path / "pool-config.json"
    live_pool_config.write_text("{}", encoding="utf-8")
    environment = {
        **os.environ,
        "HARMONIC_REMOTE_CACHE_MODE": "rw",
        "HARMONIC_EXECUTOR": "farm",
        "HARMONIC_FARM_RUN": "run-from-the-build",
        "HARMONIC_FARM_COMMIT": "0" * 40,
        "SOLIDWORKS_POOL_CONFIG": str(live_pool_config),
        "OTEL_RESOURCE_ATTRIBUTES": "farm.worker=w@1,farm.execution=wf/run/1",
        "HARMONIC_SW_AUTOSTART": "1",
        "HARMONIC_LOCAL_SEAT": "1",
        "HARMONIC_SEAT_VERDICT": str(tmp_path / "execute.1.seat-verdict.json"),
        "HARMONIC_COM_CRASH_STATE": str(tmp_path / "com-seat.crash.json"),
        "HARMONIC_WATCHDOG_BASELINE_CRASH_PIDS": "1234,5678",
        "HARMONIC_TELEMETRY_DIR": str(tmp_path / "live-telemetry"),
        **{name: "inherited-secret" for name in _CREDENTIALS},
        **{name: "http://127.0.0.1:9" for name in _OTLP_ENDPOINTS},
    }
    child = (
        "import json, os, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import conftest\n"
        "print(json.dumps({'scratch': conftest._SCRATCH.name,"
        " 'env': dict(os.environ)}))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", child, str(REPO_ROOT)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=environment,
        timeout=60,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads(done.stdout.strip().splitlines()[-1])
    scratch, env = Path(report["scratch"]), report["env"]

    assert env["HARMONIC_REMOTE_CACHE_MODE"] == "off"
    assert not [
        name
        for name in env
        if name == "HARMONIC_EXECUTOR" or name.startswith("HARMONIC_FARM_")
    ]
    assert Path(env["SOLIDWORKS_POOL_CONFIG"]).parent == scratch
    assert env["OTEL_RESOURCE_ATTRIBUTES"] == "farm.worker=w@1"
    assert env["HARMONIC_SW_AUTOSTART"] == "0"
    assert "HARMONIC_LOCAL_SEAT" not in env
    assert "HARMONIC_SEAT_VERDICT" not in env
    assert "HARMONIC_COM_CRASH_STATE" not in env
    assert "HARMONIC_WATCHDOG_BASELINE_CRASH_PIDS" not in env
    assert not [name for name in _CREDENTIALS if name in env]
    assert {name: env[name] for name in _OTLP_ENDPOINTS} == dict.fromkeys(
        _OTLP_ENDPOINTS, ""
    )
    assert Path(env["HARMONIC_TELEMETRY_DIR"]) == scratch / "telemetry"


def test_this_session_captures_telemetry_in_scratch():
    telemetry = Path(os.environ["HARMONIC_TELEMETRY_DIR"])
    assert not telemetry.is_relative_to(REPO_ROOT)


def test_this_session_uses_redirected_temp(tmp_path):
    """#885: tmp_path, tempfile, and child processes share the redirected temp root."""
    import tempfile

    temp_root = Path(tempfile.gettempdir()).resolve()
    assert not temp_root.is_relative_to(REPO_ROOT)
    assert not tmp_path.resolve().is_relative_to(REPO_ROOT)
    with tempfile.TemporaryDirectory() as directory:
        assert Path(directory).resolve().is_relative_to(temp_root)
    child_temp = subprocess.check_output(
        [sys.executable, "-c", "import tempfile; print(tempfile.gettempdir())"],
        text=True,
    ).strip()
    assert Path(child_temp).resolve() == temp_root

    ambient_raw = os.environ.get("HARMONIC_PROBE_AMBIENT_TEMP")
    if ambient_raw:
        ambient = Path(ambient_raw).resolve()
        assert not tmp_path.resolve().is_relative_to(ambient)
        assert not temp_root.is_relative_to(ambient)
        assert not Path(child_temp).resolve().is_relative_to(ambient)
    report_raw = os.environ.get("HARMONIC_PROBE_SESSION_REPORT")
    if report_raw:
        Path(report_raw).write_text(str(temp_root.parent), encoding="utf-8")


def test_pytest_session_writes_nothing_to_ambient_temp(tmp_path):
    """#885: a plain pytest run redirects basetemp and tempfile out of %TEMP%
    and cleans up its session temp root on exit."""
    ambient_temp = tmp_path / "ambient-system-temp"
    ambient_temp.mkdir()
    report_file = tmp_path / "session-root.txt"
    env = dict(os.environ)
    for key in (
        "PYTEST_XDIST_WORKER",
        "PYTEST_XDIST_TESTRUNUID",
        "_HARMONIC_SESSION_TMP_DIR",
        "HARMONIC_TEST_TMP_ROOT",
        "PYTEST_ADDOPTS",
        "PYTEST_DEBUG_TEMPROOT",
    ):
        env.pop(key, None)
    for var in ("TMP", "TEMP", "TMPDIR"):
        env[var] = str(ambient_temp)
    env["HARMONIC_PROBE_AMBIENT_TEMP"] = str(ambient_temp)
    env["HARMONIC_PROBE_SESSION_REPORT"] = str(report_file)

    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests/test_root_conftest_isolation.py::test_this_session_uses_redirected_temp",
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert list(ambient_temp.iterdir()) == [], (
        f"pytest created files in ambient %TEMP%: {list(ambient_temp.iterdir())}"
    )
    session_root = Path(report_file.read_text(encoding="utf-8").strip())
    assert not session_root.exists(), f"session temp root leaked after exit: {session_root}"


def test_stale_dead_session_temp_dirs_are_pruned_without_touching_live_ones(tmp_path):
    """#885: crashed-session temp dirs (including read-only git objects) are
    reaped on the next startup; live ones stay."""
    import stat

    import conftest

    bucket = tmp_path / "bucket"
    bucket.mkdir()
    dead = bucket / "s-99999999-deadbeef"
    dead.mkdir()
    readonly_file = dead / "pack.idx"
    readonly_file.write_text("stale", encoding="utf-8")
    os.chmod(readonly_file, stat.S_IREAD)
    live = bucket / f"s-{os.getpid()}-cafebabe"
    live.mkdir()
    (live / "active.txt").write_text("active", encoding="utf-8")

    conftest._prune_stale_session_dirs(bucket)

    assert not dead.exists()
    assert (live / "active.txt").read_text(encoding="utf-8") == "active"


def test_a_default_watchdog_exit_is_refused_instead_of_ending_pytest(
    solidworks_launch_refusals,
):
    watchdog = sys.modules["_watchdog"]
    # Fail cleanly, never by exiting, if either half of the protection regressed.
    assert watchdog._hard_exit is not os._exit
    assert watchdog.Watchdog.__init__.__kwdefaults__["exit_fn"] is None
    crashes: set[int] = set()
    dog = watchdog.Watchdog(
        crash_pids=lambda: set(crashes),
        hung_probe=lambda: False,
        dialog_probe=lambda: None,
        activity=lambda: 0.0,
        clock=lambda: 0.0,
    )
    crashes.add(4242)
    with pytest.raises(RuntimeError, match="COM watchdog hard exit 86 refused"):
        dog.tick()
    assert len(solidworks_launch_refusals) == 1
    solidworks_launch_refusals.clear()


def test_a_deadline_firing_on_its_timer_interrupts_the_stuck_block(
    solidworks_launch_refusals, monkeypatch
):
    watchdog = sys.modules["_watchdog"]
    assert watchdog._hard_exit is not os._exit
    monkeypatch.delenv("HARMONIC_COM_WATCHDOG", raising=False)
    interrupted = False
    with pytest.raises(SystemExit) as exited:
        with watchdog.deadline(0.05, reason="stuck", message="never returns", code=91):
            try:
                # Bounded, so a regression fails slowly instead of hanging.
                give_up = time.monotonic() + 30
                while time.monotonic() < give_up:
                    time.sleep(0.01)
            except KeyboardInterrupt:
                interrupted = True
                raise
    assert interrupted
    assert exited.value.code == 91
    assert len(solidworks_launch_refusals) == 1
    solidworks_launch_refusals.clear()


def test_a_started_watchdog_refusal_records_and_stops_without_interrupting_main(
    solidworks_launch_refusals,
):
    """#3182: a firing Watchdog thread records the refusal once and stops itself
    instead of interrupting main or re-firing on every poll."""
    watchdog = sys.modules["_watchdog"]
    assert watchdog._hard_exit is not os._exit
    dog = watchdog.Watchdog(
        poll_interval=0.01,
        crash_pids=lambda: {4242},
        baseline_crash_pids=set(),
        hung_probe=lambda: False,
        dialog_probe=lambda: None,
        activity=lambda: 0.0,
        clock=lambda: 0.0,
    )
    dog.start()
    try:
        assert dog._stop.wait(2.0), "refusal did not stop the firing Watchdog"
        assert dog._thread is not None
        dog._thread.join(2.0)
        assert not dog._thread.is_alive()
        # Let several poll intervals pass on the main thread: no KeyboardInterrupt
        # and no repeated refusal.
        time.sleep(0.06)
    finally:
        dog.stop()
    assert len(solidworks_launch_refusals) == 1
    assert "COM watchdog hard exit 86 refused" in solidworks_launch_refusals[0]
    solidworks_launch_refusals.clear()


def test_a_deadline_on_a_worker_thread_does_not_interrupt_main(
    solidworks_launch_refusals, monkeypatch
):
    """#3182: a deadline whose guarded block runs on a worker thread records the
    refusal without sending KeyboardInterrupt to the main thread."""
    import threading

    watchdog = sys.modules["_watchdog"]
    assert watchdog._hard_exit is not os._exit
    monkeypatch.delenv("HARMONIC_COM_WATCHDOG", raising=False)
    monkeypatch.setattr(watchdog, "_abort", lambda *_a, **_k: None)

    worker_exit: list[object] = []

    def run_on_worker() -> None:
        try:
            with watchdog.deadline(0.02, reason="worker-stuck", message="stuck", code=92):
                time.sleep(0.08)
        except SystemExit as exc:
            worker_exit.append(exc.code)

    worker = threading.Thread(target=run_on_worker, daemon=True)
    worker.start()
    # Stay busy in Python on the main thread while the worker's deadline fires:
    # a stray interrupt_main() would raise KeyboardInterrupt here.
    give_up = time.monotonic() + 5.0
    while worker.is_alive() and time.monotonic() < give_up:
        time.sleep(0.01)
    assert not worker.is_alive()
    assert worker_exit == [92]
    assert len(solidworks_launch_refusals) == 1
    assert "COM watchdog hard exit 92 refused" in solidworks_launch_refusals[0]
    solidworks_launch_refusals.clear()


def test_a_deadline_fired_as_main_leaves_does_not_interrupt_main(
    solidworks_launch_refusals, monkeypatch
):
    """#3182: if a main-thread deadline fires right as the main thread leaves
    the guarded block into finally, the refusal must not interrupt main."""
    import threading

    watchdog = sys.modules["_watchdog"]
    assert watchdog._hard_exit is not os._exit
    monkeypatch.delenv("HARMONIC_COM_WATCHDOG", raising=False)

    abort_started = threading.Event()
    release_abort = threading.Event()

    def slow_abort(*_a, **_k) -> None:
        abort_started.set()
        release_abort.wait(5.0)

    monkeypatch.setattr(watchdog, "_abort", slow_abort)

    def release_after_leave() -> None:
        assert abort_started.wait(2.0)
        time.sleep(0.05)
        release_abort.set()

    helper = threading.Thread(target=release_after_leave, daemon=True)
    helper.start()
    try:
        with pytest.raises(SystemExit) as exited:
            with watchdog.deadline(0.02, reason="race", message="leaving", code=93):
                assert abort_started.wait(2.0)
                # Leave the block while _abort is still running; _hard_exit will
                # fire after main has already entered deadline's finally block.
    finally:
        release_abort.set()
        helper.join(2.0)

    assert exited.value.code == 93
    assert len(solidworks_launch_refusals) == 1
    assert "COM watchdog hard exit 93 refused" in solidworks_launch_refusals[0]
    solidworks_launch_refusals.clear()

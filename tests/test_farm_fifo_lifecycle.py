"""Producer lease lifecycle with a fake, guarded Temporal boundary.

No native work, credentials, live service, or parent interrupt is allowed here.
Child processes probe inheritance and deliver SIGINT only inside their own PID.
"""

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import textwrap
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import doit.cmd_base as _doit_cmd_base
import pytest
from doit.dependency import JsonDB

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "cad" / "scripts"))

import _farm  # noqa: E402
import farm_build  # noqa: E402

DISPLAY_NAME = "FIFO lifecycle test"
INHERITED_BUILD_ID = "20261010T190000.000000Z-" + "a" * 32
FARM_RUN = "launcher-run-is-not-the-build-id"
# Bounds a hang only: every wait below is on an event or a condition the code
# under test sets, so a loaded runner makes a test slower, never red.
WAIT_S = 60
# Fake leases and the RPC timeout outlive every wait, so neither an ordinary
# RPC timeout nor a wrongly extended lease can satisfy a wait meant for a
# shorter, test-controlled expiry.
LONG_S = 2 * WAIT_S
SIGINT_STARTUP_GUARD_S = 60


def _deadline(seconds=LONG_S):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def _wait(event, description, timeout=WAIT_S):
    assert event.wait(timeout), description


def _wait_until(predicate, description, timeout=WAIT_S):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, description
        time.sleep(0.002)


class _LeaseClock:
    """``_farm``'s monotonic clock: real time plus an offset the test moves.

    A lease then runs out when the test says so, not when a loaded runner gets
    round to it: a 0.5 s wall-clock lease could expire before the producer
    entered its action (CI run 46368655474).
    """

    def __init__(self):
        self.offset = 0.0

    def monotonic(self):
        return time.monotonic() + self.offset


@pytest.fixture
def lease_clock(monkeypatch):
    clock = _LeaseClock()
    monkeypatch.setattr(_farm, "time", _Proxy(time, monotonic=clock.monotonic))
    return clock


class _AsyncGate:
    """Let the test thread release an RPC without blocking its asyncio loop."""

    def __init__(self):
        self.entered = threading.Event()
        self.cancelled = threading.Event()
        self.released = threading.Event()
        self._loop = None
        self._event = None

    async def wait(self):
        self._loop = asyncio.get_running_loop()
        self._event = asyncio.Event()
        self.entered.set()
        if self.released.is_set():
            self._event.set()
        try:
            await self._event.wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            raise

    def release(self):
        self.released.set()
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._event.set)


class _Control:
    """Record wire calls; only this fake can supply ownership or renew it."""

    def __init__(self, requests, *, active=True):
        self.requests = requests
        self.active = threading.Event()
        if active:
            self.active.set()
        self.reserved_capacity = 4 if active else 0
        self.occupied_capacity = 1 if active else 0
        self.outstanding_leaf_count = 2
        self.unconfirmed_attempt_count = 1
        self.registered = threading.Event()
        self.closed = threading.Event()
        self.heartbeat_seen = {sequence: threading.Event() for sequence in range(1, 5)}
        self.updates = []
        self.connections = []
        self.starts = []
        self.handles = []
        self.cancellations = []
        self.warnings = []
        self.registration_records = []
        self.start_error = None
        self.workflow_type = _farm.WORKFLOW_BUILD_FIFO
        self.register_response = None
        self.registration_gate = None
        self.heartbeat_response = None
        self.close_response = None
        self.heartbeat_gate = None
        self.heartbeat_gate_sequence = None
        self.build_id = None
        self.lease_deadline = _deadline()

    def status(self):
        return _farm.BuildStatus(
            build_id=self.build_id,
            fifo_ordinal=7,
            producer_state="open",
            ownership_state="active" if self.active.is_set() else "waiting",
            lease_deadline=self.lease_deadline,
            outstanding_leaf_count=self.outstanding_leaf_count,
            unconfirmed_attempt_count=self.unconfirmed_attempt_count,
            reserved_capacity=self.reserved_capacity,
            occupied_capacity=self.occupied_capacity,
        )

    async def connect(self, identity):
        # The real durable record must precede even connection, not only register.
        record = json.loads((self.requests / "build.json").read_text("utf-8"))
        self.connections.append((identity, record, threading.get_ident()))
        assert record["build_id"] == os.environ["HARMONIC_FARM_BUILD_ID"]
        return _Client(self)

    async def describe(self, **options):
        assert options["rpc_timeout"] == timedelta(seconds=_farm.FIFO_RPC_TIMEOUT_S)
        return SimpleNamespace(workflow_type=self.workflow_type)

    async def execute_update(self, name, arg, **options):
        self.updates.append((name, arg, options, threading.get_ident()))
        assert options["result_type"] is _farm.BuildStatus
        assert options["rpc_timeout"] == timedelta(seconds=_farm.FIFO_RPC_TIMEOUT_S)
        if name == "register_build":
            assert isinstance(arg, _farm.RegisterBuild)
            self.build_id = arg.build_id
            self.registration_records.append(
                json.loads((self.requests / "build.json").read_text("utf-8"))
            )
            self.registered.set()
            if self.registration_gate is not None:
                await self.registration_gate.wait()
            if isinstance(self.register_response, BaseException):
                raise self.register_response
            return self.register_response(self.status()) if self.register_response else self.status()
        assert arg.build_id == self.build_id
        if name == "heartbeat_build":
            assert isinstance(arg, _farm.HeartbeatBuild)
            event = self.heartbeat_seen.get(arg.sequence)
            if event is not None:
                event.set()
            if self.heartbeat_gate is not None and (
                self.heartbeat_gate_sequence is None
                or self.heartbeat_gate_sequence == arg.sequence
            ):
                await self.heartbeat_gate.wait()
            if isinstance(self.heartbeat_response, BaseException):
                raise self.heartbeat_response
            if self.heartbeat_response is not None:
                return self.heartbeat_response(self.status())
            self.lease_deadline = _deadline()
            return self.status()
        assert name == "close_build"
        assert isinstance(arg, _farm.CloseBuild)
        self.closed.set()
        if isinstance(self.close_response, BaseException):
            raise self.close_response
        return replace(self.status(), producer_state="closed")

    async def cancel(self):
        self.cancellations.append("coordinator.cancel")
        raise AssertionError("ownership must never cancel a shared remote workflow")

    def calls(self, name):
        return [(arg, options) for method, arg, options, _thread_id in self.updates if method == name]


class _Client:
    def __init__(self, control):
        self.control = control

    async def start_workflow(self, *args, **options):
        from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy

        self.control.starts.append((args, options))
        assert args == (_farm.WORKFLOW_BUILD_FIFO,), "producer started a leaf"
        assert options == {
            "id": _farm.WORKFLOW_BUILD_FIFO_ID,
            "task_queue": _farm.TASK_QUEUE_CONTROL,
            "id_conflict_policy": WorkflowIDConflictPolicy.USE_EXISTING,
            "id_reuse_policy": WorkflowIDReusePolicy.REJECT_DUPLICATE,
        }
        if self.control.start_error is not None:
            raise self.control.start_error
        return self.control

    def get_workflow_handle(self, workflow_id, **options):
        self.control.handles.append((workflow_id, options))
        assert workflow_id == _farm.WORKFLOW_BUILD_FIFO_ID
        assert options == {}, "coordinator must follow continue-as-new, not pin a run"
        return self.control


class _Parent:
    """Block an action independently of the actual producer renewal thread."""

    def __init__(self, ownership):
        self.ownership = ownership
        self.entered = threading.Event()
        self.release = threading.Event()
        self.done = threading.Event()
        self.errors = []
        self.success = True
        self.action_error = None
        self.action_thread_id = None
        self.action_build_id = None
        self.thread = threading.Thread(target=self._run, name="fake-doit-parent", daemon=True)

    def _run(self):
        try:
            with self.ownership:
                self.action_thread_id = threading.get_ident()
                self.action_build_id = os.environ["HARMONIC_FARM_BUILD_ID"]
                self.entered.set()
                if not self.release.wait(WAIT_S):
                    raise AssertionError("test did not release its fake local action")
                if self.action_error is not None:
                    raise self.action_error
                self.ownership.finish(self.success)
        except BaseException as exc:
            self.errors.append(exc)
        finally:
            self.done.set()

    def finish(self):
        self.release.set()
        _wait(self.done, "producer did not close after its action finished")
        self.thread.join(WAIT_S)
        assert not self.thread.is_alive()


@pytest.fixture(autouse=True)
def _guarded_process(tmp_path, monkeypatch):
    from temporalio.client import Client

    requests = tmp_path / "requests"
    requests.mkdir()
    monkeypatch.setenv("HARMONIC_FARM_RUN_DIR", str(requests))
    monkeypatch.setenv("HARMONIC_FARM_RUN", FARM_RUN)
    monkeypatch.setenv("HARMONIC_FARM_DISPLAY_NAME", DISPLAY_NAME)
    monkeypatch.setenv("HARMONIC_FARM_BUILD_ID", INHERITED_BUILD_ID)
    monkeypatch.setattr(_farm, "FIFO_HEARTBEAT_INTERVAL_S", 0.01)
    monkeypatch.setattr(_farm, "STATUS_POLL_INTERVAL_S", 0.002)
    monkeypatch.setattr(_farm, "FIFO_RPC_RETRY_INTERVAL_S", 0.002)
    # An RPC bound is a hang bound here: a gated fake RPC must not time out
    # (and be retried) just because the runner is slow to release it.
    monkeypatch.setattr(_farm, "FIFO_RPC_TIMEOUT_S", LONG_S)
    monkeypatch.setattr(_farm, "submitter", lambda: "test@submitter")
    monkeypatch.setattr(_farm._telemetry, "info", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(_farm._telemetry, "event", lambda *_args, **_kwargs: None)

    async def refuse_live_client(*_args, **_kwargs):
        raise AssertionError("test attempted a live Temporal connection")

    def refuse_config(*_args, **_kwargs):
        raise AssertionError("test attempted to read real farm credentials")

    monkeypatch.setattr(Client, "connect", refuse_live_client)
    monkeypatch.setattr(_farm, "_connect_client", refuse_live_client)
    monkeypatch.setattr(_farm, "load_config", refuse_config)
    interrupted = threading.Event()
    interrupt_calls = []

    def interrupt_parent():
        interrupt_calls.append(threading.get_ident())
        interrupted.set()

    # ALWAYS replace the native interrupt, including cases expected not to fail.
    monkeypatch.setattr(_farm._thread, "interrupt_main", interrupt_parent)
    return requests, interrupted, interrupt_calls


@pytest.fixture
def control(_guarded_process, monkeypatch):
    requests, _interrupted, _interrupt_calls = _guarded_process
    fake = _Control(requests)
    monkeypatch.setattr(_farm, "_connect_client", fake.connect)
    monkeypatch.setattr(
        _farm._telemetry, "warn",
        lambda message, **fields: fake.warnings.append((message, fields)),
    )
    yield fake
    if fake.registration_gate is not None:
        fake.registration_gate.release()
    if fake.heartbeat_gate is not None:
        fake.heartbeat_gate.release()


@pytest.fixture
def start_parent(control):
    parents = []

    def start():
        parent = _Parent(_farm.producer_build(DISPLAY_NAME))
        parents.append(parent)
        parent.thread.start()
        return parent

    yield start
    # Do not leave a daemon renewing against torn-down monkeypatches on failure.
    for parent in parents:
        parent.release.set()
        parent.ownership._stop.set()
        parent.ownership._ready.set()
        if control.registration_gate is not None:
            control.registration_gate.release()
        if control.heartbeat_gate is not None:
            control.heartbeat_gate.release()
        parent.thread.join(WAIT_S)
        assert not parent.thread.is_alive(), "fake parent thread leaked"
        assert not parent.ownership._thread.is_alive(), "producer renewal thread leaked"


def _assert_close(control, build_id, reason):
    [(close, options)] = control.calls("close_build")
    assert close == _farm.CloseBuild(build_id, reason)
    operation = f"close:{build_id}:{reason}"
    assert options["id"] == "fifo:" + hashlib.sha256(operation.encode()).hexdigest()
    assert control.cancellations == []


def test_wrong_type_existing_coordinator_is_rejected_before_registration(
    control, _guarded_process,
):
    control.workflow_type = "BuildFifo"
    owner = _farm.producer_build(DISPLAY_NAME)
    with pytest.raises(RuntimeError) as failure:
        with owner:
            pytest.fail("wrong-type coordinator admitted the local scheduler")

    message = str(failure.value)
    assert _farm.WORKFLOW_BUILD_FIFO_ID in message
    assert f"expected workflow type {_farm.WORKFLOW_BUILD_FIFO!r}" in message
    assert "found 'BuildFifo'" in message
    assert "coordinated producer/pool/worker cutover" in message
    assert control.updates == []
    assert control.cancellations == []
    assert not control.registered.is_set()
    assert not owner._thread.is_alive()
    assert not _guarded_process[1].is_set()
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


def test_registration_precedes_scheduler_and_renewal_is_independent_of_capacity(
    control, start_parent, _guarded_process,
):
    control.active.clear()
    control.reserved_capacity = 0
    control.occupied_capacity = 0
    control.registration_gate = _AsyncGate()
    control.heartbeat_gate = _AsyncGate()
    control.heartbeat_gate_sequence = 3
    parent = start_parent()
    _wait(control.registration_gate.entered, "build was not registered")
    assert not parent.entered.is_set(), "scheduler entered before registration acknowledgement"
    assert control.calls("heartbeat_build") == []
    control.registration_gate.release()
    _wait(parent.entered, "open producer did not enter scheduler")
    _wait(control.heartbeat_gate.entered, "producer did not independently renew")
    assert not parent.done.is_set(), "renewal completed the blocked local scheduler"
    assert control.calls("close_build") == []
    assert control.connections[0][0] == "test@submitter"
    [(registration, registration_options)] = control.calls("register_build")
    assert registration == _farm.RegisterBuild(parent.ownership.build_id, "test@submitter", DISPLAY_NAME)
    assert registration_options["id"] == "fifo:" + hashlib.sha256(
        f"register:{registration.build_id}".encode()
    ).hexdigest()

    control.heartbeat_gate.release()
    assert parent.action_build_id == registration.build_id
    heartbeat_calls = control.calls("heartbeat_build")
    sequences = [heartbeat.sequence for heartbeat, _options in heartbeat_calls]
    assert len(sequences) >= 2
    assert sequences == list(range(1, len(sequences) + 1))
    for heartbeat, options in heartbeat_calls:
        assert heartbeat.build_id == registration.build_id
        assert options["id"] == "fifo:" + hashlib.sha256(
            f"heartbeat:{registration.build_id}:{heartbeat.sequence}".encode()
        ).hexdigest()
    assert len({options["id"] for _heartbeat, options in heartbeat_calls}) == len(sequences)
    assert control.connections[0][2] != parent.action_thread_id

    parent.finish()
    assert parent.errors == []
    _assert_close(control, registration.build_id, "finished")
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID
    assert not _guarded_process[1].is_set()


def test_active_to_waiting_zero_allocation_keeps_scheduler_and_lease_open(
    control, start_parent, _guarded_process
):
    control.heartbeat_gate = _AsyncGate()
    parent = start_parent()
    _wait(parent.entered, "producer did not enter scheduler")
    _wait(control.heartbeat_gate.entered, "heartbeat did not reach fake boundary")
    control.active.clear()
    control.reserved_capacity = 0
    control.occupied_capacity = 0
    control.heartbeat_gate.release()
    _wait(control.heartbeat_seen[2], "zero-allocation transition stopped renewal")

    parent.ownership.check()
    assert parent.ownership._failure is None
    assert parent.entered.is_set()
    assert not parent.done.is_set()
    assert not _guarded_process[1].is_set()
    assert control.calls("close_build") == []

    parent.finish()
    assert parent.errors == []
    _assert_close(control, parent.ownership.build_id, "finished")


@pytest.mark.skipif(os.name != "nt", reason="Windows lock waits have distinct signal behavior")
@pytest.mark.parametrize("registration", ["zero-capacity-scheduler", "accepted-reply-pending"])
def test_windows_sigint_closes_accepted_build_and_restores_environment(
    _guarded_process, tmp_path, registration
):
    # A real Python SIGINT is queued from the isolated child's background thread.
    # No console broadcast, parent interrupt, credentials or native leaf is used.
    # On 3.12/3.13 an indefinite Event.wait leaves this child blocked until killed.
    source = textwrap.dedent(
        """
        import asyncio
        import json
        import os
        import signal
        import sys
        import threading
        import time
        from datetime import datetime, timedelta, timezone
        from types import SimpleNamespace

        sys.path.insert(0, sys.argv[1])
        import _farm
        from temporalio.client import Client

        def refuse(*args, **kwargs):
            raise AssertionError("isolated signal probe attempted live farm access")

        Client.connect = refuse
        _farm.load_config = refuse
        _farm.FIFO_RPC_TIMEOUT_S = 4
        _farm.FIFO_HEARTBEAT_INTERVAL_S = 60
        _farm._telemetry.info = lambda *args, **kwargs: None
        _farm._telemetry.warn = lambda *args, **kwargs: None
        previous_id = os.environ["HARMONIC_FARM_BUILD_ID"]
        owner = _farm.producer_build("Windows SIGINT test")
        updates = []

        class Control:
            async def describe(self, **options):
                return SimpleNamespace(workflow_type=_farm.WORKFLOW_BUILD_FIFO)

            def status(self, state="open"):
                return _farm.BuildStatus(
                    owner.build_id, 7, state, "waiting",
                    (datetime.now(timezone.utc) + timedelta(seconds=120)).isoformat(),
                    2, 1, 0, 0,
                )

            async def execute_update(self, name, arg, **options):
                updates.append((name, getattr(arg, "reason", None)))
                assert arg.build_id == owner.build_id
                if name == "register_build":
                    if sys.argv[2] == "accepted-reply-pending":
                        asyncio.get_running_loop().call_later(
                            0.05, signal.raise_signal, signal.SIGINT
                        )
                        # The fake accepted registration, but withholds its reply
                        # until the real producer's cancellation cleanup starts.
                        while not owner._stop.is_set():
                            await asyncio.sleep(0.002)
                    return self.status()
                assert name == "close_build", "signal probe unexpectedly renewed"
                return self.status("closed")

            async def cancel(self):
                raise AssertionError("local SIGINT cancelled remote work")

        control = Control()

        class FakeClient:
            async def start_workflow(self, name, **options):
                assert name == _farm.WORKFLOW_BUILD_FIFO, "signal probe started a leaf"
                assert options["id"] == _farm.WORKFLOW_BUILD_FIFO_ID
                return control

            def get_workflow_handle(self, workflow_id, **options):
                assert workflow_id == _farm.WORKFLOW_BUILD_FIFO_ID
                assert options == {}
                return control

        async def connect(identity):
            return FakeClient()

        _farm._connect_client = connect
        # Imports and all live-farm guards are ready before the parent starts
        # the separate, unchanged SIGINT-and-close behavior deadline.
        print("ready", flush=True)
        assert sys.stdin.readline() == "start\\n"
        entered = False
        interrupted = False
        try:
            with owner:
                entered = True
                threading.Timer(0.05, signal.raise_signal, args=(signal.SIGINT,)).start()
                while True:
                    time.sleep(0.002)
        except KeyboardInterrupt:
            interrupted = True
        print(json.dumps({
            "entered": entered,
            "interrupted": interrupted,
            "updates": updates,
            "thread_alive": owner._thread.is_alive(),
            "restored": os.environ.get("HARMONIC_FARM_BUILD_ID") == previous_id,
            "build_id": owner.build_id,
        }))
        """
    )
    child = subprocess.Popen(
        [
            sys.executable,
            "-I",
            "-c",
            source,
            str(REPO_ROOT / "cad" / "scripts"),
            registration,
        ],
        cwd=tmp_path,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    startup_ready = threading.Event()
    startup_lines = []
    startup_errors = []

    def read_startup():
        try:
            startup_lines.append(child.stdout.readline())
        except BaseException as exc:
            startup_errors.append(exc)
        finally:
            startup_ready.set()

    reader = threading.Thread(target=read_startup, name="sigint-probe-startup", daemon=True)
    reader.start()
    try:
        if not startup_ready.wait(SIGINT_STARTUP_GUARD_S):
            child.kill()
            reader.join(timeout=WAIT_S + 5)
            stdout, stderr = child.communicate(timeout=WAIT_S + 5)
            raise AssertionError(
                f"SIGINT probe imports/guards exceeded {SIGINT_STARTUP_GUARD_S}s "
                f"startup guard: stdout={stdout!r} stderr={stderr!r}"
            )
        reader.join()
        if startup_errors:
            raise startup_errors[0]
        assert startup_lines == ["ready\n"], startup_lines
        # Starting the behavior only after readiness preserves the 10s budget;
        # slow cold imports cannot spend that signal/close safety window.
        stdout, stderr = child.communicate(input="start\n", timeout=WAIT_S + 5)
        assert child.returncode == 0, (stdout, stderr)
    finally:
        # Only this captured synthetic child is stopped; no console broadcast,
        # parent interrupt or native worker process is involved.
        if child.poll() is None:
            child.kill()
        reader.join(timeout=WAIT_S + 5)
        child.communicate(timeout=WAIT_S + 5)
        assert not reader.is_alive(), "SIGINT startup pipe reader leaked"
    outcome = json.loads(stdout)
    assert outcome["interrupted"]
    assert outcome["entered"] is (registration == "zero-capacity-scheduler")
    assert not outcome["thread_alive"], "cancelled producer left a renewal thread"
    assert outcome["restored"]
    assert outcome["updates"] == [["register_build", None], ["close_build", "cancelled"]]
    assert json.loads((_guarded_process[0] / "build.json").read_text("utf-8")) == {
        "build_id": outcome["build_id"], "farm_run": FARM_RUN,
    }
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


def test_active_local_action_gap_renews_and_spawned_child_inherits_only_build_identity(
    control, start_parent, tmp_path
):
    original_deadline = datetime.fromisoformat(control.lease_deadline)
    control.heartbeat_gate = _AsyncGate()
    control.heartbeat_gate_sequence = 2
    parent = start_parent()
    _wait(parent.entered, "active ownership did not enter its local action")
    _wait(control.heartbeat_gate.entered, "local-only action gap stopped ownership renewal")
    # Reaching renewal two proves renewal one has been received and validated.
    assert parent.ownership._lease_wall == datetime.fromisoformat(control.lease_deadline)
    assert parent.ownership._lease_wall > original_deadline
    control.heartbeat_gate.release()
    assert not parent.done.is_set()

    # Safe probe only: no repository imports, COM, shell, credentials or workload.
    child = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import json, os, threading; print(json.dumps({"
            "'build_id': os.environ.get('HARMONIC_FARM_BUILD_ID'), "
            "'threads': [t.name for t in threading.enumerate()]}))",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
        timeout=WAIT_S,
    )
    inherited = json.loads(child.stdout)
    assert inherited["build_id"] == parent.ownership.build_id
    assert inherited["build_id"] != INHERITED_BUILD_ID
    assert "farm-build-lease" not in inherited["threads"]
    assert control.calls("close_build") == []

    parent.finish()
    assert parent.errors == []
    _assert_close(control, parent.ownership.build_id, "finished")


@pytest.mark.parametrize(
    ("success", "action_error", "reason"),
    [
        (True, None, "finished"),
        (False, None, "failed"),
        (True, RuntimeError("local action failed"), "failed"),
        (True, KeyboardInterrupt("cancel local producer"), "cancelled"),
    ],
    ids=["success", "failed-exit", "action-exception", "parent-cancellation"],
)
def test_finally_closes_group_without_cancelling_shared_remote_work(
    control, start_parent, _guarded_process, success, action_error, reason
):
    parent = start_parent()
    _wait(parent.entered, "producer did not enter action")
    parent.success = success
    parent.action_error = action_error
    parent.finish()

    assert parent.errors == ([] if action_error is None else [action_error])
    _assert_close(control, parent.ownership.build_id, reason)
    assert control.handles == [(_farm.WORKFLOW_BUILD_FIFO_ID, {})]
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID
    assert not _guarded_process[1].is_set()


@pytest.mark.parametrize("fault", ["lost-reply", "frontend-unavailable", "update-timeout"])
def test_transient_heartbeat_retries_same_lease_sequence_and_update_id(
    control, start_parent, _guarded_process, fault
):
    first_deadline = control.lease_deadline
    attempts = []
    from temporalio.client import WorkflowUpdateRPCTimeoutOrCancelledError
    from temporalio.service import RPCError, RPCStatusCode

    outage = {
        "lost-reply": TimeoutError("accepted heartbeat reply lost"),
        "frontend-unavailable": RPCError("frontend restarting", RPCStatusCode.UNAVAILABLE, b""),
        "update-timeout": WorkflowUpdateRPCTimeoutOrCancelledError(),
    }[fault]

    def heartbeat_response(status):
        attempts.append(status)
        if len(attempts) == 1:
            # The server accepted the renewal; only its reply was lost.
            control.lease_deadline = _deadline(120)
            raise outage
        return control.status()

    control.heartbeat_response = heartbeat_response
    control.heartbeat_gate = _AsyncGate()
    control.heartbeat_gate_sequence = 2
    parent = start_parent()
    _wait(parent.entered, "producer did not enter action")
    _wait(control.heartbeat_gate.entered, "recovered producer did not send next heartbeat")

    heartbeats = control.calls("heartbeat_build")
    assert [heartbeat.sequence for heartbeat, _options in heartbeats] == [1, 1, 2]
    assert heartbeats[0] == heartbeats[1], "retry changed uncertain heartbeat identity"
    assert control.lease_deadline != first_deadline
    assert parent.ownership._lease_wall == datetime.fromisoformat(control.lease_deadline)
    assert parent.ownership._failure is None
    assert not _guarded_process[1].is_set()
    assert len(control.calls("register_build")) == 1
    assert control.calls("close_build") == []

    control.heartbeat_gate.release()
    parent.finish()
    assert parent.errors == []
    _assert_close(control, parent.ownership.build_id, "finished")


@pytest.mark.parametrize(
    ("success", "action_error", "reason"),
    [
        (True, None, "finished"),
        (False, None, "failed"),
        (True, RuntimeError("artifact restore failed"), "failed"),
        (True, KeyboardInterrupt("parent cancelled"), "cancelled"),
    ],
)
def test_close_transport_failure_warns_without_replacing_local_outcome(
    control, start_parent, _guarded_process, success, action_error, reason
):
    control.close_response = ConnectionError("final close unavailable")
    parent = start_parent()
    _wait(parent.entered, "producer did not enter action")
    parent.success = success
    parent.action_error = action_error
    parent.finish()

    assert parent.errors == ([] if action_error is None else [action_error])
    assert parent.ownership._failure is None
    assert not _guarded_process[1].is_set()
    _assert_close(control, parent.ownership.build_id, reason)
    [(warning, fields)] = control.warnings
    assert "final close unavailable" in warning
    assert "producer lease will expire" in warning
    assert fields == {"build_id": parent.ownership.build_id}


def test_close_transport_warning_cannot_mask_prior_ownership_loss(
    control, start_parent, _guarded_process
):
    control.close_response = ConnectionError("final close unavailable")
    control.heartbeat_gate = _AsyncGate()
    control.heartbeat_response = lambda status: replace(status, producer_state="closed")
    parent = start_parent()
    _wait(parent.entered, "producer did not enter action")
    _wait(control.heartbeat_gate.entered, "heartbeat did not reach fake boundary")
    control.heartbeat_gate.release()
    _wait(_guarded_process[1], "refused ownership did not interrupt parent")
    prior_failure = parent.ownership._failure
    parent.finish()

    assert len(parent.errors) == 1
    assert isinstance(parent.errors[0], _farm.BuildOwnershipError)
    assert parent.errors[0].__cause__ is prior_failure
    assert "coordinator refused" in str(prior_failure)
    _assert_close(control, parent.ownership.build_id, "failed")
    assert len(control.warnings) == 1


@pytest.mark.parametrize(
    "fault",
    ["lease-expiring-outage", "update-refusal", "rpc-refusal", "closed", "expired",
     "drained", "malformed-ownership", "missing-ownership", "empty-ownership",
     "past-deadline", "missing-deadline", "malformed-deadline", "foreign-build"],
)
def test_active_renewal_fault_fails_closed_and_interrupts_only_mocked_parent(
    control, start_parent, _guarded_process, lease_clock, fault
):
    # Gate the first renewal until local execution has actually started.
    control.heartbeat_gate = _AsyncGate()
    parent = start_parent()
    _wait(parent.entered, "producer did not enter action")
    _wait(control.heartbeat_gate.entered, "heartbeat did not reach fake boundary")
    if fault == "lease-expiring-outage":
        control.heartbeat_response = ConnectionError("control unavailable")
    elif fault == "update-refusal":
        from temporalio.client import WorkflowUpdateFailedError
        from temporalio.exceptions import ApplicationError

        control.heartbeat_response = WorkflowUpdateFailedError(
            cause=ApplicationError("ownership explicitly refused", non_retryable=True)
        )
    elif fault == "rpc-refusal":
        from temporalio.service import RPCError, RPCStatusCode

        control.heartbeat_response = RPCError("unauthorized", RPCStatusCode.UNAUTHENTICATED, b"")
    else:
        changes = {
            "closed": {"producer_state": "closed"},
            "expired": {"producer_state": "expired"},
            "drained": {"ownership_state": "drained"},
            "malformed-ownership": {"ownership_state": "not-an-ownership-state"},
            "missing-ownership": {"ownership_state": None},
            "empty-ownership": {"ownership_state": ""},
            "past-deadline": {"lease_deadline": _deadline(-1)},
            "missing-deadline": {"lease_deadline": None},
            "malformed-deadline": {"lease_deadline": "not-a-deadline"},
            "foreign-build": {"build_id": "another-build"},
        }[fault]
        control.heartbeat_response = lambda status: replace(status, **changes)
    control.heartbeat_gate.release()
    if fault == "lease-expiring-outage":
        # The outage is retried while the lease holds; then the lease runs out.
        _wait_until(
            lambda: len(control.calls("heartbeat_build")) > 1,
            "an outage was not retried while its lease remained valid",
        )
        lease_clock.offset = 2 * LONG_S
    _wait(_guarded_process[1], "lost ownership did not interrupt the parent")

    with pytest.raises(_farm.BuildOwnershipError, match="ownership lost"):
        parent.ownership.check()
    assert not parent.done.is_set(), "mocked interrupt unexpectedly acted on the host"
    parent.finish()
    assert len(parent.errors) == 1
    assert isinstance(parent.errors[0], _farm.BuildOwnershipError)
    _assert_close(control, parent.ownership.build_id, "failed")
    assert len(_guarded_process[2]) == 1
    heartbeats = control.calls("heartbeat_build")
    if fault == "lease-expiring-outage":
        assert len(heartbeats) > 1, "an outage must retry while its lease remains valid"
        assert {heartbeat.sequence for heartbeat, _options in heartbeats} == {1}
        assert len({options["id"] for _heartbeat, options in heartbeats}) == 1
        assert "acknowledged lease expired" in str(parent.errors[0].__cause__)
    else:
        assert len(heartbeats) == 1, "an explicit refusal is not a transient outage"
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


@pytest.mark.parametrize(
    "changes",
    [
        {"producer_state": "closed"},
        {"producer_state": "expired"},
        {"ownership_state": "drained"},
        {"ownership_state": "not-an-ownership-state"},
        {"ownership_state": None},
        {"ownership_state": ""},
        {"lease_deadline": _deadline(-1)},
        {"lease_deadline": None},
        {"lease_deadline": "not-a-deadline"},
        {"build_id": "another-build"},
    ],
    ids=["closed", "expired", "drained", "malformed-ownership", "missing-ownership",
         "empty-ownership", "past-deadline", "missing-deadline", "malformed-deadline",
         "foreign-build"],
)
def test_registration_without_valid_open_lease_never_enters_or_interrupts_scheduler(
    control, start_parent, _guarded_process, changes
):
    control.active.clear()
    control.reserved_capacity = 0
    control.occupied_capacity = 0
    control.register_response = lambda status: replace(status, **changes)
    parent = start_parent()
    _wait(parent.done, "invalid registration did not fail closed")

    assert not parent.entered.is_set()
    assert len(parent.errors) == 1
    assert isinstance(parent.errors[0], _farm.BuildOwnershipError)
    _assert_close(control, parent.ownership.build_id, "failed")
    assert not _guarded_process[1].is_set()
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


def test_unanswered_heartbeat_cannot_extend_last_acknowledged_lease(
    control, start_parent, _guarded_process, lease_clock
):
    # The answered first renewal leaves lease_left_s of the acknowledged lease
    # (the test's clock spends the rest); the second goes unanswered. The lease,
    # far shorter than the RPC timeout (LONG_S), must cancel it.
    lease_left_s = 3.0
    acknowledged_deadline = control.lease_deadline

    def spend_the_lease(status):
        left = datetime.fromisoformat(acknowledged_deadline) - datetime.now(timezone.utc)
        lease_clock.offset = left.total_seconds() - lease_left_s
        return status

    control.heartbeat_response = spend_the_lease
    control.heartbeat_gate = _AsyncGate()
    control.heartbeat_gate_sequence = 2
    parent = start_parent()
    _wait(parent.entered, "producer did not enter action")
    _wait(control.heartbeat_gate.entered, "heartbeat did not become outstanding")
    _wait(_guarded_process[1], "parent survived its acknowledged lease deadline")

    assert not control.heartbeat_gate.released.is_set()
    assert control.heartbeat_gate.cancelled.is_set()
    assert control.lease_deadline == acknowledged_deadline
    sequences = [heartbeat.sequence for heartbeat, _options in control.calls("heartbeat_build")]
    assert sequences[:2] == [1, 2] and set(sequences) == {1, 2}
    with pytest.raises(_farm.BuildOwnershipError):
        parent.ownership.check()
    parent.finish()
    _assert_close(control, parent.ownership.build_id, "failed")


def test_accepted_registration_response_loss_leaves_durable_id_and_closes_group(
    control, start_parent, _guarded_process
):
    control.register_response = TimeoutError("registration accepted but response lost")
    parent = start_parent()
    _wait(parent.done, "uncertain registration did not finish reconciliation")

    record = {"build_id": parent.ownership.build_id, "farm_run": FARM_RUN}
    assert control.connections[0][1] == record
    assert control.registration_records == [record]
    assert json.loads((control.requests / "build.json").read_text("utf-8")) == record
    assert list(control.requests.iterdir()) == [control.requests / "build.json"]
    assert not parent.entered.is_set()
    assert isinstance(parent.errors[0], _farm.BuildOwnershipError)
    assert isinstance(parent.errors[0].__cause__, TimeoutError)
    _assert_close(control, parent.ownership.build_id, "failed")
    assert not _guarded_process[1].is_set()
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


def test_terminal_coordinator_start_rejection_fails_closed_without_new_registration(
    control, start_parent, _guarded_process
):
    rejection = RuntimeError("terminal coordinator history cannot be restarted")
    control.start_error = rejection
    parent = start_parent()
    _wait(parent.done, "terminal singleton rejection did not fail closed")

    assert not parent.entered.is_set()
    assert len(parent.errors) == 1
    assert isinstance(parent.errors[0], _farm.BuildOwnershipError)
    assert parent.errors[0].__cause__ is rejection
    assert len(control.starts) == 1
    assert control.handles == []
    assert control.updates == [], "terminal singleton must not create a new build group"
    assert control.cancellations == []
    assert json.loads((control.requests / "build.json").read_text("utf-8")) == {
        "build_id": parent.ownership.build_id,
        "farm_run": FARM_RUN,
    }
    assert not _guarded_process[1].is_set()
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


def test_build_that_cannot_be_recorded_never_connects_or_registers(
    control, monkeypatch, tmp_path
):
    monkeypatch.setenv("HARMONIC_FARM_RUN_DIR", str(tmp_path / "missing"))
    ownership = _farm.producer_build(DISPLAY_NAME)
    with pytest.raises(FileNotFoundError):
        with ownership:
            pytest.fail("unrecorded build entered scheduler")

    assert control.connections == []
    assert control.starts == []
    assert control.updates == []
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


def _install_serial_build(monkeypatch, action, *, uptodate=None, preflight=None):
    """The real farm_build preflight/doit/producer path, but no real graph or DB.

    ``preflight`` stands in for the fleet protocol check; the returned callable
    runs ``farm_build.run_farm_build`` serially for the given targets and label.
    """

    class MemoryJsonDB(JsonDB):
        def __init__(self, name, codec, *, module_name=None):
            self.name = name
            self.codec = codec
            self._db = {}

        def dump(self):
            pass

    monkeypatch.setattr(_doit_cmd_base, "JsonDB", MemoryJsonDB)
    monkeypatch.setattr(
        farm_build, "require_fleet_protocol",
        lambda _pool, _protocol: (preflight or (lambda: None))(),
    )
    import _undefined_names
    monkeypatch.setattr(
        _undefined_names, "scan_undefined_names",
        lambda _root: subprocess.CompletedProcess([], 0, "", ""),
    )
    for key in ("HARMONIC_FARM_ADMITTED_LEAVES", "HARMONIC_CACHE_REFRESH"):
        monkeypatch.delenv(key, raising=False)

    def task_local_gap():
        # doit annotates each loaded dictionary; every invocation needs a fresh
        # top-level task, not the previous load's synthesized ``name`` field.
        task = {"actions": [action]}
        if uptodate is not None:
            task["uptodate"] = [uptodate]
        return task

    namespace = {"task_local_gap": task_local_gap}
    config = {"GLOBAL": {"backend": "json", "dep_file": ":memory:"}}

    def run(targets=("local_gap",), display_name=DISPLAY_NAME):
        record = {
            "targets": list(targets), "pool_home": str(REPO_ROOT),
            "display_name": display_name,
            "force_cache_refresh": [], "force_cache_refresh_reason": None,
        }
        return farm_build.run_farm_build(
            record, namespace, extra_config=config, parallelism="0"
        )

    return run


def test_cache_only_zero_capacity_build_closes_safely_without_native_dispatch(
    control, monkeypatch, _guarded_process
):
    control.active.clear()
    control.reserved_capacity = 0
    control.occupied_capacity = 0
    control.outstanding_leaf_count = 0
    control.unconfirmed_attempt_count = 0

    def refuse_native_work():
        raise AssertionError("cache-only task executed native work")

    run = _install_serial_build(monkeypatch, refuse_native_work, uptodate=True)
    assert run() == 0

    [(registration, _options)] = control.calls("register_build")
    _assert_close(control, registration.build_id, "finished")
    assert len(control.starts) == 1
    assert json.loads((control.requests / "build.json").read_text("utf-8")) == {
        "build_id": registration.build_id, "farm_run": FARM_RUN,
    }
    assert control.warnings == []
    assert not _guarded_process[1].is_set()
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


def test_real_build_mints_fresh_ids_only_after_successful_preflight(
    control, monkeypatch
):
    events = []
    minted = []
    observed = []
    real_build_id = _farm._build_id

    def preflight():
        assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID
        events.append("preflight")

    def mint():
        assert events[-1] == "preflight"
        events.append("mint")
        build_id = real_build_id()
        minted.append(build_id)
        return build_id

    def action():
        events.append("action")
        observed.append(os.environ["HARMONIC_FARM_BUILD_ID"])

    monkeypatch.setattr(_farm, "_build_id", mint)
    run = _install_serial_build(monkeypatch, action, preflight=preflight)
    for _ in range(2):
        assert run() == 0
        assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID

    assert events == ["preflight", "mint", "action", "preflight", "mint", "action"]
    assert observed == minted
    assert len(set(minted)) == 2
    assert INHERITED_BUILD_ID not in minted
    assert FARM_RUN not in minted
    assert all(re.fullmatch(r"\d{8}T\d{6}\.\d{6}Z-[0-9a-f]{32}", build_id) for build_id in minted)
    assert [registration.build_id for registration, _options in control.calls("register_build")] == minted
    assert [close for close, _options in control.calls("close_build")] == [
        _farm.CloseBuild(build_id, "finished") for build_id in minted
    ]
    assert control.cancellations == []


@pytest.mark.parametrize("action_succeeds", [True, False])
def test_real_build_preserves_command_exit_on_unacknowledged_close(
    control, monkeypatch, action_succeeds
):
    executed = []

    def action():
        executed.append(os.environ["HARMONIC_FARM_BUILD_ID"])
        return action_succeeds

    run = _install_serial_build(monkeypatch, action)
    baseline = run()
    assert (baseline == 0) is action_succeeds
    [(baseline_registration, _options)] = control.calls("register_build")
    reason = "finished" if action_succeeds else "failed"
    _assert_close(control, baseline_registration.build_id, reason)
    assert control.warnings == []
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID

    control.close_response = TimeoutError("close reply lost")
    result = run()

    assert result == baseline, "an unacknowledged close replaced the runner's actual exit"
    registrations = [registration for registration, _options in control.calls("register_build")]
    assert len(registrations) == 2
    assert registrations[0].build_id != registrations[1].build_id
    assert executed == [registration.build_id for registration in registrations]
    assert [close for close, _options in control.calls("close_build")] == [
        _farm.CloseBuild(registration.build_id, reason) for registration in registrations
    ]
    assert control.cancellations == []
    [(warning, fields)] = control.warnings
    assert "close reply lost" in warning
    assert fields == {"build_id": registrations[1].build_id}
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


@pytest.mark.parametrize(
    ("refusal", "targets", "label", "exit_code", "preflight_count"),
    [
        ("selection", ["local_typo"], DISPLAY_NAME, 3, 0),
        ("label", ["local_gap"], "bad\nlabel", 2, 0),
        ("preflight", ["local_gap"], DISPLAY_NAME, 2, 1),
    ],
)
def test_real_build_refusal_never_mints_records_registers_or_executes(
    control, monkeypatch, refusal, targets, label, exit_code, preflight_count
):
    preflights = []
    executed = []
    minted = []

    def preflight():
        preflights.append(1)
        raise farm_build.FarmPreflightError("preflight rejected before ownership")

    def mint():
        minted.append(1)
        raise AssertionError(f"{refusal} refusal minted a build ID")

    monkeypatch.setattr(_farm, "_build_id", mint)
    run = _install_serial_build(monkeypatch, lambda: executed.append(1), preflight=preflight)
    assert run(targets, label) == exit_code
    assert len(preflights) == preflight_count
    assert minted == []
    assert executed == []
    assert control.connections == []
    assert control.updates == []
    assert list(control.requests.iterdir()) == []
    assert os.environ["HARMONIC_FARM_BUILD_ID"] == INHERITED_BUILD_ID


def test_retrying_uncertain_heartbeat_reuses_update_id_and_does_not_reset_sequence(control):
    calls = []
    request = _farm.HeartbeatBuild(INHERITED_BUILD_ID, 9)

    class Handle:
        async def execute_update(self, name, arg, **options):
            calls.append((name, arg, options))
            if len(calls) == 1:
                raise TimeoutError("heartbeat accepted but response lost")
            return replace(control.status(), build_id=INHERITED_BUILD_ID)

    async def exercise():
        operation = f"heartbeat:{request.build_id}:{request.sequence}"
        with pytest.raises(TimeoutError, match="response lost"):
            await _farm._rpc_update(Handle(), "heartbeat_build", request, _farm.BuildStatus, operation)
        return await _farm._rpc_update(Handle(), "heartbeat_build", request, _farm.BuildStatus, operation)

    status = asyncio.run(exercise())
    assert status.build_id == request.build_id
    assert calls[0] == calls[1]
    assert calls[0][1].sequence == 9
    assert calls[0][2]["id"] == "fifo:" + hashlib.sha256(
        f"heartbeat:{request.build_id}:9".encode()
    ).hexdigest()
    assert calls[0][2]["rpc_timeout"] == timedelta(seconds=_farm.FIFO_RPC_TIMEOUT_S)
    assert calls[0][2]["result_type"] is _farm.BuildStatus


class _LeafControl:
    """Accepted reservation and exact result behind the real dispatch RPC helpers."""

    def __init__(self, requests):
        self.requests = requests
        self.request = _farm.LeafRequest(
            farm_protocol_version=7,
            commit="c" * 40,
            task="part:pen_rod",
            cache_key="k" * 64,
            traceparent=None,
            submitter="test@submitter",
            build_id=INHERITED_BUILD_ID,
        )
        self.workflow_id = _farm.workflow_id(
            self.request.build_id, self.request.task, self.request.cache_key,
            self.request.commit, 900,
        )
        assert self.workflow_id == (
            f"leaf:{self.request.build_id}:{self.request.task}:{self.request.cache_key}:900s"
        )
        self.key = _farm.LeafKey(self.request.build_id, self.workflow_id)
        self.binding = _farm.LeafBinding(self.request.build_id, self.workflow_id, "exact-run")
        self.reserved = _farm.LeafStatus(self.key, "reserved", None, [])
        self.bound = _farm.LeafStatus(self.key, "bound", self.binding, [])
        self.result_value = _farm.LeafResult(
            "succeeded", 0, "test-worker", 1, True, "test/log", None, None
        )
        self.updates = []
        self.queries = []
        self.starts = []
        self.handles = []
        self.cancellations = []
        self.start_error = None
        self.submit_response = self.reserved
        self.responses = []
        self.fallback = self.bound
        self.query_hook = None
        self.result_outcomes = []
        self.result_hook = None
        self.result_reads = 0

    async def connect(self, identity):
        assert identity == self.request.submitter
        return _LeafClient(self)

    async def describe(self, **options):
        return SimpleNamespace(workflow_type=_farm.WORKFLOW_BUILD_FIFO)

    async def execute_update(self, name, arg, **options):
        assert name == "submit_leaf"
        assert arg == _farm.SubmitLeaf(self.request, FARM_RUN)
        assert options["result_type"] is _farm.LeafStatus
        assert options["rpc_timeout"] == timedelta(seconds=_farm.FIFO_RPC_TIMEOUT_S)
        assert options["id"] == "fifo:" + hashlib.sha256(
            f"submit:{self.key.build_id}:{self.key.workflow_id}".encode()
        ).hexdigest()
        self.updates.append((name, arg, options))
        records = [
            json.loads(path.read_text("utf-8"))
            for path in (self.requests / "leaves").iterdir()
        ]
        assert records == [{
            "task": self.request.task, "workflow_id": self.workflow_id,
            "build_id": self.request.build_id, "farm_run": FARM_RUN,
            "refresh_reason": None, "state": "requested",
        }]
        return self.submit_response

    async def query(self, name, arg, **options):
        assert name == "leaf_status"
        assert arg == self.key
        assert options["result_type"] is _farm.LeafStatus
        assert options["rpc_timeout"] == timedelta(seconds=_farm.FIFO_RPC_TIMEOUT_S)
        self.queries.append((name, arg, options))
        if self.query_hook is not None:
            await self.query_hook()
        response = self.responses.pop(0) if self.responses else self.fallback
        if isinstance(response, BaseException):
            raise response
        return response

    async def result(self, *, follow_runs):
        assert follow_runs is False
        self.result_reads += 1
        if self.result_hook is not None:
            await self.result_hook()
        outcome = (
            self.result_outcomes.pop(0)
            if self.result_outcomes
            else self.result_value
        )
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    async def cancel(self):
        self.cancellations.append(True)
        raise AssertionError("consumer cancelled accepted remote work")

    def assert_dispatch_safety(self, *, attached=False, expected_result_reads=None):
        assert len(self.updates) == 1, "reconciliation resubmitted accepted work"
        assert len(self.starts) == 1, "consumer restarted a workflow"
        expected = [(_farm.WORKFLOW_BUILD_FIFO_ID, {})]
        if attached:
            expected.append((self.workflow_id, {
                "run_id": self.binding.run_id, "result_type": _farm.LeafResult,
            }))
        assert self.handles == expected
        assert self.cancellations == []
        expected_reads = (
            int(attached) if expected_result_reads is None else expected_result_reads
        )
        assert self.result_reads == expected_reads
        if self.queries:
            assert all(arg is self.queries[0][1] for _name, arg, _options in self.queries)


class _LeafClient(_Client):
    def get_workflow_handle(self, workflow_id, **options):
        if workflow_id == _farm.WORKFLOW_BUILD_FIFO_ID:
            return super().get_workflow_handle(workflow_id, **options)
        self.control.handles.append((workflow_id, options))
        assert workflow_id == self.control.workflow_id
        assert options == {
            "run_id": self.control.binding.run_id, "result_type": _farm.LeafResult,
        }
        return self.control


@pytest.fixture
def leaf_control(_guarded_process, monkeypatch):
    fake = _LeafControl(_guarded_process[0])
    monkeypatch.setattr(_farm, "_connect_client", fake.connect)
    return fake


def test_accepted_unbound_dispatch_keeps_polling_and_local_cancel_preserves_reservation(
    leaf_control
):
    fake = leaf_control
    fake.fallback = fake.reserved

    async def exercise():
        queried_twice = asyncio.Event()
        never_bound = asyncio.Event()

        async def query_hook():
            if len(fake.queries) == 2:
                queried_twice.set()
                await never_bound.wait()

        fake.query_hook = query_hook
        dispatch = asyncio.create_task(_farm._dispatch(fake.request, fake.workflow_id))
        try:
            await asyncio.wait_for(queried_twice.wait(), timeout=WAIT_S)
            assert not dispatch.done()
            fake.assert_dispatch_safety()
        finally:
            dispatch.cancel()
            with pytest.raises(asyncio.CancelledError):
                await dispatch

    asyncio.run(exercise())
    fake.assert_dispatch_safety()
    assert len(fake.queries) == 2


def test_healthy_reserved_reads_have_no_total_startup_deadline(leaf_control, monkeypatch):
    fake = leaf_control
    monkeypatch.setattr(_farm, "FIFO_LEAF_STATUS_RETRY_S", 0.05)
    monkeypatch.setattr(_farm, "STATUS_POLL_INTERVAL_S", 0.05)
    fake.responses = [fake.reserved, fake.reserved, fake.reserved, fake.bound]

    async def exercise():
        return await asyncio.wait_for(
            _farm._dispatch(fake.request, fake.workflow_id), timeout=WAIT_S
        )

    result = asyncio.run(exercise())

    assert result is fake.result_value
    assert len(fake.queries) == 4
    fake.assert_dispatch_safety(attached=True)


@pytest.mark.parametrize(
    "fault",
    ["timeout", "connection", "CANCELLED", "UNKNOWN", "DEADLINE_EXCEEDED",
     "RESOURCE_EXHAUSTED", "ABORTED", "INTERNAL", "UNAVAILABLE"],
)
def test_reserved_leaf_transient_reads_recover_the_exact_result_without_resubmission(
    leaf_control, fault
):
    from temporalio.service import RPCError, RPCStatusCode

    fake = leaf_control
    if fault == "timeout":
        outage = TimeoutError("accepted leaf status reply lost")
    elif fault == "connection":
        outage = ConnectionError("temporary connection loss")
    else:
        outage = RPCError("temporary frontend failure", getattr(RPCStatusCode, fault), b"")
    fake.responses = [outage, outage, fake.reserved, outage, fake.bound]

    result = asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))

    assert result is fake.result_value
    assert len(fake.queries) == 5
    fake.assert_dispatch_safety(attached=True)


@pytest.mark.parametrize(
    "fault",
    ["foreign-key", "foreign-build", "foreign-workflow", "empty-run", "recovery",
     "bound-error", "reserved-error", "invalid-state", "closed-unbound",
     "UNAUTHENTICATED", "PERMISSION_DENIED", "NOT_FOUND", "INVALID_ARGUMENT",
     "ownership-error", "query-error"],
)
def test_reserved_leaf_reconciliation_never_retries_definitive_errors_after_an_outage(
    leaf_control, fault
):
    from temporalio.service import RPCError, RPCStatusCode

    fake = leaf_control
    if fault in {"UNAUTHENTICATED", "PERMISSION_DENIED", "NOT_FOUND", "INVALID_ARGUMENT"}:
        refusal = RPCError("definitive query refusal", getattr(RPCStatusCode, fault), b"")
        expected_type, expected_message = RPCError, "definitive query refusal"
    elif fault in {"ownership-error", "query-error"}:
        expected_type = _farm.BuildOwnershipError if fault == "ownership-error" else RuntimeError
        expected_message = "definitive refusal"
        refusal = expected_type(expected_message)
    else:
        expected_type = _farm.BuildOwnershipError
        if fault == "foreign-key":
            refusal = replace(fake.bound, key=replace(fake.key, build_id="foreign"))
            expected_message = "foreign leaf reservation"
        elif fault in {"foreign-build", "foreign-workflow", "empty-run"}:
            changes = {
                "foreign-build": {"build_id": "foreign"},
                "foreign-workflow": {"workflow_id": "foreign"},
                "empty-run": {"run_id": ""},
            }[fault]
            refusal = replace(fake.bound, binding=replace(fake.binding, **changes))
            expected_message = "foreign leaf binding"
        elif fault in {"recovery", "bound-error", "reserved-error"}:
            status = fake.bound if fault == "bound-error" else fake.reserved
            refusal = replace(
                status,
                state="recovery_required" if fault == "recovery" else status.state,
                error_code=None if fault == "recovery" else "fifo_observation_failed",
                error="history needs operator evidence",
            )
            expected_message = "operator recovery"
        elif fault == "invalid-state":
            refusal = replace(fake.bound, state="not-a-reservation-state")
            expected_message = "invalid leaf reservation state"
        else:
            refusal = replace(fake.reserved, state="missing_closed")
            expected_message = "closed without a proven run binding"
    fake.responses = [ConnectionError("temporary outage"), refusal]

    with pytest.raises(expected_type, match=expected_message) as error:
        asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))

    if isinstance(refusal, BaseException):
        assert error.value is refusal
    assert len(fake.queries) == 2, "definitive status or refusal was retried"
    fake.assert_dispatch_safety()


def test_reserved_leaf_hung_read_is_cancelled_at_its_monotonic_budget(
    leaf_control, monkeypatch
):
    fake = leaf_control
    gate = _AsyncGate()
    monkeypatch.setattr(_farm, "FIFO_LEAF_STATUS_RETRY_S", 0.05)
    monkeypatch.setattr(_farm, "FIFO_RPC_TIMEOUT_S", LONG_S)
    fake.query_hook = gate.wait

    async def exercise():
        with pytest.raises(TimeoutError, match="accepted work remains under the coordinator"):
            # This outer bound only stops a missing independent budget hanging.
            await asyncio.wait_for(
                _farm._dispatch(fake.request, fake.workflow_id), timeout=WAIT_S
            )

    asyncio.run(exercise())
    assert gate.entered.is_set()
    assert gate.cancelled.is_set(), "in-progress read exceeded its monotonic budget"
    assert not gate.released.is_set()
    assert len(fake.queries) == 1
    fake.assert_dispatch_safety()


class _SleepClock:
    """``_farm``'s monotonic clock, moved only by ``_farm``'s own sleeps.

    The read-outage loop's retry count then follows from its budget and poll
    interval alone, not from how much CPU the test process gets (#3643).
    """

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds
        await asyncio.sleep(0)


class _Proxy:
    def __init__(self, module, **overrides):
        self._module = module
        self.__dict__.update(overrides)

    def __getattr__(self, name):
        return getattr(self._module, name)


def test_reserved_leaf_repeated_read_failures_retry_until_the_budget_is_spent(
    leaf_control, monkeypatch
):
    fake = leaf_control
    clock = _SleepClock()
    monkeypatch.setattr(_farm, "time", _Proxy(time, monotonic=clock.monotonic))
    monkeypatch.setattr(_farm, "asyncio", _Proxy(asyncio, sleep=clock.sleep))
    monkeypatch.setattr(_farm, "FIFO_LEAF_STATUS_RETRY_S", 1.0)
    monkeypatch.setattr(_farm, "STATUS_POLL_INTERVAL_S", 0.25)
    monkeypatch.setattr(_farm, "FIFO_RPC_TIMEOUT_S", 4)
    fake.fallback = ConnectionError("frontend remains unavailable")

    async def starved_query():
        # The read #3643 lost: on a starved box one read outlasted the old
        # 50 ms budget. Real time in a read does not move this clock.
        if len(fake.queries) == 1:
            time.sleep(0.06)

    fake.query_hook = starved_query

    async def exercise():
        with pytest.raises(
            TimeoutError, match="accepted work remains under the coordinator"
        ):
            # This outer bound makes a missing independent budget fail quickly.
            await asyncio.wait_for(
                _farm._dispatch(fake.request, fake.workflow_id), timeout=WAIT_S
            )

    asyncio.run(exercise())
    # Reads at 0, .25, .5 and .75 of the loop's budget; it is spent at 1.0.
    assert len(fake.queries) == 4
    fake.assert_dispatch_safety()


def test_reserved_leaf_query_cancellation_propagates_without_read_retry(leaf_control):
    fake = leaf_control
    cancellation = asyncio.CancelledError("local action cancelled")
    fake.responses = [ConnectionError("temporary outage"), cancellation]

    with pytest.raises(asyncio.CancelledError, match="local action cancelled"):
        asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))

    assert len(fake.queries) == 2
    fake.assert_dispatch_safety()


def test_ungranted_bound_leaf_survives_transient_history_transport_error(
    leaf_control, monkeypatch
):
    """#1418: a bound ungranted leaf waiting in FIFO survives GetWorkflowExecutionHistory
    RPCError(UNKNOWN, 'transport error') without resubmission or admission loss."""
    from temporalio.service import RPCError, RPCStatusCode

    fake = leaf_control
    clock = _SleepClock()
    monkeypatch.setattr(_farm, "time", _Proxy(time, monotonic=clock.monotonic))
    monkeypatch.setattr(_farm, "asyncio", _Proxy(asyncio, sleep=clock.sleep))
    # Coordinator returns an already-bound ungranted leaf (state="bound"),
    # matching the #1418 incident where the leaf was queued on solidworks-control.
    fake.submit_response = fake.bound
    fake.result_outcomes = [
        RPCError("transport error", RPCStatusCode.UNKNOWN, b""),
        fake.result_value,
    ]

    result = asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))

    assert result is fake.result_value
    assert fake.queries == []
    fake.assert_dispatch_safety(attached=True, expected_result_reads=2)


@pytest.mark.parametrize(
    "fault",
    ["timeout", "connection", "CANCELLED", "UNKNOWN", "DEADLINE_EXCEEDED",
     "RESOURCE_EXHAUSTED", "ABORTED", "INTERNAL", "UNAVAILABLE"],
)
def test_post_attachment_transient_history_rpc_retries_without_resubmission(
    leaf_control, monkeypatch, fault
):
    """#1418: post-attachment transient history RPC failures retry on the exact
    same workflow/run binding without resubmitting or extending leaf_timeout_s."""
    from temporalio.service import RPCError, RPCStatusCode

    fake = leaf_control
    clock = _SleepClock()
    monkeypatch.setattr(_farm, "time", _Proxy(time, monotonic=clock.monotonic))
    monkeypatch.setattr(_farm, "asyncio", _Proxy(asyncio, sleep=clock.sleep))
    fake.responses = [replace(fake.bound, state="admitted")]
    if fault == "timeout":
        outage = TimeoutError("history long-poll timed out")
    elif fault == "connection":
        outage = ConnectionError("http2 stream reset")
    else:
        outage = RPCError("transient history error", getattr(RPCStatusCode, fault), b"")
    fake.result_outcomes = [outage, outage, fake.result_value]

    result = asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))

    assert result is fake.result_value
    assert len(fake.queries) == 1
    fake.assert_dispatch_safety(attached=True, expected_result_reads=3)


def test_history_rpc_distinguishes_cancellation_and_real_workflow_failure(
    leaf_control, monkeypatch
):
    """#1418: remote cancellation, local cancellation, real terminal workflow
    failure, and definitive RPC refusals are never retried as transient faults."""
    from temporalio.client import WorkflowFailureError
    from temporalio.exceptions import ApplicationError, CancelledError
    from temporalio.service import RPCError, RPCStatusCode

    fake = leaf_control
    fake.submit_response = fake.bound

    # 1. Remote workflow cancellation -> failed LeafResult(failure_category="cancelled")
    fake.result_outcomes = [WorkflowFailureError(cause=CancelledError("farm.py cancel"))]
    cancelled_result = asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))
    assert cancelled_result.state == "failed"
    assert cancelled_result.failure_category == "cancelled"
    assert fake.result_reads == 1

    # 2. Real terminal workflow failure -> propagates WorkflowFailureError immediately
    fake.result_reads = 0
    real_failure = WorkflowFailureError(cause=ApplicationError("native exit 1"))
    fake.result_outcomes = [real_failure]
    with pytest.raises(WorkflowFailureError) as exc_info:
        asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))
    assert exc_info.value is real_failure
    assert fake.result_reads == 1

    # 3. Local user cancellation -> propagates asyncio.CancelledError immediately
    fake.result_reads = 0
    fake.result_outcomes = [asyncio.CancelledError("user Ctrl-C")]
    with pytest.raises(asyncio.CancelledError, match="user Ctrl-C"):
        asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))
    assert fake.result_reads == 1

    # 4. Definitive RPC refusal (e.g. NOT_FOUND / UNAUTHENTICATED) -> not retried
    for status in (
        RPCStatusCode.NOT_FOUND,
        RPCStatusCode.PERMISSION_DENIED,
        RPCStatusCode.UNAUTHENTICATED,
        RPCStatusCode.INVALID_ARGUMENT,
    ):
        fake.result_reads = 0
        refusal = RPCError("definitive history refusal", status, b"")
        fake.result_outcomes = [refusal]
        with pytest.raises(RPCError) as rpc_info:
            asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))
        assert rpc_info.value is refusal
        assert fake.result_reads == 1


def test_history_rpc_persistent_outage_fails_at_budget_and_resets_after_healthy_wait(
    leaf_control, monkeypatch
):
    """#1418: consecutive history-RPC errors stop at LEAF_RESULT_RETRY_S, while
    two blips separated by a long healthy wait each get a fresh outage budget."""
    from temporalio.service import RPCError, RPCStatusCode

    fake = leaf_control
    clock = _SleepClock()
    monkeypatch.setattr(_farm, "time", _Proxy(time, monotonic=clock.monotonic))
    monkeypatch.setattr(_farm, "asyncio", _Proxy(asyncio, sleep=clock.sleep))
    monkeypatch.setattr(_farm, "LEAF_RESULT_RETRY_S", 1.0)
    monkeypatch.setattr(_farm, "FIFO_RPC_RETRY_INTERVAL_S", 0.25)
    fake.submit_response = fake.bound

    # Persistent outage spends the 1.0s budget and raises TimeoutError chained from RPCError.
    persistent = RPCError("transport error", RPCStatusCode.UNKNOWN, b"")
    fake.result_outcomes = [persistent] * 10
    with pytest.raises(TimeoutError, match="leaf result history RPC unavailable") as exc:
        asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))
    assert exc.value.__cause__ is persistent
    assert fake.result_reads == 5  # calls at t=0.0, 0.25, 0.5, 0.75, 1.0
    fake.assert_dispatch_safety(attached=True, expected_result_reads=5)

    # Healthy wait exceeding LEAF_RESULT_RETRY_S (the former [120s, 150s) dead zone)
    # refreshes the outage window cleanly, while repeated slow-failing blackholed RPCs
    # are capped by _MAX_HISTORY_OUTAGE_RESETS instead of looping indefinitely.
    fake.updates.clear()
    fake.starts.clear()
    fake.handles.clear()
    fake.result_reads = 0
    clock.now = 0.0

    async def advance_on_second_poll():
        if fake.result_reads == 2:
            clock.now += 1.25  # > LEAF_RESULT_RETRY_S (1.0), < old _HISTORY_HEALTHY_RESET_S

    fake.result_hook = advance_on_second_poll
    fake.result_outcomes = [
        RPCError("blip 1", RPCStatusCode.UNKNOWN, b""),
        RPCError("blip 2 after healthy wait", RPCStatusCode.UNAVAILABLE, b""),
        fake.result_value,
    ]
    result = asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))
    assert result is fake.result_value
    fake.assert_dispatch_safety(attached=True, expected_result_reads=3)

    # Repeated slow-failing blackhole (> healthy_reset on every call) stops once resets cap.
    fake.updates.clear()
    fake.starts.clear()
    fake.handles.clear()
    fake.result_reads = 0
    clock.now = 0.0
    monkeypatch.setattr(_farm, "_MAX_HISTORY_OUTAGE_RESETS", 2)

    async def slow_blackhole():
        clock.now += 2.0

    fake.result_hook = slow_blackhole
    fake.result_outcomes = [RPCError("blackhole", RPCStatusCode.UNKNOWN, b"")] * 20
    with pytest.raises(TimeoutError, match="leaf result history RPC unavailable"):
        asyncio.run(_farm._dispatch(fake.request, fake.workflow_id))
    assert fake.result_reads == 4  # initial + 2 resets + final expired call

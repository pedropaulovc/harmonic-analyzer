"""tools/cam_ci_watcher.py: which failures it acts on, and what it builds."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import cam_ci_watcher as watcher  # noqa: E402


def _job(conclusion, failed=(), status="completed"):
    steps = [{"name": "uv sync", "conclusion": "success"}]
    steps += [{"name": name, "conclusion": "failure"} for name in failed]
    return {"status": status, "conclusion": conclusion, "steps": steps}


@pytest.mark.parametrize(
    ("job", "outcome"),
    [
        (_job(None, status="in_progress"), "pending"),
        (_job("success"), "ok"),
        (_job("failure", [watcher.PREFLIGHT_STEP]), "preflight"),
        # A CAM post that failed after a clean preflight is the author's to fix.
        (_job("failure", ["CAM"]), "other-failure"),
        (_job("failure", ["Cache identity is read-only"]), "other-failure"),
        (_job("cancelled"), "other-failure"),
    ],
)
def test_only_a_failed_preflight_is_acted_on(job, outcome):
    assert watcher.cam_outcome(job) == outcome


def test_the_selection_is_read_from_the_preflight_annotation():
    notes = [
        {"title": "", "message": "Process completed with exit code 1."},
        {
            "title": watcher.PREFLIGHT_STEP,
            "message": "farm selection (2): package:features:a, package:features:b; "
            "2 cache leaves missing: package:features:a, part:a",
        },
    ]
    assert watcher.selection(notes) == ["package:features:a", "package:features:b"]


def test_an_annotation_without_a_selection_builds_nothing():
    notes = [{"title": watcher.PREFLIGHT_STEP, "message": "1 cache leaves missing: part:a"}]
    assert watcher.selection(notes) is None


def test_an_empty_selection_builds_nothing():
    notes = [{"title": watcher.PREFLIGHT_STEP, "message": "farm selection (0): ; 0 cache"}]
    assert watcher.selection(notes) is None


def test_a_selection_cut_by_the_annotation_cap_builds_nothing():
    # GitHub truncates a long annotation: fewer labels than the count, the
    # last one possibly cut mid-name.
    notes = [{"title": watcher.PREFLIGHT_STEP,
              "message": "farm selection (40): package:features:a, package:feat"}]
    assert watcher.selection(notes) is None


def test_a_selection_cut_inside_the_nth_label_without_semicolon_builds_nothing():
    # #4274 (#4250 P3): count matches, but the trailing `;` is missing because
    # GitHub truncated inside the N-th label.
    notes = [{"title": watcher.PREFLIGHT_STEP,
              "message": "farm selection (2): package:features:a, package:feat"}]
    assert watcher.selection(notes) is None


def test_a_failed_watcher_run_is_cancelled_before_marking_farm_failed(monkeypatch, tmp_path):
    # #4274 (#4250 P2): a watcher-owned run that ends in launcher-died (or any
    # state other than succeeded/running) must be cancelled so remote leaves
    # settle and the snapshot cleans up; unsettled cancels hold in cancelling.
    entry = {"state": "launched", "owner": watcher.TAG, "farm_run": "r1", "ci_run": 5}
    watch = _watcher(monkeypatch, tmp_path, {"7@c1": dict(entry)})
    calls = []
    cancel_rc = [1]

    def farm(*args, **kw):
        calls.append(args[0])
        if args[0] == "status":
            return _Done(0, stdout='{"state": "launcher-died"}')
        if args[0] == "cancel":
            return _Done(cancel_rc[0], stderr="leaves still running" if cancel_rc[0] else "")
        raise AssertionError(args)

    monkeypatch.setattr(watcher, "_farm", farm)
    monkeypatch.setattr(watcher, "open_heads", lambda repo: {7: "c1"})
    monkeypatch.setattr(watcher.Watcher, "discover", lambda self, heads: None)

    watch.tick()
    assert watch.state["7@c1"]["state"] == "cancelling"
    assert watch.state["7@c1"]["cancel_target"] == "farm-failed"
    assert watch.active() == 1
    assert calls == ["status", "cancel"]

    # Still unsettled on next tick: retries cancel directly (no status poll,
    # not misclassified as superseded while PR head is unchanged).
    watch.tick()
    assert watch.state["7@c1"]["state"] == "cancelling"
    assert watch.active() == 1
    assert calls == ["status", "cancel", "cancel"]

    # Once cancel settles, transitions to farm-failed and frees the slot.
    cancel_rc[0] = 0
    watch.tick()
    assert watch.state["7@c1"]["state"] == "farm-failed"
    assert watch.state["7@c1"]["why"] == "farm run launcher-died"
    assert watch.active() == 0
    assert calls == ["status", "cancel", "cancel", "cancel"]


def test_an_adopted_failed_run_is_marked_farm_failed_without_cancelling(monkeypatch, tmp_path):
    entry = {"state": "launched", "owner": "adopted", "farm_run": "r1", "ci_run": 5}
    watch = _watcher(monkeypatch, tmp_path, {"7@c1": dict(entry)})
    calls = []

    def farm(*args, **kw):
        calls.append(args[0])
        if args[0] == "status":
            return _Done(0, stdout='{"state": "launcher-died"}')
        raise AssertionError(args)

    monkeypatch.setattr(watcher, "_farm", farm)
    watch.advance()
    assert watch.state["7@c1"]["state"] == "farm-failed"
    assert calls == ["status"]


def test_a_cancel_that_did_not_settle_is_not_advanced_to_farm_failed(monkeypatch, tmp_path):
    entry = {"state": "launched", "owner": watcher.TAG, "farm_run": "r1", "ci_run": 5}
    watch = _watcher(monkeypatch, tmp_path, {"7@c1": dict(entry)})
    calls = []

    def farm(*args, **kw):
        calls.append(args[0])
        # cancel stopped the supervisor without settling: status says it died
        if args[0] == "status":
            return _Done(0, stdout='{"state": "launcher-died"}')
        return _Done(1, stderr="remote leaves still running")

    monkeypatch.setattr(watcher, "_farm", farm)
    monkeypatch.setattr(watcher, "open_heads", lambda repo: {7: "c2"})
    monkeypatch.setattr(watcher.Watcher, "discover", lambda self, heads: None)
    watch.tick()
    watch.tick()
    assert watch.state["7@c1"]["state"] == "cancelling"
    assert watch.active() == 1
    assert calls == ["cancel", "cancel"]


class _Done:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr, self.args = returncode, stdout, stderr, []


def _watcher(monkeypatch, tmp_path, state):
    monkeypatch.setattr(watcher.farm_build, "runs_root", lambda _: tmp_path)
    options = watcher.argparse.Namespace(
        repo="o/r", dry_run=False, max_leaves=16, max_active=2, leaf_timeout=90
    )
    watch = watcher.Watcher(options)
    watch.state = state
    return watch


def test_a_focused_run_of_the_same_commit_is_not_adopted(monkeypatch):
    rows = '{"run_id": "focused", "commit": "c1", "targets": ["drawing:a"]}\n'
    rows += '{"run_id": "prereqs", "commit": "c1", "targets": ["package:features:a", "package:features:b"]}\n'
    monkeypatch.setattr(watcher, "_farm", lambda *args, **kw: _Done(stdout=rows))
    assert watcher.running_farm_run("c1", ["package:features:a"]) == "prereqs"
    assert watcher.running_farm_run("c1", ["package:features:c"]) is None


def test_the_watcher_stops_before_polling_while_farm_dispatch_is_off(
    monkeypatch, capsys
):
    monkeypatch.setenv("HARMONIC_FARM_DISPATCH", "off")
    monkeypatch.setattr(
        watcher, "Watcher", lambda options: pytest.fail("the watcher polled")
    )
    assert watcher.main(["--once"]) == 2
    assert "farm dispatch is off" in capsys.readouterr().err


def test_a_failed_rerun_is_retried_next_poll(monkeypatch, tmp_path):
    watch = _watcher(monkeypatch, tmp_path, {"7@c1": {"state": "built", "ci_run": 5}})
    monkeypatch.setattr(watcher, "_gh", lambda *a: {"status": "completed", "conclusion": "failure"})
    monkeypatch.setattr(watcher.subprocess, "run", lambda *a, **kw: _Done(1, stderr="HTTP 502"))
    watch.advance()
    assert watch.state["7@c1"]["state"] == "built"
    monkeypatch.setattr(watcher.subprocess, "run", lambda *a, **kw: _Done(0))
    watch.advance()
    assert watch.state["7@c1"]["state"] == "rerun"


def test_an_unsettled_cancel_is_retried_until_it_settles(monkeypatch, tmp_path):
    entry = {"state": "launched", "owner": watcher.TAG, "farm_run": "r1", "ci_run": 5}
    watch = _watcher(monkeypatch, tmp_path, {"7@c1": dict(entry)})
    monkeypatch.setattr(watcher, "_farm", lambda *a, **kw: _Done(1, stderr="leaves still running"))
    watch.cancel_superseded({7: "c2"})
    assert watch.state["7@c1"]["state"] == "cancelling"
    assert watch.active() == 1
    monkeypatch.setattr(watcher, "_farm", lambda *a, **kw: _Done(0))
    watch.cancel_superseded({7: "c2"})
    assert watch.state["7@c1"]["state"] == "superseded"


def test_a_status_error_is_not_read_as_a_missing_run(monkeypatch):
    monkeypatch.setattr(watcher, "_farm", lambda *a, **kw: _Done(1, stderr="sharing violation"))
    with pytest.raises(watcher.subprocess.CalledProcessError):
        watcher.farm_state("r1")
    monkeypatch.setattr(watcher, "_farm", lambda *a, **kw: _Done(2))
    assert watcher.farm_state("r1") == "missing"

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
            "message": "2 cache leaves missing: package:features:a, part:a; "
            "farm selection: package:features:a, package:features:b",
        },
    ]
    assert watcher.selection(notes) == ["package:features:a", "package:features:b"]


def test_an_annotation_without_a_selection_builds_nothing():
    notes = [{"title": watcher.PREFLIGHT_STEP, "message": "1 cache leaves missing: part:a"}]
    assert watcher.selection(notes) is None

"""Tests for .github/scripts/cam_ci.py preflight scoping and empty-scope handling."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CAM_CI_PATH = REPO_ROOT / ".github" / "scripts" / "cam_ci.py"


def _load_cam_ci(monkeypatch):
    monkeypatch.chdir(REPO_ROOT)
    spec = importlib.util.spec_from_file_location("cam_ci_under_test", CAM_CI_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_preflight_empty_scope_skips_probe_and_azure_backend(monkeypatch, tmp_path):
    """#4274 (#4260 P3): 0 stems in scope must return early without calling
    probe() or initializing _artifact_cache._backend()."""
    cam_ci = _load_cam_ci(monkeypatch)
    sentinel_control = object()
    monkeypatch.setattr(cam_ci, "_graph", lambda: sentinel_control)
    monkeypatch.setattr(
        cam_ci, "_scope", lambda control, base: ([], "0 of 2 CAM stems differ from the PR base")
    )

    def _forbidden(*_args, **_kwargs):
        raise AssertionError("must not probe or initialize Azure backend on empty scope")

    monkeypatch.setattr(cam_ci, "probe", _forbidden)
    monkeypatch.setattr(cam_ci._artifact_cache, "_backend", _forbidden)

    out_json = tmp_path / "preflight.json"
    stems_file = tmp_path / "stems.json"
    github_output = tmp_path / "github_output.txt"
    summary_file = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_OUTPUT", str(github_output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_file))

    options = argparse.Namespace(
        base=str(tmp_path / "base"),
        json=str(out_json),
        stems_file=str(stems_file),
    )
    rc = cam_ci.preflight(options)

    assert rc == 0
    assert json.loads(out_json.read_text(encoding="utf-8")) == {
        "leaves": [],
        "missing": [],
        "rebuild": [],
    }
    assert json.loads(stems_file.read_text(encoding="utf-8")) == []
    assert "stems=0\n" in github_output.read_text(encoding="utf-8")
    assert "0 CAM stems" in summary_file.read_text(encoding="utf-8")


def test_probe_empty_stems_returns_without_initializing_backend(monkeypatch):
    """Direct probe(control, []) also avoids initializing _artifact_cache._backend()."""
    cam_ci = _load_cam_ci(monkeypatch)

    def _forbidden(*_args, **_kwargs):
        raise AssertionError("must not initialize backend for 0 stems")

    monkeypatch.setattr(cam_ci._artifact_cache, "_backend", _forbidden)
    assert cam_ci.probe(object(), []) == {"leaves": [], "missing": [], "rebuild": []}

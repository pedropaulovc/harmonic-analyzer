"""Offline regression tests for compact release numbering and Pillow APIs."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
import tomllib
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject

import cut_release
import trim_renders


def test_release_refuses_an_incomplete_or_stale_comparison_gallery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The `gallery` task owns the release gallery and fails loud, so staging must too:
    a missing overlay, or a gallery older than the geometry it claims to show,
    would publish a dishonest release."""
    comparisons = tmp_path / "comparisons"
    for name in ("render", "composite", "ref"):
        (comparisons / name).mkdir(parents=True)
    (comparisons / "manifest.json").write_text(
        json.dumps({"pairs": [{"id": "ch30"}]}), encoding="utf-8"
    )
    (comparisons / "scores.json").write_text(json.dumps({"ch30": 1.5}), "utf-8")
    (comparisons / "index.html").write_bytes(b"gallery")
    (comparisons / "ATTRIBUTION.md").write_bytes(b"credits")
    for relative in (
        "render/ch30.jpg",
        "composite/ch30_cad.jpg",
        "composite/ch30_blend.jpg",
        "ref/ch30.jpg",
    ):
        (comparisons / relative).write_bytes(b"jpg")
    scene = tmp_path / "harmonic-analyzer.json"
    scene.write_text("{}", encoding="utf-8")
    older = time.time() - 600
    os.utime(scene, (older, older))
    os.utime(comparisons / "manifest.json", (older, older))
    monkeypatch.setattr(cut_release, "COMPARISONS_DIR", comparisons)
    monkeypatch.setattr(cut_release, "SCENE_JSON", scene)

    stage = tmp_path / "stage"
    stage.mkdir()
    facts = cut_release.stage_comparisons(stage)
    assert facts["pairs"] == 1
    assert facts["mean_score"] == 1.5
    assert (stage / "comparisons" / "index.html").is_file()

    os.utime(comparisons / "scores.json", (older - 60, older - 60))
    with pytest.raises(SystemExit, match="doit gallery"):
        cut_release.stage_comparisons(stage)

    os.utime(comparisons / "scores.json", None)
    (comparisons / "composite" / "ch30_blend.jpg").unlink()
    with pytest.raises(SystemExit, match="doit gallery"):
        cut_release.stage_comparisons(stage)


def _tags(monkeypatch: pytest.MonkeyPatch, *tags: str) -> None:
    monkeypatch.setattr(cut_release, "_git", lambda *_args, **_kwargs: "\n".join(tags))


def test_existing_tags_ignores_legacy_semver(monkeypatch: pytest.MonkeyPatch) -> None:
    _tags(monkeypatch, "v0.20.0", "v9", "v21", "v01", "not-a-release")

    assert cut_release._existing_tags() == [9, 21]


def test_default_version_increments_latest_compact_tag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _tags(monkeypatch, "v0.20.0", "v9", "v21")

    assert cut_release.resolve_version(None) == "v22"


def test_default_version_starts_at_v1_without_compact_tags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _tags(monkeypatch, "v0.20.0", "v1.2.3")

    assert cut_release.resolve_version(None) == "v1"


def test_release_requires_configured_cad_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cut_release._config, "release_revision", lambda: "v22")

    cut_release.require_configured_revision("v22")
    with pytest.raises(SystemExit, match="does not match configured CAD Revision"):
        cut_release.require_configured_revision("v23")


def test_published_release_advances_tracked_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "release.yaml"
    source.write_text("next_revision: v22\n", encoding="utf-8")
    monkeypatch.setattr(cut_release, "RELEASE_VERSION_FILE", source)
    monkeypatch.setattr(cut_release._config, "release_revision", lambda: "v22")

    assert cut_release.advance_configured_revision("v22") == "v23"
    assert source.read_text(encoding="utf-8") == "next_revision: v23\n"


def test_revision_advance_is_staged_before_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "release.yaml"
    source.write_bytes(b"next_revision: v22\n")
    monkeypatch.setattr(cut_release, "RELEASE_VERSION_FILE", source)
    monkeypatch.setattr(cut_release._config, "release_revision", lambda: "v22")

    prepared = cut_release.prepare_configured_revision_advance("v22")
    try:
        assert prepared.next_version == "v23"
        assert [path for path, _ in prepared.updates] == [source]
        assert all(temporary.exists() for _, temporary in prepared.updates)
        assert source.read_bytes() == b"next_revision: v22\n"
        assert prepared.commit() == "v23"
    finally:
        prepared.discard()

    assert source.read_text(encoding="utf-8") == "next_revision: v23\n"
    assert all(not temporary.exists() for _, temporary in prepared.updates)


@pytest.mark.parametrize(
    "text",
    [
        "name: missing revision\n",
        "next_revision: v21\n",
        "next_revision: v22\nnext_revision: v22\n",
    ],
)
def test_invalid_release_revision_discards_the_prepared_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str,
) -> None:
    source = tmp_path / "release.yaml"
    source.write_bytes(text.encode("utf-8"))
    monkeypatch.setattr(cut_release, "RELEASE_VERSION_FILE", source)
    monkeypatch.setattr(cut_release._config, "release_revision", lambda: "v22")

    with pytest.raises(RuntimeError, match="expected exactly one next_revision"):
        cut_release.prepare_configured_revision_advance("v22")

    assert source.read_bytes() == text.encode("utf-8")
    assert not tuple(tmp_path.glob(".release.yaml.*.tmp"))


def test_revision_prepare_io_failure_discards_all_temps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "release.yaml"
    source.write_bytes(b"next_revision: v22\n")
    monkeypatch.setattr(cut_release, "RELEASE_VERSION_FILE", source)
    monkeypatch.setattr(cut_release._config, "release_revision", lambda: "v22")

    def refuse_fsync(_descriptor: int) -> None:
        raise OSError("cannot flush release.yaml")

    monkeypatch.setattr(os, "fsync", refuse_fsync)
    with pytest.raises(RuntimeError, match="could not prepare revision update"):
        cut_release.prepare_configured_revision_advance("v22")

    assert source.read_bytes() == b"next_revision: v22\n"
    assert not tuple(tmp_path.glob(".release.yaml.*.tmp"))


def test_revision_install_failure_reports_and_discards_temps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "release.yaml"
    source.write_bytes(b"next_revision: v22\n")
    monkeypatch.setattr(cut_release, "RELEASE_VERSION_FILE", source)
    monkeypatch.setattr(cut_release._config, "release_revision", lambda: "v22")
    prepared = cut_release.prepare_configured_revision_advance("v22")

    def refuse_install(_temporary: Path, _destination: Path) -> None:
        raise PermissionError("release.yaml is read-only")

    monkeypatch.setattr(os, "replace", refuse_install)
    try:
        with pytest.raises(RuntimeError, match="partial revision install") as failure:
            prepared.commit()
        assert "installed (none)" in str(failure.value)
        assert str(source) in str(failure.value)
        assert source.read_bytes() == b"next_revision: v22\n"
    finally:
        prepared.discard()
    assert all(not temporary.exists() for _, temporary in prepared.updates)


def test_revision_advance_touches_only_release_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "release.yaml"
    source.write_bytes(b"next_revision: v22\r\n# unchanged\r\n")
    monkeypatch.setattr(cut_release, "RELEASE_VERSION_FILE", source)
    monkeypatch.setattr(cut_release._config, "release_revision", lambda: "v22")

    assert cut_release.advance_configured_revision("v22") == "v23"
    assert source.read_bytes() == b"next_revision: v23\r\n# unchanged\r\n"


def test_explicit_compact_version_is_accepted() -> None:
    assert cut_release.resolve_version("v42") == "v42"


@pytest.mark.parametrize("version", ["v0", "v01", "v1.0.0", "22", "v-1"])
def test_invalid_explicit_versions_are_rejected(version: str) -> None:
    with pytest.raises(SystemExit, match="version must look like vNN"):
        cut_release.resolve_version(version)


@pytest.fixture
def readout_report(
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, object]:
    """A deterministic readout input without the report's Monte Carlo layer.

    The release tests exercise the real procedure renderer and bundle staging;
    error-budget tests own the report's numerical correctness.
    """
    import error_budget

    budget = error_budget.load_budget()
    nom = error_budget.nominal()
    capacity = 4.7
    pen_per_bar_at_min = nom.pen_half / capacity
    null_station_mm = -0.5
    report = {
        "nominal": nom.__dict__,
        "closed_form": {
            "mg-magnifier": {
                "ordinate_capacity_full_scale_bars": capacity,
                "lever_radius_min_mm": nom.lever_r_min,
                "lever_radius_built_mm": nom.lever_r_built,
                "lever_radius_max_mm": nom.lever_r_max,
                "wheel_ratio": nom.wheel_ratio,
                "pen_mm_per_full_scale_bar_at_min": pen_per_bar_at_min,
                "pen_mm_per_full_scale_bar_at_built": (
                    pen_per_bar_at_min
                    * error_budget.wire_moment_arm(nom, nom.lever_r_built)
                    / error_budget.wire_moment_arm(nom, nom.lever_r_min)
                ),
            },
            "readout": {
                "pen_half_stroke_mm": nom.pen_half,
                "assumed_reading_uncertainty_mm": float(
                    budget["reserved"]["readout"]["reading_uncertainty_mm"]
                ),
            },
        },
        "null_lift_ordinate": -null_station_mm / nom.d_max,
        "null_station_mm": null_station_mm,
        "station_setting_tolerance_mm": float(
            budget["critical_features"]["station_setting"]["tolerance"]
        ),
        "cam_home_phase": {"deg": nom.cam_home_deg},
        "station_hold": error_budget.station_hold_friction(nom),
        "closure": {"nominal_residual_mae": 0.01},
    }
    monkeypatch.setattr(error_budget, "build_report", lambda: report)
    return report


def test_staged_readout_procedure_references_resolve_inside_the_bundle(
    tmp_path, readout_report
):
    """READOUT.md sends the reader to the operating explanation; a release
    consumer has only the bundle, so that page (and the pages IT cross-links
    with ./) must be staged beside it, every ./ link among them must resolve
    within the stage, and every link that points OUT of the bundle must be
    rewritten to something the reader can follow: a blob URL at the release
    tag for a tracked repo file, plain text naming the path for the
    non-redistributable references submodule. A relative link surviving into
    the zip would be dead on arrival."""
    import re
    from urllib.parse import unquote, urlsplit

    staged = cut_release.stage_readout_procedure(tmp_path, "v42")
    assert {"READOUT.md", "NOTICE.md", "LICENSE", "docs/device-operation.md"} <= set(staged)
    for rel in staged:
        assert (tmp_path / rel).is_file(), rel
    readout = (tmp_path / "READOUT.md").read_text(encoding="utf-8")
    readout_references = set(re.findall(r"`(docs/[^`]+\.md)`", readout))
    assert "docs/device-operation.md" in readout_references
    for target in readout_references:
        assert (tmp_path / target).is_file(), f"READOUT.md -> {target}"
    docs = cut_release.operating_docs()
    links = re.compile(r"\]\(([^)\s]+)[^)]*\)")
    repository_targets = set()
    for name in docs:
        page = (tmp_path / "docs" / name).read_text(encoding="utf-8")
        for target in links.findall(page):
            url = urlsplit(target)
            if url.scheme in {"https", "http", "mailto"} or target.startswith("#"):
                if url.netloc == "github.com" and "/blob/" in url.path:
                    provenance = re.fullmatch(r"/[^/]+/[^/]+/blob/v42/(.+)", url.path)
                    assert provenance is not None, f"{name} -> {target} lost its release tag"
                    source = unquote(provenance[1])
                    assert not source.startswith("references/"), target
                    assert (cut_release.REPO_ROOT / source).is_file(), target
                    repository_targets.add(source)
                continue
            assert target.startswith("./"), f"{name} -> {target} escapes the bundle"
            assert (tmp_path / "docs" / unquote(url.path)).is_file(), (
                f"{name} -> {target}"
            )
    assert "cad/config/error_budget.yaml" in repository_targets
    # Third-party scans keep their source paths, without dead submodule blob links.
    paper = (tmp_path / "docs" / "michelson-1898-trial-accuracy.md").read_text(
        encoding="utf-8"
    )
    sources = re.findall(r"`(references/[^`]+)`", paper)
    assert "references/albert-michelsons-harmonic-analyzer/28_Michelsons_1898_Paper.pdf" in sources


def test_staged_docs_reject_a_link_the_bundle_cannot_serve():
    """The rewrite is a GATE, not a best effort: a ./ link to an unstaged page,
    or a repo path that is not tracked at the tag, must fail the release."""
    with pytest.raises(RuntimeError, match="not staged"):
        cut_release.portable_links("[x](./gone.md)", "d.md", "v42", {"d.md"})
    with pytest.raises(RuntimeError, match="not tracked"):
        cut_release.portable_links(
            "[x](../config/no-such.yaml)", "d.md", "v42", {"d.md"}
        )
    # an UNTRACKED page is absent from the tag the provenance manifest pins
    # (preflight reads the tree with --untracked-files=no), so staging it would
    # publish documentation the release claims is not there
    with pytest.raises(RuntimeError, match="not tracked"):
        cut_release.require_tracked("cad/docs/not-a-page.md", "closure")
    cut_release.require_tracked("cad/docs/device-operation.md", "closure")


def test_release_notes_report_native_count() -> None:
    """The native Pack-and-Go count and the neutral export inventory are two
    different numbers. They shared the ``documents`` key, so
    ``stage_release_neutral``'s inventory silently overwrote the COM-derived
    count and the notes advertised the wrong one (CodeRabbit, PR #770)."""
    facts = {
        "native_documents": 137,
        "documents": 99,
        "sw_revision": "35",
        "parts": 99,
        "steps": 99,
        "stls": 121,
        "assemblies": 8,
        "config_meshes": 22,
        "pngs": 107,
        "comparisons": {"pairs": 3, "mean_score": None},
        "size_mb": 42.0,
    }

    notes = cut_release.release_notes("v42", facts)

    assert "native Pack-and-Go (137 referenced documents" in notes
    assert "99 referenced documents" not in notes


def test_release_notes_name_the_drawings_with_models_directory() -> None:
    """The drawing half of the native tree holds .SLDPRT/.SLDASM files beside
    each .SLDDRW, so it ships as ``drawings-with-models/``; the notes announce
    the rename from ``slddrw/`` (owner ruling on #727)."""
    facts = {
        "native_documents": 3,
        "sw_revision": "35",
        "parts": 3,
        "assemblies": 1,
        "steps": 3,
        "stls": 3,
        "config_meshes": 3,
        "pngs": 3,
        "comparisons": {"pairs": 0, "mean_score": None},
        "size_mb": 1.0,
    }

    notes = cut_release.release_notes("v42", facts)

    assert f"`{cut_release.DRAWING_BUNDLE_DIR}/`" in notes
    assert "`slddrw/`" in notes


def test_release_notes_count_shared_member_files_not_part_documents() -> None:
    # Three shared purchased part documents declare seven members. Their STEP
    # inventory has four extra files, and every STL is member-qualified rather
    # than adding a bare STL for each part.
    facts = {
        "native_documents": 3,
        "sw_revision": "35",
        "parts": 3,
        "assemblies": 0,
        "steps": 7,
        "stls": 7,
        "config_meshes": 7,
        "pngs": 7,
        "comparisons": {"pairs": 0, "mean_score": None},
        "size_mb": 1.0,
    }

    notes = cut_release.release_notes("v42", facts)

    assert "`step/` -- 7 AP214 STEP files" in notes
    assert "`stl/` -- 7 fine binary STL files (mm)" in notes
    assert "declared shared purchased members and feature configurations" in notes
    assert "not every member of a shared SKU" in notes
    assert "STL for all 3 parts" not in notes
    assert "plus 7 per-configuration STLs" not in notes


def test_release_ships_a_family_traveler_once_and_a_placeholder_per_part(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    import _process_plans
    import export_features
    import prechips_traveler

    # Owner ruling 2026-11-24: a release ships "a placeholder pdf per part
    # that points to shared one".
    # Two feature-exporting parts under a synthetic family stem.
    stem, parts = "smoke_pair", ("ch_rocker_arm", "ch_rocker_hub")
    process = tmp_path / "process"
    (process / stem).mkdir(parents=True)
    (process / stem / "plan.toml").write_text(
        'title = "Smoke pair"\n'
        + "".join(
            f'[[parts]]\nid = "{part[10:]}"\n'
            f'file = "../../out/features/{part}/features.toml"\n'
            for part in parts
        ),
        encoding="utf-8",
    )
    out = tmp_path / "cad" / "out"
    monkeypatch.setattr(_process_plans, "PROCESS_ROOT", process)
    shop = process / "shop" / "common.toml"
    shop.parent.mkdir()
    shop.write_text("[standing]\n", encoding="utf-8")
    monkeypatch.setattr(_process_plans, "SHOP_DIR", shop.parent)
    monkeypatch.setattr(cut_release, "TRAVELER_STEMS", (stem,))
    monkeypatch.setattr(cut_release, "CAD_ROOT", out.parent)
    # The standing page's header carries release.yaml's revision.
    release = tmp_path / "release.yaml"
    release.write_text("next_revision: v42\n", encoding="utf-8")
    os.utime(release, (0, 0))
    monkeypatch.setattr(cut_release, "RELEASE_VERSION_FILE", release)
    manifests = [export_features.bundle_paths(part, out)[0] for part in parts]
    for manifest in manifests:
        manifest.parent.mkdir(parents=True)
        manifest.write_bytes(b'part = "fixture"\n')
    pdfs = _process_plans.traveler_pdf_paths(stem, out)
    names = [
        "smoke-pair-traveler.pdf", "ch-rocker-arm-traveler.pdf", "ch-rocker-hub-traveler.pdf",
    ]
    assert [pdf.name for pdf in pdfs] == names
    pdfs[0].parent.mkdir(parents=True)
    for pdf in pdfs:
        pdf.write_bytes(b"%PDF-1.4 " + pdf.name.encode())
    # The shop's standing page ships once beside them, under its own name.
    standing = prechips_traveler.standing_paths(out)[1]
    standing.parent.mkdir(parents=True)
    standing.write_bytes(b"%PDF-1.4 standing")
    shipped = [*names, "shop-standing-instructions.pdf"]

    stage = tmp_path / "stage"
    assert cut_release.stage_travelers(stage) == [f"travelers/{name}" for name in shipped]
    assert sorted(p.name for p in (stage / "travelers").iterdir()) == sorted(shipped)
    assert (stage / "travelers" / names[1]).read_bytes() == b"%PDF-1.4 " + names[1].encode()
    assert (stage / "travelers" / shipped[-1]).read_bytes() == b"%PDF-1.4 standing"

    # The notes count the two parts, not the four PDFs or the one nc/ directory.
    staged = [f"travelers/{name}" for name in shipped]
    assert cut_release._traveler_part_count(staged) == 2
    facts = {
        "native_documents": 3, "sw_revision": "35", "parts": 3, "assemblies": 1,
        "steps": 3, "stls": 3, "config_meshes": 3, "pngs": 3,
        "comparisons": {"pairs": 0, "mean_score": None}, "size_mb": 1.0,
        "travelers": staged,
    }
    notes = cut_release.release_notes("v42", facts)
    assert notes.count("shop-standing-instructions.pdf") == 1
    assert "(2 parts), rendered by prechips" in notes

    assert cut_release._nc_part_count([f"nc/{stem}/A.nc", f"nc/{stem}/B.nc"]) == 2
    assert cut_release._nc_part_count(["nc/ch_rocker_arm/A.nc"]) == 1

    # A missing standing page, or one older than any shop file, fails the cut.
    standing.unlink()
    with pytest.raises(
        RuntimeError,
        match=r"required traveler is missing.*shop-standing-instructions.*prechips:standing",
    ):
        cut_release.stage_travelers(tmp_path / "no-standing")
    standing.write_bytes(b"%PDF-1.4 standing")
    newer = standing.stat().st_mtime + 60
    os.utime(release, (newer, newer))
    with pytest.raises(RuntimeError, match=r"traveler is stale.*release\.yaml.*prechips:standing"):
        cut_release.stage_travelers(tmp_path / "stale-revision")
    os.utime(release, (0, 0))
    # A shop file newer than the page (not than the sheets) stales the page.
    os.utime(standing, (30, 30))
    os.utime(shop, (60, 60))
    with pytest.raises(RuntimeError, match=r"traveler is stale.*common\.toml.*prechips:standing"):
        cut_release.stage_travelers(tmp_path / "stale-standing")
    os.utime(standing, None)

    # A missing placeholder, and any sheet older than plan.toml or either part's
    # manifest, fails the cut.
    pdfs[2].unlink()
    with pytest.raises(RuntimeError, match="required traveler is missing.*ch-rocker-hub"):
        cut_release.stage_travelers(tmp_path / "missing")
    pdfs[2].write_bytes(b"%PDF-1.4 again")
    plan_file = process / stem / "plan.toml"
    newer_plan = pdfs[2].stat().st_mtime + 60
    os.utime(plan_file, (newer_plan, newer_plan))
    with pytest.raises(RuntimeError, match=r"traveler is stale.*plan\.toml"):
        cut_release.stage_travelers(tmp_path / "stale-plan")
    os.utime(plan_file, (0, 0))
    newer = manifests[1].stat().st_mtime + 60
    os.utime(manifests[1], (newer, newer))
    with pytest.raises(RuntimeError, match="traveler is stale.*ch_rocker_hub"):
        cut_release.stage_travelers(tmp_path / "stale")
    os.utime(manifests[1], (0, 0))

    # So does a sheet older than any other file the render reads (#2787): a
    # setup picture, the shop, a cad/config file the render checks against.
    picture = process / stem / "diagrams" / "setup.svg"
    picture.parent.mkdir()
    picture.write_text("<svg/>", encoding="utf-8")
    gauge_choice = tmp_path / "gauge-choice.toml"
    gauge_choice.write_text("", encoding="utf-8")
    monkeypatch.setattr(_process_plans, "PRECHIPS_CONFIGS", (gauge_choice,))
    newer = pdfs[0].stat().st_mtime + 60
    for path in (picture, shop, gauge_choice):
        for other in (picture, shop, gauge_choice):
            os.utime(other, (0, 0))
        os.utime(path, (newer, newer))
        with pytest.raises(RuntimeError, match=rf"traveler is stale.*{path.name}.*prechips:{stem}"):
            cut_release.stage_travelers(tmp_path / f"stale-{path.stem}")

    # No traveler enrolled: no standing page is needed or shipped.
    monkeypatch.setattr(cut_release, "TRAVELER_STEMS", ())
    assert cut_release.stage_travelers(tmp_path / "none") == []


def test_release_stages_every_cam_output_under_nc_and_refuses_missing_or_stale_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import _cam_programs
    import _process_plans
    import export_features

    # A synthetic enrolment of a feature-exporting part, every input of its
    # posted set under tmp_path.
    stem = "ch_rocker_arm"
    prog_names = ("ch-rocker-arm-01-face", "ch-rocker-arm-02-profile")
    process = tmp_path / "process"
    recipe = process / stem / "cam.py"
    recipe.parent.mkdir(parents=True)
    recipe.write_bytes(
        (
            f'STEM = "{stem}"\n'
            f'PROGRAMS = [("{prog_names[0]}", ()), ("{prog_names[1]}", ())]\n'
        ).encode()
    )
    (process / stem / "plan.toml").write_bytes(
        (
            "[parameters]\nhub_x_mm = 1.0\n"
            "[[setups]]\n"
            f'datum = "Run {prog_names[0]} and {prog_names[1]}."\n'
        ).encode()
    )
    (process / "shop").mkdir()
    (process / "shop" / "common.toml").write_bytes(b"[tools]\n")
    runtime = tmp_path / "_freecad_cam_runtime.py"
    runtime.write_bytes(b"# runtime\n")
    gcode = tmp_path / "_gcode.py"
    gcode.write_bytes(b"# gcode\n")
    cnc = tmp_path / "shop-equipment" / "cnc.toml"
    cnc.parent.mkdir()
    cnc.write_bytes(b"[cnc.jaw-clearance]\njaw_clearance_min_mm = 1.0\n")
    machine = cnc.parent / "pm-30mv.fcm"
    machine.write_bytes(b"{}\n")
    tools = cnc.parent / "tools-cutting.toml"
    tools.write_bytes(b"[tools]\n")
    face = tmp_path / "_cam_face.py"
    face.write_bytes(b"# face\n")
    out = tmp_path / "cad" / "out"
    monkeypatch.setattr(_cam_programs, "CAM_STEMS", (stem,))
    monkeypatch.setattr(_cam_programs, "PROCESS_ROOT", process)
    monkeypatch.setattr(_cam_programs, "RUNTIME_PATH", runtime)
    monkeypatch.setattr(_cam_programs, "GCODE_PATH", gcode)
    monkeypatch.setattr(_cam_programs, "CNC_EQUIPMENT_PATH", cnc)
    monkeypatch.setattr(_cam_programs, "MACHINE_PATH", machine)
    monkeypatch.setattr(_cam_programs, "TOOLS_CUTTING_PATH", tools)
    monkeypatch.setattr(_cam_programs, "FACE_PATH", face)
    monkeypatch.setattr(_process_plans, "PROCESS_ROOT", process)
    monkeypatch.setattr(_process_plans, "SHOP_DIR", process / "shop")
    monkeypatch.setattr(cut_release, "CAD_ROOT", out.parent)
    features, step = export_features.bundle_paths(stem, out)
    features.parent.mkdir(parents=True)
    features.write_bytes(b'part = "fixture"\n')
    step.write_bytes(b"ISO-10303-21;\n")
    directory = _cam_programs.nc_dir(stem, out)
    directory.mkdir(parents=True)
    for name in prog_names:
        (directory / f"{name}.nc").write_bytes(f"(PROGRAM {name})\nG0 Z5\n".encode())
    times = directory / _cam_programs.CYCLE_TIMES_NAME
    times.write_bytes(b'{"total_min": 1.0}\n')
    # freecadcmd's console log sits beside the outputs but is not one of them.
    (directory / "freecadcmd.log").write_bytes(b"FreeCAD console\n")
    manifest = directory / _cam_programs.MANIFEST_NAME
    inputs = {
        "features": features, "step": step, "plan": process / stem / "plan.toml",
        "shop/common.toml": process / "shop" / "common.toml",
        "shop-equipment/cnc.toml": cnc, "shop-equipment/tools-cutting.toml": tools,
        "shop-equipment/pm-30mv.fcm": machine, "recipe": recipe, "runtime": runtime, "gcode": gcode, "face": face,
    }

    def sha(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    source_commit = "a" * 40

    def write_manifest() -> None:
        manifest.write_bytes(json.dumps({
            "stem": stem,
            "source_commit": source_commit,
            "inputs": {name: {"path": p.name, "sha256": sha(p)} for name, p in inputs.items()},
            "programs": {f"{name}.nc": sha(directory / f"{name}.nc") for name in prog_names},
            "cycle_times": sha(times),
        }).encode())

    write_manifest()
    names = [f"{prog_names[0]}.nc", f"{prog_names[1]}.nc", "cycle_times.json", "manifest.json"]
    stage = tmp_path / "stage"
    staged = cut_release.stage_nc_programs(stage)
    assert staged == [f"nc/{stem}/{name}" for name in names]
    assert sorted(path.name for path in (stage / "nc" / stem).iterdir()) == sorted(names)
    for name in names:
        assert (stage / "nc" / stem / name).read_bytes() == (directory / name).read_bytes()
    nc_prov = cut_release.nc_provenance(stage)
    assert nc_prov == {
        stem: {
            "source_commit": source_commit,
            "programs": sorted(f"{n}.nc" for n in prog_names),
        }
    }
    facts = {
        "native_documents": 1, "sw_revision": "35", "steps": 1, "stls": 1,
        "assemblies": 1, "pngs": 1, "comparisons": {"pairs": 0, "mean_score": None},
        "size_mb": 1.0, "provenance": {"git": {"commit": "0" * 40}}, "nc": staged,
        "nc_provenance": nc_prov,
    }
    notes = cut_release.release_notes("v42", facts)
    assert "`nc/` -- CNC mill G-code for 1 parts" in notes
    assert source_commit in notes
    assert "`nc/`" not in cut_release.release_notes("v42", {**facts, "nc": []})
    assert source_commit not in cut_release.release_notes("v42", {**facts, "nc": []})

    # A program edited after posting no longer matches its manifest.
    (directory / f"{prog_names[1]}.nc").write_bytes(b"(PROGRAM OP2)\nG0 Z1\n")
    with pytest.raises(RuntimeError, match="differs from its manifest"):
        cut_release.stage_nc_programs(tmp_path / "edited")
    write_manifest()
    # Programs posted from an earlier version of any input are stale: the
    # refusal names the changed file.
    for name, path in inputs.items():
        original = path.read_bytes()
        path.write_bytes(original + b"# edited after the post\n")
        with pytest.raises(RuntimeError, match=f"stale.*{path.name}.*doit -s cam:{stem}"):
            cut_release.stage_nc_programs(tmp_path / f"stale-{name}")
        path.write_bytes(original)
    assert not any((tmp_path / f"stale-{name}").exists() for name in inputs)
    # Cycle times rewritten after the post.
    times.write_bytes(b'{"total_min": 2.0}\n')
    with pytest.raises(RuntimeError, match=f"{times.name} differs from its manifest"):
        cut_release.stage_nc_programs(tmp_path / "times")
    times.write_bytes(b'{"total_min": 1.0}\n')
    # A manifest from a driver that recorded fewer inputs.
    recorded = json.loads(manifest.read_bytes())
    del recorded["inputs"]["plan"]
    manifest.write_bytes(json.dumps(recorded).encode())
    with pytest.raises(RuntimeError, match="stale.*records inputs"):
        cut_release.stage_nc_programs(tmp_path / "fewer")
    write_manifest()
    times.unlink()
    with pytest.raises(RuntimeError, match="required NC output is missing"):
        cut_release.stage_nc_programs(tmp_path / "missing")

    monkeypatch.setattr(_cam_programs, "CAM_STEMS", ())
    assert cut_release.stage_nc_programs(tmp_path / "none") == []
    assert not (tmp_path / "none").exists()


def test_rocker_strap_release_binds_six_program_filenames_traveler_and_source_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#4537: reject obsolete v56 4-file NC sets, leftover .nc files, extra
    manifest entries, drifted plan.toml citations, and missing source_commit;
    expose valid 6-file NC provenance in PROVENANCE.json and release_notes()."""
    import _cam_programs
    import _process_plans
    import export_features

    stem = "ch_rocker_strap"
    current_programs = (
        "ch-rocker-strap-01-face-1-rough",
        "ch-rocker-strap-02-face-2-rough",
        "ch-rocker-strap-03-face-1-finish",
        "ch-rocker-strap-04-face-2-finish",
        "ch-rocker-strap-05-hub",
        "ch-rocker-strap-06-outline",
    )
    v56_programs = (
        "ch-rocker-strap-01-rough-faces",
        "ch-rocker-strap-02-finish-face-1",
        "ch-rocker-strap-03-finish-face-2-hub",
        "ch-rocker-strap-04-outline",
    )
    current_plan_text = (
        "[parameters]\nhub_x_mm = 1.0\n"
        "[[setups]]\n"
        'datum = "Programs ch-rocker-strap-01-face-1-rough to -04-face-2-finish '
        'and ch-rocker-strap-05-hub."\n'
        "[[setups]]\n"
        'datum = "Program ch-rocker-strap-06-outline."\n'
    )
    v56_plan_text = (
        "[parameters]\nhub_x_mm = 1.0\n"
        "[[setups]]\n"
        'datum = "Programs ch-rocker-strap-01-rough-faces, '
        'ch-rocker-strap-02-finish-face-1, ch-rocker-strap-03-finish-face-2-hub, '
        'ch-rocker-strap-04-outline."\n'
    )
    shorthand_drift_plan_text = (
        "[parameters]\nhub_x_mm = 1.0\n"
        "[[setups]]\n"
        'datum = "Programs ch-rocker-strap-01-face-1-rough to -04-outline, '
        'ch-rocker-strap-05-hub, ch-rocker-strap-06-outline."\n'
    )

    process = tmp_path / "process"
    recipe = process / stem / "cam.py"
    recipe.parent.mkdir(parents=True)
    recipe.write_text(
        f'STEM = "{stem}"\nPROGRAMS = {[(name, ()) for name in current_programs]!r}\n',
        encoding="utf-8",
    )
    plan_file = process / stem / "plan.toml"
    plan_file.write_text(current_plan_text, encoding="utf-8")
    (process / "shop").mkdir()
    (process / "shop" / "common.toml").write_bytes(b"[tools]\n")
    runtime = tmp_path / "_freecad_cam_runtime.py"
    runtime.write_bytes(b"# runtime\n")
    gcode = tmp_path / "_gcode.py"
    gcode.write_bytes(b"# gcode\n")
    cnc = tmp_path / "shop-equipment" / "cnc.toml"
    cnc.parent.mkdir()
    cnc.write_bytes(b"[cnc.jaw-clearance]\njaw_clearance_min_mm = 1.0\n")
    machine = cnc.parent / "pm-30mv.fcm"
    machine.write_bytes(b"{}\n")
    tools = cnc.parent / "tools-cutting.toml"
    tools.write_bytes(b"[tools]\n")
    face = tmp_path / "_cam_face.py"
    face.write_bytes(b"# face\n")
    out = tmp_path / "cad" / "out"

    monkeypatch.setattr(_cam_programs, "CAM_STEMS", (stem,))
    monkeypatch.setattr(_cam_programs, "PROCESS_ROOT", process)
    monkeypatch.setattr(_cam_programs, "RUNTIME_PATH", runtime)
    monkeypatch.setattr(_cam_programs, "GCODE_PATH", gcode)
    monkeypatch.setattr(_cam_programs, "CNC_EQUIPMENT_PATH", cnc)
    monkeypatch.setattr(_cam_programs, "MACHINE_PATH", machine)
    monkeypatch.setattr(_cam_programs, "TOOLS_CUTTING_PATH", tools)
    monkeypatch.setattr(_cam_programs, "FACE_PATH", face)
    monkeypatch.setattr(_process_plans, "PROCESS_ROOT", process)
    monkeypatch.setattr(_process_plans, "SHOP_DIR", process / "shop")
    monkeypatch.setattr(cut_release, "CAD_ROOT", out.parent)

    features, step = export_features.bundle_paths(stem, out)
    features.parent.mkdir(parents=True)
    features.write_bytes(b'part = "fixture"\n')
    step.write_bytes(b"ISO-10303-21;\n")

    directory = _cam_programs.nc_dir(stem, out)
    directory.mkdir(parents=True)
    times = directory / _cam_programs.CYCLE_TIMES_NAME
    times.write_bytes(b'{"total_min": 4.2}\n')
    manifest = directory / _cam_programs.MANIFEST_NAME
    inputs = {
        "features": features,
        "step": step,
        "plan": plan_file,
        "shop/common.toml": process / "shop" / "common.toml",
        "shop-equipment/cnc.toml": cnc,
        "shop-equipment/pm-30mv.fcm": machine,
        "shop-equipment/tools-cutting.toml": tools,
        "recipe": recipe,
        "runtime": runtime,
        "gcode": gcode,
        "face": face,
    }
    commit_sha = "1234567890abcdef1234567890abcdef12345678"

    def sha(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def populate_nc(
        names: tuple[str, ...],
        *,
        source_commit: str | None = commit_sha,
        extra_manifest_programs: dict[str, str] | None = None,
    ) -> None:
        for old in directory.glob("*.nc"):
            old.unlink()
        for name in names:
            (directory / f"{name}.nc").write_bytes(f"({name})\nG20\nG0 Z0.2\n".encode())
        programs_map = {f"{name}.nc": sha(directory / f"{name}.nc") for name in names}
        if extra_manifest_programs:
            programs_map.update(extra_manifest_programs)
        payload: dict[str, object] = {
            "stem": stem,
            "inputs": {k: {"path": p.name, "sha256": sha(p)} for k, p in inputs.items()},
            "programs": programs_map,
            "cycle_times": sha(times),
        }
        if source_commit is not None:
            payload["source_commit"] = source_commit
        manifest.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # (a) v56 4-file staged set against current 6-file PROGRAMS -> rejected.
    populate_nc(v56_programs)
    with pytest.raises(RuntimeError, match="required NC output is missing"):
        cut_release.stage_nc_programs(tmp_path / "stage-v56-only")

    # (b1) 6 valid .nc files + leftover v56 .nc file in source dir -> rejected.
    populate_nc(current_programs)
    leftover = directory / "ch-rocker-strap-04-outline.nc"
    leftover.write_bytes(b"(v56 leftover)\n")
    with pytest.raises(RuntimeError, match="NC directory.*expected.*from current PROGRAMS"):
        cut_release.stage_nc_programs(tmp_path / "stage-leftover-src")
    leftover.unlink()

    # (b2) 6 valid .nc files + extra manifest entry -> rejected.
    populate_nc(
        current_programs,
        extra_manifest_programs={"ch-rocker-strap-04-outline.nc": "0" * 64},
    )
    with pytest.raises(RuntimeError, match="records programs.*expected.*from current PROGRAMS"):
        cut_release.stage_nc_programs(tmp_path / "stage-extra-manifest")

    # (b3) Pre-existing leftover v56 .nc file inside stage destination dir -> rejected.
    populate_nc(current_programs)
    dirty_stage = tmp_path / "stage-dirty-dest"
    (dirty_stage / "nc" / stem).mkdir(parents=True)
    (dirty_stage / "nc" / stem / "ch-rocker-strap-04-outline.nc").write_bytes(b"(stale)\n")
    with pytest.raises(RuntimeError, match="staged NC directory.*expected.*from current PROGRAMS"):
        cut_release.stage_nc_programs(dirty_stage)

    # (c1) 6 valid .nc files + plan.toml citing v56's 4 filenames -> rejected.
    plan_file.write_text(v56_plan_text, encoding="utf-8")
    populate_nc(current_programs)
    with pytest.raises(RuntimeError, match="traveler plan.*disagrees with staged NC programs"):
        cut_release.stage_nc_programs(tmp_path / "stage-v56-plan")

    # (c2) 6 valid .nc files + plan.toml shorthand range citing drifted suffix -> rejected.
    plan_file.write_text(shorthand_drift_plan_text, encoding="utf-8")
    populate_nc(current_programs)
    with pytest.raises(RuntimeError, match="unknown program 'ch-rocker-strap-04-outline'"):
        cut_release.stage_nc_programs(tmp_path / "stage-shorthand-drift")

    # Restore current plan.
    plan_file.write_text(current_plan_text, encoding="utf-8")

    # (d) Missing or blank source_commit in manifest.json -> rejected.
    populate_nc(current_programs, source_commit=None)
    with pytest.raises(RuntimeError, match="missing a non-empty source_commit"):
        cut_release.stage_nc_programs(tmp_path / "stage-no-commit")
    populate_nc(current_programs, source_commit="   ")
    with pytest.raises(RuntimeError, match="missing a non-empty source_commit"):
        cut_release.stage_nc_programs(tmp_path / "stage-blank-commit")

    # An unmanifested stem directory under stage/nc fails loud in nc_provenance.
    unmanifested_stage = tmp_path / "stage-unmanifested"
    (unmanifested_stage / "nc" / "rogue_stem").mkdir(parents=True)
    (unmanifested_stage / "nc" / "rogue_stem" / "rogue-01-cut.nc").write_bytes(b"(rogue)\n")
    with pytest.raises(RuntimeError, match="staged NC directory.*is missing manifest.json"):
        cut_release.nc_provenance(unmanifested_stage)

    # (e) Valid 6-file set + matching plan.toml + source_commit -> succeeds,
    # and source_commit + 6 filenames appear in PROVENANCE.json and release_notes().
    populate_nc(current_programs, source_commit=commit_sha)
    good_stage = tmp_path / "stage-good"
    staged = cut_release.stage_nc_programs(good_stage)
    expected_nc = sorted(f"{n}.nc" for n in current_programs)
    assert staged == [
        *(f"nc/{stem}/{n}.nc" for n in current_programs),
        f"nc/{stem}/cycle_times.json",
        f"nc/{stem}/manifest.json",
    ]
    assert sorted(p.name for p in (good_stage / "nc" / stem).glob("*.nc")) == expected_nc

    monkeypatch.setattr(
        cut_release,
        "_git_provenance",
        lambda version: {
            "commit": commit_sha,
            "commit_short": commit_sha[:7],
            "describe": version,
            "branch": "main",
            "remote": "https://github.com/example/harmonic-analyzer",
            "commit_utc": "2026-12-14T00:00:00Z",
            "subject": "test",
            "tag": version,
            "tree_clean": True,
            "dirty_files": [],
        },
    )
    monkeypatch.setattr(cut_release, "_git", lambda *_args, **_kwargs: "tester")
    monkeypatch.setattr(cut_release.platform, "platform", lambda: "offline-test")

    prov = cut_release.write_provenance(good_stage, "v57", "35.0.0", {"nc": staged})
    written_prov = json.loads((good_stage / "PROVENANCE.json").read_text(encoding="utf-8"))
    assert prov == written_prov
    assert written_prov["nc"] == {
        stem: {
            "source_commit": commit_sha,
            "programs": expected_nc,
        }
    }

    facts = {
        "native_documents": 1,
        "sw_revision": "35.0.0",
        "steps": 1,
        "stls": 1,
        "assemblies": 1,
        "pngs": 1,
        "comparisons": {"pairs": 0, "mean_score": None},
        "size_mb": 1.0,
        "nc": staged,
        "provenance": written_prov,
    }
    notes = cut_release.release_notes("v57", facts)
    assert commit_sha in notes
    assert "NC release inventory (1 recipe)" in notes
    for filename in expected_nc:
        assert f"`{filename}`" in notes


def _byte_record(path: Path, out: Path) -> dict:
    content = path.read_bytes()
    return {
        "source": f"cad/out/{path.relative_to(out).as_posix()}",
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def _refuse_release_host_action(*_args, **_kwargs):
    raise AssertionError("release fixture reached a host-action collaborator")


@pytest.fixture
def feature_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> Path:
    """Real registry, scene/member coverage, certified copies, feature gates and ZIP.

    Only producer/native-source identity, host metadata and unrelated content are fake.
    Every declared feature part keeps its real members: their scene mesh keys,
    physical neutral paths and certificate must agree before later gates run.
    All output roots are temporary; subprocesses, publication and render/build
    collaborators refuse, while git/GH fakes permit only metadata reads.
    """
    import export_features
    import export_models
    from _part_configuration_exports import configuration_export_paths
    from test_features_bound import bound_output

    # Install refusals before generating data or allowing bundle() past coverage.
    # platform.platform() may shell out to uname on uncached POSIX hosts.
    monkeypatch.setattr(cut_release.platform, "platform", lambda: "offline fixture platform")
    for name in ("run", "Popen"):
        monkeypatch.setattr(subprocess, name, _refuse_release_host_action)
    for name in ("publish", "render_diff", "extract_release_pdfs", "_start_release_log"):
        monkeypatch.setattr(cut_release, name, _refuse_release_host_action)
    monkeypatch.setattr(export_models, "run_build", _refuse_release_host_action)
    monkeypatch.setattr(
        trim_renders, "regenerate_readme_images", _refuse_release_host_action,
    )

    def git_metadata(*args, **_kwargs):
        # There are no drawing notes/artwork in this fixture, but the real
        # artwork stage still asks for the tracked DXF inventory.
        if args == ("ls-files", "--", ":(icase)*.dxf"):
            return ""
        assert args in (
            ("config", "--get", "remote.origin.url"),
            ("config", "--get", "user.name"),
            ("config", "--get", "user.email"),
        ), f"unexpected git operation: {args!r}"
        return "https://github.com/example/offline-fixture.git"

    def published_releases(*args):
        assert args == (
            "api", "repos/example/offline-fixture/releases?per_page=100&page=1",
        ), f"unexpected GitHub operation: {args!r}"
        return "[]"

    monkeypatch.setattr(cut_release, "_git", git_metadata)
    monkeypatch.setattr(cut_release, "_gh", published_releases)
    monkeypatch.setattr(export_features._config, "release_revision", lambda: "v38")
    out = bound_output(tmp_path)
    for name in ("STEP", "STL", "PNG", "SLDPRT", "SLDASM", "GLTF", "BOXES", "FEATURES"):
        monkeypatch.setattr(export_models, f"OUT_{name}", out / name.lower())
    parts = list(export_features.SUPPORTED_PARTS)
    components = []
    for stem in parts:
        dashed = stem.replace("_", "-")
        members = configuration_export_paths(stem, out)
        entries = [
            (configuration, paths["stl"].stem)
            for configuration, paths in members.items()
        ] or [("Default", dashed)]
        components.extend(
            {"part": dashed, "cfg": configuration, "mesh": mesh}
            for configuration, mesh in entries
        )
        for paths in members.values():
            # The bare member STEP already carries the real feature labels.
            step = paths["step"]
            if not step.exists():
                step.write_bytes((out / "step" / f"{dashed}.STEP").read_bytes())

    scene = out / "boxes" / f"{cut_release.TOP_ASSEMBLY}.json"
    scene.parent.mkdir()
    scene.write_text(json.dumps({"unit": "mm", "components": components}), encoding="utf-8")
    assemblies = [cut_release.TOP_ASSEMBLY]
    scene_meshes = export_models.all_scene_part_meshes(set(assemblies))
    inventory = export_models._release_inventory(parts, assemblies, scene_meshes, set(assemblies))
    for relative, path in inventory.items():
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".png":
            Image.new("RGB", (2, 2), "blue").save(path)
        elif path.suffix == ".STL":
            path.write_text(
                "solid fixture\nfacet normal 0 0 1\nouter loop\n"
                "vertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\n"
                "endloop\nendfacet\nendsolid fixture\n", encoding="ascii",
            )
        else:
            path.write_bytes(f"offline fixture:{relative}".encode())
    # The full-export certificate binds these exact bytes, independently of the
    # scoped feature manifests. Do not replace either production coverage guard.
    certificate_path = out / "reports" / "release-neutral.json"
    certificate_path.parent.mkdir()
    certificate = {
        "schema": export_models.NEUTRAL_SCHEMA,
        "exporter": hashlib.md5(b"offline exporter identity").hexdigest(),
        "sources": {},
        "files": {relative: _byte_record(path, out) for relative, path in inventory.items()},
        "part_configurations": export_models._release_member_inventory(parts),
    }
    certificate_path.write_text(json.dumps(certificate), encoding="utf-8")
    prepared = out / "release" / "native"
    native = prepared / "solidworks"
    drawings = prepared / "slddrw"
    native.mkdir(parents=True)
    drawings.mkdir()
    (native / "fixture.SLDPRT").write_bytes(b"prepared native fixture")
    package = {
        "schema": cut_release.NATIVE_PACKAGE_SCHEMA,
        "cad_revision": "v38",
        "out_dir": prepared.relative_to(tmp_path).as_posix(),
        "native_dir": native.relative_to(tmp_path).as_posix(),
        "drawing_dir": drawings.relative_to(tmp_path).as_posix(),
        "native_files": len(list(native.iterdir())),
        "drawing_files": len(list(drawings.iterdir())),
        "documents": len(list(native.iterdir())),
        "drawings": {},
        "solidworks_revision": "offline fixture",
    }
    monkeypatch.setattr(export_models, "REPO", tmp_path)
    monkeypatch.setattr(export_models, "NEUTRAL_MANIFEST", certificate_path)
    monkeypatch.setattr(export_models, "_exporter_digest", lambda: certificate["exporter"])
    monkeypatch.setattr(export_models, "part_stems", lambda: parts)
    monkeypatch.setattr(export_models, "ASSEMBLY_ORDER", tuple(assemblies))
    monkeypatch.setattr(export_models, "_release_sources", lambda *_args: {})
    monkeypatch.setattr(cut_release, "CAD_ROOT", out.parent)
    monkeypatch.setattr(cut_release, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(cut_release, "RELEASE_DIR", out / "release")
    monkeypatch.setattr(cut_release, "SCENE_JSON", scene)
    monkeypatch.setattr(cut_release, "OUT_SLDASM", out / "sldasm")
    monkeypatch.setattr(cut_release, "LOGS_DIR", out / "logs")
    monkeypatch.setattr(cut_release, "COMPARISONS_DIR", tmp_path / "comparisons")
    monkeypatch.setattr(cut_release, "RELEASE_VERSION_FILE", tmp_path / "release.yaml")
    monkeypatch.setattr(cut_release, "NATIVE_PACKAGE_DIR", prepared)
    monkeypatch.setattr(cut_release, "NATIVE_PACKAGE_FILE", prepared / "native-package.json")
    monkeypatch.setattr(cut_release, "DRAWING_OUTPUTS", {})
    monkeypatch.setattr(cut_release, "drawing_note_texts", set)
    monkeypatch.setattr(cut_release, "load_native_package", lambda _version: package)
    monkeypatch.setattr(cut_release, "stage_comparisons", lambda _stage: {})
    monkeypatch.setattr(cut_release, "stage_readout_procedure", lambda *_args: [])
    # The fixture ships no traveler PDF or NC program, so it enrols none.
    monkeypatch.setattr(cut_release, "TRAVELER_STEMS", ())
    monkeypatch.setattr(cut_release._cam_programs, "CAM_STEMS", ())
    monkeypatch.setattr(
        cut_release, "_git_provenance",
        lambda _version: {"commit_short": "offline", "tree_clean": True},
    )
    return out


def test_feature_release_refuses_host_action_collaborators(feature_release: Path) -> None:
    """Prove the tripwires refuse without starting a process or publication."""
    import export_models
    assert cut_release._git("ls-files", "--", ":(icase)*.dxf") == ""

    calls = (
        lambda: subprocess.run(["git", "tag", "fixture-must-not-exist"]),
        lambda: subprocess.Popen(["gh", "release", "create", "fixture-must-not-exist"]),
        lambda: cut_release.publish("v38", feature_release / "unused.zip", {}, False),
        lambda: cut_release.render_diff(feature_release, "v37"),
        lambda: export_models.run_build(None),
        lambda: cut_release.extract_release_pdfs({}, feature_release / "unused"),
        lambda: trim_renders.regenerate_readme_images(feature_release),
    )
    for call in calls:
        with pytest.raises(AssertionError, match="host-action collaborator"):
            call()
    with pytest.raises(AssertionError, match="unexpected git operation"):
        cut_release._git("tag", "fixture-must-not-exist")
    with pytest.raises(AssertionError, match="unexpected GitHub operation"):
        cut_release._gh("release", "create", "fixture-must-not-exist")
    assert not (feature_release / "release" / "harmonic-analyzer-v38").exists()


def test_release_zip_keeps_exact_adjacent_feature_bundles(feature_release: Path) -> None:
    import export_features

    out = feature_release
    before_certificate = (out / "reports" / "release-neutral.json").read_bytes()
    expected = {
        path.relative_to(out).as_posix(): path.read_bytes()
        for path in (out / "features").rglob("*") if path.is_file()
    }

    zip_path, facts = cut_release.bundle("v38")

    with zipfile.ZipFile(zip_path) as archive:
        bundled = {
            info.filename: archive.read(info)
            for info in archive.infolist()
            if info.filename.startswith("features/") and not info.is_dir()
        }
        assert bundled == expected
        sums = {
            name: digest
            for digest, name in (
                line.split("  ", 1)
                for line in archive.read("SHA256SUMS.txt").decode().splitlines()
            )
        }
        for relative, content in expected.items():
            assert sums[relative] == hashlib.sha256(content).hexdigest()
            if relative.endswith("/features.toml"):
                manifest = tomllib.loads(content.decode("utf-8"))
                directory = Path(relative).parent.as_posix()
                # The bundle carries its manifest STEP plus one STEP per
                # configuration the part declares (export_features) and one
                # per member whose own requirements it declares.
                configurations = {
                    f"{directory}/{Path(manifest['step']).stem}-{name}.STEP"
                    for name in export_features.step_configurations(Path(directory).name)
                }
                members = {
                    f"{directory}/{entry['step']}" for entry in manifest.get("member_steps", {}).values()
                }
                steps = {f"{directory}/{manifest['step']}", *configurations, *members}
                # Each STEP ships with its face inventory, so declarations bind offline.
                inventories = {f"{Path(step).parent.as_posix()}/{Path(step).stem}.faces.json" for step in steps}
                assert {name for name in expected if name.startswith(f"{directory}/")} == {
                    relative, *steps, *inventories,
                }
                adjacent = archive.read(f"{directory}/{manifest['step']}")
                full = archive.read(f"step/{manifest['step']}")
                # Full export consumes the validated producer's exact raw STEP.
                assert full == adjacent == (out / "step" / manifest["step"]).read_bytes()
                digest = hashlib.sha256(adjacent).hexdigest()
                assert digest == manifest["step_sha256"] == sums[f"step/{manifest['step']}"]
                assert digest == sums[f"{directory}/{manifest['step']}"]
                # check:features_bound refuses any other revision as stale.
                assert manifest["drawing"]["revision"] == export_features._config.release_revision()
        certificate = json.loads(before_certificate)
        for members in certificate["part_configurations"].values():
            for paths in members.values():
                for relative in paths.values():
                    content = (out / relative).read_bytes()
                    assert archive.read(relative) == content
                    assert sums[relative] == hashlib.sha256(content).hexdigest()
    assert set(facts["features"]) == set(expected)
    drawing_asset = Path(facts["drawing_diff"]["asset_path"])
    assert drawing_asset == zip_path.with_name("harmonic-analyzer-v38-drawing-diff.zip")
    with zipfile.ZipFile(drawing_asset) as archive:
        assert {"index.html", "summary.json"} <= set(archive.namelist())
    with zipfile.ZipFile(zip_path) as archive:
        assert not any("drawing-diff" in name for name in archive.namelist())
        assert not any(
            "drawing-diff" in line
            for line in archive.read("SHA256SUMS.txt").decode().splitlines()
        )
    assert (out / "reports" / "release-neutral.json").read_bytes() == before_certificate


def test_release_stages_baseline_but_never_seals_divergent_feature_producers(
    feature_release: Path,
) -> None:
    from features_bound import FeaturesBoundError
    from test_features_bound import _add_full_face

    out = feature_release
    full_step = _add_full_face(out, "ch_rocker_arm", "HAF_F9999")
    certificate_path = out / "reports" / "release-neutral.json"
    certificate = json.loads(certificate_path.read_bytes())
    certificate["files"]["step/ch-rocker-arm.STEP"] = _byte_record(full_step, out)
    certificate_path.write_text(json.dumps(certificate), encoding="utf-8")

    with pytest.raises(FeaturesBoundError):
        cut_release.bundle("v38")

    stage = out / "release" / "harmonic-analyzer-v38"
    assert (stage / "step" / full_step.name).read_bytes() == full_step.read_bytes()
    assert not (stage / "features").exists()
    assert not stage.with_suffix(".zip").exists()


@pytest.fixture
def prepared_readme_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, Path, Path]:
    """Real local picture staging; only CAD building and external publication are isolated."""
    release_dir = tmp_path / "release"
    release_root = release_dir / "harmonic-analyzer-v22"
    png = release_root / "png"
    for name in trim_renders.README_RENDERS:
        source = png / name / f"{name}_isometric.png"
        source.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGB", (80, 80), "white")
        ImageDraw.Draw(image).rectangle((30, 30, 49, 49), fill="black")
        image.save(source)
    for name in trim_renders.README_DRAWINGS:
        Image.new("RGB", (72, 36), (12, 34, 56)).save(png / f"{name}_drawing.png")
    for pdf_name, index in trim_renders.README_PDF_SHEETS.values():
        writer = PdfWriter()
        colors = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)]
        if pdf_name.startswith("travelers/"):
            colors = [(1, 1, 1)] * index + [(1, 0, 1)]
        for rgb in colors:
            page = writer.add_blank_page(width=72, height=36)
            content = DecodedStreamObject()
            content.set_data(f"{' '.join(map(str, rgb))} rg 0 0 72 36 re f".encode())
            page.replace_contents(content)
        source = release_root / pdf_name
        source.parent.mkdir(exist_ok=True)
        with source.open("wb") as target:
            writer.write(target)
    gltf = release_root / "gltf"
    gltf.mkdir()
    (gltf / "ha-harmonic-analyzer.glb").write_bytes(b"external renderer input")

    # The expensive graphics collaborator is isolated, but cropping, PDFium,
    # byte-for-byte drawings, image installation, and YAML replacement are real.
    def render_pose(_source: Path, target: Path, **_kwargs: object) -> None:
        Image.new("RGB", (20, 30), "blue").save(target)

    monkeypatch.setattr(trim_renders, "render_display_pose", render_pose)
    images = tmp_path / "tracked-images"
    images.mkdir()
    for name in trim_renders.README_IMAGE_NAMES:
        (images / name).write_bytes(b"previous release image")
    revision = tmp_path / "release.yaml"
    revision.write_bytes(b"next_revision: v22\n")
    native = tmp_path / "native"
    native.mkdir()
    (native / "ha-harmonic-analyzer.SLDASM").write_bytes(b"preflight input")
    scene = tmp_path / "scene.json"
    scene.write_text('{"unit":"mm"}', encoding="utf-8")
    zip_path = release_root.with_suffix(".zip")
    zip_path.write_bytes(b"prepared bundle")
    drawing_asset = zip_path.with_name("harmonic-analyzer-v22-drawing-diff.zip")
    drawing_facts = {
        "asset_path": str(drawing_asset),
        "prev": "v21",
        "images": [],
        "changed_drawings": [],
        "added_drawings": [],
        "removed_drawings": [],
        "unchanged_drawings": [],
    }
    with zipfile.ZipFile(drawing_asset, "w") as archive:
        archive.writestr("index.html", "<html>No drawing changes</html>")
        archive.writestr("summary.json", json.dumps(drawing_facts))
    facts = {
        "native_documents": 137,
        "sw_revision": "35",
        "parts": 99,
        "steps": 99,
        "stls": 121,
        "assemblies": 8,
        "config_meshes": 22,
        "pngs": 107,
        "comparisons": {"pairs": 3, "mean_score": None},
        "size_mb": 42.0,
        "drawing_diff": drawing_facts,
    }
    monkeypatch.setattr(cut_release, "RELEASE_DIR", release_dir)
    monkeypatch.setattr(cut_release, "RELEASE_VERSION_FILE", revision)
    monkeypatch.setattr(cut_release, "OUT_SLDASM", native)
    monkeypatch.setattr(cut_release, "SCENE_JSON", scene)
    monkeypatch.setattr(cut_release, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(cut_release._config, "release_revision", lambda: "v22")
    monkeypatch.setattr(trim_renders, "DOCS_IMAGES", images)
    monkeypatch.setattr(cut_release, "bundle", lambda *_args: (zip_path, facts))
    monkeypatch.setattr(cut_release, "previous_published_release", lambda *_args: None)
    monkeypatch.setattr(cut_release, "_git", lambda *_args, **_kwargs: "")
    return release_root, images, revision


@pytest.mark.parametrize("publication", ["dry-run", "failed", "successful"])
def test_release_installs_images_and_revision_only_after_successful_publication(
    prepared_readme_release: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    publication: str,
) -> None:
    """Dry runs and gh failures cannot dirty the image/revision follow-up tree."""
    release_root, images, revision = prepared_readme_release
    original_revision = revision.read_bytes()
    warnings: list[str] = []
    monkeypatch.setattr(cut_release._telemetry, "warn", warnings.append)

    def gh(*gh_args: str) -> str:
        assert str(release_root.with_name("harmonic-analyzer-v22-drawing-diff.zip")) in gh_args
        assert publication != "dry-run", "dry run reached external publication"
        assert revision.read_text(encoding="utf-8") == "next_revision: v22\n"
        assert revision.read_bytes() == original_revision
        for name in trim_renders.README_IMAGE_NAMES:
            assert (images / name).read_bytes() == b"previous release image"
        if publication == "failed":
            raise RuntimeError("asset publication failed")
        return "https://github.com/example/repo/releases/tag/v22"

    monkeypatch.setattr(cut_release, "_gh", gh)
    args = ["cut_release.py", "v22"]
    if publication == "dry-run":
        args.append("--no-publish")
    monkeypatch.setattr(sys, "argv", args)
    if publication == "failed":
        with pytest.raises(RuntimeError, match="asset publication failed"):
            cut_release.main()
    else:
        assert cut_release.main() == 0

    if publication == "successful":
        follow_up = next(
            message for message in warnings if "POST-RELEASE PR REQUIRED" in message
        )
        assert str(revision) in follow_up
        assert revision.read_text(encoding="utf-8") == "next_revision: v23\n"
        assert (images / "dt-pinion-arbor-drawing.png").read_bytes() == (
            release_root / "png" / "dt-pinion-arbor_drawing.png"
        ).read_bytes()
        with Image.open(images / "fr-frame.png") as image:
            assert image.size == (68, 68)
        with Image.open(images / "dt-drive-train-assembly-sheet-4.png") as image:
            assert image.convert("RGB").getpixel((150, 75)) == (255, 255, 0)
        with Image.open(images / "fr-frame-assembly-sheet-3.png") as image:
            assert image.convert("RGB").getpixel((150, 75)) == (0, 0, 255)
        for stem in ("dt-vn-post-mount-screw", "dt-cone-gear"):
            with Image.open(images / f"{stem}-traveler.png") as image:
                assert image.convert("RGB").getpixel((150, 75)) == (255, 0, 255)
    else:
        assert revision.read_text(encoding="utf-8") == "next_revision: v22\n"
        assert revision.read_bytes() == original_revision
        for name in trim_renders.README_IMAGE_NAMES:
            assert (images / name).read_bytes() == b"previous release image"
    assert not tuple(release_root.parent.glob(".v22-readme-images-*"))
    assert not tuple(revision.parent.glob(".release.yaml.*.tmp"))


def test_release_diffs_against_previous_published_release_not_local_tag(
    prepared_readme_release: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A local tag whose release is still a draft (v52 before v53) has no
    anonymously downloadable bundle, so both diffs take the published baseline."""
    baseline = {"tag_name": "v20", "draft": False}
    lookups: list[tuple[object, ...]] = []
    bundled: list[tuple[object, ...]] = []
    bundle = cut_release.bundle

    def published(*args: object) -> dict[str, object]:
        lookups.append(args)
        return baseline

    def capture(*args: object) -> object:
        bundled.append(args)
        return bundle(*args)

    monkeypatch.setattr(cut_release, "previous_published_release", published)
    monkeypatch.setattr(cut_release, "bundle", capture)
    monkeypatch.setattr(sys, "argv", ["cut_release.py", "v22", "--no-publish"])

    assert cut_release.main() == 0

    assert lookups == [("v22", "pedropaulovc/harmonic-analyzer", cut_release._gh)]
    assert bundled == [("v22", baseline)]


def test_missing_readme_artifact_fails_before_tag_or_publish(
    prepared_readme_release: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release_root, images, revision = prepared_readme_release
    (release_root / "png" / "fr-frame" / "fr-frame_isometric.png").unlink()

    def git(*args: str, **_kwargs: object) -> str:
        if args[:2] == ("tag", "-a") or args[0] == "push":
            pytest.fail("missing README artifact reached tag/push")
        return ""

    monkeypatch.setattr(cut_release, "_git", git)
    monkeypatch.setattr(
        cut_release, "_gh", lambda *_args: pytest.fail("missing artifact reached publication")
    )
    monkeypatch.setattr(sys, "argv", ["cut_release.py", "v22"])

    with pytest.raises(FileNotFoundError, match="fr-frame_isometric.png"):
        cut_release.main()

    assert revision.read_text(encoding="utf-8") == "next_revision: v22\n"
    for name in trim_renders.README_IMAGE_NAMES:
        assert (images / name).read_bytes() == b"previous release image"


def test_postpublish_image_install_failure_preserves_revision_and_identifies_recovery(
    prepared_readme_release: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, images, revision = prepared_readme_release
    url = "https://github.com/example/repo/releases/tag/v22"
    monkeypatch.setattr(cut_release, "_gh", lambda *_args: url)
    replace = os.replace

    def refuse_image_install(source: Path, destination: Path) -> None:
        if Path(destination).parent == images:
            raise PermissionError("image destination is read-only")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", refuse_image_install)
    monkeypatch.setattr(sys, "argv", ["cut_release.py", "v22"])

    with pytest.raises(RuntimeError) as failure:
        cut_release.main()

    message = str(failure.value)
    assert url in message
    assert (
        "uv run --frozen python cad/scripts/trim_renders.py "
        "--release-root cad/out/release/harmonic-analyzer-v22"
    ) in message
    assert "next_revision: v23" in message
    assert revision.read_text(encoding="utf-8") == "next_revision: v22\n"
    for name in trim_renders.README_IMAGE_NAMES:
        assert (images / name).read_bytes() == b"previous release image"
    assert not tuple(revision.parent.glob(".release.yaml.*.tmp"))
    assert str(revision) in message


def test_postpublish_partial_revision_install_names_all_recovery_paths(
    prepared_readme_release: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _images, revision = prepared_readme_release
    url = "https://github.com/example/repo/releases/tag/v22"
    monkeypatch.setattr(cut_release, "_gh", lambda *_args: url)
    replace = os.replace

    def refuse_revision(source: Path, destination: Path) -> None:
        if Path(destination) == revision:
            raise PermissionError("release.yaml is read-only")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", refuse_revision)
    monkeypatch.setattr(sys, "argv", ["cut_release.py", "v22"])
    with pytest.raises(RuntimeError) as failure:
        cut_release.main()

    message = str(failure.value)
    assert url in message
    assert "partial revision install" in message
    assert "next_revision: v23" in message
    assert str(revision) in message
    assert not tuple(revision.parent.glob(".release.yaml.*.tmp"))
    assert revision.read_bytes() == b"next_revision: v22\n"


def test_baseline_lookup_failure_blocks_bundle_before_publication(
    prepared_readme_release: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed release-API read is never an empty (first-release) baseline."""
    _release_root, _images, revision = prepared_readme_release
    failure = RuntimeError("baseline lookup refused by fixture")

    def unavailable(*_args: object) -> None:
        raise failure

    monkeypatch.setattr(cut_release, "previous_published_release", unavailable)
    monkeypatch.setattr(cut_release, "bundle", _refuse_release_host_action)
    monkeypatch.setattr(cut_release, "_gh", _refuse_release_host_action)
    monkeypatch.setattr(sys, "argv", ["cut_release.py", "v22"])

    with pytest.raises(RuntimeError) as caught:
        cut_release.main()

    assert caught.value is failure
    assert revision.read_text(encoding="utf-8") == "next_revision: v22\n"


def test_missing_drawing_asset_blocks_tag_and_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> None:
        pytest.fail("missing drawing ZIP reached git/gh publication")

    monkeypatch.setattr(cut_release, "_git", forbidden)
    monkeypatch.setattr(cut_release, "_gh", forbidden)
    facts = {"drawing_diff": {"asset_path": str(tmp_path / "missing-drawing-diff.zip")}}
    with pytest.raises(RuntimeError, match="required drawing-diff asset is missing"):
        cut_release.publish("v44", tmp_path / "cad.zip", facts, False)


def test_dry_run_reports_drawing_zip(
    prepared_readme_release: tuple[Path, Path, Path],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, _images, _revision = prepared_readme_release
    zip_path, facts = cut_release.bundle("v22")
    # Record the progress lines directly: whether a DEBUG record reaches caplog
    # depends on handlers an earlier test's _telemetry.configure() installed.
    said: list[str] = []
    monkeypatch.setattr(cut_release, "log", said.append)
    cut_release.report_no_publish("v22", zip_path, facts)
    output = capsys.readouterr().out
    asset = root.with_name("harmonic-analyzer-v22-drawing-diff.zip")
    assert f"    asset: {asset}" in said
    assert "/releases/download/v22/harmonic-analyzer-v22-drawing-diff.zip" in output


def test_published_logs_snapshot_includes_tag_and_push(
    prepared_readme_release: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, _images, _revision = prepared_readme_release
    zip_path, facts = cut_release.bundle("v22")
    logs = root.parent / "task-logs"
    logs.mkdir()
    (logs / "task.log").write_text("task complete\n", encoding="utf-8")
    release_log = root.parent / "release.log"
    release_log.write_text("staging complete\n", encoding="utf-8")
    monkeypatch.setattr(cut_release, "LOGS_DIR", logs)

    def git(*args: str, **_kwargs: object) -> str:
        if args[0] in ("tag", "push"):
            with release_log.open("a", encoding="utf-8") as target:
                target.write(f"{args[0]} complete\n")
        return ""

    def gh(*args: str) -> str:
        asset = root.parent / "harmonic-analyzer-v22-logs.zip"
        assert str(asset) in args
        with zipfile.ZipFile(asset) as archive:
            lines = archive.read("release.log").decode("utf-8").splitlines()
        assert lines == ["staging complete", "tag complete", "push complete"]
        return "https://github.com/example/repo/releases/tag/v22"

    monkeypatch.setattr(cut_release, "_git", git)
    monkeypatch.setattr(cut_release, "_gh", gh)
    cut_release.publish("v22", zip_path, facts, False, release_log)


@pytest.mark.parametrize("verbosity", ["warning", "debug"])
@pytest.mark.parametrize("configure_first", [True, False])
def test_start_release_log_captures_progress_without_duplication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    verbosity: str,
    configure_first: bool,
) -> None:
    """#721: _start_release_log must capture DEBUG/INFO release progress even
    under the default warning console verbosity, without duplicating lines when
    HARMONIC_VERBOSITY=debug, regardless of whether telemetry configures before
    or after _start_release_log, and flush before _logs_asset zips the file."""
    monkeypatch.setattr(cut_release, "RELEASE_DIR", tmp_path)
    monkeypatch.setattr(cut_release, "LOGS_DIR", tmp_path / "task-logs")
    (tmp_path / "task-logs").mkdir()
    (tmp_path / "task-logs" / "part.log").write_text("part built\n", encoding="utf-8")
    try:
        with monkeypatch.context() as mp:
            mp.setenv("HARMONIC_VERBOSITY", verbosity)
            if configure_first:
                cut_release._telemetry.configure(force=True)
            else:
                mp.setattr(cut_release._telemetry, "_configured", False)

            log_path, restore = cut_release._start_release_log("v32")
            try:
                if not configure_first:
                    cut_release._telemetry.configure(force=True)
                cut_release._telemetry.info("cutting release v32")
                cut_release.log("tagging v32 at HEAD")
                cut_release._telemetry.warn("non-fatal release warning")
                archive_path = cut_release._logs_asset("v32", log_path)
            finally:
                restore()
    finally:
        cut_release._telemetry.configure(force=True)

    assert archive_path is not None
    with zipfile.ZipFile(archive_path) as archive:
        archived = archive.read(log_path.name).decode("utf-8")
    assert archived.count("cutting release v32") == 1
    assert archived.count("tagging v32 at HEAD") == 1
    assert archived.count("non-fatal release warning") == 1

    console_err = capsys.readouterr().err
    assert "non-fatal release warning" in console_err
    if verbosity == "warning":
        assert "cutting release v32" not in console_err
        assert "tagging v32 at HEAD" not in console_err
    else:
        assert console_err.count("cutting release v32") == 1
        assert console_err.count("tagging v32 at HEAD") == 1

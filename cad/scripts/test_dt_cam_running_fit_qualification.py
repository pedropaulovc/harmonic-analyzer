"""SolidWorks-free contracts for the MHA-DT-12 / MHA-CH-03 cam running-fit
qualification hold (#4538)."""

from __future__ import annotations

import ast
import math
from pathlib import Path

import ch_channel_assembly_steps
import ch_connecting_rod_spec
import draw_dt_drive_train_assembly
import dt_cam_running_fit_qualification as qual
import dt_cylinder_gear_spec
import dt_drive_train_steps
import ha_assembly_package as package
from _buildgraph import SCRIPTS_DIR, module_deps_of


def test_limits_are_derived_from_cad_specs() -> None:
    """Printed inch and mm limits derive from dt_cylinder_gear_spec and
    ch_connecting_rod_spec with no literal numeric limits in the module."""
    expected_cam_mm = (
        dt_cylinder_gear_spec.CAM_DIA + dt_cylinder_gear_spec.CAM_DIA_BAND[1],
        dt_cylinder_gear_spec.CAM_DIA + dt_cylinder_gear_spec.CAM_DIA_BAND[0],
    )
    expected_bore_mm = (
        ch_connecting_rod_spec.RING_BORE_DIA + ch_connecting_rod_spec.RING_BORE_DIA_BAND[1],
        ch_connecting_rod_spec.RING_BORE_DIA + ch_connecting_rod_spec.RING_BORE_DIA_BAND[0],
    )
    expected_clear_mm = ch_connecting_rod_spec.STRAP_DIAMETRAL_CLEARANCE

    for got, want in zip(qual.CAM_OD_LIMITS_MM, expected_cam_mm, strict=True):
        assert math.isclose(got, want, rel_tol=0.0, abs_tol=1e-9)
    for got, want in zip(qual.FOLLOWER_BORE_LIMITS_MM, expected_bore_mm, strict=True):
        assert math.isclose(got, want, rel_tol=0.0, abs_tol=1e-9)
    for got, want in zip(qual.DIAMETRAL_CLEARANCE_MM, expected_clear_mm, strict=True):
        assert math.isclose(got, want, rel_tol=0.0, abs_tol=1e-9)

    assert qual.CAM_OD_IN_TEXT == "1.203\u20131.205 in"
    assert qual.CAM_OD_MM_TEXT == "30.5562\u201330.6070 mm"
    assert qual.FOLLOWER_BORE_IN_TEXT == "1.213\u20131.218 in"
    assert qual.FOLLOWER_BORE_MM_TEXT == "30.8102\u201330.9372 mm"
    assert qual.DIAMETRAL_CLEARANCE_IN_TEXT == "0.008\u20130.015 in"
    assert qual.DIAMETRAL_CLEARANCE_MM_TEXT == "0.2032\u20130.3810 mm"

    # Guard against drift: none of the printed limit strings or floats appear
    # as literals in dt_cam_running_fit_qualification.py.
    source = Path(qual.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    literals = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, float))
    ]
    for forbidden in ("1.203", "1.205", "1.213", "1.218", "0.008", "0.015", "0.2032", "0.3810"):
        assert not any(
            isinstance(value, str) and forbidden in value for value in literals
        ), forbidden
    for forbidden_float in (30.5562, 30.607, 30.8102, 30.9372, 0.2032, 0.381):
        assert not any(
            isinstance(value, float) and math.isclose(value, forbidden_float, abs_tol=1e-6)
            for value in literals
        ), forbidden_float


def test_assembly_route_step_references_follow_registries() -> None:
    assert qual.CYLINDER_STACK_REF == dt_drive_train_steps.step_ref("cylinder-stack-accepted")
    assert qual.CYLINDER_ROD_SEAT_REF == (
        f"{qual.DRIVE_TRAIN_NUMBER} STEP {draw_dt_drive_train_assembly.CHANNEL_RODS_SET_AT}"
    )
    assert qual.ARMS_FOLLOW_RODS_REF == ch_channel_assembly_steps.step_ref("arms-follow-rods")
    assert qual.CYLINDER_ROD_SEAT_REF == "MHA-DT-00 STEP 8D"


def test_assembly_package_renders_qualification_section_with_reconciled_tools() -> None:
    assert qual.__name__ in package.SHEET_SECTIONS
    assert package.unlisted() == ()

    section = "\n".join(package.sheet_section_lines(qual.__name__))
    doc = package.markdown()
    assert f"## {qual.TITLE}" in doc
    assert section in doc

    for snippet in (
        "1.203\u20131.205",
        "1.213\u20131.218",
        "0.008\u20130.015",
        "30.5562\u201330.6070",
        "30.8102\u201330.9372",
        "0.2032\u20130.3810",
        qual.CYLINDER_ROD_SEAT_REF,
        qual.ARMS_FOLLOW_RODS_REF,
        "MHA-DT-12",
        "MHA-CH-03",
        "MHA-DT-00",
        "MHA-CH-00",
    ):
        assert snippet in section, snippet

    # Shop-facing ASSEMBLY.md prints no repo script paths, owner hand-offs, or
    # internal audit vocabulary.
    upper_section = section.upper()
    for internal in (".PY", "OWNER", "AUDIT"):
        assert internal not in upper_section, internal

    named = {
        use.tool.name
        for use in package.tool_uses()
        if qual.DRAWING_NUMBER in use.drawings
    }
    assert {
        "Telescoping bore gauges, 5/16-2-1/8 in",
        "Outside micrometers, 0-3 in",
        "Dial test indicator on a magnetic base",
        "Dial indicators on magnetic bases, three at once",
        "Machine oil (ISO VG 32 and light)",
    } <= named

    # Shop metrology ranges cover both measured diameters.
    mic_lo, mic_hi = package.shop_record("shop:gauges.micrometers")["range_mm"]
    bore_lo, bore_hi = package.shop_record(
        "shop:gauges.telescoping-gauges-starrett-s579gz"
    )["range_mm"]
    assert mic_lo <= qual.CAM_OD_LIMITS_MM[0] < qual.CAM_OD_LIMITS_MM[1] <= mic_hi
    assert mic_lo <= qual.FOLLOWER_BORE_LIMITS_MM[0] < qual.FOLLOWER_BORE_LIMITS_MM[1] <= mic_hi
    assert bore_lo <= qual.FOLLOWER_BORE_LIMITS_MM[0] < qual.FOLLOWER_BORE_LIMITS_MM[1] <= bore_hi


def test_qualification_module_stays_outside_every_solidworks_com_leaf() -> None:
    """No build_*.py or draw_*.py imports dt_cam_running_fit_qualification,
    so edits to the qualification hold never re-key a SolidWorks leaf."""
    target = Path(qual.__file__).resolve()
    com_scripts = sorted(
        (*SCRIPTS_DIR.glob("build_*.py"), *SCRIPTS_DIR.glob("draw_*.py"))
    )
    assert com_scripts
    offenders = [
        script.name
        for script in com_scripts
        if target in {Path(dep).resolve() for dep in module_deps_of(script)}
    ]
    assert offenders == []


def test_doc_matches_derived_limits_and_cross_references_module() -> None:
    doc_path = SCRIPTS_DIR.parent / "docs" / "cam-running-fit-qualification.md"
    text = doc_path.read_text(encoding="utf-8")
    for snippet in (
        "ASSEMBLY.md",
        "dt_cam_running_fit_qualification.py",
        qual.QUALIFICATION_SECTION,
        qual.CAM_OD_IN_TEXT,
        qual.CAM_OD_MM_TEXT,
        qual.FOLLOWER_BORE_IN_TEXT,
        qual.FOLLOWER_BORE_MM_TEXT,
        qual.DIAMETRAL_CLEARANCE_IN_TEXT,
        qual.DIAMETRAL_CLEARANCE_MM_TEXT,
        qual.CYLINDER_ROD_SEAT_REF,
        qual.ARMS_FOLLOW_RODS_KEY,
        "error_budget.py",
        "tolerance audit",
    ):
        assert snippet in text, snippet

"""Offline contracts for the transgear front nut (MHA-PD-29) and its drawing."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest
import yaml

import _config
import build_pd_transgear_front_nut as part
import draw_pd_transgear_front_nut as drawing
import pd_transgear_front_nut_spec as spec
import pd_transgear_pin_spec as pin
import pd_transgear_thrust_washer_spec as washer
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DrawingLayout
from _inch_wall_limits import WALL_FLOOR_MM
from _paths import CAD_ROOT
from _surface_finish import MACHINED_UM

MM_PER_IN = 25.4


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-transgear-front-nut.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-front-nut.pdf")
    assert drawing.PNG.as_posix().endswith("/png/pd-transgear-front-nut_drawing.png")
    row = DRAWINGS_BY_NAME["pd_transgear_front_nut"]
    assert row.script == Path(drawing.__file__).resolve()
    assert row.layout is DrawingLayout.LANDSCAPE
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_every_marked_dimension_has_one_view() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.END_KEEP) | set(drawing.PROFILE_KEEP) == marked
    assert not set(drawing.END_KEEP) & set(drawing.PROFILE_KEEP)
    assert spec.REFERENCE_DIMENSIONS == frozenset()


def test_the_hidden_reference_sketches_carry_printed_dimensions() -> None:
    """The Hole Wizard's placement sketches print nothing: the spanner circle
    and the set screw's station ride hidden reference sketches named as the
    spec marks them."""
    assert set(part.REFERENCE_SKETCHES) <= set(spec.DRAWING_DIMENSIONS)
    assert spec.DRAWING_DIMENSIONS["SpannerHoles"] == {"SpannerCircle"}
    assert spec.DRAWING_DIMENSIONS["SetScrewTap"] == {"SetScrewStation"}


def test_no_dimension_carries_a_model_band() -> None:
    """Every printed size takes its title-block row."""
    assert model_toleranced_dimensions(part) == {}


def test_volume_budget_matches_the_turned_profile() -> None:
    r = spec.OD / 2.0
    bevel = math.pi * spec.BEVEL_AXIAL * spec.BEVEL_RADIAL * (r - spec.BEVEL_RADIAL / 3.0)
    assert part.V_BODY == pytest.approx(math.pi * r * r * spec.LENGTH - bevel)
    assert 0.0 < part.V_SET_SCREW < part.V_SPANNER < part.V_THREAD
    assert part.V_TOTAL > 0.8 * part.V_BODY
    assert spec.FACE_DIA == pytest.approx(spec.OD - 2.0 * spec.BEVEL_RADIAL, abs=1e-6)


def test_the_bevel_is_a_20_degree_cone_printed_by_its_axial_leg() -> None:
    assert spec.BEVEL_ANGLE_DEG == 20.0
    assert spec.BEVEL_AXIAL == pytest.approx(0.04 * MM_PER_IN)
    assert spec.DRAWING_PRECISION_BY_NAME["BevelAngle"] == 0
    assert spec.DRAWING_PRECISION_BY_NAME["BevelAxial"] == 2


def test_the_bevel_angle_is_drawn_exact_and_printed_in_its_own_wedge() -> None:
    """The profile's face edge stands at the spec's angle (the driving angle
    is verified against it), and the sheet's text sits in the wedge between
    the bevel and the O.D. run on past its foot, not in the supplement's."""
    drawn = math.degrees(math.atan2(part.OD_R - part._BEVEL_EDGE_U, spec.BEVEL_AXIAL))
    assert drawn == pytest.approx(spec.BEVEL_ANGLE_DEG, abs=1e-9)
    foot_x = drawing.profile_x(spec.LENGTH - spec.BEVEL_AXIAL)
    x, y = drawing.PROFILE_KEEP["BevelAngle"]
    below_od = math.degrees(math.atan2(drawing._PROFILE_TOP - y, foot_x - x))
    assert 0.0 < below_od < spec.BEVEL_ANGLE_DEG
    assert x < drawing._PROFILE_FRONT_X


def test_holes_are_native_wizard_specs() -> None:
    assert (spec.TAP_SPEC.kind, spec.TAP_SPEC.size, spec.TAP_SPEC.end) == (
        "tapped",
        "#4-40",
        "through_all",
    )
    assert (spec.SPANNER_HOLE_SPEC.kind, spec.SPANNER_HOLE_SPEC.size) == (
        "drilled_fractional",
        "1/16",
    )
    assert spec.SPANNER_HOLE_SPEC.end == "blind"
    assert spec.SET_SCREW_TAP_SPEC.size == "#0-80"
    assert spec.SET_SCREW_TAP_SPEC.end == "through_next"
    assert spec.SPANNER_HOLE_ANGLES_DEG == (0.0, 180.0)
    assert spec.SET_SCREW_AZIMUTH_DEG == 90.0


def test_each_wall_under_the_floor_is_stated_at_its_quoted_value() -> None:
    """Rule 20: each shortfall prints as a plain fact at the value the owner
    exception quotes, which the worst case never falls under, and no lip is
    under .020."""
    texts = {
        "RV-01": (drawing.SPANNER_WALL_TEXT, "TO O.D."),
        "RV-02": (drawing.SPANNER_WALL_TEXT, "TO BEVEL EDGE"),
        "RV-03": (drawing.SPANNER_WALL_TEXT, "TO THREAD"),
        "RV-04": (drawing.SET_SCREW_WALL_TEXT, "TO BEVEL"),
    }
    for exception_id, worst, quoted in spec.MINOR_EXCEPTIONS.values():
        text, where = texts[exception_id]
        value = f"{quoted / MM_PER_IN:.3f}".lstrip("0")
        assert f"WALL {value} MIN {where}" in text
        assert worst >= quoted - 1e-9
        assert quoted >= spec.LIP_MIN - 1e-9
        assert quoted < WALL_FLOOR_MM
    for text in (drawing.SPANNER_WALL_TEXT, drawing.SET_SCREW_CALLOUT_BELOW):
        for banned in ("EXCEPTION", "ACCEPTED", "RULING", "POLICY", "RULE"):
            assert banned not in text


def test_machinist_exceptions_cover_every_minor_wall() -> None:
    row = _config.parts("pd-transgear-front-nut")
    exceptions = {entry["id"]: entry for entry in row["machinist_exceptions"]}
    assert set(exceptions) == {
        exception_id for exception_id, _w, _q in spec.MINOR_EXCEPTIONS.values()
    }
    for exception_id, _worst, quoted in spec.MINOR_EXCEPTIONS.values():
        entry = exceptions[exception_id]
        assert entry["kind"] == "minor"
        assert "delegated ruling 2026-11-30 (Main), #3902, design F, pending the owner" in entry["reason"]
        assert f"{quoted / MM_PER_IN:.3f}".lstrip("0") in entry["where"]


def test_the_spot_is_drilled_at_assembly_not_on_the_sheet() -> None:
    sheet_text = "\n".join(
        (drawing.SPANNER_WALL_TEXT, drawing.SET_SCREW_CALLOUT_BELOW, drawing.DRAWING_NOTES)
    )
    assert "SPOT" not in sheet_text
    assert "3/64" not in sheet_text


def test_the_rear_face_runs_machined_on_the_washer() -> None:
    faces = {control.key: control for control in spec.SURFACE_FINISHES}
    assert set(faces) == {"washer_face"}
    control = faces["washer_face"]
    assert control.roughness_um == MACHINED_UM
    assert (tuple(control.face.normal), control.face.offset_mm) == ((0.0, 0.0, -1.0), 0.0)
    assert re.search(rf"(?<![\w-]){re.escape(washer.NUMBER)}(?![\w-])", control.production_method)


def test_rear_face_symbol_attaches_to_the_profile_right_end() -> None:
    """The profile turns *Top a quarter turn: model +Z runs LEFT, so the rear
    face (z 0) is the right end."""
    assert drawing.PROFILE_ANGLE == pytest.approx(-0.5 * math.pi)
    assert drawing.REAR_FACE_PICK[0] == pytest.approx(drawing.profile_x(0.0))
    radius = abs(drawing.REAR_FACE_PICK[1] - drawing.PROFILE_CENTER[1]) / drawing._S
    assert spec.TAP_DRILL_DIA / 2.0 < radius < spec.OD / 2.0


def test_the_set_screw_pick_lies_on_its_rim_on_the_axis_line() -> None:
    assert drawing.profile_x(spec.SET_SCREW_STATION) > drawing.profile_x(spec.LENGTH)
    assert spec.SET_SCREW_STATION + spec.SET_SCREW_TAP_DRILL_DIA / 2.0 < (
        spec.LENGTH - spec.BEVEL_AXIAL
    )


def test_engagement_and_tip_hold_the_design_f_numbers() -> None:
    assert spec.ENGAGEMENT_D >= spec.ENGAGEMENT_FLOOR_D
    # .171: the MHA-PD-30 washer's .XX thickness band moves the nut on the tail.
    assert spec.ENGAGEMENT_WORST == pytest.approx(0.171 * MM_PER_IN, abs=0.002 * MM_PER_IN)
    assert spec.TIP_PROUD == pytest.approx(0.074 * MM_PER_IN, abs=1e-4)
    assert spec.THREAD == pin.TAIL_THREAD


def test_check_register_names_the_spec_checks() -> None:
    path = CAD_ROOT / "config" / "checks" / "pd-transgear-front-nut-spec.yaml"
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))["checks"]
    source = Path(spec.__file__).read_text(encoding="utf-8")
    assert all(entry["check"] in source for entry in entries)
    assert {"wall", "thread"} <= {entry["kind"] for entry in entries}


def test_sheet_text_stays_short() -> None:
    for text in (drawing.SPANNER_WALL_TEXT, drawing.SET_SCREW_CALLOUT_BELOW):
        lines = text.splitlines()
        assert len(lines) <= 4
        assert all(len(line) <= 70 for line in lines)


def test_registry_row_is_the_turned_brass_mha_pd_29() -> None:
    row = _config.parts(part.PART_NAME)
    assert row["number"] == "MHA-PD-29"
    assert int(row["quantity"]) == 1
    assert "C36000" in row["material_specification"]
    assert row["material"] == part.MATERIAL
    assert row["tolerance_class"] == "machined_block"

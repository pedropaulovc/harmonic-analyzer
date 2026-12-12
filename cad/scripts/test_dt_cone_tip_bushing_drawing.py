"""SolidWorks-free contracts for MHA-DT-38, the cone tip bushing."""

from __future__ import annotations

import math

import pytest

import _config
import cone_tip_cluster as tip
import dt_cone_tip_bushing_spec as spec
from _drawing_registry import DRAWINGS_BY_NAME
from _inch_wall_limits import WALL_TARGET_MM
from _machinist_review_mode import MachinistReviewMode

IN = 25.4


def test_registry_row_is_the_turned_brass_bushing() -> None:
    row = _config.parts(spec.PART_NAME)
    assert row["number"] == "MHA-DT-38"
    assert row["material_specification"] == "C36000 free-machining brass"
    assert row["quantity"] == 1
    assert row["drawing_unit"] == spec.UNIT == "in"
    assert "ream the bore" in row["process"]
    from machinist_exceptions import load_exceptions

    assert load_exceptions(_config.CONFIG_DIR, spec.PART_NAME, "part") == ()


def test_mates_are_named_by_their_registered_numbers() -> None:
    assert _config.parts("dt-cone-tip-gear")["number"] == spec.PIVOT_NUMBER
    assert _config.parts("dt-cone-tip-end-screw")["number"] == spec.END_SCREW_NUMBER


def test_sizes_are_the_tip_cluster_contract() -> None:
    assert spec.OUTER_DIA == pytest.approx(0.228 * IN)
    assert spec.LENGTH == pytest.approx(0.160 * IN)
    # Owner ruling 2026-11-20 (#2469): the shared stem reamer, MHA-DT-37's
    # stem bore; owner direction 2026-11-28: the .0615 reamer.
    assert spec.BORE_DIA == pytest.approx(0.0615 * IN)
    assert spec.BORE_DIA == tip.STEM_BORE_DIA_MM
    assert spec.BORE_DIA_BAND == tip.REAM_H7 == (0.0127, 0.0)


def test_bond_on_the_pivot_clears_at_every_limit() -> None:
    bore = (spec.BORE_DIA, spec.BORE_DIA + max(spec.BORE_DIA_BAND))
    pivot = (
        tip.STEM_DIA_MM + min(tip.PIVOT_DIA_BAND),
        tip.STEM_DIA_MM + max(tip.PIVOT_DIA_BAND),
    )
    least, most = bore[0] - pivot[1], bore[1] - pivot[0]
    assert least > 0.0  # never line to line (#2530)
    assert spec.BOND_CLEARANCE == pytest.approx((least, most))
    assert least / IN == pytest.approx(0.0003)
    assert most / IN == pytest.approx(0.0018)
    assert spec.BOND_CLEARANCE == pytest.approx(tip.SPIGOT_BOND_CLEARANCE_MM)


def test_wall_holds_the_rule_17_target_at_the_worst_case() -> None:
    worst = (spec.OUTER_DIA - 0.005 * IN - (spec.BORE_DIA + 0.0005 * IN)) / 2.0
    assert spec.WALL_WORST == pytest.approx(worst)
    assert spec.WALL_WORST >= WALL_TARGET_MM


def test_bore_callout_names_process_fit_compound_and_mate() -> None:
    # The reamer's size with no band (the reamer is the gauge), then two
    # lines of words (rule 7): MHA-DT-37 prints the pivot's band (D50), so
    # the bond's clearance, derived from both, prints as REF.
    assert spec.BORE_CALLOUT.splitlines() == [
        "REAM THRU",
        "BONDED FIT, LOCTITE 638",
        "ON MHA-DT-37 PIVOT (CLEARANCE .0003-.0018)",
    ]


def test_every_marked_dimension_has_places() -> None:
    assert spec.DRAWING_PRECISION_BY_NAME == {
        "OuterDia": 3,
        "BoreDia": 4,
        "Length": 3,
        "EndChamferSize": 2,
    }


def test_builder_volume_is_the_annulus_less_both_corner_breaks() -> None:
    import build_dt_cone_tip_bushing as build

    ring = math.pi / 4.0 * (spec.OUTER_DIA**2 - spec.BORE_DIA**2) * spec.LENGTH
    assert build.V_RING == pytest.approx(ring)
    # Pappus: each 45 deg triangle of leg c, centroid c/3 inside the O.D.
    c = spec.END_CHAMFER
    one_break = c * c / 2.0 * 2.0 * math.pi * (spec.OUTER_DIA / 2.0 - c / 3.0)
    assert build.V_BUSHING == pytest.approx(ring - 2.0 * one_break)


def test_corner_breaks_leave_a_flat_seat_and_give_the_tip_its_air() -> None:
    """#2697: the .04 x 45 deg break on both O.D. corners prints .XX; at its
    largest each face keeps a flat round the bore, and at its smallest the
    cone tip's air to G19 books it (a square corner stands nearer the bank)."""
    import dataclasses

    import dt_cone_tip_air as air

    assert spec.END_CHAMFER == pytest.approx(0.04 * IN)
    assert spec.END_CHAMFER_MIN == pytest.approx(0.03 * IN)
    assert spec.FACE_FLAT_MIN >= 0.5
    bushing = next(tier for tier in air.TIERS if tier.name == "bushing")
    assert bushing.south_chamfer_mm == spec.END_CHAMFER_MIN
    fixed = air.DRUM_TIERS[0]
    chamfered = air.projection_nominal_mm("bushing", fixed)
    square = dataclasses.replace(bushing, south_chamfer_mm=0.0)
    tiers = tuple(square if tier is bushing else tier for tier in air.TIERS)
    original = air.TIERS
    air.TIERS = tiers
    try:
        assert chamfered > air.projection_nominal_mm("bushing", fixed) + 0.1
    finally:
        air.TIERS = original


def test_sheet_is_registered_and_enforced() -> None:
    import draw_dt_cone_tip_bushing as drawing

    sheet = DRAWINGS_BY_NAME["dt_cone_tip_bushing"]
    assert drawing.SPEC is sheet
    assert sheet.script.is_file()
    assert sheet.source_kind == "part"
    assert sheet.artifact_stem == spec.PART_NAME
    assert drawing.MACHINIST_REVIEW is MachinistReviewMode.ENFORCE
    assert set(drawing.SECTION_KEEP) == set(spec.DRAWING_PRECISION_BY_NAME)


def test_three_place_od_and_length_state_their_function() -> None:
    # Rule 3: a three-place size states the wall it holds or the stack it
    # sets; both specs refuse the .XX band they replace.
    assert spec.OUTER_DIA_CALLOUT == "HOLDS WALL .080 MIN"
    assert spec.LENGTH_CALLOUT.splitlines() == [
        "MHA-DT-37 PIVOT CLEARS",
        "MHA-DT-39 HOLE FLOOR",
    ]


def test_bore_block_stands_clear_of_its_extension_lines() -> None:
    import draw_dt_cone_tip_bushing as drawing

    # Farm run 20261110T001845485Z: the bore's extension lines ran through
    # its callout rows, and the 8:1 section caption repeated the sheet scale.
    _x, y = drawing.SECTION_KEEP["BoreDia"]
    assert (
        y + drawing._BORE_BLOCK_BELOW_KEEP > drawing.SECTION_CENTER[1] + drawing.BORE_R
    )
    assert drawing.SHEET_SCALE == (5.0, 1.0)
    assert tuple(spec.ISOMETRIC_VIEW_SCALE) != drawing.VIEW_SCALE
    # Round 2 (farm run 20261110T035403233Z): the "above" lane never printed
    # the length's stack rows; every callout rides the "below" lane, and the
    # length's block stands right of the north face, under the section.
    assert drawing.DIMENSION_CALLOUTS == {
        "BoreDia": spec.BORE_CALLOUT,
        "OuterDia": spec.OUTER_DIA_CALLOUT,
        "Length": spec.LENGTH_CALLOUT,
        "EndChamferSize": spec.END_CHAMFER_CALLOUT,
    }
    # #2697: the chamfer's text stands right of both its extension lines and
    # its rows above the bore's block.
    chamfer_x, chamfer_y = drawing.SECTION_KEEP["EndChamferSize"]
    south_x = drawing.SECTION_CENTER[0] - drawing.HALF_LENGTH
    assert chamfer_x > south_x + spec.END_CHAMFER * drawing._S
    assert chamfer_y - 2.0 * drawing._ROW > y
    length_x, length_y = drawing.SECTION_KEEP["Length"]
    assert length_x > drawing.NORTH_FACE_X + 0.03
    assert length_y < drawing.SECTION_CENTER[1] - drawing.OUTER_R


def test_section_caption_drops_only_its_scale_line() -> None:
    import draw_dt_cone_tip_bushing as drawing

    linked = "<VLNAME> <VLLABEL>\r\n<VLSCALE> <VLSCALEV>"
    assert drawing.caption_without_scale(linked) == "<VLNAME> <VLLABEL>"
    with pytest.raises(RuntimeError):
        drawing.caption_without_scale("<VLNAME>\n<VLLABEL>\n<VLSCALEV>")


def test_bore_edge_break_clears_the_pivot_root() -> None:
    """Owner audit 2026-11-29 (inside-corner seats): MHA-DT-37's pivot root
    is R.004 MAX, so both bore edges break .005-.008 (the title block's break
    has no minimum); the sheet note and the traveler's deburr numbers are the
    cluster's."""
    import tomllib

    import _process_plans

    lo, hi = tip.STEM_BORE_EDGE_BREAK_MM
    assert (spec.BORE_EDGE_BREAK_MIN, spec.BORE_EDGE_BREAK_MAX) == (lo, hi)
    assert lo >= tip.STEM_ROOT_R_MAX_MM
    assert spec.BORE_EDGE_BREAK_NOTE == "BREAK .005-.008\nBOTH BORE EDGES"
    plan = tomllib.loads(
        _process_plans.plan_path("dt_cone_tip_bushing").read_text(encoding="utf-8")
    )
    params = plan["parameters"]
    assert params["bore_break_min_in"] == pytest.approx(lo / IN, abs=1e-9)
    assert params["bore_break_max_in"] == pytest.approx(hi / IN, abs=1e-9)


def _plan_parameters() -> dict:
    import tomllib

    import _process_plans

    plan = tomllib.loads(
        _process_plans.plan_path("dt_cone_tip_bushing").read_text(encoding="utf-8")
    )
    return plan["parameters"]


def test_chamfer_dro_window_is_the_drawing_band() -> None:
    """The traveler's chamfer check reads DRO X (diameter) = -2 x (leg + the
    0.4 mm nose's r(2 - sqrt 2)): its accept and scrap limits are the
    drawing's .030-.050 leg band through that formula, not a narrower one."""
    params = _plan_parameters()
    nose = 0.4 / IN * (2.0 - math.sqrt(2.0))
    assert params["chamfer_nose_in"] == pytest.approx(round(nose, 4), abs=1e-9)
    lo, hi = spec.END_CHAMFER_MIN / IN, spec.END_CHAMFER_MAX / IN
    nose = params["chamfer_nose_in"]
    assert params["chamfer_dro_min_in"] == pytest.approx(2 * (lo + nose), abs=1e-9)
    assert params["chamfer_dro_max_in"] == pytest.approx(2 * (hi + nose), abs=1e-9)
    assert (
        params["chamfer_dro_min_in"]
        < params["chamfer_dro_aim_in"]
        < params["chamfer_dro_max_in"]
    )


def test_bore_break_pins_pass_only_the_drawing_break() -> None:
    """A pin caught in the 90 deg break's mouth (bore + 2 x break) and a
    larger one sliding across it pass only breaks inside the drawing's band."""
    params = _plan_parameters()
    bore = spec.BORE_DIA / IN
    lo, hi = tip.STEM_BORE_EDGE_BREAK_MM
    caught, sliding = params["bore_pin_caught_in"], params["bore_pin_sliding_in"]
    assert (caught - bore) / 2 >= lo / IN - 1e-9
    assert (sliding - bore) / 2 <= hi / IN + 1e-9
    assert caught < sliding

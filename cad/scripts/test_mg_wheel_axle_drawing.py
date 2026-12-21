"""Offline contracts for the wheel-axle drawing and the wheel group it sizes."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from _column_clamp_interface import BAR_DEPTH
import build_mg_wheel_axle as part
import draw_mg_wheel_axle as drawing
import mg_wheel_axle_callouts as callouts
import mg_magnifying_wheel_geom
import mg_wheel_axle_spacer_spec
import mg_wheel_axle_spec as spec
import mg_wheel_bar_geom
import mg_wheel_group as group
import _recording_geometry as recording_geometry
import mg_vn_wheel_axle_back_washer_spec
from _drawing_contract import model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _surface_finish import MACHINED_UM


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/mg-wheel-axle.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/mg-wheel-axle.pdf")
    assert drawing.PNG.as_posix().endswith("/png/mg-wheel-axle_drawing.png")
    assert DRAWINGS_BY_NAME["mg_wheel_axle"].script == Path(drawing.__file__).resolve()


def test_spec_values_are_the_drill_rod_pin() -> None:
    spacer = mg_wheel_axle_spacer_spec.LENGTH
    # 3/16 drill rod as supplied, its supplier's +/-.0002 in.
    assert spec.PIN_DIA == pytest.approx(0.1875 * 25.4)
    assert spec.PIN_DIA_TOL == pytest.approx(0.0002 * 25.4)
    # The rev-10 pin grows by the spacer's length, shank and gauge alike.
    assert spec.SHANK_LEN == pytest.approx(28.4 + spacer)
    assert spec.THREAD == "#4-40"
    assert spec.THREAD_MAJOR == pytest.approx(2.845, abs=1e-3)
    assert spec.THREAD_LEN == pytest.approx(0.324 * 25.4)
    assert spec.PIN_LEN == pytest.approx(28.4 + spacer + spec.THREAD_LEN + spec.DOME_H)
    # Full thread only: the die's lead runs out in the step's relief (wider
    # than its 1.5 pitches), and the dome cuts one pitch short.
    assert spec.THREAD_PITCH == pytest.approx(0.635)
    assert spec.DIE_RUNOUT == pytest.approx(1.5 * 0.635)
    assert spec.RELIEF_WIDTH >= spec.DIE_RUNOUT >= spec.THREAD_PITCH
    assert spec.FULL_THREAD_START_Y == pytest.approx(spec.STEP_Y + spec.RELIEF_WIDTH)
    assert spec.FULL_THREAD_END_Y == pytest.approx(spec.THREAD_END_Y - 0.635)
    # The dome's R is 5/64 and prints as the Haas leaves' 1/16 and 3/32
    # (delegated ruling 2026-12-21, R52 option B after the owner's 2026-12-20
    # ask to fit the Haas gauge, #4171/#2144); its height follows through the
    # thread major's edge.
    assert spec.DOME_R == pytest.approx(5.0 / 64.0 * 25.4)
    assert [x / 25.4 for x in spec.DOME_R_LIMITS] == pytest.approx([0.0625, 0.0938])
    assert (spec.DOME_R - spec.DOME_H) ** 2 + (spec.THREAD_MAJOR / 2.0) ** 2 == (
        pytest.approx(spec.DOME_R**2)
    )
    # Owner ruling 2026-12-01, traveler campaign Q7: the thread prints to the
    # dome's apex, the model's .324 plus the dome's .024, at -.010 and an
    # upper limit derived from the trial's flush start (Q7c option 2:
    # .114 past the locknut at the largest R on the Ø.1061 blank, floored to
    # .001); the tangent follows over the dome R's limits and the 2A blank.
    assert spec.APEX_LEN == pytest.approx(spec.THREAD_LEN + spec.DOME_H)
    assert round(spec.APEX_LEN / 25.4, 3) == 0.348
    assert spec.APEX_LEN_BAND == pytest.approx((0.008 * 25.4, -0.010 * 25.4))
    assert spec.FLUSH_LOCKNUT_FACE_MIN == pytest.approx(0.226 * 25.4, abs=1e-6)
    assert spec._APEX_MAX == pytest.approx(
        spec.THREAD_PAST_LOCKNUT_LIMIT
        + spec.FLUSH_LOCKNUT_FACE_MIN
        + spec.DOME_H_LIMITS[0]
    )
    assert (
        spec.APEX_LEN + spec.APEX_LEN_BAND[0]
        <= spec._APEX_MAX
        < spec.APEX_LEN + spec.APEX_LEN_BAND[0] + 0.001 * 25.4
    )
    assert spec.dome_cap(spec.DOME_R, spec.THREAD_MAJOR) == spec.DOME_H
    assert [x / 25.4 for x in spec.DOME_H_LIMITS] == pytest.approx(
        [0.0164, 0.0348], abs=5e-5
    )
    assert [x / 25.4 for x in spec.THREAD_END_LIMITS] == pytest.approx(
        [0.3029, 0.3392], abs=5e-5
    )
    # Pressed to the gauge past the spacer's outer face (owner ruling
    # 2026-11-21), the spacer on the bar's front face (the origin), the gauge
    # on the .001 in grid MHA-MG-00 prints; the back end then sits inside the
    # bar, short of its back face.
    assert spec.STEP_Y == spec.STEP_STATION == pytest.approx(spacer + spec.PRESS_GAUGE)
    assert spec.PRESS_GAUGE == pytest.approx(19.5, abs=0.0005 * 25.4)
    assert spec.PRESS_GAUGE / 25.4 == pytest.approx(round(spec.PRESS_GAUGE / 25.4, 3))
    assert spec.BACK_Y == pytest.approx(spec.STEP_Y - spec.SHANK_LEN)
    assert -BAR_DEPTH < spec.BACK_Y < 0.0
    assert (spec.THREAD_END_Y, spec.TIP_Y) == pytest.approx(
        (spec.STEP_Y + spec.THREAD_LEN, spec.STEP_Y + spec.THREAD_LEN + spec.DOME_H)
    )


def test_thread_relief_is_cut_under_the_die_root() -> None:
    """Rule 16 (2026-10-24 ENFORCE blocker): the thread running to the shank
    step gets a relief of at least one pitch, the vertical rod's form."""
    assert (spec.RELIEF_DIA, spec.RELIEF_WIDTH, spec.RELIEF_ROOT_R) == pytest.approx(
        (0.071 * 25.4, 0.043 * 25.4, 0.008 * 25.4)
    )
    # #2399: the neck's Ø has a floor; its title-block band (.066-.076) stays
    # wholly under the die's root.
    low, high = spec.RELIEF_DIA_LIMITS
    assert (low, high) == pytest.approx((0.066 * 25.4, 0.076 * 25.4))
    assert high <= spec.THREAD_ROOT_2A_MIN < spec.THREAD_BASIC_MINOR
    assert spec.RELIEF_WIDTH >= spec.THREAD_PITCH
    assert 2.0 * spec.RELIEF_ROOT_R < spec.RELIEF_WIDTH_MIN
    assert spec.FULL_THREAD_FROM_STEP_MAX == spec.RELIEF_WIDTH
    # The root radius prints as a single MAX limit at its model value; the
    # width as a LIMIT pair whose MIN holds rule 16's one pitch; the Ø on the
    # title block, no single limit (a MAX alone accepted any thinner neck).
    assert spec.SINGLE_LIMITS == {
        ("ReliefRoots", "ReliefRootR"): (spec.RELIEF_ROOT_R, spec.TOL_TYPE_MAX),
    }
    assert spec.LIMIT_PAIRS == {
        ("PinProfile", "ReliefWidth"): (spec.RELIEF_WIDTH_MIN, spec.RELIEF_WIDTH)
    }
    assert spec.RELIEF_WIDTH_MIN == pytest.approx(0.028 * 25.4)
    assert spec.THREAD_PITCH <= spec.RELIEF_WIDTH_MIN
    assert spec.TOL_TYPE_MAX == 6  # swTolType_e.swTolMAX
    assert spec.TOL_TYPE_LIMIT == 3  # swTolType_e.swTolLIMIT


def test_volume_gates_see_the_relief() -> None:
    # codjiflo #1996: a whole-part 0.5% gate passed an unrelieved solid.
    assert part.PIN_VOLUME_TOL < part.V_RELIEF_GROOVE
    # One root missing is half the roots' volume: the gate must reject it.
    assert part.ROOTS_VOLUME_TOL < 0.5 * part.V_RELIEF_ROOTS


def test_spec_is_the_single_source_of_drawing_dimensions() -> None:
    assert part.DRAWING_DIMENSIONS is spec.DRAWING_DIMENSIONS
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.SIDE_KEEP) | set(drawing.DETAIL_KEEP) == marked
    assert not set(drawing.SIDE_KEEP) & set(drawing.DETAIL_KEEP)
    assert set(drawing.DETAIL_KEEP) == {"ReliefWidth", "ReliefDia", "ReliefRootR"}
    assert set(drawing.SIDE_KEEP) == {
        "PinDia",
        "ShankLength",
        "ThreadLength",
        "ThreadTangentLength",
        "PinLength",
        "DomeR",
    }
    assert set(drawing.DRAWING_PRECISION_BY_NAME) == marked


def test_detail_fence_holds_every_relief_reference() -> None:
    focus = drawing.DETAIL_FOCUS_MM
    radius = drawing.DETAIL_RADIUS_MM
    floor = spec.RELIEF_DIA / 2.0
    for x, y in (
        (-floor, spec.STEP_Y),
        (-floor, spec.STEP_Y + spec.RELIEF_WIDTH),
        (floor, spec.STEP_Y),
        (floor, spec.STEP_Y + spec.RELIEF_WIDTH),
        *drawing.RELIEF_ROOT_CENTRES_MM,
    ):
        assert math.dist(focus, (x, y)) < radius, (x, y)
    # The crop sits inside the border, left of the title block and under the
    # side view's overall row.
    cx, cy = drawing.DETAIL_CENTER
    crop = drawing.DETAIL_CROP_RADIUS
    assert cx - crop > 0.013 and cx + crop < 0.216
    assert cy - crop > 0.013 and cy + crop < drawing._ROW_Y[2] - 0.010


def test_pin_is_one_front_plane_revolve() -> None:
    floor_r = spec.RELIEF_DIA / 2.0
    v = (
        math.pi * (spec.PIN_DIA / 2.0) ** 2 * spec.SHANK_LEN
        + math.pi * floor_r**2 * spec.RELIEF_WIDTH
        + math.pi
        * (spec.THREAD_MAJOR / 2.0) ** 2
        * (spec.THREAD_LEN - spec.RELIEF_WIDTH)
        + math.pi * spec.DOME_H**2 * (3.0 * spec.DOME_R - spec.DOME_H) / 3.0
    )
    assert part.V_PROFILE == pytest.approx(v)
    assert 0.0 < part.V_RELIEF_ROOTS < 0.2
    assert part.V_TOTAL == pytest.approx(v + part.V_RELIEF_ROOTS)


def test_tolerances_are_native_on_the_model() -> None:
    # The stock Ø carries no model band: the supplier's governs it.
    assert model_toleranced_dimensions(part) == {
        ("PinProfile", "ThreadLength"): "*deviations(APEX_LEN_BAND)",
    }
    assert set(spec.DRAWING_BANDS) == {("PinProfile", "ThreadLength")}
    # Both lengths read from the gauged step: the shank only places the back
    # end, the thread (to the dome's apex, Q7) holds the locknut (the user's
    # option (c), 2026-10-12, -.010; the upper limit derived, Q7c); the
    # overall and the step to the tangent are references.
    assert spec.DRAWING_PRECISION["PinProfile"]["ShankLength"] == 2
    assert spec.DRAWING_PRECISION["PinProfile"]["ThreadLength"] == 3
    assert spec.DRAWING_PRECISION["PinProfile"]["ThreadTangentLength"] == 3
    assert spec.REFERENCE_DIMENSIONS == {"PinLength", "ThreadTangentLength"}
    assert drawing.ORIGIN_DIMENSIONS == (
        "ShankLength",
        "ThreadLength",
        "ThreadTangentLength",
    )
    assert drawing.BROKEN_LINE_DIMENSIONS == ("PinLength", "ThreadTangentLength")
    # The tangent REF rides the shank's row inside its own span.
    tangent_x, tangent_y = drawing.SIDE_KEEP["ThreadTangentLength"]
    assert drawing.STEP_X < tangent_x < drawing.THREAD_END_X
    assert tangent_y == drawing.SIDE_KEEP["ShankLength"][1]
    source = Path(part.__file__).read_text(encoding="utf-8")
    assert '_make_driven(adapter, overall, "pin length")' in source
    assert (
        'profile.record("ThreadTangentLength", \'"ThreadLength" - "DomeHeight"\')'
        in source
    )


def test_journal_finish_and_no_gdt() -> None:
    for name in ("GEOMETRIC_CONTROLS", "PART_DATUMS"):
        assert not hasattr(spec, name)
    # The wheel runs on the shank: a journal, machined grade (drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates)), and
    # the Ø callout says so beside the press fit.
    assert [(c.key, c.roughness_um) for c in spec.SURFACE_FINISHES] == [
        ("mg_axle_journal", MACHINED_UM)
    ]
    # v49 machinist review (rule 4): each fit names its mate by number and
    # name, one line each.
    assert callouts.callout_rows(callouts.PIN_DIA_CALLOUT) == (
        "BONDED IN MHA-MG-08 WHEEL BAR",
        "RUNNING FIT IN MHA-MG-05 MAGNIFYING WHEEL",
    )


def test_thread_callout_and_no_general_notes() -> None:
    assert spec.THREAD_CALLOUT == "#4-40 UNC"
    assert not hasattr(spec, "DRAWING_NOTES")
    # The stock Ø is an untoleranced REF (the supplier's limits govern) that
    # states both fits: the bond in the bar's drilled bore (its clearance on
    # the bar's sheet) and the wheel running on the shank (accepted on the
    # wheel's sheet: its reamed bore carries no band, rule 4 form 3).
    words = " ".join(callouts.PIN_DIA_CALLOUT.split())
    assert ".1873" not in words and "STOCK" not in words
    assert "INTERFERENCE" not in words and "CLEARANCE" not in words


def test_callouts_are_part_authored_and_only_read_by_the_sheet() -> None:
    """#1942: dimension text set from the sheet writes through to the part."""
    drawing_source = Path(drawing.__file__).read_text(encoding="utf-8")
    assert "SetText" not in drawing_source
    assert "set_dimension_callouts" not in drawing_source
    assert "set_reference_dimension" not in drawing_source
    assert "_assert_part_authored_text(named)" in drawing_source
    assert "settled_checks=" in drawing_source
    assert "author_dimension_callouts(adapter)" in Path(part.__file__).read_text(
        encoding="utf-8"
    )
    authored = callouts.authored_by_name()
    assert set(authored) == {
        "PinDia",
        "ReliefDia",
        "ReliefRootR",
        "PinLength",
        "ThreadTangentLength",
    }
    # The neck's Ø states the function that needs its third place.
    assert "THREAD MINOR" in authored["ReliefDia"][callouts.CALLOUT_BELOW]
    for name in ("PinLength", "ThreadTangentLength"):
        assert authored[name] == {
            callouts.TEXT_PREFIX: "(",
            callouts.TEXT_SUFFIX: ")",
        }
    assert authored["ReliefRootR"] == {callouts.CALLOUT_ABOVE: "2X"}


def test_view_scales_are_explicit() -> None:
    assert drawing.SHEET_SCALE == (3.0, 1.0)
    assert drawing.VIEW_SCALE == (3, 1)
    assert drawing.DETAIL_SCALE == (10, 1)
    assert drawing.SIDE_VIEW_ANGLE == -math.pi / 2.0


def test_part_stamps_make_critical_properties() -> None:
    import _config

    config = _config.parts("mg-wheel-axle")
    assert "drill rod" in str(config["material_specification"])
    assert "3/16" in str(config["material_specification"])
    assert config["finish"]
    assert config["process"]
    assert int(config["quantity"]) == 1


def test_wheel_group_stack_fits_the_pin() -> None:
    # Every corner at the printed limits (inch), at the two settings the
    # trial reaches (owner ruling 2026-11-24, fit audit part 2, C11: the
    # trial sets the axle; the hub rides the title block, fit audit
    # MHA-MG-05.hub_length): the flush start and the slide to DETAIL B's
    # low limit (owner ruling 2026-12-01, traveler campaign Q7b). The retired
    # .768 +/-.002 press gauge is no term (Codjiflo r1 of #3529). The thread
    # end is the printed apex less the dome's cap (Q7). The step inside the
    # hub, which the washer seat check reads:
    assert not hasattr(group, "STEP_INSIDE_HUB")
    assert not hasattr(group, "LOCKNUT_THREAD_MARGIN")
    assert group._THREAD == spec.THREAD_END_LIMITS
    assert group.TRIAL_SLIDE_TARGET == spec.TIP_INCOMPLETE
    assert group.TRIAL_STEP_INSIDE_HUB_MIN == pytest.approx(0.032 * 25.4, abs=1e-6)
    # The first nut on FULL thread, clear of the step's relief.
    assert group.NUT_RUNOUT_MARGIN == pytest.approx(0.009 * 25.4, abs=1e-6)
    # The ruled 2.9 floored to .114; the apex band's upper limit is derived
    # so the flush start's long corner (R.0938 on the Ø.1061 blank) closes
    # under it (owner ruling 2026-12-01, traveler campaign Q7c option 2).
    assert spec.THREAD_PAST_LOCKNUT_LIMIT == pytest.approx(0.114 * 25.4)
    assert spec.THREAD_PAST_LOCKNUT_LIMIT <= 2.9
    assert group.THREAD_PAST_LOCKNUT_MAX == pytest.approx(
        0.1132 * 25.4, abs=5e-5 * 25.4
    )
    assert group.THREAD_PAST_LOCKNUT_MAX <= spec.THREAD_PAST_LOCKNUT_LIMIT
    assert not hasattr(group, "THREAD_PAST_LOCKNUT_ACCEPTED")
    # The derived limit is the longest on the .001 grid: one more thou
    # carries the corner past .114.
    assert group.THREAD_PAST_LOCKNUT_MAX + 0.001 * 25.4 > spec.THREAD_PAST_LOCKNUT_LIMIT
    assert group.THREAD_PAST_LOCKNUT_NOMINAL == pytest.approx(1.719, abs=0.005)
    # At the model station past the spacer (its .XXX band places the back
    # end), the shank lands the back end sunk in the bore at every corner;
    # nothing stands behind it there.
    assert spec.BACK_END_SUNK_MIN == pytest.approx(0.002 * 25.4, abs=1e-6)
    assert spec.BACK_END_SUNK_MAX == pytest.approx(0.046 * 25.4, abs=1e-6)
    # The spacer lands the spokes' mid-plane on the pen-rod line.
    assert group.SPOKE_MID_D == pytest.approx(
        mg_wheel_axle_spacer_spec.LENGTH
        + mg_vn_wheel_axle_back_washer_spec.MODEL_THICKNESS
        + mg_magnifying_wheel_geom.HUB_BACK_Z
    )
    assert group.WHEEL_MID_Z == recording_geometry.PEN_Z_MID
    assert mg_wheel_bar_geom.BAR_FRONT_Z - group.SPOKE_MID_D == pytest.approx(
        recording_geometry.PEN_Z_MID
    )


def test_pin_fits_are_bonded_in_the_bar_and_running_in_the_wheel() -> None:
    assert min(group.HUB_RUNNING) > 0.0
    # Owner ruling 2026-11-24, fit audit question 18, and 2026-12-01,
    # traveler campaign Q8: the bar's printed .1875-.1910 on the drill rod's
    # +/-.0002, inside the ruled .0042 and LOCTITE 638's gap.
    assert group.BAR_BOND_GAP == pytest.approx((-0.0002 * 25.4, 0.0037 * 25.4))
    assert group.BAR_BOND_GAP[1] <= mg_magnifying_wheel_geom.LOCTITE_638_GAP_MAX
    assert mg_magnifying_wheel_geom.BORE_DIA > spec.PIN_DIA + spec.PIN_DIA_TOL
    assert mg_wheel_bar_geom.AXLE_BORE_DRILL == "3/16"
    assert mg_wheel_bar_geom.AXLE_BORE_DIA == pytest.approx(0.1875 * 25.4)


def test_pen_travel_literals_match_their_source_modules() -> None:
    import _config
    import build_pd_paper_drive_assembly as paper
    import pn_pen_carriage_geom as carriage

    assert group.MARKER_TIP_REST_Y == pytest.approx(carriage.MARKER_POS[1], abs=5e-4)
    # The 3.0 is the sheet's top margin under the plate's top edge.
    paper_height = recording_geometry.RECORDING_PAPER_HEIGHT_MM
    assert group.PAPER_BOTTOM_Y == pytest.approx(
        paper.PLATE_Y0 + paper.PLATE_HEIGHT - paper_height - 3.0
    )
    assert group.PAPER_TOP_Y == pytest.approx(group.PAPER_BOTTOM_Y + paper_height)
    half_trace = float(_config.machine("output", "pen_trace_half_mm"))
    assert half_trace == 25.0
    assert half_trace <= min(group.PEN_DOWN_MAX, group.PEN_UP_MAX)

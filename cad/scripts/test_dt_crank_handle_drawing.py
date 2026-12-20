"""Offline contracts for the crank-handle drawing (MHA-DT-08)."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

import _config
import dt_crank_handle_ferrule_spec as ferrule
import dt_crank_handle_pivot_screw_spec as screw
import dt_crank_handle_spec
import draw_dt_crank_handle as drawing
import dt_crank_handle_notes as notes
import build_dt_crank_handle as handle
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import printed_band_mm

IN = 25.4
_XX = printed_band_mm(2, unit=dt_crank_handle_spec.UNIT)


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-crank-handle.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/dt-crank-handle.pdf")
    assert drawing.PNG.as_posix().endswith("/png/dt-crank-handle_drawing.png")
    assert (
        DRAWINGS_BY_NAME["dt_crank_handle"].script == Path(drawing.__file__).resolve()
    )


def test_spec_is_the_single_source_of_the_marked_dimension_set() -> None:
    assert handle.DRAWING_DIMENSIONS is dt_crank_handle_spec.DRAWING_DIMENSIONS
    marked = set().union(*dt_crank_handle_spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.FRONT_KEEP) == marked
    assert set(drawing.DIMENSION_CALLOUTS) <= marked
    assert set(dt_crank_handle_spec.DRAWING_PRECISION_BY_NAME) == marked
    assert "draw_dt_crank_handle.py" in PRECISION_MIGRATED_DRAWINGS
    # One section and the end view: no detail, no numbered notes.
    assert not hasattr(drawing, "DETAIL_KEEP")
    assert not hasattr(drawing, "SHEET_NOTES")


def test_one_piece_of_oak_per_the_simplified_handle_ruling() -> None:
    # Owner ruling 2026-12-02 (Q40 B): no tenon; the nose at Ø.50 bears on
    # the loose ring; a 3/16 hole through; the butt counterbored Ø.45 x .17
    # for the MHA-DT-32 head; the same 2.28 x Ø.83 envelope.
    spec = dt_crank_handle_spec
    assert spec.NOSE_X == ferrule.LENGTH == pytest.approx(0.280 * IN)
    assert spec.NOSE_DIA == pytest.approx(0.50 * IN)
    assert spec.COUNTERBORE_DIA == pytest.approx(0.45 * IN)
    assert spec.COUNTERBORE_DEPTH == pytest.approx(0.17 * IN)
    assert spec.NOSE_TO_FLOOR == pytest.approx(1.830 * IN)
    assert spec.NOSE_TO_FLOOR_PLACES == 3
    assert (spec.HANDLE_LENGTH, spec.HANDLE_MAX_DIA) == pytest.approx(
        (2.28 * IN, 0.83 * IN)
    )
    assert spec.OAK_END_X == pytest.approx(spec.HANDLE_LENGTH)
    assert spec.OVERALL_LENGTH == pytest.approx(2.00 * IN)
    assert spec.OVERALL_LENGTH == pytest.approx(spec.NOSE_TO_FLOOR + spec.COUNTERBORE_DEPTH)
    assert spec.PIVOT_BORE_DRILL == "3/16"
    assert spec.PIVOT_BORE_DIA == pytest.approx(0.1875 * IN)
    assert spec.PIVOT_BORE_FIT_MAX == pytest.approx(0.1915 * IN)
    for gone in ("TENON_DIA", "TENON_X0", "SHOULDER_X", "COUNTERBORE_GLUE_LINE"):
        assert not hasattr(spec, gone), gone
    assert spec.profile_radius(spec.NOSE_X) == pytest.approx(spec.NOSE_DIA / 2.0)
    assert spec.profile_radius(spec.OAK_END_X) == pytest.approx(spec.CREST_DIA / 2.0)


def test_walls_meet_the_target_at_the_drawing_limits() -> None:
    # Q40 B: waist wall .080 min over the 3/16 hole at its DRILLED HOLES max,
    # the .XX waist at its smallest; the butt over the counterbore keeps
    # owner ruling B's .080 plus .002 after both eccentricities and the
    # mouth's break.
    spec = dt_crank_handle_spec
    assert spec.WAIST_WALL_MIN == pytest.approx(
        (2.0 * spec.WAIST_R - _XX - spec.PIVOT_BORE_FIT_MAX) / 2.0 - spec.BORE_ECCENTRICITY
    )
    assert spec.WAIST_WALL_MIN >= WALL_TARGET_MM
    assert spec.BUTT_WALL_MIN >= spec.BUTT_WALL_DESIGN_MIN_MM >= WALL_TARGET_MM
    assert spec.NOSE_WALL_MIN >= WALL_TARGET_MM
    assert spec.CREST_DIA == pytest.approx(0.67 * IN)


def test_end_play_reads_from_three_printed_lengths() -> None:
    # Q40 B: 2.135 - .280 - 1.830 = .025 +/-.015.
    assert screw.END_PLAY_NOMINAL == pytest.approx(0.025 * IN)
    assert screw.END_PLAY_RANGE == pytest.approx((0.010 * IN, 0.040 * IN))
    assert dt_crank_handle_spec.DRAWING_PRECISION_BY_NAME["NoseToFloor"] == 3
    assert drawing.DIMENSION_CALLOUTS["NoseToFloor"] == notes.NOSE_TO_FLOOR_CALLOUT
    assert notes.NOSE_TO_FLOOR_CALLOUT == "SETS END PLAY ON MHA-DT-32"


def test_every_profile_size_is_a_model_dimension() -> None:
    spec = dt_crank_handle_spec
    assert set(spec.DRAWING_DIMENSIONS) == {"HandleProfile"}
    assert not hasattr(spec, "DRAWING_NOTES")
    assert spec.REFERENCE_RADII == {"FlareR", "SConcaveR", "SConvexR", "DomeR"}
    assert spec.REFERENCE_RADII <= spec.DRAWING_DIMENSIONS["HandleProfile"]
    assert spec.REFERENCE_DIMENSIONS == {"OverallLength"}
    # The drill prints its own decimal; the end-play length and the floor
    # corner three places; the routine contour two.
    exceptions = {"PivotBoreDia": 4, "NoseToFloor": 3, "CounterboreFloorRadius": 3}
    for name, places in spec.DRAWING_PRECISION_BY_NAME.items():
        assert places == exceptions.get(name, 2), name
    assert drawing.PIVOT_BORE_CALLOUT == "3/16 DRILL THRU"
    assert "CLEARANCE" not in drawing.PIVOT_BORE_CALLOUT
    # No bilateral band left on the model: the floor corner is a MAX limit.
    assert model_toleranced_dimensions(handle) == {}


def test_s_curve_tangent_point_prints_a_driven_reference_diameter() -> None:
    spec = dt_crank_handle_spec
    assert spec.TANGENT_POINT_DIAMETERS == {"InflectionDia"}
    assert spec.TANGENT_POINT_DIAMETERS <= spec.DRAWING_DIMENSIONS["HandleProfile"]
    assert not spec.TANGENT_POINT_DIAMETERS & spec.REFERENCE_DIMENSIONS
    assert spec.INFLECTION[0] - spec.NOSE_X == pytest.approx(0.80 * IN)
    assert round(2.0 * spec.INFLECTION[1] / IN, 2) == pytest.approx(0.54)
    assert spec.S_CONVEX_CENTER[0] == spec.DOME_CENTER[0] == spec.PEAK_X


def test_counterbore_floor_corner_prints_a_max_radius_the_head_clears() -> None:
    # The head's .015 smallest break clears the floor's R.012 MAX corner, so
    # it bears flat on the floor (dt_crank_handle_head_seat_spec).
    import dt_crank_handle_head_seat_spec as seat

    spec = dt_crank_handle_spec
    assert spec.INSIDE_CORNER_R_MAX == pytest.approx(0.012 * IN)
    assert spec.INSIDE_CORNER_R_BAND == (0.0, -spec.INSIDE_CORNER_R_MAX)
    assert spec.INSIDE_CORNER_R_TOL_TYPE == 6
    assert seat.HEAD_EDGE_AIR_MIN > 0.0
    assert (
        drawing.DIMENSION_CALLOUTS["CounterboreFloorRadius"]
        == notes.COUNTERBORE_FLOOR_CALLOUT
        == "MHA-DT-32\nHEAD SEAT"
    )
    assert drawing.INSIDE_CORNER_ARC_EXTENSION == {"CounterboreFloorRadius": False}
    assert handle.FLOOR_ROUND_ARC_LENGTH == pytest.approx(
        spec.INSIDE_CORNER_R_MAX * math.pi / 2.0
    )


def test_section_keeps_hold_their_lanes() -> None:
    keep = drawing.FRONT_KEEP
    spec = dt_crank_handle_spec
    # The nose-to-floor length runs under the section, below the swell, and
    # the drilled hole's text stands between them, right of the length's text
    # and clear of the swell, so neither leader crosses the other's line.
    under_swell = drawing._front_y(-spec.HANDLE_MAX_DIA / 2.0)
    length_x, length_y = keep["NoseToFloor"]
    bore_x, bore_y = keep["PivotBoreDia"]
    assert length_y <= under_swell - 0.012
    assert length_y < bore_y - 0.005
    assert bore_y + 0.006 <= under_swell
    assert bore_x + 0.034 <= drawing._front_x(spec.PEAK_X)
    assert length_x + 0.035 < bore_x
    nose_x = drawing._front_x(spec.NOSE_X)
    floor_x = drawing._front_x(spec.COUNTERBORE_FLOOR_X)
    assert nose_x < length_x - 0.035 and bore_x < floor_x
    # The length's line, reaching the floor over the title block, clears its
    # top edge.
    assert length_y - 0.005 > 0.0653 + 0.004
    # The dome radius text clears the counterbore depth's floor extension.
    assert keep["DomeR"][0] + 0.008 < floor_x
    # The nose diameter's line stands left of the nose face, clear of it.
    assert keep["NoseDia"][0] < nose_x
    # Stations past the waist stand above the S-curve's concave centre.
    concave_y = drawing._front_y(spec.S_CONCAVE_CENTER[1])
    for name in ("InflectionStation", "PeakStation", "OverallLength"):
        assert keep[name][1] > concave_y, name
    assert keep["WaistStation"][1] < concave_y
    # The counterbore floor's block (25.4 x 14.5 mm, centred) leader lands on
    # the corner's upper-left quarter (90-180 deg, with margin), from left of
    # the swell station's extension line, entering the oak under the swell's
    # top.
    r = spec.INSIDE_CORNER_R_MAX
    cx = drawing._front_x(spec.COUNTERBORE_FLOOR_X + r)
    cy = drawing._front_y(spec.COUNTERBORE_R - r)
    fx, fy = keep["CounterboreFloorRadius"]
    angle = math.degrees(math.atan2(fy - 0.0077 - cy, fx + 0.0127 - cx))
    assert 110.0 < angle < 165.0
    sx, sy = fx + 0.0127, fy - 0.0077
    peak_x = drawing._front_x(spec.PEAK_X)
    peak_top = drawing._front_y(spec.PEAK_R)
    # The convex radius leader runs toward the peak's X coordinate.
    # Keep its entire radial segment right of the floor note.
    convex_x, convex_y = keep["SConvexR"]
    assert sx + 0.005 < convex_x < peak_x - 0.010
    assert convex_y > fy + 0.0077
    assert peak_x - sx >= 0.010
    assert sy - peak_top >= 0.005
    assert peak_top - (cy + (peak_x - cx) * (sy - cy) / (sx - cx)) >= 0.0025
    # Crest sits mid-span between its extension lines (clear of arrows) and
    # clear of the end view.
    crest_x, crest_y = keep["CrestDia"]
    crest_half = spec.CREST_DIA * drawing._S / 2.0
    assert drawing.FRONT_CENTER[1] - crest_half + 0.015 < crest_y
    assert crest_y < drawing.FRONT_CENTER[1] + crest_half - 0.015
    assert drawing.RIGHT_CENTER[0] - drawing.END_R - (crest_x + 0.017) >= 0.0035


def test_view_labels_pair_with_their_views() -> None:
    # SECTION A-A sits centred directly beneath Section View A-A, below
    # NoseToFloor's dimension line (y ~ 0.0693) and clear of the title block
    # (x >= 0.216).
    cap_x, cap_y = drawing.CAPTION_XY
    assert cap_x == pytest.approx(drawing.FRONT_CENTER[0])
    assert cap_y < drawing._LENGTH_ROW - 0.012
    assert cap_y - 0.0085 > 0.0127
    assert cap_x + 0.024 < 0.216
    # The 1:1 isometric sits in Zone D1 aligned over the end view with its
    # label paired directly beneath it and clear of the A-A cutting plane.
    iso_x, iso_y = drawing.ISO_CENTER
    note_x, note_y = drawing.ISO_NOTE_POS
    assert iso_x == pytest.approx(drawing.RIGHT_CENTER[0])
    assert iso_y + 0.029 < 0.2667
    assert note_y < iso_y - 0.028
    assert note_y - 0.005 > drawing.CUT_END[1] + 0.015
    # Left-aligned 60 mm label is horizontally centred under the isometric.
    assert abs((note_x + 0.030) - iso_x) <= 0.002
    assert note_x + 0.060 < 0.4191


def test_grip_contour_is_tangent_arcs_dimensioned_from_the_nose() -> None:
    spec = dt_crank_handle_spec
    assert (spec.WAIST_X - spec.NOSE_X, spec.WAIST_R * 2.0) == pytest.approx(
        (0.42 * IN, 0.37 * IN)
    )
    assert (spec.PEAK_X - spec.NOSE_X, spec.PEAK_R * 2.0) == pytest.approx(
        (1.44 * IN, 0.83 * IN)
    )
    assert spec.END_ROUND_R == pytest.approx(0.06 * IN)
    assert math.dist(spec.DOME_CENTER, spec.END_ROUND_CENTER) == pytest.approx(
        spec.DOME_R - spec.END_ROUND_R
    )
    assert math.dist(spec.DOME_CENTER, spec.DOME_END) == pytest.approx(spec.DOME_R)
    # The flare leaves the nose's OD and meets the waist with a horizontal
    # tangent.
    assert math.dist(spec.FLARE_CENTER, (spec.NOSE_X, spec.NOSE_R)) == pytest.approx(
        spec.FLARE_R
    )
    assert spec.FLARE_CENTER[0] == spec.WAIST_X
    assert spec.END_ROUND_CY + spec.END_ROUND_R <= spec.PEAK_R


def test_grip_rise_from_waist_to_swell() -> None:
    # Sample the finished contour independently of the roughing bands.
    spec = dt_crank_handle_spec
    stations = (0.60, 0.80, 1.00, 1.20)
    diameters = [2 * spec.profile_radius(spec.NOSE_X + x * IN) / IN for x in stations]
    assert diameters == pytest.approx((0.407, 0.541, 0.697, 0.791), abs=0.0005)
    for center, radius in (
        (spec.S_CONCAVE_CENTER, spec.S_CONCAVE_R),
        (spec.S_CONVEX_CENTER, spec.S_CONVEX_R),
    ):
        assert math.dist(center, spec.INFLECTION) == pytest.approx(radius)
    assert math.dist(spec.S_CONCAVE_CENTER, spec.S_CONVEX_CENTER) == pytest.approx(
        spec.S_CONCAVE_R + spec.S_CONVEX_R
    )


def test_concave_radii_centred_off_the_sheet_print_foreshortened() -> None:
    # A concave radius's text sits on its centre's side, so SolidWorks draws
    # its line on to the centre; one beyond the 0.2667 inner border would
    # cross the station rows and leave the border unless foreshortened.
    spec = dt_crank_handle_spec
    centres = {"FlareR": spec.FLARE_CENTER, "SConcaveR": spec.S_CONCAVE_CENTER}
    off_sheet = {n for n, (_, cy) in centres.items() if drawing._front_y(cy) > 0.2667}
    assert off_sheet == drawing.SHORTENED_RADII
    # SolidWorks set the jog's centre mark 52 mm (sheet) over the flare's
    # keep point (farm run 20261220T032654742Z), so the waist station's row
    # stands clear above it.
    for name in drawing.SHORTENED_RADII:
        row_y = drawing.FRONT_KEEP["WaistStation"][1]
        assert row_y - drawing.FRONT_KEEP[name][1] >= 0.060, name


def test_sheet_runs_at_4_to_1_with_1_to_1_isometric() -> None:
    assert drawing.SHEET_SCALE == (4.0, 1.0)
    assert drawing.RIGHT_CENTER[1] == drawing.FRONT_CENTER[1]
    assert dt_crank_handle_spec.ISOMETRIC_VIEW_NOTE == "ISOMETRIC VIEW SCALE 1:1"


def test_part_stamps_make_critical_drawing_properties() -> None:
    spec = _config.parts("dt-crank-handle")
    assert handle.MATERIAL == "Oak"
    assert "white oak" in spec["material_specification"]
    assert "grain axial" in spec["material"]
    assert len(str(spec["material"])) <= 36
    assert "6-8% MC" in spec["material_specification"]
    # The poly film stays out of the running hole and off the Ø.50 end face
    # that bears on the ring; the face is named by what the views print. The
    # text keeps to the FINISH cell's two lines: "Ø.50 end face" ran it onto
    # a third line struck by the cell rule (machinist review, farm run
    # 20261206T090137344Z); "nose face", as long, fitted.
    assert "mask hole, Ø.50 face, counterbore" in spec["finish"]
    assert len(str(spec["finish"])) <= 104
    assert int(spec["quantity"]) == 1
    # Q40 B: the tenon's and counterbore's accepted exceptions retire.
    from machinist_exceptions import load_exceptions

    assert load_exceptions(_config.CONFIG_DIR, "dt-crank-handle", "part") == ()

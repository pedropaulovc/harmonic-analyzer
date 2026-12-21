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
from _general_table import TABLE_CELL_PAD, TABLE_CHAR_WIDTH
from _inch_wall_limits import WALL_TARGET_MM

IN = 25.4
# The owner's adjusted P4 outline (#4694, dt08-p4-adjusted.json, its last
# curve re-fitted to the blunter Ø.440 end) read at the stations of the
# kit's table, Ø in inches, x from the nose face.
OWNER_STATION_DIA = {
    0.1: 0.4084, 0.2: 0.3766, 0.3: 0.3746, 0.4: 0.4001, 0.5: 0.4456,
    0.6: 0.5038, 0.7: 0.5714, 0.8: 0.6474, 0.9: 0.7208, 1.0: 0.7819,
    1.1: 0.8266, 1.2: 0.8510, 1.3: 0.8568, 1.4: 0.8441, 1.5: 0.8069,
    1.6: 0.7469, 1.7: 0.6603, 1.8: 0.5522, 1.9: 0.4400,
}  # fmt: skip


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
    # One section, the end view and the station table: no detail, no notes.
    assert not hasattr(drawing, "DETAIL_KEEP")
    assert not hasattr(drawing, "SHEET_NOTES")


def test_outline_is_the_owners_adjusted_p4_outline() -> None:
    # Owner rulings 2026-12-20 (#4694): the nose Ø.500 on the ring, the end
    # blunter at Ø.440 for the cup, five tangent Beziers between.
    spec = dt_crank_handle_spec
    assert spec.NOSE_X == pytest.approx(ferrule.LENGTH)
    assert spec.OVERALL_LENGTH == pytest.approx(1.900 * IN)
    assert spec.NOSE_DIA == pytest.approx(0.500 * IN)
    assert spec.END_DIA == pytest.approx(0.440 * IN)
    assert spec.HANDLE_MAX_DIA == pytest.approx(2.0 * 0.428392 * IN)
    assert spec.PROFILE_MIN_DIA == pytest.approx(0.372866 * IN, abs=1e-4)
    for station_in, dia_in in OWNER_STATION_DIA.items():
        x = spec.NOSE_X + station_in * IN
        assert 2.0 * spec.profile_radius(x) == pytest.approx(dia_in * IN, abs=0.0005 * IN)
    # Only the last curve moved: its start and start handle are the owner's.
    assert spec.OUTLINE_IN[-1][:2] == ((1.737097, 0.309506), (1.774839, 0.286861))
    # The cup's counterbore: Ø.420 at .XXX, its floor 1.59 from the nose.
    assert spec.COUNTERBORE_DIA == pytest.approx(0.420 * IN)
    assert spec.NOSE_TO_FLOOR == pytest.approx(1.59 * IN)
    assert spec.COUNTERBORE_DEPTH == pytest.approx(0.310 * IN)


def test_spline_fit_points_hold_the_outline() -> None:
    # The builder's spline runs through FIT_POINTS; a chord between two
    # neighbours must stay inside the readback tolerance of the Bezier it
    # samples, or the native spline cannot either.
    spec = dt_crank_handle_spec
    points = spec.FIT_POINTS
    assert points[0] == pytest.approx((spec.NOSE_X, spec.NOSE_R))
    assert points[-1] == pytest.approx((spec.OAK_END_X, spec.END_R))
    assert all(b[0] > a[0] for a, b in zip(points, points[1:]))
    worst = 0.0
    for a, b in zip(points, points[1:]):
        mid_x = (a[0] + b[0]) / 2.0
        worst = max(worst, abs(spec.profile_radius(mid_x) - (a[1] + b[1]) / 2.0))
    assert worst < spec.SPLINE_FIT_TOLERANCE_MM
    assert spec.SPLINE_FIT_TOLERANCE_MM == pytest.approx(0.0005 * IN)


def test_walls_meet_the_target_at_the_drawing_limits() -> None:
    # The kit's basis: each Ø at its band's small end over the 3/16 hole at
    # DRILLED HOLES .1915, off centre by .004.  Round the cup's counterbore
    # the oak is thin only at the end face (the delegated exception) and
    # meets the target well before the floor.
    spec = dt_crank_handle_spec
    assert spec.PIVOT_BORE_FIT_MAX == pytest.approx(0.1915 * IN)
    assert spec.WAIST_WALL_MIN == pytest.approx(0.08168 * IN, abs=0.00002 * IN)
    assert spec.NOSE_WALL_MIN == pytest.approx(0.12525 * IN, abs=1e-6)
    for value in (spec.WAIST_WALL_MIN, spec.NOSE_WALL_MIN):
        assert value >= WALL_TARGET_MM
    # The end at the title block's .XXX over the largest counterbore, less
    # the dead centre's .002 offset from the spindle's axis.
    assert spec.END_LIP_MIN == pytest.approx(0.003 * IN)
    assert spec.END_LIP_FLOOR_DEPTH < 0.11 * IN
    assert spec.counterbore_wall_min(spec.COUNTERBORE_FLOOR_X) >= WALL_TARGET_MM
    from machinist_exceptions import load_exceptions

    (lip,) = load_exceptions(_config.CONFIG_DIR, "dt-crank-handle", "part")
    assert "counterbore" in lip.where


def test_end_play_reads_from_four_printed_lengths() -> None:
    # 2.035 - .280 - 1.900 + .175 = .030 +/-.020, the overall at .XXX.
    assert screw.END_PLAY_NOMINAL == pytest.approx(0.030 * IN)
    assert screw.END_PLAY_RANGE == pytest.approx((0.010 * IN, 0.050 * IN))
    assert dt_crank_handle_spec.DRAWING_PRECISION_BY_NAME["OverallLength"] == 3
    assert notes.OVERALL_LENGTH_CALLOUT == "SETS END PLAY ON MHA-DT-32"


def test_diameters_carry_the_kits_band_and_the_drill_its_decimal() -> None:
    spec = dt_crank_handle_spec
    assert spec.DRAWING_PRECISION_BY_NAME == {
        "PivotBoreDia": 4,
        "NoseDia": 3,
        "EndDia": 3,
        "OverallLength": 3,
        "CounterboreDia": 3,
        "NoseToFloor": 2,
    }
    assert spec.OD_BAND == pytest.approx((0.010 * IN, -0.010 * IN))
    assert set(model_toleranced_dimensions(handle)) == {("HandleProfile", "name")}
    assert spec.BANDED_DIAMETERS == {"NoseDia"}
    assert notes.PIVOT_BORE_CALLOUT == "3/16 DRILL THRU"
    assert notes.COUNTERBORE_CALLOUT == (
        "MHA-DT-40 EPOXIED IN\n(CLEARANCE .000-.020)\nEND EDGES SHARP, NO BURR"
    )
    assert notes.END_WALL_CALLOUT == "WALL .003 MIN"


def test_station_table_prints_the_outline_from_the_nose_face() -> None:
    spec = dt_crank_handle_spec
    assert spec.TABLE_HEADER == ("FROM Ø.500 END", "Ø ±.010")
    rows = dict(spec.TABLE_ROWS)
    assert rows[".26 WAIST"] == ".373"
    assert rows["1.30 SWELL"] == ".857"
    assert rows[".10"] == ".408" and rows["1.80"] == ".552"
    assert len(spec.TABLE_ROWS) == 19
    header, folded = drawing.table_columns()
    assert header == spec.TABLE_HEADER * 2
    assert len(folded) == 10 and all(len(row) == 4 for row in folded)
    # Read down the first pair, then the second; the last cell pair is blank.
    assert [row[:2] for row in folded] == list(spec.TABLE_ROWS[:10])
    assert [row[2:] for row in folded[:9]] == list(spec.TABLE_ROWS[10:])
    assert folded[-1][2:] == ("", "")


def test_table_and_keeps_stay_inside_the_border_off_the_section() -> None:
    header, rows = drawing.table_columns()
    widths = [
        max(len(cell) for cell in (header[i], *(row[i] for row in rows)))
        * TABLE_CHAR_WIDTH
        + TABLE_CELL_PAD
        for i in range(len(header))
    ]
    left, top = drawing.TABLE_TOP_LEFT
    right = left + sum(widths)
    assert left > 0.0127 and top < 0.2667
    # The table's right edge stays left of the drill's callout.
    assert right + 0.010 < drawing.FRONT_KEEP["PivotBoreDia"][0] - 0.020
    for name, (x, y) in drawing.FRONT_KEEP.items():
        assert 0.0127 < x < 0.4191 and 0.0127 < y < 0.2667, name
        # Off the title block (x >= 0.2159, y <= 0.0651).
        assert not (x > 0.2159 and y < 0.0651 + 0.005), name
    # The overall's line runs under the swell; the drill's text above it.
    assert drawing.FRONT_KEEP["OverallLength"][1] < drawing._UNDER_SWELL_Y
    assert drawing.FRONT_KEEP["PivotBoreDia"][1] > drawing._front_y(
        dt_crank_handle_spec.PEAK_R
    )
    # The end's diameter in the field between the section and the end view.
    end_x = drawing._front_x(dt_crank_handle_spec.OAK_END_X)
    assert end_x < drawing.FRONT_KEEP["EndDia"][0] < drawing.RIGHT_CENTER[0] - drawing.END_VIEW_R


def test_sheet_runs_at_4_to_1_with_1_to_1_isometric() -> None:
    assert drawing.SHEET_SCALE == (4.0, 1.0)
    assert drawing.RIGHT_CENTER[1] == drawing.FRONT_CENTER[1]
    assert dt_crank_handle_spec.ISOMETRIC_VIEW_NOTE == "ISOMETRIC VIEW SCALE 1:1"
    # The section's ink fits between the border and the end view.
    left = drawing._front_x(dt_crank_handle_spec.NOSE_X)
    right = drawing._front_x(dt_crank_handle_spec.OAK_END_X)
    assert left > 0.0127 + 0.030
    assert right < drawing.RIGHT_CENTER[0] - drawing.END_VIEW_R - 0.030
    assert math.isclose(right - left, 1.900 * IN * 0.004)


def test_part_stamps_make_critical_drawing_properties() -> None:
    spec = _config.parts("dt-crank-handle")
    assert handle.MATERIAL == "Oak"
    assert "white oak" in spec["material_specification"]
    assert "grain axial" in spec["material"]
    assert len(str(spec["material"])) <= 36
    assert "6-8% MC" in spec["material_specification"]
    # The poly film stays out of the running hole, off the Ø.50 nose face
    # that bears on the ring and out of the counterbore the cup is epoxied
    # in; the text keeps to the FINISH cell's two lines.
    assert "mask hole, Ø.50 face, counterbore" in spec["finish"]
    assert len(str(spec["finish"])) <= 104
    assert int(spec["quantity"]) == 1

"""Offline release contracts for MHA-DT-32, the crank handle pivot screw (U33)."""

from __future__ import annotations

import math
from pathlib import Path
import re

import pytest

import _config
import build_dt_crank_handle_pivot_screw as part
import dt_crank_handle_head_seat_spec as seat
import dt_crank_handle_pivot_screw_notes as notes
import dt_crank_handle_pivot_screw_spec as spec
import dt_crank_handle_cup_spec as cup
import dt_crank_handle_spec as handle
import dt_crank_hub_geometry as geometry
import draw_dt_crank_handle_pivot_screw as drawing
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DrawingLayout
from _hole_spec import THREAD_MAJOR_MM
from _printed_tolerance import edge_break_chamfer_mm, printed_band_mm
from _surface_finish import MACHINED_UM


def test_registry_paths_and_part_name() -> None:
    registered = DRAWINGS_BY_NAME["dt_crank_handle_pivot_screw"]
    assert registered.script == Path(drawing.__file__).resolve()
    assert registered.layout is DrawingLayout.LANDSCAPE
    assert registered.source.as_posix().endswith("/sldprt/dt-crank-handle-pivot-screw.SLDPRT")
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-crank-handle-pivot-screw.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/dt-crank-handle-pivot-screw.pdf")
    assert drawing.PNG.as_posix().endswith("/png/dt-crank-handle-pivot-screw_drawing.png")
    assert part.PART_NAME == registered.artifact_stem


def test_part_registry_row_is_the_made_screw() -> None:
    row = _config.parts("dt-crank-handle-pivot-screw")
    assert row["number"] == "MHA-DT-32"
    # The title block prints the registry title, not the slug.
    assert row["title"] == "Crank Handle Pivot Screw"
    for grade in ("1018", "12L14", "1/2 in"):
        assert grade in row["material"]
        assert grade in row["material_specification"]
    assert int(row["quantity"]) == 1
    assert row["fit_class"] == "shaft_in_bushing"
    assert row["process"] != "purchased"
    # The SLDPRT Process property comes from this row (Codex review of #921):
    # it names the thread the spec cuts.
    assert row["process"] == f"turned slotted shoulder screw; die-cut {spec.THREAD_SIZE} thread"


def test_spec_is_the_single_source_of_marked_dimensions() -> None:
    # The part's complete contract is the head-seat module's: the spec's rows
    # plus the under-head radius and the head break (#1757).
    assert part.DRAWING_DIMENSIONS is seat.SCREW_DRAWING_DIMENSIONS
    assert drawing.DRAWING_DIMENSIONS is seat.SCREW_DRAWING_DIMENSIONS
    marked = set().union(*seat.SCREW_DRAWING_DIMENSIONS.values())
    assert marked == set().union(*spec.DRAWING_DIMENSIONS.values()) | {
        "UnderHeadRadius",
        "HeadChamfer",
    }
    keeps = (drawing.SIDE_KEEP, drawing.END_KEEP, drawing.DETAIL_KEEP, drawing.DETAIL_B_KEEP)
    assert set().union(*map(set, keeps)) == marked
    assert sum(map(len, keeps)) == len(marked)
    # The threaded section is defined by its callout, not a Ø4.826 dimension.
    assert "ThreadDia" not in marked
    # The slot width is only true-size in the head-end view.
    assert set(drawing.END_KEEP) == {"SlotWidth"}
    # The 45-degree lead's leg prints in detail A alone (#2172), the head
    # seat in detail B alone (#1757).
    assert set(drawing.DETAIL_KEEP) == {"ReliefLead"}
    assert set(drawing.DETAIL_B_KEEP) == {"UnderHeadRadius", "HeadChamfer"}


def test_model_owns_places_and_bands() -> None:
    assert "draw_dt_crank_handle_pivot_screw.py" in PRECISION_MIGRATED_DRAWINGS
    marked = set().union(*seat.SCREW_DRAWING_DIMENSIONS.values())
    assert set(seat.SCREW_DRAWING_PRECISION_BY_NAME) == marked
    # Owner rulings 2026-12-02 (Q40 B) and 2026-12-20 (#4694): the head
    # Ø.300 x .110 at .XXX (it clears the cup's bore and stays below its
    # rim); the shoulder Ø.172 x 2.035 at the title block's .XXX row, its
    # length one of the end play's four printed lengths; the small features
    # that could print as nothing at two places (tip chamfer, relief Ø, the
    # head seat) at three; the thread, slot and relief width at .XX.
    assert seat.SCREW_DRAWING_PRECISION_BY_NAME == {
        "HeadDia": 3,
        "HeadLength": 3,
        "ShoulderDia": 3,
        "ShoulderLength": 3,
        "ThreadLength": 2,
        "ReliefDia": 3,
        "ReliefWidth": 2,
        "ReliefLead": 3,
        "TipChamfer": 3,
        "UnderHeadRadius": 3,
        "HeadChamfer": 3,
        "SlotWidth": 2,
        "SlotDepth": 2,
        "OverallLength": 2,
    }
    assert spec.REFERENCE_DIMENSIONS == {"OverallLength", "HeadLength"}
    # No band tighter than the title block's: the shoulder's old necessity
    # band and its exception retire with the fitted length.
    assert model_toleranced_dimensions(part) == {}
    assert spec.SHOULDER_DIA == pytest.approx(0.172 * 25.4)
    assert spec.SHOULDER_LENGTH == pytest.approx(2.035 * 25.4)
    assert spec.SHOULDER_LENGTH_TOL == pytest.approx(printed_band_mm(3, unit=spec.UNIT))
    for gone in ("SHOULDER_DIA_BAND", "HANDLE_STACK_NOMINAL", "SHOULDER_LENGTH_CALLOUT"):
        assert not hasattr(spec, gone), gone
    from machinist_exceptions import load_exceptions

    assert load_exceptions(_config.CONFIG_DIR, "dt-crank-handle-pivot-screw", "part") == ()


def test_policy_sheet_carries_no_gdt_or_render_time_precision() -> None:
    assert not hasattr(spec, "GEOMETRIC_TOLERANCES_MM")


def test_geometry_matches_the_u33_ruling() -> None:
    # User ruling 2026-09-30 (ch30 eight-views-4, concept v4): the photographed
    # head; #4-40 (user ruling 2026-09-30, local review of fbf82ad96).
    xx = printed_band_mm(2, unit=spec.UNIT)
    xxx = printed_band_mm(3, unit=spec.UNIT)
    assert spec.HEAD_DIA_TOL == pytest.approx(xxx)
    assert spec.SLOT_DEPTH_TOL == pytest.approx(xx)
    # The shortest filed head under the banded slot keeps a head web at the
    # worst case, and the slot can never print as nothing (re-review).
    assert spec.SLOT_WEB_MIN == pytest.approx(
        spec.HEAD_LENGTH_FILED[0] - (spec.SLOT_DEPTH + spec.SLOT_DEPTH_TOL)
    )
    assert spec.SLOT_WEB_MIN > spec.SLOT_DEPTH + spec.SLOT_DEPTH_TOL
    assert spec.SLOT_DEPTH - spec.SLOT_DEPTH_TOL > 0.0
    # The tip chamfer is a single MAX limit that never cuts past the thread
    # depth (#290 review of b28d38a16).
    assert spec.TIP_CHAMFER_MAX == spec.TIP_CHAMFER == pytest.approx(0.015 * 25.4)
    assert spec.TIP_CHAMFER_BAND == (0.0, -spec.TIP_CHAMFER)
    assert spec.THREAD_SIZE == "#4-40"
    assert spec.THREAD_MODEL_DIA == THREAD_MAJOR_MM["#4-40"] == 2.845
    assert spec.THREAD_PITCH == pytest.approx(25.4 / 40.0)
    assert spec.SEAT_STATION == pytest.approx(spec.HEAD_LENGTH + spec.SHOULDER_LENGTH)
    assert spec.OVERALL_LENGTH == pytest.approx(spec.SEAT_STATION + spec.THREAD_LENGTH)
    # The largest tip chamfer stays within the thread depth (17/24 H).
    assert spec.TIP_CHAMFER_MAX <= 0.61343 * 25.4 / 40.0
    # Owner ruling 2026-12-20 (#4694): the slotted head Ø.300 inside the
    # MHA-DT-40 cup, its .03 slot hacksawed across, from the owned 1/2 rod;
    # its length REF .140, filed to fit (owner feedback 2026-12-20).
    assert spec.HEAD_DIA == pytest.approx(0.300 * 25.4)
    assert spec.HEAD_LENGTH == pytest.approx(0.140 * 25.4)
    assert spec.SLOT_WIDTH == spec.SLOT_DEPTH == pytest.approx(0.03 * 25.4)
    assert spec.HEAD_DIA + spec.HEAD_DIA_TOL < spec.STOCK_DIA == pytest.approx(0.5 * 25.4)


def test_u33_running_fit_end_play_and_engagement() -> None:
    # Owner ruling 2026-12-02 (Q40 B): the 3/16 drill through MHA-DT-08 and
    # MHA-DT-34, the shoulder at its title-block band; MHA-DT-40's #15 floor
    # hole is the closest: .180 - .177 = .003.
    assert handle.PIVOT_BORE_DIA + handle.PIVOT_BORE_BAND[1] == pytest.approx(0.1875 * 25.4)
    assert handle.PIVOT_BORE_DIA + handle.PIVOT_BORE_BAND[0] == pytest.approx(0.1915 * 25.4)
    assert (spec.SHOULDER_DIA_MIN, spec.SHOULDER_DIA_MAX) == pytest.approx(
        (0.167 * 25.4, 0.177 * 25.4)
    )
    assert spec.SHOULDER_CLEARANCE_MIN == pytest.approx(0.003 * 25.4)
    assert spec.HANDLE_SIDE_FLOAT_MAX == pytest.approx((0.1915 - 0.167) / 2.0 * 25.4)
    assert spec.CUP_FLOAT_MAX == pytest.approx((0.184 - 0.167) / 2.0 * 25.4)
    # End play from four printed lengths at title-block bands, none cut to a
    # measured stack: 2.035 - .280 - 1.900 + .175 = .030 +/-.020.
    assert spec.END_PLAY_NOMINAL == pytest.approx(0.030 * 25.4)
    assert spec.END_PLAY_RANGE == pytest.approx((0.010 * 25.4, 0.050 * 25.4))
    assert spec.END_PLAY_NOMINAL == pytest.approx(
        spec.SHOULDER_LENGTH - spec.RING_LENGTH - spec.HANDLE_OVERALL_LENGTH + spec.CUP_DEPTH
    )
    # The head is filed to the stack: .000-.015 below the rim with the handle
    # pushed onto the ring, never proud, whatever the ring, the oak and the
    # shoulder come to; the model's .140 head sits .005 below.
    assert spec.HEAD_FIT_RECESS == pytest.approx((0.0, 0.015 * 25.4))
    assert spec.HEAD_STACK == pytest.approx(0.145 * 25.4)
    assert spec.HEAD_STACK_TOL == pytest.approx(0.015 * 25.4)
    assert spec.HEAD_RECESS_NOMINAL == pytest.approx(0.005 * 25.4)
    assert spec.HEAD_LENGTH_FILED == pytest.approx((0.115 * 25.4, 0.160 * 25.4))
    assert spec.HEAD_AS_PARTED_MIN == pytest.approx(0.145 * 25.4)
    assert spec.HEAD_RECESS_ON_FLOOR_MAX == pytest.approx(0.065 * 25.4)
    # It clears the cup's bore by .014 on diameter at the worst stack.
    assert spec.HEAD_BORE_CLEARANCE_MIN == pytest.approx(0.014 * 25.4)
    # The shortest threaded section always spans the stock arm.
    assert spec.THREAD_LENGTH_MIN >= spec.ARM_STOCK_THICKNESS
    # The head retains the handle.
    assert spec.HEAD_DIA > spec.HANDLE_BORE_MAX


def test_thread_relief_sits_below_the_minor_with_a_45_degree_lead() -> None:
    # At the title block's .XXX band, the largest relief stays under the root.
    assert spec.RELIEF_DIA_MAX == pytest.approx(spec.RELIEF_DIA + 0.005 * 25.4)
    # Check under the deepest die-cut root in addition to the basic one (local
    # reviews of 747487c71 and 21bb244c5): 2A PD min 0.0925 in less 0.649519 P.
    assert spec.THREAD_MINOR_2A_MIN_EST == pytest.approx(
        (0.0925 - 0.649519 / 40.0) * 25.4, abs=1e-6
    )
    assert spec.THREAD_MINOR_2A_MIN_EST == pytest.approx(1.937, abs=1e-3)
    assert spec.RELIEF_DIA_MAX <= spec.THREAD_MINOR_2A_MIN_EST
    # The worst-case checks read the model band's limits (Codex P2 on #1139).
    assert spec.RELIEF_LEAD_LIMITS == pytest.approx(
        (spec.RELIEF_LEAD - spec.RELIEF_LEAD_TOL, spec.RELIEF_LEAD + spec.RELIEF_LEAD_TOL)
    )
    assert spec.RELIEF_END_STATION == pytest.approx(spec.SEAT_STATION + spec.RELIEF_WIDTH)
    # At or below the #4-40 external minor: the P/8-flat UN root
    # (2.845 - 1.299038 x 0.635 = Ø2.020) and the UNR-2A reference max
    # ((0.1114 - 1.226869 / 40) x 25.4 = Ø2.051).
    assert spec.THREAD_MINOR_BASIC_ROOT == pytest.approx(2.0201, abs=1e-4)
    assert spec.THREAD_MINOR_UNR_2A_MAX == pytest.approx(2.0505, abs=1e-4)
    assert spec.RELIEF_DIA_MAX <= spec.THREAD_MINOR_BASIC_ROOT
    # The lead tops out inside the Ø2.845 thread major, leaving a flat seat.
    assert spec.SEAT_FLAT_INNER_DIA == pytest.approx(spec.RELIEF_DIA + 2.0 * spec.RELIEF_LEAD)
    assert spec.SEAT_FLAT_INNER_DIA_MAX == pytest.approx(
        spec.RELIEF_DIA_MAX + 2.0 * spec.RELIEF_LEAD_LIMITS[1]
    )
    assert spec.SEAT_FLAT_INNER_DIA_MAX < spec.THREAD_MODEL_DIA
    # The seat on the arm face, from printed limits (local reviews of
    # 1f3067ef2, fbf82ad96, 21bb244c5 and aed772158): MHA-DT-06's tapped mouth
    # max, out to the smallest shoulder with its seat break, less the screw's
    # float off axis in the 2A/2B fit.  Under the title block's edge break on
    # both edges there would be almost none.
    assert spec.SEAT_CONTACT_INNER_DIA == spec.TAPPED_MOUTH_DIA_MAX
    assert spec.SEAT_CONTACT_OUTER_DIA_MIN == pytest.approx(
        spec.SHOULDER_DIA_MIN - 2.0 * spec.SEAT_EDGE_BREAK_MAX
    )
    assert spec.THREAD_FIT_OFFSET_MAX == pytest.approx((0.0991 - 0.0925) / 2.0 * 25.4)
    assert spec.SEAT_RADIAL_MIN == pytest.approx(
        (spec.SEAT_CONTACT_OUTER_DIA_MIN - spec.SEAT_CONTACT_INNER_DIA) / 2.0
        - spec.THREAD_FIT_OFFSET_MAX,
        abs=1e-4,
    )
    assert spec.SEAT_RADIAL_MIN >= 0.2
    # The Ø.172 shoulder (owner ruling 2026-12-02) keeps the seat at its
    # smallest .167 under the title block's own edge break: no tighter seat
    # break prints.
    assert spec.SEAT_EDGE_BREAK_MAX == edge_break_chamfer_mm(unit=spec.UNIT)
    assert spec.SEAT_RADIAL_MIN == pytest.approx(0.234, abs=5e-4)
    assert spec.SEAT_FLAT_ANNULUS_AREA == pytest.approx(
        math.pi / 4.0 * (spec.SHOULDER_DIA**2 - spec.TAPPED_MOUTH_DIA_MAX**2)
    )
    assert spec.SEAT_FLAT_ANNULUS_AREA_MIN == pytest.approx(
        math.pi / 4.0
        * (spec.SEAT_CONTACT_OUTER_DIA_MIN**2 - spec.SEAT_CONTACT_INNER_DIA**2)
    )
    # The one-piece screw goes in from the butt: nothing on the arm end of it
    # is larger than the bore it passes (local review of fbf82ad96).
    assert not hasattr(spec, "COLLAR_DIA")
    assert spec.SHOULDER_DIA_MAX < spec.HANDLE_BORE_MIN
    assert 0.0 < spec.SEAT_FLAT_ANNULUS_AREA_MIN < spec.SEAT_FLAT_ANNULUS_AREA
    # The neck is ~64 percent of the #4-40 tensile stress area (0.00604 in^2).
    assert spec.NECK_AREA == pytest.approx(math.pi / 4.0 * spec.RELIEF_DIA**2)
    assert spec.TENSILE_STRESS_AREA == pytest.approx(3.90, abs=0.01)
    assert spec.NECK_TO_STRESS_AREA == pytest.approx(0.64, abs=0.01)
    # The lead prints its three-place model dimension under the title block's
    # .XXX band (#2314), as do the relief width (.XX) and diameter (.XXX):
    # the floor past the longest lead keeps 1.5 #4-40 pitches (machinist
    # review of crank-v4-16; local review of 20dac9d3f).
    toleranced = {name for _, name in model_toleranced_dimensions(part)}
    assert not {"ReliefLead", "ReliefWidth", "ReliefDia"} & toleranced
    xx = printed_band_mm(2, unit=spec.UNIT)
    assert spec.RELIEF_WIDTH_MIN == pytest.approx(spec.RELIEF_WIDTH - xx)
    assert spec.RELIEF_FLOOR_MIN == pytest.approx(
        spec.RELIEF_WIDTH_MIN - spec.RELIEF_LEAD_LIMITS[1]
    )
    assert spec.RELIEF_FLOOR_MIN >= 1.5 * 25.4 / 40.0
    assert "ReliefLead" in spec.DRAWING_DIMENSIONS["ScrewProfile"]


def test_relief_lead_prints_its_model_band_with_words_only() -> None:
    # #2172 (Codjiflo round 2 on #2102): the limits came from spec constants
    # typed into a note, so a model-only edit left them behind.  The native
    # dimension prints the nominal and band; its callout carries words only.
    assert not hasattr(spec, "RELIEF_LEAD_NOTE")
    # Fan-out r2: "LEAD, INSIDE" read as a private phrase (rule 26); the
    # callout says in plain words what the lead stays inside.
    callout = notes.RELIEF_LEAD_CALLOUT
    assert callout.replace("\n", " ") == "X 45 DEG STAYS INSIDE MHA-DT-06 THREAD"
    assert spec.SEAT_FLAT_INNER_DIA_MAX < spec.THREAD_MODEL_DIA
    assert not re.search(r"\.\d", callout)
    for limit in spec.RELIEF_LEAD_LIMITS:
        assert spec.inch_text(limit, 3) not in callout
    assert max(map(len, callout.splitlines())) <= 18
    for retired in ("LEAD_PICK", "LEAD_NOTE_XY", "LEAD_NOTE_WIDTH"):
        assert not hasattr(drawing, retired)


def test_detail_a_fence_shows_the_lead_and_clears_the_side_view() -> None:
    # A detail imports only a dimension whose references it shows: both ends
    # of the lead (and the seat-face corner, for the reader) stand inside the
    # fence by its margin, and the fence stays above the axis.
    focus = drawing.DETAIL_FOCUS_MM
    reach = drawing.DETAIL_RADIUS_MM - drawing._FENCE_MARGIN_MM
    relief_r = spec.RELIEF_DIA / 2.0
    for point in (
        (spec.SEAT_STATION, relief_r + spec.RELIEF_LEAD),
        (spec.SEAT_STATION + spec.RELIEF_LEAD, relief_r),
        (spec.SEAT_STATION, spec.SHOULDER_DIA / 2.0),
    ):
        assert math.dist(focus, point) <= reach
    assert focus[1] > drawing.DETAIL_RADIUS_MM
    # On the 3:1 side view the fence stays right of the relief Ø's dimension
    # line on the floor.
    fence_radius = drawing.DETAIL_RADIUS_MM * drawing.SHEET_SCALE[0] / 1000.0
    fence_left = drawing._sheet_x(focus[0]) - fence_radius
    assert fence_left - drawing.SIDE_KEEP["ReliefDia"][0] >= 0.0005
    # The detail's own coordinates follow the side view's: +Z runs left.
    foot_x, foot_y = drawing._detail_xy(spec.SEAT_STATION + spec.RELIEF_LEAD, relief_r)
    start_x, start_y = drawing._detail_xy(spec.SEAT_STATION, relief_r + spec.RELIEF_LEAD)
    scale = drawing.DETAIL_SCALE[0] / drawing.DETAIL_SCALE[1]
    assert start_x - foot_x == pytest.approx(spec.RELIEF_LEAD * scale / 1000.0)
    assert start_y - foot_y == pytest.approx(spec.RELIEF_LEAD * scale / 1000.0)
    # The lead's block stands up-left of the circle: its dimension line over
    # the circle's top, its right edge left of the foot's extension line.
    text_x, text_y = drawing.DETAIL_KEEP["ReliefLead"]
    line_y = text_y - drawing.RELIEF_LEAD_LINE_DROP
    assert line_y - (drawing.DETAIL_CENTER[1] + drawing.DETAIL_CROP_RADIUS) >= 0.003
    assert foot_x - (text_x + drawing.RELIEF_LEAD_TEXT_WIDTH / 2.0) >= 0.003
    # The label hangs under the circle.
    assert drawing.DETAIL_LABEL_XY[0] == drawing.DETAIL_CENTER[0]
    assert drawing.DETAIL_LABEL_XY[1] < drawing.DETAIL_CENTER[1] - drawing.DETAIL_CROP_RADIUS
    # The letter stands left of the relief width's left extension line, over
    # the thread.
    assert drawing.DETAIL_LETTER_XY[0] < drawing.RELIEF_END_X
    assert drawing.DETAIL_LETTER_XY[1] > drawing.THREAD_TOP_Y


def test_engagement_meets_the_1_5d_rule_governed_by_the_stock_arm() -> None:
    # User ruling 2026-09-30: the #4-40 screw clears the policy's 1.5D rule at
    # the worst case, so the #8-32's U33b exception stays retired.
    assert spec.ENGAGEMENT_RULE_D == 1.5
    assert not hasattr(spec, "ENGAGEMENT_EXCEPTION_FLOOR_D")
    assert spec.ENGAGEMENT_FLOOR == pytest.approx(1.5 * 2.845)
    # The chamfer's partial threads are excluded: full thread reaches the
    # shortest section less the longest printed chamfer (Codex P2 on #1138).
    assert spec.FULL_THREAD_REACH_MIN == pytest.approx(
        spec.THREAD_LENGTH_MIN - spec.TIP_CHAMFER_MAX
    )
    # Nominal: the thread or the arm, whichever ends first, past the relief.
    assert spec.FULL_THREAD_NOMINAL == pytest.approx(
        min(spec.THREAD_LENGTH - spec.TIP_CHAMFER, spec.ARM_THICKNESS) - spec.RELIEF_WIDTH
    )
    # Thinnest stock 5/16-in arm (mill -0.004 in on a 1-in flat), less its
    # tapped exit break, past the widest printed relief.  The arm governs.
    assert spec.TAP_EXIT_BREAK == pytest.approx(geometry.EDGE_BREAK_MAX_MM)
    assert spec.ARM_STOCK_THICKNESS == pytest.approx(7.9375)
    assert spec.ARM_STOCK_THICKNESS_MIN == pytest.approx(7.8359)
    assert spec.FULL_THREAD_WORST == pytest.approx(
        min(spec.FULL_THREAD_REACH_MIN, spec.ARM_STOCK_THICKNESS_MIN - spec.TAP_EXIT_BREAK)
        - spec.RELIEF_WIDTH_MAX
    )
    assert spec.FULL_THREAD_WORST_DIAMETERS == pytest.approx(
        spec.FULL_THREAD_WORST / 2.845, abs=1e-4
    )
    assert spec.ENGAGEMENT_GOVERNED_BY == "arm"
    # Arm at the mill's thickest stock: the arm still governs.
    assert spec.ARM_PRINTED_THICKNESS_MAX == pytest.approx(
        geometry.ARM_STOCK_THICKNESS + 0.004 * 25.4
    )
    assert spec.FULL_THREAD_WORST_PRINTED_ARM == pytest.approx(
        min(spec.FULL_THREAD_REACH_MIN, spec.ARM_PRINTED_THICKNESS_MAX - spec.TAP_EXIT_BREAK)
        - spec.RELIEF_WIDTH_MAX
    )
    # The MHA-DT-32 review's own count: the shortest section less the widest
    # relief and 1.5 pitches of die run-in still spans the stock arm's
    # full-thread need.
    assert spec.THREAD_LENGTH_MIN - spec.RELIEF_WIDTH_MAX - 1.5 * spec.THREAD_PITCH >= (
        spec.FULL_THREAD_WORST
    )
    for engaged in (spec.FULL_THREAD_WORST, spec.FULL_THREAD_WORST_PRINTED_ARM):
        assert engaged >= spec.ENGAGEMENT_FLOOR
    # The 1.5 D rule itself is met, with no exception to record.
    assert spec.FULL_THREAD_WORST >= 1.5 * 2.845
    # User ruling 2026-09-29: the tip is filed flush at assembly.  Filing
    # removes the longest section less the thinnest arm at most, and even the
    # shortest full thread in the thickest stock arm still reaches the face
    # first.
    assert not hasattr(spec, "PROUD_INBOARD_MAX")
    assert spec.FILE_ALLOWANCE_MAX == pytest.approx(
        spec.THREAD_LENGTH_MAX - spec.ARM_STOCK_THICKNESS_MIN, abs=1e-4
    )
    assert spec.FILE_ALLOWANCE_MIN == pytest.approx(
        spec.FULL_THREAD_REACH_MIN - 8.0391, abs=1e-4
    )
    assert spec.FILE_ALLOWANCE_MIN > 0.0


def test_head_bearing_acceptance_accounts_for_running_offset() -> None:
    # The flat under-head annulus on the cup's floor: the smallest head less
    # its largest break, over the largest #15 hole plus its .005 MAX mouth
    # break, the head off-centre by its whole float in that hole; at least
    # .015 (coordinator, 2026-12-20).
    assert seat.HEAD_BEARING_RADIAL_CONCENTRIC_MIN == pytest.approx(
        ((spec.HEAD_DIA - spec.HEAD_DIA_TOL) - cup.FLOOR_HOLE_DIA_MAX) / 2.0
        - seat.HEAD_CHAMFER_LIMITS[1]
        - cup.FLOOR_HOLE_MOUTH_BREAK_MAX
    )
    assert seat.HEAD_BEARING_RADIAL_MIN == pytest.approx(
        seat.HEAD_BEARING_RADIAL_CONCENTRIC_MIN - spec.CUP_FLOAT_MAX
    )
    assert seat.HEAD_BEARING_RADIAL_MIN == pytest.approx(0.017 * 25.4)
    assert not hasattr(seat, "HEAD_WALL_CLEARANCE_WORST")


def test_thread_callout_names_the_size_but_not_the_title_block_class() -> None:
    assert spec.THREAD_CALLOUT == "#4-40 UNC"
    assert "2A" not in spec.THREAD_CALLOUT
    # The sheet prints it once, at the thread's leader, over the thread end's
    # centre statement (fan-out local repeat of e308920ca9, rule 11).
    assert notes.THREAD_NOTE == f"{spec.THREAD_CALLOUT}\nCENTRE OK"
    assert drawing.THREAD_NOTE is notes.THREAD_NOTE


def test_running_shoulder_carries_the_only_finish_symbol() -> None:
    assert len(spec.SURFACE_FINISHES) == 1
    control = spec.SURFACE_FINISHES[0]
    assert control.key == "pivot_shoulder"
    assert control.roughness_um == MACHINED_UM
    assert control.face.diameter_mm == spec.SHOULDER_DIA
    assert (
        spec.HEAD_LENGTH < control.face.contains_z_mm < spec.SEAT_STATION
    )


def test_modelled_volume_is_the_turned_body_less_the_slot() -> None:
    major_r = spec.THREAD_MODEL_DIA / 2.0
    relief_r = spec.RELIEF_DIA / 2.0
    lead, chamfer = spec.RELIEF_LEAD, spec.TIP_CHAMFER
    head = math.pi * (spec.HEAD_DIA / 2.0) ** 2 * spec.HEAD_LENGTH
    shoulder = math.pi * (spec.SHOULDER_DIA / 2.0) ** 2 * spec.SHOULDER_LENGTH
    relief = math.pi * relief_r**2 * spec.RELIEF_WIDTH

    def thread(length: float) -> float:
        return math.pi * major_r**2 * (length - spec.RELIEF_WIDTH)

    def tip(leg: float) -> float:
        return 2.0 * math.pi * (major_r - leg / 3.0) * (leg * leg / 2.0)

    # Pappus: the lead's corner triangle, centroid a third of its leg out
    # from the relief floor, stays; the tip chamfer's goes.
    lead_v = 2.0 * math.pi * (relief_r + lead / 3.0) * (lead * lead / 2.0)
    assert part.V_LEAD == pytest.approx(lead_v)
    # The head seat (#1757), integrated over thin axial slices: the head
    # break's ring goes, the under-head round's fill stays.
    shoulder_r, head_r = spec.SHOULDER_DIA / 2.0, spec.HEAD_DIA / 2.0
    r, c, steps = seat.UNDER_HEAD_RADIUS_MAX, seat.HEAD_CHAMFER, 4000
    dz = r / steps
    round_fill = sum(
        math.pi
        * ((shoulder_r + r - math.sqrt(r * r - ((k + 0.5) * dz) ** 2)) ** 2 - shoulder_r**2)
        * dz
        for k in range(steps)
    )
    dz = c / steps
    head_break = sum(
        math.pi * (head_r**2 - (head_r - c + (k + 0.5) * dz) ** 2) * dz
        for k in range(steps)
    )
    assert part.V_UNDER_HEAD_RADIUS == pytest.approx(round_fill, rel=1e-4)
    assert part.V_HEAD_CHAMFER == pytest.approx(head_break, rel=1e-6)
    seat_v = part.V_UNDER_HEAD_RADIUS - part.V_HEAD_CHAMFER
    assert part.V_BODY == pytest.approx(
        head + shoulder + relief + thread(spec.THREAD_LENGTH) + lead_v - tip(chamfer) + seat_v
    )
    # Filed flush with the arm, under the tip's edge break.
    installed = spec.INSTALLED_THREAD_LENGTH, spec.INSTALLED_TIP_CHAMFER
    assert part.turned_volume(*installed) == pytest.approx(
        head + shoulder + relief + thread(installed[0]) + lead_v - tip(installed[1]) + seat_v
    )
    assert part.V_INSTALLED == pytest.approx(part.turned_volume(*installed) - part.V_SLOT)
    # A 1.0 strip across a Ø6 circle: integrate the chord 2*sqrt(r^2 - y^2)
    # over |y| <= 0.5 independently of the closed form.
    steps = 10_000
    dy = 1.0 / steps
    chords = sum(
        2.0 * math.sqrt(9.0 - (-0.5 + (i + 0.5) * dy) ** 2) for i in range(steps)
    )
    assert part.slot_strip_area(3.0, 1.0) == pytest.approx(chords * dy, abs=1e-6)
    assert part.slot_strip_area(3.0, 1.0) < 1.0 * 6.0
    assert part.V_FINAL == pytest.approx(part.V_BODY - part.V_SLOT)


def test_side_view_stations_follow_the_model() -> None:
    scale = drawing.SHEET_SCALE[0]
    assert drawing.HEAD_FACE_X - drawing.TIP_X == pytest.approx(
        spec.OVERALL_LENGTH * scale / 1000.0
    )
    assert drawing.HEAD_FACE_X - drawing.UNDERHEAD_X == pytest.approx(
        spec.HEAD_LENGTH * scale / 1000.0
    )
    assert drawing.UNDERHEAD_X - drawing.SEAT_X == pytest.approx(
        spec.SHOULDER_LENGTH * scale / 1000.0
    )
    assert drawing.SEAT_X - drawing.RELIEF_END_X == pytest.approx(
        spec.RELIEF_WIDTH * scale / 1000.0
    )
    # Model +Z runs paper-left in *Right: tip left, head right.
    assert (
        drawing.TIP_X
        < drawing.RELIEF_END_X
        < drawing.SEAT_X
        < drawing.UNDERHEAD_X
        < drawing.HEAD_FACE_X
    )


def test_head_end_view_is_the_third_angle_right_view() -> None:
    assert drawing.END_CENTER[1] == drawing.SIDE_CENTER[1]
    head_radius = spec.HEAD_DIA * drawing.SHEET_SCALE[0] / 2000.0
    head_dia_text_x = drawing.SIDE_KEEP["HeadDia"][0]
    assert drawing.HEAD_FACE_X < head_dia_text_x < drawing.END_CENTER[0] - head_radius - 0.010


def test_shoulder_length_prints_with_its_end_play_function() -> None:
    # Owner ruling 2026-12-02 (Q40 B): a printed length, no fit-up note.
    assert notes.SHOULDER_LENGTH_CALLOUT == "SETS END PLAY\nOF MHA-DT-08"
    assert not hasattr(notes, "SHOULDER_LENGTH_NOTE")
    assert not hasattr(drawing, "DRAWING_NOTES")
    assert not hasattr(drawing, "NOTES_XY")
    # Rule 4: the shoulder's three-place size names its mates and its fit,
    # no number and no trial.
    assert notes.SHOULDER_FIT_CALLOUT == "RUNNING FIT IN\nMHA-DT-08, -34, -40"
    assert max(map(len, notes.SHOULDER_FIT_CALLOUT.splitlines())) <= 21
    assert not re.search(r"\d\.|\.\d|TRIAL|TURN", notes.SHOULDER_FIT_CALLOUT)
    # The head's diameter names what its places keep, words only; its length
    # is REF and its fit the requirement.
    assert notes.HEAD_DIA_CALLOUT == "CLEARS MHA-DT-40\nBORE"
    assert notes.HEAD_LENGTH_CALLOUT == (
        "FILE TO SUIT:\n.000-.015 BELOW\nMHA-DT-40 RIM,\nMHA-DT-08 PUSHED\nON MHA-DT-34"
    )
    for callout in (notes.HEAD_DIA_CALLOUT, notes.HEAD_LENGTH_CALLOUT):
        assert max(map(len, callout.splitlines())) <= 18


def test_sheet_placements_stay_inside_the_border() -> None:
    inner = (0.0127, 0.0127, 0.4191, 0.2667)  # ASME B landscape inner border
    title_block = (0.218, 0.065)  # x >= and y <=
    points = [
        drawing.SIDE_CENTER,
        drawing.END_CENTER,
        drawing.ISO_CENTER,
        drawing.THREAD_NOTE_XY,
        drawing.FINISH_SYMBOL,
        drawing.ISO_NOTE_XY,
        (drawing.TIP_X, drawing.SIDE_CENTER[1]),
        *drawing.SIDE_KEEP.values(),
        *drawing.END_KEEP.values(),
        *drawing.DETAIL_KEEP.values(),
        *drawing.DETAIL_B_KEEP.values(),
        drawing.DETAIL_CENTER,
        drawing.DETAIL_LABEL_XY,
        drawing.DETAIL_LETTER_XY,
        drawing.DETAIL_B_CENTER,
        drawing.DETAIL_B_LABEL_XY,
        drawing.DETAIL_B_LETTER_XY,
    ]
    for x, y in points:
        assert inner[0] < x < inner[2] and inner[1] < y < inner[3]
        assert not (x >= title_block[0] and y <= title_block[1])
    # Picks land on the features they annotate.  The thread callout's leader
    # tip lands on the full-thread portion, never on the relief groove.
    assert drawing.THREAD_START_X < drawing.THREAD_PICK[0] < drawing.RELIEF_END_X
    # The relief dimensions sit on the groove, the Ø below the profile and the
    # width above it, both above the first baseline row.
    for name in ("ReliefDia", "ReliefWidth"):
        assert drawing.RELIEF_END_X < drawing.SIDE_KEEP[name][0] < drawing.SEAT_X
    # The Ø stands on the floor, clear of the lead.
    lead_foot_x = drawing.SEAT_X - spec.RELIEF_LEAD * drawing.SHEET_SCALE[0] / 1000.0
    assert drawing.RELIEF_END_X < drawing.SIDE_KEEP["ReliefDia"][0] < lead_foot_x
    # Its offset text is centred on the anchor, so judge the rendered extent
    # (render-measured width), not the anchor: the left edge stands >= 3 mm
    # right of the seat-face extension line, the right edge clear of the
    # shoulder Ø's dimension line.
    text_x, text_y = drawing.RELIEF_DIA_TEXT_XY
    half = drawing.RELIEF_DIA_TEXT_WIDTH / 2.0
    assert (text_x - half) - drawing.SEAT_X >= 0.003
    assert (text_x + half) + 0.003 <= drawing.SIDE_KEEP["ShoulderDia"][0]
    # Failing control: 0f50950a anchored at floor + 6 mm, which run 69a2f961
    # rendered with the LEAD line starting ~10 mm LEFT of the seat face.
    assert (drawing.RELIEF_FLOOR_MID_X + 0.006 - half) - drawing.SEAT_X < 0.003
    # The leader runs down-right from the dimension line on the floor to the
    # underline's left end, passing >= 2 mm under the seat-face corner.
    left = text_x - half
    end_y = text_y - drawing.RELIEF_DIA_TEXT_UNDERLINE_DROP
    start_x, start_y = drawing.RELIEF_FLOOR_MID_X, drawing.SIDE_CENTER[1]
    t = (drawing.SEAT_X - start_x) / (left - start_x)
    leader_y_at_seat = start_y + t * (end_y - start_y)
    shoulder_bottom = 2.0 * drawing.SIDE_CENTER[1] - drawing.SHOULDER_TOP_Y
    assert shoulder_bottom - leader_y_at_seat >= 0.002
    # The block stays above the shoulder length's row.
    assert end_y - drawing.SIDE_KEEP["ShoulderLength"][1] >= 0.010
    # The slot value stands clear of its 3-mm-apart extension lines.
    assert drawing.END_KEEP["SlotWidth"][1] - drawing.END_CENTER[1] > 0.005
    assert (
        drawing.SIDE_KEEP["ThreadLength"][1] + 0.010
        < drawing.SIDE_KEEP["ReliefDia"][1]
        < 2.0 * drawing.SIDE_CENTER[1] - drawing.THREAD_TOP_Y  # below the thread
    )
    thread_half = spec.THREAD_MODEL_DIA * drawing.SHEET_SCALE[0] / 2000.0
    assert abs(drawing.THREAD_PICK[1] - drawing.SIDE_CENTER[1]) == pytest.approx(thread_half)
    assert drawing.SEAT_X < drawing.FINISH_PICK[0] < drawing.UNDERHEAD_X
    assert drawing.SEAT_X < drawing.CENTERLINE_PICK[0] < drawing.UNDERHEAD_X
    shoulder_dim_x = drawing.SIDE_KEEP["ShoulderDia"][0]
    assert drawing.SEAT_X < shoulder_dim_x < drawing.UNDERHEAD_X
    assert abs(drawing.CENTERLINE_PICK[0] - shoulder_dim_x) > 0.010
    assert abs(drawing.FINISH_PICK[0] - shoulder_dim_x) > 0.010


def test_printed_material_fits_one_title_block_line() -> None:
    """Farm 3591da7a: the 51-character material wrapped into the DRAWN PER row.
    Gooseneck measured the MATERIAL cell at 36 characters; the long form stays
    in material_specification."""
    row = _config.parts("dt-crank-handle-pivot-screw")
    assert len(str(row["material"])) <= 36
    assert "cold-finished" in str(row["material_specification"])


def test_assembly_seats_the_shoulder_on_the_arm_and_files_the_tip_flush() -> None:
    """#831 P1 (Codex PRRT_kwDOPHDy386lqC_R): MHA-DT-32 is inserted in the drive
    train with ArmSeat on the arm's outboard face.  User ruling 2026-09-29
    (ch11 p.14): its tip is filed flush with the arm's inboard face, so the
    drive train places the INSTALLED configuration (the MHA-DT-30 precedent)."""
    import build_dt_drive_train_assembly as assembly

    assert assembly.HANDLE_SCREW_Z0 + spec.SEAT_STATION == pytest.approx(
        assembly.CRANK_ARM_Z0
    )
    assert assembly.HANDLE_SCREW_TIP_Z == pytest.approx(assembly.CRANK_ARM_ORIGIN_Z)
    assert spec.INSTALLED_THREAD_LENGTH == pytest.approx(geometry.ARM_THICKNESS)
    assert spec.INSTALLED_TIP_CHAMFER == pytest.approx(spec.EDGE_BREAK_MAX_MM)
    assert assembly.HANDLE_SCREW_INSTALLED_CONFIG == spec.INSTALLED_CONFIG == "INSTALLED"


def test_installed_configuration_is_split_from_a_finished_default() -> None:
    assert _config.parts("dt-crank-handle-pivot-screw")["description"] == "CRANK HANDLE PIVOT SCREW"


def test_quarter_inch_arm_stock_fails_the_1_5d_rule(monkeypatch) -> None:
    # The arm stock governs the worst-case engagement: 1/4-in bar would leave
    # under 1.5D of full thread past the widest relief.
    # Executed as a separate, unregistered module: reloading the real one
    # would swap its band tuples for new objects under every importer
    # (test_fit_bands tracks them by identity).
    import importlib.util
    from fractions import Fraction

    assert spec.ENGAGEMENT_RULE_D == 1.5
    monkeypatch.setattr(geometry, "ARM_STOCK_THICKNESS_IN", Fraction(1, 4))
    monkeypatch.setattr(geometry, "ARM_STOCK_THICKNESS", 0.25 * 25.4)
    monkeypatch.setattr(geometry, "ARM_STOCK_THICKNESS_MIN", 0.246 * 25.4)
    probe_spec = importlib.util.spec_from_file_location("_quarter_inch_probe", spec.__file__)
    probe = importlib.util.module_from_spec(probe_spec)
    with pytest.raises(AssertionError, match="under the 1.5D rule"):
        probe_spec.loader.exec_module(probe)
    assert probe.ARM_STOCK_THICKNESS == pytest.approx(6.35)
    assert probe.FULL_THREAD_WORST == pytest.approx(
        0.246 * 25.4 - probe.TAP_EXIT_BREAK - probe.RELIEF_WIDTH_MAX
    )
    assert probe.FULL_THREAD_WORST < 1.5 * probe.THREAD_MODEL_DIA


def test_arm_interference_allowance_follows_the_thread_size() -> None:
    # _dt_drive_train_interference names the size instead of importing this
    # spec (its table stays off the handle specs); the allowance must still be
    # this thread's.
    import _dt_drive_train_interference as contracts
    from _hole_spec import TAP_DRILL_MM
    from _interference_common import smooth_annulus_limit_mm3

    pair = frozenset(("dt-crank-handle-pivot-screw-1", "dt-crank-arm-1"))
    assert contracts.ALLOWED_PAIRS[pair] == pytest.approx(
        smooth_annulus_limit_mm3(
            THREAD_MAJOR_MM[spec.THREAD_SIZE], TAP_DRILL_MM[spec.THREAD_SIZE], 7.0
        )
    )


def test_worst_engagement_clears_the_novice_margin_by_geometry() -> None:
    # Main 2026-09-25: reach >= 1.25D at the worst case by geometry; the
    # #4-40 (user ruling 2026-09-30) reaches the policy's 1.5D.
    assert spec.FULL_THREAD_WORST_DIAMETERS >= 1.5
    assert spec.RELIEF_WIDTH_MAX == pytest.approx(
        spec.RELIEF_WIDTH + printed_band_mm(2, unit=spec.UNIT)
    )


def test_station_reference_is_saved_hidden_and_imported_per_view() -> None:
    # #880: a reference sketch owns printed dimensions but no geometry, so the
    # part saves it hidden (no assembly instance renders it) and the drawing
    # shows it per view through _drawing_hidden_sketches to import them.
    assert "StationReference" in spec.DRAWING_DIMENSIONS


def _round_to_break_air(radius: float, leg: float) -> float:
    """Least gap from a corner's round to a mating 45-degree break, sampled.

    The round's corner sits at the origin with its faces along +x and -y;
    the mating part's broken edge is the line x - y = leg.
    """
    steps = 2000
    return min(
        (leg - ((radius - radius * math.cos(a)) - (-radius + radius * math.sin(a))))
        / math.sqrt(2.0)
        for a in (k * (math.pi / 2.0) / steps for k in range(steps + 1))
    )


def test_head_seat_breaks_clear_each_mating_corner_and_keep_a_bearing_flat() -> None:
    # The title block's inside corner (R.040 MAX) under the head would ride
    # the floor hole's mouth and stand the head off the floor by up to its
    # size, closing the .010 end play; R.004 MAX leaves .006.
    assert seat.UNDER_HEAD_RADIUS_BAND == (0.0, -seat.UNDER_HEAD_RADIUS_MAX)
    assert seat.UNDER_HEAD_RADIUS_MAX == pytest.approx(0.004 * 25.4)
    assert seat.END_PLAY_MIN_SEATED == pytest.approx(
        spec.END_PLAY_RANGE[0] - seat.UNDER_HEAD_RADIUS_MAX
    )
    assert seat.END_PLAY_MIN_SEATED > 0.0
    assert 0.040 * 25.4 > spec.END_PLAY_RANGE[0]
    # The head's .020 X 45 break at the .XXX row (.015-.025) clears the
    # cup floor's R.012 MAX corner with the head against the bore: the
    # spec's closed form is the sampled least.
    head_edge = _round_to_break_air(cup.INSIDE_CORNER_R_MAX, seat.HEAD_CHAMFER_LIMITS[0])
    assert head_edge == pytest.approx(seat.HEAD_EDGE_AIR_MIN, abs=1e-6)
    assert head_edge > 0.0
    assert not hasattr(seat, "HEAD_CHAMFER_TOL_TYPE")
    assert seat.HEAD_CHAMFER == pytest.approx(0.020 * 25.4)
    assert seat.HEAD_CHAMFER_LIMITS == pytest.approx((0.015 * 25.4, 0.025 * 25.4))


def test_head_seat_prints_native_limits_with_words_only_callouts() -> None:
    # The limits are the model dimensions' own (swTolMAX, swTolMIN); the
    # callouts name what each feature clears and carry no number.
    for callout in (notes.UNDER_HEAD_RADIUS_CALLOUT, notes.HEAD_CHAMFER_CALLOUT):
        assert "MHA-DT-40" in callout
        assert not re.search(r"\.\d", callout)


def test_detail_b_frames_the_head_seat_inside_the_sheet() -> None:
    focus_z, focus_r = drawing.DETAIL_B_FOCUS_MM
    for z, r in (
        drawing._ROUND_ON_SHOULDER,
        drawing._ROUND_ON_FACE,
        drawing._BREAK_ON_OD,
        drawing._BREAK_ON_FACE,
    ):
        assert math.hypot(z - focus_z, r - focus_r) < drawing.DETAIL_B_RADIUS_MM
    x, y = drawing.DETAIL_B_CENTER
    crop = drawing.DETAIL_B_CROP_RADIUS
    assert 0.0127 < x - crop and x + crop < 0.4191 and 0.0127 < y - crop
    # Clear of the bottom inner border (two-line label ~13 mm tall from top),
    # the title block, and detail A.
    assert drawing.DETAIL_B_LABEL_XY[1] - 0.014 > 0.0127
    assert x + crop < 0.218 or y - crop > 0.065
    ax, ay = drawing.DETAIL_CENTER
    assert math.hypot(x - ax, y - ay) > crop + drawing.DETAIL_CROP_RADIUS
    # Detail A's boundary stops short of the under-head callout's text, so no
    # line strikes "MHA-DT-08 FLOOR".
    text_x = drawing.DETAIL_B_KEEP["UnderHeadRadius"][0]
    text_left = text_x - drawing.UNDER_HEAD_RADIUS_TEXT_WIDTH / 2.0
    assert text_left - (ax + drawing.DETAIL_CROP_RADIUS) >= 0.003

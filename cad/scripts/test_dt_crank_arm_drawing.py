"""Offline contracts for the separate-hub crank-arm drawing."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

import build_dt_crank_arm as arm
import build_dt_drive_train_assembly as drive
import dt_crank_arm_notes as notes
import dt_crank_arm_spec as spec
import dt_crank_hub_geometry as geometry
import draw_dt_crank_arm as drawing
import _sprocket_seat_geometry as seat_geometry
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _hole_spec import THREAD_MAJOR_MM, drill_process
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-crank-arm.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/dt-crank-arm.pdf")
    assert drawing.PNG.as_posix().endswith("/png/dt-crank-arm_drawing.png")
    assert DRAWINGS_BY_NAME["dt_crank_arm"].script == Path(drawing.__file__).resolve()


def test_arm_is_a_matched_receiver_for_the_separate_hub() -> None:
    assert spec.ARM_WIDTH == geometry.ARM_WIDTH == pytest.approx(25.4)
    assert spec.ARM_THICKNESS == geometry.ARM_THICKNESS == pytest.approx(7.9375)
    assert spec.HUB_SEAT_DIA == geometry.HUB_SEAT_DIA == pytest.approx(0.76 * 25.4)
    assert spec.HALF_WIDTH == pytest.approx(12.7)
    # The arm bore is made first; the hub is turned to it for a slip fit
    # bonded with LOCTITE 638 (owner ruling 2026-11-24, fit audit question
    # 21), .0005-.003 in diametral; the arm's note names the bond.
    assert geometry.SEAT_SLIP_CLEARANCE == pytest.approx((0.0127, 0.0762))
    assert "LOCTITE 638" in spec.SEAT_PRESS_NOTE and "INTERFERENCE" not in spec.SEAT_PRESS_NOTE
    # Its inboard mouth carries the chamfer that clears the hub's shoulder
    # root (owner audit 2026-11-29), then the bond, by number.
    assert notes.HUB_SEAT_CALLOUT.splitlines()[0] == ".010 X 45\u00b0 FAR SIDE"
    assert "BONDED" in notes.HUB_SEAT_CALLOUT and "MHA-DT-31" in notes.HUB_SEAT_CALLOUT
    assert len(notes.HUB_SEAT_CALLOUT.splitlines()) == 3
    assert "5/32 DRILL" in notes.SEAM_CALLOUT and "REAM" not in notes.SEAM_CALLOUT
    assert not hasattr(spec, "SHAFT_BORE_DIA")
    assert not hasattr(spec, "PIN_HOLE_SPEC")


def test_seam_pin_note_prints_its_bond_clearance_inside_638s_gap() -> None:
    # Machinist review r1 (farm run 20261124T110807008Z): the drilled bonded
    # seat prints its diametral clearance (rule 23), at least .001 wide
    # (rule 4) and inside LOCTITE 638's largest gap.
    low, high = (value / 25.4 for value in spec.SEAM_BOND_CLEARANCE_MM)
    assert (low, high) == pytest.approx((-0.0003, 0.0039))
    assert high - low >= 0.001
    assert spec.SEAM_BOND_CLEARANCE_MM[1] <= 0.25
    assert spec.SEAM_BOND_CLEARANCE_TEXT == ".0003 INTERFERENCE TO .004 CLEARANCE"
    assert "-" not in spec.SEAM_BOND_CLEARANCE_TEXT  # never a negative clearance
    assert spec.SEAM_BOND_CLEARANCE_TEXT in spec.SEAM_NOTE
    assert "MHA-DT-VN-59" in spec.SEAM_NOTE and "LOCTITE 638" in spec.SEAM_NOTE
    # The seam's location prints REF here; the note names the sheet that
    # prints it (MHA-DT-31's .38 station), never a bare "WITH MHA-DT-31".
    assert "PER MHA-DT-31" in spec.SEAM_NOTE


def test_axial_seam_key_is_six_oclock_and_the_cut_pin_seats_flush() -> None:
    assert spec.AXIAL_PIN_DIA == geometry.AXIAL_PIN_DIA == pytest.approx(5 / 32 * 25.4)
    # The seam runs deeper than the cut pin at every printed limit, and stops
    # inside the thinnest arm.
    band = geometry.GENERAL_2PL_TOL_MM
    assert spec.SEAM_DEPTH - band >= geometry.AXIAL_PIN_LENGTH + band - 1e-9
    assert spec.SEAM_DEPTH + band < geometry.ARM_STOCK_THICKNESS_MIN
    assert spec.AXIAL_PIN_X == geometry.AXIAL_PIN_RADIUS_FROM_AXIS == spec.HUB_SEAT_DIA / 2.0
    assert spec.AXIAL_PIN_Y == 0.0
    assert drive.CRANK_HUB_PIN_ORIGIN == pytest.approx(
        [drive.X_CRANK, drive.Y_CRANK - spec.AXIAL_PIN_X, drive.CRANK_FACE_Z]
    )
    assert drive.CRANK_HUB_PIN_ROWS == drive.IDENTITY


def test_spec_is_the_single_source_of_the_marked_dimension_set() -> None:
    assert arm.DRAWING_DIMENSIONS is spec.DRAWING_DIMENSIONS
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    kept = set(drawing.FRONT_KEEP)
    assert kept == marked
    assert set(drawing.DIMENSION_CALLOUTS) == {"HubSeatDia"}
    assert drawing.DIMENSION_CALLOUTS["HubSeatDia"] == notes.HUB_SEAT_CALLOUT
    assert not hasattr(drawing, "TOP_KEEP")  # the seam callout replaced the view


def test_reference_dimensions_remain_model_owned() -> None:
    assert spec.DRAWING_DIMENSIONS["StationReference"] == {
        "PivotStation",
        "AnchorStation",
        "AnchorOffset",
        "AxisFromEdge",
        "Width",
    }
    assert spec.DRAWING_DIMENSIONS["HubSeatProfile"] == {"HubSeatDia"}
    assert spec.HALF_WIDTH - spec.ANCHOR_SCREW_Y == pytest.approx(2.794)  # .110
    assert spec.ARM_END_X + spec.HALF_WIDTH == pytest.approx(100.33)  # 3.95
    # The axis from the top edge: half the bar at the title block's .XX, its
    # station between the anchor tap and the pivot; the hub-seat cheek still
    # holds the wall target with the axis off centre by that band.
    assert spec.HALF_WIDTH == pytest.approx(12.7)
    assert spec.ANCHOR_SCREW_X < spec.AXIS_FROM_EDGE_STATION_X < spec.ARM_C2C
    assert spec.ARM_CHEEK_OFF_CENTRE_WORST_MM == pytest.approx(
        geometry.ARM_CHEEK_WORST_MM
        - geometry.GENERAL_2PL_TOL_MM
        - geometry.ARM_WIDTH_STOCK_MINUS / 2.0
    )
    assert spec.ARM_CHEEK_OFF_CENTRE_WORST_MM >= geometry.WALL_TARGET_MM


def test_handle_end_is_a_semicircle_about_the_pivot() -> None:
    # User ruling 2026-09-29 (ch11 p.14 re-check): both ends are R.50 caps
    # concentric with their holes; the crank radius is 2.95 in.
    assert spec.ARM_C2C == pytest.approx(74.93)
    assert spec.END_RADIUS == pytest.approx(spec.HALF_WIDTH)
    assert spec.ARM_END_X == pytest.approx(87.63)
    assert spec.DRAWING_DIMENSIONS["ArmOutline"] == {"BossRadius", "EndRadius"}
    assert not hasattr(spec, "SQUARE_END_OVERHANG")
    assert spec.DRAWING_REFERENCE_PRECISION == {
        "overall length reference": 2,
        "seam station reference": 2,
    }


def test_punch_and_seam_operations_are_callouts_not_fake_dimensions() -> None:
    general = spec.DRAWING_NOTES
    assert "O'CLOCK" not in general
    # The pin hole's ream, mate, pin and permanent pair ride one numbered
    # note, and its own callout flags it (rule 7), in plain words (rule 26).
    pin_notes = [line for line in general.splitlines() if line[:1].isdigit()
                 and "AT ASSEMBLY PER MHA-DT-31" in line]
    assert len(pin_notes) == 1
    assert "MHA-DT-VN-59" in general and "SEAM" not in general
    assert f"SEE NOTE {pin_notes[0].split('.')[0]}" in notes.SEAM_CALLOUT
    assert "DIMPLE" not in general
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    # The punch witness prints its location, never a size (machinist review
    # 2026-10-27: "LOCATE BY EYE" gave none).
    assert {name for name in marked if "Fiducial" in name} == {"FiducialX", "FiducialY"}
    assert all("AxialPin" not in name for name in marked)


def test_sheet_uses_imported_part_precision_and_no_gdt() -> None:
    assert drawing.SHEET_SCALE == (2.0, 1.0)
    assert spec.ISOMETRIC_VIEW_NOTE == "ISOMETRIC VIEW SCALE 1:1"
    assert set(spec.DRAWING_PRECISION_BY_NAME) == set().union(
        *spec.DRAWING_DIMENSIONS.values()
    )
    assert {
        name: places
        for name, places in spec.DRAWING_PRECISION_BY_NAME.items()
        if places != 2
    } == {"AnchorOffset": 3}
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS
    # Every other dimension takes the title block's .XX; none carries its own band.
    assert model_toleranced_dimensions(arm) == {}
    assert spec.SURFACE_FINISHES == ()
    assert not hasattr(spec, "GEOMETRIC_TOLERANCES_MM")


def test_anchor_callout_defers_thread_class_to_title_block() -> None:
    class NativeCallout:
        definition = "<hw-threaddesc> <hw-threadclass> <HOLE-DEPTH> <hw-threaddepth>"

        def GetText(self, part: int) -> str:
            assert part == 5
            return self.definition

        def SetText(self, part: int, text: str) -> None:
            assert part == 1
            self.definition = text

    callout = NativeCallout()
    drawing._omit_title_block_thread_class(callout)
    assert callout.definition == "<hw-threaddesc> <HOLE-DEPTH> <hw-threaddepth>"
    with pytest.raises(ValueError):
        drill_process(spec.ANCHOR_HOLE_SPEC)


def test_assembly_keeps_common_face_and_established_inboard_stations() -> None:
    assert drive.CRANK_FACE_Z == -183.0
    assert drive.CRANKSHAFT_Z0 == drive.CRANK_HUB_Z0 == drive.CRANK_ARM_Z0 == -183.0
    assert drive.CRANK_ARM_ORIGIN_Z == pytest.approx(-183.0 + spec.ARM_THICKNESS)
    # MHA-DT-09 stands at the hub's .53 station from its faced outboard end.
    assert drive.CRANK_PIN_Z == pytest.approx(-183.0 + 13.462)
    # The hub rear reaches the removable: the 1.100 hub's 0.930 air to its
    # front face (owner ruling 2026-11-29, #3902).
    assert drive.CRANK_HUB_REAR_Z == pytest.approx(-183.0 + 27.94)
    assert (
        seat_geometry.BAND_FRONT_Z - drive.CRANK_HUB_REAR_Z
        == pytest.approx(0.930)
    )
    # Owner ruling D1 (2026-10-15): the shaft end stands proud of the pinion's
    # north face by the spec's stack, past the match-drilled pin.
    import dt_crank_pinion_spec
    import dt_crankshaft_spec

    shaft_end = drive.CRANKSHAFT_Z0 + dt_crankshaft_spec.SHAFT_LENGTH
    proud = shaft_end - (drive.PINION_Z0 + drive.PINION_OVERALL_LENGTH)
    least, most = dt_crankshaft_spec.SHAFT_END_PROUD_RANGE
    assert 0.0 <= least <= proud <= most
    assert shaft_end > drive.PINION_PIN_Z + dt_crank_pinion_spec.PIN_DIA / 2.0


def test_stock_anchor_clamps_the_chain_end_link_without_bottoming() -> None:
    import _mcmaster_3603t354 as jack_chain
    import dt_vn_keeper_chain_screw_spec as screw
    import dt_vn_keeper_chain_spec as chain

    wire_front = drive.ANCHOR_EYE_Z - jack_chain.WIRE_DIA / 2.0
    wire_back = drive.ANCHOR_EYE_Z + jack_chain.WIRE_DIA / 2.0
    assert drive.ANCHOR_HEAD_Z == pytest.approx(wire_front)
    assert drive.CRANK_ARM_Z0 - wire_back == pytest.approx(chain.ANCHOR_AIR)
    assert chain.ANCHOR_AIR >= 0.0
    insertion = drive.ANCHOR_HEAD_Z + screw.SHANK_LEN - drive.CRANK_ARM_Z0
    assert insertion == pytest.approx(
        screw.SHANK_LEN - jack_chain.WIRE_DIA - chain.ANCHOR_AIR
    )
    assert drive.ANCHOR_THREAD_ENGAGEMENT == pytest.approx(insertion)
    # Tapped THRU the stock bar (drawing-guidelines.md rule 17 (walls and webs), W7): no drill point, no bottom, and
    # the tip stays inside the inboard face.
    assert spec.ANCHOR_HOLE_SPEC.end == "through_all"
    assert spec.ANCHOR_HOLE_SPEC.size == screw.THREAD == "#2-56"
    assert 1.5 * screw.SHANK_DIA < insertion < spec.ARM_THICKNESS
    assert drive.ANCHOR_TIP_RESERVE == pytest.approx(spec.ARM_THICKNESS - insertion)


def test_anchor_tap_holds_the_wall_floor_to_its_edge() -> None:
    # Owner ruling 2026-11-08 (#2144 item 9.2): the screw stands .110 from the
    # edge; its .XXX offset band and the bar's mill minus each take the edge
    # in, and the #2-56 major's wall holds the .060 floor at the lesser.
    band = 0.005 * 25.4
    mill = spec.ARM_WIDTH_STOCK_MINUS / 2.0
    assert spec.ANCHOR_EDGE_DIST_MIN == pytest.approx(spec.ANCHOR_EDGE_DIST - max(band, mill))
    assert spec.ANCHOR_EDGE_DIST_MAX == pytest.approx(spec.ANCHOR_EDGE_DIST + band)
    wall = spec.ANCHOR_EDGE_DIST_MIN - THREAD_MAJOR_MM["#2-56"] / 2.0
    assert spec.ANCHOR_TAP_WALL_MIN == pytest.approx(wall)
    assert WALL_FLOOR_MM <= wall < WALL_TARGET_MM


def test_chain_end_link_stays_on_the_face_and_its_standing_eye_past_the_edge() -> None:
    import _mcmaster_3603t354 as jack_chain

    # The modelled eye's outer radius stays inside the nearest printed edge.
    assert jack_chain.EYE_ID / 2.0 + jack_chain.WIRE_DIA <= spec.ANCHOR_EDGE_DIST_MIN
    # The standing eye's wire meets the face plane past the farthest edge,
    # for the modelled eye and the largest published one.
    for eye_id in (jack_chain.EYE_ID, jack_chain.EYE_ID_MAX):
        outer_r = eye_id / 2.0 + jack_chain.WIRE_DIA
        reach = (jack_chain.INSIDE_LENGTH - eye_id) - math.sqrt(
            outer_r**2 - (jack_chain.WIRE_DIA / 2.0) ** 2
        )
        assert reach == pytest.approx(spec.standing_eye_face_reach(eye_id))
        assert reach >= spec.ANCHOR_EDGE_DIST_MAX


def test_part_registry_retains_make_critical_properties() -> None:
    import _config

    part = _config.parts("dt-crank-arm")
    assert part["number"] == "MHA-DT-06"
    assert part["material"] == part["material_specification"]
    assert part["finish"]
    assert int(part["quantity"]) == 1


def test_notes_and_seat_callout_stay_inside_their_sheet_regions() -> None:
    # ~2.5 mm per character at the sheet's note height (measured on the
    # 5b164b70 render, where the old two-line callout ran off the border).
    char_w = 0.0025
    lines = spec.DRAWING_NOTES.splitlines()
    assert len(lines) <= 4
    assert 0.016 + max(len(line) for line in lines) * char_w < 0.218  # title block
    seat_x = drawing.FRONT_KEEP["HubSeatDia"][0]
    half = max(len(line) for line in notes.HUB_SEAT_CALLOUT.splitlines()) * char_w / 2
    assert seat_x - half > 0.0128 + 0.003  # inner border plus air


def test_hub_end_callouts_stand_in_a_row_without_crossing_leaders() -> None:
    char_w = 0.0026  # measured on the U29 render
    scale = drawing.SHEET_SCALE[0] / 1000.0
    # The seam pick lies on the arm's half of the MHA-DT-VN-59 circle.
    seam_x = drawing._sheet_x(spec.AXIAL_PIN_X)
    x, y = drawing.SEAM_EDGE_PICK
    r = spec.AXIAL_PIN_DIA / 2.0 * scale
    assert (x - seam_x) ** 2 + (y - drawing.FRONT_CENTER[1]) ** 2 == pytest.approx(r**2)
    assert x > seam_x
    # Seat block (centred on its keep) ends left of the seam leader, which
    # drops from the seam block's left end to the pick; the anchor offset
    # dimension stands between that leader and the anchor tap.
    seat_x = drawing.FRONT_KEEP["HubSeatDia"][0]
    seat_right = seat_x + max(map(len, notes.HUB_SEAT_CALLOUT.splitlines())) * char_w / 2
    leader_x = min(drawing.SEAM_CALLOUT_XY[0], x)
    assert seat_right + 0.002 < leader_x
    anchor_x = drawing._sheet_x(spec.ANCHOR_SCREW_X)
    assert max(drawing.SEAM_CALLOUT_XY[0], x) < drawing.FRONT_KEEP["AnchorOffset"][0] < anchor_x
    seam_right = drawing.SEAM_CALLOUT_XY[0] + max(
        len(line) for line in notes.SEAM_CALLOUT.splitlines()
    ) * char_w
    assert seam_right < drawing.ANCHOR_CALLOUT_XY[0] or (
        drawing.ANCHOR_CALLOUT_XY[1] < drawing.SEAM_CALLOUT_XY[1] - 0.020
    )


def test_hub_seat_leader_lands_near_side_clear_of_r127_and_the_centre() -> None:
    # Eye pass of w15-301f4bf4e (and the 2026-09-23 review): with both arrows
    # the Ø19.5 leader ran from its text through the bore centre to the far
    # rim, crossing R12.7's leader at the centre. Near-side, one arrow lands
    # on the rim along the ray from the centre toward the text.
    import math

    import _drawing_leaders as leaders

    cx, cy = drawing.BORE_CENTER
    r = spec.HUB_SEAT_DIA * drawing.SHEET_SCALE[0] / 2000.0
    assert drawing.HUB_SEAT_KEEP_OUT == pytest.approx(r / 2.0)
    tx, ty = drawing.FRONT_KEEP["HubSeatDia"]
    assert tx < cx and ty > cy + r  # above the bore, left of its centre
    angle = math.atan2(ty - cy, tx - cx)
    near = (cx + r * math.cos(angle), cy + r * math.sin(angle))
    far = (cx - r * math.cos(angle), cy - r * math.sin(angle))
    radius = [(drawing.FRONT_KEEP["BossRadius"], (cx, cy))]
    old = [((tx, ty), far)]
    new = [((tx, ty), near)]
    assert leaders.distance_to_point(old[0], (cx, cy)) < drawing.HUB_SEAT_KEEP_OUT
    landing = {"HubSeatDia": drawing.HUB_SEAT_LANDING, "BossRadius": drawing.BOSS_RADIUS_LANDING}
    leaders.assert_leaders_clear(
        {"HubSeatDia": new, "BossRadius": radius},
        centre=(cx, cy),
        keep_out={"HubSeatDia": drawing.HUB_SEAT_KEEP_OUT},
        lands_within=landing,
        label="hub seat layout",
    )
    assert drawing.HUB_SEAT_LANDING[0] <= r <= drawing.HUB_SEAT_LANDING[1]


def test_hub_seat_keeps_its_printed_band_under_the_fit_note() -> None:
    # The 2026-09-23 review printed the bore as a reference so the note alone
    # governed.  Main 2026-09-25 (U29 follow-up): the bore is made first, so
    # its printed band is the cheek's real limit and stays printed; the note states
    # the fit MHA-DT-31 is turned to (drawing-guidelines.md rule 4 (tighten only for function, and name the mate): retained limits still apply).
    assert spec.DRAWING_PRECISION["HubSeatProfile"]["HubSeatDia"] == 2


def test_no_front_dimension_text_sits_on_the_arm() -> None:
    # 2026-09-23 review: 8.2 sat inside the silhouette, between the top edge
    # and the 4-40 tap. It now reads above the top edge; the sheet-side check
    # reads every front text back.
    import _drawing_leaders as leaders

    x0, y0, x1, y1 = drawing.ARM_SILHOUETTE
    assert (x0, x1) == pytest.approx((drawing._sheet_x(-spec.HALF_WIDTH), drawing._sheet_x(spec.ARM_END_X)))
    assert y1 - y0 == pytest.approx(spec.ARM_WIDTH * drawing.SHEET_SCALE[0] / 1000.0)
    assert leaders.points_inside(list(drawing.FRONT_KEEP.values()), drawing.ARM_SILHOUETTE) == []
    assert leaders.points_inside([(0.106, drawing.FRONT_CENTER[1] + 0.017)], drawing.ARM_SILHOUETTE)
    ax, ay = drawing.FRONT_KEEP["AnchorOffset"]
    assert ay >= y1 + 0.006  # clear above the top edge


def test_handle_pivot_is_tapped_for_the_mha139_screw_with_a_2mm_web() -> None:
    assert spec.HANDLE_PIVOT_HOLE_SPEC.kind == "tapped"
    import dt_crank_handle_pivot_screw_spec as screw

    # User ruling 2026-09-30: the handle pivot screw is #4-40 (after #6-32
    # left the Ø4 shoulder no seat, local review of fbf82ad96).
    assert spec.HANDLE_PIVOT_HOLE_SPEC.size == screw.THREAD_SIZE == "#4-40"
    assert spec.HANDLE_PIVOT_HOLE_SPEC.end == "through_all"
    assert spec.PIVOT_END_WEB_NOMINAL == pytest.approx(12.7 - 2.845 / 2.0)
    assert spec.PIVOT_END_WEB_WORST >= WALL_TARGET_MM


def test_station_reference_is_saved_hidden_and_imported_per_view() -> None:
    # #880: a reference sketch owns printed dimensions but no geometry, so the
    # part saves it hidden (no assembly instance renders it) and the drawing
    # shows it per view through _drawing_hidden_sketches to import them.
    assert "StationReference" in spec.DRAWING_DIMENSIONS


def test_arm_states_no_engagement_exception_for_the_4_40_pivot() -> None:
    # The #4-40 handle pivot (user ruling 2026-09-30) meets the 1.5D rule, so
    # the tapped arm no longer states the #8-32's named exception.
    assert not hasattr(spec, "PIVOT_ENGAGEMENT_NOTE")
    assert "THREAD ENGAGEMENT" not in spec.DRAWING_NOTES
    assert spec.STOCK_NOTE in spec.DRAWING_NOTES.splitlines()
    # The tapped mouth's limit (MHA-DT-32 shoulder seat, local review of
    # fbf82ad96) rides the pivot's own callout, not a general note (#984 r1).
    assert "MOUTH" not in spec.DRAWING_NOTES


def test_fiducial_callout_attaches_on_the_punched_mark_rim() -> None:
    # #984 review r2/r3: the fiducial is flagged at the mark, not in a note.
    assert "FIDUCIAL" not in spec.DRAWING_NOTES
    scale = drawing.SHEET_SCALE[0] / 1000.0
    cx = drawing._sheet_x(spec.FIDUCIAL_X)
    cy = drawing.FRONT_CENTER[1] + spec.FIDUCIAL_Y * scale
    x, y = drawing.FIDUCIAL_EDGE_PICK
    r = spec.FIDUCIAL_MODEL_DIA / 2.0 * scale
    assert (x - cx) ** 2 + (y - cy) ** 2 == pytest.approx(r**2)
    # The note stands above the arm's top edge, left of the hub-seat leader.
    assert drawing.FIDUCIAL_CALLOUT_XY[1] > drawing.ARM_SILHOUETTE[3]
    assert drawing.FIDUCIAL_CALLOUT_XY[0] < cx
    # Its right end stays left of the mark (iter 1 of the 2026-10-27 fix: a
    # wider block sent the leader down-left through the FiducialX text).
    char_w = 0.0027  # measured on the 5bca52e13 render
    # A SolidWorks symbol token prints as one character.
    rows = notes.FIDUCIAL_CALLOUT.replace("<MOD-DIAM>", "\u00d8").splitlines()
    width = max(map(len, rows)) * char_w
    assert drawing.FIDUCIAL_CALLOUT_XY[0] + width + 0.005 < cx
    # Both ordinates draw their arrows inside their witnesses, so neither
    # line runs out under the punch-mark or hub-seat leader (farm iter 2).
    assert drawing.ARROWS_INSIDE == ("FiducialX", "FiducialY")


def test_fiducial_is_located_from_the_seat_axis_not_by_eye() -> None:
    # Machinist review 2026-10-27: the callout said where only in words.  The
    # mark prints two ordinates from the hub-seat axis at the title block's
    # .XX.  codjiflo P2 on #2005: the flat face is judged at the printed worst
    # case, the seat bore at its upper limit and the boss end at its lower
    # limit, each less its .010 edge break.
    band, break_ = 0.254, 0.254
    seat_upper = 19.304 + band  # 19.4 prints .76
    face = (seat_upper / 2.0 + break_, spec.HALF_WIDTH - band - break_)
    assert spec.FIDUCIAL_FACE_RADII == pytest.approx(face)
    assert spec.FIDUCIAL_Y == -spec.FIDUCIAL_X == pytest.approx(7.874)  # .31
    # Anywhere in the ordinates' square .XX band the centre stays on that face.
    inner, outer = spec.FIDUCIAL_RADIAL_LIMITS
    assert inner == pytest.approx(math.sqrt(2.0) * (7.874 - band))
    assert outer == pytest.approx(math.sqrt(2.0) * (7.874 + band))
    assert face[0] < inner < outer < face[1]
    # Both ordinate texts stand off the part, the Y left of the boss end.
    import _drawing_leaders as leaders

    texts = [drawing.FRONT_KEEP["FiducialX"], drawing.FRONT_KEEP["FiducialY"]]
    assert leaders.points_inside(texts, drawing.ARM_SILHOUETTE) == []
    assert drawing.FRONT_KEEP["FiducialY"][0] < drawing.ARM_SILHOUETTE[0]
    # The boss radius no longer reads along the axis, where its leader would
    # lie on the witness Y's extension line from the bore centre.
    assert drawing.FRONT_KEEP["BossRadius"][1] < drawing.ARM_SILHOUETTE[1]


def _thinnest_accepted_arm() -> float:
    """The thinnest MHA-DT-06 an inspector reading this sheet would accept.

    A toleranced 8.0 takes the title block's .X band. A reference (8.0) under
    the "AS SUPPLIED" stock line leaves the bar's own mill tolerance.
    """
    assert "Thickness" in spec.STOCK_FRACTION_DIMENSIONS
    return geometry.ARM_STOCK_THICKNESS_MIN


def test_engagement_rule_holds_at_the_thinnest_accepted_arm() -> None:
    # Codex #892 (PRRT_kwDOPHDy386mMvsy): at a printed 8.0 +/-0.8 an arm
    # accepted at 7.2 would leave min(9.1, 7.2 - 0.25) - 2.3 = 4.65 = 1.33D,
    # under the 1.5D rule; the stock reference keeps it at 1.51D.
    import dt_crank_handle_pivot_screw_spec as screw

    thinnest = _thinnest_accepted_arm()
    worst = (
        min(screw.FULL_THREAD_REACH_MIN, thinnest - screw.TAP_EXIT_BREAK)
        - screw.RELIEF_WIDTH_MAX
    )
    assert worst >= screw.ENGAGEMENT_FLOOR, (thinnest, worst / screw.THREAD_MODEL_DIA)
    # The spec's worst case is the thinnest accepted arm's.
    assert screw.FULL_THREAD_WORST == pytest.approx(worst)


def test_arm_stock_sizes_print_as_supplier_fractions() -> None:
    # The stock line governs width and thickness (the U41 platform
    # precedent), so neither takes a title-block band.
    assert spec.STOCK_FRACTION_DIMENSIONS == {
        "Width": spec.ARM_WIDTH,
        "Thickness": spec.ARM_THICKNESS,
    }
    for value_mm in spec.STOCK_FRACTION_DIMENSIONS.values():
        sixteenths = value_mm / 25.4 * spec.STOCK_FRACTION_DENOMINATOR
        assert sixteenths == pytest.approx(round(sixteenths))
    # The thickness is dimensioned across the side view's two faces.
    (x0, y0), (x1, y1) = drawing.THICKNESS_PICKS
    assert y0 == y1 == drawing.RIGHT_CENTER[1]
    assert (x1 - x0) * 1000.0 == pytest.approx(spec.ARM_THICKNESS * drawing.SHEET_SCALE[0])


# The SolidWorks face inventory (``<dashed>.faces.json``, metres) of the part
# as built at origin/main ad92cf646d: identity, parameters, outward normal
# and box per face, in the exporter's FaceGeometry form.
_ARM_FACES = (
    (4002, (0.0, 0.0, 0.0079375, 0.0, 0.0, -1.0, 0.0127), None, (-0.0127, -0.0127, 0.0, 0.0, 0.0127, 0.0079375)),
    (4001, (0.0, 0.0, 1.0, 0.0, 0.0, 0.0), (0.0, 0.0, -1.0), (-0.0127, -0.0127, 0.0, 0.08763, 0.0127, 0.0)),
    (4001, (0.0, 0.0, 1.0, 0.0, 0.0, 0.0079375), (0.0, 0.0, 1.0), (-0.0127, -0.0127, 0.0079375, 0.08763, 0.0127, 0.0079375)),
    (4002, (0.0, 0.0, -0.02, 0.0, 0.0, 1.0, 0.009652), None, (-0.009652, -0.009652, 0.0, 0.009652, 0.009652, 0.0079375)),
    (4001, (0.0, 0.0, 1.0, -0.007874, 0.007874, 0.0077375), (0.0, 0.0, 1.0), (-0.008274, 0.007474, 0.0077375, -0.007474, 0.008274, 0.0077375)),
    (4002, (-0.007874, 0.007874, 0.0077375, 0.0, 0.0, 1.0, 0.0004), None, (-0.008274, 0.007474, 0.0077375, -0.007474, 0.008274, 0.0079375)),
    (4001, (0.0, 1.0, 0.0, 0.0, -0.0127, 0.0079375), (0.0, -1.0, 0.0), (0.0, -0.0127, 0.0, 0.07493, -0.0127, 0.0079375)),
    (4001, (0.0, -1.0, 0.0, 0.07493, 0.0127, 0.0079375), (0.0, 1.0, 0.0), (0.0, 0.0127, 0.0, 0.07493, 0.0127, 0.0079375)),
    (4001, (0.0, 0.0, 1.0, 0.009652, 0.0, 0.0036195), (0.0, 0.0, 1.0), (0.009448, -0.0019844, 0.0036195, 0.0116364, 0.0019844, 0.0036195)),
    (4002, (0.009652, 0.0, 0.0036195, 0.0, 0.0, 1.0, 0.0019844), None, (0.009448, -0.0019844, 0.0036195, 0.0116364, 0.0019844, 0.0079375)),
    (4002, (0.020066, 0.009906, 0.0079375, 0.0, 0.0, 1.0, 0.000889), None, (0.019177, 0.009017, 0.0, 0.020955, 0.010795, 0.0079375)),
    (4002, (0.07493, 0.0, 0.0079375, 0.0, 0.0, 1.0, 0.0011303), None, (0.0737997, -0.0011303, 0.0, 0.0760603, 0.0011303, 0.0079375)),
    (4002, (0.07493, 0.0, 0.0079375, 0.0, 0.0, -1.0, 0.0127), None, (0.07493, -0.0127, 0.0, 0.08763, 0.0127, 0.0079375)),
)
_ARM_KINDS = {
    "inboard_face": "face",
    "outboard_face": "face",
    "top_edge": "face",
    "bottom_edge": "face",
    "boss_end": "profile",
    "handle_end": "profile",
    "hub_seat": "hole",
    "seam": "hole",
    "match_mark": "hole",
    "anchor_tap": "threaded_hole",
    "pivot_tap": "threaded_hole",
}


def test_the_arm_is_a_feature_export_part_with_one_owner_per_face() -> None:
    from _gtol_face import FaceGeometry
    import export_features

    manifest = export_features.requirement_manifest("dt_crank_arm")
    kinds = {name: feature["kind"] for name, feature in manifest["features"].items()}
    assert kinds == _ARM_KINDS
    assert manifest["construction"] == "one_piece"
    selectors = export_features.feature_selectors("dt_crank_arm")
    owned = {name: 0 for name in selectors}
    for identity, parameters, normal, box in _ARM_FACES:
        face = FaceGeometry(None, identity, parameters, normal, box)
        owners = [n for n, specs in selectors.items() if any(s.matches(face) for s in specs)]
        assert len(owners) <= 1, (parameters, owners)
        for owner in owners:
            owned[owner] += 1
    assert all(owned.values()), owned


def test_arm_feature_bands_are_the_printed_ones() -> None:
    import export_features

    f = export_features.requirement_manifest("dt_crank_arm")["features"]
    inch = 25.4
    assert f["hub_seat"]["dia"] == pytest.approx([0.75 * inch, 0.77 * inch])
    assert f["hub_seat"]["axis_from_edge"] == pytest.approx([0.49 * inch, 0.51 * inch])
    assert f["hub_seat"]["axis_from_edge_from"] == "top_edge"
    for end in ("boss_end", "handle_end"):
        assert f[end]["radius"] == pytest.approx([0.49 * inch, 0.51 * inch])
    assert f["handle_end"]["overall_length_ref"] == pytest.approx(3.95 * inch)
    anchor, pivot = f["anchor_tap"], f["pivot_tap"]
    assert (anchor["thread"], pivot["thread"]) == ("#2-56", "#4-40")
    assert anchor["station"] == pytest.approx([0.78 * inch, 0.80 * inch])
    assert anchor["edge_offset"] == pytest.approx([0.105 * inch, 0.115 * inch])
    assert anchor["dia"] == pytest.approx([0.070 * inch, 0.074 * inch], abs=1e-3)
    assert pivot["station"] == pytest.approx([2.94 * inch, 2.96 * inch])
    assert pivot["dia"] == pytest.approx([0.089 * inch, 0.093 * inch], abs=1e-3)
    assert pivot["countersink_dia_max"] == pytest.approx(0.122 * inch)
    assert pivot["countersink_face"] == "outboard_face"
    assert f["seam"]["made_at"] == "assembly"
    assert f["seam"]["depth"] == pytest.approx([0.16 * inch, 0.18 * inch])
    mark = f["match_mark"]
    assert mark["process"] == "punch"
    assert mark["x_from_seat"] == pytest.approx([-0.32 * inch, -0.30 * inch])
    assert mark["y_from_seat"] == pytest.approx([0.30 * inch, 0.32 * inch])

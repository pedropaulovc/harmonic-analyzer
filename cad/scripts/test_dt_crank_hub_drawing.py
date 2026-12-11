"""Offline release contracts for separate through hub MHA-DT-31."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import _config
import _sprocket_seat_geometry as seat_geometry
import dt_crank_hub_geometry as geometry
import dt_crank_hub_notes
import dt_crank_arm_hub_seat_spec as arm_seat
import dt_crank_hub_spec
import dt_crankshaft_spec
import draw_dt_crank_hub as drawing
from _drawing_registry import DRAWINGS_BY_NAME


def test_outboard_proportions_follow_the_u29_enlargement() -> None:
    unit = geometry.SHAFT_DIA / geometry.PHOTO_SHAFT
    scale = geometry.OUTBOARD_SCALE
    assert scale == 1.3
    assert geometry.PHOTO_HUB_SEAT_DIA == 19.5
    assert geometry.PHOTO_HUB_SEAT_DIA == pytest.approx(2.60 * unit * scale, abs=0.05)
    # Named deviation: the .76 seat under the photograph keeps the U29 cheek
    # and the seam web over the rule-17 wall.
    assert geometry.HUB_SEAT_DIA == pytest.approx(0.76 * 25.4)
    assert geometry.HUB_SEAT_DIA < geometry.PHOTO_HUB_SEAT_DIA
    # Stock sizes: the pin is the 5/32 dowel just under 1.3x, the arm is 1-in bar.
    assert geometry.AXIAL_PIN_DIA == pytest.approx(5 / 32 * 25.4)
    assert geometry.AXIAL_PIN_DIA < 0.59 * unit * scale
    assert geometry.ARM_WIDTH == pytest.approx(25.4)
    # Named ratio deviation from the photograph (U29).
    assert geometry.ARM_TO_HUB_RATIO == pytest.approx(1.316, abs=1e-3)
    assert geometry.PHOTO_ARM_TO_HUB_RATIO == pytest.approx(1.208, abs=1e-3)


def test_u27_walls_hold_the_inch_wall_target_at_the_printed_bands() -> None:
    assert geometry.WALL_TARGET_MM == pytest.approx(0.080 * 25.4)
    # The seam hole is the 5/32 drill at its DRILLED HOLES maximum and the
    # seat may sit .003 under the arm bore's minimum (fit audit 2026-11-23,
    # MHA-DT-06_DT-31.seam_pin; fit audit question 21); the bore at the 3/8
    # drill's DRILLED HOLES .379 (D27, was the reamer's .3765: 2.162).
    assert geometry.SEAM_WEB_WORST_MM == pytest.approx(2.130, abs=1e-3)
    assert geometry.ARM_CHEEK_WORST_MM == pytest.approx(2.362, abs=1e-3)
    assert min(geometry.SEAM_WEB_WORST_MM, geometry.ARM_CHEEK_WORST_MM) >= (
        geometry.WALL_TARGET_MM
    )


def test_arm_shoulder_keeps_its_land_over_the_largest_matched_seat() -> None:
    """Codex P2 on 16146c26f: the arm bears on the barrel's front face, and
    the seat is turned to whatever MHA-DT-06 bore it meets.  At the printed
    limits the largest bore (.XX) less the tightest slip (owner ruling
    2026-11-24, fit audit question 21: a bonded slip fit, not a press) stands
    inside the smallest barrel the sheet allows; after the arm bore's and the
    barrel corner's edge breaks a land at least one edge break wide must be
    left."""
    two_place = 0.01 * 25.4
    edge_break = geometry.EDGE_BREAK_MAX_MM
    assert dt_crank_hub_spec.DRAWING_PRECISION_BY_NAME["SeatDia"] == 2
    assert dt_crank_hub_spec.DRAWING_PRECISION_BY_NAME["BarrelDia"] == 2
    seat_max = geometry.HUB_SEAT_DIA + two_place - 0.0005 * 25.4
    assert geometry.HUB_SEAT_DIA_MAX_MATCHED == pytest.approx(seat_max)
    barrel_min = geometry.HUB_BARREL_DIA - two_place
    land = (barrel_min - seat_max) / 2.0 - 2.0 * edge_break
    assert land >= edge_break
    assert geometry.HUB_SHOULDER_LAND_WORST_MM == pytest.approx(land)
    assert geometry.SHOULDER_LAND_WORST_MIN == edge_break
    # A barrel at the seat's own size leaves no land.
    with pytest.raises(AssertionError, match="shoulder land"):
        geometry.shoulder_land(geometry.HUB_SEAT_DIA + two_place, seat_max)


def test_arm_lands_flat_past_the_shoulder_root_at_the_worst_case() -> None:
    """Owner audit 2026-11-29 (inside-corner seats): the root prints R.004
    MAX, the arm's inboard mouth .010 X 45° at .XXX; with the arm pushed
    against the seat (no radial gap) the least chamfer leg still clears the
    largest root, and the land the arm bears on stays one edge break wide
    with the largest chamfer in place of the bore's edge break."""
    inch = 25.4
    assert arm_seat.SHOULDER_ROOT_R_MAX == pytest.approx(0.004 * inch)
    assert arm_seat.SHOULDER_ROOT_R_BAND == (0.0, -arm_seat.SHOULDER_ROOT_R_MAX)
    assert arm_seat.ARM_SEAT_CHAMFER_LIMITS == pytest.approx((0.005 * inch, 0.015 * inch))
    assert arm_seat.SEAT_CONTACT_GAP_MIN == 0.0
    assert arm_seat.SHOULDER_ROOT_AIR_MIN == pytest.approx(0.001 * inch)
    # The title block's R.040 inside corner would stand the arm off.
    from _printed_tolerance import inside_corner_radius_mm

    assert arm_seat.ARM_SEAT_CHAMFER_LIMITS[0] < inside_corner_radius_mm(unit=geometry.UNIT)
    land = (
        (geometry.HUB_BARREL_DIA_MIN - geometry.HUB_SEAT_DIA_MAX_GENERAL) / 2.0
        - geometry.EDGE_BREAK_MAX_MM
        - arm_seat.ARM_SEAT_CHAMFER_LIMITS[1]
    )
    assert arm_seat.ARM_SEAT_LAND_WORST_MM == pytest.approx(land)
    assert land >= geometry.SHOULDER_LAND_WORST_MIN
    assert arm_seat.ARM_SEAT_LAND_WORST_MM == pytest.approx(0.025 * inch)
    # The root is marked, printed at three places and in the side view.
    assert arm_seat.HUB_DRAWING_DIMENSIONS["ShoulderRoot"] == {"ShoulderR"}
    assert arm_seat.HUB_DRAWING_PRECISION_BY_NAME["ShoulderR"] == 3
    assert "ShoulderR" in drawing.SIDE_KEEP
    assert drawing.DIMENSION_CALLOUTS["ShoulderR"] == dt_crank_hub_notes.SHOULDER_ROOT_CALLOUT
    assert "MHA-DT-06" in dt_crank_hub_notes.SHOULDER_ROOT_CALLOUT


def test_a_root_larger_than_the_least_chamfer_is_refused() -> None:
    source = Path(arm_seat.__file__).read_text(encoding="utf-8")
    seeded = source.replace(
        "SHOULDER_ROOT_R_MAX = 0.1016  # .004", "SHOULDER_ROOT_R_MAX = 0.1524  # .006"
    )
    assert seeded != source
    with pytest.raises(AssertionError, match="shoulder root lifts the MHA-DT-06 arm"):
        exec(compile(seeded, arm_seat.__file__, "exec"), {"__name__": "seeded"})


def test_mha024_ream_ligaments_meet_rule_12_at_the_printed_bands() -> None:
    # CONTRACT-crank MHA-DT-31 in decimal inch (#290): the 5/16 seat, a 1.100
    # overall (owner ruling 2026-11-29, #3902), the ream station .53 from the
    # faced outboard end and the .16 chain-plate relief at the rear
    # (lengthened for the floated wheel, PR1 Codex review 2).  R9-38 sized
    # the barrel at .XX for the arm shoulder's land.
    assert geometry.HUB_BARREL_DIA == pytest.approx(0.88 * 25.4)
    assert geometry.HUB_LENGTH == pytest.approx(1.10 * 25.4)
    assert geometry.SERVICE_PIN_STATION == pytest.approx(0.53 * 25.4)
    assert geometry.HUB_BARREL_LENGTH == pytest.approx(
        geometry.HUB_LENGTH - geometry.HUB_SEAT_LENGTH - geometry.RELIEF_LENGTH
    )
    assert dt_crank_hub_spec.DRAWING_PRECISION["ServicePinStationReference"] == {
        "ServicePinStation": 2
    }
    # Worst case at the printed bands (drawing-guidelines.md rule 17 (walls
    # and webs)): the shoulder side governs.  The ream is placed from the
    # front face by the .XX station; the arm shoulder by the arm itself (the
    # seat length is a fit-up reference), at most the thickest 5/16 stock.
    # Behind the ream the relief shoulder is placed from the front face by the
    # .XX overall less the .XX relief.
    # The bought No. 3 pin's .219 big end bounds the ream (#2368).
    assert geometry.SERVICE_PIN_SHOULDER_LIGAMENT_WORST_MM == pytest.approx(
        2.388, abs=1e-3
    )
    assert geometry.SERVICE_PIN_REAR_LIGAMENT_WORST_MM == pytest.approx(6.871, abs=1e-3)
    assert geometry.SERVICE_PIN_BARREL_WALL_WORST_MM == pytest.approx(8.268, abs=1e-3)
    assert min(
        geometry.SERVICE_PIN_SHOULDER_LIGAMENT_WORST_MM,
        geometry.SERVICE_PIN_REAR_LIGAMENT_WORST_MM,
        geometry.SERVICE_PIN_BARREL_WALL_WORST_MM,
    ) >= geometry.WALL_TARGET_MM


def test_rear_relief_clears_the_t12_chain_plates_and_keeps_its_wall() -> None:
    # Bought ANSI #25 chain at print-worst: Ø.65 x .16, the barrel shoulder
    # where the seat and barrel end.
    assert geometry.RELIEF_DIA == pytest.approx(0.65 * 25.4)
    assert geometry.RELIEF_LENGTH == pytest.approx(0.16 * 25.4)
    assert geometry.RELIEF_STATION == pytest.approx(
        geometry.HUB_SEAT_LENGTH + geometry.HUB_BARREL_LENGTH
    )
    # Title-block .XX on the clearance diameter, the relief length (its short
    # side still holds the chain's floated air) and the overall that places
    # the rear face it is printed from (Codjiflo P1 on #3914: N-02's +.004
    # failed rule 4's necessity test on the 1.10 hub).
    assert geometry.RELIEF_DIA_MAX == pytest.approx(geometry.RELIEF_DIA + 0.254)
    assert geometry.RELIEF_LENGTH_TOL == geometry.GENERAL_2PL_TOL_MM
    assert geometry.HUB_LENGTH_BAND == (
        geometry.GENERAL_2PL_TOL_MM,
        -geometry.GENERAL_2PL_TOL_MM,
    )
    assert dt_crank_hub_spec.DRAWING_PRECISION["HubProfile"]["ReliefLength"] == 2
    assert dt_crank_hub_spec.DRAWING_PRECISION["HubProfile"]["HubLength"] == 2
    assert dt_crank_hub_spec.DRAWING_PRECISION["HubProfile"]["ReliefDia"] == 2
    # drawing-guidelines.md rule 17 (walls and webs) wall over the bore, edges
    # broken, at the drilled bore's .379 (D27, was 2.838 at .3765).
    assert geometry.RELIEF_WALL_WORST_MM == pytest.approx(2.807, abs=1e-3)
    assert geometry.RELIEF_WALL_WORST_MM >= geometry.WALL_TARGET_MM
    # The MHA-DT-09 ream stays on the full barrel.
    assert (
        geometry.SERVICE_PIN_STATION + geometry.SERVICE_PIN_REAM_RADIUS_MAX
        < geometry.RELIEF_STATION
    )


def test_hub_overall_at_the_title_block_keeps_every_rear_face_air_open() -> None:
    # Rule 4's necessity test (Codjiflo P1 on #3914): on the 1.10 hub (owner
    # ruling 2026-11-29, #3902) the title block's .XX overall leaves the
    # drive-pin tips, stack B and the seated chain open at its long limit,
    # and at its short limit the wheel floated onto the hub stays on its
    # pins, so the overall carries no band of its own.  The numbers are
    # pinned so a change that closes one shows here.
    printed_air, printed_engagement = dt_crankshaft_spec.drive_pin_front_clearances(
        dt_crankshaft_spec.DRIVE_PIN_PROUD_RANGE,
        seat_face=dt_crankshaft_spec.SEAT_COLLAR,
        seat_face_band=dt_crankshaft_spec.SEAT_COLLAR_BAND,
        hub_rear=geometry.HUB_LENGTH,
        hub_rear_band=geometry.HUB_LENGTH_BAND,
        plate_min=seat_geometry.PLATE + min(seat_geometry.PLATE_BAND),
    )
    assert printed_air == pytest.approx(0.432, abs=1e-3)
    assert printed_engagement == pytest.approx(0.846, abs=1e-3)
    seat_forward = seat_geometry.SEAT_FACE_Z + min(dt_crankshaft_spec.SEAT_COLLAR_BAND)
    plate_thick = seat_geometry.PLATE + max(seat_geometry.PLATE_BAND)
    stack_b = seat_forward - plate_thick - (-183.0 + geometry.HUB_LENGTH)
    assert stack_b - max(geometry.HUB_LENGTH_BAND) == pytest.approx(0.146, abs=1e-3)
    assert _stack_a(geometry.RELIEF_LENGTH)["seated_worst"] == pytest.approx(0.470, abs=1e-3)


def _stack_a(relief_length: float) -> dict[str, float]:
    return geometry.chain_shoulder_axial_air(
        relief_length=relief_length,
        seat_face=dt_crankshaft_spec.SEAT_COLLAR,
        seat_face_band=dt_crankshaft_spec.SEAT_COLLAR_BAND,
    )


def test_chain_clears_the_relief_shoulder_with_the_wheel_floated_onto_the_hub() -> None:
    # Codex PR1 review 2: the wheel may walk forward off its drive pins until
    # its front face meets the hub rear face (the pin check admits it).  The
    # thinnest wheel there, with the shortest relief, brings a bought chain's
    # frontmost envelope nearest the barrel shoulder; the old 3.6 relief let
    # it cut into the shoulder while the seated check passed.  (The seat is
    # set 1.0 aft here to leave the floated pose, which ignores it, as the
    # only fault.)
    with pytest.raises(AssertionError, match="floated_worst"):
        geometry.chain_shoulder_axial_air(
            relief_length=3.6,
            seat_face=dt_crankshaft_spec.SEAT_COLLAR + 1.0,
            seat_face_band=dt_crankshaft_spec.SEAT_COLLAR_BAND,
        )
    airs = _stack_a(geometry.RELIEF_LENGTH)
    assert airs["floated_worst"] == pytest.approx(0.2235, abs=1e-9)
    assert airs["floated"] == pytest.approx(0.5775, abs=1e-9)
    assert airs["seated"] == pytest.approx(1.5075, abs=1e-9)
    # The floated pose governs, and the relief is the shortest .XX length
    # that holds the floor there (the seat set aft, as above, so the floated
    # pose is the only fault).
    assert airs["floated_worst"] < airs["seated_worst"]
    with pytest.raises(AssertionError, match="floated_worst"):
        geometry.chain_shoulder_axial_air(
            relief_length=geometry.RELIEF_LENGTH - 0.254,
            seat_face=dt_crankshaft_spec.SEAT_COLLAR + 1.0,
            seat_face_band=dt_crankshaft_spec.SEAT_COLLAR_BAND,
        )


def test_floated_stack_a_ignores_the_seat_and_hub_stations() -> None:
    # The wheel and the shoulder both ride the hub rear face, so moving the
    # seat moves only the seated pose.
    moved = geometry.chain_shoulder_axial_air(
        relief_length=geometry.RELIEF_LENGTH,
        seat_face=dt_crankshaft_spec.SEAT_COLLAR + 1.0,
        seat_face_band=dt_crankshaft_spec.SEAT_COLLAR_BAND,
    )
    base = _stack_a(geometry.RELIEF_LENGTH)
    assert moved["floated_worst"] == pytest.approx(base["floated_worst"])
    assert moved["seated_worst"] == pytest.approx(base["seated_worst"] + 1.0)


def test_named_shaft_fit_class_bounds_the_through_bore() -> None:
    # D27 (delegated ruling 2026-11-25 (Main), precedent: the fit-necessity
    # rule of the owner-approved fit policy (owner ruling 2026-11-24); owner
    # review #2144): the bore is the 3/8 drill's at
    # DRILLED HOLES, .375-.379, and MHA-DT-11's stub is turned to its smallest
    # reading less the catalogued shaft-in-bushing clearance.
    bore_limits = (
        geometry.HUB_BORE_DIA + geometry.HUB_BORE_BAND[1],
        geometry.HUB_BORE_DIA + geometry.HUB_BORE_BAND[0],
    )
    assert bore_limits == pytest.approx((0.375 * 25.4, 0.379 * 25.4))
    assert geometry.HUB_BORE_DIA_MAX == pytest.approx(0.379 * 25.4)
    assert (geometry.SHAFT_CLEARANCE_MIN, geometry.SHAFT_CLEARANCE_MAX) == pytest.approx(
        tuple(_config.fit("shaft_in_bushing", "diametral_clearance_mm"))
    )
    # The REF stub never stands over the smallest drilled bore.
    assert geometry.SHAFT_DIA + geometry.SHAFT_DIA_BAND[0] <= bore_limits[0]
    # The walls over the bore hold the .080 target at the .379 bore.
    assert geometry.SEAM_WEB_WORST_MM >= geometry.WALL_TARGET_MM
    assert geometry.RELIEF_WALL_WORST_MM >= geometry.WALL_TARGET_MM


def test_seat_slip_fit_is_a_bondable_gap() -> None:
    # Owner ruling 2026-11-24, fit audit question 21: a slip fit bonded with
    # LOCTITE 638, .0005-.003 diametral, inside the compound's 0.25 mm gap.
    low, high = geometry.SEAT_SLIP_CLEARANCE
    assert (low, high) == pytest.approx((0.0005 * 25.4, 0.003 * 25.4))
    assert 0.0 < low < high <= 0.25
    assert not hasattr(geometry, "SEAT_PRESS_INTERFERENCE")


def test_hub_shoulder_and_pin_stations_preserve_removal_topology() -> None:
    assert geometry.HUB_SEAT_LENGTH == geometry.ARM_THICKNESS
    assert geometry.HUB_SHOULDER_STATION < geometry.SERVICE_PIN_STATION
    assert geometry.SERVICE_PIN_STATION < geometry.HUB_LENGTH
    # The cut pin seats flush before it can bottom in the drilled seam.
    assert geometry.SEAM_DEPTH > geometry.AXIAL_PIN_LENGTH


def test_drawing_registry_and_marks_are_complete() -> None:
    assert DRAWINGS_BY_NAME["dt_crank_hub"].script == Path(drawing.__file__).resolve()
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-crank-hub.SLDDRW")
    marked = set().union(*arm_seat.HUB_DRAWING_DIMENSIONS.values())
    assert set(drawing.END_KEEP) | set(drawing.SIDE_KEEP) == marked
    assert set(drawing.DIMENSION_CALLOUTS) <= marked
    for feature, names in dt_crank_hub_spec.DRAWING_DIMENSIONS.items():
        assert arm_seat.HUB_DRAWING_DIMENSIONS[feature] == names


def test_seam_depth_prints_natively_as_a_reference_clear_of_its_span() -> None:
    # The native depth stays (the seam callout's typed depth reads the same
    # model constant) and prints as a reference beside the seam notch.
    assert dt_crank_hub_spec.DRAWING_DIMENSIONS["SeamDepthReference"] == {"SeamDepth"}
    assert dt_crank_hub_spec.DRAWING_PRECISION_BY_NAME["SeamDepth"] == 2
    assert "SeamDepth" in drawing.REFERENCE_LENGTHS
    x, y = drawing.SIDE_KEEP["SeamDepth"]
    # "(.17)" is wider than its span, so it stands right of the outboard end,
    # clear of that end's extension line and short of the seat diameter's
    # dimension line (round-2 review: struck by both extension lines).
    half = len("(.17)") * 0.0025 / 2.0
    assert drawing.OUTBOARD_X - drawing.SEAM_END_X < 2 * half
    assert drawing.OUTBOARD_X + 0.002 < x - half
    assert x + half < drawing.SIDE_KEEP["SeatDia"][0]
    # Below the seat's bottom edge, above the seat length's dimension line
    # and the station row.
    assert drawing.SIDE_KEEP["ServicePinStation"][1] + 0.015 < y < drawing.SEAT_BOTTOM - 0.005


def test_matched_fits_and_distinct_pins_live_on_their_feature_callouts() -> None:
    # drawing-guidelines.md rule 7 (notes: few, flagged, never a method): no
    # general notes; each matched fit sits on its feature or in the one
    # numbered note its callout flags.
    assert not hasattr(dt_crank_hub_spec, "DRAWING_NOTES")
    seat = dt_crank_hub_notes.SEAT_CALLOUT
    # Owner ruling 2026-11-24, fit audit question 21: the seat is turned to
    # arm MHA-DT-06's bore and bonded; the bond's diametral clearance is the
    # acceptance, printed once on this member made last (rule 23; machinist
    # review r1, farm run 20261124T110807008Z).  Two lines of words (rule 7),
    # no assembly instruction (END FLUSH lives on the MHA-DT-00 bond step)
    # and no private phrase (rule 26: TO SUIT).
    assert seat.splitlines() == [
        "TURN TO CRANK ARM MHA-DT-06 BORE",
        "LESS .0005-.003: SLIDES ON; BONDED",
    ]
    assert geometry.SEAT_SLIP_CLEARANCE[1] <= 0.25  # LOCTITE 638's gap
    assert "FLUSH" not in seat and "TO SUIT" not in seat
    # The arm bore is made first; the hub seat is turned to it, so its
    # nominal prints as a reference.
    assert dt_crank_hub_spec.REFERENCE_DIMENSIONS == {"SeatDia"}
    seam = dt_crank_hub_notes.SEAM_CALLOUT
    # Size, the named drill (fit audit 2026-11-23, MHA-DT-06_DT-31.seam_pin:
    # 5/32 drilled and the pin bonded) and the depth first (rule 26), then two
    # lines naming the mate and the pin by number and the bond's clearance,
    # the same text the arm's note 3 prints (one joint, both sheets agree);
    # no private phrase (ON SEAM) and no assembly instruction (PERMANENT
    # PAIR; DISASSEMBLE AT MHA-DT-09).
    assert seam.splitlines() == [
        "(<MOD-DIAM>.156) 5/32 DRILL <HOLE-DEPTH> .17 AT ASSEMBLY",
        "WITH MHA-DT-06; PIN MHA-DT-VN-59 BONDED:",
        ".0003 INTERFERENCE TO .004 CLEARANCE",
    ]
    import dt_crank_arm_spec

    assert dt_crank_arm_spec.SEAM_BOND_CLEARANCE_TEXT in dt_crank_arm_spec.SEAM_NOTE
    assert "REAM" not in seam
    # The bore is the 3/8 drill's (D27); the shank is turned to it.
    assert dt_crank_hub_notes.BORE_CALLOUT.splitlines() == [
        "3/8 DRILL THRU",
        "MHA-DT-11 IS TURNED",
        "TO THIS BORE",
    ]
    for phrase in ("ON SEAM", "DRILL/REAM", "PERMANENT", "DISASSEMBLE", "O'CLOCK"):
        assert phrase not in seam
    # The typed depth is the model's seam depth at the native dimension's
    # places; that native depth then prints as a reference, so the callout
    # is the one controlling value.
    places = dt_crank_hub_spec.DRAWING_PRECISION_BY_NAME["SeamDepth"]
    assert dt_crank_hub_notes.SEAM_DEPTH_TEXT == f"{geometry.SEAM_DEPTH / 25.4:.{places}f}"[1:]
    # The seat length is the arm's thickness as made (owner ruling
    # 2026-11-01 on the r9 review): a reference flagged to numbered note 2,
    # the matched length with its mate by name and number.  The relief and
    # the overall print their values only (rule 7: no reason on a plain
    # .XX length or an overall with no band of its own).
    assert drawing.REFERENCE_LENGTHS == ("SeatLength", "SeamDepth")
    assert drawing.DIMENSION_CALLOUTS == {
        "BoreDia": dt_crank_hub_notes.BORE_CALLOUT,
        "SeatDia": seat,
        "SeatLength": "SEE NOTE 2",
        # The shoulder root names the arm chamfer that clears it (owner audit
        # 2026-11-29, inside-corner seats).
        "ShoulderR": "CLEARS MHA-DT-06\nBORE CHAMFER",
    }
    # Note 2's acceptance is one-sided, +.000/-.010 to the arm's measured
    # thickness: the hub end is never proud (owner ruling 2026-11-06; fit
    # audit 2026-11-23, MHA-DT-31.seat_length).
    assert dt_crank_hub_notes.SEAT_LENGTH_NOTE == (
        "2. SEAT LENGTH (.31): MEASURED THICKNESS OF CRANK ARM MHA-DT-06 +.000/-.010."
    )
    assert f"{geometry.HUB_SEAT_LENGTH / 25.4:.2f}" == "0.31"
    # Rule 7: the sheet's notes are at most four lines.
    assert len(dt_crank_hub_notes.SHEET_NOTES.splitlines()) <= 4
    # The taper-pin cross-hole flags numbered note 1, which names the mate
    # by name and number, the pin it takes and the ream's acceptance: the
    # driven pin's keeper ring MHA-DT-27 clear of the hub, the condition the
    # MHA-DT-00 hub step also reads.  Where the hub sits before the ream is
    # the hub step's setting (pipeline review of 49287772c).
    assert dt_crank_hub_notes.CROSS_HOLE_CALLOUT == "SEE NOTE 1"
    assert dt_crank_hub_notes.CROSS_HOLE_DRILL == "#14"
    assert dt_crank_hub_notes.CROSS_HOLE_TAPER == "1:48"
    assert dt_crankshaft_spec.PIN_HOLE_SPEC == dt_crank_hub_spec.SERVICE_PIN_HOLE_SPEC
    note = _flat(dt_crank_hub_notes.CROSS_HOLE_NOTE)
    assert note.startswith(
        "1. AT ASSEMBLY, MATCH-DRILL #14 THRU CRANKSHAFT MHA-DT-11 AND TAPER-REAM 1:48"
    )
    assert "FOR TAPER PIN MHA-DT-09" in note
    assert "KEEPER RING MHA-DT-27" in note and "CLEARS THE HUB" in note
    assert "FLUSH" not in note
    assert len(dt_crank_hub_notes.CROSS_HOLE_NOTE.splitlines()) <= 4
    import draw_dt_drive_train_assembly as package

    hub_step = _flat(package.CONE_CRANK_STEPS.split("\n6. ")[1].split("\n7. ")[0])
    assert "MATCH-DRILL #14 THRU THE MHA-DT-31 PILOT AND MHA-DT-11" in hub_step
    assert hub_step.index("MATCH-DRILL #14") < hub_step.index("TAPER-REAM 1:48")
    assert "LEAVES ITS MHA-DT-27 RING HOLE CLEAR OF THE HUB" in hub_step
    assert "HANG MHA-DT-27 FROM THE MHA-DT-09 HEAD: CLEAR OF THE HUB" in hub_step
    # No MIN dimensioned to an outline of the pin, another part (Opus reviews
    # at 7fe9d97bd, c7115c2c3 and 7e2f876c7), and no spec number typed into
    # the text (Codjiflo P2 on #2095).
    assert re.search(r"\d\.\d", note.split("1:48", 1)[1]) is None
    assert "PinProudReference" not in dt_crank_hub_spec.DRAWING_DIMENSIONS
    assert "PinProud" not in drawing.END_KEEP
    assert drawing.ISO_NOTE == "ISOMETRIC VIEW" and drawing.SHEET_SCALE == (2.0, 1.0)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _names_the_dome_root(datum: str) -> bool:
    words = datum.split()
    return datum.endswith("DOME ROOT") and "MHA-DT-11" in words and "END" not in words


def _sets_hub_on(text: str, datum: str) -> bool:
    """A printed text places the hub on ``datum``, the one source both read."""
    return _flat(datum) in _flat(text)


def test_hub_front_face_is_set_on_the_dome_root_the_model_places_it_at() -> None:
    """The model seats the hub front face on the crankshaft's dome root (the
    shaft part's origin, CRANK_FACE_Z); the dome tip stands proud of it.  Set
    flush with the shaft END, the hub would sit a dome height forward and open
    the hub/T12 air past the drive pins' proud length.  The MHA-DT-00 hub
    step places the hub on that one datum before the taper-ream; the
    cross-hole callout leaves the setting to it (pipeline review of
    49287772c)."""
    import build_dt_drive_train_assembly as assembly
    import draw_dt_drive_train_assembly as package

    datum = dt_crank_hub_notes.FRONT_FACE_DATUM
    assert _names_the_dome_root(datum), datum
    assert assembly.CRANK_HUB_Z0 == assembly.CRANKSHAFT_Z0 == assembly.CRANK_FACE_Z
    hub_step = package.CONE_CRANK_STEPS.split("\n6. ")[1].split("\n7. ")[0]
    assert _sets_hub_on(hub_step, datum), hub_step
    assert _flat(hub_step).index(_flat(datum)) < _flat(hub_step).index("TAPER-REAM")
    assert not _sets_hub_on(dt_crank_hub_notes.CROSS_HOLE_CALLOUT, datum)
    # Negative controls: the shaft-END texts both once printed name no dome root.
    for old in (
        "FRONT FACE FLUSH WITH\nCRANKSHAFT MHA-DT-11 END;\nMATCH TAPER-REAM 1:48 FOR",
        "SET THE HUB FRONT FACE FLUSH WITH THE\n   SHAFT END, PUNCH MARKS ALIGNED;",
    ):
        assert not _sets_hub_on(old, datum), old
    assert not _names_the_dome_root("CRANKSHAFT MHA-DT-11 END")


def test_seam_callout_attaches_to_the_hub_seam_clear_of_the_bore_callout() -> None:
    x, y = drawing.SEAM_EDGE_PICK
    cx, cy = drawing.SEAM_CENTER
    r = geometry.AXIAL_PIN_DIA / 2.0 * drawing._S
    assert (x - cx) ** 2 + (y - cy) ** 2 == pytest.approx(r**2)
    assert cy < drawing.END_CENTER[1] and y > cy  # six o'clock, hub-side arc
    # The seam block sits below the end view, right of the side view's
    # outboard end; the bore block stands right of the end view.
    assert drawing.SEAM_CALLOUT_XY[0] > drawing.OUTBOARD_X
    end_bottom = drawing.END_CENTER[1] - geometry.HUB_BARREL_DIA / 2.0 * drawing._S
    assert drawing.SEAM_CALLOUT_XY[1] < end_bottom
    # Its near (left) end sits just right of the seam, so the leader drops
    # short and clear of the bore leader instead of crossing its own text.
    assert 0.0 < drawing.SEAM_CALLOUT_XY[0] - cx < 0.010
    bore_block_bottom = drawing.END_KEEP["BoreDia"][1] - 3 * 0.006
    assert drawing.SEAM_CALLOUT_XY[1] < bore_block_bottom
    assert drawing.END_KEEP["BoreDia"][0] > drawing.END_CENTER[0]


def test_side_view_lies_as_in_the_lathe_with_one_outboard_baseline() -> None:
    # Axis horizontal, faced outboard end on the right, seam (+Z) at the bottom.
    assert drawing.OUTBOARD_X > drawing.SHOULDER_X > drawing.INBOARD_X
    assert drawing._sheet_y(geometry.AXIAL_PIN_RADIUS_FROM_AXIS) < drawing.SIDE_CENTER[1]
    assert drawing.END_CENTER[0] > drawing.OUTBOARD_X  # third-angle right view
    assert drawing.END_CENTER[1] == drawing.SIDE_CENTER[1]
    # The pin station from the faced end (drawing-guidelines.md rule 11
    # (turned parts read like the lathe); machinist review of the inch
    # sheet: no chain through the shoulder), on its own row under the seat
    # length's; the relief from the rear face below the profile; the
    # overall, front face to rear face, on the lowest row.  No
    # chained barrel length.
    seat_row = drawing.SIDE_KEEP["SeatLength"][1]
    station_row = drawing.SIDE_KEEP["ServicePinStation"][1]
    relief_row = drawing.SIDE_KEEP["ReliefLength"][1]
    overall_row = drawing.SIDE_KEEP["HubLength"][1]
    assert seat_row < drawing.BARREL_BOTTOM and seat_row - overall_row >= 0.016
    assert seat_row > station_row > overall_row
    assert seat_row > relief_row and relief_row - overall_row >= 0.010
    assert "BarrelLength" not in drawing.SIDE_KEEP
    printed = {
        name for names in dt_crank_hub_spec.DRAWING_DIMENSIONS.values() for name in names
    }
    assert "BarrelLength" not in printed and "HubLength" in printed
    assert drawing.SHOULDER_X > drawing.SERVICE_PIN_CENTER[0] > drawing.RELIEF_X
    # The relief's toleranced length and the pin station must not meet across
    # (~2.5 mm per character).
    relief_right = drawing.SIDE_KEEP["ReliefLength"][0] + len(".16") * 0.00125
    pin_left = drawing.SIDE_KEEP["ServicePinStation"][0] - len(".53") * 0.00125
    assert relief_right < pin_left
    # The relief prints its value only, outside the span left of the rear
    # face, where the overall's dimension line starts.
    assert drawing.SIDE_KEEP["ReliefLength"][0] + len(".16") * 0.00125 < drawing.INBOARD_X


def test_callouts_stand_clear_of_views_and_each_other() -> None:
    # ~2.5 mm per character at the sheet's text height; callout lines are
    # centred on their value, so the widest line sets each block's extent.
    char_w = 0.0025

    def half(text: str) -> float:
        return max(len(line) for line in text.splitlines()) * char_w / 2.0

    # The seat Ø's text stands outside its arrows, so its block starts at its
    # dimension line and runs right (farm run 20261101T081735465Z: 245..329
    # mm, the line at 245.2).
    seat_x, seat_y = drawing.SIDE_KEEP["SeatDia"]
    seat_block = (seat_x, seat_x + 2.0 * half(dt_crank_hub_notes.SEAT_CALLOUT))
    hole_x, hole_y = drawing.HOLE_CALLOUT_XY
    hole_text = f"{dt_crank_hub_notes.CROSS_HOLE_CALLOUT}\n#14 DRILL 0 4.62 THRU ALL"
    hole_block = (hole_x - half(hole_text), hole_x + half(hole_text))
    # The cross-hole leader rises from the hole's top rim to the block's
    # right end; the seat callout must start right of that leader.
    assert hole_block[1] < drawing.SERVICE_PIN_TOP_RIM[0] < seat_block[0]
    # The value line plus every callout line stays above the barrel.
    seat_lines = 1 + len(dt_crank_hub_notes.SEAT_CALLOUT.splitlines())
    assert seat_y - seat_lines * 0.006 > drawing.BARREL_TOP
    assert hole_y - 5 * 0.006 > drawing.BARREL_TOP
    # The shoulder root's R.004 MAX and its two lines stand above the seat,
    # right of the cross-hole leader and the shoulder, left of the seat
    # diameter's dimension line, every line above the barrel.
    root_x, root_y = drawing.SIDE_KEEP["ShoulderR"]
    root_half = half(f"R.004 MAX\n{dt_crank_hub_notes.SHOULDER_ROOT_CALLOUT}")
    root_lines = 1 + len(dt_crank_hub_notes.SHOULDER_ROOT_CALLOUT.splitlines())
    assert drawing.SERVICE_PIN_TOP_RIM[0] < root_x - root_half
    assert root_x + root_half < seat_x
    assert drawing.SHOULDER_X < root_x
    assert root_y - root_lines * 0.006 > drawing.BARREL_TOP + 0.003
    assert root_y - root_lines * 0.006 > drawing.SEAT_TOP + 0.003
    end_left = drawing.END_CENTER[0] - geometry.HUB_BARREL_DIA / 2.0 * drawing._S
    end_right = drawing.END_CENTER[0] + geometry.HUB_BARREL_DIA / 2.0 * drawing._S
    bore_x, bore_y = drawing.END_KEEP["BoreDia"]
    # Right of the end view, so its leader enters the bore from the right,
    # clear of the six-o'clock seam and its callout.
    assert bore_x - half(dt_crank_hub_notes.BORE_CALLOUT) > end_right
    assert bore_y < drawing.END_CENTER[1]
    # The reference seat length prints right of the outboard end, short of
    # the end view, its value clear of the seat diameter's dimension line
    # above (none of it under the line's lower arrow: Opus review at
    # 7fe9d97bd).
    seat_len_x, _ = drawing.SIDE_KEEP["SeatLength"]
    seat_len_half = max(len("(.31)"), len(dt_crank_hub_notes.SEAT_LENGTH_CALLOUT)) * char_w / 2.0
    assert seat_len_x + seat_len_half < end_left
    assert seat_len_x - seat_len_half > drawing.SIDE_KEEP["SeatDia"][0]
    # The seam's radial station stands between the seat diameter's line and
    # the end view, level with the seam and clear of the seat length's block.
    station_x, station_y = drawing.SEAM_STATION_TEXT_XY
    station_half = len(".38") * char_w / 2.0
    assert drawing.SIDE_KEEP["SeatDia"][0] + 0.002 < station_x - station_half
    assert station_x + station_half < end_left
    assert drawing.SEAM_CENTER[1] < station_y < drawing.END_CENTER[1]
    assert station_y - 0.003 > drawing.SIDE_KEEP["SeatLength"][1] + 0.006
    # The bore pick sits on the bore circle, off the centre mark's arms.
    bx, by = drawing.BORE_EDGE_PICK
    r = geometry.HUB_BORE_DIA / 2.0 * drawing._S
    assert (bx - drawing.END_CENTER[0]) ** 2 + (by - drawing.END_CENTER[1]) ** 2 == pytest.approx(r**2)
    assert bx < drawing.END_CENTER[0] and by > drawing.END_CENTER[1]
    # The numbered notes stand bottom left: under the overall's row, left of
    # the title block (x 0.216), inside the border.
    notes_x, notes_y = drawing.NOTES_XY
    note_lines = dt_crank_hub_notes.SHEET_NOTES.splitlines()
    assert notes_x > 0.0127 and notes_x + max(map(len, note_lines)) * char_w < 0.216
    assert notes_y < min(row[1] for row in drawing.SIDE_KEEP.values()) - 0.015
    assert notes_y - len(note_lines) * 0.006 > 0.0127
    assert seat_block[1] < drawing.ISO_NOTE_XY[0] and end_left > drawing.OUTBOARD_X
    # Both turned diameters stand left of the inboard end, the relief's nearer,
    # their values side by side on the axis without touching.
    relief_x = drawing.SIDE_KEEP["ReliefDia"][0]
    barrel_x = drawing.SIDE_KEEP["BarrelDia"][0]
    assert barrel_x < relief_x < drawing.INBOARD_X
    relief_half = len("Ø16.50") * char_w / 2.0
    barrel_label = f"Ø{geometry.HUB_BARREL_DIA:.2f}"
    assert barrel_x + len(barrel_label) * char_w / 2.0 < relief_x - relief_half
    assert relief_x + relief_half < drawing.INBOARD_X


def test_station_reference_sketch_lies_in_the_side_view_plane() -> None:
    # A standalone reference sketch imports its dimension natively only on the
    # plane of the view that prints it; on Front, the *Right side view got the
    # sketch but no ServicePinStation (run 20260922T020620997Z-4a7ef16e).
    assert "ServicePinStation" in drawing.SIDE_KEEP


def test_centerline_pick_hits_barrel_face_not_the_cross_hole() -> None:
    x, y = drawing.BARREL_FACE_PICK
    assert drawing.RELIEF_X < x < drawing.SHOULDER_X
    assert drawing.BARREL_BOTTOM < y < drawing.BARREL_TOP
    hole_x, hole_y = drawing.SERVICE_PIN_CENTER
    hole_r = drawing.SERVICE_PIN_DIA / 2.0 * drawing._S
    assert (x - hole_x) ** 2 + (y - hole_y) ** 2 > hole_r**2


def test_callout_prose_stays_out_of_every_part_recipe() -> None:
    # Codex #361: callout wording lives in drawing-only *_notes modules, so a
    # prose edit re-keys drawings, never a crank part or an assembly.
    from _buildgraph import module_deps_of

    scripts = Path(drawing.__file__).parent
    notes = {"dt_crank_hub_notes", "dt_crank_arm_notes", "dt_crankshaft_notes"}

    def reached(stem: str) -> set[str]:
        return {Path(str(dep)).stem for dep in module_deps_of(scripts / f"{stem}.py")}

    for stem in (
        "build_dt_crank_hub",
        "build_dt_crank_arm",
        "build_dt_vn_crank_hub_pin",
        "build_dt_crankshaft",
        "build_dt_crank_handle_pivot_screw",
        "build_dt_drive_train_assembly",
        "_dt_drive_train_interference",
    ):
        assert not reached(stem) & notes, stem
    assert "dt_crank_hub_notes" in reached("draw_dt_crank_hub")
    assert "dt_crank_arm_notes" in reached("draw_dt_crank_arm")
    assert "dt_crankshaft_notes" in reached("draw_dt_crankshaft")


# drawing-guidelines.md rule 7 (notes: few, flagged, never a method): at most four short lines. Codex #892
# (PRRT_kwDOPHDy386mMQpe): the generated seat callout printed five.
CALLOUT_LINE_CAP = 4


@pytest.mark.parametrize(
    "name, text",
    [
        ("SEAT_CALLOUT", dt_crank_hub_notes.SEAT_CALLOUT),
        ("SEAM_CALLOUT", dt_crank_hub_notes.SEAM_CALLOUT),
        ("BORE_CALLOUT", dt_crank_hub_notes.BORE_CALLOUT),
        ("CROSS_HOLE_CALLOUT", dt_crank_hub_notes.CROSS_HOLE_CALLOUT),
        ("SHOULDER_ROOT_CALLOUT", dt_crank_hub_notes.SHOULDER_ROOT_CALLOUT),
    ],
)
def test_every_generated_callout_stays_within_four_lines(name: str, text: str) -> None:
    assert len(text.splitlines()) <= CALLOUT_LINE_CAP, (name, text.splitlines())


def test_u29_walls_hold_at_the_seat_bores_printed_limits() -> None:
    # Main 2026-09-25: the arm is 1-in CF flat, held to 0.004 in on width
    # (OnlineMetals, Speedy Metals), not 0.003; and the cheek must come from
    # the seat bore's REAL limits. MHA-DT-06 bores the seat first at .XX; the
    # MHA-DT-31 seat is turned to it less the slip (fit audit question 21), so
    # it may be the bore's minimum less .003, and the seam hole is the 5/32
    # drill at its DRILLED HOLES maximum.
    mm = 25.4
    assert geometry.ARM_WIDTH_STOCK_MINUS == pytest.approx(0.004 * mm)
    bore_max = geometry.HUB_SEAT_DIA + 0.01 * mm
    bore_min = geometry.HUB_SEAT_DIA - 0.01 * mm
    cheek = geometry.wall_after_edge_break(
        geometry.ARM_WIDTH - geometry.ARM_WIDTH_STOCK_MINUS, bore_max
    )
    assert geometry.SEAM_HOLE_DIA_MAX == pytest.approx((5 / 32 + 0.004) * mm)
    web = geometry.wall_after_edge_break(
        bore_min - 0.003 * mm - geometry.SEAM_HOLE_DIA_MAX, geometry.HUB_BORE_DIA_MAX
    )
    assert cheek >= geometry.WALL_TARGET_MM
    assert web >= geometry.WALL_TARGET_MM
    assert geometry.ARM_CHEEK_WORST_MM == pytest.approx(cheek)
    assert geometry.SEAM_WEB_WORST_MM == pytest.approx(web)


def test_service_pin_station_reference_is_saved_hidden_and_imported_per_view() -> None:
    # #880: a reference sketch owns printed dimensions but no geometry, so the
    # part saves it hidden (no assembly instance renders it) and the drawing
    # shows it per view through _drawing_hidden_sketches to import them.
    assert "ServicePinStationReference" in dt_crank_hub_spec.DRAWING_DIMENSIONS


def test_assembly_match_drill_stays_inside_the_no3_taper_pin_across_the_hub() -> None:
    """#1678: the drill run through MHA-DT-31's pilot and MHA-DT-11 at assembly
    must stay under the bought No. 3 taper pin's worst-case diameter at the
    hub's far barrel wall, even at DRILLED HOLES oversize.  #9 (max .2000)
    fails that check (.1958 worst pin); #14 (max .1860) leaves +.0098 in ream
    stock at the hub exit and +.0152 in at the shaft exit."""
    import dt_crank_pin_ring_spec as ring
    import dt_crank_pin_spec as pin
    from _hole_spec import HoleSpec, blind_cut_dia_mm
    from _printed_tolerance import drilled_oversize_mm

    taper = (pin.BIG_END_DIA - pin.SMALL_END_DIA) / pin.PIN_LENGTH
    big_min = pin.BIG_END_DIA + pin.BIG_END_DIA_BAND[1]
    proud_max = (pin.RING_HOLE_X + pin.RING_HOLE_X_BAND) + ring.WIRE_DIA / 2.0 + ring.HUB_CLEARANCE
    barrel_max = geometry.HUB_BARREL_DIA + geometry.GENERAL_2PL_TOL_MM
    hub_exit_worst = big_min - taper * (proud_max + barrel_max)
    shaft_exit_worst = big_min - taper * (proud_max + (barrel_max + geometry.SHAFT_DIA) / 2.0)
    oversize = drilled_oversize_mm(unit=geometry.UNIT)

    pilot_max = blind_cut_dia_mm(dt_crankshaft_spec.PIN_HOLE_SPEC) + oversize
    assert dt_crankshaft_spec.PIN_HOLE_SPEC == dt_crank_hub_spec.SERVICE_PIN_HOLE_SPEC
    assert hub_exit_worst - pilot_max > 0.009 * 25.4
    assert shaft_exit_worst - pilot_max > 0.015 * 25.4
    # Negative control: the former #9 drill exceeds the No. 3 pin at hub exit.
    drill_9_max = blind_cut_dia_mm(HoleSpec("drilled_number", "#9")) + oversize
    assert drill_9_max > hub_exit_worst

"""Offline contracts for the pinion-lift-rod drawing."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

import _config
import _fit_shaft_h

import build_dt_pinion_lift_rod as part
import draw_dt_pinion_lift_rod as drawing
import dt_pinion_lever_geometry as lever
import dt_pinion_lift_rod_spec
import pinion_rig_layout
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-pinion-lift-rod.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/dt-pinion-lift-rod.pdf")
    assert drawing.PNG.as_posix().endswith("/png/dt-pinion-lift-rod_drawing.png")
    assert (
        DRAWINGS_BY_NAME["dt_pinion_lift_rod"].script
        == Path(drawing.__file__).resolve()
    )
    assert "draw_dt_pinion_lift_rod.py" in PRECISION_MIGRATED_DRAWINGS


def test_spec_is_the_single_source_of_drawing_dimensions() -> None:
    assert part.DRAWING_DIMENSIONS is dt_pinion_lift_rod_spec.DRAWING_DIMENSIONS
    marked = set().union(*dt_pinion_lift_rod_spec.DRAWING_DIMENSIONS.values())
    kept = set(drawing.RIGHT_KEEP) | set(drawing.DETAIL_KEEP) | set(drawing.FLATS_KEEP)
    assert kept == marked
    assert set(drawing.DETAIL_KEEP) == {"PinHoleDia", "PinHoleZ"}
    assert set(drawing.FLATS_KEEP) == dt_pinion_lift_rod_spec.DRAWING_DIMENSIONS["FlatProfile"]


def test_no_dimension_carries_a_size_band() -> None:
    # drawing-guidelines.md rule 4 (form 4's last sentence): the O.D. is 1/4
    # ground rod as supplied and prints the stock, not limits; its flank keeps
    # the one roughness symbol (rule 6, it turns in the blocks), and everything
    # else rides the title block at the part-authored places.
    assert dt_pinion_lift_rod_spec.ROD_DIA_BAND == _fit_shaft_h.SHAFT_H
    assert model_toleranced_dimensions(part) == {}
    (control,) = dt_pinion_lift_rod_spec.SURFACE_FINISHES
    assert control.key == "bearing" and control.roughness_um == 1.6
    assert control.face.diameter_mm == dt_pinion_lift_rod_spec.ROD_DIA
    assert dt_pinion_lift_rod_spec.DRAWING_PRECISION_BY_NAME["RodDia"] == 4
    assert dt_pinion_lift_rod_spec.DRAWING_PRECISION_BY_NAME["PinHoleZ"] == 2


def test_pin_hole_sits_at_the_lever_mid_engagement() -> None:
    # U36: the pin crosses the rod where it crosses the lever hub, half the
    # hub's bore depth in from the front end, which seats on the bore floor.
    assert lever.ROD_PIN_HOLE_FROM_END == lever.BORE_DEPTH / 2.0
    assert lever.ROD_PIN_HOLE_FROM_END == pytest.approx(0.16 * 25.4)
    assert dt_pinion_lift_rod_spec.LEVER_NUMBER in dt_pinion_lift_rod_spec.PIN_HOLE_CALLOUT


def test_the_lathe_sizes_live_on_the_side_view_plane() -> None:
    # drawing-guidelines.md rule 11 (turned parts read like the lathe): one
    # Right-Plane half-profile carries the diameter, body, crown and overall,
    # so they all import into the side view; the pin hole shares that plane.
    assert set(dt_pinion_lift_rod_spec.DRAWING_DIMENSIONS["RodProfile"]) == set(
        drawing.RIGHT_KEEP
    )


def test_the_overall_is_a_reference_and_the_body_length_controls() -> None:
    # Rule 10: the overall to the crown apex is real and conspicuous, printed
    # in parentheses; the body length carries the .XX band the rig stack reads.
    assert dt_pinion_lift_rod_spec.DRAWING_REFERENCE_DIMENSIONS == {"RodOverall"}
    assert dt_pinion_lift_rod_spec.DRAWING_PRECISION["RodProfile"]["RodBody"] == 2
    # Below the rod, the overall outermost.
    assert drawing.RIGHT_KEEP["RodOverall"][1] < drawing.RIGHT_KEEP["RodBody"][1]
    assert drawing.RIGHT_KEEP["RodBody"][1] < drawing.RIGHT_CENTER[1]


def test_the_body_length_exception_names_the_rig_stacks() -> None:
    # Owner ruling 2026-10-19 (RV-01): the rim-flush rig stacks read the body
    # length, so the review's "tolerance the overall" fix is declared away.
    import pinion_rig_layout
    from machinist_exceptions import load_exceptions

    entries = load_exceptions(_config.CONFIG_DIR, "dt_pinion_lift_rod", "part")
    assert [(e.id, e.kind) for e in entries] == [("RV-01", "accept")]
    entry = entries[0]
    spec = dt_pinion_lift_rod_spec
    assert "body length" in entry.where and "reference overall" in entry.where
    assert spec.CAP_R == pytest.approx(0.19 * 25.4)
    assert "SR.19" in entry.where
    for stack in ("lift_rod_seat_stack", "lever_north_travel_stack"):
        assert stack in entry.reason
        assert callable(getattr(pinion_rig_layout, stack))


def test_the_stock_diameter_prints_reference_and_names_its_mate() -> None:
    # drawing-guidelines.md rule 4: a diameter bought to size and never cut
    # prints the stock, REF, not limits of size (Codjiflo #3550 r1).  The mate
    # it names is the MHA-DT-23 cams it slides into; the MHA-DT-18 lift bores
    # and the MHA-DT-16 hub bore are F drills that ask nothing of it.
    spec = dt_pinion_lift_rod_spec
    assert spec.STOCK_DIMENSIONS == {"RodDia"}
    assert not spec.STOCK_DIMENSIONS & spec.DRAWING_REFERENCE_DIMENSIONS
    assert spec.ROD_DIA == pytest.approx(0.25 * 25.4)
    callout = spec.ROD_DIA_CALLOUT
    assert callout == f"1/4 GROUND ROD, AS SUPPLIED\nSLIDES IN 2X {spec.CAM_NUMBER}"
    assert _config.parts("dt-pinion-cam")["number"] == spec.CAM_NUMBER
    assert spec.PIVOT_BLOCK_NUMBER not in callout
    assert drawing.DIMENSION_CALLOUTS["RodDia"] == callout
    assert "\n" in callout  # multi-line: below the value, where it prints
    # No necessity entry defends a printed band any more.
    assert not (_config.CONFIG_DIR / "necessity" / "dt-pinion-lift-rod.yaml").exists()


def test_the_sheet_has_no_general_notes() -> None:
    # Machinist review r1: the crown note floated far from the feature it
    # governs; the SR on the side view defines the crown.
    assert not hasattr(dt_pinion_lift_rod_spec, "DRAWING_NOTES")


def test_view_scales_are_explicit() -> None:
    assert drawing.SHEET_SCALE == (1.0, 1.0)
    assert drawing.DETAIL_SCALE == (5, 1)
    assert dt_pinion_lift_rod_spec.ISOMETRIC_VIEW_NOTE == "ISOMETRIC VIEW SCALE 1:2"


_IN = 25.4
spec = dt_pinion_lift_rod_spec


def test_each_flat_covers_its_cams_feeler_set_range() -> None:
    # Rule-23 retention, owner ruling 2026-11-07 (owner question 2, option
    # A): each flat covers twice its screw's half range plus the #2-56 major
    # and sits on the nominal tap station (owner_q2_rule23_sketch.py, panel
    # 2).  Owner ruling C7 (2026-11-24, "Yes: ranges, longer flats, no leaf
    # miking."): both flats are .30; the least .01 step is the guard.
    # #1038 re-pitch: the 6.06 drum moves the front cam .42 in (10.668) aft.
    # #3042: the inch leaves (.010, .019, .035, D .053) restation both cams a
    # thousandth or so.  Owner ruling C7 (2026-11-24): each feeler term is its
    # range's larger deviation off the model leaf, tolerance included.
    assert spec.SCREW_FROM_RIM["front"] == pytest.approx(7.0776 * _IN, abs=1e-3)
    assert spec.SCREW_FROM_RIM["back"] == pytest.approx(0.66791 * _IN, abs=1e-3)
    small = max(
        abs(end - pinion_rig_layout.FRONT_BLOCK_FEELER)
        for end in pinion_rig_layout.FRONT_BLOCK_GAP
    )
    front = spec.SCREW_STATION_TERMS["front"]
    assert front["front cam leaf, its range"] == pytest.approx(small)
    assert front["front block gap, its range"] == pytest.approx(small)
    assert front["drum end gap, its range"] == pytest.approx(
        max(
            abs(end - pinion_rig_layout.DRUM_END_SHIM)
            for end in pinion_rig_layout.DRUM_END_GAP
        )
    )
    assert spec.SCREW_STATION_TERMS["back"]["back cam leaf F, its range"] == pytest.approx(
        max(
            abs(end - pinion_rig_layout.BACK_COLLAR_LEAF_F)
            for end in pinion_rig_layout.BACK_COLLAR_GAP
        )
    )
    assert spec.SCREW_HALF_RANGE["front"] == pytest.approx(0.0855 * _IN, abs=1e-3)
    assert spec.SCREW_HALF_RANGE["back"] == pytest.approx(0.0505 * _IN, abs=1e-3)
    for key, length in (("front", spec.FRONT_FLAT_LEN), ("back", spec.BACK_FLAT_LEN)):
        need = 2.0 * spec.SCREW_HALF_RANGE[key] + spec.CAM_SET_SCREW_MAJOR_MAX
        assert need <= spec.FLAT_LEN_NEEDED[key] < need + 0.01 * _IN
        assert spec.FLAT_LEN_NEEDED[key] <= length
    # The ranges alone need .26 and .19; the owner's flats are .30.
    assert spec.FLAT_LEN_NEEDED == pytest.approx(
        {"front": 0.26 * _IN, "back": 0.19 * _IN}
    )
    assert spec.FRONT_FLAT_LEN == spec.BACK_FLAT_LEN == pytest.approx(0.30 * _IN)
    # R8 review #2: the printed rim-side edges sit on the .XX grid.  Each is
    # the grid point nearest centring its flat on the tap station that still
    # holds the screw point on the flat at both bands' worst case.
    assert spec.FRONT_FLAT_EDGE_FROM_RIM == pytest.approx(6.93 * _IN)
    assert spec.BACK_FLAT_EDGE_FROM_RIM == pytest.approx(0.52 * _IN)
    assert spec.FRONT_FLAT_FROM_RIM == pytest.approx(7.08 * _IN)
    assert spec.BACK_FLAT_FROM_RIM == pytest.approx(0.67 * _IN)
    band = 0.01 * _IN
    point_r = spec.SET_SCREW_POINT_DIA / 2.0
    for key in ("front", "back"):
        edge, length = spec.FLAT_EDGE_FROM_RIM[key], spec.FLAT_LEN[key]
        assert edge / (0.01 * _IN) == pytest.approx(round(edge / (0.01 * _IN)), abs=1e-9)
        screw, half = spec.SCREW_FROM_RIM[key], spec.SCREW_HALF_RANGE[key]
        assert edge + band <= screw - half - point_r
        assert edge - band + length - band >= screw + half + point_r
        assert abs(spec.FLAT_FROM_RIM[key] - screw) <= 0.01 * _IN


def test_the_screw_point_lands_on_its_flat_at_the_worst_case() -> None:
    # Every rig band and set error, plus the flats' own printed stations and
    # lengths: the point (one pitch off the major each side) stays on its
    # flat, and the shallowest flat is still wider than the point.
    assert spec.SET_SCREW_POINT_DIA == pytest.approx(
        spec.CAM_SET_SCREW_MAJOR_MAX - 2.0 * spec.CAM_SET_SCREW_PITCH
    )
    # .0028 in spare on the shortest .01 step before the inch leaves'
    # tolerance was booked, under .0001 in after (#3042); the owner's .30
    # flats (C7) leave .0218 in on the ranges (the rig flush at ±.005, R23).
    assert spec.SCREW_POINT_ON_FLAT_MARGIN_MM > 0.0
    assert spec.SCREW_POINT_ON_FLAT_MARGIN_MM == pytest.approx(0.5531, abs=0.0005)
    assert spec.FLAT_CHORD_MIN > spec.SET_SCREW_POINT_DIA
    # For the record (owner sketch: the front flat can show past its hub;
    # owner ruling C7 accepts more showing): with the flats' own .XX bands the
    # front shows .0865 and reaches .066 under the front block's bore mouth;
    # the back flat shows .051 and stays clear of its block.
    assert spec.FLAT_HUB_COVER_MM["front"] == pytest.approx(
        -0.0865 * _IN, abs=0.0002 * _IN
    )
    assert spec.FLAT_HUB_COVER_MM["back"] == pytest.approx(
        -0.0512 * _IN, abs=0.0002 * _IN
    )
    assert spec.FLAT_TO_BLOCK_MM["front"] == pytest.approx(
        -0.0660 * _IN, abs=0.0002 * _IN
    )
    assert spec.FLAT_TO_BLOCK_MM["back"] > 0.0


def test_the_flats_take_the_fulcrum_shafts_depth_and_name_their_mate() -> None:
    import pinion_rig_fitup

    assert spec.FLAT_DEPTH == pytest.approx(0.012 * _IN)
    assert spec.ACROSS_FLAT == pytest.approx(0.238 * _IN)
    assert pinion_rig_fitup.FRONT_COLLAR_LEAF == pytest.approx(
        spec._CAM_FRONT_FACE_Z["front"] - spec._rig.FRONT_BLOCK_Z0 - spec._rig.BLOCK_DEPTH
    )
    assert spec.CAM_NUMBER == _config.parts("dt-pinion-cam")["number"]
    assert f"2X {spec.CAM_NUMBER}" in spec.ACROSS_FLAT_CALLOUT
    # Round-6 review #2 (rule 7): at most two lines of words under the value;
    # VIEW B shows the flats in line on one side.  R8 review #0: two short
    # lines, so the text hanging left of its dimension line stays inside the
    # border.
    assert spec.ACROSS_FLAT_CALLOUT == f"SET SCREW FLATS\nFOR 2X {spec.CAM_NUMBER}"
    assert drawing.DIMENSION_CALLOUTS["AcrossFlat"] == spec.ACROSS_FLAT_CALLOUT
    # Round-6 review #3: location dimensions carry only value and band; their
    # extension lines land on the crown rim and the flat end.
    for name in ("FrontFlatFromRim", "BackFlatFromRim", "PinHoleZ"):
        assert name not in drawing.DIMENSION_CALLOUTS
    assert not hasattr(spec, "FLAT_STATION_CALLOUT")
    # R8 review #2: two-place stations.  The across-flat keeps three: at .24
    # +-.01 the largest size reaches the full rod and leaves no flat to seat
    # the point (R8 review #3 declined).
    assert spec.DRAWING_PRECISION["FlatProfile"] == {
        "FrontFlatLen": 2,
        "BackFlatLen": 2,
        "FrontFlatFromRim": 2,
        "BackFlatFromRim": 2,
        "AcrossFlat": 3,
    }
    assert 0.24 * _IN + 0.01 * _IN >= spec.ROD_DIA - 1e-9
    assert part.V_FLATS > 0.0


def test_the_restated_cam_values_match_the_cam_spec() -> None:
    # The rod spec cannot import the cam spec (which reads the rod's
    # diameter); the drawing proves the restatement at import.
    import dt_pinion_cam_spec as cam

    assert drawing._CAM_DRIFT == {}
    assert spec.CAM_UNIT == cam.UNIT
    assert spec.CAM_SET_SCREW_MAJOR_MAX == pytest.approx(cam.SET_SCREW_MAJOR_MAX_MM)


def test_the_flat_normal_is_the_cams_screw_axis_in_the_rod_frame() -> None:
    # Transform2 rows: world = local @ rows.  The cam's tap enters its heavy
    # side from cam-local -Y; taken to the world through the cam's rows and
    # back into the rod through the rod's, it is the flats' outward normal.
    import build_dt_drive_train_assembly as drive
    import build_dt_pinion_cam as cam_build

    assert cam_build._TAP_PLANE_Y < 0.0
    assert spec.CAM_SET_SCREW_AXIS_LOCAL == (0.0, -1.0, 0.0)
    assert spec.ROD_PHASE_DEG == drive.LEVER_TILT_DEG
    world = [
        sum(spec.CAM_SET_SCREW_AXIS_LOCAL[i] * drive.PINION_CAM_ROWS[i][j] for i in range(3))
        for j in range(3)
    ]
    local = [
        sum(drive.LIFT_ROD_ROWS[i][j] * world[j] for j in range(3)) for i in range(3)
    ]
    assert spec.FLAT_NORMAL_LOCAL == pytest.approx(tuple(local), abs=1e-9)
    assert spec.FLAT_NORMAL_LOCAL == pytest.approx(
        (-math.sin(math.radians(10.0)), -math.cos(math.radians(10.0)), 0.0)
    )
    # Measured about the rod's +Z from the pin hole's axis (local X).
    assert spec.FLAT_NORMAL_FROM_PIN_AXIS_DEG == pytest.approx(-100.0)


def test_the_flats_are_the_angular_datum_the_pin_hole_follows() -> None:
    # The cams are staked on the flats before the pin hole is match-drilled
    # through the lever hub, so the sheet prints no clocking between them.
    import dt_drive_train_steps as steps

    assert steps.step_number("cam-collars-set") < steps.step_number("lever-pin-set")
    # Round-6 review #1: the letter alone, and the standard rotation note; no
    # clocking angle to the pin hole.
    assert drawing.FLATS_LABEL == "VIEW B\nROTATED 180°"
    assert "DEG" not in drawing.FLATS_LABEL
    assert "EDGE" not in drawing.FLATS_LABEL


def test_view_b_looks_square_at_the_flats() -> None:
    rows = part.flats_view_rows()
    x, y, z = rows[0:3], rows[3:6], rows[6:9]
    for a, b, want in ((x, x, 1.0), (y, y, 1.0), (z, z, 1.0), (x, y, 0.0), (y, z, 0.0), (x, z, 0.0)):
        assert sum(p * q for p, q in zip(a, b)) == pytest.approx(want, abs=1e-12)
    # Right-handed, the crown end screen-left as on the side view, flats up,
    # and the line of sight normal to the plane holding the axis and normal.
    assert tuple(z) == pytest.approx(
        (x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0])
    )
    assert tuple(x) == (0.0, 0.0, -1.0)
    assert tuple(y) == spec.FLAT_NORMAL_LOCAL
    assert drawing.FLATS_VIEW == spec.FLATS_VIEW
    # All of VIEW B's sizes above the rod, the across-flat off the crown end.
    top = drawing.FLATS_CENTER[1] + spec.ROD_DIA / 2000.0
    for name, (_, y_sheet) in drawing.FLATS_KEEP.items():
        if name != "AcrossFlat":
            assert y_sheet > top
    assert drawing.FLATS_KEEP["AcrossFlat"][0] < drawing.FLATS_CENTER[0] - drawing.HALF_SPAN


def test_view_b_arrow_lies_along_its_line_of_sight_in_the_end_view() -> None:
    # Round-6 review #1: VIEW B's line of sight (FLATS_VIEW's third row) is
    # square to the rod axis, so it lies in the plane of the end view from the
    # flat front end (*Back: sheet x = model -X, sheet y = +Y), right of the
    # side view at its height, and not in the side view's own plane.
    rows = part.flats_view_rows()
    z = rows[6:9]
    assert z[2] == pytest.approx(0.0, abs=1e-12)
    assert abs(z[0]) > 0.9  # within 10 deg of the side view's own line of sight
    assert drawing.VIEW_B_EYE == pytest.approx((-z[0], z[1]))
    assert drawing.END_CENTER[1] == drawing.RIGHT_CENTER[1]
    assert drawing.END_CENTER[0] > drawing.RIGHT_CENTER[0] + drawing.HALF_SPAN + 0.03
    # The arrow comes from the eye's side, points at the rod's centre and
    # stops short of its outline.
    tip, tail = drawing.VIEW_B_ARROW_TIP, drawing.VIEW_B_ARROW_TAIL
    run = (tip[0] - tail[0], tip[1] - tail[1])
    length = math.hypot(*run)
    assert (run[0] / length, run[1] / length) == pytest.approx(
        (-drawing.VIEW_B_EYE[0], -drawing.VIEW_B_EYE[1])
    )
    assert math.dist(tip, drawing.END_CENTER) > spec.ROD_DIA / 2000.0 + 0.001
    assert drawing.VIEW_LETTER == "B"
    # Inside the border, clear of DETAIL A's circle (x 0.300..0.370, y <= 0.167).
    assert drawing.VIEW_B_LETTER_XY[0] + drawing.VIEW_LETTER_HEIGHT < 0.419 - 0.010
    assert min(tip[1], tail[1]) - drawing.VIEW_LETTER_HEIGHT > 0.167 + 0.020


CAP_SAG_M = spec.CAP_SAG / 1000.0


def test_across_flat_text_leaves_its_lines() -> None:
    # Round-6 review #4: the across-flat text sits below its lower witness, on
    # its own dimension line, left of the crown; the back station's text ends short of
    # the rim witness.  R7 review #1: the words are the dimension's own
    # below-text callout, so there is no separate leadered note to stray.
    text_x, text_y = drawing.FLATS_KEEP["AcrossFlat"]
    lower_witness_y = drawing.FLATS_CENTER[1] - spec.ROD_DIA / 2000.0
    assert text_y < lower_witness_y - 0.008
    assert text_x < drawing._RIM_X - CAP_SAG_M - 0.005
    # R8 render: SolidWorks hangs the text LEFT of its dimension line, its
    # widest line ending at the line (the 32-glyph line measured 80.4 mm,
    # ~2.52 mm a glyph, and ran through the inner border at 0.0127).  The
    # widest line now keeps 10 mm of air to the border, and the three text
    # rows stay above the 1:2 isometric's top (y ~0.109).
    widest = max(len(line) for line in spec.ACROSS_FLAT_CALLOUT.splitlines())
    assert len(spec.ACROSS_FLAT_CALLOUT.splitlines()) <= 2
    assert text_x - widest * 0.00252 > 0.0127 + 0.010
    assert text_y - 0.015 > 0.109
    station_x, _ = drawing.FLATS_KEEP["BackFlatFromRim"]
    assert station_x + 2 * 0.0025 + 0.005 < drawing._RIM_X

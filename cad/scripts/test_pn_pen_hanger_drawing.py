"""Offline contracts for the pen hanger (MHA-PN-02) and its drawing."""

from __future__ import annotations

import inspect
import math
import re

import pytest

import draw_pn_pen_hanger as draw
import pn_pen_hanger_spec as spec
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import printed_band_mm


def test_hanger_screw_and_pin_holes_align_with_wheel_bar() -> None:
    import build_mg_magnifier_assembly as magnifier
    import mg_wheel_bar_geom as bar_geom

    # 2x #4-40 screw holes align with wheel bar taps in machine coordinates.
    hanger_screw_machine = [
        (spec.HANGER_POS[0] + x, spec.HANGER_POS[1] + y)
        for x, y in spec.SCREW_HOLES_XY
    ]
    bar_screw_machine = [
        (magnifier.WHEEL_BAR_X0 + bar_geom.LEFT_END_X + s, magnifier.WHEEL_BAR_Y)
        for s in bar_geom.HANGER_SCREW_STATIONS
    ]
    for got, exp in zip(hanger_screw_machine, bar_screw_machine, strict=True):
        assert got == pytest.approx(exp)

    # 2x #52 alignment pin holes align with wheel bar blind pin holes.
    hanger_pin_machine = [
        (spec.HANGER_POS[0] + x, spec.HANGER_POS[1] + y)
        for x, y in spec.PIN_HOLES_XY
    ]
    bar_pin_machine = [
        (
            bar_geom.HANGER_PIN_MACHINE_X,
            magnifier.WHEEL_BAR_Y + bar_geom.BAR_TOP_ABOVE_ROW - drop,
        )
        for drop in bar_geom.HANGER_PIN_DROPS
    ]
    for got, exp in zip(hanger_pin_machine, bar_pin_machine, strict=True):
        assert got == pytest.approx(exp)

    # Strap seats on bar front face, top flush with bar top.
    assert spec.HANGER_POS[2] + spec.STRAP_Z[1] == pytest.approx(magnifier.BAR_FRONT_Z)
    assert spec.HANGER_POS[1] == pytest.approx(
        magnifier.WHEEL_BAR_Y + bar_geom.BAR_TOP_ABOVE_ROW
    )
    assert spec.STRAP_Z[1] - spec.STRAP_Z[0] == pytest.approx(0.125 * 25.4)
    assert spec.SCREW_HOLE_SPEC.kind == "drilled_number"
    assert spec.SCREW_HOLE_DIA > spec.HANGER_SCREW_DIA
    # Engagement >= 1.5D through thickest strap and never exits bar back.
    assert spec.HANGER_THREAD_ENGAGEMENT_MIN >= 1.5 * spec.HANGER_SCREW_DIA
    assert spec.SCREW_HEAD_BEARING_MIN > 0.0


def test_screw_and_pin_holes_keep_walls_and_head_clearance() -> None:
    assert spec.SCREW_HOLE_WALL_MIN >= WALL_TARGET_MM
    assert spec.PIN_TOP_WALL_MIN >= WALL_TARGET_MM
    assert spec.PIN_TO_PIN_WEB_MIN >= WALL_TARGET_MM
    assert spec.SCREW_TO_PIN_WEB_MIN >= WALL_TARGET_MM
    assert spec.HANGER_SCREW_HEAD_DIA / 2.0 < min(spec.SCREW_HOLE_EDGE_DISTANCES)
    assert spec.SCREW_RADIAL_CLEARANCE > 2.0 * printed_band_mm(3, unit=spec.UNIT)


def test_slots_centre_on_the_rod_line_and_clear_u_bends() -> None:
    import _recording_geometry as paper
    import pn_pen_rod_spec as rod

    assert spec.HANGER_POS[0] == paper.PEN_ROD_X
    assert spec.HANGER_POS[2] + spec.ROD_AXIS_Z == pytest.approx(paper.PEN_Z_MID)
    rod_max = rod.ROD_SECTION + rod.SECTION_BAND[0]
    rod_min = rod.ROD_SECTION + rod.SECTION_BAND[1]
    assert spec.SLOT_WIDTH == pytest.approx(0.201 * 25.4)
    assert spec.SLOT_FIT_FEELER == pytest.approx(0.007 * 25.4)
    assert spec.SLOT_WIDTH_LIMITS == pytest.approx(
        (rod_max, rod_min + spec.SLOT_FIT_FEELER)
    )
    assert spec.SLOT_WIDTH_LIMITS[0] < spec.SLOT_WIDTH < spec.SLOT_WIDTH_LIMITS[1]
    assert "SlotWidth" in spec.REFERENCE_DIMENSIONS
    # Worst lean over 1.69 in U-guide outer span stays under 0.25 deg.
    assert spec.GUIDE_OUTER_SPAN == pytest.approx(1.69 * 25.4)
    assert math.degrees(math.atan(spec.SLOT_FIT_FEELER / spec.GUIDE_OUTER_SPAN)) < 0.25
    # Slots stay clear of the R.06 inside bends.
    assert spec.GUIDE_BEND_TANGENT_Z > spec.SLOT_BOTTOM_Z
    # Slot bottom & R.08 MAX fillets clear largest rod back corners.
    assert spec.SLOT_BOTTOM_GAP_MIN > spec.SLOT_CORNER_R_MAX
    assert spec.GUIDE_ARM_COVER_MIN > 0.0
    assert spec.SLOT_CORNER_R_TOL_TYPE == 6


def test_both_slot_walls_keep_the_floor_at_the_printed_worst_case() -> None:
    assert spec.GUIDE_PLATE_WIDTH == pytest.approx(0.48 * 25.4)
    assert min(spec.NEAR_ARM_MIN, spec.FAR_ARM_MIN) >= WALL_TARGET_MM
    assert spec.STRAP_BOT_X == (
        -spec.GUIDE_PLATE_WIDTH / 2.0,
        spec.GUIDE_PLATE_WIDTH / 2.0,
    )


def test_strap_and_u_guide_stock_match_registry() -> None:
    import _config

    row = _config.parts("pn-pen-hanger")
    assert spec.STRAP_T == pytest.approx(0.125 * 25.4)
    assert spec.GUIDE_SHEET_T == pytest.approx(0.063 * 25.4)
    assert spec.GUIDE_BEND_R_IN == pytest.approx(0.06 * 25.4)
    assert spec.STRAP_TOP_WIDTH == pytest.approx(0.76 * 25.4)
    assert spec.STRAP_TOP_WIDTH <= spec.FLAT_BAR_WIDTH
    assert "1/8 x 1-1/2" in row["material_specification"]
    assert ".063 C260" in row["material_specification"]


def test_strap_foot_stays_above_the_platen() -> None:
    import _paper_drive_placement as paper
    import pd_platen_spec as platen

    platen_top = paper.PLATEN_BOTTOM_Y + platen.PLATE_HEIGHT
    foot = spec.HANGER_POS[1] + spec.STRAP_BOT_Y
    assert foot == pytest.approx(spec.GUIDE_SPAN_Y[0])
    assert foot - platen_top >= 2.0


def test_both_guides_engage_the_rod_square_over_the_full_travel() -> None:
    import pn_pen_carriage_geom as carriage

    lower, upper = spec.GUIDE_SPAN_Y
    margin = spec.GUIDE_ENGAGE_MARGIN
    assert min(carriage.ROD_SQUARE_TOP_Y) >= upper + margin
    assert max(carriage.ROD_SQUARE_BOTTOM_Y) <= lower - margin
    assert max(carriage.CARRIAGE_TOP_Y) <= lower - margin


def test_drawing_keeps_exactly_the_marked_dimensions() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    maps = (
        draw.FRONT_KEEP,
        draw.SIDE_KEEP,
        draw.DETAIL_B_KEEP,
        draw.DETAIL_C_KEEP,
        draw.SECTION_KEEP,
    )
    kept: set[str] = set()
    for m in maps:
        assert not (kept & set(m)), kept & set(m)
        kept |= set(m)
    assert kept == marked
    assert set(spec.DRAWING_PRECISION_BY_NAME) == marked
    assert spec.DIMENSION_PREFIXES == {
        ("UpperSlotCorner", "SlotCornerR"): "2X R",
        ("UGuideProfile", "GuideBendRIn"): "2X R",
        ("PinHolesProfile", "PinHoleDia"): "2X <MOD-DIAM>",
    }
    for feature, name in spec.DIMENSION_PREFIXES:
        assert name in spec.DRAWING_DIMENSIONS[feature]
    assert spec.REFERENCE_DIMENSIONS == {
        "StrapThick",
        "PlateThick",
        "SlotWidth",
    }
    assert spec.DRAWING_PRECISION_BY_NAME["PinX"] == 3
    assert spec.DRAWING_PRECISION_BY_NAME["Pin1Y"] == 3
    assert spec.DRAWING_PRECISION_BY_NAME["Pin2Y"] == 3
    source = inspect.getsource(draw.build)
    assert "set_reference_dimension(" in source
    assert source.index("set_dimension_callouts(") < source.index(
        "set_reference_dimension("
    )


def test_views_and_notes_sit_clear_of_title_block_and_borders() -> None:
    # *Back: model +x prints left.
    assert draw._fx(spec.STRAP_TOP_X[0]) > draw._fx(spec.STRAP_TOP_X[1])
    # *Left: model +z (strap back) prints right, flanges point left toward front.
    assert draw._sz_side(spec.STRAP_Z[1]) > draw._sz_side(spec.PLATE_FRONT_Z)
    # Detail B callouts stay right of Detail B and left of isometric.
    assert draw.SCREW_CALLOUT_XY[0] > draw.DETAIL_B_CENTER[0]
    assert draw.PIN_CALLOUT_XY[0] > draw.DETAIL_B_CENTER[0]
    assert draw.ISO_CENTER[0] > draw.DETAIL_C_CENTER[0] + 0.04
    # Notes sit bottom-left, clear of Front bottom dims and title block.
    assert draw.NOTES_XY[0] >= 0.013
    assert draw.NOTES_XY[1] < draw.FRONT_KEEP["StrapTaperDx"][1] - 0.010
    # Isometric pictorial looks from the -Z front hemisphere onto the U-guide.
    assert spec.ISOMETRIC_OCTANT[2] < 0 and spec.ISOMETRIC_OCTANT[1] > 0
    assert "octant_view_name(" in inspect.getsource(draw.build)
    # Front top width and Detail B top dims stay well inside top border (0.2667 m)
    # and all three Detail B horizontal rows sit cleanly outside the detail circle.
    detail_b_top = draw.DETAIL_B_CENTER[1] + draw.DETAIL_B_RADIUS_MM * 0.003
    assert draw.FRONT_KEEP["StrapTopRun"][1] < 0.260
    assert draw.DETAIL_B_KEEP["ScrewX1"][1] > detail_b_top + 0.004
    assert draw.DETAIL_B_KEEP["ScrewX2"][1] < 0.262
    # Detail B circle encloses both +X and -X top datum corners with margin
    # (rule 9/10: never clip the datum corner anchoring locating dimensions).
    for corner_x in spec.STRAP_TOP_X:
        dist = math.hypot(
            corner_x - draw.DETAIL_B_ANCHOR_MM[0],
            0.0 - draw.DETAIL_B_ANCHOR_MM[1],
        )
        assert dist <= draw.DETAIL_B_RADIUS_MM - 0.8
    # Detail B caption sits cleanly below circle and above Section A-A top.
    detail_b_bottom = draw.DETAIL_B_CENTER[1] - draw.DETAIL_B_RADIUS_MM * 0.003
    section_top = draw.SECTION_CENTER[1] + (spec.STRAP_Z[1] - spec.PLATE_FRONT_Z) * 0.001
    assert detail_b_bottom - section_top >= 0.015
    assert section_top + 0.007 < draw.DETAIL_B_CAPTION_XY[1] < detail_b_bottom - 0.005
    # Section A-A caption clears title block (x >= 0.216) on right and notes below;
    # Detail B caption clears Section A-A's StrapThick callout in both X and Y.
    assert draw.SECTION_CAPTION_XY[0] < 0.195
    assert draw.SECTION_CAPTION_XY[1] > draw.NOTES_XY[1] + 0.013
    strap_thick_right = draw.STRAP_THICK_TEXT_XY[0] + draw._STRAP_THICK_TEXT_HALF_WIDTH
    assert draw.DETAIL_B_CAPTION_XY[0] - strap_thick_right >= 0.025
    # Shared slot centerline and post-rebuild style/endpoint readback stay wired.
    centerline_src = inspect.getsource(draw._add_slot_centerline)
    assert "_assert_centreline_placed(" in centerline_src
    assert "segment.Color" in centerline_src and "segment.Style" in centerline_src


def test_screw_hole_callout_is_a_native_drill_callout_size_first() -> None:
    native = {5: "", 6: "", 7: "2X <MOD-DIAM><hw-diam> <hw-thru>", 8: ""}
    rewritten = draw.screw_hole_callout_definitions(native)
    assert rewritten[7] == "2X <MOD-DIAM><hw-diam> DRILL <hw-thru>"
    with pytest.raises(RuntimeError):
        draw.screw_hole_callout_definitions(rewritten)


def test_notes_carry_no_dimensions_and_each_note_is_flagged() -> None:
    lines = spec.DRAWING_NOTES.splitlines()
    assert len(lines) <= 4
    for line in lines:
        assert not re.search(r"\d\.\d|\+/-|±", line), line
    numbers = [
        int(line.split(".", 1)[0])
        for line in lines
        if line[:1].isdigit()
    ]
    assert numbers == [spec.BOND_NOTE, spec.SLOTS_NOTE, spec.PIN_NOTE]
    all_callouts = [*spec.DIMENSION_CALLOUTS.values(), spec.PIN_HOLE_CALLOUT]
    flagged = {
        int(match)
        for callout in all_callouts
        for row in callout.splitlines()
        for match in re.findall(r"SEE NOTE (\d+)$", row)
    }
    assert flagged == set(numbers)
    for name, callout in spec.DIMENSION_CALLOUTS.items():
        assert len(callout.splitlines()) <= 2, name


def test_the_hanger_is_a_feature_export_part_with_one_owner_per_face() -> None:
    import export_features
    from _gtol_face import FaceGeometry

    manifest = export_features.requirement_manifest("pn_pen_hanger")
    kinds = {name: feat["kind"] for name, feat in manifest["features"].items()}
    assert kinds == {
        "strap_back": "face",
        "strap_front": "face",
        "top_end": "face",
        "foot": "face",
        "strap_edges": "profile",
        "screw_hole_1": "hole",
        "screw_hole_2": "hole",
        "pin_hole_1": "hole",
        "pin_hole_2": "hole",
        "guide_plates": "profile",
        "slots": "slot",
    }
    assert manifest["notes"]["manufacturing"] == spec.DRAWING_NOTES.splitlines()
    # Every synthetic face of the strap, bent U-guide, two screw holes, two pin
    # holes and both flange slots maps to exactly one feature owner.
    def plane(normal: tuple[float, float, float], offset_mm: float) -> FaceGeometry:
        point = tuple(value * offset_mm / 1000.0 for value in normal)
        return FaceGeometry(None, 4001, (*normal, *point), normal, ())

    def z_hole(dia_mm: float, x_mm: float, y_mm: float) -> FaceGeometry:
        r = dia_mm / 2.0
        box = tuple(
            v / 1000.0
            for v in (x_mm - r, y_mm - r, spec.STRAP_Z[0], x_mm + r, y_mm + r, spec.STRAP_Z[1])
        )
        return FaceGeometry(
            None,
            4002,
            (x_mm / 1000.0, y_mm / 1000.0, 0.0, 0.0, 0.0, 1.0, dia_mm / 2000.0),
            None,
            box,
        )

    def bend_cyl(radius_mm: float, y_mm: float) -> FaceGeometry:
        z_mm = spec.STRAP_Z[0] - spec.GUIDE_BEND_R_OUT
        return FaceGeometry(
            None,
            4002,
            (0.0, y_mm / 1000.0, z_mm / 1000.0, 1.0, 0.0, 0.0, radius_mm / 1000.0),
            None,
            (),
        )

    def slot_corner(x_mm: float, y_mm: float) -> FaceGeometry:
        z_mm = spec.SLOT_BOTTOM_Z - spec.SLOT_CORNER_R
        return FaceGeometry(
            None,
            4002,
            (x_mm / 1000.0, y_mm / 1000.0, z_mm / 1000.0, 0.0, 1.0, 0.0, spec.SLOT_CORNER_R / 1000.0),
            None,
            (),
        )

    left_off = sum(
        a * b for a, b in zip(draw._LEFT_N, (*spec.STRAP_OUTLINE[1], 0.0))
    )
    right_off = sum(
        a * b for a, b in zip(draw._RIGHT_N, (*spec.STRAP_OUTLINE[0], 0.0))
    )
    half_slot = spec.SLOT_WIDTH / 2.0
    synthetic: dict[str, list[FaceGeometry]] = {
        "strap_back": [plane((0.0, 0.0, 1.0), 0.0)],
        "strap_front": [plane((0.0, 0.0, -1.0), spec.STRAP_T)],
        "top_end": [plane((0.0, 1.0, 0.0), 0.0)],
        "foot": [plane((0.0, -1.0, 0.0), -spec.STRAP_BOT_Y)],
        "strap_edges": [
            plane(draw._LEFT_N, left_off),
            plane(draw._RIGHT_N, right_off),
        ],
        "screw_hole_1": [z_hole(spec.SCREW_HOLE_DIA, *spec.SCREW_HOLES_XY[0])],
        "screw_hole_2": [z_hole(spec.SCREW_HOLE_DIA, *spec.SCREW_HOLES_XY[1])],
        "pin_hole_1": [z_hole(spec.PIN_HOLE_DIA, *spec.PIN_HOLES_XY[0])],
        "pin_hole_2": [z_hole(spec.PIN_HOLE_DIA, *spec.PIN_HOLES_XY[1])],
        "guide_plates": [
            plane((-1.0, 0.0, 0.0), spec.GUIDE_PLATE_WIDTH / 2.0),
            plane((1.0, 0.0, 0.0), spec.GUIDE_PLATE_WIDTH / 2.0),
            plane((0.0, 0.0, -1.0), -spec.PLATE_FRONT_Z),
            plane((0.0, 0.0, -1.0), spec.STRAP_T + spec.GUIDE_SHEET_T),
            plane((0.0, 1.0, 0.0), -spec.UPPER_PLATE_DROP),
            plane((0.0, -1.0, 0.0), spec.UPPER_PLATE_DROP + spec.GUIDE_SHEET_T),
            plane((0.0, 1.0, 0.0), spec.STRAP_BOT_Y + spec.GUIDE_SHEET_T),
            bend_cyl(spec.GUIDE_BEND_R_IN, -(spec.UPPER_PLATE_DROP + spec.GUIDE_BEND_R_OUT)),
            bend_cyl(spec.GUIDE_BEND_R_OUT, -(spec.UPPER_PLATE_DROP + spec.GUIDE_BEND_R_OUT)),
        ],
        "slots": [
            # Both flanges: 2x2 slot walls + 2 floors + 2x2 corner fillets = 10 faces.
            plane((1.0, 0.0, 0.0), -half_slot),
            plane((-1.0, 0.0, 0.0), -half_slot),
            plane((1.0, 0.0, 0.0), -half_slot),
            plane((-1.0, 0.0, 0.0), -half_slot),
            plane((0.0, 0.0, -1.0), spec.SLOT_BOTTOM),
            plane((0.0, 0.0, -1.0), spec.SLOT_BOTTOM),
            slot_corner(-half_slot + spec.SLOT_CORNER_R, spec.GUIDE_PLATE_YS[0]),
            slot_corner(half_slot - spec.SLOT_CORNER_R, spec.GUIDE_PLATE_YS[0]),
            slot_corner(-half_slot + spec.SLOT_CORNER_R, spec.GUIDE_PLATE_YS[1]),
            slot_corner(half_slot - spec.SLOT_CORNER_R, spec.GUIDE_PLATE_YS[1]),
        ],
    }
    selectors = export_features.feature_selectors("pn_pen_hanger")
    assert set(selectors) == set(synthetic) == set(manifest["features"])
    for expected_owner, faces in synthetic.items():
        for face in faces:
            owners = [
                owner
                for owner, specs in selectors.items()
                if any(selector.matches(face) for selector in specs)
            ]
            assert owners == [expected_owner], (expected_owner, owners)

    f = manifest["features"]
    inch = 25.4
    assert f["top_end"]["top_run"] == pytest.approx([0.75 * inch, 0.77 * inch])
    assert f["foot"]["rise"] == pytest.approx([6.37 * inch, 6.39 * inch])
    assert f["foot"]["bottom_width"] == pytest.approx([0.47 * inch, 0.49 * inch])
    assert "DOES NOT MOVE BY HAND" in f["foot"]["note"]
    assert f["strap_edges"]["taper_dx"] == pytest.approx([0.21 * inch, 0.23 * inch])
    for key in ("screw_hole_1", "screw_hole_2"):
        assert f[key]["dia"] == pytest.approx([0.136 * inch, 0.140 * inch], abs=1e-2)
    assert f["screw_hole_1"]["x_from_corner"] == pytest.approx(
        [0.574 * inch, 0.584 * inch]
    )
    assert f["screw_hole_2"]["x_from_corner"] == pytest.approx(
        [0.174 * inch, 0.184 * inch]
    )
    for key, drop in (("pin_hole_1", 0.125), ("pin_hole_2", 0.295)):
        assert f[key]["final_dia_made_at"] == "assembly"
        assert f[key]["pilot_dia"] == pytest.approx([0.0625 * inch, 0.0665 * inch], abs=1e-2)
        assert f[key]["x_from_corner"] == pytest.approx([0.374 * inch, 0.384 * inch])
        assert f[key]["drop"] == pytest.approx([(drop - 0.005) * inch, (drop + 0.005) * inch])
    gp = f["guide_plates"]
    assert gp["width"] == pytest.approx([0.47 * inch, 0.49 * inch])
    assert gp["reach"] == pytest.approx([0.96 * inch, 0.98 * inch])
    assert gp["upper_drop"] == pytest.approx([4.68 * inch, 4.70 * inch])
    assert gp["bend_radius_in"] == pytest.approx([0.05 * inch, 0.07 * inch])
    assert gp["thickness_as_supplied"] == pytest.approx(0.063 * inch)
    assert "SLOTS IN LINE" not in gp["bond"]
    assert "DOES NOT MOVE BY HAND" in gp["bond"]
    assert "SLOTS IN LINE" in f["slots"]["after_bond"]
    assert f["slots"]["corner_r_max"] == pytest.approx(0.08 * inch)

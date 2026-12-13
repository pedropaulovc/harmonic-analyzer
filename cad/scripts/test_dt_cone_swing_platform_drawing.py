"""Offline manufacturing contracts for the cone-swing-platform package."""

from __future__ import annotations

import ast
import math
import sys
import types
from pathlib import Path

import _config
import cone_line
import dt_crank_drive_gear_spec as gear64
import dt_cone_swing_platform_crank_axis as crank_axis
import dt_vn_cone_pivot_screw_spec
import build_dt_cone_swing_platform as part
import dt_cone_pivot_post_spec
import dt_cone_swing_platform_drawing_spec as drawing_spec
import dt_cone_swing_platform_geometry as geometry
import dt_cone_swing_platform_spec as spec
import dt_cone_swing_platform_checks as checks
import dt_cone_tip_block_spec as block
import dt_post_mount_stack as post_mount
import _sprocket_seat_geometry as seat_geometry
from dt_cone_post_envelope import BLOCK_DIA
import draw_dt_cone_swing_platform as drawing
import pytest
from _drawing_contract import model_toleranced_dimensions
from _gtol_planar import PlanarFace
from _hole_spec import CLEARANCE_MM, blind_cut_dia_mm
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import drilled_oversize_mm, printed_band_mm
from _surface_finish import MACHINED_UM, SEAT_UM


def test_every_marked_model_dimension_has_one_view_and_native_precision() -> None:
    assert part.DRAWING_DIMENSIONS is drawing_spec.DRAWING_DIMENSIONS
    marked = set().union(*drawing_spec.DRAWING_DIMENSIONS.values())
    view_sets = (
        set(drawing.PROFILE_KEEP),
        set(drawing.FEATURE_KEEP),
        set(drawing.NOTCH_KEEP),
        set(drawing.SECTION_KEEP),
        set(drawing.DETAIL_KEEP),
    )
    kept = set().union(*view_sets)
    assert kept == marked
    assert sum(len(names) for names in view_sets) == len(kept)
    assert set(drawing_spec.DRAWING_PRECISION_BY_NAME) == marked
    assert drawing_spec.DRAWING_PRECISION_BY_NAME["PlateLenDim"] == 2
    assert set(drawing_spec.DRAWING_PRECISION_BY_NAME.values()) == {2, 3, 4}


def test_pivot_is_reamed_by_the_2510_reamer_on_the_stock_shoulder() -> None:
    """Owner ruling 2026-11-24, fit audit question 10: the plate is reamed with
    the .2510 over reamer and prints no band; the 1/4 Hole Wizard hole is cut
    at the reamer's size and the shoulder enters it at its largest."""
    import _config

    import dt_cone_swing_platform_pivot_spec as pivot_spec

    assert pivot_spec.PIVOT_HOLE_SPEC.kind == "drilled_fractional"
    assert pivot_spec.PIVOT_HOLE_SPEC.size == "1/4"
    assert pivot_spec.PIVOT_HOLE_SPEC.end == "through_all"
    assert pivot_spec.PIVOT_HOLE_DIA == pytest.approx(0.2510 * 25.4)
    assert pivot_spec.PIVOT_HOLE_SPEC.overrides_mm == {
        "HoleDiameter": pivot_spec.PIVOT_HOLE_DIA
    }
    # The ANALYSIS band: what the reamer is modelled to cut, never printed.
    assert pivot_spec.PIVOT_HOLE_BAND == tuple(
        _config.fit("cone_drum_oblique_mesh", "pivot_bore_band_mm")
    ) == (0.0127, 0.0)
    shoulder_max = dt_vn_cone_pivot_screw_spec.SHOULDER_DIA + dt_vn_cone_pivot_screw_spec.SHOULDER_DIA_BAND[0]
    assert pivot_spec.PIVOT_HOLE_DIA + pivot_spec.PIVOT_HOLE_BAND[1] >= shoulder_max


def test_post_mount_pattern_is_derived_from_its_mating_post() -> None:
    assert spec.POST_ATTACHMENT_SPACING == dt_cone_pivot_post_spec.ATTACHMENT_SPACING
    assert spec.POST_BLOCK_DIA == BLOCK_DIA
    assert checks.POST_MOUNT_HALF_PITCH == spec.POST_ATTACHMENT_SPACING / 2.0
    assert math.isclose(
        math.hypot(
            part.POST_MOUNT_WEST_XZ[0] - part.POST_MOUNT_EAST_XZ[0],
            part.POST_MOUNT_WEST_XZ[1] - part.POST_MOUNT_EAST_XZ[1],
        ),
        spec.POST_ATTACHMENT_SPACING,
    )
    assert spec.POST_MOUNT_SPEC.kind == "tapped"
    assert spec.POST_MOUNT_SPEC.size == "1/4-20"
    assert spec.POST_MOUNT_SPEC.end == "through_all"
    assert spec.POST_MOUNT_TAP_DIA == blind_cut_dia_mm(spec.POST_MOUNT_SPEC)


def test_engaged_post_and_plate_hole_axes_coincide_in_machine_coordinates() -> None:
    """Rotating the plate into the engaged pose places its taps under the post."""
    angle = math.radians(geometry.INCLINE_DEG)
    for (local_x, local_z), post_x in (
        (part.POST_MOUNT_WEST_XZ, dt_cone_pivot_post_spec.ATTACHMENT_X),
        (part.POST_MOUNT_EAST_XZ, -dt_cone_pivot_post_spec.ATTACHMENT_X),
    ):
        dz = local_z - geometry.POST_LOCAL_Z
        assert local_x * math.cos(angle) + dz * math.sin(angle) == pytest.approx(post_x)
        assert -local_x * math.sin(angle) + dz * math.cos(angle) == pytest.approx(0.0)


def test_only_sliding_and_locating_surfaces_carry_roughness() -> None:
    by_key = {control.key: control for control in spec.SURFACE_FINISHES}
    assert set(by_key) == {"post_seat", "base_slide"}
    assert by_key["post_seat"].roughness_um == SEAT_UM
    assert by_key["post_seat"].face == PlanarFace(
        (0, 1, 0), spec.PLATE_THICKNESS
    )
    assert by_key["base_slide"].roughness_um == MACHINED_UM
    assert by_key["base_slide"].face == PlanarFace((0, -1, 0), 0.0)


def test_plate_and_nonfit_features_remain_at_general_grade() -> None:
    registry = _config.parts("dt-cone-swing-platform")
    assert registry["tolerance_class"] == "machined_block"
    # Delegated ruling 2026-11-21 (Main), owner review #2144: no MIL spec.
    assert "matte black oxide, oil sealed" in str(registry["finish"]).lower()
    assert "mil-dtl" not in str(registry["finish"]).lower()
    assert int(registry["quantity"]) == 1
    assert drawing_spec.DRAWING_PRECISION["Plate"]["PlateThk"] == 2
    assert drawing_spec.DRAWING_PRECISION["PostMountHoles"] == {
        "PostMountWestX": 3,
        "PostMountWestZ": 3,
        "PostMountEastX": 3,
        "PostMountEastZ": 3,
    }


def test_geometry_cascade_and_interference_guards_stay_explicit() -> None:
    assert geometry.POST_LOCAL_Z == cone_line.POST_STATION - cone_line.PIVOT_STATION
    assert geometry.PLATE_SOUTH_Z <= (
        geometry.POST_LOCAL_Z - spec.POST_BLOCK_DIA / 2.0 - geometry.POST_SOUTH_MARGIN
    )
    assert part.PLATE_LEN == pytest.approx(
        geometry.NORTH_OVERHANG - geometry.PLATE_SOUTH_Z
    )
    # PLATE_LEN rounds up to the .01 in grid past the 1.65 post body's south
    # rim plus the 1/8 in margin: 9.54 in at the .300 in station pitch (#1038).
    grid = 0.254
    south_margin = geometry.POST_LOCAL_Z - spec.POST_BLOCK_DIA / 2.0 - geometry.PLATE_SOUTH_Z
    assert geometry.POST_SOUTH_MARGIN <= south_margin + 1e-9 < geometry.POST_SOUTH_MARGIN + grid
    assert geometry.PLATE_LEN / grid == pytest.approx(round(geometry.PLATE_LEN / grid))
    assert geometry.PLATE_LEN / 25.4 == pytest.approx(9.54)
    assert geometry.POST_MAIN_DIA == spec.POST_BLOCK_DIA
    assert checks.POST_FOOT_CONTAINMENT >= 0.25
    assert spec.PIVOT_BEARING_RELIEF_DIAMETER == pytest.approx(10.668)
    # Owner ruling 2026-12-08 ("(c) relief only when needed"): the nominal
    # bar is the shoulder, unrelieved; a thicker one is relieved at most the
    # thickest bar less the shortest shoulder.
    assert spec.PIVOT_BEARING_THICKNESS == part.PLATE_T
    assert spec.PIVOT_RELIEF_FIT_DEPTH_MAX == pytest.approx(0.127)
    assert spec.crank_gear_platform_clearance() >= 0.5


def test_tip_extension_keeps_post_and_tip_attachment_laws() -> None:
    from dt_cone_swing_platform_crank_axis import CRANK_AXIS_OFF

    # C1 keyed (owner decision 2026-11-09, PR #1992) keeps the swing pivot
    # bit-identical: the tip extension stays the literal 8.0 mm.
    assert cone_line.TIP_END_EXTENSION_MM == 8.0
    assert cone_line.PIVOT_STATION - cone_line.T006_NORTH_FACE == pytest.approx(31.0)
    assert cone_line.PIVOT_STATION - block.TIP_BLOCK_NORTH_FACE == pytest.approx(
        block.TIP_BLOCK_NORTH_FACE_PIVOT_OFFSET
    )
    assert block.TIP_BLOCK_PIVOT_OFFSET == pytest.approx(
        block.TIP_BLOCK_NORTH_FACE_PIVOT_OFFSET + block.BLOCK_Z / 2.0
    )
    assert CRANK_AXIS_OFF == pytest.approx(cone_line.PIVOT_XZ[0] - cone_line.X_CRANK)
    assert checks.POST_MOUNT_WEST_XZ[1] == pytest.approx(
        geometry.POST_LOCAL_Z + checks.POST_MOUNT_DZ
    )
    assert checks.POST_MOUNT_EAST_XZ[1] == pytest.approx(
        geometry.POST_LOCAL_Z - checks.POST_MOUNT_DZ
    )


def test_top_relief_is_cut_only_on_a_bar_thicker_than_the_shoulder() -> None:
    """Owner ruling 2026-12-08 ("(c) relief only when needed"): note 1 defines
    the relief, for a bar thicker than the MHA-DT-VN-52 shoulder only, in
    words; the model (bar = shoulder) has none.

    When cut it stays open through the north edge (drawing-guidelines.md rule
    17 W18 (d)): as a closed Ø.42 spotface 7.0 from the edge it left 1.75
    nominal, under the 2.0 target.  Its width still gives the stock 3/8 head
    its radial clearance.
    """
    half = spec.PIVOT_BEARING_RELIEF_DIAMETER / 2.0
    closed_web = part.NORTH_OVERHANG - half
    assert closed_web < 2.0  # positive control: the closed spotface failed
    head_dia = dt_vn_cone_pivot_screw_spec.HEAD_DIA
    assert (spec.PIVOT_BEARING_RELIEF_DIAMETER - head_dia) / 2.0 >= (
        spec.PIVOT_HEAD_RADIAL_CLEARANCE - 1e-9
    )
    note = " ".join(drawing.RELIEF_NOTE.split())
    thicker, _, otherwise = note.partition(" IF NOT: ")
    # The relief and its floor corners belong to the thicker bar's branch.
    assert thicker.startswith("1. IF THE PLATE IS THICKER THAN THE MHA-DT-VN-52 SHOULDER:")
    assert "CUT THE TOP RELIEF (DETAIL D, SHEET 2)" in thicker
    assert "FLOOR FIT TO THE SHOULDER: SWINGS FREE." in thicker
    assert thicker.endswith(drawing_spec.RELIEF_CORNER_TEXT)
    # The other branch cuts nothing and names who takes up the shake.
    assert otherwise == "NO RELIEF; MHA-DT-00 SHIMS THE SHAKE."


def test_relief_sides_stop_on_the_plan_outline() -> None:
    """Codjiflo on #4233: drawn to the north edge, the +x side ran 1.37 mm
    past the NW .31 round into air.  Each side stops where it meets the
    outline: the -x side on the straight north edge, the +x side on the NW
    round, a point the corner's two edges both stand one radius from."""
    half = drawing.RELIEF_HALF_WIDTH_MM
    east, west = drawing.RELIEF_SIDE_NORTH_MM
    assert east == geometry.NORTH_OVERHANG
    assert west == pytest.approx(5.7395, abs=1e-4)
    corner_x, corner_z, radius = next(
        (x, z, r) for label, x, z, r in geometry.ROUNDED_CORNERS if label == "NW"
    )
    # The round's centre: one radius under the north edge, one radius in
    # from the west edge.
    sw_x, sw_z = next((x, z) for label, x, z in geometry.PLATE_OUTLINE if label == "SW")
    centre_z = corner_z - radius
    ex, ez = sw_x - corner_x, sw_z - corner_z
    # One radius from the west edge's line: |(x - xc) ez - (z - zc) ex| = R L,
    # the inside (smaller x) root.
    length = math.hypot(ex, ez)
    centre_x = min(
        corner_x + (sign * radius * length + (centre_z - corner_z) * ex) / ez for sign in (1, -1)
    )
    assert math.dist((half, west), (centre_x, centre_z)) == pytest.approx(radius)
    assert west < geometry.NORTH_OVERHANG


def test_relief_detail_holds_the_whole_relief_in_the_open_field() -> None:
    """Detail D (machinist review of 20f1da266e: draw the relief in solid
    lines in its own labelled view) circles the whole relief, the open end
    where each side meets the outline included, and stands with its .42
    callout and R.21 in sheet 2's open field: right of the 8.84 dimension
    (x 0.251), inside the border, over notes 2 and 3."""
    radius = drawing.RELIEF_DETAIL_RADIUS_MM
    half = drawing.RELIEF_HALF_WIDTH_MM
    for north in drawing.RELIEF_SIDE_NORTH_MM:
        assert math.hypot(half, north) < radius
    assert drawing.RELIEF_LINE_STYLE == 0  # solid, not the phantom r1/r3 read as hidden
    cx, cy = drawing.RELIEF_DETAIL_CENTER
    r = drawing.RELIEF_DETAIL_SHEET_RADIUS
    assert r == pytest.approx(radius * 4 / 1000.0)
    assert cx - r > 0.251 + 0.02
    assert cx + r < 0.4318 - 0.0095 - 0.01
    # The native label hangs ~12 mm under the circle; note 2 tops at 0.0795.
    assert cy - r - 0.012 > drawing.ENGAGEMENT_NOTE_XY[1] + 0.02
    # The .42 and its one-row name stand over the circle, under the border.
    char_w, row = 0.0028, 0.0056
    wx, wy = drawing.RELIEF_WIDTH_TEXT_XY
    assert wy > cy + r
    assert "\n" not in drawing.RELIEF_WIDTH_CALLOUT
    assert wy + 2 * row < 0.2794 - 0.0095
    width = len(drawing.RELIEF_WIDTH_CALLOUT) * char_w
    assert wx - width / 2.0 > 0.251 + 0.01 and wx + width / 2.0 < 0.4318 - 0.0095
    # R.21 stands outside the circle, inside the border.
    ex, ey = drawing.RELIEF_END_TEXT_XY
    assert math.dist((ex, ey), (cx, cy)) > r + 0.005
    assert ex + 4 * 0.00287 < 0.4318 - 0.0095
    assert drawing.DRAWING_REFERENCE_PRECISION["top relief end"] == 2
    # The parent letter stands clear of the plan's small D circle (the pivot
    # at FEATURE_PIVOT_XY, 1:2) and of detail B's letter.
    lx, ly = drawing.RELIEF_DETAIL_PARENT_LETTER_XY
    px, py = drawing.FEATURE_PIVOT_XY
    assert math.dist((lx, ly), (px, py)) > radius / 2000.0 + 0.005
    assert ly + 0.005 < py - drawing._part.NORTH_OVERHANG / 2000.0  # under the north edge
    assert math.dist((lx, ly), drawing.DETAIL_PARENT_LETTER_XY) > 0.02


def test_corner_arc_plan_takes_one_arc_on_one_circle() -> None:
    """With no relief in the model each fillet leaves one plan arc; a second
    (an unintended cut) or arcs off one circle fail."""
    arc = (0.0065, 0.007, 0.008)
    drawing.check_corner_arc_plan("CornerNWR", [arc], 1)
    with pytest.raises(RuntimeError, match="found 2"):
        drawing.check_corner_arc_plan("CornerNWR", [arc, arc], 1)
    with pytest.raises(RuntimeError, match="one plan circle"):
        drawing.check_corner_arc_plan("CornerNWR", [arc, (0.0070, 0.007, 0.008)], 2)


def test_corner_arc_station_is_the_fillet_centre_in_model_space() -> None:
    """The farm run at 039e557da found 0 CornerSW arcs at a stale sheet station.

    The station is now the model fillet centre: radius r from both edges
    that meet at the corner, so moving the plate on the sheet cannot stale it.
    """
    corners = part.PLATE_CORNERS
    assert [corner[0] for corner in part.ROUNDED_CORNERS] == ["NE", "NW", "SW"]
    for index, (label, x, z, radius) in enumerate(corners):
        if radius == 0.0:
            continue
        cx, cz = drawing.corner_fillet_centre_mm(label)
        for _n, nx, nz, _r in (corners[index - 1], corners[(index + 1) % len(corners)]):
            cross = (nx - x) * (cz - z) - (nz - z) * (cx - x)
            assert abs(cross) / math.hypot(nx - x, nz - z) == pytest.approx(radius)


def test_south_east_chamfer_starts_from_the_pivot_axis_and_rises_from_the_corner() -> None:
    """#1038: the south-east corner is cut 1.04 x .34 in; the cut's ends lie
    on the plate's own south and east edges.  #2697: its start on the south
    edge prints from the pivot-bore axis (.10), the datum of the edge's other
    stations, and its rise square to the edge from the sharp corner."""
    corners = {label: (x, z) for label, x, z, _r in geometry.PLATE_CORNERS}
    se, ne, sw = corners["SE"], corners["NE"], corners["SW"]
    south, east = geometry.SE_CHAMFER_SOUTH_XZ, geometry.SE_CHAMFER_EAST_XZ
    assert geometry.SE_CHAMFER_RUN / 25.4 == pytest.approx(1.04)
    assert geometry.SE_CHAMFER_RISE / 25.4 == pytest.approx(0.34)
    assert south == pytest.approx((se[0] + geometry.SE_CHAMFER_RUN, se[1]))
    assert south[0] / 25.4 == pytest.approx(0.10)
    assert se[0] < south[0] < sw[0]
    assert east[1] - se[1] == pytest.approx(geometry.SE_CHAMFER_RISE)
    # On the east taper: collinear with the sharp NE and SE corners.
    cross = (ne[0] - se[0]) * (east[1] - se[1]) - (ne[1] - se[1]) * (east[0] - se[0])
    assert abs(cross) / math.dist(ne, se) < 1e-9
    # The chamfered corner is the one corner that is not rounded.
    assert {label: radius > 0.0 for label, _x, _z, radius in geometry.PLATE_CORNERS} == {
        "NE": True, "NW": True, "SW": True, "SE": False,
    }
    # The outline the swing sweep reads is the sharp plan with that corner
    # cut: convex and clockwise in (x, z), like PLATE_CORNERS.
    outline = [(x, z) for _label, x, z in geometry.PLATE_OUTLINE]
    assert outline[:3] == [corners[label] for label in ("NE", "NW", "SW")]
    assert outline[3:] == [south, east]
    for index, a in enumerate(outline):
        b, c = outline[(index + 1) % 5], outline[(index + 2) % 5]
        assert (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) < 0.0
    # The build's cut is the triangle on those three points, and the printed
    # start and rise are marked model dimensions at the outline's two places.
    assert drawing_spec.DRAWING_DIMENSIONS["CornerSEProfile"] == {"CornerSEStartX", "CornerSERise"}
    assert drawing_spec.DRAWING_PRECISION["CornerSEProfile"] == {
        "CornerSEStartX": 2, "CornerSERise": 2,
    }
    assert "CornerSE" not in drawing_spec.DRAWING_DIMENSIONS


def test_south_east_chamfer_leaves_the_post_foot_on_the_plate() -> None:
    """The cut runs past the post's casting foot: the foot keeps the same
    containment floor against it as against the three straight edges, and
    the stop fence's certified swing does not move."""
    south, east = geometry.SE_CHAMFER_SOUTH_XZ, geometry.SE_CHAMFER_EAST_XZ
    post = (0.0, geometry.POST_LOCAL_Z)
    normal = abs(
        (east[0] - south[0]) * (post[1] - south[1]) - (east[1] - south[1]) * (post[0] - south[0])
    ) / math.dist(south, east)
    foot_air = normal - spec.POST_BLOCK_DIA / 2.0
    assert foot_air == pytest.approx(1.334, abs=0.002)
    assert 0.25 <= checks.POST_FOOT_CONTAINMENT <= foot_air + 1e-9
    # Both post taps stay inside the foot, so the cut cannot reach them.
    for tap in (checks.POST_MOUNT_WEST_XZ, checks.POST_MOUNT_EAST_XZ):
        assert math.dist(tap, post) + spec.POST_MOUNT_THREAD_DIA / 2.0 < spec.POST_BLOCK_DIA / 2.0
    enclosure = checks.manufactured_p1_stop_enclosure()
    margins = enclosure["unbroken_fence_margins_mm"]
    assert margins["corner SE"] > 50.0
    assert min(margins, key=margins.get) == "edge 3"


def test_chamfer_start_and_rise_stand_clear_of_the_corner_station() -> None:
    """Sheet 1's south-east corner (top left): the start's row stands between
    the south edge and the corner's own station's row, its value just west
    of its short span from the pivot axis and short of the south-west
    station's value; the rise stands left of the east edge under the cut's
    lower witness."""
    px, py = drawing.PROFILE_PIVOT_XY
    per_mm = 0.0005
    south_y = py - geometry.PLATE_SOUTH_Z * per_mm
    corner_x = px - geometry.EAST_HALF_S * per_mm
    start, station, rise = (
        drawing.PROFILE_KEEP[name] for name in ("CornerSEStartX", "SouthEastX", "CornerSERise")
    )
    half_text = 0.00195
    assert start[1] - half_text > south_y + 0.002
    assert station[1] - start[1] >= 0.0055
    assert station[0] + 0.006 < corner_x - 0.002
    start_x = px + geometry.SE_CHAMFER_SOUTH_XZ[0] * per_mm
    assert start[0] - 0.004 > start_x + 0.002
    assert start[0] + 0.004 < drawing.PROFILE_KEEP["SouthWestX"][0] - 0.004
    cut_low_y = py - geometry.SE_CHAMFER_EAST_XZ[1] * per_mm
    assert rise[1] + half_text < cut_low_y - 0.0015
    assert drawing.PROFILE_KEEP["PlateLenDim"][0] + 0.010 < rise[0] < corner_x - 0.006
    # The pivot end of both plans stays where its annotations were proven;
    # the view centres follow the outline.
    mid_x = (geometry.WEST_HALF_S + geometry.SE_CHAMFER_EAST_XZ[0]) / 2.0
    mid_z = (geometry.NORTH_OVERHANG + geometry.PLATE_SOUTH_Z) / 2.0
    for pivot, centre in (
        (drawing.PROFILE_PIVOT_XY, drawing.PROFILE_CENTER),
        (drawing.FEATURE_PIVOT_XY, drawing.FEATURE_CENTER),
    ):
        assert centre == pytest.approx((pivot[0] + mid_x * per_mm, pivot[1] - mid_z * per_mm))
    assert drawing.PROFILE_PIVOT_XY == pytest.approx((0.0718, 0.1267))


def _notch_cap_native_prediction(text_xy):
    """r15 saved envelope, not a new native readback or a fixed arrow tip.

    Provenance: 20261019T141948095Z-30f07cb95264469d8375a13d452e6414.out/
    reports/layout-audit/dt-cone-swing-platform.json, CapEDia/CapECx/CapECz.
    Original position (285.5,250.5), shelf (275.4545,247.6951), measured
    text x277.042..293.958 mm.  Reflect the shelf offset for left-standing
    text; recompute the radial landing from the moved shelf and source cap.
    The next native drawing/eye proof must confirm the reflected envelope.
    """
    per_mm = drawing.SHEET_SCALE[0] / drawing.SHEET_SCALE[1] / 1000.0
    # r15 notch-view pivot witnesses, translated onto the sheet-2 plan.
    pivot = (0.256811 - drawing.NOTCH_SHIFT, 0.126724)
    centre = (
        pivot[0] + geometry.SLOT_E_X * per_mm,
        pivot[1] - geometry.SLOT_E_Z * per_mm,
    )
    radius = geometry.SLOT_W / 2.0 * per_mm
    knee = (text_xy[0] + 0.0100455, text_xy[1] - 0.0028049)
    ray = (knee[0] - centre[0], knee[1] - centre[1])
    length = math.hypot(*ray)
    unit = (ray[0] / length, ray[1] / length)
    tip = tuple(centre[i] + radius * unit[i] for i in (0, 1))
    return pivot, centre, radius, knee, unit, tip


def test_notch_diameter_shelf_ray_lands_inside_the_physical_concave_arc() -> None:
    """Prove the retained cap half is not trimmed by the rounded outline.

    Intersections with a full R5 circle are not necessarily on its actual
    fillet arc.  No saved/fixed tip is used for the new landing.
    """
    text = drawing.NOTCH_KEEP["CapEDia"]
    assert text == pytest.approx((0.2355 - drawing.NOTCH_SHIFT, 0.2055))
    pivot, centre, radius, knee, unit, tip = _notch_cap_native_prediction(text)
    scale = drawing.SHEET_SCALE[0] / drawing.SHEET_SCALE[1] / 1000.0
    mouth = (geometry.SLOT_TX, -geometry.SLOT_TZ)
    # The rectangle removes dot(radial,mouth)>0; its two tangent endpoints
    # bound the physical cap at ~81.216..261.216 degrees on the saved sheet.
    assert sum(unit[i] * mouth[i] for i in (0, 1)) < -math.sin(math.radians(20))
    assert tip[0] < centre[0] and tip[1] < centre[1]
    assert math.dist(tip, centre) == pytest.approx(radius)
    ends = ((-mouth[1], mouth[0]), (mouth[1], -mouth[0]))
    corners = geometry.PLATE_CORNERS
    for index, (label, x, z, fillet_radius) in enumerate(corners):
        next_corner = corners[(index + 1) % len(corners)]
        edge = (next_corner[1] - x, -(next_corner[2] - z))
        norm = math.hypot(*edge)
        inward = (-edge[1] / norm, edge[0] / norm)
        vertex = (pivot[0] + x * scale, pivot[1] - z * scale)
        candidates = list(ends)
        worst = (-inward[0], -inward[1])
        if sum(worst[i] * mouth[i] for i in (0, 1)) <= 0:
            candidates.append(worst)
        clearance = sum((centre[i] - vertex[i]) * inward[i] for i in (0, 1))
        assert clearance + radius * min(
            sum(radial[i] * inward[i] for i in (0, 1)) for radial in candidates
        ) > 0
        # A convex fillet removes material only within its vertex/tangents
        # triangle.  Even the full cap circle's box misses these triangles.
        tangent = fillet_radius / math.tan(part._corner_theta(label) / 2.0)
        triangle = [(x, z)]
        for neighbour in (corners[index - 1], next_corner):
            delta = (neighbour[1] - x, neighbour[2] - z)
            length = math.hypot(*delta)
            triangle.append(
                (
                    x + tangent * delta[0] / length,
                    z + tangent * delta[1] / length,
                )
            )
        cap_centre = (geometry.SLOT_E_X, geometry.SLOT_E_Z)
        cap_radius = geometry.SLOT_W / 2.0
        assert any(
            cap_centre[i] + cap_radius < min(point[i] for point in triangle)
            or cap_centre[i] - cap_radius > max(point[i] for point in triangle)
            for i in (0, 1)
        )
    # The old right-standing shelf crossed 33.00 beside its right arrow.
    old_knee = (0.2754545, 0.2476951)
    old_tip = (0.2736097, 0.2354802)
    line_y = 0.2462219
    crossing_x = old_tip[0] + (old_knee[0] - old_tip[0]) * (
        (line_y - old_tip[1]) / (old_knee[1] - old_tip[1])
    )
    assert 0.273311 < crossing_x < 0.279661
    # Today's 1.30 line, the same 2.78 mm under its text anchor, stands over
    # the cap and the knee with 2 mm.
    text_to_line = (0.258 - 0.009) - line_y
    today_line_y = drawing.NOTCH_KEEP["CapECx"][1] - text_to_line
    assert max(knee[1], centre[1] + radius) < today_line_y - 0.002


def test_notch_diameter_saved_text_envelope_clears_the_actual_left_outline() -> None:
    """Use the native width/height and actual tapered edge, not x248 fiction."""
    text = drawing.NOTCH_KEEP["CapEDia"]
    pivot, _centre, _radius, _knee, _unit, _tip = _notch_cap_native_prediction(text)
    left, right = text[0] - 0.008458, text[0] + 0.008458
    bottom, top = text[1] - 0.0028049, text[1] + 0.0007486
    # Right of the 7.986 dimension line (x 0.130) it now shares the plan with.
    assert left - drawing.FEATURE_KEEP["PostMountEastZ"][0] >= 0.002
    # NE -> SE is the left edge in this native plan; y grows toward SE.
    scale = drawing.SHEET_SCALE[0] / drawing.SHEET_SCALE[1] / 1000.0
    corners = {corner[0]: corner[1:] for corner in geometry.PLATE_CORNERS}
    nx, nz, _nr = corners["NE"]
    sx, sz, _sr = corners["SE"]

    def left_outline(sheet_y):
        model_z = (pivot[1] - sheet_y) / scale
        model_x = nx + (sx - nx) * (model_z - nz) / (sz - nz)
        return pivot[0] + model_x * scale

    assert min(left_outline(bottom), left_outline(top)) - right >= 0.002
    # Positive control: the originally proposed high station touches the edge.
    assert left_outline(0.224 + 0.0007486) - (
        0.237 - drawing.NOTCH_SHIFT + 0.008458
    ) < 0.002


def test_disengaged_collar_margin_survives_general_bands() -> None:
    """Linear worst case at the .XX plate outline and the base holes keeps 2.0 mm (U27)."""
    general, base_axis = printed_band_mm(2, unit=spec.UNIT), printed_band_mm(2)
    east_slope = (part.EAST_HALF_S - part.HALF_WIDTH_N) / part.PLATE_LEN
    stop_x = -(part.HALF_WIDTH_N + east_slope * (part.NORTH_OVERHANG - geometry.STOP_LOCAL_Z))
    normal = (-1.0, east_slope)
    norm = math.hypot(*normal)
    lever = abs(geometry.STOP_LOCAL_Z * normal[0] - stop_x * normal[1]) / norm
    stop_gain = geometry.SLOT_R / lever
    east_edge = stop_gain * general
    west_edge = general
    stop_hole = stop_gain * base_axis * (abs(normal[0]) + abs(normal[1])) / norm
    stud_hole = base_axis * (abs(geometry.SLOT_TX) + abs(geometry.SLOT_TZ))
    diameters = 0.35
    worst = geometry.DISENGAGE_HEAD_MARGIN - (
        east_edge + west_edge + stop_hole + stud_hole + diameters
    )
    assert worst >= 2.0
    assert set(drawing_spec.DRAWING_PRECISION["PlateProfile"].values()) == {2}


def _boxes_overlap(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


# Measured on the 81788ce9 render: outside its witnesses the thickness text
# hangs left of the dimension line, right edge on it, centred on the keep y.
# "(6.35)" over one callout line was 49.5 x 9.7 mm (21 characters, 5.5 mm line
# pitch, 3.8 mm glyphs), so a character is ~2.36 mm.
_CHAR_W, _LINE_PITCH, _GLYPH_H = 0.00236, 0.0055, 0.0038


def _plate_thickness_text_box(
    keep: tuple[float, float] | None = None, callout: str | None = None
) -> tuple[float, float, float, float]:
    x, y = keep or drawing.SECTION_KEEP["PlateThk"]
    lines = ["(6.35)", *(callout or spec.PLATE_STOCK_CALLOUT).split("\n")]
    width = max(len(line) for line in lines) * _CHAR_W
    height = (len(lines) - 1) * _LINE_PITCH + _GLYPH_H + 0.0005
    return (x - width, y - height / 2.0, x, y + height / 2.0)


def test_plate_thickness_text_sits_beside_section_a_a() -> None:
    """The (6.35) stock callout stays in the pocket left of section A-A.

    Above it: the notch plan's 205.81 witness (y 0.1379) and the 7.0 arrow at
    x 0.2697, both measured on the 81788ce9 render.  Its keep y must stay
    above the top witness (plate top 0.1265) so SolidWorks keeps the text
    outside, not centred on the line.
    """
    box = _plate_thickness_text_box()
    witness_205 = (0.2690, 0.1374, 0.3060, 0.1384)
    arrow_7 = (0.2692, 0.1280, 0.2702, 0.1379)
    for other in (witness_205, arrow_7):
        assert not _boxes_overlap(box, other), other
    assert drawing.SECTION_KEEP["PlateThk"][1] > 0.1265 + 0.001
    assert box[2] < drawing.SECTION_CENTER[0] - 0.02  # left of the cut edge
    # Positive control: 81788ce9's one-line callout at its old keep crossed
    # the 205.81 witness (and touched the 7.0 arrow).
    old = _plate_thickness_text_box((0.320, 0.135), "1/4 PLATE AS SUPPLIED")
    assert abs((old[2] - old[0]) - 0.0496) < 0.001
    assert _boxes_overlap(old, witness_205)


def test_hole_pattern_and_notch_share_one_plan_on_sheet_two() -> None:
    """Rule 9: no prose-named or VIEW-labelled copies of the plan.  Sheet 2's
    one unlabelled plan carries the hole and notch stations; their texts
    stand clear of each other (offline envelope arithmetic; the native sheet
    must still prove it)."""
    assert drawing.SHEET_NAMES == ("PLATFORM", "HOLES")
    assert not set(drawing.FEATURE_KEEP) & set(drawing.NOTCH_KEEP)
    # 8.41 stands outboard of the 7.756 text (centred 0.225, ~28 mm wide).
    assert drawing.NOTCH_KEEP["CapECz"][0] - 0.0055 > drawing.FEATURE_KEEP["PostMountWestZ"][0] + 0.014 + 0.002
    # .28 stands right of detail B's parent letter (x 0.1861..0.1897).
    assert drawing.NOTCH_KEEP["NorthEdgeZ"][0] - 0.005 > 0.1897 + 0.002
    # The taps' callout block (round 2: 88 mm wide, centred; rows 0.2433..
    # 0.2651 for y 0.2545) stands up-left of the plan: inside the left
    # border, left of the 1.30 text, and over the 7.986 line's top (0.2285).
    x, y = drawing.POST_MOUNT_CALLOUT_XY
    left, right = x - 0.044, x + 0.044 + 0.0016
    assert left > 0.0127 + 0.005
    assert right < drawing.NOTCH_KEEP["CapECx"][0] - 0.0055 - 0.005
    assert y - 0.0112 > 0.2285 + 0.010
    assert y + 0.0106 < 0.2667  # inner border, as round 2 printed it


def test_section_a_a_group_stays_inside_the_border() -> None:
    """Shifted 10 mm right, A-A's ink and its audited Ra boxes stay inside.

    aa9766da's A-A group (section, relief fragment, 0.25, Ra 1.6, label) ended
    at x 0.40005 with the border line at 0.4189.  Neither Ra symbol takes the
    shift: the audit boxes a finish 39 mm right of its anchor.
    """
    border = 0.4189
    right = 0.40005 + (drawing.SECTION_SHIFT[0] - 0.020)
    assert border - right >= 0.005
    for anchor in (drawing.SEAT_FINISH_XY, drawing.BASE_SLIDE_FINISH_XY):
        assert anchor[0] + 0.039 <= border - 0.004
    # Positive control: shifting that anchor with the group would box past.
    assert 0.355 + drawing.SECTION_SHIFT[0] + 0.039 > border


def test_section_a_a_finishes_stand_on_their_faces_clear_of_the_caption() -> None:
    """A-A looks south (top face at its head, 0.12635; underside at its foot,
    0.11365): the seat's symbol (Ra 3.2, ~7 mm tall) over the strip right of
    the PlateThk text, the base slide's (Ra 1.6 under SLIDING FACE, ~10.1 mm
    tall) under the strip, clear of it and of the caption lowered under it."""
    head, foot = 0.12635, 0.11365
    seat_x, seat_y = drawing.SEAT_FINISH_XY
    assert seat_y - head >= 0.005
    assert seat_x - 0.0022 > _plate_thickness_text_box()[2] + 0.002  # vee
    slide_top = drawing.BASE_SLIDE_FINISH_XY[1] + 0.0101
    assert foot - slide_top >= 0.004
    # The caption's top centre: SECTION A-A over SCALE 2:1, ~15 mm tall.
    caption_top = drawing.SECTION_LABEL_XY[1]
    assert drawing.BASE_SLIDE_FINISH_XY[1] - 0.0007 - caption_top >= 0.005
    assert caption_top - 0.015 >= 0.066 + 0.005  # title block
    # Positive control: the caption at its north-looking station (0.100)
    # would sit on the base-slide symbol.
    assert drawing.BASE_SLIDE_FINISH_XY[1] - 0.0007 - drawing._shifted(0.335, 0.085)[1] < 0.0


def test_material_fits_one_title_block_line() -> None:
    """81788ce9 wrapped the long material form onto a second title-block line.

    The printed row is short; the full wording lives in material_specification.
    30 characters is the fleet's one-line budget (Main, 2026-09-24).
    """
    row = _config.parts("dt-cone-swing-platform")
    assert len(str(row["material"])) <= 30
    assert "1018" in str(row["material_specification"])
    assert "flat bar" in str(row["material_specification"])


def test_post_screw_engagement_note_states_the_computed_exception() -> None:
    """Codex review of 68565ace (B1): the sheet must state MHA-DT-VN-61's exception.

    U37 accepts short engagement for the 1/4-20 post screws. The printed worst
    case is the thinnest stock plate (U41 band), less the title block's .010
    tap-entry break and, at the underside, the .015 cut-to-fit allowance plus
    the screw's .010 cut-end break (it outreaches the tap's .010 exit break),
    floored, never under the owner's 0.84D floor (owner ruling 2026-11-24, fit
    audit part 2 S2).
    """
    # To the micron, as the spec rounds it, so a float sum a hair under an
    # exact hundredth does not floor one place low.
    worst = round(
        spec.PLATE_THICKNESS
        - spec.PLATE_STOCK_BAND
        - spec.POST_MOUNT_TAP_EDGE_BREAK
        - (spec.POST_SCREW_CUT_TO_FIT_SHORT + 0.254),
        6,
    )
    assert spec.POST_SCREW_CUT_TO_FIT_SHORT + 0.254 > spec.POST_MOUNT_TAP_EDGE_BREAK
    assert spec.POST_MOUNT_ENGAGEMENT_WORST == pytest.approx(worst)
    diameters = worst / (0.25 * 25.4)
    printed = math.floor(diameters * 100.0) / 100.0
    assert printed <= diameters and printed >= 0.84
    assert spec.POST_MOUNT_ENGAGEMENT_PRINTED == printed
    assert spec.POST_MOUNT_ENGAGEMENT_NOTE == (
        f"1/4-20 THREAD ENGAGEMENT {printed:.2f}D MIN."
    )
    # The stated shortfall is declared for the blind reviewer, as a minor.
    from machinist_exceptions import load_exceptions

    entry = {
        e.id: e
        for e in load_exceptions(_config.CONFIG_DIR, "dt_cone_swing_platform", "part")
    }["RV-02"]
    assert entry.kind == "minor"
    assert spec.POST_MOUNT_ENGAGEMENT_NOTE in entry.where
    # The taps take the title block's edge break: no local override rides
    # their callout (Main, 2026-11-01).
    assert spec.POST_MOUNT_TAP_EDGE_BREAK == post_mount.PLATE_TAP_EDGE_BREAK_MM
    assert not any("BREAK" in row for row in drawing.POST_MOUNT_CALLOUT_BELOW)
    assert drawing.ENGAGEMENT_NOTE == (
        f"{drawing.ENGAGEMENT_NOTE_NUMBER}. {spec.POST_MOUNT_ENGAGEMENT_NOTE}"
    )
    assert (
        f"SEE NOTE {drawing.ENGAGEMENT_NOTE_NUMBER}" in drawing.POST_MOUNT_CALLOUT_BELOW
    )
    # The notes sit in the empty band above the title block (2.5 mm text,
    # ~1.93 mm a character, 4.4 mm a line): note 1 alone on sheet 1, note 2
    # over note 3 on sheet 2.
    def box(text: str, upper_left: tuple[float, float]) -> tuple[float, ...]:
        rows = text.split("\n")
        x, y = upper_left
        return (x, y - 0.0044 * len(rows), x + max(map(len, rows)) * 0.00193, y)

    engagement = box(drawing.ENGAGEMENT_NOTE, drawing.ENGAGEMENT_NOTE_XY)
    relief = box(drawing.RELIEF_NOTE, drawing.RELIEF_NOTE_XY_UPPER_LEFT)
    dowel = box(drawing.TIP_DOWEL_NOTE, drawing.TIP_DOWEL_NOTE_XY)
    for note in (engagement, relief):
        assert note[0] > 0.2185 + 0.002  # plan caption row
        assert note[2] <= 0.342 - 0.002  # A-A label
        assert note[1] >= 0.066 + 0.004  # title block top
    assert engagement[1] >= dowel[3] - 1e-9
    # Run 20261208T215117851Z printed A-A's SECTION label from x 0.329; note 1
    # ending a few pixels before it read as one block with it (rule 15).
    assert relief[2] <= 0.329 - 0.010
    # Under sheet 2's pivot bore callout's bottom row (r11 0.0926, shifted).
    shift = drawing.PIVOT_BORE_CALLOUT_XY[1] - 0.099
    assert (0.0926 + shift) - engagement[3] > 0.00357


# Detail B's ".738" hangs outward (left) from its dimension line,
# centred on the keep y: run 20261110T001845485Z printed it, then with a
# +/-.005 band, 24.5 mm wide under a shelf from x 19.5 to its 44.0 line; the
# bare .XXX (C1 keyed r9) is shorter, so that width bounds it.  The hold-down callout's box follows
# RD1's render (text centred on the requested x, baseline 2.7 mm under the
# requested y, 3.5 mm text): 50 mm wide for "DRILL <MOD-DIAM>3.05 THRU ALL"
# over its counterbore line, 10 mm under to 4 mm over the requested point.
def _holddown_z_text_box() -> tuple[float, float, float, float]:
    x, y = drawing.DETAIL_KEEP["HoldDownZ"]
    return (x - 0.0245, y - 0.0025, x, y + 0.0025)


def _holddown_x_text_box() -> tuple[float, float, float, float]:
    """HoldDownX's text frame as the audit read it (run 20260930T041147948Z):
    centred on the keep x, standing on its dimension line."""
    x, y = drawing.DETAIL_KEEP["HoldDownX"]
    w, h = drawing.HOLDDOWN_X_TEXT_SIZE
    line_y = y - drawing.HOLDDOWN_X_LINE_DROP
    return (x - w / 2.0, line_y, x + w / 2.0, line_y + h)


def _tip_dowel_x_text_box() -> tuple[float, float, float, float]:
    """TipDowelX's text frame, as HoldDownX's: centred on the keep x and
    standing on its dimension line (rule-23 retention, owner ruling
    2026-11-07)."""
    x, y = drawing.DETAIL_KEEP["TipDowelX"]
    w, h = drawing.TIP_DOWEL_X_TEXT_SIZE
    line_y = y - drawing.HOLDDOWN_X_LINE_DROP
    return (x - w / 2.0, line_y, x + w / 2.0, line_y + h)


def _tip_dowel_callout_box() -> tuple[float, float, float, float]:
    """The ream's value and its callout rows."""
    x0, y0 = drawing.TIP_DOWEL_CALLOUT_LOWER_LEFT
    w, h = drawing.TIP_DOWEL_CALLOUT_SIZE
    return (x0, y0, x0 + w, y0 + h)


# The hold-down callout's widest row: DRILL Ø3.05 THRU ALL at 50.0 mm (r8),
# or the mate row LOCATES MHA-DT-21 (17 characters, ~41..47 mm).  The
# underline's left end, where the leader leaves, stands 1.6 mm before it.
_CALLOUT_HALF_WIDTHS = (0.0250, 0.0262)
_CALLOUT_SHOULDER = 0.0016
# The counterbore's corner row (owner audit 2026-11-29) makes the callout
# five rows: the fifth drops the last row, its underline and the leader's
# start one row pitch (0.0056 on the v53 render).
_CALLOUT_EXTRA_ROWS = len(drawing.HOLDDOWN_CALLOUT_BELOW) - 2
_CALLOUT_ROW_PITCH = 0.0056


def _holddown_callout_box() -> tuple[float, float, float, float]:
    """Four rows centred on the request: r6 boxed them y 0.0523..0.0726 for
    a request y of 0.0625, with the underline's shoulder at their left; each
    row past four adds a row pitch at the foot."""
    x, y = drawing.HOLDDOWN_CALLOUT_XY
    half = max(_CALLOUT_HALF_WIDTHS)
    foot = y - 0.0102 - _CALLOUT_EXTRA_ROWS * _CALLOUT_ROW_PITCH
    return (x - half - _CALLOUT_SHOULDER, foot, x + half, y + 0.0101)


def _holddown_leader(half: float = 0.0250) -> tuple[tuple[float, float], tuple[float, float]]:
    """The hold-down callout's leader: from its underline's left end (r8:
    the last row's baseline, 11.17 mm under the requested y with four rows)
    to the counterbore's sheet-right wall at the underside (r8's tip)."""
    x, y = drawing.HOLDDOWN_CALLOUT_XY
    wall_x = _holddown_hole_x() + spec.HOLDDOWN_CBORE_DIA / 2.0 * _cc_scale()
    start = (
        x - half - _CALLOUT_SHOULDER,
        y - 0.011166 - _CALLOUT_EXTRA_ROWS * _CALLOUT_ROW_PITCH,
    )
    return (start, (wall_x, drawing.holddown_strip_box()[1]))


def _holddown_strip() -> tuple[float, float, float, float]:
    """Section C-C's cropped outline: its placed strip plus the crop
    fence's margin all round."""
    x0, y0, x1, y1 = drawing.holddown_strip_box()
    pad = drawing.HOLDDOWN_CROP_MARGIN_MM * _cc_scale()
    return (x0 - pad, y0 - pad, x1 + pad, y1 + pad)


def _cc_scale() -> float:
    """Sheet metres per model millimetre in section C-C."""
    ratio = drawing.HOLDDOWN_SECTION_SCALE
    return ratio[0] / ratio[1] / 1000.0


def _holddown_hole_x() -> float:
    return drawing.holddown_hole_sheet_x()


# Face-label text widths the layout audit read at r8 (3.5 mm Century Gothic).
_FACE_LABEL_WIDTHS = {"TOP FACE": 0.0221, "UNDERSIDE": 0.0247}


def _face_labels() -> dict[str, tuple[tuple[float, float], tuple]]:
    """Each face label's estimated tip and text box (_FACE_LABEL_WIDTHS by
    3.6 mm tall), keyed "<view> <text>".  Tips: A-A at 2:1 about the bore
    axis (x 0.372; looking south, top face at its head, y 0.12635 = r5's
    foot 0.11365 + 2 x 6.35 mm); C-C on its placed strip."""
    strip = drawing.holddown_strip_box()
    labels = {}
    for key, text, xs, _y, pick, offset in drawing.FACE_LABELS:
        chosen = (max if pick == "max" else min)(xs)
        if key == "A-A":
            tip = (0.372 + 2 * chosen / 1000.0, 0.12635)
        else:
            tip_x = _holddown_hole_x() + (chosen - spec.HOLDDOWN_LOCAL_X) * _cc_scale()
            tip = (tip_x, strip[3] if text == "TOP FACE" else strip[1])
        x, y = tip[0] + offset[0], tip[1] + offset[1]
        labels[f"{key} {text}"] = (tip, (x, y - 0.0036, x + _FACE_LABEL_WIDTHS[text], y))
    return labels


def _a_a_top_face_box() -> tuple[float, float, float, float]:
    """A-A's TOP FACE label as the layout audit boxes it: text to tip."""
    tip, text = _face_labels()["A-A TOP FACE"]
    return (
        min(text[0], tip[0]),
        min(text[1], tip[1]),
        max(text[2], tip[0]),
        max(text[3], tip[1]),
    )


def _cc_face_label_boxes() -> dict[str, tuple[float, float, float, float]]:
    """C-C's face labels as the layout audit boxes them: text and leader,
    out to the tip on the strip."""
    return {
        name: (
            min(text[0], tip[0]),
            min(text[1], tip[1]),
            max(text[2], tip[0]),
            max(text[3], tip[1]),
        )
        for name, (tip, text) in _face_labels().items()
        if name.startswith("C-C")
    }


def _holddown_label() -> tuple[float, float, float, float]:
    """The native C-C label as printed: 45.9 x 14.6 mm, 2.0 mm left of and
    1.7 mm over its requested lower-left (r8)."""
    lx, ly = drawing.HOLDDOWN_SECTION_LABEL_LOWER_LEFT
    return (lx - 0.0020, ly + 0.0017, lx - 0.0020 + 0.0459, ly + 0.0017 + 0.0146)


def _holddown_label_extent() -> tuple[float, float, float, float]:
    """The native C-C label's GetExtent, which the blocking audit boxes:
    46.2 x 16.45 mm from its requested lower-left (r10)."""
    lx, ly = drawing.HOLDDOWN_SECTION_LABEL_LOWER_LEFT
    return (lx, ly, lx + 0.04616, ly + 0.01645)


def _holddown_padded_outline() -> tuple[float, float, float, float]:
    """C-C's GetOutline once cropped and placed: the strip plus 10.95 mm
    across and 6.86 mm up and down, whatever the fence (r9 at 1.0 mm, r10 at
    0.5 mm: run 20261019T025545367Z, strip lower-left (0.1376, 0.0318),
    outline 0.12665..0.20213 x 0.02494..0.05136)."""
    x0, y0, x1, y1 = drawing.holddown_strip_box()
    return (x0 - 0.01095, y0 - 0.00686, x1 + 0.01095, y1 + 0.00686)


def _segments_cross(a, b) -> bool:
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    d1, d2 = orient(b[0], b[1], a[0]), orient(b[0], b[1], a[1])
    d3, d4 = orient(a[0], a[1], b[0]), orient(a[0], a[1], b[1])
    return d1 * d2 < 0 and d3 * d4 < 0


def _segment_hits_box(segment, box) -> bool:
    if any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in segment):
        return True
    corners = ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3]))
    edges = [(corners[i], corners[(i + 1) % 4]) for i in range(4)]
    return any(_segments_cross(segment, edge) for edge in edges)


def test_holddown_band_clears_border_title_block_and_captions() -> None:
    """Detail B, section C-C, the hold-down callout and C-C's face labels
    share the band under the plan captions without touching each other.

    Extents are the ones the layout audit logged on the farm (runs 2b643c17,
    e86bf319, eaafbc73): the detail label 31.5 x 16.2 mm, the section label
    46.5 x 16.2 mm, a detail's outline its circle plus 10.4 mm a side.
    e86bf319 failed on a label 8.9 mm through the bottom border; its callouts
    also ran under the title block and the plan caption.
    """
    border_bottom, border_left = 0.0127, 0.0127
    title_block = (0.216, 0.0, 0.4318, 0.066)
    captions = (
        (0.0449, 0.0805, 0.1059, 0.0853),
        (0.1497, 0.0805, 0.2185, 0.0853),
    )
    x, y = drawing.ENGAGEMENT_NOTE_XY
    lines = drawing.ENGAGEMENT_NOTE.split("\n")
    engagement = (x, y - 0.0044 * len(lines), x + max(map(len, lines)) * 0.00193, y)
    label_x, label_y = drawing.DETAIL_LABEL_LOWER_LEFT
    cx, cy = drawing.DETAIL_CENTER
    r = drawing.DETAIL_SHEET_RADIUS
    pad = drawing.DETAIL_OUTLINE_PAD
    outline = (cx - r - pad, cy - r - pad, cx + r + pad, cy + r + pad)
    assert outline[1] > 0.0097  # the zone border (eaafbc73 crossed it by 0.1)
    ours = {
        "detail label": (label_x, label_y, label_x + 0.0315, label_y + 0.0162),
        "detail outline": outline,
        ".738": _holddown_z_text_box(),
        "1.00 ±0.1": _holddown_x_text_box(),
        ".228 ±.004": _tip_dowel_x_text_box(),
        "(.188)": _tip_dowel_pivot_x_text_box(),
        "tip dowel ream": _tip_dowel_callout_box(),
        "C-C strip": _holddown_strip(),
        "C-C label": _holddown_label(),
        "hold-down callout": _holddown_callout_box(),
        **_cc_face_label_boxes(),
    }
    for name, box in ours.items():
        if name != "detail outline":
            assert box[1] > border_bottom + 0.001, name
            assert box[0] > border_left + 0.001, name
        assert not _boxes_overlap(box, title_block), name
        assert not _boxes_overlap(box, engagement), name
        for caption in captions:
            assert not _boxes_overlap(box, caption), (name, caption)
    names = list(ours)
    # HoldDownX and HoldDownZ are detail B's own dimensions, so their text
    # may stand in the detail's padded outline (HoldDownZ's stays off the
    # circle, below; the test below keeps HoldDownX off it); C-C's face labels
    # are its own notes, standing in its padding beside the ink.
    own = {
        ("detail outline", ".738"),
        ("detail outline", "1.00 ±0.1"),
        ("detail outline", ".228 ±.004"),
        ("detail outline", "(.188)"),
        ("detail outline", "tip dowel ream"),
        ("C-C strip", "C-C UNDERSIDE"),
    }
    for i, first in enumerate(names):
        for second in names[i + 1 :]:
            if (first, second) in own:
                continue
            assert not _boxes_overlap(ours[first], ours[second]), (first, second)
    # The .738 text sits outside its own extension-line span (pivot to hole),
    # so SolidWorks hangs it off the line instead of centring the line through
    # it (81788ce9: "11.|00").
    assert ours[".738"][1] >= drawing.DETAIL_HOLDDOWN_Y > drawing.DETAIL_PIVOT_Y
    assert ours[".738"][2] < cx - r
    # The pivot's extension line ends 1 mm past HoldDownZ's line; at C1 keyed's
    # station it runs at the label's height, so that end stands clear of the
    # label (run 20261110T001845485Z: through its B at x 0.044).
    label_box = ours["detail label"]
    assert label_box[1] < drawing.DETAIL_PIVOT_Y < label_box[3]
    assert drawing.DETAIL_KEEP["HoldDownZ"][0] - 0.001 >= label_box[2] + 0.002
    # The label lies under its own strip (8783776d printed it 50 mm off).
    label = ours["C-C label"]
    strip = drawing.holddown_strip_box()
    assert strip[0] < (label[0] + label[2]) / 2.0 < strip[2]
    assert label[3] < strip[1] - 0.0025
    # The layout audit holds foreign text out of C-C's padded outline, 2 mm
    # inset (text-on-view), and a view off the title block and detail B's
    # padded outline within 1.5 mm.  The blocking audit holds the native
    # label's extent within 1.5 mm of the padded outline (r10 failed on its
    # 4.2 mm overlap at 2:1).
    inset = 0.002
    padded = _holddown_padded_outline()
    inner = (padded[0] + inset, padded[1] + inset, padded[2] - inset, padded[3] - inset)
    for name in (
        ".738",
        "1.00 ±0.1",
        ".228 ±.004",
        "(.188)",
        "tip dowel ream",
        "detail label",
        "C-C label",
    ):
        assert not _boxes_overlap(ours[name], inner), name
    assert padded[2] < title_block[0] + 0.0015
    assert padded[0] > outline[2] - 0.0015
    assert _holddown_label_extent()[3] < padded[1] + 0.0015 - 0.0005
    assert _holddown_label_extent()[1] >= border_bottom - 0.0002
    # Positive control: r10's 2:1 strip and label (0.1376, 0.0318),
    # (0.1507, 0.0126) overlapped by 4.2 mm.
    r10_padded_foot = 0.0318 - 0.00686
    assert (0.0126 + 0.01645) - r10_padded_foot > 0.0015
    # Positive control: the relief note at its old anchor (0.029) meets the
    # C-C label.
    old_relief = (0.120, 0.029 - 0.0133, 0.120 + 0.0947, 0.029)
    assert _boxes_overlap(old_relief, ours["C-C label"])


def test_holddown_callout_leader_drops_through_the_hole_to_its_counterbore() -> None:
    """Machinist review r8 read C-C's counterbore as opening on the top face
    with the leader run across the strip's left piece to the counterbore's
    underside corner.  The leader now leaves the underline's left end up and
    left of the hole and drops through the Ø3.05 hole into the counterbore,
    clear of the hole's left wall at the top face and its right wall at the
    step, whether the underline starts at the widest row (50.0 mm) or the
    shorter mate row."""
    z = spec.HOLDDOWN_LOCAL_Z
    assert drawing.plate_edge_mm(z, 1) > spec.HOLDDOWN_LOCAL_X + spec.HOLDDOWN_CBORE_DIA
    s = _cc_scale()
    hole = _holddown_hole_x()
    narrow = (hole - spec.HOLDDOWN_CLEARANCE_DIA / 2.0 * s, hole + spec.HOLDDOWN_CLEARANCE_DIA / 2.0 * s)
    foot, top = drawing.holddown_strip_box()[1], drawing.holddown_strip_box()[3]
    step = foot + spec.HOLDDOWN_CBORE_DEPTH * s

    def x_at(leader, y):
        (x0, y0), (x1, y1) = leader
        return x0 + (x1 - x0) * (y - y0) / (y1 - y0)

    start, tip = _holddown_leader()
    callout = _holddown_callout_box()
    assert callout[1] > _holddown_strip()[3] + 0.005  # the rows stand over the strip
    for half in (0.0233, *_CALLOUT_HALF_WIDTHS):
        leader = _holddown_leader(half)
        assert leader[1] == tip
        assert x_at(leader, top) > narrow[0] + 0.0005
        assert x_at(leader, step) < narrow[1] - 0.0005
        assert not _segment_hits_box(leader, _holddown_label())
        for box in _cc_face_label_boxes().values():
            assert not _segment_hits_box(leader, box)
    # Positive control, r8 at 1:1: underline from (0.1371, 0.0528), tip on
    # the counterbore wall's underside corner; the line entered the strip's
    # top 11.6 mm left of the hole.
    r8_hole, r8_foot = 0.1622072, 0.041675
    r8 = ((0.1370976, 0.052834), (r8_hole + spec.HOLDDOWN_CBORE_DIA / 2000.0, r8_foot))
    r8_top = r8_foot + spec.PLATE_THICKNESS / 1000.0
    assert x_at(r8, r8_top) < r8_hole - spec.HOLDDOWN_CLEARANCE_DIA / 2000.0 - 0.01


def test_holddown_section_cuts_through_the_hole_axis_across_the_plate() -> None:
    """Section C-C cuts on the hold-down station, edge to edge, so the whole
    counterbore and clearance hole lie in the cut (8783776d eye-pass)."""
    z = spec.HOLDDOWN_LOCAL_Z
    ends = drawing.holddown_section_line_model_points()
    assert all(end[1:] == (spec.PLATE_THICKNESS / 1000.0, z / 1000.0) for end in ends)
    east, west = drawing.plate_edge_mm(z, -1), drawing.plate_edge_mm(z, +1)
    assert ends[0][0] * 1000.0 < east and ends[1][0] * 1000.0 > west
    # The plate's chord at the hold-down station, 10.45 south of the pivot on
    # #1128's stack (the prism block's centre station).
    fraction = (geometry.NORTH_OVERHANG - spec.HOLDDOWN_LOCAL_Z) / geometry.PLATE_LEN
    assert west - east == pytest.approx(
        geometry.HALF_WIDTH_N
        + geometry.WEST_HALF_N
        + (
            geometry.EAST_HALF_S
            - geometry.HALF_WIDTH_N
            + geometry.WEST_HALF_S
            - geometry.WEST_HALF_N
        )
        * fraction,
        abs=1e-9,
    )
    assert east < spec.HOLDDOWN_LOCAL_X - spec.HOLDDOWN_CBORE_DIA / 2.0
    assert west > spec.HOLDDOWN_LOCAL_X + spec.HOLDDOWN_CBORE_DIA / 2.0


def _cc_arrows_and_letters(line_x_mm):
    """Sheet boxes of C-C's sheet-up arrows and letters on the 1:2 plan.

    Arrows are 12.6 mm with 3 mm heads; each letter sat 15.5..22 mm above
    the line and 5.5 mm wide (the 8783776d render, full-res crop).
    """
    px, py = drawing.PROFILE_PIVOT_XY
    line_y = py - spec.HOLDDOWN_LOCAL_Z * 0.0005
    length, head, half_letter = 0.0126, 0.0015, 0.00275
    arrows, letters = [], []
    for x_mm in line_x_mm:
        x = px + x_mm * 0.0005
        arrows.append((x - head, line_y, x + head, line_y + length))
        letters.append((x - half_letter, line_y + 0.0155, x + half_letter, line_y + 0.022))
    return arrows, letters


def _clears_plate(box, side: int) -> bool:
    """``box`` lies outside the plate's ``side`` edge over its whole height."""
    px, py = drawing.PROFILE_PIVOT_XY
    far_z = -(box[3] - py) / 0.0005  # sheet-up is model -z (south)
    edge = px + drawing.plate_edge_mm(far_z, side) * 0.0005
    return box[2] < edge if side < 0 else box[0] > edge


def test_holddown_section_arrows_clear_the_profile_plan() -> None:
    """C-C's arrows and letters, looking south, stand outside the plate.

    As a +-9 mm partial cut the west letter landed on the plate's sloped west
    edge (8783776d).  Looking north (the default), the west arrow ran 0.5 mm
    beside the 8.0 extension line and through the R8 leader; sheet-up they
    stay clear of the corner radii's leaders and the north-edge witness.
    """
    px, py = drawing.PROFILE_PIVOT_XY
    arrows, letters = _cc_arrows_and_letters(drawing.HOLDDOWN_SECTION_LINE_X_MM)
    for side, arrow, letter in zip((-1, 1), arrows, letters):
        assert _clears_plate(arrow, side) and _clears_plate(letter, side)
    def arc_tip(label, dx, dy):
        # Sheet-up is model -z; the leader meets the arc at 45 degrees.
        cx, cz = drawing.corner_fillet_centre_mm(label)
        radius = {c[0]: c[3] for c in part.PLATE_CORNERS}[label] * 0.0005 / math.sqrt(2.0)
        return (px + cx * 0.0005 + dx * radius, py - cz * 0.0005 + dy * radius)

    r10_x, r10_y = drawing.PROFILE_KEEP["CornerNER"]
    r10_leader = ((r10_x + 0.0088233, r10_y - 0.0027781), arc_tip("NE", -1.0, -1.0))
    r8_leader = (drawing.PROFILE_KEEP["CornerNWR"], arc_tip("NW", 1.0, -1.0))
    north_edge_y = py - part.NORTH_OVERHANG * 0.0005
    nw_x = px + part.WEST_HALF_N * 0.0005
    nw_extension = ((nw_x, drawing._planned(0.0, 0.113)[1]), (nw_x, north_edge_y))
    for box in (*arrows, *letters):
        for line in (r10_leader, r8_leader, nw_extension):
            assert not _segment_hits_box(line, box)
        assert box[1] > north_edge_y
    # Positive control: 8783776d's +-9 mm ends put the west letter on the edge.
    _old_arrows, old_letters = _cc_arrows_and_letters((-9.0, 9.0))
    assert not _clears_plate(old_letters[1], 1)
    half = 9.0 * 0.0005
    length, head = 0.0126, 0.0015
    line_y = py - spec.HOLDDOWN_LOCAL_Z * 0.0005
    # Positive control: the default north-looking arrows hit the R8 leader.
    # (At the pre-C1-keyed .409 station they also crossed the 8.0 extension
    # line; the .738 cut line stands north of its end.)
    down = (px + half - head, line_y - length, px + half + head, line_y)
    old_r8_leader = (drawing._planned(0.135, 0.118), arc_tip("NW", 1.0, -1.0))
    assert _segment_hits_box(old_r8_leader, down)


def test_holddown_hole_is_the_ruled_counterbore_for_the_tip_block_screw() -> None:
    """One #4 socket-head counterbore, close clearance, drilled from under,
    .654 south of the pivot (C1 keyed, owner decision 2026-11-09, PR #1992;
    re-stationed by owner ruling 2026-11-20, #2726) and .04 to -x of the cone
    axis, the block's foot tap offset the same way, so the block itself stays
    centred."""
    import dt_cone_tip_block_spec as block

    hole = spec.HOLDDOWN_HOLE_SPEC
    assert (hole.kind, hole.size) == ("counterbore_socket", "#4")
    assert dict(hole.overrides_mm) == {
        "HoleDiameter": CLEARANCE_MM[("#4", "close")],
        "CounterBoreDiameter": spec.HOLDDOWN_CBORE_DIA,
        "CounterBoreDepth": spec.HOLDDOWN_CBORE_DEPTH,
    }
    assert spec.HOLDDOWN_CLEARANCE_DIA == pytest.approx(3.048)
    assert spec.HOLDDOWN_LOCAL_X == -1.016
    assert spec.HOLDDOWN_LOCAL_Z == -block.TIP_BLOCK_PIVOT_OFFSET
    assert spec.HOLDDOWN_LOCAL_Z == pytest.approx(-0.654 * 25.4)
    assert block.FOOT_TAP_OFFSET_X == spec.HOLDDOWN_LOCAL_X


def test_holddown_x_is_a_title_block_dimension_hanging_right_of_detail_b() -> None:
    """User ruling 2026-09-29: the hole's lateral station prints as HoldDownX
    at .XX, in detail B, at the title block's band since machinist review r1
    (farm run 20261124T125542720Z: no stack needs a tighter one).  Its 2 mm span cannot hold the text,
    and inside the circle the text either ran out through the outline (run
    20260930T030604208Z) or under the plate's east edge (run
    20260930T041147948Z), so it hangs sheet-right OUTSIDE the circle (user
    ruling 2026-09-30): every corner off the circle, clear of section C-C's
    strip and label, its line clear of the hole's rim and the pivot relief."""
    assert drawing_spec.DRAWING_PRECISION["HoldDownHole"] == {
        "HoldDownX": 2,
        "HoldDownZ": 3,
    }
    assert spec.HOLDDOWN_STATION_TOL_MM == 0.127  # the +/-.005 drilled-hole row
    assert spec.HOLDDOWN_LATERAL_TOL_MM == printed_band_mm(2, unit=spec.UNIT)
    # Neither station carries a band of its own: HoldDownX takes the .XX row,
    # HoldDownZ and the post-tap stations the .XXX row (rule 2, C1 keyed r9).
    banded = model_toleranced_dimensions(part)
    assert ("HoldDownHole", "HoldDownX") not in banded
    assert ("HoldDownHole", "HoldDownZ") not in banded
    assert not any(feature == "PostMountHoles" for feature, _ in banded)
    assert (
        spec.HOLDDOWN_STATION_TOL_MM
        == spec.POST_MOUNT_STATION_TOL_MM
        == printed_band_mm(3, unit=spec.UNIT)
    )
    text = _holddown_x_text_box()
    cx, cy = drawing.DETAIL_CENTER
    for corner_x in (text[0], text[2]):
        for corner_y in (text[1], text[3]):
            assert (
                math.dist((corner_x, corner_y), (cx, cy))
                >= drawing.DETAIL_SHEET_RADIUS + 0.001 - 1e-9
            )
    # Section C-C's cropped outline starts 2 mm or more past the text's end
    # (the uncropped 1:1 view's box, 26 mm left of its centre, run
    # 20260930T041147948Z, set this margin).
    assert text[2] <= _holddown_strip()[0] - 0.002
    assert text[1] >= drawing.HOLDDOWN_SECTION_LABEL_LOWER_LEFT[1] + 0.0162 + 0.004
    s = drawing._DETAIL_S
    line_y = text[1]
    rim_bottom = drawing.DETAIL_HOLDDOWN_Y - spec.HOLDDOWN_CLEARANCE_DIA / 2.0 * s
    relief_top = drawing.DETAIL_PIVOT_Y + spec.PIVOT_BEARING_RELIEF_DIAMETER / 2.0 * s
    arrow_half = 0.0005
    assert relief_top + arrow_half < line_y < rim_bottom - arrow_half


def test_holddown_print_worst_stack_keeps_its_margins() -> None:
    """At the wizard counterbore's .XX grade (rule 3: its three-place Ø and
    depth are clearance sizes at +/-.01) and the drilled oversize: head
    recess under the slide face, head clearance, bearing beside the hole,
    the counterbore-floor ledge and every web to a neighbour (the wall
    target).  Owner ruling 2026-11-25: "C: counterbore Ø.210, web .080, no
    shortfall (recommended)"."""
    xx = printed_band_mm(2, unit=spec.UNIT)
    assert spec.HOLDDOWN_CBORE_BAND_MM == xx
    assert spec.HOLDDOWN_CBORE_DIA == pytest.approx(0.210 * 25.4)
    assert spec.HOLDDOWN_CBORE_DEPTH == pytest.approx(0.138 * 25.4)
    head_d, head_h = 0.183 * 25.4, 0.112 * 25.4
    assert spec.HOLDDOWN_SCREW_HEAD_DIA == head_d and spec.HOLDDOWN_SCREW_HEAD_H == head_h
    assert spec.HOLDDOWN_CBORE_DEPTH - xx - head_h >= 0.1
    # The Ø.183 head enters the smallest pocket, Ø.200: .0085 a side against
    # the .0049 (0.25 mm on the diameter) the spec's guard asks.
    smallest = spec.HOLDDOWN_CBORE_DIA - xx
    assert smallest == pytest.approx(0.200 * 25.4)
    assert (smallest - head_d) / 2.0 == pytest.approx(0.0085 * 25.4)
    assert (smallest - head_d) / 2.0 >= 0.25 / 2.0
    assert 0.25 / 2.0 / 25.4 == pytest.approx(0.0049, abs=5e-5)
    assert spec.HOLDDOWN_CBORE_HEAD_CLEARANCE == pytest.approx(smallest - head_d)
    drilled = drilled_oversize_mm(unit=spec.UNIT)
    assert (head_d - (spec.HOLDDOWN_CLEARANCE_DIA + drilled)) / 2.0 >= 0.5
    ledge_min = (
        spec.PLATE_THICKNESS - spec.PLATE_STOCK_BAND - (spec.HOLDDOWN_CBORE_DEPTH + xx)
    )
    assert spec.HOLDDOWN_LEDGE_RANGE[0] == pytest.approx(ledge_min)
    assert ledge_min >= WALL_TARGET_MM
    assert min(checks.HOLDDOWN_WEBS.values()) >= WALL_TARGET_MM
    # What the hole locates, MHA-DT-21 on its MHA-DT-VN-60 screw, is the
    # screw's float in the Ø.120 clearance and the head's bearing on the
    # floor: neither reads the pocket's Ø, so the Ø.219 to Ø.210 change
    # moves neither (MHA-DT-21's dowel band covers the same float).
    wider = _exec_mutated(spec, {"HOLDDOWN_CBORE_DIA = 5.334": "HOLDDOWN_CBORE_DIA = 5.5626"})
    assert wider.TIP_HOLDDOWN_SCREW_FLOAT_MM == spec.TIP_HOLDDOWN_SCREW_FLOAT_MM
    assert wider.HOLDDOWN_HEAD_BEARING == spec.HOLDDOWN_HEAD_BEARING
    assert wider.HOLDDOWN_LEDGE_RANGE == spec.HOLDDOWN_LEDGE_RANGE
    assert wider.HOLDDOWN_HEAD_RECESS == spec.HOLDDOWN_HEAD_RECESS


def _exec_mutated(module, replacements: dict[str, str]):
    """Run ``module``'s source with literal ``replacements`` in a fresh namespace."""
    path = Path(module.__file__)
    source = path.read_text(encoding="utf-8")
    for old, new in replacements.items():
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    mutated = types.ModuleType(module.__name__)
    mutated.__file__ = str(path)
    exec(compile(source, str(path), "exec"), mutated.__dict__)
    return mutated


@pytest.mark.parametrize(
    ("replacements", "message"),
    [
        ({"HOLDDOWN_CBORE_DEPTH = 3.5052": "HOLDDOWN_CBORE_DEPTH = 3.00"}, "stand proud"),
        ({"HOLDDOWN_CBORE_DIA = 5.334": "HOLDDOWN_CBORE_DIA = 4.90"}, "does not clear"),
        ({"HOLDDOWN_SCREW_HEAD_DIA = 0.183": "HOLDDOWN_SCREW_HEAD_DIA = 0.160"}, "bears on"),
        ({"HOLDDOWN_CBORE_DEPTH = 3.5052": "HOLDDOWN_CBORE_DEPTH = 4.20"}, "ledge"),
    ],
)
def test_holddown_guards_refuse_a_spec_that_fails_at_print_worst(
    replacements: dict[str, str], message: str
) -> None:
    _exec_mutated(spec, {})  # positive control: the shipped spec passes
    with pytest.raises(AssertionError, match=message):
        _exec_mutated(spec, replacements)


@pytest.mark.parametrize(
    "replacement",
    [
        (
            "HOLDDOWN_LOCAL_Z = -dt_cone_tip_block_spec.TIP_BLOCK_PIVOT_OFFSET",
            "HOLDDOWN_LOCAL_Z = -6.00",
        ),  # onto the pivot
        ("HOLDDOWN_LOCAL_X = -1.016", "HOLDDOWN_LOCAL_X = 6.0"),  # to the west edge
    ],
)
def test_holddown_web_guard_refuses_a_station_that_crowds_a_neighbour(
    monkeypatch: pytest.MonkeyPatch, replacement: tuple[str, str]
) -> None:
    """Moved toward the pivot bore or the plate's west edge, the web check fires."""
    _exec_mutated(checks, {})  # positive control: the shipped station passes
    mutated = _exec_mutated(spec, dict([replacement]))
    monkeypatch.setitem(sys.modules, spec.__name__, mutated)
    with pytest.raises(AssertionError, match="hold-down leaves a web"):
        _exec_mutated(checks, {})


# --- the tip-block locating dowel (rule-23 retention, owner ruling 2026-11-07
# (MHA-DT-00 rubric sample, PR #2248)) ----------------------------------------
def test_tip_dowel_slip_hole_clears_the_pin_on_the_hold_down_line() -> None:
    """The slip hole is drilled #52 (owner ruling 2026-11-24, fit audit
    question 11), its DRILLED HOLES row clear of the pin at both extremes; it
    stands on the hold-down line at MHA-DT-21's own centre distance from its
    foot tap, and its station band plus the screw's float fits MHA-DT-21's
    print."""
    import dt_vn_locating_pin_spec as pin

    assert spec.TIP_DOWEL_HOLE_DIA == pytest.approx(0.0635 * 25.4)
    assert spec.TIP_DOWEL_HOLE_DRILL == "#52"
    assert spec.TIP_DOWEL_HOLE_BAND == pytest.approx((0.004 * 25.4, 0.0))
    hole_min, hole_max = spec.TIP_DOWEL_HOLE_LIMITS
    assert (hole_min, hole_max) == pytest.approx((0.0635 * 25.4, 0.0675 * 25.4))
    pin_min, pin_max = (pin.DIA + band * 25.4 for band in pin.DIA_BAND_IN)
    assert hole_min - pin_max > 0.0
    assert spec.TIP_DOWEL_SLIP_CLEARANCE_MM == pytest.approx(
        (hole_min - pin_max, hole_max - pin_min)
    )
    assert block.DOWEL_HOLE_DIA == pytest.approx(0.0625 * 25.4)
    assert spec.TIP_DOWEL_FROM_HOLDDOWN == block.DOWEL_FROM_TAP
    assert spec.TIP_DOWEL_LOCAL_X == pytest.approx(spec.HOLDDOWN_LOCAL_X + block.DOWEL_FROM_TAP)
    assert spec.TIP_DOWEL_LOCAL_Z == spec.HOLDDOWN_LOCAL_Z
    # Chained from the hold-down hole on its own +/-.004 band, which the webs
    # need; the hold-down hole itself takes the title block's grades.
    assert spec.TIP_DOWEL_STATION_TOL_MM == pytest.approx(0.004 * 25.4)
    assert spec.TIP_DOWEL_STATION_TOL_MM < spec.HOLDDOWN_STATION_TOL_MM
    assert spec.TIP_DOWEL_STATION_TOL_MM < spec.HOLDDOWN_LATERAL_TOL_MM
    # The thinnest MHA-DT-VN-60, class 3A (owner ruling 2026-11-29 (Pedro)).
    import dt_vn_cone_tip_block_screw_spec as holddown_screw

    assert holddown_screw.SHANK_DIA_MIN == pytest.approx(0.1069 * 25.4)
    drilled = drilled_oversize_mm(unit=spec.UNIT)
    float_mm = (spec.HOLDDOWN_CLEARANCE_DIA + drilled - holddown_screw.SHANK_DIA_MIN) / 2.0
    assert spec.TIP_HOLDDOWN_SCREW_FLOAT_MM == pytest.approx(float_mm)
    assert spec.TIP_DOWEL_STATION_TOL_MM + float_mm <= block.DOWEL_X_TOL_MM + 1e-9
    # The pin's lower end, pressed to the foot's floor, stays inside the
    # sliding underside at every limit.
    assert block.PLATE_STOCK_BAND_MM == spec.PLATE_STOCK_BAND
    assert spec.TIP_DOWEL_END_ABOVE_UNDERSIDE == block.DOWEL_END_ABOVE_UNDERSIDE
    assert spec.TIP_DOWEL_END_ABOVE_UNDERSIDE_RANGE_MM == block.DOWEL_END_ABOVE_UNDERSIDE_RANGE_MM
    assert spec.TIP_DOWEL_END_ABOVE_UNDERSIDE_RANGE_MM[0] >= 0.0


def test_tip_dowel_webs_meet_the_target_at_print_worst() -> None:
    """Recomputed for the tightest web: the counterbore under the plate at
    its wizard .XX largest (Ø.220), the dowel's station band and the #52
    hole's upper limit.  Owner ruling 2026-11-25: "C: counterbore Ø.210, web
    .080, no shortfall (recommended)": .0803 meets rule 17's .080 target, so
    no registry wall exception and no wall print (was .078, RV-04)."""
    cbore_r = (spec.HOLDDOWN_CBORE_DIA + printed_band_mm(2, unit=spec.UNIT)) / 2.0
    assert cbore_r * 2.0 == pytest.approx(0.220 * 25.4)
    hole_r = (spec.TIP_DOWEL_HOLE_DIA + max(spec.TIP_DOWEL_HOLE_BAND)) / 2.0
    web = spec.TIP_DOWEL_FROM_HOLDDOWN - spec.TIP_DOWEL_STATION_TOL_MM - cbore_r - hole_r
    assert checks.TIP_DOWEL_WEBS["hold-down counterbore (underside)"] == pytest.approx(web)
    assert web >= WALL_TARGET_MM
    assert web / 25.4 == pytest.approx(0.0803, abs=6e-5)
    assert min(checks.TIP_DOWEL_WEBS.values()) == pytest.approx(web)
    assert not hasattr(checks, "TIP_DOWEL_WALL_TEXT")
    assert not hasattr(checks, "TIP_DOWEL_WEB_PRINTED_IN")
    from machinist_exceptions import load_exceptions

    declared = load_exceptions(_config.CONFIG_DIR, "dt_cone_swing_platform", "part")
    assert not any("WALL" in entry.where for entry in declared)


def test_tip_dowel_web_guard_refuses_a_dowel_that_crowds_the_counterbore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _exec_mutated(checks, {})  # positive control: the shipped station passes
    mutated = _exec_mutated(spec, {})
    mutated.TIP_DOWEL_FROM_HOLDDOWN = 4.7  # 1.09 mm toward the hold-down hole
    monkeypatch.setitem(sys.modules, spec.__name__, mutated)
    with pytest.raises(AssertionError, match="tip-block locating dowel leaves a web"):
        _exec_mutated(checks, {})


def test_tip_dowel_hole_callout_flags_its_fit_note() -> None:
    """Machinist review of round 6, #7: the slip hole states its fit and the
    part it takes, by drawing number, and when it is drilled.  Under the
    untoleranced size the callout gives the drill and the flag to note 3 (no
    wall row since the Ø.210 counterbore, owner ruling 2026-11-25); the note
    carries the fit, MHA-DT-VN-69, and the drilling at the assembly step."""
    import dt_drive_train_steps

    callout = drawing.TIP_DOWEL_CALLOUT
    assert callout.split("\n") == [
        "#52 DRILL THRU",
        f"SEE NOTE {drawing.TIP_DOWEL_NOTE_NUMBER}",
    ]
    note = drawing.TIP_DOWEL_NOTE
    rows = note.split("\n")
    assert len(rows) == 2
    assert rows[0].startswith(f"{drawing.TIP_DOWEL_NOTE_NUMBER}. ")
    assert rows[1].startswith("   ")
    assert max(map(len, rows)) <= drawing.TIP_DOWEL_NOTE_WIDTH
    flat = " ".join(row.strip() for row in rows)
    step = dt_drive_train_steps.step_ref("end-play-set")
    for phrase in (
        "SLIDING FIT ON MHA-DT-VN-69",
        f"DRILLED THRU INTO MHA-DT-21 AT THIS STATION, {step}.",
    ):
        assert phrase in flat, phrase
    assert drawing_spec.DRAWING_DIMENSIONS["TipDowelProfile"] == {
        "TipDowelX",
        "TipDowelPivotX",
        "TipDowelDia",
    }
    assert drawing_spec.DRAWING_PRECISION["TipDowelProfile"] == {
        "TipDowelX": 3,
        "TipDowelPivotX": 3,
        "TipDowelDia": 4,
    }
    source = Path(drawing.__file__).read_text(encoding="utf-8")
    assert (
        'set_dimension_callouts(adapter, detail_annotations, {"TipDowelDia": TIP_DOWEL_CALLOUT})'
        in source
    )
    assert "_add_sized_note(\n        adapter,\n        TIP_DOWEL_NOTE," in source
    # Each row fits the block the layout reserves, at the r6 render's
    # measured callout text (2.87 mm a glyph; 5.45 mm a row, the size row
    # one row with no band, the underline 1.7 mm under the last row).
    assert max(map(len, callout.split("\n"))) * 0.00287 <= drawing.TIP_DOWEL_CALLOUT_SIZE[0]
    rows_height = 0.0017 + 0.00545 + (len(callout.split("\n")) - 1) * 0.00545 + 0.0036
    assert rows_height <= drawing.TIP_DOWEL_CALLOUT_SIZE[1] + 1e-9


def test_each_sheet_prints_the_notes_its_flags_name() -> None:
    """Rule 7, integration proof run 20261109T062834910Z: the dowel note
    printed on sheet 1 as a second note 1 while its SEE NOTE 1 flag stood in
    detail B on sheet 2.  The notes number once across the drawing; sheet 1
    (section A-A's relief flag) carries note 1, sheet 2 (the post-mount tap
    callout and detail B's ream) notes 2 and 3."""

    numbers = (
        drawing.RELIEF_NOTE_NUMBER,
        drawing.ENGAGEMENT_NOTE_NUMBER,
        drawing.TIP_DOWEL_NOTE_NUMBER,
    )
    assert numbers == (1, 2, 3)
    assert drawing.RELIEF_NOTE.startswith("1. ")
    assert drawing.ENGAGEMENT_NOTE.startswith("2. ")
    assert drawing.TIP_DOWEL_NOTE.startswith("3. ")
    assert drawing.RELIEF_FLAG == "SEE NOTE 1"
    assert "SEE NOTE 2" in drawing.POST_MOUNT_CALLOUT_BELOW
    assert drawing.TIP_DOWEL_CALLOUT.split("\n")[-1] == "SEE NOTE 3"


def test_tip_dowel_note_stands_in_the_band_over_the_title_block() -> None:
    """Sheet 2, under note 2 (ink 0.0760..0.0795, the r6 render's): the
    title block's top line at 0.0648 (r6).  The note's first row inks 3.47
    mm (the engagement note's), each further row 4.4 mm."""
    x, y = drawing.TIP_DOWEL_NOTE_XY
    rows = drawing.TIP_DOWEL_NOTE.split("\n")
    bottom = y - 0.00347 - (len(rows) - 1) * drawing.TIP_DOWEL_NOTE_ROW_HEIGHT
    right = x + max(map(len, rows)) * drawing.TIP_DOWEL_NOTE_GLYPH_WIDTH
    assert x == drawing.ENGAGEMENT_NOTE_XY[0]
    engagement_ink_bottom = drawing.ENGAGEMENT_NOTE_XY[1] - 0.0035
    assert engagement_ink_bottom == pytest.approx(0.0760)
    assert y <= engagement_ink_bottom - 0.0015
    assert bottom >= 0.0648 + 0.0015
    assert x > 0.2185 + 0.002  # plan caption row
    assert right < 0.4191 - 0.002  # the sheet's inner border
    # Clear of the pivot bore callout's left end (x ~0.1666) above, and of
    # detail B's callout block (right end ~0.152) to the left.
    assert x > 0.152 + 0.002
    assert drawing.TIP_DOWEL_NOTE_CHAR_HEIGHT == 0.0025


def test_build_cuts_the_tip_dowel_hole_on_a_named_axis() -> None:
    banded = model_toleranced_dimensions(part)
    assert banded[("TipDowelProfile", "TipDowelX")] == "TIP_DOWEL_STATION_TOL_MM"
    assert ("TipDowelProfile", "TipDowelDia") not in banded
    # Round 6, #6: the pivot-axis station is a reference, no band.
    assert ("TipDowelProfile", "TipDowelPivotX") not in banded
    # The equations put the REF station where the spec does.
    assert spec.TIP_DOWEL_FROM_HOLDDOWN - abs(spec.HOLDDOWN_LOCAL_X) == pytest.approx(
        spec.TIP_DOWEL_LOCAL_X
    )


def test_tip_dowel_stays_chained_for_the_stack() -> None:
    """Round 6, #6, delegated ruling 2026-11-07 (option A): from the pivot at
    +/-.004, with HoldDownX's own +/-.004, the dowel-to-hold-down distance
    takes both bands, and the plate's counterbore web and MHA-DT-21's +X
    face web both fall under the wall target; the chained station holds
    both, so it controls and the pivot-axis station is a reference.  One
    locating scheme per hole (rule 10; integration proof 20261109T105251629Z
    read a controlling .188 beside it as a second one).  Both parts are
    drilled at this station at MHA-DT-00 step 3, which note 3 says, naming
    MHA-DT-21 (rule 4; run 8 review, RV-05); the .228 itself carries only
    its value and band (rule 7)."""
    assert spec.TIP_DOWEL_FROM_HOLDDOWN == block.DOWEL_FROM_TAP
    flat = " ".join(row.strip() for row in drawing.TIP_DOWEL_NOTE.split("\n"))
    assert f"DRILLED THRU INTO {drawing.TIP_BLOCK_NUMBER} AT THIS STATION" in flat
    assert "SPACED TO MATCH" not in flat
    assert drawing.TIP_BLOCK_NUMBER == "MHA-DT-21"
    web = checks.TIP_DOWEL_WEBS["hold-down counterbore (underside)"]
    assert web >= WALL_TARGET_MM
    from_pivot_band = (
        spec.TIP_DOWEL_STATION_TOL_MM + spec.HOLDDOWN_LATERAL_TOL_MM + spec.TIP_HOLDDOWN_SCREW_FLOAT_MM
    )
    plus_x = block.WORST_DOWEL_WEBS_MM["+X face"]
    assert plus_x >= WALL_TARGET_MM
    # From the pivot both webs fall under the .080 target.
    assert web - spec.HOLDDOWN_LATERAL_TOL_MM < WALL_TARGET_MM
    assert plus_x - (from_pivot_band - block.DOWEL_X_TOL_MM) < WALL_TARGET_MM


def _tip_dowel_pivot_x_text_box() -> tuple[float, float, float, float]:
    """TipDowelPivotX's text frame, as HoldDownX's: centred on the keep x and
    standing on its dimension line."""
    x, y = drawing.DETAIL_KEEP["TipDowelPivotX"]
    w, h = drawing.TIP_DOWEL_PIVOT_X_TEXT_SIZE
    line_y = y - drawing.HOLDDOWN_X_LINE_DROP
    return (x - w / 2.0, line_y, x + w / 2.0, line_y + h)


def test_tip_dowel_texts_stand_off_detail_b_circle() -> None:
    """The new texts stand outside detail B's circle (HoldDownX's rule).  The
    pivot-axis REF station takes HoldDownX's former band under the hold-down
    hole and HoldDownX drops a text height, so the REF's dowel witness ends
    above HoldDownX's line and crosses no dimension line.  The ream's leader
    leaves its underline's left end (r6 render) and reaches the rim east of
    the dowel's witnesses, under TipDowelX's line and over the REF text."""
    cx, cy = drawing.DETAIL_CENTER
    for box in (_tip_dowel_x_text_box(), _tip_dowel_callout_box(), _tip_dowel_pivot_x_text_box()):
        for corner_x in (box[0], box[2]):
            for corner_y in (box[1], box[3]):
                assert (
                    math.dist((corner_x, corner_y), (cx, cy))
                    >= drawing.DETAIL_SHEET_RADIUS + 0.001 - 1e-9
                )
    assert _tip_dowel_x_text_box()[2] < drawing.DETAIL_HOLDDOWN_X
    assert _tip_dowel_x_text_box()[1] > _holddown_z_text_box()[3]
    pivot_text = _tip_dowel_pivot_x_text_box()
    assert _tip_dowel_callout_box()[1] >= pivot_text[3] + 0.0015 - 1e-9
    assert pivot_text[1] >= _holddown_x_text_box()[3] + 0.0011 - 1e-9
    # Run 20261110T001845485Z measured HoldDownX's printed text 4.5 mm over
    # its line top and TipDowelPivotX's from its own line up; the layout
    # audit wants 1.78 mm of air between them (it read 0.15 at a 1.1 mm drop).
    holddown_x_top = drawing.HOLDDOWN_X_LINE_Y + 0.0045
    assert drawing.TIP_DOWEL_PIVOT_X_LINE_Y - holddown_x_top >= 0.00178
    s = drawing._DETAIL_S
    dowel = (drawing.DETAIL_TIP_DOWEL_X, drawing.DETAIL_HOLDDOWN_Y)
    assert dowel[0] - cx == pytest.approx(spec.TIP_DOWEL_LOCAL_X * s)
    r = spec.TIP_DOWEL_HOLE_DIA / 2.0 * s
    # The REF's dowel witness overshoots its line by 1.3 mm and stops short
    # of HoldDownX's line; HoldDownX's line clears the top relief's crown.
    assert drawing.TIP_DOWEL_PIVOT_X_LINE_Y - 0.0013 > drawing.HOLDDOWN_X_LINE_Y + 0.001
    crown = drawing.DETAIL_PIVOT_Y + spec.PIVOT_BEARING_RELIEF_DIAMETER / 2.0 * s
    assert drawing.HOLDDOWN_X_LINE_Y > crown + 0.001
    # The REF line passes 1.1 mm under the hold-down's rim, as HoldDownX's did.
    rim = drawing.DETAIL_HOLDDOWN_Y - spec.HOLDDOWN_CLEARANCE_DIA / 2.0 * s
    assert drawing.TIP_DOWEL_PIVOT_X_LINE_Y == pytest.approx(rim - 0.0011)
    box = _tip_dowel_callout_box()
    start = (box[0], box[1])
    run = math.dist(start, dowel)
    tip = tuple(d + (a - d) / run * r for a, d in zip(start, dowel))
    assert tip[0] > dowel[0] + 0.0001
    assert max(start[1], tip[1]) < drawing.TIP_DOWEL_X_LINE_Y - 0.001
    assert min(start[1], tip[1]) > pivot_text[3]
    assert start[0] < pivot_text[0]


def test_crank_axis_follows_the_actual_train() -> None:
    assert crank_axis.CRANK_AXIS_OFF == cone_line.PIVOT_XZ[0] - cone_line.X_CRANK
    assert crank_axis.CRANK_AXIS_Y == cone_line.Y_CRANK - cone_line.Y_BASE_TOP
    assert crank_axis.CRANK_PLANE_ANGLE == cone_line.INCLINE_DEG
    assert spec.POST_CONE_BORE_HEIGHT > gear64.OUTSIDE_DIA / 2.0
    assert spec.crank_gear_platform_clearance() >= 0.5
    assert len(drawing.SHEET_NAMES) == 2
    assert drawing.SHEET_SCALES == {name: drawing.SHEET_SCALE for name in drawing.SHEET_NAMES}


def test_nominal_crank_axis_follows_the_post_station_and_the_swing() -> None:
    chain_z = seat_geometry.CHAIN_MID_Z
    at_chain = crank_axis.crank_axis_nominal_xy_mm(chain_z)
    assert at_chain == pytest.approx((cone_line.X_CRANK, cone_line.Y_CRANK))
    swung = crank_axis.crank_axis_nominal_xy_mm(chain_z, 3.0)
    farther = crank_axis.crank_axis_nominal_xy_mm(chain_z - 20.0, 3.0)
    assert farther[0] - swung[0] == pytest.approx(-20.0 * math.tan(math.radians(3.0)))
    assert farther[1] == swung[1]
    with pytest.raises(ValueError, match="parallel"):
        crank_axis.crank_axis_nominal_xy_mm(chain_z, 90.0)


def test_unrelieved_plate_budget_spends_all_booked_sources() -> None:
    import dt_cone_pivot_post_spec as post

    budget = spec.crank_gear_platform_budget()
    assert set(budget) == {
        "printed journal height", "journal height lower band",
        "printed maximum tip radius", "gear seat eccentricity",
        "shaft running float and tilt", "relative-crank FCF air reserve (not a cone-axis grade)",
        "conservative angular air reserve (not a BASIC-angle grade)", "tooth cutting runout",
        "local platform stock variation",
    }
    assert budget["journal height lower band"] == -post.JOURNAL_AXIS_HEIGHT_TOLERANCE_MM
    assert budget["local platform stock variation"] == -2 * spec.PLATE_STOCK_BAND
    assert budget["tooth cutting runout"] == -gear64.TOOTH_RUNOUT_TIR_MM / 2
    assert all(value < 0 for name, value in budget.items() if name != "printed journal height")
    assert spec.crank_gear_platform_clearance() == pytest.approx(sum(budget.values()))
    assert spec.cone_shaft.JOURNAL_SUPPORT_SPAN_MIN_MM < post.CONE_BOSS_LENGTH


def test_platform_air_uses_actual_contact_span(monkeypatch) -> None:
    initial = spec.crank_gear_platform_budget()["shaft running float and tilt"]
    monkeypatch.setattr(
        spec.cone_shaft, "JOURNAL_SUPPORT_SPAN_MIN_MM",
        spec.cone_shaft.JOURNAL_SUPPORT_SPAN_MIN_MM / 2.0,
    )
    assert spec.crank_gear_platform_budget()["shaft running float and tilt"] < initial


def test_lower_journal_and_larger_tip_close_air_without_changing_bands(monkeypatch) -> None:
    import dt_cone_pivot_post_spec as post

    before = spec.crank_gear_platform_clearance()
    # .080 in: whole steps of the 64T's inch print grid.
    monkeypatch.setattr(gear64, "OUTSIDE_DIA", gear64.OUTSIDE_DIA + 2.032)
    assert spec.crank_gear_platform_clearance() == pytest.approx(before - 1.016)
    monkeypatch.setattr(post, "BORE_HEIGHT", post.BORE_HEIGHT - 3.0)
    assert spec.crank_gear_platform_clearance() < 0.5


_CBORE_PARTS = {
    5: "<HOLE-CBORE><MOD-DIAM><hw-cbdia> <HOLE-DEPTH><hw-cbdepth>",
    6: "",
    7: "<MOD-DIAM><hw-diam> THRU ALL",
    8: "",
}


def test_holddown_callout_drills_in_its_thru_row_and_names_face_and_mate() -> None:
    """Machinist review r1: "DRILL ⌴ Ø5.56" read as drilling the counterbore,
    and the +-0.1 stations of detail B named no mate (rule 4)."""
    updated = drawing.holddown_callout_definitions(dict(_CBORE_PARTS))
    assert updated[5] == _CBORE_PARTS[5]
    assert updated[7] == "<MOD-DIAM><hw-diam> DRILL THRU ALL"
    assert updated[8] == "CORNER R.005 MAX\nLOCATES MHA-DT-21"
    counted = drawing.holddown_callout_definitions(
        {**_CBORE_PARTS, 7: "<NUM_INST>X <MOD-DIAM><hw-diam> THRU ALL"}
    )
    assert counted[7] == "<NUM_INST>X <MOD-DIAM><hw-diam> DRILL THRU ALL"
    # Rule 26: the reamed pivot reads size, process, depth.
    pivot = drawing.pivot_callout_definitions(
        {5: "<MOD-DIAM><hw-diam> THRU ALL", 6: "", 7: "", 8: ""}
    )
    assert pivot[5] == "<MOD-DIAM><hw-diam> REAM THRU ALL"
    assert pivot[8] == "MHA-DT-VN-52 SHOULDER ENTERS, SWINGS FREE"
    # Round 1 seat: the Hole Wizard writes the depth as its <hw-thru> token.
    native = drawing.pivot_callout_definitions(
        {5: "<MOD-DIAM> <hw-diam> <hw-thru>", 6: "", 7: "", 8: ""}
    )
    assert native[5] == "<MOD-DIAM> <hw-diam> REAM <hw-thru>"
    holddown = drawing.holddown_callout_definitions(
        {
            5: "<HOLE-CBORE><MOD-DIAM><hw-cbdia> <HOLE-DEPTH><hw-cbdepth>",
            6: "",
            7: "<MOD-DIAM><hw-thruholedia> <hw-thru>",
            8: "",
        }
    )
    assert holddown[7] == "<MOD-DIAM><hw-thruholedia> DRILL <hw-thru>"
    # Fail closed on a layout the rewrite was not written for.
    with pytest.raises(RuntimeError, match="already prints below"):
        drawing.holddown_callout_definitions({**_CBORE_PARTS, 8: "X"})
    with pytest.raises(RuntimeError, match="not one upper part"):
        drawing.holddown_callout_definitions({**_CBORE_PARTS, 5: "THRU", 7: "THRU"})
    with pytest.raises(RuntimeError, match="unexpected hole callout parts"):
        drawing.callout_below_definitions({5: "", 6: "", 7: ""}, ("A",))


@pytest.mark.parametrize("stale", [None, "definition", "resolved"])
def test_post_mount_class_override_preserves_native_thread_rows(monkeypatch, stale) -> None:
    import _hole_callout_thread_class as thread_class

    original = {
        5: "<NUM_INST>X <hw-threaddesc> - <hw-threadclass> THRU ALL",
        6: "<HOLE-DEPTH><hw-threaddepth>",
        7: "<MOD-DIAM><hw-diam> <HOLE-DEPTH><hw-depth>",
        8: "\n".join(drawing.POST_MOUNT_CALLOUT_BELOW),
    }
    expected = {**original, 5: "<NUM_INST>X <hw-threaddesc> THRU ALL"}

    class NativeCallout:
        def __init__(self):
            self.definitions = dict(original)
            self.writes = []

        def IsHoleCallout(self):
            return True

        def GetText(self, part):
            if part >= 5:
                return self.definitions[part]
            definition = self.definitions[part + 4]
            resolved = definition.replace("<hw-threadclass>", "2B")
            if stale == "resolved" and part == 1:
                resolved += " - 2B"
            return resolved

        def SetText(self, part, text):
            self.writes.append((part, text))
            if stale != "definition":
                self.definitions[part + 4] = text

    native = NativeCallout()
    monkeypatch.setattr(thread_class, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(drawing, "_early_bound", lambda value, _kind: value)
    if stale:
        with pytest.raises(RuntimeError, match="kept its thread class|still prints its class"):
            drawing._omit_post_mount_thread_class(native)
    else:
        drawing._omit_post_mount_thread_class(native)
        assert native.definitions == expected
    assert native.writes == [(1, expected[5])]
    assert spec.POST_MOUNT_SPEC.thread_class == "2B"
    # Keep the native count/designation/size/depth/break/mate definitions,
    # and ensure the production build applies this part-local override.
    source = ast.parse(Path(drawing.__file__).read_text())
    assert any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_omit_post_mount_thread_class"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "post_mount_callout"
        for node in ast.walk(source)
    )


def test_post_mount_tap_drill_prints_three_inch_places() -> None:
    """Rule 3 (machinist review of run 20261101T085308503Z): Ø.20 -> Ø.201."""
    assert drawing.POST_MOUNT_CALLOUT_PRECISION == {"hw-thrutapdrldia": 3}
    places = drawing.POST_MOUNT_CALLOUT_PRECISION["hw-thrutapdrldia"]
    assert f"{spec.POST_MOUNT_TAP_DIA / 25.4:.{places}f}" == "0.201"


def test_tight_bands_name_their_mates_on_their_callouts() -> None:
    """Rule 4: the reamed bore names its gauge (the bought shoulder) and its
    acceptance; both +-0.1 hole groups name their mates at their callouts."""
    assert drawing.PIVOT_BORE_CALLOUT_BELOW == (
        "MHA-DT-VN-52 SHOULDER ENTERS, SWINGS FREE",
    )
    assert "MHA-DT-05" in drawing.POST_MOUNT_CALLOUT_BELOW[0]
    assert "MHA-DT-21" in drawing.HOLDDOWN_CALLOUT_BELOW[-1]
    pivot = drawing.callout_below_definitions(
        {5: "REAM <MOD-DIAM><hw-diam>", 6: "", 7: "", 8: ""},
        drawing.PIVOT_BORE_CALLOUT_BELOW,
    )
    assert pivot == {
        5: "REAM <MOD-DIAM><hw-diam>",
        6: "",
        7: "",
        8: "MHA-DT-VN-52 SHOULDER ENTERS, SWINGS FREE",
    }
    # SolidWorks drops multi-line text above a dimension; every added row is
    # below, and the tallest callout's rows stay in their free fields.
    for rows in (
        drawing.PIVOT_BORE_CALLOUT_BELOW,
        drawing.POST_MOUNT_CALLOUT_BELOW,
        drawing.HOLDDOWN_CALLOUT_BELOW,
    ):
        assert all("\n" not in row for row in rows)
    # ~2.4 mm a character at 3.5 mm: the hold-down's mate row, centred on its
    # requested x, ends left of the title block.
    width = len(drawing.HOLDDOWN_CALLOUT_BELOW[-1]) * 0.0024
    assert drawing.HOLDDOWN_CALLOUT_XY[0] + width / 2.0 < 0.216


def test_printed_corner_limits_are_the_specs() -> None:
    """Owner audit 2026-11-29 (inside-corner seats): the print-only rows say
    the spec's corner limits, and each limit clears its mate by .001."""
    import dt_cone_swing_platform_drawing_spec as dspec

    def r_max(mm: float) -> str:
        return f"R.{round(mm / 0.0254):03d} MAX"

    assert dspec.HOLDDOWN_CORNER_CALLOUT == f"CORNER {r_max(spec.HOLDDOWN_CBORE_CORNER_R_MAX)}"
    assert dspec.HOLDDOWN_CALLOUT_BELOW[0] == dspec.HOLDDOWN_CORNER_CALLOUT
    assert dspec.RELIEF_CORNER_TEXT == (
        f"FLOOR CORNERS {r_max(spec.PIVOT_RELIEF_FLOOR_CORNER_R_MAX)}."
    )
    assert dspec.RELIEF_CORNER_TEXT in " ".join(drawing.RELIEF_NOTE.split())
    assert (
        spec.PIVOT_RELIEF_HEAD_GAP_MIN - spec.PIVOT_RELIEF_FLOOR_CORNER_R_MAX
        >= 0.0254 - 1e-9
    )


def test_relief_fit_note_stands_over_section_a_a_clear_of_its_neighbours() -> None:
    """Rule 7: note 1 (the conditional top relief) is flagged by a leader to
    the top face at the pivot on A-A (machinist review r1 read the note under
    C-C as C-C's); its five rows stand over the title block."""
    x, y = drawing.RELIEF_NOTE_XY
    lines = drawing.RELIEF_FLAG.split("\n")
    assert drawing.RELIEF_FLAG == f"SEE NOTE {drawing.RELIEF_NOTE_NUMBER}"
    # r2 measured the note's rows at 2.8 mm a character, ~4.2 mm a row.
    right = x + max(map(len, lines)) * 0.0028
    bottom = y - len(lines) * 0.0042
    assert x > 0.296 + 0.002  # 213.56 dimension line (CapECz)
    assert 0.1692 - y > 0.00357  # r11 CapECz text bottom vs note top
    assert bottom > 0.1366 + 0.002  # A-A's PlateThk text
    assert y < drawing.ISO_CAPTION_UPPER_LEFT[1] - 0.0048 - 0.002  # iso caption
    assert drawing.ISO_CAPTION_UPPER_LEFT[1] < 0.189 - 0.002  # isometric's ink
    assert drawing.RELIEF_TIP_INSET_MM < spec.PIVOT_BEARING_RELIEF_DIAMETER / 2.0
    # A-A looks south, so the top face stands at the strip's head (y
    # 0.12635).  The leader leaves the top row's right end and falls to the
    # left-hand piece's top beside the bore, where note 1's relief would
    # open; it passes between the seat's Ra text and the TOP FACE label's box.
    scale = 2.0 / 1000.0
    head = 0.12635
    bore = drawing.PIVOT_HOLE_DIA / 2.0
    relief = spec.PIVOT_BEARING_RELIEF_DIAMETER / 2.0

    def tip_at(side: int) -> tuple[float, float]:
        return (0.372 + side * (bore + drawing.RELIEF_TIP_INSET_MM) * scale, head)

    start, tip = (right, y - 0.0015), tip_at(-1)

    def x_at(row_y: float) -> float:
        return start[0] + (tip[0] - start[0]) * (start[1] - row_y) / (start[1] - tip[1])

    assert 0.372 - relief * scale < tip[0] < 0.372 - bore * scale
    note_rows = drawing.RELIEF_NOTE.splitlines()
    assert len(note_rows) == 5
    note_top = drawing.RELIEF_NOTE_XY_UPPER_LEFT[1]
    assert note_top - len(note_rows) * drawing.NOTE_ROW_HEIGHT >= 0.066 + 0.002  # title block
    seat_text_right = drawing.SEAT_FINISH_XY[0] + 0.0164  # r2: Ra 3.2 ends +16.4 mm
    for row in (drawing.SEAT_FINISH_XY[1], drawing.SEAT_FINISH_XY[1] + 0.0061):
        assert x_at(row) > seat_text_right + 0.005
    # The layout audit boxes each note from its text to its tip (r2: the
    # TOP FACE label on the left-hand piece lay inside this note's box).
    note_box = (x, tip[1], max(right, tip[0]), y)
    assert not _boxes_overlap(note_box, _a_a_top_face_box())
    old_tip = (0.372 - 2 * 6.8 / 1000.0, head)
    old_box = (old_tip[0] - 0.024, head, old_tip[0], head + 0.0086)
    assert _boxes_overlap(note_box, old_box)


def test_both_sections_name_their_faces() -> None:
    """Machinist review r3 blocker: neither section named a face.  Both look
    south, top face at the head (machinist review of e04fd60).  A-A names
    its top face, over its strip; C-C its underside, the face its hold-down
    counterbore opens on (enlarged, no field right of its strip holds a TOP
    FACE label short of the title block).  The callout keeps one row of
    words (rule 7, Codjiflo review of #3841): the label names the face."""
    labels = {(key, text) for key, text, *_ in drawing.FACE_LABELS}
    assert labels == {("A-A", "TOP FACE"), ("C-C", "UNDERSIDE")}
    assert drawing.HOLDDOWN_CALLOUT_BELOW == ("CORNER R.005 MAX", "LOCATES MHA-DT-21")
    for _key, text, _xs, model_y, pick, _offset in drawing.FACE_LABELS:
        assert model_y == (spec.PLATE_THICKNESS if text == "TOP FACE" else 0.0)
        assert pick in {"max", "min"}
    labels = _face_labels()
    # Each tip stands beyond one end of its text, so the leader does not run
    # back through the letters (r6: two leader-through-own-text).
    for name, (tip, text) in labels.items():
        assert tip[0] < text[0] - 0.0015 or tip[0] > text[2] + 0.0015, name
    # A-A's label over the right-hand piece's top face outboard of the
    # relief, right of the relief note's text-to-tip box, over (0.25).
    tip, top = labels["A-A TOP FACE"]
    relief_edge = 0.372 + spec.PIVOT_BEARING_RELIEF_DIAMETER / 1000.0
    assert relief_edge < tip[0] < 0.3899  # r2: right-hand piece ends 0.3899
    assert top[1] > tip[1] + 0.004  # strip head
    assert top[1] > 0.1352 + 0.004  # (0.25) text top (r2)
    assert top[0] > 0.3637 + 0.002  # relief note's tip (r2)
    assert top[2] < 0.4149  # border less the audit's 4 mm
    # C-C's UNDERSIDE: its tip on the solid underside left of the
    # counterbore, its text clear of the native label by more than the
    # audit's separation (3.57 mm; r8 advisory at 2.26).
    tip, under = labels["C-C UNDERSIDE"]
    strip = drawing.holddown_strip_box()
    cbore_left = _holddown_hole_x() - spec.HOLDDOWN_CBORE_DIA / 2.0 * _cc_scale()
    assert strip[0] + 0.001 < tip[0] < cbore_left - 0.001
    assert tip[1] == pytest.approx(strip[1])
    assert _holddown_label()[0] - under[2] > 0.0036
    assert under[3] < strip[1] - 0.002


def test_detail_parent_letter_clears_the_relief_arrow_and_station_witness():
    # r11 native letter anchor and printed box; translating this fixture is
    # an offline placement calculation, not evidence of the new native print.
    old_anchor = (0.184923, 0.1339812)
    old_box = (0.1861, 0.1273, 0.1897, 0.1335)
    dx, dy = (
        drawing.DETAIL_PARENT_LETTER_XY[i] - old_anchor[i] for i in range(2)
    )
    x0, y0, x1, y1 = (
        old_box[0] + dx, old_box[1] + dy, old_box[2] + dx, old_box[3] + dy
    )
    assert x0 > 0.1858 + 0.002  # relief-width arrow's former near-text finding
    assert y0 > 0.1267 + 0.002  # pivot baseline witness
    assert x0 > 0.182811 + 0.002  # detail circle's right edge
    assert x1 < 0.225 - 0.002 and y1 < 0.1732 - 0.002  # other stations


def test_pivot_callout_has_a_full_text_height_between_the_identifier_and_caption():
    # r11 printed box at y92.6..106.3 mm for the 99 mm anchor.
    shift = drawing.PIVOT_BORE_CALLOUT_XY[1] - 0.099
    assert 0.1084 - (0.1063 + shift) > 0.00357
    assert (0.0926 + shift) - 0.085 > 0.00357


def test_pivot_callout_leader_exits_away_from_text_and_clears_detail_d_and_north_edge():
    """v57 machinist review (rule 14): at x=0.215, RD1's 106.4 mm bottom row
    placed the underline's left knee (0.1602) left of the pivot bore (0.1769),
    so the diagonal leader rose up-right through the 'M' of 'MHA-DT-VN-52'.
    Shifting right puts the left knee right of the bore so the leader rises
    up-left away from all text, while clearing 'D' and NorthEdgeZ's witness."""
    # Measured on v57 run 20261213T052850192Z layout-audit RD1/NorthEdgeZ and
    # PDF charbox at anchors PIVOT_BORE_CALLOUT_XY=(0.215, 0.097),
    # FEATURE_PIVOT_XY=(0.1767, 0.1267), RELIEF_DETAIL_PARENT_LETTER_XY=(0.189, 0.1145).
    # Translating these fixtures by deltas from current constants is an offline
    # placement check, not a substitute for native render inspection.
    row_half_w = 0.1064 / 2.0
    shoulder = 0.0015875
    callout_dy = drawing.PIVOT_BORE_CALLOUT_XY[1] - 0.097
    underline_y = 0.091417 + callout_dy
    row_top_y = underline_y + 0.0035
    pivot_dx = drawing.FEATURE_PIVOT_XY[0] - 0.1767
    pivot_dy = drawing.FEATURE_PIVOT_XY[1] - 0.1267
    bore_x, bore_y = 0.1768623 + pivot_dx, 0.1267 + pivot_dy
    bore_r = drawing.PIVOT_HOLE_DIA / 2.0 * drawing._PLAN_PER_MM
    d_dx = drawing.RELIEF_DETAIL_PARENT_LETTER_XY[0] - 0.189
    d_dy = drawing.RELIEF_DETAIL_PARENT_LETTER_XY[1] - 0.1145
    d_x0, d_y0, d_y1 = 0.1866 + d_dx, 0.1121 + d_dy, 0.1183 + d_dy
    north_witness_y = 0.123144 + pivot_dy

    def leader_segment(callout_x: float) -> tuple[tuple[float, float], tuple[float, float], float]:
        text_left = callout_x - row_half_w
        knee = (text_left - shoulder, underline_y)
        dx, dy = knee[0] - bore_x, knee[1] - bore_y
        dist = math.hypot(dx, dy)
        tip = (bore_x + bore_r * dx / dist, bore_y + bore_r * dy / dist)
        return knee, tip, text_left

    def x_at_y(p0: tuple[float, float], p1: tuple[float, float], y: float) -> float:
        return p0[0] + (p1[0] - p0[0]) * (y - p0[1]) / (p1[1] - p0[1])

    # Positive control: old x=0.215 ran through the 'M' at the row's top edge.
    old_knee, old_tip, old_text_left = leader_segment(0.215 + pivot_dx)
    assert x_at_y(old_knee, old_tip, row_top_y) > old_text_left

    # Current station: knee is strictly right of the bore, so the leader angles
    # up-left away from the text and clears 'M' by more than the shoulder.
    knee, tip, text_left = leader_segment(drawing.PIVOT_BORE_CALLOUT_XY[0])
    assert knee[0] > bore_x + 0.005
    assert x_at_y(knee, tip, row_top_y) < text_left - shoulder
    # Clears Detail D parent letter 'D' across its full height.
    assert max(x_at_y(knee, tip, d_y0), x_at_y(knee, tip, d_y1)) < d_x0 - 0.003
    # Clears NorthEdgeZ lower witness (starts at bore_x + NORTH_EDGE_WITNESS_START_PAST_PIVOT).
    north_witness_start_x = bore_x + drawing.NORTH_EDGE_WITNESS_START_PAST_PIVOT
    assert x_at_y(knee, tip, north_witness_y) < north_witness_start_x - 0.0015


def test_rv05_accepts_both_form_4_and_narrower_drilled_station_band() -> None:
    """RV-05 keeps delegated ruling 2026-11-25 (D37) for form-4 status and
    records delegated ruling 2026-12-13 (Main) for widening to the ±.005
    drilled-hole shop-table row, scoped strictly to this station."""
    from machinist_exceptions import load_exceptions

    entry = {
        e.id: e
        for e in load_exceptions(_config.CONFIG_DIR, "dt_cone_swing_platform", "part")
    }["RV-05"]
    assert entry.kind == "accept"
    assert ".228 ±.004" in entry.where
    assert "±.004" in entry.finding and "±.005" in entry.finding
    assert "delegated ruling 2026-11-25 (Main)" in entry.reason
    assert "delegated ruling 2026-12-13 (Main), no precedent; owner review #2144" in entry.reason
    assert "owner ruling 2026-11-25 C" in entry.reason
    assert entry.reason.endswith("Accepts this station only.")


def test_pivot_section_uses_profile_station_and_native_connected_style():
    """Pin the actual A-A dataflow, not merely the presence of 'profile'."""
    tree = ast.parse(Path(drawing.__file__).read_text(encoding="utf-8"))
    build = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "build")
    assignments = {
        node.targets[0].id: node
        for node in build.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    aa = assignments["section"]
    cc = assignments["holddown_section"]
    style = next(
        node for node in build.body
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "_set_connected_section_lines"
    )
    assert style.lineno < aa.lineno < cc.lineno
    assert ast.unparse(cc.value.args[1]) == "profile"
    holes = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "_place_holes_sheet"
    )
    detail = next(
        node for node in holes.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == "detail"
    )
    assert ast.unparse(detail.value.args[1]) == "plan"
    assert "PostMount" not in " ".join(drawing.PROFILE_KEEP)
    assert {"PostMountWestZ", "PostMountEastZ"} <= drawing.FEATURE_KEEP.keys()

    profile = object()
    projections = []

    def project(_adapter, view, point, **_kwargs):
        projections.append((view, point))
        return (0.071811, 0.126724)

    namespace = {
        "adapter": object(), "profile": profile,
        "model_point_in_view": project, "SECTION_CENTER": drawing.SECTION_CENTER,
        "PROFILE_PIVOT_XY": drawing.PROFILE_PIVOT_XY,
        "PIVOT_SECTION_HALF_SPANS": drawing.PIVOT_SECTION_HALF_SPANS,
        "create_section_view": lambda *args, **kwargs: (args, kwargs),
    }
    selected = [
        assignments[name] for name in (
            "profile_section_pivot", "section"
        )
    ]
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(drawing.__file__), "exec"), namespace)
    args, kwargs = namespace["section"]
    assert projections == [(profile, (0.0, 0.0, 0.0))]
    assert args[1] is profile
    left = drawing.PROFILE_PIVOT_XY[0] - drawing.PIVOT_SECTION_HALF_SPANS[0]
    right = drawing.PROFILE_PIVOT_XY[0] + drawing.PIVOT_SECTION_HALF_SPANS[1]
    assert kwargs.pop("line_start") == pytest.approx((left, 0.126724))
    assert kwargs.pop("line_end") == pytest.approx((right, 0.126724))
    assert kwargs == {
        "view_xy": drawing.SECTION_CENTER, "section_label": "A",
        "scale": (2, 1), "label": "pivot bearing section",
    }


def test_profile_a_a_line_is_whole_and_its_letters_clear_c_c():
    """Rule 9: one connected line across the pivot end only.  Each A letter
    (5.9 mm wide, centred on its end) keeps the layout audit's 3.09 mm of air
    from its C neighbour; round 3 printed C's texts [55.8,61.7] and, on the
    west side, centred 12 mm right of the pivot.

    Offline envelope arithmetic only; the saved native drawing must still
    prove the section line, arrows and letters.
    """
    pivot_x = drawing.PROFILE_PIVOT_XY[0]
    left = pivot_x - drawing.PIVOT_SECTION_HALF_SPANS[0]
    right = pivot_x + drawing.PIVOT_SECTION_HALF_SPANS[1]
    half_letter, air = 0.00295, 0.00309
    c_east = (0.0558, 0.0617)
    c_west_left = pivot_x + 0.012 - half_letter
    c_west_right = pivot_x + 0.012 + half_letter
    assert c_east[0] - (left + half_letter) > air
    assert (right - half_letter) - c_west_right > air
    assert c_west_left > c_east[1]
    # Positive control: round 3's ends left 0.07 mm.
    assert c_east[0] - (pivot_x - 0.019 + half_letter) < air
    # Across the pivot end only, not across the profile (r13: 0.029..0.094).
    assert right - left < 0.094 - 0.029 - 0.015


def test_profile_radius_saved_envelopes_clear_a_a_and_c_c():
    """r13 circle centres/text offsets predict the new shelves and rays.

    Recompute each arrow from the circle-to-knee ray: moving the annotation
    does not preserve the saved arrow tip. Native trimmed-arc proof remains
    the farm attachment gate's job.
    """
    r10 = drawing.PROFILE_KEEP["CornerNER"]
    r8 = drawing.PROFILE_KEEP["CornerNWR"]
    assert r10 == pytest.approx((0.045, 0.1135))
    assert r8 == pytest.approx((0.137, 0.101))
    r10_box = (r10[0] - 0.0072358, r10[1] - 0.0027781,
               r10[0] + 0.0072357, r10[1] + 0.0007219)
    left = drawing.PROFILE_PIVOT_XY[0] - drawing.PIVOT_SECTION_HALF_SPANS[0]
    right = drawing.PROFILE_PIVOT_XY[0] + drawing.PIVOT_SECTION_HALF_SPANS[1]
    # R10's text stands under the A-A line (y 0.126724), clear of it.
    assert r10_box[3] < 0.126724 - 0.002
    # Positive control: at its old station its shelf lay on that line.
    assert abs((0.130 - 0.0027781) - 0.126724) < 0.001

    def ray(center, knee, radius):
        dx, dy = knee[0] - center[0], knee[1] - center[1]
        length = math.hypot(dx, dy)
        tip = (center[0] + radius * dx / length, center[1] + radius * dy / length)
        return (tip, knee), (dx, dy)

    r10_center = (0.0686409, 0.128224)
    r8_center = (0.0722816, 0.127224)
    r10_knee = (r10[0] + 0.0088233, r10[1] - 0.0027781)
    r8_knee = (r8[0] - 0.0075302, r8[1] - 0.0027781)
    r10_leader, (dx10, dy10) = ray(r10_center, r10_knee, 0.005)
    r8_leader, (dx8, dy8) = ray(r8_center, r8_knee, 0.004)
    assert dx10 < 0 and dy10 < 0  # NE radius must point down/left.
    assert dx8 > 0 and dy8 < 0  # NW radius must point down/right.
    # Positive controls: elevated shelves put rays on the wrong quadrants.
    assert 0.136 - 0.0027781 > r10_center[1]
    assert 0.142 - 0.0027781 > r8_center[1]
    # A-A looks south: each end's arrow rises from the connected line to its
    # letter (r13's sheet-up arrow envelope, about 1.5 mm wide).
    line_y = 0.126724
    foot, head = 2 * line_y - 0.127486, 2 * line_y - 0.108374
    aa_left = (left - 0.000762, foot, left + 0.000762, head)
    aa_right = (right - 0.000762, foot, right + 0.000762, head)
    assert not _boxes_overlap(aa_left, r10_box)
    cc_left = (0.058049, 0.131949, 0.059573, 0.143949)
    cc_right = (0.083049, 0.131949, 0.084573, 0.143949)
    for leader in (r10_leader, r8_leader):
        for box in (aa_left, aa_right, cc_left, cc_right):
            assert not _segment_hits_box(leader, box)
    # The 8.0 row extends right only to x104.5257 in the saved audit.
    eight_row = (0.065461, 0.1032219, 0.1045257, 0.1067219)
    assert not _segment_hits_box(r8_leader, eight_row)
    old_leader = ((0.07602, 0.1258014), (0.1274698, 0.1062219))
    old_aa_right = (0.0915657, 0.114724, 0.0983277, 0.127486)
    assert _segment_hits_box(old_leader, old_aa_right)


def test_pivot_callout_precision_write_is_the_declared_exception():
    from _paths import CAD_ROOT
    from machinist_exceptions import load_exceptions

    declared = {
        entry.id: entry
        for entry in load_exceptions(
            CAD_ROOT / "config", "dt_cone_swing_platform", "part"
        )
    }
    entry = declared["RV-01"]
    assert entry.kind == "accept"
    assert entry.reason.startswith(
        "Owner ruling 2026-11-08 (Pedro), #2144 item 1.2"
    )
    assert "#2144" in entry.reason
    # The reamer's size prints at three places (.251) and no band.
    assert drawing.PIVOT_CALLOUT_PLACES == 3
    assert f"{part.PIVOT_HOLE_DIA / 25.4:.3f}" == "0.251"
    assert (
        "hw-diam callout variable's places, written as "
        f"{drawing.PIVOT_CALLOUT_PLACES} " in entry.where
    )
    emitter = drawing._print_pivot_reamer_size
    assert emitter.__name__ in entry.where
    assert (
        "RV-01" in emitter.__doc__ and "dt-cone-swing-platform.yaml" in emitter.__doc__
    )


def test_drawing_side_callout_precision_is_the_declared_exception() -> None:
    # Codjiflo on #2106: a part-authored precision does not reach a Hole
    # Wizard callout (run 20261102T230110877Z), so this sheet writes its
    # callout places at drawing time, the declared exception RV-03.
    from machinist_exceptions import load_exceptions

    entry = {
        e.id: e
        for e in load_exceptions(_config.CONFIG_DIR, "dt_cone_swing_platform", "part")
    }["RV-03"]
    assert entry.kind == "accept"
    assert entry.reason.startswith(
        "Owner ruling 2026-11-08 (Pedro), #2144 item 1.2"
    )
    assert "#2144" in entry.reason and "20261102T230110877Z" in entry.reason
    assert "draw_dt_cone_swing_platform.build" in entry.where
    written = {
        **drawing.HOLDDOWN_CALLOUT_PRECISION,
        **drawing.POST_MOUNT_CALLOUT_PRECISION,
    }
    assert set(written.values()) == {3} and "written as 3" in entry.where
    assert all(name in entry.where for name in written)


_FEATURE_KINDS = {
    "underside": "face",
    "top_face": "face",
    "pivot_bore": "hole",
    "north_edge": "face",
    "south_edge": "face",
    "outline": "profile",
    "se_chamfer": "profile",
    "post_mount_west": "threaded_hole",
    "post_mount_east": "threaded_hole",
    "holddown": "hole",
    "tip_dowel": "hole",
    "lock_notch": "slot",
}


def _in(value_in: float) -> float:
    return value_in * 25.4


def _face_plane(normal: tuple[float, float, float], offset_mm: float):
    from _gtol_face import FaceGeometry

    point = tuple(value * offset_mm / 1000 for value in normal)
    return FaceGeometry(None, 4001, (*normal, *point), normal, ())


def _face_cylinder(dia_mm: float, x_mm: float, z_mm: float):
    from _gtol_face import FaceGeometry

    r = dia_mm / 2
    t = spec.PLATE_THICKNESS
    box = tuple(v / 1000 for v in (x_mm - r, 0.0, z_mm - r, x_mm + r, t, z_mm + r))
    return FaceGeometry(
        None, 4002, (x_mm / 1000, 0.0, z_mm / 1000, 0.0, 1.0, 0.0, r / 1000), None, box
    )


def _edge_plane(start: tuple[float, float], end: tuple[float, float], outward: float):
    dx, dz = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dz)
    nx, nz = dz / length * outward, -dx / length * outward
    return _face_plane((nx, 0.0, nz), nx * start[0] + nz * start[1])


def test_the_platform_is_a_feature_export_part_with_one_owner_per_face() -> None:
    import export_features

    assert "dt_cone_swing_platform" in export_features.SUPPORTED_PARTS
    manifest = export_features.requirement_manifest("dt_cone_swing_platform")
    kinds = {name: feature["kind"] for name, feature in manifest["features"].items()}
    assert kinds == _FEATURE_KINDS
    assert manifest["construction"] == "one_piece"
    selectors = export_features.feature_selectors("dt_cone_swing_platform")
    t = spec.PLATE_THICKNESS
    ne = (-geometry.HALF_WIDTH_N, geometry.NORTH_OVERHANG)
    nw = (geometry.WEST_HALF_N, geometry.NORTH_OVERHANG)
    sw = (geometry.WEST_HALF_S, geometry.PLATE_SOUTH_Z)
    se = (-geometry.EAST_HALF_S, geometry.PLATE_SOUTH_Z)
    corner = {label: (x, z, r) for label, x, z, r in geometry.PLATE_CORNERS}
    notch_n = (geometry.SLOT_TZ, 0.0, -geometry.SLOT_TX)
    notch_mid = notch_n[0] * geometry.SLOT_E_X + notch_n[2] * geometry.SLOT_E_Z
    west, east = checks.POST_MOUNT_WEST_XZ, checks.POST_MOUNT_EAST_XZ
    tap = spec.POST_MOUNT_TAP_DIA
    hx, hz = spec.HOLDDOWN_LOCAL_X, spec.HOLDDOWN_LOCAL_Z
    expected = {
        "underside": [_face_plane((0.0, -1.0, 0.0), 0.0)],
        "top_face": [_face_plane((0.0, 1.0, 0.0), t)],
        "pivot_bore": [_face_cylinder(drawing.PIVOT_HOLE_DIA, 0.0, 0.0)],
        "north_edge": [_face_plane((0.0, 0.0, 1.0), geometry.NORTH_OVERHANG)],
        "south_edge": [_face_plane((0.0, 0.0, -1.0), -geometry.PLATE_SOUTH_Z)],
        "outline": [
            _edge_plane(ne, se, 1.0),
            _edge_plane(nw, sw, -1.0),
            *(
                _face_cylinder(2 * corner[label][2], corner[label][0], corner[label][1])
                for label in ("NE", "NW", "SW")
            ),
        ],
        "se_chamfer": [
            _edge_plane(geometry.SE_CHAMFER_SOUTH_XZ, geometry.SE_CHAMFER_EAST_XZ, -1.0)
        ],
        "post_mount_west": [_face_cylinder(tap, *west)],
        "post_mount_east": [_face_cylinder(tap, *east)],
        "holddown": [
            _face_cylinder(spec.HOLDDOWN_CLEARANCE_DIA, hx, hz),
            _face_cylinder(spec.HOLDDOWN_CBORE_DIA, hx, hz),
            _face_plane((0.0, -1.0, 0.0), -spec.HOLDDOWN_CBORE_DEPTH),
        ],
        "tip_dowel": [
            _face_cylinder(spec.TIP_DOWEL_HOLE_DIA, spec.TIP_DOWEL_LOCAL_X, spec.TIP_DOWEL_LOCAL_Z)
        ],
        "lock_notch": [
            _face_cylinder(geometry.SLOT_W, geometry.SLOT_E_X, geometry.SLOT_E_Z),
            _face_plane(notch_n, notch_mid - geometry.SLOT_W / 2),
            _face_plane(tuple(-v for v in notch_n), -notch_mid - geometry.SLOT_W / 2),
        ],
    }
    assert set(expected) == set(_FEATURE_KINDS)
    for name, faces in expected.items():
        for face in faces:
            owners = [
                owner
                for owner, specs in selectors.items()
                if any(selector.matches(face) for selector in specs)
            ]
            assert owners == [name], name


def test_platform_feature_bands_are_the_printed_ones() -> None:
    import export_features

    features = export_features.requirement_manifest("dt_cone_swing_platform")["features"]
    assert features["underside"]["finish_ra"] == pytest.approx(MACHINED_UM)
    assert features["underside"]["finish_target"] == "SLIDING FACE"
    top = features["top_face"]
    assert top["finish_ra"] == pytest.approx(SEAT_UM)
    assert top["thickness_as_supplied"] == pytest.approx(_in(0.25))
    assert top["callout"] == "1/4 PLATE AS SUPPLIED"
    bore = features["pivot_bore"]
    # The .2510 reamer's ANALYSIS band; the bore prints no band.
    assert bore["dia"] == pytest.approx([_in(0.2510), _in(0.2515)])
    assert bore["process"] == "ream"
    assert bore["mate"] == "MHA-DT-VN-52"
    assert bore["acceptance"] == "MHA-DT-VN-52 SHOULDER ENTERS, SWINGS FREE"
    assert features["north_edge"]["station"] == pytest.approx([_in(0.27), _in(0.29)])
    assert features["north_edge"]["station_from"] == "pivot_bore"
    assert features["south_edge"]["length"] == pytest.approx([_in(9.53), _in(9.55)])
    assert features["south_edge"]["length_from"] == "north_edge"
    outline = features["outline"]
    for field, value in (
        ("north_east_x", 0.63),
        ("north_west_x", 0.31),
        ("south_east_x", 0.94),
        ("south_west_x", 1.46),
        ("ne_radius", 0.39),
        ("nw_radius", 0.31),
        ("sw_radius", 0.20),
    ):
        assert outline[field] == pytest.approx([_in(value - 0.01), _in(value + 0.01)]), field
    chamfer = features["se_chamfer"]
    assert chamfer["start_x"] == pytest.approx([_in(0.09), _in(0.11)])
    assert chamfer["rise"] == pytest.approx([_in(0.33), _in(0.35)])
    assert chamfer["rise_from"] == "south_edge"
    assert chamfer["run_ref"] == pytest.approx(_in(1.04))
    # Owner ruling 2026-12-08 ("(c) relief only when needed"): no relief in
    # the model, so note 1's relief rides on the pivot bore it stands round.
    assert "top_relief" not in features
    assert bore["top_relief_width"] == pytest.approx([_in(0.41), _in(0.43)])
    assert bore["top_relief_end_radius_nominal"] == pytest.approx(_in(0.21))
    assert bore["top_relief_open_to"] == "north_edge"
    assert bore["top_relief_fit_depth_max"] == pytest.approx(_in(0.005))
    assert "IF NOT: NO RELIEF; MHA-DT-00 SHIMS THE SHAKE." in bore["top_relief_fit"]
    for name, z_in in (("post_mount_west", 8.197), ("post_mount_east", 8.409)):
        taps = features[name]
        assert taps["thread"] == "1/4-20"
        assert taps["dia"] == pytest.approx([_in(0.201), _in(0.205)], abs=1e-3)
        assert taps["x_from_pivot"] == pytest.approx([_in(0.494), _in(0.504)], abs=1e-3)
        assert taps["z_from_pivot"] == pytest.approx(
            [_in(z_in - 0.005), _in(z_in + 0.005)], abs=2e-3
        )
        assert taps["engagement_note"] == spec.POST_MOUNT_ENGAGEMENT_NOTE
    hold = features["holddown"]
    assert hold["dia"] == pytest.approx([_in(0.120), _in(0.124)], abs=1e-3)
    assert hold["process"] == "drill"
    # The wizard pocket at the .XX grade (rule 3; owner ruling 2026-11-25,
    # Ø.210).
    assert hold["cbore_dia"] == pytest.approx([_in(0.200), _in(0.220)], abs=1e-3)
    assert hold["cbore_depth"] == pytest.approx([_in(0.128), _in(0.148)], abs=1e-3)
    assert hold["cbore_depth_from"] == "underside"
    # .04 at the title block's .XX (machinist review r1, 20261124T125542720Z).
    assert hold["x_from_pivot"] == pytest.approx([_in(0.03), _in(0.05)], abs=1e-3)
    station = -spec.HOLDDOWN_LOCAL_Z
    assert hold["z_from_pivot"] == pytest.approx([station - _in(0.005), station + _in(0.005)])
    dowel = features["tip_dowel"]
    assert dowel["dia"] == pytest.approx([_in(0.0635), _in(0.0675)])
    assert dowel["drill"] == "#52" and dowel["mate"] == "MHA-DT-VN-69"
    assert dowel["x_from_holddown"] == pytest.approx([_in(0.224), _in(0.232)], abs=1e-3)
    assert dowel["x_from_holddown_from"] == "holddown"
    assert dowel["made_at"] == "assembly" and dowel["process"] == "drill"
    notch = features["lock_notch"]
    assert notch["width"] == pytest.approx([_in(0.30), _in(0.32)])
    assert notch["seat_x"] == pytest.approx([_in(1.29), _in(1.31)])
    assert notch["seat_z"] == pytest.approx([_in(8.83), _in(8.85)])
    assert notch["seat_z_from"] == "pivot_bore"

"""MHA-FR-02's cutter-corner limits (delegated ruling (Main) 2026-12-05,
#3891 Q68 a; precedent Q19b, owner ruling 2026-12-02; #2144): each
callout's words, the joint J2 corners' stand-offs, that each leader lands
on a corner of its own kind, and that the callouts read clear of the sheet."""

from __future__ import annotations

import math

import pytest

import build_fr_top_frame as part
import draw_fr_top_frame as drawing
import fr_top_frame_corners as corners
from _layout_geometry import Box, Segment, point_segment_distance
from _weld_notes import WELD_NOTES

IN = 25.4
GLYPH = 0.0027  # sheet m a printed glyph (farm runs, KEEPER_RELIEF_NOTE_XY)
ROW = 0.00556  # sheet m a row
TITLE_BLOCK = (0.216, 0.0, 0.4318, 0.066)


def test_each_kind_prints_the_cutters_radius_and_the_reason_prints_once() -> None:
    assert corners.LAND_END_CALLOUT == "4X R.25 MAX UNDER FLANGE"
    assert corners.POCKET_END_CALLOUT == "4X R.25 MAX UNDER FLANGE"
    assert corners.SLOT_WALL_CALLOUT == "4X R.25 MAX UNDER FLANGE"
    assert corners.PAD_END_CALLOUT == "4X R.25 MAX"
    assert corners.HUB_GUSSET_CALLOUT == "4X R.25 MAX"
    assert corners.GUSSET_ROOT_CALLOUT == "4X R.19 MAX"
    assert corners.TONGUE_ROOT_CALLOUT == "4X R.19 MAX"
    # The owner's words stand once, as the note after the weld notes, and
    # on no callout (rule 7: a reason repeated on several callouts).
    assert corners.CORNER_NOTE.startswith(f"{len(WELD_NOTES.splitlines()) + 1}. NOTHING SEATS IN")
    callouts = [value for name, value in vars(corners).items() if name.endswith("_CALLOUT")]
    assert len(callouts) == 7
    assert not any("SEATS" in text for text in callouts)
    # The cutters: the 1/2 in end mill's R.25 and the 3/8 in end mill's
    # R.1875, printed at two places, never under the cutter's own radius.
    assert corners.END_MILL_HALF_R / IN == pytest.approx(0.25)
    assert corners.END_MILL_3_8_R / IN >= 0.1875


def _mate_bites(radius: float, chamfer: float, side_air: float, standoff: float) -> bool:
    """Whether the chamfered mate, ``standoff`` off the approached face,
    overlaps the fillet anywhere: its side face, chamfer and end face sampled
    against the arc (corner at the origin, the slid-along face x = 0)."""
    def inside(x: float, y: float) -> bool:
        return x < radius and y < radius and math.hypot(x - radius, y - radius) > radius + 1e-9

    steps = 4000
    side = ((side_air, standoff + chamfer + radius * k / steps) for k in range(steps + 1))
    edge = ((side_air + chamfer * k / steps, standoff + chamfer * (1 - k / steps)) for k in range(steps + 1))
    end = ((side_air + chamfer + radius * k / steps, standoff) for k in range(steps + 1))
    return any(inside(x, y) for x, y in (*side, *edge, *end))


@pytest.mark.parametrize(
    ("radius", "chamfer", "side_air", "standoff_in"),
    (
        # The printed limits with the tongue against one wall (the checks):
        # the chamfer's end on the wall meets the arc.
        (0.25, 0.20, 0.0, 0.0500),
        (0.19, 0.17, 0.0, 0.0200),
        # The slot's nominal .010 a side: the end on the mate's end face.
        (0.25, 0.20, 0.010, 0.0032),
        (0.19, 0.17, 0.010, 0.0003),
        # A chamfer that reaches the tangent point clears outright.
        (0.25, 0.25, 0.0, 0.0),
        (0.19, 0.18, 0.010, 0.0),
    ),
)
def test_a_fillet_holds_a_chamfered_mate_off_by_the_arc_it_meets(
    radius: float, chamfer: float, side_air: float, standoff_in: float
) -> None:
    standoff = corners.corner_standoff(radius * IN, chamfer * IN, side_air * IN) / IN
    assert standoff == pytest.approx(standoff_in, abs=0.00006)
    # At its stand-off the mate clears the fillet; any closer it bites.
    assert not _mate_bites(radius, chamfer, side_air, standoff + 1e-6)
    if standoff:
        assert _mate_bites(radius, chamfer, side_air, standoff - 2e-4)


def test_joint_j2_corners_stand_off_inside_what_takes_them() -> None:
    assert corners.TONGUE_TOP_STANDOFF / IN == pytest.approx(0.0500, abs=0.0001)
    assert corners.TONGUE_TOP_STANDOFF < corners.TOP_FACING_ALLOWANCE
    assert corners.GUSSET_FOOT_STANDOFF / IN == pytest.approx(0.0200, abs=0.0001)
    assert corners.GUSSET_FOOT_STANDOFF < corners.FITUP_BAND
    assert corners.FITUP_BAND == pytest.approx(part.AS_WELDED_BAND)


@pytest.mark.parametrize(
    ("kind", "point", "axis", "angle"),
    (
        # Under a flange: the flange over the corner, the land / pad /
        # crossbar end beside it, air past it (along the cutter's axis).
        ("land end", (part.LAND_X1, part.FLANGE_BOT_Y, part.INNER_Z + 3.0), (0, 0, 1), 270.0),
        (
            "pocket end",
            ((part.BAR_WEB_X1 + part.BAR_X1) / 2.0, part.FLANGE_BOT_Y, part.BAR_POCKET_Z),
            (1, 0, 0),
            270.0,
        ),
        (
            "pad end",
            (-(part.WEB_OUT_X + part.OUTER_X) / 2.0, part.FLANGE_BOT_Y,
             part.GOOSENECK_Z - part.HUB_RIB_W / 2.0),
            (1, 0, 0),
            270.0,
        ),
        # A 45 degree gusset off the bar's side: 135 degrees of air.
        ("gusset root", (part.BAR_X1, 0.0, part.INNER_Z - part.GUSSET), (0, 1, 0), 225.0),
    ),
)
def test_each_leader_kind_names_a_real_inside_corner(kind, point, axis, angle) -> None:
    assert part._interior_angle(point, axis) == pytest.approx(angle, abs=5.0), kind


def test_hub_gusset_side_meets_the_barrel_where_its_leader_lands() -> None:
    x, _, z = drawing.HUB_GUSSET_CORNER_MODEL
    y = -part.HALF_H - 1.0
    assert math.hypot(x - part.GOOSENECK_X, z - part.GOOSENECK_Z) == pytest.approx(
        part.HUB_BOSS_DIA / 2.0
    )
    assert part._solid_occupies(x - 0.3, y, z - 0.3)  # the gusset
    assert not part._solid_occupies(x + 0.3, y, z - 0.3)  # air past its side
    assert part._interior_angle((x, y, z), (0, 1, 0)) > 200.0


def _rows(text: str) -> list[str]:
    return text.splitlines()


def _box(text_xy, text):
    x, y = text_xy
    rows = _rows(text)
    return Box(x, y - len(rows) * ROW, x + max(map(len, rows)) * GLYPH, y)


def _junction_xy(point):
    """Sheet m of a model point in DETAIL N (from below, model +X right,
    rear +Z up, 1:1)."""
    s = drawing.JUNCTION_DETAIL_SCALE[0] / drawing.JUNCTION_DETAIL_SCALE[1] / 1000.0
    cx, cy = drawing.JUNCTION_DETAIL_CENTER
    mx, _, mz = drawing.JUNCTION_DETAIL_MODEL
    return (cx + (point[0] - mx) * s, cy + (point[2] - mz) * s)


def test_detail_n_callouts_read_in_one_column_clear_of_each_other_and_the_sheet() -> None:
    ink = drawing.INK_CLEARANCE
    frame = drawing.SHEET_FRAME
    s = drawing.JUNCTION_DETAIL_SCALE[0] / drawing.JUNCTION_DETAIL_SCALE[1] / 1000.0
    cx, cy = drawing.JUNCTION_DETAIL_CENTER
    fence = drawing.JUNCTION_DETAIL_FENCE * s
    # The fence clears the item balloons (5 mm round), the weld note's rows
    # and the title block, with the caption's two rows (about 24 mm) under it.
    for _, _, (bx, by) in drawing.WELDMENT_BALLOONS:
        assert math.dist((bx, by), (cx, cy)) - 0.005 - fence >= ink
    printed = f"{WELD_NOTES}\n{corners.CORNER_NOTE}"
    note_bottom = drawing.WELD_NOTE_XY[1] - len(printed.splitlines()) * ROW
    assert note_bottom - (cy + fence) >= 0.010
    assert (cy - fence) - 0.024 >= TITLE_BLOCK[3] + ink
    kinds = [kind for kind, *_ in drawing.JUNCTION_CORNER_NOTES]
    assert kinds == ["slot wall", "land end", "tongue root", "gusset root", "pocket end"]
    boxes, leaders = [], []
    for kind, text, point, text_xy in drawing.JUNCTION_CORNER_NOTES:
        tip = _junction_xy(point)
        # Every tip inside the fence, on the junction's west (+X) side.
        assert math.dist(tip, (cx, cy)) <= fence - ink, kind
        assert point[0] >= part.BAR_WEB_X1, kind
        box = _box(text_xy, text)
        # Right of the fence, inside the border, under the weld note.
        assert box.xmin - (cx + fence) >= ink, kind
        assert box.xmax <= frame[2] - ink, kind
        assert box.ymax <= note_bottom - ink, kind
        assert box.ymin >= TITLE_BLOCK[3] + ink, kind
        leaders.append(Segment(box.xmin, box.ymax - ROW / 2.0, *tip))
        boxes.append(box)
    for index, box in enumerate(boxes):
        for other in boxes[index + 1:]:
            assert box.ymin - other.ymax >= ink
    def height(seg: Segment, x: float) -> float:
        return seg.y0 + (x - seg.x0) / (seg.x1 - seg.x0) * (seg.y1 - seg.y0)

    for index, leader in enumerate(leaders):
        for other in leaders[index + 1:]:
            # Each tip stands clear of the other leader, and the lower
            # callout's leader runs below the upper's over their common run.
            assert point_segment_distance((leader.x1, leader.y1), other) >= ink
            assert point_segment_distance((other.x1, other.y1), leader) >= ink
            for x in (max(leader.x1, other.x1), leader.x0):
                assert height(leader, x) - height(other, x) >= ink, (kinds[index], x)


def test_detail_n_redraws_the_rear_seam_and_its_tongue() -> None:
    seam = drawing._j2_seam(1.0)
    assert seam[2][1] - seam[1][1] == pytest.approx(drawing.CROSSBAR_TONGUE)
    assert {seam[1][0], seam[3][0]} == {part.BAR_X0, part.BAR_X1}
    tongue_root = next(p for k, _, p, _ in drawing.JUNCTION_CORNER_NOTES if k == "tongue root")
    slot_wall = next(p for k, _, p, _ in drawing.JUNCTION_CORNER_NOTES if k == "slot wall")
    assert (tongue_root[0], tongue_root[2]) in seam
    assert slot_wall[0] == part.BAR_X1
    assert part.INNER_Z < slot_wall[2] < part.INNER_Z + drawing.CROSSBAR_TONGUE


def test_hub_gusset_callout_reads_outside_detail_j_over_note_c() -> None:
    ink = drawing.INK_CLEARANCE
    frame = drawing.SHEET_FRAME
    s = drawing.HUB_DETAIL_SCALE[0] / drawing.HUB_DETAIL_SCALE[1] / 1000.0
    cx, cy = drawing.HUB_DETAIL_CENTER
    radius = 0.076  # the printed fence (test_pad_width_on_detail_j...)
    box = _box(drawing.HUB_GUSSET_CORNER_NOTE_XY, corners.HUB_GUSSET_CALLOUT)
    nx = min(max(cx, box.xmin), box.xmax)
    ny = min(max(cy, box.ymin), box.ymax)
    assert math.dist((nx, ny), (cx, cy)) - radius >= ink
    assert box.xmax <= frame[2] - ink
    assert box.ymin - (drawing.UNDERSIDE_FACING_NOTE_XY[1] + 0.0014) >= ink
    x, _, z = drawing.HUB_GUSSET_CORNER_MODEL
    tip = (cx + (x - part.GOOSENECK_X) * s, cy + (z - part.GOOSENECK_Z) * s)
    # The leader passes under the pad's lower face and its witness.
    pad_low = cy - part.HUB_RIB_W / 2.0 * s
    leader = Segment(box.xmin, box.ymax - ROW / 2.0, *tip)
    assert max(leader.y0, leader.y1) < pad_low


def test_pad_end_callout_drops_from_over_view_g_to_the_far_corner() -> None:
    # Sheet m measured on farm run 20261206T072441969Z's sheet 5: the boss
    # width's rows end at x .165 (top .138), their leader runs (.1467, .1153)
    # to (.1644, .1266); the tap callout's rows start at x .201, top .1366,
    # its leader runs (.1994, .1250) down at 0.553 to the tap's centre
    # (.1465, .0959); the boss width's right extension line stands at x
    # .1511; the flange's underside, the pad corners' height, at y .1009.
    ink = drawing.INK_CLEARANCE
    s = drawing.HUB_LEFT_SCALE[0] / drawing.HUB_LEFT_SCALE[1] / 1000.0
    cx = drawing.HUB_LEFT_CENTER[0]
    tip = (cx + drawing.PAD_END_CORNER_MODEL[2] * s, 0.1009)
    assert drawing.PAD_END_CORNER_MODEL[2] > part.GOOSENECK_Z  # the far corner
    box = _box(drawing.PAD_END_CORNER_NOTE_XY, corners.PAD_END_CALLOUT)
    assert box.xmin - 0.165 >= ink
    assert box.ymin - 0.138 >= ink
    start = (box.xmin, box.ymax - ROW / 2.0)

    def x_at(y: float) -> float:
        return tip[0] + (y - tip[1]) * (start[0] - tip[0]) / (start[1] - tip[1])

    def tap_y(x: float) -> float:
        return 0.0959 + (x - 0.1465) * 0.553

    # Right of the boss width's extension line, its rows' underline and its
    # leader's end; over the tap's leader all the way down.
    assert tip[0] - 0.1511 >= ink
    assert x_at(0.1266) - 0.1644 >= ink
    assert tip[1] > tap_y(tip[0])
    assert (start[1] - tip[1]) / (start[0] - tip[0]) > 0.553
    # The .72's rail-top extension line starts right of where the leader
    # crosses the rail top.
    rail_top_x = cx + drawing.VIEW_G_RAIL_TOP_Z * s
    assert rail_top_x - x_at(0.1050) >= ink

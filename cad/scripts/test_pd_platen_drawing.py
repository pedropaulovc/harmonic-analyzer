"""Offline contract checks for the platen manufacturing drawing (MHA-PD-02)."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

import _config
import build_pd_platen as build
import draw_pd_platen as draw
import pd_platen_callouts as callouts
import pd_platen_spec as spec
from _external_thread_limits import THREAD_MAJOR_MIN_2A_MM
from _hole_spec import THREAD_MAJOR_MM, blind_cut_dia_mm
from _holes import SharedCoordinate
from _printed_tolerance import (
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_deviations,
)
from machinist_exceptions import load_exceptions
from sh_vn_brass_fillister_screw_spec import HEAD_DIA as FILLISTER_HEAD_DIA
from sh_vn_brass_fillister_screw_spec import HEAD_H as FILLISTER_HEAD_H
from sh_vn_brass_fillister_screw_spec import THREAD as FILLISTER_THREAD

CONFIG_ROOT = Path(__file__).resolve().parents[1] / "config"
# ASME B landscape field and title block (sheet metres).
BORDER = (0.0127, 0.0127, 0.4191, 0.2667)
TITLE_BLOCK = (0.216, 0.0127, 0.4191, 0.066)
# Half extent of one printed dimension value (about 2.5 mm a character).
TEXT_HALF_H = 0.002


def _limits(nominal: float, places: int) -> tuple[float, float]:
    """The least and greatest part the inch sheet accepts for a model value."""
    lower, upper = printed_deviations(nominal, places, unit=spec.UNIT)
    return nominal + lower, nominal + upper


def _inside(xy, box) -> bool:
    return box[0] <= xy[0] <= box[2] and box[1] <= xy[1] <= box[3]


def _view_boxes() -> dict[str, tuple[float, float, float, float]]:
    w, h = spec.PLATE_WIDTH * draw._S / 2.0, spec.PLATE_HEIGHT * draw._S / 2.0
    depth = spec.PLATE_THICKNESS * draw._RIGHT_S / 2.0
    right_h = spec.PLATE_HEIGHT * draw._RIGHT_S / 2.0
    return {
        "front": (
            draw.FRONT_CENTER[0] - w,
            draw.FRONT_CENTER[1] - h,
            draw.FRONT_CENTER[0] + w,
            draw.FRONT_CENTER[1] + h,
        ),
        "right": (
            draw.RIGHT_CENTER[0] - depth,
            draw.RIGHT_CENTER[1] - right_h,
            draw.RIGHT_CENTER[0] + depth,
            draw.RIGHT_CENTER[1] + right_h,
        ),
        "section A-A": (
            draw.SECTION_CENTER[0] - spec.PLATE_THICKNESS * draw._SECTION_S / 2.0,
            draw.SECTION_CENTER[1] - draw.SECTION_CROP_HALF * draw._SECTION_S,
            draw.SECTION_CENTER[0] + spec.PLATE_THICKNESS * draw._SECTION_S / 2.0,
            draw.SECTION_CENTER[1] + draw.SECTION_CROP_HALF * draw._SECTION_S,
        ),
    }


def test_printed_guide_and_screw_numbers_resolve_to_the_registered_parts() -> None:
    registered = {row["number"] for row in _config.parts().values()}
    printed = set(
        re.findall(r"\bMHA-[A-Z0-9]+(?:-[A-Z0-9]+)+\b", draw.GUIDE_CBORE_SUFFIX)
    )
    assert printed <= registered, printed - registered
    assert _config.parts("sh-vn-brass-fillister-screw")["number"] in printed
    # The guide holes' mate stands once, in the hole table's MATE column, not
    # on the callout too (rule 7: once; R.040 seat audit review).
    assert _config.parts("pd-platen-guide")["number"] not in printed
    assert set(draw.HOLE_TABLE_MATES[xy] for xy in spec.GUIDE_HOLE_XY) == {
        _config.parts("pd-platen-guide")["number"]
    }


def test_no_socket_boss_feature_or_dimension_remains():
    # #2411: the back face is one flat skim. The builder extrudes the plate
    # once and adds no offset boss or root round; nothing boss-shaped is
    # marked, printed or prefixed, and VIEW B spans the plate alone.
    assert draw._DEPTH_SPAN == spec.PLATE_THICKNESS


def test_socket_engagement_shortfall_is_stated_floored_and_accepted():
    # Rule 18: the clip screw's tip stands out of the back face, so the full
    # thread is the thinnest printed plate less both tap mouths' title-block
    # breaks; it falls under 1.5D (no band is tightened to rescue it, rule 4).
    thinnest = _limits(spec.PLATE_THICKNESS, spec.DRAWING_PRECISION_BY_NAME["Depth"])[0]
    major = THREAD_MAJOR_MM[spec.SOCKET_SPEC.size]
    assert spec.PLATE_THICKNESS_MIN == pytest.approx(thinnest)
    title_block = max(
        edge_break_radius_mm(unit=spec.UNIT), edge_break_chamfer_mm(unit=spec.UNIT)
    )
    engaged = thinnest - 2.0 * title_block
    assert spec.SOCKET_THREAD_ENGAGEMENT_MIN == pytest.approx(engaged)
    assert spec.SOCKET_ENGAGEMENT_MIN_D == pytest.approx(engaged / major)
    assert engaged < 1.5 * major
    # It stays above the owner-accepted fleet floor (fr-nameplate RV-03).
    assert engaged / major >= spec.ENGAGEMENT_ACCEPTED_FLOOR_D
    # Rule 20: the socket callout states it, between the mate and the tap,
    # never overstating the worst case.
    lines = draw.SOCKET_CALLOUT_PROCESS.split("\n")
    assert lines[0].startswith("PATTERN MATCHES ") and lines[-1] == "TAP"
    assert callouts.SOCKET_ENGAGEMENT_LINE in lines
    (printed,) = re.findall(r"(\d+\.\d+)D MIN", callouts.SOCKET_ENGAGEMENT_LINE)
    assert engaged / major - 0.01 < float(printed) <= engaged / major
    # pd-platen RV-03 accepts the shortfall as minor, citing that line.
    rows = {row.id: row for row in load_exceptions(CONFIG_ROOT, "pd_platen", "part")}
    assert rows["RV-03"].kind == "minor"
    assert callouts.SOCKET_ENGAGEMENT_LINE in rows["RV-03"].where
    assert "PATTERN MATCHES" in rows["RV-01"].where


def test_counterbore_floor_holds_the_user_accepted_worst_case():
    # User ruling 2026-10-14 (pd-platen RV-02): the thin floor is accepted at
    # its 0.67 worst case and printed as a reference; nothing may thin it. The
    # deepest counterbore is the depth's own printed band (owner ruling
    # 2026-11-25, #3619), not the three places' row.
    depth_places = spec.DRAWING_PRECISION_BY_NAME["Depth"]
    worst = (
        _limits(spec.PLATE_THICKNESS, depth_places)[0]
        - (spec.CBORE_DEPTH + spec.CBORE_DEPTH_BAND[0])
    )
    assert worst == pytest.approx(spec.CBORE_FLOOR_MIN)
    assert worst == pytest.approx(0.027 * 25.4)
    assert worst >= 0.67
    assert "\n.027 MIN WORST CASE" in spec.CBORE_FLOOR_CALLOUT
    assert spec.CBORE_FLOOR == pytest.approx(spec.PLATE_THICKNESS - spec.CBORE_DEPTH)
    # The reference line crosses the floor's annulus, clear of the through hole
    # and inside the counterbore, so it measures metal.
    offset = spec.CBORE_SECTION_HOLE_Y - spec.CBORE_FLOOR_REFERENCE_Y
    assert spec.GUIDE_HOLE_DIA / 2.0 < offset < spec.CBORE_DIA / 2.0
    assert (spec.CBORE_SECTION_X, spec.CBORE_SECTION_HOLE_Y) in spec.GUIDE_HOLE_XY
    # Section A-A draws the counterbore (r4: not hidden lines in the right
    # view), and its partial cut spans the whole counterbore.
    assert draw.SECTION_SPAN > spec.CBORE_DIA / 2.0
    assert {point[:2] for point in draw.SECTION_LINE_MODEL_MM} == {
        (spec.CBORE_SECTION_X, spec.CBORE_SECTION_HOLE_Y - draw.SECTION_SPAN),
        (spec.CBORE_SECTION_X, spec.CBORE_SECTION_HOLE_Y + draw.SECTION_SPAN),
    }
    # Its crop keeps the whole counterbore inside the cut (v47: the uncropped
    # cut's ends printed as plate edges); a break line stands on each cropped
    # end, across both faces.
    assert spec.CBORE_DIA / 2.0 < draw.SECTION_CROP_HALF < draw.SECTION_SPAN
    ends = (
        spec.CBORE_SECTION_HOLE_Y - draw.SECTION_CROP_HALF,
        spec.CBORE_SECTION_HOLE_Y + draw.SECTION_CROP_HALF,
    )
    assert sorted({point[1] for point in draw.SECTION_CROP_MODEL_MM}) == list(ends)
    for end_y, polyline in zip(ends, draw.SECTION_BREAKS):
        zs = [point[2] for point in polyline]
        assert min(zs) < 0.0 and max(zs) > spec.PLATE_THICKNESS
        assert min(zs) > min(p[2] for p in draw.SECTION_CROP_MODEL_MM)
        assert max(zs) < max(p[2] for p in draw.SECTION_CROP_MODEL_MM)
        assert {polyline[0][1], polyline[-1][1]} == {end_y}
        # The Z stays clear of the floor's extension line at z = CBORE_DEPTH.
        zig = [z for (_, y, z) in polyline if y != end_y]
        assert max(zig) < spec.CBORE_DEPTH - 0.2
    # The value hangs below the cropped cut, wholly left of both extension
    # lines (r5: centred on them, they struck its text).
    _, text_y, text_z = draw.SECTION_TEXT_MODEL_MM[draw.REFERENCE_DIMENSION]
    assert text_y < ends[0]
    text_right = (
        draw.SECTION_CENTER[0]
        + (text_z - spec.PLATE_THICKNESS / 2.0) * draw._SECTION_S
        + draw._SECTION_TEXT_HALF_WIDTH
    )
    assert text_right == pytest.approx(draw.SECTION_TEXT_RIGHT)
    near_extension = (
        draw.SECTION_CENTER[0]
        + (spec.CBORE_DEPTH - spec.PLATE_THICKNESS / 2.0) * draw._SECTION_S
    )
    assert near_extension - text_right >= 0.002


def _placed_coordinates(points, placement, drives):
    """Each point's (x, y) as the printed drives and shared relations give it."""
    resolved: list[list[float]] = []
    for point, axes in zip(points, placement):
        coordinate = []
        for axis, dim in enumerate(axes):
            if isinstance(dim, SharedCoordinate):
                assert dim.point < len(resolved)
                coordinate.append(resolved[dim.point][axis])
            else:
                coordinate.append(drives[dim[1].strip('"')])
        assert coordinate == pytest.approx(list(point), abs=1e-9)
        resolved.append(coordinate)
    return resolved


def test_printed_stations_place_every_hole():
    xs = sorted({x for x, _ in spec.SOCKET_XY})
    ys = sorted({y for _, y in spec.SOCKET_XY})
    drives = {
        **{f"SocketX{i}": v for i, v in enumerate(xs, start=1)},
        **{f"SocketY{i}": v for i, v in enumerate(ys, start=1)},
        **{f"GuideX{i}": v for i, v in enumerate(spec.GUIDE_HOLE_X, start=1)},
        **{f"GuideY{i}": v for i, v in enumerate(spec.GUIDE_HOLE_Y, start=1)},
    }
    sockets = _placed_coordinates(build.SOCKET_ORDER, build.SOCKET_PLACEMENT, drives)
    _placed_coordinates(spec.GUIDE_HOLE_XY, build.GUIDE_PLACEMENT, drives)
    assert sorted(map(tuple, sockets)) == sorted(spec.SOCKET_XY)


def test_shallowest_printed_counterbore_still_sinks_the_head():
    # Owner ruling 2026-11-25 (#3619): "b: depth .115 ±.005, HOLDS HEAD BELOW
    # FACE". The depth prints that band; at the wizard pocket's ±.01 (rule 3)
    # the .107 head would stand .002 proud.
    inch = 25.4
    assert spec.CBORE_DEPTH == pytest.approx(0.115 * inch)
    assert spec.CBORE_DEPTH_BAND == pytest.approx((0.005 * inch, -0.005 * inch))
    shallowest = spec.CBORE_DEPTH + spec.CBORE_DEPTH_BAND[1]
    assert shallowest - FILLISTER_HEAD_H == pytest.approx(spec.HEAD_RECESS_MIN)
    assert spec.HEAD_RECESS_MIN == pytest.approx(0.003 * inch)
    assert draw.GUIDE_CBORE_SUFFIX.splitlines()[-1] == draw.GUIDE_CBORE_FUNCTION
    assert draw.GUIDE_CBORE_FUNCTION == "HOLDS HEAD BELOW FACE"
    # The Ø prints no band of its own: the wizard pocket's ±.01. The head
    # clears its smallest Ø with the shank anywhere in the largest drilled hole.
    assert spec.CBORE_DIA_BAND == pytest.approx((0.01 * inch, -0.01 * inch))
    narrowest = _limits(spec.CBORE_DIA, spec.GUIDE_CALLOUT_PRECISION["hw-cbdia"])[0]
    assert narrowest == pytest.approx(0.25 * inch)
    # The shank at its class 2A minimum major (#4-40, .1061; owner ruling
    # 2026-11-29, counterbore floors with the head pushed to the wall).
    float_max = (
        spec.GUIDE_HOLE_DIA + 0.004 * inch - THREAD_MAJOR_MIN_2A_MM[FILLISTER_THREAD]
    ) / 2.0
    assert THREAD_MAJOR_MIN_2A_MM[FILLISTER_THREAD] == pytest.approx(0.1061 * inch)
    assert spec.HEAD_RADIAL_CLEARANCE_MIN == pytest.approx(
        (narrowest - FILLISTER_HEAD_DIA) / 2.0 - float_max
    )
    assert spec.HEAD_RADIAL_CLEARANCE_MIN == pytest.approx(0.01254 * inch, abs=0.00001 * inch)


def test_guide_screw_heads_seat_flat_clear_of_the_floor_corners():
    # Owner audit 2026-11-29 (inside-corner seats): the stock MHA-SH-VN-51
    # head has no catalogue edge break, so it seats flat only when the
    # counterbore's floor corner ends short of its rim with the shank pushed
    # its full float toward the narrowest pocket's wall (edge break 0 + gap
    # >= R). The title block's R.040 would lift it .008, .005 proud of the paper.
    inch = 25.4
    assert spec.CBORE_CORNER_R_MAX == pytest.approx(0.010 * inch)
    assert spec.HEAD_RADIAL_CLEARANCE_MIN - spec.CBORE_CORNER_R_MAX == pytest.approx(
        0.00254 * inch, abs=0.00001 * inch
    )
    # A flat floor stays between the loose hole's mouth break and the corner.
    assert spec.CBORE_FLOOR_LAND_MIN == pytest.approx(
        (0.125 - 0.010 - (0.148 / 2.0 + 0.010)) * inch, abs=0.0001 * inch
    )
    # The callout prints the limit on its own line under the counterbore's,
    # above the function the depth band and the corner hold.
    assert draw.GUIDE_CBORE_SUFFIX.splitlines() == [
        f"FAR SIDE FOR {draw.GUIDE_SCREW_NUMBER}",
        "FLOOR CORNERS R.010 MAX",
        draw.GUIDE_CBORE_FUNCTION,
    ]


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def test_views_and_annotations_stay_in_the_field():
    boxes = _view_boxes()
    names = list(boxes)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            box_a, box_b = boxes[a], boxes[b]
            assert (
                box_a[2] < box_b[0]
                or box_b[2] < box_a[0]
                or (box_a[3] < box_b[1] or box_b[3] < box_a[1])
            ), (a, b)
    for box in boxes.values():
        assert _inside(box[:2], BORDER) and _inside(box[2:], BORDER)
        assert box[1] > TITLE_BLOCK[3] or box[2] < TITLE_BLOCK[0]
    points = [
        *draw.FRONT_KEEP.values(),
        *draw.RIGHT_KEEP.values(),
        draw.ISO_CENTER,
        draw.ISO_NOTE_XY,
        draw.RIGHT_CAPTION_XY,
        draw.VIEW_ARROW_TEXT_XY,
        draw.GUIDE_CALLOUT_XY,
        draw.SOCKET_CALLOUT_XY,
        draw.SECTION_CAPTION_XY,
        # The floor value's text, both ends, below the cut.
        *(
            (
                x,
                draw.SECTION_CENTER[1]
                + (
                    draw.SECTION_TEXT_MODEL_MM[draw.REFERENCE_DIMENSION][1]
                    - spec.CBORE_SECTION_HOLE_Y
                )
                * draw._SECTION_S,
            )
            for x in (
                draw.SECTION_TEXT_RIGHT - 2.0 * draw._SECTION_TEXT_HALF_WIDTH,
                draw.SECTION_TEXT_RIGHT,
            )
        ),
    ]
    for xy in points:
        assert _inside(xy, BORDER), xy
        assert not _inside(xy, TITLE_BLOCK), xy
    # The hole table stands inside the border, right of VIEW B and above the
    # title block, clear of every view and every placed text point, under the
    # thickness's two-row function text over VIEW B (centred on its point).
    table = draw.HOLE_TABLE_BOX
    gap = 0.002
    assert table[0] >= BORDER[0] + gap and table[1] >= BORDER[1] + gap
    assert table[2] <= BORDER[2] - gap and table[3] <= BORDER[3] - gap
    assert table[1] >= TITLE_BLOCK[3] + gap or table[2] <= TITLE_BLOCK[0] - gap
    for name, box in boxes.items():
        assert not _overlap(table, box), name
    for xy in points:
        assert not _inside(xy, table), xy
    assert table[0] > boxes["right"][2] + 0.010
    assert table[3] < draw.RIGHT_KEEP["Depth"][1] - 0.008
    # VIEW B's caption ("SCALE 1:1", ~23 mm from its top-left point) and the
    # table keep more than the clear gap between them.
    assert draw.RIGHT_CAPTION_XY[0] + 0.023 + gap < table[0]


def test_hole_table_plans_its_natural_rows_with_margin():
    # Rows print at their natural ~11 mm (round 2 read 15 rows back at
    # 0.1644 m; a forced 6 mm never took), so the planned box is 15 x 11 mm and
    # still stands at least 5 mm over the title block's clearance line.
    assert draw.HOLE_TABLE_ROW_PITCH >= 0.011
    assert draw.HOLE_TABLE_BOX[3] - draw.HOLE_TABLE_BOX[1] == pytest.approx(
        draw.HOLE_TABLE_ROWS * draw.HOLE_TABLE_ROW_PITCH
    )
    assert draw.HOLE_TABLE_ROWS * 0.01096 < draw.HOLE_TABLE_BOX[3] - draw.HOLE_TABLE_BOX[1]
    assert draw.HOLE_TABLE_BOX[1] - (TITLE_BLOCK[3] + 0.002) >= 0.005
    assert draw.HOLE_TABLE_BOX[2] - draw.HOLE_TABLE_BOX[0] == pytest.approx(
        sum(draw.HOLE_TABLE_WIDTHS.values())
    )


def test_isometric_and_section_share_the_field_under_the_front_view():
    # Estimated ink (sheet m) from the v48 render and round 2 telemetry: the
    # 1:4 isometric ~50 x 57 mm round its centre and its ~60 mm note row; the
    # section's caption (~46 mm, two rows from its top centre), its cropped
    # outline and its floor value's three rows hanging under the cut.
    iso = (
        draw.ISO_CENTER[0] - 0.025,
        draw.ISO_CENTER[1] - 0.0285,
        draw.ISO_CENTER[0] + 0.025,
        draw.ISO_CENTER[1] + 0.0285,
    )
    iso_note = (
        draw.ISO_NOTE_XY[0],
        draw.ISO_NOTE_XY[1] - 0.005,
        draw.ISO_NOTE_XY[0] + 0.060,
        draw.ISO_NOTE_XY[1],
    )
    cx, cy = draw.SECTION_CENTER
    caption = (
        draw.SECTION_CAPTION_XY[0] - 0.023,
        draw.SECTION_CAPTION_XY[1] - 0.016,
        draw.SECTION_CAPTION_XY[0] + 0.023,
        draw.SECTION_CAPTION_XY[1],
    )
    cut = (cx - 0.010, cy - 0.018, cx + 0.010, cy + 0.018)
    floor = (
        draw.SECTION_TEXT_RIGHT - 2.0 * draw._SECTION_TEXT_HALF_WIDTH,
        cy - 0.040,
        draw.SECTION_TEXT_RIGHT,
        cy - 0.018,
    )
    assert iso[1] > iso_note[3] and caption[1] > cut[1]
    groups = {
        "isometric": (iso[0], iso_note[1], max(iso[2], iso_note[2]), iso[3]),
        "section A-A": (
            min(caption[0], cut[0], floor[0]),
            floor[1],
            max(caption[2], cut[2], floor[2]),
            caption[3],
        ),
    }
    width_text_bottom = draw.FRONT_KEEP["Width"][1] - 2.0 * TEXT_HALF_H
    front = _view_boxes()["front"]
    for name, box in groups.items():
        assert box[0] > BORDER[0] + 0.010 and box[1] > BORDER[1] + 0.010, name
        assert box[2] < TITLE_BLOCK[0] - 0.010, name
        assert box[3] < width_text_bottom - 0.010 and box[3] < front[1], name
        assert not _overlap(box, draw.HOLE_TABLE_BOX), name
    assert groups["isometric"][2] + 0.010 < groups["section A-A"][0]


def test_hole_table_replaces_every_hole_location_dimension():
    # Rule 10: fourteen hole axes on one view are located by one tagged table,
    # not by individual dimensions; the views keep the rest, each name once.
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert not draw.PRINTED_DIMENSIONS & draw.HOLE_TABLE_LOCATED
    assert draw.PRINTED_DIMENSIONS | draw.HOLE_TABLE_LOCATED == marked
    assert set(draw.FRONT_KEEP) >= {"Width", "Height"}
    assert set(draw.PRINTED_PRECISION) == draw.PRINTED_DIMENSIONS
    stations = set(spec.GUIDE_HOLE_XY) | set(spec.SOCKET_XY)
    assert set(draw.HOLE_TABLE_MATES) == stations
    assert len(stations) == len(spec.GUIDE_HOLE_XY) + len(spec.SOCKET_XY) == 14
    assert draw.HOLE_TABLE_ROWS == 1 + len(stations)


def test_hole_table_locations_print_every_station_at_the_part_places():
    # Each row's .XXX LOC cells convert back to its model station inside the
    # insertion check's tolerance (so the corner origin is proved), and no two
    # stations print the same pair of cells.
    scale = 25.4
    places = spec.POSITION_PLACES
    assert {spec.DRAWING_PRECISION_BY_NAME[n] for n in draw.HOLE_TABLE_LOCATED} == {
        places
    }
    printed = set()
    for station in draw.HOLE_TABLE_MATES:
        cells = tuple(round(value / scale, places) for value in station)
        assert all(
            abs(cell * scale - value) <= draw._HOLE_TABLE_TOLERANCE_MM
            for cell, value in zip(cells, station)
        ), station
        printed.add(cells)
    assert len(printed) == len(draw.HOLE_TABLE_MATES)
    # The origin is the plate's lower-left corner, on the sheet.
    assert (draw.LEFT_EDGE_X, draw.BOTTOM_EDGE_Y) == (
        draw._front_x(0.0),
        draw._front_y(0.0),
    )


def test_hole_table_mates_match_the_registered_patterns_and_callouts():
    # Every row's MATE cell is its group's mate part number alone; the socket
    # callout names its pattern's mate too (RV-01), the guide callout the
    # guide screw only.
    registered = {row["number"] for row in _config.parts().values()}
    guide = _config.parts("pd-platen-guide")["number"]
    clip = _config.parts("pd-platen-clip")["number"]
    pattern = r"\bMHA-[A-Z0-9]+(?:-[A-Z0-9]+)+\b"
    for station, mate in draw.HOLE_TABLE_MATES.items():
        assert mate in registered, mate
        if station in spec.SOCKET_XY:
            assert mate == clip
            assert mate in re.findall(pattern, draw.SOCKET_CALLOUT_PROCESS)
        else:
            assert mate == guide
    assert _config.parts("sh-vn-brass-fillister-screw")["number"] in (
        draw.GUIDE_CBORE_SUFFIX
    )
    # A number fits its MATE cell at ~2.55 mm a character plus the cell's air.
    widest = max(len(mate) for mate in draw.HOLE_TABLE_MATES.values())
    assert widest * 0.00255 + 0.004 <= draw.HOLE_TABLE_WIDTHS[draw._HOLE_TABLE_MATE_INDEX]


def test_counterbore_side_follows_its_symbol_row_not_words():
    # Round 4 (rule 26): the counterbore is its symbol, never the word C'BORE;
    # its side and screw follow its depth on the symbol row, its function on
    # the line under it.
    assert "C'BORE" not in draw.GUIDE_CBORE_SUFFIX
    row = "<HOLE-CBORE> <MOD-DIAM><hw-cbdia> <HOLE-DEPTH> <hw-cbdepth>"
    definitions = {5: "<MOD-DIAM><hw-diam> <hw-thru>", 6: "", 7: "", 8: row}
    part, updated = draw.counterbore_side_definition(definitions)
    assert (part, updated) == (8, f"{row} {draw.GUIDE_CBORE_SUFFIX}")
    assert updated.splitlines()[0].endswith(f"FAR SIDE FOR {draw.GUIDE_SCREW_NUMBER}")
    with pytest.raises(RuntimeError, match="single counterbore depth"):
        draw.counterbore_side_definition({**definitions, 8: f"{row} {draw.GUIDE_CBORE_SUFFIX}"})
    with pytest.raises(RuntimeError, match="does not close"):
        draw.counterbore_side_definition({**definitions, 8: f"{row}\nMORE TEXT"})


def _tag_box(station, width=0.008, height=0.0035):
    """A tag's estimated text box (three characters) from its near corner."""
    (x, y), (sx, sy) = draw.hole_tag_corner(station)
    xs = sorted((x, x + sx * width))
    ys = sorted((y, y + sy * height))
    return (xs[0], ys[0], xs[1], ys[1])


def test_hole_tags_stand_clear_inside_the_plate():
    plate = (draw.LEFT_EDGE_X, draw.BOTTOM_EDGE_Y, draw.RIGHT_EDGE_X, draw.TOP_EDGE_Y)
    rims = {
        **{s: spec.GUIDE_HOLE_DIA / 2.0 * draw._S for s in spec.GUIDE_HOLE_XY},
        **{
            s: THREAD_MAJOR_MM[spec.SOCKET_SPEC.size] / 2.0 * draw._S
            for s in spec.SOCKET_XY
        },
    }
    holes = {
        s: (
            draw._front_x(s[0]) - r,
            draw._front_y(s[1]) - r,
            draw._front_x(s[0]) + r,
            draw._front_y(s[1]) + r,
        )
        for s, r in rims.items()
    }
    # Section A-A's cutting line and its arrows, which point right.
    cut_x = draw._front_x(spec.CBORE_SECTION_X)
    cut_y = draw._front_y(spec.CBORE_SECTION_HOLE_Y)
    half = draw.SECTION_SPAN * draw._S
    cut = (cut_x - 0.0005, cut_y - half - 0.001, cut_x + 0.015, cut_y + half + 0.001)
    tags = {station: _tag_box(station) for station in draw.HOLE_TABLE_MATES}
    for station, box in tags.items():
        assert _inside(box[:2], plate) and _inside(box[2:], plate), station
        assert not _overlap(box, cut), station
        for other, hole in holes.items():
            assert not _overlap(box, hole), (station, other)
        for other, other_box in tags.items():
            assert other == station or not _overlap(box, other_box), (station, other)


def test_view_b_is_lettered_with_its_scale_and_arrow():
    # Rules 9, 26: the 1:1 right side is not projected at the sheet's 1:2, so
    # it is named by a letter, with its scale, and a lettered arrow on the
    # front view's right edge looks at it.
    assert draw.RIGHT_SCALE != draw.VIEW_SCALE
    lines = draw.RIGHT_CAPTION.split("\n")
    assert lines[0].split() == ["VIEW", draw.VIEW_LETTER]
    assert f"{draw.RIGHT_SCALE[0]}:{draw.RIGHT_SCALE[1]}" in lines[1]
    tip_x, tip_y = draw.VIEW_ARROW_TIP
    assert tip_x == pytest.approx(draw.RIGHT_EDGE_X)
    low, high = sorted({y for _, y in spec.SOCKET_XY})
    socket_r = THREAD_MAJOR_MM[spec.SOCKET_SPEC.size] / 2.0 * draw._S
    assert draw._front_y(low) + socket_r < tip_y < draw._front_y(high) - socket_r
    text_x, text_y = draw.VIEW_ARROW_TEXT_XY
    assert tip_x < text_x < draw.FRONT_KEEP["Height"][0] - 0.010
    assert text_y - draw.VIEW_LETTER_HEIGHT < tip_y < text_y
    right = _view_boxes()["right"]
    assert draw.RIGHT_CAPTION_XY[1] < right[1]
    assert right[0] - 0.015 < draw.RIGHT_CAPTION_XY[0] < right[2]


def test_thickness_callout_names_its_mate_in_plain_words():
    # Rule 26: AIR is a shop-private word; the callout names what the band is
    # spent on and the part by number.
    callout = draw.DIMENSION_CALLOUTS_ABOVE["Depth"]
    assert "AIR" not in callout.split()
    assert draw.DISC_NUMBER in callout
    assert draw.DISC_NUMBER in {row["number"] for row in _config.parts().values()}


def test_callout_picks_lie_on_their_hole_rims():
    guide = (draw._front_x(spec.GUIDE_HOLE_X[0]), draw._front_y(spec.GUIDE_HOLE_Y[1]))
    assert math.dist(draw.GUIDE_EDGE_XY, guide) == pytest.approx(
        spec.GUIDE_HOLE_DIA / 2.0 * draw._S
    )
    socket = (
        draw._front_x(max(x for x, _ in spec.SOCKET_XY)),
        draw._front_y(max(y for _, y in spec.SOCKET_XY)),
    )
    assert math.dist(draw.SOCKET_EDGE_XY, socket) == pytest.approx(
        blind_cut_dia_mm(spec.SOCKET_SPEC) / 2.0 * draw._S
    )
    # Both callouts stand above the plate.
    assert draw.GUIDE_CALLOUT_XY[1] > draw.TOP_EDGE_Y
    assert draw.SOCKET_CALLOUT_XY[1] > draw.TOP_EDGE_Y


def test_guide_leader_clears_the_socket_tags_and_the_callouts_clear_each_other():
    # The leader leaves the guide text's left end, at its bottom row (round 3
    # read it 11.2 mm under the callout point with three rows; the function
    # row adds ~3.7 mm), for the pick: it must pass right of the upper left
    # socket's tag box (round 3: it ran through A2).
    # A two-character tag prints ~5.8 x 3.5 mm.
    tag_w, tag_h, air = 0.006, 0.0035, 0.0015
    top = (
        draw.GUIDE_CALLOUT_XY[0] - draw.GUIDE_CALLOUT_HALF_WIDTH,
        draw.GUIDE_CALLOUT_XY[1] - 0.0149,
    )
    pick = draw.GUIDE_EDGE_XY
    for station in spec.SOCKET_XY:
        (cx, cy), (sx, sy) = draw.hole_tag_corner(station)
        if sx < 0:
            continue
        for y in (cy, cy + sy * tag_h):
            t = (y - pick[1]) / (top[1] - pick[1])
            if 0.0 <= t <= 1.0:
                assert pick[0] + t * (top[0] - pick[0]) > cx + tag_w + air, station
    guide_right = draw.GUIDE_CALLOUT_XY[0] + draw.GUIDE_CALLOUT_HALF_WIDTH
    socket_left = draw.SOCKET_CALLOUT_XY[0] - draw.SOCKET_CALLOUT_HALF_WIDTH
    assert socket_left - guide_right >= 0.004


def test_the_plate_is_a_feature_export_part_with_one_owner_per_face() -> None:
    import export_features
    from _gtol_face import FaceGeometry

    manifest = export_features.requirement_manifest("pd_platen")
    features = manifest["features"]
    assert {name: feature["kind"] for name, feature in features.items()} == {
        **dict.fromkeys(
            ("left_edge", "right_edge", "bottom_edge", "top_edge", "paper_face", "back_face"),
            "face",
        ),
        **{f"socket_a{index}": "threaded_hole" for index in range(1, 5)},
        **{f"guide_b{index}": "hole" for index in range(1, 11)},
    }
    assert manifest["notes"]["manufacturing"] == []

    def plane(normal: tuple[float, float, float], offset: float) -> FaceGeometry:
        point = tuple(value * offset / 1000 for value in normal)
        return FaceGeometry(None, 4001, (*normal, *point), normal, ())

    def bore(dia: float, x: float, y: float) -> FaceGeometry:
        r = dia / 2.0
        box = tuple(v / 1000 for v in (x - r, y - r, 0.0, x + r, y + r, spec.PLATE_THICKNESS))
        return FaceGeometry(None, 4002, (x / 1000, y / 1000, 0.0, 0.0, 0.0, 1.0, r / 1000), None, box)

    expected = {
        "left_edge": [plane((-1.0, 0.0, 0.0), 0.0)],
        "right_edge": [plane((1.0, 0.0, 0.0), spec.PLATE_WIDTH)],
        "bottom_edge": [plane((0.0, -1.0, 0.0), 0.0)],
        "top_edge": [plane((0.0, 1.0, 0.0), spec.PLATE_HEIGHT)],
        "paper_face": [plane((0.0, 0.0, -1.0), 0.0)],
        "back_face": [plane((0.0, 0.0, 1.0), spec.PLATE_THICKNESS)],
        **{
            f"socket_a{index}": [bore(blind_cut_dia_mm(spec.SOCKET_SPEC), x, y)]
            for index, (x, y) in enumerate(spec.SOCKET_XY, 1)
        },
        **{
            f"guide_b{index}": [
                bore(spec.GUIDE_HOLE_DIA, x, y),
                bore(spec.CBORE_DIA, x, y),
            ]
            for index, (x, y) in enumerate(
                ((x, y) for x in spec.GUIDE_HOLE_X for y in spec.GUIDE_HOLE_Y), 1
            )
        },
    }
    selectors = export_features.feature_selectors("pd_platen")
    assert set(selectors) == set(features)
    for name, faces in expected.items():
        for face in faces:
            owners = [
                owner
                for owner, specs in selectors.items()
                if any(selector.matches(face) for selector in specs)
            ]
            assert owners == [name], name


def test_plate_feature_bands_are_the_printed_ones() -> None:
    import export_features

    inch = 25.4
    features = export_features.requirement_manifest("pd_platen")["features"]
    assert features["right_edge"]["width"] == pytest.approx([10.61 * inch, 10.63 * inch])
    assert features["top_edge"]["height"] == pytest.approx([5.30 * inch, 5.32 * inch])
    assert features["back_face"]["thickness"] == pytest.approx([0.147 * inch, 0.157 * inch], abs=1e-3)
    # The hole table's tags, X LOC and Y LOC from the lower-left corner, .XXX.
    table = {"socket_a1": (0.170, 2.301), "socket_a4": (10.446, 5.025), "guide_b1": (1.062, 0.553), "guide_b2": (1.062, 1.892), "guide_b10": (9.554, 1.892)}
    for name, (x, y) in table.items():
        hole = features[name]
        assert hole["station"] == pytest.approx([(x - 0.005) * inch, (x + 0.005) * inch], abs=1e-3), name
        assert hole["height"] == pytest.approx([(y - 0.005) * inch, (y + 0.005) * inch], abs=1e-3), name
    socket = features["socket_a1"]
    assert socket["thread"] == "#2-56 UNC-2B" and socket["thru"] is True
    assert socket["dia"] == pytest.approx([0.070 * inch, 0.074 * inch], abs=1e-3)
    guide = features["guide_b5"]
    assert guide["dia"] == pytest.approx([0.144 * inch, 0.148 * inch], abs=1e-3)
    assert guide["cbore_dia"] == pytest.approx([0.25 * inch, 0.27 * inch], abs=1e-3)
    assert guide["cbore_depth"] == pytest.approx([0.110 * inch, 0.120 * inch], abs=1e-3)
    assert guide["cbore_depth_from"] == "paper_face"


def test_the_depth_band_is_on_the_callout_not_on_the_hole_table_feature() -> None:
    """Farm runs 20261126T030547930Z and 20261126T043433679Z: banded on the
    part's GuideHoles feature, the hole table's hidden SIZE cells carried the
    depth's tolerance stack, and those cells set the table's row heights. The
    band is the callout variable's own (SW 2016+), set symmetric and read
    back; the part builder writes none."""
    import inspect

    assert "CBORE_DEPTH_BAND" not in inspect.getsource(build)
    body = inspect.getsource(draw._print_counterbore_depth_band)
    assert "variable.ToleranceType = _TOL_SYMMETRIC" in body
    assert "variable.ToleranceMin = lower / 1000.0" in body
    assert "variable.ToleranceMax = upper / 1000.0" in body
    assert draw._TOL_SYMMETRIC == 4  # swTolType_e.swTolSYMMETRIC
    assert spec.CBORE_DEPTH_BAND == pytest.approx((0.005 * 25.4, -0.005 * 25.4))
    assert spec.GUIDE_CALLOUT_PRECISION["hw-cbdepth"] == 3
    # The readback refuses an overridden or typed depth, and runs again
    # after the SLDDRW save through finalize_drawing's checkpoint.
    check = inspect.getsource(draw._assert_counterbore_depth_band)
    assert "dimension.GetOverride()" in check
    assert {"±", ".115", ".005"} <= set(draw._TYPED_DEPTH_TEXT)
    built = inspect.getsource(draw.build)
    assert 'if phase == "after_drawing_save":' in built
    assert "checkpoint=_saved" in built

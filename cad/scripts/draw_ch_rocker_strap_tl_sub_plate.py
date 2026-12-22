r"""Manufacturing drawing of the rocker-strap sub-plate (MHA-CH-13-TL-01).

Shop tooling (owner ask 2026-11-17). One B sheet, laid as the plate sits in
the vise (rule 11): the top view at 1:2 across the top, the fence along its
top and the end stop at its left, every X from the stop face (X0) above and
below it, the notch depth, the hub's and the clamp taps' Y, the fence width
and the overall width from the fence face (Y0) to its left, both taps'
callouts on it; under it two sections cut across the plate's full width at
2:1, the pocket walls as rows from Y0 over the cut (farm run
20261118T001932117Z: seven Y lanes beside the top view piled their texts):
section A-A through clamp pocket 3, its walls from Y0, its depth and the
overall thickness; section B-B through the hub on its axis, the fence height
and the counterbore's depth (farm runs r13 and r14: B-B never imported the
widths or the thickness from chords on the back and front faces); the
isometric at 1:4. Every number is the part's own
(``ch_rocker_strap_tl_sub_plate_spec``), imported from the model.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from typing import Any, Callable

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    dimension_name,
    place_view,
    remove_notes_matching,
    view_name,
)

import _telemetry
import ch_rocker_strap_tl_sub_plate_spec as spec
from _check import check
from _com import _early_bound
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_dimension_import import import_cosmetic_threads
from _drawing_dimensions import (
    assert_imported_precision,
    set_arc_endpoints_to_center,
    set_dimension_callouts,
)
from _drawing_edges import scan_view_edges, visible_view_entities
from _drawing_hidden_sketches import curate_view_dimensions, part_sketches_shown
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_leader_notes import add_leader_note
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_tables import (
    create_view_theoretical_datum,
    drop_hole_table_leading_zeros,
    insert_hole_table,
    merged_rows,
)
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _layout_audit import TEXT_ROW_LIMIT
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _printed_limits import limits
from _section_axis import position_section_caption
from _session import run_build
from _title_block_units import LENGTH_UNITS
from _transgear_zone_line import sheet_to_sketch

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["ch_rocker_strap_tl_sub_plate"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"], pdf=SPEC.outputs["pdf"], png=SPEC.outputs["png"]
)
UNIT = spec.UNIT
_P = spec.DRAWING_PRECISION_BY_NAME

# --- Layout (sheet metres) ------------------------------------------------------------
# 1:2 prints the 13 in plate 165 mm long; the sections at 2:1 print the .140
# pocket 7 mm deep. The title block holds the lower right (x >= 0.216,
# y <= 0.066); the inner border runs 0.0127..0.4191 x 0.0127..0.2667.
# Farm run 20261118T001932117Z's audit sets the spacing: text 3.6 mm tall
# needs 3.57 mm to the next text (rows 8 mm apart, not 7) and 2 mm to any
# extension line; a cutting line's letter stands 15.75..21.9 mm past the
# line's end along its arrow, 6.1 mm across.
SHEET_SCALE = (1.0, 2.0)
TOP_SCALE = (1, 2)
SECTION_SCALE = (2, 1)
ISO_SCALE = (1, 4)
_T = TOP_SCALE[0] / TOP_SCALE[1] / 1000.0
_S = SECTION_SCALE[0] / SECTION_SCALE[1] / 1000.0
# The top view's model origin (X0, Y0): the plate's left end at x 0.075, Y0
# at y 0.204 (the back edge at 0.210, the front edge at 0.172), low enough
# that the hub tap's callout and the X rows above it fit under the border.
TOP_ORIGIN = (0.075 - spec.LEFT_END_X * _T, 0.204)
# Each section prints model +Z up and +Y to the left: its arrows point +X,
# so each letter stands right of its line. Its origin is the sheet point of
# its plane's (Y0, Z0), the fence face's foot. Projected, a section off a
# vertical cutting line keeps the line's +Y up; both print it left, turned
# 90 deg counter-clockwise: upright at 2:1 the 3.00 width stands 152 mm,
# taller than the room under the top view or beside it under the iso. Each
# caption says so (drawing-guidelines: a rotated view says so; machinist
# review r23) in its native custom scale text, draw_fr_harmonic_base's
# SECTION_LABEL_SCALE_TEXT (a second free note beside the view read as the
# section labelled twice), its angle with the degree sign (rule 26; machinist
# review r24: "90 DEG" is a spelling slip; draw_dt_crank_drive_gear's form).
SECTION_LABEL_SCALE_TEXT = "ROTATED 90\N{DEGREE SIGN} CCW  SCALE"
SECTION_A_ORIGIN = (0.070, 0.085)
SECTION_B_ORIGIN = (0.266, 0.1088)
# The cutting lines (model X, Y), each from 12 mm behind the back edge to
# past the front edge (machinist review mr5: A-A stopping inside the plate
# read as a part 2.55 wide), its letter right of each end, 3 mm over the
# back edge (under the hub tap's callout) and under the front edge: A-A's
# 12 mm past it, B-B's 20 mm, so its letter stands clear under clamp tap
# 3's hole tag.
SECTION_A_LINE = (
    (spec.SECTION_A_X, spec.BACK_EDGE_Y + 12.0),
    (spec.SECTION_A_X, spec.FRONT_EDGE_Y - 12.0),
)
SECTION_B_LINE = (
    (spec.SECTION_B_X, spec.BACK_EDGE_Y + 12.0),
    (spec.SECTION_B_X, spec.FRONT_EDGE_Y - 20.0),
)
# Each section's caption under its view; each point is the caption's top
# centre. B-B's view stands 7 mm higher than r15's so its caption clears
# the title block (farm run r15: over the view, 40 mm off).
SECTION_A_CAPTION_XY = (0.112, 0.058)
SECTION_B_CAPTION_XY = (0.317, 0.084)
# The iso and its note stand over the hole table: farm run r4 drew the iso
# 211.4-261.8 mm high and its note 203.1-209.4.
ISO_CENTER = (0.365, 0.2365)
ISO_NOTE_XY = (0.335, 0.208)
# Notes 1 and 2, stacked under section A-A's caption and left of the title
# block, aligned with the caption's scale row (x = 0.077), each by its
# upper-left corner with >= 3.57 mm vertical white space between rows.
POCKET_SEAT_NOTE_XY = (0.077, 0.034)
HUB_NOTE_NUMBER = spec.POCKET_SEAT_NOTE_NUMBER + 1
HUB_NOTE_FLAG = f"SEE NOTE {HUB_NOTE_NUMBER}"
HUB_NOTE = f"{HUB_NOTE_NUMBER}. CENTRES TL-VN-52 WASHER FOR {spec.STRAP_NUMBER}."
HUB_NOTE_XY = (0.077, 0.0265)


def top_xy(x_mm: float, y_mm: float) -> tuple[float, float]:
    """The top view's sheet point of model (x, y)."""
    return (TOP_ORIGIN[0] + x_mm * _T, TOP_ORIGIN[1] + y_mm * _T)


def section_a_xy(y_mm: float, z_mm: float) -> tuple[float, float]:
    """Section A-A's sheet point of model (y, z) on its cutting plane."""
    return (SECTION_A_ORIGIN[0] - y_mm * _S, SECTION_A_ORIGIN[1] + z_mm * _S)


def section_b_xy(y_mm: float, z_mm: float) -> tuple[float, float]:
    """Section B-B's sheet point of model (y, z) on its cutting plane."""
    return (SECTION_B_ORIGIN[0] - y_mm * _S, SECTION_B_ORIGIN[1] + z_mm * _S)


_FRONT_Y = top_xy(0.0, spec.FRONT_EDGE_Y)[1]
_BACK_Y = top_xy(0.0, spec.BACK_EDGE_Y)[1]
_LEFT_X = top_xy(spec.LEFT_END_X, 0.0)[0]
_RIGHT_X = top_xy(spec.RIGHT_END_X, 0.0)[0]
_STATIONS = spec.CLAMP_STATIONS
_FENCE_TOP_A = section_a_xy(0.0, spec.FENCE_HEIGHT)[1]
_FENCE_TOP_B = section_b_xy(0.0, spec.FENCE_HEIGHT)[1]
# Top view: X sizes from X0 in rows at least 8 mm apart, above (the notch's
# end 12 mm over the back edge, beside the hub hole's callout; over its four
# rows the notch start and the overall length) and below (the left end 5 mm
# under the front edge, its text left of its span, room the notch depth's 2X
# text took from it over the back corner (machinist review r26); the hub two
# rows under the pocket centring's text, under the cutting lines' letters).
# The clamp taps and the strap reliefs are located in the hole table
# (spec.HOLE_TABLE_HOLES). Y sizes from Y0 to the left in four lanes, a span
# inner to every span holding one of its extension lines so no extension
# line crosses another's dimension line: the notch depth innermost, 2 mm off
# the plate's left end, its text (2X: both notches) over its span above the
# back corner's extension lines, where the hub's text leaves it room; the
# fence width, its outside arrows clear of the notch depth's and the hub's
# texts; the hub, its text centred in its span; the overall width
# outermost, its text low in its span. The pocket length on pocket 2 over
# the back edge, its text left of its span under the hub hole's callout
# (machinist review r24: inside the outline over pocket 1 it was text on the
# part by convenience, rule 14); the radii right of the plate, each leader
# running out level from its feature.
TOP_KEEP: dict[str, tuple[float, float]] = {
    # Farm run r21: the notch start's (.92) outside dimension line ran into
    # the hub callout's drill row; it and the stock end drop under the
    # callout, and the callout and the two long rows rise over it.
    "LeftEnd": (_LEFT_X - 0.008, _FRONT_Y - 0.005),
    "NotchLeftEnd": (top_xy(spec.NOTCH_LEFT_END / 2.0, 0.0)[0], _BACK_Y + 0.0122),
    "NotchRightStart": (top_xy(spec.NOTCH_RIGHT_START / 2.0, 0.0)[0], _BACK_Y + 0.039),
    "PlateLength": (
        top_xy(spec.LEFT_END_X + spec.PLATE_LENGTH / 2.0, 0.0)[0],
        _BACK_Y + 0.047,
    ),
    "HubX": (top_xy(spec.HUB_X / 2.0, 0.0)[0], _FRONT_Y - 0.021),
    "HubY": (_LEFT_X - 0.0275, top_xy(0.0, spec.HUB_Y / 2.0)[1]),
    "FenceWidth": (_LEFT_X - 0.013, top_xy(0.0, spec.BACK_EDGE_Y / 2.0)[1]),
    # Farm run r27: the fence width's outside line rises 6.3 mm over the
    # back edge, through the text 2.9 mm lower. Farm run r4: the hole
    # table's origin mark stands its Y arrow 13.5 mm left of X0, up to its
    # "Y" 16-23 mm over Y0, through the text 10.5 mm over the back edge; the
    # text rises over the letter, its shoulder above the arrow's tip.
    "NotchDepth": (_LEFT_X - 0.002, _BACK_Y + 0.0235),
    "PlateWidth": (_LEFT_X - 0.055, _FRONT_Y + 0.00675),
    "PocketLength": (
        top_xy(_STATIONS[1] - spec.POCKET_LENGTH / 2.0, 0.0)[0] - 0.0113,
        _BACK_Y + 0.0055,
    ),
    "NotchCornerR": (_RIGHT_X + 0.022, top_xy(0.0, spec.NOTCH_DEPTH / 2.0)[1]),
    "PocketCornerR": (
        _RIGHT_X + 0.022,
        top_xy(0.0, spec.POCKET_BACK_WALL_Y)[1] - 0.0012,
    ),
}
# Section A-A: the pocket walls from Y0 in two rows over the cut, the back
# wall's (its flag to note 1 under its value) 14 mm over the near wall's;
# the pocket depth 4 mm right of the plate's front face, its two rows beside
# its line over the top's level, clear of the title block (farm run r15) and
# off both its extension lines (farm run 20261118T001932117Z: centred on its
# span, the floor's line struck it); the overall thickness left of the back
# face, its extension lines along the fence's top and the underside.
SECTION_A_KEEP: dict[str, tuple[float, float]] = {
    "PocketNearWallY": (
        section_a_xy(spec.POCKET_NEAR_WALL_Y / 2.0, 0.0)[0],
        _FENCE_TOP_A + 0.0085,
    ),
    "PocketBackWallY": (
        section_a_xy(spec.POCKET_BACK_WALL_Y / 2.0, 0.0)[0],
        _FENCE_TOP_A + 0.0225,
    ),
    "PocketDepth": (
        section_a_xy(spec.FRONT_EDGE_Y, 0.0)[0] + 0.004,
        section_a_xy(0.0, spec.PLATE_TOP_Z)[1] + 0.0116,
    ),
    "PlateThickness": (
        section_a_xy(spec.BACK_EDGE_Y, 0.0)[0] - 0.008,
        section_a_xy(0.0, (spec.FENCE_HEIGHT + spec.UNDERSIDE_Z) / 2.0)[1],
    ),
}
# Section B-B: the fence height's two rows over the fence's top, beside its
# line right of the fence face, over the counterbore's mouth (the hub hole's
# sizes are its callout's: drawing-guidelines, "a depth is never deferred to
# a view"), under the hole table.
SECTION_B_KEEP: dict[str, tuple[float, float]] = {
    "FenceHeight": (section_b_xy(-18.0, 0.0)[0], _FENCE_TOP_B + 0.0116),
}
# The roots' limits (owner audit 2026-11-29, inside-corner seats), each its
# own note with its leader's tip on the corner. The fence's in section A-A,
# where the fence face meets Z0 in a corner and nothing else is dimensioned
# off the fence's top to the right of it: one row over Z0 under the pocket
# walls' 4X 1.50 line, its leader down-left into the corner from the air
# side. The stop's on the top view, where the stop face is a line from the
# notch to the front edge: two rows left of the plate between the front
# edge's and the clamp taps' levels (the one free lane there; one
# row is wider than it), its leader level onto the stop face across the
# stop's top. Note positions are the text's upper-left corner.
FENCE_ROOT_TIP = section_a_xy(0.0, spec.PLATE_TOP_Z)
FENCE_ROOT_NOTE_XY = (FENCE_ROOT_TIP[0] + 0.010, FENCE_ROOT_TIP[1] + 0.0085)
_STOP_ROOT_LANE_Y = (
    top_xy(0.0, spec.FRONT_EDGE_Y)[1] + top_xy(0.0, spec.CLAMP_SCREW_Y)[1]
) / 2.0
STOP_ROOT_TIP = (top_xy(0.0, 0.0)[0], _STOP_ROOT_LANE_Y)
STOP_ROOT_NOTE_XY = (_LEFT_X - 0.0285, _STOP_ROOT_LANE_Y + 0.0045)
# The hub hole's callout on the top view, on its counterbore's rim, its text
# left of B-B's cutting line's end (clear of its arrow and letter) and right
# of the notch's extension line, under the notch start's row: its leader
# rises across the back edge, the hub's shortest way out, right of B-B's
# line, which runs through the hub's axis (farm run 20261118T001932117Z: led
# off section B-B, it ran 20 mm over the part). Farm run r21: 3.2 mm higher,
# clear over the notch start's (.92) row.
HUB_TAP_CENTRE_MM = (spec.HUB_X, spec.HUB_Y)
HUB_TAP_CALLOUT_XY = (0.1314, 0.2333)
# The hole table (spec.HOLE_TABLE_HOLES): TAG, X LOC, Y LOC, SIZE (one per
# group, merged) and MATE, top-left anchored right of the pocket radius's
# text, under the iso's note and over section B-B's fence height, its
# columns sized for "MHA-CH-13", the tap's size (about 3.0 mm a glyph,
# draw_fr_rocker_arm_support) and "TAG" on one line (farm run r4: at 10 mm
# it wrapped "TA / G"), ending inside the right border. Every row one
# height (_even_rows), at most HOLE_TABLE_ROW_MAX: the taps' native rows
# stand two lines high, their SIZE's, which their merged SIZE cell spans
# without them (r4: 75.8 mm, down onto '.074'); each merged block's first
# row holds 6.73 mm, the rest go to 5.75 (farm run r5).
HOLE_TABLE_ROW_MAX = 0.00673
HOLE_TABLE_ANCHOR = (0.284, 0.199)
HOLE_TABLE_MATE_HEADING = "MATE"
HOLE_TABLE_HEADER = ("TAG", "X LOC", "Y LOC", "SIZE", HOLE_TABLE_MATE_HEADING)
HOLE_TABLE_COLUMN_WIDTHS = {0: 0.013, 1: 0.017, 2: 0.017, 3: 0.053, 4: 0.030}
# The origin mark's arrows about X0 Y0, (length, offset) in sheet m
# (draw_fr_top_frame TABLE_ORIGIN_*_ARROW): native, farm run r4 drew each
# 16.05 mm long 13.5 mm off the corner, the X arrow along the hub's Y
# extension line (0.8 mm over it, its "0" and "X" struck). The X arrow runs
# right on a line 7 mm under the corner, its letters between that line and
# the fence face; the Y arrow keeps its native place, up from Y0 13.5 mm left
# of X0, under the notch depth's raised text.
HOLE_TABLE_ORIGIN_X_ARROW = (0.01605, 0.007)
HOLE_TABLE_ORIGIN_Y_ARROW = (0.01605, 0.0135)
if HOLE_TABLE_ANCHOR[0] + sum(HOLE_TABLE_COLUMN_WIDTHS.values()) > 0.4191 - 0.005:
    raise AssertionError("the sub-plate hole table would reach the right border")
_ARROWS_INSIDE = 0  # swDimensionArrowsSide_e.swDimArrowsInside
_SIZE_COLUMN = 3
_MATE_COLUMN = 4
_INSERT_COLUMN_AFTER = 3  # swTableItemInsertPosition_After
_TABLE_SIZE_CAN_CHANGE = 0  # swTableRowColChange_TableSizeCanChange
# The SIZE column's diameters print at the drawing's hole precision, set to
# three places for the table (the relief's .125 and the tap drill's .089
# under the title block's drilled-hole band). Each
# group's merged SIZE cell must name its size.
HOLE_TABLE_SIZE_PLACES = 3
HOLE_TABLE_SIZES = {
    spec.CLAMP_NUMBER: spec.CLAMP_TAP_THREAD.removeprefix("#"),
    spec.STRAP_NUMBER: spec.inch_text(spec.REF_RELIEF_DIA, HOLE_TABLE_SIZE_PLACES),
}
RELIEF_DEPTH = re.compile(
    r"<HOLE-DEPTH>\s*"
    + re.escape(spec.inch_text(spec.REF_RELIEF_DEPTH, spec.REF_RELIEF_DEPTH_PLACES))
    + r"(?!\d)"
)
# Each hole's tag on a leader to its hole, the native note's upper-left
# corner (sheet m), clear of every line and text: a tap's between its
# pocket's back wall and the front edge, right of its axis on pockets 1-2;
# tap 3's left of it, since section A-A's line runs just right of it (B-B's
# letter stands lower, SECTION_B_LINE); tap 4's left of it, under pocket 4's
# radius leader. The reference pair's -X tag low right
# of its hole, under the hub's Y extension line (which runs left from the
# hub just over that hole) and clear of the counterbore; the +X tag above
# its hole, 3 mm clear of A-A's line; the rod pin's below right of it, under
# the notch radius's leader.
# HOLE_TAG_OFFSETS: each tag's upper-left corner from its hole's centre.
_TAP_TAG_TOP = _FRONT_Y + 0.0057
HOLE_TAG_OFFSETS: tuple[tuple[float, float | None], ...] = (
    (0.003, None),
    (0.003, None),
    (-0.0078, None),
    (-0.010, None),
    (0.0015, -0.001),
    (0.0015, 0.0076),
    (0.003, -0.0059),
)
if len(HOLE_TAG_OFFSETS) != len(spec.HOLE_TABLE_HOLES):
    raise AssertionError("every hole-table hole needs its tag's place")
# Each table hole's drill, its rim's diameter.
HOLE_TABLE_DIAS = tuple(
    spec.CLAMP_TAP_DRILL if mate == spec.CLAMP_NUMBER else spec.REF_RELIEF_DIA
    for _x, _y, mate in spec.HOLE_TABLE_HOLES
)


def hole_tag_xy(index: int) -> tuple[float, float]:
    """Upper-left corner of HOLE_TABLE_HOLES[index]'s tag: a tap's on the
    one row under the pockets, the others at their offsets."""
    x, y, _mate = spec.HOLE_TABLE_HOLES[index]
    cx, cy = top_xy(x, y)
    dx, dy = HOLE_TAG_OFFSETS[index]
    return (cx + dx, _TAP_TAG_TOP if dy is None else cy + dy)


# Driven horizontal X-centering dimension on pocket 2 (left wall to clamp tap 2
# axis, 4X .28), locating every 4X .56 pocket explicitly in X relative to its
# 4-40 tap (release v57 review); text left of pocket 2's left wall below the
# front edge, clear of 1.00 and 4.25.
POCKET_CENTERING_XY = (
    top_xy(_STATIONS[1] - spec.POCKET_LENGTH / 2.0, 0.0)[0] - 0.0113,
    _FRONT_Y - 0.0070,
)
POCKET_CENTERING_PREFIX = f"{spec.POCKET_COUNT}X "
POCKET_CENTERING_PLACES = 2
# A drill circle's centre and radius read back from the view (mm).
_RIM_CENTRE_TOLERANCE_MM = 0.02
_RIM_RADIUS_TOLERANCE_MM = 0.01


def sheet_dimension_names() -> set[str]:
    return set().union(*spec.DRAWING_DIMENSIONS.values())


_KEEPS = (TOP_KEEP, SECTION_A_KEEP, SECTION_B_KEEP)
if sorted(name for keep in _KEEPS for name in keep) != sorted(sheet_dimension_names()):
    raise AssertionError("every marked sub-plate dimension prints once, in one view")

# --- Hole callouts -----------------------------------------------------------------
# The hub hole's native counterbore callout rows (hub_hole_definitions).
DRILL_PROCESS = "DRILL"
_THRU_TOKEN = "<hw-thru>"
_CBORE_TOKEN = re.compile(r"<hw-cb[a-z]*>", re.IGNORECASE)
_HW_VARIABLE = re.compile(r"<(hw-[a-z]+)>", re.IGNORECASE)


def hub_hole_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """The native counterbore callout's parts (5..8) in the shop's form
    (draw_ch_fulcrum_keeper.foot_hole_callout_definitions): its through row
    (part 7, printed first) the drill's Ø, DRILL and the native extent, then
    the thread on the same extent (spec.HUB_THREAD_ROW: the drill is the
    #10-32's, its thread cosmetic); the counterbore row (part 5, Ø and depth
    as native variables) as the wizard writes it; the thread's stated
    shortfall below (part 8, rule 20). Four rows, the audit's limit."""
    if set(definitions) != {5, 6, 7, 8}:
        raise RuntimeError(f"unexpected hub hole callout parts: {definitions!r}")
    joined = "\n".join(definitions.values())
    if DRILL_PROCESS in joined or spec.HUB_THREAD_ROW in joined:
        raise RuntimeError(
            f"hub hole callout already carries its rows: {definitions!r}"
        )
    thru = [part for part, text in definitions.items() if _THRU_TOKEN in text]
    cbore = [part for part, text in definitions.items() if _CBORE_TOKEN.search(text)]
    if (
        len(thru) != 1
        or thru[0] == 8
        or definitions[thru[0]].count(_THRU_TOKEN) != 1
        or len(cbore) != 1
        or cbore[0] in (thru[0], 8)
    ):
        raise RuntimeError(f"unexpected hub hole callout layout: {definitions!r}")
    below = definitions[8].rstrip()
    updated = {
        **definitions,
        thru[0]: definitions[thru[0]].replace(
            _THRU_TOKEN,
            f"{DRILL_PROCESS} {_THRU_TOKEN}\n"
            f"{spec.HUB_THREAD_ROW} {_THRU_TOKEN}, {HUB_NOTE_FLAG}",
        ),
        8: (
            f"{below}\n{spec.HUB_ENGAGEMENT_STATEMENT}"
            if below
            else spec.HUB_ENGAGEMENT_STATEMENT
        ),
    }
    rows = [
        row for text in updated.values() for row in text.splitlines() if row.strip()
    ]
    if len(rows) > TEXT_ROW_LIMIT:
        raise RuntimeError(f"hub hole callout prints {len(rows)} rows: {updated!r}")
    return updated


def hub_hole_precision(definitions: dict[int, str]) -> dict[str, int]:
    """Each native length variable the hub hole's callout prints (the drill's
    and the counterbore's Ø, its depth), at three places: .201's drill band,
    and the counterbore's Ø and depth at the wizard's .XX grade (rule 3,
    #3622; spec)."""
    names = {
        match.group(1)
        for text in definitions.values()
        for match in _HW_VARIABLE.finditer(text)
    } - {_THRU_TOKEN.strip("<>")}
    if not names:
        raise RuntimeError(f"hub hole callout prints no sizes: {definitions!r}")
    return {name: spec.HUB_CALLOUT_PLACES for name in sorted(names)}


# --- Feature requirements (out/features/ch_rocker_strap_tl_sub_plate) ------------------
_SELF = "draw_ch_rocker_strap_tl_sub_plate"
_TOP = (_SELF, "TOP_KEEP")
_SEC_A = (_SELF, "SECTION_A_KEEP")
_SEC_B = (_SELF, "SECTION_B_KEEP")
_HUB_CALLOUT = (_SELF, "HUB_TAP_CALLOUT_XY")
_TABLE = (_SELF, "HOLE_TABLE_ANCHOR")
_BAND = (spec.POCKET_BACK_WALL_TOL, -spec.POCKET_BACK_WALL_TOL)


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    fields={
        "material.thickness": (spec.PLATE_THICKNESS, ("PLATE_THICKNESS",)),
        "volume_mm3": (spec.V_FINISHED, ("V_FINISHED",)),
    },
    model_sources=("FENCE_HEIGHT", "UNDERSIDE_Z", "LEFT_END_X", "BACK_EDGE_Y"),
    precision_sources=(
        "DRAWING_PRECISION",
        "DRAWING_PRECISION_BY_NAME",
        "HOLE_TABLE_PLACES",
        ("draw_ch_rocker_strap_tl_sub_plate", "HOLE_TABLE_SIZE_PLACES"),
    ),
)

requirement(
    "plate_top",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), spec.PLATE_TOP_Z),),
    requirements=("plane",),
    fields={"plane": (_plane("z", spec.PLATE_TOP_Z), ("__frame__", "PLATE_TOP_Z"))},
)
requirement(
    "faced_top",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), spec.FENCE_HEIGHT),),
    requirements=("height",),
    fields={
        "plane": (_plane("z", spec.FENCE_HEIGHT), ("__frame__", "FENCE_HEIGHT")),
        "height": (
            limits(spec.FENCE_HEIGHT, _P["FenceHeight"], unit=UNIT),
            ("FENCE_HEIGHT", _SEC_B),
        ),
        "height_max_for": (
            "strap face cut",
            ("FACE_CUT_CLEARANCE_MIN", "STRAP_THICKNESS_MIN"),
        ),
    },
    precision={"height": _P["FenceHeight"]},
)
requirement(
    "underside",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -spec.UNDERSIDE_Z),),
    requirements=("thickness",),
    fields={
        "plane": (_plane("z", spec.UNDERSIDE_Z), ("__frame__", "UNDERSIDE_Z")),
        "thickness": (
            limits(spec.PLATE_THICKNESS, _P["PlateThickness"], unit=UNIT),
            ("PLATE_THICKNESS", _SEC_A),
        ),
        "finish": ("as received", ("__frame__",)),
    },
    precision={"thickness": _P["PlateThickness"]},
)
requirement(
    "fence_face",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), 0.0),),
    requirements=("plane", "root_radius_max"),
    fields={
        "plane": (_plane("y", 0.0), ("__frame__",)),
        "root_radius_max": (spec.FENCE_ROOT_R_MAX, ("FENCE_ROOT_R_MAX",)),
        "root_callout": (spec.FENCE_ROOT_NOTE, ("FENCE_ROOT_NOTE", (_SELF, "FENCE_ROOT_NOTE_XY"))),
    },
)
requirement(
    "stop_face",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), 0.0),),
    requirements=("plane", "root_radius_max"),
    fields={
        "plane": (_plane("x", 0.0), ("__frame__",)),
        "root_radius_max": (spec.FENCE_ROOT_R_MAX, ("FENCE_ROOT_R_MAX",)),
        "root_callout": (spec.STOP_ROOT_NOTE, ("STOP_ROOT_NOTE", (_SELF, "STOP_ROOT_NOTE_XY"))),
    },
)
requirement(
    "front_edge",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), -spec.FRONT_EDGE_Y),),
    requirements=("width",),
    fields={
        "plane": (_plane("y", spec.FRONT_EDGE_Y), ("FRONT_EDGE_Y",)),
        "width": (
            limits(spec.PLATE_WIDTH, _P["PlateWidth"], unit=UNIT),
            ("PLATE_WIDTH", _TOP),
        ),
    },
    precision={"width": _P["PlateWidth"]},
)
requirement(
    "back_edge",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), spec.BACK_EDGE_Y),),
    requirements=("y",),
    fields={
        "plane": (_plane("y", spec.BACK_EDGE_Y), ("BACK_EDGE_Y",)),
        "y": (
            limits(spec.FENCE_WIDTH, _P["FenceWidth"], unit=UNIT),
            ("FENCE_WIDTH", _TOP),
        ),
    },
    precision={"y": _P["FenceWidth"]},
)
# The sawn ends: the stock length a traveler's stock fit reads.
requirement(
    "left_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), -spec.LEFT_END_X),),
    requirements=("plane",),
    fields={"plane": (_plane("x", spec.LEFT_END_X), ("LEFT_END_X",))},
)
requirement(
    "right_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), spec.RIGHT_END_X),),
    requirements=("length",),
    fields={
        "plane": (_plane("x", spec.RIGHT_END_X), ("RIGHT_END_X",)),
        "length": (
            limits(spec.PLATE_LENGTH, _P["PlateLength"], unit=UNIT),
            ("PLATE_LENGTH", _TOP),
        ),
    },
    precision={"length": _P["PlateLength"]},
)
for _name, _x_range, _end, _end_name, _inside_x in (
    (
        "fence_notch_left",
        (0.0, spec.NOTCH_LEFT_END),
        spec.NOTCH_LEFT_END,
        "NotchLeftEnd",
        10.0,
    ),
    (
        "fence_notch_right",
        (spec.NOTCH_RIGHT_START, spec.RIGHT_END_X),
        spec.NOTCH_RIGHT_START,
        "NotchRightStart",
        300.0,
    ),
):
    requirement(
        _name,
        kind="profile",
        faces=(
            PlanarFace((0.0, -1.0, 0.0), -spec.NOTCH_DEPTH, contains_x_mm=_inside_x),
        ),
        requirements=("x", "end_x", "depth", "corner_radius_max"),
        fields={
            "x": (
                list(_x_range),
                ("NOTCH_LEFT_END", "NOTCH_RIGHT_START", "RIGHT_END_X"),
            ),
            "end_x": (
                limits(_end, _P[_end_name], unit=UNIT),
                ("NOTCH_LEFT_END", "NOTCH_RIGHT_START", _TOP),
            ),
            "depth": (
                limits(spec.NOTCH_DEPTH, _P["NotchDepth"], unit=UNIT),
                ("NOTCH_DEPTH", _TOP),
            ),
            "floor_z": (spec.NOTCH_FLOOR_Z, ("NOTCH_FLOOR_Z",)),
            "corner_radius_max": (spec.CORNER_RADIUS, ("CORNER_RADIUS", _TOP)),
            "covers": (
                [list(station) for station in spec.PLAN_NOTCH_STATIONS],
                ("PLAN_NOTCH_STATIONS", "PLAN_FENCE_NOTCH_DEPTH"),
            ),
        },
        precision={"end_x": _P[_end_name], "depth": _P["NotchDepth"]},
    )
for _index, _station in enumerate(_STATIONS, 1):
    requirement(
        f"clamp_pocket_{_index}",
        kind="profile",
        faces=(
            PlanarFace((0.0, 0.0, 1.0), spec.POCKET_FLOOR_Z, contains_x_mm=_station),
        ),
        requirements=(
            "centre_x",
            "back_wall_y",
            "length",
            "depth",
            "corner_radius_max",
        ),
        fields={
            "centre_x": (
                _station,
                ("CLAMP_STATIONS", _TABLE, (_SELF, "POCKET_CENTERING_XY")),
            ),
            "y_walls": (
                [spec.POCKET_BACK_WALL_Y, spec.POCKET_NEAR_WALL_Y],
                ("POCKET_BACK_WALL_Y", "POCKET_NEAR_WALL_Y"),
            ),
            "back_wall_y": (
                limits(
                    -spec.POCKET_BACK_WALL_Y, _P["PocketBackWallY"], _BAND, unit=UNIT
                ),
                ("POCKET_BACK_WALL_Y", "POCKET_BACK_WALL_TOL", _SEC_A),
            ),
            "near_wall_y": (
                limits(-spec.POCKET_NEAR_WALL_Y, _P["PocketNearWallY"], unit=UNIT),
                ("POCKET_NEAR_WALL_Y", _SEC_A),
            ),
            "length": (
                limits(spec.POCKET_LENGTH, _P["PocketLength"], unit=UNIT),
                ("POCKET_LENGTH", _TOP),
            ),
            "depth": (
                limits(spec.POCKET_DEPTH, _P["PocketDepth"], unit=UNIT),
                ("POCKET_DEPTH", _SEC_A),
            ),
            "floor_z": (spec.POCKET_FLOOR_Z, ("POCKET_FLOOR_Z",)),
            "corner_radius_max": (spec.CORNER_RADIUS, ("CORNER_RADIUS", _TOP)),
            "seats": (spec.CLAMP_NUMBER, ("CLAMP_NUMBER",)),
        },
        precision={
            "back_wall_y": _P["PocketBackWallY"],
            "near_wall_y": _P["PocketNearWallY"],
            "length": _P["PocketLength"],
            "depth": _P["PocketDepth"],
        },
    )
    requirement(
        f"clamp_tap_{_index}",
        kind="hole",
        faces=(CylinderFace(spec.CLAMP_TAP_DRILL, contains_x_mm=_station),),
        requirements=("at", "thread", "thru"),
        fields={
            "at": (
                [_station, spec.CLAMP_SCREW_Y, spec.POCKET_FLOOR_Z],
                ("CLAMP_STATIONS", "CLAMP_SCREW_Y", "POCKET_FLOOR_Z", _TABLE),
            ),
            "axis": ((0.0, 0.0, 1.0), ("__frame__",)),
            "thread": (spec.CLAMP_TAP_THREAD, ("CLAMP_TAP_THREAD",)),
            "drill_dia": (spec.CLAMP_TAP_DRILL, ("CLAMP_TAP_DRILL",)),
            "thru": (True, ("CLAMP_TAP_SPEC",)),
            "thread_length": (spec.CLAMP_THREAD_LENGTH, ("CLAMP_THREAD_LENGTH",)),
        },
    )
requirement(
    "hub_counterbore",
    kind="counterbore",
    faces=(CylinderFace(spec.HUB_CBORE_DIA),),
    requirements=("at", "x", "y", "dia", "depth"),
    fields={
        "at": ([spec.HUB_X, spec.HUB_Y, spec.PLATE_TOP_Z], ("HUB_X", "HUB_Y", _TOP)),
        "axis": ((0.0, 0.0, 1.0), ("__frame__",)),
        "x": (
            limits(spec.HUB_X, _P["HubX"], unit=UNIT),
            ("HUB_X", _TOP),
        ),
        "y": (
            limits(-spec.HUB_Y, _P["HubY"], unit=UNIT),
            ("HUB_Y", _TOP),
        ),
        "dia": (
            limits(
                spec.HUB_CBORE_DIA,
                spec.HUB_CALLOUT_PLACES,
                spec.HUB_CBORE_BAND,
                unit=UNIT,
            ),
            ("HUB_CBORE_DIA", "HUB_CBORE_BAND", "HUB_HOLE_SPEC", _HUB_CALLOUT),
        ),
        "depth": (
            limits(
                spec.HUB_CBORE_DEPTH,
                spec.HUB_CALLOUT_PLACES,
                spec.HUB_CBORE_BAND,
                unit=UNIT,
            ),
            ("HUB_CBORE_DEPTH", "HUB_CBORE_BAND", "HUB_HOLE_SPEC", _HUB_CALLOUT),
        ),
        "floor_z": (spec.COUNTERBORE_FLOOR_Z, ("COUNTERBORE_FLOOR_Z",)),
    },
    precision={
        "x": _P["HubX"],
        "y": _P["HubY"],
        "dia": spec.HUB_CALLOUT_PLACES,
        "depth": spec.HUB_CALLOUT_PLACES,
    },
)
requirement(
    "hub_tap",
    kind="hole",
    faces=(CylinderFace(spec.HUB_TAP_DRILL, contains_x_mm=spec.HUB_X),),
    requirements=("at", "thread", "thru", "engagement_min"),
    fields={
        "at": (
            [spec.HUB_X, spec.HUB_Y, spec.COUNTERBORE_FLOOR_Z],
            ("HUB_X", "HUB_Y", "COUNTERBORE_FLOOR_Z", _TOP),
        ),
        "axis": ((0.0, 0.0, 1.0), ("__frame__",)),
        "thread": (spec.HUB_TAP_THREAD, ("HUB_TAP_THREAD",)),
        "drill_dia": (spec.HUB_TAP_DRILL, ("HUB_TAP_DRILL",)),
        "thru": (True, ("HUB_HOLE_SPEC", "HUB_THREAD_LABEL")),
        "engagement_nominal": (spec.HUB_THREAD_LENGTH, ("HUB_THREAD_LENGTH",)),
        "engagement_min": (
            spec.HUB_THREAD_LENGTH_MIN,
            ("HUB_THREAD_LENGTH_MIN", "HUB_ENGAGEMENT_STATEMENT"),
        ),
    },
)
# The reliefs under the strap's #47 holes (owner ruling 2026-12-21, #4725),
# each located from X0/Y0 at .XX in the hole table, the title block's band.
_RELIEF_SOURCES = ("RELIEF_CENTRES", "HOLE_TABLE_HOLES", "HOLE_TABLE_PLACES", _TABLE)
for _index, (_x, _y) in enumerate(spec.RELIEF_CENTRES, 1):
    requirement(
        f"relief_hole_{_index}",
        kind="hole",
        faces=(CylinderFace(spec.REF_RELIEF_DIA, contains_x_mm=_x),),
        requirements=("at", "x", "y", "dia", "depth"),
        fields={
            "at": (
                [_x, _y, spec.PLATE_TOP_Z],
                ("RELIEF_CENTRES", "PLATE_TOP_Z", _TABLE),
            ),
            "axis": ((0.0, 0.0, 1.0), ("__frame__",)),
            "x": (
                limits(_x, spec.HOLE_TABLE_PLACES, unit=UNIT),
                _RELIEF_SOURCES,
            ),
            "y": (
                limits(-_y, spec.HOLE_TABLE_PLACES, unit=UNIT),
                _RELIEF_SOURCES,
            ),
            "dia": (
                limits(
                    spec.REF_RELIEF_DIA,
                    spec.REF_RELIEF_DIA_PLACES,
                    spec.REF_RELIEF_DIA_BAND,
                    unit=UNIT,
                ),
                ("REF_RELIEF_DIA", "REF_RELIEF_DIA_BAND", _TABLE),
            ),
            "depth": (
                limits(
                    spec.REF_RELIEF_DEPTH, spec.REF_RELIEF_DEPTH_PLACES, unit=UNIT
                ),
                ("REF_RELIEF_DEPTH", _TABLE),
            ),
            "floor_z": (
                spec.PLATE_TOP_Z - spec.REF_RELIEF_DEPTH,
                ("PLATE_TOP_Z", "REF_RELIEF_DEPTH"),
            ),
            "thru": (False, ("REF_RELIEF_SPEC",)),
        },
        precision={
            "x": spec.HOLE_TABLE_PLACES,
            "y": spec.HOLE_TABLE_PLACES,
            "dia": spec.REF_RELIEF_DIA_PLACES,
            "depth": spec.REF_RELIEF_DEPTH_PLACES,
        },
    )


# --- Native drawing ------------------------------------------------------------------
def _metres(point_mm: tuple[float, float, float]) -> tuple[float, float, float]:
    return (point_mm[0] / 1000.0, point_mm[1] / 1000.0, point_mm[2] / 1000.0)


def _sheet_steps(
    adapter: Any, view: Any, anchor_mm: tuple[float, float, float], *, label: str
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """The sheet steps ``view`` prints model +X, +Y and +Z in, 1 mm from
    ``anchor_mm`` (an end-on axis reads a zero step)."""
    x, y, z = anchor_mm
    base, east, north, up = model_points_in_view(
        adapter,
        view,
        tuple(
            _metres(point)
            for point in ((x, y, z), (x + 1.0, y, z), (x, y + 1.0, z), (x, y, z + 1.0))
        ),
        label=label,
    )
    return tuple(
        (float(p[0] - base[0]), float(p[1] - base[1])) for p in (east, north, up)
    )


def _place_point(
    adapter: Any,
    view: Any,
    point_mm: tuple[float, float, float],
    target: tuple[float, float],
    *,
    label: str,
) -> None:
    """Move ``view`` so the model point lands on ``target`` (sheet m); a
    section's Position is its cut-plane origin, so this is read back."""
    native = _early_bound(view, "IView")
    point = _metres(point_mm)
    for attempt in range(4):
        native.UpdateViewDisplayGeometry()
        here = model_point_in_view(
            adapter, native, point, label=f"{label} pass {attempt}"
        )
        if math.dist(here, target) <= 1e-4:
            return
        position = tuple(float(value) for value in native.Position)
        moved = [position[i] + target[i] - here[i] for i in range(2)]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError(f"failed to move the {label}")
        rebuild_drawing(adapter, label=f"place {label}")
    raise RuntimeError(f"{label}: point sits at {here!r}, not {target!r}")


def _check_top_view(adapter: Any, view: Any) -> None:
    """The top view prints model +X to the sheet's right and +Y up (the
    fence at the top, the stop at the left)."""
    east, north, _up = _sheet_steps(
        adapter, view, (0.0, 0.0, 0.0), label="top view axes"
    )
    if not (
        east[0] > 0.0
        and abs(east[1]) < 1e-7
        and north[1] > 0.0
        and abs(north[0]) < 1e-7
    ):
        raise RuntimeError(
            f"top view prints +X toward {east!r} and +Y toward {north!r}"
        )


def _orient_section(
    adapter: Any, section: Any, anchor_mm: tuple[float, float, float], *, label: str
) -> None:
    """Turn ``section`` until model +Z runs up the sheet, then look the cut
    the way that prints model +Y to the left: looking along +X, so the arrows
    point +X and each letter stands right of its cutting line. The top view
    prints +Y up (_check_top_view) and a projected section keeps its cutting
    line's direction, so +Y left is the 90 deg counter-clockwise turn
    SECTION_LABEL_SCALE_TEXT prints; any other reading fails here."""
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    cut.SetDisplayOnlySurfaceCut(True)
    for attempt in range(4):
        _east, north, up = _sheet_steps(
            adapter, native, anchor_mm, label=f"{label} axes"
        )
        if (
            up[1] > 0.0
            and abs(up[0]) <= 1e-7
            and north[0] < 0.0
            and abs(north[1]) <= 1e-7
        ):
            _telemetry.info(f"{label}: +Y left, +Z up after {attempt} step(s)")
            return
        if up[1] > 0.0 and abs(up[0]) <= 1e-7:
            reversed_cut = not bool(cut.GetReversedCutDirection())
            cut.SetReversedCutDirection(reversed_cut)
            rebuild_drawing(adapter, label=f"{label} cut reversed")
            continue
        native.Angle = float(native.Angle) + math.pi / 2.0 - math.atan2(up[1], up[0])
        rebuild_drawing(adapter, label=f"{label} turned")
    raise RuntimeError(f"{label} does not print +Y left and +Z up: {north!r}, {up!r}")


def _section(
    adapter: Any,
    source_model: Any,
    top: Any,
    *,
    letter: str,
    line_mm: tuple[tuple[float, float], tuple[float, float]],
    origin: tuple[float, float],
    reference: str,
    keep: dict[str, tuple[float, float]],
    caption_xy: tuple[float, float],
    label: str,
) -> tuple[Any, list[Any]]:
    """A section on the cutting line ``line_mm`` (model X, Y at Z0) across
    the plate, oriented and placed with its plane's (Y0, Z0) on ``origin``,
    its sizes imported from ``reference`` and its caption at ``caption_xy``.

    A section imports no sketch or extrusion size (farm run
    20261117T234245842Z), so each is owned by a hidden reference sketch lying
    in the cutting plane. A derived view takes that sketch as the part shows
    it when cut and selects it through its base view, so the section is cut
    and curated while the part shows it (draw_pd_platen's ``_floor_section``).
    The sketch's chords run along Z, so the top view, which keeps it shown,
    sees each one end-on."""
    (x0, y0), (x1, y1) = line_mm
    start = model_point_in_view(
        adapter, top, _metres((x0, y0, 0.0)), label=f"{label} start"
    )
    end = model_point_in_view(
        adapter, top, _metres((x1, y1, 0.0)), label=f"{label} end"
    )
    anchor_mm = (x0, 0.0, 0.0)
    with part_sketches_shown(
        adapter, source_model, (reference,), label=f"{label} reference", base_view=top
    ):
        section = create_section_view(
            adapter,
            top,
            line_start=(float(start[0]), float(start[1])),
            line_end=(float(end[0]), float(end[1])),
            view_xy=origin,
            section_label=letter,
            scale=SECTION_SCALE,
            partial=True,
            label=label,
        )
        _orient_section(adapter, section, anchor_mm, label=label)
        _place_point(adapter, section, anchor_mm, origin, label=label)
        set_hidden_lines_removed(adapter, section)
        annotations = curate_view_dimensions(
            adapter,
            section,
            keep=keep,
            view_label=label,
            dimensions_by_feature=spec.DRAWING_DIMENSIONS,
        )
    position_section_caption(adapter, section, caption_xy, label=label)
    return section, annotations


def _set_section_label_text(adapter: Any) -> None:
    """Print SECTION_LABEL_SCALE_TEXT in each section caption's scale row
    (draw_fr_harmonic_base): swDetailingSectionViewLabels_PerStandard (242)
    off, _Scale (247) the custom text (3), _CustomScale (84) the text, each
    read back before any section exists."""
    extension = _early_bound(adapter.currentModel.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceToggle(242, 0, False):
        raise RuntimeError("failed to release the standard section-label defaults")
    if not extension.SetUserPreferenceInteger(247, 0, 3):
        raise RuntimeError("failed to select custom section-label scale text")
    if not extension.SetUserPreferenceString(84, 0, SECTION_LABEL_SCALE_TEXT):
        raise RuntimeError("failed to write the section-label scale text")
    if (
        extension.GetUserPreferenceToggle(242, 0)
        or int(extension.GetUserPreferenceInteger(247, 0)) != 3
        or str(extension.GetUserPreferenceString(84, 0)) != SECTION_LABEL_SCALE_TEXT
    ):
        raise RuntimeError("native section-label scale text did not persist")


# Section B-B cuts the hub's #10-32 on its axis: SolidWorks printed its
# cosmetic thread's major Ø dashed inside the hatching (machinist review
# r23; rule 9: a section never carries hidden lines). It moves onto a
# visible thin continuous layer, the section's own thread line
# (draw_sm_knife_mount's and draw_mg_magnifying_clamp's section threads).
SECTION_THREAD_LAYER = "TAP-THREAD-SECTION"
_COSMETIC_THREAD_ANNOTATION = 1  # swAnnotationType_e.swCosmeticThread


def _show_section_cosmetic_threads(adapter: Any, view: Any, *, label: str) -> int:
    """Move ``view``'s cosmetic-thread annotations onto SECTION_THREAD_LAYER,
    created visible thin continuous; the layer state and every annotation's
    layer are read back, and a section with no thread to move fails."""
    manager = _early_bound(adapter.currentModel.GetLayerManager(), "ILayerMgr")
    layer = manager.GetLayer(SECTION_THREAD_LAYER)
    if layer is None:
        # COLORREF black, swLineCONTINUOUS (0), swLW_THIN (0).
        if int(manager.AddLayer(SECTION_THREAD_LAYER, label, 0, 0, 0)) != 1:
            raise RuntimeError(f"{label}: failed to add layer {SECTION_THREAD_LAYER}")
        layer = manager.GetLayer(SECTION_THREAD_LAYER)
    layer = _early_bound(layer, "ILayer")
    layer.Visible = True
    if not bool(layer.Visible) or int(layer.Style) != 0 or int(layer.Width) != 0:
        raise RuntimeError(
            f"{label}: layer {SECTION_THREAD_LAYER} is not visible thin continuous: "
            f"visible={layer.Visible!r}, style={layer.Style!r}, width={layer.Width!r}"
        )
    shown = 0
    for raw_annotation in _early_bound(view, "IView").GetAnnotations() or ():
        annotation = _early_bound(raw_annotation, "IAnnotation")
        if int(annotation.GetType()) != _COSMETIC_THREAD_ANNOTATION:
            continue
        annotation.Layer = SECTION_THREAD_LAYER
        if str(annotation.Layer or "") != SECTION_THREAD_LAYER:
            raise RuntimeError(f"{label}: a cosmetic thread refused its layer")
        shown += 1
    if not shown:
        raise RuntimeError(f"{label} carries no cosmetic thread; the hub tap moved?")
    rebuild_drawing(adapter, label=f"{label} cosmetic threads solid")
    _telemetry.info(f"{label}: {shown} cosmetic thread(s) on {SECTION_THREAD_LAYER}")
    return shown


def _drill_rim(
    view: Any, centre_mm: tuple[float, float], diameter_mm: float, *, label: str
) -> Any:
    """A hole's rim circle in the top view, found among the view's visible
    circles by centre and radius (draw_pd_platen's ``_front_hole_rims``: at
    1:2 a coordinate pick can take the concentric thread or counterbore)."""
    found = []
    for raw in visible_view_entities(view, 1, label=f"{label} rims"):
        edge = _early_bound(raw, "IEdge")
        raw_curve = edge.GetCurve()
        if raw_curve is None:
            continue
        curve = _early_bound(raw_curve, "ICurve")
        if not curve.IsCircle():
            continue
        params = tuple(float(value) * 1000.0 for value in curve.CircleParams)
        if (
            math.dist(params[:2], centre_mm) <= _RIM_CENTRE_TOLERANCE_MM
            and abs(params[6] - diameter_mm / 2.0) <= _RIM_RADIUS_TOLERANCE_MM
        ):
            found.append(edge)
    if len(found) != 1:
        raise RuntimeError(f"{label}: {len(found)} drill circles at {centre_mm!r}")
    return found[0]


def _rewrite_callout_definitions(
    display: Any, rewrite: Callable[[dict[int, str]], dict[int, str]]
) -> str:
    """Write a native hole callout's rewritten definitions, prove they
    persisted and return the resolved text."""
    native = _early_bound(display, "IDisplayDimension")
    definitions = {key: str(native.GetText(key) or "") for key in (5, 6, 7, 8)}
    updated = rewrite(definitions)
    for definition_part, writable_part in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition_part] != definitions[definition_part]:
            native.SetText(writable_part, updated[definition_part])
    persisted = {key: str(native.GetText(key) or "") for key in (5, 6, 7, 8)}
    if persisted != updated:
        raise RuntimeError(f"callout definitions did not persist: {persisted!r}")
    return "\n".join(str(native.GetText(key) or "") for key in (1, 2, 3, 4))


def _callout_definitions(display: Any) -> dict[int, str]:
    native = _early_bound(display, "IDisplayDimension")
    return {key: str(native.GetText(key) or "") for key in (5, 6, 7, 8)}


def _hole_callout(
    adapter: Any,
    top: Any,
    centre_mm: tuple[float, float],
    rim_dia_mm: float,
    callout_xy: tuple[float, float],
    rewrite: Callable[[dict[int, str]], dict[int, str]],
    *,
    label: str,
) -> tuple[Any, str]:
    """The native hole callout on its rim circle (Ø ``rim_dia_mm``) in the
    top view, picked on the rim's side toward ``callout_xy``, rewritten; the
    display and its resolved text."""
    centre = top_xy(*centre_mm)
    angle = math.atan2(callout_xy[1] - centre[1], callout_xy[0] - centre[0])
    rim = rim_dia_mm / 2.0 * _T
    display = add_native_hole_callout(
        adapter,
        top,
        edge_xy=(centre[0] + rim * math.cos(angle), centre[1] + rim * math.sin(angle)),
        edge=_drill_rim(top, centre_mm, rim_dia_mm, label=label),
        callout_xy=callout_xy,
        label=label,
    )
    return display, _rewrite_callout_definitions(display, rewrite)


def _table_axes(top: Any) -> tuple[Any, Any]:
    """The hole table's two axis edges: the fence face's longest visible
    straight edge (along X at Y0) and the stop face's (along Y at X0). They
    give the native table its directions only; its origin is the theoretical
    point where they meet (draw_fr_top_frame._hole_table_axes)."""
    edges = scan_view_edges(top, label="hole-table axes")

    def longest(axis: int, across: int, face: str) -> Any:
        runs = [
            item
            for item in edges.lines
            if all(
                abs(item.line[0][k] - item.line[1][k]) < 1e-6
                for k in (0, 1, 2)
                if k != axis
            )
            and abs(item.line[0][across]) < 1e-3
        ]
        if not runs:
            raise RuntimeError(f"top view shows no straight edge of the {face}")
        return max(
            runs, key=lambda item: abs(item.line[0][axis] - item.line[1][axis])
        ).edge

    return longest(0, 1, "fence face"), longest(1, 0, "stop face")


def _set_hole_precision(adapter: Any) -> None:
    """The drawing's hole precision at HOLE_TABLE_SIZE_PLACES, which the
    written SIZE column prints its diameters at (_drawing_tables)."""
    extension = _early_bound(adapter.currentModel.Extension, "IModelDocExtension")
    preference = _sw_type_info.constant("swDetailingLinearDimPrecision")
    option = _sw_type_info.constant("swDetailingHoleDimension")
    extension.SetUserPreferenceInteger(preference, option, HOLE_TABLE_SIZE_PLACES)
    actual = int(extension.GetUserPreferenceInteger(preference, option))
    if actual != HOLE_TABLE_SIZE_PLACES:
        raise RuntimeError(f"drawing hole precision reads {actual}, not {HOLE_TABLE_SIZE_PLACES}")


def _table_cells(table: Any) -> tuple[tuple[str, ...], ...]:
    return tuple(
        tuple(
            " ".join(str(table.DisplayedText2(row, column, False) or "").split())
            for column in range(int(table.ColumnCount))
        )
        for row in range(int(table.RowCount))
    )


def _bind_table_rows(table: Any) -> dict[int, int]:
    """Each data row's HOLE_TABLE_HOLES index, matched on its LOC cells'
    magnitudes: which way each native axis counts follows the edges that set
    it (draw_fr_top_frame.bind_hole_table_rows), so every row must share one
    sign per axis. No cell keeps a leading zero."""
    scale = LENGTH_UNITS[UNIT]
    cells = _table_cells(table)
    bound: dict[int, int] = {}
    negative: tuple[set[bool], set[bool]] = (set(), set())
    for row, values in enumerate(cells[1:], 1):
        x_text, y_text = values[1], values[2]
        if any(text.startswith(("0.", "-0.")) for text in (x_text, y_text)):
            raise RuntimeError(f"hole-table row {row} kept a leading zero: {values!r}")
        x, y = float(x_text) * scale, float(y_text) * scale
        matches = [
            index
            for index, (hx, hy, _mate) in enumerate(spec.HOLE_TABLE_HOLES)
            if abs(abs(x) - abs(hx)) <= 0.02 and abs(abs(y) - abs(hy)) <= 0.02
        ]
        if len(matches) != 1 or matches[0] in bound.values():
            raise RuntimeError(f"hole-table row {row} binds no one hole: {values!r}")
        bound[row] = matches[0]
        negative[0].add(x < 0.0)
        negative[1].add(y < 0.0)
    if len(bound) != len(spec.HOLE_TABLE_HOLES) or any(len(s) != 1 for s in negative):
        raise RuntimeError(f"hole table does not locate each hole once from one corner: {cells!r}")
    _telemetry.info(f"hole-table rows bound to holes: {bound!r}; cells {cells!r}")
    return bound


def _group_runs(rows: dict[int, int]) -> dict[str, tuple[int, int]]:
    """Each mate's first and last row: its tag group, contiguous in the
    table (tags letter by size, swHoleTable_AlphaNumericTags)."""
    runs: dict[str, tuple[int, int]] = {}
    for row in sorted(rows):
        mate = spec.HOLE_TABLE_HOLES[rows[row]][2]
        first, last = runs.get(mate, (row, row - 1))
        if last != row - 1:
            raise RuntimeError(f"hole-table group {mate} is not contiguous: {rows!r}")
        runs[mate] = (first, row)
    return runs


def _add_mate_column(adapter: Any, table: Any, rows: dict[int, int]) -> None:
    """Append the MATE column naming each hole's mate, size the columns and
    merge each group's SIZE again if the inserted column split it
    (draw_pd_platen_guide._restore_size_merge)."""
    if (
        table.InsertColumn2(
            _INSERT_COLUMN_AFTER, _SIZE_COLUMN, HOLE_TABLE_MATE_HEADING, 0
        )
        is not True
    ):
        raise RuntimeError("sub-plate hole table refused its MATE column")
    if table.SetColumnTitle2(_MATE_COLUMN, HOLE_TABLE_MATE_HEADING, False) is not True:
        raise RuntimeError("sub-plate MATE column title did not set")
    for row, index in rows.items():
        if table.IsCellTextEditable(row, _MATE_COLUMN) is not True:
            raise RuntimeError(f"sub-plate MATE cell at row {row} is not editable")
        table.SetText2(row, _MATE_COLUMN, False, spec.HOLE_TABLE_HOLES[index][2])
    for column, width in HOLE_TABLE_COLUMN_WIDTHS.items():
        actual = float(table.SetColumnWidth(column, width, _TABLE_SIZE_CAN_CHANGE))
        if abs(actual - width) > 1e-6:
            raise RuntimeError(f"hole-table column {column} width did not persist: {actual!r}")
    for mate, (first, last) in _group_runs(rows).items():
        followers = set(range(first + 1, last + 1))
        if followers and not followers <= merged_rows(table, _SIZE_COLUMN):
            if not table.MergeCells(first, _SIZE_COLUMN, last, _SIZE_COLUMN):
                raise RuntimeError(f"hole-table {mate} SIZE rows did not merge again")
    rebuild_drawing(adapter, label="sub-plate hole-table mate")


def _set_origin_arrows(adapter: Any, table: Any, corner_xy: tuple[float, float]) -> None:
    """Set the hole table's origin mark's arrow tips (HOLE_TABLE_ORIGIN_*)
    about the corner and read the mark back (draw_fr_top_frame
    _set_table_origin_arrows): the mark on the corner, the X arrow level
    under it running right from its ordinate, the Y arrow plumb left of it
    running up from its ordinate."""
    feature = _early_bound(_early_bound(table, "IHoleTableAnnotation").HoleTable, "IHoleTable")
    origin = _early_bound(feature.DatumOrigin, "IDatumOrigin")
    annotation = _early_bound(origin.GetAnnotation(), "IAnnotation")
    position = tuple(float(value) for value in annotation.GetPosition() or ())
    if len(position) < 2 or math.dist(position[:2], corner_xy) > 0.0001:
        raise RuntimeError(f"sub-plate origin mark stands at {position!r}, not on {corner_xy!r}")
    ox, oy = corner_xy
    (x_length, x_offset), (y_length, y_offset) = (
        HOLE_TABLE_ORIGIN_X_ARROW,
        HOLE_TABLE_ORIGIN_Y_ARROW,
    )
    tips = [ox + x_length, oy - x_offset, ox - y_offset, oy + y_length]
    if origin.SetAxisPoints(double_array(tips)) is not True:
        raise RuntimeError(f"sub-plate origin mark refused its arrow tips {tips!r}")
    rebuild_drawing(adapter, label="sub-plate origin arrows")
    axis = [float(value) for value in origin.GetAxisPoints2() or ()]
    _telemetry.info(f"sub-plate origin mark axis points: {axis!r}")
    if len(axis) != 8:
        raise RuntimeError(f"sub-plate origin mark reads {axis!r}")
    x_start, x_tip, y_start, y_tip = axis[0:2], axis[2:4], axis[4:6], axis[6:8]
    expected = {
        "X tip": (x_tip, (ox + x_length, oy - x_offset)),
        "Y tip": (y_tip, (ox - y_offset, oy + y_length)),
        "X start": ((x_start[1],), (oy - x_offset,)),
        "Y start": ((y_start[0],), (ox - y_offset,)),
    }
    for name, (got, want) in expected.items():
        if any(abs(g - w) > 0.0001 for g, w in zip(got, want)):
            raise RuntimeError(f"sub-plate origin {name} reads {got!r}, not {want!r}")
    if not (
        ox - 0.001 <= x_start[0] < ox + x_length / 2.0
        and oy - 0.001 <= y_start[1] < oy + y_length / 2.0
    ):
        raise RuntimeError(f"sub-plate origin arrows do not start at the corner: {axis!r}")


def _even_rows(adapter: Any, table: Any) -> None:
    """Every row at the lowest height the table holds for all of them: each
    set to the shortest native row's, read back (a merged SIZE block's first
    row keeps its two lines' height: farm run r5, 6.73 of 5.75 mm), then
    all set to the tallest readback and read back again, no taller than the
    layout's HOLE_TABLE_ROW_MAX."""
    count = int(table.RowCount)
    native = [float(table.GetRowHeight(row)) for row in range(count)]
    for row in range(count):
        table.SetRowHeight(row, min(native), _TABLE_SIZE_CAN_CHANGE)
    rebuild_drawing(adapter, label="sub-plate hole-table rows")
    held = [float(table.GetRowHeight(row)) for row in range(count)]
    height = max(held)
    for row in range(count):
        table.SetRowHeight(row, height, _TABLE_SIZE_CAN_CHANGE)
    rebuild_drawing(adapter, label="sub-plate hole-table rows even")
    actual = [float(table.GetRowHeight(row)) for row in range(count)]
    if any(abs(value - height) > 1e-6 for value in actual) or height > HOLE_TABLE_ROW_MAX + 1e-6:
        raise RuntimeError(
            f"sub-plate hole-table rows {[round(v * 1000.0, 2) for v in actual]!r} mm, "
            f"not all {height * 1000.0:.2f} within {HOLE_TABLE_ROW_MAX * 1000.0:.2f}"
        )
    _telemetry.info(
        f"sub-plate hole-table rows {[round(v * 1000.0, 2) for v in native]!r} mm native, "
        f"{[round(v * 1000.0, 2) for v in held]!r} at the shortest, all set to {height * 1000.0:.2f}"
    )


_THREAD_CLASS = re.compile(r"\s*-\s*(\d[AB])(?=\s|$)")
_DEPTH_THIRD_ZERO = re.compile(r"(<HOLE-DEPTH>\s*\d*\.\d\d)0(?!\d)")


def size_text(text: str) -> str:
    """A SIZE cell's text as the sheet prints it: a depth at two places (the
    reliefs' .12: the table's one hole precision would print .120, a band
    nothing needs), and without its thread's class: the title block's
    THREADS CLASS 2B says it once for the sheet ([dwg.spec.title-block]; the
    clamp taps' callout dropped it the same way before the table). Any other
    class is not the default and stays a failure, not a deletion."""
    classes = _THREAD_CLASS.findall(text)
    if any(thread_class != "2B" for thread_class in classes):
        raise RuntimeError(f"hole-table SIZE {text!r} names a class other than 2B")
    text = _THREAD_CLASS.sub("", text)
    return _DEPTH_THIRD_ZERO.sub(r"\1", text)


def _tidy_sizes(adapter: Any, table: Any, rows: dict[int, int]) -> None:
    """Each group's SIZE cell rewritten as size_text prints it."""
    for mate, (first, _last) in _group_runs(rows).items():
        text = str(table.Text2(first, _SIZE_COLUMN, False) or "")
        printed = size_text(text)
        if printed == text:
            continue
        if table.IsCellTextEditable(first, _SIZE_COLUMN) is not True:
            raise RuntimeError(f"hole-table {mate} SIZE cell is not editable")
        table.SetText2(first, _SIZE_COLUMN, False, printed)
    rebuild_drawing(adapter, label="sub-plate hole-table sizes")


def _check_hole_table(table: Any, rows: dict[int, int]) -> None:
    """After the rebuild, every printed cell read back: the header; each
    group's tags on one letter, its one SIZE naming its size and no thread
    class, every row its mate; the rows still bound to their holes."""
    cells = _table_cells(table)
    if tuple(cell.upper() for cell in cells[0]) != HOLE_TABLE_HEADER:
        raise RuntimeError(f"sub-plate hole-table header reads {cells[0]!r}")
    if _bind_table_rows(table) != rows:
        raise RuntimeError(f"sub-plate hole-table rows moved: {cells!r}")
    for mate, (first, last) in _group_runs(rows).items():
        group = cells[first : last + 1]
        letters = {row[0].rstrip("0123456789") for row in group}
        sizes = {row[_SIZE_COLUMN] for row in group} - {""}
        if (
            len(letters) != 1
            or len(sizes) != 1
            or HOLE_TABLE_SIZES[mate] not in next(iter(sizes))
            or "2B" in next(iter(sizes))
            or (mate == spec.STRAP_NUMBER and not RELIEF_DEPTH.search(next(iter(sizes))))
            or {row[_MATE_COLUMN] for row in group} != {mate}
        ):
            raise RuntimeError(f"sub-plate hole-table group {mate} reads {group!r}")
    _telemetry.info(f"sub-plate hole-table cells: {cells!r}")


def _place_hole_tags(top: Any, table: Any, rows: dict[int, int]) -> None:
    """Move each native hole tag to hole_tag_xy on a leader to its hole
    (draw_pd_platen_guide._place_hole_tags)."""
    cells = _table_cells(table)
    holes = {cells[row][0]: index for row, index in rows.items()}
    moved: set[str] = set()
    for raw in _early_bound(top, "IView").GetAnnotations() or ():
        annotation = _early_bound(raw, "IAnnotation")
        if int(annotation.GetType()) != 6:  # swNote
            continue
        note = _early_bound(annotation.GetSpecificAnnotation(), "INote")
        tag = str(note.GetText()).strip()
        if tag not in holes:
            continue
        if tag in moved:
            raise RuntimeError(f"duplicate native hole tag {tag}")
        index = holes[tag]
        x, y, _mate = spec.HOLE_TABLE_HOLES[index]
        hole = top_xy(x, y)
        if annotation.SetLeader3(1, 0, True, False, False, False) != 0:
            raise RuntimeError(f"failed to give native hole tag {tag} a leader")
        if not annotation.SetPosition2(*hole_tag_xy(index), 0.0):
            raise RuntimeError(f"failed to reposition native hole tag {tag}")
        points = tuple(float(v) for v in annotation.GetLeaderPointsAtIndex(0) or ())
        if len(points) < 6 or math.dist(points[-3:-1], hole) > (
            HOLE_TABLE_DIAS[index] / 2.0 * _T + 0.0005
        ):
            raise RuntimeError(f"native hole tag {tag} leader misses its hole: {points!r}")
        moved.add(tag)
    if moved != set(holes):
        raise RuntimeError(f"hole tags not found on the top view: {sorted(set(holes) - moved)}")
    _telemetry.info(f"hole tags placed beside their holes: {sorted(moved)}")


def _hole_table(adapter: Any, top: Any) -> Any:
    """The tagged hole table for HOLE_TABLE_HOLES from the stop and fence
    faces' corner (a view-owned theoretical point, draw_fr_top_frame), each
    hole picked by its rim, the MATE column added and every cell read back,
    the tags beside their holes."""
    label = "sub-plate holes"
    # The model's origin (X0 Y0) projected through the view, not its
    # placement's nominal: a view placed within _place_point's 0.1 mm would
    # shift every LOC from it (draw_fr_top_frame._socket_hole_table).
    corner = model_point_in_view(adapter, top, (0.0, 0.0, 0.0), label="hole-table origin")
    (corner_sketch,) = sheet_to_sketch(adapter, top, [corner])
    origin = create_view_theoretical_datum(
        adapter,
        top,
        point_xy=(corner_sketch[0], corner_sketch[1]),
        label="stop and fence faces' corner",
    )
    rims = []
    points = []
    for (x, y, _mate), dia in zip(spec.HOLE_TABLE_HOLES, HOLE_TABLE_DIAS, strict=True):
        rims.append(_drill_rim(top, (x, y), dia, label=f"hole-table hole at X {x:g}"))
        cx, cy = top_xy(x, y)
        points.append((cx + dia / 2.0 * _T, cy))
    _set_hole_precision(adapter)
    drop_hole_table_leading_zeros(adapter)
    table = insert_hole_table(
        adapter,
        top,
        datum_xy=corner,
        hole_points=tuple(points),
        hole_entities=tuple(rims),
        datum_point=origin,
        datum_axes=_table_axes(top),
        anchor_xy=HOLE_TABLE_ANCHOR,
        basic_locations=False,
        label=label,
        unit=UNIT,
        location_places=spec.HOLE_TABLE_PLACES,
        combine_same_size=True,
    )
    table = _early_bound(table, "ITableAnnotation")
    rows = _bind_table_rows(table)
    _set_origin_arrows(adapter, table, corner)
    _add_mate_column(adapter, table, rows)
    _tidy_sizes(adapter, table, rows)
    _even_rows(adapter, table)
    _check_hole_table(table, rows)
    _place_hole_tags(top, table, rows)
    rebuild_drawing(adapter, label="sub-plate hole tags")
    return table


def _arrows_inside(raw: Any, label: str) -> None:
    """Put a dimension's arrows inside its extension lines and read it back.
    Outside, the hub's Y drew its upper arrow's tail up to the back edge's
    extension line, and three of three reviewers read the 1.000 from the back
    edge, not the fence face (farm run 20261222T061451396Z)."""
    annotation = _early_bound(raw, "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    display.ArrowSide = _ARROWS_INSIDE
    if int(display.ArrowSide) != _ARROWS_INSIDE:
        raise RuntimeError(f"{label} refused its arrows inside")


def _hub_hole_callout(adapter: Any, top: Any) -> str:
    """The hub hole's callout on its counterbore's rim: drill, thread,
    counterbore and depth, the shortfall (hub_hole_definitions), each size a
    native variable at three places (hub_hole_precision)."""
    label = "hub hole"
    display, resolved = _hole_callout(
        adapter,
        top,
        HUB_TAP_CENTRE_MM,
        spec.HUB_CBORE_DIA,
        HUB_TAP_CALLOUT_XY,
        hub_hole_definitions,
        label=label,
    )
    if resolved.count(DRILL_PROCESS) != 1 or any(
        row not in resolved
        for row in (
            spec.HUB_THREAD_ROW,
            HUB_NOTE_FLAG,
            spec.HUB_ENGAGEMENT_STATEMENT,
        )
    ):
        raise RuntimeError(f"{label} callout text did not resolve: {resolved!r}")
    set_hole_callout_precision(
        display, hub_hole_precision(_callout_definitions(display)), label=label
    )
    return resolved


def _add_pocket_centering_dimension(adapter: Any, top: Any) -> Any:
    """Add the native horizontal X-centering dimension (4X .28) from pocket 2's
    left wall to clamp tap 2's axis, anchored to the hole's centre and verified
    against the spec's half-pocket length and two-place document default."""
    label = "pocket X centering"
    edges = scan_view_edges(top, label=label)
    station = _STATIONS[1]
    half = spec.POCKET_LENGTH / 2.0
    mid_y = (spec.POCKET_BACK_WALL_Y + spec.POCKET_NEAR_WALL_Y) / 2.0
    left_wall = edges.exact_line_through(
        (station - half, mid_y, spec.PLATE_TOP_Z), label="pocket 2 left wall"
    ).edge
    tap_rim = edges.circle_at(
        (station, spec.CLAMP_SCREW_Y, spec.POCKET_FLOOR_Z),
        spec.CLAMP_TAP_DRILL / 2.0,
        axis=(0.0, 0.0, 1.0),
        label="clamp tap 2 rim",
    ).edge
    draw = adapter.currentModel
    if not _early_bound(draw, "IDrawingDoc").ActivateView(view_name(adapter, top)):
        raise RuntimeError(f"failed to activate top view for {label}")
    draw.ClearSelection2(True)
    manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    for append, raw_entity in ((False, left_wall), (True, tap_rim)):
        data = manager.CreateSelectData()
        data.View = top
        if not _early_bound(raw_entity, "IEntity").Select4(append, data):
            raise RuntimeError(f"failed to select {label} entity")
    if int(manager.GetSelectedObjectCount2(-1)) != 2:
        raise RuntimeError(f"{label}: selection did not hold wall and tap rim")
    raw_dim = draw.AddHorizontalDimension2(*POCKET_CENTERING_XY, 0.0)
    draw.ClearSelection2(True)
    if raw_dim is None:
        raise RuntimeError(f"failed to add {label} dimension")
    display = _early_bound(raw_dim, "IDisplayDimension")
    set_arc_endpoints_to_center(adapter, display, label=label)
    measured = (
        abs(float(_early_bound(display.GetDimension2(0), "IDimension").SystemValue))
        * 1000.0
    )
    if abs(measured - half) > 1e-3:
        raise RuntimeError(f"{label} measures {measured:.4f} mm, not {half:.4f} mm")
    primary = int(display.GetPrimaryPrecision2())
    printed_places = primary
    # swPrecisionFollowsDocumentSetting = -2: read doc default
    # (swDetailingLinearDimPrecision = 24, swDetailingLinearDimension = 206).
    if primary == -2:
        extension = _early_bound(draw.Extension, "IModelDocExtension")
        printed_places = int(extension.GetUserPreferenceInteger(24, 206))
    if printed_places != POCKET_CENTERING_PLACES:
        raise RuntimeError(
            f"{label} prints {printed_places} places (primary {primary}), "
            f"not {POCKET_CENTERING_PLACES}"
        )
    # swDimensionTextPrefix = 1
    display.SetText(1, POCKET_CENTERING_PREFIX)
    if str(display.GetText(1) or "") != POCKET_CENTERING_PREFIX:
        raise RuntimeError(f"{label} prefix {POCKET_CENTERING_PREFIX!r} did not persist")
    annotation = _early_bound(display.GetAnnotation(), "IAnnotation")
    if bool(annotation.IsDangling()):
        raise RuntimeError(f"{label} dimension is dangling")
    _telemetry.info(f"{label}: {POCKET_CENTERING_PREFIX}{measured:.3f} mm")
    return display


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source sub-plate missing: {SOURCE}")
    check("open sub-plate", adapter.open_model(str(SOURCE)))
    source_model = adapter.currentModel
    required = ("Number", "Material Specification", "Finish", "Quantity")
    read_required_properties(
        adapter.currentModel,
        ("Revision", "Title", *required, "Isometric View Note"),
        required=required,
    )
    drawing, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=UNIT,
    )
    stamp_drawing_summary(
        adapter,
        drawing,
        {
            0: "Rocker Strap Sub-Plate Drawing",
            1: "Harmonic Analyzer shop tooling drawing",
            2: "Harmonic Analyzer Project",
            3: "sub-plate for the rocker strap MHA-CH-13; MHA-CH-13-TL-01",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    _set_section_label_text(adapter)
    top = place_view(adapter, str(SOURCE), "*Front", *TOP_ORIGIN, scale=TOP_SCALE)
    _check_top_view(adapter, top)
    _place_point(adapter, top, (0.0, 0.0, 0.0), TOP_ORIGIN, label="top view")
    set_hidden_lines_removed(adapter, top)
    annotations: list[Any] = curate_view_dimensions(
        adapter,
        top,
        keep=TOP_KEEP,
        view_label="top view",
        dimensions_by_feature=spec.DRAWING_DIMENSIONS,
    )
    section_a, section_a_dims = _section(
        adapter,
        source_model,
        top,
        letter="A",
        line_mm=SECTION_A_LINE,
        origin=SECTION_A_ORIGIN,
        reference=spec.SECTION_A_REFERENCE,
        keep=SECTION_A_KEEP,
        caption_xy=SECTION_A_CAPTION_XY,
        label="section A-A",
    )
    section_b, section_b_dims = _section(
        adapter,
        source_model,
        top,
        letter="B",
        line_mm=SECTION_B_LINE,
        origin=SECTION_B_ORIGIN,
        reference=spec.SECTION_B_REFERENCE,
        keep=SECTION_B_KEEP,
        caption_xy=SECTION_B_CAPTION_XY,
        label="section B-B",
    )
    annotations += section_a_dims + section_b_dims
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    # The iso too (draw_dt_cone_tip_gear_tl_cutter_bar): from HLR the shaded
    # display really changes and the taps' cosmetic threads take precision.
    set_hidden_lines_removed(adapter, iso)
    printed = sorted(dimension_name(adapter, annotation) for annotation in annotations)
    if printed != sorted(sheet_dimension_names()):
        raise RuntimeError(
            f"sheet prints {printed}, the part marks {sorted(sheet_dimension_names())}"
        )
    assert_imported_precision(adapter, annotations, spec.DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, annotations, spec.DIMENSION_CALLOUTS)
    (hub_y,) = (a for a in annotations if dimension_name(adapter, a) == "HubY")
    _arrows_inside(hub_y, "HubY")

    adapter.currentModel.GraphicsRedraw2()
    _hub_hole_callout(adapter, top)
    _add_pocket_centering_dimension(adapter, top)
    _hole_table(adapter, top)
    add_leader_note(
        adapter, spec.FENCE_ROOT_NOTE, text_xy=FENCE_ROOT_NOTE_XY,
        attach_xy=FENCE_ROOT_TIP, view=section_a, label="fence root limit",
    )
    add_leader_note(
        adapter, spec.STOP_ROOT_NOTE, text_xy=STOP_ROOT_NOTE_XY,
        attach_xy=STOP_ROOT_TIP, view=top, label="stop root limit",
    )
    for view in (top, section_a, section_b):
        set_hidden_lines_removed(adapter, view)
    _show_section_cosmetic_threads(adapter, section_b, label="section B-B")

    drawing.ClearSelection2(True)
    _early_bound(drawing, "IDrawingDoc").EditSheet()
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    if add_note(adapter, spec.POCKET_SEAT_NOTE, *POCKET_SEAT_NOTE_XY) is None:
        raise RuntimeError("failed to create the pocket seat note")
    if add_note(adapter, HUB_NOTE, *HUB_NOTE_XY) is None:
        raise RuntimeError("failed to create the hub hole note")
    # Each thread is stated once, on its native callout: the "Tapped Hole"
    # labels on the cosmetic threads (SolidWorks' on the clamp taps, the hub
    # thread's own spec.HUB_THREAD_LABEL) go, and the final sweep fails on
    # any that appear later (draw_dt_cone_tip_gear_tl_cutter_bar).
    import_cosmetic_threads(adapter, iso)
    removed_tap_labels = remove_notes_matching(adapter, "Tapped Hole")
    _telemetry.info(f"removed {removed_tap_labels} automatic tapped-hole label(s)")
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Rocker Strap Sub-Plate Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        redundant_note_substrings=("Tapped Hole",),
        expected_redundant_notes=0,
        # The hub counterbore's Ø and depth, under the numbered notes.
        wizard_pocket_note_xy={"Sheet1": (0.0771, 0.0204)},
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

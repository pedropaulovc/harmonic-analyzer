r"""Create the fitting sheets for the rocker-strap sub-plate fixture (MHA-CH-13-TL-00).

Shop fixture (owner ask 2026-11-17; ``ch_rocker_strap_tl_fixture_spec``).
Sheet 1: the top view in Setup 2 (items 2 and 4 off, exposing the central hub
counterbore and tapped hole) with the strap blank in phantom, X-Y-Z axis triad,
X0/Y0/Z0 origin marks, feature leaders, S1-S3 setting annotations, and balloons
for items 1 and 3; the shaded isometric in Setup 3 (item 3 off) with balloons
for items 2 and 4; the setting table (S1-S3); the parts list; and the once-per-
fixture fitting steps (vise, plate-top and fence sweeps, work zero, clamps).
Sheet 2: the shaded exploded isometric view (rule 22) at 3:4, one isolated view
per item family exploded along +Z with explode centrelines and numbered BOM
balloons 1-4 landing on visible faces; the screw schedule; and each blank's
Setup 2 and Setup 3 steps. Poses, items and the sheet words come from the spec;
this recipe only lays the sheets out and never edits the source assembly.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Callable
from typing import Any

import _telemetry
import ch_rocker_strap_tl_fixture_spec as spec
from _check import check
from _com import _early_bound
from _drawing_balloon_display import rendered_balloon_circle
from _drawing_balloons import (
    BalloonAnchor,
    BalloonLanding,
    add_component_bom_balloons,
    assert_balloon_landings,
    isolate_drawing_view_components,
)
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    set_high_quality_shaded_with_edges,
)
from _drawing_leader_notes import add_leader_note
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sheets import create_blank_drawing_sheets
from _drawing_tables import bom_row_identities, insert_bom_table
from _drawing_types import DrawingLayout
from _drawing_view_configuration import (
    ViewRole,
    apply_view_configuration,
    assert_full_detail_view,
)
from _drawing_view_display import set_hidden_lines_removed
from _general_table import (
    TABLE_TITLE_DROP,
    insert_general_table,
    table_column_widths as general_table_column_widths,
)
from _machinist_review_mode import MachinistReviewMode
from _session import run_build
from _transgear_zone_line import (
    CENTER_LINE_STYLE,
    CENTER_LINE_WEIGHT,
    require_placed,
    sketch_lines,
)
from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import add_note, place_view

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE
SPEC = DRAWINGS_BY_NAME["ch_rocker_strap_tl_fixture_assembly"]
ARTIFACT_STEM = SPEC.artifact_stem
SOURCE = SPEC.source
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
if SPEC.layout is not DrawingLayout.LANDSCAPE:
    raise AssertionError("the strap-fixture sheets must remain landscape")

DRAWING_NUMBER = spec.DRAWING_NUMBER
# Sheet 1 at 1:2, so the 13 in plate, its Setup 3 isometric and its setting
# table fit the left half; sheet 2's exploded isometric at 3:4, so the top
# face, fence, end stop, pockets, hub counterbore, washer face and clamp
# clamping-edge orientation read directly from shaded 3D geometry.
SHEET_NAMES = ("ASSEMBLY", "EXPLODED VIEW")
SHEET_SCALE = (1.0, 2.0)
EXPLODED_SCALE = (3.0, 4.0)
SHEET_LAYOUTS = {name: DrawingLayout.LANDSCAPE for name in SHEET_NAMES}
SHEET_SCALES = {SHEET_NAMES[0]: SHEET_SCALE, SHEET_NAMES[1]: EXPLODED_SCALE}
PLAN_SCALE = (1, 2)
ISO_SCALE = (1, 2)
_S1 = PLAN_SCALE[0] / PLAN_SCALE[1] / 1000.0

BOM_COMPONENTS = spec.BOM_ORDER
BOM_ITEMS = spec.BOM_ITEMS
PLATE, WASHER, CLAMP, SCREW = BOM_COMPONENTS
SETUP2_VISIBLE = frozenset({PLATE, CLAMP})
SETUP3_VISIBLE = frozenset({PLATE, WASHER, SCREW})

# --- Sheet 1 (sheet metres) -----------------------------------------------------
# Top view (Setup 2: items 2 & 4 off) top-left at X0 end-stop, Y0 fence; shaded
# isometric (Setup 3: item 3 off) below it; setting table bottom-left. Fitting
# steps sit top-right; parts list sits below them above the title block.
PLAN_ORIGIN = (0.056, 0.228)
PLAN_CAPTION = "TOP VIEW - SETUP 2 (ITEMS 2, 4 OFF)"
PLAN_CAPTION_XY = (0.017, 0.264)
ISO_CENTER = (0.095, 0.116)
ISO_POINT_MM = (spec.plate.HUB_X, spec.plate.HUB_Y, 0.0)
ISO_CAPTION = "ISOMETRIC VIEW - SETUP 3 (ITEM 3 OFF)"
ISO_CAPTION_XY = (0.017, 0.078)
STEPS_XY = (0.238, 0.264)
BOM_ANCHOR = (0.198, 0.144)
BOM_HEIGHT = 0.0665  # measured native parts list height
SETTING_TABLE_XY = (0.017, 0.056)
SETTING_TABLE_ROW_HEIGHT = 0.005556
TABLE_XY = (0.017, 0.050)  # sheet 2 screw schedule title's top left
TABLE_CHAR_WIDTH = 0.0028
TABLE_CELL_PAD = 0.003
TABLE_ROW_HEIGHT = 0.0055
TABLE_TITLE_GAP = 0.0015
SHEET_CLEARANCE = 0.003  # visible air at the border and the title block
SHEET_INNER_LEFT = 0.0127
SHEET_INNER_BOTTOM = 0.0127
SHEET_INNER_RIGHT = 0.4191
TITLE_BLOCK_LEFT = 0.216
TITLE_BLOCK_TOP = 0.066
BALLOON_MARGIN = 0.012
CHAR_WIDTH = 0.00255  # default-format note text, per character
LINE_PITCH = 0.0046

SCREW_TABLE_ROWS: tuple[tuple[str, ...], ...] = spec.SCREW_TABLE_ROWS
SETTING_TABLE_ROWS: tuple[tuple[str, ...], ...] = spec.SETTING_TABLE_ROWS


def table_column_widths(
    header: tuple[str, ...], rows: tuple[tuple[str, ...], ...]
) -> tuple[float, ...]:
    """Each general-table column cut to its longest cell (metres)."""
    return tuple(
        max(len(text) for text in column) * TABLE_CHAR_WIDTH + TABLE_CELL_PAD
        for column in zip(header, *rows, strict=True)
    )


def screw_table_box() -> tuple[float, float, float, float]:
    """The screw schedule's planned box (x0, y0, x1, y1) under its title."""
    x, top = TABLE_XY
    top -= len(spec.SCREW_TABLE_TITLE.splitlines()) * LINE_PITCH + TABLE_TITLE_GAP
    widths = table_column_widths(spec.SCREW_TABLE_HEADER, SCREW_TABLE_ROWS)
    height = (len(SCREW_TABLE_ROWS) + 1) * TABLE_ROW_HEIGHT
    return (x, top - height, x + sum(widths), top)


def setting_table_box() -> tuple[float, float, float, float]:
    """Sheet 1's setting table planned box (x0, y0, x1, y1) under its title."""
    x, top = SETTING_TABLE_XY
    table_top = top - TABLE_TITLE_DROP
    widths = general_table_column_widths(spec.SETTING_TABLE_HEADER, SETTING_TABLE_ROWS)
    height = (len(SETTING_TABLE_ROWS) + 1) * SETTING_TABLE_ROW_HEIGHT
    return (x, table_top - height, x + sum(widths), table_top)


_planned = screw_table_box()
if _planned[2] > TITLE_BLOCK_LEFT - SHEET_CLEARANCE:
    raise AssertionError("the screw schedule runs into the title block")
if _planned[1] < SHEET_INNER_BOTTOM + SHEET_CLEARANCE:
    raise AssertionError("the screw schedule runs past the bottom border")
_setting_planned = setting_table_box()
if _setting_planned[2] > TITLE_BLOCK_LEFT - SHEET_CLEARANCE:
    raise AssertionError("the setting table runs into the title block")
if _setting_planned[1] < SHEET_INNER_BOTTOM + SHEET_CLEARANCE:
    raise AssertionError("the setting table runs past the bottom border")
_steps_bottom = STEPS_XY[1] - len(spec.ASSEMBLY_STEPS.splitlines()) * LINE_PITCH
if _steps_bottom < BOM_ANCHOR[1] + 2.0 * SHEET_CLEARANCE:
    raise AssertionError("the fitting steps run into the parts list")
if BOM_ANCHOR[1] - BOM_HEIGHT < TITLE_BLOCK_TOP + SHEET_CLEARANCE:
    raise AssertionError("the parts list runs into the title block")
_plan_right = PLAN_ORIGIN[0] + spec.plate.RIGHT_END_X * _S1
if STEPS_XY[0] < _plan_right + 0.010:
    raise AssertionError("the fitting steps crowd the plan view")
if STEPS_XY[0] + spec.STEP_WIDTH * CHAR_WIDTH > SHEET_INNER_RIGHT - SHEET_CLEARANCE:
    raise AssertionError("the fitting steps run past the right border")

# --- X-Y-Z axis triad on Sheet 1's top view -------------------------------------
# Thin solid black arrows (+X right, +Y up, +Z out-of-page circle-and-dot) in
# the plan view's sketch, upper-left of the plate and clear of Item 3's balloon.
SOLID_STYLE, SOLID_WIDTH = 0, 0
TRIAD_ORIGIN = (0.022, 0.236)
TRIAD_ARM = 0.012
TRIAD_HEAD = 0.0022
TRIAD_Z_RADIUS = 0.0013
TRIAD_LABELS: tuple[tuple[str, tuple[float, float]], ...] = (
    ("+X", (TRIAD_ORIGIN[0] + TRIAD_ARM + 0.002, TRIAD_ORIGIN[1] + 0.0023)),
    ("+Y", (TRIAD_ORIGIN[0] - 0.0025, TRIAD_ORIGIN[1] + TRIAD_ARM + 0.007)),
    ("+Z UP", (TRIAD_ORIGIN[0] - 0.006, TRIAD_ORIGIN[1] - 0.0045)),
)


def triad_segments() -> dict[str, tuple[tuple[float, float], tuple[float, float]]]:
    """Sheet-metre segments for the X-Y-Z axis triad beside Sheet 1's top view."""
    ox, oy = TRIAD_ORIGIN
    x_tip = (ox + TRIAD_ARM, oy)
    y_tip = (ox, oy + TRIAD_ARM)
    head_dx = TRIAD_HEAD * math.cos(math.radians(25.0))
    head_dy = TRIAD_HEAD * math.sin(math.radians(25.0))
    segments: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {
        "x_shaft": ((ox + TRIAD_Z_RADIUS, oy), x_tip),
        "x_head_up": (x_tip, (x_tip[0] - head_dx, x_tip[1] + head_dy)),
        "x_head_dn": (x_tip, (x_tip[0] - head_dx, x_tip[1] - head_dy)),
        "y_shaft": ((ox, oy + TRIAD_Z_RADIUS), y_tip),
        "y_head_l": (y_tip, (y_tip[0] - head_dy, y_tip[1] - head_dx)),
        "y_head_r": (y_tip, (y_tip[0] + head_dy, y_tip[1] - head_dx)),
        "z_dot_h": ((ox - 0.00035, oy), (ox + 0.00035, oy)),
        "z_dot_v": ((ox, oy - 0.00035), (ox, oy + 0.00035)),
    }
    sides = 8
    for index in range(sides):
        a0 = 2.0 * math.pi * index / sides
        a1 = 2.0 * math.pi * (index + 1) / sides
        segments[f"z_ring_{index}"] = (
            (ox + TRIAD_Z_RADIUS * math.cos(a0), oy + TRIAD_Z_RADIUS * math.sin(a0)),
            (ox + TRIAD_Z_RADIUS * math.cos(a1), oy + TRIAD_Z_RADIUS * math.sin(a1)),
        )
    return segments


# --- The strap blank in phantom (spec.BLANK_*) ----------------------------------
# Drawn in the plan view's own sketch as the arbor kit draws its blank (thin
# phantom, swLineStyles_e 2 / swLineWeights_e 0): its outline on the plate
# top, its back edge on the fence face, its left end on the end-stop face.
PHANTOM_STYLE, PHANTOM_WIDTH = 2, 0
Point3 = tuple[float, float, float]
_BZ = spec.BLANK_TOP_Z
BLANK_OUTLINE: dict[str, tuple[Point3, Point3]] = {
    "back": ((0.0, 0.0, _BZ), (spec.BLANK_LENGTH, 0.0, _BZ)),
    "front": (
        (0.0, -spec.BLANK_WIDTH, _BZ),
        (spec.BLANK_LENGTH, -spec.BLANK_WIDTH, _BZ),
    ),
    "left": ((0.0, 0.0, _BZ), (0.0, -spec.BLANK_WIDTH, _BZ)),
    "right": (
        (spec.BLANK_LENGTH, 0.0, _BZ),
        (spec.BLANK_LENGTH, -spec.BLANK_WIDTH, _BZ),
    ),
}
BLANK_TIP_MM: Point3 = (132.0, -spec.BLANK_WIDTH, _BZ)
BLANK_LABEL_XY = (0.068, 0.184)

# --- Sheet 1 top-view datum, feature and setting callouts -----------------------
# Each entry is (key, printed text, model tip mm, text top-left sheet m).
# Each text box sits strictly to one side of its tip's X so its leader leaves
# the near edge cleanly without clipping any line of text.
# Above the plate: Z0/S1, Y0/S2 (opposite the hub), and the fence notches.
# Below the plate: X0 end-stop face, phantom blank, uncovered hub counterbore
# & tap, and S3 clamping-edge feeler no-go gap at clamp 4.
_TOP_READ = f"{spec.PLATE_TOP_READING_IN:.3f}".removeprefix("0")
_FENCE_READ = f"{spec.FENCE_READING_IN:.3f}".removeprefix("0")
_KNIFE_LEAF = f"{spec.KNIFE_GAP_MAX_IN:.3f}".removeprefix("0")
PLAN_FEATURE_NOTES: tuple[tuple[str, str, Point3, tuple[float, float]], ...] = (
    (
        "plate_top_s1",
        f"Z0: PLATE TOP\nS1: {_TOP_READ} MAX (12 IN X)",
        (80.0, -8.0, 0.0),
        (0.044, 0.253),
    ),
    (
        "fence_face_s2",
        f"Y0: FENCE FACE\nS2: {_FENCE_READ} MAX (NOTCH-NOTCH)",
        (spec.plate.HUB_X, 0.0, 0.0),
        (0.136, 0.253),
    ),
    (
        "fence_notch",
        "FENCE NOTCH (2X)",
        (310.0, 2.0, 0.0),
        (0.167, 0.264),
    ),
    (
        "end_stop_x0",
        "X0: END-STOP\nFACE",
        (0.0, -56.0, 0.0),
        (0.017, 0.184),
    ),
    (
        "hub_cbore",
        "HUB COUNTERBORE\n& #10-32 TAP",
        (spec.plate.HUB_X, spec.plate.HUB_Y - spec.plate.HUB_CBORE_DIA / 2.0, 0.0),
        (0.135, 0.184),
    ),
    (
        "clamp_gap_s3",
        f"S3: {_KNIFE_LEAF} FEELER NO-GO\nCLAMPING EDGE (4X)",
        (spec.CLAMP_POSITIONS[3][0], -spec.BLANK_WIDTH, 0.0),
        (0.1975, 0.172),
    ),
)

# --- Balloon anchors and circle placements --------------------------------------
# Sheet 1 top view (Setup 2) balloons items 1 and 3; Sheet 1 shaded isometric
# (Setup 3) balloons items 2 and 4; Sheet 2 exploded isometric balloons all
# four items 1-4 on their own visible faces.
CLAMP_RIM_DEG = -45.0


def rim_point(radius: float, z: float, degrees: float) -> Point3:
    """Part millimetres of the rim of ``radius`` at ``z``, ``degrees`` round."""
    angle = math.radians(degrees)
    return (radius * math.cos(angle), radius * math.sin(angle), z)


PLAN_ITEMS = (PLATE, CLAMP)
ISO_ITEMS = (WASHER, SCREW)
if set(PLAN_ITEMS) | set(ISO_ITEMS) != set(BOM_COMPONENTS):
    raise AssertionError("every BOM item must be ballooned on Sheet 1")

PLAN_BALLOON_ANCHORS: dict[str, BalloonAnchor] = {
    PLATE: BalloonAnchor(
        point_mm=(
            spec.plate.RIGHT_END_X,
            (spec.plate.FRONT_EDGE_Y + spec.plate.BACK_EDGE_Y) / 2.0,
            0.0,
        )
    ),
    CLAMP: BalloonAnchor(
        point_mm=rim_point(
            spec.clamp.SCREW_HEAD_DIA / 2.0 - spec.clamp.SCREW_HEAD_CHAMFER,
            spec.clamp.SCREW_HEAD_TOP_Z,
            CLAMP_RIM_DEG,
        )
    ),
}
PLAN_BALLOON_XY: dict[str, tuple[float, float]] = {
    PLATE: (0.226, 0.215),
    CLAMP: (0.036, 0.207),
}
ISO_BALLOON_ANCHORS: dict[str, BalloonAnchor] = {
    WASHER: BalloonAnchor(),
    SCREW: BalloonAnchor(),
}
ISO_BALLOON_XY: dict[str, tuple[float, float]] = {
    WASHER: (0.132, 0.140),
    SCREW: (0.056, 0.108),
}

# --- Sheet 2: shaded exploded isometric view (3:4) ------------------------------
# One 3:4 *Isometric view per item family, exploded along +Z (out of the
# pockets and hub hole, projecting down-left in SolidWorks *Isometric):
# item 1 (plate) in the upper-right showing its top face, fence, end stop,
# pockets and hub counterbore; item 3 (4X clamps) clear in front of the plate
# front edge; item 2 (washer) showing its circular seating face; item 4 (hub
# screw) aligned on the hub axis beyond the washer.
EXPLODED_ORIGIN = (0.046, 0.228)  # item 1's X0, Y0, Z0 on sheet 2 (m)
_CLAMP_DZ = 46.0
_WASHER_DZ = 78.0
_SCREW_DZ = 108.0
EXPLODE_OFFSETS_MM: dict[str, Point3] = {
    PLATE: (0.0, 0.0, 0.0),
    CLAMP: (0.0, 0.0, _CLAMP_DZ),
    WASHER: (0.0, 0.0, _WASHER_DZ),
    SCREW: (0.0, 0.0, _SCREW_DZ),
}
EXPLODED_BALLOONED: tuple[str, ...] = BOM_COMPONENTS
EXPLODED_BALLOON_ANCHORS: dict[str, BalloonAnchor] = {
    PLATE: BalloonAnchor(
        point_mm=(
            spec.plate.HUB_X + 30.0,
            spec.plate.BACK_EDGE_Y,
            spec.plate.FENCE_HEIGHT,
        )
    ),
    WASHER: BalloonAnchor(),
    CLAMP: BalloonAnchor(),
    SCREW: BalloonAnchor(),
}
EXPLODED_BALLOON_XY: dict[str, tuple[float, float]] = {
    PLATE: (0.175, 0.220),
    CLAMP: (0.022, 0.194),
    WASHER: (0.105, 0.104),
    SCREW: (0.044, 0.108),
}
EXPLODED_TRACES_MM: dict[str, tuple[Point3, Point3]] = {
    **{
        f"clamp_{index}": (
            (cx, spec.plate.CLAMP_SCREW_Y, 0.0),
            (
                cx,
                spec.plate.CLAMP_SCREW_Y,
                cz + _CLAMP_DZ - spec.clamp.SCREW_TIP_DEPTH,
            ),
        )
        for index, (cx, _cy, cz) in enumerate(spec.CLAMP_POSITIONS, start=1)
    },
    "hub_plate_to_washer": (
        (spec.plate.HUB_X, spec.plate.HUB_Y, 0.0),
        (spec.plate.HUB_X, spec.plate.HUB_Y, spec.WASHER_POSITION[2] + _WASHER_DZ),
    ),
    "hub_washer_to_screw": (
        (
            spec.plate.HUB_X,
            spec.plate.HUB_Y,
            spec.WASHER_POSITION[2] + _WASHER_DZ + spec.washer.THICKNESS,
        ),
        (
            spec.plate.HUB_X,
            spec.plate.HUB_Y,
            spec.SCREW_POSITION[2] + _SCREW_DZ - spec.HUB_SCREW_LENGTH,
        ),
    ),
}
EXPLODED_CAPTION = "\n".join(
    (
        "EXPLODED ISOMETRIC VIEW",
        "FIXTURE STEPS ON SHEET 1; EACH BLANK'S STEPS AT RIGHT",
    )
)
CAPTION_XY = (0.017, 0.264)
BLANK_STEPS_XY = (0.238, 0.264)
_blank_steps_bottom = (
    BLANK_STEPS_XY[1] - len(spec.BLANK_STEPS.splitlines()) * LINE_PITCH
)
if _blank_steps_bottom < TITLE_BLOCK_TOP + SHEET_CLEARANCE:
    raise AssertionError("each blank's steps run into the title block")
if (
    BLANK_STEPS_XY[0] + spec.STEP_WIDTH * CHAR_WIDTH
    > SHEET_INNER_RIGHT - SHEET_CLEARANCE
):
    raise AssertionError("each blank's steps run past the right border")

Box = tuple[float, float, float, float]


def _add_note(adapter: Any, text: str, xy: tuple[float, float], *, label: str) -> None:
    note = add_note(adapter, text, *xy)
    if note is None:
        raise RuntimeError(f"failed to place the strap-fixture {label}")
    printed = (
        str(_early_bound(note, "INote").GetText() or "")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    if printed != text:
        raise RuntimeError(f"strap-fixture {label} printed as {printed!r}")


def _place_setting_table(adapter: Any) -> None:
    """Sheet 1's setting table (S1-S3), read back inside the border and left
    of the title block."""
    label = "strap-fixture setting table"
    _activate_sheet(adapter, SHEET_NAMES[0])
    box = insert_general_table(
        adapter,
        title=spec.SETTING_TABLE_TITLE,
        header=spec.SETTING_TABLE_HEADER,
        rows=SETTING_TABLE_ROWS,
        top_left=SETTING_TABLE_XY,
        label=label,
    )
    if box[2] > TITLE_BLOCK_LEFT - SHEET_CLEARANCE:
        raise RuntimeError(f"{label}: runs into the title block at {box!r}")
    if box[1] < SHEET_INNER_BOTTOM + SHEET_CLEARANCE:
        raise RuntimeError(f"{label}: runs past the bottom border at {box!r}")


def _place_screw_table(adapter: Any) -> None:
    """The screw schedule's title, then its native general table under it,
    every cell read back; its read-back box must clear the border and the
    title block (draw_dt_cone_gear_tl_arbor_assembly._place_setup_table)."""
    label = "strap-fixture screw schedule"
    _activate_sheet(adapter, SHEET_NAMES[1])
    _add_note(adapter, spec.SCREW_TABLE_TITLE, TABLE_XY, label=f"{label} title")
    header, rows = spec.SCREW_TABLE_HEADER, SCREW_TABLE_ROWS
    x, _y0, _x1, top = screw_table_box()
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    # swBOMConfigurationAnchor_TopLeft = 1; no template: a plain general table.
    raw = ddoc.InsertTableAnnotation2(False, x, top, 1, "", len(rows) + 1, len(header))
    if raw is None:
        raise RuntimeError(f"{label}: InsertTableAnnotation2 returned no table")
    table = _early_bound(raw, "ITableAnnotation")
    if (int(table.RowCount), int(table.ColumnCount)) != (len(rows) + 1, len(header)):
        raise RuntimeError(
            f"{label}: table is {table.RowCount}x{table.ColumnCount}, "
            f"expected {len(rows) + 1}x{len(header)}"
        )
    for column, width in enumerate(table_column_widths(header, rows)):
        # swTableRowColChange_TableSizeCanChange = 0
        if abs(float(table.SetColumnWidth(column, width, 0)) - width) > 1e-6:
            raise RuntimeError(f"{label}: column {column} width did not persist")
    for row, cells in enumerate((header, *rows)):
        for column, text in enumerate(cells):
            table.SetText2(row, column, True, text)
            applied = str(table.DisplayedText2(row, column, True) or "")
            if applied != text:
                raise RuntimeError(
                    f"{label}: cell ({row}, {column}) reads {applied!r}, not {text!r}"
                )
    for row in range(len(rows) + 1):
        table.SetRowHeight(row, TABLE_ROW_HEIGHT, 0)
    annotation = _early_bound(table.GetAnnotation(), "IAnnotation")
    position = tuple(float(value) for value in (annotation.GetPosition() or ()))
    heights = [float(table.GetRowHeight(row)) for row in range(len(rows) + 1)]
    widths = [float(table.GetColumnWidth(column)) for column in range(len(header))]
    if len(position) != 3 or not all(
        map(math.isfinite, (*position, *heights, *widths))
    ):
        raise RuntimeError(f"{label}: table geometry is unreadable")
    box = (
        position[0],
        position[1] - sum(heights),
        position[0] + sum(widths),
        position[1],
    )
    _telemetry.event(
        "drawing.general_table",
        table=label,
        box_mm=tuple(value * 1000.0 for value in box),
        row_heights_mm=tuple(value * 1000.0 for value in heights),
        column_widths_mm=tuple(value * 1000.0 for value in widths),
    )
    if box[2] > TITLE_BLOCK_LEFT - SHEET_CLEARANCE:
        raise RuntimeError(f"{label}: runs into the title block at {box!r}")
    if box[1] < SHEET_INNER_BOTTOM + SHEET_CLEARANCE:
        raise RuntimeError(f"{label}: runs past the bottom border at {box!r}")


def _bom_items(table: Any, configuration: str) -> dict[str, str]:
    """Each family's row, read through its native components: the steps and
    the screw schedule cite the spec's item numbers, so the BOM must number
    the rows in BOM_ORDER."""
    rows = bom_row_identities(
        table,
        configuration=configuration,
        component_identities=dict(spec.COMPONENT_IDENTITIES),
    )
    printed = {stem: str(row) for stem, row in rows.items()}
    if printed != BOM_ITEMS:
        raise RuntimeError(
            f"strap-fixture BOM numbers its rows {printed!r}, not {BOM_ITEMS!r}"
        )
    return printed


def _bom_feature_name(table: Any) -> str:
    """The inserted BOM's feature name, the key other views link to it by."""
    bom = _early_bound(table, "IBomTableAnnotation")
    feature = _early_bound(bom.BomFeature, "IBomFeature")
    name = str(feature.Name or "")
    if not name:
        raise RuntimeError("strap-fixture BOM feature has no name")
    return name


def _link_view_to_bom(view: Any, bom_name: str, *, label: str) -> None:
    """Number a view's balloons from the BOM another view is the parent of,
    read back."""
    view = _early_bound(view, "IView")
    if not view.SetKeepLinkedToBOM(True, bom_name):
        raise RuntimeError(f"{label}: SetKeepLinkedToBOM({bom_name!r}) returned false")
    if (
        not bool(view.GetKeepLinkedToBOM())
        or str(view.GetKeepLinkedToBOMName() or "") != bom_name
    ):
        raise RuntimeError(f"{label}: view is not linked to BOM {bom_name!r}")


def _move_balloon(
    adapter: Any, landing: BalloonLanding, target: tuple[float, float], *, label: str
) -> None:
    """Park a balloon's circle at ``target`` (sheet m) while keeping its
    ray-proven native attachment."""
    note = _early_bound(landing.note, "INote")
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    circle_x, circle_y, _radius = rendered_balloon_circle(note, label=label)
    anchor = annotation.GetPosition()
    if anchor is None or len(anchor) < 2:
        raise RuntimeError(f"{label} has no position")
    offset = (float(anchor[0]) - circle_x, float(anchor[1]) - circle_y)
    if not annotation.SetPosition(target[0] + offset[0], target[1] + offset[1], 0.0):
        raise RuntimeError(f"failed to move the {label}")
    rebuild_drawing(adapter, label=f"move {label}")
    moved_x, moved_y, _radius = rendered_balloon_circle(note, label=label)
    if math.dist((moved_x, moved_y), target) > 0.0005:
        raise RuntimeError(
            f"{label} centred at ({moved_x * 1000.0:.1f}, {moved_y * 1000.0:.1f}) "
            f"mm, not {tuple(value * 1000.0 for value in target)}"
        )


def _move_model_point(
    adapter: Any,
    view: Any,
    point_mm: Point3,
    target: tuple[float, float],
    *,
    label: str,
) -> None:
    """Move ``view`` so the model point lands on ``target`` (sheet m)."""
    view = _early_bound(view, "IView")
    point = tuple(value / 1000.0 for value in point_mm)
    here = model_points_in_view(adapter, view, [point], label=label)[0]
    position = tuple(float(value) for value in view.Position)
    moved = [position[i] + target[i] - here[i] for i in range(2)]
    if not view.SetViewPosition(double_array(moved), False):
        raise RuntimeError(f"failed to move the {label}")
    rebuild_drawing(adapter, label=f"place {label}")
    here = model_points_in_view(adapter, view, [point], label=label)[0]
    if math.dist(here, target) > 1e-4:
        raise RuntimeError(f"{label}: origin sits at {here!r}, not {target!r}")


def _assert_at(
    adapter: Any,
    view: Any,
    point_mm: Point3,
    target: tuple[float, float],
    *,
    label: str,
) -> None:
    point = tuple(value / 1000.0 for value in point_mm)
    (here,) = model_points_in_view(adapter, view, [point], label=label)
    if math.dist(here, target) > 1e-4:
        raise RuntimeError(f"settled {label} sits at {here!r}, not {target!r}")


def _assert_orientation(
    adapter: Any, view: Any, right: Point3, up: Point3, *, label: str
) -> None:
    """The view prints model ``right`` toward sheet +x and ``up`` toward
    sheet +y."""
    origin, x_end, y_end = model_points_in_view(
        adapter,
        view,
        [
            (0.0, 0.0, 0.0),
            tuple(v / 100.0 for v in right),
            tuple(v / 100.0 for v in up),
        ],
        label=f"{label} orientation",
    )
    dx = (x_end[0] - origin[0], x_end[1] - origin[1])
    dy = (y_end[0] - origin[0], y_end[1] - origin[1])
    if dx[0] <= 0.0 or abs(dx[1]) > 1e-9 or dy[1] <= 0.0 or abs(dy[0]) > 1e-9:
        raise RuntimeError(f"{label}: prints right {dx!r} and up {dy!r}")


def _activate_sheet(adapter: Any, name: str) -> None:
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    if not ddoc.ActivateSheet(name):
        raise RuntimeError(f"failed to activate strap-fixture sheet {name!r}")
    actual = str(_early_bound(ddoc.GetCurrentSheet(), "ISheet").GetName() or "")
    if actual != name:
        raise RuntimeError(f"strap-fixture sheet is {actual!r}, expected {name!r}")


def _draw_blank(adapter: Any, view: Any) -> Callable[[], None]:
    """The strap blank's phantom outline in the plan view's sketch and its
    label; returns the settled check."""
    label = "strap-fixture blank"
    keys = list(BLANK_OUTLINE)
    sheet_points = model_points_in_view(
        adapter,
        view,
        [
            tuple(value / 1000.0 for value in point)
            for key in keys
            for point in BLANK_OUTLINE[key]
        ]
        + [tuple(value / 1000.0 for value in BLANK_TIP_MM)],
        label=f"{label} outline",
    )
    sketched = sketch_lines(
        adapter,
        view,
        {
            key: (sheet_points[2 * i], sheet_points[2 * i + 1])
            for i, key in enumerate(keys)
        },
        style=PHANTOM_STYLE,
        width=PHANTOM_WIDTH,
        label=label,
    )
    rebuild_drawing(adapter, label=label)

    def placed(stage: str) -> None:
        require_placed(
            adapter,
            sketched,
            style=PHANTOM_STYLE,
            width=PHANTOM_WIDTH,
            label=label,
            stage=stage,
        )

    placed("drawn")
    tip = sheet_points[-1]
    add_leader_note(
        adapter,
        spec.BLANK_LABEL,
        text_xy=BLANK_LABEL_XY,
        attach_xy=tip,
        label=f"{label} label",
        view=view,
    )
    return lambda: placed("settled")


def _draw_triad(adapter: Any, view: Any) -> Callable[[], None]:
    """The X-Y-Z axis triad beside Sheet 1's top view; returns the settled
    check."""
    label = "strap-fixture axis triad"
    sketched = sketch_lines(
        adapter,
        view,
        triad_segments(),
        style=SOLID_STYLE,
        width=SOLID_WIDTH,
        label=label,
    )
    rebuild_drawing(adapter, label=label)

    def placed(stage: str) -> None:
        require_placed(
            adapter,
            sketched,
            style=SOLID_STYLE,
            width=SOLID_WIDTH,
            label=label,
            stage=stage,
        )

    placed("drawn")
    _activate_sheet(adapter, SHEET_NAMES[0])
    for text, xy in TRIAD_LABELS:
        _add_note(adapter, text, xy, label=f"triad {text}")
    return lambda: placed("settled")


def _place_plan_feature_notes(adapter: Any, view: Any) -> None:
    """Datum origin marks (X0, Y0, Z0), feature leaders (fence notches, hub
    counterbore & tap) and setting references (S1-S3) on Sheet 1's top view."""
    tips = model_points_in_view(
        adapter,
        view,
        [tuple(v / 1000.0 for v in tip_mm) for _k, _t, tip_mm, _xy in PLAN_FEATURE_NOTES],
        label="strap-fixture plan feature tips",
    )
    for (key, text, _tip_mm, text_xy), tip in zip(PLAN_FEATURE_NOTES, tips, strict=True):
        add_leader_note(
            adapter,
            text,
            text_xy=text_xy,
            attach_xy=tip,
            label=f"plan feature {key}",
            view=view,
        )


def _place_sheet(adapter: Any) -> tuple[Callable[[], None], list[BalloonLanding], str]:
    """Sheet 1: Setup 2 top view, Setup 3 shaded isometric, BOM, balloons 1-4,
    triad, feature/setting callouts, setting table S1-S3, and fitting steps.
    Returns its settled check, its balloons, and the BOM's feature name."""
    plan = place_view(adapter, str(SOURCE), "*Front", *PLAN_ORIGIN, scale=PLAN_SCALE)
    set_hidden_lines_removed(adapter, plan)
    configuration = apply_view_configuration(adapter, plan, label="strap fixture plan")
    _move_model_point(
        adapter, plan, (0.0, 0.0, 0.0), PLAN_ORIGIN, label="strap-fixture plan view"
    )
    _assert_orientation(
        adapter, plan, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), label="strap-fixture plan"
    )
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    set_high_quality_shaded_with_edges(adapter, iso, label="strap fixture isometric")
    apply_view_configuration(
        adapter, iso, role=ViewRole.FULL_DETAIL, label="strap fixture *Isometric"
    )
    _move_model_point(
        adapter, iso, ISO_POINT_MM, ISO_CENTER, label="strap-fixture isometric"
    )
    assert_full_detail_view(adapter, label="strap fixture")

    # Insert the BOM on plan while all four families are visible, then isolate
    # Setup 2 (items 1 & 3) on plan and Setup 3 (items 1, 2 & 4) on iso so
    # neither view shows mutually exclusive workholding installed at once.
    table = insert_bom_table(
        adapter,
        plan,
        anchor_xy=BOM_ANCHOR,
        expected_components=BOM_COMPONENTS,
        descriptions=dict(spec.BOM_DESCRIPTIONS),
        component_identities=dict(spec.COMPONENT_IDENTITIES),
        part_number_property="Number",
        label="strap fixture",
    )
    bom_name = _bom_feature_name(table)
    plan = isolate_drawing_view_components(
        adapter, plan, visible_stems=SETUP2_VISIBLE, label="strap fixture setup 2 plan"
    )
    iso = isolate_drawing_view_components(
        adapter, iso, visible_stems=SETUP3_VISIBLE, label="strap fixture setup 3 iso"
    )
    _move_model_point(
        adapter, plan, (0.0, 0.0, 0.0), PLAN_ORIGIN, label="strap-fixture plan settled"
    )
    _move_model_point(
        adapter, iso, ISO_POINT_MM, ISO_CENTER, label="strap-fixture iso settled"
    )
    items = _bom_items(table, configuration)

    _link_view_to_bom(iso, bom_name, label="strap fixture setup 3 iso")
    plan_landings = add_component_bom_balloons(
        adapter,
        plan,
        items=tuple((stem, items[stem]) for stem in PLAN_ITEMS),
        anchors=PLAN_BALLOON_ANCHORS,
        label="strap-fixture plan balloons",
        margin=BALLOON_MARGIN,
        explode_offsets={},
    )
    for landing in plan_landings:
        _move_balloon(
            adapter,
            landing,
            PLAN_BALLOON_XY[landing.stem],
            label=f"plan balloon {landing.stem}",
        )
    iso_landings = add_component_bom_balloons(
        adapter,
        iso,
        items=tuple((stem, items[stem]) for stem in ISO_ITEMS),
        anchors=ISO_BALLOON_ANCHORS,
        label="strap-fixture iso balloons",
        margin=BALLOON_MARGIN,
        explode_offsets={},
    )
    for landing in iso_landings:
        _move_balloon(
            adapter,
            landing,
            ISO_BALLOON_XY[landing.stem],
            label=f"iso balloon {landing.stem}",
        )
    landings = [*plan_landings, *iso_landings]
    if len(landings) != len(BOM_COMPONENTS):
        raise RuntimeError(
            f"strap-fixture Sheet 1 carries {len(landings)} balloons, "
            f"expected {len(BOM_COMPONENTS)}"
        )

    blank_settled = _draw_blank(adapter, plan)
    triad_settled = _draw_triad(adapter, plan)
    _place_plan_feature_notes(adapter, plan)
    _activate_sheet(adapter, SHEET_NAMES[0])
    _add_note(adapter, PLAN_CAPTION, PLAN_CAPTION_XY, label="plan view caption")
    _add_note(adapter, ISO_CAPTION, ISO_CAPTION_XY, label="isometric view caption")
    _add_note(adapter, spec.ASSEMBLY_STEPS, STEPS_XY, label="fitting steps")
    _place_setting_table(adapter)

    def settled() -> None:
        _assert_at(adapter, plan, (0.0, 0.0, 0.0), PLAN_ORIGIN, label="plan view")
        _assert_at(adapter, iso, ISO_POINT_MM, ISO_CENTER, label="isometric")
        blank_settled()
        triad_settled()

    return settled, landings, bom_name


def _item_view(adapter: Any, stem: str, target: tuple[float, float]) -> Any:
    """A shaded 3:4 isometric view of family ``stem`` alone, its assembly
    origin moved onto ``target`` (sheet m)."""
    label = f"strap-fixture exploded {stem}"
    view = place_view(adapter, str(SOURCE), "*Isometric", *target, scale=EXPLODED_SCALE)
    set_high_quality_shaded_with_edges(adapter, view, label=label)
    apply_view_configuration(adapter, view, label=label)
    view = isolate_drawing_view_components(
        adapter, view, visible_stems=frozenset({stem}), label=label
    )
    _move_model_point(adapter, view, (0.0, 0.0, 0.0), target, label=label)
    return view


def _draw_explode_traces(adapter: Any, view: Any) -> Callable[[], None]:
    """Thin centrelines along +Z from each pocket tap to its exploded clamp
    and along the hub axis through the washer to the hub screw."""
    label = "strap-fixture explode traces"
    keys = list(EXPLODED_TRACES_MM)
    sheet_points = model_points_in_view(
        adapter,
        view,
        [
            tuple(value / 1000.0 for value in point)
            for key in keys
            for point in EXPLODED_TRACES_MM[key]
        ],
        label=label,
    )
    sketched = sketch_lines(
        adapter,
        view,
        {
            key: (sheet_points[2 * i], sheet_points[2 * i + 1])
            for i, key in enumerate(keys)
        },
        style=CENTER_LINE_STYLE,
        width=CENTER_LINE_WEIGHT,
        label=label,
    )
    rebuild_drawing(adapter, label=label)

    def placed(stage: str) -> None:
        require_placed(
            adapter,
            sketched,
            style=CENTER_LINE_STYLE,
            width=CENTER_LINE_WEIGHT,
            label=label,
            stage=stage,
        )

    placed("drawn")
    return lambda: placed("settled")


def _place_exploded_sheet(
    adapter: Any, bom_name: str
) -> tuple[Callable[[], None], list[BalloonLanding]]:
    """Sheet 2: shaded exploded isometric view at 3:4, item 1 at
    EXPLODED_ORIGIN, items 2-4 exploded along +Z with explode centrelines,
    all four families ballooned to the Sheet 1 BOM; caption, screw schedule,
    and each blank's steps."""
    label = "strap-fixture exploded view"
    _activate_sheet(adapter, SHEET_NAMES[1])
    targets = {PLATE: EXPLODED_ORIGIN}
    views = {PLATE: _item_view(adapter, PLATE, EXPLODED_ORIGIN)}
    loose = tuple(stem for stem in BOM_COMPONENTS if stem != PLATE)
    targets.update(
        zip(
            loose,
            model_points_in_view(
                adapter,
                views[PLATE],
                [
                    tuple(value / 1000.0 for value in EXPLODE_OFFSETS_MM[stem])
                    for stem in loose
                ],
                label=f"{label} offsets",
            ),
            strict=True,
        )
    )
    for stem in loose:
        views[stem] = _item_view(adapter, stem, targets[stem])
    traces_settled = _draw_explode_traces(adapter, views[PLATE])
    landings: list[BalloonLanding] = []
    for stem in EXPLODED_BALLOONED:
        _activate_sheet(adapter, SHEET_NAMES[1])
        _link_view_to_bom(views[stem], bom_name, label=f"{label} {stem}")
        placed = add_component_bom_balloons(
            adapter,
            views[stem],
            items=((stem, BOM_ITEMS[stem]),),
            anchors=EXPLODED_BALLOON_ANCHORS,
            label=f"{label} {stem} balloon",
            margin=BALLOON_MARGIN,
            explode_offsets={},
        )
        for landing in placed:
            _move_balloon(
                adapter,
                landing,
                EXPLODED_BALLOON_XY[stem],
                label=f"exploded balloon {stem}",
            )
        landings += placed
    _activate_sheet(adapter, SHEET_NAMES[1])
    _add_note(adapter, EXPLODED_CAPTION, CAPTION_XY, label="exploded view caption")
    _add_note(adapter, spec.BLANK_STEPS, BLANK_STEPS_XY, label="each blank's steps")
    _place_screw_table(adapter)

    def settled() -> None:
        for stem, view in views.items():
            _assert_at(
                adapter, view, (0.0, 0.0, 0.0), targets[stem], label=f"{label} {stem}"
            )
        traces_settled()

    return settled, landings


@_telemetry.traced("drawing.ch_rocker_strap_tl_fixture_assembly")
def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source assembly is missing: {SOURCE}")

    check("open strap-fixture drawing source", adapter.open_model(str(SOURCE)))
    properties = read_required_properties(
        _early_bound(adapter.currentModel, "IModelDoc2"),
        ("Number", "Revision", "Title", "Material Specification", "Finish", "Quantity"),
        required=("Number", "Revision", "Material Specification", "Finish", "Quantity"),
    )
    if properties["Number"] != DRAWING_NUMBER:
        raise RuntimeError(
            f"strap-fixture source Number {properties['Number']!r} != {DRAWING_NUMBER!r}"
        )
    new_project_drawing(
        adapter,
        layout=SPEC.layout,
        scale=SHEET_SCALE,
        unit=spec.CONTRACT.drawing_unit,
    )
    create_blank_drawing_sheets(adapter, SHEET_NAMES, label="strap-fixture package")
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    for name in SHEET_NAMES:
        _activate_sheet(adapter, name)
        sheet = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
        if not sheet.SetScale(*SHEET_SCALES[name], False, False):
            raise RuntimeError(f"failed to set strap-fixture sheet scale: {name}")
    _activate_sheet(adapter, SHEET_NAMES[0])
    sheet_settled, landings, bom_name = _place_sheet(adapter)
    exploded_settled, exploded_landings = _place_exploded_sheet(adapter, bom_name)

    def settled() -> None:
        assert_balloon_landings(adapter, [*landings, *exploded_landings])
        sheet_settled()
        exploded_settled()

    return finalize_drawing(
        adapter,
        OUTPUTS,
        layout=SPEC.layout,
        pdf_title="Rocker Strap Sub-Plate Fixture Assembly Drawing",
        scale=SHEET_SCALE,
        expected_sheet_names=SHEET_NAMES,
        sheet_layouts=SHEET_LAYOUTS,
        sheet_scales=SHEET_SCALES,
        settled_checks=(settled,),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[ARTIFACT_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

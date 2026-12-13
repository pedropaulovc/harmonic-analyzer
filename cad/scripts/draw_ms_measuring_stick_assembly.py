r"""Create the four-sheet measuring-stick fitter package (MHA-MS-00).

Sheet 1 shows the stick clamped at its stop mark (upright elevation and its
projected third-angle bottom view below it, both at full size, the bottom
view carrying VIEW B's viewing arrow), a reference overall and the near-face
setting dimension, and an upright clamp section;
sheet 2 the builder-owned ``MS_EXPLODED``
presentation with
the BOM (numbers, descriptions, vendor SKU, quantity) and a balloon on every
component, both plate screws included; sheet 3 the finished isometric;
sheet 4 the stick in use (#2434), VIEW B: the front elevation turned over,
graduations up, laid on a MHA-CH-06 rocker arm's top edge with the stop on
its outer tip land and the MHA-CH-01 bar against the 10 end, the arm and the
bar in phantom where ``ms_stick_registration`` puts them for the drawn stop.
The fit-up and in-use steps and checks print in the release's ASSEMBLY.md
(#2889). Every text, pose and reference value comes from
``ms_measuring_stick_assembly_spec``, ``ms_measuring_stick_assembly_sheet``,
``ms_measuring_stick_explode_spec``, ``ms_stick_registration`` or the part
registry; this recipe only lays the sheets out. It never edits the source
assembly or its explodes.
"""

from __future__ import annotations

import argparse
import math
import struct
import sys
import textwrap
from pathlib import Path
from typing import Any, Callable

import _config
from _machinist_review_mode import MachinistReviewMode
import _telemetry
import ch_amplitude_bar_spec as amplitude_bar
import ms_measuring_stick_assembly_sheet as sheet
import ms_measuring_stick_assembly_spec as spec
import ms_measuring_stick_explode_spec as explode
import ms_stick_registration as registration
import ms_stick_spec as stick
import ms_stop_spec as stop
from _assembly_contract import assembly_contract
from _check import check
from _com import _early_bound
from _component_order import by_name
from _session import run_build
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    set_high_quality_shaded_with_edges,
)
from _drawing_balloons import (
    BalloonAnchor,
    add_component_bom_balloons,
    assert_balloon_landings,
)
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import set_reference_dimension
from _drawing_leader_notes import add_leader_note
from _drawing_view_arrow import square_view_arrow
from _drawing_edge_dimensions import add_edge_dimension
from _drawing_edges import _edge_endpoint_key
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_sections import create_section_view
from _drawing_tables import insert_bom_table
from _drawing_view_configuration import (
    ASSEMBLY_VIEW_CONFIGURATION,
    SIMPLIFIED_VIEW_CONFIGURATION,
    ViewRole,
    apply_view_configuration,
    assert_full_detail_view,
    set_view_exploded_state,
)
from _drawing_view_display import set_hidden_lines_removed
from solidworks_mcp.adapters.solidworks.drawing import visible_component_entities
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DRAWING_TEMPLATES, DrawingLayout
from _drawing_hidden_sketches import _show_base_view_sketches
from _simplified_names import simplified_name
from _transgear_zone_line import (
    CENTER_LINE_STYLE,
    CENTER_LINE_WEIGHT,
    SketchedLine,
    require_placed,
    sketch_lines,
)
from solidworks_mcp.adapters.solidworks.drawing import add_note, place_view
from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.pywin32_adapter import null_callout


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["ms_measuring_stick_assembly"]
ARTIFACT_STEM = SPEC.artifact_stem
SOURCE = SPEC.source
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
SLDDRW = OUTPUTS.slddrw
PDF = OUTPUTS.pdf
PNG = OUTPUTS.png

SHEET_NAMES = (
    "ASSEMBLED + CLAMPED SETUP",
    "EXPLODED VIEW + BOM",
    "FINISHED ASSEMBLY",
    "IN USE: SETTING A BAR",
)
if SPEC.layout is not DrawingLayout.LANDSCAPE:
    raise AssertionError("the measuring-stick primary sheet must remain landscape")
SHEET_LAYOUTS = dict(zip(SHEET_NAMES, (
    DrawingLayout.LANDSCAPE, DrawingLayout.PORTRAIT, DrawingLayout.LANDSCAPE,
    DrawingLayout.LANDSCAPE,
)))
if SHEET_NAMES.index("IN USE: SETTING A BAR") + 1 != sheet.IN_USE_SHEET:
    raise AssertionError("the in-use steps cite the in-use sheet by number")
SHEET_SCALE = (1.0, 1.0)
SHEET_SCALES = {name: SHEET_SCALE for name in SHEET_NAMES}

# swDimensionType_e: accept native lengths before converting metres to mm.
_LINEAR_DIMENSION = 2  # swLinearDimension
_HORIZONTAL_LINEAR_DIMENSION = 11  # swHorLinearDimension

# Sheet geometry (m): inner border and lower-right title block. Every view
# outline and balloon ring stays inside the border and clear of the title block.
_TEMPLATE = DRAWING_TEMPLATES[DrawingLayout.LANDSCAPE]
SHEET_INNER_BORDER = (0.0127, 0.0127, 0.4191, 0.2667)
TITLE_BLOCK = (
    _TEMPLATE.title_block_left_m,
    0.0,
    _TEMPLATE.width_m,
    _TEMPLATE.title_block_top_m,
)

# Sheet 1: the 7.95-in stick at full size, working elevation screw-up.
# The graduated underside is the projected bottom view, below Front in
# aligned third-angle projection; a principal view carries no caption.
FRONT_CENTER = (0.135, 0.190)
UNDERSIDE_CENTER = (FRONT_CENTER[0], 0.130)
CLAMP_SECTION_CENTER = (0.340, 0.165)
CLAMP_SECTION_SCALE = (4.0, 1.0)
CLAMP_SECTION_LABEL = "A"
CLAMP_SECTION_TOP_CLEARANCE = 0.018
CLAMP_SECTION_BOTTOM_CLEARANCE = 0.004
# VIEW B viewing arrow on the projected bottom view, square onto its front
# (+Z) edge over the bare stick between 7 and 8, clear of the clamp/section
# line, with the letter at the tail.
VIEW_B_LETTER_HEIGHT = 0.005
VIEW_B_ARROW_TIP_GAP = 0.0035
VIEW_B_ARROW_LENGTH = 0.010
VIEW_B_ARROW_MODEL_X_MM = spec.STICK_X_MAX - 40.0
SECTION_SETTING_CLEARANCE = 0.002
STOP_POSITION_TEXT_Y = 0.220
# Fraction of the setting span from the stick end: left of centre, so the
# callout clears the section-A label standing over the block's near face.
STOP_POSITION_TEXT_FRACTION = 0.42
OVERALL_LENGTH_TEXT_Y = 0.257
# Owner ruling 2026-11-06 (option C): the drawn stop position is an example.
# The note sits under the bottom view, where the deleted setup note stood.
EXAMPLE_NOTE_XY = (0.030, 0.100)
EXAMPLE_NOTE_WIDTH = 52  # characters; default-format note text
# Rule 22: step 10A's acceptance prints on the sheet too, a leader note at the
# stop's end face nearer the 10 (#2434): its tip on that face above the stick,
# its text right of the block, clear of the stick and of section A's marker.
STOP_FACE_NOTE_TIP_MM = (stop.BLOCK_LENGTH, -4.0, 0.0)
STOP_FACE_NOTE_OFFSET = (0.025, 0.030)

# Sheet 2 is portrait to keep 1:1 scale: exploded outline plus 24 mm balloon
# ring (~202 mm high) exceeds landscape's 200.7 mm above the title block.
# Group shift centers visible ink (balloon 4 to caption) in usable y = 66..419
# mm; GetOutline includes blank space, so use it for containment only.
_EXPLODED_TEMPLATE = DRAWING_TEMPLATES[DrawingLayout.PORTRAIT]
_EXPLODED_MEASURED_GROUP_Y = (
    0.1366 + 0.03177155,
    0.3832265 + 0.03177155,
)
EXPLODED_GROUP_SHIFT_Y = (
    _EXPLODED_TEMPLATE.title_block_top_m
    + _EXPLODED_TEMPLATE.height_m - 0.0127
    - sum(_EXPLODED_MEASURED_GROUP_Y)
) / 2.0
EXPLODED_ISO_CENTER = (_EXPLODED_TEMPLATE.width_m / 2.0, 0.235 + EXPLODED_GROUP_SHIFT_Y)
BALLOON_MARGIN = 0.012
SECOND_SCREW_BALLOON_MARGIN = 0.024
# PART NUMBER column fits longest ID (MHA-SH-VN-55, 12 chars) on one line.
BOM_COLUMN_WIDTHS = {
    "item": 0.012,
    "part": 0.042,
    "description": 0.066,
    "sku": 0.032,
    "quantity": 0.012,
}
BOM_SKU_TITLE = "VENDOR SKU"
MADE_PART_SKU = "-"
BOM_ROW_HEIGHT = 0.006
BOM_ANCHOR = (
    (_EXPLODED_TEMPLATE.width_m - sum(BOM_COLUMN_WIDTHS.values())) / 2.0,
    0.405 + EXPLODED_GROUP_SHIFT_Y,
)
EXPLODED_CAPTION = sheet.EXPLODED_CAPTION
# Preserve the measured caption/table air; centre the narrower five-column BOM.
EXPLODED_CAPTION_XY = (BOM_ANCHOR[0], 0.415 + EXPLODED_GROUP_SHIFT_Y)

# Sheet 3: the finished isometric, centred on the sheet. The fit-up
# steps and checks print in the release's ASSEMBLY.md (#2889).
ASSEMBLY_ISO_CENTER = ((SHEET_INNER_BORDER[0] + SHEET_INNER_BORDER[2]) / 2.0, 0.170)

# Sheet 4 (#2434): the clamped Front turned half a turn in the sheet plane,
# so the graduated face is up, item 4 below and the 10 end at the left,
# toward the rocker pivot. The drawn stop is sheet 1's example pose: its end
# face nearer the 10 end stands on IN_USE_READING, which sets a bar at
# IN_USE_STATION_MM; the rocker arm's top edge and outer tip land, the bar's
# lower end and the pivot are drawn in phantom where that registration puts
# them (machine rocker plane, mapped into the stick's frame below).
IN_USE_CENTER = (0.240, 0.170)
IN_USE_READING = (
    stop.BLOCK_LENGTH - spec.STICK_X_MIN - stick.SCALE_START_X
) / stick.DIVISION_SPACING
IN_USE_STATION_MM = registration.station_for_reading(IN_USE_READING)
_IN_USE = registration.register(IN_USE_STATION_MM)
_IN_USE_Z = (spec.STICK_Z_MIN + spec.STICK_Z_MAX) / 2.0
PHANTOM_STYLE, PHANTOM_WIDTH = 2, 0  # swLinePHANTOM, swLW_THIN
# The arm's top edge from its outer tip corner inboard past the pivot, as
# chords short enough to read as the R799.746 arc at full size.
IN_USE_ARC_SEGMENTS = 24
IN_USE_ARC_PAST_PIVOT_MM = 12.0
# The bar's lower end, as far up its outboard face as reads as the bar.
IN_USE_BAR_SHOWN_MM = 32.0
IN_USE_PIVOT_MARK_M = 0.004  # half-length of each centre-mark line


def in_use_point(machine_xy: tuple[float, float]) -> tuple[float, float, float]:
    """A rocker-plane point (machine mm) in the assembly frame (mm): the
    stick's resting 10-end corner is (STICK_X_MAX, STICK_TOP_Y), out along
    the stick is -X and up from it -Y (the turned-over stop)."""
    ex, ey = _IN_USE.ten_end_bottom
    slope = math.radians(_IN_USE.slope_deg)
    ux, uy = math.cos(slope), math.sin(slope)
    dx, dy = machine_xy[0] - ex, machine_xy[1] - ey
    along, up = dx * ux + dy * uy, -dx * uy + dy * ux
    return (spec.STICK_X_MAX - along, spec.STICK_TOP_Y - up, _IN_USE_Z)


def _in_use_phantom() -> dict[str, tuple[tuple[float, float], tuple[float, float]]]:
    """Each phantom segment's two ends, machine mm."""
    pivot_x = registration.PIVOT[0]
    tip_x = registration.TIP_CORNER[0]
    end_x = pivot_x - IN_USE_ARC_PAST_PIVOT_MM
    xs = [tip_x + (end_x - tip_x) * i / IN_USE_ARC_SEGMENTS for i in range(IN_USE_ARC_SEGMENTS + 1)]
    arc = [(x, registration.top_edge_y(x)) for x in xs]
    segments = {f"arm top edge {i}": (arc[i], arc[i + 1]) for i in range(IN_USE_ARC_SEGMENTS)}
    segments["arm tip land"] = (registration.TIP_CORNER, registration.LAND_BOTTOM)
    (fx, fy), (ux, uy) = _IN_USE.bar_face_bottom, _IN_USE.bar_face_up
    inward = (-uy, ux)  # square to the face, toward the pivot
    width = amplitude_bar.BAR_WIDTH
    inner = (fx + width * inward[0], fy + width * inward[1])
    rise = IN_USE_BAR_SHOWN_MM
    segments["bar outboard face"] = ((fx, fy), (fx + rise * ux, fy + rise * uy))
    segments["bar inboard face"] = (inner, (inner[0] + rise * ux, inner[1] + rise * uy))
    segments["bar foot"] = ((fx, fy), inner)
    return segments


IN_USE_PHANTOM = _in_use_phantom()
# Leader tips (machine mm) and each label's text offset from its tip (sheet
# metres): every label uses a bent horizontal landing (swBENT) and stands
# clear of the stick, the stop, the phantom bar and its neighbouring callouts.
_LEADER_BENT = 2  # swLeaderStyle_e.swBENT
_LEADER_SIDE_LEFT = 1  # swLeaderSide_e.swLS_LEFT
_LEADER_SIDE_RIGHT = 2  # swLeaderSide_e.swLS_RIGHT
_IN_USE_LEADER_SIDES = {
    "rocker": _LEADER_SIDE_RIGHT,
    "tip": _LEADER_SIDE_RIGHT,
    "ten_end": _LEADER_SIDE_LEFT,
    "bar": _LEADER_SIDE_RIGHT,
    "pivot": _LEADER_SIDE_RIGHT,
    "reading": _LEADER_SIDE_LEFT,
}
_ARM_LABEL_X = (_IN_USE.ten_end_bottom[0] + registration.TIP_CORNER[0]) / 2.0
_BAR_LABEL_RISE = 24.0
IN_USE_LABEL_TIPS = {
    "rocker": ((_ARM_LABEL_X, registration.top_edge_y(_ARM_LABEL_X)), (-0.096, -0.025)),
    # Below and left of the land so the bent leader stays left of item 1 and item 4.
    "tip": (registration.LAND_BOTTOM, (-0.138, -0.040)),
    "ten_end": (_IN_USE.ten_end_top, (0.022, 0.048)),
    "bar": (
        (
            _IN_USE.bar_face_bottom[0] - amplitude_bar.BAR_WIDTH * _IN_USE.bar_face_up[1]
            + _BAR_LABEL_RISE * _IN_USE.bar_face_up[0],
            _IN_USE.bar_face_bottom[1] + amplitude_bar.BAR_WIDTH * _IN_USE.bar_face_up[0]
            + _BAR_LABEL_RISE * _IN_USE.bar_face_up[1],
        ),
        (-0.088, 0.016),
    ),
    "pivot": (registration.PIVOT, (-0.070, -0.022)),
}
# The reading edge: the stop's end face where it meets the graduated face
# (assembly frame, mm), labelled above the stop, clear below and right of ten_end.
IN_USE_READING_EDGE = (stop.BLOCK_LENGTH, spec.STICK_BOTTOM_Y, _IN_USE_Z)
IN_USE_READING_LABEL_OFFSET = (0.036, 0.030)
IN_USE_CAPTION_XY = (0.020, 0.062)
# VIEW B's label under the view, below the tip-land label's line, centred on
# the view (rule 9: a rotated view says so under its label).
IN_USE_VIEW_LABEL_XY = (0.226, 0.115)
IN_USE_CAPTION_WIDTH = 70  # characters, left of the title block
if abs(in_use_point(registration.LAND_BOTTOM)[0] - stop.BLOCK_LENGTH) > 1e-6:
    raise AssertionError("the drawn stop face does not stand on the tip land")

BOM_QUANTITIES = {stem: spec.QUANTITIES[stem] for stem in sheet.BOM_ORDER}
BOM_COMPONENTS = tuple(BOM_QUANTITIES)
# Literal stems, so the config-dependency analysis reads exactly these rows.
PART_ROWS = {
    "ms-stick": _config.parts("ms-stick"),
    "ms-stop-block": _config.parts("ms-stop-block"),
    "ms-stop-plate": _config.parts("ms-stop-plate"),
    "ms-vn-stop-plate-screw": _config.parts("ms-vn-stop-plate-screw"),
    "sh-vn-thumb-screw": _config.parts("sh-vn-thumb-screw"),
}
if set(PART_ROWS) != set(BOM_COMPONENTS):
    raise AssertionError("BOM registry rows must cover exactly the assembly families")
BOM_PART_NUMBERS = {stem: str(row["number"]) for stem, row in PART_ROWS.items()}
# The registry owns part numbers and vendor SKU; components own material/finish.
BOM_SKUS = {
    stem: " / ".join(str(sku) for sku in row.get("supplier_skus") or ()) or MADE_PART_SKU
    for stem, row in PART_ROWS.items()
}
BOM_DESCRIPTIONS = dict(sheet.BOM_DESCRIPTIONS)
BOM_IDENTITY_ALIASES = {number: stem for stem, number in BOM_PART_NUMBERS.items()}
BOM_NORMALIZED_ALIASES = {
    alias.casefold(): stem for alias, stem in BOM_IDENTITY_ALIASES.items()
}
# Each balloon walks its own part's body for a visible edge on the exploded
# view: every family is a single, separated body there. The plate screws are
# two instances, so each is pinned: the first rides the family ring, the
# second its own outer pass (one balloon per component on the sheet).
PLATE_SCREW_INSTANCES = tuple(
    f"{spec.PLATE_SCREW}-{index}"
    for index in range(1, spec.QUANTITIES[spec.PLATE_SCREW] + 1)
)
if len(PLATE_SCREW_INSTANCES) != 2:
    raise AssertionError("the cover plate takes exactly two screws")
# Pin balloon 2 to the screw-side bottom edge midpoint (farthest plate edge
# from the stick) so it cannot land on a corner that reads as the stick.
PLATE_BALLOON_POINT_MM = (stop.BLOCK_LENGTH / 2.0, 0.0, stop.PLATE_Z_MIN)
BALLOON_ANCHORS = {
    stem: BalloonAnchor(instance=PLATE_SCREW_INSTANCES[0])
    if stem == spec.PLATE_SCREW
    else BalloonAnchor(point_mm=PLATE_BALLOON_POINT_MM)
    if stem == spec.PLATE
    else BalloonAnchor()
    for stem in BOM_COMPONENTS
}
SECOND_SCREW_BALLOON_ANCHORS = {
    spec.PLATE_SCREW: BalloonAnchor(instance=PLATE_SCREW_INSTANCES[1])
}


# Geometry-owned measurements: overall and assembly setting, both reference.
ASSEMBLY_DIMENSIONS = (
    ("overall length", sheet.REFERENCE_OVERALL_LENGTH),
    ("stop position", spec.SETTING_NEAR_FACE_MM),
)

EXPLODED_VIEW_NAMES = {
    ASSEMBLY_VIEW_CONFIGURATION: explode.EXPLODED_VIEW_NAME,
    SIMPLIFIED_VIEW_CONFIGURATION: simplified_name(explode.EXPLODED_VIEW_NAME),
}
if explode.SOURCE_CONFIGURATION != ASSEMBLY_VIEW_CONFIGURATION:
    raise AssertionError("the measuring-stick explode is authored in Default")


EXAMPLE_NOTE = "\n".join(
    textwrap.wrap(sheet.EXAMPLE_POSE_NOTE, width=EXAMPLE_NOTE_WIDTH, subsequent_indent="   ")
)
IN_USE_CAPTION = "\n".join(
    textwrap.wrap(sheet.IN_USE_CAPTION, width=IN_USE_CAPTION_WIDTH, subsequent_indent="   ")
)


def _activate_sheet(adapter: Any, name: str) -> Any:
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    if not ddoc.ActivateSheet(name):
        raise RuntimeError(f"failed to activate drawing sheet {name!r}")
    current = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
    actual = str(current.GetName() or "")
    if actual != name:
        raise RuntimeError(f"active drawing sheet is {actual!r}, expected {name!r}")
    return current


def _add_note_block(
    adapter: Any, sheet_name: str, text: str, xy: tuple[float, float], *, label: str
) -> Any:
    """A sheet-owned note: activate the sheet so no view owns it."""
    _activate_sheet(adapter, sheet_name)
    note = add_note(adapter, text, *xy)
    if note is None:
        raise RuntimeError(f"failed to place the measuring-stick {label}")
    note = _early_bound(note, "INote")
    printed = str(note.GetText() or "").replace("\r\n", "\n").replace("\r", "\n")
    if printed != text:
        raise RuntimeError(f"measuring-stick {label} printed as {printed!r}")
    return note


def _view_outline(view: Any, *, label: str) -> tuple[float, float, float, float]:
    outline = tuple(float(value) for value in _early_bound(view, "IView").GetOutline())
    if len(outline) != 4 or outline[2] <= outline[0] or outline[3] <= outline[1]:
        raise RuntimeError(f"{label}: invalid view outline {outline!r}")
    return outline[0], outline[1], outline[2], outline[3]


def _assert_view_on_sheet(
    view: Any, *, margin: float = 0.0, label: str,
    layout: DrawingLayout = DrawingLayout.LANDSCAPE,
) -> None:
    """The view's outline, grown by ``margin`` (a balloon ring), stays inside
    the inner border and clear of the title block."""
    x0, y0, x1, y1 = _view_outline(view, label=label)
    x0, y0, x1, y1 = x0 - margin, y0 - margin, x1 + margin, y1 + margin
    template = DRAWING_TEMPLATES[layout]
    border = (0.0127, 0.0127, template.width_m - 0.0127, template.height_m - 0.0127)
    title = (template.title_block_left_m, 0.0, template.width_m, template.title_block_top_m)
    left, bottom, right, top = border
    findings = []
    if x0 < left or y0 < bottom or x1 > right or y1 > top:
        findings.append(f"leaves the inner border {border}")
    tx0, ty0, tx1, ty1 = title
    if x1 > tx0 and x0 < tx1 and y0 < ty1 and y1 > ty0:
        findings.append(f"enters the title block {title}")
    if findings:
        raise RuntimeError(
            f"{label}: outline {(x0, y0, x1, y1)!r} " + "; ".join(findings)
        )


def _center_view_outline(
    adapter: Any, view: Any, center: tuple[float, float], *, label: str
) -> None:
    """Translate the actual exploded outline using the current native origin."""
    view = _early_bound(view, "IView")
    x0, y0, x1, y1 = _view_outline(view, label=label)
    before = tuple(float(value) for value in view.Position)
    target = (
        before[0] + center[0] - (x0 + x1) / 2.0,
        before[1] + center[1] - (y0 + y1) / 2.0,
    )
    if not view.SetViewPosition(double_array(list(target)), False):
        raise RuntimeError(f"{label}: SetViewPosition refused {target!r}")
    adapter.currentModel.EditRebuild3()
    after = tuple(float(value) for value in view.Position)
    if len(after) != 2 or any(abs(a - b) > 1e-6 for a, b in zip(after, target)):
        raise RuntimeError(f"{label}: view moved to {after!r}, expected {target!r}")
    x0, y0, x1, y1 = _view_outline(view, label=label)
    if abs((x0 + x1) / 2.0 - center[0]) > 1e-6 or abs((y0 + y1) / 2.0 - center[1]) > 1e-6:
        raise RuntimeError(f"{label}: measured outline did not centre at {center!r}")


def _component_stem(component: Any) -> str:
    component = _early_bound(component, "IComponent2")
    path = str(component.GetPathName() or "")
    if not path:
        raise RuntimeError(f"component {component.Name2!r} has no referenced path")
    return Path(path).stem.casefold()


def _validate_source(source_model: Any) -> None:
    """The builder-owned explodes exist, and the source opens collapsed with
    exactly the contracted families."""
    assembly = _early_bound(source_model, "IAssemblyDoc")
    manager = _early_bound(source_model.ConfigurationManager, "IConfigurationManager")
    configuration = _early_bound(manager.ActiveConfiguration, "IConfiguration")
    if str(configuration.Name) != ASSEMBLY_VIEW_CONFIGURATION:
        raise RuntimeError("measuring-stick source must open in its Default configuration")
    for owner, wanted in EXPLODED_VIEW_NAMES.items():
        names = tuple(assembly.GetExplodedViewNames2(owner) or ())
        if names != (wanted,):
            raise RuntimeError(
                f"measuring-stick {owner} exploded views {names!r} != {(wanted,)!r}"
            )
    counts: dict[str, int] = {}
    for name, component in by_name(assembly.GetComponents(True)):
        stem = _component_stem(component)
        counts[stem] = counts.get(stem, 0) + 1
        total = _early_bound(component.GetTotalTransform(True), "IMathTransform")
        base = _early_bound(component.GetTotalTransform(False), "IMathTransform")
        if any(
            abs(float(actual) - float(expected)) > 1e-9
            for actual, expected in zip(total.ArrayData, base.ArrayData, strict=True)
        ):
            raise RuntimeError(
                f"measuring-stick source must open collapsed: {name!r} is displaced"
            )
    if counts != BOM_QUANTITIES:
        raise RuntimeError(
            f"measuring-stick families {counts!r} != contract {BOM_QUANTITIES!r}"
        )


_INSERT_COLUMN_AFTER = 3  # swTableItemInsertPosition_After
_INSERT_COLUMN_DEFAULT_WIDTH = 0  # swInsertColumn_DefaultWidth


def _bom_cells(table: Any) -> tuple[tuple[str, ...], ...]:
    """Every displayed BOM cell, header row first."""
    return tuple(
        tuple(
            str(table.DisplayedText(row, column) or "").strip()
            for column in range(int(table.ColumnCount))
        )
        for row in range(int(table.RowCount))
    )


def _bom_column(
    header: tuple[str, ...], predicate: Callable[[str], bool], label: str
) -> int:
    matches = [index for index, cell in enumerate(header) if predicate(cell.upper())]
    if len(matches) != 1:
        raise RuntimeError(f"measuring-stick BOM has no unique {label} column: {header!r}")
    return matches[0]


def _validate_bom(adapter: Any, table: Any) -> tuple[tuple[str, str], ...]:
    """Rewrite part numbers, prove identities/descriptions/quantities, add the
    registry's VENDOR SKU column after DESCRIPTION; return (stem, item number)
    in BOM order. Material and finish remain on component drawings."""
    table = _early_bound(table, "ITableAnnotation")
    contents = _bom_cells(table)
    rows = len(contents)
    columns = len(contents[0]) if contents else 0
    if rows != len(BOM_COMPONENTS) + 1 or columns < 4:
        raise RuntimeError(
            f"measuring-stick BOM is {rows}x{columns}; expected "
            f"{len(BOM_COMPONENTS) + 1} rows and at least four columns"
        )
    header = contents[0]
    for title in ("MATERIAL", BOM_SKU_TITLE):
        if title in (cell.upper() for cell in header):
            raise RuntimeError(f"measuring-stick BOM template already has {title!r}")
    item_column = _bom_column(header, lambda cell: cell.startswith("ITEM NO"), "ITEM NO.")
    part_column = _bom_column(header, lambda cell: cell == "PART NUMBER", "PART NUMBER")
    description_column = _bom_column(
        header, lambda cell: cell == "DESCRIPTION", "DESCRIPTION"
    )
    quantity_column = _bom_column(header, lambda cell: cell.startswith("QTY"), "QTY.")

    actual: dict[str, tuple[int, str, str, str]] = {}
    for row_index, row in enumerate(contents[1:], start=1):
        text = row[part_column].casefold()
        stem = BOM_NORMALIZED_ALIASES.get(text, text)
        if stem in actual:
            raise RuntimeError(f"measuring-stick BOM repeats component family {stem!r}")
        actual[stem] = (
            row_index,
            row[item_column],
            row[description_column],
            row[quantity_column],
        )
    if set(actual) != set(BOM_COMPONENTS):
        raise RuntimeError(
            f"measuring-stick BOM identities {sorted(actual)!r} != "
            f"{sorted(BOM_COMPONENTS)!r}"
        )
    numbered = {stem: values[1] for stem, values in actual.items()}
    cited = {stem: str(item) for stem, item in sheet.ITEM_NUMBERS.items()}
    if numbered != cited:
        raise RuntimeError(
            f"measuring-stick BOM numbers its items {numbered!r}, but the steps "
            f"cite {cited!r}: the assembly must insert its families in that order"
        )
    for stem, (row_index, _item, description, quantity) in actual.items():
        number = BOM_PART_NUMBERS[stem]
        if contents[row_index][part_column] != number:
            if not table.IsCellTextEditable(row_index, part_column):
                raise RuntimeError(
                    f"measuring-stick BOM part-number cell for {stem!r} is locked"
                )
            table.SetText2(row_index, part_column, False, number)
        if description != BOM_DESCRIPTIONS[stem]:
            raise RuntimeError(f"measuring-stick BOM description mismatch for {stem!r}")
        if quantity != str(BOM_QUANTITIES[stem]):
            raise RuntimeError(
                f"measuring-stick BOM quantity for {stem!r} is {quantity!r}, "
                f"expected {BOM_QUANTITIES[stem]}"
            )

    # The parts carry no SKU property; made parts print MADE_PART_SKU.
    if not table.InsertColumn2(
        _INSERT_COLUMN_AFTER, description_column, BOM_SKU_TITLE, _INSERT_COLUMN_DEFAULT_WIDTH
    ):
        raise RuntimeError("measuring-stick BOM refused the VENDOR SKU column")
    column = description_column + 1
    if not table.SetColumnTitle2(column, BOM_SKU_TITLE, False):
        raise RuntimeError("measuring-stick BOM VENDOR SKU column title did not set")
    for stem, (row_index, *_rest) in actual.items():
        if not table.IsCellTextEditable(row_index, column):
            raise RuntimeError(
                f"measuring-stick BOM VENDOR SKU cell for {stem!r} is locked"
            )
        table.SetText2(row_index, column, False, BOM_SKUS[stem])

    header = _bom_cells(table)[0]
    widths = {
        "item": _bom_column(header, lambda cell: cell.startswith("ITEM NO"), "ITEM NO."),
        "part": _bom_column(header, lambda cell: cell == "PART NUMBER", "PART NUMBER"),
        "description": _bom_column(
            header, lambda cell: cell == "DESCRIPTION", "DESCRIPTION"
        ),
        "sku": _bom_column(header, lambda cell: cell == BOM_SKU_TITLE, BOM_SKU_TITLE),
        "quantity": _bom_column(header, lambda cell: cell.startswith("QTY"), "QTY."),
    }
    if len(header) != len(BOM_COLUMN_WIDTHS) or set(widths) != set(BOM_COLUMN_WIDTHS):
        raise RuntimeError(f"measuring-stick BOM columns {header!r} are not the contract")
    for key, column in widths.items():
        width = BOM_COLUMN_WIDTHS[key]
        if abs(float(table.SetColumnWidth(column, width, 0)) - width) > 1e-6:
            raise RuntimeError(f"measuring-stick BOM {key} column width did not persist")
    for row in range(rows):
        table.SetRowHeight(row, BOM_ROW_HEIGHT, 0)
    if not adapter.currentModel.EditRebuild3():
        raise RuntimeError("measuring-stick BOM rebuild failed")
    settled = _bom_cells(table)
    for stem, (row_index, *_rest) in actual.items():
        expected = {
            "part": BOM_PART_NUMBERS[stem],
            "sku": BOM_SKUS[stem],
        }
        for key, text in expected.items():
            applied = settled[row_index][widths[key]]
            if applied != text:
                raise RuntimeError(
                    f"measuring-stick BOM {key} for {stem!r} reads {applied!r}, "
                    f"expected {text!r}"
                )
    return tuple((stem, actual[stem][1]) for stem in BOM_COMPONENTS)


def _assert_dimension_ink_on_sheet(display: Any, *, label: str) -> None:
    """A dimension's native line ink (witness, dimension line, arrows) stays
    inside the inner border and out of the title block: an outside dimension
    can land its text on either side of the requested anchor."""
    display = _early_bound(display, "IDisplayDimension")
    data = _early_bound(display.GetDisplayData(), "IDisplayData")
    points = []
    for index in range(int(data.GetLineCount())):
        line = tuple(float(value) for value in data.GetLineAtIndex2(index))
        if len(line) < 10:
            raise RuntimeError(f"{label}: incomplete native dimension line")
        points.extend(((line[4], line[5]), (line[7], line[8])))
    if not points or int(data.GetTextCount()) < 1:
        raise RuntimeError(f"{label}: missing native dimension display data")
    x0 = min(point[0] for point in points)
    y0 = min(point[1] for point in points)
    x1 = max(point[0] for point in points)
    y1 = max(point[1] for point in points)
    left, bottom, right, top = SHEET_INNER_BORDER
    tx0, ty0, tx1, ty1 = TITLE_BLOCK
    if (
        x0 < left
        or y0 < bottom
        or x1 > right
        or y1 > top
        or (x1 > tx0 and x0 < tx1 and y0 < ty1 and y1 > ty0)
    ):
        raise RuntimeError(
            f"{label}: dimension ink {(x0, y0, x1, y1)!r} leaves the drawable sheet"
        )


def _assert_section_setting_clearance(front: Any, display: Any) -> None:
    """Keep section A above the setting ink and its text on/above its own line.

    Text-anchor spacing missed the original section-marker collision; a
    multiline REF caption later crossed the setting's own dimension line.
    Read the cutting-plane marker, line/arrow ink and glyph positions after
    rebuild rather than accepting a requested text anchor as clearance proof.
    """
    front = _early_bound(front, "IView")
    section = tuple(float(value) for value in front.GetSectionLineInfo2())
    if len(section) < 3 or section[0] != 1:
        raise RuntimeError("clamped setting: expected one native cutting-plane line")
    segments = int(section[2])
    offset = 3 + 7 * segments
    if segments < 1 or len(section) != offset + 25:
        raise RuntimeError("clamped setting: incomplete native cutting-plane display")
    arrows = (section[offset:offset + 9], section[offset + 9:offset + 18])
    text = (section[offset + 18:offset + 21], section[offset + 21:offset + 24])
    height = section[-1]
    if height <= 0 or any(arrow[7] <= 0 for arrow in arrows):
        raise RuntimeError("clamped setting: missing native cutting-plane marker size")
    upper = max(range(2), key=lambda index: text[index][1])
    marker_bottom = min(
        text[upper][1] - height,
        min(arrows[upper][1], arrows[upper][4]) - arrows[upper][7] / 2.0,
    )
    data = _early_bound(display.GetDisplayData(), "IDisplayData")
    ink_top = []
    dimension_line_y = []
    for index in range(int(data.GetLineCount())):
        line = tuple(float(value) for value in data.GetLineAtIndex2(index))
        if len(line) < 10:
            raise RuntimeError("clamped setting: incomplete native dimension line")
        ink_top.extend((line[5], line[8]))
        if line[5] == line[8] and line[4] != line[7]:
            dimension_line_y.append(line[5])
    for index in range(int(data.GetArrowHeadCount())):
        arrow = tuple(float(value) for value in data.GetArrowHeadAtIndex2(index))
        if len(arrow) != 12:
            raise RuntimeError("clamped setting: incomplete native dimension arrow")
        ink_top.append(
            arrow[1] + abs(arrow[4]) * arrow[6] + abs(arrow[3]) * arrow[7] / 2.0
        )
    if not ink_top:
        raise RuntimeError("clamped setting: missing native dimension ink")
    section_clearance = marker_bottom - max(ink_top)
    # Emit actual bounds before raising so failures record the marker/font envelope.
    _telemetry.event(
        "drawing.ms_measuring_stick_assembly.section_setting_clearance",
        marker_extension_m=CLAMP_SECTION_TOP_CLEARANCE,
        marker_text_x_m=text[upper][0],
        marker_text_top_m=text[upper][1],
        marker_text_height_m=height,
        marker_text_bottom_m=text[upper][1] - height,
        marker_arrow_start_y_m=arrows[upper][1],
        marker_arrow_tip_y_m=arrows[upper][4],
        marker_arrow_height_m=arrows[upper][7],
        marker_arrow_bottom_m=(
            min(arrows[upper][1], arrows[upper][4]) - arrows[upper][7] / 2.0
        ),
        section_marker_bottom_m=marker_bottom,
        section_ink_top_m=max(ink_top),
        section_clearance_m=section_clearance,
        required_clearance_m=SECTION_SETTING_CLEARANCE,
    )
    if section_clearance < SECTION_SETTING_CLEARANCE:
        raise RuntimeError(
            f"clamped setting: upper section marker clears dimension ink by "
            f"{section_clearance * 1000.0:.3f} mm; "
            f"requires {SECTION_SETTING_CLEARANCE * 1000.0:g} mm "
            f"(marker bottom {marker_bottom * 1000.0:.6f} mm, "
            f"dimension ink top {max(ink_top) * 1000.0:.6f} mm)"
        )
    # Native RD1's value rests on its dimension line while witnesses extend
    # 1 mm above it; compare glyph bottoms against the horizontal line itself.
    if not dimension_line_y or not all(math.isfinite(y) for y in dimension_line_y):
        raise RuntimeError("clamped setting: missing native horizontal dimension line")
    text_bottom = []
    for index in range(int(data.GetTextCount())):
        if not str(data.GetTextAtIndex(index) or "").strip():
            continue
        position = tuple(float(value) for value in data.GetTextPositionAtIndex(index))
        height = float(data.GetTextHeightAtIndex(index))
        angle = float(data.GetTextAngleAtIndex(index))
        reference = int(data.GetTextRefPositionAtIndex(index))
        if (
            len(position) != 3
            or not all(math.isfinite(value) for value in (*position, height, angle))
            or height <= 0.0
            or angle != 0.0
            or reference != 1  # swLOWER_LEFT; required before using position[1]
        ):
            raise RuntimeError("clamped setting: invalid native horizontal text geometry")
        text_bottom.append(position[1])
    if not text_bottom:
        raise RuntimeError("clamped setting: missing native setting text")
    line_y = max(dimension_line_y)
    bottom_y = min(text_bottom)
    # Display coordinates carry float32 local offsets; allow one float32 ULP.
    bits = struct.unpack(">I", struct.pack(">f", max(abs(bottom_y), abs(line_y))))[0]
    exponent = (bits >> 23) & 0xFF
    if exponent == 0xFF:
        raise RuntimeError("clamped setting: nonfinite native text/line precision")
    coordinate_tolerance = math.ldexp(1.0, -149 if exponent == 0 else exponent - 150)
    clearance = bottom_y - line_y
    if not math.isfinite(clearance) or clearance < -coordinate_tolerance:
        raise RuntimeError(
            f"clamped setting: native text is {-clearance * 1000.0:.6f} mm "
            f"below its dimension line; native precision "
            f"{coordinate_tolerance * 1000.0:.6f} mm"
        )
    _telemetry.event(
        "drawing.ms_measuring_stick_assembly.setting_text_clearance",
        text_bottom_m=bottom_y,
        dimension_line_y_m=line_y,
        clearance_m=clearance,
        coordinate_tolerance_m=coordinate_tolerance,
        section_marker_bottom_m=marker_bottom,
        section_ink_top_m=max(ink_top),
        section_clearance_m=section_clearance,
    )


def _reference_end_edge(
    adapter: Any,
    view: Any,
    *,
    component_stem: str,
    point_mm: tuple[float, float, float],
    label: str,
) -> Any:
    """Resolve one owned visible line in its component-local model frame.

    Sheet hit-tests cannot distinguish a 3-mm end from its neighbouring long
    edges. Keep the native edge handle, and require the intended visible face
    and an exact point within the line's own span instead of a nearest pick.
    """
    view = _early_bound(view, "IView")
    components = []
    for _, component in by_name(view.GetVisibleComponents()):
        path = str(component.GetPathName() or "").replace("\\", "/")
        if Path(path).stem == component_stem:
            components.append(component)
    if len(components) != 1:
        raise RuntimeError(
            f"{label}: expected one visible {component_stem!r} component, "
            f"found {len(components)}"
        )
    matches = []
    for raw_edge in visible_component_entities(view, components[0], 1):
        edge = _early_bound(raw_edge, "IEdge")
        curve = _early_bound(edge.GetCurve(), "ICurve")
        if curve is None or not curve.IsLine():
            continue
        key = _edge_endpoint_key(adapter, edge)
        if key is None:
            continue
        start = tuple(value * 1000.0 for value in key[:3])
        end = tuple(value * 1000.0 for value in key[3:])
        vector = tuple(b - a for a, b in zip(start, end))
        length_sq = sum(value * value for value in vector)
        if length_sq == 0.0:
            continue
        t = sum((p - a) * v for p, a, v in zip(point_mm, start, vector)) / length_sq
        if not -1e-6 <= t <= 1.0 + 1e-6:
            continue
        error = sum((p - a - t * v) ** 2 for p, a, v in zip(point_mm, start, vector))
        if error <= 1e-8:
            matches.append(edge)
    if len(matches) != 1:
        raise RuntimeError(
            f"{label}: expected one exact visible line through {point_mm!r} "
            f"on {component_stem!r}, found {len(matches)}"
        )
    return matches[0]


def _add_assembly_dimensions(adapter: Any, front: Any) -> Callable[[], None]:
    """Measure real component edges; both dimensions are reference.

    The assembly poses own the nominal. Neither dimension is an acceptance
    band or an alternate component manufacturing size.
    """
    # Mid-height on each stick end. The upright Front sees part y=0,
    # opposite the original graduation-up inspection orientation.
    stick_mid_y = (spec.STICK_TOP_Y + spec.STICK_BOTTOM_Y) / 2.0
    names = ("stick scale-start end", "stick far end", "stop near face")
    stick_start, stick_end, stop_face = model_points_in_view(
        adapter,
        front,
        [
            (spec.STICK_X_MIN / 1000.0, stick_mid_y / 1000.0, 0.0),
            (spec.STICK_X_MAX / 1000.0, stick_mid_y / 1000.0, 0.0),
            (spec.BLOCK_ORIGIN[0] / 1000.0, spec.STICK_TOP_Y / 2.0 / 1000.0, 0.0),
        ],
        label="measuring-stick reference-dimension picks",
        names=names,
    )
    start_edge, end_edge = (
        _reference_end_edge(
            adapter, front, component_stem=component_stem, point_mm=point, label=name
        )
        for component_stem, point, name in (
            (spec.STICK, (0.0, 0.0, stick.BODY_THICKNESS / 2.0), names[0]),
            (
                spec.STICK,
                (stick.BODY_LENGTH, 0.0, stick.BODY_THICKNESS / 2.0),
                names[1],
            ),
        )
    )
    overall_entities = (start_edge, end_edge)
    picks = {
        "overall length": (
            stick_start,
            stick_end,
            ((stick_start[0] + stick_end[0]) / 2.0, OVERALL_LENGTH_TEXT_Y),
        ),
        "stop position": (
            stick_start,
            stop_face,
            (
                stick_start[0]
                + STOP_POSITION_TEXT_FRACTION * (stop_face[0] - stick_start[0]),
                STOP_POSITION_TEXT_Y,
            ),
        ),
    }
    authored = []
    for label, expected_mm in ASSEMBLY_DIMENSIONS:
        p0, p1, text_xy = picks[label]
        if label == "overall length":
            display = _early_bound(
                add_edge_dimension(
                    adapter, front, p0=p0, p1=p1, text_xy=text_xy,
                    label=f"measuring-stick {label}", orientation="horizontal",
                    entities=overall_entities,
                ),
                "IDisplayDimension",
            )
        else:
            # Shared helper activates the view and selects via raw model
            # dispatch; early-bound IDrawingDoc lacks ClearSelection2.
            _show_base_view_sketches(
                adapter, front, (spec.SETTING_FEATURE,), label="clamped setting",
            )
            annotations = curate_view_dimensions(
                adapter, front, keep={spec.SETTING_DIMENSION: text_xy},
                view_label="clamped setting", dimensions_by_feature=sheet.DRAWING_DIMENSIONS,
            )
            if len(annotations) != 1:
                raise RuntimeError("clamped setting must import one native dimension")
            display = _early_bound(annotations[0].GetSpecificAnnotation(), "IDisplayDimension")
        dimension_type = int(display.Type2)
        if dimension_type not in (_LINEAR_DIMENSION, _HORIZONTAL_LINEAR_DIMENSION):
            raise RuntimeError(
                f"measuring-stick {label}: expected a linear dimension, "
                f"got type {dimension_type}"
            )
        dimension = _early_bound(display.GetDimension2(0), "IDimension")
        measured_mm = abs(float(dimension.SystemValue) * 1000.0)
        if abs(measured_mm - expected_mm) > 1e-4:
            raise RuntimeError(
                f"measuring-stick {label} measured {measured_mm:g}, "
                f"expected {expected_mm:g} mm"
            )
        if label == "overall length":
            display = _early_bound(
                set_reference_dimension(
                    adapter, display.GetAnnotation(), label=f"measuring-stick {label}"
                ),
                "IDisplayDimension",
            )
            precision = sheet.DRAWING_REFERENCE_PRECISION
        else:
            precision = spec.SETTING_PRECISION
        if label == "overall length":
            display.SetPrecision3(precision, -1, -1, -1)
        if int(display.GetPrimaryPrecision2()) != precision:
            raise RuntimeError(f"measuring-stick {label} precision did not persist")
        if label == "stop position":
            # Keep the imported reference plain; do not suppress or replace
            # its native value, tolerance or physical model attachments.
            for field in (3, 4):  # swDimensionTextCalloutAbove/Below
                display.SetText(field, "")
                if str(display.GetText(field) or ""):
                    raise RuntimeError("clamped setting: native caption did not clear")
        _assert_dimension_ink_on_sheet(display, label=f"measuring-stick {label}")
        authored.append((label, display, expected_mm))

    def settled() -> None:
        for label, saved_display, nominal_mm in authored:
            saved_dimension = _early_bound(saved_display.GetDimension2(0), "IDimension")
            if int(saved_display.Type2) not in (_LINEAR_DIMENSION, _HORIZONTAL_LINEAR_DIMENSION):
                raise RuntimeError(f"{label}: settled dimension is not linear")
            if abs(abs(float(saved_dimension.SystemValue) * 1000.0) - nominal_mm) > 1e-4:
                raise RuntimeError(f"{label}: settled nominal changed")
            prefix, suffix = (str(saved_display.GetText(i) or "") for i in (1, 2))
            saved_tolerance = _early_bound(saved_dimension.Tolerance, "IDimensionTolerance")
            if label == "overall length":
                if (prefix, suffix) != ("(", ")") or int(saved_tolerance.Type) != 0:
                    raise RuntimeError("overall is not pure reference")
            else:
                if (prefix, suffix) != ("(", ")") or int(saved_tolerance.Type) != 0:
                    raise RuntimeError("settled assembly pose is not pure reference")
                if any(str(saved_display.GetText(field) or "") for field in (3, 4)):
                    raise RuntimeError("clamped setting: settled native caption is not blank")
                _assert_section_setting_clearance(front, saved_display)

    return settled


def _place_clamped_sheet(adapter: Any) -> Callable[[], None]:
    """Upright working elevation, its projected bottom view (the graduated
    underside) and clamp section, the near-face reference of the drawn pose
    and the note that the pose is an example."""
    _activate_sheet(adapter, SHEET_NAMES[0])
    # Native StandardWithConnector joins both arrows with a full cutting-plane
    # line across the clamp at the thumbscrew axis.
    extension = _early_bound(adapter.currentModel.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceInteger(542, 0, 0):
        raise RuntimeError("failed to set connected section cutting line")
    if extension.GetUserPreferenceInteger(542, 0) != 0:
        raise RuntimeError("section cutting-line style did not persist")
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=SHEET_SCALE)
    underside = place_view(
        adapter, str(SOURCE), spec.DRAWING_UNDERSIDE_VIEW,
        *UNDERSIDE_CENTER, scale=SHEET_SCALE,
    )
    for view, label in ((front, "clamped elevation"), (underside, "graduated underside")):
        set_hidden_lines_removed(adapter, view)
        apply_view_configuration(adapter, view, label=label)
        _assert_view_on_sheet(view, label=label)
    _left, y0, _right, y1 = _view_outline(front, label="clamped front")
    axis_point = tuple(value / 1000.0 for value in spec.THUMB_ORIGIN)
    station_x = model_point_in_view(
        adapter, front, axis_point, label="thumbscrew-axis cutting-plane station",
    )[0]
    underside_station_x = model_point_in_view(
        adapter, underside, axis_point, label="underside thumbscrew-axis alignment",
    )[0]
    if abs(station_x - underside_station_x) > 1e-6:
        raise RuntimeError("Front and underside thumbscrew axes are not aligned")
    section = create_section_view(
        adapter,
        front,
        line_start=(station_x, y1 + CLAMP_SECTION_TOP_CLEARANCE),
        line_end=(station_x, y0 - CLAMP_SECTION_BOTTOM_CLEARANCE),
        view_xy=CLAMP_SECTION_CENTER,
        section_label=CLAMP_SECTION_LABEL,
        scale=CLAMP_SECTION_SCALE,
        label="thumbscrew clamp section",
    )
    set_hidden_lines_removed(adapter, section)
    apply_view_configuration(adapter, section, label="thumbscrew clamp section")
    _assert_view_on_sheet(section, label="thumbscrew clamp section")
    settled = _add_assembly_dimensions(adapter, front)
    _add_view_b_arrow(adapter, underside)
    _add_stop_face_note(adapter, front)
    _add_note_block(
        adapter, SHEET_NAMES[0], EXAMPLE_NOTE, EXAMPLE_NOTE_XY, label="example-pose note"
    )
    return settled


def _add_stop_face_note(adapter: Any, front: Any) -> None:
    """Step 10A's acceptance at the stop's end face nearer the 10 (rule 22:
    a measurable acceptance prints on the sheets as well as in ASSEMBLY.md)."""
    label = "stop end face check note"
    tip = model_point_in_view(
        adapter, front, tuple(value / 1000.0 for value in STOP_FACE_NOTE_TIP_MM), label=label,
    )
    tip_xy = (float(tip[0]), float(tip[1]))
    add_leader_note(
        adapter, sheet.STOP_FACE_NOTE,
        text_xy=(tip_xy[0] + STOP_FACE_NOTE_OFFSET[0], tip_xy[1] + STOP_FACE_NOTE_OFFSET[1]),
        attach_xy=tip_xy, view=front, label=label,
    )


def _add_view_b_arrow(adapter: Any, underside: Any) -> None:
    """VIEW B's letter arrow on the bottom view, square down onto its front
    edge: the view on sheet 4 looks the way the front view does."""
    label = f"view {sheet.IN_USE_VIEW_LETTER} viewing arrow"
    x, y = VIEW_B_ARROW_MODEL_X_MM / 1000.0, spec.STICK_BOTTOM_Y / 1000.0
    near, far = model_points_in_view(
        adapter, underside,
        [(x, y, spec.STICK_Z_MAX / 1000.0), (x, y, spec.STICK_Z_MIN / 1000.0)],
        label=f"{label} station",
    )
    # Third angle: the bottom view's top edge is the face toward the viewer
    # of the front view (+Z), so an arrow down onto it looks along -Z.
    if near[1] <= far[1]:
        raise RuntimeError(f"{label}: the bottom view's front edge is not on top: {near}, {far}")
    tip_xy = (near[0], near[1] + VIEW_B_ARROW_TIP_GAP)
    text_xy = (
        tip_xy[0] - VIEW_B_LETTER_HEIGHT * 0.3,
        tip_xy[1] + VIEW_B_ARROW_LENGTH + VIEW_B_LETTER_HEIGHT,
    )
    note = add_leader_note(
        adapter, sheet.IN_USE_VIEW_LETTER, text_xy=text_xy, attach_xy=tip_xy,
        view=underside, label=label,
    )
    points = square_view_arrow(
        adapter, note, text_xy=text_xy, tip_xy=tip_xy, axis=0, label=label,
        letter_height=VIEW_B_LETTER_HEIGHT,
    )
    if points[1] <= tip_xy[1]:
        raise RuntimeError(f"{label} does not run down onto the front edge: leader {points}")


def _place_exploded_sheet(adapter: Any) -> Callable[[], None]:
    """The exploded isometric, its BOM (with vendor SKU) and one
    balloon per component -- both plate screws included; returns the check
    that proves every balloon again after the last rebuild."""
    _activate_sheet(adapter, SHEET_NAMES[1])
    exploded = place_view(
        adapter, str(SOURCE), spec.DRAWING_EXPLODED_VIEW,
        *EXPLODED_ISO_CENTER, scale=SHEET_SCALE,
    )
    set_high_quality_shaded_with_edges(adapter, exploded, label="measuring-stick exploded")
    # Configuration, then its own explode, then the BOM and balloons bind.
    configuration = apply_view_configuration(
        adapter, exploded, label="measuring-stick exploded"
    )
    set_view_exploded_state(
        adapter,
        exploded,
        True,
        configuration=configuration,
        label="measuring-stick exploded",
    )
    _center_view_outline(
        adapter, exploded, EXPLODED_ISO_CENTER, label="measuring-stick exploded"
    )
    _assert_view_on_sheet(
        exploded, margin=SECOND_SCREW_BALLOON_MARGIN, label="measuring-stick exploded",
        layout=SHEET_LAYOUTS[SHEET_NAMES[1]],
    )
    table = insert_bom_table(
        adapter,
        exploded,
        anchor_xy=BOM_ANCHOR,
        expected_components=BOM_COMPONENTS,
        descriptions=BOM_DESCRIPTIONS,
        identity_aliases=BOM_IDENTITY_ALIASES,
        configuration_grouping="same-part",
        label="measuring-stick",
    )
    items = _validate_bom(adapter, table)
    landings = add_component_bom_balloons(
        adapter,
        exploded,
        items=items,
        anchors=BALLOON_ANCHORS,
        label="measuring-stick exploded-view BOM coverage",
        margin=BALLOON_MARGIN,
    )
    # The helper rings one balloon per family per pass; the second screw
    # instance takes its own pass, a ring further out, so its balloon sits
    # radially beyond the first ring rather than among it.
    screw_item = dict(items)[spec.PLATE_SCREW]
    landings += add_component_bom_balloons(
        adapter,
        exploded,
        items=((spec.PLATE_SCREW, screw_item),),
        anchors=SECOND_SCREW_BALLOON_ANCHORS,
        label="measuring-stick second plate-screw balloon",
        margin=SECOND_SCREW_BALLOON_MARGIN,
    )
    if len(landings) != sum(BOM_QUANTITIES.values()):
        raise RuntimeError(
            f"measuring-stick exploded view carries {len(landings)} balloons, "
            f"expected one per component ({sum(BOM_QUANTITIES.values())})"
        )
    _add_note_block(
        adapter,
        SHEET_NAMES[1],
        EXPLODED_CAPTION,
        EXPLODED_CAPTION_XY,
        label="exploded-view caption",
    )
    return lambda: assert_balloon_landings(adapter, landings)


def _place_finished_sheet(adapter: Any) -> None:
    """The finished assembly in full detail."""
    _activate_sheet(adapter, SHEET_NAMES[2])
    finished = place_view(
        adapter, str(SOURCE), "*Isometric", *ASSEMBLY_ISO_CENTER, scale=SHEET_SCALE
    )
    set_high_quality_shaded_with_edges(adapter, finished, label="measuring-stick finished")
    configuration = apply_view_configuration(
        adapter, finished, role=ViewRole.FULL_DETAIL, label="measuring-stick finished"
    )
    set_view_exploded_state(
        adapter,
        finished,
        False,
        configuration=configuration,
        label="measuring-stick finished",
    )
    _assert_view_on_sheet(finished, label="measuring-stick finished")
    assert_full_detail_view(adapter, label="measuring-stick assembly")


def _add_bent_in_use_label(
    adapter: Any,
    text: str,
    *,
    text_xy: tuple[float, float],
    attach_xy: tuple[float, float],
    leader_side: int,
    view: Any,
    label: str,
) -> Any:
    """Place an in-use pointer callout with a bent horizontal leader landing."""
    note = add_leader_note(
        adapter, text, text_xy=text_xy, attach_xy=attach_xy,
        label=label, view=view,
    )
    note = _early_bound(note, "INote")
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    if annotation is None:
        raise RuntimeError(f"{label}: note has no annotation")
    status = int(
        annotation.SetLeader3(_LEADER_BENT, leader_side, True, False, False, False)
    )
    if status != 0:
        raise RuntimeError(f"{label}: SetLeader3 refused bent leader (status {status})")
    if not annotation.SetLeaderAttachmentPointAtIndex(
        0, attach_xy[0], attach_xy[1], 0.0
    ):
        raise RuntimeError(f"{label}: failed to re-pin bent leader tip at {attach_xy}")
    if not annotation.SetPosition2(text_xy[0], text_xy[1], 0.0):
        raise RuntimeError(f"{label}: failed to re-position bent note at {text_xy}")
    rebuild_drawing(adapter, label=f"{label} bent leader")
    actual_style = int(annotation.GetLeaderStyle())
    if actual_style & 0xFF != _LEADER_BENT:
        raise RuntimeError(
            f"{label}: bent leader style did not persist ({actual_style})"
        )
    actual_side = int(annotation.GetLeaderSide())
    if actual_side != leader_side:
        raise RuntimeError(
            f"{label}: leader side {actual_side} != expected {leader_side}"
        )
    points = [float(value) for value in (annotation.GetLeaderPointsAtIndex(0) or ())]
    if len(points) != 9:
        raise RuntimeError(
            f"{label}: bent leader did not produce 3 points ({len(points)} values)"
        )
    if abs(points[1] - points[4]) > 1e-5 or abs(points[3] - points[0]) <= 1e-4:
        raise RuntimeError(
            f"{label}: bent leader shoulder is not a horizontal landing "
            f"({points[0]:.5f},{points[1]:.5f} -> {points[3]:.5f},{points[4]:.5f})"
        )
    tip = (points[-3], points[-2])
    if math.dist(tip, attach_xy) > 0.001:
        raise RuntimeError(
            f"{label}: bent leader tip landed at {tip}, requested {attach_xy}"
        )
    adapter.currentModel.ClearSelection2(True)
    return note


@_telemetry.traced("drawing.ms_measuring_stick_assembly.in_use")
def _place_in_use_sheet(adapter: Any) -> Callable[[], None]:
    """Sheet 4 (#2434): the clamped Front turned over on the sheet, the rocker
    arm, bar and pivot it registers on in phantom, each surface named; returns
    the check that proves every phantom line again after the last rebuild."""
    label = "measuring stick in use"
    _activate_sheet(adapter, SHEET_NAMES[3])
    view = place_view(adapter, str(SOURCE), "*Front", *IN_USE_CENTER, scale=SHEET_SCALE)
    turned = _early_bound(view, "IView")
    turned.Angle = math.pi
    if abs(abs(float(turned.Angle)) - math.pi) > 1e-9:
        raise RuntimeError(f"{label}: failed to turn the front view over")
    rebuild_drawing(adapter, label=f"{label} turned")
    set_hidden_lines_removed(adapter, view)
    apply_view_configuration(adapter, view, label=label)
    _assert_view_on_sheet(view, label=label)

    keys = list(IN_USE_PHANTOM)
    tips = list(IN_USE_LABEL_TIPS)
    machine = [point for key in keys for point in IN_USE_PHANTOM[key]]
    machine += [IN_USE_LABEL_TIPS[key][0] for key in tips]
    model = [tuple(value / 1000.0 for value in in_use_point(point)) for point in machine]
    checks = (
        (spec.STICK_X_MAX, spec.STICK_BOTTOM_Y, _IN_USE_Z),  # graduated 10-end corner
        (spec.STICK_X_MAX, spec.STICK_TOP_Y, _IN_USE_Z),  # resting 10-end corner
        IN_USE_READING_EDGE,
    )
    model += [tuple(value / 1000.0 for value in point) for point in checks]
    projected = model_points_in_view(adapter, view, model, label=f"{label} registration points")
    graduated, resting, reading = projected[-3:]
    if not (graduated[1] > resting[1] and graduated[0] < reading[0]):
        raise RuntimeError(
            f"{label}: expected the graduated face up and the 10 end left; "
            f"graduated {graduated!r}, resting {resting!r}, reading edge {reading!r}"
        )
    ends = {key: (projected[2 * i], projected[2 * i + 1]) for i, key in enumerate(keys)}
    tip_xy = dict(zip(tips, projected[2 * len(keys):2 * len(keys) + len(tips)], strict=True))
    phantom = sketch_lines(adapter, view, ends, style=PHANTOM_STYLE, width=PHANTOM_WIDTH,
                           label=f"{label} phantom")
    px, py = tip_xy["pivot"]
    mark = {
        "pivot across": ((px - IN_USE_PIVOT_MARK_M, py), (px + IN_USE_PIVOT_MARK_M, py)),
        "pivot up": ((px, py - IN_USE_PIVOT_MARK_M), (px, py + IN_USE_PIVOT_MARK_M)),
    }
    centre = sketch_lines(adapter, view, mark, style=CENTER_LINE_STYLE,
                          width=CENTER_LINE_WEIGHT, label=f"{label} pivot mark")
    rebuild_drawing(adapter, label=f"{label} phantom")

    def placed(stage: str, lines: dict[str, SketchedLine] = phantom,
               marks: dict[str, SketchedLine] = centre) -> None:
        require_placed(adapter, lines, style=PHANTOM_STYLE, width=PHANTOM_WIDTH,
                       label=f"{label} phantom", stage=stage)
        require_placed(adapter, marks, style=CENTER_LINE_STYLE, width=CENTER_LINE_WEIGHT,
                       label=f"{label} pivot mark", stage=stage)

    placed("drawn")
    leaders = [(key, tip_xy[key], IN_USE_LABEL_TIPS[key][1]) for key in tips]
    leaders.append(("reading", reading, IN_USE_READING_LABEL_OFFSET))
    for key, tip, offset in leaders:
        _add_bent_in_use_label(
            adapter, sheet.IN_USE_LABELS[key],
            text_xy=(tip[0] + offset[0], tip[1] + offset[1]),
            attach_xy=tip,
            leader_side=_IN_USE_LEADER_SIDES[key],
            label=f"{label} {key} label",
            view=view,
        )
    _add_note_block(adapter, SHEET_NAMES[3], sheet.IN_USE_VIEW_LABEL, IN_USE_VIEW_LABEL_XY,
                    label="view B label")
    _add_note_block(adapter, SHEET_NAMES[3], IN_USE_CAPTION, IN_USE_CAPTION_XY,
                    label="in-use caption")
    return lambda: placed("settled")


def _activate_package(adapter: Any, target: Any) -> None:
    title = str(target.GetTitle() or "")
    if not title:
        raise RuntimeError("measuring-stick package drawing has no title")
    activation = adapter.swApp.ActivateDoc3(title, False, 2, 0)
    if not activation:
        raise RuntimeError("failed to reactivate measuring-stick package")
    activated, errors = activation
    if int(errors) != 0:
        raise RuntimeError(f"failed to reactivate measuring-stick package: {errors}")
    if activated is None:
        activated = adapter.swApp.ActiveDoc
    if activated is None or int(adapter.swApp.IsSame(activated, target)) != 1:
        raise RuntimeError("reactivated document is not the measuring-stick package")
    adapter.currentModel = _early_bound(activated, "IModelDoc2")


def _append_template_sheet(adapter: Any, target: Any, *, name: str) -> None:
    """Copy a real project-template sheet, closing its donor even on failure."""
    donor_title = ""
    try:
        donor, donor_sheet = new_project_drawing(
            adapter, layout=SHEET_LAYOUTS[name], scale=SHEET_SCALES[name],
            unit=assembly_contract("ms-measuring-stick").drawing_unit,
        )
        donor = _early_bound(donor, "IModelDoc2")
        donor_sheet = _early_bound(donor_sheet, "ISheet")
        donor_title = str(donor.GetTitle() or "")
        donor_name = str(donor_sheet.GetName() or "")
        if not donor_title or not donor_name:
            raise RuntimeError(f"{name}: donor drawing is incomplete")
        donor.ClearSelection2(True)
        if not donor.Extension.SelectByID2(
            donor_name, "SHEET", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
        ):
            raise RuntimeError(f"{name}: failed to select donor sheet")
        donor.EditCopy()
        _activate_package(adapter, target)
        ddoc = _early_bound(target, "IDrawingDoc")
        before = tuple(ddoc.GetSheetNames() or ())
        returned = bool(ddoc.PasteSheet(2, 2))  # append; preserve view names
        after = tuple(ddoc.GetSheetNames() or ())
        added = tuple(sheet for sheet in after if sheet not in before)
        if len(after) != len(before) + 1 or len(added) != 1:
            raise RuntimeError(f"{name}: sheet paste failed ({returned=}, {before=}, {after=})")
        if not returned:
            _telemetry.warn(f"{name}: PasteSheet returned false but created {added[0]!r}")
        if not ddoc.ActivateSheet(added[0]):
            raise RuntimeError(f"{name}: failed to activate pasted sheet")
        sheet = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
        sheet.SetName(name)
        if str(sheet.GetName() or "") != name:
            raise RuntimeError(f"{name}: failed to rename pasted sheet")
    finally:
        primary_error = sys.exception()
        if donor_title:
            try:
                adapter.swApp.CloseDoc(donor_title)
                _activate_package(adapter, target)
            except Exception as exc:
                if primary_error is None:
                    raise
                _telemetry.warn(f"{name}: donor cleanup failed: {exc}")


def _create_mixed_package_sheets(adapter: Any) -> None:
    """Use native template copies, not a metadata-only portrait declaration."""
    target, initial = new_project_drawing(
        adapter, layout=SHEET_LAYOUTS[SHEET_NAMES[0]], scale=SHEET_SCALES[SHEET_NAMES[0]],
        unit=assembly_contract("ms-measuring-stick").drawing_unit,
    )
    target = _early_bound(target, "IModelDoc2")
    initial = _early_bound(initial, "ISheet")
    initial.SetName(SHEET_NAMES[0])
    if str(initial.GetName() or "") != SHEET_NAMES[0]:
        raise RuntimeError("failed to name measuring-stick primary sheet")
    for name in SHEET_NAMES[1:]:
        _append_template_sheet(adapter, target, name=name)
    actual = tuple(_early_bound(target, "IDrawingDoc").GetSheetNames() or ())
    if actual != SHEET_NAMES:
        raise RuntimeError(f"measuring-stick sheet order mismatch: {actual!r}")


def _place_package(adapter: Any) -> Callable[[], None]:
    _create_mixed_package_sheets(adapter)
    for sheet_name in SHEET_NAMES:
        sheet = _activate_sheet(adapter, sheet_name)
        scale = SHEET_SCALES[sheet_name]
        if not sheet.SetScale(float(scale[0]), float(scale[1]), False, False):
            raise RuntimeError(f"failed to set measuring-stick sheet scale: {sheet_name}")
    clamped_settled = _place_clamped_sheet(adapter)
    exploded_settled = _place_exploded_sheet(adapter)
    _place_finished_sheet(adapter)
    in_use_settled = _place_in_use_sheet(adapter)

    def settled() -> None:
        clamped_settled()
        exploded_settled()
        in_use_settled()

    return settled


@_telemetry.traced("drawing.ms_measuring_stick_assembly")
def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source assembly is missing: {SOURCE}")

    check("open measuring-stick drawing source", adapter.open_model(str(SOURCE)))
    source_model = _early_bound(adapter.currentModel, "IModelDoc2")
    properties = read_required_properties(
        source_model,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
        ),
        required=(
            "Number",
            "Revision",
            "Material Specification",
            "Finish",
            "Quantity",
        ),
    )
    if properties["Number"] != sheet.DRAWING_NUMBER:
        raise RuntimeError(
            f"measuring-stick source Number {properties['Number']!r} != "
            f"{sheet.DRAWING_NUMBER!r}"
        )
    _validate_source(source_model)

    settled = _place_package(adapter)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        layout=SPEC.layout,
        pdf_title="Measuring Stick Assembly Drawing Package",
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

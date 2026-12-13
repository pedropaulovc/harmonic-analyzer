r"""Create the curated machinist drawing for the pen frame (stirrup).

The SLDPRT remains authoritative.  This recipe supplies only the frame's views,
the dimension layout and the tapped-hole callout; sheet/template and export
behavior lives in ``_drawing_common``.  Dimension import and curation live in
``_drawing_dimension_import``.

The pen frame is a flat rectangular brass ring with a centred, corner-filleted
window and a #4-40 thumb-screw hole tapped up through the bottom rail.  Every
size is a native associative dimension marked on the part
(``pn_pen_frame_spec``): the front view carries the outer envelope, the
window's size and its lower-left corner from the left and bottom faces (and
4X R.065 on the window corners); the bottom view, looking up at the tapped
rail, carries the depth, the hole's two coordinates from the outer faces (the
.16 stating the far wall it sets, WALL .074 MIN), and the hole's native Hole
Wizard callout; vertical SECTION A-A through the .50 centerline shows in solid
lines both the 1.10 x .74 window passing through the .31 depth and the 4-40
UNC hole piercing only the bottom .24 wall into the window (rule 9).  No
datums, no frames (drawing-guidelines.md rule 5), no note block.  The sheet
runs 2:1 in decimal inch (the part's ``drawing_unit: in``); SECTION A-A and
the isometric stay 2:1, so neither carries a scale (rule 9).

Run with SolidWorks open::

    uv run python cad\scripts\draw_pn_pen_frame.py pn-pen-frame
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    auto_center_marks,
    dimension_name,
    place_view,
)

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
from _drawing_dimensions import (
    assert_imported_precision,
    offset_dimension_text,
    set_dimension_callouts,
)
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_edges import scan_view_edges
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _drawing_view_display import set_hidden_lines_removed
from _hole_callout_thread_class import omit_title_block_thread_class
from _hole_spec import blind_cut_dia_mm
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _section_axis import position_section_caption
from _session import run_build
import _telemetry
from pn_pen_frame_spec import (
    DIMENSION_CALLOUTS,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    FRAME_DEPTH,
    ISOMETRIC_VIEW_NOTE,
    OUTER_HEIGHT,
    OUTER_WIDTH,
    RAIL_END,
    RAIL_SIDE,
    SET_SCREW_TAP_SPEC,
    TAP_WALL_CALLOUT,
    TAP_WALL_MIN_MM,
    UNIT,
    WINDOW_CORNER_R,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pn_pen_frame"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
SLDDRW = OUTPUTS.slddrw
PDF = OUTPUTS.pdf
PNG = OUTPUTS.png

SHEET_SCALE = (2.0, 1.0)
VIEW_SCALE = SHEET_SCALE[0] / SHEET_SCALE[1]  # sheet-mm per model-mm

# Sheet layout (meters), third angle: bottom view projects below front (shared
# model X), vertical SECTION A-A sits level with front in the side-view lane,
# isometric to the right. Views center on their bounding boxes: front on the
# 25 x 40 ring face, bottom on the 25 x 8 underside (centered on the tap axis),
# section on the 8 x 40 centre cut.
FRONT_CENTER = (0.115, 0.190)
BOTTOM_CENTER = (0.115, 0.092)
SECTION_SCALE = (2, 1)
SECTION_CENTER = (0.245, FRONT_CENTER[1])
SECTION_HALF_W = FRAME_DEPTH * VIEW_SCALE / 2000.0
SECTION_HALF_H = OUTER_HEIGHT * VIEW_SCALE / 2000.0
SECTION_LEFT_X = SECTION_CENTER[0] - SECTION_HALF_W
SECTION_RIGHT_X = SECTION_CENTER[0] + SECTION_HALF_W
SECTION_BOTTOM_Y = SECTION_CENTER[1] - SECTION_HALF_H
SECTION_TOP_Y = SECTION_CENTER[1] + SECTION_HALF_H
# Cutting plane A-A runs vertically down the front view's .50 centerline
# (model x = OUTER_WIDTH / 2), through both the 1.10 x .74 window and the
# #4-40 tapped hole, overhanging 4 mm model (8 mm sheet) past top and bottom
# so both A letters stand cleanly outside the outer edges.
SECTION_LINE_OVERHANG_MM = 4.0
SECTION_LINE_MODEL_MM = (
    (OUTER_WIDTH / 2.0, -SECTION_LINE_OVERHANG_MM, 0.0),
    (OUTER_WIDTH / 2.0, OUTER_HEIGHT + SECTION_LINE_OVERHANG_MM, 0.0),
)
# Native linked caption "SECTION A-A" (center-anchored by SolidWorks), centered
# under the section view and well above the title block.
SECTION_CAPTION_XY = (SECTION_CENTER[0], SECTION_BOTTOM_Y - 0.015)
# swUserPreferenceIntegerValue_e.swDetailingSectionViewLineStyleDisplay = 542,
# swDetailingSectionViewLineStyle_StandardWithConnector = 0 (rule 9).
# Compact 7 mm arrow shafts and 4.5 mm A letters keep both section arrows and
# letters cleanly inside the .74 window extension lines (x = 96.2..133.8 mm).
_SECTION_LINE_STYLE_DISPLAY = 542
_SECTION_LINE_STANDARD_WITH_CONNECTOR = 0
SECTION_ARROW_LENGTH_M = 0.007
SECTION_ARROW_TEXT_HEIGHT_M = 0.0045
# Keep pictorial at 2:1 (matching sheet scale) so the 2.26 mm tap mouth and
# window fillets render smoothly; centered at (0.340, 0.185) it stays clear of
# SECTION A-A, top border, right border, and title block.
ISO_SCALE = (2, 1)
ISO_CENTER = (0.340, 0.185)
ISO_HALF_EXTENT = (
    (OUTER_WIDTH + FRAME_DEPTH) * 0.7071 * ISO_SCALE[0] / ISO_SCALE[1] / 2000.0,
    (OUTER_HEIGHT * 0.8165 + (OUTER_WIDTH + FRAME_DEPTH) * 0.4082)
    * ISO_SCALE[0]
    / ISO_SCALE[1]
    / 2000.0,
)


def _front_xy(model_x_mm: float, model_y_mm: float) -> tuple[float, float]:
    """Sheet point of a model (x, y) in the front view (bbox-centred)."""
    return (
        FRONT_CENTER[0] + (model_x_mm - OUTER_WIDTH / 2.0) * VIEW_SCALE / 1000.0,
        FRONT_CENTER[1] + (model_y_mm - OUTER_HEIGHT / 2.0) * VIEW_SCALE / 1000.0,
    )


def _bottom_xy(model_x_mm: float, model_z_mm: float) -> tuple[float, float]:
    """Sheet point of a model (x, z) in the bottom view: model X across, model
    +Z up (the face nearer the front view's viewer stands nearer it)."""
    return (
        BOTTOM_CENTER[0] + (model_x_mm - OUTER_WIDTH / 2.0) * VIEW_SCALE / 1000.0,
        BOTTOM_CENTER[1] + (model_z_mm - FRAME_DEPTH / 2.0) * VIEW_SCALE / 1000.0,
    )


FRONT_LEFT_X, FRONT_BOTTOM_Y = _front_xy(0.0, 0.0)
FRONT_RIGHT_X, FRONT_TOP_Y = _front_xy(OUTER_WIDTH, OUTER_HEIGHT)
BOTTOM_LEFT_X, BOTTOM_LOW_Y = _bottom_xy(0.0, 0.0)
BOTTOM_RIGHT_X, BOTTOM_HIGH_Y = _bottom_xy(OUTER_WIDTH, FRAME_DEPTH)
HOLE_CENTER_MM = (OUTER_WIDTH / 2.0, 0.0, FRAME_DEPTH / 2.0)
HOLE_SHEET_XY = _bottom_xy(HOLE_CENTER_MM[0], HOLE_CENTER_MM[2])
HOLE_R_SHEET = blind_cut_dia_mm(SET_SCREW_TAP_SPEC) * VIEW_SCALE / 2000.0
# Front-view marked dimensions (parametric name -> sheet text position):
# - OuterSpanX above the ring, clear of section A-A's top cutting-plane arrow;
#   OuterHeightDim 30 mm right of the ring.
# - Window sizes and corner stations chain from the window's bottom-left corner
#   (sharing its extension lines): height/bottom wall stack left, width/left wall
#   stack below (clear of section A-A's bottom cutting-plane arrow), smaller
#   dimension nearer the ring.
# - 4X R.065 sits upper-right with its leader on the top-right window fillet.
FRONT_KEEP = {
    "OuterSpanX": (FRONT_CENTER[0], FRONT_TOP_Y + 0.022),
    "OuterHeightDim": (FRONT_RIGHT_X + 0.030, FRONT_CENTER[1]),
    "WindowHeight": (FRONT_LEFT_X - 0.010, FRONT_CENTER[1]),
    "BottomWall": (FRONT_LEFT_X - 0.024, _front_xy(0.0, RAIL_END / 2.0)[1]),
    "WindowWidth": (FRONT_CENTER[0], FRONT_BOTTOM_Y - 0.022),
    "LeftWall": (FRONT_LEFT_X - 0.012, FRONT_BOTTOM_Y - 0.031),
    "WindowCornerR": (FRONT_RIGHT_X + 0.045, FRONT_TOP_Y + 0.016),
}
# Bottom view: ScrewX below, ScrewZ left, Depth right; hole callout sits
# above-right between the bottom view and front height dimension.
BOTTOM_KEEP = {
    "ScrewX": (_bottom_xy(OUTER_WIDTH / 4.0, 0.0)[0], BOTTOM_LOW_Y - 0.010),
    "ScrewZ": (BOTTOM_LEFT_X - 0.010, _bottom_xy(0.0, FRAME_DEPTH / 4.0)[1]),
    "Depth": (BOTTOM_RIGHT_X + 0.016, BOTTOM_CENTER[1]),
}
# ScrewZ's two-row text (.16 / WALL .074 MIN, ~36 mm wide) exceeds its 8 mm span;
# OffsetText places it on a leader left of the extension lines (~5 mm clear).
SCREW_Z_TEXT_XY = (BOTTOM_LEFT_X - 0.034, BOTTOM_KEEP["ScrewZ"][1])
_TEXT_SETTLE_M = 0.0005
_CENTER_MARK_ANNOTATION = 13  # swAnnotationType_e.swCenterMarkSym
HOLE_CALLOUT_XY = (0.165, 0.118)
# The through-next tap's drill diameter prints .XXX, under whichever
# drill-size variable the native callout carries (_tap_drill_variable).
TAP_DRILL_PLACES = 3
_TAP_DRILL_VARIABLES = ("hw-tapdrldia", "hw-thrutapdrldia")
_CALLOUT_DEFINITION_PARTS = (5, 6, 7, 8)  # swDimensionTextParts_e definitions

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame (ring in XY, origin at bottom-left outer corner of sketch face,
# width +X, height +Y, depth +Z, window centered in X). Sizes/stations print .XX,
# tap drill uses DRILLED HOLES at TAP_DRILL_PLACES, and window corners print
# 4X R.065 at .XXX (owner ruling 2026-11-23, tool audit Q9).
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pn_pen_frame"
_FRAME = "__frame__"
_TAP_DRILL = blind_cut_dia_mm(SET_SCREW_TAP_SPEC)
_SCREW_AT = (OUTER_WIDTH / 2.0, 0.0, FRAME_DEPTH / 2.0)


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


def _band(name: str, model: float, sources: tuple) -> tuple[list[float], tuple]:
    return limits(model, _P[name], unit=UNIT), (
        *sources,
        "UNIT",
        "DRAWING_PRECISION_BY_NAME",
    )


part_metadata(
    model_sources=("OUTER_WIDTH", "OUTER_HEIGHT", "FRAME_DEPTH"),
    precision_sources=(
        "DRAWING_PRECISION",
        "DRAWING_PRECISION_BY_NAME",
        (_SELF, "TAP_DRILL_PLACES"),
    ),
)
# The three faces the print locates from: the left (LeftWall, ScrewX), the
# bottom (BottomWall, the tap's entry) and the sketch face (ScrewZ, Depth).
for _name, _normal, _axis in (
    ("left_face", (-1.0, 0.0, 0.0), "x"),
    ("bottom_face", (0.0, -1.0, 0.0), "y"),
    ("front_face", (0.0, 0.0, -1.0), "z"),
):
    requirement(
        _name,
        kind="face",
        faces=(PlanarFace(_normal, 0.0),),
        requirements=("plane",),
        fields={"plane": (_plane(_axis, 0.0), (_FRAME,))},
    )
# The outer width 1.00 (FRONT_KEEP OuterSpanX), height 1.58 (OuterHeightDim)
# and depth .31 (BOTTOM_KEEP Depth), each from its opposite face.
for _name, _normal, _axis, _value, _key, _dim, _source, _from, _keep in (
    (
        "right_face",
        (1.0, 0.0, 0.0),
        "x",
        OUTER_WIDTH,
        "width",
        "OuterSpanX",
        "OUTER_WIDTH",
        "left_face",
        "FRONT_KEEP",
    ),
    (
        "top_face",
        (0.0, 1.0, 0.0),
        "y",
        OUTER_HEIGHT,
        "height",
        "OuterHeightDim",
        "OUTER_HEIGHT",
        "bottom_face",
        "FRONT_KEEP",
    ),
    (
        "back_face",
        (0.0, 0.0, 1.0),
        "z",
        FRAME_DEPTH,
        "depth",
        "Depth",
        "FRAME_DEPTH",
        "front_face",
        "BOTTOM_KEEP",
    ),
):
    requirement(
        _name,
        kind="face",
        faces=(PlanarFace(_normal, _value),),
        requirements=(_key,),
        fields={
            "plane": (_plane(_axis, _value), (_source,)),
            _key: _band(_dim, _value, (_source, (_SELF, _keep))),
            f"{_key}_nominal": (_value, (_source,)),
            f"{_key}_from": (_from, ((_SELF, _keep),)),
        },
        precision={_key: _P[_dim]},
    )
# The window, through the depth: its width .74 and height 1.10, and its
# lower-left corner .13 from the left face and .24 from the bottom face
# (FRONT_KEEP). Its four walls and four corner rounds; the rounds print
# 4X R.065 (FRONT_KEEP WindowCornerR).
_WINDOW_X = (RAIL_SIDE, RAIL_SIDE + WINDOW_WIDTH)
_WINDOW_Y = (RAIL_END, RAIL_END + WINDOW_HEIGHT)
requirement(
    "window",
    kind="pocket",
    faces=(
        PlanarFace((1.0, 0.0, 0.0), _WINDOW_X[0]),
        PlanarFace((-1.0, 0.0, 0.0), -_WINDOW_X[1]),
        PlanarFace((0.0, 1.0, 0.0), _WINDOW_Y[0]),
        PlanarFace((0.0, -1.0, 0.0), -_WINDOW_Y[1]),
        *(
            CylinderFace(
                2.0 * WINDOW_CORNER_R,
                contains_x_mm=_x + _sx * 0.3 * WINDOW_CORNER_R,
                contains_y_mm=_y + _sy * 0.3 * WINDOW_CORNER_R,
            )
            for _x, _sx in ((_WINDOW_X[0], 1.0), (_WINDOW_X[1], -1.0))
            for _y, _sy in ((_WINDOW_Y[0], 1.0), (_WINDOW_Y[1], -1.0))
        ),
    ),
    requirements=("width", "height", "left_wall", "bottom_wall", "corner_r"),
    fields={
        "axis": ((0.0, 0.0, 1.0), (_FRAME,)),
        "thru": (True, ("FRAME_DEPTH", _FRAME)),
        "width": _band(
            "WindowWidth", WINDOW_WIDTH, ("WINDOW_WIDTH", (_SELF, "FRONT_KEEP"))
        ),
        "width_nominal": (WINDOW_WIDTH, ("WINDOW_WIDTH",)),
        "height": _band(
            "WindowHeight", WINDOW_HEIGHT, ("WINDOW_HEIGHT", (_SELF, "FRONT_KEEP"))
        ),
        "height_nominal": (WINDOW_HEIGHT, ("WINDOW_HEIGHT",)),
        "left_wall": _band("LeftWall", RAIL_SIDE, ("RAIL_SIDE", (_SELF, "FRONT_KEEP"))),
        "left_wall_nominal": (RAIL_SIDE, ("RAIL_SIDE",)),
        "left_wall_from": ("left_face", ((_SELF, "FRONT_KEEP"),)),
        "bottom_wall": _band(
            "BottomWall", RAIL_END, ("RAIL_END", (_SELF, "FRONT_KEEP"))
        ),
        "bottom_wall_nominal": (RAIL_END, ("RAIL_END",)),
        "bottom_wall_from": ("bottom_face", ((_SELF, "FRONT_KEEP"),)),
        "corner_r": _band(
            "WindowCornerR",
            WINDOW_CORNER_R,
            ("WINDOW_CORNER_R", (_SELF, "FRONT_KEEP")),
        ),
        "corner_r_nominal": (WINDOW_CORNER_R, ("WINDOW_CORNER_R",)),
        "corner_count": (4, ("DIMENSION_PREFIXES",)),
    },
    precision={
        "width": _P["WindowWidth"],
        "height": _P["WindowHeight"],
        "left_wall": _P["LeftWall"],
        "bottom_wall": _P["BottomWall"],
        "corner_r": _P["WindowCornerR"],
    },
)
# The thumb-screw tap up through the bottom rail into the window: one native
# callout (Ø.089 THRU, 4-40 UNC THRU), its station .50 from the left face and
# .16 from the sketch face, which states the far wall (WALL .074 MIN).
requirement(
    "thumb_screw_tap",
    kind="threaded_hole",
    faces=(CylinderFace(_TAP_DRILL, contains_y_mm=RAIL_END / 2.0),),
    requirements=("thread", "dia", "thru", "station", "depth_station"),
    fields={
        "at": (list(_SCREW_AT), ("OUTER_WIDTH", "FRAME_DEPTH", _FRAME)),
        "axis": ((0.0, 1.0, 0.0), ("SET_SCREW_TAP_SPEC", _FRAME)),
        "thread": (
            f"{SET_SCREW_TAP_SPEC.size} UNC-2B",
            ("SET_SCREW_TAP_SPEC", (_SELF, "build")),
        ),
        "dia": (
            drilled_limits(_TAP_DRILL, TAP_DRILL_PLACES, unit=UNIT),
            ("SET_SCREW_TAP_SPEC", "UNIT", (_SELF, "TAP_DRILL_PLACES")),
        ),
        "nominal_dia": (_TAP_DRILL, ("SET_SCREW_TAP_SPEC",)),
        # THROUGH_NEXT: through the bottom rail, out into the window.
        "thru": (True, ("SET_SCREW_TAP_SPEC", (_SELF, "build"))),
        "breaks_into": ("window", ("SET_SCREW_TAP_SPEC",)),
        "station": _band(
            "ScrewX", _SCREW_AT[0], ("OUTER_WIDTH", (_SELF, "BOTTOM_KEEP"))
        ),
        "station_nominal": (_SCREW_AT[0], ("OUTER_WIDTH",)),
        "station_from": ("left_face", ((_SELF, "BOTTOM_KEEP"),)),
        "depth_station": _band(
            "ScrewZ", _SCREW_AT[2], ("FRAME_DEPTH", (_SELF, "BOTTOM_KEEP"))
        ),
        "depth_station_nominal": (_SCREW_AT[2], ("FRAME_DEPTH",)),
        "depth_station_from": ("front_face", ((_SELF, "BOTTOM_KEEP"),)),
        "wall_min": (TAP_WALL_MIN_MM, ("TAP_WALL_MIN_MM",)),
        "wall_note": (TAP_WALL_CALLOUT, ("TAP_WALL_CALLOUT", "DIMENSION_CALLOUTS")),
    },
    precision={
        "dia": TAP_DRILL_PLACES,
        "station": _P["ScrewX"],
        "depth_station": _P["ScrewZ"],
    },
)


def _tap_drill_variable(definitions: dict[int, str]) -> str:
    """The one native drill-size variable the callout carries."""
    text = "\n".join(definitions.values())
    found = [name for name in _TAP_DRILL_VARIABLES if f"<{name}>" in text]
    if len(found) != 1:
        raise RuntimeError(f"expected one tap drill-size variable: {definitions!r}")
    return found[0]


# The note's left end: its text (~2.5 mm a character) centres under the
# isometric, ~16 mm below the view's lowest corner (y 0.138).
ISO_VIEW_NOTE_XY = (ISO_CENTER[0] - len(ISOMETRIC_VIEW_NOTE) * 0.0025 / 2.0, 0.121)


def _set_connected_section_lines(drawing_model: Any) -> None:
    """One whole cutting-plane line joins each pair of section arrows (rule 9).

    swDetailingSectionViewLineStyleDisplay (542) = StandardWithConnector (0).
    """
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceInteger(
        _SECTION_LINE_STYLE_DISPLAY, 0, _SECTION_LINE_STANDARD_WITH_CONNECTOR
    ):
        raise RuntimeError("failed to set connected section cutting line")
    if (
        extension.GetUserPreferenceInteger(_SECTION_LINE_STYLE_DISPLAY, 0)
        != _SECTION_LINE_STANDARD_WITH_CONNECTOR
    ):
        raise RuntimeError("section cutting-line style did not persist")


def _configure_section_arrows(drawing_model: Any) -> None:
    """Keep section arrows (7 mm) and A letters (4.5 mm) clear of the .74
    window extension lines without touching any other view's text."""
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    no_opt = _sw_type_info.constant("swDetailingNoOptionSpecified")
    scale_toggle = _sw_type_info.constant("swDetailingScaleWithSectionTextHeight")
    if not extension.SetUserPreferenceToggle(scale_toggle, no_opt, False):
        raise RuntimeError("failed to disable section arrow text-height scaling")
    if bool(extension.GetUserPreferenceToggle(scale_toggle, no_opt)):
        raise RuntimeError("section arrow text-height scaling toggle did not persist")
    arrow_len_pref = _sw_type_info.constant("swDetailingSectionArrowLength")
    if not extension.SetUserPreferenceDouble(
        arrow_len_pref, no_opt, SECTION_ARROW_LENGTH_M
    ):
        raise RuntimeError("failed to set section arrow length")
    applied_len = float(extension.GetUserPreferenceDouble(arrow_len_pref, no_opt))
    if abs(applied_len - SECTION_ARROW_LENGTH_M) > 1e-6:
        raise RuntimeError(
            f"section arrow length did not persist: {applied_len!r} != {SECTION_ARROW_LENGTH_M}"
        )
    text_fmt_pref = _sw_type_info.constant("swDetailingSectionTextFormat")
    text_format = _early_bound(
        extension.GetUserPreferenceTextFormat(text_fmt_pref, no_opt), "ITextFormat"
    )
    text_format.CharHeight = SECTION_ARROW_TEXT_HEIGHT_M
    if not extension.SetUserPreferenceTextFormat(text_fmt_pref, no_opt, text_format):
        raise RuntimeError("failed to set section arrow letter height")
    readback = _early_bound(
        extension.GetUserPreferenceTextFormat(text_fmt_pref, no_opt), "ITextFormat"
    )
    if abs(float(readback.CharHeight) - SECTION_ARROW_TEXT_HEIGHT_M) > 1e-6:
        raise RuntimeError(
            f"section arrow letter height did not persist: {readback.CharHeight!r}"
        )


def caption_without_scale(linked_text: str) -> str:
    """The caption's label line (``<VLNAME>`` and ``<VLLABEL>``) alone."""
    lines = [
        line for line in linked_text.replace("\r\n", "\n").split("\n") if line.strip()
    ]
    kept = [line for line in lines if "<VLSCALE" not in line]
    if (
        len(lines) - len(kept) != 1
        or len(kept) != 1
        or "<VLNAME>" not in kept[0]
        or "<VLLABEL>" not in kept[0]
    ):
        raise RuntimeError(f"caption scale line is not separable: {linked_text!r}")
    return kept[0]


def _drop_sheet_scale_from_caption(adapter: Any, section: Any) -> None:
    """SECTION A-A matches the sheet's 2:1 scale, so its caption prints no
    scale (rule 9). SolidWorks still inserts a scale line when a section carries
    an explicit ``ScaleRatio``; strip it from the linked caption text."""
    native = _early_bound(section, "IView")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if abs(ratio[0] / ratio[1] - SHEET_SCALE[0] / SHEET_SCALE[1]) > 1e-9:
        raise RuntimeError(
            f"pen-frame section A-A is not at the sheet scale: {ratio!r}"
        )
    captions = []
    for raw_note in native.GetNotes() or ():
        note = _early_bound(raw_note, "INote")
        linked_text = str(note.PropertyLinkedText or "")
        if "<VLLABEL>" in linked_text:
            captions.append((note, linked_text))
    if len(captions) != 1:
        raise RuntimeError(
            f"expected one pen-frame section caption, found {len(captions)}"
        )
    note, linked_text = captions[0]
    _telemetry.info(f"pen-frame section A-A caption fields {linked_text!r}")
    if "<VLSCALE" not in linked_text:
        return
    wanted = caption_without_scale(linked_text)
    note.PropertyLinkedText = wanted
    rebuild_drawing(adapter, label="pen-frame section caption without scale")
    if str(note.PropertyLinkedText or "") != wanted:
        raise RuntimeError("pen-frame section caption fields did not persist")


def _section_axes(
    adapter: Any, native: Any
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Sheet directions of model -Z (front face left, back face right) and +Y (up)."""
    native.UpdateViewDisplayGeometry()
    origin, back, top = model_points_in_view(
        adapter,
        native,
        ((0.0, 0.0, 0.0), (0.0, 0.0, -0.001), (0.0, 0.001, 0.0)),
        label="pen-frame section A-A axes",
        names=("origin", "back", "top"),
    )
    return (
        (back[0] - origin[0], back[1] - origin[1]),
        (top[0] - origin[0], top[1] - origin[1]),
    )


def _orient_section(adapter: Any, native: Any, cut: Any) -> None:
    """Third-angle right-side frame: looking along -X, +Y up, -Z right."""
    right, up = _section_axes(adapter, native)
    if right[0] * up[1] - right[1] * up[0] < 0.0:
        reversed_cut = not bool(cut.GetReversedCutDirection())
        cut.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label="pen-frame section reversed")
        if bool(cut.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("pen-frame section A-A cut direction did not persist")
        right, up = _section_axes(adapter, native)
    native.Angle = float(native.Angle) - math.atan2(right[1], right[0])
    rebuild_drawing(adapter, label="pen-frame section turned")
    right, up = _section_axes(adapter, native)
    tolerance = 1e-7
    if (
        right[0] <= 0.0
        or abs(right[1]) > tolerance
        or up[1] <= 0.0
        or abs(up[0]) > tolerance
    ):
        raise RuntimeError(
            f"pen-frame section A-A is not in the right-side frame: {right=}, {up=}"
        )
    _telemetry.info(f"pen-frame section A-A angle={float(native.Angle):.6f} rad")


def _centre_section(adapter: Any, native: Any) -> None:
    """Land the part bounding-box centre on SECTION_CENTER, level with front."""
    anchor = (
        OUTER_WIDTH / 2000.0,
        OUTER_HEIGHT / 2000.0,
        FRAME_DEPTH / 2000.0,
    )
    for attempt in range(5):
        native.UpdateViewDisplayGeometry()
        projected = model_point_in_view(
            adapter, native, anchor, label=f"pen-frame section A-A centre, pass {attempt}"
        )
        if math.dist(projected, SECTION_CENTER) <= 1e-4:
            return
        position = tuple(float(value) for value in native.Position)
        moved = [
            position[axis] + SECTION_CENTER[axis] - projected[axis] for axis in (0, 1)
        ]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to re-centre pen-frame section A-A")
        rebuild_drawing(adapter, label="pen-frame section re-centred")
    raise RuntimeError(f"pen-frame section A-A did not settle on {SECTION_CENTER}")


def _create_center_section(adapter: Any, front: Any) -> Any:
    """Vertical SECTION A-A through the .50 centerline of the front view."""
    line = [
        model_point_in_view(
            adapter,
            front,
            tuple(value / 1000.0 for value in point),
            label="section A-A cutting line",
        )
        for point in SECTION_LINE_MODEL_MM
    ]
    section = create_section_view(
        adapter,
        front,
        line_start=line[0],
        line_end=line[1],
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=SECTION_SCALE,
        label="pen-frame centre section A-A",
    )
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    # Show the far side rail spanning the window so the top and bottom hatched
    # rails stay visibly connected across the through cutout (rule 9).
    if bool(cut.GetDisplayOnlySurfaceCut()):
        cut.SetDisplayOnlySurfaceCut(False)
        rebuild_drawing(adapter, label="pen-frame section shows far wall beyond cut")
        if bool(cut.GetDisplayOnlySurfaceCut()):
            raise RuntimeError("pen-frame section A-A hides geometry beyond the cut")
    _orient_section(adapter, native, cut)
    set_hidden_lines_removed(adapter, section)
    _centre_section(adapter, native)
    _drop_sheet_scale_from_caption(adapter, section)
    position_section_caption(
        adapter, section, SECTION_CAPTION_XY, label="pen-frame section A-A"
    )
    return section


def _offset_screw_z_text(adapter: Any, annotations: list[Any]) -> None:
    """Park the .16's text on its leader shelf and read it back."""
    offset_dimension_text(adapter, annotations, {"ScrewZ": SCREW_Z_TEXT_XY})
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        if dimension_name(adapter, annotation) != "ScrewZ":
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        position = annotation.GetPosition()
        if (
            not bool(display.OffsetText)
            or position is None
            or math.dist(position[:2], SCREW_Z_TEXT_XY) > _TEXT_SETTLE_M
        ):
            raise RuntimeError(
                f"ScrewZ text at {position!r}, not offset to {SCREW_Z_TEXT_XY!r}"
            )


def _center_mark_count(view: Any) -> int:
    """The view's centre-mark annotations (a bare view answers None)."""
    return len(
        _early_bound(view, "IView").GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ()
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pen-frame source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Isometric View Note",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Isometric View Note",
        ),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Pen Frame Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "pen frame; brass stirrup; #4-40 thumb-screw tap",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    _set_connected_section_lines(drawing_model)
    _configure_section_arrows(drawing_model)
    # Set explicit per-view scales so SolidWorks cannot auto-scale and shift picks.
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(2, 1))
    section = _create_center_section(adapter, front)
    bottom = place_view(adapter, str(SOURCE), "*Bottom", *BOTTOM_CENTER, scale=(2, 1))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    # SECTION A-A conveys the through window and bottom-rail-only tap in solid
    # lines, so every view stays hidden-lines-removed (rule 9).
    # finalize_drawing shades the 2:1 isometric with edges at high quality.
    for view in (front, section, bottom, iso):
        set_hidden_lines_removed(adapter, view)

    annotations = [
        *curate_view_dimensions(
            adapter,
            front,
            keep=FRONT_KEEP,
            view_label="front",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
        *curate_view_dimensions(
            adapter,
            bottom,
            keep=BOTTOM_KEEP,
            view_label="bottom",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
    ]
    # Places are authored on the part; the sheet only proves the import kept them.
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    _offset_screw_z_text(adapter, annotations)

    # The template may auto-centermark the tap on view placement, producing
    # duplicate marks (#913). Only add a center mark if none exists, then verify count.
    if _center_mark_count(bottom) == 0 and not auto_center_marks(
        adapter, bottom, holes=True, size=0.0025
    ):
        raise RuntimeError("failed to add ASME center marks to the bottom view")
    if (found := _center_mark_count(bottom)) != 1:
        raise RuntimeError(
            f"bottom view carries {found} centre marks, not the tap's one"
        )
    hole_rim = scan_view_edges(bottom, label="bottom").circle_at(
        HOLE_CENTER_MM,
        blind_cut_dia_mm(SET_SCREW_TAP_SPEC) / 2.0,
        axis=(0.0, 1.0, 0.0),
        label="thumb-screw tap mouth",
    )
    tap_callout = add_native_hole_callout(
        adapter,
        bottom,
        edge=hole_rim.edge,
        callout_xy=HOLE_CALLOUT_XY,
        label="thumb-screw tapped hole",
    )
    # Keep size first with no process prefix; the title block THREADS row owns
    # the 2B class, so the callout reads 4-40 UNC THRU.
    omit_title_block_thread_class(tap_callout, label="thumb-screw tapped hole")
    native = _early_bound(tap_callout, "IDisplayDimension")
    drill_variable = _tap_drill_variable(
        {part: str(native.GetText(part) or "") for part in _CALLOUT_DEFINITION_PARTS}
    )
    set_hole_callout_precision(
        tap_callout, {drill_variable: TAP_DRILL_PLACES}, label="thumb-screw tapped hole"
    )

    add_property_linked_note(adapter, "Isometric View Note", *ISO_VIEW_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Pen Frame Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        # SolidWorks auto-adds a "#4-40 Tapped Hole" note to the bottom view once
        # the hole callout is inserted; remove that duplicate note.
        redundant_note_substrings=("Tapped Hole",),
        expected_redundant_notes=1,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

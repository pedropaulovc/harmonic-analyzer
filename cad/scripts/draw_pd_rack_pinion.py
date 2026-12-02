r"""Create the curated manufacturing drawing for the rack-pinion reduction disc (MHA-PD-06).

Follows the batch gear-drawing pattern (see ``draw_cylinder_gear``). Drawn 1:1;
the 150 physical teeth use the finite 48DP stock #1/reference-135 master.
The face view (``*Front``, the rear face) prints the controlling native
17-tooth actual-flank span, supported blank and bore with its reamed limits.
The bore's fit and the native #0-80 tap callout's assembly transfer are
numbered notes their callouts link (``pd_rack_pinion_callouts``); the span
and the blank link the GEAR DATA block, which names the mesh once with its
backlash acceptance (no bolt-circle position). Section A-A, cut on the bore
axis where the edge view stood, prints the disc thickness (its size envelope
holds the faces parallel, so no frame prints); its 10:1 detail B carries the
bore's front-edge chamfer, which the face view cannot show.
Decimal-inch sheet (#290); the model keeps its millimetre nominals.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    dimension_name,
    place_view,
    view_name,
)

from _check import check
from _com import _early_bound, _read_member
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_sections import create_section_view
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_leader_notes import add_leader_note
from _drawing_leaders import set_near_side_diameter
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _gear_drawing_entities import visible_circle_edge
from _machinist_review_mode import MachinistReviewMode
from _native_axis_datum import add_native_axis_datum
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _session import run_build
from _section_axis import position_section_caption
import _telemetry
from paper_drive_stock_drawing import add_toothspace_callout, require_source_control
from pd_rack_pinion_callouts import (
    BORE_CALLOUT,
    CHAMFER_NOTE,
    DRAWING_NOTES as _SHEET_NOTES,
    FACE_WIDTH_CALLOUT,
    GEAR_DATA_NOTE,
    MESH_CALLOUT,
    SPAN_CALLOUT,
    TAP_CALLOUT_QUALIFIER,
)
from pd_rack_pinion_spec import (
    CUTTER_NUMBER,
    CUTTER_REFERENCE_TEETH,
    DIAMETRAL_PITCH,
    BORE_DIA,
    BORE_FRONT_CHAMFER,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    FACE_WIDTH,
    OUTSIDE_DIA,
    PRESSURE_ANGLE_DEG,
    STOCK_PROFILE,
    TAP_CENTRES,
    TAP_DRILL_DIA,
    TEETH,
    TOOTH_SPACE_GAUGE_PIN_DIA_MM,
    TOOTH_SPACE_CALLOUT,
    TOOTH_SPACE_CALLOUT_PROPERTY,
)
import pd_rack_pinion_spec as _spec
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import limits

# Feature-export declarations (cad/docs/pipeline/features-travelers.md), in
# the model frame: the disc's axis +Z, z = 0 the front face (the one the
# MHA-PD-17 flange clamps), the rear face at z = FACE_WIDTH. The teeth are
# B-spline flanks no selector names, so the gear data the traveler cuts and
# checks to rides on the tip cylinder. The three #0-80 taps are transferred
# at assembly (MHA-PD-00) and are not declared: no traveler op cuts them.
_P = DRAWING_PRECISION_BY_NAME
_PRINT = ("UNIT", "DRAWING_PRECISION_BY_NAME")

part_metadata(
    model_sources=("FACE_WIDTH", "OUTSIDE_DIA", "BORE_DIA"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("FACE_WIDTH",)),
        "outward": ([0.0, 0.0, -1.0], ("FACE_WIDTH",)),
    },
)
requirement(
    "rear_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), FACE_WIDTH),),
    requirements=("width",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": FACE_WIDTH}, ("FACE_WIDTH",)),
        "outward": ([0.0, 0.0, 1.0], ("FACE_WIDTH",)),
        "width": (
            limits(FACE_WIDTH, _P["FaceWidth"], unit=_spec.UNIT),
            ("FACE_WIDTH", *_PRINT),
        ),
        "width_nominal": (FACE_WIDTH, ("FACE_WIDTH",)),
        "width_from": ("front_face", ("FACE_WIDTH",)),
    },
    precision={"width": _P["FaceWidth"]},
)
requirement(
    "tips",
    kind="outside_cylinder",
    faces=(CylinderFace(OUTSIDE_DIA),),
    requirements=("dia", "span", "runout_max"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("FACE_WIDTH",)),
        "axis": ([0.0, 0.0, 1.0], ("FACE_WIDTH",)),
        "dia": (
            limits(OUTSIDE_DIA, _P["OutsideDia"], _spec.OUTSIDE_DIA_BAND, unit=_spec.UNIT),
            ("OUTSIDE_DIA", "OUTSIDE_DIA_BAND", *_PRINT),
        ),
        "nominal_dia": (OUTSIDE_DIA, ("OUTSIDE_DIA",)),
        "length_nominal": (FACE_WIDTH, ("FACE_WIDTH",)),
        # Gear data (pd_rack_pinion_callouts.GEAR_DATA_NOTE): the accepted
        # base tangent span over ``span_teeth`` teeth, and the tooth-space
        # runout to the bore over the gauge pin.
        "span": (list(_spec.SPAN_LIMITS), ("SPAN_LIMITS",)),
        "span_teeth": (_spec.SPAN_TEETH, ("SPAN_TEETH",)),
        "runout_max": (
            _spec.PART_TOOTH_SPACE_RUNOUT_TIR_MM,
            ("PART_TOOTH_SPACE_RUNOUT_TIR_MM",),
        ),
        "runout_pin_dia_mm": (
            TOOTH_SPACE_GAUGE_PIN_DIA_MM,
            ("TOOTH_SPACE_GAUGE_PIN_DIA_MM",),
        ),
        "runout_spaces": (
            _spec.TOOTH_SPACE_SAMPLE_SPACES,
            ("TOOTH_SPACE_SAMPLE_SPACES",),
        ),
        "teeth": (TEETH, ("TEETH",)),
        "cutter_dp": (DIAMETRAL_PITCH, ("DIAMETRAL_PITCH",)),
        "cutter_number": (CUTTER_NUMBER, ("CUTTER_NUMBER",)),
        "plunge_ref_mm": (_spec.WHOLE_DEPTH, ("WHOLE_DEPTH",)),
        "root_dia_ref_mm": (_spec.ROOT_DIA, ("ROOT_DIA",)),
    },
    precision={"dia": _P["OutsideDia"], "span": _spec.SPAN_PLACES},
)
# Ø.480 REAM THRU prints no band (note: the MHA-PD-17 spigot is turned to
# it); ``dia`` is the analysis band, what the reamer is taken to cut.
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(BORE_DIA),),
    requirements=("dia", "thru", "chamfer"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("BORE_DIA",)),
        "axis": ([0.0, 0.0, 1.0], ("BORE_DIA",)),
        "dia": (
            [_spec.BORE_DIA_MIN, _spec.BORE_DIA_MAX],
            ("BORE_DIA_MIN", "BORE_DIA_MAX"),
        ),
        "nominal_dia": (BORE_DIA, ("BORE_DIA",)),
        "thru": (True, ("BORE_DIA",)),
        "process": ("ream", ("BORE_DIA",)),
        # The front entry's .010 X 45° chamfer, a field of the bore it breaks.
        "chamfer": (
            list(_spec.BORE_FRONT_CHAMFER_LIMITS),
            ("BORE_FRONT_CHAMFER_LIMITS",),
        ),
        "chamfer_nominal": (BORE_FRONT_CHAMFER, ("BORE_FRONT_CHAMFER",)),
    },
    precision={"dia": _spec.BORE_PLACES, "chamfer": 3},
)

# The sheet's notes for the feature manifest (export_features._notes_module).
DRAWING_NOTES = _SHEET_NOTES


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_rack_pinion"]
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

SHEET_SCALE = (1.0, 1.0)
VIEW_SCALE = (1, 1)
FRONT_CENTER = (0.220, 0.175)
# Section A-A replaces the edge view and matches its orientation: model +Y up,
# model -Z right, so the clamped front face (z = 0) is its right face.
SECTION_CENTER = (0.320, 0.175)
ISO_CENTER = (0.383, 0.210)  # clears the right zone border
# Static bore seat (clamped to MHA-PD-17 flange): no finish symbol.
# The GEAR DATA block is the sheet's (pd_rack_pinion_callouts.GEAR_DATA_NOTE:
# the part's cutting rows, the mate and its backlash acceptance), top-left.
GEAR_DATA_XY = (0.018, 0.262)
GEAR_DATA_CHAR_HEIGHT = 0.0022
# Numbered notes sit in the lower-left lane under the tap callout shoulder and
# left of the title block (x=0.216).
NOTES_XY = (0.020, 0.080)
# Three rows sit in the upper-right lane above the gear views; x=0.262 routes
# the leader to gap 18 cleanly right of the ToothSpan text.
TOOTH_SPACE_CALLOUT_XY = (0.262, 0.260)
TOOTH_SPACE_CALLOUT_CHAR_HEIGHT = 0.0035  # standard note font
TOOTH_SPACE_GAP_INDEX = 18  # actual upper-right flank under the control-note lane

HALF_OD = OUTSIDE_DIA * VIEW_SCALE[0] / 2000.0
FRONT_FACE_X = SECTION_CENTER[0] + FACE_WIDTH * VIEW_SCALE[0] / 2000.0
_BORE_R = BORE_DIA / 2.0
# A-A's cutting line runs up the face view's vertical centre line through
# the bore axis (model x = 0), past the tooth tips each end, so the cut
# shows the bore's front corner in true shape.
SECTION_LINE_OVERRUN_MM = 4.0
SECTION_LINE_MODEL_M = tuple(
    (0.0, sign * (OUTSIDE_DIA / 2.0 + SECTION_LINE_OVERRUN_MM) / 1000.0, 0.0)
    for sign in (-1.0, 1.0)
)
# The native caption's top centre, under the thickness's text block (its
# ENGAGEMENT row bottoms near y 0.114), clear of the title block (x 0.216+
# from y 0.066 up only).
SECTION_CAPTION_XY = (SECTION_CENTER[0], 0.100)

# DETAIL B: 10:1 native detail of A-A's upper front bore corner showing the
# .010 chamfer, sized by a leadered note (SolidWorks chamfer features have no
# sketch to import into a detail). Fence encloses both chamfer ends, bore wall,
# and front face.
DETAIL_LETTER = "B"
DETAIL_SCALE = (10, 1)
_DS = DETAIL_SCALE[0] / DETAIL_SCALE[1] / 1000.0
DETAIL_FOCUS_MM = (0.0, _BORE_R + 0.25, 0.75)
DETAIL_RADIUS_MM = 1.4
_FENCE_MARGIN_MM = 0.3
_CHAMFER_ENDS_MM = (
    (0.0, _BORE_R + BORE_FRONT_CHAMFER, 0.0),
    (0.0, _BORE_R, BORE_FRONT_CHAMFER),
)
if any(
    math.dist(DETAIL_FOCUS_MM, point) > DETAIL_RADIUS_MM - _FENCE_MARGIN_MM
    for point in _CHAMFER_ENDS_MM
):
    raise AssertionError("detail B's fence must take in both ends of the bore chamfer")
# Left of the face view, under GEAR DATA (its last row near y 0.224) and
# left of the bore's text (x >= 0.140): the circle spans x 0.036..0.064,
# y 0.164..0.192; the label hangs from its top centre under the circle.
DETAIL_CENTER = (0.050, 0.178)
DETAIL_CROP_RADIUS = DETAIL_RADIUS_MM * _DS
DETAIL_LABEL_XY = (DETAIL_CENTER[0], DETAIL_CENTER[1] - DETAIL_CROP_RADIUS - 0.004)
# Detail-B fence letter sits up-left of the fence in the gap between the face
# view's rim and section A-A.
DETAIL_LETTER_XY = (0.304, 0.194)
# Chamfer note sits up-right of the detail circle, above its label and left of
# the bore text, with a straight leader down-left onto the chamfer.
CHAMFER_NOTE_OFFSET = (0.014, 0.013)
_CHAMFER_MID_M = (
    0.0,
    (_BORE_R + BORE_FRONT_CHAMFER / 2.0) / 1000.0,
    BORE_FRONT_CHAMFER / 2000.0,
)

# Bore and blank diameters print near-side (single arrow, no line through
# centre). Leaders leave each block's lower part-side corner, so blocks are
# positioned by that shoulder using estimated (width, height) below.
BORE_TEXT_BLOCK = (0.032, 0.021)
OD_TEXT_BLOCK = (0.035, 0.0138)
# Bore text sits left of the face view, shoulder 15° above horizontal: leader
# crosses the rim to the bore's 165° point, clear of datum A and the 120° tap.
_BORE_SHOULDER = (
    FRONT_CENTER[0] - 0.048,
    FRONT_CENTER[1] + 0.048 * math.tan(math.radians(15.0)),
)
# Blank text sits below the face view, right of the tap's leader, shoulder on
# the -80° ray clear of the rim, tap leader, and span extension lines.
_OD_SHOULDER = (
    FRONT_CENTER[0] + 0.065 * math.cos(math.radians(-80.0)),
    FRONT_CENTER[1] + 0.065 * math.sin(math.radians(-80.0)),
)
NEAR_SIDE_DIAMETERS = ("BoreDia", "OutsideDia")
FRONT_KEEP = {
    "BoreDia": (
        _BORE_SHOULDER[0] - BORE_TEXT_BLOCK[0] / 2.0,
        _BORE_SHOULDER[1] + BORE_TEXT_BLOCK[1] / 2.0,
    ),
    "OutsideDia": (
        _OD_SHOULDER[0] + OD_TEXT_BLOCK[0] / 2.0,
        _OD_SHOULDER[1] + OD_TEXT_BLOCK[1] / 2.0,
    ),
    # Above the cutting line's upper arrow (y ~0.220): value rows and the
    # route line above them sit at y ~0.229..0.243, under the tooth-space
    # control and left of its leader.
    "ToothSpan": (FRONT_CENTER[0], FRONT_CENTER[1] + 0.061),
}
# Below the cut disc, clear of the isometric; text sits right of the front
# face extension line so extension and dimension lines do not strike it.
SECTION_KEEP = {
    "FaceWidth": (FRONT_FACE_X + 0.028, SECTION_CENTER[1] - HALF_OD - 0.012),
}
# Chamfer is sized by CHAMFER_NOTE on detail B. Bore process and note link
# ride under its size on the bore's own leader to avoid converging leaders.
# Tip and span link GEAR DATA; thickness states the screw engagement.
DIMENSION_CALLOUTS = {
    "BoreDia": BORE_CALLOUT,
    "OutsideDia": MESH_CALLOUT,
}
DIMENSION_CALLOUTS_ABOVE = {"ToothSpan": SPAN_CALLOUT}
SECTION_DIMENSION_CALLOUTS = {"FaceWidth": FACE_WIDTH_CALLOUT}
# Lower-left tap callout: leader rises from the block's lower-right corner to
# the lower-left tap's drill circle at 225° (off centre-mark lines), clear of
# the OD and datum A leaders. Pick the lower x < 0 tap explicitly rather than
# letting tie-breaking pick the upper one across the bore. Four-row block grows
# upward from the shoulder under the tip circle.
TAP_TEXT_BLOCK = (0.100, 0.0215)
_TAP_SHOULDER = (FRONT_CENTER[0] - 0.015, FRONT_CENTER[1] - 0.085)
TAP_CALLOUT_XY = (
    _TAP_SHOULDER[0] - TAP_TEXT_BLOCK[0] / 2.0,
    _TAP_SHOULDER[1] + TAP_TEXT_BLOCK[1] / 2.0,
)
_TAP_X, _TAP_Y = min(TAP_CENTRES)  # either x < 0 centre: only |y| is drawn
TAP_SHEET_CENTER = (
    FRONT_CENTER[0] + _TAP_X * VIEW_SCALE[0] / 1000.0,
    FRONT_CENTER[1] - abs(_TAP_Y) * VIEW_SCALE[0] / 1000.0,
)
_TAP_SHEET_RADIUS = TAP_DRILL_DIA * VIEW_SCALE[0] / 2000.0
TAP_PICK = (
    TAP_SHEET_CENTER[0] + _TAP_SHEET_RADIUS * math.cos(math.radians(225.0)),
    TAP_SHEET_CENTER[1] + _TAP_SHEET_RADIUS * math.sin(math.radians(225.0)),
)


_THREAD_CLASS = re.compile(r"\s*-\s*<hw-threadclass>|<hw-threadclass>", re.IGNORECASE)


def tap_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """Drop the thread class the title block's thread row already states, and
    append the mouth-break and transfer lines, in the one thread compartment."""
    if set(definitions) != {5, 6, 7, 8}:
        raise RuntimeError(f"unexpected tap callout parts: {definitions!r}")
    thread_parts = [
        part for part, text in definitions.items() if "<hw-threadclass>" in text.lower()
    ]
    if len(thread_parts) != 1:
        raise RuntimeError(
            f"tap thread line is not in one callout part: {definitions!r}"
        )
    updated = dict(definitions)
    part = thread_parts[0]
    thread = _THREAD_CLASS.sub("", updated[part]).rstrip()
    updated[part] = f"{thread}\n{TAP_CALLOUT_QUALIFIER}"
    return updated


def _set_near_side_diameters(adapter: Any, annotations: list[Any]) -> None:
    """One arrow on the near rim, no line through the centre, for each of
    NEAR_SIDE_DIAMETERS."""
    for name in NEAR_SIDE_DIAMETERS:
        matches = [a for a in annotations if dimension_name(adapter, a) == name]
        if len(matches) != 1:
            raise RuntimeError(f"expected one {name} dimension, found {len(matches)}")
        set_near_side_diameter(matches[0], f"disc {name} near-side leader")
    rebuild_drawing(adapter, label="disc near-side diameter leaders")


def _set_tap_callout_text(display: Any) -> None:
    definitions = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    updated = tap_callout_definitions(definitions)
    for definition_part, writable_part in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition_part] != definitions[definition_part]:
            display.SetText(writable_part, updated[definition_part])
    persisted = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    resolved = {part: str(display.GetText(part) or "") for part in (1, 2, 3, 4)}
    thread = [text for text in resolved.values() if "UNF" in text]
    if (
        persisted != updated
        or len(thread) != 1
        or not thread[0].rstrip().endswith(TAP_CALLOUT_QUALIFIER)
    ):
        raise RuntimeError(
            "rack-pinion tap callout lines did not persist: "
            f"definitions={persisted!r}, resolved={resolved!r}"
        )


def _add_sheet_note(
    adapter: Any,
    text: str,
    xy: tuple[float, float],
    *,
    label: str,
    char_height: float | None = None,
) -> None:
    """Place one free note of the sheet's own text at ``xy`` (its top-left),
    at ``char_height`` when given, and read its text back."""
    note = add_note(adapter, text, *xy)
    if note is None:
        raise RuntimeError(f"failed to add the {label} note")
    note = _early_bound(note, "INote")
    if char_height is not None:
        annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
        text_format = annotation.GetTextFormat(0)
        if text_format is None:
            raise RuntimeError(f"the {label} note has no text format")
        text_format.CharHeight = float(char_height)
        if annotation.SetTextFormat(0, False, text_format) is not True:
            raise RuntimeError(f"failed to set the {label} note's text height")
    printed = str(note.GetText() or "").replace("\r\n", "\n")
    if printed != text:
        raise RuntimeError(f"the {label} note reads {printed!r}, not {text!r}")


def _section_axes(adapter: Any, native: Any) -> tuple[tuple[float, float], ...]:
    """Sheet vectors of model -Z and +Y (1 mm each) in section A-A."""
    origin, right, up = model_points_in_view(
        adapter,
        native,
        [(0.0, 0.0, 0.0), (0.0, 0.0, -0.001), (0.0, 0.001, 0.0)],
        label="section A-A axes",
    )
    return tuple((p[0] - origin[0], p[1] - origin[1]) for p in (right, up))


def _orient_section(adapter: Any, section: Any) -> None:
    """Model +Y up and model -Z right in section A-A, as in the *Right edge
    view it replaces (draw_fr_top_frame ``_orient_cut_section``): a cut that
    looks the other way mirrors the pair, so its direction is reversed first,
    then the view is turned."""
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    horizontal, vertical = _section_axes(adapter, native)
    if horizontal[0] * vertical[1] - horizontal[1] * vertical[0] < 0.0:
        reversed_cut = not bool(cut.GetReversedCutDirection())
        cut.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label="disc section A-A cut reversed")
        if bool(cut.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("disc section A-A cutting direction did not persist")
        horizontal, vertical = _section_axes(adapter, native)
    native.Angle = float(native.Angle) - math.atan2(horizontal[1], horizontal[0])
    rebuild_drawing(adapter, label="disc section A-A turned")
    horizontal, vertical = _section_axes(adapter, native)
    if (
        horizontal[0] <= 0.0
        or abs(horizontal[1]) > 1e-8
        or vertical[1] <= 0.0
        or abs(vertical[0]) > 1e-8
    ):
        raise RuntimeError(
            f"disc section A-A axes did not persist: {horizontal=}, {vertical=}"
        )


def _centre_section(adapter: Any, section: Any) -> None:
    """Land the disc's mid-thickness on its axis on SECTION_CENTER; a
    section's Position is its cut-plane origin, not its outline's centre
    (draw_pd_platen ``_centre_section``)."""
    native = _early_bound(section, "IView")
    anchor = (0.0, 0.0, FACE_WIDTH / 2000.0)
    for attempt in range(4):
        native.UpdateViewDisplayGeometry()
        projected = model_point_in_view(
            adapter, native, anchor, label=f"section A-A centre, pass {attempt}"
        )
        if math.dist(projected, SECTION_CENTER) <= 1e-4:
            return
        position = tuple(float(value) for value in native.Position)
        moved = [position[axis] + SECTION_CENTER[axis] - projected[axis] for axis in (0, 1)]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to re-centre disc section A-A")
        rebuild_drawing(adapter, label="disc section A-A re-centred")
    raise RuntimeError(f"disc section A-A centre stands at {projected}, not {SECTION_CENTER}")


def _bore_section(adapter: Any, front: Any) -> Any:
    """Full section A-A on the bore axis, in the edge view's place."""
    line = model_points_in_view(
        adapter, front, list(SECTION_LINE_MODEL_M), label="section A-A line"
    )
    section = create_section_view(
        adapter,
        front,
        line_start=line[0],
        line_end=line[1],
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="disc bore section",
    )
    _orient_section(adapter, section)
    set_hidden_lines_removed(adapter, section)
    _centre_section(adapter, section)
    position_section_caption(adapter, section, SECTION_CAPTION_XY, label="disc section A-A")
    return section


def _chamfer_detail(adapter: Any, section: Any) -> Any:
    """Native 10:1 detail B of the bore's upper front corner in section A-A
    (draw_dt_crank_handle ``_ferrule_seat_detail``): fence, scale, outline,
    label and letter each read back."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    parent = _early_bound(section, "IView")
    if not drawing.ActivateView(view_name(adapter, section)):
        raise RuntimeError("failed to activate detail B's parent section")
    draw.ClearSelection2(True)
    center = model_point_in_view(
        adapter,
        section,
        tuple(value / 1000.0 for value in DETAIL_FOCUS_MM),
        label="detail B fence centre",
    )
    parent_scale = VIEW_SCALE[0] / VIEW_SCALE[1] / 1000.0
    sheet_xy = [center[:2], (center[0] + DETAIL_RADIUS_MM * parent_scale, center[1])]
    sketch = _early_bound(parent.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in sheet_xy:
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    # Add directly to the sketch DB so SolidWorks does not snap the circle to
    # nearby section edges; read the fence back before creating the detail.
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        fence = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if fence is None:
        raise RuntimeError("failed to create detail B's fence")
    arc = _early_bound(fence, "ISketchArc")
    placed = _early_bound(arc.GetCenterPoint2(), "ISketchPoint")
    placed_centre = [float(adapter._get_attr_or_call(placed, axis)) for axis in "XY"]
    if math.dist(placed_centre, points[0][:2]) > 1e-9 or not math.isclose(
        float(arc.GetRadius()), math.dist(points[0][:2], points[1][:2]), abs_tol=1e-9
    ):
        raise RuntimeError("detail B's fence moved from where it was placed")
    draw.ClearSelection2(True)
    if not _early_bound(fence, "ISketchSegment").Select4(False, None):
        raise RuntimeError("failed to select detail B's fence")
    detail = drawing.CreateDetailViewAt4(
        *DETAIL_CENTER,
        0.0,
        0,  # swDetViewSTANDARD
        *DETAIL_SCALE,
        DETAIL_LETTER,
        1,  # swDetCircleCIRCLE
        True,
        False,
        False,
        5,
    )
    if detail is None:
        raise RuntimeError("CreateDetailViewAt4 returned no detail B")
    detail = _early_bound(detail, "IView")
    detail.ScaleRatio = double_array([float(value) for value in DETAIL_SCALE])
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    ratio = tuple(float(value) for value in detail.ScaleRatio)
    if len(ratio) != 2 or not math.isclose(
        ratio[0] / ratio[1], DETAIL_SCALE[0] / DETAIL_SCALE[1]
    ):
        raise RuntimeError(f"detail B scale {ratio!r}, expected {DETAIL_SCALE!r}")
    outline = tuple(float(value) for value in detail.GetOutline())
    position = tuple(float(value) for value in detail.Position)
    if len(outline) != 4 or len(position) != 2:
        raise RuntimeError("detail B has invalid bounds")
    span = 2.0 * DETAIL_CROP_RADIUS
    _telemetry.info(
        f"detail B outline {outline[2] - outline[0]:.5f} x "
        f"{outline[3] - outline[1]:.5f} m (fence {span:.5f})"
    )
    if min(outline[2] - outline[0], outline[3] - outline[1]) < 0.95 * span:
        raise RuntimeError(f"detail B is smaller than its fence: {outline}")
    target = [
        position[axis] + DETAIL_CENTER[axis] - (outline[axis] + outline[axis + 2]) / 2.0
        for axis in range(2)
    ]
    if not detail.SetViewPosition(double_array(target), False):
        raise RuntimeError("failed to position detail B")
    draw.EditRebuild3()
    notes = tuple(_read_member(detail, "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native detail B label, found {len(notes)}")
    note = _early_bound(notes[0], "INote")
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    label_xyz = (*DETAIL_LABEL_XY, 0.0)
    if not annotation.SetPosition2(*label_xyz):
        raise RuntimeError("failed to position detail B's label")
    draw.EditRebuild3()
    actual = tuple(float(value) for value in _read_member(annotation, "GetPosition"))
    if math.dist(actual, label_xyz) > 1e-8:
        raise RuntimeError(f"detail B's label position did not persist: {actual}")
    circles = tuple(_read_member(parent, "GetDetailCircles") or ())
    if len(circles) != 1:
        raise RuntimeError(
            f"expected one detail circle on section A-A, found {len(circles)}"
        )
    circle = _early_bound(circles[0], "IDetailCircle")
    circle.SetLabelPosition(*DETAIL_LETTER_XY)
    draw.EditRebuild3()
    letter = tuple(float(value) for value in circle.GetLabelPosition())
    if len(letter) != 2 or math.dist(letter, DETAIL_LETTER_XY) > 1e-8:
        raise RuntimeError(f"detail B's letter did not persist: {letter}")
    return detail


def _chamfer_note(adapter: Any, detail: Any) -> Any:
    """CHAMFER_NOTE on detail B, owned by the detail, its straight leader's
    tip on the chamfer's mid-point as the detail's own transform projects it
    (add_leader_note reads the tip back); the tip must fall inside the
    detail's outline, or the arrow would point at nothing."""
    tip = model_point_in_view(adapter, detail, _CHAMFER_MID_M, label="detail B chamfer")
    outline = tuple(float(value) for value in _early_bound(detail, "IView").GetOutline())
    if not (outline[0] < tip[0] < outline[2] and outline[1] < tip[1] < outline[3]):
        raise RuntimeError(f"detail B's chamfer {tip} projects outside its outline {outline}")
    return add_leader_note(
        adapter,
        CHAMFER_NOTE,
        text_xy=(tip[0] + CHAMFER_NOTE_OFFSET[0], tip[1] + CHAMFER_NOTE_OFFSET[1]),
        attach_xy=tip,
        label="bore front chamfer",
        view=detail,
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open rack-pinion source", adapter.open_model(str(SOURCE)))
    properties = read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            TOOTH_SPACE_CALLOUT_PROPERTY,
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            TOOTH_SPACE_CALLOUT_PROPERTY,
        ),
    )
    require_source_control(
        properties[TOOTH_SPACE_CALLOUT_PROPERTY], TOOTH_SPACE_CALLOUT,
        label="rack-pinion tooth-space control",
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("pd-rack-pinion"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Rack-Pinion Disc Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: (
                f"reducer disc; brass; {TEETH} physical teeth; {DIAMETRAL_PITCH:g}DP "
                f"PA{PRESSURE_ANGLE_DEG:g}; stock #{CUTTER_NUMBER}/ref{CUTTER_REFERENCE_TEETH}"
            ),
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    for view in (front, iso):
        set_hidden_lines_removed(adapter, view)
    section = _bore_section(adapter, front)

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    section_annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="section A-A",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them.
    assert_imported_precision(
        adapter, [*front_annotations, *section_annotations], DRAWING_PRECISION_BY_NAME
    )
    set_dimension_callouts(adapter, front_annotations, DIMENSION_CALLOUTS)
    set_dimension_callouts(
        adapter, front_annotations, DIMENSION_CALLOUTS_ABOVE, location="above"
    )
    set_dimension_callouts(adapter, section_annotations, SECTION_DIMENSION_CALLOUTS)
    # Detail B after every import: it imports nothing, and its note is the
    # chamfer's only size.
    detail = _chamfer_detail(adapter, section)
    set_hidden_lines_removed(adapter, detail)
    _chamfer_note(adapter, detail)
    _set_near_side_diameters(adapter, front_annotations)
    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to disc bore")
    bore_edge = visible_circle_edge(adapter, front, BORE_DIA)

    add_native_axis_datum(
        adapter,
        front,
        entity=bore_edge,
        source_path=SOURCE,
        radius_m=BORE_DIA / 2000.0,
        datum="A",
        label="disc bore axis",
        shoulder=True,
        stability_tolerance_m=0.0001,
    )
    # The tooth-space control reads datum A above, the bore, at the shop row;
    # the assembled limit is MHA-PD-00's centring at the transfer step.
    add_toothspace_callout(
        adapter,
        front,
        profile=STOCK_PROFILE,
        actual_pin_diameter_mm=TOOTH_SPACE_GAUGE_PIN_DIA_MM,
        rotate_rad=math.pi / TEETH + TOOTH_SPACE_GAP_INDEX * 2.0 * math.pi / TEETH,
        axial_station_mm=FACE_WIDTH,
        property_name=TOOTH_SPACE_CALLOUT_PROPERTY,
        note_xy=TOOTH_SPACE_CALLOUT_XY,
    )

    # The native thread and drill ride the callout; the mouth breaks and the
    # link to the assembly-transfer note are the sheet's lines under it.
    tap_callout = add_native_hole_callout(
        adapter,
        front,
        edge_xy=TAP_PICK,
        callout_xy=TAP_CALLOUT_XY,
        label="#0-80 transferred disc taps",
    )
    _set_tap_callout_text(tap_callout)
    set_hole_callout_precision(
        tap_callout, {"hw-thrutapdrldia": 3}, label="#0-80 transferred disc taps"
    )

    _add_sheet_note(
        adapter,
        GEAR_DATA_NOTE,
        GEAR_DATA_XY,
        label="gear data",
        char_height=GEAR_DATA_CHAR_HEIGHT,
    )
    _add_sheet_note(adapter, DRAWING_NOTES, NOTES_XY, label="numbered")
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Rack-Pinion Disc Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        # SolidWorks pins its own "... Tapped Hole" note to the face view once
        # the tap carries a hole callout; the callout already states it.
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

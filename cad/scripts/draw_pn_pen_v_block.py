r"""Create the curated machinist drawing for the pen v-block.

The SLDPRT remains authoritative.  This recipe supplies only the v-block's
views, the placement of its imported model dimensions, the two native hole
callouts and the isometric's scale note; sheet/template and export behavior
lives in ``_drawing_common``.  Dimension import and curation live in
``_drawing_hidden_sketches`` (the part saves its reference sketches hidden;
each shows in the view that dimensions it); places and the pivot band are
authored on the part (``pn_pen_v_block_spec``).

The views follow the part frame (x 0 the paper end, z 0 the neck's front
face); every feature is located across the depth from the body's front face
(z BODY_Z0), the print's one depth datum:

* front: ``*Back`` looks at the body's front face, where the set screw
  enters, so the paper end is on the RIGHT; the neck's front face stands back
  from it at the step.  It carries the height and the tap's two coordinates,
  the tap's wall to the step (RV-01, from the part's hidden TapWallReference
  sketch, shown in that view only), the tap's native callout, and section
  A-A's cutting line on the pivot-bore axis.
* right (third angle, right of the ``*Back`` face): ``*Left``, the paper end,
  shows the neck's end face with the V in solid lines and the body's wider
  faces beyond it.  Under it, one baseline row from the body's front face:
  the V's two mouth edges; at the back mouth corner, out of the view in the
  wedge vertically opposite the groove's, the flanks' "2X 45°" to the bottom
  face, its short arc at the corner and its text offset right of the view;
  under the V's apex flat, inside the opening, its width; right of the view,
  the flat's reference height.  Its inside corners print nothing: the title
  block's INSIDE CORNERS R.040 MAX governs them.
  Through the V it looks along
  the open relief slot: the V is cut on past the step
  (``pn_pen_v_block_spec.V_CUT_LENGTH``), so no brass shows inside it.
* bottom: ``*Bottom`` turned 180 degrees to keep the front view's X, looking
  up into the V and the relief; through the relief the roof shows the pivot
  bore.  It carries the stations from the paper end and the overall length
  under it, the neck's two faces and the
  body's back face from the body's front face (right of the paper end, where
  the neck's step is an outline change) and the pivot bore's #30 drilled
  diameter.
* section A-A through the pivot-bore axis: bore, tap and relief in one cut,
  looking toward the free end as the paper-end view does (front face on the
  left in both); it carries both relief walls from the body's front face and
  their height, the pivot bore's station from that face, and the bore's top
  chamfer.  The tap, cut on its axis, shows its cosmetic thread's major
  diameter as thin solid lines.

No datums, frames, basic dimensions or roughness (drawing-simplicity-policy.md
rules 5 and 6), no note block: material and finish ride the title block.  The
sheet prints decimal inch (the part's ``drawing_unit: in``) and runs 4:1; the
tap callout's drill diameter prints .XXX.  The isometric runs 3:2.

Run with SolidWorks open::

    uv run python cad\scripts\draw_pn_pen_v_block.py pn-pen-v-block
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    auto_center_marks,
    dimension_name,
    place_view,
    view_name,
)

from _check import check
from _com import _early_bound
from _drawing_section_identity import (
    _SectionVisibilityIdentity,
    _resolve_section_visibility_view,
    _section_visibility_identity,
)
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_detail_projection import settle_detail_projection
from _drawing_dimension_import import import_cosmetic_threads
from _drawing_dimensions import (
    assert_imported_precision,
    offset_dimension_text,
    set_dimension_callouts,
)
from _drawing_edges import scan_view_edges
from _drawing_hidden_sketches import curate_view_dimensions, part_sketches_shown
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_leaders import set_near_side_diameter
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _hole_callout_thread_class import omit_title_block_thread_class
from _hole_spec import TAP_DRILL_MM
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _printed_tolerance import angular_band_deg
from _paths import CAD_ROOT
from _section_axis import position_section_caption
from _session import run_build
import _telemetry
from pn_pen_v_block_spec import (
    BLOCK_HEIGHT,
    BLOCK_LENGTH,
    BODY_DEPTH,
    BODY_Z0,
    BODY_Z1,
    DEPTH_MID_Z,
    DIMENSION_CALLOUTS,
    DIMENSION_CALLOUTS_ABOVE,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    INSIDE_CORNER_R_MAX,
    ISOMETRIC_VIEW_SCALE,
    NECK_BREAK_FULL_X,
    NECK_EDGE_BREAK,
    NECK_DEPTH,
    PIVOT_BORE_DIA,
    PIVOT_BORE_TOP_CHAMFER,
    PIVOT_BORE_X,
    PIVOT_CHAMFER_BAND,
    RELIEF_CORNER_R,
    RELIEF_HEIGHT,
    RELIEF_X0,
    RELIEF_Z0,
    RELIEF_Z1,
    SECTION_REFERENCE_SKETCHES,
    SET_SCREW_TAP_SPEC,
    SET_SCREW_Y,
    TAP_WALL_MIN_BAND,
    TAP_WALL_MIN_MM,
    TAP_WALL_START_X,
    UNIT,
    V_ANGLE_DEG,
    V_FLANK_ANGLE_DEG,
    V_FLAT_WIDTH,
    V_FLAT_Y,
    V_MOUTH_Z0,
    V_MOUTH_Z1,
    depth_station,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pn_pen_v_block"]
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

SHEET_SCALE = (4.0, 1.0)
VIEW_SCALE = (4, 1)
ISO_SCALE = ISOMETRIC_VIEW_SCALE
_S = VIEW_SCALE[0] / VIEW_SCALE[1] / 1000.0  # sheet metres per model mm

# Sheet layout (m) at 4:1: front view top-left stacked above bottom view
# (both left of the title block at x=0.216); right end view and section A-A
# share the front row. The 3:2 isometric sits below the end view, clear of
# PivotDia's callout and the title block, with its scale note to the right.
FRONT_CENTER = (0.100, 0.192)
BOTTOM_CENTER = (FRONT_CENTER[0], 0.0836)
RIGHT_CENTER = (0.232, FRONT_CENTER[1])
SECTION_CENTER = (0.350, FRONT_CENTER[1])
ISO_CENTER = (0.315, 0.097)
ISO_NOTE_XY = (0.350, 0.097)
# Tap callout centered above the end view, right of section line A and clear
# of the pivot chamfer line, with its leader running up-right from the tap.
TAP_CALLOUT_XY = (0.200, 0.252)
# Section A-A's cutting line: the pivot-bore axis (x = PIVOT_BORE_X), 1.5 mm
# past the bottom and top faces, so the cut closes across the whole block.
SECTION_LINE_MODEL_MM = (
    (PIVOT_BORE_X, -1.5, BODY_Z0),
    (PIVOT_BORE_X, BLOCK_HEIGHT + 1.5, BODY_Z0),
)

# Every view's centre: the body runs BODY_Z0..BODY_Z1 about the mid-depth.
_CX, _CY, _CZ = BLOCK_LENGTH / 2.0, BLOCK_HEIGHT / 2.0, DEPTH_MID_Z
_TAP_DRILL_R = TAP_DRILL_MM[SET_SCREW_TAP_SPEC.size] / 2.0


def _fx(model_x_mm: float) -> float:
    """Sheet X of a model-X point in the front (``*Back``) and bottom views:
    both run model +X to the sheet's left (the paper end on the right)."""
    return FRONT_CENTER[0] - (model_x_mm - _CX) * _S


def _fy(model_y_mm: float) -> float:
    return FRONT_CENTER[1] + (model_y_mm - _CY) * _S


def _bz(model_z_mm: float) -> float:
    """Sheet Y of a model-Z point in the turned bottom view: the front faces
    toward the front view above it."""
    return BOTTOM_CENTER[1] - (model_z_mm - _CZ) * _S


def _rz(model_z_mm: float) -> float:
    """Sheet X of a model-Z point in the paper-end view: the front faces on its
    left, next to the front view."""
    return RIGHT_CENTER[0] + (model_z_mm - _CZ) * _S


def _ry(model_y_mm: float) -> float:
    return RIGHT_CENTER[1] + (model_y_mm - _CY) * _S


def _sz(model_z_mm: float) -> float:
    """Sheet X of a model-Z point in section A-A: it looks toward the free end
    (+X), as the paper-end view beside it does, so the body's front face
    (where the tap enters) is on its LEFT in both (``_orient_section``)."""
    return SECTION_CENTER[0] + (model_z_mm - _CZ) * _S


def _sy(model_y_mm: float) -> float:
    return SECTION_CENTER[1] + (model_y_mm - _CY) * _S


# Front view: height left; tap coordinates right and below the view. TapWall
# sits between the view and TapX (11 mm below bottom face, clear of section
# line A's lower arrow and the tap callout leader above).
_SECTION_ARROW_Y = _fy(SECTION_LINE_MODEL_MM[0][1])
FRONT_KEEP = {
    "Height": (_fx(BLOCK_LENGTH) - 0.014, _fy(_CY)),
    "SetScrewY": (_fx(0.0) + 0.010, _fy(SET_SCREW_Y / 2.0)),
    "SetScrewX": (_fx(PIVOT_BORE_X / 4.0), _fy(0.0) - 0.020),
    "TapWallMin": (
        _fx(TAP_WALL_START_X - TAP_WALL_MIN_MM / 2.0),
        _SECTION_ARROW_Y - 0.005,
    ),
}
# TapWall's 6.5 mm span cannot hold its two-row text, so OffsetText places
# it on a leader right of the dimension line between the view and TapX.
TAP_WALL_TEXT_XY = (0.134, _fy(0.0) - 0.007)
_TEXT_SETTLE_M = 0.0005
# Paper-end view:
# - V mouth edges nested below the view from the body's front face (neck faces
#   and overall depth print in the bottom view).
# - VFlankAngle ("2X 45°") arc sits in the vertically opposite wedge below the
#   back mouth corner; text is offset right of the view, clear of section A-A.
# - Apex flat width sits inside the V opening; its height reference sits right.
# - Neck edge break ("2X .080 X 45°", CLEARS MHA-PN-01, owner ruling
#   2026-11-23) sits above the view, clear of the tap callout and section A-A.
_END_ROW = 0.007
# The flank's continuation past the corner runs down-right at the flank's
# angle under the bottom face's line; the arc sits on the bisector between.
_FLANK_ARC_BEARING = -math.radians(90.0 - V_ANGLE_DEG / 2.0) / 2.0
_FLANK_ARC_RUN = 0.012
FLANK_ANGLE_TEXT_XY = (_rz(BODY_Z1) + 0.0125, _ry(0.0) - 0.0205)
RIGHT_KEEP = {
    "VMouthZ0": ((_rz(BODY_Z0) + _rz(V_MOUTH_Z0)) / 2.0, _ry(0.0) - 0.006),
    "VMouthZ1": (_rz(_CZ), _ry(0.0) - 0.006 - _END_ROW),
    # The arc's position: the text is offset to FLANK_ANGLE_TEXT_XY after.
    "VFlankAngle": (
        _rz(V_MOUTH_Z1) + _FLANK_ARC_RUN * math.cos(_FLANK_ARC_BEARING),
        _ry(0.0) + _FLANK_ARC_RUN * math.sin(_FLANK_ARC_BEARING),
    ),
    "VFlatWidth": (RIGHT_CENTER[0], _ry(V_FLAT_Y) - 0.0066),
    "VFlatY": (_rz(BODY_Z1) + 0.012, _ry(V_FLAT_Y / 2.0)),
    "NeckBreak": (0.270, _ry(BLOCK_HEIGHT) + 0.016),
}
# Bottom view (front faces at top):
# - Stations from paper end nested below the view (relief step, pivot axis,
#   overall length).
# - Neck faces and body depth nested right of the paper end from body's front
#   face at the step.
# - PivotDia callout sits below them, right of the paper end and left of the
#   title block, using set_near_side_diameter so no leader crosses the bore.
_PAPER_ROW = 0.0065
_NECK_ROW_X = _fx(0.0) + 0.0055
# Step corner radius (2X R.065) sits off the part in the open field right of
# the bottom view above the title block; leader exits near corner at ~3 deg.
_CORNER_CENTRE = (_fx(RELIEF_X0 + RELIEF_CORNER_R), _bz(RELIEF_Z0 + RELIEF_CORNER_R))
_CORNER_TEXT_HALF_W = 0.0207
_CORNER_SHELF_DROP = 0.0077
_CORNER_LEADER_RISE_DEG = 3.0
_CORNER_TEXT_LEFT = _NECK_ROW_X + _END_ROW + 0.008 + 0.0075
BOTTOM_KEEP = {
    "ReliefX0": (_fx(RELIEF_X0 / 2.0), _bz(BODY_Z1) - _PAPER_ROW),
    "PivotX": (_fx(PIVOT_BORE_X / 2.0), _bz(BODY_Z1) - 2 * _PAPER_ROW),
    "Length": (_fx(BLOCK_LENGTH) + 0.025, _bz(BODY_Z1) - 3 * _PAPER_ROW),
    "NeckZ0": (_NECK_ROW_X, (_bz(BODY_Z0) + _bz(0.0)) / 2.0),
    "NeckZ1": (_NECK_ROW_X + _END_ROW, (_bz(BODY_Z0) + _bz(NECK_DEPTH)) / 2.0),
    "Depth": (
        _NECK_ROW_X + _END_ROW + 0.008,
        (_bz(NECK_DEPTH) + _bz(DEPTH_MID_Z)) / 2.0,
    ),
    "PivotDia": (_fx(0.0) + 0.040, _bz(NECK_DEPTH) - 0.0067),
    "ReliefCornerR": (
        _CORNER_TEXT_LEFT + _CORNER_TEXT_HALF_W,
        _CORNER_CENTRE[1]
        + (_CORNER_TEXT_LEFT - _CORNER_CENTRE[0])
        * math.tan(math.radians(_CORNER_LEADER_RISE_DEG))
        + _CORNER_SHELF_DROP,
    ),
}
# Section A-A (same orientation as end view: body front face on left):
# - Relief walls nested below bottom face from front face; relief height right.
# - PivotZ sits above top face from front face to bore centerline.
# - PivotChamfer text sits left of the bore's far rim so its wide callout line
#   runs left away from the sheet border and clears PivotZ below.
SECTION_KEEP = {
    "ReliefZ0": (
        (_sz(BODY_Z0) + _sz(RELIEF_Z0)) / 2.0,
        _sy(0.0) - 0.0085,
    ),
    "ReliefZ1": (_sz(_CZ) - 0.006, _sy(0.0) - 0.0155),
    "ReliefHeight": (_sz(BODY_Z1) + 0.012, _sy(RELIEF_HEIGHT / 2.0)),
    "PivotZ": (_sz((BODY_Z0 + _CZ) / 2.0), _sy(BLOCK_HEIGHT) + 0.008),
    "PivotChamferSize": (
        _sz(_CZ + PIVOT_BORE_DIA / 2.0 + PIVOT_BORE_TOP_CHAMFER) - 0.021,
        _sy(BLOCK_HEIGHT) + 0.023,
    ),
}
# SECTION A-A caption lowered 23 mm below bottom face to clear ReliefZ1; no
# scale printed because section matches the 4:1 sheet scale.
SECTION_CAPTION_XY = (SECTION_CENTER[0], _sy(0.0) - 0.023)
SECTION_CAPTION_TEXT = "<VLNAME> <VLLABEL>"
# Section A-A cuts the set-screw tap on its axis. Move its cosmetic thread
# onto a thin continuous layer so SolidWorks does not render it dashed.
SECTION_THREAD_LAYER = "TAP-THREAD-SECTION"
TAPPED_HOLE_NOTE = f"{SET_SCREW_TAP_SPEC.size} Tapped Hole"
_COSMETIC_THREAD_ANNOTATION = 1  # swAnnotationType_e.swCosmeticThread


def _offset_tap_wall_text(adapter: Any, annotations: list[Any]) -> None:
    """Park the tap wall's text on its leader shelf and read it back."""
    offset_dimension_text(adapter, annotations, {"TapWallMin": TAP_WALL_TEXT_XY})
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        if dimension_name(adapter, annotation) != "TapWallMin":
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        position = annotation.GetPosition()
        if (
            not bool(display.OffsetText)
            or position is None
            or math.dist(position[:2], TAP_WALL_TEXT_XY) > _TEXT_SETTLE_M
        ):
            raise RuntimeError(
                f"tap wall text at {position!r}, not offset to {TAP_WALL_TEXT_XY!r}"
            )


def _place_flank_angle(adapter: Any, annotations: list[Any]) -> None:
    """Keep the flanks' angle arc short at the back mouth corner and move only
    its text off the part (draw_pd_transgear_thumbnut's countersink angle).

    An angular dimension's arc runs through its text's position: the arc
    goes first (no offset, RIGHT_KEEP), then the text, offset on a leader.
    Both positions are read back.
    """
    name = "VFlankAngle"
    matches = [item for item in annotations if dimension_name(adapter, item) == name]
    if len(matches) != 1:
        raise RuntimeError(f"v-block needs one native {name}, got {len(matches)}")
    annotation = _early_bound(matches[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    # An inherited offset would move only the text, leaving the arc behind.
    display.OffsetText = False
    if bool(display.OffsetText):
        raise RuntimeError("v-block flank angle offset could not be reset")
    if not annotation.SetPosition2(*RIGHT_KEEP[name], 0.0):
        raise RuntimeError("failed to position the v-block flank angle arc")
    arc_position = annotation.GetPosition()
    if (
        not arc_position
        or math.dist((float(arc_position[0]), float(arc_position[1])), RIGHT_KEEP[name])
        > 1e-5
    ):
        raise RuntimeError(f"v-block flank angle arc did not persist: {arc_position!r}")
    offset_dimension_text(adapter, [annotation], {name: FLANK_ANGLE_TEXT_XY})
    if not bool(display.OffsetText):
        raise RuntimeError("v-block flank angle text did not stay offset")
    position = annotation.GetPosition()
    if (
        not position
        or math.dist((float(position[0]), float(position[1])), FLANK_ANGLE_TEXT_XY)
        > 1e-5
    ):
        raise RuntimeError(f"v-block flank angle text did not persist: {position!r}")


def _section_thread_on_visible_layer(adapter: Any, section: Any) -> None:
    """Import section A-A's cosmetic thread and print it thin and solid.

    draw_fr_harmonic_base's section import (at least one native instance
    required) and draw_sm_knife_mount._layer_cosmetic_threads' layer: created
    thin continuous (``ILayerMgr::AddLayer``), its state and every thread
    annotation's layer read back.
    """
    threads = import_cosmetic_threads(adapter, section)
    if threads[1] < 1:
        raise RuntimeError("section A-A has no native cosmetic-thread instance")
    draw = adapter.currentModel
    manager = _early_bound(draw.GetLayerManager(), "ILayerMgr")
    layer = manager.GetLayer(SECTION_THREAD_LAYER)
    if layer is None:
        # COLORREF black, swLineCONTINUOUS (0), swLW_THIN (0).
        if (
            int(
                manager.AddLayer(
                    SECTION_THREAD_LAYER, "section A-A tap thread", 0, 0, 0
                )
            )
            != 1
        ):
            raise RuntimeError(f"failed to add layer {SECTION_THREAD_LAYER}")
        layer = manager.GetLayer(SECTION_THREAD_LAYER)
    layer = _early_bound(layer, "ILayer")
    layer.Visible = True
    if not bool(layer.Visible) or int(layer.Style) != 0 or int(layer.Width) != 0:
        raise RuntimeError(
            f"layer {SECTION_THREAD_LAYER} reads visible={layer.Visible!r}, style "
            f"{layer.Style!r}, width {layer.Width!r}; wanted visible thin continuous"
        )
    moved = 0
    for raw_annotation in _early_bound(section, "IView").GetAnnotations() or ():
        annotation = _early_bound(raw_annotation, "IAnnotation")
        if int(annotation.GetType()) != _COSMETIC_THREAD_ANNOTATION:
            continue
        annotation.Layer = SECTION_THREAD_LAYER
        if str(annotation.Layer or "") != SECTION_THREAD_LAYER:
            raise RuntimeError(
                f"a cosmetic thread refused layer {SECTION_THREAD_LAYER}"
            )
        moved += 1
    if moved < 1:
        raise RuntimeError("section A-A lists no cosmetic-thread annotation to layer")
    rebuild_drawing(adapter, label=f"cosmetic threads to {SECTION_THREAD_LAYER}")
    # SolidWorks' automatic "#4-40 Tapped Hole" note is swept once by
    # finalize_drawing; the section import adds none.
    _telemetry.info(
        f"section A-A cosmetic threads: seeds/instances={threads!r}, {moved} on "
        f"{SECTION_THREAD_LAYER}"
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pen-v-block source", adapter.open_model(str(SOURCE)))
    source_model = adapter.currentModel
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
        unit=part_drawing_unit("pn-pen-v-block"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Pen V-Block Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "pen v-block; brass; grip V, body relief, drilled pivot bore",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # Pass explicit scale so SolidWorks does not auto-scale and shift picks.
    front = place_view(adapter, str(SOURCE), "*Back", *FRONT_CENTER, scale=VIEW_SCALE)
    right = place_view(adapter, str(SOURCE), "*Left", *RIGHT_CENTER, scale=VIEW_SCALE)
    bottom = place_view(
        adapter, str(SOURCE), "*Bottom", *BOTTOM_CENTER, scale=VIEW_SCALE
    )
    _orient_bottom_view(adapter, bottom)
    for view in (front, right, bottom):
        set_hidden_lines_removed(adapter, view)
    annotations = [
        annotation
        for view, keep, label in (
            (front, FRONT_KEEP, "front"),
            (right, RIGHT_KEEP, "paper end"),
            (bottom, BOTTOM_KEEP, "bottom"),
        )
        for annotation in curate_view_dimensions(
            adapter,
            view,
            keep=keep,
            view_label=label,
            dimensions_by_feature=DRAWING_DIMENSIONS,
        )
    ]
    # The section's reference sketches lie in its cutting plane, saved hidden:
    # a derived view takes them from the part as it stands when it is cut,
    # and selects them through its base view, so the section is cut and
    # curated while the part shows them (the bond cradle's recipe).
    line = [
        model_point_in_view(
            adapter,
            front,
            tuple(value / 1000.0 for value in point),
            label="section line",
        )
        for point in SECTION_LINE_MODEL_MM
    ]
    with part_sketches_shown(
        adapter,
        source_model,
        SECTION_REFERENCE_SKETCHES,
        label="section A-A references",
        base_view=front,
    ):
        section = create_section_view(
            adapter,
            front,
            line_start=line[0],
            line_end=line[1],
            view_xy=SECTION_CENTER,
            section_label="A",
            scale=VIEW_SCALE,
            label="pivot bore and set-screw tap section",
        )
        section_identity = _section_visibility_identity(
            _early_bound(adapter.swApp, "ISldWorks"),
            _early_bound(adapter.currentModel, "IModelDoc2"),
            _early_bound(section, "IView"),
            label="v-block section A-A",
        )
        # Look along +X like the paper-end view beside it, so the front face
        # is on the left in both; a section shows no hidden lines (rule 9),
        # set before centring so the display change cannot shift the ink.
        section = _orient_section(adapter, section, identity=section_identity)
        set_hidden_lines_removed(adapter, section)
        section = _centre_section(adapter, section, identity=section_identity)
        annotations += curate_view_dimensions(
            adapter,
            section,
            keep=SECTION_KEEP,
            view_label="section A-A",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        )
    _drop_section_caption_scale(adapter, section)
    position_section_caption(
        adapter, section, SECTION_CAPTION_XY, label="v-block section A-A"
    )
    _section_thread_on_visible_layer(adapter, section)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    # Toggle to HLR first because a new view defaults to Shaded With Edges,
    # making finalize_drawing's SetDisplayMode4 a no-op that leaves cosmetic
    # threads at draft quality.
    set_hidden_lines_removed(adapter, iso)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    set_dimension_callouts(
        adapter, annotations, DIMENSION_CALLOUTS_ABOVE, location="above"
    )
    # Natively the drilled diameter's leader runs rim to rim through the bore
    # and across its centre mark; one arrow on the near rim keeps it outside.
    pivot_dia = [a for a in annotations if dimension_name(adapter, a) == "PivotDia"]
    if len(pivot_dia) != 1:
        raise RuntimeError(f"expected one PivotDia dimension, found {len(pivot_dia)}")
    set_near_side_diameter(pivot_dia[0], "drilled pivot-bore diameter")
    # The flanks' angle: its short arc at the back mouth corner, out of the
    # view, and its text offset right of the view.
    _place_flank_angle(adapter, annotations)
    _offset_tap_wall_text(adapter, annotations)
    # Places (and the pivot band) are authored on the part; the sheet only
    # proves the import kept them.
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    for view, label in ((front, "front"), (bottom, "bottom")):
        if not auto_center_marks(adapter, view, holes=True, size=0.0025):
            raise RuntimeError(f"failed to add ASME center marks to the {label} view")
    # PivotZ's extension line rises from the bore axis at the top face: the
    # axis's centreline is the geometry it lands on.
    _add_pivot_axis_centerline(adapter, section)

    # The native Hole Wizard callout on the tap's mouth, on the body's front face.
    tap_rim = scan_view_edges(front, label="front").circle_at(
        (PIVOT_BORE_X, SET_SCREW_Y, BODY_Z0),
        _TAP_DRILL_R,
        axis=(0.0, 0.0, 1.0),
        label="set-screw tap mouth",
    )
    tap_callout = add_native_hole_callout(
        adapter,
        front,
        edge=tap_rim.edge,
        callout_xy=TAP_CALLOUT_XY,
        label="rod set-screw tap into the pivot bore",
    )
    # The title block's THREADS row owns the general thread class (rule 2).
    omit_title_block_thread_class(tap_callout, label="rod set-screw tap")
    # Both rows end where the hole does, in the pivot bore, not through, and
    # read size first (rule 26): the drill row's DRILL follows its size.
    drill_variable = _set_tap_callout_text(tap_callout)
    set_hole_callout_precision(
        tap_callout, {drill_variable: TAP_DRILL_PLACES}, label="rod set-screw tap"
    )
    rebuild_drawing(adapter, label="near-side diameter leaders")

    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)

    # Materialize the iso's cosmetic thread before the strict final note cleanup;
    # otherwise its descriptive label first appears during the native drawing save.
    import_cosmetic_threads(adapter, iso)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Pen V-Block Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        redundant_note_substrings=(TAPPED_HOLE_NOTE,),
        expected_redundant_notes=1,
    )


# The tap runs "up to next" into the pivot bore; Hole Wizard prints THRU on
# both rows, so replace only the extent token with _TAP_END (keeping size and
# thread variables live) and insert DRILL after the drill size.
_TAP_END = "INTO PIVOT BORE"
# The tap's drill diameter prints .XXX, under whichever drill-size variable
# the native callout carries (_tap_drill_variable).
TAP_DRILL_PLACES = 3
_TAP_DRILL_VARIABLES = ("hw-tapdrldia", "hw-thrutapdrldia")
_THRU_TOKEN = "<hw-thru>"
_DRILL_WORD = "DRILL"
# swDimensionTextParts_e: each definition part and the part SetText writes.
_DEFINITION_TO_WRITABLE = {5: 1, 6: 2, 7: 3, 8: 4}

# Feature-export declarations in model frame (+X length from paper end, +Y
# height from bottom, Z depth with neck front at 0 and body front at BODY_Z0
# as the depth datum). Single-limit dims use their native bands; pivot bore
# and tap drill use DRILLED HOLES; inside corners follow title-block R.040 MAX.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pn_pen_v_block"
_FRAME = "__frame__"
_PRECISION = ("DRAWING_PRECISION_BY_NAME", "UNIT")
_FLANK = math.radians(V_FLANK_ANGLE_DEG)
_SET_SCREW_DRILL = TAP_DRILL_MM[SET_SCREW_TAP_SPEC.size]
_ANGULAR_BAND_DEG = angular_band_deg(unit=UNIT)


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


def _printed(name: str, model: float, *sources: Any) -> tuple[list[float], tuple]:
    return limits(model, _P[name], unit=UNIT), (*sources, *_PRECISION)


part_metadata(
    model_sources=("BLOCK_LENGTH", "BLOCK_HEIGHT", "BODY_Z0", "BODY_Z1", "NECK_DEPTH"),
    precision_sources=(
        "DRAWING_PRECISION",
        "DRAWING_PRECISION_BY_NAME",
        (_SELF, "TAP_DRILL_PLACES"),
    ),
)
# The faces the print locates from: the paper end (every X station), the
# bottom face (the height, the relief roof, the set-screw row) and the
# body's front face (every depth station).
for _name, _normal, _axis, _value, _source in (
    ("paper_end", (-1.0, 0.0, 0.0), "x", 0.0, _FRAME),
    ("bottom_face", (0.0, -1.0, 0.0), "y", 0.0, _FRAME),
    ("body_front", (0.0, 0.0, -1.0), "z", BODY_Z0, "BODY_Z0"),
):
    requirement(
        _name,
        kind="face",
        faces=(PlanarFace(_normal, -_value if _axis == "z" else _value),),
        requirements=("plane",),
        fields={"plane": (_plane(_axis, _value), (_source,))},
    )
# The length 1.03 and height .71, and across the depth the neck's two faces
# (.08, .78) and the body's back (.86), each a baseline from its datum face.
for _name, _normal, _axis, _value, _key, _dim, _nominal, _source, _from, _keep in (
    (
        "far_end",
        (1.0, 0.0, 0.0),
        "x",
        BLOCK_LENGTH,
        "length",
        "Length",
        BLOCK_LENGTH,
        "BLOCK_LENGTH",
        "paper_end",
        "BOTTOM_KEEP",
    ),
    (
        "top_face",
        (0.0, 1.0, 0.0),
        "y",
        BLOCK_HEIGHT,
        "height",
        "Height",
        BLOCK_HEIGHT,
        "BLOCK_HEIGHT",
        "bottom_face",
        "FRONT_KEEP",
    ),
    (
        "neck_front",
        (0.0, 0.0, -1.0),
        "z",
        0.0,
        "station",
        "NeckZ0",
        depth_station(0.0),
        "BODY_Z0",
        "body_front",
        "BOTTOM_KEEP",
    ),
    (
        "neck_back",
        (0.0, 0.0, 1.0),
        "z",
        NECK_DEPTH,
        "station",
        "NeckZ1",
        depth_station(NECK_DEPTH),
        "NECK_DEPTH",
        "body_front",
        "BOTTOM_KEEP",
    ),
    (
        "body_back",
        (0.0, 0.0, 1.0),
        "z",
        BODY_Z1,
        "depth",
        "Depth",
        BODY_DEPTH,
        "BODY_DEPTH",
        "body_front",
        "BOTTOM_KEEP",
    ),
):
    requirement(
        _name,
        kind="face",
        faces=(PlanarFace(_normal, -_value if _normal[2] < 0 else _value),),
        requirements=(_key,),
        fields={
            "plane": (_plane(_axis, _value), (_source,)),
            _key: _printed(_dim, _nominal, _source, (_SELF, _keep)),
            f"{_key}_nominal": (_nominal, (_source,)),
            f"{_key}_from": (_from, ((_SELF, _keep),)),
        },
        precision={_key: _P[_dim]},
    )
# The body's two side steps, where the neck ends: in line with the relief
# slot's end wall, so the .35 (BOTTOM_KEEP ReliefX0) locates both.
requirement(
    "neck_steps",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), -RELIEF_X0),),
    requirements=("station",),
    fields={
        "plane": (_plane("x", RELIEF_X0), ("RELIEF_X0",)),
        "station": _printed("ReliefX0", RELIEF_X0, "RELIEF_X0", (_SELF, "BOTTOM_KEEP")),
        "station_nominal": (RELIEF_X0, ("RELIEF_X0",)),
        "station_from": ("paper_end", ((_SELF, "BOTTOM_KEEP"),)),
    },
    precision={"station": _P["ReliefX0"]},
)
# The neck's two top edges broken 2X .080 X 45° (.075-.085; RIGHT_KEEP),
# CLEARS MHA-PN-01 (owner seat ruling 2026-11-23): full from the paper end
# to full_to_x, where the chamfer mill is fed up; past it the cone's run-out.
_BREAK_Y = BLOCK_HEIGHT - NECK_EDGE_BREAK
requirement(
    "neck_edge_breaks",
    kind="chamfer",
    faces=(
        PlanarFace((0.0, 1.0, -1.0), _BREAK_Y / math.sqrt(2.0)),
        PlanarFace((0.0, 1.0, 1.0), (_BREAK_Y + NECK_DEPTH) / math.sqrt(2.0)),
    ),
    requirements=("leg",),
    fields={
        "axis": ((1.0, 0.0, 0.0), (_FRAME,)),
        "leg": _printed(
            "NeckBreak", NECK_EDGE_BREAK, "NECK_EDGE_BREAK", (_SELF, "RIGHT_KEEP")
        ),
        "leg_nominal": (NECK_EDGE_BREAK, ("NECK_EDGE_BREAK",)),
        "angle_deg": (45.0, ("DIMENSION_CALLOUTS",)),
        "count": (2, ("DIMENSION_PREFIXES",)),
        "edges": (["neck_front", "neck_back"], ("NECK_DEPTH",)),
        "full_to_x": (NECK_BREAK_FULL_X, ("NECK_BREAK_FULL_X",)),
        "note": (DIMENSION_CALLOUTS_ABOVE["NeckBreak"], ("DIMENSION_CALLOUTS_ABOVE",)),
    },
    precision={"leg": _P["NeckBreak"]},
)
# The grip's V along the neck's bottom, open at the paper end and run to the
# step: each flank 2X 45° to the bottom face, its mouth edges .19 and .67
# from the body's front face, the apex flat .08 wide at (.20) (RIGHT_KEEP).
requirement(
    "v_groove",
    kind="vee",
    faces=(
        PlanarFace(
            (0.0, -math.cos(_FLANK), math.sin(_FLANK)), math.sin(_FLANK) * V_MOUTH_Z0
        ),
        PlanarFace(
            (0.0, -math.cos(_FLANK), -math.sin(_FLANK)), -math.sin(_FLANK) * V_MOUTH_Z1
        ),
        PlanarFace((0.0, -1.0, 0.0), -V_FLAT_Y),
    ),
    requirements=(
        "flank_angle_deg",
        "flat_width",
        "mouth_near",
        "mouth_far",
        "flat_height_ref",
    ),
    fields={
        "axis": ((1.0, 0.0, 0.0), (_FRAME,)),
        "flank_angle_deg": (
            [
                V_FLANK_ANGLE_DEG - _ANGULAR_BAND_DEG,
                V_FLANK_ANGLE_DEG + _ANGULAR_BAND_DEG,
            ],
            ("V_FLANK_ANGLE_DEG", "UNIT", (_SELF, "RIGHT_KEEP"), "DIMENSION_PREFIXES"),
        ),
        "flank_angle_deg_nominal": (V_FLANK_ANGLE_DEG, ("V_FLANK_ANGLE_DEG",)),
        "included_angle_deg": (V_ANGLE_DEG, ("V_ANGLE_DEG",)),
        "flat_width": _printed(
            "VFlatWidth", V_FLAT_WIDTH, "V_FLAT_WIDTH", (_SELF, "RIGHT_KEEP")
        ),
        "flat_width_nominal": (V_FLAT_WIDTH, ("V_FLAT_WIDTH",)),
        "mouth_near": _printed(
            "VMouthZ0", depth_station(V_MOUTH_Z0), "V_MOUTH_Z0", (_SELF, "RIGHT_KEEP")
        ),
        "mouth_near_nominal": (depth_station(V_MOUTH_Z0), ("V_MOUTH_Z0",)),
        "mouth_far": _printed(
            "VMouthZ1", depth_station(V_MOUTH_Z1), "V_MOUTH_Z1", (_SELF, "RIGHT_KEEP")
        ),
        "mouth_far_nominal": (depth_station(V_MOUTH_Z1), ("V_MOUTH_Z1",)),
        "mouth_near_from": ("body_front", ((_SELF, "RIGHT_KEEP"),)),
        "mouth_far_from": ("body_front", ((_SELF, "RIGHT_KEEP"),)),
        "flat_height_ref": (V_FLAT_Y, ("V_FLAT_Y", "REFERENCE_DIMENSIONS")),
        "length_to": ("neck_steps", ("V_CUT_LENGTH",)),
        "corner_r_max": (INSIDE_CORNER_R_MAX, ("INSIDE_CORNER_R_MAX",)),
    },
    precision={
        "flank_angle_deg": _P["VFlankAngle"],
        "flat_width": _P["VFlatWidth"],
        "mouth_near": _P["VMouthZ0"],
        "mouth_far": _P["VMouthZ1"],
        "flat_height_ref": _P["VFlatY"],
    },
)
# The relief slot under the body, open at the far end and the bottom: its
# walls .12 and .74 from the body's front face and roof .26 from the bottom
# (SECTION_KEEP), its end wall at the step .35 from the paper end; the two
# corners at the step print 2X R.065 (BOTTOM_KEEP ReliefCornerR; owner ruling
# 2026-11-23, tool audit Q9).
_RELIEF_ARC = 0.3 * RELIEF_CORNER_R
requirement(
    "relief",
    kind="slot",
    faces=(
        PlanarFace((0.0, -1.0, 0.0), -RELIEF_HEIGHT),
        PlanarFace((0.0, 0.0, 1.0), RELIEF_Z0),
        PlanarFace((0.0, 0.0, -1.0), -RELIEF_Z1),
        PlanarFace((1.0, 0.0, 0.0), RELIEF_X0),
        CylinderFace(
            2.0 * RELIEF_CORNER_R,
            contains_x_mm=RELIEF_X0 + _RELIEF_ARC,
            contains_z_mm=RELIEF_Z0 + _RELIEF_ARC,
        ),
        CylinderFace(
            2.0 * RELIEF_CORNER_R,
            contains_x_mm=RELIEF_X0 + _RELIEF_ARC,
            contains_z_mm=RELIEF_Z1 - _RELIEF_ARC,
        ),
    ),
    requirements=("near_wall", "far_wall", "height", "station", "corner_r"),
    fields={
        "axis": ((1.0, 0.0, 0.0), (_FRAME,)),
        "near_wall": _printed(
            "ReliefZ0", depth_station(RELIEF_Z0), "RELIEF_Z0", (_SELF, "SECTION_KEEP")
        ),
        "near_wall_nominal": (depth_station(RELIEF_Z0), ("RELIEF_Z0",)),
        "far_wall": _printed(
            "ReliefZ1", depth_station(RELIEF_Z1), "RELIEF_Z1", (_SELF, "SECTION_KEEP")
        ),
        "far_wall_nominal": (depth_station(RELIEF_Z1), ("RELIEF_Z1",)),
        "near_wall_from": ("body_front", ((_SELF, "SECTION_KEEP"),)),
        "far_wall_from": ("body_front", ((_SELF, "SECTION_KEEP"),)),
        "height": _printed(
            "ReliefHeight", RELIEF_HEIGHT, "RELIEF_HEIGHT", (_SELF, "SECTION_KEEP")
        ),
        "height_nominal": (RELIEF_HEIGHT, ("RELIEF_HEIGHT",)),
        "height_from": ("bottom_face", ((_SELF, "SECTION_KEEP"),)),
        "station": _printed("ReliefX0", RELIEF_X0, "RELIEF_X0", (_SELF, "BOTTOM_KEEP")),
        "station_nominal": (RELIEF_X0, ("RELIEF_X0",)),
        "station_from": ("paper_end", ((_SELF, "BOTTOM_KEEP"),)),
        "corner_r": _printed(
            "ReliefCornerR", RELIEF_CORNER_R, "RELIEF_CORNER_R", (_SELF, "BOTTOM_KEEP")
        ),
        "corner_r_nominal": (RELIEF_CORNER_R, ("RELIEF_CORNER_R",)),
        "corner_count": (2, ("DIMENSION_PREFIXES",)),
    },
    precision={
        "near_wall": _P["ReliefZ0"],
        "far_wall": _P["ReliefZ1"],
        "height": _P["ReliefHeight"],
        "station": _P["ReliefX0"],
        "corner_r": _P["ReliefCornerR"],
    },
)
# The pivot bore, drilled #30 down from the top face through into the relief
# (owner ruling 2026-11-24, fit audit question 20): Ø.1285 #30 DRILL THRU,
# MHA-PN-04 PIVOT, .49 from the paper end and .43 from the body's front face,
# its top edge chamfered .012 MIN X 45° (CLEARS ROD MHA-PN-04 FILLET).
requirement(
    "pivot_bore",
    kind="hole",
    # The #30's Ø.1285 lies within the selector's .05 of the relief corners'
    # R.065 arcs (Ø.130): the bore's station names it alone.
    faces=(CylinderFace(PIVOT_BORE_DIA, contains_x_mm=PIVOT_BORE_X),),
    requirements=("dia", "thru", "station", "depth_station", "top_chamfer"),
    fields={
        "at": (
            [PIVOT_BORE_X, BLOCK_HEIGHT, DEPTH_MID_Z],
            ("PIVOT_BORE_X", "BLOCK_HEIGHT", "DEPTH_MID_Z"),
        ),
        "axis": ((0.0, -1.0, 0.0), (_FRAME,)),
        "process": ("drill", ("PIVOT_BORE_DIA", "DIMENSION_CALLOUTS")),
        "dia": (
            drilled_limits(PIVOT_BORE_DIA, _P["PivotDia"], unit=UNIT),
            ("PIVOT_BORE_DIA", "PIVOT_BORE_BAND", "DIMENSION_CALLOUTS"),
        ),
        "nominal_dia": (PIVOT_BORE_DIA, ("PIVOT_BORE_DIA",)),
        "thru": (True, ("DIMENSION_CALLOUTS",)),
        "breaks_into": ("relief", ("PIVOT_BORE_DIA", "RELIEF_HEIGHT")),
        "callout": (DIMENSION_CALLOUTS["PivotDia"], ("DIMENSION_CALLOUTS",)),
        "station": _printed(
            "PivotX", PIVOT_BORE_X, "PIVOT_BORE_X", (_SELF, "BOTTOM_KEEP")
        ),
        "station_nominal": (PIVOT_BORE_X, ("PIVOT_BORE_X",)),
        "station_from": ("paper_end", ((_SELF, "BOTTOM_KEEP"),)),
        "depth_station": _printed(
            "PivotZ", depth_station(DEPTH_MID_Z), "DEPTH_MID_Z", (_SELF, "SECTION_KEEP")
        ),
        "depth_station_nominal": (depth_station(DEPTH_MID_Z), ("DEPTH_MID_Z",)),
        "depth_station_from": ("body_front", ((_SELF, "SECTION_KEEP"),)),
        "top_chamfer": (
            limits(
                PIVOT_BORE_TOP_CHAMFER,
                _P["PivotChamferSize"],
                PIVOT_CHAMFER_BAND,
                unit=UNIT,
            ),
            ("PIVOT_BORE_TOP_CHAMFER", "PIVOT_CHAMFER_BAND", "PIVOT_CHAMFER_TOL_TYPE"),
        ),
        "top_chamfer_nominal": (PIVOT_BORE_TOP_CHAMFER, ("PIVOT_BORE_TOP_CHAMFER",)),
        "top_chamfer_angle_deg": (45.0, ("DIMENSION_CALLOUTS",)),
        "top_chamfer_note": (
            DIMENSION_CALLOUTS_ABOVE["PivotChamferSize"],
            ("DIMENSION_CALLOUTS_ABOVE",),
        ),
    },
    precision={
        "dia": _P["PivotDia"],
        "station": _P["PivotX"],
        "depth_station": _P["PivotZ"],
        "top_chamfer": _P["PivotChamferSize"],
    },
)
# The rod set screw's #4-40 tap from the body's front face into the pivot
# bore: one native callout (Ø.089 DRILL INTO PIVOT BORE, 4-40 UNC INTO PIVOT
# BORE), .49 from the paper end and .47 from the bottom (FRONT_KEEP), its
# wall to the step .064 MIN (TAP WALL).
requirement(
    "set_screw_tap",
    kind="threaded_hole",
    faces=(CylinderFace(_SET_SCREW_DRILL, contains_z_mm=BODY_Z0 + RELIEF_Z0),),
    requirements=("thread", "dia", "into", "station", "height", "wall_min"),
    fields={
        "at": (
            [PIVOT_BORE_X, SET_SCREW_Y, BODY_Z0],
            ("PIVOT_BORE_X", "SET_SCREW_Y", "BODY_Z0"),
        ),
        "axis": ((0.0, 0.0, 1.0), ("SET_SCREW_TAP_SPEC", _FRAME)),
        "thread": (
            f"{SET_SCREW_TAP_SPEC.size} UNC-2B",
            ("SET_SCREW_TAP_SPEC", (_SELF, "_TAP_END")),
        ),
        "dia": (
            drilled_limits(_SET_SCREW_DRILL, TAP_DRILL_PLACES, unit=UNIT),
            ("SET_SCREW_TAP_SPEC", "UNIT", (_SELF, "TAP_DRILL_PLACES")),
        ),
        "nominal_dia": (_SET_SCREW_DRILL, ("SET_SCREW_TAP_SPEC",)),
        "into": ("pivot_bore", ((_SELF, "_TAP_END"),)),
        "station": _printed(
            "SetScrewX", PIVOT_BORE_X, "PIVOT_BORE_X", (_SELF, "FRONT_KEEP")
        ),
        "station_nominal": (PIVOT_BORE_X, ("PIVOT_BORE_X",)),
        "station_from": ("paper_end", ((_SELF, "FRONT_KEEP"),)),
        "height": _printed(
            "SetScrewY", SET_SCREW_Y, "SET_SCREW_Y", (_SELF, "FRONT_KEEP")
        ),
        "height_nominal": (SET_SCREW_Y, ("SET_SCREW_Y",)),
        "height_from": ("bottom_face", ((_SELF, "FRONT_KEEP"),)),
        "wall_min": (
            limits(TAP_WALL_MIN_MM, _P["TapWallMin"], TAP_WALL_MIN_BAND, unit=UNIT),
            ("TAP_WALL_MIN_MM", "TAP_WALL_MIN_BAND", "TAP_WALL_MIN_TOL_TYPE"),
        ),
        "wall_to": ("neck_steps", ("TAP_WALL_START_X",)),
        "wall_note": (DIMENSION_CALLOUTS["TapWallMin"], ("DIMENSION_CALLOUTS",)),
    },
    precision={
        "dia": TAP_DRILL_PLACES,
        "station": _P["SetScrewX"],
        "height": _P["SetScrewY"],
        "wall_min": _P["TapWallMin"],
    },
)


def _tap_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """Replace the native THRU extent on both rows with ``_TAP_END`` and put
    ``_DRILL_WORD`` after the drill row's size; every native variable stays."""
    if set(definitions) != set(_DEFINITION_TO_WRITABLE):
        raise RuntimeError(f"unexpected tap callout definition parts: {definitions!r}")
    original = "\n".join(definitions.values())
    if (
        original.count(_THRU_TOKEN) != 2
        or "<hw-threaddesc>" not in original
        or "TAP" in original
        or _DRILL_WORD in original
    ):
        raise RuntimeError(f"unexpected native tap callout definition: {definitions!r}")
    updated = {}
    drill_rows = 0
    for part, text in definitions.items():
        rows = text.replace(_THRU_TOKEN, _TAP_END).split("\n")
        for index, row in enumerate(rows):
            sizes = [name for name in _TAP_DRILL_VARIABLES if f"<{name}>" in row]
            if not sizes:
                continue
            if "<hw-threaddesc>" in row or len(sizes) != 1:
                raise RuntimeError(f"tap drill row shares its text: {definitions!r}")
            token = f"<{sizes[0]}>"
            rows[index] = row.replace(token, f"{token} {_DRILL_WORD}", 1)
            drill_rows += 1
        updated[part] = "\n".join(rows)
    rewritten = "\n".join(updated.values())
    if (
        drill_rows != 1
        or rewritten.count(_TAP_END) != 2
        or "<hw-threaddesc>" not in rewritten
    ):
        raise RuntimeError(f"tap callout rewrite lost its rows: {updated!r}")
    return updated


def _tap_drill_variable(definitions: dict[int, str]) -> str:
    """The one native drill-size variable the callout carries."""
    text = "\n".join(definitions.values())
    found = [name for name in _TAP_DRILL_VARIABLES if f"<{name}>" in text]
    if len(found) != 1:
        raise RuntimeError(f"expected one tap drill-size variable: {definitions!r}")
    return found[0]


def _tap_callout_resolved(resolved: str) -> bool:
    """Both rows end in the bore, size first: exactly one row, the drill's,
    carries DRILL after its size, and no row opens with a process word."""
    rows = [row.strip() for row in resolved.split("\n") if row.strip()]
    drill = [row for row in rows if _DRILL_WORD in row]
    return (
        resolved.count(_TAP_END) == 2
        and "THRU" not in resolved
        and "TAP" not in resolved
        and len(drill) == 1
        and not drill[0].startswith(_DRILL_WORD)
        and f" {_DRILL_WORD} {_TAP_END}" in drill[0]
        and "UNC" not in drill[0]
    )


def _set_tap_callout_text(display: Any) -> str:
    """Write the drill word and into-bore extent on the native callout, read
    both back, and return the callout's drill-size variable."""
    native = _early_bound(display, "IDisplayDimension")
    definitions = {
        part: str(native.GetText(part) or "") for part in _DEFINITION_TO_WRITABLE
    }
    updated = _tap_callout_definitions(definitions)
    for definition_part, writable_part in _DEFINITION_TO_WRITABLE.items():
        if updated[definition_part] != definitions[definition_part]:
            native.SetText(writable_part, updated[definition_part])  # void return
    persisted = {
        part: str(native.GetText(part) or "") for part in _DEFINITION_TO_WRITABLE
    }
    resolved = "\n".join(
        str(native.GetText(part) or "") for part in _DEFINITION_TO_WRITABLE.values()
    )
    if persisted != updated or not _tap_callout_resolved(resolved):
        raise RuntimeError(
            "tap callout drill word / into-bore extent did not persist: "
            f"definitions={persisted!r}, resolved={resolved!r}"
        )
    return _tap_drill_variable(persisted)


def _drop_section_caption_scale(adapter: Any, section: Any) -> None:
    """Give section A-A's native caption its name and label fields only.

    The section stands at the sheet's 4:1 (asserted), which the title block
    states, yet its caption printed SCALE 4 : 1 (fan-out screen
    20261107T081227004Z; rule 9 prints a view's scale only when it differs).
    draw_dt_cone_pivot_post's ``_show_section_scale_in_caption`` recipe: the
    caption is found by its label field and relinked to SECTION_CAPTION_TEXT.
    """
    native = _early_bound(section, "IView")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if not math.isclose(ratio[0] / ratio[1], SHEET_SCALE[0] / SHEET_SCALE[1]):
        raise RuntimeError(f"v-block section A-A is not at the sheet scale: {ratio!r}")
    notes = [_early_bound(raw, "INote") for raw in (native.GetNotes() or ())]
    captions = [
        note for note in notes if "<VLLABEL>" in str(note.PropertyLinkedText or "")
    ]
    if len(captions) != 1:
        raise RuntimeError(
            f"v-block section A-A: expected one native caption, found {len(captions)}"
        )
    note = captions[0]
    before = str(note.PropertyLinkedText or "")
    if before != SECTION_CAPTION_TEXT:
        note.PropertyLinkedText = SECTION_CAPTION_TEXT
        rebuild_drawing(adapter, label="v-block section A-A caption without scale")
    after = str(note.PropertyLinkedText or "")
    if after != SECTION_CAPTION_TEXT or "SCALE" in str(note.GetText() or ""):
        raise RuntimeError(
            "v-block section A-A caption kept its scale: "
            f"{before!r} -> {after!r} / {note.GetText()!r}"
        )
    _telemetry.info(f"v-block section A-A caption {before!r} -> {after!r}")


# ASME Y14.2 runs a centreline a short, uniform distance past its feature: 3 mm
# on paper, 0.75 model mm at 4:1.  Above the top face it runs on under PivotZ's
# axis extension line (which continues from it); below the roof it ends in the
# relief's open air.
_CENTERLINE_OVERSHOOT_MM = 3.0 / (VIEW_SCALE[0] / VIEW_SCALE[1])
_SW_LINE_CENTER = 4  # swLineStyles_e.swLineCENTER


def _section_axes(
    adapter: Any, native: Any
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Sheet directions of model +z and +y (1 mm each) in section A-A, read
    behind the projection barrier (``_drawing_detail_projection``)."""
    native.UpdateViewDisplayGeometry()
    x = PIVOT_BORE_X / 1000.0
    origin, plus_z, plus_y = model_points_in_view(
        adapter,
        native,
        (
            (x, _CY / 1000.0, _CZ / 1000.0),
            (x, _CY / 1000.0, (_CZ + 1.0) / 1000.0),
            (x, (_CY + 1.0) / 1000.0, _CZ / 1000.0),
        ),
        label="v-block section A-A axes",
        names=("origin", "plus z", "plus y"),
    )
    return (
        (plus_z[0] - origin[0], plus_z[1] - origin[1]),
        (plus_y[0] - origin[0], plus_y[1] - origin[1]),
    )


def _orient_section(
    adapter: Any,
    section: Any,
    *,
    identity: _SectionVisibilityIdentity | None = None,
) -> Any:
    """Look along +X, toward the free end, as the paper-end view does: +z to
    the sheet's right, +y up, so the body's front face is on the left in both.

    SolidWorks cuts A-A looking toward the paper end (farm 20261014T003549Z:
    front face on the right), which mirrors the end view beside it and reads
    the V and the relief as located from opposite faces.  Looking along +X
    with +y up puts +z on the right, a right-handed pair on the sheet; a
    left-handed pair is the cut looking the other way, so the cut direction
    is reversed, then the view turned until +z reads right
    (draw_pn_pen_hanger ``_orient_section``).  Re-resolves the section handle
    after each rebuild when ``identity`` is provided (or proven up front).
    """
    label = "v-block section A-A"
    native = _early_bound(section, "IView")
    if identity is None:
        identity = _section_visibility_identity(
            _early_bound(adapter.swApp, "ISldWorks"),
            _early_bound(adapter.currentModel, "IModelDoc2"),
            native,
            label=label,
        )
    right, up = _section_axes(adapter, native)
    if right[0] * up[1] - right[1] * up[0] < 0.0:
        cut = _early_bound(native.GetSection(), "IDrSection")
        reversed_cut = not bool(cut.GetReversedCutDirection())
        cut.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label="v-block section reversed")
        native = _current_section(adapter, identity, label=label)
        cut = _early_bound(native.GetSection(), "IDrSection")
        if bool(cut.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("v-block section A-A cut direction did not persist")
        right, up = _section_axes(adapter, native)
    native.Angle = float(native.Angle) - math.atan2(right[1], right[0])
    rebuild_drawing(adapter, label="v-block section turned")
    native = _current_section(adapter, identity, label=label)
    right, up = _section_axes(adapter, native)
    tolerance = 1e-7
    if (
        right[0] <= 0.0
        or abs(right[1]) > tolerance
        or up[1] <= 0.0
        or abs(up[0]) > tolerance
    ):
        raise RuntimeError(
            f"v-block section A-A does not look along +X: {right=}, {up=}"
        )
    _telemetry.info(f"v-block section A-A angle={float(native.Angle):.6f} rad")
    return native


def _current_section(
    adapter: Any, identity: _SectionVisibilityIdentity, *, label: str
) -> Any:
    """Resolve a fresh handle on ``identity`` and install its fresh drawing.

    A section view's COM wrapper kept across ``SetViewPosition`` + rebuild is
    stale on SOLIDWORKS 34.4.0 (#2824/#2828; see
    ``cad/docs/solidworks-drawing-layout-tuning.md``, "section wrapper
    lifetime"). Re-resolve before any subsequent ``RootDrawingComponent2`` or
    dimension-import walk.
    """
    app = _early_bound(adapter.swApp, "ISldWorks")
    model, view = _resolve_section_visibility_view(app, identity, label=label)
    adapter.currentModel = model
    return view


def _centre_section(
    adapter: Any,
    section: Any,
    *,
    identity: _SectionVisibilityIdentity | None = None,
) -> Any:
    """Land the cut's centre (the bore axis at mid-height) on SECTION_CENTER
    and return a freshly resolved section view handle.

    Placed by projection, not by outline: every SECTION_KEEP position is
    computed from where that point projects, and a reversed cut may leave the
    view off its creation target (draw_pd_transgear_thumbnut).
    ``SetViewPosition`` moves the ink by the difference from the Position it
    reads (draw_pn_pen_hanger ``_centre_section``).  Because ``SetViewPosition``
    + rebuild can stale a section's COM wrapper on SOLIDWORKS 34.4.0 (#2824,
    #2828), prove the section's identity before moving and re-resolve a fresh
    handle after every rebuild.
    """
    label = "v-block section A-A"
    native = _early_bound(section, "IView")
    if identity is None:
        identity = _section_visibility_identity(
            _early_bound(adapter.swApp, "ISldWorks"),
            _early_bound(adapter.currentModel, "IModelDoc2"),
            native,
            label=label,
        )
    anchor = (PIVOT_BORE_X / 1000.0, _CY / 1000.0, _CZ / 1000.0)
    for attempt in range(4):
        native.UpdateViewDisplayGeometry()
        projected = model_point_in_view(
            adapter, native, anchor, label=f"{label} centre, pass {attempt}"
        )
        if math.dist(projected, SECTION_CENTER) <= 1e-4:
            break
        position = tuple(float(value) for value in native.Position)
        moved = [
            position[axis] + SECTION_CENTER[axis] - projected[axis] for axis in (0, 1)
        ]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to re-centre v-block section A-A")
        rebuild_drawing(adapter, label="v-block section re-centred")
        native = _current_section(adapter, identity, label=label)
    settle_detail_projection(
        adapter,
        native,
        anchor,
        ink_xy=SECTION_CENTER,
        tolerance_xy=(0.0005, 0.0005),
        label=label,
    )
    return _current_section(adapter, identity, label=label)


def _add_pivot_axis_centerline(adapter: Any, section: Any) -> None:
    """Draw the pivot bore's axis through section A-A, from the relief roof to
    the top face plus the overshoot.

    Farm 2229cc4db: ``InsertCenterLine2`` on the bore face picked at (z 10,
    y 15) returned None; in this cut the bore wall is split by the tap on the
    near side and trimmed by the chamfer on top, so neither a face nor a
    wall-edge pair is a dependable handle.  The model axis is projected
    through the section's own transform instead.  r13 (98ffd38a8) drew it
    sheet-owned after ``EditSheet`` (dt_cone_pivot_post's recipe) and passed
    its colour readback, yet no axis printed: the reviewer saw PivotZ's 9.0
    end in mid-air.  So this is draw_fr_top_frame's view-owned recipe, which
    reads the line back where it was authored: the section activated, each
    sheet point mapped through the view sketch's ModelToSketchTransform, the
    line added straight to the database (an inferred endpoint snaps onto
    nearby ink), its endpoints read back, black in the CENTER font.
    """
    native = _early_bound(section, "IView")
    native.UpdateViewDisplayGeometry()
    ends = [
        model_point_in_view(
            adapter,
            section,
            (PIVOT_BORE_X / 1000.0, y / 1000.0, _CZ / 1000.0),
            label=f"section A-A pivot axis at y {y:g}",
        )
        for y in (
            RELIEF_HEIGHT - _CENTERLINE_OVERSHOOT_MM,
            BLOCK_HEIGHT + _CENTERLINE_OVERSHOOT_MM,
        )
    ]
    length = BLOCK_HEIGHT - RELIEF_HEIGHT + 2.0 * _CENTERLINE_OVERSHOOT_MM
    # The axis must print square to the top face and at true length.
    if (
        abs(ends[0][0] - ends[1][0]) > 1e-6
        or abs((ends[1][1] - ends[0][1]) - length * _S) > 1e-6
    ):
        raise RuntimeError(f"section A-A pivot axis projects as {ends!r}")
    middle = ((ends[0][0] + ends[1][0]) / 2.0, (ends[0][1] + ends[1][1]) / 2.0)
    outline = tuple(float(v) for v in native.GetOutline())
    if not (
        outline[0] < middle[0] < outline[2] and outline[1] < middle[1] < outline[3]
    ):
        raise RuntimeError(
            f"section A-A pivot axis {middle!r} falls outside the section {outline!r}"
        )
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, section)):
        raise RuntimeError("failed to activate section A-A for the pivot axis")
    draw.ClearSelection2(True)
    sketch = _early_bound(native.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = [
        tuple(
            _early_bound(
                _early_bound(
                    utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
                ).MultiplyTransform(transform),
                "IMathPoint",
            ).ArrayData
        )
        for x, y in ends
    ]
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        centerline = manager.CreateCenterLine(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if centerline is None:
        raise RuntimeError("failed to create the pivot-bore centreline in section A-A")
    _assert_centreline_placed(adapter, centerline, points)
    # A view sketch line otherwise prints in the under-defined sketch blue.
    segment = _early_bound(centerline, "ISketchSegment")
    segment.Color = 0  # COLORREF black
    segment.Style = _SW_LINE_CENTER
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="section A-A pivot axis")
    if int(segment.Color) != 0 or int(segment.Style) != _SW_LINE_CENTER:
        raise RuntimeError(
            "pivot-bore centreline did not keep black centreline font: "
            f"color={int(segment.Color)}, style={int(segment.Style)}"
        )
    _assert_centreline_placed(adapter, centerline, points)
    # Against the keep maps' arithmetic (x 0.350): logged, not gated.
    _telemetry.info(
        f"section A-A pivot axis drawn {ends[0]!r} -> {ends[1]!r} "
        f"(view sketch {points[0]!r} -> {points[1]!r}); "
        f"keep-map axis x {_sz(_CZ):.4f}, off by {middle[0] - _sz(_CZ):+.5f} m"
    )


def _assert_centreline_placed(
    adapter: Any, segment: Any, points: list[tuple[float, ...]]
) -> None:
    """Fail when the axis's endpoints are not where they were authored
    (draw_fr_top_frame ``_assert_centreline_placed``)."""
    line = _early_bound(segment, "ISketchLine")
    for expected, accessor in zip(points, ("GetStartPoint2", "GetEndPoint2")):
        point = _early_bound(adapter._get_attr_or_call(line, accessor), "ISketchPoint")
        actual = [
            float(adapter._get_attr_or_call(point, axis)) for axis in ("X", "Y", "Z")
        ]
        drift = max(abs(a - b) for a, b in zip(actual, expected))
        if drift > 1e-9:
            raise RuntimeError(
                f"section A-A pivot axis {accessor[3:-6].lower()} point sits "
                f"{drift * 1000.0:.4g} mm from where it was authored "
                f"({actual} instead of {list(expected)})"
            )


def _orient_bottom_view(adapter: Any, view: Any) -> None:
    """Make *Bottom the third-angle underside of the displayed *Back face."""
    native = _early_bound(view, "IView")
    native.Angle = math.pi
    rebuild_drawing(adapter, label="v-block underside orientation")
    applied = float(native.Angle)
    if (
        not math.isfinite(applied)
        or abs(math.remainder(applied - math.pi, math.tau)) > 1e-9
    ):
        raise RuntimeError(
            f"v-block underside rotation did not take: {applied!r} rad, expected pi"
        )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

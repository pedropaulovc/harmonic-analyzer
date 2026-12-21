r"""Create the curated machinist drawing for the pinion engage lever.

A turned barrel slipped over the MHA-DT-17 lift rod's front end, with a
straight grip rod bonded into it (owner ruling 2026-12-20, #4711); the
MHA-DT-30 pin (U36) match-drilled through hub and rod at assembly carries the
drive.  The 1:1 front view carries the hub and grip sizes, the projected top
view the crown, and section A-A (in the side view's place) cuts the lever
down the grip axis so the blind bore, its flat floor and the end wall print in
solid lines (rule 9).  A 3:1 detail of the section carries the hub's axial
stations -- grip axis, pin hole, bore depth and overall length to the crown
apex, all baselined from the flat mouth face B -- and the joint: the rod's
seat and its seams, the two items named, with the item table and the bond
note under the views (MHA-DT-05's built-up precedent,
``dt_pinion_lever_pieces``).

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_pinion_lever.py dt-pinion-lever
"""

from __future__ import annotations

import argparse
import math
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
from _drawing_detail_letter import place_detail_letter
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_edge_dimensions import add_edge_dimension, assert_dimension_measures
from _drawing_hidden_sketches import curate_view_dimensions, part_sketches_shown
from _drawing_leader_notes import add_leader_note
from _drawing_leaders import set_near_side_diameter
from _general_table import insert_general_table
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_sphere import SphereFace
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _paths import CAD_ROOT
from _section_axis import position_section_caption
from _session import run_build
import _telemetry
from dt_pinion_lever_geometry import BORE, BORE_DEPTH, BORE_DEPTH_PLACES
from dt_pinion_lever_geometry import ROD_DIA as GRIP_ROD_DIA
from dt_pinion_lever_spec import (
    BORE_BAND,
    CAP_RADIUS,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    HUB_LEN,
    HUB_OD,
    HUB_OD_PLACES,
    LIFT_ROD_NUMBER,
    OVERALL_FROM_B,
    PIN_HOLE_CALLOUT,
    PIN_HOLE_DIA,
    PIN_HOLE_FROM_MOUTH,
    PIN_HOLE_Z,
    REFERENCE_SKETCHES,
    ROD_LEN,
    UNIT,
)
from dt_pinion_lift_rod_spec import ROD_DIA, ROD_DIA_BAND
from dt_pinion_lever_spec import BORE_FLOOR_CORNER_R_MAX, BORE_FLOOR_CORNER_TEXT
import dt_pinion_lever_pieces as pieces
import dt_pinion_lever_seat_spec  # noqa: F401  (the floor corner's seat check runs with the sheet)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_pinion_lever"]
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
_S = SHEET_SCALE[0] / 1000.0

# Third-angle orthographic views stay aligned around the front view: section
# A-A takes the side view's place on its Y station, the top view shares its X
# station.  The front view's box spans the hub's bottom (-HUB_OD/2) to the
# grip tip (ROD_LEN).
FRONT_BBOX_CY = (ROD_LEN - HUB_OD / 2.0) / 2.0
FRONT_CENTER = (0.070, 0.160)
SECTION_CENTER = (0.135, FRONT_CENTER[1])
TOP_CENTER = (FRONT_CENTER[0], 0.240)
# Section A-A (#1011) cuts the front view down the grip axis (model x = 0) to
# show the blind bore and floor; caption sits above the grip tip in open paper.
SECTION_LINE_MODEL_MM = ((0.0, -HUB_OD / 2.0 - 3.0, 0.0), (0.0, ROD_LEN + 4.0, 0.0))
SECTION_SCALE = (1, 1)
SECTION_LABEL_XY = (SECTION_CENTER[0], 0.218)
# Between section A-A (x <= 0.146) and the detail fence (x >= 0.222), so the
# field right of the detail is free for the pin-hole callout.
ISO_CENTER = (0.184, 0.142)
# 11 mm detail fence (#1011) includes the rod root (~y = 10.5) so the grip
# axis witness attaches to visible rod geometry.
DETAIL_CENTER = (0.255, 0.170)
DETAIL_SCALE = (3, 1)
DETAIL_RADIUS_MM = 11.0
# The label rides right of the detail, below the pin-hole callout and clear
# of the fence (x <= 0.281 at y 0.150).
DETAIL_LABEL_XY = (0.322, 0.140)
_DS = DETAIL_SCALE[0] / 1000.0
# Fence letter sits up-right of the 1:1 fence in clear paper short of the
# isometric, away from the hatched rod.
DETAIL_LETTER_XY = (0.153, 0.135)
# The rod's axis in the detail: from inside the hub to just past the fence.
ROD_AXIS_MODEL_Y_MM = (4.0, DETAIL_RADIUS_MM + 0.7)


def _front_y(model_y_mm: float) -> float:
    return FRONT_CENTER[1] + (model_y_mm - FRONT_BBOX_CY) * _S


# The rod's Ø.24 rides up the rod, below the 3.39's text.


FRONT_KEEP = {
    # Right of the bore axis so the leader climbs up-left away from its own
    # text and stays below DETAIL B's fence.
    "HubBore": (0.1225, _front_y(-HUB_OD / 2.0) - 0.024),
    "RodTipY": (0.035, FRONT_CENTER[1] + 0.010),
}
TOP_KEEP = {"CapR": (0.105, TOP_CENTER[1] + 0.012)}
NEAR_SIDE_DIAMETERS = ("HubBore",)
# The barrel's Ø.51 on DETAIL B's side profile ([dwg.views.lathe]): picked on
# the O.D.'s two section edges between face B and the rod's flank, its text
# left of face B, outside the fence beside the .16/.32 stations.
HUB_OD_PICK_Z_MM = (HUB_LEN / 2.0 + GRIP_ROD_DIA / 2.0) / 2.0
HUB_OD_TEXT_MODEL_MM = (13.0, 0.0)
# Section A-A and 3:1 detail map model (z, y) to DETAIL_CENTER + (-z, y) * 3:1
# (mouth face B at z = +5 on the left, crown right, grip up). Pin-hole callout
# sits right of the detail at hole height with a near-horizontal leader. Axial
# stations baseline from B stacked below the hub (overall length outermost,
# between its witnesses; grip, pin, and bore-depth texts left of B's witness).
DETAIL_TEXT_MODEL_MM = {
    "GripFromB": (10.0, 13.5),
    "PinHoleFromB": (9.0, -13.0),
    "BoreDepthFromB": (13.0, -17.5),
    "OverallFromB": (-1.0, -22.0),
    "PinHoleDia": (-31.5, 2.7),
}
DETAIL_KEEP = {
    name: (DETAIL_CENTER[0] - z * _DS, DETAIL_CENTER[1] + y * _DS)
    for name, (z, y) in DETAIL_TEXT_MODEL_MM.items()
}
# Fit audit F23 (drawing-guidelines rule 4, form 1 (drilled; pinned at
# assembly); batch-dt/rig/derive_f23.py): the hub bore is F DRILL (.257)
# with no band and no clearance row; the MHA-DT-17 rod entering by hand is
# its acceptance (BORE_CLEARANCE_IN is the analysis).  Its blind depth rides
# the callout as REF; DETAIL B's .32 from B controls the floor (rule 26).
_MM_PER_IN = 25.4
if round(BORE / _MM_PER_IN, 3) != 0.257:
    raise AssertionError("the hub bore is the F drill's size")
BORE_CLEARANCE_IN = (
    round((BORE + BORE_BAND[1] - (ROD_DIA + ROD_DIA_BAND[0])) / _MM_PER_IN, 6),
    round((BORE + BORE_BAND[0] - (ROD_DIA + ROD_DIA_BAND[1])) / _MM_PER_IN, 6),
)
_BORE_DEPTH_TEXT = f"{BORE_DEPTH / _MM_PER_IN:.{BORE_DEPTH_PLACES}f}".removeprefix("0")
# The floor's corner (owner audit 2026-11-29, inside-corner seats): MHA-DT-17's
# front end bottoms on the floor, so the corner prints its R MAX on the
# floor's own row (rule 7: two lines of words).
HUB_BORE_CALLOUT = (
    f"F DRILL <HOLE-DEPTH> ({_BORE_DEPTH_TEXT}) FLAT BOTTOM, {BORE_FLOOR_CORNER_TEXT};\n"
    f"{LIFT_ROD_NUMBER} ROD ENTERS BY HAND"
)
# Location and length dimensions carry their value only (rule 7).
DIMENSION_CALLOUTS = {
    "HubBore": HUB_BORE_CALLOUT,
    # The match-drill and its mate only: MHA-DT-00 names the hole in its step.
    "PinHoleDia": PIN_HOLE_CALLOUT,
}


def _section_axes(
    adapter: Any, native: Any
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Sheet directions of model -z (B to the crown) and +y (up the grip)."""
    native.UpdateViewDisplayGeometry()
    origin, crown, grip = model_points_in_view(
        adapter,
        native,
        ((0.0, 0.0, 0.0), (0.0, 0.0, -0.001), (0.0, 0.001, 0.0)),
        label="lever section A-A axes",
        names=("origin", "crown", "grip"),
    )
    return (
        (crown[0] - origin[0], crown[1] - origin[1]),
        (grip[0] - origin[0], grip[1] - origin[1]),
    )


def _orient_section(adapter: Any, native: Any, cut: Any) -> None:
    """Face B left, the crown right, the grip up: the old side view's frame.

    Looking along -x with +y up puts -z on the right, a right-handed pair on
    the sheet; a left-handed pair is the cut looking along +x, so the cut
    direction is reversed.  The view then turns until -z reads right
    (draw_pn_pen_hanger ``_orient_section``).
    """
    right, up = _section_axes(adapter, native)
    if right[0] * up[1] - right[1] * up[0] < 0.0:
        reversed_cut = not bool(cut.GetReversedCutDirection())
        cut.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label="lever section reversed")
        if bool(cut.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("lever section A-A cut direction did not persist")
        right, up = _section_axes(adapter, native)
    native.Angle = float(native.Angle) - math.atan2(right[1], right[0])
    rebuild_drawing(adapter, label="lever section turned")
    right, up = _section_axes(adapter, native)
    tolerance = 1e-7
    if (
        right[0] <= 0.0
        or abs(right[1]) > tolerance
        or up[1] <= 0.0
        or abs(up[0]) > tolerance
    ):
        raise RuntimeError(
            f"lever section A-A is not in the side view's frame: {right=}, {up=}"
        )
    _telemetry.info(f"lever section A-A angle={float(native.Angle):.6f} rad")


def _centre_section(adapter: Any, native: Any) -> None:
    """Land the front view's box centre on SECTION_CENTER, level with it.

    Placed by projection (``SetViewPosition`` moves the ink by the difference
    from the Position it reads, draw_pn_pen_hanger), so the section stays on
    the front view's Y station like the side view it replaces.
    """
    anchor = (0.0, FRONT_BBOX_CY / 1000.0, 0.0)
    for attempt in range(5):
        native.UpdateViewDisplayGeometry()
        projected = model_point_in_view(
            adapter, native, anchor, label=f"lever section A-A centre, pass {attempt}"
        )
        if math.dist(projected, SECTION_CENTER) <= 1e-4:
            return
        position = tuple(float(value) for value in native.Position)
        moved = [
            position[axis] + SECTION_CENTER[axis] - projected[axis] for axis in (0, 1)
        ]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to re-centre lever section A-A")
        rebuild_drawing(adapter, label="lever section re-centred")
    raise RuntimeError(f"lever section A-A did not settle on {SECTION_CENTER}")


def _lever_section(adapter: Any, front: Any) -> Any:
    """Section A-A: the front view cut down the grip axis (model x 0).

    The cut opens the blind bore, its flat floor and the end wall, and hatches
    the grip rod and the hub as one piece.  Not a surface cut: the pin hole
    lies in the bore, past the plane, and must print beyond it.
    """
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
        label="lever section A-A",
    )
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    # R2026x declares the setter void; only the getter is tested.
    if bool(cut.GetDisplayOnlySurfaceCut()):
        cut.SetDisplayOnlySurfaceCut(False)
        rebuild_drawing(adapter, label="lever section shows the pin hole beyond")
        if bool(cut.GetDisplayOnlySurfaceCut()):
            raise RuntimeError("lever section A-A hides the pin hole beyond the cut")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if not math.isclose(ratio[0] / ratio[1], SECTION_SCALE[0] / SECTION_SCALE[1]):
        raise RuntimeError(f"lever section A-A scale did not persist: {ratio}")
    _orient_section(adapter, native, cut)
    # A section shows no hidden lines (rule 9); set before centring so the
    # display change cannot shift the placed ink.
    set_hidden_lines_removed(adapter, section)
    _centre_section(adapter, native)
    position_section_caption(
        adapter, section, SECTION_LABEL_XY, label="lever section A-A"
    )
    return section


def _sketch_points(
    adapter: Any, view: Any, sheet_xy: list[tuple[float, float]]
) -> list:
    """Sheet points in ``view``'s own sketch frame."""
    sketch = _early_bound(_early_bound(view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in sheet_xy:
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    return points


def _rod_axis_in_detail(adapter: Any, detail: Any) -> None:
    """The grip rod's axis through detail B, for GRIP AXIS to dimension to.

    The section hatches rod and hub as one piece, so nothing marks the axis;
    r2's GRIP AXIS witness stood in mid-air.  The detail is centred on the hub
    axis (its fence is), so the ends are placed from DETAIL_CENTER at 3:1,
    direct to the database (an inferred end snaps onto nearby lines) and read
    back (draw_sm_summing_lever ``_owned_centerline``).
    """
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, detail)):
        raise RuntimeError("failed to activate hub detail for the rod axis")
    draw.ClearSelection2(True)
    points = _sketch_points(
        adapter,
        detail,
        [(DETAIL_CENTER[0], DETAIL_CENTER[1] + y * _DS) for y in ROD_AXIS_MODEL_Y_MM],
    )
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        segment = manager.CreateCenterLine(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if segment is None:
        raise RuntimeError("failed to create the grip rod axis in detail B")
    line = _early_bound(segment, "ISketchLine")
    for expected, accessor in zip(points, ("GetStartPoint2", "GetEndPoint2")):
        placed = _early_bound(adapter._get_attr_or_call(line, accessor), "ISketchPoint")
        actual = [float(adapter._get_attr_or_call(placed, axis)) for axis in "XYZ"]
        if max(abs(a - b) for a, b in zip(actual, expected)) > 1e-9:
            raise RuntimeError(
                f"grip rod axis {accessor} moved from where it was placed"
            )
    segment = _early_bound(segment, "ISketchSegment")
    segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
    if int(segment.Color) != 0:
        raise RuntimeError("grip rod axis color did not persist")
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="lever detail rod axis")


def _hub_detail(adapter: Any, section: Any) -> Any:
    """A native 3:1 detail B of the hub in section A-A."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    parent = _early_bound(section, "IView")
    if not drawing.ActivateView(view_name(adapter, section)):
        raise RuntimeError("failed to activate hub-detail parent")
    draw.ClearSelection2(True)
    center = model_point_in_view(adapter, section, (0.0, 0.0, 0.0), label="hub centre")
    radius = DETAIL_RADIUS_MM * _S
    points = _sketch_points(adapter, section, [center, (center[0] + radius, center[1])])
    # Add directly to DB: an inferred circle snaps onto section face B and the
    # crown apex, so read back radius/center before creating the detail view.
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        fence = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if fence is None:
        raise RuntimeError("failed to create hub-detail fence")
    arc = _early_bound(fence, "ISketchArc")
    placed = _early_bound(arc.GetCenterPoint2(), "ISketchPoint")
    placed_centre = [float(adapter._get_attr_or_call(placed, axis)) for axis in "XY"]
    if math.dist(placed_centre, points[0][:2]) > 1e-9 or not math.isclose(
        float(arc.GetRadius()), math.dist(points[0][:2], points[1][:2]), abs_tol=1e-9
    ):
        raise RuntimeError("hub-detail fence moved from where it was placed")
    draw.ClearSelection2(True)
    if not _early_bound(fence, "ISketchSegment").Select4(False, None):
        raise RuntimeError("failed to select the hub-detail fence")
    detail = drawing.CreateDetailViewAt4(
        *DETAIL_CENTER,
        0.0,
        0,  # swDetViewSTANDARD
        *DETAIL_SCALE,
        "B",
        1,  # swDetCircleCIRCLE
        True,
        False,
        False,
        5,
    )
    if detail is None:
        raise RuntimeError("failed to create hub detail")
    detail = _early_bound(detail, "IView")
    detail.ScaleRatio = double_array([float(value) for value in DETAIL_SCALE])
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    outline = tuple(float(value) for value in detail.GetOutline())
    position = tuple(float(value) for value in detail.Position)
    if len(outline) != 4 or len(position) != 2:
        raise RuntimeError("hub detail has invalid bounds")
    # Catch a snapped fence circle shrinking the detail view bounding box.
    span = 2.0 * DETAIL_RADIUS_MM * _DS
    _telemetry.info(
        f"hub detail outline {outline[2] - outline[0]:.5f} x "
        f"{outline[3] - outline[1]:.5f} m (fence {span:.5f})"
    )
    if min(outline[2] - outline[0], outline[3] - outline[1]) < 0.95 * span:
        raise RuntimeError(f"hub detail is smaller than its fence: {outline}")
    target = [
        position[axis] + DETAIL_CENTER[axis] - (outline[axis] + outline[axis + 2]) / 2.0
        for axis in range(2)
    ]
    if not detail.SetViewPosition(double_array(target), False):
        raise RuntimeError("failed to position hub detail")
    draw.EditRebuild3()
    notes = tuple(_read_member(detail, "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native detail label, found {len(notes)}")
    note = _early_bound(notes[0], "INote")
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    label_xyz = (*DETAIL_LABEL_XY, 0.0)
    if not annotation.SetPosition2(*label_xyz):
        raise RuntimeError("failed to position hub detail label")
    draw.EditRebuild3()
    actual = tuple(float(value) for value in _read_member(annotation, "GetPosition"))
    if math.dist(actual, label_xyz) > 1e-8:
        raise RuntimeError(f"hub detail label position did not persist: {actual}")
    circles = tuple(_read_member(parent, "GetDetailCircles") or ())
    if len(circles) != 1:
        raise RuntimeError(
            f"expected one detail circle on section A-A, found {len(circles)}"
        )
    circle = _early_bound(circles[0], "IDetailCircle")
    place_detail_letter(adapter, circle, DETAIL_LETTER_XY, label="B")
    _rod_axis_in_detail(adapter, detail)
    return detail


# The joint (dt_pinion_lever_pieces), in DETAIL B's model (z, y) mm: the seat's
# callout lands on the crown-side seam half way up the barrel's wall, its text
# up-right of the detail clear of the pin-hole callout; ITEM 2 names the rod
# above the hub, ITEM 1 the crown's metal.  The item table and the bond note
# stand under the views, left of the title block.
SEAT_CALLOUT_MODEL_MM = (-GRIP_ROD_DIA / 2.0, (BORE + HUB_OD) / 4.0)
SEAT_CALLOUT_XY = (0.300, 0.228)
ITEM_LABEL_MODEL_MM = {1: (-6.3, -2.5), 2: (-1.5, 9.5)}
ITEM_LABEL_XY = {1: (0.298, 0.160), 2: (0.272, 0.250)}
ITEM_TABLE_TOP_LEFT = (0.016, 0.078)
BOND_NOTE_XY = (0.016, 0.034)


def _detail_xy(z_mm: float, y_mm: float) -> tuple[float, float]:
    """Sheet metres of a section-plane point (model z, y mm) in DETAIL B."""
    return (DETAIL_CENTER[0] - z_mm * _DS, DETAIL_CENTER[1] + y_mm * _DS)


def _detail_seams(adapter: Any, detail: Any) -> None:
    """The rod's two seams in DETAIL B: its flanks run on into the barrel from
    the hub's round down to the bore (``pieces.SEAM_SEGMENTS``), black solid
    lines straight into the detail's sketch (an inferred end snaps onto the
    section's outline), each read back at its drawn length."""
    draw = adapter.currentModel
    if not _early_bound(draw, "IDrawingDoc").ActivateView(view_name(adapter, detail)):
        raise RuntimeError("failed to activate hub detail for the seams")
    draw.ClearSelection2(True)
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    for index, ends in enumerate(pieces.SEAM_SEGMENTS):
        points = _sketch_points(adapter, detail, [_detail_xy(*end) for end in ends])
        previous_add_to_db = bool(manager.AddToDB)
        manager.AddToDB = True
        try:
            line = manager.CreateLine(*points[0], *points[1])
        finally:
            manager.AddToDB = previous_add_to_db
        if line is None:
            raise RuntimeError(f"failed to draw rod seam {index}")
        segment = _early_bound(line, "ISketchSegment")
        segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
        segment.Style = 0  # swLineCONTINUOUS
        if int(segment.Color) != 0 or int(segment.Style) != 0:
            raise RuntimeError(f"rod seam {index} did not keep its font")
        drawn, wanted = float(segment.GetLength()), math.dist(points[0], points[1])
        if abs(drawn - wanted) > 1e-6:
            raise RuntimeError(f"rod seam {index} drew {drawn} m, not {wanted} m")
        draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="lever detail rod seams")


def _hub_od_side(adapter: Any, detail: Any) -> None:
    """The barrel's Ø.51 across its O.D. on DETAIL B's side profile
    ([dwg.views.lathe]: diameters on the side view, not leadered onto the
    end view): the two section edges picked between face B and the rod's
    flank, proved to measure the model's O.D., the Ø and the .XX read back."""
    label = "barrel O.D."
    dimension = add_edge_dimension(
        adapter,
        detail,
        p0=_detail_xy(HUB_OD_PICK_Z_MM, HUB_OD / 2.0),
        p1=_detail_xy(HUB_OD_PICK_Z_MM, -HUB_OD / 2.0),
        text_xy=_detail_xy(*HUB_OD_TEXT_MODEL_MM),
        label=label,
        orientation="vertical",
    )
    assert_dimension_measures(adapter, dimension, expected_mm=HUB_OD, label=label)
    display = _early_bound(dimension, "IDisplayDimension")
    display.SetText(1, "<MOD-DIAM>")  # swDimensionTextPrefix
    if str(display.GetText(1) or "") != "<MOD-DIAM>":
        raise RuntimeError(f"{label}: the Ø prefix did not persist")
    if int(display.SetPrecision3(HUB_OD_PLACES, -1, -1, -1)) < 0:
        raise RuntimeError(f"{label}: failed to set {HUB_OD_PLACES}-place precision")
    if int(display.GetPrimaryPrecision2()) != HUB_OD_PLACES:
        raise RuntimeError(f"{label} did not keep {HUB_OD_PLACES} places")


def _joint_annotations(adapter: Any, detail: Any) -> None:
    """The seat's callout and the two item labels, pointer notes owned by
    DETAIL B."""
    add_leader_note(
        adapter,
        pieces.SEAT_CALLOUT,
        text_xy=SEAT_CALLOUT_XY,
        attach_xy=_detail_xy(*SEAT_CALLOUT_MODEL_MM),
        view=detail,
        label="rod seat callout",
    )
    for item, text in pieces.ITEM_LABELS.items():
        add_leader_note(
            adapter,
            text,
            text_xy=ITEM_LABEL_XY[item],
            attach_xy=_detail_xy(*ITEM_LABEL_MODEL_MM[item]),
            view=detail,
            label=f"{text} label",
        )


# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame (hub axis Z through origin, mouth face B at +Z, crown at -Z, grip
# rod along +Y, pin hole along X; built up: item 2, the rod, bonded into item
# 1, the barrel, ``dt_pinion_lever_pieces``).  Note 1 is the bond, and the
# built-up statement ``export_features._construction`` reads.
DRAWING_NOTES = pieces.DRAWING_NOTES
BUILT_UP_PERMISSION_NOTE = pieces.BUILT_UP_PERMISSION_NOTE
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_pinion_lever"
_SPEC = "dt_pinion_lever_spec"
_GEOM = "dt_pinion_lever_geometry"
_FRAME = (_SPEC, "__frame__")
_UNIT = (_GEOM, "UNIT")
_PIECES = "dt_pinion_lever_pieces"
_MOUTH_Z = HUB_LEN / 2.0
_APEX_Z = _MOUTH_Z - OVERALL_FROM_B
_DETAIL = ((_SELF, "DETAIL_KEEP"),)


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    model_sources=(_FRAME, (_GEOM, "HUB_LEN"), (_GEOM, "HUB_OD"), (_GEOM, "ROD_LEN")),
    precision_sources=((_SPEC, "DRAWING_PRECISION"), (_SPEC, "DRAWING_PRECISION_BY_NAME")),
)
# Face B, the flat mouth face: rule 10's one baseline every axial station
# reads from (DETAIL B).
requirement(
    "mouth_face_b",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), _MOUTH_Z),),
    requirements=("plane",),
    fields={"plane": (_plane("z", _MOUTH_Z), (_FRAME, (_GEOM, "HUB_LEN")))},
)
# The hub, Ø.51 at .XX (DETAIL B's side profile, _hub_od_side).
requirement(
    "hub",
    kind="boss",
    faces=(CylinderFace(HUB_OD),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ((0.0, 0.0, 1.0), (_FRAME,)),
        "dia": (
            limits(HUB_OD, HUB_OD_PLACES, unit=UNIT),
            ((_GEOM, "HUB_OD"), _UNIT, (_SELF, "HUB_OD_TEXT_MODEL_MM")),
        ),
        "dia_nominal": (HUB_OD, ((_GEOM, "HUB_OD"),)),
        "extent_x": ([-HUB_OD / 2.0, HUB_OD / 2.0], ((_GEOM, "HUB_OD"),)),
        # Item 1's own width across the rod's axis: item 2 is its own blank.
        "extent_y": ([-HUB_OD / 2.0, HUB_OD / 2.0], ((_GEOM, "HUB_OD"),)),
        "extent_z": ([_APEX_Z, _MOUTH_Z], ((_GEOM, "HUB_LEN"), (_GEOM, "OVERALL_FROM_B"))),
    },
    precision={"dia": HUB_OD_PLACES},
)
# The domed crown, SR.41 (TOP_KEEP "CapR"), its apex .49 from B (DETAIL_KEEP
# "OverallFromB"); the end wall behind the bore reads from those two baselines.
requirement(
    "crown",
    kind="profile",
    faces=(SphereFace(2.0 * CAP_RADIUS, (0.0, 0.0, _APEX_Z + CAP_RADIUS)),),
    requirements=("radius", "overall"),
    fields={
        "radius": (
            limits(CAP_RADIUS, _P["CapR"], unit=UNIT),
            ((_GEOM, "CAP_RADIUS"), _UNIT, (_SELF, "TOP_KEEP")),
        ),
        "radius_nominal": (CAP_RADIUS, ((_GEOM, "CAP_RADIUS"),)),
        "radius_callout": ("SR", ((_SELF, "TOP_KEEP"),)),
        "overall": (
            limits(OVERALL_FROM_B, _P["OverallFromB"], unit=UNIT),
            ((_GEOM, "OVERALL_FROM_B"), _UNIT, *_DETAIL),
        ),
        "overall_nominal": (OVERALL_FROM_B, ((_GEOM, "OVERALL_FROM_B"),)),
        "overall_from": ("mouth_face_b", _DETAIL),
        "apex_at": ([0.0, 0.0, _APEX_Z], (_FRAME, (_GEOM, "OVERALL_FROM_B"))),
    },
    precision={"radius": _P["CapR"], "overall": _P["OverallFromB"]},
)
# The grip rod, item 2: the 1/4 round as supplied (ITEM_TABLE_ROWS prints the
# stock, no diameter on the views), its tip 3.39 from the hub axis
# (FRONT_KEEP "RodTipY"), its axis .20 from B (DETAIL_KEEP "GripFromB"). It is
# item 2, bonded into a Ø.250 E drilled seat in the barrel (SEAT_CALLOUT in DETAIL B;
# note 1 gives the clearance, the grade and the cure); the seat's walls print
# WALL .045 MIN (RV-01, cad/config/exceptions/dt-pinion-lever.yaml).
requirement(
    "grip_rod",
    kind="boss",
    faces=(
        CylinderFace(GRIP_ROD_DIA, contains_y_mm=ROD_LEN / 2.0),
        PlanarFace((0.0, 1.0, 0.0), ROD_LEN),
    ),
    requirements=("dia_ref", "length", "station", "seat_dia", "bond_clearance", "piece_length_ref"),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ((0.0, 1.0, 0.0), (_FRAME,)),
        "dia_ref": (pieces.ROD_STOCK_REF, ((_PIECES, "ROD_STOCK_REF"), (_PIECES, "ITEM_TABLE_ROWS"))),
        "stock_form": (pieces.ROD_STOCK_FORM, ((_PIECES, "ROD_STOCK_FORM"), (_PIECES, "ITEM_TABLE_ROWS"))),
        "length": (
            limits(ROD_LEN, _P["RodTipY"], unit=UNIT),
            ((_GEOM, "ROD_LEN"), _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "length_nominal": (ROD_LEN, ((_GEOM, "ROD_LEN"),)),
        "length_from": ("hub", ((_SELF, "FRONT_KEEP"),)),
        "station": (
            limits(_MOUTH_Z, _P["GripFromB"], unit=UNIT),
            ((_GEOM, "HUB_LEN"), _UNIT, *_DETAIL),
        ),
        "station_nominal": (_MOUTH_Z, ((_GEOM, "HUB_LEN"),)),
        "station_from": ("mouth_face_b", _DETAIL),
        "extent_y": ([-HUB_OD / 2.0, ROD_LEN], ((_GEOM, "HUB_OD"), (_GEOM, "ROD_LEN"))),
        "piece_item": (2, ((_PIECES, "ITEM_TABLE_ROWS"),)),
        "piece_length_ref": (pieces.ROD_PIECE_LEN, ((_PIECES, "ROD_PIECE_LEN"), (_PIECES, "ITEM_TABLE_ROWS"))),
        "seat_dia": (
            list(pieces.SEAT_BAND),
            ((_PIECES, "SEAT_BAND"), _UNIT, (_PIECES, "SEAT_CALLOUT")),
        ),
        "seat_dia_nominal": (pieces.SEAT_DIA, ((_PIECES, "SEAT_DIA"),)),
        "seat_drill": (pieces.SEAT_DRILL, ((_PIECES, "SEAT_DRILL"), (_PIECES, "SEAT_CALLOUT"))),
        "seat_into_bore": (True, ((_PIECES, "SEAT_CALLOUT"),)),
        "seat_wall_min": (pieces.SEAT_WALL_MIN, ((_PIECES, "SEAT_WALL_MIN"), (_PIECES, "SEAT_CALLOUT"))),
        "bond_clearance": (
            list(pieces.BOND_CLEARANCE),
            ((_PIECES, "BOND_CLEARANCE"), (_PIECES, "BUILT_UP_PERMISSION_NOTE")),
        ),
        "bond_compound": (pieces.BOND_COMPOUND, ((_PIECES, "BOND_COMPOUND"), (_PIECES, "BUILT_UP_PERMISSION_NOTE"))),
        "bond_cure_h": (pieces.BOND_CURE_HOURS, ((_PIECES, "BOND_CURE_HOURS"), (_PIECES, "BUILT_UP_PERMISSION_NOTE"))),
    },
    precision={
        "length": _P["RodTipY"],
        "station": _P["GripFromB"],
        "seat_dia": pieces.SEAT_PLACES,
        "bond_clearance": 3,
    },
)
# The blind bore, Ø.257 (FRONT_KEEP "HubBore"), F DRILL with no band, the
# MHA-DT-17 rod entering by hand as acceptance (fit audit F23; ``dia`` and
# clearance are the drill's analysis band); flat floor .32 from B
# (DETAIL_KEEP "BoreDepthFromB"; repeated as (.32) REF on the callout).
requirement(
    "bore",
    kind="hole",
    faces=(
        CylinderFace(BORE, contains_z_mm=0.0),
        PlanarFace((0.0, 0.0, 1.0), _MOUTH_Z - BORE_DEPTH),
    ),
    requirements=("dia", "depth", "flat_bottom", "process", "mate", "floor_corner_r_max"),
    fields={
        "at": ([0.0, 0.0, _MOUTH_Z], (_FRAME, (_GEOM, "HUB_LEN"))),
        "axis": ((0.0, 0.0, -1.0), (_FRAME,)),
        "dia": (
            limits(BORE, _P["HubBore"], BORE_BAND, unit=UNIT),
            ((_GEOM, "BORE"), "BORE_BAND", _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "dia_nominal": (BORE, ((_GEOM, "BORE"),)),
        "depth": (
            limits(BORE_DEPTH, _P["BoreDepthFromB"], unit=UNIT),
            ((_GEOM, "BORE_DEPTH"), _UNIT, *_DETAIL),
        ),
        "depth_nominal": (BORE_DEPTH, ((_GEOM, "BORE_DEPTH"),)),
        "depth_from": ("mouth_face_b", _DETAIL),
        "depth_callout": (f"({_BORE_DEPTH_TEXT})", ((_SELF, "HUB_BORE_CALLOUT"),)),
        "flat_bottom": (True, ((_SELF, "HUB_BORE_CALLOUT"),)),
        "floor_corner_r_max": (
            BORE_FLOOR_CORNER_R_MAX,
            ("BORE_FLOOR_CORNER_R_MAX", "BORE_FLOOR_CORNER_TEXT", (_SELF, "HUB_BORE_CALLOUT")),
        ),
        "process": ("drill", ((_SELF, "HUB_BORE_CALLOUT"),)),
        "drill": ("F", ((_SELF, "HUB_BORE_CALLOUT"),)),
        "mate": (LIFT_ROD_NUMBER, ("LIFT_ROD_NUMBER", (_SELF, "HUB_BORE_CALLOUT"))),
        "fit": ("rod enters by hand", ((_SELF, "HUB_BORE_CALLOUT"),)),
        "clearance": (
            [value * _MM_PER_IN for value in BORE_CLEARANCE_IN],
            ((_SELF, "BORE_CLEARANCE_IN"),),
        ),
        "callout": (HUB_BORE_CALLOUT, ((_SELF, "DIMENSION_CALLOUTS"),)),
    },
    precision={"dia": _P["HubBore"], "depth": _P["BoreDepthFromB"]},
)
# The Ø.064 pin hole, match-drilled through hub and rod at assembly on
# MHA-DT-17 (DETAIL_KEEP "PinHoleDia"), .16 from B (DETAIL_KEEP "PinHoleFromB").
_PIN_CALLOUT = ("PIN_HOLE_CALLOUT", (_SELF, "DIMENSION_CALLOUTS"))
requirement(
    "pin_hole",
    kind="hole",
    faces=(CylinderFace(PIN_HOLE_DIA),),
    requirements=("dia", "thru", "process", "station"),
    fields={
        "at": ([0.0, 0.0, PIN_HOLE_Z], (_FRAME, (_GEOM, "PIN_HOLE_Z"))),
        "axis": ((1.0, 0.0, 0.0), (_FRAME,)),
        "dia": (
            drilled_limits(PIN_HOLE_DIA, _P["PinHoleDia"], unit=UNIT),
            ((_GEOM, "PIN_HOLE_DIA"), _UNIT, *_DETAIL),
        ),
        "dia_nominal": (PIN_HOLE_DIA, ((_GEOM, "PIN_HOLE_DIA"),)),
        "thru": (True, _PIN_CALLOUT),
        "process": ("match_drill", _PIN_CALLOUT),
        "made_at": ("assembly", _PIN_CALLOUT),
        "mate": (LIFT_ROD_NUMBER, ("LIFT_ROD_NUMBER", *_PIN_CALLOUT)),
        "crosses": ("bore", (_FRAME, *_DETAIL)),
        "station": (
            limits(PIN_HOLE_FROM_MOUTH, _P["PinHoleFromB"], unit=UNIT),
            ((_GEOM, "PIN_HOLE_FROM_MOUTH"), _UNIT, *_DETAIL),
        ),
        "station_nominal": (PIN_HOLE_FROM_MOUTH, ((_GEOM, "PIN_HOLE_FROM_MOUTH"),)),
        "station_from": ("mouth_face_b", _DETAIL),
        "callout": (PIN_HOLE_CALLOUT, _PIN_CALLOUT),
    },
    precision={"dia": _P["PinHoleDia"], "station": _P["PinHoleFromB"]},
)


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pinion-lever source", adapter.open_model(str(SOURCE)))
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
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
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
            0: "Pinion Engage Lever Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "pinion engage lever; pinned hub; straight grip rod",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # Sheet-owned text first, while no view is active: the item table and the
    # bond note (dt_pinion_lever_pieces; MHA-DT-05's pieces sheet).
    insert_general_table(
        adapter,
        title=pieces.ITEM_TABLE_TITLE,
        header=pieces.ITEM_TABLE_HEADER,
        rows=pieces.ITEM_TABLE_ROWS,
        top_left=ITEM_TABLE_TOP_LEFT,
        label="pinion lever item table",
    )
    if add_note(adapter, pieces.DRAWING_NOTES, *BOND_NOTE_XY) is None:
        raise RuntimeError("failed to add the pinion lever's bond note")
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(1, 1))
    top = place_view(adapter, str(SOURCE), "*Top", *TOP_CENTER, scale=(1, 1))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 1))
    # Section A-A and its detail show the blind bore, floor, end wall, and far
    # pin hole in solid lines, so orthographic and iso views use HLR.
    for view in (front, top, iso):
        set_hidden_lines_removed(adapter, view)

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="lever front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # Single-arrow near-side leaders (#1011) so the two concentric hub diameter
    # lines do not cross at the centre.
    for name in NEAR_SIDE_DIAMETERS:
        matches = [a for a in front_annotations if dimension_name(adapter, a) == name]
        if len(matches) != 1:
            raise RuntimeError(f"expected one {name} dimension, found {len(matches)}")
        set_near_side_diameter(matches[0], f"lever {name}")
    rebuild_drawing(adapter, label="hub diameters' near-side leaders")
    top_annotations = curate_view_dimensions(
        adapter,
        top,
        keep=TOP_KEEP,
        view_label="lever top",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # Axial stations live in hidden reference sketches (#880). Show them on
    # both the part and the front view while creating/dimensioning section A-A
    # and its detail, because derived views select items through the parent
    # view (the front view sees every station line end-on).
    with part_sketches_shown(
        adapter,
        source_model,
        REFERENCE_SKETCHES,
        label="hub detail stations",
        base_view=front,
    ):
        section = _lever_section(adapter, front)
        detail = _hub_detail(adapter, section)
        set_hidden_lines_removed(adapter, detail)
        detail_annotations = curate_view_dimensions(
            adapter,
            detail,
            keep=DETAIL_KEEP,
            view_label="hub detail",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        )
    annotations = [*front_annotations, *top_annotations, *detail_annotations]
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to front view")
    if not auto_center_marks(adapter, detail, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to the pin hole")
    _detail_seams(adapter, detail)
    _hub_od_side(adapter, detail)
    _joint_annotations(adapter, detail)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Pinion Engage Lever Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

r"""Detail A of the cutting arbors' sheets: the shoulder groove and the seat's
end root, enlarged.

MHA-DT-03-TL-03 and MHA-DT-03-TL-07 each print a relief groove at the
shoulder and a corner limit at the seat's end (owner audit 2026-11-29,
inside-corner seats); at the side view's 3:1 the .02 groove is 1.5 mm of
sheet under the seat's own Ø text, so both print here instead.

Native detail views import no dimensions (draw_pd_transgear_knob_shaft
detail B), so detail A is draw_mg_wheel_axle's recipe: a second *Right
model view at the detail's scale, moved so the focus (on the axis, midway
between the shoulder and the seat's end) lands on the detail's centre,
dimensioned uncropped, then cropped to an exact circle that holds both
silhouettes of the groove's floor (a crop drops a dimension whose reference
it cuts away), the shoulder face and the seat's end step. The side view
carries the same circle at its scale and the letter; the detail its label.

Layout, sheet metres, about the crop (both arbors' sheets put the detail
in the field right of the grip's end, over the isometric): the groove's Ø
over the crop, its text toward the head; its width under the crop, its
text toward the tail; the groove roots' "2X R.004 MAX" right of the crop;
the seat-end root's radius under the crop's lower left.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import add_note, dimension_name, place_view

import _telemetry
from _com import _early_bound
from _drawing_common import view_name
from _drawing_detail_crop import native_circle_geometry
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_projection import model_point_in_view, model_points_in_view

DETAIL_LETTER = "A"
# The crop holds the seat at both stations by this much (model mm).
CROP_MARGIN_MM = 0.3
CROP_NO_ERROR = 1  # swCropViewErrors_e.swCropViewErrors_NoError
DETAIL_POSITION_TOL_M = 1e-4
CIRCLE_TOL_M = 1e-7
NOTE_POSITION_TOL_M = 1e-5
ANNOTATION_DISPLAY_DIMENSION = 4  # swAnnotationType_e.swDisplayDimension
TEXT_GAP = 0.003
# The groove's Ø text over the crop, its width's under it.
DIA_RISE = 0.006
WIDTH_DROP = 0.006
WIDTH_RUN = 0.010
# The groove roots' radius right of the crop, at the crop's mid-height.
ROOTS_RUN = 0.014
# The seat-end root's radius under the crop's lower left.
SEAT_END_RUN = 0.026
SEAT_END_DROP = 0.009
# The label under the crop; the side view's letter under its mark.
LABEL_DROP = 0.019
LABEL_RUN = 0.012
LETTER_DROP = 0.003
DETAIL_NAMES = ("ShoulderGrooveDia", "ShoulderGrooveWidth", "ShoulderGrooveR", "SeatEndR")


@dataclass(frozen=True)
class RootDetail:
    """One arbor's detail A: ``spec`` is its spec module (the two arbors
    share every name read here)."""

    spec: ModuleType
    source: str
    scale: tuple[int, int]
    center: tuple[float, float]
    side_scale: float

    @property
    def ratio(self) -> float:
        return self.scale[0] / self.scale[1]

    @property
    def focus_z(self) -> float:
        return (self.spec.SHOULDER_Z + self.spec.SEAT_END_Z) / 2.0

    @property
    def focus_m(self) -> tuple[float, float, float]:
        return (0.0, 0.0, self.focus_z / 1000.0)

    @property
    def radius_mm(self) -> float:
        half = (self.spec.SEAT_END_Z - self.spec.SHOULDER_Z) / 2.0
        return math.hypot(half, self.spec.SEAT_DIA / 2.0) + CROP_MARGIN_MM

    @property
    def crop_radius(self) -> float:
        return self.radius_mm * self.ratio / 1000.0

    @property
    def label_text(self) -> str:
        return f"DETAIL {DETAIL_LETTER}\nSCALE {self.scale[0]} : {self.scale[1]}"


def _activate_view(adapter: Any, view: Any, *, label: str) -> str:
    """Make ``view`` the active view (sketch entities and notes land in it)."""
    name = view_name(adapter, view)
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(name):
        raise RuntimeError(f"failed to activate the {label} {name!r}")
    adapter.currentModel.ClearSelection2(True)
    return name


@_telemetry.traced("arbor_detail.exact_circle", label_param="label")
def _exact_circle(
    adapter: Any,
    view: Any,
    center: tuple[float, float],
    radius: float,
    *,
    label: str,
) -> Any:
    """Sketch a circle in the ACTIVE ``view``'s own sketch from sheet points,
    straight to the sketch database (no inference snapping), and read it
    back (draw_mg_wheel_axle._exact_circle)."""
    sketch = _early_bound(_early_bound(view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (center, (center[0] + radius, center[1])):
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        circle = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if circle is None:
        raise RuntimeError(f"failed to sketch the {label} circle")
    actual_centre, actual_radius = native_circle_geometry(circle, label=label)
    asked_radius = math.dist(points[0], points[1])
    if (
        math.dist(actual_centre, points[0]) > CIRCLE_TOL_M
        or abs(actual_radius - asked_radius) > CIRCLE_TOL_M
    ):
        raise RuntimeError(f"the {label} circle moved or changed radius")
    return circle


@_telemetry.traced("arbor_detail.place")
def place_detail(adapter: Any, detail: RootDetail) -> Any:
    """Detail A, uncropped, moved so its focus lands on its centre; a view at
    another scale raises."""
    draw = adapter.currentModel
    view = _early_bound(
        place_view(adapter, detail.source, "*Right", *detail.center, scale=detail.scale),
        "IView",
    )
    draw.EditRebuild3()
    ratio = tuple(float(value) for value in view.ScaleRatio)
    if ratio != tuple(float(value) for value in detail.scale):
        raise RuntimeError(f"arbor detail scale {ratio!r}, expected {detail.scale!r}")
    center = model_point_in_view(adapter, view, detail.focus_m, label="arbor detail focus")
    position = tuple(float(value) for value in view.Position)
    target = [position[axis] + detail.center[axis] - center[axis] for axis in range(2)]
    if not view.SetViewPosition(double_array(target), False):
        raise RuntimeError("failed to move the arbor detail onto its sheet position")
    draw.EditRebuild3()
    found = model_point_in_view(adapter, view, detail.focus_m, label="arbor detail focus")
    if math.dist(found, detail.center) > DETAIL_POSITION_TOL_M:
        raise RuntimeError(f"arbor detail focus sits at {found!r}, not {detail.center!r}")
    return view


def detail_keep(
    adapter: Any, detail: RootDetail, view: Any
) -> dict[str, tuple[float, float]]:
    """Each detail dimension's text position from the projected model."""
    spec = detail.spec
    groove_mid = spec.SHOULDER_Z + spec.SHOULDER_GROOVE_WIDTH / 2.0
    names = ["head", "tail", "top", "groove"]
    head, tail, top, groove = model_points_in_view(
        adapter,
        view,
        [
            (0.0, 0.0, 0.0),
            (0.0, 0.0, spec.ARBOR_END_Z / 1000.0),
            (0.0, spec.SEAT_DIA / 2000.0, detail.focus_z / 1000.0),
            (0.0, 0.0, groove_mid / 1000.0),
        ],
        label="arbor detail stations",
        names=names,
    )
    if top[1] <= detail.center[1]:
        raise RuntimeError("the arbor detail does not draw model +Y up")
    outward = math.copysign(1.0, head[0] - tail[0])
    cx, cy = detail.center
    crop = detail.crop_radius
    return {
        "ShoulderGrooveDia": (groove[0] + outward * TEXT_GAP, cy + crop + DIA_RISE),
        "ShoulderGrooveWidth": (groove[0] - outward * WIDTH_RUN, cy - crop - WIDTH_DROP),
        "ShoulderGrooveR": (cx + outward * (crop + ROOTS_RUN), cy),
        "SeatEndR": (cx - outward * SEAT_END_RUN, cy - crop - SEAT_END_DROP),
    }


def _view_dimension_names(adapter: Any, view: Any) -> list[str]:
    """The model-dimension names ``view`` holds, sorted; notes skipped."""
    annotations = (
        _early_bound(annotation, "IAnnotation")
        for annotation in (_early_bound(view, "IView").GetAnnotations() or ())
    )
    return sorted(
        name
        for name in (
            dimension_name(adapter, annotation)
            for annotation in annotations
            if int(annotation.GetType()) == ANNOTATION_DISPLAY_DIMENSION
        )
        if name
    )


@_telemetry.traced("arbor_detail.crop")
def _crop(adapter: Any, detail: RootDetail, view: Any) -> None:
    """Crop detail A to its exact circle; status, IsCropped, the outline and
    its style are read back and raise."""
    draw = adapter.currentModel
    view = _early_bound(view, "IView")
    uncropped = tuple(float(value) for value in view.GetOutline())
    _activate_view(adapter, view, label="arbor detail")
    circle = _exact_circle(
        adapter, view, detail.center, detail.crop_radius, label="arbor-detail crop"
    )
    selection = _early_bound(draw.SelectionManager, "ISelectionMgr")
    data = _early_bound(selection.CreateSelectData(), "ISelectData")
    data.View = view
    if _early_bound(circle, "ISketchSegment").Select4(False, data) is not True:
        raise RuntimeError("cannot select the arbor-detail crop circle")
    status = int(view.Crop2(False, False, 1))
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    view.UpdateViewDisplayGeometry()
    cropped = bool(view.IsCropped())
    outline = tuple(float(value) for value in view.GetOutline())
    if status != CROP_NO_ERROR or not cropped:
        raise RuntimeError(
            f"arbor detail is not cropped: Crop2 status {status}, IsCropped {cropped}"
        )
    # Uncropped, the view spans the whole arbor (~60 mm at 1:1); the crop a
    # few mm of it, so a crop that took at least halves the width.
    if (
        len(outline) != 4
        or len(uncropped) != 4
        or outline[2] - outline[0] > (uncropped[2] - uncropped[0]) / 2.0
    ):
        raise RuntimeError(
            f"arbor-detail crop did not take: outline {outline!r}, before {uncropped!r}"
        )
    if (bool(view.CropViewJaggedOutline), bool(view.CropViewNoOutline)) != (False, False):
        raise RuntimeError("arbor detail's crop boundary is not its plain circle")


@_telemetry.traced("arbor_detail.dimensions")
def dimension_then_crop(adapter: Any, detail: RootDetail, view: Any) -> list[Any]:
    """Import and curate detail A's dimensions uncropped, then crop it; any
    kept dimension the crop drops raises."""
    keep = detail_keep(adapter, detail, view)
    if set(keep) != set(DETAIL_NAMES):
        raise AssertionError("detail A's layout and its dimensions disagree")
    annotations = curate_view_dimensions(
        adapter,
        view,
        keep=keep,
        view_label="arbor detail",
        dimensions_by_feature=detail.spec.DRAWING_DIMENSIONS,
    )
    _crop(adapter, detail, view)
    lost = sorted(set(keep) - set(_view_dimension_names(adapter, view)))
    if lost:
        raise RuntimeError(f"arbor detail lost {lost} to its crop")
    return annotations


def _plain_text(text: str) -> str:
    return " ".join(str(text).split())


def _add_view_note(
    adapter: Any, view: Any, text: str, xy: tuple[float, float], *, label: str
) -> None:
    """A free note in ``view`` at ``xy`` (its top-left corner); a note that
    did not land in its view, or did not keep its position, raises."""
    _activate_view(adapter, view, label=label)
    note = add_note(adapter, text, *xy)
    if note is None:
        raise RuntimeError(f"failed to add the {label} note")
    annotation = _early_bound(_early_bound(note, "INote").GetAnnotation(), "IAnnotation")
    position = tuple(float(value) for value in (annotation.GetPosition() or ()))
    if len(position) < 2 or math.dist(position[:2], xy) > NOTE_POSITION_TOL_M:
        raise RuntimeError(f"{label} note sits at {position!r}, not {xy!r}")
    texts = [
        _plain_text(_early_bound(found, "INote").GetText() or "")
        for found in (_early_bound(view, "IView").GetNotes() or ())
    ]
    if texts.count(_plain_text(text)) != 1:
        raise RuntimeError(f"{label} note did not land in its view: {texts!r}")


@_telemetry.traced("arbor_detail.mark_and_label")
def mark_and_label(
    adapter: Any,
    detail: RootDetail,
    view: Any,
    side: Any,
    sheet_scale: tuple[float, float],
) -> None:
    """Circle detail A's crop on the side view in the outline's black, letter
    it under the circle, and label the detail under its crop."""
    _activate_view(adapter, side, label="side view")
    center = model_point_in_view(adapter, side, detail.focus_m, label="arbor detail mark")
    mark_radius = detail.radius_mm * detail.side_scale / 1000.0
    circle = _exact_circle(adapter, side, center, mark_radius, label="arbor-detail mark")
    segment = _early_bound(circle, "ISketchSegment")
    segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
    if int(segment.Color) != 0:
        raise RuntimeError("arbor-detail mark circle colour did not persist")
    adapter.currentModel.ClearSelection2(True)
    adapter.currentModel.EditRebuild3()
    sheet = _early_bound(
        _early_bound(adapter.currentModel, "IDrawingDoc").GetCurrentSheet(), "ISheet"
    )
    if not sheet.SetScale(*sheet_scale, False, False):
        raise RuntimeError("failed to pin sheet scale before labelling the arbor detail")
    letter_xy = (center[0] - TEXT_GAP / 2.0, center[1] - mark_radius - LETTER_DROP)
    label_xy = (
        detail.center[0] - LABEL_RUN,
        detail.center[1] - detail.crop_radius - LABEL_DROP,
    )
    for target, text, xy, label in (
        (view, detail.label_text, label_xy, "arbor-detail label"),
        (side, DETAIL_LETTER, letter_xy, "arbor-detail letter"),
    ):
        _add_view_note(adapter, target, text, xy, label=label)

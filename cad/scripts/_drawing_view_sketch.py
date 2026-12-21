"""Circles and lines in a drawing view's own sketch, at exact sheet points.

Detail boundaries, crop circles and explode trails are authored straight to
the sketch database and read back. Created through the inference engine
instead (``ISketchManager.AddToDB = False``), a centre, rim or line end snaps
to model silhouettes within a screen-pixel aperture. The farm seats keep
inference on (solidworks-pool ``agent/seat_settings.py``), so the entity drawn
depended on the zoom left by whatever ran before it (#4687). On
``fr_frame_assembly`` sheet 2 the DETAIL D boundary, asked for at 8.50 mm,
printed at 9.30 mm in one build and 6.64 mm in the next, and the support
trail's vertical moved 1.07 mm and then 3.79 mm off its logged ends.
"""

from __future__ import annotations

import math
from typing import Any, Literal, Sequence

from solidworks_mcp.adapters.com_variant import double_array

from _com import _early_bound
from _drawing_detail_crop import native_circle_geometry
import _telemetry

# Read-back tolerance, view-sketch metres: an entity authored to the database
# lands where it was asked, to floating-point noise.
VIEW_SKETCH_TOL_M = 1e-7


def _line_ends(segment: Any) -> tuple[tuple[float, float], tuple[float, float]]:
    line = _early_bound(segment, "ISketchLine")
    ends = []
    for accessor in ("GetStartPoint2", "GetEndPoint2"):
        point = _early_bound(getattr(line, accessor)(), "ISketchPoint")
        ends.append((float(point.X), float(point.Y)))
    return ends[0], ends[1]


def sketch_in_view(
    adapter: Any,
    view: Any,
    sheet_points: Sequence[tuple[float, float]],
    kind: Literal["circle", "line"],
    *,
    label: str,
) -> Any:
    """Author a ``kind`` in the ACTIVE ``view``'s own sketch at two sheet
    points (m): "circle" takes its centre and a rim point, "line" its ends.

    The entity goes straight to the sketch database, is read back against the
    request in view-sketch coordinates and recorded as a
    ``drawing.view_sketch`` event. Returns its ``ISketchSegment``; nothing is
    left selected, so a caller that hands it to ``Crop2`` selects it with
    :func:`select_view_sketch_segment`.
    """
    if len(sheet_points) != 2:
        raise ValueError(f"{label}: a {kind} takes two sheet points")
    view = _early_bound(view, "IView")
    sketch = _early_bound(view.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in sheet_points:
        point = _early_bound(
            utility.CreatePoint(double_array([float(x), float(y), 0.0])),
            "IMathPoint",
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    create = {"circle": manager.CreateCircle, "line": manager.CreateLine}[kind]
    previous = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        segment = create(*points[0], *points[1])
    finally:
        manager.AddToDB = previous
    if segment is None:
        raise RuntimeError(f"failed to sketch the {label} {kind}")
    start, end = points[0][:2], points[1][:2]
    if kind == "circle":
        centre, radius = native_circle_geometry(segment, label=label)
        requested = (*start, math.dist(start, end))
        native = (centre[0], centre[1], radius)
    else:
        native_start, native_end = _line_ends(segment)
        requested = (*start, *end)
        native = (*native_start, *native_end)
    drift = max(abs(a - b) for a, b in zip(native, requested, strict=True))
    _telemetry.event(
        "drawing.view_sketch",
        label=label,
        kind=kind,
        requested_m=repr(requested),
        native_m=repr(native),
        drift_m=drift,
    )
    if drift > VIEW_SKETCH_TOL_M:
        raise RuntimeError(
            f"{label}: the {kind} drew at {native!r}, not the requested "
            f"{requested!r} (view-sketch metres; drift {drift:.3e} m)"
        )
    return _early_bound(segment, "ISketchSegment")


def select_view_sketch_segment(adapter: Any, view: Any, segment: Any, *, label: str) -> None:
    """Select ``segment`` by entity through ``view`` (what ``IView.Crop2``
    consumes), replacing the selection."""
    selection = _early_bound(adapter.currentModel.SelectionManager, "ISelectionMgr")
    data = _early_bound(selection.CreateSelectData(), "ISelectData")
    data.View = view
    if _early_bound(segment, "ISketchSegment").Select4(False, data) is not True:
        raise RuntimeError(f"cannot select the {label}")

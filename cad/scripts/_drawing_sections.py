"""Drawing section-view cutting-line creation and verification.

Sectioned-part drawings create and prove cutting lines here without coupling
unsectioned sheets to section-authoring changes.
"""

from __future__ import annotations

from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import view_name

from _com import _early_bound
from _drawing_common import rebuild_drawing
import _telemetry


# Cutting lines define the section measurement plane. Without direct-to-DB mode,
# ISketchManager.CreateLine runs through screen-space sketch inference and can
# snap endpoints onto nearby view edges (top_frame D-D tilted 4.29 deg, 0.674 mm
# off station). Endpoints are therefore authored direct-to-DB and read back.
_SECTION_LINE_TOLERANCE_M = 1e-9


def _assert_section_line_placed(
    adapter: Any,
    segment: Any,
    points: list[tuple[float, ...]],
    *,
    label: str,
) -> None:
    """Read the created cutting line's endpoints back off the sketch.

    Suppression is not evidence.  Exactness is the right bar: nothing
    legitimately moves an endpoint authored in sketch coordinates, and the
    smallest snap observed on a seat is five orders of magnitude above this
    tolerance, so a real snap can never hide under it and float noise can
    never trip it.
    """
    line = _early_bound(segment, "ISketchLine")
    for expected, accessor, which in (
        (points[0], "GetStartPoint2", "start"),
        (points[1], "GetEndPoint2", "end"),
    ):
        raw = adapter._get_attr_or_call(line, accessor)
        if raw is None:
            raise RuntimeError(f"{label}: the section line has no {which} point")
        point = _early_bound(raw, "ISketchPoint")
        actual = tuple(
            float(adapter._get_attr_or_call(point, axis)) for axis in ("X", "Y", "Z")
        )
        drift = max(abs(a - b) for a, b in zip(actual, expected))
        if drift > _SECTION_LINE_TOLERANCE_M:
            raise RuntimeError(
                f"{label}: the section cutting line's {which} point sits "
                f"{drift * 1000.0:.4g} mm from where it was authored "
                f"({actual} instead of {expected}) -- sketch inference snapped "
                "it onto nearby geometry, so the cut plane is not the requested "
                "one and every dimension taken off the section would be "
                "measured on the wrong plane"
            )


@_telemetry.traced("drawing.section_view", label_param="label")
def create_section_view(
    adapter: Any,
    parent_view: Any,
    *,
    line_start: tuple[float, float],
    line_end: tuple[float, float],
    view_xy: tuple[float, float],
    section_label: str,
    scale: tuple[int, int] = (1, 1),
    partial: bool = False,
    label: str,
) -> Any:
    """Create an unaligned section from one straight cutting-plane line.

    Converts sheet-meter endpoints into parent-sketch coordinates, creates the
    line in direct-to-DB mode to avoid inference snaps, verifies placement via
    :func:`_assert_section_line_placed`, and selects it for
    ``CreateSectionViewAt5``. Unaligned so recipes can position and scale it
    independently.

    ``partial=True`` sets ``swCreateSectionView_Partial`` for an ASME removed
    section (allowing a short line inside the part); pair with
    ``IDrSection::SetDisplayOnlySurfaceCut`` to hide geometry past the plane.
    """
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    name = view_name(adapter, parent_view)
    if not ddoc.ActivateView(name):
        raise RuntimeError(f"failed to activate section parent view {name!r} ({label})")
    draw.ClearSelection2(True)
    parent = _early_bound(parent_view, "IView")
    sketch = _early_bound(parent.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (line_start, line_end):
        point = _early_bound(
            math_utility.CreatePoint(double_array([float(x), float(y), 0.0])),
            "IMathPoint",
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    previous_add_to_db = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    try:
        segment = sketch_manager.CreateLine(*points[0], *points[1])
    finally:
        sketch_manager.AddToDB = previous_add_to_db
    if segment is None:
        raise RuntimeError(f"failed to create section line ({label})")
    _assert_section_line_placed(adapter, segment, points, label=label)
    selection_manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    selection_data = selection_manager.CreateSelectData()
    selection_data.View = parent_view
    selectable = _sw_type_info.early_bound_or_flag(segment, "ISketchSegment", "Select4")
    if not selectable.Select4(False, selection_data):
        raise RuntimeError(f"failed to select the section line ({label})")
    selected = int(selection_manager.GetSelectedObjectCount2(-1))
    if selected != 1:
        raise RuntimeError(
            f"selecting the section line produced {selected} entities ({label})"
        )
    # swCreateSectionView_NotAligned | swCreateSectionView_ScaleWithModel
    # (| swCreateSectionView_Partial for a removed section).
    options = 0x1 | 0x8 | (0x10 if partial else 0)
    section = ddoc.CreateSectionViewAt5(
        float(view_xy[0]),
        float(view_xy[1]),
        0.0,
        section_label,
        options,
        None,
        0.0,
    )
    if section is None:
        raise RuntimeError(f"failed to create section view ({label})")
    section = _sw_type_info.early_bound_or_flag(
        section, "IView", "GetSection", "SetViewPosition"
    )
    section.ScaleRatio = double_array([float(scale[0]), float(scale[1])])
    if not section.SetViewPosition(
        double_array([float(view_xy[0]), float(view_xy[1])]), False
    ):
        raise RuntimeError(f"failed to position section view ({label})")
    dr_section = section.GetSection()
    if dr_section is None:
        raise RuntimeError(f"section view has no section definition ({label})")
    dr_section = _sw_type_info.early_bound_or_flag(
        dr_section, "IDrSection", "SetAutoHatch", "SetLabel2"
    )
    dr_section.SetAutoHatch(True)
    if int(dr_section.SetLabel2(section_label)) < 0:
        raise RuntimeError(f"failed to persist section label ({label})")
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="create_section_view")
    return section

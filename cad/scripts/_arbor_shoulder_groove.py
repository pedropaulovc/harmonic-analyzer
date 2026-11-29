r"""The cutting arbors' shoulder relief groove and corner-limit fillets.

MHA-DT-03-TL-03 and MHA-DT-03-TL-07 each undercut their seat at the shoulder
(owner audit 2026-11-29, inside-corner seats): a rectangle on the Right
Plane, the side view's plane, so its Ø and width import there. The keyed
arbor's centre-hole recipe (``build_dt_cone_gear_tl_keyed_arbor._cut_centres``):
a centreline on the axis from the origin, the profile in model (radius along
+Y, station along +Z) mapped to the sketch through the builder's
``sketch_xy``, which also says which sketch axis runs along the arbor.

Profile: the floor from the shoulder face out along the seat by the width,
the far wall up past the seat, the top back to the shoulder face, the
shoulder face down to the floor. Dimensions, in creation order: the floor's
Ø (diametric from the centreline), its station from the grip's end face
along the axis, its width, and the top's rise over the floor (an
undriven overshoot past the seat, never printed).

Every inside corner the arbors print is a fillet at its printed radius,
the radius shown as the single limit "R.xxx MAX": no native tolerance,
" MAX" its suffix (build_pd_transgear_thumbnut._countersink_max_limit),
since swTolMAX prints a lowercase "max.". A spec lists them as
``CORNER_LIMITS``: (fillet feature, its dimension, the radius).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import _telemetry
from _check import check
from _com import _early_bound
from _dimensions import name_dimensions
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import _named_dimension
from _feature_tree import name_last_feature
from _part_checks import volume_check
from _sketch import (
    SketchDims,
    add_line_chain,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)

CornerLimits = Sequence[tuple[str, str, float]]

# The top runs this far past the seat (mm), so the cut meets no face there.
TOP_OVERSHOOT_MM = 0.5


def cut_shoulder_groove(
    adapter: Any,
    drive_jobs: list[tuple[str, str]],
    *,
    sketch_xy: Callable[[tuple[float, float, float]], tuple[float, float]],
    shoulder_z: float,
    seat_dia: float,
    groove_dia: float,
    groove_width: float,
    sketch_name: str,
    feature_name: str,
    shoulder_expression: str,
) -> None:
    """Revolve-cut the groove; its Ø, station and width are driven by the
    globals ``"ShoulderGrooveDia"``, ``shoulder_expression`` and
    ``"ShoulderGrooveWidth"``."""
    from solidworks_mcp.adapters.base import RevolveParameters

    label = "shoulder groove"
    check(f"create_sketch {label}", adapter.create_sketch("Right"))

    def point(radius: float, z: float) -> tuple[float, float]:
        return sketch_xy((0.0, radius, z))

    start, end = point(0.0, 0.0), point(0.0, shoulder_z + groove_width)
    along_x = abs(end[0]) > abs(end[1])
    if abs(start[0]) > 1e-6 or abs(start[1]) > 1e-6 or abs(end[1 if along_x else 0]) > 1e-6:
        raise RuntimeError(f"{label}: the axis maps to sketch {start}..{end}")
    axis_relation, face_relation = (
        ("horizontal", "vertical") if along_x else ("vertical", "horizontal")
    )
    along_distance, across_distance = (
        ("horizontal_distance", "vertical_distance")
        if along_x
        else ("vertical_distance", "horizontal_distance")
    )
    floor_r = groove_dia / 2.0
    top_r = seat_dia / 2.0 + TOP_OVERSHOOT_MM
    far_z = shoulder_z + groove_width
    profile = [
        point(floor_r, shoulder_z),
        point(floor_r, far_z),
        point(top_r, far_z),
        point(top_r, shoulder_z),
    ]
    dims = SketchDims()
    set_sketch_direct_db(adapter, True)
    axis = check(f"{label} axis", adapter.add_centerline(*start, *end))
    lines = add_line_chain(adapter, profile)
    set_sketch_direct_db(adapter, False)
    floor, far_wall, top, face = lines
    for i in range(len(lines)):
        check(
            f"{label} junction {i}",
            adapter.add_sketch_constraint(
                f"{lines[i]}.end", f"{lines[(i + 1) % len(lines)]}.start", "coincident"
            ),
        )
    for relation_label, first, second, relation in (
        (f"{label} axis along the arbor", axis, None, axis_relation),
        (f"{label} axis at the grip end", f"{axis}.start", "origin", "coincident"),
        (
            f"{label} axis ends across the far wall",
            f"{axis}.end",
            f"{floor}.end",
            "vertical_points" if along_x else "horizontal_points",
        ),
        (f"{label} floor along the arbor", floor, None, axis_relation),
        (f"{label} top along the arbor", top, None, axis_relation),
        (f"{label} far wall square", far_wall, None, face_relation),
        (f"{label} shoulder face square", face, None, face_relation),
    ):
        check(relation_label, adapter.add_sketch_constraint(first, second, relation))
    add_diametric_linear_dimension(
        adapter,
        axis,
        f"{floor}.start",
        point(floor_r + 1.0, shoulder_z + groove_width / 2.0),
        f"{label} floor diameter",
    )
    dims.record("ShoulderGrooveDia", '"ShoulderGrooveDia"')
    dimension_between(
        adapter, "origin", f"{floor}.start", along_distance, shoulder_z, f"{label} station"
    )
    dims.record("ShoulderGrooveStation", shoulder_expression)
    dimension_between(
        adapter, f"{floor}.start", f"{floor}.end", along_distance, groove_width, f"{label} width"
    )
    dims.record("ShoulderGrooveWidth", '"ShoulderGrooveWidth"')
    dimension_between(
        adapter,
        f"{far_wall}.start",
        f"{far_wall}.end",
        across_distance,
        top_r - floor_r,
        f"{label} rise",
    )
    dims.record("ShoulderGrooveRise")
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, sketch_name)
    drive_jobs += dims.apply(adapter, sketch_name)
    check(
        f"revolve {label}",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, feature_name)


def corner_fillet(
    adapter: Any,
    corner_limits: CornerLimits,
    feature: str,
    edge_points: list[list[float]],
    expected_volume: float,
) -> None:
    """One ``corner_limits`` fillet at its printed radius over the edges
    through ``edge_points`` (model mm), named, its radius named; the
    running volume gates it."""
    ((name, radius),) = [
        (name, radius) for owner, name, radius in corner_limits if owner == feature
    ]
    check(f"fillet {feature}", adapter.add_fillet(radius, edge_points, propagate=False))
    name_last_feature(adapter, feature)
    name_dimensions(adapter, feature, [name])
    volume_check(adapter, feature, expected_volume, 0.005 * expected_volume)


@_telemetry.traced("part.arbor.corner_max_limits")
def corner_max_limits(
    adapter: Any, corner_limits: CornerLimits, tol_type: int, suffix: str
) -> None:
    """Each ``corner_limits`` radius as its single limit, read back."""
    for feature, name, _radius in corner_limits:
        display, dimension = _named_dimension(adapter, feature, name)
        tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
        tolerance.Type = tol_type
        display = _early_bound(display, "IDisplayDimension")
        display.SetText(2, suffix)  # swDimensionTextSuffix
        if int(tolerance.Type) != tol_type or str(display.GetText(2) or "") != suffix:
            raise RuntimeError(f"{name}: the MAX single limit did not persist")

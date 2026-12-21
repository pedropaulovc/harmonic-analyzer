r"""Build MHA-DT-40, the steel cup glued in the crank handle's end.

Owner ruling 2026-12-20 (#4694): "ring should be actually a cup glued to
handle and screw goes through it".  The cup's rim is the bright ring at the
end of the ebonized grip MHA-DT-08, glued flush with its end face; the
MHA-DT-32 shoulder passes through the #15 hole in its floor and the slotted
head sits inside it.  Dimensions live in ``dt_crank_handle_cup_spec``.

Layout: one revolve about local +X, in the handle's frame: the cup's bottom
face at x=0, the inner floor at x=FLOOR_THICKNESS, the rim at x=LENGTH.  The
floor's inside corner is a tangent arc of INSIDE_CORNER_R_MAX, printed as its
single MAX limit.  ``Axis1`` is the cup axis.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_crank_handle_cup.py
"""

from __future__ import annotations

import math
import sys

import _telemetry
from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, set_global
from _document_units import apply_package_model_units
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import _named_dimension, apply_drawing_precision
from _feature_tree import name_last_feature
from _fit_deviations import deviations
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from dt_crank_handle_cup_spec import (
    BORE_DIA,
    DEPTH,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    FLOOR_HOLE_DIA,
    FLOOR_THICKNESS,
    INSIDE_CORNER_R_BAND,
    INSIDE_CORNER_R_MAX,
    INSIDE_CORNER_R_TOL_TYPE,
    ISOMETRIC_VIEW_NOTE,
    LENGTH,
    OUTER_DIA,
)

PART_NAME = "dt-crank-handle-cup"
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring

OUTER_R = OUTER_DIA / 2.0
BORE_R = BORE_DIA / 2.0
HOLE_R = FLOOR_HOLE_DIA / 2.0
_R = INSIDE_CORNER_R_MAX
# The tube, less the bore down to the floor and the floor's hole, plus the
# corner round's fill: the square corner's R x R less the quarter disc, swept
# about the axis at that fill's centroid radius.
_CORNER_AREA = _R**2 * (1.0 - math.pi / 4.0)
_CORNER_CENTROID_R = BORE_R - _R * (10.0 - 3.0 * math.pi) / (12.0 - 3.0 * math.pi)
V_CUP = (
    math.pi * (OUTER_R**2 * LENGTH - BORE_R**2 * DEPTH - HOLE_R**2 * FLOOR_THICKNESS)
    + 2.0 * math.pi * _CORNER_CENTROID_R * _CORNER_AREA
)
# The floor round as solved: a quarter turn from the bore to the floor.
FLOOR_ROUND_ARC_LENGTH = _R * math.pi / 2.0


def _check_floor_arc_sweep(adapter) -> None:
    """The rebuilt CupProfile's corner arc is the quarter, not its 270-degree
    complement (build_dt_crank_handle's former floor round)."""
    part = _early_bound(adapter.currentModel, "IPartDoc")
    feature = _early_bound(part.FeatureByName("CupProfile"), "IFeature")
    sketch = _early_bound(feature.GetSpecificFeature2(), "ISketch")
    lengths = []
    for raw in sketch.GetSketchSegments() or ():
        segment = _early_bound(raw, "ISketchSegment")
        if int(segment.GetType()) != 1:  # swSketchSegments_e.swSketchARC
            continue
        lengths.append(float(segment.GetLength()) * 1000.0)
    if len(lengths) != 1 or not math.isclose(lengths[0], FLOOR_ROUND_ARC_LENGTH, abs_tol=1e-4):
        raise RuntimeError(
            f"CupProfile arcs are {lengths} long, not the floor round's {FLOOR_ROUND_ARC_LENGTH}"
        )
    _telemetry.success(f"cup floor-round sweep read back: {lengths}")


def _inside_corner_max_limit(adapter) -> None:
    """The floor corner's radius as a MAX single limit carrying the band's
    deviations (build_pn_pen_rod._shoulder_fillet_max_limit's recipe)."""
    lower, upper = deviations(INSIDE_CORNER_R_BAND)
    _, dimension = _named_dimension(adapter, "CupProfile", "InsideCornerR")
    label = "InsideCornerR@CupProfile"
    value = float(dimension.SystemValue)
    if not math.isclose(value, INSIDE_CORNER_R_MAX / 1000.0, abs_tol=1e-9):
        raise RuntimeError(f"{label}: nominal {value * 1000.0:.7f} is not {INSIDE_CORNER_R_MAX}")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = INSIDE_CORNER_R_TOL_TYPE
    if not tolerance.SetValues(lower / 1000.0, upper / 1000.0):
        raise RuntimeError(f"{label}: SetValues rejected {lower:+g}/{upper:+g} mm")
    if (
        int(tolerance.Type) != INSIDE_CORNER_R_TOL_TYPE
        or not math.isclose(float(tolerance.GetMinValue()), lower / 1000.0, abs_tol=1e-12)
        or not math.isclose(float(tolerance.GetMaxValue()), upper / 1000.0, abs_tol=1e-12)
    ):
        raise RuntimeError(f"{label}: MAX-limit tolerance readback changed")
    _telemetry.success(f"{label}: single limit {INSIDE_CORNER_R_MAX:g} MAX")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import RevolveParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    # The mm suffix is load-bearing: the equation manager reads bare numbers in
    # document units (see build_dt_crankshaft).
    for name, value in (
        ("OuterDia", OUTER_DIA),
        ("BoreDia", BORE_DIA),
        ("Depth", DEPTH),
        ("Length", LENGTH),
        ("FloorHoleDia", FLOOR_HOLE_DIA),
        ("InsideCornerR", INSIDE_CORNER_R_MAX),
    ):
        set_global(adapter, name, f"{value}mm")

    floor_x = FLOOR_THICKNESS
    round_start = (floor_x + _R, BORE_R)
    round_end = (floor_x, BORE_R - _R)
    round_center = (floor_x + _R, BORE_R - _R)

    # Section on the Front plane, revolved about the X axis: the bottom face
    # -> OD -> rim -> bore -> the floor round -> floor -> floor hole.
    profile = SketchDims()
    check("create_sketch cup profile", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    axis = check("cup axis centerline", adapter.add_centerline(0.0, 0.0, LENGTH, 0.0))
    bottom, outer, rim, bore = add_line_chain(
        adapter,
        [(0.0, HOLE_R), (0.0, OUTER_R), (LENGTH, OUTER_R), (LENGTH, BORE_R), round_start],
        close=False,
    )
    # add_arc is CCW: bore -> floor is the 90-degree arc.
    floor_round = check(
        "cup floor round", adapter.add_arc(*round_center, *round_start, *round_end)
    )
    floor, hole = add_line_chain(
        adapter, [round_end, (floor_x, HOLE_R), (0.0, HOLE_R)], close=False
    )
    set_sketch_direct_db(adapter, False)

    check("axis horizontal", adapter.add_sketch_constraint(axis, None, "horizontal"))
    check(
        "axis starts at the origin",
        adapter.add_sketch_constraint(f"{axis}.start", "origin", "coincident"),
    )
    check(
        "axis ends under the rim",
        adapter.add_sketch_constraint(f"{axis}.end", f"{rim}.start", "vertical_points"),
    )
    check(
        "bottom face on the origin plane",
        adapter.add_sketch_constraint(f"{bottom}.start", "origin", "vertical_points"),
    )
    for label, entity, relation in (
        ("bottom face", bottom, "vertical"),
        ("OD", outer, "horizontal"),
        ("rim", rim, "vertical"),
        ("bore", bore, "horizontal"),
        ("floor", floor, "vertical"),
        ("floor hole", hole, "horizontal"),
    ):
        check(f"cup {label} {relation}", adapter.add_sketch_constraint(entity, None, relation))
    for first, second, label in (
        (bore, floor_round, "floor round on the bore"),
        (floor_round, floor, "floor round on the floor"),
    ):
        check(f"{label} tangent", adapter.add_sketch_constraint(first, second, "tangent"))
    # Dimensions in creation order; SketchDims renames them by that order.
    check("cup length", adapter.add_sketch_dimension(outer, None, "linear", LENGTH))
    profile.record("Length", '"Length"')
    dimension_between(
        adapter,
        f"{rim}.start",
        f"{floor}.start",
        "horizontal_distance",
        DEPTH,
        "rim to the inner floor",
    )
    profile.record("Depth", '"Depth"')
    add_diametric_linear_dimension(
        adapter, axis, outer, (LENGTH / 2.0, OUTER_R + 4.0), "OuterDia"
    )
    profile.record("OuterDia", '"OuterDia"')
    add_diametric_linear_dimension(
        adapter, axis, bore, ((floor_x + LENGTH) / 2.0, BORE_R - 1.0), "BoreDia"
    )
    profile.record("BoreDia", '"BoreDia"')
    add_diametric_linear_dimension(
        adapter, axis, hole, (floor_x / 2.0, HOLE_R - 1.0), "FloorHoleDia"
    )
    profile.record("FloorHoleDia", '"FloorHoleDia"')
    check(
        "floor round radius",
        adapter.add_sketch_dimension(floor_round, None, "radial", INSIDE_CORNER_R_MAX),
    )
    profile.record("InsideCornerR", '"InsideCornerR"')
    ensure_fully_defined(adapter, "cup profile sketch")
    check("exit_sketch cup profile", adapter.exit_sketch())
    name_last_feature(adapter, "CupProfile")
    drive_jobs = profile.apply(adapter, "CupProfile")
    check("revolve cup", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Cup")
    volume_check(adapter, "steel cup", V_CUP, 0.005 * V_CUP)

    name_bore_axis(adapter, "Front Plane", 0.0, "Top Plane", 0.0, "cup axis")

    force_rebuild(adapter)
    for dimension, expression in drive_jobs:
        drive_dimension(adapter, dimension, expression)
    force_rebuild(adapter)
    volume_check(adapter, "driven steel cup (equations neutral)", V_CUP, 0.005 * V_CUP)
    _check_floor_arc_sweep(adapter)

    # Every size prints the title block's row its places select; the floor
    # corner its single MAX limit.
    apply_material(adapter, MATERIAL)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    _inside_corner_max_limit(adapter)
    report_mass_properties(adapter)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {"Isometric View Note": ISOMETRIC_VIEW_NOTE},
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

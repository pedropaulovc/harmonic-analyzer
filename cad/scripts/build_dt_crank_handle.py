r"""Build the crank handle (book ch. 11, pp. 12-15).

Ebonized oak grip spinning on the MHA-DT-32 shoulder.  Owner rulings
2026-12-20 (#4694): the P4 outline the owner adjusted, five cubic Beziers
(``dt_crank_handle_spec.OUTLINE_IN``, the last re-fitted to the blunter Ø.440
end), a 3/16 hole straight through, the nose at Ø.500 bearing on the loose
MHA-DT-34 ring, and a counterbore in the end for the glued MHA-DT-40 cup.

Layout: handle axis along +X with x=0 at the ring's arm face (the oak's nose
at the ring's length).  A single revolve creates the nose face, the drilled
hole, the counterbore, the grip and the end face.  The vendored adapter
authors a spline by its fit points (``add_spline``: ``CreateSpline2``), not by
Bezier control points, so the grip is one spline through stations on the
owner's curves (``FIT_POINTS``, about every .010 with every join), fixed in
place; after the revolve the native curve is read back against the outline
(``SPLINE_FIT_TOLERANCE_MM``, .0005) at every table station's radius and at
dense samples of every curve.  The nose and end diameters and the overall
length then follow from the fixed spline: they are driven dimensions, read
back against the spec, and print with the drawing's bands.  The counterbore's
diameter and its floor from the nose face drive.  Its floor corner takes the
title block's R.040 MAX, so it is modelled sharp.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_crank_handle.py
"""

from __future__ import annotations

import math
import sys

import _telemetry
from _appearance import PANEL_BLACK, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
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
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_tolerances import set_dimension_symmetric_tolerance
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _saved_part_guard import require_saved_drawing_properties

PART_NAME = "dt-crank-handle"
MATERIAL = "Oak"  # see _appearance.apply_material docstring

# Primitive nominals come from the drawing spec (single source of truth shared
# with the manufacturing print).
from dt_crank_handle_spec import (  # noqa: E402
    BANDED_DIAMETERS,
    COUNTERBORE_DIA,
    COUNTERBORE_DEPTH,
    COUNTERBORE_FLOOR_X,
    COUNTERBORE_R,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    END_DIA,
    END_R,
    FIT_POINTS,
    ISOMETRIC_VIEW_NOTE,
    NOSE_DIA,
    NOSE_R,
    NOSE_TO_FLOOR,
    NOSE_X,
    OAK_END_X,
    OD_PLACES,
    OD_TOL,
    OVERALL_LENGTH,
    PIVOT_BORE_DIA,
    READBACK_SAMPLES,
    SPLINE_FIT_TOLERANCE_MM,
    TABLE_STATIONS,
    UNIT,
    profile_radius,
    profile_slope,
)

_SPLINE_SEGMENT = 3  # swSketchSegments_e.swSketchSPLINE


def _nominal_volume() -> float:
    """Revolved volume of the nominal outline less the hole and the
    counterbore (Simpson's rule)."""
    n = 4000
    h = OVERALL_LENGTH / n
    total = profile_radius(NOSE_X) ** 2 + profile_radius(OAK_END_X) ** 2
    for i in range(1, n):
        total += (4 if i % 2 else 2) * profile_radius(NOSE_X + i * h) ** 2
    grip = math.pi * total * h / 3.0
    bore = math.pi * (PIVOT_BORE_DIA / 2.0) ** 2 * NOSE_TO_FLOOR
    counterbore = math.pi * COUNTERBORE_R**2 * COUNTERBORE_DEPTH
    return grip - bore - counterbore


V_HANDLE = _nominal_volume()

_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)


def _make_driven(dimension: object, label: str) -> None:
    """Turn a dimension made on the still-free sketch into a driven one
    (``build_mg_magnifying_vertical_rod._make_driven``)."""
    dimension = _early_bound(dimension, "IDimension")
    dimension.DrivenState = 1  # swDimensionDrivenState_e.swDimensionDriven
    if int(dimension.DrivenState) != 1:
        raise RuntimeError(f"{label}: dimension did not become driven")


def _join(adapter, first: str, second: str, label: str) -> None:
    """Make two sketch points one: nothing when the sketch DB merged them at
    creation (``add_line_chain``: exact endpoints merge), else a coincident."""
    from solidworks_mcp.adapters.solidworks.sketch import _resolve_entity_ref

    ids = [
        tuple(_early_bound(_resolve_entity_ref(adapter, ref), "ISketchPoint").GetID())
        for ref in (first, second)
    ]
    if ids[0] == ids[1]:
        _telemetry.debug(f"{label}: merged at creation")
        return
    check(label, adapter.add_sketch_constraint(first, second, "coincident"))


def _spline_end(adapter, spline: str, end: str) -> str:
    """Register the spline's first or last sketch point as its own entity:
    ``ISketchSpline`` declares no ``GetStartPoint2``/``GetEndPoint2`` (the
    adapter's ``.start``/``.end`` refs), its ends are the first and last of
    ``GetPoints2``."""
    points = _early_bound(adapter._sketch_entities[spline], "ISketchSpline").GetPoints2()
    if not points:
        raise RuntimeError(f"{spline}: GetPoints2 returned no sketch points")
    point = _early_bound(points[0 if end == "start" else -1], "ISketchPoint")
    return adapter._register_sketch_entity("SplinePoint", point)


def _check_spline_fit(adapter) -> None:
    """Read the rebuilt HandleProfile's spline back against the outline: the
    distance from each outline sample to the native curve, and the radius the
    curve gives at every printed station."""
    part = _early_bound(adapter.currentModel, "IPartDoc")
    feature = _early_bound(part.FeatureByName("HandleProfile"), "IFeature")
    sketch = _early_bound(feature.GetSpecificFeature2(), "ISketch")
    splines = [
        _early_bound(raw, "ISketchSegment")
        for raw in (sketch.GetSketchSegments() or ())
        if int(_early_bound(raw, "ISketchSegment").GetType()) == _SPLINE_SEGMENT
    ]
    if len(splines) != 1:
        raise RuntimeError(f"HandleProfile carries {len(splines)} splines, not one")
    curve = _early_bound(splines[0].GetCurve(), "ICurve")

    def closest(x: float, y: float) -> tuple[float, float]:
        found = curve.GetClosestPointOn(x / 1000.0, y / 1000.0, 0.0)
        return float(found[0]) * 1000.0, float(found[1]) * 1000.0

    worst = max(math.dist((x, y), closest(x, y)) for x, y in READBACK_SAMPLES)
    radial = []
    for station in TABLE_STATIONS:
        x = NOSE_X + station
        r = profile_radius(x)
        xc, yc = closest(x, r)
        radial.append(abs(yc + profile_slope(x) * (x - xc) - r))
    worst_radial = max(radial)
    _telemetry.success(
        f"grip spline read back: {len(READBACK_SAMPLES)} outline samples within "
        f"{worst:.6f} mm, {len(radial)} station radii within {worst_radial:.6f} mm"
    )
    if worst > SPLINE_FIT_TOLERANCE_MM or worst_radial > SPLINE_FIT_TOLERANCE_MM:
        raise RuntimeError(
            f"grip spline strays from the outline: {worst:.6f} mm normal, "
            f"{worst_radial:.6f} mm radial, over {SPLINE_FIT_TOLERANCE_MM} mm"
        )


def _check_driven(adapter, name: str, expected: float) -> None:
    """A driven profile dimension measures the spec's value."""
    _, dimension = _named_dimension(adapter, "HandleProfile", name)
    value = float(dimension.SystemValue) * 1000.0
    if not math.isclose(value, expected, abs_tol=1e-4):
        raise RuntimeError(f"{name}@HandleProfile measures {value} mm, not {expected}")
    _telemetry.success(f"{name}@HandleProfile read back: {value:.5f} mm")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import RevolveParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    set_global(adapter, "PivotBoreDia", f"{PIVOT_BORE_DIA}mm")
    set_global(adapter, "CounterboreDia", f"{COUNTERBORE_DIA}mm")
    set_global(adapter, "NoseToFloor", f"{NOSE_TO_FLOOR}mm")

    bore_r = PIVOT_BORE_DIA / 2.0
    nose_pt = (NOSE_X, NOSE_R)
    end_pt = (OAK_END_X, END_R)

    profile = SketchDims()
    check("create_sketch profile", adapter.create_sketch("Front"))
    # Direct-to-DB: inferencing would snap the shallow curve to auto relations.
    set_sketch_direct_db(adapter, True)
    centerline = check(
        "add_centerline axis", adapter.add_centerline(0.0, 0.0, OAK_END_X, 0.0)
    )
    # End face down to the counterbore, the counterbore wall to its floor, the
    # floor down to the hole, the hole back to the nose face, the nose face up
    # to the grip: the hole and the counterbore are part of the revolve, so
    # their sizes print on the section with the rest.
    end_face, counterbore_wall, counterbore_floor, bore_wall, nose_face = add_line_chain(
        adapter,
        [
            end_pt,
            (OAK_END_X, COUNTERBORE_R),
            (COUNTERBORE_FLOOR_X, COUNTERBORE_R),
            (COUNTERBORE_FLOOR_X, bore_r),
            (NOSE_X, bore_r),
            nose_pt,
        ],
        close=False,
    )
    grip = check(
        "grip spline", adapter.add_spline([{"x": x, "y": y} for x, y in FIT_POINTS])
    )
    set_sketch_direct_db(adapter, False)

    # Made while the sketch is still free, so none over-defines, and turned
    # driven at once: the fixed spline sets the nose, the end and the length.
    overall = dimension_between(
        adapter,
        f"{nose_face}.end",
        f"{end_face}.start",
        "horizontal_distance",
        OVERALL_LENGTH,
        "oak overall from the nose face",
    )
    _make_driven(
        _early_bound(adapter._sketch_entities[overall], "IDisplayDimension").GetDimension2(0),
        "OverallLength",
    )
    profile.record("OverallLength")
    for point, x, radius, name in (
        (f"{nose_face}.end", NOSE_X - 1.0, NOSE_R + 4.0, "NoseDia"),
        (f"{end_face}.start", OAK_END_X + 3.0, END_R + 4.0, "EndDia"),
    ):
        display = add_diametric_linear_dimension(
            adapter, centerline, point, (x, radius), name
        )
        _make_driven(display.GetDimension2(0), name)
        profile.record(name)

    check(
        "axis on the origin",
        adapter.add_sketch_constraint(f"{centerline}.start", "origin", "coincident"),
    )
    check("axis horizontal", adapter.add_sketch_constraint(centerline, None, "horizontal"))
    check(
        "axis ends under the end face",
        adapter.add_sketch_constraint(
            f"{centerline}.end", f"{end_face}.end", "vertical_points"
        ),
    )
    for label, entity, relation in (
        ("end face", end_face, "vertical"),
        ("counterbore wall", counterbore_wall, "horizontal"),
        ("counterbore floor", counterbore_floor, "vertical"),
        ("drilled hole", bore_wall, "horizontal"),
        ("nose face", nose_face, "vertical"),
    ):
        check(f"{label} {relation}", adapter.add_sketch_constraint(entity, None, relation))
    check("grip spline fixed", adapter.add_sketch_constraint(grip, None, "fix"))
    _join(adapter, _spline_end(adapter, grip, "start"), f"{nose_face}.end", "grip on the nose face")
    _join(adapter, _spline_end(adapter, grip, "end"), f"{end_face}.start", "grip on the end face")
    add_diametric_linear_dimension(
        adapter,
        centerline,
        bore_wall,
        ((NOSE_X + COUNTERBORE_FLOOR_X) / 2.0, bore_r + 3.0),
        "PivotBoreDia",
    )
    profile.record("PivotBoreDia", '"PivotBoreDia"')
    add_diametric_linear_dimension(
        adapter,
        centerline,
        counterbore_wall,
        (COUNTERBORE_FLOOR_X + COUNTERBORE_DEPTH / 2.0, COUNTERBORE_R + 4.0),
        "CounterboreDia",
    )
    profile.record("CounterboreDia", '"CounterboreDia"')
    # Nose face to the counterbore floor: the floor prints from the nose face
    # like the stations.
    dimension_between(
        adapter,
        f"{nose_face}.end",
        f"{counterbore_floor}.start",
        "horizontal_distance",
        NOSE_TO_FLOOR,
        "nose face to the counterbore floor",
    )
    profile.record("NoseToFloor", '"NoseToFloor"')
    ensure_fully_defined(adapter, "handle profile")
    check("exit_sketch profile", adapter.exit_sketch())
    name_last_feature(adapter, "HandleProfile")
    drive_jobs = profile.apply(adapter, "HandleProfile")

    check("revolve handle", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Handle")
    volume_check(adapter, "crank handle", V_HANDLE, 0.002 * V_HANDLE)

    # Deferred drive equation after the model + a rebuild exist; it evaluates
    # to the value just built, so the geometry must not move.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven crank handle (equations neutral)", V_HANDLE, 0.002 * V_HANDLE
    )
    _check_spline_fit(adapter)
    for name, expected in (
        ("NoseDia", NOSE_DIA),
        ("EndDia", END_DIA),
        ("OverallLength", OVERALL_LENGTH),
    ):
        _check_driven(adapter, name, expected)

    # Named central axis for assembly mates (M6).
    name_bore_axis(adapter, "Front Plane", 0.0, "Top Plane", 0.0, "handle axis")

    # Model-owned drawing precision (drawing-simplicity-policy.md): the
    # diameters carry their +/-.010; every other size prints the title block's
    # row its places select.
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    for name in sorted(BANDED_DIAMETERS):
        set_dimension_symmetric_tolerance(
            adapter, "HandleProfile", name, OD_TOL, places=OD_PLACES, display_unit=UNIT
        )

    apply_material(adapter, MATERIAL)
    # ch11 pp.20-21 and ch30 plates: ebonized (satin black) wood grip.
    apply_color(adapter, PANEL_BLACK)
    report_mass_properties(adapter)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {"Isometric View Note": ISOMETRIC_VIEW_NOTE},
    )
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

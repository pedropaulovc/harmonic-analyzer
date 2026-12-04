r"""Build the crank handle (book ch. 11, pp. 12-15).

Ebonized oak pear-shaped grip spinning on the MHA-DT-32 shoulder.  Owner
ruling 2026-12-02 (Q40 B, the simplified custom handle): one piece of oak
turned in one chucking, no tenon: a counterbore at the butt for the MHA-DT-32
head, a 3/16 hole through, the nose at Ø.50 bearing on the loose MHA-DT-34
ring.  Per user rulings 2026-09-30 (ch30 eight-views-4, CadQuery concept v4),
five tangent arcs span the grip from the nose OD through a concave flare,
S-curve, Ø21 swell, dome, and end round.

Layout: handle axis along +X with x=0 at the ring's arm face (the oak's nose
at the ring's length).  A single revolve creates the nose face, the drilled
hole, the grip, the counterbore and its R.012 MAX floor corner round.  Driven
reference dimensions capture the four tangency-determined radii and the oak
overall.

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
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _fit_deviations import deviations
from _saved_part_guard import require_saved_drawing_properties

PART_NAME = "dt-crank-handle"
MATERIAL = "Oak"  # see _appearance.apply_material docstring

# Primitive nominals come from the drawing spec (single source of truth shared
# with the manufacturing print).
from dt_crank_handle_spec import (  # noqa: E402
    COUNTERBORE_DEPTH,
    COUNTERBORE_DIA,
    COUNTERBORE_FLOOR_X,
    COUNTERBORE_R,
    CREST_DIA,
    DOME_CENTER,
    DOME_END,
    DOME_R,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    END_ROUND_CENTER,
    END_ROUND_R,
    FLARE_CENTER,
    FLARE_R,
    INFLECTION,
    INSIDE_CORNER_R_BAND,
    INSIDE_CORNER_R_MAX,
    INSIDE_CORNER_R_TOL_TYPE,
    ISOMETRIC_VIEW_NOTE,
    NOSE_DIA,
    NOSE_R,
    NOSE_TO_FLOOR,
    NOSE_X,
    OAK_END_X,
    OVERALL_LENGTH,
    PEAK_R,
    PEAK_X,
    PIVOT_BORE_DIA,
    S_CONCAVE_CENTER,
    S_CONCAVE_R,
    S_CONVEX_CENTER,
    S_CONVEX_R,
    WAIST_R,
    WAIST_X,
    profile_radius,
)


def _spandrel(
    corner: tuple[float, float],
    along: tuple[tuple[float, float], tuple[float, float]],
    radius: float,
) -> tuple[float, float]:
    """Area and centroid height of the material a fillet of ``radius`` adds
    in the corner at ``corner`` between the faces running off it along the
    unit vectors ``along``: the kite between the corner, the two tangent
    points and the centre, less the arc's sector."""
    (ax, ay), (bx, by) = along
    half = math.acos(ax * bx + ay * by) / 2.0
    reach = radius / math.tan(half)
    bisector = math.hypot(ax + bx, ay + by)
    centre_y = corner[1] + radius / math.sin(half) * (ay + by) / bisector
    kite = reach * radius
    kite_y = (
        2.0 * corner[1]
        + (corner[1] + reach * ay)
        + (corner[1] + reach * by)
        + 2.0 * centre_y
    ) / 6.0
    sweep = math.pi - 2.0 * half
    sector = radius**2 * sweep / 2.0
    sector_y = (
        centre_y
        - (4.0 * radius * math.sin(sweep / 2.0) / (3.0 * sweep)) * (ay + by) / bisector
    )
    area = kite - sector
    return area, (kite * kite_y - sector * sector_y) / area


def _nominal_volume() -> float:
    """Revolved volume of the nominal profile, less the hole: the check that
    every arc was swept on the side the spec means (Simpson's rule)."""

    def solid(x0: float, x1: float, radius) -> float:
        n = 2000
        h = (x1 - x0) / n
        total = radius(x0) ** 2 + radius(x1) ** 2
        for i in range(1, n):
            total += (4 if i % 2 else 2) * radius(x0 + i * h) ** 2
        return math.pi * total * h / 3.0

    grip = solid(NOSE_X, OAK_END_X, profile_radius)
    counterbore = math.pi * COUNTERBORE_R**2 * COUNTERBORE_DEPTH
    bore = math.pi * (PIVOT_BORE_DIA / 2.0) ** 2 * (COUNTERBORE_FLOOR_X - NOSE_X)
    # Pappus: add the revolved spandrel of the counterbore's floor round.
    area, centroid_y = _spandrel(
        (COUNTERBORE_FLOOR_X, COUNTERBORE_R),
        ((1.0, 0.0), (0.0, -1.0)),
        INSIDE_CORNER_R_MAX,
    )
    corner = 2.0 * math.pi * area * centroid_y
    return grip - counterbore - bore + corner


V_HANDLE = _nominal_volume()

_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)


def _make_driven(adapter, dimension_id: str, label: str) -> None:
    """Convert a newly created sketch dimension to a driven reference
    (``build_mg_magnifying_vertical_rod._make_driven``)."""
    display = _early_bound(adapter._sketch_entities[dimension_id], "IDisplayDimension")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    dimension.DrivenState = 1  # swDimensionDrivenState_e.swDimensionDriven
    if int(dimension.DrivenState) != 1:
        raise RuntimeError(f"{label}: dimension did not become driven")


# The R.012 MAX floor round as solved: a quarter turn from the wall to the floor.
FLOOR_ROUND_ARC_LENGTH = INSIDE_CORNER_R_MAX * math.pi / 2.0


def _check_floor_arc_sweep(adapter) -> None:
    """Read the rebuilt HandleProfile's inside-corner arc back and require the
    floor round's quarter (not its 270-degree complement)."""
    part = _early_bound(adapter.currentModel, "IPartDoc")
    feature = _early_bound(part.FeatureByName("HandleProfile"), "IFeature")
    sketch = _early_bound(feature.GetSpecificFeature2(), "ISketch")
    lengths = []
    for raw in sketch.GetSketchSegments() or ():
        segment = _early_bound(raw, "ISketchSegment")
        if int(segment.GetType()) != 1:  # swSketchSegments_e.swSketchARC
            continue
        arc = _early_bound(raw, "ISketchArc")
        radius = float(arc.GetRadius()) * 1000.0
        if math.isclose(radius, INSIDE_CORNER_R_MAX, abs_tol=1e-6):
            lengths.append(float(segment.GetLength()) * 1000.0)
    if len(lengths) != 1 or not math.isclose(
        lengths[0], FLOOR_ROUND_ARC_LENGTH, abs_tol=1e-4
    ):
        raise RuntimeError(
            f"HandleProfile R{INSIDE_CORNER_R_MAX:g} arcs are {lengths} long, not the "
            f"floor round's {FLOOR_ROUND_ARC_LENGTH}"
        )
    _telemetry.success(f"floor-round arc sweep read back: {lengths}")


def _inside_corner_max_limit(adapter, dimension_name: str) -> None:
    """An inside corner's radius as a MAX single limit carrying the band's
    deviations (build_pn_pen_rod._shoulder_fillet_max_limit's recipe)."""
    lower, upper = deviations(INSIDE_CORNER_R_BAND)
    _, dimension = _named_dimension(adapter, "HandleProfile", dimension_name)
    label = f"{dimension_name}@HandleProfile"
    value = float(dimension.SystemValue)
    if not math.isclose(value, INSIDE_CORNER_R_MAX / 1000.0, abs_tol=1e-9):
        raise RuntimeError(
            f"{label}: nominal {value * 1000.0:.7f} is not the band's max "
            f"{INSIDE_CORNER_R_MAX}"
        )
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = INSIDE_CORNER_R_TOL_TYPE
    if not tolerance.SetValues(lower / 1000.0, upper / 1000.0):
        raise RuntimeError(f"{label}: SetValues rejected {lower:+g}/{upper:+g} mm")
    if (
        int(tolerance.Type) != INSIDE_CORNER_R_TOL_TYPE
        or not math.isclose(
            float(tolerance.GetMinValue()), lower / 1000.0, abs_tol=1e-12
        )
        or not math.isclose(
            float(tolerance.GetMaxValue()), upper / 1000.0, abs_tol=1e-12
        )
    ):
        raise RuntimeError(f"{label}: MAX-limit tolerance readback changed")
    _telemetry.success(f"{label}: single limit {INSIDE_CORNER_R_MAX:g} MAX")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import RevolveParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (mm suffixes required in this inch document).
    for name, value in (
        ("RingLength", NOSE_X),
        ("NoseDia", NOSE_DIA),
        ("WaistX", WAIST_X),
        ("WaistDia", 2.0 * WAIST_R),
        ("InflectionX", INFLECTION[0]),
        ("PeakX", PEAK_X),
        ("PeakDia", 2.0 * PEAK_R),
        ("CrestDia", CREST_DIA),
        ("EndRoundR", END_ROUND_R),
        ("NoseToFloor", NOSE_TO_FLOOR),
        ("CounterboreDia", COUNTERBORE_DIA),
        ("CounterboreDepth", COUNTERBORE_DEPTH),
        ("PivotBoreDia", PIVOT_BORE_DIA),
        ("InsideCornerR", INSIDE_CORNER_R_MAX),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    bore_r = PIVOT_BORE_DIA / 2.0
    nose_pt = (NOSE_X, NOSE_R)
    waist_pt = (WAIST_X, WAIST_R)
    peak_pt = (PEAK_X, PEAK_R)
    oak_end_pt = (OAK_END_X, COUNTERBORE_R)
    crest_pt = (OAK_END_X, END_ROUND_CENTER[1])
    # The counterbore's floor corner, an arc of INSIDE_CORNER_R_MAX tangent to
    # its wall and its floor.
    corner_r = INSIDE_CORNER_R_MAX
    floor_round_start = (COUNTERBORE_FLOOR_X + corner_r, COUNTERBORE_R)
    floor_round_end = (COUNTERBORE_FLOOR_X, COUNTERBORE_R - corner_r)
    floor_round_center = (COUNTERBORE_FLOOR_X + corner_r, COUNTERBORE_R - corner_r)

    profile = SketchDims()
    check("create_sketch profile", adapter.create_sketch("Front"))
    # Direct-to-DB: inferencing would snap the shallow arcs to auto relations.
    set_sketch_direct_db(adapter, True)
    centerline = check(
        "add_centerline axis",
        adapter.add_centerline(0.0, 0.0, COUNTERBORE_FLOOR_X, 0.0),
    )
    # The nose face, from the drilled hole up to the nose OD.
    (nose_face,) = add_line_chain(adapter, [(NOSE_X, bore_r), nose_pt], close=False)
    # add_arc sweeps CCW from start to end; each is ordered so the sweep is the
    # minor arc on the silhouette side.  Concave arcs (centre above) run left
    # to right under their centre; convex ones (centre below) right to left.
    flare = check("flare arc", adapter.add_arc(*FLARE_CENTER, *nose_pt, *waist_pt))
    s_concave = check(
        "S-curve concave arc",
        adapter.add_arc(*S_CONCAVE_CENTER, *waist_pt, *INFLECTION),
    )
    s_convex = check(
        "S-curve convex arc",
        adapter.add_arc(*S_CONVEX_CENTER, *peak_pt, *INFLECTION),
    )
    dome = check("dome arc", adapter.add_arc(*DOME_CENTER, *DOME_END, *peak_pt))
    end_round = check(
        "end round arc", adapter.add_arc(*END_ROUND_CENTER, *crest_pt, *DOME_END)
    )
    # Crest -> flat oak butt -> counterbore wall -> the floor round ->
    # counterbore floor -> the drilled hole back to the nose face: the hole is
    # part of the revolve, so its diameter prints on the section with the rest.
    oak_end_face, counterbore_wall = add_line_chain(
        adapter, [crest_pt, oak_end_pt, floor_round_start], close=False
    )
    floor_round = check(
        "counterbore floor round arc",
        adapter.add_arc(
            *floor_round_center, *floor_round_start, *floor_round_end
        ),
    )
    counterbore_floor, bore_wall = add_line_chain(
        adapter,
        [floor_round_end, (COUNTERBORE_FLOOR_X, bore_r), (NOSE_X, bore_r)],
        close=False,
    )
    set_sketch_direct_db(adapter, False)

    check(
        "axis on the origin",
        adapter.add_sketch_constraint(f"{centerline}.start", "origin", "coincident"),
    )
    check(
        "axis horizontal",
        adapter.add_sketch_constraint(centerline, None, "horizontal"),
    )
    check(
        "axis ends at the counterbore floor",
        adapter.add_sketch_constraint(
            f"{centerline}.end", f"{counterbore_floor}.end", "vertical_points"
        ),
    )
    for label, entity, relation in (
        ("nose face", nose_face, "vertical"),
        ("oak butt face", oak_end_face, "vertical"),
        ("counterbore wall", counterbore_wall, "horizontal"),
        ("counterbore floor", counterbore_floor, "vertical"),
        ("drilled hole", bore_wall, "horizontal"),
    ):
        check(
            f"{label} {relation}",
            adapter.add_sketch_constraint(entity, None, relation),
        )
    # Horizontal tangents at the waist and the swell: each centre stands on
    # its station.
    for arc, point, label in (
        (flare, f"{flare}.end", "waist"),
        (s_convex, f"{s_convex}.start", "swell"),
    ):
        check(
            f"{label} centre on its station",
            adapter.add_sketch_constraint(f"{arc}.center", point, "vertical_points"),
        )
    # Dimensions in creation order; SketchDims renames them by that order.
    # The tangencies fix these four radii, and the nose-to-floor length and
    # the counterbore depth fix the oak overall: each is made while the sketch
    # is still free (so it never over-defines) and turned driven at once, a
    # reference the drawing parenthesizes.
    for arc, radius, name in (
        (flare, FLARE_R, "FlareR"),
        (s_concave, S_CONCAVE_R, "SConcaveR"),
        (s_convex, S_CONVEX_R, "SConvexR"),
        (dome, DOME_R, "DomeR"),
    ):
        reference = check(
            f"{name} reference radius",
            adapter.add_sketch_dimension(arc, None, "radial", radius),
        )
        _make_driven(adapter, reference, name)
        profile.record(name)
    overall = dimension_between(
        adapter,
        f"{nose_face}.end",
        f"{counterbore_wall}.start",
        "horizontal_distance",
        OVERALL_LENGTH,
        "oak overall from the nose face",
    )
    _make_driven(adapter, overall, "OverallLength")
    profile.record("OverallLength")
    dimension_between(
        adapter,
        f"{nose_face}.start",
        "origin",
        "horizontal_distance",
        NOSE_X,
        "nose face from the arm face",
    )
    profile.record("NoseStart", '"RingLength"')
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
        f"{nose_face}.end",
        (NOSE_X - 1.0, NOSE_R + 4.0),
        "NoseDia",
    )
    profile.record("NoseDia", '"NoseDia"')
    # The stations print from the nose face.
    for point, x, name, knob in (
        (f"{flare}.end", WAIST_X, "WaistStation", '"WaistX"'),
        (f"{s_concave}.end", INFLECTION[0], "InflectionStation", '"InflectionX"'),
        (f"{s_convex}.start", PEAK_X, "PeakStation", '"PeakX"'),
    ):
        dimension_between(
            adapter,
            f"{nose_face}.end",
            point,
            "horizontal_distance",
            x - NOSE_X,
            f"{name} from the nose face",
        )
        profile.record(name, f'{knob} - "RingLength"')
    for point, x, radius, name in (
        (f"{flare}.end", WAIST_X, WAIST_R, "WaistDia"),
        (f"{s_convex}.start", PEAK_X, PEAK_R, "PeakDia"),
        (f"{end_round}.start", OAK_END_X + 3.0, END_ROUND_CENTER[1], "CrestDia"),
    ):
        add_diametric_linear_dimension(
            adapter, centerline, point, (x, radius + 4.0), name
        )
        profile.record(name, f'"{name}"')
    # S-curve inflection diameter: fixed by tangency, created while the sketch
    # is free and set driven as a reference for turning (MHA-DT-08 machinist
    # review of 69eda6e4c).
    inflection_dia = add_diametric_linear_dimension(
        adapter,
        centerline,
        f"{s_concave}.end",
        (INFLECTION[0], INFLECTION[1] + 4.0),
        "InflectionDia",
    )
    inflection_dimension = _early_bound(inflection_dia.GetDimension2(0), "IDimension")
    inflection_dimension.DrivenState = 1  # swDimensionDrivenState_e.swDimensionDriven
    if int(inflection_dimension.DrivenState) != 1:
        raise RuntimeError("InflectionDia: dimension did not become driven")
    if not math.isclose(
        float(inflection_dimension.SystemValue) * 1000.0,
        2.0 * INFLECTION[1],
        abs_tol=1e-4,
    ):
        raise RuntimeError(
            f"InflectionDia: measures {float(inflection_dimension.SystemValue) * 1000.0}"
            f" mm, not the tangent point's Ø{2.0 * INFLECTION[1]}"
        )
    profile.record("InflectionDia")
    check(
        "end round radius",
        adapter.add_sketch_dimension(end_round, None, "radial", END_ROUND_R),
    )
    profile.record("EndRoundR", '"EndRoundR"')
    check(
        "counterbore floor radius",
        adapter.add_sketch_dimension(floor_round, None, "radial", INSIDE_CORNER_R_MAX),
    )
    profile.record("CounterboreFloorRadius", '"InsideCornerR"')
    # Nose face to the counterbore floor below the floor round: the end
    # play's printed length on this part.
    dimension_between(
        adapter,
        f"{nose_face}.end",
        f"{counterbore_floor}.start",
        "horizontal_distance",
        NOSE_TO_FLOOR,
        "nose face to the counterbore floor",
    )
    profile.record("NoseToFloor", '"NoseToFloor"')
    # From the oak butt to the floor, the wall line stopping short of the
    # floor by the round.
    dimension_between(
        adapter,
        f"{counterbore_wall}.start",
        f"{counterbore_floor}.start",
        "horizontal_distance",
        COUNTERBORE_DEPTH,
        "counterbore depth",
    )
    profile.record("CounterboreDepth", '"CounterboreDepth"')
    add_diametric_linear_dimension(
        adapter,
        centerline,
        counterbore_wall,
        (COUNTERBORE_FLOOR_X + COUNTERBORE_DEPTH / 2.0, COUNTERBORE_R + 4.0),
        "CounterboreDia",
    )
    profile.record("CounterboreDia", '"CounterboreDia"')
    for first, second, label in (
        (flare, s_concave, "waist"),
        (s_concave, s_convex, "inflection"),
        (s_convex, dome, "swell"),
        (dome, end_round, "end round"),
        (end_round, oak_end_face, "end round crest"),
        (counterbore_wall, floor_round, "floor round on the counterbore wall"),
        (floor_round, counterbore_floor, "floor round on the counterbore floor"),
    ):
        check(
            f"{label} tangent",
            adapter.add_sketch_constraint(first, second, "tangent"),
        )
    ensure_fully_defined(adapter, "handle profile")
    check("exit_sketch profile", adapter.exit_sketch())
    name_last_feature(adapter, "HandleProfile")
    drive_jobs += profile.apply(adapter, "HandleProfile")

    check(
        "revolve handle",
        adapter.create_revolve(RevolveParameters(angle=360.0)),
    )
    name_last_feature(adapter, "Handle")

    volume_check(adapter, "crank handle", V_HANDLE, 0.002 * V_HANDLE)

    # Deferred drive equations after the model + a rebuild exist, so every
    # target resolves.  Each equation evaluates to the value just built, so
    # the geometry must not move.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven crank handle (equations neutral)", V_HANDLE, 0.002 * V_HANDLE
    )
    _check_floor_arc_sweep(adapter)

    # Named central axis for assembly mates (M6).
    name_bore_axis(adapter, "Front Plane", 0.0, "Top Plane", 0.0, "handle axis")

    # Model-owned drawing precision (drawing-simplicity-policy.md): the floor
    # corner uses its single MAX limit; every other size prints the title
    # block's row its places select.
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    _inside_corner_max_limit(adapter, "CounterboreFloorRadius")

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

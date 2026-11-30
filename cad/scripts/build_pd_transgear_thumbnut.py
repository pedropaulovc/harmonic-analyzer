r"""Reproduction script: transgear thumbnut (MHA-PD-13; ch. 23 pp. 58-59; 1 used).

The custom knurled 1/4-20 UNC-2B brass nut seats on the collar's front pilot.
The T24 chain wheel floats under it; the collar's rear face reacts on F
(``pd_transgear_thumbnut_spec`` and the linked assembly fit procedure).

Layout (part frame, ``pd_transgear_thumbnut_spec``): axis local +Y (``Axis1``),
seat face on the Top Plane (y = 0), rim at y = OVERALL_LENGTH.

* ``HeadProfile``: the knurled head as a plain Front-plane rectangle revolved
  about +Y.  Its driving dimensions are the knurl diameter and, from the
  seat face, the head's rear face and the overall length.
* ``Knurl``: one straight flute cut from a Top-plane seed, circular-patterned
  ``KNURL_TEETH`` times about ``Axis1``. Cut before the neck because circular
  cut patterns fail on stepped revolved bodies (``_features.add_reeded_head_and_thread``).
  Seed puts two crests on the Front Plane so the axial section shows knurl OD.
* ``NeckProfile``: the concave neck, one arc from the seat face's edge in to
  the waist and out to the head's rear face, revolved onto that face (owner
  ruling 2026-11-29 (#3902, operation video 2:07/3:35)).  Its dimensions
  are the seat Ø, the waist Ø (to the arc's innermost point, the end of a
  construction radius drawn level from the arc's centre) and the neck's
  length from the seat face; the
  arc's radius, which those fix, is a driven reference.
* ``ThreadBore``: one Hole Wizard 1/4-20 UNC-2B tapped hole, through all
  from the seat face.
* ``DishProfile``: the dished front face, a cone cut from the rim's Ø down
  to a flat floor, dimensioned by both diameters and the depth from the
  rim's edge to the floor's edge (both edges stand on the finished nut).
* ``Countersinks``: both 90° entry countersinks as one revolved cut, each a
  45° break on the tap-drill edge of a flat face: the seat face at the rear,
  the dish floor at the front.

``RimFace`` (y = OVERALL_LENGTH) and ``DishFloor`` (the dish's flat floor)
are named offset planes for the stud's tip and cut-to-fit stations.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_thumbnut.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    _early_bound,
    add_line_chain,
    anchor_point_to_origin,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_chains import define_polygon_chain
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _holes import wizard_holes
from _visibility import blank_reference_geometry
from _part_properties import part_drawing_unit
from pd_transgear_thumbnut_spec import (
    CSK_DIA,
    CSK_DIA_SUFFIX,
    CSK_DIA_TOL_TYPE,
    CSK_HALF_ANGLE_DEG,
    DISH_DEPTH,
    DISH_DIA,
    DISH_FLOOR_CORNER,
    DISH_FLOOR_DIA,
    DISH_FLOOR_Y,
    DISH_RIM_CORNER,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    HEAD_DIA,
    HEAD_LENGTH,
    HEAD_REAR_Y,
    KNURL_ROOT_DIA,
    KNURL_TEETH,
    NECK_CENTRE,
    NECK_RADIUS,
    NECK_TOP_DIA,
    OVERALL_LENGTH,
    REAR_CSK_BREAK,
    RIM_Y,
    SEAT_DIA,
    TAP_DRILL_DIA,
    TAP_SPEC,
    WAIST_DIA,
)

PART_NAME = "pd-transgear-thumbnut"
MATERIAL = "Brass"  # C36000 free-machining brass (the registry row names it)

HEAD_R = HEAD_DIA / 2.0
ROOT_R = KNURL_ROOT_DIA / 2.0
SEAT_R = SEAT_DIA / 2.0
NECK_TOP_R = NECK_TOP_DIA / 2.0
WAIST_R = WAIST_DIA / 2.0
DRILL_R = TAP_DRILL_DIA / 2.0
CSK_R = CSK_DIA / 2.0
# How far the flute seed's flanks run past the crests, as a multiple of the
# root-to-crest flank, so the cutter closes outside the head.
_FLUTE_FLANK_RUN = 1.6
_FLUTE_HALF_ANGLE = math.pi / KNURL_TEETH


def _countersink_max_limit(adapter, name: str) -> None:
    """The saved model dimension owns the actual cone's single MAX limit,
    never a hole-note override: no native tolerance, " MAX" its suffix."""
    display, dimension = _named_dimension(adapter, "CountersinkProfile", name)
    if abs(float(dimension.SystemValue) * 1000.0 - CSK_DIA) > 1e-6:
        raise RuntimeError(f"{name}: native countersink diameter differs from source")
    tolerance = dimension.Tolerance
    if tolerance is None:
        raise RuntimeError(f"{name}: native countersink tolerance is missing")
    tolerance = _early_bound(tolerance, "IDimensionTolerance")
    tolerance.Type = CSK_DIA_TOL_TYPE
    display = _early_bound(display, "IDisplayDimension")
    display.SetText(2, CSK_DIA_SUFFIX)  # swDimensionTextSuffix
    if (
        int(tolerance.Type) != CSK_DIA_TOL_TYPE
        or str(display.GetText(2) or "") != CSK_DIA_SUFFIX
    ):
        raise RuntimeError(f"{name}: countersink MAX limit did not persist")


def _as_construction(adapter, entity_id: str) -> None:
    """Flag a registered sketch line as construction geometry (the setter is
    on ISketchSegment, not the ISketchLine the registry binds)."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _make_driven(adapter, dimension_id: str, label: str) -> None:
    """Convert a newly created sketch dimension to a driven reference
    (``build_dt_crank_handle._make_driven``)."""
    display = _early_bound(adapter._sketch_entities[dimension_id], "IDisplayDimension")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    dimension.DrivenState = 1  # swDimensionDrivenState_e.swDimensionDriven
    if int(dimension.DrivenState) != 1:
        raise RuntimeError(f"{label}: dimension did not become driven")


def knurl_seed_points() -> list[tuple[float, float]]:
    """Top-plane flute cutter triangle: root plus both flanks extended past the
    crests at angles 0 and 2π/N so the pattern places crests on the Front Plane."""
    root = (
        ROOT_R * math.cos(_FLUTE_HALF_ANGLE),
        ROOT_R * math.sin(_FLUTE_HALF_ANGLE),
    )
    points = [root]
    for crest_angle in (0.0, 2.0 * _FLUTE_HALF_ANGLE):
        crest = (HEAD_R * math.cos(crest_angle), HEAD_R * math.sin(crest_angle))
        points.append(
            (
                root[0] + _FLUTE_FLANK_RUN * (crest[0] - root[0]),
                root[1] + _FLUTE_FLANK_RUN * (crest[1] - root[1]),
            )
        )
    (x1, y1), (x2, y2) = points[1], points[2]
    # The cutter's outer edge must clear the head so the flute is the plain
    # V between two crests.
    if math.hypot((x1 + x2) / 2.0, (y1 + y2) / 2.0) <= HEAD_R:
        raise AssertionError("knurl seed's outer edge cuts into the head")
    return points


def _flute_area() -> float:
    """Head cross-section one flute removes: the V from the root to the two
    crests plus the circular segment between the crests."""
    half = _FLUTE_HALF_ANGLE
    triangle = HEAD_R * math.sin(half) * (HEAD_R * math.cos(half) - ROOT_R)
    segment = HEAD_R**2 / 2.0 * (2.0 * half - math.sin(2.0 * half))
    return triangle + segment


def _dish_volume() -> float:
    """Solid the dish removes once the tap drill is through: the frustum from
    the rim's Ø to the floor's, less the drill inside it."""
    r1, r2, h = DISH_RIM_CORNER[0], DISH_FLOOR_CORNER[0], DISH_DEPTH
    return math.pi * h * ((r1**2 + r1 * r2 + r2**2) / 3.0 - DRILL_R**2)


def _neck_volume() -> float:
    """The neck's solid of revolution, exactly: pi times the integral of
    r(y)^2 from the seat face to the head's rear face, where the concave arc
    r(y) = cx - sqrt(R^2 - (y - cy)^2) about its centre (cx, cy).  With
    t = y - cy and s = sqrt(R^2 - t^2), r^2 = cx^2 + R^2 - t^2 - 2 cx s, and
    the integral of s is (t s + R^2 asin(t / R)) / 2."""
    cx, cy = NECK_CENTRE
    radius = NECK_RADIUS

    def primitive(t: float) -> float:
        s = math.sqrt(radius**2 - t**2)
        return (
            (cx**2 + radius**2) * t
            - t**3 / 3.0
            - cx * (t * s + radius**2 * math.asin(t / radius))
        )

    return math.pi * (primitive(HEAD_REAR_Y - cy) - primitive(-cy))


V_HEAD = math.pi * HEAD_R**2 * HEAD_LENGTH
V_FLUTE = _flute_area() * HEAD_LENGTH
V_KNURLED = V_HEAD - KNURL_TEETH * V_FLUTE
V_NECK = _neck_volume()
V_THREAD = math.pi * DRILL_R**2 * OVERALL_LENGTH
V_DISH = _dish_volume()
V_REAR_CSK = math.pi * REAR_CSK_BREAK**2 * (DRILL_R + REAR_CSK_BREAK / 3.0)
V_FRONT_CSK = V_REAR_CSK  # the same break, on the flat dish floor
V_TOTAL = V_KNURLED + V_NECK - V_THREAD - V_DISH - V_REAR_CSK - V_FRONT_CSK


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CircularPatternParameters,
        CreatePlaneParameters,
        ExtrusionParameters,
        RevolveParameters,
    )

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Global variables (Tools > Equations). Keep the mm suffix because the
    # document is in inches.
    for name, value in (
        ("OverallLength", OVERALL_LENGTH),
        ("HeadDia", HEAD_DIA),
        ("HeadLength", HEAD_LENGTH),
        ("SeatDia", SEAT_DIA),
        ("WaistDia", WAIST_DIA),
        ("DishDia", DISH_DIA),
        ("DishFloorDia", DISH_FLOOR_DIA),
        ("DishDepth", DISH_DEPTH),
        ("CountersinkDia", CSK_DIA),
    ):
        set_global(adapter, name, f"{value}mm")
    set_global(adapter, "CountersinkHalfAngle", f"{CSK_HALF_ANGLE_DEG}deg")

    drive_jobs: list[tuple[str, str]] = []

    # --- Head: a plain cylinder, rear face to rim -------------------------
    # The centerline merges into the two axis corners at creation, so the
    # chain's own relations define it.
    head = SketchDims()
    check("create_sketch head profile", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    head_axis = check(
        "head axis", adapter.add_centerline(0.0, HEAD_REAR_Y, 0.0, RIM_Y)
    )
    head_points = [
        (0.0, HEAD_REAR_Y),
        (HEAD_R, HEAD_REAR_Y),
        (HEAD_R, RIM_Y),
        (0.0, RIM_Y),
    ]
    head_lines = add_line_chain(adapter, head_points)
    set_sketch_direct_db(adapter, False)
    for index, line in enumerate(head_lines):
        relation = "horizontal" if index % 2 == 0 else "vertical"
        check(
            f"head profile {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    check(
        "head profile on the axis",
        adapter.add_sketch_constraint(
            f"{head_lines[0]}.start", "origin", "vertical_points"
        ),
    )
    add_diametric_linear_dimension(
        adapter,
        head_axis,
        head_lines[1],
        (HEAD_R + 4.0, RIM_Y - HEAD_LENGTH / 2.0),
        "HeadDia",
    )
    head.record("HeadDia", '"HeadDia"')
    # The head's rear face from the seat face (the sketch origin), baseline
    # with the overall length: the neck runs between the two faces.
    dimension_between(
        adapter,
        f"{head_lines[1]}.start",
        "origin",
        "vertical_distance",
        HEAD_REAR_Y,
        "head rear face from the seat face",
    )
    head.record("HeadRearY", '"OverallLength" - "HeadLength"')
    # Overall length: the rim's outer corner from the seat face (the sketch
    # origin), the one axial dimension the stud's cut-to-fit rides on.
    dimension_between(
        adapter,
        f"{head_lines[1]}.end",
        "origin",
        "vertical_distance",
        OVERALL_LENGTH,
        "overall length from the seat face",
    )
    head.record("OverallLength", '"OverallLength"')
    ensure_fully_defined(adapter, "head profile")
    check("exit_sketch head profile", adapter.exit_sketch())
    name_last_feature(adapter, "HeadProfile")
    drive_jobs += head.apply(adapter, "HeadProfile")
    check("revolve head", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Head")
    volume_check(adapter, "plain head", V_HEAD, 0.005 * V_HEAD)
    bbox_extent_check(adapter, "head length", "y", HEAD_LENGTH)
    bbox_extent_check(adapter, "head diameter", "x", HEAD_DIA)

    # The mate axis: the first reference axis, so it is Axis1; the knurl
    # patterns about it.
    nut_axis = name_bore_axis(
        adapter, "Front Plane", 0.0, "Right Plane", 0.0, "thumbnut axis"
    )
    if nut_axis != "Axis1":
        raise RuntimeError(f"thumbnut axis came back {nut_axis!r}, not Axis1")

    # --- Straight knurl: one flute, patterned ------------------------------
    seed = knurl_seed_points()
    check("create_sketch knurl flute", adapter.create_sketch("Top"))
    flute_lines = add_line_chain(adapter, seed)
    define_polygon_chain(adapter, flute_lines, seed, label="knurl flute")
    ensure_fully_defined(adapter, "knurl flute seed")
    check("exit_sketch knurl flute", adapter.exit_sketch())
    name_last_feature(adapter, "KnurlFluteProfile")
    # Top-plane cuts run opposite the sketch normal by default; reversed, the
    # seed runs up through the whole head (it starts in air below it).
    check(
        "cut knurl flute",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=OVERALL_LENGTH + 1.0, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "KnurlFlute")
    volume_check(adapter, "knurl flute", V_HEAD - V_FLUTE, 0.02 * V_FLUTE + 0.01)
    check(
        f"knurl pattern ×{KNURL_TEETH}",
        adapter.circular_pattern_feature(
            CircularPatternParameters(
                axis_name=nut_axis,
                features=["KnurlFlute"],
                count=KNURL_TEETH,
                geometry_pattern=True,
            )
        ),
    )
    name_last_feature(adapter, "Knurl")
    volume_check(adapter, "knurled head", V_KNURLED, 0.02 * KNURL_TEETH * V_FLUTE)

    # --- Concave neck, onto the head's rear face ----------------------------
    # Owner ruling 2026-11-29 (#3902, operation video 2:07/3:35): one arc
    # from the seat face's edge (Ø.55) in to the Ø.40 waist and out to the
    # head's rear face (Ø.55 again).  Constraint accounting (8 unknowns: the
    # seat edge's radius, the arc's centre and top end, and the waist
    # radius's two ends): the arc's own equal radii (1), its top end over its
    # seat end (1), the waist radius from the arc's centre (2), level (1) and
    # ending on the arc (1), and the seat Ø, the waist Ø and the neck's length
    # (3).  The waist Ø runs from the axis to a sketch point, the waist
    # radius's end, as the crank handle's waist does: dimensioned to a
    # construction line tangent at the waist, AddSpecificDimension's doubled
    # type came back single (farm run 20261130T103659311Z, "WaistDia: new
    # dimension is not diametric"; both selected lines were construction
    # lines, so either could be read as the axis).  The radius those fix is
    # made while the sketch is still free and turned driven at once: a
    # reference.
    neck = SketchDims()
    check("create_sketch neck profile", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    neck_axis = check(
        "neck axis", adapter.add_centerline(0.0, 0.0, 0.0, HEAD_REAR_Y)
    )
    seat_line = check("seat face", adapter.add_line(0.0, 0.0, SEAT_R, 0.0))
    # add_arc sweeps CCW: from the neck's top end down through the waist,
    # the arc's side toward the axis, to the seat face's edge.
    neck_arc = check(
        "neck arc",
        adapter.add_arc(*NECK_CENTRE, NECK_TOP_R, HEAD_REAR_Y, SEAT_R, 0.0),
    )
    top_line = check(
        "neck top", adapter.add_line(NECK_TOP_R, HEAD_REAR_Y, 0.0, HEAD_REAR_Y)
    )
    close_line = check(
        "neck closure", adapter.add_line(0.0, HEAD_REAR_Y, 0.0, 0.0)
    )
    # Drawn from the centre toward the axis, it ends at the waist.
    waist_radius = check(
        "waist radius", adapter.add_line(*NECK_CENTRE, WAIST_R, NECK_CENTRE[1])
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, waist_radius)
    for label, first, second in (
        ("seat-arc", f"{seat_line}.end", f"{neck_arc}.end"),
        ("arc-top", f"{neck_arc}.start", f"{top_line}.start"),
        ("top-close", f"{top_line}.end", f"{close_line}.start"),
        ("close-seat", f"{close_line}.end", f"{seat_line}.start"),
        ("axis start", f"{neck_axis}.start", f"{seat_line}.start"),
        ("axis end", f"{neck_axis}.end", f"{top_line}.end"),
    ):
        check(label, adapter.add_sketch_constraint(first, second, "coincident"))
    for label, entity, relation in (
        ("seat face", seat_line, "horizontal"),
        ("neck top", top_line, "horizontal"),
        ("neck closure", close_line, "vertical"),
        ("neck axis", neck_axis, "vertical"),
        ("waist radius", waist_radius, "horizontal"),
    ):
        check(label, adapter.add_sketch_constraint(entity, None, relation))
    anchor_point_to_origin(
        adapter, f"{seat_line}.start", 0.0, 0.0, "seat face on the axis"
    )
    for label, first, second, relation in (
        (
            "waist radius from the arc's centre",
            f"{waist_radius}.start",
            f"{neck_arc}.center",
            "coincident",
        ),
        ("waist radius ends on the arc", f"{waist_radius}.end", neck_arc, "coincident"),
        (
            "neck top over the seat edge",
            f"{neck_arc}.start",
            f"{neck_arc}.end",
            "vertical_points",
        ),
    ):
        check(label, adapter.add_sketch_constraint(first, second, relation))
    neck_radius = check(
        "neck radius reference",
        adapter.add_sketch_dimension(neck_arc, None, "radial", NECK_RADIUS),
    )
    _make_driven(adapter, neck_radius, "NeckRadius")
    neck.record("NeckRadius")
    add_diametric_linear_dimension(
        adapter, neck_axis, f"{seat_line}.end", (SEAT_R, -4.0), "SeatDia"
    )
    neck.record("SeatDia", '"SeatDia"')
    add_diametric_linear_dimension(
        adapter, neck_axis, f"{waist_radius}.end", (WAIST_R, -8.0), "WaistDia"
    )
    neck.record("WaistDia", '"WaistDia"')
    dimension_between(
        adapter,
        f"{top_line}.start",
        "origin",
        "vertical_distance",
        HEAD_REAR_Y,
        "neck length from the seat face",
    )
    neck.record("NeckLength", '"OverallLength" - "HeadLength"')
    ensure_fully_defined(adapter, "neck profile")
    check("exit_sketch neck profile", adapter.exit_sketch())
    name_last_feature(adapter, "NeckProfile")
    drive_jobs += neck.apply(adapter, "NeckProfile")
    check("revolve neck", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Neck")
    volume = volume_check(
        adapter, "head and neck", V_KNURLED + V_NECK, 0.005 * (V_KNURLED + V_NECK)
    )
    bbox_extent_check(adapter, "overall length", "y", OVERALL_LENGTH)

    # --- 1/4-20 UNC-2B through, from the seat face -------------------------
    # Drilled while both end faces are still planar, so the removed volume is
    # the plain tap-drill cylinder.
    thread = wizard_holes(
        adapter,
        TAP_SPEC,
        [[0.0, 0.0, 0.0]],
        (0.0, -1.0, 0.0),
        f"thumbnut thread ({TAP_SPEC.size} through)",
        name="ThreadBore",
        expect_dia_mm=TAP_DRILL_DIA,
        placement_dims=[((None, None), (None, None))],
    )
    drive_jobs += thread.placement_drive_jobs
    volume = volume_check(
        adapter, "tapped through", volume - V_THREAD, 0.02 * V_THREAD
    )

    # --- Dished front face ---------------------------------------------------
    # Base on the rim, the cone down to the floor's edge, the floor in to the
    # axis, closed up the axis.  The depth runs between the two corners, the
    # edges the finished nut keeps, not to the axis inside the tap drill.
    dish = SketchDims()
    check("create_sketch dish", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    dish_axis = check(
        "dish axis", adapter.add_centerline(0.0, DISH_FLOOR_Y, 0.0, RIM_Y)
    )
    dish_base = check("dish base", adapter.add_line(0.0, RIM_Y, *DISH_RIM_CORNER))
    dish_cone = check(
        "dish cone", adapter.add_line(*DISH_RIM_CORNER, *DISH_FLOOR_CORNER)
    )
    dish_floor = check(
        "dish floor",
        adapter.add_line(*DISH_FLOOR_CORNER, 0.0, DISH_FLOOR_Y),
    )
    dish_close = check(
        "dish closure", adapter.add_line(0.0, DISH_FLOOR_Y, 0.0, RIM_Y)
    )
    set_sketch_direct_db(adapter, False)
    for label, first, second in (
        ("base-cone", f"{dish_base}.end", f"{dish_cone}.start"),
        ("cone-floor", f"{dish_cone}.end", f"{dish_floor}.start"),
        ("floor-close", f"{dish_floor}.end", f"{dish_close}.start"),
        ("close-base", f"{dish_close}.end", f"{dish_base}.start"),
        ("axis start", f"{dish_axis}.start", f"{dish_floor}.end"),
        ("axis end", f"{dish_axis}.end", f"{dish_base}.start"),
    ):
        check(label, adapter.add_sketch_constraint(first, second, "coincident"))
    for label, entity, relation in (
        ("dish base", dish_base, "horizontal"),
        ("dish floor", dish_floor, "horizontal"),
        ("dish closure", dish_close, "vertical"),
        ("dish axis", dish_axis, "vertical"),
    ):
        check(label, adapter.add_sketch_constraint(entity, None, relation))
    anchor_point_to_origin(
        adapter, f"{dish_base}.start", 0.0, RIM_Y, "dish rim on the axis"
    )
    dish.record("DishRim", '"OverallLength"')
    add_diametric_linear_dimension(
        adapter, dish_axis, f"{dish_base}.end", (DISH_DIA / 4.0, RIM_Y + 3.0), "DishDia"
    )
    dish.record("DishDia", '"DishDia"')
    add_diametric_linear_dimension(
        adapter,
        dish_axis,
        f"{dish_floor}.start",
        (DISH_FLOOR_DIA / 4.0, RIM_Y + 1.5),
        "DishFloorDia",
    )
    dish.record("DishFloorDia", '"DishFloorDia"')
    dimension_between(
        adapter,
        f"{dish_floor}.start",
        f"{dish_base}.end",
        "vertical_distance",
        DISH_DEPTH,
        "dish depth, rim edge to floor edge",
    )
    dish.record("DishDepth", '"DishDepth"')
    ensure_fully_defined(adapter, "dish profile")
    check("exit_sketch dish", adapter.exit_sketch())
    name_last_feature(adapter, "DishProfile")
    drive_jobs += dish.apply(adapter, "DishProfile")
    check(
        "revolve dish",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, "Dish")
    volume = volume_check(adapter, "dished face", volume - V_DISH, 0.01 * V_DISH)

    # --- Both actual entry cones, one shared native diameter/half-angle ----
    apex = CSK_R / math.tan(math.radians(CSK_HALF_ANGLE_DEG))
    profiles = (
        ("rear", [(0.0, apex), (CSK_R, 0.0), (0.0, 0.0)], 0.0,
         "CountersinkDia", "CountersinkHalfAngle"),
        ("front", [(0.0, DISH_FLOOR_Y - apex), (CSK_R, DISH_FLOOR_Y),
                   (0.0, DISH_FLOOR_Y)], DISH_FLOOR_Y,
         "FrontCountersinkDia", "FrontCountersinkHalfAngle"),
    )
    countersink = SketchDims()
    check("create_sketch countersinks", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    csk_axis = check(
        "countersink axis",
        adapter.add_centerline(0.0, 0.0, 0.0, DISH_FLOOR_Y),
    )
    chains = [(profile, add_line_chain(adapter, profile[1])) for profile in profiles]
    set_sketch_direct_db(adapter, False)
    for label, first, second, relation in (
        ("countersink axis vertical", csk_axis, None, "vertical"),
        ("countersink axis seat", f"{csk_axis}.start", "origin", "coincident"),
        ("countersink axis floor", f"{csk_axis}.end", f"{chains[1][1][1]}.end", "coincident"),
    ):
        check(label, adapter.add_sketch_constraint(first, second, relation))
    for (label, _points, seat_y, dia_name, angle_name), lines in chains:
        cone, base, axis = lines
        for i in range(3):
            check(
                f"{label} countersink junction {i}",
                adapter.add_sketch_constraint(
                    f"{lines[i]}.end", f"{lines[(i + 1) % 3]}.start", "coincident"
                ),
            )
        check(f"{label} countersink base", adapter.add_sketch_constraint(base, None, "horizontal"))
        check(f"{label} countersink axis", adapter.add_sketch_constraint(axis, None, "vertical"))
        if seat_y == 0.0:
            check("rear countersink seat", adapter.add_sketch_constraint(f"{base}.end", "origin", "coincident"))
        else:
            anchor_point_to_origin(adapter, f"{base}.end", 0.0, seat_y, f"{label} countersink seat")
            countersink.record(None, '"OverallLength" - "DishDepth"')
        add_diametric_linear_dimension(
            adapter, csk_axis, f"{base}.start",
            text_xy=(CSK_R + 1.0, seat_y), label=f"{label} countersink diameter",
        )
        countersink.record(dia_name, '"CountersinkDia"')
        check(
            f"{label} countersink half-angle",
            adapter.add_sketch_dimension(cone, axis, "angular", CSK_HALF_ANGLE_DEG),
        )
        countersink.record(angle_name, '"CountersinkHalfAngle"')
    ensure_fully_defined(adapter, "countersink profiles")
    check("exit_sketch countersinks", adapter.exit_sketch())
    name_last_feature(adapter, "CountersinkProfile")
    drive_jobs += countersink.apply(adapter, "CountersinkProfile")
    check(
        "revolve countersinks",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, "Countersinks")
    v_csk = V_REAR_CSK + V_FRONT_CSK
    volume_check(adapter, "countersinks", volume - v_csk, 0.03 * v_csk + 0.05)

    # --- Named stations for the stud: the rim and the dish floor ------------
    for plane, offset, drive in (
        ("RimFace", RIM_Y, '"OverallLength"'),
        ("DishFloor", DISH_FLOOR_Y, '"OverallLength" - "DishDepth"'),
    ):
        check(
            f"create_plane {plane}",
            adapter.create_plane(
                CreatePlaneParameters(
                    mode="offset", base_plane="Top Plane", offset=offset
                )
            ),
        )
        name_last_feature(adapter, plane)
        blank_reference_geometry(adapter, ((plane, "PLANE"),))
        plane_offset = name_dimensions(adapter, plane, [f"{plane}Offset"])
        drive_jobs.append((plane_offset[0], drive))

    # Apply deferred equations and verify volume is unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven thumbnut (equations neutral)", V_TOTAL, 0.005 * V_TOTAL
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # Model-owned MAX on both cone diameters; title block governs half-angle
    # and remaining turned sizes.
    for name in ("CountersinkDia", "FrontCountersinkDia"):
        _countersink_max_limit(adapter, name)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_properties(adapter, PART_NAME)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

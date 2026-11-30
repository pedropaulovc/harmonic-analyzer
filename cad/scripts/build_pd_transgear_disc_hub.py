r"""Build MHA-PD-17 transgear disc hub (book ch. 23; qty 1).

Turned brass hub and flange sliding on the pinion sleeve (MHA-PD-10) boss.
Its rear spigot clears the reducer disc (MHA-PD-06) bore and seats on the
sleeve step; the flange rear face clamps the disc with three #0-80 fillister
screws (MHA-SH-VN-59 DiscScrew). A #0-80 cup-point set screw (MHA-PD-VN-73)
in a radial tap through the base step on -Y cups onto the sleeve's D-flat
and drives the hub (``pd_transgear_disc_hub_spec``,
``pd_transgear_disc_hub_geometry``).

Layout:
* Spigot (z = 0..SPIGOT_LENGTH), flange (z = -FLANGE_THICK..0), base step
  (z = -STEP_LENGTH..-FLANGE_THICK) and hub body are one Top-plane revolved
  profile ((u, v) = model (X, -Z)) so the side view shows all turned
  diameters (``drawing-guidelines.md`` rule 11). ``Front Plane`` (z = 0) is
  the flange rear clamping face.
* Reamed through bore on Front plane; three screw holes on the Ø.70
  construction bolt circle.
* ``SetScrewReference`` carries the radial holes' shared station from the
  flange rear face (Front Plane).
* Radial oil hole cut toward +Y from the Top plane at that station, through
  the base step into the bore (R9-60); the set screw's #0-80 tap drill cut
  toward -Y from the Top plane at the same station, through the base step
  into the bore.
* ``Axis1`` (Top Plane x Right Plane) is the gear axis; assembly mates it to
  the sleeve axis and Front Plane to the disc front face.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_disc_hub.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    blank_reference_sketches,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_tolerances import set_dimension_symmetric_tolerance
from pd_transgear_disc_hub_geometry import (
    BOLT_CIRCLE_DIA,
    BOLT_CIRCLE_X_FACTOR,
    BOLT_CIRCLE_Y_FACTOR,
    screw_centres,
)
from pd_transgear_disc_hub_spec import (
    BORE_DIA,
    BORE_MOUTH_CHAMFER,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    FLANGE_DIA,
    FLANGE_THICK,
    HUB_BODY_LENGTH,
    HUB_DIA,
    HUB_FRONT_Z,
    HUB_LENGTH,
    HUB_LENGTH_BAND,
    OIL_HOLE_DIA,
    REFERENCE_SKETCHES,
    SCREW_HOLE_DIA,
    SET_SCREW_STATION,
    SET_SCREW_TAP_DRILL_DIA,
    SET_SCREW_Z,
    SPIGOT_DIA,
    SPIGOT_LENGTH,
    STEP_DIA,
    STEP_LENGTH,
    UNIT,
)

PART_NAME = "pd-transgear-disc-hub"
MATERIAL = "Brass"  # C36000 free-machining brass (the registry row names it)

FLANGE_R = FLANGE_DIA / 2.0
STEP_R = STEP_DIA / 2.0
HUB_R = HUB_DIA / 2.0
BORE_R = BORE_DIA / 2.0
SPIGOT_R = SPIGOT_DIA / 2.0
SCREW_HOLE_R = SCREW_HOLE_DIA / 2.0
OIL_HOLE_R = OIL_HOLE_DIA / 2.0
SET_SCREW_TAP_R = SET_SCREW_TAP_DRILL_DIA / 2.0


def radial_hole_volume(radius: float, inner: float, outer: float) -> float:
    """Volume a radial drill of ``radius`` removes from a tube wall.

    The hole's cross-section, sliced across the tube's circumference at
    offset ``x`` from the hole axis, is a strip of width 2·√(radius² − x²)
    running from the bore (√(inner² − x²)) to the O.D. (√(outer² − x²));
    midpoint quadrature to well under the volume gate's tolerance.
    """
    steps = 2000
    width = 2.0 * radius / steps
    total = 0.0
    for i in range(steps):
        x = -radius + (i + 0.5) * width
        chord = 2.0 * math.sqrt(radius * radius - x * x)
        wall = math.sqrt(outer * outer - x * x) - math.sqrt(inner * inner - x * x)
        total += chord * wall * width
    return total


V_SPIGOT = math.pi * SPIGOT_R**2 * SPIGOT_LENGTH
V_FLANGE = math.pi * FLANGE_R**2 * FLANGE_THICK
V_STEP = math.pi * STEP_R**2 * (STEP_LENGTH - FLANGE_THICK)
V_HUB_BODY = math.pi * HUB_R**2 * HUB_BODY_LENGTH
V_BORE = math.pi * BORE_R**2 * HUB_LENGTH
# Both bore mouths' .006 MIN X 45° chamfers: a 45° ring of leg c on a bore
# of radius r removes pi * c^2 * (r + c / 3).
V_BORE_MOUTHS = 2.0 * math.pi * BORE_MOUTH_CHAMFER**2 * (
    BORE_R + BORE_MOUTH_CHAMFER / 3.0
)
V_SCREW_HOLES = len(screw_centres()) * math.pi * SCREW_HOLE_R**2 * FLANGE_THICK
# Both radial holes run through the base step's wall into the bore.
V_OIL_HOLE = radial_hole_volume(OIL_HOLE_R, BORE_R, STEP_R)
V_SET_SCREW_TAP = radial_hole_volume(SET_SCREW_TAP_R, BORE_R, STEP_R)
V_FINAL = (
    V_SPIGOT
    + V_FLANGE
    + V_STEP
    + V_HUB_BODY
    - V_BORE
    - V_BORE_MOUTHS
    - V_SCREW_HOLES
    - V_OIL_HOLE
    - V_SET_SCREW_TAP
)

# The Top-plane sketch's (u, v) is model (X, -Z): the spigot's end at
# v = -SPIGOT_LENGTH, the base step's front face at v = STEP_LENGTH, the hub
# front face at v = -HUB_FRONT_Z, the radial holes' station at
# v = -SET_SCREW_Z.
_SPIGOT_END_V = -SPIGOT_LENGTH
_HUB_FRONT_V = -HUB_FRONT_Z
_STATION_V = -SET_SCREW_Z


def _z_extreme_mm(adapter, sign: float) -> float:
    """The solid's extreme model Z (mm) toward ``sign`` (+1 / -1).

    ``IBody2::GetExtremePoint`` is exact; the early-bound wrapper returns
    (ok, x, y, z) in metres.
    """
    doc = _early_bound(adapter.currentModel, "IPartDoc")
    bodies = adapter._attempt(lambda: doc.GetBodies2(0, False)) or []
    if len(bodies) != 1:
        raise RuntimeError(f"disc hub: expected one solid body, found {len(bodies)}")
    body = _early_bound(bodies[0], "IBody2")
    res = adapter._attempt(lambda: body.GetExtremePoint(0.0, 0.0, sign), default=None)
    if not res or len(res) < 4:
        raise RuntimeError("disc hub: GetExtremePoint failed")
    return float(res[3]) * 1000.0


def _check_z_span(adapter) -> None:
    """The frame's promise: the flange's rear face on z = 0, the spigot toward
    +Z, the hub toward -Z."""
    front, rear = _z_extreme_mm(adapter, -1.0), _z_extreme_mm(adapter, 1.0)
    if abs(rear - SPIGOT_LENGTH) > 1e-3 or abs(front - HUB_FRONT_Z) > 1e-3:
        raise RuntimeError(
            f"disc hub spans z {front:.4f}..{rear:.4f}, "
            f"not {HUB_FRONT_Z:g}..{SPIGOT_LENGTH:g}"
        )


def _as_construction(adapter, entity_id: str) -> None:
    """Make a registered sketch segment construction-only and prove the flag."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _set_screw_reference(adapter) -> list[tuple[str, str]]:
    """The hidden ``SetScrewReference`` sketch on the Top plane: one
    construction line on the base step's +X O.D. line from the flange's rear
    face (the Front Plane) to the radial holes' axis, whose driving dimension
    is the printed station; returns its deferred drive jobs (the station,
    then the start point's origin anchor)."""
    sketch = REFERENCE_SKETCHES[0]
    start, end = (STEP_R, 0.0), (STEP_R, _STATION_V)
    check(f"create_sketch {sketch}", adapter.create_sketch("Top"))
    # Direct-to-DB: the line runs along the sketch's v axis from the u axis,
    # so creation-time inference would add relations that over-define the
    # sketch.
    set_sketch_direct_db(adapter, True)
    line = check(f"{sketch} line", adapter.add_line(*start, *end))
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, line)
    check(
        f"{sketch} vertical",
        adapter.add_sketch_constraint(line, None, "vertical"),
    )
    dimension_between(
        adapter,
        f"{line}.start",
        f"{line}.end",
        "vertical_distance",
        SET_SCREW_STATION,
        "set-screw station from the flange rear face",
    )
    # On the u axis (the Front Plane): one alignment, one distance.
    anchor_point_to_origin(
        adapter, f"{line}.start", *start, "set-screw station datum at the flange"
    )
    ensure_fully_defined(adapter, f"{sketch} sketch")
    check(f"exit_sketch {sketch}", adapter.exit_sketch())
    name_last_feature(adapter, sketch)
    full = name_dimensions(
        adapter, sketch, ["SetScrewStation", "SetScrewStationAnchor"]
    )
    return list(zip(full, ('"SetScrewStation"', '"StepDia" / 2'), strict=True))


def _radial_hole_profile(
    adapter, feature: str, label: str, radius: float, names: tuple[str, str]
) -> list[tuple[str, str]]:
    """A radial hole's Top-plane profile, ``feature``: a construction line on
    the axis from the Front Plane (the flange's rear face, the sketch origin)
    to the shared station, carrying it, and the hole's circle centred on its
    end.  ``names`` are the station's and the diameter's dimensions; the
    station is driven by the printed ``SetScrewStation``.  Returns the drive
    jobs."""
    dims = SketchDims()
    check(f"create_sketch {label}", adapter.create_sketch("Top"))
    set_sketch_direct_db(adapter, True)
    station = check(
        f"{label} station line", adapter.add_line(0.0, 0.0, 0.0, _STATION_V)
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, station)
    check(
        f"{label} station vertical",
        adapter.add_sketch_constraint(station, None, "vertical"),
    )
    anchor_point_to_origin(
        adapter, f"{station}.start", 0.0, 0.0, f"{label} datum at the flange"
    )
    dimension_between(
        adapter,
        f"{station}.start",
        f"{station}.end",
        "vertical_distance",
        SET_SCREW_STATION,
        f"{label} station from the flange rear face",
    )
    dims.record(names[0], '"SetScrewStation"')
    sketch_mgr = adapter.currentSketchManager
    prev_add_to_db = bool(sketch_mgr.AddToDB)
    sketch_mgr.AddToDB = True
    try:
        circle = check(f"{label} circle", adapter.add_circle(0.0, _STATION_V, radius))
    finally:
        sketch_mgr.AddToDB = prev_add_to_db
    check(
        f"{label} centre on the station",
        adapter.add_sketch_constraint(
            f"{circle}.center", f"{station}.end", "coincident"
        ),
    )
    check(
        f"{label} diameter",
        adapter.add_sketch_dimension(circle, None, "diameter", 2.0 * radius),
    )
    dims.record(names[1], f'"{names[1]}"')
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, feature)
    return dims.apply(adapter, feature)


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters, RevolveParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Global variables (Tools > Equations). Keep the mm suffix because the
    # document is in inches.
    for name, value in (
        ("FlangeDia", FLANGE_DIA),
        ("FlangeThick", FLANGE_THICK),
        ("StepDia", STEP_DIA),
        ("StepLength", STEP_LENGTH),
        ("HubDia", HUB_DIA),
        ("HubLength", HUB_LENGTH),
        ("SpigotDia", SPIGOT_DIA),
        ("SpigotLength", SPIGOT_LENGTH),
        ("BoreDia", BORE_DIA),
        ("SetScrewStation", SET_SCREW_STATION),
        ("SetScrewTapDia", SET_SCREW_TAP_DRILL_DIA),
        ("BoltCircleDia", BOLT_CIRCLE_DIA),
        ("ScrewHoleDia", SCREW_HOLE_DIA),
        ("OilHoleDia", OIL_HOLE_DIA),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Turned profile about the gear axis, Top-plane (u, v) = model (X, -Z):
    # spigot end, spigot O.D., flange rear face (on the Front Plane), flange
    # O.D., flange front face, base step O.D., base step front face, hub
    # O.D., hub front face.  The spigot's, the flange's and the base step's
    # lengths run from the flange's rear face; the overall runs from the
    # spigot's end (R9-68); the hub body's own length is the remainder, never
    # printed.
    profile = SketchDims()
    check("create_sketch hub profile", adapter.create_sketch("Top"))
    set_sketch_direct_db(adapter, True)
    axis = check(
        "hub axis",
        adapter.add_centerline(0.0, _SPIGOT_END_V, 0.0, _HUB_FRONT_V),
    )
    points = [
        (0.0, _SPIGOT_END_V),
        (SPIGOT_R, _SPIGOT_END_V),
        (SPIGOT_R, 0.0),
        (FLANGE_R, 0.0),
        (FLANGE_R, FLANGE_THICK),
        (STEP_R, FLANGE_THICK),
        (STEP_R, STEP_LENGTH),
        (HUB_R, STEP_LENGTH),
        (HUB_R, _HUB_FRONT_V),
        (0.0, _HUB_FRONT_V),
    ]
    lines = add_line_chain(adapter, points)
    set_sketch_direct_db(adapter, False)
    for index, line in enumerate(lines):
        p0 = points[index]
        p1 = points[(index + 1) % len(points)]
        relation = "horizontal" if p0[1] == p1[1] else "vertical"
        check(
            f"hub profile {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    check(
        "hub axis vertical", adapter.add_sketch_constraint(axis, None, "vertical")
    )
    # The axis on u = 0, the flange's rear face on v = 0.
    check(
        "spigot end centre on the axis",
        adapter.add_sketch_constraint(
            f"{lines[0]}.start", "origin", "vertical_points"
        ),
    )
    check(
        "flange rear face on the Front Plane",
        adapter.add_sketch_constraint(
            f"{lines[2]}.start", "origin", "horizontal_points"
        ),
    )
    add_diametric_linear_dimension(
        adapter, axis, lines[1], (SPIGOT_R + 4.0, _SPIGOT_END_V / 2.0), "SpigotDia"
    )
    profile.record("SpigotDia", '"SpigotDia"')
    add_diametric_linear_dimension(
        adapter, axis, lines[3], (FLANGE_R + 4.0, FLANGE_THICK / 2.0), "FlangeDia"
    )
    profile.record("FlangeDia", '"FlangeDia"')
    add_diametric_linear_dimension(
        adapter,
        axis,
        lines[5],
        (STEP_R + 4.0, (FLANGE_THICK + STEP_LENGTH) / 2.0),
        "StepDia",
    )
    profile.record("StepDia", '"StepDia"')
    add_diametric_linear_dimension(
        adapter,
        axis,
        lines[7],
        (HUB_R + 4.0, (STEP_LENGTH + _HUB_FRONT_V) / 2.0),
        "HubDia",
    )
    profile.record("HubDia", '"HubDia"')
    check(
        "spigot length",
        adapter.add_sketch_dimension(lines[1], None, "linear", SPIGOT_LENGTH),
    )
    profile.record("SpigotLength", '"SpigotLength"')
    check(
        "flange thickness",
        adapter.add_sketch_dimension(lines[3], None, "linear", FLANGE_THICK),
    )
    profile.record("FlangeThick", '"FlangeThick"')
    # The base step's front face from the flange's rear face (the flange's
    # outer rear corner and the step's outer front corner, where the
    # drawing's extension lines rise).
    dimension_between(
        adapter,
        f"{lines[3]}.start",
        f"{lines[6]}.start",
        "vertical_distance",
        STEP_LENGTH,
        "base step length from the flange rear face",
    )
    profile.record("StepLength", '"StepLength"')
    # The overall, spigot end to hub front face (outer corners, where the
    # drawing's extension lines rise).
    dimension_between(
        adapter,
        f"{lines[1]}.start",
        f"{lines[8]}.start",
        "vertical_distance",
        HUB_LENGTH,
        "hub overall length",
    )
    profile.record("HubLength", '"HubLength"')
    ensure_fully_defined(adapter, "hub profile")
    check("exit_sketch hub profile", adapter.exit_sketch())
    name_last_feature(adapter, "HubProfile")
    drive_jobs += profile.apply(adapter, "HubProfile")
    check("revolve hub", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "HubBody")
    v_body = V_SPIGOT + V_FLANGE + V_STEP + V_HUB_BODY
    volume_check(
        adapter, "spigot + flange + base step + hub body", v_body, 0.005 * v_body
    )
    bbox_extent_check(adapter, "overall length", "z", HUB_LENGTH)
    bbox_extent_check(adapter, "flange O.D.", "x", FLANGE_DIA)
    _check_z_span(adapter)

    # The reamed bore: one round Front-plane cut, mid-plane, through spigot,
    # flange, step and body at once.
    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        0.0,
        BORE_R,
        "bore",
        dims=bore,
        names=(None, None, "BoreDia"),
        drives=(None, None, '"BoreDia"'),
    )
    ensure_fully_defined(adapter, "bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    name_last_feature(adapter, "BoreProfile")
    drive_jobs += bore.apply(adapter, "BoreProfile")
    check(
        "cut hub bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=2.0 * HUB_LENGTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Bore")
    volume_check(adapter, "hub bore", v_body - V_BORE, 0.01 * V_BORE)
    v_body -= V_BORE

    # Both bore mouths chamfered at the printed minimum (the bore callout's
    # 2X .006 MIN X 45°), each picked on the bore's circular edge in its
    # face, before any cross hole breaks those edges.
    check(
        "chamfer both bore mouths",
        adapter.add_chamfer(
            BORE_MOUTH_CHAMFER,
            [[BORE_R, 0.0, SPIGOT_LENGTH], [BORE_R, 0.0, HUB_FRONT_Z]],
        ),
    )
    name_last_feature(adapter, "BoreMouths")
    volume_check(
        adapter, "hub with chamfered bore mouths", v_body - V_BORE_MOUTHS,
        0.1 * V_BORE_MOUTHS,
    )
    v_body -= V_BORE_MOUTHS

    # Three screw holes through the flange on the shared bolt circle: a
    # construction circle carries the printed diameter; each hole centre is
    # driven from the same global (0 deg on +X, 120 / 240 CCW from +Z).
    holes = SketchDims()
    check("create_sketch screw holes", adapter.create_sketch("Front"))
    bolt_circle = define_circle(
        adapter,
        0.0,
        0.0,
        BOLT_CIRCLE_DIA / 2.0,
        "bolt circle",
        dims=holes,
        names=(None, None, "BoltCircleDia"),
        drives=(None, None, '"BoltCircleDia"'),
    )
    _as_construction(adapter, bolt_circle)
    x_drive = f'"BoltCircleDia" * {BOLT_CIRCLE_X_FACTOR!r}'
    y_drive = f'"BoltCircleDia" * {BOLT_CIRCLE_Y_FACTOR!r}'
    for index, (x, y) in enumerate(screw_centres()):
        define_circle(
            adapter,
            x,
            y,
            SCREW_HOLE_R,
            f"screw hole {index}",
            dims=holes,
            names=(
                f"ScrewHole{index}X",
                f"ScrewHole{index}Y",
                "ScrewHoleDia" if index == 0 else f"ScrewHole{index}Dia",
            ),
            drives=(
                '"BoltCircleDia" / 2' if index == 0 else x_drive,
                y_drive,
                '"ScrewHoleDia"',
            ),
        )
    ensure_fully_defined(adapter, "screw hole sketch")
    check("exit_sketch screw holes", adapter.exit_sketch())
    name_last_feature(adapter, "ScrewHoleProfile")
    drive_jobs += holes.apply(adapter, "ScrewHoleProfile")
    # Blind past the flange into open air: the holes stand outside the base
    # step (HOLE_TO_STEP_WORST).
    check(
        "cut screw holes",
        adapter.create_cut_extrude(ExtrusionParameters(depth=HUB_LENGTH)),
    )
    name_last_feature(adapter, "ScrewHoles")
    volume_check(
        adapter, "screw holes", v_body - V_SCREW_HOLES, 0.02 * V_SCREW_HOLES
    )
    v_body -= V_SCREW_HOLES

    # The radial holes' printed station, on a hidden reference line.
    drive_jobs += _set_screw_reference(adapter)
    blank_reference_sketches(adapter, REFERENCE_SKETCHES)

    # Radial oil hole on +Y, through the base step's wall into the bore, at
    # the set screw's station (R9-60: match-drilled at assembly opposite the
    # set screw).
    drive_jobs += _radial_hole_profile(
        adapter,
        "OilHoleProfile",
        "oil hole",
        OIL_HOLE_R,
        ("OilHoleStation", "OilHoleDia"),
    )
    # Reversed cut from the Top plane runs +Y: the +Y wall only.
    check(
        "cut oil hole",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=STEP_DIA, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "OilHole")
    drive_jobs.append(
        (name_dimensions(adapter, "OilHole", ["OilHoleDepth"])[0], '"StepDia"')
    )
    volume_check(
        adapter, "oil hole", v_body - V_OIL_HOLE, 0.05 * V_OIL_HOLE
    )
    v_body -= V_OIL_HOLE

    # The set screw's #0-80 tap on -Y: its tap drill from the base step's
    # O.D. through into the bore, a plain cut (the drawing's own callout
    # states the thread on the drill's size, build_pd_support_bar's pivot
    # tap).  The oil hole's cut, unreversed, runs -Y: the -Y wall only.
    drive_jobs += _radial_hole_profile(
        adapter,
        "SetScrewTapProfile",
        "set-screw tap drill",
        SET_SCREW_TAP_R,
        ("SetScrewTapStation", "SetScrewTapDia"),
    )
    check(
        "cut set-screw tap drill",
        adapter.create_cut_extrude(ExtrusionParameters(depth=STEP_DIA)),
    )
    name_last_feature(adapter, "SetScrewTap")
    drive_jobs.append(
        (
            name_dimensions(adapter, "SetScrewTap", ["SetScrewTapDepth"])[0],
            '"StepDia"',
        )
    )
    volume_check(adapter, "set-screw tap drill", V_FINAL, 0.05 * V_SET_SCREW_TAP)

    # The mate axis: the first reference axis, so it is Axis1.
    axis = name_bore_axis(
        adapter, "Top Plane", 0.0, "Right Plane", 0.0, "gear axis"
    )
    if axis != "Axis1":
        raise RuntimeError(f"gear axis came back {axis!r}, not Axis1")

    # Apply deferred equations and confirm volume is unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven disc hub (equations neutral)", V_FINAL, 0.05 * V_OIL_HOLE
    )
    _check_z_span(adapter)

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # Explicit band (inches): the overall hub length (disc cluster stack).
    # The bore prints its reamer's size without a band (drawing-guidelines.md
    # rule 4); the spigot is made to fit (REF); the holes take the title
    # block's DRILLED HOLES row; remaining sizes use title-block precision
    # (DRAWING_PRECISION).
    set_dimension_symmetric_tolerance(
        adapter, "HubProfile", "HubLength", HUB_LENGTH_BAND, display_unit=UNIT
    )
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_properties(adapter, PART_NAME)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Build MHA-DT-16 pinion engage lever (book ch. 25).

Grip rod that turns the lift rod (``build_dt_pinion_lift_rod.py``) to swing the
pinion into mesh: a cylindrical hub with a slightly domed south cap (p. 69
``page002_img07``, PR7 review) seats over the lift rod's front end, and a
straight Ø6 rod extends up-and-out (user ruling 2026-09-24; 86 mm length
re-derived from img07). Model uses the upright disengaged rest pose.

Layout: hub axis Z centered at origin (z = -HUB_LEN/2..+HUB_LEN/2), blind Ø6.35
bore from +Z face stopping WALL_T short of -Z face, domed cap (sagitta CAP_SAG)
proud of -Z face. Rod cylinder (ROD_DIA) revolves last about +Y from y = RodY0
to ROD_LEN so no later feature crosses its axis.

Volume check (mm^3): annulus + wall disc + spherical cap + rod cylinder -
rod/hub overlap (Simpson quadrature), then the root's blend
(``dt_pinion_lever_root.root_blend_volume``).

Root (owner ruling 2026-12-02, Q17 b): the rod runs into the hub through a
rolling R.065 fillet trimmed at the rod's crest planes; the front view prints
it as 2X R.065 (.060-.070) from a hidden reference arc in the rod's axis
plane (``dt_pinion_lever_root``).

U36 (MHA-DT-30): through pin hole along local X (3 o'clock to grip) at
mid-engagement, match-drilled at assembly through hub and lift rod.

Dimensions: ``cad/config/dimensions.yaml`` "Chapter 25".

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_pinion_lever.py
"""

from __future__ import annotations

import math
import sys
from typing import Any

from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _extrude import extrude_at_offset
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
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
from _sketch_chains import define_rectilinear_chain
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_prefix import set_dimension_prefix
from _part_pmi import author_part_pmi
from _saved_part_guard import require_saved_drawing_properties
from _document_units import apply_package_model_units
from _part_properties import part_drawing_unit
from dt_pinion_lever_spec import (
    BORE,
    CAP_SAG,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    HUB_LEN,
    HUB_OD,
    ISOMETRIC_VIEW_NOTE,
    PIN_HOLE_DIA,
    PIN_HOLE_Z,
    REFERENCE_SKETCHES,
    ROD_DIA,
    ROD_LEN,
    ROD_Y0,
    SURFACE_FINISHES,
    WALL_T,
)
from dt_pinion_lever_root import (
    ROOT_CORNER_PREFIX,
    ROOT_CORNER_R,
    ROOT_CORNER_SKETCH,
    ROOT_CORNER_XY,
    ROOT_TRIM_END_Z,
    ROOT_TRIM_OUTER_R,
    ROOT_TRIM_Z,
    root_arc,
    root_blend_volume,
)

PART_NAME = "dt-pinion-lever"
MATERIAL = "Plain Carbon Steel"  # bright steel (p.68)
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)

ROD_R = ROD_DIA / 2.0
HUB_R = HUB_OD / 2.0
BORE_R = BORE / 2.0
CAP_R = (HUB_R**2 + CAP_SAG**2) / (2.0 * CAP_SAG)  # 10.70 crown sphere radius

V_ANNULUS = math.pi * (HUB_R**2 - BORE_R**2) * (HUB_LEN - WALL_T)
V_WALL = math.pi * HUB_R**2 * WALL_T
V_CAP = math.pi * CAP_SAG**2 * (3.0 * CAP_R - CAP_SAG) / 3.0  # 151.6
V_ROD = math.pi * ROD_R**2 * (ROD_LEN - ROD_Y0)


def _hub_overlap() -> float:
    """Rod volume already inside the hub OD cylinder: Simpson over
    y in [ROD_Y0, HUB_R] of the disc-segment area |x| <= sqrt(HUB_R^2-y^2)
    on the rod's section disc (the rod's z-extent stays inside the hub)."""
    n = 2000
    y0, y1 = ROD_Y0, HUB_R
    h = (y1 - y0) / n

    def area(y: float) -> float:
        r = ROD_R
        c = math.sqrt(max(HUB_R**2 - y * y, 0.0))
        if c >= r:
            return math.pi * r * r
        return 2.0 * (c * math.sqrt(r * r - c * c) + r * r * math.asin(c / r))

    total = area(y0) + area(y1)
    for i in range(1, n):
        total += (4.0 if i % 2 else 2.0) * area(y0 + i * h)
    return total * h / 3.0


V_TOTAL = V_ANNULUS + V_WALL + V_CAP + V_ROD - _hub_overlap()


def _pin_hole_removed() -> float:
    """Volume the X-axis pin hole takes out of the hub's two walls.

    Each wall is the slab between the bore (r BORE_R) and the OD (r HUB_R),
    cut by a cylinder of radius PIN_HOLE_DIA/2 along X through the axis:
    integrate the hole's chord area over x in (BORE_R, HUB_R] with the
    circular walls' exact x-extents at each height (Simpson).
    """
    r = PIN_HOLE_DIA / 2.0
    n = 2000
    h = 2.0 * r / n

    def slab(y: float) -> float:
        width = 2.0 * math.sqrt(max(r * r - y * y, 0.0))  # chord along z
        outer = math.sqrt(max(HUB_R**2 - y * y, 0.0))
        inner = math.sqrt(max(BORE_R**2 - y * y, 0.0))
        return width * (outer - inner)

    total = slab(-r) + slab(r)
    for i in range(1, n):
        total += (4.0 if i % 2 else 2.0) * slab(-r + i * h)
    return 2.0 * total * h / 3.0


def _add_reference_point(adapter: Any, uv: tuple[float, float], label: str) -> str:
    """One sketch point straight into the sketch DB (no inference snap),
    registered for the adapter's dimension refs."""
    sketch_manager = _early_bound(adapter.currentSketchManager, "ISketchManager")
    previous = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    try:
        point = sketch_manager.CreatePoint(uv[0] / 1000.0, uv[1] / 1000.0, 0.0)
    finally:
        sketch_manager.AddToDB = previous
    if point is None:
        raise RuntimeError(f"cannot create the {label} reference point")
    return adapter._register_sketch_entity("Point", point)


def _station_reference(
    adapter: Any,
    *,
    feature: str,
    name: str,
    u_start: float,
    u_end: float,
    v: float,
    drive: str,
) -> list[tuple[str, str]]:
    """Add a two-point Right-plane sketch (u = -z, v = y) owning one station
    dimension from face B (drawing-simplicity-policy.md). Uses points rather
    than construction lines because section A-A showed construction lines as
    hidden edges across the cut face (ENFORCE r3 #1011, TL-22 precedent)."""
    check(f"create_sketch {feature}", adapter.create_sketch("Right"))
    start = _add_reference_point(adapter, (u_start, v), f"{feature} start")
    end = _add_reference_point(adapter, (u_end, v), f"{feature} end")
    check(
        f"{feature} horizontal",
        adapter.add_sketch_constraint(start, end, "horizontal_points"),
    )
    dimension_between(
        adapter,
        start,
        end,
        "horizontal_distance",
        abs(u_end - u_start),
        feature,
    )
    anchor_point_to_origin(adapter, start, u_start, v, feature)
    ensure_fully_defined(adapter, f"{feature} sketch")
    check(f"exit_sketch {feature}", adapter.exit_sketch())
    name_last_feature(adapter, feature)
    named = name_dimensions(adapter, feature, [name])
    return [(named[0], drive)]


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters, RevolveParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Global variables (Tools > Equations). Keep the mm suffix because the
    # document is in inches. HubLen and WallT drive extrude depths.
    set_global(adapter, "RodDia", f"{ROD_DIA}mm")
    set_global(adapter, "RodLen", f"{ROD_LEN}mm")
    set_global(adapter, "RodY0", f"{ROD_Y0}mm")
    set_global(adapter, "HubOd", f"{HUB_OD}mm")
    set_global(adapter, "HubLen", f"{HUB_LEN}mm")
    set_global(adapter, "Bore", f"{BORE}mm")
    set_global(adapter, "WallT", f"{WALL_T}mm")
    set_global(adapter, "CapSag", f"{CAP_SAG}mm")
    set_global(adapter, "PinHoleDia", f"{PIN_HOLE_DIA}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Bored hub barrel: annulus (OD + bore, both origin-centred) from the
    # blind wall's north face up the +Z length.
    barrel = SketchDims()
    check("create_sketch barrel", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        0.0,
        HUB_R,
        "hub OD",
        dims=barrel,
        names=("HubOdCx", "HubOdCz", "HubOd"),
        drives=(None, None, '"HubOd"'),
    )
    define_circle(
        adapter,
        0.0,
        0.0,
        BORE_R,
        "hub bore",
        dims=barrel,
        names=("HubBoreCx", "HubBoreCz", "HubBore"),
        drives=(None, None, '"Bore"'),
    )
    ensure_fully_defined(adapter, "barrel sketch")
    check("exit_sketch barrel", adapter.exit_sketch())
    name_last_feature(adapter, "BarrelProfile")
    drive_jobs += barrel.apply(adapter, "BarrelProfile")
    extrude_at_offset(adapter, HUB_LEN - WALL_T, -HUB_LEN / 2.0 + WALL_T)
    name_last_feature(adapter, "Barrel")
    drive_jobs += [
        (
            name_dimensions(adapter, "Barrel", ["BoreDepth"])[0],
            '"HubLen" - "WallT"',
        )
    ]
    expected = V_ANNULUS
    volume_check(adapter, "barrel", expected, 0.005 * V_ANNULUS)

    # Blind wall disc at the south end (z -5..-3).
    wall = SketchDims()
    check("create_sketch wall", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        0.0,
        HUB_R,
        "wall",
        dims=wall,
        names=("WallCx", "WallCz", "WallDia"),
        drives=(None, None, '"HubOd"'),
    )
    ensure_fully_defined(adapter, "wall sketch")
    check("exit_sketch wall", adapter.exit_sketch())
    name_last_feature(adapter, "WallProfile")
    drive_jobs += wall.apply(adapter, "WallProfile")
    extrude_at_offset(adapter, WALL_T, -HUB_LEN / 2.0)
    name_last_feature(adapter, "Wall")
    drive_jobs += [(name_dimensions(adapter, "Wall", ["EndWall"])[0], '"WallT"')]
    expected += V_WALL
    volume_check(adapter, "wall", expected, 0.005 * V_WALL)

    # Domed south cap (sagitta CAP_SAG proud of z = -5): Top-plane rim-to-apex
    # minor CCW arc revolved about Z (pivot-shaft front-cap pattern).
    v_base = HUB_LEN / 2.0  # sketch v = -z: the -Z face
    v_apex = HUB_LEN / 2.0 + CAP_SAG
    v_centre = HUB_LEN / 2.0 + CAP_SAG - CAP_R
    cap = SketchDims()
    check("create_sketch cap", adapter.create_sketch("Top"))
    set_sketch_direct_db(adapter, True)
    check("cap centerline", adapter.add_centerline(0.0, v_base, 0.0, v_apex))
    base = check("cap base", adapter.add_line(0.0, v_base, HUB_R, v_base))
    arc = check(
        "cap arc",
        adapter.add_arc(0.0, v_centre, HUB_R, v_base, 0.0, v_apex),
    )
    close = check("cap close", adapter.add_line(0.0, v_apex, 0.0, v_base))
    set_sketch_direct_db(adapter, False)
    check(
        "cap base horizontal",
        adapter.add_sketch_constraint(base, None, "horizontal"),
    )
    check(
        "cap close vertical",
        adapter.add_sketch_constraint(close, None, "vertical"),
    )
    check(
        "cap rim reach",
        adapter.add_sketch_dimension(
            f"{base}.end", "origin", "horizontal_distance", HUB_R
        ),
    )
    cap.record("CapRim", '"HubOd" / 2')
    check(
        "cap sagitta",
        adapter.add_sketch_dimension(
            f"{close}.start", f"{close}.end", "vertical_distance", CAP_SAG
        ),
    )
    cap.record("CapSagDim", '"CapSag"')
    check(
        "cap on axis",
        adapter.add_sketch_constraint(
            f"{base}.start", "origin", "vertical_points"
        ),
    )
    check(
        "cap station",
        adapter.add_sketch_dimension(
            f"{base}.start", "origin", "vertical_distance", v_base
        ),
    )
    cap.record("CapZ", '"HubLen" / 2')
    check(
        "cap radius",
        adapter.add_sketch_dimension(arc, None, "radial", CAP_R),
    )
    cap.record(
        "CapR",
        '("HubOd" / 2 * "HubOd" / 2 + "CapSag" * "CapSag") / (2 * "CapSag")',
    )
    ensure_fully_defined(adapter, "cap sketch")
    check("exit_sketch cap", adapter.exit_sketch())
    name_last_feature(adapter, "CapProfile")
    drive_jobs += cap.apply(adapter, "CapProfile")
    check("revolve cap", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Cap")
    expected += V_CAP
    volume_check(adapter, "cap", expected, 0.03 * V_CAP)

    # Straight grip rod revolved last about +Y so no later feature crosses its
    # axis. Centerline merges into the on-axis corners for the diametric dim.
    rod = SketchDims()
    check("create_sketch rod", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    centerline = check(
        "rod centerline",
        adapter.add_centerline(0.0, ROD_Y0, 0.0, ROD_LEN),
    )
    pts = [
        (0.0, ROD_Y0),
        (ROD_R, ROD_Y0),
        (ROD_R, ROD_LEN),
        (0.0, ROD_LEN),
        (0.0, ROD_Y0),
    ]
    lines = add_line_chain(adapter, pts, close=False)
    set_sketch_direct_db(adapter, False)
    r_base, flank, r_top, axis_edge = lines
    check(
        "rod base horizontal",
        adapter.add_sketch_constraint(r_base, None, "horizontal"),
    )
    check(
        "rod top horizontal",
        adapter.add_sketch_constraint(r_top, None, "horizontal"),
    )
    check(
        "rod axis vertical",
        adapter.add_sketch_constraint(axis_edge, None, "vertical"),
    )
    check(
        "rod flank vertical",
        adapter.add_sketch_constraint(flank, None, "vertical"),
    )
    check(
        "rod base on axis",
        adapter.add_sketch_constraint(
            f"{r_base}.start", "origin", "vertical_points"
        ),
    )
    check(
        "rod base height",
        adapter.add_sketch_dimension(
            f"{r_base}.start", "origin", "vertical_distance", ROD_Y0
        ),
    )
    rod.record("RodBaseY", '"RodY0"')
    add_diametric_linear_dimension(
        adapter,
        centerline,
        flank,
        (8.0, (ROD_Y0 + ROD_LEN) / 2.0),
        "rod diameter",
    )
    rod.record("RodDia", '"RodDia"')
    check(
        "rod length",
        adapter.add_sketch_dimension(
            f"{r_top}.end", "origin", "vertical_distance", ROD_LEN
        ),
    )
    rod.record("RodTipY", '"RodLen"')
    ensure_fully_defined(adapter, "rod sketch")
    check("exit_sketch rod", adapter.exit_sketch())
    name_last_feature(adapter, "RodProfile")
    drive_jobs += rod.apply(adapter, "RodProfile")
    check("revolve rod", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Rod")
    volume_check(adapter, "lever", V_TOTAL, 0.01 * V_ROD)

    # The root, 2X R.065 (dt_pinion_lever_root; owner ruling 2026-12-02,
    # Q17 b): one rolling fillet round the rod-to-hub intersection, picked
    # at the front view's +X corner (the loop propagates round), then a
    # revolve-cut about the hub's axis trims what stands past the planes
    # tangent to the rod's crest and underside: the end mill cuts the root
    # in levels from the crest and sweeps the hub's wall across it above, so
    # the crest corner stays sharp.
    set_global(adapter, "RootCornerR", f"{ROOT_CORNER_R}mm")
    v_fillet = root_blend_volume(ROOT_CORNER_R)
    check(
        "fillet rod root",
        adapter.add_fillet(ROOT_CORNER_R, [[*ROOT_CORNER_XY, 0.0]], propagate=True),
    )
    name_last_feature(adapter, "RootFillet")
    drive_jobs += [
        (name_dimensions(adapter, "RootFillet", ["RootFilletR"])[0], '"RootCornerR"')
    ]
    volume_check(adapter, "root fillet", V_TOTAL + v_fillet, 0.05 * v_fillet)
    # Right plane, u = -z, v = y: one annulus section each side of the rod's
    # axis plane, from the hub's round out, from the trim plane past the
    # hub's end; revolved about the hub's axis (the sketch's u axis).
    check("create_sketch root crest trim", adapter.create_sketch("Right"))
    axis = check(
        "root crest trim axis",
        adapter.add_centerline(0.0, 0.0, ROOT_TRIM_END_Z, 0.0),
    )
    anchor_point_to_origin(adapter, f"{axis}.start", 0.0, 0.0, "root crest trim axis")
    check(
        "root crest trim axis horizontal",
        adapter.add_sketch_constraint(axis, None, "horizontal"),
    )
    dimension_between(
        adapter,
        f"{axis}.start",
        f"{axis}.end",
        "horizontal_distance",
        ROOT_TRIM_END_Z,
        "root crest trim axis",
    )
    for side, label in ((-1.0, "face B side"), (1.0, "crown side")):
        u0, u1 = sorted((side * ROOT_TRIM_Z, side * ROOT_TRIM_END_Z))
        corners = [
            (u0, HUB_OD / 2.0),
            (u1, HUB_OD / 2.0),
            (u1, ROOT_TRIM_OUTER_R),
            (u0, ROOT_TRIM_OUTER_R),
        ]
        define_rectilinear_chain(
            adapter,
            add_line_chain(adapter, corners),
            corners,
            label=f"root crest trim {label}",
        )
    ensure_fully_defined(adapter, "root crest trim sketch")
    check("exit_sketch root crest trim", adapter.exit_sketch())
    name_last_feature(adapter, "RootCrestTrimProfile")
    check(
        "revolve-cut root crest trim",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, "RootCrestTrim")
    v_root = root_blend_volume(ROOT_CORNER_R, ROOT_TRIM_Z)
    volume_check(adapter, "root crest trim", V_TOTAL + v_root, 0.05 * v_root)

    # The printed radius: a reference arc in the rod's axis plane (Front)
    # on the fillet's section at the +X corner, radius first so it takes
    # the name, then its two tangent points anchored.
    centre, on_rod, on_hub = root_arc(ROOT_CORNER_R)
    check("create_sketch root corner reference", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    arc = check(
        "root corner reference arc", adapter.add_arc(*centre, *on_rod, *on_hub)
    )
    set_sketch_direct_db(adapter, False)
    check(
        "root corner reference radius",
        adapter.add_sketch_dimension(arc, None, "radial", ROOT_CORNER_R),
    )
    anchor_point_to_origin(adapter, f"{arc}.start", *on_rod, "root corner on the rod")
    anchor_point_to_origin(adapter, f"{arc}.end", *on_hub, "root corner on the hub")
    ensure_fully_defined(adapter, "root corner reference sketch")
    check("exit_sketch root corner reference", adapter.exit_sketch())
    name_last_feature(adapter, ROOT_CORNER_SKETCH)
    drive_jobs += [
        (
            name_dimensions(adapter, ROOT_CORNER_SKETCH, ["RootCornerR"])[0],
            '"RootCornerR"',
        )
    ]

    # U36 pin hole along X at mid-engagement on Right plane (u = -z), cut
    # mid-plane 2 * HUB_OD deep (ThroughAll + both_directions only cut one side
    # on farm installs lacking swEndCondThroughAllBoth, r7). Clears the +Y grip.
    v_hole = _pin_hole_removed()
    mass = (adapter.get_mass_properties()).data
    before, com_before_z = mass.volume, float(mass.center_of_mass[2])
    pin_hole = SketchDims()
    check("create_sketch pin hole", adapter.create_sketch("Right"))
    define_circle(
        adapter,
        -PIN_HOLE_Z,
        0.0,
        PIN_HOLE_DIA / 2.0,
        "pin hole",
        dims=pin_hole,
        names=("PinHoleZ", "PinHoleY", "PinHoleDia"),
        # PinHoleZ is the station from the hub centre: half the bore
        # depth in from the mouth leaves half the end wall past the centre.
        drives=('"WallT" / 2', None, '"PinHoleDia"'),
    )
    ensure_fully_defined(adapter, "pin hole sketch")
    check("exit_sketch pin hole", adapter.exit_sketch())
    name_last_feature(adapter, "PinHoleProfile")
    drive_jobs += pin_hole.apply(adapter, "PinHoleProfile")
    cut = adapter.create_cut_extrude(
        ExtrusionParameters(depth=2.0 * HUB_OD, both_directions=True)
    )
    if not cut.is_success:
        raise RuntimeError(f"pin hole cut failed: {cut.error}")
    name_last_feature(adapter, "PinHole")
    volume_check(adapter, "pin hole", before - v_hole, 0.05 * v_hole)
    # The volume cannot tell the mouth-side station (z +1) from its mirror
    # about the hub centre (z -1): the barrel exists at both.  Material taken
    # out at z +1 pulls the centre of mass toward -z.
    com_after_z = float((adapter.get_mass_properties()).data.center_of_mass[2])
    if com_after_z >= com_before_z:
        raise RuntimeError(
            f"pin hole landed on the floor side (COM z {com_before_z} -> {com_after_z})"
        )

    # Stations printed from face B (the flat mouth face, z +HUB_LEN/2): the
    # grip axis (z 0) along the hub's top silhouette, the pin hole along its
    # bottom one, the bore floor along the bore's lower wall, and the crown
    # apex along the hub axis (the overall length; the end wall is what it
    # leaves past the bore depth, dt_pinion_lever_spec END_WALL_*).
    drive_jobs += _station_reference(
        adapter,
        feature="GripStationReference",
        name="GripFromB",
        u_start=-HUB_LEN / 2.0,
        u_end=0.0,
        v=HUB_OD / 2.0,
        drive='"HubLen" / 2',
    )
    drive_jobs += _station_reference(
        adapter,
        feature="PinHoleStationReference",
        name="PinHoleFromB",
        u_start=-HUB_LEN / 2.0,
        u_end=-PIN_HOLE_Z,
        v=-HUB_OD / 2.0,
        drive='("HubLen" - "WallT") / 2',
    )
    drive_jobs += _station_reference(
        adapter,
        feature="BoreDepthReference",
        name="BoreDepthFromB",
        u_start=-HUB_LEN / 2.0,
        u_end=-HUB_LEN / 2.0 + HUB_LEN - WALL_T,
        v=-BORE / 2.0,
        drive='"HubLen" - "WallT"',
    )
    drive_jobs += _station_reference(
        adapter,
        feature="OverallLengthReference",
        name="OverallFromB",
        u_start=-HUB_LEN / 2.0,
        u_end=HUB_LEN / 2.0 + CAP_SAG,
        v=0.0,
        drive='"HubLen" + "CapSag"',
    )

    # Named hub-bore axis (Axis1) for clamping coaxial on the lift rod (PR8).
    name_bore_axis(adapter, "Right Plane", 0.0, "Top Plane", 0.0, "hub bore")
    # Pin-hole axis along X at PIN_HOLE_Z for MHA-DT-30 assembly mate.
    name_bore_axis(
        adapter, "Top Plane", 0.0, "Front Plane", PIN_HOLE_Z, "lever pin"
    )

    # Apply deferred equations and verify volume is unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter,
        "driven lever (equations neutral)",
        V_TOTAL + v_root - v_hole,
        0.01 * V_ROD,
    )

    # Manufacturing drawing support: nothing carries a band (the bore is F
    # DRILL, .257, fit audit F23: drawing-guidelines rule 4, form 1); everything rides the
    # title block at the part-authored decimal places.
    set_dimension_prefix(adapter, "CapProfile", "CapR", "SR")
    set_dimension_prefix(adapter, ROOT_CORNER_SKETCH, "RootCornerR", ROOT_CORNER_PREFIX)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    blank_reference_sketches(adapter, (*REFERENCE_SKETCHES, ROOT_CORNER_SKETCH))
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

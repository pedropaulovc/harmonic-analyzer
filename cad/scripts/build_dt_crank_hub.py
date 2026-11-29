r"""Build separate through hub MHA-DT-31.

The local +Y axis runs inboard from the arm's outboard face.  The Ø.76 seat is
flush through the 5/16 arm; the Ø.88 rear barrel supplies the inboard shoulder
and carries the removable MHA-DT-09 hub-to-shaft cross-hole, located from that
shoulder; behind it a Ø.65 relief turned to the rear face lets the #25 chain
plates wrapping the crank T12 pass.  The shoulder's root corner is modelled
at its R.004 MAX, which MHA-DT-06's inboard mouth chamfer clears
(dt_crank_arm_hub_seat_spec).  MHA-DT-VN-59 is an axial
seam groove at local +Z (six o'clock after assembly), match-reamed into arm
and hub to SEAM_DEPTH, deeper than the cut pin.
"""

from __future__ import annotations

import math
import sys

import _telemetry
from _appearance import apply_material
from _bore_axis import name_bore_axis
from _document_units import apply_package_model_units
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import set_dimension_bilateral_tolerance
from _features import lens_area
from _fit_deviations import deviations
from _hole_spec import blind_cut_dia_mm
from _holes import wizard_hole_on_cylinder
from _part_pmi import author_part_pmi
from _visibility import blank_reference_geometry
from _single_limit_tolerance import set_single_limit
from dt_crank_arm_hub_seat_spec import (
    HUB_DRAWING_DIMENSIONS,
    HUB_DRAWING_PRECISION,
    SHOULDER_ROOT_R_BAND,
    SHOULDER_ROOT_R_MAX,
    SHOULDER_ROOT_TOL_TYPE,
)
from dt_crank_hub_geometry import (
    AXIAL_PIN_DIA,
    HUB_LENGTH_BAND,
    AXIAL_PIN_RADIUS_FROM_AXIS,
    SEAM_DEPTH,
    UNIT,
)
from crank_native_acceptance import assert_signed_circle_center
from dt_crank_hub_spec import (
    HUB_BARREL_DIA,
    HUB_BARREL_LENGTH,
    HUB_BORE_DIA,
    HUB_LENGTH,
    HUB_SEAT_DIA,
    HUB_SEAT_LENGTH,
    ISOMETRIC_VIEW_NOTE,
    SERVICE_PIN_HOLE_SPEC,
    SERVICE_PIN_STATION,
    SURFACE_FINISHES,
    RELIEF_DIA,
    RELIEF_LENGTH,
    RELIEF_STATION,
)


PART_NAME = "dt-crank-hub"
MATERIAL = "Plain Carbon Steel"
SEAT_R = HUB_SEAT_DIA / 2.0
BARREL_R = HUB_BARREL_DIA / 2.0
RELIEF_R = RELIEF_DIA / 2.0
BORE_R = HUB_BORE_DIA / 2.0
PIN_R = AXIAL_PIN_DIA / 2.0
# The shoulder root fills the square outside a quarter disk beside the seat:
# area R^2(1 - pi/4), first radial moment about the seat R^3(10 - 3 pi)/12
# (Pappus; build_dt_crank_handle_pivot_screw's under-head round).
V_ROOT = 2.0 * math.pi * (
    SEAT_R * SHOULDER_ROOT_R_MAX**2 * (1.0 - math.pi / 4.0)
    + SHOULDER_ROOT_R_MAX**3 * (10.0 - 3.0 * math.pi) / 12.0
)
V_BODY = math.pi * (
    SEAT_R**2 * HUB_SEAT_LENGTH
    + BARREL_R**2 * HUB_BARREL_LENGTH
    + RELIEF_R**2 * RELIEF_LENGTH
) + V_ROOT
V_BORE = math.pi * BORE_R**2 * HUB_LENGTH
V_SEAM_GROOVE = lens_area(PIN_R, SEAT_R) * SEAM_DEPTH


def _volume(adapter) -> float:
    result = adapter.get_mass_properties()
    return result.data.volume if result.is_success else float("nan")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CreatePlaneParameters,
        ExtrusionParameters,
        RevolveParameters,
    )

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, UNIT, label=PART_NAME)
    for name, value in (
        ("HubLength", HUB_LENGTH),
        ("SeatLength", HUB_SEAT_LENGTH),
        ("SeatDia", HUB_SEAT_DIA),
        ("BarrelDia", HUB_BARREL_DIA),
        ("ReliefLength", RELIEF_LENGTH),
        ("ReliefDia", RELIEF_DIA),
        ("BoreDia", HUB_BORE_DIA),
        ("ServicePinStation", SERVICE_PIN_STATION),
        ("AxialPinDia", AXIAL_PIN_DIA),
        ("ShoulderR", SHOULDER_ROOT_R_MAX),
        ("SeamDepth", SEAM_DEPTH),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Stepped sleeve profile about local +Y: seat, barrel, rear relief.
    profile = SketchDims()
    check("create_sketch hub profile", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    axis = check(
        "hub axis", adapter.add_centerline(0.0, 0.0, 0.0, HUB_LENGTH)
    )
    points = [
        (0.0, 0.0),
        (SEAT_R, 0.0),
        (SEAT_R, HUB_SEAT_LENGTH),
        (BARREL_R, HUB_SEAT_LENGTH),
        (BARREL_R, RELIEF_STATION),
        (RELIEF_R, RELIEF_STATION),
        (RELIEF_R, HUB_LENGTH),
        (0.0, HUB_LENGTH),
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
    check("hub axis vertical", adapter.add_sketch_constraint(axis, None, "vertical"))
    anchor_point_to_origin(
        adapter, f"{lines[0]}.start", 0.0, 0.0, "hub origin"
    )
    add_diametric_linear_dimension(
        adapter, axis, lines[1], (SEAT_R + 4.0, HUB_SEAT_LENGTH / 2.0), "SeatDia"
    )
    profile.record("SeatDia", '"SeatDia"')
    add_diametric_linear_dimension(
        adapter,
        axis,
        lines[3],
        (BARREL_R + 4.0, (HUB_SEAT_LENGTH + RELIEF_STATION) / 2.0),
        "BarrelDia",
    )
    profile.record("BarrelDia", '"BarrelDia"')
    add_diametric_linear_dimension(
        adapter,
        axis,
        lines[5],
        (RELIEF_R + 4.0, (RELIEF_STATION + HUB_LENGTH) / 2.0),
        "ReliefDia",
    )
    profile.record("ReliefDia", '"ReliefDia"')
    check(
        "seat length",
        adapter.add_sketch_dimension(lines[1], None, "linear", HUB_SEAT_LENGTH),
    )
    profile.record("SeatLength", '"SeatLength"')
    # The overall, front face to rear face (outer corners, where the
    # drawing's extension lines rise): the barrel's length is its remainder
    # and is not printed.
    dimension_between(
        adapter,
        f"{lines[1]}.start",
        f"{lines[6]}.start",
        "vertical_distance",
        HUB_LENGTH,
        "hub overall length",
    )
    profile.record("HubLength", '"HubLength"')
    check(
        "relief length",
        adapter.add_sketch_dimension(lines[5], None, "linear", RELIEF_LENGTH),
    )
    profile.record("ReliefLength", '"ReliefLength"')
    ensure_fully_defined(adapter, "hub profile")
    check("exit_sketch hub profile", adapter.exit_sketch())
    name_last_feature(adapter, "HubProfile")
    drive_jobs += profile.apply(adapter, "HubProfile")
    check("revolve hub", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "HubBody")
    # The shoulder's root: the seat's full circle where it meets the barrel's
    # front face, picked at -Z: the side view's top (draw_dt_crank_hub prints
    # the radius there; the seam groove stands at +Z and stops at SEAM_DEPTH,
    # short of the shoulder; the MHA-DT-09 pilot is further in).
    check(
        "fillet shoulder root",
        adapter.add_fillet(
            SHOULDER_ROOT_R_MAX,
            [[0.0, HUB_SEAT_LENGTH, -SEAT_R]],
            propagate=False,
        ),
    )
    name_last_feature(adapter, "ShoulderRoot")
    root_dimension = name_dimensions(adapter, "ShoulderRoot", ["ShoulderR"])
    drive_jobs += [(root_dimension[0], '"ShoulderR"')]
    # An R0.10 root adds a fraction of a mm^3: this checks that the fillet did
    # not eat the seat or the shoulder, not that it moved the number.
    volume_check(adapter, "stepped hub body and root", V_BODY, 0.005 * V_BODY)

    # Reamed through bore on the shaft axis.
    bore = SketchDims()
    check("create_sketch hub bore", adapter.create_sketch("Top"))
    define_circle(
        adapter,
        0.0,
        0.0,
        BORE_R,
        "hub through bore",
        dims=bore,
        names=("BoreCx", "BoreCz", "BoreDia"),
        drives=(None, None, '"BoreDia"'),
    )
    ensure_fully_defined(adapter, "hub bore sketch")
    check("exit_sketch hub bore", adapter.exit_sketch())
    name_last_feature(adapter, "BoreProfile")
    drive_jobs += bore.apply(adapter, "BoreProfile")
    check(
        "cut hub bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=HUB_LENGTH, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "ThroughBore")
    volume_check(adapter, "hub through bore", V_BODY - V_BORE, 0.01 * V_BORE)

    # Axial six-o'clock seam groove: Top sketch coordinates (u,v) map to
    # model (X,-Z), hence v=-radius places the key at local +Z.
    groove = SketchDims()
    check("create_sketch axial seam groove", adapter.create_sketch("Top"))
    define_circle(
        adapter,
        0.0,
        -AXIAL_PIN_RADIUS_FROM_AXIS,
        PIN_R,
        "axial seam groove",
        dims=groove,
        names=("GrooveX", "GrooveZ", "GrooveDia"),
        drives=(None, '"SeatDia" / 2', '"AxialPinDia"'),
    )
    ensure_fully_defined(adapter, "axial seam groove sketch")
    check("exit_sketch axial seam groove", adapter.exit_sketch())
    name_last_feature(adapter, "AxialPinGrooveProfile")
    drive_jobs += groove.apply(adapter, "AxialPinGrooveProfile")
    check(
        "cut axial seam groove",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=SEAM_DEPTH, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "AxialPinGroove")
    # The cut depth follows the SeamDepth global the side view prints through
    # SeamDepthReference (Codjiflo review of 278bcf933).
    groove_depth = name_dimensions(adapter, "AxialPinGroove", ["GrooveDepth"])
    drive_jobs += [(groove_depth[0], '"SeamDepth"')]
    volume_check(
        adapter,
        "hub axial seam groove",
        V_BODY - V_BORE - V_SEAM_GROOVE,
        max(0.5, 0.02 * V_SEAM_GROOVE),
    )
    # Inboard shoulder and the plane locating the MHA-DT-09 match-ream station.
    # The plane offset is not printable through a drawing view (targeted import
    # selects sketches/body features); it is driven from the same global as
    # the printed station dimension on the reference sketch below.
    for plane_name, station in (
        ("ArmShoulder", HUB_SEAT_LENGTH),
        ("ServicePinStationPlane", SERVICE_PIN_STATION),
    ):
        check(
            f"create_plane {plane_name}",
            adapter.create_plane(
                CreatePlaneParameters(mode="offset", base_plane="Top Plane", offset=station)
            ),
        )
        name_last_feature(adapter, plane_name)
        if plane_name == "ServicePinStationPlane":
            dimensions = name_dimensions(adapter, plane_name, ["ServicePinStationPlaneOffset"])
            drive_jobs.append((dimensions[0], '"ServicePinStation"'))

    wizard_hole_on_cylinder(
        adapter,
        SERVICE_PIN_HOLE_SPEC,
        [-BARREL_R, SERVICE_PIN_STATION, 0.0],
        "MHA-DT-09 hub pilot",
        name="ServicePinHole",
        point_planes=("ServicePinStationPlane", "Front Plane"),
    )
    final_volume = _volume(adapter)
    _telemetry.info(
        f"volume after {blind_cut_dia_mm(SERVICE_PIN_HOLE_SPEC):.3f} service pilot: "
        f"{final_volume:.1f} mm^3"
    )
    # Drawing-only station reference on the hub axis, printing the MHA-DT-09
    # station from the faced outboard end (the machinist's baseline; the
    # shoulder ligament is the drawing-guidelines.md rule 17 (walls and webs)
    # stack in dt_crank_hub_geometry).
    # Keeping the construction line under the view centreline avoids extra
    # printed geometry while giving targeted model-item import a real sketch
    # owner.  It sits on the Right plane because the *Right side view prints
    # it; every reference sketch that imports natively sits on the plane of
    # its view.  On the Front plane the sketch was selected but its dimension
    # never arrived (run 20260922T020620997Z-4a7ef16e).  Right (u, v) -> (-Z, Y).
    station = SketchDims()
    check("create_sketch service pin station", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    station_line = check(
        "service pin station reference line",
        adapter.add_line(0.0, 0.0, 0.0, SERVICE_PIN_STATION),
    )
    set_sketch_direct_db(adapter, False)
    segment = _early_bound(adapter._sketch_entities[station_line], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError("service pin station reference did not take construction flag")
    check(
        "service pin station reference vertical",
        adapter.add_sketch_constraint(station_line, None, "vertical"),
    )
    anchor_point_to_origin(
        adapter,
        f"{station_line}.start",
        0.0,
        0.0,
        "service pin station reference at the outboard face",
    )
    dimension_between(
        adapter,
        f"{station_line}.start",
        f"{station_line}.end",
        "vertical_distance",
        SERVICE_PIN_STATION,
        "service pin station from the outboard face",
    )
    station.record("ServicePinStation", '"ServicePinStation"')
    ensure_fully_defined(adapter, "service pin station reference sketch")
    check("exit_sketch service pin station", adapter.exit_sketch())
    name_last_feature(adapter, "ServicePinStationReference")
    drive_jobs += station.apply(adapter, "ServicePinStationReference")
    # Drawing-only seam depth reference on the same Right plane: a
    # construction line along the seam's axis on the seat edge, from the faced
    # outboard end to the groove's floor, so the side view prints the depth
    # natively under the seam's notch (Codjiflo review of 831be7869: the
    # depth was typed into the seam note).  Right (u, v) -> (-Z, Y): the
    # six-o'clock seam at model +Z is u = -AXIAL_PIN_RADIUS_FROM_AXIS.
    seam_depth = SketchDims()
    check("create_sketch seam depth", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    seam_line = check(
        "seam depth reference line",
        adapter.add_line(
            -AXIAL_PIN_RADIUS_FROM_AXIS, 0.0, -AXIAL_PIN_RADIUS_FROM_AXIS, SEAM_DEPTH
        ),
    )
    set_sketch_direct_db(adapter, False)
    segment = _early_bound(adapter._sketch_entities[seam_line], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError("seam depth reference did not take construction flag")
    check(
        "seam depth reference vertical",
        adapter.add_sketch_constraint(seam_line, None, "vertical"),
    )
    anchor_point_to_origin(
        adapter,
        f"{seam_line}.start",
        -AXIAL_PIN_RADIUS_FROM_AXIS,
        0.0,
        "seam depth reference at the outboard face",
    )
    seam_depth.record(None, '"SeatDia" / 2')
    dimension_between(
        adapter,
        f"{seam_line}.start",
        f"{seam_line}.end",
        "vertical_distance",
        SEAM_DEPTH,
        "seam depth from the outboard face",
    )
    seam_depth.record("SeamDepth", '"SeamDepth"')
    ensure_fully_defined(adapter, "seam depth reference sketch")
    check("exit_sketch seam depth", adapter.exit_sketch())
    name_last_feature(adapter, "SeamDepthReference")
    drive_jobs += seam_depth.apply(adapter, "SeamDepthReference")
    # Axis1 is the shaft/hub axis; Axis2 is the axial seam-pin axis.
    name_bore_axis(adapter, "Front Plane", 0.0, "Right Plane", 0.0, "hub axis")
    seam_axis = name_bore_axis(
        adapter,
        "Front Plane",
        AXIAL_PIN_RADIUS_FROM_AXIS,
        "Right Plane",
        0.0,
        "axial seam pin axis",
        drive_a='"SeatDia" / 2',
        drive_jobs=drive_jobs,
    )

    force_rebuild(adapter)
    for dimension, expression in drive_jobs:
        drive_dimension(adapter, dimension, expression)
    force_rebuild(adapter)
    assert_signed_circle_center(
        adapter,
        "AxialPinGrooveProfile",
        label="MHA-DT-31 six-o'clock seam",
        expected_sketch_xy_mm=(0.0, -AXIAL_PIN_RADIUS_FROM_AXIS),
        expected_model_xyz_mm=(0.0, 0.0, AXIAL_PIN_RADIUS_FROM_AXIS),
        axis_name=seam_axis,
        axis_expected_components_mm={0: 0.0, 2: AXIAL_PIN_RADIUS_FROM_AXIS},
    )
    # The shoulder root's single limit R.004 MAX (dt_crank_arm_hub_seat_spec).
    set_single_limit(
        adapter,
        "ShoulderRoot",
        "ShoulderR",
        limit=SHOULDER_ROOT_R_MAX,
        band=SHOULDER_ROOT_R_BAND,
        tol_type=SHOULDER_ROOT_TOL_TYPE,
    )
    # The bore prints the 3/8 drill's Ø.375 under DRILLED HOLES, no native
    # band; MHA-DT-11 is turned to it (fit audit 2026-11-23, MHA-DT-31.bore;
    # D27, delegated ruling 2026-11-25 (Main), precedent: the fit-necessity
    # rule of the owner-approved fit policy (owner ruling 2026-11-24); owner
    # review #2144).
    # The overall places the rear face the removable and the drive-pin tips
    # clear, so it carries its functional limit on the side that closes an
    # air and keeps the .XX band's -.010 on the other (dt_crank_hub_geometry),
    # printed at the nominal's three places.
    set_dimension_bilateral_tolerance(
        adapter,
        "HubProfile",
        "HubLength",
        *deviations(HUB_LENGTH_BAND),
        places=HUB_DRAWING_PRECISION["HubProfile"]["HubLength"],
        display_unit=UNIT,
    )
    volume_check(adapter, "driven crank hub", final_volume, 0.001 * final_volume)
    # Both datum planes stay selectable by name for the drive-train mates.
    blank_reference_geometry(
        adapter, (("ArmShoulder", "PLANE"), ("ServicePinStationPlane", "PLANE"))
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature, dimensions in HUB_DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature, dimensions)
    apply_drawing_precision(adapter, HUB_DRAWING_PRECISION)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    # The reference sketches own printed dimensions but no geometry: hide them
    # so no assembly instance renders them (#880).  The drawing shows them per
    # view through _drawing_hidden_sketches to import those dimensions.
    blank_sketch(adapter, "ServicePinStationReference")
    blank_sketch(adapter, "SeamDepthReference")
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

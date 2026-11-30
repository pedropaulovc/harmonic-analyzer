r"""Build the stepped cone gear shaft (book ch. 12, pp. 16-21).

Carries the 20-gear cone set, rotating in the pivot post journal at the large
end and supported at the tip through T006's pivot, brass bushing, and tip-block
end screw so the whole set pivots out of mesh together (ch. 25; p. 18 "pivot").
Per owner decision C1 keyed (2026-11-09, PR #1992; ``cone_tip_cluster``):
64T and T030..T120 slide onto keyed land 1 (3/8 in with 1/16 key,
``cone_land_key``), T024 bonds onto round land 2 (1/4 in), and T006's spigot
(carrying T018 and T012) bonds into a reamed end socket.

Local z = 0 is the front stub face, ``JOURNAL_PROUD`` south of the post's front
face. The integral journal spans ``CONE_BOSS_LENGTH`` plus ``JOURNAL_PROUD`` at
``JOURNAL_CLEARANCE`` diametral clearance; the 5/8 in thrust collar bears on
the post's north boss face and spaces the 64T south face. The land step sits
``SEAT_STEP_SETBACK`` south of T030's north face.

Dimensions: ``cad/DIMENSIONS.md`` "Chapter 12" (v2 post bore and 42.011 mm
axial body; Appendix C #7 gear-seat stack). Coaxial cylinders are extruded
along +Z with ``merge_result`` so each section's running volume is exact;
keyseat, end-mill runout, socket, and step-root fillet follow. Shaft axis is +Z
like ``build_dt_cone_gear.py``; the drive-train assembly inclines the set
(DIMENSIONS.md ch. 13).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_cone_gear_shaft.py
"""

from __future__ import annotations

import math
import sys
from typing import Any

import _telemetry
import cone_land_key
from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties
from _part_save import save_part_and_images
from _paths import IN
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    dimension_between,
    ensure_fully_defined,
)
from _sketch_circle import define_circle
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import set_dimension_bilateral_tolerance
from _document_units import apply_package_model_units
from _fit_deviations import deviations
from _gear import volume_check
from _part_pmi import author_part_pmi
from _part_properties import part_drawing_unit
from _visibility import blank_reference_geometry
from dt_cone_gear_shaft_spec import (
    COLLAR_DIA,
    COLLAR_END_STATION,
    COLLAR_START_STATION,
    COLLAR_THICKNESS,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    FILLET_RADIUS,
    FILLET_R_BAND,
    FILLET_R_TOL_TYPE,
    SECTION_DIAS,
    SECTION_ENDS,
    SECTION_KNOBS,
    SECTION_ORIGINS,
    SECTIONS,
    SOCKET_DEPTH,
    SOCKET_DIA,
    SURFACE_FINISHES,
    UNIT,
    validate_gear_loading_clearances,
)
from solidworks_mcp.adapters.com_variant import double_array

PART_NAME = "dt-cone-gear-shaft"
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring

# SECTIONS and SECTION_KNOBS live in the shared pure-data spec.  FRONT_STUB
# follows the current cone-line post station; the journal spans the post boss
# and proud length, and each downstream land follows its gear/tip owner.
# Diameters agree with the configured gear bores.

# Length globals and the dimensions each singly owns (verified at build end):
# rule 11 (round 6) splits origins by chucking (SecEnd0 and CollarWidth from
# CollarFace; SecEnd1 and SecEnd2 from CollarEndPlane). SecEnd1 also drives
# the keyseat length without exclusively owning it.
STATION_OWNERS: tuple[tuple[str, float, tuple[str, ...]], ...] = (
    (
        "SecEnd0",
        SECTION_KNOBS[0],
        ("Sec0End@Sec0", "CollarFaceStation@CollarFace"),
    ),
    *(
        (
            f"SecEnd{i}",
            SECTION_KNOBS[i],
            (f"Sec{i}Station@Sec{i}EndPlane", f"Sec{i}End@Sec{i}"),
        )
        for i in range(1, len(SECTIONS))
    ),
    (
        "CollarWidth",
        COLLAR_THICKNESS,
        ("CollarStation@CollarEndPlane", "CollarWidth@Collar"),
    ),
    ("SocketDepth", SOCKET_DEPTH, ("SocketDepth@Socket",)),
)


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    validate_gear_loading_clearances()
    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (mm suffixes required because this document uses inches).
    # Each SecEnd{i} drives both its section extrude depth and offset plane
    # (rule 11, round 6: SecEnd0 and CollarWidth measure from the collar thrust
    # face; SecEnd1 and SecEnd2 measure from the collar tip-side face).
    for i, (dia_in, _end_z) in enumerate(SECTIONS):
        set_global(adapter, f"SecDia{i}", f"{dia_in * IN}mm")
        set_global(adapter, f"SecEnd{i}", f"{SECTION_KNOBS[i]}mm")
    set_global(adapter, "CollarDia", f"{COLLAR_DIA}mm")
    set_global(adapter, "CollarWidth", f"{COLLAR_THICKNESS}mm")
    set_global(adapter, "Sec1KeyseatW", f"{cone_land_key.KEYSEAT_WIDTH_MM}mm")
    set_global(adapter, "Sec1KeyseatS", f"{cone_land_key.KEYSEAT_S_MM}mm")
    set_global(adapter, "Sec1KeyseatEndSet", f"{cone_land_key.KEY_END_SET_MM}mm")
    set_global(adapter, "SocketDia", f"{SOCKET_DIA}mm")
    set_global(adapter, "SocketDepth", f"{SOCKET_DEPTH}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Named thrust-face plane (journal-side origin, owned by SecEnd0). The
    # drive train mates to it by name because a point pick hits the post face.
    check(
        "create_plane CollarFace",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=COLLAR_START_STATION
            )
        ),
    )
    name_last_feature(adapter, "CollarFace")
    face_dim = name_dimensions(adapter, "CollarFace", ["CollarFaceStation"])
    drive_jobs += [(face_dim[0], '"SecEnd0"')]
    # Named tip-side collar plane (gear-land origin, owned by CollarWidth);
    # the drive train seats the 64T on it by name.
    check(
        "create_plane CollarEndPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="CollarFace", offset=COLLAR_THICKNESS
            )
        ),
    )
    name_last_feature(adapter, "CollarEndPlane")
    plane_dim = name_dimensions(adapter, "CollarEndPlane", ["CollarStation"])
    drive_jobs += [(plane_dim[0], '"CollarWidth"')]

    volume = 0.0
    prev_end = 0.0
    for i, (dia_in, end_z) in enumerate(SECTIONS):
        label = f"section d{dia_in:g}in to z={end_z:g}"
        knob = SECTION_KNOBS[i]
        if i == 1:
            # The collar joins the journal before the gear lands start at its
            # tip-side face, so the body stays one solid.
            volume = _add_collar(adapter, drive_jobs, volume)
            prev_end = COLLAR_END_STATION
        # Land 0 sketches on Front; lands 1+ sketch on offset planes at their
        # end stations and extrude back to their origin so each diameter
        # imports onto its own shoulder in the side view while the extrude
        # depth remains the station length.
        if i == 0:
            plane_name = "Front"
        else:
            check(
                f"create_plane end of {label}",
                adapter.create_plane(
                    CreatePlaneParameters(
                        mode="offset", base_plane=SECTION_ORIGINS[i], offset=knob
                    )
                ),
            )
            plane_name = f"Sec{i}EndPlane"
            name_last_feature(adapter, plane_name)
            plane_dim = name_dimensions(adapter, plane_name, [f"Sec{i}Station"])
            drive_jobs += [(plane_dim[0], f'"SecEnd{i}"')]
        # On-axis circle: define_circle records only the diameter dimension.
        sec = SketchDims()
        check(f"create_sketch {label}", adapter.create_sketch(plane_name))
        define_circle(
            adapter,
            0.0,
            0.0,
            dia_in * IN / 2.0,
            label,
            dims=sec,
            names=(f"Sec{i}Cx", f"Sec{i}Cz", f"Sec{i}Dia"),
            drives=(None, None, f'"SecDia{i}"'),
        )
        ensure_fully_defined(adapter, f"{label} sketch")
        check(f"exit_sketch {label}", adapter.exit_sketch())
        name_last_feature(adapter, f"Sec{i}Profile")
        drive_jobs += sec.apply(adapter, f"Sec{i}Profile")
        check(
            f"extrude {label}",
            adapter.create_extrusion(
                ExtrusionParameters(depth=knob, reverse_direction=i > 0)
            ),
        )
        name_last_feature(adapter, f"Sec{i}")
        depth_dim = name_dimensions(adapter, f"Sec{i}", [f"Sec{i}End"])
        drive_jobs += [(depth_dim[0], f'"SecEnd{i}"')]
        volume += math.pi * (dia_in * IN / 2.0) ** 2 * (end_z - prev_end)
        # A land extruded the wrong way lands inside its larger neighbour or
        # off the end of the shaft, so the running volume is the direction
        # check as well as the size check.
        volume_check(adapter, label, volume, 0.005 * volume)
        prev_end = end_z
    blank_reference_geometry(
        adapter, tuple((f"Sec{i}EndPlane", "PLANE") for i in range(1, len(SECTIONS)))
    )

    # Hide the collar mate planes so they do not render in assemblies (#950).
    blank_reference_geometry(adapter, (("CollarFace", "PLANE"), ("CollarEndPlane", "PLANE")))

    # Land 1 keyseat (owner decision 2026-11-09, C1 keyed, PR #1992), cut back
    # from Sec1EndPlane before the step fillet. Gated on the cut's own volume
    # since a reversed cut meets only air (land 2 sits inside the floor).
    removed = _cut_keyseat(adapter, drive_jobs)
    volume -= removed
    volume_check(adapter, "Sec1 keyseat", volume, 0.1 * removed)
    removed = _cut_keyseat_end(adapter, drive_jobs)
    volume -= removed
    # Gated on the <1 mm^3 end volume; a wrong-side plunge removes a full disc.
    volume_check(adapter, "Sec1 keyseat end", volume, 0.25 * removed)
    # Reamed socket for T006's spigot, cut back from Sec2EndPlane.
    removed = _cut_socket(adapter, drive_jobs)
    volume -= removed
    volume_check(adapter, "socket", volume, 0.1 * removed)

    # Fillet only the land-1 to land-2 step root (picked at -X, opposite the
    # keyseat). Both collar roots stay sharp so the post boss and 64T seat
    # flat; their title-block edge breaks clear the tool nose radius.
    check(
        "fillet step root",
        adapter.add_fillet(
            FILLET_RADIUS,
            [[-SECTION_DIAS[2] / 2.0, 0.0, SECTION_ENDS[1]]],
            propagate=False,
        ),
    )
    name_last_feature(adapter, "ShoulderFillets")
    name_dimensions(adapter, "ShoulderFillets", ["ShoulderR"])
    # Guards against the fillet consuming a land (R0.10 adds <1 mm^3).
    volume_check(adapter, "step fillets", volume, 0.005 * volume)

    # Deferred drive equations, then re-check neutrality (each evaluates to the
    # as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven cone-gear shaft (equations neutral)", volume, 0.005 * volume
    )
    _assert_stations_single_owned(adapter)

    # Named bore/central axis for view-independent assembly mate
    # selection (M6 mated-DOF drive train).
    name_bore_axis(adapter, "Top Plane", 0.0, "Right Plane", 0.0, "shaft axis")

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # Model-owned tolerance bands: Sec1KeyseatS carries its band here. Keyseat
    # width prints (.0625) REF (1/16 end mill gauged by key MHA-DT-VN-71, note
    # 1; machinist review r1, 20261124T110807008Z). Turned diameters print as
    # references matched to their mates and the socket prints its reamer size
    # with no band (fit audit 2026-11-23; SECTION_DIA_BANDS stay analysis bands).
    for name, band in (("Sec1KeyseatS", cone_land_key.KEYSEAT_S_BAND),):
        set_dimension_bilateral_tolerance(
            adapter,
            "Sec1KeyseatProfile",
            name,
            *deviations(band),
            places=DRAWING_PRECISION["Sec1KeyseatProfile"][name],
            display_unit=UNIT,
        )
    # Single limit R.004 MAX on step root (swTolMAX prints nominal + MAX while
    # retaining the 0/-R deviations on the native tolerance).
    set_dimension_bilateral_tolerance(
        adapter,
        "ShoulderFillets",
        "ShoulderR",
        *deviations(FILLET_R_BAND),
        places=DRAWING_PRECISION["ShoulderFillets"]["ShoulderR"],
        display_unit=UNIT,
    )
    _shoulder_root_max_limit(adapter)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    # Running journal carries surface roughness; no datums or FCFs (drawing-guidelines.md rule 5).
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(adapter, PART_NAME, {"Manufacturing Notes": DRAWING_NOTES})
    return save_part_and_images(adapter, PART_NAME)


@_telemetry.traced("part.cone_gear_shaft.shoulder_root_max")
def _shoulder_root_max_limit(adapter: Any) -> None:
    """ShoulderR as the single limit "R.004 MAX" (dt_cone_gear_shaft_spec.
    FILLET_R_TOL_TYPE): swTolMAX prints the model value then MAX."""
    _, dimension = _named_dimension(adapter, "ShoulderFillets", "ShoulderR")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = FILLET_R_TOL_TYPE
    if int(tolerance.Type) != FILLET_R_TOL_TYPE:
        raise RuntimeError("ShoulderR@ShoulderFillets: swTolMAX did not persist")


def _add_collar(
    adapter: Any, drive_jobs: list[tuple[str, str]], volume: float
) -> float:
    """Extrude the Ø5/8 thrust collar (#914) from CollarEndPlane back to
    CollarFace and return the running volume. Built before the gear lands so
    nothing overlaps it; CollarWidth drives both the plane and depth."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    label = f"collar d{COLLAR_DIA:g}mm to z={COLLAR_END_STATION:g}"
    collar = SketchDims()
    check(f"create_sketch {label}", adapter.create_sketch("CollarEndPlane"))
    define_circle(
        adapter,
        0.0,
        0.0,
        COLLAR_DIA / 2.0,
        label,
        dims=collar,
        names=("CollarCx", "CollarCz", "CollarDia"),
        drives=(None, None, '"CollarDia"'),
    )
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, "CollarProfile")
    drive_jobs += collar.apply(adapter, "CollarProfile")
    check(
        f"extrude {label}",
        adapter.create_extrusion(
            ExtrusionParameters(depth=COLLAR_THICKNESS, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "Collar")
    width_dim = name_dimensions(adapter, "Collar", ["CollarWidth"])
    drive_jobs += [(width_dim[0], '"CollarWidth"')]
    volume += math.pi / 4.0 * COLLAR_DIA**2 * COLLAR_THICKNESS
    volume_check(adapter, label, volume, 0.005 * volume)
    return volume


def keyseat_area() -> float:
    """Cross-section (mm^2) land 1 loses to its keyseat: the part of the
    rectangle |y| <= W/2, x >= floor inside the land's circle.  Exact: the
    floor lies inside the circle's chord at y = W/2, so the area is the
    circle's strip between y = -W/2 and W/2 beyond x = floor."""
    radius = SECTION_DIAS[1] / 2.0
    half = cone_land_key.KEYSEAT_WIDTH_MM / 2.0
    floor = cone_land_key.KEYSEAT_FLOOR_OFFSET_MM
    if floor > math.sqrt(radius**2 - half**2):
        raise AssertionError("keyseat floor lies outside the land at its edges")
    strip = half * math.sqrt(radius**2 - half**2) + radius**2 * math.asin(half / radius)
    return strip - 2.0 * half * floor


# Land 1 keyseat ends at a 1/16 end-mill semicircle centred KEY_END_SET_MM
# (.05 in) north of CollarEndPlane, keeping clearance from the 64T seat face at
# all printed limits (rule 16; Codjiflo P2 on #2331, 4521933063;
# KEYSEAT_END_COLLAR_CLEARANCE_MIN_MM).
KEYSEAT_LENGTH_EXPRESSION = '"SecEnd1" - "Sec1KeyseatEndSet"'
# Locate the end-mill centre from the collar face for mill stop setup
# (machinist review of 06460fb).
KEYSEAT_COLLAR_FACE_EXPRESSION = '"SecEnd0" + "CollarWidth"'
KEYSEAT_END_SET_EXPRESSION = '"Sec1KeyseatEndSet"'
KEYSEAT_END_STATION = COLLAR_END_STATION + cone_land_key.KEY_END_SET_MM
if cone_land_key.KEY_END_SET_MM <= cone_land_key.KEYSEAT_WIDTH_MM / 2.0:
    raise AssertionError(
        "the keyseat's end radius reaches the collar face in the model"
    )


def keyseat_end_volume(steps: int = 4000) -> float:
    """Volume (mm^3) the end-mill plunge removes beyond the straight cut: the
    half disc of radius W/2 on the collar side of its centre, from the floor
    out to the land's round (midpoint rule over y; the integrand is smooth
    and the floor lies inside the land at the keyseat's edges)."""
    radius = SECTION_DIAS[1] / 2.0
    half = cone_land_key.KEYSEAT_WIDTH_MM / 2.0
    floor = cone_land_key.KEYSEAT_FLOOR_OFFSET_MM
    dy = 2.0 * half / steps
    total = 0.0
    for k in range(steps):
        y = -half + (k + 0.5) * dy
        total += math.sqrt(half**2 - y**2) * (math.sqrt(radius**2 - y**2) - floor) * dy
    return total



def _cut_keyseat(adapter: Any, drive_jobs: list[tuple[str, str]]) -> float:
    """Cut land 1's straight keyseat from Sec1EndPlane and return volume removed.

    The sketch places a rectangle (inner edge = floor of width
    ``Sec1KeyseatWidth``, outer edge 1 mm outside land 1) plus a construction
    line from the far (-X) side to the floor midpoint carrying ANSI B17.1
    ``Sec1KeyseatS``. Cuts back toward the collar by
    ``KEYSEAT_LENGTH_EXPRESSION``; ``_cut_keyseat_end`` closes the end radius.
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    land = 1
    label = "Sec1 keyseat"
    radius = SECTION_DIAS[land] / 2.0
    floor_offset = cone_land_key.KEYSEAT_FLOOR_OFFSET_MM
    half = cone_land_key.KEYSEAT_WIDTH_MM / 2.0
    reach = radius + 1.0
    length = SECTION_ENDS[land] - COLLAR_END_STATION - cone_land_key.KEY_END_SET_MM
    profile = "Sec1KeyseatProfile"
    dims = SketchDims()
    check(f"create_sketch {label}", adapter.create_sketch("Sec1EndPlane"))
    sign = _sketch_x_per_model_x(adapter)
    bottom, outer, top, floor = add_line_chain(
        adapter,
        [
            (sign * floor_offset, -half),
            (sign * reach, -half),
            (sign * reach, half),
            (sign * floor_offset, half),
        ],
    )
    for edge, direction in (
        (bottom, "horizontal"),
        (outer, "vertical"),
        (top, "horizontal"),
        (floor, "vertical"),
    ):
        check(
            f"{label} {direction} {edge}",
            adapter.add_sketch_constraint(edge, None, direction),
        )
    dimension_between(
        adapter,
        f"{bottom}.start",
        f"{bottom}.end",
        "horizontal_distance",
        reach - floor_offset,
        f"{label} reach",
    )
    dims.record("Sec1KeyseatReach")
    dimension_between(
        adapter,
        f"{floor}.start",
        f"{floor}.end",
        "vertical_distance",
        2.0 * half,
        f"{label} width",
    )
    dims.record("Sec1KeyseatWidth", '"Sec1KeyseatW"')
    (across,) = add_line_chain(
        adapter, [(-sign * radius, 0.0), (sign * floor_offset, 0.0)], close=False
    )
    _as_construction(adapter, across)
    check(
        f"{label} S line horizontal",
        adapter.add_sketch_constraint(across, None, "horizontal"),
    )
    anchor_point_to_origin(
        adapter, f"{across}.start", -sign * radius, 0.0, f"{label} far side"
    )
    dims.record("Sec1FarSide", '"SecDia1" / 2')
    check(
        f"{label} S line meets the floor",
        adapter.add_sketch_constraint(f"{across}.end", floor, "midpoint"),
    )
    dimension_between(
        adapter,
        f"{across}.start",
        f"{across}.end",
        "horizontal_distance",
        cone_land_key.KEYSEAT_S_MM,
        f"{label} S",
    )
    dims.record("Sec1KeyseatS", '"Sec1KeyseatS"')
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, profile)
    drive_jobs += dims.apply(adapter, profile)
    check(
        f"cut {label}",
        adapter.create_cut_extrude(ExtrusionParameters(depth=length)),
    )
    name_last_feature(adapter, "Sec1Keyseat")
    length_dim = name_dimensions(adapter, "Sec1Keyseat", ["Sec1KeyseatLength"])
    drive_jobs += [(length_dim[0], KEYSEAT_LENGTH_EXPRESSION)]
    return keyseat_area() * length


def _cut_keyseat_end(adapter: Any, drive_jobs: list[tuple[str, str]]) -> float:
    """Cut the semicircular end-mill runout at the collar end of land 1's
    keyseat and return volume removed.

    Sketches a Ø``Sec1KeyseatW`` circle on an offset plane 1 mm outside land 1
    (+X side) and cuts mid-plane to the keyseat floor so only the collar-side
    half-disc removes material. A construction line on CollarEndPlane locates
    the centre by ``Sec1KeyseatEndSet`` so extension lines attach to the lower
    collar corner in the *Right side view; ``ModelToSketchTransform`` maps
    model coordinates to the sketch axes.
    """
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    label = "Sec1 keyseat end"
    radius = SECTION_DIAS[1] / 2.0
    reach = radius + 1.0
    floor_offset = cone_land_key.KEYSEAT_FLOOR_OFFSET_MM
    half = cone_land_key.KEYSEAT_WIDTH_MM / 2.0
    check(
        "create_plane Sec1KeyseatEndPlane",
        adapter.create_plane(
            CreatePlaneParameters(mode="offset", base_plane="Right Plane", offset=reach)
        ),
    )
    name_last_feature(adapter, "Sec1KeyseatEndPlane")
    profile = "Sec1KeyseatEndProfile"
    dims = SketchDims()
    check(f"create_sketch {label}", adapter.create_sketch("Sec1KeyseatEndPlane"))
    centre = _sketch_xy_mm(adapter, (reach, 0.0, KEYSEAT_END_STATION))
    face = _sketch_xy_mm(adapter, (reach, 0.0, COLLAR_END_STATION))
    corner = _sketch_xy_mm(adapter, (reach, -radius, COLLAR_END_STATION))
    along_x = abs(centre[0]) > abs(centre[1])
    along, across = (0, 1) if along_x else (1, 0)
    for point, station in ((centre, KEYSEAT_END_STATION), (face, COLLAR_END_STATION)):
        if abs(point[across]) > 1e-6 or abs(abs(point[along]) - station) > 1e-6:
            raise RuntimeError(
                f"{label}: station {station} maps to sketch {point}, not onto one axis"
            )
    if (
        abs(corner[along] - face[along]) > 1e-6
        or abs(abs(corner[across]) - radius) > 1e-6
    ):
        raise RuntimeError(f"{label}: the collar corner maps to sketch {corner}")
    along_distance, across_distance = (
        ("horizontal_distance", "vertical_distance")
        if along_x
        else ("vertical_distance", "horizontal_distance")
    )
    (collar_line,) = add_line_chain(adapter, [face, corner], close=False)
    _as_construction(adapter, collar_line)
    check(
        f"{label} collar line square to the axis",
        adapter.add_sketch_constraint(
            collar_line, None, "vertical" if along_x else "horizontal"
        ),
    )
    anchor_point_to_origin(
        adapter, f"{collar_line}.start", face[0], face[1], f"{label} collar face"
    )
    dims.record("Sec1KeyseatCollarFace", KEYSEAT_COLLAR_FACE_EXPRESSION)
    dimension_between(
        adapter,
        f"{collar_line}.start",
        f"{collar_line}.end",
        across_distance,
        radius,
        f"{label} collar rise",
    )
    dims.record("Sec1KeyseatCollarRise", '"SecDia1" / 2')
    sketch_mgr = adapter.currentSketchManager
    prev_add_to_db = bool(sketch_mgr.AddToDB)
    sketch_mgr.AddToDB = True
    try:
        circle = adapter.add_circle(centre[0], centre[1], half)
        check(f"add_circle {label}", circle)
    finally:
        sketch_mgr.AddToDB = prev_add_to_db
    check(
        f"{label} centre on the axis",
        adapter.add_sketch_constraint(
            f"{circle.data}.center",
            "origin",
            "horizontal_points" if along_x else "vertical_points",
        ),
    )
    dimension_between(
        adapter,
        f"{collar_line}.end",
        f"{circle.data}.center",
        along_distance,
        cone_land_key.KEY_END_SET_MM,
        f"{label} set",
    )
    dims.record("Sec1KeyseatEndSet", KEYSEAT_END_SET_EXPRESSION)
    check(
        f"dimension {label} diameter",
        adapter.add_sketch_dimension(circle.data, None, "diameter", 2.0 * half),
    )
    dims.record("Sec1KeyseatEndDia", '"Sec1KeyseatW"')
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, profile)
    drive_jobs += dims.apply(adapter, profile)
    check(
        f"cut {label}",
        adapter.create_cut_extrude(
            ExtrusionParameters(
                depth=2.0 * (reach - floor_offset), both_directions=True
            )
        ),
    )
    name_last_feature(adapter, "Sec1KeyseatEnd")
    blank_reference_geometry(adapter, (("Sec1KeyseatEndPlane", "PLANE"),))
    return keyseat_end_volume()


def _sketch_xy_mm(
    adapter: Any, point_mm: tuple[float, float, float]
) -> tuple[float, float]:
    """The active sketch's (x, y), mm, of a model point given in mm."""
    sketch = _early_bound(adapter.currentModel.SketchManager.ActiveSketch, "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    point = _early_bound(
        utility.CreatePoint(double_array([value / 1000.0 for value in point_mm])),
        "IMathPoint",
    )
    moved = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
    data = [float(value) for value in moved.ArrayData]
    return data[0] * 1000.0, data[1] * 1000.0


def _cut_socket(adapter: Any, drive_jobs: list[tuple[str, str]]) -> float:
    """Cut the reamed socket for T006's spigot from Sec2EndPlane and return
    volume removed."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    label = f"socket d{SOCKET_DIA:g}mm x {SOCKET_DEPTH:g}mm"
    dims = SketchDims()
    check(f"create_sketch {label}", adapter.create_sketch("Sec2EndPlane"))
    define_circle(
        adapter,
        0.0,
        0.0,
        SOCKET_DIA / 2.0,
        label,
        dims=dims,
        names=("SocketCx", "SocketCz", "SocketDia"),
        drives=(None, None, '"SocketDia"'),
    )
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, "SocketProfile")
    drive_jobs += dims.apply(adapter, "SocketProfile")
    check(
        f"cut {label}",
        adapter.create_cut_extrude(ExtrusionParameters(depth=SOCKET_DEPTH)),
    )
    name_last_feature(adapter, "Socket")
    depth_dim = name_dimensions(adapter, "Socket", ["SocketDepth"])
    drive_jobs += [(depth_dim[0], '"SocketDepth"')]
    return math.pi / 4.0 * SOCKET_DIA**2 * SOCKET_DEPTH


def _as_construction(adapter: Any, entity_id: str) -> None:
    """Make a registered sketch line construction-only and prove the flag."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _sketch_x_per_model_x(adapter: Any) -> float:
    """Return +1 or -1 for the active sketch's x direction along model +X
    (via ``ModelToSketchTransform``), used to orient the +X keyseat."""
    sketch = _early_bound(adapter.currentModel.SketchManager.ActiveSketch, "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    mapped = []
    for x in (0.0, 0.001):
        point = _early_bound(
            utility.CreatePoint(double_array([x, 0.0, 0.0])), "IMathPoint"
        )
        if abs(float(point.ArrayData[0]) - x) > 1e-12:
            raise RuntimeError(f"CreatePoint did not echo x={x}: {point.ArrayData}")
        moved = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        mapped.append(tuple(float(value) for value in moved.ArrayData))
    dx = mapped[1][0] - mapped[0][0]
    dy = mapped[1][1] - mapped[0][1]
    if abs(abs(dx) - 0.001) > 1e-9 or abs(dy) > 1e-9:
        raise RuntimeError(f"sketch x is not along model X: {mapped}")
    return math.copysign(1.0, dx)


def _equations_for(adapter: Any, lhs: str) -> list[str]:
    """Every equation whose left-hand side is exactly ``lhs``."""
    from solidworks_mcp.adapters.solidworks.parametrics import (
        _equation_manager,
        _read_member,
    )

    manager = _equation_manager(adapter)
    matches = []
    for index in range(int(_read_member(manager, "GetCount") or 0)):
        text = str(manager.Equation(index) or "")
        if text.partition("=")[0].strip() == lhs:
            matches.append(text)
    return matches


# A linear global keeps 8 document (inch) places: 5e-9 in, 1.3e-7 mm.
_STATION_TOLERANCE_MM = 1e-6


@_telemetry.traced("dim.station_ownership")
def _assert_stations_single_owned(adapter: Any) -> None:
    """Verify after deferred equations and final rebuild that each knob in
    ``STATION_OWNERS`` singly owns its dimensions (Codex #839; #914).

    Checks that each knob has one definition, each owned dimension has one
    equation pointing to that knob, all dimensions for a knob share one
    ``DrivenState`` (equation-owned dims report 1, driven), none became a
    reference dimension, and each matches its as-built value within 8 inch places.
    """
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    problems: list[str] = []
    for global_name, value, names in STATION_OWNERS:
        owner = f'"{global_name}"'
        definitions = _equations_for(adapter, owner)
        _telemetry.info(f"station ownership {global_name} definition {definitions}")
        if len(definitions) != 1:
            problems.append(
                f"{global_name}: expected one definition, found {definitions}"
            )
        states = {}
        for name in names:
            problems += _single_owner_problems(model, adapter, name, owner, value)
            dimension = model.Parameter(name)
            if dimension is not None:
                states[name] = int(_early_bound(dimension, "IDimension").DrivenState)
        if len(set(states.values())) > 1:
            problems.append(f"{global_name}: DrivenState differs {states}")
    if problems:
        raise RuntimeError("station ownership: " + "; ".join(problems))
    _telemetry.success(
        f"{len(STATION_OWNERS)} length knobs singly own their dimensions"
    )


def _single_owner_problems(
    model: Any, adapter: Any, name: str, owner: str, value: float
) -> list[str]:
    """Why ``name`` is not singly owned by ``owner`` at ``value`` (empty if it is)."""
    dimension = model.Parameter(name)
    if dimension is None:
        return [f"{name} not found"]
    dimension = _early_bound(dimension, "IDimension")
    equations = _equations_for(adapter, f'"{name}"')
    evidence = {
        "dimension": name,
        "equations": equations,
        "driven_state": int(dimension.DrivenState),
        "is_reference": bool(dimension.IsReference()),
        "value_mm": 1000.0 * float(dimension.SystemValue),
        "expected_mm": value,
    }
    _telemetry.info(f"station ownership {evidence}")
    problems = []
    if len(equations) != 1:
        problems.append(f"{name}: expected one equation, found {equations}")
    elif equations[0].partition("=")[2].strip() != owner:
        problems.append(f"{name}: owned by {equations[0]!r}, not {owner}")
    if evidence["is_reference"]:
        problems.append(f"{name}: became a reference dimension")
    if abs(evidence["value_mm"] - value) > _STATION_TOLERANCE_MM:
        problems.append(
            f"{name}: reads {evidence['value_mm']:.9f} mm, {owner} is {value}"
        )
    return problems


if __name__ == "__main__":
    sys.exit(run_build(build))

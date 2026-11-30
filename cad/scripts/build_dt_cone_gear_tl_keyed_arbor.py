r"""Build MHA-DT-03-TL-03, the keyed tooth-cutting arbor (shop tooling, #2465).

Every number is ``dt_cone_gear_tl_keyed_arbor_spec``'s. The model follows
MHA-DT-04's recipe (``build_dt_cone_gear_shaft``): each turned diameter is a
circle on the plane at its own end station, extruded back to its origin, so
each diameter's dimension stands on its own step in the side view and each
length is a feature depth. The keyseat and its end-mill closed end are that
builder's cuts on this seat; the two 60° centre holes are one revolve cut
(``build_pd_transgear_thumbnut``'s countersink recipe), and so is the
shoulder's relief groove (``_arbor_shoulder_groove``). The groove's two
roots, the keyseat's floor corners and the seat's end root are fillets at
their printed "R.xxx MAX".

Frame: axis +Z; z = 0 (the Front Plane) is the grip's end face;
``ShoulderPlane`` is the shoulder face the blank bears on; the keyseat is
centred on +X.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_cone_gear_tl_keyed_arbor.py
"""

from __future__ import annotations

import math
import sys
from typing import Any

from _arbor_shoulder_groove import (
    corner_fillet,
    corner_max_limits,
    cut_shoulder_groove,
)
from _appearance import apply_material
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import apply_drawing_precision
from _drawing_tolerances import set_dimension_bilateral_tolerance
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
    anchor_point_to_origin,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _visibility import blank_reference_geometry
import dt_cone_gear_tl_keyed_arbor_spec as spec
from solidworks_mcp.adapters.com_variant import double_array

PART_NAME = "dt-cone-gear-tl-keyed-arbor"
if PART_NAME != spec.PART_NAME:
    raise AssertionError("the builder's PART_NAME and its spec disagree")
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring
UNIT = spec.UNIT


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    # Global variables (Tools > Equations). Keep the mm suffix because the
    # document is in inches.
    for name, value in spec.GLOBALS.items():
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    # The shoulder face, the blank side's datum, as a named plane: the kit
    # (MHA-DT-03-TL-05) and the seat's sections stand on it.
    check(
        "create_plane ShoulderPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=spec.SHOULDER_Z
            )
        ),
    )
    name_last_feature(adapter, spec.SHOULDER_PLANE)
    (shoulder,) = name_dimensions(adapter, spec.SHOULDER_PLANE, ["ShoulderStation"])
    drive_jobs.append((shoulder, spec.SHOULDER_EXPRESSION))

    volume = 0.0
    for section, dia, start, end in spec.SECTIONS:
        volume = _add_section(adapter, drive_jobs, section, dia, start, end)
    blank_reference_geometry(
        adapter,
        (
            (spec.SHOULDER_PLANE, "PLANE"),
            *(
                (spec.end_plane(section), "PLANE")
                for section, *_rest in spec.SECTIONS
                if section not in ("Grip", "Standoff")
            ),
        ),
    )
    if abs(volume - spec.TURNED_VOLUME) > 1e-6 * spec.TURNED_VOLUME:
        raise AssertionError("the sections' running volume is not the spec's")

    removed = _cut_centres(adapter, drive_jobs)
    volume -= removed
    volume_check(adapter, "centre holes", volume, 0.05 * removed)

    # The shoulder's relief groove, before the keyseat: at nominal the
    # keyseat's end radius just reaches its far wall, so it cuts through the
    # finished groove and its root rather than leaving the root's edges
    # broken before they are filleted.
    cut_shoulder_groove(
        adapter,
        drive_jobs,
        sketch_xy=lambda model: _sketch_xy_mm(adapter, model),
        shoulder_z=spec.SHOULDER_Z,
        seat_dia=spec.SEAT_DIA,
        groove_dia=spec.SHOULDER_GROOVE_DIA,
        groove_width=spec.SHOULDER_GROOVE_WIDTH,
        sketch_name=spec.SHOULDER_GROOVE_SKETCH,
        feature_name=spec.SHOULDER_GROOVE_FEATURE,
        shoulder_expression=spec.SHOULDER_EXPRESSION,
    )
    volume -= spec.SHOULDER_GROOVE_VOLUME
    volume_check(adapter, "shoulder groove", volume, 0.1 * spec.SHOULDER_GROOVE_VOLUME)
    # Its two roots, one fillet: full circles on the floor's radius at the
    # shoulder face and at the far wall, picked at -X, opposite the keyseat.
    groove_r = spec.SHOULDER_GROOVE_DIA / 2.0
    volume += spec.SHOULDER_GROOVE_ROOTS_VOLUME
    corner_fillet(
        adapter,
        spec.CORNER_LIMITS,
        spec.SHOULDER_GROOVE_ROOTS,
        [
            [-groove_r, 0.0, spec.SHOULDER_Z],
            [-groove_r, 0.0, spec.SHOULDER_Z + spec.SHOULDER_GROOVE_WIDTH],
        ],
        volume,
    )

    removed = _cut_keyseat(adapter, drive_jobs)
    volume -= removed
    volume_check(adapter, "keyseat", volume, 0.1 * removed)
    removed = _cut_keyseat_end(adapter, drive_jobs)
    volume -= removed
    # The end's own volume, about 1 mm^3, sets its gate: a plunge on the
    # wrong side removes a whole fresh disc.
    volume_check(adapter, "keyseat end", volume, 0.25 * removed)

    # The keyseat's floor-to-wall corners, one fillet over the floor's three
    # edges: both straight runs at mid-length and the end radius's half turn
    # at its tip, toward the shoulder.
    half = spec.KEYSEAT_WIDTH / 2.0
    floor = spec.KEYSEAT_FLOOR_OFFSET
    mid_z = (spec.KEY_END_Z + spec.SEAT_END_Z) / 2.0
    volume += spec.KEYSEAT_CORNERS_VOLUME
    corner_fillet(
        adapter,
        spec.CORNER_LIMITS,
        spec.KEYSEAT_CORNERS,
        [
            [floor, -half, mid_z],
            [floor, half, mid_z],
            [floor, 0.0, spec.KEY_END_Z - half],
        ],
        volume,
    )
    # The seat's end root on the pilot: a full circle (the keyseat's floor
    # stands over the fillet's reach), picked at -X.
    volume += spec.SEAT_END_ROOT_VOLUME
    corner_fillet(
        adapter,
        spec.CORNER_LIMITS,
        spec.SEAT_END_ROOT,
        [[-spec.PILOT_DIA / 2.0, 0.0, spec.SEAT_END_Z]],
        volume,
    )
    removed = _cut_witness_flat(adapter, drive_jobs)
    volume -= removed
    volume_check(adapter, "witness flat", volume, 0.1 * removed)

    force_rebuild(adapter)
    for dimension_name, expression in drive_jobs:
        drive_dimension(adapter, dimension_name, expression)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven keyed arbor (equations neutral)", volume, 0.005 * volume
    )
    if abs(volume - spec.FINISHED_VOLUME) > 0.005 * spec.FINISHED_VOLUME:
        raise AssertionError("the built arbor's volume is not the spec's")

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # The seat and keyseat carry their bands on the model dimension.
    for (feature, name), band in spec.MODEL_BANDS_MM.items():
        set_dimension_bilateral_tolerance(
            adapter,
            feature,
            name,
            *deviations(band),
            places=spec.DRAWING_PRECISION_BY_NAME[name],
            display_unit=UNIT,
        )
    corner_max_limits(
        adapter, spec.CORNER_LIMITS, spec.CORNER_R_TOL_TYPE, spec.CORNER_R_SUFFIX
    )
    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in spec.DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": spec.SHEET_NOTES,
            "Isometric View Note": spec.ISOMETRIC_VIEW_NOTE,
        },
    )
    return save_part_and_images(adapter, PART_NAME)


def _add_section(
    adapter: Any,
    drive_jobs: list[tuple[str, str]],
    section: str,
    dia: float,
    start: float,
    end: float,
) -> float:
    """One turned section: the grip on the Front Plane extruded +Z; every
    other on its own end plane extruded back toward the grip's end face (the
    standoff's end plane is the shoulder; the thread stops at the relief), so
    each length on the sheet is a depth from that one face. Returns the
    running volume."""
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    dia_name, length_name = spec.SECTION_DIMENSIONS[section]
    label = f"{section} d{dia:g}mm z {start:g}..{end:g}"
    if section == "Grip":
        plane = "Front"
        reverse = False
    elif section == "Standoff":
        plane = spec.SHOULDER_PLANE
        reverse = True
    else:
        plane = spec.end_plane(section)
        check(
            f"create_plane {plane}",
            adapter.create_plane(
                CreatePlaneParameters(
                    mode="offset", base_plane="Front Plane", offset=end
                )
            ),
        )
        name_last_feature(adapter, plane)
        (station,) = name_dimensions(adapter, plane, [f"{section}Station"])
        drive_jobs.append((station, spec.END_STATION_DRIVES[section]))
        reverse = True
    dims = SketchDims()
    check(f"create_sketch {label}", adapter.create_sketch(plane))
    define_circle(
        adapter,
        0.0,
        0.0,
        dia / 2.0,
        label,
        dims=dims,
        names=(f"{section}Cx", f"{section}Cy", dia_name),
        drives=(None, None, f'"{dia_name}"'),
    )
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    profile = spec.profile_sketch(section)
    name_last_feature(adapter, profile)
    drive_jobs += dims.apply(adapter, profile)
    check(
        f"extrude {label}",
        adapter.create_extrusion(
            ExtrusionParameters(depth=end - start, reverse_direction=reverse)
        ),
    )
    name_last_feature(adapter, section)
    (depth,) = name_dimensions(adapter, section, [length_name])
    drive_jobs.append((depth, spec.LENGTH_DRIVES[length_name]))
    # Each section runs from its end back over the larger sections before it,
    # so the running volume is the union of those built; an extrude the wrong
    # way lands off the arbor and fails it.
    names = [name for name, *_rest in spec.SECTIONS]
    expected = _union_volume(spec.SECTIONS[: names.index(section) + 1])
    volume_check(adapter, label, expected, 0.005 * expected)
    return expected


def _union_volume(sections) -> float:
    """Volume of the union of coaxial sections (name, dia, start z, end z)."""
    stations = sorted({z for _n, _d, a, b in sections for z in (a, b)})
    volume = 0.0
    for z0, z1 in zip(stations, stations[1:], strict=False):
        mid = (z0 + z1) / 2.0
        covering = [d for _n, d, a, b in sections if a <= mid <= b]
        if covering:
            volume += math.pi * (max(covering) / 2.0) ** 2 * (z1 - z0)
    return volume


def _cut_centres(adapter: Any, drive_jobs: list[tuple[str, str]]) -> float:
    """Revolve-cut the 60° tail center hole and return the volume removed.

    Right-plane layout (per ``build_pd_transgear_thumbnut``): centerline from
    grip end (origin) to thread end, with a cone/face/axis triangle at the
    thread end mapped through ``ModelToSketchTransform``. Sized by mouth
    diameter and axial cone depth (``mouth / 2 / tan(30°)``).

    Axial depth is used instead of an angular dimension because SolidWorks
    reads ``AddDimension`` text coordinates in model space; on the Right Plane
    (sketch u = -Z) the point can pick the 150° supplement and invert the apex
    into air when driven to 30° (farm run 20261112T203156536Z).
    """
    from solidworks_mcp.adapters.base import RevolveParameters

    label = "centre holes"
    length = spec.OVERALL_LENGTH
    check(f"create_sketch {label}", adapter.create_sketch("Right"))

    def point(radius: float, z: float) -> tuple[float, float]:
        return _sketch_xy_mm(adapter, (0.0, radius, z))

    start, end = point(0.0, 0.0), point(0.0, length)
    along_x = abs(end[0]) > abs(end[1])
    along = 0 if along_x else 1
    if abs(start[0]) > 1e-6 or abs(start[1]) > 1e-6 or abs(end[1 - along]) > 1e-6:
        raise RuntimeError(f"{label}: the axis maps to sketch {start}..{end}")
    axis_relation, face_relation = (
        ("horizontal", "vertical") if along_x else ("vertical", "horizontal")
    )
    tail_dia = spec.TAIL_CENTRE_DIA
    profiles = (
        (
            "tail",
            [
                point(0.0, length - spec.centre_depth_mm(tail_dia)),
                point(tail_dia / 2.0, length),
                point(0.0, length),
            ],
            length,
            "TailCentreDia",
            "TailCentreDepth",
            tail_dia,
        ),
    )
    dims = SketchDims()
    set_sketch_direct_db(adapter, True)
    axis = check(f"{label} axis", adapter.add_centerline(*start, *end))
    chains = [
        (profile, add_line_chain(adapter, profile[1])) for profile in profiles
    ]
    set_sketch_direct_db(adapter, False)
    for relation_label, first, second, relation in (
        (f"{label} axis along the arbor", axis, None, axis_relation),
        (f"{label} axis at the grip end", f"{axis}.start", "origin", "coincident"),
        (
            f"{label} axis at the thread end",
            f"{axis}.end",
            f"{chains[0][1][1]}.end",
            "coincident",
        ),
    ):
        check(
            relation_label, adapter.add_sketch_constraint(first, second, relation)
        )
    for (end_label, _points, z, dia_name, depth_name, dia), lines in chains:
        _cone, face, centre = lines
        for i in range(3):
            check(
                f"{end_label} centre junction {i}",
                adapter.add_sketch_constraint(
                    f"{lines[i]}.end", f"{lines[(i + 1) % 3]}.start", "coincident"
                ),
            )
        check(
            f"{end_label} centre face",
            adapter.add_sketch_constraint(face, None, face_relation),
        )
        check(
            f"{end_label} centre axis",
            adapter.add_sketch_constraint(centre, None, axis_relation),
        )
        anchor_point_to_origin(
            adapter, f"{face}.end", *point(0.0, z), f"{end_label} centre station"
        )
        dims.record("CentreOverall", spec.OVERALL_EXPRESSION)
        text = point(dia / 2.0 + 1.0, z)
        add_diametric_linear_dimension(
            adapter,
            axis,
            f"{face}.start",
            text_xy=text,
            label=f"{end_label} centre diameter",
        )
        dims.record(dia_name, f'"{dia_name}"')
        depth_kind = "horizontal_distance" if along_x else "vertical_distance"
        dimension_between(
            adapter,
            f"{centre}.start",
            f"{centre}.end",
            depth_kind,
            spec.centre_depth_mm(dia),
            f"{end_label} centre depth",
        )
        dims.record(
            depth_name,
            f'"{dia_name}" / 2 / tan({spec.CENTRE_HALF_ANGLE_DEG:g})',
        )
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, spec.CENTRE_SKETCH)
    drive_jobs += dims.apply(adapter, spec.CENTRE_SKETCH)
    check(
        f"revolve {label}",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, spec.CENTRE_FEATURE)
    return spec.CENTRE_VOLUME


def _cut_keyseat(adapter: Any, drive_jobs: list[tuple[str, str]]) -> float:
    """Cut the seat keyseat on ``SeatEndPlane`` and return the volume removed.

    Follows ``build_dt_cone_gear_shaft._cut_keyseat``: rectangle of width
    ``KeyseatWidth`` centered on sketch x, outer edge 1 mm clear of the seat,
    plus a construction line along x from the far side (``SeatDia``/2) to the
    floor midpoint carrying ``KeyseatS`` (ANSI B17.1 S).
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    label = "keyseat"
    radius = spec.SEAT_DIA / 2.0
    floor_offset = spec.KEYSEAT_FLOOR_OFFSET
    half = spec.KEYSEAT_WIDTH / 2.0
    reach = radius + 1.0
    dims = SketchDims()
    check(
        f"create_sketch {label}",
        adapter.create_sketch(spec.end_plane("Seat")),
    )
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
    dims.record("KeyseatReach")
    dimension_between(
        adapter,
        f"{floor}.start",
        f"{floor}.end",
        "vertical_distance",
        2.0 * half,
        f"{label} width",
    )
    dims.record("KeyseatWidth", '"KeyseatW"')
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
    dims.record("KeyseatFarSide", '"SeatDia" / 2')
    check(
        f"{label} S line meets the floor",
        adapter.add_sketch_constraint(f"{across}.end", floor, "midpoint"),
    )
    dimension_between(
        adapter,
        f"{across}.start",
        f"{across}.end",
        "horizontal_distance",
        spec.KEYSEAT_S,
        f"{label} S",
    )
    dims.record("KeyseatS", '"KeyseatS"')
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, spec.KEYSEAT_SKETCH)
    drive_jobs += dims.apply(adapter, spec.KEYSEAT_SKETCH)
    check(
        f"cut {label}",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=spec.KEYSEAT_CUT_LENGTH)
        ),
    )
    name_last_feature(adapter, spec.KEYSEAT_FEATURE)
    (length,) = name_dimensions(adapter, spec.KEYSEAT_FEATURE, ["KeyseatLength"])
    drive_jobs.append((length, spec.KEYSEAT_LENGTH_EXPRESSION))
    return spec.KEYSEAT_VOLUME


def _cut_witness_flat(adapter: Any, drive_jobs: list[tuple[str, str]]) -> float:
    """Cut the witness flat on the grip and return the volume removed.

    The keyseat's form on the grip: a plane at the neck's step (the grip's end
    station), a rectangle beyond the flat's line on +X (the keyseat's side),
    1 mm clear of the grip, with a construction line along x from the grip's
    far side to the line's midpoint carrying ``WitnessFlatAcross``; cut back
    toward the grip's end face by ``WitnessFlatLength``.
    """
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    label = "witness flat"
    radius = spec.GRIP_DIA / 2.0
    flat = spec.WITNESS_FLAT_X
    reach = radius + 1.0
    check(
        f"create_plane {spec.WITNESS_FLAT_PLANE}",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=spec.GRIP_LENGTH
            )
        ),
    )
    name_last_feature(adapter, spec.WITNESS_FLAT_PLANE)
    (station,) = name_dimensions(adapter, spec.WITNESS_FLAT_PLANE, ["WitnessFlatStation"])
    drive_jobs.append((station, '"GripLength"'))
    dims = SketchDims()
    check(f"create_sketch {label}", adapter.create_sketch(spec.WITNESS_FLAT_PLANE))
    sign = _sketch_x_per_model_x(adapter)
    bottom, outer, top, line = add_line_chain(
        adapter,
        [
            (sign * flat, -reach),
            (sign * reach, -reach),
            (sign * reach, reach),
            (sign * flat, reach),
        ],
    )
    for edge, direction in (
        (bottom, "horizontal"),
        (outer, "vertical"),
        (top, "horizontal"),
        (line, "vertical"),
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
        reach - flat,
        f"{label} reach",
    )
    dims.record("WitnessFlatReach")
    dimension_between(
        adapter,
        f"{line}.start",
        f"{line}.end",
        "vertical_distance",
        2.0 * reach,
        f"{label} height",
    )
    dims.record("WitnessFlatHeight")
    (across,) = add_line_chain(
        adapter, [(-sign * radius, 0.0), (sign * flat, 0.0)], close=False
    )
    _as_construction(adapter, across)
    check(
        f"{label} across line horizontal",
        adapter.add_sketch_constraint(across, None, "horizontal"),
    )
    anchor_point_to_origin(
        adapter, f"{across}.start", -sign * radius, 0.0, f"{label} far side"
    )
    dims.record("WitnessFlatFarSide", '"GripDia" / 2')
    check(
        f"{label} across line meets the flat",
        adapter.add_sketch_constraint(f"{across}.end", line, "midpoint"),
    )
    dimension_between(
        adapter,
        f"{across}.start",
        f"{across}.end",
        "horizontal_distance",
        spec.WITNESS_FLAT_ACROSS,
        f"{label} across",
    )
    dims.record("WitnessFlatAcross", '"WitnessFlatAcross"')
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, spec.WITNESS_FLAT_SKETCH)
    drive_jobs += dims.apply(adapter, spec.WITNESS_FLAT_SKETCH)
    check(
        f"cut {label}",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=spec.WITNESS_FLAT_LENGTH)
        ),
    )
    name_last_feature(adapter, spec.WITNESS_FLAT_FEATURE)
    (length,) = name_dimensions(
        adapter, spec.WITNESS_FLAT_FEATURE, ["WitnessFlatLength"]
    )
    drive_jobs.append((length, '"WitnessFlatLength"'))
    blank_reference_geometry(adapter, ((spec.WITNESS_FLAT_PLANE, "PLANE"),))
    return spec.WITNESS_FLAT_VOLUME


def _cut_keyseat_end(adapter: Any, drive_jobs: list[tuple[str, str]]) -> float:
    """Close the keyseat's shoulder end with the end-mill semicircle and return
    the volume removed (per ``build_dt_cone_gear_shaft._cut_keyseat_end``).

    Ø``KeyseatW`` circle at ``KEY_END_Z`` on a Right-parallel plane 1 mm
    outside the +X seat, cut mid-plane to the floor. Locates the center from
    the shoulder via a construction line on the shoulder face
    (``KeyseatShoulderFace``, ``KeyseatShoulderRise`` = ``SeatDia``/2) and
    ``KeyseatEndSet``.
    """
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    label = "keyseat end"
    radius = spec.SEAT_DIA / 2.0
    reach = radius + 1.0
    floor_offset = spec.KEYSEAT_FLOOR_OFFSET
    half = spec.KEYSEAT_WIDTH / 2.0
    check(
        f"create_plane {spec.KEYSEAT_END_PLANE}",
        adapter.create_plane(
            CreatePlaneParameters(mode="offset", base_plane="Right Plane", offset=reach)
        ),
    )
    name_last_feature(adapter, spec.KEYSEAT_END_PLANE)
    dims = SketchDims()
    check(f"create_sketch {label}", adapter.create_sketch(spec.KEYSEAT_END_PLANE))
    centre = _sketch_xy_mm(adapter, (reach, 0.0, spec.KEY_END_Z))
    face = _sketch_xy_mm(adapter, (reach, 0.0, spec.SHOULDER_Z))
    corner = _sketch_xy_mm(adapter, (reach, -radius, spec.SHOULDER_Z))
    along_x = abs(centre[0]) > abs(centre[1])
    along, across = (0, 1) if along_x else (1, 0)
    for point, station in ((centre, spec.KEY_END_Z), (face, spec.SHOULDER_Z)):
        if abs(point[across]) > 1e-6 or abs(abs(point[along]) - station) > 1e-6:
            raise RuntimeError(
                f"{label}: station {station} maps to sketch {point}, not onto one axis"
            )
    if (
        abs(corner[along] - face[along]) > 1e-6
        or abs(abs(corner[across]) - radius) > 1e-6
    ):
        raise RuntimeError(f"{label}: the shoulder corner maps to sketch {corner}")
    along_distance, across_distance = (
        ("horizontal_distance", "vertical_distance")
        if along_x
        else ("vertical_distance", "horizontal_distance")
    )
    (shoulder_line,) = add_line_chain(adapter, [face, corner], close=False)
    _as_construction(adapter, shoulder_line)
    check(
        f"{label} shoulder line square to the axis",
        adapter.add_sketch_constraint(
            shoulder_line, None, "vertical" if along_x else "horizontal"
        ),
    )
    anchor_point_to_origin(
        adapter, f"{shoulder_line}.start", face[0], face[1], f"{label} shoulder face"
    )
    dims.record("KeyseatShoulderFace", spec.SHOULDER_EXPRESSION)
    dimension_between(
        adapter,
        f"{shoulder_line}.start",
        f"{shoulder_line}.end",
        across_distance,
        radius,
        f"{label} shoulder rise",
    )
    dims.record("KeyseatShoulderRise", '"SeatDia" / 2')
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
        f"{shoulder_line}.end",
        f"{circle.data}.center",
        along_distance,
        spec.KEY_END_SET,
        f"{label} set",
    )
    dims.record("KeyseatEndSet", '"KeyseatEndSet"')
    check(
        f"dimension {label} diameter",
        adapter.add_sketch_dimension(circle.data, None, "diameter", 2.0 * half),
    )
    dims.record("KeyseatEndDia", '"KeyseatW"')
    ensure_fully_defined(adapter, f"{label} sketch")
    check(f"exit_sketch {label}", adapter.exit_sketch())
    name_last_feature(adapter, spec.KEYSEAT_END_SKETCH)
    drive_jobs += dims.apply(adapter, spec.KEYSEAT_END_SKETCH)
    check(
        f"cut {label}",
        adapter.create_cut_extrude(
            ExtrusionParameters(
                depth=2.0 * (reach - floor_offset), both_directions=True
            )
        ),
    )
    name_last_feature(adapter, spec.KEYSEAT_END_FEATURE)
    blank_reference_geometry(adapter, ((spec.KEYSEAT_END_PLANE, "PLANE"),))
    return spec.KEYSEAT_END_VOLUME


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


def _as_construction(adapter: Any, entity_id: str) -> None:
    """Make a registered sketch line construction-only and prove the flag."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _sketch_x_per_model_x(adapter: Any) -> float:
    """+1 or -1: the active sketch's x per model +X (the keyseat's side)."""
    origin = _sketch_xy_mm(adapter, (0.0, 0.0, 0.0))
    moved = _sketch_xy_mm(adapter, (1.0, 0.0, 0.0))
    dx, dy = moved[0] - origin[0], moved[1] - origin[1]
    if abs(abs(dx) - 1.0) > 1e-6 or abs(dy) > 1e-6:
        raise RuntimeError(f"sketch x is not along model X: {origin} -> {moved}")
    return math.copysign(1.0, dx)


if __name__ == "__main__":
    sys.exit(run_build(build))

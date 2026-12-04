r"""Build MHA-DT-12-TL-04, the gang arbor (shop tooling, #3891).

Every number is ``dt_cylinder_gear_tl_gang_arbor_spec``'s. The model follows
the keyed arbor's recipe (``build_dt_cone_gear_tl_keyed_arbor``, MHA-DT-04's):
each turned diameter is a circle on the plane at its own end station,
extruded back to its origin, so each diameter's dimension stands on its own
step in the side view and each length is a feature depth. The grip runs from
the grip's end face to the shoulder (no neck); no keyseat. The 60° tail
centre hole is the keyed arbor's revolve cut, its sketch carrying the overall
length, and the shoulder's relief groove is ``_arbor_shoulder_groove``'s, its
two roots one fillet at their printed "R.004 MAX".

Frame: axis +Z; z = 0 (the Front Plane) is the grip's end face;
``ShoulderPlane`` is the shoulder face the first blank bears on.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_cylinder_gear_tl_gang_arbor.py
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
from _feature_tree import name_last_feature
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
import dt_cylinder_gear_tl_gang_arbor_spec as spec
from solidworks_mcp.adapters.com_variant import double_array

PART_NAME = "dt-cylinder-gear-tl-gang-arbor"
if PART_NAME != spec.PART_NAME:
    raise AssertionError("the builder's PART_NAME and its spec disagree")
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring
UNIT = spec.UNIT


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    # The mm suffix is load-bearing: the equation manager reads bare numbers
    # in document units (inch here).
    for name, value in spec.GLOBALS.items():
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    # The shoulder face, the blank side's datum, as a named plane: the groove
    # stands on it.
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
                if section != "Grip"
            ),
        ),
    )
    if abs(volume - spec.TURNED_VOLUME) > 1e-6 * spec.TURNED_VOLUME:
        raise AssertionError("the sections' running volume is not the spec's")

    removed = _cut_centre(adapter, drive_jobs)
    volume -= removed
    volume_check(adapter, "tail centre", volume, 0.05 * removed)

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
    # shoulder face and at the far wall, picked at -X.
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

    force_rebuild(adapter)
    for dimension_name, expression in drive_jobs:
        drive_dimension(adapter, dimension_name, expression)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven gang arbor (equations neutral)", volume, 0.005 * volume
    )
    if abs(volume - spec.FINISHED_VOLUME) > 0.005 * spec.FINISHED_VOLUME:
        raise AssertionError("the built arbor's volume is not the spec's")

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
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
    """One turned section: the grip on the Front Plane extruded +Z to the
    shoulder; every other on its own end plane extruded back toward the
    grip's end face (the thread stops at the relief), so each length on the
    sheet is a depth from that one face. Returns the running volume."""
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    dia_name, length_name = spec.SECTION_DIMENSIONS[section]
    label = f"{section} d{dia:g}mm z {start:g}..{end:g}"
    if section == "Grip":
        plane = "Front"
        reverse = False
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


def _cut_centre(adapter: Any, drive_jobs: list[tuple[str, str]]) -> float:
    """Revolve-cut the 60° tail centre hole and return the volume removed.

    The keyed arbor's ``_cut_centres``: on the Right Plane a centreline from
    the grip's end (the origin) to the thread's end, with the cone/face/axis
    triangle at the thread end mapped through ``ModelToSketchTransform``,
    sized by its mouth diameter and axial cone depth (``mouth / 2 /
    tan(30°)``), never an angle (an angular dimension's text point can pick
    the 150° supplement: farm run 20261112T203156536Z). The centreline's
    length, anchored to the origin, is the overall length.
    """
    from solidworks_mcp.adapters.base import RevolveParameters

    label = "tail centre"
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
    dia = spec.TAIL_CENTRE_DIA
    triangle = [
        point(0.0, length - spec.centre_depth_mm(dia)),
        point(dia / 2.0, length),
        point(0.0, length),
    ]
    dims = SketchDims()
    set_sketch_direct_db(adapter, True)
    axis = check(f"{label} axis", adapter.add_centerline(*start, *end))
    lines = add_line_chain(adapter, triangle)
    set_sketch_direct_db(adapter, False)
    _cone, face, centre = lines
    for relation_label, first, second, relation in (
        (f"{label} axis along the arbor", axis, None, axis_relation),
        (f"{label} axis at the grip end", f"{axis}.start", "origin", "coincident"),
        (f"{label} axis at the thread end", f"{axis}.end", f"{face}.end", "coincident"),
    ):
        check(relation_label, adapter.add_sketch_constraint(first, second, relation))
    for i in range(3):
        check(
            f"{label} junction {i}",
            adapter.add_sketch_constraint(
                f"{lines[i]}.end", f"{lines[(i + 1) % 3]}.start", "coincident"
            ),
        )
    check(f"{label} face", adapter.add_sketch_constraint(face, None, face_relation))
    check(f"{label} cone axis", adapter.add_sketch_constraint(centre, None, axis_relation))
    anchor_point_to_origin(adapter, f"{face}.end", *point(0.0, length), f"{label} station")
    dims.record("CentreOverall", spec.OVERALL_EXPRESSION)
    add_diametric_linear_dimension(
        adapter,
        axis,
        f"{face}.start",
        text_xy=point(dia / 2.0 + 1.0, length),
        label=f"{label} diameter",
    )
    dims.record("TailCentreDia", '"TailCentreDia"')
    dimension_between(
        adapter,
        f"{centre}.start",
        f"{centre}.end",
        "horizontal_distance" if along_x else "vertical_distance",
        spec.centre_depth_mm(dia),
        f"{label} depth",
    )
    dims.record(
        "TailCentreDepth",
        f'"TailCentreDia" / 2 / tan({spec.CENTRE_HALF_ANGLE_DEG:g})',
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


if __name__ == "__main__":
    sys.exit(run_build(build))

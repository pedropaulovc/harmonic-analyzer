r"""Build MHA-DT-11 cylinder gear arbor (book ch. 13, pp. 22-25).

Plain Ø3/8 in stationary steel arbor carrying the 20 cylinder gears and their
integral eccentric cams (~134 mm stack at 7.06 mm Z-pitch, alternating with
connecting rods). Gear k turns k/80 rev per crank turn (ch. 29 gear law), so
all 20 gears run free on this unkeyed arbor (``DIMENSIONS.md`` ch. 13 "M6.2
keyway refutation"). Clamped in both pedestal strap bores by crown set screws
(#743, MHA-DT-VN-64) with domed ends proud of the straps.

Dimensions: ``cad/DIMENSIONS.md`` "Chapter 13" (dia med; length from stack +
eight-views 8/8 pedestals, low).

Layout: axis along +Y from origin, cylinder y = 0..ARBOR_LENGTH (REF span over
both pedestal straps, cut to fit at assembly), plus spherical domes of height
ARBOR_DOME_HEIGHT on both ends.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_cylinder_gear_shaft.py
"""

from __future__ import annotations

import math
import sys

import _telemetry
from _appearance import apply_material
from _document_units import apply_package_model_units
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound, _read_member
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _drawing_precision import apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _part_pmi import author_part_pmi
from cylinder_bank_layout import ARBOR_DOME_HEIGHT, ARBOR_LENGTH
from dt_cylinder_gear_shaft_notes import DRAWING_NOTES
from dt_cylinder_gear_shaft_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    ISOMETRIC_VIEW_NOTE,
    REFERENCE_SKETCHES,
    SHAFT_DIA,
    SURFACE_FINISHES,
)

PART_NAME = "dt-cylinder-gear-shaft"
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring

SHAFT_RADIUS = SHAFT_DIA / 2.0
SHAFT_LENGTH = ARBOR_LENGTH  # the cylinder: the span over both straps (REF)
DOME_HEIGHT = ARBOR_DOME_HEIGHT
DOME_SPHERE_RADIUS = (SHAFT_RADIUS**2 + DOME_HEIGHT**2) / (2.0 * DOME_HEIGHT)
V_DOME = math.pi * DOME_HEIGHT**2 * (3.0 * DOME_SPHERE_RADIUS - DOME_HEIGHT) / 3.0


def _select_end_face_mark1(adapter, y_mm: float) -> None:
    """Select the flat end face carrying the axis point (0, ``y_mm``, 0) with
    selection mark 1, the mark ``InsertDome`` requires. Only the end face
    contains the axis point; the cylinder is a full radius away."""
    import _com
    from solidworks_mcp.adapters.solidworks.features import _all_body_faces

    target = (0.0, y_mm / 1000.0, 0.0)
    best, best_d = None, 1e-6
    for face in _all_body_faces(adapter):
        near = adapter._attempt(
            lambda f=face: list(_com._com_invoke(f, "IFace2", "GetClosestPointOn", *target)),
            default=None,
        )
        if not near or len(near) < 3:
            continue
        d = math.dist(near[:3], target)
        if d < best_d:
            best, best_d = face, d
    if best is None:
        raise RuntimeError(f"no arbor end face on the axis at y={y_mm:g} mm")
    adapter.currentModel.ClearSelection2(True)
    entity = _com._bind(best, "IEntity")
    if not adapter._attempt(lambda e=entity: e.Select2(False, 1), default=False):
        raise RuntimeError(f"cannot select the arbor end face at y={y_mm:g} (mark 1)")


def _dome_end(adapter, y_mm: float, name: str) -> None:
    """One spherical dome DOME_HEIGHT high on the end face at ``y_mm``: on a
    circular face InsertDome's non-elliptic dome is a spherical cap
    (diag_build_9490T1's Dome1 is the proven precedent)."""
    _select_end_face_mark1(adapter, y_mm)
    with _telemetry.span("feature.dome", label=name):
        adapter.currentModel.InsertDome(
            DOME_HEIGHT / 1000.0,  # metres
            False,  # ReverseDir: the end face's own normal points off the rod
            False,  # DoEllipticSurface: a spherical cap
        )
    adapter.currentModel.ClearSelection2(True)
    name_last_feature(adapter, name)


def _dome_reference(adapter) -> list[tuple[str, str]]:
    """Build blanked ``DomeReference`` sketch (``dt_cylinder_gear_shaft_spec``):
    an axial construction line carrying dome height and a silhouette arc
    carrying sphere radius, both equation-linked to the part globals."""
    sketch = "DomeReference"
    check(f"create_sketch {sketch}", adapter.create_sketch("Front"))
    # Direct-to-DB prevents inference from over-defining the on-axis line.
    set_sketch_direct_db(adapter, True)
    line = check(
        f"{sketch} line",
        adapter.add_line(0.0, SHAFT_LENGTH, 0.0, SHAFT_LENGTH + DOME_HEIGHT),
    )
    # CCW from rim on +X flank (lower side in rotated profile) to apex on axis,
    # matching build_dt_crankshaft StationReference.
    arc = check(
        f"{sketch} arc",
        adapter.add_arc(
            0.0,
            SHAFT_LENGTH + DOME_HEIGHT - DOME_SPHERE_RADIUS,
            SHAFT_RADIUS,
            SHAFT_LENGTH,
            0.0,
            SHAFT_LENGTH + DOME_HEIGHT,
        ),
    )
    set_sketch_direct_db(adapter, False)
    for entity in (line, arc):
        segment = _early_bound(adapter._sketch_entities[entity], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"{sketch} {entity} did not take the construction flag")
    check(
        f"{sketch} vertical",
        adapter.add_sketch_constraint(line, None, "vertical"),
    )
    for label, first, second, relation in (
        ("arc ends at the apex", f"{arc}.end", f"{line}.end", "coincident"),
        ("arc centre on the axis", f"{arc}.center", "origin", "vertical_points"),
        (
            "arc starts at the dome root",
            f"{arc}.start",
            f"{line}.start",
            "horizontal_points",
        ),
    ):
        check(
            f"{sketch} {label}",
            adapter.add_sketch_constraint(first, second, relation),
        )
    # Dimensions in creation order; name_dimensions renames them by that order.
    dimension_between(
        adapter,
        f"{line}.start",
        f"{line}.end",
        "vertical_distance",
        DOME_HEIGHT,
        sketch,
    )
    anchor_point_to_origin(adapter, f"{line}.start", 0.0, SHAFT_LENGTH, sketch)
    check(
        f"{sketch} radius",
        adapter.add_sketch_dimension(arc, None, "radial", DOME_SPHERE_RADIUS),
    )
    ensure_fully_defined(adapter, f"{sketch} sketch")
    check(f"exit_sketch {sketch}", adapter.exit_sketch())
    name_last_feature(adapter, sketch)
    full = name_dimensions(
        adapter, sketch, ["DomeHeight", "DomeHeightAnchor1", "DomeRadius"]
    )
    return list(
        zip(
            full,
            (
                '"DomeHeight"',
                '"ShaftLength"',
                '("ShaftDia" / 2 * "ShaftDia" / 2 + "DomeHeight" * "DomeHeight")'
                ' / (2 * "DomeHeight")',
            ),
            strict=True,
        )
    )


def _hide_reference_sketches(adapter) -> None:
    """Blank the drawing-reference sketches and prove each one reads hidden."""
    for name in REFERENCE_SKETCHES:
        blank_sketch(adapter, name)
    part = _early_bound(adapter.currentModel, "IPartDoc")
    shown = [
        name
        for name in REFERENCE_SKETCHES
        # swVisibilityState_e: 1 hidden
        if int(_read_member(part.FeatureByName(name), "Visible")) != 1
    ]
    if shown:
        raise RuntimeError(f"reference sketches still visible after blanking: {shown}")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Global variables (Tools > Equations). Keep the mm suffix because the
    # document is in inches.
    set_global(adapter, "ShaftDia", f"{SHAFT_DIA}mm")
    set_global(adapter, "ShaftLength", f"{SHAFT_LENGTH}mm")
    set_global(adapter, "DomeHeight", f"{DOME_HEIGHT}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Origin-centered circle: define_circle records only the diameter dimension.
    shaft = SketchDims()
    check("create_sketch shaft", adapter.create_sketch("Top"))
    define_circle(
        adapter,
        0.0,
        0.0,
        SHAFT_RADIUS,
        "shaft circle",
        dims=shaft,
        names=("ShaftCx", "ShaftCz", "ShaftDia"),
        drives=(None, None, '"ShaftDia"'),
    )
    ensure_fully_defined(adapter, "shaft sketch")
    check("exit_sketch shaft", adapter.exit_sketch())
    name_last_feature(adapter, "ShaftProfile")
    drive_jobs += shaft.apply(adapter, "ShaftProfile")
    check(
        "extrude shaft",
        adapter.create_extrusion(ExtrusionParameters(depth=SHAFT_LENGTH)),
    )
    name_last_feature(adapter, "Shaft")
    depth_dim = name_dimensions(adapter, "Shaft", ["Depth"])
    drive_jobs += [(depth_dim[0], '"ShaftLength"')]
    v_shaft = math.pi * SHAFT_RADIUS**2 * SHAFT_LENGTH
    volume_check(adapter, "shaft", v_shaft, 0.005 * v_shaft)
    # Both ends domed into the photographed bright caps (#743).
    _dome_end(adapter, 0.0, "SouthDome")
    _dome_end(adapter, SHAFT_LENGTH, "NorthDome")
    v_shaft += 2.0 * V_DOME
    volume_check(adapter, "shaft + domes", v_shaft, 0.005 * v_shaft)
    drive_jobs += _dome_reference(adapter)

    # Apply deferred equations and verify volume is unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven shaft (equations neutral)", v_shaft, 0.005 * v_shaft
    )
    _hide_reference_sketches(adapter)

    # Central arbor axis (+Y through origin) for assembly mates.
    name_bore_axis(adapter, "Front Plane", 0.0, "Right Plane", 0.0, "shaft axis")

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # OD is supplied 3/8 ground stock (drawing-guidelines rule 4; SHAFT_DIA_BAND
    # is the catalog band for stack calculations). Author decimal places and
    # surface-finish PMI on the part for the drawing to import.
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": DRAWING_NOTES,
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

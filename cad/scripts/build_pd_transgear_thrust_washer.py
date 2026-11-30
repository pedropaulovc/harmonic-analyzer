r"""Reproduction script: transgear thrust washer (MHA-PD-30; R9-68; 1 used).

The loose steel washer on the MHA-PD-23 pin between the MHA-PD-10 sleeve's
nose and the MHA-PD-29 front nut (``pd_transgear_thrust_washer_spec``;
owner ruling 2026-11-30, #3902, design F).

Layout: a Front-plane O.D. circle extruded +Z by the thickness, so the nose
face is the Front Plane (z = 0) and the nut face is the ``NutFace`` plane at
z = THICKNESS; the #30 bore is a native Hole Wizard drill through from the
nose face.  ``Axis1`` is the bore axis (Top Plane ∩ Right Plane, the local Z
axis).  #290: the part saves in inch units (the row's ``drawing_unit``).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_thrust_washer.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import apply_drawing_precision
from _feature_tree import name_last_feature
from _holes import wizard_holes
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _part_pmi import author_part_pmi
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _saved_part_guard import require_saved_drawing_properties
from _session import run_build
from _sketch import SketchDims, ensure_fully_defined
from _sketch_circle import define_circle
from _visibility import blank_reference_geometry
from pd_transgear_thrust_washer_spec import (
    BORE_DIA,
    BORE_SPEC,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    ISOMETRIC_VIEW_NOTE,
    OD,
    SURFACE_FINISHES,
    THICKNESS,
)

PART_NAME = "pd-transgear-thrust-washer"
MATERIAL = "Plain Carbon Steel"  # 12L14 or 1215 (the registry row names it)
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)

OD_R = OD / 2.0
V_DISC = math.pi * OD_R**2 * THICKNESS
V_BORE = math.pi * (BORE_DIA / 2.0) ** 2 * THICKNESS
V_TOTAL = V_DISC - V_BORE


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations); the mm suffix is load-bearing in an
    # inch document.
    set_global(adapter, "WasherOd", f"{OD}mm")
    set_global(adapter, "WasherThickness", f"{THICKNESS}mm")

    drive_jobs: list[tuple[str, str]] = []

    disc = SketchDims()
    check("create_sketch washer", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        0.0,
        OD_R,
        "washer OD",
        dims=disc,
        names=("OdCx", "OdCy", "WasherOd"),
        drives=(None, None, '"WasherOd"'),
    )
    ensure_fully_defined(adapter, "washer sketch")
    check("exit_sketch washer", adapter.exit_sketch())
    name_last_feature(adapter, "WasherProfile")
    drive_jobs += disc.apply(adapter, "WasherProfile")
    check(
        "extrude washer",
        adapter.create_extrusion(ExtrusionParameters(depth=THICKNESS)),
    )
    name_last_feature(adapter, "Washer")
    depth = name_dimensions(adapter, "Washer", ["WasherThickness"])
    drive_jobs.append((depth[0], '"WasherThickness"'))
    volume = volume_check(adapter, "washer disc", V_DISC, 0.005 * V_DISC)
    bbox_extent_check(adapter, "washer thickness", "z", THICKNESS)
    bbox_extent_check(adapter, "washer O.D.", "x", OD)

    # The #30 bore, drilled through from the nose face.
    bore = wizard_holes(
        adapter,
        BORE_SPEC,
        [[0.0, 0.0, 0.0]],
        (0.0, 0.0, -1.0),
        f"washer bore ({BORE_SPEC.size} through)",
        name="Bore",
        expect_dia_mm=BORE_DIA,
        placement_dims=[((None, None), (None, None))],
    )
    drive_jobs += bore.placement_drive_jobs
    volume_check(adapter, "drilled washer", volume - V_BORE, 0.02 * V_BORE)

    axis = name_bore_axis(
        adapter, "Top Plane", 0.0, "Right Plane", 0.0, "washer bore axis"
    )
    if axis != "Axis1":
        raise RuntimeError(f"washer bore axis came back {axis!r}, not Axis1")
    check(
        "create_plane NutFace (Front Plane + WasherThickness)",
        adapter.create_plane(
            CreatePlaneParameters(mode="offset", base_plane="Front Plane", offset=THICKNESS)
        ),
    )
    name_last_feature(adapter, "NutFace")
    blank_reference_geometry(adapter, (("NutFace", "PLANE"),))
    offset = name_dimensions(adapter, "NutFace", ["NutFaceOffset"])
    drive_jobs.append((offset[0], '"WasherThickness"'))

    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven washer (equations neutral)", V_TOTAL, 0.01 * V_TOTAL
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter, PART_NAME, {"Isometric View Note": ISOMETRIC_VIEW_NOTE}
    )
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

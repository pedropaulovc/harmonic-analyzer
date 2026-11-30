r"""Build MHA-DT-12-TL-03, the cam fixture's clamp washer (shop tooling).

The turned 4140 washer of the cylinder gears' cam turning kit
(``dt_cylinder_gear_tl_cam_clamp_washer_spec``): an annulus, the #9 drilled
bore through, under the clamp screw's head on the gear's cam face.

Layout: axis +Y, centred. ``WasherProfile`` is the annulus (OD and bore) on
the Top Plane, extruded +Y by the thickness (``Washer``), so y = 0 is the
bearing face and y = THICKNESS the screw-head face. ``Axis1`` is the washer
axis (Front Plane x Right Plane).

The PART owns the print: every dimension's places (each size at the title
block's row, the bore at DRILLED HOLES) and each callout below its value;
the drawing only places and reads them back.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_cylinder_gear_tl_cam_clamp_washer.py
"""

from __future__ import annotations

import sys

import _telemetry
from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import _named_dimensions, apply_drawing_precision
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _saved_part_guard import require_saved_drawing_properties
from _session import run_build
from _sketch import SketchDims, ensure_fully_defined
from _sketch_circle import define_circle
from diagnostics.diag_mcmaster_lib import no_sketch_inference
import dt_cylinder_gear_tl_cam_clamp_washer_spec as spec

PART_NAME = "dt-cylinder-gear-tl-cam-clamp-washer"
if PART_NAME != spec.PART_NAME:
    raise AssertionError("the builder's PART_NAME and its spec disagree")
# The registry row: 4140 round, pre-hardened as supplied.
MATERIAL = "Alloy Steel"
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
)
_V_TOL = 0.005


@_telemetry.traced("part.dimension_callouts")
def _author_dimension_callouts(adapter) -> None:
    """Persist each printed callout below its source dimension
    (build_ch_rocker_strap_tl_hub_plug's recipe)."""
    # swDimensionTextCalloutBelow = 4.
    for feature, callouts in spec.DIMENSION_CALLOUTS.items():
        resolved = _named_dimensions(adapter, feature, set(callouts))
        for name, text in callouts.items():
            display, _dimension = resolved[name]
            display.SetText(4, text)
            if str(display.GetText(4) or "").replace("\r\n", "\n") != text:
                raise RuntimeError(f"{name}@{feature}: callout did not persist")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global. The mm
    # suffix is load-bearing: the equation manager reads bare numbers in
    # document units.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    for name, value in (
        ("WasherOD", spec.OD),
        ("WasherBore", spec.BORE_DIA),
        ("WasherThick", spec.THICKNESS),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []
    dims = SketchDims()
    check("create_sketch clamp washer", adapter.create_sketch("Top"))
    with no_sketch_inference(adapter):
        define_circle(
            adapter,
            0.0,
            0.0,
            spec.OD / 2.0,
            "clamp washer OD",
            dims=dims,
            names=(None, None, "WasherOD"),
            drives=(None, None, '"WasherOD"'),
        )
        define_circle(
            adapter,
            0.0,
            0.0,
            spec.BORE_DIA / 2.0,
            "clamp washer bore",
            dims=dims,
            names=(None, None, "WasherBore"),
            drives=(None, None, '"WasherBore"'),
        )
    ensure_fully_defined(adapter, "clamp washer sketch")
    check("exit_sketch clamp washer", adapter.exit_sketch())
    name_last_feature(adapter, spec.PROFILE)
    drive_jobs += dims.apply(adapter, spec.PROFILE)
    # The Top Plane's normal is +Y: the bearing face at y = 0, the head face
    # at y = THICKNESS.
    check(
        "extrude clamp washer",
        adapter.create_extrusion(ExtrusionParameters(depth=spec.THICKNESS)),
    )
    name_last_feature(adapter, spec.BODY)
    (thickness,) = name_dimensions(adapter, spec.BODY, ["WasherThick"])
    drive_jobs.append((thickness, '"WasherThick"'))
    volume_check(adapter, "clamp washer", spec.V_WASHER, _V_TOL * spec.V_WASHER)

    # Axis1: the washer axis, model Y, for the kit's placement.
    name_bore_axis(adapter, "Front Plane", 0.0, "Right Plane", 0.0, "clamp washer axis")

    force_rebuild(adapter)
    for dimension_name, expression in drive_jobs:
        drive_dimension(adapter, dimension_name, expression)
    force_rebuild(adapter)
    volume_check(
        adapter,
        "driven clamp washer (equations neutral)",
        spec.V_WASHER,
        _V_TOL * spec.V_WASHER,
    )
    bodies = tuple(
        _early_bound(adapter.currentModel, "IPartDoc").GetBodies2(0, False) or ()
    )
    if len(bodies) != 1:
        raise RuntimeError(
            f"clamp washer: expected one solid body, found {len(bodies)}"
        )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # Every size takes the title block's row (the bore DRILLED HOLES) for its
    # places.
    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in spec.DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    _author_dimension_callouts(adapter)
    apply_drawing_properties(adapter, PART_NAME)
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

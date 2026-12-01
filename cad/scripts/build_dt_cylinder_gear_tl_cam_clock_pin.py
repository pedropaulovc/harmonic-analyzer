r"""Build MHA-DT-12-TL-02, the cam fixture's clock pin (shop tooling).

The stepped pin of the cylinder-gear cam-turning kit
(``dt_cylinder_gear_tl_cam_clock_pin_spec``): a shank turned to slip into
the MHA-DT-12-TL-01 body's .0615 ream and bonded there, and a Ø.0375 tip
that stands in the gear's notched tooth space, turned from 1/16 O1 drill rod.

Layout: axis local +Y through the origin. ``PinProfile`` is a Front-plane
half-section (sketch x -> model X, y -> model Y): the shank from its bonded
end face at y = 0 to the shoulder at y = SHANK_LENGTH, the tip from there to
y = PIN_LENGTH, revolved 360 deg about the axis centerline (``Pin``). Both
diameters are doubled centerline-to-outline dimensions; both lengths run
from the shank's end (the shoulder along the shank's outline, the overall
from the shank's corner to the tip's end), and the tip's length is their
difference. All four import into the *Front side view.
``Axis1`` is the pin axis (Front Plane x Right Plane).

The PART owns the print: every dimension's places, the tip's band, the
shank's reference brackets and its callout; the drawing only places and
reads them back.

Run only through the supervised farm launcher:
``part:dt_cylinder_gear_tl_cam_clock_pin``.
"""

from __future__ import annotations

import sys

import _telemetry
import dt_cylinder_gear_tl_cam_clock_pin_spec as spec
from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, set_global
from _document_units import apply_package_model_units
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import (
    _named_dimension,
    _named_dimensions,
    apply_drawing_precision,
)
from _drawing_tolerances import set_dimension_symmetric_tolerance
from _feature_tree import name_last_feature
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _saved_part_guard import require_saved_drawing_properties
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)

PART_NAME = "dt-cylinder-gear-tl-cam-clock-pin"
if PART_NAME != spec.PART_NAME:
    raise AssertionError("the builder's PART_NAME and its spec disagree")
# Native-library stand-in for the annealed O1 drill rod (dt-pinion-lever-pin's).
MATERIAL = "Plain Carbon Steel"
_SAVED_DRAWING_PROPERTIES = ("Number", "Material Specification", "Finish", "Quantity")
_V_TOL = 0.005
SHANK_R = spec.SHANK_DIA / 2.0
TIP_R = spec.TIP_DIA / 2.0


@_telemetry.traced("part.reference_dimensions")
def _author_reference_dimensions(adapter) -> None:
    """Bracket the shank Ø's value only, so its callout does not read as
    reference too (build_ch_rocker_hub)."""
    for feature, names in spec.REFERENCE_DIMENSIONS.items():
        for name in names:
            display, _dimension = _named_dimension(adapter, feature, name)
            display = _early_bound(display, "IDisplayDimension")
            display.SetText(1, spec.REFERENCE_PREFIX)  # swDimensionTextPrefix
            display.SetText(2, spec.REFERENCE_SUFFIX)  # swDimensionTextSuffix
            if (str(display.GetText(1) or ""), str(display.GetText(2) or "")) != (
                spec.REFERENCE_PREFIX,
                spec.REFERENCE_SUFFIX,
            ):
                raise RuntimeError(
                    f"{name}@{feature}: reference brackets did not persist"
                )


@_telemetry.traced("part.dimension_callouts")
def _author_dimension_callouts(adapter) -> None:
    """Persist each printed callout below its source dimension
    (build_ch_rocker_strap_tl_hub_plug)."""
    # swDimensionTextCalloutBelow = 4.
    for feature, callouts in spec.DIMENSION_CALLOUTS.items():
        resolved = _named_dimensions(adapter, feature, set(callouts))
        for name, text in callouts.items():
            display, _dimension = resolved[name]
            display.SetText(4, text)
            if str(display.GetText(4) or "").replace("\r\n", "\n") != text:
                raise RuntimeError(f"{name}@{feature}: callout did not persist")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import RevolveParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global. The mm
    # suffix is load-bearing: the equation manager reads bare numbers in
    # document units.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    for name, value in (
        ("TipDia", spec.TIP_DIA),
        ("PinLength", spec.PIN_LENGTH),
        ("ShankDia", spec.SHANK_DIA),
        ("ShankLength", spec.SHANK_LENGTH),
    ):
        set_global(adapter, name, f"{value}mm")

    # Half-section on the Front plane: the axis centerline on x = 0 from the
    # shank's end to the tip's end, and the stepped outline beside it.
    shoulder, end = spec.SHANK_LENGTH, spec.PIN_LENGTH
    pin = SketchDims()
    check("create_sketch pin", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    axis = check("axis centerline", adapter.add_centerline(0.0, 0.0, 0.0, end))
    points = [
        (0.0, 0.0),
        (SHANK_R, 0.0),
        (SHANK_R, shoulder),
        (TIP_R, shoulder),
        (TIP_R, end),
        (0.0, end),
    ]
    lines = add_line_chain(adapter, points)
    set_sketch_direct_db(adapter, False)
    for index, line in enumerate(lines):
        (_, y0), (_, y1) = points[index], points[(index + 1) % len(lines)]
        relation = "horizontal" if y0 == y1 else "vertical"
        check(
            f"pin {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    shank, tip = lines[1], lines[3]
    # Both lengths from the shank's end face (rules 10 and 11).
    dimension_between(
        adapter,
        f"{shank}.start",
        f"{shank}.end",
        "vertical_distance",
        spec.SHANK_LENGTH,
        "shank length",
    )
    pin.record("ShankLength", '"ShankLength"')
    dimension_between(
        adapter,
        f"{shank}.start",
        f"{tip}.end",
        "vertical_distance",
        spec.PIN_LENGTH,
        "overall length",
    )
    pin.record("PinLength", '"PinLength"')
    add_diametric_linear_dimension(
        adapter, axis, shank, (SHANK_R + 2.0, shoulder / 2.0), "ShankDia"
    )
    pin.record("ShankDia", '"ShankDia"')
    add_diametric_linear_dimension(
        adapter, axis, tip, (TIP_R + 2.0, (shoulder + end) / 2.0), "TipDia"
    )
    pin.record("TipDia", '"TipDia"')
    anchor_point_to_origin(adapter, f"{lines[0]}.start", 0.0, 0.0, "pin shank end")
    ensure_fully_defined(adapter, "pin sketch")
    check("exit_sketch pin", adapter.exit_sketch())
    name_last_feature(adapter, spec.PROFILE)
    drive_jobs = pin.apply(adapter, spec.PROFILE)
    check("revolve pin", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Pin")
    volume_check(adapter, "clock pin", spec.V_PIN, _V_TOL * spec.V_PIN)
    bbox_extent_check(adapter, "clock pin length", "y", spec.PIN_LENGTH)
    bbox_extent_check(adapter, "clock pin shank", "x", spec.SHANK_DIA)

    # Axis1: the pin axis (model Y), for the kit assembly's mates.
    axis_name = name_bore_axis(
        adapter, "Front Plane", 0.0, "Right Plane", 0.0, "clock pin axis"
    )
    if axis_name != "Axis1":
        raise RuntimeError(f"clock pin axis came back {axis_name!r}, not Axis1")

    force_rebuild(adapter)
    for dimension, expression in drive_jobs:
        drive_dimension(adapter, dimension, expression)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven clock pin (equations neutral)", spec.V_PIN, _V_TOL * spec.V_PIN
    )
    bodies = tuple(
        _early_bound(adapter.currentModel, "IPartDoc").GetBodies2(0, False) or ()
    )
    if len(bodies) != 1:
        raise RuntimeError(f"clock pin: expected one solid body, found {len(bodies)}")

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)
    # The tip's turned-diameter band; both lengths take the title block's
    # .XXX row and the shank prints REF (made to fit the TL-01 ream).
    set_dimension_symmetric_tolerance(
        adapter,
        spec.PROFILE,
        "TipDia",
        spec.TIP_DIA_TOLERANCE,
        places=spec.TIP_DIA_PLACES,
        display_unit=spec.UNIT,
    )
    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in spec.DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    _author_reference_dimensions(adapter)
    _author_dimension_callouts(adapter)
    apply_drawing_properties(adapter, PART_NAME)
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

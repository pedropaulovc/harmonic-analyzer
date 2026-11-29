r"""Build MHA-DT-03-TL-06, the keyed arbor's key (shop tooling, #2465).

The 1/16 square undersized key-stock section (``dt_cone_gear_tl_arbor_key_spec``)
on the Front Plane, its two bottom corners chamfered, extruded +Z by the cut
length. The section's two sizes (``KeyProfile``) are marked as the stock's
reference; the length (``CutLength`` on ``KeyBody``) and the chamfer's leg
(``KeyChamfer``) are the made sizes, at the title block's .XX and .XXX.

Frame (MHA-DT-VN-71's): origin at the key's shoulder end on its bottom face,
mid-width; height along +X, width centred on the Top Plane, length along +Z.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_cone_gear_tl_arbor_key.py
"""

from __future__ import annotations

import sys

from _appearance import apply_material
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import _named_dimension, apply_drawing_precision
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
)
from diagnostics.diag_mcmaster_lib import no_sketch_inference
import dt_cone_gear_tl_arbor_key_spec as spec

PART_NAME = "dt-cone-gear-tl-arbor-key"
if PART_NAME != spec.PART_NAME:
    raise AssertionError("the builder's PART_NAME and its spec disagree")
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    set_global(adapter, "KeySize", f"{spec.SIZE}mm")
    set_global(adapter, "KeyLength", f"{spec.LENGTH}mm")
    set_global(adapter, "KeyChamfer", f"{spec.BOTTOM_CHAMFER}mm")

    size, half, leg = spec.SIZE, spec.SIZE / 2.0, spec.BOTTOM_CHAMFER
    dims = SketchDims()
    check("create_sketch key section", adapter.create_sketch("Front"))
    with no_sketch_inference(adapter):
        # Front sketch (x, y) is model (X, Y): height along +X from the bottom
        # face at x = 0, width about y = 0; each bottom corner cut at 45°.
        low, side, high, chamfer_high, face, chamfer_low = add_line_chain(
            adapter,
            [
                (leg, -half),
                (size, -half),
                (size, half),
                (leg, half),
                (0.0, half - leg),
                (0.0, -half + leg),
            ],
        )
        for line, relation in (
            (low, "horizontal"),
            (side, "vertical"),
            (high, "horizontal"),
            (face, "vertical"),
        ):
            check(
                f"key section {relation} {line}",
                adapter.add_sketch_constraint(line, None, relation),
            )
        anchor_point_to_origin(
            adapter, f"{face}.end", 0.0, -half + leg, "key section bottom face"
        )
        dims.record("KeyFaceHalf", '"KeySize" / 2 - "KeyChamfer"')
        for ref1, ref2, kind, value, name, expression in (
            (f"{side}.start", f"{side}.end", "vertical_distance", size,
             "KeyWidth", '"KeySize"'),
            (f"{face}.end", f"{side}.start", "horizontal_distance", size,
             "KeyHeight", '"KeySize"'),
            (f"{chamfer_low}.start", f"{chamfer_low}.end", "horizontal_distance",
             leg, "KeyChamfer", '"KeyChamfer"'),
            (f"{chamfer_low}.start", f"{chamfer_low}.end", "vertical_distance",
             leg, "KeyChamferRise", '"KeyChamfer"'),
            (f"{chamfer_high}.start", f"{chamfer_high}.end", "horizontal_distance",
             leg, "KeyChamferHigh", '"KeyChamfer"'),
            (f"{chamfer_high}.start", f"{chamfer_high}.end", "vertical_distance",
             leg, "KeyChamferHighRise", '"KeyChamfer"'),
        ):
            dimension_between(adapter, ref1, ref2, kind, value, f"key {name}")
            dims.record(name, expression)
        ensure_fully_defined(adapter, "key section")
    check("exit_sketch key section", adapter.exit_sketch())
    name_last_feature(adapter, "KeyProfile")
    drive_jobs = dims.apply(adapter, "KeyProfile")
    check(
        "extrude key",
        adapter.create_extrusion(ExtrusionParameters(depth=spec.LENGTH)),
    )
    name_last_feature(adapter, "KeyBody")
    (length,) = name_dimensions(adapter, "KeyBody", ["CutLength"])
    drive_jobs.append((length, '"KeyLength"'))
    volume = (size * size - leg * leg) * spec.LENGTH
    volume_check(adapter, "arbor key", volume, 0.005 * volume)
    force_rebuild(adapter)
    for dimension_name, expression in drive_jobs:
        drive_dimension(adapter, dimension_name, expression)
    force_rebuild(adapter)
    volume_check(adapter, "driven arbor key", volume, 0.005 * volume)

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # The chamfer's leg reads ".010 X 45°": its suffix authored on the part's
    # dimension (build_dt_cone_gear_tl_keyed_arbor's corner limits' form).
    display, _dimension = _named_dimension(adapter, "KeyProfile", "KeyChamfer")
    display = _early_bound(display, "IDisplayDimension")
    display.SetText(2, spec.BOTTOM_CHAMFER_SUFFIX)  # swDimensionTextSuffix
    if str(display.GetText(2) or "") != spec.BOTTOM_CHAMFER_SUFFIX:
        raise RuntimeError("KeyChamfer: its 45° suffix did not persist")
    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature, names in spec.DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature, names)
    apply_drawing_properties(
        adapter, PART_NAME, {"Manufacturing Notes": spec.DRAWING_NOTES}
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

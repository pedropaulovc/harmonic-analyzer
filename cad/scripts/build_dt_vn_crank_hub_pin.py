r"""Build the MHA-DT-VN-59 axial crank-arm-to-hub seam pin.

The cylinder runs on local +Z from the ground outboard face (z = 0) to the kept
factory-chamfered inboard lead-in end (z = ``PIN_LEN``).  In the drive train +Z
is parallel to the crankshaft and the pin sits at six o'clock, half in the arm
and half in the hub-seat seam (MHA-DT-00 step 6D: ground end out, factory
chamfered end leading in).  It is a McMaster-Carr 98381A487 dowel cut to
``AXIAL_PIN_LENGTH``, shorter than the seam is deep.
"""

from __future__ import annotations

import math
import sys

from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _document_units import apply_package_model_units
from _dimensions import drive_dimension, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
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
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from dt_vn_crank_hub_pin_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    FACTORY_CHAMFER_LEN,
    FACTORY_CHAMFER_POINT_DIA,
    PIN_DIA,
    PIN_LEN,
    UNIT,
)


PART_NAME = "dt-vn-crank-hub-pin"
MATERIAL = "Plain Carbon Steel"
PIN_R = PIN_DIA / 2.0
CHAMFER_POINT_R = FACTORY_CHAMFER_POINT_DIA / 2.0
CHAMFER_STEP = PIN_R - CHAMFER_POINT_R
# Chamfer ring volume removed from the nominal cylinder (Pappus about pin axis).
V_CHAMFER = (
    math.pi * (PIN_R - CHAMFER_STEP / 3.0) * CHAMFER_STEP * FACTORY_CHAMFER_LEN
)
V_PIN = math.pi * PIN_R**2 * PIN_LEN - V_CHAMFER


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import RevolveParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, UNIT, label=PART_NAME)
    set_global(adapter, "PinDia", f"{PIN_DIA}mm")
    set_global(adapter, "PinLen", f"{PIN_LEN}mm")
    set_global(adapter, "ChamferPointR", f"{CHAMFER_POINT_R}mm")
    set_global(adapter, "ChamferLen", f"{FACTORY_CHAMFER_LEN}mm")

    # Right-plane sketch maps local +x -> model -Z, so x = 0 is the outboard
    # ground end face (Front Plane) and x = -PIN_LEN is the kept inboard
    # factory-chamfered end.
    pin = SketchDims()
    check("create_sketch pin", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    axis = check(
        "axis centerline", adapter.add_centerline(0.0, 0.0, -PIN_LEN, 0.0)
    )
    chamfer_shoulder_x = -(PIN_LEN - FACTORY_CHAMFER_LEN)
    points = [
        (0.0, 0.0),
        (0.0, PIN_R),
        (chamfer_shoulder_x, PIN_R),
        (-PIN_LEN, CHAMFER_POINT_R),
        (-PIN_LEN, 0.0),
    ]
    lines = add_line_chain(adapter, points)
    set_sketch_direct_db(adapter, False)
    for index, line in enumerate(lines):
        (x0, y0), (x1, y1) = points[index], points[(index + 1) % len(lines)]
        if y0 == y1:
            relation = "horizontal"
        elif x0 == x1:
            relation = "vertical"
        else:
            continue
        check(
            f"pin {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    ground_end, outline, chamfer_line, chamfer_end, _axis_line = lines
    dimension_between(
        adapter,
        f"{ground_end}.end",
        f"{chamfer_end}.start",
        "horizontal_distance",
        PIN_LEN,
        "pin length",
    )
    pin.record("PinLen", '"PinLen"')
    add_diametric_linear_dimension(
        adapter, axis, outline, (chamfer_shoulder_x / 2.0, PIN_R + 4.0), "PinDia"
    )
    pin.record("PinDia", '"PinDia"')
    dimension_between(
        adapter,
        f"{chamfer_end}.start",
        f"{chamfer_end}.end",
        "vertical_distance",
        CHAMFER_POINT_R,
        "factory chamfer point radius",
    )
    pin.record("ChamferPointR", '"ChamferPointR"')
    dimension_between(
        adapter,
        f"{chamfer_line}.start",
        f"{chamfer_line}.end",
        "horizontal_distance",
        FACTORY_CHAMFER_LEN,
        "factory chamfer length",
    )
    pin.record("ChamferLen", '"ChamferLen"')
    anchor_point_to_origin(
        adapter, f"{ground_end}.start", 0.0, 0.0, "pin anchor"
    )
    ensure_fully_defined(adapter, "pin sketch")
    check("exit_sketch pin", adapter.exit_sketch())
    name_last_feature(adapter, "PinProfile")
    drive_jobs = pin.apply(adapter, "PinProfile")
    check("revolve pin", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Pin")
    volume = volume_check(adapter, "axial seam pin", V_PIN, 0.005 * V_PIN)

    name_bore_axis(adapter, "Right Plane", 0.0, "Top Plane", 0.0, "pin axis")
    force_rebuild(adapter)
    for dimension, expression in drive_jobs:
        drive_dimension(adapter, dimension, expression)
    force_rebuild(adapter)
    volume_check(adapter, "driven axial pin", volume, 0.005 * V_PIN)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature, dimensions in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature, dimensions)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    apply_drawing_properties(adapter, PART_NAME, {"Manufacturing Notes": DRAWING_NOTES})
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

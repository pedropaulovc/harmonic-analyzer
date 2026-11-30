r"""Reproduction script: pen hanger alignment pin (MHA-PN-08).

Two plain 1/16 in drill-rod pins cut to length (PIN_LEN = .37 in), bonded
(LOCTITE 638) into match-drilled blind holes in MHA-MG-08 and slip-fitted
through MHA-PN-02's #52 holes at assembly (engineerguy operation video 4/4,
9:30; owner decision 2026-11-29).

Layout: pin axis along local X, centred on the origin (x +-PIN_LEN/2).  The
pin is a Front-plane half-profile revolved about that axis (the
build_dt_pinion_lever_pin idiom), so its diameter and length both import into
the *Front side view (drawing-guidelines.md rule 11, turned parts).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pn_pen_hanger_pin.py
"""

from __future__ import annotations

import math
import sys

from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, set_global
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
from _saved_part_guard import require_saved_drawing_properties
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from pn_pen_hanger_pin_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    ISOMETRIC_VIEW_NOTE,
    PIN_DIA,
    PIN_LEN,
)

PART_NAME = "pn-pen-hanger-pin"
MATERIAL = "Plain Carbon Steel"
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)

PIN_R = PIN_DIA / 2.0
V_PIN = math.pi * PIN_R**2 * PIN_LEN


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import RevolveParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations). The mm suffix is load-bearing (INCH
    # document; the equation manager reads bare numbers in document units).
    set_global(adapter, "PinDia", f"{PIN_DIA}mm")
    set_global(adapter, "PinLen", f"{PIN_LEN}mm")

    half = PIN_LEN / 2.0
    pin = SketchDims()
    check("create_sketch pin", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    axis = check("axis centerline", adapter.add_centerline(-half, 0.0, half, 0.0))
    profile_pts = [(-half, 0.0), (-half, PIN_R), (half, PIN_R), (half, 0.0)]
    profile_lines = add_line_chain(adapter, profile_pts)
    set_sketch_direct_db(adapter, False)
    n = len(profile_lines)
    for i, line in enumerate(profile_lines):
        (_, y1), (_, y2) = profile_pts[i], profile_pts[(i + 1) % n]
        direction = "horizontal" if y1 == y2 else "vertical"
        check(
            f"pin {direction} {line}",
            adapter.add_sketch_constraint(line, None, direction),
        )
    outline = profile_lines[1]
    dimension_between(
        adapter,
        f"{outline}.start",
        f"{outline}.end",
        "horizontal_distance",
        PIN_LEN,
        "pin PinLen",
    )
    pin.record("PinLen", '"PinLen"')
    add_diametric_linear_dimension(
        adapter, axis, outline, (-half / 2.0, PIN_R + 4.0), "PinDia"
    )
    pin.record("PinDia", '"PinDia"')
    start = f"{profile_lines[0]}.start"
    check(
        "pin end on the axis",
        adapter.add_sketch_constraint(start, "origin", "horizontal_points"),
    )
    dimension_between(
        adapter, start, "origin", "horizontal_distance", half, "pin centred on origin"
    )
    pin.record("PinHalfLen", '"PinLen" / 2')
    ensure_fully_defined(adapter, "pin sketch")
    check("exit_sketch pin", adapter.exit_sketch())
    name_last_feature(adapter, "PinProfile")
    drive_jobs = pin.apply(adapter, "PinProfile")
    check("revolve pin", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Pin")
    volume = volume_check(adapter, "pin", V_PIN, 0.005 * V_PIN)
    res = adapter.get_mass_properties()
    com = res.data.center_of_mass
    if com is None or any(abs(c) > 1e-6 for c in com):
        raise RuntimeError(f"pen hanger pin is not centred on its origin (COM {com})")

    # Named pin axis (Axis1, along X).
    name_bore_axis(adapter, "Top Plane", 0.0, "Front Plane", 0.0, "pin axis")

    # Deferred drive equations, then re-check neutrality.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(adapter, "driven pin (equations neutral)", volume, 0.005 * V_PIN)

    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Build MHA-DT-34, the brass ring at the crank end of the handle.

User ruling 2026-09-29 (ch11 p.14/p.15 photographs): the bright ring between
the crank arm and the ebonized grip is a separate brass part.  Owner ruling
2026-12-02 (Q40 B, simplified custom handle): it is a loose ring on the
MHA-DT-32 shoulder, the thrust washer between the oak's nose and the arm:
1/2 in rod as supplied, drilled 3/16 and parted, nothing bonded or skimmed.
Dimensions live in ``dt_crank_handle_ferrule_spec``.

Layout: one revolve about local +X, in the handle's own frame -- the
arm-bearing face at x=0, the nose face at x=LENGTH -- so the drive train
places it with the handle's transform.  Both hole mouths take only the title
block's edge break, so the profile is a plain rectangle.  ``Axis1`` is the
ring axis.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_crank_handle_ferrule.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from dt_crank_handle_ferrule_spec import (
    BORE_DIA,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    ISOMETRIC_VIEW_NOTE,
    LENGTH,
    OUTER_DIA,
)

PART_NAME = "dt-crank-handle-ferrule"
MATERIAL = "Brass"  # the gears' gold; see _appearance.apply_material docstring

OUTER_R = OUTER_DIA / 2.0
BORE_R = BORE_DIA / 2.0
V_FERRULE = math.pi * (OUTER_R**2 - BORE_R**2) * LENGTH


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import RevolveParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    # The mm suffix is load-bearing: the equation manager reads bare numbers in
    # document units (see build_dt_crankshaft).
    for name, value in (
        ("OuterDia", OUTER_DIA),
        ("BoreDia", BORE_DIA),
        ("Length", LENGTH),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Section on the Front plane, revolved about the X axis: arm face -> OD
    # -> nose face -> hole.
    profile = SketchDims()
    check("create_sketch ferrule profile", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    axis = check(
        "ferrule axis centerline",
        adapter.add_centerline(0.0, 0.0, LENGTH, 0.0),
    )
    arm_face, outer, nose_face, bore = add_line_chain(
        adapter,
        [
            (0.0, BORE_R),
            (0.0, OUTER_R),
            (LENGTH, OUTER_R),
            (LENGTH, BORE_R),
        ],
    )
    set_sketch_direct_db(adapter, False)
    check("axis horizontal", adapter.add_sketch_constraint(axis, None, "horizontal"))
    for label, entity, relation in (
        ("arm face", arm_face, "vertical"),
        ("OD", outer, "horizontal"),
        ("nose face", nose_face, "vertical"),
        ("bore", bore, "horizontal"),
    ):
        check(
            f"ferrule {label} {relation}",
            adapter.add_sketch_constraint(entity, None, relation),
        )
    check(
        "axis starts at the origin",
        adapter.add_sketch_constraint(f"{axis}.start", "origin", "coincident"),
    )
    check(
        "arm face on the origin plane",
        adapter.add_sketch_constraint(f"{arm_face}.start", "origin", "vertical_points"),
    )
    # Dimensions in creation order.
    check(
        "axis length",
        adapter.add_sketch_dimension(axis, None, "linear", LENGTH),
    )
    profile.record("AxisLength", '"Length"')
    check(
        "ferrule length",
        adapter.add_sketch_dimension(outer, None, "linear", LENGTH),
    )
    profile.record("Length", '"Length"')
    add_diametric_linear_dimension(
        adapter, axis, outer, (LENGTH / 2.0, OUTER_R + 4.0), "OuterDia"
    )
    profile.record("OuterDia", '"OuterDia"')
    add_diametric_linear_dimension(
        adapter, axis, bore, (LENGTH / 2.0, BORE_R - 2.0), "BoreDia"
    )
    profile.record("BoreDia", '"BoreDia"')
    ensure_fully_defined(adapter, "ferrule profile sketch")
    check("exit_sketch ferrule profile", adapter.exit_sketch())
    name_last_feature(adapter, "FerruleProfile")
    drive_jobs += profile.apply(adapter, "FerruleProfile")
    check("revolve ferrule", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Ferrule")
    volume_check(adapter, "brass ferrule", V_FERRULE, 0.005 * V_FERRULE)

    name_bore_axis(adapter, "Front Plane", 0.0, "Top Plane", 0.0, "ferrule axis")

    force_rebuild(adapter)
    for dimension, expression in drive_jobs:
        drive_dimension(adapter, dimension, expression)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven brass ferrule (equations neutral)", V_FERRULE, 0.005 * V_FERRULE
    )

    # The hole is the 3/16 drill's, the OD the rod as supplied; the length is
    # one of the three printed lengths that set the handle's end play.
    apply_material(adapter, MATERIAL)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    report_mass_properties(adapter)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {"Isometric View Note": ISOMETRIC_VIEW_NOTE},
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

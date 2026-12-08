r"""Build MHA-DT-18 pinion pivot block (book ch. 25; qty 2).

Black-finished rectangular steel base block anchoring one end of the pinion
swing rig (p. 68), cross-bored for the two parallel Ø6.35 rods: strap torque
shaft (east bore) and lever lift rod (west bore).

Layout (U28, 2026-09-23): pivot bore at origin; lift bore at
(-LIFT_BORE_SPACING, +LIFT_BORE_RISE); two hold-down holes straddle the pivot
bore at +-SCREW_HALF_SPACING (lift | screw | pivot | screw). Both bores run
along Z, z = 0..BLOCK_DEPTH.

Dimensions: ``cad/DIMENSIONS.md`` "Chapter 25". Nominal geometry comes from
``dt_pinion_pivot_block_spec`` (shared with ``draw_dt_pinion_pivot_block.py``).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_pinion_pivot_block.py
"""

from __future__ import annotations

import math
import sys

from _appearance import PANEL_BLACK, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import SketchDims, add_line_chain, ensure_fully_defined
from _sketch_chains import define_rectilinear_chain
from _sketch_circle import define_circle
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _document_units import apply_package_model_units
from _drawing_precision import apply_drawing_precision
from _part_properties import part_drawing_unit
from _hole_spec import blind_cut_dia_mm
from _holes import wizard_holes
from _part_pmi import author_part_pmi
from _saved_part_guard import require_saved_drawing_properties
from dt_pinion_pivot_block_spec import (
    BLOCK_DEPTH,
    BLOCK_EAST,
    BLOCK_HEIGHT,
    BLOCK_WEST,
    BLOCK_WIDTH,
    LIFT_BORE_DIA,
    PIVOT_BORE_DIA,
    BORE_UP,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    ISOMETRIC_VIEW_NOTE,
    LIFT_BORE_RISE,
    LIFT_BORE_SPACING,
    SCREW_HOLE_SPEC,
    SCREW_HALF_SPACING,
    SURFACE_FINISHES,
)

PART_NAME = "dt-pinion-pivot-block"
MATERIAL = "Plain Carbon Steel"  # black-finished steel block (p.68)
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)

# Slotted-screw pass-throughs use the part-owned normal #8 clearance fit for
# the exact Ø4.1656 stock major diameter. The base receivers remain separate
# native #8-32 tapped seats.


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Global variables (Tools > Equations). Keep the mm suffix because the
    # document is in inches.
    set_global(adapter, "BlockWidth", f"{BLOCK_WIDTH}mm")
    set_global(adapter, "BlockHeight", f"{BLOCK_HEIGHT}mm")
    set_global(adapter, "BlockDepth", f"{BLOCK_DEPTH}mm")
    set_global(adapter, "BoreUp", f"{BORE_UP}mm")
    set_global(adapter, "PivotBore", f"{PIVOT_BORE_DIA}mm")
    set_global(adapter, "LiftBore", f"{LIFT_BORE_DIA}mm")
    set_global(adapter, "BlockEast", f"{BLOCK_EAST}mm")
    set_global(adapter, "LiftBoreSpacing", f"{LIFT_BORE_SPACING}mm")
    set_global(adapter, "LiftBoreRise", f"{LIFT_BORE_RISE}mm")
    set_global(adapter, "ScrewHalfSpacing", f"{SCREW_HALF_SPACING}mm")
    # Hole diameter is owned by the native #8 normal-clearance HoleSpec; only
    # the two placement stations remain editable globals.

    drive_jobs: list[tuple[str, str]] = []

    # Block outline and both bores in one sketch for a single extrude;
    # add_line_chain and define_circle suppress sketch inference internally.
    block = SketchDims()
    check("create_sketch block", adapter.create_sketch("Front"))
    block_rect = [
        (-BLOCK_WEST, -BORE_UP),
        (BLOCK_EAST, -BORE_UP),
        (BLOCK_EAST, BLOCK_HEIGHT - BORE_UP),
        (-BLOCK_WEST, BLOCK_HEIGHT - BORE_UP),
    ]
    entities = add_line_chain(adapter, block_rect)
    # Pivot bore at origin (diameter only); lift bore carries spacing and rise dims.
    define_circle(
        adapter,
        0.0,
        0.0,
        PIVOT_BORE_DIA / 2.0,
        "pivot bore",
        dims=block,
        names=(None, None, "PivotBoreDia"),
        drives=(None, None, '"PivotBore"'),
    )
    define_circle(
        adapter,
        -LIFT_BORE_SPACING,
        LIFT_BORE_RISE,
        LIFT_BORE_DIA / 2.0,
        "lift bore",
        dims=block,
        names=("LiftBoreX", "LiftBoreCz", "LiftBoreDia"),
        drives=('"LiftBoreSpacing"', '"LiftBoreRise"', '"LiftBore"'),
    )
    # Rectangle anchored at vertex 0 (-BLOCK_WEST, -BORE_UP): the width (X
    # span) and height (Y span) segment dims, then the two anchor dims (absolute
    # distances to the origin, so AnchorX = BLOCK_WEST and AnchorZ = BORE_UP).
    define_rectilinear_chain(
        adapter,
        entities,
        block_rect,
        label="block",
        dims=block,
        names=["BlockWidth", "BlockHeight", "AnchorX", "AnchorZ"],
        drives=[
            '"BlockWidth"',
            '"BlockHeight"',
            '"BlockWidth" - "BlockEast"',
            '"BoreUp"',
        ],
    )
    ensure_fully_defined(adapter, "block sketch")
    check("exit_sketch block", adapter.exit_sketch())
    name_last_feature(adapter, "BlockProfile")
    drive_jobs += block.apply(adapter, "BlockProfile")
    check(
        "extrude block",
        adapter.create_extrusion(ExtrusionParameters(depth=BLOCK_DEPTH)),
    )
    name_last_feature(adapter, "Block")
    depth_dim = name_dimensions(adapter, "Block", ["Depth"])
    drive_jobs += [(depth_dim[0], '"BlockDepth"')]
    area = (
        BLOCK_WIDTH * BLOCK_HEIGHT
        - math.pi * (PIVOT_BORE_DIA / 2.0) ** 2
        - math.pi * (LIFT_BORE_DIA / 2.0) ** 2
    )
    expected = area * BLOCK_DEPTH
    volume_check(adapter, "block", expected, 0.005 * expected)

    # Two vertical hold-down holes: one native #8 normal-clearance Hole Wizard
    # feature (2 through-all instances) from the flat bottom face. Top sketch
    # maps (u, v) -> (X, -Z), so v = -BLOCK_DEPTH/2 is model z = +BLOCK_DEPTH/2.
    screw_dia = blind_cut_dia_mm(SCREW_HOLE_SPEC)
    screw_cut = wizard_holes(
        adapter,
        SCREW_HOLE_SPEC,
        [
            [SCREW_HALF_SPACING, -BORE_UP, BLOCK_DEPTH / 2.0],
            [-SCREW_HALF_SPACING, -BORE_UP, BLOCK_DEPTH / 2.0],
        ],
        (0.0, -1.0, 0.0),
        "hold-down screw holes (#8 normal clearance)",
        name="ScrewHoles",
        placement_dims=[
            (("ScrewEastX", '"ScrewHalfSpacing"'), ("ScrewEastZ", '"BlockDepth" / 2')),
            (("ScrewWestX", '"ScrewHalfSpacing"'), ("ScrewWestZ", '"BlockDepth" / 2')),
        ],
    )
    drive_jobs += screw_cut.placement_drive_jobs
    v_holes = 2.0 * math.pi * (screw_dia / 2.0) ** 2 * BLOCK_HEIGHT
    expected -= v_holes
    volume_check(adapter, "screw holes", expected, 0.02 * v_holes)

    # Named lift-bore axis (Axis1) for the assembly lift-rod revolute (PR8).
    lift_axis = name_bore_axis(
        adapter,
        "Right Plane",
        -LIFT_BORE_SPACING,
        "Top Plane",
        LIFT_BORE_RISE,
        "lift bore",
    )
    _blank_ref_geometry(adapter, "Plane1", "PLANE")
    _blank_ref_geometry(adapter, "Plane2", "PLANE")
    _blank_ref_geometry(adapter, lift_axis, "AXIS")

    # Apply deferred equations and verify volume is unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven block (equations neutral)", expected, 0.005 * expected
    )

    # Mark drawing dimensions and precision. Neither bore carries a band:
    # pivot bore prints the .251 reamer size, lift bore prints F drill (fit audit Q12, F26).
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, PANEL_BLACK)
    report_mass_properties(adapter)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter, PART_NAME, {"Isometric View Note": ISOMETRIC_VIEW_NOTE}
    )
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


def _blank_ref_geometry(adapter, name: str, kind: str) -> None:
    """Keep construction planes and axes out of saved renders."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = adapter.currentModel
    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(
        name,
        kind,
        0,
        0,
        0,
        False,
        0,
        null_callout(),
        0,
    ):
        raise RuntimeError(f"cannot select {name!r} to hide reference geometry")
    model.BlankRefGeom()
    model.ClearSelection2(True)


if __name__ == "__main__":
    sys.exit(run_build(build))

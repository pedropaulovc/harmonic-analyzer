r"""Reproduction script: platen guide lock plate (book ch. 22, pp. 54-55; 4 used).

Screwed to the backs of the two platen guide rails (2 per rail), each plate
bridges behind the support bar to retain the hanging platen: one long edge
carries the 2 screw holes on the guide rail, and the other cantilevers behind
the bar.

Layout: width along +X, height along +Y from the origin corner, thickness along
+Z; y = 0 is the guide-side edge (screw holes .155 above it), with rounded plan
corners. Bottom-rail plates mount as authored and reach up onto the bar;
top-rail plates rotate Rz180 in the assembly and hang down over the bar.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_guide_lock.py
"""

from __future__ import annotations

import math
import sys

from _appearance import PANEL_BLACK, apply_color, apply_material
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import SketchDims, add_line_chain, ensure_fully_defined
from _sketch_chains import define_rectilinear_chain
from _drawing_precision import apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _hole_spec import blind_cut_dia_mm
from _holes import wizard_holes
from _limit_tolerance import set_limits
from pd_guide_lock_spec import (
    CORNER_R,
    CORNER_R_LIMITS,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    HOLE_SPEC,
    HOLE_XY,
    ISOMETRIC_VIEW_NOTE,
    LOCK_HEIGHT,
    LOCK_THICK,
    LOCK_WIDTH,
    UNIT,
)
from pd_vn_guide_lock_screw_spec import SHANK_DIA as LOCK_SCREW_SHANK_DIA

PART_NAME = "pd-guide-lock"
MATERIAL = "Plain Carbon Steel"

# Shared dimensions live in pd_guide_lock_spec.py (re-exported for
# build_pd_paper_drive_assembly). One .45 plate fits both rails (user ruling
# 2026-10-11): R9-59 lip + .29 rail + overlap behind the bar (~2.4 mm bottom,
# ~3.9 mm top; 2026-07-07 field report noted earlier 12 mm / 15.65 mm heights
# under- or over-lapped). Stock 91792A108 pan-head screws (MHA-PD-VN-60, R9-31,
# R9-48) pass through the 1/16 plates via 1/8 transfer-drilled holes (R9-49;
# pd_vn_guide_lock_screw_spec.LOCK_SET_OFFSET) into the guide's #4-40 taps.
HOLE_DIA = blind_cut_dia_mm(HOLE_SPEC)
if HOLE_DIA < LOCK_SCREW_SHANK_DIA:
    raise AssertionError("stock guide-lock screw shank does not clear the guide lock")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Global variables (Tools > Equations); explicit mm suffix required in an
    # inch document because bare numbers parse as inches.
    set_global(adapter, "LockWidth", f"{LOCK_WIDTH}mm")
    set_global(adapter, "LockHeight", f"{LOCK_HEIGHT}mm")
    set_global(adapter, "LockThick", f"{LOCK_THICK}mm")
    set_global(adapter, "LockHoleX1", f"{HOLE_XY[0][0]}mm")
    set_global(adapter, "LockHoleX2", f"{HOLE_XY[1][0]}mm")
    set_global(adapter, "LockHoleY", f"{HOLE_XY[0][1]}mm")
    set_global(adapter, "LockCornerR", f"{CORNER_R}mm")

    drive_jobs: list[tuple[str, str]] = []

    outline = SketchDims()
    check("create_sketch outline", adapter.create_sketch("Front"))
    rect = [
        (0.0, 0.0),
        (LOCK_WIDTH, 0.0),
        (LOCK_WIDTH, LOCK_HEIGHT),
        (0.0, LOCK_HEIGHT),
    ]
    lines = add_line_chain(adapter, rect)
    define_rectilinear_chain(
        adapter,
        lines,
        rect,
        label="lock outline",
        dims=outline,
        names=["Width", "Height"],
        drives=['"LockWidth"', '"LockHeight"'],
    )
    ensure_fully_defined(adapter, "lock outline")
    check("exit_sketch outline", adapter.exit_sketch())
    name_last_feature(adapter, "LockProfile")
    drive_jobs += outline.apply(adapter, "LockProfile")
    check(
        "extrude lock",
        adapter.create_extrusion(ExtrusionParameters(depth=LOCK_THICK)),
    )
    name_last_feature(adapter, "Lock")
    depth_dim = name_dimensions(adapter, "Lock", ["Depth"])
    drive_jobs += [(depth_dim[0], '"LockThick"')]
    v_plate = LOCK_WIDTH * LOCK_HEIGHT * LOCK_THICK
    volume_check(adapter, "lock plate", v_plate, 0.005 * v_plate)

    # Single Hole Wizard 1/8 through-drill feature (2 holes) from front face (z=0),
    # dimensioned from the origin corner; second hole's Y is omitted on the sheet.
    hole_dia = HOLE_DIA
    if HOLE_XY[0][1] != HOLE_XY[1][1]:
        raise AssertionError("the guide-lock screw holes must share one Y station")
    holes = wizard_holes(
        adapter,
        HOLE_SPEC,
        [[x, y, 0.0] for x, y in HOLE_XY],
        (0.0, 0.0, -1.0),
        "guide-lock screw holes (1/8 drill)",
        name="ScrewHoles",
        placement_dims=[
            (("Hole1X", '"LockHoleX1"'), ("Hole1Y", '"LockHoleY"')),
            (("Hole2X", '"LockHoleX2"'), ("Hole2Y", '"LockHoleY"')),
        ],
    )
    drive_jobs += holes.placement_drive_jobs
    v_holes = len(HOLE_XY) * math.pi * (hole_dia / 2.0) ** 2 * LOCK_THICK
    v_final = v_plate - v_holes
    volume_check(adapter, "lock with holes", v_final, 0.005 * v_plate)

    # Corner fillets last (pd_guide_lock_spec.CORNER_R). Split the top-right
    # edge into "Corners" so the imported 4X radius leader attaches there instead
    # of the bottom-left arc crossing hole 1 (farm run 20261012T061737079Z).
    # "OtherCorners" fillets the remaining three edges from the same LockCornerR.
    corner_features = (
        ("Corners", "CornerR", ((LOCK_WIDTH, LOCK_HEIGHT),)),
        (
            "OtherCorners",
            "OtherCornerR",
            ((0.0, 0.0), (LOCK_WIDTH, 0.0), (0.0, LOCK_HEIGHT)),
        ),
    )
    for feature, dimension, corners in corner_features:
        edges = [[x, y, LOCK_THICK / 2.0] for x, y in corners]
        check(f"fillet {feature}", adapter.add_fillet(CORNER_R, edges))
        name_last_feature(adapter, feature)
        corner_dim = name_dimensions(adapter, feature, [dimension])
        drive_jobs.append((corner_dim[0], '"LockCornerR"'))
        v_corners = (
            len(corners) * (CORNER_R**2 - math.pi * CORNER_R**2 / 4.0) * LOCK_THICK
        )
        v_final -= v_corners
        volume_check(adapter, f"lock with {feature}", v_final, 0.1 * v_corners)

    # Apply deferred equations and confirm volume is unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven lock (equations neutral)", v_final, 0.005 * v_plate
    )

    # Drawing precision and marks (drawing-simplicity-policy.md). Hole
    # coordinates use title-block .XXX (transferred from guide taps,
    # pd_guide_lock_spec.HOLE_PLACEMENT_BAND); sheet thickness prints as stock
    # REF (#290); the 4X corner R its Haas-leaf limits about the 5/64 model
    # (pd_guide_lock_spec.CORNER_R_LIMITS; R52 option B after the owner's
    # 2026-12-20 ask to fit the Haas gauge, #4171/#2144).
    set_limits(
        adapter,
        "Corners",
        "CornerR",
        limits=CORNER_R_LIMITS,
        places=DRAWING_PRECISION["Corners"]["CornerR"],
        display_unit=UNIT,
    )
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, PANEL_BLACK)
    report_mass_properties(adapter)
    apply_drawing_properties(
        adapter, PART_NAME, {"Isometric View Note": ISOMETRIC_VIEW_NOTE}
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

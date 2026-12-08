r"""Pinion-pivot-block dimensional contract shared by ``build_dt_pinion_pivot_block.py``
and ``draw_dt_pinion_pivot_block.py``.

Pure data with no SolidWorks/COM imports: nominal geometry (re-exported from
``dt_pinion_pivot_block_geometry``), derived spans for view layout, and
marked-to-kept dimension names.

Because both scripts import this file while the drawing avoids importing the
build script, ``module_deps_of`` folds spec edits into both recipe digests,
pure build-logic edits skip drawing rebuilds when the ``.SLDPRT`` is unchanged,
and geometry changes re-trigger the drawing through its ``.SLDPRT`` ``file_dep``.

``test_dt_pinion_pivot_block_drawing.py`` verifies offline that the part marks
and the drawing keeps the exact ``DRAWING_DIMENSIONS`` set.
"""

from __future__ import annotations

import _config
from _gtol_cylinder import CylinderFace
from _surface_finish import MACHINED_UM, SurfaceFinishControl

# Nominal geometry lives in dt_pinion_pivot_block_geometry (shared with the
# assembly and the base); this contract re-exports it for the part and sheet.
from dt_pinion_pivot_block_geometry import (
    BLOCK_EAST as BLOCK_EAST,
    BLOCK_WEST as BLOCK_WEST,
    BLOCK_WIDTH as BLOCK_WIDTH,
    BLOCK_HEIGHT as BLOCK_HEIGHT,
    BLOCK_DEPTH as BLOCK_DEPTH,
    BLOCK_DEPTH_PLACES as BLOCK_DEPTH_PLACES,
    BORE_UP as BORE_UP,
    LIFT_BORE_DIA as LIFT_BORE_DIA,
    PIVOT_BORE_DIA as PIVOT_BORE_DIA,
    LIFT_BORE_SPACING as LIFT_BORE_SPACING,
    LIFT_BORE_RISE as LIFT_BORE_RISE,
    SCREW_HALF_SPACING as SCREW_HALF_SPACING,
    SCREW_HOLE_SPEC as SCREW_HOLE_SPEC,
    SCREW_HOLE_DIA as SCREW_HOLE_DIA,
    BLOCK_TOP_Y as BLOCK_TOP_Y,
    BLOCK_BOTTOM_Y as BLOCK_BOTTOM_Y,
    FRONT_BBOX_CX as FRONT_BBOX_CX,
    FRONT_BBOX_CY as FRONT_BBOX_CY,
    SCREW_SPACING as SCREW_SPACING,
    UNIT as UNIT,
)

# Neither bore prints a band. Pivot bore takes a .2510 reamer with MHA-DT-19 as
# gauge (owner ruling 2026-11-24, fit audit Q12 option B); lift bore is drilled
# F for MHA-DT-17 to turn freely (fit audit F26). Unprinted analysis bands for
# stack checks (upper, lower deviations).
PIVOT_BORE_BAND = (0.0127, 0.0)  # analysis, .2510 reamer: .2510-.2515
LIFT_BORE_BAND = (0.1016, 0.0)  # analysis, F drill: .257-.261

# Running bores for MHA-DT-19 and MHA-DT-17 (rule 6; Main MHA-DT-18 eye pass).
# Selectors match each diameter; lift bore sits LIFT_BORE_SPACING west.
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "pivot_bore",
        MACHINED_UM,
        CylinderFace(PIVOT_BORE_DIA),
        display_unit=UNIT,
    ),
    SurfaceFinishControl(
        "lift_bore",
        MACHINED_UM,
        CylinderFace(LIFT_BORE_DIA, contains_x_mm=-LIFT_BORE_SPACING),
        display_unit=UNIT,
    ),
)

# Marked-dimension contract: feature -> parametric dimension names shown on the
# print. build_dt_pinion_pivot_block marks these; draw_dt_pinion_pivot_block
# keeps their union across per-view keep maps, verified offline.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BlockProfile": {
        "BlockWidth",
        "BlockHeight",
        "AnchorX",
        "AnchorZ",
        "PivotBoreDia",
        "LiftBoreX",
        "LiftBoreCz",
        "LiftBoreDia",
    },
    "Block": {"Depth"},
}

# Model-authored decimal places (#290 inch sheet):
# - 3 places: PivotBoreDia (the .251 reamer's size; rule 4 form 3 prints the
#   reamer and no band), LiftBoreDia (F drill .257), LiftBoreX and LiftBoreCz
#   (cam park-gap closure).
# - 2 places: BlockWidth, BlockHeight, AnchorX, Depth (BLOCK_DEPTH_PLACES),
#   and AnchorZ (.66; lifts the whole rig together, .010 moves engaged mesh
#   center by ~1% of that, ~0.0001 in).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BlockProfile": {
        "BlockWidth": 2,
        "BlockHeight": 2,
        "AnchorX": 2,
        "AnchorZ": 2,
        "PivotBoreDia": 3,
        "LiftBoreX": 3,
        "LiftBoreCz": 3,
        "LiftBoreDia": 3,
    },
    "Block": {"Depth": BLOCK_DEPTH_PLACES},
}
if {f: set(d) for f, d in DRAWING_PRECISION.items()} != DRAWING_DIMENSIONS:
    raise AssertionError("every marked dimension must state its decimal places")

# The #8 clearance Hole Wizard callout prints its drill size at the inch
# sheet's .XXX (#290).
SCREW_HOLE_CALLOUT_PRECISION = 3


def _registry_mate(row: dict) -> tuple[str, str]:
    """A mating part as its own sheet names it: number, then title in capitals."""
    return str(row["number"]), str(row["title"]).upper()


# Each bore's mate is named from the registry, so the callout cannot drift
# from that part's own title block (Main, pc-r7 eye pass: the note said
# "TORQUE SHAFT" where MHA-DT-19's title reads PINION PIVOT SHAFT).  Each row is
# read by its literal name so the drawing's config deps carry those two rows
# (a computed name reads as the part's own row only).
PIVOT_SHAFT_MATE = _registry_mate(_config.parts("dt-pinion-pivot-shaft"))
LIFT_ROD_MATE = _registry_mate(_config.parts("dt-pinion-lift-rod"))

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 2:1"

r"""Rocker strap (MHA-CH-13) drawing-only data: the marked-dimension and
precision contract, the callouts, and the isometric label the part build
stamps into the SLDPRT.

Kept out of ``ch_rocker_strap_spec`` (the ``ch_rocker_arm_notes`` split).
Imported ONLY by ``build_ch_rocker_strap``, ``draw_ch_rocker_strap`` and the
offline test. The fork fit's wording is the finished part's
(``ch_rocker_arm_notes``), so the two prints name that mate alike.
"""

from __future__ import annotations

from _printed_tolerance import printed_band_mm
from ch_rocker_arm_notes import (
    DEFAULT_DRAWING_PRECISION,
    STRAP_FIT_CALLOUT,
    TOP_EDGE_CHAMFER_CALLOUT,
)
from ch_rocker_arm_spec import HUB_COAXIALITY_DIA
from ch_rocker_hub_fit import BOND_CLEARANCE
from ch_rocker_strap_spec import HUB_NUMBER, ROCKER_NUMBER, UNIT

__all__ = [
    "DIMENSION_CALLOUTS",
    "DRAWING_DIMENSIONS",
    "DRAWING_PRECISION",
    "DRAWING_PRECISION_BY_NAME",
    "DRAWING_NOTES",
    "HOLE_CALLOUT",
    "ISOMETRIC_VIEW_NOTE",
    "REF_HOLE_BELOW_PREFIX",
    "REF_HOLE_MATE_CALLOUT",
    "STRAP_FIT_CALLOUT",
    "TOP_EDGE_CHAMFER_CALLOUT",
    "TIP_LAND_ANGLE_PREFIX",
    "TIP_LAND_PREFIX",
]

# --- Drawing contract (drawing-simplicity-policy.md `How the repository
# implements the guidelines`: the PART owns places and bands). One sketch,
# ``StrapProfile``, carries the outline and the hub hole, and every printed
# location runs from the hub hole's centre (rule 10: from a real feature):
# the top edge's height over it and the bottom edge's depth under it, each
# +/- the arc-system zone's half -- the finished part's bands -- both on the
# hole's vertical centreline, the symmetry axis both arcs' centres lie on;
# both tip lands' and both taper feet's offsets, each arc's radius, the
# tip land and its angle from the hole's vertical centreline (the lands are
# radial to the arcs' centre, which is off the sheet). The thickness is the
# ``Strap`` extrude's depth, on the end view.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "StrapProfile": {
        "HoleDia",
        "TopAbovePivot",
        "BottomBelowPivot",
        "TopRadius",
        "BottomRadius",
        "TailTipX",
        "RodTipX",
        "BottomTailX",
        "BottomRodX",
        "RodTipLen",
        "TipLandAngle",
    },
    "Strap": {"StrapThickness"},
    # The three #47 holes, from the hub hole (the HoleReference sketch): the
    # finished MHA-CH-06's own rod-pin hole and two reference holes.
    "HoleReference": {
        "RefHoleLeftX",
        "RefHoleRightX",
        "RefHoleBelowHub",
        "RodHoleX",
        "RodHoleAboveHub",
    },
}
# The hole at three places, the .400 reamer's size, no band (drawing-guidelines
# rule 3: a fourth place would read as a .0001 requirement); the thickness at three with
# its band; both edges at three with their bilateral bands, the .325 and .305
# the finished MHA-CH-06 prints (at two places each rounds .005 off and
# shifts its limits that far off the rocker's profile zone); the radii at
# one (noncritical sizes: each edge is held at the centreline by its own
# height, and a .1 radius error moves the 5.76 half-chord's sagitta .002);
# the offsets and the land at two (the title block's .XX); the land angle at
# one, under the title block's angular +/-1 deg. The reference holes at three:
# drilled from the hub hole, whose place against the hub's bore the bond and
# the hub's own position zone move by up to .0035, they must still land in
# MHA-CH-06's .XX (REF_HOLE_ARM_SPARE below). The rod-pin hole at three with
# its own +/-.002 (ch_rocker_strap_spec.ROD_HOLE_LOCATION_BAND).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "StrapProfile": {
        "HoleDia": 3,
        "TopAbovePivot": 3,
        "BottomBelowPivot": 3,
        "TopRadius": 1,
        "BottomRadius": 1,
        "TailTipX": 2,
        "RodTipX": 2,
        "BottomTailX": 2,
        "BottomRodX": 2,
        "RodTipLen": 2,
        "TipLandAngle": 1,
    },
    "Strap": {"StrapThickness": 3},
    "HoleReference": {
        "RefHoleLeftX": 3,
        "RefHoleRightX": 3,
        "RefHoleBelowHub": 3,
        "RodHoleX": 3,
        "RodHoleAboveHub": 3,
    },
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: decimals
    for dimensions in DRAWING_PRECISION.values()
    for name, decimals in dimensions.items()
}
if {name for names in DRAWING_DIMENSIONS.values() for name in names} != set(
    DRAWING_PRECISION_BY_NAME
):
    raise AssertionError("every marked strap dimension needs authored places")

# What the finished arm's .XX coordinate from its bore leaves over this sheet's
# .XXX from the hub hole, the bonded hub's sideways play (radial) and half the
# hub O.D.'s position zone about the bore.
REF_HOLE_ARM_SPARE = (
    printed_band_mm(DEFAULT_DRAWING_PRECISION, unit=UNIT)
    - max(
        printed_band_mm(DRAWING_PRECISION_BY_NAME[name], unit=UNIT)
        for name in ("RefHoleBelowHub", "RefHoleLeftX", "RefHoleRightX")
    )
    - BOND_CLEARANCE[1] / 2.0
    - HUB_COAXIALITY_DIA / 2.0
)
if REF_HOLE_ARM_SPARE < 0.0:
    raise AssertionError("the strap's reference holes can leave MHA-CH-06's band")
# Both reference holes lie the same distance under the hub hole.
REF_HOLE_BELOW_PREFIX = "2X "
# Under their callout, the drawing the three places serve (rule
# dwg.spec.decimal-places): the arm's sheet locates the same holes from its bore.
REF_HOLE_MATE_CALLOUT = f"POSITION SETS {ROCKER_NUMBER} HOLES"

# Both lands print as one 2X (the J land is the K land's mirror), and so does
# their angle.
TIP_LAND_PREFIX = "2X "
TIP_LAND_ANGLE_PREFIX = "2X "

# drawing-guidelines.md rule 4: the hole is reamed with the .4000 reamer and
# prints that size with no band; the hub MHA-CH-12 is turned to slide into it
# and bonded (owner ruling 2026-11-24, fit audit question 2), so the
# clearance is the hub sheet's acceptance, printed there once, and this sheet
# names the hub and says it is made to this hole. The hole's two edges stay
# sharp, overriding the title block's edge break for this hole only (a break
# would leave a ring groove round the bonded hub's root, where MHA-CH-06
# prints the hub-to-strap root as a MAX radius): a short requirement written
# at its leader (rule 7). Below rows (an ABOVE-compartment line break never
# prints).
HOLE_EDGE_CALLOUT = "BOTH EDGES SHARP, NO BURR"
HOLE_CALLOUT = f"REAM THRU\n{HUB_NUMBER} IS TURNED TO THIS HOLE\n{HOLE_EDGE_CALLOUT}"
# A location dimension carries its value and band only (rule 7), and each
# arc prints its own radius (rule 26: no "concentric" or "centre above"
# sentence), so only the sizes carry words.
# The top arc's two edges take MHA-CH-06's .02 X 45° chamfers
# (ch_rocker_arm_notes.TOP_EDGE_CHAMFER, owner audit 2026-11-29): the
# MHA-CH-01 foot notch's roof seats on that edge, clear of its R.005 MAX
# roots. The size rides under the arc's radius.
DIMENSION_CALLOUTS: dict[str, str] = {
    "HoleDia": HOLE_CALLOUT,
    "StrapThickness": STRAP_FIT_CALLOUT,
    "TopRadius": TOP_EDGE_CHAMFER_CALLOUT,
}

# The sheet prints no manufacturing note (drawing-guidelines.md rule 7: every
# requirement here is a dimension, its band or its callout), so the feature
# manifest's notes (export_features) are empty, as dt_cone_pivot_post_spec's.
DRAWING_NOTES = ""

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:2"

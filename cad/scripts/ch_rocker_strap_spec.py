r"""Rocker strap (MHA-CH-13): the flat strap of the built-up rocker arm.

PURE DATA, no SolidWorks/COM imports. MHA-CH-06 may be built up
(``ch_rocker_arm_notes.BUILT_UP_PERMISSION_NOTE``): the turned hub MHA-CH-12
is bonded into this strap's Ø.400 reamed hole (``ch_rocker_hub_fit``). The
strap's outline, faces, thickness and three #47 holes (the rod-pin hole and
the two reference holes) are FINISHED here and never cut again (owner ruling
2026-12-21, #4725): joining adds only the hub and its bore.

Frame: the MHA-CH-06 frame, so every value below is the finished part's own
(``ch_rocker_arm_spec``): origin on the mirror axis at the book bottom edge
(``_rocker_interface``), +X the rod side, the hub hole on the mirror axis
PIVOT_MID_Y up, the arcs' shared centre CENTER_Y up. Nothing here is a new
number.
"""

from __future__ import annotations

import math

from _rocker_interface import (
    ARM_DEPTH,
    CENTER_Y,
    CURVE_RADIUS,
    PIVOT_MID_Y,
    R_BOTTOM,
    ROD_HOLE_X,
    ROD_HOLE_Y,
)
from ch_rocker_arm_spec import (
    ARM_THICKNESS,
    ARM_THICKNESS_BAND,
    BOT_END_X,
    BOTTOM_EDGE_BAND,
    BOTTOM_EDGE_BELOW_PIVOT,
    GEOMETRIC_TOLERANCES_MM,
    HUB_COAXIALITY_DIA,
    HUB_DIA,
    R_TOP,
    ROD_TIP_X,
    TIP_FACE,
    TOP_EDGE_ABOVE_PIVOT,
    TOP_EDGE_BAND,
    TOP_END_X,
    TOP_END_Y,
    _ALPHA_BOT,
    _ALPHA_TOP,
)
from ch_rocker_hub_fit import BOND_CLEARANCE

__all__ = [
    "ARM_DEPTH",
    "ARM_THICKNESS",
    "ARM_THICKNESS_BAND",
    "BOTTOM_EDGE_BAND",
    "BOTTOM_EDGE_BELOW_PIVOT",
    "BOT_END_X",
    "BOT_END_Y",
    "CENTER_Y",
    "CURVE_RADIUS",
    "DRAWING_REFERENCE_PRECISION",
    "HOLE_DIA",
    "HUB_NUMBER",
    "NUMBER",
    "PIVOT_MID_Y",
    "R_BOTTOM",
    "R_TOP",
    "ROCKER_NUMBER",
    "ROD_HOLE_ABOVE_PIVOT",
    "ROD_HOLE_LOCATION_BAND",
    "ROD_HOLE_X",
    "ROD_HOLE_Y",
    "ROD_TIP_X",
    "ROD_TIP_Y",
    "TIP_FACE",
    "TOP_EDGE_ABOVE_PIVOT",
    "TOP_EDGE_BAND",
    "TOP_END_X",
    "TOP_END_Y",
    "UNIT",
    "strap_area",
]

NUMBER = "MHA-CH-13"
HUB_NUMBER = "MHA-CH-12"
ROCKER_NUMBER = "MHA-CH-06"

# #290: the registry row's drawing_unit (in) is this sheet's unit.
UNIT = "in"

# The hub hole: the finished hub O.D.'s nominal, reamed (ch_rocker_hub_fit).
HOLE_DIA = HUB_DIA

# The rod-pin hole's place from the hub hole (the reference holes' is
# ch_rocker_arm_spec's), each axis to its own +/-.002: MHA-CH-06 allows the
# pin .007 from its bore, half its Ø.014 zone, and the bonded hub takes part
# of it first, half its greatest play in this hole and half its O.D.'s own
# zone about the bore.
ROD_HOLE_ABOVE_PIVOT = ROD_HOLE_Y - PIVOT_MID_Y  # 8.456, .333
ROD_HOLE_LOCATION_BAND = (0.0508, -0.0508)  # (upper, lower) deviations, +/-.002
# How far the hub's bore may lie from the hub hole's centre once bonded.
BORE_OFF_HUB_HOLE = BOND_CLEARANCE[1] / 2.0 + HUB_COAXIALITY_DIA / 2.0
ROD_PIN_ZONE_SPARE = (
    GEOMETRIC_TOLERANCES_MM["rod-pin hole position"] / 2.0
    - math.hypot(ROD_HOLE_LOCATION_BAND[0], ROD_HOLE_LOCATION_BAND[0])
    - BORE_OFF_HUB_HOLE
)
if ROD_PIN_ZONE_SPARE < 0.0:
    raise AssertionError("the strap's rod-pin hole can leave MHA-CH-06's zone")
# MHA-CH-06 holds its arcs to a profile zone read from the bore (A) and the
# rod pin (C). With both off across the strap by the most above, that line
# turns, and the outline seen from it stands off furthest at the tip away
# from the pin. This is what half the zone then leaves the outline's own
# error there (it is .0005: the first arm's arcs are checked from both holes).
ARC_ZONE_LEFT_FOR_OUTLINE = (
    GEOMETRIC_TOLERANCES_MM["top edge surface profile"] / 2.0
    - BORE_OFF_HUB_HOLE
    - (BORE_OFF_HUB_HOLE + ROD_HOLE_LOCATION_BAND[0]) * ROD_TIP_X / ROD_HOLE_X
)
if ARC_ZONE_LEFT_FOR_OUTLINE < 0.0:
    raise AssertionError("the strap's holes alone can turn MHA-CH-06's arcs out of their zone")

# The bottom edge's depth under the hole, on the mirror axis -- the
# finished part's lower profile (draw_ch_rocker_arm: the arc-system zone,
# equal-bilateral about the mid-zone nominal) said as a +/- from the hole the
# hub fills, as the top edge's height is: the arcs' radial width is held from
# the hole, not stacked from two radii (r1 machinist review: two one-place
# radii left a .031 worst-case wall under the hole). BOTTOM_EDGE_BELOW_PIVOT
# and BOTTOM_EDGE_BAND are the arm's (ch_rocker_arm_spec).

# The sheet's one pure reference dimension: the parenthesised overall length
# across both tip corners, a band-free restatement of the two 5.76 offsets.
# One place, a noncritical overall size (drawing-guidelines.md).
DRAWING_REFERENCE_PRECISION: dict[str, int] = {"OverallLength": 1}

# The two vertices the spec does not export, from the same construction as
# build_ch_rocker_arm: each arc's end on its circle, and the tip land's outer
# end TIP_FACE out along the top arc's radius.
BOT_END_Y = CENTER_Y - R_BOTTOM * math.cos(_ALPHA_BOT)
_RAD_Y = (TOP_END_Y - CENTER_Y) / R_TOP
ROD_TIP_Y = TOP_END_Y + TIP_FACE * _RAD_Y


def strap_area() -> float:
    """The outline's area by shoelace over a densely sampled boundary
    (build_ch_rocker_arm._strap_area's construction), without the hole."""
    n = 200
    pts: list[tuple[float, float]] = []
    for i in range(n + 1):  # bottom arc, rod (+alpha) -> tail (-alpha)
        a = _ALPHA_BOT - 2.0 * _ALPHA_BOT * i / n
        pts.append((R_BOTTOM * math.sin(a), CENTER_Y - R_BOTTOM * math.cos(a)))
    pts.append((-ROD_TIP_X, ROD_TIP_Y))  # tail end face: tail_b -> tail_tip
    for i in range(n + 1):  # top arc, tail (-alpha) -> rod (+alpha)
        a = -_ALPHA_TOP + 2.0 * _ALPHA_TOP * i / n
        pts.append((R_TOP * math.sin(a), CENTER_Y - R_TOP * math.cos(a)))
    pts.append((ROD_TIP_X, ROD_TIP_Y))  # rod tip face: rod_t -> rod_tip
    area = 0.0
    for i, (x1, y1) in enumerate(pts):
        x2, y2 = pts[(i + 1) % len(pts)]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0

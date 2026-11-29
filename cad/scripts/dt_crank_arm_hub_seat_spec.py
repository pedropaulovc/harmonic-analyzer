r"""Pure-data contract for the MHA-DT-06 arm's seat on the MHA-DT-31 shoulder.

The arm is bonded to the hub barrel's front face, the shoulder at the root of
the Ø.76 seat (``dt_crank_hub_geometry.shoulder_land``), and that face holds
the arm square while the compound cures.  The arm is located by the seat it
slides on, so it can be pushed against the seat on one side (no radial gap):
it lands flat only if its bore's mouth clears the shoulder's root corner.
Owner audit 2026-11-29 (inside-corner seats): the title block's INSIDE
CORNERS R.040 MAX would let that corner stand the arm .040 off the shoulder,
and its edge break (R.010 / .010 chamfer MAX) has no minimum.  So the hub
prints its root corner and the arm its inboard mouth, and the proofs below
book the one against the other (the MHA-DT-32/35 head seat's pattern,
``dt_crank_handle_head_seat_spec``).

Split from ``dt_crank_hub_geometry`` and ``dt_crank_hub_spec`` because those
are in the drive train's, the crankshaft's and the paper drive's recipes:
the seat's numbers re-key the arm and the hub alone.  It carries the hub's
complete marked-dimension contract, the hub spec's rows plus the root's.

PURE DATA, no SolidWorks/COM imports.
"""

from __future__ import annotations

import dt_crank_hub_spec as hub
from _printed_tolerance import edge_break_chamfer_mm, printed_deviations
from dt_crank_hub_geometry import (
    HUB_BARREL_DIA_MIN,
    HUB_SEAT_DIA_MAX_GENERAL,
    SHOULDER_LAND_WORST_MIN,
    UNIT,
)

# The hub's shoulder root, seat into the barrel's front face: the single
# limit R.004 MAX (swTolMAX: the modelled radius IS the printed limit, sharp
# allowed), the corner the sharp-nose tool leaves (the AR's R1/64 nose leaves
# .0156, which no arm mouth here clears).
SHOULDER_ROOT_R_MAX = 0.1016  # .004
SHOULDER_ROOT_R_BAND = (0.0, -SHOULDER_ROOT_R_MAX)  # (upper, lower)
SHOULDER_ROOT_TOL_TYPE = 6  # swTolType_e.swTolMAX: prints "R.004 MAX"
SHOULDER_ROOT_PLACES = 3

# The arm bore's inboard mouth, the one on the shoulder (the outboard mouth
# stands flush with the hub's front face and seats nothing): .010 X 45° at
# the title block's .XXX, .005-.015.  Its least leg clears the root's largest
# radius; the band is the row's, wide enough for the bench scraper that cuts
# it (an unbanded .005 MIN would stop at the title block's .010 edge break).
ARM_SEAT_CHAMFER = 0.254  # .010
ARM_SEAT_CHAMFER_PLACES = 3
_CHAMFER_LOWER, _CHAMFER_UPPER = printed_deviations(
    ARM_SEAT_CHAMFER, ARM_SEAT_CHAMFER_PLACES, unit=UNIT
)
ARM_SEAT_CHAMFER_LIMITS = (
    round(ARM_SEAT_CHAMFER + _CHAMFER_LOWER, 9),
    round(ARM_SEAT_CHAMFER + _CHAMFER_UPPER, 9),
)  # (min, max) legs: .005-.015

# The arm slides on the seat (.0005-.003 diametral) and can lie against it
# on one side, so no radial gap is credited at the corner.
SEAT_CONTACT_GAP_MIN = 0.0

# Corner air at the worst case: the arm's least chamfer leg against the
# root's largest radius, with the arm pushed against the seat.  A radius R
# fills its corner out to R along the shoulder, so a 45-degree break of leg c
# clears it once c + g >= R; the limits are chosen so the air is at least
# the .001 a size is read to (tolerance-policy.md, "Checks in spec modules
# and tests": a margin under the shop's reading is no evidence).
SIZE_READING_MM = 0.0254  # .001
SHOULDER_ROOT_AIR_MIN = round(
    ARM_SEAT_CHAMFER_LIMITS[0] + SEAT_CONTACT_GAP_MIN - SHOULDER_ROOT_R_MAX, 6
)

# The land the arm bears on, from its largest bore's mouth at the chamfer's
# largest leg out to the smallest barrel's broken corner (the title block's
# edge break): it must stay one edge break wide, as shoulder_land asks.
ARM_SEAT_LAND_WORST_MM = round(
    (HUB_BARREL_DIA_MIN - HUB_SEAT_DIA_MAX_GENERAL) / 2.0
    - edge_break_chamfer_mm(unit=UNIT)
    - ARM_SEAT_CHAMFER_LIMITS[1],
    6,
)

for _ok, _what in (
    (
        SHOULDER_ROOT_AIR_MIN >= SIZE_READING_MM - 1e-9,
        "the MHA-DT-31 shoulder root lifts the MHA-DT-06 arm off the shoulder",
    ),
    (
        ARM_SEAT_LAND_WORST_MM >= SHOULDER_LAND_WORST_MIN + SIZE_READING_MM - 1e-9,
        "the MHA-DT-06 mouth chamfer leaves no land on the MHA-DT-31 shoulder",
    ),
):
    if not _ok:
        raise AssertionError(f"MHA-DT-06/31 arm seat: {_what}")

# The hub's complete marked-dimension contract: its spec's rows plus the
# root's, printed at three places (rule 3).
HUB_SEAT_DIMENSIONS = {"ShoulderR": SHOULDER_ROOT_PLACES}
HUB_DRAWING_DIMENSIONS: dict[str, set[str]] = {
    **hub.DRAWING_DIMENSIONS,
    "ShoulderRoot": set(HUB_SEAT_DIMENSIONS),
}
HUB_DRAWING_PRECISION: dict[str, dict[str, int]] = {
    **hub.DRAWING_PRECISION,
    "ShoulderRoot": dict(HUB_SEAT_DIMENSIONS),
}
HUB_DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for row in HUB_DRAWING_PRECISION.values()
    for name, places in row.items()
}
if set(HUB_DRAWING_PRECISION_BY_NAME) != set().union(*HUB_DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked MHA-DT-31 dimension needs authored places")

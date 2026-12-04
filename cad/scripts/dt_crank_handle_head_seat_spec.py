r"""Pure-data contract for the MHA-DT-32 head's seat on the MHA-DT-08 counterbore floor.

The pivot screw's head bears on the floor of the oak handle's butt
counterbore whenever the handle is drawn outward through its end play (owner
ruling 2026-12-02, Q40 B).  Two corners meet at that seat, and each is real
model geometry printed by its own native dimension:

* the screw's under-head inside corner, Ø.172 shoulder into the head: a
  radius of ``R.004 MAX``.  Left to the title block's INSIDE CORNERS R.040
  MAX, a turning-tool nose could leave a radius ten times larger, which rides
  on the 3/16 hole's unbroken mouth in the floor, with the shoulder against
  the hole's wall, and stands the head off the floor by up to its radius;
* the head's outer edge on the under-head side: a 45-degree break, ``.020``
  at the title block's .XXX row, which clears MHA-DT-08's ``R.012 MAX`` floor
  corner with the head against the counterbore's wall.

Whatever corner the head lands on takes its height out of the end play, so
the end play's smallest printed value less the largest stand-off must stay
open (``END_PLAY_MIN_SEATED``).

With the handle's side float on the shoulder (MHA-DT-32's
``HANDLE_SIDE_FLOAT_MAX``) the head can reach the counterbore's wall at the
far printed stack under a side load: polished steel on oak, no bind
(delegated ruling 2026-12-02 (coordinator PlaceholderTravelers3891, option a: the ruled sizes, no clearance printed), no precedent; owner review #2144).  At nominal it clears (``HEAD_WALL_CLEARANCE_NOMINAL``).

Only the screw's builder and drawing import this module, so the seat's
numbers re-key nothing else.  It therefore also carries the screw's complete
marked-dimension contract: the screw spec's rows plus the seat dimensions
above.

PURE DATA, no SolidWorks/COM imports.
"""

from __future__ import annotations

import math

import dt_crank_handle_pivot_screw_spec as screw
from dt_crank_handle_pivot_screw_spec import (
    HEAD_CHAMFER as HEAD_CHAMFER,
    HEAD_CHAMFER_LIMITS as HEAD_CHAMFER_LIMITS,
)
from dt_crank_handle_spec import (
    COUNTERBORE_DIA,
    COUNTERBORE_DIA_MIN,
    INSIDE_CORNER_R_MAX as FLOOR_CORNER_R_MAX,
    PIVOT_BORE_FIT_MAX,
    EDGE_BREAK_MAX_MM as HANDLE_EDGE_BREAK_MAX_MM,
)

# The under-head inside corner prints the single limit R.004 MAX (swTolMAX:
# the modelled radius IS the printed limit, sharp allowed).
UNDER_HEAD_RADIUS_MAX = 0.1016  # .004
UNDER_HEAD_RADIUS_BAND = (0.0, -UNDER_HEAD_RADIUS_MAX)  # (upper, lower)
UNDER_HEAD_RADIUS_TOL_TYPE = 6  # swTolType_e.swTolMAX

# Corner air at the worst case, normal to the break, with the head pushed
# against the counterbore's wall (zero radial gap).  A radius R fills its
# corner out to R along both faces, so a 45-degree break of leg c clears it by
# (c - R)/sqrt(2); the smallest break meets the largest radius.
HEAD_EDGE_AIR_MIN = round(
    (HEAD_CHAMFER_LIMITS[0] - FLOOR_CORNER_R_MAX) / math.sqrt(2.0), 6
)
# The under-head radius on the hole's unbroken mouth, the shoulder against
# the hole's wall: the radius stands the head off the floor by up to its size.
HEAD_STANDOFF_MAX = UNDER_HEAD_RADIUS_MAX
END_PLAY_MIN_SEATED = round(screw.END_PLAY_RANGE[0] - HEAD_STANDOFF_MAX, 6)

# Under-head bearing annulus on the floor at the worst case: the smallest
# head less its largest under-head break, over the largest drilled hole plus
# its largest mouth break (MHA-DT-08's edge break), on the narrow side with
# the handle off-centre by its whole side float.
HEAD_BEARING_RADIAL_CONCENTRIC_MIN = round(
    ((screw.HEAD_DIA - screw.HEAD_DIA_TOL) - PIVOT_BORE_FIT_MAX) / 2.0
    - HEAD_CHAMFER_LIMITS[1]
    - HANDLE_EDGE_BREAK_MAX_MM,
    6,
)
HEAD_BEARING_RADIAL_MIN = round(
    HEAD_BEARING_RADIAL_CONCENTRIC_MIN - screw.HANDLE_SIDE_FLOAT_MAX, 6
)
# The head's radial air to the counterbore's wall: at nominal (the hole at
# the middle of its drilled band), less the handle's nominal side float; at
# the printed worst it may close (delegated ruling 2026-12-02 (coordinator PlaceholderTravelers3891, option a: the ruled sizes, no clearance printed), no precedent; owner review #2144).
_SIDE_FLOAT_NOMINAL = (
    (screw.HANDLE_BORE_MIN + screw.HANDLE_BORE_MAX) / 2.0 - screw.SHOULDER_DIA
) / 2.0
HEAD_WALL_CLEARANCE_NOMINAL = round(
    (COUNTERBORE_DIA - screw.HEAD_DIA) / 2.0 - _SIDE_FLOAT_NOMINAL, 6
)
HEAD_WALL_CLEARANCE_WORST = round(
    (COUNTERBORE_DIA_MIN - (screw.HEAD_DIA + screw.HEAD_DIA_TOL)) / 2.0
    - screw.HANDLE_SIDE_FLOAT_MAX,
    6,
)

for _ok, _what in (
    (
        HEAD_EDGE_AIR_MIN > 0.0,
        "the head's outer edge lands on MHA-DT-08's counterbore floor radius",
    ),
    (
        END_PLAY_MIN_SEATED > 0.0,
        "the under-head radius on the hole's mouth closes the end play",
    ),
    (HEAD_BEARING_RADIAL_MIN > 0.0, "the head finds no bearing on the counterbore floor"),
    (
        UNDER_HEAD_RADIUS_MAX + HEAD_CHAMFER_LIMITS[1]
        < (screw.HEAD_DIA - screw.HEAD_DIA_TOL - screw.SHOULDER_DIA_MAX) / 2.0,
        "the under-head radius and head break leave no flat under-head face",
    ),
):
    if not _ok:
        raise AssertionError(f"MHA-DT-32/08 head seat: {_what}")

# The screw's complete marked-dimension contract: its spec's rows plus the
# seat's.  Decimal places are the tolerance (drawing-guidelines.md rule 3):
# the radius limit and the break print at three places.
SCREW_SEAT_DIMENSIONS = {"UnderHeadRadius": 3, "HeadChamfer": 3}
SCREW_DRAWING_DIMENSIONS: dict[str, set[str]] = {
    **screw.DRAWING_DIMENSIONS,
    "ScrewProfile": screw.DRAWING_DIMENSIONS["ScrewProfile"]
    | set(SCREW_SEAT_DIMENSIONS),
}
SCREW_DRAWING_PRECISION: dict[str, dict[str, int]] = {
    **screw.DRAWING_PRECISION,
    "ScrewProfile": {
        **screw.DRAWING_PRECISION["ScrewProfile"],
        **SCREW_SEAT_DIMENSIONS,
    },
}
SCREW_DRAWING_PRECISION_BY_NAME = {
    name: places
    for row in SCREW_DRAWING_PRECISION.values()
    for name, places in row.items()
}
if set(SCREW_DRAWING_PRECISION_BY_NAME) != set().union(
    *SCREW_DRAWING_DIMENSIONS.values()
):
    raise AssertionError("every marked MHA-DT-32 dimension needs authored places")

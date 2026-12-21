r"""Pure-data contract for the MHA-DT-32 head's seat on the MHA-DT-40 cup floor.

The pivot screw's head bears on the floor of the steel cup glued in the oak
handle's end whenever the handle is drawn outward through its end play
(owner ruling 2026-12-20, #4694).  Two corners meet at that seat, and each
is real model geometry printed by its own native dimension:

* the screw's under-head inside corner, Ø.172 shoulder into the head: a
  radius of ``R.004 MAX``.  Left to the title block's INSIDE CORNERS R.040
  MAX, a turning-tool nose could leave a radius ten times larger, which rides
  on the cup floor hole's unbroken mouth, with the shoulder against the
  hole's wall, and stands the head off the floor by up to its radius;
* the head's outer edge on the under-head side: a 45-degree break, ``.020``
  at the title block's .XXX row, which clears MHA-DT-40's ``R.012 MAX`` floor
  corner with the head against the cup's bore.

Whatever corner the head lands on takes its height out of the end play, so
the end play's smallest printed value less the largest stand-off must stay
open (``END_PLAY_MIN_SEATED``).  The head clears the cup's bore at every
limit (MHA-DT-32's ``HEAD_BORE_CLEARANCE_MIN``).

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
from dt_crank_handle_cup_spec import (
    FLOOR_HOLE_DIA_MAX as CUP_HOLE_DIA_MAX,
    FLOOR_HOLE_MOUTH_BREAK_MAX as CUP_HOLE_MOUTH_BREAK_MAX,
    INSIDE_CORNER_R_MAX as FLOOR_CORNER_R_MAX,
)

# The under-head inside corner prints the single limit R.004 MAX (swTolMAX:
# the modelled radius IS the printed limit, sharp allowed).
UNDER_HEAD_RADIUS_MAX = 0.1016  # .004
UNDER_HEAD_RADIUS_BAND = (0.0, -UNDER_HEAD_RADIUS_MAX)  # (upper, lower)
UNDER_HEAD_RADIUS_TOL_TYPE = 6  # swTolType_e.swTolMAX

# Corner air at the worst case, normal to the break, with the head pushed
# against the cup's bore (zero radial gap).  A radius R fills its corner out
# to R along both faces, so a 45-degree break of leg c clears it by
# (c - R)/sqrt(2); the smallest break meets the largest radius.
HEAD_EDGE_AIR_MIN = round(
    (HEAD_CHAMFER_LIMITS[0] - FLOOR_CORNER_R_MAX) / math.sqrt(2.0), 6
)
# The under-head radius on the floor hole's unbroken mouth, the shoulder
# against the hole's wall: the radius stands the head off the floor by up to
# its size.
HEAD_STANDOFF_MAX = UNDER_HEAD_RADIUS_MAX
END_PLAY_MIN_SEATED = round(screw.END_PLAY_RANGE[0] - HEAD_STANDOFF_MAX, 6)

# Under-head bearing annulus on the cup floor at the worst case: the smallest
# head less its largest under-head break, over the largest drilled floor hole
# plus the title block's .010 mouth break, on the narrow side with the head
# off-centre by its whole float in that hole: .012.  It must stay open (the
# head bears on the floor, not on the hole's mouth); nothing on a hand-turned
# handle asks more of a steel-on-steel thrust face.
HEAD_BEARING_RADIAL_CONCENTRIC_MIN = round(
    ((screw.HEAD_DIA - screw.HEAD_DIA_TOL) - CUP_HOLE_DIA_MAX) / 2.0
    - HEAD_CHAMFER_LIMITS[1]
    - CUP_HOLE_MOUTH_BREAK_MAX,
    6,
)
HEAD_BEARING_RADIAL_MIN = round(
    HEAD_BEARING_RADIAL_CONCENTRIC_MIN - screw.CUP_FLOAT_MAX, 6
)

for _ok, _what in (
    (
        HEAD_EDGE_AIR_MIN > 0.0,
        "the head's outer edge lands on MHA-DT-40's floor radius",
    ),
    (
        END_PLAY_MIN_SEATED > 0.0,
        "the under-head radius on the hole's mouth closes the end play",
    ),
    (
        HEAD_BEARING_RADIAL_MIN > 0.0,
        "the head finds no bearing on the cup floor",
    ),
    (
        UNDER_HEAD_RADIUS_MAX + HEAD_CHAMFER_LIMITS[1]
        < (screw.HEAD_DIA - screw.HEAD_DIA_TOL - screw.SHOULDER_DIA_MAX) / 2.0,
        "the under-head radius and head break leave no flat under-head face",
    ),
):
    if not _ok:
        raise AssertionError(f"MHA-DT-32/40 head seat: {_what}")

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

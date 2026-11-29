r"""Pure-data seat check between the pinion engage lever and the lift rod.

PURE DATA, no SolidWorks/COM imports.  MHA-DT-17's front end bottoms on
MHA-DT-16's hub-bore floor (owner audit 2026-11-29, inside-corner seats).
The cross-part check lives here, not in ``dt_pinion_lever_spec``, so the
lever's model build never reads the lift rod's print (Codjiflo review of
#3841); the lever's drawing imports it.
"""

from __future__ import annotations

from dt_pinion_lever_spec import BORE_FLOOR_CORNER_R_MAX
from dt_pinion_lift_rod_spec import FRONT_CHAMFER_MIN as LIFT_ROD_FRONT_CHAMFER_MIN

# The rod lies anywhere in the drilled bore, so one side stands on the
# corner (g = 0).  MHA-DT-17's front chamfer, at its least leg on the title
# block's .XXX, clears the floor's R MAX by at least the shop's .001 reading
# (tolerance-policy.md).
LEVER_SEAT_CORNER_MARGIN = LIFT_ROD_FRONT_CHAMFER_MIN - BORE_FLOOR_CORNER_R_MAX
if LEVER_SEAT_CORNER_MARGIN < 0.0254 - 1e-9:
    raise AssertionError(
        "MHA-DT-16's bore floor corner is not .001 under MHA-DT-17's least front chamfer"
    )

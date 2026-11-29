"""MHA-SM-05's shoulder seated on MHA-SM-01's faced arm end (owner audit
2026-11-29, inside-corner seats).

The end plug's spigot is bonded into the arm's bore and its shoulder seats on
the faced arm end.  The spigot can lie against the bore's wall, so no radial
gap stands between the shoulder's root and the bore's mouth on that side
(SEAT_GAP_CONTACT).  The title block's INSIDE CORNERS R.040 MAX and its edge
break (R.010 or .010 chamfer MAX, no minimum) would let the mouth ride up on
the root and lift the arm end off the shoulder.  So the root prints the
single limit R.004 MAX, the sharp-nose tool's own nose, and the mouth prints
a 45° chamfer whose least leg clears every point of that root (a chamfer of
leg c clears a root of radius R once c + g >= R; pd_transgear_knob_bush_
geometry's press-hole mouth over the shoulder root).

Both parts' specs read the seat from here: this module reads no registry
row, so neither spec re-keys on the other part's row
(test_sm_gooseneck_spring_joint's registry scoping).  The end plug's spec
charges the mouth's longest leg against the bond and the flat land it leaves.
"""

from __future__ import annotations

import sm_gooseneck_geom as geom
from _printed_tolerance import printed_band_mm

# The end plug's drawing number; its spec holds it to its registry row.
SEAT_NUMBER = "MHA-SM-05"

# The shoulder's root: a single upper limit, no native band.
SHOULDER_ROOT_R_MAX = 0.004 * geom.MM_PER_IN

# The arm mouth's 45° chamfer, its leg across the faced end at the title
# block's .XXX: .015 ±.005 holds .010-.020.
ARM_MOUTH_CHAMFER = 0.015 * geom.MM_PER_IN
ARM_MOUTH_CHAMFER_PLACES = 3
_ARM_MOUTH_BAND = printed_band_mm(ARM_MOUTH_CHAMFER_PLACES, unit=geom.SHEET_UNIT)
ARM_MOUTH_CHAMFER_MIN = ARM_MOUTH_CHAMFER - _ARM_MOUTH_BAND
ARM_MOUTH_CHAMFER_MAX = ARM_MOUTH_CHAMFER + _ARM_MOUTH_BAND

# A margin is read to the shop's .001 in (tolerance-policy.md, "Checks in
# spec modules and tests"): the seat's clearance and land hold at least that.
SEAT_MARGIN_MIN = 0.001 * geom.MM_PER_IN

SEAT_GAP_CONTACT = 0.0
SEAT_CLEARANCE_MIN = ARM_MOUTH_CHAMFER_MIN + SEAT_GAP_CONTACT - SHOULDER_ROOT_R_MAX
if SEAT_CLEARANCE_MIN < SEAT_MARGIN_MIN:
    raise AssertionError(
        "MHA-SM-01's arm end rides on the end plug's shoulder root, not its face"
    )

r"""Pure-data contract for MHA-DT-12's cam root, the corner the rod ring seats in.

The MHA-CH-03 connecting rod's ring rides the cam (Ø1.205) and slides along
it in the slot between this gear's tooth-disc web face (z = FACE_WIDTH) and
the next gear's back face (cylinder_bank_layout.RING_SLOT_MARGIN).  The cam
meets the web face in an inside corner; owner audit 2026-11-29 (inside-corner
seats): at the title block's INSIDE CORNERS R.040 MAX that corner would
stand the ring off the web face it bears on.  The gear prints the corner
R.004 MAX, the corner an HSS sharp-nose tool leaves when the cam is turned on
MHA-DT-12-TL-01; the ring's strap-bore mouth chamfers clear it
(ch_connecting_rod_ring_seat_spec).  One part serves all 20 stations.

Split from ``dt_cylinder_gear_spec`` because that module is in every
cylinder-bank recipe: the root re-keys this gear and the rod alone.  It
carries the gear's complete marked-dimension contract, the spec's rows plus
the root's.

PURE DATA, no SolidWorks/COM imports.
"""

from __future__ import annotations

import math

import dt_cylinder_gear_spec as gear

# The cam root, cam OD into the web face: the single limit R.004 MAX
# (swTolMAX: the modelled radius IS the printed limit, sharp allowed).
CAM_ROOT_R_MAX = 0.1016  # .004
CAM_ROOT_R_BAND = (0.0, -CAM_ROOT_R_MAX)  # (upper, lower)
CAM_ROOT_TOL_TYPE = 6  # swTolType_e.swTolMAX: prints "R.004 MAX"
CAM_ROOT_PLACES = 3

# The round lies on the web, inside the core's least root web, and leaves
# the cam's cylindrical length all but R of its reference thickness.
if not 0.0 < CAM_ROOT_R_MAX < min(gear.CAM_ROOT_WEB_MIN_MM, gear.CAM_THICKNESS):
    raise AssertionError("MHA-DT-12 cam root radius does not fit its web and cam")

# The root fills the square outside a quarter disk beside the cam: area
# R^2 (1 - pi/4), first radial moment about the cam R^3 (10 - 3 pi)/12 (Pappus).
CAM_ROOT_VOLUME_MM3 = 2.0 * math.pi * (
    gear.CAM_DIA / 2.0 * CAM_ROOT_R_MAX**2 * (1.0 - math.pi / 4.0)
    + CAM_ROOT_R_MAX**3 * (10.0 - 3.0 * math.pi) / 12.0
)

# The gear's complete marked-dimension contract: the spec's rows plus the
# root's, printed at three places (rule 3).
CAM_ROOT_DIMENSIONS = {"CamRootR": CAM_ROOT_PLACES}
GEAR_DRAWING_DIMENSIONS: dict[str, set[str]] = {
    **gear.DRAWING_DIMENSIONS,
    "CamRootFillet": set(CAM_ROOT_DIMENSIONS),
}
GEAR_DRAWING_PRECISION: dict[str, dict[str, int]] = {
    **gear.DRAWING_PRECISION,
    "CamRootFillet": dict(CAM_ROOT_DIMENSIONS),
}
GEAR_DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for row in GEAR_DRAWING_PRECISION.values()
    for name, places in row.items()
}
if set(GEAR_DRAWING_PRECISION_BY_NAME) != set().union(*GEAR_DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked MHA-DT-12 dimension needs authored places")

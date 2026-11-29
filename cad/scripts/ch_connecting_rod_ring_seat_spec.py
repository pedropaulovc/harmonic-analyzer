r"""Pure-data contract for the MHA-CH-03 ring's seat against the MHA-DT-12 web.

The rod's ring rides the cam in the slot between its gear's tooth-disc web
face and the next gear's back face (cylinder_bank_layout.RING_SLOT_MARGIN),
and bears on the web face across its own face.  Running on the cam, the ring
is pushed against it on the loaded side, so no radial gap is credited where
the cam meets the web: owner audit 2026-11-29 (inside-corner seats), the
ring lies flat on the web only if its bore's mouth clears the cam's root
corner, which the gear prints R.004 MAX (dt_cylinder_gear_cam_root_spec).
The ring goes on either way round, so both mouths of the strap bore are
chamfered .010 X 45° at the title block's .XXX, .005-.015 (the edge break's
.010 MAX has no minimum).

Split from ``ch_connecting_rod_spec`` and ``cylinder_bank_layout`` because
those are in every channel and cylinder-bank recipe: the chamfer re-keys the
rod alone.

PURE DATA, no SolidWorks/COM imports.
"""

from __future__ import annotations

import math

from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import edge_break_chamfer_mm, printed_deviations
from ch_connecting_rod_spec import (
    RING_BORE_DIA,
    RING_BORE_DIA_BAND,
    RING_OUTER_DIA,
    UNIT,
)
from dt_cylinder_gear_cam_root_spec import CAM_ROOT_R_MAX

# Both strap-bore mouths: .010 X 45° at .XXX.
RING_BORE_CHAMFER = 0.254  # .010
RING_BORE_CHAMFER_PLACES = 3
_CHAMFER_LOWER, _CHAMFER_UPPER = printed_deviations(
    RING_BORE_CHAMFER, RING_BORE_CHAMFER_PLACES, unit=UNIT
)
RING_BORE_CHAMFER_LIMITS = (
    round(RING_BORE_CHAMFER + _CHAMFER_LOWER, 9),
    round(RING_BORE_CHAMFER + _CHAMFER_UPPER, 9),
)  # (min, max) legs: .005-.015

# The ring runs against the cam on its loaded side: no radial gap.
RING_CAM_CONTACT_GAP_MIN = 0.0

# Corner air at the worst case: the least chamfer leg against the cam root's
# largest radius, the ring against the cam (c + g >= R), at least the .001 a
# size is read to (tolerance-policy.md, "Checks in spec modules and tests").
SIZE_READING_MM = 0.0254  # .001
CAM_ROOT_AIR_MIN = round(
    RING_BORE_CHAMFER_LIMITS[0] + RING_CAM_CONTACT_GAP_MIN - CAM_ROOT_R_MAX, 6
)

# The ring's face land on the web: from the largest bore's mouth at the
# chamfer's largest leg out to the least OD's broken outside corner (1.61 at
# the title block's .XX, ch_connecting_rod_notes.DRAWING_PRECISION).  It
# stays a wall (rule 17's target), not a rim.
RING_OUTER_DIA_PLACES = 2
RING_OUTER_DIA_MIN = round(
    RING_OUTER_DIA + printed_deviations(RING_OUTER_DIA, RING_OUTER_DIA_PLACES, unit=UNIT)[0],
    6,
)
RING_FACE_LAND_WORST_MM = round(
    (RING_OUTER_DIA_MIN - (RING_BORE_DIA + RING_BORE_DIA_BAND[0])) / 2.0
    - RING_BORE_CHAMFER_LIMITS[1]
    - edge_break_chamfer_mm(unit=UNIT),
    6,
)

# A 45-degree mouth chamfer of leg c on the bore takes pi c^2 (r + c/3)
# (Pappus), for the build's volume oracle.
RING_BORE_CHAMFER_VOLUME_MM3 = (
    math.pi * RING_BORE_CHAMFER**2 * (RING_BORE_DIA / 2.0 + RING_BORE_CHAMFER / 3.0)
)

for _ok, _what in (
    (
        CAM_ROOT_AIR_MIN >= SIZE_READING_MM - 1e-9,
        "the MHA-DT-12 cam root lifts the MHA-CH-03 ring off the web",
    ),
    (
        RING_FACE_LAND_WORST_MM >= WALL_TARGET_MM + SIZE_READING_MM - 1e-9,
        "the MHA-CH-03 mouth chamfers leave the ring's face land under the wall target",
    ),
):
    if not _ok:
        raise AssertionError(f"MHA-CH-03 ring seat: {_what}")

r"""Crank-arm drawing prose -- the hub-seat, seam and pivot callouts on its sheet.

Imported ONLY by ``draw_crank_arm`` and its offline test (codex #361; see
``crank_hub_notes``), so a wording edit re-keys the drawing, never the part.
"""

from __future__ import annotations

import math

from dt_crank_arm_hub_seat_spec import ARM_SEAT_CHAMFER, ARM_SEAT_CHAMFER_PLACES
from dt_crank_arm_spec import ANCHOR_TAP_WALL_MIN
from dt_crank_handle_pivot_screw_spec import TAPPED_MOUTH_DIA_MAX
from dt_crank_hub_geometry import AXIAL_PIN_DIA, FIDUCIAL_MODEL_DIA, SEAM_DEPTH
from dt_crank_hub_notes import inch_text as _inch


# The bore is made first and keeps its printed band; the hub is turned to it
# and the joint bonded (owner ruling 2026-11-24, fit audit question 21),
# flagged to note 2 (rule 4: the fit, its mate by name and number).  The
# faces-flush stop is the MHA-DT-00 bond step's (rule 7).  Its inboard
# mouth, the far side from the front view's outboard face, is chamfered
# .010 X 45° at .XXX (.005-.015) so the arm lands flat on the MHA-DT-31
# shoulder past that shoulder's R.004 MAX root (owner audit 2026-11-29,
# inside-corner seats; dt_crank_arm_hub_seat_spec): the size line, then two
# lines of words naming what it clears and the bond (rules 3 and 7).
# Rows <= 24 characters: the block is centred under the diameter, so its
# widest row sets how close to the left border the hub-end dimension stands.
HUB_SEAT_CHAMFER_TEXT = (
    f"{_inch(ARM_SEAT_CHAMFER, ARM_SEAT_CHAMFER_PLACES)} X 45\u00b0 FAR SIDE"
)
HUB_SEAT_CALLOUT = (
    f"{HUB_SEAT_CHAMFER_TEXT}\nCLEARS HUB ROOT; BONDED\nON MHA-DT-31, SEE NOTE 2"
)
# The MHA-DT-VN-59 seam: size, process and depth (rule 26: a depth is never
# deferred), then the flag to note 3, which carries the assembly-made hole,
# its mate, pin and bond and the permanent pair (rules 4 and 7).  Drilled
# 5/32, the named drill (fit audit 2026-11-23, MHA-DT-06_DT-31.seam_pin).  The depth is the model's
# SeamDepth global, from the front face the front view shows.  Its station
# from the bore axis is a reference dimension on the view (rule 26: a
# location is a dimension).
SEAM_CALLOUT = "\n".join(
    (
        f"(<MOD-DIAM>{_inch(AXIAL_PIN_DIA, 3)}) 5/32 DRILL <HOLE-DEPTH> "
        f"{_inch(SEAM_DEPTH, 2)}",
        "SEE NOTE 3",
    )
)
# The handle-pivot tap's mouth limit rides its own callout, under the native
# size, on the face the front view shows: the MHA-DT-32 shoulder seats
# round it (#984 machinist review r1: as a general note it named neither of
# the two identical taps nor the face).  A mouth chamfer prints as a
# countersink, in symbol form at the tapped-hole 90 degrees (rule 26), on the
# near side (the face the view shows; fan-out round 3: the face was not
# drawn), after the native size and process rows and before the mate.
PIVOT_TAP_ROWS = (
    f"<HOLE-SINK><MOD-DIAM>{_inch(TAPPED_MOUTH_DIA_MAX, 3)} MAX X 90\u00b0 NEAR SIDE\n"
    "FOR MHA-DT-32 HANDLE PIVOT"
)
# The keeper-chain anchor tap's wall to its near edge is under the .080
# target, so its callout states it (drawing-guidelines.md rule 20), floored to
# .001; the AnchorOffset prints .XXX to hold it.
_ANCHOR_WALL_IN = math.floor(round(ANCHOR_TAP_WALL_MIN / 25.4, 4) * 1000) / 1000
ANCHOR_TAP_ROWS = f"WALL {_ANCHOR_WALL_IN:.3f} MIN".replace(" 0.", " .")
# The punched fiducial is flagged at the mark, not in the general notes
# (#984 machinist review r2/r3: an unlabelled crosshair could read as an
# undimensioned hole).  Its location is the two imported ordinates from the
# hub-seat axis; the callout gives its size and process, then two short rows
# of what it is for (rule 7; machinist review 2026-10-27: "LOCATE BY EYE"
# placed it in words).  Short lines keep the block's right end left of the
# mark, so its leader descends away from the block and the FiducialX ordinate.
FIDUCIAL_CALLOUT = (
    f"<MOD-DIAM>{_inch(FIDUCIAL_MODEL_DIA, 2)} PUNCH\nMATCH MARK\nTO MHA-DT-11"
)

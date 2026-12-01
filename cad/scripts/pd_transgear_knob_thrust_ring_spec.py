r"""MHA-PD-15 transgear-knob-thrust-ring: the loose brass ring in front of the bush hub.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure.  The ring rides the knob shaft's (MHA-PD-08) Ø.249 journal between the
pinion's rear face and the hub face of the MHA-PD-28 bush pressed in the arm
plate.  It is loose: located by the journal, it rotates with the shaft or not.
Its length is the FORWARD stop of the knob's end-float pair (the cup behind
the bush's rear face is the other), so it carries an explicit band; it is not
a fit-up shim.

The O.D. is the bush hub's (owner ruling 2026-11-20 (Pedro), #2425: "thrust
ring diameter changed to match diameter of bush"); the book's p.59 brass
ring "slightly larger" than the silver hub no longer holds.

Part frame: axis local +Y through the origin (``Axis1``); the front face
(on the pinion) is the Top Plane, y = 0; the rear face (on the bush's hub
face) is y = LENGTH.
"""

from __future__ import annotations

import _config
from _gtol_planar import PlanarFace
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    printed_deviations,
)
from _surface_finish import MACHINED_UM, SurfaceFinishControl
import pd_transgear_knob_bush_geometry as BUSH
from pd_cluster_stack_band import FIT_LENGTH_BAND_IN, STACK_NAME

# #290: the sheet prints decimal inch; nominals are the exact millimetres of
# their printed inch values.
UNIT = drawing_unit(
    "parts/pd-transgear-knob-thrust-ring", _config.parts("pd-transgear-knob-thrust-ring")
)

OD = BUSH.HUB_DIA  # .52
# .257, a letter F drill (#290 fit F9): the .249 journal forced it up from
# 6.05, and the charged rear tooth-end bearing stays above 1.0 mm^2.
ID = 6.5278  # .257
# Clears the journal; drilled, never under size.  The DRILL THRU callout
# inherits this band from the title block's DRILLED HOLES row, so the model
# dimension carries no band of its own (machinist review: a restated row is
# over-specification).
ID_BAND = (drilled_oversize_mm(unit=UNIT), 0.0)  # (upper, lower) deviations
# #2019: the 3/8 arm's rear face (the plate's seat) stood .0625 further back,
# and the ring took it (.205 -> .267).  Owner ruling 2026-11-29 (#3902,
# operation video 2:07, the ring Ø.52 x .21 measured side-on at 23.7 px/mm):
# the ring is .21 and the MHA-PD-28 bush's hub lengthened by the .057 it gave
# up (pd_transgear_knob_bush_geometry.HUB_LENGTH, .809 -> .866), so the
# knob's F keeps its station and the 15T/150T mesh plane does not move.
LENGTH = 5.334  # .210
# The forward stop of the knob's end float (contract §12): explicit ± band.
# It spaces the knob shaft's pinion (MHA-PD-08) from the bush's hub face
# (MHA-PD-28), so the knob's F datum, chain plane and disc/platen gap stacks
# (paper_drive_arm_registration, the paper-drive assembly) consume it; the
# sheet names that stack at the callout (drawing-guidelines rule 4).  F is
# the disc cluster's printed stack's reference too (transgear_cluster_fit),
# so the band is the cluster's +/-.001 (#2124).
LENGTH_TOL = FIT_LENGTH_BAND_IN

# Places each printed dimension carries (drawing-guidelines.md rule 3 (decimal places carry the tolerance)): the O.D. is routine
# at .XX (the wall below holds at that row, and nothing fits on the O.D.); the
# bore prints its drill size at .XXX under the DRILLED HOLES row; the length
# at .XXX under its explicit band.
OD_PLACES = 2
ID_PLACES = 3
LENGTH_PLACES = 3

WALL_FLOOR = WALL_TARGET_MM


def worst_wall(od_places: int = OD_PLACES) -> float:
    """Radial wall at the smallest printed O.D. over the largest bore."""
    od_lower, _ = printed_deviations(OD, od_places, unit=UNIT)
    return ((OD + od_lower) - (ID + max(ID_BAND))) / 2.0


WALL_NOMINAL = (OD - ID) / 2.0
WALL_WORST = worst_wall()
if WALL_WORST < WALL_FLOOR - 1e-9:
    raise AssertionError(
        f"MHA-PD-15 wall {WALL_WORST:.3f} at the printed worst case is under "
        f"the {WALL_FLOOR} floor"
    )

# Both bore mouths: a 45° chamfer whose least leg clears the knob shaft's
# journal root (MHA-PD-08's R.004 MAX), so the ring's face, not its bore
# edge, seats on the pinion's rear face; the ring goes on either way round,
# so both mouths take it (owner audit 2026-11-29, inside-corner seats).
# The sheet prints the least leg and the title block's chamfer break, which
# the shaft's rear bearing area already charges, as the band's two limits,
# .006-.010 (ruling Q10, auto-selected after timeout 2026-12-01, owner may
# reverse; delegated ruling 2026-12-01, no precedent, owner review #2144), on the chamfer feature's own dimension in section A-A
# (BoreMouths BoreMouthChamfer, the dt_cone_tip_bushing EndChamferSize
# precedent), its rows under it.  pd_transgear_knob_shaft_spec checks it
# against the root.  The model cuts the minimum.
BORE_MOUTH_CHAMFER = 0.1524  # .006 MIN
BORE_MOUTH_CHAMFER_PLACES = 3
BORE_MOUTH_CHAMFER_LIMITS = (BORE_MOUTH_CHAMFER, edge_break_chamfer_mm(unit=UNIT))
BORE_MOUTH_CHAMFER_CALLOUT = "X 45\u00b0\nBOTH ENDS"

# The sheet: the bore's process under its size.
BORE_CALLOUT = "DRILL THRU"
# drawing-guidelines.md rule 4: the length's ± band names the stack it
# serves -- the ring spaces the knob shaft's pinion from the bush's hub face,
# a term of the disc cluster's printed stack -- in at most two lines of
# words (rule 7).
LENGTH_CALLOUT = (
    f"SPACES {_config.parts('pd-transgear-knob-shaft')['number']} FROM "
    f"{_config.parts('pd-transgear-knob-bush')['number']}\n"
    f"{STACK_NAME}"
)
# Below-text the part build authors on its source dimensions; the drawing
# imports and reads it back (text set from the drawing writes through to the
# built part, fleet issue #1942).
DIMENSION_CALLOUTS: dict[str, dict[str, str]] = {
    "RingProfile": {"BoreDia": BORE_CALLOUT, "RingLength": LENGTH_CALLOUT},
    "BoreMouths": {"BoreMouthChamfer": BORE_MOUTH_CHAMFER_CALLOUT},
}

# Both faces are thrust faces (pinion in front, bush hub behind): MACHINED, on
# the exact native faces the part build resolves.
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "front_face", MACHINED_UM, PlanarFace((0.0, -1.0, 0.0), 0.0), display_unit=UNIT
    ),
    SurfaceFinishControl(
        "rear_face", MACHINED_UM, PlanarFace((0.0, 1.0, 0.0), LENGTH), display_unit=UNIT
    ),
)

# Marked model dimensions and the places the model authors on them
# (drawing-simplicity-policy.md `How the repository implements the guidelines`).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "RingProfile": {"RingOd", "BoreDia", "RingLength"},
    "BoreMouths": {"BoreMouthChamfer"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "RingProfile": {
        "RingOd": OD_PLACES,
        "BoreDia": ID_PLACES,
        "RingLength": LENGTH_PLACES,
    },
    "BoreMouths": {"BoreMouthChamfer": BORE_MOUTH_CHAMFER_PLACES},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for names in DRAWING_PRECISION.values()
    for name, places in names.items()
}

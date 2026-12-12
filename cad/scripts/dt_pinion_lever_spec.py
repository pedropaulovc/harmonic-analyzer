r"""Pure-data dimensional contract for the pinion engage lever and its drawing.

No SolidWorks/COM imports. The part is a turned steel hub slipped over the
front end of the lift rod with a straight Ø6 grip rod rising from it. The
MHA-DT-30 pin (U36), match-drilled through hub and rod at assembly, carries
the drive torque, so the bore is a plain slip fit. Nominals drive the part's
named equation globals and the drawing's coordinate math; ``DRAWING_DIMENSIONS``
matches the part marks and drawing keeps (``test_dt_pinion_lever_drawing.py``).
"""

from __future__ import annotations

from _fit_deviations import deviations
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import printed_deviations
from dt_pinion_lever_geometry import (
    BORE as BORE,
    BORE_DEPTH as BORE_DEPTH,
    BORE_DEPTH_PLACES as BORE_DEPTH_PLACES,
    CAP_RADIUS as CAP_RADIUS,
    CAP_SAG as CAP_SAG,
    GRIP_FROM_B_PLACES as GRIP_FROM_B_PLACES,
    HUB_LEN as HUB_LEN,
    HUB_OD as HUB_OD,
    OVERALL_FROM_B as OVERALL_FROM_B,
    OVERALL_FROM_B_PLACES as OVERALL_FROM_B_PLACES,
    PIN_HOLE_DIA as PIN_HOLE_DIA,
    PIN_HOLE_DRILL as PIN_HOLE_DRILL,
    PIN_HOLE_FROM_MOUTH as PIN_HOLE_FROM_MOUTH,
    PIN_HOLE_Z as PIN_HOLE_Z,
    ROD_DIA as ROD_DIA,
    ROD_DIA_PLACES as ROD_DIA_PLACES,
    ROD_LEN as ROD_LEN,
    ROD_Y0 as ROD_Y0,
    UNIT as UNIT,
    WALL_T as WALL_T,
)
from dt_pinion_lever_root import ROOT_CORNER_PLACES, ROOT_CORNER_SKETCH

LIFT_ROD_NUMBER = "MHA-DT-17"

# U36: the pin carries the torque, so the hub only slides onto the h-band
# 1/4 in lift rod. Fit audit F23 (drawing-guidelines rule 4, form 1; drilled,
# pinned at assembly; batch-dt/rig/derive_f23.py): F drill (.257), no printed
# band, accepted when the MHA-DT-17 rod enters by hand. With the F drill, the
# throw plane keeps 1.78 mm clearance to MHA-DT-19's front end (0.50 required)
# and tilts up to 2.1 deg over the .32 bore before pinning; MHA-DT-00's
# lever-pin step holds the lever square during the Ø.064 match-drill.
# BORE_BAND is the analysis band from the title block's DRILLED HOLES row
# (.257-.261: .0070-.0118 clearance on the rod).
BORE_BAND = (0.1016, 0.0)  # Analysis (upper, lower) deviations
# drawing-guidelines.md rule 17 (.080 target / .060 floor at worst printed
# bands): the end wall behind the blind bore is the overall length to the crown
# apex minus the bore depth, both .XX baselines from face B. The deeper crown
# holds this wall without a tight band (ENFORCE r1, #1011).
END_WALL_ON_AXIS_WORST = (
    OVERALL_FROM_B
    + printed_deviations(OVERALL_FROM_B, OVERALL_FROM_B_PLACES, unit=UNIT)[0]
) - (BORE_DEPTH + printed_deviations(BORE_DEPTH, BORE_DEPTH_PLACES, unit=UNIT)[1])
# Off axis the dome drops away; the worst corner is the largest bore under the
# smallest printed SR.
_CAP_R_MIN = CAP_RADIUS + printed_deviations(CAP_RADIUS, 2, unit=UNIT)[0]
_FLOOR_CORNER_R = BORE / 2.0 + deviations(BORE_BAND)[1]
END_WALL_AT_FLOOR_CORNER_WORST = END_WALL_ON_AXIS_WORST - (
    _CAP_R_MIN - (_CAP_R_MIN**2 - _FLOOR_CORNER_R**2) ** 0.5
)
# Must meet rule 17's target at both stations.
if min(END_WALL_ON_AXIS_WORST, END_WALL_AT_FLOOR_CORNER_WORST) < WALL_TARGET_MM:
    raise AssertionError(
        f"end wall {END_WALL_ON_AXIS_WORST:.2f} on the axis, "
        f"{END_WALL_AT_FLOOR_CORNER_WORST:.2f} at the floor corner: rule 17"
    )

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BarrelProfile": {"HubOd", "HubBore"},
    # The straight grip rod prints its one diameter and its 3.39 height.
    "RodProfile": {"RodTipY", "RodDia"},
    "CapProfile": {"CapR"},
    "PinHoleProfile": {"PinHoleDia"},
    # Reference sketches (drawing-simplicity-policy.md): every axial station
    # prints from face B (the flat mouth face, rule 10's single baseline).
    # None is a feature's own dimension, so each gets a two-point reference
    # sketch with one driving dimension.
    "GripStationReference": {"GripFromB"},
    "PinHoleStationReference": {"PinHoleFromB"},
    "BoreDepthReference": {"BoreDepthFromB"},
    "OverallLengthReference": {"OverallFromB"},
    # The root's 2X R.065 (dt_pinion_lever_root): the hidden reference arc
    # on the fillet's section in the rod's axis plane, printed in the front
    # view.
    ROOT_CORNER_SKETCH: {"RootCornerR"},
}
# All saved hidden (#880); the drawing's hub detail is created and dimensioned
# while the part shows them (_drawing_hidden_sketches.part_sketches_shown).
REFERENCE_SKETCHES = (
    "GripStationReference",
    "PinHoleStationReference",
    "BoreDepthReference",
    "OverallLengthReference",
)

# Decimal places state the tolerance (drawing-simplicity-policy.md); the part
# authors them and the drawing reads them back. Three places on the F drilled
# bore (.257, fit audit F23) and the drilled pin hole (Ø.064, +.004/0 under the
# title block's DRILLED HOLES row). Three on the root's R.065, the ruled
# .060-.070 (dt_pinion_lever_root). Two places (.XX) everywhere else: rig
# stacks read the grip stations, and no feature is routine enough for .X.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BarrelProfile": {"HubOd": 2, "HubBore": 3},
    "RodProfile": {"RodTipY": 2, "RodDia": ROD_DIA_PLACES},
    "CapProfile": {"CapR": 2},
    "PinHoleProfile": {"PinHoleDia": 4},
    "GripStationReference": {"GripFromB": GRIP_FROM_B_PLACES},
    "PinHoleStationReference": {"PinHoleFromB": 2},
    "BoreDepthReference": {"BoreDepthFromB": BORE_DEPTH_PLACES},
    "OverallLengthReference": {"OverallFromB": OVERALL_FROM_B_PLACES},
    ROOT_CORNER_SKETCH: {"RootCornerR": ROOT_CORNER_PLACES},
}
_PRECISION_NAMES = [
    (feature, name) for feature, names in DRAWING_PRECISION.items() for name in names
]
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: DRAWING_PRECISION[feature][name] for feature, name in _PRECISION_NAMES
}
if len(DRAWING_PRECISION_BY_NAME) != len(_PRECISION_NAMES):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked dimension must state its decimal places")

# drawing-guidelines.md rule 6 (roughness only on running, sliding, or locating
# surfaces): the pinned hub is a static slip fit, so no surface gets a symbol.
SURFACE_FINISHES = ()

# The match-drill requirement rides the pin hole's own callout (drawing-guidelines.md
# rule 7: notes belong on the feature). The root's two corners print their own
# limit, 2X R.065 (dt_pinion_lever_root, RV-01); every other inside corner
# takes the title block's ceiling.
# The grip-parked pose and the drive and peen belong to
# dt_pinion_lever_pin_spec.ASSEMBLY_STEP (LEVER PIN SET).
PIN_HOLE_CALLOUT = f"{PIN_HOLE_DRILL} MATCH-DRILL THRU AT ASSEMBLY ON {LIFT_ROD_NUMBER}"
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:1"
# The hub bore's floor corner (owner audit 2026-11-29, inside-corner seats):
# MHA-DT-17's front end bottoms on that floor and the rod lies anywhere in
# the drilled bore, so one side stands on the corner (g = 0).  The 1/4 end
# mill that flattens the F drill's point leaves its own square corner, and
# the floor's row prints R.008 MAX.  MHA-DT-17's front chamfer clears it
# (dt_pinion_lever_seat_spec, kept out of the lever's model recipe).
BORE_FLOOR_CORNER_R_MAX = 0.2032  # .008
BORE_FLOOR_CORNER_TEXT = f"CORNER R.{round(BORE_FLOOR_CORNER_R_MAX / 0.0254):03d} MAX"

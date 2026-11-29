r"""Pure-data dimensional contract shared by the pinion engage lever and its
manufacturing drawing.

PURE DATA, no SolidWorks/COM imports.  A hub slipped over the lift rod's front
end, with a straight Ø6 grip rod rising out of it -- turned steel.  The MHA-DT-30 pin
(U36) match-drilled through hub and rod at assembly carries the drive torque, so
the bore is a plain slip fit.  The nominals drive the part's named equation
globals AND the drawing's coordinate math; the marked-dimension map keeps the
part marks and drawing keeps in lockstep (``test_dt_pinion_lever_drawing.py``).
"""

from __future__ import annotations

from _fit_deviations import deviations
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import printed_deviations
from dt_pinion_lift_rod_spec import FRONT_CHAMFER_MIN as LIFT_ROD_FRONT_CHAMFER_MIN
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
    PIN_HOLE_FROM_MOUTH as PIN_HOLE_FROM_MOUTH,
    PIN_HOLE_Z as PIN_HOLE_Z,
    ROD_DIA as ROD_DIA,
    ROD_DIA_PLACES as ROD_DIA_PLACES,
    ROD_LEN as ROD_LEN,
    ROD_Y0 as ROD_Y0,
    UNIT as UNIT,
    WALL_T as WALL_T,
)

LIFT_ROD_NUMBER = "MHA-DT-17"

# U36: the pin carries the torque, so the hub only has to slide onto the h-band
# 1/4 in lift rod.  Fit audit F23 (drawing-guidelines rule 4, form 1
# (drilled; pinned at assembly); batch-dt/rig/derive_f23.py): the bore is F DRILL
# (.257, form 1), no band, the MHA-DT-17 rod entering by hand its
# acceptance.  No checked stack needs more: with the F drill the throw plane
# keeps 1.78 mm of air to MHA-DT-19's front end against the 0.50 required,
# and the hub can tilt 2.1 deg on the rod over the .32 bore before it is
# pinned (fit-audit batch-dt/rig/derive_f23.py); MHA-DT-00's lever-pin step
# holds the lever square to the rod while the Ø.064 is match-drilled, so the
# pin fixes it square.  BORE_BAND is the F drill's ANALYSIS band, the title
# block's DRILLED HOLES row (.257-.261: .0070-.0118 on the rod), not a
# printed limit.
BORE_BAND = (0.1016, 0.0)  # ANALYSIS (upper, lower) deviations
# drawing-guidelines.md rule 17 (walls .080 target / .060 floor at the worst
# printed bands): the end wall behind the blind bore is what the two .XX
# baselines from face B leave -- the overall length to the crown apex less
# the bore depth.  ENFORCE r1 (#1011) struck its former own band (a tight
# band rescuing a wall, naming no mate); the deeper crown carries it.
END_WALL_ON_AXIS_WORST = (
    OVERALL_FROM_B
    + printed_deviations(OVERALL_FROM_B, OVERALL_FROM_B_PLACES, unit=UNIT)[0]
) - (BORE_DEPTH + printed_deviations(BORE_DEPTH, BORE_DEPTH_PLACES, unit=UNIT)[1])
# Off the axis the dome falls away: at the floor's corner (the largest bore)
# it drops most on the smallest printed SR.
_CAP_R_MIN = CAP_RADIUS + printed_deviations(CAP_RADIUS, 2, unit=UNIT)[0]
_FLOOR_CORNER_R = BORE / 2.0 + deviations(BORE_BAND)[1]
END_WALL_AT_FLOOR_CORNER_WORST = END_WALL_ON_AXIS_WORST - (
    _CAP_R_MIN - (_CAP_R_MIN**2 - _FLOOR_CORNER_R**2) ** 0.5
)
# Rule 17's target, not only its floor, at both stations.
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
    # drawing-simplicity-policy.md `How the repository implements the guidelines` reference sketches: every axial station is
    # printed from face B (the flat mouth face, rule 10's one baseline), but
    # none is any feature's own dimension, so each gets a two-point
    # reference sketch whose single driving dimension IS the value.
    "GripStationReference": {"GripFromB"},
    "PinHoleStationReference": {"PinHoleFromB"},
    "BoreDepthReference": {"BoreDepthFromB"},
    "OverallLengthReference": {"OverallFromB"},
}
# All saved hidden (#880); the drawing's hub detail is created and dimensioned
# while the part shows them (_drawing_hidden_sketches.part_sketches_shown).
REFERENCE_SKETCHES = (
    "GripStationReference",
    "PinHoleStationReference",
    "BoreDepthReference",
    "OverallLengthReference",
)

# Decimal places ARE the tolerance statement (drawing-simplicity-policy.md `How the repository implements the guidelines`); the part authors
# them and the drawing reads them back.  Three on the F drilled bore (.257,
# fit audit F23) and on the drilled pin hole, which take the title
# block's DRILLED HOLES row (Ø.064, +.004/0); two, the inch .XX row,
# everywhere else: the rig's stacks read the grip stations, and no feature on
# the lever is routine enough for .X.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BarrelProfile": {"HubOd": 2, "HubBore": 3},
    "RodProfile": {"RodTipY": 2, "RodDia": ROD_DIA_PLACES},
    "CapProfile": {"CapR": 2},
    "PinHoleProfile": {"PinHoleDia": 3},
    "GripStationReference": {"GripFromB": GRIP_FROM_B_PLACES},
    "PinHoleStationReference": {"PinHoleFromB": 2},
    "BoreDepthReference": {"BoreDepthFromB": BORE_DEPTH_PLACES},
    "OverallLengthReference": {"OverallFromB": OVERALL_FROM_B_PLACES},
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

# drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates): nothing on the lever runs or slides any more -- the pinned hub is a
# static slip fit -- so no surface carries a roughness symbol.
SURFACE_FINISHES = ()

# The match-drill requirement rides the pin hole's own callout (drawing-guidelines.md
# rule 7: notes belong on the feature). The title block supplies the shop's
# inside-corner ceiling; RV-01 preserves the accepted sharp rod-to-hub geometry.
# The grip-parked pose and the drive and peen belong to
# dt_pinion_lever_pin_spec.ASSEMBLY_STEP (LEVER PIN SET).
PIN_HOLE_CALLOUT = f"MATCH-DRILL THRU AT ASSEMBLY ON {LIFT_ROD_NUMBER}"
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:1"
# The hub bore's floor corner (owner audit 2026-11-29, inside-corner seats):
# MHA-DT-17's front end bottoms on that floor and the rod lies anywhere in
# the drilled bore, so one side stands on the corner (g = 0).  The 1/4 end
# mill that flattens the F drill's point leaves its own square corner, and
# the floor's row prints R.008 MAX.  MHA-DT-17's front chamfer, at its least
# leg on the title block's .XXX, clears it by at least the shop's .001
# reading (tolerance-policy.md).  The check lives here, in the lever's
# print-only spec, so the drive train's recipe never reads the lever's print.
BORE_FLOOR_CORNER_R_MAX = 0.2032  # .008
BORE_FLOOR_CORNER_TEXT = f"CORNER R.{round(BORE_FLOOR_CORNER_R_MAX / 0.0254):03d} MAX"
LEVER_SEAT_CORNER_MARGIN = LIFT_ROD_FRONT_CHAMFER_MIN - BORE_FLOOR_CORNER_R_MAX
if LEVER_SEAT_CORNER_MARGIN < 0.0254 - 1e-9:
    raise AssertionError(
        "MHA-DT-16's bore floor corner is not .001 under MHA-DT-17's least front chamfer"
    )

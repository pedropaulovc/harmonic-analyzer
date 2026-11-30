r"""Pure-data contract for MHA-DT-32, the crank handle pivot screw (user ruling U33).

A made slotted shoulder screw turned from 1/4-in cold-finished rod.  The oak
handle MHA-DT-08 spins on the shoulder; the thread screws into the crank arm
MHA-DT-06's #4-40 tapped through hole and the shoulder seats tight on the arm
face, so the shoulder length alone sets the handle's end play.  The tip is
filed flush with the arm's inboard face at assembly (``INSTALLED_CONFIG``).

Local frame: the axis is local +Z.  The slotted head face is at z=0, the head
runs to the under-head face at z=HEAD_LENGTH, the shoulder to the arm seat face
at z=HEAD_LENGTH+SHOULDER_LENGTH, and the threaded section (a thread-relief
groove against the seat face, then the full thread) to the tip at
z=OVERALL_LENGTH.

Pure data with no SolidWorks/COM imports. Both part build and drawing read
these names; import-time assertions catch handle/arm/screw fit regressions
before any CAD runs.

Issue #290: the sheet prints decimal inch (``drawing_unit: in``).  Every
nominal is the exact millimetre decimal of its printed inch value; the screw's
own bands and edge breaks are the inch title block's.  The arm's thickness,
band and tapped-hole edge break stay MHA-DT-06's (dt_crank_hub_geometry).
"""

from __future__ import annotations

import math

import _config
from _fit_deviations import deviations
from _gtol_cylinder import CylinderFace
from _hole_spec import THREAD_MAJOR_MM
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    printed_band_mm,
)
from _surface_finish import MACHINED_UM, SurfaceFinishControl
from _title_block_units import render_number
from dt_crank_handle_butt_cup_spec import (
    BODY_DIA as CUP_BODY_DIA,
    BODY_DIA_TOL as CUP_BODY_DIA_TOL,
    FLOOR_HOLE_DIA as CUP_FLOOR_HOLE_DIA,
    POCKET_CLEARANCE as CUP_POCKET_CLEARANCE,
    POCKET_DIA_LIMITS as CUP_POCKET_DIA_LIMITS,
    POCKET_DEPTH as CUP_POCKET_DEPTH,
    POCKET_DEPTH_TOL as CUP_POCKET_DEPTH_TOL,
    POCKET_WALL_FLOOR_MM as CUP_POCKET_WALL_FLOOR_MM,
    UNIT as CUP_UNIT,
)
from dt_crank_handle_spec import (
    HANDLE_LENGTH,
    PIVOT_BORE_BAND,
    PIVOT_BORE_DIA,
    PIVOT_BORE_FIT_MAX,
)
from dt_crank_hub_geometry import (
    ARM_STOCK_THICKNESS,
    ARM_STOCK_THICKNESS_MAX,
    ARM_STOCK_THICKNESS_MIN,
    ARM_THICKNESS,
    EDGE_BREAK_MAX_MM as ARM_EDGE_BREAK_MAX_MM,
    MM_PER_IN,
)

UNIT = drawing_unit(
    "parts/dt-crank-handle-pivot-screw", _config.parts("dt-crank-handle-pivot-screw")
)


def inch_text(value_mm: float, places: int) -> str:
    """``value_mm`` as this sheet prints it: ``.010``."""
    return render_number(round(value_mm / MM_PER_IN, places), "in", places)


# The screw's own edges take its sheet's title-block break.
EDGE_BREAK_MAX_MM = edge_break_chamfer_mm(unit=UNIT)
_GENERAL_2PL = printed_band_mm(2, unit=UNIT)
_GENERAL_3PL = printed_band_mm(3, unit=UNIT)
# Owner ruling 2026-11-26 (#3743, option A): turned from owned 3/8-in 1018 CF
# bar so the enlarged Ø.262 head cleans up cleanly.
STOCK_DIA = 0.375 * MM_PER_IN

# User ruling 2026-09-29 (ch11 p.14): the head sits recessed in the MHA-DT-35
# butt cup's pocket, which it clears unmatched (owner ruling 2026-11-24, fit
# audit question 15), and bears on the cup floor.
# Owner ruling 2026-11-26 (#3743, option A): Ø.262 at .XXX (+/-.005, .257-.267)
# inside MHA-DT-35's .275 +/-.005 pocket (.270-.280), with a .021 +/-.005 x 45
# degree outer rim break (.016-.026) on the under-head side so the smallest
# break (.016) clears MHA-DT-35's R.015 MAX pocket-floor corner at zero radial
# gap while the smallest head under the largest break still leaves >= 0.1 mm of
# flat bearing annulus outside the broken #20 floor hole.
HEAD_DIA = 6.6548  # .262
HEAD_DIA_TOL = _GENERAL_3PL
HEAD_CHAMFER = 0.5334  # .021
HEAD_CHAMFER_TOL = _GENERAL_3PL
HEAD_CHAMFER_LIMITS = (
    round(HEAD_CHAMFER - HEAD_CHAMFER_TOL, 6),
    round(HEAD_CHAMFER + HEAD_CHAMFER_TOL, 6),
)  # .016-.026
# User ruling 2026-09-29 (MHA-DT-32 machinist review): with the slot's own
# band below, the worst case leaves a real web under the slot.  Banded (Codex
# P2 on #1139, user ruling 2026-09-30): a looser head, at the widest fitted end
# play, stood proud of the cup.
HEAD_LENGTH = 3.9878  # .157
HEAD_LENGTH_TOL = _GENERAL_3PL
SLOT_WIDTH = 1.016  # .04
# Banded (MHA-DT-32 re-review): at .X the slot could print as nothing.
SLOT_DEPTH = 1.016  # .04
SLOT_DEPTH_TOL = _GENERAL_2PL

# The running surface in the oak bore (#290 fit F12).  The shoulder's limits
# are the owner's (owner ruling 2026-11-24, fit audit question 14: "limits
# .1535-.1585"), turned to on their own: nothing is read off the handle.
# MHA-DT-08's bore is a plain #20 drilled hole at DRILLED HOLES, .1610-.1650,
# so the largest shoulder clears the smallest bore by .0025
# (SHOULDER_CLEARANCE_MIN below) and the title block's .156 ±.005 would leave
# none (delegated ruling 2026-11-25 (Main), no precedent; owner review #2144
# (D35: MHA-DT-32's shoulder keeps owner Q14's .1535-.1585 as a necessity
# band; Q14's trial retired with D26)).  (upper, lower)
# deviations; the model carries the band natively.  The tenon keeps the
# rule-17 floor of oak over its bore.
SHOULDER_DIA = 3.9624  # .1560
SHOULDER_DIA_BAND = (0.0635, -0.0635)  # .1535-.1585
# The shoulder's thread-end face is the seat on the arm face.  Under the
# title block's edge break on it and on the tapped mouth, a #6-32 left no
# seat (local review of 1f3067ef2); a larger collar cannot pass the oak bore
# (local review of fbf82ad96).  So the thread is #4-40 (user ruling
# 2026-09-30) and the sheet breaks the seat edge .004 max, as MHA-DT-06 does its
# tapped mouth.
SEAT_EDGE_BREAK_MAX = 0.1016  # .004
# Arm face to head underside (bearing on MHA-DT-35 cup floor). Per user ruling
# 2026-09-29, the shoulder is turned to suit the bonded handle (measured
# ferrule arm face to cup floor plus end play), so no handle-stack part carries
# a band for it. Model holds nominal stack plus nominal end play as a reference.
END_PLAY_RANGE = (0.254, 1.016)  # .010-.040
END_PLAY_NOMINAL = 0.508  # .020
# Cup face sits on handle basic length, so arm face to cup floor is handle
# length minus pocket depth.
HANDLE_STACK_NOMINAL = round(HANDLE_LENGTH - CUP_POCKET_DEPTH, 6)
SHOULDER_LENGTH = round(HANDLE_STACK_NOMINAL + END_PLAY_NOMINAL, 6)

# #4-40 (user ruling 2026-09-30): leaves a shoulder seat on the arm and clears
# 1.5D engagement in the 5/16-in arm at worst case (U33b exception retired).
THREAD_SIZE = "#4-40"
# Threaded section modeled as a cylinder at basic #4 major diameter.
THREAD_MODEL_DIA = THREAD_MAJOR_MM[THREAD_SIZE]
# .38 at .XX +/-.01 (#2314): shortest thread minus relief and 1.5 pitches of
# die run-in still gives full thread across the 5/16-in arm, so arm thickness
# governs worst-case engagement. Cut proud and filed flush at assembly.
THREAD_LENGTH = 9.652  # .38
# 45-deg tip chamfer inside thread depth (45 deg held by equation; axial leg
# prints .015 MAX via swTolMAX, inside 17/24 H = .0153; #290 review of
# b28d38a16 dropped the minimum band).
TIP_CHAMFER = 0.381  # .015
TIP_CHAMFER_BAND = (0.0, -TIP_CHAMFER)  # sharp up to .015
TIP_CHAMFER_TOL_TYPE = 6  # swTolType_e.swTolMAX
# Title block states UN thread class, so callout omits class.
THREAD_CALLOUT = f"{THREAD_SIZE} UNC"
THREADS_PER_IN = 40
THREAD_PITCH = MM_PER_IN / THREADS_PER_IN
# #4-40 external minor diameter (assumption, not sourced from ASME B1.1 in repo):
# basic UN profile with P/8 root flat gives major - 1.299038 P = 2.020 mm;
# UNR-2A ref max (0.1114 in - 1.226869 P) gives 0.0807 in = 2.051 mm. Relief
# floor stays at or below the smaller value so die lead clears.
THREAD_MAJOR_2A_MAX_IN = 0.1114
THREAD_MINOR_BASIC_ROOT = THREAD_MODEL_DIA - 1.5 * math.sqrt(3.0) / 2.0 * THREAD_PITCH
THREAD_MINOR_UNR_2A_MAX = (
    THREAD_MAJOR_2A_MAX_IN - 1.226869 / THREADS_PER_IN
) * MM_PER_IN
# Deepest die-cut root estimate (local review of 21bb244c5; assumption from
# Machinery's Handbook #4-40 UNC-2A min pitch dia 0.0925 in minus 0.649519 P):
# 0.0763 in = 1.937 mm.
THREAD_PD_2A_MIN_IN = 0.0925
THREAD_MINOR_2A_MIN_EST = (
    THREAD_PD_2A_MIN_IN - 0.649519 / THREADS_PER_IN
) * MM_PER_IN
# MHA-DT-06 prints tapped mouth .122 MAX (local review of aed772158). Under
# #4-40 2B pitch dia 0.0958-0.0991 in vs 2A min 0.0925 in (Machinery's
# Handbook), screw axis float reaches 0.084 mm.
TAPPED_MOUTH_DIA_MAX = 3.0988  # .122
THREAD_PD_2B_MAX_IN = 0.0991
THREAD_FIT_OFFSET_MAX = round(
    (THREAD_PD_2B_MAX_IN - THREAD_PD_2A_MIN_IN) / 2.0 * MM_PER_IN, 6
)
# Thread relief (Main's ruling on the die-runout doubt): a groove in the first
# RELIEF_WIDTH of the threaded section, against the seat face, so the die's
# incomplete lead threads run out into air and the shoulder pulls down tight on
# the arm face.
# At the title block's .XXX band (#290 review of d72bdd039: a ±.002 band
# named no mate): Ø.070 ±.005 keeps the largest relief, .075, under the
# deepest die-cut root estimated above, about .0763, as the old Ø.073 ±.002
# did (Codex P1 on #1139: a looser relief could stand above the root and,
# with the lead, reach past the shoulder's seat).  The smallest, .065, is the
# neck the area note below allows for.
RELIEF_DIA = 1.778  # .070
RELIEF_DIA_MAX = round(RELIEF_DIA + _GENERAL_3PL, 6)
# Routine at .XX (the MHA-DT-32 machinist review of crank-v4-16 called a
# tighter band over-specification): the straight floor past the longest lead
# keeps 1.5 #4-40 pitches of die run-out (local review of 20dac9d3f: the lead
# is not floor), and the widest still leaves the 1.5D engagement.
RELIEF_WIDTH = 2.286  # .09
# A 45-degree lead from the relief floor up into the seat face, so the groove
# leaves no sharp inside corner.  It keeps the lead inside the #4-40 thread
# major, i.e. inside the arm's tapped hole, so the whole seat annulus that
# bears on the arm face stays flat.  The 45 degrees is enforced in the model by
# an equation, and the lead's axial size prints with an "X 45 DEG" callout at
# three places (MHA-DT-32 re-review: a loose lead could print as nothing).
RELIEF_LEAD = 0.3048  # .012
# The title block's .XXX +/-.005 (#2314): the longest lead still stays inside
# the thread major (SEAT_FLAT_INNER_DIA_MAX below) and the shortest relief
# keeps its die run-out floor.  The limits below feed only the worst-case
# checks.
RELIEF_LEAD_TOL = _GENERAL_3PL
RELIEF_LEAD_LIMITS = (
    round(RELIEF_LEAD - RELIEF_LEAD_TOL, 6),
    round(RELIEF_LEAD + RELIEF_LEAD_TOL, 6),
)
CHAMFER_CALLOUT = "X 45 DEG"
# Each functional size names what it serves at its callout (#290 review of
# 29af6f44d, rule 4): the three-place relief lead stays inside the arm's
# tapped thread, so the seat annulus stays flat.  The tip chamfer's
# single limit is the thread start (#290 review of d72bdd039: functional
# words, not the die).  The relief prints at the title block's band and says
# what it clears.  The 45-degree lead's own native dimension prints in
# detail A (#2172), with words only as its callout (#290 review of
# b28d38a16 took the lead off the relief's Ø callout).
# Rows of 18 characters at most keep each block clear of the extension lines
# beside it (farm r8 of f5256bf3d).
TIP_CHAMFER_CALLOUT = f"{CHAMFER_CALLOUT};\nTHREAD START"
RELIEF_CALLOUT = "UNDER THREAD ROOT"
RELIEF_LEAD_CALLOUT = f"{CHAMFER_CALLOUT}\nLEAD, INSIDE\nMHA-DT-06 THREAD"
SEAT_FLAT_INNER_DIA = RELIEF_DIA + 2.0 * RELIEF_LEAD
# ... and at its printed worst: the largest relief under the longest lead.
SEAT_FLAT_INNER_DIA_MAX = round(RELIEF_DIA_MAX + 2.0 * RELIEF_LEAD_LIMITS[1], 6)

SEAT_STATION = HEAD_LENGTH + SHOULDER_LENGTH
RELIEF_END_STATION = SEAT_STATION + RELIEF_WIDTH
OVERALL_LENGTH = SEAT_STATION + THREAD_LENGTH

SURFACE_FINISHES = (
    SurfaceFinishControl(
        "pivot_shoulder",
        MACHINED_UM,
        CylinderFace(
            SHOULDER_DIA,
            contains_z_mm=HEAD_LENGTH + SHOULDER_LENGTH / 2.0,
        ),
        display_unit=UNIT,
    ),
)


def _limits(nominal: float, band: tuple[float, float]) -> tuple[float, float]:
    """``(minimum, maximum)`` of an ``(upper, lower)`` deviation band."""
    upper, lower = band
    return round(nominal + lower, 6), round(nominal + upper, 6)


SHOULDER_DIA_MIN, SHOULDER_DIA_MAX = _limits(SHOULDER_DIA, SHOULDER_DIA_BAND)
THREAD_LENGTH_MIN = round(THREAD_LENGTH - _GENERAL_2PL, 6)
THREAD_LENGTH_MAX = round(THREAD_LENGTH + _GENERAL_2PL, 6)
# The handle's #20 drilled bore as accepted (MHA-DT-08: DRILLED HOLES,
# .1610-.1650), an analysis band read only here and by the head checks.
_BORE_LOWER, _BORE_UPPER = deviations(PIVOT_BORE_BAND)
HANDLE_BORE_MIN = round(PIVOT_BORE_DIA + _BORE_LOWER, 6)
HANDLE_BORE_MAX = round(PIVOT_BORE_DIA + _BORE_UPPER, 6)

# Head top below the cup's face at nominal: the head reads recessed in
# the cup (the photographs).
HEAD_RECESS_NOMINAL = round(HANDLE_LENGTH - (SHOULDER_LENGTH + HEAD_LENGTH), 6)
# ... and at the printed worst case (Codex P2 on #1139): the shallowest pocket
# over the longest head, with the handle pushed to the arm so the fitted end
# play opens under the head at its widest.  The shoulder is fitted to the
# cup floor, so neither the handle stack nor the cup overall enters.
HEAD_RECESS_WORST = round(
    (CUP_POCKET_DEPTH - CUP_POCKET_DEPTH_TOL)
    - (HEAD_LENGTH + HEAD_LENGTH_TOL)
    - END_PLAY_RANGE[1],
    6,
)
# The pocket is end-milled to its own limits, not matched to the head (owner
# ruling 2026-11-24, fit audit question 15), so its wall is judged at the
# pocket's own upper limit, inside the smallest cup body, at the cup's outer
# face, where the pocket mouth and the body's face edge each take the cup
# sheet's edge break (#2170).
POCKET_MAX = CUP_POCKET_DIA_LIMITS[1]
CUP_POCKET_WALL_MIN = round(
    ((CUP_BODY_DIA - CUP_BODY_DIA_TOL) - POCKET_MAX) / 2.0
    - 2.0 * edge_break_chamfer_mm(unit=CUP_UNIT),
    6,
)
# The slot's worst-case web: the shortest head under the deepest slot.
SLOT_WEB_MIN = round(
    HEAD_LENGTH - HEAD_LENGTH_TOL - (SLOT_DEPTH + SLOT_DEPTH_TOL), 6
)
TIP_CHAMFER_MAX = TIP_CHAMFER  # the printed single limit
# Under-head bearing annulus on the cup floor at the worst case: the smallest
# head less its largest under-head outer break, over the largest drilled floor
# hole plus its largest mouth break (the cup sheet's edge break), on the narrow
# side with the head pushed off-centre as far as its running play allows (local
# review of fbf82ad96: the concentric figure overstated it).  The play is the
# smaller of the head's in the pocket and the shoulder's in the floor hole.
_FLOOR_HOLE_MAX = CUP_FLOOR_HOLE_DIA + drilled_oversize_mm(unit=CUP_UNIT)
HEAD_BEARING_RADIAL_CONCENTRIC_MIN = round(
    ((HEAD_DIA - HEAD_DIA_TOL) - _FLOOR_HOLE_MAX) / 2.0
    - HEAD_CHAMFER_LIMITS[1]
    - edge_break_chamfer_mm(unit=CUP_UNIT),
    6,
)
HEAD_RUNNING_OFFSET_MAX = round(
    min(CUP_POCKET_CLEARANCE[1] / 2.0, (_FLOOR_HOLE_MAX - (SHOULDER_DIA + SHOULDER_DIA_BAND[1])) / 2.0),
    6,
)
HEAD_BEARING_RADIAL_MIN = round(HEAD_BEARING_RADIAL_CONCENTRIC_MIN - HEAD_RUNNING_OFFSET_MAX, 6)
# Wood-on-steel running clearance, on diameter, at its least: the smallest
# #20 bore over the largest shoulder, .1610 - .1585 = .0025 (0.0635 mm).
SHOULDER_CLEARANCE_MIN = round(HANDLE_BORE_MIN - SHOULDER_DIA_MAX, 6)
# Engagement in the MHA-DT-06 tapped through hole.  The relief sits in the arm's
# first RELIEF_WIDTH below the seat face, so only the full thread beyond it
# engages, and never deeper than the arm is thick.  The drawing-simplicity
# policy's 1.5D rule holds at the worst case, with no exception.
ENGAGEMENT_RULE_D = 1.5
ENGAGEMENT_FLOOR = ENGAGEMENT_RULE_D * THREAD_MODEL_DIA
# The arm is 5/16-in cold-finished flat bar left at stock thickness
# (dt_crank_hub_geometry.ARM_STOCK_THICKNESS).  Its sheet prints the thickness
# as a reference to that stock (Codex #892: a toleranced 8.0 took the .X band
# and accepted a 7.2 arm, 1.02D), so the accepted arm runs the mill's
# ARM_STOCK_THICKNESS_MIN to ARM_STOCK_THICKNESS_MAX.
ARM_PRINTED_THICKNESS_MAX = ARM_STOCK_THICKNESS_MAX
# The relief width is a routine .XX size; the #4-40 thread clears the 1.5D
# rule with it at .XX (asserted below).
RELIEF_WIDTH_MAX = round(RELIEF_WIDTH + _GENERAL_2PL, 6)
RELIEF_WIDTH_MIN = round(RELIEF_WIDTH - _GENERAL_2PL, 6)
# The straight floor the die's incomplete teeth run out into: the shortest
# relief less the longest lead.
RELIEF_FLOOR_MIN = round(RELIEF_WIDTH_MIN - RELIEF_LEAD_LIMITS[1], 6)
# MHA-DT-06's title-block edge break on the tapped hole's inboard exit edge
# takes up to its size of thread off the arm end of the engagement.
TAP_EXIT_BREAK = ARM_EDGE_BREAK_MAX_MM
# The tip chamfer's threads are partial, so full thread ends TIP_CHAMFER short
# of the tip: FULL_THREAD_REACH is the full-thread end measured from the seat
# face.  Which side governs each case is the smaller term of the min().  The
# shortest reach takes the longest printed chamfer (Codex P2 on #1138: the
# nominal chamfer overstated it, and with it the filing allowance).
FULL_THREAD_REACH_NOMINAL = round(THREAD_LENGTH - TIP_CHAMFER, 6)
FULL_THREAD_REACH_MIN = round(THREAD_LENGTH_MIN - TIP_CHAMFER_MAX, 6)
FULL_THREAD_NOMINAL = round(
    min(FULL_THREAD_REACH_NOMINAL, ARM_THICKNESS) - RELIEF_WIDTH, 6
)
# Worst case in the thinnest stock arm: min(full-thread reach, the thinnest
# arm less the exit break) - the widest relief.
FULL_THREAD_WORST = round(
    min(FULL_THREAD_REACH_MIN, ARM_STOCK_THICKNESS_MIN - TAP_EXIT_BREAK)
    - RELIEF_WIDTH_MAX,
    6,
)
ENGAGEMENT_GOVERNED_BY = (
    "arm"
    if ARM_STOCK_THICKNESS_MIN - TAP_EXIT_BREAK <= FULL_THREAD_REACH_MIN
    else "screw"
)
# Worst case in an arm at its printed maximum: the screw always governs.
FULL_THREAD_WORST_PRINTED_ARM = round(
    min(FULL_THREAD_REACH_MIN, ARM_PRINTED_THICKNESS_MAX - TAP_EXIT_BREAK)
    - RELIEF_WIDTH_MAX,
    6,
)
FULL_THREAD_NOMINAL_DIAMETERS = FULL_THREAD_NOMINAL / THREAD_MODEL_DIA
FULL_THREAD_WORST_DIAMETERS = FULL_THREAD_WORST / THREAD_MODEL_DIA
FULL_THREAD_WORST_PRINTED_ARM_DIAMETERS = (
    FULL_THREAD_WORST_PRINTED_ARM / THREAD_MODEL_DIA
)
# User ruling 2026-09-29 (ch11 p.14 re-check): the photographs show no screw
# end on the arm's inboard face, so the screw is cut long, seated with its
# threadlocker, then filed flush with that face and its edge broken.  The
# drive train places that fitted state as the INSTALLED configuration (the
# MHA-DT-30 precedent); the default stays the as-turned screw the sheet prints.
# Filing removes at most FILE_ALLOWANCE_MAX, and even the shortest screw in
# the thickest stock arm carries full thread past the face before filing, so
# nothing of the tip chamfer survives and the arm still governs engagement.
INSTALLED_CONFIG = "INSTALLED"
# Flush with the modelled arm.
INSTALLED_THREAD_LENGTH = ARM_THICKNESS
INSTALLED_TIP_CHAMFER = EDGE_BREAK_MAX_MM
ARM_STOCK_THICKNESS_MAX = 2.0 * ARM_STOCK_THICKNESS - ARM_STOCK_THICKNESS_MIN
FILE_ALLOWANCE_MAX = round(THREAD_LENGTH_MAX - ARM_STOCK_THICKNESS_MIN, 6)
FILE_ALLOWANCE_MIN = round(FULL_THREAD_REACH_MIN - ARM_STOCK_THICKNESS_MAX, 6)
# The fitted shoulder, stated once (user ruling 2026-09-29, after the
# MHA-DT-32 machinist review), on the shoulder length it sets: under-head to
# seat face is the bonded handle's ferrule outer face to cup floor plus the
# end play (#290 review of b28d38a16: in a general note the fit-up had no
# leader and no dimension of its own).  The handle is measured, not the arm:
# the shoulder seats on the arm face and the handle runs between it and the
# head (#290 review of d72bdd039 read "ARM FACE" on the ferrule as a second
# arm face).  The sheet carries no general note.
SHOULDER_LENGTH_CALLOUT = (
    "FACED TO SUIT BONDED MHA-DT-08: MHA-DT-34 OUTER\n"
    f"FACE TO MHA-DT-35 FLOOR + {inch_text(END_PLAY_RANGE[0], 3)}-"
    f"{inch_text(END_PLAY_RANGE[1], 3)} END PLAY"
)
# The head's bands: its diameter keeps a bearing annulus on the cup floor
# outside the floor hole, its length keeps it below the cup's face.
HEAD_DIA_CALLOUT = "BEARS ON\nMHA-DT-35\nFLOOR"
HEAD_LENGTH_CALLOUT = "KEEPS HEAD BELOW\nMHA-DT-35 FACE"
# The seat edge's break, on a leader to that edge, names what seats there.
SEAT_EDGE_NOTE = (
    f"SEAT EDGE BREAK {inch_text(SEAT_EDGE_BREAK_MAX, 3)} MAX;\n"
    "SEATS ON MHA-DT-06 ARM FACE"
)

# The shoulder's seat on the arm face: from the arm's printed maximum mouth
# (the larger of it and the relief lead's envelope) out to the smallest
# shoulder less its seat break, less the screw's float off the
# hole's axis on the narrow side.
SEAT_CONTACT_INNER_DIA = max(TAPPED_MOUTH_DIA_MAX, SEAT_FLAT_INNER_DIA_MAX)
SEAT_CONTACT_OUTER_DIA_MIN = round(SHOULDER_DIA_MIN - 2.0 * SEAT_EDGE_BREAK_MAX, 6)
SEAT_RADIAL_MIN = round(
    (SEAT_CONTACT_OUTER_DIA_MIN - SEAT_CONTACT_INNER_DIA) / 2.0 - THREAD_FIT_OFFSET_MAX, 6
)
SEAT_FLAT_ANNULUS_AREA = math.pi / 4.0 * (SHOULDER_DIA**2 - TAPPED_MOUTH_DIA_MAX**2)
SEAT_FLAT_ANNULUS_AREA_MIN = (
    math.pi / 4.0 * (SEAT_CONTACT_OUTER_DIA_MIN**2 - SEAT_CONTACT_INNER_DIA**2)
)
# The relief neck is the screw's weakest section: pi/4 x .070^2 = 2.48 mm^2
# against the #4-40 UNC tensile stress area of 0.00604 in^2 = 3.90 mm^2, about
# 64 percent (55 percent at the smallest, .065).  Seating torque is therefore
# limited by the neck, not the thread; the handle's working load is a hand
# grip and never loads it axially.
NECK_AREA = math.pi / 4.0 * RELIEF_DIA**2
TENSILE_STRESS_AREA = 0.00604 * MM_PER_IN**2
NECK_TO_STRESS_AREA = NECK_AREA / TENSILE_STRESS_AREA

for _ok, _what in (
    (
        END_PLAY_RANGE[0] <= END_PLAY_NOMINAL <= END_PLAY_RANGE[1],
        "the modelled end play is outside the fitted band",
    ),
    (SHOULDER_CLEARANCE_MIN > 0.0, "shoulder can bind in the oak bore"),
    (
        abs(PIVOT_BORE_FIT_MAX - HANDLE_BORE_MAX) < 1e-6,
        "MHA-DT-08's tenon walls read a bore other than its largest accepted",
    ),
    (
        RELIEF_DIA_MAX <= min(THREAD_MINOR_BASIC_ROOT, THREAD_MINOR_UNR_2A_MAX),
        f"relief floor stands above the {THREAD_SIZE} external minor diameter",
    ),
    (RELIEF_WIDTH < THREAD_LENGTH, "relief consumes the whole thread section"),
    (RELIEF_LEAD < RELIEF_WIDTH, "relief lead consumes the relief floor"),
    (
        SEAT_FLAT_INNER_DIA_MAX < THREAD_MODEL_DIA,
        "relief lead reaches past the thread major into the seat annulus",
    ),
    (SEAT_FLAT_ANNULUS_AREA_MIN > 0.0, "no flat seat annulus is left"),
    (SEAT_RADIAL_MIN >= 0.2, "the shoulder's seat on the arm face is under 0.2 radial"),
    (
        TAPPED_MOUTH_DIA_MAX > THREAD_MODEL_DIA + 2.0 * 0.05,
        "the printed tapped mouth leaves no room to deburr the thread's start",
    ),
    (
        RELIEF_DIA_MAX <= THREAD_MINOR_2A_MIN_EST,
        "the largest relief stands above the deepest die-cut root",
    ),
    (
        RELIEF_FLOOR_MIN >= 1.5 * THREAD_PITCH,
        "the shortest relief's straight floor is under 1.5 pitches of die run-out",
    ),
    (
        FULL_THREAD_WORST >= ENGAGEMENT_FLOOR,
        "stock-arm worst-case engagement is under the 1.5D rule",
    ),
    (
        FULL_THREAD_WORST_PRINTED_ARM >= ENGAGEMENT_FLOOR,
        "printed-arm worst-case engagement is under the 1.5D rule",
    ),
    (
        FILE_ALLOWANCE_MIN > 0.0,
        "shortest screw's full thread does not reach the thickest stock arm's "
        "inboard face, so it cannot be filed flush on full thread",
    ),
    (
        TIP_CHAMFER_MAX <= 0.61343 * THREAD_PITCH,
        f"tip chamfer cuts deeper than the {THREAD_SIZE} thread (17/24 H)",
    ),
    (
        TIP_CHAMFER + RELIEF_WIDTH < THREAD_LENGTH_MIN,
        "tip chamfer and relief leave no full thread",
    ),
    (HEAD_DIA > HANDLE_BORE_MAX, "head passes through the handle bore"),
    (HEAD_DIA + HEAD_DIA_TOL < STOCK_DIA, "head is not turnable from 3/8-in rod"),
    (
        # Owner ruling B on #1375 & option A on #3743: the cup body holds >= .060.
        CUP_POCKET_WALL_MIN >= CUP_POCKET_WALL_FLOOR_MM,
        "the MHA-DT-35 pocket at its .280 limit leaves under its .060 "
        "wall at the cup's broken face",
    ),
    (
        # Fit audit question 15: the head at its own band clears any pocket
        # inside the pocket's limits, and the cup books that clearance.
        abs(CUP_POCKET_CLEARANCE[0] - (CUP_POCKET_DIA_LIMITS[0] - (HEAD_DIA + HEAD_DIA_TOL)))
        < 1e-6
        and abs(
            CUP_POCKET_CLEARANCE[1] - (CUP_POCKET_DIA_LIMITS[1] - (HEAD_DIA - HEAD_DIA_TOL))
        )
        < 1e-6
        and CUP_POCKET_CLEARANCE[0] > 0.0,
        "the MHA-DT-35 pocket clearance is not the head's band in the pocket's limits",
    ),
    (HEAD_BEARING_RADIAL_MIN >= 0.1, "under 0.1 mm of under-head bearing on the cup floor"),
    (
        CUP_FLOOR_HOLE_DIA > SHOULDER_DIA_MAX,
        "the MHA-DT-35 floor hole does not pass the shoulder",
    ),
    (HEAD_RECESS_NOMINAL >= 0.0, "the head stands proud of the cup at nominal"),
    (
        HEAD_RECESS_WORST > 0.0,
        "the longest head stands proud of the shallowest cup pocket at full end play",
    ),
    (SHOULDER_DIA_MIN > THREAD_MODEL_DIA, "shoulder has no seat annulus"),
    (
        HEAD_LENGTH - SLOT_DEPTH >= WALL_TARGET_MM,
        "under .080 of head remains under the slot",
    ),
    (SLOT_WEB_MIN >= WALL_FLOOR_MM, "under .060 of head remains under the slot at its limits"),
):
    if not _ok:
        raise AssertionError(f"MHA-DT-32: {_what}")

# Axial locations reference the faced tip (MHA-DT-32 re-reviews, 2026-09-29):
# seat face sits at ThreadLength (.XX), under-head face at reference
# ShoulderLength (fitted to bonded handle), and head face at reference
# OverallLength. HeadLength, SlotDepth, ReliefWidth, ReliefLead, and TipChamfer
# are local feature sizes. (A head-face origin would couple ThreadLength to the
# fitted handle stack.)
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "ScrewProfile": {
        "HeadDia",
        "HeadLength",
        "ShoulderDia",
        "ShoulderLength",
        "ThreadLength",
        "ReliefDia",
        "ReliefWidth",
        "ReliefLead",
        "TipChamfer",
    },
    "SlotProfile": {"SlotWidth"},
    "DriverSlot": {"SlotDepth"},
    "StationReference": {"OverallLength"},
}
# Decimal places select the general tolerance (rule 3):
# - 4 places: ShoulderDia (.1535-.1585 limits, owner ruling 2026-11-24 Q14).
# - 3 places: HeadDia, HeadLength, ReliefDia, ReliefLead, TipChamfer (MAX).
# - 2 places: ReliefWidth, ThreadLength, SlotWidth, SlotDepth, and references
#   (ShoulderLength, OverallLength).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "ScrewProfile": {
        "HeadDia": 3,
        "HeadLength": 3,
        "ShoulderDia": 4,
        "ShoulderLength": 2,
        "ThreadLength": 2,
        "ReliefDia": 3,
        "ReliefWidth": 2,
        "ReliefLead": 3,
        "TipChamfer": 3,
    },
    "SlotProfile": {"SlotWidth": 2},
    "DriverSlot": {"SlotDepth": 2},
    "StationReference": {"OverallLength": 2},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked MHA-DT-32 dimension needs authored places")
REFERENCE_DIMENSIONS = frozenset({"OverallLength", "ShoulderLength"})

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW\nSCALE 1:1"

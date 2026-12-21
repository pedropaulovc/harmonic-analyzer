r"""Pure-data contract for MHA-DT-32, the crank handle pivot screw (user ruling U33).

A made slotted shoulder screw at a printed length.  The oak handle MHA-DT-08
spins on the shoulder, the loose brass ring MHA-DT-34 between it and the arm;
the thread screws into the crank arm MHA-DT-06's #4-40 tapped through hole
and the shoulder seats tight on the arm face.  Owner rulings 2026-12-20
(#4694: "ring should be actually a cup glued to handle and screw goes through
it", his section sketch): the shoulder passes through the floor of the steel
cup MHA-DT-40 glued in MHA-DT-08's end; the Ø.300 slotted head sits inside
the cup and bears on the cup's floor when the handle is drawn outward; its
slot runs right across the head and stops at the cup (the book photographs).
The end play is the printed shoulder less the ring, MHA-DT-08's overall and
back the cup's depth: 2.035 - .280 - 1.900 + .175 = .030 +/-.020, nothing cut
to a measured stack.  The head's face is filed to fit, .000-.015 below the
cup's rim with the handle pushed onto the ring, never proud (owner feedback
2026-12-20, #4694: flush as in the photographs); its length is REF.  The tip
is filed flush with the arm's inboard face at assembly (``INSTALLED_CONFIG``).

Route (settled before drawing, Main's condition of 2026-12-02): turned from
the owned 1/2 in 1018 rod between the 3-jaw and the tailstock dead centre in
the tip's centre hole, the route MHA-DT-32's reviewed traveler already runs
on a Ø.156 x 2.20 shoulder.  The Ø.172 shoulder is 2.035 long, 11.8 x its
diameter.  The slot is hacksawed across the head.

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

from _fit_deviations import deviations
from _gtol_cylinder import CylinderFace
from _hole_spec import THREAD_MAJOR_MM
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import edge_break_chamfer_mm, printed_band_mm
from _surface_finish import MACHINED_UM, SurfaceFinishControl
from _title_block_units import render_number
from dt_crank_handle_ferrule_spec import (
    BORE_DIA_MIN as RING_BORE_DIA_MIN,
    LENGTH as RING_LENGTH,
    LENGTH_TOL as RING_LENGTH_TOL,
)
from dt_crank_handle_cup_spec import (
    BORE_DIA_MIN as CUP_BORE_DIA_MIN,
    BORE_ECCENTRICITY as CUP_BORE_ECCENTRICITY,
    DEPTH as CUP_DEPTH,
    DEPTH_TOL as CUP_DEPTH_TOL,
    FLOOR_HOLE_DIA_MAX as CUP_HOLE_DIA_MAX,
    FLOOR_HOLE_DIA_MIN as CUP_HOLE_DIA_MIN,
)
from dt_crank_handle_spec import (
    OVERALL_LENGTH as HANDLE_OVERALL_LENGTH,
    OVERALL_LENGTH_PLACES as HANDLE_OVERALL_LENGTH_PLACES,
    PIVOT_BORE_BAND,
    PIVOT_BORE_DIA,
    UNIT as HANDLE_UNIT,
)
from dt_crank_hub_geometry import (
    ARM_STOCK_THICKNESS,
    ARM_STOCK_THICKNESS_MAX,
    ARM_STOCK_THICKNESS_MIN,
    ARM_THICKNESS,
    EDGE_BREAK_MAX_MM as ARM_EDGE_BREAK_MAX_MM,
    MM_PER_IN,
)

UNIT = "in"


def inch_text(value_mm: float, places: int) -> str:
    """``value_mm`` as this sheet prints it: ``.010``."""
    return render_number(round(value_mm / MM_PER_IN, places), "in", places)


# The screw's own edges take its sheet's title-block break.
EDGE_BREAK_MAX_MM = edge_break_chamfer_mm(unit=UNIT)
_GENERAL_2PL = printed_band_mm(2, unit=UNIT)
_GENERAL_3PL = printed_band_mm(3, unit=UNIT)
# The owned 1/2 in 1018 cold-finished round (shop-equipment stock
# 1018-round-1-2).
STOCK_DIA = 0.5 * MM_PER_IN

# The head (book photographs: the slotted head is about .75 of the cup's
# rim, its face about flush with the rim): Ø.300 at the title block's .XXX
# row, so it bears on MHA-DT-40's floor outside the 3/16 hole and clears its
# bore at every limit.  Its length is made to fit ([dwg.spec.fit-necessity];
# owner feedback 2026-12-20, #4694: "appears more sunk in ... than in device
# pic"): parted off long, then its face filed at the bench until it stands
# HEAD_FIT_RECESS below the cup's rim with MHA-DT-08 pushed onto MHA-DT-34 on
# the shoulder (HEAD_STACK below).  The sheet prints the length as REF, the
# model's .140, and the fit as the requirement.
HEAD_DIA = 7.62  # .300
HEAD_DIA_TOL = _GENERAL_3PL
HEAD_FIT_RECESS = (0.0, 0.381)  # .000-.015 below the rim, never proud
HEAD_LENGTH = 3.556  # .140 REF
# The head's outer under-head edge: .020 X 45 at the title block's .XXX row
# (.015-.025), so the smallest break clears MHA-DT-40's R.012 MAX floor
# corner with the head against the cup's bore (dt_crank_handle_head_seat_spec).
# At .XX the smallest (.010) would land on that corner and stand the head off
# the floor.
HEAD_CHAMFER = 0.508  # .020
HEAD_CHAMFER_TOL = _GENERAL_3PL
HEAD_CHAMFER_LIMITS = (
    round(HEAD_CHAMFER - HEAD_CHAMFER_TOL, 6),
    round(HEAD_CHAMFER + HEAD_CHAMFER_TOL, 6),
)  # .015-.025
# The slot, hacksawed right across the head (one blade's kerf), .03 wide and
# deep at the .XX row.
SLOT_WIDTH = 0.762  # .03
SLOT_DEPTH = 0.762  # .03
SLOT_DEPTH_TOL = _GENERAL_2PL

# The running surface in the oak hole (#290 fit F12): Ø.172 at the title
# block's .XXX row (owner ruling 2026-12-02: "shoulder Ø.172 +/-.005"), which
# clears MHA-DT-08's 3/16 drilled hole and the MHA-DT-34 ring's (.1875 and
# up) by .0105 at the least.
SHOULDER_DIA = 4.3688  # .172
SHOULDER_DIA_TOL = _GENERAL_3PL
# Under-head face to seat face, 2.035 at the .XXX row: the end play's
# controlling length (MHA-DT-34 .280 + MHA-DT-08's 1.900 - MHA-DT-40's
# .175 depth + .030 of play).
SHOULDER_LENGTH = 51.689  # 2.035
SHOULDER_LENGTH_TOL = _GENERAL_3PL
# The shoulder's thread-end face is the seat on the arm face.  Under the
# title block's edge break on it and on the tapped mouth, a #6-32 left no
# seat (local review of 1f3067ef2); so the thread is #4-40 (user ruling
# 2026-09-30).  The Ø.172 shoulder (owner ruling 2026-12-02) leaves the seat
# under the title block's own edge break, so no tighter break prints.
SEAT_EDGE_BREAK_MAX = EDGE_BREAK_MAX_MM

# The handle's end play, the head's travel off the cup floor with the oak
# pushed to the ring: the shoulder less the ring and MHA-DT-08's overall, back
# the cup's depth (its rim glued flush with the oak's end face), each at the
# title block's .XXX row.  Nothing is cut to a measured stack (owner ruling
# 2026-12-02); the coordinator's 2026-12-20 ruling takes the four-term stack
# at title-block bands, .010-.050, rather than tighten a band to hold the
# kit's .040: a wooden grip with a little more end float fails nothing.  The
# nominal keeps it from binding at the tightest stack.  The head's filed
# length (HEAD_FIT_RECESS) is not one of its terms.
END_PLAY_NOMINAL = round(
    SHOULDER_LENGTH - RING_LENGTH - HANDLE_OVERALL_LENGTH + CUP_DEPTH, 6
)
_OVERALL_TOL = printed_band_mm(HANDLE_OVERALL_LENGTH_PLACES, unit=HANDLE_UNIT)
_END_PLAY_SPREAD = round(SHOULDER_LENGTH_TOL + RING_LENGTH_TOL + _OVERALL_TOL + CUP_DEPTH_TOL, 6)
END_PLAY_RANGE = (
    round(END_PLAY_NOMINAL - _END_PLAY_SPREAD, 6),
    round(END_PLAY_NOMINAL + _END_PLAY_SPREAD, 6),
)  # .010-.050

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

SHOULDER_DIA_MIN = round(SHOULDER_DIA - SHOULDER_DIA_TOL, 6)
SHOULDER_DIA_MAX = round(SHOULDER_DIA + SHOULDER_DIA_TOL, 6)
THREAD_LENGTH_MIN = round(THREAD_LENGTH - _GENERAL_2PL, 6)
THREAD_LENGTH_MAX = round(THREAD_LENGTH + _GENERAL_2PL, 6)
# The handle's 3/16 drilled hole as accepted (MHA-DT-08: DRILLED HOLES,
# .1875-.1915), an analysis band read only here and by the head checks.
_BORE_LOWER, _BORE_UPPER = deviations(PIVOT_BORE_BAND)
HANDLE_BORE_MIN = round(PIVOT_BORE_DIA + _BORE_LOWER, 6)
HANDLE_BORE_MAX = round(PIVOT_BORE_DIA + _BORE_UPPER, 6)
# Wood-on-steel running clearance, on diameter, at its least: the smallest
# 3/16 hole over the largest shoulder, .1875 - .177 = .0105.  The ring's hole
# is the same drill.
SHOULDER_CLEARANCE_MIN = round(
    min(HANDLE_BORE_MIN, RING_BORE_DIA_MIN, CUP_HOLE_DIA_MIN) - SHOULDER_DIA_MAX, 6
)
# The oak's side float on the shoulder at its largest, on radius: the largest
# hole over the smallest shoulder.
HANDLE_SIDE_FLOAT_MAX = round((HANDLE_BORE_MAX - SHOULDER_DIA_MIN) / 2.0, 6)

# The head's face below the cup's rim (the oak's end face) with the handle
# pushed onto the ring at the arm, the end play open under the head.  The
# ring, the oak and the shoulder come to HEAD_STACK at their printed limits;
# the head is filed to it, so its face ends HEAD_FIT_RECESS below the rim at
# any stack and never stands proud (owner ruling 2026-12-20, #4694:
# "countersunk so entire body is smooth").  The model's .140 head sits .005
# below.  Drawn outward onto the floor, the head sits the fit's depth plus
# the end play below the rim.
HEAD_STACK = round(RING_LENGTH + HANDLE_OVERALL_LENGTH - SHOULDER_LENGTH, 6)  # .145
HEAD_STACK_TOL = round(RING_LENGTH_TOL + _OVERALL_TOL + SHOULDER_LENGTH_TOL, 6)  # .015
HEAD_RECESS_NOMINAL = round(HEAD_STACK - HEAD_LENGTH, 6)  # .005
# The filed head's length over the stack's and the fit's limits.
HEAD_LENGTH_FILED = (
    round(HEAD_STACK - HEAD_STACK_TOL - HEAD_FIT_RECESS[1], 6),  # .115
    round(HEAD_STACK + HEAD_STACK_TOL - HEAD_FIT_RECESS[0], 6),  # .160
)
# The head as parted off must reach the fit at the longest stack before any
# filing: at least the longest stack less the fit's deepest.
HEAD_AS_PARTED_MIN = round(HEAD_STACK + HEAD_STACK_TOL - HEAD_FIT_RECESS[1], 6)  # .145
HEAD_RECESS_ON_FLOOR_MAX = round(HEAD_FIT_RECESS[1] + END_PLAY_RANGE[1], 6)  # .065
# The handle's end float on the shoulder, on radius at its largest: the
# cup's #15 floor hole (.180-.184) is the closer of the handle's two holes,
# so it carries the end and the 3/16 oak hole floats free of it.
CUP_FLOAT_MAX = round((CUP_HOLE_DIA_MAX - SHOULDER_DIA_MIN) / 2.0, 6)
# The head inside the cup's bore, on diameter at its least: the smallest bore
# over the largest head, less the head's float in the cup both ways and the
# bore's wander off the hole.
HEAD_BORE_CLEARANCE_MIN = round(
    CUP_BORE_DIA_MIN
    - (HEAD_DIA + HEAD_DIA_TOL)
    - 2.0 * (CUP_FLOAT_MAX + CUP_BORE_ECCENTRICITY),
    6,
)
# The slot's worst-case web: the shortest filed head under the deepest slot.
SLOT_WEB_MIN = round(HEAD_LENGTH_FILED[0] - (SLOT_DEPTH + SLOT_DEPTH_TOL), 6)
SLOT_WEB_NOMINAL = round(HEAD_LENGTH - SLOT_DEPTH, 6)
TIP_CHAMFER_MAX = TIP_CHAMFER  # the printed single limit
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
# end on the arm's inboard face, so the screw is cut long, seated, then filed
# flush with that face and its edge broken.  The drive train places that
# fitted state as the INSTALLED configuration (the MHA-DT-30 precedent); the
# default stays the as-turned screw the sheet prints.  Filing removes at most
# FILE_ALLOWANCE_MAX, and even the shortest screw in the thickest stock arm
# carries full thread past the face before filing, so nothing of the tip
# chamfer survives and the arm still governs engagement.
INSTALLED_CONFIG = "INSTALLED"
# Flush with the modelled arm.
INSTALLED_THREAD_LENGTH = ARM_THICKNESS
INSTALLED_TIP_CHAMFER = EDGE_BREAK_MAX_MM
ARM_STOCK_THICKNESS_MAX = 2.0 * ARM_STOCK_THICKNESS - ARM_STOCK_THICKNESS_MIN
FILE_ALLOWANCE_MAX = round(THREAD_LENGTH_MAX - ARM_STOCK_THICKNESS_MIN, 6)
FILE_ALLOWANCE_MIN = round(FULL_THREAD_REACH_MIN - ARM_STOCK_THICKNESS_MAX, 6)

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
# The turned shoulder's slenderness, between the 3-jaw and the dead centre
# (the route above).
SHOULDER_LENGTH_OVER_DIA = SHOULDER_LENGTH / SHOULDER_DIA

for _ok, _what in (
    (
        END_PLAY_RANGE[0] >= 0.254 - 1e-6,
        "the printed lengths leave under .010 of end play: the grip can bind",
    ),
    (SHOULDER_CLEARANCE_MIN > 0.0, "shoulder can bind in the oak hole or the ring"),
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
    (HEAD_DIA - HEAD_DIA_TOL > HANDLE_BORE_MAX, "head passes through the handle hole"),
    (
        HEAD_BORE_CLEARANCE_MIN >= 0.010 * MM_PER_IN,
        "the largest head clears the smallest MHA-DT-40 bore by under .010",
    ),
    (HEAD_DIA + HEAD_DIA_TOL < STOCK_DIA, "head is not turnable from 1/2-in rod"),
    (HEAD_FIT_RECESS[0] >= 0.0, "the head's fit lets it stand proud of the cup's rim"),
    (
        HEAD_RECESS_NOMINAL >= HEAD_FIT_RECESS[0] and HEAD_RECESS_NOMINAL <= HEAD_FIT_RECESS[1],
        "the model's head sits outside its own fit",
    ),
    (SHOULDER_DIA_MIN > THREAD_MODEL_DIA, "shoulder has no seat annulus"),
    (
        SLOT_WEB_NOMINAL >= WALL_TARGET_MM,
        "under .080 of head remains under the slot",
    ),
    (SLOT_WEB_MIN >= WALL_FLOOR_MM, "under .060 of head remains under the slot at its limits"),
):
    if not _ok:
        raise AssertionError(f"MHA-DT-32: {_what}")

# Axial locations reference the faced tip (MHA-DT-32 re-reviews, 2026-09-29):
# seat face at ThreadLength (.XX), under-head face ShoulderLength (.XXX)
# from it, the head face HeadLength REF from that (filed to fit), and the
# overall a reference.
# SlotDepth, ReliefWidth, ReliefLead and TipChamfer are local feature sizes.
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
# - 3 places: HeadDia (clears MHA-DT-40's bore), ShoulderDia and
#   ShoulderLength (the ruling's +/-.005; the shoulder's clearance in the oak
#   and the end play), ReliefDia, ReliefLead, TipChamfer (MAX), and the
#   reference HeadLength (filed to fit).
# - 2 places: ReliefWidth, ThreadLength, SlotWidth, SlotDepth, and the
#   reference OverallLength.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "ScrewProfile": {
        "HeadDia": 3,
        "HeadLength": 3,
        "ShoulderDia": 3,
        "ShoulderLength": 3,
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
REFERENCE_DIMENSIONS = frozenset({"OverallLength", "HeadLength"})

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW\nSCALE 1:1"

r"""MHA-PD-22 transgear-drive-collar: the brass drive collar on the knob shaft.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure.  ``build_pd_transgear_drive_collar`` marks and tolerances exactly
``DRAWING_DIMENSIONS`` / ``DRAWING_PRECISION`` on the model and
``draw_pd_transgear_drive_collar`` keeps exactly the same names.

Owner ruling 2026-11-29 (#3902, folding in #3899; operation video 3:35): the
knob shaft is pressed into this collar over a straight-knurled band, which
carries the drive torque.  The bore is reamed .2510 through, so it slides
over the shaft's 1/4-20 stud by hand and presses only on the knurl's crests,
which MHA-PD-08 turns last to this bore as measured (its note).  The
MHA-PD-VN-70 flat pin, its hole and the shaft's D-flat are retired.  The
body is supplied long; its REAR FACE is faced to the length the chain-plane
setting gives (measured on the machine before the press), then the collar
is pressed on until that rear face seats on the integral gear front F.  The
model body length is a REF fitted nominal, not an independently toleranced
length.  The thumbnut clamps pilot -> body -> actual gear shoulder.  The two
axial MHA-SH-VN-60 dowels drive the removable wheel, and the pilot is faced
to retain its float under the nut.

Ruling 1 moved the chain plane .117 rearward (``_sprocket_seat_geometry
.SEAT_FACE_Z``) while F stayed, so the body is F - SEAT_FACE_Z: .126 (was
.243), the video's ≈.12 (2:07).

Decimal inch (#290): nominals are the exact millimetres of their printed
inch values, except the shared seat interface's (``_sprocket_seat_geometry``)
Ø17.5 seat and 14.0 pin circle, which print rounded (.689, .276).

Both bore mouths take the title block's edge break: the shaft's neck at F
keeps its root corner inside the rear mouth.

Part frame: the axis is local +Z through the origin (``Axis1``, the bore
axis); +Z is machine +Z (rearward), so the assembly places the part without
rotation.  The origin is the front (seat) face, machine z SEAT_FACE_Z at the
nominal setting: the body runs z = 0..LENGTH, the pilot -PILOT_LENGTH..0,
and the drive-pin holes run along Z at (0, ±PIN_CIRCLE_RADIUS).

Named datums: ``Axis1``; ``Front Plane`` (the seat face); planes
``PilotFront`` and ``RearFace``; axes ``DrivePinAxis1`` (+Y) and
``DrivePinAxis2`` (-Y).
"""

from __future__ import annotations

import math
import textwrap

import _config
import pd_rack_pinion_spec as DISC
from _fit_ream_h7 import REAM_H7
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_band_mm,
    printed_deviations,
)
from _sprocket_seat_geometry import (
    DRIVE_PIN_LENGTH_GRADE,
)
from pd_feed_drag import FEED_TORQUE_AT_SLEEVE_NMM
from pd_rack_pinion_spec import inch_ceil_mm, inch_floor_mm, inch_text
from sh_vn_sprocket_drive_pin_spec import LENGTH as PIN_LENGTH
from sh_vn_sprocket_drive_pin_spec import PROUD_RANGE, THINNEST_PLATE
from pd_transgear_knob_shaft_spec import (
    FRONT_RELIEF_DIA_MAX,
    FRONT_CORNER_RADIUS_MAX,
    END_FLOAT,
    END_FLOAT_SET_TOL,
    ENGAGEMENT_FLOOR_D,
    KNURL_DIA,
    KNURL_DIA_BAND,
    KNURL_FRONT_FROM_F,
    KNURL_FRONT_FROM_F_PLACES,
    KNURL_INTERFERENCE,
    KNURL_LENGTH_MIN,
    KNURL_TOTAL_RUNOUT,
    TOOTH_SPACE_RUNOUT_TIR_MM,
    THREAD_BLANK_LIMITS,
    gear_bearing_area_lower,
    manufactured_profiles,
    PLAIN_CORE,
    PLAIN_CORE_PLACES,
    RELIEF_DIA_MAX,
    THREAD_MAJOR,
    THREAD_PITCH,
    TEETH as SHAFT_TEETH,
    TIP_STATION,
    TIP_STATION_PLACES,
)
from _sprocket_seat_geometry import BORE_DIA as WHEEL_BORE_DIA
from pd_transgear_removable_spec import CRANK_CONFIG, KNOB_CONFIG
from pd_transgear_removable_spec import UNIT as WHEEL_UNIT
from _sprocket_seat_geometry import (
    DRIVE_PIN_HOLE_BAND,
    DRIVE_PIN_HOLE_DIA,
    DRIVE_PIN_OFFSET_TOL,
    DRIVE_PIN_PROUD,
    PLATE,
    PLATE_BAND,
    SEAT_SPIGOT_DIA,
    SEAT_SPIGOT_RIM,
    SPIGOT_DIA_BAND,
)
from _sprocket_seat_geometry import PIN_CIRCLE_RADIUS as _WHEEL_PIN_CIRCLE_RADIUS
from pd_transgear_thumbnut_spec import CSK_DIA as NUT_CSK_DIA
from pd_transgear_thumbnut_spec import SEAT_DIA as NUT_SEAT_DIA
from pd_transgear_thumbnut_spec import SEAT_DIA_PLACES as NUT_SEAT_DIA_PLACES
from pd_transgear_thumbnut_spec import UNIT as NUT_UNIT
from pd_transgear_knob_shaft_spec import UNIT as SHAFT_UNIT
from pd_transgear_thumbnut_spec import FRONT_THREAD_LOSS as NUT_FRONT_THREAD_LOSS
from pd_transgear_thumbnut_spec import OVERALL_LENGTH as NUT_LENGTH
from pd_transgear_thumbnut_spec import OVERALL_LENGTH_LO as NUT_LENGTH_LO
from pd_transgear_thumbnut_spec import REAR_THREAD_LOSS as NUT_REAR_THREAD_LOSS
from pd_transgear_thumbnut_spec import TAP_MINOR_2B_MIN as NUT_MINOR_MIN

# #290: the registry row's drawing_unit (in) is this sheet's unit.
UNIT = drawing_unit(
    "parts/pd-transgear-drive-collar", _config.parts("pd-transgear-drive-collar")
)

# The policy's wall floor for a named shortfall (the target's floor).
WALL_FLOOR = WALL_FLOOR_MM

# --- Body: fitted rear-face reaction, the chain-plane wheel seat --------------
# .126 is the authored set length, not the .127 snap of F - SEAT_FACE_Z
# (3.2188), which would stand the model's seat 0.007 into the wheel.  The
# collar is faced to fit; the assembly seats the model's rear on F and leaves
# the 0.0184 remainder as air at its front
# (build_pd_paper_drive_assembly.KNOB_COLLAR_FRONT_GAP).
# The fitted range: forward, the former +.028 of blank over the set length;
# rearward, the pressed MHA-SH-VN-60 dowels' ends must stay inside the body
# (PIN_REAR_INSET_WORST, .1085 at the longest dowel set lowest), so .110.
# It covers the knob F's own axial band
# (paper_drive_arm_registration.KNOB_F_AXIAL_BAND_MM, ±.016) about .126.
SET_NOMINAL = 3.2004  # .126
SEAT_MIN_FROM_F = 2.794  # .110
SEAT_MAX_FROM_F = 3.9116  # .154
LENGTH = SET_NOMINAL  # REF fitted nominal; never a title-block band
LENGTH_FITTED_MIN = SEAT_MIN_FROM_F
LENGTH_FITTED_MAX = SEAT_MAX_FROM_F
LENGTH_PLACES = 3
BODY_BLANK_LENGTH_MIN = 4.445  # .175
OD = SEAT_SPIGOT_DIA  # the crank spigot's seat, printed .689
OD_PLACES = 3
# The removables swap between shafts: the crank spigot's maximum keeps the
# #25 plates wrapping a T12 clear of this seat: the shared +.000/-.004.
OD_BAND = SPIGOT_DIA_BAND

# --- Pilot on the front face, through the wheel's bore (ruling 5) ------------
# Owner ruling 2026-11-29 (#3902) 1/4-20 stud: the .2510 bore leaves the
# former Ø.39 (.XX) pilot's wall .064 and its root undercut's floor under the
# .060 floor, so the pilot grows to Ø.398 at the .XXX row (delegated ruling
# 2026-11-29 (Main, for owner), no precedent, #2144): its maximum (.403)
# keeps .0015 radial air in the wheel's drilled .406 bore
# (PILOT_BORE_CLEARANCE); its minimum (.393) leaves the pilot's wall .070,
# stated under the .080 target (rule 20, PILOT_WALL_NOTE), and the thumbnut's
# seat a wide annulus outside its countersink.
PILOT_DIA = 10.1092  # .398
PILOT_DIA_PLACES = 3
_PILOT_LO, _PILOT_HI = printed_deviations(PILOT_DIA, PILOT_DIA_PLACES, unit=UNIT)
PILOT_DIA_BAND = (_PILOT_HI, _PILOT_LO)  # title-block row, never authored
# R9-70 (N-A): the thumbnut's seat.  The fitter faces the pilot so its front
# face stands PILOT_PROUD_RANGE proud of the wheel's front face (the plate
# measured, the pilot faced to it plus .004 ±.002), so the wheel is free under
# the nut by the same amount.  It is supplied PILOT_BLANK_LENGTH_MIN long and
# the model carries the nominal plate plus the mid proud.
PILOT_PROUD_RANGE = (0.0508, 0.1524)  # .002 .. .006
PILOT_PROUD = sum(PILOT_PROUD_RANGE) / 2.0
PILOT_LENGTH = PLATE + PILOT_PROUD  # nominal fitted
PILOT_LENGTH_PLACES = 3
PILOT_LENGTH_FITTED_MIN = THINNEST_PLATE + min(PILOT_PROUD_RANGE)
PILOT_LENGTH_FITTED_MAX = PLATE + max(PLATE_BAND) + max(PILOT_PROUD_RANGE)
FACING_ALLOWANCE = 0.1016  # .004
PILOT_BLANK_LENGTH_MIN = 3.4036  # .134
if PILOT_BLANK_LENGTH_MIN < PILOT_LENGTH_FITTED_MAX + FACING_ALLOWANCE - 1e-9:
    raise AssertionError("MHA-PD-22 pilot blank leaves no facing allowance")
if not PILOT_LENGTH_FITTED_MIN <= PILOT_LENGTH <= PILOT_LENGTH_FITTED_MAX:
    raise AssertionError("MHA-PD-22's modelled pilot lies outside its fitted band")

# --- Pilot-root undercut: the MHA-PD-09 wheel's seat (owner audit 2026-11-29)
# The wheel's rear face seats on the collar's front (seat) face round the
# pilot, its drilled bore riding the pilot with no float to spare (the pin
# float centres it, so the bore's edge may stand at the pilot's own
# radius).  The title block's R.040 root corner would lift it.  Owner ruling
# (Pedro, 2026-11-29), option A: the pilot's root is undercut X .06, its
# floor corner at the seat face held to a MAX, so the corner ends inside the
# pilot's least radius, under any wheel bore edge.  Owner ruling 2026-11-29
# (#3902) 1/4-20 stud; delegated ruling 2026-11-29 (Main, for owner),
# precedent the owner's option A above and the owner audit 2026-11-29's
# R.004 MAX sharp-nose corner on MHA-PD-08's neck, #2144: over the .2510
# bore the undercut is Ø.378 (was .360) at three places, so its floor's wall
# holds the .060 floor (.060, stated, rule 20), and its corner is R.004 MAX,
# the sharp-nose tool's (the P1 blade's R.005 would leave the corner on the
# wheel's bore edge).  The width at two places (±.01) leaves the wheel's bore
# a full pilot behind it.  The undercut's other corner, at the pilot step,
# seats nothing: the title block's R.040 is
# its cap.
UNDERCUT_DIA = 9.6012  # .378
UNDERCUT_DIA_PLACES = 3
_UNDERCUT_LO, _UNDERCUT_HI = printed_deviations(
    UNDERCUT_DIA, UNDERCUT_DIA_PLACES, unit=UNIT
)
UNDERCUT_R_LIMITS = (
    (UNDERCUT_DIA + _UNDERCUT_LO) / 2.0,
    (UNDERCUT_DIA + _UNDERCUT_HI) / 2.0,
)
UNDERCUT_WIDTH = 1.524  # .06 from the seat face
UNDERCUT_WIDTH_PLACES = 2
UNDERCUT_WIDTH_MAX = UNDERCUT_WIDTH + printed_band_mm(UNDERCUT_WIDTH_PLACES, unit=UNIT)
UNDERCUT_CORNER_R_MAX = 0.1016  # .004 MAX
UNDERCUT_CORNER_R_PLACES = 3

# --- Bore: reamed .2510 THRU, pressed on the knurl ---------------------------
# Owner ruling 2026-11-29 (#3902/#3899).  The .2510 member of the owned over/
# under reamer set (shop record reamer-2510): the largest 1/4-20 UNC-2A stud
# (.2489) slides through it by hand, and MHA-PD-08's knurl crests are turned
# to it as measured plus their interference (MHA-PD-08 note), so the bore
# prints the reamer's size and no band (rule 4, form 2: the knurl is the
# member made last).  BORE_DIA_BAND is the ANALYSIS band the walls charge,
# what that reamer is taken to cut.
BORE_DIA = 6.3754  # .2510
BORE_DIA_BAND = REAM_H7  # +.0005/-.0000, analysis only
BORE_DIA_PLACES = 4
if not math.isclose(BORE_DIA, KNURL_DIA, abs_tol=1e-9) or not math.isclose(
    max(KNURL_DIA_BAND), max(BORE_DIA_BAND) + max(KNURL_INTERFERENCE), abs_tol=1e-9
):
    raise AssertionError(
        "MHA-PD-08's knurl analysis band is not this reamed bore's plus its press"
    )
_BORE_R_MIN = (BORE_DIA + min(BORE_DIA_BAND)) / 2.0
_BORE_R_MAX = (BORE_DIA + max(BORE_DIA_BAND)) / 2.0
_KNURL_FRONT_MAX = KNURL_FRONT_FROM_F + printed_band_mm(
    KNURL_FRONT_FROM_F_PLACES, unit=SHAFT_UNIT
)
# Both mouths take the title block's edge break.
BORE_EDGE_BREAK_MAX = max(edge_break_radius_mm(unit=UNIT), edge_break_chamfer_mm(unit=UNIT))
# The rear mouth seats on F over the shaft's neck and its root corner (the
# neck's largest radius plus its largest corner): spend the knurl's runout
# (the neck is turned in the same chucking), no common-axis credit.  The
# press leaves the collar no float on the shaft.
_ROOT_CORNER_REACH_MAX = (
    FRONT_RELIEF_DIA_MAX / 2.0 + FRONT_CORNER_RADIUS_MAX + KNURL_TOTAL_RUNOUT / 2.0
)
ROOT_CORNER_BORE_AIR_MIN = _BORE_R_MIN - _ROOT_CORNER_REACH_MAX
# The rear face bears on the gear's front face outside the bore's mouth:
# the bore's largest radius, its break, the knurl's runout (the collar
# follows the crests) and the tooth spaces' TIR.
FRONT_BEARING_INNER_RADIUS_MAX = (
    _BORE_R_MAX + BORE_EDGE_BREAK_MAX + KNURL_TOTAL_RUNOUT / 2.0
    + TOOTH_SPACE_RUNOUT_TIR_MM / 2.0
)
FRONT_BEARING_AREA_MIN = min(
    gear_bearing_area_lower(profile, FRONT_BEARING_INNER_RADIUS_MAX)
    for profile in manufactured_profiles()
)
# The knurl ends inside the shortest fitted body, behind the front mouth's
# break: the press never loads the pilot's thin wall.
KNURL_BODY_INSET_MIN = LENGTH_FITTED_MIN - BORE_EDGE_BREAK_MAX - _KNURL_FRONT_MAX
if ROOT_CORNER_BORE_AIR_MIN <= 0.0:
    raise AssertionError("MHA-PD-22's rear mouth rides MHA-PD-08's neck root corner")
if FRONT_BEARING_AREA_MIN <= 0.0:
    raise AssertionError("the collar rear face has no actual gear support")
if KNURL_BODY_INSET_MIN < -1e-9:
    raise AssertionError("MHA-PD-08's knurl's press reaches the pilot's thin wall")

# --- The knurled press's torque basis (owner ruling 2026-11-29, #3902) --------
# Demand, in service: the platen's feed drag at the MHA-PD-10 sleeve's 12T
# (pd_feed_drag.FEED_TORQUE_AT_SLEEVE_NMM, the shared basis with the
# MHA-PD-17 hub's set screw), referred to the knob shaft through the 15:150
# reducer.  Abuse: a hand on the thumbnut, ≈0.8 N m (RoyMech's figure for a
# hand-turned knob of this size, Main 2026-11-29), which reaches the press
# when the nut is tightened with the wheel held or turned against the chain.
# Capacity: the knurl's crests embedded in the brass bore shear the brass
# between them along the shortest engaged band (MHA-PD-08's KNURL_LENGTH_MIN,
# all inside the body): C36000 H02 rod's shear strength, 221 MPa (32 ksi) at
# 1/2 in (AZoM, UNS C36000 rod properties,
# https://www.azom.com/article.aspx?ArticleID=7266, read 2026-11-29), on half
# the cylinder at the bore (the crests' grooves take the other half), at the
# bore's radius, then halved again (ASSUMPTION: partial crest engagement at
# the least interference, KNURL_INTERFERENCE[0], .0010).  The friction of the
# press is given no credit.  The press must hold the abuse case with the
# repository's joint margin of 2: at it the joint does not slip, so the hand
# torque goes on into the chain and the knob's train.
C36000_SHEAR_MPA = 221.0
KNURL_BRASS_SHARE = 0.5
KNURL_ENGAGEMENT_DERATE = 0.5
KNURL_TORQUE_CAPACITY_NMM = (
    C36000_SHEAR_MPA * KNURL_BRASS_SHARE * KNURL_ENGAGEMENT_DERATE
    * math.pi * BORE_DIA * KNURL_LENGTH_MIN * BORE_DIA / 2.0
)
KNURL_TORQUE_DEMAND_NMM = FEED_TORQUE_AT_SLEEVE_NMM * SHAFT_TEETH / DISC.TEETH
HAND_TORQUE_ABUSE_NMM = 800.0
KNURL_TORQUE_MARGIN_MIN = 2.0  # the repository's joint margin
if KNURL_TORQUE_CAPACITY_NMM < KNURL_TORQUE_MARGIN_MIN * max(
    KNURL_TORQUE_DEMAND_NMM, HAND_TORQUE_ABUSE_NMM
):
    raise AssertionError(
        f"MHA-PD-22 / MHA-PD-08 knurled press holds {KNURL_TORQUE_CAPACITY_NMM:.0f} "
        f"N mm, under {KNURL_TORQUE_MARGIN_MIN} x the {HAND_TORQUE_ABUSE_NMM:.0f} "
        "N mm hand torque on the thumbnut"
    )

# --- Drive-pin holes: reamed THROUGH for the MHA-SH-VN-60 press (the crank's twin) -
PIN_CIRCLE_RADIUS = _WHEEL_PIN_CIRCLE_RADIUS  # ±Y
PIN_HOLE_DIA = DRIVE_PIN_HOLE_DIA  # the shared 3/32 press hole
# Reamed to the bought dowel, which is its gauge (it does not enter by
# hand): the hole prints the shared .0930 reamer's size and no band (sheet
# note REAM_NOTE).  No larger hole serves: a 3/32 reamer for a bonded slip
# fit leaves the rim .017 and a 3/32 drill at DRILLED HOLES .016, under the
# .018 that RV-01 covers.  PIN_HOLE_BAND is the
# ANALYSIS band the walls charge, what that reamer is taken to cut.  Each
# centre prints as the REF target (.276), three places on the inch grid (the
# shared 7.0 rounded), and links sheet note TRIAL_NOTE: the acceptance is all
# three MHA-PD-09 wheels dropping on the pressed pins freely (owner ruling
# 2026-11-24, fit audit question 8).
#
# Two different errors of the centres, charged apart (Codjiflo P1 on #3485):
# - PIN_OFFSET_TOL, the two pins' SPACING error against the wheels' holes.
#   It is what the trial accepts; the wheels' slip budget alone reads it
#   (the shared seat's DRIVE_PIN_OFFSET_TOL, which MHA-DT-11 still prints).
# - PIN_CENTRE_SHIFT_MAX, how far either centre may lie from its target
#   toward the rim or the bore.  The trial does not bound it: both pins and
#   both wheel holes shifted the same way still drop together, and the
#   wheel's bore has radial air round the pilot (PILOT_BORE_CLEARANCE),
#   wider than the shift.  What bounds it is the
#   shop's declared capability for the process (drawing-guidelines.md, What
#   the shop holds: "location of a reamed or bored hole ... ±.002"; the
#   holes are spotted, drilled and reamed on the CNC from the swept bore).
#   Every wall of these holes is charged it, never the spacing error.
PIN_HOLE_BAND = DRIVE_PIN_HOLE_BAND  # +.0005/-.0000, analysis only
PIN_HOLE_PLACES = 4
PIN_OFFSET_TOL = DRIVE_PIN_OFFSET_TOL  # ±.0009 spacing analysis, the trial's
PIN_CENTRE_SHIFT_MAX = 0.0508  # ±.002, the shop's reamed-hole location row
PIN_OFFSET_PLACES = 3
PIN_HOLE_DEPTH = LENGTH  # through the body

# --- The native features' marked dimensions --------------------------------
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BodyProfile": {
        "CollarDia",
        "CollarLength",
        "PilotDia",
        "PilotLength",
        "UndercutDia",
        "UndercutWidth",
        "UndercutCornerR",
    },
    "BoreProfile": {"BoreDia"},
    "PinHoleProfile": {"PinPosDia", "PinPosY", "PinNegY"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BodyProfile": {
        "CollarDia": OD_PLACES,
        "CollarLength": LENGTH_PLACES,
        "PilotDia": PILOT_DIA_PLACES,
        "PilotLength": PILOT_LENGTH_PLACES,
        "UndercutDia": UNDERCUT_DIA_PLACES,
        "UndercutWidth": UNDERCUT_WIDTH_PLACES,
        "UndercutCornerR": UNDERCUT_CORNER_R_PLACES,
    },
    "BoreProfile": {"BoreDia": BORE_DIA_PLACES},
    "PinHoleProfile": {
        "PinPosDia": PIN_HOLE_PLACES,
        "PinPosY": PIN_OFFSET_PLACES,
        "PinNegY": PIN_OFFSET_PLACES,
    },
}
if {feature: set(names) for feature, names in DRAWING_PRECISION.items()} != (
    DRAWING_DIMENSIONS
):
    raise AssertionError("every marked MHA-PD-22 dimension needs authored places")
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}

if BODY_BLANK_LENGTH_MIN < LENGTH_FITTED_MAX + FACING_ALLOWANCE - 1e-9:
    raise AssertionError("MHA-PD-22 body blank leaves no rear-facing allowance")
if not LENGTH_FITTED_MIN <= LENGTH <= LENGTH_FITTED_MAX:
    raise AssertionError("MHA-PD-22 model body lies outside its fitted band")


def floor_inch(value: float) -> float:
    """A MIN on the sheet never rounds up past the arithmetic (.XXX)."""
    return inch_floor_mm(value, 3)


# --- Walls (contract §8) ---------------------------------------------------------
_OD_R_MIN = (OD + min(OD_BAND)) / 2.0
_PIN_HOLE_R_MAX = (PIN_HOLE_DIA + max(PIN_HOLE_BAND)) / 2.0
# Drive-pin hole to the seat-diameter rim, nominal and at the printed worst
# case (the smallest body, the farthest-out centre, the largest hole).
DRIVE_PIN_COLLAR_RIM = OD / 2.0 - PIN_CIRCLE_RADIUS - PIN_HOLE_DIA / 2.0
DRIVE_PIN_COLLAR_RIM_WORST = floor_inch(
    _OD_R_MIN - PIN_CIRCLE_RADIUS - PIN_CENTRE_SHIFT_MAX - _PIN_HOLE_R_MAX
)
# The reamed bore in the pilot: under the .080 target (owner ruling
# 2026-11-29 (#3902) 1/4-20 stud), stated on the sheet (rule 20).
PILOT_WALL = (PILOT_DIA - BORE_DIA) / 2.0
PILOT_WALL_WORST = floor_inch(
    (PILOT_DIA + min(PILOT_DIA_BAND) - (BORE_DIA + max(BORE_DIA_BAND))) / 2.0
)  # .070
# Bore to each retained wheel drive-pin hole.
BORE_PIN_WALL = PIN_CIRCLE_RADIUS - PIN_HOLE_DIA / 2.0 - BORE_DIA / 2.0
BORE_PIN_WALL_WORST = (
    PIN_CIRCLE_RADIUS
    - PIN_CENTRE_SHIFT_MAX
    - _PIN_HOLE_R_MAX
    - (BORE_DIA + max(BORE_DIA_BAND)) / 2.0
)
_PILOT_R_MIN = (PILOT_DIA + min(PILOT_DIA_BAND)) / 2.0
# The holes run through the body beside the pilot, never into it.
PIN_HOLE_INNER_R_MIN = PIN_CIRCLE_RADIUS - PIN_CENTRE_SHIFT_MAX - _PIN_HOLE_R_MAX
PILOT_R_MAX = (PILOT_DIA + max(PILOT_DIA_BAND)) / 2.0
# The undercut's floor over the bore: the smallest floor, the largest bore.
# Under the .080 target, at the .060 floor (owner ruling 2026-11-29 (#3902)
# 1/4-20 stud), stated on the sheet (rule 20).
UNDERCUT_WALL_WORST = min(UNDERCUT_R_LIMITS) - _BORE_R_MAX
UNDERCUT_WALL_PRINTED = floor_inch(UNDERCUT_WALL_WORST)  # .060
# The undercut's root corner, at its largest floor and largest radius, ends
# inside the pilot's least radius, where the wheel's bore edge stands at
# worst, by at least the shop's .001 size reading: no wheel bore edge
# reaches it.
UNDERCUT_CORNER_REACH_MAX = max(UNDERCUT_R_LIMITS) + UNDERCUT_CORNER_R_MAX
UNDERCUT_CORNER_MARGIN = _PILOT_R_MIN - UNDERCUT_CORNER_REACH_MAX  # .001

# --- Fits ------------------------------------------------------------------------
# Radial air round the pilot in the wheel's drilled bore.
PILOT_BORE_CLEARANCE = (
    (WHEEL_BORE_DIA - (PILOT_DIA + max(PILOT_DIA_BAND))) / 2.0,
    (
        WHEEL_BORE_DIA + drilled_oversize_mm(unit=WHEEL_UNIT)
        - (PILOT_DIA + min(PILOT_DIA_BAND))
    ) / 2.0,
)
# R9-70 (N-A): the thumbnut seats on the pilot's front face, which stands
# PILOT_PROUD_RANGE proud of the wheel's front face: the nut's seat bears on the
# pilot's annulus outside its rear countersink, its seat face covers the pilot
# all round, and the wheel is free under it by the proud.
_NUT_SEAT_LO, _ = printed_deviations(NUT_SEAT_DIA, NUT_SEAT_DIA_PLACES, unit=NUT_UNIT)
NUT_PILOT_BEARING_WORST = (PILOT_DIA + min(PILOT_DIA_BAND) - NUT_CSK_DIA) / 2.0
NUT_SEAT_OVER_PILOT_WORST = (
    NUT_SEAT_DIA + _NUT_SEAT_LO - (PILOT_DIA + max(PILOT_DIA_BAND))
) / 2.0
KNOB_FLOAT_RANGE = PILOT_PROUD_RANGE


# --- Drive pins pressed through to a stop (MHA-SH-VN-60) ------------------------------
def pin_hole_meets_wall_floor(collar_length: float, depth: float) -> bool:
    """A pin hole either runs through the collar or leaves ``WALL_FLOOR`` of
    solid behind its floor; a thinner floor is a wall under the policy."""
    return depth >= collar_length or collar_length - depth >= WALL_FLOOR - 1e-9


def pin_rear_inset(collar_length: float, pin_length: float, proud: float) -> float:
    """How far the pressed end of a pin set ``proud`` of the seat face stays
    inside the collar's rear face (negative: it stands out toward the disc)."""
    return collar_length - (pin_length - proud)


# Shortest fitted body, longest dowel, lowest allowed proud.
PIN_REAR_INSET = pin_rear_inset(LENGTH, PIN_LENGTH, DRIVE_PIN_PROUD)
PIN_REAR_INSET_WORST = pin_rear_inset(
    LENGTH_FITTED_MIN, PIN_LENGTH + DRIVE_PIN_LENGTH_GRADE, min(PROUD_RANGE)
)

# The mating parts, named at the callouts they serve (drawing-guidelines.md
# rule 4): the shaft, the pressed dowels and the removable sprocket.
SHAFT_NUMBER = "MHA-PD-08"
SHAFT_NAME = "KNOB SHAFT"
SHAFT_SEAT_FACE = f"{SHAFT_NUMBER} {SHAFT_TEETH}T FRONT FACE"
DOWEL_NUMBER = "MHA-SH-VN-60"
SPROCKET_NUMBER = "MHA-PD-09"

# --- Fitted axial reaction -------------------------------------------------
# With the rear face seated on the actual gear shoulder, body length IS the
# front wheel seat's distance from F. No front pin or unreacted axial gap.
BODY_REAR_FACE_FROM_F = 0.0
BODY_LENGTH_CALLOUT = (
    f"FITTED {inch_text(LENGTH_FITTED_MIN, 3)}-{inch_text(LENGTH_FITTED_MAX, 3)}\n"
    f"REAR FACE TO FIT, SEATED ON {SHAFT_SEAT_FACE}"
)
# The press is for good, so the length is set before it: the fitter reads
# the depth from a straightedge across the crank wheel's front face down to
# F (collar off), faces the rear to that depth less the knob wheel's measured
# plate plus the setting's target, then presses the collar on until the rear
# face seats on F.
BODY_FACE_PHRASE = (
    f"BEFORE PRESSING, FACE THE COLLAR REAR TO THE DEPTH FROM A STRAIGHTEDGE ON "
    f"THE {CRANK_CONFIG} FRONT FACE TO THE {SHAFT_SEAT_FACE}, LESS THE "
    f"{KNOB_CONFIG} MEASURED PLATE"
)

for _ok, _what in (
    (
        math.isclose(DRIVE_PIN_COLLAR_RIM, SEAT_SPIGOT_RIM, abs_tol=1e-9),
        "the collar rim is not the seat interface's rim",
    ),
    (DRIVE_PIN_COLLAR_RIM_WORST > 0.0, "the drive-pin holes break out of the rim"),
    (PILOT_WALL_WORST >= WALL_FLOOR - 1e-9, "pilot wall under the floor"),
    (UNDERCUT_WALL_WORST >= WALL_FLOOR - 1e-9, "the undercut's floor wall under the floor"),
    (
        UNDERCUT_CORNER_MARGIN >= 0.0254 - 1e-9,
        "MHA-PD-09's bore edge lands on the undercut's root corner",
    ),
    (
        UNDERCUT_WIDTH_MAX < THINNEST_PLATE,
        "the undercut leaves MHA-PD-09's bore no pilot to ride",
    ),
    (FRONT_BEARING_AREA_MIN > 0.0, "the collar rear face has no actual gear support"),
    (ROOT_CORNER_BORE_AIR_MIN > 0.0, "the rear bore mouth does not clear the root corner"),
    (KNURL_BODY_INSET_MIN >= -1e-9, "the knurl's press reaches the pilot's thin wall"),
    (BORE_PIN_WALL_WORST >= WALL_TARGET_MM, "bore to drive-pin hole under the target"),
    (PIN_HOLE_INNER_R_MIN > PILOT_R_MAX, "the drive-pin holes break into the pilot"),
    (
        max(THREAD_BLANK_LIMITS) < BORE_DIA + min(BORE_DIA_BAND),
        "the 1/4-20 stud does not pass the reamed bore",
    ),
    (min(PILOT_BORE_CLEARANCE) > 0.0, "the pilot binds in the wheel bore"),
    (NUT_PILOT_BEARING_WORST > 0.0, "the thumbnut's countersink swallows the pilot"),
    (
        NUT_SEAT_OVER_PILOT_WORST > 0.0,
        "the thumbnut's seat no longer covers the pilot",
    ),
    (min(KNOB_FLOAT_RANGE) > 0.0, "the pilot no longer stands proud of the knob wheel"),
    (
        pin_hole_meets_wall_floor(LENGTH, PIN_HOLE_DEPTH),
        "a blind drive-pin hole leaves a floor under the wall floor",
    ),
    (PIN_REAR_INSET_WORST >= 0.0, "a pressed drive pin stands out of the rear face"),
    (BODY_REAR_FACE_FROM_F == 0.0, "the collar has no axial reaction at the pinion front face"),
):
    if not _ok:
        raise AssertionError(f"MHA-PD-22: {_what}")

# drawing-guidelines.md rule 4 (loose unless something fails; fit the pair):
# the bore is the reamer's size, no band, and names the mate made to it; the
# acceptance prints once, on MHA-PD-08 (the member made last, its knurl
# callout).  The reamed pin holes print the reamer's size and no band; their
# bought pins are their gauges (note REAM_NOTE, which the pin-hole callout
# links).  Why each ream and tight band stays is the registry's, not the
# sheet's (owner ruling 2026-11-24):
# cad/config/necessity/pd-transgear-drive-collar.yaml.
RIM_NOTE, REAM_NOTE, TRIAL_NOTE, WALL_NOTE = 1, 2, 3, 4
BORE_CALLOUT = f"REAM THRU\nPRESS FIT; {SHAFT_NUMBER} KNURL\nIS TURNED TO THIS BORE"
# The dowels' reams: the linked gauge note, then the dowel and its fit.
PIN_HOLE_CALLOUT = (
    f"2X REAM THRU, SEE NOTE {REAM_NOTE}\nPRESS FIT, DOWEL {DOWEL_NUMBER}"
)
# The overall, pilot front face to rear face, prints as a .XX reference.
OVERALL_LENGTH = LENGTH + PILOT_LENGTH
DRAWING_REFERENCE_PRECISION = 2
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW\nSCALE 2:1"

# Rear-face fit and pilot fit are actual assembly operations; the supplied
# body/pilot are deliberately long. The assembly prints these same phrases.
# The knob-wheel front face is set FIT_UP_OFFSET_TARGET forward of the crank
# wheel's front face, within FIT_UP_OFFSET_SET_TOL at setting (§13.2 procedure (4)).
# The band is read with a straightedge across both wheels and feelers, and a
# miss costs a new collar (the press is for good), so it takes what the
# chain plane's budget leaves (#2420): the re-check's band is the largest
# .001 band Tsubaki's ±1 admits in service (pd_paper_drive_assembly_steps
# .OFFSET_ACCEPT_TOL, .009), and the setting keeps the former .002 inside it
# for the refit between the two readings: .009 - .002 = .007.
FIT_UP_OFFSET_TARGET = 0.0508  # .002
FIT_UP_OFFSET_SET_TOL = 0.1778  # .007
FIT_UP_OFFSET_SET_TEXT = (
    f"{inch_text(FIT_UP_OFFSET_TARGET, 3)} \u00b1{inch_text(FIT_UP_OFFSET_SET_TOL, 3)}"
)
# Procedure (7): a stud end standing proud of the thumbnut's rim is cut this
# far below the rim and re-chamfered 45 degrees to the thread minor (the
# MHA-PD-08 tip form).
STUD_CUT_BELOW_RIM = (0.254, 1.016)  # .010 .. .040
STUD_RECHAMFER_DEG = 45
STUD_CUT_PHRASE = (
    f"CUT {inch_text(STUD_CUT_BELOW_RIM[0], 3)} TO {inch_text(STUD_CUT_BELOW_RIM[1], 3)}"
    f" BELOW THE RIM, RE-CHAMFER {STUD_RECHAMFER_DEG}\u00b0 TO THE MINOR"
)

# --- The thumbnut on the stud over the whole setting (R9-53, contract §7) ------
# The fitter may leave the knob-wheel seat anywhere from SEAT_MIN_FROM_F to
# SEAT_MAX_FROM_F (the collar's rear face on F, seat = the collar length).
# The nut seats on the pilot's faced front face (R9-70), the fitted pilot
# length in front of the seat.
_TIP_STATION_MIN = TIP_STATION - printed_band_mm(TIP_STATION_PLACES, unit=SHAFT_UNIT)
_PLAIN_CORE_MAX = PLAIN_CORE + printed_band_mm(PLAIN_CORE_PLACES, unit=SHAFT_UNIT)
NUT_LENGTH_MIN = NUT_LENGTH + NUT_LENGTH_LO


def thumbnut_engagement(seat_from_f: float) -> float:
    """Full stud thread inside the nut's full thread, the knob-wheel seat
    ``seat_from_f`` in front of F, at the printed worst case: forward, the
    shortest stud tip (or the deepest cut below the shortest nut's rim) less
    one pitch for its chamfer, inside the rim's countersink, the nut on the
    shortest fitted pilot; rearward, the nut's seat countersink on the longest
    fitted pilot or the stud's full-thread end, whichever lies further
    forward.  Each countersink's loss is counted from the tap drill (R9-63)."""
    rim = seat_from_f + PILOT_LENGTH_FITTED_MIN + NUT_LENGTH_MIN
    tip = min(_TIP_STATION_MIN, rim - STUD_CUT_BELOW_RIM[1])
    front = min(tip - THREAD_PITCH, rim - NUT_FRONT_THREAD_LOSS)
    rear = max(
        seat_from_f + PILOT_LENGTH_FITTED_MAX + NUT_REAR_THREAD_LOSS, _PLAIN_CORE_MAX
    )
    return front - rear


# Engagement is concave over the accepted fitted seat interval. Charge both
# ends rather than replace a fitted length with an independent +/- band.
THUMBNUT_ENGAGEMENT_WORST = min(
    thumbnut_engagement(seat) for seat in (LENGTH_FITTED_MIN, LENGTH_FITTED_MAX)
)
if THUMBNUT_ENGAGEMENT_WORST < ENGAGEMENT_FLOOR_D * THREAD_MAJOR - 1e-9:
    raise AssertionError(
        f"MHA-PD-13 thumbnut / MHA-PD-08 stud: {THUMBNUT_ENGAGEMENT_WORST:.3f} of full "
        f"thread ({THUMBNUT_ENGAGEMENT_WORST / THREAD_MAJOR:.2f} D) at the worst "
        f"setting, under {ENGAGEMENT_FLOOR_D} D"
    )
# At the rearward stop the nut's seat stands in front of the knurl's front,
# so its thread runs only on full thread or over the relief, never onto the
# knurl or incomplete thread at the tool's exit.
NUT_KNURL_STEP_AIR = LENGTH_FITTED_MIN + PILOT_LENGTH_FITTED_MIN - _KNURL_FRONT_MAX
if NUT_KNURL_STEP_AIR <= 0.0:
    raise AssertionError(
        f"MHA-PD-13 thumbnut / MHA-PD-08 knurl: at the rearward stop the nut "
        f"seat {LENGTH_FITTED_MIN + PILOT_LENGTH_FITTED_MIN:.3f} reaches the knurl "
        f"{_KNURL_FRONT_MAX:.3f} ({NUT_KNURL_STEP_AIR:+.3f})"
    )
# The actual 1/4-20 nut minor clears the relief at both printed corners.
NUT_RELIEF_RADIAL_AIR = (NUT_MINOR_MIN - RELIEF_DIA_MAX) / 2.0
if NUT_RELIEF_RADIAL_AIR <= 0.0:
    raise AssertionError(
        f"MHA-PD-13 thumbnut / MHA-PD-08 thread relief: the nut's 2B minor "
        f"Ø{NUT_MINOR_MIN:.3f} reaches the relief Ø{RELIEF_DIA_MAX:.3f}"
    )

# --- The chain plane in service (contract §13.2, R9-2 / R9-17) ----------------
# Tsubaki's ±1 sprocket offset at every printed corner, floats included.  The
# fit-up reads the pair (knob against crank) on the front faces, the knob
# wheel held back on its seat, within a band about FIT_UP_OFFSET_TARGET; the
# mid-planes lie half the MHA-PD-09 plate band either way of the faces.  In
# service the crank shaft's end play and the knob's end float move the knob
# wheel forward. R9-70 adds the wheel's own float under the thumbnut, forward
# only (the collar body is its rear stop), and K-1 sets the knob's end float
# on a feeler at fit-up, so it no longer carries the journal, ring and
# MHA-PD-28 bush length bands (contract: 0..0.35).  R9-71: the MHA-PD-VN-63 spring holds
# the arm on the MHA-PD-20 spacer, which is bonded on the MHA-PD-VN-57
# shoulder, so the hanger has no end play and its tilt is fixed in the bar's
# frame, where the fit-up reads it.  The setting (CHAIN_SET_RANGE) and the
# re-check (pd_paper_drive_assembly_steps) both pass through
# chain_offset_in_service, so the two cannot drift apart.  #2420: the set
# range was the contract's enumerated -0.3103..+0.05 (R9-70, before
# fe4188eb5a held the wheel back on its seat for both readings); its forward
# excess over the .05 ±.05 mm band's mid-planes (-0.15) is about the wheel's
# 0.15 float under the nut, which a floated reading set into the pair and
# the held-back reading now pays once, in service, below.
# Setting .002 ±.007: -0.2786 - 0.25 - 0.254 - 0.1524 = -0.935 .. +0.177.
CHAIN_OFFSET_LIMIT = 1.0
CRANK_END_PLAY_MAX = 0.25
HANGER_AXIAL_PLAY_MAX = 0.0
KNOB_END_FLOAT_MAX = END_FLOAT + END_FLOAT_SET_TOL  # 0.25
_HALF_PLATE_SPREAD = (max(PLATE_BAND) - min(PLATE_BAND)) / 2.0


def chain_pair_range(face_tol: float) -> tuple[float, float]:
    """Knob-wheel mid-plane against the crank wheel's (forward is minus),
    for front faces read held back within ``face_tol`` of the target."""
    return (
        -(FIT_UP_OFFSET_TARGET + face_tol) - _HALF_PLATE_SPREAD,
        face_tol - FIT_UP_OFFSET_TARGET + _HALF_PLATE_SPREAD,
    )


def chain_offset_in_service(face_tol: float) -> tuple[float, float]:
    """The pair read within ``face_tol``, then every service float."""
    low, high = chain_pair_range(face_tol)
    return (
        low - CRANK_END_PLAY_MAX - KNOB_END_FLOAT_MAX - max(KNOB_FLOAT_RANGE),
        high + HANGER_AXIAL_PLAY_MAX,
    )


CHAIN_SET_RANGE = chain_pair_range(FIT_UP_OFFSET_SET_TOL)
CHAIN_OFFSET_IN_SERVICE = chain_offset_in_service(FIT_UP_OFFSET_SET_TOL)
CHAIN_OFFSET_MARGIN = CHAIN_OFFSET_LIMIT - max(map(abs, CHAIN_OFFSET_IN_SERVICE))
if CHAIN_OFFSET_MARGIN < 0.0:
    raise AssertionError(
        f"chain plane in service {CHAIN_OFFSET_IN_SERVICE[0]:+.4f}.."
        f"{CHAIN_OFFSET_IN_SERVICE[1]:+.4f} leaves Tsubaki's "
        f"±{CHAIN_OFFSET_LIMIT} ({CHAIN_OFFSET_MARGIN:+.4f})"
    )

# Physical spatial acceptance, not the cluster's analytic plane fit window.
COLLAR_DISC_AIR_MIN = 0.1016  # .004
COLLAR_DISC_AIR_PHRASE = (
    "PUSH THE DISC AND COLLAR TOWARD EACH OTHER AND TURN THE DISC ONE FULL "
    f"TURN: COLLAR TO DISC AIR {inch_text(COLLAR_DISC_AIR_MIN, 3)} MIN AT THE OVERLAP"
)

# The pilot's length: faced at assembly, its requirement printed with the
# dimension (limits rounded inward); the sheet appends the step that sets it.
PILOT_LENGTH_CALLOUT = (
    f"FACED TO {inch_text(inch_ceil_mm(PILOT_LENGTH_FITTED_MIN, 3), 3)}-"
    f"{inch_text(inch_floor_mm(PILOT_LENGTH_FITTED_MAX, 3), 3)}"
)
# The sheet's numbered fitted-length notes: supply length, then the
# requirement; the sheet appends the step that sets each.
PILOT_SUPPLY_NOTE = (
    f"PILOT: SUPPLY {inch_text(PILOT_BLANK_LENGTH_MIN, 3)} MIN; {PILOT_LENGTH_CALLOUT}"
)
BODY_SUPPLY_NOTE = (
    f"BODY: SUPPLY {inch_text(BODY_BLANK_LENGTH_MIN, 3)} MIN; "
    f"{BODY_LENGTH_CALLOUT.replace(chr(10), ', ')}"
)
PILOT_PROUD_TEXT = (
    f"{inch_text(PILOT_PROUD_RANGE[0], 3)} TO {inch_text(PILOT_PROUD_RANGE[1], 3)}"
)
# The widest line the sheet's notes block holds (its layout test).
FIT_UP_NOTE_WIDTH = 66
FIT_UP_NOTE = "\n".join(
    textwrap.wrap(
        f"SUPPLY THE BODY {inch_text(BODY_BLANK_LENGTH_MIN, 3)} MIN LONG AND PILOT "
        f"{inch_text(PILOT_BLANK_LENGTH_MIN, 3)} MIN LONG. AT ASSEMBLY FACE THE PILOT "
        f"{PILOT_PROUD_TEXT} PROUD OF THE {KNOB_CONFIG} FRONT FACE. "
        f"WITH THE ARM AND CRANK SHAFT PULLED FORWARD AND KNOB SHAFT PUSHED REARWARD, "
        f"{BODY_FACE_PHRASE}, PLUS {inch_text(FIT_UP_OFFSET_TARGET, 3)}. "
        f"FITTED BODY {inch_text(LENGTH_FITTED_MIN, 3)}-{inch_text(LENGTH_FITTED_MAX, 3)}. "
        f"PRESS THE COLLAR ON THE {SHAFT_NUMBER} KNURL UNTIL THE REAR FACE SEATS ON "
        f"THE {SHAFT_SEAT_FACE}, THEN CHECK THE {KNOB_CONFIG} FRONT FACE "
        f"{FIT_UP_OFFSET_SET_TEXT} FORWARD OF THE {CRANK_CONFIG} FRONT FACE. "
        f"THE THUMBNUT SEATS ON THE PILOT, THE {KNOB_CONFIG} FREE UNDER IT. "
        f"STUD END PROUD OF THE THUMBNUT RIM: {STUD_CUT_PHRASE}.",
        width=FIT_UP_NOTE_WIDTH,
        break_on_hyphens=False,
    )
)

# The external drive-pin rim shortfall, note 1: minor exception RV-01 in
# cad/config/parts/pd-transgear-drive-collar.yaml (shared #25 sprocket-seat
# geometry, #2141; the owner's ruling at .019; the .018 the shop row now
# gives accepted with no band, D7).  Note 2: the two reamed pin holes print
# no band, their bought dowels are their gauges.  Note 3, which both REF
# offsets link (rule 4: a location made to its mate): the drive-pin holes
# are located to the wheels' holes, the trial of the three wheels their
# acceptance (MHA-PD-00 tries them on).  Note 4: the pilot's wall over the
# reamed bore and the undercut floor's, under the .080 target and at or over
# the .060 floor (owner ruling 2026-11-29 (#3902) 1/4-20 stud), stated as
# plain facts (rule 20).  The drawing appends the two fitted lengths as the
# next two notes with their assembly steps
# (draw_pd_transgear_drive_collar.FIT_NOTES).
PILOT_WALL_NOTE = (
    f"WALL OVER BORE: PILOT {inch_text(PILOT_WALL_WORST, 3)} MIN, "
    f"UNDERCUT {inch_text(UNDERCUT_WALL_PRINTED, 3)} MIN."
)
DRAWING_NOTES = (
    f"{RIM_NOTE}. DRIVE-PIN HOLE TO COLLAR RIM "
    f"{inch_text(DRIVE_PIN_COLLAR_RIM_WORST, 3)} MIN.\n"
    # A pin that enters by hand is a failed hole: the traveler scraps the
    # collar and MHA-PD-00 renews it (rule 25: the sheet and its procedures
    # agree; no bonded salvage, whose clearance no print could bound).
    f"{REAM_NOTE}. PRESS FIT: THE PIN IS THE GAUGE; NONE ENTERS ITS HOLE BY HAND.\n"
    f"{TRIAL_NOTE}. LOCATE BY TRIAL: ALL 3 {SPROCKET_NUMBER} WHEELS DROP ON FREELY.\n"
    f"{WALL_NOTE}. {PILOT_WALL_NOTE}"
)
if max(map(len, DRAWING_NOTES.splitlines())) > FIT_UP_NOTE_WIDTH:
    raise AssertionError("a MHA-PD-22 sheet note runs past the notes block")

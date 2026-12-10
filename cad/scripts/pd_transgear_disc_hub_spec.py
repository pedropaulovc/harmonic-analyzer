r"""MHA-PD-17 transgear-disc-hub: the brass hub in front of the reducer disc.

Owner ruling 2026-11-29 (#3902, operation video 2:07/3:35; H2: video-faithful
disc hub, accept thin walls).  The turned hub is stepped as the video shows
it (t215 at 3:35 face-on, scaled from the disc OD 3.166; t141 at 2:21 and
t194 at 3:14 for the radial hole): a Ø.84 × .060 flange on the disc's front
face and a Ø.54 base step to the hub's front face, .210 from the flange's
rear face, with a Ø.477 REF rear spigot.  Owner ruling 2026-11-30 (#3902,
design F, hub re-read): the Ø.44 "body" the video shows ahead of the step
is the stationary MHA-PD-29 front nut, so the hub ends at the step (overall
.539 to .354).  The
plain round
bore is reamed through with the .3135 over reamer, no band printed; the
pinion sleeve's (MHA-PD-10) boss is turned last to it, a sliding fit by
feel.  The spigot is turned to the reducer disc's (MHA-PD-06) reamed .480
bore, a stated clearance in it (the disc is centred at assembly), and its
end seats on the sleeve's step face (the 12T's tooth ends); the flange's
rear face clamps the disc's front face, the spigot's length ahead of the
step.  Three #0-80 fillister screws (MHA-SH-VN-59 DiscScrew) pass the
flange's #51 holes on the Ø.70 circle into the disc's taps
(``pd_transgear_disc_hub_geometry``; the taps are spotted through these
holes at assembly, R9-9), their heads wholly on the flange.  One #0-80 ×
5/32 cup-point socket set screw (MHA-PD-VN-73) in a radial tap through the
base step on local -Y cups onto the sleeve's D-flat and drives the hub
(the MHA-PD-VN-69 chord key pin is retired, #3896): the disc's torque runs
disc → disc screws → hub flange → set screw → flat → sleeve.  The spigot's
end seats on the step, and the MHA-PD-30 thrust washer, on the
MHA-PD-29 nut, traps hub and disc forward.  The hub's printed overall
leaves its front face ``transgear_cluster_fit.RECESS_RANGE`` behind the
sleeve's nose (never proud at the worst case), so the washer bears on the
steel nose and never thrusts on the brass (R9-5).  The bore is datum A; the
flange's rear face and the spigot's end are held square to it, all turned
in one setup.  A #57 radial oil hole on +Y, opposite the set screw on its
station, reaches the bore through the base step; it is drilled through the
hub wall and the sleeve's boss in one operation at assembly (R9-8), so the
sheet carries a match-drill callout, not a free drilled hole.

Sizes (drawing-guidelines.md rule 17 (walls and webs)): the video's
proportions leave four shortfalls the owner accepted as thin walls
(OWNER_ACCEPTED_SHORTFALLS below; pd-transgear-disc-hub.yaml RV-06..RV-09):
the #51
holes' finished wall to the flange rim, the set-screw tap's and the oil
hole's ligaments to the base step's front face, and the disc-screw heads'
air to the base step (the body wall over the bore, RV-05, went with the
body).  The shortened nose adds a fifth, the oil hole's ligament to it
(RV-10, delegated ruling 2026-11-30 (Main), #3902, on RV-08's precedent).
Each sheet value states its shortfall (rule 20).
The set screw keeps 1.5D of full thread (rule 18), and the heads stay
wholly on the flange: Ø.84 is the smallest flange at the video's Ø.70
circle that keeps the heads on it and the holes off its rim (2026-11-29).

Printed lengths, from the spigot's end and the flange's rear face: the
overall, spigot end to hub front face (a term of the disc cluster's stack,
+/-.001 for the recess and the collar air; ``transgear_cluster_fit`` owns
it), the spigot .144, a term of the same stack at the title block's .XXX
row (``pd_transgear_disc_hub_geometry``), the flange .060 .XXX (the
screw-tip-to-platen stack reads it) and the set screw's station .135.  The
base step's own length, flange rear face to hub front face, is the overall
less the spigot and is not printed.  Decimal inch (#290): every nominal is
the exact millimetre value of its printed inch.

Local frame (the build's, and the one the assembly mates): the gear axis is
Z through the origin (``Axis1``).  ``Front Plane`` (z = 0) is the flange's
rear face, the face that clamps the disc's front face; the spigot runs
z = 0..+SPIGOT_LENGTH, the flange z = -FLANGE_THICK..0 and the base step
down to the front face at z = -STEP_LENGTH, so local
-Z is the machine's -Z (toward the operator).  Screw 0° is local +X, angles
counter-clockwise seen from +Z; the set screw's tap is radial on -Y (over
the sleeve's flat) and the oil hole on +Y, both at z = SET_SCREW_Z.
The part sits
in the machine unrotated at z0 = ``transgear_cluster_fit.DISC_FRONT_Z``.

Pure data; no SolidWorks calls.  This module reads the cluster fit, the
sleeve's, the disc's, the set screw's and the feed drag's specs; none
reads it back.
"""

from __future__ import annotations

import math

import _config
import pd_rack_pinion_spec as DISC
import transgear_cluster_fit as FIT
import pd_transgear_feed_pinion_spec as SLEEVE
import pd_vn_transgear_hub_set_screw_spec as SET_SCREW
import pd_feed_drag as FEED
from _hole_spec import THREAD_MAJOR_MM, HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    inside_corner_radius_mm,
    printed_band_mm,
)
from _mcmaster_91794a055 import FILLISTER_SIZE
from pd_cluster_stack_band import STACK_NAME
from pd_rack_pinion_spec import inch_text
from pd_transgear_disc_hub_geometry import (
    BOLT_CIRCLE_DIA,
    BOLT_CIRCLE_PLACES,
    BOLT_CIRCLE_POSITION_TOL,
    SCREW_ANGLES_DEG,
    SCREW_COUNT,
    SCREW_HOLE_DIA,
    SPIGOT_CLEARANCE,
    SPIGOT_DIA,
    SPIGOT_DIA_BAND,
    SPIGOT_DIA_PLACES,
    SPIGOT_LENGTH,
    SPIGOT_LENGTH_BAND,
    SPIGOT_LENGTH_PLACES,
    UNIT,
)

MM_PER_IN = 25.4

# The mating parts the sheet names, by name and number (drawing-guidelines.md rule 4 (tighten only for function, and name the mate)): the
# feed pinion whose boss the hub's bore slides on and whose flat the set
# screw cups onto, the disc that the spigot clears, and the disc screws.
SLEEVE_NUMBER = "MHA-PD-10"
DISC_NUMBER = "MHA-PD-06"
DISC_NAME = "DISC"
SCREW_NUMBER = "MHA-SH-VN-59"
SCREW_NAME = "DISC SCREW"
if SLEEVE.SLEEVE_NUMBER != SLEEVE_NUMBER:
    raise AssertionError("the hub's fit notes name another part than the sleeve")
if SLEEVE.DISC_NUMBER != DISC_NUMBER:
    raise AssertionError("the hub's fit notes name another part than the disc")

# --- screw (MHA-SH-VN-59 DiscScrew, McMaster 91794A055) --------------------------
SCREW_MAJOR_DIA, SCREW_LENGTH, SCREW_HEAD_H, SCREW_HEAD_DIA, _SCREW_PITCH = (
    FILLISTER_SIZE
)
# Head diameter allowance over the catalogue size (contract §8, "head +0.05").
SCREW_HEAD_DIA_ALLOWANCE = 0.05

# --- turned profile ---------------------------------------------------------
# Owner ruling 2026-11-29 (#3902, H2: video-faithful disc hub, accept thin
# walls; the proportions scaled from t215 at 3:35, the disc OD 3.166 the
# scale).  Every turned diameter but the spigot prints .XX.  The flange is
# Ø.84, not the video's ≈.80: the smallest .XX flange at the Ø.70 circle
# whose least rim, less its .010 break, still holds the largest head on the
# farthest hole position (HEADS_ON_FLANGE_WORST) and keeps each #51 hole
# off the rim (HOLE_TO_RIM_WORST, an owner-accepted thin wall; Main,
# 2026-11-29: a hole meeting the rim break or a head overhanging the rim is
# a breakout, not a thin wall).
FLANGE_DIA = 21.336  # .84
FLANGE_DIA_PLACES = 2
FLANGE_THICK = 1.524  # .060
FLANGE_THICK_PLACES = 3  # the screw-tip-to-platen stack reads it (R9-5)
# The base step carries the set screw's tap and the oil hole: Ø.54 holds
# the set screw's 1.5D of full thread over the bore (rule 18,
# SET_SCREW_ENGAGEMENT_WORST); it runs to the hub's front face (.15 of step
# on the .060 flange, the video's ≈.15; owner ruling 2026-11-30, #3902,
# design F: the Ø.44 body ahead of it was the nut).
STEP_DIA = 13.716  # .54
STEP_DIA_PLACES = 2
# The spigot (``pd_transgear_disc_hub_geometry``): made to the disc's bore,
# its size REF and its clearance the requirement; the band is the analysis
# band of that fit, its length's the title block's row.
SPIGOT_DIA_MIN = SPIGOT_DIA + SPIGOT_DIA_BAND[1]
SPIGOT_LENGTH_MIN = SPIGOT_LENGTH - SPIGOT_LENGTH_BAND
SPIGOT_LENGTH_MAX = SPIGOT_LENGTH + SPIGOT_LENGTH_BAND
if not STEP_DIA < FLANGE_DIA:
    raise AssertionError("MHA-PD-17's base step and flange do not step out")

# --- overall: +/-.001 (owner ruling 2026-11-01, #2124) ----------------------
# Spigot end (on the step) to hub front face, a term of the disc cluster's
# stack (transgear_cluster_fit): it sets the collar air and leaves the front
# face never proud of the sleeve's nose at the worst case.
HUB_LENGTH = FIT.HUB_LENGTH
HUB_LENGTH_BAND = FIT.LENGTH_BAND
HUB_LENGTH_MIN = HUB_LENGTH - HUB_LENGTH_BAND
HUB_LENGTH_MAX = HUB_LENGTH + HUB_LENGTH_BAND
HUB_LENGTH_PLACES = FIT.LENGTH_PLACES
# The base step, flange rear face to hub front face: the overall less the
# spigot, never printed (the overall and the spigot are).  Its shortest is
# the shortest overall on the longest spigot.
STEP_LENGTH = HUB_LENGTH - SPIGOT_LENGTH  # .210
STEP_LENGTH_MIN = HUB_LENGTH_MIN - SPIGOT_LENGTH_MAX
if not FLANGE_THICK + printed_band_mm(FLANGE_THICK_PLACES, unit=UNIT) < STEP_LENGTH_MIN:
    raise AssertionError("MHA-PD-17's base step vanishes into its flange")
# Local z of the hub's front face (the spigot's end is z = +SPIGOT_LENGTH).
HUB_FRONT_Z = SPIGOT_LENGTH - HUB_LENGTH
STEP_FRONT_Z = -STEP_LENGTH

# --- bore on the sleeve's boss (MHA-PD-10) ------------------------------------
# Plain round, reamed through to .3135 (the owned adjustable reamer set,
# tools.reamers-adjustable-lms-5948; delegated ruling D19 as amended
# 2026-11-25, in the process plan), and printed as that size with no band
# (drawing-guidelines.md rule 4, form 2, made to fit): the sleeve's boss is
# turned last to this bore until the hub slides
# on by hand with no rock, so the hub itself is the boss's gauge.  BORE_BAND
# is the ANALYSIS band, what the reamer is taken
# to cut (.3135-.3140, the old printed +.0010/+.0005 on .313), never a
# printed limit; the plan accepts the bore inside it with a .3135 GO and a
# .314 NO-GO pin (owner ruling 2026-11-26), because the spigot's and the
# body's walls over it, the set screw's thread and the MHA-PD-10 boss wall
# all lean on it.
# What fails if the fit is .002 looser: the hub's rock on
# the boss (ROCK_ANGLE_MAX below) triples and the MHA-PD-22 collar to
# MHA-PD-06 disc air closes (pd_cluster_air.COLLAR_AIR charges it at the
# collar rim).  The hub does not drive through its bore: the set screw
# (below) drives it on the sleeve's flat.
BORE_DIA = 7.9629  # .3135, the reamer's size
BORE_PLACES = 4
BORE_BAND = (0.0127, 0.0)  # analysis (upper, lower) deviations: +.0005/0
# The spigot's root at the flange stays sharp so the disc's front face
# seats on the flange: the disc's bore chamfer clears it.  The base step's
# and the body's roots take the title block's inside corner; the #0-80
# heads stand clear of the step's fillet (checked with the head air below).
CORNER_RADIUS_MAX = 0.1016  # .004
if DISC.BORE_FRONT_CHAMFER_LIMITS[0] < CORNER_RADIUS_MAX:
    raise AssertionError("the disc's bore chamfer rides the spigot's corner")
INSIDE_CORNER_RADIUS_MAX = inside_corner_radius_mm(unit=UNIT)
# Both bore mouths: a 45° chamfer whose least leg clears the MHA-PD-10
# boss's root at its step (R.004 MAX), so the spigot's end, not its bore
# edge, seats on the step (owner audit 2026-11-29, inside-corner seats).
# The hub slides on with no radial clearance to spare (BOSS_CLEARANCE_LIMITS
# from .0000), so the leg alone must cover the radius.  Both ends take it,
# so the bore reads the same from either end; the front mouth's break was
# already the title block's.  The upper limit is the title block's chamfer
# break, which the seat annulus and the round engagement below already
# charge.  The sheet prints both, `.006-.010`, as a row of the bore's callout
# (ruling Q10, auto-selected after timeout 2026-12-01, owner may reverse; delegated ruling 2026-12-01, no precedent, owner review #2144: the
# title block's CHAMFER .010 MAX caps every MIN-only chamfer and the drawing
# prints that band).  The model cuts the minimum.
BORE_MOUTH_CHAMFER = 0.1524  # .006 MIN
BORE_MOUTH_CHAMFER_PLACES = 3
BORE_MOUTH_CHAMFER_LIMITS = (BORE_MOUTH_CHAMFER, edge_break_chamfer_mm(unit=UNIT))
BORE_MOUTH_CHAMFER_TEXT = (
    "2X "
    + "-".join(inch_text(leg, BORE_MOUTH_CHAMFER_PLACES) for leg in BORE_MOUTH_CHAMFER_LIMITS)
    + " X 45\u00b0"
)
# The least chamfer covers the largest root by at least the shop's .001
# size reading (tolerance-policy.md: a margin under it is no evidence).
BOSS_ROOT_MOUTH_MARGIN = BORE_MOUTH_CHAMFER_LIMITS[0] - SLEEVE.BOSS_ROOT_RADIUS_MAX
if BOSS_ROOT_MOUTH_MARGIN < 0.0254 - 1e-9:
    raise AssertionError("the hub's bore mouth rides MHA-PD-10's boss root")

# (least, greatest) diametral clearance of the round bore on the sleeve's
# boss: the MODELLED result of the fit by feel (the boss's analysis band
# under the reamer's), which the stacks consume.  The acceptance "slides on
# by hand, no rock" has to deliver a clearance inside it: no bind, and no
# more than BOSS_CLEARANCE.
if not math.isclose(BORE_DIA, SLEEVE.BOSS_DIA + SLEEVE.BOSS_DIA_BAND[0]):
    raise AssertionError("the hub's reamer is not the sleeve boss's largest size")
BOSS_CLEARANCE_LIMITS = (
    round(BORE_DIA + BORE_BAND[1] - (SLEEVE.BOSS_DIA + SLEEVE.BOSS_DIA_BAND[0]), 6),
    round(BORE_DIA + BORE_BAND[0] - (SLEEVE.BOSS_DIA + SLEEVE.BOSS_DIA_BAND[1]), 6),
)  # .0000 .. .0010
# The greatest: the hub's rock on the boss reads it.
BOSS_CLEARANCE = BOSS_CLEARANCE_LIMITS[1]
if BOSS_CLEARANCE_LIMITS[0] < 0.0:
    raise AssertionError(f"MHA-PD-17 binds on the sleeve's boss: {BOSS_CLEARANCE_LIMITS}")

# The spigot's end seats on the step.  The round
# engagement below still allows the conservative slide it was sized for:
# forward off the step by up to the disc's whole end float (hub on the front
# bushing, sleeve on the rear), its front face then past the nose.
_HUB_SLIDE_MAX = FIT.END_FLOAT_RANGE[1]
_TOOTH_LENGTHS = (
    SLEEVE.FACE_WIDTH - SLEEVE.FACE_WIDTH_BAND,
    SLEEVE.FACE_WIDTH + SLEEVE.FACE_WIDTH_BAND,
)
_SLEEVE_LENGTH_MIN = SLEEVE.OVERALL_LENGTH - SLEEVE.OVERALL_LENGTH_BAND


# Round engagement on the boss: from the boss's first full round (the hub
# bore's rear edge break, or ahead of it the form cutter's run-out slots at
# their deepest) to the hub bore's front edge break or the nose's, whichever
# is nearer, over the hub's slide.  The title block's edge break comes off
# every exposed end of the contact (codjiflo P2 on 6228b6ead), as the
# sleeve's own bearing span does (pd_cluster_air.SLEEVE_COCK).
_ENGAGEMENT_EDGE_BREAK = edge_break_chamfer_mm(unit=UNIT)
ROUND_ENGAGEMENT_MIN = min(
    *(
        tooth
        + HUB_LENGTH_MIN
        - _ENGAGEMENT_EDGE_BREAK
        - max(tooth + _ENGAGEMENT_EDGE_BREAK, SLEEVE.CUTTER_RUNOUT_END_WORST)
        for tooth in _TOOTH_LENGTHS
    ),
    _SLEEVE_LENGTH_MIN
    - _ENGAGEMENT_EDGE_BREAK
    - max(
        _TOOTH_LENGTHS[1] + _HUB_SLIDE_MAX + _ENGAGEMENT_EDGE_BREAK,
        SLEEVE.CUTTER_RUNOUT_END_WORST,
    ),
)

# --- the seat: the spigot's end on the sleeve's step ---------------------------
# The step face is the pinion's end between the boss and the tip circle.
# The spigot's end bears from its bore's edge break to the smallest tip
# circle (the tooth edges are never broken, TOOTH_EDGE_NOTE).
EDGE_BREAK_MAX = edge_break_chamfer_mm(unit=UNIT)  # .010
_BORE_MAX = BORE_DIA + BORE_BAND[0]
SEAT_INNER_R = _BORE_MAX / 2.0 + max(BORE_MOUTH_CHAMFER_LIMITS)
SEAT_CONTACT_R = (SLEEVE.OUTSIDE_DIA + SLEEVE.OUTSIDE_DIA_BAND[1]) / 2.0


# A real form cutter leaves partial-depth gaps at the step. Use the sleeve
# owner's bounded end-envelope sections, never a full-depth ideal involute.
# Compare every printed setting/tip/step/full-depth corner on the common
# contact annulus; smaller step-minus-depth and inward tool translation can
# only remove more of that annulus.  The sleeve prints only its full depth's
# MIN and the run-out's MAX, past the step, so the deepest corner is full
# depth at the step itself: the whole form gap, whatever cutter cut it.
SEAT_ANNULUS_AREA = math.pi * (SEAT_CONTACT_R**2 - SEAT_INNER_R**2)
_SEAT_AREA_BOUNDS = tuple(
    SLEEVE.step_seat_area_bounds_mm2(
        SEAT_INNER_R,
        SEAT_CONTACT_R,
        profile=profile,
        station_mm=station,
        full_depth_mm=min(full_depth, station),
    )
    for profile in SLEEVE.manufactured_profiles()
    for station in (
        SLEEVE.FACE_WIDTH - SLEEVE.FACE_WIDTH_BAND,
        SLEEVE.FACE_WIDTH + SLEEVE.FACE_WIDTH_BAND,
    )
    for full_depth in (SLEEVE.FULL_DEPTH_MIN, SLEEVE.FULL_DEPTH_MAX)
)
SEAT_CONTACT_AREA_BOUNDS = (
    min(lower for lower, _upper in _SEAT_AREA_BOUNDS),
    min(upper for _lower, upper in _SEAT_AREA_BOUNDS),
)
SEAT_CONTACT_AREA = SEAT_CONTACT_AREA_BOUNDS[0]
if not 0.0 < SEAT_CONTACT_AREA <= SEAT_CONTACT_AREA_BOUNDS[1] <= SEAT_ANNULUS_AREA:
    raise AssertionError("the finite cutter leaves no bounded spigot seat")
SEAT_ISLAND_FRACTION = SEAT_CONTACT_AREA / SEAT_ANNULUS_AREA

# --- geometric control --------------------------------------------------------
# All turned in one setup with the bore, datum A.  The flange's rear face
# clamps the disc's front face, and the spigot's end seats the hub on the
# step, so both are held square to A: the paper-drive assembly's disc tilt
# reads each value over its zone (the flange's diameter; the seat's contact
# circle) plus the hub's rock on the boss, the greatest clearance over the
# shortest round engagement, unpreloaded on the step.  Both printed at the
# shop's .001 row (owner ruling 2026-11-08 (Pedro), #2144 item 3.2, for the
# spigot end) until #4372.  The spigot end now prints .002 (owner question
# timed out 2026-12-10, default applied to the spigot end only, owner may
# reverse; delegated ruling 2026-12-10 (Main), no precedent, owner review
# #2144): its term charges the platen air
# (statistical), which keeps .0860 mm at .002 and closes under its .03 mm
# floor with the spigot end at .004.  The collar-to-disc air it closes is
# felt at MHA-PD-00 and recovered there if short (pd_cluster_air.
# ASSEMBLY_ACCEPTED_COLLAR_SOURCES).  The flange's rear face stays .001: its
# term is in the collar air's D21 budget, and at .002 the pairs D21 allows
# close the air (the hub face station or the seat with the sleeve's bore,
# .1003 and .0948 mm under the .1016 floor).
BORE_DATUM = "A"
# The frame prints GEOMETRIC_TOLERANCES_IN; readers take the derived mm.
GEOMETRIC_TOLERANCES_IN: dict[str, str] = {
    "flange rear face perpendicularity to bore": ".001",
    "spigot end perpendicularity to bore": ".002",
}
GEOMETRIC_TOLERANCES_MM: dict[str, float] = {
    key: float(value) * MM_PER_IN for key, value in GEOMETRIC_TOLERANCES_IN.items()
}
FLANGE_FACE_PERPENDICULARITY = float(
    GEOMETRIC_TOLERANCES_MM["flange rear face perpendicularity to bore"]
)
FLANGE_FACE_PERPENDICULARITY_ZONE_DIA = FLANGE_DIA
SPIGOT_END_PERPENDICULARITY = float(
    GEOMETRIC_TOLERANCES_MM["spigot end perpendicularity to bore"]
)
SPIGOT_END_PERPENDICULARITY_ZONE_DIA = 2.0 * SEAT_CONTACT_R
ROCK_ANGLE_MAX = BOSS_CLEARANCE / ROUND_ENGAGEMENT_MIN  # rad

# The disc's rear face stands in air ahead of the 12T's face: the shortest
# spigot less the thickest disc, less the disc's rear-face parallelism and
# its tilt (the step, the spigot's end, the flange's face and the rock) at
# its bore's edge.  The disc's bore is outside the 12T's tips, so this is
# axial air, never a radial overlap.
DISC_TILT_MAX = (
    SLEEVE.STEP_FACE_PERPENDICULARITY / SLEEVE.STEP_FACE_PERPENDICULARITY_ZONE_DIA
    + SPIGOT_END_PERPENDICULARITY / SPIGOT_END_PERPENDICULARITY_ZONE_DIA
    + FLANGE_FACE_PERPENDICULARITY / FLANGE_FACE_PERPENDICULARITY_ZONE_DIA
    + ROCK_ANGLE_MAX
)  # rad
DISC_STEP_GAP_NOMINAL = SPIGOT_LENGTH - DISC.FACE_WIDTH  # .026
DISC_STEP_GAP_WORST = (
    SPIGOT_LENGTH_MIN
    - DISC.FACE_WIDTH_MAX
    - DISC.REAR_FACE_PARALLELISM_BOUND_MM
    - DISC_TILT_MAX * DISC.BORE_DIA_MAX / 2.0
)
if DISC_STEP_GAP_WORST <= 0.0:
    raise AssertionError(
        f"the disc's rear face reaches the 12T: {DISC_STEP_GAP_WORST:.3f}"
    )

# --- drilled holes (the title block's DRILLED HOLES row, +.004/0) -----------
DRILL_OVERSIZE = drilled_oversize_mm(unit=UNIT)
SCREW_HOLE_PLACES = 3
OIL_HOLE_DIA = 1.0922  # .043, a #57 drill
OIL_HOLE_PLACES = 3

_BAND = {places: printed_band_mm(places, unit=UNIT) for places in (1, 2, 3)}

# The disc's bore stands outside the 12T's tips (DISC_STEP_GAP_WORST above is
# axial air only): the least bore over the largest tip circle.
DISC_BORE_TO_TIPS_WORST = (
    DISC.BORE_DIA_MIN - (SLEEVE.OUTSIDE_DIA + SLEEVE.OUTSIDE_DIA_BAND[0])
) / 2.0
if DISC_BORE_TO_TIPS_WORST <= 0.0:
    raise AssertionError("the disc's bore closes on the 12T's tips")

# --- the set screw on the sleeve's flat (MHA-PD-VN-73, McMaster 91375A053) ---
# Owner ruling 2026-11-29 (#3902, ruling 5 refined for rules 17/18): the hub
# drives through one radial cup-point set screw in the base step, on local
# -Y over the sleeve's D-flat, replacing the MHA-PD-VN-69 chord key pin and
# its ream (#3896).  The tap runs from the step's O.D. through into the
# bore; the screw is set on the flat at assembly, the hub's spigot seated on
# the step, and it fixes the hub on the sleeve axially and in rotation.  Its
# station prints from the flange's rear face, the face every printed length
# of the part runs from; the third place centres the tap in the step for
# its ligaments (rule 3; SET_SCREW_TAP_TO_STEP_FACES_WORST below).
SET_SCREW_NUMBER = _config.parts("pd-vn-transgear-hub-set-screw")["number"]
SET_SCREW_THREAD = SET_SCREW.THREAD
SET_SCREW_TAP_SPEC = HoleSpec("tapped", SET_SCREW_THREAD, end="through_next")
SET_SCREW_TAP_DRILL_DIA = blind_cut_dia_mm(SET_SCREW_TAP_SPEC)  # 3/64
SET_SCREW_TAP_MAJOR = THREAD_MAJOR_MM[SET_SCREW_THREAD]
if abs(SET_SCREW_TAP_MAJOR - SET_SCREW.MAJOR_DIA) > 1e-9:
    raise AssertionError("the hub's tap and MHA-PD-VN-73 disagree on the #0-80 major")
# The tapped major's allowance over basic (contract §8, "tap major 0.025" radial).
SET_SCREW_TAP_MAJOR_ALLOWANCE = 0.05
SET_SCREW_TAP_PLACES = 4  # the 3/64 tap drill, .0469
SET_SCREW_AZIMUTH_DEG = 270.0  # local -Y, over the flat
OIL_HOLE_AZIMUTH_DEG = 90.0  # local +Y, opposite it
SET_SCREW_STATION = 3.429  # .135 from the flange's rear face
SET_SCREW_STATION_PLACES = 3
SET_SCREW_STATION_RANGE = (
    SET_SCREW_STATION - _BAND[SET_SCREW_STATION_PLACES],
    SET_SCREW_STATION + _BAND[SET_SCREW_STATION_PLACES],
)
SET_SCREW_Z = -SET_SCREW_STATION
_FLANGE_FRONT_MAX = FLANGE_THICK + _BAND[FLANGE_THICK_PLACES]
_STEP_LENGTH_MIN = STEP_LENGTH_MIN
if not _FLANGE_FRONT_MAX < SET_SCREW_STATION_RANGE[0] < SET_SCREW_STATION_RANGE[1] < (
    _STEP_LENGTH_MIN
):
    raise AssertionError("MHA-PD-17's set screw station leaves the base step")


def _sag(radius: float, half_width: float) -> float:
    """How far a round of ``radius`` falls across a chord ``half_width`` off
    its crown: the metal a radial tap loses at its sides."""
    return radius - math.sqrt(radius * radius - half_width * half_width)


# Full thread in the step (rule 18), the dt_arbor_pedestal_spec /
# ch_fulcrum_keeper_spec set_screw_wall_terms precedent: the step at its
# least .XX radius over the bore at its largest, less what the thread cannot
# use (both rounds' sag across the major, the one-pitch entry chamfer).
_STEP_R_MIN = (STEP_DIA - _BAND[STEP_DIA_PLACES]) / 2.0
_STEP_R_MAX = (STEP_DIA + _BAND[STEP_DIA_PLACES]) / 2.0
_BORE_R_MAX = _BORE_MAX / 2.0
_SET_SCREW_HALF_MAJOR = SET_SCREW_TAP_MAJOR / 2.0
SET_SCREW_WALL_TERMS = {
    "step radius at .XX minimum": _STEP_R_MIN,
    "bore radius at its maximum": -_BORE_R_MAX,
    "step sag across the thread": -_sag(_STEP_R_MIN, _SET_SCREW_HALF_MAJOR),
    "bore sag across the thread": -_sag(_BORE_R_MAX, _SET_SCREW_HALF_MAJOR),
    "one-pitch entry chamfer": -SET_SCREW.PITCH,
}
SET_SCREW_FULL_THREAD = sum(SET_SCREW_WALL_TERMS.values())
_FULL_THREAD_INNER_R = _BORE_R_MAX + _sag(_BORE_R_MAX, _SET_SCREW_HALF_MAJOR)
_FULL_THREAD_OUTER_R = _FULL_THREAD_INNER_R + SET_SCREW_FULL_THREAD
# The screw's own full thread, its cup on the flat (FLAT_RANGE below), from
# one pitch above the cup to the socket-end chamfer, at either length limit:
# the length it engages is its overlap with the step's full thread.
_FLAT_RANGE = (
    SLEEVE.FLAT_TO_AXIS + SLEEVE.FLAT_TO_AXIS_BAND[1],
    SLEEVE.FLAT_TO_AXIS + SLEEVE.FLAT_TO_AXIS_BAND[0],
)
SET_SCREW_ENGAGEMENT_WORST = min(
    min(flat + length - SET_SCREW.SOCKET_CHAMFER, _FULL_THREAD_OUTER_R)
    - max(flat + SET_SCREW.POINT_LENGTH, _FULL_THREAD_INNER_R)
    for flat in _FLAT_RANGE
    for length in SET_SCREW.LENGTH_LIMITS
)
SET_SCREW_ENGAGEMENT_FLOOR_D = DISC.ENGAGEMENT_FLOOR_D  # 1.5
SET_SCREW_ENGAGEMENT_D = SET_SCREW_ENGAGEMENT_WORST / SET_SCREW_TAP_MAJOR
if SET_SCREW_ENGAGEMENT_D < SET_SCREW_ENGAGEMENT_FLOOR_D - 1e-9:
    raise AssertionError(
        f"MHA-PD-VN-73 engages {SET_SCREW_ENGAGEMENT_D:.2f}D of full thread in the "
        f"base step (< {SET_SCREW_ENGAGEMENT_FLOOR_D}D)"
    )
# Its socket face: on the longest screw over the deepest flat it stands
# proud of the least step, in free air beside the disc-screw heads
# (SET_SCREW_TO_HEAD_AIR_WORST); on the shortest over the shallowest flat it
# sits under the largest step's O.D.
SET_SCREW_PROUD_MAX = _FLAT_RANGE[1] + SET_SCREW.LENGTH_LIMITS[1] - _STEP_R_MIN
SET_SCREW_SOCKET_R_MAX = _FLAT_RANGE[1] + SET_SCREW.LENGTH_LIMITS[1]

# The screw lands on the flat.  In the sleeve's frame (its rear face z 0)
# the hub's spigot seated on the step puts the tap's axis at the tooth
# length plus the spigot plus the station; the tap's thread major stays
# ahead of the flat's end wall and its title-block inside corner at the
# shortest stack, and behind the nose at the longest.
_INSIDE_CORNER_R = inside_corner_radius_mm(unit=UNIT)
SET_SCREW_SLEEVE_Z = SLEEVE.FACE_WIDTH + SPIGOT_LENGTH + SET_SCREW_STATION  # .814
SET_SCREW_SLEEVE_Z_RANGE = (
    _TOOTH_LENGTHS[0] + SPIGOT_LENGTH_MIN + SET_SCREW_STATION_RANGE[0],
    _TOOTH_LENGTHS[1] + SPIGOT_LENGTH_MAX + SET_SCREW_STATION_RANGE[1],
)
_SET_SCREW_TAP_MAJOR_MAX_R = (SET_SCREW_TAP_MAJOR + SET_SCREW_TAP_MAJOR_ALLOWANCE) / 2.0
SET_SCREW_FLAT_END_CLEARANCE_WORST = (
    SET_SCREW_SLEEVE_Z_RANGE[0]
    - _SET_SCREW_TAP_MAJOR_MAX_R
    - (SLEEVE.FLAT_END_STATION + SLEEVE.STATION_TOL + _INSIDE_CORNER_R)
)
if SET_SCREW_FLAT_END_CLEARANCE_WORST <= 0.0:
    raise AssertionError(
        "MHA-PD-VN-73 reaches the sleeve flat's end wall: "
        f"{SET_SCREW_FLAT_END_CLEARANCE_WORST:.3f}"
    )
SET_SCREW_NOSE_CLEARANCE_WORST = (
    _SLEEVE_LENGTH_MIN - SET_SCREW_SLEEVE_Z_RANGE[1] - _SET_SCREW_TAP_MAJOR_MAX_R
)
if SET_SCREW_NOSE_CLEARANCE_WORST <= 0.0:
    raise AssertionError("MHA-PD-VN-73 lands past the sleeve's nose")
# Across the flat: its least chord, where the boss's least round meets its
# deepest plane, holds the whole cup.
SET_SCREW_FLAT_CHORD_MIN = 2.0 * math.sqrt(
    ((SLEEVE.BOSS_DIA + SLEEVE.BOSS_DIA_BAND[1]) / 2.0) ** 2 - _FLAT_RANGE[1] ** 2
)
if SET_SCREW_FLAT_CHORD_MIN <= SET_SCREW.CUP_DIA:
    raise AssertionError("MHA-PD-VN-73's cup overhangs the sleeve's flat")

# Torque (owner ruling 2026-11-29, #3902, via Main): the operating demand is
# the platen's drag at the 12T (pd_feed_drag).  The screw holds it by its
# seated cup: Unbrako's socket set screw sheet (inch, #0 to #10, "Holding
# power" table, cup point in a Class 2B tap on Rc 15-35 shafting) gives the
# #0 an axial holding power of 50 lbf at its 1.0 lbf.in recommended
# seating torque; the torque it holds is that force at the cup's lever, the
# flat's least distance from the axis.  The margin is the same sheet's
# dynamic-load safety factor's upper end (4.0-8.0): the feed reverses when
# paper is wound back.  At abuse (the platen against an end, the knob
# forced) the hub slips on the flat before anything breaks, and the feed
# rack sets paper position, so a slip costs no part; past about 25° of slip
# the flat's corner meets the screw's side and drives positively.
SET_SCREW_SEATING_TORQUE_NMM = 1.0 * 4.4482216152605 * MM_PER_IN  # 1.0 lbf.in
SET_SCREW_AXIAL_HOLDING_N = 50.0 * 4.4482216152605  # 50 lbf
SET_SCREW_TORQUE_CAPACITY_NMM = SET_SCREW_AXIAL_HOLDING_N * _FLAT_RANGE[0]
SET_SCREW_TORQUE_DEMAND_NMM = FEED.FEED_TORQUE_AT_SLEEVE_NMM
SET_SCREW_TORQUE_MARGIN = SET_SCREW_TORQUE_CAPACITY_NMM / SET_SCREW_TORQUE_DEMAND_NMM
SET_SCREW_TORQUE_MARGIN_MIN = 8.0
if SET_SCREW_TORQUE_MARGIN < SET_SCREW_TORQUE_MARGIN_MIN:
    raise AssertionError(
        f"MHA-PD-VN-73 holds {SET_SCREW_TORQUE_CAPACITY_NMM:.0f} N mm on the flat, "
        f"under {SET_SCREW_TORQUE_MARGIN_MIN} x the {SET_SCREW_TORQUE_DEMAND_NMM:.0f} "
        "N mm feed demand"
    )

# The oil hole is match-drilled at assembly through hub and sleeve together,
# on +Y at the set screw's station.  The sleeve's model drills it at the
# same station in its own frame.
OIL_HOLE_SLEEVE_Z = SET_SCREW_SLEEVE_Z

# --- worst-case walls (drawing-guidelines.md rule 17 (walls and webs)) ----------------------------------------
_SCREW_HOLE_MAX_R = (SCREW_HOLE_DIA + DRILL_OVERSIZE) / 2.0
_OIL_HOLE_MAX_R = (OIL_HOLE_DIA + DRILL_OVERSIZE) / 2.0
_HEAD_MAX_R = (SCREW_HEAD_DIA + SCREW_HEAD_DIA_ALLOWANCE) / 2.0
WALL_FLOOR = WALL_TARGET_MM
# Air from a disc screw's head to the base step: a clearance for the driver
# and the head's seat clear of the step root's fillet, not a web.
HEAD_AIR_MIN = max(1.0, INSIDE_CORNER_RADIUS_MAX)


def head_air_worst(bolt_circle_dia: float, step_dia: float) -> float:
    """Air from the largest head, on the circle's nearest hole position, to
    the largest base step."""
    return (
        bolt_circle_dia / 2.0
        - BOLT_CIRCLE_POSITION_TOL
        - _HEAD_MAX_R
        - (step_dia + _BAND[STEP_DIA_PLACES]) / 2.0
    )


def hole_to_rim_worst(flange_dia: float, bolt_circle_dia: float) -> float:
    """Finished wall from the largest screw hole, on the circle's furthest
    hole position, to the smallest flange's rim: the rim's edge break and
    the hole's mouth break both come off it at the face."""
    return (
        (flange_dia - _BAND[FLANGE_DIA_PLACES]) / 2.0
        - (bolt_circle_dia / 2.0 + BOLT_CIRCLE_POSITION_TOL)
        - _SCREW_HOLE_MAX_R
        - 2.0 * EDGE_BREAK_MAX
    )


def heads_on_flange_worst(flange_dia: float, bolt_circle_dia: float) -> float:
    """The smallest flange's rim, less its edge break, outside the largest
    head on the circle's furthest hole position: positive, the heads sit
    wholly on the flange's face."""
    return (
        (flange_dia - _BAND[FLANGE_DIA_PLACES]) / 2.0
        - EDGE_BREAK_MAX
        - (bolt_circle_dia / 2.0 + BOLT_CIRCLE_POSITION_TOL + _HEAD_MAX_R)
    )


STEP_WALL_WORST = _STEP_R_MIN - _BORE_R_MAX
SPIGOT_WALL_NOMINAL = (SPIGOT_DIA - BORE_DIA) / 2.0
SPIGOT_WALL_WORST = (SPIGOT_DIA_MIN - _BORE_MAX) / 2.0
HEAD_TO_STEP_NOMINAL = BOLT_CIRCLE_DIA / 2.0 - SCREW_HEAD_DIA / 2.0 - STEP_DIA / 2.0
HEAD_TO_STEP_WORST = head_air_worst(BOLT_CIRCLE_DIA, STEP_DIA)
HOLE_TO_RIM_NOMINAL = FLANGE_DIA / 2.0 - BOLT_CIRCLE_DIA / 2.0 - SCREW_HOLE_DIA / 2.0
HOLE_TO_RIM_WORST = hole_to_rim_worst(FLANGE_DIA, BOLT_CIRCLE_DIA)
HEADS_ON_FLANGE_WORST = heads_on_flange_worst(FLANGE_DIA, BOLT_CIRCLE_DIA)
# The flange is the smallest .XX size that keeps both: one row smaller and
# a head overhangs the rim's break, or the hole meets it.
if HEADS_ON_FLANGE_WORST < 0.0 or HOLE_TO_RIM_WORST <= 0.0:
    raise AssertionError(
        f"MHA-PD-17's Ø{FLANGE_DIA / MM_PER_IN:.2f} flange lets a disc-screw head or "
        f"hole break out of its rim: {HEADS_ON_FLANGE_WORST:.3f}, {HOLE_TO_RIM_WORST:.3f}"
    )
_FLANGE_ONE_ROW_LESS = FLANGE_DIA - _BAND[FLANGE_DIA_PLACES]
if (
    heads_on_flange_worst(_FLANGE_ONE_ROW_LESS, BOLT_CIRCLE_DIA) >= 0.0
    and hole_to_rim_worst(_FLANGE_ONE_ROW_LESS, BOLT_CIRCLE_DIA) > 0.0
):
    raise AssertionError("MHA-PD-17's flange is not the smallest that holds the heads")
HOLE_TO_BORE_WORST = (
    BOLT_CIRCLE_DIA / 2.0
    - BOLT_CIRCLE_POSITION_TOL
    - _SCREW_HOLE_MAX_R
    - _BORE_MAX / 2.0
)
# The #51 drill runs past the flange into air beside the base step: its
# nearest edge stays outside the largest step.
HOLE_TO_STEP_WORST = (
    BOLT_CIRCLE_DIA / 2.0 - BOLT_CIRCLE_POSITION_TOL - _SCREW_HOLE_MAX_R - _STEP_R_MAX
)
if HOLE_TO_STEP_WORST <= 0.0:
    raise AssertionError("a disc-screw hole cuts into MHA-PD-17's base step")
# The holes' edges to the step's front face, and to the flange's front face
# (the step's root, where each mouth meets the step's O.D.): the station's
# printed band against the shortest step and the thickest flange.
SET_SCREW_TAP_TO_STEP_FACES_WORST = (
    _STEP_LENGTH_MIN - SET_SCREW_STATION_RANGE[1] - _SET_SCREW_TAP_MAJOR_MAX_R,
    SET_SCREW_STATION_RANGE[0] - _FLANGE_FRONT_MAX - _SET_SCREW_TAP_MAJOR_MAX_R,
)  # (front face, step root)
OIL_HOLE_TO_STEP_FACES_WORST = (
    _STEP_LENGTH_MIN - SET_SCREW_STATION_RANGE[1] - _OIL_HOLE_MAX_R,
    SET_SCREW_STATION_RANGE[0] - _FLANGE_FRONT_MAX - _OIL_HOLE_MAX_R,
)  # (front face, step root)
# The oil hole's ligament to the sleeve's nose (the sleeve's wall): the
# shortest sleeve less the station's furthest.
OIL_HOLE_TO_NOSE = SLEEVE.OVERALL_LENGTH - OIL_HOLE_SLEEVE_Z - OIL_HOLE_DIA / 2.0
OIL_HOLE_TO_NOSE_WORST = (
    _SLEEVE_LENGTH_MIN - SET_SCREW_SLEEVE_Z_RANGE[1] - _OIL_HOLE_MAX_R
)
# The set screw's proud socket beside the nearest disc-screw head: the
# head's axis on its innermost position, off the set screw's radial axis,
# less both radii (their axial spans overlap at the flange's face).
_SET_SCREW_AXIS = (
    math.cos(math.radians(SET_SCREW_AZIMUTH_DEG)),
    math.sin(math.radians(SET_SCREW_AZIMUTH_DEG)),
)
SET_SCREW_TO_HEAD_AIR_WORST = min(
    abs(
        (BOLT_CIRCLE_DIA / 2.0 - BOLT_CIRCLE_POSITION_TOL)
        * (
            math.cos(math.radians(angle)) * _SET_SCREW_AXIS[1]
            - math.sin(math.radians(angle)) * _SET_SCREW_AXIS[0]
        )
    )
    for angle in SCREW_ANGLES_DEG
    if math.cos(math.radians(angle - SET_SCREW_AZIMUTH_DEG)) > 0.0
) - _HEAD_MAX_R - SET_SCREW.MAJOR_DIA / 2.0
if SET_SCREW_TO_HEAD_AIR_WORST <= 0.0:
    raise AssertionError("MHA-PD-VN-73's socket meets a disc-screw head")

for _label, _wall, _floor in (
    ("base step wall over the bore", STEP_WALL_WORST, WALL_FLOOR),
    ("spigot wall over the bore", SPIGOT_WALL_WORST, WALL_FLOOR),
    ("screw hole to bore", HOLE_TO_BORE_WORST, WALL_FLOOR),
):
    if _wall < _floor - 1e-9:
        raise AssertionError(f"MHA-PD-17 {_label}: {_wall:.3f} worst < floor {_floor}")

# Finished, the walls over the bore also pay the title block's .010 break at
# both edges of their exposed end (Codjiflo, #2124; the flange rim's
# pattern): the base step's at the hub front face (the O.D.'s rim and the
# bore's mouth), the spigot's at its end on the step.  The spigot's (the
# MHA-PD-06 bore's fit) lands between the .060 floor and the .080 target;
# the bore's callout states the least (rule 20; pd-transgear-disc-hub.yaml).
# The Ø.44 body's wall, the owner-accepted RV-05, went with the body (owner
# ruling 2026-11-30, #3902, design F).
BORE_WALLS_FINISHED = {
    "base step wall over the bore": STEP_WALL_WORST - 2.0 * EDGE_BREAK_MAX,
    "spigot wall over the bore": SPIGOT_WALL_WORST - 2.0 * EDGE_BREAK_MAX,
}
for _label, _wall in BORE_WALLS_FINISHED.items():
    if _wall < WALL_FLOOR_MM - 1e-9:
        raise AssertionError(f"MHA-PD-17 {_label}: {_wall:.3f} finished < floor")
BORE_WALL_FINISHED_MIN = min(BORE_WALLS_FINISHED.values())


def _floored_in(value_mm: float) -> float:
    """A worst case as the sheet states it: floored to three inch places."""
    return DISC.inch_floor_mm(value_mm, 3)


BORE_WALL_TEXT = f"WALL {inch_text(_floored_in(BORE_WALL_FINISHED_MIN), 3)} MIN"

# --- owner-accepted shortfalls -------------------------------------------------
# Owner ruling 2026-11-29 (#3902): "video-faithful disc hub, accept thin
# walls".  Each value below is under the .060 floor (or, for the head air,
# the 1 mm clearance above) at the printed worst case, and its sheet states
# it (rule 20); pd-transgear-disc-hub.yaml carries each as an owner-accepted
# machinist exception quoting the value.  A value may thin to its accepted
# number, never past it: the guard below holds each worst case at or over
# the value the exception quotes, and over zero (no breakout).
OWNER_ACCEPTED_SHORTFALLS: dict[str, tuple[str, float, float]] = {
    # label: (exception id, worst case mm, accepted value mm as printed)
    "#51 disc-screw hole to the flange rim, finished": (
        "RV-06",
        HOLE_TO_RIM_WORST,
        0.004 * MM_PER_IN,
    ),
    "#0-80 set-screw tap major to the base step's faces": (
        "RV-07",
        min(SET_SCREW_TAP_TO_STEP_FACES_WORST),
        0.033 * MM_PER_IN,
    ),
    "#57 oil hole to the base step's faces": (
        "RV-08",
        min(OIL_HOLE_TO_STEP_FACES_WORST),
        0.040 * MM_PER_IN,
    ),
    "disc-screw head air to the base step": (
        "RV-09",
        HEAD_TO_STEP_WORST,
        0.021 * MM_PER_IN,
    ),
    # Owner ruling 2026-11-30 (#3902, design F, hub re-read): the nose ends
    # with the hub's front face, so the match-drilled oil hole keeps the
    # same ligament to it as to that face (RV-08's, the same station).
    "#57 oil hole to the MHA-PD-10 nose": (
        "RV-10",
        OIL_HOLE_TO_NOSE_WORST,
        0.042 * MM_PER_IN,
    ),
}
for _label, (_id, _worst, _accepted) in OWNER_ACCEPTED_SHORTFALLS.items():
    if _accepted <= 0.0 or _worst < _accepted - 1e-9:
        raise AssertionError(
            f"MHA-PD-17 {_label}: {_worst / MM_PER_IN:.4f} worst under the "
            f"owner-accepted {_accepted / MM_PER_IN:.3f} ({_id})"
        )

# --- sheet --------------------------------------------------------------------
# Each requirement is flagged at its feature (rule 7): a callout carries at
# most two lines of words, and each fit is one numbered note its callout
# links (mate, acceptance and the one reason), as is the requirement
# several dimensions share.
COLLAR_NUMBER = _config.parts("pd-transgear-drive-collar")["number"]
STACK_NOTE = 1
BORE_NOTE = 2
SPIGOT_NOTE = 3
# The bore is reamed through and the sleeve's boss turned to it: the
# process, the link to its fit note, then the least finished wall over it
# (rule 20).  The note names the mate made to this bore (rule 4, made to
# fit; the acceptance prints once, on the sleeve's sheet).  Why the bore is
# reamed is the registry's (cad/config/necessity/pd-transgear-disc-hub.yaml,
# owner ruling 2026-11-24: the reason is not printed on the sheet).
BORE_CALLOUT_BELOW = "\n".join(
    (
        "REAM THRU",
        BORE_MOUTH_CHAMFER_TEXT,
        f"SEE NOTE {BORE_NOTE}",
        BORE_WALL_TEXT,
    )
)
BORE_NOTE_TEXT = f"{SLEEVE_NUMBER} IS TURNED TO THIS BORE."
# The overall prints the disc cluster's band and names the stack it serves
# (rule 4); the spigot's length, the stack's other term on this part, is
# held at the title block's .XXX row because at the .XX row the collar air
# closes under its floor (pd_cluster_air.require_air; delegated ruling D21,
# 2026-11-25), so its third place states that function (rule 3) by the same
# note, which names both parts: one reason, once, linked from both.
STACK_TEXT = f"{STACK_NAME}: SETS {COLLAR_NUMBER} TO {DISC_NUMBER} CLEARANCE."
HUB_LENGTH_CALLOUT = f"SEE NOTE {STACK_NOTE}"
SPIGOT_LENGTH_CALLOUT = f"SEE NOTE {STACK_NOTE}"
# The flange's .XXX thickness sets the disc screws' reach (the cut window
# in pd_transgear_disc_screw_spec reads it).
FLANGE_THICK_CALLOUT = f"SETS {SCREW_NAME}\n{SCREW_NUMBER} REACH"
# The spigot is made to the disc's reamed bore (rule 4, made to fit): its
# size prints REF and its callout says what it is turned to; its note gives
# the requirement, the diametral clearance in that bore.  Its sharp root is
# a single limit on the edge view, on a leader to the corner (rule 16;
# machinist review 2026-11-24, three runs: in the note it was linked to the
# fit, not to the corner).  The reasons are the registry's.
SPIGOT_CALLOUT_BELOW = "\n".join(
    (f"TURN TO {DISC_NUMBER} BORE", f"SEE NOTE {SPIGOT_NOTE}")
)
SPIGOT_CLEARANCE_TEXT = "-".join(inch_text(value, 3) for value in SPIGOT_CLEARANCE)
SPIGOT_NOTE_TEXT = f"CLEARANCE {SPIGOT_CLEARANCE_TEXT} IN {DISC_NUMBER} BORE."
SPIGOT_ROOT_CALLOUT = f"R{inch_text(CORNER_RADIUS_MAX, 3)} MAX"
# The numbered notes, in order.
NOTE_TEXTS = {
    STACK_NOTE: STACK_TEXT,
    BORE_NOTE: BORE_NOTE_TEXT,
    SPIGOT_NOTE: SPIGOT_NOTE_TEXT,
}

# Callouts the sheet hangs on the native dimensions.  The holes are drilled
# (the title block's DRILLED HOLES row governs their sizes); the three screw
# holes are one patterned feature, equally spaced on the printed circle,
# their finished wall to the rim stated (rule 20).  The oil hole is drilled
# with the hub seated on the sleeve, through both, at the set screw's
# station on +Y (R9-60): a match-drill at assembly with its mate.  The set
# screw's tap runs through the step into the bore on -Y; each states its
# least ligament to the step's faces (rule 20).
SCREW_HOLE_RIM_WALL_TEXT = (
    f"WALL {inch_text(_floored_in(HOLE_TO_RIM_WORST), 3)} MIN TO RIM"
)
SCREW_HOLE_CALLOUT_ABOVE = f"{SCREW_COUNT}X"
SCREW_HOLE_CALLOUT_BELOW = "\n".join(
    ("DRILL THRU FLANGE, EQ SP", SCREW_HOLE_RIM_WALL_TEXT)
)
OIL_HOLE_WALL_TEXT = (
    f"WALL {inch_text(_floored_in(min(OIL_HOLE_TO_STEP_FACES_WORST)), 3)} MIN"
)
# RV-10 on the sleeve's sheet, which carries the match-drilled hole's note.
OIL_HOLE_NOSE_WALL_TEXT = (
    f"WALL {inch_text(_floored_in(OIL_HOLE_TO_NOSE_WORST), 3)} MIN TO NOSE"
)
OIL_HOLE_CALLOUT_BELOW = "\n".join(
    (
        f"MATCH-DRILL WITH {SLEEVE_NUMBER}",
        "INTO BORE",
        OIL_HOLE_WALL_TEXT,
    )
)
SET_SCREW_TAP_TEXT = f"{SET_SCREW_THREAD} UNF-2B"
SET_SCREW_TAP_WALL_TEXT = (
    f"WALL {inch_text(_floored_in(min(SET_SCREW_TAP_TO_STEP_FACES_WORST)), 3)} MIN"
)
SET_SCREW_CALLOUT_BELOW = "\n".join(("THRU INTO BORE", SET_SCREW_TAP_WALL_TEXT))

# The set screw's station lives on a hidden reference sketch: one
# construction line on the Top plane along the base step's +X O.D. line
# (the top of the drawing's edge view), from the flange's rear face to the
# radial holes' axis, whose driving dimension is the printed station; the
# oil hole's and the tap's own sketches place their centres from the same
# global.
REFERENCE_SKETCHES = ("SetScrewReference",)

# Marked model dimensions and the places the model authors on them (policy
# drawing-simplicity-policy.md `How the repository implements the
# guidelines`).  Edge view: the turned profile's three diameters, the
# spigot's and flange's lengths from the flange's rear face, the overall,
# the set screw's station on the axis it shares with the oil hole, and the
# oil hole's size (drawing-guidelines.md rule 12 (hole and slot callouts say
# what to do)); face view: the bore, and the screw holes on their bolt
# circle; VIEW A (along +Y, from -Y): the set screw's tap by its drill and
# its own station from the flange's rear face (the tap's sketch dimension,
# driven by the same global as the edge view's: machinist review, farm run
# 20261130T103659311Z, a blocker in three runs of three: the tap's axial
# place stood on no dimension).  The overall prints the disc cluster's
# +/-.001; the spigot's length the title block's row.  The base step's
# length, the overall less the spigot, is not marked (owner ruling
# 2026-11-30, #3902: the step runs to the hub's front face).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "HubProfile": {
        "FlangeDia",
        "FlangeThick",
        "StepDia",
        "HubLength",
        "SpigotDia",
        "SpigotLength",
    },
    "BoreProfile": {"BoreDia"},
    "ScrewHoleProfile": {"BoltCircleDia", "ScrewHoleDia"},
    "OilHoleProfile": {"OilHoleDia"},
    "SetScrewTapProfile": {"SetScrewTapDia", "SetScrewTapStation"},
    "SetScrewReference": {"SetScrewStation"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "HubProfile": {
        "FlangeDia": FLANGE_DIA_PLACES,
        "FlangeThick": FLANGE_THICK_PLACES,
        "StepDia": STEP_DIA_PLACES,
        "HubLength": HUB_LENGTH_PLACES,
        "SpigotDia": SPIGOT_DIA_PLACES,
        "SpigotLength": SPIGOT_LENGTH_PLACES,
    },
    "BoreProfile": {"BoreDia": BORE_PLACES},
    "ScrewHoleProfile": {
        "BoltCircleDia": BOLT_CIRCLE_PLACES,
        "ScrewHoleDia": SCREW_HOLE_PLACES,
    },
    "OilHoleProfile": {"OilHoleDia": OIL_HOLE_PLACES},
    "SetScrewTapProfile": {
        "SetScrewTapDia": SET_SCREW_TAP_PLACES,
        "SetScrewTapStation": SET_SCREW_STATION_PLACES,
    },
    "SetScrewReference": {"SetScrewStation": SET_SCREW_STATION_PLACES},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for names in DRAWING_PRECISION.values()
    for name, places in names.items()
}
if {f: set(n) for f, n in DRAWING_PRECISION.items()} != DRAWING_DIMENSIONS:
    raise AssertionError("every marked MHA-PD-17 dimension needs its printed places")
if not set(REFERENCE_SKETCHES) <= set(DRAWING_DIMENSIONS):
    raise AssertionError("a hidden MHA-PD-17 reference sketch prints nothing")
# Printed in parentheses: the spigot is made to the disc's bore, so its
# size is a reference and the note's clearance the requirement.
REFERENCE_DIMENSIONS: frozenset[str] = frozenset({"SpigotDia"})

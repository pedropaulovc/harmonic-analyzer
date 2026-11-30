"""The disc cluster on the MHA-PD-23 pin: its axial stack and nut fit-up (R9-68).

The cluster (the MHA-PD-10 sleeve with the disc, hub and screws on it) runs on
the pin between the MHA-PD-24 rear bushing, on the MHA-PD-18 arm's front
face, and the loose MHA-PD-30 steel thrust washer, which bears on the
stationary MHA-PD-29 brass pin-spanner nut on the pin's #4-40 tail (owner
ruling 2026-11-30, #3902, design F).  The hub and disc are trapped axially
between the sleeve's step face (rearward: the hub's spigot seats on it and
passes the disc's bore; the hub's flange clamps the disc's front face, the
spigot's length ahead of the step) and the washer (forward); the hub's
MHA-PD-VN-73 radial set screw, its cup on the sleeve's flat, which runs out
at the nose, carries the torque and holds the hub on the step (owner ruling
2026-11-29, #3902, #3896).  The hub ends at its Ø.54 base step and its front
face stands RECESS behind the nose.  The stack keeps the conservative slide
it was sized for: hub and disc slide forward off the step by that recess,
the screw's cup still on the flat, independently of the sleeve, before the
hub meets the washer, so the disc's end float is taken as the sleeve's float
plus the recess.  The thrust path forward is steel nose, steel washer, brass
nut face; the rear is unchanged.

Owner ruling 2026-11-30 (#3902, design F): the nut is unseated.  With the
cluster pushed rearward, the fitter runs it up to a feeler gap of
``FLOAT_RANGE`` (.008-.014) between the washer and its rear face, then locks
it with a second MHA-PD-VN-73 set screw, radial in the nut at mid-thread,
seated in a spot drilled on the tail through the nut's tap (MHA-PD-00).  The
nut sets the float, so the former MHA-PD-VN-68 shims and the MHA-PD-VN-61
ring are retired.  The disc's end float is the set gap plus the recess, so
it never closes under the floor either.  The washer's thickness is in no
stack: the feeler reads the gap past it.  With the shims gone the disc's
station rests on the rear bushing's length, which therefore prints +/-.001
with the other lengths that set the collar and platen airs
(``pd_cluster_stack_band``).  The collar-to-disc and disc-to-platen air are
statistical stacks (``pd_cluster_air``, machining-dfm.md "air stack"
method).

Every chain runs from the arm's REAR face, where the pin's head and the
MHA-PD-19 plate both seat.  F is the MHA-PD-08 knob shaft's 15T front face (the
drive collar's seat), knob rearward:

    F       = bush hub face station + thrust ring + 15T face width
    nut     = arm thickness + rear bushing + sleeve overall + washer + gap
              (the nut's rear face, set with the cluster rearward)
    m_fwd   = F - arm thickness - rear bushing - sleeve overall - gap
              + hub - spigot
              (F to the disc front face, cluster, hub and disc forward)
    recess  = sleeve overall - tooth length - hub
    float   = gap + recess  (the disc's end float)

Pure data: no SolidWorks.  The hub's, the bushing's, the nut's and the pin's
callouts and the paper-drive assembly read this module; nothing it imports
reads any of them.
"""

from __future__ import annotations

import math

import pd_rack_pinion_spec as DISC
import pd_transgear_arm_geometry as ARM
import pd_transgear_knob_bush_geometry as BUSH
import pd_transgear_disc_hub_geometry as HUB_JOINT
import pd_transgear_feed_pinion_spec as SLEEVE
import pd_transgear_knob_shaft_spec as KNOB_SHAFT
import pd_transgear_knob_thrust_ring_spec as KNOB_RING
import pd_transgear_pin_spec as PIN
import pd_transgear_thrust_washer_spec as WASHER
from pd_cluster_stack_band import FIT_LENGTH_BAND_IN

# --- the three cluster lengths -----------------------------------------------------
# The statistical collar air (0.10 MIN, pd_cluster_air), the platen air and
# the hub never proud of the nose hold the hub and both ends of the sleeve's
# run to +/-.001: the hub's overall and, since the shims are gone (owner
# ruling 2026-11-30, #3902), the rear bushing's length, which now sets the
# disc's station.  Each is the exact millimetre value of a .001 in nominal.
LENGTH_BAND = FIT_LENGTH_BAND_IN
LENGTH_PLACES = 3
# Owner ruling 2026-11-30 (#3902, design F, hub re-read): the video's Ø.44
# "body" of the hub is the nut, so the hub ends at its Ø.54 base step: the
# spigot's .144 and the step's .210, .539 to .354.  The MHA-PD-10 nose
# shortens by the same .185 (1.077 to .892), so the recess is kept.
HUB_LENGTH = 8.9916  # .354
# The rear bushing takes the model's former shim stack (two .005 shims,
# .209 to .219), so the model's disc stands where the shimmed model put it:
# the collar air nominal (cluster forward, the model's gap) and the platen
# air nominal (cluster rearward) are unchanged by the cutover.
REAR_BUSHING_LENGTH = 5.5626  # .219

# --- the stack's terms: (label, nominal, band) ------------------------------------
# The MHA-PD-28 bush's hub face, HUB_LENGTH forward of its shoulder on face A
# (#2425), at its printed band; a full press leaves the shoulder at most
# SHOULDER_SEAT_GAP_MAX off face A, its own term (the press acceptance, not a
# printed length).
PH = ("MHA-PD-28 hub face station", BUSH.HUB_LENGTH, BUSH.HUB_LENGTH_BAND)
PS = ("MHA-PD-28 shoulder seat", 0.0, BUSH.SHOULDER_SEAT_GAP_MAX)
TR = ("MHA-PD-15 thrust ring length", KNOB_RING.LENGTH, KNOB_RING.LENGTH_TOL)
FW = ("MHA-PD-08 15T face width", KNOB_SHAFT.FACE_WIDTH, KNOB_SHAFT.FACE_WIDTH_BAND)
AT = ("MHA-PD-18 arm thickness", ARM.THICKNESS, ARM.THICKNESS_BAND)
OL = ("MHA-PD-10 overall length", SLEEVE.OVERALL_LENGTH, SLEEVE.OVERALL_LENGTH_BAND)
TL = ("MHA-PD-10 tooth length", SLEEVE.FACE_WIDTH, SLEEVE.FACE_WIDTH_BAND)
SP = ("MHA-PD-17 spigot length", HUB_JOINT.SPIGOT_LENGTH, HUB_JOINT.SPIGOT_LENGTH_BAND)
LHUB = ("MHA-PD-17 hub length", HUB_LENGTH, LENGTH_BAND)
LRB = ("MHA-PD-24 rear bushing length", REAR_BUSHING_LENGTH, LENGTH_BAND)
# The washer's catalogue thickness: in no air stack (the feeler reads the
# gap past it), only in where the nut's rear face can stand on the tail.
WT = (
    f"{WASHER.NUMBER} washer thickness",
    WASHER.THICKNESS,
    max(WASHER.THICKNESS_MAX - WASHER.THICKNESS, WASHER.THICKNESS - WASHER.THICKNESS_MIN),
)

Term = tuple[str, float, float]


def _nominal(chain: tuple[tuple[Term, int], ...]) -> float:
    return round(sum(sign * term[1] for term, sign in chain), 6)


def _spread(chain: tuple[tuple[Term, int], ...]) -> float:
    return round(sum(term[2] for term, _ in chain), 6)


F_CHAIN = ((PH, 1), (PS, 1), (TR, 1), (FW, 1))
F_FROM_ARM_REAR = _nominal(F_CHAIN)  # 33.2232
F_BAND = _spread(F_CHAIN)

# --- the nut's float setting (owner ruling 2026-11-30, #3902, design F) -----------
# R9-5: the disc runs free, at the worst case.  The floor is authored on the
# inch sheet's grid (.0080, a hair over the former 0.20 mm), so MHA-PD-00
# VIEW E prints the window's limits exactly (Codjiflo, #2148; rule 3).  The
# owner's ruling sets the window, .008-.014, read on a feeler between the
# washer and the nut's rear face with the cluster pushed rearward, so VIEW E
# prints the same plain inch band as before, .008 +.006/0 (rule 4).  The
# setting is a fit-up adjustment (rule 19): the stacks the gap moves charge
# its whole window as one set tolerance about the model's gap.
END_FLOAT_MIN = round(0.0080 * 25.4, 6)  # 0.2032
FLOAT_RANGE = (END_FLOAT_MIN, round(0.0140 * 25.4, 6))  # .008-.014
FLOAT_WINDOW = round(FLOAT_RANGE[1] - FLOAT_RANGE[0], 6)  # .006
FLOAT_WINDOW_LABEL = "MHA-PD-29 nut float setting window"
# The model's gap: the former model's two-shim gap, inside the window.
FLOAT_MODEL = 0.254  # .010

# F to the disc's front face, cluster, hub and disc forward (knob rearward):
# the nut at its set gap off the washer on the nose (cluster rearward), the
# sleeve forward through that gap onto the washer, the hub's front face on
# the washer.  The washer's thickness cancels.  The gap is the model's; its
# window is a term of the air stacks (FLOAT_WINDOW_LABEL).
M_FWD_CHAIN = (
    *F_CHAIN,
    (AT, -1),
    (LRB, -1),
    (OL, -1),
    (LHUB, 1),
    (SP, -1),
)
M_FWD_NOMINAL = round(_nominal(M_FWD_CHAIN) - FLOAT_MODEL, 6)
M_FWD_BAND = _spread(M_FWD_CHAIN)

# The hub's front face behind the sleeve's nose (hub on the step).
RECESS_CHAIN = ((OL, 1), (TL, -1), (LHUB, -1))
RECESS_NOMINAL = _nominal(RECESS_CHAIN)
RECESS_BAND = _spread(RECESS_CHAIN)
RECESS_RANGE = (
    round(RECESS_NOMINAL - RECESS_BAND, 6),
    round(RECESS_NOMINAL + RECESS_BAND, 6),
)
# The disc's end float once the nut is set: the gap plus the recess.
END_FLOAT_RANGE = (
    round(FLOAT_RANGE[0] + RECESS_RANGE[0], 6),
    round(FLOAT_RANGE[1] + RECESS_RANGE[1], 6),
)
END_FLOAT_MODEL = round(FLOAT_MODEL + RECESS_NOMINAL, 6)

# The sleeve's rear face forward of the arm's front face, cluster forward:
# the rear bushing can follow it there (the pinion over the rack, the
# bushing to the rack's back face: build_pd_paper_drive_assembly).  The
# bushing's length, then the set gap.
SLEEVE_REAR_FORWARD_FROM_ARM = (
    round(LRB[1] - LRB[2] + FLOAT_RANGE[0], 6),
    round(LRB[1] + LRB[2] + FLOAT_RANGE[1], 6),
)
# The step, cluster rearward: the sleeve on the rear bushing on the arm's
# front face.  Its sources (from the arm's rear face) are the arm's
# thickness, the bushing's length and the tooth length; the disc-to-platen
# stack reads them (build_pd_paper_drive_assembly).
STEP_TERMS = tuple((label, band) for label, _, band in (AT, LRB, TL))

# Where the nut's rear face can stand, from the pin's head seat (the arm's
# rear face): the sleeve rearward on the bushing, the washer on the nose and
# the set gap, every length at its band.  The tail's full thread must cover
# the nut over this range (pd_transgear_front_nut_spec).
_NUT_REAR_CHAIN = ((AT, 1), (LRB, 1), (OL, 1), (WT, 1))
NUT_REAR_STATION = round(_nominal(_NUT_REAR_CHAIN) + FLOAT_MODEL, 6)
NUT_REAR_STATION_RANGE = (
    round(_nominal(_NUT_REAR_CHAIN) - _spread(_NUT_REAR_CHAIN) + FLOAT_RANGE[0], 6),
    round(_nominal(_NUT_REAR_CHAIN) + _spread(_NUT_REAR_CHAIN) + FLOAT_RANGE[1], 6),
)
# The sleeve's nose, cluster forward at the widest gap, from the head seat:
# the tail's shoulder must stay ahead of it, so the sleeve's bore never runs
# onto the turned tail (pd_transgear_pin_spec reads the station).
NOSE_STATION_FORWARD_MAX = round(
    AT[1] + AT[2] + LRB[1] + LRB[2] + OL[1] + OL[2] + FLOAT_RANGE[1], 6
)

# Machine z of the model's faces: every length nominal, the model's gap,
# the cluster REARWARD (the sleeve on the rear bushing, the washer on the
# nose, the gap open between the washer and the nut; hub and disc on the
# step, the recess open).  Machine -Z is forward.
ARM_REAR_Z = PIN.HEAD_SEAT_MACHINE_Z  # -114.888
ARM_FRONT_Z = ARM.FRONT_FACE_MACHINE_Z  # -124.4
REAR_BUSHING_REAR_Z = ARM_FRONT_Z
SLEEVE_REAR_Z = round(REAR_BUSHING_REAR_Z - REAR_BUSHING_LENGTH, 6)
STEP_Z = round(SLEEVE_REAR_Z - SLEEVE.FACE_WIDTH, 6)  # the spigot's seat
DISC_FRONT_Z = round(SLEEVE_REAR_Z - SLEEVE.DISC_FRONT_STATION, 6)
DISC_REAR_Z = round(DISC_FRONT_Z + DISC.FACE_WIDTH, 6)
NOSE_Z = round(SLEEVE_REAR_Z - SLEEVE.OVERALL_LENGTH, 6)
HUB_FRONT_Z = round(STEP_Z - HUB_LENGTH, 6)
WASHER_REAR_Z = NOSE_Z
WASHER_FRONT_Z = round(NOSE_Z - WASHER.THICKNESS, 6)
NUT_REAR_Z = round(WASHER_FRONT_Z - FLOAT_MODEL, 6)
F_Z = round(ARM_REAR_Z - F_FROM_ARM_REAR, 6)  # the knob train's station
# F to the model disc's front face: the cluster rearward, so m_fwd plus the
# model's end float.
MODEL_M = round(DISC_FRONT_Z - F_Z, 6)

# Running fits on the pin: the sleeve and the rear bushing are reamed with
# the one .1260 reamer and share its size and ANALYSIS band; the pin's shank
# is turned to them (fit audit 2026-11-23).  Neither is a printed limit: the
# clearance is the modelled result of that fit, which the air stacks read.
BORE_DIA = SLEEVE.BORE_DIA
BORE_DIA_BAND = SLEEVE.BORE_DIA_BAND
BORE_DIAMETRAL_CLEARANCE = SLEEVE.BORE_DIAMETRAL_CLEARANCE

for _ok, _what in (
    (
        RECESS_RANGE[0] >= -1e-9,
        f"the hub stands proud of the sleeve's nose at the worst case: {RECESS_RANGE}",
    ),
    (
        FLOAT_RANGE[0] <= FLOAT_MODEL < FLOAT_RANGE[1],
        f"the model's gap {FLOAT_MODEL} is off the window {FLOAT_RANGE}",
    ),
    (
        math.isclose(MODEL_M, M_FWD_NOMINAL + END_FLOAT_MODEL, abs_tol=1e-6),
        f"the model's m {MODEL_M} is not m_fwd plus the model's end float",
    ),
    (
        math.isclose(
            NUT_REAR_Z, ARM_REAR_Z - NUT_REAR_STATION, abs_tol=1e-6
        ),
        f"the model's nut rear face {NUT_REAR_Z} is not the chain's station "
        f"{NUT_REAR_STATION} ahead of the head seat",
    ),
    (
        math.isclose(HUB_FRONT_Z - NOSE_Z, RECESS_NOMINAL, abs_tol=1e-6),
        f"the model's hub front face {HUB_FRONT_Z} is not the nominal recess behind the nose {NOSE_Z}",
    ),
    (
        BORE_DIAMETRAL_CLEARANCE[0] > 0.0,
        f"the pin binds in its running bores: {BORE_DIAMETRAL_CLEARANCE}",
    ),
    (
        # The washer's smallest bore never binds on the largest pin.
        WASHER.ID_MIN >= PIN.DIA_MAX - 1e-9,
        f"the {WASHER.NUMBER} washer's smallest bore {WASHER.ID_MIN} binds on the "
        f"pin's largest shank {PIN.DIA_MAX}",
    ),
    (
        all(
            math.isclose(round(length / 25.4, 3) * 25.4, length, abs_tol=1e-9)
            for length in (HUB_LENGTH, REAR_BUSHING_LENGTH, FLOAT_MODEL, *FLOAT_RANGE)
        ),
        "a cluster length is off its .001 in grid",
    ),
):
    if not _ok:
        raise AssertionError(f"disc cluster stack: {_what}")

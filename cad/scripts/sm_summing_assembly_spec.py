"""Pure fitting contract for sm-summing.SLDASM (MHA-SM-00): inventory, the
assembly setting and the free-rock acceptance.

Builder data only: the builder (``build_sm_summing_assembly``) places
``QUANTITIES`` and authors the counter setting's sketch from these values;
the package drawing (``draw_sm_summing_assembly``) proves the BOM against
``QUANTITIES``, prints the setting as that sketch's own model dimension and
the rock acceptance in its setting table. The ``SM_EXPLODED`` presentation lives in
``sm_summing_explode_spec``. The drawing number, BOM order, the dimensions
the drawing imports, the level tolerance, the BOM descriptions, callouts,
notes, steps and checks the sheets print live in ``sm_summing_assembly_sheet``,
which only the drawing reads, so a wording edit does not rebuild the
assembly. No SolidWorks imports.

Assembly frame: machine coordinates (Y up, output side -Z). The lever rocks
on the hex trunnions' top ridge (the knife edge) at ``KNIFE_POINT``; the two
knife mounts sit at the trunnions' mid-lengths,
``build_sm_summing_assembly.KNIFE_MOUNT_Z_PLUS`` / ``_MINUS`` (front = +Z).
"""

from __future__ import annotations

import math

import settled_spring_seats
import sm_gooseneck_geom
import sm_gooseneck_spring_joint as spring_joint
import sm_summing_lever_interface as lever
import sm_vn_knife_mount_dowel_spec as knife_dowel
from _assembly_contract import assembly_contract
from _printed_tolerance import printed_band_mm
from spring_mount_geom import COUNTER_ANCHOR_XY, KNIFE, KNIFE_CONTACT_Y
from top_frame_plane import TOP_FRAME_UNDERSIDE_Y

ASM_NAME = "sm-summing"

KNIFE_MOUNT = "sm-knife-mount"
HANGER_WASHER = "sm-vn-knife-hanger-washer"
HANGER_BOLT = "sm-vn-knife-hanger-stud"
DOWEL = "sm-vn-knife-mount-dowel"
LEVER = "sm-summing-lever"
BOSS_HOOK = "sm-vn-boss-hook"
COUNTER_SPRING = "sm-vn-counter-spring"
GOOSENECK = "sm-gooseneck"
# MHA-SM-05, bonded into the gooseneck's arm end at this assembly (owner
# rulings 2026-11-08 (Pedro), #2315).
END_PLUG = "sm-gooseneck-end-plug"
SPRING_SCREW = "sm-vn-gooseneck-shoulder-screw"

# Every component family and its count, in the builder's insertion order: the
# builder places, the explode moves and the drawing's BOM proves exactly this.
QUANTITIES = {
    KNIFE_MOUNT: 2,
    HANGER_WASHER: 2,
    HANGER_BOLT: 2,
    DOWEL: 2,
    LEVER: 1,
    BOSS_HOOK: 1,
    COUNTER_SPRING: 1,
    GOOSENECK: 1,
    END_PLUG: 1,
    SPRING_SCREW: 1,
}

# --- Knife-hanger bolt fit-up ---------------------------------------------------
# Each MHA-SM-VN-52 is cut at this assembly to the stack measured at its own
# crossbar hole -- crossbar underside to the top of the MHA-SM-VN-54 washer
# seated on the faced top -- plus this reach into its knife mount's tap. The
# frame's printed grip band and the washer's catalogue thickness spread are
# measured out of the reach; only this cut band reaches the tap. Two
# decimal-inch places, so the sheet prints it as ".35" under the title block's
# .XX ±.01 (.34-.36 in; #2407). This doubles the cut tolerance over the former
# .351 (.XXX ±.005) while staying centered in the physically feasible window
# [.327, .370] between rule 18's 1.5D full-thread floor (.285 + 1 pitch .0417 =
# .3267 in; .30 ±.03 would fall to 1.20D at .270) and the shallowest .370 full
# tap depth.
HANGER_FIT_REACH = 8.89  # .35
HANGER_FIT_REACH_TOL = 0.254  # .01, the title block's two-place band
HANGER_FIT_REACH_PLACES = 2

# --- Assembly settings, as model dimensions -------------------------------------
# One blanked Front-plane construction sketch per setting in the assembly
# (sketch x = machine X, sketch y = machine Y), driven from globals and marked
# for the drawing, which shows it in the one view that dimensions it.
#
# CounterSetting: the MHA-SM-VN-56 axis over the counter spring, measured up the
# spring's own axis from the knife-edge contact level. Sliding the gooseneck's
# bare leg in the frame hub sets it until the lever is level, so it prints as
# a reference nominal.
#
# DowelProudSetting (owner decision 2026-11-19, #3124 item 3): each
# MHA-SM-VN-53 is pressed into its MHA-FR-02 ream, which ends in a drill
# point, until it stands PROUD below the crossbar underside, measured down
# the dowel's own axis from the underside (the knife mount's clamped top
# seat) to its free end.  The press sets it, so it prints toleranced: the
# title block's .XX, the band the dowel spec's stacks charge.
SETTING_FEATURES = ("CounterSetting", "DowelProudSetting")
COUNTER_FEATURE, DOWEL_PROUD_FEATURE = SETTING_FEATURES
COUNTER_DIMENSION = "CounterScrewRise"
DOWEL_PROUD_DIMENSION = "DowelProud"
# The front mount's dowel axis (+X of the knife by its station; the Front
# plane sketch sees both mounts' on one line): from the underside down.
DOWEL_PROUD_TOP_POINT = (KNIFE[0] + knife_dowel.HANGER_OFFSET, TOP_FRAME_UNDERSIDE_Y)
DOWEL_PROUD_END_POINT = (
    DOWEL_PROUD_TOP_POINT[0],
    TOP_FRAME_UNDERSIDE_Y - knife_dowel.PROUD,
)
DOWEL_PROUD_PRECISION = knife_dowel.PROUD_PLACES

KNIFE_POINT = (KNIFE[0], KNIFE_CONTACT_Y)
_COUNTER_SEAT, GOOSENECK_ORIGIN_Y = settled_spring_seats.counter_seat()
COUNTER_SCREW_POINT = (
    COUNTER_ANCHOR_XY[0],
    GOOSENECK_ORIGIN_Y + sm_gooseneck_geom.ARM_Y,
)
COUNTER_SCREW_RISE = COUNTER_SCREW_POINT[1] - KNIFE_POINT[1]
COUNTER_SCREW_OFFSET_X = KNIFE_POINT[0] - COUNTER_SCREW_POINT[0]

# --- Counter-spring arm play ---------------------------------------------------
# Owner ruling 2026-11-08 (Pedro), #2144 item 11.4, supersedes #1951's clamped
# eye: the upper eye rides free on MHA-SM-VN-56's shoulder, so it may slide
# from the end face (the native seat) out toward the knife by up to the
# joint's axial play (sm_gooseneck_spring_joint.EYE_AXIAL_PLAY_MIN/MAX).  The
# spring then swings about its lower eye on the boss hook, and its line of
# pull moves against the knife: COUNTER_ARM is that line's perpendicular
# distance from the knife-edge contact, and COUNTER_ARM_PLAY its change at the
# largest play (positive: the arm grows), with its share of the arm in
# percent.  The spring's stretch, (L**2 + play**2)**0.5 - L, is second order.
COUNTER_EYE_AXIAL_PLAY = (spring_joint.EYE_AXIAL_PLAY_MIN, spring_joint.EYE_AXIAL_PLAY_MAX)


def counter_arm(eye_shift: float) -> float:
    """The counter spring's moment arm about the knife, its upper eye shifted
    ``eye_shift`` along the shoulder (machine +X) from the native seat."""
    lower = _COUNTER_SEAT.pose.lower_eye_xy
    upper = _COUNTER_SEAT.pose.upper_eye_xy
    ux, uy = upper[0] + eye_shift - lower[0], upper[1] - lower[1]
    span = math.hypot(ux, uy)
    dx, dy = KNIFE_POINT[0] - lower[0], KNIFE_POINT[1] - lower[1]
    return abs(dx * uy - dy * ux) / span


COUNTER_ARM = counter_arm(0.0)
COUNTER_ARM_PLAY = counter_arm(COUNTER_EYE_AXIAL_PLAY[1]) - COUNTER_ARM
COUNTER_ARM_PLAY_PCT = 100.0 * COUNTER_ARM_PLAY / COUNTER_ARM

# The boss's outboard top edge, clear of the hook, where the fitter reads the rock.
BOSS_FACE_POINT = (
    COUNTER_ANCHOR_XY[0] - lever.ANCHOR_R,
    KNIFE[1] + lever.ANCHOR_H / 2.0,
)
_BOSS_ARM = (BOSS_FACE_POINT[0] - KNIFE_POINT[0], BOSS_FACE_POINT[1] - KNIFE_POINT[1])
# Floor of the knife edge's free rock each way (2026-10-09 ruling); the
# builder proves the print-worst stack still rocks at least this far.
KNIFE_FREE_ROCK_FLOOR_DEG = 5.0
_FLOOR = math.radians(KNIFE_FREE_ROCK_FLOOR_DEG)


def _boss_face_rise(angle: float) -> float:
    """Vertical travel of the boss face for a rock of ``angle`` about the knife."""
    x, y = _BOSS_ARM
    return x * math.sin(angle) + y * math.cos(angle) - y


# Printed decimal-inch places (the contract's drawing_unit): the rock gauge
# rounds up onto the .001 grid, the counter-screw reference prints .XX. The
# one gauge is read each way from level, so it carries the larger of the two
# directional travels: a fitter who sees it both ways has the floor both ways.
# BOSS_ROCK_TRAVEL is how far the boss face rises when the lever rocks the
# free-rock floor about the knife edge -- the free-rock acceptance in a
# distance a fitter reads at the boss. It is a travel, not a model dimension,
# so it prints in the drawing's setting table (machinist review of farm run
# 20261117T143446475Z-fdea6028: as a DETAIL A dimension its upper end landed
# on no feature).
ROCK_PRECISION = 3
_ROCK_GRID_MM = 25.4 / 10**ROCK_PRECISION
BOSS_ROCK_TRAVEL = round(
    math.ceil(
        max(abs(_boss_face_rise(_FLOOR)), abs(_boss_face_rise(-_FLOOR))) / _ROCK_GRID_MM
    )
    * _ROCK_GRID_MM,
    6,
)
COUNTER_PRECISION = 2
DRAWING_PRECISION = {
    COUNTER_FEATURE: {COUNTER_DIMENSION: COUNTER_PRECISION},
    DOWEL_PROUD_FEATURE: {DOWEL_PROUD_DIMENSION: DOWEL_PROUD_PRECISION},
}
# The proud prints bare at its places, so the title block's band governs it:
# that band is the one the dowel spec charges.
# A literal stem: the build graph narrows the assemblies/* dependency to
# exactly the contracts a closure names.
_UNIT = assembly_contract("sm-summing").drawing_unit
if printed_band_mm(DOWEL_PROUD_PRECISION, unit=_UNIT) != knife_dowel.PROUD_TOL:
    raise AssertionError("the dowel proud's printed band is not the band its stacks charge")

assert 0.0 < COUNTER_SCREW_RISE, COUNTER_SCREW_RISE
assert 0.0 < COUNTER_SCREW_OFFSET_X, COUNTER_SCREW_OFFSET_X
assert 0.0 < BOSS_ROCK_TRAVEL < -_BOSS_ARM[0], BOSS_ROCK_TRAVEL

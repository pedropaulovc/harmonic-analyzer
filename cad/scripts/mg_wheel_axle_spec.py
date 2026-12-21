r"""Pure-data dimensional contract shared by the wheel axle and its drawing.

A plain pin from 3/16 drill rod, bonded in the mg-wheel-bar's 3/16 drilled bore
with the spacer (MHA-MG-11) on its shank against the bar's FRONT face, set
where a dry trial of the wheel stack accepts it (MHA-MG-00, owner ruling
2026-11-24, fit audit part 2, C11); the back end then lands at or inside
the back face (eight-views-6 shows only a point there). The magnifying
wheel runs on the shank; the front end is
a #4-40 thread for the nut and locknut, finished with a domed tip.
``mg_wheel_group`` sizes the lengths against the whole stack.

Part frame: pin axis local +Y, origin on the bar's FRONT face (the
assembly's d = 0); the pin runs y = BACK_Y (back end) .. TIP_Y.
"""

from __future__ import annotations

import math

from _column_clamp_interface import BAR_DEPTH
from _fit_deviations import deviations
import mg_wheel_axle_spacer_spec as _spacer
import mg_wheel_bar_geom as _bar
from _gtol_cylinder import CylinderFace
from _external_thread_limits import THREAD_MAJOR_MIN_2A_MM
from _hole_spec import THREAD_MAJOR_MM
import mg_magnifying_wheel_geom as _wheel
import mg_vn_wheel_axle_back_washer_spec as _back
import mg_vn_wheel_axle_front_washer_spec as _front
import mg_vn_wheel_axle_nut_spec as _nut
from mg_wheel_endshake import ENDSHAKE_MIN
from _printed_tolerance import printed_deviations
from _surface_finish import MACHINED_UM, SurfaceFinishControl

MM_PER_IN = 25.4
# #290: the axle's sheet prints decimal inch.
UNIT = "in"

# 3/16 drill rod as supplied: its Ø prints as the stock's REF fraction; the
# supplier's +/-.0002 governs it and sizes the fits (mg_wheel_group).
PIN_DIA = 4.7625  # 3/16
PIN_DIA_TOL = 0.00508  # .0002
PIN_DIA_FRACTION_DENOMINATOR = 16
# The shank reads from the step (the press gauge's face, the drawing's
# dimension origin) to the back end, and only places that end: nothing stands
# behind the bar's back face within 10 mm of the axle (the nearest part, the
# pen-hanger screw head, sits 56 mm along the bar). It grows with the spacer
# (MHA-MG-11) exactly as the step's station does, so the back end stays put; like the
# spacer it follows the pen line, so it keeps its millimetre nominal and
# prints rounded at .XX (the back end's window below reads its printed
# limits).
SHANK_LEN = round(28.4 + _spacer.LENGTH, 6)
SHANK_LEN_PLACES = 2
THREAD = "#4-40"
THREAD_CALLOUT = "#4-40 UNC"
THREAD_MAJOR = THREAD_MAJOR_MM[THREAD]  # 2.845, modelled at the basic major
THREAD_PITCH = MM_PER_IN / 40.0  # 0.635
# Incomplete threads (drawing-guidelines.md rule 18 (thread engagement) counts full thread only): a
# die leaves 1.5 pitches of run-out where it stops; the dome cuts the last
# pitch short (the tip-chamfer allowance the filing stud takes).
DIE_RUNOUT = 1.5 * THREAD_PITCH  # 0.9525
TIP_INCOMPLETE = THREAD_PITCH  # 0.635
# ASME B1.1 basic minor (D1 = D - 1.082532 P) and a conservative die root: a
# full basic half-depth under the #4-40 UNC-2A minimum pitch diameter
# (0.0925 in; mg_rod_clamp_joint, the vertical rod's #4-40 relief).
THREAD_BASIC_MINOR = THREAD_MAJOR - 1.082532 * THREAD_PITCH  # 2.158
THREAD_ROOT_2A_MIN = (0.0925 - 0.649519 / 40.0) * MM_PER_IN  # 1.937
# Thread relief at the shank step (drawing-guidelines.md rule 16: a thread
# that runs to a shoulder gets a relief of at least one pitch; the 2026-10-24
# ENFORCE review's blocker). The die's lead runs out in the groove, so full
# thread reaches the groove's far edge. Like the vertical rod's (MHA-MG-04),
# the groove mates with nothing: its root radius prints as a single MAX limit
# (swTolMAX prints the model value, so the model IS the limit), both internal
# corners the grooving tool's nose, R.008 MAX (the title block's R.040 would
# not fit the groove). Its Ø prints plain on the title block's .XXX +/-.005
# (#2399: the old "Ø.073 MAX" let the neck be cut to any size): the nominal
# .071 is the largest on the .001 grid whose upper limit, .076, stays under
# the die's root (.0763), so the floor is .066 (rule 4: no mate, no tighter
# band). MHA-MG-00 presses the pin on its step, never through the neck
# (mg_magnifier_assembly_sheet.PRESS_SLEEVE); the registry's process cuts
# the groove after the die, but the floor does not rest on that order.
# Its width prints as
# a LIMIT pair: the model .043 >= the die's 1.5-pitch lead (.0375) is the
# MAX, held under the first nut's worst-case station off the step
# (mg_wheel_group NUT_RUNOUT_MARGIN; a narrower groove only moves the run-out
# back to the die's lead), and rule 16's one pitch (.025) the MIN, rounded up
# to .028 (codjiflo #1996: a MAX alone accepted a groove under one pitch).
# The title block's .XXX +/-.005 would put the nut on the run-out.
RELIEF_DIA = 1.8034  # .071
RELIEF_WIDTH = 1.0922  # .043
RELIEF_WIDTH_MIN = 0.7112  # .028
RELIEF_ROOT_R = 0.2032  # .008
RELIEF_PLACES = 3
TOL_TYPE_LIMIT = 3  # swTolType_e.swTolLIMIT
TOL_TYPE_MAX = 6  # swTolType_e.swTolMAX
# The neck's printed limits, the title block's band about its nominal.
RELIEF_DIA_LIMITS = tuple(
    RELIEF_DIA + deviation
    for deviation in printed_deviations(RELIEF_DIA, RELIEF_PLACES, unit=UNIT)
)
# Full thread starts this far past the step at the latest.
FULL_THREAD_FROM_STEP_MAX = max(RELIEF_WIDTH, DIE_RUNOUT)  # .043
if not RELIEF_DIA_LIMITS[1] <= THREAD_ROOT_2A_MIN < THREAD_BASIC_MINOR:
    raise AssertionError("wheel-axle relief Ø leaves thread at the 2A root")
if not THREAD_PITCH <= DIE_RUNOUT <= RELIEF_WIDTH:
    raise AssertionError("wheel-axle relief does not take the die's lead")
if not THREAD_PITCH <= RELIEF_WIDTH_MIN < RELIEF_WIDTH:
    raise AssertionError("wheel-axle relief MIN is under one pitch")
if 2.0 * RELIEF_ROOT_R >= RELIEF_WIDTH_MIN:
    raise AssertionError("wheel-axle relief roots meet across the groove")
# Step to thread end (the dome's tangent): the model's thread, .324, the
# user's option (c) of 2026-10-12 restated in inches (the shortest length
# whose FULL thread still clears the locknut's outer face, at most .114 of
# thread past the locknut, the ruled 2.9 floored to the inch grid;
# mg_wheel_group). The tangent is an edge nobody can measure, so it prints
# REF (owner ruling 2026-12-01 (Pedro), traveler campaign Q7 option a).
THREAD_LEN = 8.2296  # .324
THREAD_LEN_PLACES = 3
THREAD_PAST_LOCKNUT_LIMIT = 2.8956  # .114


def dome_cap(radius: float, major: float) -> float:
    """The dome's height over the thread end: a sphere of ``radius`` cut by
    the turned blank of diameter ``major``."""
    return radius - math.sqrt(radius**2 - (major / 2.0) ** 2)


# The spherical tip through the thread-major edge: R 5/64, printed as the LIMIT
# pair R.0625-.0938, the owned Haas 09-0241 gauge's 1/16 and 3/32 leaves
# (delegated ruling 2026-12-21, R52 option B after the owner's 2026-12-20 ask
# to fit the Haas gauge, #4171/#2144: no .XX band can be read end to end on
# 1/64 leaves); the height follows from it.
DOME_R = 1.984375  # 5/64
DOME_R_PLACES = 4
DOME_R_LIMITS = (1.5875, 2.38252)  # .0625 .. .0938
DOME_H = dome_cap(DOME_R, THREAD_MAJOR)  # .0237
PIN_LEN = SHANK_LEN + THREAD_LEN + DOME_H  # a reference: the dome sets it
# Step to the dome's APEX, the printed thread length (owner ruling
# 2026-12-01, Q7 option a: "derive the value from the model"). The step is
# the gauged face the nut stack hangs off, so the thread reads from it
# (drawing-guidelines.md rule 10 (dimension from a real feature)'s functional
# datum) and the shank's band stays out of the thread's stack; the apex is
# the end a caliper depth rod finds. Its band follows the trial's flush
# start below.
APEX_LEN = THREAD_LEN + DOME_H  # .3477, prints .348
APEX_LEN_PLACES = 3

# The thread end follows the apex less the dome's cap, over the dome R's
# printed limits and the turned blank (the #4-40 UNC-2A major, ASME B1.1
# .1061 MIN; the basic major the model turns, never under the class's
# largest): deepest at R.0625 on the basic major, shallowest at R.0938 on the
# 2A minimum. mg_wheel_group sizes the stack at these limits.
DOME_H_LIMITS = (
    dome_cap(DOME_R_LIMITS[1], THREAD_MAJOR_MIN_2A_MM[THREAD]),
    dome_cap(DOME_R_LIMITS[0], THREAD_MAJOR),
)  # .0164 .. .0348
if not DOME_H_LIMITS[0] < DOME_H < DOME_H_LIMITS[1]:
    raise AssertionError("wheel-axle dome cap limits do not hold the model's cap")

# The step station past the spacer's outer face: the model's nominal
# setting, .768, the rev-10 19.5 the washer, hub and nut stack need, snapped
# to the .001-in grid; the step stands the spacer's model length further out
# (38.1038, the rev-10 1.500 station plus .00015). Owner ruling 2026-11-21
# ("fit at assembly") took the spacer's length out of the nut stack; owner
# ruling 2026-11-24, fit audit part 2, C11 then set the axle to the trial
# stack, so MHA-MG-00 prints this station REF and no step reads it. The
# +/-.002 band stays the model's band for the corner proofs below and in
# mg_wheel_group.
PRESS_GAUGE_PLACES = 3
PRESS_GAUGE = round(round(19.5 / MM_PER_IN, PRESS_GAUGE_PLACES) * MM_PER_IN, 6)
PRESS_GAUGE_TOL = 0.0508  # .002
PRESS_GAUGE_LIMITS = (PRESS_GAUGE - PRESS_GAUGE_TOL, PRESS_GAUGE + PRESS_GAUGE_TOL)
STEP_STATION = round(_spacer.LENGTH + PRESS_GAUGE, 6)

# Where the back end lands on the bar's back face at the model setting: the
# step stands the spacer plus the station off the bar's front face, the
# shank runs back from it, and the bar's printed depth is from the front
# face. At every corner it stands sunk in the bore, never proud; at
# assembly the dry trial starts flush and only slides the axle out (C11).
_SHANK = printed_deviations(SHANK_LEN, SHANK_LEN_PLACES, unit=UNIT)
_DEPTH = printed_deviations(
    BAR_DEPTH, _bar.BAR_DEPTH_PLACES, deviations(_bar.BAR_DEPTH_BAND), unit=_bar.UNIT
)
_STEP_STATION = (
    _spacer.LENGTH_LIMITS[0] + PRESS_GAUGE_LIMITS[0],
    _spacer.LENGTH_LIMITS[1] + PRESS_GAUGE_LIMITS[1],
)
BACK_END_SUNK_MIN = (BAR_DEPTH + _DEPTH[0]) - (
    (SHANK_LEN + _SHANK[1]) - _STEP_STATION[0]
)  # .002
BACK_END_SUNK_MAX = (BAR_DEPTH + _DEPTH[1]) - (
    (SHANK_LEN + _SHANK[0]) - _STEP_STATION[1]
)  # .046
if BACK_END_SUNK_MIN < 0.0:
    raise AssertionError("wheel-axle back end stands proud of the bar")

# The trial's flush start (owner ruling 2026-11-24, fit audit part 2, C11):
# the axle goes in dry with its plain end flush on the plate, so the step
# stands the shank less the bar's depth off the bar's front face, and the
# stack hangs the locknut's outer face off the hub's front face at the go
# leaf's endshake. mg_wheel_group checks the trial at these corners.
FLUSH_STEP = (
    (SHANK_LEN + _SHANK[0]) - (BAR_DEPTH + _DEPTH[1]),
    (SHANK_LEN + _SHANK[1]) - (BAR_DEPTH + _DEPTH[0]),
)  # 1.461 .. 1.491
HUB_FRONT = (
    _spacer.LENGTH_LIMITS[0] + _back.THICKNESS_MIN + _wheel.HUB_LEN_LIMITS[0],
    _spacer.LENGTH_LIMITS[1] + _back.THICKNESS_MAX + _wheel.HUB_LEN_LIMITS[1],
)  # 1.523 .. 1.557
FLUSH_INSIDE_MIN = HUB_FRONT[0] - FLUSH_STEP[1]  # .032, the step inside the hub
# The locknut's outer face nearest the step: the go leaf, the thinnest
# washer and nuts.
FLUSH_LOCKNUT_FACE_MIN = (
    FLUSH_INSIDE_MIN + ENDSHAKE_MIN + _front.THICKNESS_MIN + 2.0 * _nut.THICKNESS_MIN
)  # .226
# The apex's printed band: -.010, the user's option (c) of 2026-10-12, and
# the upper limit derived from the honest worst case (owner ruling
# 2026-12-01 (Pedro), traveler campaign Q7c option 2: "Tighten the apex's
# upper limit so THREAD_PAST_LOCKNUT_MAX closes at DETAIL B's printed .114
# in the honest worst case (R.08 on the Ø.1061 blank)"; R.0938 since R52):
# whose shallowest cap leaves at most .114 of thread past the locknut at the
# flush start, floored to the printed .001. The trial can only slide the
# axle out, so a longer thread end has no remedy.
_APEX_MAX = THREAD_PAST_LOCKNUT_LIMIT + FLUSH_LOCKNUT_FACE_MIN + DOME_H_LIMITS[0]
_APEX_UPPER_IN = (
    math.floor((_APEX_MAX - APEX_LEN) / MM_PER_IN / 0.001 + 1e-9) * 0.001
)  # .008
APEX_LEN_BAND = (round(_APEX_UPPER_IN * MM_PER_IN, 6), -0.254)  # +.008/-.010
THREAD_END_LIMITS = (
    APEX_LEN + APEX_LEN_BAND[1] - DOME_H_LIMITS[1],
    APEX_LEN + APEX_LEN_BAND[0] - DOME_H_LIMITS[0],
)  # .3029 .. .3392

STEP_Y = STEP_STATION
BACK_Y = STEP_Y - SHANK_LEN  # -8.91: 0.59 inside the 9.5 bar's back face
THREAD_END_Y = STEP_Y + THREAD_LEN
TIP_Y = THREAD_END_Y + DOME_H
# Full thread runs from the relief's far edge to one pitch short of the dome.
FULL_THREAD_START_Y = STEP_Y + RELIEF_WIDTH
FULL_THREAD_END_Y = THREAD_END_Y - TIP_INCOMPLETE

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "PinProfile": {
        "PinDia",
        "ShankLength",
        "ThreadLength",
        "ThreadTangentLength",
        "PinLength",
        "DomeR",
        "ReliefWidth",
        "ReliefDia",
    },
    "ReliefRoots": {"ReliefRootR"},
}
DRAWING_BANDS: dict[tuple[str, str], tuple[float, float]] = {
    ("PinProfile", "ThreadLength"): APEX_LEN_BAND,
}
# The relief's root radius prints as a single MAX limit (model value =
# limit); its width as a LIMIT pair, (MIN, MAX) mm, the model at the MAX; its
# Ø on the title block. The dome R prints DOME_R_LIMITS about its 5/64 model
# (_limit_tolerance.set_limits).
SINGLE_LIMITS: dict[tuple[str, str], tuple[float, int]] = {
    ("ReliefRoots", "ReliefRootR"): (RELIEF_ROOT_R, TOL_TYPE_MAX),
}
LIMIT_PAIRS: dict[tuple[str, str], tuple[float, float]] = {
    ("PinProfile", "ReliefWidth"): (RELIEF_WIDTH_MIN, RELIEF_WIDTH),
}
# Inch places; the overall reference .XX and the dome R's .XXXX limits. The
# sheet dresses the stock Ø as its exact fraction
# (draw_mg_wheel_axle._pin_stock_reference).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "PinProfile": {
        "PinDia": 2,
        "ShankLength": SHANK_LEN_PLACES,
        "ThreadLength": APEX_LEN_PLACES,
        "ThreadTangentLength": THREAD_LEN_PLACES,
        "PinLength": 2,
        "DomeR": DOME_R_PLACES,
        "ReliefWidth": RELIEF_PLACES,
        "ReliefDia": RELIEF_PLACES,
    },
    "ReliefRoots": {"ReliefRootR": RELIEF_PLACES},
}


def _prints_as_authored(value_mm: float, places: int) -> bool:
    """``value_mm`` is exactly its inch value at ``places``."""
    inches = value_mm / MM_PER_IN
    return math.isclose(round(inches, places), inches, rel_tol=0.0, abs_tol=1e-9)


for (_feature, _name), (_limit, _type) in SINGLE_LIMITS.items():
    if not _prints_as_authored(_limit, DRAWING_PRECISION[_feature][_name]):
        raise AssertionError(f"wheel-axle {_name} MAX does not print as its model")
for (_feature, _name), (_low, _high) in LIMIT_PAIRS.items():
    _places = DRAWING_PRECISION[_feature][_name]
    if not (_prints_as_authored(_low, _places) and _prints_as_authored(_high, _places)):
        raise AssertionError(f"wheel-axle {_name} limits do not print as authored")
# The overall is the shank, the thread and the dome summed (driven), and the
# step to the dome's tangent an edge nobody measures (Q7): references.
REFERENCE_DIMENSIONS = frozenset({"PinLength", "ThreadTangentLength"})

# drawing-guidelines.md rule 7 (notes: few, flagged, never a method): no general notes. The setting
# and the bond are MHA-MG-00's steps and DETAIL A
# (mg_magnifier_assembly_spec); every requirement here rides its own callout
# (mg_wheel_axle_callouts), and the back end's window rides the bar's depth
# callout.
# drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates): the magnifying wheel runs on the shank, a shaft-in-bushing journal,
# so the one Ø3/16 face carries the machined grade (its bonded length in the
# bar is the same face).
SURFACE_FINISHES: tuple[SurfaceFinishControl, ...] = (
    SurfaceFinishControl(
        "mg_axle_journal", MACHINED_UM, CylinderFace(PIN_DIA), display_unit=UNIT
    ),
)

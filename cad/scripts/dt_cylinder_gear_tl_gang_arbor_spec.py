r"""Pure-data contract for the gang arbor (MHA-DT-12-TL-04).

Shop tooling, not a machine part (cad/docs/subsystem-identities.md; issue
#3891). The twenty cylinder gears (MHA-DT-12, a matched set) are reamed
.3760 and faced to their running-sum thickness BEFORE their teeth are cut;
then ten blanks at a time slide onto this arbor's seat, back faces toward the
integral shoulder, and are clamped there by the keyed arbor kit's largest
backing collar (MHA-DT-03-TL-04, member C175) and its 1/4-28 hex nut
(MHA-DT-03-TL-VN-50). The teeth of all ten are then cut one space per pass,
and the alignment notch is sawn through space 1 of all ten, in one hold: two
loads make the set. Owner ruling 2026-12-02 (Q24 b): the teeth are cut as
two gangs of ten on a shop-made gang arbor; the keyed arbor (MHA-DT-03-TL-03)
stays with the keyed cone gears.

No clock: the cam is turned after the teeth on the cam fixture
(MHA-DT-12-TL-01), clocked from each gear's own notched space and bore, so
the arbor carries the blanks round on their bores and nothing more.

One hold, as the keyed arbor's: the BS-0's 3-jaw grips the Ø.61 grip, turned
with the seat in one chucking, and the dividing head's tailstock centre
carries the thread end's 60° centre once the nut is tight. The shoulder (the
first blank's back face) stands at least CHUCK_STANDOFF_MIN from the jaw
faces: the notch saw's radius, the largest cutter the hold sees, plus its run
past that face and air (the keyed arbor's rule).

Frame (the SolidWorks model, the keyed arbor's): the axis is model +Z; z = 0
is the grip's end face, the shoulder stands at SHOULDER_Z. Every length is a
station from the grip's end face (rule 10's one datum) and the overall length
ties the thread's end to it; a length between two blank-side stations then
holds twice the .XX band.

The kit's shared numbers (collar, nut, thread, pilot, tail centre, cutter
reach, air and backing rules) are the keyed arbor's
(``dt_cone_gear_tl_keyed_arbor_spec``), imported, since this arbor carries
that kit's collar and nut. Every number below is derived and asserted here.
"""

from __future__ import annotations

import math
import textwrap

import _config
import dt_cone_gear_tl_keyed_arbor_spec as kit
import dt_cylinder_gear_spec as gear
from _package_units import drawing_unit
from _printed_tolerance import inside_corner_radius_mm, printed_band_mm
from _turned_corner_volume import ring_fillet_volume_mm3

PART_NAME = "dt-cylinder-gear-tl-gang-arbor"
_ROW = _config.parts("dt-cylinder-gear-tl-gang-arbor")
if PART_NAME != "dt-cylinder-gear-tl-gang-arbor":
    raise AssertionError("PART_NAME and the registry row it reads disagree")
PART_NUMBER = str(_ROW["number"])
UNIT = drawing_unit("parts/dt-cylinder-gear-tl-gang-arbor", _ROW)
INCH = gear.MM_PER_IN
if UNIT != "in":
    raise AssertionError("the gang arbor prints in inch")
GEAR_NUMBER = str(_config.parts("dt-cylinder-gear")["number"])
COLLAR_NUMBER = str(_config.parts("dt-cone-gear-tl-arbor-collar")["number"])
NUT_NUMBER = str(_config.parts("dt-cone-gear-tl-vn-arbor-nut")["number"])
_XX = printed_band_mm(2, unit=UNIT)
_XXX = printed_band_mm(3, unit=UNIT)


def inch_grid_mm(value_mm: float, places: int, rounding=round) -> float:
    """``value_mm`` on the printed inch grid (rule 3)."""
    return kit.inch_grid_mm(value_mm, places, rounding)


def inch_text(value_mm: float, places: int) -> str:
    return kit.inch_text(value_mm, places)


# --- The blanks it carries ---------------------------------------------------------
# Every cylinder gear at its printed limits: the bore what the .3760 reamer is
# expected to cut (the gear spec's analysis band; its sheet prints the reamer
# and no band), the thickness the stacking .3000 +/-.0010, the root the
# smallest of the stock form's envelope.
SET_SIZE = int(_config.parts("dt-cylinder-gear")["quantity"])
GANG = 10
LOADS = SET_SIZE // GANG
if LOADS * GANG != SET_SIZE or LOADS != 2:
    raise AssertionError("the set of twenty is no longer two gangs of ten")
BORE_MIN_MM = gear.BORE_DIA + min(gear.BORE_DIA_BAND)
BORE_MAX_MM = gear.BORE_DIA + max(gear.BORE_DIA_BAND)
THICKNESS_MIN_MM = gear.OVERALL_THICKNESS + min(gear.OVERALL_THICKNESS_BAND)
THICKNESS_MAX_MM = gear.OVERALL_THICKNESS + max(gear.OVERALL_THICKNESS_BAND)
FACE_WIDTH_MAX_MM = gear.FACE_WIDTH + gear.FACE_WIDTH_TOLERANCE_MM
ROOT_MIN_MM = gear.ROOT_ENVELOPE_DIA_MM[0]
TIP_MAX_MM = gear.OUTSIDE_DIA + max(gear.OUTSIDE_DIA_BAND)
# The gang at its printed limits, back face on the shoulder to the last
# blank's cam face (the collar's seat).
STACK_MIN_MM = GANG * THICKNESS_MIN_MM
STACK_MAX_MM = GANG * THICKNESS_MAX_MM

# --- Seat: a matched sliding fit whose play keeps a share of the tooth TIR -------
# The gear sheet prints TOOTH RUNOUT TO BORE .002 TIR MAX
# (cone_drum_oblique_mesh tooth_cutting_runout_tir_mm, which cone_set_stack
# books on every cone and the drum). A blank with diametral play c on the
# seat can sit c/2 off the arbor's axis, so its teeth, cut true to the arbor,
# run c TIR about its own bore. The play takes at most the keyed arbor's
# share of the allowance; the rest is the seat indicated true in the 3-jaw.
# The seat prints at the title block's three places, line to line with the
# smallest bore, and its flag note states the fit (rule 4, form 2): sliding,
# matched to the set's bores, .000-.001 clearance in each, the clean inch
# form under the share (the reamer's .0005 spread leaves a .0005 window).
TOOTH_RUNOUT_TIR_MM = float(
    _config.fit("cone_drum_oblique_mesh", "tooth_cutting_runout_tir_mm")
)
PLAY_SHARE = kit.PLAY_SHARE
SEAT_PLACES = 3
SEAT_DIA = BORE_MIN_MM
SEAT_CLEARANCE_MM = (0.0, 0.001 * INCH)
if SEAT_CLEARANCE_MM[1] > PLAY_SHARE * TOOTH_RUNOUT_TIR_MM + 1e-9:
    raise AssertionError("the seat's play takes more than its share of the tooth TIR")
# The smallest seat the fit admits: the largest bore less the clearance.
SEAT_DIA_MIN = BORE_MAX_MM - SEAT_CLEARANCE_MM[1]
if SEAT_DIA_MIN > SEAT_DIA + 1e-9:
    raise AssertionError("no one seat fits every bore of the set inside the share")
SEAT_PLAY_TIR_MM = SEAT_CLEARANCE_MM[1]
SEAT_RUNOUT_ALLOWANCE_MM = TOOTH_RUNOUT_TIR_MM - SEAT_PLAY_TIR_MM
# The mount: the seat (and the gang's turned OD on it) indicated true in the
# BS-0's 3-jaw to the kit's reading (MHA-DT-03-TL-05's fitting steps).
MOUNT_RUNOUT_READING_MM = 0.0005 * INCH
if MOUNT_RUNOUT_READING_MM > SEAT_RUNOUT_ALLOWANCE_MM + 1e-9:
    raise AssertionError("the mount reading leaves the seat's runout allowance")

# --- Sections, inch (rule 3 grid) ------------------------------------------------
_PAIR = 2.0 * _XX
# Two cutters run past the first blank's back face, each centre CUTTER_OVERRUN
# past it so the space (and the notch) runs full depth across that face: the
# 48 DP #2 (kit.CUTTER_RADIUS_48DP) and the alignment notch's screw-slotting
# saw (cad/config/shop-equipment/tools-cutting.toml tools.cylinder-notch-saw,
# TTC 10-215-014, 2-3/4 x .014 x 1 in hole), the larger. The jaw faces stand
# one radius, the overrun and JAW_AIR from the shoulder.
CUTTER_RADIUS_48DP = kit.CUTTER_RADIUS_48DP
NOTCH_SAW_RADIUS = 2.75 / 2.0 * INCH
NOTCH_SAW_WIDTH = 0.014 * INCH
if NOTCH_SAW_WIDTH > gear.NOTCH_WIDTH + 1e-9:
    raise AssertionError("the notch saw is wider than the gear's .016 MAX kerf")
CUTTER_OVERRUN = kit.CUTTER_OVERRUN
JAW_AIR = kit.JAW_AIR
CHUCK_STANDOFF_MIN = (
    max(CUTTER_RADIUS_48DP, NOTCH_SAW_RADIUS) + CUTTER_OVERRUN + JAW_AIR
)
CHUCK_STANDOFF_SET = math.ceil(CHUCK_STANDOFF_MIN / INCH * 100.0 - 1e-9) / 100.0 * INCH
# Grip: the keyed arbor's Ø.61 from the 5/8 cold-finished bar, turned with
# the seat in one chucking. It runs to the shoulder: no neck, since the
# blanks' root stands far over it. The jaws hold at least CHUCK_GRIP_MIN of
# it, .10 less than the keyed arbor's .75, so the whole arbor stays inside
# the shop's 6 in calipers (its overall is read end to end) with the thread
# long enough for its designation on the sheet.
GRIP_DIA = kit.GRIP_DIA
CHUCK_GRIP_MIN = 0.65 * INCH
CALIPER_RANGE = 6.0 * INCH
STOCK_DIA = kit.STOCK_DIA
STANDOFF = 1.50 * INCH
SHOULDER_Z = CHUCK_GRIP_MIN + STANDOFF
if SHOULDER_Z - _XX - CHUCK_STANDOFF_SET < CHUCK_GRIP_MIN - 1e-9:
    raise AssertionError("the jaws hold too little grip with the shoulder clear")
GRIP_LENGTH = SHOULDER_Z
# The seat stops short of the thinnest gang's far face, so the collar always
# bears on the tenth blank, never on the seat's end (rule 19: held by the
# loose bands). Its step down to the pilot keeps the title block's inside
# corner (R.040 MAX): the seat ends short of that face by more than the
# radius, so the root's whole run along the pilot stays under the blank,
# whatever corner the tool leaves; no corner limit is printed.
SEAT_LENGTH = 2.92 * INCH
INSIDE_CORNER_R_MAX = inside_corner_radius_mm(unit=UNIT)
SEAT_END_COLLAR_AIR_MIN = STACK_MIN_MM - (SEAT_LENGTH + _PAIR) - INSIDE_CORNER_R_MAX
if SEAT_END_COLLAR_AIR_MIN < 0.001 * INCH:
    raise AssertionError(
        "the collar can meet the seat-end root: it bears on the arbor, not the gang"
    )
# Shoulder relief groove (the keyed arbor's, owner audit 2026-11-29,
# inside-corner seats): every blank's bore mouth has only the title block's
# break, so any root left in the corner would lift the first blank off the
# shoulder; the corner is undercut instead, both groove corners the
# sharp-nose tool's R.004 MAX.
SHOULDER_GROOVE_DIA = kit.SHOULDER_GROOVE_DIA
SHOULDER_GROOVE_WIDTH = kit.SHOULDER_GROOVE_WIDTH
SHOULDER_GROOVE_R = kit.SHOULDER_GROOVE_R
SHOULDER_GROOVE_BORE_AIR_MIN = SEAT_DIA_MIN / 2.0 - (
    (SHOULDER_GROOVE_DIA + _XX) / 2.0 + SHOULDER_GROOVE_R
)
if SHOULDER_GROOVE_BORE_AIR_MIN < 0.001 * INCH:
    raise AssertionError("a shoulder-groove corner stands under a blank's bore edge")
if SHOULDER_GROOVE_WIDTH - _XX - 2.0 * SHOULDER_GROOVE_R < 0.001 * INCH:
    raise AssertionError("the shoulder groove has no floor between its two corners")
CORNER_R_TOL_TYPE = kit.CORNER_R_TOL_TYPE
CORNER_R_SUFFIX = kit.CORNER_R_SUFFIX
# The last blank still rides the seat over most of its bore.
LAST_BLANK_ENGAGEMENT_MIN = (SEAT_LENGTH - _PAIR) - (GANG - 1) * THICKNESS_MAX_MM
if LAST_BLANK_ENGAGEMENT_MIN < THICKNESS_MIN_MM / 2.0:
    raise AssertionError("the tenth blank rides the seat over less than half its bore")
# Pilot, relief and thread: the keyed arbor's, so the kit's collar and nut
# fit as they do there.
PILOT_DIA = kit.PILOT_DIA
PILOT_END = 3.14 * INCH
THREAD = kit.THREAD
THREAD_SERIES = kit.THREAD_SERIES
THREAD_PITCH = kit.THREAD_PITCH
THREAD_MAJOR = kit.THREAD_MAJOR
THREAD_ROOT_MIN = kit.THREAD_ROOT_MIN
RELIEF_DIA = kit.RELIEF_DIA
RELIEF_END = 3.21 * INCH
# Longer than the nut needs: the .59 thread spans 30 mm of sheet at 2:1, so
# its designation clears the relief's dimension line.
ARBOR_END = 3.80 * INCH
if not PILOT_DIA + _XXX < BORE_MIN_MM:
    raise AssertionError("a blank does not pass over the largest pilot")
if RELIEF_DIA + _XX >= THREAD_ROOT_MIN:
    raise AssertionError("the relief does not clear the thread root")
RELIEF_WIDTH_MIN = (RELIEF_END - _XX) - (PILOT_END + _XX)
if RELIEF_WIDTH_MIN < THREAD_PITCH:
    raise AssertionError("the thread relief is under one pitch (rule 16)")
OVERALL_LENGTH = SHOULDER_Z + ARBOR_END
if OVERALL_LENGTH + _XX > CALIPER_RANGE + 1e-9:
    raise AssertionError("the overall no longer reads in the 6 in calipers")
if GRIP_DIA + _XX > STOCK_DIA - 0.002 * INCH:
    raise AssertionError("the grip's Ø.61 does not clean up 5/8 stock")
if (SHOULDER_GROOVE_DIA - _XX) - (RELIEF_DIA + _XX) < 0.001 * INCH:
    raise AssertionError("the shoulder groove is the arbor's least section")

# --- Tail centre -------------------------------------------------------------------
# The keyed arbor's: Ø.070 60° in the 1/4-28 end, its wall to the thread root
# over rule 17's floor (asserted there).
CENTRE_INCLUDED_ANGLE_DEG = kit.CENTRE_INCLUDED_ANGLE_DEG
CENTRE_HALF_ANGLE_DEG = kit.CENTRE_HALF_ANGLE_DEG
TAIL_CENTRE_DIA = kit.TAIL_CENTRE_DIA
TAIL_CENTRE_WALL_MIN = kit.TAIL_CENTRE_WALL_MIN
TAIL_CENTRE_WALL_TEXT = kit.TAIL_CENTRE_WALL_TEXT
centre_depth_mm = kit.centre_depth_mm

# --- Backing and air under the root --------------------------------------------------
# The cutter runs out past every rim face at the root, so everything beside
# a rim stands under the root by AIR_MIN at the printed limits: the shoulder
# (the grip's Ø.61), the C175 collar (its .XX band and float on the pilot)
# and the nut's corners. Between rims the blanks' own bosses back them.
AIR_MIN = kit.AIR_MIN
COLLAR_INDEX = len(kit.COLLAR_DIAS) - 1
COLLAR_DIA = kit.COLLAR_DIAS[COLLAR_INDEX]
COLLAR_MEMBER = f"C{round(COLLAR_DIA / INCH * 100):03d}"
COLLAR_LENGTH = kit.COLLAR_LENGTH
COLLAR_BORE = kit.COLLAR_BORE
COLLAR_REACH = kit.collar_reach_mm(COLLAR_INDEX)
SHOULDER_REACH = GRIP_DIA / 2.0 + _XX
NUT_ACROSS_FLATS = kit.NUT_ACROSS_FLATS
NUT_ACROSS_CORNERS = kit.NUT_ACROSS_CORNERS
NUT_THICKNESS_MAX = kit.NUT_THICKNESS_MAX
ROOT_AIR = ROOT_MIN_MM / 2.0 - max(COLLAR_REACH, SHOULDER_REACH, NUT_ACROSS_CORNERS / 2.0)
if ROOT_AIR < AIR_MIN - 1e-9:
    raise AssertionError("the cutter meets the shoulder, collar or nut")
if COLLAR_BORE - (PILOT_DIA + _XXX) <= 0.0:
    raise AssertionError("the collar does not slide over the largest pilot")

# --- The stack along the arbor (stations from the shoulder, mm) -------------------
COLLAR_FACE_MIN = STACK_MIN_MM + COLLAR_LENGTH - _XX
COLLAR_FACE_MAX = STACK_MAX_MM + COLLAR_LENGTH + _XX
# The nut seats on full thread: the relief ends short of the nearest collar
# face by two pitches (the die's incomplete start).
NUT_THREAD_MARGIN = COLLAR_FACE_MIN - (RELIEF_END + _PAIR) - 2.0 * THREAD_PITCH
if NUT_THREAD_MARGIN <= 0.0:
    raise AssertionError("the nut would seat on the thread's run-out")
# The collar's bore engages the pilot under the thickest gang.
PILOT_ENGAGEMENT_MIN = (PILOT_END - _PAIR) - STACK_MAX_MM
if PILOT_ENGAGEMENT_MIN < 0.10 * INCH - 1e-9:
    raise AssertionError("the collar barely engages the pilot")
if PILOT_END + _PAIR >= COLLAR_FACE_MIN:
    raise AssertionError("the pilot's end can reach the collar's far face")
# Thread left past the farthest nut: at least the die's lead, 1.5 pitches.
THREAD_PAST_NUT_MIN = (ARBOR_END - 2.0 * _XX) - (COLLAR_FACE_MAX + NUT_THICKNESS_MAX)
if THREAD_PAST_NUT_MIN < 1.5 * THREAD_PITCH:
    raise AssertionError("the nut runs off the thread's end")

# --- The clamp ------------------------------------------------------------------------
# The kit's collar and nut (MHA-DT-03-TL-05 step 23 tightens them 30 in-lb,
# dry), tightened here to 33 in-lb: the slip check below holds the gang's
# peak cut by the shoulder's friction with about a tenth to spare, and the
# relief still stays under 60% of yield. The owned torque driver sets it
# (tools.torque-driver-real-avid-smart-torq, 10-70 in-lb in 1 in-lb steps;
# the test pins it); the gang arbor's traveler states it for this hold. Its
# preload by the short-form T = K F d; the least section that carries it is
# the relief at its smallest limit.
NUT_TORQUE_IN_LB = 33
NUT_FACTOR = 0.2
YIELD_1018_CD_PSI = 53_700.0
NUT_PRELOAD_LBF = NUT_TORQUE_IN_LB / (NUT_FACTOR * THREAD_MAJOR / INCH)
RELIEF_STRESS_PSI = NUT_PRELOAD_LBF / (math.pi / 4.0 * ((RELIEF_DIA - _XX) / INCH) ** 2)
if RELIEF_STRESS_PSI > 0.6 * YIELD_1018_CD_PSI:
    raise AssertionError("the nut's preload strains the relief past 60% of yield")

# --- The cut: load, deflection and slip -------------------------------------------------
# An upper bound on the cutting load, from the shop's gang setting for the
# 48 DP cutter in C360 (cad/process/shop/dt.toml
# settings.gear-cutter-48dp-c360-gang: 323 rpm, 3.23 in/min, .001 in a tooth
# on the fewest teeth below; the test pins it) and prechips' unit power for
# brass (materials.brass .50 hp per in^3/min, Machinery's Handbook Table 3a
# medium brass; C360, free-cutting, takes less): one cutter tooth at the peak
# chip of a slab cut, 2 fz sqrt(ae/D), along the whole form edge, in every rim
# the cutter's chord at full depth can reach at once. The radial share is
# taken as the whole of it, and it bends the arbor in the plane of the plunge.
CUTTER_RPM = 323
CUTTER_FEED_IN_MIN = 3.23
CUTTER_TEETH = 10  # the fewest a TTC 1-3/4 48 DP cutter carries: the coarsest chip
UNIT_POWER_HP_MIN_PER_IN3 = 0.50
_FZ_IN = CUTTER_FEED_IN_MIN / (CUTTER_RPM * CUTTER_TEETH)
_DEPTH_IN = (gear.WHOLE_DEPTH + gear.WHOLE_DEPTH_BAND[0]) / INCH
_CUTTER_D_IN = 2.0 * CUTTER_RADIUS_48DP / INCH
PEAK_CHIP_IN = 2.0 * _FZ_IN * math.sqrt(_DEPTH_IN / _CUTTER_D_IN)
# The form's edge: both flanks over the depth at the pressure angle and the
# space's width at the root.
_ROOT_SPACE_IN = (
    math.pi / gear.DIAMETRAL_PITCH / 2.0
    - 2.0 * (gear.DEDENDUM_FACTOR / gear.DIAMETRAL_PITCH)
    * math.tan(math.radians(gear.PRESSURE_ANGLE_DEG))
)
FORM_EDGE_IN = (
    2.0 * _DEPTH_IN / math.cos(math.radians(gear.PRESSURE_ANGLE_DEG)) + _ROOT_SPACE_IN
)
_CHORD_IN = 2.0 * math.sqrt(_CUTTER_D_IN / 2.0 * _DEPTH_IN * 2.0 - _DEPTH_IN**2)
RIMS_ENGAGED_MAX = math.floor(
    (_CHORD_IN + FACE_WIDTH_MAX_MM / INCH) / (THICKNESS_MIN_MM / INCH)
) + 1
PEAK_LOAD_LBF = (
    396_000.0 * UNIT_POWER_HP_MIN_PER_IN3 * PEAK_CHIP_IN * FORM_EDGE_IN * RIMS_ENGAGED_MAX
)
# The arbor: fixed at the jaw faces (the farthest the shoulder may stand,
# CHUCK_STANDOFF_SET plus its band, the grip's least), pinned at the tail
# centre; the blanks' own stiffness on the seat is left out, every section at
# its smallest limit.
E_1018_PSI = 29.7e6
_JAW_TO_SHOULDER = CHUCK_STANDOFF_SET + _XX
_SPAN_SECTIONS_MM: tuple[tuple[float, float], ...] = (
    (_JAW_TO_SHOULDER, GRIP_DIA - _XX),
    (SEAT_LENGTH, SEAT_DIA_MIN),
    (PILOT_END - SEAT_LENGTH, PILOT_DIA - _XXX),
    (RELIEF_END - PILOT_END, RELIEF_DIA - _XX),
    (ARBOR_END - RELIEF_END, THREAD_ROOT_MIN),
)
SPAN_MM = sum(length for length, _dia in _SPAN_SECTIONS_MM)


def _ei_lbf_in2(x_in: float) -> float:
    start = 0.0
    for length, dia in _SPAN_SECTIONS_MM:
        if x_in <= (start + length) / INCH:
            return E_1018_PSI * math.pi * (dia / INCH) ** 4 / 64.0
        start += length
    return E_1018_PSI * math.pi * (_SPAN_SECTIONS_MM[-1][1] / INCH) ** 4 / 64.0


def deflection_in(load_lbf: float, load_z_in: float, steps: int = 4000) -> float:
    """Deflection at the load of the stepped arbor, fixed at the jaws and
    pinned at the tail centre, under ``load_lbf`` at ``load_z_in`` from the
    jaw faces (unit-load integration of M/EI)."""
    span = SPAN_MM / INCH
    dx = span / steps
    xs = [(k + 0.5) * dx for k in range(steps)]

    def cantilever(moment, at: float) -> float:
        return sum(moment(x) / _ei_lbf_in2(x) * (at - x) * dx for x in xs if x < at)

    def load_moment(x: float) -> float:
        return -load_lbf * (load_z_in - x) if x < load_z_in else 0.0

    def prop_moment(x: float) -> float:
        return span - x

    prop = -cantilever(load_moment, span) / cantilever(prop_moment, span)
    return abs(
        cantilever(lambda x: load_moment(x) + prop * prop_moment(x), load_z_in)
    )


# The load walks the gang from the first rim to the tenth.
_RIM_STATIONS_IN = tuple(
    (_JAW_TO_SHOULDER + k * gear.OVERALL_THICKNESS + gear.FACE_WIDTH / 2.0) / INCH
    for k in range(GANG)
)
RIM_DEFLECTION_IN = tuple(deflection_in(PEAK_LOAD_LBF, z) for z in _RIM_STATIONS_IN)
DEFLECTION_MAX_IN = max(RIM_DEFLECTION_IN)
DEFLECTION_SPREAD_IN = DEFLECTION_MAX_IN - min(RIM_DEFLECTION_IN)
# Each rim's plunge holds +.002/0 (4 places): the spread along the gang, which
# no over-pins correction of the first spaces can take out, stays under half
# of it at this upper-bound load.
PLUNGE_BAND_IN = (gear.WHOLE_DEPTH_BAND[0] - gear.WHOLE_DEPTH_BAND[1]) / INCH
if DEFLECTION_SPREAD_IN > PLUNGE_BAND_IN / 2.0:
    raise AssertionError("the gang's deflection spread takes over half the plunge band")
# Slip: the form's flanks load each rim about the axis only by their
# imbalance, but even the whole peak load at the pitch radius is held by the
# shoulder's friction alone (lubricated brass on steel, the lowest
# coefficient), the collar and nut path left out.
FRICTION_BRASS_STEEL_LUBRICATED = 0.19
_SHOULDER_MEAN_RADIUS_IN = (
    (SHOULDER_GROOVE_DIA + _XX) / 2.0 + (GRIP_DIA - _XX) / 2.0
) / 2.0 / INCH
SHOULDER_FRICTION_TORQUE_IN_LB = (
    FRICTION_BRASS_STEEL_LUBRICATED * NUT_PRELOAD_LBF * _SHOULDER_MEAN_RADIUS_IN
)
PEAK_CUT_TORQUE_IN_LB = PEAK_LOAD_LBF * gear.PITCH_DIA / 2.0 / INCH
if SHOULDER_FRICTION_TORQUE_IN_LB < PEAK_CUT_TORQUE_IN_LB:
    raise AssertionError("the shoulder's friction alone does not hold the peak cut")

# --- Model ------------------------------------------------------------------------
# The keyed arbor's recipe: each turned diameter a circle on the plane at its
# own end station, extruded back to the grip's end face (the grip from that
# face to the shoulder), so every diameter's dimension stands on its own step
# in the side view and every length is a feature depth from that one face.
# The thread, larger than the relief, runs back only to the relief's end; the
# overall length is the tail centre's sketch's (the keyed arbor's).
SEAT_END_Z = SHOULDER_Z + SEAT_LENGTH
PILOT_END_Z = SHOULDER_Z + PILOT_END
RELIEF_END_Z = SHOULDER_Z + RELIEF_END
THREAD_LENGTH = ARBOR_END - RELIEF_END
ARBOR_END_Z = SHOULDER_Z + ARBOR_END
if abs(ARBOR_END_Z - OVERALL_LENGTH) > 1e-9:
    raise AssertionError("the arbor's stations do not close on its length")

SECTIONS: tuple[tuple[str, float, float, float], ...] = (
    ("Grip", GRIP_DIA, 0.0, SHOULDER_Z),
    ("Seat", SEAT_DIA, 0.0, SEAT_END_Z),
    ("Pilot", PILOT_DIA, 0.0, PILOT_END_Z),
    ("Relief", RELIEF_DIA, 0.0, RELIEF_END_Z),
    ("Thread", THREAD_MAJOR, RELIEF_END_Z, ARBOR_END_Z),
)
if [d for _n, d, *_z in SECTIONS[:-1]] != sorted(
    (d for _n, d, *_z in SECTIONS[:-1]), reverse=True
):
    raise AssertionError("a section would vanish inside a smaller one before it")


def _union_volume() -> float:
    """The turned sections' union: at each station the largest diameter."""
    stations = sorted({z for _n, _d, a, b in SECTIONS for z in (a, b)})
    volume = 0.0
    for z0, z1 in zip(stations, stations[1:], strict=False):
        mid = (z0 + z1) / 2.0
        dia = max(d for _n, d, a, b in SECTIONS if a <= mid <= b)
        volume += math.pi * (dia / 2.0) ** 2 * (z1 - z0)
    return volume


TURNED_VOLUME = _union_volume()
CENTRE_VOLUME = (
    math.pi * (TAIL_CENTRE_DIA / 2.0) ** 2 * centre_depth_mm(TAIL_CENTRE_DIA) / 3.0
)
SHOULDER_GROOVE_VOLUME = (
    math.pi / 4.0 * (SEAT_DIA**2 - SHOULDER_GROOVE_DIA**2) * SHOULDER_GROOVE_WIDTH
)
SHOULDER_GROOVE_ROOTS_VOLUME = 2.0 * ring_fillet_volume_mm3(
    SHOULDER_GROOVE_R, SHOULDER_GROOVE_DIA / 2.0
)
FINISHED_VOLUME = (
    TURNED_VOLUME - CENTRE_VOLUME - SHOULDER_GROOVE_VOLUME + SHOULDER_GROOVE_ROOTS_VOLUME
)

# Model globals (mm); the build sets each and drives its dimensions from it.
GLOBALS: dict[str, float] = {
    "GripDia": GRIP_DIA,
    "ShoulderZ": SHOULDER_Z,
    "SeatDia": SEAT_DIA,
    "SeatEndZ": SEAT_END_Z,
    "PilotDia": PILOT_DIA,
    "PilotEndZ": PILOT_END_Z,
    "ReliefDia": RELIEF_DIA,
    "ReliefEndZ": RELIEF_END_Z,
    "ThreadDia": THREAD_MAJOR,
    "OverallLength": OVERALL_LENGTH,
    "TailCentreDia": TAIL_CENTRE_DIA,
    "ShoulderGrooveDia": SHOULDER_GROOVE_DIA,
    "ShoulderGrooveWidth": SHOULDER_GROOVE_WIDTH,
}
SHOULDER_EXPRESSION = '"ShoulderZ"'
OVERALL_EXPRESSION = '"OverallLength"'
THREAD_LENGTH_EXPRESSION = '"OverallLength" - "ReliefEndZ"'

# --- Drawing -------------------------------------------------------------------------
SHOULDER_PLANE = "ShoulderPlane"
CENTRE_SKETCH = "CentreProfile"
CENTRE_FEATURE = "Centres"
SHOULDER_GROOVE_SKETCH = "ShoulderGrooveProfile"
SHOULDER_GROOVE_FEATURE = "ShoulderGroove"
SHOULDER_GROOVE_ROOTS = "ShoulderGrooveRoots"
CORNER_LIMITS: tuple[tuple[str, str, float], ...] = (
    (SHOULDER_GROOVE_ROOTS, "ShoulderGrooveR", SHOULDER_GROOVE_R),
)
# Detail A (_arbor_groove_detail) holds the groove alone: its focus midway
# over DETAIL_SPAN_Z, the shoulder to a little past the groove's far wall.
DETAIL_SPAN_Z = (SHOULDER_Z - 0.04 * INCH, SHOULDER_Z + 0.06 * INCH)


def profile_sketch(section: str) -> str:
    return f"{section}Profile"


def end_plane(section: str) -> str:
    return f"{section}EndPlane"


SECTION_DIMENSIONS: dict[str, tuple[str, str]] = {
    "Grip": ("GripDia", "Shoulder"),
    "Seat": ("SeatDia", "SeatEnd"),
    "Pilot": ("PilotDia", "PilotEnd"),
    "Relief": ("ReliefDia", "ReliefEnd"),
    "Thread": ("ThreadDia", "ThreadLength"),
}
END_STATION_DRIVES: dict[str, str] = {
    "Seat": '"SeatEndZ"',
    "Pilot": '"PilotEndZ"',
    "Relief": '"ReliefEndZ"',
    "Thread": OVERALL_EXPRESSION,
}
LENGTH_DRIVES: dict[str, str] = {
    "Shoulder": SHOULDER_EXPRESSION,
    "SeatEnd": '"SeatEndZ"',
    "PilotEnd": '"PilotEndZ"',
    "ReliefEnd": '"ReliefEndZ"',
    "ThreadLength": THREAD_LENGTH_EXPRESSION,
}
SHEET_LENGTHS = ("Shoulder", "SeatEnd", "PilotEnd", "ReliefEnd")
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    **{profile_sketch(s): {dia} for s, (dia, _length) in SECTION_DIMENSIONS.items()},
    **{
        s: {length}
        for s, (_dia, length) in SECTION_DIMENSIONS.items()
        if length in SHEET_LENGTHS
    },
    CENTRE_SKETCH: {"TailCentreDia", "CentreOverall"},
    SHOULDER_GROOVE_SKETCH: {"ShoulderGrooveDia", "ShoulderGrooveWidth"},
    **{feature: {name} for feature, name, _radius in CORNER_LIMITS},
}
_PLACES_BY_NAME: dict[str, int] = {
    "GripDia": 2,
    "Shoulder": 2,
    "SeatDia": SEAT_PLACES,
    "SeatEnd": 2,
    "PilotDia": 3,
    "PilotEnd": 2,
    "ThreadDia": 3,
    "ReliefDia": 2,
    "ReliefEnd": 2,
    "CentreOverall": 2,
    "TailCentreDia": 3,
    "ShoulderGrooveDia": 2,
    "ShoulderGrooveWidth": 2,
    **{name: 3 for _feature, name, _radius in CORNER_LIMITS},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    feature: {name: _PLACES_BY_NAME[name] for name in sorted(names)}
    for feature, names in DRAWING_DIMENSIONS.items()
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places for dims in DRAWING_PRECISION.values() for name, places in dims.items()
}
if set(_PLACES_BY_NAME) != set(DRAWING_PRECISION_BY_NAME):
    raise AssertionError("every marked arbor dimension needs authored places")
DRAWING_VALUES_BY_NAME: dict[str, float] = {
    "GripDia": GRIP_DIA,
    "Shoulder": SHOULDER_Z,
    "SeatDia": SEAT_DIA,
    "SeatEnd": SEAT_END_Z,
    "PilotDia": PILOT_DIA,
    "PilotEnd": PILOT_END_Z,
    "ThreadDia": THREAD_MAJOR,
    "ReliefDia": RELIEF_DIA,
    "ReliefEnd": RELIEF_END_Z,
    "CentreOverall": OVERALL_LENGTH,
    "TailCentreDia": TAIL_CENTRE_DIA,
    "ShoulderGrooveDia": SHOULDER_GROOVE_DIA,
    "ShoulderGrooveWidth": SHOULDER_GROOVE_WIDTH,
    **{name: radius for _feature, name, radius in CORNER_LIMITS},
}
if set(DRAWING_VALUES_BY_NAME) != set(DRAWING_PRECISION_BY_NAME):
    raise AssertionError("every marked arbor dimension needs its value")
for _name, _value in DRAWING_VALUES_BY_NAME.items():
    _places = DRAWING_PRECISION_BY_NAME[_name]
    if abs(inch_grid_mm(_value, _places) - _value) > 1e-9:
        raise AssertionError(f"{_name} {_value} mm is off its .{'X' * _places} grid")

# --- Sheet words -----------------------------------------------------------------------
# One numbered note states the seat's matched fit (rule 4: one flag note at
# the seat's callout); its mates by name and full drawing number.
SEAT_NOTE_NUMBER = 1
SEAT_NOTE_FLAG = f"SEE NOTE {SEAT_NOTE_NUMBER}"
SEAT_CLEARANCE_TEXT = "-".join(
    inch_text(value, 3) if value > 1e-9 else ".000" for value in SEAT_CLEARANCE_MM
)
NOTE_LINE_CHARS = 72
SEAT_MATES_TEXT = f"CYLINDER GEAR {GEAR_NUMBER}"
SHEET_NOTES = "\n".join(
    textwrap.wrap(
        f"{SEAT_NOTE_NUMBER}. SEAT: SLIDING FIT, MATCHED TO THE BORES OF "
        f"{SEAT_MATES_TEXT}, CLEARANCE {SEAT_CLEARANCE_TEXT} IN EACH BORE.",
        NOTE_LINE_CHARS,
        subsequent_indent="   ",
        break_on_hyphens=False,
    )
)
if max(map(len, SHEET_NOTES.splitlines())) > NOTE_LINE_CHARS:
    raise AssertionError("a note line runs into the title block")
CENTRE_PREFIX = kit.CENTRE_PREFIX
CENTRE_SUFFIX = kit.CENTRE_SUFFIX
THREAD_CALLOUT = f"{THREAD} {THREAD_SERIES}"
DIMENSION_TEXT: dict[str, str] = {"ThreadDia": THREAD_CALLOUT}
CALLOUTS_BELOW: dict[str, str] = {
    "SeatDia": SEAT_NOTE_FLAG,
    "PilotDia": f"CLEARS {COLLAR_NUMBER}",
    # States the rule-17 wall shortfall (rule 20): machinist exception RV-01
    # in cad/config/parts/dt-cylinder-gear-tl-gang-arbor.yaml.
    "TailCentreDia": (
        f"CENTRE HOLE\nHOLDS WALL {inch_text(TAIL_CENTRE_WALL_TEXT * INCH, 3)} MIN"
    ),
}
CALLOUTS_ABOVE: dict[str, str] = {"ShoulderGrooveR": "2X"}
DIMENSION_PREFIXES: dict[str, str] = {"TailCentreDia": CENTRE_PREFIX}
DIMENSION_SUFFIXES: dict[str, str] = {"TailCentreDia": CENTRE_SUFFIX}
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:2"

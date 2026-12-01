r"""MHA-PD-29 transgear-front-nut: the brass pin-spanner nut that sets the disc cluster's end float (R9-68).

Owner ruling 2026-11-30 (#3902, design F): the cluster's front retention is
a brass pin-spanner nut, about Ø.44-.45 x .21-.22 with a front bevel, two
Ø1/16 spanner holes on a Ø.28 circle about .09 deep, run onto a #4-40 tail
turned on the MHA-PD-23 pin (Ø1/8 to Ø.112 over its last ≈.30, the tip
rounded and ≈.07 proud of the nut's face).  The nut is UNSEATED: with the
cluster pushed rearward it is run up to a .008-.014 feeler gap off the loose
MHA-PD-30 thrust washer on the MHA-PD-10 sleeve's nose, and locked by a
second MHA-PD-VN-73 #0-80 cup-point set screw, radial at mid-thread, seated
in a spot drilled on the tail through the nut's tap at fit-up (3/64 drill,
≈.03 deep).  It replaces the MHA-PD-25 front bushing, the MHA-PD-VN-61
E-ring and the MHA-PD-VN-68 float shims (all retired; MHA-PD-25 is a
different part now, so its number is not reused: subsystem-identities.md).

The thrust path forward is steel nose -> steel washer -> brass nut -> tail
thread -> pin -> head on the arm's rear face.  The tail is Ø.112 against the
video's ≈Ø.16: the cluster slides on over the Ø1/8 shank from the front, so
the tail cannot be larger than the shank; the owner's choice of design F
accepts it (pd_transgear_pin_spec).

Rule 23 (threaded-joint-retention.md, pd-paper-drive): the nut is an
adjuster under rubbing drag (the washer's, ≈3 N mm); the set screw into its
spot is a positive lock in the axial and the friction-torque rows (≈300 N mm
held).  Dismantling: back the set screw out, then spin the nut off with the
pin spanner.  Tools: a shop-made pin spanner (two Ø1/16 pins on .28
centres), a .028 hex key and a pin vise for the 3/64 spot drill; the #4-40
tap and die and the #0-80 tap are owned
(cad/config/shop-equipment/tools-reamers-taps.toml).

Frame: one revolve about local +Z.  Local z = 0 is the rear face (toward
the washer) and +Z runs toward the machine front, so machine z =
``transgear_cluster_fit.NUT_REAR_Z`` - local z.  The set screw's tap is
radial on local +Y; the spanner holes lie on local ±X in the front face.

PURE DATA: the build, the drawing and the stacks import it.
"""

from __future__ import annotations

import math

import _config
import pd_transgear_feed_pinion_spec as SLEEVE
import pd_transgear_pin_spec as PIN
import pd_vn_transgear_hub_set_screw_spec as SET_SCREW
import pd_transgear_thrust_washer_spec as WASHER
import transgear_cluster_fit as FIT
from _gtol_planar import PlanarFace
from _hole_spec import THREAD_MAJOR_MM, HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_FLOOR_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    angular_band_deg,
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    printed_band_mm,
)
from _surface_finish import MACHINED_UM, SurfaceFinishControl

UNIT = drawing_unit(
    "parts/pd-transgear-front-nut", _config.parts("pd-transgear-front-nut")
)
NUMBER = _config.parts("pd-transgear-front-nut")["number"]
SET_SCREW_NUMBER = _config.parts("pd-vn-transgear-hub-set-screw")["number"]
MM_PER_IN = 25.4
EDGE_BREAK_MAX = edge_break_chamfer_mm(unit=UNIT)  # .010
_BAND = {places: printed_band_mm(places, unit=UNIT) for places in (1, 2, 3)}

# --- body: Ø.45 x .22, the front bevel ------------------------------------------
# Ø.45, the top of the owner's .44-.45: the spanner holes' walls want every
# thou of it.  .22, the top of .21-.22: the nut's full thread on the tail.
OD = 11.43  # .45
OD_PLACES = 2
LENGTH = 5.588  # .22
LENGTH_PLACES = 2
# The front bevel, a turned cone from the O.D. to the front face, printed
# by its axial leg and its angle to the axis.  The owner read it ≈.03 x
# .08, 20° to the axis; at the title block's bands a bevel that size puts
# the spanner holes' lip and the set screw's tap through it at the worst
# case (rule 17: geometry, not a tighter band).  It keeps the owner's 20°
# and is .04 long, the most that leaves every lip at .020 or over
# (MINOR_EXCEPTIONS below; Main 2026-11-30: no feather edges).
BEVEL_AXIAL = 1.016  # .04
BEVEL_PLACES = 2
BEVEL_ANGLE_DEG = 20.0
BEVEL_ANGLE_PLACES = 0
BEVEL_RADIAL = BEVEL_AXIAL * math.tan(math.radians(BEVEL_ANGLE_DEG))  # .0146
BEVEL_RADIAL_MAX = (BEVEL_AXIAL + printed_band_mm(BEVEL_PLACES, unit=UNIT)) * math.tan(
    math.radians(BEVEL_ANGLE_DEG + angular_band_deg(unit=UNIT))
)
FACE_DIA = round(OD - 2.0 * BEVEL_RADIAL, 6)  # .421

# --- the thread: #4-40 UNC-2B through, on the pin's tail ---------------------------
THREAD = PIN.TAIL_THREAD
if THREAD != "#4-40":
    raise AssertionError("MHA-PD-29 is tapped for the pin tail's #4-40")
TAP_SPEC = HoleSpec("tapped", THREAD, end="through_all")
TAP_DRILL_DIA = blind_cut_dia_mm(TAP_SPEC)  # #43, .089
THREAD_MAJOR = THREAD_MAJOR_MM[THREAD]
if abs(THREAD_MAJOR - PIN.TAIL_DIA) > 0.001:
    raise AssertionError("MHA-PD-29's tap and the MHA-PD-23 tail disagree on Ø.112")
THREAD_PITCH = PIN.TAIL_THREAD_PITCH
# ASME B1.1 #4-40 UNC pitch diameters: the nut's (2B) .0958-.0991, the
# tail's (2A) .0925-.0950.  The widest pair is the clearance the nut can
# rock in on the tail.
NUT_PITCH_DIA_MAX = 0.0991 * MM_PER_IN
TAIL_PITCH_DIA_MIN = 0.0925 * MM_PER_IN
PITCH_DIA_CLEARANCE_MAX = NUT_PITCH_DIA_MAX - TAIL_PITCH_DIA_MIN  # .0066
# The tapped major's allowance over basic (the MHA-PD-17 set screw's,
# contract §8): the envelope the walls are judged to.
TAP_MAJOR_ALLOWANCE = 0.05
_THREAD_ENVELOPE_R = (THREAD_MAJOR + TAP_MAJOR_ALLOWANCE) / 2.0
# Tapped through with a plug tap, both mouths broken at the title block's
# .010: the tap's full diameter runs through the whole nut, so every turn
# is full thread but what the two mouth chamfers take.
FULL_THREAD_MIN = LENGTH - _BAND[LENGTH_PLACES] - 2.0 * EDGE_BREAK_MAX  # .190

# --- the nut's full thread on the tail's (rule 18) ----------------------------------
# The nut's rear face stands where the set gap leaves it
# (FIT.NUT_REAR_STATION_RANGE, from the pin's head seat); its full thread
# starts one mouth break ahead of that face and ends one ahead of its front
# face.  The tail's full thread runs from its die runout to the tip dome's
# junction (PIN.TAIL_FULL_THREAD_RANGE).  The overlap is the engagement, at
# every combination of the nut's station and its length limits.
ENGAGEMENT_WORST = min(
    min(rear + length - EDGE_BREAK_MAX, PIN.TAIL_FULL_THREAD_RANGE[1])
    - max(rear + EDGE_BREAK_MAX, PIN.TAIL_FULL_THREAD_RANGE[0])
    for rear in FIT.NUT_REAR_STATION_RANGE
    for length in (LENGTH - _BAND[LENGTH_PLACES], LENGTH + _BAND[LENGTH_PLACES])
)
ENGAGEMENT_FLOOR_D = 1.5
ENGAGEMENT_D = ENGAGEMENT_WORST / THREAD_MAJOR
# The nut's rear face tilts on the tail as far as the pitch-diameter
# clearance lets it over the engaged length: pd_cluster_air carries it to
# the disc's forward stop through the washer.
TILT_MAX = math.atan(PITCH_DIA_CLEARANCE_MAX / ENGAGEMENT_WORST)

# The tip stands proud of the nut's front face (≈.07, owner ruling), and the
# shoulder of the turned tail stays ahead of the sleeve's nose so the
# sleeve's bore never runs onto the Ø.112.
TIP_PROUD = round(PIN.TIP_STATION - FIT.NUT_REAR_STATION - LENGTH, 6)
TIP_PROUD_MIN = round(
    PIN.TIP_STATION
    - PIN.TIP_STATION_BAND
    - PIN.TIP_DOME_SAG
    - FIT.NUT_REAR_STATION_RANGE[1]
    - LENGTH
    - _BAND[LENGTH_PLACES],
    6,
)  # the dome's junction at least flush with the nut's face
SHOULDER_TO_NOSE_MIN = round(
    PIN.TAIL_SHOULDER_STATION
    - PIN.TAIL_SHOULDER_STATION_BAND
    - FIT.NOSE_STATION_FORWARD_MAX,
    6,
)

# --- the set screw: a second MHA-PD-VN-73, radial on +Y ---------------------------
# #0-80 tapped through the wall into the thread, at .100 from the rear face
# (owner: "radial at mid-thread"; .100 rather than the nut's .11 middle
# keeps the tap's envelope .060 off the rear face at the worst case, the
# third place centring it for its ligaments, rule 3).  At fit-up the 3/64
# tap drill is run through the tap into the tail, ≈.03 deep, for the cup to
# seat in (MHA-PD-00's step), then the screw is set.
SET_SCREW_THREAD = SET_SCREW.THREAD
SET_SCREW_TAP_SPEC = HoleSpec("tapped", SET_SCREW_THREAD, end="through_next")
SET_SCREW_TAP_DRILL_DIA = blind_cut_dia_mm(SET_SCREW_TAP_SPEC)  # 3/64
SET_SCREW_TAP_MAJOR = THREAD_MAJOR_MM[SET_SCREW_THREAD]
if abs(SET_SCREW_TAP_MAJOR - SET_SCREW.MAJOR_DIA) > 1e-9:
    raise AssertionError("the nut's tap and MHA-PD-VN-73 disagree on the #0-80 major")
SET_SCREW_TAP_MAJOR_ALLOWANCE = 0.05
_SET_SCREW_ENVELOPE_R = (SET_SCREW_TAP_MAJOR + SET_SCREW_TAP_MAJOR_ALLOWANCE) / 2.0
# The tap drill the plan and the shop run (cad/process/shop tools.drill-3-64,
# .0469): the callout names it after its exact decimal (rule 3).
SET_SCREW_TAP_DRILL = "3/64"
_TAP_DRILL_NUM, _TAP_DRILL_DEN = (int(part) for part in SET_SCREW_TAP_DRILL.split("/"))
if abs(_TAP_DRILL_NUM / _TAP_DRILL_DEN * MM_PER_IN - SET_SCREW_TAP_DRILL_DIA) > 0.001:
    raise AssertionError("the #0-80 tap drill is not the 3/64 the callout names")
SET_SCREW_TAP_PLACES = 4  # the 3/64 tap drill, .0469
SET_SCREW_AZIMUTH_DEG = 90.0  # local +Y
SET_SCREW_STATION = 2.54  # .100 from the rear face
SET_SCREW_STATION_PLACES = 3
SET_SCREW_STATION_RANGE = (
    SET_SCREW_STATION - _BAND[SET_SCREW_STATION_PLACES],
    SET_SCREW_STATION + _BAND[SET_SCREW_STATION_PLACES],
)
# The spot: the 3/64 tap drill's point, run in ≈.03 past the tail's crest
# at fit-up through the tap.
SPOT_DRILL = SET_SCREW_TAP_DRILL
SPOT_DEPTH = 0.762  # .03
SPOT_DIA = SET_SCREW_TAP_DRILL_DIA
if SET_SCREW.CUP_DIA <= SPOT_DIA * 0.5 or SET_SCREW.CUP_DIA >= PIN.TAIL_DIA:
    raise AssertionError("MHA-PD-VN-73's cup does not seat in the 3/64 spot")
# Where the cup lands, radially: on the spot's rim, the spot's floor
# under the tail's crest.  The screw's full thread then overlaps the
# nut's (rule 18): the nut's full thread runs from the tapped bore's
# major envelope plus its sag across the screw, to the O.D. less its sag
# and the one-pitch entry chamfer.
_TAIL_R_MIN = (PIN.TAIL_DIA - 0.0061 * MM_PER_IN) / 2.0  # 2A major min .1061
_CUP_SEAT_R_RANGE = (
    _TAIL_R_MIN - SPOT_DEPTH,
    PIN.TAIL_DIA / 2.0 - SPOT_DEPTH + (SET_SCREW.CUP_DIA / 2.0),
)


def _sag(radius: float, half_width: float) -> float:
    """How far a round of ``radius`` falls across a chord ``half_width`` off
    its crown: the metal a radial tap loses at its sides."""
    return radius - math.sqrt(radius * radius - half_width * half_width)


_OD_R_MIN = (OD - _BAND[OD_PLACES]) / 2.0
_SET_SCREW_HALF_MAJOR = SET_SCREW_TAP_MAJOR / 2.0
_FULL_THREAD_INNER_R = _THREAD_ENVELOPE_R + _sag(_THREAD_ENVELOPE_R, _SET_SCREW_HALF_MAJOR)
_FULL_THREAD_OUTER_R = _OD_R_MIN - _sag(_OD_R_MIN, _SET_SCREW_HALF_MAJOR) - SET_SCREW.PITCH
SET_SCREW_ENGAGEMENT_WORST = min(
    min(seat + length - SET_SCREW.SOCKET_CHAMFER, _FULL_THREAD_OUTER_R)
    - max(seat + SET_SCREW.POINT_LENGTH, _FULL_THREAD_INNER_R)
    for seat in _CUP_SEAT_R_RANGE
    for length in SET_SCREW.LENGTH_LIMITS
)
SET_SCREW_ENGAGEMENT_D = SET_SCREW_ENGAGEMENT_WORST / SET_SCREW_TAP_MAJOR
# The socket stays under the nut's O.D. (nothing to catch on the spanner).
SET_SCREW_SOCKET_BELOW_OD_MIN = _OD_R_MIN - (
    _CUP_SEAT_R_RANGE[1] + SET_SCREW.LENGTH_LIMITS[1]
)
SET_SCREW_Z = SET_SCREW_STATION

# --- the spanner holes: 2X Ø1/16 on Ø.28, .09 deep, on local ±X --------------------
SPANNER_HOLE_SPEC = HoleSpec("drilled_fractional", "1/16", end="blind", depth_mm=2.286)
SPANNER_HOLE_DIA = blind_cut_dia_mm(SPANNER_HOLE_SPEC)  # .0625
SPANNER_HOLE_DEPTH = SPANNER_HOLE_SPEC.depth_mm  # .09
SPANNER_HOLE_DEPTH_PLACES = 2
SPANNER_HOLE_PLACES = 4  # the 1/16 drill's exact decimal, .0625 (rule 3)
SPANNER_CIRCLE_DIA = 7.112  # .28
SPANNER_CIRCLE_PLACES = 2
SPANNER_HOLE_ANGLES_DEG = (0.0, 180.0)
_HOLE_R_MAX = (SPANNER_HOLE_DIA + drilled_oversize_mm(unit=UNIT)) / 2.0
_CIRCLE_R_RANGE = (
    (SPANNER_CIRCLE_DIA - _BAND[SPANNER_CIRCLE_PLACES]) / 2.0,
    (SPANNER_CIRCLE_DIA + _BAND[SPANNER_CIRCLE_PLACES]) / 2.0,
)
_FACE_R_MIN = _OD_R_MIN - BEVEL_RADIAL_MAX

# --- walls, worst case (rule 17) ---------------------------------------------------
# The bore's wall over the thread to the bevel's foot, at the front face.
THREAD_TO_FACE_EDGE_WORST = _FACE_R_MIN - _THREAD_ENVELOPE_R
# The spanner holes: to the O.D. under the bevel, to the face's bevel edge
# (the lip at the front face), to the thread's envelope.
SPANNER_HOLE_TO_OD_WORST = _OD_R_MIN - _CIRCLE_R_RANGE[1] - _HOLE_R_MAX
SPANNER_HOLE_LIP_WORST = _FACE_R_MIN - _CIRCLE_R_RANGE[1] - _HOLE_R_MAX
SPANNER_HOLE_TO_THREAD_WORST = _CIRCLE_R_RANGE[0] - _HOLE_R_MAX - _THREAD_ENVELOPE_R
# The spanner holes to the set screw's tap: the holes lie on ±X, the tap
# runs along +Y, a quarter turn apart, and the holes reach back past the
# tap's station, so the wall between them is their separation in plan: the
# hole's inner side to the tap's flank.
SPANNER_HOLE_TO_TAP_WORST = _CIRCLE_R_RANGE[0] - _HOLE_R_MAX - _SET_SCREW_ENVELOPE_R
# The set screw's tap: to the rear face, and to the bevel's foot on the
# O.D. (the bevel's rear edge), each at its worst.
SET_SCREW_TAP_TO_REAR_FACE_WORST = SET_SCREW_STATION_RANGE[0] - _SET_SCREW_ENVELOPE_R
SET_SCREW_TAP_TO_BEVEL_WORST = (
    LENGTH
    - _BAND[LENGTH_PLACES]
    - (BEVEL_AXIAL + _BAND[BEVEL_PLACES])
    - SET_SCREW_STATION_RANGE[1]
    - _SET_SCREW_ENVELOPE_R
)

for _label, _wall in (
    ("thread to the front face's bevel edge", THREAD_TO_FACE_EDGE_WORST),
    ("#0-80 tap to the rear face", SET_SCREW_TAP_TO_REAR_FACE_WORST),
    ("spanner hole to the #0-80 tap", SPANNER_HOLE_TO_TAP_WORST),
):
    if _wall < WALL_FLOOR_MM - 1e-9:
        raise AssertionError(f"MHA-PD-29 {_label}: {_wall / MM_PER_IN:.4f} worst < .060")

# --- minor exceptions, delegated, pending the owner ---------------------------------
# Ø1/16 holes on a Ø.28 circle in a Ø.45 nut (the owner's numbers, from the
# video) leave walls under the .060 floor, and a set screw at mid thread in
# a .22 nut with any front bevel leaves its tap's envelope under it to the
# bevel's foot.  Each sheet value states its shortfall (rule 20); each is a
# kind-minor machinist exception in cad/config/parts/pd-transgear-front-nut.yaml
# (delegated ruling 2026-11-30 (Main), #3902, design F, pending the owner).
# A value may thin to its quoted number, never past it, and no lip is ever
# a feather edge: every one stands at LIP_MIN or over (Main, same ruling).
LIP_MIN = 0.020 * MM_PER_IN
MINOR_EXCEPTIONS: dict[str, tuple[str, float, float]] = {
    # label: (exception id, worst case mm, quoted value mm as printed)
    "Ø1/16 spanner hole to the O.D.": ("RV-01", SPANNER_HOLE_TO_OD_WORST, 0.041 * MM_PER_IN),
    "Ø1/16 spanner hole to the front face's bevel edge": (
        "RV-02",
        SPANNER_HOLE_LIP_WORST,
        0.022 * MM_PER_IN,
    ),
    "Ø1/16 spanner hole to the #4-40 thread": (
        "RV-03",
        SPANNER_HOLE_TO_THREAD_WORST,
        0.044 * MM_PER_IN,
    ),
    "#0-80 set-screw tap to the bevel's foot": (
        "RV-04",
        SET_SCREW_TAP_TO_BEVEL_WORST,
        0.024 * MM_PER_IN,
    ),
}
for _label, (_id, _worst, _quoted) in MINOR_EXCEPTIONS.items():
    if _quoted < LIP_MIN - 1e-9 or _worst < _quoted - 1e-9:
        raise AssertionError(
            f"MHA-PD-29 {_label}: {_worst / MM_PER_IN:.4f} worst under the "
            f"quoted {_quoted / MM_PER_IN:.3f} ({_id}) or the .020 lip floor"
        )

for _ok, _what in (
    (
        ENGAGEMENT_D >= ENGAGEMENT_FLOOR_D - 1e-9,
        f"the nut engages {ENGAGEMENT_WORST / MM_PER_IN:.4f} of full thread on the "
        f"tail ({ENGAGEMENT_D:.2f}D < {ENGAGEMENT_FLOOR_D}D)",
    ),
    (
        SET_SCREW_ENGAGEMENT_D >= ENGAGEMENT_FLOOR_D - 1e-9,
        f"{SET_SCREW_NUMBER} engages {SET_SCREW_ENGAGEMENT_D:.2f}D of full thread in "
        "the nut",
    ),
    (
        SET_SCREW_SOCKET_BELOW_OD_MIN > 0.0,
        f"{SET_SCREW_NUMBER}'s socket stands proud of the nut's O.D.",
    ),
    (TIP_PROUD_MIN >= 0.0, "the pin's tip dome sinks inside the nut's face"),
    (
        SHOULDER_TO_NOSE_MIN >= 0.0254 - 1e-9,
        "the sleeve's nose can run onto the tail's shoulder",
    ),
    (
        abs(PIN.BOND_DRAG_RADIUS - (SLEEVE.BOSS_DIA + max(SLEEVE.BOSS_DIA_BAND)) / 2.0)
        < 1e-6,
        "MHA-PD-23's bond drag radius is not the MHA-PD-10 boss's largest",
    ),
    (
        WASHER.ID_MIN > PIN.DIA,
        f"{WASHER.NUMBER} does not pass the MHA-PD-23 shank",
    ),
    (
        FIT.FLOAT_RANGE[0] < FIT.FLOAT_MODEL < FIT.FLOAT_RANGE[1],
        "the model's nut gap is outside the feeler window",
    ),
):
    if not _ok:
        raise AssertionError(f"MHA-PD-29: {_what}")

# --- the walls' statements (rule 20) ------------------------------------------------
# Each wall under the .060 floor is stated at its feature at the value its
# exception quotes, floored to three places as printed.
def _inch_floor_text(value_mm: float) -> str:
    return f"{math.floor(value_mm / MM_PER_IN * 1000.0 + 1e-6) / 1000.0:.3f}".lstrip("0")


_QUOTED = {exception_id: quoted for exception_id, _w, quoted in MINOR_EXCEPTIONS.values()}
SPANNER_WALL_TEXT = "\n".join(
    (
        f"WALL {_inch_floor_text(_QUOTED['RV-01'])} MIN TO O.D.",
        f"WALL {_inch_floor_text(_QUOTED['RV-02'])} MIN TO BEVEL EDGE",
        f"WALL {_inch_floor_text(_QUOTED['RV-03'])} MIN TO THREAD",
    )
)
SET_SCREW_WALL_TEXT = f"WALL {_inch_floor_text(_QUOTED['RV-04'])} MIN TO BEVEL"

# --- finishes and sheet -----------------------------------------------------------
# drawing-guidelines.md rule 6: the rear face bears on the washer under the
# cluster's thrust (it slips on the loose washer); the thread is the tap's.
REAR_FACE_TARGET = f"THRUST ON {WASHER.NUMBER}"
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "washer_face",
        MACHINED_UM,
        PlanarFace((0.0, 0.0, -1.0), 0.0),
        production_method=REAR_FACE_TARGET,
        display_unit=UNIT,
    ),
)

# The O.D., length and bevel's axial leg print .XX, the bevel's angle whole
# degrees; the tap and the spanner holes print through the hole callouts;
# the set screw's station prints .XXX from the rear face.  The spanner
# circle prints as a diameter.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "NutProfile": {"NutOd", "NutLength", "BevelAxial", "BevelAngle"},
    "SpannerHoles": {"SpannerCircle"},
    "SetScrewTap": {"SetScrewStation"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "NutProfile": {
        "NutOd": OD_PLACES,
        "NutLength": LENGTH_PLACES,
        "BevelAxial": BEVEL_PLACES,
        "BevelAngle": BEVEL_ANGLE_PLACES,
    },
    "SpannerHoles": {"SpannerCircle": SPANNER_CIRCLE_PLACES},
    "SetScrewTap": {"SetScrewStation": SET_SCREW_STATION_PLACES},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked MHA-PD-29 dimension needs authored places")
REFERENCE_DIMENSIONS: frozenset[str] = frozenset()

ISOMETRIC_VIEW_SCALE = (4, 1)
ISOMETRIC_VIEW_NOTE = (
    f"ISOMETRIC VIEW SCALE {ISOMETRIC_VIEW_SCALE[0]}:{ISOMETRIC_VIEW_SCALE[1]}"
)

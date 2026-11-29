r"""MHA-PD-22 transgear-drive-collar: the brass drive collar on the knob shaft.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure.  ``build_pd_transgear_drive_collar`` marks and tolerances exactly
``DRAWING_DIMENSIONS`` / ``DRAWING_PRECISION`` on the model and
``draw_pd_transgear_drive_collar`` keeps exactly the same names.

The plain round bore is drilled #11 and the knob shaft's .191 REF solid
D-core is turned to slide in it by hand (#2409: no internal D, no broach;
fit audit 2026-11-23: no reamer).  The drive flat is the crest of the
MHA-PD-VN-70 dowel pressed parallel to the axis into a blind ream on local
-Y; that crest bears on the core's D-flat, which is milled last to fit it,
and carries the torque.  There is no rear slot or front spring pin.
The existing seat-diameter body is supplied long and its REAR FACE is faced
at assembly until the removable T24 meets the unchanged chain-plane setting,
with that rear face seated directly on the integral gear front F.
The model body length is a REF fitted nominal, not an independently
toleranced length.  The thumbnut clamps pilot -> body -> actual gear
shoulder; it carries no drive torque. The two existing axial MHA-PD-VN-54
dowels still drive the removable wheel, and the pilot is faced to retain its
float under the nut.

Decimal inch (#290): nominals are the exact millimetres of their printed
inch values, except the shared seat interface's (``_sprocket_seat_geometry``)
Ø17.5 seat and 14.0 pin circle, which print rounded (.689, .276).

The front bore mouth takes the title block's edge break.  The pin hole is
reamed blind from the rear face into the supplied body; its floor station is
from the front face, because the rear face is faced at assembly (and faces
the unhardened pin flush with it).  The rear bore mouth then takes a 45°
break about the bore axis, the pin's crest included, which lifts the crest
off the shaft's root corner at F.  Collar and pin are one permanent pair.

Part frame: the axis is local +Z through the origin (``Axis1``, the bore
axis); +Z is machine +Z (rearward), so the assembly places the part without
rotation.  The origin is the front (seat) face, machine z -154.3 at the
nominal setting: the body runs z = 0..LENGTH, the pilot -PILOT_LENGTH..0,
and the drive-pin holes run along Z at (0, ±PIN_CIRCLE_RADIUS), the flat
pin's at (0, -FLAT_PIN_CENTRE) from z = FLAT_PIN_FLOOR to the rear face.

Named datums: ``Axis1``; ``Front Plane`` (the seat face); planes
``PilotFront`` and ``RearFace``; axes ``DrivePinAxis1`` (+Y),
``DrivePinAxis2`` (-Y) and ``FlatPinAxis`` (the flat pin's, -Y).
"""

from __future__ import annotations

import math
import textwrap

import _config
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    angular_band_deg,
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_band_mm,
    printed_deviations,
)
from _sprocket_seat_geometry import (
    DRIVE_PIN_LENGTH_GRADE,
)
from pd_rack_pinion_spec import inch_ceil_mm, inch_floor_mm, inch_text
from pd_vn_transgear_knob_drive_pin_spec import LENGTH as PIN_LENGTH
from pd_vn_transgear_knob_drive_pin_spec import PROUD_RANGE, THINNEST_PLATE
from pd_vn_transgear_collar_flat_pin_spec import DIA_LIMITS_MM as FLAT_PIN_DIA_LIMITS
from pd_vn_transgear_collar_flat_pin_spec import LENGTH as FLAT_PIN_STOCK_LENGTH
from pd_vn_transgear_collar_flat_pin_spec import LENGTH_LIMITS_MM as FLAT_PIN_LENGTH_LIMITS
from pd_vn_transgear_collar_flat_pin_spec import PRESS_HOLE_BAND as FLAT_PIN_HOLE_BAND
from pd_vn_transgear_collar_flat_pin_spec import PRESS_HOLE_DIA as FLAT_PIN_HOLE_DIA
from pd_transgear_knob_shaft_spec import (
    CORE_DIA,
    CORE_DIA_BAND,
    CORE_FIT_CLEARANCE,
    CORE_FLAT_BAND,
    CORE_FLAT_FIT_AIR,
    CORE_FLAT_FROM_AXIS,
    CORE_TOTAL_RUNOUT,
    CORE_FRONT_FROM_F,
    CORE_FRONT_FROM_F_PLACES,
    CORE_ACTIVE_LENGTH_MIN,
    FRONT_RELIEF_DIA_MAX,
    FRONT_RELIEF_WIDTH_MAX,
    FRONT_RELIEF_TOTAL_RUNOUT,
    FRONT_CORNER_RADIUS_MAX,
    END_FLOAT,
    END_FLOAT_SET_TOL,
    ENGAGEMENT_FLOOR_D,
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
from pd_transgear_thumbnut_spec import FLANGE_DIA as NUT_FLANGE_DIA
from pd_transgear_thumbnut_spec import FLANGE_DIA_PLACES as NUT_FLANGE_DIA_PLACES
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

# --- Existing body: fitted rear-face reaction, unchanged wheel-seat station --
# .243 is the authored set length (owner/Main ruling; FR and MG planes key on
# it), not the .244 snap of F - SEAT_FACE_Z (6.1891). The collar is faced to
# fit; the assembly seats the model's rear on F and leaves the 0.0169
# remainder as air at its front (build_pd_paper_drive_assembly
# .KNOB_COLLAR_FRONT_GAP).
SET_NOMINAL = 6.1722  # .243
SEAT_MIN_FROM_F = 3.8862  # .153
SEAT_MAX_FROM_F = 6.8834  # .271
LENGTH = SET_NOMINAL  # REF fitted nominal; never a title-block band
LENGTH_FITTED_MIN = SEAT_MIN_FROM_F
LENGTH_FITTED_MAX = SEAT_MAX_FROM_F
LENGTH_PLACES = 3
BODY_BLANK_LENGTH_MIN = 7.4168  # .292
OD = SEAT_SPIGOT_DIA  # the crank spigot's seat, printed .689
OD_PLACES = 3
# The removables swap between shafts: the crank spigot's maximum keeps the
# #25 plates wrapping a T12 clear of this seat: the shared +.000/-.004.
OD_BAND = SPIGOT_DIA_BAND

# --- Pilot on the front face, through the wheel's bore (ruling 5) ------------
# .39 at the title block's .XX row (Codjiflo, #2148; rule 4): the pilot only
# clears the wheel's drilled bore, and that row serves both limits.  Its
# maximum (.40) keeps radial air in the bore; its minimum (.38) still
# leaves the pilot wall over the .080 target and the thumbnut's seat a wide
# annulus outside its countersink (the checks below).
PILOT_DIA = 9.906  # .39
PILOT_DIA_PLACES = 2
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
# (Pedro, 2026-11-29), option A: the pilot's root is undercut Ø.360 X .06
# with the P1 1/16 blade, its floor corner at the seat face R.005 MAX (the
# blade's corner; MHA-PD-28's shoulder-root precedent), so the corner ends
# inside the pilot's least radius, under any wheel bore edge.  Ø.360 at
# three places (title block ±.005): at the .XX row's ±.01 the pilot wall over
# the bore falls under the .080 target and the corner reaches the pilot's
# least radius.  The width at two places (±.01) leaves the wheel's bore a
# full pilot behind it.  The undercut's other corner, at the pilot step,
# seats nothing: the blade leaves it sharp, the title block's R.040 its cap.
# The flat-pin hole's wall now runs to this corner (RV-06, re-declared).
UNDERCUT_DIA = 9.144  # .360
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
UNDERCUT_CORNER_R_MAX = 0.127  # .005 MAX
UNDERCUT_CORNER_R_PLACES = 3

# --- Round bore over the D-core (#2409) --------------------------------------
# Drilled, and its mate made to it (owner ruling 2026-11-24, fit audit
# question 7; owner, 2026-11-23: "can the holes not be reamed in the first
# place").  #11 DRILL THRU at the title block's DRILLED HOLES row; the knob
# shaft's D-core is then turned to slide in THIS bore by hand with no shake
# (MHA-PD-08 note 2), so no reamer and no gauge is bought for it.  No flat is
# cut in the bore: the MHA-PD-VN-70 pin's crest (below) is the drive flat.
# BORE_DIA_BAND is an ANALYSIS band, never printed as limits: what the drill
# is expected to cut, the row's plus allowance over the drill's size.
BORE_DRILL = "#11"
BORE_DIA = 4.8514  # .191, the #11 drill
BORE_DIA_BAND = (drilled_oversize_mm(unit=UNIT), 0.0)  # +.004/-.000
BORE_DIA_PLACES = 3
if not math.isclose(BORE_DIA, CORE_DIA, abs_tol=1e-9) or not math.isclose(
    max(CORE_DIA_BAND) + min(CORE_FIT_CLEARANCE), max(BORE_DIA_BAND), abs_tol=1e-9
):
    raise AssertionError(
        "MHA-PD-08's core analysis band is not this drilled bore's less its fit"
    )
_CORE_R_MIN = (CORE_DIA + min(CORE_DIA_BAND)) / 2.0
_BORE_R_MIN = (BORE_DIA + min(BORE_DIA_BAND)) / 2.0
_BORE_R_MAX = (BORE_DIA + max(BORE_DIA_BAND)) / 2.0
_CORE_FLAT_MIN = CORE_FLAT_FROM_AXIS + min(CORE_FLAT_BAND)
_CORE_FLAT_MAX = CORE_FLAT_FROM_AXIS + max(CORE_FLAT_BAND)
_CORE_FRONT_MIN = CORE_FRONT_FROM_F - printed_band_mm(CORE_FRONT_FROM_F_PLACES, unit=SHAFT_UNIT)
_CORE_FRONT_MAX = CORE_FRONT_FROM_F + printed_band_mm(CORE_FRONT_FROM_F_PLACES, unit=SHAFT_UNIT)
# The front mouth takes the title block's edge break.
BORE_EDGE_BREAK_MAX = max(edge_break_radius_mm(unit=UNIT), edge_break_chamfer_mm(unit=UNIT))
# The rear mouth: a 45° break of radial leg REAR_BREAK about the bore axis,
# cut after the rear is faced at assembly, through the pressed flat pin with
# it (collar and pin are one permanent pair): it lifts the pin's crest corner
# clear of the shaft's root corner at F (rule 21; FLAT_PIN_CREST_CORNER_AIR_MIN).
# Three places at the title block's row (machinist review r1: the former
# ±.002 printed no necessity): the least leg still cuts the crest back over
# the whole root corner and the largest ends inside the widest neck (both
# asserted below).
REAR_BREAK = 0.2032  # .008
REAR_BREAK_PLACES = 3
REAR_BREAK_TOL = printed_band_mm(REAR_BREAK_PLACES, unit=UNIT)  # title block, ±.005
REAR_BREAK_LIMITS = (REAR_BREAK - REAR_BREAK_TOL, REAR_BREAK + REAR_BREAK_TOL)
REAR_BREAK_ANGLE_DEG = 45.0  # from the axis, at the title block's angular row
REAR_BREAK_ANGLE_LIMITS = (
    REAR_BREAK_ANGLE_DEG - angular_band_deg(unit=UNIT),
    REAR_BREAK_ANGLE_DEG + angular_band_deg(unit=UNIT),
)
# How far the break runs along the bore from the rear face: widest, steepest.
REAR_BREAK_DEPTH_MAX = max(REAR_BREAK_LIMITS) / math.tan(
    math.radians(min(REAR_BREAK_ANGLE_LIMITS))
)


def rear_break_radius(depth: float, bore_r: float, leg: float, angle_deg: float) -> float:
    """Radius of the rear break's cone ``depth`` in from the rear face: the
    bore edge plus the leg at the face, closing at ``angle_deg`` to the axis."""
    return bore_r + leg - depth * math.tan(math.radians(angle_deg))


def circle_overlap_area(r1: float, r2: float, distance: float) -> float:
    """Area common to two circles whose centres lie ``distance`` apart."""
    if distance >= r1 + r2:
        return 0.0
    if distance <= abs(r1 - r2):
        return math.pi * min(r1, r2) ** 2
    d2, a2, b2 = distance**2, r1**2, r2**2
    return (
        a2 * math.acos((d2 + a2 - b2) / (2.0 * distance * r1))
        + b2 * math.acos((d2 + b2 - a2) / (2.0 * distance * r2))
        - 0.5 * math.sqrt(
            (-distance + r1 + r2)
            * (distance + r1 - r2)
            * (distance - r1 + r2)
            * (distance + r1 + r2)
        )
    )


def cone_cylinder_volume(
    face_r: float, depth: float, cylinder_r: float, distance: float, steps: int = 64
) -> float:
    """Volume common, over ``depth`` in from a face, to a 45° cone narrowing
    from ``face_r`` at that face and a cylinder of ``cylinder_r`` parallel to
    the cone's axis ``distance`` from it (Simpson's rule)."""
    step = depth / steps
    return step / 3.0 * sum(
        (1 if i in (0, steps) else 4 if i % 2 else 2)
        * circle_overlap_area(max(face_r - i * step, 0.0), cylinder_r, distance)
        for i in range(steps + 1)
    )


# The largest radial float of the round bore on the plain core: half the
# widest clearance the core's by-hand fit leaves in the actual bore (the core
# follows the bore, so the two analysis bands are never stacked).
ROUND_FIT_FLOAT_MAX = max(CORE_FIT_CLEARANCE) / 2.0
# The rear mouth seats on F over the shaft's neck and its root corner (the
# neck's largest radius plus its largest corner, .0815): spend both turned
# surfaces' runout and the whole float, no common-axis credit.
_ROOT_CORNER_REACH_MAX = (
    FRONT_RELIEF_DIA_MAX / 2.0 + FRONT_CORNER_RADIUS_MAX
    + (CORE_TOTAL_RUNOUT + FRONT_RELIEF_TOTAL_RUNOUT) / 2.0 + ROUND_FIT_FLOAT_MAX
)
ROOT_CORNER_BORE_AIR_MIN = _BORE_R_MIN - _ROOT_CORNER_REACH_MAX
# The F face lies behind the core's support.  The bore bears on the core from
# the neck's end, or from the rear break's end where that lies further
# forward, to the core's front (the bore runs on through the shortest pilot
# past it).  The deepest break ends inside the widest neck (both asserted
# below), so the shortest support and its largest distance from F are the
# widest neck's.  Bound the bore's axis at both ends of that support, then
# extrapolate to F; spend the core runout at BOTH sections.
BORE_SUPPORT_LENGTH_MIN = CORE_ACTIVE_LENGTH_MIN
BORE_SUPPORT_TO_F_MAX = FRONT_RELIEF_WIDTH_MAX
BORE_AXIS_AT_F_FROM_JOURNAL_MAX = (
    ROUND_FIT_FLOAT_MAX + CORE_TOTAL_RUNOUT / 2.0
) * (1.0 + 2.0 * BORE_SUPPORT_TO_F_MAX / BORE_SUPPORT_LENGTH_MIN)
FRONT_BEARING_INNER_RADIUS_MAX = (
    _BORE_R_MAX + max(REAR_BREAK_LIMITS) + BORE_AXIS_AT_F_FROM_JOURNAL_MAX
    + TOOTH_SPACE_RUNOUT_TIR_MM / 2.0
)
FRONT_BEARING_AREA_MIN = min(
    gear_bearing_area_lower(profile, FRONT_BEARING_INNER_RADIUS_MAX)
    for profile in manufactured_profiles()
)

# --- Drive-pin holes: reamed THROUGH for the MHA-PD-VN-54 press (the crank's twin) -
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
#   wheel's bore has .003 to .015 radial air round the pilot
#   (PILOT_BORE_CLEARANCE), wider than the shift.  What bounds it is the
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

# --- The drive flat: the MHA-PD-VN-70 dowel's crest (#2409) ------------------
# A 1/16 x 3/16 unhardened stainless dowel pressed parallel to the axis into a
# blind .0615 reamed hole on local -Y (the former D-flat side, so the
# assembly's clocking is unchanged).  The dowel is the hole's gauge (it does
# not enter by hand), so the hole prints no band; FLAT_PIN_HOLE_BAND is the
# ANALYSIS band the walls charge.  The hole is reamed blind from the rear
# face into the supplied body to a full-diameter floor FLAT_PIN_FLOOR behind
# the front (seat) face; the floor prints at two places (.XX, ±.01): over its
# band the drill point stays in the body, the hole's wall to the pilot
# shoulder stays over the .060 floor (note 5) and the pin keeps its
# engagement on the core (asserted below),
# so the floor needs no tighter row and no function words.  The pin is
# pressed to that floor and its
# crest, the surface nearest the axis, stands inside the bore over the core's
# D-flat.  Facing the rear to fit faces the pin flush with it, and the rear
# break then cuts its crest corner: collar and pin are one permanent pair
# (rule 16), named so at the pin hole's callout.
FLAT_PIN_NUMBER = "MHA-PD-VN-70"
FLAT_PIN_HOLE_PLACES = 4
# The shop row for a reamed hole's location, no fit route: the shaft's flat is
# milled last to this collar's own crest (MHA-PD-08 note 2), wherever in the
# band the centre lands.  The band stays ±.002 (machinist review r1 asked for
# the title block's ±.005): at ±.005, before the reading bias below, the
# lowest crest leaves the #8-32 stud .0001 of air, the pin drives on the
# flat's edge (margin -.0010) and the hole's wall to the pilot shoulder
# falls to .0743; at ±.002 with the bias charged (D6) they are .0019, .0060
# and .0752 (that wall taken to the pilot's own shoulder, before the
# 2026-11-29 undercut brought it to .0687).  The callout prints the first as its one reason
# (FLAT_PIN_HOLE_CALLOUT).
FLAT_PIN_CENTRE = 2.9972  # .118 from the bore axis, along local -Y
FLAT_PIN_CENTRE_TOL = 0.0508  # ±.002
FLAT_PIN_CENTRE_PLACES = 3
FLAT_PIN_FLOOR = 2.032  # .08 behind the front face
FLAT_PIN_FLOOR_PLACES = 2
_FLOOR_LO, _FLOOR_HI = printed_deviations(FLAT_PIN_FLOOR, FLAT_PIN_FLOOR_PLACES, unit=UNIT)
FLAT_PIN_FLOOR_LIMITS = (FLAT_PIN_FLOOR + _FLOOR_LO, FLAT_PIN_FLOOR + _FLOOR_HI)
# The pin as modelled: the catalogue length, faced flush with the model's
# nominal fitted rear face when it would stand past it.
FLAT_PIN_LENGTH = min(FLAT_PIN_STOCK_LENGTH, LENGTH - FLAT_PIN_FLOOR)
# The traveler reads the centre by miking over two set pins that stand loose
# in their holes and up to .0002 under their marked sizes, so a reading can
# sit up to FLAT_PIN_CENTRE_READ_BIAS off the true centre, and re-seating the
# pins does not remove it.  The traveler accepts the printed .116-.120 as
# read; every worst case here charges the true centre that band widened by
# the bias each side (delegated ruling 2026-11-24 (Main), D6, following the
# owner's 2026-11-01 thin-wall ruling; owner review on #2144,
# https://github.com/pedropaulovc/harmonic-analyzer/issues/2144#issuecomment-7139937225).
# The shoulder wall this leaves, FLAT_PIN_SHOULDER_WALL_WORST, is declared
# at FLAT_PIN_SHOULDER_WALL_ACCEPTED under the .080 target (RV-06).  Check
# register: cad/config/checks/pd-transgear-drive-collar-spec.yaml.
FLAT_PIN_CENTRE_READ_BIAS = 0.03048  # .0012
_FLAT_PIN_CENTRE_LIMITS = (
    FLAT_PIN_CENTRE - FLAT_PIN_CENTRE_TOL - FLAT_PIN_CENTRE_READ_BIAS,
    FLAT_PIN_CENTRE + FLAT_PIN_CENTRE_TOL + FLAT_PIN_CENTRE_READ_BIAS,
)
_FLAT_PIN_R_LIMITS = (min(FLAT_PIN_DIA_LIMITS) / 2.0, max(FLAT_PIN_DIA_LIMITS) / 2.0)
_FLAT_PIN_HOLE_R_MAX = (FLAT_PIN_HOLE_DIA + max(FLAT_PIN_HOLE_BAND)) / 2.0
_FLAT_PIN_HOLE_OUTER_R_MAX = max(_FLAT_PIN_CENTRE_LIMITS) + _FLAT_PIN_HOLE_R_MAX
# The pressed pin sits on the hole's axis: its crest is centre less radius.
FLAT_PIN_CREST_LIMITS = (
    min(_FLAT_PIN_CENTRE_LIMITS) - max(_FLAT_PIN_R_LIMITS),
    max(_FLAT_PIN_CENTRE_LIMITS) - min(_FLAT_PIN_R_LIMITS),
)  # .0835 .. .0900, the reading bias charged
# Radial air from the crest to the core's flat, the core centred in the bore:
# what the flat's trial fit leaves (the collar with its pin pressed slides on
# by hand), not a stack of two printed bands.  MHA-PD-08's flat analysis band
# is this collar's crest less that air.
FLAT_PIN_CREST_CLEARANCE = CORE_FLAT_FIT_AIR
if not (
    math.isclose(
        _CORE_FLAT_MIN,
        min(FLAT_PIN_CREST_LIMITS) - max(CORE_FLAT_FIT_AIR),
        abs_tol=1e-9,
    )
    and math.isclose(
        _CORE_FLAT_MAX,
        max(FLAT_PIN_CREST_LIMITS) - min(CORE_FLAT_FIT_AIR),
        abs_tol=1e-9,
    )
):
    raise AssertionError(
        "MHA-PD-08's flat analysis band is not this crest's less its fitted air"
    )
# The #8-32 stud's largest blank passes the lowest crest.
STUD_FLAT_PIN_AIR = min(FLAT_PIN_CREST_LIMITS) - max(THREAD_BLANK_LIMITS) / 2.0
# More than half the pin lies in the hole: the bore cannot release it.
FLAT_PIN_RETAINED_MARGIN = min(_FLAT_PIN_CENTRE_LIMITS) - _BORE_R_MAX
# The pin's rear end, deepest floor and longest pin, inside the supplied body
# blank: the rear-face fit faces the pin with the body.
FLAT_PIN_REAR_MAX = max(FLAT_PIN_FLOOR_LIMITS) + max(FLAT_PIN_LENGTH_LIMITS)
FLAT_PIN_BLANK_INSET_MIN = BODY_BLANK_LENGTH_MIN - FLAT_PIN_REAR_MAX
# The reamer's pilot, a #53 drill, runs its full diameter FLAT_PIN_PILOT_LEAD
# past the reamer's end so the reamer's bevel never meets the drill's point
# (the traveler's Op 180), and the reamer's end may sit at the full-diameter
# floor itself (its bevel taken at none).  So the hole's deepest full
# diameter stands FLAT_PIN_DRILL_STATION_MIN from the front face, at the
# shallowest floor less that lead, and the drill's 118-degree point lies
# ahead of it; it stays in the body, behind the front face.  The drill's cut
# is charged at the reamed hole's largest radius: a drill that cut more than
# the reamer would leave the hole open to the pin, which note 3's press
# (the pin is the gauge) refuses.  Traveler review 2026-11-25 on #3569: the
# floor alone, with the point drawn from it, missed the lead.
FLAT_PIN_PILOT_DRILL = "#53"
FLAT_PIN_PILOT_LEAD = 0.127  # .005
FLAT_PIN_DRILL_STATION_MIN = min(FLAT_PIN_FLOOR_LIMITS) - FLAT_PIN_PILOT_LEAD
FLAT_PIN_DRILL_POINT = _FLAT_PIN_HOLE_R_MAX / math.tan(math.radians(59.0))
FLAT_PIN_DRILL_TIP_MIN = FLAT_PIN_DRILL_STATION_MIN - FLAT_PIN_DRILL_POINT
# Within FRONT_CORNER_RADIUS_MAX of F the shaft's root corner reaches
# _ROOT_CORNER_REACH_MAX.  There the rear break has cut the pin's crest back
# to at least its cone's radius at that depth (its smallest leg at its
# steepest angle), so the metal nearest the axis is the larger of the crest
# and that cone.
FLAT_PIN_CREST_CORNER_AIR_MIN = max(
    min(FLAT_PIN_CREST_LIMITS),
    rear_break_radius(
        FRONT_CORNER_RADIUS_MAX,
        _BORE_R_MIN,
        min(REAR_BREAK_LIMITS),
        max(REAR_BREAK_ANGLE_LIMITS),
    ),
) - _ROOT_CORNER_REACH_MAX
# How deep from F the break removes the crest: the cone's widest reach down
# to the lowest crest, at its shallowest angle.  The pin bears on the flat
# only behind it.
FLAT_PIN_CREST_RELIEF_MAX = (
    _BORE_R_MAX + max(REAR_BREAK_LIMITS) - min(FLAT_PIN_CREST_LIMITS)
) / math.tan(math.radians(min(REAR_BREAK_ANGLE_LIMITS)))


def flat_pin_core_engagement(
    body_length: float, floor: float, pin_length: float, core_front: float
) -> float:
    """Axial length of the pressed pin on the shaft's D-core, the collar's
    rear face seated on F ``body_length`` behind its front face: the pin runs
    ``body_length - floor`` forward of F back to its rear end, faced flush
    with the rear face where it would stand past it and its crest relieved by
    the rear break; the core runs from the neck's widest end to
    ``core_front``."""
    pin_front = body_length - floor
    pin_rear = max(pin_front - pin_length, 0.0)
    return min(pin_front, core_front) - max(
        pin_rear, FLAT_PIN_CREST_RELIEF_MAX, FRONT_RELIEF_WIDTH_MAX
    )


# Affine terms under min/max: concave over the box, so its corners bound it.
FLAT_PIN_CORE_ENGAGEMENT_MIN = min(
    flat_pin_core_engagement(length, floor, pin, front)
    for length in (LENGTH_FITTED_MIN, LENGTH_FITTED_MAX)
    for floor in FLAT_PIN_FLOOR_LIMITS
    for pin in FLAT_PIN_LENGTH_LIMITS
    for front in (_CORE_FRONT_MIN, _CORE_FRONT_MAX)
)


def flat_pin_play_deg(centre: float, pin_r: float, core_flat: float) -> float:
    """Turn of the shaft, either way from square, until its flat meets the
    round pin: cos(theta) = (flat + pin radius) / pin centre."""
    return math.degrees(math.acos((core_flat + pin_r) / centre))


# The fit by feel needs room to land in (rule 4: no fit range under .001),
# and never leaves the crest in the flat.
if min(FLAT_PIN_CREST_CLEARANCE) < 0.0 or (
    max(FLAT_PIN_CREST_CLEARANCE) - min(FLAT_PIN_CREST_CLEARANCE) < 0.0254 - 1e-9
):
    raise AssertionError(
        "MHA-PD-22: the flat's fitted crest air is negative or under .001 wide"
    )
# Lost motion, stated not gated: the knob is chain-driven and the paper feeds
# one way while the crank turns.  Delegated accept RV-04 in the registry row.
# The flat's loose side carries no limit (D10, owner question Q4: MHA-PD-08
# RV-07): a flat cut deeper than the fit only adds play, and the 17.2° cap
# below is reached at about .0051 of air.
# With the flat fitted to the crest the play follows the fitted air alone:
# cos(theta) = 1 - air / centre, widest at the nearest centre.
FLAT_PIN_PLAY_DEG = (
    flat_pin_play_deg(
        max(_FLAT_PIN_CENTRE_LIMITS),
        0.0,
        max(_FLAT_PIN_CENTRE_LIMITS) - min(FLAT_PIN_CREST_CLEARANCE),
    ),
    flat_pin_play_deg(
        min(_FLAT_PIN_CENTRE_LIMITS),
        0.0,
        min(_FLAT_PIN_CENTRE_LIMITS) - max(FLAT_PIN_CREST_CLEARANCE),
    ),
)
# RV-04 accepted ±17° when the flat carried a printed band; the fitted flat
# must never give more.
FLAT_PIN_PLAY_ACCEPTED_DEG = 17.2
if max(FLAT_PIN_PLAY_DEG) > FLAT_PIN_PLAY_ACCEPTED_DEG:
    raise AssertionError(
        "MHA-PD-22: the fitted flat gives more lost motion than RV-04 accepted"
    )
# At the widest play the contact still lands on the flat, short of its edge.
FLAT_PIN_CONTACT_EDGE_MARGIN = math.sqrt(_CORE_R_MIN**2 - _CORE_FLAT_MAX**2) - (
    max(_FLAT_PIN_CENTRE_LIMITS) * math.sin(math.radians(max(FLAT_PIN_PLAY_DEG)))
)
# Reversal lost motion at the knob, both ways at the widest play.  The paper
# travel it costs (through 15:150 and the feed pinion on the rack) is RV-04's,
# whose figures the collar tests derive from paper_drive_geom: importing that
# chain here would key this part's build on the paper-drive stock modules.
KNOB_REVERSAL_PLAY_DEG = 2.0 * max(FLAT_PIN_PLAY_DEG)

# --- The native features' marked dimensions --------------------------------
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BodyProfile": {"CollarDia", "CollarLength", "PilotDia", "PilotLength"},
    "BoreProfile": {"BoreDia"},
    "PinHoleProfile": {"PinPosDia", "PinPosY", "PinNegY"},
    "FlatPinProfile": {"FlatPinDia", "FlatPinCentre", "FlatPinFloor"},
    "RearBreakProfile": {"RearBreak"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BodyProfile": {
        "CollarDia": OD_PLACES,
        "CollarLength": LENGTH_PLACES,
        "PilotDia": PILOT_DIA_PLACES,
        "PilotLength": PILOT_LENGTH_PLACES,
    },
    "BoreProfile": {"BoreDia": BORE_DIA_PLACES},
    "PinHoleProfile": {
        "PinPosDia": PIN_HOLE_PLACES,
        "PinPosY": PIN_OFFSET_PLACES,
        "PinNegY": PIN_OFFSET_PLACES,
    },
    "FlatPinProfile": {
        "FlatPinDia": FLAT_PIN_HOLE_PLACES,
        "FlatPinCentre": FLAT_PIN_CENTRE_PLACES,
        "FlatPinFloor": FLAT_PIN_FLOOR_PLACES,
    },
    "RearBreakProfile": {"RearBreak": REAR_BREAK_PLACES},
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
# The round bore meets the full pilot-wall target.
PILOT_WALL = (PILOT_DIA - BORE_DIA) / 2.0
PILOT_WALL_WORST = floor_inch(
    (PILOT_DIA + min(PILOT_DIA_BAND) - (BORE_DIA + max(BORE_DIA_BAND))) / 2.0
)
# Bore to each retained wheel drive-pin hole.
BORE_PIN_WALL = PIN_CIRCLE_RADIUS - PIN_HOLE_DIA / 2.0 - BORE_DIA / 2.0
BORE_PIN_WALL_WORST = (
    PIN_CIRCLE_RADIUS
    - PIN_CENTRE_SHIFT_MAX
    - _PIN_HOLE_R_MAX
    - (BORE_DIA + max(BORE_DIA_BAND)) / 2.0
)
# The flat-pin hole on local -Y and the -Y drive-pin hole share a radius
# line: the web between them at the worst centres and largest holes.  Under
# the target, over the floor: RV-03 in the registry row, printed as note 2.
FLAT_PIN_WEB_WORST = floor_inch(
    PIN_CIRCLE_RADIUS
    - PIN_CENTRE_SHIFT_MAX
    - _PIN_HOLE_R_MAX
    - _FLAT_PIN_HOLE_OUTER_R_MAX
)
# Flat-pin hole to the body O.D.
FLAT_PIN_OD_WALL_WORST = _OD_R_MIN - _FLAT_PIN_HOLE_OUTER_R_MAX
# The hole lies inside the pilot's footprint, so the metal between its
# deepest end and the pilot undercut's root (its floor on the front face)
# is a wall across the corner, not a depth.  In the plane through both
# axes, at the smallest undercut floor and the farthest centre, it runs
# from that corner to the nearest point of the hole's end: the drill's
# full-diameter corner at FLAT_PIN_DRILL_STATION_MIN or its 118-degree
# point beyond.  The hole breaking into the bore is the intended crest,
# not a wall.
_PILOT_R_MIN = (PILOT_DIA + min(PILOT_DIA_BAND)) / 2.0


def _distance_to_segment(
    point: tuple[float, float], start: tuple[float, float], end: tuple[float, float]
) -> float:
    """The least distance from ``point`` to the segment ``start``-``end``."""
    along = (end[0] - start[0], end[1] - start[1])
    t = (
        (point[0] - start[0]) * along[0] + (point[1] - start[1]) * along[1]
    ) / (along[0] ** 2 + along[1] ** 2)
    t = min(1.0, max(0.0, t))
    return math.dist(point, (start[0] + t * along[0], start[1] + t * along[1]))


# (radius from the hole's axis, depth behind the front face): the
# undercut's root at the seat face, its smallest floor (the corner's round
# only adds metal).
_SHOULDER_CORNER = (min(UNDERCUT_R_LIMITS) - max(_FLAT_PIN_CENTRE_LIMITS), 0.0)
FLAT_PIN_SHOULDER_WALL_WORST = _distance_to_segment(
    _SHOULDER_CORNER,
    (_FLAT_PIN_HOLE_R_MAX, FLAT_PIN_DRILL_STATION_MIN),
    (0.0, FLAT_PIN_DRILL_TIP_MIN),
)  # .0687
# Under the .080 target, over the .060 floor: printed as note SHOULDER_NOTE
# (rule 20) and declared as registry exception RV-06, accepted at .068 MIN
# by owner ruling (Pedro, 2026-11-29, option A: the pilot-root undercut
# for the MHA-PD-09 wheel's seat).  It supersedes delegated ruling
# 2026-11-25 (Main)'s .075, taken to the pilot's own shoulder before the
# undercut; that ruling had superseded D6's .0796, taken at the reamed
# floor's edge (the #53 pilot runs full diameter .005 past the floor).  No
# deeper floor escapes it: the pin's rear end would leave the supplied body
# (FLAT_PIN_BLANK_INSET_MIN).  The printed MIN never falls under what RV-06
# declares.
FLAT_PIN_SHOULDER_WALL_ACCEPTED = 1.7272  # .068
FLAT_PIN_SHOULDER_WALL_PRINTED = floor_inch(FLAT_PIN_SHOULDER_WALL_WORST)
# The holes run through the body beside the pilot, never into it.
PIN_HOLE_INNER_R_MIN = PIN_CIRCLE_RADIUS - PIN_CENTRE_SHIFT_MAX - _PIN_HOLE_R_MAX
PILOT_R_MAX = (PILOT_DIA + max(PILOT_DIA_BAND)) / 2.0
# The undercut's floor over the bore: the smallest floor, the largest bore.
# It reads the .080 target itself at that worst case (.3550 less .1950,
# halved), so it prints no MIN (rule 20); its check is the floor's, .020 of
# margin, since a check at the target would pass by nothing.
UNDERCUT_WALL_WORST = min(UNDERCUT_R_LIMITS) - _BORE_R_MAX
# The undercut's root corner, at its largest floor and largest radius, ends
# inside the pilot's least radius, where the wheel's bore edge stands at
# worst, by at least the shop's .001 size reading: no wheel bore edge
# reaches it.
UNDERCUT_CORNER_REACH_MAX = max(UNDERCUT_R_LIMITS) + UNDERCUT_CORNER_R_MAX
UNDERCUT_CORNER_MARGIN = _PILOT_R_MIN - UNDERCUT_CORNER_REACH_MAX  # .0025

# --- Fits ------------------------------------------------------------------------
# Diametral sliding clearance of the round bore on the core: the core is
# turned to this bore (MHA-PD-08 note 2), so it is the fit's own modelled
# result, never the difference of two printed bands.
BORE_CORE_CLEARANCE = CORE_FIT_CLEARANCE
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
# pilot's annulus outside its rear countersink, its flange covers the pilot
# all round, and the wheel is free under it by the proud.
_NUT_FLANGE_LO, _ = printed_deviations(NUT_FLANGE_DIA, NUT_FLANGE_DIA_PLACES, unit=NUT_UNIT)
NUT_PILOT_BEARING_WORST = (PILOT_DIA + min(PILOT_DIA_BAND) - NUT_CSK_DIA) / 2.0
NUT_FLANGE_OVER_PILOT_WORST = (
    NUT_FLANGE_DIA + _NUT_FLANGE_LO - (PILOT_DIA + max(PILOT_DIA_BAND))
) / 2.0
KNOB_FLOAT_RANGE = PILOT_PROUD_RANGE


# --- Drive pins pressed through to a stop (MHA-PD-VN-54) ------------------------------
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
DOWEL_NUMBER = "MHA-PD-VN-54"
SPROCKET_NUMBER = "MHA-PD-09"

# --- Fitted axial reaction -------------------------------------------------
# With the rear face seated on the actual gear shoulder, body length IS the
# front wheel seat's distance from F. No front pin or unreacted axial gap.
BODY_REAR_FACE_FROM_F = 0.0
BODY_LENGTH_CALLOUT = (
    f"FITTED {inch_text(LENGTH_FITTED_MIN, 3)}-{inch_text(LENGTH_FITTED_MAX, 3)}\n"
    f"REAR FACE TO FIT, SEATED ON {SHAFT_SEAT_FACE}"
)
BODY_FACE_PHRASE = (
    f"FACE THE COLLAR REAR WITH THE REAR FACE SEATED ON THE {SHAFT_SEAT_FACE} "
    "UNTIL THE KNOB-WHEEL FRONT MEETS THE CHAIN SETTING"
)

for _ok, _what in (
    (
        math.isclose(DRIVE_PIN_COLLAR_RIM, SEAT_SPIGOT_RIM, abs_tol=1e-9),
        "the collar rim is not the seat interface's rim",
    ),
    (DRIVE_PIN_COLLAR_RIM_WORST > 0.0, "the drive-pin holes break out of the rim"),
    (PILOT_WALL_WORST >= WALL_FLOOR, "pilot wall under the floor"),
    (UNDERCUT_WALL_WORST >= WALL_FLOOR, "the undercut's floor wall under the floor"),
    (
        UNDERCUT_CORNER_MARGIN >= 0.0254 - 1e-9,
        "MHA-PD-09's bore edge lands on the undercut's root corner",
    ),
    (
        UNDERCUT_WIDTH_MAX < THINNEST_PLATE,
        "the undercut leaves MHA-PD-09's bore no pilot to ride",
    ),
    (STUD_FLAT_PIN_AIR > 0.0, "the round stud cannot pass the flat pin's crest"),
    (FLAT_PIN_RETAINED_MARGIN > 0.0, "the bore releases the flat pin"),
    (FLAT_PIN_BLANK_INSET_MIN >= 0.0, "the flat pin stands out of the supplied body"),
    (FLAT_PIN_DRILL_TIP_MIN > 0.0, "the flat-pin hole's drill point leaves the body"),
    (FLAT_PIN_CORE_ENGAGEMENT_MIN > 0.0, "the flat pin misses the shaft's D-core"),
    (FLAT_PIN_CONTACT_EDGE_MARGIN > 0.0, "the flat pin drives on the flat's edge"),
    (FLAT_PIN_WEB_WORST >= WALL_FLOOR, "flat-pin hole to drive-pin hole under the floor"),
    (FLAT_PIN_OD_WALL_WORST >= WALL_TARGET_MM, "flat-pin hole to the O.D. under the target"),
    (
        FLAT_PIN_SHOULDER_WALL_PRINTED >= FLAT_PIN_SHOULDER_WALL_ACCEPTED - 1e-9
        and FLAT_PIN_SHOULDER_WALL_WORST >= WALL_FLOOR,
        "the flat-pin hole's wall to the pilot undercut under RV-06's declared value",
    ),
    (FRONT_BEARING_AREA_MIN > 0.0, "the collar rear face has no actual gear support"),
    (ROOT_CORNER_BORE_AIR_MIN > 0.0, "the rear bore mouth does not clear the root corner"),
    (
        REAR_BREAK_DEPTH_MAX <= FRONT_RELIEF_WIDTH_MAX,
        "the rear mouth's break ends past the widest neck: recompute the bore's support",
    ),
    (
        FLAT_PIN_CREST_CORNER_AIR_MIN > 0.0,
        "the flat pin's crest rides the shaft's root corner at F",
    ),
    (
        LENGTH_FITTED_MIN + PILOT_LENGTH_FITTED_MIN - BORE_EDGE_BREAK_MAX >= _CORE_FRONT_MAX,
        "the bore ends short of the core's front",
    ),
    (BORE_PIN_WALL_WORST >= WALL_FLOOR, "bore to drive-pin hole under the floor"),
    (PIN_HOLE_INNER_R_MIN > PILOT_R_MAX, "the drive-pin holes break into the pilot"),
    (
        min(BORE_CORE_CLEARANCE) > 0.0
        and max(BORE_CORE_CLEARANCE) - min(BORE_CORE_CLEARANCE) >= 0.0254 - 1e-9,
        "the core's fit by feel has no .001 to land in",
    ),
    (
        max(THREAD_BLANK_LIMITS) < BORE_DIA + min(BORE_DIA_BAND),
        "the #8-32 stud does not pass the drilled bore",
    ),
    (min(PILOT_BORE_CLEARANCE) > 0.0, "the pilot binds in the wheel bore"),
    (NUT_PILOT_BEARING_WORST > 0.0, "the thumbnut's countersink swallows the pilot"),
    (
        NUT_FLANGE_OVER_PILOT_WORST > 0.0,
        "the thumbnut's flange no longer covers the pilot",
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
# the bore is a named drill at DRILLED HOLES and names the mate that is made
# to it; the acceptance prints once, on MHA-PD-08 (the member made last, its
# note 2).  The reamed pin holes print the reamer's size and no band; their
# bought pins are their gauges (note REAM_NOTE, which both ream callouts
# link: machinist review r2 of the fit batch read it as unlinked).  Why each
# ream and tight band stays is the registry's, not the sheet's (owner ruling
# 2026-11-24): cad/config/necessity/pd-transgear-drive-collar.yaml.
RIM_NOTE, WEB_NOTE, REAM_NOTE, TRIAL_NOTE, SHOULDER_NOTE = 1, 2, 3, 4, 5
BORE_CALLOUT = f"{BORE_DRILL} DRILL THRU\n{SHAFT_NUMBER} D-CORE\nIS TURNED TO FIT"
# The dowels' reams: the linked gauge note, then the dowel and its fit.
PIN_HOLE_CALLOUT = (
    f"2X REAM THRU, SEE NOTE {REAM_NOTE}\nPRESS FIT, DOWEL {DOWEL_NUMBER}"
)
# The flat pin's press ream.  Rule 26 orders a hole callout size, process,
# depth, as the sheet's other two reams read: the process follows the size on
# its line, then the depth, a REF from the section's (nominal fitted) rear face
# (rule 26: a depth is never left to the view; REF because the rear is faced to
# fit after reaming).  The depth symbol marks it blind, to the floor the .XX
# station dimension places, which controls.  Under the size, two short rows
# (rule 7): its pin and fit, then the linked gauge note.  Why the ream and
# its centre's ±.002 are tight (the crest must pass the shaft's #8-32 stud,
# STUD_FLAT_PIN_AIR) is the necessity registry's N-02 and N-03.  That the
# pin is pressed for good, collar and pin one permanent pair (rule 16), is
# part note WEB_NOTE, beside its web.
FLAT_PIN_HOLE_DEPTH_REF = LENGTH - FLAT_PIN_FLOOR
FLAT_PIN_HOLE_SUFFIX = f" REAM <HOLE-DEPTH> ({inch_text(FLAT_PIN_HOLE_DEPTH_REF, 3)})"
FLAT_PIN_HOLE_CALLOUT = f"PRESS FIT, PIN {FLAT_PIN_NUMBER}\nSEE NOTE {REAM_NOTE}"
# The rear break prints its leg and angle on one line, then the mate it
# clears (rule 4) on two short rows under it; the clearance is the spec's
# assertion (FLAT_PIN_CREST_CORNER_AIR_MIN).
REAR_BREAK_SUFFIX = f" X {REAR_BREAK_ANGLE_DEG:g}°"
REAR_BREAK_CALLOUT = f"CLEARS {SHAFT_NUMBER}\nROOT CORNER"
# The overall, pilot front face to rear face, prints as a .XX reference.
OVERALL_LENGTH = LENGTH + PILOT_LENGTH
DRAWING_REFERENCE_PRECISION = 2
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW\nSCALE 2:1"

# Rear-face fit and pilot fit are actual assembly operations; the supplied
# body/pilot are deliberately long. The assembly prints these same phrases.
# The knob-wheel front face is set FIT_UP_OFFSET_TARGET forward of the crank
# wheel's front face, within FIT_UP_OFFSET_SET_TOL at setting (§13.2 procedure (4)).
# The band is read with a straightedge across both wheels and feelers, and a
# miss costs a facing cut or a new collar, so it takes what the chain plane's
# budget leaves (#2420): the re-check's band is the largest .001 band
# Tsubaki's ±1 admits in service (pd_paper_drive_assembly_steps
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
# The fitter may leave the knob-wheel seat anywhere from the rearward stop (the
# collar's rear face on F, seat = the collar length) to SEAT_MAX_FROM_F.  The
# nut seats on the pilot's faced front face (R9-70), the fitted pilot length
# in front of the seat.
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
# At the rearward stop the nut's seat stands in front of the core's step, so
# its thread runs only on full thread or over the relief, never onto the core
# or incomplete thread at the tool's exit.
NUT_CORE_STEP_AIR = LENGTH_FITTED_MIN + PILOT_LENGTH_FITTED_MIN - _CORE_FRONT_MAX
if NUT_CORE_STEP_AIR <= 0.0:
    raise AssertionError(
        f"MHA-PD-13 thumbnut / MHA-PD-08 core step: at the rearward stop the nut "
        f"seat {LENGTH_FITTED_MIN + PILOT_LENGTH_FITTED_MIN:.3f} reaches the core step "
        f"{_CORE_FRONT_MAX:.3f} ({NUT_CORE_STEP_AIR:+.3f})"
    )
# The actual #8-32 nut minor clears the relief at both printed corners.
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
        f"{BODY_FACE_PHRASE}: SET THE {KNOB_CONFIG} FRONT FACE "
        f"{FIT_UP_OFFSET_SET_TEXT} FORWARD OF THE {CRANK_CONFIG} FRONT FACE "
        "WITH THE ARM AND CRANK SHAFT PULLED FORWARD AND KNOB SHAFT PUSHED REARWARD. "
        "START LONG AND FACE THE REAR TO MOVE THE WHEEL REARWARD; KEEP THE REAR "
        f"FACE ON THE {SHAFT_SEAT_FACE}. FITTED BODY "
        f"{inch_text(LENGTH_FITTED_MIN, 3)}-{inch_text(LENGTH_FITTED_MAX, 3)}. "
        f"THE THUMBNUT SEATS ON THE PILOT, THE {KNOB_CONFIG} FREE UNDER IT. "
        f"STUD END PROUD OF THE THUMBNUT RIM: {STUD_CUT_PHRASE}.",
        width=FIT_UP_NOTE_WIDTH,
        break_on_hyphens=False,
    )
)

# The external drive-pin rim shortfall, note 1: minor exception RV-01 in
# cad/config/parts/pd-transgear-drive-collar.yaml (shared #25 sprocket-seat
# geometry, #2141; the owner's ruling at .019; the .018 the shop row now
# gives accepted with no band, D7).  The flat-pin hole to drive-pin hole
# web, note 2: minor exception RV-03 there (delegated ruling 2026-11-11
# (Main), #2409), advisory under rule 20.  Note 3: the
# three reamed holes print no band, their bought dowels are their gauges.
# Note 4, which both REF offsets link (rule 4: a location made to its mate):
# the drive-pin holes are located to the wheels' holes, the trial of the
# three wheels their acceptance (MHA-PD-00 tries them on).  Note 5: the
# wall from the flat-pin hole's end (its pilot drill's point) across to the
# pilot undercut's root, under the target: exception RV-06 (owner ruling
# (Pedro), 2026-11-29), advisory under
# rule 20; worded as a WALL so it is not read as the floor's depth.  The
# drawing appends the two fitted lengths as the next two notes with their
# assembly steps (draw_pd_transgear_drive_collar.FIT_NOTES).
DRAWING_NOTES = (
    f"{RIM_NOTE}. DRIVE-PIN HOLE TO COLLAR RIM "
    f"{inch_text(DRIVE_PIN_COLLAR_RIM_WORST, 3)} MIN.\n"
    f"{WEB_NOTE}. PERMANENT PIN {FLAT_PIN_NUMBER}: HOLE TO DRIVE-PIN HOLE "
    f"{inch_text(FLAT_PIN_WEB_WORST, 3)} MIN.\n"
    # A pin that enters by hand is a failed hole: the traveler (Ops 170,
    # 200) scraps the collar and MHA-PD-00 step 20 renews it (rule 25: the
    # sheet and its procedures agree; no bonded salvage, whose clearance no
    # print could bound).
    f"{REAM_NOTE}. PRESS FIT: THE PIN IS THE GAUGE; NONE ENTERS ITS HOLE BY HAND.\n"
    f"{TRIAL_NOTE}. LOCATE BY TRIAL: ALL 3 {SPROCKET_NUMBER} WHEELS DROP ON FREELY.\n"
    f"{SHOULDER_NOTE}. WALL FROM PIN {FLAT_PIN_NUMBER} HOLE TO PILOT UNDERCUT "
    f"{inch_text(FLAT_PIN_SHOULDER_WALL_PRINTED, 3)} MIN."
)
if max(map(len, DRAWING_NOTES.splitlines())) > FIT_UP_NOTE_WIDTH:
    raise AssertionError("a MHA-PD-22 sheet note runs past the notes block")
# The pilot-root undercut prints on one leader note in detail B, its tip on
# the floor at the seat face's corner: the size, then the seat corner's
# single limit (rule 16: a corner limit on a leader to the corner).
UNDERCUT_CALLOUT = (
    f"UNDERCUT \u00d8{inch_text(UNDERCUT_DIA, UNDERCUT_DIA_PLACES)} X "
    f"{inch_text(UNDERCUT_WIDTH, UNDERCUT_WIDTH_PLACES)}\n"
    f"R{inch_text(UNDERCUT_CORNER_R_MAX, UNDERCUT_CORNER_R_PLACES)} MAX AT SEAT FACE"
)

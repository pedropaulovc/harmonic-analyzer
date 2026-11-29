r"""Dimensional contract shared by ``build_dt_crank_pinion.py`` and
``draw_dt_crank_pinion.py``.

16T straight-spur pinion on the crankshaft meshing with the 64T crank-drive
gear (4:1 reduction). Features the outboard hub boss shown in ch. 12 p. 19
(``page002_img02``/``img06``) at the tooth root with a radial retention pin
(owner ruling D1 leaves the crankshaft end proud of the north face).

Under ``cad/docs/drawing-guidelines.md`` (rules 2, 3, 5, 7), machined sizes
(outside diameter, face width, bore, boss diameter, overall length, pin
station) are native model dimensions with their own precision and bands. The
tooth system stays in the gear-data block: stock base-tangent span controls
tooth thickness, while cutter inputs, circular pitch thickness, and root/depth
data print as REF.

Pure data with no SolidWorks/COM imports. ``test_dt_crank_pinion_drawing.py``
verifies offline that marked/toleranced model dimensions match the drawing keeps.
"""

from __future__ import annotations

import math

import _config
import cone_line
import _cone_axis_constants
import dt_crank_drive_gear_spec
import dt_crank_hub_geometry
from _fit_deviations import deviations
from _hole_spec import FRACTIONAL_DRILL_MM, HoleSpec
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import drilled_oversize_mm, printed_band_mm, printed_deviations
from dt_crank_drive_gear_spec import floor_inch_mm
from _surface_finish import SurfaceFinishControl
from stock_form_cutter import (
    StockFormProfile,
    template_for_teeth,
    translation_for_pitch_tooth_thickness,
    translation_for_tangent_span,
)


MM_PER_IN = 25.4
# #290: the registry row's drawing_unit (in) is this sheet's unit; the bands,
# places and callout text below are authored for it.
UNIT = drawing_unit("parts/dt-crank-pinion", _config.parts("dt-crank-pinion"))


def prints_exactly(value_mm: float, places: int, unit: str = UNIT) -> bool:
    """Whether ``value_mm`` sits on the ``places``-place grid of ``unit``."""
    shown = value_mm / (MM_PER_IN if unit == "in" else 1.0)
    return abs(shown - round(shown, places)) <= 1e-9


TEETH = 16
# Straight pinion uses the pair's standard normal-pitch system with a 14-16T
# form cutter (unlike the inclined 64T's virtual-tooth cutter).
DIAMETRAL_PITCH = dt_crank_drive_gear_spec.CUTTER_DIAMETRAL_PITCH
PRESSURE_ANGLE_DEG = dt_crank_drive_gear_spec.CUTTER_PRESSURE_ANGLE_DEG
DEDENDUM_FACTOR = dt_crank_drive_gear_spec.DEDENDUM_FACTOR
MODULE_MM = MM_PER_IN / DIAMETRAL_PITCH
PITCH_DIA = TEETH / DIAMETRAL_PITCH * MM_PER_IN
# Zero upper thickness deviation: the tight stack books the thickest accepted
# mate tooth and all axis/fit allowances.
TOOTH_THICKNESS_UPPER_DEVIATION = 0.000
TOOTH_THICKNESS_LOWER_DEVIATION = -0.020

# Normal and transverse sections coincide on a straight spur; cutter selection
# uses the physical tooth count.
CUTTER_TEMPLATE = template_for_teeth(TEETH, DIAMETRAL_PITCH, PRESSURE_ANGLE_DEG)
CUTTER_NUMBER = CUTTER_TEMPLATE.cutter_number
CUTTER_TEETH_RANGE = CUTTER_TEMPLATE.teeth_range

# Blank OD takes the title block's .XXX band (+/-.005 in; fit audit 2026-11-23,
# MHA-DT-10.outside_dia). The fixed-center mesh's nonbinding stack owns
# tip/root clearance.
OUTSIDE_DIA_TOLERANCE_MM = 0.127
OUTSIDE_DIA_PLACES = 3
# Same tooth-cutting setup runout as the 64T, indicated to this bore (process
# limit; no datum frame or general runout tolerance).
TOOTH_RUNOUT_TIR_MM = _config.fit("crank_mesh", "tooth_cutting_runout_tir_mm")
MESH_C2C_SLACK_MM = _config.fit("crank_mesh")["c2c_slack_mm"]
TIP_CLEARANCE_MM = (DEDENDUM_FACTOR - 1.0) * MODULE_MM

# Standard root placement uses the finite 14T cutter profile. Source thickness
# allocations map to exact stock tangent-span limits.
STOCK_TOOL_TRANSLATION_MM = PITCH_DIA / 2.0 - CUTTER_TEMPLATE.pitch_radius_mm
_PITCH_PROBE = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, STOCK_TOOL_TRANSLATION_MM
)
TRANSVERSE_CIRCULAR_TOOTH_THICKNESS = _PITCH_PROBE.pitch_tooth_thickness_mm
BASE_TANGENT_SPAN_TEETH = math.floor(TEETH * PRESSURE_ANGLE_DEG / 180.0 + 0.5)
BASE_TANGENT_SPAN_PLACES = 4
_SPAN_SCALE = 10**BASE_TANGENT_SPAN_PLACES
_RAW_TRANSLATIONS = tuple(
    translation_for_pitch_tooth_thickness(
        TEETH, CUTTER_TEMPLATE, TRANSVERSE_CIRCULAR_TOOTH_THICKNESS + deviation
    )
    for deviation in (
        TOOTH_THICKNESS_LOWER_DEVIATION, TOOTH_THICKNESS_UPPER_DEVIATION
    )
)
_RAW_SPANS = tuple(
    StockFormProfile(TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, value)
    .tangent_span_mm(BASE_TANGENT_SPAN_TEETH, normal_plane=True)
    for value in _RAW_TRANSLATIONS
)
BASE_TANGENT_SPAN_MM = _PITCH_PROBE.tangent_span_mm(
    BASE_TANGENT_SPAN_TEETH, normal_plane=True
)
# Round both limits up onto the printed inch grid: lower limit inward to keep
# minimum thickness, upper limit outward so the modeled nominal (zero upper
# deviation) stays inside the printed band.
BASE_TANGENT_SPAN_LIMITS_MM = tuple(
    math.ceil(round(span / MM_PER_IN * _SPAN_SCALE, 6)) / _SPAN_SCALE * MM_PER_IN
    for span in (min(_RAW_SPANS), max(_RAW_SPANS))
)
_INVERSE_BRACKET = (
    min(_RAW_TRANSLATIONS) - MODULE_MM / 100.0,
    max(_RAW_TRANSLATIONS) + MODULE_MM / 100.0,
)
STOCK_TOOL_TRANSLATION_LIMITS_MM = tuple(
    translation_for_tangent_span(
        TEETH, CUTTER_TEMPLATE, span, BASE_TANGENT_SPAN_TEETH,
        translation_bounds_mm=_INVERSE_BRACKET,
    )
    for span in BASE_TANGENT_SPAN_LIMITS_MM
)
_CORNER_PROBES = tuple(
    StockFormProfile(TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, value)
    for value in STOCK_TOOL_TRANSLATION_LIMITS_MM
)
# Floored to the .001 in grid it prints at, so the printed size is the model.
OUTSIDE_DIA = floor_inch_mm(
    2.0 * min(profile.support_radius_max_mm for profile in _CORNER_PROBES)
    - OUTSIDE_DIA_TOLERANCE_MM,
    OUTSIDE_DIA_PLACES,
)
STOCK_PROFILE = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, OUTSIDE_DIA / 2.0, STOCK_TOOL_TRANSLATION_MM
)
ROOT_DIA_MIN = 2.0 * STOCK_PROFILE.root_radius_min_mm
ROOT_DIA_MAX = 2.0 * STOCK_PROFILE.root_radius_max_mm
ROOT_DIA = ROOT_DIA_MIN
WHOLE_DEPTH = STOCK_PROFILE.blank_radius_mm - STOCK_PROFILE.root_radius_min_mm
TOOL_PLUNGE_MM = STOCK_PROFILE.plunge_mm


def stock_profile(
    *, outside_dia_mm: float | None = None, tooth_thickness_mm: float | None = None
) -> StockFormProfile:
    """Actual finite 14T tool form; no ideal-N thinning or flank extrapolation."""
    translation = (
        STOCK_TOOL_TRANSLATION_MM if tooth_thickness_mm is None
        else translation_for_pitch_tooth_thickness(TEETH, CUTTER_TEMPLATE, tooth_thickness_mm)
    )
    return StockFormProfile(
        TEETH, CUTTER_TEMPLATE,
        (OUTSIDE_DIA if outside_dia_mm is None else outside_dia_mm) / 2.0, translation,
    )


STOCK_PROFILE_CORNERS = tuple(
    (
        f"span {span_side}, outside diameter {od_side}",
        StockFormProfile(
            TEETH, CUTTER_TEMPLATE, (OUTSIDE_DIA + od_deviation) / 2.0, translation
        ),
    )
    for span_side, translation in zip(("lower", "upper"), STOCK_TOOL_TRANSLATION_LIMITS_MM)
    for od_side, od_deviation in (
        ("lower", -OUTSIDE_DIA_TOLERANCE_MM), ("upper", OUTSIDE_DIA_TOLERANCE_MM)
    )
)

# The crankshaft's .3125 in step and matching bore (#290, inch fit row K11:
# the .3135 reamer cuts the bore). The seat keeps the through shaft's
# size band and fit, while the live boss wall guard checks the standard
# full-depth root over that bore.
SEAT_DIA = 7.9375  # .3125

# Bore over the crankshaft seat: reamed .3135 with the owned adjustable reamer
# set (D19, reamers-adjustable-lms-5948) and printed without a band. The
# crankshaft seat is turned last to this bore minus the fit class clearance
# (fit audit 2026-11-23, MHA-DT-10.bore; drawing-guidelines rule 4).
# BORE_DIA_BAND is an unprinted analysis band (bore_min = seat_max +
# clearance_min, bore_max = seat_min + clearance_max) used by the boss wall check.
BORE_DIA = SEAT_DIA
BORE_DIAMETRAL_CLEARANCE = tuple(
    _config.fit("shaft_in_bushing")["diametral_clearance_mm"]
)
_CLEARANCE_MIN, _CLEARANCE_MAX = BORE_DIAMETRAL_CLEARANCE
_SHAFT_UPPER, _SHAFT_LOWER = dt_crank_hub_geometry.SHAFT_DIA_BAND
BORE_DIA_BAND = (  # (upper, lower) deviations
    round(_SHAFT_LOWER + _CLEARANCE_MAX, 5),
    round(_SHAFT_UPPER + _CLEARANCE_MIN, 5),
)

FACE_WIDTH = 11.684  # .46: teeth grown north past the 64T row; south face stays seated
# FaceWidth is the native GearBlank extrusion at the title block's .XX row
# (.45-.47; machinist review r1, farm run 20261124T110807008Z, rule 4). Short
# limit preserves 64T row engagement; long limit retains .0035 backlash, .016
# root clearance, and 1.67 mm radial clearance from the turned band to T120
# (checked by crank_mesh_stack and build_dt_drive_train_assembly using actual
# stock-form profiles across all manufactured/pose corners).
FACE_WIDTH_BAND = (
    printed_band_mm(2, unit=UNIT),
    -printed_band_mm(2, unit=UNIT),
)  # (upper, lower) deviations: the .XX row, +/-.01
FACE_WIDTH_LIMITS = deviations(FACE_WIDTH_BAND)  # (lower, upper)
# Full-OD shoulder over SHOULDER_LENGTH from the south face (+.000/-.010). The
# assembly enforces a 0.25 mm T120 clearance floor, axis/fit offsets, and row
# contact. The toothed south face sets directly off the restored MHA-DT-05
# north boss face with the assembly step-4 feeler.
SEAT_FEELER_MM = 0.254  # .010, one inch feeler leaf (#3042; 0.25 on the metric set)
SEAT_GAP_MAX_MM = 1.0
PINION_BOSS_NORTH_GAP_RANGE = (SEAT_FEELER_MM, SEAT_GAP_MAX_MM)


SHOULDER_LENGTH = 8.382  # .33
SHOULDER_LENGTH_BAND = (0.0, -0.254)  # +.000/-.010
SHOULDER_LENGTH_LIMITS = deviations(SHOULDER_LENGTH_BAND)
# North turned band below full blank OD; guards check upper OD against T120 and
# lower OD over the tooth row.
TURNED_DIA = 18.542  # .730
# Title block .XXX band (+/-.005; fit audit 2026-11-23, MHA-DT-10.turned_band).
TURNED_DIA_TOLERANCE_MM = 0.127
TURNED_LENGTH = FACE_WIDTH - SHOULDER_LENGTH
# T120 envelope clearances are verified against exact printed-corner assembly
# calculations. Finite clearance floors to 0.01; inf means no T120 section
# reaches the full-tip shoulder envelope (described in words on the sheets).
T120_SHOULDER_AIR_WORST = math.inf
# 1.6761 exact (cone swing +0.20 above standard per user ruling 2026-10-10,
# inch running fits, turned band +/-.005 per fit audit 2026-11-23), floored to
# 1.67 vs 0.25 clearance floor.
T120_TURNED_BAND_RADIAL_WORST = 1.67
# Fit audit 2026-11-23 part 2, B9: MHA-DT-00 checks clearance visually for
# daylight through one turn (T120_DAYLIGHT_CHECK); no fit-up rework needed.

# Hub boss and retention pin (ch. 12 p. 19, page002_img02 / img06).
# Boss OD sits at the minimum root envelope beyond the teeth so the form cutter
# runs out cleanly onto it. Crankshaft fills the boss and stands proud of its
# north face (owner ruling D1, 2026-10-15: dt_crankshaft_spec.SHAFT_END_PROUD_RANGE);
# length is sized below (W15). Extruded from the same faced end as the teeth so
# OverallLength and FaceWidth both reference one datum face (rule 11). Outer
# end edge takes the title-block edge break (machinist review of 4d4e038e3).


def ceil_to_places(value: float, places: int, unit: str = UNIT) -> float:
    """``value`` (mm) rounded up to the ``places``-place grid of ``unit``."""
    per = MM_PER_IN if unit == "in" else 1.0
    scale = 10.0**places
    return round(math.ceil(round(value / per * scale, 6)) / scale * per, 9)


def floor_to_places(value: float, places: int, unit: str = UNIT) -> float:
    """``value`` (mm) rounded down to the ``places``-place grid of ``unit``."""
    per = MM_PER_IN if unit == "in" else 1.0
    scale = 10.0**places
    return round(math.floor(round(value / per * scale, 6)) / scale * per, 9)


def print_step(places: int, unit: str = UNIT) -> float:
    """One step of the ``places``-place grid of ``unit``, in mm."""
    return 10.0**-places * (MM_PER_IN if unit == "in" else 1.0)


# User ruling 2026-09-25 (MHA-DT-10 boss option C): boss OD sits at the tooth
# root so the form cutter runs out without scalloping. Floored to the .01 in
# printing grid (#290); worst wall over the .3125 bore meets the .080 in
# rule-17 target.
BOSS_DIA_PLACES = 2
BOSS_DIA = floor_to_places(ROOT_DIA_MIN, BOSS_DIA_PLACES)
_BORE_LOWER, _BORE_UPPER = deviations(BORE_DIA_BAND)
_BOSS_DIA_LOWER, _BOSS_DIA_UPPER = printed_deviations(BOSS_DIA, BOSS_DIA_PLACES, unit=UNIT)
BOSS_WALL_WORST = (BOSS_DIA + _BOSS_DIA_LOWER - (BORE_DIA + _BORE_UPPER)) / 2.0
if BOSS_WALL_WORST < WALL_TARGET_MM:
    raise AssertionError(
        f"16T boss worst wall {BOSS_WALL_WORST:.3f} is under the .080 in target"
    )

# Internal lathe corner where the turned band steps down to the boss: single
# limit R.016 MAX (swTolMAX; rules 11 and 16, machinist review of 88d48ad2a7b4).
# The worst-case 64T tip keeps radial clearance over a full R.016 ring around
# the boss, and the form cutter runs out through it (TOOTH_RUNOUT_NOTE holds).
SHOULDER_RADIUS = 0.4064  # .016
# (upper, lower) deviations: nominal is the max limit, down to sharp.
SHOULDER_RADIUS_BAND = (0.0, -SHOULDER_RADIUS)
SHOULDER_RADIUS_TOL_TYPE = 6  # swTolType_e.swTolMAX: prints "R.016 MAX"
SHOULDER_RADIUS_PLACES = 3
if not prints_exactly(SHOULDER_RADIUS, SHOULDER_RADIUS_PLACES):
    raise AssertionError("the shoulder radius must print exactly at its places")
if BOSS_DIA / 2.0 + SHOULDER_RADIUS >= (TURNED_DIA - TURNED_DIA_TOLERANCE_MM) / 2.0:
    raise AssertionError("the shoulder radius must end on the turned band's face")

# Retention pin: 1/8 in drill-rod straight pin through boss and crankshaft,
# match-drilled at assembly. Governed by light drive fit to the actual pin
# (drilled undersize and reamed to fit, flush both sides). Sits on pinion
# local -X; crankshaft hole carries the clocking relative to the 64T seed.
PIN_HOLE_SPEC = HoleSpec("drilled_fractional", "1/8")
PIN_DIA = FRACTIONAL_DRILL_MM["1/8"]  # 3.175
PIN_LENGTH = BOSS_DIA  # flush both sides

# W15: shortest boss that protects the match-drilled pin.
# Under owner ruling D1 (2026-10-15), the crankshaft collar seats on the
# MHA-DT-05 south face, the pinion sets on its feeler off the north face, and
# the shaft extends proud of the boss north face (SHAFT_END_PROUD_RANGE). The
# binding ligament is therefore from the Ø.125 pin (at boss mid-length with a
# .010 in layout allowance) to the boss north face, held >= PIN_EDGE_MIN_WORST
# (.080 in rule-17 target) at print-worst.
PIN_EDGE_MIN_WORST = WALL_TARGET_MM
PIN_STATION_LAYOUT_ALLOWANCE_MM = 0.254
# The overall length prints at OVERALL_LENGTH_PLACES (.XX +/-.01), and the
# pin is laid out at the actual boss's middle, so a short boss splits its
# shortfall between the two ligaments.
OVERALL_LENGTH_PLACES = 2
SHAFT_LENGTH_PLACES = 2  # dt_crankshaft_spec prints its Depth here
FACE_WIDTH_PLACES = 2
SHOULDER_LENGTH_PLACES = FACE_WIDTH_PLACES  # stated like FaceWidth
TURNED_DIA_PLACES = 3  # stated like the OutsideDia it cuts into
OVERALL_LENGTH_GRADE_MM = printed_band_mm(OVERALL_LENGTH_PLACES, unit=UNIT)
# W15 sizes the boss for a face accepted anywhere in the .XX row, the row
# the face prints at.
W15_FACE_ALLOWANCE_MM = printed_band_mm(FACE_WIDTH_PLACES, unit=UNIT)
_FACE_LOWER, _FACE_UPPER = FACE_WIDTH_LIMITS
if _FACE_LOWER < -W15_FACE_ALLOWANCE_MM - 1e-9 or _FACE_UPPER > W15_FACE_ALLOWANCE_MM:
    raise AssertionError("the 16T face band left the .XX row W15 sizes the boss for")
# The pin's drilled-hole grade grows its radius by half the printed oversize.
_PIN_HOLE_RADIUS_GROWTH = drilled_oversize_mm(unit=UNIT) / 2.0


def pin_axial_ligament_worst(boss_length: float) -> float:
    """Print-worst wall from the pin hole to the boss's north face: the boss
    short by its face and overall rows, halved at the laid-out middle, less
    the pin's radius, the drill's oversize and the layout allowance."""
    return (
        (boss_length - W15_FACE_ALLOWANCE_MM - OVERALL_LENGTH_GRADE_MM) / 2.0
        - PIN_DIA / 2.0
        - _PIN_HOLE_RADIUS_GROWTH
        - PIN_STATION_LAYOUT_ALLOWANCE_MM
    )


BOSS_LENGTH_PLACES = OVERALL_LENGTH_PLACES
BOSS_LENGTH = ceil_to_places(
    2.0 * (
        PIN_EDGE_MIN_WORST
        + PIN_DIA / 2.0
        + _PIN_HOLE_RADIUS_GROWTH
        + PIN_STATION_LAYOUT_ALLOWANCE_MM
    )
    + W15_FACE_ALLOWANCE_MM
    + OVERALL_LENGTH_GRADE_MM,
    BOSS_LENGTH_PLACES,
)
OVERALL_LENGTH = round(FACE_WIDTH + BOSS_LENGTH, 9)
for _name, _value, _places in (
    ("FACE_WIDTH", FACE_WIDTH, FACE_WIDTH_PLACES),
    ("OVERALL_LENGTH", OVERALL_LENGTH, OVERALL_LENGTH_PLACES),
    ("SHOULDER_LENGTH", SHOULDER_LENGTH, SHOULDER_LENGTH_PLACES),
    ("TURNED_DIA", TURNED_DIA, TURNED_DIA_PLACES),
):
    if not prints_exactly(_value, _places):
        raise AssertionError(f"{_name} {_value!r} does not print exactly at {_places} places")
# The turned band is a real band of stub teeth at every accepted size: the
# shoulder ends short of the tooth end, and the turned diameter stays above
# the root (where the boss is) and below the tip.
if SHOULDER_LENGTH + SHOULDER_LENGTH_LIMITS[1] >= FACE_WIDTH + FACE_WIDTH_LIMITS[0]:
    raise AssertionError("the 16T full-OD shoulder reaches the tooth end")
if not (
    BOSS_DIA < TURNED_DIA - TURNED_DIA_TOLERANCE_MM
    and TURNED_DIA + TURNED_DIA_TOLERANCE_MM < OUTSIDE_DIA - OUTSIDE_DIA_TOLERANCE_MM
):
    raise AssertionError("the 16T turned band must lie between the root and the tip")
PIN_STATION = FACE_WIDTH + BOSS_LENGTH / 2.0
PIN_AXIAL_LIGAMENT_WORST = pin_axial_ligament_worst(BOSS_LENGTH)
if PIN_AXIAL_LIGAMENT_WORST < PIN_EDGE_MIN_WORST - 1e-9:
    raise AssertionError("match-drilled pin's wall to the boss end falls below its print-worst floor")
if (
    pin_axial_ligament_worst(BOSS_LENGTH - print_step(BOSS_LENGTH_PLACES))
    >= PIN_EDGE_MIN_WORST - 1e-9
):
    raise AssertionError("a boss one print step shorter still holds W15: not the shortest")
# The print locates the match-drilled hole from the boss's north face, the
# faced end whose wall the hole must keep (drawing-guidelines.md rule 10: a
# centre from a real feature, never "mid-length" in words; machinist review
# r1 of #1652). It carries the layout allowance the boss length budgets as
# its own band, and at that band the hole still keeps the W15 floor to the
# north face.
PIN_FROM_BOSS_END = BOSS_LENGTH / 2.0
PIN_FROM_BOSS_END_PLACES = BOSS_LENGTH_PLACES + 1
PIN_FROM_BOSS_END_TOL = PIN_STATION_LAYOUT_ALLOWANCE_MM
if not prints_exactly(PIN_FROM_BOSS_END, PIN_FROM_BOSS_END_PLACES):
    raise AssertionError("the pin's station from the boss end does not print exactly")
PIN_FROM_BOSS_END_LIGAMENT_WORST = (
    PIN_FROM_BOSS_END
    - PIN_FROM_BOSS_END_TOL
    - PIN_DIA / 2.0
    - _PIN_HOLE_RADIUS_GROWTH
)
if PIN_FROM_BOSS_END_LIGAMENT_WORST < PIN_EDGE_MIN_WORST - 1e-9:
    raise AssertionError("the printed pin station lets the hole break the boss's north wall")
# The hole is reamed to fit the pin, so its printed size is a reference
# nominal from the pin's own diameter, at the drilled-hole row's three places.
PIN_HOLE_DIA_PLACES = 3


def pitch_point_azimuths(
    x_offset_mm: float, rise_mm: float, incline_deg: float, r64_mm: float
) -> tuple[float, float]:
    """(64T, 16T) plane-local azimuths of the 64T mid-plane pitch-circle point
    nearest the crank axis: the pitch point the tooth-in-gap seed must use.

    ``x_offset_mm`` is the 64T centre's machine x past the crank axis,
    ``rise_mm`` the crank axis's height over the cone axis. The crank axis is
    machine z but the 64T plane leans by the incline, so seen along the crank
    axis the pitch circle is an ellipse (x times cos i), and its nearest point
    is not on the line of centres. Each azimuth reads from the in-plane
    horizontal toward the other axis, the seed's chirality-free convention.
    Minimising |P - crank axis|^2 over the 64T azimuth a gives
    x cos(i) sin(a) - rise cos(a) + R sin^2(i) sin(a) cos(a) = 0 (Newton from
    the line-of-centres azimuth).
    """
    incline = math.radians(incline_deg)
    cos_i, sin_i = math.cos(incline), math.sin(incline)
    alpha = math.atan2(rise_mm, x_offset_mm * cos_i)
    for _ in range(20):
        residual = (
            x_offset_mm * cos_i * math.sin(alpha)
            - rise_mm * math.cos(alpha)
            + r64_mm * sin_i**2 * math.sin(alpha) * math.cos(alpha)
        )
        slope = (
            x_offset_mm * cos_i * math.cos(alpha)
            + rise_mm * math.sin(alpha)
            + r64_mm * sin_i**2 * math.cos(2.0 * alpha)
        )
        step = residual / slope
        alpha -= step
        if abs(step) < 1e-14:
            break
    alpha16 = math.atan2(
        rise_mm - r64_mm * math.sin(alpha),
        x_offset_mm - r64_mm * math.cos(alpha) * cos_i,
    )
    return math.degrees(alpha), math.degrees(alpha16)


def tooth_in_gap_seed_deg(alpha64_deg: float, alpha16_deg: float) -> float:
    """Pinion clocking (one 16T pitch) that puts its gap on the 64T tooth
    nearest the pitch point: the 64T is keyed at its authored phase (a tooth
    centred at azimuth 0, mid-face for the inclined teeth), so its nearest tooth leads
    the pitch point by delta; the pinion's gap sits that same arc (64/16
    pinion degrees per 64T degree) past the pitch point on its side."""
    pitch64 = 360.0 / dt_crank_drive_gear_spec.TEETH
    delta64 = round(alpha64_deg / pitch64) * pitch64 - alpha64_deg
    return (
        (alpha16_deg + 180.0)
        - delta64 * (dt_crank_drive_gear_spec.TEETH / TEETH)
        - 360.0 / TEETH / 2.0
    ) % (360.0 / TEETH)


# Tooth-in-gap datum at the pitch point, from the placement geometry.
# gear_train.crank_mesh_phase_offset_deg is the one configured offset from it.
# The line-of-centres azimuths this replaced sat 1.68 pinion degrees off the
# pitch point here: the 8e991c4ac assembly's 16T/64T interference (0.46 and
# 0.02 mm^3). On main's 12.5182 deg pair the same correction is -1.63 deg,
# inside the exact-solid free window [-2.789, -0.215] main measured round
# the old formula (MESH_WINDOW_CENTRE_DEG -1.49).
_GEAR64_CENTRE_STATION = (
    dt_crank_drive_gear_spec.LAYOUT_CENTRE_STATION
    + _cone_axis_constants.GEAR_AXIS_SHIFT
    + dt_crank_drive_gear_spec.CENTRE_SHIFT_NORTH
)
_GEAR64_SEAT = cone_line.cone_station(_GEAR64_CENTRE_STATION)
_PINION_DATUM_CLOCK_DEG = tooth_in_gap_seed_deg(*pitch_point_azimuths(
    _GEAR64_SEAT[0] - cone_line.X_CRANK,
    cone_line.Y_CRANK - cone_line.Y_DRIVE,
    cone_line.INCLINE_DEG,
    dt_crank_drive_gear_spec.PITCH_DIA / 2.0,
))
PIN_CLOCKING_DEG = _PINION_DATUM_CLOCK_DEG + float(
    _config.machine("gear_train", "crank_mesh_phase_offset_deg")
)
if not 0.0 <= PIN_CLOCKING_DEG < 360.0 / TEETH:
    raise AssertionError("pinion retention-hole clocking must lie within one tooth pitch")


# The matched-hole callout on both part records identifies both seated parts,
# the shared operation and the actual fitted pin. Reaming to a functional
# acceptance governs, so the pinion prints the hole's size only as a
# reference nominal on its native diameter, and locates it from the boss's
# north face (PIN_FROM_BOSS_END); the pin identity, acceptance and flush
# condition ride that callout.
# The part numbers are hard-coded, not read from ``_config.parts``.
# test_dt_crank_pinion_drawing checks them against the registry offline.
CRANKSHAFT_NUMBER = "MHA-DT-11"
PINION_NUMBER = "MHA-DT-10"
PIN_NUMBER = "MHA-DT-29"
# The 64T this pinion meshes with, and the cone gear whose T120 the turned
# band and the shoulder clear (MHA-DT-00's T120 check).
MESH_GEAR_NUMBER = "MHA-DT-07"
CONE_GEAR_NUMBER = "MHA-DT-03"
BORE_PROCESS_CALLOUT = "REAM THRU"
# Matched-fit note printed on both part sheets (machinist review of 4d4e038e3)
# so each stands alone: match-drill at assembly, ream to fit the pin, fit
# acceptance, and flush condition. Four lines, no dimensions (rule 7);
# MHA-DT-00 step 4 reads the shaft's note.
PIN_FIT_LINES = (
    f"REAM TO FIT PIN {PIN_NUMBER}, LIGHT HAMMER FIT",
    "NOT REMOVABLE BY HAND, FLUSH BOTH SIDES",
)


def pin_hole_note(mate_number: str, where: str) -> str:
    return "\n".join((f"MATCH DRILL AT ASSY WITH {mate_number}", where, *PIN_FIT_LINES))


# Pinion callout sits under its reference Ø (station is a native dimension).
PIN_HOLE_PROCESS = "\n".join(
    (f"MATCH DRILL AT ASSY WITH {CRANKSHAFT_NUMBER}", *PIN_FIT_LINES)
)
# Shaft callout wraps before PIN for its narrower field while keeping four
# lines. RADIAL clarifies that the clocked hole is radial (machinist review of
# 467913370 misread the saddle rim in side view as an offset hole).
CRANKSHAFT_PIN_HOLE_PROCESS = pin_hole_note(
    PINION_NUMBER, "RADIAL, AT BOSS MID-LENGTH"
).replace("\nREAM TO FIT PIN ", " REAM TO FIT\nPIN ")

# No roughness symbol: the bore is pinned to the crankshaft (MHA-DT-29) and
# turns with it (rule 6; machinist review r1 of #1652).
SURFACE_FINISHES: tuple[SurfaceFinishControl, ...] = ()

# Marked-dimension contract: feature -> parametric dimension names shown on the
# print. build_dt_crank_pinion marks these; draw_dt_crank_pinion keeps their
# union across per-view keep maps.
#
# BossProfile is a Right-plane revolve with construction witnesses that owns
# all side-view turned diameters and lengths except TurnedDia: BossDia,
# OverallLength, and ShoulderRadius drive the revolve; OutsideDia, BoreDia,
# FaceWidth, ShoulderLength, PinHoleDia, and PinFromBossEnd are equation-driven
# reference dimensions (drawing-simplicity-policy.md; rule 11). Length
# witnesses sit along the lower section outline so extension lines stay out of
# the hatch and bore (machinist review r1 of #1652). TurnedBandProfile is the
# Right-plane revolve cut turning the north teeth down.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BossProfile": {
        "OutsideDia",
        "BoreDia",
        "BossDia",
        "OverallLength",
        "FaceWidth",
        "ShoulderLength",
        "PinHoleDia",
        "PinFromBossEnd",
        "ShoulderRadius",
    },
    "TurnedBandProfile": {"TurnedDia"},
}

# Model-authored decimal places (drawing-simplicity-policy.md):
# build_dt_crank_pinion stamps these via _drawing_precision, and the drawing
# verifies GetPrimaryPrecision2() on import.
# Inch sheet (#290):
# - 4 places: BoreDia (.3135 reamer, no band).
# - 3 places: OutsideDia (.XXX), TurnedDia (.XXX), PinHoleDia (REF),
#   PinFromBossEnd, ShoulderRadius (R.016 MAX).
# - 2 places: FaceWidth (.XX, assembly checks 64T overlap and T120 clearance),
#   ShoulderLength (banded), BossDia (.XX), OverallLength (.XX, W15 boss).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BossProfile": {
        "OutsideDia": OUTSIDE_DIA_PLACES,
        "BoreDia": 4,
        "BossDia": BOSS_DIA_PLACES,
        "OverallLength": OVERALL_LENGTH_PLACES,
        "FaceWidth": FACE_WIDTH_PLACES,
        "ShoulderLength": SHOULDER_LENGTH_PLACES,
        "PinHoleDia": PIN_HOLE_DIA_PLACES,
        "PinFromBossEnd": PIN_FROM_BOSS_END_PLACES,
        "ShoulderRadius": SHOULDER_RADIUS_PLACES,
    },
    "TurnedBandProfile": {"TurnedDia": TURNED_DIA_PLACES},
}

# Flat precision map read back off the sheet; ensures unique names across
# features and explicit precision on every marked dimension.
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: decimals
    for dimensions in DRAWING_PRECISION.values()
    for name, decimals in dimensions.items()
}
if len(DRAWING_PRECISION_BY_NAME) != sum(
    len(dimensions) for dimensions in DRAWING_PRECISION.values()
):
    raise AssertionError("two features share a drawing-precision dimension name")
for _feature, _dimensions in DRAWING_PRECISION.items():
    _unmarked = sorted(set(_dimensions) - DRAWING_DIMENSIONS.get(_feature, set()))
    if _unmarked:
        raise AssertionError(
            f"{_feature}: precision authored for unmarked dimensions {_unmarked}"
        )

# Section A-A cuts through a tooth, making the turned band look like a solid
# ring that stops the tooth spaces (machinist review of stack build). The note
# clarifies that spaces run full face width and cutter runout onto the
# root-diameter boss (BOSS_DIA = ROOT_DIA_MIN) is acceptable.
TOOTH_RUNOUT_NOTE = (
    "TEETH RUN FULL LENGTH THROUGH THE TURNED BAND; CUTTER RUNOUT INTO BOSS OK."
)
if not BOSS_DIA <= ROOT_DIA_MIN:
    raise AssertionError("the 16T boss must be turned to the root for the cutter runout")
DRAWING_NOTES = TOOTH_RUNOUT_NOTE

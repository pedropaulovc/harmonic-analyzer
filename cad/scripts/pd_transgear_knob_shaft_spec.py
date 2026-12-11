r"""MHA-PD-08 transgear-knob-shaft: steel knob shaft with integral pinion.

SolidWorks-free (no ``build_*`` modules in import closure).
``build_pd_transgear_knob_shaft`` marks and tolerances ``DRAWING_DIMENSIONS`` /
``DRAWING_PRECISION``; ``draw_pd_transgear_knob_shaft`` keeps the same names.

One turned SAE1018 shaft carrying a standard-depth ``TEETH``-tooth 48DP PA20
integral pinion cut by finite TTC stock form ``CUTTER_NUMBER``
(``CUTTER_SKU``, Ø44.45 cutter). Gear front F and all chain/cup stations stay
fixed. In front of F a neck, then a straight-knurled band pressed into the
brass drive collar's reamed bore (owner ruling 2026-11-29, #3902/#3899: no
D-flat, no flat pin), which carries the torque. The collar's fitted rear face
seats directly on F; the 1/4-20 stud and custom thumbnut clamp it there
while the removable T24 floats on the pilot, driven by two axial dowels. The
thread relief carries clamp load only.

The Ø.249 journal runs in the MHA-PD-28 bush's Ø.249 bore (reamed after press
into the arm plate). The loose Ø.257-bore thrust ring bears on the rear tooth
ends. Gaps cut straight at full depth across the face (#2034), with the cutter
running out in air above the journal (rear) and the neck and knurl (front).
The journal ends JOURNAL_STANDOUT behind the bush's rear face inside the
MHA-PD-16 cup pilot, with an axial #2-56 rear tap for the MHA-PD-VN-71 cup
screw (owner ruling 2026-11-20 Pedro, #2425).

Part frame: axis along local +Z through origin (``Axis1``), matching machine
+Z (rearward, placed without rotation). Origin is F (pinion front face, machine
z -148.1 at stack pose, R9-17): teeth 0..FACE_WIDTH, journal
FACE_WIDTH..REAR_END_Z, knurled band KNURL_FRONT_Z..KNURL_REAR_Z, front neck
KNURL_REAR_Z..0, thread relief THREAD_END_Z..KNURL_FRONT_Z, thread
TIP_Z..THREAD_END_Z. Indexed gap is centered at GAP_AZIMUTH_DEG CCW from +X
about +Z.

Named datums: ``Axis1``, ``Front Plane`` (F), ``PinionRear`` (thrust-ring
seat), ``RearFace``, ``ThreadEnd``, and ``StudTip``.

Decimal inch (#290): fabricated nominals equal their printed inch values in mm;
tooth form keeps gear-derived values printed to the inch grid.
"""

from __future__ import annotations

import math

import pd_rack_pinion_spec as DISC
import _config

from _fit_close_running import SHAFT_G6_3_TO_6_MM
from _fit_deviations import deviations
from _gear_fit_limits import gear_tip_band_mm
from _gear_quality import (
    shaft_turned_runout_mm,
    toothspace_runout_tir_mm,
)
from paper_drive_stock_inspection import GaugeContact, toothspace_gauge_contact_mm
from _gtol_controls import GeometricControl, PartDatum
from _gtol_cylinder import CylinderFace
from _hole_spec import DRILL_POINT_H, THREAD_MAJOR_MM, HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _fit_ream_h7 import REAM_H7
from _printed_tolerance import edge_break_chamfer_mm, printed_band_mm
from pd_cluster_stack_band import FIT_LENGTH_BAND_IN, STACK_NAME
from pd_rack_pinion_spec import inch_ceil_mm, inch_floor_mm, inch_text
from _surface_finish import MACHINED_UM, SurfaceFinishControl
import pd_transgear_knob_bush_geometry as BUSH
from pd_transgear_knob_thrust_ring_spec import LENGTH as RING_LENGTH
from pd_transgear_knob_thrust_ring_spec import LENGTH_TOL as RING_LENGTH_TOL
from pd_transgear_knob_thrust_ring_spec import ID as RING_ID
from pd_transgear_knob_thrust_ring_spec import ID_BAND as RING_ID_BAND
from pd_transgear_knob_thrust_ring_spec import (
    BORE_MOUTH_CHAMFER_LIMITS as RING_MOUTH_CHAMFER_LIMITS,
)
from stock_form_cutter import (
    StockFormProfile,
    template_for_teeth,
)

MM_PER_IN = 25.4
UNIT = drawing_unit("parts/pd-transgear-knob-shaft", _config.parts("pd-transgear-knob-shaft"))
EDGE_BREAK_MAX = edge_break_chamfer_mm(unit=UNIT)
ENGAGEMENT_FLOOR_D = 1.5

# --- Finite stock-form master (translated, no analytic profile shift) --------
TEETH = DISC.MESH_PINION_TEETH
DIAMETRAL_PITCH = DISC.DIAMETRAL_PITCH
PRESSURE_ANGLE_DEG = DISC.PRESSURE_ANGLE_DEG
CUTTER_TEMPLATE = template_for_teeth(TEETH, DIAMETRAL_PITCH, PRESSURE_ANGLE_DEG)
CUTTER_NUMBER = CUTTER_TEMPLATE.cutter_number
CUTTER_TOOTH_RANGE = CUTTER_TEMPLATE.teeth_range
MODULE_MM = CUTTER_TEMPLATE.module_mm
ADDENDUM_FACTOR = (
    CUTTER_TEMPLATE.tip_radius_mm - CUTTER_TEMPLATE.pitch_radius_mm
) / MODULE_MM
DEDENDUM_FACTOR = (
    CUTTER_TEMPLATE.pitch_radius_mm - CUTTER_TEMPLATE.root_radius_mm
) / MODULE_MM
PITCH_DIA = TEETH * MODULE_MM
RADIAL_SETTING = 0.266
# The disc's floor rule on the .0001 in grid (asserted below).
OUTSIDE_DIA = 8.97382  # .3533
OUTSIDE_DIA_BAND = gear_tip_band_mm("contact_critical")
OUTSIDE_DIA_PLACES = 4
STOCK_PROFILE = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, OUTSIDE_DIA / 2.0, RADIAL_SETTING
)
CUTTER_GROUND_PROFILE = StockFormProfile(
    CUTTER_TEMPLATE.reference_teeth, CUTTER_TEMPLATE, CUTTER_TEMPLATE.tip_radius_mm, 0.0
)

# The span over two teeth at the nominal setting: the native span's model
# value. Its limits are derived from the depth-of-cut window below and are a
# reference (owner ruling Q45 c).
SPAN_TEETH = 2
SPAN_PLACES = 4
SPAN_NOMINAL = STOCK_PROFILE.tangent_span_mm(SPAN_TEETH)
SPAN_TOL_TYPE = 3  # swTolType_e.swTolLIMIT
SPAN_PREFIX = f"SPAN {SPAN_TEETH} TEETH "

# --- depth of cut (owner ruling 2026-12-02, Q51 C2) ----------------------------
# Disc PD-06 cut to number (.0448-.0468), knob shaft PD-08 cut to mesh with
# the made disc: depth .0467 MAX, nominal REF, "CUT TO MESH WITH MHA-PD-06";
# fitting window .0462-.0467 (owner ruling 2026-12-02, Q51 C2 and its final
# band B). The plunge below the nominal tip circle: the pinion is cut
# last, deepened by trial on the made disc until the pair runs; .0467 is the
# cutter's supported deepest (the blank's tip land and support at the
# deepest setting are asserted below), the only printed limit. The window's
# shallow end is where the fit lands for the shallowest disc in its band:
# the reducer's gates (paper_drive_mesh_check, pd_paper_drive_knob_setting_spec)
# pass every pair of corners of the disc's band and this window, so a pinion
# fitted to any disc in band lies inside it. (shallow, deep)
DEPTH_PLACES = 4
DEPTH_LIMITS = (0.0462 * MM_PER_IN, 0.0467 * MM_PER_IN)
DEPTH_MAX = DEPTH_LIMITS[1]
DEPTH_MAX_TEXT = f"{inch_text(DEPTH_MAX, DEPTH_PLACES)} MAX"
# The made disc the pinion is cut to mesh with.
MESH_MATE_NUMBER = _config.parts("pd-rack-pinion")["number"]


def setting_for_depth(depth_mm: float) -> float:
    """The radial setting whose plunge below the nominal tip is ``depth_mm``."""
    return OUTSIDE_DIA / 2.0 - CUTTER_TEMPLATE.root_radius_mm - depth_mm


# (deep, shallow): the lowest setting first.
RADIAL_SETTING_LIMITS = (setting_for_depth(DEPTH_LIMITS[1]), setting_for_depth(DEPTH_LIMITS[0]))
RADIAL_SETTING_BAND = (
    RADIAL_SETTING_LIMITS[1] - RADIAL_SETTING,
    RADIAL_SETTING_LIMITS[0] - RADIAL_SETTING,
)


def manufactured_profiles() -> tuple[StockFormProfile, ...]:
    """The depth-of-cut window's settings x accepted tip corners."""
    return tuple(
        StockFormProfile(TEETH, CUTTER_TEMPLATE, (OUTSIDE_DIA + tip) / 2.0, setting)
        for setting in RADIAL_SETTING_LIMITS
        for tip in OUTSIDE_DIA_BAND
    )


_PROFILE_CORNERS = manufactured_profiles()
for _profile in _PROFILE_CORNERS:
    _profile.require_tip_land(0.25 * MODULE_MM)
    _profile.tangent_span_mm(SPAN_TEETH)  # actual blank-clipped finite contacts
# The span the window gives, the evaluator's error charged, outward onto the
# .0001 in grid: a reference, printed in parentheses.
SPAN_LIMITS = (
    inch_floor_mm(
        min(
            p.tangent_span_mm(SPAN_TEETH) - 2.0 * p.geometry_error_bound_mm
            for p in _PROFILE_CORNERS
        ),
        SPAN_PLACES,
    ),
    inch_ceil_mm(
        max(
            p.tangent_span_mm(SPAN_TEETH) + 2.0 * p.geometry_error_bound_mm
            for p in _PROFILE_CORNERS
        ),
        SPAN_PLACES,
    ),
)
SPAN_BAND = (SPAN_LIMITS[1] - SPAN_NOMINAL, SPAN_LIMITS[0] - SPAN_NOMINAL)
SPAN_DEVIATIONS = deviations(SPAN_BAND)

ROOT_DIA = 2.0 * STOCK_PROFILE.root_radius_min_mm
ROOT_DIA_PLACES = 3
ROOT_DIA_EXACT_MIN = min(2.0 * p.root_radius_min_mm for p in _PROFILE_CORNERS)
ROOT_DIA_MIN = inch_floor_mm(ROOT_DIA_EXACT_MIN, ROOT_DIA_PLACES)
# Root prints as a single MIN on a hidden Front-plane construction circle
# (RootProfile) where the modeled circle equals the printed limit. Uses suffix
# " MIN" (SINGLE_MIN_SUFFIX) with no native tolerance because swTolMIN prints
# lowercase "min." (build_pd_transgear_knob_bush's shoulder root). Prefix
# carries <MOD-DIAM> since it overrides SolidWorks' own diameter symbol;
# translated cutter root arcs are non-concentric, so MIN bounds the envelope.
SINGLE_LIMIT_TOL_TYPE = 0  # swTolType_e.swTolNONE: the suffix is the limit word
SINGLE_MIN_SUFFIX = " MIN"
SINGLE_MAX_SUFFIX = " MAX"
ROOT_DIA_TOL_TYPE = SINGLE_LIMIT_TOL_TYPE
ROOT_PREFIX = "ROOT ENVELOPE <MOD-DIAM>"
ROOT_DEPTH_X_MIN = min(
    p.root_point(p.root_half_angle_rad)[0] for p in _PROFILE_CORNERS
)
WHOLE_DEPTH = (OUTSIDE_DIA - ROOT_DIA) / 2.0
# The pinion's face width spaces F (its front face, the drive collar's seat)
# from the thrust ring: a term of the disc cluster's stack
# (transgear_cluster_fit) that sets the collar's air to the disc, so it
# prints .XXX at the cluster's +/-.001 (#2124).
FACE_WIDTH = 5.8928  # .232
FACE_WIDTH_PLACES = 3
FACE_WIDTH_BAND = FIT_LENGTH_BAND_IN
# drawing-guidelines rule 4: the band names the stack it serves and, by
# drawing number, the parts it stacks with to place F (transgear_cluster_fit
# F_CHAIN: the thrust ring's length and the MHA-PD-28 bush's hub face station).
FACE_WIDTH_CALLOUT = (
    f"{STACK_NAME} WITH\n"
    f"{_config.parts('pd-transgear-knob-thrust-ring')['number']}, "
    f"{_config.parts('pd-transgear-knob-bush')['number']}"
)
GAP_AZIMUTH_DEG = 180.0 / TEETH
# The assembly spins the shaft and its whole mounted front stack (collar,
# drive pins, wheel) about K so a pinion gap faces the reducer disc's tooth on
# the K -> S line (azimuth 180 + MESH_ANGLE_DEG from K): the nearest
# representative modulo one tooth pitch. The assembly drawing reads it to
# find the collar's rim seen edge-on.
_TOOTH_PITCH_DEG = 360.0 / TEETH
FRONT_STACK_PHASE_DEG = (180.0 + DISC.MESH_ANGLE_DEG - GAP_AZIMUTH_DEG) % _TOOTH_PITCH_DEG
if FRONT_STACK_PHASE_DEG > _TOOTH_PITCH_DEG / 2.0:
    FRONT_STACK_PHASE_DEG -= _TOOTH_PITCH_DEG
# --- 1/4-20 stud: passes the collar's reamed bore -----------------------------
# Owner ruling 2026-11-29 (#3902, operation video 3:35: a stud about Ø.25 with
# a coarse thread; ruling 2): the stud is 1/4-20 UNC (was #8-32).  Its
# largest 2A major (.2489) passes the collar's .2510 reamed bore, and the
# largest blank stands under the 15T's root envelope (STUD_CUTTER_AIR_MIN).
THREAD = "1/4-20"
THREAD_MAJOR = THREAD_MAJOR_MM[THREAD]
THREADS_PER_IN = 20
THREAD_PITCH = MM_PER_IN / THREADS_PER_IN
# ASME B1.1 basic minor diameter (D1 = D - 1.082532 P): the tip chamfer runs
# 45 degrees down to it, so the first full thread starts at the chamfer.
THREAD_BASIC_MINOR = THREAD_MAJOR - 1.082532 * THREAD_PITCH
# 1/4-20 UNC-2A ASME B1.1 limits as tabled by Engineers Edge (read 2026-11-29):
# https://www.engineersedge.com/screw_threads_chart.htm
THREAD_MAJOR_2A_IN = (0.2408, 0.2489)
THREAD_MAJOR_2A = tuple(v * MM_PER_IN for v in THREAD_MAJOR_2A_IN)
THREAD_PD_2A_MIN_IN = 0.2127
# Conservative thread-root estimate: a full basic half-depth below minimum 2A pitch.
THREAD_ROOT_2A_MIN = (THREAD_PD_2A_MIN_IN - 0.649519 / THREADS_PER_IN) * MM_PER_IN
# The 1/4-20 UNC-2A class (title block) governs the turned blank: the blank is
# printed as a reference nominal inside the 2A major window, and the window
# itself is the accepted blank (drawing-guidelines rule 2).
THREAD_BLANK_DIA = 6.223  # .245
THREAD_BLANK_DIA_PLACES = 3
THREAD_BLANK_LIMITS = THREAD_MAJOR_2A
if not THREAD_BLANK_LIMITS[0] < THREAD_BLANK_DIA < THREAD_BLANK_LIMITS[1]:
    raise AssertionError(
        f"MHA-PD-08 thread blank Ø{THREAD_BLANK_DIA:.3f} leaves the 1/4-20 UNC-2A "
        f"major {THREAD_MAJOR_2A[0]:.3f}..{THREAD_MAJOR_2A[1]:.3f}"
    )
# 45 deg tip chamfer to thread minor follows the as-turned blank diameter.
TIP_CHAMFER = (THREAD_BLANK_DIA - THREAD_BASIC_MINOR) / 2.0
# The title block states the UN thread class, so the callout names no class;
# full thread runs to the relief, whose front shoulder is the PlainCore
# station (machinist review r8: the callout gave no thread length).
THREAD_CALLOUT = f"{THREAD} UNC\nTHREAD TO RELIEF"
TIP_CHAMFER_CALLOUT = "CHAMFER 45\u00b0 TO MINOR"
# The tip face is the stud chucking's faced end (rule 11): F prints as its
# station from the tip at the .XXX row (STUD_STATION_PLACES).  The thumbnut
# stack (the collar spec) still charges it the .XX row's ±.010
# (TIP_STATION_PLACES), a conservative band no tighter than the print.
# .770: the tip stands .02 inside the MHA-PD-13 rim at the nominal fitted
# collar (rim .790 = collar .126 + pilot .114 + nut .55) and the full thread
# still reaches the nut's front countersink at the longest fitted collar
# (pd_transgear_drive_collar_spec.THUMBNUT_ENGAGEMENT_WORST).
TIP_STATION = 19.558  # .770
STUD_STATION_PLACES = 3
_STUD_STATION_BAND = printed_band_mm(STUD_STATION_PLACES, unit=UNIT)
TIP_STATION_PLACES = 2
if _STUD_STATION_BAND > printed_band_mm(TIP_STATION_PLACES, unit=UNIT):
    raise AssertionError("MHA-PD-08 prints F from the tip looser than its stacks charge")

# --- Straight-knurled band: pressed into the MHA-PD-22 collar ----------------
# Owner ruling 2026-11-29 (#3902, folding in #3899; operation video 3:35 shows
# a knurl ring at the shaft inside the collar): the shaft is pressed into the
# drive collar over a straight-knurled band, which carries the drive torque;
# the D-core, its flat and the MHA-PD-VN-70 flat pin are retired.  The band is
# turned on the stud's stock to KNURL_BLANK_DIA, straight-knurled
# KNURL_DESIGNATION, and its crests are then turned LAST to the collar's
# .2510 reamed bore AS MEASURED plus KNURL_INTERFERENCE (rule 4, form 2:
# made to fit, the MHA-PD-28 press's form), so its size prints REF and the
# interference is the requirement.  The model carries the crests line to
# line at the reamer's size, as the repo's other presses are.  The collar
# slides over the stud's thread by hand and presses only on the crests.
#
# KNURL_INTERFERENCE: ASSUMPTION, no table covers a knurled press (delegated
# ruling 2026-11-29 (Main, for owner), no precedent, #2144): the crests are
# narrow and plough the brass, so they take more than the plain ANSI FN2
# press (.0005 minimum at this size), and a range .0015 wide, over rule 4's
# .001.  Its least value carries the torque basis
# (pd_transgear_drive_collar_spec.KNURL_TORQUE_CAPACITY_NMM).
# KNURL_DIA_BAND: the crests' ANALYSIS band, never printed: the collar's
# reamed bore (REAM_H7, +.0005/0 over .2510) plus that interference.
KNURL_TPI = 40
KNURL_DESIGNATION = f"{KNURL_TPI} TPI"
KNURL_BLANK_DIA = 6.2738  # .247, turned before knurling (process only)
# The blank is a process size: charged at the title block's .XXX row.
KNURL_BLANK_DIA_MAX = KNURL_BLANK_DIA + printed_band_mm(3, unit=UNIT)
KNURL_DIA = 6.3754  # .2510 REF: the collar's reamer, line to line
KNURL_DIA_PLACES = 4
KNURL_INTERFERENCE = (0.0254, 0.0635)  # .0010-.0025 diametral, over the bore
KNURL_DIA_BAND = (
    max(REAM_H7) + max(KNURL_INTERFERENCE),
    min(REAM_H7) + min(KNURL_INTERFERENCE),
)  # +.0030/+.0010, analysis only: crests .2520-.2540
KNURL_DIA_MAX = KNURL_DIA + max(KNURL_DIA_BAND)
KNURL_DIA_MIN = KNURL_DIA + min(KNURL_DIA_BAND)
if KNURL_INTERFERENCE[1] - KNURL_INTERFERENCE[0] < 0.0254 - 1e-9:
    raise AssertionError("MHA-PD-08's knurl interference range is narrower than .001")
# The collar passes the stud before it meets the crests.
if max(THREAD_BLANK_LIMITS) >= KNURL_DIA + min(REAM_H7) - 1e-9:
    raise AssertionError("MHA-PD-08's largest 2A stud does not pass the collar's bore")
# No frame on the knurl (Codjiflo r2 P2 on #3914): nothing fails without
# one.  The gear's teeth are cut before the band is knurled, so the cutter
# never meets the crests (KNURL_CUTTER_AIR_MIN below), and the collar's
# stacks on the crests (its rear mouth over the neck's root corner, its rear
# face's bearing on the gear) close by far more than the crests' runout.
# Unframed, the crests are charged the shop's turned-shaft runout to A,
# as every unframed turned section of this shaft is.
GEOMETRIC_TOLERANCES_IN: dict[str, str] = {}
GEOMETRIC_TOLERANCES_MM: dict[str, float] = {}
KNURL_TOTAL_RUNOUT = shaft_turned_runout_mm()
# Pattern runout is a toothspace inspection.
TOOTH_SPACE_RUNOUT_TIR_MM = toothspace_runout_tir_mm()
# The printed limit never exceeds the booked one: floored to the plain .001
# inch step (the shared grade is .002, delegated ruling 2026-11-07 (Main) F3).
TOOTH_SPACE_RUNOUT_TIR_TEXT = inch_text(inch_floor_mm(TOOTH_SPACE_RUNOUT_TIR_MM, 3), 3)
TOOTH_SPACE_GAUGE_PIN_DIA_MM = 1.016  # .040; use the actual certified diameter


def tooth_space_gauge_contacts(actual_pin_dia_mm: float) -> tuple[GaugeContact, ...]:
    """Qualify the actual certified pin against every accepted finite corner."""
    return tuple(
        toothspace_gauge_contact_mm(profile, actual_pin_dia_mm)
        for profile in _PROFILE_CORNERS
    )


_GAUGE_CORNERS = tooth_space_gauge_contacts(TOOTH_SPACE_GAUGE_PIN_DIA_MM)
TOOTH_SPACE_GAUGE_ROOT_AIR_MIN_MM = min(c.root_air_mm for c in _GAUGE_CORNERS)
TOOTH_SPACE_GAUGE_TIP_AIR_MIN_MM = min(c.tip_air_mm for c in _GAUGE_CORNERS)
# Spacing is held by the dividing head and is not inspected; one pin in
# every space on a radial indicator catches eccentricity and gross slips.
TOOTH_SPACE_CALLOUT_PROPERTY = "Tooth Space Inspection"
TOOTH_SPACE_CALLOUT = "\n".join(
    (
        f"TOOTH SPACE RUNOUT {TOOTH_SPACE_RUNOUT_TIR_TEXT} TIR TO A",
        f"\u00d8{inch_text(TOOTH_SPACE_GAUGE_PIN_DIA_MM, 3)} PIN, ALL {TEETH} SPACES",
    )
)
_GAUGE_CONTACT = toothspace_gauge_contact_mm(STOCK_PROFILE, TOOTH_SPACE_GAUGE_PIN_DIA_MM)
_GAUGE_COS = math.cos(math.pi / TEETH)
_GAUGE_SIN = math.sin(math.pi / TEETH)
_GAUGE_X, _GAUGE_Y = _GAUGE_CONTACT.flank_point_mm
TOOTH_SPACE_CALLOUT_POINT_MM = (
    _GAUGE_COS * _GAUGE_X - _GAUGE_SIN * _GAUGE_Y,
    _GAUGE_SIN * _GAUGE_X + _GAUGE_COS * _GAUGE_Y,
    0.0,
)
# The knurl's front: printed as a station from the tip face (KNURL_FRONT_
# FROM_TIP, .XXX), so from F it is the difference of two .XXX stations, at
# the .XX row's ±.010 (KNURL_FRONT_FROM_F_PLACES, asserted below).  Its
# stacks (the knurl's engaged length in the collar, the thumbnut's step air,
# the thread relief) all hold at that band.  .09: at its .10 limit the knurl
# still ends inside the shortest fitted collar body (.110 less the bore
# mouth's break), so the press never loads the thin pilot
# (pd_transgear_drive_collar_spec).
KNURL_FRONT_FROM_F = 2.286  # .09
KNURL_FRONT_FROM_F_PLACES = 2
KNURL_FRONT_FROM_TIP = TIP_STATION - KNURL_FRONT_FROM_F  # .680

# Turned neck at F: the knurl wheel's run-out and the collar's seat.  The
# knurl ends in it, so no raised crest stands at F under the collar's rear
# face, and the shaft's root corner at F stays inside the collar's bore.
# Nothing fits on it: Ø.20 at the .XX row; its width at .XXX (.025 still
# clears the wheel's last tooth, .035 still leaves the band its engaged
# length).
FRONT_RELIEF_DIA = 5.08  # .20
FRONT_RELIEF_DIA_PLACES = 2
FRONT_RELIEF_DIA_MAX = FRONT_RELIEF_DIA + printed_band_mm(
    FRONT_RELIEF_DIA_PLACES, unit=UNIT
)
FRONT_RELIEF_DIA_MIN = FRONT_RELIEF_DIA - printed_band_mm(
    FRONT_RELIEF_DIA_PLACES, unit=UNIT
)
FRONT_RELIEF_AREA_MIN = math.pi * FRONT_RELIEF_DIA_MIN**2 / 4.0
FRONT_RELIEF_WIDTH = 0.762  # .030
FRONT_RELIEF_WIDTH_PLACES = 3
# Neck corners print R.004 MAX (rule 16): modeled corner is the max allowed
# radius, with " MAX" suffix and no native tolerance.
FRONT_CORNER_RADIUS_MAX = 0.1016  # .004
FRONT_CORNER_RADIUS = FRONT_CORNER_RADIUS_MAX
FRONT_CORNER_RADIUS_PLACES = 3
FRONT_CORNER_RADIUS_TOL_TYPE = SINGLE_LIMIT_TOL_TYPE  # sharp up to R.004
FRONT_RELIEF_WIDTH_MIN = FRONT_RELIEF_WIDTH - printed_band_mm(
    FRONT_RELIEF_WIDTH_PLACES, unit=UNIT
)
FRONT_RELIEF_WIDTH_MAX = FRONT_RELIEF_WIDTH + printed_band_mm(
    FRONT_RELIEF_WIDTH_PLACES, unit=UNIT
)
KNURL_LENGTH = KNURL_FRONT_FROM_F - FRONT_RELIEF_WIDTH  # REF only
# The knurl's shortest band: its front's .XX low limit to the widest neck.
# The collar's body covers all of it (pd_transgear_drive_collar_spec), so
# this is the press's engaged length.
KNURL_LENGTH_MIN = (
    KNURL_FRONT_FROM_F - printed_band_mm(KNURL_FRONT_FROM_F_PLACES, unit=UNIT)
    - FRONT_RELIEF_WIDTH_MAX
)
if FRONT_RELIEF_WIDTH_MIN <= 2.0 * FRONT_CORNER_RADIUS_MAX:
    raise AssertionError("the front neck has no straight floor between its corner radii")
if FRONT_RELIEF_DIA_MAX >= KNURL_BLANK_DIA:
    raise AssertionError("the front neck leaves the knurl wheel no run-out")

# --- Thread relief: single-point tool exit and thumbnut clearance (R9-53) ----
# Owner ruling 2026-11-05 (Pedro): single-point the UNC-2A thread on the
# lathe (no die). Full thread ends at PLAIN_CORE in front of F, printed from
# the tip face (THREAD_END_FROM_TIP, .XXX) so its distance from F sits at .XX
# (PLAIN_CORE_PLACES). The relief gives tool-exit clearance below the thread
# root; at the collar's rearward stop the thumbnut runs on full thread or over
# this relief. Single-pointing drops the die's 1.5-pitch lead while keeping the
# relief and both shoulder stations.
# .21 (not .20): the 3/16-wide 40 TPI knurl wheel, set against F, must end
# inside the relief at the thread end's shortest printed station.
PLAIN_CORE = 5.334  # .21
PLAIN_CORE_PLACES = 2
THREAD_END_FROM_TIP = TIP_STATION - PLAIN_CORE  # .560
# Each F-referenced stud station is two .XXX stations from the tip apart, so
# its band is twice the .XXX row's: no wider than the .XX row its stacks
# (here, the collar's and the thumbnut's) charge.
if 2.0 * _STUD_STATION_BAND > min(
    printed_band_mm(KNURL_FRONT_FROM_F_PLACES, unit=UNIT),
    printed_band_mm(PLAIN_CORE_PLACES, unit=UNIT),
) + 1e-9:
    raise AssertionError(
        "MHA-PD-08 knurl front or thread end from F, two .XXX stations from "
        "the tip, is looser than the band its stacks charge"
    )
# Ø.170 at .XXX (.165-.175): clears the thumbnut's 2B minor and exits below
# the .1802 thread-root estimate (.17 at .XX would reach .180, a hair from
# it), while keeping bending strength over the stud's smallest section.
RELIEF_DIA = 4.318  # .170
RELIEF_DIA_PLACES = 3
RELIEF_DIA_MAX = RELIEF_DIA + printed_band_mm(RELIEF_DIA_PLACES, unit=UNIT)
RELIEF_DIA_MIN = RELIEF_DIA - printed_band_mm(RELIEF_DIA_PLACES, unit=UNIT)
_KNURL_FRONT_TOL = printed_band_mm(KNURL_FRONT_FROM_F_PLACES, unit=UNIT)
_PLAIN_CORE_TOL = printed_band_mm(PLAIN_CORE_PLACES, unit=UNIT)
RELIEF_WIDTH_MIN = (PLAIN_CORE - _PLAIN_CORE_TOL) - (
    KNURL_FRONT_FROM_F + _KNURL_FRONT_TOL
)  # .19 - .10 = .09
if RELIEF_WIDTH_MIN <= 0.0:
    raise AssertionError("MHA-PD-08 thread relief must separate the knurl and full thread")
if RELIEF_DIA_MAX > THREAD_ROOT_2A_MIN + 1e-9:
    raise AssertionError(
        f"MHA-PD-08 thread relief / root estimate: the largest relief "
        f"Ø{RELIEF_DIA_MAX:.3f} stands above the deepest thread-root estimate "
        f"Ø{THREAD_ROOT_2A_MIN:.3f}"
    )
# Nut clamp crosses the relief; drive torque enters the knurl behind it.
THREAD_STRESS_AREA = math.pi / 4.0 * (THREAD_MAJOR - 0.9743 * THREAD_PITCH) ** 2
RELIEF_AREA_MIN = math.pi / 4.0 * RELIEF_DIA_MIN**2
RELIEF_AREA_RATIO_MIN = RELIEF_AREA_MIN / THREAD_STRESS_AREA

# --- Journal: .249, turned to the MHA-PD-28 bush's .249 reamed bore ----------
# #290 fit D8 (owner ruling 2026-10-30: 6 mm -> .249): the bush (reamed after
# it is pressed into the arm plate) takes the .2490 reamer (tools.reamer-2490,
# on hand, Shars 404-7303 set); the cup's pilot is an end-milled bonded seat.
# Drawing-guidelines rule 4, form 2 (made to fit): turned last to the bush bore
# and tried in it; prints REF. JOURNAL_DIA_BAND is the analysis band (unprinted):
# .002 looser triples bore shake (paid by reducer backlash and collar-air tilt
# in pd_cluster_air) and opens the cup bond gap past LOCTITE 641's limit
# (pd_transgear_knob_cup_spec).
JOURNAL_DIA = 6.3246  # .249
JOURNAL_DIA_BAND = SHAFT_G6_3_TO_6_MM  # analysis: -.0002/-.0005
JOURNAL_DIA_PLACES = 4
# The cup's front face, from the pinion's rear face (R9-25): the thrust ring +
# the bush's hub face to rear face + the .008 end float, the cup running that
# far behind the bush's rear face at the stack pose.  The float is set at
# fit-up (owner ruling 2026-11-20 (Pedro), #2425): the cup's front face is
# faced until its pilot depth is the journal's measured stand-out less the
# float, and accepted within END_FLOAT_SET_TOL, so the journal's length does
# not enter it.
END_FLOAT = 0.2032  # .008
END_FLOAT_SET_TOL = 0.0508  # .002
CUP_FACE_STATION = RING_LENGTH + BUSH.LENGTH + END_FLOAT  # 1.418
# Where the fitter sets the cup on a real stack: the ring's and the bush's
# own bands, and the float's acceptance.
CUP_FACE_STATION_BAND = RING_LENGTH_TOL + BUSH.LENGTH_BAND + END_FLOAT_SET_TOL
# The journal ends JOURNAL_STANDOUT behind the bush's rear face at stack pose
# (cup fitted pilot .132 plus end float). JournalLength (pinion rear face to
# rear end) is controlled at .XX so stand-out reads one two-place band; overall
# from the tip prints as .XX REF.
JOURNAL_STANDOUT = 3.556  # .140
JOURNAL_LENGTH = RING_LENGTH + BUSH.LENGTH + JOURNAL_STANDOUT  # 1.550
JOURNAL_LENGTH_PLACES = 2  # controlled, pinion rear face to rear face
OVERALL_LENGTH_PLACES = 2  # reference, tip face to rear face
# Retains the .001 face-width allowance alongside ±.01 so the .011 stand-out
# band stays conservative against MHA-PD-16's printed fitted pilot range.
_JOURNAL_LENGTH_BAND = (
    printed_band_mm(JOURNAL_LENGTH_PLACES, unit=UNIT) + FACE_WIDTH_BAND
)
# The stand-out on a real stack, the pinion pushed forward onto the ring and
# the ring onto the bush's hub face: the journal's, the ring's and the bush's
# bands.  The cup's facing at fit-up takes it up
# (pd_transgear_knob_cup_spec.FACING_REMOVAL, never negative).
JOURNAL_STANDOUT_BAND = _JOURNAL_LENGTH_BAND + RING_LENGTH_TOL + BUSH.LENGTH_BAND
JOURNAL_DIA_MIN = JOURNAL_DIA + min(JOURNAL_DIA_BAND)
# The journal's root at the pinion's rear face (PinionRear), where the
# MHA-PD-15 thrust ring seats: R.004 MAX (owner audit 2026-11-29,
# inside-corner seats: the title block's R.040 would lift the ring, whose
# bore rides the journal).  The sharp-nose tool makes it, as the neck's
# corners; modelled at the limit, a tangent arc in the journal's profile,
# " MAX" its suffix with no native tolerance.  The ring's two bore mouths
# carry a 45° chamfer whose least leg covers it (a 45° chamfer of leg c
# clears a root fillet of radius r once c >= r, with the ring pushed onto
# the journal).  The gear cutter's run-out over the journal
# (JOURNAL_CUTTER_AIR_MIN, .0045) may skim the corner's top: that only
# sharpens a MAX.
JOURNAL_CORNER_RADIUS_MAX = 0.1016  # .004
JOURNAL_CORNER_RADIUS_PLACES = 3
JOURNAL_CORNER_RADIUS_TOL_TYPE = SINGLE_LIMIT_TOL_TYPE
# The least chamfer covers the largest root by at least the shop's .001
# size reading (tolerance-policy.md: a margin under it is no evidence).
JOURNAL_ROOT_MOUTH_MARGIN = min(RING_MOUTH_CHAMFER_LIMITS) - JOURNAL_CORNER_RADIUS_MAX
if JOURNAL_ROOT_MOUTH_MARGIN < 0.0254 - 1e-9:
    raise AssertionError("MHA-PD-15's bore mouth rides MHA-PD-08's journal root")

# --- Rear tap: the MHA-PD-VN-71 #2-56 on the axis -----------------------------
# Blind #2-56 UNC, drilled #50 and cut with the owned OSG bottoming tap
# (G9665591) in the journal's rear chucking, on the turned journal's own axis,
# so its wall pays no drill run-off.  Rule 12: the full thread prints as a
# MIN, the deeper tap drill as its own .XX depth; a bottoming tap's two-pitch
# lead stays inside the shallowest drill.
REAR_TAP_THREAD = "#2-56"
REAR_TAP_PITCH = MM_PER_IN / 56.0
REAR_TAP_FULL_THREAD_MIN = 8.636  # .34
REAR_TAP_DRILL_DIA = 1.778  # #50, .070
REAR_TAP_DRILL_DEPTH = 10.668  # .42
REAR_TAP_DRILL_DIA_PLACES = 3
REAR_TAP_DEPTH_PLACES = 2
REAR_TAP_SPEC = HoleSpec(
    "tapped_bottoming",
    REAR_TAP_THREAD,
    end="blind",
    depth_mm=REAR_TAP_DRILL_DEPTH,
    thread_class="2B",
    overrides_mm={"ThreadDepth": REAR_TAP_FULL_THREAD_MIN},
)
if blind_cut_dia_mm(REAR_TAP_SPEC) != REAR_TAP_DRILL_DIA:
    raise AssertionError("MHA-PD-08's rear tap drill is not the wizard's #50")
REAR_TAP_LEAD_ROOM_MIN = (
    REAR_TAP_DRILL_DEPTH
    - printed_band_mm(REAR_TAP_DEPTH_PLACES, unit=UNIT)
    - REAR_TAP_FULL_THREAD_MIN
    - 2.0 * REAR_TAP_PITCH
)
if REAR_TAP_LEAD_ROOM_MIN < 0.0:
    raise AssertionError("MHA-PD-08's rear tap drill leaves the bottoming tap no lead")
# Rule 17: the journal's wall over the thread's basic major, at the smallest
# g6 journal (.0813 against the .080 target).
REAR_TAP_WALL_WORST = (JOURNAL_DIA_MIN - THREAD_MAJOR_MM[REAR_TAP_THREAD]) / 2.0
if REAR_TAP_WALL_WORST < WALL_TARGET_MM - 1e-9:
    raise AssertionError(
        f"MHA-PD-08's journal wall over the rear tap {REAR_TAP_WALL_WORST:.4f} mm "
        "is under the .080 target"
    )
_REAR_TAP_R = REAR_TAP_DRILL_DIA / 2.0
REAR_TAP_VOLUME = math.pi * _REAR_TAP_R**2 * (
    REAR_TAP_DRILL_DEPTH + _REAR_TAP_R * DRILL_POINT_H / 3.0
)

# --- Rear end chamfer: the journal end seats flat on the cup's web ----------
# Explicit .015 X 45° chamfer (rule 16): its .010 min leg clears the MHA-PD-16
# pilot's R.005 MAX floor corner (c >= r for 45°, asserted in
# pd_transgear_knob_cup_spec), seating the rear face flat on the web. Stays
# within the tap mouth's discounted first pitch and break so full-thread wall
# is preserved.
REAR_CHAMFER = 0.381  # .015
REAR_CHAMFER_PLACES = 3
REAR_CHAMFER_MIN = REAR_CHAMFER - printed_band_mm(REAR_CHAMFER_PLACES, unit=UNIT)
REAR_CHAMFER_MAX = REAR_CHAMFER + printed_band_mm(REAR_CHAMFER_PLACES, unit=UNIT)
# Printed by its own sketch dimension (JournalProfile RearChamferSize, the
# axial leg), which the drawing places under the rear end with " X 45°" and
# the function of its third place (draw_pd_transgear_knob_shaft
# REAR_CHAMFER_FUNCTION).  .XXX: the title block's ±.005 holds .010-.020.
if REAR_CHAMFER_MAX > REAR_TAP_PITCH + EDGE_BREAK_MAX + 1e-9:
    raise AssertionError(
        "MHA-PD-08's rear chamfer runs past the tap mouth's discounted thread"
    )
# The rear face's flat land, between the chamfer and the tap mouth's break.
REAR_FACE_LAND_MIN = (
    JOURNAL_DIA_MIN / 2.0 - REAR_CHAMFER_MAX
    - (THREAD_MAJOR_MM[REAR_TAP_THREAD] / 2.0 + EDGE_BREAK_MAX)
)
if REAR_FACE_LAND_MIN <= 0.0:
    raise AssertionError("MHA-PD-08's rear face has no flat land on the cup's web")
REAR_CHAMFER_VOLUME = math.pi * REAR_CHAMFER**2 * (
    JOURNAL_DIA / 2.0 - REAR_CHAMFER / 3.0
)

# --- Local stations along +Z, from F ------------------------------------------
TIP_Z = -TIP_STATION
KNURL_FRONT_Z = -KNURL_FRONT_FROM_F
KNURL_REAR_Z = -FRONT_RELIEF_WIDTH
THREAD_END_Z = -PLAIN_CORE
PINION_REAR_Z = FACE_WIDTH
CUP_FACE_Z = PINION_REAR_Z + CUP_FACE_STATION  # at the stack pose
REAR_END_Z = FACE_WIDTH + JOURNAL_LENGTH
OVERALL_LENGTH = REAR_END_Z - TIP_Z  # 2.552

# The gear cutter runs out in front of F over the neck, the knurl's band and
# the stud.  The teeth are cut before the band is knurled (the raw crests,
# about Ø.259, and even the finished crests' analysis maximum would stand
# within .001 of the cutter's root), so the cutter meets the band's turned
# blank at its .XXX-row maximum.  Each section is charged the shop's
# turned-shaft runout to A (none is framed), the tooth-space TIR and the
# profile geometry error (#3902: "stud major .250 clears the 15T root"), and
# each air holds at least the shop's .001 size reading (tolerance-policy.md,
# "Checks in spec modules and tests"; Codjiflo r1 P2 on #3914).
_TURNED_RUNOUT = shaft_turned_runout_mm()
_PROFILE_ERROR = max(p.geometry_error_bound_mm for p in _PROFILE_CORNERS)
KNURL_CUTTER_AIR_MIN = (
    ROOT_DIA_EXACT_MIN - KNURL_BLANK_DIA_MAX - _TURNED_RUNOUT - TOOTH_SPACE_RUNOUT_TIR_MM
) / 2.0 - _PROFILE_ERROR
STUD_CUTTER_AIR_MIN = (
    ROOT_DIA_EXACT_MIN - max(THREAD_BLANK_LIMITS) - _TURNED_RUNOUT
    - TOOTH_SPACE_RUNOUT_TIR_MM
) / 2.0 - _PROFILE_ERROR
FRONT_NECK_AIR_MIN = (
    ROOT_DIA_EXACT_MIN / 2.0 - FRONT_RELIEF_DIA_MAX / 2.0
    - FRONT_CORNER_RADIUS_MAX - _TURNED_RUNOUT / 2.0
    - TOOTH_SPACE_RUNOUT_TIR_MM / 2.0
    - _PROFILE_ERROR
)
CUTTER_AIR_READING_MIN = 0.0254  # .001, the shop's size reading
if FRONT_NECK_AIR_MIN < CUTTER_AIR_READING_MIN - 1e-9:
    raise AssertionError("the finite stock cutter enters a front neck corner")
if min(KNURL_CUTTER_AIR_MIN, STUD_CUTTER_AIR_MIN) < CUTTER_AIR_READING_MIN - 1e-9:
    raise AssertionError("the finite stock cutter enters the knurl or the stud")
if not JOURNAL_DIA < OUTSIDE_DIA:
    raise AssertionError(f"the journal must stay under the {TEETH}T")

# --- Straight full-depth gaps through the face; actual Ø44.45 stock disk ---
# Owner ruling 2026-10-23 (#2034): every gap is one straight full-depth pass
# through FACE_WIDTH, the easiest set-up to machine; there is no rear endcut.
# The disk runs out in air at both ends: in front of F over the neck, the
# knurl and the stud (FRONT_NECK_AIR_MIN, KNURL_CUTTER_AIR_MIN above) and
# behind the rear face over the running journal, gated here.  The swept
# form's lowest point is the formed root, so the worst-case air over the
# largest g6 journal, charged with the tooth-space TIR to A (the journal
# itself) and the profile geometry error, is 0.114 over a 0.035 floor.
# TTC 10-289-487, 48DP PA20 #7 (14 to 16 T), the same Ø1-3/4 x 7/8-bore body
# as the #8 10-289-488; in stock at Travers, observed 2026-10-27:
# https://www.travers.com/product/ttc-10-289-487-involute-style-gear-cutter-10-289-487
CUTTER_DIA = 44.45
CUTTER_ARBOR_BORE = 22.225
CUTTER_SKU = "10-289-487"
JOURNAL_CUTTER_AIR_FLOOR = 0.035
JOURNAL_CUTTER_AIR_MIN = (
    ROOT_DIA_EXACT_MIN - (JOURNAL_DIA + max(JOURNAL_DIA_BAND))
    - TOOTH_SPACE_RUNOUT_TIR_MM
) / 2.0 - max(p.geometry_error_bound_mm for p in _PROFILE_CORNERS)
if JOURNAL_CUTTER_AIR_MIN <= JOURNAL_CUTTER_AIR_FLOOR:
    raise AssertionError(
        f"the finite stock cutter running out behind the {TEETH}T leaves "
        f"{JOURNAL_CUTTER_AIR_MIN:.4f} over the journal, under the "
        f"{JOURNAL_CUTTER_AIR_FLOOR:.3f} floor"
    )
# Tooling fixture envelope (unreferenced to any specific arbor SKU).
CUTTER_MOUNT_OD_MAX = 31.75
CUTTER_MOUNT_AIR_MIN = (
    CUTTER_DIA / 2.0 + ROOT_DEPTH_X_MIN - CUTTER_MOUNT_OD_MAX / 2.0
    - (OUTSIDE_DIA + max(OUTSIDE_DIA_BAND) + TOOTH_SPACE_RUNOUT_TIR_MM) / 2.0
)
if CUTTER_MOUNT_AIR_MIN <= 0.0:
    raise AssertionError("the actual arbor mounting envelope reaches shaft stock")

# Close the native tool only beyond the accepted blank without extending the
# working flank. Following the disc convention, the translated tip vector at
# the lowest setting minus numerical error caps the blank (the master's
# reference tooth count differs from TEETH, so its tip radius is no bound).
_MIN_SETTING_SUPPORT = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, RADIAL_SETTING_LIMITS[0]
)
CUTTER_SUPPORT_MARGIN_MIN = (
    _MIN_SETTING_SUPPORT.support_radius_max_mm
    - _MIN_SETTING_SUPPORT.geometry_error_bound_mm
    - (OUTSIDE_DIA + max(OUTSIDE_DIA_BAND)) / 2.0
)
if CUTTER_SUPPORT_MARGIN_MIN <= 0.0:
    raise AssertionError("the accepted blank leaves the finite ground cutter support")
# OUTSIDE_DIA follows pd_rack_pinion_spec.OUTSIDE_DIA: support diameter at
# lowest setting minus numerical error and upper tip band, floored to .0001 in
# (this gate verifies containment, leaving only the floor remainder). Inlined
# to avoid circularity with the span limits derived from OUTSIDE_DIA.
_FLOOR_RULE_OUTSIDE_DIA = inch_floor_mm(
    2.0 * _MIN_SETTING_SUPPORT.support_radius_max_mm
    - 2.0 * _MIN_SETTING_SUPPORT.geometry_error_bound_mm
    - OUTSIDE_DIA_BAND[0],
    OUTSIDE_DIA_PLACES,
)
if not math.isclose(OUTSIDE_DIA, _FLOOR_RULE_OUTSIDE_DIA, abs_tol=1e-9):
    raise AssertionError(
        f"the {TEETH}T blank Ø{OUTSIDE_DIA} is not the floored cutter support "
        f"Ø{_FLOOR_RULE_OUTSIDE_DIA} (the disc's tip rule)"
    )


def gear_bearing_area_lower(profile: StockFormProfile, inner_radius: float) -> float:
    """Phase-independent tooth-end area outside an enclosing removed disk.

    Caller must include edge break, relative-axis error, and transverse fit
    float in ``inner_radius``. Every gap runs straight at full depth through
    the face, so this holds at both rear tooth ends and F. Area evaluation
    error is charged conservatively twice.
    """
    if not math.isfinite(inner_radius) or inner_radius < 0.0:
        raise ValueError("bearing inner radius must be finite and nonnegative")
    if inner_radius >= profile.blank_radius_mm:
        return 0.0
    outer = math.pi * profile.blank_radius_mm**2 - TEETH * (
        profile.gap_area_mm2 + profile.gap_area_error_bound_mm2
    )
    inner = math.pi * inner_radius**2
    if inner_radius > profile.root_radius_min_mm:
        inner_profile = StockFormProfile(
            TEETH, CUTTER_TEMPLATE, inner_radius, profile.radial_translation_mm
        )
        inner -= TEETH * (
            inner_profile.gap_area_mm2 - inner_profile.gap_area_error_bound_mm2
        )
    return outer - inner


# The ring's bore runs over the full round journal: the straight-through
# cutter clears it (JOURNAL_CUTTER_AIR_MIN), so its true float is (ring ID
# max - journal min) / 2.  The bound kept here is wider, hence conservative:
# only TEETH tooth-centre caps at the journal's smallest radius less the
# pattern runout limit its offset, the nearest at most half an index pitch
# from any offset direction, solved as an exact chord enclosure.
_RING_CAP_R_MIN = JOURNAL_DIA_MIN / 2.0 - TOOTH_SPACE_RUNOUT_TIR_MM / 2.0
_RING_CAP_ANGLE = math.pi / TEETH
if not all(
    profile.contains_material(
        _RING_CAP_R_MIN * math.cos(_RING_CAP_ANGLE),
        _RING_CAP_R_MIN * math.sin(_RING_CAP_ANGLE),
    )
    for profile in _PROFILE_CORNERS
):
    raise AssertionError("the ring's declared retained journal caps are cut away")
RING_TRANSVERSE_FLOAT_MAX = math.sqrt(
    ((RING_ID + max(RING_ID_BAND)) / 2.0)**2
    - (_RING_CAP_R_MIN * math.sin(_RING_CAP_ANGLE))**2
) - _RING_CAP_R_MIN * math.cos(_RING_CAP_ANGLE)
if RING_TRANSVERSE_FLOAT_MAX < ((RING_ID + max(RING_ID_BAND)) - JOURNAL_DIA_MIN) / 2.0:
    raise AssertionError("the ring float bound is under its round-journal float")
# The ring's bore mouth is chamfered at most the title block's break.
REAR_BEARING_INNER_RADIUS_MAX = (
    (RING_ID + max(RING_ID_BAND)) / 2.0 + max(RING_MOUTH_CHAMFER_LIMITS)
    + RING_TRANSVERSE_FLOAT_MAX + TOOTH_SPACE_RUNOUT_TIR_MM / 2.0
)
REAR_BEARING_AREA_MIN = min(
    gear_bearing_area_lower(profile, REAR_BEARING_INNER_RADIUS_MAX)
    for profile in _PROFILE_CORNERS
)
if REAR_BEARING_AREA_MIN <= 0.0:
    raise AssertionError("the loose rear ring has no actual tooth-end support")


def expected_volume_bounds_mm3() -> tuple[float, float]:
    """Complete nominal shaft: plain knurl envelope, two neck fillets,
    straight full-face gaps.

    Thread uses the cosmetic-thread turned-blank convention and the knurl
    its crest envelope (line to line with the collar's bore); the rear Hole
    Wizard tap cuts its #50 drill (cylinder + 118 deg point). Gaps run
    straight through FACE_WIDTH without touching neck, knurl, or journal
    (FRONT_NECK_AIR_MIN, KNURL_CUTTER_AIR_MIN, JOURNAL_CUTTER_AIR_MIN), so
    exact 2D gap area times face width gives total removal. Raises on
    out-of-domain geometry.
    """
    r_knurl = KNURL_DIA / 2.0
    r_neck = FRONT_RELIEF_DIA / 2.0
    radius = FRONT_CORNER_RADIUS
    if not (
        0.0 < r_neck + radius < r_knurl and 2.0 * radius < FRONT_RELIEF_WIDTH
    ):
        raise ValueError("nominal neck corner geometry leaves the exact volume domain")
    # Exact quarter-torus for each concave neck transition:
    # π∫[(r+R−sqrt(R²−u²))²−r²]du, u=0..R.
    fillets = 2.0 * math.pi * (
        (2.0 - math.pi / 2.0) * r_neck * radius**2
        + (5.0 / 3.0 - math.pi / 2.0) * radius**3
    )
    # The journal's root at the pinion's rear face: one such quarter-torus
    # on the journal's radius.
    r_journal = JOURNAL_DIA / 2.0
    corner = JOURNAL_CORNER_RADIUS_MAX
    journal_root = 2.0 * math.pi * (
        (1.0 - math.pi / 4.0) * r_journal * corner**2
        + (5.0 / 6.0 - math.pi / 4.0) * corner**3
    )
    r_blank = THREAD_BLANK_DIA / 2.0
    turned = math.fsum((
        math.pi * r_knurl**2 * KNURL_LENGTH,
        math.pi * r_neck**2 * FRONT_RELIEF_WIDTH,
        fillets,
        math.pi * (RELIEF_DIA / 2.0)**2 * (PLAIN_CORE - KNURL_FRONT_FROM_F),
        math.pi * r_blank**2 * (TIP_STATION - PLAIN_CORE)
        - math.pi * TIP_CHAMFER**2 * (r_blank - TIP_CHAMFER / 3.0),
        math.pi * STOCK_PROFILE.blank_radius_mm**2 * FACE_WIDTH,
        math.pi * (JOURNAL_DIA / 2.0)**2 * JOURNAL_LENGTH,
        journal_root,
        -REAR_TAP_VOLUME,
        -REAR_CHAMFER_VOLUME,
    ))
    straight = TEETH * STOCK_PROFILE.gap_area_mm2 * FACE_WIDTH
    area_error = TEETH * STOCK_PROFILE.gap_area_error_bound_mm2 * FACE_WIDTH
    arithmetic_error = 512.0 * math.ulp(turned)
    return (
        math.nextafter(turned - straight - area_error - arithmetic_error, -math.inf),
        math.nextafter(turned - straight + area_error + arithmetic_error, math.inf),
    )


# The tip chamfer, cut to the minor of the largest accepted 2A blank, never
# grows past the one pitch the thumbnut's engagement budget already takes off
# for it (contract §7).
TIP_CHAMFER_MAX = (max(THREAD_BLANK_LIMITS) - THREAD_BASIC_MINOR) / 2.0
if TIP_CHAMFER_MAX > THREAD_PITCH + 1e-9:
    raise AssertionError(
        f"the stud tip chamfer can reach {TIP_CHAMFER_MAX:.2f}, past the one "
        f"pitch ({THREAD_PITCH:.2f}) the thumbnut engagement allows for it"
    )


# The drive collar MHA-PD-22: pressed on the knurl, its rear face on F.
DRIVE_COLLAR_NUMBER = _config.parts("pd-transgear-drive-collar")["number"]
# The knurl's callout (rule 4, form 2, the MHA-PD-28 press's form): the
# crests are turned last to the collar's bore as measured, so the Ø prints
# REF in parentheses and the interference range is the requirement; the
# knurl's designation leads.  Each line within the 40 characters the
# stud's callouts take.
KNURL_DIA_TEXT_PREFIX = "(<MOD-DIAM>"
KNURL_DIA_TEXT_SUFFIX = ")"
KNURL_CALLOUT = (
    f"STRAIGHT KNURL {KNURL_DESIGNATION}\n"
    f"PRESS FIT IN DRIVE COLLAR {DRIVE_COLLAR_NUMBER} BORE\n"
    "CRESTS TO MEASURED BORE "
    f"+{inch_text(KNURL_INTERFERENCE[0], 4)}/+{inch_text(KNURL_INTERFERENCE[1], 4)}"
)


# One running surface: the journal in the MHA-PD-28 bush bore. The knurl is
# a static press (rule 6); all other surfaces use the title block.
SURFACE_FINISHES: tuple[SurfaceFinishControl, ...] = (
    SurfaceFinishControl(
        "journal", MACHINED_UM, CylinderFace(JOURNAL_DIA), display_unit=UNIT
    ),
)

PART_DATUMS = (
    PartDatum("A", CylinderFace(JOURNAL_DIA, contains_z_mm=CUP_FACE_Z / 2.0)),
)
GEOMETRIC_CONTROLS: tuple[GeometricControl, ...] = ()

# --- Marked-dimension contract ------------------------------------------------
# ``StudProfile`` is the Right-plane revolve in front of F (the neck, the
# knurled band's crest envelope, the thread relief, the thread blank and the
# tip chamfer).  The stud chucking dimensions from its faced tip: F
# (TipStation), the knurl's front (KnurlFromTip) and the thread's end
# (ThreadEndFromTip) are stations from the tip face.  It also carries two
# construction-only witnesses, the tooth-tip blank across the face
# (OutsideDia) and the reference overall length from the tip face to the
# rear face (OverallLength), drawing-simplicity-policy.md `How the
# repository implements the guidelines`'s reference-sketch allowance, so
# every turned size imports natively beside its axial extent.  The gear's
# root envelope prints natively in an enlarged view from the tip:
# ``RootProfile``, a hidden Front-plane construction circle, carries its MIN.
# ``SpanProfile``'s driven span over two teeth stays in the model with its
# reference limits and is not marked: the span prints as a reference in
# GEAR DATA (owner ruling Q45 c).  ``JournalProfile`` is the revolve behind
# the teeth; its length, the rest of the overall, prints as a reference.
# ``GearBlank`` owns the face width, which is also the straight gaps' depth.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "GearBlank": {"FaceWidth"},
    "RootProfile": {"RootDia"},
    "StudProfile": {
        "KnurlDia",
        "KnurlFromTip",
        "FrontReliefDia",
        "FrontReliefWidth",
        "FrontCornerRadius",
        "ReliefDia",
        "ThreadEndFromTip",
        "ThreadBlankDia",
        "TipStation",
        "OutsideDia",
        "OverallLength",
    },
    "JournalProfile": {
        "JournalDia", "JournalLength", "RearChamferSize", "JournalCornerRadius",
    },
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "GearBlank": {"FaceWidth": FACE_WIDTH_PLACES},
    "RootProfile": {"RootDia": ROOT_DIA_PLACES},
    "StudProfile": {
        "KnurlDia": KNURL_DIA_PLACES,
        "KnurlFromTip": STUD_STATION_PLACES,
        "FrontReliefDia": FRONT_RELIEF_DIA_PLACES,
        "FrontReliefWidth": FRONT_RELIEF_WIDTH_PLACES,
        "FrontCornerRadius": FRONT_CORNER_RADIUS_PLACES,
        "ReliefDia": RELIEF_DIA_PLACES,
        "ThreadEndFromTip": STUD_STATION_PLACES,
        "ThreadBlankDia": THREAD_BLANK_DIA_PLACES,
        "TipStation": STUD_STATION_PLACES,
        "OutsideDia": OUTSIDE_DIA_PLACES,
        "OverallLength": OVERALL_LENGTH_PLACES,
    },
    "JournalProfile": {
        "JournalDia": JOURNAL_DIA_PLACES,
        "JournalLength": JOURNAL_LENGTH_PLACES,
        "RearChamferSize": REAR_CHAMFER_PLACES,
        "JournalCornerRadius": JOURNAL_CORNER_RADIUS_PLACES,
    },
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for names in DRAWING_PRECISION.values()
    for name, places in names.items()
}
if len(DRAWING_PRECISION_BY_NAME) != sum(map(len, DRAWING_PRECISION.values())):
    raise AssertionError("two features share a drawing-precision dimension name")
for _feature, _names in DRAWING_PRECISION.items():
    if set(_names) != DRAWING_DIMENSIONS[_feature]:
        raise AssertionError(f"{_feature}: marked dimensions without places")

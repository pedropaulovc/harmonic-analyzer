r"""MHA-PD-06 rack-pinion: the 150T brass reducer disc of the translational gearing.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` import.  The disc is
driven 15:150 by the knob shaft's finite #7/reference-14 PA20 48DP form (#2034:
15:150 replaced 12:120 at the same 1:10 feed) and
screwed to the brass hub's flange (MHA-PD-17, ``pd_transgear_disc_hub_spec``) by three #0-80 fillister
screws (MHA-PD-VN-55, McMaster 91794A055; the joint is
``pd_transgear_disc_hub_geometry``'s).  Its reamed Ø.501 bore clears the
hub's Ø.498 spigot, which passes it and seats on the pinion sleeve's
(MHA-PD-10) step face; the clearance lets MHA-PD-00 set the disc central to
the running axis before its taps are transferred.  Its front face, clamped by
the hub's flange, stands the spigot's length ahead of that step, and its rear
face stands in air ahead of the sleeve's 12T, radially clear of its tips
(R9-68).

Part frame: gear axis = Z through the origin; the Front plane (z = 0) is the
disc's FRONT face, the one the hub flange's rear face seats on; the body runs
z = 0..FACE_WIDTH, so local +Z is machine rearward.  The screw pattern's 0°
is local +X, counter-clockwise seen from +Z (``pd_transgear_disc_hub_geometry``).

The #0-80 taps are TRANSFERRED at assembly (ruling R9-9): with the disc on
the hub's spigot and the hub seated on the sleeve's step, each tap is spotted
through its MHA-PD-17 flange hole, then drilled and tapped, and disc and
flange are match-marked.
The model places the taps on the flange's bolt circle (the one authority);
the sheet prints the tap, its mouth breaks and the transfer, never the
bolt-circle position.

Decimal inch (#290): fabricated nominals are the exact millimetre values of
their printed inch sizes; the tooth form, its blank limits, span and centre
distance keep their gear-derived values and print with enough places.
"""

from __future__ import annotations

import math

import _config
from _fit_deviations import deviations
from _gear_fit_limits import gear_tip_band_mm
from _gear_quality import toothspace_runout_tir_mm
from _hole_spec import THREAD_MAJOR_MM, HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    printed_band_mm,
)
from _mcmaster_91794a055 import FILLISTER_SIZE
from paper_drive_stock_inspection import GaugeContact, toothspace_gauge_contact_mm
from pd_transgear_disc_hub_geometry import (
    BOLT_CIRCLE_DIA,
    BOLT_CIRCLE_POSITION_TOL,
    SCREW_COUNT,
    SCREW_THREAD,
    SPIGOT_CLEARANCE,
    SPIGOT_DIA,
    SPIGOT_DIA_BAND,
    screw_centres,
)
from stock_form_cutter import (
    CutterTemplate,
    StockFormProfile,
    translation_for_tangent_span,
)

MM_PER_IN = 25.4

UNIT = drawing_unit("parts/pd-rack-pinion", _config.parts("pd-rack-pinion"))


def inch_text(value_mm: float, places: int) -> str:
    """``value_mm`` as decimal-inch print text: ``.0019``, ``3.1650``."""
    text = f"{value_mm / MM_PER_IN:.{places}f}"
    return text[1:] if text.startswith("0.") else text


def inch_floor_mm(value_mm: float, places: int) -> float:
    """``value_mm`` floored onto the ``places``-place inch grid, in mm."""
    return math.floor(value_mm / MM_PER_IN * 10**places + 1e-9) / 10**places * MM_PER_IN


def inch_ceil_mm(value_mm: float, places: int) -> float:
    """``value_mm`` raised onto the ``places``-place inch grid, in mm."""
    return math.ceil(value_mm / MM_PER_IN * 10**places - 1e-9) / 10**places * MM_PER_IN


# --- gear ----------------------------------------------------------------------
TEETH = 150
DIAMETRAL_PITCH = 48.0
PRESSURE_ANGLE_DEG = 20.0
CUTTER_REFERENCE_TEETH = 135
CUTTER_TEMPLATE = CutterTemplate(
    CUTTER_REFERENCE_TEETH, DIAMETRAL_PITCH, PRESSURE_ANGLE_DEG
)
CUTTER_NUMBER = CUTTER_TEMPLATE.cutter_number
CUTTER_TOOTH_RANGE = CUTTER_TEMPLATE.teeth_range
MODULE_MM = CUTTER_TEMPLATE.module_mm
PITCH_DIA = TEETH * MODULE_MM
# These are the declared finite master's ground-root/tip premises, not a
# vendor certification of a 2.25m ground whole depth or generated actual-N form.
ADDENDUM_FACTOR = 1.0
DEDENDUM_FACTOR = 1.25
GROUND_WHOLE_DEPTH_PREMISE_MM = 2.25 * MODULE_MM
RADIAL_SETTING = 3.969  # axis-total rigid tool translation, NOT profile shift x
_SPAN_DESIGN_SETTING_BAND = (0.010, -0.010)
SPAN_TEETH = 17  # physical indexed teeth, never the cutter's reference count
SPAN_PLACES = 4
OUTSIDE_DIA_BAND = gear_tip_band_mm("standard")  # (upper, lower), finite-supported blank
OUTSIDE_DIA_PLACES = 4
_SUPPORT_PROFILE = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, RADIAL_SETTING
)
SPAN_NOMINAL = _SUPPORT_PROFILE.tangent_span_mm(SPAN_TEETH)
_SPAN_DESIGN_PROFILES = tuple(
    StockFormProfile(
        TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, RADIAL_SETTING + setting
    )
    for setting in _SPAN_DESIGN_SETTING_BAND
)
_SPAN_GEOMETRY_ERROR = max(
    StockFormProfile(
        TEETH, CUTTER_TEMPLATE, profile.support_radius_max_mm,
        profile.radial_translation_mm,
    ).geometry_error_bound_mm
    for profile in _SPAN_DESIGN_PROFILES
)
_SPAN_CORNERS = tuple(
    (
        profile.tangent_span_mm(SPAN_TEETH) - 2.0 * _SPAN_GEOMETRY_ERROR,
        profile.tangent_span_mm(SPAN_TEETH) + 2.0 * _SPAN_GEOMETRY_ERROR,
    )
    for profile in _SPAN_DESIGN_PROFILES
)
_SPAN_SENSITIVITY = 2.0 * math.sin(math.pi * SPAN_TEETH / TEETH)
_SPAN_ROUNDING_ALLOWANCE = (
    10**-SPAN_PLACES * MM_PER_IN + 4.0 * _SPAN_GEOMETRY_ERROR
) / _SPAN_SENSITIVITY
_SPAN_INVERSE_BOUNDS = (
    RADIAL_SETTING + _SPAN_DESIGN_SETTING_BAND[1] - _SPAN_ROUNDING_ALLOWANCE,
    RADIAL_SETTING + _SPAN_DESIGN_SETTING_BAND[0] + _SPAN_ROUNDING_ALLOWANCE,
)
# The blank's support: the design span's deepest corner, outward onto the
# .0001 in grid and inverted with the evaluator's error charged, is the
# lowest setting the blank is sized for. The depth of cut's deep limit
# below may not pass it.
_SUPPORT_SETTING = translation_for_tangent_span(
    TEETH,
    CUTTER_TEMPLATE,
    inch_floor_mm(min(row[0] for row in _SPAN_CORNERS), SPAN_PLACES)
    - 2.0 * _SPAN_GEOMETRY_ERROR,
    SPAN_TEETH,
    translation_bounds_mm=_SPAN_INVERSE_BOUNDS,
)
_MIN_SETTING_SUPPORT = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, _SUPPORT_SETTING
)
SUPPORT_OUTSIDE_DIA_MM = 2.0 * _MIN_SETTING_SUPPORT.support_radius_max_mm
# The finite translated tip VECTOR, not T + the reference tip radius, caps
# the blank. Floor onto the printed inch grid after paying numerical error
# at the lowest accepted T.
OUTSIDE_DIA = inch_floor_mm(
    SUPPORT_OUTSIDE_DIA_MM
    - 2.0 * _MIN_SETTING_SUPPORT.geometry_error_bound_mm
    - OUTSIDE_DIA_BAND[0],
    OUTSIDE_DIA_PLACES,
)
STOCK_PROFILE = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, OUTSIDE_DIA / 2.0, RADIAL_SETTING
)
WHOLE_DEPTH = STOCK_PROFILE.plunge_mm

# --- depth of cut (owner ruling 2026-12-02, Q51 C2) ----------------------------
# The controlled tooth size: the cutter's plunge below the nominal tip
# circle, cut to number on the mill at the table's milled row (.002 wide).
# Owner ruling 2026-12-02 (Pedro), Q51 C2 and its final band (B): disc
# PD-06 depth .0448-.0468, the knob shaft PD-08 cut to mesh with the made
# disc. The deep limit is the blank's support, floored onto the .0001 in
# grid (one more .0001 passes _SUPPORT_SETTING); the span over
# SPAN_TEETH teeth is derived from these limits and prints as a reference
# (Q45 c). (shallow, deep).
DEPTH_PLACES = 4
DEPTH_LIMITS = (0.0448 * MM_PER_IN, 0.0468 * MM_PER_IN)


def setting_for_depth(depth_mm: float) -> float:
    """The radial setting whose plunge below the nominal tip is ``depth_mm``."""
    return OUTSIDE_DIA / 2.0 - CUTTER_TEMPLATE.root_radius_mm - depth_mm


# (deep, shallow): the lowest setting first.
RADIAL_SETTING_LIMITS = (setting_for_depth(DEPTH_LIMITS[1]), setting_for_depth(DEPTH_LIMITS[0]))
if RADIAL_SETTING_LIMITS[0] < _SUPPORT_SETTING - 1e-9:
    raise AssertionError("the depth of cut's deep limit passes the blank's support")
RADIAL_SETTING_BAND = (
    RADIAL_SETTING_LIMITS[1] - RADIAL_SETTING,
    RADIAL_SETTING_LIMITS[0] - RADIAL_SETTING,
)


def manufactured_profiles() -> tuple[StockFormProfile, ...]:
    """The depth-of-cut limits crossed with the supported blank limits."""
    return tuple(
        StockFormProfile(TEETH, CUTTER_TEMPLATE, (OUTSIDE_DIA + tip) / 2.0, setting)
        for setting in RADIAL_SETTING_LIMITS
        for tip in OUTSIDE_DIA_BAND
    )


_PROFILE_CORNERS = manufactured_profiles()
ROOT_DIA = 2.0 * STOCK_PROFILE.root_radius_min_mm
ROOT_ENVELOPE_DIA_MM = (
    2.0 * STOCK_PROFILE.root_radius_min_mm,
    2.0 * STOCK_PROFILE.root_radius_max_mm,
)
ROOT_DIA_MIN = min(2.0 * profile.root_radius_min_mm for profile in _PROFILE_CORNERS)
ROOT_DEPTH_X_MIN = min(
    profile.root_point(profile.root_half_angle_rad)[0]
    for profile in _PROFILE_CORNERS
)
TIP_LAND_MIN = min(profile.tip_land_mm for profile in _PROFILE_CORNERS)
FINITE_GROUND_TIP_AIR_MIN = min(
    profile.support_radius_max_mm - profile.blank_radius_mm
    for profile in _PROFILE_CORNERS
)
for _profile in _PROFILE_CORNERS:
    _profile.require_tip_land(0.25 * MODULE_MM)
    _profile.tangent_span_mm(SPAN_TEETH)  # actual blank-clipped finite contacts
    if (
        _profile.support_radius_max_mm - _profile.blank_radius_mm
        <= _profile.geometry_error_bound_mm
    ):
        raise AssertionError(f"finite #{CUTTER_NUMBER} ground tip/closure reaches the accepted blank")

# The span over SPAN_TEETH teeth the depth limits give, the evaluator's
# error charged, outward onto the .0001 in grid: a reference (Q45 c). The
# native span keeps it as its model limits; the sheet prints it in
# parentheses.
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
SPAN_TOL_TYPE = 3  # swTolType_e.swTolLIMIT
SPAN_PREFIX = f"SPAN {SPAN_TEETH} TEETH "


# One certified pin, re-seated in every physical space, measures pattern
# eccentricity on a radial indicator. A freely translated span cannot do so.
TOOTH_SPACE_GAUGE_PIN_DIA_MM = 1.016  # .040 nominal; use the actual certified diameter
# The assembled limit about the running axis (the stock-form quality grade),
# which MHA-PD-00's disc-transfer step sets and accepts; the mesh stack books
# it.  Printed at three inch places, floored so it never exceeds the booking.
TOOTH_SPACE_RUNOUT_TIR_MM = toothspace_runout_tir_mm()
TOOTH_SPACE_RUNOUT_TIR_TEXT = inch_text(inch_floor_mm(TOOTH_SPACE_RUNOUT_TIR_MM, 3), 3)


def tooth_space_gauge_contacts(actual_pin_dia_mm: float) -> tuple[GaugeContact, ...]:
    """Qualify actual certified pin contact over every accepted finite corner."""
    return tuple(
        toothspace_gauge_contact_mm(profile, actual_pin_dia_mm)
        for profile in manufactured_profiles()
    )


_GAUGE_CORNERS = tooth_space_gauge_contacts(TOOTH_SPACE_GAUGE_PIN_DIA_MM)
TOOTH_SPACE_GAUGE_ROOT_AIR_MIN_MM = min(contact.root_air_mm for contact in _GAUGE_CORNERS)
TOOTH_SPACE_GAUGE_TIP_AIR_MIN_MM = min(contact.tip_air_mm for contact in _GAUGE_CORNERS)


# The physical reducer's assembled axis datum. Both gears are shop-cut
# 48DP PA20 standard forms (the knob's 15T by a #7 cutter, this disc by a
# #1 cutter), so the centre takes ordinary fine-pitch practice: nominal
# plus a positive allowance, never minus, since a close centre binds
# (MISUMI Mech Lab, "Center to Center Spacing for Shafts with Spur Gears":
# fine pitch +0.002 in / -0); the allowance is the catalogue +0.05
# (owner ruling 2026-10-27, option A: standard gears take the standard band).
# MHA-PD-00 VIEW K's setting circle about S is wider
# (stock_form_quality.reducer_k_setting_diameter_mm, Ø.008, owner ruling
# 2026-11-08 (Pedro), #2144 item 5.3): this band, along S-K, is the tighter
# of the two, and the mesh sets it.
# paper_drive_mesh_check.reducer_mesh over the printed bands (tooth
# thickness at the manufactured_profiles corners, both 0.05 TIR tooth-space
# runouts) bounds the usable centres to 43.737..43.851 (standard centre
# 43.656): below, the largest disc tip reaches past the knob pinion's
# interference point at the tight extreme; above, the contact ratio at the
# minimum tips falls below 1.2. 43.794 is that window's midpoint (owner
# ruling #2034: 15:150 opens it from the 12:120's 0.008 to 0.114), and the
# whole set band 43.794..43.844 meets the full design floors (owner ruling
# on #2034 x #2011: 43.794 +0.050/-0, aim mid-band): CR 1.305 / 1.214 and
# an interference margin of 0.166 at the nominal end, CR 1.214 / 1.123 at
# the far end.
MESH_PINION_TEETH = 15
MESH_ANGLE_DEG = -168.0
CENTRE_DISTANCE = 43.794
# The setting the arm and plate sheets point at: the knob bore is held this
# band from the pin bore when the pair is match-drilled, and must still be
# there with the plate screwed down. Its top is .002 in exactly (43.8448,
# inside the 43.851 contact-ratio limit).
CENTRE_DISTANCE_SET_BAND_IN = 0.002
CENTRE_DISTANCE_WINDOW = (
    CENTRE_DISTANCE, round(CENTRE_DISTANCE + CENTRE_DISTANCE_SET_BAND_IN * 25.4, 6)
)
# (upper, lower) deviations from CENTRE_DISTANCE, as every band here.
CENTRE_DISTANCE_SET_BAND = (round(CENTRE_DISTANCE_WINDOW[1] - CENTRE_DISTANCE, 6), 0.0)
CENTRE_DISTANCE_SET_TEXT = (
    f"{CENTRE_DISTANCE:.3f} +{CENTRE_DISTANCE_SET_BAND[0]:.3f}/-0"
)
# The limits the trial mesh may move the plate to (MHA-PD-00 arm-plate-located):
# the plate, still only clamped, moves one TRIAL_STEP away from S for a tight
# spot and one toward S if the shake reads over its ceiling, never past these
# limits of DETAIL K's S to N. Owner ruling 2026-11-24, audit part 2 question
# C1: "Yes, the trial may move the plate within those limits." (.001 away
# from S for a tight spot, .001 toward S if the shake reads over .008; never
# above +.002 nor below -.001 of DETAIL K). The DRO still aims at the middle
# of the set band above; this band only adds the -.001 the trial may reach.
# Every reducer_mesh gate holds at its bottom, 43.7686
# (paper_drive_mesh_check.reducer_trial_low_mesh).
CENTRE_DISTANCE_TRIAL_STEP_IN = 0.001
CENTRE_DISTANCE_TRIAL_BAND_IN = (CENTRE_DISTANCE_SET_BAND_IN, -0.001)
# (upper, lower) deviations from CENTRE_DISTANCE.
CENTRE_DISTANCE_TRIAL_BAND = tuple(
    round(value * 25.4, 6) for value in CENTRE_DISTANCE_TRIAL_BAND_IN
)
CENTRE_DISTANCE_TRIAL_WINDOW = (
    round(CENTRE_DISTANCE + CENTRE_DISTANCE_TRIAL_BAND[1], 6),
    round(CENTRE_DISTANCE + CENTRE_DISTANCE_TRIAL_BAND[0], 6),
)
if CENTRE_DISTANCE_TRIAL_WINDOW[1] != CENTRE_DISTANCE_WINDOW[1]:
    raise AssertionError("the trial may not move the plate above the set band's top")
STANDARD_CENTRE_DISTANCE = (TEETH + MESH_PINION_TEETH) * MODULE_MM / 2.0
CENTRE_EXTENSION = CENTRE_DISTANCE - STANDARD_CENTRE_DISTANCE

# --- disc body -----------------------------------------------------------------
FACE_WIDTH = 2.9972  # .118
# Printed .XXX, functional (R9-5): the hub may never stand proud of the
# sleeve nose, and that stack reads the disc thickness.
FACE_WIDTH_PLACES = 3
# Clears the hub's spigot (MHA-PD-17, pd_transgear_disc_hub_geometry): the
# bore reamed with a .4800 chucking reamer (tools.reamer-4800, to order, not
# owned) over the spigot turned under it.  The clearance is the
# set-at-assembly route of the tooth space runout
# (PART_TOOTH_SPACE_RUNOUT_TIR_MM below).  Owner ruling 2026-11-08 (Pedro),
# #2144 item 3.1 (Q-PD06-1 option B: a clearance bore, disc set central at
# assembly).  Owner ruling 2026-11-29 (#3902, H2, refined for rules 17/18:
# BC .70 per video .69, spigot/disc bore reduced): the bore goes from .501
# to .480 and the spigot from .498 to .477, the smallest spigot whose
# finished wall over the hub's bore holds the .060 floor, so the taps on
# the video's Ø.70 circle keep as much web as that floor allows.
# The sheet prints the reamer's size and no band (drawing-guidelines.md
# rule 4, form 2): the hub's
# spigot is turned to it (MHA-PD-17 note 4 prints the clearance, the
# acceptance, once).  BORE_BAND is the ANALYSIS band, what
# the reamer is taken to cut in the .118 sheet, never a printed limit.
# What fails if the hole is .002 looser: the #0-80 taps' finished web to
# the bore (TAP_TO_BORE_WALL_FINISHED below, already the owner-accepted
# shortfall RV-03) loses .001 more.
BORE_DIA = 12.192  # .480
BORE_BAND = (0.0508, 0.0)  # analysis (upper, lower) deviations: +.002/0
BORE_PLACES = 3

_BAND = {places: printed_band_mm(places, unit=UNIT) for places in (1, 2, 3)}
FACE_WIDTH_MIN = FACE_WIDTH - _BAND[FACE_WIDTH_PLACES]
FACE_WIDTH_MAX = FACE_WIDTH + _BAND[FACE_WIDTH_PLACES]
BORE_DIA_MIN = BORE_DIA + BORE_BAND[1]
BORE_DIA_MAX = BORE_DIA + BORE_BAND[0]

# The hub's spigot is made to this bore (drawing-guidelines rule 4, form
# 2, made to fit): MHA-PD-17 prints its size REF and the
# diametral clearance in this bore, the (least, greatest) the disc is
# centred in at assembly and that bounds how far the disc can sit off the
# hub's axis while the taps are spotted through the flange.  The spigot's
# analysis band in the hub's stacks is that clearance under this bore's.
SPIGOT_DIAMETRAL_CLEARANCE = SPIGOT_CLEARANCE  # .0030 .. .0050
if not 0.0 < SPIGOT_DIAMETRAL_CLEARANCE[0] < SPIGOT_DIAMETRAL_CLEARANCE[1]:
    raise AssertionError(
        f"MHA-PD-06 bore binds on the MHA-PD-17 spigot: {SPIGOT_DIAMETRAL_CLEARANCE}"
    )
if not (
    math.isclose(
        SPIGOT_DIA + SPIGOT_DIA_BAND[1], BORE_DIA_MIN - SPIGOT_DIAMETRAL_CLEARANCE[1]
    )
    and math.isclose(
        SPIGOT_DIA + SPIGOT_DIA_BAND[0], BORE_DIA_MAX - SPIGOT_DIAMETRAL_CLEARANCE[0]
    )
):
    raise AssertionError(
        "the MHA-PD-17 spigot's analysis band is not its clearance under this bore"
    )
DISC_OFFSET_MAX = SPIGOT_DIAMETRAL_CLEARANCE[1] / 2.0
# The part's own tooth-space runout to its bore (datum A), at the shop row
# (.001 per inch over the Ø3.17 ring, .0032).  MHA-PD-00 indicates every
# space with the pin and taps the disc central in the spigot clearance until
# the assembled limit reads, then transfers the taps.  At the tightest pair
# the disc's centre can move half the least clearance any way from the
# spigot's, which takes the whole least clearance off the TIR.  What the part
# band leaves over the assembled limit must fit inside that, the rest being
# left for the spigot's own runout on the sleeve, which the dial reads with it.
PART_TOOTH_SPACE_RUNOUT_TIR_MM = 0.1016  # .004
PART_TOOTH_SPACE_RUNOUT_TIR_TEXT = inch_text(PART_TOOTH_SPACE_RUNOUT_TIR_MM, 3)
if (
    PART_TOOTH_SPACE_RUNOUT_TIR_MM - SPIGOT_DIAMETRAL_CLEARANCE[0]
    > TOOTH_SPACE_RUNOUT_TIR_MM + 1e-9
):
    raise AssertionError(
        f"MHA-PD-06 part runout {PART_TOOTH_SPACE_RUNOUT_TIR_MM:.4f} cannot be centred to "
        f"{TOOTH_SPACE_RUNOUT_TIR_MM:.4f} in a least spigot clearance of "
        f"{SPIGOT_DIAMETRAL_CLEARANCE[0]:.4f}"
    )
# The rear face stands in air (the hub's flange clamps the front face), so
# the bore's rear edge takes the title block's break.  The front edge is
# chamfered past the spigot-to-flange corner's R.004 so the front face seats
# on the flange (pd_transgear_disc_hub_spec checks the pair): a modelled .XXX
# chamfer on the title block's row (the drawing's detail of the bore section
# shows it, a leadered note sizes it; its feature dimension is not marked).
BORE_FRONT_CHAMFER = 0.254  # .010, 45 deg
BORE_FRONT_CHAMFER_LIMITS = (
    BORE_FRONT_CHAMFER - _BAND[3],
    BORE_FRONT_CHAMFER + _BAND[3],
)  # .005-.015

# --- screw (MHA-PD-VN-55) -------------------------------------------------------------
SCREW_MAJOR_DIA, SCREW_LENGTH, _HEAD_H, _HEAD_DIA, SCREW_PITCH = FILLISTER_SIZE

# --- #0-80 taps --------------------------------------------------------------------
TAP_SPEC = HoleSpec("tapped", SCREW_THREAD)
TAP_DRILL_DIA = blind_cut_dia_mm(TAP_SPEC)
TAP_MAJOR = THREAD_MAJOR_MM[SCREW_THREAD]
if abs(TAP_MAJOR - SCREW_MAJOR_DIA) > 1e-9:
    raise AssertionError(
        "the disc tap and the MHA-PD-VN-55 screw disagree on the #0-80 major"
    )
# The tapped major's allowance over basic (contract §8, "tap major 0.025" radial).
TAP_MAJOR_ALLOWANCE = 0.05
TAP_COUNT = SCREW_COUNT
TAP_CENTRES = screw_centres()

# No countersink (R9-63): a 90° countersink opening past the .060 major
# costs at least (.060 - .047) / 2 = .0065 of full thread at its mouth on
# the .118 disc, so both mouths carry a burr break only (not modelled).  Full
# thread starts where the break's 45° leg meets the tap drill.
MOUTH_BREAK_MAX = 0.1016  # .004

# --- the tap's thread losses (contract §7) -------------------------------------
# The MHA-PD-VN-55 screws are cut to fit at assembly (R9-47): their tips stop
# inside the rear face, so the joint's engagement, the cut window and the
# stock's reach are judged in pd_vn_transgear_disc_screw_spec from these losses.
ENGAGEMENT_FLOOR_D = 1.5
MOUTH_THREAD_LOSS = MOUTH_BREAK_MAX

# --- tap to bore wall (contract §8) ---------------------------------------------
# The disc prints no tap position, so its worst case is the transfer chain:
# the flange hole's bolt-circle band (MHA-PD-17), the spot's centring in that
# hole (a #51 spotting tool in the #51 drilled hole, +.004/0), and the disc's
# offset on the spigot while it is spotted.
SPOT_CENTRING_TOL = drilled_oversize_mm(unit=UNIT) / 2.0
TAP_POSITION_ERROR = BOLT_CIRCLE_POSITION_TOL + SPOT_CENTRING_TOL + DISC_OFFSET_MAX
WALL_FLOOR = WALL_TARGET_MM
TAP_TO_BORE_WALL = BOLT_CIRCLE_DIA / 2.0 - TAP_MAJOR / 2.0 - BORE_DIA / 2.0
TAP_TO_BORE_WALL_WORST = (
    BOLT_CIRCLE_DIA / 2.0
    - TAP_POSITION_ERROR
    - (TAP_MAJOR + TAP_MAJOR_ALLOWANCE) / 2.0
    - BORE_DIA_MAX / 2.0
)
# Finished, the web also pays both mouths where it meets a face (Codjiflo,
# #2124): at the front face the bore's .010 ±.005 chamfer (its .015 leg) and
# the tap's .004 break, at the rear face the bore's title-block .010 break
# and the tap's .004.
TAP_TO_BORE_WALL_FINISHED = {
    "front face": TAP_TO_BORE_WALL_WORST
    - BORE_FRONT_CHAMFER_LIMITS[1]
    - MOUTH_BREAK_MAX,
    "rear face": TAP_TO_BORE_WALL_WORST
    - edge_break_chamfer_mm(unit=UNIT)
    - MOUTH_BREAK_MAX,
}
TAP_TO_BORE_WALL_FINISHED_MIN = min(TAP_TO_BORE_WALL_FINISHED.values())
# The web lands under the .060 floor: owner ruling 2026-11-29 (#3902, H2:
# video-faithful disc hub, accept thin walls), pd-rack-pinion.yaml RV-03,
# the value the taps' note states (rule 20).  The disc's bore can shrink no
# further (the spigot's own wall holds the floor at .480,
# pd_transgear_disc_hub_spec.BORE_WALLS_FINISHED), and the circle is the
# video's.  The web may thin to that value, never break out: the accepted
# value is the one the exception quotes.
TAP_TO_BORE_WALL_ACCEPTED_MIN = 0.049 * 25.4  # .049 finished, RV-03
if TAP_TO_BORE_WALL_FINISHED_MIN < TAP_TO_BORE_WALL_ACCEPTED_MIN - 1e-9:
    raise AssertionError(
        f"MHA-PD-06 tap to bore wall {TAP_TO_BORE_WALL_FINISHED_MIN:.3f} finished "
        f"< the owner-accepted {TAP_TO_BORE_WALL_ACCEPTED_MIN:.3f} (RV-03)"
    )
TAP_WALL_TEXT = (
    f"WALL {inch_text(inch_floor_mm(TAP_TO_BORE_WALL_FINISHED_MIN, 3), 3)} MIN TO BORE"
)

# --- sheet -------------------------------------------------------------------------
# The sheet's words live in pd_rack_pinion_callouts (drawing-only); the part
# keeps the mate number other parts' checks name.
HUB_NUMBER = "MHA-PD-17"

# Marked native model dimensions: the disc thickness, finite blank, bore
# and controlling actual-flank span.  No root diameter prints: the gear data
# gives the whole depth (REF), and a third diameter line through the bore
# crowded the bore's leader (machinist review).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "GearBlank": {"FaceWidth"},
    "GearBlankProfile": {"OutsideDia"},
    "BoreProfile": {"BoreDia"},
    "SpanProfile": {"ToothSpan"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "GearBlank": {"FaceWidth": FACE_WIDTH_PLACES},
    "GearBlankProfile": {"OutsideDia": OUTSIDE_DIA_PLACES},
    "BoreProfile": {"BoreDia": BORE_PLACES},
    "SpanProfile": {"ToothSpan": SPAN_PLACES},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for names in DRAWING_PRECISION.values()
    for name, places in names.items()
}
if {f: set(n) for f, n in DRAWING_PRECISION.items()} != DRAWING_DIMENSIONS:
    raise AssertionError("every marked MHA-PD-06 dimension needs its printed places")

# Spacing is held by the dividing head and is not inspected.  One pin read
# on a radial indicator in 12 spaces about evenly round the disc catches
# eccentricity: any evenly spaced sample catches a once-a-turn runout (owner
# rulings 2026-11-20 and 2026-11-21 (Pedro), #2665: the part sheet agrees
# with MHA-PD-00's 12-space check).  The part's control is to its bore,
# datum A, at the shop row (PART_TOOTH_SPACE_RUNOUT_TIR_MM); the assembled
# limit is MHA-PD-00's, set there by centring the disc in its spigot
# clearance.
TOOTH_SPACE_SAMPLE_SPACES = 12
TOOTH_SPACE_SAMPLE_STRIDES = (
    TEETH // TOOTH_SPACE_SAMPLE_SPACES,
    -(-TEETH // TOOTH_SPACE_SAMPLE_SPACES),
)
TOOTH_SPACE_CALLOUT_PROPERTY = "Tooth Space Inspection"
TOOTH_SPACE_CALLOUT = "\n".join(
    (
        f"TOOTH SPACE RUNOUT {PART_TOOTH_SPACE_RUNOUT_TIR_TEXT} TIR TO A",
        f"\u00d8{inch_text(TOOTH_SPACE_GAUGE_PIN_DIA_MM, 3)} PIN IN "
        f"{TOOTH_SPACE_SAMPLE_SPACES} SPACES, EVERY {TOOTH_SPACE_SAMPLE_STRIDES[0]}TH "
        f"OR {TOOTH_SPACE_SAMPLE_STRIDES[1]}TH",
    )
)

# No geometric frame: the rear face's parallelism to the clamped front face
# is held by the thickness's size envelope (rule #1, .118 ±.005), so the
# stacks that read it (the paper-drive assembly's platen air, the hub's step
# gap) take the whole thickness band.  Conservative: they also take the
# thickest disc.  Owner ruling 2026-11-08 (Pedro), #2144 item 3.1 (Q-PD06-2
# option C, the rear-face frame dropped).
REAR_FACE_PARALLELISM_BOUND_MM = FACE_WIDTH_MAX - FACE_WIDTH_MIN

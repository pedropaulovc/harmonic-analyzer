r"""The hanger's screwed joints, pivot spring and tilt, at the printed bands.

PURE DATA, no SolidWorks/COM imports.  The purchased screws' catalogue
modules stay free of their mates (their stock builds rebuild only when the
catalogue changes); this module reads both sides of each joint.  The
paper-drive assembly may import it; no part build does.

* MHA-PD-VN-57 pivot screw (90325A174, faced to fit) in the MHA-PD-07 bar's
  THROUGH #8-32 tap (user rulings 2026-10-15): the tip is faced at fit-up to
  stand TIP_RECESS below the bar's front face; no lock (owner ruling
  U-MHA-PD-VN-57-no-lock, #1194).  Engagement runs from the vendor neck's full
  thread start to the faced tip less one pitch (the repo's charge at a faced
  tip); the thinnest bar at the deepest recess is the worst, >= 1.5 D.  The
  back countersink lies inside the neck zone (R9-63); the front one lies
  beyond the tip's charged pitch.
* MHA-PD-VN-56 OVAL plate screws (verified1in stock, pre-cut OFF MECHANISM)
  use published ASME head, eccentricity, fillet and thread-length bounds.
  Critical gear-centre/seat controls remain separate; nominal CAD pose is
  not a stock-pin whole-body or positive-load retention certificate.
* The MHA-PD-20 spacer bonded (LOCTITE 638) on the MHA-PD-VN-57 shoulder, and
  the MHA-PD-VN-63 spring's room under the head: shoulder - spacer -
  spot-face floor (from the arm's front face).  The spring holds the arm on
  the spacer, so the hanger's tilt is the spacer's face parallelism, fixed
  in the bar's frame.
* The MHA-PD-VN-58 latch pin pressed to its proud height in the arm's blind
  end-face hole, set at assembly (owner decision 2026-11-19, #3124): the
  hole's reamed band keeps the press, the set window and the dowel's length
  grade bound the insertion, the shallowest still grips the pin 1.5 D and
  the deepest stops short of the hole's drill point, and the pin's full
  diameter passes the MHA-PD-14 hook strip's far face at every corner of the
  latch stack (R9-23, R9-50).
  The hook sheet prints that face's X and Y only as references, so this
  margin rests on the fit-up step (its note 3): the annealed arm is set
  square on the pin with the face at its drawn station, within the formed
  band, before the pin hole is match-drilled.
"""

from __future__ import annotations

import itertools
import math

from _column_clamp_interface import BAR_DEPTH
import pd_latch_hook_geometry as HOOK
import pd_latch_hook_spec as HOOK_SPEC
import pd_support_bar_spec as BAR
import pd_transgear_arm_geometry as ARM
import pd_transgear_arm_plate_geometry as PLATE
import paper_drive_arm_registration as REGISTRATION
import pd_vn_transgear_arm_plate_screw_spec as PLATE_SCREW
import pd_vn_transgear_pivot_screw_spec as PIVOT
import pd_vn_transgear_latch_pin_spec as LATCH_PIN
import pd_transgear_pivot_spacer_spec as SPACER
import pd_vn_transgear_pivot_spring_spec as SPRING

ENGAGEMENT_TARGET_D = 1.5


# --- MHA-PD-VN-57 pivot screw in the bar -----------------------------------------
if PIVOT.THREAD != BAR.PIVOT_TAP_THREAD:
    raise AssertionError("the pivot screw's thread is not the bar's pivot tap")
# The printed REFERENCE length is the nominal bar less the recess window's
# middle.
_RECESS_MID = sum(PIVOT.TIP_RECESS) / 2.0
if not math.isclose(PIVOT.FITTED_THREAD_LEN, BAR_DEPTH - _RECESS_MID, abs_tol=1e-9):
    raise AssertionError("the pivot screw's reference length is off the bar")
# Each countersink's loss runs to where its leg meets the tap drill (R9-63):
# the back one stays inside the neck zone, the front one beyond the tip's
# charged pitch at the shallowest recess.
_PIVOT_TAP_CSK_DEPTH = (BAR.PIVOT_TAP_CSK_DIA - BAR.PIVOT_TAP_DRILL_DIA) / 2.0
if _PIVOT_TAP_CSK_DEPTH > PIVOT.FULL_THREAD_START:
    raise AssertionError(
        "the bar tap's countersink reaches the pivot screw's full thread"
    )
if _PIVOT_TAP_CSK_DEPTH > PIVOT.TIP_RECESS[0] + PIVOT.INCOMPLETE_TIP_LEN_MAX:
    raise AssertionError("the bar's front countersink reaches the screw's full thread")
_BAR_THIN = BAR.BAR_DEPTH_MIN
_BAR_THICK = BAR.BAR_DEPTH_MAX
# Fitted thread lengths (shoulder end to faced tip) over the bar's
# as-supplied limits and the recess window.
PIVOT_FITTED_LEN_MIN = _BAR_THIN - PIVOT.TIP_RECESS[1]
PIVOT_FITTED_LEN_MAX = _BAR_THICK - PIVOT.TIP_RECESS[0]
PIVOT_ENGAGEMENT_NOMINAL = (
    PIVOT.FITTED_THREAD_LEN - PIVOT.INCOMPLETE_TIP_LEN_MAX - PIVOT.FULL_THREAD_START
)
PIVOT_ENGAGEMENT_WORST = (
    PIVOT_FITTED_LEN_MIN - PIVOT.INCOMPLETE_TIP_LEN_MAX - PIVOT.FULL_THREAD_START
)
PIVOT_ENGAGEMENT_NOMINAL_D = PIVOT_ENGAGEMENT_NOMINAL / PIVOT.THREAD_MAJOR
PIVOT_ENGAGEMENT_WORST_D = PIVOT_ENGAGEMENT_WORST / PIVOT.THREAD_MAJOR
if PIVOT_ENGAGEMENT_WORST_D < ENGAGEMENT_TARGET_D:
    raise AssertionError(
        f"MHA-PD-VN-57 worst engagement {PIVOT_ENGAGEMENT_WORST_D:.3f}D < 1.5D"
    )
# The gauged full-form tail reaches the neck's full thread at the shortest fit.
if PIVOT_FITTED_LEN_MIN - PIVOT.FULL_THREAD_START < PIVOT.THREAD_LENGTH_MIN:
    raise AssertionError("the shortest fit leaves the gauged tail inside the neck")
# Every stock length reaches the recess window in every bar, so facing
# (never adding) fits it: the bar is printed at its 3/8 CF as-supplied
# .374 +.001/-.003 (owner ruling 2026-11-21 (Pedro), #1563, option C), so
# its thickest .375 less the deepest .020 recess is the ASME-short stock's
# .355 thread exactly, with no fitter selection.
if PIVOT.STOCK_THREAD_LEN_MIN + 1e-9 < _BAR_THICK - PIVOT.TIP_RECESS[1]:
    raise AssertionError(
        "the shortest stock pivot screw cannot reach the thickest bar's recess window"
    )
# The shoulder's end ring bears on the bar outside the tap's countersink.
if not BAR.PIVOT_TAP_CSK_DIA < PIVOT.SHOULDER_DIA + PIVOT.SHOULDER_DIA_LIMITS[0]:
    raise AssertionError("the bar tap's countersink swallows the shoulder end")

# --- MHA-PD-20 spacer bonded on the MHA-PD-VN-57 shoulder --------------------------
# Bonded at the bench (owner ruling 2026-11-24, fit audit question 6; it
# was R9-71's press): a #11 drilled hole, LOCTITE 638, cured with its front
# face and the shoulder's end down together on a flat plate, so the screw
# seats both on the bar as one body: the spacer turns with the screw while
# it is tightened and is then fixed in the bar's frame, its faces'
# parallelism with it (the fit-up reads the result).  The spacer's spec
# holds the gap inside the compound's limit (SPACER.BOND_GAP).
_SHOULDER_MIN = PIVOT.SHOULDER_DIA + min(PIVOT.SHOULDER_DIA_LIMITS)

# --- MHA-PD-VN-63 spring room: shoulder - spacer - floor ------------------------
# The spring holds the arm's front face on the spacer's rear face, so the
# hanger has no end play; the room between the spot-face floor and the head
# must stay between the spring's catalogue working height and its free
# height at every printed corner.
SPRING_ROOM_NOMINAL = PIVOT.SHOULDER_LEN - SPACER.LENGTH - ARM.SPOT_FACE_FLOOR_FROM_FRONT
SPRING_ROOM_MIN = (
    PIVOT.SHOULDER_LEN
    + PIVOT.SHOULDER_LEN_LIMITS[0]
    - (SPACER.LENGTH + SPACER.LENGTH_BAND)
    - (ARM.SPOT_FACE_FLOOR_FROM_FRONT + ARM.SPOT_FACE_FLOOR_BAND)
)  # 0.719
SPRING_ROOM_MAX = (
    PIVOT.SHOULDER_LEN
    + PIVOT.SHOULDER_LEN_LIMITS[1]
    - (SPACER.LENGTH - SPACER.LENGTH_BAND)
    - (ARM.SPOT_FACE_FLOOR_FROM_FRONT - ARM.SPOT_FACE_FLOOR_BAND)
)  # 0.932
if not SPRING.WORKING_HEIGHT <= SPRING_ROOM_MIN < SPRING_ROOM_MAX < SPRING.FREE_HEIGHT:
    raise AssertionError(
        f"MHA-PD-VN-63 room {SPRING_ROOM_MIN:.4f}..{SPRING_ROOM_MAX:.4f} leaves the "
        f"spring's {SPRING.WORKING_HEIGHT:.4f}..{SPRING.FREE_HEIGHT:.4f}"
    )
if abs(SPRING.MODEL_HEIGHT - SPRING_ROOM_NOMINAL) > 1e-9:
    raise AssertionError("the spring is not modelled at the nominal room")
# [INFERENCE: the catalogue's working point read as a linear rate.]
SPRING_PRELOAD_N = (
    SPRING.RATE_N_PER_MM * (SPRING.FREE_HEIGHT - SPRING_ROOM_MAX),
    SPRING.RATE_N_PER_MM * (SPRING.FREE_HEIGHT - SPRING_ROOM_MIN),
)  # 20.6 .. 37.4

# --- MHA-PD-20 bond: what it must hold ---------------------------------------
# LOCTITE 638's ISO 10123 shear, 25 N/mm^2 minimum (TDS), derated by the
# Henkel Retaining Compound Design Guide's factors as dt_pinion_arbor_geometry
# and sm_gooseneck_spring_joint take them: 0.4 for brass (the lower of the
# pair), 0.3 for the clearance, booked at 0.25 mm diametral (the grade's
# limit; the factor only falls as the gap widens), 1.0 for a land no
# longer than its diameter; over the smallest shoulder and the shortest land.
# The margins below are therefore the margins at the #11 bore's widest gap,
# .0085 (0.216 mm), asserted under the booked 0.25 mm (delegated ruling
# 2026-11-24 (Main), D17, no precedent, #2144: the #11 stands only while the drag margin
# at the widest gap stays at 2x or more).
LOCTITE_638_SHEAR_MPA = 25.0
SPACER_BOND_CLEARANCE_FACTOR = 0.3
SPACER_BOND_CLEARANCE_FACTOR_GAP_MM = 0.25
SPACER_BOND_GAP_WIDEST = max(SPACER.BOND_GAP)  # 0.2159, .0085
if SPACER_BOND_GAP_WIDEST > SPACER_BOND_CLEARANCE_FACTOR_GAP_MM:
    raise AssertionError(
        f"MHA-PD-20's widest bond gap {SPACER_BOND_GAP_WIDEST:.4f} mm is past the"
        f" {SPACER_BOND_CLEARANCE_FACTOR_GAP_MM} mm its clearance factor is booked at"
    )
SPACER_BOND_FACTOR = 0.4 * SPACER_BOND_CLEARANCE_FACTOR * 1.0
if SPACER.BOND_LAND_MIN > _SHOULDER_MIN:
    raise AssertionError("the spacer's bond land is longer than its diameter")
SPACER_BOND_SHEAR_N = (
    LOCTITE_638_SHEAR_MPA * SPACER_BOND_FACTOR * math.pi * _SHOULDER_MIN * SPACER.BOND_LAND_MIN
)  # 199
SPACER_BOND_TORQUE_NMM = SPACER_BOND_SHEAR_N * _SHOULDER_MIN / 2.0  # 472
# The swinging arm, pressed on the rear face by the spring, tries to turn
# the ring: the greatest preload at the rim of the largest O.D.
# [INFERENCE: mu 0.5, the top of the textbook range for dry brass on steel;
# the faces are oiled.]
SPACER_FACE_FRICTION = 0.5
SPACER_DRAG_TORQUE_NMM = (
    SPACER_FACE_FRICTION * SPRING_PRELOAD_N[1] * (SPACER.OD + SPACER.OD_BAND) / 2.0
)  # 107
# Between the cure and the screw's seating on the bar the spring pushes the
# ring toward the shoulder's end with its whole preload; seated, the bar
# carries it.
SPACER_BOND_MARGIN_MIN = 2.0
SPACER_BOND_TORQUE_MARGIN = SPACER_BOND_TORQUE_NMM / SPACER_DRAG_TORQUE_NMM  # 4.4
SPACER_BOND_PUSH_MARGIN = SPACER_BOND_SHEAR_N / SPRING_PRELOAD_N[1]  # 5.3
if min(SPACER_BOND_TORQUE_MARGIN, SPACER_BOND_PUSH_MARGIN) < SPACER_BOND_MARGIN_MIN:
    raise AssertionError(
        "the MHA-PD-20 LOCTITE 638 bond does not hold the spring's drag or push:"
        f" {SPACER_BOND_TORQUE_MARGIN:.2f}, {SPACER_BOND_PUSH_MARGIN:.2f}"
    )

# --- Seated spacer face-grade enclosure --------------------------------------
# These are the spacer's geometric grades, conditional on staying seated.
# The source-qualified physical operating-domain proof owns actual masses,
# coupled loads and seat retention; preload/friction proxies do not certify it.
# Bonded with its front face in the plane that seats on the bar, the ring
# tilts the arm by its rear face's parallelism alone; the bought screw's
# shoulder end leans only the shoulder in the arm's bore
# (ARM.PIVOT_SHOULDER_END_SQUARENESS_ALLOWED), never the arm to the bar.
HANGER_TILT = (
    SPACER.REAR_FACE_PARALLELISM / SPACER.FACE_PARALLELISM_ZONE_DIA
)  # conservative angular enclosure
if ARM.PIVOT_SHOULDER_END_SQUARENESS_ALLOWED <= 0.0:
    raise AssertionError("the pivot's least clearance leaves the shoulder end no lean")


# Head and spring in the spot face, at its smallest (the title block's
# .XX); the arm bore is a drilled running clearance on the stock shoulder,
# its whole maximum paid as float.
# The spring's I.D. may float on the stock shoulder to the spot-face wall.
HEAD_RADIAL_CLEARANCE = (ARM.SPOT_FACE_DIA_MIN - PIVOT.HEAD_DIA) / 2.0
SHOULDER_RADIAL_CLEARANCE = ARM.PIVOT_BORE_DIAMETRAL_CLEARANCE[0] / 2.0
PIVOT_RADIAL_FLOAT_MAX = ARM.PIVOT_BORE_DIAMETRAL_CLEARANCE[1] / 2.0
SPRING_RIM_CLEARANCE = (
    ARM.SPOT_FACE_DIA_MIN - SPRING.OD - (SPRING.ID - _SHOULDER_MIN)
) / 2.0  # 0.68
if min(HEAD_RADIAL_CLEARANCE, SHOULDER_RADIAL_CLEARANCE, SPRING_RIM_CLEARANCE) <= 0.0:
    raise AssertionError("the pivot screw or its spring binds in the arm")
# The spring's rim, pushed to the wall, seats on the floor clear of the
# floor's corner chamfer: its least radial clearance covers the chamfer's
# largest leg (.020 X 45° MAX, owner ruling 2026-12-09, #4073) by at least
# the shop's .001 size reading (owner audit 2026-11-29, inside-corner seats;
# tolerance-policy.md, a margin under the reading is no evidence).
SPOT_FACE_CORNER_MARGIN = SPRING_RIM_CLEARANCE - ARM.SPOT_FACE_CORNER_CHAMFER_MAX
if SPOT_FACE_CORNER_MARGIN < 0.0254 - 1e-9:
    raise AssertionError("the spring's rim rides the spot face's floor corner")

# --- MHA-PD-VN-56 plate screws in the arm ------------------------------------------
if PLATE_SCREW.THREAD != ARM.PLATE_TAP_SPEC.size:
    raise AssertionError("the plate screws' thread is not the arm's plate tap")
if abs(PLATE_SCREW.HEAD_DIA - PLATE.CSK_DIA) > 1e-9:
    raise AssertionError("the nominal countersink does not match the reference oval head")
if PLATE_SCREW.HEAD_ANGLE_DEG != PLATE.CSK_ANGLE_DEG:
    raise AssertionError("the nominal countersink angle does not match the reference head")
PLATE_SCREW_CUT_PROUD_MAX = PLATE_SCREW.CUT_PROUD_MAX
PLATE_SCREW_THREAD_RADIAL_PLAY_MAX_MM = (
    ARM.PLATE_TAP_PITCH_DIA_LIMITS_MM[1] - PLATE_SCREW.THREAD_PITCH_DIA_LIMITS_MM[0]
) / 2.0
_PLATE_TAP_ENTRY_LOSS = ARM.PLATE_TAP_ENTRY_LOSS_MAX_MM
_PLATE_TAP_EXIT_LOSS = max(ARM.PLATE_TAP_EXIT_LOSS_MAX_MM, PLATE_SCREW.CUT_END_BREAK_MAX)
PLATE_SCREW_INTERNAL_THREAD_SPAN_MIN_MM = (
    ARM.THICKNESS - ARM.THICKNESS_BAND - _PLATE_TAP_ENTRY_LOSS - _PLATE_TAP_EXIT_LOSS
)
# The gear-plane K location is directly controlled. Its finite displacement,
# plus the screw's K-relative radius, bounds the seat-height lever for ANY
# yaw; no pin-end/full-cylinder span or manufactured body-yaw certificate.
_CLAMP_CONTACT_XY_LEVER_MM = (
    math.hypot(ARM.PLATE_SCREW_MID_STATION - PLATE.BORE_STATION, PLATE.BORE_OFFSET)
    + REGISTRATION.REDUCER_AXIS_SETUP_RADIUS_MM
    + REGISTRATION.LOCATOR_GEAR_PLANE_TRAVEL_MAX_MM
    + max(math.hypot(x, y) for x, y in PLATE.SCREW_HOLES)
    + PLATE_SCREW.HEAD_RADIUS_FROM_THREAD_AXIS_MAX_MM
)
PLATE_SCREW_SEAT_HEIGHT_DEBIT_MM = (
    REGISTRATION.ARM_PLATE_LOADED_NORMAL_CHANGE_MAX_MM
    + _CLAMP_CONTACT_XY_LEVER_MM * math.tan(REGISTRATION.ARM_PLATE_TILT_MAX_RAD)
)
_PLATE_MIN = PLATE.THICKNESS_OVER_ARM - PLATE.THICKNESS_OVER_ARM_BAND
_PLATE_MAX = PLATE.THICKNESS_OVER_ARM + PLATE.THICKNESS_OVER_ARM_BAND
_HEAD_THREAD_AXIAL_MAX = (
    PLATE_SCREW.HEAD_TOP_TO_THREAD_GAGE_MAX_MM + PLATE_SCREW.UNTHREADED_UNDER_HEAD_MAX_MM
)
_HEAD_RADIUS_MAX = PLATE_SCREW.HEAD_RADIUS_FROM_THREAD_AXIS_MAX_MM
# The arm's plate taps are spotted and drilled through MHA-PD-19's screw
# holes at assembly, the plate doweled on: the plate hole is the master. A
# spotting drill of the hole's nominal size centres within half the hole's
# drilled growth; the tap drill then runs off at most DRILL_RUN_OFF_DEG
# through the arm, the tap following it.
_TAP_STOCK_MIN = ARM.THICKNESS - ARM.THICKNESS_BAND
_TAP_TRANSFER_CENTRING_RADIUS_MM = PLATE.DRILL_GROWTH / 2.0
_TAP_AXIS_TILT_MAX = math.radians(ARM.DRILL_RUN_OFF_DEG)
# The tap's location on the arm, through the plate hole's own position zone
# (its axis anywhere in it over the hole's length, the arm face included)
# and the dowels' relative travel, must sit inside the radius the arm's
# walls pay.
PLATE_TAP_LOCATION_RADIUS_MAX_MM = (
    PLATE.SCREW_HOLE_POSITION_RADIUS_MM
    + REGISTRATION.LOCATOR_GEAR_PLANE_TRAVEL_MAX_MM / 2.0
    + _TAP_TRANSFER_CENTRING_RADIUS_MM
    + (ARM.THICKNESS + ARM.THICKNESS_BAND) * math.tan(_TAP_AXIS_TILT_MAX)
)
if PLATE_TAP_LOCATION_RADIUS_MAX_MM > ARM.PLATE_TAP_LOCATION_RADIUS_MM:
    raise AssertionError("the transferred arm taps can leave the location the arm's walls pay")


def _plate_screw_thread_contact_min_mm() -> float:
    """Finite interval contraction from a whole-angle support bound.

    The first full thread is within two published pitches of its GO-ring
    bearing datum. Pay that distinct gage-plane height, eccentric radial
    support, both true seat-height signs and the cut-end/exit overlap. The
    initial support is hypot(A,R) over EVERY acute orientation; subsequent
    contact-span bounds restrict thread tilt by its endpoint pitch-clearance
    disks. Four refinements are outward enclosures, not sampled corners.
    """
    contact = PLATE_SCREW_INTERNAL_THREAD_SPAN_MIN_MM - max(
        0.0, math.hypot(_HEAD_THREAD_AXIAL_MAX, _HEAD_RADIUS_MAX)
        - _PLATE_MIN + PLATE_SCREW_SEAT_HEIGHT_DEBIT_MM,
    )
    for _ in range(4):
        if contact <= 2.0 * PLATE_SCREW_THREAD_RADIAL_PLAY_MAX_MM:
            raise ValueError("published stock has no bounded positive threaded contact span")
        tilt = _TAP_AXIS_TILT_MAX + math.asin(
            2.0 * PLATE_SCREW_THREAD_RADIAL_PLAY_MAX_MM / contact
        )
        support_angle = min(tilt, math.atan2(_HEAD_RADIUS_MAX, _HEAD_THREAD_AXIAL_MAX))
        intrusion = max(
            0.0, _HEAD_THREAD_AXIAL_MAX * math.cos(support_angle)
            + _HEAD_RADIUS_MAX * math.sin(support_angle)
            - _PLATE_MIN + PLATE_SCREW_SEAT_HEIGHT_DEBIT_MM,
        )
        contact = max(contact, PLATE_SCREW_INTERNAL_THREAD_SPAN_MIN_MM - intrusion)
    return contact


PLATE_SCREW_ENGAGEMENT_WORST = _plate_screw_thread_contact_min_mm()
PLATE_SCREW_THREAD_TILT_MAX_RAD = math.asin(
    2.0 * PLATE_SCREW_THREAD_RADIAL_PLAY_MAX_MM / PLATE_SCREW_ENGAGEMENT_WORST
)
PLATE_SCREW_AXIS_TILT_MAX_RAD = PLATE_SCREW_THREAD_TILT_MAX_RAD + _TAP_AXIS_TILT_MAX
# Only a seated bearing contact is charged. Inside the plate the screw's
# thread axis is the arm tap's, extrapolated up from the rear face at its
# run-off; it is measured from the plate hole that guided its spot, so the
# plate hole's own zone does not enter (PD-19's holes are the master).
PLATE_SCREW_CONTACT_ARM_LOCAL_Z_MAX_MM = (
    ARM.THICKNESS + ARM.THICKNESS_BAND + _PLATE_MAX + PLATE_SCREW_SEAT_HEIGHT_DEBIT_MM
)
_TAP_AXIS_RADIUS_IN_PLATE_MM = _TAP_TRANSFER_CENTRING_RADIUS_MM + (
    PLATE_SCREW_CONTACT_ARM_LOCAL_Z_MAX_MM - _TAP_STOCK_MIN
) * math.tan(_TAP_AXIS_TILT_MAX)
# Lo is OVERALL. Correlating it with TOTAL head height removes the unknown
# crown/bevel split without turning .100 REF or .312 nominal into maxima.
# The two extreme points' radial separation includes the complete head cap
# and basic shank radius; no nominal coaxial-head or factory-point credit.
_STOCK_CONTACT_TO_TIP_RADIAL_MAX_MM = (
    _HEAD_RADIUS_MAX + PLATE_SCREW.THREAD_MAJOR / 2.0 + PLATE_SCREW.STOCK_BODY_STRAIGHTNESS_MAX_MM
)
PLATE_SCREW_STOCK_PROUD_MIN = (
    (PLATE_SCREW.STOCK_OVERALL_LENGTH_MIN_MM - PLATE_SCREW.HEAD_WHOLE_METAL_HEIGHT_MAX_MM)
    * math.cos(PLATE_SCREW_AXIS_TILT_MAX_RAD)
    - _STOCK_CONTACT_TO_TIP_RADIAL_MAX_MM * math.sin(PLATE_SCREW_AXIS_TILT_MAX_RAD)
    - (ARM.THICKNESS + ARM.THICKNESS_BAND) - _PLATE_MAX - PLATE_SCREW_SEAT_HEIGHT_DEBIT_MM
)
PLATE_SCREW_STOCK_LEAD_MARGIN_MM = (
    PLATE_SCREW_STOCK_PROUD_MIN - PLATE_SCREW_CUT_PROUD_MAX
    - PLATE_SCREW.POINT_CHAMFER_LENGTH_MAX_MM
)
if PLATE_SCREW_STOCK_LEAD_MARGIN_MM < 0.0:
    raise AssertionError("MHA-PD-VN-56 published-standard stock cannot retain the full-thread cut")
# Separate complete-metal cap, already paying the actual standard fillet;
# do not add the fillet twice or use total O=.152 REF as a maximum.
_WHOLE_HEAD_HEIGHT_MAX_MM = PLATE_SCREW.HEAD_WHOLE_METAL_HEIGHT_MAX_MM
PLATE_SCREW_WHOLE_HEAD_ARM_LOCAL_Z_MAX_MM = (
    PLATE_SCREW_CONTACT_ARM_LOCAL_Z_MAX_MM + _WHOLE_HEAD_HEIGHT_MAX_MM
    + PLATE_SCREW.HEAD_DIA_MAX_MM * math.sin(PLATE_SCREW_AXIS_TILT_MAX_RAD)
)
PLATE_SCREW_WHOLE_HEAD_RADIAL_SUPPORT_MAX_MM = (
    max(_HEAD_RADIUS_MAX, PLATE_SCREW.THREAD_MAJOR / 2.0 + PLATE_SCREW.UNDER_HEAD_FILLET_RADIUS_MAX_MM)
    + _WHOLE_HEAD_HEIGHT_MAX_MM * math.sin(PLATE_SCREW_AXIS_TILT_MAX_RAD)
)
# Native/reference datum pose only. ISO's approximate pin-end dimension
# cannot certify every manufactured body's yaw or this complete entry pose.
PLATE_SCREW_REFERENCE_ENTRY_MARGIN_MM = (
    PLATE.SCREW_HOLE_DIA / 2.0
    - (PLATE_SCREW.THREAD_MAJOR / 2.0 + PLATE_SCREW.UNDER_HEAD_FILLET_RADIUS_MAX_MM)
    / math.cos(_TAP_AXIS_TILT_MAX + REGISTRATION.ARM_PLATE_TILT_MAX_RAD)
    - _TAP_AXIS_RADIUS_IN_PLATE_MM
)
PLATE_SCREW_ENGAGEMENT_NOMINAL = min(
    PLATE_SCREW.LENGTH - PLATE.THICKNESS_OVER_ARM, ARM.THICKNESS
)
PLATE_SCREW_ENGAGEMENT_NOMINAL_D = PLATE_SCREW_ENGAGEMENT_NOMINAL / PLATE_SCREW.THREAD_MAJOR
PLATE_SCREW_ENGAGEMENT_WORST_D = PLATE_SCREW_ENGAGEMENT_WORST / PLATE_SCREW.THREAD_MAJOR
if PLATE_SCREW_ENGAGEMENT_WORST_D < ENGAGEMENT_TARGET_D:
    raise AssertionError(f"MHA-PD-VN-56 worst engagement {PLATE_SCREW_ENGAGEMENT_WORST_D:.3f}D < 1.5D")
# The modelled (cut) tip ends short of (positive) or proud of (negative) the
# arm's front face: flush.
PLATE_SCREW_TIP_INSIDE_NOMINAL = ARM.THICKNESS - (
    PLATE_SCREW.LENGTH - PLATE.THICKNESS_OVER_ARM
)
if abs(PLATE_SCREW_TIP_INSIDE_NOMINAL) > 1e-9:
    raise AssertionError(
        "MHA-PD-VN-56's modelled cut is not flush with the arm's front face"
    )
# Furthest a cut tip stands proud of the arm's front face: the assembly holds
# the lock-station sweep clear of this.
PLATE_SCREW_TIP_PROUD_MAX = PLATE_SCREW_CUT_PROUD_MAX


def require_arm_plate_joint_inspection(
    *, setup_error_xy_mm: tuple[float, float],
    registration_readings: tuple[REGISTRATION.RegistrationReading, ...],
    required_load_cases: tuple[str, ...], measurement_uncertainty_mm: float,
    own_datum_patterns_accepted: tuple[bool, bool], free_hand_assembly: bool,
) -> tuple[float, float]:
    """Require actual critical S-K setting and signed seat/load readings.

    No commodity receiving records or blanket ALL-parts acceptance boolean.
    Every named applied load and all three signed normal sites are recorded.
    The finite recorded load list is not a continuous retention certificate.
    """
    return REGISTRATION.require_matched_registration(
        setup_error_xy_mm=setup_error_xy_mm, readings=registration_readings,
        required_load_cases=required_load_cases,
        measurement_uncertainty_mm=measurement_uncertainty_mm,
        own_datum_patterns_accepted=own_datum_patterns_accepted,
        free_hand_assembly=free_hand_assembly,
    )


# --- MHA-PD-VN-58 latch pin pressed to its proud height in the arm's end-face hole
# The hole is modelled at its .1240 set reamer's size (the sheet prints that
# size and no band), so the 1/8 dowel stands in it with the press's overlap
# (_pd_paper_drive_interference carries the row).
if not LATCH_PIN.DIA > ARM.PIN_HOLE_DIA:
    raise AssertionError("the arm's press hole is not under the latch pin's Ø")
# The reamer's modelled band (analysis) against the dowel's catalogue band:
# interference at both limits, (smallest pin - largest hole, largest pin -
# smallest hole).
_PIN_OD_MIN = LATCH_PIN.DIA + min(LATCH_PIN.DIA_BAND)
_PIN_OD_MAX = LATCH_PIN.DIA + max(LATCH_PIN.DIA_BAND)
_PIN_HOLE_MIN = ARM.PIN_HOLE_DIA + min(ARM.PIN_HOLE_DIA_BAND)
_PIN_HOLE_MAX = ARM.PIN_HOLE_DIA + max(ARM.PIN_HOLE_DIA_BAND)
LATCH_PIN_PRESS_INTERFERENCE = (
    _PIN_OD_MIN - _PIN_HOLE_MAX,
    _PIN_OD_MAX - _PIN_HOLE_MIN,
)  # 0.0152 / 0.0330
if min(LATCH_PIN_PRESS_INTERFERENCE) <= 0.0:
    raise AssertionError("the arm's pin-hole band loses the latch pin's press")
# The proud is set at assembly to the pin spec's window, whatever the hole's
# depth or the pin's length grade.
LATCH_PIN_PROUD_RANGE = LATCH_PIN.PROUD_LIMITS
# The longest pin set lowest reaches deepest: its pressed end stops short of
# the hole's full-diameter MIN depth, clear of the drill point.
LATCH_PIN_POINT_CLEARANCE_MIN = ARM.PIN_HOLE_DEPTH - max(LATCH_PIN.INSERTION_LIMITS)
if LATCH_PIN_POINT_CLEARANCE_MIN <= 0.0:
    raise AssertionError(
        f"the deepest-set latch pin runs {-LATCH_PIN_POINT_CLEARANCE_MIN:.3f} into"
        " the arm hole's drill point"
    )
# The shortest pin set highest grips least.
LATCH_PIN_ENGAGEMENT_WORST_D = LATCH_PIN.press_engagement_d(
    min(LATCH_PIN.INSERTION_LIMITS)
)
if LATCH_PIN_ENGAGEMENT_WORST_D < LATCH_PIN.PRESS_ENGAGEMENT_MIN_D:
    raise AssertionError(
        f"the shallowest-set latch pin grips"
        f" {LATCH_PIN_ENGAGEMENT_WORST_D:.2f} D, under"
        f" {LATCH_PIN.PRESS_ENGAGEMENT_MIN_D} D"
    )

# --- MHA-PD-VN-58 pin through the MHA-PD-14 strip's far face (R9-23, R9-50) ----------
# The hook's pin hole is match-drilled from the pin at fit-up, which takes up
# where the strip lies across the pin; nothing takes up the pin's reach along
# its own axis, so its crowned end's full-diameter circle must pass the
# strip's far (+U) face, square to the pin, at every corner of the latch
# stack: the arm's tip station (.XX) and pin position (.XXX), the proud range
# above, the dowel's diameter band, the arm's angular play about the pivot
# (IntegratorE's coupled stack), the pivot tap's position and the shoulder's
# float in the arm bore, the hook's two screw holes (the bar's taps, the
# hook's printed hole positions and the screw heads' float), the sheet's
# thickness band, the formed arm's band and the ear's 90 deg bend at the
# hook sheet's angular row.  The face's printed X and Y are references; the
# fit-up (the hook sheet's note 3) sets it at its drawn station within the
# formed band, and that step is what this margin rests on.
LATCH_ARM_ANGLE_PLAY = 0.00305  # rad
# The screw holes are located from the formed ear's outer face at the base,
# so a bend off 90 deg leans the ear and the arm it carries about the base:
# the strip's far face at the pin moves by the pin axis's height above the
# base's underside times tan(bend error), and its normal tilts out of the
# machine XY plane by the bend error.  The bend centre sits 2.0..2.3 above
# the underside, so the underside is the longer, conservative lever.
EAR_BEND_LEVER = HOOK.PIN_HOLE_Z - HOOK.BAR_BACK_FACE_Z  # 9.469
_LATCH_PIVOT = HOOK.PIVOT_XY
_LATCH_THETA = math.radians(HOOK.ARM_ANGLE_DEG)  # -32.56 deg
# Each screw's centre in its hole off the model, any direction: the bar's tap
# and the hook's printed hole position (each a per-axis band, so their
# diagonal), and the head's float in the drilled #4 clearance hole.
HOOK_SCREW_SHIFT = (BAR.HOLE_POSITION_BAND + HOOK_SPEC.POSITION_TOL) * math.sqrt(
    2.0
) + HOOK_SPEC.HEAD_FLOAT_MAX
# Full radial circle in the worst in-plane load direction; no spacer/head
# friction is credited to shrink it.
_BORE_FLOAT = PIVOT_RADIAL_FLOAT_MAX


def hook_screw_drift(
    point: tuple[float, float],
    direction: tuple[float, float],
    shift: float = HOOK_SCREW_SHIFT,
    samples: int = 4001,
) -> float:
    """Largest move along unit ``direction`` (machine xy) of the hook's
    ``point`` when each screw's centre stands up to ``shift`` off its model
    (any direction) and the latched pin holds the pin hole across the strip
    (along N): the hook's refit puts the hole's lower edge on the pin.  The
    hook is rigid in its plane, a translation plus a turn about the screws'
    midpoint, so the screws' float turns the hook about the pin as well as
    sliding it; the turn more than doubles a pure translation's reach along
    U at the hole."""
    mid = (sum(HOOK.SCREW_X) / 2.0, HOOK.SCREW_Y)

    def turned(at: tuple[float, float]) -> tuple[float, float]:
        # d(at)/d(turn) for a turn about the midpoint: z x (at - mid).
        return (-(at[1] - mid[1]), at[0] - mid[0])

    def dot(a: tuple[float, float], b: tuple[float, float]) -> float:
        return a[0] * b[0] + a[1] * b[1]

    hole = turned(HOOK.PIN_HOLE_XY)
    target = turned(point)
    screws = [turned((x, HOOK.SCREW_Y)) for x in HOOK.SCREW_X]
    turn_max = 2.0 * shift / (HOOK.SCREW_X[1] - HOOK.SCREW_X[0])
    du, dn = dot(HOOK.ARM_U, direction), dot(HOOK.ARM_N, direction)
    worst = 0.0
    for k in range(samples):
        turn = turn_max * (2.0 * k / (samples - 1) - 1.0)
        # The pin holds the hole along N: the translation's N part cancels
        # the turn's.  Its U part ``a`` keeps each screw inside its float.
        across = -turn * dot(hole, HOOK.ARM_N)
        low, high = -math.inf, math.inf
        for screw in screws:
            off_n = across + turn * dot(screw, HOOK.ARM_N)
            if abs(off_n) > shift:
                low, high = math.inf, -math.inf
                break
            room = math.sqrt(shift**2 - off_n**2)
            off_u = turn * dot(screw, HOOK.ARM_U)
            low, high = max(low, -off_u - room), min(high, -off_u + room)
        if low > high:
            continue
        rest = across * dn + turn * dot(target, direction)
        worst = max(worst, *(abs(a * du + rest) for a in (low, high)))
    return worst


HOOK_DRIFT_ALONG_U = hook_screw_drift(HOOK.PIN_HOLE_XY, HOOK.ARM_U)


def latch_pin_far_face_margin(
    tip_band: float = ARM.TIP_STATION_BAND,
    proud_range: tuple[float, float] = LATCH_PIN_PROUD_RANGE,
    bend_deg: float = HOOK_SPEC.BEND_TOL_DEG,
) -> float:
    """Least distance, along the pin, by which the crowned end's full
    diameter passes the strip's far face over every corner of the stack.

    LATCH_RELEASE_FLEX_WORST below takes the same stack terms at their
    largest-release corner: a term added or changed here changes there too."""
    signs = (-1.0, 1.0)
    radii = [(LATCH_PIN.DIA + band) / 2.0 for band in LATCH_PIN.DIA_BAND]
    sheet = (-HOOK.SHEET_T_MINUS, HOOK.SHEET_T_PLUS)
    bends = [math.radians(s * bend_deg) for s in signs]
    u0x, u0y = HOOK.ARM_U
    face0 = HOOK.on_arm(HOOK.FAR_FACE_STATION)
    worst = math.inf
    for tip, proud, r, hook, dt, tap, float_, side, play, bend in itertools.product(
        signs, proud_range, radii, signs, sheet, signs, signs, signs, signs, bends
    ):
        theta = _LATCH_THETA + play * LATCH_ARM_ANGLE_PLAY
        ux, uy = math.cos(theta), math.sin(theta)
        # The pivot tap (a per-axis band) and the shoulder's float in the
        # bore, both along the far face's normal.
        pivot_shift = tap * BAR.HOLE_POSITION_BAND * (abs(u0x) + abs(u0y))
        pivot_shift += float_ * _BORE_FLOAT
        px = _LATCH_PIVOT[0] + pivot_shift * u0x
        py = _LATCH_PIVOT[1] + pivot_shift * u0y
        full = ARM.TIP_STATION + tip * tip_band + proud - LATCH_PIN.CROWN_R
        lateral = side * ARM.LATCH_PIN_HEIGHT_BAND
        centre = (px + full * ux - uy * lateral, py + full * uy + ux * lateral, 0.0)
        # The far face: screwed, formed and sheet bands along U, then the
        # ear's lean about the base (along machine X at the pin's height).
        move = hook * (HOOK_DRIFT_ALONG_U + HOOK_SPEC.FORMED_BAND) + dt
        face = (
            face0[0] + move * u0x + EAR_BEND_LEVER * math.tan(bend),
            face0[1] + move * u0y,
            0.0,
        )
        normal = (u0x * math.cos(bend), u0y, -u0x * math.sin(bend))
        axis = (ux, uy, 0.0)
        along = sum(n * a for n, a in zip(normal, axis, strict=True))
        # The end circle lies square to the pin; its nearest point to the
        # face is r times the normal's part across the pin back.
        across = math.sqrt(max(0.0, 1.0 - along**2))
        gap = sum((c - f) * n for c, f, n in zip(centre, face, normal, strict=True))
        worst = min(worst, (gap - r * across) / along)
    return worst


LATCH_PIN_FAR_FACE_MARGIN_WORST = latch_pin_far_face_margin()
if LATCH_PIN_FAR_FACE_MARGIN_WORST <= 0.0:
    raise AssertionError(
        "MHA-PD-VN-58 pin / MHA-PD-14 strip far face: the pin's full diameter stops"
        f" {-LATCH_PIN_FAR_FACE_MARGIN_WORST:.3f} short at the printed worst case"
    )

# --- Releasing the latch at the printed worst corner (#2527) -------------------
# pd_latch_hook_spec holds the owner-ruled criterion (2026-11-20): twice the
# nominal release flex stays under the H02 minimum yield.  The printed stack
# can ask more of one release than nominal: the pin's end at its farthest
# (the arm's tip station and the proud window at their tops) and the strip's
# near face at its nearest (the far face pulled back by the hook's screw
# drift, the formed band, the pivot tap and bore float and the ear's lean,
# with the thickest sheet).  That one release must still not reach yield.
_U_SPAN = abs(HOOK.ARM_U[0]) + abs(HOOK.ARM_U[1])
_EAR_LEAN = EAR_BEND_LEVER * math.tan(math.radians(HOOK_SPEC.BEND_TOL_DEG))
_FAR_FACE_LOW = (
    HOOK.FAR_FACE_STATION
    - HOOK_DRIFT_ALONG_U
    - HOOK_SPEC.FORMED_BAND
    - (BAR.HOLE_POSITION_BAND * _U_SPAN + _BORE_FLOAT)
    - _EAR_LEAN * abs(HOOK.ARM_U[0])
)
LATCH_RELEASE_FLEX_WORST = (
    ARM.TIP_STATION + ARM.TIP_STATION_BAND + max(LATCH_PIN_PROUD_RANGE)
) - (_FAR_FACE_LOW - (HOOK.SHEET_T + HOOK.SHEET_T_PLUS))
if HOOK_SPEC.RELEASE_FLEX_TO_YIELD < LATCH_RELEASE_FLEX_WORST:
    raise AssertionError(
        f"MHA-PD-14 release at the printed worst corner flexes the arm"
        f" {LATCH_RELEASE_FLEX_WORST:.2f}, past the {HOOK_SPEC.SHEET_TEMPER} yield"
        f" at {HOOK_SPEC.RELEASE_FLEX_TO_YIELD:.2f}"
    )


# --- The feed mesh on the latch (Codex P1 on b2eb9a0e1) -----------------------
def latch_pinion_drop(slack_along: float) -> float:
    """How far the feed pinion's centre falls, opening its mesh in the rack,
    when the free arm swings down till its latch pin has moved ``slack_along``
    across the hook strip.  The strip lies square to the pin (its face normal
    U), so the pin's travel across it is along N at HOLE_STATION from P: the
    arm turns slack / HOLE_STATION, and the stud, PIN_STATION from P on the
    same line, falls PIN_STATION * cos per radian."""
    turn = slack_along / HOOK.HOLE_STATION
    return turn * ARM.PIN_STATION * math.cos(_LATCH_THETA)

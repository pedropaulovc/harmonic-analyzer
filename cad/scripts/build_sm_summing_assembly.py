r"""Reproduction script: summing subassembly (book ch. 18-19).

Output head where the 20 channel springs converge on the summing lever, in
machine coordinates (origin = base origin, base top y = 50.8, output side -Z).
The lever rocks on a knife edge carried by two bearing supports clamped to the
top-frame crossbar underside, counter-balanced by the boss-hook, counter-spring,
and gooseneck.

* ``knife-mount`` x2: bearing supports at ``KNIFE_MOUNT_Z_PLUS`` and
  ``KNIFE_MOUNT_Z_MINUS`` (trunnion mid-lengths), top seats clamped flush to
  the crossbar underside (``MOUNT_GAP`` 0).
* ``knife-hanger-stud`` x2: McMaster 92314A253 #10-24 plain hex bolts cut from
  2 in stock at assembly to measured hole stack plus .351 +/-.005 in reach
  (46.70 mm nominal under head); pass the crossbar E-drill clearance hole into
  the knife-mount tap.
* ``knife-hanger-washer`` x2: McMaster 96659A104 18-8 SAE washers seated on the
  crossbar's faced top beneath each hex head.
* ``knife-mount-dowel`` x2: McMaster 98381A473 1/8 x 3/4 dowels (+X of each
  screw), pressed into crossbar underside blind reams to their set proud
  (owner decision 2026-11-19, #3124 item 3; knocked out from faced top, owner
  ruling 2026-10-24, T+H3) and slipping into each knife mount's blind round hole.
  Per owner ruling 2026-11-08 (Pedro), #2144 item 11.3 (scheme S1), each block
  pivots on its single dowel: a gauge bar through both bores sets front yaw at
  MHA-SM-00 (step 5), and the rock gauge sets rear yaw (6G) before tightening (6H).
* ``summing-lever``: rocks on the knife edge (Axis3 coincident to support ridge).
  Its rock is the subassembly's sole freed operational DOF (recorded in the DOF
  manifest, never authored) for the M6 Motion study.
* ``boss-hook`` (threaded into lever anchor eye), ``counter-spring``, and
  ``gooseneck``: counter-balance hung from the east column; the bare Ø12.70
  gooseneck leg fits directly in MHA-FR-02's rail-hub bore and is gripped by
  its set screw (owner rulings 2026-11-08 (Pedro), #2315).
* ``sm-gooseneck-end-plug`` (MHA-SM-05): bonded flush into the gooseneck arm end
  with LOCTITE 638 (owner rulings 2026-11-08 (Pedro), #2315), fixed, carrying
  the plain blind #10-24 tap.
* ``sm-vn-gooseneck-shoulder-screw`` (MHA-SM-VN-56, McMaster 91829A566): slotted
  shoulder screw seated on the end-plug face, fixed (no operational DOF). Per
  owner ruling 2026-11-08 (Pedro), #2144 item 11.4 (superseding #1951), the
  spring upper loop rides free on the shoulder with no washer.

Cross-subassembly fits (checked at top level): channel springs thread the
summing-lever O4.5 holes (gated by build_ch_channel_assembly._assert_plate_threading);
hanger bolts pass the crossbar O6.35 clearance holes and clamp on washers;
dowels press into crossbar blind reams (fr-frame.SLDASM); the bare gooseneck leg
fits the rail-hub bore under its 1/4-20 set screw.

Fix-all strategy (M6.2): structural parts inserted at final transforms and fixed;
summing lever and boss-hook left free and mated; transforms verified by readback
with zero interference.

Dimensions: cad/DIMENSIONS.md ch. 18-19.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_sm_summing_assembly.py
"""

from __future__ import annotations

import math
import sys

from _check import check, log
from _assembly_contract import assembly_contract
from _com import _early_bound
from _custom_properties import apply_custom_properties
from _dimensions import drive_dimension, set_global
from _document_units import apply_package_model_units
from _drawing_precision import apply_drawing_precision
from _feature_tree import name_last_feature
from _session import run_build
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sm_summing_explode import create_summing_explode
import settled_spring_seats
import sm_summing_assembly_spec as spec
from _drawing_marks import DRAWN_BY, mark_dimensions_for_drawing
from _assembly import (
    activate_assembly_contract,
    angle_driver,
    assembly_title_properties,
    assert_free_dof_necessity,
    author_in_drawing_configurations,
    check_no_interference,
    coincident_mate,
    component_names,
    component_origin,
    component_transform,
    distance_driver,
    lock_mate,
    named_ref,
    place_component,
    reset_dof_manifest,
    save_assembly_and_images,
    write_dof_manifest,
)
from _native_spring_contact import assert_assembly_spring_contacts
from _sm_summing_interference import ALLOWED_PAIRS
from _transforms import IDENTITY, ROT_Y_180, ROT_Y_POS90, euler_from_rows
from _cone_axis_constants import SUMMING_Z
import fr_top_frame_spec as top_frame
import sm_knife_mount_spec as knife_mount
import sm_vn_knife_hanger_stud_spec as hanger_screw
import sm_vn_knife_hanger_washer_spec as hanger_washer
import sm_vn_knife_mount_dowel_spec as knife_dowel
from build_sm_knife_mount import CASTING_UNDERSIDE_Y, MOUNT_GAP

ASM_NAME = "sm-summing"

from spring_mount_geom import COLUMN_X, KNIFE, KNIFE_CONTACT_Y  # noqa: E402

# --- knife bearing supports (build_sm_knife_mount) -----------------------------
from sm_summing_lever_interface import (  # noqa: E402
    KNIFE_SEAT_Z_MINUS,
    KNIFE_SEAT_Z_PLUS,
    KNIFE_SHOULDER_DROP_MIN,
    KNIFE_SHOULDER_X_MAX,
)

# Each mount stands at its trunnion's mid-length.  The lever's -Z end is
# extended .25 in (owner ruling 4, #1038), so the two stations are not
# mirrored about SUMMING_Z: +90.146 and -90.321, the crossbar's
# ``fr_top_frame_spec.STUD_Z_REAR`` / ``STUD_Z_FRONT`` hanger holes.  This
# assembly's labels call the +Z mount "front" and the -Z one "back".
KNIFE_MOUNT_Z_PLUS = SUMMING_Z + KNIFE_SEAT_Z_PLUS
KNIFE_MOUNT_Z_MINUS = SUMMING_Z + KNIFE_SEAT_Z_MINUS

# --- knife-hanger hardware (two #10-24 hex bolts, washers, dowels) ------------
# Bolt frame: cut tip at local Y=0, axis +Y. Under-head bears on washer top;
# washer local Y=0 seats on the crossbar faced top (HANGER_GRIP above underside).
# Knife mount clamps flush to underside (gap 0). Each dowel (local Y=0 lower
# end, axis +Y) presses into its crossbar ream (owner ruling 2026-10-24, T+H3)
# to stand proud below the underside (owner decision 2026-11-19, #3124 item 3)
# and slips into the mount's round hole (datum B).
KNIFE_MOUNT_TOP_Y = CASTING_UNDERSIDE_Y - MOUNT_GAP  # 999.6932: clamped, gap 0
CROSSBAR_TOP_Y = CASTING_UNDERSIDE_Y + top_frame.RING_HEIGHT  # 1036.193, faced
HANGER_WASHER_Y = CASTING_UNDERSIDE_Y + top_frame.HANGER_GRIP  # 1036.193, local Y=0
HANGER_UNDERHEAD_Y = HANGER_WASHER_Y + hanger_washer.THICKNESS  # 1037.4759
HANGER_STUD_Y = HANGER_UNDERHEAD_Y - hanger_screw.LENGTH  # 990.7759 (cut tip)
HANGER_REACH = KNIFE_MOUNT_TOP_Y - HANGER_STUD_Y  # 8.9173, nominal
# Worst-case stack (drawing-guidelines.md rules 18-19): MHA-SM-00 step 4 cuts
# each bolt to measured hole stack + fit-up reach, so grip and washer spreads
# cancel and only the cut band reaches the tap (.346-.356 in, 8.7884..9.0424).
HANGER_REACH_MIN = spec.HANGER_FIT_REACH - spec.HANGER_FIT_REACH_TOL
HANGER_REACH_MAX = spec.HANGER_FIT_REACH + spec.HANGER_FIT_REACH_TOL
# Cut length bounds from 2 in stock (must remove factory end): 46.0756..47.3202.
HANGER_CUT_LENGTH_MIN = (
    top_frame.HANGER_GRIP
    - top_frame.HANGER_GRIP_TOL
    + hanger_washer.THICKNESS_MIN
    + HANGER_REACH_MIN
)
HANGER_CUT_LENGTH_MAX = (
    top_frame.HANGER_GRIP
    + top_frame.HANGER_GRIP_TOL
    + hanger_washer.THICKNESS_MAX
    + HANGER_REACH_MAX
)
# Charge one pitch of incomplete lead at the cut end: 7.7300667 >= 1.5D (7.239).
HANGER_ENGAGEMENT_MIN = HANGER_REACH_MIN - hanger_screw.INCOMPLETE_TIP_LEN_MAX
HANGER_ENGAGEMENT_FLOOR = hanger_screw.ENGAGEMENT_MIN_D * hanger_screw.SHANK_DIA
# Longest reach under shallowest full tap: 9.398 - 9.0424 = 0.3556 clearance.
HANGER_TIP_CLEARANCE = knife_mount.STUD_TAP_THREAD_DEPTH_MIN - HANGER_REACH_MAX
# Modified-part inspection check: useful full-form tail (.418 MIN = 10.6172,
# minus one incomplete pitch) must span 9.0424 reach.
HANGER_THREAD_SPARE = (
    hanger_screw.THREAD_LENGTH_MIN - hanger_screw.INCOMPLETE_TIP_LEN_MAX
) - HANGER_REACH_MAX
HANGER_SCREW_CLEARANCE = top_frame.HANGER_CLEARANCE_DIA_MIN - hanger_screw.SHANK_DIA
# Dowel pressed end (local Y=0) sits INSERTION (11.938) up the crossbar ream;
# Rx(180) points local +Y down so the free end stands proud (7.112) in the mount.
KNIFE_DOWEL_Y = CASTING_UNDERSIDE_Y + knife_dowel.INSERTION
KNIFE_DOWEL_END_Y = KNIFE_DOWEL_Y - knife_dowel.LENGTH
KNIFE_DOWEL_ROWS = [[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]]
# Single dowel offset +7.62 X from bolt axis (owner ruling 2026-11-08 (Pedro), #2144 item 11.3).
KNIFE_DOWEL_X_OFFSETS = (knife_mount.PIN_HOLE_X,)
# Worst-case clearance stack for the crossbar E-drill hole (owner ruling
# 2026-11-24, fit audit OQ19; drawing-guidelines.md rule 19). Per owner ruling
# 2026-11-08 (Pedro), #2144 item 11.3 (scheme S1), each block hangs on one dowel
# (datum B) + bolt; gauge bar sets front yaw (step 5) and rock gauge sets rear
# yaw (6G).
# Along X: ream .XXX station (0.127) + tap ⌖Ø.005|A|B|C radius (0.064; owner
# ruling 2026-11-10 (Pedro), #2334 option B1) + B max slip/2 (0.046) + B datum
# simulator ⊥Ø.001|A/2 (0.013; codjiflo round 5, wyUmn: parallel pin lean stays
# inside ream ⊥) = 0.249.
# Along Z: ream .XXX "SAME Z" (0.127) + same block terms + tap swing from bar
# yaw about B (KNIFE_BAR_YAW_SHIFT). Bar line offset sums crossbar centring
# ⌖.010|D (owner ruling 2026-11-06: 0.127) + ream station + B slip/simulator +
# bore ⌖Ø.008|A|B radius (0.102) = 0.414 over 180.47 spacing (0.26 deg), plus
# bar play in bore below (0.424 deg), shifting tap 0.093; hypot(0.249, 0.342) = 0.423.
_KNIFE_DOWEL_SLIP_MAX = knife_dowel.SLIP_CLEARANCE_MAX
KNIFE_BLOCK_SHIFT = (
    top_frame.HANGER_PIN_X_TOL
    + knife_mount.STUD_TAP_POSITION_TOL / 2.0
    + _KNIFE_DOWEL_SLIP_MAX / 2.0
    + knife_mount.DOWEL_HOLE_PERPENDICULARITY_TOL / 2.0
)  # 0.2489
KNIFE_BORE_LINE_OFFSET = (
    top_frame.HANGER_CROSSBAR_CENTER_TOL
    + top_frame.HANGER_PIN_X_TOL
    + _KNIFE_DOWEL_SLIP_MAX / 2.0
    + knife_mount.DOWEL_HOLE_PERPENDICULARITY_TOL / 2.0
    + knife_mount.KNIFE_BORE_POSITION_TOL / 2.0
)  # 0.4140
_KNIFE_STATION_SPACING = top_frame.STUD_Z_REAR - top_frame.STUD_Z_FRONT  # 180.47
KNIFE_BAR_YAW_DEG = math.degrees(
    math.atan(2.0 * KNIFE_BORE_LINE_OFFSET / _KNIFE_STATION_SPACING)
)  # 0.263
# Bar diametral clearance in largest bore (.5000 - .4960 = .0040, fit audit S6)
# allows atan(0.1016 / 13.716) = 0.424 deg yaw per block (owner review of #2334).
# Tap is clocked to bore, so it rotates with bar-line yaw + play.
KNIFE_BAR_CLEARANCE = 2.0 * knife_mount.BORE_R_MAX - knife_mount.KNIFE_GAUGE_BAR_DIA_MIN
_KNIFE_BLOCK_DEPTH_MIN = knife_mount.SUPPORT_Z_THICK - knife_mount.BLOCK_SIZE_TOL
KNIFE_BAR_PLAY_YAW_DEG = math.degrees(
    math.atan(KNIFE_BAR_CLEARANCE / _KNIFE_BLOCK_DEPTH_MIN)
)  # 0.424
KNIFE_TAP_YAW_DEG = KNIFE_BAR_YAW_DEG + KNIFE_BAR_PLAY_YAW_DEG  # 0.718
KNIFE_BAR_YAW_SHIFT = knife_mount.PIN_HOLE_X * math.tan(math.radians(KNIFE_TAP_YAW_DEG))
HANGER_SCREW_MISMATCH_X = KNIFE_BLOCK_SHIFT
HANGER_SCREW_MISMATCH_Z = KNIFE_BLOCK_SHIFT + KNIFE_BAR_YAW_SHIFT
HANGER_SCREW_MISMATCH = math.hypot(HANGER_SCREW_MISMATCH_X, HANGER_SCREW_MISMATCH_Z)
# Drill drift over full crossbar height at max grip: tan(0.3 deg) * (36.50 + 0.13)
# = 0.1918; E-drill 0.762 radial float covers mismatch + drift with 0.0778 spare.
HANGER_SCREW_DRIFT = top_frame.DRILL_DRIFT_PER_MM * (
    top_frame.HANGER_GRIP + top_frame.HANGER_GRIP_TOL
)
HANGER_SCREW_FLOAT_SPARE = top_frame.HANGER_SCREW_FLOAT - (
    HANGER_SCREW_MISMATCH + HANGER_SCREW_DRIFT
)
# Max rear-mount yaw about dowel inside bolt clearance float at worst-case
# mismatch and drift; must cover KNIFE_TAP_YAW_DEG for the rock gauge.
_KNIFE_FLOAT_LEFT = top_frame.HANGER_SCREW_FLOAT - HANGER_SCREW_DRIFT
KNIFE_REAR_YAW_RANGE_DEG = math.degrees(
    math.atan(
        (
            math.sqrt(max(_KNIFE_FLOAT_LEFT**2 - HANGER_SCREW_MISMATCH_X**2, 0.0))
            - KNIFE_BLOCK_SHIFT
        )
        / knife_mount.PIN_HOLE_X
    )
)
# Worst-case free rock budget (drawing-guidelines.md rule 19; 2026-10-09 ruling
# >= 5.0 deg; owner ruling 2026-11-08 (Pedro), #2144 item 11.3). Front mount yaw
# is set by the gauge bar (clearance .0040 / 0.1016, fit audit S6), plus ridge
# yaw over the shortest mouth-to-mouth span (codjiflo PR #1978: 14.224 * 0.1016
# / 166.2 = 0.0087), giving t = 0.110 -> ~8.53 deg in Ø.4985 bore (owner ruling
# 2026-11-23, tool audit Q13). Rear mount is accepted directly by the 5.0 deg
# rock gauge (sm_summing_assembly_spec.BOSS_ROCK_TRAVEL). Evaluated at worst-case
# trunnion shoulder (code review C09: KNIFE_SHOULDER_X_MAX, KNIFE_SHOULDER_DROP_MIN).
_KNIFE_BLOCK_DEPTH_MAX = knife_mount.SUPPORT_Z_THICK + knife_mount.BLOCK_SIZE_TOL
KNIFE_RIDGE_MOUTH_SPAN_MIN = _KNIFE_STATION_SPACING - _KNIFE_BLOCK_DEPTH_MAX  # 166.25
# Owner ruling 2026-11-10 (Pedro), #2334, S2: 8.0 in bar spans outer faces (max 7.67 in).
KNIFE_MOUNT_OUTER_SPAN_MAX = _KNIFE_STATION_SPACING + _KNIFE_BLOCK_DEPTH_MAX  # 194.69
KNIFE_GAUGE_BAR_LENGTH = knife_mount.KNIFE_GAUGE_BAR_LENGTH_IN * 25.4  # 203.2
KNIFE_RIDGE_YAW_OFFSET = (
    _KNIFE_BLOCK_DEPTH_MAX * KNIFE_BAR_CLEARANCE / KNIFE_RIDGE_MOUTH_SPAN_MIN
)
# Straight-bar clearance across two conforming bores (owner ruling 2026-11-20
# (Pedro), #2499; recorded corner since fit audit S6). Yaw is free, so only
# vertical plane binds: one bore rises full ∥.002|A at top of ⌖Ø.008|A|B zone
# while the other sits level at bottom -> ∥ + L (⌖ - ∥/2) / S = .00255. Assumes
# both datum-A seats share MHA-FR-02's faced underside plane (#3157).
KNIFE_BAR_FIT_NEED = (
    knife_mount.KNIFE_BORE_PARALLELISM_TOL
    + _KNIFE_BLOCK_DEPTH_MAX
    * (knife_mount.KNIFE_BORE_POSITION_TOL - knife_mount.KNIFE_BORE_PARALLELISM_TOL / 2.0)
    / _KNIFE_STATION_SPACING
)  # 0.0648 (.00255)
# Owner ruling 2026-11-24, fit audit S6: "TURN THE BAR UNTIL IT SLIDES THROUGH
# BOTH MOUNTS; DIA .496 MIN". Worst-case straight bar (.4985 - .00255 = .49595)
# is .00005 under the floor, below the .001 shop reading unit (policy #3518;
# .4990 reamer yields >= .4991 bore), so trial fit governs; guard keeps shortfall < .001.
KNIFE_BAR_READING_UNIT_IN = 0.001
KNIFE_BAR_CORNER_SHORTFALL_IN = knife_mount.KNIFE_GAUGE_BAR_DIA_MIN_IN - (
    2.0 * knife_mount.BORE_R_MIN - KNIFE_BAR_FIT_NEED
) / 25.4  # +.00005
KNIFE_BORE_FAR_END_OFFSET = KNIFE_BAR_CLEARANCE + KNIFE_RIDGE_YAW_OFFSET
KNIFE_FREE_ROCK_WORST_DEG = knife_mount.free_rock_deg(
    KNIFE_BORE_FAR_END_OFFSET,
    hex_w=2.0 * KNIFE_SHOULDER_X_MAX,
    r_bore=knife_mount.BORE_R_MIN,
    shoulder_drop=KNIFE_SHOULDER_DROP_MIN,
)
KNIFE_FREE_ROCK_FLOOR_DEG = spec.KNIFE_FREE_ROCK_FLOOR_DEG
# Dowel slip-fit angular budget (owner ruling 2026-10-27, #2016 option A):
# crossbar ream ⊥Ø.001 to underside (owner ruling 2026-11-06) over pressed length
# minus chamfer (#3124 item 3) plus block hole B ⊥Ø.001 to A (owner ruling
# 2026-11-08 (Pedro), #2144 item 11.3; #3124 item 4) over printed full-diameter
# depth minus conservative 0.5 mm wall allowance (codjiflo round 6; #30 drill
# per owner ruling 2026-11-24, fit audit OQ19 is full size to printed depth).
# Tightest slip allows atan(SLIP_CLEARANCE_MIN / proud bearing length).
KNIFE_HOLE_WALL_ALLOWANCE = 0.5
# Assumption (not a drawing control): clamped face-milled seats conform within
# 0.01 mm across minimum seat depth (13.2 mm), adding atan(0.01 / 13.2) tilt.
KNIFE_SEAT_CONFORMITY = 0.01
_KNIFE_SEAT_DEPTH_MIN = knife_mount.SUPPORT_Z_THICK - knife_mount.BLOCK_SIZE_TOL
KNIFE_DOWEL_TILT_ALLOWED_DEG = math.degrees(
    math.atan(
        knife_dowel.SLIP_CLEARANCE_MIN
        / (knife_dowel.PROUD_MAX - knife_dowel.FREE_END_LEN)
    )
)
_KNIFE_REAM_TILT_WALL = knife_dowel.INSERTION_MIN - knife_dowel.CHAMFER_LEN
_KNIFE_HOLE_TILT_WALL = (
    knife_dowel.SLIP_DEPTH - knife_dowel.SLIP_DEPTH_TOL - KNIFE_HOLE_WALL_ALLOWANCE
)
KNIFE_DOWEL_TILT_REAM_DEG = math.degrees(
    math.atan(top_frame.HANGER_PRESS_HOLE_PERPENDICULARITY_TOL / _KNIFE_REAM_TILT_WALL)
)
KNIFE_DOWEL_TILT_HOLE_DEG = math.degrees(
    math.atan(knife_mount.DOWEL_HOLE_PERPENDICULARITY_TOL / _KNIFE_HOLE_TILT_WALL)
)
KNIFE_DOWEL_TILT_SEAT_DEG = math.degrees(
    math.atan(KNIFE_SEAT_CONFORMITY / _KNIFE_SEAT_DEPTH_MIN)
)
KNIFE_DOWEL_TILT_CHARGED_DEG = (
    KNIFE_DOWEL_TILT_REAM_DEG + KNIFE_DOWEL_TILT_HOLE_DEG + KNIFE_DOWEL_TILT_SEAT_DEG
)


def _assert_hanger_axis_positive_y(
    name: str, transform: list[float], sense: float = 1.0
) -> None:
    """Require the authored fastener axis to remain assembly +Y (or, with
    ``sense`` -1, -Y: the dowels hang from the crossbar)."""
    axis = transform[3:6]
    expected = (0.0, sense, 0.0)
    drift = max(
        abs(actual - target) for actual, target in zip(axis, expected, strict=True)
    )
    if drift > 1e-3:
        raise RuntimeError(
            f"{name}: local +Y fastener axis {axis} is not assembly "
            f"{'+' if sense > 0 else '-'}Y (drift {drift:.4f})"
        )


def _assert_hanger_seat_placement(
    screw: str,
    washer: str,
    station_z: float,
    screw_transform: list[float],
    washer_transform: list[float],
) -> list[float]:
    """Gate actual instance transforms against the two bearing-face seats."""
    _assert_hanger_axis_positive_y(screw, screw_transform)
    _assert_hanger_axis_positive_y(washer, washer_transform)
    screw_o = [value * 1000.0 for value in screw_transform[9:12]]
    washer_o = [value * 1000.0 for value in washer_transform[9:12]]
    if abs(screw_o[0] - KNIFE[0]) > 1e-6 or abs(screw_o[2] - station_z) > 1e-6:
        raise RuntimeError(f"{screw}: axis off the intended knife station")
    if abs(washer_o[0] - screw_o[0]) > 1e-6 or abs(washer_o[2] - screw_o[2]) > 1e-6:
        raise RuntimeError(f"{washer}: washer is not coaxial with {screw}")
    if abs(washer_o[1] - HANGER_WASHER_Y) > 1e-6:
        raise RuntimeError(
            f"{washer}: lower-face/faced-top gap "
            f"{washer_o[1] - HANGER_WASHER_Y:.6f} mm"
        )
    under_head_y = screw_o[1] + hanger_screw.UNDERHEAD_LEN
    washer_top_y = washer_o[1] + hanger_washer.THICKNESS
    if abs(under_head_y - washer_top_y) > 1e-6:
        raise RuntimeError(
            f"{screw}: under-head/washer-upper-face gap "
            f"{under_head_y - washer_top_y:.6f} mm"
        )
    reach = KNIFE_MOUNT_TOP_Y - screw_o[1]
    if abs(reach - HANGER_REACH) > 1e-6:
        raise RuntimeError(f"{screw}: knife-mount reach drifted to {reach:.6f} mm")
    return screw_o


def _assert_knife_hanger_stack() -> None:
    """Gate the purchased screw/dowel stack, print-worst, before any COM
    insertion."""
    if MOUNT_GAP != 0.0:
        raise RuntimeError(
            f"knife-mount top seat must be clamped to the casting: MOUNT_GAP {MOUNT_GAP}"
        )
    if abs(HANGER_WASHER_Y - CROSSBAR_TOP_Y) > 1e-9:
        raise RuntimeError(
            f"knife-hanger washer lower face {HANGER_WASHER_Y:.4f}, the "
            f"finished-underface HANGER_GRIP seat, is not on the faced crossbar "
            f"top {CROSSBAR_TOP_Y:.4f}"
        )
    under_head_y = HANGER_STUD_Y + hanger_screw.UNDERHEAD_LEN
    washer_top_y = HANGER_WASHER_Y + hanger_washer.THICKNESS
    if abs(under_head_y - washer_top_y) > 1e-9:
        raise RuntimeError(
            f"knife-hanger bolt under-head face {under_head_y:.4f} is not on "
            f"the washer upper face {washer_top_y:.4f}"
        )
    if not HANGER_REACH_MIN <= HANGER_REACH <= HANGER_REACH_MAX:
        raise RuntimeError(
            f"modelled knife-hanger reach {HANGER_REACH:.4f} is outside the "
            f"fit-up cut {HANGER_REACH_MIN:.2f}..{HANGER_REACH_MAX:.2f}"
        )
    if hanger_screw.CATALOG_LENGTH - HANGER_CUT_LENGTH_MAX <= hanger_screw.PITCH:
        raise RuntimeError(
            f"longest knife-hanger cut {HANGER_CUT_LENGTH_MAX:.4f} mm leaves "
            f"{hanger_screw.CATALOG_LENGTH:.2f} mm stock without removing its "
            f"factory end ({hanger_screw.PITCH:.4f} mm)"
        )
    if HANGER_ENGAGEMENT_MIN < HANGER_ENGAGEMENT_FLOOR:
        raise RuntimeError(
            f"knife-hanger screw engages {HANGER_ENGAGEMENT_MIN:.3f} mm of full "
            f"thread at its shortest reach {HANGER_REACH_MIN:.3f}, under "
            f"{hanger_screw.ENGAGEMENT_MIN_D} D ({HANGER_ENGAGEMENT_FLOOR:.3f} mm)"
        )
    if HANGER_TIP_CLEARANCE < 0.0:
        raise RuntimeError(
            f"knife-hanger screw reaches {HANGER_REACH_MAX:.3f} mm, past the "
            f"shallowest full thread {knife_mount.STUD_TAP_THREAD_DEPTH_MIN:.3f} mm"
        )
    if HANGER_THREAD_SPARE < 0.0:
        raise RuntimeError(
            f"knife-hanger bolt's useful full-form tail "
            f"{hanger_screw.THREAD_LENGTH_MIN - hanger_screw.INCOMPLETE_TIP_LEN_MAX:.6f} mm "
            f"does not span its {HANGER_REACH_MAX:.6f} mm reach"
        )
    if HANGER_SCREW_CLEARANCE <= 0.0:
        raise RuntimeError(
            "knife-hanger screw does not clear the crossbar hole: "
            f"{HANGER_SCREW_CLEARANCE:.4f} mm diametral clearance"
        )
    if HANGER_SCREW_FLOAT_SPARE <= 0.0:
        raise RuntimeError(
            f"knife-hanger screw float {top_frame.HANGER_SCREW_FLOAT:.4f} does not "
            f"cover the dowel and tap mismatch {HANGER_SCREW_MISMATCH:.4f} plus the "
            f"clearance hole's drill drift {HANGER_SCREW_DRIFT:.4f}"
        )
    if KNIFE_REAR_YAW_RANGE_DEG < KNIFE_TAP_YAW_DEG:
        raise RuntimeError(
            f"rear knife mount turns at most {KNIFE_REAR_YAW_RANGE_DEG:.3f} deg about "
            f"its dowel inside the bolt float, under the {KNIFE_TAP_YAW_DEG:.3f} deg "
            "the gauge bar's line and play can ask of it"
        )
    if KNIFE_GAUGE_BAR_LENGTH <= KNIFE_MOUNT_OUTER_SPAN_MAX:
        raise RuntimeError(
            f"the {KNIFE_GAUGE_BAR_LENGTH:.1f} gauge bar does not span both knife "
            f"mounts' outer faces ({KNIFE_MOUNT_OUTER_SPAN_MAX:.2f})"
        )
    # The trial governs only while the corner pair's shortfall under the
    # floor stays below the shop's reading unit (fit audit S6).
    if KNIFE_BAR_CORNER_SHORTFALL_IN >= KNIFE_BAR_READING_UNIT_IN:
        raise RuntimeError(
            f"the gauge bar's DIA {knife_mount.KNIFE_GAUGE_BAR_DIA_MIN_IN:.4f} MIN "
            f"stands {KNIFE_BAR_CORNER_SHORTFALL_IN:.5f} over the largest straight "
            "bar two conforming bores pass (∥ pitch plus ⌖ height over the "
            f"stations), a reading unit ({KNIFE_BAR_READING_UNIT_IN:.3f}) or more"
        )
    if KNIFE_FREE_ROCK_WORST_DEG < KNIFE_FREE_ROCK_FLOOR_DEG:
        raise RuntimeError(
            f"knife edge rocks {KNIFE_FREE_ROCK_WORST_DEG:.3f} deg at the worst "
            f"case (gauge-bar far-end offset {KNIFE_BORE_FAR_END_OFFSET:.4f}), under "
            f"{KNIFE_FREE_ROCK_FLOOR_DEG}"
        )
    if KNIFE_DOWEL_TILT_CHARGED_DEG >= KNIFE_DOWEL_TILT_ALLOWED_DEG:
        raise RuntimeError(
            f"knife-mount dowel tilt {KNIFE_DOWEL_TILT_CHARGED_DEG:.4f} deg binds "
            f"the tightest slip, which takes {KNIFE_DOWEL_TILT_ALLOWED_DEG:.4f} deg: "
            f"crossbar ream ⊥Ø{top_frame.HANGER_PRESS_HOLE_PERPENDICULARITY_TOL} "
            f"over its {_KNIFE_REAM_TILT_WALL:.1f} wall "
            f"{KNIFE_DOWEL_TILT_REAM_DEG:.4f} deg + block hole "
            f"⊥Ø{knife_mount.DOWEL_HOLE_PERPENDICULARITY_TOL} over its "
            f"{_KNIFE_HOLE_TILT_WALL:.1f} wall {KNIFE_DOWEL_TILT_HOLE_DEG:.4f} deg "
            f"+ seat conformity {KNIFE_SEAT_CONFORMITY} over "
            f"{_KNIFE_SEAT_DEPTH_MIN:.1f} {KNIFE_DOWEL_TILT_SEAT_DEG:.4f} deg "
            f"(owner ruling 2026-10-27, #2016)"
        )
    # Both parts' dowel stations are the dowel spec's one station (Owner
    # ruling 2026-11-08 (Pedro), #2144 item 11.3), and the knife mount's
    # round hole, 9.5 deep from its top seat, is deep enough for the proud
    # pin hanging from the crossbar's 12.0 ream (the spec asserts the
    # print-worst case).
    expected_stations = (knife_dowel.HANGER_OFFSET,)
    for owner, stations in (
        ("knife mount", KNIFE_DOWEL_X_OFFSETS),
        ("crossbar", top_frame.HANGER_PIN_XS),
    ):
        if len(stations) != knife_dowel.PER_MOUNT or any(
            abs(station - expected) > 1e-9
            for station, expected in zip(stations, expected_stations, strict=True)
        ):
            raise RuntimeError(
                f"{owner} dowel stations {stations} are not the dowel spec's "
                f"{expected_stations}"
            )
    slip_floor_y = KNIFE_MOUNT_TOP_Y - knife_mount.PIN_HOLE_DEPTH
    if (
        KNIFE_DOWEL_END_Y <= slip_floor_y
        or knife_dowel.SLIP_DEPTH_CLEARANCE_MIN <= 0.0
    ):
        raise RuntimeError(
            f"knife-mount dowel end {KNIFE_DOWEL_END_Y:.4f} bottoms the knife "
            f"mount's slip hole (floor {slip_floor_y:.4f}; worst clearance "
            f"{knife_dowel.SLIP_DEPTH_CLEARANCE_MIN:.3f} mm)"
        )
    log(
        f"knife-hanger stack: seat {KNIFE_MOUNT_TOP_Y:.4f} (gap {MOUNT_GAP}), "
        f"washer {HANGER_WASHER_Y:.4f}, bolt under-head {HANGER_UNDERHEAD_Y:.4f}, "
        f"tip {HANGER_STUD_Y:.4f}; reach "
        f"{HANGER_REACH:.3f} ({HANGER_REACH_MIN:.3f}..{HANGER_REACH_MAX:.3f}); "
        f"full thread {HANGER_ENGAGEMENT_MIN:.3f} >= {HANGER_ENGAGEMENT_FLOOR:.3f}; "
        f"tip {HANGER_TIP_CLEARANCE:.3f} under the thread; crossbar clearance "
        f"{HANGER_SCREW_CLEARANCE:.4f}, mismatch {HANGER_SCREW_MISMATCH:.4f} + "
        f"drift {HANGER_SCREW_DRIFT:.4f} <= {top_frame.HANGER_SCREW_FLOAT:.4f} "
        f"(spare {HANGER_SCREW_FLOAT_SPARE:.4f}); dowel {KNIFE_DOWEL_END_Y:.4f}.."
        f"{KNIFE_DOWEL_Y:.4f} over the slip floor {slip_floor_y:.4f} mm; rock "
        f"{KNIFE_FREE_ROCK_WORST_DEG:.3f} deg (bar t {KNIFE_BORE_FAR_END_OFFSET:.4f}); "
        f"tap yaw {KNIFE_TAP_YAW_DEG:.3f} <= rear range {KNIFE_REAR_YAW_RANGE_DEG:.3f} deg"
    )


# --- purchased counter spring and directly threaded lower anchor -----------
import sm_vn_counter_spring_stock_geom as counter_stock  # noqa: E402
import sm_gooseneck_geom  # noqa: E402
from _counter_spring_hang import assert_counter_spring_top_hang  # noqa: E402
import spring_mount_geom as spring_mounts  # noqa: E402
import sm_summing_lever_interface as sm_summing_lever_spec  # noqa: E402
from stock_anchor_geom import ANCHOR_9490T1  # noqa: E402

BOSS_HOOK_POS = (*spring_mounts.COUNTER_ANCHOR_XY, SUMMING_Z)
# The counter spring and gooseneck use complete calibrated placements loaded by
# ``counter_seat`` before assembly creation.

UPPER_EYE_NOTES = (
    "MHA-SM-05: BOND INTO MHA-SM-01 WITH LOCTITE 638; CURE 24 H.\n"
    "MHA-SM-VN-56: SEAT SHOULDER ON MHA-SM-05 END FACE.\n"
    "UPPER EYE RIDES FREE ON SHOULDER UNDER THE HEAD.\n"
    "NO THREADLOCKER."
)
# The top-frame hub bore runs the full rail band and on through the underside
# boss (fr_top_frame_spec.HUB_BOSS_DROP below the rail underside).
HUB_BORE_BOTTOM_Y = CASTING_UNDERSIDE_Y - top_frame.HUB_BOSS_DROP
HUB_BORE_TOP_Y = CROSSBAR_TOP_Y


def _assert_gooseneck_leg_spans_hub_bore(
    gooseneck_origin_y: float, label: str
) -> None:
    """Require the bare straight leg through the top-frame hub bore's length.

    Owner rulings 2026-11-08 (Pedro), #2315: the reference machine has no
    sleeve; MHA-FR-02's hub is bored to slide on the bare Ø12.70 tube
    (fr_top_frame_spec.GOOSENECK_BORE_DIA), so at this setting the straight
    leg (LEG_BOTTOM up to the bend's entry tangent LEG_TOP) must run from
    below the hub boss's bottom (HUB_BORE_BOTTOM_Y) to above the rail's faced
    top (HUB_BORE_TOP_Y): the set screw then bears on the leg, and neither
    the leg's foot nor the bend enters the bore.
    """
    leg_bottom = gooseneck_origin_y + sm_gooseneck_geom.LEG_BOTTOM
    leg_top = gooseneck_origin_y + sm_gooseneck_geom.LEG_TOP
    if not (leg_bottom <= HUB_BORE_BOTTOM_Y and HUB_BORE_TOP_Y <= leg_top):
        raise RuntimeError(
            f"gooseneck leg y {leg_bottom:.3f}..{leg_top:.3f} at the {label} "
            f"setting does not span the top-frame hub bore "
            f"{HUB_BORE_BOTTOM_Y:.3f}..{HUB_BORE_TOP_Y:.3f}"
        )
    log(
        f"gooseneck leg ({label}): y {leg_bottom:.3f}..{leg_top:.3f} spans the "
        f"hub bore {HUB_BORE_BOTTOM_Y:.3f}..{HUB_BORE_TOP_Y:.3f} "
        f"({HUB_BORE_BOTTOM_Y - leg_bottom:.3f} below, "
        f"{leg_top - HUB_BORE_TOP_Y:.3f} above)"
    )


# --- assembly settings as model dimensions (MHA-SM-00 sheet 1) -------------
# Blanked Front-plane construction sketches (sketch x = machine X, y = machine
# Y), every vertex driven from a global; the drawing shows each in the one
# view that dimensions it and imports only its marked dimension.
_SETTING_GLOBALS = {
    "SmKnifeY": spec.KNIFE_POINT[1],
    "SmCounterScrewX": spec.COUNTER_SCREW_POINT[0],
    "SmCounterScrewY": spec.COUNTER_SCREW_POINT[1],
    "SmDowelX": spec.DOWEL_PROUD_TOP_POINT[0],
    "SmDowelTopY": spec.DOWEL_PROUD_TOP_POINT[1],
    "SmDowelEndY": spec.DOWEL_PROUD_END_POINT[1],
}
if not (
    spec.KNIFE_POINT[0] < 0.0 < spec.KNIFE_POINT[1]
    and spec.COUNTER_SCREW_POINT[0] < spec.KNIFE_POINT[0]
    and spec.DOWEL_PROUD_TOP_POINT[0] < 0.0 < spec.DOWEL_PROUD_END_POINT[1]
):
    raise AssertionError("summing setting drives assume x < 0 < y, screw left of knife")
# The proud setting's line is the modelled dowel's own axis and ends.
if (
    abs(spec.DOWEL_PROUD_TOP_POINT[1] - KNIFE_MOUNT_TOP_Y) > 1e-9
    or abs(spec.DOWEL_PROUD_END_POINT[1] - KNIFE_DOWEL_END_Y) > 1e-9
    or abs(spec.DOWEL_PROUD_TOP_POINT[0] - (KNIFE[0] + KNIFE_DOWEL_X_OFFSETS[0])) > 1e-9
):
    raise AssertionError("the dowel proud setting is off the modelled dowel")


def _construction_line(
    adapter, start: tuple[float, float], end: tuple[float, float], label: str
) -> str:
    set_sketch_direct_db(adapter, True)
    line = check(label, adapter.add_line(start[0], start[1], end[0], end[1]))
    set_sketch_direct_db(adapter, False)
    segment = _early_bound(adapter._sketch_entities[line], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{label} is not construction")
    return line


def _finish_setting(
    adapter, feature: str, dims: SketchDims, marked: str
) -> None:
    ensure_fully_defined(adapter, feature)
    check(f"exit {feature} sketch", adapter.exit_sketch())
    name_last_feature(adapter, feature)
    for name, expression in dims.apply(adapter, feature):
        drive_dimension(adapter, name, expression)
    mark_dimensions_for_drawing(adapter, feature, {marked})


def _author_settings(adapter) -> None:
    """CounterSetting: the MHA-SM-VN-56 axis above the knife contact level (the
    gooseneck height the level setting finds).  DowelProudSetting: each
    MHA-SM-VN-53's free end below the crossbar underside (the proud its press
    sets, owner decision 2026-11-19, #3124 item 3)."""
    for name, value in _SETTING_GLOBALS.items():
        set_global(adapter, name, f"{value}mm")

    # The setting line runs up the counter spring's axis, from the knife
    # contact level to the screw axis, so the only printed construction lies
    # along the spring it sets (a slant from the knife would cross the spring).
    knife, screw = spec.KNIFE_POINT, spec.COUNTER_SCREW_POINT
    base = (screw[0], knife[1])
    dims = SketchDims()
    check("create counter setting sketch", adapter.create_sketch("Front"))
    line = _construction_line(adapter, base, screw, "counter setting line")
    check(
        "counter setting vertical",
        adapter.add_sketch_constraint(line, None, "vertical"),
    )
    anchor_point_to_origin(
        adapter, f"{line}.start", *base, "spring axis at knife level"
    )
    dims.record("CounterScrewX", '-"SmCounterScrewX"')
    dims.record("KnifeY", '"SmKnifeY"')
    dimension_between(
        adapter, f"{line}.start", f"{line}.end", "vertical_distance",
        spec.COUNTER_SCREW_RISE, "counter screw rise",
    )
    dims.record(spec.COUNTER_DIMENSION, '"SmCounterScrewY" - "SmKnifeY"')
    _finish_setting(adapter, spec.COUNTER_FEATURE, dims, spec.COUNTER_DIMENSION)

    # The proud line runs down the dowel's own axis, from the underside (the
    # mount's clamped top seat) to the pin's free end.
    top, end = spec.DOWEL_PROUD_TOP_POINT, spec.DOWEL_PROUD_END_POINT
    dims = SketchDims()
    check("create dowel proud setting sketch", adapter.create_sketch("Front"))
    line = _construction_line(adapter, top, end, "dowel proud setting line")
    check(
        "dowel proud setting vertical",
        adapter.add_sketch_constraint(line, None, "vertical"),
    )
    anchor_point_to_origin(adapter, f"{line}.start", *top, "dowel axis at the underside")
    dims.record("DowelX", '-"SmDowelX"')
    dims.record("DowelTopY", '"SmDowelTopY"')
    dimension_between(
        adapter, f"{line}.start", f"{line}.end", "vertical_distance",
        knife_dowel.PROUD, "dowel proud",
    )
    dims.record(spec.DOWEL_PROUD_DIMENSION, '"SmDowelTopY" - "SmDowelEndY"')
    _finish_setting(
        adapter, spec.DOWEL_PROUD_FEATURE, dims, spec.DOWEL_PROUD_DIMENSION
    )

    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    for feature in spec.SETTING_FEATURES:
        blank_sketch(adapter, feature)


def _assert_counter_spring_hang(pose: spring_mounts.SpringPose) -> None:
    """Require full direct thread engagement, a cut end flush with the boss
    underside and a tensioned supplier spring."""
    anchor = ANCHOR_9490T1
    tap = sm_summing_lever_spec.COUNTER_HOLE_SPEC
    if tap.kind != "tapped" or tap.size != anchor.thread_size:
        raise RuntimeError("counter anchor requires its matching native through tap")
    thread_top = BOSS_HOOK_POS[1] + anchor.thread_start_y_mm
    boss_top = spring_mounts.COUNTER_BOSS_TOP_Y
    boss_bottom = boss_top - sm_summing_lever_spec.ANCHOR_H
    cut_end = thread_top - spring_mounts.COUNTER_SHANK_LENGTH_MM
    if abs(cut_end - boss_bottom) > 1e-6:
        raise RuntimeError(
            f"counter anchor cut end stands {cut_end - boss_bottom:.4f} mm off the "
            "boss underside, not flush"
        )
    engagement = min(boss_top, thread_top) - max(boss_bottom, cut_end)
    if abs(engagement - sm_summing_lever_spec.ANCHOR_H) > 1e-6:
        raise RuntimeError(
            f"counter anchor engages {engagement:.4f} mm of the boss, expected "
            f"{sm_summing_lever_spec.ANCHOR_H:.4f}"
        )
    standoff = thread_top - boss_top
    counter_stock.validate_length_mm(pose.length_mm)
    log(
        f"counter lower anchor: {tap.size} direct through tap, "
        f"{sm_summing_lever_spec.ANCHOR_H:.3f} mm engagement, cut end flush with "
        f"the boss underside, eye {standoff:.3f} mm above the boss; "
        f"spring inside length {pose.length_mm:.4f} mm, "
        f"calibrated force {spring_mounts.counter_force_n(pose.length_mm):.3f} N"
    )


def build(adapter) -> dict[str, str]:
    # Flip seeds + free-DOF contract: cad/config/assemblies/<ASM_NAME>.yaml.
    activate_assembly_contract(ASM_NAME)
    counter_seat, gooseneck_origin_y = settled_spring_seats.counter_seat()
    counter_pose = counter_seat.pose
    _assert_counter_spring_hang(counter_pose)
    assert_counter_spring_top_hang(counter_pose, gooseneck_origin_y)
    _assert_gooseneck_leg_spans_hub_bore(
        spring_mounts.GOOSENECK_ORIGIN_Y, "reference"
    )
    _assert_gooseneck_leg_spans_hub_bore(gooseneck_origin_y, "settled")
    _assert_knife_hanger_stack()

    # Reset the free-DOF manifest buffer before any *_driver(free_dof_key=...)
    # call: each freed DOF is recorded (never authored) and persisted below.
    reset_dof_manifest()
    check("create_assembly", adapter.create_assembly())
    apply_package_model_units(adapter, assembly_contract(ASM_NAME).drawing_unit, label=ASM_NAME)

    # Knife bearing supports (front first so the auto-fixed seed is structure).
    # Each support's "knife axis" is the upper bore contact line; the lever's
    # Axis3 (hex top vertex ridge) mates coincident to it.
    km = place_component(
        adapter,
        "sm-knife-mount",
        [KNIFE[0], KNIFE_CONTACT_Y, KNIFE_MOUNT_Z_PLUS],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label="knife-mount (front)",
    )
    place_component(
        adapter,
        "sm-knife-mount",
        [KNIFE[0], KNIFE_CONTACT_Y, KNIFE_MOUNT_Z_MINUS],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label="knife-mount (back)",
    )
    # One cut #10-24 hex bolt and one SAE washer per mount: washer lower
    # face on the crossbar's faced top, bolt under-head on the washer upper face.
    # The dowel, pressed up the crossbar's ream to its set proud, stands
    # down into the block's round hole (+X, datum B; Owner ruling 2026-11-08
    # (Pedro), #2144 item 11.3). Every hardware instance is independently
    # fixed; no operational DOF is added.
    hanger_screws: list[str] = []
    hanger_washers: list[str] = []
    knife_dowels: list[str] = []
    for side, station_z in (
        ("front", KNIFE_MOUNT_Z_PLUS),
        ("back", KNIFE_MOUNT_Z_MINUS),
    ):
        hanger_washers.append(
            place_component(
                adapter,
                "sm-vn-knife-hanger-washer",
                [KNIFE[0], HANGER_WASHER_Y, station_z],
                [0.0, 0.0, 0.0],
                IDENTITY,
                ground=True,
                label=f"knife-hanger-washer ({side})",
            )
        )
        hanger_screws.append(
            place_component(
                adapter,
                "sm-vn-knife-hanger-stud",
                [KNIFE[0], HANGER_STUD_Y, station_z],
                [0.0, 0.0, 0.0],
                IDENTITY,
                ground=True,
                label=f"knife-hanger-stud ({side})",
            )
        )
        for x_offset in KNIFE_DOWEL_X_OFFSETS:
            knife_dowels.append(
                place_component(
                    adapter,
                    "sm-vn-knife-mount-dowel",
                    [KNIFE[0] + x_offset, KNIFE_DOWEL_Y, station_z],
                    [180.0, 0.0, 0.0],
                    KNIFE_DOWEL_ROWS,
                    ground=True,
                    label=f"knife-mount-dowel ({side}, x {x_offset:+.3f})",
                )
            )

    # Verify live top-level instance counts for bolts, washers, and dowels.
    live_names = component_names(adapter)
    for stem, inserted, count in (
        ("sm-vn-knife-hanger-stud", hanger_screws, 2),
        ("sm-vn-knife-hanger-washer", hanger_washers, 2),
        ("sm-vn-knife-mount-dowel", knife_dowels, knife_dowel.QUANTITY),
    ):
        live = [
            name for name in live_names if name == stem or name.startswith(f"{stem}-")
        ]
        if len(live) != count or set(live) != set(inserted):
            raise RuntimeError(
                f"{stem}: expected exactly {count} inserted instances, got "
                f"{sorted(live)}"
            )

    # Read back both physical stacks: each washer's lower bearing face on
    # the faced top, each bolt's head on its own washer, coaxial at the
    # intended knife station. Check each dowel's offset and pressed height.
    per_mount = knife_dowel.PER_MOUNT
    station_dowels = [
        knife_dowels[index : index + per_mount]
        for index in range(0, len(knife_dowels), per_mount)
    ]
    for screw, washer, dowels, station_z in zip(
        hanger_screws,
        hanger_washers,
        station_dowels,
        (KNIFE_MOUNT_Z_PLUS, KNIFE_MOUNT_Z_MINUS),
        strict=True,
    ):
        screw_o = _assert_hanger_seat_placement(
            screw,
            washer,
            station_z,
            component_transform(adapter, screw),
            component_transform(adapter, washer),
        )
        for dowel, x_offset in zip(dowels, KNIFE_DOWEL_X_OFFSETS, strict=True):
            dowel_transform = component_transform(adapter, dowel)
            _assert_hanger_axis_positive_y(dowel, dowel_transform, sense=-1.0)
            dowel_o = [value * 1000.0 for value in dowel_transform[9:12]]
            dowel_offset = (dowel_o[0] - screw_o[0], dowel_o[2] - screw_o[2])
            if abs(dowel_offset[0] - x_offset) > 1e-6 or abs(dowel_offset[1]) > 1e-6:
                raise RuntimeError(
                    f"{dowel}: offset (x, z) {dowel_offset[0]:.6f}, "
                    f"{dowel_offset[1]:.6f} mm from {screw}, not "
                    f"({x_offset:.3f}, 0)"
                )
            if abs(dowel_o[1] - KNIFE_DOWEL_Y) > 1e-6:
                raise RuntimeError(
                    f"{dowel}: {dowel_o[1] - KNIFE_DOWEL_Y:.6f} mm off its pressed "
                    "height in the crossbar ream"
                )
    # Summing lever: knife-edge revolute (Axis3 coincident to support ridge)
    # plus Front-plane axial distance; rock DOF is freed (recorded in DOF
    # manifest, never authored) for the M6 Motion study.
    sl = place_component(
        adapter,
        "sm-summing-lever",
        [KNIFE[0], KNIFE[1], SUMMING_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
    )
    sl_o = component_origin(adapter, sl)
    # Lever axes: Axis1 = pivot cylinder centre, Axis2 = anchor, Axis3 = hex
    # knife ridge (5.13 above centre). Mate Axis3 to Axis1@knife-mount so the
    # freed rock DOF pivots on the knife edge.
    coincident_mate(
        adapter,
        named_ref(f"Axis3@{sl}", "AXIS"),
        named_ref(f"Axis1@{km}", "AXIS"),
        label="summing-lever knife pivot",
        verify=(sl, sl_o),
    )
    # Pin axial Z-slide with Front-plane distance (0 mm).
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{sl}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        abs(sl_o[2]),
        label="summing-lever axial",
        verify=(sl, sl_o),
    )
    # Freed rock DOF (recorded in DOF manifest, never authored). Uses an angle
    # between Right planes because the boss spin-ref sits directly -X of the
    # pivot (Δy=0), making distance-to-Top degenerate.
    angle_driver(
        adapter,
        named_ref(f"Right Plane@{sl}", "PLANE"),
        named_ref("Right Plane", "PLANE"),
        0.0,
        label="summing-lever rock PARK driver (freed in default build)",
        verify=(sl, sl_o),
        free_dof_key="lever_rock",
    )
    # The purchased, trimmed open eye threads directly into the lever's boss.
    # Locking records that rigid threaded connection while preserving lever rock.
    bh = place_component(
        adapter,
        "sm-vn-boss-hook",
        list(BOSS_HOOK_POS),
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
    )
    lock_mate(
        adapter,
        named_ref(f"ScrewAxis@{bh}", "AXIS"),
        named_ref(f"Axis2@{sl}", "AXIS"),
        label="boss-hook keyed",
    )
    # Preserve the vendor +X coil frame and required half-turn clocking at the
    # complete fixed measured pose; no seed placement or corrective move follows.
    place_component(
        adapter,
        "sm-vn-counter-spring",
        [*counter_pose.centre_xy, SUMMING_Z],
        euler_from_rows(counter_pose.rotation_rows),
        counter_pose.rotation_rows,
    )
    # Ry(180): the gooseneck's overhang arm reaches from the east column toward
    # the machine centre. Its measured origin Y is inserted directly; its
    # bare leg is held in the top-frame rail-hub bore by its 1/4-20 set screw.
    place_component(
        adapter,
        "sm-gooseneck",
        [COLUMN_X, gooseneck_origin_y, SUMMING_Z],
        [0.0, 180.0, 0.0],
        ROT_Y_180,
    )
    # MHA-SM-05, bonded in the arm end (owner rulings 2026-11-08 (Pedro),
    # #2315): its origin is the end face's centre with the spigot along local
    # +X, so the gooseneck's own Ry(180) runs the spigot to machine -X, into
    # the tube's faced end.  Fixed, as the bond holds it to the fixed
    # gooseneck; no operational DOF.
    end_axis_y = gooseneck_origin_y + sm_gooseneck_geom.ARM_Y
    # Literal stems, one call each: _buildgraph's source-expression contract
    # and the hanger-stack recipe count read them.
    place_component(
        adapter,
        "sm-gooseneck-end-plug",
        [spring_mounts.GOOSENECK_END_X, end_axis_y, SUMMING_Z],
        [0.0, 180.0, 0.0],
        ROT_Y_180,
    )
    # The shoulder screw's origin is its shoulder end face, local +Z to the
    # head; ROT_Y_POS90 maps +Z to machine +X, so the shoulder seats on the
    # plug's end face and the thread runs into its blind tap.  Fixed at its
    # seated pose; the eye rides free on the shoulder (#2144 item 11.4) and
    # adds no operational DOF.
    screw_rows = ROT_Y_POS90
    place_component(
        adapter,
        "sm-vn-gooseneck-shoulder-screw",
        [spring_mounts.GOOSENECK_END_X, end_axis_y, SUMMING_Z],
        euler_from_rows(screw_rows),
        screw_rows,
    )

    # Certify as-built DOF: lever rock is the sole freed DOF, and the lock-mated
    # boss-hook must stay under-constrained with the lever (grounding it would
    # freeze the anchor while the lever swings).
    lever_riders = ("sm-summing-lever", "sm-vn-boss-hook")
    assert_free_dof_necessity(
        adapter,
        1,
        required_stems=lever_riders,
        allowed_stems=lever_riders,
    )
    write_dof_manifest(ASM_NAME)
    check_no_interference(
        adapter,
        allowed_pairs=ALLOWED_PAIRS,
    )
    _author_settings(adapter)
    # Title-block identity for the assembly drawing (draw_sm_summing_assembly.py):
    # assembly_title_properties supplies the Title/Generator and TOL_* cells
    # finalize_drawing requires without consulting the part registry.
    # Component drawings own their material and finish specifications.
    apply_custom_properties(
        adapter,
        {
            **assembly_title_properties(ASM_NAME),
            "Revision Description": "Initial release",
            "Material": "SEE COMPONENT DRAWINGS",
            "Material Specification": "SEE COMPONENT DRAWINGS",
            "Finish": "SEE COMPONENT DRAWINGS",
            "Quantity": "1",
            "Manufacturing Notes": UPPER_EYE_NOTES,
            "Drawn By": DRAWN_BY,
        },
    )
    # The package drawing's exploded views reference Default (shaded) or
    # Default Simplified, so the explode is authored in both.
    author_in_drawing_configurations(
        adapter, ASM_NAME, lambda configuration: create_summing_explode(adapter, configuration)
    )
    return save_assembly_and_images(
        adapter,
        ASM_NAME,
        native_contact_check=assert_assembly_spring_contacts,
    )


if __name__ == "__main__":
    sys.exit(run_build(build))

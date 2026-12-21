r"""Drive-train subassembly builder (book ch. 11-13, 30).

Builds the complete drive train in machine coordinates (assembly origin = base
origin). The raised post journal and swing-plate seat define the common drive
plane, with crank height solved against the unrelieved platform:

* cone set: 20 cone gears and the 64T crank-drive gear seated perpendicular to
  the stepped shaft (p.18/p.20 photos). The shaft is inclined in plan and
  carried at both ends on the cone swing platform (p.18 wedge plate labelled
  "pivot" at its tip): big end journaled in the green pivot post, tip end play
  set by the MHA-DT-39 end screw in the tip block against MHA-DT-38 on T006's
  pivot. Pivoting vertically at the tip lets the whole set swing horizontally
  out of mesh (p1 disengage DOF), giving the big gears the largest throw.
* cylinder drum: 20 identical 120T gears spinning freely on the stationary
  arbor along Z at CAM_SHAFT_XY, carried by pedestals at both ends. Each
  asymmetric gear/cam sandwich is flipped end-for-end with its local +Y cosine
  phase kept up (pp. 66-67).
* crankshaft: runs along Z in the merged green column (cone-pivot-post:
  big-end journal + crank pedestal in one casting riding the swing plate),
  above the 64T (ch. 30 GT: crank axle at y = 144.8, near-vertical 16T:64T
  mesh). Carries the crank arm, separate through hub, handle, and inboard 16T
  pinion. The T12 removable crank chain wheel (ch. 23) belongs to paper-drive
  to avoid top-level duplication (#189). Removable MHA-DT-09 crosses hub
  MHA-DT-31 and shaft MHA-DT-11 behind the arm; axial MHA-DT-VN-59 keys the
  arm/hub seam at six o'clock.
* alignment pinion (ch. 25): 32T zeroing drum and swing rig, parked
  disengaged, inboard of the drum and level with the drive axis (GT).

True-cone mesh geometry: configured 48DP PA20 cone/drum/alignment teeth and a
normal-24DP PA20 crank pair (`cone_line` derives incline, radius step, channel
pitch, and shaft seat pitch). A gear perpendicular to a shaft inclined `i` in
plan contacts the parallel-axis drum with the tooth facing the drum, located
`r*sin(i)` south along the shaft from the gear centre at `x_centre - r*cos(i)`.
Station centres step in X by `RADIUS_STEP*cos(i)` and sit at
`z_drum_j + r_j*sin(i)` so every contact tooth lands in its drum plane. Those
centres lie on one straight shaft when `sin(i) = RADIUS_STEP / Z_PITCH`, with
seat pitch `Z_PITCH*cos(i)` (`cone_line.SEAT_PITCH`). `CONE_FACE` floors that
pitch to four places so the gears stack face to face (user ruling 2026-09-28:
the photo-measured drum grid takes precedence over the inconsistent ch. 12
book figures). Because `tan(cone half-angle) = RADIUS_STEP / SEAT_PITCH =
tan(i)`, the drum-side cone generator runs parallel to the drum axis (p.18).

Drum engagement is intentionally partial (ch. 12): the contact tooth crosses
the 3 mm drum face obliquely with `+-DRUM_FACE/2*tan(i)` penetration variation,
and `X_PITCH` backs the cone off by `PEN_EDGE_SLACK` at the deepest crossing
point (`dt_mesh_checks` runs closed-form checks). For the near-vertical
16T:64T mesh, radial interleave is nearly constant across the face and the
crossing shows up as lateral flank misregistration. The 64T uses straight
right-hand teeth inclined at the cone incline (owner ruling 2026-11-10, #2332)
sharing normal pitch and pressure angle with the straight 16T pinion. The
pinion sits proud of the uncut pivot-post boss face (img06) with its south
tooth face 0.25 mm north of the boss; `crank_mesh_stack` checks fixed-centre
backlash. The 64T contact tooth sits `r*cos(alpha)*sin(i)` north of its centre.

Positions follow `cad/DIMENSIONS.md` ch. 13. Gear scripts seed a tooth on local
+X: cone gears stay at phase 0 (even tooth counts place a tooth at 180 deg),
drum gears pre-rotate +1.5 deg (half a 3 deg pitch) for tooth-in-gap contact,
and the crank pinion seeds `PINION_SEED_DEG`.

Kinematic model and certification: the stationary arbor and pedestals are
grounded, the swing platform floats with its riders seated on it, and all
moving parts are inserted on their solved transforms before mating. Four
operational DOFs (crank spin, cone-platform swing, pinion engage swing,
lift-rod/cam spin) stay free with their drive specs recorded in
`.drive-train.dof.json` for `verify:kinematics`. `assert_free_dof_necessity`
and `check_no_interference` certify the as-built pose.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_drive_train_assembly.py
"""

from __future__ import annotations

import math
import os
import sys

import _config
import _telemetry
from _check import check, log
from _com import _early_bound
from _component_references import bind_component_selectors
from _custom_properties import apply_custom_properties
from _dimensions import drive_dimension, set_global
from _drawing_marks import DRAWN_BY, mark_dimensions_for_drawing
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_tolerances import _set_tolerance_precision, set_dimension_symmetric_tolerance
from _feature_tree import name_last_feature
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
import dt_cylinder_bank_setting_spec as bank_settings
import dt_drum_station_setting_spec as drum_station_setting
from _assembly_contract import assembly_contract
from _document_units import apply_package_model_units
from _rebuild import force_rebuild
from _session import run_build
from _printed_tolerance import angular_band_deg, drilled_oversize_mm, printed_deviations
from _transforms import ROT_X_NEG90, ROT_Y_180, compose_rows, euler_from_rows
from channel_frame_geom import (
    CYLINDER_LOCK_PHASE_DEG,
)
from _cone_axis_constants import (
    GEAR_AXIS_SHIFT,
)
from dt_cone_pivot_post_installation import POST_ROTATION_Y_DEG
from dt_cone_tip_block_spec import (
    TIP_BLOCK_STATION,
)
# The cone journal line and its named stations live in the pure cone_line
# module, so the base's pivot seat and the paper-drive crank sprocket read the
# same numbers without importing this script.
from cone_line import (
    CONE_FACE_STATION_REFERENCE,
    COS_I,
    DRUM_FACE,
    INCLINE_DEG,
    PIVOT_STATION,
    POST_STATION,
    SEAT_PITCH,
    SHAFT_T120_STATION,
    SIN_I,
    T006_NORTH_FACE,
    X_CRANK,
    X_DRUM,
    Y_BASE_TOP,
    Y_CRANK,
    Y_DRIVE,
    Z_DRUM0,
    Z_PITCH,
    cone_seat,
    cone_station,
)
from _assembly import (
    activate_assembly_contract,
    angle_driver,
    assembly_title_properties,
    apply_component_color,
    assert_component_placed,
    assert_free_dof_necessity,
    author_in_drawing_configurations,
    check_no_interference,
    coincident_mate,
    component_transform,
    distance_driver,
    lock_mate,
    named_ref,
    parallel_mate,
    place_component,
    reledger_to_solved,
    reset_dof_manifest,
    save_assembly_and_images,
    suspend_automatic_assembly_rebuilds,
    whats_wrong,
)
from _assembly_couplings import (
    gear_mate,
    gear_mates_batch,
)
from _assembly_patterns import (
    assert_pattern_targets,
    linear_component_pattern,
    grid_component_pattern,
    PatternDirection,
)
from _dt_drive_train_interference import ALLOWED_PAIRS
from _dt_drive_train_explode import create_drive_train_explode
from dt_drive_train_assembly_spec import (
    COLLAR_PIN_ROLE,
)

# CopyWithMates2 helpers for the cone-gear ladder (#228); importing _cwm adds
# it to this assembly's cache key.
from _cwm import (  # noqa: E402
    component_constrained_status,
    component_mate_count,
    component_mate_dump,
    copy_with_mates,
    external_mate_rows,
    mates_with_owners,
    put_component_pose,
    resolve_entity,
)

ASM_NAME = "dt-drive-train"

# Normal pitch and cone incline determine the inclined transverse pitch; the
# straight 16T and both gears' addenda use the normal cutter.
from dt_crank_drive_gear_spec import (  # noqa: E402
    CUTTER_DIAMETRAL_PITCH as DP_CRANK_CUTTER,
    DIAMETRAL_PITCH as DP_CRANK,
)

# The four smallest cone gears are high-zinc yellow metal (ch. 12 p. 21), tinted
# per instance here while the part stays brass.
MUNTZ_YELLOW = _config.palette("muntz_yellow")
TIP_TEETH = {int(c[1:]) for c in _config.materials().get("cone_tip_gear_configs", [])}

from dt_cone_gear_spec import blank_dia_band as cone_gear_blank_dia_band  # noqa: E402
from dt_cone_gear_spec import FACE_WIDTH as CONE_GEAR_FACE_WIDTH  # noqa: E402
from dt_cone_gear_spec import FACE_WIDTH_BAND as CONE_GEAR_FACE_WIDTH_BAND  # noqa: E402
from dt_cone_gear_spec import outside_dia_mm as cone_gear_outside_dia_mm  # noqa: E402
import alignment_mesh_check  # noqa: E402
import dt_mesh_checks  # noqa: E402

# Closed-form checks of the drum meshes (logged by build()); native interference
# checks validate the actual flanks.
CONE_MESH_CHECKS = dt_mesh_checks.cone_checks()
ALIGNMENT_MESH_CHECK = alignment_mesh_check.alignment_check()


def _cone_tip_radius_max(teeth: int) -> float:
    """Upper limit of the printed cone-gear tip radius (#834 long addendum).

    The deepened mesh cuts each gear from an oversize blank, so clearance checks
    use the printed outside diameter at its upper limit.
    """
    return (cone_gear_outside_dia_mm(teeth) + cone_gear_blank_dia_band(teeth)[0]) / 2.0

# Solid stack (owner decision C1 keyed, 2026-11-09, PR #1992): collar -> 64T ->
# T120..T030 keyed, then T024 bonded one STACK_FEELER off T030 at fit-up with
# T018, T012, and T006 (MHA-DT-37) butting it. FACE_WIDTH (6.8887) grows south
# only from the 6.5 reference face (0.19435 south offset), keeping north faces
# fixed. The model draws the tip set TIP_SET_SHIFT and the floating stack
# STACK_POSE_SHIFT north of layout (cone_gear_model_shift).
CONE_FACE = CONE_GEAR_FACE_WIDTH
from dt_crank_drive_gear_spec import (  # noqa: E402
    FACE_WIDTH as GEAR64_FACE,
    CENTRE_SHIFT_NORTH as GEAR64_CENTRE_SHIFT_NORTH,
    LAYOUT_CENTRE_STATION as GEAR64_LAYOUT_CENTRE_STATION,
)
from dt_crank_pinion_spec import FACE_WIDTH as PINION_FACE  # noqa: E402
from dt_crank_pinion_spec import UNIT as PINION_UNIT  # noqa: E402

# Mesh anchor X_PITCH and PEN_EDGE_SLACK (0.55 mm) come from cone_line. The
# oblique crossing dives (DRUM_FACE/2)*tan(i) past mid-face penetration, giving
# 0.00..1.14 mm tip interleave; 0.55 mm clears oblique flank distortion at the
# smallest gears (0.15 mm left <=0.06 mm^3 slivers on the smallest five; 0.35 mm
# still clipped the smallest four).

# Cone shaft: CONE_ORIGIN (station 0) is the pivot end (-28.25 from T120 centre).
# The part is authored from its front stub end, so it is placed at
# SHAFT_FRONT_STATION; the gear family translates GEAR_AXIS_SHIFT along that line.
from dt_cone_gear_shaft_spec import FRONT_STUB as SHAFT_FRONT_STUB  # noqa: E402

SHAFT_FRONT_STATION = -SHAFT_FRONT_STUB
# Integral journal runs through the 42.011 mm inclined post bore and stands
# 1.0 mm proud of its south face.

# POST_STATION (cone_line): 2.8360-in crank boss spans local z -21.3868..+50.6476,
# fixing crank X while the configured bore height sets Y.


# 64T south face stays on MHA-DT-04's collar (1.5 north of the 8.0 layout face,
# #1126) and grows north to bear on T120's south face (user ruling 2026-09-28).
GEAR64_STATION = GEAR64_LAYOUT_CENTRE_STATION
GEAR64_CENTRE_STATION = GEAR64_STATION + GEAR_AXIS_SHIFT + GEAR64_CENTRE_SHIFT_NORTH
_T120_SOUTH_FACE_STATION = (
    SHAFT_T120_STATION + GEAR_AXIS_SHIFT + CONE_FACE_STATION_REFERENCE / 2.0 - CONE_FACE
)
GEAR64_SEAT = cone_station(GEAR64_CENTRE_STATION)
R64 = (64.0 / DP_CRANK) * 25.4 / 2.0
R16 = (16.0 / DP_CRANK_CUTTER) * 25.4 / 2.0

# Straight RH inclined 64T meshes the straight 16T at their shared normal pitch.
ADD16 = 25.4 / DP_CRANK_CUTTER
MESH16_C2C = R64 + R16 + _config.fit("crank_mesh", "c2c_slack_mm")
MESH16_C2C_SLACK = MESH16_C2C - R64 - R16
from dt_crank_drive_gear_spec import OUTSIDE_DIA as _GEAR64_TIP_DIA  # noqa: E402
from dt_crank_drive_gear_spec import OUTSIDE_DIA_TOLERANCE_MM as _GEAR64_TIP_DIA_TOLERANCE  # noqa: E402

# Fixed crank axis on the pivot post (user ruling 2026-09-28).
import crank_mesh_stack as crank_mesh  # noqa: E402

_DX16 = (GEAR64_SEAT[0] - X_CRANK) * COS_I  # horizontal leg toward crank
_DY16 = Y_CRANK - Y_DRIVE  # vertical leg in both gear planes
CRANK_ACTUAL_C2C = math.hypot(_DX16, _DY16)
CRANK_MESH_CHECK = crank_mesh.standard_check()
from cone_stack_end_play import CONE_FLOAT_NORTH  # noqa: E402
# Line-of-centres azimuths in each gear's plane (CCW from in-plane horizontal
# toward the mating axis; both horizontal legs read positive).
ALPHA64 = math.degrees(math.atan2(_DY16, _DX16))
ALPHA16 = math.degrees(math.atan2(_DY16, GEAR64_SEAT[0] - X_CRANK))
_GEAR64_CONTACT_Z = GEAR64_SEAT[2] + R64 * math.cos(math.radians(ALPHA64)) * SIN_I
from dt_crank_pinion_spec import SEAT_FEELER_MM as PINION_SEAT_FEELER  # noqa: E402
from dt_cone_pivot_post_spec import CRANK_BOSS_START_Z as POST_CRANK_BOSS_START_Z  # noqa: E402

CRANK_FACE_Z = -183.0
_PPOST = cone_station(POST_STATION)
_POST_BOSS_NORTH = _PPOST[2] - POST_CRANK_BOSS_START_Z
PINION_TOOTH_Z = _POST_BOSS_NORTH + PINION_SEAT_FEELER + PINION_FACE / 2.0
# Tooth-in-gap phase seed at the pitch point (dt_crank_pinion_spec.pitch_point_azimuths).
# Using line-of-centres ALPHA64/ALPHA16 was 1.68 pinion degrees off and interfered
# (8e991c4ac). The 64T keys with a mid-face tooth at azimuth 0, and
# gear_train.crank_mesh_phase_offset_deg offsets from the nominal seed (checked
# offline against dt_crank_pinion_spec.PIN_CLOCKING_DEG).
from dt_crank_pinion_spec import pitch_point_azimuths, tooth_in_gap_seed_deg  # noqa: E402

PITCH_ALPHA64, PITCH_ALPHA16 = pitch_point_azimuths(
    GEAR64_SEAT[0] - X_CRANK, _DY16, INCLINE_DEG, R64
)
PINION_SEED_DEG = tooth_in_gap_seed_deg(PITCH_ALPHA64, PITCH_ALPHA16) + _config.machine(
    "gear_train", "crank_mesh_phase_offset_deg"
)

# ARBOR_SOUTH_Z / ARBOR_LENGTH (the cylinder arbor) follow from the pedestal
# strap faces and are defined with them below (U34b/U34c).
from dt_crank_hub_geometry import (  # noqa: E402
    AXIAL_PIN_RADIUS_FROM_AXIS,
    HUB_BARREL_DIA,
    HUB_LENGTH,
    RELIEF_DIA_MAX as HUB_RELIEF_DIA_MAX,
    HUB_SHAFT_FLOAT,
    RELIEF_LENGTH as HUB_RELIEF_LENGTH,
    chain_shoulder_axial_air,
)
from dt_crank_arm_spec import (  # noqa: E402
    ANCHOR_SCREW_X,
    ANCHOR_SCREW_Y,
    ARM_C2C,
    ARM_THICKNESS,
    END_RADIUS as ARM_END_RADIUS,
    UNIT as ARM_UNIT,
)
from _fit_deviations import deviations  # noqa: E402
import _chain  # noqa: E402
import pd_transgear_removable_spec as REMOVABLE  # noqa: E402
import _sprocket_seat_geometry as seat_geometry  # noqa: E402
from dt_crankshaft_spec import (  # noqa: E402
    COLLAR_LENGTH,
    COLLAR_LENGTH_MIN,
    COLLAR_REAR,
    DRIVE_PIN_PRESSED_END,
    PIN_HOLE_HEIGHT,
    SEAT_COLLAR_BAND,
    SPIGOT_DIA,
    WHEEL_SEAT_FLOAT,
)
from dt_crank_handle_cup_spec import LENGTH as HANDLE_CUP_LENGTH  # noqa: E402
from dt_crank_handle_spec import HANDLE_LENGTH as HANDLE_BASIC_LENGTH  # noqa: E402
from dt_crank_handle_spec import HANDLE_MAX_DIA  # noqa: E402
from dt_crank_handle_pivot_screw_spec import (  # noqa: E402
    INSTALLED_CONFIG as HANDLE_SCREW_INSTALLED_CONFIG,
    INSTALLED_THREAD_LENGTH as HANDLE_SCREW_INSTALLED_THREAD,
    SEAT_STATION as HANDLE_SCREW_SEAT_STATION,
)

CRANKSHAFT_Z0 = CRANK_FACE_Z
CRANK_ARM_Z0 = CRANK_FACE_Z
CRANK_HUB_Z0 = CRANK_FACE_Z
CRANK_ARM_ORIGIN_Z = CRANK_ARM_Z0 + ARM_THICKNESS
CRANK_HUB_REAR_Z = CRANK_HUB_Z0 + HUB_LENGTH
CRANK_HUB_PIN_ORIGIN = [
    X_CRANK,
    Y_CRANK - AXIAL_PIN_RADIUS_FROM_AXIS,
    CRANK_FACE_Z,
]

# Hub rear face retains the removable sprocket axially once the taper pin is in
# (0.930 mm nominal air at the 1.10-in hub, owner ruling 2026-11-29, #3902:
# the hub grew with the chain plane's .117 rearward move; 0.754 at .99, #290).
CRANK_HUB_SPROCKET_AIR_CONTRACT = 0.930
CRANK_HUB_SPROCKET_AIR = seat_geometry.BAND_FRONT_Z - CRANK_HUB_REAR_Z
CRANK_HUB_SPROCKET_AIR_WORST = CRANK_HUB_SPROCKET_AIR + min(SEAT_COLLAR_BAND)
# Integral collar rear face bears on the post boss south face (owner ruling D1,
# 2026-10-15: no crank-seat washer).
CRANK_COLLAR_Z1 = CRANKSHAFT_Z0 + COLLAR_REAR
# Radial chain-plate clearance against the spigot and hub relief for both the
# CAD link and ANSI #25 plates, including sprocket pin float (WHEEL_SEAT_FLOAT)
# and hub bore float (HUB_SHAFT_FLOAT). Because the sprocket, hub, and spigot
# rotate together, only positive all-limits clearance is required.
CHAIN_RADIAL_AIR_WORST_MIN = 0.01


def chain_radial_air(
    what: str, plate_height: float, feature_dia_max: float, offset: float
) -> float:
    """Minimum radial air from a chain plate of ``plate_height`` to a crank
    feature of max diameter ``feature_dia_max`` with axis offset ``offset``.
    Raises AssertionError below CHAIN_RADIAL_AIR_WORST_MIN."""
    air = (
        REMOVABLE.chain_plate_inner_radius(REMOVABLE.CRANK_TEETH, plate_height)
        - offset
        - feature_dia_max / 2.0
    )
    if air < CHAIN_RADIAL_AIR_WORST_MIN - 1e-9:
        raise AssertionError(
            f"{what} radial air {air:.3f} < {CHAIN_RADIAL_AIR_WORST_MIN}"
        )
    return air


_SPIGOT_DIA_MAX = SPIGOT_DIA + max(seat_geometry.SPIGOT_DIA_BAND)
_RELIEF_OFFSET = WHEEL_SEAT_FLOAT + HUB_SHAFT_FLOAT
CHAIN_SPIGOT_RADIAL_AIR_CAD = chain_radial_air(
    "CAD link / seat spigot", _chain.PLATE_HEIGHT, _SPIGOT_DIA_MAX, WHEEL_SEAT_FLOAT
)  # 0.541
CHAIN_SPIGOT_RADIAL_AIR_ANSI = chain_radial_air(
    "ANSI #25 plate / seat spigot",
    REMOVABLE.ANSI_PLATE_HEIGHT,
    _SPIGOT_DIA_MAX,
    WHEEL_SEAT_FLOAT,
)  # 0.013
CHAIN_RELIEF_RADIAL_AIR_CAD = chain_radial_air(
    "CAD link / hub relief", _chain.PLATE_HEIGHT, HUB_RELIEF_DIA_MAX, _RELIEF_OFFSET
)  # 0.749
CHAIN_RELIEF_RADIAL_AIR_ANSI = chain_radial_air(
    "ANSI #25 plate / hub relief",
    REMOVABLE.ANSI_PLATE_HEIGHT,
    HUB_RELIEF_DIA_MAX,
    _RELIEF_OFFSET,
)  # 0.228
_CHAIN_REACH_REAR_WORST = seat_geometry.CHAIN_REACH_REAR_WORST
# Axial air with the chain floated forward against the hub relief shoulder
# (both seated and forward-floated wheel poses, measured from the hub front face).
_STACK_A = chain_shoulder_axial_air(
    relief_length=HUB_RELIEF_LENGTH,
    seat_face=seat_geometry.SEAT_FACE_Z - CRANK_HUB_Z0,
    seat_face_band=SEAT_COLLAR_BAND,
)
CHAIN_BARREL_AXIAL_AIR_FLOATED = _STACK_A["floated"]  # 0.5775
# Axial air from the chain floated rearward on the thinnest wheel to the post
# boss's south face, on which the collar's rear face bears.  Owner ruling
# 2026-11-29 (#3902): the chain plane's .117 rearward move took it from the
# .272 collar to the .155 one.
CHAIN_SPIGOT_AXIAL_AIR = COLLAR_LENGTH - seat_geometry.chain_reach_rear(
    seat_geometry.PLATE
)  # 0.4505 nominal
CHAIN_SPIGOT_AXIAL_AIR_WORST = COLLAR_LENGTH_MIN - _CHAIN_REACH_REAR_WORST  # 0.096
if CHAIN_SPIGOT_AXIAL_AIR_WORST <= 0.0:
    raise AssertionError(
        "the bought chain on the crank wheel reaches the post boss's south face: "
        f"air {CHAIN_SPIGOT_AXIAL_AIR_WORST:.3f}"
    )
# Two MHA-SH-VN-60 drive pins pressed through the collar to DrivePinPressedEnd,
# lead ends forward (the knob collar carries the other pair).
CRANK_DRIVE_PIN_Z0 = CRANKSHAFT_Z0 + DRIVE_PIN_PRESSED_END  # pressed end face
from dt_cylinder_end_disc_spec import (  # noqa: E402
    OUTSIDE_DIA_PLACES as END_DISC_OD_PLACES,
    UNIT as END_DISC_UNIT,
    WASHER_OD as END_DISC_DIA,
)

# Solid cylinder-bank stack: brass MHA-DT-26 disc seats on the south strap,
# closing gear 0's cam slot; north MHA-DT-VN-68 spring preloads the bank south
# between gear 19 and the adjustable strap (user ruling 2026-10-20).
import cylinder_bank_layout as _bank  # noqa: E402

END_DISC_SOUTH_Z0 = _bank.SOUTH_DISC_Z[0]
BANK_SPRING_Z0 = _bank.BANK_SPRING_Z[0]

# Arbor pedestals (U34c, ch. 12 img09): one casting used twice (south as built,
# north rotated 180 deg about Y so its strap faces south), anchored on strap
# inner faces (#743) with one MHA-DT-VN-62 hold-down each.
from dt_arbor_pedestal_spec import (  # noqa: E402
    FOOT_NEAR_Z as ARBOR_PED_FOOT_NEAR_Z,
    STRAP_INNER_Z as ARBOR_PED_STRAP_INNER_Z,
)

ARBOR_PEDESTAL_Z = -_bank.FRONT_PEDESTAL_ORIGIN_Z
ARBOR_PEDESTAL_NORTH_Z = _bank.BACK_PEDESTAL_ORIGIN_Z
# Plan Z span of each pedestal foot (strap inner face to ledge end).
ARBOR_PED_SOUTH_Z_BAND = (
    -ARBOR_PEDESTAL_Z + ARBOR_PED_FOOT_NEAR_Z,
    -ARBOR_PEDESTAL_Z + ARBOR_PED_STRAP_INNER_Z,
)
ARBOR_PED_NORTH_Z_BAND = (
    ARBOR_PEDESTAL_NORTH_Z - ARBOR_PED_STRAP_INNER_Z,
    ARBOR_PEDESTAL_NORTH_Z - ARBOR_PED_FOOT_NEAR_Z,
)

# Cylinder arbor (MHA-DT-13, #743): fills both strap bores with integral domes
# proud of each outer face; part origin is the south cylinder end.
from dt_cylinder_gear_shaft_spec import SHAFT_DIA as ARBOR_DIA  # noqa: E402

ARBOR_LENGTH = _bank.ARBOR_LENGTH  # cylinder span excluding domes
ARBOR_SOUTH_Z = _bank.ARBOR_SOUTH_Z
# Apex set screws (MHA-SH-VN-54), one per crown at strap mid-depth, cup point
# down on the arbor top.

SET_SCREW_SOUTH_Z = _bank.FRONT_SET_SCREW_Z
SET_SCREW_NORTH_Z = _bank.BACK_SET_SCREW_Z
SET_SCREW_TIP_Y = Y_DRIVE + ARBOR_DIA / 2.0

# Rocker-arm-support foot footprint (checked in 2D plan; north pedestal shares
# its Z band but sits ~89.5 mm away in X, study rev 3 section 6).
from fr_rocker_arm_support_section_spec import WIDE as _SUPPORT_FOOT_HALF_X  # noqa: E402
from fr_rocker_arm_support_spec import (  # noqa: E402
    SUPPORT_HALF_MACHINE_Z as _SUPPORT_FOOT_HALF_Z,
    SUPPORT_WORLD_X as _SUPPORT_X,
    SUPPORT_WORLD_Z as _SUPPORT_Z,
)

# Crankshaft seat datums (used for flip-free coincident mates in _seat_on_crank).
from _external_thread_limits import shank_float_max_mm  # noqa: E402
from _hole_spec import THREAD_MAJOR_MM, blind_cut_dia_mm  # noqa: E402
from build_dt_crankshaft import (  # noqa: E402
    SHAFT_LENGTH as CS_SHAFT_LENGTH,
)
from dt_crankshaft_spec import (  # noqa: E402
    SHAFT_END_PROUD_NOMINAL as CS_SHAFT_END_PROUD_NOMINAL,
    SHAFT_END_PROUD_RANGE as CS_SHAFT_END_PROUD_RANGE,
)

# Crank taper pin and keeper ring (ch. 11 p. 14): pin runs along machine X
# through MHA-DT-31's rear barrel and the crankshaft at station 12, behind the arm.
from dt_crank_pin_spec import (  # noqa: E402
    RING_HOLE_X as PIN_RING_HOLE_X,
)
from dt_crank_pin_ring_spec import (  # noqa: E402
    PIN_PROUD,
)
from dt_vn_keeper_chain_screw_spec import (  # noqa: E402
    SHANK_LEN as ANCHOR_SCREW_SHANK_LEN,
)
import dt_vn_keeper_chain_spec  # noqa: E402

CRANK_PIN_Z = CRANK_FACE_Z + PIN_HOLE_HEIGHT  # -169.4: behind the 8 mm arm
CRANK_PIN_X0 = X_CRANK - HUB_BARREL_DIA / 2.0 - PIN_PROUD
# Keeper ring in machine XZ, straight local-Z leg in the pin cross-hole, hanging
# outboard toward -X clear of the arm (owner ruling 2026-10-15 A1).
CRANK_RING_Y = Y_CRANK
CRANK_RING_ROWS = [[-1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, 1.0]]
# Keeper-chain anchor (ch. 11 p. 14; owner ruling 2026-11-08, #2144 item 9.2):
# arm front face is CRANK_ARM_Z0; arm local (x, y) maps to machine
# (X_CRANK - y, Y_CRANK - x). End link lies flat on the arm face under the
# MHA-DT-VN-70 binding head, shank pointing +Z into the through #2-56 tap.
ANCHOR_SCREW_XY = (X_CRANK - ANCHOR_SCREW_Y, Y_CRANK - ANCHOR_SCREW_X)
ANCHOR_HEAD_Z = (
    CRANK_ARM_Z0 - dt_vn_keeper_chain_spec.WIRE_DIA - dt_vn_keeper_chain_spec.ANCHOR_AIR
)
ANCHOR_EYE_Z = (
    CRANK_ARM_Z0
    - dt_vn_keeper_chain_spec.WIRE_DIA / 2.0
    - dt_vn_keeper_chain_spec.ANCHOR_AIR
)
# Crank frame origin (crank axis on arm outboard face) for MHA-DT-VN-65.
CRANK_FRAME_ORIGIN = (X_CRANK, Y_CRANK, CRANK_ARM_Z0)
ANCHOR_THREAD_ENGAGEMENT = ANCHOR_HEAD_Z + ANCHOR_SCREW_SHANK_LEN - CRANK_ARM_Z0
# #2-56 is tapped THRU the arm (drawing-guidelines.md rule 17, W7); tip must
# stay short of the inboard face.
ANCHOR_TIP_RESERVE = ARM_THICKNESS - ANCHOR_THREAD_ENGAGEMENT

# Pinion retention pin (ch. 12 p. 19): 1/8 in straight pin match-drilled through
# the pinion hub boss and crankshaft, flush on both sides.
from dt_crank_pinion_spec import (  # noqa: E402
    OVERALL_LENGTH as PINION_OVERALL_LENGTH,
    PIN_LENGTH as PINION_PIN_LENGTH,
    FACE_WIDTH_PLACES as PINION_FACE_WIDTH_PLACES,
    FACE_WIDTH_LIMITS as PINION_FACE_LIMITS,
    OVERALL_LENGTH_PLACES as PINION_OVERALL_LENGTH_PLACES,
    PIN_STATION as PINION_PIN_STATION,
    SEAT_GAP_MAX_MM as PINION_SEAT_GAP_MAX,
)

PINION_Z0 = PINION_TOOTH_Z - PINION_FACE / 2.0  # pinion origin: toothed south face
PINION_PIN_Z = PINION_Z0 + PINION_PIN_STATION
# Pin axis follows seated pinion local X: (cos s, -sin s, 0) under rot_z(-seed).
PINION_PIN_U = (
    math.cos(math.radians(PINION_SEED_DEG)),
    -math.sin(math.radians(PINION_SEED_DEG)),
    0.0,
)
PINION_PIN_ORIGIN = [
    X_CRANK - PINION_PIN_LENGTH / 2.0 * PINION_PIN_U[0],
    Y_CRANK - PINION_PIN_LENGTH / 2.0 * PINION_PIN_U[1],
    PINION_PIN_Z,
]
_SHAFT_NORTH_END = CRANKSHAFT_Z0 + CS_SHAFT_LENGTH

# Cone swing platform (ch. 12 p. 18): carries both the green pivot post and the
# black tip block, pivoting vertically at PIVOT_STATION north of the shaft tip.
# Tip block station is fixed by its hold-down hole (user ruling 2026-09-29);
# T006 (MHA-DT-37) bushing bears on the end screw for shaft end play.

# --- platform <-> riders fit ---------------------------------------------------
# Imported from part specs and checked by test_dt_drive_train_assembly_stack.
from dt_cone_swing_platform_crank_axis import (  # noqa: E402
    CRANK_SEAT_ANCHOR as PLAT_SEAT_ANCHOR,
)
from dt_cone_swing_platform_geometry import (  # noqa: E402
    WEST_HALF_N as PLAT_WEST_N,  # west line north endpoint (west-edge sweep only;
    # aliasing into east math shifted the stop point, 2026-07-05)
    NORTH_OVERHANG as PLAT_OVERHANG,
    PLATE_OUTLINE as PLAT_OUTLINE,
    PLATE_LEN as PLAT_LEN,
    PLATE_T as PLAT_T,
    WEST_HALF_S as PLAT_WEST_S,
)
from dt_cone_swing_platform_checks import manufactured_p1_stop_enclosure  # noqa: E402
from dt_cone_swing_platform_spec import (  # noqa: E402
    HOLDDOWN_CBORE_DEPTH as PLAT_HOLDDOWN_CBORE_DEPTH,
    HOLDDOWN_CLEARANCE_DIA as PLAT_HOLDDOWN_CLEARANCE_DIA,
    HOLDDOWN_LATERAL_TOL_MM as PLAT_HOLDDOWN_LATERAL_TOL_MM,
    HOLDDOWN_LOCAL_X as PLAT_HOLDDOWN_LOCAL_X,
    HOLDDOWN_STATION_TOL_MM as PLAT_HOLDDOWN_STATION_TOL_MM,
    POST_MOUNT_SPEC,
    POST_MOUNT_STATION_TOL_MM as PLAT_POST_MOUNT_STATION_TOL_MM,
    POST_MOUNT_THREAD_DIA,
    TIP_DOWEL_LOCAL_X as PLAT_TIP_DOWEL_LOCAL_X,
    UNIT as PLAT_UNIT,
)
from dt_cone_swing_platform_pivot_spec import (  # noqa: E402
    PIVOT_HOLE_BAND as PLAT_PIVOT_HOLE_BAND,
    PIVOT_HOLE_DIA as PLAT_PIVOT_HOLE_DIA,
)
from dt_vn_post_mount_screw_spec import (  # noqa: E402
    CUT_LENGTH_MM as POST_SCREW_LEN,
    THREAD as POST_SCREW_THREAD,
)
from dt_vn_cone_lock_knob_spec import (  # noqa: E402
    STUD_LEN as KNOB_STUD_LEN,
    THREAD as KNOB_THREAD,
    require_seat_fit as require_lock_seat_fit,
)
from dt_vn_cone_pivot_screw_spec import (  # noqa: E402
    FULL_THREAD_START as PSCREW_FULL_THREAD_START,
    MIN_USEFUL_ENGAGEMENT_MM as PSCREW_MIN_USEFUL_ENGAGEMENT,
    HEAD_DIA as PSCREW_HEAD_DIA,
    SHOULDER_DIA as PSCREW_SHOULDER_DIA,
    SHOULDER_DIA_BAND as PSCREW_SHOULDER_DIA_BAND,
    SHOULDER_LEN as PSCREW_SHOULDER_LEN,
    THREAD as PSCREW_THREAD,
    THREAD_SOLID_DIA as PSCREW_THREAD_DIA,
    THREAD_TAIL_LEN as PSCREW_THREAD_TAIL_LEN,
    TIP_CHAMFER as PSCREW_TIP_INCOMPLETE,
)
from dt_swing_stop_screw_spec import (  # noqa: E402
    FULL_THREAD_START_MAX_MM as FSCREW_FULL_THREAD_START_MAX,
    LENGTH_SHORT_ALLOWANCE_MM as FSCREW_LENGTH_SHORT_ALLOWANCE,
    PROUD_LEN as STOP_PROUD_LEN,
    THREAD as STOP_THREAD,
    TIP_CHAMFER as FSCREW_TIP_INCOMPLETE,
)
from build_fr_harmonic_base import (  # noqa: E402
    BLOCK_SEAT_SPEC as BASE_BLOCK_SEAT_SPEC,
    BLOCK_SCREW_XZ as BASE_BLOCK_XZ,
    FOOT_SEAT_SPEC as BASE_FOOT_SEAT_SPEC,
    FOOT_SCREW_XZ as BASE_FOOT_XZ,
    LOCK_KNOB_XZ as BASE_LOCK_XZ,
    LOCK_SEAT_SPEC as BASE_LOCK_SEAT_SPEC,
    PEDESTAL_SCREW_XZ as BASE_PEDESTAL_XZ,
    PEDESTAL_SEAT_SPEC as BASE_PEDESTAL_SEAT_SPEC,
    PEDESTAL_TRANSFER_XZ as BASE_PEDESTAL_TRANSFER_XZ,
    PIVOT_SEAT_SPEC as BASE_PIVOT_SEAT_SPEC,
    PIVOT_SCREW_XZ as BASE_PIVOT_XZ,
    STOP_SEAT_SPEC as BASE_STOP_SEAT_SPEC,
    STOP_SCREW_XZ as BASE_STOP_XZ,
    SWING_HARDWARE_GEOMETRY as BASE_SWING_HARDWARE,
)
from fr_harmonic_base_fasteners import (  # noqa: E402
    PEDESTAL_INSERTION_MAX_MM,
    PEDESTAL_INSERTION_MIN_MM,
    require_stop_seat_fit,
    require_through_seat_fit,
    through_seat_material,
)
from build_fr_harmonic_base import (  # noqa: E402
    HOLE_XZ as BASE_HOLE_XZ,
    NAMEPLATE_SCREW_XZ as BASE_NAMEPLATE_XZ,
    SERIAL_HEIGHT_MM as BASE_SERIAL_HEIGHT,
    SERIAL_XZ as BASE_SERIAL_XZ,
)
from frame_column_stations import COLUMN_SOCKET_DIAMETER  # noqa: E402
from fr_nameplate_spec import (  # noqa: E402
    PLATE_HEIGHT as NAMEPLATE_HEIGHT,
    PLATE_WIDTH as NAMEPLATE_WIDTH,
    mount_point as nameplate_mount_point,
)
from fr_harmonic_base_spec import (  # noqa: E402
    COLUMN_SOCKET_XZ as BASE_COLUMN_SOCKET_XZ,
    TOP_LENGTH as BASE_TOP_LENGTH,
    TOP_WIDTH as BASE_TOP_WIDTH,
)
from build_dt_arbor_pedestal import (  # noqa: E402
    FOOT_HEIGHT as ARBOR_PED_FLANGE_T,
    FOOT_WIDTH as ARBOR_PED_WIDTH,
    SCREW_Z as ARBOR_PED_SCREW_Z,
)
from dt_arbor_pedestal_spec import SCREW_HOLE_SPEC as ARBOR_PED_HOLE_SPEC  # noqa: E402

# --- ch. 25 pinion swing rig part constants ---
from dt_pinion_arbor_geometry import (  # noqa: E402
    CROSS_HOLE_STATION_BAND as ARBOR_CROSS_HOLE_STATION_BAND,
    DRUM_STATION_BAND as ARBOR_DRUM_STATION_BAND,
    DRUM_STATION as ARBOR_DRUM_STATION,
    drum_total_air as ARBOR_DRUM_TOTAL_AIR,
    LAND_MARGINS_AT_STOPS as ARBOR_LAND_MARGINS_AT_STOPS,
    MIN_END_PLAY as ARBOR_MIN_END_PLAY,
    MIN_LAND_OVER_STRAP as ARBOR_MIN_LAND_OVER_STRAP,
    HEAD_CAP_SAG as ARBOR_HEAD_CAP_SAG,
    HEAD_CAP_SAG_PLACES as ARBOR_HEAD_CAP_SAG_PLACES,
    HEAD_CENTER_Z as ARBOR_HEAD_CENTER_Z,
    HEAD_DIA as ARBOR_HEAD_DIA,
    HEAD_FRONT_Z as ARBOR_HEAD_FRONT_Z,
    HEAD_LEN as ARBOR_HEAD_LEN,
    HEAD_LEN_PLACES as ARBOR_HEAD_LEN_PLACES,
    HEAD_REAR_Z as ARBOR_HEAD_REAR_Z,
    NECK_END_Z as ARBOR_NECK_END_Z,
    NECK_LEN as ARBOR_NECK_LEN,
    NECK_LEN_PLACES as ARBOR_NECK_LEN_PLACES,
    PIN_Z as ARBOR_PIN_Z,
    SHAFT_DIA as ARBOR_DIA,
    UNIT as ARBOR_UNIT,
)
from dt_pinion_arbor_collar_geometry import (  # noqa: E402
    COLLAR_LEN as ARBOR_COLLAR_LEN,
    COLLAR_OD as ARBOR_COLLAR_OD,
    PIN_HOLE_Z as ARBOR_COLLAR_PIN_Z,
)
from dt_pinion_bracket_geometry import (  # noqa: E402
    C2C as STRAP_C2C,
    CROSS_HOLE_CZ as STRAP_CROSS_HOLE_CZ,
    PIN_SEAT as FPIN_SEAT,
    PIVOT_BORE as STRAP_PIVOT_BORE,
    R_END as STRAP_R_END,
    THICKNESS as STRAP_T,
    THICKNESS_PLACES as STRAP_T_PLACES,
    UNIT as STRAP_UNIT,
)
from dt_pinion_pivot_block_geometry import (  # noqa: E402
    BLOCK_DEPTH,
    BLOCK_EAST,
    BLOCK_HEIGHT,
    BLOCK_HEIGHT_BAND,
    BLOCK_WIDTH,
    BORE_UP as BLOCK_BORE_UP,
    SCREW_HALF_SPACING as BLOCK_SCREW_HALF,
)
from dt_pinion_pivot_block_geometry import SCREW_HOLE_SPEC as BLOCK_SCREW_HOLE_SPEC  # noqa: E402
import pinion_rig_layout as RIG  # noqa: E402
from dt_pinion_cam_geometry import (  # noqa: E402
    CAM_OD,
    ECC as CAM_ECC,
    SET_SCREW_Z as CAM_SET_SCREW_Z,
)
from dt_pinion_cam_pin_geometry import (  # noqa: E402
    PIN_DIA as FPIN_DIA,
    PIN_LEN as FPIN_LEN,
)
from dt_pinion_lever_geometry import (  # noqa: E402
    CAP_SAG as LEVER_CAP_SAG,
    HUB_LEN as LEVER_HUB_LEN,
    ROD_DIA as LEVER_ROD_DIA,
    ROD_PIN_HOLE_FROM_END as LEVER_PIN_FROM_ROD_END,
    ROD_LEN as LEVER_ROD_LEN,
    WALL_T as LEVER_WALL_T,
)
from dt_pinion_lever_pin_geometry import (  # noqa: E402
    INSTALLED_CONFIG as LEVER_PIN_INSTALLED_CONFIG,
)
from dt_pinion_handle_geometry import (  # noqa: E402
    ROD_DIA as HANDLE_ROD_DIA,
    ROD_DIA_BAND as HANDLE_ROD_DIA_BAND,
)
from dt_pinion_spring_geometry import (  # noqa: E402
    BEND_EXIT as SPR_BEND_EXIT_L,
    BLADE_ARM as SPR_BLADE_ARM,
    CREST as SPR_CREST_L,
    FLAT_TIP as SPR_FLAT_TIP_L,
    FOOT_END as SPR_FOOT_END_L,
    FOOT_TAN as SPR_FOOT_TAN_L,
    FORMED_BAND_MM as SPR_FORMED_BAND,
    FORMED_CORNERS as SPR_FORMED_CORNERS,
    HOLE_SPEC as SPR_HOLE_SPEC,
    HOLE_X as SPR_HOLE_X_L,
    KINK_C as SPR_KINK_C_L,
    KINK_DEG as SPR_KINK_DEG,
    KINK_START as SPR_KINK_START_L,
    PARKED_AIR as SPR_PARKED_AIR,
    PIVOT_LX as SPR_PIVOT_LX,
    PRESET as SPR_PRESET,
    R_KINK as SPR_R_KINK,
    UNIT as SPR_UNIT,
    YIELD_MPA as SPR_YIELD_MPA,
    contact_force as spr_contact_force,
    formed_contact as spr_formed_contact,
    root_stress as spr_root_stress,
)
from dt_pinion_spring_section import (  # noqa: E402
    THICK as SPRING_T,
    THICK_BAND as SPRING_T_BAND,
    UNIT as SPRING_UNIT,
    WIDTH as SPRING_W,
    WIDTH_PLACES as SPRING_W_PLACES,
)
from dt_vn_slotted_screw_spec import (  # noqa: E402
    FULL_THREAD_START as BSCREW_FULL_THREAD_START,
    SHANK_LEN as BSCREW_SHANK_LEN,
    THREAD as BSCREW_THREAD,
    TIP_CHAMFER as BSCREW_TIP_INCOMPLETE,
)

from sh_vn_fillister_screw_90280a108_spec import (  # noqa: E402
    SHANK_LEN as FSCREW_SHANK_LEN,
    THREAD as FSCREW_THREAD,
)
from dt_vn_pedestal_hold_down_screw_spec import (  # noqa: E402
    FULL_THREAD_START as HDSCREW_FULL_THREAD_START,
    SHANK_LEN as HDSCREW_SHANK_LEN,
    THREAD as HDSCREW_THREAD,
    TIP_CHAMFER as HDSCREW_TIP_INCOMPLETE,
)
from dt_cone_post_envelope import BLOCK_DIA as POST_BLOCK_DIA  # noqa: E402
from build_dt_cone_pivot_post import (  # noqa: E402
    ATTACHMENT_CBORE_DEPTH as POST_CBORE_DEPTH,
    ATTACHMENT_X as POST_ATTACHMENT_X,
    BLOCK_HEIGHT as POST_BLOCK_HEIGHT,
    CONE_BOSS_LENGTH as POST_CONE_BOSS_LENGTH,
    CRANK_BOSS_LENGTH as POST_CRANK_BOSS_LENGTH,
)
from dt_cone_pivot_post_spec import (  # noqa: E402
    ATTACHMENT_THRU_DIA as POST_ATTACHMENT_THRU_DIA,
    CONE_BOSS_NORTH_STATION_DEVIATIONS_MM as POST_CONE_BOSS_NORTH_DEVIATIONS,
    CRANK_BOSS_DIA as POST_CRANK_BOSS_DIA,
    DRAWING_PRECISION_BY_NAME as POST_DRAWING_PRECISION,
    UNIT as POST_UNIT,
)
import crank_boss_rim  # noqa: E402
import gear64_post_measure  # noqa: E402
from dt_cone_tip_block_spec import (  # noqa: E402
    ADJUSTER_BORE_SPEC as TIP_ADJ_BORE_SPEC,
    AXIS_HEIGHT_MATCH_RESIDUAL_MM as TIP_AXIS_HEIGHT_MATCH_RESIDUAL_MM,
    END_SCREW_EMBED as TIP_END_SCREW_EMBED,
    END_SCREW_REACH_MAX_EMBED_MM as TIP_END_SCREW_REACH_MAX_EMBED_MM,
    END_SCREW_MODEL_END_PLAY_MM,
    end_screw_full_thread_mm,
    END_SCREW_THREAD_FLOAT_MM as TIP_END_SCREW_THREAD_FLOAT_MM,
    BLOCK_WIDTH_LIMITS as TIP_BLOCK_WIDTH_LIMITS,
    BLOCK_X as TIP_BLOCK_X,
    BLOCK_Z as TIP_BLOCK_Z,
    DOWEL_FROM_TAP as TIP_DOWEL_FROM_TAP,
    DOWEL_HOLE_DEPTH as TIP_DOWEL_HOLE_DEPTH,
    FOOT_BORE_SPEC as TIP_FOOT_BORE_SPEC,
    FOOT_TAP_X_TOL_MM as TIP_FOOT_TAP_X_TOL_MM,
    FOOT_TAP_Z_TOL_MM as TIP_FOOT_TAP_Z_TOL_MM,
    FOOT_TAP_OFFSET_X as TIP_FOOT_TAP_OFFSET_X,
    FOOT_TAP_X as TIP_FOOT_TAP_X,
    PASSAGE_CENTER_PLACES as TIP_PASSAGE_CENTER_PLACES,
    PINCH_BORE_SPEC as TIP_PINCH_BORE_SPEC,
    PINCH_CLEARANCE_SPEC as TIP_PINCH_CLEARANCE_SPEC,
    PINCH_HEIGHT as TIP_PINCH_Y,
    printed_band_mm as tip_printed_band_mm,
)
from dt_vn_cone_tip_block_screw_spec import (  # noqa: E402
    SHANK_DIA_MIN as HOLDDOWN_SHANK_DIA_MIN,
    THREAD as HOLDDOWN_THREAD,
)
from dt_cone_tip_end_screw_spec import (  # noqa: E402
    END_HOLE_POSITION_MM as TIP_END_HOLE_POSITION_MM,
)
from _mcmaster_91794a112 import (  # noqa: E402
    THREAD as PINCH_THREAD,
)
from _mcmaster_91794a559 import (  # noqa: E402
    SHANK_LEN as END_SCREW_SHANK_LEN,
    THREAD as END_SCREW_THREAD,
)
from dt_cone_gear_shaft_spec import (  # noqa: E402
    DRAWING_PRECISION_BY_NAME as SHAFT_DRAWING_PRECISION,
    COLLAR_END_STATION as SHAFT_COLLAR_END,
    JOURNAL_DIAMETRAL_CLEARANCE_MM as SHAFT_JOURNAL_CLEARANCE,
    JOURNAL_SUPPORT_SPAN_MIN_MM as SHAFT_JOURNAL_SUPPORT_SPAN,
    UNIT as SHAFT_UNIT,
    printed_band as shaft_printed_band,
)
import cone_tip_cluster as tip_cluster  # noqa: E402
import dt_cone_gear_stack  # noqa: E402
from cone_stack_end_play import SHAFT_END_PLAY  # noqa: E402


def _require_tapped_thread(
    label: str, screw_thread: str, hole_spec, *, kind: str = "tapped"
) -> None:
    """Require the specified native tap tooling for the exact screw thread."""
    if hole_spec.kind != kind or hole_spec.size != screw_thread:
        raise AssertionError(
            f"{label}: screw {screw_thread} does not match "
            f"{hole_spec.kind} hole {hole_spec.size}"
        )
    if hole_spec.thread_class not in (None, "2B"):
        raise AssertionError(f"{label}: mating thread class is not UNC-2B")


def _require_clearance_size(label: str, screw_thread: str, hole_spec) -> None:
    """Require a native clearance hole for the thread's nominal screw size."""
    nominal_size = screw_thread.split("-", 1)[0]
    if hole_spec.kind != "clearance" or hole_spec.size != nominal_size:
        raise AssertionError(
            f"{label}: {screw_thread} screw does not match "
            f"{hole_spec.kind} hole {hole_spec.size}"
        )


# Pressed to the blind ream floor in the foot; lower end slips into the plate ream.
from dt_vn_locating_pin_spec import LENGTH as TIP_DOWEL_LENGTH  # noqa: E402

TIP_DOWEL_BOTTOM_Y = Y_BASE_TOP + PLAT_T + TIP_DOWEL_HOLE_DEPTH - TIP_DOWEL_LENGTH
_require_tapped_thread("cone-tip hold-down", HOLDDOWN_THREAD, TIP_FOOT_BORE_SPEC)
# Post mount (I22): MHA-DT-VN-61 seats on the MHA-DT-05 counterbore floor and
# threads into MHA-DT-20 (>= 0.84D engagement, never proud of plate underside;
# owner rulings 2026-11-01 and 2026-11-24 S2, MHA-DT-VN-61 RV-01).
_require_tapped_thread("cone-post mount", POST_SCREW_THREAD, POST_MOUNT_SPEC)
POST_SCREW_SEAT = POST_BLOCK_HEIGHT - POST_CBORE_DEPTH  # above PlateTop
POST_SCREW_INTO_PLATE = POST_SCREW_LEN - POST_SCREW_SEAT


def _plat_side_half_widths(s: float) -> dict[str, float]:
    """Platform half-widths at cone station ``s`` on local +X (west) and -X
    (east), following PLAT_OUTLINE including the south-east chamfer (#2600,
    #2611). Returns negative values if ``s`` is off the plate."""
    z_local = s - PIVOT_STATION  # platform local z (+ along increasing station)
    crossings = [
        ax + (bx - ax) * (z_local - az) / (bz - az)
        for (_a, ax, az), (_b, bx, bz) in zip(
            PLAT_OUTLINE, PLAT_OUTLINE[1:] + PLAT_OUTLINE[:1], strict=True
        )
        if az != bz and min(az, bz) - 1e-9 <= z_local <= max(az, bz) + 1e-9
    ]
    if not crossings:
        return {"+X": -1.0, "-X": -1.0}
    return {"+X": max(crossings), "-X": -min(crossings)}


def _plat_half_width(s: float) -> float:
    """Narrower of the platform's east and west half-widths at cone station
    ``s`` (negative if off the plate)."""
    return min(_plat_side_half_widths(s).values())


def _plat_round_foot_containment_mm(station: float, radius: float) -> float:
    """Minimum plate margin outside a round foot of ``radius`` centred at
    local x = 0 and cone station ``station``, measured to PLAT_OUTLINE edges."""
    centre = (0.0, station - PIVOT_STATION)
    vertices = [(x, z) for _label, x, z in PLAT_OUTLINE]
    inside = (
        sum(x for x, _z in vertices) / len(vertices),
        sum(z for _x, z in vertices) / len(vertices),
    )

    def _signed(point: tuple[float, float], a, b) -> float:
        (px, pz), (ax, az), (bx, bz) = point, a, b
        return ((bx - ax) * (pz - az) - (bz - az) * (px - ax)) / math.hypot(
            bx - ax, bz - az
        )

    return (
        min(
            _signed(centre, a, b) * math.copysign(1.0, _signed(inside, a, b))
            for a, b in zip(vertices, vertices[1:] + vertices[:1], strict=True)
        )
        - radius
    )


# Both riders stay at least PLATFORM_CONTAINMENT_FLOOR_MM inside the plate edge.
PLATFORM_CONTAINMENT_FLOOR_MM = 0.25
# Pivot post round foot envelope against all outline edges including the SE
# chamfer (#2611, #2756).
POST_PLATFORM_CONTAINMENT_MM = _plat_round_foot_containment_mm(
    POST_STATION, POST_BLOCK_DIA / 2.0
)
# Rectangular rider footprints: label -> (south station, north station, half-width).
PLATFORM_RIDER_SPANS: dict[str, tuple[float, float, float]] = {
    "tip block": (
        TIP_BLOCK_STATION - TIP_BLOCK_Z / 2.0,
        TIP_BLOCK_STATION + TIP_BLOCK_Z / 2.0,
        TIP_BLOCK_X / 2.0,
    ),
}


# Print-worst tip-block containment (2026-09-25): PassageCenter and FootTapX
# dimension from -X while width tolerance lands on +X, so each side is checked
# against its own plate edge with PLATFORM_CONTAINMENT_FLOOR_MM + TIP_PRINT_WORST_MARGIN_MM.
TIP_PRINT_WORST_MARGIN_MM = 0.25


def tip_block_print_worst_containment_mm(half_widths: dict[str, float]) -> float:
    """Minimum plate margin outside the tip block side faces at worst-case
    printed widths; raises below PLATFORM_CONTAINMENT_FLOOR_MM + TIP_PRINT_WORST_MARGIN_MM."""
    margins = [
        _plat_side_half_widths(end)[face] - half_widths[face]
        for end in (
            TIP_BLOCK_STATION - TIP_BLOCK_Z / 2.0,
            TIP_BLOCK_STATION + TIP_BLOCK_Z / 2.0,
        )
        for face in ("+X", "-X")
    ]
    margin = min(margins)
    if margin < PLATFORM_CONTAINMENT_FLOOR_MM + TIP_PRINT_WORST_MARGIN_MM - 1e-9:
        raise AssertionError(
            f"tip block can overhang the swing platform at its printed limits: "
            f"{margin:.3f} left (< {PLATFORM_CONTAINMENT_FLOOR_MM} + "
            f"{TIP_PRINT_WORST_MARGIN_MM})"
        )
    return margin


# --- tip-block hold-down location stack (user ruling 2026-09-29) ------------
# MHA-DT-VN-60 locates the block directly in the platform clearance hole
# (HoldDownZ .XXX, HoldDownX .XX) with no fit-up sliding.  Its float takes the
# thinnest screw, the class 3A minimum major (owner ruling 2026-11-29 (Pedro):
# floats take the thread class's minimum, not the nominal).
_DRILLED_HOLE_PLUS_MM = drilled_oversize_mm(unit=PLAT_UNIT)
HOLDDOWN_SCREW_FLOAT_MM = (
    PLAT_HOLDDOWN_CLEARANCE_DIA + _DRILLED_HOLE_PLUS_MM - HOLDDOWN_SHANK_DIA_MIN
) / 2.0
TIP_NORTH_FACE_BAND_MM = (
    PLAT_HOLDDOWN_STATION_TOL_MM + HOLDDOWN_SCREW_FLOAT_MM + TIP_FOOT_TAP_Z_TOL_MM
)
TIP_TAP_LATERAL_BAND_MM = (
    PLAT_HOLDDOWN_LATERAL_TOL_MM + HOLDDOWN_SCREW_FLOAT_MM + TIP_FOOT_TAP_X_TOL_MM
)
_TIP_WIDTH_MAX = TIP_BLOCK_WIDTH_LIMITS[1]
TIP_WORST_HALF_WIDTHS_MM = {
    "-X": TIP_FOOT_TAP_X - PLAT_HOLDDOWN_LOCAL_X + TIP_TAP_LATERAL_BAND_MM,
    "+X": _TIP_WIDTH_MAX - TIP_FOOT_TAP_X + PLAT_HOLDDOWN_LOCAL_X + TIP_TAP_LATERAL_BAND_MM,
}
TIP_PRINT_WORST_CONTAINMENT_MM = tip_block_print_worst_containment_mm(
    TIP_WORST_HALF_WIDTHS_MM
)
# Axial capture (#914): end screw pushes shaft south so CollarFace bears on
# BossNorth (mated by name because point-pick SelectByID2 is view-dependent and
# picked the collar OD on some seats, #916); the 64T rides STACK_POSE_SHIFT
# north of the collar's north face (CollarEndPlane) in the model.
_POST_NORTH_STATION = POST_STATION + POST_CONE_BOSS_LENGTH / 2.0
_GEAR64_SOUTH_STATION = GEAR64_CENTRE_STATION - GEAR64_FACE / 2.0
# MHA-DT-VN-71 key (owner decision C1 keyed, 2026-11-09, PR #1992): sits in
# land 1's keyseat KEY_END_SET north of CollarEndPlane, captured north by T024.
import dt_vn_cone_shaft_key_spec as cone_key  # noqa: E402
from _printed_tolerance import printed_band_mm as _printed_band_mm  # noqa: E402

CONE_KEY_SOUTH_LOCAL_Z = SHAFT_COLLAR_END + cone_key.END_SET_MM
# --- tip end-play stack (owner decision C1 keyed, 2026-11-09, PR #1992) ------
# South to north (cone_tip_cluster): T024 bonded (LOCTITE 638) on land 2 one
# STACK_FEELER off T030, T018 and T012 bonded on MHA-DT-37's spigot (bonded in
# MHA-DT-04's socket), T006 leaves (MHA-DT-37), MHA-DT-38 bonded on its pivot,
# set end play (END_SCREW_MODEL_END_PLAY_MM inside SHAFT_END_PLAY), MHA-DT-39
# 1/4-28 end screw in MHA-DT-21 locked by 91794A112 pinch screw. T024..T006,
# bushing, and end screw shift TIP_SET_SHIFT_MM north of cone_line stations.
TIP_SET_SHIFT = tip_cluster.TIP_SET_SHIFT_MM
# Owner ruling 2026-12-20 (Pedro, #4710, option 1): the saved model draws the
# floating stack (MHA-DT-07 and T120..T030 on the land-1 key) at the NORTH end
# of its float, T030's north face on T024's south face, so the fit-up leaf's
# gap shows between MHA-DT-07 and MHA-DT-04's thrust collar instead of between
# T030 and T024.  T024 sits TIP_SET_SHIFT north of layout, so the stack rides
# the same shift.  Placement only: the key stays at its keyseat's collar end
# (step 1), and every station and check in this module books the stack from
# the collar (the layout stations) with its whole float on top
# (CONE_FLOAT_NORTH), which this pose lies inside, so none of them moves.
STACK_POSE_SHIFT = TIP_SET_SHIFT


def cone_gear_model_shift(j: int) -> float:
    """How far north of its layout station cone gear ``j`` (T120 = 0) is
    modelled: the feeler-set tip gears (T024 north) TIP_SET_SHIFT, the
    floating stack STACK_POSE_SHIFT (its north limit, on T024)."""
    if j >= dt_cone_gear_stack.TIP_SET_FIRST_INDEX:
        return TIP_SET_SHIFT
    return STACK_POSE_SHIFT


TIP_GEAR_SOUTH_STATION = T006_NORTH_FACE + TIP_SET_SHIFT - CONE_FACE  # MHA-DT-37 origin
BUSHING_SOUTH_STATION = T006_NORTH_FACE + TIP_SET_SHIFT
BUSHING_NORTH_STATION = BUSHING_SOUTH_STATION + tip_cluster.BUSHING_LENGTH_MM
END_SCREW_END_STATION = BUSHING_NORTH_STATION + END_SCREW_MODEL_END_PLAY_MM
END_SCREW_HEAD_STATION = END_SCREW_END_STATION + END_SCREW_SHANK_LEN  # under-head origin
_require_tapped_thread("cone-tip end screw", END_SCREW_THREAD, TIP_ADJ_BORE_SPEC)

_require_tapped_thread("cone-tip pinch far jaw", PINCH_THREAD, TIP_PINCH_BORE_SPEC)
_require_clearance_size(
    "cone-tip pinch near jaw", PINCH_THREAD, TIP_PINCH_CLEARANCE_SPEC
)
# Cone pivot post and crank pedestal share one green column on the swing
# platform (v4_t00411/t00417), so the 16T:64T mesh moves with the p1 swing.
_PPIVOT = cone_station(PIVOT_STATION)
# Engaged platform convex outline must stay within the base top plate.
_BASE_X_LIMIT = BASE_TOP_LENGTH / 2.0
_BASE_Z_LIMIT = BASE_TOP_WIDTH / 2.0
_PLATFORM_VERTICES = tuple((_x, _z) for _label, _x, _z in PLAT_OUTLINE)

# Axial closure around the Ry(180)-rotated post crank boss (local Z reversed).
# Owner ruling D1 (2026-10-15): no crank-seat washer; collar pulls onto the
# south face, 16T sets off the north face by feeler before match-drilling its
# pin (MHA-DT-00 step 4), so shaft end play equals the 16T-to-boss north gap.
_POST_BOSS_SOUTH = _PPOST[2] - (POST_CRANK_BOSS_START_Z + POST_CRANK_BOSS_LENGTH)
_PINION_SOUTH = PINION_TOOTH_Z - PINION_FACE / 2.0
CRANK_COLLAR_REAR_Z = CRANKSHAFT_Z0 + COLLAR_REAR
CRANK_COLLAR_BOSS_AIR = _POST_BOSS_SOUTH - CRANK_COLLAR_REAR_Z
_BOSS_NORTH_GAP = _PINION_SOUTH - _POST_BOSS_NORTH
PINION_BOSS_NORTH_GAP_RANGE = (PINION_SEAT_FEELER, PINION_SEAT_GAP_MAX)
CRANK_SHAFT_END_PLAY = _BOSS_NORTH_GAP

GEAR64_POST_OFFSET = GEAR64_CENTRE_STATION - POST_STATION
_GEAR64_FROM_POST = [a - b for a, b in zip(GEAR64_SEAT, _PPOST, strict=True)]
GEAR64_POST_CLEARANCES = crank_boss_rim.clearances(gear_offset=GEAR64_POST_OFFSET)


# Stack terms use each drawing's printed nominal and printed tolerance band
# (metric title-block row or explicit dimension band, #892).


def _stack_text(stack: dict[str, float]) -> str:
    terms = ", ".join(f"{name} {value:+.3f}" for name, value in stack.items())
    return f"{terms} = {sum(stack.values()):.3f}"


# Crankshaft end proud of 16T north face (owner ruling D1, 2026-10-15):
# derived from CollarRearStation minus boss, feeler, and 16T length
# (dt_crankshaft_spec.SHAFT_END_PROUD_LINKS); left proud at assembly.
_PINION_NORTH = PINION_Z0 + PINION_OVERALL_LENGTH
CRANK_SHAFT_END_PROUD_NOMINAL_MODEL = _SHAFT_NORTH_END - _PINION_NORTH

# --- 16T north end under inclined T120 (user ruling c'' variant B, 2026-09-30) ---
# 16T teeth step down north of the shoulder to clear the inclined T120 rim.
# Checks evaluate worst-case printed corners across crank end play and cone float.
import itertools  # noqa: E402

import numpy as np  # noqa: E402

from dt_cone_gear_shaft_spec import COLLAR_THICKNESS as SHAFT_COLLAR_THICKNESS  # noqa: E402
from dt_cone_pivot_post_spec import (  # noqa: E402
    CRANK_ABOVE_CONE as POST_CRANK_ABOVE_CONE,
    CRANK_ABOVE_CONE_BAND as POST_CRANK_ABOVE_CONE_BAND,
    CRANK_BOSS_NORTH_FACE as POST_CRANK_BOSS_NORTH_FACE,
)
from dt_crank_drive_gear_spec import FACE_WIDTH_BAND as GEAR64_FACE_WIDTH_BAND  # noqa: E402
from crank_mesh_stack import (  # noqa: E402
    CRANK_BEARING_LENGTH as CRANK_MESH_BEARING_LENGTH,
    CRANK_OVERHANG as CRANK_MESH_OVERHANG,
    MESH_LEVER as CRANK_MESH_LEVER,
    PINION_HALF_FACE_MAX as CRANK_MESH_PINION_HALF_FACE_MAX,
    POST_ANGLE_DEG as CRANK_MESH_POST_ANGLE_DEG,
    TOOTH_RUNOUT_TIR_MM as CRANK_MESH_TOOTH_RUNOUT_TIR,
)
from dt_crank_pinion_spec import (  # noqa: E402
    BORE_DIAMETRAL_CLEARANCE as PINION_BORE_DIAMETRAL_CLEARANCE,
    DRAWING_PRECISION_BY_NAME as PINION_DRAWING_PRECISION,
    OUTSIDE_DIA as PINION_OUTSIDE_DIA,
    OUTSIDE_DIA_TOLERANCE_MM as PINION_OUTSIDE_DIA_TOLERANCE,
)
from gear_seat_fit import GEAR_SEAT_CLEARANCE  # noqa: E402

# (lower, upper) deviation of each moving surface from the model; + is north
# (crank +Z, cone +station), or up for the crank height.
_PINION_FACE_BAND = printed_deviations(
    PINION_FACE, PINION_FACE_WIDTH_PLACES, PINION_FACE_LIMITS, unit=PINION_UNIT
)
_PINION_TIP_RADIUS_BAND = tuple(
    d / 2.0
    for d in printed_deviations(
        PINION_OUTSIDE_DIA,
        PINION_DRAWING_PRECISION["OutsideDia"],
        (-PINION_OUTSIDE_DIA_TOLERANCE, PINION_OUTSIDE_DIA_TOLERANCE),
        unit=PINION_UNIT,
    )
)
_BOSS_NORTH_BAND = printed_deviations(
    POST_CRANK_BOSS_NORTH_FACE, POST_DRAWING_PRECISION["CrankBossStartZ"], unit=POST_UNIT
)
# Collar face prints at title-block tolerance (owner ruling 2026-11-24, audit part 2 C9).
_CONE_BOSS_NORTH_BAND = POST_CONE_BOSS_NORTH_DEVIATIONS
_COLLAR_WIDTH_BAND = printed_deviations(
    SHAFT_COLLAR_THICKNESS, SHAFT_DRAWING_PRECISION["CollarWidth"], unit=SHAFT_UNIT
)
_GEAR64_FACE_LIMITS = deviations(GEAR64_FACE_WIDTH_BAND)
_CRANK_HEIGHT_BAND = printed_deviations(
    POST_CRANK_ABOVE_CONE,
    POST_DRAWING_PRECISION["CrankAboveCone"],
    deviations(POST_CRANK_ABOVE_CONE_BAND),
    unit=POST_UNIT,
)
PINION_END_PLAY = (-PINION_SEAT_FEELER, 0.0)  # on feeler or run south onto boss
_CONE_FLOATS = (0.0, CONE_FLOAT_NORTH / 2.0, CONE_FLOAT_NORTH)

_TIP120 = _cone_tip_radius_max(120)
# Bound the full displaced T120 tip cylinder (solid from south to north face).
_T120_REACH = _TIP120 + CRANK_ACTUAL_C2C + 2.0 * CONE_FACE
# T120 face band alone (_cone_corners already shifts its south face by 64T's band).
_T120_NORTH_BAND = CONE_GEAR_FACE_WIDTH_BAND  # (upper, lower)


# Arithmetic sum of worst-case fit offsets and axis tilts between 16T and T120
# in the crank frame: (radial toward crank axis, axial along crank axis).
# The 16T's tips at the printed upper OutsideDia (dt_crank_pinion_spec).
_PINION_TIP_R_MAX = PINION_OUTSIDE_DIA / 2.0 + max(_PINION_TIP_RADIUS_BAND)
_BAND_END_PAST_MESH = CRANK_MESH_PINION_HALF_FACE_MAX
_T120_OVERHANG = (
    _T120_SOUTH_FACE_STATION
    + CONE_FACE
    + max(_T120_NORTH_BAND)
    + max(_GEAR64_FACE_LIMITS)
    + max(_COLLAR_WIDTH_BAND)
    + CONE_FLOAT_NORTH
    - _POST_NORTH_STATION
)
_RUNNING_CLEARANCE = float(_config.fit("shaft_in_bushing")["diametral_clearance_mm"][1])
_CRANK_TILT = _RUNNING_CLEARANCE / CRANK_MESH_BEARING_LENGTH
_PINION_COCK = PINION_BORE_DIAMETRAL_CLEARANCE[1] / PINION_OVERALL_LENGTH
_CONE_TILT = _RUNNING_CLEARANCE / POST_CONE_BOSS_LENGTH
_POST_ANGLE = math.tan(math.radians(CRANK_MESH_POST_ANGLE_DEG))


def _cone_frame_moves(
    gear: str, overhang: float, rim: float
) -> dict[str, tuple[float, float]]:
    """Worst-case cone-frame (radial, axial) shifts of a gear rim at ``overhang``
    north of the post cone-boss face."""
    return {
        f"{gear} seat eccentricity": (GEAR_SEAT_CLEARANCE[1] / 2.0, 0.0),
        "cone shaft float in the post boss": (
            _RUNNING_CLEARANCE / 2.0 + _CONE_TILT * overhang,
            _CONE_TILT * rim,
        ),
        "post cone-bore angle": (
            (overhang + POST_CONE_BOSS_LENGTH / 2.0) * _POST_ANGLE,
            rim * _POST_ANGLE,
        ),
    }


_T120_MOVES = _cone_frame_moves("T120", _T120_OVERHANG, _TIP120)
T120_POSE_TERMS = {
    "crank journal float": (
        _RUNNING_CLEARANCE / 2.0
        + _CRANK_TILT * (CRANK_MESH_OVERHANG + _BAND_END_PAST_MESH),
        _CRANK_TILT * _PINION_TIP_R_MAX,
    ),
    # Bore clearance bounds radial shift to c/2; cocking adds only axial lift at tip R.
    "16T bore on the crankshaft": (
        PINION_BORE_DIAMETRAL_CLEARANCE[1] / 2.0,
        _PINION_COCK * _PINION_TIP_R_MAX,
    ),
    # OutsideDia is turned on the bore: use 0.05 TIR (half as eccentricity).
    "16T runout to the bore": (CRANK_MESH_TOOTH_RUNOUT_TIR / 2.0, 0.0),
    "post crank-bore angle": (
        (CRANK_MESH_LEVER + _BAND_END_PAST_MESH) * _POST_ANGLE,
        _PINION_TIP_R_MAX * _POST_ANGLE,
    ),
    # Project cone-frame (radial, axial) shifts into the crank frame across INCLINE_DEG.
    **{
        name: (a + b * SIN_I, a * SIN_I + b * COS_I)
        for name, (a, b) in _T120_MOVES.items()
    },
}
T120_POSE_RADIAL = sum(radial for radial, _ in T120_POSE_TERMS.values())
T120_POSE_AXIAL = sum(axial for _, axial in T120_POSE_TERMS.values())

# Axial pose shifts between the 16T teeth and 64T tooth row (#1154).
_GEAR64_RIM = (_GEAR64_TIP_DIA + _GEAR64_TIP_DIA_TOLERANCE) / 2.0
_GEAR64_OVERHANG = (
    _T120_SOUTH_FACE_STATION
    + max(_GEAR64_FACE_LIMITS)
    + max(_COLLAR_WIDTH_BAND)
    + CONE_FLOAT_NORTH
    - _POST_NORTH_STATION
)
CRANK_ROW_POSE_TERMS = {
    **{
        name: axial
        for name, (_, axial) in T120_POSE_TERMS.items()
        if name not in _T120_MOVES
    },
    **{
        name: a * SIN_I + b * COS_I
        for name, (a, b) in _cone_frame_moves(
            "64T", _GEAR64_OVERHANG, _GEAR64_RIM
        ).items()
    },
}
CRANK_ROW_POSE_AXIAL = sum(CRANK_ROW_POSE_TERMS.values())


# Convex 1D minimisation of T120 clearance in p = x - x0 (w = z - z0, b = y - Y_DRIVE):
# find the feasible p-interval first (a finite outside penalty made the objective
# multimodal, #1154), then run golden-section search (0.05-deg rim sampling missed
# the minimum by 0.005 mm, #1154).
_T120_ORIGIN = cone_station(0.0)
_T120_CRANK_P = X_CRANK - _T120_ORIGIN[0]
_GOLDEN = (math.sqrt(5.0) - 1.0) / 2.0


def _golden_min(f, lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Element-wise minimum ``(arg, val)`` of convex ``f`` on ``[lo, hi]``
    using 60 golden-section steps (bracket shrinks to ~3e-13)."""
    ends = (lo, hi)
    x1, x2 = hi - _GOLDEN * (hi - lo), lo + _GOLDEN * (hi - lo)
    f1, f2 = f(x1), f(x2)
    for _ in range(60):
        left = f1 <= f2
        lo, hi = np.where(left, lo, x1), np.where(left, x2, hi)
        kept_x, kept_f = np.where(left, x1, x2), np.where(left, f1, f2)
        new = np.where(left, hi - _GOLDEN * (hi - lo), lo + _GOLDEN * (hi - lo))
        f_new = f(new)
        x1, f1 = np.where(left, new, kept_x), np.where(left, f_new, kept_f)
        x2, f2 = np.where(left, kept_x, new), np.where(left, kept_f, f_new)
    x, value = np.where(f1 <= f2, x1, x2), np.minimum(f1, f2)
    for end in ends:
        f_end = f(end)
        x, value = np.where(f_end < value, end, x), np.minimum(f_end, value)
    return x, value


def _feasible_edge(g, inside: np.ndarray, outside: np.ndarray) -> np.ndarray:
    """Bisect to the feasible boundary of convex ``g(p) <= 0`` between
    ``inside`` and ``outside`` (60 steps)."""
    reached = g(outside) <= 0.0
    for _ in range(60):
        middle = (inside + outside) / 2.0
        kept = g(middle) <= 0.0
        inside, outside = (
            np.where(kept, middle, inside),
            np.where(kept, outside, middle),
        )
    return np.where(reached, outside, inside)


def _convex_min_where(f, constraints, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """Element-wise minimum of convex ``f`` on ``[lo, hi]`` subject to convex
    ``g(p) <= 0`` for each constraint ``g``; returns ``inf`` where infeasible."""
    feasible = np.ones(np.shape(lo), dtype=bool)
    for g in constraints:
        seed, least = _golden_min(g, lo, hi)
        feasible &= least <= 0.0
        lo, hi = _feasible_edge(g, seed, lo), _feasible_edge(g, seed, hi)
    _, value = _golden_min(f, lo, hi)
    return np.where(feasible, value, np.inf)


def _t120_nearest(
    south: np.ndarray, dy: np.ndarray, z_low: float, z_high: float, tip: float = _TIP120
) -> np.ndarray:
    """Minimum radial distance from the crank axis to a stacked cone gear of
    tip radius ``tip`` (south face at ``south``) within ``[z_low, z_high]``;
    returns ``inf`` if the gear misses the Z window."""
    north = south + CONE_FACE + _T120_NORTH_BAND[0]
    above = np.abs(Y_CRANK + dy - Y_DRIVE)
    w_low, w_high = z_low - _T120_ORIGIN[2], z_high - _T120_ORIGIN[2]

    def span(p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        low = np.maximum(w_low, (south - p * SIN_I) / COS_I)
        high = np.minimum(w_high, (north - p * SIN_I) / COS_I)
        return low, high

    def offset(p: np.ndarray) -> np.ndarray:
        low, high = span(p)
        return np.maximum(
            np.maximum(p * COS_I - high * SIN_I, low * SIN_I - p * COS_I), 0.0
        )

    def in_window(p: np.ndarray) -> np.ndarray:
        low, high = span(p)
        return low - high

    def in_tip(p: np.ndarray) -> np.ndarray:
        return offset(p) - tip

    def distance(p: np.ndarray) -> np.ndarray:
        q = np.sqrt(np.maximum(tip**2 - offset(p) ** 2, 0.0))
        return np.hypot(p - _T120_CRANK_P, np.maximum(above - q, 0.0))

    centre = np.full_like(south, _T120_CRANK_P)
    return _convex_min_where(
        distance, (in_window, in_tip), centre - _T120_REACH, centre + _T120_REACH
    )


def _cone_corners(
    cone_floats: tuple[float, ...], crank_heights: tuple[float, ...]
) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(t120_shift_north, crank_dy)`` arrays across all tolerance corners."""
    corners = np.array(
        [
            (b2 + b3 + b4 + f, dy)
            for b2, b3, b4, f, dy in itertools.product(
                _CONE_BOSS_NORTH_BAND,
                _COLLAR_WIDTH_BAND,
                _GEAR64_FACE_LIMITS,
                cone_floats,
                crank_heights,
            )
        ]
    )
    return corners[:, 0], corners[:, 1]


def pinion_t120_tip_radial(
    *,
    tip_dia: float | None = None,
    face: float = PINION_FACE,
    pose_radial: float = T120_POSE_RADIAL,
    pose_axial: float = T120_POSE_AXIAL,
    end_plays: tuple[float, ...] = PINION_END_PLAY,
    cone_floats: tuple[float, ...] = _CONE_FLOATS,
    crank_heights: tuple[float, ...] = _CRANK_HEIGHT_BAND,
) -> float:
    """Worst-case radial air from the 16T's tips to T120 across all printed
    tolerance corners, over the whole toothed length (owner ruling
    2026-12-04, Q61 a: full tips, no turned band). ``tip_dia`` overrides the
    upper printed tip diameter."""
    tip_r = _PINION_TIP_R_MAX if tip_dia is None else tip_dia / 2.0
    souths, ends = [], []
    for b1, play, d_face in itertools.product(
        _BOSS_NORTH_BAND, end_plays, _PINION_FACE_BAND
    ):
        south = _POST_BOSS_NORTH + b1 + PINION_SEAT_FEELER + play
        souths.append(south)
        ends.append(south + face + d_face)
    shift, dy = _cone_corners(cone_floats, crank_heights)
    nearest = float(
        _t120_nearest(
            _T120_SOUTH_FACE_STATION + shift,
            dy,
            min(souths) - pose_axial,
            max(ends) + pose_axial,
        ).min()
    )
    if nearest >= _T120_REACH:
        raise AssertionError("T120's nearest point to the 16T lies beyond the searched reach")
    return nearest - pose_radial - tip_r


T120_TIP_RADIAL = pinion_t120_tip_radial()
T120_TIP_RADIAL_FLOOR = 0.25
T120_TIP_RADIAL_CONCENTRIC = pinion_t120_tip_radial(pose_radial=0.0, pose_axial=0.0)
if T120_TIP_RADIAL < T120_TIP_RADIAL_FLOOR:
    raise AssertionError(
        f"16T tips to T120 {T120_TIP_RADIAL:.4f} mm at print worst, under the "
        f"{T120_TIP_RADIAL_FLOOR:.2f} mm floor"
    )

# Proud crankshaft end vs inclined cone stack (owner ruling D1, 2026-10-15):
# check radial clearance of the max-diameter Ø9 seat against all 20 stacked
# cone gears over its full Z envelope north of the 16T.
from dt_crankshaft_spec import (  # noqa: E402
    PINION_SEAT_DIA as CS_PINION_SEAT_DIA,
    PINION_SEAT_DIA_BAND as CS_PINION_SEAT_DIA_BAND,
    SHAFT_END_PROUD_LINKS as CS_SHAFT_END_PROUD_LINKS,
)

CRANK_SHAFT_END_Z_MAX = (
    _POST_BOSS_NORTH
    + max(_BOSS_NORTH_BAND)
    + sum(
        nominal + upper
        for name, (nominal, _lower, upper) in CS_SHAFT_END_PROUD_LINKS.items()
        if name in ("MHA-DT-11 CollarRearStation", "MHA-DT-05 crank boss length")
    )
)
_PINION_NORTH_Z_MIN = (
    _POST_BOSS_NORTH
    + min(_BOSS_NORTH_BAND)
    + PINION_SEAT_FEELER
    + min(PINION_END_PLAY)
    + PINION_OVERALL_LENGTH
    + min(
        printed_deviations(PINION_OVERALL_LENGTH, PINION_OVERALL_LENGTH_PLACES, unit=PINION_UNIT)
    )
)
CRANK_SHAFT_END_RADIUS_MAX = (CS_PINION_SEAT_DIA + max(CS_PINION_SEAT_DIA_BAND)) / 2.0
_END_SHIFT, _END_DY = _cone_corners(_CONE_FLOATS, _CRANK_HEIGHT_BAND)
_CONE_FACE_BAND_MAX = max(abs(d) for d in CONE_GEAR_FACE_WIDTH_BAND)
CRANK_SHAFT_END_CONE_NEAREST = {}
for _j in range(20):
    _teeth = 120 - 6 * _j
    _widen = _j * _CONE_FACE_BAND_MAX
    CRANK_SHAFT_END_CONE_NEAREST[f"T{_teeth:03d}"] = float(
        _t120_nearest(
            _T120_SOUTH_FACE_STATION + _j * SEAT_PITCH + _END_SHIFT,
            _END_DY,
            _PINION_NORTH_Z_MIN - T120_POSE_AXIAL - _widen,
            CRANK_SHAFT_END_Z_MAX + T120_POSE_AXIAL + _widen,
            tip=_cone_tip_radius_max(_teeth),
        ).min()
    )
_END_NEAREST_GEAR = min(CRANK_SHAFT_END_CONE_NEAREST, key=CRANK_SHAFT_END_CONE_NEAREST.get)
_END_T120_NEAREST = CRANK_SHAFT_END_CONE_NEAREST[_END_NEAREST_GEAR]
CRANK_SHAFT_END_NORTH_NEIGHBOUR = f"inclined cone gear {_END_NEAREST_GEAR}"
CRANK_SHAFT_END_NORTH_AIR_WORST = (
    _END_T120_NEAREST - T120_POSE_RADIAL - CRANK_SHAFT_END_RADIUS_MAX
)
# MHA-DT-00 checks 16T/T120 visually for daylight (fit audit 2026-11-23 part 2, B9).


def gear64_contact_z(station_shift: float) -> float:
    """Crank-axis Z of the 64T pitch-cylinder near-side point at ``station_shift``
    (geometric frame reference for axial overlap checks)."""
    dx = (GEAR64_SEAT[0] + station_shift * SIN_I - X_CRANK) * COS_I
    alpha = math.atan2(_DY16, dx)
    return GEAR64_SEAT[2] + station_shift * COS_I + R64 * math.cos(alpha) * SIN_I


# Worst-case axial face overlap of the 16T on the 64T tooth row across printed
# bands, pinion end play, cone float, and axis tilts (floor 85%).
CRANK_ROW_ENGAGEMENT_FLOOR = 0.85


def crank_row_engagement(cone_float: float, pose_axial: float = CRANK_ROW_POSE_AXIAL) -> float:
    worst = math.inf
    for b1, b2, b3, b4, d_length, play, f, shift in itertools.product(
        _BOSS_NORTH_BAND,
        _CONE_BOSS_NORTH_BAND,
        _COLLAR_WIDTH_BAND,
        _GEAR64_FACE_LIMITS,
        _PINION_FACE_BAND,
        PINION_END_PLAY,
        (0.0, cone_float),
        (-pose_axial, pose_axial),
    ):
        south = _POST_BOSS_NORTH + b1 + PINION_SEAT_FEELER + play
        north = south + PINION_FACE + d_length
        row_south = gear64_contact_z(-GEAR64_FACE / 2.0 + b2 + b3 + f) + shift
        row_north = gear64_contact_z(GEAR64_FACE / 2.0 + b2 + b3 + b4 + f) + shift
        overlap = min(north, row_north) - max(south, row_south)
        worst = min(worst, max(0.0, overlap) / (row_north - row_south))
    return worst


CRANK_ROW_ENGAGEMENT_FRACTION_WORST = crank_row_engagement(CONE_FLOAT_NORTH)
_require_tapped_thread(
    "cone pivot", PSCREW_THREAD, BASE_PIVOT_SEAT_SPEC, kind="tapped_bottoming"
)
# Nominal source-model tail (supplier tail/tip limits not published).
PIVOT_BASE_THREAD_FIT = require_through_seat_fit(
    "cone pivot",
    BASE_PIVOT_SEAT_SPEC,
    through_seat_material(BASE_PIVOT_SEAT_SPEC, BASE_PIVOT_XZ),
    insertion_min_mm=PSCREW_THREAD_TAIL_LEN,
    insertion_max_mm=PSCREW_THREAD_TAIL_LEN,
    tip_loss_mm=PSCREW_TIP_INCOMPLETE,
    full_thread_start_mm=PSCREW_FULL_THREAD_START,
    minimum_engagement_diameters=PSCREW_MIN_USEFUL_ENGAGEMENT / PSCREW_THREAD_DIA,
)
# --- tip-block print-worst stacks (user ruling 2026-09-29) -------------------
# Post axial band along the inclined cone axis: mount-hole tolerance (+/-0.10),
# MHA-DT-VN-61 clearance float (the thinnest screw, its class 2A minimum major:
# owner ruling 2026-11-29 (Pedro)), MountWestX projected by sin(I), and north
# boss face tolerance (owner ruling 2026-11-24, audit part 2 C9).
_SIN_INCLINE = math.sin(math.radians(INCLINE_DEG))
_COS_INCLINE = math.cos(math.radians(INCLINE_DEG))
POST_SCREW_FLOAT_MM = shank_float_max_mm(
    POST_ATTACHMENT_THRU_DIA + _DRILLED_HOLE_PLUS_MM, POST_MOUNT_SPEC.size
)
# What turning the post on its screws can count on (TIP_LATERAL_CAPACITY_MM)
# is the least float: the hole drilled on size, the nominal shank.  The class
# minimum and the drill's oversize would overstate that take-up.
POST_SCREW_TAKE_UP_MM = (POST_ATTACHMENT_THRU_DIA - POST_MOUNT_THREAD_DIA) / 2.0
_POST_MOUNT_X_BAND = tip_printed_band_mm(POST_DRAWING_PRECISION["MountWestX"])
POST_BOSS_FACE_AXIAL_BAND_MM = (
    PLAT_POST_MOUNT_STATION_TOL_MM
    + POST_SCREW_FLOAT_MM
    + _POST_MOUNT_X_BAND * _SIN_INCLINE
    + max(abs(deviation) for deviation in POST_CONE_BOSS_NORTH_DEVIATIONS)
)
# Clearance between pivot-screw head (floating in the reamed bore) and the tip
# block north face (moving by the hold-down band).
PIVOT_HEAD_AIR = 0.20
PIVOT_HEAD_NOMINAL_GAP = (
    PIVOT_STATION - (TIP_BLOCK_STATION + TIP_BLOCK_Z / 2.0)
) - PSCREW_HEAD_DIA / 2.0
PIVOT_HEAD_FLOAT = (
    PLAT_PIVOT_HOLE_DIA + PLAT_PIVOT_HOLE_BAND[0]
    - (PSCREW_SHOULDER_DIA + PSCREW_SHOULDER_DIA_BAND[1])
) / 2.0


def tip_pivot_head_worst_gap_mm(north_face_band_mm: float) -> float:
    """Minimum air between the pivot-screw head and tip-block north face;
    raises below PIVOT_HEAD_AIR."""
    gap = PIVOT_HEAD_NOMINAL_GAP - PIVOT_HEAD_FLOAT - north_face_band_mm
    if gap < PIVOT_HEAD_AIR - 1e-9:
        raise AssertionError(
            f"pivot-screw head can come within {gap:.3f} of the tip block's north "
            f"face at the printed limits (< {PIVOT_HEAD_AIR})"
        )
    return gap


PIVOT_HEAD_WORST_GAP = tip_pivot_head_worst_gap_mm(TIP_NORTH_FACE_BAND_MM)
# End-screw embed and engagement (owner decision C1 keyed, 2026-11-09, PR #1992;
# rule 18 floor 1.5D per owner ruling 2026-11-20, #2726). Post screw clearance
# is one-sided (#2697): MHA-DT-00 holds MHA-DT-05 pushed north toward MHA-DT-21
# while tightening (steps 2T-2V, user decision 2026-10-12), which only makes
# embed shallower.
END_SCREW_EMBED_BAND_MM = (
    POST_BOSS_FACE_AXIAL_BAND_MM
    - POST_SCREW_FLOAT_MM
    + shaft_printed_band("CollarWidth")
    + dt_cone_gear_stack.face_band(dt_cone_gear_stack.COUNT - 1, "north")[0]
    + _printed_band_mm(tip_cluster.BUSHING_PLACES, unit=SHAFT_UNIT)
    + TIP_NORTH_FACE_BAND_MM
)
END_SCREW_POST_PUSH_MM = POST_SCREW_FLOAT_MM
END_SCREW_ENGAGEMENT_FLOOR_D = 1.5
_END_SCREW_MAJOR_MM = THREAD_MAJOR_MM[tip_cluster.ADJUSTER_THREAD]


def end_screw_embed_worst_mm(
    band_mm: float, post_push_mm: float = END_SCREW_POST_PUSH_MM
) -> tuple[float, float]:
    """Shallowest and deepest end-screw embed across ``band_mm``, one-sided post
    push, and SHAFT_END_PLAY. Raises if head bottoms or full thread < 1.5D."""
    worst = (
        TIP_END_SCREW_EMBED
        - band_mm
        - post_push_mm
        - (SHAFT_END_PLAY[1] - END_SCREW_MODEL_END_PLAY_MM),
        TIP_END_SCREW_EMBED + band_mm + (END_SCREW_MODEL_END_PLAY_MM - SHAFT_END_PLAY[0]),
    )
    if worst[1] > TIP_END_SCREW_REACH_MAX_EMBED_MM + 1e-9:
        raise AssertionError(
            f"end screw embed reaches {worst[1]:.3f} at the printed limits: its head "
            f"bottoms on MHA-DT-21 past {TIP_END_SCREW_REACH_MAX_EMBED_MM:.3f}"
        )
    engaged_d = min(end_screw_full_thread_mm(embed) for embed in worst) / _END_SCREW_MAJOR_MM
    if engaged_d < END_SCREW_ENGAGEMENT_FLOOR_D - 1e-9:
        raise AssertionError(
            f"end screw full thread {engaged_d:.3f}D at the printed limits is under "
            f"{END_SCREW_ENGAGEMENT_FLOOR_D}D"
        )
    return worst


END_SCREW_EMBED_WORST_MM = end_screw_embed_worst_mm(END_SCREW_EMBED_BAND_MM)
END_SCREW_ENGAGEMENT_WORST_MM = min(
    end_screw_full_thread_mm(embed) for embed in END_SCREW_EMBED_WORST_MM
)
END_SCREW_ENGAGEMENT_WORST_D = END_SCREW_ENGAGEMENT_WORST_MM / _END_SCREW_MAJOR_MM
# Lateral alignment: rotating the post on its clearance screws must absorb all
# lateral stackup between the journal axis and the end-screw axis.
_POST_TO_TIP = TIP_BLOCK_STATION - POST_STATION
_ANGULAR_DEG = angular_band_deg(unit=POST_UNIT)
TIP_LATERAL_ERROR_MM = (
    PLAT_POST_MOUNT_STATION_TOL_MM
    + _POST_TO_TIP
    * (PLAT_POST_MOUNT_STATION_TOL_MM * (_SIN_INCLINE + _COS_INCLINE))
    / POST_ATTACHMENT_X
    + _POST_MOUNT_X_BAND * _COS_INCLINE
    + _POST_TO_TIP * math.tan(math.radians(_ANGULAR_DEG))
    + TIP_TAP_LATERAL_BAND_MM
    + tip_printed_band_mm(TIP_PASSAGE_CENTER_PLACES)
)
TIP_LATERAL_CAPACITY_MM = _POST_TO_TIP * POST_SCREW_TAKE_UP_MM / POST_ATTACHMENT_X


def require_tip_lateral_take_up(error_mm: float, capacity_mm: float) -> None:
    """Verify post screw clearance absorbs the worst-case tip lateral error."""
    if error_mm > capacity_mm:
        raise AssertionError(
            f"tip lateral error {error_mm:.3f} exceeds what turning the post on "
            f"its screws takes up ({capacity_mm:.3f})"
        )


require_tip_lateral_take_up(TIP_LATERAL_ERROR_MM, TIP_LATERAL_CAPACITY_MM)
# Vertical alignment (matched pair, rule 19): shaft journal tilt, screw thread
# float, and pivot running clearance must absorb MHA-DT-21 height match residual
# plus MHA-DT-39 end-hole position error.
TIP_VERTICAL_ERROR_MM = TIP_AXIS_HEIGHT_MATCH_RESIDUAL_MM + TIP_END_HOLE_POSITION_MM
TIP_VERTICAL_CAPACITY_MM = (
    (END_SCREW_END_STATION - POST_STATION)
    * SHAFT_JOURNAL_CLEARANCE[0]
    / SHAFT_JOURNAL_SUPPORT_SPAN
    + TIP_END_SCREW_THREAD_FLOAT_MM[0]
    + tip_cluster.PIVOT_RUNNING_CLEARANCE_MM[0] / 2.0
)


def require_tip_vertical_take_up(error_mm: float, capacity_mm: float) -> None:
    """Verify journal tilt, screw thread float, and pivot clearance absorb the
    worst-case tip vertical error."""
    if error_mm > capacity_mm:
        raise AssertionError(
            f"tip vertical error {error_mm:.3f} exceeds what the shaft's tilt in "
            f"its journal, the end screw's thread float and the pivot's running "
            f"clearance take up ({capacity_mm:.3f})"
        )


require_tip_vertical_take_up(TIP_VERTICAL_ERROR_MM, TIP_VERTICAL_CAPACITY_MM)


# --- cone lock knob and swing stop (base-fixed) ------------------------------
def _plate_local_to_machine(x_l: float, z_l: float) -> tuple[float, float]:
    """Convert engaged platform local (x, z) to machine (x, z)."""
    return (
        _PPIVOT[0] + x_l * COS_I + z_l * SIN_I,
        _PPIVOT[2] - x_l * SIN_I + z_l * COS_I,
    )


KNOB_X, KNOB_Z = BASE_LOCK_XZ
_require_tapped_thread("cone lock knob", KNOB_THREAD, BASE_LOCK_SEAT_SPEC)
require_lock_seat_fit(
    BASE_LOCK_SEAT_SPEC,
    PLAT_T,
    KNOB_STUD_LEN,
    material=through_seat_material(BASE_LOCK_SEAT_SPEC, BASE_LOCK_XZ),
)

_GEAR64_TIP_R = _GEAR64_TIP_DIA / 2.0

_SEAT_ANCHOR_M = _plate_local_to_machine(PLAT_SEAT_ANCHOR[0], PLAT_SEAT_ANCHOR[1])

DISENGAGE_DEG = BASE_SWING_HARDWARE.disengage_deg
P1_STOP_ENCLOSURE = manufactured_p1_stop_enclosure()
P1_SWEEP_DEG = P1_STOP_ENCLOSURE["angle_interval_deg"]
STOP_X, STOP_Z = BASE_SWING_HARDWARE.stop_xz
_STOP_CONTACT = BASE_SWING_HARDWARE.stop_contact_xz
_STOP_ENGAGED_GAP = BASE_SWING_HARDWARE.stop_engaged_gap
_require_tapped_thread("swing stop", STOP_THREAD, BASE_STOP_SEAT_SPEC)
require_stop_seat_fit(
    BASE_STOP_SEAT_SPEC,
    PLAT_T,
    material=through_seat_material(BASE_STOP_SEAT_SPEC, BASE_STOP_XZ),
)
_POST_LOCAL_Z = POST_STATION - PIVOT_STATION
# Exact linear intersection of platform west edge against both arbor pedestals
# (coarse sampling previously stepped over a 0.93 mm north-pedestal overlap).
_K_W = (PLAT_WEST_S - PLAT_WEST_N) / PLAT_LEN
_ARB_E_X = X_DRUM - ARBOR_PED_WIDTH / 2.0  # plate-facing pedestal flank
_ARB_Z_BANDS = (
    # (z_band, min_gap): 2.0 mm south margin; 0.25 mm north floor (ch. 12 img09;
    # p1 swing moves the plate away from the north clamp).
    (ARBOR_PED_SOUTH_Z_BAND, 2.0),
    (ARBOR_PED_NORTH_Z_BAND, 0.25),
)
_EDGE_X_INTERCEPT = PLAT_WEST_N + _K_W * PLAT_OVERHANG
_EDGE_LOCAL_Z_MIN = PLAT_OVERHANG - PLAT_LEN
_EDGE_LOCAL_Z_MAX = PLAT_OVERHANG
_ARB_BAND_NAMES = ("south arbor pedestal", "north arbor pedestal")


def west_edge_arbor_gaps(swing_deg: float) -> tuple[float, ...]:
    """Exact plan X-gap from the swung platform west edge to each arbor-pedestal
    flank at ``swing_deg`` past engaged incline (``+inf`` if outside Z band)."""
    angle = math.radians(INCLINE_DEG + swing_deg)
    c, s = math.cos(angle), math.sin(angle)
    world_z_base = _PPIVOT[2] - _EDGE_X_INTERCEPT * s
    world_z_slope = c + _K_W * s
    world_x_base = _PPIVOT[0] + _EDGE_X_INTERCEPT * c
    world_x_slope = s - _K_W * c
    gaps = []
    for arb_z, _min_gap in _ARB_Z_BANDS:
        zl0 = max(_EDGE_LOCAL_Z_MIN, (arb_z[0] - world_z_base) / world_z_slope)
        zl1 = min(_EDGE_LOCAL_Z_MAX, (arb_z[1] - world_z_base) / world_z_slope)
        if zl1 < zl0:
            gaps.append(math.inf)
            continue
        closest_x = max(
            world_x_base + world_x_slope * zl0, world_x_base + world_x_slope * zl1
        )
        gaps.append(_ARB_E_X - closest_x)
    return tuple(gaps)


def plate_vertices_machine(swing_deg: float) -> tuple[tuple[float, float], ...]:
    """Platform outline vertices in machine (x, z) swung ``swing_deg`` about the pivot."""
    angle = math.radians(INCLINE_DEG + swing_deg)
    c, s = math.cos(angle), math.sin(angle)
    return tuple(
        (_PPIVOT[0] + x * c + z * s, _PPIVOT[2] - x * s + z * c)
        for x, z in _PLATFORM_VERTICES
    )


Plan = tuple[float, float]


def _edges(poly: tuple[Plan, ...]) -> list[tuple[Plan, Plan]]:
    return list(zip(poly, poly[1:] + poly[:1]))


def _point_segment_gap(p: Plan, a: Plan, b: Plan) -> float:
    dx, dz = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / (dx * dx + dz * dz)))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dz))


def _segments_cross(p1: Plan, p2: Plan, q1: Plan, q2: Plan) -> bool:
    def side(a: Plan, b: Plan, c: Plan) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    return (side(q1, q2, p1) > 0) != (side(q1, q2, p2) > 0) and (
        side(p1, p2, q1) > 0
    ) != (side(p1, p2, q2) > 0)


def _point_in_polygon(point: Plan, poly: tuple[Plan, ...]) -> bool:
    px, pz = point
    inside = False
    for (ax, az), (bx, bz) in _edges(poly):
        if (az > pz) != (bz > pz) and px < ax + (pz - az) * (bx - ax) / (bz - az):
            inside = not inside
    return inside


def _plan_gap_polygons(a: tuple[Plan, ...], b: tuple[Plan, ...]) -> float:
    """2D plan distance between polygons ``a`` and ``b`` (negative if overlapping)."""
    nearest = math.inf
    for p1, p2 in _edges(a):
        for q1, q2 in _edges(b):
            if _segments_cross(p1, p2, q1, q2):
                nearest = 0.0
                continue
            nearest = min(
                nearest,
                _point_segment_gap(p1, q1, q2),
                _point_segment_gap(p2, q1, q2),
                _point_segment_gap(q1, p1, p2),
                _point_segment_gap(q2, p1, p2),
            )
    overlap = nearest == 0.0 or _point_in_polygon(a[0], b) or _point_in_polygon(b[0], a)
    return -nearest if overlap else nearest


def _plan_gap_to_plate(point: Plan, swing_deg: float) -> float:
    """2D plan distance from ``point`` to the swung plate (negative if inside)."""
    poly = plate_vertices_machine(swing_deg)
    nearest = min(_point_segment_gap(point, a, b) for a, b in _edges(poly))
    return -nearest if _point_in_polygon(point, poly) else nearest


# Sweep platform west edge and vertices across the full P1_SWEEP_DEG enclosure
# (base pad envelope per user ruling 2026-10-09; other base occupants checked
# in SWING_OCCUPANT_CLEARANCE below).
SWING_SAMPLES = 400
SWING_ANGLES = tuple(P1_SWEEP_DEG[1] * k / SWING_SAMPLES for k in range(SWING_SAMPLES + 1))
SWING_SWEEP: dict[str, float] = {}
for _k, _swing in enumerate(SWING_ANGLES):
    for (_arb_z, _floor), _name, _gap in zip(
        _ARB_Z_BANDS, _ARB_BAND_NAMES, west_edge_arbor_gaps(_swing), strict=True
    ):
        SWING_SWEEP[_name] = min(SWING_SWEEP.get(_name, math.inf), _gap)
        if _gap < _floor:
            raise AssertionError(
                f"swing-plate west edge within {_gap:.3f} mm of the {_name} "
                f"block at swing {_swing:.3f} deg (needs >= {_floor})"
            )
    for (_label, *_local_xz), (_vx, _vz) in zip(
        PLAT_OUTLINE, plate_vertices_machine(_swing), strict=True
    ):
        _margin = min(_BASE_X_LIMIT - abs(_vx), _BASE_Z_LIMIT - abs(_vz))
        _key = f"{_label} corner over the base"
        SWING_SWEEP[_key] = min(SWING_SWEEP.get(_key, math.inf), _margin)
        if _margin < 0.0:
            raise AssertionError(
                f"swing-plate {_label} corner overhangs the base by "
                f"{-_margin:.3f} at swing {_swing:.3f} deg"
            )
# --- alignment pinion (ch. 25, parked disengaged; #880) ----------------------
from pinion_rig_park_geometry import (  # noqa: E402
    APINION_GAP,  # noqa: F401 (read as drive.APINION_GAP)
    APINION_X,
    APINION_Y,
    ENGAGED_SWING_RAD as _PHI_ENG,
    FPIN_C as _FPIN_C,
    LIFT_X,
    LIFT_Y,
    PIVOT_X,
    PIVOT_Y,
    SPR_N as _SPR_N,
    SPR_U as _SPR_U,
    STRAP_LEAN_DEG,
    TIP_APINION,
)
from pinion_rig_park_geometry import pin_line_dist as _pin_line_dist  # noqa: E402

import dt_alignment_pinion_spec as _ALIGNMENT_PINION  # noqa: E402

ENGAGED_C2C = _ALIGNMENT_PINION.ENGAGED_CENTER_DISTANCE_MM
# Rig Z stations follow pinion_rig_layout (user ruling (c), 2026-09-24):
# cluster hard on back block, drum hard on back strap and shimmed off front strap.
APINION_DRUM_LEN = RIG.DRUM_LEN
APINION_Z_FRONT = RIG.DRUM_FRONT_Z
APINION_Z_BACK = RIG.DRUM_BACK_Z
# Lift rod rides in the blocks' west bores (pp. 68-69, #7): eccentric collars
# push the follower pins up from below to swing the drum east into mesh.
PIVOT_SHAFT_Z0 = RIG.TORQUE_SHAFT_Z0
LIFT_ROD_Z0 = RIG.LIFT_ROD_Z0
BLOCK_X = PIVOT_X  # block origin on pivot bore (datum B)
BLOCK_FRONT_Z0 = RIG.FRONT_BLOCK_Z0  # 0.010-0.020 feeler off front strap
BLOCK_BACK_Z0 = RIG.BACK_BLOCK_Z0  # back stop reference (#837, #858)
# Front photo ch. 25 p. 68 (page002_img08) shows parked lever ~10 deg toward -X;
# engaged (page002_img07) swings to ~-72 deg toward +X.
LEVER_TILT_DEG = 10.0  # parked, from vertical toward machine -X
LEVER_LEN = LEVER_ROD_LEN  # 86 mm hub centre to tip (ch. 25 img07)
LEVER_Z = LIFT_ROD_Z0 + LEVER_HUB_LEN / 2.0 - LEVER_WALL_T
HANDLE_TILT_DEG = 65.0  # grip crossrod from vertical
ARBOR_Z0 = APINION_Z_FRONT - ARBOR_DRUM_STATION - ARBOR_HEAD_REAR_Z
HANDLE_Z = ARBOR_Z0 + ARBOR_HEAD_CENTER_Z  # integral head cross-hole axis
_HANDLE_C = math.cos(math.radians(HANDLE_TILT_DEG))
_HANDLE_S = math.sin(math.radians(HANDLE_TILT_DEG))
HANDLE_ROWS = [
    [_HANDLE_C, _HANDLE_S, 0.0],
    [-_HANDLE_S, _HANDLE_C, 0.0],
    [0.0, 0.0, 1.0],
]
# MHA-DT-22 grip bore and MHA-DT-15 rod both run along local +Y.
ARBOR_ROWS = HANDLE_ROWS
# MHA-DT-33 collar spring-pinned to MHA-DT-22 along local +Y (user ruling R1a, 2026-09-24).
ARBOR_COLLAR_Z0 = ARBOR_Z0 + ARBOR_PIN_Z - ARBOR_COLLAR_PIN_Z
ARBOR_COLLAR_Z = (ARBOR_COLLAR_Z0, ARBOR_COLLAR_Z0 + ARBOR_COLLAR_LEN)

# Worst-case drum axial coverage (user ruling P1-2, C7; bank preloaded south per
# user ruling 2026-10-20; #858): back end covers g19 full face, front end stays
# 1.0 mm south of g0 front face.
_G19_FACE_Z = (
    Z_DRUM0 + 19 * Z_PITCH - DRUM_FACE / 2.0,
    Z_DRUM0 + 19 * Z_PITCH + DRUM_FACE / 2.0,
)
APINION_BACK_WORST_Z = APINION_Z_BACK - sum(RIG.DRUM_BACK_ADVANCE_STACK.values())
J19_FULL_FACE_MARGIN = APINION_BACK_WORST_Z - _G19_FACE_Z[1]
APINION_FRONT_WORST_Z = APINION_Z_FRONT + sum(RIG.DRUM_FRONT_RETREAT_STACK.values())
G0_FRONT_WORST_Z = Z_DRUM0 - DRUM_FACE / 2.0 - sum(RIG.G0_FRONT_SOUTH_STACK.values())
J0_SLACK_WORST = (G0_FRONT_WORST_Z - 1.0) - APINION_FRONT_WORST_Z
# Parked lever Ø6 straight rod (ch. 25 img07) clearance to the Ø5/16 arbor or
# Ø15 collar where their Z bands overlap.
_LEV_T = math.radians(LEVER_TILT_DEG)
_LEV_U = (-math.sin(_LEV_T), math.cos(_LEV_T))  # positive tips machine -X
_LEV_REL = (APINION_X - LIFT_X, APINION_Y - LIFT_Y)  # root -> arbor axis
_LEV_FOOT = _LEV_REL[0] * _LEV_U[0] + _LEV_REL[1] * _LEV_U[1]
if 0.0 <= _LEV_FOOT <= LEVER_LEN:
    _LEV_STUB_D = abs(_LEV_REL[0] * _LEV_U[1] - _LEV_REL[1] * _LEV_U[0])
else:
    _end = min(max(_LEV_FOOT, 0.0), LEVER_LEN)
    _LEV_STUB_D = math.hypot(
        _LEV_REL[0] - _end * _LEV_U[0], _LEV_REL[1] - _end * _LEV_U[1]
    )
_LEV_ROD_Z = (LEVER_Z - LEVER_ROD_DIA / 2.0, LEVER_Z + LEVER_ROD_DIA / 2.0)
_ARBOR_DIA_AT_LEVER = (
    ARBOR_COLLAR_OD
    if _LEV_ROD_Z[0] < ARBOR_COLLAR_Z[1] + 0.25 and _LEV_ROD_Z[1] > ARBOR_COLLAR_Z[0] - 0.25
    else ARBOR_DIA
)

# --- pinion return spring (ch. 25, pp. 68-69; #158) --------------------------
# Phosphor-bronze leaf bolted east of the back strap (img01/img04/t00393),
# pushing the strap top west onto the parked cam collar against gravity. Placed
# Ry(180) so local +X runs machine -X (east); SPR_CREST_L is the contact face.
# Engaged overlap in rigid CAD is a documented simplification (#158); swing
# contact, preload, and root stress are checked analytically below.
SPRING_X = PIVOT_X + SPR_PIVOT_LX
STRAP_Z_INNER = RIG.STRAP_Z_INNER
SPRING_BLADE_INSET = RIG.SPRING_BLADE_INSET
SPRING_Z = RIG.SPRING_Z


def _spring_machine(local: tuple[float, float]) -> tuple[float, float]:
    return (SPRING_X - local[0], Y_BASE_TOP + local[1])


def _strap_frame(p: tuple[float, float], phi: float = 0.0) -> tuple[float, float]:
    """Return ``(station_along_strap, offset_east)`` of ``p`` with the strap
    swung ``phi`` CCW (toward mesh) about the pivot."""
    c, s = math.cos(phi), math.sin(phi)
    u = (_SPR_U[0] * c - _SPR_U[1] * s, _SPR_U[0] * s + _SPR_U[1] * c)
    n = (_SPR_N[0] * c - _SPR_N[1] * s, _SPR_N[0] * s + _SPR_N[1] * c)
    d = (p[0] - PIVOT_X, p[1] - PIVOT_Y)
    return (d[0] * u[0] + d[1] * u[1], d[0] * n[0] + d[1] * n[1])


SPRING_CREST = _spring_machine(SPR_CREST_L)  # parked contact, crest west face
SPRING_KINK_C = _spring_machine(SPR_KINK_C_L)  # crest centre
SPRING_KINK_START = _spring_machine(SPR_KINK_START_L)  # blade east face
SPRING_FLAT_TIP = _spring_machine(SPR_FLAT_TIP_L)  # flick east face
SPRING_BEND_EXIT = _spring_machine(SPR_BEND_EXIT_L)  # blade east face
SPRING_FOOT_TOP = Y_BASE_TOP + SPRING_T
SPRING_HOLE_X = SPRING_X - SPR_HOLE_X_L
SPRING_FOOT_END_X = SPRING_X - SPR_FOOT_END_L[0]  # east free end
SPRING_FOOT_TAN_X = SPRING_X - SPR_FOOT_TAN_L[0]  # bend tangent

# Spring foot pad aft limit at thinnest setting leaf (#859).
_SPR_PAD_Z_HI = RIG.SPRING_PAD_AFT_Z + (RIG.SPRING_PAD_LEAF - RIG.SPRING_PAD_GAP[0])

# --- cam engage path (ch. 25, page001_img01) ---------------------------------
_FPIN_S0 = STRAP_R_END - FPIN_SEAT  # 5.0 mm seat bottom from strap centreline
_FPIN_TIP_S = _FPIN_S0 + FPIN_LEN  # 20 mm dome end from centreline
_S_CAM = (_FPIN_C[0] - LIFT_X) / _SPR_N[0]  # 14.9 mm crossing at x = LIFT_X

# Cam Z stations (ruling (c) and user ruling P1-1): bare MHA-DT-23 collar with
# sub-flush #2-56 set screw; front collar flush with front strap outer face,
# back collar BACK_COLLAR_LEAF_F off back block (>= 2.75 mm collar each side).
_STRAP_MID_Z = tuple(
    z + s * STRAP_T / 2.0 for z, s in zip(STRAP_Z_INNER, (-1.0, 1.0), strict=True)
)  # -74.562, +78.088 (pinion_rig_layout)
CAM_PIN_STATION = (STRAP_T / 2.0, RIG.BACK_CAM_PIN_STATION)
CAM_Z0 = tuple(z - s for z, s in zip(_STRAP_MID_Z, CAM_PIN_STATION, strict=True))


# Parked cam gap (target 0.10..0.25 mm): use perpendicular distance to the
# leaning follower-pin line (a vertical gap at x = LIFT_X missed 0.009 mm
# interference downhill-west of the crossing).
_PARK_GAP = _pin_line_dist(LIFT_Y - CAM_ECC) - (FPIN_DIA + CAM_OD) / 2.0

# Engaged reachability: rotate follower pin CCW by _PHI_ENG about the pivot and
# check the ecc-up collar surface clears at least 0.25 mm past first contact.
_ENG_C, _ENG_S = math.cos(_PHI_ENG), math.sin(_PHI_ENG)
_FPIN_C_ENG = (
    PIVOT_X + (_FPIN_C[0] - PIVOT_X) * _ENG_C - (_FPIN_C[1] - PIVOT_Y) * _ENG_S,
    PIVOT_Y + (_FPIN_C[0] - PIVOT_X) * _ENG_S + (_FPIN_C[1] - PIVOT_Y) * _ENG_C,
)
_N_ENG = (
    _SPR_N[0] * _ENG_C - _SPR_N[1] * _ENG_S,
    _SPR_N[0] * _ENG_S + _SPR_N[1] * _ENG_C,
)
_S_CAM_ENG = (_FPIN_C_ENG[0] - LIFT_X) / _N_ENG[0]
_D_ENG = _pin_line_dist(LIFT_Y + CAM_ECC, c=_FPIN_C_ENG, n=_N_ENG)


# Solve engaged lever angle by bisecting eccentric-cam contact (~-81.9 deg cam
# rotation -> ~-71.9 deg lever tilt; ch. 25 front photos show +10 / -76 deg).
def _engaged_cam_gap(rotation_deg: float) -> float:
    a = math.radians(rotation_deg)
    cam_centre = (
        LIFT_X + CAM_ECC * math.sin(a),
        LIFT_Y - CAM_ECC * math.cos(a),
    )
    dx = cam_centre[0] - _FPIN_C_ENG[0]
    dy = cam_centre[1] - _FPIN_C_ENG[1]
    axis_distance = abs(dx * (-_N_ENG[1]) - dy * (-_N_ENG[0]))
    return axis_distance - (FPIN_DIA + CAM_OD) / 2.0


CAM_ROT_BRACKET = (-180.0, 0.0)  # down/up search interval for the engaged root
_CAM_ROT_LO, _CAM_ROT_HI = CAM_ROT_BRACKET
for _ in range(60):
    _cam_mid = (_CAM_ROT_LO + _CAM_ROT_HI) / 2.0
    if _engaged_cam_gap(_cam_mid) > 0.0:
        _CAM_ROT_HI = _cam_mid
    else:
        _CAM_ROT_LO = _cam_mid
CAM_ENGAGE_ROTATION_DEG = (_CAM_ROT_LO + _CAM_ROT_HI) / 2.0
LEVER_ENGAGED_TILT_DEG = LEVER_TILT_DEG + CAM_ENGAGE_ROTATION_DEG


# Bare cam collar full-rotation sweep radius against base, pivot shaft, and
# return spring (0.25 mm floor including formed profile and #4 hole float).
_CAM_SWEEP_R = CAM_ECC + CAM_OD / 2.0  # 9.3 mm
SPRING_WEST_SHIFT_STACK = {
    "MHA-DT-24 formed profile band": SPR_FORMED_BAND,
    # The thinnest screw, its class 2A minimum major (owner ruling 2026-11-29),
    # in the hole drilled to the DRILLED HOLES row's largest.
    "#4 screw float in the pad's clearance hole": shank_float_max_mm(
        blind_cut_dia_mm(SPR_HOLE_SPEC) + drilled_oversize_mm(unit=SPR_UNIT),
        FSCREW_THREAD,
    ),
}
_SPR_WEST_X = max(
    SPRING_FOOT_TAN_X,  # foot up to bend
    SPRING_BEND_EXIT[0] + SPRING_T,  # bend and blade root
    SPRING_KINK_START[0] + SPRING_T,  # blade top
    SPRING_KINK_C[0] + SPR_R_KINK + SPRING_T,  # crest outer arc
    SPRING_FLAT_TIP[0] + SPRING_T,  # flick
)
SPRING_TO_LIFT_ROD = (
    LIFT_X
    - max(3.175, _CAM_SWEEP_R)
    - _SPR_WEST_X
    - sum(SPRING_WEST_SHIFT_STACK.values())
)

# --- return spring across the engage swing (analytic, #158) ------------------
# Gravity moments of the swing cluster about the pivot (parked, engaged) in
# N.mm, both acting into mesh. Measured with diagnostics/collect_dt_swing_gravity.py
# on farm run 20261221T031746564Z-22fc8e6ae9c842dc844ab15def567055 (4c6849d9c0,
# #4713: MHA-DT-22's back end domed and cut to fit at the back strap) using
# hybrid volumes (mesh for drum/brackets, analytic for the other five; brass
# 8500 nominal / 8800 corner, steel 7800 kg/m^3). Update SWING_GRAVITY_BASIS and
# SWING_GRAVITY_FINGERPRINT together (DEVELOPING.md).
SWING_GRAVITY_NMM = (14.77418948935755, 25.131484667298867)
SWING_GRAVITY_CORNER_NMM = (15.078899052473256, 25.64376187117141)
# Frozen calibration basis: part -> (count, volume mm^3, density kg/m^3).
SWING_GRAVITY_BASIS = {
    "dt-alignment-pinion": (1, 26128.94294339178, 8500.0),
    "dt-pinion-arbor": (1, 12789.084339601684, 7800.0),
    "dt-pinion-pivot-shaft": (1, 6219.3351191767015, 7800.0),
    "dt-pinion-bracket": (2, 4642.1329136524455, 7800.0),
    "dt-pinion-arbor-collar": (1, 2113.391953300099, 7800.0),
    "dt-pinion-handle": (1, 2059.2591950522306, 7800.0),
    "dt-pinion-cam-pin": (2, 253.48251121232033, 7800.0),
}
SWING_GRAVITY_MASS_G = 479.2799663823401
# Frozen governing dimensions of the native-STL calibration (kept independent
# of live config so support-layout tests flag drift).
SWING_GRAVITY_FINGERPRINT = {
    "dt-alignment-pinion": {
        "TEETH": 32,
        "DIAMETRAL_PITCH": 48.0,
        "PRESSURE_ANGLE_DEG": 20.0,
        "FACE_WIDTH": 153.924,
        "BORE_DIA": 7.9375,
        "CUTTER_REFERENCE_TEETH": 26,
        "CUTTER_RADIAL_TRANSLATION_MM": 1.5874999999999986,
        "PITCH_TOOTH_THICKNESS_MM": 0.8293770709126581,
        "SUPPORT_OUTSIDE_DIA_MM": 17.979877681931494,
        "OUTSIDE_DIA": 17.6276,
        "WHOLE_DEPTH": 1.0085916666666686,
        "MAX_CUT_DEPTH_MM": 1.0099012137912888,
        "BASE_TANGENT_SPAN": 4.141050235926491,
        "ROOT_MIN_DIA_MM": 15.607797572417423,
        "ROOT_MAX_DIA_MM": 15.610416666666664,
    },
    "dt-pinion-bracket": {
        "WIDTH": 15.0,
        "C2C": 28.0,
        "THICKNESS": 9.144,
        "PIVOT_BORE": 6.3754,
        "ARBOR_BORE": 7.9375,
        "PIN_BORE": 3.9878,
        "PIN_SEAT": 4.064,
        "PIN_DROP": -7.0,
        "CROSS_HOLE_CZ": 4.572,
    },
}
# Strip thickness/width corners (#859 ruling 1): soft = thin/narrow, stiff = thick.
_SPR_T_LO, _SPR_T_HI = (SPRING_T + _d for _d in deviations(SPRING_T_BAND))
_SPR_W_LO = SPRING_W + printed_deviations(SPRING_W, SPRING_W_PLACES, unit=SPRING_UNIT)[0]
_SPR_STEPS = 1 + math.ceil(math.degrees(_PHI_ENG) / 0.25)
_SPR_BLADE_SAMPLES = 16
_SPR_CREST_OUTER_R = SPR_R_KINK + SPRING_T  # crest contact-face radius
_spr_blade = (
    SPRING_KINK_START[0] - SPRING_BEND_EXIT[0],
    SPRING_KINK_START[1] - SPRING_BEND_EXIT[1],
)
_spr_len = math.hypot(*_spr_blade)
_SPR_WEST = (_spr_blade[1] / _spr_len, -_spr_blade[0] / _spr_len)  # blade normal
_spr_deflection: list[float] = []
_spr_station: list[float] = []
for _i in range(_SPR_STEPS):
    _phi = _PHI_ENG * _i / (_SPR_STEPS - 1)
    # Contact normal must stay on the crest arc and the straight strap flank.
    _t, _n = _strap_frame(SPRING_KINK_C, _phi)
    _n -= _SPR_CREST_OUTER_R
    _toward = math.atan2(
        -(_SPR_N[0] * math.sin(_phi) + _SPR_N[1] * math.cos(_phi)),
        -(_SPR_N[0] * math.cos(_phi) - _SPR_N[1] * math.sin(_phi)),
    )
    _from = math.atan2(_SPR_WEST[1], _SPR_WEST[0])
    _sweep = (_toward - _from + math.pi) % (2.0 * math.pi) - math.pi
    if not -1e-9 <= _sweep <= math.radians(SPR_KINK_DEG) + 1e-9:
        raise AssertionError(f"spring contact runs off the crest arc at {_phi:.4f}")
    if not 1.0 <= _t <= STRAP_C2C - 1.0:
        raise AssertionError(f"spring contact leaves the straight flank at {_phi:.4f}")
    # Verify neither blade face nor flick tip contacts the flank ahead of the crest.
    for _k in range(_SPR_BLADE_SAMPLES + 1):
        _f = _k / _SPR_BLADE_SAMPLES
        _p = (
            SPRING_BEND_EXIT[0] + _f * _spr_blade[0] + SPRING_T * _SPR_WEST[0],
            SPRING_BEND_EXIT[1] + _f * _spr_blade[1] + SPRING_T * _SPR_WEST[1],
        )
        if _strap_frame(_p, _phi)[1] < _n - 1e-6:
            raise AssertionError("spring blade crosses the flank below the crest")
    if _strap_frame(SPRING_FLAT_TIP, _phi)[1] - SPRING_T < _n - 1e-6:
        raise AssertionError("spring flick tip crosses the flank above the crest")
    _spr_deflection.append(SPR_PRESET + SPR_PARKED_AIR - (_n - STRAP_R_END))
    _spr_station.append(_t)
SPRING_DEFLECTION = (_spr_deflection[0], _spr_deflection[-1])  # parked, engaged
# Gates on the nominal leaf (Main, 2026-12-20, #4712): the fitter sets the
# preset by hand at assembly (MHA-DT-00 check 7A), so the leaf must hold the
# cam pins on their cams (spring moment over gravity) and stay under yield at
# full swing as drawn.  The 32 formed-profile sign corners (FootLen, BendR,
# FreeKinkH, FreeKinkV, KinkR; #859) across thin/narrow (preload) and thick
# (stress) stock limits are reported as information: the fit-up absorbs them.
_SPR_FREE_NOM = spr_formed_contact()
_SPR_SWING_DEFLECTION = SPRING_DEFLECTION[1] - SPRING_DEFLECTION[0]
_SPR_SWING_STATION = _spr_station[-1] - _spr_station[0]


def _spring_corner(deviations: dict[str, float], thick: float):
    """Return ``((parked_defl, engaged_defl), arm, (parked_t, engaged_t))``."""
    penetration, arm, station = spr_formed_contact(deviations, thick)
    parked = SPRING_DEFLECTION[0] + penetration - _SPR_FREE_NOM[0]
    station_p = _spr_station[0] + station - _SPR_FREE_NOM[2]
    engaged = parked + _SPR_SWING_DEFLECTION * station_p / _spr_station[0]
    return (
        (parked, engaged),
        SPR_BLADE_ARM + arm - _SPR_FREE_NOM[1],
        (station_p, station_p + _SPR_SWING_STATION),
    )


SPRING_PRELOAD_RATIO = tuple(
    spr_contact_force(_d) * _t / _m
    for _d, _t, _m in zip(
        SPRING_DEFLECTION,
        (_spr_station[0], _spr_station[-1]),
        SWING_GRAVITY_NMM,
        strict=True,
    )
)  # parked, engaged: nominal spring-to-gravity moment ratio
SPRING_STRESS_SF = SPR_YIELD_MPA / spr_root_stress(SPRING_DEFLECTION[1])
_spr_ratios = []
for _dev in SPR_FORMED_CORNERS:
    _defl, _arm, _stations = _spring_corner(_dev, _SPR_T_LO)
    _spr_ratios.append(
        tuple(
            spr_contact_force(_d, _SPR_T_LO, _SPR_W_LO, _arm) * _t / _m
            for _d, _t, _m in zip(_defl, _stations, SWING_GRAVITY_CORNER_NMM, strict=True)
        )
    )
SPRING_PRELOAD_RATIO_WORST = tuple(
    min(_r[_k] for _r in _spr_ratios) for _k in range(2)
)  # information: the soft corner before fit-up
SPRING_STRESS_SF_WORST = min(
    SPR_YIELD_MPA / spr_root_stress(_defl[1], _SPR_T_HI, _arm)
    for _defl, _arm, _ in (
        _spring_corner(_dev, _SPR_T_HI) for _dev in SPR_FORMED_CORNERS
    )
)  # information: the stiff corner before fit-up

# --- full-rotation clearance envelopes ---------------------------------------
# Sweep envelopes for the rotating grip crossrod and lift lever against nearby
# drive-train bodies (interference checks cover the parked pose only).
_GRIP_ROD_Z = (
    HANDLE_Z - HANDLE_ROD_DIA / 2.0,
    HANDLE_Z + HANDLE_ROD_DIA / 2.0,
)
_GRIP_HEAD_Z = (
    ARBOR_Z0 + ARBOR_HEAD_FRONT_Z - ARBOR_HEAD_CAP_SAG,
    ARBOR_Z0 + ARBOR_NECK_END_Z,
)
_SWING_RIG_BANDS = (
    (
        LEVER_Z - LEVER_HUB_LEN / 2.0 - LEVER_CAP_SAG,
        LEVER_Z + LEVER_HUB_LEN / 2.0,
        "lever hub",
    ),
    (BLOCK_FRONT_Z0, BLOCK_FRONT_Z0 + BLOCK_DEPTH, "front pivot block"),
    (LIFT_ROD_Z0, LIFT_ROD_Z0 + RIG.LIFT_ROD_LEN, "lift rod"),
    (PIVOT_SHAFT_Z0, PIVOT_SHAFT_Z0 + RIG.TORQUE_SHAFT_LEN, "pivot shaft"),
    (RIG.STRAP_Z_OUTER[0], RIG.STRAP_Z_INNER[0], "front strap"),
)
CRANK_SPROCKET_TIP_DIA = REMOVABLE.outside_dia(REMOVABLE.CRANK_TEETH)
CRANK_COLUMN_BANDS = (
    (
        seat_geometry.BAND_FRONT_Z,
        seat_geometry.SEAT_FACE_Z,
        CRANK_SPROCKET_TIP_DIA,
        "crank chain wheel",
    ),
    (seat_geometry.SEAT_FACE_Z, CRANK_COLLAR_Z1, SPIGOT_DIA, "crank seat spigot"),
)

# MHA-DT-32 handle pivot screw (ch. 11 p. 14; user ruling 2026-09-29): tip
# filed flush with the arm inboard face (placed in INSTALLED configuration).
HANDLE_SCREW_Z0 = CRANK_ARM_Z0 - HANDLE_SCREW_SEAT_STATION  # slotted head face
HANDLE_SCREW_TIP_Z = CRANK_ARM_Z0 + HANDLE_SCREW_INSTALLED_THREAD
# MHA-DT-40, the steel cup epoxied in the handle's end with its rim flush with
# the oak's end face (owner ruling 2026-12-20, #4694): its bottom face, in the
# handle's frame, the cup's length in from that end.
HANDLE_CUP_Z0 = CRANK_ARM_Z0 - (HANDLE_BASIC_LENGTH - HANDLE_CUP_LENGTH)

_LEV_Z = _LEV_ROD_Z  # rod plane through the throw

# Worst-case axial travel stacks feeding RIG_MARGINS (#858).
def _upper(value: float, places: int) -> float:
    return printed_deviations(value, places)[1]


def _lower(value: float, places: int) -> float:
    return -printed_deviations(value, places)[0]


ARBOR_SOUTH_TRAVEL_STACK = {
    **RIG.DRUM_BACK_ADVANCE_STACK,
    "MHA-DT-01 drum length .XX (longest)": printed_deviations(
        RIG.DRUM_LEN, RIG.DRUM_LEN_PLACES, unit=RIG.DRUM_LEN_UNIT
    )[1],
    "MHA-DT-22 drum station .X (deepest)": ARBOR_DRUM_STATION_BAND,
}
ARBOR_NORTH_TRAVEL_STACK = {
    **RIG.DRUM_FRONT_RETREAT_STACK,
    "MHA-DT-22 drum station .X (shallowest)": ARBOR_DRUM_STATION_BAND,
}


LEVER_SOUTH_TRAVEL_STACK = RIG.LEVER_SOUTH_TRAVEL_STACK
LEVER_NORTH_TRAVEL_STACK = RIG.LEVER_NORTH_TRAVEL_STACK
SHAFT_FRONT_SOUTH_TRAVEL_STACK = RIG.SHAFT_FRONT_SOUTH_TRAVEL_STACK
GRIP_ROD_SOUTH_TRAVEL_STACK = {
    **ARBOR_SOUTH_TRAVEL_STACK,
    # Crossrod locates from head rear face via CrossHoleFromHeadRear (#2106).
    "MHA-DT-22 cross-hole station .XX": ARBOR_CROSS_HOLE_STATION_BAND,
    "MHA-DT-15 crossrod dia, half": HANDLE_ROD_DIA_BAND[0] / 2.0,
}
GRIP_HEAD_SOUTH_TRAVEL_STACK = {
    **ARBOR_SOUTH_TRAVEL_STACK,
    "MHA-DT-22 head length .X": printed_deviations(
        ARBOR_HEAD_LEN, ARBOR_HEAD_LEN_PLACES, unit=ARBOR_UNIT
    )[1],
    "MHA-DT-22 front crown sag .X": printed_deviations(
        ARBOR_HEAD_CAP_SAG, ARBOR_HEAD_CAP_SAG_PLACES, unit=ARBOR_UNIT
    )[1],
}
GRIP_HEAD_NORTH_TRAVEL_STACK = {
    **ARBOR_NORTH_TRAVEL_STACK,
    "MHA-DT-22 neck length .XX": printed_deviations(
        ARBOR_NECK_LEN, ARBOR_NECK_LEN_PLACES, unit=ARBOR_UNIT
    )[1],
}
DRUM_TIP_TO_END_DISC_STACK = {
    "MHA-DT-01 critical tip, half": (
        _ALIGNMENT_PINION.outside_dia_limits_mm()[1] / 2.0 - TIP_APINION
    ),
    "end disc dia, general band, half": printed_deviations(
        END_DISC_DIA, END_DISC_OD_PLACES, unit=END_DISC_UNIT
    )[1]
    / 2.0,
}


# Axial stack moving the return-spring strip south toward gear j = 19.
SPRING_TO_J19_STACK = {
    "rig-set D, thinnest setting": RIG.RIG_SET_LEAF_D - RIG.RIG_SET_D_GAP[0],
    "MHA-DT-14 strap thickness .XX, thinnest": -printed_deviations(
        STRAP_T, STRAP_T_PLACES, unit=STRAP_UNIT
    )[0],
    "spring pad leaf, thickest of its range": (
        RIG.SPRING_PAD_GAP[1] - RIG.SPRING_PAD_LEAF
    ),
    "MHA-DT-24 strip width .XX, widest": printed_deviations(
        SPRING_W, SPRING_W_PLACES, unit=SPRING_UNIT
    )[1],
}


def _worst(nominal: float, *stacks: dict[str, float]) -> float:
    return nominal - sum(sum(stack.values()) for stack in stacks)


# Rig-scope worst-case margins: name -> (worst, floor). Rows outside
# OWNER_RANGED_RIG_MARGINS keep RIG_MARGIN_SPARE above floor (#858); owner-ranged
# rows keep their floors directly (owner ruling 2026-11-24, audit part 2 C7).
RIG_MARGINS = {
    "j = 19 past its full face (bank preloaded south)": (J19_FULL_FACE_MARGIN, 0.0),
    "j = 0 drum overhang slack (rig and bank terms)": (J0_SLACK_WORST, 0.0),
    "torque shaft bearing in the front block": (
        sum(RIG.TORQUE_SHAFT_BEARING_STACK.values()),
        RIG.FRONT_BLOCK_MIN_BEARING,
    ),
    "torque shaft bearing in the back block": (
        sum(RIG.TORQUE_SHAFT_BACK_BEARING_STACK.values()),
        RIG.BACK_BLOCK_MIN_BEARING,
    ),
    "lift rod seat past the front block": (
        sum(RIG.LIFT_ROD_SEAT_STACK.values()),
        RIG.LEVER_SEAT_MIN,
    ),
    "drum end play": (ARBOR_DRUM_TOTAL_AIR()[0], ARBOR_MIN_END_PLAY),
    "MHA-DT-22 journal land over its strap": (
        min(min(stop.values()) for stop in ARBOR_LAND_MARGINS_AT_STOPS.values()),
        ARBOR_MIN_LAND_OVER_STRAP,
    ),
    "MHA-DT-17 end play between its collars": (RIG.LIFT_ROD_END_PLAY_MIN, 0.0),
    "spring blade on the back strap flank": (
        RIG.SPRING_BLADE_ON_FLANK_WORST,
        RIG.SPRING_BLADE_MIN_ON_FLANK,
    ),
    "spring foot pad to the back block": (
        RIG.SPRING_PAD_TO_BLOCK_WORST,
        RIG.SPRING_PAD_MIN_AIR,
    ),
    "spring strip to gear j = 19": (
        _worst(SPRING_Z - SPRING_W / 2.0 - RIG.G19_BACK_FACE_Z, SPRING_TO_J19_STACK),
        0.25,
    ),
    # Axial to crank sprocket plate; collar/spigot behind it clear radially (CRANK_COLUMN_BANDS).
    "grip crossrod to the crank chain wheel": (
        _worst(_GRIP_ROD_Z[0] - seat_geometry.SEAT_FACE_Z, GRIP_ROD_SOUTH_TRAVEL_STACK),
        0.25,
    ),
    "grip head to the crank arm": (
        _worst(
            _GRIP_HEAD_Z[0] - (CRANK_ARM_Z0 + ARM_THICKNESS),
            GRIP_HEAD_SOUTH_TRAVEL_STACK,
        ),
        0.25,
    ),
    "lever throw plane to the grip head": (
        _worst(
            _LEV_Z[0] - _GRIP_HEAD_Z[1],
            LEVER_SOUTH_TRAVEL_STACK,
            GRIP_HEAD_NORTH_TRAVEL_STACK,
        ),
        0.25,
    ),
    "lever throw plane to the torque shaft's front end": (
        _worst(
            PIVOT_SHAFT_Z0 - _LEV_Z[1],
            LEVER_NORTH_TRAVEL_STACK,
            SHAFT_FRONT_SOUTH_TRAVEL_STACK,
        ),
        0.25,
    ),
    "engaged drum tips to the south end disc": (
        _worst(
            ENGAGED_C2C - TIP_APINION - END_DISC_DIA / 2.0,
            DRUM_TIP_TO_END_DISC_STACK,
        ),
        0.25,
    ),
}
OWNER_RANGED_RIG_MARGINS = frozenset(
    {
        "j = 19 past its full face (bank preloaded south)",
        "lift rod seat past the front block",
        "drum end play",
        "MHA-DT-17 end play between its collars",
        "spring foot pad to the back block",
    }
)
_THIN = {
    name: (value, floor)
    for name, (value, floor) in RIG_MARGINS.items()
    if value
    < floor + (0.0 if name in OWNER_RANGED_RIG_MARGINS else RIG.RIG_MARGIN_SPARE) - 1e-9
}


def rig_margin_lines() -> list[str]:
    """Format RIG_MARGINS rows (worst, floor, spare) for the build log."""
    return [
        f"{name}: worst {value:.3f}, floor {floor:g}, "
        + (
            f"over floor {value - floor:+.3f} (owner range)"
            if name in OWNER_RANGED_RIG_MARGINS
            else f"spare {value - floor - RIG.RIG_MARGIN_SPARE:+.3f}"
        )
        for name, (value, floor) in RIG_MARGINS.items()
    ]


# --- pinion rig fasteners ----------------------------------------------------
BLOCK_TOP_Y = PIVOT_Y + (BLOCK_HEIGHT - BLOCK_BORE_UP)
_require_clearance_size("pinion block", BSCREW_THREAD, BLOCK_SCREW_HOLE_SPEC)
_require_tapped_thread(
    "pinion block base seat",
    BSCREW_THREAD,
    BASE_BLOCK_SEAT_SPEC,
    kind="tapped_bottoming",
)
_BLOCK_SCREW_ENGAGEMENT = BSCREW_SHANK_LEN - BLOCK_HEIGHT
BLOCK_SCREW_BASE_FITS = tuple(
    require_through_seat_fit(
        "pinion block",
        BASE_BLOCK_SEAT_SPEC,
        through_seat_material(BASE_BLOCK_SEAT_SPEC, xz),
        insertion_min_mm=BSCREW_SHANK_LEN - BLOCK_HEIGHT - BLOCK_HEIGHT_BAND,
        insertion_max_mm=BSCREW_SHANK_LEN - BLOCK_HEIGHT + BLOCK_HEIGHT_BAND,
        tip_loss_mm=BSCREW_TIP_INCOMPLETE,
        full_thread_start_mm=max(
            0.0, BSCREW_FULL_THREAD_START - (BLOCK_HEIGHT - BLOCK_HEIGHT_BAND),
        ),
    )
    for xz in BASE_BLOCK_XZ
)
_BLOCK_SCREW_XZ = tuple(
    (BLOCK_X + sx, z0 + BLOCK_DEPTH / 2.0)
    for z0 in (BLOCK_FRONT_Z0, BLOCK_BACK_Z0)
    # East screw (-X) first to keep instance order consistent.
    for sx in (-BLOCK_SCREW_HALF, BLOCK_SCREW_HALF)
)
# Plan-view clearance sweep of the swinging plate against all base-fixed
# occupants (2.0 mm floor; conservative across all heights).
SWING_SEAT_RUNNING_CLEARANCE = 2.0
SWING_COARSE = 10
_SWING_REACH = max(math.hypot(x, z) for x, z in _PLATFORM_VERTICES)


def _plan_box(x0: float, x1: float, z0: float, z1: float) -> tuple[Plan, ...]:
    return ((x0, z0), (x1, z0), (x1, z1), (x0, z1))


_SPRING_PLAN_X = tuple(
    SPRING_X - local[0]
    for local in (
        SPR_FOOT_END_L,
        SPR_FOOT_TAN_L,
        SPR_BEND_EXIT_L,
        SPR_KINK_START_L,
        SPR_KINK_C_L,
        SPR_CREST_L,
        SPR_FLAT_TIP_L,
    )
)
_SPRING_Z_BAND = (
    RIG.SPRING_PAD_AFT_Z - max(RIG.SPRING_PAD_WIDTH, SPRING_W),
    RIG.SPRING_PAD_AFT_Z,
)
_PIVOT_BLOCK_X = (PIVOT_X - BLOCK_EAST, PIVOT_X - BLOCK_EAST + BLOCK_WIDTH)
SWING_FOOTPRINTS: dict[str, tuple[Plan, ...]] = {
    "rocker-arm support": _plan_box(
        _SUPPORT_X - _SUPPORT_FOOT_HALF_X,
        _SUPPORT_X + _SUPPORT_FOOT_HALF_X,
        _SUPPORT_Z - _SUPPORT_FOOT_HALF_Z,
        _SUPPORT_Z + _SUPPORT_FOOT_HALF_Z,
    ),
    "front pivot block": _plan_box(
        *_PIVOT_BLOCK_X, BLOCK_FRONT_Z0, BLOCK_FRONT_Z0 + BLOCK_DEPTH
    ),
    "back pivot block": _plan_box(*_PIVOT_BLOCK_X, BLOCK_BACK_Z0, BLOCK_BACK_Z0 + BLOCK_DEPTH),
    "pinion spring": _plan_box(
        min(_SPRING_PLAN_X) - SPRING_T,
        max(_SPRING_PLAN_X) + SPRING_T,
        *_SPRING_Z_BAND,
    ),
    "nameplate": tuple(
        (corner[0], corner[2])
        for corner in (
            nameplate_mount_point((u, v, 0.0))
            for u, v in (
                (0.0, 0.0),
                (NAMEPLATE_WIDTH, 0.0),
                (NAMEPLATE_WIDTH, NAMEPLATE_HEIGHT),
                (0.0, NAMEPLATE_HEIGHT),
            )
        )
    ),
    "serial stamp": _plan_box(
        BASE_SERIAL_XZ[0] - BASE_SERIAL_HEIGHT / 2.0,
        BASE_SERIAL_XZ[0] + BASE_SERIAL_HEIGHT / 2.0,
        BASE_SERIAL_XZ[1] - BASE_SERIAL_HEIGHT / 2.0,
        BASE_SERIAL_XZ[1] + BASE_SERIAL_HEIGHT / 2.0,
    ),
}
SWING_ROUND_OCCUPANTS: dict[str, tuple[Plan, float]] = {
    f"column socket {i}": (xz, COLUMN_SOCKET_DIAMETER / 2.0)
    for i, xz in enumerate(BASE_COLUMN_SOCKET_XZ)
}
# Verified to contain each occupant's base fastener seats.
SWING_OCCUPANT_SEATS: dict[str, tuple[Plan, ...]] = {
    "rocker-arm support": tuple(BASE_HOLE_XZ),
    "front pivot block": tuple(
        xz for xz in BASE_BLOCK_XZ if BLOCK_FRONT_Z0 <= xz[1] <= BLOCK_FRONT_Z0 + BLOCK_DEPTH
    ),
    "back pivot block": tuple(
        xz for xz in BASE_BLOCK_XZ if BLOCK_BACK_Z0 <= xz[1] <= BLOCK_BACK_Z0 + BLOCK_DEPTH
    ),
    "pinion spring": tuple(BASE_FOOT_XZ),
    "nameplate": tuple(BASE_NAMEPLATE_XZ),
    "serial stamp": (BASE_SERIAL_XZ,),
}


def swing_occupant_clearances(
    footprints: dict[str, tuple[Plan, ...]],
    round_occupants: dict[str, tuple[Plan, float]],
) -> dict[str, tuple[float, float]]:
    """Minimum plan clearance ``(gap_mm, swing_deg)`` from the swinging plate
    to each base occupant over SWING_ANGLES.

    Evaluates every ``SWING_COARSE``-th sample first and refines intervals whose
    Lipschitz lower bound ``(g(a) + g(b) - reach * (b - a)) / 2`` can undercut
    the current minimum."""

    def gap_at(name: str, k: int) -> float:
        swing = SWING_ANGLES[k]
        if name in footprints:
            return _plan_gap_polygons(plate_vertices_machine(swing), footprints[name])
        xz, radius = round_occupants[name]
        return _plan_gap_to_plate(xz, swing) - radius

    reach = _SWING_REACH * math.radians(SWING_ANGLES[1] - SWING_ANGLES[0])
    coarse = list(range(0, len(SWING_ANGLES), SWING_COARSE))
    if coarse[-1] != len(SWING_ANGLES) - 1:
        coarse.append(len(SWING_ANGLES) - 1)
    worst: dict[str, tuple[float, float]] = {}
    for name in (*footprints, *round_occupants):
        gaps = {k: gap_at(name, k) for k in coarse}
        least = min(gaps.values())
        for a, b in zip(coarse, coarse[1:]):
            if (gaps[a] + gaps[b] - reach * (b - a)) / 2.0 >= least:
                continue
            for k in range(a + 1, b):
                gaps[k] = gap_at(name, k)
                least = min(least, gaps[k])
        k = min(sorted(gaps), key=gaps.__getitem__)
        worst[name] = (gaps[k], SWING_ANGLES[k])
    return worst


def require_swing_clearance(
    footprints: dict[str, tuple[Plan, ...]],
    round_occupants: dict[str, tuple[Plan, float]],
) -> dict[str, tuple[float, float]]:
    """Run ``swing_occupant_clearances`` and raise below SWING_SEAT_RUNNING_CLEARANCE."""
    worst = swing_occupant_clearances(footprints, round_occupants)
    for name, (gap, swing) in worst.items():
        if gap < SWING_SEAT_RUNNING_CLEARANCE:
            raise AssertionError(
                f"swing plate within {gap:.3f} of the {name} at swing {swing:.3f} "
                f"deg (needs >= {SWING_SEAT_RUNNING_CLEARANCE})"
            )
    return worst


SWING_OCCUPANT_CLEARANCE = require_swing_clearance(SWING_FOOTPRINTS, SWING_ROUND_OCCUPANTS)
SWING_NEAREST_OCCUPANT: tuple[float, str] = min(
    (gap, name) for name, (gap, _swing) in SWING_OCCUPANT_CLEARANCE.items()
)


# Plan-view clearance sweep for bodies overhanging the swinging plate (#2616):
# crank column, arm/handle sweep, 64T, and 20 cone gears vs base occupants.
def _swung(point: Plan, swing_deg: float) -> Plan:
    """Rotate engaged machine plan ``point`` by ``swing_deg`` about the pivot."""
    angle = math.radians(swing_deg)
    c, s = math.cos(angle), math.sin(angle)
    dx, dz = point[0] - _PPIVOT[0], point[1] - _PPIVOT[2]
    return (_PPIVOT[0] + dx * c + dz * s, _PPIVOT[2] - dx * s + dz * c)


def _crank_section(z0: float, z1: float, radius: float) -> tuple[Plan, ...]:
    return _plan_box(X_CRANK - radius, X_CRANK + radius, z0, z1)


_CONE_AXIS_U = tuple(
    (b - a) / math.dist(cone_seat(0), cone_seat(19))
    for a, b in zip(cone_seat(0), cone_seat(19))
)


def _cone_axis_section(centre: Plan, face: float, radius: float) -> tuple[Plan, ...]:
    ux, uz = _CONE_AXIS_U
    return tuple(
        (
            centre[0] + ux * along * face / 2.0 - uz * across * radius,
            centre[1] + uz * along * face / 2.0 + ux * across * radius,
        )
        for along, across in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    )


_GEAR64_PLAN = cone_station(GEAR64_CENTRE_STATION)
_ARM_SWEEP_R = ARM_C2C + max(
    ARM_END_RADIUS + printed_deviations(ARM_END_RADIUS, 2, unit=ARM_UNIT)[1],
    HANDLE_MAX_DIA / 2.0,
)
SWING_RIDERS: dict[str, tuple[Plan, ...]] = {
    "post crank boss": _crank_section(
        _POST_BOSS_SOUTH, _POST_BOSS_NORTH, POST_CRANK_BOSS_DIA / 2.0
    ),
    **{
        what: _crank_section(lo, hi, dia / 2.0)
        for lo, hi, dia, what in CRANK_COLUMN_BANDS
    },
    "crank hub": _crank_section(CRANK_HUB_Z0, CRANK_HUB_REAR_Z, HUB_BARREL_DIA / 2.0),
    "crank pinion": _crank_section(_PINION_SOUTH, _PINION_NORTH, _PINION_TIP_R_MAX),
    "crank arm and handle sweep": _crank_section(
        CRANK_ARM_Z0 - HANDLE_BASIC_LENGTH,
        CRANK_ARM_ORIGIN_Z,
        _ARM_SWEEP_R,
    ),
    "64T gear": _cone_axis_section(
        (_GEAR64_PLAN[0], _GEAR64_PLAN[2]), GEAR64_FACE, _GEAR64_TIP_R
    ),
    **{
        f"cone gear {j}": _cone_axis_section(
            cone_seat(j), CONE_FACE, _cone_tip_radius_max(120 - 6 * j)
        )
        for j in range(20)
    },
}


def swing_rider_clearances(
    riders: dict[str, tuple[Plan, ...]],
    footprints: dict[str, tuple[Plan, ...]],
    round_occupants: dict[str, tuple[Plan, float]],
) -> dict[tuple[str, str], tuple[float, float]]:
    """Minimum plan clearance ``(gap_mm, swing_deg)`` for every ``(rider, occupant)``
    pair over SWING_ANGLES, using coarse sampling plus Lipschitz refinement."""
    step = math.radians(SWING_ANGLES[1] - SWING_ANGLES[0])
    coarse = list(range(0, len(SWING_ANGLES), SWING_COARSE))
    if coarse[-1] != len(SWING_ANGLES) - 1:
        coarse.append(len(SWING_ANGLES) - 1)
    worst: dict[tuple[str, str], tuple[float, float]] = {}
    for rider, section in riders.items():
        reach = step * max(math.dist(p, (_PPIVOT[0], _PPIVOT[2])) for p in section)
        polys: dict[int, tuple[Plan, ...]] = {}
        for name in (*footprints, *round_occupants):

            def gap_at(k: int) -> float:
                if k not in polys:
                    polys[k] = tuple(
                        _swung(point, SWING_ANGLES[k]) for point in section
                    )
                poly = polys[k]
                if name in footprints:
                    return _plan_gap_polygons(poly, footprints[name])
                xz, radius = round_occupants[name]
                nearest = min(_point_segment_gap(xz, a, b) for a, b in _edges(poly))
                return (-nearest if _point_in_polygon(xz, poly) else nearest) - radius

            gaps = {k: gap_at(k) for k in coarse}
            least = min(gaps.values())
            for a, b in zip(coarse, coarse[1:]):
                if (gaps[a] + gaps[b] - reach * (b - a)) / 2.0 >= least:
                    continue
                for k in range(a + 1, b):
                    gaps[k] = gap_at(k)
                    least = min(least, gaps[k])
            k = min(sorted(gaps), key=gaps.__getitem__)
            worst[(rider, name)] = (gaps[k], SWING_ANGLES[k])
    return worst


SWING_RIDER_CLEARANCE = swing_rider_clearances(
    SWING_RIDERS, SWING_FOOTPRINTS, SWING_ROUND_OCCUPANTS
)
# Spring foot screw: 90280A108 #4-40 x 9.525 through #4 clearance into #4-40 UNC-2B base seat.
_require_clearance_size("pinion spring foot", FSCREW_THREAD, SPR_HOLE_SPEC)
_require_tapped_thread(
    "foot-screw base seat", FSCREW_THREAD, BASE_FOOT_SEAT_SPEC, kind="tapped_bottoming"
)
FOOT_SCREW_BASE_FITS = tuple(
    require_through_seat_fit(
        "spring foot",
        BASE_FOOT_SEAT_SPEC,
        through_seat_material(BASE_FOOT_SEAT_SPEC, xz),
        insertion_min_mm=FSCREW_SHANK_LEN - FSCREW_LENGTH_SHORT_ALLOWANCE - _SPR_T_HI,
        insertion_max_mm=FSCREW_SHANK_LEN - _SPR_T_LO,
        tip_loss_mm=FSCREW_TIP_INCOMPLETE,
        full_thread_start_mm=max(0.0, FSCREW_FULL_THREAD_START_MAX - _SPR_T_LO),
    )
    for xz in BASE_FOOT_XZ
)
_FOOT_SCREW_XZ = ((SPRING_HOLE_X, RIG.SPRING_PAD_Z),)
# Pedestal hold-downs (U34c): MHA-DT-VN-62 (90280A197 #8-32 x 3/4) into transferred base seats.
_require_clearance_size("arbor pedestal ledge", HDSCREW_THREAD, ARBOR_PED_HOLE_SPEC)
_require_tapped_thread(
    "pedestal hold-down base seat",
    HDSCREW_THREAD,
    BASE_PEDESTAL_SEAT_SPEC,
    kind="tapped_bottoming",
)
PEDESTAL_SCREW_BASE_FITS = tuple(
    require_through_seat_fit(
        "pedestal hold-down",
        BASE_PEDESTAL_SEAT_SPEC,
        through_seat_material(
            BASE_PEDESTAL_SEAT_SPEC, xz, envelope_xz=BASE_PEDESTAL_TRANSFER_XZ,
        ),
        insertion_min_mm=PEDESTAL_INSERTION_MIN_MM,
        insertion_max_mm=PEDESTAL_INSERTION_MAX_MM,
        tip_loss_mm=HDSCREW_TIP_INCOMPLETE,
        full_thread_start_mm=max(
            0.0,
            HDSCREW_FULL_THREAD_START
            - (HDSCREW_SHANK_LEN - PEDESTAL_INSERTION_MAX_MM),
        ),
    )
    for xz in BASE_PEDESTAL_XZ
)
_PEDESTAL_SCREW_XZ = (
    (X_DRUM, -ARBOR_PEDESTAL_Z + ARBOR_PED_SCREW_Z),  # south: origin + SCREW_Z
    (X_DRUM, ARBOR_PEDESTAL_NORTH_Z - ARBOR_PED_SCREW_Z),  # north (Ry180): origin - SCREW_Z
)


IDENTITY = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
CRANK_HUB_PIN_ROWS = IDENTITY
ROT_X_POS90 = [[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]]
ROT_Y_POS90 = [[0.0, 0.0, -1.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]]
# Follower pin: local +Z west along -N, +Y up strap (_SPR_U), +X = machine -Z.
FPIN_ROWS = [
    [0.0, 0.0, -1.0],
    [_SPR_U[0], _SPR_U[1], 0.0],
    [-_SPR_N[0], -_SPR_N[1], 0.0],
]
FPIN_EULER = euler_from_rows(FPIN_ROWS)
_FPIN_ORG = (_FPIN_C[0] - _FPIN_S0 * _SPR_N[0], _FPIN_C[1] - _FPIN_S0 * _SPR_N[1])
ROT_Y_INCLINE = [
    [COS_I, 0.0, -SIN_I],
    [0.0, 1.0, 0.0],
    [SIN_I, 0.0, COS_I],
]  # Ry(+INCLINE), row-vector convention
# MHA-DT-VN-71 key origin: shaft-frame point (keyseat floor on +X, 0, south end).
CONE_KEY_ORIGIN = [
    a + cone_key.FLOOR_OFFSET_MM * x
    for a, x in zip(
        cone_station(SHAFT_FRONT_STATION + CONE_KEY_SOUTH_LOCAL_Z),
        ROT_Y_INCLINE[0],
        strict=True,
    )
]
ROT_SHAFT_NORTH = [  # +Y -> increasing-station shaft axis (end screw head north)
    [COS_I, 0.0, -SIN_I],
    [SIN_I, 0.0, COS_I],
    [0.0, -1.0, 0.0],
]
ROT_BUSHING_NORTH = [  # MHA-DT-38 local +X -> increasing-station shaft axis, +Y up
    [SIN_I, 0.0, COS_I],
    [0.0, 1.0, 0.0],
    [-COS_I, 0.0, SIN_I],
]
BUSHING_NORTH_EULER = euler_from_rows(ROT_BUSHING_NORTH)
ROT_PINCH_WEST = [  # +Y (head) -> plate-frame +X (west clearance face)
    [0.0, 1.0, 0.0],
    [COS_I, 0.0, -SIN_I],
    [-SIN_I, 0.0, -COS_I],
]
PINCH_WEST_EULER = euler_from_rows(ROT_PINCH_WEST)
ROT_X_180 = [[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]]
HOLDDOWN_HEAD_DOWN_EULER = euler_from_rows(ROT_X_180)


def rot_z_rows(deg: float) -> list[list[float]]:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]]


# Lift rod phased to LEVER_TILT_DEG so match-drilled MHA-DT-30 holes align;
# cams stay ecc-down via CAM_ROD_PHASE_DEG.
LIFT_ROD_ROWS = rot_z_rows(LEVER_TILT_DEG)
TORQUE_SHAFT_ROWS = rot_z_rows(STRAP_LEAN_DEG)
# Straps extrude local +Z; Ry(180) + lean puts part origin on each north face.
STRAP_ROWS = compose_rows(ROT_Y_180, rot_z_rows(STRAP_LEAN_DEG))
STRAP_ORIGIN_Z = (RIG.STRAP_Z_INNER[0], RIG.STRAP_Z_OUTER[1])  # (front, back)
# Strap cross-hole Z derived from placed straps (checked against shaft holes, #858).
STRAP_CROSS_HOLE_Z = tuple(
    z0 + STRAP_CROSS_HOLE_CZ * STRAP_ROWS[2][2] for z0 in STRAP_ORIGIN_Z
)
STRAP_PIN_Z = STRAP_CROSS_HOLE_Z
LEVER_ROWS = rot_z_rows(LEVER_TILT_DEG)
# MHA-DT-VN-63 collar pin axis (local X) aligned to collar/arbor local +Y hole.
COLLAR_PIN_ROWS = rot_z_rows(HANDLE_TILT_DEG + 90.0)
COLLAR_PIN_Z = ARBOR_COLLAR_Z0 + ARBOR_COLLAR_PIN_Z
PINION_CAM_ROWS = IDENTITY
LIFT_ROD_PARK_DEG = math.degrees(math.acos(LIFT_ROD_ROWS[1][0]))  # 90 + LEVER_TILT_DEG
CAM_ROD_PHASE_DEG = math.degrees(
    math.acos(sum(a * b for a, b in zip(PINION_CAM_ROWS[0], LIFT_ROD_ROWS[0])))
)
# Cam set-screw axis mapped into lift-rod frame to verify flat alignment
# (rule-23 retention, owner ruling 2026-11-07, PR #2248 option 2-A).
import dt_pinion_lift_rod_spec as _LIFT_ROD  # noqa: E402

_CAM_TAP_WORLD = [
    sum(_LIFT_ROD.CAM_SET_SCREW_AXIS_LOCAL[i] * PINION_CAM_ROWS[i][j] for i in range(3))
    for j in range(3)
]
_CAM_TAP_IN_ROD = [
    sum(LIFT_ROD_ROWS[i][j] * _CAM_TAP_WORLD[j] for j in range(3)) for i in range(3)
]


def _org(adapter, name: str) -> list[float]:
    """Component origin (mm) in the assembly frame."""
    a = component_transform(adapter, name)
    return [a[9] * 1000.0, a[10] * 1000.0, a[11] * 1000.0]


def _key_to_shaft(
    adapter,
    part,
    part_axis,
    shaft_axis_ref,
    shaft,
    shaft_o,
    axis_dir,
    label,
) -> None:
    """Mate a gear rigidly onto the cone shaft in the order
    ``[coaxial, axial seat, parallel anti-spin]`` (required by the cone-gear
    CopyWithMates2 ladder).

    The Right-plane parallel mate pins spin along local +X (keyway/keyseat on
    land 1 for MHA-DT-VN-71 per owner decision C1 keyed, 2026-11-09, PR #1992;
    cured bond phase on land 2 and MHA-DT-37's spigot)."""
    p_o = _org(adapter, part)
    coincident_mate(
        adapter,
        named_ref(f"{part_axis}@{part}", "AXIS"),
        shaft_axis_ref,
        label=f"{label} coaxial",
        verify=(part, p_o),
    )
    _axial_seat(adapter, part, shaft, shaft_o, axis_dir, p_o, label)
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{part}", "PLANE"),
        named_ref(f"Right Plane@{shaft}", "PLANE"),
        label=f"{label} anti-spin",
        verify=(part, p_o),
    )


def _axial_seat(adapter, part, shaft, shaft_o, axis_dir, p_o, label) -> None:
    """Seat a part axially by its live Front-plane distance along ``axis_dir``
    off the shaft's Front plane."""
    d_axial = sum((p_o[k] - shaft_o[k]) * axis_dir[k] for k in range(3))
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{part}", "PLANE"),
        named_ref(f"Front Plane@{shaft}", "PLANE"),
        d_axial,
        label=f"{label} axial seat d={d_axial:.2f}",
        verify=(part, p_o),
    )


def _seat_on_crank(
    adapter,
    part,
    part_axis,
    crank_axis,
    crankshaft,
    seat_plane,
    alignment: str = "closest",
) -> list[float]:
    """Mate a keyed part onto the crankshaft (coaxial + coincident Front Plane
    on ``seat_plane``) and return its live origin.

    Uses a coincident datum on the crankshaft rather than an unsigned plane
    distance (which let the 16T reflect ~200 mm south on re-solve, 2026-07-04)
    or a world datum (which would lock the p1 swing). Caller adds anti-spin."""
    o = _org(adapter, part)
    coincident_mate(
        adapter,
        named_ref(f"{part_axis}@{part}", "AXIS"),
        crank_axis,
        label=f"{part} coaxial on crank",
        verify=(part, o),
    )
    coincident_mate(
        adapter,
        named_ref(f"Front Plane@{part}", "PLANE"),
        named_ref(f"{seat_plane}@{crankshaft}", "PLANE"),
        label=f"{part} axial seat on {seat_plane} (coincident, flip-free)",
        alignment=alignment,
        verify=(part, o),
    )
    return o


def _place_on_shaft(
    adapter,
    part: str,
    station: float,
    face: float,
    *,
    configuration: str = "",
    label: str = "",
) -> str:
    """Insert a gear perpendicular on the inclined cone shaft, centred at
    ``station``."""
    centre = cone_station(station)
    return place_component(
        adapter,
        part,
        [
            centre[0] - (face / 2.0) * SIN_I,
            Y_DRIVE,
            centre[2] - (face / 2.0) * COS_I,
        ],
        [0.0, INCLINE_DEG, 0.0],
        ROT_Y_INCLINE,
        ground=False,
        configuration=configuration,
        label=label,
    )


def _require_collar_pin_in_collar_hole(adapter, pin: str, collar: str) -> None:
    """Verify the MHA-DT-VN-63 tagged as the collar pin lies coaxially in
    MHA-DT-33's local +Y pin hole before authoring the explode."""
    pin_t = component_transform(adapter, pin)
    collar_t = component_transform(adapter, collar)
    hole_axis = collar_t[3:6]
    if abs(abs(sum(a * b for a, b in zip(pin_t[0:3], hole_axis))) - 1.0) > 1e-6:
        raise AssertionError(f"{pin} does not lie along {collar}'s pin hole")
    hole_centre = [
        o + ARBOR_COLLAR_PIN_Z / 1000.0 * z
        for o, z in zip(collar_t[9:12], collar_t[6:9], strict=True)
    ]
    offset = [p - h for p, h in zip(pin_t[9:12], hole_centre, strict=True)]
    along = sum(d * a for d, a in zip(offset, hole_axis))
    off_axis = math.sqrt(max(sum(d * d for d in offset) - along * along, 0.0))
    if off_axis * 1000.0 > 1e-3:
        raise AssertionError(f"{pin} stands {off_axis * 1000.0:.4f} mm off {collar}'s pin hole")


def _author_setting_references(adapter, settings) -> None:
    """Author globals-driven Right-plane reference sketches with symmetric
    tolerances and below-callouts for a setting spec (no solids or mates)."""
    drives = []
    for feature, name, south, north in settings.LEGS:
        x0, x1 = -south, -north  # Right-plane sketch X is machine -Z
        y = settings.AXIS_Y
        start_global, axis_global = f"{name}StartX", f"{name}AxisY"
        set_global(adapter, start_global, f"{abs(x0)}mm")
        set_global(adapter, axis_global, f"{y}mm")
        set_global(adapter, name, f"{north - south}mm")
        check(f"create {feature}", adapter.create_sketch("Right"))
        set_sketch_direct_db(adapter, True)
        try:
            leg = check(f"{name} leg", adapter.add_line(x0, y, x1, y))
        finally:
            set_sketch_direct_db(adapter, False)
        segment = _early_bound(adapter._sketch_entities[leg], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"{name} is not construction geometry")
        check(f"{name} horizontal", adapter.add_sketch_constraint(leg, None, "horizontal"))
        anchor_point_to_origin(adapter, f"{leg}.start", x0, y, f"{name} south face")
        dims = SketchDims()
        dims.record("SouthFaceX", f'"{start_global}"')
        dims.record("ArborAxisY", f'"{axis_global}"')
        dimension_between(
            adapter, f"{leg}.start", f"{leg}.end", "horizontal_distance", north - south, name
        )
        dims.record(name, f'"{name}"')
        ensure_fully_defined(adapter, feature)
        check(f"exit {feature}", adapter.exit_sketch())
        name_last_feature(adapter, feature)
        drives += dims.apply(adapter, feature)
    for name, expression in drives:
        drive_dimension(adapter, name, expression)
    for feature, name, _south, _north in settings.LEGS:
        upper, lower = settings.DIMENSION_BANDS[name]
        if abs(upper + lower) > 1e-12:
            raise AssertionError(f"{name} needs a centred setting band")
        set_dimension_symmetric_tolerance(
            adapter, feature, name, upper,
            display_unit=assembly_contract(ASM_NAME).drawing_unit,
        )
        display, _ = _named_dimension(adapter, feature, name)
        _set_tolerance_precision(
            display,
            (lower, upper),
            display_unit=assembly_contract(ASM_NAME).drawing_unit,
            label=name,
            places=settings.TOLERANCE_PRECISION,
        )
        # Author callout text before saving so imported dimensions don't dirty the model.
        text = settings.DIMENSION_CALLOUTS[name]
        display.SetText(4, text)  # swDimensionTextParts_e.swDimensionTextCalloutBelow
        # GetText returns multi-line callouts with CRLF line endings.
        if str(display.GetText(4) or "").replace("\r\n", "\n") != text:
            raise RuntimeError(f"{name}@{feature}: setting callout did not persist")
    apply_drawing_precision(adapter, settings.DRAWING_PRECISION)
    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    for feature, names in settings.DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature, names)
        blank_sketch(adapter, feature)
        if int(_early_bound(assembly.FeatureByName(feature), "IFeature").Visible) != 1:
            raise RuntimeError(f"{feature} remained visible after BlankSketch")


def build(adapter) -> dict[str, str]:
    activate_assembly_contract(ASM_NAME)
    reset_dof_manifest()
    for mesh_check in (*CONE_MESH_CHECKS, ALIGNMENT_MESH_CHECK, CRANK_MESH_CHECK):
        _telemetry.info("standard mesh check: " + mesh_check.text())
    for feature, clearance in GEAR64_POST_CLEARANCES.items():
        _telemetry.info(
            f"64T/restored post {feature}: worst clearance {clearance:.4f} "
            f">= {crank_boss_rim.FLOOR_CLEARANCE_MM:.2f} mm"
        )
    _telemetry.info(crank_mesh.stack_text())
    _telemetry.info(
        f"crank mesh actual centre distance {CRANK_ACTUAL_C2C:.6f} mm; "
        f"physical backlash reference {MESH16_C2C:.6f} mm"
    )
    _telemetry.info(
        f"16T/boss north-face feeler {_BOSS_NORTH_GAP:.4f} mm; "
        f"16T tips/T120 radial {T120_TIP_RADIAL_CONCENTRIC:.4f} mm on the nominal axes, "
        f"{T120_TIP_RADIAL:.4f} >= {T120_TIP_RADIAL_FLOOR:.2f} mm at the worst fit offsets "
        "and poses, checked at fit-up by a look for daylight"
    )
    _telemetry.info(
        f"16T covers {CRANK_ROW_ENGAGEMENT_FRACTION_WORST:.2%} of the 64T tooth row at worst "
        f"(axis poses +/-{CRANK_ROW_POSE_AXIAL:.4f}, cone stack floated {CONE_FLOAT_NORTH:.2f}) "
        f">= {CRANK_ROW_ENGAGEMENT_FLOOR:.0%}"
    )
    # Log the offline-checked proud range so the farm leaf log records it (#893).
    _telemetry.info(
        "crankshaft end proud of the 16T north face (owner ruling D1): "
        f"{CS_SHAFT_END_PROUD_RANGE[0]:.3f}..{CS_SHAFT_END_PROUD_RANGE[1]:.3f} "
        f"(nominal {CS_SHAFT_END_PROUD_NOMINAL:.3f}); top of the end at "
        f"z <= {CRANK_SHAFT_END_Z_MAX:.3f}, {CRANK_SHAFT_END_NORTH_AIR_WORST:.3f} "
        f"under the {CRANK_SHAFT_END_NORTH_NEIGHBOUR}"
    )
    for line in rig_margin_lines():
        _telemetry.info(f"rig margin {line}")
    check("create_assembly", adapter.create_assembly())
    apply_package_model_units(adapter, assembly_contract(ASM_NAME).drawing_unit, label=ASM_NAME)

    # =================== structure (fixed statics + moving joints) ===========
    # Insert stationary arbor first so SolidWorks auto-fixes it as the seed.
    arbor = place_component(
        adapter,
        "dt-cylinder-gear-shaft",
        [X_DRUM, Y_DRIVE, ARBOR_SOUTH_Z],
        [90.0, 0.0, 0.0],
        ROT_X_POS90,
        ground=False,
        label="cylinder arbor (seed)",
    )
    place_component(
        adapter,
        "dt-arbor-pedestal",
        [X_DRUM, Y_BASE_TOP, -ARBOR_PEDESTAL_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label=f"arbor-pedestal z={-ARBOR_PEDESTAL_Z:g}",
    )
    # North pedestal (ch. 12 img09): same casting rotated 180 deg about Y.
    place_component(
        adapter,
        "dt-arbor-pedestal",
        [X_DRUM, Y_BASE_TOP, ARBOR_PEDESTAL_NORTH_Z],
        [0.0, 180.0, 0.0],
        [[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, -1.0]],
        label=f"arbor-pedestal north z={ARBOR_PEDESTAL_NORTH_Z:g}",
    )
    place_component(
        adapter,
        "dt-cylinder-end-disc",
        [X_DRUM, Y_DRIVE, END_DISC_SOUTH_Z0],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label=f"cylinder south end disc z0={END_DISC_SOUTH_Z0:.3f}",
    )
    place_component(
        adapter,
        "dt-vn-cylinder-bank-spring",
        [X_DRUM, Y_DRIVE, BANK_SPRING_Z0],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label=f"cylinder bank spring z0={BANK_SPRING_Z0:.3f}",
    )
    # Apex set screws (MHA-SH-VN-54, #743 Q3), cup points on arbor top.
    for _screw_z, _end in ((SET_SCREW_SOUTH_Z, "south"), (SET_SCREW_NORTH_Z, "north")):
        place_component(
            adapter,
            "sh-vn-arbor-set-screw",
            [X_DRUM, SET_SCREW_TIP_Y, _screw_z],
            [0.0, 0.0, 0.0],
            IDENTITY,
            label=f"arbor set screw {_end} z={_screw_z:.3f}",
        )
    # Cone swing platform (ch. 12 p. 18): floated on its tip pivot (p1 DOF);
    # pivot post, tip block, and shaft riders seat on PlateTop below.
    ppivot = cone_station(PIVOT_STATION)
    platform = place_component(
        adapter,
        "dt-cone-swing-platform",
        [ppivot[0], Y_BASE_TOP, ppivot[2]],
        [0.0, INCLINE_DEG, 0.0],
        ROT_Y_INCLINE,
        ground=False,
        label="cone-swing-platform (swing bracket, engaged rest)",
    )
    ppost = cone_station(POST_STATION)
    pivot_post = place_component(
        adapter,
        "dt-cone-pivot-post",
        [ppost[0], Y_BASE_TOP + PLAT_T, ppost[2]],
        [0.0, POST_ROTATION_Y_DEG, 0.0],
        ROT_Y_180,
        ground=False,
        label="cone-pivot-post (v2 Ry180, big-end journal, on the plate)",
    )
    # Post mount fillisters (I22, MHA-DT-VN-61); Ry180 puts local +X west at -X.
    post_screws: list[str] = []
    for tag, dx in (("west", -POST_ATTACHMENT_X), ("east", POST_ATTACHMENT_X)):
        post_screws.append(
            place_component(
                adapter,
                "dt-vn-post-mount-screw",
                [ppost[0] + dx, Y_BASE_TOP + PLAT_T + POST_SCREW_SEAT, ppost[2]],
                [0.0, 0.0, 0.0],
                IDENTITY,
                ground=False,
                label=f"post-mount-screw {tag} (MHA-DT-VN-61 on the post counterbore)",
            )
        )
    ptip = cone_station(TIP_BLOCK_STATION)
    # Tip block sits directly on PlateTop with no shim (user ruling 2026-09-29).
    tip_foot_y = Y_BASE_TOP + PLAT_T
    tip_block = place_component(
        adapter,
        "dt-cone-tip-block",
        [ptip[0], tip_foot_y, ptip[2]],
        [0.0, INCLINE_DEG, 0.0],
        ROT_Y_INCLINE,
        ground=False,
        label="cone-tip-block (end-play adjuster support, on the plate)",
    )
    # MHA-DT-VN-60 (#4-40 x 3/8 SHCS) enters from under the plate into the block foot.
    tip_tap_xz = (
        ptip[0] + PLAT_HOLDDOWN_LOCAL_X * ROT_Y_INCLINE[0][0],
        ptip[2] + PLAT_HOLDDOWN_LOCAL_X * ROT_Y_INCLINE[0][2],
    )
    tip_holddown = place_component(
        adapter,
        "dt-vn-cone-tip-block-screw",
        [tip_tap_xz[0], Y_BASE_TOP + PLAT_HOLDDOWN_CBORE_DEPTH, tip_tap_xz[1]],
        HOLDDOWN_HEAD_DOWN_EULER,
        ROT_X_180,
        ground=False,
        label="cone-tip-block-screw (MHA-DT-VN-60 up through the plate into the block foot)",
    )
    # MHA-DT-VN-69 dowel (rule-23 retention, owner ruling 2026-11-07, PR #2248):
    # bonded in the block foot's blind 1/16 hole, slip fit in the plate's #52 hole.
    tip_dowel_xz = (
        ptip[0] + PLAT_TIP_DOWEL_LOCAL_X * ROT_Y_INCLINE[0][0],
        ptip[2] + PLAT_TIP_DOWEL_LOCAL_X * ROT_Y_INCLINE[0][2],
    )
    tip_dowel = place_component(
        adapter,
        "dt-vn-locating-pin",
        [tip_dowel_xz[0], TIP_DOWEL_BOTTOM_Y, tip_dowel_xz[1]],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label="locating-pin tip dowel (MHA-DT-VN-69 pressed in the block foot, slip in the plate)",
    )
    # Tip end-play hardware (owner decision C1 keyed, 2026-11-09, PR #1992):
    # MHA-DT-39 end screw (head north) and pinch screw across the top slit.
    pend = cone_station(END_SCREW_HEAD_STATION)
    end_screw = place_component(
        adapter,
        "dt-cone-tip-end-screw",
        [pend[0], Y_DRIVE, pend[2]],
        [90.0, INCLINE_DEG, 0.0],
        ROT_SHAFT_NORTH,
        ground=False,
        label="cone-tip-end-screw (MHA-DT-39 end-play screw, head north)",
    )
    pinch_screw = place_component(
        adapter,
        "dt-vn-cone-tip-pinch-screw",
        [
            ptip[0] + (TIP_BLOCK_X / 2.0) * COS_I,
            tip_foot_y + TIP_PINCH_Y,
            ptip[2] - (TIP_BLOCK_X / 2.0) * SIN_I,
        ],
        PINCH_WEST_EULER,
        ROT_PINCH_WEST,
        ground=False,
        label="cone-tip-pinch-screw (slit clamp, head on the +X clearance face)",
    )
    # Base-fixed platform hardware: lock knob, pivot screw (p. 18), and stop screw.
    place_component(
        adapter,
        "dt-vn-cone-lock-knob",
        [KNOB_X, Y_BASE_TOP + PLAT_T, KNOB_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label="cone-lock-knob (platform clamp, engaged end)",
    )
    place_component(
        adapter,
        "dt-vn-cone-pivot-screw",
        [ppivot[0], Y_BASE_TOP + PSCREW_SHOULDER_LEN, ppivot[2]],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label="cone-pivot-screw (p1 pivot pin)",
    )
    place_component(
        adapter,
        "sh-vn-fillister-screw-90280a108",
        [STOP_X, Y_BASE_TOP + STOP_PROUD_LEN, STOP_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        component_reference="SwingStopScrew:1",
        label="swing-stop-screw (p1 travel limit)",
    )

    # ============ alignment pinion swing group (ch. 25, p. 66; p2) ===========
    # Pivot blocks and spring are base-fixed; straps, drum, arbor, crossrod,
    # and torque shaft float on p2; lift rod, cams, and lever spin on pinion_cam.
    align_pinion = place_component(
        adapter,
        "dt-alignment-pinion",
        [APINION_X, APINION_Y, APINION_Z_FRONT],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label="alignment-pinion (disengaged rest)",
    )
    _strap_rows = STRAP_ROWS
    _strap_euler = euler_from_rows(_strap_rows)
    pinion_brackets: dict[str, str] = {}
    for tag, z0 in zip(("front", "back"), STRAP_ORIGIN_Z, strict=True):
        pinion_brackets[tag] = place_component(
            adapter,
            "dt-pinion-bracket",
            [PIVOT_X, PIVOT_Y, z0],
            _strap_euler,
            _strap_rows,
            ground=False,
            label=f"pinion-bracket {tag} (leaning, arbor bore up top)",
        )
    # Front pin first so interference rules key it as -1.
    strap_pins: dict[str, str] = {}
    for tag, z_pin in zip(("front", "back"), STRAP_PIN_Z, strict=True):
        strap_pins[tag] = place_component(
            adapter,
            "dt-vn-pinion-strap-pin",
            [PIVOT_X, PIVOT_Y, z_pin],
            _strap_euler,
            _strap_rows,
            ground=False,
            label=f"pinion-strap-pin {tag} (MHA-DT-VN-63 in the strap cross hole)",
        )
    pinion_blocks: list[str] = []
    for tag, z0 in (("front", BLOCK_FRONT_Z0), ("back", BLOCK_BACK_Z0)):
        blk = place_component(
            adapter,
            "dt-pinion-pivot-block",
            [BLOCK_X, PIVOT_Y, z0 + BLOCK_DEPTH],
            [0.0, 180.0, 0.0],
            ROT_Y_180,
            label=f"pinion-pivot-block {tag}",
        )
        pinion_blocks.append(blk)
    pivot_shaft = place_component(
        adapter,
        "dt-pinion-pivot-shaft",
        [PIVOT_X, PIVOT_Y, PIVOT_SHAFT_Z0],
        [0.0, 0.0, STRAP_LEAN_DEG],
        TORQUE_SHAFT_ROWS,
        ground=False,
        label="pinion-pivot-shaft (pinned to the straps, E-a)",
    )
    lift_rod = place_component(
        adapter,
        "dt-pinion-lift-rod",
        [LIFT_X, LIFT_Y, LIFT_ROD_Z0],
        [0.0, 0.0, LEVER_TILT_DEG],
        LIFT_ROD_ROWS,  # phased to lever for coaxial MHA-DT-30 holes
        ground=False,
        label="pinion-lift-rod (in the blocks' raised west bores)",
    )
    # Insert cam (MHA-DT-23), spring (MHA-DT-24), follower pin (MHA-DT-25) in
    # part-number order so BOM items 23/24/25 match MHA-DT-23/24/25 (#3237).
    pinion_cams: dict[str, str] = {}
    for tag, z0 in (("front", CAM_Z0[0]), ("back", CAM_Z0[1])):
        pinion_cams[tag] = place_component(
            adapter,
            "dt-pinion-cam",
            [LIFT_X, LIFT_Y, z0],
            [0.0, 0.0, 0.0],
            PINION_CAM_ROWS,
            ground=False,
            label=f"pinion-cam {tag} (parked ecc down)",
        )
    place_component(
        adapter,
        "dt-pinion-spring",
        [SPRING_X, Y_BASE_TOP, SPRING_Z],
        [0.0, 180.0, 0.0],
        ROT_Y_180,
        label="pinion-spring (holds the swing disengaged)",
    )
    cam_pins: dict[str, str] = {}
    for tag, z_mid in (("front", _STRAP_MID_Z[0]), ("back", _STRAP_MID_Z[1])):
        cam_pins[tag] = place_component(
            adapter,
            "dt-pinion-cam-pin",
            [_FPIN_ORG[0], _FPIN_ORG[1], z_mid],
            FPIN_EULER,
            FPIN_ROWS,
            ground=False,
            label=f"pinion-cam-pin {tag} (edge-seat follower)",
        )
    # MHA-DT-VN-72 in each cam's tap, point on the MHA-DT-17 flat: the taps
    # point straight down in the parked pose (PINION_CAM_ROWS, the cam's -Y),
    # and the flat lies FLAT_HEIGHT under the rod axis along them, so the
    # screw's +Y (point to socket) runs world -Y from that point.
    cam_set_screws: dict[str, str] = {}
    for tag, z0 in (("front", CAM_Z0[0]), ("back", CAM_Z0[1])):
        cam_set_screws[tag] = place_component(
            adapter,
            "dt-vn-pinion-cam-set-screw",
            [LIFT_X, LIFT_Y - _LIFT_ROD.FLAT_HEIGHT, z0 + CAM_SET_SCREW_Z],
            HOLDDOWN_HEAD_DOWN_EULER,
            ROT_X_180,
            ground=False,
            label=f"pinion cam set screw {tag} (MHA-DT-VN-72 on the rod flat)",
        )
    lever = place_component(
        adapter,
        "dt-pinion-lever",
        [LIFT_X, LIFT_Y, LEVER_Z],
        [0.0, 0.0, LEVER_TILT_DEG],
        LEVER_ROWS,  # positive rest angle tips machine -X
        ground=False,
        label="pinion-lever (clamp hub on the lift rod front end)",
    )
    # MHA-DT-30 uses its installed (peened-flush) configuration (#858).
    lever_pin = place_component(
        adapter,
        "dt-pinion-lever-pin",
        [LIFT_X, LIFT_Y, LIFT_ROD_Z0 + LEVER_PIN_FROM_ROD_END],
        [0.0, 0.0, LEVER_TILT_DEG],
        LIFT_ROD_ROWS,
        ground=False,
        configuration=LEVER_PIN_INSTALLED_CONFIG,
        label="pinion-lever-pin (MHA-DT-30 through hub and rod)",
    )
    grip_crossrod = place_component(
        adapter,
        "dt-pinion-handle",
        [APINION_X, APINION_Y, HANDLE_Z],
        [0.0, 0.0, HANDLE_TILT_DEG],
        HANDLE_ROWS,
        ground=False,
        label="pinion-handle (separate grip crossrod through integral head)",
    )
    pinion_arbor = place_component(
        adapter,
        "dt-pinion-arbor",
        [APINION_X, APINION_Y, ARBOR_Z0],
        [0.0, 0.0, HANDLE_TILT_DEG],
        ARBOR_ROWS,
        ground=False,
        label="pinion-arbor (integral steel arbor and grip head)",
    )
    arbor_collar = place_component(
        adapter,
        "dt-pinion-arbor-collar",
        [APINION_X, APINION_Y, ARBOR_COLLAR_Z0],
        [0.0, 0.0, HANDLE_TILT_DEG],
        ARBOR_ROWS,
        ground=False,
        label="pinion-arbor-collar (spring-pinned walk-out backstop)",
    )
    collar_pin = place_component(
        adapter,
        "dt-vn-pinion-strap-pin",
        [APINION_X, APINION_Y, COLLAR_PIN_Z],
        euler_from_rows(COLLAR_PIN_ROWS),
        COLLAR_PIN_ROWS,
        ground=False,
        label="pinion-strap-pin collar (MHA-DT-VN-63 through MHA-DT-33 and MHA-DT-22)",
    )
    # Hold-down fastener seeds (patterned across block and pedestal stations below).
    sx, sz = _BLOCK_SCREW_XZ[0]
    block_screw = place_component(
        adapter,
        "dt-vn-slotted-screw",
        [sx, BLOCK_TOP_Y, sz],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label="slotted-screw block hold-down seed",
    )
    sx, sz = _FOOT_SCREW_XZ[0]
    spring_foot_screw = place_component(
        adapter,
        "sh-vn-fillister-screw-90280a108",
        [sx, Y_BASE_TOP + SPRING_T, sz],
        [0.0, 0.0, 0.0],
        IDENTITY,
        component_reference="FootScrew:1",
        label="foot-screw (spring foot)",
    )
    apply_component_color(adapter, spring_foot_screw, _config.palette("panel_black"))
    sx, sz = _PEDESTAL_SCREW_XZ[0]
    pedestal_screw = place_component(
        adapter,
        "dt-vn-pedestal-hold-down-screw",
        [sx, Y_BASE_TOP + ARBOR_PED_FLANGE_T, sz],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label="pedestal-hold-down-screw (south ledge)",
    )

    # =================== cone cluster (driven, on-solution) ====================
    cone_shaft = place_component(
        adapter,
        "dt-cone-gear-shaft",
        cone_station(SHAFT_FRONT_STATION),  # part origin at front stub end
        [0.0, INCLINE_DEG, 0.0],
        ROT_Y_INCLINE,
        ground=False,
    )
    # MHA-DT-VN-71 key in land 1's keyseat (owner decision C1 keyed, 2026-11-09, PR #1992).
    cone_key_part = place_component(
        adapter,
        "dt-vn-cone-shaft-key",
        CONE_KEY_ORIGIN,
        [0.0, INCLINE_DEG, 0.0],
        ROT_Y_INCLINE,
        ground=False,
        label="cone-shaft-key (MHA-DT-VN-71 in the land 1 keyseat)",
    )
    # The floating stack sits STACK_POSE_SHIFT north of layout (#4710).
    gear64 = _place_on_shaft(
        adapter,
        "dt-crank-drive-gear",
        GEAR64_CENTRE_STATION + STACK_POSE_SHIFT,
        GEAR64_FACE,
        label="crank-drive-gear (perpendicular, stack at its north limit)",
    )
    # Insert T120 seed here; stations 1..18 (T114..T012) are replicated via
    # CopyWithMates2 below (#228). T006 is a separate part (MHA-DT-37, owner
    # decision C1 keyed, 2026-11-09, PR #1992) carrying bonded bushing MHA-DT-38.
    seed_teeth = _config.cone_teeth(0)
    seed_cg = _place_on_shaft(
        adapter,
        "dt-cone-gear",
        SHAFT_T120_STATION
        + GEAR_AXIS_SHIFT
        + (CONE_FACE_STATION_REFERENCE - CONE_FACE) / 2.0
        + cone_gear_model_shift(0),
        CONE_FACE,
        configuration=f"T{seed_teeth:03d}",
        label=f"cone-gear T{seed_teeth:03d}",
    )
    cone_gears: list[tuple[int, str]] = [(seed_teeth, seed_cg)]
    tip_gear = _place_on_shaft(
        adapter,
        "dt-cone-tip-gear",
        TIP_GEAR_SOUTH_STATION + CONE_FACE / 2.0,
        CONE_FACE,
        label="cone-tip-gear T006 (MHA-DT-37, spigot bonded in the shaft socket)",
    )
    pbush = cone_station(BUSHING_SOUTH_STATION)
    tip_bushing = place_component(
        adapter,
        "dt-cone-tip-bushing",
        [pbush[0], Y_DRIVE, pbush[2]],
        BUSHING_NORTH_EULER,
        ROT_BUSHING_NORTH,
        ground=False,
        label="cone-tip-bushing (MHA-DT-38 bonded on the T006 pivot)",
    )

    # =================== cylinder drum (driven, free on the arbor) =============
    # Insert station 0 seed here (flipped Ry180 so local +Z faces machine -Z with
    # CYLINDER_LOCK_PHASE_DEG aligning the cam lobe vertical, #749). Stations
    # 1..active_count-1 are replicated via 2-mate CopyWithMates2 below; copying
    # the gear-mesh mate caused a 9.12 deg phase drift (diagnostics/diag_cwm_cylinder.py),
    # so gear mates are authored fresh after replication.
    cylinder_rows = compose_rows(ROT_Y_180, rot_z_rows(-CYLINDER_LOCK_PHASE_DEG))
    cyl_gears: list[str] = [
        place_component(
            adapter,
            "dt-cylinder-gear",
            [X_DRUM, Y_DRIVE, Z_DRUM0 + DRUM_FACE / 2.0],
            euler_from_rows(cylinder_rows),
            cylinder_rows,
            ground=False,
            label="cylinder-gear 0 (face-centred local-Y flip seed)",
        )
    ]

    # =================== crank (driven, on-solution) ===========================
    crankshaft = place_component(
        adapter,
        "dt-crankshaft",
        [X_CRANK, Y_CRANK, CRANKSHAFT_Z0],
        [90.0, 0.0, 0.0],
        ROT_X_POS90,
        ground=False,
    )
    pinion = place_component(
        adapter,
        "dt-crank-pinion",
        [X_CRANK, Y_CRANK, PINION_TOOTH_Z - PINION_FACE / 2.0],
        [0.0, 0.0, -PINION_SEED_DEG],
        rot_z_rows(-PINION_SEED_DEG),  # tooth-in-gap
        ground=False,
        label="crank-pinion (centred on the 64T contact tooth)",
    )
    hub = place_component(
        adapter,
        "dt-crank-hub",
        [X_CRANK, Y_CRANK, CRANK_HUB_Z0],
        [90.0, 0.0, 0.0],
        ROT_X_POS90,
        ground=False,
        label="MHA-DT-31 through hub",
    )
    seam_pin = place_component(
        adapter,
        "dt-vn-crank-hub-pin",
        CRANK_HUB_PIN_ORIGIN,
        [0.0, 0.0, 0.0],
        CRANK_HUB_PIN_ROWS,
        ground=False,
        label="MHA-DT-VN-59 six-o'clock axial seam pin",
    )
    # MHA-SH-VN-60 drive pins in the collar's through reams (DrivePinAxis1 at -Y, Axis2 at +Y).
    seat_pins = [
        place_component(
            adapter,
            "sh-vn-sprocket-drive-pin",
            [X_CRANK, Y_CRANK + side * seat_geometry.PIN_CIRCLE_RADIUS, CRANK_DRIVE_PIN_Z0],
            euler_from_rows(ROT_X_NEG90),
            ROT_X_NEG90,
            ground=False,
            label=f"MHA-SH-VN-60 drive pin in DrivePinAxis{k}",
        )
        for k, side in ((1, -1.0), (2, 1.0))
    ]
    # T12 crank chain wheel belongs to paper-drive to avoid top-level duplication (#189).
    # Crank arm hangs straight down (-Y, ch. 30 eight-views), filling z = -183..-175.
    arm = place_component(
        adapter,
        "dt-crank-arm",
        [X_CRANK, Y_CRANK, CRANK_ARM_ORIGIN_Z],
        [180.0, 0.0, -90.0],
        compose_rows(rot_z_rows(-90.0), ROT_Y_180),
        ground=False,
    )
    # MHA-DT-09 taper pin (match-reamed 1:48 overlaps allowed in _dt_drive_train_interference).
    pin = place_component(
        adapter,
        "dt-crank-pin",
        [CRANK_PIN_X0, Y_CRANK, CRANK_PIN_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label="crank taper pin",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{pin}", "PLANE"),
        named_ref(f"Front Plane@{hub}", "PLANE"),
        label="MHA-DT-09 locked to the crank hub",
    )
    ring = place_component(
        adapter,
        "dt-crank-pin-ring",
        [CRANK_PIN_X0 + PIN_RING_HOLE_X, CRANK_RING_Y, CRANK_PIN_Z],
        [0.0, 0.0, 180.0],
        CRANK_RING_ROWS,
        ground=False,
        label="crank pin keeper ring",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{ring}", "PLANE"),
        named_ref(f"Front Plane@{pin}", "PLANE"),
        label="keeper ring locked to the pin",
    )
    # Pinion retention pin (ch. 12 p. 19): light drive fit, flush on both boss sides.
    pinion_pin = place_component(
        adapter,
        "dt-crank-pinion-pin",
        PINION_PIN_ORIGIN,
        [0.0, 90.0, -PINION_SEED_DEG],
        compose_rows(ROT_Y_POS90, rot_z_rows(-PINION_SEED_DEG)),
        ground=False,
        label="crank pinion retention pin",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{pinion_pin}", "PLANE"),
        named_ref(f"Front Plane@{pinion}", "PLANE"),
        label="pinion retention pin locked to the pinion",
    )
    # Keeper-chain anchor screw (MHA-DT-VN-70, ch. 11 p. 14; owner ruling 2026-11-08).
    anchor = place_component(
        adapter,
        "dt-vn-keeper-chain-screw",
        [ANCHOR_SCREW_XY[0], ANCHOR_SCREW_XY[1], ANCHOR_HEAD_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label="keeper-chain anchor screw",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{anchor}", "PLANE"),
        named_ref(f"Front Plane@{arm}", "PLANE"),
        label="anchor screw locked to the arm",
    )
    chain = place_component(
        adapter,
        "dt-vn-keeper-chain",
        [c + o for c, o in zip(CRANK_FRAME_ORIGIN, dt_vn_keeper_chain_spec.CHAIN_PART_ORIGIN)],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label="keeper chain",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{chain}", "PLANE"),
        named_ref(f"Front Plane@{arm}", "PLANE"),
        label="keeper chain locked to the arm",
    )
    handle = place_component(
        adapter,
        "dt-crank-handle",
        [X_CRANK, Y_CRANK - ARM_C2C, CRANK_ARM_Z0],
        [0.0, 90.0, 0.0],
        ROT_Y_POS90,
        ground=False,
    )
    # The loose brass ring MHA-DT-34 between the arm and the oak's nose (owner
    # ruling 2026-12-02, Q40 B), in the handle's own frame.
    handle_ferrule = place_component(
        adapter,
        "dt-crank-handle-ferrule",
        [X_CRANK, Y_CRANK - ARM_C2C, CRANK_ARM_Z0],
        [0.0, 90.0, 0.0],
        ROT_Y_POS90,
        ground=False,
        label="crank-handle-ferrule (MHA-DT-34, loose ring on the shoulder)",
    )
    handle_cup = place_component(
        adapter,
        "dt-crank-handle-cup",
        [X_CRANK, Y_CRANK - ARM_C2C, HANDLE_CUP_Z0],
        [0.0, 90.0, 0.0],
        ROT_Y_POS90,
        ground=False,
        label="crank-handle-cup (MHA-DT-40, epoxied in the handle's end)",
    )
    # MHA-DT-32 in installed configuration (tip filed flush with arm inboard face).
    handle_screw = place_component(
        adapter,
        "dt-crank-handle-pivot-screw",
        [X_CRANK, Y_CRANK - ARM_C2C, HANDLE_SCREW_Z0],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        configuration=HANDLE_SCREW_INSTALLED_CONFIG,
        label="crank-handle-pivot-screw (MHA-DT-32, tip filed flush)",
    )

    # =================== joints ================================================
    # Crankshaft revolute relative to the swinging platform so the crank rig
    # rides the p1 swing (coaxial on platform crank axis + axial seat to CrankAxisSeat).
    cs_o = _org(adapter, crankshaft)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{crankshaft}", "AXIS"),
        named_ref(f"crank axis@{platform}", "AXIS"),
        label="crankshaft radial (plate crank axis)",
        verify=(crankshaft, cs_o),
    )
    _cs_axial = cs_o[2] - _SEAT_ANCHOR_M[1]
    distance_driver(
        adapter,
        named_ref(f"Top Plane@{crankshaft}", "PLANE"),
        named_ref(f"CrankAxisSeat@{platform}", "PLANE"),
        _cs_axial,
        label=f"crankshaft axial d={_cs_axial:.2f} (on the plate)",
        verify=(crankshaft, cs_o),
    )
    crank_axis = named_ref(f"Axis1@{crankshaft}", "AXIS")
    cs_right = named_ref(f"Right Plane@{crankshaft}", "PLANE")

    # 16T pinion: angle anti-spin holds the tooth-in-gap phase (~11.25 deg).
    pn_o = _seat_on_crank(
        adapter, pinion, "Axis2", crank_axis, crankshaft, "SeatPinion"
    )
    a_pn = component_transform(adapter, pinion)
    a_cs = component_transform(adapter, crankshaft)
    pin_phase = math.degrees(
        math.acos(max(-1.0, min(1.0, sum(a_pn[k] * a_cs[k] for k in range(3)))))
    )
    angle_driver(
        adapter,
        named_ref(f"Right Plane@{pinion}", "PLANE"),
        cs_right,
        pin_phase,
        label=f"16T pinion anti-spin (tooth-in-gap a={pin_phase:.2f})",
        verify=(pinion, pn_o),
    )

    # MHA-DT-31 hub on shaft outboard plane; parallel represents taper pin MHA-DT-09.
    hub_o = _org(adapter, hub)
    hub_axis = named_ref(f"Axis1@{hub}", "AXIS")
    coincident_mate(
        adapter,
        hub_axis,
        crank_axis,
        label="MHA-DT-31 coaxial on crankshaft",
        verify=(hub, hub_o),
    )
    coincident_mate(
        adapter,
        named_ref(f"Top Plane@{hub}", "PLANE"),
        named_ref(f"Top Plane@{crankshaft}", "PLANE"),
        label="MHA-DT-31 flush on shaft cylinder face",
        alignment="aligned",
        verify=(hub, hub_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{hub}", "PLANE"),
        cs_right,
        label="MHA-DT-31 anti-spin (MHA-DT-09)",
        verify=(hub, hub_o),
    )

    # MHA-DT-06 arm on the 15 mm hub seat against ArmShoulder, hanging down (-Y).
    arm_o = _org(adapter, arm)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{arm}", "AXIS"),
        hub_axis,
        label="crank arm matched on MHA-DT-31 seat",
        verify=(arm, arm_o),
    )
    coincident_mate(
        adapter,
        named_ref(f"Front Plane@{arm}", "PLANE"),
        named_ref(f"ArmShoulder@{hub}", "PLANE"),
        label="crank arm inboard face on hub shoulder",
        alignment="anti_aligned",
        verify=(arm, arm_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{arm}", "PLANE"),
        named_ref(f"Front Plane@{hub}", "PLANE"),
        label="crank arm six-o'clock phase on hub",
        verify=(arm, arm_o),
    )

    # MHA-DT-VN-59 keys the arm/hub seam at six o'clock (4 mm deep, clear of shaft bore).
    seam_o = _org(adapter, seam_pin)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{seam_pin}", "AXIS"),
        named_ref(f"Axis2@{hub}", "AXIS"),
        label="MHA-DT-VN-59 coaxial with six-o'clock seam",
        verify=(seam_pin, seam_o),
    )
    coincident_mate(
        adapter,
        named_ref(f"Front Plane@{seam_pin}", "PLANE"),
        named_ref(f"Top Plane@{hub}", "PLANE"),
        label="MHA-DT-VN-59 seated at outboard face",
        alignment="aligned",
        verify=(seam_pin, seam_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{seam_pin}", "PLANE"),
        named_ref(f"Right Plane@{hub}", "PLANE"),
        label="MHA-DT-VN-59 rotational closure",
        verify=(seam_pin, seam_o),
    )

    for k, seat_pin in enumerate(seat_pins, start=1):
        seat_pin_o = _org(adapter, seat_pin)
        coincident_mate(
            adapter,
            named_ref(f"ScrewAxis@{seat_pin}", "AXIS"),
            named_ref(f"DrivePinAxis{k}@{crankshaft}", "AXIS"),
            label=f"MHA-SH-VN-60 #{k} coaxial in DrivePinAxis{k}",
            verify=(seat_pin, seat_pin_o),
        )
        coincident_mate(
            adapter,
            named_ref(f"Top Plane@{seat_pin}", "PLANE"),
            named_ref(f"DrivePinPressedEnd@{crankshaft}", "PLANE"),
            label=f"MHA-SH-VN-60 #{k} pressed to DrivePinPressedEnd",
            verify=(seat_pin, seat_pin_o),
        )
        parallel_mate(
            adapter,
            named_ref(f"Right Plane@{seat_pin}", "PLANE"),
            cs_right,
            label=f"MHA-SH-VN-60 #{k} rotational closure",
            verify=(seat_pin, seat_pin_o),
        )

    # Crank handle mated to arm pivot (coaxial + coincident on HandleSeat; an
    # unsigned distance to the platform previously flipped branches and dragged
    # the free platform +8 mm in Z, 2026-07-05).
    hd_o = _org(adapter, handle)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{handle}", "AXIS"),
        named_ref(f"Axis2@{arm}", "AXIS"),
        label="handle coaxial on arm pivot",
        verify=(handle, hd_o),
    )
    coincident_mate(
        adapter,
        named_ref(f"Right Plane@{handle}", "PLANE"),
        named_ref(f"HandleSeat@{arm}", "PLANE"),
        label="handle axial seat on arm south face (coincident, flip-free)",
        # Both normals face machine -Z; pin alignment explicitly.
        alignment="aligned",
        verify=(handle, hd_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Top Plane@{handle}", "PLANE"),
        named_ref(f"Right Plane@{arm}", "PLANE"),
        label="handle anti-spin (grip rest)",
        verify=(handle, hd_o),
    )
    # The ring spins free on the shoulder; shown located in the handle's
    # frame, between the arm face and the oak's nose.
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{handle_ferrule}", "PLANE"),
        named_ref(f"Front Plane@{handle}", "PLANE"),
        label="MHA-DT-34 ring located with the handle",
    )
    # The cup is epoxied in the handle's end counterbore: it rides the handle.
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{handle_cup}", "PLANE"),
        named_ref(f"Front Plane@{handle}", "PLANE"),
        label="MHA-DT-40 cup epoxied in the handle",
    )
    hs_o = _org(adapter, handle_screw)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{handle_screw}", "AXIS"),
        named_ref(f"Axis2@{arm}", "AXIS"),
        label="MHA-DT-32 coaxial on arm pivot",
        verify=(handle_screw, hs_o),
    )
    coincident_mate(
        adapter,
        named_ref(f"ArmSeat@{handle_screw}", "PLANE"),
        named_ref(f"HandleSeat@{arm}", "PLANE"),
        label="MHA-DT-32 shoulder seated on arm outboard face",
        alignment="anti_aligned",
        verify=(handle_screw, hs_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Top Plane@{handle_screw}", "PLANE"),
        named_ref(f"Right Plane@{arm}", "PLANE"),
        label="MHA-DT-32 slot clocking",
        verify=(handle_screw, hs_o),
    )

    # =============== cone platform swing (p1 disengage DOF) ==============
    # Pin height and pivot X/Z on the floated platform, leaving swing angle free
    # (recorded in DOF manifest for verify:kinematics).
    plat_o = _org(adapter, platform)
    distance_driver(
        adapter,
        named_ref(f"Top Plane@{platform}", "PLANE"),
        named_ref("Top Plane", "PLANE"),
        plat_o[1],
        label=f"cone-platform height d={abs(plat_o[1]):.2f}",
        verify=(platform, plat_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Axis1@{platform}", "AXIS"),
        named_ref("Right Plane", "PLANE"),
        plat_o[0],
        label=f"cone-platform pivot-X d={abs(plat_o[0]):.2f}",
        verify=(platform, plat_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Axis1@{platform}", "AXIS"),
        named_ref("Front Plane", "PLANE"),
        plat_o[2],
        label=f"cone-platform pivot-Z d={abs(plat_o[2]):.2f}",
        verify=(platform, plat_o),
    )
    angle_driver(
        adapter,
        named_ref(f"Right Plane@{platform}", "PLANE"),
        named_ref("Right Plane", "PLANE"),
        INCLINE_DEG,
        label=f"cone-platform swing PARK driver (p1, engaged a={INCLINE_DEG:.2f}; "
        f"freed in default build)",
        verify=(platform, plat_o),
        free_dof_key="cone_swing",
    )

    # Pivot post on platform: Ry(180) swaps local east/west mounting axes.
    post_o = _org(adapter, pivot_post)
    coincident_mate(
        adapter,
        named_ref(f"Top Plane@{pivot_post}", "PLANE"),
        named_ref(f"PlateTop@{platform}", "PLANE"),
        label="cone-post seats on the plate (Top <-> PlateTop)",
        verify=(pivot_post, post_o),
    )
    coincident_mate(
        adapter,
        named_ref(f"mount east@{pivot_post}", "AXIS"),
        named_ref(f"post mount west@{platform}", "AXIS"),
        label="cone-post local-east to platform-west mounting axis",
        verify=(pivot_post, post_o),
    )
    coincident_mate(
        adapter,
        named_ref(f"mount west@{pivot_post}", "AXIS"),
        named_ref(f"post mount east@{platform}", "AXIS"),
        label="cone-post local-west to platform-east mounting axis",
        verify=(pivot_post, post_o),
    )
    for screw in post_screws:
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{screw}", "PLANE"),
            named_ref(f"Front Plane@{pivot_post}", "PLANE"),
            label=f"{screw} clamped in the post counterbore",
        )

    # Cone shaft revolute in pivot post (CollarFace on BossNorth, #914).
    a_s = component_transform(adapter, cone_shaft)
    cone_o = [a_s[9] * 1000.0, a_s[10] * 1000.0, a_s[11] * 1000.0]
    cone_axis_dir = [a_s[6], a_s[7], a_s[8]]  # image of local Z = inclined shaft axis
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{cone_shaft}", "AXIS"),
        named_ref(f"journal axis@{pivot_post}", "AXIS"),
        label="cone-shaft radial",
        verify=(cone_shaft, cone_o),
    )
    collar_face = named_ref(f"CollarFace@{cone_shaft}", "PLANE")
    boss_face = named_ref(f"BossNorth@{pivot_post}", "PLANE")
    _telemetry.info(
        f"collar seat by name: {collar_face.name} on {boss_face.name}",
        collar_face=collar_face.name,
        boss_face=boss_face.name,
    )
    coincident_mate(
        adapter,
        collar_face,
        boss_face,
        label="cone-shaft collar on the post's north boss face",
        verify=(cone_shaft, cone_o),
    )
    # Tip block aligned to shaft axis with anti-spin against the platform
    # (stands directly on PlateTop, user ruling 2026-09-29).
    tb_o = _org(adapter, tip_block)
    tb_axial = sum((tb_o[k] - cone_o[k]) * cone_axis_dir[k] for k in range(3))
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{tip_block}", "AXIS"),
        named_ref(f"Axis1@{cone_shaft}", "AXIS"),
        label="tip-block end-screw axis aligned to shaft tip",
        verify=(tip_block, tb_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{tip_block}", "PLANE"),
        named_ref(f"Front Plane@{cone_shaft}", "PLANE"),
        tb_axial,
        label=f"tip-block axial seat d={tb_axial:.2f}",
        verify=(tip_block, tb_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{tip_block}", "PLANE"),
        named_ref(f"Right Plane@{platform}", "PLANE"),
        label="tip-block anti-spin (rides the plate)",
        verify=(tip_block, tb_o),
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{tip_holddown}", "PLANE"),
        named_ref(f"Front Plane@{platform}", "PLANE"),
        label=f"{tip_holddown} clamped in the platform hold-down counterbore",
    )
    _hd_o = _org(adapter, tip_holddown)
    _tb_o = _org(adapter, tip_block)
    _tap = (
        _tb_o[0] + TIP_FOOT_TAP_OFFSET_X * ROT_Y_INCLINE[0][0],
        _tb_o[2] + TIP_FOOT_TAP_OFFSET_X * ROT_Y_INCLINE[0][2],
    )
    if (
        abs(_hd_o[0] - _tap[0]) > 1e-4
        or abs(_hd_o[2] - _tap[1]) > 1e-4
        or abs(_hd_o[1] - (Y_BASE_TOP + PLAT_HOLDDOWN_CBORE_DEPTH)) > 1e-4
    ):
        raise AssertionError(
            f"hold-down screw at {_hd_o} is not on the counterbore floor under the "
            f"tip block's foot tap (x, z) {_tap}"
        )
    # MHA-DT-VN-69 dowel (rule-23 retention, owner ruling 2026-11-07).
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{tip_dowel}", "PLANE"),
        named_ref(f"Front Plane@{tip_block}", "PLANE"),
        label=f"{tip_dowel} pressed in the tip block foot's dowel ream",
    )
    _dw_o = _org(adapter, tip_dowel)
    _dw_off = TIP_FOOT_TAP_OFFSET_X + TIP_DOWEL_FROM_TAP
    _dw_want = (
        _tb_o[0] + _dw_off * ROT_Y_INCLINE[0][0],
        _tb_o[2] + _dw_off * ROT_Y_INCLINE[0][2],
    )
    if (
        abs(_dw_o[0] - _dw_want[0]) > 1e-4
        or abs(_dw_o[2] - _dw_want[1]) > 1e-4
        or abs(_dw_o[1] - TIP_DOWEL_BOTTOM_Y) > 1e-4
    ):
        raise AssertionError(
            f"tip dowel at {_dw_o} is not on the floor of the tip block's dowel ream "
            f"(x, z) {_dw_want}"
        )
    pin_o = _org(adapter, pinch_screw)
    coincident_mate(
        adapter,
        named_ref(f"ScrewAxis@{pinch_screw}", "AXIS"),
        named_ref(f"Axis2@{tip_block}", "AXIS"),
        label="pinch screw in the cross-bore",
        verify=(pinch_screw, pin_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Top Plane@{pinch_screw}", "PLANE"),
        named_ref(f"Right Plane@{tip_block}", "PLANE"),
        TIP_BLOCK_X / 2.0,
        label=f"pinch head seat d={TIP_BLOCK_X / 2.0:.2f}",
        verify=(pinch_screw, pin_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Front Plane@{pinch_screw}", "PLANE"),
        named_ref(f"Front Plane@{tip_block}", "PLANE"),
        label="pinch-screw anti-spin (slot upright)",
        verify=(pinch_screw, pin_o),
    )
    # Confirm head bears on the +X clearance jaw, not the -X tapped jaw.
    _pin_o = _org(adapter, pinch_screw)
    _pin_x = sum(
        (_pin_o[k] - _tb_o[k]) * ROT_Y_INCLINE[0][k] for k in range(3)
    )
    if abs(_pin_x - TIP_BLOCK_X / 2.0) > 1e-4:
        raise AssertionError(
            f"pinch screw head face sits at block x {_pin_x:.4f}, not on the +X "
            f"clearance face (x {TIP_BLOCK_X / 2.0:.4f})"
        )
    # MHA-DT-VN-71 key on land 1 (owner decision C1 keyed, 2026-11-09, PR #1992).
    key_o = _org(adapter, cone_key_part)
    key_s = component_transform(adapter, cone_shaft)
    key_x_dir = [key_s[0], key_s[1], key_s[2]]  # shaft local +X
    coincident_mate(
        adapter,
        named_ref(f"Top Plane@{cone_key_part}", "PLANE"),
        named_ref(f"Top Plane@{cone_shaft}", "PLANE"),
        label="cone key centred on the keyseat",
        verify=(cone_key_part, key_o),
    )
    d_floor = sum((key_o[k] - cone_o[k]) * key_x_dir[k] for k in range(3))
    distance_driver(
        adapter,
        named_ref(f"Right Plane@{cone_key_part}", "PLANE"),
        named_ref(f"Right Plane@{cone_shaft}", "PLANE"),
        d_floor,
        label=f"cone key on the keyseat floor d={d_floor:.4f}",
        verify=(cone_key_part, key_o),
    )
    _axial_seat(adapter, cone_key_part, cone_shaft, cone_o, cone_axis_dir, key_o, "cone key")
    _key_live = _org(adapter, cone_key_part)
    _key_local = [
        sum((_key_live[k] - cone_o[k]) * row[k] for k in range(3))
        for row in (key_x_dir, key_s[3:6], cone_axis_dir)
    ]
    _key_want = (cone_key.FLOOR_OFFSET_MM, 0.0, CONE_KEY_SOUTH_LOCAL_Z)
    if any(abs(a - b) > 1e-4 for a, b in zip(_key_local, _key_want, strict=True)):
        raise AssertionError(
            f"cone key origin at shaft (x, y, z) {_key_local}, not on the keyseat "
            f"floor at its collar end {_key_want}"
        )
    # 64T keyed to cone shaft, its Front Plane (south face) a live distance off
    # the shaft's Front Plane like the cone gears': STACK_POSE_SHIFT north of
    # CollarEndPlane, the fit-up leaf's gap at the collar (#4710).
    cone_axis = named_ref(f"Axis1@{cone_shaft}", "AXIS")
    _key_to_shaft(
        adapter,
        gear64,
        "BoreAxis",
        cone_axis,
        cone_shaft,
        cone_o,
        cone_axis_dir,
        "64T",
    )
    # Key T120 seed, then replicate T114..T012 via CopyWithMates2 (#228;
    # ~0.7 s/copy vs ~8.7 s authored).
    _key_to_shaft(
        adapter,
        seed_cg,
        "Axis1",
        cone_axis,
        cone_shaft,
        cone_o,
        cone_axis_dir,
        f"cone-gear T{seed_teeth:03d}",
    )
    # Verify seed mate shape ([coaxial, axial dim, anti-spin]) via GetMates;
    # copy 1's pre-config landing check below catches any MateGroup slot drift.
    seed_dump = component_mate_dump(adapter, seed_cg)
    if len(seed_dump) != 3:
        raise RuntimeError(
            f"cone seed slice carries {len(seed_dump)} mates, expected 3: {seed_dump}"
        )
    dims = [(i, row) for i, row in enumerate(seed_dump) if row["mm"] is not None]
    if len(dims) != 1 or dims[0][0] != 1:
        raise RuntimeError(
            "cone seed slice drifted: expected [coaxial, axial dim, anti-spin],"
            f" got {seed_dump}; re-derive the CopyWithMates2 slot map"
        )
    dim_slot, seed_dim = dims[0]
    seed_arr = list(component_transform(adapter, seed_cg))
    d_seed = sum(
        (seed_arr[9 + k] * 1000.0 - cone_o[k]) * cone_axis_dir[k] for k in range(3)
    )
    if abs(seed_dim["mm"] - abs(d_seed)) > 0.01:
        raise RuntimeError(
            f"cone seed axial dim {seed_dim['mm']:.3f} != measured"
            f" |d|={abs(d_seed):.3f} -- the seat formulation moved"
        )
    if d_seed <= 0:
        raise RuntimeError(
            f"cone seed axial seat d={d_seed:.2f} -- the ladder assumes"
            " positive stations marching one way off the shaft's Front"
            " plane (copies land on the seed's side)"
        )
    # CopyWithMates2 resets FlipDimension when Repeat=True on a re-valued distance.
    # Passing Repeat=False + NewEntityToMateTo on the axial-seat slot preserves
    # FlipDimension=seed_flip in a single call (see _cwm.py).
    seed_flip = bool(seed_dim["flipped"])
    shaft_front = resolve_entity(
        adapter, named_ref(f"Front Plane@{cone_shaft}", "PLANE")
    )
    seed_mates = component_mate_count(adapter, seed_cg)
    # Compare copies against seed_status (under-constrained on the free crank/swing
    # DOFs) to catch unsolvable or over-defined copied mates.
    seed_status = component_constrained_status(adapter, seed_cg)

    def _ladder_offset(j: int) -> float:
        """Axial offset from seed for station ``j`` (cone_gear_model_shift)."""
        return j * SEAT_PITCH + cone_gear_model_shift(j) - cone_gear_model_shift(0)

    copies = dt_cone_gear_stack.COUNT - 2  # T114..T012; T006 is MHA-DT-37
    with _telemetry.span("cone.replicate", copies=copies):
        for j in range(1, copies + 1):
            teeth = _config.cone_teeth(j)
            cfg = f"T{teeth:03d}"
            values = [0.0] * 3
            values[dim_slot] = (d_seed + _ladder_offset(j)) / 1000.0
            # Re-point only the axial-seat slot (Repeat=False) so FlipDimension applies.
            repeat = [True] * 3
            repeat[dim_slot] = False
            new_ents: list = [None] * 3
            new_ents[dim_slot] = shaft_front
            flips = [False] * 3
            flips[dim_slot] = seed_flip
            copy_with_mates(
                adapter,
                [seed_cg],
                3,
                values,
                flips=flips,
                repeat=repeat,
                new_entities=new_ents,
            )
            cg = f"dt-cone-gear-{j + 1}"
            if (
                _early_bound(adapter.currentModel, "IAssemblyDoc").GetComponentByName(
                    cg
                )
                is None
            ):
                raise RuntimeError(
                    f"cone-gear copy {j}: expected deterministic instance {cg!r}"
                    " after CopyWithMates2, but it is absent"
                )
            # Check landing before switching configuration to catch slot/flip drift early.
            got = list(component_transform(adapter, cg))
            target = [
                seed_arr[9 + k] * 1000.0 + _ladder_offset(j) * cone_axis_dir[k]
                for k in range(3)
            ]
            err = math.dist([v * 1000.0 for v in got[9:12]], target)
            if err > 0.05:
                raise RuntimeError(
                    f"cone-gear copy {j} landed {err:.3f} mm off its station"
                    " pre-config -- the CopyWithMates2 slot order on this"
                    " seat/model does not match [coaxial, axial dim, anti-spin]"
                    " (or the flip side moved); re-derive the slot map"
                )
            model = adapter.currentModel
            _early_bound(model, "IAssemblyDoc").GetComponentByName(
                cg
            ).ReferencedConfiguration = cfg
            if teeth in TIP_TEETH:  # four high-zinc yellow tip gears
                apply_component_color(adapter, cg, MUNTZ_YELLOW)
            cone_gears.append((teeth, cg))
        model = adapter.currentModel
        rebuilt = adapter._attempt(lambda: model.EditRebuild3(), default=None)
        if rebuilt is False or rebuilt is None:
            faults = whats_wrong(adapter, model)
            hard_faults = [
                f"{name} [code={code}]" for name, code, warning in faults if not warning
            ]
            warnings = [
                f"{name} [code={code}]" for name, code, warning in faults if warning
            ]
            _telemetry.error(
                "cone-gear replication rebuild rejected",
                rebuild_result=repr(rebuilt),
                hard_faults=hard_faults,
                warnings=warnings,
            )
            raise RuntimeError(
                "EditRebuild3 after cone-gear replication returned "
                f"{rebuilt!r}; hard faults: {hard_faults or ['none reported']}; "
                f"warnings: {warnings or ['none reported']}"
            )
    # CopyWithMates2's return value is unreliable; verify pose, config, mate
    # count, and status directly, then register copies in the pose ledger.
    for j, (teeth, cg) in enumerate(cone_gears):
        if j == 0:
            continue
        tgt = [
            seed_arr[9 + k] * 1000.0 + _ladder_offset(j) * cone_axis_dir[k]
            for k in range(3)
        ]
        assert_component_placed(
            adapter,
            cg,
            tgt,
            [list(seed_arr[0:3]), list(seed_arr[3:6]), list(seed_arr[6:9])],
        )
        got_cfg = str(
            _early_bound(model, "IAssemblyDoc")
            .GetComponentByName(cg)
            .ReferencedConfiguration
        )
        if got_cfg != f"T{teeth:03d}":
            raise RuntimeError(
                f"{cg}: configuration {got_cfg!r}, expected T{teeth:03d}"
            )
        got = component_mate_count(adapter, cg)
        if got != seed_mates:
            raise RuntimeError(
                f"{cg}: {got} mates, seed has {seed_mates} -- the copy dropped mates"
            )
        status = component_constrained_status(adapter, cg)
        if status != seed_status:
            raise RuntimeError(
                f"{cg}: constrained status {status}, seed reads"
                f" {seed_status} -- a copied mate is unsolvable or"
                " over-defining"
            )
        reledger_to_solved(adapter, cg)
    # The floating stack at its north limit (#4710): T030's north face on
    # T024's south face, MHA-DT-07's south face STACK_POSE_SHIFT off the
    # thrust collar (CollarEndPlane, SHAFT_COLLAR_END along the shaft).
    def _shaft_z(comp: str) -> float:
        t = component_transform(adapter, comp)
        return sum((t[9 + k] * 1000.0 - cone_o[k]) * cone_axis_dir[k] for k in range(3))

    _t030 = cone_gears[dt_cone_gear_stack.TIP_SET_FIRST_INDEX - 1][1]
    _t024 = cone_gears[dt_cone_gear_stack.TIP_SET_FIRST_INDEX][1]
    _stack_gap = _shaft_z(_t024) - (_shaft_z(_t030) + CONE_FACE)
    _collar_gap = _shaft_z(gear64) - SHAFT_COLLAR_END
    log(
        f"cone stack at its north limit: T030 to T024 {_stack_gap:+.5f} mm, "
        f"MHA-DT-07 off the collar {_collar_gap:.4f} mm"
    )
    if abs(_stack_gap) > 1e-4 or abs(_collar_gap - STACK_POSE_SHIFT) > 1e-4:
        raise AssertionError(
            f"cone stack pose: T030 to T024 {_stack_gap:+.5f} mm (want 0), MHA-DT-07 "
            f"off the collar {_collar_gap:.5f} mm (want {STACK_POSE_SHIFT:.5f})"
        )
    # T006 (MHA-DT-37, owner decision C1 keyed, 2026-11-09, PR #1992) and
    # bonded bushing MHA-DT-38.
    _key_to_shaft(
        adapter,
        tip_gear,
        "Axis1",
        cone_axis,
        cone_shaft,
        cone_o,
        cone_axis_dir,
        "cone-tip-gear T006",
    )
    apply_component_color(adapter, tip_gear, MUNTZ_YELLOW)
    cone_gears.append((6, tip_gear))
    bush_o = _org(adapter, tip_bushing)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{tip_bushing}", "AXIS"),
        cone_axis,
        label="tip bushing coaxial on the T006 pivot",
        verify=(tip_bushing, bush_o),
    )
    coincident_mate(
        adapter,
        named_ref(f"Right Plane@{tip_bushing}", "PLANE"),
        named_ref(f"LeavesNorthPlane@{tip_gear}", "PLANE"),
        label="tip bushing bonded against the T006 leaves",
        verify=(tip_bushing, bush_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Top Plane@{tip_bushing}", "PLANE"),
        named_ref(f"Top Plane@{tip_gear}", "PLANE"),
        label="tip bushing anti-spin (bonded)",
        verify=(tip_bushing, bush_o),
    )
    end_o = _org(adapter, end_screw)
    coincident_mate(
        adapter,
        named_ref(f"ScrewAxis@{end_screw}", "AXIS"),
        named_ref(f"Axis1@{tip_block}", "AXIS"),
        label="end screw in the block tap",
        verify=(end_screw, end_o),
    )
    distance_driver(
        adapter,
        named_ref(f"TipFace@{end_screw}", "PLANE"),
        named_ref(f"NorthFace@{tip_bushing}", "PLANE"),
        END_SCREW_MODEL_END_PLAY_MM,
        label=f"end screw end play gap d={END_SCREW_MODEL_END_PLAY_MM:.2f}",
        verify=(end_screw, end_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{end_screw}", "PLANE"),
        named_ref(f"Right Plane@{tip_block}", "PLANE"),
        label="end screw anti-spin (pinch-locked)",
        verify=(end_screw, end_o),
    )
    # CopyWithMates2 solves can drift the free cone cluster's spin before the
    # 16T:64T gear mate freezes the relative phase (0.5 deg cone wander caused
    # +1.9 deg pinion error and 1.1 mm^3 interference, 2026-07-14). Measure
    # both spins and rotate the rigid cone family back to design before mating.
    _u = (SIN_I, 0.0, COS_I)  # cone axis (world)
    _exd = (COS_I, 0.0, -SIN_I)  # design image of 64T local +X

    def _pinion_spin_off() -> float:
        """Pinion spin off design pose (deg, CCW about +Z)."""
        r = component_transform(adapter, pinion)
        sd = math.radians(-PINION_SEED_DEG)
        return math.degrees(
            math.atan2(
                math.cos(sd) * r[1] - math.sin(sd) * r[0],
                math.cos(sd) * r[0] + math.sin(sd) * r[1],
            )
        )

    def _gear64_spin_off() -> float:
        """64T spin off design pose (deg, CCW about +u)."""
        c = component_transform(adapter, gear64)[0:3]
        cross = (
            _exd[1] * c[2] - _exd[2] * c[1],
            _exd[2] * c[0] - _exd[0] * c[2],
            _exd[0] * c[1] - _exd[1] * c[0],
        )
        return math.degrees(
            math.atan2(
                sum(x * a for x, a in zip(cross, _u)),
                sum(e * a for e, a in zip(_exd, c)),
            )
        )

    def _seed_error() -> float:
        """Equivalent pinion-seed error (deg); 64T slip scales 4x across 64:16."""
        return -(_pinion_spin_off() + 4.0 * _gear64_spin_off())

    _err = _seed_error()
    log(
        f"crank-mesh phase at authoring: pinion {_pinion_spin_off():+.4f}, "
        f"64T {_gear64_spin_off():+.4f} deg off design -> seed error "
        f"{_err:+.4f} deg"
    )
    if abs(_err) > 0.02:
        _dl = math.radians(_err / 4.0)  # cone-train correction, CCW about +u
        _c, _s = math.cos(_dl), math.sin(_dl)
        _R = [
            [
                _c + (1 - _c) * _u[0] * _u[0],
                (1 - _c) * _u[0] * _u[1] - _s * _u[2],
                (1 - _c) * _u[0] * _u[2] + _s * _u[1],
            ],
            [
                (1 - _c) * _u[1] * _u[0] + _s * _u[2],
                _c + (1 - _c) * _u[1] * _u[1],
                (1 - _c) * _u[1] * _u[2] - _s * _u[0],
            ],
            [
                (1 - _c) * _u[2] * _u[0] - _s * _u[1],
                (1 - _c) * _u[2] * _u[1] + _s * _u[0],
                _c + (1 - _c) * _u[2] * _u[2],
            ],
        ]  # Rodrigues rotation CCW about +u
        _p0 = [
            v / 1000.0 for v in cone_station(GEAR64_CENTRE_STATION)
        ]  # 64T axis point (m)
        _sh = [_p0[k] - sum(_R[k][j] * _p0[j] for j in range(3)) for k in range(3)]

        def _spun(a: list[float]) -> list[float]:
            out = list(a)
            for i in range(3):  # rows = local axes' world images
                for k in range(3):
                    out[i * 3 + k] = sum(a[i * 3 + j] * _R[k][j] for j in range(3))
            for k in range(3):  # translation (metres)
                out[9 + k] = sum(_R[k][j] * a[9 + j] for j in range(3)) + _sh[k]
            return out

        _cone_family = [cone_shaft, gear64, tip_bushing] + [n for _, n in cone_gears]
        with suspend_automatic_assembly_rebuilds(adapter):
            for _nm in _cone_family:
                put_component_pose(
                    adapter, _nm, _spun(list(component_transform(adapter, _nm)))
                )
        force_rebuild(adapter)
        _err2 = _seed_error()
        log(f"crank-mesh phase corrected: seed error {_err:+.4f} -> {_err2:+.4f} deg")
        if abs(_err2) > 0.10:
            raise RuntimeError(
                f"crank-mesh phase correction did not hold: seed error"
                f" {_err2:+.4f} deg after the cone-train put (was"
                f" {_err:+.4f}) -- the free train reverted the pose"
            )
        # Re-anchor the pose ledger after rotating the cone family.
        for _nm in _cone_family:
            reledger_to_solved(adapter, _nm)
    gear_mate(
        adapter,
        named_ref(f"Axis2@{pinion}", "AXIS"),
        named_ref(f"BoreAxis@{gear64}", "AXIS"),
        _config.machine("gear_train", "crank_drive_ratio"),
        label="16T:64T crank drive",
    )

    # Cylinder gear stack (book ch. 13, pitch Z_PITCH): anchor station 0, then
    # replicate stations 1..active_count-1 via 2-mate CopyWithMates2 off the
    # seed's Front Plane, reset copy spins once, and author gear mates fresh
    # (diagnostics/diag_cwm_cylinder.py).
    seed_cyl = cyl_gears[0]
    seed_cyl_o = _org(adapter, seed_cyl)
    coincident_mate(
        adapter,
        named_ref(f"Axis2@{seed_cyl}", "AXIS"),
        named_ref(f"Axis1@{arbor}", "AXIS"),
        label="cylinder-gear 0 radial",
        verify=(seed_cyl, seed_cyl_o),
    )
    distance_driver(  # anchor stack reference end once
        adapter,
        named_ref(f"Front Plane@{seed_cyl}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        seed_cyl_o[2],
        label=f"cylinder-gear 0 axial anchor d={abs(seed_cyl_o[2]):.2f}",
        verify=(seed_cyl, seed_cyl_o),
    )
    # Audit seed mate shape ([radial, axial dim]) via GetMates (#240); copy 1's
    # pre-put landing check below catches any MateGroup slot-order drift.
    dump = component_mate_dump(adapter, seed_cyl)
    if len(dump) != 2 or dump[0]["mm"] is not None or dump[1]["mm"] is None:
        raise RuntimeError(
            f"cylinder seed slice drifted: {dump} -- expected"
            " [dimension-less radial, axial dim]; re-derive the ladder's"
            " slot map before replicating"
        )
    cylinder_dim_slot = 1
    if os.environ.get("HARMONIC_CYLINDER_SLOT_DEBUG"):
        rows = mates_with_owners(adapter, {"dt-cylinder-gear", "dt-cylinder-gear-shaft"})
        seed_rows = [row for row in rows if seed_cyl in row["instances"]]
        external = external_mate_rows(seed_rows, {seed_cyl})
        dim_slots = [
            i for i, row in enumerate(external) if row["type"] == "MateDistanceDim"
        ]
        log(
            "  DEBUG cylinder external slots: "
            f"{[(row['name'], row['type'], sorted(row['owners'])) for row in external]}"
        )
        if len(external) != 2 or len(dim_slots) != 1:
            raise RuntimeError(
                "cylinder debug slot survey expected two external mates and one dim;"
                f" got {[(row['name'], row['type']) for row in external]}"
            )
        cylinder_dim_slot = dim_slots[0]
    seed_cyl_arr = list(component_transform(adapter, seed_cyl))
    # Re-pointing the axial slot from assembly Front Plane (+Z) to the Ry180
    # seed Front Plane (-Z) flips the reference normal: FlipAlignment=True and
    # FlipDimension=False are required (otherwise SolidWorks produces red
    # Distance32 code 47 and a 5.597 mm miss).
    seed_front = resolve_entity(adapter, named_ref(f"Front Plane@{seed_cyl}", "PLANE"))
    pending_cylinder_puts: list[tuple[str, list[float]]] = []
    with _telemetry.span("cylinder.replicate", copies=_config.active_count() - 1):
        for j in range(1, _config.active_count()):
            values = [0.0, 0.0]
            values[cylinder_dim_slot] = j * Z_PITCH / 1000.0
            repeat = [True, True]
            repeat[cylinder_dim_slot] = False
            new_entities: list = [None, None]
            new_entities[cylinder_dim_slot] = seed_front
            flips = [False, False]
            flip_alignments = [False, False]
            flip_alignments[cylinder_dim_slot] = True
            copy_with_mates(
                adapter,
                [seed_cyl],
                2,
                values,
                flips=flips,
                flip_alignments=flip_alignments,
                repeat=repeat,
                new_entities=new_entities,
            )
            new_name = f"dt-cylinder-gear-{j + 1}"
            if (
                _early_bound(adapter.currentModel, "IAssemblyDoc").GetComponentByName(
                    new_name
                )
                is None
            ):
                raise RuntimeError(
                    f"cylinder-gear copy {j}: expected deterministic instance"
                    f" {new_name!r} after CopyWithMates2, but it is absent"
                )
            # Check landing before put_component_pose so wrong slot/flip fails immediately.
            got = list(component_transform(adapter, new_name))
            want = [
                seed_cyl_arr[9] * 1000.0,
                seed_cyl_arr[10] * 1000.0,
                seed_cyl_arr[11] * 1000.0 + j * Z_PITCH,
            ]
            err = math.dist([v * 1000.0 for v in got[9:12]], want)
            if err > 0.05:
                # Query What's Wrong on failure only to avoid per-copy document scans.
                hard_errors = [
                    (name, code)
                    for name, code, is_warning in whats_wrong(
                        adapter, adapter.currentModel
                    )
                    if not is_warning
                ]
                mate_state = component_mate_dump(adapter, new_name)
                raise RuntimeError(
                    f"cylinder-gear copy {j} landed {err:.3f} mm off its"
                    f" station pre-put: got {[round(v * 1000.0, 3) for v in got[9:12]]},"
                    f" want {[round(v, 3) for v in want]}, dim slot"
                    f" {cylinder_dim_slot}; SolidWorks hard errors"
                    f" {hard_errors or 'none'}, copied mate state {mate_state} --"
                    " the CopyWithMates2 slot order on"
                    " this seat/model does not match the audited"
                    " [radial, axial dim] map (or the flip side moved);"
                    " re-derive the slot map (external_mate_rows)"
                )
            put = list(seed_cyl_arr)
            put[11] += j * Z_PITCH / 1000.0
            pending_cylinder_puts.append((new_name, put))
            cyl_gears.append(new_name)
        # Apply all spin puts after replication finishes so later CopyWithMates2
        # solves cannot drift earlier copies' unconstrained spins.
        with _telemetry.span("cylinder.pose_bank", copies=len(pending_cylinder_puts)):
            with suspend_automatic_assembly_rebuilds(adapter):
                for name, put in pending_cylinder_puts:
                    put_component_pose(adapter, name, put)
    gear_mates_batch(
        adapter,
        (
            (
                named_ref(f"Axis1@{cone_gears[j][1]}", "AXIS"),
                named_ref(f"Axis2@{cyl}", "AXIS"),
                [cone_gears[j][0], 120],
                f"cone T{cone_gears[j][0]:03d}:cyl120 ch{j:02d}",
            )
            for j, cyl in enumerate(cyl_gears)
        ),
        label="cylinder.mesh_bank",
    )
    # Star topology: seed holds radial + anchor + mesh + one laddered axial per
    # copy; each copy holds 3 mates (radial + laddered axial + mesh).
    want_seed = 3 + (len(cyl_gears) - 1)
    seed_cyl_mates = component_mate_count(adapter, seed_cyl)
    if seed_cyl_mates != want_seed:
        raise RuntimeError(
            f"{seed_cyl}: {seed_cyl_mates} mates, expected {want_seed}"
            " (radial + axial anchor + fresh mesh + one laddered axial"
            " per copy)"
        )
    seed_cyl_status = component_constrained_status(adapter, seed_cyl)
    for j, cyl in enumerate(cyl_gears):
        if j == 0:
            continue
        tgt = [
            seed_cyl_arr[9] * 1000.0,
            seed_cyl_arr[10] * 1000.0,
            seed_cyl_arr[11] * 1000.0 + j * Z_PITCH,
        ]
        assert_component_placed(
            adapter,
            cyl,
            tgt,
            [list(seed_cyl_arr[0:3]), list(seed_cyl_arr[3:6]), list(seed_cyl_arr[6:9])],
        )
        got = component_mate_count(adapter, cyl)
        if got != 3:
            raise RuntimeError(
                f"{cyl}: {got} mates, expected 3 (radial + laddered axial"
                " + fresh mesh) -- the copy dropped or grew mates"
            )
        status = component_constrained_status(adapter, cyl)
        if status != seed_cyl_status:
            raise RuntimeError(
                f"{cyl}: constrained status {status}, seed reads"
                f" {seed_cyl_status} -- a copied or fresh mate is unsolvable"
                " or over-defining"
            )
        reledger_to_solved(adapter, cyl)

    # =============== alignment-pinion swing group (p2 engage DOF) ==============
    # Torque shaft revolute in the base-fixed pivot blocks (ch. 25 p. 66).
    ps_o = _org(adapter, pivot_shaft)
    distance_driver(
        adapter,
        named_ref(f"Axis1@{pivot_shaft}", "AXIS"),
        named_ref("Right Plane", "PLANE"),
        ps_o[0],
        label=f"torque shaft axis X d={abs(ps_o[0]):.2f}",
        verify=(pivot_shaft, ps_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Axis1@{pivot_shaft}", "AXIS"),
        named_ref("Top Plane", "PLANE"),
        ps_o[1],
        label=f"torque shaft axis Y d={abs(ps_o[1]):.2f}",
        verify=(pivot_shaft, ps_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{pivot_shaft}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        ps_o[2],
        label=f"torque shaft axial d={abs(ps_o[2]):.2f}",
        verify=(pivot_shaft, ps_o),
    )
    block_instances = grid_component_pattern(
        adapter,
        [block_screw],
        axis1="x",
        spacing1_mm=_BLOCK_SCREW_XZ[1][0] - _BLOCK_SCREW_XZ[0][0],
        instances1=2,
        axis2="z",
        spacing2_mm=_BLOCK_SCREW_XZ[2][1] - _BLOCK_SCREW_XZ[0][1],
        instances2=2,
        direction1=PatternDirection.REVERSE,
        direction2=PatternDirection.FORWARD,
        label="pinion block-screw grid",
    )
    assert_pattern_targets(
        adapter,
        block_instances,
        [[x, BLOCK_TOP_Y, z] for x, z in _BLOCK_SCREW_XZ[1:]],
        IDENTITY,
        "pinion block-screw grid",
    )
    pedestal_target = [
        _PEDESTAL_SCREW_XZ[1][0],
        Y_BASE_TOP + ARBOR_PED_FLANGE_T,
        _PEDESTAL_SCREW_XZ[1][1],
    ]
    pedestal_instances = linear_component_pattern(
        adapter,
        [pedestal_screw],
        axis="z",
        spacing_mm=_PEDESTAL_SCREW_XZ[1][1] - _PEDESTAL_SCREW_XZ[0][1],
        instances=2,
        label="arbor pedestal hold-down pattern",
    )
    assert_pattern_targets(
        adapter,
        pedestal_instances,
        [pedestal_target],
        IDENTITY,
        "arbor pedestal hold-down pattern",
    )
    # Front strap revolute on torque shaft; swing angle stays free (pinion_swing DOF).
    fb, bb = pinion_brackets["front"], pinion_brackets["back"]
    fb_o = _org(adapter, fb)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{fb}", "AXIS"),
        named_ref(f"Axis1@{pivot_shaft}", "AXIS"),
        label="pinion swing radial",
        verify=(fb, fb_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{fb}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        fb_o[2],
        label=f"pinion swing axial d={abs(fb_o[2]):.2f}",
        verify=(fb, fb_o),
    )
    angle_driver(
        adapter,
        named_ref(f"Right Plane@{fb}", "PLANE"),
        named_ref("Right Plane", "PLANE"),
        180.0 - abs(STRAP_LEAN_DEG),
        label=f"pinion swing PARK driver (p2, disengaged a={abs(STRAP_LEAN_DEG):.2f})",
        verify=(fb, fb_o),
        free_dof_key="pinion_swing",
        # Origin sits on the pivot axis (#154), so witness the top arbor bore.
        # Ry(180) flips the strap Right-plane normal to -X, making the dihedral
        # 180 - |lean| (targeting |lean| solved the far branch ~155 deg off, #211).
        witness_local=[0.0, STRAP_C2C, 0.0],
    )
    bb_o = _org(adapter, bb)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{bb}", "AXIS"),
        named_ref(f"Axis1@{pivot_shaft}", "AXIS"),
        label="pinion back strap radial",
        verify=(bb, bb_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{bb}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        bb_o[2],
        label=f"pinion back strap axial d={abs(bb_o[2]):.2f}",
        verify=(bb, bb_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{bb}", "PLANE"),
        named_ref(f"Right Plane@{fb}", "PLANE"),
        label="pinion back strap anti-spin (rigid with front)",
        verify=(bb, bb_o),
        witness_local=[0.0, STRAP_C2C, 0.0],  # off-axis witness (#154)
    )
    # Tie torque shaft spin to front strap (represents cross-pinning).
    shaft_x = component_transform(adapter, pivot_shaft)[0:3]
    strap_x = component_transform(adapter, fb)[0:3]
    if abs(abs(sum(a * b for a, b in zip(shaft_x, strap_x))) - 1.0) > 1e-6:
        raise AssertionError(
            "torque-shaft pin holes are not phased to the straps' cross holes"
        )
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{pivot_shaft}", "PLANE"),
        named_ref(f"Right Plane@{fb}", "PLANE"),
        label="torque shaft pinned to the front strap (E-a set pin)",
        verify=(pivot_shaft, ps_o),
        witness_local=[STRAP_PIVOT_BORE / 2.0, 0.0, 0.0],
    )
    # Cam-follower pins in each strap's west-edge blind seat (Axis3).
    for tag in ("front", "back"):
        cpin = cam_pins[tag]
        br = pinion_brackets[tag]
        cp_o = _org(adapter, cpin)
        coincident_mate(
            adapter,
            named_ref(f"Axis1@{cpin}", "AXIS"),
            named_ref(f"Axis3@{br}", "AXIS"),
            label=f"cam follower {tag} pressed in the edge seat",
            verify=(cpin, cp_o),
        )
        distance_driver(
            adapter,
            named_ref(f"Front Plane@{cpin}", "PLANE"),
            named_ref(f"Right Plane@{br}", "PLANE"),
            _FPIN_S0,
            label=f"cam follower {tag} seat depth d={_FPIN_S0:.2f}",
            verify=(cpin, cp_o),
        )
        # Use pin Top vs bracket Front for anti-spin (pin Right vs bracket Right
        # stays 90 deg at all spin angles, causing SolidWorks to flag it redundant).
        a_cp = component_transform(adapter, cpin)
        a_br = component_transform(adapter, br)
        cp_phase = math.degrees(
            math.acos(
                max(-1.0, min(1.0, sum(a_cp[3 + k] * a_br[6 + k] for k in range(3))))
            )
        )
        angle_driver(
            adapter,
            named_ref(f"Top Plane@{cpin}", "PLANE"),
            named_ref(f"Front Plane@{br}", "PLANE"),
            cp_phase,
            label=f"cam follower {tag} anti-spin (a={cp_phase:.2f})",
            verify=(cpin, cp_o),
        )
    for tag in ("front", "back"):
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{strap_pins[tag]}", "PLANE"),
            named_ref(f"Front Plane@{pinion_brackets[tag]}", "PLANE"),
            label=f"strap pin {tag} locked to its strap",
        )
    # Lift rod revolute in block west bores; spin stays free (pinion_cam DOF).
    lr_o = _org(adapter, lift_rod)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{lift_rod}", "AXIS"),
        named_ref(f"Axis1@{pinion_blocks[0]}", "AXIS"),
        label="lift rod revolute in the block west bores",
        verify=(lift_rod, lr_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{lift_rod}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        lr_o[2],
        label=f"lift rod axial d={abs(lr_o[2]):.2f}",
        verify=(lift_rod, lr_o),
    )
    angle_driver(
        adapter,
        named_ref(f"Top Plane@{lift_rod}", "PLANE"),
        named_ref("Right Plane", "PLANE"),
        LIFT_ROD_PARK_DEG,
        label=(
            "lift rod spin PARK driver (cams parked ecc-down, "
            f"a={LIFT_ROD_PARK_DEG:.2f})"
        ),
        verify=(lift_rod, lr_o),
        free_dof_key="pinion_cam",
        witness_local=[0.0, 5.0, 0.0],  # off-axis witness to pin branch
    )
    # Eccentric cams keyed to lift rod at CAM_ROD_PHASE_DEG (ecc-down at rest).
    for tag in ("front", "back"):
        cam = pinion_cams[tag]
        cam_o = _org(adapter, cam)
        coincident_mate(
            adapter,
            named_ref(f"Axis1@{cam}", "AXIS"),
            named_ref(f"Axis1@{lift_rod}", "AXIS"),
            label=f"pinion cam {tag} on the lift rod",
            verify=(cam, cam_o),
        )
        _cam_ax = cam_o[2] - lr_o[2]
        distance_driver(
            adapter,
            named_ref(f"Front Plane@{cam}", "PLANE"),
            named_ref(f"Front Plane@{lift_rod}", "PLANE"),
            _cam_ax,
            label=f"pinion cam {tag} set-pin axial d={_cam_ax:.2f}",
            verify=(cam, cam_o),
        )
        angle_driver(
            adapter,
            named_ref(f"Right Plane@{cam}", "PLANE"),
            named_ref(f"Right Plane@{lift_rod}", "PLANE"),
            CAM_ROD_PHASE_DEG,
            label=(f"pinion cam {tag} set-pin anti-spin (a={CAM_ROD_PHASE_DEG:.2f})"),
            verify=(cam, cam_o),
            witness_local=[0.0, 5.0, 0.0],
        )
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{cam_set_screws[tag]}", "PLANE"),
            named_ref(f"Front Plane@{cam}", "PLANE"),
            label=f"cam set screw {tag} locked in its cam's tap",
        )
    # Lever clamped parallel to lift rod so match-drilled MHA-DT-30 holes align.
    lev_o = _org(adapter, lever)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{lever}", "AXIS"),
        named_ref(f"Axis1@{lift_rod}", "AXIS"),
        label="lever clamp hub on the lift rod",
        verify=(lever, lev_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{lever}", "PLANE"),
        named_ref(f"Front Plane@{lift_rod}", "PLANE"),
        lev_o[2] - lr_o[2],
        label=f"lever axial seat d={abs(lev_o[2] - lr_o[2]):.2f}",
        verify=(lever, lev_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{lever}", "PLANE"),
        named_ref(f"Right Plane@{lift_rod}", "PLANE"),
        label="lever clamp phase (parallel to the rod: coaxial pin holes)",
        verify=(lever, lev_o),
        witness_local=[0.0, LEVER_LEN, 0.0],
    )
    lp_o = _org(adapter, lever_pin)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{lever_pin}", "AXIS"),
        named_ref(f"Axis2@{lift_rod}", "AXIS"),
        label="MHA-DT-30 on the lift rod's pin-hole axis",
        verify=(lever_pin, lp_o),
    )
    coincident_mate(
        adapter,
        named_ref(f"Right Plane@{lever_pin}", "PLANE"),
        named_ref(f"Right Plane@{lift_rod}", "PLANE"),
        label="MHA-DT-30 centred across the lift rod",
        verify=(lever_pin, lp_o),
    )
    parallel_mate(
        adapter,
        named_ref(f"Top Plane@{lever_pin}", "PLANE"),
        named_ref(f"Top Plane@{lift_rod}", "PLANE"),
        label="MHA-DT-30 anti-spin (parallel to the rod)",
        verify=(lever_pin, lp_o),
        witness_local=[0.0, 0.0, 1.0],
    )
    # Alignment pinion drum and steel arbor journaled in straps' top bores.
    ap_o = _org(adapter, align_pinion)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{align_pinion}", "AXIS"),
        named_ref(f"Axis2@{fb}", "AXIS"),
        label="alignment-pinion journaled in the straps",
        verify=(align_pinion, ap_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{align_pinion}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        ap_o[2],
        label=f"alignment-pinion axial d={abs(ap_o[2]):.2f}",
        verify=(align_pinion, ap_o),
    )
    a_ap = component_transform(adapter, align_pinion)
    a_fb = component_transform(adapter, fb)
    ap_phase = math.degrees(
        math.acos(max(-1.0, min(1.0, sum(a_ap[k] * a_fb[k] for k in range(3)))))
    )
    angle_driver(
        adapter,
        named_ref(f"Right Plane@{align_pinion}", "PLANE"),
        named_ref(f"Right Plane@{fb}", "PLANE"),
        ap_phase,
        label=f"alignment-pinion anti-spin (parked a={ap_phase:.2f})",
        verify=(align_pinion, ap_o),
    )
    arb_o = _org(adapter, pinion_arbor)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{pinion_arbor}", "AXIS"),
        named_ref(f"Axis2@{fb}", "AXIS"),
        label="pinion arbor journaled in the straps",
        verify=(pinion_arbor, arb_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{pinion_arbor}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        arb_o[2],
        label=f"pinion arbor axial d={abs(arb_o[2]):.2f}",
        verify=(pinion_arbor, arb_o),
    )
    angle_driver(
        adapter,
        named_ref(f"Right Plane@{pinion_arbor}", "PLANE"),
        named_ref(f"Right Plane@{align_pinion}", "PLANE"),
        HANDLE_TILT_DEG,
        label=f"pinion arbor anti-spin (pressed phase={HANDLE_TILT_DEG:.2f})",
        verify=(pinion_arbor, arb_o),
        witness_local=[0.0, ARBOR_HEAD_DIA / 2.0, ARBOR_HEAD_CENTER_Z],
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{grip_crossrod}", "PLANE"),
        named_ref(f"Front Plane@{pinion_arbor}", "PLANE"),
        label="grip crossrod bonded in the integral arbor head",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{arbor_collar}", "PLANE"),
        named_ref(f"Front Plane@{pinion_arbor}", "PLANE"),
        label="arbor collar spring-pinned to the arbor",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{collar_pin}", "PLANE"),
        named_ref(f"Front Plane@{arbor_collar}", "PLANE"),
        label="collar spring pin locked in the collar",
    )

    # Crank angle driver (freed operational DOF, recorded in DOF manifest).
    # Uses an angle mate rather than a single-coordinate distance driver, which
    # is singular at BDC (straight down, ch. 30) and reports over-defined.
    # Verifies against the offset handle origin because the arm origin lies on
    # the spin axis.
    handle_o = _org(adapter, handle)
    a_arm = component_transform(adapter, arm)
    crank_angle = math.degrees(math.acos(max(-1.0, min(1.0, a_arm[0]))))
    angle_driver(
        adapter,
        named_ref(f"Right Plane@{arm}", "PLANE"),
        named_ref("Right Plane", "PLANE"),
        crank_angle,
        label=f"crank angle PARK driver (reproducibility lock; freed in default "
        f"build; BDC a={crank_angle:.2f})",
        verify=(handle, handle_o),
        free_dof_key="crank_angle",
    )

    # Run as-built gates (4 free DOFs by component family, interference, and
    # 64T/post clearance) on save's final deep rebuild (resolve=False) rather
    # than paying for a second ForceRebuild3 (~78 s + 62 s p50); exploding and
    # collapsing adds no mates and restores transforms to 1e-9.
    def _certify_as_built(solved_adapter) -> None:
        assert_free_dof_necessity(
            solved_adapter,
            4,
            resolve=False,
            required_stems=(
                "dt-crankshaft",
                "dt-cone-swing-platform",
                "dt-pinion-bracket",
                "dt-pinion-lift-rod",
            ),
        )
        check_no_interference(
            solved_adapter,
            allowed_pairs=ALLOWED_PAIRS,
        )
        gear64_post_measure.measure(
            solved_adapter,
            post_origin=tuple(_PPOST),
            gear_offset=GEAR64_POST_OFFSET,
            stack_air=STACK_POSE_SHIFT,
        )

    for settings in (bank_settings, drum_station_setting):
        _author_setting_references(adapter, settings)
    apply_custom_properties(
        adapter,
        {
            **assembly_title_properties(ASM_NAME),
            "Revision Description": "Initial release",
            "Material": "SEE COMPONENT DRAWINGS",
            "Material Specification": "SEE COMPONENT DRAWINGS",
            "Finish": "SEE COMPONENT DRAWINGS",
            "Quantity": "1",
            "Drawn By": DRAWN_BY,
        },
    )
    # Author explode in both drawing configurations (small views use Default Simplified).
    _require_collar_pin_in_collar_hole(adapter, collar_pin, arbor_collar)

    def _create_drawing_explode(configuration: str) -> None:
        names = bind_component_selectors(
            adapter.currentModel, ("@SwingStopScrew:1", "@FootScrew:1")
        )
        create_drive_train_explode(
            adapter,
            {
                collar_pin: COLLAR_PIN_ROLE,
                names["@SwingStopScrew:1"]: "SwingStopScrew:1",
                names["@FootScrew:1"]: "FootScrew:1",
            },
            configuration,
        )

    author_in_drawing_configurations(adapter, ASM_NAME, _create_drawing_explode)
    return save_assembly_and_images(
        adapter, ASM_NAME, solved_gates=_certify_as_built, dof_manifest=True
    )


if __name__ == "__main__":
    sys.exit(run_build(build))

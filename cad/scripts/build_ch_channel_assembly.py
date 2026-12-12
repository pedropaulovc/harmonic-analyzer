r"""Reproduction script: channel subassembly (book ch. 13-17; 20 channels).

Complete 20-channel motion chain between the drive train and output: connecting
rods on integral cams, rocker-arm seesaw bank on its pivot shaft, amplitude
bars rising along the spine, and top-lever bank on its fulcrum shaft with
channel springs anchored by stock eyebolts threaded into the summing plate.
174 components (8 * CHANNELS + 14), in machine frame (#151: crank at -X,
output side at -Z):

* pivot-shaft x1 at (72.9, 253.8) along Z (plain domed rod held by two ear set
  screws on flats, ``rocker_bank_layout``; arms float on it, each located by
  its connecting rod, #3114) and fulcrum-shaft x1 at (199.9, 1061.3932), plain
  Ø6.35 x 166.4 domed 1.025 proud of each keeper lug with +Y set-screw flats.
* pivot-bracket x2 (MHA-CH-08; 2026-09 photo re-derive, ch14 page002_img01/img07;
  feet outboard per 2026-10-09 sketch, one part serves both sides, #1341),
  bracket-hold-down-screw x2 (MHA-CH-VN-57, ``rocker_bracket_seat_layout``),
  and sh-vn-arbor-set-screw x2 (MHA-SH-VN-54).
* fulcrum-keeper x2 (MHA-CH-07; ch17 p.40 / ch30 p008; 2026-08-02; lug
  mid-planes at (199.9, STACK_MID_Z ± 75.0)), frame-side-screw x2
  (MHA-CH-VN-52, #2-56 taps at STACK_MID_Z ± 83.0, lever-bank mid-plane z
  -0.504), and fulcrum-set-screw x2 (MHA-CH-VN-55, #1-72).
* rocker-arm x20, connecting-rod x20, amplitude-bar x20, channel-lever x20
  (2026-09-02 integral hubs; lever hubs touch face-to-face at station pitch,
  shorter rocker hubs stand clear on their stations, #3114), sh-vn-pivot-pin
  x40 (MHA-SH-VN-58, McMaster 90145A299 5/64 dowels: RodPin lock-mated to rod,
  BarPin lock-mated to bar), channel-spring-installed x20 (McMaster 9432K31,
  one part with per-length configurations, #1610), and spring-hook x20
  (McMaster 9489T111 eyebolts threaded directly into summing plate without nuts).

At crank home the integral cam lobes stand vertical (+1.5 deg tooth-in-gap
lock, #749). ``channel_kinematics`` solves rod, rocker, bar, and lever poses
(neutral lever tilt -0.002 deg). ``settled_spring_seats`` supplies the fixed
measured spring placements per amplitude; eye centres are not pin-contact
points, and lower-anchor engagement and clearances are gated at the top level.

Orientation: each amplitude bar rotates Ry(-90) in machine frame so its end
slots and Ø2 top pin hole run along Z; spring end-hooks sit perpendicular to
the lever face. Channel stations are z_j = -69.0839 + 7.62 j (.300 in pitch,
#1038). Flat connecting rods place cam, rod, arm, bar, lever, and spring
mid-planes at z_j + ARM_MID_DZ (-3.81, #743).

Mate scheme:
  * Radial joints use axis-to-axis coincident mates; rocker is each channel's
    Z anchor (ch 0 on Front datum, j >= 1 at j * PITCH off ch 0 rocker, #3114),
    and rod, lever, and bar (MidWidth plane) sit coincident to their rocker's
    mid-plane.
  * Fulcrum shaft, brackets, keepers, screws, springs, and hooks are fixed at
    their authored or measured transforms.
  * Each channel keeps 3 free operational DOF (rocker swing, rod follow, bar
    amplitude), recorded to ``.channel.dof.json`` for verify:kinematics. The
    lever is coupled to the rocker via the J5 foot-on-arc distance mate.
  * Allowed overlaps are limited to pressed pins and ear set-screw threads
    (``_ch_channel_interference``).

Only seed channels (ch 0 plus the first channel >= 1 of each distinct
amplitude) are authored mate-by-mate; remaining channels use ``CopyWithMates2``
on the 4-part, 9-mate slice (see ``_cwm.py``), re-pointing J1a to channel 0's
rocker at j * PITCH (Repeat=false + NewEntityToMateTo). Copies are driven to
their design poses with transient drivers, freed, verified from the model, and
re-ledgered. Pivot pins stay outside the slice and lock-mate after all chains
are solved.

Cams live in ``dt-drive-train.SLDASM``; frame, supports, and top-frame ring in
``fr-frame.SLDASM``. Cross-subassembly fits are checked at the top level (M6.5).
Dimensions: cad/DIMENSIONS.md ch. 14 layout and "Channel & top-frame layout".

Run (SolidWorks already open)::

    uv run python cad\scripts\build_ch_channel_assembly.py
"""

from __future__ import annotations

import functools
import math
import sys
import time
from typing import Any, Literal

import _config
import _telemetry
import channel_kinematics
import settled_spring_seats
from _check import check, log
from _com import UNDER_CONSTRAINED, _early_bound
from _custom_properties import apply_custom_properties
from _session import run_build
from _dimensions import drive_dimension, set_global
from _document_units import apply_package_model_units
from _drawing_marks import DRAWN_BY, mark_dimensions_for_drawing
from _drawing_precision import apply_drawing_precision
from _drawing_tolerances import (
    set_dimension_bilateral_tolerance,
    set_dimension_symmetric_tolerance,
)
from _feature_tree import name_last_feature
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _ch_channel_explode import create_channel_explode
import ch_channel_assembly_spec as settings_spec
from fr_top_frame_spec import BORE_DIA as SOCKET_BORE_DIA
from _assembly_contract import assembly_contract
from _assembly import (
    activate_assembly_contract,
    author_in_drawing_configurations,
    assembly_title_properties,
    assert_component_placed,
    assert_free_dof_necessity,
    check_no_interference,
    coincident_mate,
    collected_dof_specs,
    component_named_ref,
    component_transform,
    delete_assembly_feature,
    distance_driver,
    lock_mate,
    named_ref,
    place_component,
    place_components_batch,
    reledger_to_solved,
    reset_dof_manifest,
    save_assembly_and_images,
    spin_driver,
    world_point,
    write_dof_manifest,
)
from _native_spring_contact import assert_assembly_spring_contacts
from _ch_channel_interference import ALLOWED_PAIRS
from _cwm import (
    component_constrained_status,
    component_mate_count,
    component_mate_dump,
    copy_with_mates,
    external_mate_rows,
    mates_with_owners,
    resolve_entity,
)
from _transforms import (
    ROT_Y_180,
    ROT_Y_POS90,
    compose_rows,
    euler_from_rows,
    rows_from_euler,
)
from _cone_axis_constants import (
    CHANNEL_Z0,
    MECHANISM_Z_SHIFT,
)
from ch_fulcrum_keeper_spec import (
    FOOT_H as KEEPER_FOOT_H,
    FULCRUM_KEEPER_CENTRE_Z,
    KEEPER_SCREW_Z_OFF,
    KEEPER_Z_OFF,
    LUG_HALF_T as KEEPER_LUG_HALF_T,
    SHAFT_AXIS_H as KEEPER_SHAFT_AXIS_H,
)
from ch_fulcrum_shaft_spec import (
    FLAT_HEIGHT as FULCRUM_FLAT_HEIGHT,
    FLAT_PITCH as FULCRUM_FLAT_PITCH,
)
from dt_cylinder_gear_spec import CAM_THICKNESS as CYL_CAM_THICKNESS
from dt_cylinder_gear_spec import FACE_WIDTH as CYL_FACE_WIDTH
from dt_cylinder_gear_spec import ECCENTRICITY as CAM_ECC  # cam lobe throw (mm)
# Imported from pure-data specs (never the part builders, which pull drawing
# notes into this assembly's cache key, codex #354) so link lengths stay synced.
from ch_connecting_rod_spec import CENTER_DISTANCE as ROD_C2C
from ch_connecting_rod_spec import FORK_THICKNESS as ROD_FORK_THICKNESS
import sh_vn_pivot_pin_bar_spec as _bar_pin
import sh_vn_pivot_pin_rod_spec as _rod_pin
from _rocker_interface import ROD_HOLE_X as ARM_ROD_HOLE_X
from _rocker_interface import ROD_HOLE_Y as ARM_ROD_PIN_LOCAL_Y  # bottom-arc y + 5.3 (ch14 fan photo)
from _rocker_interface import PIVOT_MID_Y as ARM_PIVOT_LOCAL_Y  # 8.0: strap mid-depth at pivot
# ROD_HOLE_Y (15.30) sits above pivot (8.0); channel_kinematics.arc_geometry
# accounts for the 3.28 deg intrinsic lever angle so J2 stays on the cam.
from _rocker_interface import CENTER_Y as ARM_ARC_CENTER_LOCAL_Y  # 816: arc centre above origin
from channel_frame_geom import (  # machine-frame shaft axes + cam home, shared with error_budget
    CAM_HOME_PHASE_DEG,
    CAM_SHAFT_XY,
    LEVER_FULCRUM_XY as FULCRUM,
    ROCKER_PIVOT_XY as PIVOT,
)

ASM_NAME = "ch-channel"

# --- machine stations -------------------------------------------------------
import os  # noqa: E402

# Channels built: defaults to machine.yaml channels.active_count (20 for full
# machine; lower for fast debug iterations). CHANNEL_COUNT env overrides for tests.
CHANNELS = int(os.environ.get("CHANNEL_COUNT", str(_config.active_count())))

Z0 = _config.machine("channels", "station_z0_mm")  # channel 0 gear plane (machine.yaml)
PITCH = _config.machine("channels", "station_pitch_mm")
if abs(Z0 - CHANNEL_Z0) > 1e-9:
    raise AssertionError(
        f"channels.station_z0_mm {Z0:g} != installation contract {CHANNEL_Z0:g}"
    )
from rocker_bank_layout import ARM_MID_DZ  # noqa: E402  (cam/rod/arm/bar/lever mid-plane at z_j + ARM_MID_DZ)

# Cam/rod-ring mid-plane sits half the cylinder gear's stacking thickness south
# of z_j, centred in the closed slot between gear j and gear j-1 (#743).
CAM_DZ = -(CYL_FACE_WIDTH + CYL_CAM_THICKNESS) / 2.0
# Flat connecting rod puts cam, rod, and arm on one mid-plane (required for
# the J2 coincident mid-plane mate).
if abs(CAM_DZ - ARM_MID_DZ) > 1e-9:
    raise AssertionError(
        f"cam / rod mid-plane z_j{CAM_DZ:+.5f} != arm mid-plane z_j{ARM_MID_DZ:+.5f}"
    )
# Rod pivot pin sits flush with both fork faces, lock-mated to the rod Front plane.
if abs(_rod_pin.PIN_INSTALLED_LENGTH - ROD_FORK_THICKNESS) > 1e-9:
    raise AssertionError(
        f"rod pivot pin length {_rod_pin.PIN_INSTALLED_LENGTH:g} != fork thickness"
        f" {ROD_FORK_THICKNESS:g}"
    )

# --- rocker bank ------------------------------------------------------------
# PIVOT (72.9, 253.8) from channel_frame_geom. Pivot-to-rod-pin lever is
# (127.37, 15.30 - 8.0 = 7.30), length 127.583, intrinsic angle beta = 3.2813
# deg (subtracted in channel_kinematics.arc_geometry to recover arm tilt).

# --- drive interface (default state) ----------------------------------------
# CAM_HOME_PHASE_DEG, X_DRUM, Y_DRIVE come from channel_frame_geom (shared with
# error_budget). MHA-DT-12 cuts its lobe half a pitch clockwise of the crest so
# the drive train's +1.5 deg lock leaves the lobe vertical at home (#749).
X_DRUM, Y_DRIVE = CAM_SHAFT_XY
RING_CENTER = (
    X_DRUM + CAM_ECC * math.sin(math.radians(CAM_HOME_PHASE_DEG)),
    Y_DRIVE + CAM_ECC * math.cos(math.radians(CAM_HOME_PHASE_DEG)),
)  # Shared cone-line height; rod length tracks this cam centre.
# ROD_C2C (ch_connecting_rod_spec.CENTER_DISTANCE) closes the link with the
# rocker level (ch14 0-crank end views; GT triangulation -59.9 vs -60) and the
# rod leaning channel_kinematics.ROD_LEAN_DEG (0.082 deg, #749; delegated
# ruling 2026-11-20, no precedent, owner review #2144).

# --- amplitude bars ---------------------------------------------------------
# Imported from ch_amplitude_bar_spec (shared with offline error_budget).
from ch_amplitude_bar_spec import (  # noqa: E402
    BAR_WIDTH,  # 6.35 square section
    TOP_PIN_Y as BAR_TOP_PIN_Y,  # 801.9432
)
# Bar pivot pin sits flush with both bar faces, centred on the top pin bore and
# lock-mated to the bar.
if abs(_bar_pin.PIN_INSTALLED_LENGTH - BAR_WIDTH) > 1e-9:
    raise AssertionError(
        f"bar pivot pin length {_bar_pin.PIN_INSTALLED_LENGTH:g} != bar width"
        f" {BAR_WIDTH:g}"
    )

# --- lever bank -------------------------------------------------------------
# FULCRUM (199.9, 1061.3932) from channel_frame_geom; lever dims from
# ch_channel_lever_spec (shared with error_budget.nominal()).
from ch_channel_lever_spec import (  # noqa: E402
    BAR_PIN_X as LEVER_BAR_PIN_X,  # 127.0, fulcrum -> bar-pin c2c, 5"
    LEVER_THICKNESS,  # .118
    TIP_RADIUS as LEVER_END_HALF,  # spring hole in the full-height rounded end
)

# --- supports / mounts ------------------------------------------------------
SUPPORT_APEX_Y = 228.6
CHANNEL_BANK_REAR_SHIFT = MECHANISM_Z_SHIFT
# Rocker pivot brackets, shaft, and set screws (#948, PR #1292; user
# 2026-10-10; #3114; rocker_bank_layout). Arms float clear of both ears
# (END_FLOAT); one MHA-SH-VN-54 set screw per ear holds the shaft on its flat.
# Feet run outboard toward the rocker-arm-support's +-90.25 end faces.
from rocker_bank_layout import (  # noqa: E402
    NORTH_EAR_INNER_Z,
    PIVOT_BRACKET_Z,
    PIVOT_SHAFT_FLAT_STATIONS,
    PIVOT_SHAFT_NORTH_Z,
    RUNNING_FLOOR as _ROCKER_RUNNING_FLOOR,
    SOUTH_EAR_INNER_Z,
    SOUTH_END_INSET as _SHAFT_SOUTH_END_INSET,
    STACK_MID_Z as _STACK_MID_Z,
    hub_mid_z,
)
from ch_pivot_shaft_spec import FLAT_DEPTH as _PIVOT_FLAT_DEPTH  # noqa: E402
from ch_pivot_shaft_spec import SHAFT_DIA as _PIVOT_SHAFT_DIA  # noqa: E402
import ch_pivot_bracket_spec as _bracket_spec  # noqa: E402

# Pivot shaft origin is its north cylinder end (body runs toward -Z).
PIVOT_SHAFT_Z = PIVOT_SHAFT_NORTH_Z
if abs(_STACK_MID_Z - (Z0 + ARM_MID_DZ + 19 * PITCH / 2.0)) > 1e-9:
    raise AssertionError(
        "rocker_bank_layout's stack mid-plane is not the channel stations'"
    )
if any(abs(hub_mid_z(j) - (Z0 + PITCH * j + ARM_MID_DZ)) > 1e-9 for j in (0, 19)):
    raise AssertionError(
        "rocker_bank_layout's hub stations are not the channel stations"
    )
# The shaft is the fixed seed, so a wrong origin would fail silently: its
# north end is flush with the north ear's outer face.
if abs(PIVOT_SHAFT_Z - (PIVOT_BRACKET_Z[1] + _bracket_spec.EAR_T / 2.0)) > 1e-9:
    raise AssertionError("pivot shaft's north end is not flush with the north ear")
# Each flat (a station from the north end, the body running -Z) lies under its
# ear's apex set screw: the north one on its ear's mid-plane, the south one
# off it by the shaft's south-end inset (the .XX overall length is shorter
# than the ear span; rocker_bank_layout carries it in the cup's window).
if any(
    abs(PIVOT_SHAFT_Z - station - ear_z) > 1e-9
    for station, ear_z in zip(
        PIVOT_SHAFT_FLAT_STATIONS,
        (PIVOT_BRACKET_Z[0] + _SHAFT_SOUTH_END_INSET, PIVOT_BRACKET_Z[1]),
        strict=True,
    )
):
    raise AssertionError("a pivot shaft flat is not under its ear's set screw")
# The end arms, placed on their stations, clear the ears placed at
# PIVOT_BRACKET_Z: no hub bears on an ear (#3114).
from ch_rocker_arm_spec import HUB_LENGTH as _ROCKER_HUB_LENGTH  # noqa: E402

if (
    min(
        hub_mid_z(0) - _ROCKER_HUB_LENGTH / 2.0 - SOUTH_EAR_INNER_Z,
        NORTH_EAR_INNER_Z - (hub_mid_z(19) + _ROCKER_HUB_LENGTH / 2.0),
    )
    < _ROCKER_RUNNING_FLOOR
):
    raise AssertionError("an end rocker hub does not clear its bracket ear")
# Apex set screws (MHA-SH-VN-54, user 2026-10-10): cup end at part origin,
# axis along +Y (build_sh_vn_arbor_set_screw). Placed at identity at the
# modelled flat height (matching build_dt_drive_train_assembly SET_SCREW_TIP_Y).
from sh_vn_arbor_set_screw_spec import LENGTH as _SET_SCREW_LEN  # noqa: E402
from sh_vn_arbor_set_screw_spec import THREAD as _SET_SCREW_THREAD  # noqa: E402

if _SET_SCREW_THREAD != _bracket_spec.SET_SCREW_THREAD:
    raise AssertionError("the ears' apex tap is not the MHA-SH-VN-54 thread")
SET_SCREW_TIP_Y = PIVOT[1] + _PIVOT_SHAFT_DIA / 2.0 - _PIVOT_FLAT_DEPTH
if abs(SUPPORT_APEX_Y + _bracket_spec.BORE_H - PIVOT[1]) > 1e-9:
    raise AssertionError("pivot bracket bore is off the rocker pivot axis")
# In service the screw drives the shaft down onto the bore's bottom, so the
# installed cup sits this far below the modelled one.
SET_SCREW_SHAFT_DROP = (_bracket_spec.BORE_DIA - _PIVOT_SHAFT_DIA) / 2.0
# Each socket's height over its ear's arch apex (modelled; installed less the
# drop): negative since #1371 lifted the apex 1.80, so the socket sits 1.17
# down the tap. Axially the screw lies inside its ear, the tap's worst-case
# walls to both faces (ch_pivot_bracket_spec.SET_SCREW_WALLS_MIN) being
# positive, so the ch0 / ch19 amplitude bars, which stay outside the ears' z
# bands, pass it as they pass the ears.
SET_SCREW_PROUD = SET_SCREW_TIP_Y + _SET_SCREW_LEN - (
    SUPPORT_APEX_Y + _bracket_spec.EAR_TOP_Y
)
SET_SCREW_PROUD_INSTALLED = SET_SCREW_PROUD - SET_SCREW_SHAFT_DROP
if min(_bracket_spec.SET_SCREW_WALLS_MIN.values()) <= 0.0:
    raise AssertionError("an apex set screw breaks out of its ear's faces")
# Bracket hold-downs (#743 PR2): one MHA-CH-VN-57 (#8-32 x 5/8 fillister, owner
# Q13c) per bracket, through its #8 close-clearance foot hole into the support's
# transferred seat. rocker_bracket_seat_layout owns the seats and their
# worst-case stack, ch_pivot_bracket_sides the head's clearance to the ear;
# here the screw they assumed must be the part placed, the brackets must stand
# on the support's centreline, each head must sit on its foot, and the hole
# must clear the screw's under-head junction fillet (P/10 in the fillister
# recipe, diag_mcmaster_fillister), which a #19 caught (r743-3C).
from ch_vn_bracket_hold_down_screw_spec import (  # noqa: E402
    _PITCH as _HDSCREW_PITCH,
    HEAD_DIA as _HDSCREW_HEAD_DIA,
    SHANK_LEN as _HDSCREW_LEN,
    THREAD as _HDSCREW_THREAD,
)
from ch_pivot_bracket_spec import (  # noqa: E402
    HOLD_DOWN_HOLE_SPEC as _BRACKET_HOLE_SPEC,
    HOLE_DIA as _BRACKET_HOLE_DIA,
)
import ch_pivot_bracket_sides as _bracket_sides  # noqa: E402
from fr_rocker_arm_support_spec import SUPPORT_WORLD_X as _SUPPORT_WORLD_X  # noqa: E402
from rocker_bracket_seat_layout import (  # noqa: E402
    SCREW_LENGTH as _SEAT_SCREW_LENGTH,
    SCREW_MAJOR_DIA as _SEAT_SCREW_MAJOR_DIA,
    SCREW_THREAD as _SEAT_SCREW_THREAD,
    SEAT_MACHINE_XZ as BRACKET_SCREW_XZ,
)

if (
    _HDSCREW_THREAD != _SEAT_SCREW_THREAD
    or abs(_HDSCREW_LEN - _SEAT_SCREW_LENGTH) > 1e-9
):
    raise AssertionError("rocker_bracket_seat_layout's screw is not the MHA-CH-VN-57 placed")
if abs(PIVOT[0] - _SUPPORT_WORLD_X) > 1e-9:
    raise AssertionError("pivot brackets are off the rocker-arm-support's centreline")
BRACKET_HOLE_FILLET_CLEARANCE = (
    _BRACKET_HOLE_DIA - _SEAT_SCREW_MAJOR_DIA
) / 2.0 - _HDSCREW_PITCH / 10.0
if _BRACKET_HOLE_SPEC.kind != "clearance" or not (
    BRACKET_HOLE_FILLET_CLEARANCE > 0.0 and _BRACKET_HOLE_DIA < _HDSCREW_HEAD_DIA
):
    raise AssertionError(
        "bracket foot hole does not pass the #8 screw and its junction fillet"
        " under its head"
    )
if _bracket_sides.HOLE_Z + _HDSCREW_HEAD_DIA / 2.0 > _bracket_sides.FOOT_Z1:
    raise AssertionError("the bracket hold-down head overhangs its foot end")
if [z for _x, z in BRACKET_SCREW_XZ] != [
    _bracket_sides.HOLE_MACHINE_Z[name] for name in _bracket_sides.SIDES
]:
    raise AssertionError("the hold-down screws are not over the brackets' holes")
# The keepers seat 0.0002 above MHA-FR-02's rail top (1036.1932; the float
# Main accepted on #2127, derived from the plane in top_frame_plane).
from top_frame_plane import FULCRUM_KEEPER_SEAT_Y as RAIL_TOP_Y  # noqa: E402

# The fulcrum shaft and both end keepers centre on the lever bank's mid-plane
# (ch_fulcrum_keeper_spec, one source with the top frame's keeper taps).
FULCRUM_SHAFT_Z = FULCRUM_KEEPER_CENTRE_Z
if abs(FULCRUM_SHAFT_Z - _STACK_MID_Z) > 1e-9:
    raise AssertionError("fulcrum keeper centre is not the lever bank mid-plane")
# Part +X (outboard) -> machine +Z for the rear keeper; ROT_Y_POS90 maps
# +X -> machine -Z for the flipped front keeper.
ROT_Y_NEG90 = [[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]]
# Fulcrum end keepers (MHA-CH-07; ch17 p.40 / ch30 p008). Each lug inner face
# floats clear of the lever-hub bank (-76.704 / +75.696; 0.508 float with
# KEEPER_Z_OFF = 3.180 in, #1038 re-pitch).
from ch_channel_lever_spec import HUB_LENGTH as LEVER_HUB_LENGTH  # noqa: E402

KEEPER_HUB_FLOAT_MIN = 0.25
_LEVER_BANK_Z = (
    hub_mid_z(0) - LEVER_HUB_LENGTH / 2.0,
    hub_mid_z(_config.machine("channels", "count") - 1) + LEVER_HUB_LENGTH / 2.0,
)
KEEPER_HUB_FLOAT = (
    _LEVER_BANK_Z[0] - (FULCRUM_SHAFT_Z - KEEPER_Z_OFF + KEEPER_LUG_HALF_T),
    (FULCRUM_SHAFT_Z + KEEPER_Z_OFF - KEEPER_LUG_HALF_T) - _LEVER_BANK_Z[1],
)
if min(KEEPER_HUB_FLOAT) < KEEPER_HUB_FLOAT_MIN:
    raise AssertionError(
        f"keeper lug float to the lever-hub bank {KEEPER_HUB_FLOAT} <"
        f" {KEEPER_HUB_FLOAT_MIN}"
    )
# Foot screws (frame-side-screw MHA-CH-VN-52) at the outboard foot centres,
# KEEPER_SCREW_Z_OFF off the centre. The under-head plane is the keeper's .227
# stepped foot top (#3744 Panel F); the screws thread the top-frame's tapped
# #2-56 holes (build_fr_top_frame.py KeeperTaps).
KEEPER_SCREW_SEAT_H = KEEPER_FOOT_H
# Set screws (MHA-CH-VN-55): cup point down on each shaft flat, on the keeper's
# crown tap axis (the lug mid-plane, over the shaft axis).
SET_SCREW_SEAT_Y = FULCRUM[1] + FULCRUM_FLAT_HEIGHT
if abs(FULCRUM[1] - (RAIL_TOP_Y + KEEPER_SHAFT_AXIS_H)) > 1e-9:
    raise AssertionError("keeper shaft axis is not on the lever fulcrum line")
# The amplitude bar shortens with the keepers (ch_amplitude_bar_spec), so the
# fulcrum keeps the 2026-08-02 contract's 259.45 rise over the bar's foot axis
# (1061.4 - 801.95): the d=0 rest pose, and every channel spring seat with it,
# translates rigidly with the top-frame plane.
if abs(FULCRUM[1] - BAR_TOP_PIN_Y - 259.45) > 1e-9:
    raise AssertionError("the amplitude bar's top pin no longer tracks the fulcrum")
if abs(FULCRUM_FLAT_PITCH / 2.0 - KEEPER_Z_OFF) > 1e-9:
    raise AssertionError("fulcrum shaft flats are not under the keeper crown taps")

# --- purchased channel springs and retained lower anchors ------------------
import ch_vn_channel_spring_installed_spec as spring_part  # noqa: E402
import ch_channel_lever_spec  # noqa: E402
import ch_vn_channel_spring_stock_geom as spring_stock  # noqa: E402
import spring_mount_geom as spring_mounts  # noqa: E402
import ch_vn_spring_hook_spec  # noqa: E402
import sm_summing_lever_interface as sm_summing_lever_spec  # noqa: E402
from stock_anchor_geom import ANCHOR_9489T111  # noqa: E402

# Bushing OD faces (Ø10/Ø12 vs Ø6.35 shaft) are the unambiguous concentric
# references in the inter-channel gap.
from _hole_spec import blind_cut_dia_mm  # noqa: E402
from ch_channel_lever_spec import HUB_LENGTH as LEVER_HUB_LENGTH  # noqa: E402
from ch_pivot_bracket_spec import FOOT_H as PIVOT_BRACKET_FOOT_H  # noqa: E402

IDENTITY = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]


def rot_z_rows(deg: float) -> list[list[float]]:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]]


def z_station(j: int) -> float:
    return Z0 + PITCH * j


# --- mate scheme (validated single-channel probe) ---------------------------
# Off-pivot bore locals (mm, part frame) used by the spin drivers + world_point.
ROCKER_ROD_BORE_LOCAL = [
    ARM_ROD_HOLE_X,
    ARM_ROD_PIN_LOCAL_Y,
    0.0,
]  # rocker Axis2 (rod pin)
ROD_STRAP_BORE_LOCAL = [0.0, 0.0, 0.0]  # rod Axis1 (cam ring centre = origin)
ROD_PIN_BORE_LOCAL = [0.0, ROD_C2C, 0.0]  # rod Axis2 (rocker pin = swing pivot)
LEVER_BAR_PIN_BORE_LOCAL = [LEVER_BAR_PIN_X, 0.0, 0.0]  # lever Axis2 (bar pin)
BAR_TOP_PIN_LOCAL = [
    BAR_WIDTH / 2.0,
    BAR_TOP_PIN_Y,
    BAR_WIDTH / 2.0,
]  # bar Axis1 (swing pivot; 808.2932 - 6.35)
BAR_FOOT_LOCAL = [
    BAR_WIDTH / 2.0,
    0.0,
    BAR_WIDTH / 2.0,
]  # bar Axis2 (foot, ~802 mm arm)

# --- CopyWithMates2 slice replication (PR #220) -----------------------------
# Each channel's 4 moving parts and 9 mates form one repeatable slice: author
# once per distinct amplitude (seed), then replicate remaining channels with
# CopyWithMates2 (~1-2 s vs ~12-20 s per channel). Contract lives in _cwm.py.
CHAIN_PARTS = ("ch-rocker-arm", "ch-connecting-rod", "ch-amplitude-bar", "ch-channel-lever")
# Part prefixes a slice mate can reference; root planes map to "ROOT".
_CWM_PREFIXES = set(CHAIN_PARTS) | {
    "ch-pivot-shaft",
    "ch-fulcrum-shaft",
}


def _copied_chain_instances(adapter: Any, j: int) -> dict[str, str]:
    """Return the chain instances created by CopyWithMates2 for channel ``j``.

    Each channel owns ``f"{part}-{j + 1}"`` in channel order (same numbering as
    ``cylinder-gear-{j + 1}``). Direct ``GetComponentByName`` lookups (~10 ms)
    avoid ``GetComponents(True)`` scans (~1.0 s each, ~100 s across 18 copies),
    verifying that ``j + 1`` exists and ``j + 2`` does not under one span.
    """
    with _telemetry.span("cwm.copied_instances", channel=j) as csp:
        asm = _early_bound(adapter.currentModel, "IAssemblyDoc")
        comps: dict[str, str] = {}
        for part in CHAIN_PARTS:
            name = f"{part}-{j + 1}"
            if asm.GetComponentByName(name) is None:
                raise RuntimeError(
                    f"ch{j:02d} copy: expected instance {name!r} is absent -- the"
                    f" copy did not create its {part}, or channel instances are no"
                    " longer numbered one-per-channel in channel order"
                )
            extra = f"{part}-{j + 2}"
            if asm.GetComponentByName(extra) is not None:
                raise RuntimeError(
                    f"ch{j:02d} copy: unexpected instance {extra!r} already exists"
                    f" -- the copy created more than one {part}, or the"
                    " one-instance-per-channel numbering rule has broken"
                )
            comps[part] = name
        csp.set_attribute("components", len(comps))
        csp.set_attribute("lookups", 2 * len(CHAIN_PARTS))
    return comps


# Free-build slice: 9 mates (J1, J2, J4, J3 radial+axial, plus J5), with 3
# external mates (J1 radial on pivot-shaft, J1a axial dim, J4 radial on
# fulcrum-shaft). Verified by the slot audit below.
SLICE_MATES = 9
SLICE_EXTERNAL = 3
# Debug instrumentation for the copy path: per-part pose readbacks and PNG
# snapshots (HARMONIC_CWM_DEBUG=1).
_CWM_DEBUG = bool(os.environ.get("HARMONIC_CWM_DEBUG"))


def _debug_png(adapter: Any, tag: str) -> None:
    """Export front and isometric PNGs of the current model state under
    ``cad/out/png/cwm-debug/`` (``HARMONIC_CWM_DEBUG=1`` only)."""
    if not _CWM_DEBUG:
        return
    from _paths import OUT_PNG

    out = OUT_PNG / "cwm-debug"
    out.mkdir(parents=True, exist_ok=True)
    for view in ("front", "isometric"):
        path = (out / f"{tag}_{view}.png").resolve()
        adapter.export_image(
            {
                "file_path": str(path),
                "format_type": "png",
                "width": 1600,
                "height": 1000,
                "view_orientation": view,
            }
        )
        log(f"  DEBUG png -> {path}")


def _org(adapter, name: str) -> list[float]:
    """A component's current origin (mm) in the assembly frame."""
    a = component_transform(adapter, name)
    return [a[9] * 1000.0, a[10] * 1000.0, a[11] * 1000.0]


def _revolute(
    adapter,
    comp: str,
    axis_a,
    axis_b,
    *,
    off_axis_name: str,
    off_axis_local: list[float],
    pivot_xy: tuple[float, float],
    label: str,
    axial: tuple = ("datum",),
    free_spin: str | None = None,
    pin_spin: bool = True,
) -> Any:
    """Build one revolute joint at its on-solution pose.

    Radial mate uses axis-to-axis coincident (AddMate5 rejects concentric on
    two axes, and shaft O.D. picks are view-dependent, #916), followed by the
    axial Z seat and optional ``spin_driver`` on an off-pivot bore.

    ``axial`` modes (#110 neighbour-chaining idiom):
    * ``("datum",)``: distance from part Front plane to assembly Front datum
      (channel 0's rocker).
    * ``("coincident", sibling)``: coincident mid-plane to a sibling in the
      same channel slice.
    * ``("distance", neighbor, d)``: distance ``d`` to a neighbour's Front plane.

    ``free_spin`` records the spin in the DOF manifest without authoring it;
    ``pin_spin=False`` skips the spin driver when another mate closes the DOF
    (e.g. J5 foot-on-arc coupling for the lever). Returns the spin mate dict or
    ``None``.
    """
    tgt = _org(adapter, comp)
    # Capture spin target at the placed design pose before mating so sub-mm
    # solver drift is not baked into the target.
    off_design = world_point(adapter, comp, off_axis_local)
    coincident_mate(
        adapter, axis_a, axis_b, label=f"{label} radial", verify=(comp, tgt)
    )
    part_plane = named_ref(f"Front Plane@{comp}", "PLANE")
    kind = axial[0]
    if kind == "datum":
        distance_driver(
            adapter,
            part_plane,
            named_ref("Front Plane", "PLANE"),
            tgt[2],
            label=f"{label} axial d={abs(tgt[2]):.2f}",
            verify=(comp, tgt),
        )
    elif kind == "coincident":
        coincident_mate(
            adapter,
            part_plane,
            named_ref(f"Front Plane@{axial[1]}", "PLANE"),
            label=f"{label} axial coincident mid-plane <- {axial[1]}",
            verify=(comp, tgt),
        )
    elif kind == "distance":
        distance_driver(
            adapter,
            part_plane,
            named_ref(f"Front Plane@{axial[1]}", "PLANE"),
            axial[2],
            label=f"{label} axial d={abs(axial[2]):.2f} <- neighbor {axial[1]}",
            verify=(comp, tgt),
        )
    else:
        raise RuntimeError(f"_revolute: unknown axial spec {axial!r}")
    if not pin_spin:
        return None
    # ``free_spin`` records the spin in the DOF manifest instead of authoring
    # it, keeping rocker swing free; ``None`` pins it.
    spin = spin_driver(
        adapter,
        named_ref(f"{off_axis_name}@{comp}", "AXIS"),
        pivot_xy,
        (off_design[0], off_design[1]),
        label=f"{label} spin -> {off_design[0]:.1f},{off_design[1]:.1f}",
        verify=(comp, tgt),
        free_dof_key=free_spin,
    )
    return spin


def _assert_spring_mount(
    pose: spring_mounts.SpringPose,
    amplitude: float,
    *,
    state: Literal["catalog_seed", "native_seated"],
) -> None:
    """Check real mount clearances; require analytic bore tangency only for seeds."""
    if state not in ("catalog_seed", "native_seated"):
        raise ValueError(f"unknown stock spring mount state {state!r}")
    hole_x, hole_y = channel_kinematics.spring_hole_xy(amplitude)
    ux, uy = pose.axis_xy
    wire_r = spring_stock.WIRE_DIA_MM / 2.0
    inner_r = spring_stock.COIL_ID_MM / 2.0
    hole_r = blind_cut_dia_mm(ch_channel_lever_spec.SPRING_EYE_HOLE_SPEC) / 2.0
    edge_height = math.sqrt(inner_r**2 - (LEVER_THICKNESS / 2.0) ** 2)
    drop = math.hypot(hole_x - pose.upper_eye_xy[0], hole_y - pose.upper_eye_xy[1])
    bore_margin = hole_r + edge_height - drop
    phi = math.radians(channel_kinematics.solve_state(amplitude)["lever_tilt"])
    along_normal = ux * math.sin(phi) + uy * math.cos(phi)
    across_normal = uy * math.sin(phi) - ux * math.cos(phi)
    under_lever = (
        (drop + edge_height) * along_normal
        - wire_r * abs(across_normal)
        - LEVER_END_HALF
    )
    if (state == "catalog_seed" and abs(bore_margin) > 1e-6) or under_lever < 0.1:
        raise RuntimeError(
            f"stock spring upper hook: loaded bore margin {bore_margin:.6f}, "
            f"under-lever clearance {under_lever:.3f} mm"
        )

    anchor = ANCHOR_9489T111
    tap = sm_summing_lever_spec.HOLE_SPEC
    if tap.kind != "tapped" or tap.size != anchor.thread_size:
        raise RuntimeError("channel anchor requires its matching native through tap")
    top = spring_mounts.PLATE_TOP_Y
    bottom = spring_mounts.PLATE_BOTTOM_Y
    anchor_y = spring_mounts.CHANNEL_ANCHOR_XY[1]
    thread_top = anchor_y + anchor.thread_start_y_mm
    # The Ø3.175 neck cannot enter the tap, so the neck shoulders on the plate's
    # top face: that is the anchor's down-stop and where the thread starts.
    if abs(thread_top - top) > 1e-6:
        raise RuntimeError(
            f"channel anchor neck stands {thread_top - top:.3f} mm off the plate top"
        )
    # Production anchor is cut to length, so its thread ends at the trimmed end
    # rather than the vendor's 19.05 mm shank end.
    thread_bottom = anchor_y + ch_vn_spring_hook_spec.TRIM.shank_end_y_mm
    engagement = min(top, thread_top) - max(bottom, thread_bottom)
    if abs(engagement - ch_vn_spring_hook_spec.THREAD_ENGAGEMENT_MM) > 1e-6:
        raise RuntimeError(
            f"channel anchor engages {engagement:.4f} mm of plate, expected "
            f"{ch_vn_spring_hook_spec.THREAD_ENGAGEMENT_MM:.4f}"
        )
    # The cut end crosses the plate with no nut on it (#2326); at the worst
    # case (shortest in-band part, through the thickest in-band plate, backed
    # out the whole calibration budget) its full-form thread still spans the
    # plate.
    protrusion = bottom - thread_bottom
    nominal_protrusion = ch_vn_spring_hook_spec.PROTRUSION_MM
    if abs(protrusion - nominal_protrusion) > 1e-6:
        raise RuntimeError(
            f"channel anchor cut end hangs {protrusion:.4f} mm below the plate "
            f"underside, expected {nominal_protrusion:.4f}"
        )
    budget = ch_vn_spring_hook_spec.ADJUSTMENT_TRAVEL_MM
    below_plate = ch_vn_spring_hook_spec.full_thread_below_plate_mm(
        budget, -ch_vn_spring_hook_spec.LENGTH_BAND_WORST_MM
    )
    if below_plate < -1e-9:
        raise RuntimeError(
            f"channel anchor's full thread ends {-below_plate:.4f} mm inside the "
            "plate at the worst case"
        )
    spring_bottom = (
        pose.lower_eye_xy[1] - uy * spring_stock.COIL_MEAN_RADIUS_MM - wire_r
    )
    if spring_bottom - top < 0.3:
        raise RuntimeError("stock spring lower hook enters the summing plate")
    spring_stock.check_length_mm(pose.length_mm)
    log(
        f"stock spring mount: inside length {pose.length_mm:.4f} mm, "
        f"thread engagement {engagement:.3f} mm, "
        f"cut end {protrusion:.3f} mm below the plate underside, "
        f"full thread {below_plate:.3f} mm past the plate underside after the "
        f"{budget:.3f} mm back-out budget "
        f"({ch_vn_spring_hook_spec.ADJUSTMENT_TURNS} turn)"
    )


def _settings_legs(adapter, xs: list[float], y: float, label: str) -> list[str]:
    """Horizontal construction legs chained through ``xs`` at height ``y``."""
    set_sketch_direct_db(adapter, True)
    legs = [
        check(f"{label} leg {index}", adapter.add_line(x0, y, x1, y))
        for index, (x0, x1) in enumerate(zip(xs, xs[1:]))
    ]
    set_sketch_direct_db(adapter, False)
    for index, leg in enumerate(legs):
        segment = _early_bound(adapter._sketch_entities[leg], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"{label} leg {index} is not construction")
        check(
            f"{label} leg {index} horizontal",
            adapter.add_sketch_constraint(leg, None, "horizontal"),
        )
    for index, (leg, after) in enumerate(zip(legs, legs[1:])):
        check(
            f"{label} leg {index} chained",
            adapter.add_sketch_constraint(
                f"{leg}.end", f"{after}.start", "coincident"
            ),
        )
    return legs


def _finish_settings_feature(adapter, feature: str, dims: SketchDims) -> list:
    name_last_feature(adapter, feature)
    return list(dims.apply(adapter, feature))


def _author_settings_reference(adapter) -> None:
    """Author fit-up setting dimensions as blanked construction sketches
    (``ch_channel_assembly_spec``, ``mg AxleStackReference`` pattern): pivot
    axis chain (south ear inner face -> north ear -> shaft north tip), fulcrum
    axis keeper-lug span, and keeper plan view (MHA-FR-02 socket bore/boss,
    relief step, socket/web/lug centrelines, inner-face stations, and visible
    inner web face). Right plane maps (x, y) to (-z, y); Top maps (x, y) to
    (x, -z)."""
    spec = settings_spec
    pivot_xs = [-z for z in spec.PIVOT_CHAIN_Z]
    lug_xs = [-z for z in spec.LUG_INNER_FACE_Z]
    north_ear_t = spec.PIVOT_CHAIN_Z[2] - spec.PIVOT_CHAIN_Z[1]
    socket_x, socket_y = spec.KEEPER_SOCKET_XZ[0], -spec.KEEPER_SOCKET_XZ[1]
    face_ys = [-z for z in spec.LUG_INNER_FACE_Z]
    for name, value in (
        ("ChSouthEarInnerX", pivot_xs[0]),
        ("ChPivotAxisY", spec.PIVOT_Y),
        ("ChRockerEarSpan", spec.PIVOT_CHAIN_Z[1] - spec.PIVOT_CHAIN_Z[0]),
        ("ChNorthEarThickness", north_ear_t),
        ("ChPivotTipProud", spec.PIVOT_CHAIN_Z[3] - spec.PIVOT_CHAIN_Z[2]),
        ("ChSouthLugInnerX", lug_xs[0]),
        ("ChFulcrumAxisY", spec.FULCRUM_Y),
        ("ChKeeperLugSpan", spec.LUG_INNER_FACE_Z[1] - spec.LUG_INNER_FACE_Z[0]),
        ("ChKeeperSocketX", socket_x),
        ("ChKeeperSocketZ", socket_y),
        ("ChKeeperSocketLine", spec.KEEPER_PLAN_SOCKET_LINE),
        ("ChKeeperSocketBore", SOCKET_BORE_DIA),
        ("ChKeeperSocketBoss", spec.SOCKET_BOSS_DIA),
        ("ChKeeperWebHalfT", spec.KEEPER_PLAN_WEB_HALF_T),
        ("ChKeeperWebFaceFromSocket", spec.KEEPER_PLAN_WEB_FACE_FROM_SOCKET),
        ("ChKeeperReliefFromSocket", spec.KEEPER_PLAN_RELIEF_FROM_SOCKET),
        ("ChKeeperReliefHalfChord", spec.KEEPER_PLAN_RELIEF_HALF_CHORD),
        ("ChKeeperLugX", spec.KEEPER_LUG_X - socket_x),
        ("ChKeeperFrontFaceZ", socket_y - face_ys[0]),
        ("ChKeeperRearFaceZ", socket_y - face_ys[1]),
    ):
        set_global(adapter, name, f"{value}mm")
    drives = []

    dims = SketchDims()
    check("create rocker-bank settings sketch", adapter.create_sketch("Right"))
    pivot_legs = _settings_legs(adapter, pivot_xs, spec.PIVOT_Y, "pivot chain")
    anchor_point_to_origin(
        adapter, f"{pivot_legs[0]}.start", pivot_xs[0], spec.PIVOT_Y, "south ear face"
    )
    dims.record("SouthEarInnerX", '"ChSouthEarInnerX"')
    dims.record("PivotAxisY", '"ChPivotAxisY"')
    for leg, length, (name, drive) in zip(
        pivot_legs,
        (x0 - x1 for x0, x1 in zip(pivot_xs, pivot_xs[1:])),
        (
            (spec.EAR_SPAN_DIMENSION, '"ChRockerEarSpan"'),
            ("NorthEarThickness", '"ChNorthEarThickness"'),
            (spec.TIP_PROUD_DIMENSION, '"ChPivotTipProud"'),
        ),
        strict=True,
    ):
        dimension_between(
            adapter, f"{leg}.start", f"{leg}.end", "horizontal_distance", length, name
        )
        dims.record(name, drive)
    ensure_fully_defined(adapter, "rocker-bank settings")
    check("exit rocker-bank settings sketch", adapter.exit_sketch())
    drives += _finish_settings_feature(adapter, spec.PIVOT_FEATURE, dims)

    dims = SketchDims()
    check("create lever-bank settings sketch", adapter.create_sketch("Right"))
    (lug_leg,) = _settings_legs(adapter, lug_xs, spec.FULCRUM_Y, "lug span")
    anchor_point_to_origin(
        adapter, f"{lug_leg}.start", lug_xs[0], spec.FULCRUM_Y, "south lug face"
    )
    dims.record("SouthLugInnerX", '"ChSouthLugInnerX"')
    dims.record("FulcrumAxisY", '"ChFulcrumAxisY"')
    dimension_between(
        adapter,
        f"{lug_leg}.start",
        f"{lug_leg}.end",
        "horizontal_distance",
        lug_xs[0] - lug_xs[1],
        spec.LUG_SPAN_DIMENSION,
    )
    dims.record(spec.LUG_SPAN_DIMENSION, '"ChKeeperLugSpan"')
    ensure_fully_defined(adapter, "lever-bank settings")
    check("exit lever-bank settings sketch", adapter.exit_sketch())
    drives += _finish_settings_feature(adapter, spec.FULCRUM_FEATURE, dims)

    dims = SketchDims()
    check("create keeper-plan settings sketch", adapter.create_sketch("Top"))
    set_sketch_direct_db(adapter, True)
    # The MHA-FR-02 features (ch_channel_assembly_spec): the socket line
    # runs east (-x) past the boss toward the upper-left socket; the socket's
    # bore and boss circles sit on its centre; the boss's keeper relief step
    # crosses the boss square to the rail; the web centre line runs rearward
    # (+z, sketch -y) to the front lug inner-face station; the lug centre line
    # runs from the socket line through both inner-face stations, front then
    # rear. All construction (phantom on the sheet) but the inner web face,
    # which prints as a visible line from where it leaves the boss to the
    # station, beside the front keeper; the outer face lies under the keeper
    # from the boss on, so it shows nowhere in plan.
    socket_line = check(
        "keeper-plan socket line",
        adapter.add_line(
            socket_x, socket_y, socket_x - spec.KEEPER_PLAN_SOCKET_LINE, socket_y
        ),
    )
    socket_circles = [
        check(
            f"keeper-plan socket {label} circle",
            adapter.add_circle(socket_x, socket_y, diameter / 2.0),
        )
        for label, diameter in (
            ("bore", SOCKET_BORE_DIA),
            ("boss", spec.SOCKET_BOSS_DIA),
        )
    ]
    relief_y = socket_y - spec.KEEPER_PLAN_RELIEF_FROM_SOCKET
    relief_step = check(
        "keeper-plan boss relief step",
        adapter.add_line(
            socket_x - spec.KEEPER_PLAN_RELIEF_HALF_CHORD,
            relief_y,
            socket_x + spec.KEEPER_PLAN_RELIEF_HALF_CHORD,
            relief_y,
        ),
    )
    web_line = check(
        "keeper-plan web centre line",
        adapter.add_line(socket_x, socket_y, socket_x, face_ys[0]),
    )
    inner_face = check(
        "keeper-plan inner web face",
        adapter.add_line(
            socket_x - spec.KEEPER_PLAN_WEB_HALF_T,
            socket_y - spec.KEEPER_PLAN_WEB_FACE_FROM_SOCKET,
            socket_x - spec.KEEPER_PLAN_WEB_HALF_T,
            face_ys[0],
        ),
    )
    lug_ys = [socket_y, *face_ys]
    lug_legs = [
        check(
            f"keeper-plan lug centre leg {index}",
            adapter.add_line(spec.KEEPER_LUG_X, y0, spec.KEEPER_LUG_X, y1),
        )
        for index, (y0, y1) in enumerate(zip(lug_ys, lug_ys[1:]))
    ]
    set_sketch_direct_db(adapter, False)
    for entity in (
        socket_line,
        *socket_circles,
        relief_step,
        web_line,
        inner_face,
        *lug_legs,
    ):
        segment = _early_bound(adapter._sketch_entities[entity], "ISketchSegment")
        construction = entity != inner_face
        segment.ConstructionGeometry = construction
        if bool(segment.ConstructionGeometry) is not construction:
            raise RuntimeError(
                f"keeper-plan entity {entity}: construction is not {construction}"
            )
    for line, relation in (
        (socket_line, "horizontal"),
        (relief_step, "horizontal"),
        (web_line, "vertical"),
        (inner_face, "vertical"),
        *((leg, "vertical") for leg in lug_legs),
    ):
        check(
            f"keeper-plan {line} {relation}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    socket = f"{socket_line}.start"
    lug_start = f"{lug_legs[0]}.start"
    front_station = f"{lug_legs[0]}.end"
    for first, second, relation in (
        *((f"{circle}.center", socket, "coincident") for circle in socket_circles),
        (f"{web_line}.start", socket, "coincident"),
        (front_station, f"{lug_legs[1]}.start", "coincident"),
        (lug_start, socket, "horizontal_points"),
        (f"{web_line}.end", front_station, "horizontal_points"),
        (f"{inner_face}.end", front_station, "horizontal_points"),
    ):
        check(
            f"keeper-plan {first} {relation} {second}",
            adapter.add_sketch_constraint(first, second, relation),
        )
    anchor_point_to_origin(
        adapter, socket, socket_x, socket_y, "keeper-plan socket centre"
    )
    dims.record("KeeperSocketX", '"ChKeeperSocketX"')
    dims.record("KeeperSocketZ", '"ChKeeperSocketZ"')
    for circle, value, name, drive in zip(
        socket_circles,
        (SOCKET_BORE_DIA, spec.SOCKET_BOSS_DIA),
        ("KeeperSocketBore", "KeeperSocketBoss"),
        ('"ChKeeperSocketBore"', '"ChKeeperSocketBoss"'),
        strict=True,
    ):
        check(
            f"keeper-plan {name} diameter",
            adapter.add_sketch_dimension(circle, None, "diameter", value),
        )
        dims.record(name, drive)
    for first, second, kind, value, name, drive in (
        (
            socket,
            f"{socket_line}.end",
            "horizontal_distance",
            spec.KEEPER_PLAN_SOCKET_LINE,
            "KeeperSocketLine",
            '"ChKeeperSocketLine"',
        ),
        # The relief step: each end the half chord off the web centre (east
        # end first), the step the relief's distance rearward of the socket
        # (the line is horizontal).
        (
            socket,
            f"{relief_step}.start",
            "horizontal_distance",
            spec.KEEPER_PLAN_RELIEF_HALF_CHORD,
            "KeeperReliefStepEastX",
            '"ChKeeperReliefHalfChord"',
        ),
        (
            socket,
            f"{relief_step}.end",
            "horizontal_distance",
            spec.KEEPER_PLAN_RELIEF_HALF_CHORD,
            "KeeperReliefStepWestX",
            '"ChKeeperReliefHalfChord"',
        ),
        (
            socket,
            f"{relief_step}.start",
            "vertical_distance",
            spec.KEEPER_PLAN_RELIEF_FROM_SOCKET,
            "KeeperReliefStepZ",
            '"ChKeeperReliefFromSocket"',
        ),
        (
            socket,
            f"{inner_face}.start",
            "horizontal_distance",
            spec.KEEPER_PLAN_WEB_HALF_T,
            "KeeperInnerWebFaceX",
            '"ChKeeperWebHalfT"',
        ),
        (
            socket,
            f"{inner_face}.start",
            "vertical_distance",
            spec.KEEPER_PLAN_WEB_FACE_FROM_SOCKET,
            "KeeperInnerWebFaceZ",
            '"ChKeeperWebFaceFromSocket"',
        ),
        (
            socket,
            lug_start,
            "horizontal_distance",
            spec.KEEPER_LUG_X - socket_x,
            spec.KEEPER_X_DIMENSION,
            '"ChKeeperLugX"',
        ),
        (
            lug_start,
            front_station,
            "vertical_distance",
            socket_y - face_ys[0],
            spec.KEEPER_FRONT_Z_DIMENSION,
            '"ChKeeperFrontFaceZ"',
        ),
        (
            lug_start,
            f"{lug_legs[1]}.end",
            "vertical_distance",
            socket_y - face_ys[1],
            spec.KEEPER_REAR_Z_DIMENSION,
            '"ChKeeperRearFaceZ"',
        ),
    ):
        dimension_between(adapter, first, second, kind, value, name)
        dims.record(name, drive)
    ensure_fully_defined(adapter, "keeper-plan settings")
    check("exit keeper-plan settings sketch", adapter.exit_sketch())
    drives += _finish_settings_feature(adapter, spec.KEEPER_PLAN_FEATURE, dims)

    for name, expression in drives:
        drive_dimension(adapter, name, expression)
    for name, (lower, upper) in spec.DIMENSION_TOLERANCES.items():
        feature = spec.DIMENSION_FEATURE[name]
        places = spec.TOLERANCE_PRECISION[name]
        if abs(lower + upper) < 1e-12:
            set_dimension_symmetric_tolerance(
                adapter, feature, name, upper, places=places, display_unit=spec.UNIT
            )
        else:
            set_dimension_bilateral_tolerance(
                adapter,
                feature,
                name,
                lower,
                upper,
                places=places,
                display_unit=spec.UNIT,
            )
    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    for feature in spec.FEATURES:
        mark_dimensions_for_drawing(
            adapter, feature, set(spec.DRAWING_DIMENSIONS[feature])
        )
        # Blanked so no view of this assembly or of the top assembly renders
        # the chain; the MHA-CH-00 fit-up views show it in their view only.
        blank_sketch(adapter, feature)
        visible = _early_bound(assembly.FeatureByName(feature), "IFeature").Visible
        if int(visible) != 1:  # swVisibilityStateHide
            raise RuntimeError(f"{feature} still visible after BlankSketch")


def _prepare_native_spring_specs(amplitudes: list[float]) -> list[dict]:
    """Each station's fixed measured seat and installed spring configuration.

    Every lookup and catalogue check completes before the first COM call, so
    an unsupported preset fails without placing any spring. The canonical
    part carries one configuration per distinct installed length
    (``ch_vn_channel_spring_installed_spec.installed_lengths``).
    """
    configurations = spring_part.channel_configurations(amplitudes)
    specs = []
    for amplitude, configuration in zip(amplitudes, configurations, strict=True):
        pose = settled_spring_seats.channel_seat(amplitude).pose
        specs.append({"pose": pose, "configuration": configuration})
        _telemetry.event(
            "spring.channel_fixed_seat",
            amplitude_mm=amplitude,
            inside_length_mm=pose.length_mm,
            configuration=configuration,
        )
    return specs


def build(adapter) -> dict[str, str]:
    # Flip seeds + free-DOF contract: cad/config/assemblies/<ASM_NAME>.yaml.
    activate_assembly_contract(ASM_NAME)
    # Per-channel amplitude stations a_j (channels.yaml amplitude_mm).
    # solve_state(a_j) positions each bar and lever; a_j = 0 anchors the
    # amplitude-independent rocker/rod poses.
    amplitudes = _config.amplitudes()
    if any(a < 0.0 for a in amplitudes):
        raise RuntimeError(
            "amplitude_mm must be >= 0 (the lifting side keeps the foot clear of"
            f" the pivot shaft); got {amplitudes}"
        )
    state = channel_kinematics.solve_state(0.0)
    log(
        "neutral state: arm tilt %.3f deg, rod tilt %.3f deg, pin (%.2f, %.2f),"
        % (state["arm_tilt"], state["rod_tilt"], state["pin_x"], state["pin_y"])
    )
    log(
        "  bar contact %.3f, bar bottom %.3f, bar pin y %.3f, lever tilt %.3f deg"
        % (
            state["contact_y"],
            state["bar_bottom"],
            state["bar_pin_y"],
            state["lever_tilt"],
        )
    )
    log(
        "amplitude preset: a_j stations (mm) = %s"
        % ", ".join(f"{a:.2f}" for a in amplitudes)
    )

    _assert_spring_mount(spring_mounts.CHANNEL_NOMINAL_POSE, 0.0, state="catalog_seed")

    # Bushing clearance under the bar foot at d = 0 (geometry gate).
    bar_clearance = state["bar_bottom"] - PIVOT[1]
    if bar_clearance < 5.5:
        raise RuntimeError(f"bar passes only {bar_clearance:.2f} above the shaft")

    # Fixed measured supplier-surface seats own the installed poses; the
    # spring part holds each calibrated length as a configuration.
    spring_specs = _prepare_native_spring_specs(amplitudes)

    # Reset the free-DOF manifest buffer before any *_driver(free_dof_key=...)
    # call: each freed DOF is recorded (never authored) and persisted below.
    reset_dof_manifest()
    check("create_assembly", adapter.create_assembly())
    apply_package_model_units(adapter, assembly_contract(ASM_NAME).drawing_unit, label=ASM_NAME)

    # Shafts. Insert pivot-shaft first so SolidWorks auto-fixes it as the seed;
    # fulcrum-shaft and static bank hardware are fixed at their authored poses.
    pivot_shaft = place_component(
        adapter,
        "ch-pivot-shaft",
        [PIVOT[0], PIVOT[1], PIVOT_SHAFT_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label="pivot-shaft (rocker, seed)",
    )
    fulcrum = place_component(
        adapter,
        "ch-fulcrum-shaft",
        [FULCRUM[0], FULCRUM[1], FULCRUM_SHAFT_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label="fulcrum-shaft (lever bank)",
    )
    pivot_w = (PIVOT[0], PIVOT[1])  # (72.9, 253.8) machine world
    fulc_w = (FULCRUM[0], FULCRUM[1])  # (199.9, 1061.3932) machine world
    # The rockers and levers ride the shafts' named axes.  A point on a shaft's
    # O.D. is a view-dependent pick (#916): in the standard views it grazes the
    # silhouette, 0.075 mm from the bores' edges, and a hub at z = 0 (channel 9)
    # would cover it outright.
    pivot_axis = named_ref(f"shaft axis@{pivot_shaft}", "AXIS")
    fulcrum_axis = named_ref(f"shaft axis@{fulcrum}", "AXIS")

    # Pivot brackets on the rocker-arm-support top (y = 228.6; 2026-09-02 ch14
    # p.27/28, 2026-10-09 sketch). Foot runs local +Z (outboard), so north is
    # identity and south flips Ry180 about its origin (keeping bore on axis).
    for name in _bracket_sides.SIDES:
        mount_z = _bracket_sides.MOUNT_Z[name]
        foot_pos_z = _bracket_sides.OUTBOARD_SIGN[name] > 0.0
        place_component(
            adapter,
            "ch-pivot-bracket",
            [PIVOT[0], SUPPORT_APEX_Y, mount_z],
            [0.0, 0.0, 0.0] if foot_pos_z else [0.0, 180.0, 0.0],
            IDENTITY if foot_pos_z else ROT_Y_180,
            label=f"pivot-bracket {name} z{mount_z:+.0f}",
        )
    # Apex set screws (MHA-SH-VN-54): one per ear, on its mid-plane, cup down on
    # the shaft's flat. Placed in the brackets' order (south first), so screw
    # n is in bracket n (_ch_channel_interference names the pairs).
    for name in _bracket_sides.SIDES:
        screw_z = _bracket_sides.MOUNT_Z[name]
        place_component(
            adapter,
            "sh-vn-arbor-set-screw",
            [PIVOT[0], SET_SCREW_TIP_Y, screw_z],
            [0.0, 0.0, 0.0],
            IDENTITY,
            label=f"pivot-bracket set screw {name} z{screw_z:+.1f}",
        )
    # Bracket hold-downs (MHA-CH-VN-57): head down on each bracket foot's top,
    # over the seat rocker_bracket_seat_layout derived from its hole.
    # Fixed likewise (the support is the frame's).
    for screw_x, screw_z in BRACKET_SCREW_XZ:
        place_component(
            adapter,
            "ch-vn-bracket-hold-down-screw",
            [screw_x, SUPPORT_APEX_Y + PIVOT_BRACKET_FOOT_H, screw_z],
            [0.0, 0.0, 0.0],
            IDENTITY,
            label=f"pivot-bracket hold-down z{screw_z:+.1f}",
        )
    # Fulcrum end keepers (MHA-CH-07; ch17 p.40 closeup): part +X points
    # outboard, so rear (+Z) rotates Ry(-90) and front rotates Ry(+90). Keepers,
    # flush foot screws, and set screws (part +Y cup -> socket) are fixed.
    for sign, euler, rows in (
        (1.0, [0.0, -90.0, 0.0], ROT_Y_NEG90),
        (-1.0, [0.0, 90.0, 0.0], ROT_Y_POS90),
    ):
        place_component(
            adapter,
            "ch-fulcrum-keeper",
            [FULCRUM[0], RAIL_TOP_Y, FULCRUM_SHAFT_Z + sign * KEEPER_Z_OFF],
            euler,
            rows,
            label=f"fulcrum-keeper z{sign * KEEPER_Z_OFF:+.0f}",
        )
        place_component(
            adapter,
            "ch-vn-frame-side-screw",
            [
                FULCRUM[0],
                RAIL_TOP_Y + KEEPER_SCREW_SEAT_H,
                FULCRUM_SHAFT_Z + sign * KEEPER_SCREW_Z_OFF,
            ],
            [0.0, 0.0, 0.0],
            IDENTITY,
            label=f"keeper foot screw z{sign * KEEPER_SCREW_Z_OFF:+.0f}",
        )
        place_component(
            adapter,
            "ch-vn-fulcrum-set-screw",
            [FULCRUM[0], SET_SCREW_SEAT_Y, FULCRUM_SHAFT_Z + sign * KEEPER_Z_OFF],
            [0.0, 0.0, 0.0],
            IDENTITY,
            label=f"keeper set screw z{sign * KEEPER_Z_OFF:+.0f}",
        )

    # Integral hubs (2026-09-02): lever hubs touch at one station pitch; shorter
    # rocker hubs stand HUB_GAP apart on their stations (#3114). Each rocker
    # locates off channel 0's rocker (#110), with its lever coincident.
    rocker_by_channel: dict[int, str] = {}
    # The bar and lever each channel's BarPin joins (inserted once
    # every chain is landed, outside the CopyWithMates slice).
    bar_by_channel: dict[int, str] = {}
    lever_by_channel: dict[int, str] = {}
    rod_by_channel: dict[int, str] = {}
    if abs(LEVER_HUB_LENGTH - PITCH) > 1e-6:
        raise RuntimeError("the lever hub length must equal the station pitch")
    # The feet run outboard from the ears' inner faces, so no rocker hub
    # stands over them; the pivot shaft's domed ends past the ears do.
    _shaft_bottom = PIVOT[1] - _PIVOT_SHAFT_DIA / 2.0
    _foot_top = SUPPORT_APEX_Y + PIVOT_BRACKET_FOOT_H
    if _shaft_bottom - _foot_top < 0.25:
        raise RuntimeError(
            f"pivot shaft ends (bottom {_shaft_bottom:.2f}) reach the pivot-bracket"
            f" feet (top {_foot_top:.2f})"
        )

    # Rocker and rod are amplitude-independent; bar and lever follow
    # solve_state(a_j). Parts modelled crank-side (+X) pick up Ry(180) under
    # Rz(tilt) to match machine crank at -X (#151).
    arm_rows = compose_rows(rot_z_rows(state["arm_tilt"]), ROT_Y_180)
    rod_rows = compose_rows(rot_z_rows(state["rod_tilt"]), ROT_Y_180)
    t = math.radians(state["arm_tilt"])
    arm_origin_dx = ARM_PIVOT_LOCAL_Y * math.sin(t)  # -(0,8)*Rz offset
    arm_origin_dy = ARM_PIVOT_LOCAL_Y * math.cos(t)

    # Static spring and hook instances are collected and inserted in one
    # place_components_batch call (AddComponents3 + FixComponent); final
    # contacts are verified statically. Moving chains stay mated instances,
    # authored for seeds and replicated via CopyWithMates2.
    grounded_specs: list[dict[str, Any]] = []
    free_dof_keys: list[str] = []  # freed operational DOF recorded in the manifest

    def _author_channel(j: int, st: dict[str, float]) -> dict[str, str]:
        """Author one channel's 4-part, 9-mate chain from scratch (J1-J5).

        Run for channel 0 (global Z anchor) and the first channel >= 1 of each
        distinct amplitude; remaining channels replicate from these seeds via
        CopyWithMates2. Records freed-DOF keys and returns the part -> instance
        map."""
        zj = z_station(j)
        z_mid = zj + ARM_MID_DZ
        # Bar rotated Ry(-90) (machine frame: local X slot -> +Z, local Z depth ->
        # -X, the mirror of the pre-#151 Ry(+90)) then swung by st['bar_tilt']
        # about Z. Lever gets the Ry(180) z-plane turn like the rocker/rod.
        bar_rows = rows_from_euler([st["bar_tilt"], -90.0, 0.0])
        lever_rows = compose_rows(rot_z_rows(st["lever_tilt"]), ROT_Y_180)

        rocker = place_component(
            adapter,
            "ch-rocker-arm",
            [PIVOT[0] - arm_origin_dx, PIVOT[1] - arm_origin_dy, z_mid],
            euler_from_rows(arm_rows),
            arm_rows,
            ground=False,
            label=f"rocker-arm ch{j:02d}",
        )
        rod = place_component(
            adapter,
            "ch-connecting-rod",
            [RING_CENTER[0], RING_CENTER[1], z_mid],
            euler_from_rows(rod_rows),
            rod_rows,
            ground=False,
            label=f"connecting-rod ch{j:02d}",
        )
        # Origin places the foot axis at (PIVOT[0] + a_j, bar_bottom) on the
        # machine +X lifting side; the swing keeps the foot on the arc.
        bar = place_component(
            adapter,
            "ch-amplitude-bar",
            [st["bar_origin_x"], st["bar_origin_y"], z_mid - BAR_WIDTH / 2.0],
            [st["bar_tilt"], -90.0, 0.0],
            bar_rows,
            ground=False,
            label=f"amplitude-bar ch{j:02d} a={amplitudes[j]:.2f}",
        )
        lever = place_component(
            adapter,
            "ch-channel-lever",
            [FULCRUM[0], FULCRUM[1], z_mid],
            euler_from_rows(lever_rows),
            lever_rows,
            ground=False,
            label=f"channel-lever ch{j:02d}",
        )

        # J1 rocker revolute. Channel 0 anchors to the Front datum; rocker j >= 1
        # sits j * PITCH off channel 0's rocker (#3114). Referencing channel 0
        # avoids CopyWithMates2 rebinding a copied component onto itself
        # (swFeatureErrorMateIlldefine, 2026-09-02). Spin stays free.
        axial = ("distance", rocker_by_channel[0], j * PITCH) if j >= 1 else ("datum",)
        _revolute(
            adapter,
            rocker,
            pivot_axis,
            named_ref(f"Axis1@{rocker}", "AXIS"),
            off_axis_name="Axis2",
            off_axis_local=ROCKER_ROD_BORE_LOCAL,
            pivot_xy=pivot_w,
            label=f"J1 rocker ch{j:02d}",
            axial=axial,
            free_spin=f"rocker_angle_{j:02d}",
        )
        free_dof_keys.append(f"rocker_angle_{j:02d}")
        # J2 connecting-rod revolute on the rocker's rod pin: axis-to-axis
        # coincident (AddMate5 rejects concentric on axes), coincident Front
        # mid-planes (CAM_DZ == ARM_MID_DZ), and free swing recorded on the cam
        # ring Axis1@rod (cam journal lives at top level).
        rod_tgt = _org(adapter, rod)
        rod_ring = world_point(adapter, rod, ROD_STRAP_BORE_LOCAL)
        rod_pin = world_point(adapter, rod, ROD_PIN_BORE_LOCAL)
        coincident_mate(
            adapter,
            named_ref(f"Axis2@{rocker}", "AXIS"),
            named_ref(f"Axis2@{rod}", "AXIS"),
            label=f"J2 rod ch{j:02d} coaxial pin <- {rocker}",
            verify=(rod, rod_tgt),
        )
        coincident_mate(
            adapter,
            named_ref(f"Front Plane@{rod}", "PLANE"),
            named_ref(f"Front Plane@{rocker}", "PLANE"),
            label=f"J2 rod ch{j:02d} axial coincident mid-plane <- {rocker}",
            verify=(rod, rod_tgt),
        )
        spin_driver(
            adapter,
            named_ref(f"Axis1@{rod}", "AXIS"),
            (rod_pin[0], rod_pin[1]),
            (rod_ring[0], rod_ring[1]),
            label=f"J2 rod ch{j:02d} swing -> ring {rod_ring[0]:.1f},{rod_ring[1]:.1f}",
            verify=(rod, rod_tgt),
            free_dof_key=f"rod_swing_{j:02d}",
        )
        free_dof_keys.append(f"rod_swing_{j:02d}")
        # J4 lever revolute: coincident mid-plane to its rocker, with no spin
        # pin (pin_spin=False) because J5 foot-on-arc coupling drives lever tilt.
        _revolute(
            adapter,
            lever,
            fulcrum_axis,
            named_ref(f"Axis1@{lever}", "AXIS"),
            off_axis_name="Axis2",
            off_axis_local=LEVER_BAR_PIN_BORE_LOCAL,
            pivot_xy=fulc_w,
            label=f"J4 lever ch{j:02d}",
            axial=("coincident", rocker),
            pin_spin=False,
        )
        # J3 amplitude-bar revolute: top pin (Axis1@bar) coaxial with lever bar
        # pin (Axis2@lever). Swinging the R800 bar about its top pin slides the
        # foot along the rocker's R800 arc (±88 mm seesaw, ch. 15); foot-X to
        # assembly Right Plane is recorded as the free amplitude DOF.
        bar_tgt = _org(adapter, bar)
        foot = world_point(adapter, bar, BAR_FOOT_LOCAL)
        amplitude = foot[0] - pivot_w[0]  # foot X relative to the rocker pivot
        coincident_mate(
            adapter,
            named_ref(f"Axis2@{lever}", "AXIS"),
            named_ref(f"Axis1@{bar}", "AXIS"),
            label=f"J3 bar ch{j:02d} radial (top-pin hinge)",
            verify=(bar, bar_tgt),
        )
        # Seat the bar's MidWidth plane (local x = BarWidth/2) coincident to
        # the rocker Front plane.
        coincident_mate(
            adapter,
            named_ref(f"MidWidth@{bar}", "PLANE"),
            named_ref(f"Front Plane@{rocker}", "PLANE"),
            label=f"J3 bar ch{j:02d} axial coincident mid-plane <- {rocker}",
            verify=(bar, bar_tgt),
        )
        # Freed amplitude DOF recorded as foot-axis to assembly Right Plane distance.
        distance_driver(
            adapter,
            named_ref(f"Axis2@{bar}", "AXIS"),
            named_ref("Right Plane", "PLANE"),
            foot[0],  # signed so distance_driver seeds the seat side for replay
            label=f"J3 bar ch{j:02d} AMPLITUDE drive foot-X={foot[0]:.2f} (amp {amplitude:+.1f})",
            verify=(bar, bar_tgt),
            free_dof_key=f"bar_amplitude_{j:02d}",
        )
        free_dof_keys.append(f"bar_amplitude_{j:02d}")
        # J5 foot-on-arc coupling: distance from bar foot (Axis2@bar) to rocker
        # R800 arc centre (Axis3@rocker). Closes the rocker -> bar -> lever
        # chain so lever tilt couples to rocker swing (keeping 3 free DOF per
        # channel) and tracks roof-on-arc contact to first order (~5 mm over R800).
        arc_c = world_point(adapter, rocker, [0.0, ARM_ARC_CENTER_LOCAL_Y, 0.0])
        foot_r = math.hypot(foot[0] - arc_c[0], foot[1] - arc_c[1])
        want_r = math.hypot(
            (PIVOT[0] + amplitudes[j]) - channel_kinematics.ARC["acx"],
            st["bar_bottom"] - channel_kinematics.ARC["acy"],
        )
        if abs(foot_r - want_r) > 1e-3:
            raise RuntimeError(
                f"ch{j:02d}: measured foot->arc-centre radius {foot_r:.4f} != "
                f"analytic {want_r:.4f} -- the placed pose drifted off solve_state"
            )
        distance_driver(
            adapter,
            named_ref(f"Axis2@{bar}", "AXIS"),
            named_ref(f"Axis3@{rocker}", "AXIS"),
            foot_r,
            label=f"J5 bar-foot on rocker arc ch{j:02d} r={foot_r:.2f}",
            verify=(bar, bar_tgt),
        )
        return {
            "ch-rocker-arm": rocker,
            "ch-connecting-rod": rod,
            "ch-amplitude-bar": bar,
            "ch-channel-lever": lever,
        }

    def _slice_slots(seed_comps: dict[str, str], seed_j: int) -> dict[str, Any]:
        """Inspect the seed slice's CopyWithMates2 layout: mate count, J1a
        dimension slot index, seed transforms, and per-part mate counts.

        Asserts SLICE_MATES, SLICE_EXTERNAL, and J1a slot identity so a
        mate-scheme change fails rather than zeroing a live copied dimension."""
        slice_instances = set(seed_comps.values())
        rows = [
            r
            for r in mates_with_owners(adapter, _CWM_PREFIXES)
            if r["instances"] & slice_instances
        ]
        if len(rows) != SLICE_MATES:
            raise RuntimeError(
                f"seed slice carries {len(rows)} mates, expected {SLICE_MATES}"
                " -- the mate scheme changed; re-derive SLICE_MATES/"
                f"SLICE_EXTERNAL: {[r['name'] for r in rows]}"
            )
        ext = external_mate_rows(rows, slice_instances)
        if len(ext) != SLICE_EXTERNAL:
            raise RuntimeError(
                f"seed slice exposes {len(ext)} external mates, expected"
                f" {SLICE_EXTERNAL}: {[r['name'] for r in ext]}"
            )
        dims = [(i, r) for i, r in enumerate(ext) if r["type"] == "MateDistanceDim"]
        if len(dims) != 1:
            raise RuntimeError(
                "seed slice must expose exactly ONE external dim (the J1a"
                f" rocker axial); got {[(i, r['name']) for i, r in dims]}"
            )
        slot, dim = dims[0]
        if dim["owners"] != frozenset({"ch-rocker-arm"}):
            raise RuntimeError(
                f"external dim {dim['name']!r} is not the J1a rocker->rocker"
                f" axial (owners {sorted(dim['owners'])})"
            )
        if abs(dim["mm"] - seed_j * PITCH) > 0.01:
            raise RuntimeError(
                f"J1a seed value {dim['mm']:.3f} mm != {seed_j} x PITCH"
                f" {seed_j * PITCH:.3f} -- the axial anchor moved"
            )
        # Propagate the seed's J1a flip side via flips[dim_slot] (#110 idiom
        # yields flip=False; see _cwm.py).
        arrays = {
            p: list(component_transform(adapter, n)) for p, n in seed_comps.items()
        }
        mate_counts = {
            p: component_mate_count(adapter, n) for p, n in seed_comps.items()
        }
        # The seed's drive targets (all Z-independent), for the transient
        # drivers that land each copy on the design pose.
        return {
            "n": len(rows),
            "dim_slot": slot,
            "dim_flip": bool(dim["flip"]),
            "arrays": arrays,
            "mate_counts": mate_counts,
            "rocker_off": world_point(
                adapter, seed_comps["ch-rocker-arm"], ROCKER_ROD_BORE_LOCAL
            ),
            "rod_ring": world_point(
                adapter, seed_comps["ch-connecting-rod"], ROD_STRAP_BORE_LOCAL
            ),
            "rod_pin": world_point(
                adapter, seed_comps["ch-connecting-rod"], ROD_PIN_BORE_LOCAL
            ),
            "foot": world_point(adapter, seed_comps["ch-amplitude-bar"], BAR_FOOT_LOCAL),
        }

    # Seed-and-replicate loop (PR #220): author channel 0 (global Z anchor) and
    # the first channel >= 1 of each distinct amplitude, then replicate
    # remaining same-amplitude channels via CopyWithMates2 with J1a re-pointed
    # to channel 0's rocker at j * PITCH.
    seed_by_amp: dict[float, tuple[int, dict[str, str]]] = {}
    slots_by_seed: dict[int, tuple[int, int, dict[str, list[float]]]] = {}
    copied: list[dict[str, Any]] = []
    for j in range(CHANNELS):
        st = channel_kinematics.solve_state(
            amplitudes[j]
        )  # this channel's bar/lever pose
        amp_key = round(amplitudes[j], 6)
        seed = seed_by_amp.get(amp_key) if j >= 2 else None
        if seed is None:
            comps = _author_channel(j, st)
            rocker_by_channel[j] = comps["ch-rocker-arm"]
            bar_by_channel[j] = comps["ch-amplitude-bar"]
            lever_by_channel[j] = comps["ch-channel-lever"]
            rod_by_channel[j] = comps["ch-connecting-rod"]
            if j >= 1:
                seed_by_amp[amp_key] = (j, comps)
            continue
        seed_j, seed_comps = seed
        if seed_j not in slots_by_seed:
            slots_by_seed[seed_j] = _slice_slots(seed_comps, seed_j)
        slice_info = slots_by_seed[seed_j]
        n_slice, dim_slot = slice_info["n"], slice_info["dim_slot"]
        seed_arrays = slice_info["arrays"]
        # Re-point J1a to channel 0's rocker at j * PITCH (Repeat=false +
        # NewEntityToMateTo, #110 idiom) while keeping the two shaft radials on
        # the seed references (Repeat=true).
        prev_rocker = rocker_by_channel[0]  # the bank's Z anchor (authored channel 0)
        values = [0.0] * n_slice
        values[dim_slot] = (j * PITCH) / 1000.0
        repeat = [True] * n_slice
        repeat[dim_slot] = False
        new_ents: list = [None] * n_slice
        new_ents[dim_slot] = resolve_entity(
            adapter, named_ref(f"Front Plane@{prev_rocker}", "PLANE")
        )
        flips = [False] * n_slice
        flips[dim_slot] = slice_info["dim_flip"]
        copy_with_mates(
            adapter,
            [seed_comps[p] for p in CHAIN_PARTS],
            n_slice,
            values,
            flips=flips,
            repeat=repeat,
            new_entities=new_ents,
        )
        comps = _copied_chain_instances(adapter, j)
        rocker_by_channel[j] = comps["ch-rocker-arm"]
        bar_by_channel[j] = comps["ch-amplitude-bar"]
        lever_by_channel[j] = comps["ch-channel-lever"]
        rod_by_channel[j] = comps["ch-connecting-rod"]
        # Record target poses for the post-copy transient driver phase. Copied
        # free chains carry a wrong solver-state attractor (rocker ~17 deg on
        # first run, ~97 deg on rebuild) that raw Transform2 and
        # SetTransformAndSolve3 fail to clear (measured 2026-07-09); only a
        # driven solve rewrites the copied mates' stored state before deleting
        # the temporary drivers.
        targets: dict[str, list[float]] = {}
        dz_m = (j - seed_j) * PITCH / 1000.0
        for part in CHAIN_PARTS:
            target = list(seed_arrays[part])
            target[11] += dz_m
            targets[part] = target
        copied.append(
            {
                "j": j,
                "seed_j": seed_j,
                "comps": comps,
                "targets": targets,
                "slice_info": slice_info,
                "prev_rocker": prev_rocker,
            }
        )

    # Settle all copied chains in one post-copy phase after every CopyWithMates2
    # completes (driving inline caused later copies to disturb settled siblings:
    # 173 s in v0.20.0). Cache component handles and math transforms once
    # because the component set does not change during driver add/delete
    # (re-resolving cost 5.1 s per re-put, 15.4 s of 25 s in 2026-09-27 trace).
    from solidworks_mcp.adapters.solidworks.assembly import _create_math_transform

    bank_puts: list[tuple[Any, Any]] = []
    if copied:
        asm_doc = _early_bound(adapter.currentModel, "IAssemblyDoc")
        with _telemetry.span(
            "cwm.resolve_copy_poses", puts=len(copied) * len(CHAIN_PARTS)
        ):
            for rec in copied:
                for part in CHAIN_PARTS:
                    name = rec["comps"][part]
                    comp = asm_doc.GetComponentByName(name)
                    if comp is None:
                        raise RuntimeError(f"component not found: {name!r}")
                    xform = _create_math_transform(adapter, list(rec["targets"][part]))
                    bank_puts.append((comp, xform))

    def _put_all_copies() -> float:
        t0 = time.perf_counter()
        for comp, xform in bank_puts:
            comp.Transform2 = xform
        return time.perf_counter() - t0

    for rec in copied:
        j = rec["j"]
        seed_j = rec["seed_j"]
        comps = rec["comps"]
        targets = rec["targets"]
        slice_info = rec["slice_info"]
        rocker_c = comps["ch-rocker-arm"]
        rod_c = comps["ch-connecting-rod"]
        bar_c = comps["ch-amplitude-bar"]

        def _tgt_mm(part: str) -> list[float]:
            a = targets[part]
            return [a[9] * 1000.0, a[10] * 1000.0, a[11] * 1000.0]

        off = slice_info["rocker_off"]
        ring = slice_info["rod_ring"]
        pin = slice_info["rod_pin"]
        foot = slice_info["foot"]
        try:
            with _telemetry.span(
                "cwm.pose_drive", channel=j, bank_puts=len(bank_puts)
            ) as pose_span:
                drives: list[str] = []
                bank_put_s = _put_all_copies()
                mate = spin_driver(
                    adapter,
                    component_named_ref(rocker_c, "Axis2"),
                    pivot_w,
                    (off[0], off[1]),
                    label=(f"J1 rocker ch{j:02d} spin -> {off[0]:.1f},{off[1]:.1f}"),
                    verify=(rocker_c, _tgt_mm("ch-rocker-arm")),
                )
                drives.append(mate["name"])
                bank_put_s += _put_all_copies()
                mate = distance_driver(
                    adapter,
                    component_named_ref(bar_c, "Axis2"),
                    named_ref("Right Plane", "PLANE"),
                    foot[0],
                    label=(
                        f"J3 bar ch{j:02d} AMPLITUDE drive"
                        f" foot-X={foot[0]:.2f} (amp"
                        f" {amplitudes[j]:+.1f})"
                    ),
                    verify=(bar_c, _tgt_mm("ch-amplitude-bar")),
                )
                drives.append(mate["name"])
                bank_put_s += _put_all_copies()
                if _CWM_DEBUG and j == copied[0]["j"]:
                    seed_comps = seed_by_amp[round(amplitudes[j], 6)][1]
                    for part in CHAIN_PARTS:
                        log(
                            f"  DEBUG pre-J2 mates seed {seed_comps[part]}: "
                            f"{component_mate_dump(adapter, seed_comps[part])}"
                        )
                        log(
                            f"  DEBUG pre-J2 mates copy {comps[part]}: "
                            f"{component_mate_dump(adapter, comps[part])}"
                        )
                mate = spin_driver(
                    adapter,
                    component_named_ref(rod_c, "Axis1"),
                    (pin[0], pin[1]),
                    (ring[0], ring[1]),
                    label=(
                        f"J2 rod ch{j:02d} swing -> ring {ring[0]:.1f},{ring[1]:.1f}"
                    ),
                    verify=(rod_c, _tgt_mm("ch-connecting-rod")),
                )
                drives.append(mate["name"])
                for name in reversed(drives):
                    delete_assembly_feature(adapter, name)
                pose_span.set_attribute("bank_put_s", round(bank_put_s, 3))
        except Exception:
            if _CWM_DEBUG:
                for part in CHAIN_PARTS:
                    a = component_transform(adapter, comps[part])
                    t = targets[part]
                    log(
                        f"  DEBUG ch{j:02d} {comps[part]} at-drive-fail pose:"
                        f" ({a[9] * 1000:.2f}, {a[10] * 1000:.2f},"
                        f" {a[11] * 1000:.2f})"
                        f" xrow ({a[0]:+.3f},{a[1]:+.3f},{a[2]:+.3f}) target"
                        f" ({t[9] * 1000:.2f}, {t[10] * 1000:.2f},"
                        f" {t[11] * 1000:.2f})"
                    )
                _debug_png(adapter, f"drive-fail-ch{j:02d}")
            raise
        log(
            f"ch{j:02d} <- CopyWithMates2 of ch{seed_j:02d}"
            f" (J1a {j * PITCH:.2f} mm <- channel 0 rocker"
            f" {rec['prev_rocker']}, driven to pose + freed)"
        )

    # Verify replicated channels after a closing rebuild (CopyWithMates2 return
    # values are unreliable): check translated pose, per-part mate count, and
    # under-constrained status via per-component calls (avoiding the ~20 s
    # MateGroup tree walk). Then re-ledger poses for assert_pose_ledger and
    # record freed-DOF drive specs.
    if copied:
        model = adapter.currentModel
        if not bool(adapter._attempt(lambda: model.EditRebuild3(), default=False)):
            raise RuntimeError("closing EditRebuild3 after slice replication failed")
        _debug_png(adapter, "post-rebuild")
        if _CWM_DEBUG:
            for rec in copied:
                seed_comps = seed_by_amp[round(amplitudes[rec["j"]], 6)][1]
                for part in CHAIN_PARTS:
                    log(
                        f"  DEBUG mates seed {seed_comps[part]}: "
                        f"{component_mate_dump(adapter, seed_comps[part])}"
                    )
                    log(
                        f"  DEBUG mates copy {rec['comps'][part]}: "
                        f"{component_mate_dump(adapter, rec['comps'][part])}"
                    )
        for rec in copied:
            seed_counts = slots_by_seed[rec["seed_j"]]["mate_counts"]
            for part in CHAIN_PARTS:
                name = rec["comps"][part]
                a = rec["targets"][part]
                assert_component_placed(
                    adapter,
                    name,
                    [a[9] * 1000.0, a[10] * 1000.0, a[11] * 1000.0],
                    [list(a[0:3]), list(a[3:6]), list(a[6:9])],
                )
                got = component_mate_count(adapter, name)
                if got != seed_counts[part]:
                    raise RuntimeError(
                        f"ch{rec['j']:02d} {name}: {got} mates, seed has"
                        f" {seed_counts[part]} -- the copy dropped mates"
                    )
                status = component_constrained_status(adapter, name)
                if status != UNDER_CONSTRAINED:
                    raise RuntimeError(
                        f"ch{rec['j']:02d} {name}: constrained status"
                        f" {status}, expected under-constrained"
                        f" ({UNDER_CONSTRAINED}) -- a copied mate is"
                        " unsolvable or over-defining"
                    )
        for rec in copied:
            j = rec["j"]
            rocker = rec["comps"]["ch-rocker-arm"]
            rod = rec["comps"]["ch-connecting-rod"]
            bar = rec["comps"]["ch-amplitude-bar"]
            for name in rec["comps"].values():
                reledger_to_solved(adapter, name)
            # Record the copy's 3 freed-DOF specs with labels matching the
            # authored path so _flip_sig resolves the same signatures.
            tgt = _org(adapter, rocker)
            off = world_point(adapter, rocker, ROCKER_ROD_BORE_LOCAL)
            spin_driver(
                adapter,
                component_named_ref(rocker, "Axis2"),
                pivot_w,
                (off[0], off[1]),
                label=f"J1 rocker ch{j:02d} spin -> {off[0]:.1f},{off[1]:.1f}",
                verify=(rocker, tgt),
                free_dof_key=f"rocker_angle_{j:02d}",
            )
            free_dof_keys.append(f"rocker_angle_{j:02d}")
            tgt = _org(adapter, rod)
            ring = world_point(adapter, rod, ROD_STRAP_BORE_LOCAL)
            pin = world_point(adapter, rod, ROD_PIN_BORE_LOCAL)
            spin_driver(
                adapter,
                component_named_ref(rod, "Axis1"),
                (pin[0], pin[1]),
                (ring[0], ring[1]),
                label=f"J2 rod ch{j:02d} swing -> ring {ring[0]:.1f},{ring[1]:.1f}",
                verify=(rod, tgt),
                free_dof_key=f"rod_swing_{j:02d}",
            )
            free_dof_keys.append(f"rod_swing_{j:02d}")
            tgt = _org(adapter, bar)
            foot = world_point(adapter, bar, BAR_FOOT_LOCAL)
            amplitude = foot[0] - pivot_w[0]
            distance_driver(
                adapter,
                component_named_ref(bar, "Axis2"),
                named_ref("Right Plane", "PLANE"),
                foot[0],
                label=(
                    f"J3 bar ch{j:02d} AMPLITUDE drive foot-X={foot[0]:.2f}"
                    f" (amp {amplitude:+.1f})"
                ),
                verify=(bar, tgt),
                free_dof_key=f"bar_amplitude_{j:02d}",
            )
            free_dof_keys.append(f"bar_amplitude_{j:02d}")

    # Pivot pins (MHA-SH-VN-58: RodPin + BarPin per channel) stay outside the
    # CopyWithMates slice so SLICE_MATES / SLICE_EXTERNAL remain unchanged.
    # Modelled installed flush (user ruling 2026-10-09, PR #1292 review F1),
    # placed at each host's solved pose and lock-mated (ch-channel.yaml
    # allowed_free_stems). Instances 2j+1 (RodPin) and 2j+2 (BarPin) match
    # _ch_channel_interference.
    for j in range(CHANNELS):
        # The RodPin: pressed through the fork's reamed tines, running in the
        # arm's #47 hole; its axis the rod's pin axis (Axis2@rod, rod Z), its
        # axial mid-plane the rod's Front plane.
        rod = rod_by_channel[j]
        if rod != f"ch-connecting-rod-{j + 1}":
            raise RuntimeError(
                f"ch{j:02d} rod is {rod!r}, not ch-connecting-rod-{j + 1} -- the"
                " press-fit interference contract would name the wrong pair"
            )
        a = component_transform(adapter, rod)
        pin_rows = [list(a[0:3]), list(a[3:6]), list(a[6:9])]
        pin_at = world_point(adapter, rod, ROD_PIN_BORE_LOCAL)
        arm_hole = world_point(adapter, rocker_by_channel[j], ROCKER_ROD_BORE_LOCAL)
        z_mid = z_station(j) + ARM_MID_DZ
        if (
            math.hypot(pin_at[0] - arm_hole[0], pin_at[1] - arm_hole[1]) > 0.01
            or abs(pin_at[2] - z_mid) > 0.01
            or abs(arm_hole[2] - z_mid) > 0.01
        ):
            raise RuntimeError(
                f"ch{j:02d} rod pin axis {pin_at} is not on the arm's rod hole"
                f" {arm_hole} at mid-plane z {z_mid:.3f} -- the J2 joint moved"
            )
        pin = place_component(
            adapter,
            "sh-vn-pivot-pin",
            pin_at,
            euler_from_rows(pin_rows),
            pin_rows,
            ground=False,
            configuration=_rod_pin.CONFIGURATION,
            label=f"rod pivot pin ch{j:02d} pressed",
        )
        if pin != f"sh-vn-pivot-pin-{2 * j + 1}":
            raise RuntimeError(
                f"ch{j:02d} rod pin is {pin!r}, not sh-vn-pivot-pin-{2 * j + 1} --"
                " the press-fit interference contract would name the wrong pair"
            )
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{pin}", "PLANE"),
            named_ref(f"Front Plane@{rod}", "PLANE"),
            label=f"rod pivot pin ch{j:02d} locked to {rod}",
        )

        # The BarPin: pressed through the bar's top-notch cheeks, running in
        # the lever's #47 bar-pin hole; its axis the bar's top pin bore
        # (Axis1@bar, bar X, which J3 holds coaxial with the lever's hole), its
        # origin the bore's mid-width point. The pin's Z (its axis) turns onto
        # the bar's X: rows (-bar Z, bar Y, bar X), right-handed.
        bar = bar_by_channel[j]
        lever = lever_by_channel[j]
        if bar != f"ch-amplitude-bar-{j + 1}":
            raise RuntimeError(
                f"ch{j:02d} bar is {bar!r}, not ch-amplitude-bar-{j + 1} -- the"
                " press-fit interference contract would name the wrong pair"
            )
        a = component_transform(adapter, bar)
        pin_rows = [[-value for value in a[6:9]], list(a[3:6]), list(a[0:3])]
        pin_at = world_point(adapter, bar, BAR_TOP_PIN_LOCAL)
        lever_hole = world_point(adapter, lever, LEVER_BAR_PIN_BORE_LOCAL)
        if (
            math.hypot(pin_at[0] - lever_hole[0], pin_at[1] - lever_hole[1]) > 0.01
            or abs(pin_at[2] - z_mid) > 0.01
            or abs(lever_hole[2] - z_mid) > 0.01
        ):
            raise RuntimeError(
                f"ch{j:02d} bar pin axis {pin_at} is not on the lever's bar-pin"
                f" hole {lever_hole} at mid-plane z {z_mid:.3f} -- the J3 joint moved"
            )
        pin = place_component(
            adapter,
            "sh-vn-pivot-pin",
            pin_at,
            euler_from_rows(pin_rows),
            pin_rows,
            ground=False,
            configuration=_bar_pin.CONFIGURATION,
            label=f"bar pivot pin ch{j:02d} pressed",
        )
        if pin != f"sh-vn-pivot-pin-{2 * j + 2}":
            raise RuntimeError(
                f"ch{j:02d} bar pin is {pin!r}, not sh-vn-pivot-pin-{2 * j + 2} --"
                " the press-fit interference contract would name the wrong pair"
            )
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{pin}", "PLANE"),
            named_ref(f"Front Plane@{bar}", "PLANE"),
            label=f"bar pivot pin ch{j:02d} locked to {bar}",
        )

    for j in range(CHANNELS):
        z_mid = z_station(j) + ARM_MID_DZ
        # The supplier frame has its origin at mid-length and coil axis +X.
        # These grounded components use the complete fixed measured seat.
        spec = spring_specs[j]
        pose = spec["pose"]
        _assert_spring_mount(
            spring_mounts.channel_pose(amplitudes[j]),
            amplitudes[j],
            state="catalog_seed",
        )
        _assert_spring_mount(pose, amplitudes[j], state="native_seated")
        grounded_specs.append(
            {
                "part": "ch-vn-channel-spring-installed",
                "configuration": spec["configuration"],
                "position": [*pose.centre_xy, z_mid],
                "rotation": [0.0, 0.0, 0.0],
                "rows": pose.rotation_rows,
                "label": f"channel-spring ch{j:02d} inside length={pose.length_mm:.4f}",
            }
        )
        grounded_specs.append(
            {
                "part": "ch-vn-spring-hook",
                "position": [*spring_mounts.CHANNEL_ANCHOR_XY, z_mid],
                "rotation": [0.0, 0.0, 0.0],
                "rows": IDENTITY,
                "label": f"spring-hook ch{j:02d} direct threaded seat",
            }
        )

    # Insert the fixed measured spring bank in one AddComponents3 call. The
    # persisted native gate re-enumerates every actual top-level occurrence by
    # source family and station; no ephemeral builder names carry that proof.
    for spec in grounded_specs:
        spec["ground"] = True
    place_components_batch(
        adapter, grounded_specs, label="fixed measured spring bank (grounded)"
    )

    # Verify all per-channel operational DOF remain free (one required stem per
    # family, codex 2026-07-04, plus the J5-coupled channel lever).
    n_recorded = len(collected_dof_specs())
    if n_recorded != len(free_dof_keys):
        raise RuntimeError(
            f"recorded {n_recorded} free-DOF spec(s) but expected "
            f"{len(free_dof_keys)} ({sorted(free_dof_keys)}) -- a free_dof_key "
            "was dropped or double-counted"
        )
    assert_free_dof_necessity(
        adapter,
        len(free_dof_keys),
        required_stems=(
            "ch-rocker-arm",
            "ch-connecting-rod",
            "ch-amplitude-bar",
            "ch-channel-lever",
        ),
    )
    write_dof_manifest(ASM_NAME)
    # The pins' modelled press in their reams and the set screws' threads in
    # the ears' taps are the intended overlaps.
    check_no_interference(adapter, allowed_pairs=ALLOWED_PAIRS)
    _author_settings_reference(adapter)
    # Title-block identity for the assembly drawing (draw_ch_channel_assembly.py):
    # assembly_title_properties supplies the Title/Generator and TOL_* cells
    # finalize_drawing requires without consulting the part registry;
    # released component drawing (the BOM has no material/finish columns).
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
    # Both drawing configurations own the explode: the exploded sheet's view
    # at 1:7 references Default Simplified.
    author_in_drawing_configurations(
        adapter,
        ASM_NAME,
        lambda configuration: create_channel_explode(adapter, configuration),
    )
    return save_assembly_and_images(
        adapter,
        ASM_NAME,
        native_contact_check=functools.partial(
            assert_assembly_spring_contacts,
            channel_count=CHANNELS,
        ),
    )


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Reproduction script: paper-drive subassembly (book ch. 22-23, 25).

Plotter time-base subassembly in machine coordinates (assembly origin = base
origin; base top y = 50.8; output side -Z). Rebuilt layout: one support bar,
two-piece column clamps, hanging platen with guides and locks, swinging
transgear hanger behind the bar, and the coupled power train:

    selected crank wheel -> (belt/chain, tooth ratio) -> selected knob wheel
      -> (drive collar: 2 drive pins, pressed on the shaft's knurl, Lock) -> knob shaft
         with integral 15T 48DP PA20 reducer pinion
      -> (GEAR mate 15:150) -> 150T 48DP PA20 disc
      -> (Lock: brass hub, set screw on the feed sleeve's flat) -> 12T 32DP PA20 feed pinion
      -> (RACK-PINION mate, reference pitch circumference) -> rack -> (Lock) -> platen

Kinematics: the crank-end sprocket spin is the sole free operational DOF. Every
stage is a SolidWorks mate following ``paper_drive_geom`` and
``pd_transgear_removable_spec``; the drive spec is written to the DOF manifest
for ``verify:kinematics`` without being authored into the saved assembly.
The frozen rack qualifier covers the printed admitted family on an isolated
feed datum (not whole-unit SHAKE or I+B); native builds read its cached result,
and shop receiving/loaded inspection remain separately required.

Subassembly groups:
* Support bar (28 x 9 x 452, book p. 62), clamped to each front column by
  front/back semi-arc pairs with sub-flush heads on the bar front (ch30 p002).
* Platen group (hangs on bar): platen, top/bottom back guide rails, four 1/16
  lock plates bridging behind the bar (low pan-head screws), teeth-down bottom
  rack, two brass edge clips, paper sheet, and fasteners, all lock-mated to the
  platen.
* Transgear hanger (behind bar): arm on pivot spacer and shoulder pivot screw;
  the bonded MHA-PD-23 pin carrying the 12T 32DP PA20 feed sleeve, 150T disc,
  and brass hub (MHA-PD-VN-73 set screw on the sleeve's flat), retained by the
  MHA-PD-30 thrust washer and the MHA-PD-29 front nut on the pin's #4-40 tail,
  locked by a second MHA-PD-VN-73 (owner ruling 2026-11-30, #3902, design F). The arm
  plate carries pressed MHA-PD-28 bush boring the knob shaft (thrust ring +
  faced knob cup + MHA-PD-VN-71 screw set end float). Pressed on the shaft's
  front knurled band, the drive collar (drive pins) carries the knob removable
  in the z = -152.73 chain plane, retained free by the knurled thumbnut on
  the collar pilot on the 1/4-20 stud (ch23 p. 58/59; R9-70; owner ruling
  2026-11-29, #3902).
* Latch hook: formed brass strip screwed to bar back; arm latch pin rides in
  its hole.
* ANSI #25 roller chain (native connected-linkage chain pattern) looping both
  removables; the 2.8 sprocket plate fits between inner plates.
* Spare T18 removable stored loose on the base deck.

Cross-subassembly fits (checked at top level): column clamps ride O25.4 columns
(fr-frame.SLDASM); roller chain spans knob shaft and drive-train crankshaft on
z = -152.73 (owner ruling 2026-11-29, #3902).

Fix-all strategy (M6.2): structural parts placed and fixed at exact transforms;
platen group and gear train left free and mated; transforms checked by readback;
zero interference. Engaged travel is bounded by the source-qualified finite rack
domain (operating limits, not modelled hardware stops).

Dimensions: cad/DIMENSIONS.md ch. 22-23, 25.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_paper_drive_assembly.py
"""

from __future__ import annotations

import math
import sys

from paper_drive_rack_travel import RackOperatingDomain

from _chain import (
    CENTRELINE_LEN,
    CRANK_CENTRE as CHAIN_CRANK_CENTRE,
    KNOB_CENTRE as CHAIN_KNOB_CENTRE,
    LINK_COUNT,
    LINK_PITCH,
    PIN_HALF_LEN as CHAIN_PIN_HALF_LEN,
    CRANK_PITCH_R,
    KNOB_PITCH_R,
    PLATE_HALF_H as CHAIN_PLATE_HALF_H,
    SLACK_R as CHAIN_SLACK_R,
    SPAN_A as CHAIN_SPAN_A,
    SPAN_SLACK as CHAIN_SPAN_SLACK,
    CRANK_TIP_R,
    KNOB_TIP_R,
    WRAP_R_A as CHAIN_WRAP_R_A,
    centreline_distance,
    loop_point_tangent,
)
from _check import check, log
from _com import _early_bound
from _component_order import by_name
from _component_references import component_identity, component_reference_names
from sh_vn_chain_link_spec import INNER_LINK_CONFIGURATION, OUTER_LINK_CONFIGURATION
from _appearance import POLISHED_STEEL
from _custom_properties import apply_custom_properties
from _session import run_build
from _dimensions import drive_dimension, set_global
from _drawing_marks import DRAWN_BY, mark_dimensions_for_drawing
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_tolerances import (
    set_dimension_bilateral_tolerance,
    set_dimension_symmetric_tolerance,
)
from _limit_tolerance import set_limits
from _feature_tree import name_last_feature
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
import pd_paper_drive_knob_setting_spec as KNOB_SETTING
import pd_paper_drive_cluster_float_spec as CLUSTER_FLOAT
import pd_paper_drive_setting_details_spec as SETTING_DETAILS
from _assembly_contract import assembly_contract
from _document_units import apply_package_model_units
from _assembly import (
    _rebuilt_component_name,
    activate_assembly_contract,
    angle_driver,
    apply_component_color,
    author_in_drawing_configurations,
    assembly_title_properties,
    assert_free_dof_necessity,
    check_no_interference,
    component_origin,
    coincident_mate,
    component_transform,
    distance_driver,
    lock_mate,
    named_ref,
    parallel_mate,
    place_component,
    reledger_to_solved,
    remap_front_to_machine_front,
    reset_dof_manifest,
    save_assembly_and_images,
    set_component_reference,
    world_point,
    write_dof_manifest,
)
from _assembly_couplings import (
    gear_mate,
    rack_pinion_mate,
)
from _assembly_patterns import (
    assert_pattern_targets,
    linear_component_pattern,
    grid_component_pattern,
    PatternDirection,
)
from _chain_mounts import mounted_wheels
from _pd_paper_drive_interference import ALLOWED_PAIRS
from _visibility import blank_reference_geometry, visible_reference_geometry
from _transforms import (  # noqa: E402
    IDENTITY,
    ROT_X_NEG90,
    ROT_X_POS90,
    ROT_Y_POS90,
    euler_from_rows,
    compose_rows,
    rot_z_rows,
)
from _cone_axis_constants import FRAME_FRONT_COLUMN_Z
from frame_column_stations import COLUMN_X
from fr_harmonic_base_spec import STACK_HEIGHT as BASE_DECK_Y
from _pd_paper_drive_explode import create_paper_drive_explode

ASM_NAME = "pd-paper-drive"

ROT_Y_180 = [[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, -1.0]]
ROT_X_180 = [[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]]

# --- machine anchors ---------------------------------------------------------
import pd_latch_hook_geometry as HOOK  # noqa: E402
import pd_support_bar_spec as BAR  # noqa: E402
import pd_transgear_arm_geometry as ARM  # noqa: E402
from build_pd_support_bar import (  # noqa: E402
    BAR_HEIGHT,
    BAR_LENGTH,
    CLAMP_CBORE_DEPTH,
    CLAMP_CBORE_DIA,
    CLAMP_HEAD_RECESS,
    CLAMP_HOLE_DIA,
    CLAMP_HOLE_X,
)
from _column_clamp_interface import ARC_DEPTH as ARC_FRONT_DEPTH, BAR_DEPTH  # noqa: E402
from sh_column_clamp_back_geom import (  # noqa: E402
    BLOCK_DEPTH as ARC_BACK_BLOCK_DEPTH,
    GRIP_OFFSET as ARC_BACK_GRIP_OFFSET,
    HOLE_SPEC as CLAMP_RECEIVER_SPEC,
)

COLUMN_Z = FRAME_FRONT_COLUMN_Z
# Depth chain: the front arc's front face (-129.4) carries the bar's back
# face; the bar's front face (-138.9) carries the platen's back face.
BAR_BACK_Z = COLUMN_Z - ARC_FRONT_DEPTH  # -129.4
BAR_FRONT_Z = BAR_BACK_Z - BAR_DEPTH  # -138.9
BAR_Z = (BAR_FRONT_Z + BAR_BACK_Z) / 2.0  # -134.15 bar centre

# --- platen (hangs on the bar) ----------------------------------------------
from pd_platen_spec import (  # noqa: E402
    CBORE_DEPTH as PLATEN_CBORE_DEPTH,
    CBORE_DIA as PLATEN_CBORE_DIA,
    DRAWING_PRECISION_BY_NAME as PLATEN_PRECISION,
    GUIDE_HOLE_DIA as PLATEN_GUIDE_HOLE_DIA,
    GUIDE_HOLE_X as PLATEN_GUIDE_HOLE_X,
    GUIDE_HOLE_Y as PLATEN_GUIDE_HOLE_Y,
    HEAD_RECESS as PLATEN_HEAD_RECESS,
    PLATE_HEIGHT,
    PLATE_THICKNESS,
    PLATE_WIDTH,
    SOCKET_SPEC as PLATEN_SOCKET_SPEC,
    SOCKET_THREAD_ENGAGEMENT_MIN as PLATEN_SOCKET_ENGAGEMENT_MIN,
    SOCKET_XY as PLATEN_SOCKET_XY,
    UNIT as PLATEN_UNIT,
)
from build_pd_platen_guide import (  # noqa: E402
    GUIDE_DEPTH,
    GUIDE_HEIGHT,
    GUIDE_LENGTH,
    GUIDE_SCREW_BOTTOM_CLEARANCE,
    GUIDE_SCREW_PASSAGE,
    GUIDE_SCREW_THREAD_ENGAGEMENT,
    HOLE_X as GUIDE_LOCK_HOLE_X,
    LOCK_SCREW_PASSAGE,
    LOCK_SCREW_THREAD_ENGAGEMENT,
    LOCK_SCREW_TIP_INSIDE_MIN,
    LOCK_STATION_X,
)
from build_pd_guide_lock import (  # noqa: E402
    HOLE_DIA as LOCK_HOLE_DIA,
    LOCK_HEIGHT,
    LOCK_THICK,
)

# The printed bands the lock-station sweep judges the platen's lock stack at:
# the same spec constants the guide and lock builds author on their model
# dimensions, so the sheets and the sweep read one source.
from _fit_deviations import deviations  # noqa: E402
from _printed_tolerance import drilled_oversize_mm, printed_band_mm, printed_deviations  # noqa: E402
from pd_guide_lock_spec import (  # noqa: E402
    DRAWING_PRECISION_BY_NAME as LOCK_PRECISION,
    HOLE_PATTERN_X as LOCK_HOLE_PATTERN_X,
    HOLE_Y as LOCK_HOLE_Y,
    LOCK_THICK_DEVIATIONS,
    UNIT as LOCK_UNIT,
)
from pd_platen_guide_spec import (  # noqa: E402
    GUIDE_DEPTH_BAND,
    GUIDE_DEPTH_PLACES,
    GUIDE_HEIGHT_PLACES,
    LOCK_GAP_FIT,
    TAP_Y as GUIDE_TAP_Y,
    UNIT as GUIDE_UNIT,
)
from build_pd_platen_clip import (  # noqa: E402
    CLIP_LENGTH,
    CLIP_SCREW_TIP_PROUD,
    CLIP_SCREW_TIP_PROUD_MAX,
    CLIP_SCREW_TIP_PROUD_MIN,
    CLIP_THICKNESS,
    HOLE_Y as CLIP_HOLE_Y,
    HOLE_DIA as CLIP_HOLE_DIA,
)
from sh_vn_clamp_screw_spec import (  # noqa: E402
    HEAD_DIA as CLAMP_SCREW_HEAD_DIA,
    HEAD_H as CLAMP_SCREW_HEAD_H,
    SHANK_DIA as CLAMP_SCREW_DIA,
    SHANK_LEN as CLAMP_SCREW_LEN,
)
from sh_vn_brass_fillister_screw_spec import (  # noqa: E402
    HEAD_DIA as FILLISTER_HEAD_DIA,
    HEAD_H as FILLISTER_HEAD_H,
    SHANK_DIA as FILLISTER_SHANK_DIA,
    SHANK_LEN as FILLISTER_SHANK_LEN,
)
from pd_vn_platen_clip_screw_spec import (  # noqa: E402
    HEAD_DIA as CLIP_SCREW_HEAD_DIA,
    HEAD_H as CLIP_SCREW_HEAD_H,
    SHANK_DIA as CLIP_SCREW_SHANK_DIA,
    SHANK_LEN as CLIP_SCREW_SHANK_LEN,
    THREAD as CLIP_SCREW_THREAD,
)

# The guide-lock screws alone are low slotted pan heads (R9-31): a fillister
# head on the lock back would sweep into the hanger arm as the platen feeds
# (_assert_lock_station_sweep).
from pd_vn_guide_lock_screw_spec import (  # noqa: E402
    HEAD_DIA as LOCK_SCREW_HEAD_DIA,
    HEAD_H as LOCK_SCREW_HEAD_H,
    LOCK_SET_EDGE_REACH,
    SHANK_DIA as LOCK_SCREW_SHANK_DIA,
    SHANK_LEN as LOCK_SCREW_SHANK_LEN,
)
from pd_feed_rack_spec import (  # noqa: E402
    ADDENDUM as RACK_ADDENDUM,
    FIRST_GAP_X as RACK_FIRST_GAP_X,
    FRONT_BEHIND_PLATEN as RACK_FRONT_BEHIND_PLATEN,
    FRONT_SET_BAND as RACK_FRONT_SET_BAND,
    PURCHASED_RACK_FACE_WIDTH_MAX_MM,
    PURCHASED_RACK_HEIGHT_MAX_MM,
    RACK_HEIGHT,
    RACK_THICKNESS as RACK_TEETH_THICKNESS,
    PITCH as RACK_PITCH,
    TAP_X as RACK_TAP_X,
    TAP_Z as RACK_TAP_Z,
)
import pd_platen_bottom_guide_spec as BOTTOM_GUIDE  # noqa: E402
import paper_drive_geom as PAPER_GEOMETRY  # noqa: E402
import _paper_drive_placement as PAPER_PLACEMENT  # noqa: E402
import _recording_geometry as RECORDING_GEOMETRY  # noqa: E402

PLATE_X0_PHOTO = -33.213
# ch30-p002 Pose Studio refit (2026-07-23): the platen's top-left reference
# corner was hand-aligned at (-33.213, 408.054) in the current assembly. The
# width is 300 * 0.8988 and the user-confirmed H:W ratio is 1:2, so preserving
# that top edge puts the resized plate bottom here. The fit's z delta remains
# ignored: a near-front view does not constrain depth. The placed PLATE_X0 is
# this photo x snapped to the rack's mesh phasing (below, after the stud).
PLATE_Y0 = PAPER_PLACEMENT.PLATEN_BOTTOM_Y
PLATE_FRONT_Z = BAR_FRONT_Z - PLATE_THICKNESS  # -142.75

# The feed rack MHA-PD-26 is the bare purchased strip, its crests the feed
# mesh's crest drop below the platen's bottom edge (the datum pitch-line
# distance sets it), screwed by its flat top to the bottom rail MHA-PD-27's
# underside with its front face RACK_FRONT_BEHIND_PLATEN behind the platen's
# back (owner rulings 2026-11-13, #2410: no backer, no solder). The pressed
# stud, pivot and latch pose are retained.
RACK_TIP_Y = PAPER_PLACEMENT.RACK_TIP_Y
RACK_PITCH_Y = PAPER_PLACEMENT.RACK_PITCH_Y
RACK_Y0 = RACK_TIP_Y + RACK_HEIGHT  # the flat top; Rx180: local +Y maps downward
RACK_TEETH_FRONT_Z = BAR_FRONT_Z + RACK_FRONT_BEHIND_PLATEN
RACK_BACK_Z = RACK_TEETH_FRONT_Z + RACK_TEETH_THICKNESS
RACK_TEETH_BACK_Z = RACK_BACK_Z

# The platen hangs: the bar's top edge carries the top rail's (MHA-PD-11)
# underside. The bottom rail (MHA-PD-27) seats the strip's flat top on its
# underside.
GUIDE_Y = (RACK_Y0, 317.734)  # bottom / top rail undersides (machine y)
GUIDE_HEIGHTS = (BOTTOM_GUIDE.GUIDE_HEIGHT, GUIDE_HEIGHT)
# Each rail's lock-tap row (machine y): its lock plates and screws sit on it.
LOCK_TAP_ROW_Y = (GUIDE_Y[0] + BOTTOM_GUIDE.LOCK_TAP_Y, GUIDE_Y[1] + GUIDE_TAP_Y)
# The bottom rail's y on the platen follows the strip's received height and
# the crest set at MHA-PD-00 (the rail's platen taps are transferred with the
# crests set), either way; the lock sweep and retention checks carry it.
BOTTOM_GUIDE_Y_BAND = (
    PURCHASED_RACK_HEIGHT_MAX_MM - RACK_HEIGHT + BOTTOM_GUIDE.CREST_SET_BAND
)
# The rack screws' under-head faces: MHA-PD-27's counterbore floors, the
# strip's printed screw floor above its flat top.
RACK_SCREW_FLOOR_Y = GUIDE_Y[0] + BOTTOM_GUIDE.GUIDE_HEIGHT - BOTTOM_GUIDE.SCREW_CBORE_DEPTH
BAR_TOP_Y = GUIDE_Y[1]
BAR_CY = BAR_TOP_Y - BAR_HEIGHT / 2.0  # 305.034
# The SH column clamps' screw line, below the bar's centre (pd_support_bar_spec).
CLAMP_Y = BAR_CY + BAR.CLAMP_TAP_Y  # 303.734
# The bar fills the channel between the rails down to this running clearance
# over the bottom rail's top edge (pd_support_bar_spec.BAR_HEIGHT; 1.022 with
# the 1.00 bar, owner ruling 2026-11-20, #2421): the bar hangs from the top
# rail's underside and MHA-PD-27 sits at its own y, so the gap is what is left.
BOTTOM_RAIL_CLEARANCE = BAR_TOP_Y - BAR_HEIGHT - (GUIDE_Y[0] + GUIDE_HEIGHTS[0])
LOCK_Z0 = BAR_FRONT_Z + GUIDE_DEPTH  # -128.7: lock plates on guide backs, 0.7 behind bar back face

# --- transgear (the real six-gear train) -------------------------------------
from pd_rack_pinion_spec import (  # noqa: E402
    DIAMETRAL_PITCH as DISC_DP,
    FACE_WIDTH as DISC_FACE,
    TEETH as DISC_TEETH,
)
from pd_transgear_feed_pinion_spec import (  # noqa: E402
    FACE_WIDTH as FEED_FACE,
    TEETH as FEED_TEETH,
)
import pd_rack_pinion_spec as DISC_SPEC  # noqa: E402
import pd_transgear_arm_plate_geometry as ARM_PLATE  # noqa: E402
import _transgear_arm_plate_locating_interface as LOCATING_INTERFACE  # noqa: E402
import pd_vn_transgear_arm_plate_screw_spec as PLATE_SCREW  # noqa: E402
import transgear_cluster_fit as CLUSTER  # noqa: E402
import pd_cluster_air as CLUSTER_AIR  # noqa: E402
import pd_transgear_disc_hub_geometry as DISC_HUB_GEOM  # noqa: E402
import pd_transgear_disc_hub_spec as DISC_HUB  # noqa: E402
import pd_transgear_disc_screw_spec as DISC_SCREW  # noqa: E402
import pd_transgear_drive_collar_spec as COLLAR  # noqa: E402
import pd_transgear_feed_pinion_spec as FEED  # noqa: E402
import pd_transgear_front_nut_spec as NUT  # noqa: E402
import transgear_hanger_joints as HANGER  # noqa: E402
import pd_transgear_knob_bush_geometry as BUSH  # noqa: E402
import pd_transgear_knob_cup_spec as CUP  # noqa: E402
import pd_vn_transgear_knob_cup_screw_spec as CUP_SCREW  # noqa: E402
import pd_vn_transgear_latch_pin_spec as LATCH_PIN  # noqa: E402
import pd_transgear_pin_spec as PIN  # noqa: E402
import pd_vn_transgear_pivot_screw_spec as PIVOT_SCREW  # noqa: E402
import pd_transgear_pivot_spacer_spec as SPACER  # noqa: E402
import pd_vn_transgear_pivot_spring_spec as PIVOT_SPRING  # noqa: E402
import pd_transgear_rear_bushing_spec as REAR_BUSHING  # noqa: E402
import pd_transgear_thrust_washer_spec as WASHER  # noqa: E402
import pd_vn_transgear_hub_set_screw_spec as SET_SCREW  # noqa: E402
import pd_latch_hook_bracket_screw_spec as HOOK_BRACKET_SCREW  # noqa: E402
import pd_latch_hook_spec as HOOK_SPEC  # noqa: E402

FEED_PD = FEED.PITCH_DIA
RACK_MESH_EXT = FEED.RACK_MESH_EXTENSION
# The pressed stud preserves the latch fixture; the rack's loaded pitch-line
# setting comes from the feed contact law, independently of the reducer centre.
STUD_X = ARM.STUD_MACHINE_X
STUD_XY = PAPER_PLACEMENT.STUD_XY
PIVOT_XY = PAPER_PLACEMENT.PIVOT_XY  # (-58, 303.234)
# The hanger's frame: U runs from the pivot P through the stud S, N is U
# turned +90 deg in the machine XY plane. The arm, its plate and the latch pin
# are printed in (station along U, offset along N) from P.
_ARM_REACH = math.dist(STUD_XY, PIVOT_XY)
ARM_U = (
    (STUD_XY[0] - PIVOT_XY[0]) / _ARM_REACH,
    (STUD_XY[1] - PIVOT_XY[1]) / _ARM_REACH,
)
ARM_N = (-ARM_U[1], ARM_U[0])
ARM_ANGLE_DEG = math.degrees(math.atan2(ARM_U[1], ARM_U[0]))  # -32.56


def _on_arm(station: float, offset: float = 0.0) -> tuple[float, float]:
    """Machine xy of the hanger-frame point ``P + station*U + offset*N``."""
    return (
        PIVOT_XY[0] + station * ARM_U[0] + offset * ARM_N[0],
        PIVOT_XY[1] + station * ARM_U[1] + offset * ARM_N[1],
    )


# The reducer's knob bearing follows the shared physical mounting centre.
MESH_ANGLE_DEG = DISC_SPEC.MESH_ANGLE_DEG
KNOB_SHAFT_XY = PAPER_PLACEMENT.KNOB_SHAFT_XY

# z stack of the hanger (front -Z -> back). It stands behind the bar's back
# face on the pivot spacer, so the arm clears the sliding guide-lock stations
# (_assert_lock_station_sweep).
SPACER_Z0 = BAR_BACK_Z  # -129.4: spacer bonded flush on the shoulder's end
ARM_Z0 = ARM.FRONT_FACE_MACHINE_Z  # -124.4: arm front face on the spacer
# Shoulder screw MHA-PD-VN-57 (Rx+90: shank to -Z): the shoulder bottoms on the
# bar's back face; under its head the MHA-PD-VN-63 spring (identity: its O.D.
# rim on the arm's spot-face floor, its I.D. rim under the head) holds the arm
# on the spacer.
PIVOT_SCREW_Z0 = BAR_BACK_Z + PIVOT_SCREW.SHOULDER_LEN  # under the head
PIVOT_SPRING_Z0 = ARM_Z0 + ARM.SPOT_FACE_FLOOR_FROM_FRONT  # the spot-face floor
# Arm plate (rows Rz(theta): local X along U): its face A on the arm's rear
# face; the pressed bush's hub forward to the thrust ring, its stub rearward.
PLATE_Z0 = ARM_Z0 + ARM.THICKNESS  # -114.888
PLATE_SCREW_XY = tuple(_on_arm(station) for station in ARM.PLATE_TAP_STATIONS)
PLATE_SCREW_Z0 = PLATE_Z0 + ARM_PLATE.REAR_FACE_Z  # -109.884: oval heads flush
LOCATING_PIN_XY = tuple(_on_arm(x, y) for x, y in ARM.LOCATOR_SITES_MM)
# Dowels MHA-PD-VN-64 (Rx-90: local +Y to -Z, into the arm). Origin is the
# proud end (1.70 into the plate), so the 6.0 body enters 4.30 into the arm
# without breaking out of the front face (Run 9 had origin at buried end,
# causing 9.86 mm^3 interference per dowel).
LOCATING_PIN_Z0 = PLATE_Z0 + LOCATING_INTERFACE.PROUD_MM
# Latch pin MHA-PD-VN-58 pressed along U to its proud height (set at
# assembly, #3124), its pressed end PRESS_DEPTH inside the arm's tip face,
# short of the hole's drill point (rows Rz(theta - 90): the dowel's local +Y
# along U).
LATCH_PIN_PRESSED_STATION = ARM.TIP_STATION - LATCH_PIN.PRESS_DEPTH
LATCH_PIN_POS = (
    *_on_arm(LATCH_PIN_PRESSED_STATION),
    ARM.PIN_MACHINE_Z,
)  # (43.478, 238.439, -119.651)


def _latch_pin_placed_proud() -> float:
    """The placed latch dowel's proud of the arm's tip face: its pressed end
    (``LATCH_PIN_POS``) projected onto U, plus its length."""
    station = sum((LATCH_PIN_POS[i] - PIVOT_XY[i]) * ARM_U[i] for i in (0, 1))
    return station + LATCH_PIN.LENGTH - ARM.TIP_STATION


# Disc cluster on pin MHA-PD-23 at S (R9-68), bonded in the arm with its head
# on the rear face (Ry180, stations along -Z). Stack rear-to-front: MHA-PD-24
# rear bushing on the arm's front face, MHA-PD-10 feed sleeve (carrying disc,
# hub and the hub's set screw), the loose MHA-PD-30 thrust washer on the
# sleeve's nose, then the MHA-PD-29 front nut on the pin's #4-40 tail, set
# at assembly to a feeler gap off the washer and locked by a second
# MHA-PD-VN-73 (owner ruling 2026-11-30, #3902, design F). The model takes
# nominal lengths, the cluster rearward and the model's gap
# (transgear_cluster_fit.FLOAT_MODEL), open between washer and nut.
PIN_Z0 = PIN.HEAD_SEAT_MACHINE_Z  # -114.888: the head's underside (Ry180)
REAR_BUSHING_Z0 = CLUSTER.REAR_BUSHING_REAR_Z  # on the arm's front face
FEED_Z0 = REAR_BUSHING_Z0 - REAR_BUSHING.LENGTH  # (Ry180, teeth forward)
DISC_Z0 = FEED_Z0 - FEED.DISC_FRONT_STATION  # -147.34: on the hub spigot's flange
_DISC_SCREW_R = DISC_HUB_GEOM.BOLT_CIRCLE_DIA / 2.0
DISC_SCREW_XY = tuple(
    (
        STUD_XY[0] + _DISC_SCREW_R * math.cos(math.radians(angle)),
        STUD_XY[1] + _DISC_SCREW_R * math.sin(math.radians(angle)),
    )
    for angle in DISC_HUB_GEOM.SCREW_ANGLES_DEG
)
DISC_SCREW_Z0 = DISC_Z0 - DISC_HUB.FLANGE_THICK  # -149.74: heads on the flange
# The washer (Ry180: its local +Z forward, rear face on the sleeve's nose)
# and the nut (Ry180: rear face rearward, toward the washer, the model's gap
# behind it), both revolved about the pin's axis.
WASHER_Z0 = CLUSTER.WASHER_REAR_Z  # -152.63
NUT_Z0 = CLUSTER.NUT_REAR_Z  # -154.41
# The hub's front face, its printed overall leaving it RECESS behind the
# sleeve's nose, so the washer bears on the steel nose; the hub is held on
# the step by its set screw on the sleeve's flat (owner ruling 2026-11-29,
# #3902, H2).
HUB_FRONT_Z = DISC_Z0 + DISC_HUB.HUB_FRONT_Z


# Owner ruling 2026-11-29 (#3902, H2): the MHA-PD-VN-73 cup-point set screw,
# radial in the hub's base step on local -Y at SET_SCREW_Z in the hub frame,
# its cup on the sleeve's flat, FLAT_TO_AXIS below the axis (hub identity and
# sleeve Ry180 both keep machine Y, so the flat faces machine -Y). Its part
# frame has the cup end at the origin and +Y along the axis to the socket,
# so Rx(180) runs it outward along machine -Y.
HUB_SET_SCREW_ROT = ROT_X_180
HUB_SET_SCREW_Z = DISC_Z0 + DISC_HUB.SET_SCREW_Z
HUB_SET_SCREW_ORIGIN = (
    STUD_XY[0],
    STUD_XY[1] - FEED.FLAT_TO_AXIS,
    HUB_SET_SCREW_Z,
)

# Owner ruling 2026-11-30 (#3902, design F): the second MHA-PD-VN-73, radial
# in the nut's #0-80 tap on its local +Y at SET_SCREW_STATION ahead of its
# rear face, its cup in the spot drilled SPOT_DEPTH into the tail's crest at
# fit-up (the pin's model carries no spot: _pd_paper_drive_interference
# bounds the cup there). The nut's Ry180 keeps machine Y, so the tap faces
# machine +Y: the socket is reached from above, in front of the platen
# group's frontmost face (_assert_nut_set_screw_access), where nothing of
# the hanger, the knob stack (at K, 168 deg round S) or the platen stands.
# The identity keeps the screw's +Y (cup to socket) outward along machine +Y.
NUT_SET_SCREW_ROT = IDENTITY
NUT_SET_SCREW_Z = NUT_Z0 - NUT.SET_SCREW_STATION
NUT_SET_SCREW_ORIGIN = (
    STUD_XY[0],
    STUD_XY[1] + PIN.TAIL_DIA / 2.0 - NUT.SPOT_DEPTH,
    NUT_SET_SCREW_Z,
)
NUT_SET_SCREW_SOCKET_Y = NUT_SET_SCREW_ORIGIN[1] + SET_SCREW.LENGTH

import sh_vn_sprocket_drive_pin_spec as KNOB_PIN  # noqa: E402
import pd_transgear_removable_spec as REMOVABLE  # noqa: E402
import _sprocket_seat_geometry as seat_geometry  # noqa: E402
import pd_transgear_knob_shaft_spec as KNOB_SPEC  # noqa: E402
from pd_transgear_thumbnut_spec import (  # noqa: E402
    HEAD_DIA as THUMBNUT_HEAD_DIA,
    OVERALL_LENGTH as THUMBNUT_LEN,
    THREAD as THUMBNUT_THREAD,
)

# The knob shaft's integral stock-form 15T 48DP PA20 is the third gear.
THIRD_TEETH = KNOB_SPEC.TEETH
THIRD_DP = KNOB_SPEC.DIAMETRAL_PITCH
THIRD_FACE = KNOB_SPEC.FACE_WIDTH


# Both mounted removables (knob and crank) share one axial band: front face
# BAND_FRONT_Z, rear face SEAT_FACE_Z, chain mid-plane CHAIN_MID_Z
# (_sprocket_seat_geometry). Placed on their front face (identity: pin holes on +/-Y).
REMOVABLE_Z0 = seat_geometry.BAND_FRONT_Z  # -154.13
CHAIN_MID_Z = seat_geometry.CHAIN_MID_Z  # both selected wheels coplanar
REMOVABLE_TIP_R = {
    name: REMOVABLE.outside_dia(teeth) / 2.0 for name, teeth in REMOVABLE.CONFIGS
}
# Effective belt/chain diameters N * p / pi so the coupling ratio equals the exact tooth ratio.
CHAIN_PULLEY_DIA = {
    name: teeth * REMOVABLE.CHAIN_PITCH / math.pi for name, teeth in REMOVABLE.CONFIGS
}

# Knob stack on K (front -> back): thumbnut | knob wheel | drive collar | 15T |
# thrust ring | bush hub | plate (bush press) | bush stub | knob cup | cup screw.
# The collar is faced to the measured depth at fit-up, then pressed over the
# shaft's knurl until its rear meets F (transgear_cluster_fit.F_Z, step
# collar-shoulder-seated). The REF nominal model seats on F, leaving the
# facing allowance as air behind the wheel inside the wheel's float under
# the nut.
KNOB_SHAFT_Z0 = CLUSTER.F_Z  # F
KNOB_COLLAR_SEAT_Z = seat_geometry.SEAT_FACE_Z  # -151.33, the wheel's rear
KNOB_COLLAR_FITTED_LENGTH = KNOB_SHAFT_Z0 - KNOB_COLLAR_SEAT_Z
KNOB_COLLAR_Z0 = KNOB_SHAFT_Z0 - COLLAR.LENGTH  # the REF nominal's front
KNOB_COLLAR_REAR_Z = KNOB_COLLAR_Z0 + COLLAR.LENGTH  # on F
# 0.0184 with the .126 collar (owner ruling 2026-11-29, #3902).
KNOB_COLLAR_FRONT_GAP = KNOB_COLLAR_Z0 - KNOB_COLLAR_SEAT_Z
# The two MHA-SH-VN-60 dowels pressed through the collar's holes (Rx-90: pin +Y ->
# -Z), rounded ends DRIVE_PIN_PROUD in front of it, in the wheel's pin holes.
KNOB_DRIVE_PIN_TIP_Z = KNOB_COLLAR_Z0 - COLLAR.DRIVE_PIN_PROUD
KNOB_DRIVE_PIN_Z0 = KNOB_DRIVE_PIN_TIP_Z + KNOB_PIN.LENGTH  # -148.9367
# Behind the 15T (all Rx+90, local +Y rearward): the thrust ring to the
# MHA-PD-28 bush's hub face, the bush pressed in the plate with its shoulder
# on face A (owner ruling 2026-11-20, #2425), and the knob cup on the
# journal's rear end END_FLOAT behind the bush's rear face (the cup's front is
# faced to it at fit-up), held by the MHA-PD-VN-71 #2-56 fillister on the axis:
# its under-head plane on the cup web's rear face (the counterbore floor), its
# shank forward through the web's #33 hole into the journal's rear tap.
KNOB_RING_Z0 = KNOB_SHAFT_Z0 + KNOB_SPEC.FACE_WIDTH  # -142.2184
KNOB_BUSH_Z0 = PLATE_Z0 - BUSH.HUB_LENGTH  # -135.4366, the hub face
KNOB_BUSH_REAR_Z = PLATE_Z0 + BUSH.STUB_LENGTH  # -106.4044, the cup's thrust face
KNOB_CUP_Z0 = KNOB_SHAFT_Z0 + KNOB_SPEC.CUP_FACE_Z  # -106.2012
KNOB_END_FLOAT = KNOB_CUP_Z0 - KNOB_BUSH_REAR_Z
KNOB_SHAFT_REAR_Z = KNOB_SHAFT_Z0 + KNOB_SPEC.REAR_END_Z
KNOB_CUP_SCREW_Z0 = KNOB_CUP_Z0 + CUP.LENGTH - CUP.CBORE_DEPTH
KNOB_CUP_SCREW_TIP_Z = KNOB_CUP_SCREW_Z0 - CUP_SCREW.LENGTH
# The fully threaded shank's length inside the journal's tap.
KNOB_CUP_SCREW_ENGAGED = KNOB_SHAFT_REAR_Z - KNOB_CUP_SCREW_TIP_Z

# Statistical air stack between 150T disc rear face (MHA-SH-VN-59 DiscScrew tips
# sit inside it) and platen front face (pd_cluster_air), cluster rearward: the
# sleeve on the rear bushing on the arm's front face. Closures: clearances
# (platen float with yaw lever, sleeve cock on pin over smallest Ø9 rear
# bushing) and printed and set tolerances (spacer length/parallelism tilting
# about P per Codex P1 on 6c385465d, bar depth, platen/disc thickness, the
# step's STEP_TERMS + spigot length, step/spigot/flange squareness, disc
# parallelism, pin S projected axis zone, and the hub's rock on the boss, an
# after-setting residual: delegated ruling 2026-11-30 (Main), #3902).
# MHA-PD-00 accepts it on the .0015 leaf ("platen-air-accepted").
PLATEN_YAW_LEVER = (BAR_LENGTH / 2.0) / (BAR_LENGTH / 2.0 - LOCK_STATION_X[0])
# The platen prints its thickness (pd_platen_spec DRAWING_PRECISION); the band
# is the larger printed deviation from the model (the printed value rounds
# off the model nominal).
_PLATEN_THICKNESS_BAND = max(
    map(abs, printed_deviations(PLATE_THICKNESS, PLATEN_PRECISION["Depth"], unit=PLATEN_UNIT))
)
# How far rearward of the model the strip's back face can stand: its front
# set behind the platen back at MHA-PD-00 and its received face width.
_RACK_BACK_REARWARD_BAND = RACK_FRONT_SET_BAND + (
    PURCHASED_RACK_FACE_WIDTH_MAX_MM - RACK_TEETH_THICKNESS
)
DISC_PLATEN_NOMINAL = PLATE_FRONT_Z - (DISC_Z0 + DISC_SPEC.FACE_WIDTH)  # 1.59
CLUSTER_TILT_AT_DISC_RIM = (
    (
        DISC_SPEC.OUTSIDE_DIA
        - (REAR_BUSHING.OD - printed_band_mm(REAR_BUSHING.OD_PLACES, unit=REAR_BUSHING.UNIT))
    )
    / 2.0
    * CLUSTER.BORE_DIAMETRAL_CLEARANCE[1]
    / (FEED.OVERALL_LENGTH - FEED.OVERALL_LENGTH_BAND)
)  # 0.0317
# The hanger tilts about P by the spacer's face parallelism
# (transgear_hanger_joints.HANGER_TILT): a point r from P moves r times it.
_P_TO_S = math.dist(PIVOT_XY, STUD_XY)  # 68.81
_P_TO_DISC_RIM = _P_TO_S + DISC_SPEC.OUTSIDE_DIA / 2.0
HANGER_TILT_AT_DISC_RIM = HANGER.HANGER_TILT * _P_TO_DISC_RIM  # 0.2248
HANGER_TILT_AT_FEED_TIPS = HANGER.HANGER_TILT * (
    _P_TO_S + FEED.OUTSIDE_DIA / 2.0
)
# The disc's rear face at its rim against the sleeve's axis: the hub rocking
# on the boss as its set screw clamps it on the sleeve's flat (owner ruling
# 2026-11-29, #3902, H2; frozen once set, so a residual) over
# its shortest round engagement, levered from its step contact; then, each
# zone scaled from its diameter to the rim, the sleeve's step face square to
# its bore, the hub's spigot end and flange rear face square to its bore,
# and the disc's rear face parallel to its front (clamp) face.
_DISC_RIM_R = DISC_SPEC.OUTSIDE_DIA / 2.0
DISC_HUB_ROCK_AT_RIM = (
    (_DISC_RIM_R - DISC_HUB.SEAT_CONTACT_R)
    * DISC_HUB.BOSS_CLEARANCE
    / DISC_HUB.ROUND_ENGAGEMENT_MIN
)
_STEP_AT_RIM = (
    _DISC_RIM_R * FEED.STEP_FACE_PERPENDICULARITY / FEED.STEP_FACE_PERPENDICULARITY_ZONE_DIA
)
_SPIGOT_END_AT_RIM = (
    _DISC_RIM_R
    * DISC_HUB.SPIGOT_END_PERPENDICULARITY
    / DISC_HUB.SPIGOT_END_PERPENDICULARITY_ZONE_DIA
)
_FLANGE_AT_RIM = (
    _DISC_RIM_R
    * DISC_HUB.FLANGE_FACE_PERPENDICULARITY
    / DISC_HUB.FLANGE_FACE_PERPENDICULARITY_ZONE_DIA
)
_DISC_REAR_PARALLELISM = DISC_SPEC.REAR_FACE_PARALLELISM_BOUND_MM
DISC_MOUNT_WOBBLE = (
    DISC_HUB_ROCK_AT_RIM
    + _STEP_AT_RIM
    + _SPIGOT_END_AT_RIM
    + _FLANGE_AT_RIM
    + _DISC_REAR_PARALLELISM
)
# The pin's axis in its S projected zone tilts the whole cluster; at the rim
# it levers from the step contact's edge, as the hub's rock does.
PIN_ZONE_TILT_AT_DISC_RIM = CLUSTER_AIR.S_ZONE_TILT * (_DISC_RIM_R - DISC_HUB.SEAT_CONTACT_R)
# The least air the disc's rear face keeps to the platen's front (D10,
# pd_cluster_air.PLATEN_AIR_MIN).
DISC_PLATEN_AIR_MIN = CLUSTER_AIR.PLATEN_AIR_MIN
PLATEN_AIR = CLUSTER_AIR.AirStack(
    "MHA-PD-06 disc to MHA-PD-02 platen air",
    DISC_PLATEN_NOMINAL,
    {
        "platen float at the near lock": LOCK_GAP_FIT[1] * PLATEN_YAW_LEVER,
        "sleeve cocking on the pin": CLUSTER_TILT_AT_DISC_RIM,
        "hub rock on the sleeve boss": DISC_HUB_ROCK_AT_RIM,
        "MHA-PD-20 spacer length": SPACER.LENGTH_BAND,
        "MHA-PD-07 support bar depth": BAR.BAR_DEPTH_REACH,
        "MHA-PD-02 platen thickness": _PLATEN_THICKNESS_BAND,
        "MHA-PD-06 disc thickness": DISC_SPEC.FACE_WIDTH_MAX - DISC_SPEC.FACE_WIDTH,
        **dict(CLUSTER.STEP_TERMS),
        CLUSTER.SP[0]: CLUSTER.SP[2],
        "MHA-PD-20 spacer rear face parallelism": SPACER.REAR_FACE_PARALLELISM
        / SPACER.FACE_PARALLELISM_ZONE_DIA
        * _P_TO_DISC_RIM,
        "sleeve step face perpendicularity": _STEP_AT_RIM,
        "hub spigot end perpendicularity": _SPIGOT_END_AT_RIM,
        "hub flange rear face perpendicularity": _FLANGE_AT_RIM,
        "MHA-PD-06 disc rear face parallelism": _DISC_REAR_PARALLELISM,
        "pin S projected axis zone": PIN_ZONE_TILT_AT_DISC_RIM,
    },
    DISC_PLATEN_AIR_MIN,
)
# Collar and platen air by the governing method (raises if either closes).
CLUSTER_AIRS = CLUSTER_AIR.require_air(PLATEN_AIR)
DISC_PLATEN_AIR = CLUSTER_AIRS["platen_air"]
# The platen stack at the arithmetic worst case: the rack reach below reads it.
DISC_PLATEN_AIR_WORST = PLATEN_AIR.arithmetic_mm
# R9-67/R9-68: worst-case reach of the rack front face ahead of the feed
# sleeve's rear face (MHA-PD-00, #2410), derived from the arithmetic worst-case
# platen air (conservative) after removing terms outside the sleeve-to-platen-back
# path and substituting tilts at the 12T tips.
CLUSTER_TILT_AT_FEED_TIPS = (
    (
        FEED.OUTSIDE_DIA
        - (REAR_BUSHING.OD - printed_band_mm(REAR_BUSHING.OD_PLACES, unit=REAR_BUSHING.UNIT))
    )
    / 2.0
    * CLUSTER.BORE_DIAMETRAL_CLEARANCE[1]
    / (FEED.OVERALL_LENGTH - FEED.OVERALL_LENGTH_BAND)
)  # 0.0034
RACK_FRONT_FROM_SLEEVE_REAR_WORST = (
    FEED.DISC_FRONT_STATION
    - DISC_SPEC.FACE_WIDTH_MAX
    + FEED.DISC_FRONT_STATION_BAND
    - DISC_PLATEN_AIR_WORST
    - _PLATEN_THICKNESS_BAND
    - DISC_MOUNT_WOBBLE
    - CLUSTER_TILT_AT_DISC_RIM
    + CLUSTER_TILT_AT_FEED_TIPS
    - HANGER_TILT_AT_DISC_RIM
    + HANGER_TILT_AT_FEED_TIPS
    - PLATE_THICKNESS
    - (RACK_FRONT_BEHIND_PLATEN - RACK_FRONT_SET_BAND)
)

# Stack D: a bought #25 chain floated rearmost on the thinnest knob-wheel plate
# reaches CHAIN_REACH_REAR_WORST behind the seat face and must clear the disc.
# It bounds the chain plane's rearward move (owner ruling 2026-11-29, #3902).
CHAIN_REACH_REAR_WORST = seat_geometry.CHAIN_REACH_REAR_WORST  # 3.587
# Print-worst drive collar radius must clear the knob-wheel chain plates' inner
# edge (CAD and ANSI) with the wheel floated by KNOB_WHEEL_SEAT_FLOAT.
KNOB_CHAIN_INNER_R = min(
    REMOVABLE.chain_plate_inner_radius(REMOVABLE.KNOB_TEETH, h)
    for h in (2.0 * CHAIN_PLATE_HALF_H, REMOVABLE.ANSI_PLATE_HEIGHT)
)
KNOB_COLLAR_R_WORST = (COLLAR.OD + max(COLLAR.OD_BAND)) / 2.0  # 8.75
# Knob-wheel float on MHA-PD-22's pins (mirrors dt_crankshaft_spec.WHEEL_SEAT_FLOAT):
# half hole-to-pin clearance plus pin-centre shift (COLLAR.PIN_CENTRE_SHIFT_MAX,
# +/-.002 for REF targets per fit audit Q8) and hole-centre band (+/-.0015),
# capped by pilot bore clearance.
KNOB_SEAT_PIN_CENTRE_TOL = COLLAR.PIN_CENTRE_SHIFT_MAX
KNOB_SEAT_HOLE_CENTRE_TOL = REMOVABLE.PIN_LOCATION_TOL
KNOB_WHEEL_SEAT_FLOAT = min(
    (
        seat_geometry.PIN_HOLE_DIA
        + drilled_oversize_mm(unit=REMOVABLE.UNIT)
        - (KNOB_PIN.DIA + KNOB_PIN.DIA_BAND_IN[0] * KNOB_PIN.MM_PER_IN)
    ) / 2.0
    + KNOB_SEAT_PIN_CENTRE_TOL
    + KNOB_SEAT_HOLE_CENTRE_TOL,
    max(COLLAR.PILOT_BORE_CLEARANCE),
)  # 0.177

# Thumbnut MHA-PD-13 (ch23 p. 58/59 + video 4/4 "unscrew the nut that holds the
# other gear in place"): outermost on the knob shaft's 1/4-20 stud, its seat
# face on the collar pilot THUMBNUT_AIR proud of the wheel so the wheel floats
# free (R9-70, N-A). Rx(-90): local +Y -> -Z, spanning THUMBNUT_Z0 ..
# THUMBNUT_Z0 - THUMBNUT_LEN.
THUMBNUT_Z0 = KNOB_COLLAR_Z0 - COLLAR.PILOT_LENGTH  # -154.2132 (seat face)
# Nominal proud less the faced remainder at the collar front.
THUMBNUT_AIR = REMOVABLE_Z0 - THUMBNUT_Z0  # 0.0832
THUMBNUT_FRONT_Z = THUMBNUT_Z0 - THUMBNUT_LEN  # -168.18 (rim)
KNOB_SHAFT_FRONT_Z = KNOB_SHAFT_Z0 - KNOB_SPEC.TIP_STATION  # -167.67 (stud tip)
THUMBNUT_ENGAGEMENT = THUMBNUT_Z0 - KNOB_SHAFT_FRONT_Z  # 13.46
# Thumbnut head must radially clear the chain wrap ahead of the knob wheel.
_chain_inner_wrap_r = KNOB_PITCH_R - CHAIN_PLATE_HALF_H
# Bought chain floated frontmost reaches CHAIN_REACH_FRONT ahead of seat (-157.62);
# nut and shaft stay radially inside the ANSI plates' inner edge.
CHAIN_FRONT_Z_WORST = seat_geometry.SEAT_FACE_Z - seat_geometry.CHAIN_REACH_FRONT  # -157.6165

# Latch hook MHA-PD-14 (contract §4.4): formed 0.8 brass, base on bar back
# under two MHA-PD-VN-59 screws; part axes match machine axes (LOCAL_TO_MACHINE).
LATCH_HOOK_POS = list(HOOK.PART_ORIGIN_MACHINE)

# Hook's two MHA-PD-VN-59 #4-40 screws (Rx+90: shanks to -Z) into bar taps.
HOOK_BRACKET_SCREW_POS = tuple(
    (x, HOOK.SCREW_Y, BAR_BACK_Z + HOOK.SHEET_T) for x in HOOK.SCREW_X
)  # (65.0 / 72.0, 303.234, -129.1)

# Mesh phasing: build_fixed_gear puts a disc tooth on +X (2.4 deg pitch;
# MESH_ANGLE is a multiple, so identity spin points a tooth along S -> K).
# FRONT_STACK_PHASE_DEG clocks the knob shaft's 15T gap to face it.
THIRD_GAMMA = 360.0 / THIRD_TEETH  # 24
_MESH_AZ = 180.0 + MESH_ANGLE_DEG  # 12: from the knob axis toward the stud
THIRD_PHASE_DEG = KNOB_SPEC.FRONT_STACK_PHASE_DEG  # 0: nearest representative
# Rigidly clock the complete mounted front stack to the actual integral
# shaft. Spare inventory and the intentionally visual native chain are separate.
KNOB_FRONT_STACK_ROT = rot_z_rows(THIRD_PHASE_DEG)
KNOB_DRIVE_PIN_ROT = compose_rows(ROT_X_NEG90, KNOB_FRONT_STACK_ROT)
KNOB_DRIVE_PIN_XY = tuple(
    (
        KNOB_SHAFT_XY[0] + side * COLLAR.PIN_CIRCLE_RADIUS * KNOB_FRONT_STACK_ROT[1][0],
        KNOB_SHAFT_XY[1] + side * COLLAR.PIN_CIRCLE_RADIUS * KNOB_FRONT_STACK_ROT[1][1],
    )
    for side in (1.0, -1.0)
)  # local +Y first: DrivePinAxis1, even after the actual assembly spin
# Feed sleeve (Ry180) has a tooth at +90 deg (3 * 30), so a rack gap centre
# must land on the stud's X. Rack ends sit flush with the platen (MHA-PD-00,
# #2410); shift PLATE_X0_PHOTO by <= half a pitch to align a gap (Rx180 teeth-down).
PLATE_X0_PHASING = math.remainder(
    STUD_XY[0] - RACK_FIRST_GAP_X - PLATE_X0_PHOTO, RACK_PITCH
)  # -0.0355
PLATE_X0 = PLATE_X0_PHOTO + PLATE_X0_PHASING  # -33.2485
RACK_X0 = PLATE_X0  # ends flush

# Spare T18 removable stored flat on the base deck (Rx(-90) maps local +Z to
# +Y so thickness rises off the deck). Kept inside this subassembly as a sibling
# of the mounted removables to avoid leaf-name clashes at top level. Positioned
# at X=140 (black deck ends at X=167 per user ruling 2026-10-09; spans 120..160
# west of the rocker-support foot) and Z=-75.1 (5 mm clear of nameplate Z=-50.165).
SPARE_GEAR_POS = (140.0, BASE_DECK_Y, -75.1)

# --- fasteners ----------------------------------------------------------------
# Platen-clip screws (pd-vn-platen-clip-screw): heads on the clips' flat sheet,
# shanks through #2 clearance holes into #2-56 through receivers in the platen.
CLIP_SCREW_XY = tuple((PLATE_X0 + sx, PLATE_Y0 + sy) for sx, sy in PLATEN_SOCKET_XY)
# The clips run from the platen's top edge down; their end holes (inset
# CLIP_HOLE_INSET) must land exactly on the platen's edge sockets.
_CLIP_Y0_LOCAL = PLATE_HEIGHT - CLIP_LENGTH  # 51.32
# The machine reflection swaps the platen's two local edge rows.  The right
# holder uses Rz(+90) from the lower end; the left holder uses Rz(-90) from the
# upper end.  Thus both spring rails (local +Y) point inward, toward the paper,
# and stop short of it (test_pd_platen_refit holds the gap).
_CLIP_RIGHT_SX = PLATEN_SOCKET_XY[0][0]
_CLIP_LEFT_SX = PLATEN_SOCKET_XY[2][0]
_CLIP_BOTTOM_Y = PLATE_Y0 + _CLIP_Y0_LOCAL
_CLIP_TOP_Y = PLATE_Y0 + PLATE_HEIGHT
CLIP_PLACEMENTS = (
    (
        _CLIP_RIGHT_SX,
        PLATE_X0 + PLATE_WIDTH - _CLIP_RIGHT_SX + CLIP_HOLE_Y,
        _CLIP_BOTTOM_Y,
        90.0,
    ),
    (
        _CLIP_LEFT_SX,
        PLATE_X0 + PLATE_WIDTH - _CLIP_LEFT_SX - CLIP_HOLE_Y,
        _CLIP_TOP_Y,
        -90.0,
    ),
)
GUIDE_SCREW_XY = tuple(
    (PLATE_X0 + x, PLATE_Y0 + y)
    for y in PLATEN_GUIDE_HOLE_Y
    for x in PLATEN_GUIDE_HOLE_X
)
# Lock screws: 2 per lock plate, heads on the lock backs, into each rail's
# lock-tap row.
LOCK_SCREW_XY = tuple(
    (PLATE_X0 + x, row) for row in LOCK_TAP_ROW_Y for x in GUIDE_LOCK_HOLE_X
)

# Placed parts that can reach the chain plane (the band the bought chain
# sweeps, z CHAIN_FRONT_Z_WORST .. seat + CHAIN_REACH_REAR_WORST), as coaxial
# cylinder envelopes (label, axis xy, radius, z front, z back). The chain's
# own wheels are its intended contact. An axis of None stands for platen-
# group furniture that rides the feed: only axial air can clear it.
CHAIN_PLANE_ENVELOPES = (
    (
        "front nut",
        STUD_XY,
        NUT.OD / 2.0,
        NUT_Z0 - NUT.LENGTH,
        NUT_Z0,
    ),
    ("pin", STUD_XY, PIN.DIA / 2.0, PIN.TIP_MACHINE_Z, PIN_Z0),
    (
        "thrust washer",
        STUD_XY,
        WASHER.OD / 2.0,
        WASHER_Z0 - WASHER.THICKNESS,
        WASHER_Z0,
    ),
    ("rear bushing", STUD_XY, REAR_BUSHING.OD / 2.0, FEED_Z0, REAR_BUSHING_Z0),
    (
        "disc hub",
        STUD_XY,
        DISC_HUB.STEP_DIA / 2.0,
        DISC_Z0 + DISC_HUB.HUB_FRONT_Z,
        DISC_Z0 - DISC_HUB.FLANGE_THICK,
    ),
    (
        "disc hub flange",
        STUD_XY,
        DISC_HUB.FLANGE_DIA / 2.0,
        DISC_Z0 - DISC_HUB.FLANGE_THICK,
        DISC_Z0,
    ),
    *(
        (
            "disc screw head",
            xy,
            DISC_SCREW.HEAD_DIA / 2.0,
            DISC_SCREW_Z0 - DISC_SCREW.HEAD_H,
            DISC_SCREW_Z0,
        )
        for xy in DISC_SCREW_XY
    ),
    ("reducer disc", STUD_XY, DISC_SPEC.OUTSIDE_DIA / 2.0, DISC_Z0, DISC_Z0 + DISC_FACE),
    ("feed sleeve", STUD_XY, FEED.OUTSIDE_DIA / 2.0, FEED_Z0 - FEED_FACE, FEED_Z0),
    (
        "drive collar",
        KNOB_SHAFT_XY,
        COLLAR.OD / 2.0,
        KNOB_COLLAR_Z0 - COLLAR.PILOT_LENGTH,
        KNOB_COLLAR_REAR_Z,
    ),
    *(
        (
            "knob drive pin",
            xy,
            KNOB_PIN.DIA / 2.0,
            KNOB_DRIVE_PIN_TIP_Z,
            KNOB_DRIVE_PIN_Z0,
        )
        for xy in KNOB_DRIVE_PIN_XY
    ),
    (
        "knob shaft",
        KNOB_SHAFT_XY,
        KNOB_SPEC.OUTSIDE_DIA / 2.0,
        KNOB_SHAFT_FRONT_Z,
        KNOB_SHAFT_REAR_Z,
    ),
    ("thumbnut", KNOB_SHAFT_XY, THUMBNUT_HEAD_DIA / 2.0, THUMBNUT_FRONT_Z, THUMBNUT_Z0),
    (
        "platen-clip screw heads (the platen group's frontmost)",
        None,
        0.0,
        PLATE_FRONT_Z - CLIP_THICKNESS - CLIP_SCREW_HEAD_H,
        PLATE_FRONT_Z,
    ),
)

LOCK_PLATE_Y = (
    (LOCK_TAP_ROW_Y[0] - LOCK_HOLE_Y, LOCK_TAP_ROW_Y[0] - LOCK_HOLE_Y + LOCK_HEIGHT),
    (LOCK_TAP_ROW_Y[1] + LOCK_HOLE_Y - LOCK_HEIGHT, LOCK_TAP_ROW_Y[1] + LOCK_HOLE_Y),
)


def _assert_fastener_stacks() -> None:
    """Prove every selected stock screw has clearance and useful engagement."""

    def nonnegative(label: str, value: float) -> float:
        if value < -1e-9:
            raise AssertionError(f"{label} is negative ({value:.6f} mm)")
        return value

    def valid_engagement(label: str, engagement: float, major_dia: float) -> None:
        nonnegative(label, engagement)
        if engagement + 1e-9 < major_dia:
            raise AssertionError(
                f"{label} {engagement:.4f} mm is less than one screw diameter "
                f"({major_dia:.4f} mm)"
            )

    # 90280A201 clamps: head seat -> remaining bar -> front clamp -> the open
    # grip gap (the back arc's mating face stops ARC_BACK_GRIP_OFFSET short of
    # the column axis, sh_column_clamp_back_geom) -> tapped back clamp. The
    # receiver is through, so its unused thickness is clearance, never a blind
    # bottom.
    if (
        CLAMP_RECEIVER_SPEC.kind,
        CLAMP_RECEIVER_SPEC.size,
        CLAMP_RECEIVER_SPEC.end,
    ) != ("tapped", "#8-32", "through_all"):
        raise AssertionError("clamp receiver is not a through #8-32 tap")
    clamp_passage = (
        BAR_DEPTH - CLAMP_CBORE_DEPTH + ARC_FRONT_DEPTH + ARC_BACK_GRIP_OFFSET
    )
    clamp_engagement = CLAMP_SCREW_LEN - clamp_passage
    nonnegative("clamp head recess", CLAMP_CBORE_DEPTH - CLAMP_SCREW_HEAD_H)
    nonnegative(
        "clamp head radial clearance", (CLAMP_CBORE_DIA - CLAMP_SCREW_HEAD_DIA) / 2.0
    )
    nonnegative(
        "clamp shank radial clearance", (CLAMP_HOLE_DIA - CLAMP_SCREW_DIA) / 2.0
    )
    valid_engagement("clamp #8-32 engagement", clamp_engagement, CLAMP_SCREW_DIA)
    nonnegative("clamp receiver tip clearance", ARC_BACK_BLOCK_DEPTH - clamp_engagement)
    if abs(CLAMP_CBORE_DEPTH - CLAMP_SCREW_HEAD_H - CLAMP_HEAD_RECESS) > 1e-9:
        raise AssertionError("clamp head is not recessed by CLAMP_HEAD_RECESS")

    # 90114A511 guide screws: exact head recess, positive shank clearance,
    # 5.4178-mm engagement, and positive blind-bottom clearance.
    nonnegative("guide head recess", PLATEN_CBORE_DEPTH - FILLISTER_HEAD_H)
    nonnegative(
        "guide head radial clearance", (PLATEN_CBORE_DIA - FILLISTER_HEAD_DIA) / 2.0
    )
    nonnegative(
        "guide shank radial clearance",
        (PLATEN_GUIDE_HOLE_DIA - FILLISTER_SHANK_DIA) / 2.0,
    )
    if abs(PLATEN_CBORE_DEPTH - FILLISTER_HEAD_H - PLATEN_HEAD_RECESS) > 1e-9:
        raise AssertionError("guide head is not recessed by PLATEN_HEAD_RECESS")
    if (
        abs(GUIDE_SCREW_PASSAGE + GUIDE_SCREW_THREAD_ENGAGEMENT - FILLISTER_SHANK_LEN)
        > 1e-9
    ):
        raise AssertionError("guide screw stack does not consume the stock shank")
    valid_engagement(
        "guide #4-40 engagement", GUIDE_SCREW_THREAD_ENGAGEMENT, FILLISTER_SHANK_DIA
    )
    nonnegative("guide screw blind-bottom clearance", GUIDE_SCREW_BOTTOM_CLEARANCE)

    # The low slotted pan-head guide-lock screws (R9-31, R9-48) take the real
    # 1/16-sheet plate and 9.525-mm under-head length; the guide's through tap
    # receives the remaining 7.9375 mm and the tip stops inside the rail.
    nonnegative(
        "lock shank radial clearance", (LOCK_HOLE_DIA - LOCK_SCREW_SHANK_DIA) / 2.0
    )
    if abs(LOCK_SCREW_PASSAGE - LOCK_THICK) > 1e-9:
        raise AssertionError(
            "lock screw passage does not equal the real plate thickness"
        )
    if (
        abs(LOCK_SCREW_PASSAGE + LOCK_SCREW_THREAD_ENGAGEMENT - LOCK_SCREW_SHANK_LEN)
        > 1e-9
    ):
        raise AssertionError("lock screw stack does not consume the stock shank")
    valid_engagement(
        "lock #4-40 engagement", LOCK_SCREW_THREAD_ENGAGEMENT, LOCK_SCREW_SHANK_DIA
    )
    nonnegative("lock screw tip inside the guide", LOCK_SCREW_TIP_INSIDE_MIN)

    # Clip heads sit directly on the flat 0.8 brass sheet (no seat boss); the
    # platen's through tap holds the whole engagement (its full-thread
    # minimum, pd_platen_spec) and the tip stands proud of the platen's back
    # face (#2411), its whole range swept past the bar and the hanger by
    # _assert_lock_station_sweep.
    if (PLATEN_SOCKET_SPEC.kind, PLATEN_SOCKET_SPEC.size, PLATEN_SOCKET_SPEC.end) != (
        "tapped",
        CLIP_SCREW_THREAD,
        "through_all",
    ):
        raise AssertionError(f"clip receiver is not a through {CLIP_SCREW_THREAD} tap")
    nonnegative(
        "clip shank radial clearance", (CLIP_HOLE_DIA - CLIP_SCREW_SHANK_DIA) / 2.0
    )
    valid_engagement(
        f"clip {CLIP_SCREW_THREAD} engagement",
        PLATEN_SOCKET_ENGAGEMENT_MIN,
        CLIP_SCREW_SHANK_DIA,
    )
    clip_stack = CLIP_THICKNESS + PLATE_THICKNESS + CLIP_SCREW_TIP_PROUD
    if abs(clip_stack - CLIP_SCREW_SHANK_LEN) > 1e-9:
        raise AssertionError("clip screw stack does not consume the stock shank")
    nonnegative("clip screw tip proud of the platen back", CLIP_SCREW_TIP_PROUD_MIN)
    if not CLIP_SCREW_TIP_PROUD_MIN <= CLIP_SCREW_TIP_PROUD <= CLIP_SCREW_TIP_PROUD_MAX:
        raise AssertionError("clip screw nominal tip lies outside its swept range")

    # The raised heads remain wholly outside the recording-paper side margins
    # (the sheet sits off centre: _recording_geometry.RECORDING_PAPER_LEFT_INSET_MM).
    left_head_extent = PLATEN_SOCKET_XY[0][0] + CLIP_SCREW_HEAD_DIA / 2.0
    right_head_extent = PLATE_WIDTH - PLATEN_SOCKET_XY[2][0] + CLIP_SCREW_HEAD_DIA / 2.0
    nonnegative(
        "left clip head-to-paper clearance",
        RECORDING_GEOMETRY.RECORDING_PAPER_LEFT_INSET_MM - left_head_extent,
    )
    nonnegative(
        "right clip head-to-paper clearance",
        RECORDING_GEOMETRY.RECORDING_PAPER_RIGHT_INSET_MM - right_head_extent,
    )

    # Hanger joints: transgear_hanger_joints owns the stacks; re-prove them
    # against the placed stations.
    spring_room = PIVOT_SCREW_Z0 - PIVOT_SPRING_Z0
    if abs(spring_room - HANGER.SPRING_ROOM_NOMINAL) > 1e-9:
        raise AssertionError(
            f"pivot spring room {spring_room:.4f} is not "
            f"{HANGER.SPRING_ROOM_NOMINAL:.4f}"
        )
    if abs(spring_room - PIVOT_SPRING.MODEL_HEIGHT) > 1e-9:
        raise AssertionError("the MHA-PD-VN-63 spring is not modelled in its room")
    if HANGER.PIVOT_ENGAGEMENT_WORST_D + 1e-9 < HANGER.ENGAGEMENT_TARGET_D:
        raise AssertionError(
            f"pivot screw engagement {HANGER.PIVOT_ENGAGEMENT_WORST_D:.3f} D"
            f" worst is under {HANGER.ENGAGEMENT_TARGET_D} D"
        )
    # The faced tip stands inside the bar's through tap, below the front face
    # the platen slides on, within the fitted recess window.
    pivot_tip_recess = (
        PIVOT_SCREW_Z0 - PIVOT_SCREW.SHOULDER_LEN - PIVOT_SCREW.FITTED_THREAD_LEN
    ) - BAR_FRONT_Z
    if not PIVOT_SCREW.TIP_RECESS[0] <= pivot_tip_recess <= PIVOT_SCREW.TIP_RECESS[1]:
        raise AssertionError(
            f"pivot screw tip recess {pivot_tip_recess:.3f} leaves the fitted window"
        )
    if HANGER.PLATE_SCREW_ENGAGEMENT_WORST_D + 1e-9 < HANGER.ENGAGEMENT_TARGET_D:
        raise AssertionError(
            f"plate-screw engagement {HANGER.PLATE_SCREW_ENGAGEMENT_WORST_D:.3f} D"
            f" worst is under {HANGER.ENGAGEMENT_TARGET_D} D"
        )
    # R9-44; historical filed-tip comparison MHA-DT-32. Bench-fit the matched
    # pair, remove/pre-cut off mechanism before the guide-lock sweep, then
    # refit/reinspect. The model is CUT TO FIT, not an actual receiving record.
    plate_screw_tip = PLATE_SCREW_Z0 - PLATE_SCREW.LENGTH
    if abs(plate_screw_tip - (ARM_Z0 + HANGER.PLATE_SCREW_TIP_INSIDE_NOMINAL)) > 1e-9:
        raise AssertionError(
            "MHA-PD-VN-56's cut tips are not flush with the arm's front face"
        )
    # The placed dowel stands inside the set window (MHA-PD-00 step 10A); the
    # deepest-set dowel's clearance to the drill point is
    # transgear_hanger_joints.LATCH_PIN_POINT_CLEARANCE_MIN's.
    latch_pin_proud = _latch_pin_placed_proud()
    low, high = HANGER.LATCH_PIN_PROUD_RANGE
    if not low <= latch_pin_proud <= high:
        raise AssertionError(f"latch pin stands {latch_pin_proud:.3f} proud of the arm")
    hook_screw_engagement = HOOK_BRACKET_SCREW.LENGTH - HOOK.SHEET_T
    valid_engagement(
        "latch-hook #4-40 engagement",
        hook_screw_engagement,
        HOOK_BRACKET_SCREW.MAJOR_DIA,
    )
    for x, y, z in HOOK_BRACKET_SCREW_POS:
        nonnegative(
            f"latch-hook screw tip x{x:.1f} inside the bar front",
            z - HOOK_BRACKET_SCREW.LENGTH - BAR_FRONT_Z,
        )

    # Disc screws: through the hub flange and the disc's through taps, cut at
    # assembly (R9-47) to TIP_BELOW_REAR_FACE inside the disc's rear face, so
    # no tip stands into the platen's path behind the disc; the model carries
    # the cut.  The worst-case engagement is the spec's (import-time).
    disc_screw_tip = DISC_SCREW_Z0 + DISC_SCREW.LENGTH
    tip_below_rear = DISC_Z0 + DISC_FACE - disc_screw_tip
    if abs(tip_below_rear - DISC_SCREW.TIP_BELOW_REAR_FACE_MODEL) > 1e-9 or not (
        DISC_SCREW.TIP_BELOW_REAR_FACE[0]
        <= tip_below_rear
        <= DISC_SCREW.TIP_BELOW_REAR_FACE[1]
    ):
        raise AssertionError(
            "DiscScrew tip to the MHA-PD-06 disc rear face: "
            f"{tip_below_rear:.3f} inside, off the cut window"
        )
    valid_engagement(
        "disc #0-80 engagement",
        disc_screw_tip - DISC_Z0,
        DISC_SCREW.SHANK_DIA,
    )

    # Knob stack: the thumbnut on the shaft's 1/4-20 stud, seated on the
    # collar's pilot (R9-70).
    raw_thumbnut = (
        KNOB_SPEC.TIP_STATION - COLLAR.LENGTH - COLLAR.PILOT_LENGTH
    )
    if abs(THUMBNUT_ENGAGEMENT - raw_thumbnut) > 1e-9:
        raise AssertionError("thumbnut engagement is off the collar/pilot stack")
    valid_engagement(
        "thumbnut 1/4-20 engagement", THUMBNUT_ENGAGEMENT, KNOB_SPEC.THREAD_MAJOR
    )
    # The nut's seat stands on full thread, in front of the stud's relief.
    nonnegative(
        "thumbnut seat to the stud's full-thread end",
        KNOB_SHAFT_Z0 - KNOB_SPEC.PLAIN_CORE - THUMBNUT_Z0,
    )
    # 91794A079 (MHA-PD-VN-71) holds the cup on the journal (#2425): head in
    # the cup's rear counterbore, shank through the web's #33 hole, fully
    # threaded into the journal's blind tap: rule 18's 1.5D of full thread,
    # its tip short of the tap's full-thread depth.
    nonnegative("cup screw head recess", CUP.CBORE_DEPTH - CUP_SCREW.HEAD_H)
    nonnegative(
        "cup screw head radial clearance", (CUP.CBORE_DIA - CUP_SCREW.HEAD_DIA) / 2.0
    )
    nonnegative(
        "cup screw shank radial clearance",
        (CUP.CLEAR_HOLE_DIA - CUP_SCREW.MAJOR_DIA) / 2.0,
    )
    screw_floor = KNOB_SPEC.ENGAGEMENT_FLOOR_D * CUP_SCREW.MAJOR_DIA
    if KNOB_CUP_SCREW_ENGAGED + 1e-9 < screw_floor:
        raise AssertionError(
            f"cup screw #2-56 engagement {KNOB_CUP_SCREW_ENGAGED:.4f} mm is under "
            f"{KNOB_SPEC.ENGAGEMENT_FLOOR_D} screw diameters ({screw_floor:.4f} mm)"
        )
    nonnegative(
        "cup screw tip to the tap's full-thread end",
        KNOB_SPEC.REAR_TAP_FULL_THREAD_MIN - KNOB_CUP_SCREW_ENGAGED,
    )


def _section_gap(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> float:
    """Separation of two (y0, y1, z0, z1) sections; negative when they overlap."""
    dy = max(a[0] - b[1], b[0] - a[1])
    dz = max(a[2] - b[3], b[2] - a[3])
    if dy > 0.0 and dz > 0.0:
        return math.hypot(dy, dz)
    return max(dy, dz)


def _hook_arm_x_min(y: float) -> float:
    """The hook arm's least machine x at machine ``y``: the strip's inner
    face down the vertical and round the R80 roll, then the part's -X extent
    below the roll (a bound)."""
    if y >= HOOK.ROLL_START[1]:
        return HOOK.X_B - HOOK.SHEET_T
    if y >= HOOK.ROLL_END[1]:
        inner_r = HOOK.ROLL_R - HOOK.HALF_T
        return HOOK.ROLL_C[0] + math.sqrt(inner_r**2 - (y - HOOK.ROLL_C[1]) ** 2)
    return HOOK.BBOX_X[0]


def _latch_hook_sections() -> list[tuple[str, tuple[float, float, float, float]]]:
    """The latch hook's machine (y, z) sections at the printed worst case:
    the base and ear as one block and the arm as thin slices
    (``HOOK.arm_sections``), with the hook's screw heads.

    The hook stands on the bar's back face (its z datum) and is located in
    y by its two screws: each screw's tap, the hook's printed hole position
    and the head's float, the latched pin holding the hook's pin hole
    (transgear_hanger_joints.hook_screw_drift).  The hook turns as well as
    slides, so its drift along y depends on x alone and is convex in it:
    over a section's x span its ends bound it, and between two
    half-millimetre stations the stations do.
    The base's width grows its far (+y) edge from the datum edge; the ear's
    height and the arm's front edges grow at their printed rows; the formed
    arm lies within FORMED_BAND of the model; and the ear's bend at the
    sheet's angular row leans the ear and arm about the base, moving each
    slice in z by its x off the bend times sin(bend error)."""
    drifts: dict[float, float] = {}

    def drift_y(x0: float) -> float:
        """The largest y drift over x0..X_B."""
        stations = (math.floor(2.0 * x0) / 2.0, math.ceil(2.0 * x0) / 2.0, HOOK.X_B)
        for x in stations:
            if x not in drifts:
                drifts[x] = HANGER.hook_screw_drift((x, HOOK.SCREW_Y), (0.0, 1.0))
        return max(drifts[x] for x in stations)

    width_dev = printed_deviations(
        HOOK.WIDTH, HOOK_SPEC.WIDTH_PLACES, (-HOOK_SPEC.WIDTH_TOL, HOOK_SPEC.WIDTH_TOL),
        unit=HOOK_SPEC.UNIT,
    )
    ear_rear = printed_deviations(
        HOOK.EAR_HEIGHT, HOOK_SPEC.EAR_HEIGHT_PLACES, unit=HOOK_SPEC.UNIT
    )[1]
    arm_forward = HOOK_SPEC.ARM_FRONT_FORWARD
    bend = math.radians(HOOK_SPEC.BEND_TOL_DEG)
    ear_lift = HOOK.EAR_HEIGHT * (1.0 - math.cos(bend))
    sections: list[tuple[str, tuple[float, float, float, float]]] = [
        (
            "latch hook base and ear",
            _grown(
                (
                    HOOK.BASE_Y[0],
                    HOOK.BASE_Y[1] + width_dev[1],
                    BAR_BACK_Z,
                    HOOK.Z_REAR + ear_rear,
                ),
                drift_y(HOOK.BASE_X0),
                0.0,
                ear_lift + HOOK.SHEET_T * math.sin(bend),
            ),
        ),
        (
            "latch hook screw heads",
            _grown(
                (
                    HOOK.SCREW_Y - HOOK_BRACKET_SCREW.HEAD_DIA / 2.0,
                    HOOK.SCREW_Y + HOOK_BRACKET_SCREW.HEAD_DIA / 2.0,
                    BAR_BACK_Z + HOOK.SHEET_T + HOOK.SHEET_T_PLUS,
                    BAR_BACK_Z
                    + HOOK.SHEET_T
                    + HOOK.SHEET_T_PLUS
                    + HOOK_BRACKET_SCREW.HEAD_H,
                ),
                BAR.HOLE_POSITION_BAND,
                0.0,
                0.0,
            ),
        ),
    ]
    for y0, y1, z0, z1 in HOOK.arm_sections():
        x_min = min(_hook_arm_x_min(y0), _hook_arm_x_min(y1))
        lean = (HOOK.X_B - x_min) * math.sin(bend) + ear_lift
        sections.append(
            (
                "latch hook arm",
                _grown(
                    (y0, y1, z0, z1),
                    drift_y(x_min) + HOOK_SPEC.FORMED_BAND,
                    arm_forward + lean,
                    ear_rear + lean,
                ),
            )
        )
    return sections


# Worst-case lock-station sweep (drawing-guidelines.md rule 17): every section
# expands by its printed tolerances toward neighbors and must keep
# LOCK_SWEEP_FLOOR running clearance. Bar back face is the hanger datum and
# front face carries the platen, so thin bar + deep rail + thick lock push pan
# heads rearward while short spacer + thin arm + long bush hub + shoulder seat
# gap push hanger parts forward. Unmodelled (R9-61): top-rail Y float from
# platen #4 holes; bottom rail MHA-PD-27 includes BOTTOM_GUIDE_Y_BAND.
LOCK_SWEEP_FLOOR = 0.10
_BAR_DEPTH_DEV = BAR.BAR_DEPTH_LIMITS
_GUIDE_DEPTH_DEV = printed_deviations(
    GUIDE_DEPTH, GUIDE_DEPTH_PLACES, deviations(GUIDE_DEPTH_BAND), unit=GUIDE_UNIT
)
# The rail's sheet prints its height at .XX.
_GUIDE_HEIGHT_DEV = printed_deviations(GUIDE_HEIGHT, GUIDE_HEIGHT_PLACES, unit=GUIDE_UNIT)
# MHA-PD-27 prints its height at .XXX.
_BOTTOM_GUIDE_HEIGHT_DEV = printed_deviations(
    BOTTOM_GUIDE.GUIDE_HEIGHT, BOTTOM_GUIDE.PLACES, unit=BOTTOM_GUIDE.UNIT
)
_RAIL_HEIGHT_DEVS = (_BOTTOM_GUIDE_HEIGHT_DEV, _GUIDE_HEIGHT_DEV)
_RAIL_Y_SHIFTS = (BOTTOM_GUIDE_Y_BAND, 0.0)  # either way, per rail
_LOCK_THICK_DEV = (LOCK_THICK_DEVIATIONS[1], LOCK_THICK_DEVIATIONS[0])  # the supplier band
_LOCK_HEIGHT_DEV = printed_deviations(LOCK_HEIGHT, LOCK_PRECISION["Height"], unit=LOCK_UNIT)
_SPACER_LENGTH_DEV = (-SPACER.LENGTH_BAND, SPACER.LENGTH_BAND)
_PLATE_OUTLINE_BAND = ARM_PLATE.OUTLINE_BAND
_BUSH_HUB_DIA_DEV = printed_deviations(
    BUSH.HUB_DIA, BUSH.HUB_DIA_PLACES, unit=BUSH.UNIT
)


def _grown(
    section: tuple[float, float, float, float], dy: float, dz0: float, dz1: float
) -> tuple[float, float, float, float]:
    """A (y0, y1, z0, z1) section grown by dy each side in y, dz0 forward and
    dz1 rearward in z."""
    y0, y1, z0, z1 = section
    return (y0 - dy, y1 + dy, z0 - dz0, z1 + dz1)


def _assert_lock_station_sweep() -> None:
    """Conservatively sweep each guide-lock section and clip-screw tip
    unbounded in x; this is stricter than the separately enforced finite
    engaged-feed domain. Its (y, z) section must clear every fixed part
    behind the bar at every platen position, the plates the bar's back face
    and the tips its top edge, by LOCK_SWEEP_FLOOR at the printed worst case
    (contract lock sweep; R9-31 fits the low guide-lock screw heads so they
    pass the hanger arm)."""
    # How far the lock stack's faces can stand from the model: forward (the
    # thickest bar, the shallowest rail, the thinnest strip) and rearward.
    front_forward = _BAR_DEPTH_DEV[1] - _GUIDE_DEPTH_DEV[0]
    back_forward = front_forward - _LOCK_THICK_DEV[0]
    front_rear = -_BAR_DEPTH_DEV[0] + _GUIDE_DEPTH_DEV[1]
    back_rear = front_rear + _LOCK_THICK_DEV[1]
    lock_back = LOCK_Z0 + LOCK_THICK
    head_r = LOCK_SCREW_HEAD_DIA / 2.0  # the catalogue head, Ø and height
    # R9-49: each lock is pushed away from the bar onto its screws before they
    # are tightened (the "guide-locks-set" step). Set so, and skewed by holes
    # bearing at opposite ends of the set window, its guide-side edge stands
    # up to LOCK_SET_EDGE_REACH[1] beyond the model and its far edge up to
    # LOCK_SET_EDGE_REACH[0] toward the bar, plus the height band's growth.
    plate_outward = LOCK_SET_EDGE_REACH[1]
    plate_inward = max(_LOCK_HEIGHT_DEV[1], 0.0) + LOCK_SET_EDGE_REACH[0]
    moving = []
    for index, (gy, (y0, y1)) in enumerate(zip(GUIDE_Y, LOCK_PLATE_Y, strict=True)):
        yc = LOCK_TAP_ROW_Y[index]
        rail_dy = _RAIL_Y_SHIFTS[index]
        # The bottom rail's lock is pushed down, away from the bar; the top
        # rail's laps its top and is pushed up.
        grow_down, grow_up = (
            (plate_outward, plate_inward)
            if index == 0
            else (plate_inward, plate_outward)
        )
        moving += [
            (
                f"lock plates y{y0:.1f}",
                _grown(
                    (y0 - grow_down, y1 + grow_up, LOCK_Z0, lock_back),
                    rail_dy,
                    front_forward,
                    back_rear,
                ),
            ),
            (
                f"lock-screw heads y{yc:.1f}",
                _grown(
                    (
                        yc - head_r,
                        yc + head_r,
                        lock_back,
                        lock_back + LOCK_SCREW_HEAD_H,
                    ),
                    rail_dy,
                    back_forward,
                    back_rear,
                ),
            ),
            (
                f"guide rail rear lip y{gy:.1f}",
                _grown(
                    (gy, gy + GUIDE_HEIGHTS[index], BAR_BACK_Z, LOCK_Z0),
                    max(_RAIL_HEIGHT_DEVS[index][1], 0.0) + rail_dy,
                    0.0,
                    front_rear,
                ),
            ),
        ]
    # The clip-screw tips stand proud of the platen back (#2411), from the
    # back face to CLIP_SCREW_TIP_PROUD; the thinnest bar carries the back
    # rearward. Each tip takes the #2-56 major (on the radius) and its tap's
    # printed station sideways, and rearward the longest screw through the
    # thinnest sheet and plate (CLIP_SCREW_TIP_PROUD_MAX).
    tip_r = CLIP_SCREW_SHANK_DIA / 2.0
    tip_dy = max(
        abs(deviation)
        for _, y in PLATEN_SOCKET_XY
        for deviation in printed_deviations(
            y, PLATEN_PRECISION["Socket2Y"], unit=PLATEN_UNIT
        )
    )
    clip_tips = [
        (
            f"clip-screw tip y{y:.1f}",
            _grown(
                (y - tip_r, y + tip_r, BAR_FRONT_Z, BAR_FRONT_Z + CLIP_SCREW_TIP_PROUD),
                tip_dy,
                0.0,
                -_BAR_DEPTH_DEV[0] + CLIP_SCREW_TIP_PROUD_MAX - CLIP_SCREW_TIP_PROUD,
            ),
        )
        for y in sorted({y for _, y in CLIP_SCREW_XY})
    ]
    moving += clip_tips
    tip_y = _on_arm(ARM.TIP_STATION)[1]
    plate_corner_y = max(
        _on_arm(ARM_PLATE.BORE_STATION + u, ARM_PLATE.BORE_OFFSET + v)[1]
        for u, v in (ARM_PLATE.TOP_LEFT, ARM_PLATE.TOP_RIGHT)
    )
    py = PIVOT_XY[1]
    ky = KNOB_SHAFT_XY[1]
    # R9-61: the hanger hangs on the pivot screw, whose #8-32 tap the bar
    # prints at its ±HOLE_POSITION_BAND, so every hung section stands off its
    # model by that band in y. The spacer is bonded on the shoulder, so its
    # bore may cure off the screw axis by half the bond's greatest gap
    # (SPACER.SEAT_OFFSET_MAX); its largest O.D. stands off the bore by the
    # offset its printed runout to A allows (SPACER.BORE_ECCENTRICITY).
    pivot_tap = BAR.HOLE_POSITION_BAND
    spacer_r = (
        (SPACER.OD + SPACER.OD_BAND) / 2.0
        + SPACER.BORE_ECCENTRICITY
        + SPACER.SEAT_OFFSET_MAX
    )
    # The arm's front face on the shortest spacer; the flat plate's face A on
    # the thinnest arm stock. The bush's hub face stands its longest hub, and
    # the shoulder's largest seat gap, forward of face A.
    arm_forward = -_SPACER_LENGTH_DEV[0]
    plate_forward = arm_forward + ARM.THICKNESS_BAND
    bush_hub_forward = plate_forward + BUSH.HUB_LENGTH_BAND + BUSH.SHOULDER_SEAT_GAP_MAX
    bush_hub_r = (BUSH.HUB_DIA + _BUSH_HUB_DIA_DEV[1]) / 2.0
    bush_stub_r = (BUSH.PRESS_DIA + max(BUSH.PRESS_DIA_BAND)) / 2.0
    fixed: list[tuple[str, tuple[float, float, float, float]]] = [
        (
            "arm",
            _grown(
                (tip_y - ARM.TIP_END_R, py + ARM.PIVOT_END_R, ARM_Z0, PLATE_Z0),
                ARM.OUTLINE_BAND + ARM.TIP_STATION_BAND + pivot_tap,
                arm_forward,
                0.0,
            ),
        ),
        (
            "arm plate",
            _grown(
                (
                    ky - ARM_PLATE.END_R,
                    plate_corner_y,
                    PLATE_Z0,
                    PLATE_Z0 + ARM_PLATE.REAR_FACE_Z,
                ),
                _PLATE_OUTLINE_BAND + pivot_tap,
                plate_forward,
                0.0,
            ),
        ),
        (
            "knob bush hub",
            _grown(
                (ky - bush_hub_r, ky + bush_hub_r, KNOB_BUSH_Z0, PLATE_Z0),
                pivot_tap,
                bush_hub_forward,
                0.0,
            ),
        ),
        (
            "knob bush stub",
            _grown(
                (ky - bush_stub_r, ky + bush_stub_r, PLATE_Z0, KNOB_BUSH_REAR_Z),
                pivot_tap,
                plate_forward,
                0.0,
            ),
        ),
        *(
            (
                "arm plate-screw tip (worst proud)",
                _grown(
                    (
                        y - PLATE_SCREW.THREAD_MAJOR / 2.0,
                        y + PLATE_SCREW.THREAD_MAJOR / 2.0,
                        ARM_Z0 - HANGER.PLATE_SCREW_TIP_PROUD_MAX,
                        PLATE_SCREW_Z0,
                    ),
                    ARM.REDUCER_POSITION_RADIUS + pivot_tap,
                    arm_forward,
                    0.0,
                ),
            )
            for _, y in PLATE_SCREW_XY
        ),
        (
            "pivot spacer",
            _grown(
                (py - spacer_r, py + spacer_r, SPACER_Z0, ARM_Z0), pivot_tap, 0.0, 0.0
            ),
        ),
        (
            "pivot screw shoulder",
            _grown(
                (
                    py - PIVOT_SCREW.SHOULDER_DIA / 2.0,
                    py + PIVOT_SCREW.SHOULDER_DIA / 2.0,
                    SPACER_Z0,
                    PIVOT_SCREW_Z0,
                ),
                pivot_tap,
                0.0,
                0.0,
            ),
        ),
        (
            "pivot screw head",
            _grown(
                (
                    py - PIVOT_SCREW.HEAD_DIA / 2.0,
                    py + PIVOT_SCREW.HEAD_DIA / 2.0,
                    PIVOT_SCREW_Z0,
                    PIVOT_SCREW_Z0 + PIVOT_SCREW.HEAD_H,
                ),
                pivot_tap,
                0.0,
                0.0,
            ),
        ),
        # The one-piece hook: refitted after drilling with its match-drilled
        # hole on the pin, it may sit anywhere its two screws' float allows
        # (tap, printed hole position, head float), turning about the pin as
        # well as sliding, so its y drift grows with its x off the screws (up
        # to ~0.54 at the base, ~0.70 at the tab); the base's +y edge also
        # takes the printed width band (HOOK_SPEC.WIDTH_TOL).
        *_latch_hook_sections(),
    ]
    minima: dict[str, float] = {}
    for fixed_label, fixed_section in fixed:
        for moving_label, moving_section in moving:
            gap = _section_gap(moving_section, fixed_section)
            if gap < LOCK_SWEEP_FLOOR:
                raise AssertionError(
                    f"the platen's {moving_label} would sweep into the"
                    f" {fixed_label} as it feeds (worst-case gap {gap:.3f}"
                    f" < {LOCK_SWEEP_FLOOR})"
                )
            minima[fixed_label] = min(minima.get(fixed_label, math.inf), gap)
            if moving_label.startswith("clip-screw tip"):
                minima["clip-screw tips"] = min(
                    minima.get("clip-screw tips", math.inf), gap
                )
    # The plates bridge behind the bar: the thickest bar and the shallowest
    # rail bring their front faces closest to its back face.
    bar_gap = LOCK_Z0 - front_forward - BAR_BACK_Z
    if bar_gap < LOCK_SWEEP_FLOOR:
        raise AssertionError(
            f"the platen's lock plates would rub the bar's back face as it feeds"
            f" (worst-case gap {bar_gap:.3f} < {LOCK_SWEEP_FLOOR})"
        )
    minima["bar back face"] = bar_gap
    # Pushed away from the bar (R9-49), a lock plate's guide-side edge moves
    # over the platen's own back. Behind the platen back only the rails and
    # the rack stand; paper and clips are on its front face.
    rack = (RACK_TIP_Y, RACK_Y0, RACK_TEETH_FRONT_Z, RACK_BACK_Z)
    rack_gap = min(
        _section_gap(section, rack)
        for label, section in moving
        if label.startswith("lock plates")
    )
    if rack_gap < LOCK_SWEEP_FLOOR:
        raise AssertionError(
            "a set guide-lock plate would foul the platen rack"
            f" (worst-case gap {rack_gap:.3f} < {LOCK_SWEEP_FLOOR})"
        )
    minima["platen rack"] = rack_gap
    # The tips stand inside the bar's depth, so they must pass above its top
    # edge; a top rail printed short drops the hung platen toward it.
    bar = _grown(
        (BAR_TOP_Y - BAR_HEIGHT, BAR_TOP_Y, BAR_FRONT_Z, BAR_BACK_Z),
        -min(_GUIDE_HEIGHT_DEV[0], 0.0),
        0.0,
        0.0,
    )
    tip_bar_gap = min(_section_gap(section, bar) for _, section in clip_tips)
    if tip_bar_gap < LOCK_SWEEP_FLOOR:
        raise AssertionError(
            "the platen's clip-screw tips would sweep into the bar"
            f" (worst-case gap {tip_bar_gap:.3f} < {LOCK_SWEEP_FLOOR})"
        )
    minima["clip-screw tips on the bar"] = tip_bar_gap
    log(
        "guide-lock station sweep clears the hanger at the printed worst case: "
        + ", ".join(f"{label} {gap:.3f}" for label, gap in minima.items())
    )


# The least bar overlap a set lock plate keeps at the printed worst case.
LOCK_RETENTION_FLOOR = 0.5


def _assert_lock_retention() -> None:
    """Verify worst-case bottom-rail running clearance under the bar and minimum
    bar overlap for both top and bottom lock plates (one plate size for both
    rails, user ruling 2026-10-11).

    Accounts for bar height band, rail height bands, MHA-PD-27 Y band
    (rack height + crest set), min lock height, and guide-side set reach
    (pd_vn_guide_lock_screw_spec.LOCK_SET_EDGE_REACH). Bottom plates retain the
    hanging platen; top plates retain it when lifted against the bar."""
    bar_bottom = BAR_TOP_Y - BAR_HEIGHT
    rail_top = GUIDE_Y[0] + GUIDE_HEIGHTS[0]
    height_dev = _RAIL_HEIGHT_DEVS[0]
    clearance_min = (
        bar_bottom
        - BAR.BAR_HEIGHT_BAND
        - rail_top
        - max(height_dev[1], 0.0)
        - BOTTOM_GUIDE_Y_BAND
    )
    if clearance_min < LOCK_SWEEP_FLOOR:
        raise AssertionError(
            f"the platen's bottom rail would rub the support bar's bottom edge"
            f" (worst-case gap {clearance_min:.3f} < {LOCK_SWEEP_FLOOR})"
        )
    lift_max = (
        bar_bottom
        + BAR.BAR_HEIGHT_BAND
        - rail_top
        - min(height_dev[0], 0.0)
        + BOTTOM_GUIDE_Y_BAND
    )
    retreat = LOCK_SET_EDGE_REACH[1] - min(_LOCK_HEIGHT_DEV[0], 0.0)
    overlaps = {
        "bottom plates (hanging)": LOCK_PLATE_Y[0][1]
        - retreat
        - BOTTOM_GUIDE_Y_BAND
        - (bar_bottom + BAR.BAR_HEIGHT_BAND),
        "top plates (lifted)": BAR_TOP_Y - LOCK_PLATE_Y[1][0] - retreat - lift_max,
    }
    for label, overlap in overlaps.items():
        if overlap < LOCK_RETENTION_FLOOR:
            raise AssertionError(
                f"the set guide-lock {label} would overlap the support bar only"
                f" {overlap:.3f} at the printed worst case (< {LOCK_RETENTION_FLOOR})"
            )
    log(
        "guide-lock retention at the printed worst case: bottom rail under the bar "
        f"{clearance_min:.3f} (lift {lift_max:.3f}), "
        + ", ".join(f"{label} overlap {gap:.3f}" for label, gap in overlaps.items())
    )


def _assert_rack_mesh() -> RackOperatingDomain:
    """Rack law, closed-form mesh gates, cut ends and the paper sweep."""
    ext = RACK_PITCH_Y - (STUD_XY[1] + FEED_PD / 2.0)
    if abs(ext - RACK_MESH_EXT) > 1e-9:
        raise RuntimeError(f"rack mesh extension {ext:.3f} != {RACK_MESH_EXT}")
    # A rack gap centre must sit over the stud (matching the pinion's +90-deg
    # tooth): Rx180 teeth-down gaps sit at RACK_X0 + FIRST_GAP_X + k*PITCH.
    phase = math.remainder(STUD_XY[0] - RACK_X0 - RACK_FIRST_GAP_X, RACK_PITCH)
    if abs(phase) > 1e-9:
        raise RuntimeError(f"rack gap phase {phase:.4f} != 0 over the stud")
    if FEED_TEETH % 4:
        raise RuntimeError("feed-pinion top-tooth alignment needs teeth % 4 == 0")
    # The sleeve's teeth (Ry180: FEED_Z0 forward FEED_FACE) into the rack band
    # (the rack's thickness on the platen back).
    z_overlap = min(FEED_Z0, RACK_TEETH_BACK_Z) - max(
        FEED_Z0 - FEED_FACE, RACK_TEETH_FRONT_Z
    )
    if z_overlap < 2.5:
        raise RuntimeError(
            f"feed pinion reaches only {z_overlap:.2f} into the rack band"
        )
    # Closed-form gates at the datum band over every printed corner: contact
    # ratio, backlash, root and tip clearance, the interference point; then
    # the engaged-feed window on the finite rack against the paper sweep.
    import paper_drive_rack_setup as rack_setup

    if abs(RACK_ADDENDUM - FEED.MODULE_MM) > 1e-9:
        raise RuntimeError("the purchased rack must retain its 1/P addendum")
    rack_setup.require_feed_rack_datum_axis_distance(RACK_PITCH_Y - STUD_XY[1])
    mesh = rack_setup.require_feed_rack_mesh()
    domain = rack_setup.feed_rack_operating_domain()
    log(
        f"rack mesh: pitch line y {RACK_PITCH_Y:.2f}, extension {ext:.2f}; "
        f"{mesh.summary}; {domain.operating_window_text}"
    )
    return domain


def _assert_native_rack_operating_pose(
    adapter, domain: RackOperatingDomain, rack: str, running_pin: str,
) -> None:
    """Guard observed native datums with the whole loaded running-axis family.

    The rack's local origin is on its actual -X cut face. The stud is read
    at the feed mid-plane, rather than substituting the sleeve profile axis
    or the nominal FIRST_GAP_X phase. This is native model/accepted-grade
    evidence, not a replacement for the drawn operator's end-limit duty.
    """
    import paper_drive_rack_setup as rack_setup

    rack_left = world_point(adapter, rack, [0.0, 0.0, 0.0])
    rack_x = world_point(adapter, rack, [1.0, 0.0, 0.0])
    if math.dist(
        [rack_x[i] - rack_left[i] for i in range(3)], [1.0, 0.0, 0.0]
    ) > 1e-8:
        raise RuntimeError("rack's physical -X cut-end datum is not along machine +X")
    feed_mid_z = FEED_Z0 - FEED_FACE / 2.0
    axis = world_point(adapter, running_pin, [0.0, 0.0, PIN_Z0 - feed_mid_z])
    pitch_line = world_point(
        adapter, rack,
        [0.0, RACK_HEIGHT - RACK_ADDENDUM, RACK_BACK_Z - feed_mid_z],
    )
    rack_setup.require_feed_rack_datum_axis_distance(pitch_line[1] - axis[1])
    displacement = PAPER_GEOMETRY.feed_running_axis_x_displacement_band_mm()
    domain.require_machine_travel_mm(
        rack_left_end_x_band_mm=(rack_left[0], rack_left[0]),
        running_axis_x_band_mm=tuple(axis[0] + value for value in displacement),
    )


def _assert_gear_mesh() -> None:
    """Third-gear/disc mesh: same DP, the disc's centre distance, phased
    tooth-on-gap."""
    if (
        THIRD_DP != DISC_DP
        or KNOB_SPEC.PRESSURE_ANGLE_DEG != DISC_SPEC.PRESSURE_ANGLE_DEG
    ):
        raise RuntimeError("the reducer pinion and disc do not share pitch and PA")
    import paper_drive_mesh_check as mesh_check

    centre_distance = DISC_SPEC.CENTRE_DISTANCE
    c2c_nominal = DISC_SPEC.STANDARD_CENTRE_DISTANCE
    ext = centre_distance - c2c_nominal
    # CR at the minimum tips, positive backlash at the tight runout extreme,
    # AGMA root clearance and the interference points, at both ends of the
    # set band (the nominal end is the model's centre) and at the lowest
    # centre the trial mesh may move the plate to (owner ruling 2026-11-24,
    # audit part 2 question C1).
    reducer, reducer_top = (check.require() for check in mesh_check.reducer_band_meshes())
    reducer_trial_low = mesh_check.reducer_trial_low_mesh().require()
    if DISC_SPEC.CENTRE_DISTANCE_WINDOW[0] != centre_distance:
        raise RuntimeError("the model's reducer centre is not the set band's nominal end")
    # The disc's teeth repeat every 360/DISC_TEETH deg, so a tooth must point
    # along the S -> K line at the mesh angle for the knob pinion's phased gap.
    disc_gamma = 360.0 / DISC_TEETH
    if abs(math.remainder(MESH_ANGLE_DEG, disc_gamma)) > 1e-9:
        raise RuntimeError(
            f"mesh angle {MESH_ANGLE_DEG} is not a multiple of the disc pitch"
            f" {disc_gamma}"
        )
    gap_az = THIRD_PHASE_DEG + KNOB_SPEC.GAP_AZIMUTH_DEG - _MESH_AZ
    if abs(math.remainder(gap_az, THIRD_GAMMA)) > 1e-9:
        raise RuntimeError(f"the knob {THIRD_TEETH}T's phased gap does not face the disc")
    # Shifted full-depth pinion relief is below the base circle. Check both
    # true root arcs; the spec also rejects contact beyond a base circle.
    tip_reach = centre_distance - DISC_SPEC.OUTSIDE_DIA / 2.0
    root_margin = tip_reach - KNOB_SPEC.ROOT_DIA / 2.0
    reciprocal_margin = (
        centre_distance - KNOB_SPEC.OUTSIDE_DIA / 2.0 - DISC_SPEC.ROOT_DIA / 2.0
    )
    if min(root_margin, reciprocal_margin) <= 0.05:
        raise RuntimeError("the shifted reducer tips reach a mating root floor")
    z_overlap = min(KNOB_SHAFT_Z0 + THIRD_FACE, DISC_Z0 + DISC_FACE) - max(
        KNOB_SHAFT_Z0, DISC_Z0
    )
    if z_overlap < 2.5:
        raise RuntimeError(f"third gear/disc z overlap {z_overlap:.2f} < 2.5")
    log(
        f"gear mesh {THIRD_TEETH}:{DISC_TEETH} {DISC_DP:g}DP PA{DISC_SPEC.PRESSURE_ANGLE_DEG:g}:"
        f" c2c {centre_distance} (ext {ext:.3f}); {reducer.summary}; {reducer_top.summary};"
        f" {reducer_trial_low.summary};"
        f" {THIRD_TEETH}T phased {THIRD_PHASE_DEG:+.1f} deg,"
        f" tip/floor margin {min(root_margin, reciprocal_margin):.3f}"
    )


def _assert_knob_shaft_clearance() -> None:
    """The knob cluster must ride the disc's exact centre distance with its
    air gaps and floats."""
    # R9-68: the collar's rearmost stop is the knob pinion's front face F; with
    # the cluster and disc forward the disc's front face stands m_fwd behind
    # it.  Its air is the collar stack's (pd_cluster_air), at its governing
    # method, from the model's m_fwd: the model's disc sits the model's
    # set end float rearward of it.
    collar_disc_air_min = CLUSTER_AIR.COLLAR_AIR_MIN
    model_m_fwd = DISC_Z0 - CLUSTER.END_FLOAT_MODEL - KNOB_SHAFT_Z0
    air = float(CLUSTER_AIRS["collar_air"]) + model_m_fwd - CLUSTER.M_FWD_NOMINAL
    if air < collar_disc_air_min - 1e-9:
        raise AssertionError(
            f"knob drive collar to disc air {air:.3f} < {collar_disc_air_min}"
            " with the cluster forward -- the collar must stand clear of the disc"
        )
    if abs(model_m_fwd - CLUSTER.M_FWD_NOMINAL) > 1e-9:
        raise AssertionError(
            f"the model's m_fwd {model_m_fwd:.4f} is not the collar stack's "
            f"{CLUSTER.M_FWD_NOMINAL:.4f}"
        )
    reach = math.dist(KNOB_SHAFT_XY, STUD_XY)
    if abs(reach - DISC_SPEC.CENTRE_DISTANCE) > 1e-6:
        raise RuntimeError(
            f"knob shaft sits {reach:.4f} from the stud, the mesh centre"
            f" distance is {DISC_SPEC.CENTRE_DISTANCE}"
        )
    # The knob bush's hub (from the hub face to face A) shares the rack's z
    # band: it must stay under the rack crests at every platen position.
    hub_top = KNOB_SHAFT_XY[1] + BUSH.HUB_DIA / 2.0
    if hub_top >= RACK_TIP_Y - 0.5:
        raise RuntimeError(
            f"knob bush hub top {hub_top:.2f} too close to the rack crests"
            f" {RACK_TIP_Y:.3f}"
        )
    # The mounted knob wheel shares the disc hub's z band: radial gap to the hub.
    knob_wheel_hub_gap = reach - (
        REMOVABLE_TIP_R[REMOVABLE.KNOB_CONFIG] + DISC_HUB.STEP_DIA / 2.0
    )
    if knob_wheel_hub_gap < 0.5:
        raise RuntimeError(
            f"mounted knob {REMOVABLE.KNOB_CONFIG} to disc-hub gap"
            f" {knob_wheel_hub_gap:.2f} < 0.5"
        )
    # The MHA-PD-29 nut and the MHA-PD-30 washer at their largest Ø against
    # the knob stack's largest neighbours, whatever their z: the knob wheel's
    # tips, thumbnut and the drive collar.
    front_r = (
        max(
            NUT.OD + printed_band_mm(NUT.OD_PLACES, unit=NUT.UNIT),
            WASHER.OD_MAX,
        )
        / 2.0
    )
    front_air = (
        reach
        - front_r
        - max(
            REMOVABLE_TIP_R[REMOVABLE.KNOB_CONFIG],
            THUMBNUT_HEAD_DIA / 2.0,
            KNOB_COLLAR_R_WORST,
        )
    )
    if front_air < 1.0:
        raise RuntimeError(f"front nut/washer to knob stack air {front_air:.2f} < 1.0")
    # Knob wheel overlaps the disc rim in XY; require axial Z separation.
    z_gap = DISC_Z0 - seat_geometry.SEAT_FACE_Z  # 4.108
    if z_gap < 2.0:
        raise RuntimeError(f"knob wheel/disc z gap {z_gap:.2f} < 2.0")
    # End float: the knob cup's front face behind the bush's rear face.
    if abs(KNOB_END_FLOAT - KNOB_SPEC.END_FLOAT) > 1e-9:
        raise RuntimeError(
            f"knob end float {KNOB_END_FLOAT:.4f} is not {KNOB_SPEC.END_FLOAT}"
        )
    # The journal's end stands behind the bush's rear face by its stand-out
    # and inside the cup's pilot, short of (or on) the web the screw clamps.
    standout = KNOB_SHAFT_REAR_Z - KNOB_BUSH_REAR_Z
    if abs(standout - KNOB_SPEC.JOURNAL_STANDOUT) > 1e-9:
        raise RuntimeError(
            f"knob journal stand-out {standout:.4f} is not {KNOB_SPEC.JOURNAL_STANDOUT}"
        )
    if not KNOB_CUP_Z0 < KNOB_SHAFT_REAR_Z <= KNOB_CUP_Z0 + CUP.PILOT_DEPTH + 1e-9:
        raise RuntimeError("the knob journal's end is not inside the cup's pilot")
    # The nut's set gap: the washer's front face behind the nut's rear face
    # (the disc's end float less the hub's recess).
    cluster_float = (WASHER_Z0 - WASHER.THICKNESS) - NUT_Z0
    if abs(cluster_float - CLUSTER.FLOAT_MODEL) > 1e-9:
        raise RuntimeError(
            f"nut gap {cluster_float:.4f} is not {CLUSTER.FLOAT_MODEL}"
        )
    log(
        f"knob shaft at ({KNOB_SHAFT_XY[0]:.3f}, {KNOB_SHAFT_XY[1]:.3f}); bush"
        f" hub {RACK_TIP_Y - hub_top:.2f} under the rack crests; gaps:"
        f" knob wheel/hub {knob_wheel_hub_gap:.1f},"
        f" front nut/knob stack {front_air:.1f},"
        f" knob wheel/disc z {z_gap:.1f}, collar/disc air"
        f" {air:.3f} ({CLUSTER_AIRS['method']}); floats: knob {KNOB_END_FLOAT:.2f},"
        f" cluster {cluster_float:.2f}; journal stand-out {standout:.3f}, cup"
        f" screw {KNOB_CUP_SCREW_ENGAGED:.3f} in its tap"
    )


def _assert_nut_set_screw_access() -> None:
    """The second MHA-PD-VN-73 is set and backed out from above: a corridor
    the screw's major wide runs from its socket along machine +Y. Its socket
    stays under the nut's O.D.; the corridor stands forward of every part
    wider than the nut behind it (the hub's Ø.54 step, the disc screws'
    heads, frontmost of the hub flange and disc) and of the platen group's
    frontmost face, clear in
    plan of the knob stack's largest radius at K, and clear of every chain
    station above the socket that shares its z band."""
    if NUT_SET_SCREW_SOCKET_Y > STUD_XY[1] + NUT.OD / 2.0 - 1e-9:
        raise AssertionError("the nut's set screw stands proud of the nut's O.D.")
    half_w = SET_SCREW.MAJOR_DIA / 2.0
    key_front = NUT_SET_SCREW_Z - half_w
    key_back = NUT_SET_SCREW_Z + half_w
    behind = min(
        HUB_FRONT_Z,
        DISC_SCREW_Z0 - DISC_SCREW.HEAD_H,
        PLATE_FRONT_Z - CLIP_THICKNESS - CLIP_SCREW_HEAD_H,
    )
    if key_back >= behind:
        raise AssertionError(
            f"the nut set screw's key at z {key_back:.2f} reaches the parts behind"
            f" it at z {behind:.2f}"
        )
    knob_r = max(
        REMOVABLE_TIP_R[REMOVABLE.KNOB_CONFIG],
        THUMBNUT_HEAD_DIA / 2.0,
        KNOB_COLLAR_R_WORST,
    )
    knob_air = abs(KNOB_SHAFT_XY[0] - STUD_XY[0]) - knob_r - half_w
    if knob_air <= 0.0:
        raise AssertionError(f"the knob stack covers the nut set screw: {knob_air:.2f}")
    chain_air = math.inf
    z_back = seat_geometry.SEAT_FACE_Z + CHAIN_REACH_REAR_WORST
    if key_front < z_back and key_back > CHAIN_FRONT_Z_WORST:
        half_h = max(CHAIN_PLATE_HALF_H, REMOVABLE.ANSI_PLATE_HEIGHT / 2.0)
        chain_air = min(
            (
                abs(x - STUD_XY[0]) - half_h - half_w
                for x, y, _ in map(_chain_station_point, range(LINK_COUNT))
                if y + half_h > NUT_SET_SCREW_SOCKET_Y
            ),
            default=math.inf,
        )
        if chain_air <= 0.0:
            raise AssertionError(f"the chain crosses the nut set screw: {chain_air:.2f}")
    log(
        f"nut set screw from +Y: socket {NUT_SET_SCREW_SOCKET_Y - STUD_XY[1]:.2f} off"
        f" the axis, {behind - key_back:.2f} forward of the parts behind it,"
        f" knob stack {knob_air:.1f} and chain {chain_air:.1f} clear in plan"
    )


def _assert_chain_layout() -> None:
    """Verify _chain.py's pre-mirror (+X) knob and crank anchors match the
    reflection of our machine (-X) anchors so mirror_x=True lands on both wheels."""
    knob_pre = (-KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1])
    knob_err = max(abs(a - b) for a, b in zip(CHAIN_KNOB_CENTRE, knob_pre))
    if knob_err > 1e-3:
        raise RuntimeError(
            f"_chain KNOB_CENTRE {CHAIN_KNOB_CENTRE} != -KNOB_SHAFT_XY"
            f" ({knob_pre[0]:.4f}, {knob_pre[1]:.4f})"
        )
    from paper_drive_chain_fit import source_nominal_chain_centres_mm
    _knob, crank = source_nominal_chain_centres_mm()
    if CHAIN_CRANK_CENTRE != (-crank[0], crank[1]):
        raise RuntimeError(
            f"_chain CRANK_CENTRE {CHAIN_CRANK_CENTRE} != canonical crank axis "
            f"at wheel Z {CHAIN_MID_Z}: {crank}"
        )
    if (KNOB_TIP_R, CRANK_TIP_R) != (
        REMOVABLE_TIP_R[REMOVABLE.KNOB_CONFIG],
        REMOVABLE_TIP_R[REMOVABLE.CRANK_CONFIG],
    ):
        raise RuntimeError("_chain mounted tip radii diverged from REMOVABLE_TIP_R")
    if LINK_COUNT != REMOVABLE.CHAIN_LINK_COUNT:
        raise RuntimeError("native chain visual diverged from the selected physical count")
    log(
        f"roller chain VISUAL guide: loop {CENTRELINE_LEN:.2f}, {LINK_COUNT} links at"
        f" {LINK_PITCH:.4f}, pitch-circle guide ({KNOB_PITCH_R}/{CRANK_PITCH_R}),"
        f" plane z {CHAIN_MID_Z}"
    )


def _slack_run_points(step: float = 0.1) -> list[tuple[float, float]]:
    """Machine xy of the chain centreline's slack run (knob wrap's end ->
    crank wrap's start), sampled every ``step`` mm."""
    s0 = CHAIN_WRAP_R_A * CHAIN_SPAN_A
    length = CHAIN_SLACK_R * CHAIN_SPAN_SLACK
    count = math.ceil(length / step)
    return [
        loop_point_tangent(
            s0 + length * i / count,
            dx=CHAIN_KNOB_CENTRE[0],
            dy=CHAIN_KNOB_CENTRE[1],
            mirror_x=True,
        )[:2]
        for i in range(count + 1)
    ]


def _assert_chain_slack_clearance() -> None:
    """Check visual chain guide clearance against chain-plane obstacles (R9-30).

    Exact-pitch physical closure is checked separately by paper_drive_chain_fit.
    """
    z_front = CHAIN_FRONT_Z_WORST
    z_back = seat_geometry.SEAT_FACE_Z + CHAIN_REACH_REAR_WORST
    half_h = max(CHAIN_PLATE_HALF_H, REMOVABLE.ANSI_PLATE_HEIGHT / 2.0)
    run = _slack_run_points()
    report = []
    for label, axis, radius, front, back in CHAIN_PLANE_ENVELOPES:
        axial = max(front - z_back, z_front - back)
        in_plane = (
            -math.inf
            if axis is None
            else min(math.dist(point, axis) for point in run) - radius - half_h
        )
        if max(axial, in_plane) <= 0.0:
            raise AssertionError(
                f"the chain's slack run reaches the {label}: {in_plane:.2f} in"
                f" plane, {axial:.2f} axially"
            )
        report.append(
            f"{label} {in_plane:.2f}" if axial <= 0.0 else f"{label} z {axial:.2f}"
        )
    log(
        f"native chain VISUAL slack guide ({LINK_COUNT} links) clears chain-plane parts: "
        + ", ".join(report)
    )


CHAIN_LINK_STEM = "sh-vn-chain-link"
CONNECTING_LINK_STEM = "pd-vn-chain-connecting-link"
CHAIN_COMPONENT_REFERENCES = {
    f"@{configuration}:{ordinal}": (CHAIN_LINK_STEM, configuration)
    for configuration, count in (
        (INNER_LINK_CONFIGURATION, LINK_COUNT // 2),
        (OUTER_LINK_CONFIGURATION, LINK_COUNT // 2 - 1),
    )
    for ordinal in range(1, count + 1)
}


def _chain_station_point(station: int) -> tuple[float, float, float]:
    x, y, _ = loop_point_tangent(
        station * LINK_PITCH,
        dx=CHAIN_KNOB_CENTRE[0],
        dy=CHAIN_KNOB_CENTRE[1],
        mirror_x=True,
    )
    return x, y, CHAIN_MID_Z


def _chain_station_names(model) -> dict[int, str]:
    """Each native member's Name2 by its unique loop station, never by Name2 indices.

    A station is the link's pin-0 position on the inherited visual guide.
    The nearest station must be less than half a pitch away, all stations must
    occur once, and the native member and plate plane must match that station.
    This is an occurrence-identity check, not a discrete-chain fit certificate.
    """
    assembly = _early_bound(model, "IAssemblyDoc")
    points = tuple(_chain_station_point(station) for station in range(LINK_COUNT))
    stations: dict[int, str] = {}
    for name, component in by_name(assembly.GetComponents(True)):
        stem, configuration = component_identity(component)
        if stem not in (CHAIN_LINK_STEM, CONNECTING_LINK_STEM):
            continue
        transform = tuple(float(value) for value in component.Transform2.ArrayData)
        origin = tuple(value * 1000.0 for value in transform[9:12])
        distances = tuple(math.dist(origin, point) for point in points)
        station = min(range(LINK_COUNT), key=distances.__getitem__)
        if distances[station] >= LINK_PITCH / 2.0:
            raise RuntimeError(f"{name}: no unambiguous chain loop station")
        if abs(origin[2] - CHAIN_MID_Z) > 0.5 or abs(transform[8] - 1.0) > 1e-6:
            raise RuntimeError(f"{name}: chain member leaves its native plate plane")
        expected = (
            (CONNECTING_LINK_STEM, "Default")
            if station == LINK_COUNT - 1
            else (
                CHAIN_LINK_STEM,
                INNER_LINK_CONFIGURATION if station % 2 == 0 else OUTER_LINK_CONFIGURATION,
            )
        )
        if (stem, configuration) != expected:
            raise RuntimeError(
                f"chain station {station}: {(stem, configuration)!r} != {expected!r}"
            )
        if station in stations:
            raise RuntimeError(f"duplicate chain loop station {station}")
        stations[station] = name
    if set(stations) != set(range(LINK_COUNT)):
        raise RuntimeError(
            f"chain loop stations missing: {sorted(set(range(LINK_COUNT)) - stations.keys())!r}"
        )
    return stations


def _chain_reference_names(model) -> dict[str, str]:
    """Read every saved semantic role and prove its native loop association."""
    stations = _chain_station_names(model)
    names = component_reference_names(model, CHAIN_COMPONENT_REFERENCES)
    for station, name in stations.items():
        if station == LINK_COUNT - 1:
            continue
        role = INNER_LINK_CONFIGURATION if station % 2 == 0 else OUTER_LINK_CONFIGURATION
        selector = f"@{role}:{station // 2 + 1}"
        if names[selector] != name:
            raise RuntimeError(f"chain reference {selector} does not identify loop station {station}")
    return names


def _assign_chain_references(adapter) -> dict[str, str]:
    """Assign pattern references and preserve placed pose witnesses across rebuild."""
    model = adapter.currentModel
    before = _chain_station_names(model)
    for station, name in before.items():
        if station != LINK_COUNT - 1:
            role = INNER_LINK_CONFIGURATION if station % 2 == 0 else OUTER_LINK_CONFIGURATION
            set_component_reference(
                adapter,
                name,
                f"{role}:{station // 2 + 1}",
                rebuild=False,
            )
    if not bool(model.ForceRebuild3(False)):
        raise RuntimeError("chain component reference rebuild failed")
    names = _chain_reference_names(model)
    after = _chain_station_names(model)
    # The connector has no shared Role:N; the validated station census still
    # carries its placement witness through the same native address change.
    for station in sorted(before):
        _rebuilt_component_name(before[station], after[station])
    return names


def _place_chain_seed(
    adapter, part: str, station: int, *, configuration: str
) -> str:
    """Place one chain link at path ``station`` aligned along the forward chord
    (pin0 -> pin1) for pattern seeds and closing links.

    Uses ``mirror_x=True`` to reflect ``_chain``'s pre-mirror (+X) loop into
    machine (-X) coordinates directly; local-z symmetry keeps rotation pure-Z.
    Returns the instance name."""
    if part == CHAIN_LINK_STEM and configuration not in (
        INNER_LINK_CONFIGURATION, OUTER_LINK_CONFIGURATION
    ):
        raise ValueError(f"shared chain insertion requires a named member, not {configuration!r}")
    x0, y0, _ = loop_point_tangent(
        station * LINK_PITCH,
        dx=CHAIN_KNOB_CENTRE[0],
        dy=CHAIN_KNOB_CENTRE[1],
        mirror_x=True,
    )
    x1, y1, _ = loop_point_tangent(
        (station + 1) * LINK_PITCH,
        dx=CHAIN_KNOB_CENTRE[0],
        dy=CHAIN_KNOB_CENTRE[1],
        mirror_x=True,
    )
    ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
    return place_component(
        adapter,
        part,
        [x0, y0, CHAIN_MID_Z],
        [0.0, 0.0, ang],
        rot_z_rows(ang),
        configuration=configuration,
        component_reference=(
            f"{configuration}:{station // 2 + 1}" if part == CHAIN_LINK_STEM else ""
        ),
        ground=True,
        label=f"{part} seed @ station {station}",
    )


def _author_knob_setting_reference(adapter) -> None:
    """K's DRO setting from the arm's pin bore S as model dimensions (MHA-PD-00 VIEW K):
    one construction chain on the Front plane (sketch x, y = machine x, y),
    P to S on the arm's axis, S to Q along it toward P, Q to K across it,
    and S to the nominal centre N on the S-K line
    (pd_paper_drive_knob_setting_spec). Dimensioned from globals: S to N
    toleranced with the set band, the two DRO coordinates shown as
    reference values with their one-line names; marked for the drawing and
    blanked; no solid or pose changes."""
    spec = KNOB_SETTING
    for name, value in (
        ("KnobSetAlong", spec.K_FROM_S_ALONG_MM),
        ("KnobSetAcross", spec.K_FROM_S_ACROSS_MM),
        ("KnobSetCentre", DISC_SPEC.CENTRE_DISTANCE),
    ):
        set_global(adapter, name, f"{value}mm")
    points = (spec.P_XY, spec.S_XY, spec.Q_XY, spec.K_XY)
    dims = SketchDims()
    check("create knob setting sketch", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    legs = [
        check(f"knob setting leg {index}", adapter.add_line(*p0, *p1))
        for index, (p0, p1) in enumerate(zip(points, points[1:]))
    ]
    line = check("knob setting S-K line", adapter.add_line(*spec.S_XY, *spec.K_XY))
    nominal = check("knob setting S-N", adapter.add_line(*spec.S_XY, *spec.N_XY))
    set_sketch_direct_db(adapter, False)
    for index, leg in enumerate((*legs, line, nominal)):
        segment = _early_bound(adapter._sketch_entities[leg], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"knob setting leg {index} is not construction")
    for index, (leg, after) in enumerate(zip(legs, legs[1:])):
        check(
            f"knob setting legs {index} and {index + 1} chained",
            adapter.add_sketch_constraint(
                f"{leg}.end", f"{after}.start", "coincident"
            ),
        )
    check(
        "knob setting: along the arm's axis",
        adapter.add_sketch_constraint(legs[1], legs[0], "collinear"),
    )
    check(
        "knob setting: across the arm",
        adapter.add_sketch_constraint(legs[2], legs[1], "perpendicular"),
    )
    # S-K joins the chain's ends; N stands on it, CENTRE_DISTANCE from S.
    for first, second, what in (
        (f"{line}.start", f"{legs[1]}.start", "S-K line from S"),
        (f"{line}.end", f"{legs[2]}.end", "S-K line to K"),
        (f"{nominal}.start", f"{legs[1]}.start", "S-N from S"),
    ):
        check(
            f"knob setting: {what}",
            adapter.add_sketch_constraint(first, second, "coincident"),
        )
    check(
        "knob setting: N on the S-K line",
        adapter.add_sketch_constraint(nominal, line, "collinear"),
    )
    # P and S from the origin: S lies on machine x = 0, one dimension.
    anchor_point_to_origin(adapter, f"{legs[0]}.start", *spec.P_XY, "arm pivot P")
    dims.record("KnobSetPivotX")
    dims.record("KnobSetPivotY")
    anchor_point_to_origin(adapter, f"{legs[1]}.start", *spec.S_XY, "pin S")
    if abs(spec.S_XY[0]) > 1e-9:
        dims.record("KnobSetPinX")
    dims.record("KnobSetPinY")
    dimension_between(
        adapter, f"{legs[1]}.start", f"{legs[1]}.end", "distance",
        spec.K_FROM_S_ALONG_MM, spec.ALONG_DIMENSION,
    )
    dims.record(spec.ALONG_DIMENSION, '"KnobSetAlong"')
    dimension_between(
        adapter, f"{legs[2]}.start", f"{legs[2]}.end", "distance",
        spec.K_FROM_S_ACROSS_MM, spec.ACROSS_DIMENSION,
    )
    dims.record(spec.ACROSS_DIMENSION, '"KnobSetAcross"')
    dimension_between(
        adapter, f"{nominal}.start", f"{nominal}.end", "distance",
        DISC_SPEC.CENTRE_DISTANCE, spec.CENTRE_DIMENSION,
    )
    dims.record(spec.CENTRE_DIMENSION, '"KnobSetCentre"')
    ensure_fully_defined(adapter, "knob setting")
    check("exit knob setting sketch", adapter.exit_sketch())
    name_last_feature(adapter, spec.FEATURE)
    for name, expression in dims.apply(adapter, spec.FEATURE):
        drive_dimension(adapter, name, expression)
    # DETAIL K's limits on S to N, the set band's +x and the trial mesh's
    # -.001: an assembly setting is an associative model dimension, never a
    # note (#1388).
    set_dimension_bilateral_tolerance(
        adapter, spec.FEATURE, spec.CENTRE_DIMENSION, *KNOB_SETTING.CENTRE_TOLERANCE_MM,
        places=spec.TOLERANCE_PLACES, display_unit=assembly_contract(ASM_NAME).drawing_unit,
    )
    for name in sorted(spec.REFERENCE_DIMENSIONS):
        # A reference value through the native prefix/suffix channel (the
        # set band governs K, not the title block's .XXX row).
        display, dimension = _named_dimension(adapter, spec.FEATURE, name)
        tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
        tolerance.Type = 0  # swTolNONE
        display.ShowParenthesis = False
        display.SetText(1, "(")  # swDimensionTextPrefix
        display.SetText(2, ")")  # swDimensionTextSuffix
        if (
            int(tolerance.Type) != 0
            or bool(display.ShowParenthesis)
            or str(display.GetText(1) or "") != "("
            or str(display.GetText(2) or "") != ")"
        ):
            raise RuntimeError(f"{name}@{spec.FEATURE}: reference form did not persist")
    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    for name, (part, text) in spec.SETTING_CALLOUTS.items():
        display, _dimension = _named_dimension(adapter, spec.FEATURE, name)
        display.SetText(part, text)
        actual = str(display.GetText(part) or "").replace("\r\n", "\n")
        if actual != text:
            raise RuntimeError(
                f"{name}@{spec.FEATURE}: native setting callout reads {actual!r}, "
                f"not {text!r}"
            )
    mark_dimensions_for_drawing(
        adapter, spec.FEATURE, spec.DRAWING_DIMENSIONS[spec.FEATURE]
    )
    blank_sketch(adapter, spec.FEATURE)
    feature = _early_bound(
        _early_bound(adapter.currentModel, "IAssemblyDoc").FeatureByName(spec.FEATURE),
        "IFeature",
    )
    if int(feature.Visible) != 1:  # swVisibilityStateHide
        raise RuntimeError(f"{spec.FEATURE} still visible after BlankSketch")


def _author_cluster_float_reference(adapter) -> None:
    """The cluster's set nut gap as a model dimension (MHA-PD-00 VIEW E):
    one construction line on the Right plane (sketch u, v = machine -Z, Y)
    from the MHA-PD-29 nut's rear face rearward along the pin toward the
    washer, its length the floor
    from a global, toleranced +x/-0 to the window's top
    (pd_paper_drive_cluster_float_spec); marked for the drawing and blanked;
    no solid or pose changes."""
    spec = CLUSTER_FLOAT
    set_global(adapter, spec.GLOBAL, f"{spec.NOMINAL_MM}mm")
    dims = SketchDims()
    check("create cluster float sketch", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    line = check(
        "cluster float line", adapter.add_line(*spec.START_UV, *spec.END_UV)
    )
    set_sketch_direct_db(adapter, False)
    segment = _early_bound(adapter._sketch_entities[line], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError("cluster float line is not construction")
    check(
        "cluster float line along the pin",
        adapter.add_sketch_constraint(line, None, "horizontal"),
    )
    anchor_point_to_origin(
        adapter, f"{line}.start", *spec.START_UV, "nut rear face"
    )
    dims.record("ClusterFloatNutU")
    dims.record("ClusterFloatNutV")
    dimension_between(
        adapter, f"{line}.start", f"{line}.end", "horizontal_distance",
        spec.NOMINAL_MM, spec.DIMENSION,
    )
    dims.record(spec.DIMENSION, f'"{spec.GLOBAL}"')
    ensure_fully_defined(adapter, "cluster float")
    check("exit cluster float sketch", adapter.exit_sketch())
    name_last_feature(adapter, spec.FEATURE)
    for name, expression in dims.apply(adapter, spec.FEATURE):
        drive_dimension(adapter, name, expression)
    # The window itself, +x/-0 on the floor: an assembly setting is an
    # associative model dimension, never a note (#1388).
    set_dimension_bilateral_tolerance(
        adapter, spec.FEATURE, spec.DIMENSION, *CLUSTER_FLOAT.TOLERANCE_MM,
        places=spec.PLACES, display_unit=assembly_contract(ASM_NAME).drawing_unit,
    )
    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    mark_dimensions_for_drawing(
        adapter, spec.FEATURE, spec.DRAWING_DIMENSIONS[spec.FEATURE]
    )
    blank_sketch(adapter, spec.FEATURE)
    feature = _early_bound(
        _early_bound(adapter.currentModel, "IAssemblyDoc").FeatureByName(spec.FEATURE),
        "IFeature",
    )
    if int(feature.Visible) != 1:  # swVisibilityStateHide
        raise RuntimeError(f"{spec.FEATURE} still visible after BlankSketch")


def _assert_setting_detail_faces() -> None:
    """Each setting line's anchor and end lie on the faces this builder
    places (pd_paper_drive_setting_details_spec computes them from the same
    sources; the line shows on its detail only if they agree)."""
    spec = SETTING_DETAILS
    pairs = {
        "bar front face z": (spec.BAR_FRONT_Z, BAR_FRONT_Z),
        "rack front face z": (spec.RACK_FRONT_Z, RACK_TEETH_FRONT_Z),
        "rack flat top y": (spec.RACK_TOP_Y, RACK_Y0),
        "collar front face z": (spec.COLLAR_FRONT_Z, KNOB_COLLAR_Z0),
        "collar dowel y": (spec.DRIVE_PIN_Y, max(y for _x, y in KNOB_DRIVE_PIN_XY)),
        "arm rear face z": (spec.ARM_REAR_Z, PLATE_Z0),
        "locating dowel x": (spec.LOCATOR_XY[0], LOCATING_PIN_XY[0][0]),
        "locating dowel y": (spec.LOCATOR_XY[1], LOCATING_PIN_XY[0][1]),
        "locating dowel proud": (
            spec.ARM_REAR_Z + LOCATING_INTERFACE.PROUD_MM, LOCATING_PIN_Z0
        ),
        "latch dowel pressed end x": (spec.LATCH_PRESSED_END_XY[0], LATCH_PIN_POS[0]),
        "latch dowel pressed end y": (spec.LATCH_PRESSED_END_XY[1], LATCH_PIN_POS[1]),
        "latch dowel z": (spec.LATCH_DOWEL.lines[0].start[2], LATCH_PIN_POS[2]),
        "crest drop": (PAPER_PLACEMENT.RACK_CREST_DROP, PLATE_Y0 - RACK_TIP_Y),
    }
    off = {name: a - b for name, (a, b) in pairs.items() if abs(a - b) > 1e-6}
    if off:
        raise AssertionError(f"setting detail faces off the placed model: {off}")
    if abs(spec.LATCH_PROUD_MODEL - _latch_pin_placed_proud()) > 1e-6:
        raise AssertionError("the latch dowel's proud is not the placed pin's")
    if abs(spec.COLLAR_DOWELS.lines[0].length_mm - COLLAR.DRIVE_PIN_PROUD) > 0.0127:
        raise AssertionError("the collar dowel's printed proud is off the placed dowel")


def _author_setting_details(adapter) -> None:
    """MHA-PD-00's geometric settings as model dimensions (DETAILS F-L): per
    detail one construction sketch, each line anchored on the face it is
    measured from, its length driven from a global and toleranced to its
    step's band (pd_paper_drive_setting_details_spec); marked for the
    drawing and blanked; no solid or pose changes."""
    _assert_setting_detail_faces()
    unit = assembly_contract(ASM_NAME).drawing_unit
    for detail in SETTING_DETAILS.DETAILS:
        label = f"setting detail {detail.letter}"
        for line_spec in detail.lines:
            set_global(adapter, line_spec.global_name, f"{line_spec.length_mm}mm")
        dims = SketchDims()

        def anchor(point_ref: str, uv: tuple[float, float], name: str) -> None:
            # anchor_point_to_origin dimensions only the nonzero coordinates.
            anchor_point_to_origin(adapter, point_ref, *uv, name)
            for axis, value in zip("UV", uv):
                if abs(value) >= 1e-9:
                    dims.record(f"{name}{axis}")

        check(f"create {label} sketch", adapter.create_sketch(detail.plane))
        set_sketch_direct_db(adapter, True)
        drawn = []
        for line_spec in detail.lines:
            start = SETTING_DETAILS.sketch_uv(detail.plane, line_spec.start)
            end = SETTING_DETAILS.sketch_uv(detail.plane, line_spec.end)
            via = (
                None
                if line_spec.via is None
                else check(
                    f"{label} {line_spec.dimension} axis",
                    adapter.add_line(
                        *SETTING_DETAILS.sketch_uv(detail.plane, line_spec.via), *start
                    ),
                )
            )
            line = check(f"{label} {line_spec.dimension}", adapter.add_line(*start, *end))
            drawn.append((line_spec, start, end, via, line))
        set_sketch_direct_db(adapter, False)
        for line_spec, start, end, via, line in drawn:
            for entity in (line,) if via is None else (via, line):
                segment = _early_bound(adapter._sketch_entities[entity], "ISketchSegment")
                segment.ConstructionGeometry = True
                if not bool(segment.ConstructionGeometry):
                    raise RuntimeError(f"{label} {line_spec.dimension} is not construction")
            if via is None:
                along_u = abs(end[1] - start[1]) < 1e-9
                check(
                    f"{label} {line_spec.dimension} along its axis",
                    adapter.add_sketch_constraint(
                        line, None, "horizontal" if along_u else "vertical"
                    ),
                )
                anchor(f"{line}.start", start, f"{line_spec.dimension}Face")
                kind = "horizontal_distance" if along_u else "vertical_distance"
            else:
                # The axis leg runs from ``via`` to the face, both anchored;
                # the setting continues it, collinear, from the face.
                via_uv = SETTING_DETAILS.sketch_uv(detail.plane, line_spec.via)
                anchor(f"{via}.start", via_uv, f"{line_spec.dimension}Axis")
                anchor(f"{via}.end", start, f"{line_spec.dimension}Face")
                check(
                    f"{label} {line_spec.dimension} from the face",
                    adapter.add_sketch_constraint(
                        f"{line}.start", f"{via}.end", "coincident"
                    ),
                )
                check(
                    f"{label} {line_spec.dimension} on the axis",
                    adapter.add_sketch_constraint(line, via, "collinear"),
                )
                kind = "distance"
            dimension_between(
                adapter, f"{line}.start", f"{line}.end", kind,
                line_spec.length_mm, line_spec.dimension,
            )
            dims.record(line_spec.dimension, f'"{line_spec.global_name}"')
        ensure_fully_defined(adapter, label)
        check(f"exit {label} sketch", adapter.exit_sketch())
        name_last_feature(adapter, detail.feature)
        for name, expression in dims.apply(adapter, detail.feature):
            drive_dimension(adapter, name, expression)
        for line_spec in detail.lines:
            deviations = line_spec.deviations_mm
            if deviations is None:
                continue
            if line_spec.limits:
                set_limits(
                    adapter, detail.feature, line_spec.dimension,
                    limits=line_spec.band_mm,
                    places=SETTING_DETAILS.PLACES, display_unit=unit,
                )
            else:
                set_dimension_symmetric_tolerance(
                    adapter, detail.feature, line_spec.dimension, deviations[1],
                    places=SETTING_DETAILS.PLACES, display_unit=unit,
                )
        apply_drawing_precision(
            adapter, {detail.feature: SETTING_DETAILS.DRAWING_PRECISION[detail.feature]}
        )
        mark_dimensions_for_drawing(
            adapter, detail.feature, SETTING_DETAILS.DRAWING_DIMENSIONS[detail.feature]
        )
        blank_sketch(adapter, detail.feature)
        feature = _early_bound(
            _early_bound(adapter.currentModel, "IAssemblyDoc").FeatureByName(
                detail.feature
            ),
            "IFeature",
        )
        if int(feature.Visible) != 1:  # swVisibilityStateHide
            raise RuntimeError(f"{detail.feature} still visible after BlankSketch")


def _insert_roller_chain(adapter) -> None:
    """Insert the ANSI #25 roller chain via native connected-linkage chain
    pattern along ``_chain.py``'s loop, closed by connecting link MHA-PD-VN-66.

    Ch. 23: authors the loop centreline as one closed spline on z = CHAIN_MID_Z
    (must be a single segment because uncoincident arcs/lines yield 0 paths in
    MakeSketchChain), places inner/outer seed links at stations 0 and 1, and
    runs ``FeatureChainPattern`` via ``adapter.pattern_components_chain`` (using
    the one-call API because CreateDefinition/CreateFeature returns null under
    pywin32 late binding).

    The pattern stops one pair short because it cannot skip an instance; the
    closing inner link and MHA-PD-VN-66 connecting link fill the final two
    stations (connecting-link overlap bounded in _pd_paper_drive_interference).
    Checks count, chain plane, and guide distance; discrete-pitch seating is
    verified independently in paper_drive_chain_fit.
    """
    from solidworks_mcp.adapters.base import (
        ComponentChainPatternParameters,
        CreatePlaneParameters,
        RenameFeatureParameters,
    )

    # 1. Path: single closed spline on an offset plane at z = CHAIN_MID_Z.
    plane = check(
        f"chain path plane @ z={CHAIN_MID_Z}",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=CHAIN_MID_Z
            )
        ),
    )
    plane_name = getattr(plane, "name", plane)
    sk = check("chain path sketch", adapter.create_sketch(plane_name))
    sketch_name = getattr(sk, "data", sk) if not isinstance(sk, str) else sk
    n_samples = 96
    pts = []
    for i in range(n_samples):
        s = i * CENTRELINE_LEN / n_samples
        x, y, _ = loop_point_tangent(
            s, dx=CHAIN_KNOB_CENTRE[0], dy=CHAIN_KNOB_CENTRE[1], mirror_x=True
        )
        pts.append({"x": x, "y": y})
    pts.append(pts[0])  # close the loop
    check("chain path spline", adapter.add_spline(pts))
    check("chain path exit", adapter.exit_sketch())
    # Give the auto-named path sketch a stable, human-readable name so the
    # pattern selects "Spline1@chain-path" independent of feature order.
    check(
        "rename chain path sketch",
        adapter.rename_feature(
            RenameFeatureParameters(old_name=sketch_name, new_name="chain-path")
        ),
    )
    sketch_name = "chain-path"

    # 2. Two seed links, tangent at the first two stations.
    inner = _place_chain_seed(
        adapter, CHAIN_LINK_STEM, 0, configuration=INNER_LINK_CONFIGURATION
    )
    outer = _place_chain_seed(
        adapter, CHAIN_LINK_STEM, 1, configuration=OUTER_LINK_CONFIGURATION
    )

    # 3. Native connected-linkage chain pattern fills the loop.
    pattern = check(
        "roller chain (native chain component pattern)",
        adapter.pattern_components_chain(
            ComponentChainPatternParameters(
                path_segment=f"Spline1@{sketch_name}",
                group1_component=inner,
                group1_link1=f"Axis1@{inner}",
                group1_link2=f"Axis2@{inner}",
                group1_plane=f"Front Plane@{inner}",
                group2_component=outer,
                group2_link1=f"Axis1@{outer}",
                group2_link2=f"Axis2@{outer}",
                group2_plane=f"Front Plane@{outer}",
                # Preserve the inherited visual's explicit per-group count.
                # Fill-path reserves a seam; count/on-path are visual checks,
                # not a physical standard-pitch seating certificate. One pair
                # short: the closing inner link and connecting link follow.
                pitch_method="connected_linkage",
                fill_path=False,
                count=LINK_COUNT // 2 - 1,
                spacing=LINK_PITCH,
                align_method="tangent",
                options="dynamic",
            )
        ),
    )
    # Rename the auto-named pattern feature (e.g. "LocalChainPattern1") to a
    # stable, human-readable name in the tree.
    pat_name = getattr(pattern, "name", None)
    if pat_name:
        check(
            "rename chain pattern",
            adapter.rename_feature(
                RenameFeatureParameters(old_name=pat_name, new_name="roller-chain")
            ),
        )

    # The chain pattern overrides seed tangent angles (chord < arc on tight
    # wraps); re-anchor seed pose-ledger entries to their solved transforms.
    reledger_to_solved(adapter, inner)
    reledger_to_solved(adapter, outer)

    # The cut chain's closing inner link and the connecting link that joins
    # it to the seed inner link, its forward pin on the T24 at pin 0.
    _place_chain_seed(
        adapter, CHAIN_LINK_STEM, LINK_COUNT - 2, configuration=INNER_LINK_CONFIGURATION
    )
    _place_chain_seed(
        adapter, CONNECTING_LINK_STEM, LINK_COUNT - 1, configuration="Default"
    )

    # Hide the path spline: it is construction scaffolding for the pattern, not a
    # rendered feature.
    check("blank chain path sketch", adapter.blank_sketch("chain-path"))
    blank_reference_geometry(adapter, ((plane_name, "PLANE"),))

    # Pattern copies may inherit a seed's ComponentReference. Assign all
    # role-local ordinals from validated loop poses after the final copy exists.
    _assign_chain_references(adapter)
    links = list(_chain_station_names(adapter.currentModel).values())
    worst = 0.0
    for name in links:
        array = component_transform(adapter, name)
        x, y, z = (array[9] * 1000.0, array[10] * 1000.0, array[11] * 1000.0)
        if abs(z - CHAIN_MID_Z) > 0.5:
            raise RuntimeError(
                f"{name}: link z {z:.3f} off the chain plane {CHAIN_MID_Z}"
            )
        dist = centreline_distance(
            x, y, dx=CHAIN_KNOB_CENTRE[0], dy=CHAIN_KNOB_CENTRE[1], mirror_x=True
        )
        worst = max(worst, dist)
    if worst > 2.0:
        raise RuntimeError(
            f"chain links sit up to {worst:.2f} mm off the loop centreline"
        )
    log(
        f"roller chain: native connected-linkage chain pattern, {len(links)} links"
        f" (worst off-loop {worst:.2f} mm)"
    )


def _shown_planes(adapter) -> set[str]:
    """The assembly's reference planes that would render if saved now."""
    return {
        name
        for name, kind in visible_reference_geometry(adapter.currentModel, ASM_NAME)
        if kind == "plane"
    }


def hide_generated_planes(adapter, shown_before: set[str], step: str) -> list[str]:
    """Hide the reference planes ``step`` generated and prove each one hidden.

    SolidWorks' chain pattern and Belt/Chain features author their own
    construction in the assembly tree.  The adapter hides the sketches it
    knows about; a plane either feature generates is named by SolidWorks
    (the #950 save check caught 'PLANE2' on integ e12b78a2a), so it is found
    as a plane shown after ``step`` that was not shown before it.
    """
    generated = sorted(_shown_planes(adapter) - shown_before)
    if not generated:
        log(f"{step}: generated no shown reference plane")
        return []
    def owner_of(name: str) -> str:
        assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
        feature = _early_bound(assembly.FeatureByName(name), "IFeature")
        return str(_early_bound(feature.GetOwnerFeature(), "IFeature").Name)

    # Which feature owns each plane names it in the log (diagnostic only).
    owners = [
        adapter._attempt(lambda n=name: owner_of(n), default="?") for name in generated
    ]
    blank_reference_geometry(adapter, tuple((name, "PLANE") for name in generated))
    still = sorted(_shown_planes(adapter) & set(generated))
    if still:
        raise RuntimeError(
            f"{step}: generated plane(s) {still} still shown after BlankRefGeom"
        )
    log(
        f"{step}: hid generated plane(s) "
        + ", ".join(f"{name} (owner {owner})" for name, owner in zip(generated, owners))
    )
    return generated


def _sprocket_revolute(adapter, name: str, label: str) -> None:
    """Constrain a wheel to a fixed Z spin axis, leaving rotation free.

    Axis-to-plane distances to Top (y) and Right (x) pin Axis1 in XY and keep
    it parallel to Z; a Front-plane distance pins axial z. Origin ``verify``
    is spin-invariant for symmetric spur gears."""
    o = component_origin(adapter, name)
    distance_driver(
        adapter,
        named_ref(f"Axis1@{name}", "AXIS"),
        named_ref("Top Plane", "PLANE"),
        o[1],
        label=f"{label} axis height",
        verify=(name, o),
    )
    distance_driver(
        adapter,
        named_ref(f"Axis1@{name}", "AXIS"),
        named_ref("Right Plane", "PLANE"),
        o[0],
        label=f"{label} axis lateral",
        verify=(name, o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{name}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        o[2],
        label=f"{label} axial",
        verify=(name, o),
    )


def _assert_knob_collar_capture(adapter, collar: str, shaft: str, wheel: str) -> None:
    """Observe native fitted metal on F; lock mates cannot stand in.

    The collar's rear must touch gear front F (the thumbnut's clamp reacts
    there), and the facing's remainder must stand at its front, off the
    knob wheel's rear face. The knurled press sets no clock, so none is
    checked."""
    from _gtol_planar import PlanarFace
    from _gtol_face_resolve import resolve_faces

    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    parts = {}
    for label, name in (("collar", collar), ("shaft", shaft)):
        component = assembly.GetComponentByName(name)
        if component is None:
            raise RuntimeError(f"knob {label}: native component is missing")
        component = _early_bound(component, "IComponent2")
        model = component.GetModelDoc2()
        if model is None:
            raise RuntimeError(f"knob {label}: native part is not resolved")
        parts[label] = _early_bound(model, "IModelDoc2")
    dimension = parts["collar"].Parameter("CollarLength@BodyProfile")
    if dimension is None:
        raise RuntimeError("knob collar: fitted native body dimension is missing")
    dimension = _early_bound(dimension, "IDimension")
    length = float(dimension.SystemValue) * 1000.0
    if not COLLAR.LENGTH_FITTED_MIN <= length <= COLLAR.LENGTH_FITTED_MAX:
        raise RuntimeError(f"knob collar: native fitted length {length} is outside source")
    if abs(length - COLLAR.LENGTH) > 1e-6:
        raise RuntimeError("knob collar: native body differs from this fitted source version")
    resolve_faces(parts["collar"], {
        "actual collar rear": PlanarFace((0.0, 0.0, 1.0), length, tolerance_mm=1e-5),
    })
    resolve_faces(parts["shaft"], {
        "actual gear front F": PlanarFace((0.0, 0.0, -1.0), 0.0, tolerance_mm=1e-5),
    })
    rear = world_point(adapter, collar, [0.0, 0.0, length])
    front = world_point(adapter, shaft, [0.0, 0.0, 0.0])
    if math.dist(rear, front) > 1e-5:
        raise RuntimeError(f"knob collar rear is not on gear F: {rear=}, {front=}")
    collar_front = world_point(adapter, collar, [0.0, 0.0, 0.0])
    wheel_rear = world_point(adapter, wheel, [0.0, 0.0, seat_geometry.PLATE])
    if abs(collar_front[2] - wheel_rear[2] - KNOB_COLLAR_FRONT_GAP) > 1e-5:
        raise RuntimeError(
            f"knob collar front is not {KNOB_COLLAR_FRONT_GAP:.4f} behind the wheel "
            f"rear: {collar_front=}, {wheel_rear=}"
        )


def _assert_arm_plate_registered(adapter, arm: str, plate: str) -> None:
    """Read native seat planes and cylinder axes and compare both world sockets.

    Uses actual surface parameters from the face reader rather than transforming
    nominal coordinates; numerical bounds are model checks, not shop grades.
    """
    from _gtol_cylinder import CylinderFace
    from _gtol_planar import PlanarFace
    from _gtol_face_read import face_geometry
    from _gtol_face_resolve import resolve_faces

    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    actual_centres = {}
    actual_directions = {}
    for name, geometry, seat, socket_z, seat_z in (
        (arm, ARM, PlanarFace((0.0, 0.0, 1.0), ARM.THICKNESS),
         ARM.THICKNESS / 2.0, ARM.THICKNESS),
        (plate, ARM_PLATE, PlanarFace((0.0, 0.0, -1.0), 0.0),
         ARM_PLATE.THICKNESS_OVER_ARM / 2.0, 0.0),
    ):
        component = assembly.GetComponentByName(name)
        if component is None:
            raise RuntimeError(f"registered arm/plate native component missing: {name}")
        component = _early_bound(component, "IComponent2")
        model = component.GetModelDoc2()
        if model is None:
            raise RuntimeError(f"registered arm/plate native part unresolved: {name}")
        resolved = resolve_faces(_early_bound(model, "IModelDoc2"), {
            "actual mounting seat": seat,
            **{
                f"actual locator {index} socket": CylinderFace(
                    geometry.LOCATOR_HOLE_DIA_MM, contains_x_mm=x, contains_y_mm=y,
                    contains_z_mm=socket_z,
                ) for index, (x, y) in enumerate(geometry.LOCATOR_SITES_MM, 1)
            },
        })
        seat_geometry = face_geometry(resolved["actual mounting seat"])
        if seat_geometry is None:
            raise RuntimeError(f"{name}: actual mounting plane has no surface")
        plane = tuple(float(value) for value in seat_geometry.parameters)
        if (len(plane) != 6 or not all(map(math.isfinite, plane))
                or math.hypot(*plane[:2]) > 1e-9 or abs(abs(plane[2]) - 1.0) > 1e-9):
            raise RuntimeError(f"{name}: native mounting plane is not the authored local Z plane")
        centres, directions = [], []
        for index, (x, y) in enumerate(geometry.LOCATOR_SITES_MM, 1):
            socket = face_geometry(resolved[f"actual locator {index} socket"])
            if socket is None:
                raise RuntimeError(f"{name}: actual locating bore {index} has no surface")
            parameters = tuple(float(value) for value in socket.parameters)
            if (len(parameters) != 7 or not all(map(math.isfinite, parameters))
                    or math.hypot(*parameters[3:5]) > 1e-9
                    or abs(abs(parameters[5]) - 1.0) > 1e-9
                    or abs(2000.0 * parameters[6] - geometry.LOCATOR_HOLE_DIA_MM) > 1e-5):
                raise RuntimeError(f"{name}: actual locating bore {index} axis/radius differs from its source")
            denominator = sum(plane[axis] * parameters[axis + 3] for axis in range(3))
            along = sum(plane[axis] * (plane[axis + 3] - parameters[axis])
                        for axis in range(3)) / denominator
            point = tuple(1000.0 * (parameters[axis] + along * parameters[axis + 3])
                          for axis in range(3))
            if math.dist(point, (x, y, seat_z)) > 1e-5:
                raise RuntimeError(f"{name}: actual locating bore {index} seat intersection is off source")
            centre = world_point(adapter, name, point)
            axis_point = world_point(
                adapter, name, [point[axis] + parameters[axis + 3] for axis in range(3)],
            )
            direction = tuple(axis_point[axis] - centre[axis] for axis in range(3))
            centres.append(centre)
            directions.append(direction)
        actual_centres[name], actual_directions[name] = centres, directions
    for arm_point, plate_point, arm_axis, plate_axis in zip(
        actual_centres[arm], actual_centres[plate],
        actual_directions[arm], actual_directions[plate], strict=True,
    ):
        if math.dist(arm_point, plate_point) > 1e-5:
            raise RuntimeError("actual paired locating cylinder centres/seat do not agree")
        if abs(abs(sum(a * b for a, b in zip(arm_axis, plate_axis, strict=True))) - 1.0) > 1e-8:
            raise RuntimeError("actual paired locating cylinder axes are not parallel")


def build(adapter) -> dict[str, str]:
    # Flip seeds + free-DOF contract: cad/config/assemblies/<ASM_NAME>.yaml.
    activate_assembly_contract(ASM_NAME)
    _assert_fastener_stacks()
    _assert_lock_station_sweep()
    _assert_lock_retention()
    rack_operating_domain = _assert_rack_mesh()
    _assert_gear_mesh()
    _assert_knob_shaft_clearance()
    _assert_nut_set_screw_access()
    _assert_chain_layout()
    _assert_chain_slack_clearance()

    # Reset the free-DOF manifest buffer before any *_driver(free_dof_key=...)
    # call: each freed DOF is recorded (never authored) and persisted below.
    reset_dof_manifest()
    check("create_assembly", adapter.create_assembly())
    apply_package_model_units(adapter, assembly_contract(ASM_NAME).drawing_unit, label=ASM_NAME)

    # --- support bar + two-piece clamps ---------------------------------------
    # Place bar first so the auto-fixed seed is structural, not the moving platen.
    # Symmetric body about x=0; hanger and latch taps are asymmetric (pd_support_bar_spec.py).
    place_component(
        adapter,
        "pd-support-bar",
        [0.0, BAR_CY, BAR_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label="support-bar (the platen bar)",
    )
    # Machine columns at +-197 (west first, to match the pose ledger's -1/-2).
    for sx in (1.0, -1.0):
        # Ry(+90): the arcs' local +X (their depth axis) faces machine -Z.
        for arc in ("sh-column-clamp-front", "sh-column-clamp-back"):
            place_component(
                adapter,
                arc,
                [sx * COLUMN_X, CLAMP_Y, COLUMN_Z],
                [0.0, 90.0, 0.0],
                ROT_Y_POS90,
                label=f"{arc} (x{sx * COLUMN_X:+.0f})",
            )
    # Two fixed clamp-screw seeds at the east column plus one native
    # multi-seed pattern across the frame.
    clamp_x = sorted(CLAMP_HOLE_X)
    clamp_seeds: list[str] = []
    for x in clamp_x[:2]:
        seed = place_component(
            adapter,
            "sh-vn-clamp-screw",
            [x, CLAMP_Y, BAR_FRONT_Z + CLAMP_CBORE_DEPTH],
            [0.0, 0.0, 0.0],
            IDENTITY,
            label=f"clamp-screw seed (x{x:+.1f})",
        )
        clamp_seeds.append(seed)
    clamp_targets = [[x, CLAMP_Y, BAR_FRONT_Z + CLAMP_CBORE_DEPTH] for x in clamp_x[2:]]
    clamp_instances = linear_component_pattern(
        adapter,
        clamp_seeds,
        axis="x",
        spacing_mm=2.0 * COLUMN_X,
        instances=2,
        direction=PatternDirection.REVERSE,
        label="support clamp-screw pattern",
    )
    assert_pattern_targets(
        adapter, clamp_instances, clamp_targets, IDENTITY, "support clamp pattern"
    )

    # --- platen group (hangs on the bar) ---------------------------------------
    # Prismatic X slider: axis-to-plane distances to Top and Front pin the slide
    # line without rotational redundancy, and an angle mate locks residual spin.
    # Rack, guides, locks, clips, paper, and platen fasteners lock-mate to the
    # platen (rework E5); X feed is coupled to the crank via the gear train below.
    platen = place_component(
        adapter,
        "pd-platen",
        [PLATE_X0, PLATE_Y0, PLATE_FRONT_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
    )
    pl_o = component_origin(adapter, platen)
    distance_driver(
        adapter,
        named_ref(f"Axis1@{platen}", "AXIS"),
        named_ref("Top Plane", "PLANE"),
        pl_o[1],
        label="platen slide height",
        verify=(platen, pl_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Axis1@{platen}", "AXIS"),
        named_ref("Front Plane", "PLANE"),
        pl_o[2],
        label="platen slide depth",
        verify=(platen, pl_o),
    )
    angle_driver(
        adapter,
        named_ref(f"Top Plane@{platen}", "PLANE"),
        named_ref("Top Plane", "PLANE"),
        0.0,
        label="platen spin snapshot",
        verify=(platen, pl_o),
    )

    def _lock_to_platen(name: str, label: str) -> None:
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{name}", "PLANE"),
            named_ref(f"Front Plane@{platen}", "PLANE"),
            label=f"{label} locked to platen",
        )

    # Feed rack (MHA-PD-26): Rx(180) -> teeth point down, crests the crest drop
    # below the platen edge; z origin on the strip's back face, its front
    # RACK_FRONT_BEHIND_PLATEN behind the platen back.
    rack = place_component(
        adapter,
        "pd-feed-rack",
        [RACK_X0, RACK_Y0, RACK_BACK_Z],
        [180.0, 0.0, 0.0],
        ROT_X_180,
        ground=False,
    )
    _lock_to_platen(rack, "pd-feed-rack")
    # Guide rails on platen back: top rail (MHA-PD-11) hangs on bar top edge;
    # bottom rail (MHA-PD-27) seats the rack's flat top on its underside.
    guides = []
    for stem, gy in (
        ("pd-platen-bottom-guide", GUIDE_Y[0]),
        ("pd-platen-guide", GUIDE_Y[1]),
    ):
        # Each rail is authored into -Z so its native Front is the
        # machinist-facing hole-entry face. Ry(180) maps that local -Z depth
        # back onto the unchanged machine +Z envelope and reverses the X
        # station set; shifting to the far X end preserves every world-space
        # hole and outside face (MHA-PD-27's rack-screw holes are authored
        # mirrored for it, pd_platen_bottom_guide_spec.SCREW_HOLE_X).
        guide = place_component(
            adapter,
            stem,
            [PLATE_X0 + GUIDE_LENGTH, gy, BAR_FRONT_Z],
            [0.0, 180.0, 0.0],
            ROT_Y_180,
            ground=False,
            label=f"{stem} (y{gy:.1f})",
        )
        _lock_to_platen(guide, f"{stem} y{gy:.1f}")
        guides.append(guide)
    # The four rack screws, heads up on MHA-PD-27's counterbore floors, shanks
    # down into the strip's taps (the fillister frame: axis +Y, under-head at
    # y 0, so identity).
    for index, x in enumerate(RACK_TAP_X, start=1):
        rack_screw = place_component(
            adapter,
            "pd-vn-feed-rack-screw",
            [RACK_X0 + x, RACK_SCREW_FLOOR_Y, RACK_TEETH_FRONT_Z + RACK_TAP_Z],
            [0.0, 0.0, 0.0],
            IDENTITY,
            ground=False,
            label=f"feed-rack screw (x{RACK_X0 + x:+.1f})",
        )
        if rack_screw != f"pd-vn-feed-rack-screw-{index}":
            raise RuntimeError(
                f"rack screw {index} is {rack_screw!r}: expected pd-vn-feed-rack-screw-{index}"
            )
        _lock_to_platen(rack_screw, f"feed-rack screw x{RACK_X0 + x:+.1f}")
    # Lock plates on guide backs bridging behind the bar: top locks (Rz180) hang
    # down over the bar; bottom locks (identity) reach up across the clearance
    # onto the bar (_assert_lock_retention).
    for x_c in LOCK_STATION_X:
        # Machine: the station is measured from the platen's +X edge (the mirror
        # of the pre-mirror left-edge station PLATE_X0 + x_c). The plate's hole
        # pattern, not the plate (its right end overhangs 0.5 more), centres on
        # the station, over the guide's tap pair.
        station = PLATE_X0 + PLATE_WIDTH - x_c
        top = place_component(
            adapter,
            "pd-guide-lock",
            [station + LOCK_HOLE_PATTERN_X, LOCK_PLATE_Y[1][1], LOCK_Z0],
            [0.0, 0.0, 180.0],
            rot_z_rows(180.0),
            ground=False,
            label=f"guide-lock (top x{x_c:.0f})",
        )
        _lock_to_platen(top, f"guide-lock top x{x_c:.0f}")
        bot = place_component(
            adapter,
            "pd-guide-lock",
            [station - LOCK_HOLE_PATTERN_X, LOCK_PLATE_Y[0][0], LOCK_Z0],
            [0.0, 0.0, 0.0],
            IDENTITY,
            ground=False,
            label=f"guide-lock (bottom x{x_c:.0f})",
        )
        _lock_to_platen(bot, f"guide-lock bottom x{x_c:.0f}")
    # Paper holders: mirrored one-piece brass sheets hugging the platen edges.
    # Opposite Z rotations keep each flat screw rail on its screw sockets while
    # both adjacent spring rails point inward, short of the recording paper.
    for _sx, clip_x, clip_y, rz in CLIP_PLACEMENTS:
        clip = place_component(
            adapter,
            "pd-platen-clip",
            [clip_x, clip_y, PLATE_FRONT_Z - CLIP_THICKNESS],
            [0.0, 0.0, rz],
            rot_z_rows(rz),
            ground=False,
            label=f"platen-clip (x{clip_x:+.0f}, Rz{rz:+.0f})",
        )
        _lock_to_platen(clip, f"platen-clip x{clip_x:+.0f} Rz{rz:+.0f}")
    # Recording paper over the platen front face: front 0.5 proud, clear of the
    # edge clips, with the fitted side/top margins. The 0.25-thick sheet leaves 0.25 air
    # behind it (build_pd_platen_paper) so no face lands coplanar on the platen.
    paper_left_margin = RECORDING_GEOMETRY.RECORDING_PAPER_LEFT_INSET_MM
    paper_top_margin = (
        3.0  # ch30-p002: the sheet's top edge sits just under the plate top
    )
    paper = place_component(
        adapter,
        "pd-platen-paper",
        [
            PLATE_X0 + paper_left_margin,
            PLATE_Y0 + PLATE_HEIGHT - RECORDING_GEOMETRY.RECORDING_PAPER_HEIGHT_MM - paper_top_margin,
            PLATE_FRONT_Z - 0.5,
        ],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
    )
    _lock_to_platen(paper, "pd-platen-paper")

    # --- platen-riding fasteners (lock-mated seeds + native patterns) ---------
    # The platen owns the feed DOF, so each seed stays lock-mated to that moving
    # body. Native X patterns replicate the regular grids and remain driven by
    # their seeds as the platen travels.
    clip_targets = [[x, y, PLATE_FRONT_Z - CLIP_THICKNESS] for x, y in CLIP_SCREW_XY]
    clip_max_x = max(target[0] for target in clip_targets)
    clip_seed_target = min(
        (target for target in clip_targets if target[0] == clip_max_x),
        key=lambda target: target[1],
    )
    clip_seed = place_component(
        adapter,
        "pd-vn-platen-clip-screw",
        clip_seed_target,
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label=(
            f"platen-clip screw seed "
            f"(x{clip_seed_target[0]:+.0f} y{clip_seed_target[1]:.0f})"
        ),
    )
    _lock_to_platen(
        clip_seed,
        f"clip screw seed x{clip_seed_target[0]:+.0f} y{clip_seed_target[1]:.0f}",
    )
    clip_instances = grid_component_pattern(
        adapter,
        [clip_seed],
        axis1="x",
        spacing1_mm=clip_max_x - min(target[0] for target in clip_targets),
        instances1=2,
        axis2="y",
        spacing2_mm=max(target[1] for target in clip_targets) - clip_seed_target[1],
        instances2=2,
        direction1=PatternDirection.FORWARD,
        direction2=PatternDirection.REVERSE,
        label="platen clip-screw grid",
    )
    assert_pattern_targets(
        adapter,
        clip_instances,
        [target for target in clip_targets if target != clip_seed_target],
        IDENTITY,
        "platen clip-screw grid",
    )

    # One seed per row at machine +X; five proportional stations run to -X.
    guide_targets = [
        [x, y, PLATE_FRONT_Z + PLATEN_CBORE_DEPTH] for x, y in GUIDE_SCREW_XY
    ]
    guide_max_x = max(target[0] for target in guide_targets)
    guide_seed_target = min(
        (target for target in guide_targets if target[0] == guide_max_x),
        key=lambda target: target[1],
    )
    guide_seed = place_component(
        adapter,
        "sh-vn-brass-fillister-screw",
        guide_seed_target,
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label=(
            f"fillister-screw guide seed "
            f"(x{guide_seed_target[0]:+.0f} y{guide_seed_target[1]:.0f})"
        ),
    )
    _lock_to_platen(
        guide_seed,
        f"guide screw seed x{guide_seed_target[0]:+.0f} y{guide_seed_target[1]:.0f}",
    )
    guide_instances = grid_component_pattern(
        adapter,
        [guide_seed],
        axis1="x",
        spacing1_mm=PLATEN_GUIDE_HOLE_X[1] - PLATEN_GUIDE_HOLE_X[0],
        instances1=5,
        axis2="y",
        spacing2_mm=max(target[1] for target in guide_targets) - guide_seed_target[1],
        instances2=2,
        direction1=PatternDirection.FORWARD,
        direction2=PatternDirection.REVERSE,
        label="platen guide-screw grid",
    )
    assert_pattern_targets(
        adapter,
        guide_instances,
        [target for target in guide_targets if target != guide_seed_target],
        IDENTITY,
        "platen guide-screw grid",
    )

    # Two seeds at the right-hand station reproduce at the left-hand station;
    # under-head planes sit on the real 1/16-sheet lock back faces.
    lock_targets = [[x, y, LOCK_Z0 + LOCK_THICK] for x, y in LOCK_SCREW_XY]
    lock_min_y = min(target[1] for target in lock_targets)
    plate_mid_x = PLATE_X0 + PLATE_WIDTH / 2.0
    lock_seed_targets = [
        target
        for target in lock_targets
        if target[0] > plate_mid_x and target[1] == lock_min_y
    ]
    lock_seeds: list[str] = []
    for target in lock_seed_targets:
        seed = place_component(
            adapter,
            "pd-vn-guide-lock-screw",
            target,
            [0.0, 180.0, 0.0],
            ROT_Y_180,
            ground=False,
            label=f"guide-lock-screw lock seed (x{target[0]:+.0f} y{target[1]:.0f})",
        )
        _lock_to_platen(
            seed, f"lock screw seed x{target[0]:+.0f} y{target[1]:.0f}"
        )
        lock_seeds.append(seed)
    lock_instances = grid_component_pattern(
        adapter,
        lock_seeds,
        axis1="x",
        spacing1_mm=LOCK_STATION_X[1] - LOCK_STATION_X[0],
        instances1=2,
        axis2="y",
        spacing2_mm=max(target[1] for target in lock_targets) - lock_min_y,
        instances2=2,
        direction1=PatternDirection.FORWARD,
        direction2=PatternDirection.REVERSE,
        label="platen lock-screw grid",
    )
    assert_pattern_targets(
        adapter,
        lock_instances,
        [target for target in lock_targets if target not in lock_seed_targets],
        ROT_Y_180,
        "platen lock-screw grid",
    )

    # --- transgear hanger (behind the bar) ------------------------------------
    # The hanger is structure: every part fixed at its contract station. The
    # arm stands on the pivot spacer and swings on the shoulder screw; at the
    # latched pose its frame is (U, N) from the pivot P.
    arm_rows = rot_z_rows(ARM_ANGLE_DEG)
    place_component(
        adapter,
        "pd-transgear-pivot-spacer",
        [PIVOT_XY[0], PIVOT_XY[1], SPACER_Z0],
        [0.0, 0.0, 0.0],
        IDENTITY,
    )
    arm = place_component(
        adapter,
        "pd-transgear-arm",
        [PIVOT_XY[0], PIVOT_XY[1], ARM_Z0],
        [0.0, 0.0, ARM_ANGLE_DEG],
        arm_rows,
    )
    # Rx(+90): the shoulder runs to -Z, bottoming on the bar's back face.
    place_component(
        adapter,
        "pd-vn-transgear-pivot-screw",
        [PIVOT_XY[0], PIVOT_XY[1], PIVOT_SCREW_Z0],
        [90.0, 0.0, 0.0],
        ROT_X_POS90,
    )
    # MHA-PD-VN-63 (identity: +Z axial) in the arm's spot face, under the head.
    place_component(
        adapter,
        "pd-vn-transgear-pivot-spring",
        [PIVOT_XY[0], PIVOT_XY[1], PIVOT_SPRING_Z0],
        [0.0, 0.0, 0.0],
        IDENTITY,
    )
    plate_origin = [KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1], PLATE_Z0]
    # The arm, plate and dowels are static: the plate is fixed at its exact
    # pose, and the face readback below proves its seat and both dowel
    # sockets register on the arm's.
    arm_plate = place_component(
        adapter, "pd-transgear-arm-plate", plate_origin,
        [0.0, 0.0, ARM_ANGLE_DEG], arm_rows,
    )
    _assert_arm_plate_registered(adapter, arm, arm_plate)
    # MHA-PD-28 pressed in the plate's ream at K and reamed with it before the
    # plate goes on the arm, so it is static with the plate (Rx+90: local +Y
    # rearward, its hub face forward on the thrust ring, its shoulder on face A).
    place_component(
        adapter,
        "pd-transgear-knob-bush",
        [KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1], KNOB_BUSH_Z0],
        [90.0, 0.0, 0.0],
        ROT_X_POS90,
        label="MHA-PD-28 knob bush (shoulder on the plate's face A)",
    )
    for x, y in LOCATING_PIN_XY:
        place_component(
            adapter, "pd-vn-transgear-arm-plate-locating-pin", [x, y, LOCATING_PIN_Z0],
            [-90.0, 0.0, 0.0], ROT_X_NEG90,
        )
    for k, (x, y) in enumerate(PLATE_SCREW_XY, start=1):
        place_component(
            adapter,
            "pd-vn-transgear-arm-plate-screw",
            [x, y, PLATE_SCREW_Z0],
            [90.0, 0.0, 0.0],
            ROT_X_POS90,
            label=f"transgear-arm-plate-screw #{k} (station {ARM.PLATE_TAP_STATIONS[k - 1]})",
        )
    place_component(
        adapter,
        "pd-vn-transgear-latch-pin",
        list(LATCH_PIN_POS),
        [0.0, 0.0, ARM_ANGLE_DEG - 90.0],
        rot_z_rows(ARM_ANGLE_DEG - 90.0),
    )
    # Latch hook MHA-PD-14 behind the bar: the one-piece hook by translation,
    # its base on the bar's back face, its two screws through the base into
    # the bar's taps.
    place_component(
        adapter,
        "pd-latch-hook",
        LATCH_HOOK_POS,
        [0.0, 0.0, 0.0],
        IDENTITY,
        label="latch-hook (spring latch of the swing cluster)",
    )
    for x, y, z in HOOK_BRACKET_SCREW_POS:
        screw = place_component(
            adapter,
            "sh-vn-fillister-screw-90280a108",
            [x, y, z],
            [90.0, 0.0, 0.0],
            ROT_X_POS90,
            label=f"latch-hook-bracket-screw (x{x:.1f})",
        )
        apply_component_color(adapter, screw, POLISHED_STEEL)
    log(
        f"latch hook x {HOOK.BBOX_X[0]:.2f}..{HOOK.BBOX_X[1]:.2f},"
        f" y {HOOK.BBOX_Y[0]:.2f}..{HOOK.BBOX_Y[1]:.2f},"
        f" z {HOOK.BBOX_Z[0]:.2f}..{HOOK.BBOX_Z[1]:.2f}"
        f" (base on the bar's back face, ear x {HOOK.X_B - HOOK.SHEET_T:.2f}"
        f"..{HOOK.X_B:.2f}, pin hole at x {HOOK.PIN_HOLE_XY[0]:.2f}"
        f" y {HOOK.PIN_HOLE_XY[1]:.2f})"
    )

    # --- disc cluster on the pin S ----------------------------------------------
    # Ry(180): the pin's stations run from its head seat on the arm's rear face
    # to -Z, its shank pressed through the arm's reamed bore.
    running_pin = place_component(
        adapter,
        "pd-transgear-pin",
        [STUD_XY[0], STUD_XY[1], PIN_Z0],
        [0.0, 180.0, 0.0],
        ROT_Y_180,
    )
    # Ry(180): the rear bushing's arm face on the arm's front face, its sleeve
    # face REAR_BUSHING.LENGTH forward (printed, model at nominal).
    place_component(
        adapter,
        "pd-transgear-rear-bushing",
        [STUD_XY[0], STUD_XY[1], REAR_BUSHING_Z0],
        [0.0, 180.0, 0.0],
        ROT_Y_180,
    )
    # 150T 48DP PA20 reducer disc (free revolute, gear-mated to knob shaft 15T).
    # Identity spin places a tooth along S -> K (MESH_ANGLE is a multiple of 2.4 deg).
    disc = place_component(
        adapter,
        "pd-rack-pinion",
        [STUD_XY[0], STUD_XY[1], DISC_Z0],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label=f"rack-pinion ({DISC_TEETH}T reducer disc)",
    )
    _sprocket_revolute(adapter, disc, "reducer disc")
    # Shifted 12T 32DP PA20 feed sleeve (Ry180, teeth forward, meshes teeth-down
    # rack), hub, the hub's set screw and three disc screws lock-mate to the disc.
    feed = place_component(
        adapter,
        "pd-transgear-feed-pinion",
        [STUD_XY[0], STUD_XY[1], FEED_Z0],
        [0.0, 180.0, 0.0],
        ROT_Y_180,
        ground=False,
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{feed}", "PLANE"),
        named_ref(f"Front Plane@{disc}", "PLANE"),
        label="feed pinion locked to the disc",
    )
    hub = place_component(
        adapter,
        "pd-transgear-disc-hub",
        [STUD_XY[0], STUD_XY[1], DISC_Z0],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{hub}", "PLANE"),
        named_ref(f"Front Plane@{disc}", "PLANE"),
        label="disc hub locked to the disc",
    )
    # The MHA-PD-VN-73 set screw in the hub's -Y tap (Rx(180): cup on the
    # sleeve's flat, socket outward along -Y), locked to the hub.
    hub_set_screw = place_component(
        adapter,
        "pd-vn-transgear-hub-set-screw",
        list(HUB_SET_SCREW_ORIGIN),
        [180.0, 0.0, 0.0],
        HUB_SET_SCREW_ROT,
        ground=False,
        label="transgear-hub-set-screw (-Y tap, cup on the feed sleeve flat)",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{hub_set_screw}", "PLANE"),
        named_ref(f"Front Plane@{hub}", "PLANE"),
        label="hub set screw locked to the disc hub",
    )
    # Rx(-90): heads on the flange's front face, shanks to +Z through the disc.
    for index, (angle, (x, y)) in enumerate(
        zip(
            DISC_HUB_GEOM.SCREW_ANGLES_DEG,
            DISC_SCREW_XY,
            strict=True,
        ),
        start=1,
    ):
        disc_screw = place_component(
            adapter,
            "sh-vn-fillister-screw-91794a055",
            [x, y, DISC_SCREW_Z0],
            [-90.0, 0.0, 0.0],
            ROT_X_NEG90,
            ground=False,
            label=f"transgear-disc-screw ({angle:.0f} deg)",
        )
        if disc_screw != f"sh-vn-fillister-screw-91794a055-{index}":
            raise RuntimeError(
                f"disc screw at {angle:.0f} deg is {disc_screw!r}: expected "
                f"sh-vn-fillister-screw-91794a055-{index}"
            )
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{disc_screw}", "PLANE"),
            named_ref(f"Front Plane@{disc}", "PLANE"),
            label=f"disc screw at {angle:.0f} deg locked to the disc",
        )
    # Ry(180): the MHA-PD-30 washer's rear face on the sleeve's nose; the
    # MHA-PD-29 nut's rear face FLOAT_MODEL in front of the washer, its
    # spanner holes on machine -/+X; both revolved about the pin's axis.
    place_component(
        adapter,
        "pd-transgear-thrust-washer",
        [STUD_XY[0], STUD_XY[1], WASHER_Z0],
        [0.0, 180.0, 0.0],
        ROT_Y_180,
    )
    place_component(
        adapter,
        "pd-transgear-front-nut",
        [STUD_XY[0], STUD_XY[1], NUT_Z0],
        [0.0, 180.0, 0.0],
        ROT_Y_180,
    )
    # The second MHA-PD-VN-73 in the nut's +Y tap, its cup in the tail's spot,
    # socket up (identity): fixed with the nut it locks.
    place_component(
        adapter,
        "pd-vn-transgear-hub-set-screw",
        list(NUT_SET_SCREW_ORIGIN),
        [0.0, 0.0, 0.0],
        NUT_SET_SCREW_ROT,
        label="transgear-hub-set-screw (nut +Y tap, cup in the tail's spot)",
    )

    # --- knob stack on K ---------------------------------------------------------
    # Mounted knob removable: swapping wheels changes the platen ratio.
    # Its one free spin is coupled to the crank by the belt/chain feature.
    # The native chain is a visual pose, not roller-seat certification.
    # Mounted wheel, collar and both dowels follow the integral shaft's D-clock.
    # Inserted before the crank wheel and spare T18: first transgear-removable.
    knob_wheel = place_component(
        adapter,
        "pd-transgear-removable",
        [KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1], REMOVABLE_Z0],
        [0.0, 0.0, THIRD_PHASE_DEG],
        KNOB_FRONT_STACK_ROT,
        configuration=REMOVABLE.KNOB_CONFIG,
        ground=False,
        label=f"transgear-removable (mounted knob {REMOVABLE.KNOB_CONFIG})",
    )
    _sprocket_revolute(adapter, knob_wheel, "knob chain wheel")
    # The drive collar carries the knob wheel the way the machine does: coaxial, its
    # front face on the wheel's RearFace, clocked so its drive pins ride the
    # wheel's pin holes. The complete front stack keeps the wheel's single
    # free spin and the integral shaft's actual tooth phase.
    collar = place_component(
        adapter,
        "pd-transgear-drive-collar",
        [KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1], KNOB_COLLAR_Z0],
        [0.0, 0.0, THIRD_PHASE_DEG],
        KNOB_FRONT_STACK_ROT,
        ground=False,
    )
    collar_o = component_origin(adapter, collar)
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{collar}", "AXIS"),
        named_ref(f"Axis1@{knob_wheel}", "AXIS"),
        label="drive collar coaxial with the mounted knob wheel",
        verify=(collar, collar_o),
    )
    # Nominal collar seats on F (below), leaving the fit-up facing allowance as
    # air between the wheel rear and collar front.
    if KNOB_COLLAR_FRONT_GAP > 1e-9:
        distance_driver(
            adapter,
            named_ref(f"Front Plane@{collar}", "PLANE"),
            named_ref(f"RearFace@{knob_wheel}", "PLANE"),
            KNOB_COLLAR_FRONT_GAP,
            label="drive collar front behind the knob wheel rear face",
            verify=(collar, collar_o),
        )
    else:
        coincident_mate(
            adapter,
            named_ref(f"Front Plane@{collar}", "PLANE"),
            named_ref(f"RearFace@{knob_wheel}", "PLANE"),
            label="drive collar front face on the knob wheel rear face",
            verify=(collar, collar_o),
        )
    # Collar origin lies on the spin axis, so use a drive-pin witness to
    # disambiguate the two parallel solutions.
    parallel_mate(
        adapter,
        named_ref(f"Right Plane@{collar}", "PLANE"),
        named_ref(f"Right Plane@{knob_wheel}", "PLANE"),
        label="drive collar pins clocked into the knob wheel pin holes",
        verify=(collar, collar_o),
        witness_local=[0.0, COLLAR.PIN_CIRCLE_RADIUS, 0.0],
    )

    def _lock_to_collar(name: str, label: str) -> None:
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{name}", "PLANE"),
            named_ref(f"Front Plane@{collar}", "PLANE"),
            label=f"knob stack: {label} locked to the drive collar",
        )

    # The two MHA-SH-VN-60 dowels pressed through the collar (Rx-90: rounded ends
    # forward in the knob wheel's pin holes), +Y first.
    for k, (x, y) in enumerate(KNOB_DRIVE_PIN_XY, start=1):
        knob_pin = place_component(
            adapter,
            "sh-vn-sprocket-drive-pin",
            [x, y, KNOB_DRIVE_PIN_Z0],
            euler_from_rows(KNOB_DRIVE_PIN_ROT),
            KNOB_DRIVE_PIN_ROT,
            ground=False,
            label=f"MHA-SH-VN-60 knob drive pin #{k} (y{y:.1f})",
        )
        _lock_to_collar(knob_pin, f"drive pin #{k}")
    # Knob shaft MHA-PD-08 on its datum F (the 15T's front face), spun so a gap
    # of its 15T faces the disc's tooth on the S -> K line; the collar pressed
    # on its knurl (owner ruling 2026-11-29, #3902).
    knob_shaft = place_component(
        adapter,
        "pd-transgear-knob-shaft",
        [KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1], KNOB_SHAFT_Z0],
        [0.0, 0.0, THIRD_PHASE_DEG],
        rot_z_rows(THIRD_PHASE_DEG),
        ground=False,
    )
    shaft_o = component_origin(adapter, knob_shaft)
    coincident_mate(
        adapter, named_ref(f"Axis1@{knob_shaft}", "AXIS"),
        named_ref(f"Axis1@{collar}", "AXIS"),
        label="integral knob knurl coaxial with the pressed collar",
        verify=(knob_shaft, shaft_o),
    )
    # F on the arm chain: the collar's rear reacts on it.
    coincident_mate(
        adapter, named_ref(f"Front Plane@{knob_shaft}", "PLANE"),
        named_ref(f"RearFace@{collar}", "PLANE"),
        label="actual collar rear reaction face on gear front F",
        verify=(knob_shaft, shaft_o),
    )
    parallel_mate(
        adapter, named_ref(f"Right Plane@{knob_shaft}", "PLANE"),
        named_ref(f"Right Plane@{collar}", "PLANE"),
        label="knob shaft clocked to the pressed collar (the press sets any clock)",
        verify=(knob_shaft, shaft_o), witness_local=[0.0, -1.0, 0.0],
    )
    _assert_knob_collar_capture(adapter, collar, knob_shaft, knob_wheel)

    def _lock_to_shaft(name: str, label: str) -> None:
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{name}", "PLANE"),
            named_ref(f"Front Plane@{knob_shaft}", "PLANE"),
            label=f"knob stack: {label} locked to the knob shaft",
        )

    # Knurled thumbnut outermost on the 1/4-20 stud, seated on the collar pilot
    # so the knob wheel floats free (ch23 p. 58/59; R9-70). Rx(-90): +Y -> -Z.
    thumbnut = place_component(
        adapter,
        "pd-transgear-thumbnut",
        [KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1], THUMBNUT_Z0],
        [-90.0, 0.0, 0.0],
        ROT_X_NEG90,
        ground=False,
        label="transgear-thumbnut (seated on collar pilot, retains the knob wheel)",
    )
    _lock_to_shaft(thumbnut, "thumbnut")
    log(
        f"thumbnut z {THUMBNUT_FRONT_Z:.2f}..{THUMBNUT_Z0:.2f} (seat on the pilot,"
        f" {THUMBNUT_AIR:.2f} proud of the knob wheel face {REMOVABLE_Z0});"
        f" shaft front {KNOB_SHAFT_FRONT_Z:.2f}"
        f" ({KNOB_SHAFT_FRONT_Z - THUMBNUT_FRONT_Z:+.2f} inside the nut rim,"
        f" engagement {THUMBNUT_ENGAGEMENT:.2f}); tap {THUMBNUT_THREAD}; front-most"
        f" furniture near the knob axis: chain plates to z"
        f" {CHAIN_MID_Z - CHAIN_PIN_HALF_LEN:.2f} (radial gap to the head"
        f" {_chain_inner_wrap_r - THUMBNUT_HEAD_DIA / 2.0:.1f})"
    )
    # Behind the 15T (Rx+90): the thrust ring to the bush's hub face, the knob
    # cup on the journal's rear end, and the MHA-PD-VN-71 screw through the
    # cup's web into the journal's rear tap (head +Y rearward, shank forward).
    ring = place_component(
        adapter,
        "pd-transgear-knob-thrust-ring",
        [KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1], KNOB_RING_Z0],
        [90.0, 0.0, 0.0],
        ROT_X_POS90,
        ground=False,
    )
    _lock_to_shaft(ring, "thrust ring")
    cup = place_component(
        adapter,
        "pd-transgear-knob-cup",
        [KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1], KNOB_CUP_Z0],
        [90.0, 0.0, 0.0],
        ROT_X_POS90,
        ground=False,
    )
    _lock_to_shaft(cup, "knob cup")
    cup_screw = place_component(
        adapter,
        "pd-vn-transgear-knob-cup-screw",
        [KNOB_SHAFT_XY[0], KNOB_SHAFT_XY[1], KNOB_CUP_SCREW_Z0],
        [90.0, 0.0, 0.0],
        ROT_X_POS90,
        ground=False,
        label=f"MHA-PD-VN-71 cup screw ({KNOB_CUP_SCREW_ENGAGED:.3f} in the tap)",
    )
    _lock_to_shaft(cup_screw, "cup screw")
    # Crank-end removable (from drive-train crankshaft, hosted here so the chain
    # wraps both sprockets locally). Placed at machine crank centre
    # -CHAIN_CRANK_CENTRE (canonical lower crank axis at CHAIN_MID_Z, pinned by
    # _assert_chain_layout), pin holes on +/-Y; free to spin as the sole input DOF.
    crank_wheel = place_component(
        adapter,
        "pd-transgear-removable",
        [-CHAIN_CRANK_CENTRE[0], CHAIN_CRANK_CENTRE[1], REMOVABLE_Z0],
        [0.0, 0.0, 0.0],
        IDENTITY,
        configuration=REMOVABLE.CRANK_CONFIG,
        ground=False,
        label=f"transgear-removable (crank chain wheel {REMOVABLE.CRANK_CONFIG})",
    )
    _sprocket_revolute(adapter, crank_wheel, "crank chain wheel")
    # The roller chain looping both removables (_assert_chain_layout pins the
    # _chain.py anchors to KNOB_SHAFT_XY / the drive-train crank).
    shown = _shown_planes(adapter)
    _insert_roller_chain(adapter)
    hide_generated_planes(adapter, shown, "roller chain pattern")

    # --- operational coupling (every stage a real mate) ------------------------
    # (1) Belt/Chain assembly feature couples crank and knob wheels in the same
    # rotation sense using effective diameters N * p / pi (not physical pitch
    # diameters p / sin(pi/N), which are nonlinear in tooth count). Members are
    # Axis1 datum axes rather than faces because face members bake the face OD
    # into EngageBelt and ignore typed diameters (probed live 2026-07-06).
    # CreateBeltPart stays off since the chain component pattern above provides
    # the visual.
    from solidworks_mcp.adapters.base import BeltChainParameters

    shown = _shown_planes(adapter)
    check(
        f"chain coupling {REMOVABLE.CRANK_CONFIG}<->{REMOVABLE.KNOB_CONFIG}"
        f" (belt/chain feature, {REMOVABLE.CRANK_TEETH}:{REMOVABLE.KNOB_TEETH} teeth)",
        adapter.insert_belt_chain(
            BeltChainParameters(
                pulley_components=[crank_wheel, knob_wheel],
                pulley_diameters=[
                    CHAIN_PULLEY_DIA[REMOVABLE.CRANK_CONFIG],
                    CHAIN_PULLEY_DIA[REMOVABLE.KNOB_CONFIG],
                ],
                pulley_member_axes=[f"Axis1@{crank_wheel}", f"Axis1@{knob_wheel}"],
                location_plane="Front Plane",
                engage_belt=True,
                create_belt_part=False,
                blank_sketch=True,
            )
        ),
    )
    hide_generated_planes(adapter, shown, "belt/chain coupling")
    # (2) GEAR mate: integral knob pinion drives the reducer disc.
    gear_mate(
        adapter,
        named_ref(f"Axis1@{knob_shaft}", "AXIS"),
        named_ref(f"Axis1@{disc}", "AXIS"),
        [THIRD_TEETH, DISC_TEETH],
        label=f"knob shaft {THIRD_TEETH}T : disc {DISC_TEETH}T ({DISC_DP:g}DP)",
    )
    # (3) RACK-PINION mate: feed pinion drives rack along rack's pitch-line Axis1
    # at pi * FEED_PD per rev (unaffected by profile shift). Sense calibrated
    # against verify:kinematics (2026-07-07 field report): Ry180 insertion of
    # the round-10 feed sleeve reverses Axis1@feed, so flip=False yields the
    # physical feed direction (run 20261001T062924323Z). Adjust flip here if
    # kinematics ever fails on sign; do not alter FEED_SIGN in the probe.
    rack_pinion_mate(
        adapter,
        named_ref(f"Axis1@{rack}", "AXIS"),
        named_ref(f"Axis1@{feed}", "AXIS"),
        rack_travel_per_revolution=math.pi * FEED_PD,
        flip=False,
        label="platen feed (feed pinion on the rack)",
    )
    # (4) Crank spin is the freed operational DOF: recorded to the DOF manifest
    # without authoring a mate, pinning the live Right-plane dihedral like
    # drive-train's crank_angle.
    crank_wheel_o = component_origin(adapter, crank_wheel)
    crank_wheel_transform = component_transform(adapter, crank_wheel)
    crank_dihedral = math.degrees(
        math.acos(max(-1.0, min(1.0, crank_wheel_transform[0])))
    )
    angle_driver(
        adapter,
        named_ref(f"Right Plane@{crank_wheel}", "PLANE"),
        named_ref("Right Plane", "PLANE"),
        crank_dihedral,
        label=f"crank spin PARK driver (freed in default build; a={crank_dihedral:.2f})",
        verify=(crank_wheel, crank_wheel_o),
        free_dof_key="crank_spin",
    )

    # Spare T18 removable: the swap chain wheel resting loose on the base, west
    # of the platen (a flat sibling of the mounted knob wheel above).
    place_component(
        adapter,
        "pd-transgear-removable",
        list(SPARE_GEAR_POS),
        [-90.0, 0.0, 0.0],
        ROT_X_NEG90,
        configuration="T18",
        label="transgear-removable (spare T18)",
    )

    # Verify one free operational DOF on the specific crank_wheel instance
    # (not the shared pd-transgear-removable stem, which knob and spare wheels
    # also use; codex #189).
    assert_free_dof_necessity(adapter, 1, required_instances=(crank_wheel,))
    write_dof_manifest(ASM_NAME)
    _assert_native_rack_operating_pose(adapter, rack_operating_domain, rack, running_pin)
    check_no_interference(
        adapter,
        allowed_pairs=ALLOWED_PAIRS,
        chain_mounts=mounted_wheels(),
    )
    # K's DRO setting from S, for MHA-PD-00's VIEW K (hidden sketch only).
    _author_knob_setting_reference(adapter)
    # The cluster's set nut gap, for MHA-PD-00's VIEW E (hidden sketch only).
    _author_cluster_float_reference(adapter)
    # MHA-PD-00's setting details F-L (hidden sketches only).
    _author_setting_details(adapter)
    # Machine coords put the output/paper side at -Z, so native Front renders
    # the machine back. Re-base standard views (matching the top assembly) so
    # saved docs and _front renders show the machine front; geometry untouched.
    remap_front_to_machine_front(adapter)
    # Title-block identity for the assembly drawing (draw_pd_paper_drive_assembly.py):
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
    # at 1:3 references Default Simplified.
    author_in_drawing_configurations(
        adapter,
        ASM_NAME,
        lambda configuration: create_paper_drive_explode(adapter, configuration),
    )
    outputs = save_assembly_and_images(adapter, ASM_NAME)
    # Saving authors the drawing configurations and rebuilds the pattern.
    # Re-read native references afterwards; the parent gate additionally reopens.
    _chain_reference_names(adapter.currentModel)
    return outputs


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Create the native fourteen-sheet drive-train assembly drawing package (MHA-DT-00).

The released ``dt-drive-train.SLDASM`` stays authoritative and byte-for-byte
unchanged. This recipe consumes the builder-owned ``DRIVE_TRAIN_EXPLODED``
presentation (``_drive_train_explode``) and reads every count, identity and
position it prints from the opened model; nothing pending on a sibling branch
(crank hub, lever pin, pinion tooth count, bracket placement) is typed here.

Sheet numbers are fixed; cross-references come from the ``*_SHEET`` constants.
One physical BOM family combines the swing-stop and spring-foot screws; native
occurrence references retain their distinct installation and explode roles.
Fit-up steps give the measured acceptance and the cut that answers it.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from fractions import Fraction
import hashlib
from itertools import combinations
import math
from pathlib import Path
import re
import sys
import textwrap
from typing import Any, Callable, Iterator, Literal, NamedTuple, Sequence

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    dimension_name,
    place_view,
    view_name,
)

from _assembly_contract import assembly_contract
from _check import check
from _com import _early_bound
from _component_order import by_name
from _component_references import component_reference_names
import _config
from _drawing_balloons import (
    BalloonLanding,
    _anchor_model_points,
    _spread_balloons,
    _stems_matching,
    _view_component_leaves,
    add_component_bom_balloons,
    assert_balloon_landings,
    balloon_item_resolved,
    set_drawing_view_instance_visibility,
)
from _drawing_common import (
    _SW_SHADED_EDGES,
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    set_high_quality_shaded_with_edges,
)
from _drawing_annotation_extent import leader_segments_of
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision
from _drawing_hidden_sketches import _show_base_view_sketches
from _drawing_leader_notes import add_leader_note
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DRAWING_TEMPLATES, DrawingLayout
from _drawing_sheets import create_blank_drawing_sheets
from _drawing_tables import insert_bom_table
from _drawing_view_configuration import (
    SIMPLIFIED_VIEW_CONFIGURATION,
    ViewRole,
    apply_view_configuration,
    assert_full_detail_view,
    set_view_exploded_state,
    view_configuration,
)
from _drawing_view_display import set_hidden_lines_removed
from _dt_drive_train_balloon_anchors import DRIVE_TRAIN_BALLOON_ANCHORS
from _general_table import (
    NOTE_ANCHOR_PASSES,
    NOTE_ANCHOR_SETTLE,
    NOTE_FIELD_INSET,
    NOTE_LINE_PITCH,
    add_note_block,
    anchor_note,
    insert_general_table,
    note_extent,
)
from _layout_geometry import LeaderSegment, find_leader_leader_crossings
from _machinist_review_mode import MachinistReviewMode
import _seat_forensics
from _session import run_build
from _simplified_names import simplified_name
from _assembly_as_required import AS_REQUIRED
import _telemetry
from ch_channel_assembly_steps import NORTH_BRACKET_SET_KEY, RODS_PINNED_REF
from ch_pivot_bracket_spec import FOOT_W as BRACKET_FOOT_W
from channel_frame_geom import CAM_SHAFT_XY, ROCKER_PIVOT_XY
import cone_line
from cone_stack_end_play import STACK_FEELER_RANGE
import cylinder_bank_layout as bank
from dt_arbor_pedestal_spec import FOOT_WIDTH as PEDESTAL_FOOT_WIDTH
import dt_cylinder_bank_setting_spec as bank_settings
from dt_cone_gear_spec import CONE_TEETH, ROUND_BORE_TEETH
import dt_drive_train_acceptance_assembly_sheet as acceptance_sheet
from dt_drive_train_acceptance_assembly_sheet import (
    FLUSH_SET_TEXT,
    STRAP_PIN_DEPTH_TEXT,
)
from dt_cone_swing_platform_spec import POST_MOUNT_ENGAGEMENT_ASSEMBLY_FACT
import dt_crank_drive_gear_spec as gear64
import dt_crank_handle_pivot_screw_spec as handle_screw
from dt_crank_hub_notes import (
    CROSS_HOLE_DRILL as HUB_CROSS_HOLE_DRILL,
    CROSS_HOLE_TAPER as HUB_CROSS_HOLE_TAPER,
    FRONT_FACE_DATUM as HUB_FRONT_FACE_DATUM,
)
import dt_crank_pinion_spec as pinion
from dt_crank_pinion_spec import SEAT_FEELER_MM as PINION_SEAT_FEELER
from dt_cylinder_end_disc_spec import WASHER_THICK as BANK_WASHER_THICK
import dt_cylinder_gear_spec as drum
import dt_feeler_leaves
import dt_drum_station_setting_spec as drum_station_setting
from dt_pinion_lever_pin_spec import (
    LEVER_NUMBER,
    LEVER_PIN_SET_NAME,
    LEVER_PIN_SET_STEP_KEY,
    LIFT_ROD_NUMBER,
    PIN_NUMBER as LEVER_PIN_NUMBER,
)
from dt_drive_train_assembly_sheet import (
    FEELER_PLACES,
    LEVER_PIN_HOLE_DRILL,
    T120_DAYLIGHT_CHECK,
    T120_DAYLIGHT_REMEDY,
    inch_ceil_mm,
    inch_floor_mm,
    inch_text,
    inch_window,
)
from dt_drive_train_assembly_spec import (
    CLUSTERS,
    COMPONENT_IDENTITIES,
    EXPLODED_VIEW_NAME,
    FOOT_SCREW_SELECTOR,
    PENDING_STEMS,
    SOURCE_CONFIGURATION,
    SWING_STOP_SCREW_SELECTOR,
    Cluster,
    Instance,
    component_stem,
    instance_selector,
    unclassified_stems,
)
import dt_drive_train_steps as steps
import dt_pinion_cam_geometry as cam_geometry
from dt_pinion_arbor_collar_spec import PIN_END_DEPTH_SPREAD_TEXT as COLLAR_PIN_DEPTH_SPREAD
from dt_pinion_arbor_geometry import (
    BACK_CAP_SAG as ARBOR_BACK_CAP_SAG,
    HEAD_CAP_SAG as ARBOR_HEAD_CAP_SAG,
    HEAD_FRONT_Z as ARBOR_HEAD_FRONT_Z,
    HEAD_REAR_Z as ARBOR_HEAD_REAR_Z,
)
import fr_frame_assembly_steps
import fr_harmonic_base_spec as base
import pinion_rig_fitup as FITUP
from pinion_rig_park_geometry import APINION_X
import pinion_rig_tip_gap as TIP_GAP
import rocker_bank_layout as rockers
import dt_vn_cone_lock_knob_spec as lock_knob
import dt_vn_cone_pivot_screw_spec as pivot_screw
import dt_vn_cone_pivot_shim_spec as pivot_shim
import dt_vn_post_mount_screw_spec as post_screw

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_drive_train_assembly"]
ARTIFACT_STEM = SPEC.artifact_stem
SOURCE = SPEC.source
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
SLDDRW = OUTPUTS.slddrw
PDF = OUTPUTS.pdf
PNG = OUTPUTS.png
DRAWING_NUMBER = "MHA-DT-00"
# The package's sheets, TOL_* rows and model-owned settings print decimal inch
# (#290; the contract's drawing_unit).
UNIT = assembly_contract("dt-drive-train").drawing_unit
# swUserPreferenceToggle_e.swViewDisplayHideAllTypes = 198: read by reflection
# from the installed SOLIDWORKS 3DEXPERIENCE R2026x
# SolidWorks.Interop.swconst.dll (2026-09-23), matching the API help's "Hide or
# Show All Types" example. Applied with IModelDocExtension::
# SetUserPreferenceToggle(.., swDetailingNoOptionSpecified), as the API help's
# View > Hide/Show table lists it.
VIEW_DISPLAY_HIDE_ALL_TYPES = 198

SHEET_NAMES = (
    "ASSEMBLED VIEWS",
    "BILL OF MATERIALS",
    "CYLINDER BANK EXPLODED",
    "CONE SET EXPLODED",
    "CRANK EXPLODED",
    "ALIGNMENT PINION RIG EXPLODED",
    "ASSEMBLY SEQUENCE + SAVED POSE",
    "ASSEMBLY SEQUENCE CONT. - CONE SET + CRANK",
    "ASSEMBLY SEQUENCE CONT. - CRANK + CYLINDER BANK",
    "ASSEMBLY SEQUENCE CONT. - CYLINDER BANK + PINION RIG",
    "ASSEMBLY SEQUENCE CONT. - PINION RIG",
    "ASSEMBLY SEQUENCE CONT. - PINION RIG + CONE SET ON THE BASE",
    "FULL-DETAIL SIDE VIEW",
    "FUNCTIONAL CHECKS",
    "CYLINDER BANK + MHA-DT-01 STATION SETTINGS",
    "SETTING TABLES + CONE STATIONS",
    "SETTING TABLE CONT. - FITS AND ACCEPTANCES",
)
SHEET_LAYOUTS = {name: DrawingLayout.LANDSCAPE for name in SHEET_NAMES}
if SPEC.layout is not DrawingLayout.LANDSCAPE:
    raise AssertionError("the drive-train package primary sheet must remain landscape")
# Which sheet shows which cluster; the BOM sheet and captions cite these.
CLUSTER_SHEETS: dict[Cluster, int] = {
    "cylinder-bank": 3,
    "cone-set": 4,
    "crank": 5,
    "pinion-rig": 6,
}
CLUSTER_TITLES: dict[Cluster, str] = {
    "cylinder-bank": "CYLINDER BANK",
    "cone-set": "CONE SET AND SWING PLATFORM",
    "crank": "CRANK",
    "pinion-rig": "ALIGNMENT PINION RIG",
}
# #743 grew steps 8-9 past the sequence sheet's right field, so the bank
# sequence has its own sheet (Main, B1 re-ruling 2026-09-26). A blank line
# between numbered steps (user, 2026-10-23: "add line breaks bw steps; add
# extra sheets as needed").  The rubric sample review of v47 split every step
# into one-thing sub-steps (rule 22), so a field may end inside a step, at a
# lettered sub-step, and its pointer names that sub-step.  The numbered steps
# read in sheet order: 1-2 on sheet 7, 3-6 on sheet 8 (MHA-PD-00 cites 4 and
# 5 there), 7-23 on 9-12 (split at the sub-steps below); the checks follow the
# full-detail view (gate review of 042726e87: the steps jumped 6 -> 11 -> 7 ->
# 8 -> 11).  #2470's two-cure tip bonds outgrew sheet 7, which held 1-5, so
# sheet 8 was added rather than shrinking sheet 7's view (rule 15; Codjiflo
# review of PR #2531).  #2367's paper covers and #2383's dry-fitted drum stop
# outgrew sheets 9-11 the same way, so sheet 12 carries the rig's last steps
# and the cone set on the base.
SEQUENCE_SHEET = 7
CRANK_SHEET = 8
BANK_SHEET = 9
FIT_SHEET = 10
CONTINUATION_SHEET = 11
CONE_BASE_SHEET = 12
# Every view at 1:2 or smaller prints the teeth/thread-free "Default
# Simplified" configuration (the policy in _drawing_view_configuration); the
# user asked for the ENTIRE drive train at 1:2 or larger with every modeled
# tooth and thread, so sheet 13 carries it.
FULL_DETAIL_SHEET = 13
CHECKS_SHEET = 14
# The saved pose and free motions print under the cone set sequence's
# continuation on sheet 7 (DT-00 machinist round 1: sheet 14's fields are
# full with the checks), and sheet 1's heading points there.
SAVED_POSE_SHEET = SEQUENCE_SHEET
# Step 9D sets the spring gap beside MHA-DT-VN-68 on sheet 15's Detail A.
BANK_SETTINGS_SHEET = 15
# The DRO targets, feeler stacks and the cone station table: the sheet the
# steps and checks read their numbers from.
SETTING_SHEET = 16
# Every other measurable fit and acceptance the steps and checks make (end
# plays, stack, proud, flush and pin-depth limits, the spring-foot station,
# the tip gap) prints here as a setting-table row the step cites (R5
# machinist review, rule 22: they printed only inside step text).  Sheet 16
# has no room for them, and none is a single model dimension a setting view
# could carry.
ACCEPTANCE_SHEET = 17
# Owner ruling 2026-11-08 (Pedro): one labelled code key defines the cone-gear
# codes and GEAR 0-19 (code_key_text).  It is the sheet 16 station table,
# titled as the key, and every step sheet's first heading points to it, as
# sheet 16's table title does (Codjiflo on #3023: its rows use the codes).
CODE_KEY_HEADING = f"CODE KEY (SHEETS {SEQUENCE_SHEET}-{CHECKS_SHEET}, {ACCEPTANCE_SHEET})"
CODE_KEY_POINTER = f"(CODES: SHEET {SETTING_SHEET} KEY)"
BANK_SETTING_SCALE = (1.0, 1.0)
BANK_SPRING_DETAIL_SCALE = (4.0, 1.0)
# 12 mm left of its first seat (0.205): run 20261103T063712849Z's native
# outline audit put the bank's padded right edge (311.0) 5.2 mm into the drum
# station view's (305.7); the column left of the bank is empty.
BANK_SETTING_CENTER = (0.193, 0.195)
BANK_SPRING_DETAIL_CENTER = (0.105, 0.075)
BANK_SPRING_CROP_RADIUS_MM = 8.0
# The bank's settings are labelled on its views, each label naming its
# setting-table row on sheet 15 (rubric sample review of v47: the steps'
# equations needed a labelled sketch).  (text, top-left sheet point, model
# point in mm the leader tip lands on); the spring gap's sits beside Detail A.
# The layout audit boxes a leader note from its text to its tip, so the three
# bank labels stand side by side over the bank, each wholly on its own side
# of the next one's tip (round 1, stacked at one x, overlapped 99 x 47 mm):
# the mandrel label over the back pedestal, right of the Detail A circle's
# letter (x ~103 mm) and under the heading; the disc's left of the front
# pedestal (tip x ~263 mm); the front pedestal's right of it, clear of the
# drum station dimension text (x ~328 mm up).
BANK_SETTINGS_POINTER = f"TARGETS AND STACK LENGTH: SETTING TABLE, SHEET {SETTING_SHEET}."
BANK_SETTING_LABELS = (
    (
        "MANDREL AXIS AT EACH\nMHA-DT-02: DRO X (ROW 3)",
        (0.112, 0.247),
        (cone_line.X_DRUM, bank_settings.AXIS_Y, bank.BACK_STRAP_INNER_Z + 1.0),
    ),
    (
        "MHA-DT-26: MIC ITS\nTHICKNESS, W (ROW 2)",
        (0.200, 0.257),
        (cone_line.X_DRUM, bank_settings.AXIS_Y + 6.0, sum(bank.SOUTH_DISC_Z) / 2.0),
    ),
    (
        "FRONT MHA-DT-02\nINNER FACE:\nDRO Y (ROW 2)",
        (0.274, 0.257),
        (cone_line.X_DRUM, bank_settings.AXIS_Y + 8.0, bank.FRONT_STRAP_INNER_Z - 0.5),
    ),
)
BANK_SPRING_LABEL = (
    "GAP BESIDE MHA-DT-VN-68: FEELER (ROW 4, STEP 9D)",
    (0.145, 0.115),
    (cone_line.X_DRUM, bank_settings.AXIS_Y + 5.0, sum(bank.BANK_SPRING_Z) / 2.0),
)
# Sheet 14's bank and drum views are removed views of parts alone, so each is
# lettered with its scale and named by a viewing arrow on the sheet 1 FRONT
# view (drawing-guidelines rule 9; rubric sample round 2).  Both look from
# the FRONT view's LEFT (model +X, SolidWorks *Right): C runs high on the
# bank, D just under the arbor axis, 42 mm apart in the model (14 mm at 1:3)
# so the two letters clear the layout audit's 7.71 mm row pitch as separate
# blocks (round 3 failed merged-blocks at 8 mm).  Detail A is sheet 14's own
# letter; MHA-FR-05's print owns its VIEW B.
BANK_VIEW_LETTER = "C"
DRUM_VIEW_LETTER = "D"
# Rule 9 (rubric sample round 11): a view label prints its scale only where it
# differs from its sheet's; sheet 14 is at BANK_SETTING_SCALE, so only
# DETAIL A (4:1) carries one.
BANK_VIEW_CAPTION = f"VIEW {BANK_VIEW_LETTER} - CYLINDER BANK ONLY (ARROW: SHEET 1)"
DRUM_VIEW_CAPTION = (
    f"VIEW {DRUM_VIEW_LETTER} - MHA-DT-22 AND MHA-DT-01 ONLY\nPARTIAL (ARROW: SHEET 1)"
)
SHEET1_VIEW_ARROWS = (
    (BANK_VIEW_LETTER, bank_settings.AXIS_Y + 34.0),
    (DRUM_VIEW_LETTER, drum_station_setting.AXIS_Y - 8.0),
)
VIEW_LETTER_HEIGHT = 0.005
# The frame's inner left edge is at 12.4 mm; the FRONT view's outline starts
# near PROJECTED_GROUP_ORIGIN's 24 mm.
VIEW_ARROW_TEXT_X = 0.0145
VIEW_ARROW_MIN_RUN = 0.003
# MHA-DT-22 prints the drum station as a reference; its setting and band live
# on this sheet (dt_drum_station_setting_spec).  A 1:1 *Right view of the
# arbor and drum alone, circle-cropped from the head's front crown to a short
# run of the drum past its front end.  The 1:1 bank's native outline ends at
# x ~299 with its centre at 0.193 (311.0 at 0.205 in run 20261103T063712849Z)
# and the frame's inner edge is at 419.1 mm, so the circle takes that column,
# above the title block (top 65.5 mm).
DRUM_STATION_SETTING_SCALE = (1.0, 1.0)
DRUM_STATION_SETTING_CENTER = (0.364, 0.150)
DRUM_STATION_SETTING_STEMS = frozenset({"dt-pinion-arbor", "dt-alignment-pinion"})
DRUM_STATION_DRUM_RUN_MM = 8.0
DRUM_STATION_CROP_CLEAR_MM = 2.0
# Machine z of the head's front crown apex, in the pose the leg is built in.
DRUM_STATION_HEAD_TIP_Z = drum_station_setting.HEAD_REAR_FACE_Z + (
    ARBOR_HEAD_FRONT_Z - ARBOR_HEAD_CAP_SAG - ARBOR_HEAD_REAR_Z
)
DRUM_STATION_CROP_Z = (
    DRUM_STATION_HEAD_TIP_Z,
    drum_station_setting.DRUM_FRONT_END_Z + DRUM_STATION_DRUM_RUN_MM,
)
DRUM_STATION_CROP_CENTRE_Z = sum(DRUM_STATION_CROP_Z) / 2.0
DRUM_STATION_CROP_RADIUS_MM = (
    (DRUM_STATION_CROP_Z[1] - DRUM_STATION_CROP_Z[0]) / 2.0 + DRUM_STATION_CROP_CLEAR_MM
)
# The value and its three callout lines hang over the circle, as the spring
# detail's do: the text point stands 8 mm of air plus three 5.6 mm callout
# lines above the circle top, so the block clears the boundary even if it
# grows downward from that point.  Its x follows the leg's projected middle.
DRUM_STATION_TEXT_Y = (
    DRUM_STATION_SETTING_CENTER[1] + DRUM_STATION_CROP_RADIUS_MM / 1000.0 + 0.008 + 3 * 0.0056
)
# Sheet 14 reads back every setting spec's model-owned dimension the same way.
SETTING_SPECS = (drum_station_setting,)
SETTING_DIMENSIONS = {
    feature: names for spec in SETTING_SPECS for feature, names in spec.DRAWING_DIMENSIONS.items()
}
SETTING_PRECISION = {
    name: places
    for spec in SETTING_SPECS
    for dimensions in spec.DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
SETTING_CALLOUTS = {
    name: text for spec in SETTING_SPECS for name, text in spec.DIMENSION_CALLOUTS.items()
}
SETTING_BANDS = {
    name: band for spec in SETTING_SPECS for name, band in spec.DIMENSION_BANDS.items()
}

ASSEMBLED_SCALE = (1.0, 3.0)
ASSEMBLED_ISO_SCALE = (1.0, 3.0)
REFERENCE_ISO_SCALE = (1.0, 8.0)
# At 1:3 the bank and rig explodes filled about a fifth of their sheets (Fable
# review of baseline-5). The bank still filled a small fraction of its sheet at
# 1:2 (r9 Fable review), and at 2:3 its ~169 x 141 mm outline plus the balloon
# ring fit the 395 x 176 field. The inch cylinder gears grew it to 169.9 x
# 145.0 mm at 2:3 (0d454fa91), a 179.0 mm ring: 2:3 no longer fits, and
# stepping down to 1:2 would switch the view off 'Default' after its explode,
# which the fit refuses. So the bank is placed at 1:2: Default Simplified from
# the start, a ~127 x 109 mm outline and a 143 mm ring.
# The rig cannot grow: its ~116 mm-tall outline plus ring already nears 176.
# The cone set and the crank, one 1:4 view until the machinist review of
# 9ebf51696, each start at 1:2 on their own sheet.
# Each is the cluster's PREFERRED scale: the build places the view there and
# steps down CLUSTER_SCALE_LADDER until its balloon ring fits (cluster_ring_scale).
CLUSTER_SCALES: dict[Cluster, tuple[float, float]] = {
    "cylinder-bank": (1.0, 2.0),
    "cone-set": (1.0, 2.0),
    "crank": (1.0, 2.0),
    "pinion-rig": (1.0, 2.0),
}
# The standard scales a cluster view may step down through, largest first
# (Main, 2026-09-27: cascade-3's cone-crank ring ran 191.6 mm tall at 1:3 and
# put balloons '42'/'43' on sheet 4's heading; fit the sheet, never warn).
# 1:2.5 (rubric sample round 9: the 1:3 cone set and pinion rig read too small
# to tell their parts apart; the magnifier's lever ladder precedent) is still
# Default Simplified, so the step needs no configuration switch.
CLUSTER_SCALE_LADDER: tuple[tuple[float, float], ...] = (
    (2.0, 3.0),
    (1.0, 2.0),
    (1.0, 2.5),
    (1.0, 3.0),
    (1.0, 4.0),
    (1.0, 5.0),
)
# The full-detail view's scales, largest first: it lands at the first one whose
# outline fits FULL_DETAIL_REGION (full_detail_scale); the layout audit is the
# proof. Below 1:2 the view would fall under the simplified-view threshold.
FULL_DETAIL_SCALE_LADDER: tuple[tuple[float, float], ...] = (
    (1.0, 1.0),
    (2.0, 3.0),
    (1.0, 2.0),
)
# Side-on, the long axis of the train runs across the landscape field and
# every gear mesh (cylinder bank, cone set, crank, pinion rig) is in profile.
FULL_DETAIL_ORIENTATION = "*Right"


def package_sheet_scales(
    cluster_scales: dict[Cluster, tuple[float, float]],
    full_detail_scale: tuple[float, float] = FULL_DETAIL_SCALE_LADDER[0],
) -> dict[str, tuple[float, float]]:
    """Every sheet's scale: each cluster sheet at its cluster view's scale and
    the full-detail sheet at the scale its view fitted.

    The other sheets carry only the 1:8 reference isometric, except sheet 1's
    assembled views.
    """
    return {
        **{name: REFERENCE_ISO_SCALE for name in SHEET_NAMES},
        SHEET_NAMES[0]: ASSEMBLED_SCALE,
        **{SHEET_NAMES[number - 1]: cluster_scales[c] for c, number in CLUSTER_SHEETS.items()},
        SHEET_NAMES[FULL_DETAIL_SHEET - 1]: full_detail_scale,
        SHEET_NAMES[BANK_SETTINGS_SHEET - 1]: BANK_SETTING_SCALE,
    }


SHEET_SCALES = package_sheet_scales(CLUSTER_SCALES)

# --- sheet 1: projected front/top/right group + isometric ---------------------
# The projected group's lower-left lands here; the views are aligned on the
# model origin (ASME third angle: top above front, right to the right of it).
# At 1:3 main's group read 209.2 x 190.7 mm with a 14 mm gap (drawing.projected_group);
# the inch train grew it to 213.0 x 194.9 (0d454fa91), 0.9 mm past the 194 mm
# region. A 12 mm gap held each caption (4 mm under its view, one ~3.5 mm
# line) ~4.5 mm clear of the view below and fit with 1.1 mm to spare. The
# #1038 re-pitch to the .300 in grid lengthens the cone set, the bank and the
# platform ~11 mm along the axis, ~3.7 mm more top view at 1:3: point A
# (leaf 20261112T093538Z-1-b9cd03cc) failed "passes the top of its region".
# A 10 mm gap keeps each caption ~2.5 mm clear of the view outline below
# (the outlines stand ~5 mm off their geometry), and the region top rises
# 2 mm to 2.5 mm under the zone border (0.2665).
# The 175 mm the first region allowed failed on the farm (leaf
# 20260923T045245Z-1-b34a8422). The origin sits just above the title block
# (top y=0.0655).
PROJECTED_GROUP_ORIGIN = (0.024, 0.068)
PROJECTED_GAP = 0.010
PROJECTED_REGION = (0.018, 0.068, 0.300, 0.264)
# The right half between the four-line heading (bottom ~0.245) and the title block
# (top 0.0655): a 1:3 isometric outline is ~130 mm, 1.5x baseline-5's 1:4.
# Lowered 16 mm (rubric sample round 3) to give the general notes the
# LOCTITE 638 bond rules rule 23 asks for; its caption still clears the title
# block by ~10 mm.
ASSEMBLED_ISO_CENTER = (0.320, 0.139)
VIEW_CAPTION_GAP = 0.004
# The general notes sit between the heading and the isometric (see
# general_notes_field). Main's last green build measured the isometric's outline
# top at 0.2117 with the centre at 0.155; only the offline budget reads this,
# the placement reads the placed view. The notes clear the view as a caption
# does.
ASSEMBLED_ISO_TOP = 0.2117 - 0.016
GENERAL_NOTES_ISO_GAP = VIEW_CAPTION_GAP

# --- sheet 2: two BOM pieces + reference isometric below the first ------------
# Give full canonical Numbers their own width; keep the native-proven
# description width and the document's legible table font unchanged.
BOM_COLUMN_WIDTHS = {
    "item": 0.012,
    "part": 0.048,
    "description": 0.118,
    "quantity": 0.012,
}
BOM_COLUMN_WIDTH = sum(BOM_COLUMN_WIDTHS.values())
# Measured, not derived: in the 118 mm column, four 41-character descriptions
# kept one line and the 47-character MHA-VN-006 row wrapped to 10.195 mm
# (farm leaf 20260923T044055Z-1-20b23f24, swmaker000005).
BOM_DESCRIPTION_MAX_CHARS = 41
BOM_ANCHOR = (0.018, 0.252)
BOM_SECOND_COLUMN_X = BOM_ANCHOR[0] + BOM_COLUMN_WIDTH + 0.008
BOM_ROW_HEIGHT = 0.006
BOM_HEIGHT_TOLERANCE = 1e-6
BOM_SHEET_CLEARANCE = 0.003
# The two 190 mm pieces end at x=406 mm. Their old right-hand reference strip
# is now table space; the reference view and station pointer sit below piece 1.
# The grouped cone-gear description cannot reliably carry the station pointer
# (farm leaf 20260923T040258Z-1-0726d474). Keep it as a separate, full note.
BOM_REFERENCE_NOTES = (
    "REFERENCE VIEW\n"
    f"BALLOONS ON SHEETS {min(CLUSTER_SHEETS.values())}-{max(CLUSTER_SHEETS.values())}\n"
    "MHA-DT-03 CONE GEAR\n"
    f"STATIONS: SHEET {SETTING_SHEET}"
)

# --- sheets 3-6: exploded cluster views --------------------------------------
CLUSTER_VIEW_CENTER = (0.200, 0.165)
# Top keeps baseline-4's ~5 mm clearance under the two-line sheet heading.
CLUSTER_RING_REGION = (0.020, 0.072, 0.415, 0.248)
# Rubric sample round 9: sheets 4 and 6 printed at 1:3, too small to read.
# Round 12 (20261107T121145212Z, gating 3/3): lowered to 0.030 and slid left
# off the title block, their 1:2.5 and 1:2 rings left each sheet's right half
# empty (rule 15).  Those two now rise instead (raised_ring_fit): the ring
# clears the title block's top and runs up to the frame wherever the sheet
# heading is not.  The bank and crank keep the region their proven sheets fit.
RAISED_RING_CLUSTERS: frozenset[Cluster] = frozenset({"cone-set", "pinion-rig"})
# The frame's inner top edge (12.7 mm in) less the title-block clearance.
RAISED_RING_TOP = DRAWING_TEMPLATES[SPEC.layout].height_m - 0.0127 - BOM_SHEET_CLEARANCE
CLUSTER_RING_REGIONS: dict[Cluster, tuple[float, float, float, float]] = {
    "cylinder-bank": CLUSTER_RING_REGION,
    "cone-set": (CLUSTER_RING_REGION[0], 0.030, CLUSTER_RING_REGION[2], RAISED_RING_TOP),
    "crank": CLUSTER_RING_REGION,
    "pinion-rig": (CLUSTER_RING_REGION[0], 0.030, CLUSTER_RING_REGION[2], RAISED_RING_TOP),
}
# Width of one sheet-heading character: round 12's sheet 4 heading printed
# 67 characters across 170.2 mm (2.54 mm each); this over-reads it 10%.
CLUSTER_HEADING_CHAR_WIDTH = 0.0028
CLUSTER_BALLOON_MARGIN = 0.012
# The raised cone-set ring at 1:2.5 (round 10's 142.8 x 165.0 mm outline) is
# 199 mm tall at the shared margin, more than the 194.7 mm between the title
# block's clearance and RAISED_RING_TOP; its circles sit 8 mm off the outline.
CLUSTER_BALLOON_MARGINS: dict[Cluster, float] = {
    "cylinder-bank": CLUSTER_BALLOON_MARGIN,
    "cone-set": 0.008,
    "crank": CLUSTER_BALLOON_MARGIN,
    "pinion-rig": CLUSTER_BALLOON_MARGIN,
}
BALLOON_DIAMETER = 0.010
# How far past the view outline balloon ink reaches: _spread_balloons puts each
# circle CENTRE on the ellipse CLUSTER_BALLOON_MARGIN outside, so the ink stops
# a radius beyond it. cascade-3's audit read balloon '42' at y 246.1-255.5 mm,
# its centre on the ellipse's top vertex (margin + diameter overstated it 5 mm).
CLUSTER_RING_REACH = CLUSTER_BALLOON_MARGIN + BALLOON_DIAMETER / 2.0
# A ring balloon keeps the paper clearance the BOM keeps off the title block.
CLUSTER_TITLE_BLOCK_CLEARANCE = BOM_SHEET_CLEARANCE
# Extra arc clearance between neighbouring ring balloons. The shared ring keeps
# circles 1.5 apart; on the rig sheet the left-block attachments bunch so tightly that
# items 17/18/19/20/26 read as one converging knot (Main eye-pass of r6b).
# Placement stays in attachment-angle order, so widening cannot add a crossing.
CLUSTER_BALLOON_CLEARANCE = {
    "cylinder-bank": 0.0015,
    "cone-set": 0.0015,
    "crank": 0.0015,
    "pinion-rig": 0.008,
}

# --- sheet 4: the cone tip's enlarged exploded detail ------------------------
# Machinist review of PR #2640 (r3, r7, r8; gating in r8, rules 15 and 22):
# at the cone set's 1:3 the tip parts are a few pixels across and balloons 37
# (MHA-DT-37) and 38 (MHA-DT-38) landed on one tip.  The six tip parts are
# ballooned instead on an enlarged copy of the same exploded view, isolated
# to them, in the sheet's empty right half; its boundary circle and letter
# sit on the 1:3 view (draw_ch_channel_assembly's exploded detail C).  The
# explode keeps MHA-DT-38 bonded on the MHA-DT-37 pivot (the built pair), so
# the scale, not the explode, tells them apart: 6T tips 4.31 mm, bushing
# 5.79 mm (dt_cone_tip_gear_spec, dt_cone_tip_bushing_spec).  Letters A, C,
# D and E are taken here and B is MHA-FR-05's VIEW B, cited in step 10E.
CONE_TIP_DETAIL_LETTER = "F"
CONE_TIP_DETAIL_STEMS = frozenset(
    {
        "dt-cone-tip-block",
        "dt-vn-locating-pin",
        "dt-cone-tip-end-screw",
        "dt-vn-cone-tip-pinch-screw",
        "dt-cone-tip-gear",
        "dt-cone-tip-bushing",
    }
)
# Largest first; the fit steps down only if the ring would not fit.
CONE_TIP_DETAIL_SCALE_LADDER: tuple[tuple[float, float], ...] = (
    (1.0, 1.0),
    (2.0, 3.0),
    (1.0, 2.0),
)
CONE_TIP_DETAIL_BALLOON_MARGIN = CLUSTER_BALLOON_MARGINS["cone-set"]
CONE_TIP_DETAIL_REACH = CONE_TIP_DETAIL_BALLOON_MARGIN + BALLOON_DIAMETER / 2.0
# Air between the 1:3 view's balloon ring and the detail's.
CONE_TIP_DETAIL_RING_GAP = 0.005
# One caption line under the detail's ring, above the title block.
CONE_TIP_DETAIL_CAPTION_ALLOWANCE = 0.010
# The width the detail's ring needs at the ladder's last scale: it read
# 80.4 mm there (run 20261123T194841143Z, #3478).  That run's cone set proved
# its own ring at 1:2.5 for the first time, 71.8 mm short of the frame, and
# no detail scale fitted; the cone set now steps down until this much is left.
CONE_TIP_DETAIL_MIN_RING_WIDTH = 0.085
# Seed spot: the empty right half above the title block; the fit re-centres it.
CONE_TIP_DETAIL_SEED = (0.350, 0.170)
# The boundary letter's air outside its circle (draw_ch_channel_assembly
# DETAIL_LETTER_OFFSET).  It takes the first of these sides (degrees about
# the circle's centre) whose box clears every balloon and leader of the 1:3
# view: r9 (run 20261112T135520653Z) put it at 225 degrees, on balloon 15.
CONE_TIP_DETAIL_LETTER_OFFSET = 0.002
CONE_TIP_DETAIL_LETTER_ANGLES = (225.0, 135.0, 315.0, 45.0, 180.0, 270.0, 90.0, 0.0)
CONE_TIP_DETAIL_LETTER_CLEARANCE = CLUSTER_BALLOON_CLEARANCE["cone-set"]
# The boundary circle's radius beyond the parts' half-diagonal, at the parent's
# scale, so its line clears their ink.
CONE_TIP_DETAIL_BOUNDARY_PAD = 0.002
# The boundary line's air round every 1:3 view balloon: the PR #4698 review
# (run 20261221T024409823Z) found the circle through balloon 15's numerals.
CONE_TIP_DETAIL_BOUNDARY_CLEARANCE = CLUSTER_BALLOON_CLEARANCE["cone-set"]

# --- note fields (x0, top, x1, bottom), metres --------------------------------
# Tops sit under the one-line sheet heading at HEADING_XY.  Sheet 7's right
# field (the only user of NOTE_FIELD_RIGHT's foot) runs down to the title
# block's top plus the BOM's paper clearance: PR 2 round 4's one-joint cone
# steps needed its last 3.5 mm (run 20261110T065454309Z printed its foot at
# 75.4 mm with 0.67 line spare over the 65.5 mm title block).
NOTE_FIELD_LEFT = (0.018, 0.252, 0.212, 0.035)
NOTE_FIELD_RIGHT = (
    0.222,
    0.252,
    0.415,
    DRAWING_TEMPLATES[SPEC.layout].title_block_top_m + BOM_SHEET_CLEARANCE,
)
NOTE_BLOCK_GAP = 0.006
# A note's anchor is its top edge: y=0.268 crossed the top zone border by
# 1.5 mm on every sheet; summing's headings at 0.263 pass.
HEADING_XY = (0.018, 0.263)
# Sheet 1's four-line heading sits over the isometric, clear of the top view.
ASSEMBLED_HEADING_XY = (0.222, 0.263)
BOM_REFERENCE_VIEW_BOTTOM = 0.021
# Every sheet's 1:8 reference view sits 7 mm lower than it first did (as sheet
# 12's did first) so the right note fields over it hold two more lines; its
# caption still prints ~3 mm over the title block (rubric sample round 4: the
# one-thing sub-steps outgrew the fields).
REFERENCE_ISO_CENTER = (0.380, 0.103)
# ~47 lines fit the full left column, ~26 the right one above the 1:8 reference
# view that every sheet needs for its title-block property links
# (finalize_drawing refuses a sheet without a view: r8, leaf
# 20260923T214354Z-1-4126331f). A blank line between numbered steps takes one
# pitch. package_note_fields lists every field, its blocks and where each
# sequence splits.
REFERENCE_ISO_GAP = 0.003
# A 1:8 reference view's outline is ~49 mm tall (its ink ~31 mm square inside
# it, st19 dt-02); this half-extent budgets it both ways.
REFERENCE_ISO_HALF_OUTLINE = 0.0247
ISO_RIGHT_FIELD = (
    NOTE_FIELD_RIGHT[0],
    NOTE_FIELD_RIGHT[1],
    NOTE_FIELD_RIGHT[2],
    REFERENCE_ISO_CENTER[1] + REFERENCE_ISO_HALF_OUTLINE + REFERENCE_ISO_GAP,
)
# Sheet 7's reference view sits under the left column's steps 1-2 (they end
# near y=78 mm), so the right field runs to NOTE_FIELD_RIGHT's foot; its
# caption prints ~9 mm under the outline (~15 mm up), clear of the 12.7 mm
# zone border.  The rule-23 tip dowel steps (owner ruling 2026-11-07, PR
# #2248) lowered it 3 mm and closed its gap to the other sheets'
# REFERENCE_ISO_GAP; PR 2 machinist review round 10's end-screw lock check
# (3F) lowered it one NOTE_LINE_PITCH more (run 20261110T140136846Z: caption
# ink 20.2-23.8 mm up, outline 27.8-78.2 mm).
SEQUENCE_ISO_CENTER = (0.115, 0.0485)
SEQUENCE_ISO_GAP = REFERENCE_ISO_GAP
REFERENCE_ISO_CAPTION_XY = (0.330, 0.082)
SEQUENCE_LEFT_FIELD = (
    NOTE_FIELD_LEFT[0],
    NOTE_FIELD_LEFT[1],
    NOTE_FIELD_LEFT[2],
    SEQUENCE_ISO_CENTER[1] + REFERENCE_ISO_HALF_OUTLINE + SEQUENCE_ISO_GAP,
)
# Sheet 15: the setting and feeler stack tables stack down the left from
# SETTING_TABLE_TOP (SETTING_TABLE_LEFT); the cone station table prints right
# of the narrow feeler stack table (round 1 measured that at x 147.6 mm and y
# 178.1 mm) and clear left of the reference view (x 361 mm up).  The pedestal
# recheck table between them went with owner ruling C6 (2026-11-24).
# Owner ruling 2026-11-08 (Pedro): the field holds the code key, two lines
# more than the station table it carries (bottom 117 -> 110 mm), and the
# phasing comb's line (machinist review of bd81283964: bottom 110 -> 105.5 mm,
# still 4.5 mm over the interface notes' 101 mm top; run
# 20261110T035403233Z measured the key's bottom at 112.5 mm with 0.6 line
# spare in the 110 mm field).
STATION_TABLE_FIELD = (0.158, 0.172, 0.350, 0.1055)
# The external interfaces print on sheet 15 under the feeler stack table,
# left of the title block (x 216 mm): sheet 13's right field holds the checks
# continuation (rubric sample round 4: the one-thing check lines outgrew
# sheet 13; DT-00 machinist round 1 moved the saved pose to sheet 7).  Round
# 16's .004 and .020 rows (5.5 mm each, the
# R16 print's pitch) take the table bottom from ~120 to ~109 mm.
INTERFACE_FIELD = (NOTE_FIELD_LEFT[0], 0.101, NOTE_FIELD_LEFT[2], NOTE_FIELD_LEFT[3])
SETTING_TABLE_LEFT = NOTE_FIELD_LEFT[0]
# The stack's first title top.  _general_table's TABLE_TITLE_GAP grew
# 1.2625 mm (1.5 -> 2.7625 mm, its title ink's air, 2026-11-17), which put the
# pedestal recheck table, two drops down, 0.36 mm into the station table
# field; starting the stack 2.5 mm over NOTE_FIELD_LEFT's top (the two drops'
# growth) keeps that table where it was and its title's ink ~5 mm under the
# heading's (run 20261117T130750991Z: heading extent bottom 258.8 mm).
# Retuning TABLE_TITLE_GAP moves this stack: redo this offset with it
# (test_sheet_15_tables_stack_clear_of_the_station_field_on_any_seat).
SETTING_TABLE_TOP = NOTE_FIELD_LEFT[1] + 0.0025
# Between one table's last row and the next table's title
# (draw_ch_rocker_arm_tl_oblique_jig_assembly.TABLE_GAP).  At NOTE_BLOCK_GAP
# the pedestal recheck table, four rows since PR #2640, ended 0.2 mm over the
# station table field; at this gap it ends 2.15 mm over it and the feeler
# stack table 11.6 mm over the interface notes.
SETTING_TABLE_GAP = 0.004
# With 28 data rows (#4694's MHA-DT-40 cup made the count even) the first
# piece ends near y=73.8 mm (the historical header measured 10.2 mm). The 1:8
# reference view is wholly below that piece, 3.5 mm lower than it was over 27
# rows (nothing prints under it); its complete metadata, including scale,
# sits beside it. The native table budget reserves this field.
BOM_REFERENCE_FIELD = (
    BOM_ANCHOR[0],
    0.0735,
    BOM_ANCHOR[0] + BOM_COLUMN_WIDTH,
    0.0127 + BOM_SHEET_CLEARANCE,
)
BOM_REFERENCE_ISO_CENTER = (0.060, 0.048)
BOM_REFERENCE_VIEW_FIELD = (
    BOM_REFERENCE_FIELD[0],
    BOM_REFERENCE_FIELD[1],
    0.094,
    BOM_REFERENCE_VIEW_BOTTOM,
)
BOM_REFERENCE_NOTE_FIELD = (0.100, 0.072, BOM_REFERENCE_FIELD[2], 0.040)

# --- sheet 12: the whole drive train, full detail ----------------------------
# The view (outline only) must fit between the one-line heading and the title
# block row: NOTE_FIELD's top under the heading, and the title block's top
# (0.0655) plus the BOM's paper clearance plus the caption under the view
# (VIEW_CAPTION_GAP + one 3.5 mm line). The field spans the full sheet width, so
# the view clears the title block by height, not by sliding left.
FULL_DETAIL_CAPTION_ALLOWANCE = 0.008
FULL_DETAIL_REGION = (
    NOTE_FIELD_LEFT[0],
    DRAWING_TEMPLATES[SPEC.layout].title_block_top_m
    + BOM_SHEET_CLEARANCE
    + FULL_DETAIL_CAPTION_ALLOWANCE,
    NOTE_FIELD_RIGHT[2],
    NOTE_FIELD_LEFT[1],
)
FULL_DETAIL_CAPTION = "GEAR TEETH AND SCREW THREADS AS MODELED (ARROW: SHEET 1)"
# Rubric sample round 4: the full-detail side view is a removed view too, so
# it is lettered and named by an arrow on the sheet 1 TOP view.
FULL_DETAIL_VIEW_LETTER = "E"

# Parts the fit-up stacks as required but the model does not place
# (_assembly_as_required: owner ruling 2026-12-08, M3), each printed as its
# own BOM row with quantity AS_REQUIRED_QUANTITY; every other row's quantity
# is still the model's instance count.  Drawing-only, so it stays out of the
# native assembly's rebuild closure.
AS_REQUIRED_STEMS: tuple[str, ...] = AS_REQUIRED["dt_drive_train"]
AS_REQUIRED_QUANTITY = "A/R"

# --- BOM identities: released part numbers and descriptions ------------------
# The model owns the part number (each component's "Number" property, read and
# cross-checked at build time); the description column is drawing wording.
# test_drive_train_assembly_drawing.py pins every number against the parts
# registry and every builder-inserted family against this table.
BOM_PART_NUMBERS = {
    "dt-cylinder-gear-shaft": "MHA-DT-13",
    "dt-arbor-pedestal": "MHA-DT-02",
    "dt-cylinder-end-disc": "MHA-DT-26",
    "dt-vn-cylinder-bank-spring": "MHA-DT-VN-68",
    "dt-cylinder-gear": "MHA-DT-12",
    "dt-vn-pedestal-hold-down-screw": "MHA-DT-VN-62",
    "sh-vn-arbor-set-screw": "MHA-SH-VN-54",
    "sh-vn-fillister-screw-90280a108": "MHA-SH-VN-52",
    "dt-cone-gear-shaft": "MHA-DT-04",
    "dt-cone-gear": "MHA-DT-03",
    "dt-crank-drive-gear": "MHA-DT-07",
    "dt-cone-swing-platform": "MHA-DT-20",
    "dt-cone-pivot-post": "MHA-DT-05",
    "dt-cone-tip-block": "MHA-DT-21",
    "dt-cone-tip-gear": "MHA-DT-37",
    "dt-cone-tip-bushing": "MHA-DT-38",
    "dt-cone-tip-end-screw": "MHA-DT-39",
    "dt-vn-cone-tip-pinch-screw": "MHA-DT-VN-56",
    "dt-vn-cone-tip-block-screw": "MHA-DT-VN-60",
    "dt-vn-locating-pin": "MHA-DT-VN-69",
    "dt-vn-cone-shaft-key": "MHA-DT-VN-71",
    "dt-vn-post-mount-screw": str(_config.parts("dt-vn-post-mount-screw")["number"]),
    "dt-vn-cone-lock-knob": "MHA-DT-VN-51",
    "dt-vn-cone-pivot-screw": "MHA-DT-VN-52",
    "dt-vn-cone-pivot-shim": "MHA-DT-VN-73",
    "dt-crankshaft": "MHA-DT-11",
    "dt-crank-pinion": "MHA-DT-10",
    "dt-crank-pinion-pin": "MHA-DT-29",
    "dt-crank-arm": "MHA-DT-06",
    "dt-crank-pin": "MHA-DT-09",
    "dt-crank-pin-ring": "MHA-DT-27",
    "dt-vn-keeper-chain": "MHA-DT-VN-65",
    "dt-vn-keeper-chain-screw": "MHA-DT-VN-70",
    "dt-crank-handle": "MHA-DT-08",
    "dt-crank-handle-ferrule": "MHA-DT-34",
    "dt-crank-handle-cup": "MHA-DT-40",
    "dt-crank-handle-pivot-screw": "MHA-DT-32",
    "dt-crank-hub": "MHA-DT-31",
    "dt-vn-crank-hub-pin": "MHA-DT-VN-59",
    "sh-vn-sprocket-drive-pin": "MHA-SH-VN-60",
    "dt-alignment-pinion": "MHA-DT-01",
    "dt-pinion-bracket": "MHA-DT-14",
    "dt-pinion-pivot-block": "MHA-DT-18",
    "dt-pinion-pivot-shaft": "MHA-DT-19",
    "dt-pinion-lift-rod": "MHA-DT-17",
    "dt-pinion-cam": "MHA-DT-23",
    "dt-pinion-spring": "MHA-DT-24",
    "dt-pinion-cam-pin": "MHA-DT-25",
    "dt-vn-pinion-cam-set-screw": "MHA-DT-VN-72",
    "dt-pinion-lever": "MHA-DT-16",
    "dt-pinion-lever-pin": "MHA-DT-30",
    "dt-pinion-handle": "MHA-DT-15",
    "dt-pinion-arbor": "MHA-DT-22",
    "dt-pinion-arbor-collar": "MHA-DT-33",
    "dt-vn-pinion-strap-pin": "MHA-DT-VN-63",
    "dt-vn-slotted-screw": "MHA-DT-VN-57",
}
BOM_DESCRIPTIONS = {
    "dt-cylinder-gear-shaft": "CYLINDER GEAR ARBOR",
    "dt-arbor-pedestal": "ARBOR PEDESTAL",
    "dt-cylinder-end-disc": "CYLINDER BANK FRONT END DISC",
    "dt-vn-cylinder-bank-spring": "WAVE DISC SPRING, MCMASTER 9714K392",
    "dt-cylinder-gear": f"CYLINDER GEAR WITH CAM, {drum.TEETH}T",
    "dt-vn-pedestal-hold-down-screw": "#8-32 FILLISTER SCREW, MCMASTER 90280A197",
    "sh-vn-arbor-set-screw": "#4-40 X 1/4 SET SCREW, MCMASTER 91375A106",
    "sh-vn-fillister-screw-90280a108": "#4-40 FILLISTER SCREW, MCMASTER 90280A108",
    "dt-cone-gear-shaft": "CONE GEAR SHAFT",
    "dt-cone-gear": "CONE GEAR, T012-T120 BY 6; 1 EACH",
    "dt-crank-drive-gear": f"CRANK DRIVE GEAR, {gear64.TEETH}T",
    "dt-cone-swing-platform": "CONE SWING PLATFORM",
    "dt-cone-pivot-post": "CONE PIVOT POST AND CRANK COLUMN",
    "dt-cone-tip-block": "CONE TIP BLOCK",
    "dt-cone-tip-gear": "CONE TIP GEAR, 6T WITH SPIGOT AND PIVOT",
    "dt-cone-tip-bushing": "CONE TIP BUSHING",
    "dt-cone-tip-end-screw": "END SCREW, MODIFIED MCMASTER 91794A559",
    "dt-vn-cone-tip-pinch-screw": "#4-40 FILLISTER SCREW, MCMASTER 91794A112",
    "dt-vn-cone-tip-block-screw": "#4-40 X 3/8 SHCS, MCMASTER 91251A108",
    "dt-vn-locating-pin": "1/16 X 3/8 DOWEL PIN, MCMASTER 98381A417",
    "dt-vn-cone-shaft-key": "1/16 SQ KEY STOCK, MCMASTER 98830A511",
    "dt-vn-post-mount-screw": (
        f"{post_screw.THREAD} X {post_screw.STOCK_LENGTH_MM / 25.4:g} FILLISTER STOCK, "
        f"MSC {post_screw.SKU}"
    ),
    "dt-vn-cone-lock-knob": f"{lock_knob.THREAD} THUMB SCREW, MCMASTER 93585A190",
    "dt-vn-cone-pivot-screw": f"{pivot_screw.THREAD} SHOULDER SCREW, MCMASTER 91829A560",
    # Owner ruling 2026-12-08 (M3): listed, not placed, so no view shows it
    # to balloon; the row says so (machinist review of 5cbe989cdc: item 55
    # had no balloon) and step 23N names it.
    "dt-vn-cone-pivot-shim": f"SHIMS 1/4X3/8 NOT SHOWN, PRECISION {pivot_shim.SKU}",
    "dt-crankshaft": "CRANKSHAFT",
    "dt-crank-pinion": f"CRANK PINION, {pinion.TEETH}T",
    "dt-crank-pinion-pin": "CRANK PINION RETENTION PIN",
    "dt-crank-arm": "CRANK ARM",
    "dt-crank-pin": "CRANK PIN, MODIFIED MCMASTER 98390A254",
    "dt-crank-pin-ring": "TAPER PIN KEEPER RING",
    "dt-vn-keeper-chain": "#18 BRASS JACK CHAIN, MCMASTER 3603T354",
    # With "BRASS" the row runs 44 characters, past the column's one-line
    # limit; the registry's material row names the brass.
    "dt-vn-keeper-chain-screw": "#2-56 BINDING HEAD, MCMASTER 92443A077",
    "dt-crank-handle": "CRANK HANDLE",
    "dt-crank-handle-ferrule": "CRANK HANDLE FERRULE",
    "dt-crank-handle-cup": "CRANK HANDLE CUP",
    "dt-crank-handle-pivot-screw": "CRANK HANDLE PIVOT SCREW",
    "dt-crank-hub": "CRANK HUB",
    "dt-vn-crank-hub-pin": "5/32 X 1/2 DOWEL PIN, MCMASTER 98381A487",
    "sh-vn-sprocket-drive-pin": "3/32 X 3/16 DOWEL PIN, MCMASTER 98381A433",
    "dt-alignment-pinion": "ALIGNMENT PINION",
    "dt-pinion-bracket": "PINION BRACKET STRAP",
    "dt-pinion-pivot-block": "PINION PIVOT BLOCK",
    "dt-pinion-pivot-shaft": "PINION PIVOT SHAFT",
    "dt-pinion-lift-rod": "PINION LIFT ROD",
    "dt-pinion-cam": "PINION ECCENTRIC CAM",
    "dt-pinion-spring": "PINION SPRING",
    "dt-pinion-cam-pin": "PINION CAM FOLLOWER PIN",
    "dt-vn-pinion-cam-set-screw": "#2-56 FLAT SET SCREW, MCMASTER 94355A085",
    "dt-pinion-lever": "PINION LEVER",
    # Grouped: its configurations' BOM description wins over a written cell,
    # so the row prints the registry description the builder stamps.
    "dt-pinion-lever-pin": str(_config.parts("dt-pinion-lever-pin")["description"]),
    "dt-pinion-handle": "PINION GRIP CROSSROD",
    "dt-pinion-arbor": "INTEGRAL PINION ARBOR AND GRIP HEAD",
    "dt-pinion-arbor-collar": "PINION ARBOR RETENTION COLLAR",
    "dt-vn-pinion-strap-pin": "1/16 X 1/2 SPRING PIN, MCMASTER 98296A027",
    "dt-vn-slotted-screw": "#8-32 FILLISTER SCREW, MCMASTER 90280A203",
}
if set(BOM_DESCRIPTIONS) != set(BOM_PART_NUMBERS):
    raise AssertionError("drive-train BOM description coverage is incomplete")
if set(BOM_PART_NUMBERS) != {
    component_stem(key) for keys in CLUSTERS.values() for key in keys
} | set(AS_REQUIRED_STEMS):
    raise AssertionError("drive-train BOM identities must cover exactly the clusters and as-required rows")
BOM_NORMALIZED_ALIASES = {
    number.casefold(): stem for stem, number in BOM_PART_NUMBERS.items()
}

# --- sheet wording ---------------------------------------------------------------
# Only assembly-level requirements live here; part drawings own manufacture and
# every quoted fit/process is the wording already printed on that part's sheet.
# "[PENDING ...]" marks a joint whose hardware or ruling has not landed; the
# package is not released while any remains.
_STEP_LINE_WIDTH = 70


def _note_text(rows: Sequence[str], *, heading: bool = True) -> str:
    """Reflow whole steps; retain headings, lettered heads and deeper sublists.

    One blank line separates consecutive top-level numbered steps; lettered
    sub-steps and continuation lines stay tight under their step."""
    paragraphs: list[tuple[str, str, str]] = []
    hang: str | None = None
    for row in rows:
        for source in row.splitlines():
            body = source.lstrip()
            indent = source[: len(source) - len(body)]
            head, separator, _rest = body.partition(". ")
            numbered = bool(separator) and (
                head.isdigit()
                or (head[:-1].isdigit() and head[-1:].isalpha())
                or head in ("A", "B", "C")
            )
            if numbered:
                hang = indent + " " * (len(head) + 2)
                paragraphs.append((indent, hang, body))
            elif not paragraphs and heading:
                paragraphs.append((indent, indent, body))
            elif hang is not None:
                if len(indent) <= len(hang):
                    first, continuation, previous = paragraphs[-1]
                    if continuation == hang and not previous.endswith(":"):
                        paragraphs[-1] = (first, continuation, f"{previous} {body}")
                    else:
                        paragraphs.append((hang, hang, body))
                else:
                    paragraphs.append((indent, indent, body))
            elif len(paragraphs) > int(heading):
                first, continuation, previous = paragraphs[-1]
                if continuation == indent and not previous.endswith((".", ":")):
                    paragraphs[-1] = (first, continuation, f"{previous} {body}")
                else:
                    paragraphs.append((indent, indent, body))
            else:
                paragraphs.append((indent, indent, body))
    # A page number must not become a spurious step head on a hanging line.
    # NBSP is only a wrapping token; every printed space remains ordinary.
    lines: list[str] = []
    stepped = False
    for first, continuation, body in paragraphs:
        head, separator, _rest = body.partition(". ")
        if not first and separator and head.isdigit():
            if stepped:
                lines.append("")
            stepped = True
        lines += (
            line.replace("\u00a0", " ")
            for line in textwrap.wrap(
                re.sub(r"\b(SHEETS?) (?=\d)", r"\1" + "\u00a0", body),
                width=_STEP_LINE_WIDTH,
                initial_indent=first,
                subsequent_indent=continuation,
                break_long_words=False,
                break_on_hyphens=False,
            )
        )
    return "\n".join(lines)


def _split_sequence_notes(text: str, number: int | str, heading: str) -> tuple[str, str]:
    """Move a numbered step (or check) -- or, for a lettered head such as
    ``"8K"``, a sub-step -- and everything after it to a continuation field,
    dropping the blank line that separated two numbered steps."""
    head = f"{number}. "
    separator = "\n\n" if str(number).isdigit() else "\n"
    first, found, rest = text.partition(separator + head)
    if not found:
        raise ValueError(f"note block has no head {head!r}")
    return first, f"{heading}\n{head}{rest}"


# DRO-set coordinates print as three-place inch windows rounded inward off the
# owning spec's ±0.10 mm, so the sheet admits no position the spec refuses and
# prints no converted millimetre band (drawing-guidelines rule 4).
FIT_LIMIT_PLACES = 3


def _inward_limits(low: float, high: float) -> str:
    """Print only sizes inside the owning spec's acceptance interval."""
    return inch_window((low, high), FIT_LIMIT_PLACES)


def _plus_w_window(low: float, high: float, nominal_w: float, sign: int) -> str:
    """A DRO window that moves with a micrometered thickness W: the limits
    less (``sign`` +1) or plus (``sign`` -1) the nominal W, rounded inward,
    then printed as ``W + a TO W + b`` or ``a - W TO b - W``."""
    a, b = (
        inch_text(inch_ceil_mm(low - sign * nominal_w, FIT_LIMIT_PLACES), FIT_LIMIT_PLACES),
        inch_text(inch_floor_mm(high - sign * nominal_w, FIT_LIMIT_PLACES), FIT_LIMIT_PLACES),
    )
    return f"W + {a} TO W + {b}" if sign > 0 else f"{a} - W TO {b} - W"


_BANK_X = cone_line.X_DRUM + base.BOTTOM_LENGTH / 2.0
# Row 3 is only the pedestals' starting position: check 4E re-sets each
# MHA-DT-02 in X by feel and check 4G records the X readings against .015 MAX.
# Its window is the title block's ±.005 about the 6.6223 nominal (owner
# direction 2026-12-20, #2144 R23: open every row unless it breaks), printed
# inward as 6.618-6.627; the 4G tripwire keeps .0002 in of margin (-.0003 at
# ±.0055, so the off-grid nominal's window is not widened past the band;
# accept DT-13). Row 2 uses cylinder_bank_layout's FRONT_STRAP_LOCATE_BAND,
# the shop's .008 DRO row (necessity N-01: step 23's look fails at the title
# block).
BANK_X_LOCATE_BAND = 0.127  # +/-.005
BANK_X_LIMITS = _inward_limits(_BANK_X - BANK_X_LOCATE_BAND, _BANK_X + BANK_X_LOCATE_BAND)
# A thick front disc moves its strap to the front, hence PLUS its measured
# excess in the base's rear-face Y coordinate (cylinder_bank_layout).
_FRONT_STRAP_Y = base.BOTTOM_REAR_Z - bank.FRONT_STRAP_INNER_Z
FRONT_STRAP_Y_WINDOW = _plus_w_window(
    _FRONT_STRAP_Y - bank.FRONT_STRAP_LOCATE_BAND,
    _FRONT_STRAP_Y + bank.FRONT_STRAP_LOCATE_BAND,
    BANK_WASHER_THICK,
    +1,
)
# Nothing bears on the ear (#3114: the rocker arms float on their shaft), so
# its inner face is a plain DRO target.
_NORTH_EAR_Y = base.BOTTOM_REAR_Z - rockers.NORTH_EAR_INNER_Z
NORTH_EAR_Y_LIMITS = _inward_limits(
    _NORTH_EAR_Y - rockers.NORTH_EAR_LOCATE_BAND,
    _NORTH_EAR_Y + rockers.NORTH_EAR_LOCATE_BAND,
)
# #849 (owner ruling 2026-12-12 + Codjiflo r1 #4900305037/#4900305042/#4900305046):
# Step 10 turns MHA-FR-01 90 deg on PM-30MV (hole-table X along mill X, Y0 to
# column) so all touched faces lie <= 69.69 mm behind the spindle (+98.1 mm
# above the 10 mm column floor, +110.3 mm Y travel spare) and the 113.23 mm
# face-to-face span runs along the 531 mm mill X travel. Zeroing DRO X on back
# MHA-DT-02's left (+X) foot side (its local -X BoreLateral datum) and setting
# back MHA-CH-08's right (-X) side face (its local -X BoreLateral datum) avoids
# loose-shaft wobble and drops MHA-FR-01 X0 and MHA-FR-05 out of axis_dx
# (leaving only the 8U/9E bank-mean 1 * BANK_X_LOCATE_BAND yaw shift). Printed
# as a full .010 in .XXX title-block window (4.453-4.463, not tight -> no
# necessity entry), charging its exact max offset (0.1326 mm).
BACK_BRACKET_X_GAP_MM = (
    (ROCKER_PIVOT_XY[0] - CAM_SHAFT_XY[0])
    - PEDESTAL_FOOT_WIDTH / 2.0
    - BRACKET_FOOT_W / 2.0
)
_BACK_BRACKET_NOM_IN = round(BACK_BRACKET_X_GAP_MM / 25.4, FIT_LIMIT_PLACES)
_BACK_BRACKET_LO_MM = (_BACK_BRACKET_NOM_IN - 0.005) * 25.4
_BACK_BRACKET_HI_MM = (_BACK_BRACKET_NOM_IN + 0.005) * 25.4
BACK_BRACKET_X_LOCATE_BAND = max(
    BACK_BRACKET_X_GAP_MM - _BACK_BRACKET_LO_MM,
    _BACK_BRACKET_HI_MM - BACK_BRACKET_X_GAP_MM,
)
BACK_BRACKET_X_LIMITS = (
    f"{inch_text(_BACK_BRACKET_LO_MM, FIT_LIMIT_PLACES)}-"
    f"{inch_text(_BACK_BRACKET_HI_MM, FIT_LIMIT_PLACES)}"
)
# The closed gear stack's acceptance, gear 0 cam face to gear 19 back face.
_STACK_LENGTH = bank.G19_BACK_FACE_Z - bank.G0_CAM_FACE_Z
STACK_WINDOW = inch_window(
    (
        _STACK_LENGTH + bank.STACK_L20_ACCEPT_BAND[1],
        _STACK_LENGTH + bank.STACK_L20_ACCEPT_BAND[0],
    ),
    FIT_LIMIT_PLACES,
)
# #2362: the shop owns no 5-6 in micrometer (cad/process/shop.toml gauges),
# but it owns the Mitutoyo 81-piece inch gauge blocks and a test indicator
# (cad/config/shop-equipment/): the indicator is zeroed on a wrung stack of the
# bank's nominal length standing on the stop gear 0's cam face sits on, and
# the stack is the blocks plus its reading at gear 19.  The blocks print at
# the model leg's own places (dt_cylinder_bank_setting_spec.PLACES; Codjiflo
# review of #2532).
STACK_GAUGE_BLOCKS = inch_text(_STACK_LENGTH, bank_settings.PLACES)
# Step 9D's spring gap is set on one .035 leaf of the inch feeler gauge (v47
# machinist review: the blade was never identified; fit audit part 2, B11:
# one leaf, was .037 on two); the steps print the setting and the
# feeler-stack table the leaf.
BANK_SPRING_FEELER = inch_text(bank.BANK_SPRING_SET, FEELER_PLACES)
# #2367 (v48 holistic DFM review): from step 9 the MHA-CH-00 rod and rocker
# arm pairs hang on their cams (MHA-CH-00 pins each rod to its arm before the
# stack, and a rod's closed ring cannot go on a cam once its neighbour gear
# is on), so every drill, spot and tap the base takes near the bank after
# that is made under a paper cover over the gears and their pairs, lifted
# off with its chips once the hole is made: chips stay out of the 48 DP
# teeth and the cam slots.  The pedestal seats (check 4M) are drilled with
# the bank off the base and need none.
COVER_BANK = "COVER THE MHA-DT-12 GEARS AND THEIR PAIRS WITH PAPER."
UNCOVER_BANK = "LIFT THE PAPER OFF WITH ITS CHIPS."

# --- sheet 15: the setting tables ----------------------------------------------
# Every DRO target the bank steps set, with what to measure first and how to
# check it, prints once here as a table row the steps cite (rubric sample
# review of v47: equations in prose and converted millimetre bands).  The DRO
# is zeroed on the MHA-FR-01 hole-table datum faces at step DRO_ZERO_STEP.
def _step_ref(key: str, letter: str = "") -> str:
    return f"{steps.step_number(key)}{letter}"


SETTING_TABLE_TITLE = (
    "SETTING TABLE - DRO ZEROED AT "
    f"{_step_ref('cylinder-stack-accepted', 'R')} (ROWS 2-3) AND "
    f"{_step_ref(NORTH_BRACKET_SET_KEY, 'C')} (ROWS 5-6); W IS MICED"
)
SETTING_TABLE_HEADER = ("ROW", "STEP", "SETTING", "MEASURE FIRST", "SET TO / ACCEPT", "CHECK WITH")
SETTING_TABLE_ROWS = (
    (
        "1",
        _step_ref("cylinder-stack-accepted", "G"),
        "GEAR 0 CAM FACE TO GEAR 19 BACK FACE",
        "-",
        STACK_WINDOW,
        "INDICATOR ON BLOCKS",
    ),
    # DT-00 machinist round 1: delegated ruling 2026-11-25 (Main), no
    # precedent; owner review #2144 (D36; necessity N-01): the row names the
    # route 8T sets its .008 window by (owner direction 2026-12-20, #2144
    # R23: the shop's DRO row, opened from .007): the
    # mill's Y DRO (MagXact MX-100M, cad/config/shop-equipment/dro.toml) from
    # its zero on the MHA-FR-01 Y datum face at 8R, the face found with the
    # edge finder (tools.edge-finder).
    (
        "2",
        f"{_step_ref('cylinder-stack-accepted', 'S')}-{_step_ref('cylinder-stack-accepted', 'T')}",
        "FRONT MHA-DT-02 INNER FACE, DRO Y",
        "W = MHA-DT-26 THICKNESS",
        FRONT_STRAP_Y_WINDOW,
        f"DRO Y FROM {_step_ref('cylinder-stack-accepted', 'R')} ZERO, EDGE FINDER",
    ),
    (
        "3",
        f"{_step_ref('cylinder-stack-accepted', 'U')}, {_step_ref('cylinder-bank-located', 'E')}",
        "MANDREL CENTRE AT EACH MHA-DT-02, DRO X",
        "-",
        BANK_X_LIMITS,
        "EDGE FINDER, HALVED",
    ),
    (
        "4",
        _step_ref("cylinder-bank-located", "D"),
        "BACK MHA-DT-02 INNER FACE TO GEAR 19",
        "-",
        f"{BANK_SPRING_FEELER} FEELER",
        "LIGHTLY PINCHED",
    ),
    (
        "5",
        _step_ref(NORTH_BRACKET_SET_KEY, "E"),
        "BACK MHA-CH-08 EAR INNER FACE, DRO Y",
        "-",
        NORTH_EAR_Y_LIMITS,
        "DRO, EDGE FINDER",
    ),
    (
        "6",
        _step_ref(NORTH_BRACKET_SET_KEY, "F"),
        "BACK MHA-CH-08 RIGHT SIDE, DRO X",
        "-",
        BACK_BRACKET_X_LIMITS,
        "DRO, EDGE FINDER",
    ),
)

# The rig's settings and the bank's spring gap are leaves of the shop's inch
# feeler gauge (dt_feeler_leaves, #3042): the steps print each setting, this
# table the leaves that make it up, each by its etched inch size.  The rig's
# settings are ranges (owner ruling 2026-11-24, audit part 2 C7): any one
# leaf of the range, D two leaves or the 1/16 drill shank.
FEELER_STACK_TITLE = f"FEELER STACKS - {FITUP.FEELER_GAGE_NAME} LEAVES"
# "LEAVES (IN)" leaves the STEPS column room for its CHECK cites while the
# table stays left of the cone station table (x 158 mm).
FEELER_STACK_HEADER = ("SETTING", "LEAVES (IN)", "STEPS")


def _range_text(leaf_range: tuple[float, float]) -> str:
    return " TO ".join(inch_text(end, FEELER_PLACES) for end in leaf_range)


def _feeler_stack_rows() -> tuple[tuple[str, str, str], ...]:
    exact = (
        # Rubric sample round 13 (#4): the cone set's feelers are leaves too;
        # T024's is a range since D4 (below).
        (PINION_SEAT_FEELER, _step_ref("crank-mesh-checked", "G")),
        (bank.BANK_SPRING_SET, _step_ref("cylinder-bank-located", "D")),
        # DT-00 machinist round 1 (farm run 7): step 23C's look leaf.
        (acceptance_sheet.TIP_LOOK_LEAF_MM, _step_ref("other-base-mounting", "C")),
        # The cone swing is set by feel (owner direction 2026-11-11, #2365)
        # and the crank pinion's T120 air by a look (fit audit part 2, B9):
        # neither takes leaves.
    )
    ranged = (
        # D4 (delegated ruling 2026-11-24 (Main), no precedent; owner review
        # #2144): T024 off T030.
        (STACK_FEELER_RANGE, "ANY ONE", _step_ref("cone-gears-stacked", "R")),
        (
            FITUP.SMALL_LEAF_RANGE,
            "ANY ONE",
            _step_ref("straps-pinned-to-torque-shaft", "B"),
        ),
        (FITUP.SMALL_LEAF_RANGE, "ANY ONE", _step_ref("rig-set")),
        (FITUP.RIG_SET_D_RANGE, "TWO, OR 1/16 DRILL", _step_ref("rig-set", "A")),
        (FITUP.LARGE_LEAF_RANGE, "ANY ONE", _step_ref("rig-set", "B")),
        (FITUP.SMALL_LEAF_RANGE, "ANY ONE", _step_ref("cam-collars-set", "C")),
        (FITUP.LARGE_LEAF_RANGE, "ANY ONE", _step_ref("cam-collars-set", "D")),
    )
    rows: dict[tuple[str, str], list[str]] = {}
    for setting, step in exact:
        # leaf_stack refuses a setting that is not whole leaves of the set.
        leaves = dt_feeler_leaves.leaf_stack(setting)
        key = (
            inch_text(setting, FEELER_PLACES),
            " + ".join(dt_feeler_leaves.leaf_text(leaf) for leaf in leaves),
        )
        rows.setdefault(key, []).append(step)
    for leaf_range, leaves, step in ranged:
        rows.setdefault((_range_text(leaf_range), leaves), []).append(step)
    return tuple(
        (setting, leaves, ", ".join(cited))
        for (setting, leaves), cited in sorted(
            rows.items(), key=lambda item: tuple(map(float, item[0][0].split(" TO ")))
        )
    )


FEELER_STACK_ROWS = _feeler_stack_rows()

# Step 1Q's release agent, named so the fitter buys the right one.
HANDLE_RELEASE = "PASTE WAX"
# Rule 23 (#1174): MHA-DT-32's lock is the arm's tap mouth staked onto the
# filed tip. It stands on its own: the MHA-PD-VN-57 pivot stake it once
# followed is retired (owner ruling U-MHA-PD-VN-57-no-lock, #1194).
HANDLE_STAKE_POINTS = "2 OPPOSITE POINTS"
HANDLE_STAKE_NOTE = "\n".join(
    (
        "STAKE TAP MOUTH",
        "ONTO MHA-DT-32",
        "TIP AT 2 OPPOSITE",
        f"POINTS (STEP {steps.step_number('crank-handle-fitted')})",
    )
)
HANDLE_SCREW_STEM = "dt-crank-handle-pivot-screw"
# The installed tip, in the screw's own frame (metres): on its axis, filed
# flush with the arm's inboard face, where the stake is struck.
HANDLE_STAKE_TIP_M = (
    0.0,
    0.0,
    (handle_screw.SEAT_STATION + handle_screw.INSTALLED_THREAD_LENGTH) / 1000.0,
)
# In the full-detail side view the arm stands outboard of and below that tip,
# so the note stands below and inboard of it, its leader leaving the text's
# right end HANDLE_STAKE_NOTE_GAP short of the tip: it reaches the face from
# the open side, never across the arm (the PD pivot stake's r6 lesson,
# mirrored). INote.GetExtent spans the leader too (farm runs
# 20261018T064504517Z and 20261018T072413596Z read its right end 0.2 mm
# short of the tip), so the leader's own start is the text's right end. The
# note is seeded HANDLE_STAKE_NOTE_SEED_WIDTHS estimated widths (the note
# fields' measured 70 characters a field width) left of that, then slid
# right until its leader starts the gap short of the tip.
HANDLE_STAKE_NOTE_GAP = 0.004
HANDLE_STAKE_NOTE_DROP = 0.014
HANDLE_STAKE_NOTE_SEED_WIDTHS = 1.5
HANDLE_STAKE_NOTE_SETTLE = 0.0005
HANDLE_STAKE_NOTE_WIDTH = (
    max(len(line) for line in HANDLE_STAKE_NOTE.splitlines())
    * (NOTE_FIELD_LEFT[2] - NOTE_FIELD_LEFT[0])
    / _STEP_LINE_WIDTH
)


def handle_stake_note_xy(tip: tuple[float, float]) -> tuple[float, float]:
    """Seed top-left sheet point of the stake note for the tip at sheet ``tip``."""
    return (
        tip[0]
        - HANDLE_STAKE_NOTE_GAP
        - HANDLE_STAKE_NOTE_SEED_WIDTHS * HANDLE_STAKE_NOTE_WIDTH,
        tip[1] - HANDLE_STAKE_NOTE_DROP,
    )


# Rule 23 (#1176): each MHA-DT-23 cam's set screw is staked at the cam set;
# the machinist review of 15cf1dcbc and 8e6a0dbd8 asked for the lock in a
# view, as MHA-DT-32's is. The tap mouth in the cam's own frame (metres):
# the tap drill enters along -Y from the OD's lowest tangent plane at
# SET_SCREW_Z (build_dt_pinion_cam).
CAM_STEM = "dt-pinion-cam"
CAM_TAP_MOUTH_M = (
    0.0,
    -(cam_geometry.ECC + cam_geometry.CAM_OD / 2.0) / 1000.0,
    cam_geometry.SET_SCREW_Z / 1000.0,
)
# One leader names both cams by the 2X count: the machinist review of
# c61144555 read "STAKE EACH" with a single leader as pointing at the front
# cam only.
CAM_STAKE_NOTE = "\n".join(
    (
        "2X MHA-DT-23: STAKE",
        "TAP MOUTH AT 2 POINTS",
        f"(STEP {steps.step_number('cam-collars-set')})",
    )
)
# Sheet 12's Right view puts the front cam's tap at (229.2, 129.2) mm, above
# the base plate (bottom near y 119 mm), with its hold-down screws hanging to
# y 106 mm at x 142-145 mm and x 237-248 mm and the caption at y 90.6-95.4 mm
# (run 20261018T154747118Z, whose 22.5 mm drop overlapped the caption by
# 2.4 mm). The three-line note (about 13.7 mm tall) stands below and left of
# the tap: under the base plate, between those screws and clear above the
# caption. Its leader leaves the text's right end and climbs to the tap.
CAM_STAKE_NOTE_GAP = 0.022
CAM_STAKE_NOTE_DROP = 0.0125
CAM_STAKE_NOTE_WIDTH = (
    max(len(line) for line in CAM_STAKE_NOTE.splitlines())
    * (NOTE_FIELD_LEFT[2] - NOTE_FIELD_LEFT[0])
    / _STEP_LINE_WIDTH
)


def cam_stake_note_xy(tip: tuple[float, float]) -> tuple[float, float]:
    """Top-left sheet point of the cam stake note for the tap at sheet ``tip``."""
    return (
        tip[0] - CAM_STAKE_NOTE_GAP - CAM_STAKE_NOTE_WIDTH,
        tip[1] - CAM_STAKE_NOTE_DROP,
    )


# Rubric sample round 7 (#3): step 22C's peen on the lever cross pin is
# called out in view E, as the stakes are.  MHA-DT-30's origin is its centre
# on its own axis (build_dt_pinion_lever_pin), which runs along the lift
# rod's pin-hole axis; the side view sees the pin end-on in the MHA-DT-16 hub.
LEVER_PIN_STEM = "dt-pinion-lever-pin"
LEVER_PIN_CENTRE_M = (0.0, 0.0, 0.0)
LEVER_PIN_PEEN_NOTE = "\n".join(
    (
        f"PEEN {LEVER_PIN_NUMBER}",
        "FLUSH BOTH ENDS",
        f"(STEP {steps.step_number(LEVER_PIN_SET_STEP_KEY)}C)",
    )
)
# Round 8's layout audit (run 20261107T055609546Z) measured the MHA-DT-32
# stake note's box to y 132.1 mm on sheet 11 and this note's at y
# 128.7-142.6 mm with a 4 mm rise, 3.3 mm into it; the round 8 evidence PDF
# puts the lever grip's foot at about 147.7 mm right above it.  Risen 8.2 mm,
# its three rows (13.9 mm) stand about 0.9 mm clear of each, 30 mm right of
# the hub; the leader leaves the text's left end and runs back to the pin.
LEVER_PIN_PEEN_NOTE_DX = 0.030
LEVER_PIN_PEEN_NOTE_RISE = 0.0082


def lever_pin_peen_note_xy(tip: tuple[float, float]) -> tuple[float, float]:
    """Top-left sheet point of the peen note for the pin at sheet ``tip``."""
    return (tip[0] + LEVER_PIN_PEEN_NOTE_DX, tip[1] + LEVER_PIN_PEEN_NOTE_RISE)


# Step 10 screws the back MHA-CH-08 down with the channel's own hold-down and
# sets its right (-X) face off back MHA-DT-02's left (+X) foot side (#849).
NORTH_BRACKET_SCREW = str(_config.parts("ch-vn-bracket-hold-down-screw")["number"])
# Steps 8C-8E hang each MHA-CH-00 connecting rod and rocker arm pair on its cam by
# their own numbers (rubric sample review of v47: "ROD + ARM PAIR" named no part).
CONNECTING_ROD = str(_config.parts("ch-connecting-rod")["number"])
ROCKER_ARM = str(_config.parts("ch-rocker-arm")["number"])
# The step that sets the channel's rods and rocker arms on the cams (the
# interface notes cite it).
CHANNEL_RODS_SET_AT = _step_ref("cylinder-stack-accepted", "D")
# Step 5's chain wheel is the paper drive's removable sprocket (its T12
# configuration, pd_transgear_removable_spec); the machinist review of
# 8e6a0dbd8 asked for its own number.  The sheet prints no "T12": the code
# key defines TNNN for MHA-DT-03 only (review of 5994f29c83, rule 4).
CRANK_CHAIN_WHEEL = str(_config.parts("pd-transgear-removable")["number"])
PLATEN_NUMBER = str(_config.parts("pd-platen")["number"])
# Steps 1T and 2D's phasing comb is a shop tool in the cone-gear indexing kit, never
# a BOM row (owner rulings 2026-11-09 and 2026-11-10); the code key names it
# and its blade (machinist review of bd81283964: an undefined tool and word).
PHASING_COMB = str(_config.parts("dt-cone-gear-tl-phasing-comb")["number"])


ASSEMBLED_HEADING = (
    f"SAVED WORKING POSE AND FREE MOTIONS: SEE SHEET {SAVED_POSE_SHEET} FOR SETUP.\n"
    "VIEWS 1:2 AND SMALLER OMIT GEAR TEETH AND SCREW THREADS;\n"
    f"FULL DETAIL: SHEET {FULL_DETAIL_SHEET}."
)


# --- sheet 16: the setting table's fits and acceptances ----------------------
# R5 machinist review (rule 22): every measurable fit and acceptance a step or
# check makes prints as a row of sheet 16, numbered on from sheet 15's rows,
# and its step cites the row in place of the number (as 8S-8U and 10B-10C
# cite rows 2, 3 and 5).  The rows and their spec values live in
# dt_drive_train_acceptance_assembly_sheet; this script numbers and places them.
# Codjiflo on #3023 (rules 22, 26): the rows use the cone-gear codes, so the
# title points at the code key, whose heading names sheet 16.
ACCEPTANCE_TABLE_TITLE = (
    f"SETTING TABLE CONT. - ASSEMBLY FITS AND ACCEPTANCES (ROWS 1-{len(SETTING_TABLE_ROWS)}: "
    f"SHEET {SETTING_SHEET}) {CODE_KEY_POINTER}"
)
ACCEPTANCE_TABLE_HEADER = ("ROW", "STEP", "SETTING", "SET TO / ACCEPT", "CHECK WITH")
ACCEPTANCE_ROW_NUMBERS = {
    key: len(SETTING_TABLE_ROWS) + index
    for index, (key, *_cells) in enumerate(acceptance_sheet.ACCEPTANCES, 1)
}
ACCEPTANCE_TABLE_ROWS = tuple(
    (str(ACCEPTANCE_ROW_NUMBERS[key]), *cells) for key, *cells in acceptance_sheet.ACCEPTANCES
)


def acceptance_ref(key: str) -> str:
    """A step's citation of its sheet 16 setting-table row."""
    return f"SHEET {ACCEPTANCE_SHEET} ROW {ACCEPTANCE_ROW_NUMBERS[key]}"


# Rule 23 (rubric sample round 13, #3): a press whose part slides in by hand
# is a slip fit, so each pressed pin's check is followed by this one remedy,
# the sheet 1 LOCTITE 638 note's bond (4Q-4R, 4A-4B); steps 6 and 6D
# bond the crank hub and its seam pin outright (fit audit question 21).
SLIP_FIT_BOND = "BOND IT IN WITH LOCTITE 638 PER THE SHEET 1 NOTE."
# MHA-DT-29's acceptance and flush condition, as both part sheets print them.
PIN_FIT_ACCEPTANCE, PIN_FIT_FLUSH = pinion.PIN_FIT_LINES[1].split(", ")
# #2481 option B (delegated ruling 2026-11-17, owner review on #2144): a crank
# pair that binds in its teeth at step 4J has the still-unpinned MHA-DT-10
# recut, every tooth gap this much wider (.004), the cutter moved sideways at
# the same depth: the spec refuses a deeper cut on the same blank, because the
# cutter's form runs out before the tip.  The ruling's owner pack computed the
# whole-face print-worst closure at 0.081 mm (cutters' forms) / 0.097 mm
# (ideal involutes) and this pass clearing it (+0.022 / +0.005);
# test_dt_drive_train_assembly_drawing holds the value to those figures and to
# the 16T's least tip land.
PINION_RECUT_GAP_WIDENING_MM = 0.1016


# Every step does one thing in six printed lines or fewer, and a check and its
# remedy are separate steps (drawing-guidelines rule 22; rubric sample review
# of v47).  A step's number is the registry's (dt_drive_train_steps, which
# other packages cite); the actions under it are lettered sub-steps 1A, 1B...
# (I and O skipped).  Directions are the sheet 1 FRONT view's: FRONT is the
# crank end (model -Z), BACK the cone tip end, RIGHT model -X.
CONE_CRANK_STEPS = _note_text(
    (
        f"ASSEMBLY SEQUENCE - CONE SET AND CRANK {CODE_KEY_POINTER}",
        # Owner decision C1 keyed (2026-11-09, PR #1992), superseding the
        # 2026-09-28 ruling's "one flat per gear land; no keys, no solder, no
        # retaining compound; no gear bonded": the 64T and T120..T030 drive
        # through MHA-DT-VN-71 in the land-1 keyseat, whose collar end stops
        # the key; T024 is bonded (LOCTITE 638) on the round land 2 one
        # STACK_FEELER off T030, T012 and T018 on MHA-DT-37's spigot and the
        # spigot in MHA-DT-04's socket, all four (T024..T006) phased to the
        # keyed T030 by the MHA-DT-03-TL-02 phasing comb, one blade in a tooth
        # space of each gear (owner rulings 2026-11-09 and 2026-11-10; a shop
        # tool, never in this BOM) engaged inside the compound's fixture time
        # (cone_tip_cluster, cone_stack_end_play;
        # error_budget cone_tip_bond_clock).  The stack is first closed dry,
        # T024 against T030 with no feeler, and measured; MHA-DT-38 is bonded
        # on the loose MHA-DT-37 (owner ruling 2026-11-20, #2469: a LOCTITE
        # 638 slip fit, no press) and cures while T024 bonds.  Machinist
        # review round 4 of PR 2 (rule 22): every slide and bond names its
        # mate and makes one joint, and 1B names its range and count.  A
        # keyway goes on its key only one way and 1F measures the stack its
        # gears close; the wrap counts 1B's placeholder at its width.  Codjiflo
        # review of PR 2: the tip's stations come only from closed faces (T018
        # on T024, T012 on T018, MHA-DT-37's leaves on T012; the spigot never
        # bottoms), so 1E and 2A push MHA-DT-37 through that chain to T024.
        # Owner ruling 2026-11-29 (keyseat option A): the key's filed bottom
        # edges go down, over the keyseat's R.004 MAX floor corners.
        "1. SEAT MHA-DT-VN-71 IN THE MHA-DT-04 KEYSEAT, FILED EDGES DOWN, TO ITS COLLAR END.",
        "1A. SLIDE MHA-DT-07 ON MHA-DT-VN-71 AGAINST THE MHA-DT-04 COLLAR.",
        "1B. SLIDE T120 TO T030 ({keyed_gears}X MHA-DT-03) ON, T120 FIRST.",
        "1C. SLIDE T024 ON MHA-DT-04 AGAINST T030, DRY, NO FEELER.",
        "1D. SLIDE T012 AND T018 ON THE MHA-DT-37 SPIGOT, DRY.",
        "1E. PUSH MHA-DT-37 INTO THE MHA-DT-04 SOCKET UNTIL T018 BEARS ON T024.",
        f"1F. MEASURE T120 FRONT TO MHA-DT-37 TEETH' BACK ({acceptance_ref('cone-stack')}).",
        "1G. IF THE STACK IS LONG, RE-FACE ITS THICKEST GEAR.",
        "1H. IF IT IS SHORT, REMAKE ITS THINNEST GEAR.",
        "1J. REPEAT 1F UNTIL THE STACK READS IN ITS WINDOW.",
        "1K. TAKE MHA-DT-37, T018, T012 AND T024 OFF.",
        # #2469: the bushing's bond keeps its squeeze-out off the face the end
        # screw bears on, off the pivot's running end and out of T006's tooth
        # spaces, which the bushing's face covers and MHA-DT-12 meshes in.  A
        # slip fit does not hold itself home, so MHA-DT-37 cures spigot down:
        # the bushing's weight keeps its south face on the leaves, the station
        # the end-screw embed, the pivot's engagement and the tip air assume
        # (codjiflo review round 2 of #3183).
        "1L. BOND MHA-DT-38 ON THE MHA-DT-37 PIVOT, AGAINST ITS TEETH, PER THE SHEET 1 NOTE.",
        "1M. WIPE THE SQUEEZE-OUT OFF MHA-DT-38'S BACK FACE, MHA-DT-37'S TOOTH SPACES AND THE PIVOT END.",
        "1N. STAND MHA-DT-37 SPIGOT DOWN, MHA-DT-38 ON ITS TEETH, TO CURE WHILE T024 BONDS.",
        # #2470: T024 slides back along its coated land onto the feeler, so
        # its squeeze-out reaches T030's back face, the leaf and the key's
        # back end, the faces that must stay free for the stack float: they
        # are waxed so the compound cannot hold them.  The joint is degreased
        # first so no solvent carries the wax onto the land (Codjiflo review
        # of PR #2531), and the wax comes off once T024 has cured (as 7E).
        "1P. DEGREASE T024'S BORE AND ITS MHA-DT-04 LAND.",
        f"1Q. COAT T030'S BACK FACE, THE KEY'S BACK END, THE FEELER LEAF AND THE {PHASING_COMB} BLADES WITH {HANDLE_RELEASE}, NONE ON THE LAND.",
        # T024 pressed onto the feeler on T030 closes the keyed stack onto the
        # collar, so the feeler sets the stack float (cone_stack_end_play).
        f"1R. BOND T024 ON ONE LEAF {_range_text(STACK_FEELER_RANGE)} ON T030, PER THE SHEET 1 NOTE.",
        # #3292 (owner ruling 2026-11-21, options 2 + 4): a bonded slip fit
        # cures wherever it sits in its clearance, so T024 is centred while
        # the 638 is wet and recorded after cure on its tooth runout about
        # MHA-DT-04 (1W), the value cone_set_stack books.  Both read in the
        # sheet 16 row's setup: MHA-DT-04 on end, its journal in a V-block,
        # so it turns on its own axis, and 1T clips the comb in that same
        # setup without moving it (Codjiflo review of #3324).
        f"1S. TAP T024 TRUE ON AN INDICATOR BEFORE IT GRABS ({acceptance_ref('t024-runout')}).",
        # Owner ruling 2026-11-10: one comb blade drops in one tooth space of
        # each gear.  T030's keyway centreline runs through its phase-0 tooth
        # (dt_cone_gear_spec), and its blade takes the space beside that tooth,
        # 180/30 deg off the key; the comb goes on only one way round, so the
        # step names the key and the other blades take the bonded gears'
        # spaces at the same time (dt_cone_gear_tl_phasing_comb_spec).  Owner,
        # 2026-11-14 (#2734): the comb is a flat U clipped over the tip of the
        # cone standing on its journal, both arms on T036; its spring arm's
        # second T030 blade keeps it from leaning, and its blades are waxed
        # with the faces in 1Q so no squeeze-out holds it.  The sheet 15 code
        # key names the comb and its blades (code_key_text).
        # #2470: the bonds cure in two rounds so no joint waits on the others
        # inside the fixture time: T024 alone first (the comb's other blades
        # stand over air), then the spigot's three joints once T024 has cured,
        # since pushing T018 onto T024 loads it.
        f"1T. CLIP {PHASING_COMB} OVER THE TIP, MHA-DT-04 STILL STANDING IN THE V-BLOCK, BOTH ARMS ON T036, T030'S BLADE BESIDE THE KEY.",
        f"1U. REMOVE {PHASING_COMB} AND THE FEELER ONCE THE BOND GRABS.",
        "1V. AFTER T024'S 24 H CURE, WIPE THE WAX OFF T030 AND THE KEY END.",
        # #2470: T024 cures alone so it is accepted alone, before three wet
        # joints wait on the comb (Codjiflo review of PR #2531); a bonded slip
        # fit has nothing to adjust, so the remedy parts it (drawing-
        # guidelines: about 250 C releases 638) and cleans the cured film out.
        # Owner ruling 2026-11-24, audit part 2 C5: "B. Keep the wet tap-true
        # steps; the after-cure readings become a record only; strip and
        # re-bond only if a gear hesitates in the 80-turn running check."  So
        # 1W records, before the comb check, so the remedy follows that check
        # alone (rule 22); a bonded gear that hesitates in check 5C is
        # stripped by 2J, a keyed one checked at 3P-3S.  DT-00 machinist
        # round 1: 1W, 2F and 2G say plainly that they record and accept
        # nothing (C5), and add no remedy.  Step 1 has one letter left for
        # the clean, which names the redo it prepares.
        f"1W. RECORD ONLY, NO ACCEPTANCE: T024 TOOTH RUNOUT ({acceptance_ref('t024-runout')}).",
        # One line (owner audit 2026-11-29): step 1's key orientation takes
        # the row "THAT" gave back, so sheet 7's left field keeps its rows.
        f"1X. CHECK {PHASING_COMB} CLIPS OVER T030 AND T024, BOTH ARMS ON T036.",
        "1Y. IF IT FAILS, TAKE T024 OFF AT 250 DEG C.",
        "1Z. CLEAN THE CURED 638 OFF ITS BORE AND LAND FOR A REDO FROM 1P.",
        # Step 1 has no letter left for the spigot's round, so it opens step 2,
        # before the post goes on.
        "2. BOND T012 AND T018 ON THE MHA-DT-37 SPIGOT PER THE SHEET 1 NOTE.",
        "2A. BOND MHA-DT-37 IN MHA-DT-04, T018 ON T024, PER THE SHEET 1 NOTE.",
        # #2473 (owner ruling 2026-11-22, option G): MHA-DT-37 cures in the
        # socket wherever its float and tilt leave it, so its pivot is tapped
        # true while the 638 is wet and recorded after cure (2F) on its
        # runout about MHA-DT-04's journal, the value cone_set_stack books.
        # Both read in the sheet 16 row's setup, the one 1S left standing:
        # MHA-DT-04 on end, its journal in a V-block.  The comb is a flat U
        # round the pivot, so the pivot is centred before it goes on and read
        # after it has come off.  The pivot is held home through the centring
        # as through 2E: the socket's trapped air pushes it out until the
        # bonds grab.
        f"2B. HOLDING MHA-DT-37 HOME, TAP ITS PIVOT TRUE ON AN INDICATOR BEFORE IT GRABS ({acceptance_ref('pivot-runout')}).",
        # Round 2's wet joints sit beside the deeper blades, and 1Q's film has
        # been through 1U and 1V, so the blades are coated again (Codjiflo
        # review of PR #2735), a step of its own (one thing a step: DT-00
        # machinist review on #4698).  MHA-DT-04 still stands on end in the
        # V-block from 1S and 1T.
        f"2C. COAT THE {PHASING_COMB} BLADES WITH {HANDLE_RELEASE} AGAIN.",
        "2D. CLIP IT OVER THE TIP: BOTH ARMS ON T036, T030'S BLADE BY THE KEY.",
        # #2470: the coated spigot seals the blind socket's air in as it
        # enters; held home, the compressed air cannot back T018 off T024
        # before the bonds grab.  Standing on its journal does not hold it:
        # the tip's few grams are far less than that air's push, so the hold
        # stays; the comb's bridge stands clear above the pivot, open at both
        # faces of the sheet.  Step 2 has no letter to spare (#2473 added 2B
        # and the pivot record), so the hold is the condition 2B starts and
        # this step ends: the comb comes off once the bonds grab, as 1U takes
        # it off.
        f"2E. REMOVE {PHASING_COMB} ONCE THE BONDS GRAB, MHA-DT-37 HELD HOME ON T024 UNTIL THEN.",
        # 2F records the pivot and 2G, in the same setup, T012's and T018's
        # teeth (#2473, owner ruling 2026-11-22: the pivot's reading does not
        # see MHA-DT-04's socket standing off its journal); one reading a step
        # (rule 22, DT-00 machinist round 1).  Owner ruling 2026-11-24, audit
        # part 2 C5: the readings are a record only; the tip is stripped and
        # re-bonded only if a bonded gear hesitates in check 5C's run, so 2J
        # names that run beside the comb check it follows.
        f"2F. ONCE CURED, RECORD ONLY, NO ACCEPTANCE: MHA-DT-37 PIVOT RUNOUT ABOUT MHA-DT-04 ({acceptance_ref('pivot-runout')}).",
        f"2G. RECORD ONLY, NO ACCEPTANCE: T012 AND T018 TOOTH RUNOUT, SAME SETUP ({acceptance_ref('spigot-gear-runout')}).",
        # The cured tip is accepted on the comb before the post is assembled,
        # so a failure costs no more than the tip: the one remedy parts every
        # tip bond, cleans the film off the coated spigot and the pivot too,
        # and redoes the tip from 1L: cleaning the pivot takes MHA-DT-38 off,
        # so it is bonded back on at 1L (Codjiflo reviews of PR #2531;
        # machinist review of PR #2557 named the parts and the restart).  The
        # clean names the redo it prepares, as 1Z does.
        f"2H. CHECK THAT {PHASING_COMB} CLIPS OVER ALL FIVE GEARS, BOTH ARMS ON T036.",
        # Codjiflo round 1 on #3550, delegated ruling 2026-11-24 (Main), no
        # precedent; owner review #2144: stripping the tip helps only the
        # bonded gears it parts; a keyed gear (T030-T054 on land 1, not
        # bonded) that hesitates is taken off after this and checked at 3P-3S.
        "2J. IF IT FAILS, OR A BONDED GEAR HESITATES IN CHECK 5C, AT 250 DEG C TAKE MHA-DT-37, T018, T012, T024 AND MHA-DT-38 OFF.",
        "2K. CLEAN THE CURED 638 OFF EVERY PARTED FACE: SPIGOT, PIVOT, LAND, BORES, SOCKET, FOR A REDO FROM 1L.",
        # U37c cut-to-fit acceptance survives the taller post and longer stock:
        # MHA-DT-VN-61's registry/spec own the selected screw and reference length.
        # Each screw is cut against its own matched post/platform hole, never
        # proud of the plate underside. The short-engagement fact includes
        # the stock band, cut allowance and both tap-mouth edge breaks.
        # The sheet states the actual minimum, never the governance label.
        # Rubric sample round 6 (rule 22): the stock is the BOM row's, so the
        # step does one thing.
        "2L. ALIGN THE MHA-DT-05 COUNTERBORES TO THE MHA-DT-20 TAPS.",
        # The exact maximum short the part sheet allows (.015 in = 0.381, owner
        # ruling 2026-11-24, audit part 2 S2): a
        # maximum never rounds outward, and the part's places print it whole
        # (POST_SCREW_SHORT_TEXT, its sheet 16 row).  Rule 22 (rubric sample
        # round 10 lint): one sentence; the REF cut length and the stated
        # engagement are the cut's own facts.  FLUSH TO .015 SHORT is the
        # never-proud limit (MHA-DT-VN-61's own sheet dropped NEVER PROUD as a
        # restatement; PR 2 round 4 needed its line here).
        "2M. CUT EACH MHA-DT-VN-61 TO FIT, "
        f"({inch_text(post_screw.CUT_LENGTH_MM, post_screw.DRAWING_PRECISION_BY_NAME[post_screw.CUT_LENGTH_DIMENSION])}) "
        f"REF LONG, TO THE MHA-DT-20 UNDERSIDE ({acceptance_ref('post-screw-cut')}), "
        + POST_MOUNT_ENGAGEMENT_ASSEMBLY_FACT,
        "2N. DEBURR THE CUT ENDS.",
        "2P. RUN BOTH MHA-DT-VN-61 IN, LOOSE ENOUGH TO TURN MHA-DT-05.",
        # #1074: the collar's bearing on the boss end reacts the end screw's
        # load (#914), and the model mates it (#1058).
        "2Q. JOURNAL MHA-DT-04 IN MHA-DT-05 UNTIL ITS COLLAR BEARS ON THE BOSS.",
        # User ruling 2026-09-29 (eight-views-4 photo): MHA-DT-21 is a prism
        # standing directly on MHA-DT-20, held by one #4-40 socket head cap
        # screw up from under the plate through its counterbored hole.
        # Rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample,
        # PR #2248; owner question 2 option 0-A): one Ø1/16
        # MHA-DT-VN-69 dowel, drilled from under the plate with the block
        # squared and tight, bonded (LOCTITE 638) in the foot's blind 1/16
        # hole and a slip fit in the plate's #52 hole (owner ruling
        # 2026-11-24, fit audit question 11), stops the block turning about
        # its one screw.  The block never comes off: the dowel goes in from
        # below, coated per the sheet 1 note, the plate's hole wiped so the
        # pair still lifts off together (3-3E).
        "2R. STAND MHA-DT-21 ON MHA-DT-20, RIGHT FACE SQUARE TO ITS BACK EDGE.",
        "2S. RUN MHA-DT-VN-60 UP THRU THE MHA-DT-20 COUNTERBORE, SNUG.",
        # Owner decision C1 keyed (2026-11-09, PR #1992): T006's pivot runs in
        # MHA-DT-39's drilled end hole.  Its lateral error is taken up by
        # turning MHA-DT-05 on its screws' clearance (Codex P1 on #1136,
        # 9e9982c5d); its vertical error by MHA-DT-21's AxisHeight, made to
        # MHA-DT-05 (build_dt_drive_train_assembly TIP_LATERAL_CAPACITY_MM /
        # TIP_VERTICAL_CAPACITY_MM).  User decision 2026-10-12: the post is
        # held pushed toward the tip block while it is turned and its screws
        # tightened (dt_cone_tip_air books that).
        "2T. THREAD MHA-DT-39 INTO MHA-DT-21 OVER THE MHA-DT-37 PIVOT.",
        # #2472: closing the split thread shifts MHA-DT-39 sideways by part of
        # its 2A/2B clearance (more than the pivot's running clearance), so
        # MHA-DT-VN-56 is snugged first and MHA-DT-05 aligned on the pinched
        # screw, then loosened at 2Y before step 3 sets the end play.
        "2U. SNUG MHA-DT-VN-56 ACROSS THE SLIT.",
        "2V. HOLD MHA-DT-05 PUSHED TOWARD MHA-DT-21 ALONG THE SHAFT THROUGH 2X.",
        "2W. TURN MHA-DT-05 ON ITS SCREWS UNTIL THE MHA-DT-37 PIVOT RUNS FREE.",
        "2X. TIGHTEN BOTH MHA-DT-VN-61 AND MHA-DT-VN-60: THE PIVOT RUNS FREE.",
        "2Y. LOOSEN MHA-DT-VN-56.",
        # DT-00 machinist round 1 (rule 22): the tip-block dowel is its own
        # block at the head of step 3, so the push and the plate hole's wipe
        # are one step each and step 2 keeps a letter for 2G's record.
        "3. DRILL 1/16 UP THRU MHA-DT-20 INTO MHA-DT-21 PER BOTH CALLOUTS.",
        "3A. OPEN THE MHA-DT-20 HOLE TO #52 FROM BELOW, MHA-DT-21 IN PLACE.",
        "3B. COAT MHA-DT-VN-69 WITH LOCTITE 638 PER THE SHEET 1 NOTE.",
        "3C. PUSH IT UP TO THE MHA-DT-21 FLOOR.",
        "3D. WIPE THE MHA-DT-20 HOLE CLEAN.",
        # Delegated ruling 2026-11-26 (Main), no precedent; owner review
        # #2144 (D54; #3633, #3646): 3L-3N load
        # MHA-DT-21 through the end screw and the pinch screw, so its check
        # waits for the cure, as 13A's did; a block that still turns has a
        # dowel that is not in both holes, and the cured dowel comes out of
        # the blind foot only hot (LOCTITE 638 TDS, disassembly), the block
        # on its own, away from the bonded cone set and the oiled journal.
        # Codjiflo r1 on #3721: the block comes off only with MHA-DT-VN-60
        # out too, and it goes back over its drilled holes (2R-2T, then 2W
        # tightens MHA-DT-VN-60 again; the post screws stay as set), so the
        # redo is the block's seating and the dowel's own steps.
        "3E. ONCE CURED, CHECK MHA-DT-21 DOES NOT TURN ON MHA-DT-20 BY HAND.",
        "3F. IF 3E FAILS, TAKE MHA-DT-39 AND MHA-DT-VN-60 OUT.",
        "3G. IF 3E FAILED, LIFT MHA-DT-21 OFF MHA-DT-20.",
        "3H. IF 3E FAILED, PULL MHA-DT-VN-69 OUT OF MHA-DT-21 AT 250 DEG C.",
        "3J. IF 3E FAILED, CLEAN BOTH HOLES OF CURED 638.",
        "3K. IF 3E FAILED, REDO 2R-2U AND 2X-2Y, HOLES IN LINE, THEN 3B-3E.",
        # Owner decision C1 keyed (2026-11-09, PR #1992): the end screw sets
        # MHA-DT-04's end play against MHA-DT-38 (cone_stack_end_play
        # SHAFT_END_PLAY: 1/8 turn of 1/4-28 is 0.113) and the pinch screw
        # locks it; 4J's full turn checks the shaft runs free after.  U32
        # (user, 2026-09-23): option 1A turn-set.
        "3L. THREAD MHA-DT-39 IN UNTIL MHA-DT-04 JUST STOPS SHUTTLING.",
        # #2726: the 3/4 end screw keeps 1.5 D over the whole embed stack, so
        # the step states no engagement shortfall (DT-07 retired).
        "3M. BACK MHA-DT-39 OFF 1/8 TURN.",
        "3N. TIGHTEN MHA-DT-VN-56 ACROSS THE SLIT.",
        # Fit audit 2026-11-23 part 2, B10 (drawing-guidelines rule 4, form 2;
        # Codjiflo round 1 of #3550, delegated ruling 2026-11-24 (Main), no
        # precedent; owner review #2144: print the feel or the window, not
        # both).  The window is needed by checks: the end screw's
        # embed (dt_cone_tip_block_spec END_SCREW_EMBED band) and its pivot's
        # proud length (dt_cone_tip_end_screw_spec) and the journal's free end
        # (dt_cone_gear_shaft_spec) book SHAFT_END_PLAY[1], 0.25 mm (.009 in
        # printed), and the bushing air (dt_cone_tip_air) books
        # SHAFT_END_PLAY[0], 0.05 mm (.002).  "Turns free, no felt shuttle"
        # bounds neither: a hand cannot tell .009 from .012, nor .002 from
        # .001.  So 3P reads the play on the dial indicator against the sheet
        # 16 row's window (owner ruling P2: .002 total on the .001 dial; the
        # band is .007); C1's turn-set (3L, 3M: 1/8 turn of 1/4-28, .0045)
        # lands inside it.
        "3P. MEASURE THE MHA-DT-04 END PLAY AT THE SHAFT END "
        f"({acceptance_ref('shaft-end-play')}).",
        "3Q. IF THE END PLAY IS OUT, LOOSEN MHA-DT-VN-56.",
        # Attempt 1 review (clarity, rule 22): the redo says which way
        # MHA-DT-39 moves; Codjiflo on #3023: it redoes the tighten and the
        # reading only (3N-3P), not 3M's fixed 1/8 turn (the embed books
        # SHAFT_END_PLAY[1] either way).  Codjiflo 37c9fbac (rules 22, 25): 3P
        # reads a dial window, so 3R says OVER/UNDER, not loose/tight.
        "3R. IF IT READ OVER, REDO 3N-3P WITH MHA-DT-39 IN MORE, IF UNDER LESS.",
        # Rule 23 (PR 2 machinist review round 10): the pinch lock's bench
        # acceptance, worded as 3E's, once the end play is final.
        "3S. CHECK THAT MHA-DT-39 DOES NOT TURN IN MHA-DT-21 BY HAND.",
        # #2472: verify the MHA-DT-37 pivot still runs free after 3N pinches
        # MHA-DT-39 across the slit and 3P accepts the end play; if it binds,
        # re-align MHA-DT-05 on the pinched screw (2P, 2V-2X) and recheck 3P-3T.
        "3T. CHECK THAT THE MHA-DT-37 PIVOT STILL RUNS FREE.",
        "3U. IF 3T BINDS, REDO 2P, 2V-2X, THEN 3P-3T.",
        # Owner rulings 2026-11-20 (#1177 friction-only, #3085 option B): a
        # post screw loosened later re-sets the post (2P eases both screws,
        # 2V-2X set its yaw) and, as the post can shift along the shaft on the
        # screws' float, indicates the end play again (3P-3T).  It lives here,
        # among the steps it cites, so check 5G can name it by one STEP head.
        "3V. IF A MHA-DT-VN-61 IS EVER LOOSENED, REDO 2P, 2V-2X, THEN 3P-3T.",
        # Codjiflo round 1 on #3550, delegated ruling 2026-11-24 (Main), no
        # precedent; owner review #2144: a keyed gear (T030-T054) that
        # hesitates in check 5C is not bonded, so 2J's strip cannot help it.
        # What opens its centre past the set (cone_set_stack.after_set_terms_mm)
        # is its own tooth runout about its bore and its float on land 1,
        # both its MHA-DT-03 sheet's (bore reamed .3760, tooth runout) and
        # MHA-DT-04 note 1's (each slides on, no shake); the key only clocks
        # it.  It comes off only past T024 and the tip, so 2J-2K part them
        # first; the redo from 1B re-stacks, re-bonds and re-taps the tip.
        # Steps 1 and 2 have no letter left, so the remedy lives here beside
        # 3V, check 5G's remedy; 3X-3Z are conditioned on 3W's taking off as
        # 4L is on its recut.
        "3W. IF A KEYED GEAR HESITATES IN CHECK 5C, TAKE IT OFF AFTER 2J-2K.",
        "3X. CHECK IT TO MHA-DT-03 (BORE, TEETH) WITH NO SHAKE ON MHA-DT-04.",
        "3Y. IF IT FAILS, REMAKE IT TO THAT SHEET.",
        "3Z. AFTER 3W, REDO FROM 1B.",
        # User ruling 2026-09-28: the crank journal runs directly in the post;
        # the centres are fixed, and the only mesh requirement is no binding.
        # Delegated ruling 2026-11-17 on #2481 (option B; precedent #2365 and
        # #2416; owner reviews it after the fact on #2144): 4J's full turn by
        # hand is the mesh's acceptance, and 4K-4L its tooth remedy.
        # CONTRACT-crank: MHA-SH-VN-60 pressed through to a stop (owner ruling
        # 2026-11-29, #3902: the collar is reamed through, as MHA-PD-22).  Owner
        # ruling D1 (2026-10-15): no crank-seat washer -- the collar is held
        # hard on the boss's front face, the 16T set on its feeler off the
        # back face, and only then is its pin match-drilled (4E-4P).
        # User ruling 2026-09-30 (#1154): the 16T is checked against T120
        # before the pin is drilled, turning by hand, and the free-running
        # revolution after it (Codex P2 on #1154, review 3).  Fit audit
        # 2026-11-23 part 2, B9 (drawing-guidelines rule 4: no gauge where
        # nothing fails): with every part at its print worst the full tips
        # keep dt_crank_pinion_spec.T120_TIP_RADIAL_WORST (1.52 mm) to the
        # T120 tips (owner ruling 2026-12-04, Q61 a: no turned band), so a
        # look for daylight through one turn replaces the .004 feeler and its
        # fit-up cuts.
        # The pins enter the through holes from the seat face and only their
        # front ends stand out (PRESS_DEPTH is short of the collar's back):
        # the step names that press direction and cites the proud window's
        # sheet 16 row, its stop (rule 23: print it where it is made; the
        # crankshaft sheet keeps only the hole, its mate and NOT BY HAND).
        # One line: sheet 8's left note field has no spare line.
        f"4. PRESS 2X MHA-SH-VN-60 IN FROM THE MHA-PD-09 SIDE "
        f"({acceptance_ref('crank-seat-pins-proud')}).",
        # Rule 23 (rubric sample round 5): the press fit's bench acceptance
        # and its slip-fit remedy, the sheet 1 LOCTITE 638 note.
        "4A. CHECK THAT NEITHER MHA-SH-VN-60 TURNS OR PULLS OUT BY HAND.",
        # Codjiflo r1 on #3721 (P1): 4D-4Q oil, turn and hammer MHA-DT-11, so
        # a pin bonded here cures before 4D (the sheet 1 note: 24 h before
        # loading or oiling); split into 4B (bond) and 4C (cure) per rule 22
        # (DT-00 machinist review); 4T is MHA-DT-29's cure.
        "4B. IF ONE DOES, BOND IT PER THE SHEET 1 NOTE.",
        "4C. IF 4B BONDED A PIN, LEAVE IT UNDISTURBED 24 H TO CURE.",
        "4D. FIT MHA-DT-11 IN THE MHA-DT-05 CRANK BORE.",
        "4E. SLIDE MHA-DT-10 ON WITHOUT ITS PIN, A TOOTH IN A GAP OF MHA-DT-07.",
        # Owner ruling D1 (2026-10-15): the collar bears on the boss with no
        # washer, the 16T's feeler is the end play, and the shaft end stands
        # proud of the 16T by dt_crankshaft_spec.SHAFT_END_PROUD_RANGE at
        # every accepted part set; it is left as it comes, not faced.  These
        # print in step 4 itself (rubric sample round 4: the separate crank end
        # fit block repeated the step and crowded sheet 10).  Owner ruling
        # 2026-11-24, audit part 2 S5: 4Y checks only that the end is not
        # below the 16T's face, by straightedge (no depth-rod window).
        "4F. HOLD MHA-DT-11'S COLLAR HARD ON THE MHA-DT-05 BOSS, NO WASHER.",
        f"4G. SET MHA-DT-10 {inch_text(PINION_SEAT_FEELER, FEELER_PLACES)} OFF THE BOSS BACK FACE "
        "WITH A FEELER.",
        "4H. " + T120_DAYLIGHT_CHECK,
        "4J. " + T120_DAYLIGHT_REMEDY,
        "4K. TURN MHA-DT-07 ONE FULL REVOLUTION BY HAND: IT MUST NEVER BIND.",
        # Rubric sample round 4: the bind remedy names what to check and how;
        # round 10 (rule 22): one action, the correction.  The band and
        # shoulder are 4H's; 4K's remedy is the teeth's (Codjiflo r1 on #3090).
        # The ruling's wording; its "THEN REPEAT FROM 4E" is 4M, one action a
        # step (rule 22), conditioned on the recut so a free pair goes on.
        f"4L. IF THE TEETH BIND, RECUT MHA-DT-10: EVERY TOOTH GAP "
        f"{inch_text(PINION_RECUT_GAP_WIDENING_MM, 3)} WIDER, CUTTER MOVED SIDEWAYS, SAME DEPTH.",
        "4M. AFTER A RECUT, REPEAT FROM 4E.",
        "4N. MATCH-DRILL THRU MHA-DT-10 BOSS AND MHA-DT-11 PER MHA-DT-10.",
        # Rule 4 (8a1a516): a standard fit name; the part sheets' shared
        # "LIGHT HAMMER FIT" (pinion.PIN_FIT_LINES) is a drive fit.
        f"4P. REAM TO FIT PIN {pinion.PIN_NUMBER}, A DRIVE FIT.",
        # Rule 23 (machinist review r8 of PR #2640): the drive fit's bench
        # check and slip-fit remedy, as every other pressed pin's, worded from
        # the part sheets' shared fit line (PIN_FIT_LINES).
        f"4Q. TAP {pinion.PIN_NUMBER} IN {PIN_FIT_FLUSH}.",
        f"4R. CHECK THAT {pinion.PIN_NUMBER} IS {PIN_FIT_ACCEPTANCE}.",
        f"4S. IF IT IS, {SLIP_FIT_BOND}",
        # Delegated ruling 2026-11-26 (Main), no precedent; owner review
        # #2144 (D54; #3633, #3646): 4X turns DT-07
        # through MHA-DT-29, so a pin bonded at 4S cures first, and both
        # bonds are accepted cured; one that still moves is not held, so it
        # comes out (MHA-DT-29, flush both sides, by a punch; MHA-SH-VN-60
        # out of its through ream by a punch from the collar's rear face).
        f"4T. IF 4S BONDED {pinion.PIN_NUMBER}, LEAVE IT UNDISTURBED 24 H TO CURE.",
        "4U. CHECK A PIN BONDED AT 4B OR 4S DOES NOT TURN OR SLIDE BY HAND.",
        "4V. IF ONE DOES, TAKE IT OUT OF ITS HOLE.",
        "4W. IF 4U FAILED, REDO 4B/4C OR 4S/4T AND 4U-4W ON BARE METAL.",
        "4X. TURN MHA-DT-07 ONE FULL REVOLUTION AGAIN: NO BINDING.",
        "4Y. CHECK MHA-DT-11'S END IS NOT BELOW MHA-DT-10 (STRAIGHTEDGE).",
        "4Z. DO NOT FACE THAT END.",
        f"5. SLIDE {CRANK_CHAIN_WHEEL} ON MHA-DT-11, HOLES OVER THE 2X MHA-SH-VN-60.",
        # U33 (user, 2026-09-23): crank hub MHA-DT-31 in the arm and
        # seam-pinned by MHA-DT-VN-59; the MHA-DT-09 cross-hole runs behind
        # the arm through the hub barrel. The seam's size and depth print
        # once, on MHA-DT-06 and MHA-DT-31.  Owner ruling 2026-11-24, fit
        # audit question 21: the hub seat is a slip fit turned to the arm's
        # bore and bonded with LOCTITE 638 (the sheet 1 note: degrease, coat,
        # keep it off running lands, cure before load), held square to its
        # shoulder while it grabs; fit audit 2026-11-23,
        # MHA-DT-06_DT-31.seam_pin: the seam is drilled 5/32 across the cured
        # joint and its pin bonded, not reamed and driven.
        "6. BOND MHA-DT-31 INTO MHA-DT-06 PER THE SHEET 1 LOCTITE 638 NOTE.",
        "6A. AT ONCE, SLIDE IT TO THE SHOULDER BY HAND, SQUARE: FACES FLUSH.",
        "6B. LET THE BOND CURE AS THE SHEET 1 NOTE SAYS BEFORE 6C.",
        "6C. DRILL THE MHA-DT-31/MHA-DT-06 SEAM PIN HOLE PER MHA-DT-31.",
        # FoDtVn1 (#2270, #2380): which end goes out moved here from the pin's
        # sheet; the ground end stays flush, the factory chamfered end leads in
        # (dt_vn_crank_hub_pin_spec).
        "6D. BOND MHA-DT-VN-59 INTO IT FLUSH AS 6, GROUND END OUT.",
        "6E. LET IT CURE AS 6B BEFORE 6F.",
        # Rule 23: the two bonds' bench acceptance, the sheet 1 note's.
        "6F. CHECK MHA-DT-31 AND MHA-DT-VN-59 DO NOT TURN OR SLIDE BY HAND.",
        # D54 (#3646): its remedy.  A cured pair comes apart hot (LOCTITE 638
        # TDS, disassembly); the arm is bright steel and the chain is not on
        # yet, so nothing near forbids the heat (drawing-guidelines rule 23).
        "6G. IF 6F FAILS, AT 250 DEG C PUSH MHA-DT-VN-59 AND MHA-DT-31 OUT.",
        "6H. IF 6F FAILED, REDO FROM 6 ON CLEAN PARTS, A NEW MHA-DT-VN-59.",
        # Round 17 (#0): the fit's parts by drawing number.
        "6J. SLIDE MHA-DT-06 ONTO MHA-DT-11: MHA-DT-31 FRONT FACE FLUSH WITH",
        f"   THE {HUB_FRONT_FACE_DATUM}, PUNCH MARKS ALIGNED.",
        # Rule 23 (rubric sample round 14, #0): the step 5 wheel is captured
        # between the MHA-DT-11 seat collar and the MHA-DT-31 hub rear face
        # (build_dt_drive_train_assembly CRANK_HUB_SPROCKET_AIR, open at the
        # SeatCollar band); this is its bench acceptance.  Round 15 (#1, 2/3
        # runs): the 2X MHA-SH-VN-60 stop it turning, so it only slides.
        f"6K. CHECK THAT {CRANK_CHAIN_WHEEL} SLIDES FREELY ON THE 2X MHA-SH-VN-60 WITH END",
        "   PLAY BETWEEN THE MHA-DT-11 COLLAR AND THE MHA-DT-31 HUB.",
        # #1678: the crankshaft is NOT pre-drilled alone; at assembly, with the
        # hub front face flush on the dome root and punch marks aligned (6J),
        # match-drill #14 through MHA-DT-31's pilot into MHA-DT-11 (6L), then
        # taper-ream 1:48 through both (6M) until the driven pin's MHA-DT-27
        # ring hole clears the hub (dt_crank_hub_notes, dt_crank_pin_ring_spec.
        # PIN_PROUD).  Both drill and taper come from dt_crank_hub_notes.
        f"6L. MATCH-DRILL {HUB_CROSS_HOLE_DRILL} THRU THE MHA-DT-31 PILOT AND MHA-DT-11.",
        f"6M. TAPER-REAM {HUB_CROSS_HOLE_TAPER} THRU MHA-DT-31 AND MHA-DT-11 UNTIL MHA-DT-09",
        "   PUSHED IN BY HAND LEAVES ITS MHA-DT-27 RING HOLE CLEAR OF THE HUB.",
        "6N. DRIVE MHA-DT-09, REMOVABLE BY A TAP ON ITS SMALL END.",
        # Owner ruling 2026-11-08 (#2144 item 9.2): one open strand of jack
        # chain, its end link screwed flat to the arm through its eye, the
        # ring closed with pliers through the far link's eye; the cut length
        # prints on MHA-DT-VN-65's own sheet.
        "6P. SCREW MHA-DT-VN-65 END LINK FLAT TO MHA-DT-06 WITH MHA-DT-VN-70.",
        # Rule 23 (integration proof run 20261109T062834910Z): the anchor
        # screw's bench acceptance.
        "6Q. CHECK THAT MHA-DT-VN-70 IS SEATED AND DOES NOT TURN BY HAND.",
        "6R. THREAD MHA-DT-27 THRU THE MHA-DT-09 HOLE AND THE FAR LINK'S EYE.",
        f"6S. CLOSE MHA-DT-27 WITH PLIERS TO ITS BUTT GAP ({acceptance_ref('ring-butt-gap')}).",
        "6T. HANG MHA-DT-27 FROM THE MHA-DT-09 HEAD: CLEAR OF THE HUB.",
        # Rule 23 (rubric sample round 12, #1): the taper-pinned crank arm's
        # bench acceptance.
        "6U. CHECK THAT MHA-DT-06 DOES NOT TURN OR SLIDE ON MHA-DT-11 BY HAND.",
        # Owner ruling 2026-12-20 (#4694): the MHA-DT-40 cup is epoxied in
        # MHA-DT-08's end with its rim flush; the counterbore is deeper than
        # the cup, so the plate under rim and end face is the axial stop and
        # the #15 drill centres it ([dwg.assembly.retention]).
        "6V. COAT MHA-DT-40'S OD ONLY WITH 30-MINUTE EPOXY.",
        "6W. PUSH MHA-DT-40 INTO MHA-DT-08 ON A #15 DRILL THRU BOTH.",
        "6X. STAND THEM RIM AND END FACE DOWN ON TAPE ON A PLATE: RIM FLUSH.",
        "6Y. AT 1 H, PULL THE #15 DRILL OUT OF MHA-DT-40 AND MHA-DT-08.",
        "6Z. AFTER 24 H, CHECK BY FINGERNAIL THAT THE MHA-DT-40 RIM IS FLUSH.",
        # Owner rulings 2026-12-02 (Q40 B, simplified custom handle) and
        # 2026-12-20 (#4694): MHA-DT-34 is a loose ring; the end play comes
        # from the four printed lengths, none cut to a measured stack.
        # Rule 23: the handle spins on the MHA-DT-32 shoulder, so the screw
        # is staked in the arm's through tap (user ruling 2026-10-15); no
        # threadlocker.
        "7. PASS MHA-DT-32 THRU MHA-DT-40 AND MHA-DT-08, HEAD IN MHA-DT-40.",
        "7A. SLIDE MHA-DT-34 ON MHA-DT-32'S SHOULDER AGAINST MHA-DT-08'S NOSE.",
        "7B. THREAD MHA-DT-32 INTO MHA-DT-06, NO THREADLOCKER, SHOULDER TIGHT.",
        "7C. CHECK MHA-DT-08'S END PLAY ON MHA-DT-32 "
        f"({acceptance_ref('handle-end-play')}).",
        # Every term of the end play is a printed length, so a stack that
        # fails has a part off its sheet.
        "7D. IF 7C FAILED, REPLACE THE PART OFF ITS SHEET",
        "   (MHA-DT-08 WITH MHA-DT-40, MHA-DT-32 OR MHA-DT-34) AND REDO 7-7C.",
        "7E. FILE THE MHA-DT-32 TIP FLUSH TO THE ARM INBOARD FACE.",
        f"7F. STAKE THE TAP MOUTH ONTO IT AT {HANDLE_STAKE_POINTS} (SHEET {FULL_DETAIL_SHEET}).",
        "7G. CHECK THAT MHA-DT-32 DOES NOT TURN BY HAND.",
        "7H. CHECK THAT MHA-DT-08 AND MHA-DT-34 SPIN FREE.",
    )
)

# U34c (user/Main 2026-09-23): pedestals inboard, arbor cut to the measured
# strap span, base holes transferred at assembly; x is set on the mill DRO
# against the hole-table datum, since a square cannot resolve the band.  The
# band protects channel accuracy (error_budget axis_dx), not the cone mesh.
# User ruling 2026-10-20: one reduced-OD brass disc on the FRONT strap; back
# spring directly on gear 19.  A thick front disc moves its strap to the
# front, hence W in the front strap's Y; the back pedestal is then set from
# the actual accepted stack on the spring-gap feeler.  The front pedestal's
# location and clamp run as 8M-8V, so step 9D is the spring-gap set (setting
# table row 4, sheet 14 DETAIL A).  Every DRO target is
# a SETTING_TABLE row on sheet 15.
# The DRO zero every later bank and back-ear setting reads from.
DRO_ZERO_STEP = f"{steps.step_number('cylinder-stack-accepted')}R"
BANK_STEPS = _note_text(
    (
        "ASSEMBLY SEQUENCE - CYLINDER BANK",
        # Owner ruling 2026-11-08 (Pedro): GEAR 0-19 are defined in the sheet 7
        # code key (code_key_text), not by a prose line here.
        "8. WRITE DOWN EACH MHA-DT-12'S MICED THICKNESS, CAM FACE TO BACK FACE.",
        # MHA-CH-00's end-hub leaf charges each gear's own thickness and face
        # width (test_channel_axial_budget), not only the 20-gear stack at 8G:
        # each gear is checked loose, before it goes on the mandrel (delegated
        # ruling 2026-12-06 (Main), no precedent, #2144), and a re-faced or
        # remade gear comes back through 8-8A before the stack is measured
        # again (8K; Codjiflo r5 on #4166).
        "8A. CHECK EACH MHA-DT-12 MICED THICKNESS AND FACE WIDTH PER ITS PRINT.",
        "8B. IF ONE IS OUTSIDE ITS LIMITS, RETURN TO STEP 8 WITH A REMADE GEAR.",
        # Each connecting rod comes pinned to its rocker arm (MHA-CH-00's
        # bench pinning step, cited by key): its ring is captured in the closed
        # cam slot as the next gear goes on, so the pair travels with its gear.
        # Rubric sample round 5: one gear and one pair per line, then repeat.
        "8C. SLIDE GEAR 0, CAM SIDE FRONT, ONTO A 3/8 GROUND SETTING MANDREL LONG",
        "   ENOUGH TO PASS BOTH MHA-DT-02.",
        f"8D. AS EACH GEAR GOES ON, SET ITS {CONNECTING_ROD} CONNECTING ROD AND {ROCKER_ARM}",
        f"   ROCKER ARM PAIR ({RODS_PINNED_REF}) ON ITS CAM.",
        "8E. REPEAT 8C-8D FOR GEARS 1 TO 19 IN ORDER, ALL ALIKE.",
        "8F. CLAMP THE STACK LIGHTLY END TO END, GEAR 0 CAM FACE ON A STOP.",
        f"8G. MEASURE GEAR 19'S BACK FACE ON AN INDICATOR ZEROED ON {STACK_GAUGE_BLOCKS} GAUGE",
        f"   BLOCKS ON THAT STOP: ACCEPT {STACK_GAUGE_BLOCKS} PLUS READING IN {STACK_WINDOW}.",
        # A re-faced or remade gear goes back through 8-8A, then the stack
        # is built and measured again (Codjiflo r5 on #4166).
        "8H. IF LONG, RE-FACE THE THICKEST GEAR'S CAM FACE.",
        "8J. IF SHORT, REMAKE THE THINNEST GEAR.",
        "8K. IF 8H OR 8J RAN, RETURN TO STEP 8 WITH THAT GEAR.",
        "8L. SLIDE THE STACK OFF, GEAR 0 FIRST, EACH GEAR WITH ITS PAIR.",
        # Rubric sample round 9 (rule 22): the base set-up is two actions.
        # #2377: DRO Y reaches ~8.74 in (past PM-30MV's 7.09 in / 180 mm Y
        # reach), so sheet Y lies along mill table X (23 in travel) and sheet X
        # (6.62 in reach) lies along table Y with the X datum face toward the
        # column and the cantilevered base overhang supported.  The tram names
        # its face and what it is trammed to, as 10B does (machinist review
        # of #4617: "PAD" was an undefined label).
        "8M. PUT MHA-FR-01 (NO CONE SET) ON MILL, HOLE-TABLE Y ALONG MILL X.",
        "8N. WITH THE MHA-FR-01 OVERHANG SUPPORTED, TRAM ITS HOLE-TABLE X DATUM FACE "
        "PARALLEL TO MILL X, TOWARD THE COLUMN.",
        "8P. STAND THE FRONT MHA-DT-02 ALONE ON THE MANDREL, ON THE BASE.",
        "8Q. EDGE-FIND BOTH MHA-FR-01 HOLE-TABLE DATUM FACES (SEE ITS PRINT).",
        f"{DRO_ZERO_STEP}. ZERO DRO X AND Y ON THE 8Q DATUM FACES.",
        f"8S. MIC MHA-DT-26: ITS THICKNESS IS W (SETTING TABLE ROW 2, SHEET {SETTING_SHEET}).",
        # One line, as 8U: row 2 names the DRO zero and the edge finder
        # (D36), and 8X re-finds the face the same way.
        "8T. SET THE FRONT MHA-DT-02 INNER FACE TO ITS Y (ROW 2), EDGE-FOUND.",
        "8U. SET THE MANDREL CENTRE TO ITS X (ROW 3), EDGE-FOUND BOTH SIDES.",
        # Owner ruling 2026-11-24, fit audit part 2 C6 ("Yes: set by feel,
        # spot the holes after, tripwire .015."): the pedestal is clamped at
        # its DRO X and Y here, and its MHA-FR-01 seat is spotted through the
        # foot hole only after check 4E has tapped it to its binds (check 4J,
        # per the MHA-FR-01 transfer callout), so the foot's travel never has
        # to cover the cone pivot seat's error.
        "8V. CLAMP THE FRONT MHA-DT-02 TO MHA-FR-01 THERE.",
        # The end-air check (owner ruling 2026-12-06, Pedro, #4192, option b:
        # "(b) Catch it earlier: add an end-air check at MHA-DT-00 right after
        # the bank datum is set (8T), while the bank is still open and nothing
        # is drilled against it; if it fails there, re-set 8S-8T (or re-kit)
        # before going on; CH-00 then only has bracket and span re-sets
        # left."). MHA-CH-00's end-hub air charges the bank's datum at the
        # micrometer's residual on W and the edge finder's band on the front
        # MHA-DT-02 (cylinder_bank_layout.DATUM_CHAIN_STACK;
        # test_channel_axial_budget); both are read again here, clamped and
        # before anything goes on the mandrel, and a failure re-sets the
        # datum from 8S with the pedestal free (the "IF ONE IS OUT" form of
        # 20E-20F). The gears' own terms are kitted at 8A and 8G (re-kit
        # through 8H-8K). One instrument a step, and W re-read on the same
        # micrometer with no printed limit finer than .XXX (machinist review
        # on #4166; row 2's window is N-01's, re-read at 8X).
        "8W. RE-MIC MHA-DT-26: IT STILL READS W.",
        "8X. RE-FIND THE 8T FACE BY EDGE FINDER: ITS Y IS IN ROW 2.",
        "8Y. IF ONE IS OUT, UNCLAMP THE FRONT MHA-DT-02 AND REDO 8S-8Y.",
        "9. FROM THE BACK, LOAD THE MICED MHA-DT-26, THEN GEARS 0 TO 19 CAM SIDE",
        "   FRONT WITH THEIR PAIRS HANGING, THEN MHA-DT-VN-68.",
        # One action with its stop condition, not a check and its remedy.
        "9A. STONE ANY BORE BURR THAT DRAGS ON THE MANDREL.",
        # Support the loaded mandrel until the second pedestal replaces the
        # prop; rubric sample round 9 (rule 22): prop, then close the bank.
        "9B. PROP THE MANDREL BACK END AT BORE HEIGHT ON A V-BLOCK.",
        "9C. PUSH THE BANK UNTIL MHA-DT-26 SEATS ON THE FRONT MHA-DT-02.",
        f"9D. SLIDE THE BACK MHA-DT-02 ON IN PLACE OF THE PROP UNTIL A {BANK_SPRING_FEELER} FEELER",
        "   BESIDE MHA-DT-VN-68, BETWEEN ITS INNER FACE AND GEAR 19'S BACK FACE (SHEET",
        f"   {BANK_SETTINGS_SHEET}, DETAIL A), IS LIGHTLY PINCHED.",
        "9E. SET ITS X (SETTING TABLE ROW 3).",
        # C6: clamped, not screwed, until checks 4R-4S (8V).
        "9F. CLAMP IT TO MHA-FR-01.",
        "9G. REMOVE THE FEELER.",
        # The MHA-FR-01 pivot seat is not cut here on the DRO: step 23
        # transfers it from the MHA-DT-20 pivot bore.
        "9H. MEASURE MHA-DT-02 OUTER FACE TO OUTER FACE.",
        # Round 11: the length plainly, both domes counted.
        f"9J. TURN MHA-DT-13 TO THE 9H SPAN + {inch_text(2.0 * bank.ARBOR_DOME_HEIGHT, 2)} "
        f"({inch_text(bank.ARBOR_DOME_HEIGHT, 2)} DOME EACH END).",
        # The arbor and the setting mandrel are both 3/8 (dt_cylinder_gear_shaft_
        # spec SHAFT_DIA): pushed in end to end, the arbor drives the mandrel
        # out the front and every gear passes onto it in place (machinist
        # review r7/r8 of PR #2640: no step removed the mandrel).
        "9K. PUSH MHA-DT-13 IN FROM THE BACK UNTIL EACH DOME STANDS PROUD "
        f"({acceptance_ref('arbor-dome')}): IT DRIVES THE MANDREL OUT THE FRONT.",
        f"9L. {COVER_BANK}",
        "9M. SPOT MHA-DT-13 THRU EACH MHA-DT-02 TAP WITH #43 DRILL, .02 DEEP.",
        "9N. BLOW OUT THE CHIPS.",
        f"9P. {UNCOVER_BANK}",
        "9Q. RUN THE FRONT MHA-SH-VN-54 IN TIGHT, THEN THE BACK ONE.",
        "9R. CHECK THAT EACH GEAR TURNS FREE BY HAND.",
        # Rule 23 (rubric sample round 12, #0): MHA-DT-13, set in both crowns
        # (9Q), ties the two pedestals into one frame on two screws; the
        # bench check covers all three.
        "9S. CHECK BY HAND THAT MHA-DT-13 AND BOTH MHA-DT-02 DO NOT MOVE.",
        # #936 P1 b, option A (user ruling 2026-09-26): the back MHA-CH-08 ear
        # is DRO-located (rocker_bank_layout.NORTH_EAR_LOCATE_BAND) on the
        # DRO zero, so the cams and the rocker stations share one datum.
        # Nothing bears on it (#3114: the rocker arms float on their shaft
        # and follow their rods); MHA-CH-00 sets the front bracket from it to
        # the ears' span.  Channel assembly MHA-CH-00 cites this step by key
        # (channel_steps.NORTH_BRACKET_SET_REF).  The bracket is a one-screw
        # static clamp: 10P is its rule-23 bench check (rubric sample round 9).
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}. FIT BACK MHA-CH-08, 1 {NORTH_BRACKET_SCREW} (MHA-CH-00, "
        f"{fr_frame_assembly_steps.step_ref(fr_frame_assembly_steps.SUPPORT_SCREWED_KEY)}).",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}A. TURN MHA-FR-01 90 DEG: HOLE-TABLE X ON MILL X, Y DATUM TO COLUMN.",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}B. TRAM MHA-FR-01 Y DATUM FACE PARALLEL TO MILL X.",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}C. ZERO DRO Y ON Y DATUM, DRO X ON BACK MHA-DT-02 LEFT FOOT SIDE.",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}D. STAND MHA-CH-08 ON MHA-FR-05 RAIL, FOOT BACK.",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}E. SET THE EAR INNER FACE TO ITS Y (SETTING TABLE ROW 5, {_step_ref(NORTH_BRACKET_SET_KEY, 'C')} ZERO).",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}F. SET MHA-CH-08 RIGHT SIDE TO X (ROW 6, {_step_ref(NORTH_BRACKET_SET_KEY, 'C')} ZERO, EDGE FINDER).",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}G. CLAMP IT.",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}H. {COVER_BANK}",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}J. DRILL AND TAP THE RAIL THROUGH THE FOOT PER MHA-FR-05 VIEW B.",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}K. {UNCOVER_BANK}",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}L. SCREW THE MHA-CH-08 DOWN WITH THE {NORTH_BRACKET_SCREW}.",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}M. RECHECK Y (ROW 5).",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}N. RECHECK X (ROW 6).",
        f"{steps.step_number(NORTH_BRACKET_SET_KEY)}P. CHECK THAT THE MHA-CH-08 DOES NOT TURN ON MHA-FR-05 BY HAND.",
    )
)

RIG_SEQUENCE_HEADING = "ASSEMBLY SEQUENCE CONT. - PINION RIG"

# The rig's own assembly steps are pinion_rig_fitup's (Codex #858,
# PRRT_kwDOPHDy386mTbPB): each part step, SHAFT DRILL SET, RIG SET and
# COLLAR SET print here, re-wrapped to the field, and every other sheet cites
# them by registry key.  Where a spec's paragraph joins two actions or carries
# a reason, the sheet re-breaks or re-words it (RIG_REWORDINGS; rule 22,
# rubric sample round 9); each replaced phrase must still be the spec's, so
# the two cannot drift.  Unpacking fails loud if the fit-up sequence gains or
# loses a step.
(
    _ARBOR_COLLAR_STEP,
    _DRUM_BOND_STEP,
    _HANDLE_BOND_STEP,
    _CAM_PIN_BOND_STEP,
    _SHAFT_DRILL_STEP,
    _RIG_SET_STEP,
    _COLLAR_SET_STEP,
    _LEVER_PIN_STEP,
) = FITUP.ASSEMBLY_SEQUENCE

# MHA-DT-24's left-right station, in the strap's swing plane (Main's TbPB
# ruling Q2(2) A): the foot hole where the preload gates put it
# (pinion_spring_section; model -X, the sheet 1 FRONT view's RIGHT), the crest
# then bearing on the parked flank.  RIG SET's pad leaf sets the other axis,
# along the bank.  Owner ruling 2026-11-20 (#1037, "B") re-formed the blade so
# the preload and stress window is centred on this station, about +/-0.67 mm.
SPRING_EAST_WEST = (
    f"FOOT HOLE CENTRE RIGHT OF THE MHA-DT-19 AXIS ({acceptance_ref('spring-foot')})"
)

# Sub-step letters: I and O are skipped, as on drawing zones.
_SUB_STEP_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"


def _flat(text: str) -> str:
    """One paragraph of a part spec's soft-wrapped step text."""
    return " ".join(text.split())


def _reworded(text: str, *edits: tuple[str, str]) -> str:
    """A part spec's step with each ``(old, new)`` phrase replaced: a re-break
    (``new`` starts a sub-step line with ``\\n``) or a dropped reason.  Each
    ``old`` must occur exactly once in ``text``, so a spec that stops printing
    it fails loud rather than drifting from this sheet."""
    for old, new in edits:
        if text.count(old) != 1:
            raise AssertionError(f"part step does not print {old!r} once: {text!r}")
        text = text.replace(old, new)
    return text


# Rubric sample round 9 (rule 22): the pinion_rig_fitup paragraphs this sheet
# re-breaks into one action a line or strips of a design reason, keyed by
# step.  The specs keep their own wording; the sheets that cite them cite
# the step number only.
RIG_REWORDINGS: dict[str, tuple[tuple[str, str], ...]] = {
    # MHA-DT-33 and the front strap go on first: neither passes the Ø15
    # head or a bonded drum (Codex #860, PRRT_kwDOPHDy386mTbe7).
    "arbor-collar-pinned": (
        # Rubric sample round 13 (rule 26): "the drum bond" was a private label.
        ("BEFORE THE DRUM BOND: ", f"BEFORE STEP {steps.step_number('drum-bonded')}: "),
        # Machinist review r20 of PR #2735 (rule 26): "pin station" was a coined
        # label the sheet defined in a header line; #2378 match-drills the arbor
        # through the collar's pre-drilled hole at the 1.50 station.
        (
            "TO THE PIN STATION; MATCH-DRILL 1/16 THRU MHA-DT-22 USING MHA-DT-33 AS GUIDE; DRIVE ",
            "TO THE COLLAR PIN POSITION PER MHA-DT-22.\n"
            "MATCH-DRILL 1/16 THRU MHA-DT-22 USING MHA-DT-33 AS GUIDE.\nDRIVE ",
        ),
        # Machinist review r8 of PR #2640 (rule 26): "crown end" was a private
        # label; the back end is plain.
        ("FROM ITS BACK CROWN END", "FROM ITS BACK END"),
        (
            f"THRU BOTH, BOTH ENDS SUB-FLUSH AND THEIR DEPTHS BELOW THE OD WITHIN {COLLAR_PIN_DEPTH_SPREAD} OF EACH OTHER; THEN SLIDE ",
            f"THRU BOTH, SUB-FLUSH ({acceptance_ref('collar-pin-ends')}).\n"
            "CHECK THAT MHA-DT-VN-63 DOES NOT PUSH OUT BY HAND.\n"
            # #4713 (delegated ruling 2026-12-20, Main, owner review #2144;
            # precedent: MHA-DT-13 cut-then-dome, step 9H-9J): MHA-DT-22's back end is cut to fit,
            # its dome root at the back MHA-DT-14's outer face with MHA-DT-01
            # hard on it.  Done here, before the front strap and the bond, so
            # only the pinned collar rides the arbor through the lathe spindle
            # and step 12 degreases after the turning.
            f"SLIDE MHA-DT-01 ON DRY TO ITS VIEW {DRUM_VIEW_LETTER} STATION (SHEET {BANK_SETTINGS_SHEET}).\n"
            "SLIDE THE BACK MHA-DT-14 ON UNTIL IT TOUCHES MHA-DT-01.\n"
            "SCRIBE MHA-DT-22 AT THAT MHA-DT-14'S OUTER FACE.\n"
            "SLIDE BOTH OFF.\n"
            f"TURN MHA-DT-22 TO THE SCRIBE + {inch_text(ARBOR_BACK_CAP_SAG, 2)} "
            f"({inch_text(ARBOR_BACK_CAP_SAG, 2)} DOME, MHA-DT-22 NOTE 4).\n"
            "SLIDE ",
        ),
        ("ON BEHIND IT.", "ON BEHIND MHA-DT-33."),
    ),
    # Keep step 14 to one printed line on sheet 10 so step 11C's collar-pin
    # hand drive-fit check fits without overflowing the left note field.
    "cam-pins-bonded": (
        (
            ", ONE INTO EACH MHA-DT-14 FOLLOWER SEAT WITH LOCTITE 638.",
            ", ONE PER MHA-DT-14 FOLLOWER SEAT, LOCTITE 638.",
        ),
    ),
    # The drum is bonded to the setting MHA-DT-22 prints only as a REF.
    # Round 13: the station is named by its view, not as "the drum station".
    # #2383 (v48 holistic DFM review): a wet drum pushed to a measured
    # station grabs before it is read, so the station is found dry first and
    # held by a stop the wet push closes on: a pin gauge (the shop's ZZ sets)
    # between the drum's front end and the front MHA-DT-14, which already
    # rides the front journal land and is pushed back onto the pinned
    # MHA-DT-33, so the stop needs no reach past the collar and the strap.
    # The parts are degreased first, as 1P-1Q do before their wax, so no
    # solvent carries the wax onto a bond land.  The front land ahead of the
    # drum, open between it and the strap held on the collar, then gets a
    # paste-wax film, so squeeze-out pushed ahead of the drum cannot bond the
    # strap's running land ([dwg.assembly.retention]); the film is wiped off
    # after the cure (the last cure line), as 1V does.  The back land is not
    # waxed: the drum's bore slides over it to the bond, so it is wiped.
    # Codjiflo r1 on #4617: degrease before the wax, wax only the open span.
    "drum-bonded": (
        (
            "SLIDE MHA-DT-22 INTO MHA-DT-01 AND BOND WITH LOCTITE 638, DRUM FRONT END "
            "AT THE DRUM STATION SETTING; WIPE",
            "DEGREASE MHA-DT-01'S BORE AND MHA-DT-22'S BOND LANDS.\n"
            f"SLIDE MHA-DT-01 ON DRY TO ITS VIEW {DRUM_VIEW_LETTER} STATION (SHEET {BANK_SETTINGS_SHEET}).\n"
            "FIND THE PIN GAUGE THAT FILLS ITS GAP TO MHA-DT-14 HELD ON MHA-DT-33.\n"
            f"COAT THE LAND FROM MHA-DT-01 TO MHA-DT-14 WITH {HANDLE_RELEASE}.\n"
            "SLIDE MHA-DT-01 OFF.\n"
            "BOND MHA-DT-22 INTO MHA-DT-01 WITH LOCTITE 638.\n"
            "AT ONCE, PUSH MHA-DT-01 ON UNTIL IT PINCHES THE PIN GAUGE ON MHA-DT-14.\n"
            "REMOVE THE PIN GAUGE.\nWIPE",
        ),
    ),
    # The bond is one step; its cured acceptance prints with the other two
    # rig bonds' after the shared cure (_RIG_BOND_CURE_LINES).
    "handle-bonded": (("; INSTALLED ROD SHALL NOT TURN OR SLIDE BY HAND.", "."),),
    # The pin's position is the instruction; why it bears is not.
    # Round 19: 16C on one line (the possessive, as 21A), so step 23 has room.
    "straps-pinned-to-torque-shaft": (
        (", SO IT BEARS IN BOTH MHA-DT-18 AND CLEARS MHA-DT-16.", "."),
        # R5 machinist review (rule 22): the flush band and the pin depths are
        # their sheet 16 rows.
        (
            f"SET THE MHA-DT-19 REAR END FLUSH WITH THE MHA-DT-18 REAR FACE {FLUSH_SET_TEXT}.",
            "SET MHA-DT-19 FLUSH AT MHA-DT-18'S REAR FACE "
            f"({acceptance_ref('shaft-rear-flush')}).",
        ),
        (
            f"BOTH ENDS {STRAP_PIN_DEPTH_TEXT} BELOW THE MHA-DT-14 EDGES.",
            f"BOTH ENDS BELOW THE MHA-DT-14 EDGES ({acceptance_ref('strap-pin-ends')}).",
        ),
    ),
    "cam-collars-set": (
        (
            f"SET MHA-DT-17'S REAR END FLUSH WITH MHA-DT-18'S REAR FACE {FLUSH_SET_TEXT}.",
            "SET MHA-DT-17 FLUSH AT MHA-DT-18'S REAR FACE "
            f"({acceptance_ref('lift-rod-rear-flush')}).",
        ),
    ),
}

# Delegated ruling 2026-11-26 (Main), no precedent; owner review #2144
# (D54; #3633, #3646): the three rig bonds
# (12-14) cure together, 24 h (the sheet 1 note: LOCTITE 638 TDS, May 2024,
# about 85-90 % of full strength at 24 h on steel at 22-23 C, gap 0.05 mm
# or less; MHA-DT-01 is brass, which the TDS does not cover), before 15
# hangs the straps and 16 pushes the drum.  Each is then accepted by hand,
# and the drum's station, set wet on its pin gauge, is read again.  A part that
# moves is not held, so it pushes out; a drum cured off its station comes
# off only hot (TDS, disassembly), brass on bright steel with no wood, epoxy
# or paint near.  A MHA-DT-15 bond the heat loosens is read by the next check
# (14F), which follows the drum's redo.  Each remedy redoes from 14A, so its
# rebond cures before it is read.  These lines print on this sheet only,
# after step 14, so no part spec or step number changes.
_RIG_BOND_N = {key: steps.step_number(key) for key in ("drum-bonded", "handle-bonded", "cam-pins-bonded")}
# The drum's redo runs to its last sub-step (the wipe), lettered from the
# re-broken step's own line count.
_DRUM_LAST = _SUB_STEP_LETTERS[
    _reworded(_flat(_DRUM_BOND_STEP), *RIG_REWORDINGS["drum-bonded"]).count("\n") - 1
]
_CAM_N = _RIG_BOND_N["cam-pins-bonded"]
_RIG_BOND_CURE_LINES = (
    f"LEAVE THE {_RIG_BOND_N['drum-bonded']}, {_RIG_BOND_N['handle-bonded']} AND {_CAM_N} "
    "BONDS UNDISTURBED 24 H TO CURE.",
    "CHECK THAT MHA-DT-01 DOES NOT TURN OR SLIDE ON MHA-DT-22 BY HAND.",
    f"CHECK THAT MHA-DT-01 IS STILL AT ITS VIEW {DRUM_VIEW_LETTER} STATION (SHEET "
    f"{BANK_SETTINGS_SHEET}).",
    f"IF {_CAM_N}B OR {_CAM_N}C FAILS, AT 250 DEG C TAKE MHA-DT-01 OFF MHA-DT-22.",
    f"IF {_CAM_N}B OR {_CAM_N}C FAILED, REDO "
    f"{_RIG_BOND_N['drum-bonded']}-{_RIG_BOND_N['drum-bonded']}{_DRUM_LAST} AND {_CAM_N}A-{_CAM_N}E "
    "ON BARE METAL.",
    "CHECK THAT MHA-DT-15 DOES NOT TURN OR SLIDE BY HAND.",
    f"IF {_CAM_N}F FAILS, PUSH MHA-DT-15 OUT.",
    f"IF {_CAM_N}F FAILED, REDO {_RIG_BOND_N['handle-bonded']} AND {_CAM_N}A-{_CAM_N}H ON BARE METAL.",
    "CHECK THAT NEITHER MHA-DT-25 TURNS OR SLIDES BY HAND.",
    # MHA-DT-25 sits in a blind seat (no knockout), so one that moves is
    # lifted out by hand, not pushed (Codjiflo r1 on #3721).
    f"IF {_CAM_N}J FAILS, TAKE IT OUT OF ITS SEAT.",
    f"IF {_CAM_N}J FAILED, REDO {_CAM_N} AND {_CAM_N}A-{_CAM_N}L ON BARE METAL.",
    # The drum bond's release film comes off once every cure check passed, as
    # 1V does (Codjiflo r1 on #4617).
    f"WIPE THE {HANDLE_RELEASE} OFF THE FRONT JOURNAL LAND.",
)


def _numbered_step(key: str, text: str) -> str:
    """Print a step with its registry head: each further line of ``text`` is
    one sub-step, lettered 1A, 1B... (drawing-guidelines rule 22)."""
    number = steps.step_number(key)
    first, *rest = text.splitlines()
    return _note_text(
        (
            f"{number}. {first}",
            *(f"{number}{_SUB_STEP_LETTERS[index]}. {line}" for index, line in enumerate(rest)),
        ),
        heading=False,
    )


def rig_steps(*, pivot_blocks: int, cams: int, slotted: int) -> str:
    """The pinion rig's steps, counted from the built assembly."""
    reworded = {
        key: _reworded(text, *RIG_REWORDINGS[key])
        for key, text in (
            ("arbor-collar-pinned", _flat(_ARBOR_COLLAR_STEP)),
            ("drum-bonded", _flat(_DRUM_BOND_STEP)),
            ("handle-bonded", _flat(_HANDLE_BOND_STEP)),
            ("cam-pins-bonded", _flat(_CAM_PIN_BOND_STEP)),
            # A multi-line spec step: its lines are already one-thing lines.
            ("straps-pinned-to-torque-shaft", _SHAFT_DRILL_STEP),
            ("cam-collars-set", _COLLAR_SET_STEP),
        )
    }
    numbered = (
        ("arbor-collar-pinned", reworded["arbor-collar-pinned"]),
        ("drum-bonded", reworded["drum-bonded"]),
        ("handle-bonded", reworded["handle-bonded"]),
        ("cam-pins-bonded", "\n".join((reworded["cam-pins-bonded"], *_RIG_BOND_CURE_LINES))),
        (
            "cluster-hung",
            "JOURNAL THE MHA-DT-22 BACK END IN THE BACK MHA-DT-14 TOP BORE.\n"
            f"HANG BOTH MHA-DT-14 ON MHA-DT-19 THROUGH {pivot_blocks}X MHA-DT-18.",
        ),
        # E-a (user): the straps are pinned to the torque shaft before the
        # cams go on, which leave the pin's left edge 0.38 of air.
        (
            "straps-pinned-to-torque-shaft",
            f"{reworded['straps-pinned-to-torque-shaft']}\n"
            # Rubric sample round 13 (rule 26): "the cluster" named no parts.
            "CHECK THAT MHA-DT-19 AND BOTH MHA-DT-14 SWING FREELY AS ONE IN BOTH "
            "MHA-DT-18.",
        ),
        # Main's TbPB ruling (1), 2026-09-27: the set screws stay loose here;
        # the cam set tightens and stakes them once the cams are set (#1176).
        (
            "cams-and-lever-fitted",
            f"FIT {cams}X MHA-DT-23 AND MHA-DT-16 ON MHA-DT-17 IN BOTH MHA-DT-18.\n"
            "TURN EACH CAM ECCENTRIC DOWN.\n"
            "LEAVE EACH CAM'S MHA-DT-VN-72 SET SCREW LOOSE.\n"
            "SEAT MHA-DT-16 ON MHA-DT-17 TO THE BORE FLOOR.",
        ),
        # U28 corollary (Main 2026-09-23): the rig's left-right locate is its
        # parked tip gap, on the level line of centres, where block travel
        # equals gap change, the pins on the cams.  Owner ruling 2026-11-24,
        # audit part 2 C8 ("Yes, a 3/32 rod."): a 3/32 rod tip to tip
        # (pinion_rig_tip_gap).  RIG SET, next, sets it along the bank.
        # Rubric sample round 9 (rule 22): the locate is one action a line.
        (
            "rig-located",
            "STAND BOTH MHA-DT-18 LOOSE ON BASE MHA-FR-01 (FRAME ASSEMBLY MHA-FR-00) OVER "
            "THEIR UNDRILLED SEATS.\n"
            f"STAND MHA-DT-24 ON THE BASE WITH ITS {SPRING_EAST_WEST}.\n"
            "TURN MHA-DT-24 ABOUT ITS FOOT HOLE UNTIL ITS CREST BEARS ON THE PARKED BACK "
            "MHA-DT-14 FLANK.\n"
            "PARK MHA-DT-16: THE MHA-DT-25 PINS ON THE CAMS UNDER THE SPRING.\n"
            "TURN MHA-DT-01 SO A TOOTH TIP FACES A MHA-DT-12 TOOTH TIP ON THE LEVEL "
            "LINE OF CENTRES.\n"
            f"SLIDE THE RIG IN UNTIL A {TIP_GAP.TIP_GAP_ROD_TEXT} IS SNUG "
            f"BETWEEN THE TIPS ({acceptance_ref('tip-gap')}).\n"
            f"SET THE TIP GAP AS {steps.step_number('rig-located')}D-"
            # Round 15 (#2, rule 26): the stations by gear (sheet 8's key).
            f"{steps.step_number('rig-located')}E AT GEAR 0 AND AT GEAR 19.",
        ),
        # #2367: the seats are spotted (20) and drilled beside the bank, whose
        # pairs hang on their cams, so the bank goes under its cover first.
        ("rig-set", f"{_RIG_SET_STEP}\nCLAMP BOTH MHA-DT-18.\n{COVER_BANK}"),
        # The seats' drill, tap and depth are the MHA-FR-01 transfer callouts'
        # (build_harmonic_base), so the sheet names the print, never a copy.
        # Rubric sample round 13 (#0, rule 22): as the bank did at 8U-8X, the
        # rig and spring come off for the drilling, go back at their 18-19
        # settings, and those settings are rechecked once screwed down.  The
        # 8A-8E reset eases only the MHA-DT-VN-57 rig screws, which cannot move
        # the MHA-DT-24 pad: its 19B gap is reset on its own foot screw
        # (machinist review r8 of PR #2640).  #2367: the cover over the bank
        # (19D) comes off with its chips once the seats are tapped.
        (
            "rig-seats-transferred",
            f"SPOT MHA-FR-01 THRU {slotted} MHA-DT-18 HOLES AND THE MHA-DT-24 FOOT HOLE.\n"
            "LIFT THE RIG AND MHA-DT-24 OFF THE BASE.\n"
            "DRILL AND TAP EACH SEAT PER ITS MHA-FR-01 TRANSFER CALLOUT.\n"
            f"{UNCOVER_BANK}\n"
            f"REFIT THE RIG AND MHA-DT-24 AT THE {steps.step_number('rig-located')}B-"
            f"{steps.step_number('rig-set')}B SETTINGS.\n"
            f"FIT {slotted}X MHA-DT-VN-57 AND 1X MHA-SH-VN-52 AT THE SPRING FOOT.\n"
            f"RECHECK THE {steps.step_number('rig-located')}E TIP GAP AND THE "
            f"{steps.step_number('rig-set')}-{steps.step_number('rig-set')}A FEELER GAPS.\n"
            "IF ONE IS OUT, RESET IT AS CHECKS 8A-8E.\n"
            f"RECHECK THE {steps.step_number('rig-set')}B PAD GAP.\n"
            "IF IT IS OUT, LOOSEN THE SPRING-FOOT MHA-SH-VN-52.\n"
            f"RESET THE PAD AS {steps.step_number('rig-set')}B.\n"
            "TIGHTEN THE SPRING-FOOT MHA-SH-VN-52.",
        ),
        # The cams' phase is set with the lever parked; the cam set then sets
        # each cam along the rod, tightens its set screw and stakes the tap.
        (
            "cam-collars-set",
            f"PUT MHA-DT-16 AT PARK, EACH CAM ECCENTRIC DOWN.\n{reworded['cam-collars-set']}\n"
            # #2367: step 22 match-drills the lever on the rig beside the
            # bank; its cover comes off after the pin's check (22E).
            f"{COVER_BANK}",
        ),
        # Rubric sample round 4: the hole's station, drill and fit read before
        # the match-drill, insert and peen lines that use them.
        (
            "lever-pin-set",
            # Rubric sample round 6 (rule 22): the hole's drill and station
            # fold into the match-drill action; insert, trim and peen are
            # one thing each.  Round 9 (rule 23): the cross pin's bench check.
            # Fit audit F23 (batch-dt/rig/derive_f23.py): the F drilled hub can tilt
            # 2.1 deg on the rod before it is pinned, so the lead holds it
            # square to the rod while the hole is drilled.
            f"{LEVER_PIN_SET_NAME}, GRIP PARKED, {LEVER_NUMBER} HELD SQUARE TO "
            f"{LIFT_ROD_NUMBER} WITH A SQUARE: MATCH-DRILL {LEVER_PIN_HOLE_DRILL} THRU "
            f"{LEVER_NUMBER}'S HUB AT ITS PRINTED STATION AND {LIFT_ROD_NUMBER} TOGETHER.\n"
            f"INSERT {LEVER_PIN_NUMBER}, A SLIDING FIT.\n"
            "TRIM BOTH ENDS.\n"
            f"PEEN BOTH ENDS FLUSH WITH THE HUB (SHEET {FULL_DETAIL_SHEET}).\n"
            f"CHECK THAT {LEVER_NUMBER} DOES NOT TURN OR SLIDE ON {LIFT_ROD_NUMBER} BY HAND.\n"
            f"{UNCOVER_BANK}",
        ),
        # Owner ruling 2026-11-08 (Pedro): step 23 trusts the transfer
        # through the MHA-DT-20 reamed pivot bore, with the cone set at its
        # working position: punch, lift off, spot-drill, drill and tap.  That
        # position is found by feel, where the gears mesh without binding
        # (owner direction 2026-11-11, #2365, superseding the check 4D
        # leaves).  The swing check (23P) is the only acceptance, and
        # DT-00 prints no offset from the pedestal seats (FoFr #2261 owns D1
        # as a transfer).  The stop and lock seats are MHA-FR-01 print holes.
        # Check 5 then sets the swing and clamps it.  Owner ruling 2026-11-24,
        # audit part 2 S1 ("all approved (ticked)"): a seated screw's
        # engagement cannot be read, so each screw's turns from first bite are
        # counted as it goes in and checks 5H and 5K accept the counts (sheet
        # 16), in place of the two depth records PR 2 machinist review round 6
        # had asked for.  The transfer pose is check 5's feel set (5-5A:
        # in to the first bind, eased out in small steps to the first free
        # run, #2585), so
        # the permanent pivot is punched where check 5 will set the swing.
        # With no pivot yet the plate is free in the base plane: gears 0 and
        # 19 sitting fully on their cone gears' faces fixes its slide along
        # the axis (the 7.4528 cone face leaves (7.4528 - 2.9972) / 2 =
        # 2.2278 each side of the MHA-DT-12 toothed face, checked by eye),
        # and the bind at both ends fixes its yaw and offset.
        # Delegated ruling 2026-11-12 (Repitch1038, #2144); precedent: the
        # owner's by-feel direction of 2026-11-11 (#2365).  #1038 re-pitch,
        # on machinist review of point A ("WHERE NO GEAR BINDS" gave no pose
        # and no check).  Owner ruling 2026-11-24, audit part 2 C9 ("Yes: add
        # the look and relax the rest."), its wording changed by delegated
        # ruling 2026-11-24 (Main), no precedent; owner review #2144 (D18),
        # and its leaf by delegated ruling 2026-11-25 (Main), no precedent;
        # replaces D18's .020; owner review #2144 (Codjiflo 3549-r4-13): at
        # that pose, before the clamp, the bushing's air to gear 19 is looked
        # at with a .010 feeler leaf, which every build with its parts in
        # print passes, the leaf's own tolerance charged (0.276 mm least
        # against 0.267, dt_cone_tip_air.look_in_print_air_mm, every source
        # present at the look booked); the 3/64 drill shank (1.191 mm) and
        # the .020 leaf rejected some.  The bushing keeps the full arithmetic
        # stack.  The remedy is its own line (rule 22): the parts whose print
        # errors close that air before the look, now with gear 19's running
        # fit on its MHA-DT-12 sheet and the MHA-DT-39 end screw (both seen
        # by the look since the amendment).
        (
            "other-base-mounting",
            "CONE SET ON THE BASE: SLIDE MHA-DT-20 UNTIL GEARS 0 AND 19 SIT FULLY ON THEIR "
            "CONE GEARS' FACES (LOOK FROM ABOVE).\n"
            "SWING IT IN UNTIL THE GEARS AT BOTH ENDS JUST BIND.\n"
            f"EASE IT OUT SQUARE IN SMALL STEPS UNTIL {CONE_TURN_CRANK_TURNS} CRANK TURNS "
            "RUN FREE.\n"
            f"A FEELER LEAF PASSES BETWEEN MHA-DT-38 AND GEAR 19 ({acceptance_ref('tip-look-leaf')}).\n"
            "IF NOT, MEASURE MHA-DT-04, MHA-DT-05, GEAR 19 (MHA-DT-12), MHA-DT-20, "
            "MHA-DT-21, MHA-DT-38 AND MHA-DT-39 TO THEIR PRINTS.\n"
            "CLAMP MHA-DT-20 TO MHA-FR-01.\n"
            "TRANSFER-PUNCH MHA-FR-01 THRU THE MHA-DT-20 PIVOT BORE.\n"
            "LIFT MHA-DT-20 OFF.\n"
            f"{COVER_BANK}\n"
            "SPOT-DRILL THE PUNCH MARK.\n"
            f"DRILL AND TAP {pivot_screw.THREAD} THERE PER MHA-FR-01.\n"
            f"{UNCOVER_BANK}\n"
            "RUN OILED MHA-DT-VN-52 THRU MHA-DT-20 UNTIL ITS SHOULDER SEATS.\n"
            "RECORD MHA-DT-VN-52'S TURNS FROM FIRST BITE TO SEATED.\n"
            "CHECK THAT MHA-DT-20 SWINGS FREELY UNDER THE HEAD WITH NO SHAKE.\n"
            # Owner ruling 2026-12-08 (Pedro, "(c) relief only when needed",
            # M3), superseding #3363 option B's .010 REF relief: a MHA-DT-20
            # bar at or under the shoulder has no top relief (MHA-DT-20 note
            # 1), and steel shims under the head, stacked here, take up its
            # .000-.007 shake.  The remedy is its own line (rule 22) and names
            # the shims by number: MHA-DT-VN-73, the Precision Brand 25100
            # set, its own modelled part that the BOM lists A/R and the model
            # does not place (the machinist review of the #4203 re-key found
            # them with no number, BOM row or quantity).  Its two rows fit
            # the sheet 11 field because 23D says IF NOT ... TO THEIR PRINTS
            # in two.
            "IF IT SHAKES, REDO "
            f"{_step_ref('other-base-mounting', 'M')}-{_step_ref('other-base-mounting', 'P')} "
            "WITH MHA-DT-VN-73 SHIM WASHERS (.001 STEPS) UNDER THE HEAD.\n"
            "RUN THE MHA-SH-VN-52 SWING STOP INTO MHA-FR-01 UNTIL IT SEATS.\n"
            "RECORD MHA-SH-VN-52'S TURNS FROM FIRST BITE TO SEATED.\n"
            "SWING THE CONE SET IN.\n"
            "RUN MHA-DT-VN-51 IN FINGER-LOOSE THRU THE MHA-DT-20 NOTCH.",
        ),
    )
    # One blank line between the rig's numbered steps, as _note_text does.
    return "\n".join(
        (
            RIG_SEQUENCE_HEADING,
            FEELER_TABLE_NOTE,
            "",
            "\n\n".join(_numbered_step(key, text) for key, text in numbered),
        )
    )


# Each feeler the rig steps and checks print is a leaf, a range of leaves or
# a stack of gage leaves the sheet 15 table lists (rubric sample review of
# v47: no mm in the steps).  Owner ruling C7 (2026-11-24): "no leaf miking".
FEELER_TABLE_NOTE = _note_text(
    (
        # Round 16 (#0): package-wide, not only the rig's.
        f"ALL SET FEELERS AND SHIMS: {FITUP.FEELER_GAGE_NAME} LEAVES, SHEET "
        f"{SETTING_SHEET} TABLE.",
    ),
    heading=False,
)

# The cone swing is set by feel (check 5, cone_set_stack): through one turn of
# the cone set, then accepted through one turn of every MHA-DT-12, the
# slowest turning once per DRUM_TEETH / smallest cone turns of the set.
CONE_TURN_CRANK_TURNS = gear64.TEETH // pinion.TEETH
CHECK_RUN_CRANK_TURNS = CONE_TURN_CRANK_TURNS * drum.TEETH // min(CONE_TEETH)

CHECKS = _note_text(
    (
        f"ASSEMBLY-ONLY FUNCTIONAL CHECKS {CODE_KEY_POINTER}",
        # Rubric sample round 9 (rule 22): one check a line.
        "1. THE CRANK TURNS FREELY THROUGH FULL TURNS.",
        f"1A. ONE CRANK TURN TURNS THE CONE SET {Fraction(pinion.TEETH, gear64.TEETH)} TURN "
        f"({pinion.TEETH}T:{gear64.TEETH}T).",
        # User ruling 2026-09-28: the fixed-centre crank mesh must never bind;
        # no backlash acceptance interval or fit-up target remains.
        "2. MHA-DT-10 TURNS WITHOUT BINDING THROUGH ONE FULL MHA-DT-07 TURN.",
        "2A. MHA-DT-07 CLEARS THE UNRELIEVED MHA-DT-20 TOP THROUGH THAT TURN.",
        # Round 17 (#3): the mesh is set and accepted in checks 4 and 5.
        "2B. EACH CONE GEAR MESHES ITS MHA-DT-12 PER CHECKS 4E, 5 AND 5C.",
        "3. EACH MHA-DT-12 TURNS FREELY ON MHA-DT-13 WITHOUT AXIAL BINDING.",
        # Prove the reversed preload seats on the front disc.
        "3A. PUSH GEAR 0 BACK, LET GO: THE BANK SPRINGS TO THE FRONT MHA-DT-26.",
        # MHA-SH-VN-52 is the DISENGAGED stop (build_cone_swing_platform
        # swing_hardware_geometry): engaged, the plate edge stands >= 2.0 off
        # it. The engaged mesh is SET here with MHA-DT-VN-51, not by the stop.
        # Owner direction 2026-11-11 (#2365), superseding the feeler sets of
        # user ruling 2026-10-10 and owner ruling 2026-11-08: the operator
        # swings the cone set in and out many times and locks it by feel where
        # the gears do not bind (cone_set_stack).  The set is first swung in
        # until a gear just binds and held there, a stated pose (#2587); each
        # pedestal is then tapped either way until the gears at its end just
        # bind, so the arbor lies on a bind near each end.  A gear past a hold
        # rides the line's extension and may run below contact ratio 1; owner
        # ruling 2026-11-14 (Pedro, #2584, option A): accepted, stated in 5C
        # as a plain fact (rule 20; the approval is dt-drive-train.yaml DT-08).
        # The swing then comes in
        # to the first bind and eases out in small steps to the first free
        # run, an observable stop that bounds the loosest centre
        # (cone_set_stack.SET_OFFSET_MAX_MM, #2585).  The pedestals may move
        # only inside their setting-table ranges (#1691 review r4).  A bind is
        # cleared by easing the swing at the binding phase, not by stoning a
        # tip.  One turn of every MHA-DT-12 is one turn of the slowest,
        # CHECK_RUN_CRANK_TURNS crank turns; each drum then makes whole turns,
        # so zeroing (6H) can crank on until the notches return.
        # DT-00 machinist round 1 (rule 22): the pedestals' seating is check 4
        # and the swing's set check 5, each a step a line; MHA-DT-VN-51 stays
        # loose from 4 through 5B.
        "4. PEDESTALS SEATED: LOOSEN MHA-DT-VN-51.",
        "4A. SWING THE CONE SET ON MHA-DT-VN-52 OUT TO THE MHA-SH-VN-52 STOP.",
        "4B. ZERO INDICATORS ON MHA-FR-01: EACH MHA-DT-02 IN X, THE FRONT IN Y.",
        # Owner ruling 2026-11-24, fit audit part 2 C6 ("Yes: set by feel,
        # spot the holes after, tripwire .015."): no DRO recheck.  Each
        # pedestal stands clamped (8V, 9F) until its seat is spotted through
        # its foot hole after 4E (4J) and drilled and tapped with the bank
        # lifted off (4L, the MHA-FR-01 "TRANSFER FROM MHA-DT-02 AT ASSEMBLY"
        # callout).  The hold-down 4C eases and 4F snugs is the clamps the
        # first time and MHA-DT-VN-62 on a redo (5G).  The indicators stand
        # on MHA-FR-01, zeroed at the DRO X/Y (4B), and stay there through
        # the lift-off: 4G records what each reads at the 4E set.  The X
        # readings show how far 4E moved each pedestal: following
        # the transfer-punched cone pivot seat takes at most its whole error
        # (0.249 mm, cone_set_stack) plus the DRO set band (0.127), 0.376 mm,
        # under the .015 (0.381) tripwire, which sends the fitter to that seat
        # (step 23F-23J).  Y is never adjusted in 4E: the front pedestal is
        # snugged at its Y zero (N-01 row 2: 0.022 mm of bushing air).
        "4C. EASE EACH MHA-DT-02'S HOLD-DOWN UNTIL IT MOVES UNDER LIGHT TAPS.",
        "4D. HOLD THE CONE SET SWUNG IN AT THE FIRST BIND.",
        "4E. TAP EACH MHA-DT-02 IN OR OUT UNTIL THE GEARS AT ITS END JUST BIND.",
        "4F. SNUG EACH HOLD-DOWN THERE, THE FRONT MHA-DT-02 AT ITS Y ZERO.",
        f"4G. RECORD EACH INDICATOR: EACH X MUST PASS ({acceptance_ref('pedestal-x-tripwire')}).",
        f"4H. IF NOT, RECHECK THE STEP {_step_ref('other-base-mounting', 'F')}-"
        f"{_step_ref('other-base-mounting', 'K')} PIVOT SEAT BEFORE GOING ON.",
        # Codjiflo round 4 on #3550 (r4-8): the MHA-DT-02 upright stands .35
        # from its foot hole and 4.18 tall, so no drill, tap or wrench reaches
        # the seat with the pedestal on it.  The seat is spotted through the
        # foot hole while the clamps still hold the 4E set (4J); the cone set
        # is swung out and the bank lifted off (4L); the seat, tapped through
        # MHA-FR-01 (its PedestalSeats), is drilled and tapped (4M) and the
        # deck and the foot undersides blown clear, so no chip sits under a
        # foot (4N).  Codjiflo round 6 on #3550 (r6-10): the Ø.180 foot holes
        # over #8 screws let each pedestal float ±.008 or more, so the refit
        # goes on MHA-DT-VN-62 snug and each pedestal is tapped back to its 4G
        # readings, X and the front's Y zero (4R), before MHA-DT-VN-62 is
        # tightened (4S) and accepted on the indicators still holding those
        # 4G readings (4T; Codjiflo r7-14: the 4G readings, not a .015
        # tripwire, are what the tightening must keep) and, rule 23's
        # one-screw static clamp (r4-9, DT-09), by hand (4U).  DT-00
        # machinist round 1 (rule 22): the drill and the blow-out, the
        # tightening and its two checks, are a step each.  4J-4R run on
        # undrilled seats only, so a redo (5G) goes from 4H straight to 4S.
        # #2367 (v48 holistic DFM review): the bank lifts off with the
        # MHA-CH-00 pairs hanging on its cams, so their arms' free ends are
        # first taped into one bundle that comes off and goes back with the
        # bank (4K-4L), no arm swinging on its rod; the tape comes off (4Q)
        # before any check turns the gears and the cams move the pairs.
        # #4715 machinist review (r2, r3): the refit with its snug screws and
        # the untaping are a step each (4P, 4Q), not one step under a
        # condition; 3A went to one line to make the room.
        "4J. UNDRILLED SEATS (4J-4R): 11/64 TRANSFER-PUNCH THRU EACH FOOT HOLE.",
        f"4K. TAPE THE FREE ENDS OF THE {ROCKER_ARM} ARMS TOGETHER.",
        "4L. WITH THE CONE SET SWUNG OUT, LIFT THE BANK AND TAPED ARMS OFF.",
        "4M. DRILL AND TAP THE SEATS PER MHA-FR-01.",
        "4N. BLOW THE DECK AND THE FOOT UNDERSIDES CLEAN.",
        "4P. SET THE BANK BACK ON ITS SEATS, MHA-DT-VN-62 IN SNUG.",
        "4Q. TAKE THE TAPE OFF THE ARMS.",
        "4R. TAP EACH MHA-DT-02 TO ITS 4G READINGS.",
        "4S. TIGHTEN MHA-DT-VN-62.",
        "4T. CHECK THAT THE INDICATORS STILL HOLD THE 4G READINGS.",
        "4U. CHECK THAT NEITHER MHA-DT-02 TURNS OR MOVES BY HAND.",
        "5. CONE SWING SET: SWING IN UNTIL A GEAR JUST BINDS.",
        f"5A. EASE OUT IN SMALL STEPS UNTIL {CONE_TURN_CRANK_TURNS} CRANK TURNS RUN FREE.",
        # Rule 23 (rubric sample round 5): the adjustable clamp's acceptance,
        # the lock's own stop after its colon.
        "5B. TIGHTEN MHA-DT-VN-51 THERE: THE CONE SET DOES NOT SWING BY HAND.",
        # Owner ruling 2026-11-24, audit part 2 C5: the bonded gears'
        # after-cure readings are a record; a bonded gear that hesitates in
        # this run is what strips and re-bonds the tip (step 2J).  A keyed one
        # is not bonded, so 5D sends it to step 3P (Codjiflo round 1 on #3550,
        # delegated ruling 2026-11-24 (Main), no precedent; owner review
        # #2144); the two routes take 5D to two lines.
        f"5C. TURN THE CRANK {CHECK_RUN_CRANK_TURNS} TURNS: THE GEARS MUST NEVER BIND "
        "OR HESITATE (A GEAR OUTSIDE THE TWO 4E BINDS MAY SHAKE).",
        # Rubric sample round 9 (rule 22): the check, its remedy, the hold and
        # the redo are one step each.
        "5D. IF ONE BINDS, LOOSEN MHA-DT-VN-51 THERE "
        f"(A BONDED GEAR HESITATES: STEP {_step_ref('post-and-tip-block', 'J')}, "
        f"A KEYED ONE: STEP {_step_ref('end-play-set', 'W')}).",
        "5E. REDO 5A-5C.",
        # Owner ruling 2026-11-20 (Pedro, #1177: no blind plate hole, so no
        # post dowel; #3085 option B): only the two MHA-DT-VN-61 screws'
        # friction holds MHA-DT-05's yaw, which steps 2V-2X set, so the hold
        # names them beside the pedestals, and a loosened post screw re-sets
        # the post by the remedy step 3V (2P, 2V-2X, then the end play again
        # at 3P-3T) before the checks are redone.  A check cites steps only
        # under a STEP head, so 5G names 3V.  The hold and the redo stay one
        # line each ("A SCREW" is the only screw 5F names).  Rule 22's lint:
        # the hold is stated as a check (no imperative), so 5G's IF is a
        # remedy that follows its check.
        "5F. MHA-DT-02 AND MHA-DT-VN-61 STAY AS SET FROM HERE ON.",
        f"5G. IF ONE LOOSENS, REDO CHECKS 4-8 (A SCREW: STEP {_step_ref('end-play-set', 'V')} FIRST).",
        f"5H. VERIFY MHA-DT-VN-52'S STEP {_step_ref('other-base-mounting', 'N')} TURNS "
        f"({acceptance_ref('pivot-screw-engagement')}).",
        "5J. CHECK THAT MHA-DT-20 AND THE MHA-DT-VN-52 SHOULDER STAY SEATED.",
        f"5K. VERIFY MHA-SH-VN-52'S STEP {_step_ref('other-base-mounting', 'S')} TURNS "
        f"({acceptance_ref('stop-screw-engagement')}).",
        "5L. CHECK THAT ITS HEAD IS FULLY SEATED.",
        # Rubric sample round 2: the notch's reference, the running direction
        # and the sine sense must be readable.  Notches up = cosine mode,
        # turned 90° = sine mode (book pp. 66-67; dimensions.yaml ch14).
        # Owner ruling 2026-11-07 (rubric-sample owner question 1): follow
        # engineerguy video 4, "Operation" (jfH-NbsmvD4).  Forward is
        # clockwise in the sheet 1 FRONT view: the crank arm at 1:51-1:52,
        # gear 4 turning counter-clockwise at 2:16-2:21, and the platen
        # feeding away from the crank at 4:02-4:10 and 10:03.  The sine notch
        # sits level with the axis on the alignment-pinion (MHA-DT-01) side,
        # the left in the FRONT view (7:50-8:15, 8:42-8:48; notches on top
        # = cosines, 7:57-8:12), so the cylinders' outputs read
        # cos(k theta - 90°) = +sin(k theta).
        # Round 13 (rule 4): the platen by its drawing number.
        "6. ZEROING: CRANK FORWARD IS CLOCKWISE IN THE SHEET 1 FRONT VIEW: "
        f"{PLATEN_NUMBER} FEEDS AWAY FROM THE CRANK, AND MHA-DT-12 RUN CLOCKWISE.",
        "6A. SWING THE CONE SET CLEAR AS 4A.",
        "6B. TURN EACH MHA-DT-12 BY HAND UNTIL ITS NOTCH POINTS STRAIGHT UP.",
        # Owner ruling C8: nothing stops the lever, so the fitter turns it
        # until the teeth seat (pinion_rig_tip_gap: the cam still reaches past
        # the standard centre on the 3/32 rod).
        "6C. TURN MHA-DT-16 UNTIL THE TEETH SEAT, NO FORCE.",
        "6D. COSINES: TURN MHA-DT-01 BY MHA-DT-15 UNTIL ALL NOTCHES POINT STRAIGHT "
        "UP, THE MHA-DT-12 FINISHING CLOCKWISE TO TAKE UP PLAY.",
        "6E. SINES: AS 6D, BUT STOP ALL NOTCHES LEVEL ON THE MHA-DT-01 SIDE "
        "(LEFT IN THE FRONT VIEW), A QUARTER TURN SHORT OF THE TOP.",
        # The saved pose is engaged with MHA-DT-VN-51 tight (SETUP_NOTES):
        # zeroing ends by re-setting the swing by feel as check 5 does, then
        # cranks on to whole turns of every drum, so the zero just set returns.
        "6F. RETURN MHA-DT-16 TO PARK.",
        "6G. RE-SET THE CONE SET SWING AS 5-5E.",
        "6H. TURN THE CRANK ON UNTIL EVERY NOTCH IS BACK AS 6D OR 6E.",
        # #4712: the brass leaf's preset is set here by hand (Main, 2026-12-20):
        # it must hold the cam pins on their cams against the swing group's
        # gravity moment, which turns it into mesh.
        "7. PARKED AND ENGAGED, BOTH MHA-DT-25 PINS STAY ON THEIR CAMS.",
        "7A. IF ONE LIFTS, BEND THE MHA-DT-24 BLADE BY HAND TOWARD MHA-DT-14.",
        f"8. PARKED, PINS ON THE CAMS: A {TIP_GAP.TIP_GAP_ROD_TEXT} IS SNUG TIP TO TIP",
        f"   AT GEAR 0 AND AT GEAR 19 ({acceptance_ref('tip-gap')}, SET AT SHEET",
        f"   {CONTINUATION_SHEET}, STEP {steps.step_number('rig-located')}E).",
        "8A. IF ONE IS OUT, EASE THE MHA-DT-VN-57 SCREWS.",
        f"8B. REFIT THE STEP {steps.step_number('rig-set')} LEAVES SNUG.",
        f"8C. RE-SET THE RIG AS STEP {steps.step_number('rig-located')}F.",
        "8D. TIGHTEN MHA-DT-VN-57.",
        "8E. RECHECK THOSE GAPS.",
        "8F. REPEAT CHECKS 7 AND 8.",
    )
)

# Rule 25: the saved pose and every check agree.  MHA-DT-VN-51 clamps the cone
# set's swing and is loosened only for checks 4-6.
SETUP_NOTES = _note_text(
    (
        "SAVED POSE AND FREE MOTIONS",
        "SAVED DEFAULT: CONE SET ENGAGED AND CLAMPED BY MHA-DT-VN-51 (CHECK 5),",
        "MHA-DT-01 PARKED CLEAR, CAMS ECCENTRIC DOWN, CRANK ARM DOWN.",
        "FREE, NEVER LOCKED: CRANK SPIN, PINION SWING, LIFT-ROD/CAM SPIN.",
        "CONE-SET SWING: CLAMPED; LOOSEN MHA-DT-VN-51 ONLY FOR CHECKS 4-6.",
    )
)

INTERFACE_NOTES = _note_text(
    (
        "EXTERNAL INTERFACES (RECEIVING PARTS NOT IN THIS BOM)",
        "BASE MHA-FR-01 (FRAME ASSEMBLY MHA-FR-00) RECEIVES MHA-DT-VN-52, MHA-DT-VN-51,",
        "MHA-SH-VN-52 ({stop} SWING STOP + {foot} SPRING FOOT), {slotted}X MHA-DT-VN-57 AND",
        "{hold_down}X MHA-DT-VN-62.",
        f"PAPER DRIVE MHA-PD-00: {CRANK_CHAIN_WHEEL} CHAIN WHEEL ON MHA-DT-11,",
        # Rubric sample round 14 (rule 23): its retention and acceptance.
        "   PINNED BY 2X MHA-SH-VN-60, HELD ENDWISE BY MHA-DT-31 (STEP "
        f"{steps.step_number('crank-hub-fitted')}K).",
        # Rubric sample round 13 (rule 4): check 6's feed sense names it.
        f"   ITS {PLATEN_NUMBER} PLATEN FEEDS AS CHECK 6 STATES.",
        "FRAME ASSEMBLY MHA-FR-00: ITS MHA-FR-05 RAIL TAKES THE BACK MHA-CH-08 "
        f"AT STEP {steps.step_number(NORTH_BRACKET_SET_KEY)}.",
        "CHANNEL ASSEMBLY MHA-CH-00:",
        f"   ITS {CONNECTING_ROD} CONNECTING RODS AND {ROCKER_ARM} ROCKER ARMS ARE SET ON THE "
        f"MHA-DT-12 CAMS AT STEP {CHANNEL_RODS_SET_AT}.",
        f"   ITS BACK MHA-CH-08 AND ONE {NORTH_BRACKET_SCREW} ARE SET "
        f"AT STEP {steps.step_number(NORTH_BRACKET_SET_KEY)}.",
    )
)

# Main ruling 2026-09-23 on the Fable C6 finding; ISO VG 32 matches the
# fleet's finish notes.
CONSUMABLES_NOTES = _note_text(
    (
        "GENERAL ASSEMBLY NOTES",
        # Every running fit, not only the bank's journals (machinist review of
        # 15cf1dcbc): the crank, cone shaft and rig journals run oiled too.
        "OIL ALL RUNNING JOURNALS AND PIVOTS WITH ISO VG 32",
        "MACHINE OIL. NO THREADLOCKER ON ANY THREAD. RUN EVERY SCREW IN SNUG",
        "UNLESS ITS STEP GIVES ANOTHER SETTING.",
        # Rule 23 (rubric d9f8b0c): one package note may carry the bond's
        # degrease, apply and cure rules; the bonds are part-spec steps.
        # Round 13: every bond cites the note (1N, 1R, 2-2A, 3B, 4B, 4R, 6, 6D, 12-14), so the
        # note names no step range.  D54 (#3633): a station set at a bond is
        # set at once, whichever step sets it, and the cure is at room
        # temperature (TDS: about 65 % at 24 h at 5 C against 85-90 % at 22 C).
        "LOCTITE 638 BONDS: DEGREASE BOTH PARTS; COAT THE "
        "INSERTED PART, NEVER A BLIND SEAT; KEEP IT OFF RUNNING LANDS; SET ANY "
        "STATION AT ONCE, BEFORE IT GRABS; CURE 24 H AT ROOM TEMPERATURE BEFORE "
        "LOADING OR OILING. ACCEPT: THE BONDED PART DOES NOT TURN OR SLIDE BY HAND.",
    )
)

# The steps' FRONT/BACK/LEFT/RIGHT words, keyed once to the sheet 1 FRONT view
# (rubric sample review of v47: compass words needed a private key).  The
# FRONT view is the model's *Back view, looking from the crank end (model -Z)
# toward the cone tip, so its RIGHT is model -X.  Sheet 1's general notes
# field has no line to spare.
DIRECTION_NOTES = _note_text(
    (
        "DIRECTIONS: FRONT, BACK, LEFT AND RIGHT AS SEEN IN THE SHEET 1 FRONT",
        "VIEW, LOOKING FROM THE CRANK END (FRONT) TO THE CONE TIP (BACK).",
    ),
    heading=False,
)


def _split_sequence_chain(
    text: str, *splits: tuple[int | str, str]
) -> tuple[str, ...]:
    """Cut a note block at each (head, continuation heading) in order."""
    pieces = []
    for head, heading in splits:
        piece, text = _split_sequence_notes(text, head, heading)
        pieces.append(piece)
    return (*pieces, text)


# The fields, in reading order (package_note_fields): sheet 7's left field
# carries the direction key, step 1 and step 2's head line, its full-height
# right field 2A-2Y (the spigot's bond round, the post and the tip block)
# and step 3's head line; sheet 8 carries 3A-6L (MHA-PD-00 cites 4 and 5
# on CRANK_SHEET); sheets 9-11 carry 6M-23, each
# field cut at a sub-step by the constants below.  Sub-step splits keep every
# field full once the one-thing lines grew the sequence (rubric sample rounds
# 2 and 4); test_every_note_field_holds_its_stacked_blocks proves each fits.
# Step 3G (#1177/#3085, 2026-11-20) took the right field's last spare line,
# so step 2's head line moved to the left field; #2473's pivot centring and
# reading (2B, 2F) then moved step 3 whole to sheet 8, whose heading names
# the cone set for it.  DT-00 machinist round 1 moved the tip-block dowel
# (3-3E) to step 3's head, so step 6 opened sheet 8's right field.  D54
# (#3633/#3646, 2026-11-26) added the bonds' cure waits, checks and remedies
# (3E-3K, 4B, 4S-4V, 6G-6H, 7C-7F, 14A-14L), so step 3's head line went
# back to sheet 7's spare and every split from 4U on moved back (4U, 6M,
# 8N; the rig's 15, 18B, 22C) to refill sheets 8-11.  #4694's cup bond
# (6V-6Z) moved the bank's splits back (8N, 9H) and the rig's (12B, 14M).
CONE_CONTINUED_FROM = f"{steps.step_number('post-and-tip-block')}A"
CRANK_SHEET_FROM = str(steps.step_number("end-play-set"))
CRANK_SHEET_RIGHT_FROM = f"{steps.step_number('crank-mesh-checked')}S"
CRANK_CONTINUED_FROM = f"{steps.step_number('crank-hub-fitted')}L"
_CRANK_CONTINUED_HEADING = f"ASSEMBLY SEQUENCE CONT. - CRANK {CODE_KEY_POINTER}"
(
    CONE_CRANK_PRIMARY,
    CONE_CRANK_CONTINUED,
    CRANK_SHEET_LEFT,
    CRANK_SHEET_RIGHT,
    CRANK_CONTINUED,
) = _split_sequence_chain(
    CONE_CRANK_STEPS,
    (CONE_CONTINUED_FROM, "ASSEMBLY SEQUENCE CONT. - CONE SET"),
    (
        CRANK_SHEET_FROM,
        f"ASSEMBLY SEQUENCE CONT. - CONE SET AND CRANK {CODE_KEY_POINTER}",
    ),
    (CRANK_SHEET_RIGHT_FROM, "ASSEMBLY SEQUENCE CONT. - CRANK"),
    (CRANK_CONTINUED_FROM, _CRANK_CONTINUED_HEADING),
)
_BANK_CONTINUED_HEADING = "ASSEMBLY SEQUENCE CONT. - CYLINDER BANK"
BANK_CONTINUED_FROM = f"{steps.step_number('cylinder-stack-accepted')}N"
BANK_LAST_FROM = f"{steps.step_number('cylinder-bank-located')}H"
BANK_PRIMARY, BANK_CONTINUED, BANK_LAST = _split_sequence_chain(
    BANK_STEPS,
    (BANK_CONTINUED_FROM, _BANK_CONTINUED_HEADING),
    (BANK_LAST_FROM, f"{_BANK_CONTINUED_HEADING} {CODE_KEY_POINTER}"),
)
# Rounds 19-20: step 23's pivot-seat transfer moved each rig split on; #2470
# moved step 6 to sheet 8, so the bank and rig splits moved on to refill
# sheets 9-11.  Machinist review r8 of PR #2640 lengthened 9T (now 9K) and
# step 20, so the splits moved back (9U, now 9L after C6; 16, 18D, 23), and
# D54's step 14 cure lines moved them back again (15, 18B, 22C).  #2367's
# covers and #2383's drum stop added sheet 12, so the rig splits at whole
# steps: 13 and 16 (sheets 10-11), 20, 21 and 23 (sheets 11-12), step 23
# heading its own field.  Step 18E stays on CONTINUATION_SHEET, where the
# checks' tip-gap reset cites it.  #4713's cut-to-fit lines (11D-11H) moved
# the first split back into step 12, at its wet bond (12E): the dry fit
# stays with the collar on the left, the bond opens the right field.
# #4694's cup bond (6V-6Z) pushed the bank's last lines (9H on) onto sheet
# 10, so the rig splits at 12B (the pin gauge opens the right field) and at
# 14M (the wax wipe opens sheet 11, after step 14's checks and remedies).
RIG_SPLITS = (
    (f"{steps.step_number('drum-bonded')}B", RIG_SEQUENCE_HEADING),
    (
        f"{steps.step_number('cam-pins-bonded')}M",
        f"{RIG_SEQUENCE_HEADING} {CODE_KEY_POINTER}",
    ),
    (str(steps.step_number("rig-seats-transferred")), RIG_SEQUENCE_HEADING),
    (
        str(steps.step_number("cam-collars-set")),
        f"{RIG_SEQUENCE_HEADING} {CODE_KEY_POINTER}",
    ),
    (
        str(steps.step_number("other-base-mounting")),
        "ASSEMBLY SEQUENCE CONT. - CONE SET ON THE BASE",
    ),
)
# The one-thing check lines (rubric sample round 4) run checks 1-5 down
# sheet 13's left field; check 6, the zeroing, heads its right field.
CHECKS_CONTINUED_FROM = "6"
CHECKS_PRIMARY, CHECKS_CONTINUED = _split_sequence_notes(
    CHECKS,
    CHECKS_CONTINUED_FROM,
    "ASSEMBLY-ONLY FUNCTIONAL CHECKS (CONT.)",
)


# ============================ pure helpers ======================================


def _source_fingerprint(path: Path) -> tuple[int, int, str]:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, digest.hexdigest()


def note_field_violations(
    extent: tuple[float, float, float, float],
    field: tuple[float, float, float, float],
) -> list[str]:
    """Name every edge of a note box (x0, y0, x1, y1) that leaves its field."""
    x0, y0, x1, y1 = extent
    left, top, right, bottom = field
    violations = []
    if x0 < left - 1e-6:
        violations.append(f"left {x0 * 1000:.2f} mm < field {left * 1000:.2f}")
    if x1 > right + 1e-6:
        violations.append(f"right {x1 * 1000:.2f} mm > field {right * 1000:.2f}")
    if y1 > top + 1e-6:
        violations.append(f"top {y1 * 1000:.2f} mm > field {top * 1000:.2f}")
    if y0 < bottom - 1e-6:
        violations.append(f"bottom {y0 * 1000:.2f} mm < field {bottom * 1000:.2f}")
    return violations


def bank_setting_caption_violations(
    extent: tuple[float, float, float, float],
    outline: tuple[float, float, float, float],
) -> list[str]:
    """Actual caption ink must retain at least 4 mm below its view.

    ``anchor_note`` steers toward a point; its bounded moves do not promise
    that point. The functional postcondition is measured air, not target error.
    """
    if not all(map(math.isfinite, (*extent, *outline))):
        return ["non-finite caption extent or view outline"]
    findings = []
    gap = outline[1] - extent[3]
    if gap < VIEW_CAPTION_GAP:
        findings.append(
            f"caption is not 4 mm below its view: actual_gap_mm={gap * 1000.0:.6f}, "
            f"view_outline_m={outline!r}"
        )
    return findings


def bank_setting_letter_violations(
    extent: tuple[float, float, float, float],
    centre: tuple[float, float],
    radius: float,
) -> list[str]:
    """Keep the complete identifier at least 4 mm above-left of its circle."""
    if not all(map(math.isfinite, (*extent, *centre, radius))):
        return ["non-finite detail identifier extent or circle"]
    air = (centre[0] - radius - extent[2], extent[1] - centre[1] - radius)
    if min(air) < VIEW_CAPTION_GAP:
        return [
            "detail identifier crowds its boundary circle: "
            f"actual_gaps_mm={tuple(value * 1000.0 for value in air)!r}, "
            f"circle_centre_m={centre!r}, circle_radius_mm={radius * 1000.0:.6f}"
        ]
    return []


def ring_fit_shift(
    outline: tuple[float, float, float, float],
    region: tuple[float, float, float, float],
    *,
    grow: float,
) -> tuple[tuple[float, float], list[str]]:
    """Shift that centres an outline's balloon ring in a region, plus overflows."""
    ring = (outline[0] - grow, outline[1] - grow, outline[2] + grow, outline[3] + grow)
    x0, y0, x1, y1 = region
    ring_w, ring_h = ring[2] - ring[0], ring[3] - ring[1]
    overflows = [
        f"{axis} {size * 1000:.1f} mm > {room * 1000:.1f} mm"
        for axis, size, room in (("width", ring_w, x1 - x0), ("height", ring_h, y1 - y0))
        if size > room
    ]
    shift = (
        (x0 + x1) / 2.0 - (ring[0] + ring[2]) / 2.0,
        (y0 + y1) / 2.0 - (ring[1] + ring[3]) / 2.0,
    )
    return shift, overflows


def ring_keep_out_shift_x(
    outline: tuple[float, float, float, float],
    shift: tuple[float, float],
    *,
    margin: float,
    balloon_radius: float,
    keep_out: tuple[float, float, float, float],
) -> float:
    """The x shift that keeps the balloon ring's low arc left of a keep-out.

    ``_spread_balloons`` puts every balloon centre on the ellipse ``margin``
    outside the (shifted) outline, so the ellipse bounds where a balloon can
    land.  ``keep_out`` is (left, bottom, right, top), already grown by the
    clearance.  Where the ellipse dips low enough for a balloon to reach below
    the keep-out's top, its right-most balloon must stay left of the keep-out:
    returns ``shift[0]`` when that holds, else the shift that just makes it.
    """
    left, _bottom, _right, top = keep_out
    rx = (outline[2] - outline[0]) / 2.0 + margin
    ry = (outline[3] - outline[1]) / 2.0 + margin
    cx = (outline[0] + outline[2]) / 2.0 + shift[0]
    cy = (outline[1] + outline[3]) / 2.0 + shift[1]
    low = (top + balloon_radius - cy) / ry  # sin of the arc's upper edge
    if low <= -1.0:
        return shift[0]
    reach = rx if low >= 0.0 else rx * math.sqrt(1.0 - low * low)
    limit = left - balloon_radius - reach
    return shift[0] if cx <= limit else shift[0] - (cx - limit)


def cluster_ring_fit(
    outline: tuple[float, float, float, float],
    region: tuple[float, float, float, float] = CLUSTER_RING_REGION,
) -> tuple[tuple[float, float], list[str], float]:
    """Shift that fits a cluster view's balloon ring, its overflows, its slide.

    The ring is centred in ``region`` (the cluster's CLUSTER_RING_REGIONS
    entry). A ring reaching below the title block's top, where the block takes
    the sheet's right half, slides left until its low arc clears the block
    (rim-124f: items 5 and 33 landed on it); a slide that pushes it past the
    region's left is an overflow.
    Only the outline's size matters: the shift re-centres wherever it landed.
    """
    shift, overflows = ring_fit_shift(outline, region, grow=CLUSTER_RING_REACH)
    template = DRAWING_TEMPLATES[SPEC.layout]
    keep_out = (
        template.title_block_left_m - CLUSTER_TITLE_BLOCK_CLEARANCE,
        0.0,
        template.width_m,
        template.title_block_top_m + CLUSTER_TITLE_BLOCK_CLEARANCE,
    )
    x = ring_keep_out_shift_x(
        outline,
        shift,
        margin=CLUSTER_BALLOON_MARGIN,
        balloon_radius=BALLOON_DIAMETER / 2.0,
        keep_out=keep_out,
    )
    ring_left = outline[0] + x - CLUSTER_RING_REACH
    if ring_left < region[0]:
        overflows.append(
            f"left {ring_left * 1000:.1f} mm < {region[0] * 1000:.1f} mm "
            "clearing the title block"
        )
    return (x, shift[1]), overflows, x - shift[0]


def cluster_heading(cluster: Cluster) -> str:
    """A cluster sheet's heading text under its sheet name."""
    return f"{CLUSTER_TITLES[cluster]} - EXPLODED ISOMETRIC; ITEMS PER SHEET 2"


def cluster_heading_keep_out(cluster: Cluster) -> tuple[float, float, float, float]:
    """The cluster sheet's heading as (left, bottom, right, top), grown by the
    title-block clearance: its width from its longest line at
    CLUSTER_HEADING_CHAR_WIDTH, its depth from its lines at NOTE_LINE_PITCH
    plus 1 mm (round 12's two lines printed down to 253.5 mm, 0.45 mm under
    the pitch alone)."""
    lines = heading_text(CLUSTER_SHEETS[cluster], cluster_heading(cluster)).splitlines()
    return (
        0.0,
        HEADING_XY[1] - len(lines) * NOTE_LINE_PITCH - 0.001 - CLUSTER_TITLE_BLOCK_CLEARANCE,
        HEADING_XY[0]
        + max(len(line) for line in lines) * CLUSTER_HEADING_CHAR_WIDTH
        + CLUSTER_TITLE_BLOCK_CLEARANCE,
        DRAWING_TEMPLATES[SPEC.layout].height_m,
    )


def _boxes_overlap(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> bool:
    return a[2] > b[0] and a[0] < b[2] and a[3] > b[1] and a[1] < b[3]


RAISED_RING_SEARCH_STEP = 0.0005


def raised_ring_fit(
    outline: tuple[float, float, float, float], cluster: Cluster
) -> tuple[tuple[float, float], list[str], float]:
    """Shift that fits a RAISED_RING_CLUSTERS view's balloon ring, its
    overflows, and how far its centre sits off the region's centre.

    The ring stands as low as its ink clears the title block's top (or, too
    tall for that, against the region's top), then takes the x nearest the
    region's centre where neither the view's box nor any balloon the ellipse
    can carry (``_spread_balloons`` puts each centre on it, the cluster's
    margin outside the outline) touches the title block or the sheet heading.
    Only the outline's size matters: the shift re-centres wherever it landed.
    """
    margin = CLUSTER_BALLOON_MARGINS[cluster]
    radius = BALLOON_DIAMETER / 2.0
    reach = margin + radius
    x0, y0, x1, y1 = CLUSTER_RING_REGIONS[cluster]
    width, height = outline[2] - outline[0], outline[3] - outline[1]
    ring_w, ring_h = width + 2.0 * reach, height + 2.0 * reach
    overflows = [
        f"{axis} {size * 1000:.1f} mm > {room * 1000:.1f} mm"
        for axis, size, room in (("width", ring_w, x1 - x0), ("height", ring_h, y1 - y0))
        if size > room
    ]
    template = DRAWING_TEMPLATES[SPEC.layout]
    keep_outs = (
        (
            template.title_block_left_m - CLUSTER_TITLE_BLOCK_CLEARANCE,
            0.0,
            template.width_m,
            template.title_block_top_m + CLUSTER_TITLE_BLOCK_CLEARANCE,
        ),
        cluster_heading_keep_out(cluster),
    )
    cy = max(y0, keep_outs[0][3]) + ring_h / 2.0
    if cy + ring_h / 2.0 > y1:
        cy = y1 - ring_h / 2.0
    centre = (x0 + x1) / 2.0
    rx, ry = width / 2.0 + margin, height / 2.0 + margin
    arc = [(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in range(360)]

    def clear(cx: float) -> bool:
        if cx - ring_w / 2.0 < x0 or cx + ring_w / 2.0 > x1:
            return False
        boxes = [(cx - width / 2.0, cy - height / 2.0, cx + width / 2.0, cy + height / 2.0)]
        for cos_a, sin_a in arc:
            bx, by = cx + rx * cos_a, cy + ry * sin_a
            boxes.append((bx - radius, by - radius, bx + radius, by + radius))
        return not any(_boxes_overlap(box, keep) for box in boxes for keep in keep_outs)

    def shift_to(cx: float) -> tuple[float, float]:
        return (cx - (outline[0] + outline[2]) / 2.0, cy - (outline[1] + outline[3]) / 2.0)

    if overflows:
        return shift_to(centre), overflows, 0.0
    for n in range(int((x1 - x0) / RAISED_RING_SEARCH_STEP) + 1):
        for cx in (centre + n * RAISED_RING_SEARCH_STEP, centre - n * RAISED_RING_SEARCH_STEP):
            if clear(cx):
                return shift_to(cx), overflows, cx - centre
    return shift_to(centre), ["no centre clears the heading and the title block"], 0.0


def fit_cluster_ring(
    outline: tuple[float, float, float, float], cluster: Cluster
) -> tuple[tuple[float, float], list[str], float]:
    """The cluster's ring fit: raised_ring_fit or cluster_ring_fit."""
    if cluster not in RAISED_RING_CLUSTERS:
        return cluster_ring_fit(outline, CLUSTER_RING_REGIONS[cluster])
    shift, overflows, slide = raised_ring_fit(outline, cluster)
    if cluster == "cone-set" and not overflows:
        region = cone_tip_detail_region(tuple(v + shift[i % 2] for i, v in enumerate(outline)))
        room = region[2] - region[0]
        if room < CONE_TIP_DETAIL_MIN_RING_WIDTH:
            overflows = [
                f"detail {CONE_TIP_DETAIL_LETTER} room {room * 1000:.1f} mm < "
                f"{CONE_TIP_DETAIL_MIN_RING_WIDTH * 1000:.1f} mm"
            ]
    return shift, overflows, slide


def cone_tip_detail_region(
    parent_outline: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Where the cone tip detail's balloon ring may stand on sheet 4, as
    (x0, y0, x1, y1): right of the fitted 1:3 view's ring, over the title
    block plus a caption line, and inside the frame by the clearance
    RAISED_RING_TOP keeps."""
    template = DRAWING_TEMPLATES[SPEC.layout]
    parent_reach = CLUSTER_BALLOON_MARGINS["cone-set"] + BALLOON_DIAMETER / 2.0
    return (
        parent_outline[2] + parent_reach + CONE_TIP_DETAIL_RING_GAP,
        template.title_block_top_m
        + CLUSTER_TITLE_BLOCK_CLEARANCE
        + CONE_TIP_DETAIL_CAPTION_ALLOWANCE,
        template.width_m - (template.height_m - RAISED_RING_TOP),
        RAISED_RING_TOP,
    )


def cone_tip_detail_fit(
    outline: tuple[float, float, float, float],
    placed: tuple[float, float],
    region: tuple[float, float, float, float],
) -> tuple[tuple[float, float], tuple[float, float]]:
    """The largest CONE_TIP_DETAIL_SCALE_LADDER scale, from ``placed`` down,
    whose balloon ring fits ``region``, and the shift that centres the ring
    there.  ``outline`` is the view's at ``placed``; only its size matters.
    Raises naming every scale's overflow when even the last does not fit."""
    x0, y0, x1, y1 = outline
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    findings = []
    ladder = CONE_TIP_DETAIL_SCALE_LADDER
    for scale in ladder[ladder.index(placed) :]:
        k = (scale[0] / scale[1]) / (placed[0] / placed[1])
        hw, hh = (x1 - x0) / 2.0 * k, (y1 - y0) / 2.0 * k
        shift, overflows = ring_fit_shift(
            (cx - hw, cy - hh, cx + hw, cy + hh), region, grow=CONE_TIP_DETAIL_REACH
        )
        if not overflows:
            return scale, shift
        findings.append(f"{_scale_text(scale)}: {'; '.join(overflows)}")
    raise ValueError(
        f"cone tip detail: no ladder scale fits its balloon ring right of the 1:3 view "
        f"({' | '.join(findings)})"
    )


def cone_tip_detail_boundary(
    detail_outline: tuple[float, float, float, float],
    detail_origin: tuple[float, float],
    parent_origin: tuple[float, float],
    ratio: float,
) -> tuple[tuple[float, float], float]:
    """The detail's boundary circle on the 1:3 view: (centre, radius), sheet m.

    Both views show one explode in one orientation, so the parts' outline
    centre, read from the model origin's projection in the detail
    (``detail_origin``), lies ``ratio`` (parent scale over detail scale) as
    far from that origin's projection in the parent; the circle takes the
    outline's half-diagonal at that ratio plus its pad."""
    x0, y0, x1, y1 = detail_outline
    centre = (
        parent_origin[0] + ((x0 + x1) / 2.0 - detail_origin[0]) * ratio,
        parent_origin[1] + ((y0 + y1) / 2.0 - detail_origin[1]) * ratio,
    )
    half_diagonal = math.hypot(x1 - x0, y1 - y0) / 2.0
    return centre, half_diagonal * ratio + CONE_TIP_DETAIL_BOUNDARY_PAD


def cone_tip_boundary_clear_of_balloons(
    centre: tuple[float, float],
    radius: float,
    detail_outline: tuple[float, float, float, float],
    ratio: float,
    balloons: Sequence[tuple[float, float]],
) -> float:
    """The boundary radius, sheet m, shrunk until its line clears every 1:3
    view balloon circle (centres ``balloons``) by the clearance.  The
    half-diagonal circle is the box's; the parts' ink seldom reaches its
    corners, so it may shrink to the box's longer half-side (at the parent's
    scale, plus the pad), which still spans the parts' extent along it.
    Raises when that floor is reached."""
    x0, y0, x1, y1 = detail_outline
    floor = max(x1 - x0, y1 - y0) / 2.0 * ratio + CONE_TIP_DETAIL_BOUNDARY_PAD
    # A line moved to exactly ``reach`` inside a balloon clears it: the
    # nanometre keeps rounding from striking it again.
    reach = BALLOON_DIAMETER / 2.0 + CONE_TIP_DETAIL_BOUNDARY_CLEARANCE
    strike = reach - 1e-9
    for _ in range(len(balloons) + 1):
        struck = [
            distance
            for distance in (math.dist(balloon, centre) for balloon in balloons)
            if abs(distance - radius) < strike
        ]
        if not struck:
            return radius
        radius = min(struck) - reach
        if radius < floor:
            break
    raise RuntimeError(
        "cone tip detail: its boundary circle cannot clear the 1:3 view's balloons "
        f"above the parts' half-side ({floor * 1000.0:.1f} mm)"
    )


def _segment_meets_box(
    segment: LeaderSegment, box: tuple[float, float, float, float]
) -> bool:
    """Whether a straight leader run touches a box (Liang-Barsky clip)."""
    low, high = 0.0, 1.0
    dx, dy = segment.x1 - segment.x0, segment.y1 - segment.y0
    for p, q in (
        (-dx, segment.x0 - box[0]),
        (dx, box[2] - segment.x0),
        (-dy, segment.y0 - box[1]),
        (dy, box[3] - segment.y0),
    ):
        if p == 0.0:
            if q < 0.0:
                return False
            continue
        t = q / p
        if p < 0.0:
            low = max(low, t)
        else:
            high = min(high, t)
        if low > high:
            return False
    return True


def cone_tip_letter_corner(
    centre: tuple[float, float],
    radius: float,
    size: tuple[float, float],
    balloons: Sequence[tuple[float, float]],
    leaders: Sequence[LeaderSegment],
) -> tuple[float, float]:
    """The boundary letter's top-left corner, sheet m: on the first
    CONE_TIP_DETAIL_LETTER_ANGLES side whose box, just outside the circle,
    clears every 1:3 view balloon circle (centres ``balloons``) and leader by
    the clearance.  Raises when no side does."""
    width, height = size
    reach = radius + CONE_TIP_DETAIL_LETTER_OFFSET + math.hypot(width, height) / 2.0
    clear = CONE_TIP_DETAIL_LETTER_CLEARANCE
    balloon_r = BALLOON_DIAMETER / 2.0
    for degrees in CONE_TIP_DETAIL_LETTER_ANGLES:
        x = centre[0] + reach * math.cos(math.radians(degrees))
        y = centre[1] + reach * math.sin(math.radians(degrees))
        box = (x - width / 2.0, y - height / 2.0, x + width / 2.0, y + height / 2.0)
        grown = (box[0] - clear, box[1] - clear, box[2] + clear, box[3] + clear)
        if any(
            _boxes_overlap(grown, (bx - balloon_r, by - balloon_r, bx + balloon_r, by + balloon_r))
            for bx, by in balloons
        ):
            continue
        if any(_segment_meets_box(segment, grown) for segment in leaders):
            continue
        return box[0], box[3]
    raise RuntimeError(
        "cone tip detail: every side of its boundary circle meets a balloon or leader"
    )



def cone_tip_detail_caption(
    scale: tuple[float, float], sheet_scale: tuple[float, float]
) -> str:
    """Its label (rule 9: the scale only where it differs from the sheet's);
    it shows the BOM's teeth- and thread-free configuration, which sheet 1's
    heading promises only at 1:2 and smaller, so it says so."""
    name = view_label(f"DETAIL {CONE_TIP_DETAIL_LETTER}", scale, sheet_scale)
    return f"{name} - TEETH AND THREADS OMITTED"


def _scale_text(scale: tuple[float, float]) -> str:
    return f"{scale[0]:g}:{scale[1]:g}"


def view_label(name: str, scale: tuple[float, float], sheet_scale: tuple[float, float]) -> str:
    """Rule 9: a view's label carries its scale only when it differs from the
    sheet's (rubric sample round 11 refused every repeated one)."""
    return name if tuple(scale) == tuple(sheet_scale) else f"{name} {_scale_text(scale)}"


def cluster_ring_scale(
    outline: tuple[float, float, float, float],
    placed: tuple[float, float],
    *,
    label: str,
    cluster: Cluster | None = None,
) -> tuple[float, float]:
    """The largest ladder scale, from ``placed`` down, whose balloon ring fits.

    ``outline`` is the view's outline at ``placed``; a view's outline scales
    with its scale, and the fit reads only its size (``fit_cluster_ring`` for
    ``cluster``, else cluster_ring_fit in the shared region).
    Raises naming every scale's overflow when none on the ladder fits.
    """
    if placed not in CLUSTER_SCALE_LADDER:
        raise ValueError(f"{label}: scale {_scale_text(placed)} is not on the ladder")
    x0, y0, x1, y1 = outline
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    findings = []
    for scale in CLUSTER_SCALE_LADDER[CLUSTER_SCALE_LADDER.index(placed) :]:
        k = (scale[0] / scale[1]) / (placed[0] / placed[1])
        hw, hh = (x1 - x0) / 2.0 * k, (y1 - y0) / 2.0 * k
        scaled = (cx - hw, cy - hh, cx + hw, cy + hh)
        _shift, overflows, _slide = (
            cluster_ring_fit(scaled) if cluster is None else fit_cluster_ring(scaled, cluster)
        )
        if not overflows:
            return scale
        findings.append(f"{_scale_text(scale)}: {'; '.join(overflows)}")
    raise ValueError(
        f"{label}: no ladder scale fits the balloon ring in the cluster region "
        f"({' | '.join(findings)})"
    )


def full_detail_scale(
    outline: tuple[float, float, float, float],
    placed: tuple[float, float],
    *,
    region: tuple[float, float, float, float] = FULL_DETAIL_REGION,
) -> tuple[float, float]:
    """The largest FULL_DETAIL_SCALE_LADDER scale whose view fits ``region``.

    ``outline`` is the view's outline at ``placed``; only its size matters
    (the build then centres the view in the region). Raises naming every
    scale's overflow when even 1:2 does not fit: shrinking further would put
    the view under the simplified-view threshold, so that is a layout ruling,
    not a fallback.
    """
    width, height = outline[2] - outline[0], outline[3] - outline[1]
    room_w, room_h = region[2] - region[0], region[3] - region[1]
    findings = []
    for scale in FULL_DETAIL_SCALE_LADDER:
        k = (scale[0] / scale[1]) / (placed[0] / placed[1])
        overflows = [
            f"{axis} {size * k * 1000:.1f} mm > {room * 1000:.1f} mm"
            for axis, size, room in (("width", width, room_w), ("height", height, room_h))
            if size * k > room
        ]
        if not overflows:
            return scale
        findings.append(f"{_scale_text(scale)}: {'; '.join(overflows)}")
    raise ValueError(
        "no full-detail scale fits the drive train in its sheet field "
        f"({' | '.join(findings)})"
    )


def centre_shift(
    outline: tuple[float, float, float, float],
    region: tuple[float, float, float, float],
) -> tuple[float, float]:
    """The sheet-space shift that centres ``outline`` in ``region``."""
    return (
        (region[0] + region[2]) / 2.0 - (outline[0] + outline[2]) / 2.0,
        (region[1] + region[3]) / 2.0 - (outline[1] + outline[3]) / 2.0,
    )


def balloon_attachment_violations(
    records: Sequence[tuple[str, str, tuple[str, ...]]],
    expected: dict[str, str],
) -> list[str]:
    """Findings for balloons whose attached component is not their BOM item,
    or whose item SolidWorks could not resolve (``?`` or no text)."""
    findings = []
    seen: dict[str, int] = {}
    for name, item, stems in records:
        if not balloon_item_resolved(item):
            findings.append(f"{name} shows unresolved item {item!r}")
            continue
        if len(stems) != 1:
            findings.append(f"{name} (item {item}) attaches to {list(stems)!r}")
            continue
        stem = stems[0]
        seen[stem] = seen.get(stem, 0) + 1
        want = expected.get(stem)
        if want is None:
            findings.append(f"{name} (item {item}) attaches to unballooned {stem}")
        elif want != item:
            findings.append(f"{name} shows item {item} but attaches to {stem} (item {want})")
    for stem, item in sorted(expected.items()):
        if seen.get(stem, 0) != 1:
            findings.append(
                f"{stem} (item {item}) carries {seen.get(stem, 0)} balloons, expected 1"
            )
    return findings


def bom_row_fit(requested: float, actual: float) -> Literal["short", "exact", "grown"]:
    """Classify a persisted BOM row height against the requested height."""
    if actual < requested - BOM_HEIGHT_TOLERANCE:
        return "short"
    if actual <= requested + BOM_HEIGHT_TOLERANCE:
        return "exact"
    return "grown"


def bom_split_row(data_rows: int) -> int:
    """Data rows in the FIRST column: the smaller half, so the first piece never
    grows into the reference view below it; the second has open paper below.
    (#948 ruling R's MHA-DT-VN-68 made the count odd: 28 rows met the view.)"""
    if data_rows < 2:
        raise ValueError("a split BOM needs at least two data rows")
    return data_rows // 2


def bom_extent_violations(
    anchor: tuple[float, float],
    width: float,
    height: float,
) -> list[str]:
    """Name every way a top-left-anchored BOM piece leaves its paper budget."""
    template = DRAWING_TEMPLATES[SPEC.layout]
    left, top = anchor
    right = left + width
    bottom = top - height
    clearance = BOM_SHEET_CLEARANCE
    violations = []
    if left < clearance:
        violations.append(f"left edge {left * 1000:.3f} mm is off the sheet")
    if right > template.width_m - clearance:
        violations.append(
            f"right edge {right * 1000:.3f} mm passes "
            f"{(template.width_m - clearance) * 1000:.3f} mm"
        )
    if top > template.height_m - clearance:
        violations.append(
            f"top edge {top * 1000:.3f} mm passes "
            f"{(template.height_m - clearance) * 1000:.3f} mm"
        )
    title_block_floor = template.title_block_top_m + clearance
    if right > template.title_block_left_m and bottom < title_block_floor:
        violations.append(
            f"bottom edge {bottom * 1000:.3f} mm enters the title block "
            f"(floor {title_block_floor * 1000:.3f} mm)"
        )
    if bottom < clearance:
        violations.append(f"bottom edge {bottom * 1000:.3f} mm is off the sheet")
    ref_left, ref_top, ref_right, _ref_bottom = BOM_REFERENCE_FIELD
    if left < ref_right and right > ref_left and bottom < ref_top:
        violations.append(
            f"bottom edge {bottom * 1000:.3f} mm enters the BOM reference field "
            f"(top {ref_top * 1000:.3f} mm)"
        )
    return violations


def bom_reference_iso_violations(outline: tuple[float, ...]) -> list[str]:
    """Hold the reference view within its reserved field below BOM piece 1."""
    return note_field_violations(tuple(outline), BOM_REFERENCE_VIEW_FIELD)


def cluster_members(
    instances: Sequence[Instance],
) -> dict[Cluster, tuple[str, ...]]:
    """Component names per drawing cluster; each occurrence sits in exactly one."""
    members: dict[Cluster, list[str]] = {cluster: [] for cluster in CLUSTERS}
    for instance in instances:
        owners = [c for c, keys in CLUSTERS.items() if instance_selector(instance) in keys]
        if not owners:
            raise ValueError(f"{instance.name}: family {instance.stem!r} has no cluster")
        if len(owners) != 1:
            raise ValueError(f"{instance.name}: family in clusters {owners!r}")
        members[owners[0]].append(instance.name)
    return {cluster: tuple(sorted(names)) for cluster, names in members.items()}


def instance_counts(instances: Sequence[Instance]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for instance in instances:
        counts[instance.stem] = counts.get(instance.stem, 0) + 1
    return counts


def bom_components(counts: dict[str, int]) -> tuple[str, ...]:
    """The BOM families the model carries, in cluster order."""
    ordered = [component_stem(key) for keys in CLUSTERS.values() for key in keys]
    seen: list[str] = []
    for stem in ordered:
        if stem in counts and stem not in seen:
            seen.append(stem)
    return tuple(seen)


def source_violations(counts: dict[str, int]) -> list[str]:
    """Refusals for a source whose families the package cannot represent."""
    findings = []
    unknown = unclassified_stems(sorted(counts))
    if unknown:
        findings.append(f"unclassified or retired families {unknown!r}")
    required = set(BOM_PART_NUMBERS) - PENDING_STEMS - set(AS_REQUIRED_STEMS)
    missing = sorted(required - set(counts))
    if missing:
        findings.append(f"released families missing from the model {missing!r}")
    return findings


def cone_station_rows(
    gears: Sequence[tuple[float, str]],
) -> list[tuple[int, str]]:
    """(station, configuration) front (-z) to back from (world z mm, config)."""
    ordered = sorted(gears)
    return [(index, config) for index, (_z, config) in enumerate(ordered, start=1)]


def code_key_text(rows: Sequence[tuple[int, str]], cylinder_gears: int) -> str:
    """The package's labelled code key (owner ruling 2026-11-08, Pedro): the
    MHA-DT-03 codes as the model configures them, by station front to back
    (``rows``, from the placed cone gears), two columns, GEAR 0 to the last of
    the ``cylinder_gears`` MHA-DT-12, counted from the front, and steps 1T
    and 2D's phasing comb and its blades (a shop tool on its own print, no
    BOM row)."""
    code = rows[0][1]
    digits = "N" * (len(code) - 1)
    half = (len(rows) + 1) // 2
    lines = [
        CODE_KEY_HEADING,
        f"{code[0]}{digits} = MHA-DT-03 WITH {digits} TEETH, BY STATION, FRONT TO BACK:",
    ]
    for left, right in zip(rows[:half], [*rows[half:], None]):
        text = f"STN {left[0]:>2}  {left[1]}"
        if right is not None:
            text += f"      STN {right[0]:>2}  {right[1]}"
        lines.append(text)
    lines.append(
        f"GEAR 0-{cylinder_gears - 1} = MHA-DT-12 FROM THE FRONT, GEAR 0 ON MHA-DT-26."
    )
    lines.append(f"{PHASING_COMB} = PHASING COMB, A BLADE IN A TOOTH SPACE OF EACH GEAR.")
    return "\n".join(lines)


def heading_text(sheet_number: int, text: str = "") -> str:
    """A sheet heading: the drawing number and sheet name, then ``text``."""
    lines = [f"{DRAWING_NUMBER} - {SHEET_NAMES[sheet_number - 1]}"]
    if text:
        lines.append(text)
    return "\n".join(lines)


def general_notes_field(
    heading_bottom: float, iso_top: float
) -> tuple[float, float, float, float]:
    """Sheet 1's general-notes field: under the heading, over the isometric."""
    return (
        ASSEMBLED_HEADING_XY[0],
        heading_bottom - NOTE_BLOCK_GAP,
        NOTE_FIELD_RIGHT[2],
        iso_top + GENERAL_NOTES_ISO_GAP,
    )


class NoteField(NamedTuple):
    """One fixed-text note field: ``blocks`` stack top-down inside ``bounds``."""

    sheet: int
    label: str
    bounds: tuple[float, float, float, float]
    blocks: tuple[tuple[str, str], ...]


def package_note_fields(facts: SourceFacts) -> tuple[NoteField, ...]:
    """Every note field the package stacks, in placement order.

    Sheet 1's bounds here are nominal (the heading's lines at NOTE_LINE_PITCH
    under ASSEMBLED_HEADING_XY, the isometric's top at ASSEMBLED_ISO_TOP); its
    placement re-derives them from the measured heading and isometric.
    """
    heading_lines = len(heading_text(1, ASSEMBLED_HEADING).splitlines())
    # Step 1B slides the keyed MHA-DT-03 gears; T024, T018 and T012 are bonded.
    keyed_gears = facts.count("dt-cone-gear") - len(ROUND_BORE_TEETH)
    rig_first, rig_second, rig_third, rig_fourth, rig_fifth, rig_last = _split_sequence_chain(
        rig_steps(
            pivot_blocks=facts.count("dt-pinion-pivot-block"),
            cams=facts.count("dt-pinion-cam"),
            slotted=facts.count("dt-vn-slotted-screw"),
        ),
        *RIG_SPLITS,
    )
    (
        (rig_second_from, _),
        (rig_third_from, _),
        (rig_fourth_from, _),
        (rig_fifth_from, _),
        (rig_last_from, _),
    ) = RIG_SPLITS

    def cont(head: int | str, where: str) -> str:
        return f"\nCONT. STEP {head}: {where}."

    right = "RIGHT FIELD"

    def sheet(number: int) -> str:
        return f"SHEET {number}"

    return (
        NoteField(
            1,
            "sheet 1 general notes field",
            general_notes_field(
                ASSEMBLED_HEADING_XY[1] - heading_lines * NOTE_LINE_PITCH,
                ASSEMBLED_ISO_TOP,
            ),
            (("general assembly notes", CONSUMABLES_NOTES),),
        ),
        NoteField(
            SEQUENCE_SHEET,
            f"sheet {SEQUENCE_SHEET} left note field",
            SEQUENCE_LEFT_FIELD,
            (
                ("direction key", DIRECTION_NOTES),
                (
                    "cone set sequence",
                    CONE_CRANK_PRIMARY.format(keyed_gears=keyed_gears)
                    + cont(CONE_CONTINUED_FROM, right),
                ),
            ),
        ),
        NoteField(
            SEQUENCE_SHEET,
            f"sheet {SEQUENCE_SHEET} right note field",
            NOTE_FIELD_RIGHT,
            (
                (
                    "cone set sequence continuation",
                    CONE_CRANK_CONTINUED + cont(CRANK_SHEET_FROM, sheet(CRANK_SHEET)),
                ),
                ("saved pose", SETUP_NOTES),
            ),
        ),
        NoteField(
            CRANK_SHEET,
            f"sheet {CRANK_SHEET} left note field",
            NOTE_FIELD_LEFT,
            (
                (
                    "crank sequence",
                    CRANK_SHEET_LEFT + cont(CRANK_SHEET_RIGHT_FROM, right),
                ),
            ),
        ),
        NoteField(
            CRANK_SHEET,
            f"sheet {CRANK_SHEET} right note field",
            ISO_RIGHT_FIELD,
            (
                (
                    "crank hub sequence",
                    CRANK_SHEET_RIGHT + cont(CRANK_CONTINUED_FROM, sheet(BANK_SHEET)),
                ),
            ),
        ),
        NoteField(
            BANK_SHEET,
            f"sheet {BANK_SHEET} left note field",
            NOTE_FIELD_LEFT,
            (
                ("crank sequence continuation", CRANK_CONTINUED),
                ("cylinder bank sequence", BANK_PRIMARY + cont(BANK_CONTINUED_FROM, right)),
            ),
        ),
        NoteField(
            BANK_SHEET,
            f"sheet {BANK_SHEET} right note field",
            ISO_RIGHT_FIELD,
            (
                (
                    "cylinder bank sequence continuation",
                    BANK_CONTINUED + cont(BANK_LAST_FROM, sheet(FIT_SHEET)),
                ),
            ),
        ),
        NoteField(
            FIT_SHEET,
            f"sheet {FIT_SHEET} left note field",
            NOTE_FIELD_LEFT,
            (
                ("back bracket sequence", BANK_LAST),
                (
                    "pinion rig sequence",
                    rig_first + cont(rig_second_from, right),
                ),
            ),
        ),
        NoteField(
            FIT_SHEET,
            f"sheet {FIT_SHEET} right note field",
            ISO_RIGHT_FIELD,
            (
                (
                    "pinion rig sequence continuation",
                    rig_second
                    + cont(rig_third_from, sheet(CONTINUATION_SHEET)),
                ),
            ),
        ),
        NoteField(
            CONTINUATION_SHEET,
            f"sheet {CONTINUATION_SHEET} left note field",
            NOTE_FIELD_LEFT,
            (
                (
                    "pinion rig sequence, second continuation",
                    rig_third + cont(rig_fourth_from, right),
                ),
            ),
        ),
        NoteField(
            CONTINUATION_SHEET,
            f"sheet {CONTINUATION_SHEET} right note field",
            ISO_RIGHT_FIELD,
            (
                (
                    "pinion rig sequence, third continuation",
                    rig_fourth + cont(rig_fifth_from, sheet(CONE_BASE_SHEET)),
                ),
            ),
        ),
        NoteField(
            CONE_BASE_SHEET,
            f"sheet {CONE_BASE_SHEET} left note field",
            NOTE_FIELD_LEFT,
            (
                (
                    "pinion rig sequence, fourth continuation",
                    rig_fifth + cont(rig_last_from, right),
                ),
            ),
        ),
        NoteField(
            CONE_BASE_SHEET,
            f"sheet {CONE_BASE_SHEET} right note field",
            ISO_RIGHT_FIELD,
            (
                ("cone set mounting", rig_last),
            ),
        ),
        NoteField(
            CHECKS_SHEET,
            f"sheet {CHECKS_SHEET} left note field",
            NOTE_FIELD_LEFT,
            (
                (
                    "functional checks",
                    CHECKS_PRIMARY
                    + f"\nCONT. CHECK {CHECKS_CONTINUED_FROM}: RIGHT FIELD.",
                ),
            ),
        ),
        NoteField(
            CHECKS_SHEET,
            f"sheet {CHECKS_SHEET} right note field",
            ISO_RIGHT_FIELD,
            (
                ("functional checks continuation", CHECKS_CONTINUED),
            ),
        ),
        NoteField(
            SETTING_SHEET,
            f"sheet {SETTING_SHEET} station table field",
            STATION_TABLE_FIELD,
            (
                (
                    "code key",
                    code_key_text(facts.cone_rows(), facts.count("dt-cylinder-gear")),
                ),
            ),
        ),
        NoteField(
            SETTING_SHEET,
            f"sheet {SETTING_SHEET} interface notes field",
            INTERFACE_FIELD,
            (
                (
                    "external interfaces",
                    INTERFACE_NOTES.format(
                        slotted=facts.count("dt-vn-slotted-screw"),
                        foot=facts.role_count(FOOT_SCREW_SELECTOR),
                        stop=facts.role_count(SWING_STOP_SCREW_SELECTOR),
                        hold_down=facts.count("dt-vn-pedestal-hold-down-screw"),
                    ),
                ),
            ),
        ),
    )


# ============================ COM helpers =======================================


def _activate_sheet(adapter: Any, name: str) -> None:
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    if not ddoc.ActivateSheet(name):
        raise RuntimeError(f"failed to activate drawing sheet {name!r}")
    current = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
    if current is None:
        raise RuntimeError("drawing has no current sheet after activation")
    actual = str(current.GetName() or "")
    if actual != name:
        raise RuntimeError(f"active drawing sheet is {actual!r}, expected {name!r}")


def _stack_note_field(
    adapter: Any,
    blocks: tuple[tuple[str, str], ...],
    field: tuple[float, float, float, float],
    *,
    label: str,
) -> list[str]:
    """Stack note blocks top-down in one field; return every field violation."""
    left, top, _right, _bottom = field
    y = top
    findings = []
    for block_label, text in blocks:
        note = add_note_block(adapter, text, (left, y), label=block_label)
        extent = anchor_note(
            adapter, note, (left + NOTE_FIELD_INSET, y - NOTE_FIELD_INSET), label=block_label
        )
        violations = note_field_violations(extent, field)
        _telemetry.event(
            "drawing.note_field",
            field=label,
            block=block_label,
            extent_mm=tuple(value * 1000.0 for value in extent),
            violations=tuple(violations),
        )
        if violations:
            findings.append(f"{label}: {block_label} leaves its note field: " + "; ".join(violations))
        y = extent[1] - NOTE_BLOCK_GAP
    return findings


def _stack_sheet_note_fields(adapter: Any, facts: SourceFacts, sheet: int) -> list[str]:
    """Stack every ``package_note_fields`` field of one fixed-field sheet."""
    findings = []
    for field in package_note_fields(facts):
        if field.sheet == sheet:
            findings += _stack_note_field(
                adapter, field.blocks, field.bounds, label=field.label
            )
    return findings


def table_box_violations(
    box: tuple[float, float, float, float], *, label: str
) -> list[str]:
    """A sheet 15 table stays above the note floor, off the station table
    and over the interface notes."""
    x0, y0, x1, y1 = box
    station = STATION_TABLE_FIELD
    findings = []
    if y0 < NOTE_FIELD_LEFT[3]:
        findings.append(f"{label} runs {(NOTE_FIELD_LEFT[3] - y0) * 1000.0:.1f} mm below its floor")
    if x1 > station[0] and y0 < station[1] and y1 > station[3]:
        findings.append(f"{label} overlaps the cone station table field")
    if x0 < INTERFACE_FIELD[2] and y0 < INTERFACE_FIELD[1]:
        findings.append(
            f"{label} runs {(INTERFACE_FIELD[1] - y0) * 1000.0:.1f} mm into the interface notes field"
        )
    return findings


def _place_setting_sheet(adapter: Any, facts: SourceFacts) -> list[str]:
    """The setting and feeler stack tables, then the cone station table
    beside them."""
    _activate_sheet(adapter, SHEET_NAMES[SETTING_SHEET - 1])
    _heading(adapter, SETTING_SHEET)
    _reference_iso(adapter, caption="FINISHED ASSEMBLY", label="setting reference isometric")
    findings = []
    top = SETTING_TABLE_TOP
    for title, header, rows, label in (
        (SETTING_TABLE_TITLE, SETTING_TABLE_HEADER, SETTING_TABLE_ROWS, "setting table"),
        (FEELER_STACK_TITLE, FEELER_STACK_HEADER, FEELER_STACK_ROWS, "feeler stack table"),
    ):
        box = insert_general_table(
            adapter,
            title=title,
            header=header,
            rows=rows,
            top_left=(SETTING_TABLE_LEFT, top),
            label=label,
        )
        findings += table_box_violations(box, label=f"sheet {SETTING_SHEET} {label}")
        top = box[1] - SETTING_TABLE_GAP
    return findings + _stack_sheet_note_fields(adapter, facts, SETTING_SHEET)


# Sheet 16's reference view, padded, as on every sheet: its caption prints
# under the outline, and the acceptance table must stay clear of both.
ACCEPTANCE_REFERENCE_KEEP_OUT = (
    REFERENCE_ISO_CENTER[0] - REFERENCE_ISO_HALF_OUTLINE - REFERENCE_ISO_GAP,
    REFERENCE_ISO_CENTER[1] + REFERENCE_ISO_HALF_OUTLINE + REFERENCE_ISO_GAP,
)


def acceptance_table_violations(box: tuple[float, float, float, float]) -> list[str]:
    """Sheet 16's table stays above the note floor and off the reference view."""
    _x0, y0, x1, _y1 = box
    findings = []
    if y0 < NOTE_FIELD_LEFT[3]:
        findings.append(
            f"sheet {ACCEPTANCE_SHEET} acceptance table runs "
            f"{(NOTE_FIELD_LEFT[3] - y0) * 1000.0:.1f} mm below its floor"
        )
    left, top = ACCEPTANCE_REFERENCE_KEEP_OUT
    if x1 > left and y0 < top:
        findings.append(f"sheet {ACCEPTANCE_SHEET} acceptance table overlaps the reference view")
    return findings


def _place_acceptance_sheet(adapter: Any) -> list[str]:
    """Sheet 16: the setting table's fits and acceptances rows."""
    _activate_sheet(adapter, SHEET_NAMES[ACCEPTANCE_SHEET - 1])
    _heading(adapter, ACCEPTANCE_SHEET)
    _reference_iso(adapter, caption="FINISHED ASSEMBLY", label="acceptance reference isometric")
    box = insert_general_table(
        adapter,
        title=ACCEPTANCE_TABLE_TITLE,
        header=ACCEPTANCE_TABLE_HEADER,
        rows=ACCEPTANCE_TABLE_ROWS,
        top_left=(SETTING_TABLE_LEFT, NOTE_FIELD_LEFT[1]),
        label="acceptance table",
    )
    return acceptance_table_violations(box)


def _view_outline(view: Any) -> tuple[float, float, float, float]:
    outline = tuple(float(value) for value in _early_bound(view, "IView").GetOutline())
    if len(outline) != 4 or outline[2] <= outline[0] or outline[3] <= outline[1]:
        raise RuntimeError(f"view has an invalid outline {outline!r}")
    return outline


def _set_view_scale(
    adapter: Any, view: Any, scale: tuple[float, float], *, label: str
) -> None:
    """Re-scale a placed drawing view and read the scale back."""
    view = _early_bound(view, "IView")
    view.ScaleRatio = double_array([float(scale[0]), float(scale[1])])
    adapter.currentModel.EditRebuild3()
    ratio = tuple(float(value) for value in view.ScaleRatio)
    if len(ratio) != 2 or abs(ratio[0] / ratio[1] - scale[0] / scale[1]) > 1e-9:
        raise RuntimeError(f"{label}: view scale reads {ratio!r}, expected {scale!r}")


def _shift_view(adapter: Any, view: Any, delta: tuple[float, float], *, label: str) -> None:
    """Move a drawing view by a sheet-space delta and read the move back."""
    view = _early_bound(view, "IView")
    before = tuple(float(value) for value in view.Position)
    target = (before[0] + delta[0], before[1] + delta[1])
    if not view.SetViewPosition(double_array(list(target)), False):
        raise RuntimeError(f"{label}: SetViewPosition refused {target!r}")
    adapter.currentModel.EditRebuild3()
    after = tuple(float(value) for value in view.Position)
    if math.dist(after, target) > 1e-6:
        raise RuntimeError(f"{label}: view moved to {after!r}, expected {target!r}")


def _caption_under(adapter: Any, view: Any, text: str, *, label: str) -> None:
    """A caption centred under a view's outline."""
    outline = _view_outline(view)
    note = add_note_block(adapter, text, (outline[0], outline[1]), label=label)
    extent = note_extent(adapter, note, label=label)
    width = extent[2] - extent[0]
    anchor_note(
        adapter,
        note,
        ((outline[0] + outline[2]) / 2.0 - width / 2.0, outline[1] - VIEW_CAPTION_GAP),
        label=label,
    )


# A balloon's ``GetPosition`` is an anchor, not its circle centre: integ3 (farm
# run 20260925T012343624Z, key d7ea6d8d9e79) read the centre behind every leader
# start at a constant (+4.0, -1.7) mm from it, sd 0.3 mm over 40 balloons. One
# balloon whose offset strays this far from its sheet's mean is logged loud.
BALLOON_ANCHOR_SCATTER_WARN_M = 0.001
# Leaders this close count as crossed in both uncross passes. The audit calls a
# crossing only past 0.1 mm, and integ1's 375/385 was 0.32 mm past, so sub-mm
# scatter between two reads must not decide whether a pair gets swapped.
UNCROSS_NEAR_MARGIN_M = 0.001
# A near (not crossed) pair is swapped only when that shortens the two leaders
# by more than this; the strict decrease is what bounds the swap count.
UNCROSS_MIN_GAIN_M = 1e-5


def _balloon_annotations(balloons: list[Any]) -> dict[str, Any]:
    """Each balloon's ``IAnnotation`` keyed by its note name (``DetailItemN``)."""
    annotations = {}
    for balloon in balloons:
        note = _early_bound(balloon, "INote")
        annotations[str(note.GetName() or "")] = _early_bound(
            note.GetAnnotation(), "IAnnotation"
        )
    return annotations


def _balloon_attachment(annotation: Any, name: str) -> tuple[float, float]:
    """The last point of a balloon's leader, sheet meters: where it lands."""
    points = tuple(float(value) for value in (annotation.GetLeaderPointsAtIndex(0) or ()))
    if len(points) < 6:
        raise RuntimeError(f"{name}: balloon leader is unreadable: {points!r}")
    return points[-3], points[-2]


def _placed_balloon_leaders(
    adapter: Any, annotations: dict[str, Any]
) -> dict[str, list[LeaderSegment]]:
    """Each balloon's registered leader, read off COM (``GetLeaderPointsAtIndex``)."""
    leaders = {}
    for name, annotation in annotations.items():
        segments = leader_segments_of(annotation, label=name, kind="note", owner="")
        if not segments:
            raise RuntimeError(f"{name}: balloon leader is unreadable")
        leaders[name] = segments
    return leaders


def _sheet_balloon_segments(
    adapter: Any, sheet_name: str, annotations: dict[str, Any]
) -> list[LeaderSegment]:
    """The balloons' leaders of one sheet as placed, read after activating it."""
    _activate_sheet(adapter, sheet_name)
    return [
        segment
        for segments in _placed_balloon_leaders(adapter, annotations).values()
        for segment in segments
    ]


def _audit_balloon_leaders(
    segments: list[LeaderSegment], annotations: dict[str, Any]
) -> dict[str, list[LeaderSegment]]:
    """The given balloons' leaders out of a flat leader read, keyed by balloon
    name; any other leader in the read is dropped."""
    leaders: dict[str, list[LeaderSegment]] = {}
    for segment in segments:
        name = segment.label.split(" ", 1)[0]
        if name in annotations:
            leaders.setdefault(name, []).append(
                LeaderSegment(
                    name, segment.kind, segment.x0, segment.y0, segment.x1, segment.y1
                )
            )
    return leaders


def _leader_ends(segments: list[LeaderSegment]) -> tuple[tuple[float, float], tuple[float, float]]:
    """``(start on the balloon rim, attachment)`` of one balloon's leader."""
    return (segments[0].x0, segments[0].y0), (segments[-1].x1, segments[-1].y1)


def _leader_centre(segments: list[LeaderSegment]) -> tuple[float, float]:
    """The balloon centre behind its leader: SolidWorks starts it on the rim, radially."""
    (sx, sy), (ax, ay) = _leader_ends(segments)
    reach = math.hypot(ax - sx, ay - sy)
    if reach == 0.0:
        return sx, sy
    radius = BALLOON_DIAMETER / 2.0
    return sx - (ax - sx) * radius / reach, sy - (ay - sy) * radius / reach


def _point_segment_gap(x: float, y: float, segment: LeaderSegment) -> float:
    dx, dy = segment.x1 - segment.x0, segment.y1 - segment.y0
    span = dx * dx + dy * dy
    t = 0.0 if span == 0.0 else ((x - segment.x0) * dx + (y - segment.y0) * dy) / span
    t = min(1.0, max(0.0, t))
    return math.hypot(x - segment.x0 - t * dx, y - segment.y0 - t * dy)


def _turn(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _segment_gap(a: LeaderSegment, b: LeaderSegment) -> float:
    """Closest approach of two segments; 0 when they cross."""
    d1 = _turn(b.x0, b.y0, b.x1, b.y1, a.x0, a.y0)
    d2 = _turn(b.x0, b.y0, b.x1, b.y1, a.x1, a.y1)
    d3 = _turn(a.x0, a.y0, a.x1, a.y1, b.x0, b.y0)
    d4 = _turn(a.x0, a.y0, a.x1, a.y1, b.x1, b.y1)
    if d1 * d2 < 0.0 and d3 * d4 < 0.0:
        return 0.0
    return min(
        _point_segment_gap(a.x0, a.y0, b),
        _point_segment_gap(a.x1, a.y1, b),
        _point_segment_gap(b.x0, b.y0, a),
        _point_segment_gap(b.x1, b.y1, a),
    )


def _crossed_balloons(leaders: dict[str, list[LeaderSegment]]) -> list[tuple[str, str]]:
    """Balloon pairs the audit's own predicate calls crossed."""
    segments = [segment for run in leaders.values() for segment in run]
    return [(c.a.label, c.b.label) for c in find_leader_leader_crossings(segments)]


def _near_balloons(
    leaders: dict[str, list[LeaderSegment]],
) -> list[tuple[float, float, str, str]]:
    """``(gap, swap gain, a, b)`` for leaders within the near margin, closest first.

    Leaders sharing an attachment converge by design (the audit exempts them),
    so they are not near pairs. The gain is how much a slot swap would shorten
    the two centre-to-attachment runs.
    """
    near = []
    for first, second in combinations(sorted(leaders), 2):
        a_start, a_attach = _leader_ends(leaders[first])
        b_start, b_attach = _leader_ends(leaders[second])
        if math.dist(a_attach, b_attach) < UNCROSS_NEAR_MARGIN_M:
            continue
        gap = min(_segment_gap(a, b) for a in leaders[first] for b in leaders[second])
        if gap >= UNCROSS_NEAR_MARGIN_M:
            continue
        a_centre = _leader_centre(leaders[first])
        b_centre = _leader_centre(leaders[second])
        gain = (math.dist(a_centre, a_attach) + math.dist(b_centre, b_attach)) - (
            math.dist(b_centre, a_attach) + math.dist(a_centre, b_attach)
        )
        near.append((gap, gain, first, second))
    return sorted(near)


def _next_balloon_swap(
    leaders: dict[str, list[LeaderSegment]],
) -> tuple[str, str, str] | None:
    """``(a, b, reason)`` of the next slot swap, or None when the ring is settled.

    A crossed pair always goes: swapping two crossing straight leaders strictly
    shortens their summed length (triangle inequality). A near pair goes only
    when the swap shortens them by ``UNCROSS_MIN_GAIN_M``, so every swap lowers
    the ring's total leader length and the swaps cannot cycle.
    """
    crossed = _crossed_balloons(leaders)
    if crossed:
        return (*crossed[0], "crossing")
    for _gap, gain, first, second in _near_balloons(leaders):
        if gain > UNCROSS_MIN_GAIN_M:
            return first, second, "near"
    return None


def _swap_balloon_slots(adapter: Any, a: Any, b: Any, *, label: str, names: str) -> None:
    pa = tuple(float(value) for value in a.GetPosition())
    pb = tuple(float(value) for value in b.GetPosition())
    if not (a.SetPosition(*pb) and b.SetPosition(*pa)):
        raise RuntimeError(f"{label}: cannot swap balloons {names}")
    rebuild_drawing(adapter, label=f"{label} swap")


def _uncross_balloons(
    adapter: Any,
    annotations: dict[str, Any],
    read: Callable[[], dict[str, list[LeaderSegment]]],
    *,
    label: str,
) -> tuple[list[tuple[str, str, str]], dict[str, list[LeaderSegment]]]:
    """Swap slots until no pair is crossed or swappably near; the final read too."""
    swaps: list[tuple[str, str, str]] = []
    leaders = read()
    for _attempt in range(len(annotations) ** 2):
        swap = _next_balloon_swap(leaders)
        if swap is None:
            break
        first, second, reason = swap
        _swap_balloon_slots(
            adapter,
            annotations[first],
            annotations[second],
            label=label,
            names=f"{first} and {second}",
        )
        swaps.append(swap)
        leaders = read()
    return swaps, leaders


def _log_balloon_anchor_offsets(
    annotations: dict[str, Any], leaders: dict[str, list[LeaderSegment]], *, label: str
) -> None:
    """Record each balloon's centre-behind-its-leader minus its ``GetPosition``.

    The offset is expected constant across a sheet (integ3); one balloon off the
    sheet mean by over ``BALLOON_ANCHOR_SCATTER_WARN_M`` is a leader the audit
    and the ring disagree on, so it WARNs by name.
    """
    offsets = []
    for name, annotation in annotations.items():
        centre = _leader_centre(leaders[name])
        anchor = tuple(float(value) for value in annotation.GetPosition())[:2]
        offsets.append((name, centre[0] - anchor[0], centre[1] - anchor[1]))
    if not offsets:
        return
    mean_x = sum(row[1] for row in offsets) / len(offsets)
    mean_y = sum(row[2] for row in offsets) / len(offsets)
    rows = tuple(
        (
            name,
            round(dx * 1000.0, 2),
            round(dy * 1000.0, 2),
            round(math.hypot(dx - mean_x, dy - mean_y) * 1000.0, 2),
        )
        for name, dx, dy in offsets
    )
    sd = math.sqrt(sum((row[3] / 1000.0) ** 2 for row in rows) / len(rows))
    _telemetry.event(
        "drawing.balloon_anchor_offset",
        label=label,
        mean_dx_mm=round(mean_x * 1000.0, 2),
        mean_dy_mm=round(mean_y * 1000.0, 2),
        sd_mm=round(sd * 1000.0, 2),
        max_deviation_mm=max(row[3] for row in rows),
        offsets=rows,
    )
    stray = [row for row in rows if row[3] > BALLOON_ANCHOR_SCATTER_WARN_M * 1000.0]
    summary = (
        f"{label}: {len(rows)} balloon centre(s) sit ({mean_x * 1000.0:+.2f}, "
        f"{mean_y * 1000.0:+.2f}) mm off their anchors, sd {sd * 1000.0:.2f} mm"
    )
    if not stray:
        _telemetry.info(summary)
        return
    listed = ", ".join(f"{row[0]} {row[3]:.2f} mm" for row in stray)
    _telemetry.warn(f"{summary}; off the sheet mean: {listed}")


def _describe_near(near: list[tuple[float, float, str, str]]) -> str:
    return ", ".join(f"{a}/{b} {gap * 1000.0:.2f} mm" for gap, _gain, a, b in near)


def _uncross_balloon_leaders(adapter: Any, balloons: list[Any], *, label: str) -> None:
    """Swap the ring slots of any two balloons whose leaders cross or nearly do.

    Leaders are read exactly as the layout audit reads them
    (``_leader_segments_of``); ``_final_balloon_uncross`` stays the authority.
    """
    annotations = _balloon_annotations(balloons)
    swaps, leaders = _uncross_balloons(
        adapter,
        annotations,
        lambda: _placed_balloon_leaders(adapter, annotations),
        label=label,
    )
    _log_balloon_anchor_offsets(annotations, leaders, label=label)
    _telemetry.event("drawing.balloon_uncross", label=label, swaps=tuple(swaps))
    _telemetry.info(f"{label}: uncrossed balloon leaders with {len(swaps)} swap(s)")
    crossed = _crossed_balloons(leaders)
    if crossed:
        pairs = ", ".join(f"{a}/{b}" for a, b in crossed)
        _telemetry.warn(f"{label}: leaders still cross after {len(swaps)} swap(s): {pairs}")
    near = _near_balloons(leaders)
    if near:
        _telemetry.warn(f"{label}: leaders left within the near margin: {_describe_near(near)}")


def _final_balloon_uncross(
    adapter: Any,
    sheet_name: str,
    annotations: dict[str, Any],
    *,
    read_segments: Callable[[Any, str], list[LeaderSegment]] | None = None,
) -> None:
    """Uncross a sheet's balloons once every view on it is final.

    The leaders are read after ``_activate_sheet``. A crossing the
    placement-time pass could not see (a view regenerated since, sub-mm
    scatter between reads) is swapped here; one that survives the quadratic
    cap raises by name. A near pair the swap would not shorten is only warned.
    Crossings with non-balloon leaders are the layout audit's to report
    (``leader-crosses-leader`` on the exported PDF).
    """
    read = read_segments or (
        lambda adapter, sheet_name: _sheet_balloon_segments(adapter, sheet_name, annotations)
    )
    swaps, leaders = _uncross_balloons(
        adapter,
        annotations,
        lambda: _audit_balloon_leaders(read(adapter, sheet_name), annotations),
        label=sheet_name,
    )
    _telemetry.event("drawing.balloon_final_uncross", sheet=sheet_name, swaps=tuple(swaps))
    _telemetry.info(f"{sheet_name}: final uncross on audit geometry, {len(swaps)} swap(s)")
    near = _near_balloons(leaders)
    if near:
        _telemetry.warn(
            f"{sheet_name}: balloon leaders left within the near margin: {_describe_near(near)}"
        )
    crossed = _crossed_balloons(leaders)
    if crossed:
        listed = ", ".join(f"{a}/{b}" for a, b in crossed)
        raise RuntimeError(
            f"{sheet_name}: balloon leaders still cross after {len(swaps)} swap(s): {listed}"
        )


def _component_stem(component: Any) -> str:
    component = _early_bound(component, "IComponent2")
    path = str(component.GetPathName() or "")
    if not path:
        raise RuntimeError(f"component {component.Name2!r} has no referenced path")
    return Path(path).stem.casefold()


def _component_name(component: Any) -> str:
    return str(_early_bound(component, "IComponent2").Name2 or "").rsplit("/", 1)[-1]


def _verify_balloon_attachments(
    balloons: Sequence[Any], items: Sequence[tuple[str, str]], *, label: str
) -> None:
    """Prove each balloon's leader lands on the component its item names."""
    records = []
    evidence = []
    for balloon in balloons:
        note = _early_bound(balloon, "INote")
        name = str(note.GetName() or "")
        item = str(note.GetBomBalloonText(True) or "").strip()
        annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
        entities = tuple(annotation.GetAttachedEntities3() or ())
        types = tuple(int(value) for value in (annotation.GetAttachedEntityTypes() or ()))
        stems = []
        components = []
        for entity, kind in zip(entities, types):
            if kind == 0 or entity is None:  # swSelNOTHING
                continue
            component = _early_bound(entity, "IEntity").GetComponent()
            if component is None:
                continue
            components.append(_component_name(component))
            stems.append(_component_stem(component))
        attach = _balloon_attachment(annotation, name)
        records.append((name, item, tuple(sorted(set(stems)))))
        evidence.append(
            {
                "balloon": name,
                "item": item,
                "components": tuple(components),
                "attach_mm": (attach[0] * 1000.0, attach[1] * 1000.0),
            }
        )
    violations = balloon_attachment_violations(records, dict(items))
    _telemetry.event(
        "drawing.balloon_attachment",
        label=label,
        balloons=repr(evidence),
        violations=tuple(violations),
    )
    if violations:
        raise RuntimeError(f"{label}: balloon attachment mismatch: " + "; ".join(violations))


def _configure_view(
    adapter: Any,
    view: Any,
    *,
    exploded: bool,
    role: ViewRole = ViewRole.PLAIN,
    label: str,
) -> str:
    """Point a view at its policy configuration, then explode or collapse it
    there: each configuration owns its own explode (``_drive_train_explode``).
    Both are read back; returns the configuration."""
    configuration = apply_view_configuration(adapter, view, role=role, label=label)
    set_view_exploded_state(adapter, view, exploded, configuration=configuration, label=label)
    return configuration




def _check_package_layout(field_findings: list[str]) -> None:
    """Fail on any note-field finding; the layout audit judges every sheet on
    the exported PDF (``finalize_drawing``)."""
    if field_findings:
        raise RuntimeError(
            "drive-train package layout audit failed:\n" + "\n".join(field_findings)
        )


def _export_failure_pdf(adapter: Any, stage: str) -> None:
    """Export the failing package under the forensic tree the farm uploads."""
    try:
        model = adapter.currentModel
        is_drawing = model is not None and int(_early_bound(model, "IModelDoc2").GetType()) == 3
    except Exception as exc:  # noqa: BLE001 - evidence must not mask the failure
        _telemetry.warn(f"{stage}-failure PDF skipped: active model unreadable: {exc!r}")
        return
    if not is_drawing:
        _telemetry.warn(f"{stage}-failure PDF skipped: no active drawing")
        return
    path = (
        _seat_forensics.OUT_FAILURES
        / f"drive-train-package-{stage}"
        / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        / f"{ARTIFACT_STEM}.pdf"
    )
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        _early_bound(adapter.currentModel, "IModelDoc2").SaveAs3(str(path), 0, 0)
    except Exception as exc:  # noqa: BLE001 - evidence must not mask the failure
        _telemetry.warn(f"{stage}-failure PDF export failed: {exc!r}")
        return
    if not path.is_file():
        _telemetry.warn(f"{stage}-failure PDF export produced no file: {path}")
        return
    _telemetry.event("drawing.failure_pdf", stage=stage, path=str(path))
    _telemetry.info(f"{stage}-failure evidence PDF: {path}")


# ============================ source validation ==================================


class SourceFacts:
    """What the package reads from the opened drive-train model."""

    def __init__(self, instances: list[Instance], configurations: dict[str, str]):
        self.instances = instances
        self.configurations = configurations
        self.counts = instance_counts(instances)
        self.components = bom_components(self.counts)
        self.clusters = cluster_members(instances)
        self.reference_names = {
            f"@{instance.role}": instance.name
            for instance in instances
            if f"@{instance.role}" in COMPONENT_IDENTITIES
        }

    def cone_rows(self) -> list[tuple[int, str]]:
        return cone_station_rows(
            [
                (instance.origin_mm[2], self.configurations[instance.name])
                for instance in self.instances
                if instance.stem == "dt-cone-gear"
            ]
        )

    def count(self, stem: str) -> int:
        return self.counts.get(stem, 0)

    def role_count(self, selector: str) -> int:
        return sum(instance_selector(instance) == selector for instance in self.instances)


def _validate_source(source_model: Any) -> SourceFacts:
    """Consume the builder-owned presentation without changing the assembly."""
    assembly = _early_bound(source_model, "IAssemblyDoc")
    manager = _early_bound(source_model.ConfigurationManager, "IConfigurationManager")
    configuration = _early_bound(manager.ActiveConfiguration, "IConfiguration")
    if str(configuration.Name) != SOURCE_CONFIGURATION:
        raise RuntimeError(f"drive-train source must open in {SOURCE_CONFIGURATION!r}")
    # Each drawing configuration owns its explode; a view shows the one of the
    # configuration it references.
    for owner, wanted in (
        (SOURCE_CONFIGURATION, EXPLODED_VIEW_NAME),
        (SIMPLIFIED_VIEW_CONFIGURATION, simplified_name(EXPLODED_VIEW_NAME)),
    ):
        names = tuple(assembly.GetExplodedViewNames2(owner) or ())
        if names != (wanted,):
            raise RuntimeError(
                f"drive-train source {owner} exploded views {names!r} != {(wanted,)!r}"
            )
    instances = []
    configurations = {}
    numbers: dict[str, set[str]] = {}
    reference_names = component_reference_names(source_model, COMPONENT_IDENTITIES)
    roles = {name: selector[1:] for selector, name in reference_names.items()}
    for native_name, component in by_name(assembly.GetComponents(True)):
        name = native_name.rsplit("/", 1)[-1]
        stem = _component_stem(component)
        total = _early_bound(component.GetTotalTransform(True), "IMathTransform").ArrayData
        base = _early_bound(component.GetTotalTransform(False), "IMathTransform").ArrayData
        if any(abs(float(a) - float(b)) > 1e-9 for a, b in zip(total, base, strict=True)):
            raise RuntimeError(f"drive-train source must open collapsed: {name!r} is displaced")
        origin = tuple(float(value) * 1000.0 for value in tuple(base)[9:12])
        instances.append(Instance(name=name, stem=stem, origin_mm=origin, role=roles.get(name)))
        configurations[name] = str(component.ReferencedConfiguration or "")
        # A lightweight component has no loaded model; its Number is then
        # unreadable here (the offline registry test still pins it).
        model = component.GetModelDoc2()
        if model is not None:
            number = str(
                _early_bound(model, "IModelDoc2").GetCustomInfoValue("", "Number") or ""
            )
            numbers.setdefault(stem, set()).add(number)
    facts = SourceFacts(instances, configurations)
    findings = source_violations(facts.counts)
    for stem, seen in sorted(numbers.items()):
        want = BOM_PART_NUMBERS.get(stem)
        if want is not None and seen != {want}:
            findings.append(f"{stem} model Number {sorted(seen)!r} != released {want!r}")
    unread = sorted(set(facts.counts) - set(numbers))
    if unread:
        _telemetry.warn(f"drive-train source: Number unreadable (not loaded) for {unread!r}")
    _telemetry.event(
        "drawing.drive_train_source",
        counts=repr(facts.counts),
        numbers_read=tuple(sorted(numbers)),
        numbers_unread=tuple(unread),
        pending_present=tuple(sorted(PENDING_STEMS & set(facts.counts))),
        findings=tuple(findings),
    )
    if findings:
        raise RuntimeError("drive-train source refused: " + "; ".join(findings))
    return facts


# ============================ BOM ==============================================


def _validate_bom(
    adapter: Any, table: Any, facts: SourceFacts
) -> tuple[tuple[tuple[str, str], ...], int]:
    """Rewrite part numbers, prove identities/quantities; return (stem, item) and part column."""
    table = _early_bound(table, "ITableAnnotation")
    rows = int(table.RowCount)
    columns = int(table.ColumnCount)
    components = facts.components
    if rows != len(components) + 1 or columns < 4:
        raise RuntimeError(
            f"drive-train BOM is {rows}x{columns}; expected {len(components) + 1} rows"
        )
    contents = tuple(
        tuple(str(table.DisplayedText(row, column) or "").strip() for column in range(columns))
        for row in range(rows)
    )
    header = tuple(cell.upper() for cell in contents[0])

    def column_named(predicate: Callable[[str], bool], label: str) -> int:
        matches = [index for index, cell in enumerate(header) if predicate(cell)]
        if len(matches) != 1:
            raise RuntimeError(f"drive-train BOM has no unique {label} column: {header!r}")
        return matches[0]

    item_column = column_named(lambda cell: cell.startswith("ITEM NO"), "ITEM NO.")
    part_column = column_named(lambda cell: cell == "PART NUMBER", "PART NUMBER")
    description_column = column_named(lambda cell: cell == "DESCRIPTION", "DESCRIPTION")
    quantity_column = column_named(lambda cell: cell.startswith("QTY"), "QTY.")
    for column, width in (
        (item_column, BOM_COLUMN_WIDTHS["item"]),
        (part_column, BOM_COLUMN_WIDTHS["part"]),
        (description_column, BOM_COLUMN_WIDTHS["description"]),
        (quantity_column, BOM_COLUMN_WIDTHS["quantity"]),
    ):
        actual_width = float(table.SetColumnWidth(column, width, 0))
        if abs(actual_width - width) > 1e-6:
            raise RuntimeError(
                f"drive-train BOM column {column} width did not persist: "
                f"{actual_width * 1000:.3f} mm"
            )

    actual: dict[str, tuple[int, str, str, str]] = {}
    for row_index, row in enumerate(contents[1:], start=1):
        text = row[part_column].strip().casefold()
        stem = BOM_NORMALIZED_ALIASES.get(text, text)
        if stem in actual:
            raise RuntimeError(f"drive-train BOM repeats component family {stem!r}")
        actual[stem] = (row_index, row[item_column], row[description_column], row[quantity_column])
    if set(actual) != set(components):
        raise RuntimeError(
            f"drive-train BOM identities {sorted(actual)!r} != {sorted(components)!r}"
        )
    items = {values[1] for values in actual.values()}
    if items != {str(item) for item in range(1, len(components) + 1)}:
        raise RuntimeError(f"drive-train BOM item numbers {sorted(items)!r} are not contiguous")
    for stem, (row_index, _item, description, quantity) in actual.items():
        number = BOM_PART_NUMBERS[stem]
        if contents[row_index][part_column] != number:
            if not table.IsCellTextEditable(row_index, part_column):
                raise RuntimeError(f"drive-train BOM part-number cell for {stem!r} is not editable")
            table.SetText2(row_index, part_column, False, number)
            if str(table.DisplayedText2(row_index, part_column, False) or "").strip() != number:
                raise RuntimeError(f"drive-train BOM part number for {stem!r} did not persist")
        if description != BOM_DESCRIPTIONS[stem]:
            raise RuntimeError(f"drive-train BOM description mismatch for {stem!r}: {description!r}")
        if quantity != str(facts.count(stem)):
            raise RuntimeError(
                f"drive-train BOM quantity for {stem!r} is {quantity!r}, "
                f"model has {facts.count(stem)}"
            )
    header_count = int(table.GetHeaderCount())
    setter_heights = tuple(float(table.SetRowHeight(row, BOM_ROW_HEIGHT, 0)) for row in range(rows))
    if not adapter.currentModel.EditRebuild3():
        raise RuntimeError("drive-train BOM rebuild failed")
    for row, setter_height in enumerate(setter_heights):
        height = float(table.GetRowHeight(row))
        fit = bom_row_fit(BOM_ROW_HEIGHT, height)
        _telemetry.event(
            "drawing.bom_row_height",
            row=row,
            row_kind="header" if row < header_count else "data",
            fit=fit,
            setter_mm=setter_height * 1000.0,
            actual_mm=height * 1000.0,
            cells=contents[row],
        )
        if fit == "short":
            raise RuntimeError(f"drive-train BOM row {row} is {height * 1000:.3f} mm, below request")
        if fit == "grown" and row >= header_count:
            _telemetry.warn(f"drive-train BOM data row {row} grew to {height * 1000:.3f} mm")
    for stem, (row_index, *_rest) in actual.items():
        if str(table.DisplayedText(row_index, part_column) or "").strip() != BOM_PART_NUMBERS[stem]:
            raise RuntimeError(f"drive-train BOM part number for {stem!r} reverted")
    return tuple((stem, actual[stem][1]) for stem in components), header_count


def _append_as_required_rows(adapter: Any, table: Any, *, first_item: int) -> None:
    """Append one BOM row per AS_REQUIRED_STEMS family after the model's rows.

    The model does not place these parts (owner ruling 2026-12-08, M3), so
    the table has no row for them: insert it last and write its item, Number,
    description and AS_REQUIRED_QUANTITY, each proved read back."""
    table = _early_bound(table, "ITableAnnotation")
    columns = int(table.ColumnCount)
    header = [str(table.DisplayedText(0, column) or "").strip().upper() for column in range(columns)]
    targets = {
        "item": next(i for i, cell in enumerate(header) if cell.startswith("ITEM NO")),
        "part": header.index("PART NUMBER"),
        "description": header.index("DESCRIPTION"),
        "quantity": next(i for i, cell in enumerate(header) if cell.startswith("QTY")),
    }
    for offset, stem in enumerate(AS_REQUIRED_STEMS):
        before = int(table.RowCount)
        if not table.InsertRow(4, before - 1):  # swTableItemInsertPosition_Last
            raise RuntimeError(f"drive-train BOM refused the as-required row for {stem!r}")
        row = int(table.RowCount) - 1
        if row != before:
            raise RuntimeError(f"drive-train BOM as-required row for {stem!r} landed at {row}")
        values = {
            "item": str(first_item + offset),
            "part": BOM_PART_NUMBERS[stem],
            "description": BOM_DESCRIPTIONS[stem],
            "quantity": AS_REQUIRED_QUANTITY,
        }
        for key, text in values.items():
            column = targets[key]
            if str(table.DisplayedText2(row, column, False) or "").strip() == text:
                continue
            if not table.IsCellTextEditable(row, column):
                raise RuntimeError(f"drive-train BOM as-required {key} cell for {stem!r} is not editable")
            table.SetText2(row, column, False, text)
            if str(table.DisplayedText2(row, column, False) or "").strip() != text:
                raise RuntimeError(f"drive-train BOM as-required {key} for {stem!r} did not persist")
        table.SetRowHeight(row, BOM_ROW_HEIGHT, 0)
    if not adapter.currentModel.EditRebuild3():
        raise RuntimeError("drive-train BOM as-required rebuild failed")
    for offset, stem in enumerate(AS_REQUIRED_STEMS):
        row = int(table.RowCount) - len(AS_REQUIRED_STEMS) + offset
        if str(table.DisplayedText(row, targets["part"]) or "").strip() != BOM_PART_NUMBERS[stem]:
            raise RuntimeError(f"drive-train BOM as-required row for {stem!r} reverted")
        height = float(table.GetRowHeight(row))
        if bom_row_fit(BOM_ROW_HEIGHT, height) == "short":
            raise RuntimeError(f"drive-train BOM as-required row {row} is {height * 1000:.3f} mm")


def _bom_feature_name(table: Any) -> str:
    bom = _early_bound(table, "IBomTableAnnotation")
    feature = _early_bound(bom.BomFeature, "IBomFeature")
    name = str(feature.Name or "")
    if not name:
        raise RuntimeError("drive-train BOM feature has no name")
    return name


def _split_bom(adapter: Any, table: Any, *, data_rows: int, header_count: int) -> None:
    """Split the BOM into two side-by-side columns and hold both to the sheet."""
    table = _early_bound(table, "ITableAnnotation")
    first_rows = bom_split_row(data_rows)
    split_after = header_count + first_rows - 1  # 0-based row index
    second = table.Split(2, split_after)  # swTableSplit_AfterRow
    if second is None:
        raise RuntimeError(f"drive-train BOM split after row {split_after} failed")
    second = _early_bound(second, "ITableAnnotation")
    annotation = _early_bound(second.GetAnnotation(), "IAnnotation")
    if not annotation.SetPosition(BOM_SECOND_COLUMN_X, BOM_ANCHOR[1], 0.0):
        raise RuntimeError("drive-train BOM second column refused its position")
    if not adapter.currentModel.EditRebuild3():
        raise RuntimeError("drive-train BOM split rebuild failed")
    findings = []
    for label, piece in (("first", table), ("second", second)):
        piece_annotation = _early_bound(piece.GetAnnotation(), "IAnnotation")
        position = tuple(float(value) for value in piece_annotation.GetPosition())
        # Row indexes stay those of the original table (ITableAnnotation::Split
        # remarks), so a piece's rows come from its split range, not RowCount.
        # The early-bound wrapper types the four outs as in/out VT_I4 BYREF, so
        # they must be passed; a bare call raises 'Type mismatch' (leaf
        # 20260923T044055Z-1-20b23f24). Same form as the layout audit's read.
        info = tuple(piece.GetSplitInformation(0, 0, 0, 0))
        if len(info) != 5:
            raise RuntimeError(f"{label} BOM column split information unreadable: {info!r}")
        _direction, _index, _count, start, end = (int(value) for value in info)
        piece_rows = sorted({*range(header_count), *range(start, end + 1)})
        rows = len(piece_rows)
        height = sum(float(piece.GetRowHeight(row)) for row in piece_rows)
        width = sum(float(piece.GetColumnWidth(column)) for column in range(int(piece.ColumnCount)))
        violations = bom_extent_violations((position[0], position[1]), width, height)
        _telemetry.event(
            "drawing.bom_piece",
            piece=label,
            anchor_mm=(position[0] * 1000.0, position[1] * 1000.0),
            rows=rows,
            split_range=(start, end),
            width_mm=width * 1000.0,
            height_mm=height * 1000.0,
            violations=tuple(violations),
        )
        findings.extend(f"{label} BOM column: {violation}" for violation in violations)
    if findings:
        raise RuntimeError("drive-train BOM split: " + "; ".join(findings))


def _link_view_to_bom(view: Any, bom_name: str, *, label: str) -> None:
    view = _early_bound(view, "IView")
    if not view.SetKeepLinkedToBOM(True, bom_name):
        raise RuntimeError(f"{label}: SetKeepLinkedToBOM({bom_name!r}) returned false")
    if not bool(view.GetKeepLinkedToBOM()) or str(view.GetKeepLinkedToBOMName() or "") != bom_name:
        raise RuntimeError(f"{label}: view is not linked to BOM {bom_name!r}")


# ============================ sheets ============================================


def _hide_model_reference_types(adapter: Any) -> None:
    """View > Hide/Show > Hide All Types on the drawing.

    Baseline-5 printed the source's PatternAxisX/Y/Z (the explode directions)
    and MHA-DT-07's OutsideDiaReference sketch (its 65.15 mm construction tip
    circle, kept for the part print's OD dimension) in every view: about ten
    centerline-font paths per sheet that the old MHA-DT-00 print did not carry.
    """
    extension = _early_bound(adapter.currentModel.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceToggle(VIEW_DISPLAY_HIDE_ALL_TYPES, 0, True):
        raise RuntimeError("drive-train drawing refused Hide All Types")
    if not extension.GetUserPreferenceToggle(VIEW_DISPLAY_HIDE_ALL_TYPES, 0):
        raise RuntimeError("drive-train drawing Hide All Types did not persist")


def _create_package_sheets(adapter: Any) -> None:
    new_project_drawing(adapter, layout=SPEC.layout, scale=ASSEMBLED_SCALE, unit=UNIT)
    _hide_model_reference_types(adapter)
    create_blank_drawing_sheets(adapter, SHEET_NAMES, label="drive-train assembly package")
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    for sheet_name in SHEET_NAMES:
        _activate_sheet(adapter, sheet_name)
        sheet = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
        scale = SHEET_SCALES[sheet_name]
        if not sheet.SetScale(float(scale[0]), float(scale[1]), False, False):
            raise RuntimeError(f"failed to set drive-train sheet scale: {sheet_name}")


def _heading(
    adapter: Any, sheet_number: int, text: str = "", *, xy: tuple[float, float] = HEADING_XY
) -> Any:
    return add_note_block(
        adapter,
        heading_text(sheet_number, text),
        xy,
        label=f"sheet {sheet_number} heading",
    )


def _reference_iso(
    adapter: Any,
    *,
    caption: str,
    label: str,
    center: tuple[float, float] = REFERENCE_ISO_CENTER,
) -> Any:
    """A small collapsed isometric: every sheet needs a view for its title block."""
    view = place_view(adapter, str(SOURCE), "*Isometric", *center, scale=REFERENCE_ISO_SCALE)
    set_high_quality_shaded_with_edges(adapter, view, label=label)
    _configure_view(adapter, view, exploded=False, label=label)
    _caption_under(adapter, view, caption, label=f"{label} caption")
    return view


def _add_view_arrows(adapter: Any, front: Any, top: Any) -> list[str]:
    """Sheet 14's removed views C and D and sheet 12's full-detail view E
    look from the projected group's LEFT (model +X): each is named by a
    letter note whose straight leader is the viewing arrow.  C and D end at
    the FRONT view's left edge at the height of what they show; E, the whole
    train, ends at the TOP view's left edge, mid-height, clear of them (the
    draw_ch_rocker_arm recipe; rule 9)."""
    arrows = []
    for letter, model_y in SHEET1_VIEW_ARROWS:
        _x, tip_y = model_point_in_view(
            adapter, front, (0.0, model_y / 1000.0, 0.0), label=f"view {letter} arrow height"
        )
        arrows.append((letter, front, "FRONT", tip_y))
    top_outline = _view_outline(top)
    arrows.append((FULL_DETAIL_VIEW_LETTER, top, "TOP", (top_outline[1] + top_outline[3]) / 2.0))
    findings = []
    for letter, view, name, tip_y in arrows:
        label = f"view {letter} viewing arrow"
        left = _view_outline(view)[0]
        if VIEW_ARROW_TEXT_X + VIEW_LETTER_HEIGHT >= left - VIEW_ARROW_MIN_RUN:
            findings.append(
                f"sheet 1 view {letter} arrow: {(left - VIEW_ARROW_TEXT_X) * 1000.0:.1f} mm "
                f"left of the {name} view is too short for a letter and its arrow"
            )
        tip = (left, tip_y)
        note = add_leader_note(
            adapter,
            letter,
            text_xy=(VIEW_ARROW_TEXT_X, tip_y + VIEW_LETTER_HEIGHT / 2.0),
            attach_xy=tip,
            view=view,
            label=label,
        )
        # add_note leaves text at the document height; size the letter and
        # prove the leader tip did not move with it.
        annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
        text_format = annotation.GetTextFormat(0)
        if text_format is None:
            raise RuntimeError(f"{label}: note has no text format")
        text_format.CharHeight = VIEW_LETTER_HEIGHT
        if not annotation.SetTextFormat(0, False, text_format):
            raise RuntimeError(f"{label}: failed to size the letter")
        rebuild_drawing(adapter, label=f"{label} letter")
        points = list(annotation.GetLeaderPointsAtIndex(0) or ())
        if len(points) < 6 or math.dist((points[-3], points[-2]), tip) > 0.001:
            raise RuntimeError(f"{label}: tip moved when its letter was sized")
    return findings


def _place_assembled_sheet(adapter: Any, facts: SourceFacts) -> list[str]:
    _activate_sheet(adapter, SHEET_NAMES[0])
    # The FRONT view looks at the crank end (model -Z, the machine's front)
    # toward the cone tip, so the steps' FRONT, BACK, LEFT and RIGHT read off
    # it (DIRECTION_NOTES; rubric sample review of v47).  That is the model's
    # *Back view; the TOP over it is *Top turned half a turn, and the RIGHT
    # beside it *Left.
    front = place_view(adapter, str(SOURCE), "*Back", 0.080, 0.110, scale=ASSEMBLED_SCALE)
    top = _early_bound(
        place_view(adapter, str(SOURCE), "*Top", 0.080, 0.200, scale=ASSEMBLED_SCALE), "IView"
    )
    top.Angle = math.pi
    rebuild_drawing(adapter, label="assembled top view turned")
    if abs(abs(float(top.Angle)) - math.pi) > 1e-6:
        raise RuntimeError(f"assembled top view angle reads {top.Angle!r}, expected pi")
    right = place_view(adapter, str(SOURCE), "*Left", 0.200, 0.110, scale=ASSEMBLED_SCALE)
    iso = place_view(
        adapter, str(SOURCE), "*Isometric", *ASSEMBLED_ISO_CENTER, scale=ASSEMBLED_ISO_SCALE
    )
    # The isometric goes straight to Shaded With Edges: the hidden-line
    # regens ahead of it were discarded, 1.8 s a view (#438).
    for view in (front, top, right):
        set_hidden_lines_removed(adapter, view)
    set_high_quality_shaded_with_edges(adapter, iso, label="drive-train assembled isometric")
    # Every 1:3 view prints the teeth/thread-free configuration; the last
    # sheet carries the full-detail view.
    for label, view in (("front", front), ("top", top), ("right", right), ("isometric", iso)):
        _configure_view(adapter, view, exploded=False, label=f"assembled {label}")

    # ASME alignment on the model origin: top shares front's x, right shares y.
    origin = (0.0, 0.0, 0.0)
    front_origin = model_point_in_view(adapter, front, origin, label="front origin")
    top_origin = model_point_in_view(adapter, top, origin, label="top origin")
    right_origin = model_point_in_view(adapter, right, origin, label="right origin")
    _shift_view(adapter, top, (front_origin[0] - top_origin[0], 0.0), label="top alignment")
    _shift_view(adapter, right, (0.0, front_origin[1] - right_origin[1]), label="right alignment")
    front_box, top_box, right_box = (_view_outline(v) for v in (front, top, right))
    _shift_view(adapter, top, (0.0, front_box[3] + PROJECTED_GAP - top_box[1]), label="top gap")
    _shift_view(
        adapter, right, (front_box[2] + PROJECTED_GAP - right_box[0], 0.0), label="right gap"
    )
    boxes = [_view_outline(v) for v in (front, top, right)]
    group = (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )
    delta = (PROJECTED_GROUP_ORIGIN[0] - group[0], PROJECTED_GROUP_ORIGIN[1] - group[1])
    for label, view in (("front", front), ("top", top), ("right", right)):
        _shift_view(adapter, view, delta, label=f"projected group {label}")
    group = (group[0] + delta[0], group[1] + delta[1], group[2] + delta[0], group[3] + delta[1])
    findings = [
        f"sheet 1 projected group {edge}"
        for edge, bad in (
            ("passes the right of its region", group[2] > PROJECTED_REGION[2]),
            ("passes the top of its region", group[3] > PROJECTED_REGION[3]),
        )
        if bad
    ]
    _telemetry.event(
        "drawing.projected_group",
        group_mm=tuple(value * 1000.0 for value in group),
        findings=tuple(findings),
    )
    findings += _add_view_arrows(adapter, front, top)
    heading = _heading(adapter, 1, ASSEMBLED_HEADING, xy=ASSEMBLED_HEADING_XY)
    # The general notes fill the slot between the measured heading and the
    # measured isometric: an isometric grown upward fails the gate, not overlaps.
    (notes,) = (field for field in package_note_fields(facts) if field.sheet == 1)
    heading_box = note_extent(adapter, heading, label="sheet 1 heading")
    iso_box = _view_outline(iso)
    bounds = general_notes_field(heading_box[1], iso_box[3])
    _telemetry.event(
        "drawing.general_notes_field",
        heading_mm=tuple(value * 1000.0 for value in heading_box),
        iso_mm=tuple(value * 1000.0 for value in iso_box),
        field_mm=tuple(value * 1000.0 for value in bounds),
    )
    findings += _stack_note_field(adapter, notes.blocks, bounds, label=notes.label)
    # Rule 9: the sheet is at ASSEMBLED_SCALE, so the projected views' labels
    # carry no scale; the isometric's would only if it differed.
    _caption_under(adapter, front, "FRONT", label="front caption")
    _caption_under(adapter, top, "TOP", label="top caption")
    _caption_under(adapter, right, "RIGHT", label="right caption")
    _caption_under(
        adapter,
        iso,
        view_label("ISOMETRIC", ASSEMBLED_ISO_SCALE, ASSEMBLED_SCALE),
        label="isometric caption",
    )
    return findings


def _place_bom_view(adapter: Any) -> Any:
    """The BOM sheet's reference view, on its policy configuration: the BOM's
    rows read this view's configuration (``_insert_bom``)."""
    _activate_sheet(adapter, SHEET_NAMES[1])
    view = place_view(
        adapter, str(SOURCE), "*Isometric", *BOM_REFERENCE_ISO_CENTER, scale=REFERENCE_ISO_SCALE
    )
    set_high_quality_shaded_with_edges(adapter, view, label="BOM reference isometric")
    _configure_view(adapter, view, exploded=False, label="BOM reference isometric")
    violations = bom_reference_iso_violations(_view_outline(view))
    if violations:
        raise RuntimeError("BOM reference isometric: " + "; ".join(violations))
    return view


def _insert_bom(adapter: Any, view: Any, facts: SourceFacts) -> tuple[str, dict[str, str]]:
    _activate_sheet(adapter, SHEET_NAMES[1])
    table = insert_bom_table(
        adapter,
        view,
        anchor_xy=BOM_ANCHOR,
        expected_components=facts.components,
        descriptions={stem: BOM_DESCRIPTIONS[stem] for stem in facts.components},
        identity_aliases={BOM_PART_NUMBERS[stem]: stem for stem in facts.components},
        configuration_grouping="same-part",
        label="drive-train",
    )
    items, header_count = _validate_bom(adapter, table, facts)
    _append_as_required_rows(adapter, table, first_item=len(facts.components) + 1)
    bom_name = _bom_feature_name(table)
    _split_bom(
        adapter,
        table,
        data_rows=len(facts.components) + len(AS_REQUIRED_STEMS),
        header_count=header_count,
    )
    _heading(adapter, 2)
    findings = _stack_note_field(
        adapter,
        (("BOM reference and station pointer", BOM_REFERENCE_NOTES),),
        BOM_REFERENCE_NOTE_FIELD,
        label="BOM reference notes",
    )
    if findings:
        raise RuntimeError("drive-train BOM reference notes: " + "; ".join(findings))
    return bom_name, dict(items)


def _place_cluster_view(adapter: Any, cluster: Cluster) -> Any:
    """Place one cluster's view at its preferred scale and point it, still
    collapsed, at its policy configuration (see ``_place_package``)."""
    _activate_sheet(adapter, SHEET_NAMES[CLUSTER_SHEETS[cluster] - 1])
    label = f"{cluster} exploded isometric"
    view = place_view(
        adapter, str(SOURCE), "*Isometric", *CLUSTER_VIEW_CENTER, scale=CLUSTER_SCALES[cluster]
    )
    set_high_quality_shaded_with_edges(adapter, view, label=label)
    _configure_view(adapter, view, exploded=False, label=label)
    return view


def _fit_cluster_view(
    adapter: Any, cluster: Cluster, view: Any, facts: SourceFacts
) -> tuple[float, float]:
    """Explode, isolate and ring-fit one cluster's view
    (``_place_cluster_view``), before the BOM table exists (``_place_package``);
    return the scale it fitted at."""
    _activate_sheet(adapter, SHEET_NAMES[CLUSTER_SHEETS[cluster] - 1])
    label = f"{cluster} exploded isometric"
    preferred = CLUSTER_SCALES[cluster]
    # Its configuration is already set; now its own explode and isolation, so
    # the ring fits, and later every balloon attaches to, the geometry the
    # sheet prints.
    configuration = _configure_view(adapter, view, exploded=True, label=label)
    view = set_drawing_view_instance_visibility(adapter, view, frozenset(facts.clusters[cluster]), mode="show", label=label)
    preferred_outline = _view_outline(view)
    scale = cluster_ring_scale(preferred_outline, preferred, label=label, cluster=cluster)
    outline = preferred_outline
    # The ladder predicts each fit from the preferred outline; the re-read
    # outline is the proof, before any balloon exists. A shaded pictorial's
    # outline does not scale exactly (r4, 20261018T074844468Z: the cone set,
    # predicted to fit at 1:3, read 176.6 mm against 176.0), so a refused
    # proof steps on down the ladder and proves again.
    for scale in CLUSTER_SCALE_LADDER[CLUSTER_SCALE_LADDER.index(scale) :]:
        if scale != preferred:
            # Every configuration switch comes before every explode and the
            # BOM (``_place_package``): a step across 1:2 is refused, not
            # switched. The pictorial view is judged shaded-with-edges, as
            # apply_view_configuration judges it.
            if view_configuration(scale, _SW_SHADED_EDGES) != configuration:
                raise RuntimeError(
                    f"{label}: {_scale_text(scale)} would move the exploded view off "
                    f"{configuration!r}; a configuration switch here dirties the source"
                )
            _set_view_scale(adapter, view, scale, label=label)
            outline = _view_outline(view)
        shift, overflows, slide = fit_cluster_ring(outline, cluster)
        if not overflows:
            break
    _telemetry.event(
        "drawing.cluster_ring_fit",
        cluster=cluster,
        preferred_scale=_scale_text(preferred),
        scale=_scale_text(scale),
        preferred_outline_mm=tuple(value * 1000.0 for value in preferred_outline),
        outline_mm=tuple(value * 1000.0 for value in outline),
        shift_mm=tuple(value * 1000.0 for value in shift),
        title_block_slide_mm=slide * 1000.0,
        overflows=tuple(overflows),
    )
    if overflows:
        raise RuntimeError(
            f"{label}: at {_scale_text(scale)} the balloon ring still overflows "
            f"the cluster region ({'; '.join(overflows)})"
        )
    if scale != preferred:
        _telemetry.info(
            f"{label}: balloon ring fits at {_scale_text(scale)}, "
            f"not the preferred {_scale_text(preferred)}"
        )
    _shift_view(adapter, view, shift, label=f"{label} ring fit")
    return scale


def _cluster_balloon_anchors(cluster: Cluster, facts: SourceFacts) -> dict[str, Any]:
    """A cluster's frozen balloon anchors, each pinned instance named by its
    source reference name."""
    return {
        stem: replace(anchor, instance=facts.reference_names[anchor.instance])
        if anchor.instance in COMPONENT_IDENTITIES
        else anchor
        for stem, anchor in DRIVE_TRAIN_BALLOON_ANCHORS[cluster].items()
    }


def _balloon_cluster_sheet(
    adapter: Any,
    cluster: Cluster,
    view: Any,
    facts: SourceFacts,
    scale: tuple[float, float],
    *,
    bom_name: str,
    items: dict[str, str],
    elsewhere: frozenset[str] = frozenset(),
) -> tuple[dict[str, Any], list[BalloonLanding]]:
    """Link one fitted cluster view (``_fit_cluster_view``) to the BOM and
    balloon every family but those ``elsewhere`` (ballooned on a detail of
    it); return its balloons by note name, and their landings for
    ``finalize_drawing`` to prove again after the last rebuild."""
    number = CLUSTER_SHEETS[cluster]
    _activate_sheet(adapter, SHEET_NAMES[number - 1])
    label = f"{cluster} exploded isometric"
    names = frozenset(facts.clusters[cluster])
    _link_view_to_bom(view, bom_name, label=label)
    stems = sorted(
        {
            instance.stem
            for instance in facts.instances
            if instance.name in names and instance.stem not in elsewhere
        },
        key=lambda stem: int(items[stem]),
    )
    balloon_items = tuple((stem, items[stem]) for stem in stems)
    landings = add_component_bom_balloons(
        adapter,
        view,
        items=balloon_items,
        anchors=_cluster_balloon_anchors(cluster, facts),
        label=f"drive-train {cluster} BOM coverage",
        margin=CLUSTER_BALLOON_MARGINS[cluster],
    )
    balloons = [landing.note for landing in landings]
    # One ring over every balloon at this sheet's clearance; the shared call
    # above ringed them at the default.
    _spread_balloons(
        adapter,
        view,
        balloons,
        margin=CLUSTER_BALLOON_MARGINS[cluster],
        clearance=CLUSTER_BALLOON_CLEARANCE[cluster],
    )
    rebuild_drawing(adapter, label=f"{label} ring")
    _uncross_balloon_leaders(adapter, balloons, label=label)
    _verify_balloon_attachments(balloons, balloon_items, label=label)
    _heading(adapter, number, cluster_heading(cluster))
    return _balloon_annotations(balloons), landings


def cone_tip_detail_names(facts: SourceFacts) -> frozenset[str]:
    """The cone set's instances of the detail's six families; refuses a
    family the cone set does not carry."""
    cone_set = frozenset(facts.clusters["cone-set"])
    names = frozenset(
        instance.name
        for instance in facts.instances
        if instance.name in cone_set and instance.stem in CONE_TIP_DETAIL_STEMS
    )
    shown = {instance.stem for instance in facts.instances if instance.name in names}
    if shown != CONE_TIP_DETAIL_STEMS:
        raise RuntimeError(
            f"cone tip detail: the cone set lacks {sorted(CONE_TIP_DETAIL_STEMS - shown)}"
        )
    return names


def _reference_bom_configuration(adapter: Any, view: Any, *, label: str) -> str:
    """Point the cone tip detail at the cluster views' and the BOM's
    teeth- and thread-free configuration, whatever its scale, and read it
    back.  A balloon on a view of another configuration than its BOM's
    resolves item '*' (paper-drive native run 20261023T205501918Z), so the
    scale policy's full-detail Default would leave the six tip balloons
    unnumbered (apply_view_configuration's policy, bypassed for this view
    alone)."""
    bound = _early_bound(view, "IView")
    if str(bound.ReferencedConfiguration) != SIMPLIFIED_VIEW_CONFIGURATION:
        bound.ReferencedConfiguration = SIMPLIFIED_VIEW_CONFIGURATION
        rebuild_drawing(adapter, label=f"{label} configuration")
    current = str(bound.ReferencedConfiguration)
    if current != SIMPLIFIED_VIEW_CONFIGURATION:
        raise RuntimeError(
            f"{label}: view references {current!r} after setting "
            f"{SIMPLIFIED_VIEW_CONFIGURATION!r}"
        )
    return current


def _place_cone_tip_detail(adapter: Any) -> Any:
    """Place the cone tip detail at its ladder's top scale, collapsed, on the
    BOM's configuration, with the cluster views: every configuration switch
    comes before every explode and the BOM (``_place_package``)."""
    _activate_sheet(adapter, SHEET_NAMES[CLUSTER_SHEETS["cone-set"] - 1])
    label = "cone tip detail"
    view = place_view(
        adapter,
        str(SOURCE),
        "*Isometric",
        *CONE_TIP_DETAIL_SEED,
        scale=CONE_TIP_DETAIL_SCALE_LADDER[0],
    )
    set_high_quality_shaded_with_edges(adapter, view, label=label)
    configuration = _reference_bom_configuration(adapter, view, label=label)
    set_view_exploded_state(adapter, view, False, configuration=configuration, label=label)
    return view


def _fit_cone_tip_detail(
    adapter: Any, view: Any, parent: Any, facts: SourceFacts
) -> tuple[tuple[float, float], tuple[float, float, float, float], tuple[float, float]]:
    """Explode the detail, isolate it to the six tip parts and fit its ring
    right of the fitted 1:3 view (after ``_fit_cluster_view``, before the
    BOM).  Returns its scale, and its outline and the model origin's
    projection in it, both read before it moves (``cone_tip_detail_boundary``
    needs only their difference)."""
    _activate_sheet(adapter, SHEET_NAMES[CLUSTER_SHEETS["cone-set"] - 1])
    label = "cone tip detail"
    set_view_exploded_state(
        adapter, view, True, configuration=SIMPLIFIED_VIEW_CONFIGURATION, label=label
    )
    view = set_drawing_view_instance_visibility(
        adapter, view, cone_tip_detail_names(facts), mode="show", label=label
    )
    placed = CONE_TIP_DETAIL_SCALE_LADDER[0]
    region = cone_tip_detail_region(_view_outline(parent))
    placed_outline = _view_outline(view)
    scale, _predicted = cone_tip_detail_fit(placed_outline, placed, region)
    if scale != placed:
        _set_view_scale(adapter, view, scale, label=label)
    # The projection is read behind the display-geometry barrier
    # (_drawing_detail_projection), the outline at the same moment.
    _early_bound(view, "IView").UpdateViewDisplayGeometry()
    outline = _view_outline(view)
    origin = model_point_in_view(adapter, view, (0.0, 0.0, 0.0), label=f"{label} model origin")
    shift, overflows = ring_fit_shift(outline, region, grow=CONE_TIP_DETAIL_REACH)
    _telemetry.event(
        "drawing.cone_tip_detail_fit",
        scale=_scale_text(scale),
        placed_outline_mm=tuple(value * 1000.0 for value in placed_outline),
        outline_mm=tuple(value * 1000.0 for value in outline),
        region_mm=tuple(value * 1000.0 for value in region),
        shift_mm=tuple(value * 1000.0 for value in shift),
        overflows=tuple(overflows),
    )
    if overflows:
        raise RuntimeError(
            f"{label}: at {_scale_text(scale)} its balloon ring overflows the room right "
            f"of the 1:3 view ({'; '.join(overflows)})"
        )
    _shift_view(adapter, view, shift, label=f"{label} ring fit")
    return scale, outline, origin


def _balloon_cone_tip_detail(
    adapter: Any,
    parent: Any,
    detail: Any,
    facts: SourceFacts,
    *,
    scale: tuple[float, float],
    parent_scale: tuple[float, float],
    outline: tuple[float, float, float, float],
    origin: tuple[float, float],
    parent_balloons: dict[str, Any],
    bom_name: str,
    items: dict[str, str],
) -> tuple[dict[str, Any], list[BalloonLanding]]:
    """Mark the cone tip detail's boundary and letter on the ballooned 1:3
    view (its balloons by note name: ``parent_balloons``), balloon the six tip
    families on the detail and caption it under its ring; return its balloons
    by note name and their landings."""
    sheet_name = SHEET_NAMES[CLUSTER_SHEETS["cone-set"] - 1]
    _activate_sheet(adapter, sheet_name)
    label = "cone tip detail"
    configuration = str(_early_bound(parent, "IView").ReferencedConfiguration)
    actual = str(_early_bound(detail, "IView").ReferencedConfiguration)
    if actual != configuration:
        raise RuntimeError(
            f"{label}: references {actual!r}, the ballooned 1:3 view {configuration!r}"
        )
    # After the 1:3 view's balloons, so no anchor there can pick the circle
    # as a part's edge.
    _early_bound(parent, "IView").UpdateViewDisplayGeometry()
    parent_origin = model_point_in_view(
        adapter, parent, (0.0, 0.0, 0.0), label=f"{label} boundary origin"
    )
    ratio = (parent_scale[0] / parent_scale[1]) / (scale[0] / scale[1])
    centre, radius = cone_tip_detail_boundary(outline, origin, parent_origin, ratio)
    # The final uncross only swaps balloons between ring slots, so the slots
    # read here are the ones the audit reads.
    parent_leaders = _placed_balloon_leaders(adapter, parent_balloons)
    balloon_centres = [_leader_centre(segments) for segments in parent_leaders.values()]
    radius = cone_tip_boundary_clear_of_balloons(
        centre, radius, outline, ratio, balloon_centres
    )
    _setting_circle(adapter, parent, centre, radius)
    adapter.currentModel.ClearSelection2(True)
    # The letter is the 1:3 view's own note, as DETAIL A's is its parent's.
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(
        view_name(adapter, parent)
    ):
        raise RuntimeError(f"cannot activate the cone set view for the {label} letter")
    letter = add_note_block(adapter, CONE_TIP_DETAIL_LETTER, centre, label=f"{label} letter")
    letter_extent = note_extent(adapter, letter, label=f"{label} letter")
    anchor_note(
        adapter,
        letter,
        cone_tip_letter_corner(
            centre,
            radius,
            (letter_extent[2] - letter_extent[0], letter_extent[3] - letter_extent[1]),
            balloon_centres,
            [segment for segments in parent_leaders.values() for segment in segments],
        ),
        label=f"{label} letter",
    )
    _telemetry.event(
        "drawing.cone_tip_detail_boundary",
        centre_mm=(centre[0] * 1000.0, centre[1] * 1000.0),
        radius_mm=radius * 1000.0,
        ratio=ratio,
    )
    _activate_sheet(adapter, sheet_name)
    _link_view_to_bom(detail, bom_name, label=label)
    balloon_items = tuple(
        (stem, items[stem]) for stem in sorted(CONE_TIP_DETAIL_STEMS, key=lambda s: int(items[s]))
    )
    landings = add_component_bom_balloons(
        adapter,
        detail,
        items=balloon_items,
        anchors=_cluster_balloon_anchors("cone-set", facts),
        label=f"drive-train {label} BOM coverage",
        margin=CONE_TIP_DETAIL_BALLOON_MARGIN,
    )
    balloons = [landing.note for landing in landings]
    _spread_balloons(
        adapter,
        detail,
        balloons,
        margin=CONE_TIP_DETAIL_BALLOON_MARGIN,
        clearance=CLUSTER_BALLOON_CLEARANCE["cone-set"],
    )
    rebuild_drawing(adapter, label=f"{label} ring")
    _uncross_balloon_leaders(adapter, balloons, label=label)
    _verify_balloon_attachments(balloons, balloon_items, label=label)
    # Under the ring: the ring's lowest circle reaches CONE_TIP_DETAIL_REACH
    # below the outline.
    _activate_sheet(adapter, sheet_name)
    _early_bound(detail, "IView").UpdateViewDisplayGeometry()
    placed = _view_outline(detail)
    caption = add_note_block(
        adapter,
        cone_tip_detail_caption(scale, parent_scale),
        (placed[0], placed[1]),
        label=f"{label} caption",
    )
    extent = note_extent(adapter, caption, label=f"{label} caption")
    anchor_note(
        adapter,
        caption,
        (
            (placed[0] + placed[2]) / 2.0 - (extent[2] - extent[0]) / 2.0,
            placed[1] - CONE_TIP_DETAIL_REACH - VIEW_CAPTION_GAP,
        ),
        label=f"{label} caption",
    )
    return _balloon_annotations(balloons), landings


def _place_sequence_sheet(adapter: Any, facts: SourceFacts) -> list[str]:
    _activate_sheet(adapter, SHEET_NAMES[SEQUENCE_SHEET - 1])
    _heading(adapter, SEQUENCE_SHEET)
    _reference_iso(
        adapter,
        caption="FINISHED ASSEMBLY",
        label="sequence reference isometric",
        center=SEQUENCE_ISO_CENTER,
    )
    return _stack_sheet_note_fields(adapter, facts, SEQUENCE_SHEET)


def _place_crank_sheet(adapter: Any, facts: SourceFacts) -> list[str]:
    _activate_sheet(adapter, SHEET_NAMES[CRANK_SHEET - 1])
    _heading(adapter, CRANK_SHEET)
    _reference_iso(adapter, caption="FINISHED ASSEMBLY", label="crank reference isometric")
    return _stack_sheet_note_fields(adapter, facts, CRANK_SHEET)


def _place_bank_sheet(adapter: Any, facts: SourceFacts) -> list[str]:
    _activate_sheet(adapter, SHEET_NAMES[BANK_SHEET - 1])
    _heading(adapter, BANK_SHEET)
    _reference_iso(adapter, caption="FINISHED ASSEMBLY", label="bank reference isometric")
    return _stack_sheet_note_fields(adapter, facts, BANK_SHEET)


def _place_fit_sheet(adapter: Any, facts: SourceFacts) -> list[str]:
    _activate_sheet(adapter, SHEET_NAMES[FIT_SHEET - 1])
    _heading(adapter, FIT_SHEET)
    _reference_iso(adapter, caption="FINISHED ASSEMBLY", label="fit reference isometric")
    return _stack_sheet_note_fields(adapter, facts, FIT_SHEET)


def _place_checks_sheet(adapter: Any, facts: SourceFacts) -> list[str]:
    _activate_sheet(adapter, SHEET_NAMES[CHECKS_SHEET - 1])
    _heading(adapter, CHECKS_SHEET)
    _reference_iso(adapter, caption="CHECK REFERENCE", label="checks reference isometric")
    return _stack_sheet_note_fields(adapter, facts, CHECKS_SHEET)


def _place_continuation_sheet(adapter: Any, facts: SourceFacts) -> list[str]:
    _activate_sheet(adapter, SHEET_NAMES[CONTINUATION_SHEET - 1])
    _heading(adapter, CONTINUATION_SHEET)
    _reference_iso(
        adapter, caption="FINISHED ASSEMBLY", label="continuation reference isometric"
    )
    return _stack_sheet_note_fields(adapter, facts, CONTINUATION_SHEET)


def _place_cone_base_sheet(adapter: Any, facts: SourceFacts) -> list[str]:
    _activate_sheet(adapter, SHEET_NAMES[CONE_BASE_SHEET - 1])
    _heading(adapter, CONE_BASE_SHEET)
    _reference_iso(
        adapter, caption="FINISHED ASSEMBLY", label="cone base reference isometric"
    )
    return _stack_sheet_note_fields(adapter, facts, CONE_BASE_SHEET)


def _setting_view(
    adapter: Any, *, names: frozenset[str], model_point: tuple[float, float, float],
    centre: tuple[float, float], scale: tuple[float, float], label: str,
    step: Callable[[str], None],
) -> Any:
    """A *Right view of ``names`` alone, shifted so ``model_point`` (machine
    mm) lands on ``centre``: a Right-plane setting leg is true length in it."""
    view = _early_bound(
        place_view(adapter, str(SOURCE), "*Right", *centre, scale=scale), "IView"
    )
    step(f"{label}: place_view")
    set_hidden_lines_removed(adapter, view)
    step(f"{label}: set_hidden_lines_removed")
    _configure_view(adapter, view, exploded=False, label=label)
    step(f"{label}: configure_view")
    view = set_drawing_view_instance_visibility(adapter, view, names, mode="show", label=label)
    step(f"{label}: isolate_instances")
    projected = model_point_in_view(
        adapter, view, tuple(value / 1000.0 for value in model_point), label=label
    )
    _shift_view(adapter, view, (centre[0] - projected[0], centre[1] - projected[1]), label=label)
    step(f"{label}: shift_view")
    return view


def _setting_circle(
    adapter: Any, view: Any, centre: tuple[float, float], radius: float
) -> None:
    """The channel package's view-sketch circle pattern, in sheet metres."""
    name = view_name(adapter, view)
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(name):
        raise RuntimeError(f"cannot activate setting view {name}")
    adapter.currentModel.ClearSelection2(True)
    sketch = _early_bound(view.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (centre, (centre[0] + radius, centre[1])):
        point = _early_bound(utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint")
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    previous = bool(manager.AddToDB)
    manager.AddToDB = False
    try:
        circle = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous
    if circle is None:
        raise RuntimeError(f"cannot create setting circle in view {name}")


@contextmanager
def _bank_dimension_source_trace(
    adapter: Any, step: Callable[[str], None], *, label: str
) -> Iterator[None]:
    """Observe existing import/curation COM calls without changing their semantics.

    The rack source-save probe established the observer pattern; unlike that
    probe, delegate to the original _attempt so its error handling is unchanged.
    Direct view/sketch operations have separate checkpoints in the sheet recipe.
    """
    original_attempt = adapter._attempt
    ordinal = 0
    mutators = frozenset({
        "InsertModelAnnotations3", "EditDelete", "SetPosition", "EditRebuild3", "SetText",
    })

    def observed(operation: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal ordinal
        names = getattr(getattr(operation, "__code__", None), "co_names", ())
        mutations = mutators.intersection(names)
        if not mutations:
            return original_attempt(operation, *args, **kwargs)
        ordinal += 1
        phase = f"{label}: COM {ordinal} {'+'.join(sorted(mutations))}"
        step(f"before {phase}")
        try:
            return original_attempt(operation, *args, **kwargs)
        finally:
            # Also identify a source mutation if the existing operation raises.
            step(f"after {phase}")

    adapter._attempt = observed
    try:
        yield
    finally:
        adapter._attempt = original_attempt


def _place_bank_setting_sheet(
    adapter: Any, facts: SourceFacts, step: Callable[[str], None]
) -> Callable[[], None]:
    """Full bank at 1:1, a 4:1 north bearing-face detail and a cropped 1:1
    drum station; no scaled-down views.

    MHA-DT-22 prints the drum station as a reference; the toleranced setting
    is the assembly's (dt_drum_station_setting_spec), shown here on the arbor
    and drum alone.

    Captions follow measured view outlines; the ordinary crop's identifier is
    owned by its parent view and its rendered clearance survives final rebuilds.

    R7 first marked the source dirty somewhere in this sheet. Keep checkpoints
    around its operations rather than assigning that observation to SetText,
    sketch visibility or model-item import without native evidence. These read
    the source's save flag only; the package's pre-export guard still owns failure.
    """
    _activate_sheet(adapter, SHEET_NAMES[BANK_SETTINGS_SHEET - 1])
    step("bank settings: activate sheet")
    _heading(adapter, BANK_SETTINGS_SHEET, BANK_SETTINGS_POINTER)
    step("bank settings: heading")
    bank_names = frozenset(facts.clusters["cylinder-bank"])
    overall = _setting_view(
        adapter, names=bank_names, centre=BANK_SETTING_CENTER,
        model_point=(
            cone_line.X_DRUM, bank_settings.AXIS_Y,
            (bank.FRONT_STRAP_INNER_Z + bank.BACK_STRAP_INNER_Z) / 2.0,
        ),
        scale=BANK_SETTING_SCALE, label="cylinder bank setting",
        step=step,
    )
    spring_z = sum(bank.BANK_SPRING_Z) / 2.0
    detail = _setting_view(
        adapter, names=bank_names, centre=BANK_SPRING_DETAIL_CENTER,
        model_point=(cone_line.X_DRUM, bank_settings.AXIS_Y, spring_z),
        scale=BANK_SPRING_DETAIL_SCALE, label="north spring setting",
        step=step,
    )
    drum_instances = [
        instance for instance in facts.instances if instance.stem in DRUM_STATION_SETTING_STEMS
    ]
    drum_stems = {instance.stem for instance in drum_instances}
    if drum_stems != DRUM_STATION_SETTING_STEMS:
        raise RuntimeError(
            f"drum station setting needs {sorted(DRUM_STATION_SETTING_STEMS)}, "
            f"the source has {sorted(drum_stems)}"
        )
    drum_names = frozenset(instance.name for instance in drum_instances)
    drum_view = _setting_view(
        adapter, names=drum_names, centre=DRUM_STATION_SETTING_CENTER,
        model_point=(APINION_X, drum_station_setting.AXIS_Y, DRUM_STATION_CROP_CENTRE_Z),
        scale=DRUM_STATION_SETTING_SCALE, label="drum station setting",
        step=step,
    )
    _feature, _name, head_rear_z, drum_front_z = drum_station_setting.LEGS[0]
    leg_middle = model_point_in_view(
        adapter, drum_view,
        (
            APINION_X / 1000.0, drum_station_setting.AXIS_Y / 1000.0,
            (head_rear_z + drum_front_z) / 2000.0,
        ),
        label="drum station leg",
    )
    drum_keep = {drum_station_setting.DIMENSION: (leg_middle[0], DRUM_STATION_TEXT_Y)}
    # The bank's closed stack and spring gap print as setting-table rows
    # (sheet 15) and labels here, not as the model's imported setting
    # dimensions: those carry a model-authored converted band and compass
    # wording the drawing cannot re-word without dirtying the source.
    annotations = []
    _show_base_view_sketches(adapter, drum_view, (drum_station_setting.FEATURE,), label="drum station")
    step(f"drum station: show base-view sketch {drum_station_setting.FEATURE}")
    with _bank_dimension_source_trace(
        adapter, step, label=f"drum station / {drum_station_setting.FEATURE}"
    ):
        annotations.extend(
            curate_view_dimensions(
                adapter, drum_view, keep=drum_keep, view_label="drum station",
                dimensions_by_feature=SETTING_DIMENSIONS,
            )
        )
        step("drum station: curate_view_dimensions")
    radius = BANK_SPRING_CROP_RADIUS_MM / 1000.0
    parent_centre = model_point_in_view(
        adapter, overall,
        (cone_line.X_DRUM / 1000.0, bank_settings.AXIS_Y / 1000.0, spring_z / 1000.0),
        label="spring detail boundary",
    )
    _setting_circle(adapter, overall, parent_centre, radius)
    step("bank settings: overall boundary circle")
    adapter.currentModel.ClearSelection2(True)
    _setting_circle(adapter, detail, BANK_SPRING_DETAIL_CENTER, radius * 4.0)
    step("bank settings: detail crop circle")
    status = int(detail.Crop2(False, False, 1))
    step("bank settings: detail Crop2")
    adapter.currentModel.ClearSelection2(True)
    rebuild_drawing(adapter, label="bank setting crop")
    step("bank settings: crop rebuild")
    detail.UpdateViewDisplayGeometry()
    step("bank settings: detail UpdateViewDisplayGeometry")
    if status != 1 or not bool(detail.IsCropped()):
        raise RuntimeError(f"north spring setting Crop2 failed: {status}")
    # The drum station's crop: the same view-sketch circle, on the point the
    # view was shifted to put the crop centre on.
    drum_radius = DRUM_STATION_CROP_RADIUS_MM / 1000.0
    adapter.currentModel.ClearSelection2(True)
    _setting_circle(adapter, drum_view, DRUM_STATION_SETTING_CENTER, drum_radius)
    step("drum station: crop circle")
    drum_status = int(drum_view.Crop2(False, False, 1))
    step("drum station: Crop2")
    adapter.currentModel.ClearSelection2(True)
    rebuild_drawing(adapter, label="drum station setting crop")
    step("drum station: crop rebuild")
    drum_view.UpdateViewDisplayGeometry()
    step("drum station: UpdateViewDisplayGeometry")
    if drum_status != 1 or not bool(drum_view.IsCropped()):
        raise RuntimeError(f"drum station setting Crop2 failed: {drum_status}")
    # Follow the rebuilt outlines, not insertion coordinates. Centering the
    # overall caption below its view would hit the spring dimension's two-line
    # callout; its right end has clear space below the south pedestal instead.
    # All four annotations target 8 mm, inside their 4 mm minimum-air
    # regions. Bounded anchoring cannot promise a corner on the boundary
    # (R6's detail caption undershot); the actual 4 mm guards stay unchanged.
    placement_gap = 2.0 * VIEW_CAPTION_GAP
    captions = []
    for view, text, right_aligned, label in (
        (overall, BANK_VIEW_CAPTION, True, "bank setting caption"),
        (detail, "DETAIL A 4:1", False, "spring detail caption"),
        (drum_view, DRUM_VIEW_CAPTION, False, "drum station caption"),
    ):
        view.UpdateViewDisplayGeometry()
        step(f"{label}: UpdateViewDisplayGeometry")
        outline = _view_outline(view)
        _activate_sheet(adapter, SHEET_NAMES[BANK_SETTINGS_SHEET - 1])
        step(f"{label}: activate sheet")
        note = add_note_block(adapter, text, (outline[0], outline[1]), label=label)
        step(f"{label}: add note")
        extent = note_extent(adapter, note, label=label)
        step(f"{label}: note extent redraw")
        width = extent[2] - extent[0]
        left = outline[2] - width if right_aligned else (outline[0] + outline[2] - width) / 2.0
        corner = (left, outline[1] - placement_gap)
        anchor_note(adapter, note, corner, label=label)
        step(f"{label}: anchor note")
        captions.append((note, view, label))

    # This is the channel package's ordinary cropped-view/boundary pattern,
    # not an IDetailCircle. The parent view must own both its sketch circle and
    # identifier so they move together. Keep the whole rendered A above-left
    # of the circle, clear of the pedestal, rather than exempting sheet ink.
    overall_name = view_name(adapter, overall)
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(overall_name):
        raise RuntimeError("cannot activate bank setting view for its detail identifier")
    step("spring detail letter: ActivateView")
    letter = add_note_block(adapter, "A", parent_centre, label="spring detail letter")
    step("spring detail letter: add note")
    letter_extent = note_extent(adapter, letter, label="spring detail letter")
    step("spring detail letter: note extent redraw")
    # Seed inside the clear region, not on its minimum-air boundary: the
    # bounded anchor helper does not guarantee its requested text-box corner.
    letter_corner = (
        parent_centre[0] - radius - placement_gap - (letter_extent[2] - letter_extent[0]),
        parent_centre[1] + radius + placement_gap + (letter_extent[3] - letter_extent[1]),
    )
    anchor_note(adapter, letter, letter_corner, label="spring detail letter")
    step("spring detail letter: anchor note")
    # The labelled sketch the setting table's rows name: each leader tip on
    # the model point it labels, the note owned by its view.
    for view, (text, text_xy, model_point), label in (
        *((overall, spec, f"bank setting label {index}") for index, spec in enumerate(BANK_SETTING_LABELS, 1)),
        (detail, BANK_SPRING_LABEL, "spring gap label"),
    ):
        tip = model_point_in_view(
            adapter, view, tuple(value / 1000.0 for value in model_point), label=label
        )
        add_leader_note(adapter, text, text_xy=text_xy, attach_xy=tip, label=label, view=view)
        step(f"{label}: leader note")
    _activate_sheet(adapter, SHEET_NAMES[BANK_SETTINGS_SHEET - 1])
    placements = []
    for note, label, owner_type in (
        *((note, label, 1) for note, _view, label in captions),
        (letter, "spring detail letter", 0),
    ):
        annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
        position = tuple(float(value) for value in (annotation.GetPosition() or ()))
        if len(position) != 3 or not all(map(math.isfinite, position)):
            raise RuntimeError(f"{label} position is unreadable: {position!r}")
        placements.append((annotation, position, label, owner_type))
    letter_annotation = _early_bound(letter.GetAnnotation(), "IAnnotation")

    def settled() -> None:
        _activate_sheet(adapter, SHEET_NAMES[BANK_SETTINGS_SHEET - 1])
        step("bank settings settled: activate sheet")
        # Preserve the actual native position and independently check current
        # ink clearance, not the helper's requested point (R4's harmless
        # rendered target error was +0.186/-0.185 mm).
        for annotation, baseline, label, expected_owner in placements:
            position = tuple(float(value) for value in (annotation.GetPosition() or ()))
            if len(position) != 3 or not all(map(math.isfinite, position)):
                raise RuntimeError(f"{label} position is unreadable: {position!r}")
            if math.dist(position, baseline) > NOTE_ANCHOR_SETTLE:
                raise RuntimeError(f"{label} moved from {baseline!r} to {position!r}")
            # swAnnotationOwner_e: DrawingView=0, DrawingSheet=1.
            if int(annotation.OwnerType) != expected_owner:
                raise RuntimeError(f"{label} has the wrong native owner: {annotation.OwnerType!r}")
        for note, view, label in captions:
            view.UpdateViewDisplayGeometry()
            step(f"{label} settled: UpdateViewDisplayGeometry")
            extent = note_extent(adapter, note, label=label)
            step(f"{label} settled: note extent redraw")
            violations = bank_setting_caption_violations(extent, _view_outline(view))
            if violations:
                raise RuntimeError(f"{label}: {'; '.join(violations)}; actual extent {extent!r}")
        owner = _early_bound(letter_annotation.Owner, "IView")
        if view_name(adapter, owner) != overall_name:
            raise RuntimeError("spring detail letter is not owned by the bank setting view")
        extent = note_extent(adapter, letter, label="spring detail letter")
        violations = bank_setting_letter_violations(extent, parent_centre, radius)
        if violations:
            raise RuntimeError(f"{'; '.join(violations)}; actual extent {extent!r}")
        assert_imported_precision(adapter, annotations, SETTING_PRECISION)
        step("bank settings settled: imported precision readback")
        for annotation in annotations:
            name = dimension_name(adapter, annotation)
            display = _early_bound(
                _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(), "IDisplayDimension"
            )
            # Read only: SetText on an imported dimension can dirty its source.
            # swDimensionTextCalloutBelow; a multi-line callout reads with CRLF.
            text = str(display.GetText(4) or "").replace("\r\n", "\n")
            if text != SETTING_CALLOUTS[name]:
                raise RuntimeError(
                    f"{name} lost its model-authored setting callout: {text!r}; "
                    "rebuild the source assembly"
                )
            dimension = _early_bound(display.GetDimension2(0), "IDimension")
            tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
            upper, lower = SETTING_BANDS[name]
            if (abs(float(tolerance.GetMaxValue()) - upper / 1000.0) > 1e-9
                    or abs(float(tolerance.GetMinValue()) - lower / 1000.0) > 1e-9):
                raise RuntimeError(f"{name} lost its model-authored setting band")
        for view, kept, label in (
            (drum_view, drum_station_setting.DIMENSION, "drum station setting"),
        ):
            names = {
                dimension_name(adapter, _early_bound(annotation, "IAnnotation"))
                for annotation in (view.GetAnnotations() or ())
            }
            if kept not in names:
                raise RuntimeError(f"{label} dimension did not survive its crop")
        step("bank settings settled: callout, tolerance and crop readback")

    settled()
    return settled


def _place_full_detail_sheet(adapter: Any) -> tuple[float, float]:
    """The whole drive train, side-on, every modeled tooth and thread.

    Returns the scale the view fitted at. The view stays in Default (the view
    policy's FULL_DETAIL role) whatever the ladder picks.
    """
    _activate_sheet(adapter, SHEET_NAMES[FULL_DETAIL_SHEET - 1])
    label = "full-detail side view"
    placed = FULL_DETAIL_SCALE_LADDER[0]
    region = FULL_DETAIL_REGION
    view = place_view(
        adapter,
        str(SOURCE),
        FULL_DETAIL_ORIENTATION,
        (region[0] + region[2]) / 2.0,
        (region[1] + region[3]) / 2.0,
        scale=placed,
    )
    set_hidden_lines_removed(adapter, view)
    configuration = _configure_view(
        adapter, view, exploded=False, role=ViewRole.FULL_DETAIL, label=label
    )
    scale = full_detail_scale(_view_outline(view), placed)
    if scale != placed:
        _set_view_scale(adapter, view, scale, label=label)
    outline = _view_outline(view)
    _shift_view(adapter, view, centre_shift(outline, region), label=f"{label} centring")
    _telemetry.event(
        "drawing.full_detail_view",
        scale=_scale_text(scale),
        configuration=configuration,
        outline_mm=tuple(round(value * 1000.0, 1) for value in _view_outline(view)),
    )
    _heading(adapter, FULL_DETAIL_SHEET)
    _caption_under(
        adapter,
        view,
        # The model's *Right looks from model +X: the machine's LEFT side
        # (DIRECTION_NOTES).
        f"VIEW {FULL_DETAIL_VIEW_LETTER} - {FULL_DETAIL_CAPTION}",
        label=f"{label} caption",
    )
    _note_handle_stake(adapter, view, label=f"{label} stake note")
    _note_cam_stake(adapter, view, label=f"{label} cam stake note")
    _note_lever_pin_peen(adapter, view, label=f"{label} lever pin peen note")
    return scale


def _note_handle_stake(adapter: Any, view: Any, *, label: str) -> None:
    """Point step 7's stake note (rule 23, #1174) at the MHA-DT-32 tip on
    the arm's inboard face (HANDLE_STAKE_TIP_M), the note below and inboard
    of it so its leader leaves the text's right end (handle_stake_note_xy)."""
    stem = frozenset({HANDLE_SCREW_STEM})
    leaf = next(
        (
            leaf
            for leaf in _view_component_leaves(adapter, view, label=label)
            if leaf.visible and _stems_matching(leaf.identities, stem)
        ),
        None,
    )
    if leaf is None:
        raise RuntimeError(f"{label}: the view shows no {HANDLE_SCREW_STEM}")
    (tip_model,) = _anchor_model_points(
        adapter, leaf, (HANDLE_STAKE_TIP_M,), {}, stem=HANDLE_SCREW_STEM, label=label
    )
    tip = model_point_in_view(adapter, view, tip_model, label=label)
    text_xy = handle_stake_note_xy(tip)
    note = _early_bound(
        add_leader_note(
            adapter,
            HANDLE_STAKE_NOTE,
            text_xy=text_xy,
            attach_xy=tip,
            label=label,
            view=view,
        ),
        "INote",
    )
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    points = list(annotation.GetLeaderPointsAtIndex(0) or ())
    shift = 0.0
    # The text does not track its insertion point 1:1 (anchor_note), so the
    # slide is repeated until the leader start settles.
    for _pass in range(NOTE_ANCHOR_PASSES):
        if len(points) < 6:
            raise RuntimeError(f"{label}: the leader is unreadable: {points!r}")
        step_x = tip[0] - HANDLE_STAKE_NOTE_GAP - float(points[0])
        if abs(step_x) <= HANDLE_STAKE_NOTE_SETTLE:
            break
        position = tuple(float(value) for value in (annotation.GetPosition() or ()))
        if len(position) != 3:
            raise RuntimeError(f"{label}: note position is unreadable: {position!r}")
        if not annotation.SetPosition(position[0] + step_x, position[1], position[2]):
            raise RuntimeError(f"{label}: note SetPosition failed")
        rebuild_drawing(adapter, label=f"{label} slid")
        points = list(annotation.GetLeaderPointsAtIndex(0) or ())
        shift += step_x
    extent = note_extent(adapter, note, label=label)
    _telemetry.event(
        "drawing.handle_stake_note",
        tip_mm=tuple(round(value * 1000.0, 2) for value in tip),
        shift_mm=round(shift * 1000.0, 2),
        extent_mm=tuple(round(value * 1000.0, 2) for value in extent),
        leader_start_mm=tuple(round(float(value) * 1000.0, 2) for value in points[:2]),
    )
    # The extent's left is the text's: the leader runs right, to the tip.
    if (
        len(points) < 6
        or float(points[0]) > tip[0] - HANDLE_STAKE_NOTE_GAP / 2.0
        or float(points[0]) < extent[0] + HANDLE_STAKE_NOTE_WIDTH / 2.0
    ):
        raise RuntimeError(
            f"{label}: the leader does not leave the note's right end short of "
            f"the tip {tip[0]:.4f}: text left {extent[0]:.4f}, leader {points!r}"
        )


def _note_cam_stake(adapter: Any, view: Any, *, label: str) -> None:
    """Point step 21's cam stake note (rule 23, #1176) at the front MHA-DT-23
    tap mouth (CAM_TAP_MOUTH_M), the note below and left of it
    (cam_stake_note_xy). The front cam is the one furthest right: the Right
    view has south at its right."""
    stem = frozenset({CAM_STEM})
    tips: list[tuple[float, float]] = []
    for leaf in _view_component_leaves(adapter, view, label=label):
        if not (leaf.visible and _stems_matching(leaf.identities, stem)):
            continue
        (mouth,) = _anchor_model_points(
            adapter, leaf, (CAM_TAP_MOUTH_M,), {}, stem=CAM_STEM, label=label
        )
        tips.append(model_point_in_view(adapter, view, mouth, label=label))
    if not tips:
        raise RuntimeError(f"{label}: the view shows no {CAM_STEM}")
    tip = max(tips)
    note = _early_bound(
        add_leader_note(
            adapter,
            CAM_STAKE_NOTE,
            text_xy=cam_stake_note_xy(tip),
            attach_xy=tip,
            label=label,
            view=view,
        ),
        "INote",
    )
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    points = list(annotation.GetLeaderPointsAtIndex(0) or ())
    _telemetry.event(
        "drawing.cam_stake_note",
        tips_mm=tuple(tuple(round(value * 1000.0, 2) for value in t) for t in tips),
        extent_mm=tuple(
            round(value * 1000.0, 2) for value in note_extent(adapter, note, label=label)
        ),
        leader_mm=tuple(round(float(value) * 1000.0, 2) for value in points),
    )
    if len(points) < 6:
        raise RuntimeError(f"{label}: the leader is unreadable: {points!r}")


def _note_lever_pin_peen(adapter: Any, view: Any, *, label: str) -> None:
    """Point step 22C's peen note at MHA-DT-30 in the MHA-DT-16 hub
    (LEVER_PIN_CENTRE_M), the note right of it (lever_pin_peen_note_xy)."""
    stem = frozenset({LEVER_PIN_STEM})
    tips: list[tuple[float, float]] = []
    for leaf in _view_component_leaves(adapter, view, label=label):
        if not (leaf.visible and _stems_matching(leaf.identities, stem)):
            continue
        (centre,) = _anchor_model_points(
            adapter, leaf, (LEVER_PIN_CENTRE_M,), {}, stem=LEVER_PIN_STEM, label=label
        )
        tips.append(model_point_in_view(adapter, view, centre, label=label))
    if len(tips) != 1:
        raise RuntimeError(f"{label}: expected one visible {LEVER_PIN_STEM}, got {tips!r}")
    (tip,) = tips
    note = _early_bound(
        add_leader_note(
            adapter,
            LEVER_PIN_PEEN_NOTE,
            text_xy=lever_pin_peen_note_xy(tip),
            attach_xy=tip,
            label=label,
            view=view,
        ),
        "INote",
    )
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    points = list(annotation.GetLeaderPointsAtIndex(0) or ())
    _telemetry.event(
        "drawing.lever_pin_peen_note",
        tip_mm=tuple(round(value * 1000.0, 2) for value in tip),
        extent_mm=tuple(
            round(value * 1000.0, 2) for value in note_extent(adapter, note, label=label)
        ),
        leader_mm=tuple(round(float(value) * 1000.0, 2) for value in points),
    )
    if len(points) < 6:
        raise RuntimeError(f"{label}: the leader is unreadable: {points!r}")


def _source_dirty_tracer(source_model: Any) -> Callable[[str], None]:
    """Return ``step(name)``: log the released source's save flag after a step.

    The drawing save writes a dirty source, which the fingerprint guard only
    sees after the fact (run 20261001T035353825Z: drive-train drawing changed
    the released source with no step named).  Each transition is logged with
    the step that caused it, so the next leaf names the culprit.
    """
    state = {"dirty": bool(source_model.GetSaveFlag())}

    def step(name: str) -> None:
        dirty = bool(source_model.GetSaveFlag())
        _telemetry.event("drive_train.source_save_flag", step=name, dirty=dirty)
        if dirty == state["dirty"]:
            return
        state["dirty"] = dirty
        report = _telemetry.warn if dirty else _telemetry.info
        report(f"drive-train source went {'DIRTY' if dirty else 'clean'} after {name}")

    return step


def _place_package(
    adapter: Any, facts: SourceFacts, step: Callable[[str], None]
) -> tuple[dict[str, tuple[float, float]], list[BalloonLanding], Callable[[], None]]:
    """Place every sheet; return each sheet's scale as placed, and every
    balloon landing.

    Every view is placed and pointed at its policy configuration first, then
    the cluster views are exploded, isolated and fitted, and only then is the
    BOM table inserted; after it come only the BOM links and balloons -- the
    frame drawing's order. A view configuration switch made once the BOM table
    (bound to Default Simplified) exists dirtied the released source, and the
    drawing save wrote it: farm probes read the source's save flag after every
    drawing step, and it went dirty on the rebuild of the first switch after
    ``insert_bom_table`` -- the cone-crank cluster view, and, with every switch
    moved ahead of the explodes but not the BOM, the sequence reference view --
    and clean again on ``save_drawing``. The
    full-detail view stays in Default, so it switches nothing.
    """
    _create_package_sheets(adapter)
    step("create sheets")
    findings = _place_assembled_sheet(adapter, facts)
    step("assembled sheet")
    bom_view = _place_bom_view(adapter)
    step("BOM view")
    findings += _place_sequence_sheet(adapter, facts)
    step("sequence sheet")
    findings += _place_crank_sheet(adapter, facts)
    step("crank sheet")
    findings += _place_bank_sheet(adapter, facts)
    step("bank sheet")
    settings_settled = _place_bank_setting_sheet(adapter, facts, step)
    step("bank setting dimensions")
    findings += _place_fit_sheet(adapter, facts)
    step("fit sheet")
    findings += _place_checks_sheet(adapter, facts)
    step("checks sheet")
    findings += _place_setting_sheet(adapter, facts)
    step("setting sheet")
    findings += _place_acceptance_sheet(adapter)
    step("acceptance sheet")
    full_detail = _place_full_detail_sheet(adapter)
    step("full-detail sheet")
    findings += _place_continuation_sheet(adapter, facts)
    step("continuation sheet")
    findings += _place_cone_base_sheet(adapter, facts)
    step("cone base sheet")
    cluster_views = {}
    for cluster in CLUSTER_SHEETS:
        cluster_views[cluster] = _place_cluster_view(adapter, cluster)
        step(f"{cluster} view")
    tip_detail = _place_cone_tip_detail(adapter)
    step("cone tip detail view")
    cluster_scales = {}
    for cluster, view in cluster_views.items():
        cluster_scales[cluster] = _fit_cluster_view(adapter, cluster, view, facts)
        step(f"{cluster} fit")
    tip_scale, tip_outline, tip_origin = _fit_cone_tip_detail(
        adapter, tip_detail, cluster_views["cone-set"], facts
    )
    step("cone tip detail fit")
    bom_name, items = _insert_bom(adapter, bom_view, facts)
    step("BOM table")
    # (sheet, balloons, landings) per ring: the cone set's sheet carries two,
    # each uncrossed on its own.
    placed = []
    for cluster, view in cluster_views.items():
        sheet_name = SHEET_NAMES[CLUSTER_SHEETS[cluster] - 1]
        placed.append(
            (
                sheet_name,
                *_balloon_cluster_sheet(
                    adapter,
                    cluster,
                    view,
                    facts,
                    cluster_scales[cluster],
                    bom_name=bom_name,
                    items=items,
                    elsewhere=CONE_TIP_DETAIL_STEMS if cluster == "cone-set" else frozenset(),
                ),
            )
        )
        step(f"{cluster} balloons")
        if cluster == "cone-set":
            placed.append(
                (
                    sheet_name,
                    *_balloon_cone_tip_detail(
                        adapter,
                        view,
                        tip_detail,
                        facts,
                        scale=tip_scale,
                        parent_scale=cluster_scales[cluster],
                        outline=tip_outline,
                        origin=tip_origin,
                        parent_balloons=placed[-1][1],
                        bom_name=bom_name,
                        items=items,
                    ),
                )
            )
            step("cone tip detail balloons")
    assert_full_detail_view(adapter, label="drive-train package")
    for sheet_name, sheet_balloons, _landings in placed:
        _final_balloon_uncross(adapter, sheet_name, sheet_balloons)
    step("balloon uncross")
    _check_package_layout(findings)
    step("layout check")
    landings = [landing for _sheet, _balloons, ring in placed for landing in ring]
    return package_sheet_scales(cluster_scales, full_detail), landings, settings_settled


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source assembly is missing: {SOURCE}")
    fingerprint = _source_fingerprint(SOURCE)
    check("open drive-train drawing source", adapter.open_model(str(SOURCE)))
    source_model = _early_bound(adapter.currentModel, "IModelDoc2")
    if bool(source_model.GetSaveFlag()):
        raise RuntimeError("drive-train source assembly is already dirty; refusing to discard changes")
    read_required_properties(
        source_model,
        ("Number", "Revision", "Title", "Material Specification", "Finish", "Quantity"),
        required=("Number", "Revision", "Material Specification", "Finish", "Quantity"),
    )
    source_title = str(source_model.GetTitle() or "")
    if not source_title:
        raise RuntimeError("drive-train source assembly has no document title")

    artifacts: dict[str, str] | None = None
    try:
        try:
            facts = _validate_source(source_model)
            step = _source_dirty_tracer(source_model)
            step("validate source")
            sheet_scales, landings, settings_settled = _place_package(adapter, facts, step)

            def assert_source_clean(where: str) -> None:
                # Saving the drawing would write a dirty released source.
                step(where)
                if bool(source_model.GetSaveFlag()):
                    raise RuntimeError(
                        f"drive-train drawing dirtied the released source assembly "
                        f"by {where}; the per-step trace names the step"
                    )

            assert_source_clean("package placement")
            artifacts = finalize_drawing(
                adapter,
                OUTPUTS,
                layout=SPEC.layout,
                pdf_title="Drive-Train Assembly Drawing Package",
                scale=ASSEMBLED_SCALE,
                expected_sheet_names=SHEET_NAMES,
                sheet_layouts=SHEET_LAYOUTS,
                sheet_scales=sheet_scales,
                settled_checks=(
                    lambda: assert_balloon_landings(adapter, landings),
                    lambda: assert_source_clean("finalize rebuilds"),
                    settings_settled,
                ),
            )
        except Exception:
            _export_failure_pdf(adapter, "build")
            raise
    finally:
        primary_error = sys.exception()
        cleanup_errors: list[str] = []
        if artifacts is None:
            try:
                active_model = adapter.currentModel
                if active_model is not None:
                    active_model = _early_bound(active_model, "IModelDoc2")
                    if int(active_model.GetType()) == 3:
                        drawing_title = str(active_model.GetTitle() or "")
                        if drawing_title:
                            adapter.swApp.CloseDoc(drawing_title)
                        else:
                            cleanup_errors.append("generated drive-train drawing has no title")
            except Exception as exc:  # noqa: BLE001
                cleanup_errors.append(f"failed to close generated drive-train drawing: {exc}")
        try:
            adapter.swApp.CloseDoc(source_title)
            if adapter.swApp.GetOpenDocumentByName(str(SOURCE.resolve())) is not None:
                cleanup_errors.append(f"drive-train source {source_title!r} remained open")
        except Exception as exc:  # noqa: BLE001
            cleanup_errors.append(f"failed to close drive-train source {source_title!r}: {exc}")
        try:
            after = _source_fingerprint(SOURCE)
            if after != fingerprint:
                cleanup_errors.append(
                    "drive-train drawing generation changed the released source assembly: "
                    f"{fingerprint!r} -> {after!r}"
                )
        except Exception as exc:  # noqa: BLE001
            cleanup_errors.append(f"failed to verify drive-train source fingerprint: {exc}")
        if cleanup_errors:
            message = "; ".join(cleanup_errors)
            if primary_error is not None:
                _telemetry.warn(f"drive-train drawing cleanup after failure: {message}")
            else:
                raise RuntimeError(message)

    if artifacts is None:
        raise RuntimeError("drive-train drawing package returned no artifacts")
    return artifacts


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[ARTIFACT_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

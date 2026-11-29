r"""Create the eight-sheet paper-drive assembly drawing (MHA-PD-00).

Sheet 1 keeps the Front/Right/Isometric views of the whole paper drive and
balloons the chain and the spare sprocket on the isometric. Sheet 2 carries
a ballooned isometric of the transgear (the hanger, the latch, the disc cluster
and the knob stack) and the hanger pivot's section. Sheet 3 draws the hanger,
the disc cluster and the knob stack apart along their axes on
PAPER_DRIVE_EXPLODED, seen from above, and balloons every part it shows.
Sheet 4 balloons the bar, its clamps and the platen group on
PAPER_DRIVE_EXPLODED and prints their steps. Sheet 5 prints the transgear's
assembly steps; sheets 6 on continue them, and sheet 7 carries DETAIL K, the
knob bore's setting from the arm's pin bore as the assembly's own model
dimensions, beside the step that sets it; sheet 12 prints the chain fit-up
(CONTRACT-paper-drive.md §13.2). Sheet 15 carries the complete native BOM,
split horizontally into two pieces at measured row heights, and an assembly
reference. The BOM identifies the current inch
reducer, finite stock-form integral pinions and purchased feed rack; sheet 1 gives the
selected chain ratio's reference paper travel. Gear cutting data stays on the
gear sheets. The chain fit-up includes the actual loaded collar/disc overlap
inspection with the trial platen removed and the operating latch pose held;
nominal model clearance does not replace that shop inspection. Engaged feed
uses the source-qualified inward-rounded cut-end operating window, not
unbounded platen travel or nominal first-gap phasing. Build-time formatting
reads the verified frozen isolated-feed-datum report, then guards the complete
located paper sweep; imports require no packet and never run a proof. This
conditional MODEL scope is not whole-unit SHAKE/I+B or shop-hardware admission.
Every step is numbered by ``pd_paper_drive_assembly_steps``; values retain
their owning specs and actual critical gear/seat/load inspections remain required.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
import json
import math
import sys
import textwrap
from typing import Any, Callable, Iterable, Sequence

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    dimension_name,
    place_view,
    view_name,
)

import _chain as chain
from _check import check
from _com import _early_bound
from _component_order import by_name
from _component_references import component_identity
from sh_vn_chain_link_spec import (
    INNER_LINK_BOM_DESCRIPTION,
    INNER_LINK_CONFIGURATION,
    OUTER_LINK_BOM_DESCRIPTION,
    OUTER_LINK_CONFIGURATION,
)
import _config
from _drawing_balloon_display import rendered_balloon_circle
from _drawing_balloons import (
    BalloonAnchor,
    BalloonLanding,
    _anchor_model_points,
    _shown_instances,
    _view_component_leaves,
    _view_explode_offsets,
    add_component_bom_balloons,
    assert_balloon_landings,
    isolate_drawing_view_components,
    set_drawing_view_instance_visibility,
)
from _assembly_contract import assembly_contract
from _drawing_common import (
    _SW_SHADED_EDGES,
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    set_high_quality_shaded_with_edges,
)
from _layout_geometry import LeaderSegment, find_leader_leader_crossings
from _drawing_leader_notes import add_leader_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DRAWING_TEMPLATES, DrawingLayout
from _drawing_detail_crop import native_circle_geometry
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision
from _drawing_hidden_sketches import _show_base_view_sketches
from _drawing_sections import create_section_view
from _drawing_sheets import create_blank_drawing_sheets
from _general_table import insert_general_table, table_column_widths
from _drawing_tables import (
    BomSnapshot,
    _bom_column_hidden_at,
    _bom_physical_columns,
    _bom_mutable_visibility_index,
    bom_row_identities,
    insert_bom_table,
    validate_bom_number_property,
)
from _drawing_view_configuration import (
    SIMPLIFIED_VIEW_CONFIGURATION,
    ViewRole,
    apply_view_configuration,
    assert_full_detail_view,
    set_view_exploded_state,
    view_configuration,
)
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _pd_paper_drive_explode import exploded_view_name
from _section_axis import position_section_caption
from _session import run_build
import _telemetry
from _column_clamp_interface import BAR_DEPTH
from _hole_spec import NUMBER_DRILL_MM, TAP_DRILL_MM, blind_cut_dia_mm
from _printed_tolerance import printed_deviations
from _recording_geometry import RECORDING_PAPER_HEIGHT_MM, RECORDING_PAPER_WIDTH_MM
import paper_drive_mesh_check as mesh_check
import pd_latch_hook_geometry as hook_geometry
import paper_drive_rack_setup as rack_setup
import pd_paper_drive_assembly_steps as steps
import pd_paper_drive_knob_setting_spec as knob_setting
import pd_paper_drive_cluster_float_spec as cluster_float
import pd_paper_drive_setting_details_spec as setting_details
import pd_paper_drive_explode_spec as explode
import pd_platen_guide_spec as platen_guide
import pd_platen_bottom_guide_spec as bottom_guide
import pd_feed_rack_spec as feed_rack
import pd_feed_rack_screw_spec as rack_screw
import pd_platen_spec as platen
import pd_guide_lock_spec as guide_lock
import pd_support_bar_spec as support_bar
import pd_transgear_arm_geometry as arm_geometry
import pd_transgear_arm_plate_geometry as plate_geometry
import pd_transgear_disc_hub_geometry as hub_geometry
import pd_transgear_disc_hub_spec as hub
import pd_transgear_drive_collar_spec as collar
import pd_transgear_knob_bush_geometry as knob_bush
import pd_transgear_knob_shaft_spec as knob_shaft
import pd_transgear_removable_spec as sprocket
import _sprocket_seat_geometry as seat_geometry
import transgear_cluster_fit as cluster_fit
import transgear_hanger_joints as joints
import pd_vn_transgear_arm_plate_screw_spec as plate_screw
import pd_transgear_disc_screw_spec as disc_screw
import pd_vn_transgear_knob_cup_screw_spec as cup_screw
import pd_vn_transgear_pivot_screw_spec as pivot_screw
import pd_vn_transgear_pivot_spring_spec as spring
import pd_rack_pinion_spec as disc
import pd_transgear_feed_pinion_spec as feed_pinion
import pd_vn_transgear_arm_plate_locating_pin_spec as plate_locating_pin
import _transgear_arm_plate_locating_interface as plate_locating_interface
from paper_drive_rack_travel import OPERATING_LIMIT_PLACES, RackOperatingDomain


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_paper_drive_assembly"]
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

# Native balloon membership is independent of the simplified rendered reference.
BOM_CONFIGURATION = "Default"

SHEET_NAMES = (
    "ASSEMBLED VIEWS",
    "TRANSGEAR VIEWS",
    "TRANSGEAR EXPLODED",
    "PLATEN AND SUPPORT",
    "ASSEMBLY AND FIT-UP",
    "ASSEMBLY AND FIT-UP (CONT.)",
    "ASSEMBLY AND FIT-UP (CONT. 2)",
    "ASSEMBLY AND FIT-UP (CONT. 3)",
    "ASSEMBLY AND FIT-UP (CONT. 4)",
    "ASSEMBLY AND FIT-UP (CONT. 5)",
    # #2425: the bush press and the knob cup's facing, bond and screw steps
    # take one more fit-up sheet.
    "ASSEMBLY AND FIT-UP (CONT. 6)",
    "CHAIN FIT-UP",
    "SETTING DETAILS",
    "SETTING TABLE",
    "BILL OF MATERIALS",
)
# Geometric settings print as native dimensions on SETTING DETAILS; other
# measurable settings and acceptances go in SETTING TABLE, cited by the steps.
SETTING_DETAIL_SHEET = "SETTING DETAILS"
SETTING_TABLE_SHEET = "SETTING TABLE"
if SPEC.layout is not DrawingLayout.LANDSCAPE:
    raise AssertionError("the paper-drive sheet coordinates are landscape")
SHEET_LAYOUTS = {name: DrawingLayout.LANDSCAPE for name in SHEET_NAMES}

# --- sheet 1: the whole paper drive, front, right and isometric -------------
# SolidWorks pads the view outline (projected model box) by a fixed sheet-space
# margin, so rescale checks read it back via step_down_to_fit. At 1:4 the front
# and right views sit above the lower-left caption field, and the isometric fits
# with its balloon ring above the title block.
ASSEMBLED_SCALE = (1.0, 4.0)
FRONT_CENTER = (0.095, 0.190)
RIGHT_CENTER = (0.205, 0.190)
ISO_CENTER = (0.330, 0.170)
# The isometric steps down to 1:5 if its native ring overflows at 1:4. It is
# the full-detail view, which references Default at every scale.
ISO_SCALE_LADDER = (ASSEMBLED_SCALE, (1.0, 5.0))
# The isometric's balloon ring: left of it the right view, below it the
# title block (top 0.066), the sheet's drawing border round the rest.
ISO_RING_LIMITS = (0.235, 0.069, 0.418, 0.267)
ASSEMBLED_CAPTION_XY = (0.018, 0.120)

# --- last sheet: full qualified Numbers and two native BOM pieces ------------
# Column widths match the drive-train BOM so Part Numbers do not wrap; the
# horizontal split is chosen only after text, widths, and row heights rebuild.
BOM_COLUMN_WIDTHS = {
    "item": 0.012,
    "part": 0.048,
    "description": 0.118,
    "quantity": 0.012,
}
BOM_DESCRIPTION_MAX_CHARS = 41
BOM_ROW_HEIGHT = 0.0055
BOM_ANCHOR = (0.018, 0.262)
BOM_SECOND_ANCHOR = (
    BOM_ANCHOR[0] + sum(BOM_COLUMN_WIDTHS.values()) + 0.008,
    BOM_ANCHOR[1],
)
BOM_REFERENCE_SCALE = (1.0, 10.0)
BOM_REFERENCE_CENTER = (0.060, 0.065)
BOM_REFERENCE_LIMITS = (0.018, 0.028, 0.095, 0.104)
# Caption top sits below the BOM tables' bottom rows (~0.117 m on 48 rows).
BOM_REFERENCE_CAPTION_XY = (0.100, 0.100)
BOM_REFERENCE_CAPTION = (
    "REFERENCE\n"
    f"BALLOONS: SHEETS 1-{SHEET_NAMES.index('PLATEN AND SUPPORT') + 1}\n"
    f"ASSEMBLY: SHEETS {SHEET_NAMES.index('PLATEN AND SUPPORT') + 1}-"
    f"{SHEET_NAMES.index('CHAIN FIT-UP') + 1}"
)
# The ASME B landscape sheet's inner border, bottom edge, and the clearance
# the BOM keeps above it.
SHEET_INNER_BORDER_BOTTOM = 0.0127
BOM_BORDER_CLEARANCE = 0.003
# Transgear isometric at 2:3 above the title block. The MHA-PD-14 hook ear
# extends the view height to 137.6 mm (ring 171.6 mm in a 172.0 mm field), so
# transgear_view_shift centres it vertically.
TRANSGEAR_VIEW_SCALE = (2.0, 3.0)
TRANSGEAR_VIEW_CENTER = (0.346, 0.170)
BALLOON_MARGIN = 0.012
TRANSGEAR_CAPTION_XY = (0.222, 0.082)
# Sheet 2 isometric ring field, clearing the drawing border and caption.
SHEET_TWO_RING_LIMITS = (0.185, 0.090, 0.415, 0.262)
BALLOON_RING_REACH = BALLOON_MARGIN + 0.005
# Hanger pivot stack (step 16) in sheet 2's left field, clear of the isometric.
# A 1:1 *Top circular-cropped locator on the MHA-PD-VN-57 axis carries cutting
# line A-A vertically (machine -Z points down the sheet). SECTION A-A at 2:1
# cuts every part of the stack (including the spring under the head) and
# balloons each part. Points are in the screw part frame (mm): head underside
# at y = 0, shoulder along -Y onto the bar back face, bar front face at
# -(SHOULDER_LEN + BAR_DEPTH).
PIVOT_VIEW_ORIENTATION = "*Top"
# Model mm about the stack's midpoint that frame the head to the front face.
PIVOT_FRAME_RADIUS_MM = 15.0
PIVOT_LOCATOR_SCALE = (1.0, 1.0)
PIVOT_LOCATOR_CENTER = (0.150, 0.228)
PIVOT_LOCATOR_RADIUS = (
    (PIVOT_FRAME_RADIUS_MM + 1.0) * PIVOT_LOCATOR_SCALE[0] / PIVOT_LOCATOR_SCALE[1]
) / 1000.0
# The cutting line's half-length on the sheet: at least 1 mm past the stack
# each way along the axis (a full section's line must span the parts it cuts),
# inside the locator's circle.
PIVOT_CUT_HALF = (
    PIVOT_FRAME_RADIUS_MM * PIVOT_LOCATOR_SCALE[0] / PIVOT_LOCATOR_SCALE[1] / 1000.0
)
PIVOT_SECTION_LABEL = "A"
PIVOT_SECTION_SCALE = (2, 1)
PIVOT_SECTION_CENTER = (0.095, 0.120)
PIVOT_SECTION_RADIUS = (
    PIVOT_FRAME_RADIUS_MM * PIVOT_SECTION_SCALE[0] / PIVOT_SECTION_SCALE[1] / 1000.0
)
# The native "SECTION A-A" caption goes under the section and its balloons.
PIVOT_SECTION_CAPTION_XY = (
    PIVOT_SECTION_CENTER[0],
    PIVOT_SECTION_CENTER[1] - PIVOT_SECTION_RADIUS - BALLOON_RING_REACH - 0.010,
)
PIVOT_SCREW_INSTANCE = "pd-vn-transgear-pivot-screw-1"
PIVOT_VIEW_INSTANCES = frozenset(
    {
        "pd-support-bar-1",
        PIVOT_SCREW_INSTANCE,
        "pd-vn-transgear-pivot-spring-1",
        "pd-transgear-pivot-spacer-1",
        "pd-transgear-arm-1",
    }
)
PIVOT_FRONT_FACE_Y = -(pivot_screw.SHOULDER_LEN + BAR_DEPTH)
PIVOT_VIEW_CENTRE_MM = (0.0, (pivot_screw.HEAD_H + PIVOT_FRONT_FACE_Y) / 2.0, 0.0)
if (pivot_screw.HEAD_H - PIVOT_FRONT_FACE_Y) / 2.0 + 1.0 > PIVOT_FRAME_RADIUS_MM:
    raise AssertionError("the pivot circles must frame head to front face")
# In this assembly section, IView returns no edges for cut components and hit
# tests miss the support bar, so add_component_bom_balloons cannot attach.
# Instead, circular-balloon leader notes point into each part's cut face using
# validated BOM item numbers. Coaxial tips are in the screw part frame (mm) as
# (y along axis, r off axis) on the section plane, alternating sides so each
# column's leaders stay in tip order.
_PIVOT_FLOOR_Y = -spring.MODEL_HEIGHT
_PIVOT_ARM_FRONT_Y = -(pivot_screw.SHOULDER_LEN - joints.SPACER.LENGTH)
PIVOT_BALLOON_TIPS = (
    (
        "pd-vn-transgear-pivot-screw",
        "left",
        pivot_screw.HEAD_H / 2.0,
        (pivot_screw.SOCKET_AF / math.sqrt(3.0) + pivot_screw.HEAD_DIA / 2.0) / 2.0,
    ),
    (
        "pd-vn-transgear-pivot-spring",
        "right",
        -spring.MODEL_HEIGHT / 2.0,
        (spring.ID + spring.OD) / 4.0,
    ),
    (
        "pd-transgear-arm",
        "left",
        (_PIVOT_FLOOR_Y + _PIVOT_ARM_FRONT_Y) / 2.0,
        (arm_geometry.PIVOT_BORE_DIA / 2.0 + arm_geometry.SPOT_FACE_DIA / 2.0) / 2.0,
    ),
    (
        "pd-transgear-pivot-spacer",
        "right",
        _PIVOT_ARM_FRONT_Y - joints.SPACER.LENGTH / 2.0,
        (joints.SPACER.BORE_DIA + joints.SPACER.OD) / 4.0,
    ),
    (
        "pd-support-bar",
        "left",
        -pivot_screw.SHOULDER_LEN - BAR_DEPTH / 2.0,
        support_bar.PIVOT_TAP_CSK_DIA / 2.0 + 2.0,
    ),
)
if {stem for stem, *_ in PIVOT_BALLOON_TIPS} != {
    name.rsplit("-", 1)[0] for name in PIVOT_VIEW_INSTANCES
}:
    raise AssertionError("the pivot section balloons exactly its shown families")
# Balloon columns sit BALLOON_MARGIN outside the section circle; 12 mm pitch
# keeps 3.5 mm tall balloon boxes separated so the layout audit does not merge
# them.
PIVOT_BALLOON_GAP = BALLOON_MARGIN
PIVOT_BALLOON_PITCH = 0.012
_SW_BALLOON_CIRCULAR = 1  # swBalloonStyle_e.swBS_Circular, the BOM balloons'
_SW_BALLOON_FIT_2_CHARS = 2  # swBalloonFit_e, the BOM balloons' size


def spread_balloon_column(tip_ys: Sequence[float], pitch: float) -> list[float]:
    """Balloon heights for one column whose tips sit at ``tip_ys`` (top
    down): the same order, at least ``pitch`` apart, centred on the tips."""
    if any(b > a for a, b in zip(tip_ys, tip_ys[1:])):
        raise ValueError(f"column tips must run top down: {tip_ys!r}")
    ys: list[float] = []
    for tip in tip_ys:
        ys.append(tip if not ys else min(tip, ys[-1] - pitch))
    shift = (sum(tip_ys) - sum(ys)) / len(ys) if ys else 0.0
    return [y + shift for y in ys]


PIVOT_VIEW_REF = (
    f"SECTION {PIVOT_SECTION_LABEL}-{PIVOT_SECTION_LABEL}, "
    f"SHEET {SHEET_NAMES.index('TRANSGEAR VIEWS') + 1}"
)
# The 1:1 locator that carries the cutting line: a *Top view, so it takes a
# letter, and sheet 1's front view carries its viewing arrow.
PIVOT_LOCATOR_LETTER = "B"
PIVOT_LOCATOR_CAPTION = (
    f"VIEW {PIVOT_LOCATOR_LETTER} {PIVOT_LOCATOR_SCALE[0]:g}:{PIVOT_LOCATOR_SCALE[1]:g}"
)
PIVOT_LOCATOR_CAPTION_XY = (
    PIVOT_LOCATOR_CENTER[0] - PIVOT_LOCATOR_RADIUS - 0.030,
    PIVOT_LOCATOR_CENTER[1] + 0.002,
)

CROP_NO_ERROR = 1  # swCropViewErrors_e.swCropViewErrors_NoError

# --- sheet 3: the transgear drawn apart, two isometric views ------------------
# PAPER_DRIVE_EXPLODED separates the hanger plate, disc cluster, and knob stack
# along machine Z. Drawn in *Isometric so Z-axis circles project as ellipses
# instead of edge-on lines, split into two views (hanger + knob stack on the
# left, disc cluster on the right) so the disc does not occlude the knob stack.
# Both are full-detail (Default BOM) at fixed 2:3 scale (matching sheet 2);
# outlines exceeding their field are rejected.
TRANSGEAR_EXPLODED_ORIENTATION = "*Isometric"
TRANSGEAR_EXPLODED_SCALE = (2.0, 3.0)
if (
    view_configuration(TRANSGEAR_EXPLODED_SCALE, _SW_SHADED_EDGES, ViewRole.FULL_DETAIL)
    != BOM_CONFIGURATION
):
    raise AssertionError(
        "the transgear explode's scale would leave the BOM configuration"
    )
CLUSTER_STEMS = frozenset(
    {
        "pd-transgear-pin",
        "pd-transgear-rear-bushing",
        "pd-transgear-feed-pinion",
        "pd-rack-pinion",
        "pd-transgear-disc-hub",
        "pd-vn-transgear-hub-key-pin",
        explode.DISC_SCREW,
        "pd-transgear-front-bushing",
        "pd-vn-transgear-retaining-ring",
        "pd-vn-transgear-cluster-shim",
    }
)
if not CLUSTER_STEMS < explode.TRANSGEAR_SHOWN_STEMS:
    raise AssertionError("the disc cluster's view shows exploded transgear families")


@dataclass(frozen=True)
class ExplodedGroup:
    """One sheet-3 view: its families, where it is placed and its ring field.
    A ``ring_floor`` lets a ring too tall for the field run down to it where
    its balloons clear the title block (exploded_ring_shift)."""

    label: str
    stems: frozenset[str]
    center: tuple[float, float]
    ring_limits: Box
    ring_floor: float | None = None


# The title block's top-left corner, kept 3 mm clear as sheet 1's isometric
# field keeps its top (ISO_RING_LIMITS).
TITLE_BLOCK_KEEP_OUT = (
    DRAWING_TEMPLATES[SPEC.layout].title_block_left_m - 0.003,
    DRAWING_TEMPLATES[SPEC.layout].title_block_top_m + 0.003,
)
# Left view ring (knob stack + hanger) is ~199 mm tall at 2:3 (#2425 cup screw
# extends behind the cup), so ring_floor lets it extend down into the open field
# left of the title block (x 218-420, y 13-66 mm). Right view is the cluster.
TRANSGEAR_EXPLODED_GROUPS = (
    ExplodedGroup(
        "knob stack and hanger exploded",
        explode.TRANSGEAR_SHOWN_STEMS - CLUSTER_STEMS,
        (0.140, 0.168),
        (0.018, 0.070, 0.262, 0.267),
        ring_floor=0.018,
    ),
    ExplodedGroup(
        "disc cluster exploded",
        CLUSTER_STEMS,
        (0.341, 0.193),
        (0.268, 0.120, 0.415, 0.267),
    ),
)
TRANSGEAR_EXPLODED_CAPTION_XY = (0.270, 0.112)
TRANSGEAR_EXPLODED_CAPTION_WIDTH = 52  # characters, above the title block

# --- sheet 4: the platen-and-support steps, the ballooned exploded view -----
# Shows PAPER_DRIVE_EXPLODED isolated to platen-and-support families, stepping
# down the scale ladder until the native ring fits right of the steps.
# Full-detail (release-manager ruling, PR #1895) so balloons resolve against the
# Default BOM; Default Simplified occurrences resolve as item '*'.
EXPLODED_SCALE_LADDER = ((1.0, 3.0), (1.0, 4.0), (1.0, 5.0))
EXPLODED_VIEW_ROLE = ViewRole.FULL_DETAIL
if any(
    view_configuration(scale, _SW_SHADED_EDGES, EXPLODED_VIEW_ROLE) != BOM_CONFIGURATION
    for scale in EXPLODED_SCALE_LADDER
):
    raise AssertionError(
        "a rescale on the exploded-view ladder would leave the BOM configuration"
    )
EXPLODED_SCALE = EXPLODED_SCALE_LADDER[0]
EXPLODED_CENTER = (0.318, 0.168)
PLATEN_NOTE_XY = (0.018, 0.262)
# The steps' right limit, left of the exploded view's balloon ring.
PLATEN_NOTE_RIGHT = 0.222
EXPLODED_RING_LIMITS = (PLATEN_NOTE_RIGHT + 0.003, 0.069, 0.418, 0.267)

# --- step sheets: ordered steps in two columns, shared note-field budgets ---
FITUP_SCALE = (1.0, 10.0)
FITUP_REFERENCE_CENTER = (0.100, 0.045)
FITUP_LINE_WIDTH = 68  # characters; default-format note text
STEP_LINE_PITCH = 0.0045  # default-format note line pitch (sheet m)
# Each column's top-left corner, then its right limit and lowest y: the left
# column stops above the reference view; the right column stops above the
# title block (top 0.066).
FITUP_NOTE_XY = ((0.018, 0.262), (0.215, 0.262))
FITUP_NOTE_LIMITS = ((0.210, 0.075), (0.418, 0.072))
# Where the transgear's steps and the chain fit-up's begin.
FITUP_TRANSGEAR_KEY = "disc-cluster-assembled"
FITUP_CHAIN_KEY = "loaded-rack-geometry-checked"

# DETAIL K: DRO setting of knob bore N from arm pin bore S, importing the
# hidden KnobSettingReference chain (pd_paper_drive_knob_setting_spec) at 1:1
# in *Front (matching the front-up mill setup). Cropped to a circle centred on
# S-K (framing S, right-angle corner Q, K, and plate-screw tap T). One-word
# dimension labels stay between extension lines; S, N, and T are lettered on
# short leaders and keyed in the legend to the left.
KNOB_SETTING_VIEW_NAME = steps.KNOB_SETTING_VIEW_NAME
# Sheet carrying the arm-plate-located step and DETAIL K (see STEP_SHEETS).
KNOB_SETTING_SHEET = "ASSEMBLY AND FIT-UP (CONT. 2)"
KNOB_SETTING_SCALE = (1.0, 1.0)
KNOB_SETTING_CENTER = (0.320, 0.097)
KNOB_SETTING_RADIUS = 0.024
# Offset for ALONG/ACROSS text: clears the crop circle and keeps extension
# lines ~4 mm below the second step column.
KNOB_SETTING_TEXT_OFFSET = 0.024
# S-to-N set band (43.794 +0.050/-0 mm) spans the crop diameter, so its text
# sits past S away from Q; 0.018 m offset keeps N's extension line above the
# title block border.
KNOB_SETTING_CENTRE_TEXT_PAST = 0.045
KNOB_SETTING_CENTRE_TEXT_OFFSET = 0.018
KNOB_SETTING_ARROWS_OUTSIDE = 1  # swDimensionArrowsSide_e.swDimArrowsOutside
# The MHA-PD-28 bush is pressed and reamed in the plate before the plate is
# set (#2425), so the knob bore N the located step indicates is the bush's.
KNOB_SETTING_INSTANCES = frozenset(
    {"pd-transgear-arm-1", "pd-transgear-arm-plate-1", "pd-transgear-knob-bush-1"}
)
# Acceptance for 'true' at arm-plate-located (exception PD-00-knob-setting-true):
# a null sweep under .0005 in puts each centre within .00025 in (read on the
# shop's 1 um lever indicator, shop.toml gauges.dti, owner 2026-11-17). Pivot
# leverage amplifies across error to <= .0022 in, within the .004 in setup
# radius (owner ruling 2026-11-08 (Pedro), #2144 item 5.3), and keeps radial
# error (.0008 in) inside the S-N set band. Only the sweep prints (as a
# setting-table row). Trial table moves stay within those limits (owner ruling
# 2026-11-24, audit part 2 C1; derived in pd_paper_drive_knob_setting_spec).
# Knob bore uses label N so K refers unambiguously to DETAIL K.
KNOB_BORE_LETTER = "N"
KNOB_SETTING_SWEEP_IN = knob_setting.TRUE_SWEEP_IN
KNOB_SETTING_SWEEP_TEXT = f"UNDER {f'{KNOB_SETTING_SWEEP_IN:g}'.lstrip('0')}"
# Trial table moves in DRO counts on DETAIL K's axes (setting-table row).
# Away move is omitted when the mid-band aim leaves too little room after
# TRUE's radial error (tight pairs go straight to inspection).
def _knob_move_text(move: tuple[float, float]) -> str:
    return f"{steps.inch_text(move[0], 4)} ALONG AND {steps.inch_text(move[1], 4)} ACROSS"


KNOB_TRIAL_MOVE_TEXT = _knob_move_text(knob_setting.TRIAL_MOVE_TOWARD_MM)
KNOB_TRIAL_AWAY_MOVE_TEXT = (
    None
    if knob_setting.TRIAL_MOVE_AWAY_MM is None
    else _knob_move_text(knob_setting.TRIAL_MOVE_AWAY_MM)
)
if KNOB_TRIAL_AWAY_MOVE_TEXT not in (None, KNOB_TRIAL_MOVE_TEXT):
    raise AssertionError("the located step words one move both ways or the toward move alone")
# The second column's steps end above this on DETAIL K's sheet.
KNOB_SETTING_FIELD_TOP = 0.144
# The plate-screw tap inside the crop, in the machine frame (mm): the arm's
# tap station nearer S, on the plate's centreline.
KNOB_SETTING_TAP_STATION = max(arm_geometry.PLATE_TAP_STATIONS)
KNOB_SETTING_TAP_XY = (
    knob_setting.P_XY[0]
    + arm_geometry.ARM_U[0] * KNOB_SETTING_TAP_STATION
    + arm_geometry.ARM_N[0] * arm_geometry.PLATE_CENTRELINE_OFFSET,
    knob_setting.P_XY[1]
    + arm_geometry.ARM_U[1] * KNOB_SETTING_TAP_STATION
    + arm_geometry.ARM_N[1] * arm_geometry.PLATE_CENTRELINE_OFFSET,
)
KNOB_SETTING_LEGEND = {
    "S": f"{_config.parts('pd-transgear-arm')['number']} PIN BORE",
    KNOB_BORE_LETTER: f"{_config.parts('pd-transgear-knob-bush')['number']} KNOB BORE",
    "T": f"{_config.parts('pd-vn-transgear-arm-plate-screw')['number']} TAP",
}
# DRO frame along the arm's pivot-to-S axis (pd_transgear_arm_geometry.ARM_U);
# ACROSS is perpendicular to it in the plate face.
KNOB_SETTING_PIVOT_LINES = (
    "ALONG: S TO PIVOT BORE",
    "ACROSS: SQUARE TO IT",
)
# Rule 4: the S-N band is the knob pinion's centre distance on the disc, so
# the key names that mesh (two lines, to stay left of the circle).
KNOB_SETTING_MESH_LINES = (
    f"S-{KNOB_BORE_LETTER} SETS {_config.parts('pd-transgear-knob-shaft')['number']} TO",
    f"{_config.parts('pd-rack-pinion')['number']} DISC MESH",
)
# Detail label, scale, step, mesh key, and legend. Omitting the comma after the
# label keeps two-digit step numbers within the 22-char key width.
KNOB_SETTING_CAPTION = "\n".join(
    (
        f"{KNOB_SETTING_VIEW_NAME} 1:1 (STEP {steps.step_number('arm-plate-located')})",
        *KNOB_SETTING_MESH_LINES,
        *(f"{letter}: {name}" for letter, name in KNOB_SETTING_LEGEND.items()),
        *KNOB_SETTING_PIVOT_LINES,
    )
)
# Top-left of DETAIL K's caption, below the second step column's field top.
KNOB_SETTING_CAPTION_XY = (0.213, 0.139)
# Letter offsets from circle centres (sheet m): S inward away from Q, T
# diagonally off both chain legs, N radially past the bush hub outside the crop.
KNOB_SETTING_LETTER_GAPS = {"S": 0.005, "T": 0.005, KNOB_BORE_LETTER: 0.0095}
# Half a default-height capital letter (sheet m): note positions are the
# text's upper-left corner.
KNOB_SETTING_LETTER_HALF = (0.0013, 0.0018)
for _point in (knob_setting.S_XY, knob_setting.K_XY, KNOB_SETTING_TAP_XY):
    if math.dist(
        _point,
        (
            (knob_setting.S_XY[0] + knob_setting.K_XY[0]) / 2.0,
            (knob_setting.S_XY[1] + knob_setting.K_XY[1]) / 2.0,
        ),
    ) / 1000.0 >= KNOB_SETTING_RADIUS:
        raise AssertionError("the knob setting circle must frame S, T and K")

# Sheet 6 DETAIL E: shimmed ring gap between MHA-PD-VN-61 and MHA-PD-25
# (ClusterFloatSetting in pd_paper_drive_cluster_float_spec), *Right at 5:1,
# cropped on the gap below the left step column.
CLUSTER_FLOAT_VIEW_NAME = steps.CLUSTER_FLOAT_VIEW_NAME
CLUSTER_FLOAT_SHEET = "ASSEMBLY AND FIT-UP (CONT.)"
CLUSTER_FLOAT_ORIENTATION = "*Right"
CLUSTER_FLOAT_SCALE = (5.0, 1.0)
CLUSTER_FLOAT_CENTER = (0.110, 0.135)
CLUSTER_FLOAT_RADIUS = 0.030
# The crop's model centre (mm): on the gap, a little above the pin's axis.
CLUSTER_FLOAT_MODEL_CENTRE = (
    cluster_float.AXIS_XY[0],
    cluster_float.LINE_Y,
    cluster_fit.RING_REAR_Z + cluster_float.NOMINAL_MM / 2.0,
)
CLUSTER_FLOAT_INSTANCES = frozenset(
    {
        "pd-transgear-pin-1",
        "pd-vn-transgear-retaining-ring-1",
        "pd-transgear-front-bushing-1",
        "pd-transgear-feed-pinion-1",
    }
)
CLUSTER_FLOAT_ARROWS_OUTSIDE = 1  # swDimensionArrowsSide_e.swDimArrowsOutside
CLUSTER_FLOAT_CAPTION = "\n".join(
    (
        f"{CLUSTER_FLOAT_VIEW_NAME} 5:1 (STEP {steps.step_number('disc-cluster-shimmed')})",
        f"RING TO FRONT BUSHING, {_config.parts('pd-transgear-feed-pinion')['number']} "
        "SLEEVE REARWARD",
    )
)
CLUSTER_FLOAT_CAPTION_XY = (
    CLUSTER_FLOAT_CENTER[0] - CLUSTER_FLOAT_RADIUS,
    CLUSTER_FLOAT_CENTER[1] - CLUSTER_FLOAT_RADIUS - 0.004,
)
_CLUSTER_FLOAT_TEXT_REACH_MM = math.dist(
    (cluster_float.TEXT_POINT[1], cluster_float.TEXT_POINT[2]),
    (CLUSTER_FLOAT_MODEL_CENTRE[1], CLUSTER_FLOAT_MODEL_CENTRE[2]),
)
_CLUSTER_FLOAT_M_PER_MM = CLUSTER_FLOAT_SCALE[0] / CLUSTER_FLOAT_SCALE[1] / 1000.0
if _CLUSTER_FLOAT_TEXT_REACH_MM * _CLUSTER_FLOAT_M_PER_MM >= CLUSTER_FLOAT_RADIUS:
    raise AssertionError("DETAIL E's circle must frame the ring gap's text")
# The step column over DETAIL E ends this far above its circle.
CLUSTER_FLOAT_FIELD_TOP = CLUSTER_FLOAT_CENTER[1] + CLUSTER_FLOAT_RADIUS + 0.004

# Sheet 1's marks for the lettered views. DETAIL K and DETAIL E enlarge parts
# of the front and right views, so each takes a boundary circle there: the
# crop's own model circle at sheet 1's scale, never under 3 mm across the
# sheet so its letter has something to name. VIEW B, a *Top locator, takes a
# viewing arrow pointing down onto the pivot.
_ASSEMBLED_M_PER_MM = ASSEMBLED_SCALE[0] / ASSEMBLED_SCALE[1] / 1000.0
PARENT_BOUNDARY_MIN_RADIUS = 0.003
KNOB_SETTING_MODEL_CENTRE = (
    (knob_setting.S_XY[0] + knob_setting.K_XY[0]) / 2.0,
    (knob_setting.S_XY[1] + knob_setting.K_XY[1]) / 2.0,
    0.0,
)
KNOB_SETTING_PARENT_RADIUS = max(
    PARENT_BOUNDARY_MIN_RADIUS,
    KNOB_SETTING_RADIUS * KNOB_SETTING_SCALE[1] / KNOB_SETTING_SCALE[0] * 1000.0
    * _ASSEMBLED_M_PER_MM,
)
CLUSTER_FLOAT_PARENT_RADIUS = max(
    PARENT_BOUNDARY_MIN_RADIUS,
    CLUSTER_FLOAT_RADIUS / _CLUSTER_FLOAT_M_PER_MM * _ASSEMBLED_M_PER_MM,
)
# Boundary letter offsets into clear sheet space: DETAIL K under the MHA-PD-07
# bar right of the top chain run; DETAIL E left of the right view past the
# thumbnut.
KNOB_SETTING_LETTER_OFFSET = (0.019, 0.0058)
CLUSTER_FLOAT_LETTER_OFFSET = (-0.012, 0.004)
VIEWING_ARROW_LENGTH = 0.010
VIEWING_ARROW_STANDOFF = 0.002


def detail_letter_pointer(
    centre: tuple[float, float], radius: float, offset: tuple[float, float]
) -> tuple[tuple[float, float], tuple[float, float]]:
    """A boundary letter's (note point, leader tip): the note at ``offset``
    from the circle's centre, the tip on the rim toward it."""
    length = math.hypot(*offset)
    if length <= radius:
        raise AssertionError("a boundary letter must stand outside its circle")
    tip = (
        centre[0] + offset[0] * radius / length,
        centre[1] + offset[1] * radius / length,
    )
    return (centre[0] + offset[0], centre[1] + offset[1]), tip


def viewing_arrow_xy(
    target: tuple[float, float],
) -> tuple[tuple[float, float], tuple[float, float]]:
    """A downward viewing arrow onto ``target``: (tip, letter note point)."""
    tip = (target[0], target[1] + VIEWING_ARROW_STANDOFF)
    return tip, (target[0] - 0.001, tip[1] + VIEWING_ARROW_LENGTH)


def knob_setting_letters(
    s: tuple[float, float],
    q: tuple[float, float],
    k: tuple[float, float],
    t: tuple[float, float],
) -> dict[str, tuple[tuple[float, float], tuple[float, float]]]:
    """Each circle's letter: (note upper-left corner, leader tip on the
    circle's centre), from the projected S, Q, K and tap T (sheet metres)."""
    def unit(vector):
        length = math.hypot(*vector)
        return (vector[0] / length, vector[1] / length)

    along = unit((s[0] - q[0], s[1] - q[1]))
    across = unit((k[0] - q[0], k[1] - q[1]))
    centre = ((s[0] + k[0]) / 2.0, (s[1] + k[1]) / 2.0)
    inward = unit((centre[0] - s[0], centre[1] - s[1]))
    away = unit((centre[0] - q[0], centre[1] - q[1]))
    directions = {
        "S": unit((inward[0] + away[0], inward[1] + away[1])),
        "T": unit((along[0] + across[0], along[1] + across[1])),
        KNOB_BORE_LETTER: unit((k[0] - centre[0], k[1] - centre[1])),
    }
    tips = {"S": s, "T": t, KNOB_BORE_LETTER: k}
    letters = {}
    for letter, tip in tips.items():
        gap = KNOB_SETTING_LETTER_GAPS[letter]
        dx, dy = directions[letter]
        letters[letter] = (
            (
                tip[0] + gap * dx - KNOB_SETTING_LETTER_HALF[0],
                tip[1] + gap * dy + KNOB_SETTING_LETTER_HALF[1],
            ),
            tip,
        )
    return letters


def knob_setting_keep(
    s: tuple[float, float],
    q: tuple[float, float],
    k: tuple[float, float],
    n: tuple[float, float],
) -> dict[str, tuple[float, float]]:
    """Each setting's text, from the chain's projected S, Q, K and the
    nominal centre N (sheet metres): each coordinate off its leg's midpoint,
    square to the leg, away from the chain's third point; S to N past S
    along its line, off it away from Q."""
    def normal_away(a, b, away):
        mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        length = math.dist(a, b)
        normal = (-(b[1] - a[1]) / length, (b[0] - a[0]) / length)
        if normal[0] * (mid[0] - away[0]) + normal[1] * (mid[1] - away[1]) < 0.0:
            normal = (-normal[0], -normal[1])
        return mid, normal

    def off(a, b, away):
        mid, normal = normal_away(a, b, away)
        return (
            mid[0] + KNOB_SETTING_TEXT_OFFSET * normal[0],
            mid[1] + KNOB_SETTING_TEXT_OFFSET * normal[1],
        )

    mid, normal = normal_away(s, n, q)
    length = math.dist(s, n)
    past = ((s[0] - n[0]) / length, (s[1] - n[1]) / length)
    return {
        knob_setting.ALONG_DIMENSION: off(s, q, k),
        knob_setting.ACROSS_DIMENSION: off(q, k, s),
        knob_setting.CENTRE_DIMENSION: (
            mid[0] + KNOB_SETTING_CENTRE_TEXT_PAST * past[0]
            + KNOB_SETTING_CENTRE_TEXT_OFFSET * normal[0],
            mid[1] + KNOB_SETTING_CENTRE_TEXT_PAST * past[1]
            + KNOB_SETTING_CENTRE_TEXT_OFFSET * normal[1],
        ),
    }


SHEET_SCALES = {
    "ASSEMBLED VIEWS": ASSEMBLED_SCALE,
    "TRANSGEAR VIEWS": TRANSGEAR_VIEW_SCALE,
    "TRANSGEAR EXPLODED": TRANSGEAR_EXPLODED_SCALE,
    "PLATEN AND SUPPORT": EXPLODED_SCALE,
    "ASSEMBLY AND FIT-UP": FITUP_SCALE,
    "ASSEMBLY AND FIT-UP (CONT.)": FITUP_SCALE,
    "ASSEMBLY AND FIT-UP (CONT. 2)": FITUP_SCALE,
    "ASSEMBLY AND FIT-UP (CONT. 3)": FITUP_SCALE,
    "ASSEMBLY AND FIT-UP (CONT. 4)": FITUP_SCALE,
    "ASSEMBLY AND FIT-UP (CONT. 5)": FITUP_SCALE,
    "ASSEMBLY AND FIT-UP (CONT. 6)": FITUP_SCALE,
    "CHAIN FIT-UP": FITUP_SCALE,
    "SETTING DETAILS": (5.0, 1.0),
    "SETTING TABLE": FITUP_SCALE,
    "BILL OF MATERIALS": BOM_REFERENCE_SCALE,
}
if tuple(SHEET_SCALES) != SHEET_NAMES:
    raise AssertionError("every paper-drive sheet takes a scale, in sheet order")

# --- BOM identities ------------------------------------------------------------
# Literal stems, so the config-dependency analysis reads exactly these rows.
BOM_PART_NUMBERS = {
    "pd-support-bar": _config.parts("pd-support-bar")["number"],
    "sh-column-clamp-front": _config.parts("sh-column-clamp-front")["number"],
    "sh-column-clamp-back": _config.parts("sh-column-clamp-back")["number"],
    "sh-vn-clamp-screw": _config.parts("sh-vn-clamp-screw")["number"],
    "pd-platen": _config.parts("pd-platen")["number"],
    "pd-feed-rack": _config.parts("pd-feed-rack")["number"],
    "pd-platen-bottom-guide": _config.parts("pd-platen-bottom-guide")["number"],
    "pd-platen-guide": _config.parts("pd-platen-guide")["number"],
    "pd-vn-feed-rack-screw": _config.parts("pd-vn-feed-rack-screw")["number"],
    "pd-guide-lock": _config.parts("pd-guide-lock")["number"],
    "pd-platen-clip": _config.parts("pd-platen-clip")["number"],
    "pd-platen-paper": _config.parts("pd-platen-paper")["number"],
    "sh-vn-brass-fillister-screw": _config.parts("sh-vn-brass-fillister-screw")["number"],
    "pd-vn-platen-clip-screw": _config.parts("pd-vn-platen-clip-screw")["number"],
    "pd-vn-guide-lock-screw": _config.parts("pd-vn-guide-lock-screw")["number"],
    "sh-vn-chain-link--InnerLink": _config.parts("sh-vn-chain-link")["number"],
    "sh-vn-chain-link--OuterLink": _config.parts("sh-vn-chain-link")["number"],
    "pd-vn-chain-connecting-link": _config.parts("pd-vn-chain-connecting-link")["number"],
    "pd-transgear-removable": _config.parts("pd-transgear-removable")["number"],
    "pd-transgear-arm": _config.parts("pd-transgear-arm")["number"],
    "pd-transgear-arm-plate": _config.parts("pd-transgear-arm-plate")["number"],
    "pd-vn-transgear-arm-plate-screw": _config.parts("pd-vn-transgear-arm-plate-screw")["number"],
    "pd-vn-transgear-arm-plate-locating-pin": _config.parts(
        "pd-vn-transgear-arm-plate-locating-pin"
    )["number"],
    "pd-transgear-pivot-spacer": _config.parts("pd-transgear-pivot-spacer")["number"],
    "pd-vn-transgear-pivot-screw": _config.parts("pd-vn-transgear-pivot-screw")["number"],
    "pd-vn-transgear-pivot-spring": _config.parts("pd-vn-transgear-pivot-spring")["number"],
    "pd-vn-transgear-latch-pin": _config.parts("pd-vn-transgear-latch-pin")["number"],
    "sh-vn-fillister-screw-90280a108": _config.parts("sh-vn-fillister-screw-90280a108")["number"],
    "pd-latch-hook": _config.parts("pd-latch-hook")["number"],
    "pd-transgear-pin": _config.parts("pd-transgear-pin")["number"],
    "pd-transgear-rear-bushing": _config.parts("pd-transgear-rear-bushing")["number"],
    "pd-transgear-feed-pinion": _config.parts("pd-transgear-feed-pinion")["number"],
    "pd-transgear-disc-hub": _config.parts("pd-transgear-disc-hub")["number"],
    "pd-vn-transgear-hub-key-pin": _config.parts("pd-vn-transgear-hub-key-pin")["number"],
    "pd-transgear-front-bushing": _config.parts("pd-transgear-front-bushing")["number"],
    "pd-vn-transgear-retaining-ring": _config.parts("pd-vn-transgear-retaining-ring")["number"],
    "pd-vn-transgear-cluster-shim": _config.parts("pd-vn-transgear-cluster-shim")["number"],
    "pd-rack-pinion": _config.parts("pd-rack-pinion")["number"],
    "sh-vn-fillister-screw-91794a055": _config.parts(
        "sh-vn-fillister-screw-91794a055"
    )["number"],
    "pd-transgear-knob-shaft": _config.parts("pd-transgear-knob-shaft")["number"],
    "pd-transgear-drive-collar": _config.parts("pd-transgear-drive-collar")["number"],
    "pd-vn-transgear-knob-drive-pin": _config.parts("pd-vn-transgear-knob-drive-pin")["number"],
    "pd-vn-transgear-collar-flat-pin": _config.parts("pd-vn-transgear-collar-flat-pin")[
        "number"
    ],
    "pd-transgear-thumbnut": _config.parts("pd-transgear-thumbnut")["number"],
    "pd-transgear-knob-thrust-ring": _config.parts("pd-transgear-knob-thrust-ring")["number"],
    "pd-transgear-knob-bush": _config.parts("pd-transgear-knob-bush")["number"],
    "pd-transgear-knob-cup": _config.parts("pd-transgear-knob-cup")["number"],
    "pd-vn-transgear-knob-cup-screw": _config.parts("pd-vn-transgear-knob-cup-screw")["number"],
}
# Logical rows retain member identity even though both print one purchase Number.
BOM_COMPONENT_IDENTITIES: dict[str, tuple[str, str | None]] = {
    key: (key, None) for key in BOM_PART_NUMBERS
}
BOM_COMPONENT_IDENTITIES.update(
    {
        "sh-vn-chain-link--InnerLink": ("sh-vn-chain-link", INNER_LINK_CONFIGURATION),
        "sh-vn-chain-link--OuterLink": ("sh-vn-chain-link", OUTER_LINK_CONFIGURATION),
        "sh-vn-brass-fillister-screw": ("sh-vn-brass-fillister-screw", "Default"),
        "sh-vn-clamp-screw": ("sh-vn-clamp-screw", "Default"),
        "sh-vn-fillister-screw-90280a108": ("sh-vn-fillister-screw-90280a108", "Default"),
        explode.RACK_SCREW: (rack_screw.STEM, rack_screw.CONFIGURATION),
        explode.DISC_SCREW: (disc_screw.STEM, disc_screw.CONFIGURATION),
    }
)
if set(BOM_COMPONENT_IDENTITIES) != set(BOM_PART_NUMBERS):
    raise AssertionError("each shared fillister member is its own BOM row")
# A purchased part's registry SKU, printed in its description.
_SKU = {
    "sh-vn-clamp-screw": _config.parts("sh-vn-clamp-screw")["supplier_skus"][0],
    "sh-vn-brass-fillister-screw": _config.parts("sh-vn-brass-fillister-screw")["supplier_skus"][0],
    "pd-vn-platen-clip-screw": _config.parts("pd-vn-platen-clip-screw")["supplier_skus"][0],
    "pd-vn-guide-lock-screw": _config.parts("pd-vn-guide-lock-screw")["supplier_skus"][0],
    "pd-vn-chain-connecting-link": _config.parts("pd-vn-chain-connecting-link")[
        "supplier_skus"
    ][0],
    "pd-vn-transgear-arm-plate-screw": _config.parts("pd-vn-transgear-arm-plate-screw")[
        "supplier_skus"
    ][0],
    "pd-vn-transgear-arm-plate-locating-pin": _config.parts(
        "pd-vn-transgear-arm-plate-locating-pin"
    )["supplier_skus"][0],
    "pd-vn-transgear-pivot-screw": _config.parts("pd-vn-transgear-pivot-screw")["supplier_skus"][0],
    "pd-vn-transgear-pivot-spring": _config.parts("pd-vn-transgear-pivot-spring")["supplier_skus"][
        0
    ],
    "pd-vn-transgear-latch-pin": _config.parts("pd-vn-transgear-latch-pin")["supplier_skus"][0],
    "sh-vn-fillister-screw-90280a108": _config.parts("sh-vn-fillister-screw-90280a108")[
        "supplier_skus"
    ][0],
    "pd-vn-transgear-hub-key-pin": _config.parts("pd-vn-transgear-hub-key-pin")[
        "supplier_skus"
    ][0],
    "pd-vn-transgear-retaining-ring": _config.parts("pd-vn-transgear-retaining-ring")[
        "supplier_skus"
    ][0],
    "pd-vn-transgear-cluster-shim": _config.parts("pd-vn-transgear-cluster-shim")[
        "supplier_skus"
    ][0],
    "pd-vn-transgear-knob-drive-pin": _config.parts("pd-vn-transgear-knob-drive-pin")[
        "supplier_skus"
    ][0],
    "pd-vn-transgear-collar-flat-pin": _config.parts("pd-vn-transgear-collar-flat-pin")[
        "supplier_skus"
    ][0],
    "pd-vn-feed-rack-screw": _config.parts("pd-vn-feed-rack-screw")[
        "supplier_skus"
    ][0],
    "sh-vn-fillister-screw-91794a055": _config.parts(
        "sh-vn-fillister-screw-91794a055"
    )["supplier_skus"][0],
    "pd-vn-transgear-knob-cup-screw": _config.parts("pd-vn-transgear-knob-cup-screw")[
        "supplier_skus"
    ][0],
}
# Assembly-specific wording stays here. Shared chain and fillister
# descriptions follow the native member spec, whose model-owned BOM text can
# override a written cell.
BOM_DESCRIPTIONS = {
    "pd-support-bar": "PAPER-DRIVE SUPPORT BAR",
    "sh-column-clamp-front": "COLUMN CLAMP, FRONT",
    "sh-column-clamp-back": "COLUMN CLAMP, BACK",
    "sh-vn-clamp-screw": f"FILLISTER SCREW, MCMASTER {_SKU['sh-vn-clamp-screw']}",
    "pd-platen": "PLATEN",
    "pd-feed-rack": f"FEED RACK, {feed_rack.DP:g}DP PA{feed_rack.PA_DEG:g}",
    "pd-platen-bottom-guide": "PLATEN BOTTOM GUIDE",
    "pd-platen-guide": "PLATEN TOP GUIDE",
    explode.RACK_SCREW: rack_screw.BOM_DESCRIPTION,
    "pd-guide-lock": "PLATEN GUIDE LOCK",
    "pd-platen-clip": "PLATEN PAPER CLIP",
    "pd-platen-paper": "PLATEN PAPER",
    "sh-vn-brass-fillister-screw": f"BRASS FILLISTER SCREW, MCMASTER {_SKU['sh-vn-brass-fillister-screw']}",
    "pd-vn-platen-clip-screw": (
        f"BRASS PAN HEAD SCREW, MCMASTER {_SKU['pd-vn-platen-clip-screw']}"
    ),
    "pd-vn-guide-lock-screw": f"PAN HEAD SCREW, MCMASTER {_SKU['pd-vn-guide-lock-screw']}",
    "sh-vn-chain-link--InnerLink": INNER_LINK_BOM_DESCRIPTION,
    "sh-vn-chain-link--OuterLink": OUTER_LINK_BOM_DESCRIPTION,
    "pd-vn-chain-connecting-link": (
        f"ANSI #25 CONN. LINK, MCMASTER {_SKU['pd-vn-chain-connecting-link']}"
    ),
    # Grouped: its configurations' BOM description wins over a written cell,
    # so the row prints the registry description the builder stamps.
    "pd-transgear-removable": str(_config.parts("pd-transgear-removable")["description"]),
    "pd-transgear-arm": "TRANSGEAR ARM",
    "pd-transgear-arm-plate": "TRANSGEAR ARM PLATE",
    "pd-vn-transgear-arm-plate-screw": (
        f"{plate_screw.THREAD} OVAL HEAD SCREW, MCMASTER "
        f"{_SKU['pd-vn-transgear-arm-plate-screw']}"
    ),
    "pd-vn-transgear-arm-plate-locating-pin": (
        f"PLATE LOCATING DOWEL, MCMASTER {_SKU['pd-vn-transgear-arm-plate-locating-pin']}"
    ),
    "pd-transgear-pivot-spacer": "TRANSGEAR PIVOT SPACER",
    "pd-vn-transgear-pivot-screw": (
        f"{pivot_screw.THREAD} SHOULDER SCREW, MCMASTER {_SKU['pd-vn-transgear-pivot-screw']}"
    ),
    "pd-vn-transgear-pivot-spring": (
        f"CURVED DISC SPRING, MCMASTER {_SKU['pd-vn-transgear-pivot-spring']}"
    ),
    "pd-vn-transgear-latch-pin": f"DOWEL PIN, MCMASTER {_SKU['pd-vn-transgear-latch-pin']}",
    "sh-vn-fillister-screw-90280a108": (
        f"FILLISTER SCREW, MCMASTER {_SKU['sh-vn-fillister-screw-90280a108']}"
    ),
    "pd-latch-hook": "LATCH HOOK",
    "pd-transgear-pin": "TRANSGEAR PIN",
    "pd-transgear-rear-bushing": "TRANSGEAR REAR BUSHING",
    "pd-transgear-feed-pinion": (
        f"FEED SLEEVE, STOCK {feed_pinion.TEETH}T "
        f"{feed_pinion.DIAMETRAL_PITCH:g}DP PA{feed_pinion.PRESSURE_ANGLE_DEG:g}"
    ),
    "pd-transgear-disc-hub": "TRANSGEAR DISC HUB",
    "pd-vn-transgear-hub-key-pin": (
        f"HUB KEY PIN, MCMASTER {_SKU['pd-vn-transgear-hub-key-pin']}"
    ),
    "pd-transgear-front-bushing": "TRANSGEAR FRONT BUSHING",
    "pd-vn-transgear-retaining-ring": (
        f"RETAINING RING, MCMASTER {_SKU['pd-vn-transgear-retaining-ring']}"
    ),
    # QTY covers the full kit (#2124): nominal stack shims plus spares stored in
    # the spare T18 bore so fit-up has 0 to SHIM_COUNT_MAX available for DETAIL E.
    "pd-vn-transgear-cluster-shim": (
        f"SHIM, MCMASTER {_SKU['pd-vn-transgear-cluster-shim']}"
    ),
    "pd-rack-pinion": (
        f"REDUCER DISC, STOCK {disc.TEETH}T {disc.DIAMETRAL_PITCH:g}DP "
        f"PA{disc.PRESSURE_ANGLE_DEG:g}"
    ),
    explode.DISC_SCREW: disc_screw.BOM_DESCRIPTION,
    "pd-transgear-knob-shaft": (
        f"KNOB SHAFT, STOCK {knob_shaft.TEETH}T "
        f"{knob_shaft.DIAMETRAL_PITCH:g}DP PA{knob_shaft.PRESSURE_ANGLE_DEG:g}"
    ),
    "pd-transgear-drive-collar": "KNOB DRIVE COLLAR",
    "pd-vn-transgear-knob-drive-pin": (
        f"WHEEL DRIVE DOWEL, MCMASTER {_SKU['pd-vn-transgear-knob-drive-pin']}"
    ),
    "pd-vn-transgear-collar-flat-pin": (
        f"COLLAR FLAT PIN, MCMASTER {_SKU['pd-vn-transgear-collar-flat-pin']}"
    ),
    "pd-transgear-thumbnut": "TRANSGEAR THUMBNUT",
    "pd-transgear-knob-thrust-ring": "KNOB THRUST RING",
    "pd-transgear-knob-bush": "KNOB BUSH",
    "pd-transgear-knob-cup": "KNOB CUP",
    "pd-vn-transgear-knob-cup-screw": (
        f"{cup_screw.THREAD} FILLISTER SCREW, MCMASTER {_SKU['pd-vn-transgear-knob-cup-screw']}"
    ),
}
if set(BOM_DESCRIPTIONS) != set(BOM_PART_NUMBERS):
    raise AssertionError("paper-drive BOM description coverage is incomplete")
# The registry's grouped-row description is the builder's to stamp and may
# wrap; every written description keeps to one line.
GROUPED_DESCRIPTION_STEMS = frozenset({"pd-transgear-removable"})
_LONG = sorted(
    stem
    for stem, text in BOM_DESCRIPTIONS.items()
    if len(text) > BOM_DESCRIPTION_MAX_CHARS and stem not in GROUPED_DESCRIPTION_STEMS
)
if _LONG:
    raise AssertionError(f"paper-drive BOM descriptions wrap: {_LONG}")

# The transgear instances the contract inserts (instance ``<stem>-<n>``), each
# count read from the geometry that holds its holes: sheet 2 shows and
# balloons exactly these. The mounted knob sprocket is instance 1;
# the crank wheel and spare T18 stay on sheet 1.
TRANSGEAR_QUANTITIES = {
    "pd-transgear-arm": 1,
    "pd-transgear-arm-plate": 1,
    "pd-vn-transgear-arm-plate-screw": len(arm_geometry.PLATE_TAP_STATIONS),
    "pd-vn-transgear-arm-plate-locating-pin": plate_locating_pin.ASSEMBLY_QUANTITY,
    "pd-transgear-pivot-spacer": 1,
    "pd-vn-transgear-pivot-screw": 1,
    "pd-vn-transgear-pivot-spring": spring.COUNT,
    "pd-vn-transgear-latch-pin": 1,
    "sh-vn-fillister-screw-90280a108": len(hook_geometry.SCREW_X),
    "pd-latch-hook": 1,
    "pd-transgear-pin": 1,
    "pd-transgear-rear-bushing": 1,
    "pd-transgear-feed-pinion": 1,
    "pd-transgear-disc-hub": 1,
    "pd-vn-transgear-hub-key-pin": 1,
    "pd-transgear-front-bushing": 1,
    "pd-vn-transgear-retaining-ring": 1,
    # The kit: the stack's nominal count plus the spares (DETAIL E sets the
    # fitted count).
    "pd-vn-transgear-cluster-shim": cluster_fit.SHIM_COUNT_MAX,
    "pd-rack-pinion": 1,
    explode.DISC_SCREW: hub_geometry.SCREW_COUNT,
    "pd-transgear-knob-shaft": 1,
    "pd-transgear-drive-collar": 1,
    "pd-vn-transgear-knob-drive-pin": len(seat_geometry.PIN_HOLE_ANGLES_DEG),
    "pd-vn-transgear-collar-flat-pin": 1,
    "pd-transgear-removable": 3,  # two mounted wheels plus the loose T18 spare
    "pd-transgear-thumbnut": 1,
    "pd-transgear-knob-thrust-ring": 1,
    "pd-transgear-knob-bush": 1,
    "pd-transgear-knob-cup": 1,
    "pd-vn-transgear-knob-cup-screw": 1,
}
# The platen group's shared-member row: one rack screw in each feed-rack tap.
PLATEN_QUANTITIES = {explode.RACK_SCREW: len(feed_rack.TAP_X)}


# Each BOM row's instances start at 1 (the rack screws are MHA-PD-VN-72 and
# the disc screws MHA-SH-VN-59, separate files since #3738).
_FIRST_INSTANCE: dict[str, int] = {}


def row_instance_names(key: str, count: int) -> tuple[str, ...]:
    """The native names of BOM row ``key``'s first ``count`` instances."""
    first = _FIRST_INSTANCE.get(key, 1)
    stem = BOM_COMPONENT_IDENTITIES[key][0]
    return tuple(f"{stem}-{index}" for index in range(first, first + count))


# One assembled inner or outer link spans one pitch. The chain is cut with an
# inner link at each end, and the connecting link closes the loop as its last
# outer link.
CHAIN_QUANTITIES = {
    "sh-vn-chain-link--InnerLink": chain.LINK_COUNT // 2,
    "sh-vn-chain-link--OuterLink": chain.LINK_COUNT // 2 - 1,
    "pd-vn-chain-connecting-link": 1,
}
# MHA-SH-VN-50 covers two BOM rows (inner and outer chain links), so sheet text
# includes the BOM item number (#3106); _validate_bom verifies these items.
SHARED_NUMBER_ITEMS = {
    "sh-vn-chain-link--InnerLink": 46,
    "sh-vn-chain-link--OuterLink": 47,
}
if {
    stem
    for stem, number in BOM_PART_NUMBERS.items()
    if list(BOM_PART_NUMBERS.values()).count(number) > 1
} != set(SHARED_NUMBER_ITEMS):
    raise AssertionError("every Number on two BOM rows carries its item in the wording")


# Spare 18-tooth sprocket takes its own chain loop and connecting link (owner
# ruling 2026-11-20 (Pedro), #2429, option A): 62 pitches on the knob (12T
# crank) or 68 on the crank (24T knob); order length covers the longer.
SPARE_TEETH = next(
    teeth
    for name, teeth in sprocket.CONFIGS
    if name not in (sprocket.CRANK_CONFIG, sprocket.KNOB_CONFIG)
)
SPARE_LOOP_PITCHES = {"knob": 62, "crank": 68}
# Clarifies that the two MHA-SH-VN-50 link rows come from one supplier chain
# and gives the total cut/order length; appended to the BOM reference caption.
_CHAIN_CUT_PITCHES = (
    CHAIN_QUANTITIES["sh-vn-chain-link--InnerLink"]
    + CHAIN_QUANTITIES["sh-vn-chain-link--OuterLink"]
)
_SPARE_CUT_PITCHES = {
    where: pitches - 1 for where, pitches in SPARE_LOOP_PITCHES.items()
}
CHAIN_ORDER_FEET = math.ceil(
    (_CHAIN_CUT_PITCHES + max(_SPARE_CUT_PITCHES.values())) * chain.LINK_PITCH / 304.8
)
BOM_CHAIN_ORDER_NOTE = (
    f"{BOM_PART_NUMBERS['sh-vn-chain-link--InnerLink']}, ITEMS "
    f"{SHARED_NUMBER_ITEMS['sh-vn-chain-link--InnerLink']} AND "
    f"{SHARED_NUMBER_ITEMS['sh-vn-chain-link--OuterLink']}, IS\n"
    f"ONE CHAIN, MCMASTER {_config.parts('sh-vn-chain-link')['supplier_skus'][0]}:\n"
    f"ORDER {CHAIN_ORDER_FEET} FT. CUT {_CHAIN_CUT_PITCHES} PITCHES,\n"
    f"{CHAIN_QUANTITIES['sh-vn-chain-link--InnerLink']} INNER AND "
    f"{CHAIN_QUANTITIES['sh-vn-chain-link--OuterLink']} OUTER LINKS;\n"
    f"{BOM_PART_NUMBERS['pd-vn-chain-connecting-link']} CLOSES THE LOOP.\n"
    f"THE SPARE {SPARE_TEETH}-TOOTH SPROCKET'S LOOP:\n"
    f"CUT {_SPARE_CUT_PITCHES['knob']} PITCHES (IT ON THE KNOB) OR\n"
    f"{_SPARE_CUT_PITCHES['crank']} (ON THE CRANK) FROM THE REST."
)
if not set(TRANSGEAR_QUANTITIES) <= set(BOM_PART_NUMBERS):
    raise AssertionError("every transgear family is a BOM row")
# The transgear views draw the mounted knob wheel and the stacked shims; the
# crank wheel, the spare T18 and the spare shims in its bore are sheet 1's.
TRANSGEAR_INSTANCE_ROWS = {
    name: key
    for key, count in TRANSGEAR_QUANTITIES.items()
    for name in row_instance_names(
        key,
        {
            "pd-transgear-removable": 1,
            "pd-vn-transgear-cluster-shim": cluster_fit.SHIM_COUNT_MODEL,
        }.get(key, count),
    )
}
TRANSGEAR_INSTANCES = frozenset(TRANSGEAR_INSTANCE_ROWS)
# Families omitted from sheet 2's isometric and ballooned on sheet 3's explode:
# the feed sleeve exceeds the edge-pick budget, internal pins/screws/bush sit
# inside or behind neighbours (#2409, #2425), and the pin/front bushing/ring
# cluster within 3.5 mm on the pin nose.
ISO_HIDDEN_STEMS = frozenset(
    {
        "pd-transgear-feed-pinion",
        "pd-transgear-knob-shaft",
        "pd-transgear-drive-collar",
        "pd-vn-transgear-knob-drive-pin",
        "pd-vn-transgear-collar-flat-pin",
        "pd-vn-transgear-hub-key-pin",
        "pd-transgear-knob-bush",
        "pd-vn-transgear-knob-cup-screw",
        "pd-vn-transgear-arm-plate-screw",
        "pd-vn-transgear-arm-plate-locating-pin",
        "pd-vn-transgear-latch-pin",
        "pd-transgear-rear-bushing",
        "pd-transgear-pin",
        "pd-transgear-front-bushing",
        "pd-vn-transgear-retaining-ring",
        "pd-vn-transgear-cluster-shim",
    }
)
if not explode.TRANSGEAR_SHOWN_STEMS <= set(TRANSGEAR_QUANTITIES):
    raise AssertionError("the transgear explode shows transgear families only")
if not ISO_HIDDEN_STEMS < explode.TRANSGEAR_SHOWN_STEMS:
    raise AssertionError("the explode shows every family the isometric cannot")
# Pivot spring sits inside the arm counterbore under the screw head, hidden in
# the isometric; Section A-A cuts through and balloons it (PIVOT_BALLOON_TIPS).
ISO_SECTION_ONLY_STEMS = frozenset({"pd-vn-transgear-pivot-spring"})
if not ISO_SECTION_ONLY_STEMS <= {stem for stem, *_ in PIVOT_BALLOON_TIPS}:
    raise AssertionError("Section A-A balloons every family the isometric leaves to it")
if ISO_SECTION_ONLY_STEMS & explode.TRANSGEAR_SHOWN_STEMS:
    raise AssertionError("a family the explode shows is ballooned there, not by the section")
TRANSGEAR_EXPLODED_INSTANCES = frozenset(
    name
    for name, key in TRANSGEAR_INSTANCE_ROWS.items()
    if key in explode.TRANSGEAR_SHOWN_STEMS
)
if explode.KNOB_WHEEL_INSTANCE not in TRANSGEAR_EXPLODED_INSTANCES:
    raise AssertionError("the explode moves the mounted knob wheel it shows")
# Disc hub anchor: front flange rim (part z = -FLANGE_THICK) facing away from
# the knob stack, clear of the three screw heads on both isometrics.
HUB_BALLOON_ANGLE = math.atan2(6.598, 10.676)
HUB_BALLOON_POINT_MM = (
    round(hub.FLANGE_DIA / 2.0 * math.cos(HUB_BALLOON_ANGLE), 3),
    round(hub.FLANGE_DIA / 2.0 * math.sin(HUB_BALLOON_ANGLE), 3),
    -hub.FLANGE_THICK,
)
# Knob shaft anchor (#2095): 15T tooth tip at 192 deg on front face F (unrotated,
# tooth every 24 deg from +X), projecting lower-right in *Isometric, clear of
# the plate boss and forward neck.
KNOB_SHAFT_BALLOON_ANGLE = math.radians(8 * 360.0 / knob_shaft.TEETH)
if knob_shaft.FRONT_STACK_PHASE_DEG != 0.0:
    raise AssertionError("balloon 36's tooth needs the knob shaft unrotated")
_KNOB_TIP_R = knob_shaft.OUTSIDE_DIA / 2.0
KNOB_SHAFT_BALLOON_POINT_MM = (
    round(_KNOB_TIP_R * math.cos(KNOB_SHAFT_BALLOON_ANGLE), 4),
    round(_KNOB_TIP_R * math.sin(KNOB_SHAFT_BALLOON_ANGLE), 4),
    0.0,
)
# Feed sleeve anchor (#2551): edge corner where the 30-deg tooth tip land meets
# its flank toward 45 deg, 6 mm forward of the rear face (must sit on an edge,
# not mid-land). Faces the camera in *Isometric, clear of the MHA-PD-24 bushing.
FEED_SLEEVE_BALLOON_Z = 6.0
if not 0.0 < FEED_SLEEVE_BALLOON_Z < feed_pinion.FACE_WIDTH:
    raise AssertionError("balloon 28 lands on the feed sleeve's teeth")
if feed_pinion.TOOTH_SPACE_INSPECTION_PHASE_RAD != math.pi / feed_pinion.TEETH:
    raise AssertionError("balloon 28's corner needs the teeth centred on local +X")
_FEED_CORNER_ANGLE = (
    math.radians(30.0)
    + feed_pinion.STOCK_PROFILE.angular_pitch_rad / 2.0
    - feed_pinion.STOCK_PROFILE.tip_half_angle_rad
)
_FEED_TIP_R = feed_pinion.STOCK_PROFILE.blank_radius_mm
FEED_SLEEVE_BALLOON_POINT_MM = (
    round(_FEED_TIP_R * math.cos(_FEED_CORNER_ANGLE), 4),
    round(_FEED_TIP_R * math.sin(_FEED_CORNER_ANGLE), 4),
    FEED_SLEEVE_BALLOON_Z,
)
# Drive collar anchor (#2831): front face outer circle at local -X, projecting
# lower-right in *Isometric, clear of the flat pin (-Y), drive dowels (+-Y),
# and knob wheel.
COLLAR_BALLOON_POINT_MM = (round(-collar.OD / 2.0, 4), 0.0, 0.0)
_BALLOON_POINTS_MM = {
    "pd-transgear-disc-hub": HUB_BALLOON_POINT_MM,
    "pd-transgear-knob-shaft": KNOB_SHAFT_BALLOON_POINT_MM,
    "pd-transgear-feed-pinion": FEED_SLEEVE_BALLOON_POINT_MM,
    "pd-transgear-drive-collar": COLLAR_BALLOON_POINT_MM,
}
TRANSGEAR_BALLOON_ANCHORS = {
    stem: BalloonAnchor(instance=explode.KNOB_WHEEL_INSTANCE)
    if stem == "pd-transgear-removable"
    else BalloonAnchor(point_mm=_BALLOON_POINTS_MM.get(stem))
    for stem in TRANSGEAR_QUANTITIES
}


def exploded_group_instances(group: ExplodedGroup) -> frozenset[str]:
    """The sheet-3 instances one view shows: its families' exploded instances."""
    return frozenset(
        name
        for name in TRANSGEAR_EXPLODED_INSTANCES
        if TRANSGEAR_INSTANCE_ROWS[name] in group.stems
    )


def transgear_balloon_items(
    items: dict[str, str],
) -> tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str], ...]]:
    """(sheet 2 isometric, sheet 3 explode) balloon items, each in item order.

    The isometric balloons every transgear family it can reach, less the
    pivot parts Section A-A balloons; the explode balloons every family it
    shows, the ones the isometric cannot included.
    """
    return (
        _in_item_order(
            items, set(TRANSGEAR_QUANTITIES) - ISO_HIDDEN_STEMS - ISO_SECTION_ONLY_STEMS
        ),
        _in_item_order(items, explode.TRANSGEAR_SHOWN_STEMS),
    )


# Off-centre attachments can produce crossing leaders after _spread_balloons
# pushes crowded circles apart along the ring. Swapping crossing slots shortens
# total leader length (triangle inequality), so repeated swaps terminate.
_UNCROSS_SWAPS_MAX = 64
# Also swap leaders closer than 0.5 mm whenever swapping shortens them, avoiding
# near-touch crossings that drift across the 0.1 mm audit tolerance on rebuild.
_UNCROSS_CLEARANCE_M = 5e-4


def _segment_point_distance(
    segment: tuple[float, float, float, float], x: float, y: float
) -> float:
    x0, y0, x1, y1 = segment
    dx, dy = x1 - x0, y1 - y0
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0.0 else max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / length2))
    return math.hypot(x - (x0 + t * dx), y - (y0 + t * dy))


def _leader_clearance(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> float:
    """Least distance between two non-crossing leaders (0 when they cross)."""
    if find_leader_leader_crossings(
        [LeaderSegment("a", "balloon", *a), LeaderSegment("b", "balloon", *b)],
        tol=0.0, shared_terminus=0.0,
    ):
        return 0.0
    return min(
        _segment_point_distance(b, a[0], a[1]),
        _segment_point_distance(b, a[2], a[3]),
        _segment_point_distance(a, b[0], b[1]),
        _segment_point_distance(a, b[2], b[3]),
    )


def uncrossed_ring_slots(
    centres: Sequence[tuple[float, float]],
    attachments: Sequence[tuple[float, float]],
) -> list[int]:
    """Which ring slot (an index into ``centres``, the circle centres as
    placed) each balloon takes so that no two leaders, each from its circle's
    centre to its attachment, cross or pass within ``_UNCROSS_CLEARANCE_M``
    where swapping shortens them. Other leaders keep their slots, so the
    slots, and the circles' clearances, are the ring's own."""
    if len(centres) != len(attachments):
        raise ValueError("one ring slot per balloon attachment")
    slots = list(range(len(centres)))

    def leader(index: int, slot: int) -> tuple[float, float, float, float]:
        return (*centres[slot], *attachments[index])

    def length(segment: tuple[float, float, float, float]) -> float:
        return math.hypot(segment[2] - segment[0], segment[3] - segment[1])

    for _swap in range(_UNCROSS_SWAPS_MAX + 1):
        segments = [
            LeaderSegment(str(index), "balloon", *leader(index, slots[index]))
            for index in range(len(attachments))
        ]
        crossings = find_leader_leader_crossings(segments)
        if crossings:
            pair = (int(crossings[0].a.label), int(crossings[0].b.label))
        else:
            pair = next(
                (
                    (first, second)
                    for first in range(len(slots))
                    for second in range(first + 1, len(slots))
                    if _leader_clearance(
                        leader(first, slots[first]), leader(second, slots[second])
                    ) < _UNCROSS_CLEARANCE_M
                    and length(leader(first, slots[second]))
                    + length(leader(second, slots[first]))
                    < length(leader(first, slots[first]))
                    + length(leader(second, slots[second]))
                ),
                None,
            )
            if pair is None:
                return slots
        first, second = pair
        slots[first], slots[second] = slots[second], slots[first]
    raise RuntimeError(
        f"balloon ring: leaders still cross after {_UNCROSS_SWAPS_MAX} slot swaps"
    )


def _uncross_ring(
    adapter: Any, landings: Sequence[BalloonLanding], *, label: str
) -> None:
    """Move ``landings``' ringed balloons between their own ring slots until
    no two leaders cross (:func:`uncrossed_ring_slots`); attachments stay."""
    annotations, centres, offsets, attachments = [], [], [], []
    for landing in landings:
        x, y, _radius = rendered_balloon_circle(landing.note, label=label)
        annotation = _early_bound(
            _early_bound(landing.note, "INote").GetAnnotation(), "IAnnotation"
        )
        anchor = tuple(float(value) for value in (annotation.GetPosition() or ()))
        points = tuple(
            float(value) for value in (annotation.GetLeaderPointsAtIndex(0) or ())
        )
        if len(anchor) < 2 or len(points) < 6:
            raise RuntimeError(f"{label}: {landing.stem} balloon is unreadable")
        annotations.append(annotation)
        centres.append((x, y))
        offsets.append((anchor[0] - x, anchor[1] - y))
        attachments.append((points[-3], points[-2]))
    slots = uncrossed_ring_slots(centres, attachments)
    moved = [index for index, slot in enumerate(slots) if slot != index]
    for index in moved:
        x, y = centres[slots[index]]
        if not annotations[index].SetPosition(
            x + offsets[index][0], y + offsets[index][1], 0.0
        ):
            raise RuntimeError(
                f"{label}: failed to move {landings[index].stem} balloon"
            )
    if moved:
        _telemetry.info(
            f"{label}: swapped ring slots to uncross leaders: "
            + ", ".join(
                f"{landings[index].stem} -> {landings[slots[index]].stem}'s"
                for index in moved
            )
        )
        rebuild_drawing(adapter, label=f"{label} uncrossed")


# Sheet 1's isometric balloons what sheets 2 to 4 do not show: the chain,
# and the spare T18 on the base deck (the third removable inserted), whose
# item sheet 2 balloons on the mounted knob wheel.
SPARE_INSTANCE = "pd-transgear-removable-3"
# The spare shims, inserted after the stack's, in the spare T18's bore.
SPARE_SHIM_INSTANCES = frozenset(
    f"pd-vn-transgear-cluster-shim-{index}"
    for index in range(cluster_fit.SHIM_COUNT_MODEL + 1, cluster_fit.SHIM_COUNT_MAX + 1)
)
# Chain loop stations count from the knob wheel (even = inner, odd = outer,
# last = connecting link). Pick mid-run inner/outer links clear of the knob
# wrap and connecting link (#1531).
CHAIN_INNER_BALLOON_STATION = 24
CHAIN_OUTER_BALLOON_STATION = 51
if CHAIN_INNER_BALLOON_STATION % 2 or not CHAIN_OUTER_BALLOON_STATION % 2:
    raise AssertionError("inner links take even loop stations, outer links odd")
# Fixed visible body points for inner and connecting links: the ray-occlusion
# probe varies across SolidWorks seats and can pick an occluded point behind the
# transgear arm.
CHAIN_INNER_BALLOON_POINT_MM = (4.946, -0.867, 1.650)
CONNECTING_LINK_BALLOON_POINT_MM = (-2.042, -1.262, -3.550)
ASSEMBLED_BALLOON_ANCHORS = {
    "sh-vn-chain-link--InnerLink": BalloonAnchor(
        point_mm=CHAIN_INNER_BALLOON_POINT_MM,
        instance=f"@InnerLink:{CHAIN_INNER_BALLOON_STATION // 2 + 1}",
    ),
    "sh-vn-chain-link--OuterLink": BalloonAnchor(
        instance=f"@OuterLink:{CHAIN_OUTER_BALLOON_STATION // 2 + 1}"
    ),
    "pd-vn-chain-connecting-link": BalloonAnchor(
        point_mm=CONNECTING_LINK_BALLOON_POINT_MM
    ),
    "pd-transgear-removable": BalloonAnchor(instance=SPARE_INSTANCE),
}
# Sheet 4 guide-lock anchor: pd-guide-lock-1 (top plate) stays behind the bar
# when exploded; pd-guide-lock-2 (bottom plate) hangs clear below the bar.
PLATEN_GUIDE_LOCK_INSTANCE = "pd-guide-lock-2"
# Top guide anchor (#2410): top edge on the platen-mating face (part frame:
# x along rail, y = height, z = 0), mid-span between A4 and A5, clear of locks.
PLATEN_GUIDE_INSTANCE = "pd-platen-guide-1"
PLATEN_GUIDE_BALLOON_POINT_MM = (110.0, platen_guide.GUIDE_HEIGHT, 0.0)
# Paper and platen anchors: mid-span edges clear of the end clips and rack
# (paper top edge at z = 0; platen front-face bottom edge at z = 0).
PLATEN_PAPER_BALLOON_POINT_MM = (0.6 * RECORDING_PAPER_WIDTH_MM, RECORDING_PAPER_HEIGHT_MM, 0.0)
PLATEN_BALLOON_POINT_MM = (0.4 * platen.PLATE_WIDTH, 0.0, 0.0)
# Bottom guide, rack, and 3rd rack screw hang clear below the platen, spaced
# across its width (0.30, 0.60, 0.70 from crank side; platen at 0.40) so bottom
# leaders stay ordered: bottom guide top-front edge (y = height, z = 0, Ry180
# pose) between counterbores 3-4; rack flat-top edge (y = 0, z = 0) between
# taps 3-4; 3rd rack screw by body.
BOTTOM_GUIDE_BALLOON_POINT_MM = (
    (bottom_guide.SCREW_HOLE_X[2] + bottom_guide.SCREW_HOLE_X[3]) / 2.0,
    bottom_guide.GUIDE_HEIGHT,
    0.0,
)
FEED_RACK_BALLOON_POINT_MM = ((feed_rack.TAP_X[2] + feed_rack.TAP_X[3]) / 2.0, 0.0, 0.0)
PLATEN_RACK_SCREW_INSTANCE = row_instance_names(
    explode.RACK_SCREW, PLATEN_QUANTITIES[explode.RACK_SCREW]
)[2]
_PLATEN_PLACED_ANCHORS = {
    "pd-guide-lock": BalloonAnchor(instance=PLATEN_GUIDE_LOCK_INSTANCE),
    "pd-platen-guide": BalloonAnchor(
        point_mm=PLATEN_GUIDE_BALLOON_POINT_MM, instance=PLATEN_GUIDE_INSTANCE
    ),
    "pd-platen-paper": BalloonAnchor(point_mm=PLATEN_PAPER_BALLOON_POINT_MM),
    "pd-platen": BalloonAnchor(point_mm=PLATEN_BALLOON_POINT_MM),
    "pd-platen-bottom-guide": BalloonAnchor(point_mm=BOTTOM_GUIDE_BALLOON_POINT_MM),
    "pd-feed-rack": BalloonAnchor(point_mm=FEED_RACK_BALLOON_POINT_MM),
    explode.RACK_SCREW: BalloonAnchor(instance=PLATEN_RACK_SCREW_INSTANCE),
}
PLATEN_BALLOON_ANCHORS = {
    stem: _PLATEN_PLACED_ANCHORS.get(stem, BalloonAnchor()) for stem in explode.SHOWN_STEMS
}
if not set(_PLATEN_PLACED_ANCHORS) <= set(PLATEN_BALLOON_ANCHORS):
    raise AssertionError("sheet 4 shows every family it places a balloon on")


def _in_item_order(
    items: dict[str, str], stems: Iterable[str]
) -> tuple[tuple[str, str], ...]:
    return tuple(
        sorted(((stem, items[stem]) for stem in stems), key=lambda p: int(p[1]))
    )


def assembled_balloon_items(items: dict[str, str]) -> tuple[tuple[str, str], ...]:
    """Sheet 1's isometric balloons, in item order."""
    return _in_item_order(items, ASSEMBLED_BALLOON_ANCHORS)


def platen_balloon_items(items: dict[str, str]) -> tuple[tuple[str, str], ...]:
    """Sheet 4's exploded-view balloons, in item order."""
    return _in_item_order(items, PLATEN_BALLOON_ANCHORS)


Box = tuple[float, float, float, float]


def _grown(box: Box, by: float) -> Box:
    return (box[0] - by, box[1] - by, box[2] + by, box[3] + by)


def ring_fit_shift(outline: Box, limits: Box, *, name: str) -> tuple[float, float]:
    """Shift that centres a view's balloon ring inside ``limits``.

    Outlines and limits are sheet metres (left, bottom, right, top); the ring
    is the outline grown by BALLOON_RING_REACH. Raises naming each axis on
    which the ring is larger than the room.
    """
    ring = _grown(outline, BALLOON_RING_REACH)
    findings = [
        f"{name} ring {axis} {(ring[hi] - ring[lo]) * 1000:.1f} mm > room "
        f"{(limits[hi] - limits[lo]) * 1000:.1f} mm"
        for axis, lo, hi in (("width", 0, 2), ("height", 1, 3))
        if ring[hi] - ring[lo] > limits[hi] - limits[lo]
    ]
    if findings:
        raise ValueError(f"balloon ring does not fit: {'; '.join(findings)}")
    return (
        (limits[0] + limits[2] - ring[0] - ring[2]) / 2.0,
        (limits[1] + limits[3] - ring[1] - ring[3]) / 2.0,
    )


def exploded_ring_shift(outline: Box, group: ExplodedGroup) -> tuple[float, float]:
    """Shift that fits a sheet-3 view's balloon ring in its field.

    A ring that fits ``ring_limits`` is centred there (ring_fit_shift). One
    too tall for it, in a group with a ``ring_floor``, is centred across and
    hung from the field's top, running down at most to the floor. Its corners
    may then stand over the title block, but no balloon does:
    _spread_balloons sets each balloon's circle on an ellipse BALLOON_MARGIN
    outside the outline, so that ellipse, its circles and the outline itself
    must clear TITLE_BLOCK_KEEP_OUT. Raises naming the overflow.
    """
    try:
        return ring_fit_shift(outline, group.ring_limits, name=group.label)
    except ValueError:
        if group.ring_floor is None:
            raise
    left, _bottom, right, top = group.ring_limits
    ring_fit_shift(outline, (left, group.ring_floor, right, top), name=group.label)
    ring = _grown(outline, BALLOON_RING_REACH)
    shift = ((left + right - ring[0] - ring[2]) / 2.0, top - ring[3])
    centre_x = (outline[0] + outline[2]) / 2.0 + shift[0]
    centre_y = (outline[1] + outline[3]) / 2.0 + shift[1]
    semi_x = (outline[2] - outline[0]) / 2.0 + BALLOON_MARGIN
    semi_y = (outline[3] - outline[1]) / 2.0 + BALLOON_MARGIN
    circle = BALLOON_RING_REACH - BALLOON_MARGIN
    keep_x, keep_y = TITLE_BLOCK_KEEP_OUT
    # Balloon circles overhang the title block starting at x = keep_x - circle; the
    # ellipse is lowest there (or at its bottom vertex if centred over the block).
    across = max(keep_x - circle - centre_x, 0.0) / semi_x
    lowest = centre_y - semi_y * math.sqrt(1.0 - across**2) if across < 1.0 else math.inf
    findings = []
    if lowest - circle < keep_y:
        findings.append(
            f"{group.label} balloons down to {(lowest - circle) * 1000:.1f} mm over the "
            f"title block (keep above {keep_y * 1000:.1f} mm)"
        )
    if outline[2] + shift[0] > keep_x and outline[1] + shift[1] < keep_y:
        findings.append(f"{group.label} outline stands on the title block")
    if findings:
        raise ValueError(f"balloon ring does not fit: {'; '.join(findings)}")
    return shift


def step_down_to_fit(
    outline_at: Callable[[tuple[float, float]], Box],
    ladder: tuple[tuple[float, float], ...],
    limits: Box,
    *,
    name: str,
) -> tuple[tuple[float, float], Box]:
    """The first ``ladder`` scale, largest first, whose ring fits ``limits``.

    ``outline_at`` applies a scale to the placed view and returns the outline
    SolidWorks reads back. The outline carries a fixed sheet-space padding, so
    no scale's outline is predicted from another's: each candidate is applied
    and re-read. Returns the scale and its outline; raises naming every
    scale's overflow when the smallest still overflows.
    """
    findings = []
    for scale in ladder:
        outline = outline_at(scale)
        try:
            ring_fit_shift(outline, limits, name=f"{name} at {_scale_text(scale)}")
        except ValueError as error:
            findings.append(str(error))
            continue
        return scale, outline
    raise ValueError(f"no {name} scale fits: {' | '.join(findings)}")


def _native_outline_at(
    adapter: Any, view: Any, placed: tuple[float, float], *, label: str
) -> Callable[[tuple[float, float]], Box]:
    """``outline_at`` for step_down_to_fit on a placed drawing view."""
    current = [placed]

    def outline_at(scale: tuple[float, float]) -> Box:
        if scale != current[0]:
            _set_view_scale(adapter, view, scale, label=label)
            current[0] = scale
        return _view_outline(view)

    return outline_at


def transgear_view_shift(iso_outline: Box) -> tuple[float, float]:
    """Shift that centres the transgear isometric's balloon ring in sheet 2's
    field vertically. It does not move along x, so the pivot section's field
    left of it stays the same.

    The outline is in sheet metres (left, bottom, right, top). Raises if the
    ring is taller than the field or leaves it at either side.
    """
    left, bottom, right, top = SHEET_TWO_RING_LIMITS
    ring = _grown(iso_outline, BALLOON_RING_REACH)
    findings = []
    if ring[3] - ring[1] > top - bottom:
        findings.append(
            f"height {(ring[3] - ring[1]) * 1000:.1f} mm > "
            f"room {(top - bottom) * 1000:.1f} mm"
        )
    if ring[0] < left or ring[2] > right:
        findings.append(
            f"x {ring[0] * 1000:.1f} to {ring[2] * 1000:.1f} mm leaves "
            f"{left * 1000:.1f} to {right * 1000:.1f} mm"
        )
    if findings:
        raise ValueError(f"sheet 2 isometric ring {'; '.join(findings)}")
    return (0.0, (bottom + top - ring[1] - ring[3]) / 2.0)


def _scale_text(scale: tuple[float, float]) -> str:
    return f"{scale[0]:g}:{scale[1]:g}"


# --- sheet wording ---------------------------------------------------------------
# The sheets' part names: the BOM Number, with the item where one Number
# covers two rows (SHARED_NUMBER_ITEMS).
_N = {
    stem: f"{number} (ITEM {SHARED_NUMBER_ITEMS[stem]})"
    if stem in SHARED_NUMBER_ITEMS
    else number
    for stem, number in BOM_PART_NUMBERS.items()
}
KNOB_TEETH = knob_shaft.TEETH
# Gear names in step text (#3107): avoid bare 'PINION' and '15T' (conflicts
# with Detail K tap label T). Use KNOB PINION (MHA-PD-08) and FEED PINION
# (MHA-PD-10).
KNOB_PINION = "KNOB PINION"
FEED_PINION = "FEED PINION"
# Knob end float (#2425, owner ruling 2026-11-20): cup front faced to
# journal stand-out minus END_FLOAT, bonded and screwed, checked on feelers.
KNOB_END_FLOAT_RANGE = (
    knob_shaft.END_FLOAT - knob_shaft.END_FLOAT_SET_TOL,
    knob_shaft.END_FLOAT + knob_shaft.END_FLOAT_SET_TOL,
)
# Knob cup bond (#2425, owner ruling 2026-11-20): removable LOCTITE 641,
# 24 h cure at 22 °C (Henkel TDS) before turning, loading, or oiling.
KNOB_CUP_BOND_SUB_STEP = 9
KNOB_CUP_BOND_CURE_H = 24
# Pivot spacer bond (owner ruling 2026-11-24, fit audit Q6): LOCTITE 638,
# 24 h cure before seating the screw and loading the spring.
PIVOT_SPACER_BOND_SUB_STEP = 7
PIVOT_SPACER_BOND_CURE_H = 24
# MHA-PD-23 pin bond in arm (owner ruling 2026-11-24, fit audit Q4): LOCTITE 638
# (matches pd_transgear_pin_spec.RETAINING_COMPOUND and spacer bond), 24 h cure.
PIN_BOND_COMPOUND = "LOCTITE 638"
PIN_BOND_SUB_STEP = 1
PIN_BOND_CURE_H = 24
# Reducer backlash check (#2417): feelers do not fit 48DP flanks, so knob shaft
# and disc are pressed lightly together and the disc is rocked against a dial
# indicator tangent to the tooth tip in mesh. Pressing closes both running fits
# by half their diametral clearances (knob_setting.PRESSED_CLOSURE_MM).
#
# Ceiling: worst-case circular backlash at top of S-N set band closed by min
# clearances, scaled to tip radius and rounded up to the .001 in dial grid
# (outward rounding so parts accepted on their own sheets are not rejected).
# Pin lean is excluded because S is indicated at disc height; smaller knob tilt
# terms are uncharged (#2510). No numeric floor prints (owner ruling 2026-11-24,
# audit part 2 C2: needle movement + no-tight-spot turn suffice); code still
# verifies non-binding at TRIAL_LOWEST_CENTRE_MM (owner ruling 2026-11-24, C1).
_REDUCER_CIRCULAR_BACKLASH_MM = (
    mesh_check.reducer_mesh(
        knob_setting.TRIAL_LOWEST_CENTRE_MM - knob_setting.PRESSED_CLOSURE_MM[1]
    ).backlash_mm[0],
    mesh_check.reducer_mesh(
        disc.CENTRE_DISTANCE_WINDOW[1] - knob_setting.PRESSED_CLOSURE_MM[0]
    ).backlash_mm[1],
)
_DISC_TIP_RADII_MM = [profile.blank_radius_mm for profile in disc.manufactured_profiles()]
# Uses a .001 in dial indicator (shop.toml gauges.dial-indicators); ~0.19 mm max
# tip shake exceeds the 1 um lever indicator's 0.14 mm range (owner 2026-11-17).
REDUCER_DIAL_STEP_MM = 0.001 * 25.4
REDUCER_SHAKE_MIN_MM = (
    _REDUCER_CIRCULAR_BACKLASH_MM[0] * min(_DISC_TIP_RADII_MM) / (disc.PITCH_DIA / 2.0)
)
REDUCER_SHAKE_MAX_MM = math.ceil(
    _REDUCER_CIRCULAR_BACKLASH_MM[1] * max(_DISC_TIP_RADII_MM) / (disc.PITCH_DIA / 2.0)
    / REDUCER_DIAL_STEP_MM - 1e-9
) * REDUCER_DIAL_STEP_MM
if not REDUCER_SHAKE_MIN_MM > 0.0:
    raise AssertionError("the reducer's tightest mesh binds when pressed together")
# The acceptance: any shake the needle shows, under the ceiling.
REDUCER_BACKLASH_DIAL_TEXT = (
    f"(THE NEEDLE MOVES), {steps.inch_max_text(REDUCER_SHAKE_MAX_MM, 3)}"
)
# Eight stations 45 deg apart sample disc runout within 92% (cos 22.5) of peak
# and step the 15T by 1.25 turns (4 phases 90 deg apart, 71% of peak; unread
# part of .001 eccentricity is under .0003 in).
REDUCER_DIAL_STATIONS = 8


def reducer_dial_check(held: str) -> str:
    """The reducer's indicator acceptance, ``held`` naming what the fitter
    holds still (the bare shaft at the trial, the knob on the machine)."""
    return (
        f"CHECK: {held} PRESSED LIGHTLY TOWARD THE DISC AND HELD, THE DISC "
        "PRESSED LIGHTLY TOWARD IT AND ROCKED BY HAND SHAKES "
        f"{REDUCER_BACKLASH_DIAL_TEXT} ON A DIAL INDICATOR ON A MAGNETIC BASE, ITS PLUNGER TANGENT "
        "ON THE FLANK, AT THE TIP, OF THE DISC TOOTH IN MESH, "
        f"AT {REDUCER_DIAL_STATIONS} PLACES "
        f"{360 // REDUCER_DIAL_STATIONS}\u00b0 APART ROUND THE DISC "
        f"{row_cite('reducer-shake')}."
    )


# The platen's screw stations (platen_spec): its front counterbores take the
# guide screws, its through-taps the clip screws.
GUIDE_SCREWS = len(platen.GUIDE_HOLE_X) * len(platen.GUIDE_HOLE_Y)
CLIP_SCREWS = len(platen.SOCKET_XY)
# The rack screws, one in each of the feed rack's taps.
RACK_SCREWS = PLATEN_QUANTITIES[explode.RACK_SCREW]
# Guide tap row: 5 platen-screw taps (tapped to print on MHA-PD-11, owner
# ruling 2026-11-08 (Pedro), #2144 item 2.3) alternate with 4 lock taps (2nd,
# 4th, 6th, 8th from either end). Steps count them plainly since A1-A9 tags
# live only on MHA-PD-11.
GUIDE_TAPS_IN_ROW = 9
# Bottom guide platen-screw taps are spotted through MHA-PD-02 after setting
# rack crests (delegated ruling 2026-11-14 (Main), #2144/#2410, pending owner
# confirmation), using the largest 64ths transfer punch that fits the holes.
GUIDE_SPOT_PUNCH = Fraction(bottom_guide.PLATEN_SPOT_PUNCH_64THS, 64)


# Engaged-feed datum is the rack's -X cut end, named via sheet 1's front view
# since machine axes are not shown on the drawing (#3106).
RACK_FEED_END_TEXT = "THE RACK'S RIGHT END IN SHEET 1'S FRONT VIEW"


def engaged_feed_window(domain: RackOperatingDomain) -> str:
    """The window the meshing step runs, in the title block's inches,
    rounded inward."""
    return steps.inch_window(
        domain.axis_from_left_end_limits_mm, OPERATING_LIMIT_PLACES + 1, " TO "
    )


def engaged_feed_text(domain: RackOperatingDomain) -> str:
    """The meshing step's engaged-feed window, with what it is measured on."""
    return (
        f"{engaged_feed_window(domain)} FROM {RACK_FEED_END_TEXT} TO THE "
        f"{_N['pd-transgear-pin']} PIN AXIS"
    )


# Lettered sub-steps under each fixed step number (7A, 7B, ...): the numbers
# stay the ones the arm, plate, collar, cup and purchased-part sheets cite.
# No I or O, which read as 1 and 0.
SUB_STEP_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"


def sub_step(key: str, index: int) -> str:
    """The printed head of ``key``'s ``index``-th sub-step (0-based): ``9C``."""
    return f"{steps.step_number(key)}{SUB_STEP_LETTERS[index]}"


# Extra parts and consumables noted on the BOM sheet: 4 spare rack screws for
# transfer screws, 1 spare connecting link (#2429), 8 shop #4-40 transfer
# screws for lock marking, LOCTITE 638 (pin, spacer, hand-slid plate dowel),
# and LOCTITE 641 (knob cup, #2425), with cure times.
LOCK_TRANSFER_SCREWS = 4 * 2
# The sub-step that coats a hand-slid plate dowel.
PLATE_DOWEL_BOND_SUB_STEP = 8
LOCTITE_638_SUB_STEPS = tuple(
    sorted(
        (
            ("pin-pressed", PIN_BOND_SUB_STEP),
            ("hanger-pivoted", PIVOT_SPACER_BOND_SUB_STEP),
            ("arm-plate-fitted", PLATE_DOWEL_BOND_SUB_STEP),
        ),
        key=lambda row: (steps.step_number(row[0]), row[1]),
    )
)
_LOCTITE_638_HEADS = [sub_step(key, index) for key, index in LOCTITE_638_SUB_STEPS]
BOM_EXPENDABLES_NOTE = (
    f"ALSO ORDER {RACK_SCREWS} MORE {BOM_PART_NUMBERS[explode.RACK_SCREW]}:\n"
    f"{sub_step('rack-screwed', 0)}-{sub_step('rack-screwed', 2)} MAKE THEM TRANSFER\n"
    f"SCREWS, AND 1 MORE {BOM_PART_NUMBERS['pd-vn-chain-connecting-link']} TO\n"
    f"CLOSE THE SPARE'S LOOP. {sub_step('platen-hung', 0)} USES {LOCK_TRANSFER_SCREWS}\n"
    "#4-40 TRANSFER SCREWS, A SHOP TOOL.\n"
    f"LOCTITE 638 AT {', '.join(_LOCTITE_638_HEADS)};\n"
    f"CURE {PIN_BOND_CURE_H} H.\n"
    f"LOCTITE 641 AT {sub_step('knob-stack-fitted', KNOB_CUP_BOND_SUB_STEP)}; "
    f"CURE {KNOB_CUP_BOND_CURE_H} H."
)
BOM_SHEET_CAPTION = (
    f"{BOM_REFERENCE_CAPTION}\n{BOM_CHAIN_ORDER_NOTE}\n{BOM_EXPENDABLES_NOTE}"
)


# The #4-40 taps spotted through a mating part at assembly: the tap drill
# the shop's chart names for the thread.
TAP_4_40_DRILL = "#43"
if abs(TAP_DRILL_MM["#4-40"] - NUMBER_DRILL_MM[TAP_4_40_DRILL]) > 1e-9:
    raise AssertionError("the #4-40 tap drill is not #43")
TAP_4_40_DRILL_TEXT = (
    f"{TAP_4_40_DRILL} (\u00d8{steps.inch_text(NUMBER_DRILL_MM[TAP_4_40_DRILL], 3)})"
)
# The arm's #8-32 plate taps, spotted through MHA-PD-19's clearance holes
# with a drill of the holes' own size (a #1, .228), then tapped from the
# chart's drill; the mouths take the title block's edge break.
TAP_8_32_DRILL = "#29"
if abs(TAP_DRILL_MM["#8-32"] - NUMBER_DRILL_MM[TAP_8_32_DRILL]) > 1e-9:
    raise AssertionError("the #8-32 tap drill is not #29")
TAP_8_32_DRILL_TEXT = (
    f"{TAP_8_32_DRILL} (\u00d8{steps.inch_text(NUMBER_DRILL_MM[TAP_8_32_DRILL], 3)})"
)
# The disc's #0-80 taps, spotted through the hub flange: the chart's drill.
TAP_0_80_DRILL = "3/64"
if abs(TAP_DRILL_MM["#0-80"] - 25.4 * 3.0 / 64.0) > 1e-3:
    raise AssertionError("the #0-80 tap drill is not 3/64")
TAP_0_80_DRILL_TEXT = (
    f"{TAP_0_80_DRILL} (\u00d8{steps.inch_text(TAP_DRILL_MM['#0-80'], 3)})"
)
# The frame parts the bar is clamped to and set from (MHA-FR-03's four tubes
# are the columns; MHA-FR-01 carries the base deck).
FRAME_COLUMN = str(_config.parts("fr-tube-frame")["number"])
FRAME_BASE = str(_config.parts("fr-harmonic-base")["number"])
# Drive-train crankshaft referenced by drawing number in chain fit-up.
CRANKSHAFT = str(_config.parts("dt-crankshaft")["number"])


def sprocket_name(configuration: str, *, numbered: bool = True) -> str:
    """Rule 26 (machinist review round 8): a MHA-PD-09 sprocket by its plain
    name, its tooth count from the configuration, never the bare code."""
    teeth = sprocket.configuration_teeth(configuration)
    if numbered:
        return f"{teeth}-TOOTH {_N['pd-transgear-removable']} SPROCKET"
    return f"{teeth}-TOOTH SPROCKET"


def _press_remedy(
    item: str, receiver: str, restart_key: str, *, or_condition: str = ""
) -> str:
    """Rule 23: a press whose part slides in by hand is a slip fit; the hole
    is oversize, so the receiving part is remade and the build repeated.
    ``or_condition`` names a second failure with the same remedy."""
    condition = "SLIDES IN BY HAND" + (f" OR {or_condition}" if or_condition else "")
    return (
        f"IF THE {item} {condition}, MAKE A NEW {receiver} AND REPEAT FROM "
        f"STEP {steps.step_number(restart_key)}."
    )


ARM_PLATE_SCREW_HOLE_TEXT = (
    f"{len(plate_geometry.SCREW_HOLES)}X "
    f"\u00d8{steps.inch_text(plate_geometry.SCREW_HOLE_DIA, 3)}"
)
ARM_PLATE_SPOT_DRILL_TEXT = (
    f"#1 (\u00d8{steps.inch_text(plate_geometry.SCREW_HOLE_DIA, 3)})"
)
# Pilot drill (#32 from 115-piece index) for the 1/8 locating dowels, leaving
# stock for the .1240 press ream.
PLATE_DOWEL_PILOT_DIA_MM = 2.9464  # #32 (.116)
if PLATE_DOWEL_PILOT_DIA_MM >= min(plate_locating_interface.PRESS_HOLE_LIMITS_MM) - 0.1:
    raise AssertionError("the dowel pilots must leave ream stock")
PLATE_DOWEL_PILOT_TEXT = f"#32 (\u00d8{steps.inch_text(PLATE_DOWEL_PILOT_DIA_MM, 3)})"
# MHA-PD-12 holes are struck through MHA-PD-11 taps; marks are checked to the
# printed .XXX band minus .001 in transfer allowance so drilled holes stay in
# tolerance (FoPdFab1 ruling, pending owner confirmation, #2144).
GUIDE_LOCK_TRANSFER_MM = 0.0254
GUIDE_LOCK_MARK_BAND_MM = max(
    abs(deviation)
    for xy in guide_lock.HOLE_XY
    for value in xy
    for deviation in printed_deviations(
        value, guide_lock.HOLE_LOCATION_PLACES, unit=guide_lock.UNIT
    )
) - GUIDE_LOCK_TRANSFER_MM


def _mark_window(location_mm: float) -> str:
    """A struck guide-lock mark's accepted window about its drawn place."""
    return steps.inch_window(
        (location_mm - GUIDE_LOCK_MARK_BAND_MM, location_mm + GUIDE_LOCK_MARK_BAND_MM),
        3,
        " TO ",
    )


# --- shared setting-table and step values -----------------------------------
# Lock gap feeler check (owner rulings 2026-11-24 and 2026-11-28, audit part 2
# C4, option B: .013 leaf).
LOCK_GAP_CHECK = (
    f"A {steps.inch_text(platen_guide.LOCK_GAP_FIT[0], 3)} LEAF ENTERS AND A "
    f"{steps.inch_text(platen_guide.LOCK_GAP_FIT[1], 3)} LEAF DOES NOT"
)
LOCK_GAP_ROW = (
    f"{steps.inch_text(platen_guide.LOCK_GAP_FIT[0], 3)} ENTERS, "
    f"{steps.inch_text(platen_guide.LOCK_GAP_FIT[1], 3)} DOES NOT"
)
KNOB_END_FLOAT_WINDOW = steps.inch_window(KNOB_END_FLOAT_RANGE, 3, " TO ")
# The tooth-space runout grade is the .002 inch step (F3).
DISC_TIR_TEXT = steps.inch_text(
    steps.inch_floor_mm(disc.TOOTH_SPACE_RUNOUT_TIR_MM, 3), 3
)
# Disc runout is sampled across 12 evenly spaced tooth spaces matching
# MHA-PD-06 (owner rulings 2026-11-20 and 2026-11-21 (Pedro), #2665).
DISC_TIR_SAMPLE_SPACES = disc.TOOTH_SPACE_SAMPLE_SPACES
DISC_TIR_SAMPLE_STRIDES = disc.TOOTH_SPACE_SAMPLE_STRIDES
# Step 18 dresses disc screw tips flush, accepted by straightedge on the disc
# rear face (fit audit part 2, B3). The .008 in deep dressing allowance stays
# unprinted to preserve >= 1.5D thread engagement (ENGAGEMENT_WORST).
if disc_screw.TIP_BELOW_REAR_FACE[0] != 0.0:
    raise AssertionError("the disc screw window's shallow end is not flush")
DISC_SCREW_TIP_TEXT = "FLUSH"
# The setting table's rows, in step order; each step cites its row by number.
SETTING_ROW_KEYS = (
    "bar-top",
    "lock-mark-edge",
    "lock-mark-left",
    "lock-mark-right",
    "lock-gap",
    "disc-tir",
    "bush-seated",
    "bush-reamed",
    "true-sweep",
    "reducer-shake",
    "trial-move",
    "plate-screw-tips",
    "pivot-tip",
    "disc-screw-tips",
    "collar-pilot",
    "cup-set",
    "engaged-feed",
    "crest-level",
    "offset-set",
    "offset-accept",
    "stud-cut",
    "collar-disc-air",
    "knob-end-float",
)
SETTING_ROW = {key: index for index, key in enumerate(SETTING_ROW_KEYS, start=1)}


def row_cite(*keys: str) -> str:
    """A step's pointer to its setting-table rows: ``(ROW 5, SHEET 13)``."""
    rows = sorted(SETTING_ROW[key] for key in keys)
    if rows != list(range(rows[0], rows[-1] + 1)):
        raise AssertionError(f"rows {rows} are not one run")
    numbers = f"ROW {rows[0]}" if len(rows) == 1 else f"ROWS {rows[0]}-{rows[-1]}"
    return f"({numbers}, SHEET {SHEET_NAMES.index(SETTING_TABLE_SHEET) + 1})"


def detail_cite(key: str) -> str:
    """A step's pointer to the setting detail that dimensions it."""
    detail = setting_details.DETAILS_BY_STEP[key]
    return f"({detail.view_name}, SHEET {SHEET_NAMES.index(SETTING_DETAIL_SHEET) + 1})"


def _step_text(
    *, operating_domain: RackOperatingDomain
) -> dict[str, tuple[str, ...]]:
    """Each step's sub-steps, one action or one check each."""
    n = _N
    # The press windows the steps print: DETAIL L's limits, the part spec's
    # window on the .001 grid, so step and detail read alike; DETAIL F
    # prints its nominal at the title block's band, whose limits 22A prints
    # (as 14F prints DETAIL H's).
    pin_window = steps.inch_window(setting_details.LATCH_PROUD_BAND, 3, " TO ")
    drive_window = steps.inch_window(setting_details.DRIVE_PIN_PROUD_BAND, 3, " TO ")
    knob_window = KNOB_END_FLOAT_WINDOW
    # #2425: the MHA-PD-28 bush pressed in the plate and reamed (pin-pressed's
    # last sub-steps, after the pin's bond sub-steps); a plate or bush
    # renewed later is made again by them.
    bush = n["pd-transgear-knob-bush"]
    # A leaf of the shop's set, the coarsest (in .001 steps) that still
    # closes the collar-to-disc air (pd_transgear_knob_bush_geometry).
    bush_seat_feeler = steps.inch_text(knob_bush.SHOULDER_SEAT_GAP_MAX, 3)
    # The bore prints the reamer's size and no band; the journal is turned
    # to it (drawing-guidelines rule 4, form 2).
    bush_ream = steps.inch_text(knob_bush.BORE_DIA, 4)
    bush_made = f"{sub_step('pin-pressed', 9)}-{sub_step('pin-pressed', 14)}"
    # Owner ruling 2026-11-24 (audit part 2 C4): no lock seat is milled; part
    # tolerances hold the rail-minus-bar gap inside the feeler check.
    after_lock_gaps = steps.SEQUENCE[steps.SEQUENCE.index("lock-gaps-checked") + 1]
    teeth = KNOB_PINION
    knob = sprocket_name(sprocket.KNOB_CONFIG)
    crank = sprocket_name(sprocket.CRANK_CONFIG)
    knob_short = sprocket_name(sprocket.KNOB_CONFIG, numbered=False)
    crank_short = sprocket_name(sprocket.CRANK_CONFIG, numbered=False)
    # The knob wheel floats collar.KNOB_FLOAT_RANGE forward of its seat (the
    # collar's front face) under the thumbnut; the setting and its acceptance
    # read it held back on that seat (29E; 31A refits as 29D-29F), the pose
    # ACCEPTED_CHAIN_OFFSET_IN_SERVICE assumes.
    float_sheet = SHEET_NAMES.index(CLUSTER_FLOAT_SHEET) + 1
    pose = steps.step_number("fitup-pose-set")
    tir = DISC_TIR_TEXT

    def s(key: str, index: int) -> str:
        return sub_step(key, index)

    shim_target = steps.inch_text(sum(cluster_fit.RING_FLOAT_RANGE) / 2.0, 3)
    shim_thickness = steps.inch_text(cluster_fit.SHIM.THICKNESS, 3)
    if cluster_fit.RING_FLOAT_RANGE[1] - cluster_fit.RING_FLOAT_RANGE[0] < (
        cluster_fit.SHIM.THICKNESS
    ):
        raise AssertionError("a shim count to the nearest shim can miss DETAIL E")
    # The bare stack's ring gap, widened outward to the .001 grid: its floor
    # still holds the window's floor (never under) and the most shims, at
    # their thinnest, still bring its top into the window.
    _bare_in = (
        math.floor(cluster_fit.UNSHIMMED_FLOAT_RANGE[0] / 25.4 * 1000.0 + 1e-9) / 1000.0,
        math.ceil(cluster_fit.UNSHIMMED_FLOAT_RANGE[1] / 25.4 * 1000.0 - 1e-9) / 1000.0,
    )
    bare_gap = " TO ".join(steps.inch_text(limit * 25.4, 3) for limit in _bare_in)
    # Remedies crossing permanent joints renew the freed parts (owner ruling
    # 2026-11-08, pending confirmation, #2144; step 31E re-faces without renewal).
    # Knob cup uses removable LOCTITE 641 (#2425); pivot screw is unlocked (owner
    # ruling U-MHA-PD-VN-57-no-lock, #1194) and comes out with its bonded spacer.
    knob_stack_off = (
        f"REMOVE THE {n['pd-transgear-thumbnut']} THUMBNUT, {knob_short} AND "
        "COLLAR."
    )
    # LOCTITE 641 releases at ~250 °C; keep heat off the oil-lubricated bush
    # (#2425). Screw removal and hot pull-off are separate sub-steps.
    knob_cup_off = (
        f"UNSCREW THE {n['pd-vn-transgear-knob-cup-screw']} SCREW.",
        f"PULL THE {n['pd-transgear-knob-cup']} CUP OFF THE JOURNAL HOT, ABOUT "
        f"250\u00b0C, THE HEAT KEPT OFF THE {bush} BUSH'S OIL.",
    )
    knob_cup_off_cited = (
        f"TAKE THE {n['pd-transgear-knob-cup']} CUP OFF AS "
        f"{s('knob-stack-fitted', 17)}-{s('knob-stack-fitted', 18)}."
    )
    knob_shaft_out = f"DRAW THE {n['pd-transgear-knob-shaft']} SHAFT OUT FORWARD."
    # Bonded spacer captures the arm on the shoulder, so the arm lifts off the bar
    # with the screw (#3487).
    pivot_unscrewed = (
        f"UNSCREW THE {n['pd-vn-transgear-pivot-screw']} SCREW.",
        "LIFT IT OUT, THE ARM AND THE SPACER ON IT.",
    )
    # Pivot reseat (16S-16V then 16M-16Q) is written once and cited from step 35;
    # step 30's rebuild uses only 16S-16T.
    pivot_remedied = (
        f"{s('hanger-pivoted', 16)}-{s('hanger-pivoted', 19)} AND "
        f"{s('hanger-pivoted', 11)}-{s('hanger-pivoted', 14)}"
    )
    # Hub key pin MHA-PD-VN-69 is pressed in along a chord over the sleeve flat
    # (#2409); the flat runs out at the nose so hub and disc slide off as one.
    hub_pin = n["pd-vn-transgear-hub-key-pin"]
    hub_slid_off = (
        f"SLIDE THE HUB AND DISC OFF THE {n['pd-transgear-feed-pinion']} NOSE AS ONE, "
        f"THE {hub_pin} PIN RIDING THE FLAT."
    )
    # Feed sleeve renewal after cluster hang (#3106): slide collar off (bonded cup
    # stays, #2425), strip cluster, renew sleeve, redrill oil hole, refit collar.
    # Written once at hanger-meshed and cited from loaded-rack-geometry-checked.
    sleeve_renewed = (
        f"FOR A {n['pd-transgear-feed-pinion']} FOUND OUTSIDE, SLIDE THE COLLAR OFF.",
        f"FOR IT, STRIP THE CLUSTER ({s('disc-cluster-hung', 4)} BACK TO "
        f"{s('disc-cluster-hung', 1)}), KEEPING ITS SHIMS.",
        f"FOR IT, DO {s('trial-mesh-parts-renewed', 2)}-"
        f"{s('trial-mesh-parts-renewed', 3)}.",
        f"FOR IT, REPEAT STEPS {steps.step_number('oil-hole-drilled')}-"
        f"{steps.step_number('disc-cluster-shimmed')} AND {s('knob-stack-fitted', 21)}.",
        f"FOR IT, REPEAT FROM {s('hanger-meshed', 0)}.",
    )

    return {
        "bar-clamped": (
            f"CLOSE A {n['sh-column-clamp-front']} FRONT ARC AND A "
            f"{n['sh-column-clamp-back']} BACK ARC ROUND EACH {FRAME_COLUMN} COLUMN "
            f"ON THE {n['pd-support-bar']} BAR WITH THE {n['sh-vn-clamp-screw']} "
            "SCREWS FROM THE BAR FRONT, ALL FOUR SNUG.",
            f"SET THE BAR TOP {steps.BAR_TOP_ABOVE_DECK_TEXT} ABOVE THE {FRAME_BASE} "
            f"BASE DECK AT BOTH COLUMNS BY HEIGHT GAUGE ON THE DECK {row_cite('bar-top')}.",
            # Rule 19 fit-up for the slotted pair (owner ruling 2026-10-15,
            # #1471 option A): the round pair locates.
            "TIGHTEN THE ROUND-HOLE PAIR OF SCREWS.",
            "TIGHTEN THE SLOTTED PAIR OF SCREWS.",
            "CHECK: UNDER FIRM HAND PRESSURE THE BAR SLIPS ON NEITHER COLUMN.",
            "IF IT SLIPS, SLACKEN ALL FOUR SCREWS AND REPEAT "
            f"{s('bar-clamped', 1)}-{s('bar-clamped', 3)}.",
        ),
        # Bare purchased rack screwed to MHA-PD-27 underside (#2410, owner rulings
        # 2026-11-13; holes struck from rack taps, delegated ruling 2026-11-14 (Main)).
        # Transfer screws are finger-tight short of tap bottom (RV-03 tooth-root wall)
        # with pliers grip left proud; points lie on the strip centreline.
        "rack-screwed": (
            # The BOM sheet's expendables note gives these spares' item.
            f"SCREW A SPARE {BOM_PART_NUMBERS[explode.RACK_SCREW]} BY FINGERS INTO "
            "EACH OF THE "
            f"{n['pd-feed-rack']} RACK'S {RACK_SCREWS} TAPS UNTIL IT STOPS TURNING "
            "FREELY, NOT BOTTOMED.",
            "CUT EACH SCREW OFF, LEAVING A PLIERS GRIP PROUD OF THE FLAT TOP.",
            "FILE EACH CUT END TO A POINT: THESE ARE THE TRANSFER SCREWS.",
            f"CLAMP THE RACK, TEETH DOWN, PRESSED SQUARE ON ITS {RACK_SCREWS} "
            f"POINTS, TO THE {n['pd-platen-bottom-guide']} GUIDE'S UNDERSIDE, ENDS "
            f"FLUSH, ITS FRONT FACE {steps.RACK_FRONT_SET_TEXT} BEHIND THE GUIDE'S "
            f"FRONT BY RULE {detail_cite('rack-screwed')}.",
            f"SQUEEZE THE CLAMPS TO STRIKE THE {RACK_SCREWS} MARKS.",
            "UNCLAMP THE RACK.",
            "UNSCREW THE TRANSFER SCREWS WITH PLIERS.",
            f"DRILL THE GUIDE AT EACH MARK PER {n['pd-platen-bottom-guide']}.",
            f"COUNTERBORE EACH HOLE PER {n['pd-platen-bottom-guide']}.",
            f"SCREW THE RACK ON WITH THE {RACK_SCREWS} {n[explode.RACK_SCREW]} "
            "SCREWS FROM THE GUIDE TOP, ENDS FLUSH, ITS FRONT FACE "
            f"{steps.RACK_FRONT_SET_TEXT} BEHIND THE GUIDE'S, SET AGAINST A RULE "
            f"{detail_cite('rack-screwed')}.",
            "CHECK: EVERY SCREW ENTERS ITS TAP BY HAND.",
            f"IF EVERY SCREW ENTERS, SKIP {s('rack-screwed', 12)}-{s('rack-screwed', 14)}.",
            "REMOVE THE RACK SCREWS AND THE RACK.",
            f"SCREW THE TRANSFER SCREWS BACK INTO THE RACK'S TAPS PER {s('rack-screwed', 0)}.",
            f"MAKE A NEW {n['pd-platen-bottom-guide']} GUIDE AND REPEAT FROM "
            f"{s('rack-screwed', 3)}.",
            f"TIGHTEN THE {RACK_SCREWS} RACK SCREWS.",
            "CHECK: PUSHED FIRMLY BY HAND ALONG AND ACROSS ITS TEETH, THE RACK "
            "DOES NOT SHIFT ON THE GUIDE.",
            f"IF IT SHIFTS, REPEAT {s('rack-screwed', 9)}-{s('rack-screwed', 16)} "
            f"WITH NEW {n[explode.RACK_SCREW]}.",
        ),
        # The top guide's taps are tapped to MHA-PD-11's print; the bottom
        # guide's are spotted through the platen with the rack's crests set
        # (GUIDE_SPOT_PUNCH), then it is set again at the same crests.
        "guides-screwed": (
            f"CLAMP THE {n['pd-platen-guide']} TOP GUIDE TO THE {n['pd-platen']} "
            "PLATEN'S BACK, ENDS FLUSH WITH THE PLATEN ENDS, ON THE UPPER ROW OF "
            f"\u00d8{steps.inch_text(platen.GUIDE_HOLE_DIA, 3)} PLATEN HOLES.",
            # Hold both rack ends level on the height-gauge test indicator at first set
            # (delegated ruling 2026-11-26 (Main), #2144, fit audit part 2 B4).
            f"CLAMP THE {n['pd-platen-bottom-guide']} BOTTOM GUIDE, RACK ON, TO THE "
            "PLATEN BACK, ENDS FLUSH, THE RACK'S CRESTS "
            f"{steps.RACK_CREST_TEXT} BELOW THE PLATEN'S BOTTOM EDGE "
            "BY HEIGHT GAUGE, BOTH ENDS ALIKE WITHIN "
            f"{steps.inch_text(steps.LEVEL_RACK_CREST_DRIFT, 3)} ON ITS TEST "
            f"INDICATOR {detail_cite('guides-screwed')} {row_cite('crest-level')}.",
            "SPOT THE BOTTOM GUIDE THROUGH THE LOWER ROW OF PLATEN HOLES WITH A "
            f"{GUIDE_SPOT_PUNCH.numerator}/{GUIDE_SPOT_PUNCH.denominator} TRANSFER "
            "PUNCH.",
            "UNCLAMP THE BOTTOM GUIDE.",
            f"DRILL EACH SPOT PER {n['pd-platen-bottom-guide']}.",
            f"TAP EACH HOLE PER {n['pd-platen-bottom-guide']}.",
            f"CLAMP THE BOTTOM GUIDE AGAIN PER {s('guides-screwed', 1)}.",
            f"SCREW THE GUIDES ON WITH {GUIDE_SCREWS} "
            f"{n['sh-vn-brass-fillister-screw']} SCREWS FROM THE PLATEN FRONT, "
            "HEADS IN THE COUNTERBORES.",
            "CHECK: EVERY SCREW ENTERS BY HAND.",
            "IF ONE BINDS, RUN A #4-40 TAP THROUGH ITS GUIDE TAP AGAIN.",
            f"TIGHTEN ALL {GUIDE_SCREWS} GUIDE SCREWS.",
            "UNCLAMP THE GUIDES.",
            "CHECK: PUSHED FIRMLY BY HAND ALONG AND ACROSS, NEITHER GUIDE MOVES ON "
            "THE PLATEN.",
            f"IF THE TOP GUIDE MOVES, MAKE A NEW {n['pd-platen-guide']} GUIDE AND "
            f"REPEAT {s('guides-screwed', 0)} AND {s('guides-screwed', 7)}-"
            f"{s('guides-screwed', 12)} FOR IT.",
            # Combine moving the rack to a new bottom guide and repeating the set.
            "IF THE BOTTOM GUIDE MOVES, MOVE THE RACK TO A NEW "
            f"{n['pd-platen-bottom-guide']} GUIDE PER STEP "
            f"{steps.step_number('rack-screwed')} AND REPEAT "
            f"{s('guides-screwed', 1)}-{s('guides-screwed', 12)} FOR IT.",
        ),
        "clips-fitted": (
            f"SCREW THE {n['pd-platen-clip']} CLIPS TO THE PLATEN FRONT WITH "
            f"{CLIP_SCREWS} {n['pd-vn-platen-clip-screw']} SCREWS, SPRING RAILS "
            "INBOARD.",
            f"TIGHTEN ALL {CLIP_SCREWS} CLIP SCREWS.",
            "CHECK: PUSHED FIRMLY BY HAND, NEITHER CLIP MOVES ON THE PLATEN.",
            "IF ONE MOVES, FIT NEW SCREWS TO IT AND REPEAT "
            f"{s('clips-fitted', 1)}-{s('clips-fitted', 2)}.",
            f"LAY THE {n['pd-platen-paper']} PAPER BETWEEN THE CLIPS.",
        ),
        "platen-hung": (
            "SCREW A #4-40 TRANSFER SCREW INTO THE 2ND, 4TH, 6TH AND 8TH OF EACH "
            f"GUIDE'S {GUIDE_TAPS_IN_ROW} TAPS, COUNTED FROM EITHER END.",
            f"LAY A {n['pd-guide-lock']} LOCK OVER EACH TAP PAIR (2ND AND 4TH, 6TH "
            "AND 8TH), ITS GUIDE-SIDE EDGE TOWARD THE GUIDE.",
            "STRIKE EACH LOCK TO MARK BOTH ITS HOLES.",
            f"CHECK WITH CALIPERS: EACH MARK {_mark_window(guide_lock.HOLE_Y)} FROM "
            f"THE LOCK'S GUIDE-SIDE EDGE {row_cite('lock-mark-edge')}.",
            "CHECK WITH CALIPERS: THE LEFT MARK "
            f"{_mark_window(guide_lock.HOLE_XY[0][0])} AND THE RIGHT MARK "
            f"{_mark_window(guide_lock.HOLE_XY[1][0])} FROM THE LOCK'S LEFT EDGE, "
            f"LEFT AND RIGHT AS {n['pd-guide-lock']}'S FRONT VIEW SHOWS "
            f"{row_cite('lock-mark-left', 'lock-mark-right')}.",
            "IF A MARK IS OUTSIDE, STONE THE MARKS OFF AND REPEAT "
            f"{s('platen-hung', 1)}-{s('platen-hung', 4)}.",
            "DRILL EACH LOCK "
            f"\u00d8{steps.inch_text(blind_cut_dia_mm(guide_lock.HOLE_SPEC), 3)} THRU "
            "AT ITS MARKS.",
            "MATCH-MARK EACH LOCK TO ITS TAP PAIR.",
            "REMOVE THE TRANSFER SCREWS.",
            "TRIAL-HANG THE PLATEN ON THE BAR, THE TOP GUIDE ON THE BAR TOP.",
            "FIT EACH LOCK TO ITS TAP PAIR BEHIND THE BAR WITH 2 "
            f"{n['pd-vn-guide-lock-screw']} SCREWS, LOOSE.",
        ),
        "guide-locks-set": (
            "SNUG BOTH SCREWS OF EACH LOCK.",
            "PUSH EACH LOCK AT ITS MIDDLE AWAY FROM THE BAR UNTIL ITS HOLES BEAR "
            "ON THE SCREWS.",
            "TIGHTEN THE LOCK SCREWS.",
            # Holding check matching the other screwed joints (2M, 3N, 4C).
            "CHECK: PUSHED FIRMLY BY HAND, NO LOCK MOVES ON ITS GUIDE.",
            f"IF ONE MOVES, FIT NEW {n['pd-vn-guide-lock-screw']} SCREWS AND REPEAT "
            f"{s('guide-locks-set', 0)}-{s('guide-locks-set', 3)}.",
        ),
        # Owner ruling 2026-11-24 (audit part 2 C4): no lock seat is milled; replace
        # any guide or bar outside its sheet.
        "lock-gaps-checked": (
            "CHECK: WITH THE LOCK SCREWS TIGHT, BETWEEN EACH LOCK'S FRONT FACE AND "
            f"THE BAR'S BACK FACE, {LOCK_GAP_CHECK} {row_cite('lock-gap')}.",
            f"IF EVERY LOCK PASSES, GO TO STEP {steps.step_number(after_lock_gaps)}.",
            "IF A LOCK FAILS, MEASURE ITS GUIDE'S DEPTH AND THE "
            f"{n['pd-support-bar']} BAR'S THICKNESS AT IT AGAINST THEIR SHEETS.",
            "REPLACE A GUIDE FOUND OUTSIDE AND REPEAT FROM "
            f"STEP {steps.step_number('guides-screwed')} FOR THE "
            f"{n['pd-platen-guide']} GUIDE, FROM STEP "
            f"{steps.step_number('rack-screwed')} FOR THE "
            f"{n['pd-platen-bottom-guide']} GUIDE.",
            "REPLACE A BAR FOUND OUTSIDE AND REPEAT FROM STEP "
            f"{steps.step_number('bar-clamped')}.",
        ),
        # Arm latch-pin hole runs past full insertion to a drill point (#3124), so
        # proud is set during press; permanent press (MHA-PD-18 RV-03), so
        # over-pressed or hand-slid dowels remake arm and dowel (#3127; bond salvage
        # applies only after DETAIL K jig-boring per owner ruling 2026-11-20, #2497).
        "latch-pin-pressed": (
            f"PRESS THE {n['pd-vn-transgear-latch-pin']} DOWEL, CHAMFERED END FIRST, "
            f"INTO THE {n['pd-transgear-arm']} ARM'S REAMED HOLE, {pin_window} PROUD, "
            f"CALIPER DEPTH ROD {detail_cite('latch-pin-pressed')}.",
            "IF THE DOWEL SLIDES IN BY HAND OR READS UNDER "
            f"{pin_window.split(' TO ')[0]}, MAKE A NEW {n['pd-transgear-arm']} ARM AND "
            f"{n['pd-vn-transgear-latch-pin']} DOWEL AND REPEAT FROM STEP "
            f"{steps.step_number('latch-pin-pressed')}.",
        ),
        # MHA-PD-23 pin is a slip fit bonded into the arm with LOCTITE 638 (owner
        # ruling 2026-11-24, fit audit Q4). MHA-PD-28 bush is pressed into the plate
        # from face A and reamed through before arm-plate-located (#2425, owner ruling
        # 2026-11-20), placed last so arm-only remedies do not touch a bushed plate.
        "pin-pressed": (
            f"DEGREASE THE {n['pd-transgear-pin']} PIN'S SHANK UNDER ITS HEAD AND THE "
            f"{n['pd-transgear-arm']} ARM'S REAMED HOLE.",
            f"COAT THE SHANK UNDER THE HEAD, NOT THE HOLE, WITH {PIN_BOND_COMPOUND}, "
            "AS FAR AS THE ARM IS THICK.",
            "PUSH THE PIN THROUGH THE HOLE FROM THE REAR, TURNING IT, UNTIL ITS HEAD "
            "SEATS ON THE ARM.",
            "WIPE ALL COMPOUND OFF THE SHANK IN FRONT OF THE ARM AND OFF THE ARM'S "
            "FRONT FACE.",
            # Keep clamp, cure, pull, and clean as separate sub-steps.
            "CLAMP THE HEAD ON THE ARM'S REAR FACE.",
            f"LET THE BOND CURE {PIN_BOND_CURE_H} H BEFORE ANYTHING IS FITTED ON "
            "THE PIN.",
            "CHECK: PUSHED FIRMLY BY HAND AT ITS TIP, THE CURED PIN DOES NOT MOVE IN "
            "THE ARM.",
            "IF IT MOVES, PULL THE PIN.",
            "IF PULLED, CLEAN THE PIN AND THE HOLE AND REPEAT "
            f"{s('pin-pressed', 0)}-{s('pin-pressed', 6)}.",
            f"PRESS THE {bush} BUSH, STUB FIRST, INTO THE {n['pd-transgear-arm-plate']} "
            f"PLATE FROM ITS FRONT FACE (FACE A ON {n['pd-transgear-arm-plate']}) "
            "UNTIL ITS SHOULDER SEATS.",
            # Bush is turned to the plate's measured hole, so a slip fit replaces only
            # the bush (#2425).
            f"IF IT SLIDES IN BY HAND, REPEAT {s('pin-pressed', 9)} WITH A NEW {bush} "
            "BUSH TURNED TO THE PLATE'S MEASURED HOLE.",
            f"CHECK: A {bush_seat_feeler} FEELER DOES NOT ENTER UNDER THE SHOULDER "
            f"{row_cite('bush-seated')}.",
            # Re-press and re-check once before renewing plate and bush (#2425).
            f"IF IT ENTERS, PRESS AGAIN TO THE SHOULDER AND REPEAT {s('pin-pressed', 11)}.",
            f"IF IT STILL ENTERS, REPEAT FROM {s('pin-pressed', 9)} WITH A NEW "
            f"{n['pd-transgear-arm-plate']} PLATE AND {bush} BUSH.",
            f"REAM THE BUSH'S BORE \u00d8{bush_ream} THRU, A RUNNING FIT ON THE "
            f"{n['pd-transgear-knob-shaft']} JOURNAL, WHICH IS TURNED TO IT "
            f"{row_cite('bush-reamed')}.",
        ),
        # Trial-mesh the reducer on its real seats before doweling (#2417): clamp
        # plate along its pivot-bore edge clear of the disc, and clamp arm to the mill
        # table on parallels (clearing shaft rear end) so DRO zero stays fixed on S.
        "arm-plate-located": (
            f"CLAMP THE {n['pd-transgear-arm-plate']} PLATE ON THE "
            f"{n['pd-transgear-arm']} ARM'S REAR FACE WITH TOOLMAKER'S CLAMPS, "
            "SCREWS OUT, THE CLAMPS ON THE PLATE'S EDGE NEAREST THE PIVOT BORE, "
            "WHERE THE DISC WILL NOT REACH.",
            "CLAMP THE ARM FRONT UP ON PARALLELS ON THE MILL TABLE, THE PIN HEAD, "
            f"THE PLATE AND ITS CLAMPS CLEAR, WITH ROOM UNDER THE {bush} BUSH FOR "
            f"THE {n['pd-transgear-knob-shaft']} SHAFT'S REAR END.",
            # Sweep a snug gauge pin in the small pivot bore (#2432); TRUE sweep
            # tolerance is in the setting table and reused by 12G, 12J, and 12R.
            "WITH A TEST INDICATOR IN THE SPINDLE, INDICATE A SNUG GAUGE PIN IN "
            f"THE ARM'S PIVOT BORE AND THE {n['pd-transgear-pin']} PIN'S "
            "SHANK IN ITS PIN BORE S, AT THE HEIGHT THE DISC WILL RUN, TRUE ON ONE DRO "
            f"AXIS {row_cite('true-sweep')}.",
            # Prints on DETAIL K's sheet (STEP_SHEETS), so local citations omit sheet.
            "ZERO THE DRO ON S.",
            f"SET THE TABLE TO {KNOB_SETTING_VIEW_NAME}'S ALONG AND ACROSS FROM S.",
            # Slacken clamps before tapping so every loop to 12F frees the plate first.
            "SLACKEN THE CLAMPS.",
            f"TAP THE PLATE UNTIL KNOB BORE {KNOB_BORE_LETTER} READS TRUE PER "
            f"{s('arm-plate-located', 2)}.",
            "TIGHTEN THE CLAMPS.",
            f"CHECK: RE-INDICATED, {bush} KNOB BORE "
            f"{KNOB_BORE_LETTER} IS STILL TRUE PER {s('arm-plate-located', 2)}.",
            f"IF NOT, REPEAT {s('arm-plate-located', 5)}-{s('arm-plate-located', 8)}.",
            # Group trial stack fit-on and lift-off to fit the 24-letter budget (#2629).
            f"TRIAL MESH: FIT THE {n['pd-transgear-rear-bushing']} BUSHING AND THE "
            f"{n['pd-transgear-feed-pinion']} SLEEVE, HUB AND DISC, {FEED_PINION} "
            "REARWARD, ON THE PIN.",
            f"PASS THE {n['pd-transgear-knob-shaft']} SHAFT THROUGH THE LOOSE "
            f"{n['pd-transgear-knob-thrust-ring']} RING INTO THE {bush} BUSH FROM "
            "THE FRONT, MESHING WITH THE DISC.",
            "CHECK: TURNED BY THE SHAFT, THE DISC RUNS ONE FULL TURN WITH NO TIGHT "
            "SPOT.",
            reducer_dial_check("SHAFT"),
            "LIFT OFF THE SHAFT, THE RING, THE CLUSTER AND THE BUSHING.",
            # Confirm neither bore shifted during the trial: S at DRO zero and N at the
            # current table setting (DETAIL K or after a trial move, #3539).
            f"CHECK: RE-INDICATED PER {s('arm-plate-located', 2)}, "
            "PIN BORE S READS TRUE AT THE DRO'S ZERO AND "
            f"KNOB BORE {KNOB_BORE_LETTER} AT THE TABLE'S SETTING.",
            f"IF NOT, REPEAT FROM {s('arm-plate-located', 2)}.",
            # Owner ruling 2026-11-24 (audit part 2 C1): trial may move the table within
            # limits (+0.002/-0.001 in of DETAIL K; whole DRO counts in
            # pd_paper_drive_knob_setting_spec) before blaming parts. Mid-band aim
            # leaves no away move, so tight/no-shake meshes go straight to inspection.
            # Renew the arm only if all gears and running fits are in print; new disc,
            # sleeve, or shaft retries from DETAIL K's nominal table setting (#3539).
            f"IF {s('arm-plate-located', 12)} AND {s('arm-plate-located', 13)} "
            f"PASSED, GO TO STEP {steps.step_number('arm-plate-fitted')}.",
            (
                f"IF ONLY {s('arm-plate-located', 13)} FAILED, ON SHAKE OVER "
                f"{steps.inch_text(REDUCER_SHAKE_MAX_MM, 3)}, AT {KNOB_SETTING_VIEW_NAME}'S "
                f"SETTING, MOVE THE TABLE TOWARD S BY THE TRIAL MOVE "
                f"{row_cite('trial-move')}, THEN FROM {s('arm-plate-located', 5)}."
                if KNOB_TRIAL_AWAY_MOVE_TEXT is None
                # 'No shake' fails the dial check low and moves away from S
                # like a tight spot.
                else f"IF {s('arm-plate-located', 12)} OR {s('arm-plate-located', 13)} "
                f"ALONE FAILED AT {KNOB_SETTING_VIEW_NAME}'S SETTING, MOVE THE TABLE "
                f"BY THE TRIAL MOVE {row_cite('trial-move')}, AWAY FROM S FOR A TIGHT "
                "SPOT OR NO SHAKE, "
                f"TOWARD S FOR SHAKE OVER {steps.inch_text(REDUCER_SHAKE_MAX_MM, 3)}, "
                f"THEN FROM {s('arm-plate-located', 5)}."
            ),
            f"IF NOT, INSPECT THE {n['pd-transgear-knob-shaft']} PINION, "
            f"{n['pd-rack-pinion']} DISC, {n['pd-transgear-knob-shaft']} JOURNAL AND "
            f"{bush} AND {n['pd-transgear-feed-pinion']} "
            "BORES TO THEIR SHEETS.",
        ),
        # Part renewals for trial-mesh failures (owner ruling 2026-11-28, #3558);
        # every branch returns to arm-plate-located or rebuilds cleanly.
        "trial-mesh-parts-renewed": (
            # The bush is pressed for good, so a bore found outside renews it
            # with its plate, made again as before (#2425).
            f"REPLACE A {bush} BUSH FOUND OUTSIDE WITH A NEW BUSH AND "
            f"{n['pd-transgear-arm-plate']} PLATE PER {bush_made} AND REPEAT FROM "
            f"{s('arm-plate-located', 0)}.",
            # #3106: the sub-steps by letter; 8A-8B press the hub's pin, which
            # stays in.
            "REPLACE A DISC FOUND OUTSIDE THROUGH "
            f"{s('disc-cluster-assembled', 2)}-{s('disc-taps-transferred', 17)} ON THE "
            f"SAME HUB, ITS {hub_pin} PIN RIDING THE FLAT, AND REPEAT FROM "
            f"{s('arm-plate-located', 4)}.",
            # Slacken disc screws before re-centring the disc on the replacement sleeve.
            f"FOR A {n['pd-transgear-feed-pinion']} FOUND OUTSIDE, SLIDE THE HUB AND "
            "DISC OFF IT AS ONE, THE PIN RIDING THE FLAT, THE DISC SCREWS SLACKENED.",
            "FOR IT, REPEAT "
            f"{s('disc-cluster-assembled', 3)}-{s('disc-cluster-assembled', 4)}, "
            f"{s('disc-taps-transferred', 0)}-"
            f"{s('disc-taps-transferred', 2)}, {s('disc-taps-transferred', 9)} AND "
            f"{s('disc-taps-transferred', 12)}-{s('disc-taps-transferred', 17)} ON A NEW "
            "ONE.",
            f"FOR IT, REPEAT FROM {s('arm-plate-located', 4)}.",
            f"REPLACE A {n['pd-transgear-knob-shaft']} FOUND OUTSIDE AND REPEAT FROM "
            f"{s('arm-plate-located', 4)}.",
            "IF ALL ARE INSIDE, UNCLAMP AND REPEAT FROM STEP "
            f"{steps.step_number('latch-pin-pressed')} WITH A NEW "
            f"{n['pd-transgear-arm']} ARM, {n['pd-transgear-pin']} PIN AND "
            f"{n['pd-vn-transgear-latch-pin']} DOWEL, THE BUSHED PLATE KEPT, SKIPPING "
            f"{bush_made}.",
        ),
        # The located step's trial and its remedies are steps of their own, so
        # the match-drill, the parting, the final reams and the dowel press
        # open the fitted step.
        "arm-plate-fitted": (
            # Front up, the drill enters the arm, at its own pattern from S
            # (pd_transgear_arm_plate_geometry: the matched pilots go through
            # at the arm's pattern).
            f"MATCH-DRILL 2 {PLATE_DOWEL_PILOT_TEXT} PILOTS THROUGH THE ARM AND "
            f"THE PLATE AT {n['pd-transgear-arm']}'S 2 LOCATING-HOLE PLACES.",
            "UNCLAMP THE ARM AND THE PLATE.",
            "LIFT THE PLATE OFF THE ARM.",
            f"REAM THE ARM'S 2 HOLES TO {n['pd-transgear-arm']} (PRESS).",
            f"REAM THE PLATE'S 2 HOLES TO {n['pd-transgear-arm-plate']} (SLIP).",
            f"PRESS {TRANSGEAR_QUANTITIES['pd-vn-transgear-arm-plate-locating-pin']} "
            f"{n['pd-vn-transgear-arm-plate-locating-pin']} DOWELS INTO THE ARM "
            "FROM THE REAR, "
            f"{steps.inch_window(plate_locating_interface.PROUD_LIMITS_MM, 3, ' TO ')} "
            f"PROUD, CALIPER DEPTH ROD {detail_cite('arm-plate-fitted')}.",
            # Arm already carries DETAIL K jig-boring, so a hand-slid locating dowel is
            # bonded with LOCTITE 638 (owner ruling 2026-11-20 (Pedro), #2497; exception
            # PD-00-press-salvage), re-checked after cure, and renewed via 15D if loose.
            "IF A DOWEL SLIDES IN BY HAND, PULL IT.",
            "FOR IT, DEGREASE THE DOWEL AND ITS HOLE.",
            "FOR IT, COAT THE DOWEL, NOT THE HOLE, WITH LOCTITE 638.",
            f"FOR IT, AT ONCE PRESS THE DOWEL BACK TO {s('arm-plate-fitted', 5)}'S PROUD.",
            f"FOR IT, LET THE BOND CURE {PIN_BOND_CURE_H} H.",
            # State the cure wait explicitly before 14P refits the plate (delegated
            # ruling 2026-11-26 (Main), #2144/#3646).
            f"CHECK, CURED {PIN_BOND_CURE_H} H: A BONDED DOWEL, PUSHED, STILL READS AS "
            f"{s('arm-plate-fitted', 5)}.",
            f"IF IT MOVES OR READS OUTSIDE, RENEW AS {s('arm-plate-screws-cut', 3)}.",
            "FIT THE PLATE BACK ON ITS DOWELS.",
            "MATCH-MARK ARM AND PLATE.",
            # Delegated ruling 2026-11-07 (Main, L1): the plate's screw holes
            # are the master for the arm's 8-32 taps.
            f"WITH {n['pd-transgear-arm-plate']} DOWELED TO {n['pd-transgear-arm']}, "
            f"SPOT THROUGH {n['pd-transgear-arm-plate']}'S {ARM_PLATE_SCREW_HOLE_TEXT} "
            f"SCREW HOLES WITH A {ARM_PLATE_SPOT_DRILL_TEXT} DRILL.",
            "REMOVE THE PLATE.",
            f"DRILL EACH SPOT {TAP_8_32_DRILL_TEXT} THRU {n['pd-transgear-arm']}.",
            # The title block's edge break (.010 max) breaks the tap mouths.
            "TAP EACH HOLE #8-32 UNC THRU.",
            f"FIT THE {n['pd-transgear-arm-plate']} PLATE ON ITS DOWELS, "
            "MATCH MARKS TOGETHER.",
            # Snug both screws, then tighten in turn.
            f"FIT {TRANSGEAR_QUANTITIES['pd-vn-transgear-arm-plate-screw']} "
            f"{n['pd-vn-transgear-arm-plate-screw']} SCREWS IN THE ARM'S THROUGH "
            "TAPS, BOTH SNUG.",
            "TIGHTEN BOTH SCREWS IN TURN.",
            "CHECK, AFTER EVERY REFIT: PUSHED AND ROCKED BY HAND, THE PLATE HAS "
            "NO SHAKE ON THE DOWELS AND NO DAYLIGHT UNDER IT.",
            "IF IT SHAKES OR SHOWS DAYLIGHT, CLEAN AND DEBURR THE FACES AND "
            f"DOWELS AND REPEAT {s('arm-plate-fitted', 19)}-{s('arm-plate-fitted', 22)}.",
        ),
        # Doweled mesh re-check opens this step to fit arm-plate-fitted's budget.
        "arm-plate-screws-cut": (
            # Re-check the doweled set before irreversible bonds or hook drilling; uncut
            # plate screws clear the disc
            # (test_the_trial_stack_goes_together_at_the_located_step).
            f"REPEAT {s('arm-plate-located', 10)}-{s('arm-plate-located', 11)} WITH "
            "THE ARM CLAMPED FRONT UP ON THE SAME PARALLELS ON THE MILL TABLE.",
            f"CHECK: AS {s('arm-plate-located', 12)} AND {s('arm-plate-located', 13)}, "
            "A DIAL INDICATOR ON A MAGNETIC BASE.",
            # Clean drilling chips and re-check once before scrapping the doweled set.
            "IF A CHECK FAILS, CLEAN THE TEETH AND SEATS AND REPEAT "
            f"{s('arm-plate-screws-cut', 0)}-{s('arm-plate-screws-cut', 1)}.",
            # Failing again after the clean, the dowels have not held.
            "IF A CHECK STILL FAILS, "
            f"REPEAT FROM STEP {steps.step_number('latch-pin-pressed')}, THE SCREWS "
            f"REUSED, WITH A NEW {n['pd-transgear-arm']} ARM, "
            f"{n['pd-transgear-arm-plate']} PLATE, {bush} "
            f"BUSH, {n['pd-transgear-pin']} PIN, {n['pd-vn-transgear-latch-pin']} DOWEL "
            f"AND {TRANSGEAR_QUANTITIES['pd-vn-transgear-arm-plate-locating-pin']} "
            f"{n['pd-vn-transgear-arm-plate-locating-pin']} DOWELS.",
            "LIFT OFF THE SHAFT, THE RING, THE CLUSTER AND THE BUSHING.",
            f"REMOVE BOTH {n['pd-vn-transgear-arm-plate-screw']} SCREWS.",
            "CUT EACH TIP FLUSH TO "
            f"{steps.inch_text(joints.PLATE_SCREW_CUT_PROUD_MAX, 3)} PROUD OF THE "
            f"ARM {row_cite('plate-screw-tips')}.",
            # Title-block edge break applies (fit audit part 2, B2): worst thread
            # engagement stays 1.91D (> 1.5D, transgear_hanger_joints).
            "BREAK THE CUT EDGE.",
            "REFIT THE SAME SCREWS IN THE SAME HOLES, TIGHT.",
            # Keep check and remedy in separate sub-steps.
            "CHECK: ROCKED BY HAND, THE PLATE HAS NO SHAKE AND NO DAYLIGHT.",
            f"IF IT SHAKES OR SHOWS DAYLIGHT, DO {s('arm-plate-fitted', 23)} AND "
            f"REPEAT {s('arm-plate-screws-cut', 9)}.",
            # Face pivot screw tip bare before spacer bonding makes it captive (#2430);
            # seats identically bare because the spacer is flush with the shoulder end.
            f"FACE THE {n['pd-vn-transgear-pivot-screw']} SCREW'S TIP UNTIL, SEATED "
            f"BARE IN THE {n['pd-support-bar']} BAR'S TAP, IT STANDS "
            f"{steps.inch_window(pivot_screw.TIP_RECESS, 3, ' TO ')} BELOW THE BAR'S "
            f"FRONT FACE, CALIPER DEPTH ROD {row_cite('pivot-tip')}.",
        ),
        # Spacer is bonded to the shoulder with LOCTITE 638 (owner ruling 2026-11-24,
        # fit audit Q6), cured clamped on a flat plate so its face matches the
        # shoulder end; screw is unlocked (owner ruling U-MHA-PD-VN-57-no-lock, #1194).
        "hanger-pivoted": (
            f"FIT THE {n['pd-vn-transgear-pivot-spring']} SPRING ON ITS SHOULDER, FROM "
            "THE REAR.",
            # Paste wax (named in full for the tool scan, #3487) keeps LOCTITE out of
            # the arm bore and bearing face.
            "COAT THE ARM'S BORE AND FRONT FACE WITH PASTE WAX.",
            "FIT THE ARM ON THE SHOULDER FROM THE REAR.",
            # Dry trial verifies combined screw shoulder-end and spacer squareness
            # (PIVOT_SHOULDER_END_SQUARENESS_ALLOWED, #3487). Plate uses polyethylene
            # film (not wax) because the shoulder end is the unlocked screw's only seat.
            f"CHECK, DRY: THE {n['pd-transgear-pivot-spacer']} SPACER, AS MADE, ON "
            "THE SHOULDER, SCREW HELD DOWN ON A FLAT PLATE COVERED WITH "
            f"POLYETHYLENE FILM, WHOSE HOLE CLEARS THE {pivot_screw.THREAD} THREAD, "
            f"NOT THE \u00d8{steps.inch_text(pivot_screw.SHOULDER_DIA, 4)} SHOULDER: "
            "THE SPACER SHOWS NO DAYLIGHT ON THE PLATE AND THE ARM SWINGS FREELY.",
            # Lift spacer off by hand after dry trial; a failure renews both screw and
            # spacer (trial cannot isolate which is out of square, #3558).
            "LIFT THE SPACER OFF THE SHOULDER.",
            f"IF {s('hanger-pivoted', 3)} FAILED, GO TO STEP "
            f"{steps.step_number('hanger-pivot-renewed')}.",
            # Coat spacer bore (not shoulder) so assembly pushes excess compound forward
            # away from the arm to be wiped clean; cure before seating screw.
            "DEGREASE THE SPACER'S BORE AND THE SHOULDER BELOW THE ARM.",
            "COAT THE SPACER'S BORE WITH LOCTITE 638, NOT THE SHOULDER.",
            "PUSH THE SPACER ON THE SHOULDER UNTIL ITS FRONT FACE IS FLUSH WITH "
            "THE SHOULDER'S END.",
            "WIPE THE SPACER'S FRONT FACE CLEAN.",
            "AT ONCE, CLAMP THE SCREW DOWN, THE SHOULDER'S END AND THE SPACER BOTH "
            f"ON THE PLATE OF {s('hanger-pivoted', 3)}.",
            f"WHEN THE BOND HAS CURED {PIVOT_SPACER_BOND_CURE_H} H, SEAT THE SCREW, "
            f"ITS SHOULDER TIGHT ON THE BAR'S BACK FACE ({PIVOT_VIEW_REF}).",
            "CHECK: NO DAYLIGHT BETWEEN THE SPACER AND THE BAR'S BACK FACE.",
            # Hand-torque check confirms shoulder preload (unlocked screw's retention).
            "CHECK: A HEX KEY BY HAND DOES NOT LOOSEN THE SCREW.",
            "CHECK: RAISED AND RELEASED, THE ARM FALLS FREELY.",
            "IF ALL THREE CHECKS PASS, GO TO STEP "
            f"{steps.step_number('disc-screws-cut')}.",
            # Arm is captive between screw head and bonded spacer; remove screw first.
            pivot_unscrewed[0],
            pivot_unscrewed[1],
            "FLUSH OIL INTO THE ARM'S BORE, WORKING THE ARM ON THE SHOULDER.",
            "CLEAN AND DEBURR THE SPACER END, BAR BACK FACE AND TAP MOUTH.",
            # One clean-and-reseat retry (#3107); a second failure leaves screw and arm
            # off for the renewal step below.
            f"REPEAT {s('hanger-pivoted', 11)}-{s('hanger-pivoted', 17)} ONCE.",
        ),
        # Pivot renewal (owner ruling 2026-11-28, #3558); every branch rebuilds.
        "hanger-pivot-renewed": (
            # Free captive arm by pressing the screw out of any bonded spacer on the
            # arbor press (LOCTITE 638 shears at ~199 N, SPACER_BOND_SHEAR_N; avoids
            # heat near arm bonds; delegated ruling 2026-11-24 (Main), D10/Q7a option
            # B, #2144). Dry trial failures skip the press (#3558). Screw head sits in
            # the press plate slot.
            "IF NOT YET RENEWED, PRESS ANY BONDED SPACER OFF THE SCREW ON THE "
            "ARBOR PRESS, ARM REAR FACE DOWN.",
            f"IF NOT YET RENEWED, REPEAT FROM {s('arm-plate-screws-cut', 11)} WITH A NEW "
            f"{n['pd-vn-transgear-pivot-screw']} SCREW AND "
            f"{n['pd-transgear-pivot-spacer']} SPACER.",
            f"IF ALREADY RENEWED, INSPECT THE {n['pd-support-bar']} BAR'S "
            f"TAP AND BACK FACE AND THE {n['pd-transgear-arm']} ARM'S BORE "
            "TO THEIR SHEETS.",
            # A new bar rebuilds the whole paper drive, renewing an out-of-spec arm too.
            f"FOR A BAR FOUND OUTSIDE, MAKE A NEW {n['pd-support-bar']} BAR AND "
            f"REBUILD FROM STEP {steps.step_number('bar-clamped')}, WITH "
            f"{s('hanger-pivot-renewed', 4)}'S PARTS IF THE ARM IS ALSO OUTSIDE.",
            # The dowels' rebuild set (arm-plate-fitted's last check) plus the
            # pivot's own parts, cited by letter (the step-line budget).
            "FOR AN ARM FOUND OUTSIDE OR ALL INSIDE, REPEAT FROM STEP "
            f"{steps.step_number('latch-pin-pressed')} WITH "
            f"{s('arm-plate-screws-cut', 3)}'S NEW PARTS AND A NEW "
            f"{n['pd-transgear-pivot-spacer']} SPACER, "
            f"{TRANSGEAR_QUANTITIES['pd-vn-transgear-arm-plate-screw']} "
            f"{n['pd-vn-transgear-arm-plate-screw']} SCREWS AND "
            f"{n['pd-vn-transgear-pivot-screw']} SCREW.",
        ),
        "disc-cluster-assembled": (
            f"PRESS THE {hub_pin} PIN INTO THE {n['pd-transgear-disc-hub']} HUB'S "
            "REAMED CROSS HOLE FROM ITS REAMED END UNTIL IT STOPS.",
            _press_remedy(
                "PIN", f"{n['pd-transgear-disc-hub']} HUB", "disc-cluster-assembled"
            ),
            f"FIT THE {n['pd-rack-pinion']} DISC ON THE HUB'S SPIGOT.",
            f"SLIDE THE HUB'S BORE ON THE {n['pd-transgear-feed-pinion']} BOSS FROM "
            "THE NOSE, THE PIN OVER THE FLAT, SPIGOT TO THE "
            f"{n['pd-transgear-feed-pinion']} STEP FACE.",
            "CHECK: TURNED EACH WAY, THE HUB DRIVES THE SLEEVE BY THE PIN.",
        ),
        "disc-taps-transferred": (
            # Stub mandrel turned in place (#2418) avoids a fragile Ø1/8 mandrel
            # between centres and runs true to the spindle; keep chucked through
            # re-check. Sleeve rear face bears on shoulder, tailstock in front bore.
            "TURN A STUB MANDREL IN PLACE IN THE LATHE CHUCK TO A SLIDING FIT IN "
            f"THE {n['pd-transgear-feed-pinion']} BORE, WITH A FACED SHOULDER.",
            f"MOUNT THE {n['pd-transgear-feed-pinion']} SLEEVE, HUB AND DISC ON THE "
            "MANDREL, THE SLEEVE'S REAR FACE ON ITS SHOULDER, THE TAILSTOCK CENTRE "
            "IN ITS FRONT BORE MOUTH.",
            # #2665: centred on the O.D., cut on the teeth's arbor; the
            # tooth spaces are sampled at the re-check.
            f"WITH A DIAL INDICATOR ON THE {n['pd-rack-pinion']} DISC'S O.D. "
            f"{row_cite('disc-tir')}, TAP THE DISC CENTRAL UNTIL THE O.D. READS {tir} "
            "TIR MAX.",
            # The flange holes are off the axis, so the spots are taken off the
            # lathe; the trued disc is clamped to the flange first, or the
            # spigot's centring clearance lets it shift before it is spotted
            # (#2418).
            "CLAMP THE DISC TO THE HUB FLANGE WITH 2 TOOLMAKER'S CLAMPS BETWEEN "
            "ITS HOLES.",
            "BACK OFF THE TAILSTOCK.",
            "SLIDE THE SLEEVE, HUB AND DISC OFF THE MANDREL, LEAVING THE MANDREL IN "
            "THE CHUCK.",
            f"SPOT-DRILL THE DISC THROUGH THE {hub_geometry.SCREW_COUNT} HUB FLANGE "
            "HOLES.",
            f"DRILL EACH SPOT {TAP_0_80_DRILL_TEXT} THRU THE DISC.",
            f"TAP EACH HOLE {disc_screw.THREAD} THRU.",
            f"FIX THE DISC WITH {hub_geometry.SCREW_COUNT} "
            f"{n[explode.DISC_SCREW]} SCREWS.",
            "REMOVE THE CLAMPS.",
            "REFIT THE SLEEVE, HUB AND DISC ON MANDREL AND TAILSTOCK AS "
            f"{s('disc-taps-transferred', 1)}.",
            f"CHECK {row_cite('disc-tir')}: A "
            f"\u00d8{steps.inch_text(disc.TOOTH_SPACE_GAUGE_PIN_DIA_MM, 3)} GAUGE PIN "
            f"IN {DISC_TIR_SAMPLE_SPACES} SPACES, EVERY {DISC_TIR_SAMPLE_STRIDES[0]}TH "
            f"OR {DISC_TIR_SAMPLE_STRIDES[1]}TH, READS {tir} TIR MAX.",
            # Re-centre using the gauge-pin tooth-space readings from the check above.
            "IF NOT, SLACKEN THE SCREWS.",
            f"TAP THE DISC CENTRAL BY {s('disc-taps-transferred', 12)}'S GAUGE-PIN READINGS "
            f"AND REPEAT {s('disc-taps-transferred', 9)} AND "
            f"{s('disc-taps-transferred', 12)}.",
            # Bench acceptance for disc-hub shear clamp (joint_retention
            # 'pd-paper-drive/disc-screws', exception PD-00-disc-hub-shear-clamp).
            "CHECK: WITH THE SLEEVE HELD, FIRM HAND TORQUE AT THE DISC RIM DOES "
            "NOT TURN THE DISC ON THE HUB.",
            f"IF IT TURNS, FIT NEW {n[explode.DISC_SCREW]}, REPEAT "
            f"{s('disc-taps-transferred', 12)}-{s('disc-taps-transferred', 15)}.",
            "MATCH-MARK DISC AND HUB.",
        ),
        # The tips are dressed flush and accepted by a straightedge lying flat
        # (DISC_SCREW_TIP_TEXT; drawing-guidelines rule 4; fit audit part 2, B3).
        "disc-screws-cut": (
            f"DRESS EACH {n[explode.DISC_SCREW]} TIP FLUSH WITH THE DISC REAR FACE "
            f"{row_cite('disc-screw-tips')}.",
        ),
        "oil-hole-drilled": (
            f"DRILL THE \u00d8{steps.inch_text(hub.OIL_HOLE_DIA, hub.OIL_HOLE_PLACES)} "
            "OIL HOLE CENTRED ON THE HUB BODY, THROUGH HUB AND SLEEVE IN ONE "
            f"SETUP, AS {n['pd-transgear-disc-hub']} SHOWS.",
        ),
        "disc-cluster-hung": (
            "OIL THE PIN WITH LIGHT MACHINE OIL.",
            f"FIT THE {n['pd-transgear-rear-bushing']} BUSHING ON THE PIN.",
            f"FIT THE {n['pd-transgear-feed-pinion']} SLEEVE, HUB AND DISC ON IT, "
            f"ON THE PIN, {FEED_PINION} REARWARD.",
            f"FIT THE {n['pd-transgear-front-bushing']} BUSHING ON THE SLEEVE'S "
            "FRONT END, "
            f"TRAPPING THE {n['pd-transgear-disc-hub']} HUB AND THE DISC.",
            f"PUSH THE {n['pd-vn-transgear-retaining-ring']} RING SIDEWAYS INTO THE "
            "PIN GROOVE, SEATED ON THE GROOVE'S FRONT WALL.",
        ),
        "disc-cluster-shimmed": (
            f"PUSH THE {n['pd-transgear-feed-pinion']} SLEEVE REARWARD, THE "
            f"{n['pd-vn-transgear-retaining-ring']} "
            "RING ON ITS GROOVE'S FRONT WALL.",
            f"READ THE GAP BETWEEN THE {n['pd-transgear-front-bushing']} BUSHING AND "
            f"THE {n['pd-vn-transgear-retaining-ring']} RING WITH FEELERS "
            f"(WITH NO SHIMS IT READS {bare_gap}).",
            # Shims sit under the rear bushing, so the stack comes off to adjust them.
            # Bare stack is never below UNSHIMMED_FLOAT_RANGE, so an under reading
            # always has a shim to remove. Bare range and shim thickness print inline
            # to show that 0..SHIM_COUNT_RANGE[1] shims cover every stack.
            f"CHECK: THE GAP READS {CLUSTER_FLOAT_VIEW_NAME} (SHEET {float_sheet}).",
            f"IF THE GAP READS {CLUSTER_FLOAT_VIEW_NAME}, GO TO STEP "
            f"{steps.step_number('disc-cluster-shimmed') + 1}.",
            "IF NOT, REMOVE THE RING, THE "
            f"{n['pd-transgear-front-bushing']} BUSHING, THE SLEEVE WITH HUB AND DISC, "
            f"AND THE {n['pd-transgear-rear-bushing']} BUSHING.",
            # #3106: the count is stated; to the nearest shim the gap lands
            # within half a shim of the middle, inside DETAIL E's window
            # (asserted where shim_target is set).
            f"IF IT READ OVER, ADD {shim_thickness} {n['pd-vn-transgear-cluster-shim']} "
            f"SHIMS AT THE ARM FACE, ONE PER {shim_thickness} OVER {shim_target} TO THE "
            f"NEAREST, UP TO {cluster_fit.SHIM_COUNT_RANGE[1]} IN ALL.",
            "IF IT READ UNDER, TAKE ONE SHIM OFF.",
            f"REFIT PER {s('disc-cluster-hung', 1)}-{s('disc-cluster-hung', 4)}.",
            f"REPEAT FROM {s('disc-cluster-shimmed', 0)}.",
        ),
        "collar-pins-pressed": (
            f"PRESS {TRANSGEAR_QUANTITIES['pd-vn-transgear-knob-drive-pin']} "
            f"{n['pd-vn-transgear-knob-drive-pin']} DOWELS INTO THE "
            f"{n['pd-transgear-drive-collar']} COLLAR TO A STOP, {drive_window} "
            f"PROUD OF ITS FRONT {detail_cite('collar-pins-pressed')}.",
            # Collar pin holes are reamed to the bought dowels (MHA-PD-22 N-01/N-02),
            # so a hand-slid dowel renews the collar (#3485). Drive-pin offsets are REF
            # on MHA-PD-22, accepted by this 3-wheel drop trial (owner ruling
            # 2026-11-24, fit audit Q8); a binding wheel is renewed. Every collar
            # renewal runs through the last five sub-steps to refit or renew MHA-PD-08
            # core and D-flat to the new collar's bore and flat pin (#3485).
            "IF A DOWEL SLIDES IN BY HAND, RENEW THE COLLAR PER "
            f"{s('collar-pins-pressed', 7)}-{s('collar-pins-pressed', 11)}.",
            # Flat pin is pressed on the collar's own traveler so MHA-PD-08's D-flat can
            # be milled to it before arm-plate-located (#3485); verify the joint here.
            f"CHECK: THE {n['pd-vn-transgear-collar-flat-pin']} PIN, PRESSED IN AS "
            f"EVERY {n['pd-transgear-drive-collar']} COLLAR IS MADE, STANDS ON THE "
            "BOTTOM OF ITS REAR BLIND HOLE AND DOES NOT MOVE BY HAND; "
            "COLLAR AND PIN ARE ONE PERMANENT UNIT.",
            "IF THE PIN MOVES, RENEW THE COLLAR PER "
            f"{s('collar-pins-pressed', 7)}-{s('collar-pins-pressed', 11)}.",
            f"CHECK: EACH OF THE {len(sprocket.CONFIGS)} "
            f"{n['pd-transgear-removable']} WHEELS DROPS ON THE COLLAR'S DOWELS "
            "FREELY AND LIFTS OFF.",
            "IF ONE WHEEL BINDS, RENEW IT.",
            "IF NO WHEEL BINDS, GO TO STEP "
            f"{steps.step_number('collar-pins-pressed') + 1}.",
            "ALL WHEELS BINDING, OR A COLLAR SENT HERE FOR RENEWAL: MAKE A NEW "
            f"{n['pd-transgear-drive-collar']} COLLAR.",
            f"CHECK: THE NEW COLLAR SLIDES ON THE {n['pd-transgear-knob-shaft']} "
            "SHAFT'S CORE BY HAND WITH NO SHAKE, ITS PIN ON THE D-FLAT.",
            "IF IT BINDS, CUT THE SHAFT'S CORE AND D-FLAT TO THE NEW COLLAR PER "
            f"{n['pd-transgear-knob-shaft']}.",
            f"IF IT SHAKES, MAKE A NEW {n['pd-transgear-knob-shaft']} SHAFT TO THE "
            "NEW COLLAR.",
            f"REPEAT FROM {s('collar-pins-pressed', 0)} WITH THE NEW COLLAR.",
        ),
        "pilot-faced-to-fit": (
            f"FACE THE {n['pd-transgear-drive-collar']} COLLAR'S FRONT PILOT "
            f"{collar.PILOT_PROUD_TEXT} PROUD OF EACH "
            f"{n['pd-transgear-removable']} WHEEL LAID FLAT ON THE PINS, READ WITH "
            f"A STRAIGHTEDGE AND FEELERS {row_cite('collar-pilot')}.",
            "IF FACED BELOW THE WINDOW, RENEW THE COLLAR PER "
            f"{s('collar-pins-pressed', 7)}-{s('collar-pins-pressed', 11)}.",
        ),
        # Knob end float (#2425, owner ruling 2026-11-20): read journal stand-out
        # with shaft rearward, face cup front to pilot depth = stand-out - END_FLOAT,
        # bond with LOCTITE 641 (on journal, not blind pilot, clear of bush), seat
        # screw, and cure before loading.
        "knob-stack-fitted": (
            f"PASS THE {n['pd-transgear-knob-shaft']} SHAFT THROUGH THE LOOSE "
            f"{n['pd-transgear-knob-thrust-ring']} RING INTO THE {bush} BUSH'S BORE "
            "FROM THE FRONT.",
            f"PUSH THE SHAFT REARWARD, THE {teeth} ON THE RING, THE RING ON THE "
            "BUSH'S HUB FACE.",
            "READ THE JOURNAL'S STAND-OUT BEHIND THE BUSH'S REAR FACE, CALIPER DEPTH "
            "ROD.",
            f"FACE THE {n['pd-transgear-knob-cup']} CUP'S FRONT UNTIL ITS PILOT DEPTH "
            f"READS {steps.inch_text(knob_shaft.END_FLOAT, 3)} LESS THAN "
            f"{s('knob-stack-fitted', 2)}'S STAND-OUT {row_cite('cup-set')}.",
            "IF THE PILOT ENDS SHALLOWER, MAKE A NEW CUP AND REPEAT "
            f"{s('knob-stack-fitted', 3)}.",
            # Dry trial catches a mis-faced cup before bonding (delegated ruling
            # 2026-11-26 (Main), #2144, fit audit part 2 B6). Window stays .006 to .010
            # (#2425, 2026-11-20): under-gap re-faces, over-gap renews the cup.
            f"CHECK, DRY: THE CUP'S PILOT ON THE JOURNAL END, THE "
            f"{n['pd-vn-transgear-knob-cup-screw']} SCREW SEATED, SHAFT REARWARD AS "
            f"{s('knob-stack-fitted', 1)}: THE GAP BETWEEN THE CUP'S FRONT AND THE "
            f"BUSH'S REAR FACE READS {knob_window} ON FEELERS "
            f"{row_cite('knob-end-float')}.",
            "REMOVE THE SCREW AND THE CUP.",
            f"IF {s('knob-stack-fitted', 5)} FAILED, REPEAT {s('knob-stack-fitted', 3)}-"
            f"{s('knob-stack-fitted', 6)} UNTIL {s('knob-stack-fitted', 5)} PASSES, ON A "
            f"NEW {n['pd-transgear-knob-cup']} CUP WHENEVER THE GAP READS OVER "
            f"{steps.inch_text(KNOB_END_FLOAT_RANGE[1], 3)}.",
            "DEGREASE THE CUP'S PILOT, THE JOURNAL'S STAND-OUT AND REAR TAP, AND THE "
            f"{n['pd-vn-transgear-knob-cup-screw']} SCREW.",
            "COAT THE JOURNAL'S REAR END WITH LOCTITE 641, NOT THE CUP'S BLIND "
            "PILOT, KEEPING IT OFF THE JOURNAL IN THE BUSH.",
            "AT ONCE, FIT THE CUP'S PILOT ON THE JOURNAL END.",
            f"SEAT THE {n['pd-vn-transgear-knob-cup-screw']} SCREW THROUGH THE CUP "
            "INTO THE JOURNAL'S TAP, ITS HEAD TIGHT IN THE CUP'S COUNTERBORE.",
            "WIPE THE SQUEEZE-OUT OFF THE CUP'S FRONT, CLEAR OF THE BUSH.",
            f"CURE THE BOND {KNOB_CUP_BOND_CURE_H} H BEFORE THE KNOB IS TURNED, "
            "LOADED OR OILED.",
            f"CHECK: SHAFT REARWARD AS {s('knob-stack-fitted', 1)}, THE "
            f"{s('knob-stack-fitted', 5)} GAP READS {knob_window} ON FEELERS "
            f"{row_cite('knob-end-float')}.",
            "CHECK: SHAFT HELD, THE CUP DOES NOT TURN OR SLIDE ON THE JOURNAL BY HAND.",
            f"IF BOTH CHECKS PASS, SKIP {s('knob-stack-fitted', 17)}-"
            f"{s('knob-stack-fitted', 20)}.",
            knob_cup_off[0],
            knob_cup_off[1],
            "CLEAN THE COMPOUND OFF THE JOURNAL END AND OUT OF ITS TAP.",
            f"REPEAT FROM {s('knob-stack-fitted', 2)} WITH A NEW CUP AND "
            f"{n['pd-vn-transgear-knob-cup-screw']} SCREW.",
            f"SLIDE THE {n['pd-transgear-drive-collar']} COLLAR ON THE "
            f"{n['pd-transgear-knob-shaft']} SHAFT, ITS PIN ON THE D-FLAT, ITS DOWELS "
            "FORWARD, NOT YET FIXED TO THE SHAFT.",
            "TURN THE KNOB ONLY BY THE COLLAR UNTIL STEP "
            f"{steps.step_number('chain-closed')}; FROM THEN ON, TURN THE CRANK.",
        ),
        "latch-hook-fitted": (
            f"CLAMP THE {n['pd-latch-hook']} HOOK'S BASE TO THE "
            f"{n['pd-support-bar']} BAR'S BACK FACE, ITS 2 SCREW HOLES ON THE "
            f"HOOK-TAP CENTRES LAID OUT PER {n['pd-support-bar']}, ARM HANGING "
            "DOWN.",
            "TRANSFER-PUNCH THE BAR THROUGH THE HOOK'S 2 "
            f"\u00d8{steps.inch_text(hook_geometry.SCREW_HOLE_DIA, 3)} HOLES.",
            "REMOVE THE HOOK.",
            f"DRILL EACH SPOT {TAP_4_40_DRILL_TEXT} THRU.",
            "TAP EACH HOLE #4-40 UNC-2B THRU.",
            f"SCREW THE HOOK ON WITH "
            f"{TRANSGEAR_QUANTITIES['sh-vn-fillister-screw-90280a108']} "
            f"{n['sh-vn-fillister-screw-90280a108']} SCREWS; ITS PIN HOLE IS NOT "
            "YET DRILLED.",
            "CHECK: BOTH SCREWS ENTER BY HAND.",
            "IF ONE BINDS, RUN THE TAP THROUGH AGAIN.",
            "CHECK: THE HOOK BASE SEATS FLAT ON THE BAR.",
            "IF IT ROCKS, DEBURR THE TAP MOUTHS AND THE BASE.",
        ),
        # Owner direction 2026-11-11 (#2416): set feed mesh by feel (fully engaged,
        # no bind), easing down at any tight spot until teeth just turn free; no-skip
        # check verifies engagement before drilling the hook. Design proof stays in
        # paper_drive_rack_setup / steps.FEED_LOOSEST_MESH.
        "hanger-meshed": (
            f"SWING THE ARM UP UNTIL THE {n['pd-transgear-feed-pinion']} TEETH ARE "
            f"FULLY ENGAGED IN THE {n['pd-feed-rack']} RACK WITHOUT BINDING.",
            "CLAMP THE ARM TO THE BAR.",
            "RUN THE PLATEN THROUGH THE ENGAGED FEED, "
            f"{engaged_feed_text(operating_domain)}, STOPPING SHORT OF BOTH ENDS "
            f"{row_cite('engaged-feed')}.",
            "CHECK: NO TIGHT SPOT.",
            "IF IT HAS A TIGHT SPOT, STOP THE PLATEN AT IT.",
            "WITH THE PLATEN AT THE TIGHT SPOT, UNCLAMP THE ARM.",
            "WITH THE ARM UNCLAMPED, EASE IT DOWN UNTIL THE TEETH JUST TURN FREE "
            "AT THE TIGHT SPOT.",
            f"AFTER EASING, REPEAT {s('hanger-meshed', 1)}-{s('hanger-meshed', 6)} "
            "UNTIL THE RUN HAS NO TIGHT SPOT.",
            "CHECK: KNOB HELD, PUSHED FIRMLY BY HAND EACH WAY AT BOTH ENDS AND THE "
            "MIDDLE OF THE ENGAGED FEED, THE PLATEN SKIPS NO TOOTH.",
            "IF IT SKIPS, INSPECT THE "
            f"{n['pd-transgear-feed-pinion']} TEETH AND THE {n['pd-feed-rack']} RACK "
            "TO THEIR SHEETS.",
            *sleeve_renewed,
            "IF IT SKIPPED, REPLACE ANY PART FOUND OUTSIDE, REPEAT FROM "
            f"{s('hanger-meshed', 0)}.",
        ),
        # Match-drill hook pin hole at the set mesh, then refit with the hole's lower
        # edge bearing on the pin so unclamping the arm cannot open the mesh
        # (rack_setup.LATCH_SLACK_ALONG).
        "hook-pin-hole-match-drilled": (
            f"HOLDING THAT MESH, MARK THE {n['pd-vn-transgear-latch-pin']} PIN'S "
            f"AXIS ON THE {n['pd-latch-hook']} HOOK'S STRAIGHT RUN WHERE THE PIN'S "
            "END BEARS.",
            "REMOVE THE HOOK.",
            f"DRILL ITS PIN HOLE AT THE MARK PER {n['pd-latch-hook']}.",
            "REFIT THE HOOK WITH ITS PIN HOLE'S LOWER EDGE ON THE PIN.",
            "TIGHTEN THE HOOK SCREWS.",
            "CHECK: PUSHED BY HAND, THE HOOK DOES NOT MOVE ON THE BAR.",
            f"IF IT MOVES, FIT NEW {n['sh-vn-fillister-screw-90280a108']} SCREWS AND "
            f"REPEAT {s('hook-pin-hole-match-drilled', 3)}-"
            f"{s('hook-pin-hole-match-drilled', 5)}.",
            "UNCLAMP THE ARM.",
            f"CHECK: THE ARM STAYS LATCHED, THE {n['pd-vn-transgear-latch-pin']} PIN "
            f"STANDING THROUGH THE {n['pd-latch-hook']} HOOK'S PIN HOLE.",
            "CHECK: THE ENGAGED FEED RUNS WITH NO TIGHT SPOT.",
            "CHECK: KNOB HELD, PUSHED FIRMLY BY HAND EACH WAY AT BOTH ENDS AND THE "
            "MIDDLE OF THE ENGAGED FEED, THE PLATEN SKIPS NO TOOTH.",
            f"IF A CHECK FAILS, FIT A NEW UNDRILLED {n['pd-latch-hook']} HOOK PER "
            f"{s('latch-hook-fitted', 5)}-{s('latch-hook-fitted', 9)} AND REPEAT "
            f"{s('hanger-meshed', 0)}-{s('hook-pin-hole-match-drilled', 10)}.",
        ),
        "loaded-rack-geometry-checked": (
            "LOAD THE PAPER.",
            "TURN THE KNOB TO RUN THE PLATEN THROUGH THE WHOLE ENGAGED FEED.",
            "CHECK: THE PLATEN ADVANCES STEADILY, WITH NO TIGHT SPOT.",
            "CHECK: ARM, HOOK AND PLATEN STAY SEATED.",
            "CHECK: KNOB HELD, THE PLATEN SHAKES ALONG THE RACK AT BOTH ENDS AND "
            "THE MIDDLE OF THE FEED.",
            # Pass exit first; any rack or guide rework shifts the rack relative to the
            # match-drilled latch, so reset the bottom guide level and re-mesh on a new
            # hook (bounded by steps.FEED_WORST_CASE_MESH).
            "IF EVERY CHECK PASSES, GO TO STEP "
            f"{steps.step_number('fitup-pose-set')}.",
            f"IF A CHECK FAILS, INSPECT THE {n['pd-transgear-feed-pinion']} TEETH "
            f"AND THE {n['pd-feed-rack']} RACK TO THEIR SHEETS.",
            # Inspection sub-step precedes the hand-push check.
            "CHECK: PUSHED FIRMLY BY HAND ALONG AND ACROSS, THE RACK DOES NOT MOVE "
            "ON ITS GUIDE NOR THE GUIDES ON THE PLATEN.",
            f"AFTER CHECKING, UNSCREW AND REMOVE THE {n['pd-latch-hook']} HOOK.",
            "WITH THE HOOK OFF, REMOVE THE LOCKS.",
            "WITH THE LOCKS REMOVED, LIFT THE PLATEN OFF THE BAR.",
            "REPLACE ANY PART FOUND OUTSIDE OR LOOSE PER STEP "
            f"{steps.step_number('rack-screwed')}, "
            f"{steps.step_number('guides-screwed')} OR {s('hanger-meshed', 10)}.",
            f"IF NONE WAS FOUND, SLACKEN THE {n['pd-platen-bottom-guide']} BOTTOM "
            "GUIDE'S SCREWS.",
            # Repeat initial crest levelling (delegated ruling 2026-11-26, #2144).
            f"SET THE GUIDE AGAIN PER {s('guides-screwed', 1)} {row_cite('crest-level')}.",
            "WITH THE GUIDE SET AGAIN, TIGHTEN ITS SCREWS.",
            f"REFIT PER {s('platen-hung', 9)}-{s('guide-locks-set', 3)}.",
            f"FIT A NEW UNDRILLED {n['pd-latch-hook']} HOOK PER "
            f"{s('latch-hook-fitted', 5)}-{s('latch-hook-fitted', 9)}.",
            f"WITH THE NEW HOOK, REPEAT {s('hanger-meshed', 0)}-"
            f"{s('loaded-rack-geometry-checked', 4)}.",
        ),
        "fitup-pose-set": (
            f"CHECK: THE ARM IS LATCHED, THE {n['pd-vn-transgear-latch-pin']} PIN "
            f"THROUGH THE {n['pd-latch-hook']} HOOK'S PIN HOLE.",
            f"PULL THE {CRANKSHAFT} CRANKSHAFT FORWARD.",
            f"PUSH THE KNOB SHAFT REARWARD, {teeth} ON THE "
            f"{n['pd-transgear-knob-thrust-ring']} RING, THE RING ON THE "
            f"{bush} BUSH'S HUB FACE.",
            f"SLIDE THE COLLAR BACK AGAINST THE {teeth}.",
            f"FIT THE {knob}, HELD BACK ON ITS SEAT.",
            f"FIT THE {n['pd-transgear-thumbnut']} THUMBNUT FINGER-TIGHT.",
            # No tooth-centring setting (delegated ruling 2026-11-26 (Main), #2144, B5):
            # full-turn checks plus 8-station dial check cover all tooth phases.
            "CHECK: TURNED BY THE COLLAR, THE KNOB RUNS WITH NO TIGHT SPOT.",
            "CHECK: THE KNOB HAS SHAKE AT EVERY TOOTH.",
            # Final on-machine reducer dial check (#2417), citing trial wording (#3106).
            f"CHECK: KNOB PRESSED LIGHTLY TOWARD THE DISC AND HELD, THE DISC "
            f"SHAKES {REDUCER_BACKLASH_DIAL_TEXT} AS {s('arm-plate-located', 13)} "
            f"{row_cite('reducer-shake')}.",
        ),
        # On-machine mesh remedies: clean/check plate seat first, then branch by
        # fault period (delegated ruling 2026-11-10, #2144, pending owner
        # confirmation): disc turn -> renew disc; knob turn / loose plate -> pull cup
        # (renews cup + screw, #2425, owner ruling 2026-11-08) and refit plate or
        # renew shaft; all-round -> arm rebuild reusing cluster (delegated ruling
        # 2026-11-07 (Main), #2144). Pass exits and branch guards prevent fall-through
        # (#2629).
        "fitup-mesh-remedied": (
            f"IF EVERY {s('fitup-pose-set', 6)}-{s('fitup-pose-set', 8)} CHECK "
            f"PASSES, GO TO STEP {steps.step_number('collar-rear-faced-to-fit')}.",
            "CHECK: ROCKED BY HAND, THE PLATE HAS NO SHAKE ON ITS DOWELS.",
            "CHECK: THE PLATE'S SCREWS ARE TIGHT.",
            f"IF SOUND, CLEAN THE {teeth} AND DISC AND "
            f"REPEAT {s('fitup-pose-set', 2)}-{s('fitup-pose-set', 8)}.",
            f"IF EVERY {s('fitup-pose-set', 6)}-{s('fitup-pose-set', 8)} CHECK NOW "
            f"PASSES, GO TO STEP {steps.step_number('collar-rear-faced-to-fit')}.",
            "TURN THE DISC ONE TURN BY THE COLLAR, NOTING WHERE IT FAULTS.",
            knob_stack_off,
            "FOR A FAULT ONCE A DISC TURN (A DISC TOOTH), STRIP THE CLUSTER "
            f"({s('disc-cluster-hung', 4)} BACK TO {s('disc-cluster-hung', 1)}), "
            "KEEPING ITS SHIMS.",
            f"FOR A DISC TOOTH, {hub_slid_off}",
            # A replacement disc has its own thickness; fit and dress new disc screws.
            f"FOR A DISC TOOTH, REPEAT {s('disc-cluster-assembled', 2)}-"
            f"{s('disc-taps-transferred', 17)} WITH A NEW "
            f"{n['pd-rack-pinion']} DISC AND NEW {n[explode.DISC_SCREW]} "
            "SCREWS ON THE SAME HUB, ITS PIN LEFT IN AND RIDING THE FLAT.",
            f"FOR IT, REPEAT STEPS {steps.step_number('disc-screws-cut')} AND "
            f"{steps.step_number('disc-cluster-hung')}-"
            f"{steps.step_number('disc-cluster-shimmed')}.",
            f"FOR A LOOSE PLATE OR A FAULT EVERY KNOB TURN (A {KNOB_PINION} TOOTH), "
            f"{knob_cup_off_cited}",
            f"FOR EITHER, {knob_shaft_out}",
            f"REFIT A LOOSE PLATE AS {s('arm-plate-fitted', 23)}.",
            f"FOR A {KNOB_PINION} TOOTH, MAKE A NEW {n['pd-transgear-knob-shaft']} "
            "SHAFT.",
            # The cup, faced to its shaft's stand-out, and its screw are
            # renewed whenever the cup comes off (#2425).
            f"FOR EITHER, REPEAT STEP {steps.step_number('knob-stack-fitted')} WITH A NEW "
            f"{n['pd-transgear-knob-cup']} CUP AND "
            f"{n['pd-vn-transgear-knob-cup-screw']} SCREW.",
            # One return for the three faults above (the step-line budget):
            # each branch's sub-steps open with its own fault.
            f"FOR ANY OF THE THREE, REPEAT FROM STEP {pose}.",
            f"FOR A FAULT ALL ROUND (ARM SETTING), REMOVE THE {n['pd-latch-hook']} "
            "HOOK.",
            f"FOR THE ARM SETTING, STRIP THE CLUSTER ({s('disc-cluster-hung', 4)} "
            f"BACK TO {s('disc-cluster-hung', 1)}), KEEPING ITS SHIMS.",
            f"FOR THE ARM SETTING, DO {s('hanger-pivoted', 16)}-"
            f"{s('hanger-pivoted', 17)}.",
            # The pivot renewal's rebuild set plus the knob stack's and the
            # latch's own parts, cited by letter (the step-line budget).
            "FOR IT, REBUILD FROM STEP "
            f"{steps.step_number('latch-pin-pressed')} WITH "
            f"{s('hanger-pivot-renewed', 4)}'S PARTS, A NEW "
            f"{n['pd-transgear-knob-shaft']} SHAFT, {n['pd-transgear-knob-cup']} CUP, "
            f"{n['pd-latch-hook']} HOOK AND {n['pd-vn-transgear-knob-cup-screw']} SCREW.",
            # The cluster, the collar and the bar's hook taps are reused.
            f"SKIP STEPS {steps.step_number('disc-screws-cut')}-"
            f"{steps.step_number('oil-hole-drilled')}, "
            f"{steps.step_number('collar-pins-pressed')}-"
            f"{steps.step_number('pilot-faced-to-fit')} AND "
            f"{s('latch-hook-fitted', 1)}-{s('latch-hook-fitted', 4)} IN THE REBUILD.",
        ),
        "collar-rear-faced-to-fit": (
            # #3106: step 31 is entered from 30 with the knob stack on (29D-29F)
            # and from 33 and 35 with it off, so it starts by putting it on and
            # takes all three off to face the collar.
            f"IN STEP {pose}'S POSE, REFIT ANY OF THE COLLAR, {knob_short} AND "
            f"THUMBNUT THAT IS OFF AS {s('fitup-pose-set', 3)}-{s('fitup-pose-set', 5)}.",
            f"READ THE {knob_short}'S FRONT FACE AGAINST THE {crank}'S WITH A "
            "STRAIGHTEDGE AND FEELERS.",
            knob_stack_off,
            "FACE THE COLLAR'S REAR UNTIL, REFITTED, THE "
            f"{knob_short}'S FRONT FACE STANDS {collar.FIT_UP_OFFSET_SET_TEXT} FORWARD "
            f"OF THE {crank_short}'S FRONT FACE {row_cite('offset-set')}.",
            "BREAK THE COLLAR'S REAR BORE MOUTH 45° TO ITS SHEET'S SIZE, THROUGH THE "
            f"{n['pd-vn-transgear-collar-flat-pin']} PIN'S CREST WITH IT.",
            f"CHECK: THE COLLAR BODY IS IN "
            f"{n['pd-transgear-drive-collar']}'S FITTED LIMITS.",
            # The shaft is in its bush here, its cup bonded on: a new collar
            # that does not fit it takes the cup off and the shaft out
            # before the shaft is cut or renewed to it (step 22's block).
            f"IF NOT, OR IF THE {s('collar-rear-faced-to-fit', 1)} READING WAS "
            f"ALREADY BEHIND {s('collar-rear-faced-to-fit', 3)}'S WINDOW, MAKE A NEW "
            f"{n['pd-transgear-drive-collar']} COLLAR.",
            "CHECK THE NEW COLLAR ON THE SHAFT AS "
            f"{s('collar-pins-pressed', 8)}.",
            f"IF IT BINDS OR SHAKES, {knob_cup_off_cited}",
            f"IF IT BINDS OR SHAKES, {knob_shaft_out}",
            f"IF IT BINDS OR SHAKES, DO {s('collar-pins-pressed', 9)}-"
            f"{s('collar-pins-pressed', 10)}.",
            # State cup and screw renewal before repeating back to knob-stack-fitted.
            "IF THE CUP CAME OFF, TAKE A NEW "
            f"{n['pd-transgear-knob-cup']} CUP AND "
            f"{n['pd-vn-transgear-knob-cup-screw']} SCREW FOR STEP "
            f"{steps.step_number('knob-stack-fitted')}.",
            f"REPEAT FROM STEP {steps.step_number('collar-pins-pressed')} WITH THE "
            "NEW COLLAR.",
        ),
        "collar-shoulder-seated": (
            f"SEAT THE {n['pd-transgear-drive-collar']} COLLAR ON THE SHAFT, ITS PIN ON "
            "THE D-FLAT, "
            f"ITS REAR FACE ON THE {n['pd-transgear-knob-shaft']} PINION'S FRONT "
            "FACE.",
            f"FIT THE {knob} ON THE DRIVE DOWELS.",
            f"TIGHTEN THE {n['pd-transgear-thumbnut']} THUMBNUT BY HAND ON THE "
            "COLLAR'S PILOT. IT CLAMPS ONLY: NEVER TURN IT TO DRIVE THE KNOB.",
        ),
        "stud-end-cut": (
            f"CHECK: THE {n['pd-transgear-knob-shaft']} STUD END IS NOT PROUD OF "
            "THE THUMBNUT RIM.",
            f"IF PROUD, CUT IT {steps.inch_text(collar.STUD_CUT_BELOW_RIM[0], 3)} "
            f"TO {steps.inch_text(collar.STUD_CUT_BELOW_RIM[1], 3)} BELOW THE RIM "
            f"{row_cite('stud-cut')}.",
            f"CHAMFER THE CUT END {collar.STUD_RECHAMFER_DEG}\u00b0 TO THE THREAD "
            "MINOR.",
        ),
        "collar-disc-air-inspected": (
            # Separate lock removal and platen lift-off, matching 28K-28L.
            "WITH THE ARM LATCHED, REMOVE THE LOCKS.",
            "WITH THE LOCKS REMOVED, LIFT THE PLATEN OFF THE BAR.",
            "PUSH THE DISC AND COLLAR TOWARD EACH OTHER AND TURN THE DISC ONE "
            f"FULL TURN ({disc.TEETH / KNOB_TEETH:g} KNOB TURNS).",
            f"CHECK: A {steps.COLLAR_DISC_AIR_TEXT.split()[0]} FEELER ENTERS "
            "BETWEEN THE COLLAR AND THE DISC ALL ROUND THE OVERLAP (CLEARANCE "
            f"{steps.COLLAR_DISC_AIR_TEXT}, {row_cite('collar-disc-air')[1:-1]}).",
            # Pass exit skips re-face (#2629); on failure, measure thickest entering
            # feeler before stripping so re-face takes off (min clearance - reading).
            f"IF {s('collar-disc-air-inspected', 3)} PASSES, SKIP "
            f"{s('collar-disc-air-inspected', 5)}-{s('collar-disc-air-inspected', 16)}.",
            "READ THE THICKEST FEELER ENTERING ALL ROUND (NONE: READ 0).",
            knob_stack_off,
            f"STRIP THE CLUSTER ({s('disc-cluster-hung', 4)} BACK TO "
            f"{s('disc-cluster-hung', 1)}), KEEPING ITS SHIMS.",
            f"SLIDE THE HUB AND DISC OFF THE {n['pd-transgear-feed-pinion']} NOSE "
            f"AS ONE, THEIR SCREWS LEFT IN, THE {hub_pin} PIN RIDING THE FLAT.",
            # Re-facing the MHA-PD-10 step face recovers collar-disc air from any
            # source (step face Q1 C, hub spigot perp .001 per owner ruling 2026-11-08
            # #2144 3.2, or arm pin bore S perp .001 per #2144 4.1) without disturbing
            # disc screws. Drive the sleeve from its rear face on the stub shoulder
            # using tailstock centre pressure (#2418; Ø1/8 mandrel friction cannot
            # drive a steel cut and a collet on the Ø.313 boss faces the wrong way).
            f"MOUNT THE {n['pd-transgear-feed-pinion']} SLEEVE ON A STUB MANDREL AS "
            f"{s('disc-taps-transferred', 0)}-{s('disc-taps-transferred', 1)}, ITS "
            "REAR FACE HELD ON THE MANDREL'S "
            "FACED SHOULDER BY THE TAILSTOCK CENTRE IN ITS BORE MOUTH.",
            f"RE-FACE THE {n['pd-transgear-feed-pinion']} STEP FACE SQUARE BY "
            f"{steps.COLLAR_DISC_AIR_TEXT.split()[0]} LESS THE "
            f"{s('collar-disc-air-inspected', 5)} READING; "
            f"THE {n['pd-transgear-disc-hub']} SPIGOT END SEATS ON IT, SO HUB AND "
            "DISC SET BACK BY THAT AMOUNT.",
            "SLIDE THE HUB'S BORE BACK ON THE BOSS, ITS PIN RIDING THE FLAT, SPIGOT "
            "TO THE STEP FACE, MATCH MARKS TOGETHER.",
            f"REPEAT {s('disc-taps-transferred', 1)} AND "
            f"{s('disc-taps-transferred', 12)}-{s('disc-taps-transferred', 16)}.",
            "RE-DRILL THE HUB'S OIL HOLE INTO THE SLEEVE'S HOLE, AS STEP "
            f"{steps.step_number('oil-hole-drilled')}.",
            f"REPEAT STEPS {steps.step_number('disc-cluster-hung')}-"
            f"{steps.step_number('disc-cluster-shimmed')} AND "
            f"{steps.step_number('collar-shoulder-seated')}.",
            f"REPEAT {s('collar-disc-air-inspected', 2)}-"
            f"{s('collar-disc-air-inspected', 3)}.",
            # Loop back to re-measure remaining shortfall if air is still short (#3107).
            f"IF {s('collar-disc-air-inspected', 3)} STILL FAILS, REPEAT FROM "
            f"{s('collar-disc-air-inspected', 5)}.",
            f"REFIT THE PLATEN PER {s('platen-hung', 9)}-{s('guide-locks-set', 3)}.",
            f"IF {s('collar-disc-air-inspected', 10)} RE-FACED THE STEP, REPEAT "
            f"{s('loaded-rack-geometry-checked', 1)}-"
            f"{s('loaded-rack-geometry-checked', 4)}.",
        ),
        "fitup-accepted": (
            f"CHECK, IN STEP {pose}'S POSE: THE {knob_short}'S FRONT FACE STANDS "
            f"{steps.OFFSET_ACCEPT_TEXT} FORWARD OF THE {crank_short}'S FRONT FACE "
            f"(STRAIGHTEDGE AND FEELERS) {row_cite('offset-accept')}.",
            f"CHECK: KNOB END FLOAT {knob_window} {row_cite('knob-end-float')}.",
            # #2615: the knob wheel rides the collar's drive dowels and the nut
            # seats on the collar's pilot, so it shakes along them; it does not
            # turn free.
            f"CHECK: THE {knob_short} SHAKES UNDER THE NUT.",
            f"UNLATCH THE ARM: PULL THE {n['pd-latch-hook']} HOOK'S FINGER TAB ALONG "
            "THE ARM UNTIL THE HOOK CLEARS THE PIN.",
            "LOWER THE ARM.",
            "CHECK: RAISED AND RELEASED, THE ARM SWINGS FREE ON ITS PIVOT.",
            f"LATCH THE ARM: LIFT IT UNTIL THE {n['pd-vn-transgear-latch-pin']} PIN "
            f"SNAPS INTO THE {n['pd-latch-hook']} HOOK'S PIN HOLE.",
            f"CHECK: THE RING GAP READS {CLUSTER_FLOAT_VIEW_NAME} ON FEELERS.",
            "CHECK: THE DISC TURNS FREE.",
            "CHECK: COLLAR TO DISC CLEARANCE "
            f"{steps.COLLAR_DISC_AIR_TEXT}, AS "
            f"{s('collar-disc-air-inspected', 3)}.",
            # Pass exit followed by guarded per-check remedies (#2629).
            "IF EVERY CHECK PASSES, GO TO STEP "
            f"{steps.step_number('chain-closed')}.",
            # Strip thumbnut, knob, and collar before refacing collar or pulling cup.
            f"IF {s('fitup-accepted', 0)} OR {s('fitup-accepted', 1)} FAILS, "
            f"{knob_stack_off}",
            f"FOR {s('fitup-accepted', 0)}, REPEAT STEPS "
            f"{steps.step_number('collar-rear-faced-to-fit')}-"
            f"{steps.step_number('fitup-accepted')}.",
            f"FOR {s('fitup-accepted', 1)}, {knob_cup_off_cited}",
            f"FOR {s('fitup-accepted', 1)}, {knob_shaft_out}",
            # The shaft is sound; only the cup, faced to its stand-out, and
            # its screw are renewed (#2425).
            f"FOR {s('fitup-accepted', 1)}, REPEAT STEP "
            f"{steps.step_number('knob-stack-fitted')} WITH A NEW "
            f"{n['pd-transgear-knob-cup']} CUP AND "
            f"{n['pd-vn-transgear-knob-cup-screw']} SCREW, THEN FROM STEP {pose}.",
            f"IF {s('fitup-accepted', 2)} FAILS, REPEAT FROM STEP "
            f"{steps.step_number('collar-shoulder-seated')}.",
            f"IF {s('fitup-accepted', 5)} FAILS, ARM UNLATCHED, DO {pivot_remedied}.",
            f"IF A {s('hanger-pivoted', 12)}-{s('hanger-pivoted', 14)} CHECK THEN FAILS, DO "
            f"{s('fitup-mesh-remedied', 6)} AND {s('fitup-mesh-remedied', 17)}-"
            f"{s('fitup-mesh-remedied', 21)}.",
            f"FOR {s('fitup-accepted', 5)}, REPEAT {s('hook-pin-hole-match-drilled', 8)}-"
            f"{s('hook-pin-hole-match-drilled', 10)}, THEN FROM STEP {pose}.",
            f"IF {s('fitup-accepted', 7)} OR {s('fitup-accepted', 8)} FAILS, REPEAT "
            f"STEP {steps.step_number('disc-cluster-shimmed')}, THEN FROM STEP "
            f"{steps.step_number('collar-disc-air-inspected')}.",
            f"IF {s('fitup-accepted', 9)} FAILS, REPEAT STEP "
            f"{steps.step_number('collar-disc-air-inspected')}.",
        ),
        "chain-closed": (
            # Owner ruling 2026-11-20 (Pedro), #2429, option A: keep 66-pitch droop and
            # state loop cut length (spare 18T loop is on BOM_CHAIN_ORDER_NOTE). Include
            # BOM item numbers since both link rows share one Part Number.
            f"CUT {chain.LINK_COUNT - 1} PITCHES "
            f"({CHAIN_QUANTITIES['sh-vn-chain-link--InnerLink']} INNER, ITEM "
            f"{SHARED_NUMBER_ITEMS['sh-vn-chain-link--InnerLink']}, AND "
            f"{CHAIN_QUANTITIES['sh-vn-chain-link--OuterLink']} OUTER LINKS, ITEM "
            f"{SHARED_NUMBER_ITEMS['sh-vn-chain-link--OuterLink']}) FROM THE ANSI #25 "
            "CHAIN WITH A #25 CHAIN BREAKER.",
            f"LOOP THEM OVER THE {knob_short} AND THE {crank_short}, SLACK RUN "
            "HANGING FREE; NO TENSIONING.",
            f"JOIN THE ENDS WITH THE {n['pd-vn-chain-connecting-link']} #25 "
            f"CONNECTING LINK (MCMASTER {_SKU['pd-vn-chain-connecting-link']}), "
            "ITS CLIP'S CLOSED END LEADING IN THE DIRECTION OF TRAVEL; IT MAKES "
            f"THE LOOP {chain.LINK_COUNT} PITCHES.",
        ),
        "chain-run-accepted": (
            "TURN THE CRANK 2 TURNS EACH WAY.",
            "CHECK: THE CHAIN SEATS ON EVERY TOOTH OF BOTH WHEELS WITHOUT "
            "CLIMBING OR A TIGHT SPOT.",
            "CHECK: THE SLACK RUN TOUCHES NOTHING.",
            # Pass exit skips the chain re-fit remedy (#2629).
            f"IF BOTH CHECKS PASS, SKIP {s('chain-run-accepted', 4)}-"
            f"{s('chain-run-accepted', 7)}.",
            f"OPEN THE {n['pd-vn-chain-connecting-link']} LINK.",
            "LIFT THE CHAIN OFF.",
            knob_stack_off,
            f"REPEAT STEPS {steps.step_number('collar-rear-faced-to-fit')}-"
            f"{steps.step_number('chain-run-accepted')}.",
            # Shipping state: latched in mesh (delegated ruling 2026-11-07, #2144).
            "LEAVE THE ARM LATCHED FOR SHIPPING.",
            f"CHECK: THE {n['pd-vn-transgear-latch-pin']} PIN IS THROUGH THE "
            f"{n['pd-latch-hook']} HOOK.",
            "CHECK: THE FEED IS IN MESH.",
        ),
    }


# Setting table (SETTING_TABLE_SHEET): all measurable settings and checks not
# shown as a single model dimension on SETTING DETAILS (feeler/indicator/gauge
# readings, struck marks, flush-cut windows, engaged feed, and cross-assembly
# or internal depths). Values match the steps.
SETTING_TABLE_TITLE = (
    "SETTING TABLE: SETTINGS AND CHECKS NOT DIMENSIONED ON DETAILS F, H, J, L "
    f"(SHEET {SHEET_NAMES.index(SETTING_DETAIL_SHEET) + 1})"
)
SETTING_TABLE_HEADER = ("ROW", "STEP", "SETTING OR CHECK", "SET TO / ACCEPT", "CHECK WITH")


def setting_table_rows(
    *, operating_domain: RackOperatingDomain
) -> tuple[tuple[str, ...], ...]:
    """The setting table's rows in SETTING_ROW_KEYS order, each the step's
    own value with the step that sets or checks it and its instrument."""
    n = _N
    s = sub_step
    knob_short = sprocket_name(sprocket.KNOB_CONFIG, numbered=False)
    crank_short = sprocket_name(sprocket.CRANK_CONFIG, numbered=False)
    offset = f"{knob_short} FRONT FACE FORWARD OF THE {crank_short}'S"
    cells = {
        "bar-top": (
            s("bar-clamped", 1),
            f"BAR TOP ABOVE THE {FRAME_BASE} BASE DECK, BOTH COLUMNS",
            steps.BAR_TOP_ABOVE_DECK_TEXT,
            "HEIGHT GAUGE ON THE DECK",
        ),
        "lock-mark-edge": (
            s("platen-hung", 3),
            f"{n['pd-guide-lock']} MARKS FROM ITS GUIDE-SIDE EDGE",
            _mark_window(guide_lock.HOLE_Y),
            "CALIPERS",
        ),
        "lock-mark-left": (
            s("platen-hung", 4),
            "LEFT MARK FROM THE LOCK'S LEFT EDGE",
            _mark_window(guide_lock.HOLE_XY[0][0]),
            "CALIPERS",
        ),
        "lock-mark-right": (
            s("platen-hung", 4),
            "RIGHT MARK FROM THE LOCK'S LEFT EDGE",
            _mark_window(guide_lock.HOLE_XY[1][0]),
            "CALIPERS",
        ),
        "lock-gap": (
            s("lock-gaps-checked", 0),
            "EACH LOCK'S FRONT FACE TO THE BAR'S BACK FACE",
            LOCK_GAP_ROW,
            "FEELERS",
        ),
        "disc-tir": (
            f"{s('disc-taps-transferred', 2)}, {s('disc-taps-transferred', 12)}",
            f"{n['pd-rack-pinion']} O.D., THEN {DISC_TIR_SAMPLE_SPACES} SPACES, ON THE "
            "MANDREL",
            f"{DISC_TIR_TEXT} TIR MAX",
            "DIAL INDICATOR, "
            f"\u00d8{steps.inch_text(disc.TOOTH_SPACE_GAUGE_PIN_DIA_MM, 3)} PIN",
        ),
        # Step-11 bush acceptances have no dedicated detail view (#2425).
        "bush-seated": (
            s("pin-pressed", 11),
            f"{n['pd-transgear-knob-bush']} SHOULDER ON THE "
            f"{n['pd-transgear-arm-plate']} FRONT FACE",
            f"{steps.inch_text(knob_bush.SHOULDER_SEAT_GAP_MAX, 3)} DOES NOT ENTER",
            "FEELER",
        ),
        "bush-reamed": (
            s("pin-pressed", 14),
            f"{n['pd-transgear-knob-bush']} BORE, REAMED IN THE PLATE",
            "TURNS FREE, NO SHAKE",
            f"{n['pd-transgear-knob-shaft']} JOURNAL",
        ),
        # Cite 12C alone (12G, 12J, and 12R reference 12C) to keep the setting table
        # within SETTING_TABLE_RIGHT_LIMIT (checked in format_step_notes).
        "true-sweep": (
            s("arm-plate-located", 2),
            f"PIVOT-BORE GAUGE PIN, {n['pd-transgear-pin']} SHANK S, KNOB BORE "
            f"{KNOB_BORE_LETTER}: SWEEP",
            KNOB_SETTING_SWEEP_TEXT,
            "TEST INDICATOR",
        ),
        "reducer-shake": (
            f"{s('arm-plate-located', 13)}, {s('arm-plate-screws-cut', 1)}, "
            f"{s('fitup-pose-set', 8)}",
            "DISC SHAKE AT THE TIP OF THE TOOTH IN MESH",
            f"THE NEEDLE MOVES, {steps.inch_max_text(REDUCER_SHAKE_MAX_MM, 3)}",
            f"DIAL INDICATOR, {REDUCER_DIAL_STATIONS} PLACES",
        ),
        # Trial table move in DRO counts (owner ruling 2026-11-24, audit part 2 C1;
        # necessity N-17); cites DETAIL K's sheet for S, ALONG, and ACROSS.
        "trial-move": (
            s("arm-plate-located", 18),
            (
                f"TABLE MOVED TOWARD S FROM {KNOB_SETTING_VIEW_NAME}'S SETTING"
                if KNOB_TRIAL_AWAY_MOVE_TEXT is None
                else f"TABLE MOVED AWAY OR TOWARD S FROM {KNOB_SETTING_VIEW_NAME}'S SETTING"
            )
            + f" (SHEET {SHEET_NAMES.index(KNOB_SETTING_SHEET) + 1})",
            KNOB_TRIAL_MOVE_TEXT,
            "DRO",
        ),
        "plate-screw-tips": (
            s("arm-plate-screws-cut", 6),
            f"{n['pd-vn-transgear-arm-plate-screw']} TIPS PROUD OF THE ARM FRONT",
            f"FLUSH TO {steps.inch_text(joints.PLATE_SCREW_CUT_PROUD_MAX, 3)}",
            "STRAIGHTEDGE AND FEELERS",
        ),
        "pivot-tip": (
            s("arm-plate-screws-cut", 11),
            f"{n['pd-vn-transgear-pivot-screw']} TIP BELOW THE BAR FRONT FACE",
            steps.inch_window(pivot_screw.TIP_RECESS, 3, " TO "),
            "CALIPER DEPTH ROD",
        ),
        "disc-screw-tips": (
            str(steps.step_number("disc-screws-cut")),
            f"{n[explode.DISC_SCREW]} TIPS AT THE DISC REAR FACE",
            DISC_SCREW_TIP_TEXT,
            "STRAIGHTEDGE LIES FLAT",
        ),
        "collar-pilot": (
            s("pilot-faced-to-fit", 0),
            f"COLLAR PILOT PROUD OF EACH {n['pd-transgear-removable']} WHEEL",
            collar.PILOT_PROUD_TEXT,
            "STRAIGHTEDGE AND FEELERS",
        ),
        "cup-set": (
            s("knob-stack-fitted", 3),
            f"{n['pd-transgear-knob-cup']} PILOT DEPTH UNDER THE JOURNAL STAND-OUT",
            steps.inch_text(knob_shaft.END_FLOAT, 3),
            "CALIPER DEPTH ROD",
        ),
        "engaged-feed": (
            s("hanger-meshed", 2),
            f"ENGAGED FEED: RIGHT RACK END (SHEET 1) TO {n['pd-transgear-pin']} AXIS",
            engaged_feed_window(operating_domain),
            "STEEL RULE",
        ),
        # Checked at initial set and 28P rework (fit audit part 2, B4); kept in place
        # so later row numbers stay stable.
        "crest-level": (
            f"{s('guides-screwed', 1)}, {s('loaded-rack-geometry-checked', 13)}",
            "RACK CRESTS, ONE END AGAINST THE OTHER",
            f"WITHIN {steps.inch_text(steps.LEVEL_RACK_CREST_DRIFT, 3)}",
            "TEST INDICATOR, HEIGHT GAUGE",
        ),
        "offset-set": (
            s("collar-rear-faced-to-fit", 3),
            offset,
            collar.FIT_UP_OFFSET_SET_TEXT,
            "STRAIGHTEDGE AND FEELERS",
        ),
        "offset-accept": (
            s("fitup-accepted", 0),
            offset,
            steps.OFFSET_ACCEPT_TEXT,
            "STRAIGHTEDGE AND FEELERS",
        ),
        "stud-cut": (
            s("stud-end-cut", 1),
            f"{n['pd-transgear-knob-shaft']} STUD BELOW THE THUMBNUT RIM, IF CUT",
            steps.inch_window(collar.STUD_CUT_BELOW_RIM, 3, " TO "),
            "CALIPER DEPTH ROD",
        ),
        "collar-disc-air": (
            f"{s('collar-disc-air-inspected', 3)}, {s('fitup-accepted', 9)}",
            "COLLAR TO DISC, ALL ROUND THE OVERLAP",
            steps.COLLAR_DISC_AIR_TEXT,
            "FEELER",
        ),
        "knob-end-float": (
            f"{s('knob-stack-fitted', 5)}, {s('knob-stack-fitted', 14)}, "
            f"{s('fitup-accepted', 1)}",
            f"KNOB END FLOAT, CUP TO {n['pd-transgear-knob-bush']} REAR FACE",
            KNOB_END_FLOAT_WINDOW,
            "FEELERS",
        ),
    }
    if tuple(cells) != SETTING_ROW_KEYS:
        raise AssertionError("the setting table's rows follow SETTING_ROW_KEYS")
    return tuple((str(SETTING_ROW[key]), *cells[key]) for key in SETTING_ROW_KEYS)


def _printed(key: str, texts: tuple[str, ...]) -> list[tuple[str, str]]:
    """``key``'s (head, text) pairs: ``9.`` alone, or ``9A.``, ``9B.``, ..."""
    if len(texts) == 1:
        return [(f"{steps.step_number(key)}.", texts[0])]
    return [(f"{sub_step(key, index)}.", text) for index, text in enumerate(texts)]


def _wrapped_sub_steps(key: str, texts: tuple[str, ...]) -> list[list[str]]:
    """``key``'s printed sub-steps, each wrapped under its own head."""
    return [
        textwrap.wrap(
            part,
            width=FITUP_LINE_WIDTH,
            initial_indent=f"{head} ",
            subsequent_indent=" " * (len(head) + 1),
            break_on_hyphens=False,
            break_long_words=False,
        )
        for head, part in _printed(key, texts)
    ]


@dataclass(frozen=True)
class StepSlot:
    """One step column's field: its sheet, its note's top-left corner and
    the lowest height its last line may reach."""

    sheet: str
    xy: tuple[float, float]
    bottom: float

    @property
    def capacity(self) -> int:
        """Lines that end strictly above ``bottom``."""
        return int((self.xy[1] - self.bottom) / STEP_LINE_PITCH - 1e-9)


_TITLE_BLOCK_TOP = DRAWING_TEMPLATES[SPEC.layout].title_block_top_m
# Step columns in reading order. Sheet 4's column sits left of the platen
# exploded view; DETAIL E sits under sheet 6's left column, DETAIL K under
# sheet 7's right.
STEP_SLOTS: tuple[StepSlot, ...] = (
    StepSlot("PLATEN AND SUPPORT", PLATEN_NOTE_XY, _TITLE_BLOCK_TOP + 2 * STEP_LINE_PITCH),
    StepSlot("ASSEMBLY AND FIT-UP", FITUP_NOTE_XY[0], FITUP_NOTE_LIMITS[0][1]),
    StepSlot("ASSEMBLY AND FIT-UP", FITUP_NOTE_XY[1], FITUP_NOTE_LIMITS[1][1]),
    StepSlot(CLUSTER_FLOAT_SHEET, FITUP_NOTE_XY[0], CLUSTER_FLOAT_FIELD_TOP),
    StepSlot(CLUSTER_FLOAT_SHEET, FITUP_NOTE_XY[1], FITUP_NOTE_LIMITS[1][1]),
    StepSlot(KNOB_SETTING_SHEET, FITUP_NOTE_XY[0], FITUP_NOTE_LIMITS[0][1]),
    StepSlot(KNOB_SETTING_SHEET, FITUP_NOTE_XY[1], KNOB_SETTING_FIELD_TOP),
    StepSlot("ASSEMBLY AND FIT-UP (CONT. 3)", FITUP_NOTE_XY[0], FITUP_NOTE_LIMITS[0][1]),
    StepSlot("ASSEMBLY AND FIT-UP (CONT. 3)", FITUP_NOTE_XY[1], FITUP_NOTE_LIMITS[1][1]),
    StepSlot("ASSEMBLY AND FIT-UP (CONT. 4)", FITUP_NOTE_XY[0], FITUP_NOTE_LIMITS[0][1]),
    StepSlot("ASSEMBLY AND FIT-UP (CONT. 4)", FITUP_NOTE_XY[1], FITUP_NOTE_LIMITS[1][1]),
    StepSlot("ASSEMBLY AND FIT-UP (CONT. 5)", FITUP_NOTE_XY[0], FITUP_NOTE_LIMITS[0][1]),
    StepSlot("ASSEMBLY AND FIT-UP (CONT. 5)", FITUP_NOTE_XY[1], FITUP_NOTE_LIMITS[1][1]),
    StepSlot("ASSEMBLY AND FIT-UP (CONT. 6)", FITUP_NOTE_XY[0], FITUP_NOTE_LIMITS[0][1]),
    StepSlot("ASSEMBLY AND FIT-UP (CONT. 6)", FITUP_NOTE_XY[1], FITUP_NOTE_LIMITS[1][1]),
    StepSlot("CHAIN FIT-UP", FITUP_NOTE_XY[0], FITUP_NOTE_LIMITS[0][1]),
    StepSlot("CHAIN FIT-UP", FITUP_NOTE_XY[1], FITUP_NOTE_LIMITS[1][1]),
)
if {slot.sheet for slot in STEP_SLOTS} != set(
    SHEET_NAMES[3 : SHEET_NAMES.index(SETTING_DETAIL_SHEET)]
):
    raise AssertionError("every steps sheet takes step columns")
# A step that works from a lettered view prints wholly on that view's sheet:
# the packing closes the column before it when it would start a sheet
# earlier, and refuses a cap that spills it past the sheet, so the step's
# pointers to the view name no sheet.
STEP_SHEETS: dict[str, str] = {"arm-plate-located": KNOB_SETTING_SHEET}
# Each section's first step: (title for continued columns, heading).
STEP_SECTIONS: dict[str, tuple[str, str]] = {
    steps.SEQUENCE[0]: ("PLATEN AND SUPPORT", "PLATEN AND SUPPORT"),
    FITUP_TRANSGEAR_KEY: ("THE TRANSGEAR", "THE TRANSGEAR"),
    FITUP_CHAIN_KEY: (
        "CHAIN FIT-UP",
        f"CHAIN FIT-UP, STEPS 1 TO {steps.step_number(FITUP_CHAIN_KEY) - 1} DONE; "
        f"CRANK SIDE DONE PER {steps.CRANK_SIDE_REF}",
    ),
}


@dataclass(frozen=True)
class StepColumn:
    sheet: str
    xy: tuple[float, float]
    text: str


def _wrapped_heading(heading: str) -> list[str]:
    return textwrap.wrap(
        heading,
        width=FITUP_LINE_WIDTH,
        break_on_hyphens=False,
        break_long_words=False,
    )


def pack_step_columns(text: dict[str, tuple[str, ...]]) -> tuple[StepColumn, ...]:
    """Fill STEP_SLOTS in reading order, one blank line between numbered
    steps; a column breaks only between sub-steps, never inside one.

    A section's heading leads its first step; a column that opens mid-section
    leads with the section's title and "(CONT.)". A step in STEP_SHEETS
    prints wholly on its view's sheet, closing the column before it early. Every slot
    must take steps, so no sheet is left without them. The columns are
    balanced: each holds at most the smallest line count that still fits
    every step into the slots, so no sheet ends as a short block beside an
    empty field (rule 15; round 3 found the last sheet's 12 lines bunched in
    one corner)."""
    if set(text) != set(steps.SEQUENCE):
        raise AssertionError("paper-drive step text must cover exactly the sequence")
    for cap in range(1, max(slot.capacity for slot in STEP_SLOTS) + 1):
        columns = _packed_columns(text, cap)
        if columns is not None:
            return columns
    raise RuntimeError("the paper-drive steps overflow STEP_SLOTS")


def _packed_columns(
    text: dict[str, tuple[str, ...]], cap: int
) -> tuple[StepColumn, ...] | None:
    """The steps packed with each slot holding at most ``cap`` lines, or None
    when they do not fit or leave a slot empty."""
    columns: list[StepColumn] = []
    slots = iter(STEP_SLOTS)
    slot = next(slots)
    lines: list[str] = []
    title = ""
    for key in steps.SEQUENCE:
        section = STEP_SECTIONS.get(key)
        if section is not None:
            title = section[0]
        start_sheet = STEP_SHEETS.get(key)
        if start_sheet is not None and slot.sheet != start_sheet:
            if not lines:
                return None
            columns.append(StepColumn(slot.sheet, slot.xy, "\n".join(lines)))
            slot = next(slots, None)
            if slot is None or slot.sheet != start_sheet:
                return None
            lines = []
        for index, unit in enumerate(_wrapped_sub_steps(key, text[key])):
            starts_step = index == 0

            def lead(open_lines: list[str]) -> list[str]:
                if starts_step and section is not None:
                    heading = _wrapped_heading(section[1])
                elif not open_lines:
                    heading = _wrapped_heading(f"{title} (CONT.)")
                else:
                    heading = []
                return ([""] if open_lines and starts_step else []) + heading

            added = lead(lines) + unit
            if lines and len(lines) + len(added) > min(slot.capacity, cap):
                columns.append(StepColumn(slot.sheet, slot.xy, "\n".join(lines)))
                slot = next(slots, None)
                if slot is None:
                    return None
                lines = []
                added = lead(lines) + unit
            if len(added) > min(slot.capacity, cap):
                return None
            # A sub-step spilling past the view's sheet prints it elsewhere.
            if start_sheet is not None and slot.sheet != start_sheet:
                return None
            lines += added
    columns.append(StepColumn(slot.sheet, slot.xy, "\n".join(lines)))
    if len(columns) != len(STEP_SLOTS):
        return None
    return tuple(columns)


@dataclass(frozen=True)
class StepNotes:
    """Explicitly formatted note fields, not a module-global qualification."""

    columns: tuple[StepColumn, ...]
    setting_rows: tuple[tuple[str, ...], ...]

    @property
    def platen_steps(self) -> str:
        """Sheet 4's one column, beside the platen exploded view."""
        first = self.columns[0]
        if first.sheet != "PLATEN AND SUPPORT":
            raise AssertionError("the steps start beside the platen exploded view")
        return first.text

    @property
    def fitup_steps(self) -> str:
        """Every column, in reading order."""
        return "\n".join(column.text for column in self.columns)

    @property
    def exploded_caption_xy(self) -> tuple[float, float]:
        """One blank line under the actual steps, at default 4.5 mm line pitch."""
        return (
            PLATEN_NOTE_XY[0],
            PLATEN_NOTE_XY[1] - (len(self.platen_steps.splitlines()) + 1) * STEP_LINE_PITCH,
        )


def format_step_notes(*, operating_domain: RackOperatingDomain) -> StepNotes:
    """Format the sheet steps and the setting table around a supplied
    engaged-feed window; the table must fit its sheet's width."""
    rows = setting_table_rows(operating_domain=operating_domain)
    width = sum(table_column_widths(SETTING_TABLE_HEADER, rows))
    if SETTING_TABLE_TOP_LEFT[0] + width > SETTING_TABLE_RIGHT_LIMIT:
        raise AssertionError(f"the setting table is {width * 1000:.1f} mm wide")
    return StepNotes(pack_step_columns(_step_text(operating_domain=operating_domain)), rows)


def require_step_notes() -> StepNotes:
    """Guard the full paper sweep on the finite rack before printing."""
    return format_step_notes(operating_domain=rack_setup.feed_rack_operating_domain())


def _scale_suffix(view_scale: tuple[float, float], sheet_scale: tuple[float, float]) -> str:
    """A view caption states its scale only when it differs from the sheet's."""
    return "" if view_scale == sheet_scale else f" {_scale_text(view_scale)}"


# The exploded view's caption at each scale it may take.
EXPLODED_CAPTIONS = {
    scale: f"PLATEN AND SUPPORT EXPLODED"
    f"{_scale_suffix(scale, SHEET_SCALES['PLATEN AND SUPPORT'])}; "
    f"BOM: SHEET {SHEET_NAMES.index('BILL OF MATERIALS') + 1}"
    for scale in EXPLODED_SCALE_LADDER
}
_SPARE_CONFIGS = [
    name
    for name, _teeth in sprocket.CONFIGS
    if name not in (sprocket.CRANK_CONFIG, sprocket.KNOB_CONFIG)
]
if len(_SPARE_CONFIGS) != 1:
    raise AssertionError("sheet 1 names one crank, one knob and one spare sprocket")
# Sheet 1 feed reference using plain tooth-count names instead of config codes.
PAPER_FEED_TEXT = (
    f"FEED SETUP: {sprocket.CRANK_TEETH}-TOOTH CRANK / {sprocket.KNOB_TEETH}-TOOTH "
    "KNOB SPROCKET.\n"
    f"PLATEN TRAVEL {steps.PAPER_TRAVEL_PER_CRANK_TEXT} PER CRANK REV (REF)."
)
# Sheet 1, at each scale its isometric may take: which removable is which,
# and where every other item balloons.
ASSEMBLED_CAPTIONS = {
    scale: "\n".join(
        (
            "\n".join(
                textwrap.wrap(
                    f"ISOMETRIC{_scale_suffix(scale, SHEET_SCALES['ASSEMBLED VIEWS'])}: THE "
                    f"{sprocket_name(_SPARE_CONFIGS[0])} ON THE BASE DECK IS A "
                    f"SPARE, STORED LOOSE WITH THE SPARE "
                    f"{_N['pd-vn-transgear-cluster-shim']} SHIMS IN ITS BORE; "
                    f"THE {sprocket_name(sprocket.KNOB_CONFIG, numbered=False)} IS ON "
                    f"THE KNOB, THE {sprocket.CRANK_TEETH}-TOOTH ON THE "
                    "CRANK. PLATEN AND SUPPORT ITEMS: SHEET "
                    f"{SHEET_NAMES.index('PLATEN AND SUPPORT') + 1}; TRANSGEAR "
                    f"ITEMS: SHEETS {SHEET_NAMES.index('TRANSGEAR VIEWS') + 1} AND "
                    f"{SHEET_NAMES.index('TRANSGEAR EXPLODED') + 1}.",
                    width=FITUP_LINE_WIDTH,
                )
            ),
            PAPER_FEED_TEXT,
        )
    )
    for scale in ISO_SCALE_LADDER
}
TRANSGEAR_CAPTION = (
    f"TRANSGEAR; EXPLODED: SHEET {SHEET_NAMES.index('TRANSGEAR EXPLODED') + 1};\n"
    f"ASSEMBLY AND FIT-UP: SHEETS {SHEET_NAMES.index('PLATEN AND SUPPORT') + 1} "
    f"TO {SHEET_NAMES.index('CHAIN FIT-UP') + 1}; "
    f"BOM: SHEET {SHEET_NAMES.index('BILL OF MATERIALS') + 1}"
)
# Sheet 3's caption, right of the knob-stack view and under the cluster's.
TRANSGEAR_EXPLODED_CAPTION = "\n".join(
    textwrap.wrap(
        "TRANSGEAR EXPLODED, ISOMETRIC: THE ARM WITH ITS PLATE AND THE KNOB "
        "STACK ON ITS SHAFT, AND THE DISC CLUSTER ON ITS PIN, EACH PART DRAWN "
        "APART ALONG ITS AXIS IN THE ORDER IT GOES ON. ARM PIVOT: SECTION A-A, "
        f"SHEET {SHEET_NAMES.index('TRANSGEAR VIEWS') + 1}; LATCH HOOK: SHEET "
        f"{SHEET_NAMES.index('TRANSGEAR VIEWS') + 1}. ASSEMBLY: SHEETS "
        f"{SHEET_NAMES.index('PLATEN AND SUPPORT') + 1} TO "
        f"{SHEET_NAMES.index('CHAIN FIT-UP') + 1}; BOM: SHEET "
        f"{SHEET_NAMES.index('BILL OF MATERIALS') + 1}.",
        width=TRANSGEAR_EXPLODED_CAPTION_WIDTH,
        break_on_hyphens=False,
    )
)
FITUP_REFERENCE_CAPTION = (
    "REFERENCE; ITEMS: SHEETS 1 TO "
    f"{SHEET_NAMES.index('PLATEN AND SUPPORT') + 1}"
)


# --- SETTING DETAILS sheet --------------------------------------------------
# Each lettered detail shows its hidden setting sketch isolated to measured
# parts, cropped to a circle, and located on one of two reference views on the
# same sheet (side view for F, H, J; front view for L). Sheet scale is 5:1.
SETTING_DETAILS_BY_LETTER = {detail.letter: detail for detail in setting_details.DETAILS}
SETTING_DETAIL_CENTRES = {
    "F": (0.180, 0.205),
    "H": (0.265, 0.205),
    "J": (0.355, 0.200),
    "L": (0.180, 0.105),
}
if set(SETTING_DETAIL_CENTRES) != set(SETTING_DETAILS_BY_LETTER):
    raise AssertionError("every setting detail takes a place on its sheet")
SETTING_CAPTION_DROP = 0.004
SETTING_ARROWS_OUTSIDE = 1  # swDimensionArrowsSide_e.swDimArrowsOutside
# A dimension shorter than this on the sheet takes its arrows outside.
SETTING_ARROWS_OUTSIDE_BELOW = 0.015


def _steps_label(keys: tuple[str, ...]) -> str:
    numbers = sorted({steps.step_number(key) for key in keys})
    if len(numbers) == 1:
        return f"STEP {numbers[0]}"
    return "STEPS " + ", ".join(str(number) for number in numbers)


# Wrap captions at 26 chars (~71 mm) so 85 mm spaced details clear each other
# and the border.
SETTING_CAPTION_WIDTH = 26
SETTING_DETAIL_CAPTIONS = {
    detail.letter: "\n".join(
        (
            f"{detail.view_name}"
            f"{_scale_suffix(detail.scale, SHEET_SCALES[SETTING_DETAIL_SHEET])} "
            f"({_steps_label(detail.step_keys)})",
            *textwrap.wrap(detail.title, SETTING_CAPTION_WIDTH),
        )
    )
    for detail in setting_details.DETAILS
}


@dataclass(frozen=True)
class SettingParent:
    """A cropped reference view carrying the boundaries of ``letters``; it is
    itself DETAIL ``letter`` of sheet 1's view in its orientation, whose
    boundary letter stands at ``sheet1_letter_offset`` from that circle's
    centre (rule 9; #3110)."""

    name: str
    letter: str
    orientation: str
    scale: tuple[float, float]
    centre: tuple[float, float]
    radius: float
    model_centre: tuple[float, float, float]
    letters: tuple[str, ...]
    sheet1_letter_offset: tuple[float, float]


def _view_plane_mm(orientation: str, point: tuple[float, float, float]) -> tuple[float, float]:
    """A machine point in a parent's view plane (mm), for fit checks only."""
    return (point[2], point[1]) if orientation == "*Right" else (point[0], point[1])


def _boundary_radius(detail: setting_details.SettingDetail, scale: tuple[float, float]) -> float:
    """A detail's crop circle on a parent at ``scale`` (sheet m)."""
    return detail.radius * detail.scale[1] / detail.scale[0] * scale[0] / scale[1]


_SIDE_CENTRES = [
    _view_plane_mm("*Right", SETTING_DETAILS_BY_LETTER[letter].centre)
    for letter in ("F", "H", "J")
]
SETTING_PARENTS = (
    SettingParent(
        name="RIGHT SIDE",
        letter="M",
        orientation="*Right",
        scale=(1.0, 1.0),
        centre=(0.075, 0.200),
        radius=0.032,
        model_centre=(
            0.0,
            (min(v for _u, v in _SIDE_CENTRES) + max(v for _u, v in _SIDE_CENTRES)) / 2.0,
            (min(u for u, _v in _SIDE_CENTRES) + max(u for u, _v in _SIDE_CENTRES)) / 2.0,
        ),
        letters=("F", "H", "J"),
        # In the gap right of the knob stack, between its two bosses.
        sheet1_letter_offset=(0.016, 0.0),
    ),
    SettingParent(
        name="FRONT",
        letter="P",
        orientation="*Front",
        scale=(1.0, 2.0),
        centre=(0.075, 0.090),
        radius=0.025,
        model_centre=(*setting_details.on_arm(105.0), arm_geometry.PIN_MACHINE_Z),
        letters=("L",),
        # Left of the arm tip, clear of the bar and the crank lead.
        sheet1_letter_offset=(-0.020, 0.0),
    ),
)
SETTING_LETTER_GAP = 0.005
for _parent in SETTING_PARENTS:
    _parent_m_per_mm = _parent.scale[0] / _parent.scale[1] / 1000.0
    for _letter in _parent.letters:
        _child = SETTING_DETAILS_BY_LETTER[_letter]
        if _child.orientation != _parent.orientation:
            raise AssertionError(f"DETAIL {_letter}'s parent must share its orientation")
        _reach = math.dist(
            _view_plane_mm(_parent.orientation, _child.centre),
            _view_plane_mm(_parent.orientation, _parent.model_centre),
        ) * _parent_m_per_mm + _boundary_radius(_child, _parent.scale)
        if _reach > _parent.radius - 0.002:
            raise AssertionError(f"DETAIL {_letter}'s boundary leaves its parent's crop")
SETTING_PARENT_CAPTIONS = {
    parent.name: (
        f"DETAIL {parent.letter}"
        f"{_scale_suffix(parent.scale, SHEET_SCALES[SETTING_DETAIL_SHEET])} "
        f"(REFERENCE): {'DETAILS' if len(parent.letters) > 1 else 'DETAIL'} "
        + ", ".join(parent.letters)
    )
    for parent in SETTING_PARENTS
}


def setting_parent_sheet1_radius(parent: SettingParent) -> float:
    """A reference view's crop circle on sheet 1's 1:4 views (sheet m)."""
    return max(
        PARENT_BOUNDARY_MIN_RADIUS,
        parent.radius * parent.scale[1] / parent.scale[0] * 1000.0 * _ASSEMBLED_M_PER_MM,
    )


# Setting table hangs from top-left note corner and must fit inside right border.
SETTING_TABLE_TOP_LEFT = (0.018, 0.262)
SETTING_TABLE_RIGHT_LIMIT = 0.418


def sheet_texts(notes: StepNotes) -> tuple[str, ...]:
    """Every explicitly formatted package text besides the BOM's own cells."""
    return (
        *(column.text for column in notes.columns),
        *EXPLODED_CAPTIONS.values(),
        *ASSEMBLED_CAPTIONS.values(),
        TRANSGEAR_CAPTION,
        TRANSGEAR_EXPLODED_CAPTION,
        FITUP_REFERENCE_CAPTION,
        BOM_REFERENCE_CAPTION,
        PIVOT_LOCATOR_CAPTION,
        SETTING_TABLE_TITLE,
        *SETTING_DETAIL_CAPTIONS.values(),
        *SETTING_PARENT_CAPTIONS.values(),
    )


# ============================ COM helpers =======================================


def _activate_sheet(adapter: Any, name: str) -> None:
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    if not ddoc.ActivateSheet(name):
        raise RuntimeError(f"failed to activate drawing sheet {name!r}")
    current = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
    if str(current.GetName() or "") != name:
        raise RuntimeError(f"active drawing sheet is not {name!r}")


def _place_sheet_note(
    adapter: Any, sheet_name: str, text: str, xy: tuple[float, float], *, label: str
) -> None:
    """A sheet-owned note: activate the sheet so no view owns it."""
    _activate_sheet(adapter, sheet_name)
    note = add_note(adapter, text, *xy)
    if note is None:
        raise RuntimeError(f"failed to place the paper-drive {label}")
    printed = str(_early_bound(note, "INote").GetText() or "")
    if printed.replace("\r\n", "\n").replace("\r", "\n") != text:
        raise RuntimeError(f"paper-drive {label} printed as {printed!r}")


def _source_family_counts(model: Any) -> Counter[str]:
    """Count physical file/member identities, not colliding printed Numbers."""
    assembly = _early_bound(model, "IAssemblyDoc")
    counts: Counter[str] = Counter()
    seen_names: set[str] = set()
    for name, component in by_name(assembly.GetComponents(True)):
        if name in seen_names:
            raise RuntimeError(f"paper-drive repeats native component {name!r}")
        seen_names.add(name)
        stem, configuration = component_identity(component)
        matches = [
            key for key, (native_stem, member) in BOM_COMPONENT_IDENTITIES.items()
            if stem == native_stem and (member is None or configuration == member)
        ]
        if len(matches) != 1:
            raise RuntimeError(
                f"paper-drive component {name!r} has no unique BOM identity: "
                f"{(stem, configuration)!r}"
            )
        counts[matches[0]] += 1
    if set(counts) != set(BOM_PART_NUMBERS):
        raise RuntimeError(
            f"paper-drive families {sorted(counts)!r} != BOM {sorted(BOM_PART_NUMBERS)!r}"
        )
    wrong = {
        stem: counts[stem]
        for stem, quantity in {
            **TRANSGEAR_QUANTITIES, **CHAIN_QUANTITIES, **PLATEN_QUANTITIES
        }.items()
        if counts[stem] != quantity
    }
    if wrong:
        raise RuntimeError(f"paper-drive component counts off the contract: {wrong!r}")
    return counts


def _validate_persisted_explode(model: Any) -> None:
    """The builder authored PAPER_DRIVE_EXPLODED in both drawing configurations."""
    assembly = _early_bound(model, "IAssemblyDoc")
    for configuration in (explode.SOURCE_CONFIGURATION, SIMPLIFIED_VIEW_CONFIGURATION):
        wanted = (exploded_view_name(configuration),)
        names = tuple(assembly.GetExplodedViewNames2(configuration) or ())
        if names != wanted:
            raise RuntimeError(
                f"paper-drive source {configuration} exploded views {names!r} "
                f"!= {wanted!r}"
            )


def _create_sheets(adapter: Any) -> None:
    new_project_drawing(
        adapter, layout=SPEC.layout, scale=ASSEMBLED_SCALE,
        unit=assembly_contract("pd-paper-drive").drawing_unit,
    )
    create_blank_drawing_sheets(adapter, SHEET_NAMES, label="paper-drive package")
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    for name in SHEET_NAMES:
        _activate_sheet(adapter, name)
        sheet = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
        numerator, denominator = SHEET_SCALES[name]
        if not sheet.SetScale(float(numerator), float(denominator), False, False):
            raise RuntimeError(f"failed to set paper-drive sheet scale: {name}")


def _set_bom_column_widths(
    table: Any, widths: Sequence[tuple[int, float]],
) -> None:
    """Author widths only while physical and legacy column indices agree."""
    physical = _bom_physical_columns(table, label="paper-drive widths")
    visible = int(table.ColumnCount)
    if (
        len(physical) != visible + 1
        or physical[-1] != (201, True)
        or any(hidden or kind == 201 for kind, hidden in physical[:-1])
    ):
        raise RuntimeError("paper-drive BOM widths need one hidden trailing native column")
    native_column = len(physical) - 1
    # Restore exactly the visibility slot that was exposed, even if the typed
    # census changes meanwhile (latent Quantity columns shift this index).
    native_visibility = _bom_mutable_visibility_index(
        table, native_column, label="paper-drive widths"
    )
    original_hidden = _bom_column_hidden_at(
        table, native_visibility, native_column, label="paper-drive widths"
    )
    if original_hidden is not True:
        raise RuntimeError("paper-drive BOM native column hidden state is not proven")
    if (
        not widths
        or any(type(column) is not int or not 0 <= column < visible for column, _width in widths)
        or len({column for column, _width in widths}) != len(widths)
        or any(not math.isfinite(width) or width <= 0.0 for _column, width in widths)
    ):
        raise ValueError("paper-drive BOM width targets must be distinct visible columns")

    # Keep the hidden native-key column at 118 mm alongside the visible widths.
    targets = (*widths, (native_column, BOM_COLUMN_WIDTHS["description"]))

    def column_record(index: int, include_hidden: bool) -> tuple[Any, Any, Any]:
        return (
            table.GetColumnType3(index, include_hidden),
            table.GetColumnTitle2(index, include_hidden),
            table.DisplayedText2(0, index, include_hidden),
        )

    original_records = tuple(column_record(index, True) for index in range(len(physical)))
    all_visible = tuple((kind, False) for kind, _hidden in physical)

    def prove_all_visible() -> None:
        if _bom_physical_columns(table, label="paper-drive visible widths") != all_visible:
            raise RuntimeError("paper-drive BOM column visibility/order changed during width setup")
        for index, expected in enumerate(original_records):
            if column_record(index, True) != expected or column_record(index, False) != expected:
                raise RuntimeError(
                    f"paper-drive BOM physical/legacy column identity disagrees at {index}"
                )

    primary_error: BaseException | None = None
    try:
        # Width indices remain unversioned: author only in the all-visible window.
        table.SetColumnHidden(native_visibility, False)  # VT_VOID, not success.
        prove_all_visible()
        expected_widths = [float(table.GetColumnWidth(index)) for index in range(len(physical))]
        if any(not math.isfinite(width) or width <= 0.0 for width in expected_widths):
            raise RuntimeError("paper-drive BOM all-visible baseline widths are invalid")
        for column, width in targets:
            returned = float(table.SetColumnWidth(column, width, 0))
            if not math.isfinite(returned) or abs(returned - width) > 1e-6:
                raise RuntimeError(f"paper-drive BOM column {column} width was refused")
            expected_widths[column] = width
            actual_widths = tuple(
                float(table.GetColumnWidth(index)) for index in range(len(physical))
            )
            if any(
                not math.isfinite(actual) or abs(actual - expected) > 1e-6
                for actual, expected in zip(actual_widths, expected_widths, strict=True)
            ):
                raise RuntimeError(
                    f"paper-drive BOM column {column} width readback or native key width changed"
                )
        prove_all_visible()
    except BaseException as error:
        primary_error = error
        raise
    finally:
        try:
            # Also restore if exposing the native column raised after taking effect.
            table.SetColumnHidden(native_visibility, original_hidden)  # VT_VOID.
            if _bom_physical_columns(table, label="paper-drive restored widths") != physical:
                raise RuntimeError("paper-drive BOM native column hidden state was not restored")
            if tuple(column_record(index, True) for index in range(len(physical))) != original_records:
                raise RuntimeError("paper-drive BOM column identities changed while restoring visibility")
        except BaseException as error:
            if primary_error is None:
                raise
            primary_error.add_note(f"paper-drive BOM width visibility restoration also failed: {error!r}")


def _validate_bom(
    adapter: Any, table: Any, counts: Counter[str], *, configuration: str
) -> tuple[tuple[str, str], ...]:
    """Prove native row identities, associative Numbers and actual quantities."""
    table = _early_bound(table, "ITableAnnotation")
    rows = int(table.RowCount)
    columns = int(table.ColumnCount)
    if rows != len(BOM_PART_NUMBERS) + 1 or columns < 4:
        raise RuntimeError(
            f"paper-drive BOM is {rows}x{columns}; expected {len(BOM_PART_NUMBERS) + 1} rows"
        )
    if int(table.TotalRowCount) != rows or any(
        table.RowHidden(row) is not False for row in range(rows)
    ):
        raise RuntimeError("paper-drive BOM has hidden or unreadable physical rows")
    contents = tuple(
        tuple(
            str(table.DisplayedText2(row, column, True) or "").strip()
            for column in range(columns)
        )
        for row in range(rows)
    )
    header = tuple(cell.upper() for cell in contents[0])

    def column_named(predicate: Callable[[str], bool], label: str) -> int:
        matches = [index for index, cell in enumerate(header) if predicate(cell)]
        if len(matches) != 1:
            raise RuntimeError(
                f"paper-drive BOM has no unique {label} column: {header!r}"
            )
        return matches[0]

    item_column = column_named(lambda cell: cell.startswith("ITEM NO"), "ITEM NO.")
    part_column = column_named(lambda cell: cell == "PART NUMBER", "PART NUMBER")
    description_column = column_named(lambda cell: cell == "DESCRIPTION", "DESCRIPTION")
    quantity_column = column_named(lambda cell: cell.startswith("QTY"), "QTY.")
    _set_bom_column_widths(
        table,
        (
            (item_column, BOM_COLUMN_WIDTHS["item"]),
            (part_column, BOM_COLUMN_WIDTHS["part"]),
            (description_column, BOM_COLUMN_WIDTHS["description"]),
            (quantity_column, BOM_COLUMN_WIDTHS["quantity"]),
        ),
    )

    actual: dict[str, tuple[int, str, str, str]] = {}
    native_rows = bom_row_identities(
        table, configuration=configuration, component_identities=BOM_COMPONENT_IDENTITIES
    )
    for stem, row_index in native_rows.items():
        row = contents[row_index]
        actual[stem] = (row_index, row[item_column], row[description_column], row[quantity_column])
    if set(actual) != set(BOM_PART_NUMBERS):
        raise RuntimeError(
            f"paper-drive BOM identities {sorted(actual)!r} != {sorted(BOM_PART_NUMBERS)!r}"
        )
    items = {values[1] for values in actual.values()}
    if items != {str(item) for item in range(1, len(BOM_PART_NUMBERS) + 1)}:
        raise RuntimeError(
            f"paper-drive BOM item numbers {sorted(items)!r} are not contiguous"
        )
    for stem, item in SHARED_NUMBER_ITEMS.items():
        if actual[stem][1] != str(item):
            raise RuntimeError(
                f"paper-drive BOM item for {stem!r} is {actual[stem][1]!r}; the "
                f"steps print ITEM {item}"
            )
    for stem, (row_index, _item, description, quantity) in actual.items():
        number = BOM_PART_NUMBERS[stem]
        if contents[row_index][part_column] != number:
            raise RuntimeError(
                f"paper-drive associative Number for {stem!r} reads "
                f"{contents[row_index][part_column]!r}, expected {number!r}"
            )
        if description != BOM_DESCRIPTIONS[stem]:
            raise RuntimeError(f"paper-drive BOM description mismatch for {stem!r}")
        if quantity != str(counts[stem]):
            raise RuntimeError(
                f"paper-drive BOM quantity for {stem!r} is {quantity!r}, "
                f"model has {counts[stem]}"
            )
    for row in range(rows):
        table.SetRowHeight(row, BOM_ROW_HEIGHT, 0)
    rebuilt = adapter.currentModel.EditRebuild3()
    if not rebuilt:
        raise RuntimeError("paper-drive BOM rebuild failed")
    if int(table.RowCount) != rows or int(table.ColumnCount) != columns:
        raise RuntimeError("paper-drive BOM dimensions changed during its final rebuild")
    if int(table.TotalRowCount) != rows or any(
        table.RowHidden(row) is not False for row in range(rows)
    ):
        raise RuntimeError("paper-drive BOM physical row visibility changed during its final rebuild")
    bom_feature = _early_bound(table, "IBomTableAnnotation").BomFeature
    if bom_feature is None:
        raise RuntimeError("paper-drive BOM lost its native feature")
    bom_feature = _early_bound(bom_feature, "IBomFeature")
    grouping = int(bom_feature.PartConfigurationGrouping)
    one_item = bool(bom_feature.DisplayAsOneItem)
    if grouping != 3 or one_item:
        raise RuntimeError(
            "paper-drive BOM configuration grouping changed during its final rebuild: "
            f"grouping={grouping}, one_item={one_item}"
        )
    final_native_rows = bom_row_identities(
        table, configuration=configuration, component_identities=BOM_COMPONENT_IDENTITIES
    )
    if final_native_rows != native_rows:
        raise RuntimeError(
            "paper-drive BOM native associations changed during its final rebuild: "
            f"{native_rows!r} -> {final_native_rows!r}"
        )
    for stem, (row_index, *_rest) in actual.items():
        applied = str(table.DisplayedText2(row_index, part_column, True) or "").strip()
        if applied != BOM_PART_NUMBERS[stem]:
            raise RuntimeError(
                f"paper-drive BOM part number for {stem!r} reads {applied!r}"
            )
        final_row = tuple(
            str(table.DisplayedText2(row_index, column, True) or "").strip()
            for column in range(columns)
        )
        if final_row != contents[row_index]:
            raise RuntimeError(
                f"paper-drive BOM row for {stem!r} changed during its final rebuild: "
                f"{contents[row_index]!r} -> {final_row!r}"
            )
    validate_bom_number_property(
        table,
        configuration=configuration,
        label="paper-drive",
        expected_rows=len(BOM_PART_NUMBERS) + 1,
        occurrence_quantities=True,
    )
    return tuple((stem, actual[stem][1]) for stem in BOM_PART_NUMBERS)


def bom_extent_violations(
    anchor: tuple[float, float], width: float, height: float
) -> list[str]:
    """Contain a measured native piece clear of border, title and reference."""
    template = DRAWING_TEMPLATES[SPEC.layout]
    left, top = anchor
    right, bottom = left + width, top - height
    border = SHEET_INNER_BORDER_BOTTOM + BOM_BORDER_CLEARANCE
    tolerance = 1e-9  # floating-point arithmetic, not a paper-clearance allowance
    findings = []
    if left < border - tolerance or right > template.width_m - border + tolerance:
        findings.append("table crosses the inner side border")
    if top > template.height_m - border + tolerance or bottom < border - tolerance:
        findings.append("table crosses the inner top or bottom border")
    if (
        right > template.title_block_left_m
        and bottom < template.title_block_top_m + BOM_BORDER_CLEARANCE - tolerance
    ):
        findings.append("table enters the title block")
    if left < BOM_ANCHOR[0] + sum(BOM_COLUMN_WIDTHS.values()) and (
        bottom < BOM_REFERENCE_LIMITS[3] + BOM_BORDER_CLEARANCE - tolerance
    ):
        findings.append("table enters the assembly reference field")
    return findings


def bom_split_row(row_heights: Sequence[float], header_count: int) -> int:
    """Choose a horizontal split using every rebuilt row, including headers."""
    if header_count < 1 or len(row_heights) - header_count < 2:
        raise ValueError("paper-drive BOM needs a header and two data rows")
    if any(not math.isfinite(height) or height <= 0 for height in row_heights):
        raise ValueError("paper-drive BOM row heights are unreadable")
    width = sum(BOM_COLUMN_WIDTHS.values())
    header_height = sum(row_heights[:header_count])
    candidates = []
    for split_after in range(header_count, len(row_heights) - 1):
        first_height = sum(row_heights[:split_after + 1])
        second_height = header_height + sum(row_heights[split_after + 1:])
        if not bom_extent_violations(BOM_ANCHOR, width, first_height) and not (
            bom_extent_violations(BOM_SECOND_ANCHOR, width, second_height)
        ):
            candidates.append((abs(first_height - second_height), split_after))
    if not candidates:
        raise RuntimeError(
            "complete paper-drive BOM does not fit its two native fields: "
            f"rebuilt rows {tuple(height * 1000 for height in row_heights)!r} mm"
        )
    return min(candidates)[1]


def _bom_piece_grid_bounds(
    annotation: Any, *, row_heights: Sequence[float], piece: int
) -> tuple[float, float, float, float]:
    """Prove this fixed four-column piece from its actual displayed grid."""
    tolerance = 1e-7
    evidence: dict[str, Any] = {
        "piece": piece, "expected_rows": len(row_heights),
        "encoding": "GetLineAtIndex3: metadata[0:4], startXYZ[4:7], endXYZ[7:10]",
        "coordinate_contract": "untransformed sheet metres; native anchor and row readback checked",
        "lines": [],
    }
    try:
        if not 2 <= len(row_heights) <= 44 or any(
            not math.isfinite(height) or height <= 0.0 for height in row_heights
        ):
            raise RuntimeError("paper-drive BOM displayed grid native row heights are unreadable")
        evidence["native_row_heights_m"] = tuple(row_heights)
        position = tuple(float(value) for value in annotation.GetPosition())
        evidence["native_annotation_position_m"] = tuple(
            value if math.isfinite(value) else repr(value) for value in position
        )
        if (
            len(position) != 3 or any(not math.isfinite(value) for value in position)
            or abs(position[2]) > tolerance
        ):
            raise RuntimeError(f"paper-drive BOM position unreadable: {position!r}")
        raw_display = annotation.GetDisplayData()
        if raw_display is None:
            raise RuntimeError("paper-drive BOM displayed grid display data is unavailable")
        display = _early_bound(raw_display, "IDisplayData")
        count = display.GetLineCount()
        evidence["line_count"] = count
        if type(count) is not int or not 1 <= count <= 1024:
            raise RuntimeError("paper-drive BOM displayed grid line count is unsupported")
        horizontal: list[tuple[float, float, float]] = []
        vertical: list[tuple[float, float, float]] = []
        zero_length = []
        for index in range(count):
            raw_line = display.GetLineAtIndex3(index)
            try:
                if len(raw_line) != 10:
                    raise ValueError("native line record length is not ten")
                values = tuple(float(value) for value in raw_line)
            except (TypeError, ValueError, OverflowError) as error:
                evidence["malformed_line"] = {"index": index, "raw": repr(raw_line)[:512]}
                raise RuntimeError(
                    f"paper-drive BOM displayed grid line {index} is not a ten-value record"
                ) from error
            evidence["lines"].append(tuple(
                value if math.isfinite(value) else repr(value) for value in values
            ))
            if any(not math.isfinite(value) for value in values):
                raise RuntimeError(
                    f"paper-drive BOM displayed grid line {index} has non-finite values"
                )
            start, end = values[4:7], values[7:10]
            if start == end:
                zero_length.append(index)
                continue
            if abs(start[2]) > tolerance or abs(end[2]) > tolerance:
                raise RuntimeError("paper-drive BOM displayed grid has non-sheet Z coordinates")
            dx, dy = abs(start[0] - end[0]), abs(start[1] - end[1])
            if dx <= tolerance and dy <= tolerance:
                raise RuntimeError("paper-drive BOM displayed grid contains an ambiguous short nonzero line")
            if dy <= tolerance:
                horizontal.append((start[1], min(start[0], end[0]), max(start[0], end[0])))
            elif dx <= tolerance:
                vertical.append((start[0], min(start[1], end[1]), max(start[1], end[1])))
            else:
                raise RuntimeError("paper-drive BOM displayed grid has unsupported non-axis-aligned geometry")
        evidence["zero_length_line_indices"] = zero_length

        def coordinates(values: list[float]) -> tuple[float, ...]:
            representatives: list[float] = []
            for value in sorted(values):
                # Each cluster stays anchored to its first observed coordinate.
                if not representatives or value - representatives[-1] > tolerance:
                    representatives.append(value)
            return tuple(representatives)

        xs = coordinates([coordinate for coordinate, _start, _end in vertical])
        ys = coordinates([coordinate for coordinate, _start, _end in horizontal])
        evidence["x_boundaries_m"], evidence["y_boundaries_m"] = xs, ys
        if len(xs) != 5 or len(ys) != len(row_heights) + 1:
            raise RuntimeError(
                "paper-drive BOM displayed grid boundary counts are "
                f"{len(xs)}x{len(ys)}; expected 5x{len(row_heights) + 1}"
            )

        def prove_coverage(
            segments: list[tuple[float, float, float]],
            boundaries: tuple[float, ...], lower: float, upper: float, direction: str,
        ) -> None:
            if any(
                start < lower - tolerance or end > upper + tolerance
                for _coordinate, start, end in segments
            ):
                raise RuntimeError(
                    f"paper-drive BOM displayed grid has outlying {direction} boundary geometry"
                )
            for boundary in boundaries:
                reached = lower
                for start, end in sorted(
                    (start, end) for coordinate, start, end in segments
                    if abs(coordinate - boundary) <= tolerance
                ):
                    if start > reached + tolerance:
                        break
                    reached = max(reached, end)
                if reached < upper - tolerance:
                    raise RuntimeError(
                        f"paper-drive BOM displayed grid has incomplete {direction} boundary coverage"
                    )

        prove_coverage(horizontal, ys, xs[0], xs[-1], "horizontal")
        prove_coverage(vertical, xs, ys[0], ys[-1], "vertical")
        widths = tuple(right - left for left, right in zip(xs, xs[1:]))
        heights = tuple(
            ys[index + 1] - ys[index] for index in range(len(ys) - 2, -1, -1)
        )
        bounds = (xs[0], ys[0], xs[-1], ys[-1])
        evidence.update({
            "bounds_m": bounds, "column_widths_m": widths, "row_heights_m": heights,
        })
        if any(
            abs(actual - expected) > 1e-6
            for actual, expected in zip(widths, BOM_COLUMN_WIDTHS.values(), strict=True)
        ):
            raise RuntimeError("paper-drive BOM displayed grid column widths changed")
        if any(
            abs(actual - expected) > 1e-6
            for actual, expected in zip(heights, row_heights, strict=True)
        ):
            raise RuntimeError(
                "paper-drive BOM displayed grid row heights disagree with native split rows"
            )
        if abs(bounds[0] - position[0]) > 1e-6 or abs(bounds[3] - position[1]) > 1e-6:
            raise RuntimeError("paper-drive BOM displayed grid does not match its native annotation anchor")
        return bounds
    except Exception as error:
        evidence["error"] = f"{type(error).__name__}: {error}"[:512]
        raise
    finally:
        try:
            _telemetry.info("drawing.pd_bom_grid " + json.dumps(evidence, separators=(",", ":")))
        except Exception:
            pass  # Native geometry failures must survive observational logging.


def _assert_bom_pieces(
    pieces: Sequence[Any], *, header_count: int, total_rows: int,
    configuration: str | None = None,
    expected_snapshot: BomSnapshot | None = None,
) -> None:
    """Read split ranges and physical extents; every logical data row survives."""
    if len(pieces) != 2:
        raise RuntimeError("paper-drive BOM split needs exactly two native pieces")
    membership: Counter[int] = Counter()
    findings = []
    validated_pieces = []
    if expected_snapshot is not None and (
        configuration is None
        or tuple(row[0] for row in expected_snapshot) != tuple(range(header_count, total_rows))
    ):
        raise RuntimeError("paper-drive BOM validated snapshot has invalid row coverage")
    for raw in pieces:
        piece = _early_bound(raw, "ITableAnnotation")
        info = tuple(piece.GetSplitInformation(0, 0, 0, 0))
        if len(info) != 5:
            raise RuntimeError(f"paper-drive BOM split information unreadable: {info!r}")
        direction, _index, count, start, end = (int(value) for value in info)
        if direction != 1 or not (0 <= start <= end < total_rows):
            raise RuntimeError(f"paper-drive BOM split range invalid: {info!r}")
        data_rows = tuple(range(max(start, header_count), end + 1))
        membership.update(data_rows)
        validated_pieces.append((piece, (direction, _index, count, start, end), data_rows))
    if membership != Counter(range(header_count, total_rows)):
        raise RuntimeError("paper-drive BOM split: split pieces omit or repeat logical data rows")
    for index, (piece, info, data_rows) in enumerate(validated_pieces):
        _direction, _native_index, count, start, end = info
        _telemetry.event(
            "drawing.bom_piece_row_range", piece=index + 1,
            split_information=info, configuration=configuration,
        )
        if configuration is not None:
            current = validate_bom_number_property(
                piece,
                configuration=configuration,
                label=f"paper-drive split BOM piece {index + 1}",
                row_indices=data_rows,
                occurrence_quantities=True,
            )
            if expected_snapshot is not None and current != tuple(
                row for row in expected_snapshot if row[0] in data_rows
            ):
                raise RuntimeError(
                    "paper-drive split BOM native membership or quantities changed"
                )
        rows = sorted({*range(header_count), *range(start, end + 1)})
        row_heights = tuple(float(piece.GetRowHeight(row)) for row in rows)
        raw_annotation = piece.GetAnnotation()
        if raw_annotation is None:
            raise RuntimeError("paper-drive BOM split annotation is unavailable")
        annotation = _early_bound(raw_annotation, "IAnnotation")
        left, bottom, right, top = _bom_piece_grid_bounds(
            annotation, row_heights=row_heights, piece=index + 1
        )
        anchor = (left, top)
        width, height = right - left, top - bottom
        violations = bom_extent_violations(anchor, width, height)
        expected_anchor = (BOM_ANCHOR, BOM_SECOND_ANCHOR)[index]
        if any(
            abs(anchor[axis] - expected_anchor[axis]) > 1e-6
            for axis in range(2)
        ):
            violations.append("table moved outside its assigned column")
        if abs(width - sum(BOM_COLUMN_WIDTHS.values())) > 1e-6:
            violations.append("table column widths changed after splitting")
        _telemetry.event(
            "drawing.bom_piece", piece=index + 1, split_count=count, split_range=(start, end),
            anchor_mm=(anchor[0] * 1000, anchor[1] * 1000),
            width_mm=width * 1000, height_mm=height * 1000,
            violations=tuple(violations),
        )
        findings.extend(violations)
    if findings:
        raise RuntimeError("paper-drive BOM split: " + "; ".join(findings))


def _split_bom(
    adapter: Any, table: Any, *, configuration: str | None = None,
    expected_snapshot: BomSnapshot | None = None,
) -> tuple[Any, Any]:
    """Keep one native logical parts list, displayed as two complete pieces."""
    table = _early_bound(table, "ITableAnnotation")
    header_count = int(table.GetHeaderCount())
    total_rows = int(table.RowCount)
    heights = tuple(float(table.GetRowHeight(row)) for row in range(total_rows))
    split_after = bom_split_row(heights, header_count)
    second = table.Split(2, split_after)  # swTableSplit_AfterRow
    if second is None:
        raise RuntimeError(f"paper-drive BOM split after row {split_after} failed")
    second = _early_bound(second, "ITableAnnotation")
    annotation = _early_bound(second.GetAnnotation(), "IAnnotation")
    if not annotation.SetPosition(*BOM_SECOND_ANCHOR, 0.0):
        raise RuntimeError("paper-drive BOM second piece refused its position")
    rebuild_drawing(adapter, label="paper-drive BOM split")
    pieces = (table, second)
    _assert_bom_pieces(
        pieces, header_count=header_count, total_rows=total_rows,
        configuration=configuration,
        expected_snapshot=expected_snapshot,
    )
    return pieces




def _place_assembled_sheet(adapter: Any) -> Any:
    """Front, right and isometric of the whole drive; returns the isometric,
    centred so its balloon ring keeps inside ISO_RING_LIMITS."""
    _activate_sheet(adapter, SHEET_NAMES[0])
    views: dict[str, Any] = {}
    for orientation, center in (
        ("*Front", FRONT_CENTER),
        ("*Right", RIGHT_CENTER),
        ("*Isometric", ISO_CENTER),
    ):
        view = place_view(
            adapter, str(SOURCE), orientation, *center, scale=ASSEMBLED_SCALE
        )
        views[orientation] = view
        # The isometric is the drawing's full-detail view.
        role = ViewRole.FULL_DETAIL if orientation == "*Isometric" else ViewRole.PLAIN
        apply_view_configuration(
            adapter, view, role=role, label=f"paper drive {orientation}"
        )
        if orientation != "*Isometric":
            # Hide the loose spare T18 and spare shims in orthographic views where they
            # read as an unlabelled edge-on bar; the isometric shows and balloons them.
            view = set_drawing_view_instance_visibility(
                adapter,
                view,
                frozenset({SPARE_INSTANCE, *SPARE_SHIM_INSTANCES}),
                mode="hide",
                label=f"paper drive {orientation} spare",
            )
            views[orientation] = view
    _mark_parent_views(adapter, views["*Front"], views["*Right"])
    view = views["*Isometric"]
    label = "sheet 1 isometric"
    scale, outline = step_down_to_fit(
        _native_outline_at(adapter, view, ASSEMBLED_SCALE, label=label),
        ISO_SCALE_LADDER,
        ISO_RING_LIMITS,
        name=label,
    )
    shift = ring_fit_shift(outline, ISO_RING_LIMITS, name=label)
    _shift_view(adapter, view, shift, label=f"{label} ring fit")
    _place_sheet_note(
        adapter,
        SHEET_NAMES[0],
        ASSEMBLED_CAPTIONS[scale],
        ASSEMBLED_CAPTION_XY,
        label="assembled-views caption",
    )
    return view


def _view_outline(view: Any) -> Box:
    outline = tuple(float(value) for value in _early_bound(view, "IView").GetOutline())
    if len(outline) != 4 or outline[2] <= outline[0] or outline[3] <= outline[1]:
        raise RuntimeError(f"view has an invalid outline {outline!r}")
    return outline


def _shift_view(
    adapter: Any, view: Any, delta: tuple[float, float], *, label: str
) -> None:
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


def _link_view_to_bom(view: Any, table: Any, *, label: str) -> None:
    """Number ``view``'s balloons from the BOM table inserted on another view."""
    bom = _early_bound(table, "IBomTableAnnotation")
    feature = _early_bound(bom.BomFeature, "IBomFeature")
    name = str(feature.Name or "")
    if not name:
        raise RuntimeError("paper-drive BOM feature has no name")
    view = _early_bound(view, "IView")
    if not view.SetKeepLinkedToBOM(True, name):
        raise RuntimeError(f"{label}: SetKeepLinkedToBOM({name!r}) returned false")
    if (
        not bool(view.GetKeepLinkedToBOM())
        or str(view.GetKeepLinkedToBOMName() or "") != name
    ):
        raise RuntimeError(f"{label}: view is not linked to BOM {name!r}")


def _assert_bom_balloon_configuration(view: Any, *, label: str) -> None:
    """Read actual post-operation membership; never coerce a view to fit the BOM."""
    actual = _early_bound(view, "IView").ReferencedConfiguration
    if actual != BOM_CONFIGURATION:
        raise RuntimeError(
            f"{label}: balloon view configuration {actual!r}, expected {BOM_CONFIGURATION!r}"
        )


def _assert_bom_balloon_items(
    landings: Sequence[BalloonLanding], items: dict[str, str],
) -> None:
    """Re-read every native balloon after the final rebuild, including repeated stems."""
    for landing in landings:
        actual = str(_early_bound(landing.note, "INote").GetBomBalloonText(True) or "").strip()
        expected = items[landing.stem]
        if actual != expected:
            raise RuntimeError(
                f"{landing.label}: settled {landing.stem} ({landing.instance}) "
                f"resolved item {actual}, expected {expected}"
            )


def _place_bom_sheet(
    adapter: Any, counts: Counter[str]
) -> tuple[list[Any], Any, dict[str, str], tuple[Any, Any], BomSnapshot]:
    """BOM of the whole drive; the transgear isometric balloons every
    transgear family it can reach. Returns landings, the logical table, its
    (stem: item) numbers, pieces and validated snapshot."""
    _activate_sheet(adapter, SHEET_NAMES[-1])
    reference = place_view(
        adapter, str(SOURCE), "*Isometric", *BOM_REFERENCE_CENTER,
        scale=BOM_REFERENCE_SCALE,
    )
    set_high_quality_shaded_with_edges(adapter, reference, label="BOM reference")
    apply_view_configuration(adapter, reference, label="BOM reference")
    outline = _view_outline(reference)
    if not (
        BOM_REFERENCE_LIMITS[0] <= outline[0] < outline[2] <= BOM_REFERENCE_LIMITS[2]
        and BOM_REFERENCE_LIMITS[1] <= outline[1] < outline[3] <= BOM_REFERENCE_LIMITS[3]
    ):
        raise RuntimeError(f"paper-drive BOM reference leaves its field: {outline!r}")
    _place_sheet_note(
        adapter, SHEET_NAMES[-1], BOM_SHEET_CAPTION, BOM_REFERENCE_CAPTION_XY,
        label="BOM reference caption",
    )
    # Insert the complete model's BOM on its own sheet; view-only isolation
    # on sheet 2 cannot alter this reference or the logical parts list.
    table = insert_bom_table(
        adapter,
        reference,
        anchor_xy=BOM_ANCHOR,
        expected_components=tuple(BOM_PART_NUMBERS),
        descriptions=BOM_DESCRIPTIONS,
        component_identities=BOM_COMPONENT_IDENTITIES,
        part_number_property="Number",
        configuration_grouping="same-name",
        configuration=BOM_CONFIGURATION,
        label="paper-drive",
    )
    bom_configuration = BOM_CONFIGURATION
    items = dict(
        _validate_bom(
            adapter, table, counts, configuration=bom_configuration
        )
    )
    _activate_sheet(adapter, SHEET_NAMES[1])
    label = "transgear isometric"
    view = place_view(
        adapter, str(SOURCE), "*Isometric", *TRANSGEAR_VIEW_CENTER,
        scale=TRANSGEAR_VIEW_SCALE,
    )
    set_high_quality_shaded_with_edges(adapter, view, label=label)
    apply_view_configuration(adapter, view, label=label)
    _link_view_to_bom(view, table, label=label)
    view = set_drawing_view_instance_visibility(adapter, view, TRANSGEAR_INSTANCES, mode="show", label=label)
    if dict(
        _validate_bom(adapter, table, counts, configuration=bom_configuration)
    ) != items:
        raise RuntimeError(
            "paper-drive BOM items moved when the transgear view was isolated"
        )
    bom_snapshot = validate_bom_number_property(
        table,
        configuration=bom_configuration,
        label="paper-drive pre-split BOM",
        expected_rows=len(BOM_PART_NUMBERS) + 1,
        occurrence_quantities=True,
    )
    _activate_sheet(adapter, SHEET_NAMES[-1])
    pieces = _split_bom(
        adapter, table, configuration=bom_configuration,
        expected_snapshot=bom_snapshot,
    )
    _activate_sheet(adapter, SHEET_NAMES[1])
    # Fit the view ring before adding balloons, then verify actual view
    # configuration readback instead of assuming creation policy held.
    _shift_view(
        adapter, view, transgear_view_shift(_view_outline(view)), label=f"{label} ring fit"
    )
    iso_items, _exploded_items = transgear_balloon_items(items)
    iso_label = "paper-drive transgear BOM coverage"
    _assert_bom_balloon_configuration(view, label=iso_label)
    landings = add_component_bom_balloons(
        adapter,
        view,
        items=iso_items,
        anchors=TRANSGEAR_BALLOON_ANCHORS,
        label=iso_label,
        margin=BALLOON_MARGIN,
    )
    # Swap ring slots where off-depth attachments cross leaders in angular order.
    _uncross_ring(adapter, landings, label=iso_label)
    _place_sheet_note(
        adapter,
        SHEET_NAMES[1],
        TRANSGEAR_CAPTION,
        TRANSGEAR_CAPTION_XY,
        label="transgear caption",
    )
    return landings, table, items, pieces, bom_snapshot


def _pivot_sheet_points(
    adapter: Any,
    view: Any,
    points_mm: Sequence[tuple[float, float, float]],
    *,
    label: str,
) -> list[tuple[float, float]]:
    """Sheet points of ``points_mm``, in the pivot screw's part frame (mm)."""
    leaf = _shown_instances(
        _view_component_leaves(adapter, view, label=label),
        "pd-vn-transgear-pivot-screw",
        BalloonAnchor(instance=PIVOT_SCREW_INSTANCE),
        label=label,
    )[0]
    return model_points_in_view(
        adapter,
        view,
        _anchor_model_points(
            adapter,
            leaf,
            tuple(tuple(value / 1000.0 for value in point) for point in points_mm),
            _view_explode_offsets(adapter, view, label=label),
            stem="pd-vn-transgear-pivot-screw",
            label=label,
        ),
        label=label,
    )


def _centre_pivot_view(
    adapter: Any, view: Any, target: tuple[float, float], *, label: str
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Shift ``view`` until the pivot stack's midpoint sits on ``target``;
    return the sheet points of the screw's head top and the bar's front
    face on its axis, read after the shift."""
    points = (
        PIVOT_VIEW_CENTRE_MM,
        (0.0, pivot_screw.HEAD_H, 0.0),
        (0.0, PIVOT_FRONT_FACE_Y, 0.0),
    )
    centre = _pivot_sheet_points(adapter, view, points, label=label)[0]
    _shift_view(
        adapter,
        view,
        (target[0] - centre[0], target[1] - centre[1]),
        label=f"{label} centre",
    )
    centre, head, front = _pivot_sheet_points(adapter, view, points, label=label)
    if math.dist(centre, target) > 1e-4:
        raise RuntimeError(f"{label}: centre sits at {centre!r}, not {target!r}")
    return head, front


def _check_axis_down_the_sheet(
    head: tuple[float, float], front: tuple[float, float], *, label: str
) -> None:
    if abs(head[0] - front[0]) > 1e-5 or head[1] <= front[1]:
        raise RuntimeError(
            f"{label}: the screw's axis runs {head!r} -> {front!r}, not down the sheet"
        )


def _pivot_section_cut_points(
    adapter: Any,
    section: Any,
    tips: Sequence[tuple[str, float, float]],
    *,
    label: str,
) -> list[tuple[float, float]]:
    """Sheet points of ``(side, y, r)`` tips on the section's cut plane in
    the screw's frame (mm): ``r`` off the axis, "right" or "left" of it."""
    origin, along_x, along_z = _pivot_sheet_points(
        adapter,
        section,
        ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        label=label,
    )
    # The screw may sit at any angle about its axis. A radial direction
    # (a, 0, b) moves the sheet a*hx + b*hz across; the one along (hx, hz)
    # moves it furthest, which is the radial line in the cut plane, at full
    # view scale, and positive is right of the axis.
    hx, hz = along_x[0] - origin[0], along_z[0] - origin[0]
    reach = math.hypot(hx, hz)
    full = PIVOT_SECTION_SCALE[0] / PIVOT_SECTION_SCALE[1] / 1000.0
    if abs(reach - full) > 0.01 * full:
        raise RuntimeError(
            f"{label}: 1 mm across the screw reads {reach:.6f} m on the sheet, "
            f"not {full:.6f}: the cut plane does not hold the screw's axis"
        )
    across = (hx / reach, hz / reach)
    points = [
        (
            across[0] * r * (1.0 if side == "right" else -1.0),
            y,
            across[1] * r * (1.0 if side == "right" else -1.0),
        )
        for side, y, r in tips
    ]
    return _pivot_sheet_points(adapter, section, points, label=label)


def _balloon_pivot_section(
    adapter: Any, section: Any, items: dict[str, str], *, label: str
) -> None:
    """Point one item-number balloon into each part's cut face
    (PIVOT_BALLOON_TIPS), in a column each side of the section's circle."""
    tips = _pivot_section_cut_points(
        adapter,
        section,
        [(side, y, r) for _stem, side, y, r in PIVOT_BALLOON_TIPS],
        label=label,
    )
    cx = PIVOT_SECTION_CENTER[0]
    placed: list[tuple[str, Any, tuple[float, float]]] = []
    for side, x in (
        ("left", cx - PIVOT_SECTION_RADIUS - PIVOT_BALLOON_GAP),
        ("right", cx + PIVOT_SECTION_RADIUS + PIVOT_BALLOON_GAP),
    ):
        column = sorted(
            (
                (tip, stem)
                for (stem, tip_side, _y, _r), tip in zip(PIVOT_BALLOON_TIPS, tips)
                if tip_side == side
            ),
            key=lambda pair: -pair[0][1],
        )
        for tip, _stem in column:
            if (tip[0] < cx) != (side == "left"):
                raise RuntimeError(f"{label}: a {side} tip {tip!r} is across the axis")
        heights = spread_balloon_column(
            [tip[1] for tip, _stem in column], PIVOT_BALLOON_PITCH
        )
        for (tip, stem), y in zip(column, heights):
            note = _early_bound(
                add_leader_note(
                    adapter,
                    items[stem],
                    text_xy=(x, y),
                    attach_xy=tip,
                    label=f"{label} {stem}",
                    view=section,
                ),
                "INote",
            )
            if not note.SetBalloon(_SW_BALLOON_CIRCULAR, _SW_BALLOON_FIT_2_CHARS):
                raise RuntimeError(f"{label}: {stem}'s balloon style was refused")
            placed.append((stem, note, tip))
    rebuild_drawing(adapter, label=f"{label} balloons")
    # Read back after the rebuild: still a balloon, its leader still ending
    # on the cut face it names.
    for stem, note, tip in placed:
        if not note.HasBalloon():
            raise RuntimeError(f"{label}: {stem}'s note reads no balloon")
        points = list(
            _early_bound(note.GetAnnotation(), "IAnnotation").GetLeaderPointsAtIndex(0)
            or ()
        )
        if len(points) < 6 or math.dist((points[-3], points[-2]), tip) > 0.001:
            raise RuntimeError(
                f"{label}: {stem}'s balloon leader ends at {points[-3:-1]!r}, "
                f"not on its cut face at {tip!r}"
            )


def _place_pivot_view(adapter: Any, items: dict[str, str]) -> None:
    """Sheet 2's hanger pivot: a 1:1 locator of the step-13 stack from above,
    cut along the screw's axis into SECTION A-A at 2:1, both cropped to
    circles on the stack, the section ballooned part by part."""
    label = "hanger pivot locator"
    _activate_sheet(adapter, SHEET_NAMES[1])
    locator = _early_bound(
        place_view(
            adapter,
            str(SOURCE),
            PIVOT_VIEW_ORIENTATION,
            *PIVOT_LOCATOR_CENTER,
            scale=PIVOT_LOCATOR_SCALE,
        ),
        "IView",
    )
    apply_view_configuration(adapter, locator, label=label)
    locator = set_drawing_view_instance_visibility(adapter, locator, PIVOT_VIEW_INSTANCES, mode="show", label=label)
    head, front = _centre_pivot_view(
        adapter, locator, PIVOT_LOCATOR_CENTER, label=label
    )
    # The cutting line is drawn vertically through the circle's centre: the
    # *Top locator must lay the screw's axis down the sheet, head up.
    _check_axis_down_the_sheet(head, front, label=label)
    _crop_to_circle(
        adapter, locator, PIVOT_LOCATOR_CENTER, PIVOT_LOCATOR_RADIUS, label=label
    )
    set_hidden_lines_removed(adapter, locator)
    section_label = "hanger pivot section"
    section = create_section_view(
        adapter,
        locator,
        line_start=(PIVOT_LOCATOR_CENTER[0], PIVOT_LOCATOR_CENTER[1] + PIVOT_CUT_HALF),
        line_end=(PIVOT_LOCATOR_CENTER[0], PIVOT_LOCATOR_CENTER[1] - PIVOT_CUT_HALF),
        view_xy=PIVOT_SECTION_CENTER,
        section_label=PIVOT_SECTION_LABEL,
        scale=PIVOT_SECTION_SCALE,
        label=section_label,
    )
    section = set_drawing_view_instance_visibility(adapter, section, PIVOT_VIEW_INSTANCES, mode="show", label=section_label)
    head, front = _centre_pivot_view(
        adapter, section, PIVOT_SECTION_CENTER, label=section_label
    )
    # Balloon columns sit left and right of the vertical screw axis (up/down
    # polarity does not affect column layout).
    if abs(head[0] - front[0]) > 1e-5:
        raise RuntimeError(
            f"{section_label}: the screw's axis runs {head!r} -> {front!r}, "
            "not vertically"
        )
    _crop_to_circle(
        adapter,
        section,
        PIVOT_SECTION_CENTER,
        PIVOT_SECTION_RADIUS,
        label=section_label,
    )
    set_hidden_lines_removed(adapter, section)
    position_section_caption(
        adapter, section, PIVOT_SECTION_CAPTION_XY, label=section_label
    )
    _balloon_pivot_section(
        adapter, section, items, label="paper-drive hanger pivot balloons"
    )
    _place_sheet_note(
        adapter,
        SHEET_NAMES[1],
        PIVOT_LOCATOR_CAPTION,
        PIVOT_LOCATOR_CAPTION_XY,
        label="hanger pivot locator caption",
    )


def _sketch_view_circle(
    adapter: Any,
    view: Any,
    centre: tuple[float, float],
    radius: float,
    *,
    label: str,
    direct: bool = False,
) -> None:
    """Sketch a sheet circle in ``view``'s own sketch, left selected
    (draw_mg_magnifier_assembly's detail crop).

    ``direct`` writes it straight to the sketch database, read back: screen-
    space inference snapped a detail boundary drawn over model edges to a
    smaller circle (DETAIL H) or none at all (DETAIL L) in run
    20261117T144118108Z-771678f99db440ccbcec03874c9b1aca."""
    view = _early_bound(view, "IView")
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(
        view_name(adapter, view)
    ):
        raise RuntimeError(f"{label}: failed to activate the view for its circle")
    adapter.currentModel.ClearSelection2(True)
    sketch = _early_bound(view.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (centre, (centre[0] + radius, centre[1])):
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    previous = bool(manager.AddToDB)
    manager.AddToDB = direct
    try:
        circle = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous
    if circle is None:
        raise RuntimeError(f"{label}: failed to sketch the circle")
    if direct:
        drawn_centre, drawn_radius = native_circle_geometry(circle, label=label)
        intended = math.dist(points[0][:2], points[1][:2])
        if (
            math.dist(drawn_centre[:2], points[0][:2]) > 1e-3 * intended
            or abs(drawn_radius - intended) > 1e-3 * intended
        ):
            raise RuntimeError(
                f"{label}: circle drew at {drawn_centre!r} r {drawn_radius}, "
                f"not {points[0]!r} r {intended}"
            )


def _crop_to_circle(
    adapter: Any, view: Any, centre: tuple[float, float], radius: float, *, label: str
) -> None:
    """Crop ``view`` to a sheet circle: Crop2 while the sketched circle is
    still selected."""
    view = _early_bound(view, "IView")
    _sketch_view_circle(adapter, view, centre, radius, label=label)
    status = int(view.Crop2(False, False, 1))
    adapter.currentModel.ClearSelection2(True)
    adapter.currentModel.EditRebuild3()
    view.UpdateViewDisplayGeometry()
    cropped = bool(view.IsCropped())
    if status != CROP_NO_ERROR or not cropped:
        raise RuntimeError(
            f"{label}: not cropped: Crop2 status {status}, IsCropped {cropped}"
        )


def _mark_parent_views(adapter: Any, front: Any, right: Any) -> None:
    """Sheet 1's front and right views locate the lettered views: DETAIL K's
    and DETAIL P's boundaries on the front view, DETAIL E's and DETAIL M's on
    the right view, each lettered in clear sheet with a pointer to its rim;
    VIEW B's viewing arrow points down onto the arm's pivot in the front
    view. M and P are the SETTING DETAILS sheet's reference views (#3110);
    their circles, drawn over model edges, go straight to the sketch database
    (_sketch_view_circle)."""
    views = {"*Front": front, "*Right": right}
    for parent, letter, model_mm, radius, offset, direct in (
        (
            front, KNOB_SETTING_VIEW_NAME[-1], KNOB_SETTING_MODEL_CENTRE,
            KNOB_SETTING_PARENT_RADIUS, KNOB_SETTING_LETTER_OFFSET, False,
        ),
        (
            right, CLUSTER_FLOAT_VIEW_NAME[-1], CLUSTER_FLOAT_MODEL_CENTRE,
            CLUSTER_FLOAT_PARENT_RADIUS, CLUSTER_FLOAT_LETTER_OFFSET, False,
        ),
        *(
            (
                views[reference.orientation], reference.letter, reference.model_centre,
                setting_parent_sheet1_radius(reference), reference.sheet1_letter_offset,
                True,
            )
            for reference in SETTING_PARENTS
        ),
    ):
        label = f"sheet 1 view {letter} boundary"
        centre = model_point_in_view(
            adapter, parent, tuple(value / 1000.0 for value in model_mm), label=label
        )
        _sketch_view_circle(adapter, parent, centre, radius, label=label, direct=direct)
        adapter.currentModel.ClearSelection2(True)
        adapter.currentModel.EditRebuild3()
        text, tip = detail_letter_pointer(centre, radius, offset)
        add_leader_note(
            adapter, letter, text_xy=text, attach_xy=tip, label=label, view=parent
        )
    label = f"sheet 1 view {PIVOT_LOCATOR_LETTER} arrow"
    pivot = model_point_in_view(
        adapter, front, (knob_setting.P_XY[0] / 1000.0, knob_setting.P_XY[1] / 1000.0, 0.0),
        label=label,
    )
    tip, text = viewing_arrow_xy(pivot)
    add_leader_note(
        adapter, PIVOT_LOCATOR_LETTER, text_xy=text, attach_xy=tip, label=label, view=front
    )
    rebuild_drawing(adapter, label="sheet 1 view letters")


def _balloon_assembled_sheet(
    adapter: Any, iso: Any, table: Any, items: dict[str, str]
) -> list[Any]:
    """The chain and the spare T18 on sheet 1's isometric."""
    _activate_sheet(adapter, SHEET_NAMES[0])
    _link_view_to_bom(iso, table, label="sheet 1 isometric")
    _assert_bom_balloon_configuration(iso, label="paper-drive sheet 1 BOM coverage")
    return add_component_bom_balloons(
        adapter,
        iso,
        items=assembled_balloon_items(items),
        anchors=ASSEMBLED_BALLOON_ANCHORS,
        label="paper-drive sheet 1 BOM coverage",
        margin=BALLOON_MARGIN,
    )


def _place_transgear_exploded_sheet(
    adapter: Any, table: Any, items: dict[str, str]
) -> list[Any]:
    """The builder's PAPER_DRIVE_EXPLODED in two isometric views, the hanger
    and knob stack in one and the disc cluster in the other, each family
    ballooned once. Both views fit their fields before any balloon exists."""
    sheet = SHEET_NAMES[2]
    _activate_sheet(adapter, sheet)
    views = []
    for group in TRANSGEAR_EXPLODED_GROUPS:
        label = group.label
        view = place_view(
            adapter,
            str(SOURCE),
            TRANSGEAR_EXPLODED_ORIENTATION,
            *group.center,
            scale=TRANSGEAR_EXPLODED_SCALE,
        )
        set_high_quality_shaded_with_edges(adapter, view, label=label)
        configuration = apply_view_configuration(
            adapter, view, role=ViewRole.FULL_DETAIL, label=label
        )
        set_view_exploded_state(
            adapter, view, True, configuration=configuration, label=label
        )
        view = set_drawing_view_instance_visibility(adapter, view, exploded_group_instances(group), mode="show", label=label)
        # Fixed scale (never stepped down): verify fit against the placed outline.
        shift = exploded_ring_shift(_view_outline(view), group)
        _shift_view(adapter, view, shift, label=f"{label} ring fit")
        _link_view_to_bom(view, table, label=label)
        views.append((group, view))
    _iso_items, exploded_items = transgear_balloon_items(items)
    # Both views reference the same configuration's explode, whose offsets
    # cover every moved instance: read them once.
    offsets = _view_explode_offsets(
        adapter, views[0][1], label="paper-drive transgear exploded offsets"
    )
    landings: list[Any] = []
    for group, view in views:
        balloons_label = f"paper-drive transgear {group.label} BOM coverage"
        _assert_bom_balloon_configuration(view, label=balloons_label)
        group_landings = add_component_bom_balloons(
            adapter,
            view,
            items=tuple(pair for pair in exploded_items if pair[0] in group.stems),
            anchors=TRANSGEAR_BALLOON_ANCHORS,
            label=balloons_label,
            margin=BALLOON_MARGIN,
            explode_offsets=offsets,
        )
        _uncross_ring(adapter, group_landings, label=balloons_label)
        landings += group_landings
    _place_sheet_note(
        adapter,
        sheet,
        TRANSGEAR_EXPLODED_CAPTION,
        TRANSGEAR_EXPLODED_CAPTION_XY,
        label="transgear exploded caption",
    )
    return landings


def _place_exploded_sheet(
    adapter: Any, table: Any, items: dict[str, str], notes: StepNotes,
) -> list[Any]:
    """The builder's PAPER_DRIVE_EXPLODED, only the platen-and-support
    families shown, each ballooned once; their steps left of it."""
    _activate_sheet(adapter, SHEET_NAMES[3])
    label = "platen and support exploded"
    view = place_view(
        adapter, str(SOURCE), "*Isometric", *EXPLODED_CENTER, scale=EXPLODED_SCALE
    )
    set_high_quality_shaded_with_edges(adapter, view, label=label)
    configuration = apply_view_configuration(
        adapter, view, role=EXPLODED_VIEW_ROLE, label=label
    )
    set_view_exploded_state(
        adapter, view, True, configuration=configuration, label=label
    )
    view = isolate_drawing_view_components(adapter, view, visible_stems=explode.SHOWN_STEMS, label=label)
    scale, outline = step_down_to_fit(
        _native_outline_at(adapter, view, EXPLODED_SCALE, label=label),
        EXPLODED_SCALE_LADDER,
        EXPLODED_RING_LIMITS,
        name=label,
    )
    shift = ring_fit_shift(outline, EXPLODED_RING_LIMITS, name=label)
    _shift_view(adapter, view, shift, label=f"{label} ring fit")
    _link_view_to_bom(view, table, label=label)
    _assert_bom_balloon_configuration(view, label="paper-drive platen BOM coverage")
    landings = add_component_bom_balloons(
        adapter,
        view,
        items=platen_balloon_items(items),
        anchors=PLATEN_BALLOON_ANCHORS,
        label="paper-drive platen BOM coverage",
        margin=BALLOON_MARGIN,
    )
    _place_sheet_note(
        adapter, SHEET_NAMES[3], notes.platen_steps, PLATEN_NOTE_XY, label="platen steps"
    )
    _place_sheet_note(
        adapter,
        SHEET_NAMES[3],
        EXPLODED_CAPTIONS[scale],
        notes.exploded_caption_xy,
        label="exploded-view caption",
    )
    return landings


def _place_knob_setting_view(adapter: Any) -> None:
    """Sheet 6's DETAIL K: the arm and plate from the machine front at
    1:1, cropped on S-K's midpoint, carrying the assembly's set band S to N
    and its two K setting dimensions from S (pd_paper_drive_knob_setting_spec)
    that the arm-plate-located step cites."""
    label = "knob setting view"
    _activate_sheet(adapter, KNOB_SETTING_SHEET)
    view = _early_bound(
        place_view(
            adapter, str(SOURCE), "*Front", *KNOB_SETTING_CENTER, scale=KNOB_SETTING_SCALE
        ),
        "IView",
    )
    apply_view_configuration(adapter, view, label=label)
    view = set_drawing_view_instance_visibility(adapter, view, KNOB_SETTING_INSTANCES, mode="show", label=label)
    model = tuple(
        (x / 1000.0, y / 1000.0, 0.0)
        for x, y in (
            (
                (knob_setting.S_XY[0] + knob_setting.K_XY[0]) / 2.0,
                (knob_setting.S_XY[1] + knob_setting.K_XY[1]) / 2.0,
            ),
            knob_setting.S_XY,
            knob_setting.Q_XY,
            knob_setting.K_XY,
            KNOB_SETTING_TAP_XY,
            knob_setting.N_XY,
        )
    )
    names = (
        "S-K midpoint", "pin S", "corner Q", "knob bore K", "plate-screw tap T",
        "nominal centre N",
    )
    centre = model_points_in_view(adapter, view, model[:1], label=label, names=names[:1])[0]
    _shift_view(
        adapter,
        view,
        (KNOB_SETTING_CENTER[0] - centre[0], KNOB_SETTING_CENTER[1] - centre[1]),
        label=f"{label} centre",
    )
    centre, s, q, k, t, n = model_points_in_view(
        adapter, view, model, label=label, names=names
    )
    if math.dist(centre, KNOB_SETTING_CENTER) > 1e-4:
        raise RuntimeError(f"{label}: S-K midpoint sits at {centre!r}")
    _crop_to_circle(adapter, view, KNOB_SETTING_CENTER, KNOB_SETTING_RADIUS, label=label)
    set_hidden_lines_removed(adapter, view)
    _show_base_view_sketches(adapter, view, (knob_setting.FEATURE,), label=label)
    keep = knob_setting_keep(s, q, k, n)
    annotations = curate_view_dimensions(
        adapter,
        view,
        keep=keep,
        view_label=label,
        dimensions_by_feature=knob_setting.DRAWING_DIMENSIONS,
    )
    assert_imported_precision(
        adapter, annotations, knob_setting.DRAWING_PRECISION[knob_setting.FEATURE]
    )
    imported = sorted(
        dimension_name(adapter, _early_bound(annotation, "IAnnotation"))
        for annotation in annotations
    )
    if imported != sorted(keep):
        raise RuntimeError(f"{label} imported {imported}, not {sorted(keep)}")
    # Place arrows outside extension lines so they do not strike text on short legs.
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.ArrowSide = KNOB_SETTING_ARROWS_OUTSIDE
        if int(display.ArrowSide) != KNOB_SETTING_ARROWS_OUTSIDE:
            raise RuntimeError(
                f"{label}: {dimension_name(adapter, annotation)} kept its arrows inside"
            )
    rebuild_drawing(adapter, label=f"{label} arrows")
    for letter, (text_xy, tip) in knob_setting_letters(s, q, k, t).items():
        add_leader_note(
            adapter,
            letter,
            text_xy=text_xy,
            attach_xy=tip,
            label=f"{label} letter {letter}",
            view=view,
        )
    rebuild_drawing(adapter, label=f"{label} letters")
    _place_sheet_note(
        adapter,
        KNOB_SETTING_SHEET,
        KNOB_SETTING_CAPTION,
        KNOB_SETTING_CAPTION_XY,
        label=f"{label} caption",
    )


def _place_cluster_float_view(adapter: Any) -> None:
    """Sheet 6's DETAIL E: the pin's front end from the side at 5:1, cropped on
    the ring gap, carrying the assembly's shimmed ring-gap window
    (pd_paper_drive_cluster_float_spec) that the shimming step cites."""
    label = "cluster float view"
    _activate_sheet(adapter, CLUSTER_FLOAT_SHEET)
    view = _early_bound(
        place_view(
            adapter,
            str(SOURCE),
            CLUSTER_FLOAT_ORIENTATION,
            *CLUSTER_FLOAT_CENTER,
            scale=CLUSTER_FLOAT_SCALE,
        ),
        "IView",
    )
    apply_view_configuration(adapter, view, label=label)
    view = set_drawing_view_instance_visibility(adapter, view, CLUSTER_FLOAT_INSTANCES, mode="show", label=label)
    model = tuple(
        tuple(value / 1000.0 for value in point)
        for point in (CLUSTER_FLOAT_MODEL_CENTRE, cluster_float.TEXT_POINT)
    )
    names = ("ring gap centre", "ring gap text")
    centre = model_points_in_view(adapter, view, model[:1], label=label, names=names[:1])[0]
    _shift_view(
        adapter,
        view,
        (CLUSTER_FLOAT_CENTER[0] - centre[0], CLUSTER_FLOAT_CENTER[1] - centre[1]),
        label=f"{label} centre",
    )
    centre, text = model_points_in_view(adapter, view, model, label=label, names=names)
    if math.dist(centre, CLUSTER_FLOAT_CENTER) > 1e-4:
        raise RuntimeError(f"{label}: the ring gap sits at {centre!r}")
    _crop_to_circle(
        adapter, view, CLUSTER_FLOAT_CENTER, CLUSTER_FLOAT_RADIUS, label=label
    )
    set_hidden_lines_removed(adapter, view)
    _show_base_view_sketches(adapter, view, (cluster_float.FEATURE,), label=label)
    annotations = curate_view_dimensions(
        adapter,
        view,
        keep={cluster_float.DIMENSION: text},
        view_label=label,
        dimensions_by_feature=cluster_float.DRAWING_DIMENSIONS,
    )
    assert_imported_precision(
        adapter, annotations, cluster_float.DRAWING_PRECISION[cluster_float.FEATURE]
    )
    imported = [
        dimension_name(adapter, _early_bound(annotation, "IAnnotation"))
        for annotation in annotations
    ]
    if imported != [cluster_float.DIMENSION]:
        raise RuntimeError(
            f"{label} imported {imported}, not {cluster_float.DIMENSION}"
        )
    # The gap is about a millimetre on the sheet: arrows outside.
    display = _early_bound(
        _early_bound(annotations[0], "IAnnotation").GetSpecificAnnotation(),
        "IDisplayDimension",
    )
    display.ArrowSide = CLUSTER_FLOAT_ARROWS_OUTSIDE
    if int(display.ArrowSide) != CLUSTER_FLOAT_ARROWS_OUTSIDE:
        raise RuntimeError(f"{label}: the ring gap kept its arrows inside")
    rebuild_drawing(adapter, label=f"{label} arrows")
    _place_sheet_note(
        adapter,
        CLUSTER_FLOAT_SHEET,
        CLUSTER_FLOAT_CAPTION,
        CLUSTER_FLOAT_CAPTION_XY,
        label=f"{label} caption",
    )


def _place_setting_detail(
    adapter: Any, detail: setting_details.SettingDetail
) -> None:
    """One lettered setting detail: the parts it measures from its view's
    side, cropped on the setting, its hidden sketch's dimensions imported,
    toleranced in the model (pd_paper_drive_setting_details_spec)."""
    label = f"setting {detail.view_name}"
    centre_xy = SETTING_DETAIL_CENTRES[detail.letter]
    _activate_sheet(adapter, SETTING_DETAIL_SHEET)
    view = _early_bound(
        place_view(adapter, str(SOURCE), detail.orientation, *centre_xy, scale=detail.scale),
        "IView",
    )
    apply_view_configuration(adapter, view, label=label)
    view = set_drawing_view_instance_visibility(
        adapter, view, detail.instances, mode="show", label=label
    )
    model = tuple(
        tuple(value / 1000.0 for value in point)
        for point in (detail.centre, *(line.text for line in detail.lines))
    )
    names = ("centre", *(f"{line.dimension} text" for line in detail.lines))
    centre = model_points_in_view(adapter, view, model[:1], label=label, names=names[:1])[0]
    _shift_view(
        adapter,
        view,
        (centre_xy[0] - centre[0], centre_xy[1] - centre[1]),
        label=f"{label} centre",
    )
    centre, *texts = model_points_in_view(adapter, view, model, label=label, names=names)
    if math.dist(centre, centre_xy) > 1e-4:
        raise RuntimeError(f"{label}: its setting sits at {centre!r}")
    _crop_to_circle(adapter, view, centre_xy, detail.radius, label=label)
    set_hidden_lines_removed(adapter, view)
    _show_base_view_sketches(adapter, view, (detail.feature,), label=label)
    keep = {line.dimension: text for line, text in zip(detail.lines, texts, strict=True)}
    annotations = curate_view_dimensions(
        adapter,
        view,
        keep=keep,
        view_label=label,
        dimensions_by_feature=setting_details.DRAWING_DIMENSIONS,
    )
    assert_imported_precision(
        adapter, annotations, setting_details.DRAWING_PRECISION[detail.feature]
    )
    imported = sorted(
        dimension_name(adapter, _early_bound(annotation, "IAnnotation"))
        for annotation in annotations
    )
    if imported != sorted(keep):
        raise RuntimeError(f"{label} imported {imported}, not {sorted(keep)}")
    lengths = {line.dimension: line.length_mm for line in detail.lines}
    sheet_per_mm = detail.scale[0] / detail.scale[1] / 1000.0
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        if lengths[name] * sheet_per_mm >= SETTING_ARROWS_OUTSIDE_BELOW:
            continue
        # A short dimension's arrows inside strike its own text (DETAIL E).
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.ArrowSide = SETTING_ARROWS_OUTSIDE
        if int(display.ArrowSide) != SETTING_ARROWS_OUTSIDE:
            raise RuntimeError(f"{label}: {name} kept its arrows inside")
    rebuild_drawing(adapter, label=f"{label} arrows")
    _place_sheet_note(
        adapter,
        SETTING_DETAIL_SHEET,
        SETTING_DETAIL_CAPTIONS[detail.letter],
        (
            centre_xy[0] - detail.radius,
            centre_xy[1] - detail.radius - SETTING_CAPTION_DROP,
        ),
        label=f"{label} caption",
    )


def _place_setting_parent(adapter: Any, parent: SettingParent) -> None:
    """A cropped reference view carrying its details' lettered boundaries,
    each letter outside the crop, its leader to the boundary's rim."""
    label = f"setting reference {parent.name.lower()}"
    _activate_sheet(adapter, SETTING_DETAIL_SHEET)
    view = _early_bound(
        place_view(
            adapter, str(SOURCE), parent.orientation, *parent.centre, scale=parent.scale
        ),
        "IView",
    )
    apply_view_configuration(adapter, view, label=label)
    centre = model_point_in_view(
        adapter, view, tuple(value / 1000.0 for value in parent.model_centre), label=label
    )
    _shift_view(
        adapter,
        view,
        (parent.centre[0] - centre[0], parent.centre[1] - centre[1]),
        label=f"{label} centre",
    )
    _crop_to_circle(adapter, view, parent.centre, parent.radius, label=label)
    set_hidden_lines_removed(adapter, view)
    for letter in parent.letters:
        detail = SETTING_DETAILS_BY_LETTER[letter]
        boundary = f"{label} {detail.view_name} boundary"
        middle = model_point_in_view(
            adapter, view, tuple(value / 1000.0 for value in detail.centre), label=boundary
        )
        radius = _boundary_radius(detail, parent.scale)
        if math.dist(middle, parent.centre) + radius > parent.radius:
            raise RuntimeError(f"{boundary} at {middle!r} leaves the crop")
        _sketch_view_circle(adapter, view, middle, radius, label=boundary, direct=True)
        adapter.currentModel.ClearSelection2(True)
        adapter.currentModel.EditRebuild3()
        reach = math.dist(middle, parent.centre)
        direction = (
            ((middle[0] - parent.centre[0]) / reach, (middle[1] - parent.centre[1]) / reach)
            if reach > 1e-6
            else (0.0, -1.0)
        )
        letter_xy = (
            parent.centre[0] + direction[0] * (parent.radius + SETTING_LETTER_GAP),
            parent.centre[1] + direction[1] * (parent.radius + SETTING_LETTER_GAP),
        )
        text, tip = detail_letter_pointer(
            middle, radius, (letter_xy[0] - middle[0], letter_xy[1] - middle[1])
        )
        add_leader_note(adapter, letter, text_xy=text, attach_xy=tip, label=boundary, view=view)
    rebuild_drawing(adapter, label=f"{label} letters")
    _place_sheet_note(
        adapter,
        SETTING_DETAIL_SHEET,
        SETTING_PARENT_CAPTIONS[parent.name],
        (
            parent.centre[0] - parent.radius,
            parent.centre[1] - parent.radius - 3 * SETTING_CAPTION_DROP,
        ),
        label=f"{label} caption",
    )


def _place_setting_sheets(adapter: Any, step_notes: StepNotes) -> None:
    """The SETTING DETAILS sheet's references and details, then the SETTING
    TABLE sheet's one native general table (rule 22)."""
    for parent in SETTING_PARENTS:
        _place_setting_parent(adapter, parent)
    for detail in setting_details.DETAILS:
        _place_setting_detail(adapter, detail)
    # Place a reference isometric so the sheet's title block resolves model
    # property links.
    _place_fitup_reference(adapter, SETTING_TABLE_SHEET)
    _activate_sheet(adapter, SETTING_TABLE_SHEET)
    box = insert_general_table(
        adapter,
        title=SETTING_TABLE_TITLE,
        header=SETTING_TABLE_HEADER,
        rows=step_notes.setting_rows,
        top_left=SETTING_TABLE_TOP_LEFT,
        label="setting table",
    )
    # Above the reference caption (and so the title block), inside the border.
    if box[2] > SETTING_TABLE_RIGHT_LIMIT or box[1] < FITUP_NOTE_LIMITS[0][1]:
        raise RuntimeError(f"setting table at {box!r} leaves its field")


def _place_fitup_reference(adapter: Any, sheet_name: str) -> None:
    """A step sheet's reference isometric at the bottom left, captioned."""
    _activate_sheet(adapter, sheet_name)
    view = place_view(
        adapter, str(SOURCE), "*Isometric", *FITUP_REFERENCE_CENTER, scale=FITUP_SCALE
    )
    apply_view_configuration(adapter, view, label=f"{sheet_name} reference isometric")
    _place_sheet_note(
        adapter,
        sheet_name,
        FITUP_REFERENCE_CAPTION,
        (FITUP_REFERENCE_CENTER[0] - 0.040, FITUP_NOTE_LIMITS[0][1] - 0.002),
        label=f"{sheet_name} reference caption",
    )


def _place_fitup_sheets(adapter: Any, step_notes: StepNotes) -> None:
    """Sheets 5 on: a reference isometric each, then their step columns."""
    for sheet_name in dict.fromkeys(column.sheet for column in step_notes.columns[1:]):
        _place_fitup_reference(adapter, sheet_name)
    for index, column in enumerate(step_notes.columns[1:]):
        _place_sheet_note(
            adapter, column.sheet, column.text, column.xy,
            label=f"{column.sheet} step column {index + 1}",
        )


@_telemetry.traced("drawing.paper_drive_assembly")
def build(adapter: Any) -> dict[str, str]:
    notes = require_step_notes()
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source assembly is missing: {SOURCE}")

    check("open assembly drawing source", adapter.open_model(str(SOURCE)))
    properties = read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
        ),
        required=(
            "Number",
            "Revision",
            "Material Specification",
            "Finish",
            "Quantity",
        ),
    )
    if properties["Number"] != steps.DRAWING_NUMBER:
        raise RuntimeError(
            f"paper-drive source is {properties['Number']!r}, steps name "
            f"{steps.DRAWING_NUMBER!r}"
        )
    counts = _source_family_counts(adapter.currentModel)
    _validate_persisted_explode(adapter.currentModel)
    _create_sheets(adapter)
    iso = _place_assembled_sheet(adapter)
    landings, table, items, pieces, bom_snapshot = _place_bom_sheet(adapter, counts)
    _place_pivot_view(adapter, items)
    landings += _balloon_assembled_sheet(adapter, iso, table, items)
    landings += _place_transgear_exploded_sheet(adapter, table, items)
    landings += _place_exploded_sheet(adapter, table, items, notes)
    _place_fitup_sheets(adapter, notes)
    _place_knob_setting_view(adapter)
    _place_cluster_float_view(adapter)
    _place_setting_sheets(adapter, notes)
    assert_full_detail_view(adapter, label="paper-drive assembly")

    return finalize_drawing(
        adapter,
        OUTPUTS,
        layout=SPEC.layout,
        pdf_title="Paper-Drive Assembly Drawing",
        scale=ASSEMBLED_SCALE,
        expected_sheet_names=SHEET_NAMES,
        sheet_layouts=SHEET_LAYOUTS,
        sheet_scales=SHEET_SCALES,
        settled_checks=(
            lambda: assert_balloon_landings(adapter, landings),
            lambda: _assert_bom_balloon_items(landings, items),
            lambda: _assert_bom_pieces(
                pieces, header_count=int(table.GetHeaderCount()),
                total_rows=len(BOM_PART_NUMBERS) + 1,
                configuration=BOM_CONFIGURATION,
                expected_snapshot=bom_snapshot,
            ),
        ),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[ARTIFACT_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

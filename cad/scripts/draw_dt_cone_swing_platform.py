r"""Create the curated machinist drawing for the cone swing platform.

The SLDPRT remains authoritative.  The plan imports the plate outline,
post-mount pattern, lock notch and corner radii; the native Hole Wizard callout
defines the reamed pivot bore; section A-A exposes the shallow pivot-head
relief and plate thickness in solid lines.  Display precision comes from the
model.

The platform is an asymmetric steel wedge with a .2510 reamed pivot
bore on the stock screw shoulder, paired 1/4-20 post-mount taps, an open
west-edge lock notch, three rounded plan corners, the chamfered south-east
corner and the counterbored #4
clearance hole for the tip block's single hold-down screw, rising from the
underside (user ruling 2026-09-29).  Sheet 1 carries the 1:2 plate-profile
plan, pivot section A-A at 2:1, section C-C (3:2, cropped to the strip, cut on
the profile plan through the hold-down hole's axis, with the hole's native
Hole Wizard callout) and the 1:3 isometric.  Sheet 2 carries one 1:2 plan
with the hole pattern and lock notch, and detail B, which enlarges a 12 mm
radius around the pivot-to-hole region at 2:1 for the hole's station.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_cone_swing_platform.py dt-cone-swing-platform
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import textwrap
from collections.abc import Callable
from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    dimension_name,
    place_view,
    view_name,
    visible_component_entities,
)

from _check import check
from _com import _early_bound, _read_member
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_detail_crop import _transform_point
from _drawing_detail_projection import settle_detail_projection
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_edge_dimensions import assert_dimension_measures
from _drawing_edges import visible_view_entities
from _drawing_finish import add_surface_finish
from _drawing_hole_callout import (
    add_native_hole_callout,
    set_hole_callout_precision,
)
from _drawing_leader_notes import add_leader_note
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _transgear_zone_line import (
    CENTER_LINE_STYLE,
    CENTER_LINE_WEIGHT,
    dimension_input_suppressed,
    require_placed,
    sheet_to_sketch,
    sketch_lines,
)
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import drilled_limits, limits
from _drawing_scan import _zoomed_on
from _drawing_sections import create_section_view
from _drawing_sheets import create_blank_drawing_sheets
from _drawing_view_display import set_hidden_lines_removed
from _hole_callout_thread_class import omit_title_block_thread_class
from _hole_spec import blind_cut_dia_mm
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _session import run_build
from _part_properties import part_drawing_unit
from _surface_finish import surface_finish_by_key
import _config
import _telemetry
import build_dt_cone_swing_platform as _part
import dt_cone_swing_platform_checks as _chk
import dt_cone_swing_platform_geometry as _geo
import dt_cone_swing_platform_pivot_spec as _pv
import dt_cone_swing_platform_spec as _sp
from diagnostics.drawing_layout_audit import (
    _display_data,
    _display_lines,
    collect_document,
)
from dt_cone_swing_platform_drawing_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    DRAWING_REFERENCE_PRECISION,
    HOLDDOWN_CALLOUT_BELOW,
    HOLDDOWN_PROCESS,
    PIVOT_BORE_CALLOUT_BELOW,
    PIVOT_CALLOUT_PLACES,
    PIVOT_PROCESS,
    PIVOT_SHOULDER_NUMBER,
    POST_MOUNT_LOCATING_CALLOUT,
    RELIEF_CORNER_TEXT,
    TOP_FACE_LABEL,
    UNDERSIDE_LABEL,
)
from dt_drive_train_steps import step_ref
from dt_cone_swing_platform_spec import (
    HOLDDOWN_CBORE_DIA,
    HOLDDOWN_CLEARANCE_DIA,
    HOLDDOWN_LOCAL_X,
    HOLDDOWN_LOCAL_Z,
    PIVOT_RELIEF_IF_NOT,
    PIVOT_RELIEF_IF_THICKER,
    PLATE_STOCK_CALLOUT,
    PLATE_THICKNESS,
    POST_MOUNT_ENGAGEMENT_NOTE,
    POST_MOUNT_SPEC,
    SURFACE_FINISHES,
    TIP_DOWEL_LOCAL_X,
    UNIT,
)
from dt_cone_swing_platform_geometry import PLATE_OUTLINE
from dt_cone_swing_platform_pivot_spec import PIVOT_HOLE_DIA


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cone_swing_platform"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
SLDDRW = OUTPUTS.slddrw
PDF = OUTPUTS.pdf
PNG = OUTPUTS.png

SHEET_SCALE = (1.0, 2.0)  # title block states the principal (plan) scale; iso and section carry their own
# Sheet 1 defines the plate: the principal profile plan, the sections cut
# from it (A-A, C-C) and the isometric.  Sheet 2 holds the hole pattern and
# the lock notch on ONE unlabelled principal plan, with detail B cut from it
# (rule 9: no prose-named copies of the plan on one sheet; rule 15: a sheet
# before cramming both dimension sets onto the A-A plan, whose cutting plane
# would lie on their pivot-station witnesses, #1029).
SHEET_NAMES = ("PLATFORM", "HOLES")
SHEET_SCALES = {name: SHEET_SCALE for name in SHEET_NAMES}


# Sheet layout (meters).  Each sheet carries one 1:2 plan; the section and
# pictorial occupy sheet 1's right-hand field.
#
# The plans and every annotation laid out on them stand PLAN_DROP lower than
# at r1 (run 20261018T193840449Z): the post-mount taps' callout above the
# hole-location plan grew from two rows (10.3 mm, centred on its requested y)
# to four -- the break override and the mate under the thread -- and the
# plate's top edge (248.0 mm at r1) would have run through them.
PLAN_DROP = 0.009


def _planned(x: float, y: float) -> tuple[float, float]:
    return (x, y - PLAN_DROP)


# Each 1:2 plan is placed by its outline's centre, so a longer plate would
# move the pivot end on the sheet.  The pivot is what stays put instead:
# both plans' centres follow the outline from a fixed pivot station, the
# pivot-end annotations keep their proven stations, and only the south end
# (sheet-up) moves with the plate's length.
_PLAN_PER_MM = SHEET_SCALE[0] / SHEET_SCALE[1] / 1000.0
_PLAN_MID_MM = tuple(
    (
        min(vertex[axis] for vertex in PLATE_OUTLINE)
        + max(vertex[axis] for vertex in PLATE_OUTLINE)
    )
    / 2.0
    for axis in (1, 2)
)


def _plan_center(pivot_xy: tuple[float, float]) -> tuple[float, float]:
    """View centre that lands the pivot at ``pivot_xy``: model (x, z) maps to
    sheet (x, -z)."""
    return (
        pivot_xy[0] + _PLAN_MID_MM[0] * _PLAN_PER_MM,
        pivot_xy[1] - _PLAN_MID_MM[1] * _PLAN_PER_MM,
    )


# The pivot on the profile plan, where the farm run at 039e557da landed it,
# less PLAN_DROP.
PROFILE_PIVOT_XY = _planned(0.0718, 0.1357)
PROFILE_CENTER = _plan_center(PROFILE_PIVOT_XY)
# Sheet 2's plan stands where the hole-location plan stood on the one-sheet
# package, so its proven annotation stations (FEATURE_KEEP, the callouts,
# detail B and its parent letter) carry over unchanged.
FEATURE_PIVOT_XY = _planned(0.1767, 0.1357)
FEATURE_CENTER = _plan_center(FEATURE_PIVOT_XY)
ISO_CENTER = (0.355, 0.205)
# The section group sits up and right in the open field below the isometric,
# clear of the lock-notch caption; every section annotation shares this shift.
# The group's right-hand ink ends ~410 mm, inside the 419 mm border.
SECTION_SHIFT = (0.030, 0.015)


def _shifted(x: float, y: float) -> tuple[float, float]:
    return (x + SECTION_SHIFT[0], y + SECTION_SHIFT[1])


SECTION_CENTER = _shifted(0.335, 0.105)
# A-A looks south like C-C (machinist review of e04fd60: looking north it
# drew the top face at its foot, opposite to C-C), so the top seat stands up
# and the base slide down.  The layout audit boxes an Ra symbol 39 mm right
# of its anchor, so neither anchor takes SECTION_SHIFT's extra 10 mm past the
# border (0.4189).  The seat's symbol stands over the left-hand piece, right
# of the PlateThk text and left of the relief note's leader (x >= 0.357; the
# symbol has no audit box to collide with that note's text-to-tip box); its
# leader drops right to that piece's top face.  The base slide's stands
# under the bore's gap and the right-hand piece, its leader rising left
# (smart side) to the left-hand piece's underside, clear of its text.
SEAT_FINISH_XY = (0.337, 0.134)
BASE_SLIDE_FINISH_XY = (0.370, 0.099)
# A-A's native caption, top centre, lowered 8 mm under the base-slide symbol
# into the open band above the title block (top 0.066).
SECTION_LABEL_XY = _shifted(0.335, 0.077)


def corner_fillet_centre_mm(label: str) -> tuple[float, float]:
    """Model plan (x, z) of a corner fillet's centre, from the part's own corners.

    The build fillets the sharp ``PLATE_CORNERS`` vertex, so the arc centre
    lies on the interior bisector, r / sin(theta / 2) from the vertex.
    """
    corners = _part.PLATE_CORNERS
    idx = [corner[0] for corner in corners].index(label)
    _label, x, z, radius = corners[idx]
    rays = []
    for _n, nx, nz, _r in (corners[idx - 1], corners[(idx + 1) % len(corners)]):
        length = math.hypot(nx - x, nz - z)
        rays.append(((nx - x) / length, (nz - z) / length))
    bx, bz = rays[0][0] + rays[1][0], rays[0][1] + rays[1][1]
    norm = math.hypot(bx, bz)
    reach = radius / math.sin(_part._corner_theta(label) / 2.0)
    return (x + bx / norm * reach, z + bz / norm * reach)


PROFILE_KEEP = {
    "PlateLenDim": (0.025, PROFILE_CENTER[1]),
    "NorthEastX": _planned(0.045, 0.105),
    "NorthWestX": _planned(0.100, 0.115),
    "SouthWestX": _planned(0.104, 0.2640),
    # Two rows over the south edge (y 0.2443), both from the pivot axis: the
    # sharp corner's station, and under it the chamfer's start, 1.3 mm west of
    # the axis on this sheet, its value just west of that short span (#2697:
    # the start's run from the sharp corner chained two bands, machinist
    # review of ecc864e1f).
    "SouthEastX": _planned(0.045, 0.2650),
    "CornerSEStartX": _planned(0.0807, 0.2590),
    # Left of the east edge and of the two rows' text, which its outside
    # arrows would otherwise cross.
    "CornerSERise": _planned(0.038, 0.2455),
    # Radial rays must meet actual trimmed corners, not circle extensions.
    # CornerNE/R10 is left and CornerNW/R8 is right in this view.  Keep
    # their shelves down/outward from the fillet centres so native radius
    # arrows remain on the trimmed arcs, not their circle extensions.
    # R10 stands under the A-A cutting plane (pivot station, y ~0.1267),
    # whose connector line now runs across the pivot end: its shelf at
    # ~0.1272 lay on that line.
    "CornerNER": _planned(0.045, 0.1225),
    "CornerNWR": _planned(0.137, 0.110),
    "CornerSWR": _planned(0.110, 0.2545),
}
FEATURE_KEEP = {
    "PostMountWestX": _planned(0.150, 0.185),
    "PostMountWestZ": _planned(0.225, 0.175),
    "PostMountEastX": _planned(0.205, 0.185),
    "PostMountEastZ": _planned(0.130, 0.175),
}
# The lock-notch dimensions join the hole-location plan on sheet 2.  Each
# keeps its station relative to the pivot from the former notch plan
# (centred NOTCH_SHIFT to the right), except where a hole-location
# dimension already stands.
NOTCH_SHIFT = 0.080
NOTCH_KEEP = {
    # Pivot-to-north-edge shares the 7.756 pivot witness.  Its text stands
    # right of detail B's parent letter (x 0.1861..0.1897).
    "NorthEdgeZ": _planned(0.205, 0.150),
    # Text between its witnesses: outside, it read as spanning from the corner.
    "CapECx": _planned(0.2652 - NOTCH_SHIFT, 0.2635),
    # Outboard of the 7.756 line (x 0.225, text to ~0.239): the longer
    # station stands outside the shorter one.
    "CapECz": _planned(0.252, 0.180),
    # r15 native envelope: the shelf is 2.8049 mm below the position;
    # on the left it ends 10.0455 mm to the right.  Aim down-left at the
    # physical concave cap, below the 1.30 line.  Saved-envelope prediction
    # only, translated with the plan; require a new native sheet eye proof.
    "CapEDia": _planned(0.2355 - NOTCH_SHIFT, 0.2145),
}
SECTION_KEEP = {
    # Outside its witnesses, the text hangs LEFT of the dimension line (away
    # from the plate), right edge on the line and centred on this y.  The
    # three lines (~26 x 15.3 mm) sit in x 0.3035..0.3295, y 0.1213..0.1366:
    # under the 205.81 witness (0.1379).  The flush widest line sits above
    # the top witness, the set-back last line beside the arrowhead (aa9766da:
    # "AS SUPPLIED" there ran its D into it).
    "PlateThk": _shifted(0.300, 0.114),
}

# Tip-block hold-down hole (user ruling 2026-09-29): its station from the
# pivot bore is too small to dimension at 1:2 beside the relief, so
# DETAIL B enlarges the pivot-to-hole region of the hole-location plan and
# carries HoldDownZ and HoldDownX.  C1 keyed (owner decision 2026-11-09, PR
# #1992) moved the hole .329 south with MHA-DT-21, to .738 from the pivot
# (.731 since #2697, 0.2 mm north: 0.3 mm on this detail's sheet):
# the circle grew from 12 to 16 mm and the detail went from 2:1 to 3:2, so
# its sheet circle stays the 48 mm one the layout below was measured around,
# and its centre moved so the hole stands where it did on the sheet (8.77 mm
# over the centre); the pivot axis stands 19.4 mm under it, the relief's far
# side clipped by the circle.  The detail inherits the plan's
# hidden-lines-removed style: the counterbore is on the underside, and its
# size is stated by the native Hole Wizard callout on section C-C, where it
# shows in solid lines.
#
# The free band is x 0.0127..0.216 under the plan captions (y <= 0.0805)
# and above the bottom border (y >= 0.0127).  Run e86bf319 put the detail in
# its right half, where the title block (x >= 0.216, y <= 0.066) boxed its
# callouts in and its native label fell 8.9 mm through the bottom border.
# So the detail takes the band's left half and section C-C its right half.
# Sheet +x is model +x (west) and sheet +y is model -z (south) in these plans.
DETAIL_MODEL_Z = -12.9  # detail circle centre, between the pivot and the hole
DETAIL_RADIUS_MM = 16.0
DETAIL_SCALE = (3, 2)
# The former B letter stood 0.28 mm off the relief-width arrow and 0.62 mm
# over the pivot station witness.  Run 20261110T001845485Z printed it at
# [185.5,141.6]..[189.2,147.8] mm, 1.2 mm over the relief-width arrow (y
# 140.4; layout audit arrow-near-text, clearance 2.0), so it rises 1.5 mm.
DETAIL_PARENT_LETTER_XY = (0.188, 0.1465)
_DETAIL_S = DETAIL_SCALE[0] / DETAIL_SCALE[1] / 1000.0
# The layout audit boxes a detail view by its native outline, which run
# eaafbc73 measured at the circle plus 10.4 mm a side ([53.6, 9.6]..
# [122.4, 78.4] mm around a 48 mm circle): it crossed the 9.7 mm zone border
# by 0.1 and ran 3.5 into the relief note.  Centred here, the outline sits
# at [49.1, 10.6]..[117.9, 79.4]: right of the label, under the plan
# captions (80.5) and 2.1 short of the note.
DETAIL_CENTER = (0.0835, 0.045)
DETAIL_OUTLINE_PAD = 0.0104
DETAIL_SHEET_RADIUS = DETAIL_RADIUS_MM * _DETAIL_S
DETAIL_PIVOT_Y = DETAIL_CENTER[1] + DETAIL_MODEL_Z * _DETAIL_S
DETAIL_HOLDDOWN_Y = DETAIL_CENTER[1] + (DETAIL_MODEL_Z - HOLDDOWN_LOCAL_Z) * _DETAIL_S
DETAIL_HOLDDOWN_X = DETAIL_CENTER[0] + HOLDDOWN_LOCAL_X * _DETAIL_S
# Between its extension lines a vertical dimension's text is CENTRED on its
# dimension line, which then runs through it (81788ce9: "11.|00"); outside
# them the text hangs outward, one edge on the line, centred on the keep y.
# So HoldDownZ stands LEFT of the detail outline (x 0.0491), its text above
# the hole's extension line, hanging left toward the border (0.0127) and
# above the detail label, leaving the band's right half to section C-C.
# HoldDownX (1.00, pivot bore to hole, 2 mm apart at 2:1) is far too short
# to hold its text, so the text hangs off its dimension line to sheet-right.
# Inside the circle it has no clean home: above the hole's rim (0.0634) the
# ~18.5 mm "1.00 ±0.1" ran out through the detail outline (run
# 20260930T030604208Z, machinist review 2026-09-30), and in the band under
# the rim the plate's east edge struck through its "0.1" (run
# 20260930T041147948Z).  So the text stands OUTSIDE the circle, right of
# it, and its dimension line runs out across the plate edge and the outline
# (user ruling 2026-09-30).  On that run the audit read the text frame
# (" 1.00 ±0.1 ", spaces included) 21.96 x 3.5 mm, centred on the keep x
# and standing on the dimension line, 2.78 mm under the keep y.  Its line
# passed 1.1 mm under the hole's rim until round 7: that band now carries
# the tip dowel's REF station from the pivot (TipDowelPivotX, below), so
# HoldDownX's line runs a text height plus 1.1 mm lower, 1.3 mm over the top
# relief's crown, and its outside arrow tails keep 1.5 mm over the relief's
# arc.  Its frame's lower-left corner stands 1 mm off the circle and its
# right end short of section C-C's padded box.  The text now prints no band
# (" .04 ", HOLDDOWN_LATERAL_TOL_MM): the measured frame is kept as its
# bound, the narrower text centred on the same keep x, so it only stands
# further from the circle and from C-C's box.
HOLDDOWN_X_TEXT_SIZE = (0.02196, 0.0035)
HOLDDOWN_X_LINE_DROP = 0.00278
# Rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample, PR
# #2248); machinist review of round 6, #6.  The tip dowel's REF station
# from the pivot-bore axis (" (.188) ", 8 glyphs at HoldDownX's measured
# 2.0 mm), on HoldDownX's former line 1.1 mm under the hold-down's rim.  Its
# 9.6 mm span cannot hold its text, which hangs right, outside the circle,
# where HoldDownX's stood.  Its pivot witness rises on HoldDownX's, and its
# dowel witness drops from the ream only to this line, short of HoldDownX's
# line under it, so neither witness crosses a dimension line.  The
# controlling station stays TipDowelX from the hold-down hole (the stack
# reason is at dt_cone_swing_platform_spec.TIP_DOWEL_STATION_TOL_MM): one
# locating scheme per hole (rule 10).  Integration proof 20261109T105251629Z
# read a controlling .188 beside it as a second location, the judge's fix
# for a spacing the owner needs held is this one, and note 3 names the mate
# the spacing matches (TIP_DOWEL_NOTE).
TIP_DOWEL_PIVOT_X_TEXT_SIZE = (0.0160, 0.0035)
TIP_DOWEL_PIVOT_X_LINE_Y = (
    DETAIL_HOLDDOWN_Y - HOLDDOWN_CLEARANCE_DIA / 2.0 * _DETAIL_S - 0.0011
)
_TIP_DOWEL_PIVOT_X_TEXT_X = (
    DETAIL_CENTER[0]
    + math.sqrt(
        (DETAIL_SHEET_RADIUS + 0.001) ** 2
        - (TIP_DOWEL_PIVOT_X_LINE_Y - DETAIL_CENTER[1]) ** 2
    )
    + TIP_DOWEL_PIVOT_X_TEXT_SIZE[0] / 2.0
)
# Run 20261110T001845485Z printed HoldDownX's text 0.15 mm under
# TipDowelPivotX's (layout audit text-clearance, 1.78 mm needed); C1 keyed's
# detail centre leaves the relief's crown 10 mm under this line, so it drops
# a further 1.9 mm.
HOLDDOWN_X_LINE_Y = TIP_DOWEL_PIVOT_X_LINE_Y - HOLDDOWN_X_TEXT_SIZE[1] - 0.0030
# The frame's left corner nearer the circle's centre in y stands 1 mm off it:
# with the hold-down .654 off the pivot (owner ruling 2026-11-20, #2726) the
# whole frame drops under the centre, so its upper corner is the near one.
_HOLDDOWN_X_NEAR_DY = min(
    abs(y - DETAIL_CENTER[1])
    for y in (HOLDDOWN_X_LINE_Y, HOLDDOWN_X_LINE_Y + HOLDDOWN_X_TEXT_SIZE[1])
)
_HOLDDOWN_X_TEXT_X = (
    DETAIL_CENTER[0]
    + math.sqrt((DETAIL_SHEET_RADIUS + 0.001) ** 2 - _HOLDDOWN_X_NEAR_DY**2)
    + HOLDDOWN_X_TEXT_SIZE[0] / 2.0
)
# Rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample, PR
# #2248): the tip-block locating dowel's slip ream, on the
# hold-down line TipDowelX west (sheet-right) of the hold-down hole, also in
# detail B.  Its 11.6 mm span at 2:1 cannot hold " .228 ±.004 " (12 glyphs
# at HoldDownX's measured 2.0 mm), so the line runs over both holes, 6.7 mm
# above the hold-down's rim, and the text hangs LEFT, outside the circle
# (1 mm off it at the frame's lower-right corner), above HoldDownZ's text.
# The ream's value and two callout rows stand right of the circle, 1.5 mm
# over TipDowelPivotX's text, left of the hold-down callout and under the
# plan captions.  Measured on the r6 render (run 20261107T030627004Z):
# SolidWorks centres the whole block, from the underline under its last row
# to the top of its stacked band, on the dimension's point; rows print
# 2.87 mm a glyph at a 5.45 mm pitch, the size row with its stacked band
# 8.4 mm tall, the underline 1.7 mm under the last row.  The diameter's
# leader leaves that underline's near (left) end for the ream's rim, east of
# TipDowelX's dowel witness.
DETAIL_TIP_DOWEL_X = DETAIL_CENTER[0] + TIP_DOWEL_LOCAL_X * _DETAIL_S
TIP_DOWEL_X_TEXT_SIZE = (0.0240, 0.0035)
TIP_DOWEL_X_LINE_Y = (
    DETAIL_HOLDDOWN_Y + HOLDDOWN_CLEARANCE_DIA / 2.0 * _DETAIL_S + 0.0067
)
_TIP_DOWEL_X_TEXT_X = (
    DETAIL_CENTER[0]
    - math.sqrt(
        (DETAIL_SHEET_RADIUS + 0.001) ** 2 - (TIP_DOWEL_X_LINE_Y - DETAIL_CENTER[1]) ** 2
    )
    - TIP_DOWEL_X_TEXT_SIZE[0] / 2.0
)
# Rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample, PR
# #2248).  The tip-block locating dowel's #52 slip hole (owner ruling
# 2026-11-24, fit audit question 11), under its untoleranced size in detail
# B, for MHA-DT-00 step end-play-set (the dowel block at its head): the drill,
# then the flag to the numbered note that states the fit, the part that goes
# in the hole and where it is drilled (machinist review of round 6, #7; round
# 8, #2: the order of operations is MHA-DT-00 step 3's, not this sheet's).  No wall
# row: owner ruling 2026-11-25, "C: counterbore Ø.210, web .080, no
# shortfall (recommended)" (dt_cone_swing_platform_checks.TIP_DOWEL_WEBS).
TIP_DOWEL_PIN_NUMBER = _config.parts("dt-vn-locating-pin")["number"]
TIP_DOWEL_NOTE_NUMBER = 3
TIP_DOWEL_CALLOUT = "\n".join(
    (
        f"{_sp.TIP_DOWEL_HOLE_DRILL} DRILL THRU",
        f"SEE NOTE {TIP_DOWEL_NOTE_NUMBER}",
    )
)
# The note the callout flags (the lift rod's made-at-assembly precedent,
# dt_pinion_lift_rod_spec.PIN_HOLE_CALLOUT): the hole slips over the dowel
# MHA-DT-21 holds bonded, and is opened to #52 through with the block on,
# after MHA-DT-21's 1/16 hole has been drilled up through this plate.  The
# banded station from the hold-down hole is where BOTH parts are drilled at
# MHA-DT-00 step 3 (the block's own spacing, dt_cone_tip_block_spec.
# DOWEL_FROM_TAP, prints REF), so the note names the block as drilled
# through here (rule 4) and does not read as a match to an existing hole
# (run 8 review, 3 of 3 runs; RV-05, D37); words on the .228 itself read as
# a location carrying words (rule 7; proof run 20261109T134133430Z).  Two
# rows of at most TIP_DOWEL_NOTE_WIDTH characters under a hanging indent; the
# step reference never breaks across rows.  Round 7's layout audit measured
# 62 characters at 107.7 mm (x 221.6..329.3 mm), 7.6 mm into the box of the
# section A-A label above it (from x 321.7 mm).  The callout's SEE NOTE 3
# names the hole, so the note opens on the fit; its longest row is 50
# characters, about 97 mm.
TIP_DOWEL_NOTE_WIDTH = 55
TIP_BLOCK_NUMBER = _config.parts("dt-cone-tip-block")["number"]
_NBSP = "\u00a0"
TIP_DOWEL_NOTE = textwrap.fill(
    f"SLIDING FIT ON {TIP_DOWEL_PIN_NUMBER}. DRILLED THRU INTO {TIP_BLOCK_NUMBER} "
    f"AT THIS STATION, {step_ref('end-play-set').replace(' ', _NBSP)}.",
    width=TIP_DOWEL_NOTE_WIDTH,
    initial_indent=f"{TIP_DOWEL_NOTE_NUMBER}. ",
    subsequent_indent="   ",
    break_on_hyphens=False,
).replace(_NBSP, " ")
# The note's text height, the engagement note's (both stand in the band over
# the title block), and its measured 1.93 mm a glyph and 4.4 mm a row.
TIP_DOWEL_NOTE_CHAR_HEIGHT = 0.0025
TIP_DOWEL_NOTE_GLYPH_WIDTH = 0.00193
TIP_DOWEL_NOTE_ROW_HEIGHT = 0.0044
# Upper-left, on sheet 2 with detail B (the callout's own sheet, rule 7),
# in the band between the title block (top 0.066) and note 2 (ink from
# 0.0760, as on the r6 render), left-aligned with it.
TIP_DOWEL_NOTE_XY = (0.222, 0.0745)
# The callout's block: two rows under the drill's untoleranced size (one
# row; the r6 ream's stacked band took 8.4 mm), at the r6 render's 5.45 mm a
# row and its 1.7 mm underline and 3.6 mm top margin, 16.2 mm tall.  Its
# bottom stands 2.3 mm over TipDowelPivotX's text: run
# 20261124T110807008Z printed the drilled block's Ø.0635 row 1.08 mm over
# the (.188) at a 1.5 mm offset (layout audit text-clearance, 1.78 mm
# needed).
TIP_DOWEL_CALLOUT_SIZE = (0.0475, 0.0162)
_TIP_DOWEL_CALLOUT_BOTTOM = (
    TIP_DOWEL_PIVOT_X_LINE_Y + TIP_DOWEL_PIVOT_X_TEXT_SIZE[1] + 0.0023
)
TIP_DOWEL_CALLOUT_LOWER_LEFT = (
    DETAIL_CENTER[0]
    + math.sqrt(
        (DETAIL_SHEET_RADIUS + 0.001) ** 2
        - (_TIP_DOWEL_CALLOUT_BOTTOM - DETAIL_CENTER[1]) ** 2
    ),
    _TIP_DOWEL_CALLOUT_BOTTOM,
)
# HoldDownZ's line stands right of the native label's printed box (run
# 20261110T001845485Z measured "DETAIL B" at x 16.8..47.3, y 24.5..30.7):
# with C1 keyed's station (owner decision 2026-11-09, PR #1992) the pivot's
# extension line runs at the label's height (y 25.6), and at x 0.044 it ran
# through the B (machinist review, clarity, gating).  Its end, 1 mm past
# this line, now stands 2.2 mm right of the label.
DETAIL_KEEP = {
    "HoldDownZ": (0.0505, DETAIL_HOLDDOWN_Y + 0.0045),
    "HoldDownX": (_HOLDDOWN_X_TEXT_X, HOLDDOWN_X_LINE_Y + HOLDDOWN_X_LINE_DROP),
    "TipDowelX": (_TIP_DOWEL_X_TEXT_X, TIP_DOWEL_X_LINE_Y + HOLDDOWN_X_LINE_DROP),
    "TipDowelPivotX": (
        _TIP_DOWEL_PIVOT_X_TEXT_X,
        TIP_DOWEL_PIVOT_X_LINE_Y + HOLDDOWN_X_LINE_DROP,
    ),
    # The whole block's centre (r6 render).
    "TipDowelDia": (
        TIP_DOWEL_CALLOUT_LOWER_LEFT[0] + TIP_DOWEL_CALLOUT_SIZE[0] / 2.0,
        TIP_DOWEL_CALLOUT_LOWER_LEFT[1] + TIP_DOWEL_CALLOUT_SIZE[1] / 2.0,
    ),
}
# The native "DETAIL B / SCALE 2:1" label, moved by its measured extent:
# lower left of its box, in the band's lower-left corner.  0.5 mm under r1's
# 0.015: HoldDownZ's arrow stood 1.91 mm over the label's text (layout audit
# arrow-near-text, clearance 2.0).
DETAIL_LABEL_LOWER_LEFT = (0.016, 0.0145)
# Note 1's flag (2.5 mm text, one row "SEE NOTE 1", ~19 mm), anchored by its
# upper-left corner in the open field over section A-A: right of the 213.56
# dimension line (x 0.296), under the 213.56 text (bottom ~0.169) and the
# isometric caption, well over the PlateThk text (top 0.1366).  Its leader
# leaves the flag's right end (~0.357) and drops to the plate's top face on
# the left-hand piece beside the pivot bore (pivot_top_tip_xy), where the
# conditional top relief would open: rule 7, a fit is flagged at the
# feature (machinist review r1: under section C-C it read as C-C's).  The
# leader falls nearly straight, between the seat's Ra symbol (x <= ~0.353)
# and the TOP FACE label on the right-hand piece.
RELIEF_NOTE_XY = (0.338, 0.1653)
# The leader's tip, this far (model mm) out from the bore's wall on the top.
RELIEF_TIP_INSET_MM = 1.0
# The isometric's caption, 22 mm higher than r1's 0.158 (still 9 mm under
# the isometric's ink, ~0.189), to free the field the relief note stands in.
ISO_CAPTION_UPPER_LEFT = (0.315, 0.180)
# The MHA-DT-VN-61 named-exception note (2.5 mm text, one line), anchored
# upper-left on sheet 2 in the empty band above the title block (0.066), its
# ink 0.0760..0.0795 (the r6 render's), so note 3 fits under it and the
# pivot bore callout (bottom ~0.0906) stands clear over it.  A sheet must
# state the shortfall (owner exception RV-02).
ENGAGEMENT_NOTE_XY = (0.222, 0.0795)
# Numbered notes, flagged from the feature each governs (rule 7): a callout
# keeps its size/process rows and at most two rows of words.  Each sheet
# carries the notes its own flags name, numbered once across the drawing.
# Sheet 1: note 1, the conditional top relief, flagged from the leader on
# section A-A's top face at the pivot.  Sheet 2: note 2, the post-mount taps'
# engagement shortfall (owner exception RV-02, value unchanged), flagged
# from their callout, over note 3 (TIP_DOWEL_NOTE), flagged from the
# dowel ream in detail B.  Each stands in the band over the title block
# (top 0.066) freed by the plan captions; rows end left of the A-A label
# (x 0.342).  The integration proof (run 20261109T062834910Z) printed the
# dowel note on sheet 1 as a second note 1, its flag on sheet 2.
RELIEF_NOTE_NUMBER = 1
ENGAGEMENT_NOTE_NUMBER = 2
RELIEF_FLAG = f"SEE NOTE {RELIEF_NOTE_NUMBER}"
NOTE_CHAR_HEIGHT = 0.0025
NOTE_ROW_HEIGHT = 0.0044
# 48 characters (~1.93 mm each) end note 1 near x 0.315, 14 mm left of the
# SECTION A-A label's 0.329 (run 20261208T215117851Z: at 58 its rows ran
# into that label and read as one block with it, rule 15).
NOTE_WIDTH = 48
# Note 1 states when the top relief is cut and its fit, only for a bar
# thicker than the MHA-DT-VN-52 shoulder (owner ruling 2026-12-08, Pedro,
# "(c) relief only when needed"; dt_cone_swing_platform_spec): the model, a
# nominal bar equal to the shoulder, has no relief, so the relief is drawn in
# its own view, detail D on sheet 2 (RELIEF_DETAIL_*).  Its floor corners
# (RELIEF_CORNER_TEXT, owner audit 2026-11-29, inside-corner seats: the
# MHA-DT-VN-52 head seats on that floor) follow the fit, before the other
# branch: no relief, the shake shimmed at MHA-DT-00 (MHA-DT-VN-73).
RELIEF_FIT_TEXT = f"{PIVOT_RELIEF_IF_THICKER} {RELIEF_CORNER_TEXT} {PIVOT_RELIEF_IF_NOT}"
RELIEF_NOTE = textwrap.fill(
    RELIEF_FIT_TEXT,
    width=NOTE_WIDTH,
    initial_indent=f"{RELIEF_NOTE_NUMBER}. ",
    subsequent_indent="   ",
    break_on_hyphens=False,
)
if len(RELIEF_NOTE.splitlines()) != 5:
    raise AssertionError("note 1 outgrew its five rows over the title block")
ENGAGEMENT_NOTE = f"{ENGAGEMENT_NOTE_NUMBER}. {POST_MOUNT_ENGAGEMENT_NOTE}"
# Sheet 1's only note.  Three rows (ruling Q9) stood at 0.0835, ink
# 0.0712..0.0835 under section A-A's label and over the title block (top
# 0.066); the conditional relief's five rows stand two rows (8.8 mm) higher,
# in the open field left of that label, so the last row ends where the
# third did.
RELIEF_NOTE_XY_UPPER_LEFT = (0.222, 0.0835 + 2 * NOTE_ROW_HEIGHT)
# The conditional top relief is drawn in solid lines in its own labelled
# view, DETAIL D at 4:1 of the pivot end on sheet 2's plan. It shows the
# plate as it is once relieved: the round end about the pivot and the two
# sides out through the north edge, dimensioned there with the .42 width
# and R.21 on the arc, centred on the bore's centre mark.
# History:
# - Machinist review of 5cbe989cdc: "Draw the conditional relief in a
#   labelled view" (Main, 2026-12-08).
# - Machinist review of 20f1da266e, r1 and r3: the earlier phantom drew a
#   5 mm plan side as a solid line and a 3:2 arc as even dashes, which read
#   as hidden lines. That review suggested "draw it in solid lines in its own
#   labelled view".
# Each side stops where it meets the outline: the north edge, or the corner
# round it runs into. The NW .31 round meets the +x side 5.74 north of the
# pivot (Codjiflo on #4233).
RELIEF_LINE_STYLE, RELIEF_LINE_WIDTH = 0, 2  # swLineCONTINUOUS, swLW_THICK
RELIEF_HALF_WIDTH_MM = _sp.PIVOT_BEARING_RELIEF_DIAMETER / 2.0
RELIEF_DETAIL_LETTER = "D"
RELIEF_DETAIL_RADIUS_MM = 10.0
RELIEF_DETAIL_SCALE = (4, 1)
_RELIEF_S = RELIEF_DETAIL_SCALE[0] / RELIEF_DETAIL_SCALE[1] / 1000.0
# The open field right of sheet 2's plan: its 8.84 dimension stands at
# x 0.251; the border is at 0.42.
RELIEF_DETAIL_CENTER = (0.345, 0.190)
RELIEF_DETAIL_SHEET_RADIUS = RELIEF_DETAIL_RADIUS_MM * _RELIEF_S
# The parent letter stands under the plate's north edge (sheet y 0.1231),
# right of the bore callout's leader and left of the .28 dimension's arrow
# (x 0.205).
RELIEF_DETAIL_PARENT_LETTER_XY = (0.189, 0.1145)
# The native "DETAIL D / SCALE 4 : 1" label (~31 x 14 mm), centred under
# the circle. SolidWorks put it 60 mm lower, into the title block, on leaf
# 20261209T060927Z.
RELIEF_DETAIL_LABEL_LOWER_LEFT = (0.3293, 0.1305)
_DIMENSION_TEXT_CALLOUT_ABOVE = 3  # swDimensionTextCalloutAbove
# The .42 sits over the detail circle, with its name above it.
RELIEF_WIDTH_TEXT_XY = (
    RELIEF_DETAIL_CENTER[0],
    RELIEF_DETAIL_CENTER[1] + RELIEF_DETAIL_SHEET_RADIUS + 0.006,
)
RELIEF_WIDTH_CALLOUT = f"TOP RELIEF IF CUT (NOTE {RELIEF_NOTE_NUMBER})"
# R.21 stands outside the circle, up and to the right, with its leader
# running onto the arc's crown side.
RELIEF_END_TEXT_XY = (
    RELIEF_DETAIL_CENTER[0] + 0.85 * RELIEF_DETAIL_SHEET_RADIUS,
    RELIEF_DETAIL_CENTER[1] + 0.85 * RELIEF_DETAIL_SHEET_RADIUS,
)


def relief_side_north_mm(x_mm: float) -> float:
    """Where a relief side at local ``x_mm`` meets the plan outline north of
    the pivot: on a north corner's round when it runs into one, else on the
    north edge."""
    vertices = [(x, z) for _label, x, z in _geo.PLATE_OUTLINE]
    labels = [label for label, _x, _z in _geo.PLATE_OUTLINE]
    for label, corner_x, corner_z, radius in _geo.ROUNDED_CORNERS:
        if corner_z != _geo.NORTH_OVERHANG:
            continue
        index = labels.index(label)
        rays = []
        for neighbour in (vertices[index - 1], vertices[(index + 1) % len(vertices)]):
            dx, dz = neighbour[0] - corner_x, neighbour[1] - corner_z
            length = math.hypot(dx, dz)
            rays.append((dx / length, dz / length))
        half = math.acos(rays[0][0] * rays[1][0] + rays[0][1] * rays[1][1]) / 2.0
        bx, bz = rays[0][0] + rays[1][0], rays[0][1] + rays[1][1]
        reach = radius / math.sin(half) / math.hypot(bx, bz)
        centre_x, centre_z = corner_x + bx * reach, corner_z + bz * reach
        # Past the round's tangent on the north edge (x = centre_x), toward
        # the corner, the outline is the round.
        if (x_mm - centre_x) * (corner_x - centre_x) > 0.0 and abs(x_mm - centre_x) < radius:
            return centre_z + math.sqrt(radius**2 - (x_mm - centre_x) ** 2)
    return _geo.NORTH_OVERHANG


RELIEF_SIDE_NORTH_MM = (
    relief_side_north_mm(-RELIEF_HALF_WIDTH_MM),
    relief_side_north_mm(RELIEF_HALF_WIDTH_MM),
)
if max(
    math.hypot(RELIEF_HALF_WIDTH_MM, north) for north in RELIEF_SIDE_NORTH_MM
) >= RELIEF_DETAIL_RADIUS_MM:
    raise AssertionError("detail D's circle cuts the relief's open end")
# SECTION C-C cuts across the plate through the hold-down hole's axis, so
# the counterbore opening from the underside shows in solid lines and the
# native Hole Wizard callout lands on its wall.  Its cutting line lives on
# the 1:2 plate-profile plan, not in detail B (there it lay ON the hole's
# extension line).  On the plan the default arrows (looking north,
# sheet-down) ran beside the 8.0 extension line and through the R8 leader,
# so the cut looks SOUTH (arrows sheet-up).
#
# The line runs PAST both plate edges (a full section, 27.06 mm across at
# the hold-down station): as a +-9 mm partial cut its sheet-up arrows sat
# inside the plate, and the west letter, 42..55 mm south of the cut where the
# plate flares, landed on the sloped west edge (Main's eye-pass of 8783776d).
# Each end clears its edge at the letter's far station by the letter's half
# width (5.5 model mm at 1:2) plus 1.5.
HOLDDOWN_SECTION_LINE_X_MM = (-26.0, 24.0)
# 3:2, full width, cropped to the strip: the plate edge-on, 26.79 x 6.35 at
# the hold-down station.  At 1:1 (through r8) the Ø3.05/Ø5.56 step was 2.85
# and 3.5 mm of sheet, and machinist review r8 (run 20261019T005546454Z, two
# of three runs, confirmed) read the counterbore as opening on the TOP FACE
# label's side.  Uncropped, the section's outline is the whole plate seen
# past the cut (r8: 71 x 17.5 mm at 1:1), across detail B and into the
# title block.  A fence HOLDDOWN_CROP_MARGIN_MM (model) outside the strip
# crops the view to the strip, with no crop boundary drawn: the fence lies
# off the part, so every printed edge is a real one.  GetOutline pads the
# cropped view 10.95 mm across and 6.86 mm up and down past the strip
# itself, whatever the fence (r9 at a 1.0 mm fence, r10 at 0.5, both 2:1).
# The layout audit holds foreign text out of that padded box, 2 mm inset,
# and the blocking audit the native label within 1.5 mm.  At 2:1 (r10, run
# 20261019T025545367Z) the label under it, detail B's HoldDownX text left of
# it and the title block right of the callout left no place for the strip.
HOLDDOWN_SECTION_SCALE = (3, 2)
HOLDDOWN_CROP_MARGIN_MM = 0.25
# The strip's lower-left (east underside) corner on the sheet, where the
# view is moved once cropped.  Detail B's texts right of its circle clear
# C-C's padded box (inset left 0.1306, inset top 0.0496): TipDowelPivotX's
# (x ..0.1241, y 0.0496..0.0531) and HoldDownX's (x ..0.1305, y
# 0.0450..0.0485) both end left of the inset.  The padded box's foot
# (0.0283) stands 0.7 mm over the native label's top (0.0291), inside the
# blocking audit's 1.5 mm.
HOLDDOWN_STRIP_LOWER_LEFT = (0.1395, 0.0352)
# The hold-down callout, above and right of the hole: DRILL Ø3.05 THRU ALL,
# the Ø5.56 counterbore row and its 3.50 depth, then the counterbore's
# corner limit and the mate (HOLDDOWN_CALLOUT_BELOW).  SolidWorks centres each row on the
# requested point, the second row's baseline on its y; the leader leaves
# the last row's underline at its left end, 1.6 mm before the widest row
# (r8: rows 0.0696..0.0528 for y 0.064, underline from 0.1371 for x
# 0.175).  The leader lands on the counterbore's sheet-right wall at the
# underside (r8's tip).  At 1:1 (r8) that line ran across the strip's left
# piece; here the underline's left end (~0.1568, y 0.0545) stands up and
# left of the hole so the leader drops through the Ø3.05 hole into the
# counterbore, clear of the hole's left wall at the top face and of its
# right wall at the step.  C1 keyed's station (owner decision 2026-11-09, PR
# #1992) widens the strip's east piece 0.28 mm, so the callout stands 0.4 mm
# right of r8's, mid-way in the 0.4 mm of x that keeps every row width's
# leader 0.5 mm clear of both walls.  The block's right end (~0.210) stands
# 6 mm off the title block, its top row (~0.0748) 5.7 mm under the plan
# captions (0.0805).  The corner row (owner audit 2026-11-29) took the
# former FROM UNDERSIDE row's place: four rows, the same block.
HOLDDOWN_CALLOUT_XY = (0.1834, 0.0657)
# Face labels on both sections (machinist review r3 blocker): both sections
# look south (sheet-up arrows), so each draws the top face at its head and
# the underside at its foot (machinist review of e04fd60: A-A looking north
# drew the plate the other way up from C-C).  With no face named a reader
# cannot tell the relief (top) from the counterbore (underside).  Each label
# is a pointer note on its face: (view key, text, model x candidates in mm, model
# y in mm, which candidate -- the one furthest "max" right or "min" left on
# the sheet -- and the note's upper-left corner relative to the tip).  A
# label's text is 22.1 (TOP FACE) / 24.7 (UNDERSIDE) x 3.6 mm (r8).  Each
# tip stands ~2 mm beyond one end of its text, so the leader leaves that end
# without running back through the letters (r6: two leader-through-own-text
# with tips over the text's span).  The layout audit boxes a note with its
# leader, text to tip.  Positions are measured on r3..r8's renders; the tip
# is projected on the face.  A-A's TOP FACE stands over the right-hand piece,
# right of the relief note's text-to-tip box (x <= 0.3637) and over the
# (0.25) text (top ~0.1352); C-C's UNDERSIDE names the face
# its callout's FROM UNDERSIDE names.  No field right of C-C's strip
# holds a 22 mm label short of the hold-down callout and the title block.
FACE_LABELS = (
    # Over A-A's strip, starting 2 mm right of its tip on the right-hand
    # piece's top face (model 5.25..8.95 outboard of the relief).
    ("A-A", TOP_FACE_LABEL, (-6.8, 7.5), PLATE_THICKNESS, "max", (0.002, 0.01815)),
    # Under C-C's strip, left of its native label: the tip on the left
    # piece's underside (0.1463, 0.0352), the text 0.1198..0.1445 x
    # 0.0288..0.0324, 2.0 mm right of detail B's outline (0.1179) and 4.0 mm
    # left of the native label; the leader rises from the text's right end.
    (
        "C-C",
        UNDERSIDE_LABEL,
        (HOLDDOWN_LOCAL_X - 11.1, HOLDDOWN_LOCAL_X + 11.1),
        0.0,
        "min",
        (-0.0265, -0.0028),
    ),
)
# Rows printed under native hole callouts (swDimensionTextCalloutBelow).
# Each tight band names its mate at its own callout (rule 4; machinist
# review r1 blocker: the +-0.1 stations named none).
POST_MOUNT_CALLOUT_BELOW = (
    POST_MOUNT_LOCATING_CALLOUT,
    f"SEE NOTE {ENGAGEMENT_NOTE_NUMBER}",
)
# The post-mount taps' callout, up and LEFT of the sheet-2 plan, in the
# field the profile plan leaves empty on that sheet: the 1.30 notch station
# now owns the band over the plate's top edge.  Round 2 (run
# 20261107T121234299Z) printed the four-row block 88 mm wide, x
# 0.1468..0.2349 and y 0.2433..0.2651 for a request of (0.191, 0.2545).  At
# x 0.105 it spans ~0.061..0.149, 25 mm left of the 1.30 text and over the
# 7.986 line's top end (0.2285) by 15 mm.  Its leader leaves the underline's
# right end and drops to the EAST (sheet-left) tap (_visible_plan_controls),
# the near one, meeting that tap's 7.986 extension line only at the tap.
POST_MOUNT_CALLOUT_XY = (0.105, 0.2545)
# The reamed pivot bore's callout, below sheet 2's plan, over notes 2 and 3.
# r11 left 2.16 mm to the A identifier; 2 mm lower gives more than one
# text-height of separation without crowding the notes.
# At x=0.215, the 106.4 mm below row (MHA-DT-VN-52 SHOULDER ENTERS, SWINGS FREE)
# placed the underline's left knee at x=0.1602, left of the pivot bore (x=0.1769),
# so the diagonal leader rose up-right straight through the letter 'M' (v57
# machinist review, rule 14).  At x=0.242, the left knee sits at x=0.1872, right
# of the bore, so the leader exits cleanly up-left away from the text while
# clearing the detail D parent letter 'D' (x>=0.1866) and NorthEdgeZ's witness.
PIVOT_BORE_CALLOUT_XY = (0.242, 0.097)
# Section A-A's cutting plane on the profile, sheet metres either side of
# the pivot (east, west).  Farm round 3 at (0.019, 0.018) printed each A
# letter 0.07 mm from its C neighbour (layout audit text-clearance, gating:
# 3.09 mm of air needed; A's text [49.8,55.7] mm against C's [55.8,61.7],
# letters ~5.9 mm wide centred on each end).  Ends 23.5 / 22.5 mm out put
# ~4.5 mm of air on both sides, still across the pivot end only.
PIVOT_SECTION_HALF_SPANS = (0.0235, 0.0225)


def plate_edge_mm(z_mm: float, side: int) -> float:
    """Model x of the plate's straight east (-1) / west (+1) edge at ``z_mm``."""
    run = (_part.NORTH_OVERHANG - z_mm) / _part.PLATE_LEN
    if side < 0:
        return -(_part.HALF_WIDTH_N + (_part.EAST_HALF_S - _part.HALF_WIDTH_N) * run)
    return _part.WEST_HALF_N + (_part.WEST_HALF_S - _part.WEST_HALF_N) * run


def holddown_strip_box() -> tuple[float, float, float, float]:
    """Section C-C's strip on the sheet (x0, y0, x1, y1) once placed: the
    east edge at the left (looking south, sheet +x is model +x), the
    underside at the foot."""
    scale = HOLDDOWN_SECTION_SCALE[0] / HOLDDOWN_SECTION_SCALE[1] / 1000.0
    width = plate_edge_mm(HOLDDOWN_LOCAL_Z, 1) - plate_edge_mm(HOLDDOWN_LOCAL_Z, -1)
    x0, y0 = HOLDDOWN_STRIP_LOWER_LEFT
    return (x0, y0, x0 + width * scale, y0 + PLATE_THICKNESS * scale)


def holddown_hole_sheet_x() -> float:
    """The hold-down hole's axis on section C-C's placed strip."""
    scale = HOLDDOWN_SECTION_SCALE[0] / HOLDDOWN_SECTION_SCALE[1] / 1000.0
    east = plate_edge_mm(HOLDDOWN_LOCAL_Z, -1)
    return HOLDDOWN_STRIP_LOWER_LEFT[0] + (HOLDDOWN_LOCAL_X - east) * scale


# The native label: GetExtent 46.2 x 16.45 mm from the requested lower-left
# (r10: 0.15078..0.19694 x 0.01262..0.02907 for (0.1507, 0.0126)), which the
# blocking audit reads; the PDF prints it 2.0 mm left of and 1.7 mm over
# that, 45.9 x 14.6 (r8).  Under the strip, right of C-C's UNDERSIDE label:
# printed 0.1485..0.1944 x 0.0143..0.0289, 4.0 mm right of that label's
# text, its top 6.3 mm under the strip's foot, 1.6 mm over the border.
HOLDDOWN_SECTION_LABEL_LOWER_LEFT = (0.1505, 0.0126)


def holddown_section_line_model_points() -> tuple[tuple[float, float, float], ...]:
    """The C-C cutting line's ends, part metres, past both edges at the hole."""
    return tuple(
        (x / 1000.0, PLATE_THICKNESS / 1000.0, HOLDDOWN_LOCAL_Z / 1000.0)
        for x in HOLDDOWN_SECTION_LINE_X_MM
    )




def _set_connected_section_lines(drawing_model: Any) -> None:
    """One whole cutting-plane line joins each pair of section arrows.

    swDetailingSectionViewLineStyleDisplay = StandardWithConnector (0), as in
    draw_fr_top_frame (rule 9: arrows standing alone are not a cutting plane).
    """
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceInteger(542, 0, 0):
        raise RuntimeError("failed to set connected section cutting lines")
    if extension.GetUserPreferenceInteger(542, 0) != 0:
        raise RuntimeError("section cutting-line style did not persist")


def _place_detail_parent_letter(
    adapter: Any, parent: Any, letter: str, xy: tuple[float, float]
) -> None:
    circles = [
        circle
        for circle in (
            _early_bound(item, "IDetailCircle")
            for item in _read_member(_early_bound(parent, "IView"), "GetDetailCircles") or ()
        )
        if circle.GetLabel() == letter
    ]
    if len(circles) != 1:
        raise RuntimeError(f"expected one detail {letter} circle, found {len(circles)}")
    circle = circles[0]
    circle.SetLabelPosition(*xy)  # VT_VOID; prove by readback.
    rebuild_drawing(adapter, label=f"place detail {letter} parent letter")
    actual = tuple(float(value) for value in circle.GetLabelPosition())
    if (
        len(actual) != 2
        or not all(math.isfinite(value) for value in actual)
        or math.dist(actual, xy) > 1e-8
    ):
        raise RuntimeError(f"detail {letter} parent letter did not persist: {actual}")


# What is left of each pivot-axis extension line next to its dimension line
# once the axis prints as a centre line.
PIVOT_WITNESS_STUB = 0.002


def _pivot_witnesses_as_centerlines(
    adapter: Any, view: Any, annotations: list[Any], *, label: str
) -> None:
    """Draw the pivot bore's axis as a centre line where the dimensions run
    from it (machinist review of 20f1da266e, r1 and r3: their extension
    lines ran continuous the length of the plate and read as an edge).

    Each such extension line is the dimension's vertical ink at the pivot's
    sheet x.  Its gap is widened until only PIVOT_WITNESS_STUB is left next
    to the dimension line.  Which of the two gaps owns that line is found by
    trial and read back, never assumed, as in ``_start_witness_past``.
    ``SetExtensionLineAsCenterline`` cannot do this: leaf 20261209T054348Z
    read it back False on a witness from a sketch point.  A centre line
    (thin, swLineCENTER) is then sketched along the axis over the span the
    extension lines covered."""
    pivot_x = model_point_in_view(adapter, view, (0.0, 0.0, 0.0), label=f"{label} pivot")[0]
    span: list[float] = []
    for annotation in annotations:

        def pivot_ink(a: Any = annotation) -> list[tuple[float, float]]:
            return [
                (min(segment.y0, segment.y1), max(segment.y0, segment.y1))
                for segment in _display_lines(adapter, _display_data(adapter, a))
                if abs(segment.x0 - segment.x1) < 1e-8
                and abs(segment.x0 - pivot_x) < 0.0003
                and abs(segment.y1 - segment.y0) > 0.001
            ]

        lines = pivot_ink()
        if not lines:
            continue
        name = dimension_name(adapter, annotation)
        if len(lines) != 1:
            raise RuntimeError(f"{label} {name}: {len(lines)} lines at the pivot axis")
        low, high = lines[0]
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        shortened = False
        for index in (0, 1):
            ok, _use_doc, gap = display.GetWitnessLineGap(index, False, 0.0)
            if ok is not True:
                raise RuntimeError(f"{label} {name}: witness gap {index} could not be read")
            widened = float(gap) + (high - low) - PIVOT_WITNESS_STUB
            if display.SetWitnessLineGap(index, False, widened) is not True:
                raise RuntimeError(f"{label} {name}: witness gap {index} was refused")
            rebuild_drawing(adapter, label=f"{label} {name} witness {index}")
            moved = pivot_ink()
            if len(moved) == 1 and abs(moved[0][1] - moved[0][0] - PIVOT_WITNESS_STUB) < 0.0005:
                shortened = True
                break
            if display.SetWitnessLineGap(index, False, float(gap)) is not True:
                raise RuntimeError(f"{label} {name}: witness gap {index} not restored")
            rebuild_drawing(adapter, label=f"{label} {name} witness {index} restored")
        if not shortened:
            raise RuntimeError(f"{label} {name}: neither witness gap shortened the pivot line")
        print(f"{label} {name}: pivot witness {index} cut to its stub; it spanned {low}..{high}")
        span += [low, high]
    if not span:
        raise RuntimeError(f"{label}: no dimension runs from the pivot axis")
    ends = {"axis": ((pivot_x, min(span)), (pivot_x, max(span)))}
    axis = sketch_lines(
        adapter, view, ends, style=CENTER_LINE_STYLE, width=CENTER_LINE_WEIGHT, label=f"{label} pivot axis"
    )
    rebuild_drawing(adapter, label=f"{label} pivot axis")
    require_placed(
        adapter,
        axis,
        style=CENTER_LINE_STYLE,
        width=CENTER_LINE_WEIGHT,
        label=f"{label} pivot axis",
        stage="after rebuild",
    )


_COSMETIC_THREAD_LAYER = "COSMETIC-THREADS-HIDDEN"


def _hide_cosmetic_threads(adapter: Any, view: Any, *, label: str) -> None:
    """Hide a plan view's redundant model cosmetic-thread ink and its native
    "1/4-20 Tapped Hole" callout note: the 2X Hole Wizard callout states the
    taps.  SolidWorks shows the model's thread callout in the first view of
    the part on EACH sheet, so both plans need it (farm round 3 printed it on
    sheet 2's plan, a second leader to the west tap)."""
    draw = adapter.currentModel
    manager = _early_bound(draw.GetLayerManager(), "ILayerMgr")
    layer = manager.GetLayer(_COSMETIC_THREAD_LAYER)
    if layer is None:
        if (
            int(
                manager.AddLayer(
                    _COSMETIC_THREAD_LAYER,
                    "cosmetic thread ink hidden in profile view",
                    0,
                    0,
                    0,
                )
            )
            != 1
        ):
            raise RuntimeError("failed to add hidden cosmetic-thread layer")
        layer = manager.GetLayer(_COSMETIC_THREAD_LAYER)
    layer = _early_bound(layer, "ILayer")
    layer.Visible = False
    if bool(layer.Visible) or bool(layer.Printable):
        raise RuntimeError("cosmetic-thread layer did not remain hidden")

    hidden = 0
    hidden_callouts = 0
    for raw_annotation in _early_bound(view, "IView").GetAnnotations() or ():
        annotation = _early_bound(raw_annotation, "IAnnotation")
        if int(annotation.GetType()) != 1:  # swCosmeticThread
            continue
        annotation.Layer = _COSMETIC_THREAD_LAYER
        if str(annotation.Layer or "") != _COSMETIC_THREAD_LAYER:
            raise RuntimeError(f"{label} cosmetic thread refused the hidden layer")
        thread = _early_bound(annotation.GetSpecificAnnotation(), "ICThread")
        raw_callout = _read_member(thread, "ThreadCallout")
        if raw_callout is not None:
            callout = _early_bound(raw_callout, "INote")
            callout_annotation = _early_bound(
                _read_member(callout, "GetAnnotation"), "IAnnotation"
            )
            callout_annotation.Layer = _COSMETIC_THREAD_LAYER
            if str(callout_annotation.Layer or "") != _COSMETIC_THREAD_LAYER:
                raise RuntimeError(f"{label} thread callout refused the hidden layer")
            hidden_callouts += 1
        hidden += 1
    if not hidden:
        raise RuntimeError(f"{label} has no cosmetic thread to hide")
    if not hidden_callouts:
        raise RuntimeError(f"{label} cosmetic threads have no callout note to hide")
    rebuild_drawing(adapter, label=f"hide {label} cosmetic threads")


def _assert_one_post_tap_callout(view: Any, *, label: str) -> None:
    """Readback: the plan prints the post taps exactly once, through the 2X
    Hole Wizard callout.  Every cosmetic thread and its callout note stays on
    the hidden layer, and exactly one visible hole callout names the thread."""
    thread = POST_MOUNT_SPEC.size
    tap_callouts = 0
    for raw_annotation in _early_bound(view, "IView").GetAnnotations() or ():
        annotation = _early_bound(raw_annotation, "IAnnotation")
        kind = int(annotation.GetType())
        if kind == 1:  # swCThread
            if str(annotation.Layer or "") != _COSMETIC_THREAD_LAYER:
                raise RuntimeError(f"{label}: a cosmetic thread prints")
            raw_callout = _read_member(
                _early_bound(annotation.GetSpecificAnnotation(), "ICThread"),
                "ThreadCallout",
            )
            if raw_callout is not None:
                note = _early_bound(
                    _read_member(_early_bound(raw_callout, "INote"), "GetAnnotation"),
                    "IAnnotation",
                )
                if str(note.Layer or "") != _COSMETIC_THREAD_LAYER:
                    raise RuntimeError(f"{label}: a cosmetic thread callout prints")
        elif kind == 4:  # swDisplayDimension
            if str(annotation.Layer or "") == _COSMETIC_THREAD_LAYER:
                continue
            display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
            if not display.IsHoleCallout():
                continue
            if any(thread in str(display.GetText(part) or "") for part in (1, 2, 3, 4)):
                tap_callouts += 1
    if tap_callouts != 1:
        raise RuntimeError(f"{label}: {tap_callouts} visible {thread} tap callouts, expected 1")


# Sheet 2's .28 (NorthEdgeZ) extension line runs along the plate's north
# edge from its sheet-left end to the dimension line (round 3: x 169.8..206.0
# mm at y 123.2); the pivot ream's callout leader rises from the lower left
# through that edge to the bore (x ~175.7 there), a gating leader crossing.
# The extension line starts this far (sheet metres) right of the pivot axis,
# past the leader and the bore rim, still collinear with the edge it names.
NORTH_EDGE_WITNESS_START_PAST_PIVOT = 0.003


def _start_witness_past(
    adapter: Any, annotation: Any, *, witness_y: float, start_x: float, label: str
) -> None:
    """Widen the gap of the one extension line of ``annotation`` lying along
    sheet ``witness_y`` until it starts at ``start_x`` (the PlateThk witness
    recipe above).  Which of the two gaps owns that line is read back, never
    assumed: the other is restored if the first did not move it."""
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")

    def witness_start() -> float:
        starts = [
            min(segment.x0, segment.x1)
            for segment in _display_lines(adapter, _display_data(adapter, annotation))
            if abs(segment.y0 - segment.y1) < 1e-8 and abs(segment.y0 - witness_y) < 0.0005
        ]
        if len(starts) != 1:
            raise RuntimeError(f"{label}: expected one extension line at y {witness_y}, read {starts}")
        return starts[0]

    widen = start_x - witness_start()
    if widen <= 0.0:
        return
    for index in (0, 1):
        ok, _use_doc, old_gap = display.GetWitnessLineGap(index, False, 0.0)
        if ok is not True:
            raise RuntimeError(f"{label}: witness gap {index} could not be read")
        if display.SetWitnessLineGap(index, False, float(old_gap) + widen) is not True:
            raise RuntimeError(f"{label}: witness gap {index} was refused")
        rebuild_drawing(adapter, label=f"{label} witness gap {index}")
        if abs(witness_start() - start_x) < 0.0003:
            print(f"{label}: witness {index} now starts at {start_x}")
            return
        if display.SetWitnessLineGap(index, False, float(old_gap)) is not True:
            raise RuntimeError(f"{label}: witness gap {index} could not be restored")
        rebuild_drawing(adapter, label=f"{label} witness gap {index} restored")
    raise RuntimeError(f"{label}: neither witness gap moved the line at y {witness_y}")



def _position_section_label(adapter: Any, section: Any) -> None:
    """Keep the native section caption below, rather than inside, the section."""
    notes = tuple(_read_member(section, "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native section label, found {len(notes)}")
    note = _early_bound(notes[0], "INote")
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    target = (*SECTION_LABEL_XY, 0.0)
    if not annotation.SetPosition2(*target):
        raise RuntimeError("failed to position native section label")
    adapter.currentModel.EditRebuild3()
    actual = tuple(float(value) for value in _read_member(annotation, "GetPosition"))
    if max(abs(actual[i] - target[i]) for i in range(3)) > 1e-8:
        raise RuntimeError(
            f"native section label position did not persist: {actual}; "
            f"requested={target}"
        )


# INote.GetExtent is read off the drawing as displayed, to the pixel: every
# maximised 1280x752 seat (2.1 px/mm) read detail B's box at the same point,
# 0.22/-0.16 mm off its request, and a 1024x640 one (0.95 px/mm) left it
# 0.70/-0.39 mm off after both corrections -- each residual under one pixel.
# The label is moved and read zoomed onto its own box, plus this margin, so
# a pixel is about a tenth of a millimetre whatever the seat's window.
VIEW_LABEL_ZOOM_MARGIN = 0.005


def _position_view_label(
    adapter: Any,
    view: Any,
    lower_left: tuple[float, float],
    *,
    label: str,
) -> None:
    """Move a view's native label so its box's lower-left lands at ``lower_left``.

    The label's anchor is not its box corner, so the move is measured: read
    ``INote.GetExtent``, shift the anchor by the corner's error, read back,
    all zoomed onto the requested box (:data:`VIEW_LABEL_ZOOM_MARGIN`).
    The sheet scale is pinned first; finalization re-applying it must not
    move a dynamic label after this readback.  The script's only notes in
    these views are the face labels (:data:`FACE_LABELS`); the native label
    is the view's one other note.
    """
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    sheet = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
    if not sheet.SetScale(*SHEET_SCALE, False, False):
        raise RuntimeError(f"cannot pin sheet scale before {label} placement")
    face_labels = {text for _key, text, *_ in FACE_LABELS}
    notes = tuple(
        note
        for note in (
            _early_bound(item, "INote") for item in _read_member(view, "GetNotes") or ()
        )
        if str(note.GetText()) not in face_labels
    )
    if len(notes) != 1:
        raise RuntimeError(f"expected one native {label}, found {len(notes)} notes")
    note = notes[0]
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    extent = tuple(float(v) for v in note.GetExtent())
    size = (extent[3] - extent[0], extent[4] - extent[1])
    centre = (lower_left[0] + size[0] / 2.0, lower_left[1] + size[1] / 2.0)
    with _zoomed_on(adapter, centre, max(size) / 2.0 + VIEW_LABEL_ZOOM_MARGIN):
        for _attempt in range(2):
            extent = tuple(float(v) for v in note.GetExtent())
            error = (lower_left[0] - extent[0], lower_left[1] - extent[1])
            if max(abs(error[0]), abs(error[1])) < 0.0002:
                break
            anchor = tuple(float(v) for v in _read_member(annotation, "GetPosition"))
            moved = (anchor[0] + error[0], anchor[1] + error[1], 0.0)
            if not annotation.SetPosition2(*moved):
                raise RuntimeError(f"failed to position native {label}")
            adapter.currentModel.EditRebuild3()
        extent = tuple(float(v) for v in note.GetExtent())
    print(f"{label}: requested lower-left={lower_left} extent={extent}")
    if max(abs(lower_left[0] - extent[0]), abs(lower_left[1] - extent[1])) > 0.0005:
        raise RuntimeError(
            f"native {label} landed at {extent[:2]}, requested {lower_left}"
        )


def _create_detail_view(
    adapter: Any,
    parent_view: Any,
    *,
    model_center_mm: tuple[float, float, float],
    radius_mm: float,
    view_xy: tuple[float, float],
    detail_label: str,
    scale: tuple[int, int],
    label: str,
) -> Any:
    """Create a circular detail view around one model point of ``parent_view``.

    The circle is sketched in the parent view's own sketch space: the model
    point is projected to the sheet, then through the sketch transform, the same
    path ``create_section_view`` uses for its cutting line.
    """
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    if not ddoc.ActivateView(view_name(adapter, parent_view)):
        raise RuntimeError(f"failed to activate detail parent view ({label})")
    draw.ClearSelection2(True)
    center_m = tuple(value / 1000.0 for value in model_center_mm)
    rim_m = (center_m[0] + radius_mm / 1000.0, center_m[1], center_m[2])
    sheet = [
        model_point_in_view(adapter, parent_view, point, label=f"{label} {name}")
        for name, point in (("centre", center_m), ("rim", rim_m))
    ]
    sketch = _early_bound(_early_bound(parent_view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in sheet:
        point = _early_bound(
            math_utility.CreatePoint(double_array([float(x), float(y), 0.0])),
            "IMathPoint",
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    previous_add_to_db = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    try:
        circle = sketch_manager.CreateCircle(*points[0], *points[1])
    finally:
        sketch_manager.AddToDB = previous_add_to_db
    if circle is None:
        raise RuntimeError(f"failed to sketch the detail circle ({label})")
    selection_manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    selection_data = selection_manager.CreateSelectData()
    selection_data.View = parent_view
    selectable = _sw_type_info.early_bound_or_flag(circle, "ISketchSegment", "Select4")
    if not selectable.Select4(False, selection_data):
        raise RuntimeError(f"failed to select the detail circle ({label})")
    detail = ddoc.CreateDetailViewAt4(
        float(view_xy[0]),
        float(view_xy[1]),
        0.0,
        0,  # swDetViewSTANDARD
        float(scale[0]),
        float(scale[1]),
        detail_label,
        1,  # swDetCircleCIRCLE
        True,  # FullOutline
        False,  # JaggedOutline
        False,  # NoOutline
        5,
    )
    draw.ClearSelection2(True)
    if detail is None:
        raise RuntimeError(f"CreateDetailViewAt4 returned no view ({label})")
    detail = _sw_type_info.early_bound_or_flag(
        detail, "IView", "SetViewPosition", "Position"
    )
    rebuild_drawing(adapter, label=f"create detail view {detail_label}")
    # CreateDetailViewAt4 puts the circle's centre on (x, y), but a fresh
    # detail view's readbacks lag its ink: on leaf 20260928T075849Z-1-882b4704
    # the outline was centred on the request while ModelToViewTransform
    # projected the centre 99 mm below it and Position read 99 mm below where
    # SetViewPosition later had to put it.  A loop that trusted the
    # projection moved a correctly placed view 99 mm up and needed a second
    # move to bring it back; on three #1105 leaves the projection then read
    # "on target" while the outline sat 99 mm high, and the view stayed there.
    # GetOutline is the ink (the scaled circle of DETAIL_RADIUS_MM, its label is
    # placed separately), and SetViewPosition moves that ink by the
    # difference from the Position it reads, so place by the outline and only
    # verify the projection afterwards, once it has caught up.
    landed = view_xy
    for attempt in range(4):
        outline = tuple(float(v) for v in detail.GetOutline())
        landed = ((outline[0] + outline[2]) / 2.0, (outline[1] + outline[3]) / 2.0)
        anchor = tuple(float(v) for v in detail.Position)
        print(
            f"detail {detail_label} pass {attempt}: anchor={anchor} "
            f"outline_centre={landed} outline={outline}"
        )
        if max(abs(landed[0] - view_xy[0]), abs(landed[1] - view_xy[1])) < 0.0002:
            break
        moved = (
            anchor[0] + view_xy[0] - landed[0],
            anchor[1] + view_xy[1] - landed[1],
        )
        if not detail.SetViewPosition(double_array(list(moved)), False):
            raise RuntimeError(f"failed to position the detail view ({label})")
        rebuild_drawing(adapter, label=f"place detail view {detail_label}")
    else:
        raise RuntimeError(
            f"detail {detail_label} outline centre stayed at {landed}, "
            f"requested {view_xy}"
        )
    # Every later placement on this view projects through its transform, so
    # it must agree with the ink before anything is hung on it.  Rebuilds
    # alone left it stale through three reads on 4 of 41 leaves (#1336); the
    # settle reads it behind the view barrier.
    projected = settle_detail_projection(
        adapter,
        detail,
        center_m,
        ink_xy=landed,
        tolerance_xy=(0.0005, 0.0005),
        label=f"detail {detail_label}",
    )
    print(
        f"detail {detail_label}: parent_sheet_centre={sheet[0]} "
        f"sketch_centre={points[0]} requested={view_xy} landed={landed} "
        f"projected={projected} outline={tuple(float(v) for v in detail.GetOutline())}"
    )
    return detail


def _look_section_south(
    adapter: Any, parent: Any, section: Any, cut: Any, *, z_mm: float, label: str
) -> None:
    """Point a plan section's arrows sheet-up (looking south), top face up.

    The view direction is read from the section's own projection, not from
    arrow-array layouts: with screen-right r and screen-up u, the sight line
    is u x r, so it runs along -z (south) exactly when model +x's sheet-x sign
    times model +y's sheet-y sign is positive.  Folded about the cutting line
    as projected, model +x stays sheet-right and the top face (+y) stands at
    the head; a view turned 180 degrees also looks south but reads both signs
    negative and is refused.  Both sections share this orientation (machinist
    review of e04fd60: A-A looking north drew the top face at its foot,
    opposite to C-C).
    """
    z = z_mm / 1000.0

    def steps() -> tuple[float, float]:
        base = model_point_in_view(
            adapter, section, (0.0, 0.003, z), label=f"{label} origin"
        )
        east = model_point_in_view(
            adapter, section, (0.001, 0.003, z), label=f"{label} +x"
        )
        up = model_point_in_view(adapter, section, (0.0, 0.004, z), label=f"{label} +y")
        return (float(east[0] - base[0]), float(up[1] - base[1]))

    east_step, up_step = steps()
    if east_step * up_step < 0.0:
        reversed_cut = not bool(cut.GetReversedCutDirection())
        cut.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label=f"section {label} looks south")
        if bool(cut.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError(f"section {label} cut direction did not persist")
        east_step, up_step = steps()
    if not (east_step > 0.0 and up_step > 0.0):
        raise RuntimeError(
            f"section {label} does not look south top face up: sheet steps of "
            f"model +x {east_step}, +y {up_step}"
        )
    print(
        f"section {label}: reversed={bool(cut.GetReversedCutDirection())} "
        f"east_step={east_step} up_step={up_step} "
        f"arrows={tuple(float(v) for v in (cut.GetArrowInfo() or ()))} "
        f"texts={tuple(float(v) for v in (cut.GetTextInfo() or ()))} "
        f"parent_line_info="
        f"{tuple(float(v) for v in (_early_bound(parent, 'IView').GetSectionLineInfo2() or ()))}"
    )


# A-A's bore axis at the underside on the sheet: the strip's foot, centred on
# SECTION_CENTER's y as when the section looked north (the PlateThk witness
# check reads this level and the top face's, 2 x 6.35 mm above it), and the
# axis where it stood then.  Reversed, SolidWorks kept the cut-plane origin
# (the underside) at its old sheet y, 0.12635, and drew the strip upward from
# there, 12.7 mm higher (run 20261023T181910549Z: relief floor at 0.13855).
PIVOT_SECTION_BORE_XY = (0.372, SECTION_SHIFT[1] + 0.09865)
# Looking south, A-A's outline is the whole plate south of the cut, 131 mm
# across at 2:1 (run 20261023T182942818Z: 28.2 mm past the border), as C-C's
# was (r9), so it is cropped to its strip the same way -- but only once its
# model dimensions are imported and curated: cropped first, the PlateThk
# import found nothing to attach to (run 20261023T185029293Z), its native
# witnesses standing at the plate's far south-west extent.  The carrier
# section crops after curating the same way.
PIVOT_CROP_MARGIN_MM = HOLDDOWN_CROP_MARGIN_MM


def _place_pivot_section(adapter: Any, section: Any) -> None:
    """Move A-A so its bore axis at the underside stands on
    PIVOT_SECTION_BORE_XY."""
    native = _early_bound(section, "IView")
    target = PIVOT_SECTION_BORE_XY
    for _attempt in range(3):
        origin = model_point_in_view(
            adapter, section, (0.0, 0.0, 0.0), label="A-A underside at the bore"
        )
        error = (target[0] - float(origin[0]), target[1] - float(origin[1]))
        if max(abs(error[0]), abs(error[1])) < 0.00005:
            break
        position = tuple(float(value) for value in native.Position)
        moved = [position[0] + error[0], position[1] + error[1]]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to move section A-A onto its strip station")
        rebuild_drawing(adapter, label="place section A-A strip")
    else:
        raise RuntimeError(
            f"section A-A bore axis landed at {tuple(origin[:2])}, requested {target}"
        )
    print(
        f"section A-A bore axis at the underside: {tuple(float(v) for v in origin[:2])} "
        f"outline={tuple(float(value) for value in native.GetOutline())}"
    )


def _crop_pivot_section(adapter: Any, section: Any) -> None:
    """Crop A-A to its strip, then prove its bore axis still stands on
    PIVOT_SECTION_BORE_XY."""
    corners = [
        model_point_in_view(
            adapter,
            section,
            (plate_edge_mm(0.0, side) / 1000.0, y_mm / 1000.0, 0.0),
            label=f"A-A strip corner {side:+d}",
        )
        for side, y_mm in ((-1, 0.0), (1, PLATE_THICKNESS))
    ]
    margin = PIVOT_CROP_MARGIN_MM * 2.0 / 1000.0
    xs = [float(corner[0]) for corner in corners]
    ys = [float(corner[1]) for corner in corners]
    fence = (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)
    _crop_section_to_fence(adapter, section, fence, label="A-A")
    _place_pivot_section(adapter, section)


def _look_holddown_section_south(
    adapter: Any, parent: Any, section: Any, cut: Any
) -> None:
    """Point section C-C's arrows sheet-up (looking south) and prove the strip.

    The strip must be the full width of the 6.35 plate at the hold-down
    station, at HOLDDOWN_SECTION_SCALE.
    """
    _look_section_south(
        adapter, parent, section, cut, z_mm=HOLDDOWN_LOCAL_Z, label="C-C"
    )
    low, high = _holddown_strip_corners(adapter, section)
    span = (high[0] - low[0], high[1] - low[1])
    print(f"section C-C: strip_span_m={span}")
    strip = holddown_strip_box()
    expected = (strip[2] - strip[0], strip[3] - strip[1])
    if any(abs(abs(span[i]) - expected[i]) > 1e-6 for i in (0, 1)):
        raise RuntimeError(
            f"section C-C strip is {span}, expected the "
            f"{HOLDDOWN_SECTION_SCALE[0]}:{HOLDDOWN_SECTION_SCALE[1]} {expected} full width"
        )


def _holddown_strip_corners(
    adapter: Any, section: Any
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Section C-C's strip as projected: (east underside, west top), sheet m."""
    z = HOLDDOWN_LOCAL_Z / 1000.0
    east = plate_edge_mm(HOLDDOWN_LOCAL_Z, -1) / 1000.0
    west = plate_edge_mm(HOLDDOWN_LOCAL_Z, +1) / 1000.0
    low = model_point_in_view(
        adapter, section, (east, 0.0, z), label="C-C strip east underside"
    )
    high = model_point_in_view(
        adapter, section, (west, PLATE_THICKNESS / 1000.0, z), label="C-C strip west top"
    )
    return (float(low[0]), float(low[1])), (float(high[0]), float(high[1]))


def _crop_section_to_fence(
    adapter: Any, section: Any, fence: tuple[float, float, float, float], *, label: str
) -> None:
    """Crop a section view to a sheet rectangle (left, foot, right, head).

    The fence is sketched direct to the database in the view's own sketch and
    handed to ``IView.Crop2`` with no boundary drawn (the rocker-arm
    support's VIEW B crop).  The crop is proved by the outline still holding
    the fence and shrinking.
    """
    left, foot, right, head = fence
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    native = _early_bound(section, "IView")
    if not ddoc.ActivateView(view_name(adapter, section)):
        raise RuntimeError(f"failed to activate section {label} for its crop")
    draw.ClearSelection2(True)
    before = tuple(float(value) for value in native.GetOutline())
    sketch = _early_bound(native.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    corners = []
    for x, y in ((left, head), (right, foot)):
        point = _early_bound(
            math_utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        corners.append(tuple(float(value) for value in projected.ArrayData))
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    try:
        segments = tuple(
            sketch_manager.CreateCornerRectangle(*corners[0], *corners[1]) or ()
        )
    finally:
        sketch_manager.AddToDB = previous_add_to_db
    if len(segments) != 4:
        raise RuntimeError(
            f"section {label} crop fence has {len(segments)} segments, not 4"
        )
    for segment in segments:
        if not _early_bound(segment, "ISketchSegment").Select4(True, None):
            raise RuntimeError(f"failed to select the section {label} crop fence")
    selected = int(draw.SelectionManager.GetSelectedObjectCount2(-1))
    # IView.Crop2 returns swCropViewErrors_e, where 1 is NoError.
    status = int(native.Crop2(False, True, 0))
    print(f"section {label} Crop2 status {status} with {selected} entities selected")
    if status != 1:
        raise RuntimeError(
            f"failed to crop section {label} to its strip: Crop2 status {status}"
        )
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    native.UpdateViewDisplayGeometry()
    if not bool(native.IsCropped()):
        raise RuntimeError(f"section {label} did not retain its crop")
    after = tuple(float(value) for value in native.GetOutline())
    print(f"section {label} outline: before crop {before}, after {after}")
    # The outline pads past the fence (r9: +19.9 mm across a 55.6 mm fence,
    # +11.7 mm up a 14.7 mm one; the carrier's and nameplate's crops read
    # the same), so the proof is the carrier section's: the outline still
    # holds the fence and lost the plate past it (r9: 131 -> 75.5 mm).
    if (
        len(after) != 4
        or after[0] > left
        or after[1] > foot
        or after[2] < right
        or after[3] < head
        or after[2] - after[0] > 0.75 * (before[2] - before[0])
        or after[2] - after[0] > (right - left) + 0.03
    ):
        raise RuntimeError(
            f"section {label} crop is not its strip fence "
            f"{(left, foot, right, head)}: outline {before} -> {after}"
        )


def _crop_and_place_holddown_section(adapter: Any, section: Any) -> None:
    """Crop section C-C to its strip, then move the strip onto
    HOLDDOWN_STRIP_LOWER_LEFT.

    The fence is a rectangle HOLDDOWN_CROP_MARGIN_MM (model) outside the
    strip (:func:`_crop_section_to_fence`); the move is proved by the
    projected strip landing on its target.
    """
    native = _early_bound(section, "IView")
    scale = HOLDDOWN_SECTION_SCALE[0] / HOLDDOWN_SECTION_SCALE[1] / 1000.0
    margin = HOLDDOWN_CROP_MARGIN_MM * scale
    low, high = _holddown_strip_corners(adapter, native)
    left, right = min(low[0], high[0]) - margin, max(low[0], high[0]) + margin
    foot, head = min(low[1], high[1]) - margin, max(low[1], high[1]) + margin
    _crop_section_to_fence(adapter, section, (left, foot, right, head), label="C-C")
    target = HOLDDOWN_STRIP_LOWER_LEFT
    for _attempt in range(3):
        low, high = _holddown_strip_corners(adapter, native)
        lower_left = (min(low[0], high[0]), min(low[1], high[1]))
        error = (target[0] - lower_left[0], target[1] - lower_left[1])
        if max(abs(error[0]), abs(error[1])) < 0.0001:
            break
        position = tuple(float(value) for value in native.Position)
        moved = [position[0] + error[0], position[1] + error[1]]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to move section C-C onto its strip target")
        rebuild_drawing(adapter, label="place section C-C strip")
    else:
        raise RuntimeError(
            f"section C-C strip landed at {lower_left}, requested {target}"
        )
    print(
        f"section C-C strip lower-left={lower_left} requested={target} "
        f"outline={tuple(float(value) for value in native.GetOutline())}"
    )


def callout_below_definitions(
    definitions: dict[int, str], rows: tuple[str, ...]
) -> dict[int, str]:
    """``rows`` in the CalloutBelow definition (8), every other part as read.

    swDimensionTextCalloutBelowDefinition (8) pairs with the writable
    swDimensionTextCalloutBelow (4); the prefix, suffix and above
    definitions (5, 6, 7) keep their Hole Wizard variables, so the size,
    depth and thread stay associative (draw_ch_channel_lever's
    _name_hole_mate).
    """
    if set(definitions) != {5, 6, 7, 8}:
        raise RuntimeError(f"unexpected hole callout parts: {definitions!r}")
    if definitions[8].strip():
        raise RuntimeError(f"hole callout already prints below: {definitions!r}")
    return {**definitions, 8: "\n".join(rows)}


def process_after_size(definitions: dict[int, str], process: str, *, label: str) -> dict[int, str]:
    """``process`` in the one native THRU row, after the size and before THRU.

    Rule 26 orders a hole callout size, process, depth: ``Ø.2500 +.0005/.0000
    REAM THRU ALL``, ``Ø.120 DRILL THRU ALL``.  The size and depth stay
    native and associative: the Hole Wizard writes the depth as its
    ``<hw-thru>`` variable (round 1 seat: ``<MOD-DIAM> <hw-diam> <hw-thru>``),
    or as literal THRU text.
    """
    # Exactly "<hw-thru>", so "<hw-thruholedia>" (the hold-down's drill size)
    # is neither the depth token nor a second THRU row.
    thru = re.compile(r"<hw-thru>|\bTHRU\b")
    thru_parts = [part for part in (5, 6, 7) if thru.search(definitions[part])]
    if len(thru_parts) != 1:
        raise RuntimeError(f"{label}: THRU row is not one upper part: {definitions!r}")
    part = thru_parts[0]
    updated, count = thru.subn(
        lambda match: f"{process} {match.group(0)}", definitions[part], count=1
    )
    if count != 1:
        raise RuntimeError(f"{label}: no THRU token in {definitions[part]!r}")
    return {**definitions, part: updated}


def holddown_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """HOLDDOWN_PROCESS after the drilled size in the native THRU row; the
    face and mate below.  The counterbore row stays "⌴ Ø5.56 ↧3.50"
    (machinist review r1: "DRILL ⌴ Ø5.56" read as drilling the counterbore).
    """
    return process_after_size(
        callout_below_definitions(definitions, HOLDDOWN_CALLOUT_BELOW),
        HOLDDOWN_PROCESS,
        label="hold-down",
    )


def pivot_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """PIVOT_PROCESS after the reamed size; the running fit below."""
    return process_after_size(
        callout_below_definitions(definitions, PIVOT_BORE_CALLOUT_BELOW),
        PIVOT_PROCESS,
        label="pivot",
    )


def _omit_post_mount_thread_class(display: Any) -> None:
    """Rule 2: the title block owns class 2B; keep the native tap variables.

    The existing helper proves the prefix definition lost only its class
    token/dash.  Resolved-row readback also refuses a still-printed class.
    This changes no Hole Wizard thread metadata or model association.
    """
    # #912: remove this local wrapper/callsite once add_native_hole_callout
    # applies the existing omission helper and readback by default.
    if POST_MOUNT_SPEC.thread_class != "2B":
        raise RuntimeError(
            "v2 post-mount tapped holes: only title-block default class 2B "
            f"may be omitted, got {POST_MOUNT_SPEC.thread_class!r}"
        )
    omit_title_block_thread_class(display, label="v2 post-mount tapped holes")
    native = _early_bound(display, "IDisplayDimension")
    resolved = [str(native.GetText(part) or "") for part in (1, 2, 3, 4)]
    if any(POST_MOUNT_SPEC.thread_class in text for text in resolved):
        raise RuntimeError(
            f"v2 post-mount tapped holes: callout still prints its class: {resolved!r}"
        )


def _rewrite_hole_callout(
    display: Any,
    rewrite: Callable[[dict[int, str]], dict[int, str]],
    *,
    label: str,
) -> None:
    """Write ``rewrite(definitions)`` into a native hole callout; prove it.

    Only parts whose definition changes are written, each through its
    writable twin (definition 5..8 -> writable 1..4).  Multi-line text reads
    back with CR LF (draw_pd_support_bar), so both sides compare without CR.
    """
    native = _early_bound(display, "IDisplayDimension")

    def read(parts: tuple[int, ...]) -> dict[int, str]:
        return {
            part: str(native.GetText(part) or "").replace("\r", "") for part in parts
        }

    definitions = read((5, 6, 7, 8))
    updated = rewrite(definitions)
    for definition_part, writable_part in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition_part] != definitions[definition_part]:
            native.SetText(writable_part, updated[definition_part])
    persisted = read((5, 6, 7, 8))
    resolved = read((1, 2, 3, 4))
    if persisted != updated:
        raise RuntimeError(
            f"{label}: hole callout rows did not persist: "
            f"definitions={persisted!r}, expected={updated!r}, resolved={resolved!r}"
        )
    print(f"{label} callout: definitions={persisted!r} resolved={resolved!r}")


@_telemetry.traced("drawing.cone_swing_platform.pivot_size_places")
def _print_pivot_reamer_size(display: Any) -> None:
    """Print the pivot ream's size at the reamer's own places, natively.

    The bore carries no band (owner ruling 2026-11-24, fit audit question
    10: the .2510 reamer, the shoulder as the gauge), so the callout's
    ``<hw-diam>`` prints only the reamer's size, .251.  ``SetPrecision3``
    cannot set a hole callout's places; ``ICalloutLengthVariable`` can.

    This render-time precision write is the declared exception RV-01 in
    ``cad/config/parts/dt-cone-swing-platform.yaml`` (Owner ruling
    2026-11-08 (Pedro), #2144 item 1.2): a hole callout does not inherit the
    part's places.  With the Hole Wizard diameter's precision authored on
    the part (read back), the callout's ``<hw-diam>`` still reported -1, the
    document default (farm run 20261102T230110877Z).  The places come from
    the drawing spec's PIVOT_CALLOUT_PLACES, never a literal.
    """
    from win32com.client.dynamic import Dispatch as dynamic_dispatch  # noqa: PLC0415

    places = PIVOT_CALLOUT_PLACES
    for raw in display.GetHoleCalloutVariables() or ():
        if str(dynamic_dispatch(raw._oleobj_).VariableName) != "hw-diam":
            continue
        length = _early_bound(raw, "ICalloutLengthVariable")
        length.Precision = places
        if int(length.Precision) != places:
            raise RuntimeError("pivot reamed bore: places did not persist")
        return
    raise RuntimeError("pivot reamed bore: callout has no <hw-diam> variable")


# Hole Wizard callouts print three inch places (#290). Both maps are written
# at render time, the declared exception RV-03 in
# cad/config/parts/dt-cone-swing-platform.yaml (Owner ruling 2026-11-08 (Pedro), #2144 item 1.2): a part-authored precision does not reach the callout
# (run 20261102T230110877Z).
HOLDDOWN_CALLOUT_PRECISION = {"hw-thruholedia": 3, "hw-cbdia": 3, "hw-cbdepth": 3}
# The through taps' drill prints .201, not .20 (rule 3; machinist review of
# run 20261101T085308503Z).
POST_MOUNT_CALLOUT_PRECISION = {"hw-thrutapdrldia": 3}


def _add_holddown_callout(adapter: Any, section: Any) -> Any:
    """The hold-down's native Hole Wizard callout, on its counterbore wall.

    Section C-C cuts through the hole's axis, so the counterbore opening from
    the underside shows in solid lines; the callout's leader lands on the
    counterbore wall on the callout's (sheet-right, model +x) side.  The
    callout names the face the counterbore is cut from and the mate its
    +-0.1 stations in detail B locate.
    """
    walls = _section_hole_walls(
        section,
        HOLDDOWN_CBORE_DIA / 2.0,
        center_x_mm=HOLDDOWN_LOCAL_X,
        label="hold-down counterbore",
    )
    display = add_native_hole_callout(
        adapter,
        section,
        callout_xy=HOLDDOWN_CALLOUT_XY,
        label="tip-block hold-down counterbored hole",
        edge=walls[1],
    )
    _rewrite_hole_callout(
        display,
        holddown_callout_definitions,
        label="tip-block hold-down counterbored hole",
    )
    set_hole_callout_precision(
        display, HOLDDOWN_CALLOUT_PRECISION, label="tip-block hold-down counterbored hole"
    )
    rebuild_drawing(adapter, label="hold-down callout rows")
    return display


def section_point_xy(
    adapter: Any,
    section: Any,
    model_xs_mm: tuple[float, ...],
    model_y_mm: float,
    model_z_mm: float,
    *,
    pick: str,
    label: str,
) -> tuple[float, float]:
    """Sheet point of the candidate model point furthest right ("max") or
    left ("min") on the sheet.

    A section's sheet x runs along model x one way or the other with its
    viewing direction, so a point on a named piece (the right-hand piece of
    A-A, say) is chosen by where it projects, not by its model sign.
    """
    candidates = [
        model_point_in_view(
            adapter,
            section,
            (x / 1000.0, model_y_mm / 1000.0, model_z_mm / 1000.0),
            label=f"{label} x={x:+.2f}",
        )
        for x in model_xs_mm
    ]
    chooser = {"max": max, "min": min}[pick]
    tip = chooser(candidates, key=lambda point: point[0])
    print(f"{label}: candidates={candidates} tip={tip[:2]}")
    return (float(tip[0]), float(tip[1]))


def pivot_top_tip_xy(adapter: Any, section: Any) -> tuple[float, float]:
    """Sheet point on the plate's top face on A-A's left-hand piece,
    RELIEF_TIP_INSET_MM out from the pivot bore's wall: where note 1's
    conditional top relief would open, round the pivot.

    The section is cut on the pivot's axis (model z = 0), so the top face
    stands PLATE_THICKNESS over the underside either side of the bore.
    """
    x = PIVOT_HOLE_DIA / 2.0 + RELIEF_TIP_INSET_MM
    return section_point_xy(
        adapter,
        section,
        (-x, x),
        PLATE_THICKNESS,
        0.0,
        pick="min",
        label="pivot top tip",
    )


def _add_face_labels(adapter: Any, sections: dict[str, Any]) -> None:
    """TOP FACE and UNDERSIDE pointer notes on sections A-A and C-C."""
    model_z_mm = {"A-A": 0.0, "C-C": HOLDDOWN_LOCAL_Z}
    for key, text, xs, model_y, pick, offset in FACE_LABELS:
        label = f"{key} {text.lower()} label"
        tip = section_point_xy(
            adapter,
            sections[key],
            xs,
            model_y,
            model_z_mm[key],
            pick=pick,
            label=label,
        )
        add_leader_note(
            adapter,
            text,
            text_xy=(tip[0] + offset[0], tip[1] + offset[1]),
            attach_xy=tip,
            label=label,
            view=sections[key],
            height=0.0025,
        )


def _visible_plan_controls(adapter: Any, view: Any) -> tuple[Any, Any]:
    """Return the pivot rim and the EAST (sheet-left, model -x) post-mount
    rim from the plan view: the taps' callout stands up and left of the
    plan (POST_MOUNT_CALLOUT_XY), so its leader drops to the nearer tap.
    """
    expected_radius_m = PIVOT_HOLE_DIA / 2000.0
    expected_mount_radius_m = blind_cut_dia_mm(POST_MOUNT_SPEC) / 2000.0
    pivot_edges: list[Any] = []
    mount_edges: list[tuple[float, Any]] = []
    components = adapter._attempt(lambda: view.GetVisibleComponents(), default=()) or ()
    for component in components:
        edges = (
            adapter._attempt(
                lambda c=component: visible_component_entities(view, c, 1), default=()
            )
            or ()
        )
        for raw_edge in edges:
            edge = _early_bound(raw_edge, "IEdge")
            curve = _early_bound(edge.GetCurve(), "ICurve")
            if not curve.IsCircle():
                continue
            values = tuple(float(value) for value in curve.CircleParams)
            if abs(values[6] - expected_radius_m) <= 1e-6:
                pivot_edges.append(edge)
            if abs(values[6] - expected_mount_radius_m) <= 1e-6:
                mount_edges.append((values[0], edge))
    if not pivot_edges or len(mount_edges) < 2:
        raise RuntimeError("cone-platform plan view is missing pivot/mount controls")
    return pivot_edges[0], min(mount_edges, key=lambda item: item[0])[1]


# swSFSymType_e.swSFBasic: the any-process symbol (open vee, no bar).
SF_ANY_PROCESS = 0


def _set_any_process_finish(adapter: Any, symbol: Any, *, label: str) -> None:
    """Turn a broad-face finish into the any-process form.

    Both broad faces stay as the cold-finished stock supplies them (U41: the
    thickness is the stock's, "1/4 PLATE AS SUPPLIED"), so their roughness is
    met by any process.  The material-removal-required form asked the shop
    to cut faces whose thickness the same view keeps as supplied (machinist
    review of 8c9acd48, confirmed r2+r3 blocker).
    """
    native = _early_bound(symbol, "ISFSymbol")
    if not native.SetSymbol(SF_ANY_PROCESS, 0, False):
        raise RuntimeError(f"failed to set the any-process finish symbol ({label})")
    rebuild_drawing(adapter, label=f"{label} any-process symbol")
    if int(native.GetSymbol()) != SF_ANY_PROCESS:
        raise RuntimeError(f"any-process finish symbol did not persist ({label})")


def _horizontal_section_edge(
    view: Any, y_mm: float, *, label: str, prefer_right: bool = False
) -> Any:
    """Return a horizontal section edge on one broad-face station."""
    candidates: list[tuple[float, float, Any]] = []
    for raw_edge in visible_view_entities(view, 1, label=f"{label} section edges"):
        edge = _early_bound(raw_edge, "IEdge")
        start = edge.GetStartVertex()
        end = edge.GetEndVertex()
        if start is None or end is None:
            continue
        p0 = tuple(float(value) * 1000.0 for value in _early_bound(start, "IVertex").GetPoint())
        p1 = tuple(float(value) * 1000.0 for value in _early_bound(end, "IVertex").GetPoint())
        if abs(p0[1] - y_mm) <= 0.01 and abs(p1[1] - y_mm) <= 0.01:
            candidates.append((abs(p1[0] - p0[0]), 0.5 * (p0[0] + p1[0]), edge))
    if not candidates:
        raise RuntimeError(f"pivot section has no {label} edge at y={y_mm:.3f} mm")
    key_index = 1 if prefer_right else 0
    return max(candidates, key=lambda item: item[key_index])[2]


def _section_hole_walls(
    section: Any, radius_mm: float, *, center_x_mm: float, label: str
) -> dict[int, Any]:
    """Return the two vertical wall edges of a hole cut at its axis in a section.

    The section edges carry model coordinates; a hole whose axis stands at
    model x = center_x_mm shows its walls at center_x_mm -/+ radius, keyed
    -1 / +1.
    """
    walls: dict[int, Any] = {}
    for raw_edge in visible_view_entities(section, 1, label=f"{label} wall edges"):
        edge = _early_bound(raw_edge, "IEdge")
        start, end = edge.GetStartVertex(), edge.GetEndVertex()
        if start is None or end is None:
            continue
        p0 = tuple(float(v) * 1000.0 for v in _early_bound(start, "IVertex").GetPoint())
        p1 = tuple(float(v) * 1000.0 for v in _early_bound(end, "IVertex").GetPoint())
        if abs(p0[1] - p1[1]) < 1.0:
            continue
        for side in (-1, 1):
            if all(abs(p[0] - (center_x_mm + side * radius_mm)) <= 0.01 for p in (p0, p1)):
                walls[side] = edge
                print(f"{label} wall {side:+d}: {p0} -> {p1}")
    if set(walls) != {-1, 1}:
        raise RuntimeError(f"{label}: section shows {len(walls)} walls, expected 2")
    return walls


def _add_section_hole_axis(
    adapter: Any, section: Any, radius_mm: float, *, center_x_mm: float, label: str
) -> None:
    """Draw a hole's axis between the two cut slices of a cut-face-only section.

    The cut-face-only section shows the hole as a bare gap; without its axis a
    reader takes one slice for an unrelated fragment.
    """
    walls = _section_hole_walls(section, radius_mm, center_x_mm=center_x_mm, label=label)
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    if not ddoc.ActivateView(view_name(adapter, section)):
        raise RuntimeError(f"failed to activate the section for the {label} axis")
    draw.ClearSelection2(True)
    selection_manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    for index, side in enumerate((-1, 1)):
        data = selection_manager.CreateSelectData()
        data.View = section
        if not _early_bound(walls[side], "IEntity").Select4(index > 0, data):
            raise RuntimeError(f"failed to select {label} wall {side:+d}")
    if int(selection_manager.GetSelectedObjectCount2(-1)) != 2:
        raise RuntimeError(f"{label} axis needs exactly the two wall edges selected")
    before = len(tuple(_read_member(section, "GetCenterLines") or ()))
    centerline = ddoc.InsertCenterLine2()
    draw.ClearSelection2(True)
    if centerline is None:
        raise RuntimeError(f"failed to insert the {label} axis")
    rebuild_drawing(adapter, label=f"{label} axis")
    lines = tuple(_read_member(section, "GetCenterLines") or ())
    if len(lines) != before + 1:
        raise RuntimeError(f"{label} axis did not persist ({before} -> {len(lines)})")
    print(f"{label} centerlines: {len(lines)}")


def _section_edge_midpoint(
    adapter: Any, view: Any, edge: Any, *, label: str
) -> tuple[float, float]:
    """Return the sheet point at the middle of one broad-face section edge."""
    points = [
        tuple(float(value) for value in _early_bound(vertex, "IVertex").GetPoint())
        for vertex in (edge.GetStartVertex(), edge.GetEndVertex())
    ]
    middle = tuple(0.5 * (points[0][i] + points[1][i]) for i in range(3))
    if abs(middle[0]) * 1000.0 <= PIVOT_HOLE_DIA / 2.0 + 0.5:
        raise RuntimeError(f"{label} edge midpoint falls in the pivot hole: {middle}")
    sheet = model_point_in_view(adapter, view, middle, label=f"{label} edge midpoint")
    print(
        f"{label} finish attach: edge_model_m={points} middle_model_m={middle} "
        f"sheet_m=({sheet[0]:.5f},{sheet[1]:.5f})"
    )
    return (sheet[0], sheet[1])


def check_corner_arc_plan(
    name: str, plan: list[tuple[float, float, float]], expected: int
) -> None:
    """Exactly the expected owned arcs, all on one plan circle (x, z, radius)."""
    if len(plan) != expected:
        raise RuntimeError(
            f"expected {expected} owned visible {name} arc(s) at corner station, "
            f"found {len(plan)}"
        )
    if any(math.dist(item, plan[0]) > 1e-8 for item in plan[1:]):
        raise RuntimeError(f"{name} owned arcs do not share one plan circle: {plan!r}")


def _assert_corner_radius_attachment(
    adapter: Any, view: Any, annotations: list[Any], *,
    name: str, feature_name: str, radius_m: float,
) -> None:
    """Prove a native radius dimension's arrow lies on its owned visible arc."""
    matches = [item for item in annotations if dimension_name(adapter, item) == name]
    if len(matches) != 1:
        raise RuntimeError(f"expected one native {name} radius annotation")
    annotation = _early_bound(matches[0], "IAnnotation")
    # Imported fillet dimensions can return unsupported/null annotation entities.
    # Record that API honestly; model-dimension ownership below is authoritative.
    entities = annotation.GetAttachedEntities3()
    entity_types = annotation.GetAttachedEntityTypes()
    print(
        f"{name} annotation entities_none={entities is None} "
        f"entity_nulls={tuple(item is None for item in (entities or ()))} types={entity_types!r}"
    )
    dangling = annotation.IsDangling()
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    owner = _early_bound(dimension.GetFeatureOwner(), "IFeature")
    print(f"{name} native model dimension owner={owner.Name!r} dangling={dangling!r}")
    if dangling is not False or str(owner.Name) != feature_name:
        raise RuntimeError(f"{name} is dangling or is not owned by native {feature_name}")
    data = _early_bound(annotation.GetDisplayData(), "IDisplayData")
    arrows = [
        tuple(float(value) for value in data.GetArrowHeadAtIndex2(index))
        for index in range(int(data.GetArrowHeadCount()))
    ]
    if len(arrows) != 1 or len(arrows[0]) < 3:
        raise RuntimeError(f"expected one {name} arrow tip, found {arrows}")
    arrow = arrows[0]
    visible = visible_view_entities(view, 1, label=f"{name} visible corner edges")
    centre_mm = corner_fillet_centre_mm(feature_name.removeprefix("Corner"))
    candidates = []
    for raw_face in owner.GetFaces() or ():
        face = _early_bound(raw_face, "IFace2")
        if str(_early_bound(face.GetFeature(), "IFeature").Name) != feature_name:
            continue
        for raw_edge in face.GetEdges() or ():
            edge = _early_bound(raw_edge, "IEdge")
            if not any(int(adapter.swApp.IsSame(edge, item)) == 1 for item in visible):
                continue
            if any(int(adapter.swApp.IsSame(edge, item[0])) == 1 for item in candidates):
                continue
            curve = _early_bound(edge.GetCurve(), "ICurve")
            if not curve.IsCircle():
                continue
            circle = tuple(float(value) for value in curve.CircleParams)
            if abs(circle[6] - radius_m) > 1e-8:
                continue
            # The owned arc's centre must be this corner's, in model space;
            # sheet stations went stale whenever the plate moved on the sheet.
            if math.dist((circle[0] * 1000.0, circle[2] * 1000.0), centre_mm) > 0.01:
                continue
            center = model_point_in_view(adapter, view, circle[:3], label=f"{name} owned circle")
            candidates.append((edge, circle, center))
    # Every owned visible arc must share the plan centre and radius; with no
    # top relief in the model (owner ruling 2026-12-08, "(c) relief only when
    # needed") each fillet leaves one, on the plate's top.
    plan = [(circle[0], circle[2], circle[6]) for _edge, circle, _center in candidates]
    check_corner_arc_plan(name, plan, 1)
    distances = []
    for edge, circle, center in candidates:
        # Invert the measured plan-view X/Z basis at this owned edge's model Y.
        px = model_point_in_view(adapter, view, (circle[0] + 0.001, circle[1], circle[2]), label=f"{name} X basis")
        pz = model_point_in_view(adapter, view, (circle[0], circle[1], circle[2] + 0.001), label=f"{name} Z basis")
        xx, xy = px[0] - center[0], px[1] - center[1]
        zx, zy = pz[0] - center[0], pz[1] - center[1]
        det = xx * zy - zx * xy
        if abs(det) < 1e-12:
            raise RuntimeError(f"{name} plan projection is singular")
        dx, dy = arrow[0] - center[0], arrow[1] - center[1]
        model_tip = (
            circle[0] + 0.001 * (dx * zy - zx * dy) / det,
            circle[1],
            circle[2] + 0.001 * (xx * dy - dx * xy) / det,
        )
        # IEdge, not ICurve: the closest point is on the trimmed physical edge.
        closest = tuple(float(value) for value in edge.GetClosestPointOn(*model_tip))
        trim = _early_bound(edge.GetCurveParams3(), "ICurveParamData")
        distance = math.dist(model_tip, closest[:3])
        distances.append(distance)
        print(
            f"{name} owned visible trimmed edge: arrow_sheet_m={arrow[:3]} radius_m={circle[6]} "
            f"center_model_m={circle[:3]} trim_u=({trim.UMinValue},{trim.UMaxValue}) "
            f"closest_u={closest[3]} arrow_model_m={model_tip} "
            f"closest_model_m={closest[:3]} distance_m={distance}"
        )
    if not min(distances) <= 0.00002:  # 0.01 mm on this 1:2 sheet; unchanged physical-edge bound.
        raise RuntimeError(f"{name} arrow does not land on its owned physical corner arc")
    # Which face's arc the arrow names.
    hit = candidates[distances.index(min(distances))][1]
    _telemetry.info(
        f"{name} arrow lands on the arc at model y={hit[1] * 1000.0:.3f} mm "
        f"({len(candidates)} owned arc(s); plate top {PLATE_THICKNESS:.2f})"
    )


def _profile_corner_edges(adapter: Any, view: Any, index: int) -> tuple[Any, Any]:
    """Actual straight top-face supports; nearest segment if a notch splits one."""
    corners = _part.PLATE_CORNERS
    label, x, z, _radius = corners[index]
    result = []
    visible = visible_view_entities(view, 1, label=f"{label} virtual sharp supports")
    for neighbour in (corners[index - 1], corners[(index + 1) % len(corners)]):
        direction = (neighbour[1] - x, neighbour[2] - z)
        length = math.hypot(*direction)
        direction = (direction[0] / length, direction[1] / length)
        candidates = []
        for raw in visible:
            edge = _early_bound(raw, "IEdge")
            if not _early_bound(edge.GetCurve(), "ICurve").IsLine():
                continue
            vertices = (edge.GetStartVertex(), edge.GetEndVertex())
            if any(item is None for item in vertices):
                continue
            xyz = [
                tuple(
                    float(v) * 1000.0 for v in _early_bound(item, "IVertex").GetPoint()
                )
                for item in vertices
            ]
            if any(abs(point[1] - PLATE_THICKNESS) > 0.001 for point in xyz):
                continue
            plan = [(point[0], point[2]) for point in xyz]
            if math.dist(*plan) < 0.001:
                continue
            if any(
                abs((p[0] - x) * direction[1] - (p[1] - z) * direction[0]) > 0.001
                for p in plan
            ):
                continue
            candidates.append((min(math.dist(p, (x, z)) for p in plan), edge))
        if not candidates:
            raise RuntimeError(f"{label}: missing actual straight top-face support")
        result.append(min(candidates, key=lambda item: item[0])[1])
    if int(adapter.swApp.IsSame(*result)) != 0:
        raise RuntimeError(f"{label}: virtual sharp requires two different supports")
    return result[0], result[1]


def _virtual_sharp_witness_groups(view: Any) -> list[list[tuple[float, ...]]]:
    """Parse style3 straight-line groups observed in r23, without assuming a frame.

    Each group is five attributes, tag0, line count and six values per line.
    An empty arc trailer was absent in r23's single observed style3 group.
    Source placement is proved separately by the native Type4 point.
    """
    count, size = view.GetWitnessEntitiesCount()
    raw = tuple(float(v) for v in (view.GetWitnessGeomInfo() or ()))
    if not all(
        math.isfinite(value) and value >= 0 and int(value) == value
        for value in (count, size)
    ):
        raise RuntimeError("profile virtual sharp witness counts are invalid")
    if int(size) != len(raw) or not all(math.isfinite(v) for v in raw):
        raise RuntimeError("profile virtual sharp witness data has invalid size/values")
    if bool(count) != bool(raw):
        raise RuntimeError(
            "profile virtual sharp witness count disagrees with geometry"
        )
    groups = []
    offset = 0
    while offset < len(raw):
        if offset + 7 > len(raw):
            raise RuntimeError("profile virtual sharp witness line header is truncated")
        offset += 5  # colour, line style/weight, layer, override
        if raw[offset] != 0:
            raise RuntimeError(
                "profile virtual sharp witness geometry is not straight lines"
            )
        lines = int(raw[offset + 1])
        if lines < 0 or raw[offset + 1] != lines:
            raise RuntimeError("profile virtual sharp witness line count is invalid")
        offset += 2
        end = offset + lines * 6
        if end > len(raw):
            raise RuntimeError("profile virtual sharp witness lines are truncated")
        segments = [raw[i : i + 6] for i in range(offset, end, 6)]
        offset = end
        groups.append(segments)
    if sum(len(group) for group in groups) != int(count):
        raise RuntimeError(
            "profile virtual sharp witness entity count disagrees with lines"
        )
    return groups


def _insert_profile_virtual_sharp(adapter: Any, view: Any, index: int) -> None:
    """Require native Type4, profile ownership, source position and witness lines."""
    draw = _early_bound(adapter.currentModel, "IModelDoc2")
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    label, x, z, _radius = _part.PLATE_CORNERS[index]
    if not ddoc.ActivateView(view_name(adapter, view)):
        raise RuntimeError(f"{label}: cannot activate profile for virtual sharp")
    native = _early_bound(view, "IView")
    sketch = _early_bound(native.GetSketch(), "ISketch")
    creation_preference = _sw_type_info.constant("swDisplayVirtualSharps")
    application = _early_bound(adapter.swApp, "ISldWorks")
    factory = _early_bound(draw.SketchManager, "ISketchManager")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    expected = model_point_in_view(
        adapter,
        native,
        (x / 1000.0, PLATE_THICKNESS / 1000.0, z / 1000.0),
        label=f"{label} original PlateProfile sharp",
    )
    factory_coordinates = _transform_point(
        utility,
        (expected[0], expected[1], 0.0),
        transform,
        label=f"{label} source corner sheet to sketch",
    )

    def points():
        result = {}
        for raw in sketch.GetSketchPoints2() or ():
            point = _early_bound(raw, "ISketchPoint")
            key = tuple(int(v) for v in point.GetID())
            if key in result:
                raise RuntimeError(f"{label}: duplicate native sketch point ID")
            result[key] = point
        return result

    def snapshot(native_points):
        count, size = native.GetWitnessEntitiesCount()
        return {
            "point_count": len(native_points),
            "point_ids_types": [
                (key, int(point.Type)) for key, point in sorted(native_points.items())
            ],
            "witness_count": int(count),
            "witness_size": int(size),
            "raw_witness": tuple(float(v) for v in (native.GetWitnessGeomInfo() or ())),
            "virtual_sharp_xyz": [
                (key, (float(point.X), float(point.Y), float(point.Z)))
                for key, point in sorted(native_points.items())
                if int(point.Type) == 4
            ],
            # SDK SO_Miscellaneous describes creation at virtual intersections.
            # Observe only: this recipe must not establish a global seat baseline.
            "display_virtual_sharps_sdk_id": creation_preference,
            "display_virtual_sharps": bool(
                application.GetUserPreferenceToggle(creation_preference)
            ),
        }

    before = points()
    before_snapshot = snapshot(before)
    groups_before = _virtual_sharp_witness_groups(native)
    edges = _profile_corner_edges(adapter, native, index)
    manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    draw.ClearSelection2(True)
    try:
        for i, edge in enumerate(edges):
            data = manager.CreateSelectData()
            data.View = native
            if not _early_bound(edge, "IEntity").Select4(i > 0, data):
                raise RuntimeError(
                    f"{label}: cannot select native virtual sharp support {i}"
                )
        if int(manager.GetSelectedObjectCount2(-1)) != 2:
            raise RuntimeError(
                f"{label}: virtual sharp requires exactly two selected edges"
            )
        for i, edge in enumerate(edges):
            selected = manager.GetSelectedObject6(i + 1, -1)
            if selected is None or int(adapter.swApp.IsSame(selected, edge)) != 1:
                raise RuntimeError(
                    f"{label}: selected support {i} failed native identity readback"
                )
        # SDK CreatePoint returns a nullable sketch point. Selected-edge Type4
        # creation is unproved: only the native readbacks below can accept it.
        raw_point = factory.CreatePoint(*factory_coordinates)
        returned = (
            None if raw_point is None else _early_bound(raw_point, "ISketchPoint")
        )
        returned_snapshot = (
            None
            if returned is None
            else {
                "id": tuple(int(value) for value in returned.GetID()),
                "type": int(returned.Type),
            }
        )
        immediate_snapshot = snapshot(points())  # Before clearing the two supports.
    finally:
        draw.ClearSelection2(True)
    rebuild_drawing(adapter, label=f"{label} native virtual sharp")
    native.UpdateViewDisplayGeometry()
    after = points()
    rebuilt_snapshot = snapshot(after)
    evidence = (
        f"CreatePoint_sketch_coordinates={factory_coordinates} returned={returned_snapshot} "
        f"before={before_snapshot} immediately_after_CreatePoint={immediate_snapshot} "
        f"after_rebuild={rebuilt_snapshot}"
    )
    if returned is None:
        raise RuntimeError(f"{label}: CreatePoint returned null; {evidence}")
    new = set(after) - set(before)
    sharp_ids = [key for key in new if int(after[key].Type) == 4]
    if len(new) != 2 or len(sharp_ids) != 1 or not set(before) <= set(after):
        raise RuntimeError(
            f"{label}: expected exactly one new native virtual sharp point plus returned Type1 trigger; {evidence}"
        )
    keeper_id = sharp_ids[0]
    point = after[keeper_id]
    extra = new - {keeper_id}
    if returned_snapshot["type"] != 1 or tuple(returned_snapshot["id"]) not in extra:
        raise RuntimeError(
            f"{label}: CreatePoint return differs from the new Type1 trigger; {evidence}"
        )
    trigger_id = next(iter(extra))
    trigger = after[trigger_id]
    if int(trigger.Type) != 1 or int(adapter.swApp.IsSame(returned, trigger)) != 1:
        raise RuntimeError(
            f"{label}: extra point is not the native Type1 CreatePoint return; {evidence}"
        )
    # r23 observed a natural Type4 plus the returned ordinary trigger point.
    # Delete only that identity-proved return, never a type/coordinate match.
    draw.ClearSelection2(True)
    try:
        data = manager.CreateSelectData()
        data.View = native
        if not returned.Select4(False, data):
            raise RuntimeError(
                f"{label}: cannot select returned trigger point; {evidence}"
            )
        if (
            int(manager.GetSelectedObjectCount2(-1)) != 1
            or int(adapter.swApp.IsSame(manager.GetSelectedObject6(1, -1), returned))
            != 1
        ):
            raise RuntimeError(
                f"{label}: trigger selection identity/count failed; {evidence}"
            )
        extension = _early_bound(draw.Extension, "IModelDocExtension")
        if not extension.DeleteSelection2(0):  # No absorbed/child deletion flags.
            raise RuntimeError(
                f"{label}: cannot delete returned trigger point; {evidence}"
            )
    finally:
        draw.ClearSelection2(True)
    rebuild_drawing(adapter, label=f"{label} returned trigger cleanup")
    native.UpdateViewDisplayGeometry()
    cleaned = points()
    evidence += f" after_trigger_cleanup={snapshot(cleaned)}"
    if set(cleaned) != set(before) | {keeper_id}:
        raise RuntimeError(
            f"{label}: trigger cleanup changed unexpected profile point IDs; {evidence}"
        )
    if int(adapter.swApp.IsSame(cleaned[keeper_id], point)) != 1:
        raise RuntimeError(
            f"{label}: trigger cleanup replaced the native virtual sharp; {evidence}"
        )
    point = cleaned[keeper_id]
    if int(point.Type) != 4:  # Natural Type4 only; never assigned.
        raise RuntimeError(
            f"{label}: CreatePoint result is not naturally a native virtual sharp; {evidence}"
        )
    if int(adapter.swApp.IsSame(point.GetSketch(), sketch)) != 1:
        raise RuntimeError(
            f"{label}: native virtual sharp is not owned by the profile sketch; {evidence}"
        )
    inverse = transform.Inverse()
    sheet = _transform_point(
        utility,
        (float(point.X), float(point.Y), float(point.Z)),
        inverse,
        label=f"{label} virtual sharp sketch to sheet",
    )
    if math.dist(sheet[:2], expected[:2]) > 0.00002 or abs(sheet[2]) > 0.00002:
        raise RuntimeError(
            f"{label}: native virtual sharp {sheet} misses source corner {expected}; {evidence}"
        )
    try:
        groups = _virtual_sharp_witness_groups(native)
    except RuntimeError as exc:
        raise RuntimeError(f"{label}: {exc}; {evidence}") from exc
    if len(groups) != len(groups_before) + 1 or not all(
        sum(math.dist(segment[:3], segment[3:]) > 1e-8 for segment in group) >= 2
        for group in groups
    ):
        raise RuntimeError(
            f"{label}: native virtual sharp has no genuine witness lines; {evidence}"
        )
    print(
        f"{label} native virtual sharp: type=4 source_model_mm={(x, PLATE_THICKNESS, z)} "
        f"sheet_m={sheet} witness_groups={len(groups)}"
    )


def _add_profile_virtual_sharps(adapter: Any, view: Any) -> None:
    """Mark all four rounded-away 16/8/37/24 width endpoints, not just 37."""
    # r20: vendored sldworks.tlb wrappers do not populate win32com's swconst
    # globals, and adapter.constants is a small legacy map. Read the installed
    # swconst.tlb enum metadata through the established SDK resolver instead.
    preference = _sw_type_info.constant("swDetailingVirtualSharpStyle")
    extension = _early_bound(adapter.currentModel.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceInteger(preference, 0, 3):
        raise RuntimeError("cannot set document virtual sharp witness style")
    if int(extension.GetUserPreferenceInteger(preference, 0)) != 3:
        raise RuntimeError("document virtual sharp witness style did not persist")
    print(f"swDetailingVirtualSharpStyle SDK ordinal={preference}, witness style=3")
    for index in range(len(_part.PLATE_CORNERS)):
        _insert_profile_virtual_sharp(adapter, view, index)


def _add_sized_note(
    adapter: Any, text: str, x: float, y: float, *, char_height: float, label: str
) -> Any:
    """One free note, upper-left at (x, y), sized as add_property_linked_note
    sizes a linked note (its char_height recipe)."""
    note = add_note(adapter, text, x, y)
    if note is None:
        raise RuntimeError(f"failed to add the {label}")
    annotation = _early_bound(_early_bound(note, "INote").GetAnnotation(), "IAnnotation")
    text_format = annotation.GetTextFormat(0)
    if text_format is None:
        raise RuntimeError(f"the {label} has no text format")
    text_format.CharHeight = float(char_height)
    if annotation.SetTextFormat(0, False, text_format) is not True:
        raise RuntimeError(f"failed to set the {label}'s text height")
    return note


def _sketch_relief(adapter: Any, view: Any, *, label: str) -> tuple[Any, Any, Any]:
    """The conditional top relief in solid lines in ``view``'s sketch: its
    round end about the pivot axis (south of it) and its two sides (at -x,
    +x) north to the outline (RELIEF_SIDE_NORTH_MM), on the plate's top face.
    Returns (-x side, +x side, end arc) as ISketchSegments, placed and read
    back."""
    r = RELIEF_HALF_WIDTH_MM / 1000.0
    top = PLATE_THICKNESS / 1000.0
    north_a, north_b = (value / 1000.0 for value in RELIEF_SIDE_NORTH_MM)
    sheet = model_points_in_view(
        adapter,
        view,
        [(-r, top, 0.0), (r, top, 0.0), (0.0, top, -r), (-r, top, north_a), (r, top, north_b)],
        label=label,
        names=("end a", "end b", "end apex", "side a north", "side b north"),
    )
    sides = sketch_lines(
        adapter,
        view,
        {"a": (sheet[0], sheet[3]), "b": (sheet[1], sheet[4])},
        style=RELIEF_LINE_STYLE,
        width=RELIEF_LINE_WIDTH,
        label=label,
    )
    # sketch_lines left ``view`` active.
    ends = sheet_to_sketch(adapter, view, sheet[:3])
    model = adapter.currentModel
    manager = _early_bound(model.SketchManager, "ISketchManager")
    previous = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        arc = manager.Create3PointArc(*ends[0], *ends[1], *ends[2])
    finally:
        manager.AddToDB = previous
    if arc is None:
        raise RuntimeError(f"failed to sketch the {label} end arc")
    arc_segment = _early_bound(arc, "ISketchSegment")
    arc_segment.Color = 0
    arc_segment.Style = RELIEF_LINE_STYLE
    arc_segment.Width = RELIEF_LINE_WIDTH
    model.ClearSelection2(True)
    rebuild_drawing(adapter, label=label)
    require_placed(
        adapter,
        sides,
        style=RELIEF_LINE_STYLE,
        width=RELIEF_LINE_WIDTH,
        label=label,
        stage="after rebuild",
    )
    font = (int(arc_segment.Color), int(arc_segment.Style), int(arc_segment.Width))
    if font != (0, RELIEF_LINE_STYLE, RELIEF_LINE_WIDTH):
        raise RuntimeError(f"{label} end arc font reads {font!r}")
    return sides["a"].segment, sides["b"].segment, arc_segment


def _set_reference_places(display: Any, *, label: str) -> None:
    display.SetPrecision3(DRAWING_REFERENCE_PRECISION[label], -1, -1, -1)
    if int(display.GetPrimaryPrecision2()) != DRAWING_REFERENCE_PRECISION[label]:
        raise RuntimeError(f"{label}: its reference places did not persist")


def _draw_relief_detail(adapter: Any, detail: Any) -> None:
    """Note 1's conditional top relief, drawn in solid lines in DETAIL D
    with its .42 width and its R.21 end.  Each dimension is made on segments
    selected as objects, so it cannot pick a neighbour, and its value is
    read back."""
    model = adapter.currentModel
    side_a, side_b, end_arc = _sketch_relief(adapter, detail, label="detail D top relief")
    with dimension_input_suppressed(adapter):
        for segments, add, at, expected, label in (
            (
                (side_a, side_b),
                model.AddHorizontalDimension2,
                RELIEF_WIDTH_TEXT_XY,
                _sp.PIVOT_BEARING_RELIEF_DIAMETER,
                "top relief width",
            ),
            (
                (end_arc,),
                model.AddRadialDimension2,
                RELIEF_END_TEXT_XY,
                RELIEF_HALF_WIDTH_MM,
                "top relief end",
            ),
        ):
            if not _early_bound(model, "IDrawingDoc").ActivateView(view_name(adapter, detail)):
                raise RuntimeError(f"failed to activate detail D to dimension the {label}")
            model.ClearSelection2(True)
            selection = _early_bound(model.SelectionManager, "ISelectionMgr").CreateSelectData()
            selection.View = detail
            for index, segment in enumerate(segments):
                if not segment.Select4(index > 0, selection):
                    raise RuntimeError(f"failed to select the {label} line")
            display = add(at[0], at[1], 0.0)
            model.ClearSelection2(True)
            if display is None:
                raise RuntimeError(f"failed to dimension the {label}")
            display = _early_bound(display, "IDisplayDimension")
            # Value-only: the picks were the relief's own segments, selected
            # as objects, not by a coordinate hit-test.
            assert_dimension_measures(adapter, display, expected_mm=expected, label=label)
            _set_reference_places(display, label=label)
            if label == "top relief width":
                display.SetText(_DIMENSION_TEXT_CALLOUT_ABOVE, RELIEF_WIDTH_CALLOUT)


def _place_holes_sheet(adapter: Any) -> list[Any]:
    """Sheet 2 (active): the hole pattern and lock notch on one unlabelled
    principal plan, detail B cut from it, the plan's hole callouts and notes
    2 and 3.  Returns the plan's and detail's curated dimensions."""
    plan = place_view(adapter, str(SOURCE), "*Top", *FEATURE_CENTER, scale=(1, 2))
    set_hidden_lines_removed(adapter, plan)
    detail = _create_detail_view(
        adapter,
        plan,
        model_center_mm=(0.0, PLATE_THICKNESS, DETAIL_MODEL_Z),
        radius_mm=DETAIL_RADIUS_MM,
        view_xy=DETAIL_CENTER,
        detail_label="B",
        scale=DETAIL_SCALE,
        label="hold-down station detail",
    )
    _place_detail_parent_letter(adapter, plan, "B", DETAIL_PARENT_LETTER_XY)
    relief_detail = _create_detail_view(
        adapter,
        plan,
        model_center_mm=(0.0, PLATE_THICKNESS, 0.0),
        radius_mm=RELIEF_DETAIL_RADIUS_MM,
        view_xy=RELIEF_DETAIL_CENTER,
        detail_label=RELIEF_DETAIL_LETTER,
        scale=RELIEF_DETAIL_SCALE,
        label="top relief detail",
    )
    _place_detail_parent_letter(
        adapter, plan, RELIEF_DETAIL_LETTER, RELIEF_DETAIL_PARENT_LETTER_XY
    )
    set_hidden_lines_removed(adapter, relief_detail)
    # Hidden lines removed: HoldDownZ and HoldDownX run between the pivot bore
    # and the hold-down hole's visible top-face rims, never to the underside
    # counterbore.
    set_hidden_lines_removed(adapter, detail)
    plan_annotations = curate_view_dimensions(
        adapter,
        plan,
        keep={**FEATURE_KEEP, **NOTCH_KEEP},
        view_label="hole-pattern plan",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    _hide_cosmetic_threads(adapter, plan, label="hole-pattern plan")
    detail_annotations = curate_view_dimensions(
        adapter,
        detail,
        keep=DETAIL_KEEP,
        view_label="hold-down station detail",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # The locating dowel's slip ream: made at assembly, its process under its
    # banded size and the flag to note 3 (rule-23 retention, owner ruling
    # 2026-11-07 (MHA-DT-00 rubric sample, PR #2248); round 6, #7).
    set_dimension_callouts(adapter, detail_annotations, {"TipDowelDia": TIP_DOWEL_CALLOUT})
    # Its station from the pivot-bore axis is a reference (round 6, #6); the
    # chained TipDowelX controls (dt_cone_swing_platform_spec.
    # TIP_DOWEL_STATION_TOL_MM says why).
    tip_dowel_pivot = [
        item for item in detail_annotations
        if dimension_name(adapter, item) == "TipDowelPivotX"
    ]
    if len(tip_dowel_pivot) != 1:
        raise RuntimeError("expected one tip dowel pivot-axis station in detail B")
    set_reference_dimension(
        adapter, tip_dowel_pivot[0], label="tip dowel pivot-axis reference station"
    )
    _draw_relief_detail(adapter, relief_detail)
    _pivot_witnesses_as_centerlines(adapter, plan, plan_annotations, label="hole-pattern plan")
    north_edge = [a for a in plan_annotations if dimension_name(adapter, a) == "NorthEdgeZ"]
    if len(north_edge) != 1:
        raise RuntimeError("expected one NorthEdgeZ on the hole-pattern plan")
    plan_pivot = model_point_in_view(adapter, plan, (0.0, 0.0, 0.0), label="plan pivot")
    north_edge_point = model_point_in_view(
        adapter,
        plan,
        (0.0, PLATE_THICKNESS / 1000.0, _part.NORTH_OVERHANG / 1000.0),
        label="plan north edge",
    )
    _start_witness_past(
        adapter,
        north_edge[0],
        witness_y=north_edge_point[1],
        start_x=plan_pivot[0] + NORTH_EDGE_WITNESS_START_PAST_PIVOT,
        label="NorthEdgeZ north-edge witness",
    )
    # No explicit AutoInsertCenterMarks2: the template centre-marks every
    # hole as the plan is placed, and r1's explicit call printed each of the
    # four marks twice (layout audit duplicate-annotation; fleet issue #913).
    pivot_edge, mount_edge = _visible_plan_controls(adapter, plan)
    pivot_callout = add_native_hole_callout(
        adapter,
        plan,
        callout_xy=PIVOT_BORE_CALLOUT_XY,
        label="pivot reamed bore",
        edge=pivot_edge,
    )
    _rewrite_hole_callout(
        pivot_callout,
        pivot_callout_definitions,
        label="pivot reamed bore",
    )
    _print_pivot_reamer_size(pivot_callout)
    post_mount_callout = add_native_hole_callout(
        adapter,
        plan,
        callout_xy=POST_MOUNT_CALLOUT_XY,
        label="v2 post-mount tapped holes",
        edge=mount_edge,
    )
    _rewrite_hole_callout(
        post_mount_callout,
        lambda definitions: callout_below_definitions(
            definitions, POST_MOUNT_CALLOUT_BELOW
        ),
        label="v2 post-mount tapped holes",
    )
    _omit_post_mount_thread_class(post_mount_callout)
    set_hole_callout_precision(
        post_mount_callout, POST_MOUNT_CALLOUT_PRECISION, label="v2 post-mount tapped holes"
    )
    rebuild_drawing(adapter, label="plan hole callout rows")
    _add_sized_note(
        adapter, ENGAGEMENT_NOTE, *ENGAGEMENT_NOTE_XY,
        char_height=NOTE_CHAR_HEIGHT, label="post-mount engagement note",
    )
    # Note 3, which detail B's dowel ream flags, under note 2 on this sheet.
    _add_sized_note(
        adapter,
        TIP_DOWEL_NOTE,
        *TIP_DOWEL_NOTE_XY,
        char_height=TIP_DOWEL_NOTE_CHAR_HEIGHT,
        label="tip dowel hole note",
    )
    # Annotation insertion can invalidate the exported display geometry.
    for view in (plan, detail, relief_detail):
        set_hidden_lines_removed(adapter, view)
    # Last, after every annotation and display-mode regen could re-lay it.
    _position_view_label(
        adapter,
        detail,
        DETAIL_LABEL_LOWER_LEFT,
        label="detail B label",
    )
    _position_view_label(
        adapter,
        relief_detail,
        RELIEF_DETAIL_LABEL_LOWER_LEFT,
        label="detail D label",
    )
    _assert_one_post_tap_callout(plan, label="hole-pattern plan")
    return [*plan_annotations, *detail_annotations]


# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame (the
# build's layout: the pivot bore's axis on Y at the origin, the underside on
# Y0 and the top face at +Y, north +Z, the cone axis running south down -Z,
# west +X).  Every plan station is printed from the pivot bore (the scribed
# layout centre).  A band is the dimension's own native band, else the title
# block's row for its printed places.  The declarations print nothing.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_cone_swing_platform"
_GEO = "dt_cone_swing_platform_geometry"
_DSPEC = "dt_cone_swing_platform_drawing_spec"
_PIVOT = "dt_cone_swing_platform_pivot_spec"
_CHECKS = "dt_cone_swing_platform_checks"
_UNIT = "UNIT"
_FRAME = "__frame__"
_Y = (0.0, 1.0, 0.0)
_DOWN = (0.0, -1.0, 0.0)
_T = PLATE_THICKNESS
_SEAT_FINISH = surface_finish_by_key(SURFACE_FINISHES, "post_seat")
_SLIDE_FINISH = surface_finish_by_key(SURFACE_FINISHES, "base_slide")
# The sheet's numbered notes, one line each (export_features reads them as
# the part's manufacturing notes; the sheets print them as composed above).
DRAWING_NOTES = "\n".join(
    " ".join(note.split()) for note in (RELIEF_NOTE, ENGAGEMENT_NOTE, TIP_DOWEL_NOTE)
)


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


def _edge_face(
    start: tuple[float, float], end: tuple[float, float], outward: tuple[float, float]
) -> PlanarFace:
    """The plan edge from ``start`` to ``end`` ((x, z) mm), its normal toward ``outward``."""
    dx, dz = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dz)
    nx, nz = dz / length, -dx / length
    if nx * outward[0] + nz * outward[1] < 0.0:
        nx, nz = -nx, -nz
    return PlanarFace((nx, 0.0, nz), nx * start[0] + nz * start[1])


_NE = (-_geo.HALF_WIDTH_N, _geo.NORTH_OVERHANG)
_NW = (_geo.WEST_HALF_N, _geo.NORTH_OVERHANG)
_SW = (_geo.WEST_HALF_S, _geo.PLATE_SOUTH_Z)
_SE = (-_geo.EAST_HALF_S, _geo.PLATE_SOUTH_Z)
_CORNER_R = {label: radius for label, _x, _z, radius in _geo.PLATE_CORNERS}
_SE_START_X = _geo.SE_CHAMFER_RUN - _geo.EAST_HALF_S
# The lock notch's two walls, either side of its run through the seat centre.
_NOTCH_N = (_geo.SLOT_TZ, 0.0, -_geo.SLOT_TX)
_NOTCH_MID = _NOTCH_N[0] * _geo.SLOT_E_X + _NOTCH_N[2] * _geo.SLOT_E_Z
_RELIEF_WIDTH_PLACES = DRAWING_REFERENCE_PRECISION["top relief width"]
_DOWEL_BAND = (_sp.TIP_DOWEL_STATION_TOL_MM, -_sp.TIP_DOWEL_STATION_TOL_MM)
# The hold-down counterbore's wizard Ø and depth: three places, the .XX
# grade (rule 3; dt_cone_swing_platform_spec.HOLDDOWN_CBORE_BAND_MM).
_CBORE_BAND = (_sp.HOLDDOWN_CBORE_BAND_MM, -_sp.HOLDDOWN_CBORE_BAND_MM)

part_metadata(
    fields={"material.thickness": (_T, ("PLATE_THICKNESS", "PLATE_STOCK_CALLOUT"))},
    model_sources=(
        _FRAME,
        "PLATE_THICKNESS",
        (_GEO, "PLATE_CORNERS"),
        (_GEO, "PLATE_OUTLINE"),
    ),
    precision_sources=(
        (_DSPEC, "DRAWING_PRECISION"),
        (_DSPEC, "DRAWING_PRECISION_BY_NAME"),
        (_DSPEC, "DRAWING_REFERENCE_PRECISION"),
        (_SELF, "HOLDDOWN_CALLOUT_PRECISION"),
        (_SELF, "POST_MOUNT_CALLOUT_PRECISION"),
    ),
)
# The plate's two faces, 1/4 plate as supplied ((.25) reference, section
# A-A): the underside the sliding face on the base deck, Ra 63; the top,
# which seats the post and tip block, Ra 125 (SURFACE_FINISHES).
requirement(
    "underside",
    kind="face",
    faces=(_SLIDE_FINISH.face,),
    requirements=("plane", "finish_ra"),
    fields={
        "plane": (_plane("y", 0.0), (_FRAME,)),
        "finish_ra": (_SLIDE_FINISH.roughness_um, ("SURFACE_FINISHES",)),
        "finish_target": (_SLIDE_FINISH.production_method, ("BASE_SLIDE_FINISH_TARGET",)),
        "label": (UNDERSIDE_LABEL, ((_DSPEC, "UNDERSIDE_LABEL"),)),
    },
    precision={"finish_ra": 1},
)
requirement(
    "top_face",
    kind="face",
    faces=(_SEAT_FINISH.face,),
    requirements=("thickness_as_supplied", "finish_ra"),
    fields={
        "plane": (_plane("y", _T), (_FRAME, "PLATE_THICKNESS")),
        "thickness_as_supplied": (_T, ("PLATE_THICKNESS", "PLATE_STOCK_CALLOUT")),
        "thickness_band_mm": (
            [_T - _sp.PLATE_STOCK_BAND, _T + _sp.PLATE_STOCK_BAND],
            ("PLATE_STOCK_BAND",),
        ),
        "thickness_from": ("underside", ((_SELF, "SECTION_KEEP"),)),
        "callout": (" ".join(PLATE_STOCK_CALLOUT.split()), ("PLATE_STOCK_CALLOUT",)),
        "finish_ra": (_SEAT_FINISH.roughness_um, ("SURFACE_FINISHES",)),
        "label": (TOP_FACE_LABEL, ((_DSPEC, "TOP_FACE_LABEL"),)),
    },
    precision={"finish_ra": 1},
)
# The pivot bore, the layout origin: a native 1/4 Hole Wizard hole at the
# .2510 reamer's size, REAM THRU, no band; the MHA-DT-VN-52 shoulder is the
# gauge (owner ruling 2026-11-24, fit audit question 10).  ``dia`` is the
# spec's ANALYSIS band (what the reamer is modelled to cut), carried for the
# traveler's reamer check only; it is not a requirement.  The conditional
# top relief round it (note 1; owner ruling 2026-12-08, "(c) relief only
# when needed") has no face in the nominal model, so it rides here as
# ``top_relief_*``: drawn in phantom on sheet 2, .42 wide at the title
# block's .XX, R.21 on this bore's axis, open through the pivot (north) end;
# note 1 gives its floor, fitted to the shoulder on a bar thicker than it,
# and its floor corners R.015 MAX.
requirement(
    "pivot_bore",
    kind="hole",
    faces=(CylinderFace(PIVOT_HOLE_DIA),),
    requirements=("thru", "process", "mate", "top_relief_fit"),
    fields={
        "at": ([0.0, _T, 0.0], (_FRAME, "PLATE_THICKNESS")),
        "axis": (_DOWN, (_FRAME,)),
        "dia": (
            limits(PIVOT_HOLE_DIA, 4, _pv.PIVOT_HOLE_BAND),
            ((_PIVOT, "PIVOT_HOLE_DIA"), (_PIVOT, "PIVOT_HOLE_BAND")),
        ),
        "dia_nominal": (PIVOT_HOLE_DIA, ((_PIVOT, "PIVOT_HOLE_DIA"),)),
        "thru": (True, ((_PIVOT, "PIVOT_HOLE_SPEC"),)),
        "process": (PIVOT_PROCESS.lower(), ((_DSPEC, "PIVOT_PROCESS"),)),
        "mate": (PIVOT_SHOULDER_NUMBER, ((_DSPEC, "PIVOT_SHOULDER_NUMBER"),)),
        "acceptance": (
            " ".join(PIVOT_BORE_CALLOUT_BELOW),
            ((_DSPEC, "PIVOT_BORE_CALLOUT_BELOW"),),
        ),
        "top_relief_fit": (RELIEF_FIT_TEXT, ((_SELF, "RELIEF_NOTE"), "PIVOT_RELIEF_FIT_REQUIREMENT")),
        "top_relief_width": (
            limits(_sp.PIVOT_BEARING_RELIEF_DIAMETER, _RELIEF_WIDTH_PLACES, unit=UNIT),
            ("PIVOT_BEARING_RELIEF_DIAMETER", _UNIT, (_DSPEC, "DRAWING_REFERENCE_PRECISION"), (_SELF, "_draw_relief_detail")),
        ),
        "top_relief_width_nominal": (
            _sp.PIVOT_BEARING_RELIEF_DIAMETER,
            ("PIVOT_BEARING_RELIEF_DIAMETER", (_SELF, "_draw_relief_detail")),
        ),
        "top_relief_end_radius_nominal": (
            RELIEF_HALF_WIDTH_MM,
            ("PIVOT_BEARING_RELIEF_DIAMETER", (_SELF, "RELIEF_HALF_WIDTH_MM"), (_SELF, "_draw_relief_detail")),
        ),
        "top_relief_open_to": ("north_edge", ((_SELF, "_sketch_relief"),)),
        "top_relief_floor_corner_r_max": (
            _sp.PIVOT_RELIEF_FLOOR_CORNER_R_MAX,
            ("PIVOT_RELIEF_FLOOR_CORNER_R_MAX", (_DSPEC, "RELIEF_CORNER_TEXT"), (_SELF, "RELIEF_NOTE")),
        ),
        "top_relief_fit_depth_max": (
            _sp.PIVOT_RELIEF_FIT_DEPTH_MAX,
            ("PIVOT_RELIEF_FIT_DEPTH_MAX",),
        ),
    },
    precision={"dia": 4, "top_relief_width": _RELIEF_WIDTH_PLACES},
)
# The plan outline (sheet 1's profile plan, .XX): the north edge .28 from
# the pivot and the south edge 9.54 on from it; the east edge .63 at the
# north end and .94 at the south, the west edge .31 and 1.46, each from the
# pivot; the corner radii R.39 (NE), R.31 (NW), R.20 (SW).
requirement(
    "north_edge",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), _geo.NORTH_OVERHANG),),
    requirements=("station",),
    fields={
        "plane": (_plane("z", _geo.NORTH_OVERHANG), ((_GEO, "NORTH_OVERHANG"),)),
        "station": (
            limits(_geo.NORTH_OVERHANG, _P["NorthEdgeZ"], unit=UNIT),
            ((_GEO, "NORTH_OVERHANG"), _UNIT, (_SELF, "NOTCH_KEEP")),
        ),
        "station_nominal": (_geo.NORTH_OVERHANG, ((_GEO, "NORTH_OVERHANG"),)),
        "station_from": ("pivot_bore", ((_SELF, "NOTCH_KEEP"),)),
    },
    precision={"station": _P["NorthEdgeZ"]},
)
requirement(
    "south_edge",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -_geo.PLATE_SOUTH_Z),),
    requirements=("length",),
    fields={
        "plane": (_plane("z", _geo.PLATE_SOUTH_Z), ((_GEO, "PLATE_SOUTH_Z"),)),
        "length": (
            limits(_geo.PLATE_LEN, _P["PlateLenDim"], unit=UNIT),
            ((_GEO, "PLATE_LEN"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "length_nominal": (_geo.PLATE_LEN, ((_GEO, "PLATE_LEN"),)),
        "length_from": ("north_edge", ((_SELF, "PROFILE_KEEP"),)),
    },
    precision={"length": _P["PlateLenDim"]},
)
requirement(
    "outline",
    kind="profile",
    faces=(
        _edge_face(_NE, _SE, (-1.0, 0.0)),
        _edge_face(_NW, _SW, (1.0, 0.0)),
        CylinderFace(2.0 * _CORNER_R["NE"]),
        CylinderFace(2.0 * _CORNER_R["NW"]),
        CylinderFace(2.0 * _CORNER_R["SW"]),
    ),
    requirements=(
        "north_east_x",
        "north_west_x",
        "south_east_x",
        "south_west_x",
        "ne_radius",
        "nw_radius",
        "sw_radius",
    ),
    fields={
        "north_east_x": (
            limits(_geo.HALF_WIDTH_N, _P["NorthEastX"], unit=UNIT),
            ((_GEO, "HALF_WIDTH_N"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "north_east_x_nominal": (_geo.HALF_WIDTH_N, ((_GEO, "HALF_WIDTH_N"),)),
        "north_east_x_from": ("pivot_bore", ((_SELF, "PROFILE_KEEP"),)),
        "north_west_x": (
            limits(_geo.WEST_HALF_N, _P["NorthWestX"], unit=UNIT),
            ((_GEO, "WEST_HALF_N"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "north_west_x_nominal": (_geo.WEST_HALF_N, ((_GEO, "WEST_HALF_N"),)),
        "north_west_x_from": ("pivot_bore", ((_SELF, "PROFILE_KEEP"),)),
        "south_east_x": (
            limits(_geo.EAST_HALF_S, _P["SouthEastX"], unit=UNIT),
            ((_GEO, "EAST_HALF_S"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "south_east_x_nominal": (_geo.EAST_HALF_S, ((_GEO, "EAST_HALF_S"),)),
        "south_east_x_from": ("pivot_bore", ((_SELF, "PROFILE_KEEP"),)),
        "south_west_x": (
            limits(_geo.WEST_HALF_S, _P["SouthWestX"], unit=UNIT),
            ((_GEO, "WEST_HALF_S"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "south_west_x_nominal": (_geo.WEST_HALF_S, ((_GEO, "WEST_HALF_S"),)),
        "south_west_x_from": ("pivot_bore", ((_SELF, "PROFILE_KEEP"),)),
        "ne_radius": (
            limits(_CORNER_R["NE"], _P["CornerNER"], unit=UNIT),
            ((_GEO, "PLATE_CORNERS"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "ne_radius_nominal": (_CORNER_R["NE"], ((_GEO, "PLATE_CORNERS"),)),
        "nw_radius": (
            limits(_CORNER_R["NW"], _P["CornerNWR"], unit=UNIT),
            ((_GEO, "PLATE_CORNERS"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "nw_radius_nominal": (_CORNER_R["NW"], ((_GEO, "PLATE_CORNERS"),)),
        "sw_radius": (
            limits(_CORNER_R["SW"], _P["CornerSWR"], unit=UNIT),
            ((_GEO, "PLATE_CORNERS"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "sw_radius_nominal": (_CORNER_R["SW"], ((_GEO, "PLATE_CORNERS"),)),
        "extent_x": ([-_geo.EAST_HALF_S, _geo.WEST_HALF_S], ((_GEO, "PLATE_OUTLINE"),)),
        "extent_z": ([_geo.PLATE_SOUTH_Z, _geo.NORTH_OVERHANG], ((_GEO, "PLATE_OUTLINE"),)),
    },
    precision={
        "north_east_x": _P["NorthEastX"],
        "north_west_x": _P["NorthWestX"],
        "south_east_x": _P["SouthEastX"],
        "south_west_x": _P["SouthWestX"],
        "ne_radius": _P["CornerNER"],
        "nw_radius": _P["CornerNWR"],
        "sw_radius": _P["CornerSWR"],
    },
)
# The south-east chamfer: its start on the south edge .10 from the pivot
# (CornerSEStartX, not chained from the sharp corner: #2697) and its rise
# .34 up the east edge from the south edge; the run along the south edge
# from the sharp corner is the 1.04 leg the two printed stations imply.
requirement(
    "se_chamfer",
    kind="profile",
    faces=(_edge_face(_geo.SE_CHAMFER_SOUTH_XZ, _geo.SE_CHAMFER_EAST_XZ, (-1.0, -1.0)),),
    requirements=("start_x", "rise"),
    fields={
        "start_x": (
            limits(_SE_START_X, _P["CornerSEStartX"], unit=UNIT),
            ((_GEO, "SE_CHAMFER_RUN"), (_GEO, "EAST_HALF_S"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "start_x_nominal": (_SE_START_X, ((_GEO, "SE_CHAMFER_RUN"), (_GEO, "EAST_HALF_S"))),
        "start_x_from": ("pivot_bore", ((_SELF, "PROFILE_KEEP"),)),
        "rise": (
            limits(_geo.SE_CHAMFER_RISE, _P["CornerSERise"], unit=UNIT),
            ((_GEO, "SE_CHAMFER_RISE"), _UNIT, (_SELF, "PROFILE_KEEP")),
        ),
        "rise_nominal": (_geo.SE_CHAMFER_RISE, ((_GEO, "SE_CHAMFER_RISE"),)),
        "rise_from": ("south_edge", ((_SELF, "PROFILE_KEEP"),)),
        "run_ref": (_geo.SE_CHAMFER_RUN, ((_GEO, "SE_CHAMFER_RUN"),)),
    },
    precision={"start_x": _P["CornerSEStartX"], "rise": _P["CornerSERise"]},
)
# The two 1/4-20 UNC post-mount taps, Ø.201 drill THRU (three places,
# POST_MOUNT_CALLOUT_PRECISION, the drilled-hole row), each located .499
# across and 8.409/8.197 along from the pivot at .XXX (FEATURE_KEEP); their
# short engagement is note 2 (owner exception RV-01).
for _name, _xz, _x_dim, _z_dim, _xz_name in (
    ("post_mount_west", _chk.POST_MOUNT_WEST_XZ, "PostMountWestX", "PostMountWestZ", "POST_MOUNT_WEST_XZ"),
    ("post_mount_east", _chk.POST_MOUNT_EAST_XZ, "PostMountEastX", "PostMountEastZ", "POST_MOUNT_EAST_XZ"),
):
    requirement(
        _name,
        kind="threaded_hole",
        faces=(
            CylinderFace(_sp.POST_MOUNT_TAP_DIA, contains_x_mm=_xz[0], contains_z_mm=_xz[1]),
        ),
        requirements=("thread", "dia", "thru", "x_from_pivot", "z_from_pivot"),
        fields={
            "at": ([_xz[0], _T, _xz[1]], ((_CHECKS, _xz_name), "PLATE_THICKNESS")),
            "axis": (_DOWN, (_FRAME,)),
            "thread": (POST_MOUNT_SPEC.size, ("POST_MOUNT_SPEC",)),
            "dia": (
                drilled_limits(_sp.POST_MOUNT_TAP_DIA, 3, unit=UNIT),
                ("POST_MOUNT_TAP_DIA", _UNIT, (_SELF, "POST_MOUNT_CALLOUT_PRECISION")),
            ),
            "nominal_dia": (_sp.POST_MOUNT_TAP_DIA, ("POST_MOUNT_TAP_DIA",)),
            "thru": (True, ("POST_MOUNT_SPEC",)),
            "x_from_pivot": (
                limits(abs(_xz[0]), _P[_x_dim], unit=UNIT),
                ((_CHECKS, "POST_MOUNT_X"), _UNIT, (_SELF, "FEATURE_KEEP")),
            ),
            "x_from_pivot_nominal": (abs(_xz[0]), ((_CHECKS, "POST_MOUNT_X"),)),
            "x_from_pivot_from": ("pivot_bore", ((_SELF, "FEATURE_KEEP"),)),
            "z_from_pivot": (
                limits(-_xz[1], _P[_z_dim], unit=UNIT),
                ((_CHECKS, _xz_name), "POST_MOUNT_STATION_TOL_MM", _UNIT, (_SELF, "FEATURE_KEEP")),
            ),
            "z_from_pivot_nominal": (-_xz[1], ((_CHECKS, _xz_name),)),
            "z_from_pivot_from": ("pivot_bore", ((_SELF, "FEATURE_KEEP"),)),
            "mate": (POST_MOUNT_LOCATING_CALLOUT, ((_DSPEC, "POST_MOUNT_LOCATING_CALLOUT"),)),
            "engagement_note": (POST_MOUNT_ENGAGEMENT_NOTE, ("POST_MOUNT_ENGAGEMENT_NOTE",)),
            "engagement_min_d": (
                _sp.POST_MOUNT_ENGAGEMENT_PRINTED,
                ("POST_MOUNT_ENGAGEMENT_PRINTED",),
            ),
        },
        precision={"dia": 3, "x_from_pivot": _P[_x_dim], "z_from_pivot": _P[_z_dim]},
    )
# The tip-block hold-down: Ø.120 DRILL THRU, Ø.210 counterbore .138 deep
# from the underside section C-C names (HOLDDOWN_CALLOUT_PRECISION, three places), located from
# the pivot along (.XXX) and .04 across, both at the title block
# (HOLDDOWN_STATION_TOL_MM, HOLDDOWN_LATERAL_TOL_MM, detail B).
requirement(
    "holddown",
    kind="hole",
    faces=(
        CylinderFace(HOLDDOWN_CLEARANCE_DIA),
        CylinderFace(HOLDDOWN_CBORE_DIA),
        PlanarFace(_DOWN, -_sp.HOLDDOWN_CBORE_DEPTH),
    ),
    requirements=(
        "dia",
        "thru",
        "process",
        "cbore_dia",
        "cbore_depth",
        "x_from_pivot",
        "z_from_pivot",
        "cbore_corner_r_max",
    ),
    fields={
        "at": ([HOLDDOWN_LOCAL_X, 0.0, HOLDDOWN_LOCAL_Z], ("HOLDDOWN_LOCAL_X", "HOLDDOWN_LOCAL_Z")),
        "axis": (_Y, ((_DSPEC, "UNDERSIDE_LABEL"),)),
        "dia": (
            drilled_limits(HOLDDOWN_CLEARANCE_DIA, 3, unit=UNIT),
            ("HOLDDOWN_CLEARANCE_DIA", _UNIT, (_SELF, "HOLDDOWN_CALLOUT_PRECISION")),
        ),
        "nominal_dia": (HOLDDOWN_CLEARANCE_DIA, ("HOLDDOWN_CLEARANCE_DIA",)),
        "thru": (True, ("HOLDDOWN_HOLE_SPEC",)),
        "process": (HOLDDOWN_PROCESS.lower(), ((_DSPEC, "HOLDDOWN_PROCESS"),)),
        "cbore_dia": (
            limits(HOLDDOWN_CBORE_DIA, 3, _CBORE_BAND, unit=UNIT),
            (
                "HOLDDOWN_CBORE_DIA",
                "HOLDDOWN_CBORE_BAND_MM",
                _UNIT,
                (_SELF, "HOLDDOWN_CALLOUT_PRECISION"),
            ),
        ),
        "cbore_dia_nominal": (HOLDDOWN_CBORE_DIA, ("HOLDDOWN_CBORE_DIA",)),
        "cbore_depth": (
            limits(_sp.HOLDDOWN_CBORE_DEPTH, 3, _CBORE_BAND, unit=UNIT),
            (
                "HOLDDOWN_CBORE_DEPTH",
                "HOLDDOWN_CBORE_BAND_MM",
                _UNIT,
                (_SELF, "HOLDDOWN_CALLOUT_PRECISION"),
            ),
        ),
        "cbore_depth_nominal": (_sp.HOLDDOWN_CBORE_DEPTH, ("HOLDDOWN_CBORE_DEPTH",)),
        "cbore_depth_from": ("underside", ((_DSPEC, "UNDERSIDE_LABEL"),)),
        "x_from_pivot": (
            limits(-HOLDDOWN_LOCAL_X, _P["HoldDownX"], unit=UNIT),
            ("HOLDDOWN_LOCAL_X", "HOLDDOWN_LATERAL_TOL_MM", _UNIT, (_SELF, "DETAIL_KEEP")),
        ),
        "x_from_pivot_nominal": (-HOLDDOWN_LOCAL_X, ("HOLDDOWN_LOCAL_X",)),
        "x_from_pivot_from": ("pivot_bore", ((_SELF, "DETAIL_KEEP"),)),
        "z_from_pivot": (
            limits(-HOLDDOWN_LOCAL_Z, _P["HoldDownZ"], unit=UNIT),
            ("HOLDDOWN_LOCAL_Z", "HOLDDOWN_STATION_TOL_MM", _UNIT, (_SELF, "DETAIL_KEEP")),
        ),
        "z_from_pivot_nominal": (-HOLDDOWN_LOCAL_Z, ("HOLDDOWN_LOCAL_Z",)),
        "z_from_pivot_from": ("pivot_bore", ((_SELF, "DETAIL_KEEP"),)),
        "callout_below": (list(HOLDDOWN_CALLOUT_BELOW), ((_DSPEC, "HOLDDOWN_CALLOUT_BELOW"),)),
        "cbore_corner_r_max": (
            _sp.HOLDDOWN_CBORE_CORNER_R_MAX,
            ("HOLDDOWN_CBORE_CORNER_R_MAX", (_DSPEC, "HOLDDOWN_CALLOUT_BELOW")),
        ),
    },
    precision={
        "dia": 3,
        "cbore_dia": 3,
        "cbore_depth": 3,
        "x_from_pivot": _P["HoldDownX"],
        "z_from_pivot": _P["HoldDownZ"],
    },
)
# The tip-block dowel's slip hole, Ø.0635 #52 DRILL THRU at assembly (note
# 3; owner ruling 2026-11-24, fit audit question 11), so this part's
# traveler does not make it: .228 ±.004 from the hold-down hole on its line
# (TIP_DOWEL_STATION_TOL_MM), (.188) from the pivot a reference (detail B).
requirement(
    "tip_dowel",
    kind="hole",
    faces=(CylinderFace(_sp.TIP_DOWEL_HOLE_DIA),),
    requirements=("dia", "thru", "process", "x_from_holddown"),
    fields={
        "at": (
            [TIP_DOWEL_LOCAL_X, 0.0, _sp.TIP_DOWEL_LOCAL_Z],
            ("TIP_DOWEL_LOCAL_X", "TIP_DOWEL_LOCAL_Z"),
        ),
        "axis": (_Y, (_FRAME,)),
        "dia": (
            drilled_limits(_sp.TIP_DOWEL_HOLE_DIA, _P["TipDowelDia"], unit=UNIT),
            ("TIP_DOWEL_HOLE_DIA", "TIP_DOWEL_HOLE_BAND", (_SELF, "DETAIL_KEEP")),
        ),
        "dia_nominal": (_sp.TIP_DOWEL_HOLE_DIA, ("TIP_DOWEL_HOLE_DIA",)),
        "thru": (True, ((_SELF, "TIP_DOWEL_CALLOUT"),)),
        "process": ("drill", ((_SELF, "TIP_DOWEL_CALLOUT"),)),
        "drill": (_sp.TIP_DOWEL_HOLE_DRILL, ((_SELF, "TIP_DOWEL_CALLOUT"),)),
        "mate": (TIP_DOWEL_PIN_NUMBER, ((_SELF, "TIP_DOWEL_NOTE"),)),
        "x_from_holddown": (
            limits(_sp.TIP_DOWEL_FROM_HOLDDOWN, _P["TipDowelX"], _DOWEL_BAND),
            ("TIP_DOWEL_FROM_HOLDDOWN", "TIP_DOWEL_STATION_TOL_MM", (_SELF, "DETAIL_KEEP")),
        ),
        "x_from_holddown_nominal": (_sp.TIP_DOWEL_FROM_HOLDDOWN, ("TIP_DOWEL_FROM_HOLDDOWN",)),
        "x_from_holddown_from": ("holddown", ((_SELF, "DETAIL_KEEP"),)),
        "x_from_pivot_ref": (TIP_DOWEL_LOCAL_X, ("TIP_DOWEL_LOCAL_X", (_SELF, "DETAIL_KEEP"))),
        "made_at": ("assembly", ((_SELF, "TIP_DOWEL_NOTE"),)),
        "callout": (" ".join(TIP_DOWEL_CALLOUT.split()), ((_SELF, "TIP_DOWEL_CALLOUT"),)),
        "note": (" ".join(TIP_DOWEL_NOTE.split()[1:]), ((_SELF, "TIP_DOWEL_NOTE"),)),
    },
    precision={"dia": _P["TipDowelDia"], "x_from_holddown": _P["TipDowelX"]},
)
# The lock notch, open through the west edge along its run: .31 wide
# (Ø.31 seat end, CapEDia), its seat centre 1.30 across and 8.84 along from
# the pivot (NOTCH_KEEP); the run's direction is the model's chord
# (NOTCH_RUN_DEG), not a printed dimension.
requirement(
    "lock_notch",
    kind="slot",
    faces=(
        CylinderFace(_geo.SLOT_W),
        PlanarFace(_NOTCH_N, _NOTCH_MID - _geo.SLOT_W / 2.0),
        PlanarFace(tuple(-v for v in _NOTCH_N), -_NOTCH_MID - _geo.SLOT_W / 2.0),
    ),
    requirements=("width", "seat_x", "seat_z"),
    fields={
        "width": (
            limits(_geo.SLOT_W, _P["CapEDia"], unit=UNIT),
            ((_GEO, "SLOT_W"), _UNIT, (_SELF, "NOTCH_KEEP")),
        ),
        "width_nominal": (_geo.SLOT_W, ((_GEO, "SLOT_W"),)),
        "seat_at": (
            [_geo.SLOT_E_X, 0.0, _geo.SLOT_E_Z],
            ((_GEO, "SLOT_E_X"), (_GEO, "SLOT_E_Z")),
        ),
        "seat_x": (
            limits(_geo.SLOT_E_X, _P["CapECx"], unit=UNIT),
            ((_GEO, "SLOT_E_X"), _UNIT, (_SELF, "NOTCH_KEEP")),
        ),
        "seat_x_nominal": (_geo.SLOT_E_X, ((_GEO, "SLOT_E_X"),)),
        "seat_x_from": ("pivot_bore", ((_SELF, "NOTCH_KEEP"),)),
        "seat_z": (
            limits(-_geo.SLOT_E_Z, _P["CapECz"], unit=UNIT),
            ((_GEO, "SLOT_E_Z"), _UNIT, (_SELF, "NOTCH_KEEP")),
        ),
        "seat_z_nominal": (-_geo.SLOT_E_Z, ((_GEO, "SLOT_E_Z"),)),
        "seat_z_from": ("pivot_bore", ((_SELF, "NOTCH_KEEP"),)),
        "run_dir": (
            [_geo.SLOT_TX, 0.0, _geo.SLOT_TZ],
            ((_GEO, "SLOT_TX"), (_GEO, "SLOT_TZ")),
        ),
        "run_deg_ref": (_geo.NOTCH_RUN_DEG, ((_GEO, "NOTCH_RUN_DEG"),)),
        "open_to": ("outline", ((_GEO, "SLOT_OUT_X"),)),
    },
    precision={"width": _P["CapEDia"], "seat_x": _P["CapECx"], "seat_z": _P["CapECz"]},
)


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open cone-swing-platform source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Isometric View Note",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Isometric View Note",
        ),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("dt-cone-swing-platform"),
    )
    create_blank_drawing_sheets(
        adapter, SHEET_NAMES, label="cone swing platform package"
    )
    _set_connected_section_lines(drawing_model)
    ddoc = _early_bound(drawing_model, "IDrawingDoc")
    if not ddoc.ActivateSheet(SHEET_NAMES[0]):
        raise RuntimeError("failed to activate the platform sheet")
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Cone Swing Platform Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "cone swing platform; wedge plate; pivot; lock notch",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    profile = place_view(
        adapter, str(SOURCE), "*Top", *PROFILE_CENTER, scale=(1, 2)
    )
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 3))
    for view in (profile, iso):
        set_hidden_lines_removed(adapter, view)

    # The transverse pivot plane lives on the profile plan, which carries no
    # pivot-station witnesses for the whole cutting-plane line to lie on.
    profile_section_pivot = model_point_in_view(
        adapter, profile, (0.0, 0.0, 0.0), label="pivot section station"
    )
    section = create_section_view(
        adapter,
        profile,
        # One whole cutting-plane line across the pivot end only (rule 9):
        # each end just clears C-C's arrows at the hold-down station (model
        # x -26/+24) so the A and C letters stand apart.
        line_start=(PROFILE_PIVOT_XY[0] - PIVOT_SECTION_HALF_SPANS[0], profile_section_pivot[1]),
        line_end=(PROFILE_PIVOT_XY[0] + PIVOT_SECTION_HALF_SPANS[1], profile_section_pivot[1]),
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=(2, 1),
        label="pivot bearing section",
    )
    cut = _early_bound(section.GetSection(), "IDrSection")
    cut.SetDisplayOnlySurfaceCut(True)
    rebuild_drawing(adapter, label="pivot section cut faces only")
    if cut.GetDisplayOnlySurfaceCut() is not True:
        raise RuntimeError("pivot section retained geometry beyond the cutting plane")
    _look_section_south(adapter, profile, section, cut, z_mm=0.0, label="A-A")
    _place_pivot_section(adapter, section)
    _position_section_label(adapter, section)
    set_hidden_lines_removed(adapter, section)
    _add_section_hole_axis(
        adapter,
        section,
        PIVOT_HOLE_DIA / 2.0,
        center_x_mm=0.0,
        label="section A-A pivot hole",
    )

    profile_pivot = model_point_in_view(
        adapter, profile, (0.0, PLATE_THICKNESS / 1000.0, 0.0), label="profile pivot"
    )
    print(f"profile pivot: sheet_xy={profile_pivot[:2]} expected={PROFILE_PIVOT_XY}")
    if math.dist(profile_pivot[:2], PROFILE_PIVOT_XY) > 0.0005:
        # The C-C arrow clearances in the tests are laid out from it.
        _telemetry.warn(
            f"profile pivot landed at {profile_pivot[:2]}, layout assumes {PROFILE_PIVOT_XY}"
        )
    holddown_ends = [
        model_point_in_view(adapter, profile, point, label=f"hold-down section end {index}")
        for index, point in enumerate(holddown_section_line_model_points())
    ]
    holddown_section = create_section_view(
        adapter,
        profile,
        line_start=holddown_ends[0],
        line_end=holddown_ends[1],
        view_xy=(
            (holddown_strip_box()[0] + holddown_strip_box()[2]) / 2.0,
            (holddown_strip_box()[1] + holddown_strip_box()[3]) / 2.0,
        ),
        section_label="C",
        scale=HOLDDOWN_SECTION_SCALE,
        partial=False,
        label="hold-down hole section",
    )
    holddown_cut = _early_bound(holddown_section.GetSection(), "IDrSection")
    holddown_cut.SetDisplayOnlySurfaceCut(True)
    rebuild_drawing(adapter, label="hold-down section cut faces only")
    _look_holddown_section_south(adapter, profile, holddown_section, holddown_cut)
    _crop_and_place_holddown_section(adapter, holddown_section)
    set_hidden_lines_removed(adapter, holddown_section)
    _add_section_hole_axis(
        adapter,
        holddown_section,
        HOLDDOWN_CLEARANCE_DIA / 2.0,
        center_x_mm=HOLDDOWN_LOCAL_X,
        label="section C-C hold-down hole",
    )

    profile_annotations = curate_view_dimensions(
        adapter,
        profile,
        keep=PROFILE_KEEP,
        view_label="profile plan",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    _add_profile_virtual_sharps(adapter, profile)
    _hide_cosmetic_threads(adapter, profile, label="profile")
    _pivot_witnesses_as_centerlines(adapter, profile, profile_annotations, label="profile plan")
    section_annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="pivot section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    for annotation in section_annotations:
        if dimension_name(adapter, annotation) == "PlateThk":
            display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
            # The witnesses run from the faces' native origin, right of the
            # strip (x415 before SECTION_SHIFT when A-A looked north), to the
            # dimension line.  Read where they start rather than assume that
            # origin, and widen each gap so they start 1.2 mm right of the
            # cut edge (x339), without changing the model dimension or hiding
            # either witness.
            starts = [
                max(segment.x0, segment.x1)
                for segment in _display_lines(
                    adapter, _display_data(adapter, annotation)
                )
                if abs(segment.y0 - segment.y1) < 1e-8
                and any(
                    abs(segment.y0 - SECTION_SHIFT[1] - level) < 0.0001
                    for level in (0.09865, 0.11135)
                )
            ]
            if len(starts) != 2 or abs(starts[0] - starts[1]) > 0.0001:
                raise RuntimeError(f"plate thickness witnesses read {starts}")
            widen = max(starts) - (SECTION_SHIFT[0] + 0.309)
            print(f"PlateThk witness starts {starts}: widening gaps by {widen}")
            for witness_index in (0, 1):
                ok, _use_doc, old_gap = display.GetWitnessLineGap(witness_index, False, 0.0)
                if ok is not True:
                    raise RuntimeError("plate thickness witness gap could not be read")
                gap = float(old_gap) + widen
                if display.SetWitnessLineGap(witness_index, False, gap) is not True:
                    raise RuntimeError("plate thickness witness gap was refused")
                ok, use_doc, actual_gap = display.GetWitnessLineGap(witness_index, False, 0.0)
                if ok is not True or use_doc or abs(float(actual_gap) - gap) > 1e-8:
                    raise RuntimeError("plate thickness witness gap did not persist")
                print(f"PlateThk witness {witness_index}: old_gap_m={old_gap} gap_m={actual_gap}")
            rebuild_drawing(adapter, label="plate thickness cut-edge witness gaps")
    _crop_pivot_section(adapter, section)

    # U41: the thickness is the stock's, a reference with no band.
    thickness_annotations = [
        item for item in section_annotations
        if dimension_name(adapter, item) == "PlateThk"
    ]
    if len(thickness_annotations) != 1:
        raise RuntimeError("expected one native plate thickness")
    thickness_reference = set_reference_dimension(
        adapter, thickness_annotations[0], label="stock plate thickness reference"
    )
    set_dimension_callouts(
        adapter, thickness_annotations, {"PlateThk": PLATE_STOCK_CALLOUT}
    )
    annotations = [*profile_annotations, *section_annotations]
    # The section shows the top seat at its head and the base slide at its
    # foot.  Arrows land mid-face so neither symbol reads as controlling a
    # corner, hole wall or outer edge: both on the left-hand piece, the
    # longest edge of each face.
    seat_edge = _horizontal_section_edge(section, 6.35, label="top seat")
    seat_symbol = add_surface_finish(
        adapter,
        section,
        symbol_xy=SEAT_FINISH_XY,
        control=surface_finish_by_key(SURFACE_FINISHES, "post_seat"),
        label="post and tip-block seat finish",
        char_height=0.0025,
        entity=seat_edge,
        leader_attach_xy=_section_edge_midpoint(adapter, section, seat_edge, label="top seat"),
    )
    slide_edge = _horizontal_section_edge(section, 0.0, label="base slide")
    slide_symbol = add_surface_finish(
        adapter,
        section,
        symbol_xy=BASE_SLIDE_FINISH_XY,
        control=surface_finish_by_key(SURFACE_FINISHES, "base_slide"),
        label="base sliding-face finish",
        char_height=0.0025,
        entity=slide_edge,
        leader_attach_xy=_section_edge_midpoint(adapter, section, slide_edge, label="base slide"),
    )
    for symbol, label in (
        (seat_symbol, "post and tip-block seat finish"),
        (slide_symbol, "base sliding-face finish"),
    ):
        _set_any_process_finish(adapter, symbol, label=label)

    add_property_linked_note(adapter, "Isometric View Note", *ISO_CAPTION_UPPER_LEFT)
    _add_sized_note(
        adapter, RELIEF_NOTE, *RELIEF_NOTE_XY_UPPER_LEFT,
        char_height=NOTE_CHAR_HEIGHT, label="top relief note",
    )
    add_leader_note(
        adapter,
        RELIEF_FLAG,
        text_xy=RELIEF_NOTE_XY,
        attach_xy=pivot_top_tip_xy(adapter, section),
        label="pivot relief note flag",
        view=section,
        height=NOTE_CHAR_HEIGHT,
    )
    # The hold-down's size, from the underside, where section C-C shows its
    # counterbore in solid lines (user ruling 2026-09-29).
    _add_holddown_callout(adapter, holddown_section)
    _add_face_labels(adapter, {"A-A": section, "C-C": holddown_section})

    # Annotation insertion can invalidate the exported display geometry.
    for view in (profile, section, holddown_section, iso):
        set_hidden_lines_removed(adapter, view)
    # Last, after every annotation and display-mode regen could re-lay it.
    _position_view_label(
        adapter,
        holddown_section,
        HOLDDOWN_SECTION_LABEL_LOWER_LEFT,
        label="section C-C label",
    )

    if not ddoc.ActivateSheet(SHEET_NAMES[1]):
        raise RuntimeError("failed to activate the hole-pattern sheet")
    annotations += _place_holes_sheet(adapter)
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    if (
        str(thickness_reference.GetText(1)),
        str(thickness_reference.GetText(2)),
    ) != ("(", ")"):
        raise RuntimeError("stock plate thickness reference state did not persist")
    for label, _x, _z, radius in _part.ROUNDED_CORNERS:
        _assert_corner_radius_attachment(
            adapter, profile, profile_annotations,
            name=f"Corner{label}R", feature_name=f"Corner{label}", radius_m=radius / 1000.0,
        )
    if cut.GetDisplayOnlySurfaceCut() is not True:
        raise RuntimeError("pivot section lost its cut-only display after annotation")
    for face_name, model_y in (
        ("post_seat", PLATE_THICKNESS / 1000.0),
        ("base_slide", 0.0),
    ):
        projected = model_point_in_view(
            adapter, section, (0.0, model_y, 0.0), label=f"{face_name} projection"
        )
        print(
            f"section face {face_name}: model_y_mm={model_y * 1000:.3f} "
            f"sheet_xy_mm=({projected[0] * 1000:.3f},{projected[1] * 1000:.3f})"
        )
    for sheet_geometry in collect_document(adapter):
        if sheet_geometry.name != SHEET_NAMES[0]:
            continue
        thickness_geometry = [
            item for item in sheet_geometry.annotations if item.label == "PlateThk"
        ]
        if len(thickness_geometry) != 1:
            raise RuntimeError("expected one measured plate thickness annotation")
        witnesses = [
            segment for segment in thickness_geometry[0].segments
            if abs(segment.y0 - segment.y1) < 1e-8
            and any(
                abs(segment.y0 - SECTION_SHIFT[1] - level) < 0.0001
                for level in (0.09865, 0.11135)
            )
        ]
        if len(witnesses) != 2 or any(
            abs(max(segment.x0, segment.x1) - SECTION_SHIFT[0] - 0.309) > 0.0005
            or abs(min(segment.x0, segment.x1) - SECTION_SHIFT[0] - 0.299) > 0.0005
            for segment in witnesses
        ):
            raise RuntimeError(f"plate thickness witnesses did not shorten to the cut edge: {witnesses}")
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cone Swing Platform Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        expected_sheet_names=SHEET_NAMES,
        sheet_layouts={name: SPEC.layout for name in SHEET_NAMES},
        sheet_scales=SHEET_SCALES,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

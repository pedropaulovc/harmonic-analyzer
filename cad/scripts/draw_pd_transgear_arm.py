r"""Create the manufacturing drawing for the transgear arm (MHA-PD-18).

The principal view is ``*Front``, looking at the REAR face: the outline (the
pivot radius, the tip station and the end-face width), the pivot bore, the
MHA-PD-23 pin's reamed press bore, the plate-tap callout with its transfer
line (the taps are spotted and drilled through MHA-PD-19's screw holes at
assembly, so they carry no frame and their stations print as references),
and the hole stations from the pivot (the blanked ``StationReference``
sketch, shown in this view only). The plate-tap stations follow the
reducer's knob bore through ``pd_transgear_arm_geometry``; neither their
imported dimensions nor the annotation picks fix a previous centre.
Section A-A cuts it on the centreline -- through the pivot, every hole and the
latch-pin hole -- so the rear spot face's diameter, its floor from the FRONT
face (the pivot head's end play), the latch-pin hole's full-diameter depth
as its native MIN (the pin is set proud at assembly, not pressed to a floor)
and the pin bore's position and perpendicularity frames print on solid cut
edges.  The end view (``*Right``, the square end) carries the thickness (the
ground stock's, printed as a reference to it) and the latch-pin hole's reamed
size, with its depth as a reference to section A-A's MIN, and its height.
The matched locating
holes run through from the rear face the front view looks at, so their
stations and size print there, and section B-B, which cuts them on their
axes, carries one position frame for the 2X group.  No frame carries a
projected zone (delegated ruling 2026-11-07, rule 26).  Sheet 2's section
D-D cuts the pin bore on its axis: the rear mouth's chamfer leg with its
band.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    dimension_name,
    place_view,
)

from _check import check
from _com import _early_bound
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_annotation_extent import (
    move_annotation,
    require_inside,
    sheet_region,
)
from _drawing_dimensions import (
    assert_imported_precision,
    offset_dimension_text,
    set_arc_endpoints_to_center,
    set_arc_endpoints_to_max,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_edge_dimensions import add_edge_dimension, assert_dimension_measures
from _drawing_edges import scan_view_edges, visible_view_entities
from _drawing_gdt import PmiDrawingPlacement, project_part_pmi
import _drawing_hidden_sketches as hidden_sketches
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _part_properties import part_drawing_unit
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_sheets import create_blank_drawing_sheets
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _hole_spec import blind_cut_dia_mm
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _session import run_build
import _telemetry
from _printed_limits import drilled_limits, limits
from pd_transgear_arm_geometry import (
    EDGE_LEAN,
    END_HALF_WIDTH,
    LOCATOR_HOLE_REAMED_LIMITS_MM,
    LOCATOR_SITES_MM,
    LOCATOR_HOLE_DIA_MM,
    PIN_BORE_DIA,
    PIN_BORE_DIA_BAND,
    PIN_HOLE_DEPTH,
    PIN_HOLE_DIA,
    PIN_HOLE_DIA_BAND,
    PIN_HOLE_Z,
    PIN_MOUTH_CHAMFER,
    PIN_MOUTH_CHAMFER_AIM,
    PIN_MOUTH_CHAMFER_LIMITS,
    PIN_STATION,
    PIVOT_BORE_DIA,
    PIVOT_BORE_DIA_BAND,
    PIVOT_BORE_DIAMETRAL_CLEARANCE,
    PIVOT_END_R,
    PIVOT_TANGENT_Y,
    PLATE_TAP_SPEC,
    PLATE_TAP_STATIONS,
    SPOT_FACE_CORNER_CHAMFER_MAX,
    SPOT_FACE_DIA,
    SPOT_FACE_FLOOR_FROM_FRONT,
    SPOT_FACE_FLOOR_TOLERANCE,
    THICKNESS,
    THICKNESS_BAND,
    TIP_STATION,
    UNIT,
    edge_half_width,
)
from pd_transgear_arm_spec import (
    GEOMETRIC_CONTROLS,
    GEOMETRIC_TOLERANCES_MM,
    LATCH_PIN_NUMBER,
    LATCH_PIN_PRESS_INTERFERENCE,
    LOCATOR_PRESS_INTERFERENCE,
    PART_DATUMS,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    DRAWING_REFERENCE_PRECISION,
    ISO_VIEW_SCALE,
    OVERALL_LENGTH,
    PIN_HOLE_DEPTH_BAND,
    SPOT_FACE_DIA_BAND,
    STOCK_TEXT_PREFIX,
    STOCK_TEXT_SUFFIX,
)
from pd_transgear_arm_notes import (
    DIMENSION_CALLOUTS,
    FLOOR_CALLOUT,
    LOCATOR_CALLOUT_TEXT,
    NOTES,
    NOTES_TEXT,
    PIN_BORE_CALLOUT,
    PIN_HOLE_CALLOUT,
    PIN_MOUTH_CALLOUT,
    PIVOT_BORE_CALLOUT,
    PLATE_TAP_QUALIFIER,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_transgear_arm"]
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

# The arm is 141 mm long: 2:1 spans 0.283 m of the landscape sheet, with the
# section A-A under it and the end view and isometric to its right, clear of
# the title block (x > 0.216 below y 0.066).  The front view's box centres
# at x 0.189 so the section's floor-depth text, hanging left of its
# dimension line under the pivot end, keeps inside the left border
# (machinist reviews of 19e33c6c2 and 8b5e1f354: at 0.178 it reached x 1.5
# mm).  The end view moves 2 mm with it, so the 14.0 keeps clear of it.
SHEET_SCALE = (2.0, 1.0)
VIEW_SCALE = (2, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1]
# Shifted 6 mm left from 0.189 (with END_CENTER 6 mm right at 0.364) so the
# 30 mm lane between the square end and the end view holds both .28 (datum B-C
# axis to top end corner) and .55 (EndWidth) clear of section A-A's arrow and
# the end view.
FRONT_CENTER = (0.183, 0.205)
# Low enough that the counterbore callout's two lines above its value clear
# the overall-length reference under the station stack.
SECTION_CENTER = (FRONT_CENTER[0], 0.090)
# 6 mm right of 0.358 so .28 and .55 both stand clear between the front view
# and the end view while the latch-pin vertical .28 sits in the open lane right
# of the end view.
END_CENTER = (0.364, FRONT_CENTER[1])
# On sheet 2, right of section D-D in its open field, its label over it.
# On sheet 1 under section A-A it crowded A-A's frames, the floor
# depth's text and A-A's caption (machinist review of 67d749fb4, run
# 20261028T000748086Z, gating clarity).
ISO_CENTER = (0.330, 0.125)
ISO_NOTE_XY = (0.300, 0.157)
# Under the end view's pin callout; stays at x 0.358 so the 2X dowel position
# frame column right of its mouths keeps inside the right border.
LOCATOR_SECTION_CENTER = (0.358, 0.120)
# The front view centres on the outline's bounding box (x -R .. tip).
_BBOX_CENTER_X = (TIP_STATION - PIVOT_END_R) / 2.0


def _front_x(model_x_mm: float) -> float:
    """Sheet X of a model-X station in the front view and section A-A."""
    return FRONT_CENTER[0] + (model_x_mm - _BBOX_CENTER_X) * _S / 1000.0


def _front_y(model_y_mm: float) -> float:
    """Sheet Y of a model-Y offset in the front view."""
    return FRONT_CENTER[1] + model_y_mm * _S / 1000.0


def _end_x(model_z_mm: float) -> float:
    """Sheet X of a model-Z height in the end view (*Right: sheet right = -Z)."""
    return END_CENTER[0] - (model_z_mm - THICKNESS / 2.0) * _S / 1000.0


def _end_y(model_y_mm: float) -> float:
    return END_CENTER[1] + model_y_mm * _S / 1000.0


# Across the front view on the centreline: the cut is the Top plane, the
# plane of the spot-face profile, through every hole.
SECTION_LINE_OVERRUN = 0.005
_PIN_SECTION_LOWER_OVERRUN = 0.009
SECTION_LINE = (
    (_front_x(-PIVOT_END_R) - SECTION_LINE_OVERRUN, FRONT_CENTER[1]),
    (_front_x(TIP_STATION) + SECTION_LINE_OVERRUN, FRONT_CENTER[1]),
)

# Per-view survivors of the marked-dimension import.  The stations stack
# under the front view, nearest first, the overall reference under them;
# the callouts stand above it, the pin bore's below right.
_UNDER_FRONT = _front_y(-PIVOT_END_R)
STATION_PITCH = 0.009


def _station_row(index: int) -> float:
    return _UNDER_FRONT - 0.010 - index * STATION_PITCH


_LOCATOR_X = _front_x(LOCATOR_SITES_MM[0][0])
# Midway between plate tap 1's and the sockets' station witness lines.
_LOCATOR_OFFSET_X = (_front_x(PLATE_TAP_STATIONS[0]) + _LOCATOR_X) / 2.0
# Below the arm, every station witness line runs down through the text's
# height, and each 6.850 (with its shoulder, 14.5 mm) hangs LEFT of its
# dimension line: the lower one's line stands left of plate tap 1's hole,
# so its text stands clear of every witness line (runs 20261027T124240514Z
# and 20261027T124924064Z: between tap 1's and the sockets' witness lines
# the text or its shoulder was struck).
_LOWER_OFFSET_X = _front_x(PLATE_TAP_STATIONS[0]) - 0.005
FRONT_KEEP = {
    # Lower left of the pivot round, clear of datum B's tag above it.
    "PivotEndR": (0.022, FRONT_CENTER[1] + 0.010),
    # Kept at x 0.060 (not shifted left with FRONT_CENTER) so the 34-char
    # "#9 DRILL THRU, SEE NOTE 1, SHEET 2" callout stays clear of the left
    # border (Codjiflo r1 P1 on #4543).
    "PivotBoreDia": (0.060, _front_y(PIVOT_END_R) + 0.021),
    # The pin bore's Ø and its callout lines stand below right of the arm,
    # right of the station stack; the upper band holds the tap and locator
    # callouts.  SOLIDWORKS centres the block on this point, midway between
    # the pin station's extension line, which drops through this band to
    # the 2.7093 row, and the 5.07 row's at the square end, 120 mm apart:
    # its widest row, the mate's 32 characters (~84 mm at the 2.61 mm a
    # character run 20261124T030945233Z printed), stands 18 mm off each
    # (fit batch reviews: r1's 47-character row struck the first line,
    # r2's 46-character row, moved right, the second).
    "PinBoreDia": (_front_x(PIN_STATION) + 0.060, _UNDER_FRONT - 0.024),
    # Outer vertical dimension on the square end, clear of the inner .28 from
    # the datum B-C axis and the end view to its right.
    "EndWidth": (_front_x(TIP_STATION) + 0.0225, FRONT_CENTER[1]),
    # Mid-line, or further left: it keeps 12 mm between its centre and the
    # lower 6.850's box, which hangs left of tap 1 (since #2034 moved K, tap 1
    # stands 6.2 nearer the pivot and mid-line came within 7 mm of it).
    "PlateTapStation1": (
        min(_front_x(PLATE_TAP_STATIONS[0] / 2.0), _LOWER_OFFSET_X - 0.0145 - 0.012),
        _station_row(0),
    ),
    "LocatorX1": (_front_x(LOCATOR_SITES_MM[0][0] / 2.0), _station_row(1)),
    "PlateTapStation2": (_front_x(PLATE_TAP_STATIONS[1] / 2.0), _station_row(2)),
    "PinStation": (_front_x(PIN_STATION / 2.0), _station_row(3)),
    "TipStation": (_front_x(TIP_STATION / 2.0), _station_row(4)),
    # The socket offsets' texts stand outside the arm: above its top edge,
    # under the tap callout's shelf, and below its bottom edge, left of
    # plate tap 1's witness line (machinist review: inside the silhouette
    # they crowded the sockets and line B).
    "LocatorY1": (_LOCATOR_OFFSET_X, _front_y(PIVOT_END_R) + 0.0045),
    "LocatorY2": (_LOWER_OFFSET_X, _front_y(-PIVOT_END_R) - 0.0045),
    # Two lines ("Ø.1240" and "2X REAM THRU, SEE NOTE 2, SHEET 2"): aligned
    # with PivotBoreDia and PLATE_CALLOUT_XY so datum C stands cleanly outside
    # the arm outline beneath its underline, well inside the upper border.
    "LocatorDia1": (0.258, _front_y(PIVOT_END_R) + 0.0195),
}
# Datum feature symbol C stands outside the arm silhouette, above the Ø.126
# pin bore and below LocatorDia1's underline (v57 re-review gating clarity,
# rule 14: previously sat inside the arm outline at y -9 mm).
DATUM_C_XY = (
    _front_x(PIN_STATION) + 0.015,
    _front_y(edge_half_width(PIN_STATION)) + 0.007,
)
# Controlling vertical location of the .55 right end face from the datum B-C
# axis (datum B centre to the end face's top corner; v57 machinist review
# gating blocker, rules 1 and 10): inner vertical dimension above section A-A's
# arrow and left of EndWidth (.55).
END_HALF_WIDTH_TEXT_XY = (
    _front_x(TIP_STATION) + 0.0115,
    _front_y(END_HALF_WIDTH / 2.0),
)
# The true overall (review of 19e33c6c2: the 128.90 from the bore axis read
# as one), a reference under the stations: picked on the pivot round's upper
# flank and re-anchored to its far extreme, and on the square end.
OVERALL_TEXT_XY = (FRONT_CENTER[0], _station_row(5))
_FLANK = PIVOT_END_R * math.sqrt(0.5)
OVERALL_PICKS = (
    (_front_x(-_FLANK), _front_y(_FLANK)),
    (_front_x(TIP_STATION), _front_y(3.0)),
)
# The floor depth's dimension line runs 4 mm off the section's pivot end,
# outside its witness lines. Its text, which names the spring it preloads,
# is wider than the 31 mm between that line and the left border, so it
# stands off the line on a leader (the stock text's idiom) under the
# section, RIGHT of the line: the leader runs from the line to the near
# (left) end of the text's underline, outside the text. Left of the line,
# it ran to the underline's right end up through the text (run
# 20261027T223014650Z, layout audit extension-through-own-text, 3.3 mm).
# 4 mm, not 2: the leader then passes the pivot end's lower corner clear.
# The spot face's callout stands right of its extension lines, above the
# section (machinist review: between them, the lines struck its text; an
# above-the-value callout prints one line only), clear of the overall
# reference above it.
SECTION_KEEP = {
    # Half a millimetre higher than 0.019: an arrow on face A ran under its
    # last line at 0.019 (run 20261027T180656347Z: 1.9 mm, under the 2.0
    # arrow clearance).
    "SpotFaceDia": (0.1235, SECTION_CENTER[1] + 0.0196),
    "FloorDepth": (_front_x(-PIVOT_END_R) - 0.004, SECTION_CENTER[1] - 0.022),
    # 4 mm higher than 0.020: its dimension line stood 1.8 mm over the
    # title block (review of 2ac1bdb28).
    "PinHoleDepth": (
        _front_x(TIP_STATION - PIN_HOLE_DEPTH / 2.0),
        SECTION_CENTER[1] - 0.016,
    ),
    # The floor corner's .020 X 45° MAX under the section, right of the spot
    # face, its extension lines up to the chamfer's leg on the floor; above
    # the floor callout's two lines (FLOOR_TEXT_XY) and left of the
    # section's caption.  Its ~34 mm of text centres 21.5 mm right of the
    # spot face's edge, so its left end stands ~4.5 mm clear of the right
    # extension line: at 16 mm the line ran through the leading decimal
    # point and the value read "020" (machinist review, farm run
    # 20261209T164536790Z, rule 14).
    "SpotCornerChamfer": (_front_x(SPOT_FACE_DIA / 2.0) + 0.0215, SECTION_CENTER[1] - 0.018),
}
# Its left edge stands ~12 mm right of the line.  SOLIDWORKS centres its
# two lines (the value and the spring the floor seats) on this point;
# tracks FRONT_CENTER's 6 mm shift left.
FLOOR_TEXT_XY = (0.083, 0.059)
# Section A-A's column right of the stud bore, where both its frames stand.
_STUD_FRAME_X = _front_x(PIN_STATION) + 0.012
END_KEEP = {
    "Depth": (END_CENTER[0], _end_y(PIVOT_END_R) + 0.017),
    # Between the end view and the stock text, right of the front face.
    "PinHoleZ": (_end_x(0.0) + 0.017, _end_y(PIVOT_END_R) + 0.006),
    # Below the end view, above section B-B: the text's left end just right
    # of the hole's axis (END_CENTER x), so the leader rises from it straight
    # up to the hole and crosses no text (round 3: from x 0.372 it ran up-left
    # through the "B" of BLIND), its right end ~3 mm inside the border.
    "PinHoleDia": (0.390, 0.1593),
}
# Controlling vertical location of the Ø.1240 latch-pin hole from the top edge
# of the .55 square end face (v57 machinist review, rules 1 and 10): stands in
# the open field right of the end view, below PinHoleZ (.19) and well inside
# the right border.
PIN_HOLE_Y_TEXT_XY = (
    _end_x(0.0) + 0.012,
    _end_y(END_HALF_WIDTH / 2.0),
)
# The stock text is far wider than the 15.9 between its extension lines,
# which ran up into the "7" and the "O" of GROUND, with the dimension line
# along the text's foot (machinist review r3, rule 14). The text stands
# offset 9 mm above its dimension line, under the top border, on a leader.
STOCK_TEXT_XY = (END_CENTER[0], END_KEEP["Depth"][1] + 0.009)

# Section D-D, on its own sheet: a plan at the sheet's 2:1, on sheet 1's plan
# centre, carries cutting line D-D across the pin bore's axis, and section
# D-D, cut faces only, also 2:1, stands under it with clear air on all
# sides; it looks toward the pivot, so forward reads to the right. D, not C:
# datum C is this bore.
SHEET_NAMES = ("Arm", "Pin bore section")
PIN_SECTION_LABEL = "D"
# The middle of section D-D's cut face: under the sheet-2 plan's bottom edge
# (y 0.180) by 36 mm, over the title block (top 0.065) by 41 mm with the
# caption between.
PIN_SECTION_CENTER = (FRONT_CENTER[0], 0.125)
# The rear mouth's chamfer leg, imported into D-D with its native band
# (#2174): D-D cuts on the plane of its revolved profile, the rear face on the
# cut face's left, +Y up.  Its dimension line stands 6 mm left of the rear
# face, beside the mouth on the bore's upper wall, and its text stands off it
# on a leader in the open field left of the section, the shoulder at the
# mouth's height (section A-A's floor-depth idiom).  In A-A the mouth sits
# under the stud's frames, with no lane for the text.
PIN_SECTION_REAR_X = PIN_SECTION_CENTER[0] - THICKNESS * _S / 2000.0
_PIN_MOUTH_Y = PIN_SECTION_CENTER[1] + (
    PIN_BORE_DIA / 2.0 + PIN_MOUTH_CHAMFER / 2.0
) * _S / 1000.0
PIN_SECTION_KEEP = {"PinMouthChamfer": (PIN_SECTION_REAR_X - 0.006, _PIN_MOUTH_Y)}
# #2424 B: the flank's lean to the P-T centreline, on sheet 2's plan, where
# the field over the arm is open (machinist review r1: on sheet 1's plan the
# text sat inside the arm and its vertex fell past the square end).  It is
# taken from the horizontal through the upper edge's tangent point, so its
# extension line runs over the arm from the pivot round to the text, in the
# wedge 45 mm out and short of cutting line D-D's label (x 54).
PIN_PLAN_KEEP = {"FlankAngle": (_front_x(45.0), _front_y(PIVOT_TANGENT_Y - 1.0))}
# v57 machinist review (gating clarity, rule 14): the 2.4° wedge at x = 45 mm
# is only 3.8 mm tall on the 2:1 sheet, so centred text sat across both the
# horizontal extension line and the top part outline. Offset the text on a
# short leader into the open field above the horizontal extension line, clear
# of the top arrow stem and cutting line D-D.
FLANK_ANGLE_TEXT_XY = (
    _front_x(45.0) + 0.012,
    _front_y(PIVOT_TANGENT_Y) + 0.012,
)
# Each import phase proves the precision of exactly the dimensions its views
# import: sheet 1's front, A-A and end views every marked dimension but the
# rear mouth's leg, which only section D-D on sheet 2 imports (run
# 20261105T023327427Z: the whole-package map failed sheet 1 on
# PinMouthChamfer before D-D existed), and the flank angle, which only
# sheet 2's plan imports.  Together they cover the package.
PIN_SECTION_PRECISION = {name: DRAWING_PRECISION_BY_NAME[name] for name in PIN_SECTION_KEEP}
PIN_PLAN_PRECISION = {name: DRAWING_PRECISION_BY_NAME[name] for name in PIN_PLAN_KEEP}
ARM_SHEET_PRECISION = {
    name: places
    for name, places in DRAWING_PRECISION_BY_NAME.items()
    if name not in PIN_SECTION_KEEP and name not in PIN_PLAN_KEEP
}
# The value and its two callout lines (~14 mm tall, ~84 mm wide), the
# block's right end 10 mm short of the dimension line's stand-off.
PIN_MOUTH_TEXT_XY = (PIN_SECTION_REAR_X - 0.010 - 0.042, _PIN_MOUTH_Y + 0.006)
# The caption's top stands this far under the cut face.
_PIN_CAPTION_GAP_M = 0.006
# Half a millimetre: run 20261027T212717523Z's four moves left it 0.26 mm
# off at 0.2 (a native caption's extent does not follow a move exactly).
_CAPTION_SETTLE_M = 5e-4
_CAPTION_MOVES = 4
# Every section is drawn at the sheet's 2:1, so its caption is the name line
# alone (ASME Y14.3, rule 9: a scale equal to the sheet's restates the title
# block; draw_mg_magnifying_wheel's form).  One line is ~7 mm tall.
SECTION_CAPTION_TEXT = "<VLNAME> <VLLABEL>"
_CAPTION_ONE_LINE_MIN_M = 0.004


def dowel_group_frames() -> tuple[str, tuple[str, ...], str]:
    """The 2X dowel group's one printed frame: the key whose frame prints,
    the keys whose identical frames are hidden, and the count text above it.

    Machinist screen (clarity): identical frames were repeated on each hole
    instead of given once for the 2X group.  Every locating-hole control
    must be the same control at its own site, or one frame cannot speak for
    them all.
    """
    group = [c for c in GEOMETRIC_CONTROLS if c.key.startswith("arm_locator_")]
    if len(group) != len(LOCATOR_SITES_MM) or len(group) < 2:
        raise AssertionError("MHA-PD-18's dowel group is not one control per locating hole")
    shown, *hidden = group
    for other in hidden:
        if (
            other.characteristic, other.tolerance, other.datums, other.tolerance_zone,
            other.projected_zone_height_mm, other.face.diameter_mm,
        ) != (
            shown.characteristic, shown.tolerance, shown.datums, shown.tolerance_zone,
            shown.projected_zone_height_mm, shown.face.diameter_mm,
        ):
            raise AssertionError(f"{other.key} is not {shown.key}'s control at its own site")
    return shown.key, tuple(other.key for other in hidden), f"{len(group)}X"


_ANNOTATION_VISIBLE = 1  # swAnnotationVisibilityState_e.swAnnotationVisible
_ANNOTATION_HIDDEN = 3  # swAnnotationVisibilityState_e.swAnnotationHidden
_GTOL_CALLOUT_ABOVE = 3  # swGTolTextParts_e.swGTolTextCalloutAbove


NOTE_HEIGHT = 0.0025
# Sheet 2's open lower-left field (top-left corner): under section D-D's
# caption, left of the title block, above the lower border.  Sheet 1 has no
# field the eight lines fit (round 1: they ran through its lower border).
NOTES_XY = (0.016, 0.090)


# Native tap callout: arrow on the rear entry break's own edge, text above
# the view with its top inside the upper border.  The title block's edge
# break governs the tap mouths (no band is tightened to rescue a thread):
# transgear_hanger_joints pays both at the title block's .010 and the plate
# screw still engages 1.5D, so the callout states neither break nor
# engagement.  The taps carry no frame: they are spotted and drilled through
# MHA-PD-19's screw holes at assembly with the plate doweled on (PD-19's
# holes are the master; delegated ruling 2026-11-07), and the callout's
# last line says so.
_PLATE_DRILL_R = blind_cut_dia_mm(PLATE_TAP_SPEC) / 2.0
_CALLOUT_Y = _front_y(PIVOT_END_R) + 0.0232
# Between the pivot bore's callout and the locator's, above section label B.
PLATE_CALLOUT_XY = (0.156, _CALLOUT_Y)
# Their stations print as references: the plate's holes set them.
TAP_STATION_REFERENCES = ("PlateTapStation1", "PlateTapStation2")
# The latch-pin hole's depth rides its callout as REF (round 2: a depth is
# never deferred to a view) while section A-A's native MIN controls it.
LINEAR_REFERENCES = TAP_STATION_REFERENCES
# The flank angle is a driven reference (#2424 B): parenthesized as well, on
# sheet 2's plan.
REFERENCE_DIMENSIONS = (*LINEAR_REFERENCES, *PIN_PLAN_KEEP)
TAP_CALLOUTS = (
    (
        "plate taps",
        PLATE_TAP_STATIONS[0],
        _PLATE_DRILL_R,
        PLATE_CALLOUT_XY,
        PLATE_TAP_QUALIFIER,
    ),
)

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, beside the code that prints
# it, in the part frame (pd_transgear_arm_geometry: origin on the pivot axis
# on the FRONT face, datum A; +X toward the square end; +Y across; +Z through
# the thickness to the rear face).  Bands are the title block's rows at the
# places the part authors (DRAWING_PRECISION), the reams their own bands.
# The traveler makes the outline, the pivot drill (B) and its rear spot face,
# the pin ream (C) and its rear mouth, and the latch-pin ream; the 2X dowel
# reams and the 2X 8-32 taps are made at assembly with MHA-PD-19 on
# (``made_at``), declared so the traveler can name what it leaves.  The
# declarations print nothing.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_transgear_arm"
_GEOM = "pd_transgear_arm_geometry"
_NOTES = "pd_transgear_arm_notes"
_FRAME = "__frame__"
_PLATE_TAP_DRILL = blind_cut_dia_mm(PLATE_TAP_SPEC)
_PLATE_TAP_PLACES = 3  # the native callout's Ø.136
_FLANK_NORMALS = (
    (math.sin(EDGE_LEAN), math.cos(EDGE_LEAN), 0.0),
    (math.sin(EDGE_LEAN), -math.cos(EDGE_LEAN), 0.0),
)


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    model_sources=(
        (_GEOM, "THICKNESS"),
        (_GEOM, "PIVOT_END_R"),
        (_GEOM, "TIP_STATION"),
        (_GEOM, "END_HALF_WIDTH"),
        (_GEOM, "PIN_STATION"),
        (_GEOM, "PIN_HOLE_Z"),
    ),
    precision_sources=(
        "DRAWING_PRECISION",
        "DRAWING_PRECISION_BY_NAME",
        (_SELF, "_PLATE_TAP_PLACES"),
    ),
)
# Datum A: the front face, the ground stock's face as supplied.
requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": (_plane("z", 0.0), (_FRAME, "PART_DATUMS")),
        "datum": ("A", ("PART_DATUMS",)),
    },
)
# The rear face: the stock's other ground face; the thickness is the stock's
# 3/8 (.3750) GROUND STOCK REF, held by the supplier's band.
requirement(
    "rear_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), THICKNESS),),
    requirements=("plane", "thickness_stock"),
    fields={
        "plane": (_plane("z", THICKNESS), ((_GEOM, "THICKNESS"),)),
        "thickness_stock": (
            [THICKNESS - THICKNESS_BAND, THICKNESS + THICKNESS_BAND],
            ((_GEOM, "THICKNESS"), (_GEOM, "THICKNESS_BAND"), "STOCK_TEXT_SUFFIX"),
        ),
        "thickness_stock_nominal": (THICKNESS, ((_GEOM, "THICKNESS"),)),
        "thickness_stock_from": ("front_face", ("STOCK_TEXT_PREFIX",)),
        "callout": (
            f"{STOCK_TEXT_PREFIX}{THICKNESS / 25.4:.4f}".replace("(0.", "(.") + STOCK_TEXT_SUFFIX,
            ("STOCK_TEXT_PREFIX", "STOCK_TEXT_SUFFIX"),
        ),
    },
)
# The square end: 5.07 from the pivot axis (FRONT_KEEP "TipStation"), .55
# wide (FRONT_KEEP "EndWidth"), its top edge .28 above the datum B-C axis
# (END_HALF_WIDTH_TEXT_XY); the latch-pin hole enters it.
requirement(
    "end_face",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), TIP_STATION),),
    requirements=("station", "width", "top_offset"),
    fields={
        "plane": (_plane("x", TIP_STATION), ((_GEOM, "TIP_STATION"),)),
        "station": (
            limits(TIP_STATION, _P["TipStation"], unit=UNIT),
            ((_GEOM, "TIP_STATION"), (_GEOM, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "station_nominal": (TIP_STATION, ((_GEOM, "TIP_STATION"),)),
        "station_from": ("pivot_bore", ((_SELF, "FRONT_KEEP"),)),
        "station_axis": ("x", ((_SELF, "FRONT_KEEP"),)),
        "width": (
            limits(2.0 * END_HALF_WIDTH, _P["EndWidth"], unit=UNIT),
            ((_GEOM, "END_HALF_WIDTH"), (_GEOM, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "width_nominal": (2.0 * END_HALF_WIDTH, ((_GEOM, "END_HALF_WIDTH"),)),
        "top_offset": (
            limits(END_HALF_WIDTH, _P["EndWidth"], unit=UNIT),
            ((_GEOM, "END_HALF_WIDTH"), (_GEOM, "UNIT"), (_SELF, "END_HALF_WIDTH_TEXT_XY")),
        ),
        "top_offset_nominal": (END_HALF_WIDTH, ((_GEOM, "END_HALF_WIDTH"),)),
    },
    precision={
        "station": _P["TipStation"],
        "width": _P["EndWidth"],
        "top_offset": _P["EndWidth"],
    },
)
# The pivot end: R.49 about the pivot axis (FRONT_KEEP "PivotEndR"); its
# far point is the (5.567) overall's start, its top and bottom the widest
# the outline stands across.
requirement(
    "pivot_end",
    kind="arc",
    faces=(CylinderFace(2.0 * PIVOT_END_R),),
    requirements=("radius",),
    fields={
        "center": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ((0.0, 0.0, 1.0), (_FRAME,)),
        "apex": ((-1.0, 0.0, 0.0), (_FRAME,)),
        "radius": (
            limits(PIVOT_END_R, _P["PivotEndR"], unit=UNIT),
            ((_GEOM, "PIVOT_END_R"), (_GEOM, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "radius_nominal": (PIVOT_END_R, ((_GEOM, "PIVOT_END_R"),)),
        "corners": (
            [[0.0, PIVOT_END_R, 0.0], [0.0, -PIVOT_END_R, 0.0]],
            ((_GEOM, "PIVOT_END_R"),),
        ),
        "overall_ref": (OVERALL_LENGTH, ("OVERALL_LENGTH", (_SELF, "OVERALL_TEXT_XY"))),
    },
    precision={"radius": _P["PivotEndR"], "overall_ref": DRAWING_REFERENCE_PRECISION},
)
# The two straight flanks, tangent to the pivot round, leaning in (2.4°)
# toward the square end (sheet 2 PIN_PLAN_KEEP "FlankAngle", a reference):
# the printed radius and end width govern them.
requirement(
    "flanks",
    kind="tapered_side",
    faces=tuple(PlanarFace(normal, PIVOT_END_R) for normal in _FLANK_NORMALS),
    requirements=("angle_ref_deg",),
    fields={
        "normals": (
            [list(normal) for normal in _FLANK_NORMALS],
            ((_GEOM, "EDGE_LEAN"), (_GEOM, "PIVOT_END_R")),
        ),
        "angle_ref_deg": (
            math.degrees(EDGE_LEAN),
            ((_GEOM, "EDGE_LEAN"), (_SELF, "PIN_PLAN_KEEP")),
        ),
        "dimension_type": ("reference", ((_SELF, "REFERENCE_DIMENSIONS"),)),
        "tangent_to": ("pivot_end", ((_GEOM, "EDGE_LEAN"),)),
        "tangent_y_ref": (PIVOT_TANGENT_Y, ((_GEOM, "PIVOT_TANGENT_Y"),)),
        "half_width_at_pin_ref": (
            edge_half_width(PIN_STATION), ((_GEOM, "edge_half_width"), (_GEOM, "PIN_STATION"))
        ),
        "corners": (
            [[TIP_STATION, END_HALF_WIDTH, 0.0], [TIP_STATION, -END_HALF_WIDTH, 0.0]],
            ((_GEOM, "TIP_STATION"), (_GEOM, "END_HALF_WIDTH")),
        ),
    },
    precision={"angle_ref_deg": _P["FlankAngle"]},
)
# Datum B: the pivot bore, Ø.196 #9 DRILL THRU (FRONT_KEEP "PivotBoreDia"),
# a running clearance on the MHA-PD-VN-57 shoulder (note 1); the clearance
# is the geometry's analysis range, exported for the traveler, not printed.
_PIVOT_DRILL = ((_NOTES, "PIVOT_BORE_CALLOUT"), (_SELF, "FRONT_KEEP"))
requirement(
    "pivot_bore",
    kind="hole",
    faces=(CylinderFace(PIVOT_BORE_DIA),),
    requirements=("dia", "thru"),
    fields={
        "at": ([0.0, 0.0, THICKNESS], ((_GEOM, "THICKNESS"),)),
        "axis": ([0.0, 0.0, -1.0], (_FRAME,)),
        "dia": (
            limits(PIVOT_BORE_DIA, _P["PivotBoreDia"], PIVOT_BORE_DIA_BAND, unit=UNIT),
            ((_GEOM, "PIVOT_BORE_DIA"), (_GEOM, "PIVOT_BORE_DIA_BAND"), *_PIVOT_DRILL),
        ),
        "nominal_dia": (PIVOT_BORE_DIA, ((_GEOM, "PIVOT_BORE_DIA"),)),
        "process": ("drill", _PIVOT_DRILL),
        "thru": (True, _PIVOT_DRILL),
        "datum": ("B", ("PART_DATUMS",)),
        "diametral_clearance": (
            list(PIVOT_BORE_DIAMETRAL_CLEARANCE),
            ((_GEOM, "PIVOT_BORE_DIAMETRAL_CLEARANCE"),),
        ),
        "mate": ("MHA-PD-VN-57", ((_NOTES, "NOTES"),)),
        "callout": (PIVOT_BORE_CALLOUT, ((_NOTES, "PIVOT_BORE_CALLOUT"),)),
    },
    precision={"dia": _P["PivotBoreDia"]},
)
# The rear counterbore on the pivot: ⌴ Ø.50 at the title block's row, its
# floor .2717 ±.002 from the FRONT face (SECTION_KEEP "SpotFaceDia",
# "FloorDepth"; the floor's callout: it seats the MHA-PD-VN-63 spring and
# sets its working height), its floor corner .020 X 45° MAX ("SpotCornerChamfer").
requirement(
    "spot_face",
    kind="counterbore",
    faces=(
        CylinderFace(SPOT_FACE_DIA),
        PlanarFace((0.0, 0.0, 1.0), SPOT_FACE_FLOOR_FROM_FRONT),
        # The floor corner's .020 X 45° MAX chamfer, modelled at its limit:
        # the arm's only 45-degree cone crossing mid-leg above the floor.
        ConeFace(45.0, contains_z_mm=SPOT_FACE_FLOOR_FROM_FRONT + SPOT_FACE_CORNER_CHAMFER_MAX / 2.0),
    ),
    requirements=("dia", "floor", "corner_chamfer_max"),
    fields={
        "plane": (_plane("z", SPOT_FACE_FLOOR_FROM_FRONT), ((_GEOM, "SPOT_FACE_FLOOR_FROM_FRONT"),)),
        "entry": ([0.0, 0.0, THICKNESS], ((_GEOM, "THICKNESS"),)),
        "axis": ([0.0, 0.0, -1.0], (_FRAME,)),
        "about": ("pivot_bore", ((_SELF, "SECTION_KEEP"),)),
        "dia": (
            limits(SPOT_FACE_DIA, _P["SpotFaceDia"], SPOT_FACE_DIA_BAND, unit=UNIT),
            ((_GEOM, "SPOT_FACE_DIA"), "SPOT_FACE_DIA_BAND", (_SELF, "SECTION_KEEP")),
        ),
        "nominal_dia": (SPOT_FACE_DIA, ((_GEOM, "SPOT_FACE_DIA"),)),
        "floor": (
            limits(
                SPOT_FACE_FLOOR_FROM_FRONT,
                _P["FloorDepth"],
                (SPOT_FACE_FLOOR_TOLERANCE, -SPOT_FACE_FLOOR_TOLERANCE),
                unit=UNIT,
            ),
            (
                (_GEOM, "SPOT_FACE_FLOOR_FROM_FRONT"),
                (_GEOM, "SPOT_FACE_FLOOR_TOLERANCE"),
                (_SELF, "SECTION_KEEP"),
            ),
        ),
        "floor_nominal": (SPOT_FACE_FLOOR_FROM_FRONT, ((_GEOM, "SPOT_FACE_FLOOR_FROM_FRONT"),)),
        "floor_from": ("front_face", ((_SELF, "SECTION_KEEP"),)),
        "depth_ref": (
            THICKNESS - SPOT_FACE_FLOOR_FROM_FRONT,
            ((_GEOM, "THICKNESS"), (_GEOM, "SPOT_FACE_FLOOR_FROM_FRONT")),
        ),
        "corner_chamfer_max": (
            SPOT_FACE_CORNER_CHAMFER_MAX,
            ((_GEOM, "SPOT_FACE_CORNER_CHAMFER_MAX"), "CORNER_CHAMFER_SUFFIX", (_SELF, "SECTION_KEEP")),
        ),
        "callout": (FLOOR_CALLOUT, ((_NOTES, "FLOOR_CALLOUT"),)),
    },
    precision={
        "dia": _P["SpotFaceDia"],
        "floor": _P["FloorDepth"],
        "corner_chamfer_max": _P["SpotCornerChamfer"],
    },
)
# Datum C: the pin bore, Ø.126 REAM THRU with no band (FRONT_KEEP
# "PinBoreDia"), 2.7093 BASIC from B, ⌖ Ø.004 A|B and ⊥ Ø.001 A (section
# A-A); its callout: the MHA-PD-23 pin is a bonded fit at the printed
# clearance.  ``dia`` carries the geometry's ANALYSIS band (what the reamer
# is modelled to cut) because the traveler's adapter and cam.py bind a
# band; no step quotes it as an acceptance.
_PIN_REAM = ((_NOTES, "PIN_BORE_CALLOUT"), (_SELF, "FRONT_KEEP"))
requirement(
    "pin_bore",
    kind="hole",
    faces=(CylinderFace(PIN_BORE_DIA, contains_x_mm=PIN_STATION),),
    requirements=("dia", "thru", "position_dia_max", "perpendicularity_dia_max"),
    fields={
        "at": ([PIN_STATION, 0.0, THICKNESS], ((_GEOM, "PIN_STATION"), (_GEOM, "THICKNESS"))),
        "axis": ([0.0, 0.0, -1.0], (_FRAME,)),
        "dia": (
            limits(PIN_BORE_DIA, _P["PinBoreDia"], PIN_BORE_DIA_BAND, unit=UNIT),
            ((_GEOM, "PIN_BORE_DIA"), (_GEOM, "PIN_BORE_DIA_BAND"), *_PIN_REAM),
        ),
        "nominal_dia": (PIN_BORE_DIA, ((_GEOM, "PIN_BORE_DIA"),)),
        "process": ("ream", _PIN_REAM),
        "thru": (True, _PIN_REAM),
        "datum": ("C", ("PART_DATUMS",)),
        "station_basic": (PIN_STATION, ((_GEOM, "PIN_STATION"), "BASIC_REDUCER_DIMENSIONS")),
        "station_basic_from": ("pivot_bore", ((_SELF, "FRONT_KEEP"),)),
        "station_basic_axis": ("x", ((_SELF, "FRONT_KEEP"),)),
        "position_dia_max": (GEOMETRIC_TOLERANCES_MM["position"], ("GEOMETRIC_CONTROLS",)),
        "position_datums": ("A|B", ("GEOMETRIC_CONTROLS",)),
        "perpendicularity_dia_max": (
            GEOMETRIC_TOLERANCES_MM["perpendicularity"], ("GEOMETRIC_CONTROLS",)
        ),
        "perpendicularity_datums": ("A", ("GEOMETRIC_CONTROLS",)),
        "mate": ("MHA-PD-23", ((_NOTES, "PIN_BORE_CALLOUT"),)),
        "callout": (PIN_BORE_CALLOUT, ((_NOTES, "PIN_BORE_CALLOUT"),)),
    },
    precision={"dia": _P["PinBoreDia"], "station_basic": _P["PinStation"]},
)
# The pin bore's rear mouth (opposite datum A): .006-.010 X 45° (section
# D-D PIN_SECTION_KEEP "PinMouthChamfer"; ruling Q10, auto-selected after
# timeout 2026-12-01, owner may reverse; delegated ruling 2026-12-01, no precedent, owner review #2144), clearing the MHA-PD-23 seat fillet.
requirement(
    "pin_mouth",
    kind="chamfer",
    faces=(ConeFace(45.0, contains_x_mm=PIN_STATION),),
    requirements=("leg",),
    fields={
        "leg": (
            list(PIN_MOUTH_CHAMFER_LIMITS),
            ((_GEOM, "PIN_MOUTH_CHAMFER_LIMITS"), (_SELF, "PIN_SECTION_KEEP")),
        ),
        "leg_nominal": (PIN_MOUTH_CHAMFER_AIM, ((_GEOM, "PIN_MOUTH_CHAMFER_AIM"),)),
        "angle_deg": (45.0, ((_NOTES, "PIN_MOUTH_CALLOUT"),)),
        "edge_of": ("pin_bore", ((_NOTES, "PIN_MOUTH_CALLOUT"),)),
        "at_face": ("rear_face", ((_NOTES, "PIN_MOUTH_CALLOUT"),)),
        "callout": (PIN_MOUTH_CALLOUT, ((_NOTES, "PIN_MOUTH_CALLOUT"),)),
    },
    precision={"leg": _P["PinMouthChamfer"]},
)
# The latch-pin hole, reamed blind along -X into the square end: Ø.1240
# REAM, no printed band, full diameter (.38) MIN deep over a drill point
# (END_KEEP "PinHoleDia", SECTION_KEEP "PinHoleDepth"), .188 from face A
# (END_KEEP "PinHoleZ"); note 3: the MHA-PD-VN-58 dowel does not enter by
# hand.  "dia" and the interference are the spec's ANALYSIS numbers (what
# the set reamer is modelled to cut), not printed limits.
_LATCH_REAM = ((_NOTES, "PIN_HOLE_CALLOUT"), (_SELF, "END_KEEP"))
requirement(
    "latch_pin_hole",
    kind="hole",
    faces=(CylinderFace(PIN_HOLE_DIA, contains_x_mm=TIP_STATION - PIN_HOLE_DEPTH / 2.0),),
    requirements=("dia", "depth", "height", "offset_from_top"),
    fields={
        "at": ([TIP_STATION, 0.0, PIN_HOLE_Z], ((_GEOM, "TIP_STATION"), (_GEOM, "PIN_HOLE_Z"))),
        "axis": ([-1.0, 0.0, 0.0], (_FRAME,)),
        "dia": (
            limits(PIN_HOLE_DIA, _P["PinHoleDia"], PIN_HOLE_DIA_BAND, unit=UNIT),
            ((_GEOM, "PIN_HOLE_DIA"), (_GEOM, "PIN_HOLE_DIA_BAND"), *_LATCH_REAM),
        ),
        "nominal_dia": (PIN_HOLE_DIA, ((_GEOM, "PIN_HOLE_DIA"),)),
        "process": ("ream", _LATCH_REAM),
        "depth": (
            limits(PIN_HOLE_DEPTH, _P["PinHoleDepth"], PIN_HOLE_DEPTH_BAND, unit=UNIT),
            ((_GEOM, "PIN_HOLE_DEPTH"), "PIN_HOLE_DEPTH_BAND", (_SELF, "SECTION_KEEP")),
        ),
        "depth_nominal": (PIN_HOLE_DEPTH, ((_GEOM, "PIN_HOLE_DEPTH"),)),
        "depth_printed": ("MIN", ((_SELF, "SECTION_KEEP"), "PIN_HOLE_DEPTH_BAND")),
        "height": (
            limits(PIN_HOLE_Z, _P["PinHoleZ"], unit=UNIT),
            ((_GEOM, "PIN_HOLE_Z"), (_GEOM, "UNIT"), (_SELF, "END_KEEP")),
        ),
        "height_nominal": (PIN_HOLE_Z, ((_GEOM, "PIN_HOLE_Z"),)),
        "height_from": ("front_face", ((_SELF, "END_KEEP"),)),
        "offset_from_top": (
            limits(END_HALF_WIDTH, _P["PinHoleZ"], unit=UNIT),
            ((_GEOM, "END_HALF_WIDTH"), (_GEOM, "UNIT"), (_SELF, "PIN_HOLE_Y_TEXT_XY")),
        ),
        "offset_from_top_nominal": (END_HALF_WIDTH, ((_GEOM, "END_HALF_WIDTH"),)),
        "diametral_interference": (
            list(LATCH_PIN_PRESS_INTERFERENCE), ("LATCH_PIN_PRESS_INTERFERENCE",)
        ),
        "mate": (LATCH_PIN_NUMBER, ("LATCH_PIN_NUMBER",)),
        "callout": (PIN_HOLE_CALLOUT, ((_NOTES, "PIN_HOLE_CALLOUT"),)),
    },
    precision={
        "dia": _P["PinHoleDia"],
        "depth": _P["PinHoleDepth"],
        "height": _P["PinHoleZ"],
        "offset_from_top": _P["PinHoleZ"],
    },
)
# The 2X dowel holes: Ø.1240 2X REAM THRU, no printed band (FRONT_KEEP
# "LocatorDia1"), BASIC sites (LocatorX1, LocatorY1, LocatorY2) under ⌖ Ø.004
# A|B|C.  Note 2: match-drilled with MHA-PD-19 and reamed at assembly
# (MHA-PD-00); this traveler does not make them.  "dia" and the
# interference are the spec's ANALYSIS numbers, not printed limits.
_LOCATOR_SOURCES = ((_GEOM, "LOCATOR_SITES_MM"), "BASIC_REDUCER_DIMENSIONS")
requirement(
    "dowel_holes",
    kind="assembly_hole",
    faces=tuple(
        CylinderFace(LOCATOR_HOLE_DIA_MM, contains_x_mm=x, contains_y_mm=y)
        for x, y in LOCATOR_SITES_MM
    ),
    requirements=("dia",),
    fields={
        "count": (len(LOCATOR_SITES_MM), _LOCATOR_SOURCES),
        "axis": ([0.0, 0.0, -1.0], (_FRAME,)),
        "station_basic": (LOCATOR_SITES_MM[0][0], _LOCATOR_SOURCES),
        "offset_basic": (abs(LOCATOR_SITES_MM[0][1]), _LOCATOR_SOURCES),
        "dia": (
            list(LOCATOR_HOLE_REAMED_LIMITS_MM),
            ((_GEOM, "LOCATOR_HOLE_REAMED_LIMITS_MM"), (_SELF, "FRONT_KEEP")),
        ),
        "dia_ref": (LOCATOR_HOLE_DIA_MM, ((_GEOM, "LOCATOR_HOLE_DIA_MM"),)),
        "thru": (True, ((_NOTES, "LOCATOR_CALLOUT_TEXT"),)),
        "position_dia_max": (GEOMETRIC_TOLERANCES_MM["position"], ("GEOMETRIC_CONTROLS",)),
        "position_datums": ("A|B|C", ("GEOMETRIC_CONTROLS",)),
        "diametral_interference": (
            list(LOCATOR_PRESS_INTERFERENCE), ("LOCATOR_PRESS_INTERFERENCE",)
        ),
        "made_at": ("assembly", ((_NOTES, "NOTES"),)),
        "made_with": ("MHA-PD-19", ((_NOTES, "NOTES"),)),
        "callout": (LOCATOR_CALLOUT_TEXT, ((_NOTES, "LOCATOR_CALLOUT_TEXT"),)),
        "note": (NOTES[1], ((_NOTES, "NOTES"),)),
    },
    precision={
        "dia": _P["LocatorDia1"],
        "station_basic": _P["LocatorX1"],
        "offset_basic": _P["LocatorY1"],
    },
)
# The 2X 8-32 UNC plate taps, Ø.136 THRU ALL (the native tap callout): spotted
# through MHA-PD-19's screw holes, drilled and tapped at assembly
# (PLATE_TAP_QUALIFIER); their stations print as references.
_TAP_SOURCES = ((_GEOM, "PLATE_TAP_SPEC"), (_SELF, "TAP_CALLOUTS"))
_TAP_STATIONS = ((_GEOM, "PLATE_TAP_STATIONS"), (_SELF, "TAP_STATION_REFERENCES"))
requirement(
    "plate_taps",
    kind="assembly_hole",
    faces=tuple(CylinderFace(_PLATE_TAP_DRILL, contains_x_mm=x) for x in PLATE_TAP_STATIONS),
    requirements=("thread", "dia"),
    fields={
        "count": (len(PLATE_TAP_STATIONS), ((_GEOM, "PLATE_TAP_STATIONS"),)),
        "axis": ([0.0, 0.0, -1.0], (_FRAME,)),
        "thread": (f"{PLATE_TAP_SPEC.size} UNC-2B", _TAP_SOURCES),
        "dia": (
            drilled_limits(_PLATE_TAP_DRILL, _PLATE_TAP_PLACES, unit=UNIT),
            (*_TAP_SOURCES, ("_hole_spec", "blind_cut_dia_mm"), (_SELF, "_PLATE_TAP_PLACES")),
        ),
        "nominal_dia": (_PLATE_TAP_DRILL, (("_hole_spec", "blind_cut_dia_mm"),)),
        "thru": (True, _TAP_SOURCES),
        "station_1_ref": (PLATE_TAP_STATIONS[0], _TAP_STATIONS),
        "station_2_ref": (PLATE_TAP_STATIONS[1], _TAP_STATIONS),
        "made_at": ("assembly", ((_NOTES, "PLATE_TAP_QUALIFIER"),)),
        "made_with": ("MHA-PD-19", ((_NOTES, "PLATE_TAP_QUALIFIER"),)),
        "qualifier": (PLATE_TAP_QUALIFIER, ((_NOTES, "PLATE_TAP_QUALIFIER"),)),
    },
    precision={
        "dia": _PLATE_TAP_PLACES,
        "station_1_ref": _P["PlateTapStation1"],
        "station_2_ref": _P["PlateTapStation2"],
    },
)


_PRECISION_FOLLOWS_DOC = -2  # swDimensionPrecisionSettings_e.swPrecisionFollowsDocumentSetting
_DETAILING_LINEAR_DIM_PRECISION = 24  # swUserPreferenceIntegerValue_e.swDetailingLinearDimPrecision
_DETAILING_LINEAR_DIMENSION = 206  # swUserPreferenceOption_e.swDetailingLinearDimension
# swUserPreferenceIntegerValue_e.swDetailingSectionViewLineStyleDisplay (542)
# and swDetailingSectionViewLineStyleDisplay_StandardWithConnector (0).
_SECTION_LINE_STYLE_DISPLAY = 542
_SECTION_LINE_STYLE_CONNECTED = 0
# swUserPreferenceIntegerValue_e.swLineFontSectionLineThickness (61) ->
# swLineWeights_e.swLW_THICK2 (3, ASME Y14.2M bold cutting-plane weight) and
# swUserPreferenceIntegerValue_e.swLineFontSectionLineStyle (62) ->
# swLineStyles_e.swLineHIDDEN (1, ASME Y14.2-2014 Sec. 3.5 equal-length thick
# dashes so B-B marches unmistakably across the arm without phantom dead zones).
_SECTION_LINE_THICKNESS_PREF = 61
_SECTION_LINE_THICKNESS_THICK2 = 3
_SECTION_LINE_STYLE_PREF = 62
_SECTION_LINE_STYLE_HIDDEN = 1
# swUserPreferenceToggle_e.swDetailingScaleWithSectionTextHeight (311) and
# swUserPreferenceDoubleValue_e.swDetailingSectionArrowLength (29): keep a bold
# 14 mm L-bend arrow (8 mm shaft + default 6 mm filled head; 6 mm length had
# swallowed the shaft into a bare triangle and lifted A onto .55's extension
# line) so A-A, B-B and D-D read unmistakably attached to their cutting planes
# while B-B's bottom letter B stands ~2.4 mm clear RIGHT of PlateTapStation2's
# extension line (15 mm right of the cutting plane) and A-A's right letter A
# stands ~3 mm clear BELOW .55's lower extension line.
_SECTION_SCALE_WITH_TEXT_HEIGHT = 311
_SECTION_ARROW_LENGTH_PREF = 29
_SECTION_ARROW_LENGTH_M = 0.014
# Section B-B cutting-plane half-span about FRONT_CENTER[1]: 57.15 mm total
# (6.5 mm past the arm edges at locator_x), keeping top B clear of LocatorDia1's
# leader and bottom B clear above (1.0526).
_LOCATOR_SECTION_HALF_SPAN_M = 0.028575


def _configure_section_cutting_lines(drawing_model: Any) -> None:
    """Connect every section cutting plane arrow-to-arrow with ASME Y14.2M bold
    equal-length dashes and size its arrows to clear the adjacent (1.6431)
    witness line (rules 9 and 14)."""
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    for pref, value, label in (
        (
            _SECTION_LINE_STYLE_DISPLAY,
            _SECTION_LINE_STYLE_CONNECTED,
            "connected section cutting lines",
        ),
        (
            _SECTION_LINE_THICKNESS_PREF,
            _SECTION_LINE_THICKNESS_THICK2,
            "section cutting-line thickness",
        ),
        (
            _SECTION_LINE_STYLE_PREF,
            _SECTION_LINE_STYLE_HIDDEN,
            "section cutting-line dash style",
        ),
    ):
        if not extension.SetUserPreferenceInteger(pref, 0, value):
            raise RuntimeError(f"failed to set {label}")
        if int(extension.GetUserPreferenceInteger(pref, 0)) != value:
            raise RuntimeError(f"{label} did not persist")
    if not extension.SetUserPreferenceToggle(_SECTION_SCALE_WITH_TEXT_HEIGHT, 0, False):
        raise RuntimeError("failed to disable section arrow text-height scaling")
    if bool(extension.GetUserPreferenceToggle(_SECTION_SCALE_WITH_TEXT_HEIGHT, 0)):
        raise RuntimeError("section arrow text-height scaling did not persist")
    if not extension.SetUserPreferenceDouble(
        _SECTION_ARROW_LENGTH_PREF, 0, _SECTION_ARROW_LENGTH_M
    ):
        raise RuntimeError("failed to set section arrow length")
    actual_length = float(extension.GetUserPreferenceDouble(_SECTION_ARROW_LENGTH_PREF, 0))
    if not math.isclose(actual_length, _SECTION_ARROW_LENGTH_M, abs_tol=1e-9):
        raise RuntimeError(
            f"section arrow length did not persist: {actual_length!r} != {_SECTION_ARROW_LENGTH_M!r}"
        )


def _assert_sheet_linear_precision(
    adapter: Any, dimension: Any, *, expected_places: int, label: str
) -> None:
    """Verify a sheet-added controlling linear dimension prints at the inch
    document's detailing linear-dimension precision without mutating precision
    at render time."""
    display = _early_bound(dimension, "IDisplayDimension")
    places = int(display.GetPrimaryPrecision2())
    if places == _PRECISION_FOLLOWS_DOC:
        extension = _early_bound(adapter.currentModel.Extension, "IModelDocExtension")
        places = int(
            extension.GetUserPreferenceInteger(
                _DETAILING_LINEAR_DIM_PRECISION, _DETAILING_LINEAR_DIMENSION
            )
        )
    if places != expected_places:
        raise RuntimeError(f"{label} prints {places} decimal places, not {expected_places}")


def _end_half_width_dimension(adapter: Any, front: Any) -> None:
    """Controlling vertical dimension (.28) locating the top corner of the .55
    right end face from the datum B-C axis (datum B pivot bore centre)."""
    label = "end face top from datum B"
    edges = scan_view_edges(front, label="front view outline")
    pivot_rim = edges.circle_at(
        (0.0, 0.0, SPOT_FACE_FLOOR_FROM_FRONT),
        PIVOT_BORE_DIA / 2.0,
        axis=(0.0, 0.0, 1.0),
        label="datum B pivot bore rim",
    ).edge
    top_corner_mm = (TIP_STATION, END_HALF_WIDTH, THICKNESS)
    top_corner = edges.exact_vertex_at(top_corner_mm, label="end face top corner")
    pivot_xy, top_corner_xy = model_points_in_view(
        adapter,
        front,
        (
            (0.0, 0.0, SPOT_FACE_FLOOR_FROM_FRONT / 1000.0),
            tuple(coord / 1000.0 for coord in top_corner_mm),
        ),
        label=label,
    )
    dimension = add_edge_dimension(
        adapter,
        front,
        p0=pivot_xy,
        p1=top_corner_xy,
        text_xy=END_HALF_WIDTH_TEXT_XY,
        label=label,
        orientation="vertical",
        entities=(pivot_rim, top_corner),
        entity_types=("EDGE", "VERTEX"),
    )
    set_arc_endpoints_to_center(adapter, dimension, label=label)
    assert_dimension_measures(
        adapter,
        dimension,
        expected_mm=END_HALF_WIDTH,
        label=label,
        entities=(pivot_rim, top_corner),
        entity_types=("EDGE", "VERTEX"),
    )
    _assert_sheet_linear_precision(
        adapter,
        dimension,
        expected_places=DRAWING_PRECISION_BY_NAME["EndWidth"],
        label=label,
    )


def _latch_pin_vertical_location(adapter: Any, end: Any) -> None:
    """Controlling vertical dimension (.28) locating the Ø.1240 latch-pin hole
    from the top edge of the .55 square end face on the right side view."""
    label = "latch-pin hole from end face top"
    edges = scan_view_edges(end, label="end view outline")
    hole_center_mm = (TIP_STATION, 0.0, PIN_HOLE_Z)
    hole_rim = edges.circle_at(
        hole_center_mm,
        PIN_HOLE_DIA / 2.0,
        axis=(1.0, 0.0, 0.0),
        label="latch-pin hole rim",
    ).edge
    top_mid_mm = (TIP_STATION, END_HALF_WIDTH, THICKNESS / 2.0)
    top_edge = edges.exact_line_through(top_mid_mm, label="end face top edge").edge
    hole_xy, top_edge_xy = model_points_in_view(
        adapter,
        end,
        (
            tuple(coord / 1000.0 for coord in hole_center_mm),
            tuple(coord / 1000.0 for coord in top_mid_mm),
        ),
        label=label,
    )
    dimension = add_edge_dimension(
        adapter,
        end,
        p0=hole_xy,
        p1=top_edge_xy,
        text_xy=PIN_HOLE_Y_TEXT_XY,
        label=label,
        orientation="vertical",
        entities=(hole_rim, top_edge),
        entity_types=("EDGE", "EDGE"),
    )
    set_arc_endpoints_to_center(adapter, dimension, label=label)
    assert_dimension_measures(
        adapter,
        dimension,
        expected_mm=END_HALF_WIDTH,
        label=label,
        entities=(hole_rim, top_edge),
        entity_types=("EDGE", "EDGE"),
    )
    _assert_sheet_linear_precision(
        adapter,
        dimension,
        expected_places=DRAWING_PRECISION_BY_NAME["PinHoleZ"],
        label=label,
    )


def _overall_reference(adapter: Any, front: Any) -> None:
    overall = add_edge_dimension(
        adapter,
        front,
        p0=OVERALL_PICKS[0],
        p1=OVERALL_PICKS[1],
        text_xy=OVERALL_TEXT_XY,
        label="overall length reference",
        orientation="horizontal",
    )
    set_arc_endpoints_to_max(adapter, overall, label="overall length reference")
    display = _early_bound(overall, "IDisplayDimension")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    measured_mm = abs(float(dimension.SystemValue) * 1000.0)
    if abs(measured_mm - OVERALL_LENGTH) > 1e-5:
        raise RuntimeError(
            f"overall length reference measured {measured_mm:g}, "
            f"expected {OVERALL_LENGTH:g} mm"
        )
    set_reference_dimension(
        adapter, display.GetAnnotation(), label="overall length reference"
    )
    display.SetPrecision3(DRAWING_REFERENCE_PRECISION, -1, -1, -1)
    if int(display.GetPrimaryPrecision2()) != DRAWING_REFERENCE_PRECISION:
        raise RuntimeError("overall length reference precision did not persist")


def _rear_rim(view: Any, *, radius_mm: float, station_mm: float, label: str, offset_mm: float = 0.0) -> Any:
    """The tap-drill rim nearest the rear face, by radius and station.

    Looking down a through hole both drill rims project to one circle; the
    rear one (largest z) is the one the viewer sees at the mouth's foot.
    """
    rims: list[tuple[float, Any]] = []
    nearest_miss = float("inf")
    for raw_edge in visible_view_entities(view, 1, label=f"{label} rims"):
        edge = _early_bound(raw_edge, "IEdge")
        curve = edge.GetCurve()
        if curve is None:
            continue
        curve = _early_bound(curve, "ICurve")
        if not curve.IsCircle():
            continue
        raw_params = curve.CircleParams
        if raw_params is None:
            raise RuntimeError(f"{label}: native circle parameters are NULL")
        params = tuple(float(value) * 1000.0 for value in raw_params)
        if len(params) != 7 or not all(map(math.isfinite, params)):
            raise RuntimeError(f"{label}: native circle parameters are not seven finite values")
        miss = abs(params[6] - radius_mm) + abs(params[0] - station_mm) + abs(params[1] - offset_mm)
        nearest_miss = min(nearest_miss, miss)
        if miss <= 0.02:
            rims.append((params[2], edge))
    if not rims:
        raise RuntimeError(
            f"{label}: no drill rim R{radius_mm:.3f} at x {station_mm:.3f}; "
            f"nearest circle misses by {nearest_miss:.3f} mm"
        )
    return max(rims, key=lambda item: item[0])[1]


def _rim_point(
    adapter: Any, view: Any, *, station_mm: float, radius_mm: float,
    bearing_deg: float, label: str, offset_mm: float = 0.0,
) -> tuple[float, float]:
    """Sheet point on a bore's rear rim at a model bearing."""
    angle = math.radians(bearing_deg)
    return model_point_in_view(
        adapter, view,
        (
            (station_mm + radius_mm * math.cos(angle)) / 1000.0,
            (offset_mm + radius_mm * math.sin(angle)) / 1000.0,
            THICKNESS / 1000.0,
        ),
        label=label,
    )


def _wall_point(
    adapter: Any, view: Any, *, x_mm: float, z_mm: float, label: str
) -> tuple[float, float]:
    """Sheet point on a centreline hole's wall in section A-A."""
    return model_point_in_view(
        adapter, view, (x_mm / 1000.0, 0.0, z_mm / 1000.0), label=label
    )


# The dowel group's position frame stands in section B-B, which cuts both
# sockets on their axes, right of the socket mouths on its socket's side of
# the arm's centre (machinist review: in the front view frames sat inside
# the silhouette).  Its leader enters its socket's mouth and lands on the
# wall nearer the centre 1 mm in, as the stud's frames do in section A-A.
# Each socket keeps a placement (``project_part_pmi`` projects every
# control); the second's frame is hidden (``_one_frame_per_dowel_group``).
_LOCATOR_MOUTH_X = LOCATOR_SECTION_CENTER[0] + THICKNESS / 2.0 * _S / 1000.0
# 4.5 mm (was 6): the 3/8 arm's wider section B-B (#2019) keeps the frames
# inside the right border.
_LOCATOR_FRAME_GAP = 0.0045
_LOCATOR_FRAME_RISE = 0.0025
_FRAME_HALF_HEIGHT = 0.00345


def _locator_frame_xy(offset_mm: float) -> tuple[float, float]:
    """Top-left of a socket's position frame in section B-B."""
    side = math.copysign(1.0, offset_mm)
    centre_y = (
        LOCATOR_SECTION_CENTER[1] + offset_mm * _S / 1000.0 + side * _LOCATOR_FRAME_RISE
    )
    return (_LOCATOR_MOUTH_X + _LOCATOR_FRAME_GAP, centre_y + _FRAME_HALF_HEIGHT)


def tap_callout_definitions(definitions: dict[int, str], qualifier: str) -> dict[int, str]:
    """Drop the title-block thread class from the thread compartment and put
    the qualifier line under it; every other compartment and every
    associative Hole Wizard variable stays."""
    if set(definitions) != {5, 6, 7, 8}:
        raise RuntimeError(f"unexpected tap callout parts: {definitions!r}")
    thread_parts = [
        part for part, text in definitions.items() if "<hw-threadclass>" in text.lower()
    ]
    if len(thread_parts) != 1:
        raise RuntimeError(
            f"tap thread line is not in one callout part: {definitions!r}"
        )
    part = thread_parts[0]
    without_class = re.sub(
        r"\s*(?:-\s*)?<hw-threadclass>\s*", " ", definitions[part], flags=re.IGNORECASE
    )
    without_class = re.sub(r" {2,}", " ", without_class).rstrip()
    updated = dict(definitions)
    updated[part] = f"{without_class}\n{qualifier}"
    return updated


def _set_tap_callout_text(display: Any, qualifier: str, *, label: str) -> None:
    """Write the callout's definitions; IDisplayDimension::SetText is void,
    so the definitions read back (parts 5-8) and the resolved text (parts
    1-4) ending in the qualifier prove it took."""
    native = _early_bound(display, "IDisplayDimension")
    definitions = {part: str(native.GetText(part) or "") for part in (5, 6, 7, 8)}
    updated = tap_callout_definitions(definitions, qualifier)
    for definition_part, writable_part in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition_part] != definitions[definition_part]:
            native.SetText(writable_part, updated[definition_part])
    persisted = {part: str(native.GetText(part) or "") for part in (5, 6, 7, 8)}
    resolved = {part: str(native.GetText(part) or "") for part in (1, 2, 3, 4)}
    if persisted != updated or not any(
        text.rstrip().endswith(qualifier) for text in resolved.values()
    ):
        raise RuntimeError(
            f"{label} callout text did not persist: "
            f"definitions={persisted!r}, resolved={resolved!r}"
        )


def _reference_dimensions(
    adapter: Any, annotations: list[Any], names: tuple[str, ...]
) -> None:
    """Print the plate-tap stations and the flank angle in parentheses, as
    references: the taps are transferred from MHA-PD-19's holes, so the
    stations control nothing, and the outline's rows govern the flank.  No
    diameter glyph (``set_reference_dimension``)."""
    found = set()
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name in names:
            set_reference_dimension(adapter, annotation, label=name)
            found.add(name)
    missing = set(names) - found
    if missing:
        raise RuntimeError(f"references never reached the sheet: {sorted(missing)}")


@_telemetry.traced("drawing.transgear_arm.dowel_group_frame")
def _one_frame_per_dowel_group(adapter: Any, frames: dict[str, Any]) -> None:
    """One frame for the 2X dowel group (``dowel_group_frames``): the other
    sockets' identical frames are hidden on the sheet
    (``IAnnotation::Visible`` = swAnnotationHidden, drawing-local), and the
    shown frame carries the count above it
    (``IGtol::SetText(swGTolTextCalloutAbove)``).  After a rebuild each is
    read back: hidden frames hidden, the shown frame visible with its count;
    anything else fails the build."""
    shown_key, hidden_keys, count = dowel_group_frames()
    hidden = {key: _early_bound(frames[key], "IAnnotation") for key in hidden_keys}
    for annotation in hidden.values():
        annotation.Visible = _ANNOTATION_HIDDEN
    shown = _early_bound(frames[shown_key], "IAnnotation")
    gtol = _early_bound(shown.GetSpecificAnnotation(), "IGtol")
    if not gtol.SetText(_GTOL_CALLOUT_ABOVE, count):
        raise RuntimeError(f"{shown_key}: the dowel group's {count} was refused")
    rebuild_drawing(adapter, label="dowel group frame")
    for key, annotation in hidden.items():
        if int(annotation.Visible) != _ANNOTATION_HIDDEN:
            raise RuntimeError(f"{key}: the repeated dowel frame did not stay hidden")
    above = str(gtol.GetText(_GTOL_CALLOUT_ABOVE) or "")
    if int(shown.Visible) != _ANNOTATION_VISIBLE or above != count:
        raise RuntimeError(
            f"{shown_key}: the dowel group's frame reads visible={shown.Visible!r}, "
            f"above={above!r}, not {count!r}"
        )
    _telemetry.info(f"dowel group: {shown_key} prints {count}; hidden {sorted(hidden)}")


def _set_stock_text(adapter: Any, annotations: list[Any]) -> None:
    """Print the thickness as the stock's: "3/8 (.3750) GROUND STOCK REF".

    The arm is cut from 3/8 ground flat stock with its faces as supplied, so
    the stock's tolerance governs the thickness, not the .XX row.  Prefix and
    suffix, not a whole-text override: the value between them stays the
    model's dimension at its model-owned places, and the parentheses mark it
    as reference. The text stands off its
    dimension line on a leader (``STOCK_TEXT_XY``), clear of both extension
    lines.
    """
    for annotation in annotations:
        if dimension_name(adapter, annotation) != "Depth":
            continue
        annotation = _early_bound(annotation, "IAnnotation")
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        dimension = _early_bound(display.GetDimension2(0), "IDimension")
        if abs(float(dimension.SystemValue) - THICKNESS / 1000.0) > 1e-9:
            raise RuntimeError(
                f"arm thickness {float(dimension.SystemValue)!r} m "
                f"is not the stock's {THICKNESS} mm"
            )
        display.SetText(1, STOCK_TEXT_PREFIX)  # swDimensionTextPrefix
        display.SetText(2, STOCK_TEXT_SUFFIX)  # swDimensionTextSuffix
        readback = (str(display.GetText(1) or ""), str(display.GetText(2) or ""))
        if readback != (STOCK_TEXT_PREFIX, STOCK_TEXT_SUFFIX):
            raise RuntimeError(f"arm stock text did not persist: {readback!r}")
        offset_dimension_text(adapter, [annotation], {"Depth": STOCK_TEXT_XY})
        return
    raise RuntimeError("arm end view has no Depth dimension to label")


_ARROWS_OUTSIDE = 1  # swDimensionArrowsSide_e.swDimArrowsOutside


def _end_radius_to_arc(adapter: Any, annotations: list[Any]) -> None:
    """R.49's leader runs from its text to the end round and stops there.

    Machinist review r3 (clarity): left to the document's style, its line
    ran on to the pivot centre and met the Ø.1935 bore's diameter leader
    there.  Arrow outside, no solid leader (draw_dt_crank_handle's radius
    style), so it never reaches the bore.
    """
    for annotation in annotations:
        if dimension_name(adapter, annotation) != "PivotEndR":
            continue
        display = _early_bound(
            _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(), "IDisplayDimension"
        )
        display.ArcExtensionLineOrOppositeSide = False
        display.ArrowSide = _ARROWS_OUTSIDE
        display.SolidLeader = False
        if (
            bool(display.Diametric)
            or bool(display.ArcExtensionLineOrOppositeSide)
            or int(display.ArrowSide) != _ARROWS_OUTSIDE
            or bool(display.SolidLeader)
        ):
            raise RuntimeError("PivotEndR kept its leader to the pivot centre")
        return
    raise RuntimeError("arm plan view has no PivotEndR dimension to style")


@_telemetry.traced("drawing.transgear_arm.pin_bore_section")
def _pin_bore_section(adapter: Any, plan: Any) -> Any:
    """Section D-D on its own sheet: the arm cut across the pin bore's axis
    in that sheet's plan, cut faces only, at the sheet's 2:1, looking toward
    the pivot; its cut face centres on ``PIN_SECTION_CENTER``."""
    pin_x = _front_x(PIN_STATION)
    half = edge_half_width(PIN_STATION)
    section = create_section_view(
        adapter, plan,
        line_start=(pin_x, _front_y(half) + SECTION_LINE_OVERRUN),
        # Further out below: there the arm's lower edge falls toward the
        # pivot, under the letter left of the arrow (run 20261027T201320296Z:
        # it crossed the D at 5 mm).
        line_end=(pin_x, _front_y(-half) - _PIN_SECTION_LOWER_OVERRUN),
        view_xy=PIN_SECTION_CENTER, section_label=PIN_SECTION_LABEL,
        scale=VIEW_SCALE, label="pin bore section",
    )
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    # R2026x declares SetDisplayOnlySurfaceCut as a void setter; only its
    # dedicated bool getter may be truth-tested.
    cut.SetDisplayOnlySurfaceCut(True)
    rebuild_drawing(adapter, label="section D-D cut face")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if not bool(cut.GetDisplayOnlySurfaceCut()) or ratio != tuple(
        float(value) for value in VIEW_SCALE
    ):
        raise RuntimeError(f"section D-D is not a {VIEW_SCALE!r} cut-face section: {ratio!r}")
    for attempt in range(4):
        native.UpdateViewDisplayGeometry()
        rear, front_face = model_points_in_view(
            adapter, section,
            tuple((PIN_STATION / 1000.0, 0.0, z / 1000.0) for z in (THICKNESS, 0.0)),
            label=f"section D-D cut face, pass {attempt}",
            names=("rear face", "face A"),
        )
        centre = ((rear[0] + front_face[0]) / 2.0, front_face[1])
        miss = (PIN_SECTION_CENTER[0] - centre[0], PIN_SECTION_CENTER[1] - centre[1])
        if math.hypot(*miss) <= 1e-4:
            break
        position = tuple(float(value) for value in native.Position)
        if not native.SetViewPosition(
            double_array([position[0] + miss[0], position[1] + miss[1]]), False
        ):
            raise RuntimeError("failed to re-centre section D-D")
        rebuild_drawing(adapter, label="section D-D re-centred")
    else:
        raise RuntimeError(f"section D-D cut face centred at {centre!r}, not {PIN_SECTION_CENTER!r}")
    # Looking toward the pivot, the rear face reads left of face A, where
    # PIN_SECTION_KEEP stands the mouth's leg.
    if not rear[0] < front_face[0]:
        raise RuntimeError(f"section D-D does not read rear-left: {rear!r}, {front_face!r}")
    return section


def _section_caption(view: Any, label: str) -> tuple[Any, str]:
    """A section's native caption note and its linked view-label fields."""
    captions = []
    for raw_note in _early_bound(view, "IView").GetNotes() or ():
        note = _early_bound(raw_note, "INote")
        linked_text = str(note.PropertyLinkedText or "")
        if all(token in linked_text for token in ("<VLNAME>", "<VLLABEL>")):
            captions.append((note, linked_text))
    if len(captions) != 1:
        raise RuntimeError(f"expected one native section {label} caption, found {len(captions)}")
    return captions[0]


@_telemetry.traced("drawing.transgear_arm.section_captions_without_scale")
def _section_captions_without_scale(adapter: Any, sections: dict[str, Any]) -> None:
    """Give each section's native caption its name and letters only (its
    scale is the sheet's), so A-A, B-B and D-D read alike; B-B stacks them
    (SECTION_CAPTION_TEXTS).  Line breaks read back as CR LF."""
    for label, view in sections.items():
        note, linked_text = _section_caption(view, label)
        if linked_text.replace("\r", "") != SECTION_CAPTION_TEXTS[label]:
            note.PropertyLinkedText = SECTION_CAPTION_TEXTS[label]
    rebuild_drawing(adapter, label="section captions without scale")
    for label, view in sections.items():
        if _section_caption(view, label)[1].replace("\r", "") != SECTION_CAPTION_TEXTS[label]:
            raise RuntimeError(f"section {label} caption without scale did not persist")


# Each section's caption hangs centred under its cut, its top this far below
# the cut face (round 4: SolidWorks left B-B's caption 17 mm under its view,
# pressed against section A-A's right end beside A-A's (.33), and A-A's
# caption down against the title block's top edge).  B-B's caption stacks its
# name over its letters, narrow enough to stand ~11 mm clear of A-A's end.
_SECTION_CAPTION_GAP_M = {"A-A": 0.004, "B-B": 0.004, "D-D": _PIN_CAPTION_GAP_M}
SECTION_CAPTION_TEXTS = {
    "A-A": SECTION_CAPTION_TEXT,
    "B-B": "<VLNAME>\n<VLLABEL>",
    "D-D": SECTION_CAPTION_TEXT,
}


def section_caption_targets() -> dict[str, tuple[int, tuple[float, float]]]:
    """Each section's sheet index and its caption's top-centre target."""
    halves = {
        "A-A": (0, SECTION_CENTER, THICKNESS / 2.0),
        "B-B": (0, LOCATOR_SECTION_CENTER, edge_half_width(LOCATOR_SITES_MM[0][0])),
        "D-D": (1, PIN_SECTION_CENTER, edge_half_width(PIN_STATION)),
    }
    return {
        label: (
            sheet,
            (centre[0], centre[1] - half_mm * _S / 1000.0 - _SECTION_CAPTION_GAP_M[label]),
        )
        for label, (sheet, centre, half_mm) in halves.items()
    }


@_telemetry.traced("drawing.transgear_arm.section_caption_settled", label_param="label")
def _section_caption_settled(adapter: Any, section: Any, *, label: str) -> None:
    """After finalize_drawing's last sheet-scale reset and rebuild: hang a
    section's caption, centred, under its cut face (bounded measured moves,
    then one final check of the resolved extent), inside the sheet, with its
    linked name line. ``INote.GetText`` reads the linked fields blank even
    here (run 20261027T215106763Z: ' \\r\\n '), so the resolved text is
    evidenced by its extent: at least one line tall."""
    sheet, target = section_caption_targets()[label]
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateSheet(SHEET_NAMES[sheet]):
        raise RuntimeError(f"cannot activate section {label}'s sheet")
    note, linked_text = _section_caption(section, label)

    def miss() -> tuple[tuple[float, ...], tuple[float, float]]:
        extent = tuple(float(value) for value in note.GetExtent())
        return extent, (target[0] - (extent[0] + extent[3]) / 2.0, target[1] - extent[4])

    for move in range(_CAPTION_MOVES):
        extent, error = miss()
        _telemetry.info(f"section {label} caption move {move}: extent {extent}, off {error}")
        if max(map(abs, error)) < _CAPTION_SETTLE_M:
            break
        move_annotation(adapter, note.GetAnnotation(), *error, label=f"section {label} caption")
    extent, error = miss()
    if max(map(abs, error)) >= _CAPTION_SETTLE_M:
        raise RuntimeError(f"section {label} caption stands at {extent}, its top centre asked at {target}")
    require_inside(f"section {label} caption", (extent[0], extent[1], extent[3], extent[4]), sheet_region(adapter))
    if str(note.PropertyLinkedText or "") != linked_text or extent[4] - extent[1] < _CAPTION_ONE_LINE_MIN_M:
        raise RuntimeError(f"section {label} caption {linked_text!r} resolved to {extent}")
    _telemetry.info(f"section {label} caption at {extent}")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open transgear-arm source", adapter.open_model(str(SOURCE)))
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
        adapter, property_view=PART_STEM, scale=SHEET_SCALE, layout=SPEC.layout,
        unit=part_drawing_unit(PART_STEM),
    )
    create_blank_drawing_sheets(adapter, SHEET_NAMES, label="transgear arm package")
    ddoc = _early_bound(drawing_model, "IDrawingDoc")
    if not ddoc.ActivateSheet(SHEET_NAMES[0]):
        raise RuntimeError("cannot activate the arm sheet")
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Transgear Arm Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "transgear arm; machined steel bar",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    # Configure connected cutting-plane lines and 6 mm section arrows BEFORE
    # the first place_view: SolidWorks snapshots view section-line display style
    # when the parent view is placed (views placed before 542 = 0 rendered
    # disconnected arrow stubs on A-A and B-B, while Sheet 2's D-D placed after
    # rendered whole).
    _configure_section_cutting_lines(drawing_model)

    # Explicit per-view scale: a view placed without one can silently
    # auto-scale, which shifts every coordinate-based pick on it.
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    section = create_section_view(
        adapter,
        front,
        line_start=SECTION_LINE[0],
        line_end=SECTION_LINE[1],
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="arm centreline section",
    )
    locator_x = _front_x(LOCATOR_SITES_MM[0][0])
    locator_section = create_section_view(
        adapter, front,
        line_start=(locator_x, FRONT_CENTER[1] - _LOCATOR_SECTION_HALF_SPAN_M),
        line_end=(locator_x, FRONT_CENTER[1] + _LOCATOR_SECTION_HALF_SPAN_M),
        view_xy=LOCATOR_SECTION_CENTER, section_label="B", scale=VIEW_SCALE,
        label="matched locating sockets transverse section",
    )
    end = place_view(adapter, str(SOURCE), "*Right", *END_CENTER, scale=VIEW_SCALE)
    for view in (front, section, locator_section, end):
        set_hidden_lines_removed(adapter, view)

    annotations = [
        *hidden_sketches.curate_view_dimensions(
            adapter,
            front,
            keep=FRONT_KEEP,
            view_label="front",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
        *hidden_sketches.curate_view_dimensions(
            adapter,
            section,
            keep=SECTION_KEEP,
            view_label="section A-A",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
        *hidden_sketches.curate_view_dimensions(
            adapter,
            end,
            keep=END_KEEP,
            view_label="end",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
    ]
    # Decimal places and the explicit bands are authored on the part; the
    # sheet only proves the import kept them.
    assert_imported_precision(adapter, annotations, ARM_SHEET_PRECISION)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    _reference_dimensions(adapter, annotations, LINEAR_REFERENCES)
    _set_stock_text(adapter, annotations)
    _end_radius_to_arc(adapter, annotations)
    offset_dimension_text(adapter, annotations, {"FloorDepth": FLOOR_TEXT_XY})
    # Model-owned circular zones and actual feature datums. BASIC stations
    # are imported from the part; no drawing-only coordinate tolerances, and
    # no projected zone (delegated ruling 2026-11-07, rule 26).
    bore_dia = {
        datum.letter: datum.face.diameter_mm
        for datum in PART_DATUMS if datum.letter != "A"
    }
    pin_r = bore_dia["C"] / 2.0
    placements = {
        # Between the counterbore's callout and the stud's frames.
        "datum:A": PmiDrawingPlacement(
            section, (_front_x(56.0), SECTION_CENTER[1] + 0.018),
            attachment_xy=model_point_in_view(
                adapter, section, (0.056, 0.0, 0.0), label="arm front datum",
            ),
        ),
        # Datum tags on a bore are picked by a SHEET POINT on the rim
        # (solidworks-drawing-layout-tuning.md section h): an edge-object
        # pick leaves the tag at its default drop beside the bore, and run 5
        # read datum B 35.5 mm from its request.  The point is projected
        # from the rim's model position, on the bearing toward the tag.
        "datum:B": PmiDrawingPlacement(
            front, (_front_x(0.0) - 0.024, FRONT_CENTER[1] + 0.020),
            attachment_xy=_rim_point(
                adapter, front, station_mm=0.0, radius_mm=bore_dia["B"] / 2.0,
                bearing_deg=135.0, label="datum B pivot bore rim",
            ),
        ),
        "datum:C": PmiDrawingPlacement(
            front, DATUM_C_XY,
            attachment_xy=_rim_point(
                adapter, front, station_mm=PIN_STATION, radius_mm=bore_dia["C"] / 2.0,
                bearing_deg=55.0, label="datum C pin bore rim",
            ),
        ),
        # The stud's two frames stand stacked in section A-A right of its
        # bore, the locating holes' callout filling the front view's band
        # above the arm.  Both leaders enter the bore's mouth from the right
        # and land on its far wall, the upper frame's higher, so they never
        # cross.
        "feed_stud_position": PmiDrawingPlacement(
            section, (_STUD_FRAME_X, SECTION_CENTER[1] + 0.028),
            attachment_xy=_wall_point(
                adapter, section, x_mm=PIN_STATION - pin_r, z_mm=1.0,
                label="feed stud position pin bore wall",
            ),
        ),
        # Plain ⊥ Ø.001 to A over the bore, under the position frame.
        "feed_stud_perpendicularity": PmiDrawingPlacement(
            section, (_STUD_FRAME_X, SECTION_CENTER[1] + 0.0195),
            attachment_xy=_wall_point(
                adapter, section, x_mm=PIN_STATION - pin_r, z_mm=2.5,
                label="feed stud perpendicularity pin bore wall",
            ),
        ),
        **{
            f"arm_locator_{index}_position": PmiDrawingPlacement(
                locator_section, _locator_frame_xy(y),
                attachment_xy=model_point_in_view(
                    adapter, locator_section,
                    (
                        x / 1000.0,
                        (y - math.copysign(LOCATOR_HOLE_DIA_MM / 2.0, y)) / 1000.0,
                        (THICKNESS - 1.0) / 1000.0,
                    ),
                    label=f"arm locator {index} inner wall",
                ),
            ) for index, (x, y) in enumerate(LOCATOR_SITES_MM, 1)
        },
    }
    frames = project_part_pmi(
        adapter, placements=placements, datums=PART_DATUMS,
        controls=GEOMETRIC_CONTROLS, label="transgear arm locating frame",
    )
    _one_frame_per_dowel_group(adapter, frames)
    _end_half_width_dimension(adapter, front)
    _latch_pin_vertical_location(adapter, end)
    _overall_reference(adapter, front)
    for view, label in ((front, "front"), (end, "end")):
        if not auto_center_marks(adapter, view, holes=True, size=0.0025):
            raise RuntimeError(f"failed to add ASME centre marks to the {label} view")

    # Thread and tap drill ride the native callouts; the class is the title
    # block's; the last line says the taps are transferred from MHA-PD-19.
    for label, station, radius, callout_xy, qualifier in TAP_CALLOUTS:
        callout = add_native_hole_callout(
            adapter,
            front,
            edge=_rear_rim(front, radius_mm=radius, station_mm=station, label=label),
            callout_xy=callout_xy,
            label=label,
        )
        _set_tap_callout_text(callout, qualifier, label=label)
        set_hole_callout_precision(
            callout, {"hw-thrutapdrldia": _PLATE_TAP_PLACES}, label=label
        )

    # Sheet 2: the pin bore's rear mouth in section D-D, cut from a plan on
    # sheet 1's plan centre.
    if not ddoc.ActivateSheet(SHEET_NAMES[1]):
        raise RuntimeError("cannot activate the pin-bore section sheet")
    pin_plan = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    set_hidden_lines_removed(adapter, pin_plan)
    pin_section = _pin_bore_section(adapter, pin_plan)
    set_hidden_lines_removed(adapter, pin_section)
    mouth = hidden_sketches.curate_view_dimensions(
        adapter,
        pin_section,
        keep=PIN_SECTION_KEEP,
        view_label="section D-D",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    assert_imported_precision(adapter, mouth, PIN_SECTION_PRECISION)
    set_dimension_callouts(adapter, mouth, {"PinMouthChamfer": PIN_MOUTH_CALLOUT})
    offset_dimension_text(adapter, mouth, {"PinMouthChamfer": PIN_MOUTH_TEXT_XY})
    flank = hidden_sketches.curate_view_dimensions(
        adapter,
        pin_plan,
        keep=PIN_PLAN_KEEP,
        view_label="pin-bore section plan",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    assert_imported_precision(adapter, flank, PIN_PLAN_PRECISION)
    _reference_dimensions(adapter, flank, tuple(PIN_PLAN_KEEP))
    offset_dimension_text(adapter, flank, {"FlankAngle": FLANK_ANGLE_TEXT_XY})
    _section_captions_without_scale(
        adapter, {"A-A": section, "B-B": locator_section, "D-D": pin_section}
    )
    if not auto_center_marks(adapter, pin_plan, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME centre marks to the pin-bore section plan")
    iso = place_view(
        adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_VIEW_SCALE
    )
    set_hidden_lines_removed(adapter, iso)
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    # The fit notes the callouts link to, on sheet 2's open lower-left field
    # (round 1: on sheet 1 they ran through the lower border).
    ddoc.ActivateView("")
    if add_note(adapter, NOTES_TEXT, *NOTES_XY, height=NOTE_HEIGHT) is None:
        raise RuntimeError("failed to add the arm's fit notes")
    if not ddoc.ActivateSheet(SHEET_NAMES[0]):
        raise RuntimeError("cannot return to the arm sheet")

    artefacts = finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Transgear Arm Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        expected_sheet_names=SHEET_NAMES,
        sheet_layouts={name: SPEC.layout for name in SHEET_NAMES},
        sheet_scales={name: SHEET_SCALE for name in SHEET_NAMES},
        # SolidWorks pins its own "... Tapped Hole" note to each plan (sheet
        # 1's and sheet 2's: run 20261027T210532641Z removed 2) once a tap
        # carries a hole callout; the plate-tap callout already states the
        # thread and drill.
        redundant_note_substrings=("Tapped Hole",),
        expected_redundant_notes=len(TAP_CALLOUTS) * len(SHEET_NAMES),
        settled_checks=tuple(
            lambda view=view, label=label: _section_caption_settled(adapter, view, label=label)
            for label, view in (("A-A", section), ("B-B", locator_section), ("D-D", pin_section))
        ),
    )
    return artefacts


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

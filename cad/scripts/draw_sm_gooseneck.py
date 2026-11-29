r"""Create the curated machinist drawing for MHA-SM-01, the gooseneck tube.

The SLDPRT remains authoritative.  This recipe supplies the views, places the
part's marked dimensions and links the notes; sheet/template and export
behaviour lives in ``_drawing_common``.

The gooseneck is a 1/2 in 4130-N tube bent R3.0 on a simple form, both ends
sawn and faced after the bend (owner rulings 2026-10-27, #1951; 2026-11-08
(Pedro), #2315; 2026-11-14 (Pedro), #2401).  The end plug bonded into the
arm end is its own part and sheet (MHA-SM-05), and the leg carries no
sleeve.  The sheet carries, at 1:3, the ELEVATION (``*Front``): the
reference leg length (foot to the bend's entry tangent) and arm straight
(the bend's exit tangent to the faced arm end) on the tube's axes, from the
part's hidden ``StationReference``; the bend's reference centreline radius;
the tube's reference stock Ø with its wall; and where the two ends finish,
the overall reach (faced arm end to the leg's outer side) and overall height
(foot face to the arm's top), from the part's hidden ``OverallReference``.
The bend's acceptance
stands at its own leader on the bend.  SECTION A-A, at 4:1, cuts the faced
arm end on the arm's axis (cut faces only, cropped to the end and ended in a
freehand break): the bore mouth's chamfer, which clears MHA-SM-05's shoulder
root (owner audit 2026-11-29).  The isometric is at 1:4.  The sheet prints
decimal inch (#290, the registry row's drawing_unit).

Run with SolidWorks open::

    uv run python cad\scripts\draw_sm_gooseneck.py sm-gooseneck
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    dimension_name,
    place_view,
    view_name,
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
from _drawing_dimensions import assert_imported_precision, offset_dimension_text
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_leader_notes import add_leader_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_torus import TorusFace
from _machinist_review_mode import MachinistReviewMode
from _named_views import octant_view_name
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import limits
from _printed_tolerance import angular_band_deg
from _section_axis import position_section_caption
from _session import run_build
import _telemetry
from sm_gooseneck_geom import (
    ARM_Y,
    BEND_R,
    LEG_BOTTOM,
    LEG_LENGTH,
    LEG_TOP,
    TUBE_BORE_DIA,
    TUBE_DIA,
    TUBE_DIA_MAX,
    TUBE_DIA_MIN,
    TUBE_END_X,
    TUBE_STRAIGHT,
    WALL_T,
    WALL_T_MAX,
    WALL_T_MIN,
)
from sm_gooseneck_arm_seat import (
    ARM_MOUTH_CHAMFER,
    ARM_MOUTH_CHAMFER_MAX,
    ARM_MOUTH_CHAMFER_MIN,
    SEAT_NUMBER,
)
from sm_gooseneck_spec import (
    DIMENSION_CALLOUTS_BY_NAME,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    ISOMETRIC_OCTANT,
    OVERALL_HEIGHT_TOLERANCE_MM,
    TUBE_OD_REF_Y,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["sm_gooseneck"]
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

SHEET_SCALE = (1.0, 3.0)  # 1:3 whole sheet (~500 mm tall gooseneck)
VIEW_SCALE = (1, 3)
ISO_SCALE = (1, 4)
_S = SHEET_SCALE[0] / SHEET_SCALE[1] / 1000.0  # sheet metres per model mm

# A placed view centres its model bounding box: x from the faced arm end to
# the leg's far side, y from the leg's foot to the arm's top.
_TUBE_R = TUBE_DIA / 2.0
_BOX_MID_X = (TUBE_END_X + _TUBE_R) / 2.0
_BOX_MID_Y = (LEG_BOTTOM + ARM_Y + _TUBE_R) / 2.0

# Sheet layout (metres): the elevation with its dimensions on the leg's right
# left of centre, its foot clear of the title block's left edge (x 0.216) and
# above the notes, and the isometric right of centre over the title block, so
# the two views spread across the usable region (rule 15).
FRONT_CENTER = (0.130, 0.150)
ISO_CENTER = (0.310, 0.165)


def _front_x(model_x: float) -> float:
    return FRONT_CENTER[0] + (model_x - _BOX_MID_X) * _S


def _front_y(model_y: float) -> float:
    return FRONT_CENTER[1] + (model_y - _BOX_MID_Y) * _S


LEG_AXIS_X = _front_x(0.0)
ARM_AXIS_Y = _front_y(ARM_Y)
ARM_END_X = _front_x(TUBE_END_X)
FOOT_Y = _front_y(LEG_BOTTOM)
BEND_TANGENT_Y = _front_y(LEG_TOP)

# The elevation's dimensions: both vertical runs on the leg's right, the leg
# length's text level with the tube's reference Ø, which crosses the leg on
# its left, level with the hidden reference line; the arm straight over the
# arm; the bend radius outside the bend, its block centred 25 mm right of the
# leg's axis so the 37.5-mm "TUBE CENTERLINE" row clears the bend's inner
# edge by 3.6 mm (farm run 20261107T102825912Z: "TO TUBE CENTERLINE" centred
# 19 mm right ran under the arc) and ends 8 mm short of the overall height's
# line, its bottom row over the leg length's upper extension line.
# The overall height (foot face to the arm's top, ±.10) stands outermost
# on the leg's right, beyond the leg length (its text ended at x 0.310 in farm
# run 20261101T004958072Z) and short of the title block's left edge, so its
# foot extension line stays off the title block; its text at the view's
# mid-height, 21 mm below the leg length's.  The overall reach (faced arm end
# to the leg's outer side) runs over the arm straight.  Machinist review r5 of
# that run.  The arm straight's text stands outside its short span, left of
# the faced arm end: centred over the span it straddled the end's extension
# line, which the reach shares (text-on-line, farm run 20261101T022045634Z).
FRONT_KEEP = {
    "LegLength": (LEG_AXIS_X + 0.034, _front_y(TUBE_OD_REF_Y)),
    "TubeOdRef": (LEG_AXIS_X - 0.030, _front_y(TUBE_OD_REF_Y)),
    "ArmStraight": (ARM_END_X - 0.010, ARM_AXIS_Y + 0.014),
    "BendRadius": (LEG_AXIS_X + 0.025, ARM_AXIS_Y - 0.0176),
    "OverallHeight": (
        LEG_AXIS_X + 0.052,
        (FOOT_Y + _front_y(ARM_Y + _TUBE_R)) / 2.0,
    ),
    "OverallReach": (
        (ARM_END_X + _front_x(_TUBE_R)) / 2.0,
        ARM_AXIS_Y + 0.021,
    ),
}

# Section A-A (owner audit 2026-11-29): the faced arm end cut on the
# horizontal plane through the arm's axis, cut faces only, at 4:1, where the
# bore mouth's chamfer (ArmMouthProfile lies on that plane) prints its leg.
# The mechanics are the end piece's A-A before #2315: a section cut full
# imports the profile's dimension (a PARTIAL section created along the short
# span did not import the end piece's Ø, probe farm runs 20261027T211151181Z
# and 20261027T213158937Z), and the plane also cuts the bend's top, out to
# where the bend's outer wall drops below it, so the full line runs past
# that.  Rule 9 (machinist review of fanout/integration 8fb7fb46f7): a
# section that shows one feature has a short cutting plane across that
# feature only, so once imported the section is made partial and its line
# shortened to SECTION_SHORT_X_MM, across the arm end.  At 1:3 the arm's
# straight is 4 mm long, so the short line runs 25 mm (8 mm on the sheet)
# out past the faced end into air: across the arm end alone, the two A
# letters printed against each other ("AA", machinist review of farm run
# 20261129T175115072Z).  A section view moves
# with its line's midpoint, so the long line is centred on the short one.
# The crop keeps SECTION_CROP_X_MM, short of the short line's end, so the
# crop, not the cut, ends the tube, in a freehand break.  The view is turned
# until model +X runs right and model -Z up (looking down on the plane, the
# mouth's profile on the upper wall) and set so the faced end's centre lands
# on SECTION_FACE_XY, in the open field left of the leg and under the tube
# Ø's callout.
SECTION_LETTER = "A"
SECTION_SCALE = (4, 1)
_SECTION_S = SECTION_SCALE[0] / SECTION_SCALE[1] / 1000.0
_BEND_CUT_END_X = -BEND_R + math.sqrt((BEND_R + _TUBE_R) ** 2 - BEND_R**2)
SECTION_CROP_X_MM = (TUBE_END_X - 2.0, TUBE_END_X + 6.0)
SECTION_SHORT_X_MM = (TUBE_END_X - 25.0, SECTION_CROP_X_MM[1] + 2.0)
_SHORT_MID_X = sum(SECTION_SHORT_X_MM) / 2.0
_LONG_HALF = _BEND_CUT_END_X + 10.0 - _SHORT_MID_X
SECTION_LINE_X_MM = (_SHORT_MID_X - _LONG_HALF, _SHORT_MID_X + _LONG_HALF)
if SECTION_CROP_X_MM[1] >= SECTION_SHORT_X_MM[1] or SECTION_SHORT_X_MM[1] >= -BEND_R:
    raise AssertionError("section A-A's crop or short cut reaches the bend")
if SECTION_LINE_X_MM[1] >= 0.0:
    raise AssertionError("section A-A's cutting line reaches the leg")
# Created below the cutting line, so its arrows look down on the arm.
SECTION_CREATE_XY = (0.070, 0.150)
SECTION_FACE_XY = (0.040, 0.100)
_SX0, _SY0 = SECTION_FACE_XY
_SECTION_HALF = _TUBE_R * _SECTION_S
SECTION_CAPTION_XY = (_SX0 + 0.012, _SY0 - _SECTION_HALF - 0.014)


def _section_x(model_x: float) -> float:
    return _SX0 + (model_x - TUBE_END_X) * _SECTION_S


# The mouth's leg on the upper wall: its dimension line 6 mm left of the
# faced end, beside the mouth, and its text off it on a leader, over the
# section in the open field under the tube Ø's callout (draw_pd_transgear_arm
# section D-D's mouth leg).  The value and its two callout rows are ~14 mm
# tall and ~80 mm wide.
_MOUTH_Y = _SY0 + (TUBE_BORE_DIA / 2.0 + ARM_MOUTH_CHAMFER / 2.0) * _SECTION_S
SECTION_KEEP = {"ArmMouthChamfer": (_SX0 - 0.006, _MOUTH_Y)}
MOUTH_TEXT_XY = (_SX0 + 0.025, _SY0 + _SECTION_HALF + 0.016)
if set(FRONT_KEEP) | set(SECTION_KEEP) != {
    name for names in DRAWING_DIMENSIONS.values() for name in names
}:
    raise AssertionError("the gooseneck sheet does not place every marked dimension")

# The bend's acceptance is short, so it prints at its own leader on the bend,
# not as a numbered note in the corner (drawing-guidelines.md rule 7, "flag
# it where it applies"; machinist review of the v49 release, acd9e8f84d: note
# 1 stood alone with no flag at the R3.0 callout).  One row since #2401
# dropped the ovality limit, ~21 mm wide at ~2.62 mm a glyph (farm run
# 20261112T194827228Z).  It stands outside the bend, right of the leg, in
# the open band between the overall height's top extension line (the arm's
# top) and the R3.0 callout's block, and its leader runs left, level, to the
# bend's outer arc 50° up from the leg.  Left of the faced arm end, its old
# place, the leader crossed section A-A's cutting-plane arrows and the left
# arrowhead struck the text (machinist review of farm run
# 20261129T175115072Z, r1-r3); the leader stays well above the R3.0
# dimension's line, which runs in from the leg's tangent toward the bend's
# centre.  The text is the part's Manufacturing Notes
# property (spec DRAWING_NOTES) without its number and "BEND:", which the
# leader now says.  The elevation is a projected principal view at the
# sheet's scale, so it carries no label (drawing-guidelines.md rule 9).  The
# isometric's note sits under it, over the title block.
BEND_ACCEPTANCE = "NO KINKS"
_BEND_OUTER_R = BEND_R + _TUBE_R
_BEND_TIP_ANGLE = math.radians(50.0)
BEND_NOTE_TIP = (
    _front_x(-BEND_R + _BEND_OUTER_R * math.cos(_BEND_TIP_ANGLE)),
    _front_y(LEG_TOP + _BEND_OUTER_R * math.sin(_BEND_TIP_ANGLE)),
)
BEND_NOTE_XY = (LEG_AXIS_X + 0.016, _front_y(ARM_Y + _TUBE_R) - 0.0045)
ISO_NOTE_XY = (ISO_CENTER[0] - 0.030, 0.085)

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_sm_gooseneck: the leg's axis on model Y through the origin at the
# leg's mid-height, the foot face at y = LEG_BOTTOM; the arm's axis at
# y = ARM_Y running toward -X to the faced arm end at x = TUBE_END_X; the
# bend's centre at (-BEND_R, LEG_TOP), its axis on Z). The governing sizes
# are where the two ends finish: the overall height (foot face to the arm's
# top, OVERALL_HEIGHT_TOLERANCE_MM) and the overall reach (faced arm end to
# the leg's outer side, .XX); the leg and arm stay square at the title
# block's implied 90 deg. The leg length, the arm straight, the bend's
# centreline radius and the tube's Ø and wall are references; the blank is
# the straight tube's length through the bend at those references. The
# declarations print nothing.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_sm_gooseneck"
_GEOM = "sm_gooseneck_geom"
_SEAT = "sm_gooseneck_arm_seat"
UNIT = part_drawing_unit(PART_STEM)
_ARM_MID_X = (TUBE_END_X - BEND_R) / 2.0
_OVERALL_HEIGHT = ARM_Y + _TUBE_R - LEG_BOTTOM
_OVERALL_REACH = _TUBE_R - TUBE_END_X
_DEVELOPED = LEG_LENGTH + math.pi / 2.0 * BEND_R + TUBE_STRAIGHT
part_metadata(
    model_sources=(
        (_GEOM, "TUBE_DIA"),
        (_GEOM, "ARM_Y"),
        (_GEOM, "BEND_R"),
        (_GEOM, "LEG_BOTTOM"),
        (_GEOM, "TUBE_END_X"),
    ),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "foot",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), -LEG_BOTTOM),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": LEG_BOTTOM},
            ((_GEOM, "LEG_BOTTOM"),),
        ),
        "outward": ([0.0, -1.0, 0.0], ((_GEOM, "LEG_BOTTOM"),)),
    },
)
requirement(
    "leg",
    kind="boss",
    faces=(CylinderFace(TUBE_DIA, contains_y_mm=0.0),),
    requirements=("leg_length_ref",),
    fields={
        "axis": ([0.0, 1.0, 0.0], ((_GEOM, "LEG_TOP"),)),
        "at": ([0.0, LEG_BOTTOM, 0.0], ((_GEOM, "LEG_BOTTOM"),)),
        "leg_length_ref": (
            LEG_LENGTH,
            ((_GEOM, "LEG_LENGTH"), "REFERENCE_DIMENSIONS", (_SELF, "FRONT_KEEP")),
        ),
        "leg_length_from": ("foot", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"leg_length_ref": _P["LegLength"]},
)
requirement(
    "arm",
    kind="boss",
    faces=(CylinderFace(TUBE_DIA, contains_x_mm=_ARM_MID_X),),
    requirements=("height", "arm_straight_ref"),
    fields={
        "axis": ([-1.0, 0.0, 0.0], ((_GEOM, "ARM_Y"),)),
        "at": ([-BEND_R, ARM_Y, 0.0], ((_GEOM, "BEND_R"), (_GEOM, "ARM_Y"))),
        "height": (
            limits(
                _OVERALL_HEIGHT,
                _P["OverallHeight"],
                (OVERALL_HEIGHT_TOLERANCE_MM, -OVERALL_HEIGHT_TOLERANCE_MM),
                unit=UNIT,
            ),
            ("OVERALL_HEIGHT_TOLERANCE_MM", (_SELF, "FRONT_KEEP")),
        ),
        "height_nominal": (_OVERALL_HEIGHT, ((_GEOM, "ARM_Y"), (_GEOM, "LEG_BOTTOM"))),
        "height_from": ("foot", ((_SELF, "FRONT_KEEP"),)),
        "arm_straight_ref": (
            TUBE_STRAIGHT,
            ((_GEOM, "TUBE_STRAIGHT"), "REFERENCE_DIMENSIONS", (_SELF, "FRONT_KEEP")),
        ),
    },
    precision={"height": _P["OverallHeight"], "arm_straight_ref": _P["ArmStraight"]},
)
requirement(
    "arm_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), -TUBE_END_X),),
    requirements=("reach",),
    fields={
        "plane": (
            {"frame": "model", "axis": "x", "value": TUBE_END_X},
            ((_GEOM, "TUBE_END_X"),),
        ),
        "outward": ([-1.0, 0.0, 0.0], ((_GEOM, "TUBE_END_X"),)),
        "reach": (
            limits(_OVERALL_REACH, _P["OverallReach"], unit=UNIT),
            ((_GEOM, "TUBE_END_X"), (_SELF, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "reach_nominal": (_OVERALL_REACH, ((_GEOM, "TUBE_END_X"), (_GEOM, "TUBE_DIA"))),
        "reach_from": ("leg", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"reach": _P["OverallReach"]},
)
requirement(
    "bend",
    kind="bend",
    faces=(TorusFace(BEND_R, _TUBE_R, (-BEND_R, LEG_TOP, 0.0)),),
    requirements=("centreline_radius", "angle", "callout"),
    fields={
        "centreline_radius": (
            BEND_R,
            ((_GEOM, "BEND_R"), "BEND_RADIUS_CALLOUT", (_SELF, "FRONT_KEEP")),
        ),
        "angle": (
            [90.0 - angular_band_deg(unit=UNIT), 90.0 + angular_band_deg(unit=UNIT)],
            ((_SELF, "UNIT"),),
        ),
        "angle_nominal": (90.0, ((_GEOM, "BEND_R"),)),
        "at": ([-BEND_R, LEG_TOP, 0.0], ((_GEOM, "BEND_R"), (_GEOM, "LEG_TOP"))),
        "callout": (BEND_ACCEPTANCE, ((_SELF, "BEND_ACCEPTANCE"),)),
    },
    precision={"centreline_radius": _P["BendRadius"]},
)
requirement(
    "blank",
    kind="blank",
    faces=(
        CylinderFace(TUBE_BORE_DIA, contains_y_mm=0.0),
        CylinderFace(TUBE_BORE_DIA, contains_x_mm=_ARM_MID_X),
        TorusFace(BEND_R, TUBE_BORE_DIA / 2.0, (-BEND_R, LEG_TOP, 0.0)),
    ),
    requirements=("od", "wall", "callout"),
    fields={
        "section": ("tube", ((_GEOM, "TUBE_DIA"), (_GEOM, "WALL_T"))),
        "od": (
            [TUBE_DIA_MIN, TUBE_DIA_MAX],
            ((_GEOM, "TUBE_DIA_MIN"), (_GEOM, "TUBE_DIA_MAX")),
        ),
        "od_nominal": (TUBE_DIA, ((_GEOM, "TUBE_DIA"), (_SELF, "FRONT_KEEP"))),
        "wall": (
            [WALL_T_MIN, WALL_T_MAX],
            ((_GEOM, "WALL_T_MIN"), (_GEOM, "WALL_T_MAX")),
        ),
        "wall_nominal": (WALL_T, ((_GEOM, "WALL_T"), "TUBE_OD_CALLOUT")),
        "developed_length": (
            _DEVELOPED,
            ((_GEOM, "LEG_LENGTH"), (_GEOM, "BEND_R"), (_GEOM, "TUBE_STRAIGHT")),
        ),
        "callout": (DIMENSION_CALLOUTS_BY_NAME["TubeOdRef"], ("DIMENSION_CALLOUTS",)),
    },
    precision={"od": _P["TubeOdRef"], "wall": _P["TubeOdRef"]},
)
# The faced arm end's bore mouth (owner audit 2026-11-29): its 45° chamfer,
# the leg across the end face at the title block's .XXX, clears MHA-SM-05's
# shoulder root (sm_gooseneck_arm_seat.SEAT_CLEARANCE_MIN).  Printed in
# section A-A (SECTION_KEEP), its mate named on the callout.  A face: the
# traveler's formed_blank adapter binds flat_bar's kinds, which have no
# chamfer.
requirement(
    "arm_mouth",
    kind="face",
    faces=(ConeFace(45.0, contains_x_mm=TUBE_END_X + ARM_MOUTH_CHAMFER / 2.0),),
    requirements=("leg",),
    fields={
        "leg": (
            [ARM_MOUTH_CHAMFER_MIN, ARM_MOUTH_CHAMFER_MAX],
            (
                (_SEAT, "ARM_MOUTH_CHAMFER_MIN"),
                (_SEAT, "ARM_MOUTH_CHAMFER_MAX"),
                (_SELF, "SECTION_KEEP"),
            ),
        ),
        "leg_nominal": (ARM_MOUTH_CHAMFER, ((_SEAT, "ARM_MOUTH_CHAMFER"),)),
        "angle_deg": (45.0, ("ARM_MOUTH_CALLOUT",)),
        "edge_of": ("blank", ("ARM_MOUTH_PROFILE",)),
        "at_end": ("arm_end", ("ARM_MOUTH_PROFILE",)),
        "section": (SECTION_LETTER, ((_SELF, "SECTION_LETTER"),)),
        "mate": (SEAT_NUMBER, ((_SEAT, "SEAT_NUMBER"), "ARM_MOUTH_CALLOUT")),
        "callout": (
            DIMENSION_CALLOUTS_BY_NAME["ArmMouthChamfer"],
            ("ARM_MOUTH_CALLOUT", "DIMENSION_CALLOUTS"),
        ),
    },
    precision={"leg": _P["ArmMouthChamfer"]},
)


def _section_axes(
    adapter: Any, native: Any
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Sheet directions of model +X and -Z (1 mm each) in section A-A."""
    native.UpdateViewDisplayGeometry()
    x0, y0 = TUBE_END_X / 1000.0, ARM_Y / 1000.0
    origin, plus_x, minus_z = model_points_in_view(
        adapter,
        native,
        ((x0, y0, 0.0), (x0 + 0.001, y0, 0.0), (x0, y0, -0.001)),
        label="section A-A axes",
        names=("faced end centre", "plus x", "minus z"),
    )
    return (
        (plus_x[0] - origin[0], plus_x[1] - origin[1]),
        (minus_z[0] - origin[0], minus_z[1] - origin[1]),
    )


def _orient_section(adapter: Any, native: Any, cut: Any) -> None:
    """Look down on the arm-axis plane: model +X right, model -Z up.

    Looking along -Y with -Z up puts +X on the right, a right-handed pair on
    the sheet; a left-handed pair is the cut looking UP, so the cut direction
    is reversed.  The view then turns until +X reads right
    (draw_pn_pen_hanger ``_orient_section``).
    """
    right, up = _section_axes(adapter, native)
    if right[0] * up[1] - right[1] * up[0] < 0.0:
        reversed_cut = not bool(cut.GetReversedCutDirection())
        cut.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label="section A-A reversed")
        if bool(cut.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("section A-A cut direction did not persist")
        right, up = _section_axes(adapter, native)
    native.Angle = float(native.Angle) - math.atan2(right[1], right[0])
    rebuild_drawing(adapter, label="section A-A turned")
    right, up = _section_axes(adapter, native)
    tolerance = 1e-7
    if (
        right[0] <= 0.0
        or abs(right[1]) > tolerance
        or up[1] <= 0.0
        or abs(up[0]) > tolerance
    ):
        raise RuntimeError(
            f"section A-A is not looking down on the arm axis: {right=}, {up=}"
        )


def _place_section(adapter: Any, native: Any) -> None:
    """Land the faced end's centre on SECTION_FACE_XY: ``SetViewPosition``
    moves the ink by the difference from the Position it reads."""
    anchor = (TUBE_END_X / 1000.0, ARM_Y / 1000.0, 0.0)
    for attempt in range(4):
        native.UpdateViewDisplayGeometry()
        projected = model_point_in_view(
            adapter, native, anchor, label=f"section A-A faced end, pass {attempt}"
        )
        if math.dist(projected, SECTION_FACE_XY) <= 1e-4:
            return
        position = tuple(float(value) for value in native.Position)
        moved = [
            position[axis] + SECTION_FACE_XY[axis] - projected[axis] for axis in (0, 1)
        ]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to place section A-A")
        rebuild_drawing(adapter, label="section A-A placed")
    raise RuntimeError(f"section A-A faced end did not land on {SECTION_FACE_XY}")


def _view_sketch_points(
    adapter: Any, section: Any, sheet: list[tuple[float, float]]
) -> list[list[float]]:
    """Sheet points mapped into section A-A's own sketch."""
    native = _early_bound(section, "IView")
    sketch = _early_bound(native.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    mapped = []
    for x, y in sheet:
        point = _early_bound(
            math_utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        mapped.append([float(value) for value in projected.ArrayData])
    return mapped


def _crop_section(adapter: Any, section: Any) -> None:
    """Crop section A-A to SECTION_CROP_X_MM across the tube's Ø plus 1 mm,
    a sheet rectangle sketched direct to the database in the view's own sketch
    and handed to ``IView.Crop2`` with no boundary drawn
    (draw_dt_cone_swing_platform ``_crop_section_to_fence``).  The crop is
    proved by the view reading cropped and its outline holding the fence
    within the outline's pad."""
    left, right = (_section_x(x) for x in SECTION_CROP_X_MM)
    half = (_TUBE_R + 1.0) * _SECTION_S
    foot, head = _SY0 - half, _SY0 + half
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    native = _early_bound(section, "IView")
    if not ddoc.ActivateView(view_name(adapter, section)):
        raise RuntimeError("failed to activate section A-A for its crop")
    draw.ClearSelection2(True)
    before = tuple(float(value) for value in native.GetOutline())
    corners = _view_sketch_points(adapter, section, [(left, head), (right, foot)])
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
            f"section A-A crop fence has {len(segments)} segments, not 4"
        )
    for segment in segments:
        if not _early_bound(segment, "ISketchSegment").Select4(True, None):
            raise RuntimeError("failed to select the section A-A crop fence")
    # IView.Crop2 returns swCropViewErrors_e, where 1 is NoError.
    status = int(native.Crop2(False, True, 0))
    draw.ClearSelection2(True)
    if status != 1:
        raise RuntimeError(f"failed to crop section A-A: Crop2 status {status}")
    rebuild_drawing(adapter, label="section A-A cropped")
    native.UpdateViewDisplayGeometry()
    if not bool(native.IsCropped()):
        raise RuntimeError("section A-A did not retain its crop")
    after = tuple(float(value) for value in native.GetOutline())
    # The outline pads past the fence (draw_dt_cone_swing_platform): 0.108
    # wide after the end piece's probe crop (farm run 20261027T213158937Z).
    # Where the fence runs past the ink (the arm end's side, in air) the
    # outline lands on the fence to the sheet sketch's rounding: 12 µm inside
    # it in farm run 20261129T171357981Z, so each side is held within a
    # tenth of a millimetre.
    slack = 1e-4
    if (
        len(after) != 4
        or after[0] > left + slack
        or after[1] > foot + slack
        or after[2] < right - slack
        or after[3] < head - slack
        or after[2] - after[0] > (right - left) + 0.03
    ):
        raise RuntimeError(
            f"section A-A crop is not its fence {(left, foot, right, head)}: "
            f"outline {before} -> {after}"
        )


# The tube runs on past the crop, so each cut wall ends in a freehand break
# (machinist review of 3c0b5d87c), short of the crop's edge so the whole
# curve shows: an S across the wall about TUBE_BREAK_X, model mm.
TUBE_BREAK_X = SECTION_CROP_X_MM[1] - 0.4
_TUBE_BREAK_WAVE = 0.25
if not TUBE_END_X + ARM_MOUTH_CHAMFER_MAX < TUBE_BREAK_X - _TUBE_BREAK_WAVE:
    raise AssertionError("section A-A's tube break reaches the arm mouth")


def _sketch_tube_break(adapter: Any, section: Any) -> None:
    """Draw the freehand break across each of the tube's cut walls, in the
    view's own sketch (as ``_crop_section``)."""
    inner, outer = TUBE_BORE_DIA / 2.0, _TUBE_R
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    if not ddoc.ActivateView(view_name(adapter, section)):
        raise RuntimeError("failed to activate section A-A for its tube break")
    draw.ClearSelection2(True)
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    for side in (1.0, -1.0):
        wave = ((0.0, 0.0), (1.0 / 3.0, 1.0), (2.0 / 3.0, -1.0), (1.0, 0.0))
        points = _view_sketch_points(
            adapter,
            section,
            [
                (
                    _section_x(TUBE_BREAK_X + sway * _TUBE_BREAK_WAVE),
                    _SY0 + side * (inner + (outer - inner) * share) * _SECTION_S,
                )
                for share, sway in wave
            ],
        )
        # CreateSpline2 always adds straight to the database.
        spline = sketch_manager.CreateSpline2(
            double_array([value for point in points for value in point]), False
        )
        if spline is None:
            raise RuntimeError(f"section A-A tube break ({side:+.0f}) failed")
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="section A-A tube break")


def _section_line(section: Any) -> tuple[float, ...]:
    """A-A's cutting line as IDrSection GetLineInfo reports it."""
    definition = _early_bound(_early_bound(section, "IView").GetSection(), "IDrSection")
    reported = tuple(float(value) for value in definition.GetLineInfo())
    if len(reported) != 6 or not all(map(math.isfinite, reported)):
        raise RuntimeError(f"section A-A: unreadable cutting line {reported!r}")
    return reported


def _section_line_ends(
    adapter: Any, front: Any, sheet: list[tuple[float, float]], reported: tuple[float, ...]
) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """A-A's reported line ends as (outside the faced end, past the bend's
    cut). GetLineInfo answers in the parent's sketch frame or the sheet's, so
    the ``sheet`` ends the line was created through are mapped into the
    elevation's sketch frame and both frames are matched in either order
    (draw_ch_rocker_arm_tl_oblique_carrier ``_section_line_frame``)."""
    in_sketch = [tuple(point) for point in _view_sketch_points(adapter, front, sheet)]
    start, end = reported[:3], reported[3:]
    for frame in (in_sketch, [(x, y, 0.0) for x, y in sheet]):
        for first, second in ((start, end), (end, start)):
            if (
                math.dist(first[:2], frame[0][:2]) <= 1e-6
                and math.dist(second[:2], frame[1][:2]) <= 1e-6
            ):
                return first, second
    raise RuntimeError(
        f"section A-A line {reported!r} matches neither its sketch ends "
        f"{in_sketch!r} nor its sheet ends {sheet!r}"
    )


def _shorten_section_line(
    adapter: Any,
    front: Any,
    section: Any,
    sheet: list[tuple[float, float]],
    annotations: list[Any],
) -> None:
    """Make A-A partial and shorten its drawn line to SECTION_SHORT_X_MM
    (rule 9), once the full cut has imported its dimension. IDrSection
    SetLineInfo takes the frame GetLineInfo reports, so the new ends are the
    full line's interpolated at their model X; a full section whose line
    stops inside the part cuts nothing, so the section is made partial
    first (draw_ch_rocker_arm_tl_oblique_carrier ``_set_section_line``).
    Read back: the mode, the line in either direction, a cut that still
    hatches, and every imported dimension still shown."""
    native = _early_bound(section, "IView")
    definition = _early_bound(native.GetSection(), "IDrSection")
    full = _section_line(section)
    near, far = _section_line_ends(adapter, front, sheet, full)
    x0, x1 = SECTION_LINE_X_MM
    short = tuple(
        a + (x - x0) / (x1 - x0) * (b - a)
        for x in SECTION_SHORT_X_MM
        for a, b in zip(near, far, strict=True)
    )
    native.UpdateViewDisplayGeometry()
    before = (tuple(float(v) for v in native.GetOutline()), int(native.GetFaceHatchCount()))
    definition.SetPartialSection(True)  # void put: read back below
    if not definition.SetLineInfo(double_array(list(short))):
        raise RuntimeError("section A-A refused its short cutting line")
    rebuild_drawing(adapter, label="section A-A short line")
    if not bool(definition.GetPartialSection()):
        raise RuntimeError("section A-A short line: the section is not partial")
    applied = _section_line(section)
    native.UpdateViewDisplayGeometry()
    after = (tuple(float(v) for v in native.GetOutline()), int(native.GetFaceHatchCount()))
    _telemetry.info(
        f"section A-A line {full!r} -> {applied!r} (partial); "
        f"outline, face hatches {before} -> {after}"
    )
    if not any(
        all(abs(a - b) <= 1e-8 for a, b in zip(applied, wanted))
        for wanted in (short, short[3:] + short[:3])
    ):
        raise RuntimeError(f"section A-A short line did not persist: {applied!r}")
    if after[1] < 1:
        raise RuntimeError(f"section A-A short line lost its cut: {before} -> {after}")
    hidden = [
        index
        for index, annotation in enumerate(annotations)
        if int(_early_bound(annotation, "IAnnotation").Visible) != 1
    ]
    if hidden:
        raise RuntimeError(f"section A-A short line hid dimensions {hidden}")


def _arm_mouth_section(adapter: Any, front: Any) -> tuple[Any, list[Any]]:
    """Section A-A along the arm axis, cropped to the faced arm end, and its
    curated mouth leg: imported while the cut is full, then the line is
    shortened across the arm end (``_shorten_section_line``)."""
    line = model_points_in_view(
        adapter,
        front,
        tuple((x / 1000.0, ARM_Y / 1000.0, 0.0) for x in SECTION_LINE_X_MM),
        label="section A-A cutting line",
        names=("outside the faced end", "past the bend's cut"),
    )
    section = create_section_view(
        adapter,
        front,
        line_start=line[0],
        line_end=line[1],
        view_xy=SECTION_CREATE_XY,
        section_label=SECTION_LETTER,
        scale=SECTION_SCALE,
        label="arm mouth section A-A",
    )
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    # R2026x declares SetDisplayOnlySurfaceCut as a void setter; only its
    # dedicated bool getter may be truth-tested.
    cut.SetDisplayOnlySurfaceCut(True)
    rebuild_drawing(adapter, label="section A-A cut faces only")
    if not cut.GetDisplayOnlySurfaceCut() or cut.GetPartialSection():
        raise RuntimeError("section A-A must be a full, cut-faces-only section")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if not math.isclose(ratio[0] / ratio[1], SECTION_SCALE[0] / SECTION_SCALE[1]):
        raise RuntimeError(f"section A-A scale did not persist: {ratio}")
    _orient_section(adapter, native, cut)
    # A section shows no hidden lines (drawing-guidelines.md rule 9); set
    # before placing so the display change cannot shift the placed ink.
    set_hidden_lines_removed(adapter, section)
    _place_section(adapter, native)
    annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="arm mouth section A-A",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    _shorten_section_line(adapter, front, section, list(line), annotations)
    # The view moves with its line's midpoint: turned and placed again.
    _orient_section(adapter, native, cut)
    _place_section(adapter, native)
    _crop_section(adapter, section)
    # The crop must not move the placed ink.
    _place_section(adapter, native)
    _sketch_tube_break(adapter, section)
    offset_dimension_text(adapter, annotations, {"ArmMouthChamfer": MOUTH_TEXT_XY})
    position_section_caption(
        adapter, section, SECTION_CAPTION_XY, label="gooseneck arm mouth"
    )
    return section, annotations


def _assert_part_callouts(adapter: Any, annotations: list[Any]) -> None:
    """The part authors every callout below its dimension's value; the
    import must carry each one unchanged (the drawing never writes them,
    #1942)."""
    # swDimensionTextCalloutBelow = 4.
    expected = {(4, name): text for name, text in DIMENSION_CALLOUTS_BY_NAME.items()}
    found: dict[tuple[int, str], str] = {}
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        slots = [slot for slot, expected_name in expected if expected_name == name]
        if not slots:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        for slot in slots:
            found[(slot, name)] = str(display.GetText(slot) or "").replace("\r\n", "\n")
    if found != expected:
        raise RuntimeError(
            f"gooseneck dimension callouts did not import: {found!r} != {expected!r}"
        )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open gooseneck source", adapter.open_model(str(SOURCE)))
    properties = read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
            "Isometric View Note",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
            "Isometric View Note",
        ),
    )
    acceptance = " ".join(BEND_ACCEPTANCE.split())
    if properties["Manufacturing Notes"] != f"1. BEND: {acceptance}":
        raise RuntimeError(
            "gooseneck bend acceptance does not match the part's notes: "
            f"{properties['Manufacturing Notes']!r}"
        )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Gooseneck Post Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "gooseneck; bent 4130 tube; spring post",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    iso = place_view(
        adapter,
        str(SOURCE),
        octant_view_name(*ISOMETRIC_OCTANT),
        *ISO_CENTER,
        scale=ISO_SCALE,
    )
    for view in (front, iso):
        set_hidden_lines_removed(adapter, view)
    # The section derives from the elevation BEFORE the elevation shows the
    # hidden reference sketches, so the section never inherits their lines;
    # its mouth leg is curated while its cut is full (_arm_mouth_section).
    _section, section_annotations = _arm_mouth_section(adapter, front)

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="elevation",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*front_annotations, *section_annotations]
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    _assert_part_callouts(adapter, annotations)

    add_leader_note(
        adapter,
        BEND_ACCEPTANCE,
        text_xy=BEND_NOTE_XY,
        attach_xy=BEND_NOTE_TIP,
        label="bend acceptance",
        view=front,
    )
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Gooseneck Post Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

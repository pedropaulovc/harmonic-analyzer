r"""Create the curated machinist drawing for the summing lever.

The SLDPRT remains authoritative.  This recipe supplies only the summing-lever
views, dimension layout, hole callouts, and manufacturing notes;
sheet/template and export behavior lives in ``_drawing_common``.
Dimension import and curation live in ``_drawing_dimension_import``.

A large green cast-iron first-class lever hung on hex knife-edge trunnions (no
bore): a coefficients plate on the +X arm carrying the 20 channel-spring anchor
taps, a solid pivot cylinder (6.25 long, along Z), and a summation arm
reaching to the tapped counter-spring anchor boss on the -X arm.  Both spring
anchors are purchased eyebolts that thread straight into those taps, so the
print controls thread identity and position, never a seat bore. Sheet 1
shows the 1:2 end profile and top plan and a 1:4 shaded isometric.
The end profile imports the driving middle-rib counter-flank angle, controlling
both symmetric flanks under the title block's ordinary angular tolerance.
Sheet 2 shows VIEW F at 1:1, a complete 10:1 knife detail D cut from that
view, and a shaded underside isometric. VIEW F carries the blind bracket
receivers, the uniform coefficient plate's visible free-end thickness and
the receiver row's centreline below the unchanged hex centre.
Sheet 1's detail E (2:1, from the plan) sizes the +Z knife-insert slot and
the insert's shank; note 2 gives the 4140 HT insert and its bond.
The ordinary views and native receiver drill/thread-depth callout retain
the manufacturing definition without auxiliary sections.  The sheet prints
decimal inch (the part's ``drawing_unit: in``); the model keeps its
millimetre nominals.

Run with SolidWorks open::

    uv run python cad\scripts\draw_sm_summing_lever.py sm-summing-lever
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any, Callable, Iterable

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    dimension_name,
    place_view,
    view_name,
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
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import (
    assert_imported_precision,
    offset_dimension_text,
    set_dimension_callouts,
)
from _drawing_edge_dimensions import add_edge_dimension, assert_dimension_measures
from _drawing_edges import ViewEdge, ViewEdges, scan_view_edges
from _drawing_finish import add_surface_finish
from _drawing_gdt import add_datum_feature, add_feature_control_frame
from _drawing_hidden_sketches import (
    curate_view_dimensions as curate_hidden_dimensions,
    part_sketches_shown,
)
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_leader_notes import add_leader_note
from _drawing_view_arrow import square_view_arrow
from _drawing_leaders import dimension_segments, set_near_side_diameter
from _drawing_notes import add_property_linked_note, property_link
from _purchased_title_fit import _fit_title_note, source_property_expression
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sheets import create_blank_drawing_sheets
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _hole_spec import blind_cut_dia_mm
from _printed_limits import drilled_limits, limits
from _part_properties import part_drawing_unit
from _printed_tolerance import printed_band_mm
from _named_views import octant_view_name
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from build_sm_summing_lever import (
    RIB_INNER_Z_MINUS,
    RIB_INNER_Z_PLUS,
    SUMMATION_SIDE_POINTS,
    _circumcenter,
)
from magnifying_bracket_joint_layout import (
    DRILL_DEPTH,
    DRILL_DEPTH_BAND,
    LEVER_HOLE_POINTS,
    RECEIVER_DRILL_DEPTH_PLACES,
    LEVER_RECEIVER_ROW_Y,
    TAP_DRILL_DIA,
    THREAD_DEPTH,
)
from sm_summing_lever_notes import (
    BACK_VIEW_LETTER,
    BASIC_PLACES,
    BRACKET_TAP_CALLOUT_PROCESS,
    BRACKET_TAP_PRECISION,
    COUNTER_TAP_PRECISION,
    CYLINDER_REFERENCE_Z,
    DIMENSION_CALLOUTS_BELOW,
    DRAWING_NOTES,
    DRAWING_DIMENSIONS,
    FRONT_VIEW_LETTER,
    INSERT_NOTE,
    KNIFE_STUB_ROOT_R_MAX,
    SLOT_DETAIL_LETTER,
    SPRING_ROW_LOCATORS,
    SPRING_TAP_CALLOUT_BELOW,
    SPRING_TAP_PRECISION,
    RECEIVER_ISOMETRIC_OCTANT,
)
from sm_summing_lever_cut_spec import (
    DRAWING_PRECISION,
    KNIFE_INSERT_BAR_DIA,
    KNIFE_RIDGES_IN_LINE,
    KNIFE_SHANK_CLEARANCE,
    KNIFE_SHANK_CLEARANCE_PLACES,
    KNIFE_SHANK_L,
    KNIFE_SHANK_TOP_Y,
    KNIFE_SLOT_END_R_MAX,
    KNIFE_SLOT_ENDS,
    KNIFE_SLOT_FLOOR_Y,
    KNIFE_SLOT_L,
    KNIFE_SLOT_W,
    MILLED_CORNER_COUNT,
    MILLED_CORNER_R,
)
from sm_summing_lever_spec import (
    ANCHOR_H,
    ANCHOR_R,
    CHANNEL_PITCH,
    CYL_DIA,
    COEFFICIENT_BOTTOM_Y,
    COEFFICIENT_T,
    COEFFICIENT_TOP_Y,
    COUNTER_FLANK_ANGLE_DEG,
    COUNTER_HOLE_SPEC,
    COUNTER_WEB_T,
    GEOMETRIC_TOLERANCES_IN,
    GEOMETRIC_TOLERANCES_MM,
    HEX_DEPTH,
    HEX_H,
    HEX_W,
    HEX_Z_OUTER_MINUS,
    HEX_Z_OUTER_PLUS,
    HOLE_COUNT,
    HOLE_END_OFFSET_LAST,
    HOLE_SPEC,
    HOLE_X,
    HOLE_Z_FIRST,
    HOLE_Z_LAST,
    KNIFE_FLANK_TO_SIDE_DEG,
    KNIFE_RIDGE_R,
    PLATE_L,
    KNIFE_RIDGE_R_TOL_TYPE,
    KNIFE_RIDGE_TANGENT_XY,
    PLATE_W,
    PLATE_Z_MINUS,
    PLATE_Z_PLUS,
    RIB_REACH,
    RIB_T,
    RIB_WRAP_R,
    RIDGE_ANGLE_DEG,
    RIDGE_FROM_SIDE,
    RIDGE_FROM_SIDE_TOL,
    SURFACE_FINISHES,
    TIP_X,
    UNIT,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["sm_summing_lever"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
HOLE_DIA = blind_cut_dia_mm(HOLE_SPEC)
# Tap-drill diameter of the boss's counter-anchor tap; the rim points below
# pick its circular edge, and the native callout prints the thread itself.
COUNTER_R = blind_cut_dia_mm(COUNTER_HOLE_SPEC) / 2.0

SLDDRW = OUTPUTS.slddrw
PDF = OUTPUTS.pdf
PNG = OUTPUTS.png

SHEET_SCALE = (1.0, 2.0)  # 1:2
_S = SHEET_SCALE[0] / SHEET_SCALE[1]  # sheet-mm per model-mm (0.5)

# Front (down -Z) and top (down -Y) share the same X extent: anchor eye
# (TIP_X - ANCHOR_R) on the left to the plate right edge (PLATE_W).
_BBOX_CX = (TIP_X - ANCHOR_R + PLATE_W) / 2.0
# The body's -Z end is extended .25 in (owner ruling 4, #1038), so the plan's
# outline is centred this far to -Z of the part origin.
_BBOX_CZ = (HEX_Z_OUTER_PLUS + HEX_Z_OUTER_MINUS) / 2.0

FRONT_CENTER = (0.225, 0.235)
# Aligned plan below the front profile.  The plan draws model -Z up the
# sheet; its centre stands half the extension above the origin's row
# (_TOP_ORIGIN_Y), so datum B's end, the tap row and everything dimensioned
# from them keep their sheet stations and only the -Z end moves up.
_TOP_ORIGIN_Y = 0.130
TOP_CENTER = (0.225, _TOP_ORIGIN_Y - _BBOX_CZ * _S / 1000.0)
ISO_CENTER = (0.350, 0.225)
# R7's receiver callout entered the title block (top Y66 mm), while its
# left-hand stations entered D. Translate the complete 1:1 field +35/+50 mm:
# the native view outline becomes X264.3..405.7, Y129.2..170.8 mm.
BACK_CENTER = (0.335, 0.150)
SHEET_NAMES = ("Lever Geometry", "Bracket Receiver")

# One complete 10:1 knife detail in sheet 2's open left field. A 6.6 mm
# model fence holds the entire envelope and ridge round and datum A's box
# above the insert shank's top edge (5.56 from the axis), short of the slot
# walls' corners (7.86 from it).
# It is cut from VIEW F so no extra parent view or cross-sheet move is needed.
DETAIL_LETTER = "D"
DETAIL_CENTER = (0.118, 0.150)
DETAIL_SCALE = (10.0, 1.0)
DETAIL_RADIUS_MM = 6.6
DETAIL_LABEL_XY = (0.115, 0.071)
# Target (400, 170) mm, right of ReceiverX0 and below its Y173 mm underline;
# SetLabelPosition leaves the source circle and datum A unchanged.
DETAIL_LETTER_OFFSET = (0.085, 0.020)
KNIFE_SKETCHES = ("KnifeEnvelopeReference",)
# The +Z knife-insert slot at 2:1 in sheet 1's open lower-left field, cut
# from the plan: a 20 mm model fence (10 mm on the 1:2 plan) from the slot's
# inner end to the start of the stub. Its sizes come from the hidden
# KnifeSlotReference (build_sm_summing_lever._knife_slot_reference).
SLOT_DETAIL_CENTRE_Z = PLATE_Z_PLUS - 12.0
SLOT_DETAIL_CENTER = (0.062, 0.090)
SLOT_DETAIL_SCALE = (2.0, 1.0)
SLOT_DETAIL_RADIUS_M = 0.010
SLOT_DETAIL_LABEL_XY = (0.062, 0.042)
SLOT_DETAIL_LETTER_OFFSET = (-0.016, 0.004)
SLOT_SKETCHES = ("KnifeSlotReference",)
# Sheet positions in detail E (2:1): the end face prints at y 0.066, the
# shank's inner end at 0.117, the slot's at 0.127, the walls at x 0.051 and
# 0.073. The width stands above the fence, both lengths to its right, clear
# of the plan's 3.00 at x 0.149.
SLOT_KEEP = {
    "KnifeSlotWidth": (0.062, 0.145),
    # Under the 1.19's end-face extension (y 0.0667), right of the detail's
    # circle (x 0.089 at this height): the callout's SEE NOTE 2, SHEET 2 row
    # is too wide for the 29 mm between the circle and the 1.19 line, where
    # SHANK / SEE NOTE 2 / SHEET 2 made three lines of words (farm r17c
    # review, rule 7); one wide row there struck both (review r16).
    "KnifeShankLength": (0.1163, 0.052),
    "KnifeSlotLength": (0.131, 0.106),
}
# Detail E prints on sheet 1 and note 2 on sheet 2, so detail E's flags name
# the sheet (rule 7; farm r17b review). Drawing-side wording: the notes
# module is stamped into the part, so an edit there rebuilds the lever.
INSERT_NOTE_SHEET = "SHEET 2"
# The slot is cut from the top to its floor, which the bonded shank then
# covers: the floor prints as a reference under the slot length, the ridge's
# .06 above C (VIEW F) controlling the seated insert (farm r17d review: the
# slot's depth was nowhere in the package). Two narrow rows clear the front
# view's 3.00 line at x 0.1495.
SLOT_FLOOR_CALLOUT = (
    f"FLOOR ({-KNIFE_SLOT_FLOOR_Y / 25.4:.2f})".replace("(0.", "(.")
    + "\nBELOW AXIS A"
)
CALLOUTS_BELOW = {
    **DIMENSION_CALLOUTS_BELOW,
    **{
        name: f"{DIMENSION_CALLOUTS_BELOW[name]}, {INSERT_NOTE_SHEET}"
        for name in ("KnifeShankLength", "KnifeSlotWidth")
    },
    "KnifeSlotLength": SLOT_FLOOR_CALLOUT,
}
if not all(
    CALLOUTS_BELOW[name].endswith(f"SEE NOTE {INSERT_NOTE}, {INSERT_NOTE_SHEET}")
    for name in ("KnifeShankLength", "KnifeSlotWidth")
):
    raise AssertionError("detail E's callouts must end on note 2's flag")

# The lever's one geometric tolerance (spring-hole pattern position), in mm,
# for its feature declaration; the 20X FCF reads the mapping by key.
(_SPRING_POSITION_MM,) = GEOMETRIC_TOLERANCES_MM.values()
_COSMETIC_THREAD_ANNOTATION = 1  # swAnnotationType_e.swCosmeticThread

# Match the builder's native nominal checks (1e-6 mm), not manufacturing
# deviations or settled-state equality. Equation-driven SI readbacks need not
# equal the requested decimal after SolidWorks' document-unit round trip.
_NATIVE_NOMINAL_TOL_M = 1e-9

# The receiver stations come from the builder's hidden coordinate sketch,
# outside the marked-dimension contract. One native 3X rib-thickness dimension
# sizes both end ribs and the middle rib.
DIMENSIONS_BY_FEATURE: dict[str, set[str]] = {
    **DRAWING_DIMENSIONS,
    "ReceiverCoordinates": {"ReceiverX0", "ReceiverX1", "ReceiverY0"},
    "SpringRowCoordinates": set(SPRING_ROW_LOCATORS),
}


def _top_xy(mx: float, mz: float) -> tuple[float, float]:
    """Sheet (x, y) of a model (X, -Z) point in the top plan view (1:2)."""
    return (
        TOP_CENTER[0] + (mx - _BBOX_CX) * _S / 1000.0,
        _TOP_ORIGIN_Y + mz * _S / 1000.0,
    )


# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame (the build
# docstring's layout: the pivot axis on Z through the origin, the coefficient
# plate along +X, the boss on -X, the plate's thickness in Y; datum B is the
# +Z body end, datum C the plate's top face). A band is the dimension's own
# native band, else the title block's row for its printed places. The
# declarations print nothing.
_SELF = "draw_sm_summing_lever"
_SPEC = "sm_summing_lever_spec"
_CUT = "sm_summing_lever_cut_spec"
_NOTES = "sm_summing_lever_notes"
_BUILD = "build_sm_summing_lever"
_JOINT = "magnifying_bracket_joint_layout"
_FRAME = ((_SPEC, "__frame__"),)
_Y = (0.0, 1.0, 0.0)
_Z = (0.0, 0.0, 1.0)


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


def _places(feature: str, name: str) -> int:
    return DRAWING_PRECISION[feature][name]


def _printed(model: float, feature: str, name: str) -> list[float]:
    return limits(model, _places(feature, name), unit=UNIT)


_KEEP = ((_SPEC, "DRAWING_PRECISION"), (_SPEC, "UNIT"), (_SELF, "TOP_KEEP"))
_FRONT = ((_SPEC, "DRAWING_PRECISION"), (_SPEC, "UNIT"), (_SELF, "FRONT_KEEP"))
# A station between the middle rib and the +Z end rib, clear of both, that
# names one of each family of coplanar or coaxial faces.
_BAY_Z = (RIB_T / 2.0 + RIB_INNER_Z_PLUS) / 2.0
# The ribs' crest is named on the middle rib: each end rib's crest top is
# cut away above its knife insert's shank (owner ruling 2026-12-02, Q29 P).
_MIDDLE_RIB_Z = 0.0

part_metadata(
    fields={
        "material.thickness": (2.0 * RIB_WRAP_R, ((_SPEC, "RIB_WRAP_R"),)),
    },
    model_sources=(
        (_SPEC, "__frame__"),
        (_SPEC, "PLATE_Z_PLUS"),
        (_SPEC, "PLATE_Z_MINUS"),
        (_SPEC, "PLATE_W"),
        (_SPEC, "RIB_WRAP_R"),
    ),
    precision_sources=(
        (_SPEC, "DRAWING_PRECISION"),
        (_CUT, "DRAWING_PRECISION"),
        (_NOTES, "SPRING_TAP_PRECISION"),
        (_NOTES, "COUNTER_TAP_PRECISION"),
        (_NOTES, "BASIC_PLACES"),
    ),
)
# The body's two ends: datum B (+Z) and the 6.25 length from it (TOP_KEEP
# "PlateLength").
requirement(
    "end_b",
    kind="face",
    faces=(PlanarFace(_Z, PLATE_Z_PLUS),),
    requirements=("plane",),
    fields={
        "plane": (_plane("z", PLATE_Z_PLUS), (*_FRAME, (_SPEC, "PLATE_Z_PLUS"))),
        "datum": ("B", ((_SELF, "build"),)),
    },
)
requirement(
    "end_far",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -PLATE_Z_MINUS),),
    requirements=("length",),
    fields={
        "plane": (_plane("z", PLATE_Z_MINUS), (*_FRAME, (_SPEC, "PLATE_Z_MINUS"))),
        "length": (_printed(PLATE_L, "CoefficientsPlate", "PlateLength"), ((_SPEC, "PLATE_L"), *_KEEP)),
        "length_nominal": (PLATE_L, ((_SPEC, "PLATE_L"),)),
        "length_from": ("end_b", ((_SELF, "TOP_KEEP"),)),
    },
    precision={"length": _places("CoefficientsPlate", "PlateLength")},
)
# The coefficient plate: its free edge 1.75 from the pivot axis (TOP_KEEP
# "PlateWidth"), its top face datum C and its .28 thickness (VIEW F,
# BACK_KEEP "PlateThickness").
requirement(
    "plate_edge",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), PLATE_W),),
    requirements=("width",),
    fields={
        "plane": (_plane("x", PLATE_W), (*_FRAME, (_SPEC, "PLATE_W"))),
        "width": (_printed(PLATE_W, "PlateProfile", "PlateWidth"), ((_SPEC, "PLATE_W"), *_KEEP)),
        "width_nominal": (PLATE_W, ((_SPEC, "PLATE_W"),)),
        "width_from": ("pivot_cylinder", ((_SELF, "TOP_KEEP"),)),
    },
    precision={"width": _places("PlateProfile", "PlateWidth")},
)
requirement(
    "plate_top",
    kind="face",
    faces=(PlanarFace(_Y, COEFFICIENT_TOP_Y, contains_x_mm=30.0, contains_z_mm=_BAY_Z),),
    requirements=("plane",),
    fields={
        "plane": (_plane("y", COEFFICIENT_TOP_Y), (*_FRAME, (_SPEC, "COEFFICIENT_TOP_Y"))),
        "datum": ("C", ((_SELF, "_plate_top_datum"),)),
    },
)
requirement(
    "plate_underside",
    kind="face",
    faces=(
        PlanarFace((0.0, -1.0, 0.0), -COEFFICIENT_BOTTOM_Y, contains_x_mm=30.0, contains_z_mm=_BAY_Z),
    ),
    requirements=("thickness",),
    fields={
        "plane": (_plane("y", COEFFICIENT_BOTTOM_Y), (*_FRAME, (_SPEC, "COEFFICIENT_BOTTOM_Y"))),
        "thickness": (
            _printed(COEFFICIENT_T, "PlateProfile", "PlateThickness"),
            ((_SPEC, "COEFFICIENT_T"), (_SPEC, "DRAWING_PRECISION"), (_SPEC, "UNIT"), (_SELF, "BACK_KEEP")),
        ),
        "thickness_nominal": (COEFFICIENT_T, ((_SPEC, "COEFFICIENT_T"),)),
        "thickness_from": ("plate_top", ((_SELF, "BACK_KEEP"),)),
    },
    precision={"thickness": _places("PlateProfile", "PlateThickness")},
)
# The counter web on -X: the plate's two faces carried across the pivot
# (FRONT_KEEP "WebThickness"), its two sides one radius (TOP_KEEP
# "SummationArcRadius") from the boss's Z quadrants to the pivot axis at the
# body ends (DIMENSION_CALLOUTS_BELOW "AnchorOuterDia").
_WEB_ARCS = {
    side: _circumcenter(points[0], points[2], points[1])
    for side, points in SUMMATION_SIDE_POINTS.items()
}
_WEB_ARC_R = math.dist(_WEB_ARCS[1.0], SUMMATION_SIDE_POINTS[1.0][0])
_WEB_SOURCES = ((_BUILD, "SUMMATION_SIDE_POINTS"), (_BUILD, "_circumcenter"))
requirement(
    "web",
    kind="profile",
    faces=(
        PlanarFace(_Y, COUNTER_WEB_T / 2.0, contains_x_mm=-30.0, contains_z_mm=25.0),
        PlanarFace((0.0, -1.0, 0.0), COUNTER_WEB_T / 2.0, contains_x_mm=-30.0, contains_z_mm=25.0),
    ),
    requirements=("thickness", "side_radius"),
    fields={
        "thickness": (
            _printed(COUNTER_WEB_T, "SummationPlate", "WebThickness"),
            ((_SPEC, "COUNTER_WEB_T"), *_FRONT),
        ),
        "thickness_nominal": (COUNTER_WEB_T, ((_SPEC, "COUNTER_WEB_T"),)),
        "side_radius": (
            _printed(_WEB_ARC_R, "SummationPlateProfile", "SummationArcRadius"),
            (*_WEB_SOURCES, *_KEEP),
        ),
        "side_radius_nominal": (_WEB_ARC_R, _WEB_SOURCES),
        "side_plus_centre": ([_WEB_ARCS[1.0][0], 0.0, _WEB_ARCS[1.0][1]], _WEB_SOURCES),
        "side_minus_centre": ([_WEB_ARCS[-1.0][0], 0.0, _WEB_ARCS[-1.0][1]], _WEB_SOURCES),
        "side_callout": (
            DIMENSION_CALLOUTS_BELOW["AnchorOuterDia"], ((_NOTES, "DIMENSION_CALLOUTS_BELOW"),)
        ),
    },
    precision={
        "thickness": _places("SummationPlate", "WebThickness"),
        "side_radius": _places("SummationPlateProfile", "SummationArcRadius"),
    },
)
# The pivot cylinder, Ø1.00 across its band in the plan (TOP_KEEP
# "CylinderDia"), on the knife ridges' axis (datum A).
requirement(
    "pivot_cylinder",
    kind="boss",
    faces=(CylinderFace(CYL_DIA, contains_y_mm=CYL_DIA / 2.0 - 0.5, contains_z_mm=_BAY_Z),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, 0.0], (*_FRAME,)),
        "axis": (_Z, (*_FRAME,)),
        "dia": (_printed(CYL_DIA, "CylinderReference", "CylinderDia"), ((_SPEC, "CYL_DIA"), *_KEEP)),
        "dia_nominal": (CYL_DIA, ((_SPEC, "CYL_DIA"),)),
    },
    precision={"dia": _places("CylinderReference", "CylinderDia")},
)
# The three ribs: one .20 thickness (TOP_KEEP "EdgeRibThickness"), one R.60
# crest about the pivot (FRONT_KEEP "EdgeRibFrontArcR"), flanks tangent to it
# reaching 1.41 along the plate (FRONT_KEEP "RibReach"); the middle rib's
# counter flanks run 11.5° each side of the web to the boss's axis (FRONT_KEEP
# "MiddleRibCounterAngle"). The local corner limit R.13 (TOP_KEEP
# "MilledCornerRadius") holds where a rib wall meets the cylinder and where
# a web side arc meets the cylinder or the boss.
requirement(
    "ribs",
    kind="profile",
    faces=(CylinderFace(2.0 * RIB_WRAP_R, contains_y_mm=RIB_WRAP_R - 0.5, contains_z_mm=_MIDDLE_RIB_Z),),
    requirements=("thickness", "crest_radius", "reach", "corner_r"),
    fields={
        "thickness": (_printed(RIB_T, "EdgeRibFront", "EdgeRibThickness"), ((_SPEC, "RIB_T"), *_KEEP)),
        "thickness_nominal": (RIB_T, ((_SPEC, "RIB_T"),)),
        "count": (3, ((_NOTES, "DIMENSION_PREFIXES"),)),
        # Each rib's two wall stations (Z, mm), low to high: a band each.
        "minus_end_z": (
            [PLATE_Z_MINUS, RIB_INNER_Z_MINUS], ((_SPEC, "PLATE_Z_MINUS"), (_BUILD, "RIB_INNER_Z_MINUS")),
        ),
        "middle_z": ([-RIB_T / 2.0, RIB_T / 2.0], ((_SPEC, "RIB_T"),)),
        "plus_end_z": (
            [RIB_INNER_Z_PLUS, PLATE_Z_PLUS], ((_BUILD, "RIB_INNER_Z_PLUS"), (_SPEC, "PLATE_Z_PLUS")),
        ),
        "crest_radius": (
            _printed(RIB_WRAP_R, "EdgeRibFrontProfile", "EdgeRibFrontArcR"),
            ((_SPEC, "RIB_WRAP_R"), *_FRONT),
        ),
        "crest_radius_nominal": (RIB_WRAP_R, ((_SPEC, "RIB_WRAP_R"),)),
        "reach": (_printed(RIB_REACH, "EdgeRibFrontProfile", "RibReach"), ((_SPEC, "RIB_REACH"), *_FRONT)),
        "reach_nominal": (RIB_REACH, ((_SPEC, "RIB_REACH"),)),
        "reach_from": ("pivot_cylinder", ((_SELF, "FRONT_KEEP"),)),
        "counter_angle_deg": (
            round(COUNTER_FLANK_ANGLE_DEG, _places("MiddleRibProfile", "MiddleRibCounterAngle")),
            ((_SPEC, "COUNTER_FLANK_ANGLE_DEG"), (_SPEC, "DRAWING_PRECISION")),
        ),
        "counter_angle_nominal_deg": (COUNTER_FLANK_ANGLE_DEG, ((_SPEC, "COUNTER_FLANK_ANGLE_DEG"),)),
        "corner_r": (
            _printed(MILLED_CORNER_R, "WebBossCornerFillets", "MilledCornerRadius"),
            ((_CUT, "MILLED_CORNER_R"), (_CUT, "DRAWING_PRECISION"), (_SPEC, "UNIT"), (_SELF, "TOP_KEEP")),
        ),
        "corner_r_nominal": (MILLED_CORNER_R, ((_CUT, "MILLED_CORNER_R"),)),
        "corner_count": (MILLED_CORNER_COUNT, ((_CUT, "MILLED_CORNER_COUNT"),)),
        # Covered material: the crests bound the part in Y.
        "extent_y": ([-RIB_WRAP_R, RIB_WRAP_R], ((_SPEC, "RIB_WRAP_R"),)),
    },
    precision={
        "thickness": _places("EdgeRibFront", "EdgeRibThickness"),
        "crest_radius": _places("EdgeRibFrontProfile", "EdgeRibFrontArcR"),
        "reach": _places("EdgeRibFrontProfile", "RibReach"),
        "corner_r": _places("WebBossCornerFillets", "MilledCornerRadius"),
    },
)
# The counter-spring anchor boss: Ø.75 (TOP_KEEP "AnchorOuterDia"), .75 high
# about the web's mid-plane (FRONT_KEEP "AnchorHeight"), 3.00 from the pivot
# axis and from datum B (the plan's two locations), tapped 10-24 through.
requirement(
    "boss",
    kind="boss",
    faces=(CylinderFace(2.0 * ANCHOR_R),),
    requirements=("dia", "height"),
    fields={
        "at": ([TIP_X, 0.0, 0.0], ((_SPEC, "TIP_X"),)),
        "axis": (_Y, (*_FRAME,)),
        "dia": (_printed(2.0 * ANCHOR_R, "SummationAnchorProfile", "AnchorOuterDia"), ((_SPEC, "ANCHOR_R"), *_KEEP)),
        "dia_nominal": (2.0 * ANCHOR_R, ((_SPEC, "ANCHOR_R"),)),
        "height": (_printed(ANCHOR_H, "SummationAnchor", "AnchorHeight"), ((_SPEC, "ANCHOR_H"), *_FRONT)),
        "height_nominal": (ANCHOR_H, ((_SPEC, "ANCHOR_H"),)),
        "from_axis_ref": (-TIP_X, ((_SPEC, "TIP_X"), (_SELF, "build"))),
        "from_end_b_ref": (PLATE_Z_PLUS, ((_SPEC, "PLATE_Z_PLUS"), (_SELF, "build"))),
        "extent_x": ([TIP_X - ANCHOR_R, TIP_X + ANCHOR_R], ((_SPEC, "TIP_X"), (_SPEC, "ANCHOR_R"))),
    },
    precision={
        "dia": _places("SummationAnchorProfile", "AnchorOuterDia"),
        "height": _places("SummationAnchor", "AnchorHeight"),
    },
)
requirement(
    "boss_tap",
    kind="threaded_hole",
    faces=(CylinderFace(2.0 * COUNTER_R),),
    requirements=("thread", "dia", "thru"),
    fields={
        "at": ([TIP_X, 0.0, 0.0], ((_SPEC, "TIP_X"),)),
        "axis": (_Y, (*_FRAME,)),
        "thread": (
            f"{COUNTER_HOLE_SPEC.size.lstrip('#')} UNC-{COUNTER_HOLE_SPEC.thread_class}",
            ((_SPEC, "COUNTER_HOLE_SPEC"),),
        ),
        "dia": (
            drilled_limits(2.0 * COUNTER_R, COUNTER_TAP_PRECISION["hw-thrutapdrldia"], unit=UNIT),
            ((_SPEC, "COUNTER_HOLE_SPEC"), (_SPEC, "UNIT"), (_NOTES, "COUNTER_TAP_PRECISION")),
        ),
        "nominal_dia": (2.0 * COUNTER_R, ((_SPEC, "COUNTER_HOLE_SPEC"),)),
        "thru": (True, ((_SELF, "build"),)),
    },
    precision={"dia": COUNTER_TAP_PRECISION["hw-thrutapdrldia"]},
)
# The 20 spring-anchor taps: 6-32 through the plate on one BASIC row 1.5689
# from datum A, the last .2914 from datum B, 19 pitches of .3000 (TOP_KEEP
# "SpringRowX", "SpringStartZ", "SpringPitch"), position Ø.010 to A, B, C;
# the plate leaves .22 of full thread (SPRING_TAP_CALLOUT_BELOW).
_SPRING_Z = tuple(HOLE_Z_FIRST + CHANNEL_PITCH * index for index in range(HOLE_COUNT))
requirement(
    "spring_taps",
    kind="threaded_hole",
    faces=tuple(
        CylinderFace(HOLE_DIA, contains_x_mm=HOLE_X, contains_z_mm=z) for z in _SPRING_Z
    ),
    requirements=("thread", "dia", "thru", "position_dia"),
    fields={
        "at": ([HOLE_X, 0.0, HOLE_Z_LAST], ((_SPEC, "HOLE_X"), (_SPEC, "HOLE_Z_LAST"))),
        "axis": (_Y, (*_FRAME,)),
        "count": (HOLE_COUNT, ((_SPEC, "HOLE_COUNT"),)),
        "thread": (
            f"{HOLE_SPEC.size.lstrip('#')} UNC-{HOLE_SPEC.thread_class}", ((_SPEC, "HOLE_SPEC"),)
        ),
        "dia": (
            drilled_limits(HOLE_DIA, SPRING_TAP_PRECISION["hw-thrutapdrldia"], unit=UNIT),
            ((_SPEC, "HOLE_SPEC"), (_SPEC, "UNIT"), (_NOTES, "SPRING_TAP_PRECISION")),
        ),
        "nominal_dia": (HOLE_DIA, ((_SPEC, "HOLE_SPEC"),)),
        "thru": (True, ((_SELF, "build"),)),
        "row_basic": (HOLE_X, ((_SPEC, "HOLE_X"), (_NOTES, "BASIC_PLACES"))),
        "row_from": ("pivot_cylinder", ((_SELF, "TOP_KEEP"),)),
        "start_basic": (HOLE_END_OFFSET_LAST, ((_SPEC, "HOLE_END_OFFSET_LAST"), (_NOTES, "BASIC_PLACES"))),
        "start_from": ("end_b", ((_SELF, "TOP_KEEP"),)),
        "pitch_basic": (CHANNEL_PITCH, ((_SPEC, "CHANNEL_PITCH"), (_NOTES, "BASIC_PLACES"))),
        "position_dia": (
            _SPRING_POSITION_MM,
            ((_SPEC, "GEOMETRIC_TOLERANCES_MM"), (_SPEC, "GEOMETRIC_TOLERANCES_IN")),
        ),
        "position_datums": (["A", "B", "C"], ((_SELF, "build"),)),
        "full_thread_note": (SPRING_TAP_CALLOUT_BELOW, ((_NOTES, "SPRING_TAP_CALLOUT_BELOW"),)),
    },
    precision={"dia": SPRING_TAP_PRECISION["hw-thrutapdrldia"]},
)
# The two blind 2-56 taps in the -Z end for the magnifying bracket, spotted
# through its holes at assembly (BRACKET_TAP_CALLOUT_PROCESS): the stations
# print REF.
requirement(
    "bracket_taps",
    kind="threaded_hole",
    faces=tuple(CylinderFace(TAP_DRILL_DIA, contains_x_mm=x) for x, _y, _z in LEVER_HOLE_POINTS),
    requirements=("process",),
    fields={
        "axis": (_Z, (*_FRAME,)),
        "at": (list(LEVER_HOLE_POINTS[0]), ((_JOINT, "LEVER_HOLE_POINTS"),)),
        "count": (len(LEVER_HOLE_POINTS), ((_JOINT, "LEVER_HOLE_POINTS"),)),
        "process": (
            BRACKET_TAP_CALLOUT_PROCESS.strip(), ((_NOTES, "BRACKET_TAP_CALLOUT_PROCESS"),)
        ),
    },
)
# Each knife stub: .86 beyond its body end (TOP_KEEP "KnifeStubLength"), a
# vertex-up hexagon .318 across its sides (reference) and .404 over its
# vertices, the ridge .159 +/-.002 from each side, each upper flank 122.4° to
# its side, the ridge round R.004 MAX (Detail D).
# VIEW F's ridge-above-C location prints at the sheet's default two places.
KNIFE_HEIGHT_PLACES = 2
requirement(
    "knife_stubs",
    kind="profile",
    faces=(
        PlanarFace(_Z, HEX_Z_OUTER_PLUS),
        PlanarFace((0.0, 0.0, -1.0), -HEX_Z_OUTER_MINUS),
    ),
    requirements=("length", "height", "ridge_from_side", "ridge_r_max", "ridge_above_c", "root_r_max"),
    fields={
        "count": (2, ((_NOTES, "DIMENSION_PREFIXES"),)),
        "length": (_printed(HEX_DEPTH, "KnifeStubReference", "KnifeStubLength"), ((_SPEC, "HEX_DEPTH"), *_KEEP)),
        "length_nominal": (HEX_DEPTH, ((_SPEC, "HEX_DEPTH"),)),
        "width_ref": (HEX_W, ((_SPEC, "HEX_W"),)),
        "height": (
            _printed(HEX_H, "KnifeEnvelopeReference", "HexHeight"),
            ((_SPEC, "HEX_H"), (_SPEC, "DRAWING_PRECISION"), (_SPEC, "UNIT"), (_SELF, "DETAIL_KEEP")),
        ),
        "height_nominal": (HEX_H, ((_SPEC, "HEX_H"),)),
        "ridge_from_side": (
            [RIDGE_FROM_SIDE - RIDGE_FROM_SIDE_TOL, RIDGE_FROM_SIDE + RIDGE_FROM_SIDE_TOL],
            ((_SPEC, "RIDGE_FROM_SIDE"), (_SPEC, "RIDGE_FROM_SIDE_TOL")),
        ),
        "ridge_from_side_nominal": (RIDGE_FROM_SIDE, ((_SPEC, "RIDGE_FROM_SIDE"),)),
        "flank_to_side_deg": (KNIFE_FLANK_TO_SIDE_DEG, ((_SPEC, "KNIFE_FLANK_TO_SIDE_DEG"),)),
        "ridge_r_max": (KNIFE_RIDGE_R, ((_SPEC, "KNIFE_RIDGE_R"),)),
        # The stub-to-shoulder root, printed under the stub length (KnifeStubLength).
        "root_r_max": (
            KNIFE_STUB_ROOT_R_MAX, ((_NOTES, "KNIFE_STUB_ROOT_R_MAX"), (_NOTES, "DIMENSION_CALLOUTS_BELOW")),
        ),
        "ridge_at": ([0.0, HEX_H / 2.0, 0.0], ((_SPEC, "HEX_H"),)),
        # VIEW F's .06: the theoretical ridge above datum C (the plate's top),
        # at the sheet's two places (_knife_height_location_check).
        "ridge_above_c": (
            limits(HEX_H / 2.0 - COEFFICIENT_TOP_Y, KNIFE_HEIGHT_PLACES, unit=UNIT),
            ((_SPEC, "HEX_H"), (_SPEC, "COEFFICIENT_TOP_Y"), (_SPEC, "UNIT"), (_SELF, "KNIFE_HEIGHT_PLACES")),
        ),
        "ridge_above_c_nominal": (
            HEX_H / 2.0 - COEFFICIENT_TOP_Y, ((_SPEC, "HEX_H"), (_SPEC, "COEFFICIENT_TOP_Y")),
        ),
        "datum": ("A", ((_SELF, "_ridge_datum"),)),
        "seat_note": (DRAWING_NOTES, ((_NOTES, "DRAWING_NOTES"),)),
        "extent_z": ([HEX_Z_OUTER_MINUS, HEX_Z_OUTER_PLUS], ((_SPEC, "HEX_Z_OUTER_MINUS"), (_SPEC, "HEX_Z_OUTER_PLUS"))),
    },
    precision={
        "length": _places("KnifeStubReference", "KnifeStubLength"),
        "height": _places("KnifeEnvelopeReference", "HexHeight"),
        "ridge_from_side": _places("KnifeEnvelopeReference", "RidgeFromLeft"),
        "ridge_above_c": KNIFE_HEIGHT_PLACES,
    },
)
# Each knife-insert slot (detail E, the +Z one; both one cut): .44 wide
# (SLOT_KEEP "KnifeSlotWidth"), 1.19 from the end face (KnifeSlotLength), its
# floor .22 below the pivot axis and its inner corners R.19 MAX (note 2); the
# insert's shank 1.00 from the end face (KnifeShankLength), square to the slot
# less the bonded clearance, cut from the .500 4140 HT bar, the two ridges in
# line within .004 after the cure (note 2).
_SLOT_SOURCES = ((_CUT, "DRAWING_PRECISION"), (_SPEC, "UNIT"), (_SELF, "SLOT_KEEP"))
# VIEW F's ridge-to-plate-side-wall location (_knife_wall_location_check):
# the shank's half-width, +/-RIDGE_FROM_SIDE_TOL, at three places.
KNIFE_WALL_PLACES = 3
_RIDGE_FROM_WALL = KNIFE_SLOT_W / 2.0
requirement(
    "knife_slots",
    kind="slot",
    faces=(
        PlanarFace(_Z, KNIFE_SLOT_ENDS[0][1]),
        PlanarFace((0.0, 0.0, -1.0), -KNIFE_SLOT_ENDS[1][1]),
        *(
            PlanarFace(
                _Y, KNIFE_SHANK_TOP_Y, contains_x_mm=0.0,
                contains_z_mm=(end_z + shank_z) / 2.0,
            )
            for end_z, _inner_z, shank_z in KNIFE_SLOT_ENDS
        ),
    ),
    requirements=("width", "length", "shank_length", "ridge_from_wall", "shank_clearance"),
    fields={
        "count": (len(KNIFE_SLOT_ENDS), ((_CUT, "KNIFE_SLOT_ENDS"),)),
        "axis": (_Y, (*_FRAME,)),
        "width": (
            _printed(KNIFE_SLOT_W, "KnifeSlotReference", "KnifeSlotWidth"),
            ((_CUT, "KNIFE_SLOT_W"), *_SLOT_SOURCES),
        ),
        "width_nominal": (KNIFE_SLOT_W, ((_CUT, "KNIFE_SLOT_W"),)),
        "length": (
            _printed(KNIFE_SLOT_L, "KnifeSlotReference", "KnifeSlotLength"),
            ((_CUT, "KNIFE_SLOT_L"), *_SLOT_SOURCES),
        ),
        "length_nominal": (KNIFE_SLOT_L, ((_CUT, "KNIFE_SLOT_L"),)),
        "length_from": ("end_b", ((_SELF, "SLOT_KEEP"),)),
        "shank_length": (
            _printed(KNIFE_SHANK_L, "KnifeSlotReference", "KnifeShankLength"),
            ((_CUT, "KNIFE_SHANK_L"), *_SLOT_SOURCES),
        ),
        "shank_length_nominal": (KNIFE_SHANK_L, ((_CUT, "KNIFE_SHANK_L"),)),
        "floor_y": (KNIFE_SLOT_FLOOR_Y, ((_CUT, "KNIFE_SLOT_FLOOR_Y"),)),
        "shank_top_y": (KNIFE_SHANK_TOP_Y, ((_CUT, "KNIFE_SHANK_TOP_Y"),)),
        "end_r_max": (KNIFE_SLOT_END_R_MAX, ((_CUT, "KNIFE_SLOT_END_R_MAX"),)),
        # Each slot's inner end and its shank's inner end (Z, mm); the slot
        # opens on its body end (end_b, end_far).
        "plus_inner_z": (KNIFE_SLOT_ENDS[0][1], ((_CUT, "KNIFE_SLOT_ENDS"),)),
        "plus_shank_inner_z": (KNIFE_SLOT_ENDS[0][2], ((_CUT, "KNIFE_SLOT_ENDS"),)),
        "minus_inner_z": (KNIFE_SLOT_ENDS[1][1], ((_CUT, "KNIFE_SLOT_ENDS"),)),
        "minus_shank_inner_z": (KNIFE_SLOT_ENDS[1][2], ((_CUT, "KNIFE_SLOT_ENDS"),)),
        "insert_bar_dia": (KNIFE_INSERT_BAR_DIA, ((_CUT, "KNIFE_INSERT_BAR_DIA"),)),
        "shank_clearance": (list(KNIFE_SHANK_CLEARANCE), ((_CUT, "KNIFE_SHANK_CLEARANCE"),)),
        "ridges_in_line": (KNIFE_RIDGES_IN_LINE, ((_CUT, "KNIFE_RIDGES_IN_LINE"),)),
        "ridge_from_wall": (
            [_RIDGE_FROM_WALL - RIDGE_FROM_SIDE_TOL, _RIDGE_FROM_WALL + RIDGE_FROM_SIDE_TOL],
            ((_CUT, "KNIFE_SLOT_W"), (_SPEC, "RIDGE_FROM_SIDE_TOL"), (_SELF, "KNIFE_WALL_PLACES")),
        ),
        "ridge_from_wall_nominal": (_RIDGE_FROM_WALL, ((_CUT, "KNIFE_SLOT_W"),)),
        "ridge_from_wall_side": ("plate-side slot wall", ((_SELF, "_knife_wall_location_check"),)),
        "insert_note": (INSERT_NOTE, ((_NOTES, "INSERT_NOTE"),)),
        "detail": (SLOT_DETAIL_LETTER, ((_NOTES, "SLOT_DETAIL_LETTER"),)),
    },
    precision={
        "width": _places("KnifeSlotReference", "KnifeSlotWidth"),
        "length": _places("KnifeSlotReference", "KnifeSlotLength"),
        "shank_length": _places("KnifeSlotReference", "KnifeShankLength"),
        "ridge_from_wall": KNIFE_WALL_PLACES,
        "shank_clearance": KNIFE_SHANK_CLEARANCE_PLACES,
    },
)


def _end_face_edge(edges: ViewEdges, *, x_mm: float) -> ViewEdge:
    """The one visible line of the +Z end face crossing model ``x_mm``.

    The plan shows the common positive rib's outer top edge up to its
    tangent blend into the coefficient plate. Beyond the blend the actual
    plate-top edge is visible. Inboard flange and underside edges cannot
    substitute for this outer end face.
    """
    z_mm = PLATE_Z_PLUS
    matches = [
        item
        for item in edges.lines
        if all(abs(point[2] - z_mm) < 1e-6 and point[1] > -1e-6 for point in item.line)
        and min(point[0] for point in item.line) - 1e-6 <= x_mm
        and x_mm <= max(point[0] for point in item.line) + 1e-6
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"summing lever +Z end face: expected one visible line at z={z_mm:g} "
            f"spanning x={x_mm:g} in the {edges.label!r} scan, found "
            f"{[item.line for item in matches]}"
        )
    return matches[0]


def _boss_face_location_check(adapter: Any, front: Any) -> Callable[[], None]:
    """Locate the boss from two actual Y faces, not the plate midplane.

    The +Y boss rim is edge-on in VIEW G; its native circle still identifies
    the real end face Y=ANCHOR_H/2. The other pick is the coefficient top's
    straight +Z end edge, beyond the rib reach, at Y=COEFFICIENT_TOP_Y.
    The builder independently proves the counterweb's actual top is flush
    with that plate top. Together with the imported boss height and web
    thickness, this closes the face graph without a construction datum.
    """
    label = "boss upper face above coefficient top"
    edges = scan_view_edges(front, label="VIEW G face locations")
    boss = edges.circle_at(
        (TIP_X, ANCHOR_H / 2.0, 0.0), ANCHOR_R,
        axis=(0.0, 1.0, 0.0), label="boss upper-face rim",
    )
    plate_point = (
        (RIB_REACH + PLATE_W) / 2.0, COEFFICIENT_TOP_Y, PLATE_Z_PLUS,
    )
    plate = edges.exact_line_through(plate_point, label="coefficient top end edge")
    points_mm = (
        (TIP_X, ANCHOR_H / 2.0, ANCHOR_R),
        plate_point,
    )
    expected_mm = ANCHOR_H / 2.0 - COEFFICIENT_TOP_Y
    if expected_mm <= 0.0 or not math.isclose(
        COUNTER_WEB_T / 2.0, COEFFICIENT_TOP_Y, abs_tol=1e-9,
    ):
        raise RuntimeError(f"{label}: source face graph is not upper/flush")

    def project_faces() -> list[tuple[float, float]]:
        points = model_points_in_view(
            adapter, front,
            [tuple(value / 1000.0 for value in point) for point in points_mm],
            label=label,
        )
        scale = tuple(_early_bound(front, "IView").ScaleRatio)
        if len(scale) != 2 or any(
            type(value) not in (int, float) or not math.isfinite(value) or value <= 0.0
            for value in scale
        ):
            raise RuntimeError(f"{label}: invalid native view scale {scale!r}")
        projected_rise = points[0][1] - points[1][1]
        if not math.isclose(
            projected_rise, expected_mm / 1000.0 * scale[0] / scale[1],
            rel_tol=0.0, abs_tol=1e-8,
        ):
            raise RuntimeError(
                f"{label}: VIEW G does not project the actual boss top above the plate top"
            )
        return points

    boss_xy, plate_xy = project_faces()
    dimension = add_edge_dimension(
        adapter, front, p0=boss_xy, p1=plate_xy,
        text_xy=BOSS_FACE_LOCATION_XY, label=label, orientation="vertical",
        entities=(boss.edge, plate.edge),
    )

    def check_faces() -> None:
        drawing = _early_bound(adapter.currentModel, "IDrawingDoc")
        if drawing.ActivateSheet(SHEET_NAMES[0]) is not True:
            raise RuntimeError(f"{label}: cannot activate its native owner sheet")
        project_faces()
        measured = assert_dimension_measures(
            adapter, dimension, expected_mm=expected_mm, label=label,
            entities=(boss.edge, plate.edge),
        )
        display = _early_bound(dimension, "IDisplayDimension")
        native = _early_bound(display.GetDimension2(0), "IDimension")
        tolerance = _early_bound(native.Tolerance, "IDimensionTolerance")
        places = display.GetPrimaryPrecision2()
        if places == -2:  # swPrecisionFollowsDocumentSetting
            extension = _early_bound(adapter.currentModel.Extension, "IModelDocExtension")
            # Same linear-document precision readback as draw_ch_pivot_bracket.
            places = extension.GetUserPreferenceInteger(24, 206)
        if places != 2 or tolerance.Type != 0:  # ordinary .XX, no explicit band
            raise RuntimeError(f"{label}: lost ordinary two-place title-block control")
        _telemetry.success(f"{label}: native face-attached {measured:.6f} mm at .XX")

    check_faces()
    return check_faces


def _theoretical_knife_vertex_in_view(
    adapter: Any, view: Any,
) -> tuple[Any, tuple[float, float, float]]:
    """Map the existing height.end used by Detail D's two ridge dimensions.

    The round removed the solid sharp. Do not substitute its crest, circle
    centre or a new drawing point for this native model-reference endpoint.
    """
    label = "theoretical knife vertex"
    view = _early_bound(view, "IView")
    model = view.ReferencedDocument
    if model is None:
        raise RuntimeError(f"{label}: VIEW F has no source part")
    raw = _early_bound(model, "IPartDoc").FeatureByName("KnifeEnvelopeReference")
    if raw is None:
        raise RuntimeError(f"{label}: missing native KnifeEnvelopeReference")
    sketch = _early_bound(_early_bound(raw, "IFeature").GetSpecificFeature2(), "ISketch")
    expected = (_metres((0.0, -HEX_H / 2.0, 0.0)), _metres((0.0, HEX_H / 2.0, 0.0)))
    matches = []
    for raw_segment in sketch.GetSketchSegments() or ():
        segment = _early_bound(raw_segment, "ISketchSegment")
        if segment.GetType() != 0 or segment.ConstructionGeometry is not True:
            continue
        line = _early_bound(segment, "ISketchLine")
        points = (line.GetStartPoint2(), line.GetEndPoint2())
        if any(point is None for point in points):
            raise RuntimeError(f"{label}: native construction line has a null endpoint")
        bound = tuple(_early_bound(point, "ISketchPoint") for point in points)
        coordinates = tuple(tuple(float(getattr(point, axis)) for axis in "XYZ") for point in bound)
        if all(
            all(math.isfinite(value) for value in actual)
            and math.dist(actual, wanted) <= 1e-10
            for actual, wanted in zip(coordinates, expected)
        ):
            matches.append(bound[1])
    if len(matches) != 1:
        raise RuntimeError(f"{label}: expected one native height.end, found {len(matches)}")
    vertex = matches[0]
    if adapter.swApp.IsSame(vertex.GetSketch(), sketch) != 1:
        raise RuntimeError(f"{label}: endpoint does not belong to its source sketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    inverse = _early_bound(transform.Inverse(), "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    local = tuple(float(getattr(vertex, axis)) for axis in "XYZ")
    point = _early_bound(utility.CreatePoint(double_array(local)), "IMathPoint")
    model_point = _early_bound(point.MultiplyTransform(inverse), "IMathPoint")
    xyz = tuple(float(value) for value in model_point.ArrayData)
    if (
        len(xyz) != 3 or not all(math.isfinite(value) for value in xyz)
        or math.dist(xyz, expected[1]) > 1e-10
    ):
        raise RuntimeError(f"{label}: source height.end is not the model-space sharp {xyz!r}")
    mapped = view.GetCorresponding(vertex)
    if mapped is None:
        raise RuntimeError(f"{label}: native height.end has no VIEW F correspondence")
    return _early_bound(mapped, "ISketchPoint"), xyz


@_telemetry.traced("drawing.knife_height_location")
def _knife_height_location_check(adapter: Any, back: Any) -> Callable[[], None]:
    """One ordinary native VIEW F location from the theoretical ridge to plate top."""
    _telemetry.annotate(dimensions=1, references=2)
    label = "coefficient top below theoretical knife vertex"
    draw = _early_bound(adapter.currentModel, "IModelDoc2")
    drawing = _early_bound(draw, "IDrawingDoc")
    view = _early_bound(back, "IView")
    expected_mm = HEX_H / 2.0 - COEFFICIENT_TOP_Y
    plate_point = ((RIB_REACH + PLATE_W) / 2.0, COEFFICIENT_TOP_Y, PLATE_Z_MINUS)

    def references() -> tuple[Any, Any]:
        vertex, xyz = _theoretical_knife_vertex_in_view(adapter, view)
        plate = scan_view_edges(view, label=label).exact_line_through(
            plate_point, label="VIEW F coefficient top end edge",
        )
        projected = model_points_in_view(
            adapter, view, (xyz, _metres(plate_point)), label=label,
        )
        if tuple(view.ScaleRatio) != (1.0, 1.0) or not math.isclose(
            projected[0][1] - projected[1][1], expected_mm / 1000.0,
            rel_tol=0.0, abs_tol=1e-8,
        ):
            raise RuntimeError(f"{label}: VIEW F does not project the actual sharp above plate top")
        return vertex, plate.edge

    vertex, plate = references()
    if drawing.ActivateView(view_name(adapter, view)) is not True:
        raise RuntimeError(f"{label}: cannot activate VIEW F")
    draw.ClearSelection2(True)
    manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    selection = _early_bound(manager.CreateSelectData(), "ISelectData")
    selection.View = view
    try:
        for index, (entity, interface) in enumerate(((vertex, "ISketchPoint"), (plate, "IEntity"))):
            if (
                _early_bound(entity, interface).Select4(index > 0, selection) is not True
                or manager.GetSelectedObjectCount2(-1) != index + 1
            ):
                raise RuntimeError(f"{label}: native {interface} selection failed")
        raw_dimension = draw.AddVerticalDimension2(*KNIFE_HEIGHT_LOCATION_XY, 0.0)
    finally:
        draw.ClearSelection2(True)
    if raw_dimension is None:
        raise RuntimeError(f"{label}: native vertical dimension was not created")
    display = _early_bound(raw_dimension, "IDisplayDimension")
    annotation = _early_bound(display.GetAnnotation(), "IAnnotation")

    def check_height() -> None:
        if drawing.ActivateSheet(SHEET_NAMES[1]) is not True:
            raise RuntimeError(f"{label}: cannot activate its native owner sheet")
        vertex, plate = references()
        measured = assert_dimension_measures(
            adapter, display, expected_mm=expected_mm, label=label,
            entities=(vertex, plate), entity_types=("SKETCHPOINT", "EDGE"),
        )
        count = view.GetAnnotationCount()
        owned = view.GetAnnotations()
        if (
            type(count) is not int or not isinstance(owned, (tuple, list)) or len(owned) != count
            or sum(adapter.swApp.IsSame(item, annotation) == 1 for item in owned) != 1
            or annotation.OwnerType != 0 or annotation.Visible != 1
            or adapter.swApp.IsSame(_early_bound(annotation.Owner, "IView"), view) != 1
        ):
            raise RuntimeError(f"{label}: native dimension is not visible and owned by VIEW F")
        native = _early_bound(display.GetDimension2(0), "IDimension")
        tolerance = _early_bound(native.Tolerance, "IDimensionTolerance")
        places = display.GetPrimaryPrecision2()
        if places == -2:
            extension = _early_bound(draw.Extension, "IModelDocExtension")
            places = extension.GetUserPreferenceInteger(24, 206)
        if places != KNIFE_HEIGHT_PLACES or tolerance.Type != 0:
            raise RuntimeError(f"{label}: lost ordinary two-place title-block control")
        _telemetry.success(f"{label}: native sharp/face-attached {measured:.6f} mm at .XX")

    check_height()
    return check_height


# VIEW F: the -Z ridge's lateral place from the slot's plate-side wall, the
# insert shank's bonded face (machinist review r16: nothing tied the stub to a
# shank face). The text stands above the rib and right of the slot, below the
# (1.120) station's line, offset from the projected sharp.
KNIFE_WALL_TEXT_OFFSET = (0.018, 0.0145)


@_telemetry.traced("drawing.knife_wall_location")
def _knife_wall_location_check(adapter: Any, back: Any) -> Callable[[], None]:
    """One native VIEW F location, theoretical ridge to the plate-side slot
    wall, ``.219 ±.002``: the band N-03 registers (each ridge kept to
    RIDGE_FROM_SIDE_TOL of its wall holds N-02's in-line budget)."""
    label = "knife ridge from plate-side slot wall"
    draw = _early_bound(adapter.currentModel, "IModelDoc2")
    drawing = _early_bound(draw, "IDrawingDoc")
    view = _early_bound(back, "IView")
    expected_mm = KNIFE_SLOT_W / 2.0
    wall_point = (KNIFE_SLOT_W / 2.0, KNIFE_SHANK_TOP_Y + 2.0, PLATE_Z_MINUS)

    def references() -> tuple[Any, Any, tuple[float, float]]:
        vertex, xyz = _theoretical_knife_vertex_in_view(adapter, view)
        wall = scan_view_edges(view, label=label).exact_line_through(
            wall_point, label="VIEW F plate-side slot wall",
        )
        projected = model_points_in_view(
            adapter, view, (xyz, _metres(wall_point)), label=label,
        )
        if not math.isclose(
            abs(projected[0][0] - projected[1][0]), expected_mm / 1000.0,
            rel_tol=0.0, abs_tol=1e-8,
        ):
            raise RuntimeError(f"{label}: VIEW F does not project the wall beside the sharp")
        return vertex, wall.edge, projected[0]

    vertex, wall, sharp_xy = references()
    if drawing.ActivateView(view_name(adapter, view)) is not True:
        raise RuntimeError(f"{label}: cannot activate VIEW F")
    draw.ClearSelection2(True)
    manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    selection = _early_bound(manager.CreateSelectData(), "ISelectData")
    selection.View = view
    try:
        for index, (entity, interface) in enumerate(((vertex, "ISketchPoint"), (wall, "IEntity"))):
            if (
                _early_bound(entity, interface).Select4(index > 0, selection) is not True
                or manager.GetSelectedObjectCount2(-1) != index + 1
            ):
                raise RuntimeError(f"{label}: native {interface} selection failed")
        raw_dimension = draw.AddHorizontalDimension2(
            sharp_xy[0] + KNIFE_WALL_TEXT_OFFSET[0], sharp_xy[1] + KNIFE_WALL_TEXT_OFFSET[1], 0.0,
        )
    finally:
        draw.ClearSelection2(True)
    if raw_dimension is None:
        raise RuntimeError(f"{label}: native horizontal dimension was not created")
    display = _early_bound(raw_dimension, "IDisplayDimension")
    native = _early_bound(display.GetDimension2(0), "IDimension")
    tolerance = _early_bound(native.Tolerance, "IDimensionTolerance")
    band_m = RIDGE_FROM_SIDE_TOL / 1000.0
    tolerance.Type = 4  # swTolType_e.swTolSYMMETRIC
    if not tolerance.SetValues(-band_m, band_m):
        raise RuntimeError(f"{label}: SetValues rejected the symmetric band")
    display.SetPrecision3(KNIFE_WALL_PLACES, -1, KNIFE_WALL_PLACES, -1)
    annotation = _early_bound(display.GetAnnotation(), "IAnnotation")

    def check_wall() -> None:
        if drawing.ActivateSheet(SHEET_NAMES[1]) is not True:
            raise RuntimeError(f"{label}: cannot activate its native owner sheet")
        vertex, wall, _ = references()
        measured = assert_dimension_measures(
            adapter, display, expected_mm=expected_mm, label=label,
            entities=(vertex, wall), entity_types=("SKETCHPOINT", "EDGE"),
        )
        owned = view.GetAnnotations()
        if (
            not isinstance(owned, (tuple, list))
            or sum(adapter.swApp.IsSame(item, annotation) == 1 for item in owned) != 1
            or annotation.Visible != 1
        ):
            raise RuntimeError(f"{label}: native dimension is not visible and owned by VIEW F")
        tol = _early_bound(
            _early_bound(display.GetDimension2(0), "IDimension").Tolerance, "IDimensionTolerance"
        )
        if (
            int(tol.Type) != 4
            or abs(float(tol.GetMinValue()) + band_m) > 1e-9
            or abs(float(tol.GetMaxValue()) - band_m) > 1e-9
            or display.GetPrimaryPrecision2() != KNIFE_WALL_PLACES
        ):
            raise RuntimeError(f"{label}: lost its .XXX symmetric band")
        _telemetry.success(f"{label}: native {measured:.6f} mm, band {RIDGE_FROM_SIDE_TOL} mm")

    check_wall()
    return check_wall


# The Material cell's linked note wraps at about 155 pt, and the two-material
# value is about 202 pt at the template's height: its second row printed over
# DRAWN PER ASME Y14.100 (machinist review r16). The supplier screws' title-cell
# fitter lowers that one note's height until the whole value sits on one row of
# its ruled cell, on each sheet; the registry value is unchanged. The wrap
# stays put in sheet space while the text shrinks: farm run
# 20261205T001122258Z-765b643e (drawing.purchased_title_fit.candidate) read the
# value's first row 57.05 mm wide at 2.0 mm, "HT" alone on the second, the
# wrap between 56.4 and 58.2 mm, so the whole 59.9 mm value needs 1.88 mm or
# less. The floor is 1.8 mm, still above the title block's own tolerance text.
MATERIAL_NOTE_FLOOR_M = 0.0018


def _fit_material_notes(adapter: Any) -> Callable[[], None]:
    """Fit each sheet's linked Material note on one row; return the recheck."""
    draw = _early_bound(adapter.currentModel, "IModelDoc2")
    drawing = _early_bound(draw, "IDrawingDoc")
    material = property_link("Material")
    checks = []
    for sheet_name in SHEET_NAMES:
        if drawing.ActivateSheet(sheet_name) is not True:
            raise RuntimeError(f"material fit: cannot activate {sheet_name!r}")
        rebuild_drawing(adapter, label=f"{sheet_name} title-block material fit")
        sheet = _early_bound(drawing.GetCurrentSheet(), "ISheet")
        sheet_view = _early_bound(drawing.GetFirstView(), "IView")
        found = []
        note = sheet_view.GetFirstNote2()
        while note is not None:
            note = _early_bound(note, "INote")
            if source_property_expression(str(note.PropertyLinkedText)) == material:
                found.append(note)
            note = note.GetNext()
        if len(found) != 1:
            raise RuntimeError(f"material fit: {sheet_name!r} has {len(found)} Material notes")
        check = _fit_title_note(
            adapter, draw, sheet, found[0],
            label=f"{PART_STEM} {sheet_name} Material", minimum=MATERIAL_NOTE_FLOOR_M,
        )
        checks.append((sheet_name, check))

    def settled() -> None:
        for sheet_name, check in checks:
            if drawing.ActivateSheet(sheet_name) is not True:
                raise RuntimeError(f"material fit: cannot activate {sheet_name!r}")
            check()

    return settled


def _knife_detail(adapter: Any, back: Any) -> Any:
    """The complete native 10:1 knife envelope and ridge-round detail."""
    return _detail_view(
        adapter,
        back,
        centre_mm=(0.0, 0.0, HEX_Z_OUTER_MINUS),
        radius_m=DETAIL_RADIUS_MM / 1000.0,
        at_xy=DETAIL_CENTER,
        scale=DETAIL_SCALE,
        letter=DETAIL_LETTER,
        label_xy=DETAIL_LABEL_XY,
        letter_offset=DETAIL_LETTER_OFFSET,
        label="knife detail",
    )


def _detail_view(
    adapter: Any,
    parent_view: Any,
    *,
    centre_mm: tuple[float, float, float],
    radius_m: float,
    at_xy: tuple[float, float],
    scale: tuple[float, float],
    letter: str,
    label_xy: tuple[float, float],
    letter_offset: tuple[float, float],
    label: str,
) -> Any:
    """A native detail of ``parent_view``: its fence, ``radius_m`` on the
    sheet, round model point ``centre_mm``; the view centred on ``at_xy``,
    its label at ``label_xy``, the parent circle's letter ``letter_offset``
    from the fence centre, each position read back."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    parent = _early_bound(parent_view, "IView")
    if not drawing.ActivateView(view_name(adapter, parent_view)):
        raise RuntimeError(f"failed to activate the {label}'s parent")
    draw.ClearSelection2(True)
    center = model_point_in_view(
        adapter, parent_view, _metres(centre_mm), label=f"{label} centre"
    )
    # The fence is drawn in sheet space on the parent.
    radius = radius_m
    sketch = _early_bound(parent.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (center, (center[0] + radius, center[1])):
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    # Write directly to the database so sketch inference cannot snap the fence
    # centre or rim onto the hex flats.
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        fence = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if fence is None:
        raise RuntimeError(f"failed to create the {label} fence")
    arc = _early_bound(fence, "ISketchArc")
    fence_centre = _early_bound(arc.GetCenterPoint2(), "ISketchPoint")
    placed_centre = (float(fence_centre.X), float(fence_centre.Y))
    if (
        math.dist(placed_centre, points[0][:2]) > 1e-9
        or abs(float(arc.GetRadius()) - math.dist(points[0][:2], points[1][:2])) > 1e-9
    ):
        raise RuntimeError(
            f"{label} fence moved off its authored circle: {placed_centre}"
        )
    draw.ClearSelection2(True)
    selection = _early_bound(draw.SelectionManager, "ISelectionMgr")
    selection_data = selection.CreateSelectData()
    selection_data.View = parent_view
    if not _early_bound(fence, "ISketchSegment").Select4(False, selection_data):
        raise RuntimeError(f"failed to select the {label} fence")
    if int(selection.GetSelectedObjectCount2(-1)) != 1:
        raise RuntimeError(f"{label} fence is not the only selection")
    detail = drawing.CreateDetailViewAt4(
        *at_xy,
        0.0,
        2,  # swDetViewLEADER: a leader joins the letter to the fence
        *scale,
        letter,
        1,  # swDetCircleCIRCLE
        True,
        False,
        False,
        5,
    )
    if detail is None:
        raise RuntimeError(f"failed to create the {label}")
    detail = _early_bound(detail, "IView")
    detail.ScaleRatio = double_array([float(value) for value in scale])
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    outline = tuple(float(value) for value in detail.GetOutline())
    position = tuple(float(value) for value in detail.Position)
    if len(outline) != 4 or len(position) != 2:
        raise RuntimeError(f"{label} has invalid bounds: {outline!r}")
    target = [
        position[axis] + at_xy[axis] - (outline[axis] + outline[axis + 2]) / 2.0
        for axis in range(2)
    ]
    if not detail.SetViewPosition(double_array(target), False):
        raise RuntimeError(f"failed to position the {label}")
    draw.EditRebuild3()
    notes = tuple(_read_member(detail, "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native {label} label, found {len(notes)}")
    note = _early_bound(notes[0], "INote")
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    label_xyz = (*label_xy, 0.0)
    if not annotation.SetPosition2(*label_xyz):
        raise RuntimeError(f"failed to position the {label} label")
    circles = tuple(_read_member(parent, "GetDetailCircles") or ())
    if len(circles) != 1:
        raise RuntimeError(f"expected one {label} circle, found {len(circles)}")
    circle = _early_bound(circles[0], "IDetailCircle")
    letter_xy = tuple(center[i] + letter_offset[i] for i in range(2))
    circle.SetLabelPosition(*letter_xy)  # VT_VOID: the read-back is the proof
    draw.EditRebuild3()
    actual = tuple(float(value) for value in _read_member(annotation, "GetPosition"))
    if math.dist(actual, label_xyz) > 1e-8:
        raise RuntimeError(f"{label} label position did not persist: {actual}")
    placed = tuple(float(value) for value in circle.GetLabelPosition())
    if len(placed) != 2 or math.dist(placed, letter_xy) > 1e-8:
        raise RuntimeError(f"{label} letter position did not persist: {placed}")
    return detail


def _attach_radial_leaders(
    adapter: Any, annotations: Iterable[Any], names: Iterable[str], *, label: str
) -> None:
    """Stop each radial leader at its own arc.

    ``ArcExtensionLineOrOppositeSide`` defaults to True, which sweeps the
    R138.8 summation arc through the top view and trails the R15.24 rib leader
    across the front view; ``SolidLeader`` defaults to True on this template
    and rules the leader on to the arc centre, off the view for R138.8 (both
    seen on the 2026-10 summing-lever renders).  Both are bool properties, so
    each assignment is proven only by reading it back.
    """
    wanted = set(names)
    seen = set()
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name not in wanted:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.ArcExtensionLineOrOppositeSide = False
        if bool(display.ArcExtensionLineOrOppositeSide):
            raise RuntimeError(f"{label}: {name} leader still rides the arc extension")
        display.SolidLeader = False
        if bool(display.SolidLeader):
            raise RuntimeError(f"{label}: {name} leader still runs to the arc centre")
        seen.add(name)
    missing = sorted(wanted - seen)
    if missing:
        raise RuntimeError(f"{label}: radial dimensions missing: {missing}")


def _shorten_radii(
    adapter: Any, annotations: Iterable[Any], names: Iterable[str], *, label: str
) -> None:
    """Foreshorten each named radius: ``IDisplayDimension::ShortenedRadius``
    draws the jogged radius, its line stopping short of a centre beyond the
    view, so no bare line runs from the arc centre to the text (machinist
    review r8: the R138.85's line read as a loose line in the plan).  A bool
    put SolidWorks ignores still returns, so each flag is read back
    (draw_pd_latch_hook._shorten_radii)."""
    wanted = set(names)
    seen = set()
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name not in wanted:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.ShortenedRadius = True
        if not bool(display.ShortenedRadius):
            raise RuntimeError(f"{label}: {name} did not keep its shortened radius")
        seen.add(name)
    missing = sorted(wanted - seen)
    if missing:
        raise RuntimeError(f"{label}: radii to shorten missing: {missing}")


def _land_milled_corner_leader(adapter: Any, annotations: list[Any]) -> None:
    """Carry the 12X R.13's leader onto the corner it measures.

    The web-to-boss corner is a short arc (the side arc leaves the boss 20°
    off its tangent), and the text stands below and left of it, off the arc:
    SolidWorks ends a radial leader at the circle point facing its text, in
    air.  ``ArcExtensionLineOrOppositeSide`` True draws the arc's extension
    out to that point (draw_ch_channel_lever._land_root_corner_leader)."""
    found = [a for a in annotations if dimension_name(adapter, a) == "MilledCornerRadius"]
    if len(found) != 1:
        raise RuntimeError(f"expected one MilledCornerRadius dimension, found {len(found)}")
    display = _early_bound(found[0].GetSpecificAnnotation(), "IDisplayDimension")
    if bool(display.Diametric):
        raise RuntimeError("the imported milled corner radius is not radial")
    display.ArcExtensionLineOrOppositeSide = True
    if not bool(display.ArcExtensionLineOrOppositeSide):
        raise RuntimeError("MilledCornerRadius refused its arc extension line")


def _apply_callouts(adapter: Any, annotations: list[Any], *, label: str) -> None:
    """Write the callout text (the notes module's, detail E's flags naming
    sheet 2) under the value of each dimension this sheet kept."""
    present = {dimension_name(adapter, annotation) for annotation in annotations}
    wanted = {name: text for name, text in CALLOUTS_BELOW.items() if name in present}
    set_dimension_callouts(adapter, annotations, wanted, location="below")
    _telemetry.info(f"{label}: callouts on {sorted(present)}")


def _add_view_arrow(
    adapter: Any,
    top: Any,
    letter: str,
    arrow: tuple[tuple[float, float], tuple[float, float]],
) -> None:
    """A letter arrow on the plan that names a removed view: square onto the
    end face it looks at."""
    text_xy, tip_xy = arrow
    label = f"view {letter} viewing arrow"
    note = add_leader_note(
        adapter,
        letter,
        text_xy=text_xy,
        attach_xy=tip_xy,
        view=top,
        label=label,
    )
    square_view_arrow(
        adapter, note, text_xy=text_xy, tip_xy=tip_xy, axis=0, label=label,
        letter_height=VIEW_LETTER_HEIGHT,
    )


def _assert_knife_ridge_radius(adapter: Any, annotations: list[Any]) -> None:
    """Prove Detail D's KnifeRidgeRadius prints the part's R MAX: radial,
    measuring KNIFE_RIDGE_R, the native swTolMAX the part set
    (draw_ch_pivot_bracket._dress_corner_radius's readback)."""
    found = [
        annotation
        for annotation in annotations
        if dimension_name(adapter, annotation) == "KnifeRidgeRadius"
    ]
    if len(found) != 1:
        raise RuntimeError(
            f"expected one KnifeRidgeRadius in the ridge detail, found {len(found)}"
        )
    annotation = _early_bound(found[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    if bool(display.Diametric):
        raise RuntimeError("the imported knife-ridge radius is not radial")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    if int(tolerance.Type) != KNIFE_RIDGE_R_TOL_TYPE:
        raise RuntimeError(
            f"KnifeRidgeRadius lost its native MAX type: {int(tolerance.Type)}"
        )
    if not math.isclose(
        float(dimension.SystemValue), KNIFE_RIDGE_R / 1000.0,
        rel_tol=0.0, abs_tol=_NATIVE_NOMINAL_TOL_M,
    ):
        raise RuntimeError("KnifeRidgeRadius does not measure the ridge round")
    _telemetry.info(f"knife ridge radius: text {display.GetText(1)!r}, MAX type")


def _assert_counter_flank_angle(adapter: Any, annotations: list[Any]) -> None:
    """Keep the model's driving angle, one decimal and ordinary angular band."""
    name = "MiddleRibCounterAngle"
    found = [raw for raw in annotations if dimension_name(adapter, raw) == name]
    if len(found) != 1:
        raise RuntimeError(f"expected one imported {name}, found {len(found)}")
    annotation = _early_bound(found[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    full_name = dimension.FullName
    if (
        not isinstance(full_name, str)
        or full_name.split("@")[:2] != [name, "MiddleRibProfile"]
        or annotation.IsDangling()
    ):
        raise RuntimeError(f"{name}: lost native model association")
    # The model driver reports driven (1) after its equation is bound.
    if int(display.Type2) != 3 or int(dimension.DrivenState) != 1:
        raise RuntimeError(f"{name}: expected the equation-controlled angular dimension")
    if not math.isclose(
        float(dimension.SystemValue), math.radians(COUNTER_FLANK_ANGLE_DEG),
        rel_tol=0.0, abs_tol=1e-8,
    ):
        raise RuntimeError(f"{name}: native angle differs from the source control")
    if int(dimension.GetToleranceType()) != 0:
        raise RuntimeError(f"{name}: expected the ordinary title-block angular band")
    if (display.GetText(1), display.GetText(2) or "") != ("2X ", ""):
        raise RuntimeError(f"{name}: expected two flanks without reference parentheses")
    assert_imported_precision(adapter, found, DRAWING_PRECISION["MiddleRibProfile"])


def _assert_spring_row_locators(adapter: Any, annotations: list[Any]) -> None:
    """Prove the plan's imported spring-row locators print as the part
    authored them: each measures its station, keeps the native BASIC type
    and four places, and the pitch carries its 19X count."""
    assert_imported_precision(
        adapter, annotations, dict.fromkeys(SPRING_ROW_LOCATORS, BASIC_PLACES),
    )
    pitch_prefix = f"{HOLE_COUNT - 1}X "
    for name, nominal_mm in SPRING_ROW_NOMINALS.items():
        found = [a for a in annotations if dimension_name(adapter, a) == name]
        if len(found) != 1:
            raise RuntimeError(f"expected one {name} in the plan, found {len(found)}")
        annotation = _early_bound(found[0], "IAnnotation")
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        dimension = _early_bound(display.GetDimension2(0), "IDimension")
        if int(dimension.GetToleranceType()) != 1:  # swTolType_e.swTolBASIC
            raise RuntimeError(f"{name} lost its native BASIC type")
        measured_m = float(dimension.SystemValue)
        if not math.isclose(
            measured_m, nominal_mm / 1000.0, rel_tol=0.0, abs_tol=_NATIVE_NOMINAL_TOL_M,
        ):
            raise RuntimeError(
                f"{name} measures {measured_m * 1000.0} mm, not {nominal_mm} mm"
            )
        prefix = str(display.GetText(1) or "")
        wanted = pitch_prefix if name == "SpringPitch" else ""
        if prefix != wanted:
            raise RuntimeError(f"{name} prefix {prefix!r} is not {wanted!r}")


# Datum A's box stands on the ridge round's radius in Detail D (SolidWorks
# keeps a datum tag on its edge's normal: farm r15 moved a box requested
# beside the ridge back over the vertex), its foot above the insert shank's
# top edge, 5.56 from the axis behind the stub (.42, 4.2 sheet mm, over the
# ridge).
RIDGE_DATUM_RISE = 0.0055


def _ridge_datum(adapter: Any, detail: Any) -> Any:
    """Datum A on the knife-edge ridge itself, seen end-on in Detail D: the
    tag stands on the R.004 round's arc at the vertex. In the plan, A hung
    on the -Z ridge's tangent line down the stub's middle, which machinist
    review r9 read as a flat face, leaving no basic from A to the 20 holes;
    end-on it can only be the ridge line, the knife-edge pivot axis that the
    39.85 basic and the web arcs' "AXIS A" both name."""
    z_mm = HEX_Z_OUTER_MINUS
    half = math.radians(RIDGE_ANGLE_DEG) / 2.0
    centre_y = HEX_H / 2.0 - KNIFE_RIDGE_R / math.sin(half)
    edges = scan_view_edges(detail, label="knife detail datum")
    ridge_round = edges.circle_at(
        (0.0, centre_y, z_mm),
        KNIFE_RIDGE_R,
        axis=(0.0, 0.0, 1.0),
        label="-Z knife-edge ridge round",
    )
    crest, vertex = model_points_in_view(
        adapter,
        detail,
        [
            _metres((0.0, centre_y + KNIFE_RIDGE_R, z_mm)),
            _metres((0.0, HEX_H / 2.0, z_mm)),
        ],
        label="knife ridge datum",
        names=("crest", "vertex"),
    )
    return add_datum_feature(
        adapter,
        detail,
        edge_entity=ridge_round.edge,
        leader_attach_xy=crest,
        symbol_xy=(vertex[0], vertex[1] + RIDGE_DATUM_RISE),
        datum="A",
        label="knife-edge pivot axis",
        position_tolerance_m=0.003,
    )


# The plan's theoretical-sharp reference belongs to the -Z stub tagged A in
# Detail D. Its overrun extends 2 model mm past that stub's outboard face.
RIDGE_AXIS_OVERRUN_MM = 2.0


def _ridge_centerline(adapter: Any, top: Any) -> Any:
    """Theoretical-sharp centreline on datum A's -Z knife ridge in the plan.

    Both stubs share this nominal axis, but only the -Z ridge carries A.
    The round leaves no sharp edge; rule 16 dimensions to the sharp.
    """
    return _owned_centerline(
        adapter,
        top,
        tuple(
            (0.0, HEX_H / 2.0, z)
            for z in (
                PLATE_Z_MINUS,
                HEX_Z_OUTER_MINUS - RIDGE_AXIS_OVERRUN_MM,
            )
        ),
        label="ridge centreline",
    )


def _owned_centerline(
    adapter: Any,
    view: Any,
    ends_mm: tuple[tuple[float, float, float], tuple[float, float, float]],
    *,
    label: str,
) -> Any:
    """A black centreline in ``view``'s sketch between two part-mm points.

    Its ends are model points projected to the sheet and taken into the
    view's sketch frame, placed direct to the database (an inferred end snaps
    onto nearby tangent lines 0.03 sheet mm away) and read back.
    Returns the ``ISketchSegment`` for a dimension to pick.
    """
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, view)):
        raise RuntimeError(f"failed to activate the view for its {label}")
    draw.ClearSelection2(True)
    ends = model_points_in_view(
        adapter,
        view,
        [_metres(point) for point in ends_mm],
        label=f"{label} end",
        names=("start", "end"),
    )
    sketch = _early_bound(view.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in ends:
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        segment = manager.CreateCenterLine(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if segment is None:
        raise RuntimeError(f"failed to create the {label}")
    line = _early_bound(segment, "ISketchLine")
    for expected, accessor in zip(points, ("GetStartPoint2", "GetEndPoint2")):
        placed = _early_bound(adapter._get_attr_or_call(line, accessor), "ISketchPoint")
        actual = [float(adapter._get_attr_or_call(placed, axis)) for axis in "XYZ"]
        drift = max(abs(a - b) for a, b in zip(actual, expected))
        if drift > 1e-9:
            raise RuntimeError(
                f"{label} {accessor[3:-6].lower()} point sits "
                f"{drift * 1000.0:.4g} mm from where it was authored"
            )
    segment = _early_bound(segment, "ISketchSegment")
    segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
    if int(segment.Color) != 0:
        raise RuntimeError(f"{label} color did not persist")
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label=f"summing lever {label}")
    return segment


def _metres(point_mm: tuple[float, float, float]) -> tuple[float, float, float]:
    return tuple(value / 1000.0 for value in point_mm)


# Datum C's tag hangs below the coefficient top's extension line, right of the
# plate's free end in VIEW G: above it, the boss top's .28 witness runs 3.5 mm
# over the plate top; below, the field clears VIEW G's label.
PLATE_TOP_DATUM_OFFSET = (0.0105, -0.0035)


def _plate_top_datum(adapter: Any, front: Any) -> Any:
    """Datum C on the coefficient-plate top, edge-on in VIEW G: the face the 20
    spring taps run through clocks their pattern about A (machinist review
    e1d24c9: A|B left rotation about the knife-edge axis free)."""
    mid = ((RIB_REACH + PLATE_W) / 2.0, COEFFICIENT_TOP_Y, PLATE_Z_PLUS)
    end = (PLATE_W, COEFFICIENT_TOP_Y, PLATE_Z_PLUS)
    plate = scan_view_edges(front, label="VIEW G datum C").exact_line_through(
        mid, label="coefficient top end edge",
    )
    mid_xy, end_xy = model_points_in_view(
        adapter, front, (_metres(mid), _metres(end)), label="datum C",
    )
    outward = math.copysign(1.0, end_xy[0] - mid_xy[0])
    return add_datum_feature(
        adapter,
        front,
        edge_entity=plate.edge,
        symbol_xy=(
            end_xy[0] + outward * PLATE_TOP_DATUM_OFFSET[0],
            end_xy[1] + PLATE_TOP_DATUM_OFFSET[1],
        ),
        datum="C",
        label="coefficient-plate top face",
    )


def _set_witness_gap(display: Any, index: int, gap: float, *, label: str) -> None:
    """A local native gap, never a document-wide setting or a hidden witness."""
    if display.SetWitnessLineGap(index, False, gap) is not True:
        raise RuntimeError(f"{label}: native witness gap {index} was refused")
    ok, use_doc, actual = display.GetWitnessLineGap(index, False, 0.0)
    if (
        ok is not True or use_doc is not False
        or type(actual) not in (int, float) or not math.isfinite(actual)
        or not math.isclose(actual, gap, rel_tol=0.0, abs_tol=1e-8)
    ):
        raise RuntimeError(
            f"{label}: native witness gap {index} did not persist; "
            f"expected=(True, False, {gap!r}), actual={(ok, use_doc, actual)!r}"
        )


def _clear_plate_width_witnesses(
    adapter: Any, top: Any, annotations: list[Any],
) -> None:
    """Start width witnesses beyond the visible body end, not at middle Z.

    The dimension still owns its original model endpoints. Only the local
    blank part of each extension changes; both visible tails remain below
    the actual projected +Z end. No sheet-coordinate substitute for that end.
    """
    matches = [
        raw for raw in annotations
        if dimension_name(adapter, raw) == "PlateWidth"
    ]
    if len(matches) != 1:
        raise RuntimeError("expected one native PlateWidth in the top plan")
    annotation = _early_bound(matches[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    middle, end, far_end = model_points_in_view(
        adapter, top,
        [
            _metres((0.0, COEFFICIENT_TOP_Y, 0.0)),
            _metres((0.0, COEFFICIENT_TOP_Y, PLATE_Z_PLUS)),
            _metres((PLATE_W, COEFFICIENT_TOP_Y, PLATE_Z_PLUS)),
        ],
        label="plate width witness origins",
        names=("middle", "end", "far end"),
    )
    if (
        not all(math.isfinite(value) for point in (middle, end, far_end) for value in point)
        or middle[1] <= end[1] or abs(end[1] - far_end[1]) > 1e-8
    ):
        raise RuntimeError(
            "PlateWidth: unexpected projected body-end direction; "
            f"middle_m={middle!r}, end_m={end!r}, far_end_m={far_end!r}"
        )
    gap = middle[1] - end[1] + 0.001
    for index in (0, 1):
        _set_witness_gap(display, index, gap, label="PlateWidth")
    rebuild_drawing(adapter, label="clear plan width witnesses")
    segments = dimension_segments(annotation)
    for point in (end, far_end):
        witnesses = [
            stroke for stroke in segments
            if all(abs(vertex[0] - point[0]) <= 1e-8 for vertex in stroke)
            and abs(stroke[1][1] - stroke[0][1]) > 1e-8
        ]
        if len(witnesses) != 1:
            raise RuntimeError(
                "PlateWidth: expected one visible witness at each width end; "
                f"expected_x_m={point[0]!r}, expected_high_m={point[1] - 0.001!r}, "
                f"matched_witnesses_m={witnesses!r}, native_segments_m={segments!r}"
            )
        low, high = sorted(vertex[1] for vertex in witnesses[0])
        if abs(high - (point[1] - 0.001)) > 1e-8 or high - low <= 0.0035:
            raise RuntimeError(
                "PlateWidth: witness did not start beyond its projected end; "
                f"projected_end_m={point!r}, expected_high_m={point[1] - 0.001!r}, "
                f"minimum_visible_length_m=0.0035, actual_low_high_m={(low, high)!r}, "
                f"native_segments_m={segments!r}"
            )


def _clear_ridge_witnesses(
    adapter: Any, detail: Any, annotations: list[Any],
) -> None:
    """Leave A's actual ridge attachment alone; start both witnesses above it."""
    vertex = model_point_in_view(
        adapter, detail,
        _metres((0.0, HEX_H / 2.0, HEX_Z_OUTER_MINUS)),
        label="knife ridge witness origin",
    )
    wanted = {"RidgeFromLeft", "RidgeFromRight"}
    found = {}
    for raw in annotations:
        name = dimension_name(adapter, raw)
        if name not in wanted:
            continue
        if name in found:
            raise RuntimeError(f"knife detail: duplicate {name}")
        annotation = _early_bound(raw, "IAnnotation")
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        # Both model dimensions start at height.end, the theoretical ridge
        # sharp, before their respective shoulder endpoint (not screen order).
        _set_witness_gap(display, 0, RIDGE_WITNESS_GAP, label=name)
        found[name] = annotation
    if found.keys() != wanted:
        raise RuntimeError("knife detail: missing ridge-to-side dimension")
    rebuild_drawing(adapter, label="clear ridge witnesses above datum A")
    for name, annotation in found.items():
        segments = dimension_segments(annotation)
        witnesses = [
            stroke for stroke in segments
            if all(abs(point[0] - vertex[0]) <= 1e-8 for point in stroke)
            and abs(stroke[1][1] - stroke[0][1]) > 1e-8
        ]
        if len(witnesses) != 1:
            raise RuntimeError(
                f"{name}: expected one visible ridge-side witness; "
                f"projected_vertex_m={vertex!r}, "
                f"expected_low_m={vertex[1] + RIDGE_WITNESS_GAP!r}, "
                f"matched_witnesses_m={witnesses!r}, native_segments_m={segments!r}"
            )
        low, high = sorted(point[1] for point in witnesses[0])
        if (
            abs(low - (vertex[1] + RIDGE_WITNESS_GAP)) > 1e-8
            or high - low <= 0.0035
        ):
            raise RuntimeError(
                f"{name}: native witness did not clear datum A; "
                f"projected_vertex_m={vertex!r}, "
                f"expected_low_m={vertex[1] + RIDGE_WITNESS_GAP!r}, "
                f"minimum_visible_length_m=0.0035, actual_low_high_m={(low, high)!r}, "
                f"native_segments_m={segments!r}"
            )


def _place_flank_text(
    adapter: Any, annotations: list[Any], name: str = "FlankToSide",
    text_xy: tuple[float, float] | None = None,
) -> None:
    """Keep the model-owned exterior angle arc; move its whole block off it.

    Use the trammel-point recipe's native angular shelf pattern. Merely
    translating the two-row text on the arc leaves its qualifier struck.
    """
    text_xy = FLANK_TEXT_XY if text_xy is None else text_xy
    matches = [raw for raw in annotations if dimension_name(adapter, raw) == name]
    if len(matches) != 1:
        raise RuntimeError(f"knife detail needs one native {name}")
    annotation = _early_bound(matches[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    display.OffsetText = False
    if display.OffsetText is not False:
        raise RuntimeError(f"{name}: inherited text offset could not be reset")
    # Force arrows inside: smart placement draws the lower corner's arrows
    # outside with no arc between them.
    display.ArrowSide = 0  # swDimensionArrowsSide_e.swDimArrowsInside
    if int(display.ArrowSide) != 0:
        raise RuntimeError(f"{name}: arrows did not stay inside the exterior arc")
    arc_xy = DETAIL_KEEP[name]
    if annotation.SetPosition2(*arc_xy, 0.0) is not True:
        raise RuntimeError(f"{name}: native exterior arc placement was refused")
    position = annotation.GetPosition()
    if not position or math.dist(tuple(position[:2]), arc_xy) > 1e-5:
        raise RuntimeError(f"{name}: native exterior arc placement did not persist")
    offset_dimension_text(adapter, [annotation], {name: text_xy})
    position = annotation.GetPosition()
    if (
        display.OffsetText is not True or not position
        or math.dist(tuple(position[:2]), text_xy) > 1e-5
    ):
        raise RuntimeError(f"{name}: complete angular text did not stay on its shelf")


def _plate_thickness_check(
    adapter: Any, view: Any, annotations: list[Any],
) -> Callable[[], None]:
    """Preserve the imported free-end sketch thickness in VIEW F.

    The Front-plane slab profile authors this dimension on its X=PLATE_W
    vertical edge. Native witness origins, not a coincident seven-millimetre
    value, must still tie it to the visible top and bottom free-end edges.
    No synthetic witness move or value, tolerance, precision or gap edit.

    R6 captured two face-level witnesses plus a horizontal text leader joined
    to the split vertical dimension line. Classify those roles by projected
    face levels and connectivity, not the total horizontal stroke count.
    Any geometry refusal logs the complete small native rows and projection
    frame; diagnostic read failures never supply substitute geometry.
    """
    label = "VIEW F PlateThickness"
    slop = 1e-8
    matches = [
        raw for raw in annotations
        if dimension_name(adapter, raw) == "PlateThickness"
    ]
    if len(matches) != 1:
        raise RuntimeError(f"{label}: expected one imported thickness annotation")
    annotation = _early_bound(matches[0], "IAnnotation")
    view = _early_bound(view, "IView")

    def finite(value: Any) -> bool:
        return type(value) in (int, float) and math.isfinite(value)

    def same(first: Any, second: Any) -> bool:
        result = adapter.swApp.IsSame(first, second)
        return type(result) is int and result == 1

    def model_state() -> tuple[Any, Any, str, float, tuple[int, float, float]]:
        drawing = _early_bound(adapter.currentModel, "IDrawingDoc")
        if drawing.ActivateSheet(SHEET_NAMES[1]) is not True:
            raise RuntimeError(f"{label}: could not activate its receiver sheet")
        count = view.GetAnnotationCount()
        owned = view.GetAnnotations()
        if (
            type(count) is not int or count < 1
            or not isinstance(owned, (tuple, list)) or len(owned) != count
        ):
            raise RuntimeError(f"{label}: invalid native view annotation inventory")
        kind, owner_type = annotation.GetType(), annotation.OwnerType
        if (
            type(kind) is not int or kind != 4
            or type(owner_type) is not int or owner_type != 0
            or annotation.IsDangling() is not False
            or sum(same(raw, annotation) for raw in owned) != 1
        ):
            raise RuntimeError(f"{label}: imported thickness is detached from its view")
        raw_display = annotation.GetSpecificAnnotation()
        if raw_display is None:
            raise RuntimeError(f"{label}: missing native display dimension")
        display = _early_bound(raw_display, "IDisplayDimension")
        raw_dimension = display.GetDimension2(0)
        if raw_dimension is None:
            raise RuntimeError(f"{label}: missing native model dimension")
        dimension = _early_bound(raw_dimension, "IDimension")
        name, value = dimension.FullName, dimension.SystemValue
        # FullName is Name@Feature@Model; the model title need not use SLDPRT.
        if (
            type(name) is not str
            or name.split("@")[:2] != ["PlateThickness", "PlateProfile"]
            or not finite(value)
            or not math.isclose(
                value, COEFFICIENT_T / 1000.0,
                rel_tol=0.0, abs_tol=_NATIVE_NOMINAL_TOL_M,
            )
        ):
            raise RuntimeError(
                f"{label}: wrong model identity or thickness; "
                f"FullName={name!r} ({type(name).__name__}), "
                "expected first two @ fields ['PlateThickness', 'PlateProfile']; "
                f"SystemValue={value!r} ({type(value).__name__}) m, "
                f"expected {COEFFICIENT_T / 1000.0!r} m "
                f"(abs_tol={_NATIVE_NOMINAL_TOL_M!r} m)"
            )
        raw_tolerance = dimension.Tolerance
        if raw_tolerance is None:
            raise RuntimeError(f"{label}: missing native model band")
        tolerance = _early_bound(raw_tolerance, "IDimensionTolerance")
        band = (tolerance.Type, tolerance.GetMinValue(), tolerance.GetMaxValue())
        if type(band[0]) is not int or not all(finite(v) for v in band[1:]):
            raise RuntimeError(
                f"{label}: invalid native model band for FullName={name!r}; "
                f"(Type, GetMinValue[m], GetMaxValue[m])={band!r}, "
                f"types={tuple(type(value).__name__ for value in band)!r}"
            )
        return display, dimension, name, value, band

    def geometry_failure(display: Any, failure: Exception, **context: Any) -> RuntimeError:
        """Capture independently: one unreadable row must not hide the others."""
        def observe(reader: Callable[[], Any]) -> Any:
            try:
                result = reader()
                return tuple(result) if isinstance(result, (list, tuple)) else result
            except Exception as exc:
                return {"error_type": type(exc).__name__, "error": str(exc)}

        def display_record(reader: Callable[[], Any]) -> dict[str, Any]:
            try:
                raw = reader()
                if raw is None:
                    return {"missing": True}
                data = _early_bound(raw, "IDisplayData")
            except Exception as exc:
                return {"error_type": type(exc).__name__, "error": str(exc)}
            record = {}
            for key, counter, getter in (
                ("lines", "GetLineCount", "GetLineAtIndex2"),
                ("arrows", "GetArrowHeadCount", "GetArrowHeadAtIndex2"),
                ("text_positions", "GetTextCount", "GetTextPositionAtIndex"),
            ):
                count = observe(lambda: getattr(data, counter)())
                entry = {"count": count, "rows": []}
                if type(count) is int and count >= 0:
                    # A single thickness callout has only a few rows. Bound a
                    # corrupt census without presenting it as complete.
                    entry["rows"] = [
                        observe(lambda index=index: getattr(data, getter)(index))
                        for index in range(min(count, 128))
                    ]
                    entry["omitted"] = max(0, count - 128)
                record[key] = entry
            return record

        def transform_data() -> Any:
            raw = view.ModelToViewTransform
            return None if raw is None else _early_bound(raw, "IMathTransform").ArrayData

        def model_record() -> dict[str, Any]:
            native = _early_bound(display.GetDimension2(0), "IDimension")
            record = {
                "FullName": observe(lambda: native.FullName),
                "SystemValue_m": observe(lambda: native.SystemValue),
            }
            tolerance = observe(lambda: _early_bound(native.Tolerance, "IDimensionTolerance"))
            if isinstance(tolerance, dict):
                record["tolerance"] = tolerance
            else:
                record["tolerance"] = {
                    "Type": observe(lambda: tolerance.Type),
                    "min_m": observe(lambda: tolerance.GetMinValue()),
                    "max_m": observe(lambda: tolerance.GetMaxValue()),
                }
            return record

        z_mm = PLATE_Z_MINUS
        model_points = {
            "bottom": _metres((PLATE_W, COEFFICIENT_BOTTOM_Y, z_mm)),
            "top": _metres((PLATE_W, COEFFICIENT_TOP_Y, z_mm)),
            "inboard": _metres((PLATE_W - 1.0, COEFFICIENT_BOTTOM_Y, z_mm)),
        }
        evidence = {
            "annotation_position_m": observe(lambda: annotation.GetPosition()),
            "requested_annotation_position_m": BACK_KEEP["PlateThickness"],
            "view_position_m": observe(lambda: view.Position),
            "model_to_view_transform": observe(transform_data),
            "native_model": observe(model_record),
            "native_gap_replies": [
                observe(lambda index=index: display.GetWitnessLineGap(index, False, 0.0))
                for index in (0, 1)
            ],
            # Keep both native providers distinct; neither substitutes for the
            # dimension display used by dimension_segments and the ink proof.
            "dimension_display": display_record(lambda: display.GetDisplayData()),
            "annotation_display": display_record(lambda: annotation.GetDisplayData()),
            "dimension_segments_m": observe(lambda: dimension_segments(annotation)),
            "expected_model_points_m": model_points,
            "expected_projected_points_m": {
                face: observe(lambda point=point, face=face: model_point_in_view(
                    adapter, view, point, label=f"{label} diagnostic {face}",
                ))
                for face, point in model_points.items()
            },
            "guard_requirements": {
                "coordinate_tolerance_m": slop,
                "top_minus_bottom_m": (0.0, COEFFICIENT_T / 1000.0),
                "inboard_minus_bottom_m": (0.001, 0.0),
                "witness_rule": "exactly one horizontal per projected bottom/top face",
                "gap_index_face_order": ("bottom", "top"),
                "origin_rule": "right_x = projected_free_end_x - effective_native_gap_m",
                "arrow_rule": "common x strictly inside both horizontal witnesses",
                "text_leader_rule": "horizontal endpoint joins the arrow-axis dimension line",
            },
            **context,
        }
        _telemetry.error(
            f"{label}: native geometry refusal", failure=str(failure), geometry=evidence,
        )
        # Include unrounded evidence in the exception so task logs retain it
        # even when structured logs are unavailable.
        return RuntimeError(f"{failure}; native_geometry={evidence!r}")

    def geometry() -> tuple[tuple[float, float], tuple[float, float]]:
        z_mm = PLATE_Z_MINUS
        edges = scan_view_edges(view, label="coefficient plate free end")
        points = []
        for face, y_mm in (
            ("bottom", COEFFICIENT_BOTTOM_Y), ("top", COEFFICIENT_TOP_Y),
        ):
            free_end = (PLATE_W, y_mm, z_mm)
            edge = edges.exact_line_through(
                (PLATE_W - 0.5, y_mm, z_mm), label=f"coefficient {face} edge",
            )
            if (
                min(math.dist(point, free_end) for point in edge.line) > 1e-6
                or any(
                    abs(point[1] - y_mm) > 1e-6 or abs(point[2] - z_mm) > 1e-6
                    for point in edge.line
                )
            ):
                raise RuntimeError(f"{label}: {face} edge does not reach the actual free end")
            points.append(model_point_in_view(
                adapter, view, _metres(free_end), label=f"{label} {face}",
            ))
        inset = model_point_in_view(
            adapter, view, _metres((PLATE_W - 1.0, COEFFICIENT_BOTTOM_Y, z_mm)),
            label=f"{label} inboard",
        )
        if any(
            len(point) != 2 or not all(finite(v) for v in point)
            for point in (*points, inset)
        ):
            raise RuntimeError(f"{label}: nonfinite projected plate geometry")
        bottom, top = points
        if (
            abs(top[0] - bottom[0]) > slop
            or abs(top[1] - bottom[1] - COEFFICIENT_T / 1000.0) > slop
            or abs(inset[0] - bottom[0] - 0.001) > slop
            or abs(inset[1] - bottom[1]) > slop
        ):
            raise RuntimeError(f"{label}: unexpected projected plate direction or scale")
        return bottom, top

    def native_ink(display: Any) -> tuple[Any, ...]:
        faces = geometry()
        gaps = []
        for index in (0, 1):
            ok, use_doc, value = display.GetWitnessLineGap(index, False, 0.0)
            if (
                ok is not True or type(use_doc) is not bool
                or not finite(value) or value < 0.0
            ):
                raise RuntimeError(f"{label}: invalid native witness gap {index}")
            gaps.append((use_doc, value))
        raw_data = display.GetDisplayData()
        if raw_data is None:
            raise RuntimeError(f"{label}: missing native display data")
        data = _early_bound(raw_data, "IDisplayData")
        count = data.GetArrowHeadCount()
        if type(count) is not int or count != 2:
            raise RuntimeError(f"{label}: expected two visible native arrows")
        tips = []
        for index in (0, 1):
            row = tuple(data.GetArrowHeadAtIndex2(index))
            if len(row) != 12 or not all(finite(value) for value in row):
                raise RuntimeError(f"{label}: invalid native arrow coordinates")
            tips.append((row[0], row[1]))
        tips.sort(key=lambda point: point[1])
        segments = dimension_segments(annotation)
        if not segments or any(
            not all(finite(value) for point in stroke for value in point)
            for stroke in segments
        ):
            raise RuntimeError(f"{label}: invalid native witness coordinates")
        horizontal = [
            stroke for stroke in segments
            if abs(stroke[1][1] - stroke[0][1]) <= slop
            and abs(stroke[1][0] - stroke[0][0]) > slop
        ]
        if abs(tips[0][0] - tips[1][0]) > slop:
            raise RuntimeError(f"{label}: native arrows do not share a dimension line")
        tails, witnesses = [], []
        for face, tip, (_use_doc, gap) in zip(faces, tips, gaps):
            candidates = [
                stroke for stroke in horizontal
                if all(abs(point[1] - face[1]) <= slop for point in stroke)
            ]
            if len(candidates) != 1:
                raise RuntimeError(f"{label}: expected one native witness at each plate face level")
            witness = candidates[0]
            witnesses.append(witness)
            left, right = sorted(point[0] for point in witness)
            if (
                abs(tip[1] - face[1]) > slop
                or abs(right - (face[0] - gap)) > slop
                or not left < tip[0] < right
            ):
                raise RuntimeError(f"{label}: unexpected native witness endpoint or arrow")
            tails.append(left)
        dimension_lines = [stroke for stroke in segments if stroke not in horizontal]
        if any(
            any(abs(point[0] - tips[0][0]) > slop for point in stroke)
            for stroke in dimension_lines
        ):
            raise RuntimeError(f"{label}: unexpected native dimension-line ink")
        # Text outside the arrows can add an underline/leader. It is not a
        # witness: its horizontal run joins an endpoint of the native vertical
        # dimension line, away from the two measured face levels.
        for stroke in horizontal:
            if stroke in witnesses:
                continue
            if not any(
                abs(point[0] - tips[0][0]) <= slop
                and any(
                    math.dist(point, endpoint) <= slop
                    for line in dimension_lines for endpoint in line
                )
                for point in stroke
            ):
                raise RuntimeError(f"{label}: unexpected native text-leader ink")
        return tuple(gaps), tuple(tips), tuple(tails)

    def ink(display: Any) -> tuple[Any, ...]:
        try:
            return native_ink(display)
        except Exception as exc:
            raise geometry_failure(display, exc) from exc

    display, dimension, name, value, band = model_state()
    original_ink = ink(display)

    def check_thickness() -> None:
        current, owner, current_name, current_value, current_band = model_state()
        same_display, same_dimension = same(current, display), same(owner, dimension)
        # Nominal precision applies only when admitting the imported value.
        # This snapshot must remain identical after layout/rebuild, including
        # any sub-budget value or manufacturing-band change.
        if (
            not same_display or not same_dimension
            or (current_name, current_value, current_band) != (name, value, band)
        ):
            raise RuntimeError(
                f"{label}: native model identity, value or band changed; "
                f"same_display={same_display}, same_dimension={same_dimension}; "
                "(FullName, SystemValue[m], band[Type, min_m, max_m]) "
                f"expected={(name, value, band)!r}, "
                f"observed={(current_name, current_value, current_band)!r}"
            )
        actual_gaps, actual_tips, actual_tails = ink(current)
        gaps, tips, tails = original_ink
        if (
            actual_gaps != gaps
            or any(math.dist(a, b) > slop for a, b in zip(actual_tips, tips))
            or any(abs(a - b) > slop for a, b in zip(actual_tails, tails))
        ):
            raise geometry_failure(
                current,
                RuntimeError(f"{label}: native witness gaps, arrow tips or tails moved"),
                original_ink=original_ink,
                regenerated_ink=(actual_gaps, actual_tips, actual_tails),
            )

    return check_thickness


def _dimension_ownership_check(
    adapter: Any, views: Iterable[tuple[str, str, Any, Iterable[str]]],
) -> Callable[[], None]:
    """Keep every marked dimension on exactly its assigned manufacturing view."""
    owners = {
        name: feature for feature, names in DIMENSIONS_BY_FEATURE.items() for name in names
    }
    assignments = tuple(
        (sheet, label, raw, frozenset(wanted)) for sheet, label, raw, wanted in views
    )

    def check_ownership() -> None:
        ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
        active_sheet = None
        for sheet, label, raw_view, wanted in assignments:
            if sheet != active_sheet:
                if ddoc.ActivateSheet(sheet) is not True:
                    raise RuntimeError(f"{label}: cannot activate native owner sheet {sheet!r}")
                active_sheet = sheet
            view = _early_bound(raw_view, "IView")
            count = view.GetAnnotationCount()
            raw_annotations = view.GetAnnotations()
            if (
                type(count) is not int or count < 0
                or (raw_annotations is None and count != 0)
                or (raw_annotations is not None and (
                    not isinstance(raw_annotations, (tuple, list))
                    or len(raw_annotations) != count
                ))
            ):
                raise RuntimeError(f"{label}: invalid native annotation census")
            found = []
            for raw in raw_annotations or ():
                annotation = _early_bound(raw, "IAnnotation")
                kind = annotation.GetType()
                if type(kind) is not int:
                    raise RuntimeError(f"{label}: unreadable native annotation type")
                if kind != 4:  # swDisplayDimension
                    continue
                display = _early_bound(
                    annotation.GetSpecificAnnotation(), "IDisplayDimension",
                )
                raw_dimension = display.GetDimension2(0)
                if raw_dimension is None:
                    if display.IsHoleCallout() is True:
                        continue
                    raise RuntimeError(f"{label}: non-callout dimension has no model owner")
                dimension = _early_bound(raw_dimension, "IDimension")
                full_name = dimension.FullName
                if not isinstance(full_name, str) or not full_name:
                    raise RuntimeError(f"{label}: model dimension has no native name")
                parts = full_name.split("@")
                name = parts[0]
                if name not in owners:
                    continue
                if (
                    len(parts) < 2 or parts[1] != owners[name]
                    or type(annotation.OwnerType) is not int or annotation.OwnerType != 0
                    or type(annotation.Visible) is not int or annotation.Visible != 1
                    or annotation.IsDangling() is not False
                ):
                    raise RuntimeError(f"{label}: {full_name} lost its native feature/view ownership")
                found.append(name)
            if sorted(found) != sorted(wanted):
                raise RuntimeError(
                    f"{label}: marked-dimension ownership mismatch: "
                    f"expected {sorted(wanted)}, found {sorted(found)}"
                )

    return check_ownership


_SW_HIDDEN = 2  # swDisplayMode_e.swHIDDEN: hidden lines removed


def _hidden_lines_removed_without_greyed_pass(view: Any) -> None:
    """Set HLR directly before annotating, without the label-generating grey pass.

    #1591 observed view-dependent automatic receiver labels after the shared
    hidden-line regeneration. These newly placed views need no such pass.
    """
    bound = _early_bound(view, "IView")
    placed = int(bound.GetDisplayMode2())
    bound.SetDisplayMode4(False, _SW_HIDDEN, False, False, True)
    mode = int(bound.GetDisplayMode2())
    if mode != _SW_HIDDEN:
        raise RuntimeError(
            f"failed to set hidden-lines-removed drawing view (mode reads {mode})"
        )
    _telemetry.info(f"{bound.GetName2()} placed in display mode {placed}, now HLR")


def _remove_redundant_thread_notes(adapter: Any) -> None:
    """Inventory, delete and read back the actual automatic thread labels.

    Like draw_fr_top_frame, do not make their incidental count specification:
    #1591 recorded view-dependent labels. The three authored native callouts,
    not automatic notes, define the holes.
    """
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    draw = adapter.currentModel
    labels = 0
    for sheet_name in SHEET_NAMES:
        sheet = _early_bound(ddoc.Sheet(sheet_name), "ISheet")
        for raw_view in sheet.GetViews() or ():
            view = _early_bound(raw_view, "IView")
            threads = 0
            found: list[str] = []
            hits: list[Any] = []
            for raw in view.GetAnnotations() or ():
                annotation = _early_bound(raw, "IAnnotation")
                kind = int(annotation.GetType())
                if kind == _COSMETIC_THREAD_ANNOTATION:
                    threads += 1
                elif kind == 6:  # swNote
                    note = _early_bound(annotation.GetSpecificAnnotation(), "INote")
                    text = str(note.GetText() or "")
                    if "tapped hole" in text.lower():
                        found.append(f"{annotation.GetName()}={text!r}")
                        hits.append(annotation)
            labels += len(found)
            _telemetry.info(
                f"thread labels: {sheet_name}/{view_name(adapter, view)} "
                f"{threads} cosmetic threads, {len(found)} labels {found!r}"
            )
            for annotation in hits:
                draw.ClearSelection2(True)
                if not annotation.Select2(False, 0):
                    raise RuntimeError("failed to select an automatic tapped-hole note")
                draw.EditDelete()  # VT_VOID: the re-read below proves deletion.
            draw.ClearSelection2(True)
            survivors = [
                str(_early_bound(raw, "INote").GetText() or "")
                for raw in (view.GetNotes() or ())
                if "tapped hole" in str(_early_bound(raw, "INote").GetText() or "").lower()
            ]
            if survivors:
                raise RuntimeError(
                    f"{sheet_name}/{view_name(adapter, view)}: automatic tapped-hole "
                    f"notes survived deletion: {survivors!r}"
                )
    _telemetry.info(f"thread labels: {labels} in all")


def _finished_thread_annotation_check(
    adapter: Any, callouts: Iterable[tuple[str, Any, Any]]
) -> Callable[[], None]:
    """Keep the authored callouts' identity and native definitions through cleanup
    and the final settling rebuild, with no redundant note left on either sheet."""
    expected = []
    for label, view, raw_display in callouts:
        display = _early_bound(raw_display, "IDisplayDimension")
        if not display.IsHoleCallout():
            raise RuntimeError(f"{label}: authored annotation is not a native hole callout")
        expected.append((
            label, view, _early_bound(display.GetAnnotation(), "IAnnotation"),
            tuple(str(display.GetText(part) or "") for part in (5, 6, 7, 8)),
        ))

    def check_annotations() -> None:
        ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
        for sheet_name in SHEET_NAMES:
            sheet = _early_bound(ddoc.Sheet(sheet_name), "ISheet")
            for raw_view in sheet.GetViews() or ():
                view = _early_bound(raw_view, "IView")
                for raw_note in view.GetNotes() or ():
                    text = str(_early_bound(raw_note, "INote").GetText() or "")
                    if "tapped hole" in text.lower():
                        raise RuntimeError(
                            f"{sheet_name}/{view_name(adapter, view)}: redundant "
                            f"tapped-hole note remains: {text!r}"
                        )
        for label, view, original, definitions in expected:
            matches = [
                _early_bound(raw, "IAnnotation")
                for raw in (_early_bound(view, "IView").GetAnnotations() or ())
                if int(adapter.swApp.IsSame(raw, original)) == 1
            ]
            if len(matches) != 1:
                raise RuntimeError(f"{label}: authored native hole callout is missing")
            annotation = matches[0]
            if annotation.IsDangling():
                raise RuntimeError(f"{label}: authored native hole callout is dangling")
            display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
            if not display.IsHoleCallout() or definitions != tuple(
                str(display.GetText(part) or "") for part in (5, 6, 7, 8)
            ):
                raise RuntimeError(f"{label}: authored native hole callout changed")

    return check_annotations


def _mounting_rims(edges: ViewEdges) -> list[Any]:
    """Back looks from -Z directly onto the blind taps' entry circles."""
    return [
        edges.circle_at(
            point, TAP_DRILL_DIA / 2.0, axis=(0.0, 0.0, 1.0),
            label=f"bracket receiver {index}",
        )
        for index, point in enumerate(LEVER_HOLE_POINTS)
    ]


# VIEW F's controlled ReceiverY0 locates the bracket row from the actual plate
# top. The coefficient top and knife stay fixed; only the matched tap row
# moves down. Its owned centreline spans the two taps, not the hex centre.
RECEIVER_AXIS_OVERRUN_MM = 2.0


def _receiver_axis_centerline(adapter: Any, back: Any) -> Any:
    """Extend VIEW F's centreline along the relocated two-tap row only."""
    z_mm = PLATE_Z_MINUS
    stations = [point[0] for point in LEVER_HOLE_POINTS]
    return _owned_centerline(
        adapter,
        back,
        (
            (max(stations) + RECEIVER_AXIS_OVERRUN_MM, LEVER_RECEIVER_ROW_Y, z_mm),
            (min(stations) - RECEIVER_AXIS_OVERRUN_MM, LEVER_RECEIVER_ROW_Y, z_mm),
        ),
        label="receiver row centreline",
    )


# VIEW G carries the shared positive rib profile and its derived reach.
# The title block owns the R.040 MAX ceiling. 19.05 has no centering caption.
FRONT_KEEP = {
    "AnchorHeight": (0.145, 0.235),
    "WebThickness": (0.168, 0.258),
    "EdgeRibFrontArcR": (0.1948, 0.2120),
    "RibReach": (0.2443, 0.254),
    "MiddleRibCounterAngle": (0.216, 0.2378),
}
# The native boss-top span is ANCHOR_H/2 - COEFFICIENT_TOP_Y (6.025 mm).
# Its ordinary .XX text is above the profile and right of RibReach's callout.
BOSS_FACE_LOCATION_XY = (0.284, 0.250)
# VIEW F's right-hand column is outside the boss's actual X400.0875 mm end.
# The native knife-vertex span is HEX_H/2 - COEFFICIENT_TOP_Y (1.634 mm).
# Its ordinary .XX text stays in the right/below lane; native ink needs review.
KNIFE_HEIGHT_LOCATION_XY = (0.4035, 0.128)
# Detail D at 10:1: the complete envelope fills a 120 mm crop on sheet 2.
# The ridge pair shares one line above the crop, with each whole callout
# outside its own model-side span. Back reverses X: RidgeFromLeft prints
# right, RidgeFromRight left, and the +X flank's exterior wedge is left.
# Keep that native angle arc; its complete text moves to a separate shelf.
# R.004 MAX stands right of the X155.4 mm witness, with a shallow arrow
# clear of A. Only the two ridge-side witnesses get a local gap above A.
DETAIL_KEEP = {
    "HexWidth": (0.2060, 0.083),
    "HexHeight": (0.0328, DETAIL_CENTER[1]),
    # Each two-row block (value, SEE NOTE 1) keeps the pair's shared line at
    # y 0.240, where the three- and four-row blocks hung it.
    "RidgeFromLeft": (0.2040, 0.2456),
    "RidgeFromRight": (0.0470, 0.2456),
    # 120 deg about the shoulder (77.5999, 175.6701) mm at the same 18.57 mm
    # radius. At 153.6 deg (58, 184) the offset connector landed by the lower
    # arrow (58.3, 166.7) and crossed its own arc up to the shelf above
    # (machinist review 41bbeec): seeded nearer the upper end, it lands on
    # the arc's upper part, below and right of the shelf, outside the arc.
    "FlankToSide": (0.0683, 0.1918),
    # The lower corner's arc and shelf mirror the upper pair's about the
    # side faces' midpoint (Y150 mm): its one-row text below the height's
    # Y98.66 witness.
    "LowerFlankToSide": (0.0683, 0.1082),
    "KnifeRidgeRadius": (0.1890, 0.221),
}
# Keep the native arc radius. R3's low shelf routed through the final SEAT T.
# Above the height's Y201.3401 witness, the two-row block stays left of the
# X74.5999 ridge witness. Keep the per-stub count and value on one line;
# verify the unchanged arc's connector and the complete text in the PDF.
FLANK_TEXT_XY = (0.04365, 0.211)
LOWER_FLANK_TEXT_XY = (0.04365, 0.089)
RIDGE_WITNESS_GAP = 0.010
TOP_KEEP = {
    # The model width is authored at the plan's middle Z. Its native
    # witnesses therefore start at Y130 mm, not at the end face: R7 crossed
    # the spring callout and diameter. _clear_plate_width_witnesses starts
    # both 1 mm beyond the actual projected +Z end, preserving visible tails.
    # Keep the existing bottom dimension line and full width value.
    "PlateWidth": (0.266, 0.0813),
    # Right of the -Z rib's three lines (they end at x 0.4007; at 0.395 its
    # line crossed "DRILL", farm r7); the value ends inside the border.
    "PlateLength": (0.405, _TOP_ORIGIN_Y),
    # The boss's diameter names the web arcs' ends under its value; its
    # four lines stand left of its leader, above the anchor tap's callout.
    "AnchorOuterDia": (0.145, 0.168),
    # The local corner limit, on the web-to-boss corner (owner rulings
    # 2026-12-02, Q28 A and Q28b A): one row below and left of the corner,
    # its right end left of the boss X location's extension line (x 0.1972),
    # so the leader rises at about 70 deg through the fillet's centre onto
    # the arc (farm r13: from (0.175, 0.118) it ran up that extension line
    # and its shelf touched the 3.00; its reason rows read as rationale).
    "MilledCornerRadius": (0.184, 0.111),
    # Plan geometry: the cylinder band x 0.2286..0.2417, the -Z plate end at
    # y 0.1713 with its stub to 0.1821, the +Z end at 0.0919, the summation
    # web's arcs from the boss (x 0.2021) to the cylinder ends.
    # Inside the web's upper arc (centre (0.1718, 0.1994), 69.4 sheet mm,
    # visible from -70 to -37 deg round it).  The leader starts at the text's
    # left end, at -60 deg and 46 mm from the centre, so it lands on the
    # visible arc: from -93 deg (farm r5) or -72 deg (r4) SolidWorks moved the
    # arrow to the opposite side, ruling the radius across the sheet.  Text
    # inside the arc rules the radius from its centre (farm r6), clear of
    # everything but the front view's rib-arc callout (see FRONT_KEEP).  The
    # text's far corner stays 7 mm inside the arc, 8 mm under the 21.72.
    # Foreshortened (_shorten_radii): the full line from the centre read as
    # a loose line (machinist review r8).
    "SummationArcRadius": (0.2077, 0.1613),
    # Left of the -Z stub. Native text spanned x 213.0267..233.9732 mm
    # against the stub's x 232.2987 mm outline; move its anchor 5 mm left
    # to target 3.3 mm box clearance. Both stubs are one prism, so the length
    # remains the hidden KnifeStubReference's, along its -X side. The ROOT
    # R.13 MAX row under it is wider: the stub's outline and centreline
    # struck its MAX (farm r17b machinist review), so 8 mm further left.
    "KnifeStubLength": (0.2105, _top_xy(0.0, -PLATE_Z_MINUS)[1] + 0.0054),
    # One model-owned 3X thickness sizes all three ribs, above its span.
    # R2's native text hangs LEFT of this anchor: x 191.1396..209.5 mm
    # crossed the boss-X witness at x 197.2187. Move the complete native
    # text/shoulder/arrow column 16 mm left, not toward the diameter above.
    # The translated native span x 175.1396..193.5 leaves 3.7187 mm to that
    # witness and 7.6201 mm to MID RIB CENTRE. Confirm regenerated native ink.
    "EdgeRibThickness": (0.1935, 0.1035),
    # The cylinder's diameter across its band, from the part's hidden
    # CylinderReference line (machinist review r10: in the front view its
    # leader landed on the rib outline that hides it).  Its text stands left
    # of the band, 2.8 mm over the line, which the dimension line covers
    # (farm r11: the dimension line prints that far below its text): right
    # of the boss's 76.20 extension line (x 0.1972), above and right of the
    # relocated 3X 5.00 block, and 2.3 mm clear of the web's lower arc.
    "CylinderDia": (0.209, _top_xy(0.0, -CYLINDER_REFERENCE_Z)[1] + 0.0028),
    # The spring row's native BASIC locators (SpringRowCoordinates).  The
    # four-place boxed 1.5689 nearly fills its span: at 0.248 its box touched
    # the hole column's extension line, at 0.243 axis A's (machinist review);
    # centred between them it clears both.
    "SpringRowX": (0.2455, 0.0723),
    # The start Z spans 6.4 mm of sheet; text between the arrows would sit on
    # its own line, so it hangs above the span. Each of these vertical
    # dimensions draws its line at its text's right end (farm r1 2026-10-16:
    # the 19X pitch text 0.275..0.2958 with its line there), so the start-Z
    # text starts 4 mm right of that line -- at 0.292 its shoulder crossed it
    # -- and stays left of the body-span line (0.396).  Both texts ride with
    # the hole column (seed centre at sheet y 0.0961 at the 0.8 arm offset).
    "SpringStartZ": (0.300, _top_xy(HOLE_X, -HOLE_Z_LAST)[1] + 0.0099),
    "SpringPitch": (0.275, _top_xy(HOLE_X, -HOLE_Z_LAST)[1] + 0.0054),
}
# name -> (model mm) each imported BASIC spring locator must measure.
SPRING_ROW_NOMINALS = {
    "SpringRowX": HOLE_X,
    "SpringStartZ": HOLE_END_OFFSET_LAST,
    "SpringPitch": CHANNEL_PITCH,
}
# VIEW F at 1:1, model X reversed. All stations, thickness and caption ride
# with the view; their ink clears D's native X192.6 mm outer extent.
BACK_KEEP = {
    "PlateThickness": (BACK_CENTER[0] - 0.072, BACK_CENTER[1] - 0.017),
    "ReceiverX0": (BACK_CENTER[0] - 0.005, BACK_CENTER[1] + 0.0315),
    "ReceiverX1": (BACK_CENTER[0] - 0.095, BACK_CENTER[1] + 0.0245),
    "ReceiverY0": (BACK_CENTER[0] - 0.082, BACK_CENTER[1] + 0.0085),
}
# Keep the native blind-tap callout below the receiver; its only added row
# identifies the bracket these holes fasten.
MOUNTING_CALLOUT_XY = (BACK_CENTER[0] + 0.025, BACK_CENTER[1] - 0.035)
# Keep the caption below the complete receiver callout; native regeneration
# must check its clearance after any wording change.
BACK_VIEW_NOTE_XY = (BACK_CENTER[0] - 0.075, BACK_CENTER[1] - 0.066)
# The two numbered notes, in the open band under detail D's label, left of
# the title block (their top-left corner): seven lines down to about 0.020, under the SCALE line.
NOTES_XY = (0.016, 0.053)
# Sheet 1's plan names sheet 2's view: a letter arrow onto the -Z end, the
# face VIEW F looks at (fr_rocker_arm_support's VIEW B arrow).  Its tip is
# on the receiver rib's outer edge at model x 21.4 (sheet x 0.246), between
# the hex stub (x 0.2335..0.2375) and the 20X frame's leader (x 0.2545); the
# letter stands 8 mm above the edge, under that frame (bottom 20.7 mm over
# the edge: frame and letter both ride _MINUS_END_Y).
# The leader leaves the letter's right side, VIEW_F_LEADER_DX right of the
# note's left (farm r13: note x 0.24422, leader start 0.24775), so the note
# stands that far left of the tip and the arrow drops square onto the end
# face.  Centred over the tip it leant 9 degrees, and machinist review r13
# read it as looking down onto the rib, like the plan, not at the end face.
# (note upper-left, leader tip) in sheet metres.
VIEW_LETTER_HEIGHT = 0.005
VIEW_F_LEADER_DX = 0.00353
# Sheet y of the body's -Z end in the plan: the annotations hung over that
# end keep their clearances to it wherever the end stands.
_MINUS_END_Y = _top_xy(0.0, -PLATE_Z_MINUS)[1]
_VIEW_F_TIP = _top_xy(21.4, -PLATE_Z_MINUS)
VIEW_F_ARROW = (
    (_VIEW_F_TIP[0] - VIEW_F_LEADER_DX, _VIEW_F_TIP[1] + 0.013),
    _VIEW_F_TIP,
)
# Sheet 1's end profile is VIEW G, so the plan carries its arrow too: up onto
# the +Z end (datum B) at model x 7.2 (sheet x 0.2389), 1.4 mm right of the
# hex stub, with datum B's tag moved right to leave the letter room.  The
# letter hangs below the edge and the leader leaves its left side, so the
# note stands at the tip (the left margin is squared on readback); its foot
# stays 3 mm over the 76.20/39.85 dimension line (y 0.0784).
_VIEW_G_TIP = _top_xy(7.2, -PLATE_Z_PLUS)
VIEW_G_ARROW = (
    (_VIEW_G_TIP[0] - 0.0004, _VIEW_G_TIP[1] - 0.005),
    _VIEW_G_TIP,
)
# VIEW G's label stands under the end profile, right of Detail D's identifier
# and above the spring-pattern frame's leader. The point is its upper-left.
FRONT_VIEW_NOTE_XY = (0.258, 0.2120)


def _dress_bracket_depth_callout(callout: Any) -> None:
    """Keep native receiver depths; let the drill's decimals carry its general band."""
    from win32com.client.dynamic import Dispatch as dynamic_dispatch

    required_depths = {
        "hw-threaddepth": THREAD_DEPTH,
        "hw-tapdrldepth": DRILL_DEPTH,
    }
    for raw in callout.GetHoleCalloutVariables() or ():
        # Concrete callout interfaces alias the generic metadata DISPIDs.
        variable = dynamic_dispatch(raw._oleobj_)
        variable_name = str(variable.VariableName)
        if variable_name not in required_depths:
            continue
        length = _early_bound(raw, "ICalloutLengthVariable")
        expected_depth = required_depths.pop(variable_name)
        if abs(float(length.Length) * 1000.0 - expected_depth) > 1e-5:
            raise RuntimeError(f"bracket mounting callout has wrong {variable_name}")
        observed = (
            int(variable.ToleranceType),
            float(variable.ToleranceMin) * 1000.0,
            float(variable.ToleranceMax) * 1000.0,
        )
        _telemetry.info(
            f"bracket mounting callout {variable_name} imported tolerance "
            f"(type, lower mm, upper mm) = {observed!r}"
        )
        # Callout variables own their presentation, independently of the
        # source-model dimension tolerance. Keep the full thread's MIN.
        if variable_name == "hw-threaddepth":
            variable.ToleranceType = 5  # swTolType_e.swTolMIN
            if int(variable.ToleranceType) != 5:
                raise RuntimeError(
                    "bracket mounting callout full-thread depth did not "
                    "persist as a MIN limit"
                )
            continue
        # The source band is the title block's own row at the callout's places
        # on this sheet's unit (accessor, not a parsed display string).
        if not math.isclose(
            DRILL_DEPTH_BAND, printed_band_mm(RECEIVER_DRILL_DEPTH_PLACES, unit=UNIT)
        ):
            raise RuntimeError("bracket tap drill depth must retain its ordinary symmetric band")
        # As for the knife-mount drill-angle callout, suppress only the
        # variable's explicit band. Native .26 then inherits .XX ±.01;
        # the source Hole Wizard dimension keeps its bounded symmetric band.
        variable.ToleranceType = 0  # swTolType_e.swTolNONE
        length.Precision = RECEIVER_DRILL_DEPTH_PLACES
        if (
            int(variable.ToleranceType) != 0
            or int(length.Precision) != RECEIVER_DRILL_DEPTH_PLACES
        ):
            raise RuntimeError(
                f"bracket mounting callout tolerance for {variable_name} did not "
                f"persist: wanted the inherited title-block band at "
                f"{RECEIVER_DRILL_DEPTH_PLACES} places"
            )
    if required_depths:
        raise RuntimeError(f"bracket tap callout omits native depths: {required_depths}")


def _set_callout_below(display: Any, text: str, *, label: str) -> None:
    """Write ``text`` under a native hole callout and read it back.

    swDimensionTextCalloutBelowDefinition (8) pairs with the writable
    swDimensionTextCalloutBelow (4); the prefix, size and depth definitions
    stay untouched, so the Hole Wizard variables stay associative
    (draw_sm_gooseneck._set_tap_callout_below)."""
    definitions = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    below = definitions[8].replace("\r", "").rstrip()
    updated = f"{below}\n{text}" if below else text
    display.SetText(4, updated)
    if str(display.GetText(8) or "").replace("\r", "") != updated or any(
        str(display.GetText(part) or "") != definitions[part] for part in (5, 6, 7)
    ):
        raise RuntimeError(
            f"{label} callout row or native definitions did not persist: "
            f"{[str(display.GetText(part) or '') for part in (5, 6, 7, 8)]!r}"
        )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open summing-lever source", adapter.open_model(str(SOURCE)))
    source_model = adapter.currentModel
    read_required_properties(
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
            "Back View Note",
            "Front View Note",
            "Receiver Isometric View Note",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
            "Isometric View Note",
            "Back View Note",
            "Front View Note",
            "Receiver Isometric View Note",
        ),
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
            0: "Summing Lever Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "summing lever; gray iron; knife-edge first-class lever",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    create_blank_drawing_sheets(adapter, SHEET_NAMES, label="summing lever package")
    drawing = _early_bound(drawing_model, "IDrawingDoc")
    if not drawing.ActivateSheet(SHEET_NAMES[0]):
        raise RuntimeError("failed to activate lever geometry sheet")

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(1, 2))
    top = place_view(adapter, str(SOURCE), "*Top", *TOP_CENTER, scale=(1, 2))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 4))
    for view in (top, iso):
        _hidden_lines_removed_without_greyed_pass(view)

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DIMENSIONS_BY_FEATURE,
    )
    _assert_counter_flank_angle(adapter, front_annotations)
    # Retain the acute arc on the counter arm and the boss-side text shelf.
    offset_dimension_text(
        adapter, front_annotations, {"MiddleRibCounterAngle": (0.206, 0.249)},
    )
    # The cylinder's diameter lives in a reference sketch the part saves
    # hidden (its band shows no silhouette to dimension): the hidden-owner
    # curate shows it in the plan, the one view that dimensions it.
    top_annotations = curate_hidden_dimensions(
        adapter,
        top,
        keep=TOP_KEEP,
        view_label="top",
        dimensions_by_feature=DIMENSIONS_BY_FEATURE,
    )
    assert_imported_precision(
        adapter, top_annotations, DRAWING_PRECISION["CoefficientsPlate"],
    )
    _attach_radial_leaders(
        adapter, front_annotations, ("EdgeRibFrontArcR",),
        label="front",
    )
    _attach_radial_leaders(
        adapter, top_annotations, ("SummationArcRadius",), label="top"
    )
    _shorten_radii(adapter, top_annotations, ("SummationArcRadius",), label="top")
    _land_milled_corner_leader(adapter, top_annotations)
    _apply_callouts(
        adapter, [*front_annotations, *top_annotations], label="lever geometry",
    )
    check_boss_faces = _boss_face_location_check(adapter, front)
    _plate_top_datum(adapter, front)
    _clear_plate_width_witnesses(adapter, top, top_annotations)
    # Single near-rim arrow on boss Ø19.05 so its line does not cross the
    # anchor-tap callout leader through the tap centre.
    [boss_dia] = [
        annotation
        for annotation in top_annotations
        if dimension_name(adapter, annotation) == "AnchorOuterDia"
    ]
    set_near_side_diameter(boss_dia, "boss diameter")

    # Counter-anchor tap callout in top plan: pick the circular rim (left
    # quadrant, not centre) so the leader runs up-left between the boss and
    # Ø19.05, clear of the mid-rib callout and boss Z location.
    anchor_tap_edge = _top_xy(TIP_X - COUNTER_R, 0.0)
    anchor_callout = add_native_hole_callout(
        adapter,
        top,
        edge_xy=anchor_tap_edge,
        callout_xy=(0.145, 0.140),
        label="anchor tap",
    )
    set_hole_callout_precision(anchor_callout, COUNTER_TAP_PRECISION, label="anchor tap")

    # Datum A is the common knife-edge pivot ridge, tagged in Detail D on sheet 2.
    # One sweep of the plan's visible edges serves every
    # named pick below.  The ridge is the hexagon's top vertex line, y =
    # HEX_H/2 (vertex-up sketch centred on the pivot axis,
    # build_sm_summing_lever._hex_knife), rounded at R.004 MAX: the plan shows
    # the round's two tangent lines 0.05 sheet mm either side of it, and the
    # finish names the +X one (the edge of the upper-right face it controls)
    # by entity.  A SolidWorks Top view reverses model Z on the sheet: the
    # negative sheet offset selects the +Z ridge.
    top_edges = scan_view_edges(top, label="summing lever top plan")
    ridge_x, ridge_y = KNIFE_RIDGE_TANGENT_XY
    stub_mid_plus = PLATE_Z_PLUS + HEX_DEPTH / 2.0
    stub_mid_minus = PLATE_Z_MINUS - HEX_DEPTH / 2.0
    finish_ridge = top_edges.exact_line_through(
        (ridge_x, ridge_y, stub_mid_plus), label="+Z knife-edge ridge round"
    )
    # Use the compact 2.5 mm finish body inside the lower pocket (between the
    # 76.20 witness, 76.20/39.85 line, and plate), clear of the 5.08 arrow and stub.
    add_surface_finish(
        adapter,
        top,
        edge_entity=finish_ridge.edge,
        leader_attach_xy=_top_xy(ridge_x, -stub_mid_plus),
        symbol_xy=(0.216, 0.084),
        control=surface_finish_by_key(SURFACE_FINISHES, "knife_edge_ridge"),
        label="knife-edge ridge finish",
        char_height=0.0025,
    )
    # Both knife edges seat, so the -Z ridge carries the same finish above the
    # -Z stub (right of the 21.72 line, between the F arrow and 20X frame).
    add_surface_finish(
        adapter,
        top,
        edge_entity=top_edges.exact_line_through(
            (ridge_x, ridge_y, stub_mid_minus), label="-Z knife-edge ridge round"
        ).edge,
        leader_attach_xy=_top_xy(ridge_x, -stub_mid_minus),
        symbol_xy=(0.233, _MINUS_END_Y + 0.0147),
        control=surface_finish_by_key(SURFACE_FINISHES, "knife_edge_ridge_minus_z"),
        label="-Z knife-edge ridge finish",
        char_height=0.0025,
    )
    # X location of the anchor tap from datum A's -Z knife-edge pivot ridge:
    # a plain title-block dimension. The owned centreline depicts its
    # theoretical sharp (rule 16); nominally the +Z ridge shares that axis,
    # but the opposite manufactured ridge is not the datum feature. Both
    # this dimension and the spring row's BASIC X use the same -Z reference.
    # The other endpoint is the tap rim on the boss top, centre
    # (TIP_X, ANCHOR_H/2, 0), placed by _counter_anchor_tap. The mid rib's
    # apex shares the anchor tap's X station.
    ridge_dim_edge = _top_xy(0.0, -PLATE_Z_MINUS + 0.3 * HEX_DEPTH)
    anchor_tap_bottom = _top_xy(TIP_X, -COUNTER_R)
    ridge_axis = _ridge_centerline(adapter, top)
    anchor_rim = top_edges.circle_at(
        (TIP_X, ANCHOR_H / 2.0, 0.0),
        COUNTER_R,
        axis=(0.0, 1.0, 0.0),
        label="counter-anchor tap rim",
    )
    ridge_entity_types = ("SKETCHSEGMENT", "EDGE")
    anchor_location = add_edge_dimension(
        adapter,
        top,
        p0=ridge_dim_edge,
        p1=anchor_tap_bottom,
        text_xy=(0.216, 0.0723),
        label="anchor tap X location",
        orientation="horizontal",
        entity_types=ridge_entity_types,
        entities=(ridge_axis, anchor_rim.edge),
    )
    assert_dimension_measures(
        adapter,
        anchor_location,
        expected_mm=-TIP_X,
        label="anchor tap X location",
        entities=(ridge_axis, anchor_rim.edge),
        entity_types=ridge_entity_types,
    )

    # Anchor-tap pattern control: datum B on the +Z plate end (bottom of view,
    # since Top view maps +Z down; seed hole is HOLE_Z_LAST marching -Z by
    # CHANNEL_PITCH), BASIC row-X / start-Z / pitch off A|B, datum C clocking,
    # native thread callout, and 20X position frame.
    # Datum B sits right of the +Z stub (10.2 mm right of pick, clear of VIEW G).
    # Select entities explicitly: coordinate hit-testing at the plate corner
    # can resolve to the rib flange 5.08 mm inboard (#1105), and equal-pitch
    # holes are indistinguishable by value alone.
    plate_end_edge = _top_xy(10.0, -PLATE_Z_PLUS)
    end_edge = _end_face_edge(top_edges, x_mm=10.0)
    add_datum_feature(
        adapter,
        top,
        edge_entity=end_edge.edge,
        symbol_xy=(plate_end_edge[0] + 0.0102, plate_end_edge[1] - 0.0035),
        datum="B",
        label="plate +Z end face",
    )
    # Boss Z location from datum B (3.00 in; -Z end extends .25 farther per
    # #1038 owner ruling 4). Pick the inboard end-line corner so the witness
    # runs under the lower web arc, with text left of the boss.
    boss_z_pick = _top_xy(
        min(point[0] for point in end_edge.line) + 1.0, -PLATE_Z_PLUS
    )
    boss_z = add_edge_dimension(
        adapter,
        top,
        p0=boss_z_pick,
        p1=anchor_tap_edge,
        text_xy=(0.150, 0.111),
        label="anchor boss Z location",
        orientation="vertical",
        entities=(end_edge.edge, anchor_rim.edge),
    )
    assert_dimension_measures(
        adapter,
        boss_z,
        expected_mm=PLATE_Z_PLUS,
        label="anchor boss Z location",
        entities=(end_edge.edge, anchor_rim.edge),
    )
    # Extend the boss's plan axis through the middle rib: the existing 3.00
    # now visibly locates their shared Z0 station without another dimension.
    _owned_centerline(
        adapter, top,
        (
            (TIP_X - ANCHOR_R - RECEIVER_AXIS_OVERRUN_MM, 0.0, 0.0),
            (RIB_REACH + RECEIVER_AXIS_OVERRUN_MM, 0.0, 0.0),
        ),
        label="boss and middle rib centreline",
    )
    # The row X, start Z and pitch are the part's own BASIC locators
    # (SpringRowCoordinates: X off datum A's -Z ridge axis, start Z off datum
    # B's end, each to a hole centre), imported with the plan's dimensions.
    _assert_spring_row_locators(adapter, top_annotations)
    # The 20X callout hangs on hole 7, in the open field right of the column
    # and clear of the mid-rib witnesses.
    callout_hole_z = HOLE_Z_LAST - (HOLE_COUNT // 2 - 3) * CHANNEL_PITCH
    callout_rim = top_edges.circle_at(
        (HOLE_X, COEFFICIENT_TOP_Y, callout_hole_z),
        HOLE_DIA / 2.0,
        axis=(0.0, 1.0, 0.0),
        label="spring-hole callout rim",
    )
    spring_callout = add_native_hole_callout(
        adapter,
        top,
        edge=callout_rim.edge,
        callout_xy=(0.310, _top_xy(HOLE_X, -callout_hole_z)[1] + 0.0015),
        label="spring-hole pattern",
    )
    set_hole_callout_precision(
        spring_callout, SPRING_TAP_PRECISION, label="spring-hole pattern"
    )
    _set_callout_below(spring_callout, SPRING_TAP_CALLOUT_BELOW, label="spring-hole pattern")
    # Top view reverses model Z, putting -HOLE_Z_FIRST at the top of the column.
    # Place the frame above the +Z stub so the leader drops cleanly over ~5 mm
    # of plate. Select the seed rim by entity at its upper-left quadrant so
    # hit-testing cannot snap onto the adjacent rib corner.
    seed_rim = top_edges.circle_at(
        (HOLE_X, COEFFICIENT_TOP_Y, HOLE_Z_FIRST),
        HOLE_DIA / 2.0,
        axis=(0.0, 1.0, 0.0),
        label="spring-hole seed rim",
    )
    rim_step = HOLE_DIA / 2.0 * math.sqrt(0.5)
    add_feature_control_frame(
        adapter,
        top,
        edge_entity=seed_rim.edge,
        leader_attach_xy=_top_xy(HOLE_X - rim_step, -HOLE_Z_FIRST + rim_step),
        frame_xy=(0.2133, _MINUS_END_Y + 0.0309),
        characteristic="position",
        tolerance=GEOMETRIC_TOLERANCES_IN["spring-hole pattern position"],
        datums=("A", "B", "C"),
        diameter=True,
        quantity="20X",
        label="spring-hole pattern position",
    )
    _add_view_arrow(adapter, top, BACK_VIEW_LETTER, VIEW_F_ARROW)
    _add_view_arrow(adapter, top, FRONT_VIEW_LETTER, VIEW_G_ARROW)
    add_property_linked_note(adapter, "Front View Note", *FRONT_VIEW_NOTE_XY)
    # Detail E: the +Z knife-insert slot and shank from the plan, sized by
    # the hidden slot reference shown only while the detail is made.
    with part_sketches_shown(
        adapter, source_model, SLOT_SKETCHES, label="knife slot reference", base_view=top,
    ):
        slot_detail = _detail_view(
            adapter,
            top,
            centre_mm=(0.0, KNIFE_SHANK_TOP_Y, SLOT_DETAIL_CENTRE_Z),
            radius_m=SLOT_DETAIL_RADIUS_M,
            at_xy=SLOT_DETAIL_CENTER,
            scale=SLOT_DETAIL_SCALE,
            letter=SLOT_DETAIL_LETTER,
            label_xy=SLOT_DETAIL_LABEL_XY,
            letter_offset=SLOT_DETAIL_LETTER_OFFSET,
            label="knife slot detail",
        )
        _hidden_lines_removed_without_greyed_pass(slot_detail)
        slot_annotations = curate_hidden_dimensions(
            adapter,
            slot_detail,
            keep=SLOT_KEEP,
            view_label="knife slot detail",
            dimensions_by_feature=DIMENSIONS_BY_FEATURE,
        )
    _apply_callouts(adapter, slot_annotations, label="knife slot detail")

    # The isometric's view label, under the iso.
    add_property_linked_note(adapter, "Isometric View Note", 0.330, 0.205)

    if not drawing.ActivateSheet(SHEET_NAMES[1]):
        raise RuntimeError("failed to activate bracket receiver sheet")
    back = place_view(adapter, str(SOURCE), "*Back", *BACK_CENTER, scale=(1, 1))
    receiver_iso = place_view(
        adapter, str(SOURCE), octant_view_name(*RECEIVER_ISOMETRIC_OCTANT),
        *ISO_CENTER, scale=(1, 4),
    )
    for view in (back, receiver_iso):
        set_hidden_lines_removed(adapter, view)
    # The reference envelope is hidden in the saved part. Show it only while
    # creating/curating D; its native items select through their existing parent.
    with part_sketches_shown(
        adapter,
        source_model,
        KNIFE_SKETCHES,
        label="knife envelope",
        base_view=back,
    ):
        detail = _knife_detail(adapter, back)
        _hidden_lines_removed_without_greyed_pass(detail)
        # Hide stub-root blend tangent edges so radiating seams do not strike
        # datum A's box in Detail D.
        detail_view = _early_bound(detail, "IView")
        detail_view.SetDisplayTangentEdges2(0)  # swTangentEdgesHidden
        if int(detail_view.GetDisplayTangentEdges2()) != 0:
            raise RuntimeError("failed to hide Detail D's tangent edges")
        detail_view.UpdateViewDisplayGeometry()
        detail_annotations = curate_hidden_dimensions(
            adapter,
            detail,
            keep=DETAIL_KEEP,
            view_label="knife detail",
            dimensions_by_feature=DIMENSIONS_BY_FEATURE,
        )
    _attach_radial_leaders(
        adapter, detail_annotations, ("KnifeRidgeRadius",), label="knife detail",
    )
    _assert_knife_ridge_radius(adapter, detail_annotations)
    _ridge_datum(adapter, detail)
    _apply_callouts(adapter, detail_annotations, label="knife detail")
    _clear_ridge_witnesses(adapter, detail, detail_annotations)
    _place_flank_text(adapter, detail_annotations)
    _place_flank_text(adapter, detail_annotations, "LowerFlankToSide", LOWER_FLANK_TEXT_XY)
    back_edges = scan_view_edges(back, label="bracket receiver face")
    mounting_rims = _mounting_rims(back_edges)
    # Below VIEW F, clear of the receiver stations and the detail's width.
    mounting_callout = add_native_hole_callout(
        adapter, back, edge=mounting_rims[0].edge,
        callout_xy=MOUNTING_CALLOUT_XY, label="two blind bracket mounting taps",
        process=BRACKET_TAP_CALLOUT_PROCESS,
    )
    set_hole_callout_precision(
        mounting_callout, BRACKET_TAP_PRECISION, label="two blind bracket mounting taps"
    )
    _dress_bracket_depth_callout(mounting_callout)
    back_annotations = curate_hidden_dimensions(
        adapter,
        back,
        keep=BACK_KEEP,
        view_label="bracket receiver",
        dimensions_by_feature=DIMENSIONS_BY_FEATURE,
    )
    check_plate_thickness = _plate_thickness_check(adapter, back, back_annotations)
    _apply_callouts(adapter, back_annotations, label="bracket receiver")
    _receiver_axis_centerline(adapter, back)
    check_knife_height = _knife_height_location_check(adapter, back)
    check_knife_wall = _knife_wall_location_check(adapter, back)
    # Keep the removed-view identity below the actual end profile.
    add_property_linked_note(adapter, "Back View Note", *BACK_VIEW_NOTE_XY)
    check_material = _fit_material_notes(adapter)
    if not drawing.ActivateSheet(SHEET_NAMES[1]):
        raise RuntimeError("failed to reactivate bracket receiver sheet")
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)
    # The existing sheet-2 pictorial now shows the continuous backing from
    # below, through the part's persisted and natively read-back octant view.
    add_property_linked_note(adapter, "Receiver Isometric View Note", 0.322, 0.205)
    check_thread_annotations = _finished_thread_annotation_check(
        adapter,
        (
            ("anchor tap", top, anchor_callout),
            ("spring-hole pattern", top, spring_callout),
            ("two blind bracket mounting taps", back, mounting_callout),
        ),
    )
    _remove_redundant_thread_notes(adapter)
    check_thread_annotations()
    check_dimension_ownership = _dimension_ownership_check(
        adapter,
        (
            (SHEET_NAMES[0], "VIEW G", front, FRONT_KEEP),
            (SHEET_NAMES[0], "top", top, TOP_KEEP),
            (SHEET_NAMES[0], "geometry isometric", iso, ()),
            (SHEET_NAMES[0], "knife slot detail E", slot_detail, SLOT_KEEP),
            (SHEET_NAMES[1], "knife detail D", detail, DETAIL_KEEP),
            (SHEET_NAMES[1], "VIEW F", back, BACK_KEEP),
            (SHEET_NAMES[1], "receiver isometric", receiver_iso, ()),
        ),
    )
    check_dimension_ownership()

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Summing Lever Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        expected_sheet_names=SHEET_NAMES,
        # This recipe deletes and proves its actual note inventory, as top-frame
        # does; the shared exact-count guard remains unchanged for other recipes.
        # Recheck after the final rebuild, before either drawing or PDF is saved.
        settled_checks=(
            check_thread_annotations, check_plate_thickness, check_dimension_ownership,
            check_boss_faces, check_knife_height, check_knife_wall, check_material,
        ),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

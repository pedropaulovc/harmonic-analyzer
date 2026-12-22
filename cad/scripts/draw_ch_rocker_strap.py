r"""Create the manufacturing drawing for the rocker strap (MHA-CH-13).

Under ``cad/docs/drawing-guidelines.md``, in decimal inch (the part's
``drawing_unit: in``): the flat strap of the built-up rocker arm MHA-CH-06
(``ch_rocker_strap_spec``), every size a native model dimension of its one
profile sketch, located from the Ø.4000 hub hole's centre (rule 10): the top
edge's height over the hole and the bottom edge's depth under it, both on the
hole's vertical centreline (its centre mark's extended arms), which is the
part's symmetry axis and so carries both arcs' centres (~32 in off the
sheet); each arc's own radius; both tip corners' and both taper feet's
offsets, and the 2X radial tip land; the parenthesised overall length across
the tip corners ties the two offsets together (rule 10: the overall size is
conspicuous). The hole prints the .4000 reamer's size with no band, names
the MHA-CH-12 hub turned to it (rule 4, made to fit; the bond clearance is the
hub sheet's) and keeps both its edges sharp (the title block's break would
groove the bonded root); the finished MHA-CH-06's three #47 holes are placed
from the same hub hole, the rod pin's to its own +/-.002, their drill and
count one native callout; the thickness, on the end view, names the rod fork
it runs in. No notes, no datums, no frames, no roughness symbol (rule 6: a
bonded bore carries none). The decimal places and bands are the PART's
(``ch_rocker_strap_notes.DRAWING_PRECISION``); this script only reads them
back off the sheet.

Run with SolidWorks open::

    uv run python cad\scripts\draw_ch_rocker_strap.py ch-rocker-strap
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import dimension_name, place_view

import _telemetry
from _check import check
from _com import _early_bound
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    stamp_drawing_summary,
)
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_edge_dimensions import add_edge_dimension, assert_dimension_measures
from _drawing_edges import scan_view_edges
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _printed_limits import limits
from _hole_spec import blind_cut_dia_mm, drill_process
from _printed_tolerance import (
    angular_band_deg,
    drilled_oversize_mm,
    drilled_undersize_mm,
)
from _session import run_build
from ch_rocker_arm_notes import (
    TOP_EDGE_CHAMFER,
    TOP_EDGE_CHAMFER_CALLOUT,
    TOP_EDGE_CHAMFER_MAX,
    TOP_EDGE_CHAMFER_MIN,
)
from ch_rocker_arm_spec import (
    _ALPHA_TOP,
    REF_HOLE_BELOW_PIVOT,
    REF_HOLE_SPEC,
    REF_HOLE_X,
    REF_HOLE_Y,
)
from ch_rocker_hub_fit import STRAP_HOLE_BAND
from ch_rocker_strap_notes import (
    DIMENSION_CALLOUTS,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    HOLE_CALLOUT,
    HOLE_EDGE_CALLOUT,
    REF_HOLE_MATE_CALLOUT,
    STRAP_FIT_CALLOUT,
    TIP_LAND_ANGLE_PREFIX,
)
from ch_rocker_strap_spec import (
    ARM_THICKNESS,
    ARM_THICKNESS_BAND,
    BOT_END_X,
    BOT_END_Y,
    BOTTOM_EDGE_BAND,
    BOTTOM_EDGE_BELOW_PIVOT,
    CENTER_Y,
    DRAWING_REFERENCE_PRECISION,
    HOLE_DIA,
    HUB_NUMBER,
    PIVOT_MID_Y,
    R_BOTTOM,
    R_TOP,
    ROD_HOLE_ABOVE_PIVOT,
    ROD_HOLE_LOCATION_BAND,
    ROD_HOLE_X,
    ROD_HOLE_Y,
    ROD_TIP_X,
    ROD_TIP_Y,
    TIP_FACE,
    TOP_EDGE_ABOVE_PIVOT,
    TOP_EDGE_BAND,
    TOP_END_X,
    TOP_END_Y,
    UNIT,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["ch_rocker_strap"]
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

# 292.5 mm strap at 1:1 across the upper sheet, 2.5 mm end view on the right.
# Captioned 1:2 isometric (avoids stair-stepping on the thin plate) and note
# sit below left of the title block (x < 0.215), under the foot-offset line.
SHEET_SCALE = (1.0, 1.0)
VIEW_SCALE = (1, 1)
ISO_SCALE = (1, 2)
FRONT_CENTER = (0.185, 0.185)
RIGHT_CENTER = (0.385, FRONT_CENTER[1])  # projected: same row as the front
ISO_CENTER = (0.135, 0.082)
ISO_CAPTION_XY = (0.105, 0.052)  # centred under the pictorial's low end


def _front(x_mm: float, y_mm: float) -> tuple[float, float]:
    """Sheet point of a model (x, y) on the 1:1 front view, whose box is
    centred on FRONT_CENTER: x spans +-ROD_TIP_X, y 0..TOP_END_Y."""
    return (
        FRONT_CENTER[0] + x_mm / 1000.0,
        FRONT_CENTER[1] + (y_mm - TOP_END_Y / 2.0) / 1000.0,
    )


_HOLE = _front(0.0, PIVOT_MID_Y)
# Tip offsets share a dimension line above the strap; taper-foot offsets share
# one below, meeting on the hole centre's extension line. Between the strap and
# lower line: R31.5 far left (below both arcs so its leader stays outside its
# circle), bottom depth left of the hole, hole callout right, and R32.1 right
# of that. Top height sits left of the hole. Vertical dimension text extends
# left of its line, so depth sits 12 mm left of the hole and R31.5 at x = 0.090.
TIP_LINE_Y = 0.232
FOOT_LINE_Y = 0.125
# Overall length sits on the outermost row above the tip offsets, below the
# top border (~0.267).
OVERALL_LINE_Y = 0.249
FRONT_KEEP = {
    "TailTipX": (FRONT_CENTER[0] - ROD_TIP_X / 2000.0, TIP_LINE_Y),
    "RodTipX": (FRONT_CENTER[0] + ROD_TIP_X / 2000.0, TIP_LINE_Y),
    "BottomTailX": (FRONT_CENTER[0] - BOT_END_X / 2000.0, FOOT_LINE_Y),
    "BottomRodX": (FRONT_CENTER[0] + BOT_END_X / 2000.0, FOOT_LINE_Y),
    "TopRadius": (FRONT_CENTER[0] - 0.095, 0.166),
    "BottomRadius": (FRONT_CENTER[0] + 0.115, 0.166),
    "BottomBelowPivot": (_HOLE[0] - 0.012, 0.160),
    # Callout rows stack upward from y; 0.149 clears the strap's bottom edge
    # above and the foot-offset line below.
    "HoleDia": (_HOLE[0] + 0.060, 0.149),
    "TopAbovePivot": (_HOLE[0] - 0.035, 0.207),
    # The reference holes: both 1.000 offsets over the strap, meeting on the
    # hub hole's centreline inside the top height's line; their one height
    # under the hole outside that line, its text over the strap.
    "RefHoleLeftX": (_HOLE[0] - REF_HOLE_X / 2000.0, 0.207),
    "RefHoleRightX": (_HOLE[0] + REF_HOLE_X / 2000.0, 0.207),
    "RefHoleBelowHub": (_HOLE[0] - 0.054, 0.193),
    # The rod-pin hole: its offset along the strap on its own row between the
    # 1.000 offsets and the tip offsets; its height over the hub hole right of
    # the tip corner, clear of the land angle under it.
    "RodHoleX": (_HOLE[0] + 0.040, 0.2215),
    "RodHoleAboveHub": (_front(ROD_TIP_X, 0.0)[0] + 0.010, 0.188),
    # Radial land extension lines run ~5.6 mm apart rising ~10 deg right; place
    # text above both lines so neither strikes it.
    "RodTipLen": (_front(ROD_TIP_X, 0.0)[0] + 0.031, 0.226),
    # Land angle from vertical: placed 2 mm right of the land's extension line
    # at 25 mm radius (clear of the narrow 10.5 deg wedge), above the thickness
    # callout (y < 0.159) and left of the end view.
    "TipLandAngle": (
        _front(TOP_END_X, TOP_END_Y)[0] + 0.025 * math.sin(_ALPHA_TOP) + 0.002 + 0.009,
        _front(TOP_END_X, TOP_END_Y)[1] - 0.025 * math.cos(_ALPHA_TOP),
    ),
}

# The #47 holes' callout, up and right of the +X reference hole, clear of its
# 1.000 offset and under the rod-pin hole's row.
REF_CALLOUT_XY = (_HOLE[0] + 0.075, 0.207)
_REF_HOLE_DIA = blind_cut_dia_mm(REF_HOLE_SPEC)
_DRILL_P = 4

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# model frame (origin on mirror axis at book bottom edge, +X rod side, hub hole
# at PIVOT_MID_Y on that axis, mid-plane extrusion in Z). Bands use the native
# dimension band or title-block precision from DRAWING_PRECISION.
_P = DRAWING_PRECISION_BY_NAME
part_metadata(
    fields={
        "material.thickness": (
            ARM_THICKNESS,
            (("ch_rocker_arm_spec", "ARM_THICKNESS"),),
        ),
    },
    model_sources=(
        ("ch_rocker_arm_spec", "ARM_THICKNESS"),
        ("_rocker_interface", "PIVOT_MID_Y"),
    ),
    precision_sources=(
        ("ch_rocker_strap_notes", "DRAWING_PRECISION"),
        ("ch_rocker_strap_notes", "DRAWING_PRECISION_BY_NAME"),
        "DRAWING_REFERENCE_PRECISION",
    ),
)
# The hub hole's Ø, its callout (FRONT_KEEP "HoleDia", DIMENSION_CALLOUTS)
# and the reamer's modelled cut, STRAP_HOLE_BAND (an analysis band: the sheet
# prints REAM with no band): every printed location runs from its centre.
_HOLE_CALLOUT_SOURCES = (
    ("ch_rocker_strap_notes", "HOLE_CALLOUT"),
    ("ch_rocker_strap_notes", "DIMENSION_CALLOUTS"),
    ("draw_ch_rocker_strap", "build"),
)
requirement(
    "hub_hole",
    kind="hole",
    faces=(CylinderFace(HOLE_DIA),),
    requirements=("dia", "thru"),
    fields={
        "at": ([0.0, PIVOT_MID_Y, 0.0], (("_rocker_interface", "PIVOT_MID_Y"),)),
        "axis": ((0.0, 0.0, 1.0), ("__frame__",)),
        "dia": (
            limits(HOLE_DIA, _P["HoleDia"], STRAP_HOLE_BAND),
            (
                "HOLE_DIA",
                ("ch_rocker_hub_fit", "STRAP_HOLE_BAND"),
                ("draw_ch_rocker_strap", "FRONT_KEEP"),
            ),
        ),
        "nominal_dia": (HOLE_DIA, ("HOLE_DIA",)),
        "thru": (True, _HOLE_CALLOUT_SOURCES),
        "process": ("ream", _HOLE_CALLOUT_SOURCES),
        "mate": (HUB_NUMBER, ("HUB_NUMBER", *_HOLE_CALLOUT_SOURCES)),
        "edge_note": (
            HOLE_EDGE_CALLOUT,
            (("ch_rocker_strap_notes", "HOLE_EDGE_CALLOUT"), *_HOLE_CALLOUT_SOURCES),
        ),
        "callout": (HOLE_CALLOUT, _HOLE_CALLOUT_SOURCES),
    },
    precision={"dia": _P["HoleDia"]},
)

# The three #47 holes, drilled in the hub hole's clamping: each
# coordinate runs from the hub hole's centre (FRONT_KEEP), the drill's Ø under
# the title block's drilled-hole row.
_REF_CALLOUT = (
    ("ch_rocker_arm_spec", "REF_HOLE_SPEC"),
    ("_drawing_hole_callout", "add_native_hole_callout"),
)
for _name, _side, _x_dimension in (
    ("ref_hole_neg_x", -1, "RefHoleLeftX"),
    ("ref_hole_pos_x", 1, "RefHoleRightX"),
):
    requirement(
        _name,
        kind="hole",
        faces=(
            CylinderFace(
                _REF_HOLE_DIA,
                contains_x_mm=_side * REF_HOLE_X,
                contains_y_mm=REF_HOLE_Y,
            ),
        ),
        requirements=("at", "dia", "thru"),
        fields={
            "at": (
                [_side * REF_HOLE_X, REF_HOLE_Y, 0.0],
                (
                    ("ch_rocker_arm_spec", "REF_HOLE_X"),
                    ("ch_rocker_arm_spec", "REF_HOLE_Y"),
                ),
            ),
            "axis": ((0.0, 0.0, 1.0), ("__frame__",)),
            "drill": (REF_HOLE_SPEC.size, _REF_CALLOUT[:1]),
            "dia": (
                limits(
                    _REF_HOLE_DIA,
                    _DRILL_P,
                    (drilled_oversize_mm(unit=UNIT), -drilled_undersize_mm(unit=UNIT)),
                ),
                ("UNIT", ("_hole_spec", "NUMBER_DRILL_MM"), *_REF_CALLOUT),
            ),
            "nominal_dia": (_REF_HOLE_DIA, _REF_CALLOUT[:1]),
            "thru": (REF_HOLE_SPEC.end == "through_all", _REF_CALLOUT),
            "x_from_hub": (
                limits(REF_HOLE_X, _P[_x_dimension], unit=UNIT),
                (
                    ("ch_rocker_arm_spec", "REF_HOLE_X"),
                    "UNIT",
                    ("draw_ch_rocker_strap", "FRONT_KEEP"),
                ),
            ),
            "x_from_hub_nominal": (REF_HOLE_X, (("ch_rocker_arm_spec", "REF_HOLE_X"),)),
            "y_below_hub": (
                limits(REF_HOLE_BELOW_PIVOT, _P["RefHoleBelowHub"], unit=UNIT),
                (
                    ("ch_rocker_arm_spec", "REF_HOLE_BELOW_PIVOT"),
                    "UNIT",
                    ("draw_ch_rocker_strap", "FRONT_KEEP"),
                ),
            ),
            "y_below_hub_nominal": (
                REF_HOLE_BELOW_PIVOT,
                (("ch_rocker_arm_spec", "REF_HOLE_BELOW_PIVOT"),),
            ),
        },
        precision={
            "at": _P[_x_dimension],
            "dia": _DRILL_P,
            "x_from_hub": _P[_x_dimension],
            "y_below_hub": _P["RefHoleBelowHub"],
        },
    )

_ROD_BAND_SOURCES = (
    ("ch_rocker_strap_spec", "ROD_HOLE_LOCATION_BAND"),
    ("draw_ch_rocker_strap", "FRONT_KEEP"),
)
requirement(
    "rod_hole",
    kind="hole",
    faces=(
        CylinderFace(_REF_HOLE_DIA, contains_x_mm=ROD_HOLE_X, contains_y_mm=ROD_HOLE_Y),
    ),
    requirements=("at", "dia", "thru", "x_from_pivot", "y_above_pivot"),
    fields={
        "at": (
            [ROD_HOLE_X, ROD_HOLE_Y, 0.0],
            (("_rocker_interface", "ROD_HOLE_X"), ("_rocker_interface", "ROD_HOLE_Y")),
        ),
        "axis": ((0.0, 0.0, 1.0), ("__frame__",)),
        "drill": (REF_HOLE_SPEC.size, _REF_CALLOUT[:1]),
        "dia": (
            limits(
                _REF_HOLE_DIA,
                _DRILL_P,
                (drilled_oversize_mm(unit=UNIT), -drilled_undersize_mm(unit=UNIT)),
            ),
            ("UNIT", ("_hole_spec", "NUMBER_DRILL_MM"), *_REF_CALLOUT),
        ),
        "nominal_dia": (_REF_HOLE_DIA, _REF_CALLOUT[:1]),
        "thru": (REF_HOLE_SPEC.end == "through_all", _REF_CALLOUT),
        "x_from_pivot": (
            limits(ROD_HOLE_X, _P["RodHoleX"], ROD_HOLE_LOCATION_BAND),
            (("_rocker_interface", "ROD_HOLE_X"), *_ROD_BAND_SOURCES),
        ),
        "x_from_pivot_nominal": (ROD_HOLE_X, (("_rocker_interface", "ROD_HOLE_X"),)),
        "y_above_pivot": (
            limits(ROD_HOLE_ABOVE_PIVOT, _P["RodHoleAboveHub"], ROD_HOLE_LOCATION_BAND),
            (("ch_rocker_strap_spec", "ROD_HOLE_ABOVE_PIVOT"), *_ROD_BAND_SOURCES),
        ),
        "y_above_pivot_nominal": (
            ROD_HOLE_ABOVE_PIVOT,
            (("ch_rocker_strap_spec", "ROD_HOLE_ABOVE_PIVOT"),),
        ),
    },
    precision={
        "at": _P["RodHoleX"],
        "dia": _DRILL_P,
        "x_from_pivot": _P["RodHoleX"],
        "y_above_pivot": _P["RodHoleAboveHub"],
    },
)

# 2.5 mm end view is narrower than its four-row callout; place text below the
# view and left of its left extension line so the lines do not strike it.
RIGHT_KEEP = {"StrapThickness": (RIGHT_CENTER[0] - 0.027, 0.150)}

# Both broad faces, finished to the end view's thickness (RIGHT_KEEP) and
# never cut again (ch_rocker_strap_spec).
_THICKNESS = (ARM_THICKNESS, (("ch_rocker_arm_spec", "ARM_THICKNESS"),))
for _name, _sign in (("broad_face_pos_z", 1), ("broad_face_neg_z", -1)):
    requirement(
        _name,
        kind="face",
        faces=(PlanarFace((0, 0, _sign), ARM_THICKNESS / 2.0),),
        requirements=("thickness",),
        fields={
            "thickness": (
                limits(ARM_THICKNESS, _P["StrapThickness"], ARM_THICKNESS_BAND),
                (
                    ("ch_rocker_arm_spec", "ARM_THICKNESS"),
                    ("ch_rocker_arm_spec", "ARM_THICKNESS_BAND"),
                    ("draw_ch_rocker_strap", "RIGHT_KEEP"),
                ),
            ),
            "thickness_nominal": _THICKNESS,
            "plane": (
                {"frame": "model", "axis": "z", "value": _sign * ARM_THICKNESS / 2.0},
                _THICKNESS[1],
            ),
            "callout": (
                STRAP_FIT_CALLOUT,
                (
                    ("ch_rocker_arm_notes", "STRAP_FIT_CALLOUT"),
                    ("ch_rocker_strap_notes", "DIMENSION_CALLOUTS"),
                ),
            ),
        },
        precision={"thickness": _P["StrapThickness"]},
    )

ARC_RADIUS_NAMES = ("TopRadius", "BottomRadius")
# Extend the hub hole's vertical template centre-mark arms past both edges to
# form the symmetry axis and arc-centre datum line. Lengths run from the hole
# rim in sheet metres (1:1); swCenterMarkHandle_e Up=0, Left=1, Down=2, Right=3.
CENTRE_LINE_OVERRUN_MM = 3.0
CENTRE_MARK_ARMS_MM = {
    0: TOP_EDGE_ABOVE_PIVOT - HOLE_DIA / 2.0 + CENTRE_LINE_OVERRUN_MM,
    1: CENTRE_LINE_OVERRUN_MM,
    2: BOTTOM_EDGE_BELOW_PIVOT - HOLE_DIA / 2.0 + CENTRE_LINE_OVERRUN_MM,
    3: CENTRE_LINE_OVERRUN_MM,
}


_CENTER_MARK_ANNOTATION = 13  # swAnnotationType_e.swCenterMarkSym


def _mark_centre(annotation: Any) -> tuple[float, float]:
    """The sheet point a centre mark's drawn lines are centred on
    (draw_mg_magnifying_wheel._trim_centre_marks)."""
    data = _early_bound(annotation.GetDisplayData(), "IDisplayData")
    lines = [
        tuple(float(value) for value in data.GetLineAtIndex2(index))
        for index in range(int(data.GetLineCount()))
    ]
    if not lines:
        raise RuntimeError("a strap centre mark draws no line")
    xs = [value for line in lines for value in (line[4], line[7])]
    ys = [value for line in lines for value in (line[5], line[8])]
    return ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)


@_telemetry.traced("drawing.strap_hole_centreline")
def _extend_hole_centreline(front: Any) -> None:
    """Extend the template's centre mark on the hub hole per
    CENTRE_MARK_ARMS_MM (draw_dt_cone_gear_tl_index_plate._centre_mark_bore);
    the reference holes' marks stay as the template places them."""
    at_hub = []
    marks = _early_bound(front, "IView").GetAnnotationsByType(_CENTER_MARK_ANNOTATION)
    for raw in marks or ():
        annotation = _early_bound(raw, "IAnnotation")
        if math.dist(_mark_centre(annotation), _HOLE) < HOLE_DIA / 2000.0:
            at_hub.append(annotation)
    if len(at_hub) != 1:
        raise RuntimeError(
            f"the strap front view has {len(at_hub)} hub-hole centre marks, not one"
        )
    mark = _early_bound(at_hub[0].GetSpecificAnnotation(), "ICenterMark")
    mark.UseDocDisplaySettings = False
    mark.ShowLines = True
    for handle, arm_mm in CENTRE_MARK_ARMS_MM.items():
        if not mark.SetExtendedLength(0, handle, arm_mm / 1000.0):
            raise RuntimeError(f"hub-hole centre mark arm {handle} did not extend")
    if bool(mark.UseDocDisplaySettings) or not bool(mark.ShowLines):
        raise RuntimeError("hub-hole centre mark lost its extended lines")
    _telemetry.success(
        "hub-hole centre mark arms: "
        + ", ".join(
            f"{float(mark.GetExtendedLength(0, handle)):.4f}"
            for handle in CENTRE_MARK_ARMS_MM
        )
    )


def _exterior_radius_leaders(adapter: Any, annotations: list[Any]) -> None:
    """Exterior leader on each radius (draw_ch_rocker_arm._dress_arc_radii):
    the ~32 in centre is off the sheet, so no centre-directed leader."""
    remaining = set(ARC_RADIUS_NAMES)
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name not in remaining:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.ShortenedRadius = False
        display.ArcExtensionLineOrOppositeSide = False
        display.ArrowSide = 1  # swDimArrowsOutside
        display.SolidLeader = False
        if (
            bool(display.ShortenedRadius)
            or bool(display.ArcExtensionLineOrOppositeSide)
            or int(display.ArrowSide) != 1
            or bool(display.SolidLeader)
        ):
            raise RuntimeError(f"{name} retained its centre-directed radius leader")
        remaining.remove(name)
    if remaining:
        raise RuntimeError(f"strap radius dimensions missing: {sorted(remaining)}")


# Each edge's height from the hole on its extended vertical centreline
# (FRONT_KEEP, CENTRE_MARK_ARMS_MM), with the band the finished MHA-CH-06's
# arc-system zone gives it, and each arc's own radius
# (_exterior_radius_leaders) about the shared centre on that line.
_HEIGHT_SOURCES = (
    ("draw_ch_rocker_strap", "FRONT_KEEP"),
    ("draw_ch_rocker_strap", "CENTRE_MARK_ARMS_MM"),
)
_RADIUS_SOURCES = (
    "UNIT",
    ("draw_ch_rocker_strap", "ARC_RADIUS_NAMES"),
    ("draw_ch_rocker_strap", "_exterior_radius_leaders"),
)
_ARC_CENTRE = ([0.0, CENTER_Y, 0.0], (("_rocker_interface", "CENTER_Y"),))
_TOP_EDGE = (
    ("ch_rocker_arm_spec", "TOP_EDGE_ABOVE_PIVOT"),
    ("ch_rocker_arm_spec", "TOP_EDGE_BAND"),
)
_BOTTOM_EDGE = (
    ("ch_rocker_arm_spec", "BOTTOM_EDGE_BELOW_PIVOT"),
    ("ch_rocker_arm_spec", "BOTTOM_EDGE_BAND"),
)
# Both broad-face edges of the top arc carry the seat chamfer the amplitude
# bar's foot-notch roots clear (owner audit 2026-11-29, inside-corner seats).
_TOP_EDGE_CHAMFER_FIELDS = {
    "edge_chamfer_leg": (
        [TOP_EDGE_CHAMFER_MIN, TOP_EDGE_CHAMFER_MAX],
        (("ch_rocker_arm_notes", "TOP_EDGE_CHAMFER_MIN"), ("ch_rocker_arm_notes", "TOP_EDGE_CHAMFER_MAX")),
    ),
    "edge_chamfer_leg_nominal": (TOP_EDGE_CHAMFER, (("ch_rocker_arm_notes", "TOP_EDGE_CHAMFER"),)),
    "edge_chamfer_angle_deg": (45.0, (("ch_rocker_arm_notes", "TOP_EDGE_CHAMFER_CALLOUT"),)),
    "edge_chamfer_on": ("both broad-face edges", (("ch_rocker_arm_notes", "TOP_EDGE_CHAMFER_CALLOUT"),)),
    "edge_chamfer_callout": (TOP_EDGE_CHAMFER_CALLOUT, (("ch_rocker_arm_notes", "TOP_EDGE_CHAMFER_CALLOUT"),)),
}
requirement(
    "top_arc",
    kind="profile",
    faces=(CylinderFace(2.0 * R_TOP),),
    requirements=("height_above_pivot", "radius"),
    fields={
        "height_above_pivot": (
            limits(TOP_EDGE_ABOVE_PIVOT, _P["TopAbovePivot"], TOP_EDGE_BAND),
            (*_TOP_EDGE, *_HEIGHT_SOURCES),
        ),
        "height_above_pivot_nominal": (TOP_EDGE_ABOVE_PIVOT, _TOP_EDGE[:1]),
        "height_from": ("hub_hole", _HEIGHT_SOURCES),
        "edge_on_axis": (
            [0.0, PIVOT_MID_Y + TOP_EDGE_ABOVE_PIVOT, 0.0],
            (("_rocker_interface", "PIVOT_MID_Y"), *_TOP_EDGE[:1]),
        ),
        "radius": (
            limits(R_TOP, _P["TopRadius"], unit=UNIT),
            (("ch_rocker_arm_spec", "R_TOP"), *_RADIUS_SOURCES),
        ),
        "radius_nominal": (R_TOP, (("ch_rocker_arm_spec", "R_TOP"),)),
        "arc_centre": _ARC_CENTRE,
        "ends": (
            [[-TOP_END_X, TOP_END_Y, 0.0], [TOP_END_X, TOP_END_Y, 0.0]],
            (("ch_rocker_arm_spec", "TOP_END_X"), ("ch_rocker_arm_spec", "TOP_END_Y")),
        ),
        **_TOP_EDGE_CHAMFER_FIELDS,
    },
    precision={"height_above_pivot": _P["TopAbovePivot"], "radius": _P["TopRadius"]},
)
requirement(
    "bottom_arc",
    kind="profile",
    faces=(CylinderFace(2.0 * R_BOTTOM),),
    requirements=("height_below_pivot", "radius"),
    fields={
        "height_below_pivot": (
            limits(BOTTOM_EDGE_BELOW_PIVOT, _P["BottomBelowPivot"], BOTTOM_EDGE_BAND),
            (*_BOTTOM_EDGE, *_HEIGHT_SOURCES),
        ),
        "height_below_pivot_nominal": (BOTTOM_EDGE_BELOW_PIVOT, _BOTTOM_EDGE[:1]),
        "height_from": ("hub_hole", _HEIGHT_SOURCES),
        "edge_on_axis": (
            [0.0, PIVOT_MID_Y - BOTTOM_EDGE_BELOW_PIVOT, 0.0],
            (("_rocker_interface", "PIVOT_MID_Y"), *_BOTTOM_EDGE[:1]),
        ),
        "radius": (
            limits(R_BOTTOM, _P["BottomRadius"], unit=UNIT),
            (("_rocker_interface", "R_BOTTOM"), *_RADIUS_SOURCES),
        ),
        "radius_nominal": (R_BOTTOM, (("_rocker_interface", "R_BOTTOM"),)),
        "arc_centre": _ARC_CENTRE,
        "ends": (
            [[-BOT_END_X, BOT_END_Y, 0.0], [BOT_END_X, BOT_END_Y, 0.0]],
            (("ch_rocker_arm_spec", "BOT_END_X"), "BOT_END_Y"),
        ),
    },
    precision={
        "height_below_pivot": _P["BottomBelowPivot"],
        "radius": _P["BottomRadius"],
    },
)


def _dress_tip_land_angle(adapter: Any, annotations: list[Any]) -> None:
    """The imported land angle still measures the real radial land from
    vertical (draw_ch_rocker_arm._dress_detail_dimensions) and counts both
    ends."""
    for annotation in annotations:
        if dimension_name(adapter, annotation) != "TipLandAngle":
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        model_dimension = _early_bound(display.GetDimension2(0), "IDimension")
        actual = None if model_dimension is None else model_dimension.SystemValue
        if (
            int(display.Type2) != 3  # swAngularDimension
            or type(actual) not in (int, float)
            or not math.isfinite(actual)
            or not math.isclose(abs(actual), _ALPHA_TOP, abs_tol=1e-8)
        ):
            raise RuntimeError("tip-land angle lost its native radial-land measurement")
        display.SetText(1, TIP_LAND_ANGLE_PREFIX)
        if str(display.GetText(1) or "") != TIP_LAND_ANGLE_PREFIX:
            raise RuntimeError("tip land angle lost its 2X count")
        return
    raise RuntimeError("strap tip land angle dimension missing")


_TOP_END = (TOP_END_X, TOP_END_Y)
_TIP_CORNER = (ROD_TIP_X, ROD_TIP_Y)
_FOOT = (BOT_END_X, BOT_END_Y)
_CORNER_SOURCES = (("ch_rocker_arm_spec", "ROD_TIP_X"), "ROD_TIP_Y")


def _outline_face(
    start: tuple[float, float], end: tuple[float, float], side: int
) -> PlanarFace:
    """The +X outline face from vertex ``start`` to ``end``, its outward
    normal left of that direction (draw_ch_rocker_arm._plane_between), or for
    ``side`` -1 its mirror about the YZ plane."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    nx, ny = -dy / length, dx / length
    return PlanarFace((side * nx, ny, 0.0), nx * start[0] + ny * start[1])


# Both radial tip lands: the 2X land length and its 2X angle from the hole's
# vertical centreline (_dress_tip_land_angle, under the title block's angular
# row), each tip corner's offset from the hole (FRONT_KEEP "RodTipX" and
# "TailTipX").
_LAND_ANGLE_DEG = math.degrees(_ALPHA_TOP)
_LAND_ANGLE_PRINTED = round(_LAND_ANGLE_DEG, _P["TipLandAngle"])
_ANGULAR_BAND_DEG = angular_band_deg(unit=UNIT)
for _name, _side, _corner_dimension in (
    ("tip_land_pos_x", 1, "RodTipX"),
    ("tip_land_neg_x", -1, "TailTipX"),
):
    requirement(
        _name,
        kind="face",
        faces=(_outline_face(_TOP_END, _TIP_CORNER, _side),),
        requirements=("land_length", "land_angle_deg", "corner_station"),
        fields={
            "land_length": (
                limits(TIP_FACE, _P["RodTipLen"], unit=UNIT),
                (
                    ("ch_rocker_arm_spec", "TIP_FACE"),
                    "UNIT",
                    ("ch_rocker_strap_notes", "TIP_LAND_PREFIX"),
                    ("draw_ch_rocker_strap", "FRONT_KEEP"),
                ),
            ),
            "land_length_nominal": (TIP_FACE, (("ch_rocker_arm_spec", "TIP_FACE"),)),
            "land_angle_deg": (
                [
                    round(_LAND_ANGLE_PRINTED - _ANGULAR_BAND_DEG, 12),
                    round(_LAND_ANGLE_PRINTED + _ANGULAR_BAND_DEG, 12),
                ],
                (
                    ("ch_rocker_arm_spec", "_ALPHA_TOP"),
                    "UNIT",
                    ("ch_rocker_strap_notes", "TIP_LAND_ANGLE_PREFIX"),
                    ("draw_ch_rocker_strap", "_dress_tip_land_angle"),
                ),
            ),
            "land_angle_nominal_deg": (
                _LAND_ANGLE_DEG,
                (("ch_rocker_arm_spec", "_ALPHA_TOP"),),
            ),
            "land_angle_from": (
                "vertical",
                (("draw_ch_rocker_strap", "_dress_tip_land_angle"),),
            ),
            "corner_station": (
                limits(ROD_TIP_X, _P[_corner_dimension], unit=UNIT),
                (
                    ("ch_rocker_arm_spec", "ROD_TIP_X"),
                    "UNIT",
                    ("draw_ch_rocker_strap", "FRONT_KEEP"),
                ),
            ),
            "corner_station_nominal": (
                ROD_TIP_X,
                (("ch_rocker_arm_spec", "ROD_TIP_X"),),
            ),
            "station_from": ("hub_hole", (("draw_ch_rocker_strap", "FRONT_KEEP"),)),
            "inner_end": (
                [_side * TOP_END_X, TOP_END_Y, 0.0],
                (
                    ("ch_rocker_arm_spec", "TOP_END_X"),
                    ("ch_rocker_arm_spec", "TOP_END_Y"),
                ),
            ),
            "corner": ([_side * ROD_TIP_X, ROD_TIP_Y, 0.0], _CORNER_SOURCES),
        },
        precision={
            "land_length": _P["RodTipLen"],
            "land_angle_deg": _P["TipLandAngle"],
            "corner_station": _P[_corner_dimension],
        },
    )


def _add_hole_47_callout(adapter: Any, front: Any) -> None:
    """The three #47 holes' one native 3X callout, on the +X reference hole."""
    label = "#47 holes"
    edge = scan_view_edges(front, label="strap #47 holes").circle_at(
        (REF_HOLE_X, REF_HOLE_Y, ARM_THICKNESS / 2.0),
        _REF_HOLE_DIA / 2.0,
        axis=(0.0, 0.0, 1.0),
        label="+X reference hole",
    ).edge
    callout = add_native_hole_callout(
        adapter,
        front,
        edge=edge,
        callout_xy=REF_CALLOUT_XY,
        label=label,
        process=f"{drill_process(REF_HOLE_SPEC)}\n",
    )
    set_hole_callout_precision(callout, {"hw-diam": _DRILL_P}, label=label)
    if str(callout.GetText(4) or ""):  # swDimensionTextCalloutBelow
        raise RuntimeError(f"{label}: the native callout already has a row below")
    callout.SetText(4, REF_HOLE_MATE_CALLOUT)
    if str(callout.GetText(4) or "") != REF_HOLE_MATE_CALLOUT:
        raise RuntimeError(f"{label}: the callout did not take its mate's row")


@_telemetry.traced("drawing.strap_overall_length")
def _add_overall_length(adapter: Any, front: Any) -> None:
    """Parenthesised overall length across both tip corners (rule 10), a
    native vertex-to-vertex sheet dimension (draw_ch_rocker_arm's overall
    width): a band-free restatement of the two offsets, so no band and no
    second model size."""
    label = "OverallLength"
    # The +Z face's tip corners: the strap is extruded mid-plane in Z.
    tips = (
        (-ROD_TIP_X, ROD_TIP_Y, ARM_THICKNESS / 2.0),
        (ROD_TIP_X, ROD_TIP_Y, ARM_THICKNESS / 2.0),
    )
    edges = scan_view_edges(front, label="strap front outline")
    vertices = tuple(
        edges.exact_vertex_at(point, label=f"strap tip corner {index}")
        for index, point in enumerate(tips)
    )
    # Vertices are selected as entities and forced horizontal, so
    # add_edge_dimension ignores p0/p1; nominal 1:1 sheet points suffice.
    dimension = add_edge_dimension(
        adapter,
        front,
        p0=_front(-ROD_TIP_X, ROD_TIP_Y),
        p1=_front(ROD_TIP_X, ROD_TIP_Y),
        text_xy=(FRONT_CENTER[0], OVERALL_LINE_Y),
        label="strap overall length",
        orientation="horizontal",
        entities=vertices,
        entity_types=("VERTEX", "VERTEX"),
    )
    dimension = _early_bound(dimension, "IDisplayDimension")
    assert_dimension_measures(
        adapter,
        dimension,
        expected_mm=2.0 * ROD_TIP_X,
        label="strap overall length",
        entities=vertices,
        entity_types=("VERTEX", "VERTEX"),
    )
    annotation = _early_bound(dimension.GetAnnotation(), "IAnnotation")
    if annotation is None:
        raise RuntimeError("strap overall length has no native annotation")
    display = set_reference_dimension(adapter, annotation, label="strap overall length")
    # Its places are the spec's (drawing-simplicity-policy.md: a pure
    # reference dimension); -1 leaves the dual and tolerance places alone.
    display = _early_bound(display, "IDisplayDimension")
    display.SetPrecision3(DRAWING_REFERENCE_PRECISION[label], -1, -1, -1)
    applied = int(display.GetPrimaryPrecision2())
    if applied != DRAWING_REFERENCE_PRECISION[label]:
        raise RuntimeError(
            f"strap overall length prints {applied} decimal places, "
            f"not {DRAWING_REFERENCE_PRECISION[label]}"
        )


# Both tapered end faces, from the tip corner down to the foot on the bottom
# arc: each foot's offset from the hole (FRONT_KEEP "BottomRodX" and
# "BottomTailX"), and the parenthesised overall length across both tip
# corners (_add_overall_length), a band-free reference.
for _name, _side, _foot_dimension, _land in (
    ("end_face_pos_x", 1, "BottomRodX", "tip_land_pos_x"),
    ("end_face_neg_x", -1, "BottomTailX", "tip_land_neg_x"),
):
    requirement(
        _name,
        kind="face",
        faces=(_outline_face(_TIP_CORNER, _FOOT, _side),),
        requirements=("foot_station",),
        fields={
            "foot_station": (
                limits(BOT_END_X, _P[_foot_dimension], unit=UNIT),
                (
                    ("ch_rocker_arm_spec", "BOT_END_X"),
                    "UNIT",
                    ("draw_ch_rocker_strap", "FRONT_KEEP"),
                ),
            ),
            "foot_station_nominal": (
                BOT_END_X,
                (("ch_rocker_arm_spec", "BOT_END_X"),),
            ),
            "station_from": ("hub_hole", (("draw_ch_rocker_strap", "FRONT_KEEP"),)),
            "foot": (
                [_side * BOT_END_X, BOT_END_Y, 0.0],
                (("ch_rocker_arm_spec", "BOT_END_X"), "BOT_END_Y"),
            ),
            "corner": ([_side * ROD_TIP_X, ROD_TIP_Y, 0.0], _CORNER_SOURCES),
            "corner_feature": (_land, (("draw_ch_rocker_strap", "FRONT_KEEP"),)),
            "overall_length_ref": (
                2.0 * ROD_TIP_X,
                (
                    ("ch_rocker_arm_spec", "ROD_TIP_X"),
                    "DRAWING_REFERENCE_PRECISION",
                    ("draw_ch_rocker_strap", "_add_overall_length"),
                ),
            ),
        },
        precision={
            "foot_station": _P[_foot_dimension],
            "overall_length_ref": DRAWING_REFERENCE_PRECISION["OverallLength"],
        },
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open rocker-strap source", adapter.open_model(str(SOURCE)))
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
        unit=part_drawing_unit("ch-rocker-strap"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Rocker Strap Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "rocker strap; 1018 flat; hub hole reamed, hub bonded",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    right = place_view(adapter, str(SOURCE), "*Right", *RIGHT_CENTER, scale=VIEW_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    # Flat plate: all edges show on the face view; hidden lines off everywhere.
    for view in (front, right, iso):
        set_hidden_lines_removed(adapter, view)

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    right_annotations = curate_view_dimensions(
        adapter,
        right,
        keep=RIGHT_KEEP,
        view_label="right",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*front_annotations, *right_annotations]
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    _exterior_radius_leaders(adapter, front_annotations)
    _dress_tip_land_angle(adapter, front_annotations)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    _add_overall_length(adapter, front)
    _add_hole_47_callout(adapter, front)
    # Template auto-places each hole's centre mark (AutoInsertCenterMarks2
    # would duplicate it); extend the hub hole's vertical arms into the
    # symmetry line.
    _extend_hole_centreline(front)
    add_property_linked_note(adapter, "Isometric View Note", *ISO_CAPTION_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Rocker Strap Manufacturing Drawing",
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

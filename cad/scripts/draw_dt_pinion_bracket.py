r"""Create the curated machinist drawing for the pinion swing bracket.

The SLDPRT remains authoritative.  This recipe supplies only the strap's
views and its dimension/callout placement;
sheet/template and export behavior lives in ``_drawing_common``.
Dimension import and curation live in ``_drawing_dimension_import``.
Every nominal, decimal place and tolerance band is imported from the model.

The print is deliberately plain (cad/docs/drawing-guidelines.md): a
bracket carries no datums and no feature-control frames, and one flagged note,
the follower seat's bonded fit (#3693); the outline, the hole callouts (each
fitted bore naming its mate and fit), one roughness symbol and the title block
say the rest.  Three bands survive, one per fitted bore, each from a named fit
class, plus the cross hole's pin band.  Decimal-inch sheet (#290).

Two orthographic views at the 2:1 sheet scale, a follower-seat section, plus
the isometric:

* FRONT -- the strap face: both bores, both end radii and follower-seat height.
* LEFT -- the seat flank, where the blind follower seat mouth is a SOLID circle:
  its size, its station through the bar and the bar thickness; plus the
  overall as a reference, so nobody saws the bar short of the two end radii
  the bore centre distance does not include.  The option E-a
  set-pin cross hole's mouth is a solid circle here too, located by its
  station from broad face A, its centre on the pivot-axis line the view draws.
* SECTION B-B -- a cut through the follower-seat axis showing its legitimate
  blind depth and solid flat bottom.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_pinion_bracket.py dt-pinion-bracket
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    auto_center_marks,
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
    stamp_drawing_summary,
)
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_edge_dimensions import add_edge_dimension
from _feature_requirements import part_metadata, requirement
from _drawing_finish import add_surface_finish
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _drawing_sections import create_section_view
from _drawing_sheets import create_blank_drawing_sheets
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from dt_pinion_bracket_geometry import CROSS_HOLE_CZ
from dt_pinion_bracket_spec import (
    ARBOR_BORE,
    ARBOR_BORE_BAND as ARBOR_BORE_BAND,
    C2C,
    CROSS_HOLE_BAND,
    CROSS_HOLE_DIA,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    DRAWING_REFERENCE_PRECISION,
    OVERALL_LENGTH,
    PAIR_NOTE,
    PIN_BORE,
    PIN_DROP,
    PIN_SEAT,
    PIN_SEAT_CALLOUT,
    PIN_SEAT_DIA_BAND,
    PIN_SEAT_FLOOR_CORNER_R_MAX,
    PIVOT_BORE,
    PIVOT_BORE_BAND,
    R_END,
    SURFACE_FINISHES,
    THICKNESS,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_pinion_bracket"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
SHEET_NAMES = ("MAIN",)
SLDDRW = OUTPUTS.slddrw
PDF = OUTPUTS.pdf
PNG = OUTPUTS.png

SHEET_SCALE = (2.0, 1.0)

# Sheet layout (meters). Third-angle left view sits left of the front view,
# leaving the lane between them for the follower-seat location while bore sizes
# and end radii stay outside the front silhouette.
FRONT_BBOX_CY = (C2C + 2.0 * R_END) / 2.0 - R_END
FRONT_CENTER = (0.210, 0.150)
LEFT_CENTER = (0.080, 0.150)
ISO_CENTER = (0.350, 0.215)


def _front_x(model_x_mm: float) -> float:
    """Sheet X of a model-X point in the front view (2:1, bbox-centred)."""
    return FRONT_CENTER[0] + model_x_mm * SHEET_SCALE[0] / 1000.0


def _front_y(model_y_mm: float) -> float:
    """Sheet Y of a model-Y point in the front view (2:1, bbox-centred)."""
    return FRONT_CENTER[1] + (model_y_mm - FRONT_BBOX_CY) * SHEET_SCALE[0] / 1000.0


def _flank_y(model_y_mm: float) -> float:
    """Sheet Y of a model-Y point in the left view (same bbox as the front)."""
    return LEFT_CENTER[1] + (model_y_mm - FRONT_BBOX_CY) * SHEET_SCALE[0] / 1000.0


_CENTER_MARK_ANNOTATION = 13  # swAnnotationType_e.swCenterMarkSym
FRONT_CENTER_MARKS = 2  # the pivot and arbor bores
LEFT_CENTER_MARKS = 1  # the follower-seat mouth (the cross hole's comes after)
# swCenterMarkStyle_e.swCenterMark_Single; swCenterMarkHandle_e Up/Left/Down/Right.
_CENTER_MARK_SINGLE = 2
_HANDLE_UP, _HANDLE_LEFT, _HANDLE_DOWN, _HANDLE_RIGHT = range(4)
# The flank arms run this far past the bar's broad faces (model mm).
_CROSS_ARM_OVERRUN_MM = 1.5


def _centre_mark_cross_hole(adapter: Any, view: Any) -> None:
    """Give the set-pin cross hole its own centre mark, its arms run out.

    Fan-out round 2 (blocker, rule 10): no printed line tied the hole to
    anything.  Its vertical arm runs up into the follower seat's centreline,
    which the .180 from broad face A locates for both holes; its horizontal
    arm draws the pivot-bore axis across the flank, the line the seat's .276
    runs to.
    """
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    name = view_name(adapter, view)
    if not ddoc.ActivateView(name):
        raise RuntimeError(f"failed to activate the seat flank view {name!r}")
    draw.ClearSelection2(True)
    # A rim point 60 degrees up from the hole's centre, clear of the bar's
    # tangent edge through its centre and of the seat's centreline above.
    rim = CROSS_HOLE_DIA * SHEET_SCALE[0] / 2000.0
    pick = (
        LEFT_CENTER[0] + rim * math.cos(math.radians(60.0)),
        _flank_y(0.0) + rim * math.sin(math.radians(60.0)),
    )
    extension = _early_bound(draw.Extension, "IModelDocExtension")
    if not extension.SelectByID2(
        "", "EDGE", pick[0], pick[1], 0.0, False, 0, null_callout(), 0
    ):
        raise RuntimeError("failed to select the cross hole's rim")
    mark = ddoc.InsertCenterMark3(_CENTER_MARK_SINGLE, False, False)
    draw.ClearSelection2(True)
    if mark is None:
        raise RuntimeError("failed to centre-mark the cross hole")
    mark = _early_bound(mark, "ICenterMark")
    mark.UseDocDisplaySettings = False
    mark.ShowLines = True
    hole_r = CROSS_HOLE_DIA / 2.0
    flank = THICKNESS / 2.0 - hole_r + _CROSS_ARM_OVERRUN_MM
    arms = {
        _HANDLE_UP: abs(PIN_DROP) - hole_r,
        _HANDLE_LEFT: flank,
        _HANDLE_DOWN: _CROSS_ARM_OVERRUN_MM,
        _HANDLE_RIGHT: flank,
    }
    for handle, arm_mm in arms.items():
        if not mark.SetExtendedLength(0, handle, arm_mm / 1000.0):
            raise RuntimeError(f"cross hole centre mark arm {handle} did not extend")
    if bool(mark.UseDocDisplaySettings) or not bool(mark.ShowLines):
        raise RuntimeError("cross hole centre mark lost its extended lines")
    if _center_mark_count(view) != LEFT_CENTER_MARKS + 1:
        raise RuntimeError("the seat flank view does not carry the cross hole's mark")


def _center_mark_count(view: Any) -> int:
    """The view's centre-mark annotations (a bare view answers None)."""
    return len(
        _early_bound(view, "IView").GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ()
    )


# Each R.30 end radius is concentric with a bore and always draws its line to
# the bore centre. To avoid two leaders colliding at each centre (#2106), dress
# the bore Ø callouts with a broken horizontal leader, outside arrow, and
# LeaderVisibility = swLeaderLineNone so only the rim arrow and shoulder print.
RIM_ONLY_DIAMETERS = ("ArborBoreDia", "PivotBoreDia")
_ARROWS_OUTSIDE = 1  # swDimensionArrowsSide_e.swDimArrowsOutside
_BROKEN_LEADER_HORIZONTAL = 2  # swDimensionBrokenLeader: horizontal shoulder
_LEADER_LINE_NONE = 3  # swLeaderLineVisibility_e.swLeaderLineNone


@_telemetry.traced("drawing.pinion_bracket.rim_only_bore_callouts")
def _rim_only_bore_callouts(adapter: Any, annotations: list[Any]) -> None:
    """Leave each RIM_ONLY_DIAMETERS callout its shoulder and rim arrow only."""
    found = set()
    for raw_annotation in annotations:
        annotation = _early_bound(raw_annotation, "IAnnotation")
        name = dimension_name(adapter, annotation)
        if name not in RIM_ONLY_DIAMETERS:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        # The bores import as diameters; a sheet never re-solves one through
        # Diametric (test_no_sheet_re_solves_a_model_dimension_through_diametric).
        if bool(display.DisplayAsLinear) or not bool(display.Diametric):
            raise RuntimeError(f"{name}: the imported bore dimension is not diametric")
        display.ArrowSide = _ARROWS_OUTSIDE
        display.SetSecondArrow(False, False)
        display.SolidLeader = False
        if display.SetBrokenLeader2(False, _BROKEN_LEADER_HORIZONTAL) != 0:
            raise RuntimeError(f"{name}: failed to apply a broken horizontal leader")
        display.LeaderVisibility = _LEADER_LINE_NONE
        if (
            int(display.ArrowSide) != _ARROWS_OUTSIDE
            or bool(display.GetUseDocSecondArrow())
            or bool(display.GetSecondArrow())
            or bool(display.SolidLeader)
            or bool(display.GetUseDocBrokenLeader())
            or int(display.GetBrokenLeader2()) != _BROKEN_LEADER_HORIZONTAL
            or int(display.LeaderVisibility) != _LEADER_LINE_NONE
        ):
            raise RuntimeError(f"{name}: the rim-only Ø callout did not persist")
        found.add(name)
    if found != set(RIM_ONLY_DIAMETERS):
        raise RuntimeError(
            f"strap face is missing Ø callouts {sorted(set(RIM_ONLY_DIAMETERS) - found)}"
        )


# Per-view survivors of the marked-dimension import: parametric name -> sheet
# position. The front view carries the upper bore and end radii. The side view
# owns every follower-seat dimension so that its axis is located from visible
# geometry; the relief detail owns the lower pivot bore, and the seat section
# owns depth.
FRONT_KEEP = {
    "ArborBoreDia": (0.260, 0.214),
    "ArborBoreCz": (0.240, 0.157),
    # Lower-left field clears PivotBoreDia and the title block.
    "BottomCapRadius": (0.170, 0.072),
    "TopCapRadius": (0.188, 0.245),
    # Four rows with its mate, fit and matched-pair flag: right of the face
    # view's outline, clear of the title block below and Section B-B right.
    "PivotBoreDia": (0.272, 0.096),
}
# The seat's own plane: its mouth circle is solid here, so its size and its
# station through the bar are dimensioned on real geometry.
LEFT_KEEP = {
    # Above the 4.50 station with room for its callout rows beneath.
    "Depth": (0.080, 0.222),
    # Function rows hang below the lower witness line to stay clear of it.
    "PinSeatCy": (0.130, 0.108),
    # Upper-right of the lane between views, above PinSeatCy and below the
    # arbor finish leader, clear of the flank and face view.
    "PinSeatDia": (0.145, 0.170),
    # Option E-a cross-hole mouth at pivot-axis height. Placed below-right of
    # the view so the 32-char line clears the left border and the slanted
    # leader clears the PinSeatCz witness and dimension line.
    "CrossHoleDia": (0.125, 0.078),
    # User ruling (a) (#858): through-thickness station from face A (left edge)
    # above the view; cross hole shares its centreline. Text sits left of face
    # A outside the witnesses so the seat-axis witness does not cut it.
    "PinSeatCz": (0.043, 0.2055),
}
SECTION_CENTER = (0.350, 0.115)
# Cut B labels hang below the ends; x = 0.250 clears the 28.00 lower arrow.
SECTION_LINE_X = (0.180, 0.250)
# Bare seat-depth value between witnesses above the section.
SECTION_KEEP = {"PinSeatDepth": (0.333, 0.158)}
# Overall reference on the clear left of the flank view, away from the
# follower-seat leader.
OVERALL_XY = (0.040, 0.150)
# The arbor symbol has a short leader to the bore's unobstructed left edge.
ARBOR_FINISH_EDGE = (_front_x(-ARBOR_BORE / 2.0), _front_y(C2C))
ARBOR_FINISH_XY = (0.155, 0.205)
# Note 1 (the follower seat's bond, #3693): the clear field below the views
# and the cross-hole and cap callouts, left of the title block.
NOTES_XY = (0.020, 0.050)
# Callouts state process, stop/depth, mate, and fit acceptance:
# - Pivot bore: reamed .2510, MHA-DT-19 shaft is gauge (fit audit F16), pinned
#   at fit-up (option E-a).
# - Arbor bore: drilled 5/16; MHA-DT-22 journals turn to fit (owner ruling
#   2026-11-24, fit audit Q12; MHA-DT-22 note 1 gives acceptance).
# - Follower seat: bonded slip fit on MHA-DT-25 (LOCTITE 638, note 1, #3693),
#   floor-corner allowance from 1/8 end mill (tool audit Q8); depth is REF here
#   and controlled by Section B-B. Seat stations print bare at .XXX (RV-01,
#   RV-02, user ruling (a)) to protect the web under the seat floor.
# - Set-pin cross hole: match-drilled at assembly with MHA-DT-19 (owner ruling
#   2026-11-21, Pedro; drill named by MHA-DT-00) for BOM pin MHA-DT-VN-63
#   (ASME B18.8.2 press fit, fit audit F15).
CROSS_HOLE_CALLOUT = "MATCH-DRILL THRU\nWITH MHA-DT-19 AT ASSEMBLY\nMHA-DT-VN-63 MUST DRIVE"
DIMENSION_CALLOUTS = {
    "PivotBoreDia": f"REAM THRU\nMHA-DT-19 ENTERS, TURNS BY HAND\nSEE NOTE {PAIR_NOTE}",
    "ArborBoreDia": f"5/16 DRILL THRU\nMHA-DT-22 TURNED TO FIT\nSEE NOTE {PAIR_NOTE}",
    "ArborBoreCz": f"SEE NOTE {PAIR_NOTE}",
    "PinSeatDia": PIN_SEAT_CALLOUT,
    "CrossHoleDia": CROSS_HOLE_CALLOUT,
}

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame: pivot bore on Z at origin, arbor bore at (0, C2C), strap along +Y
# between R.30 ends, flanks at X = +/-R_END, broad face A at Z = 0, far face at
# Z = THICKNESS; blind follower seat and cross hole enter the -X flank along X.
# Bands come from title-block precision or part-authored fit bands.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_pinion_bracket"
_GEOM = "dt_pinion_bracket_geometry"
_FRAME = ("build_dt_pinion_bracket", "__frame__")
_UNIT = (_GEOM, "UNIT")
# The seat's centre through the thickness: build_dt_pinion_bracket drives
# PinSeatCz as "StrapThickness" / 2.
_SEAT_Z = THICKNESS / 2.0
_SEAT_Z_SOURCES = ((_GEOM, "THICKNESS"), ("build_dt_pinion_bracket", "build"))
_ARBOR_FINISH = surface_finish_by_key(SURFACE_FINISHES, "arbor_bore")


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    model_sources=(
        _FRAME,
        (_GEOM, "WIDTH"),
        (_GEOM, "C2C"),
        (_GEOM, "THICKNESS"),
        (_GEOM, "CROSS_HOLE_CZ"),
    ),
    precision_sources=(
        "DRAWING_PRECISION",
        "DRAWING_PRECISION_BY_NAME",
        "DRAWING_REFERENCE_PRECISION",
        (_GEOM, "END_RADIUS_PLACES"),
        (_GEOM, "THICKNESS_PLACES"),
    ),
)
# Broad face A, the extrusion's sketch face: the face the thickness, the
# seat's .180 station and the bores' entry run from.
requirement(
    "broad_face_a",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={"plane": (_plane("z", 0.0), (_FRAME,))},
)
# The far broad face: the thickness .36 from face A (LEFT_KEEP "Depth").
requirement(
    "broad_face_b",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), THICKNESS),),
    requirements=("thickness",),
    fields={
        "plane": (_plane("z", THICKNESS), ((_GEOM, "THICKNESS"),)),
        "thickness": (
            limits(THICKNESS, _P["Depth"], unit=UNIT),
            ((_GEOM, "THICKNESS"), _UNIT, (_SELF, "LEFT_KEEP")),
        ),
        "thickness_nominal": (THICKNESS, ((_GEOM, "THICKNESS"),)),
        "thickness_from": ("broad_face_a", ((_SELF, "LEFT_KEEP"),)),
    },
    precision={"thickness": _P["Depth"]},
)
# The straight flanks, tangent to both R.30 ends (the width prints only as
# the two radii): the -X one carries the follower-seat and cross-hole mouths.
for _name, _sign in (("seat_flank", -1.0), ("far_flank", 1.0)):
    requirement(
        _name,
        kind="face",
        faces=(PlanarFace((_sign, 0.0, 0.0), R_END),),
        requirements=("plane",),
        fields={"plane": (_plane("x", _sign * R_END), (_FRAME, (_GEOM, "R_END")))},
    )
# The two R.30 round ends (FRONT_KEEP "BottomCapRadius", "TopCapRadius"),
# each concentric with its bore; each cylinder is named by its far extreme.
# The (1.7) overall the flank view prints as a reference (_overall_reference)
# runs over both ends, C2C plus the two radii; it rides the arbor end.
_OVERALL_REF = {
    "overall_length_ref": (
        OVERALL_LENGTH,
        (
            (_GEOM, "OVERALL_LENGTH"),
            "DRAWING_REFERENCE_PRECISION",
            (_SELF, "_overall_reference"),
        ),
    )
}
for _name, _y, _extreme_y, _radius, _extra, _extra_precision in (
    ("pivot_end", 0.0, -R_END, "BottomCapRadius", {}, {}),
    (
        "arbor_end",
        C2C,
        C2C + R_END,
        "TopCapRadius",
        _OVERALL_REF,
        {"overall_length_ref": DRAWING_REFERENCE_PRECISION},
    ),
):
    requirement(
        _name,
        kind="arc",
        faces=(CylinderFace(2.0 * R_END, contains_y_mm=_extreme_y),),
        requirements=("radius",),
        fields={
            "center": ([0.0, _y, 0.0], (_FRAME, (_GEOM, "C2C"))),
            "axis": ((0.0, 0.0, 1.0), (_FRAME,)),
            # The end it rounds: away from the other bore.
            "apex": ((0.0, 1.0 if _extreme_y > _y else -1.0, 0.0), (_FRAME,)),
            "radius": (
                limits(R_END, _P[_radius], unit=UNIT),
                ((_GEOM, "R_END"), _UNIT, (_SELF, "FRONT_KEEP")),
            ),
            "radius_nominal": (R_END, ((_GEOM, "R_END"),)),
            **_extra,
        },
        precision={"radius": _P[_radius], **_extra_precision},
    )
# Reamed pivot bore (.2510 reamer, MHA-DT-19 shaft gauge, fit audit F16) and
# drilled 5/16 arbor bore (MHA-DT-22 journals turned to fit, owner ruling
# 2026-11-24, fit audit Q12; Ra on arbor_bore; 1.10 C2C from pivot bore).
# Pivot bore ``dia`` carries the spec analysis band.
_BORE_CALLOUTS = ((_SELF, "DIMENSION_CALLOUTS"),)
requirement(
    "pivot_bore",
    kind="hole",
    faces=(CylinderFace(PIVOT_BORE),),
    # ``dia`` (reamer analysis band) stays in requirements as in #3492:
    # prechips' drilled_block adapter requires a bore ``dia`` field even when
    # the sheet prints the reamer size without a band.
    requirements=("dia", "thru", "process", "mate"),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ((0.0, 0.0, 1.0), (_FRAME,)),
        "dia": (
            limits(PIVOT_BORE, _P["PivotBoreDia"], PIVOT_BORE_BAND, unit=UNIT),
            ((_GEOM, "PIVOT_BORE"), (_GEOM, "PIVOT_BORE_BAND"), (_SELF, "FRONT_KEEP")),
        ),
        "nominal_dia": (PIVOT_BORE, ((_GEOM, "PIVOT_BORE"),)),
        "thru": (True, _BORE_CALLOUTS),
        "process": ("ream", _BORE_CALLOUTS),
        "mate": ("MHA-DT-19", _BORE_CALLOUTS),
        "callout": (DIMENSION_CALLOUTS["PivotBoreDia"], _BORE_CALLOUTS),
    },
    precision={"dia": _P["PivotBoreDia"]},
)
requirement(
    "arbor_bore",
    kind="hole",
    faces=(CylinderFace(ARBOR_BORE),),
    requirements=("dia", "thru", "process", "mate", "center_distance", "finish_ra"),
    fields={
        "at": ([0.0, C2C, 0.0], (_FRAME, (_GEOM, "C2C"))),
        "axis": ((0.0, 0.0, 1.0), (_FRAME,)),
        "dia": (
            drilled_limits(ARBOR_BORE, _P["ArborBoreDia"], unit=UNIT),
            ((_GEOM, "ARBOR_BORE"), "ARBOR_BORE_BAND", (_SELF, "FRONT_KEEP")),
        ),
        "nominal_dia": (ARBOR_BORE, ((_GEOM, "ARBOR_BORE"),)),
        "thru": (True, _BORE_CALLOUTS),
        "process": ("drill", _BORE_CALLOUTS),
        "drill": ("5/16", _BORE_CALLOUTS),
        "mate": ("MHA-DT-22", _BORE_CALLOUTS),
        "callout": (DIMENSION_CALLOUTS["ArborBoreDia"], _BORE_CALLOUTS),
        "center_distance": (
            limits(C2C, _P["ArborBoreCz"], unit=UNIT),
            ((_GEOM, "C2C"), _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "center_distance_nominal": (C2C, ((_GEOM, "C2C"),)),
        "center_distance_from": ("pivot_bore", ((_SELF, "FRONT_KEEP"),)),
        "center_distance_axis": ("y", (_FRAME,)),
        "finish_ra": (
            _ARBOR_FINISH.roughness_um,
            ("SURFACE_FINISHES", (_SELF, "build")),
        ),
        "finish_ra_printed": (
            _ARBOR_FINISH.roughness_ra,
            ("SURFACE_FINISHES", ("_surface_finish", "ra")),
        ),
    },
    precision={
        "dia": _P["ArborBoreDia"],
        "center_distance": _P["ArborBoreCz"],
        "finish_ra": 1,
    },
)
# The blind follower seat, drilled and end-milled flat-bottom into the -X flank
# (DIMENSION_CALLOUTS "PinSeatDia": PIN_SEAT_CALLOUT, its bonded fit on the
# MHA-DT-25 stud and the floor-corner allowance), its .16 depth controlled by
# Section B-B (SECTION_KEEP "PinSeatDepth"), located .276 above the pivot
# axis (LEFT_KEEP "PinSeatCy") and .180 from face A (LEFT_KEEP "PinSeatCz").
# The flat floor faces the mouth.
_SEAT_CALLOUT = ("PIN_SEAT_CALLOUT", (_SELF, "DIMENSION_CALLOUTS"))
requirement(
    "follower_seat",
    kind="hole",
    faces=(
        CylinderFace(PIN_BORE),
        PlanarFace((-1.0, 0.0, 0.0), R_END - PIN_SEAT),
    ),
    requirements=("dia", "depth", "height", "station", "floor_corner_r_max"),
    fields={
        "at": (
            [-R_END, -PIN_DROP, _SEAT_Z],
            (_FRAME, (_GEOM, "R_END"), (_GEOM, "PIN_DROP"), *_SEAT_Z_SOURCES),
        ),
        "axis": ((1.0, 0.0, 0.0), (_FRAME,)),
        "dia": (
            limits(PIN_BORE, _P["PinSeatDia"], PIN_SEAT_DIA_BAND, unit=UNIT),
            (
                (_GEOM, "PIN_BORE"),
                "PIN_SEAT_DIA_BAND",
                (_SELF, "LEFT_KEEP"),
            ),
        ),
        "nominal_dia": (PIN_BORE, ((_GEOM, "PIN_BORE"),)),
        # Drilled #26, then opened and flattened by the 1/8 end mill (owner
        # ruling 2026-11-23, tool audit Q8): the traveler's hole vocabulary is
        # drill or ream, and this hole is not reamed.
        "process": ("drill", _SEAT_CALLOUT),
        "flat_bottom": (True, _SEAT_CALLOUT),
        "depth": (
            limits(PIN_SEAT, _P["PinSeatDepth"], unit=UNIT),
            ((_GEOM, "PIN_SEAT"), _UNIT, (_SELF, "SECTION_KEEP"), "PIN_SEAT_CALLOUT"),
        ),
        "depth_nominal": (PIN_SEAT, ((_GEOM, "PIN_SEAT"),)),
        "floor_corner_r_max": (
            PIN_SEAT_FLOOR_CORNER_R_MAX,
            ("PIN_SEAT_FLOOR_CORNER_R_MAX", "PIN_SEAT_CALLOUT"),
        ),
        "height": (
            limits(-PIN_DROP, _P["PinSeatCy"], unit=UNIT),
            ((_GEOM, "PIN_DROP"), _UNIT, (_SELF, "LEFT_KEEP")),
        ),
        "height_nominal": (-PIN_DROP, ((_GEOM, "PIN_DROP"),)),
        "height_from": ("pivot_bore", ((_SELF, "LEFT_KEEP"),)),
        "height_axis": ("y", (_FRAME,)),
        "station": (
            limits(_SEAT_Z, _P["PinSeatCz"], unit=UNIT),
            (*_SEAT_Z_SOURCES, _UNIT, (_SELF, "LEFT_KEEP")),
        ),
        "station_nominal": (_SEAT_Z, _SEAT_Z_SOURCES),
        "station_from": ("broad_face_a", ((_SELF, "LEFT_KEEP"),)),
        "callout": (PIN_SEAT_CALLOUT, _SEAT_CALLOUT),
    },
    precision={
        "dia": _P["PinSeatDia"],
        "depth": _P["PinSeatDepth"],
        "height": _P["PinSeatCy"],
        "station": _P["PinSeatCz"],
    },
)
# The option E-a set-pin cross hole (LEFT_KEEP "CrossHoleDia" with
# CROSS_HOLE_CALLOUT: match-drilled through strap and MHA-DT-19 at assembly
# for the MHA-DT-VN-63 spring pin, its own press-fit band), through both
# walls and across the pivot bore's axis.  Made at assembly, it names no
# process: the part's traveler does not drill it.
# It prints no station of its own: it shares the follower seat's centreline,
# whose .180 from face A (LEFT_KEEP "PinSeatCz") locates it, and its centre
# sits on the pivot-axis line the flank view draws (dt_pinion_bracket_spec).
_CROSS_CALLOUT = ((_SELF, "CROSS_HOLE_CALLOUT"), (_SELF, "DIMENSION_CALLOUTS"))
requirement(
    "cross_hole",
    kind="hole",
    faces=(CylinderFace(CROSS_HOLE_DIA),),
    requirements=("dia", "thru", "station"),
    fields={
        "at": (
            [-R_END, 0.0, CROSS_HOLE_CZ],
            (_FRAME, (_GEOM, "R_END"), (_GEOM, "CROSS_HOLE_CZ")),
        ),
        "axis": ((1.0, 0.0, 0.0), (_FRAME,)),
        "dia": (
            limits(CROSS_HOLE_DIA, _P["CrossHoleDia"], CROSS_HOLE_BAND, unit=UNIT),
            (
                "CROSS_HOLE_DIA",
                "CROSS_HOLE_BAND",
                ("dt_vn_pinion_strap_pin_spec", "HOLE_BAND"),
                (_SELF, "LEFT_KEEP"),
            ),
        ),
        "nominal_dia": (CROSS_HOLE_DIA, ("CROSS_HOLE_DIA",)),
        "thru": (True, _CROSS_CALLOUT),
        "made_at": ("assembly", _CROSS_CALLOUT),
        "crosses": (
            "pivot_bore",
            (_FRAME, ("build_dt_pinion_bracket", "build"), (_SELF, "LEFT_KEEP")),
        ),
        "station": (
            limits(CROSS_HOLE_CZ, _P["PinSeatCz"], unit=UNIT),
            ((_GEOM, "CROSS_HOLE_CZ"), _UNIT, (_SELF, "LEFT_KEEP")),
        ),
        "station_nominal": (CROSS_HOLE_CZ, ((_GEOM, "CROSS_HOLE_CZ"),)),
        "station_from": ("broad_face_a", ((_SELF, "LEFT_KEEP"),)),
        "callout": (CROSS_HOLE_CALLOUT, _CROSS_CALLOUT),
    },
    precision={"dia": _P["CrossHoleDia"], "station": _P["PinSeatCz"]},
)


def _overall_reference(adapter: Any, left: Any) -> None:
    """The (43.0) overall between the flank's top and bottom runs.

    Both end caps are half-cylinders whose axes run through the bar, so the
    flank shows each as a SILHOUETTE line, not a model edge (the cap's own
    edges are the two arcs on the faces): an EDGE pick there finds nothing
    (farm iter9).
    """
    display = add_edge_dimension(
        adapter,
        left,
        p0=(LEFT_CENTER[0], _flank_y(C2C + R_END)),
        p1=(LEFT_CENTER[0], _flank_y(-R_END)),
        text_xy=OVERALL_XY,
        label="overall length reference",
        orientation="vertical",
        entity_type="SILHOUETTE",
    )
    display = _early_bound(display, "IDisplayDimension")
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
    # A derived reference has no part-side precision to import; the spec owns
    # the digit (drawing-simplicity-policy.md).
    display.SetPrecision3(DRAWING_REFERENCE_PRECISION, -1, -1, -1)
    if int(display.GetPrimaryPrecision2()) != DRAWING_REFERENCE_PRECISION:
        raise RuntimeError("overall length reference precision did not persist")

def _seat_depth_dimension(adapter: Any, section: Any) -> Any:
    """Import the part's marked seat depth into Section B-B.

    The section plane runs through the seat axis, so the blind cut's own depth
    dimension lies in the view plane and imports as a native model dimension
    with the part-authored places (drawing-simplicity-policy.md `How the repository implements the guidelines`) -- the sheet never writes a
    precision for a controlling dimension.  It carries its value alone
    (rule 7); the seat callout states the depth as REF and the corner limit.
    """
    (annotation,) = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="follower seat section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    return annotation


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pinion-bracket source", adapter.open_model(str(SOURCE)))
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
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
        ),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("dt-pinion-bracket"),
    )
    create_blank_drawing_sheets(
        adapter, SHEET_NAMES, label="pinion bracket drawing package"
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Pinion Swing Bracket Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "pinion swing bracket; manufacturing drawing; pivot strap",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    ddoc = _early_bound(drawing_model, "IDrawingDoc")

    if not ddoc.ActivateSheet(SHEET_NAMES[0]):
        raise RuntimeError("failed to activate pinion bracket main sheet")
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(2, 1))
    left = place_view(adapter, str(SOURCE), "*Left", *LEFT_CENTER, scale=(2, 1))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(2, 1))
    seat_axis_y = FRONT_CENTER[1] + (-PIN_DROP - FRONT_BBOX_CY) * 2.0 / 1000.0
    seat_section = create_section_view(
        adapter,
        front,
        line_start=(SECTION_LINE_X[0], seat_axis_y),
        line_end=(SECTION_LINE_X[1], seat_axis_y),
        view_xy=SECTION_CENTER,
        section_label="B",
        scale=(3.0, 1.0),
        label="follower seat depth section",
    )
    # All views are hidden-lines-removed: through-bores are defined by callout
    # and the blind seat by callout plus Section B-B.
    for view in (front, left, iso, seat_section):
        set_hidden_lines_removed(adapter, view)

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="strap face",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    left_annotations = curate_view_dimensions(
        adapter,
        left,
        keep=LEFT_KEEP,
        view_label="seat flank",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    _overall_reference(adapter, left)
    # #913: the template auto-marks holes on view placement, so only run
    # AutoInsertCenterMarks2 on a bare view, then verify one mark per hole.
    for view, label, expected in (
        (front, "strap face", FRONT_CENTER_MARKS),
        (left, "seat flank", LEFT_CENTER_MARKS),
    ):
        if _center_mark_count(view) == 0 and not auto_center_marks(
            adapter, view, holes=True, size=0.0025
        ):
            raise RuntimeError(f"failed to add ASME center marks to {label} view")
        found = _center_mark_count(view)
        if found != expected:
            raise RuntimeError(
                f"expected {expected} centre marks in the {label} view, found {found}"
            )
    _centre_mark_cross_hole(adapter, left)
    add_surface_finish(
        adapter,
        front,
        edge_xy=ARBOR_FINISH_EDGE,
        symbol_xy=ARBOR_FINISH_XY,
        control=surface_finish_by_key(SURFACE_FINISHES, "arbor_bore"),
        label="arbor bore finish",
        char_height=0.0025,  # the pivot-block size; the default read oversized
    )
    seat_depth = _seat_depth_dimension(adapter, seat_section)


    annotations = [*front_annotations, *left_annotations]
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    assert_imported_precision(
        adapter, [*annotations, seat_depth], DRAWING_PRECISION_BY_NAME
    )
    _rim_only_bore_callouts(adapter, front_annotations)
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Pinion Swing Bracket Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        expected_sheet_names=SHEET_NAMES,
        sheet_layouts={name: SPEC.layout for name in SHEET_NAMES},
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

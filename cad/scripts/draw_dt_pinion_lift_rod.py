r"""Create the curated machinist drawing for the pinion lift rod.

A plain 1/4 in bearing rod, crowned at its back end, with the MHA-DT-30 pin hole
match-drilled at assembly near its flat front end (U36).  The 1:1 side view
carries everything the lathe needs -- the stock diameter (REF) and its mate, the
body length, the crown and the (overall) -- plus the bearing finish; a 5:1
detail of the front end carries the pin hole and its station from the front
face.  VIEW B, the rod turned square to its two set-screw flats' plane
(rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample, PR
#2248)), carries their lengths, their stations off the crown rim and the
across-flat size.  A bare 1:1 end view, projected right of the side view,
carries no size: it is VIEW B's arrow parent, because VIEW B's line of sight
lies in the end view's plane and not in the side view's.  The diameter stays
on the side view (drawing-guidelines.md rule 11 (turned parts read like the
lathe); machinist review r1, #1013).

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_pinion_lift_rod.py dt-pinion-lift-rod
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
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
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_finish import add_surface_finish
from _drawing_leader_notes import add_leader_note
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
import dt_pinion_cam_spec
import dt_pinion_lift_rod_spec
from dt_pinion_lever_geometry import PIN_HOLE_DIA, ROD_PIN_HOLE_FROM_END
from dt_pinion_lift_rod_spec import (
    ACROSS_FLAT,
    ACROSS_FLAT_CALLOUT,
    BACK_FLAT_EDGE_FROM_RIM,
    BACK_FLAT_LEN,
    CAP_R,
    CAP_SAG,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    DRAWING_REFERENCE_DIMENSIONS,
    FLAT_HEIGHT,
    FLAT_NORMAL_LOCAL,
    FLATS_VIEW,
    FRONT_CHAMFER,
    FRONT_CHAMFER_NOTE,
    FRONT_CHAMFER_PLACES,
    FRONT_FLAT_EDGE_FROM_RIM,
    FRONT_FLAT_LEN,
    PIN_HOLE_CALLOUT,
    ROD_DIA,
    ROD_DIA_BAND,
    ROD_DIA_CALLOUT,
    ROD_LEN,
    STOCK_DIMENSIONS,
    SURFACE_FINISHES,
    UNIT,
)
from _feature_requirements import part_metadata, requirement
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_sphere import SphereFace
from _printed_limits import drilled_limits, limits

# The rod spec restates the cam's print grades and screw (the cam spec reads
# the rod spec, so the rod spec cannot read it back); prove them here, where
# both import, before the flats they size reach the sheet.
_CAM_RESTATED = {
    "unit": (dt_pinion_lift_rod_spec.CAM_UNIT, dt_pinion_cam_spec.UNIT),
    "length places": (
        dt_pinion_lift_rod_spec.CAM_LENGTH_PLACES,
        dt_pinion_cam_spec.LENGTH_PLACES,
    ),
    "tap station places": (
        dt_pinion_lift_rod_spec.CAM_SET_SCREW_Z_PLACES,
        dt_pinion_cam_spec.SET_SCREW_Z_PLACES,
    ),
    "screw major max": (
        dt_pinion_lift_rod_spec.CAM_SET_SCREW_MAJOR_MAX,
        dt_pinion_cam_spec.SET_SCREW_MAJOR_MAX_MM,
    ),
    "screw pitch": (
        dt_pinion_lift_rod_spec.CAM_SET_SCREW_PITCH,
        dt_pinion_cam_spec.SET_SCREW_PITCH_MM,
    ),
}
_CAM_DRIFT = {
    name: pair
    for name, pair in _CAM_RESTATED.items()
    if (
        abs(pair[0] - pair[1]) > 1e-9
        if isinstance(pair[0], float)
        else pair[0] != pair[1]
    )
}
if _CAM_DRIFT:
    raise AssertionError(
        f"dt_pinion_lift_rod_spec's restated MHA-DT-23 values drifted: {_CAM_DRIFT}"
    )

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_dt_pinion_lift_rod: axis Z, the body z 0..ROD_LEN from the flat
# front end face, crowned SR CAP_R past z = ROD_LEN). The datum end is the
# front face; the body length reads the .XX row to the crown's rim, the
# overall is a reference. Both set-screw flats share one plane on
# FLAT_NORMAL_LOCAL and print their rim-side edges from the crown rim. The pin
# hole is match-drilled at assembly, stationed from the front face. The
# declarations print nothing.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_pinion_lift_rod"
_LEVER = "dt_pinion_lever_geometry"
part_metadata(
    model_sources=("ROD_DIA", "ROD_LEN", "CAP_R"),
    precision_sources=("DRAWING_PRECISION_BY_NAME",),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("ROD_LEN",)),
        "outward": ([0.0, 0.0, -1.0], ("ROD_LEN",)),
    },
)
requirement(
    "far_end",
    kind="dome",
    faces=(SphereFace(2.0 * CAP_R, (0.0, 0.0, ROD_LEN + CAP_SAG - CAP_R)),),
    requirements=("radius", "body_length"),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": ROD_LEN + CAP_SAG},
            ("ROD_LEN", "CAP_SAG"),
        ),
        "outward": ([0.0, 0.0, 1.0], ("ROD_LEN",)),
        "length_ref": (ROD_LEN + CAP_SAG, ("ROD_LEN", "CAP_SAG")),
        "length_from": ("datum_end", ("ROD_LEN",)),
        "body_length": (
            limits(ROD_LEN, _P["RodBody"], unit=UNIT),
            ("ROD_LEN", "UNIT"),
        ),
        "body_length_nominal": (ROD_LEN, ("ROD_LEN",)),
        "radius": (limits(CAP_R, _P["CapR"], unit=UNIT), ("CAP_R", "UNIT")),
        "radius_nominal": (CAP_R, ("CAP_R",)),
        "height_ref": (CAP_SAG, ("CAP_SAG",)),
    },
    precision={"radius": _P["CapR"], "body_length": _P["RodBody"]},
)
# The O.D. prints REF (the bought 1/4 ground rod, STOCK_DIMENSIONS).  Its
# feature still carries ROD_DIA_BAND, the stock's as-supplied band: the
# traveler's as-supplied O.D. (plan process.as_supplied_outer) reads a banded
# diameter (draw_dt_cylinder_gear_shaft's outer, the same route).
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(ROD_DIA),),
    requirements=("dia",),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("ROD_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("ROD_DIA",)),
        "span": ([0.0, ROD_LEN], ("ROD_LEN",)),
        "dia": (
            limits(ROD_DIA, _P["RodDia"], ROD_DIA_BAND, unit=UNIT),
            ("ROD_DIA", "ROD_DIA_BAND", "UNIT"),
        ),
        "dia_nominal": (ROD_DIA, ("ROD_DIA",)),
        "callout": (ROD_DIA_CALLOUT, ("ROD_DIA_CALLOUT",)),
    },
    precision={"dia": _P["RodDia"]},
)
# One row per flat: the feature, its rim-side edge and length, their printed
# dimensions and their spec names (flat rows: the feature export reads a
# nested pair of names as a (module, symbol) citation).
_FLATS = (
    (
        "flat_back",
        BACK_FLAT_EDGE_FROM_RIM,
        BACK_FLAT_LEN,
        "BackFlatFromRim",
        "BackFlatLen",
        "BACK_FLAT_EDGE_FROM_RIM",
        "BACK_FLAT_LEN",
    ),
    (
        "flat_front",
        FRONT_FLAT_EDGE_FROM_RIM,
        FRONT_FLAT_LEN,
        "FrontFlatFromRim",
        "FrontFlatLen",
        "FRONT_FLAT_EDGE_FROM_RIM",
        "FRONT_FLAT_LEN",
    ),
)
for _name, _edge, _length, _edge_dim, _length_dim, _edge_src, _length_src in _FLATS:
    _centre = ROD_LEN - _edge - _length / 2
    requirement(
        _name,
        kind="flat",
        faces=(PlanarFace(FLAT_NORMAL_LOCAL, FLAT_HEIGHT, contains_z_mm=_centre),),
        requirements=("across", "station", "length"),
        fields={
            "normal": (list(FLAT_NORMAL_LOCAL), ("FLAT_NORMAL_LOCAL",)),
            "span": (
                [ROD_LEN - _edge - _length, ROD_LEN - _edge],
                ("ROD_LEN", _edge_src, _length_src),
            ),
            "across": (
                limits(ACROSS_FLAT, _P["AcrossFlat"], unit=UNIT),
                ("ACROSS_FLAT", "UNIT"),
            ),
            "across_nominal": (ACROSS_FLAT, ("ACROSS_FLAT",)),
            "station": (limits(_edge, _P[_edge_dim], unit=UNIT), (_edge_src, "UNIT")),
            "station_nominal": (_edge, (_edge_src,)),
            "station_from": ("far_root", (_edge_src,)),
            "length": (
                limits(_length, _P[_length_dim], unit=UNIT),
                (_length_src, "UNIT"),
            ),
            "length_nominal": (_length, (_length_src,)),
            "callout": (ACROSS_FLAT_CALLOUT, ("ACROSS_FLAT_CALLOUT",)),
        },
        precision={
            "across": _P["AcrossFlat"],
            "station": _P[_edge_dim],
            "length": _P[_length_dim],
        },
    )
requirement(
    "cross_hole",
    kind="hole",
    faces=(CylinderFace(PIN_HOLE_DIA),),
    requirements=("dia", "station", "thru"),
    fields={
        "axis": ([1.0, 0.0, 0.0], ((_LEVER, "PIN_HOLE_DIA"),)),
        "at": (
            [0.0, 0.0, ROD_PIN_HOLE_FROM_END],
            ((_LEVER, "ROD_PIN_HOLE_FROM_END"),),
        ),
        "dia": (
            drilled_limits(PIN_HOLE_DIA, _P["PinHoleDia"], unit=UNIT),
            ((_LEVER, "PIN_HOLE_DIA"), "UNIT"),
        ),
        "nominal_dia": (PIN_HOLE_DIA, ((_LEVER, "PIN_HOLE_DIA"),)),
        "station": (
            limits(ROD_PIN_HOLE_FROM_END, _P["PinHoleZ"], unit=UNIT),
            ((_LEVER, "ROD_PIN_HOLE_FROM_END"), "UNIT"),
        ),
        "station_nominal": (
            ROD_PIN_HOLE_FROM_END,
            ((_LEVER, "ROD_PIN_HOLE_FROM_END"),),
        ),
        "station_from": ("datum_end", ((_LEVER, "ROD_PIN_HOLE_FROM_END"),)),
        "thru": (True, ("PIN_HOLE_CALLOUT",)),
        "made_at": ("assembly", ("PIN_HOLE_CALLOUT",)),
        "callout": (PIN_HOLE_CALLOUT, ("PIN_HOLE_CALLOUT",)),
    },
    precision={"dia": _P["PinHoleDia"], "station": _P["PinHoleZ"]},
)
# The front end's chamfer (owner audit 2026-11-29, inside-corner seats): the
# one cone on the rod, its leg at the title block's .XXX (FRONT_CHAMFER_NOTE
# on detail A); its least leg meets MHA-DT-16's bore-floor corner.
requirement(
    "chamfer_front",
    kind="chamfer",
    faces=(ConeFace(45.0),),
    requirements=("leg",),
    fields={
        "leg": (
            limits(FRONT_CHAMFER, FRONT_CHAMFER_PLACES, unit=UNIT),
            ("FRONT_CHAMFER", "FRONT_CHAMFER_PLACES", "UNIT", (_SELF, "FRONT_CHAMFER_NOTE_OFFSET")),
        ),
        "leg_nominal": (FRONT_CHAMFER, ("FRONT_CHAMFER",)),
        "angle_deg": (45.0, ("FRONT_CHAMFER_NOTE",)),
        "edge_of": ("outer", ("FRONT_CHAMFER_NOTE",)),
        "at_end": ("datum_end", ("FRONT_CHAMFER_NOTE",)),
        "callout": (FRONT_CHAMFER_NOTE, ("FRONT_CHAMFER_NOTE",)),
    },
    precision={"leg": FRONT_CHAMFER_PLACES},
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_pinion_lift_rod"]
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

SHEET_SCALE = (1.0, 1.0)
# The crown adds CAP_SAG past the nominal length, so the side view's bounding
# box (and its centre) span ROD_LEN + CAP_SAG.
HALF_SPAN = (ROD_LEN + CAP_SAG) / 2000.0
RIGHT_CENTER = (0.200, 0.215)
# Under VIEW B, left of the title block (the 1:2 pictorial spans ~0.072 x
# 0.042).
ISO_CENTER = (0.140, 0.088)
ISO_NOTE_XY = (0.110, 0.060)
DETAIL_CENTER = (0.335, 0.132)
DETAIL_SCALE = (5, 1)
DETAIL_RADIUS_MM = 7.0
# The label anchors at its top centre. Above the circle it sat on the outline
# and crowded the pin-hole callout (r7 slice3 eye-pass), so it goes in the
# clear band between the circle (x <= 0.370) and the right border (0.419).
DETAIL_LABEL_XY = (0.391, 0.150)

# VIEW B: the named FLATS_VIEW, square to the set-screw flats' plane at 1:1
# under the side view, flats up and the crown end left as on the side view.
# Its sizes all sit above the rod: the lengths on the flats and the two
# stations stacked over them off the crown rim.  The one across-flat size
# sits off the crown end.
#
# Its viewing arrow (round-6 review #1).  VIEW B looks along the flats
# (FLAT_NORMAL_LOCAL x Z), which is the side view's own line of sight turned
# 180 - ROD_PHASE_DEG about the rod axis.  No arrow in the side view's plane
# can name that direction: any such arrow would look along +-Y and see the
# flats nearly face-on.  The end view from the flat front end (*Back, third
# angle right of the side view, unlabelled, sheet x = model -X, y = +Y) holds
# that line of sight in its plane, so it carries the B arrow parallel to the
# flats.  The arrow comes from the eye's side and points at the rod's centre.
# Projected straight along that arrow, the view would lay the flat end left
# and the flats down.  VIEW B keeps the side view's crown-left, flats-up
# reading, so it is turned 180 deg and says so.  It prints no clocking
# angle: the cams are staked on the flats before the pin hole is
# match-drilled, so the sheet does not control that angle.
END_CENTER = (0.340, RIGHT_CENTER[1])
VIEW_LETTER = "B"
VIEW_LETTER_HEIGHT = 0.005  # draw_dt_cone_tip_block's arrow letters
# The eye's direction from the rod in the end view's sheet axes: the
# FLATS_VIEW toward-viewer row (-Z) x n = (n_y, -n_x, 0), mapped through
# *Back's sheet x = -X.
VIEW_B_EYE = (-FLAT_NORMAL_LOCAL[1], -FLAT_NORMAL_LOCAL[0])
_ARROW_TIP_R = ROD_DIA * SHEET_SCALE[0] / 2000.0 + 0.0015
_ARROW_LENGTH = 0.010
VIEW_B_ARROW_TIP = (
    END_CENTER[0] + VIEW_B_EYE[0] * _ARROW_TIP_R,
    END_CENTER[1] + VIEW_B_EYE[1] * _ARROW_TIP_R,
)
VIEW_B_ARROW_TAIL = (
    VIEW_B_ARROW_TIP[0] + VIEW_B_EYE[0] * _ARROW_LENGTH,
    VIEW_B_ARROW_TIP[1] + VIEW_B_EYE[1] * _ARROW_LENGTH,
)
# The leader leaves the letter's left side at mid-height
# (draw_dt_cone_tip_block VIEW_C_LEADER_DX), so the letter's upper-left sits
# half a height above the tail.  The build reads the leader back and slides
# the letter by any miss.
VIEW_B_LETTER_XY = (
    VIEW_B_ARROW_TAIL[0] + 0.0005,
    VIEW_B_ARROW_TAIL[1] + VIEW_LETTER_HEIGHT / 2.0,
)
VIEW_ARROW_ANGLE_TOL_DEG = 1.0
FLATS_CENTER = (0.190, 0.140)
FLATS_LABEL = f"VIEW {VIEW_LETTER}\nROTATED 180°"
FLATS_LABEL_XY = (0.178, 0.130)
_FLATS_TOP = FLATS_CENTER[1] + ROD_DIA * SHEET_SCALE[0] / 2000.0


def _flats_view_x(z_mm: float) -> float:
    """Sheet x of the part station ``z_mm`` (from the flat front end) in VIEW B."""
    return FLATS_CENTER[0] + HALF_SPAN - z_mm * SHEET_SCALE[0] / 1000.0


_RIM_X = _flats_view_x(ROD_LEN)
_BACK_FLAT_X = _flats_view_x(ROD_LEN - BACK_FLAT_EDGE_FROM_RIM)
_FRONT_FLAT_X = _flats_view_x(ROD_LEN - FRONT_FLAT_EDGE_FROM_RIM)
FLATS_KEEP = {
    # Each length right of its short flat (which runs screen-right from its
    # rim-side edge), clear of that edge's station witness.
    "BackFlatLen": (_BACK_FLAT_X + BACK_FLAT_LEN / 1000.0 + 0.008, _FLATS_TOP + 0.009),
    "FrontFlatLen": (_FRONT_FLAT_X + FRONT_FLAT_LEN / 1000.0 + 0.008, _FLATS_TOP + 0.009),
    # The short station's bare value outside its 15 mm span, left of the
    # crown, its right end ~8 mm short of the rim witness (round-6 review #4:
    # the witness ran through the old "FROM CROWN RIM" words).
    "BackFlatFromRim": (_RIM_X - 0.013, _FLATS_TOP + 0.017),
    "FrontFlatFromRim": ((_RIM_X + _FRONT_FLAT_X) / 2.0, _FLATS_TOP + 0.023),
    # Round-6 review #4: the 6 mm span is shorter than its text, so a text
    # centred on the span was struck by its own dimension line and both
    # witnesses.  The text (the value, then its two callout lines) stands
    # below the lower witness (y ~0.137) on its own dimension line, which
    # runs down to it ~11 mm left of the crown apex.  R7 review #1: the
    # offset-text leader crossed the callout and ended in open space.  R8
    # render: SolidWorks hangs the text LEFT of this x on a shelf, so its
    # widest line (~41 mm, "FOR 2X MHA-DT-23") spans x ~0.038..0.080.  That
    # leaves ~25 mm to the inner border (0.0127); the one ~80 mm line ran
    # through the border (R8 review #0).
    "AcrossFlat": (_RIM_X - 0.012, FLATS_CENTER[1] - 0.013),
}

# The rod's flank in the *Right view: the bearing finish leader drops onto it.
ROD_FLANK_Y = RIGHT_CENTER[1] + ROD_DIA * SHEET_SCALE[0] / 2000.0

# In the *Right view the part's +Z (crowned back end) points screen-left, so
# the flat front end (z 0) is the RIGHT silhouette edge.  The diameter and its
# mate hang above the rod, right of the finish symbol and left of Detail A's
# circle, high enough that the callout lines clear the rod; the body length
# and the (overall) stack below it, the overall outermost (rule 10).
RIGHT_KEEP = {
    "RodDia": (RIGHT_CENTER[0] - 0.005, ROD_FLANK_Y + 0.026),
    "RodBody": (RIGHT_CENTER[0], RIGHT_CENTER[1] - 0.020),
    "RodOverall": (RIGHT_CENTER[0], RIGHT_CENTER[1] - 0.032),
    "CapR": (RIGHT_CENTER[0] - HALF_SPAN - 0.012, RIGHT_CENTER[1] + 0.024),
}
DETAIL_KEEP = {
    # r7 eye-pass: the callout once ran over the DETAIL A label and past the
    # right border; with the label right of the circle and VIEW B's stations
    # in the field left of the detail, it sits above the circle (top y
    # 0.167), right of the side view's front-end witness (x 0.2995).
    "PinHoleDia": (DETAIL_CENTER[0] + 0.010, DETAIL_CENTER[1] + 0.051),
    # Below the fence (bottom y 0.0975) and OUTSIDE the witness lines (hole
    # axis 0.335, front end 0.355): between them the text was struck by both.
    "PinHoleZ": (DETAIL_CENTER[0] + 0.047, DETAIL_CENTER[1] - 0.045),
}
# The front chamfer's leader note (FRONT_CHAMFER_NOTE): its tip on the
# chamfer's upper face in detail A (the end face is the detail's right
# edge), its one row up and right of it, between the pin hole's callout
# (bottom y ~0.175) and the DETAIL A label (top y ~0.150), short of the
# right border.
FRONT_CHAMFER_NOTE_OFFSET = (0.008, 0.018)


def _front_chamfer_note(adapter: Any, detail: Any) -> Any:
    """The front chamfer's size: a leader note owned by detail A."""
    middle = ROD_DIA / 2.0 - FRONT_CHAMFER / 2.0
    tips = [
        model_point_in_view(
            adapter,
            detail,
            (0.0, side * middle / 1000.0, FRONT_CHAMFER / 2000.0),
            label=f"front chamfer {side:+.0f}",
        )
        for side in (-1.0, 1.0)
    ]
    tip = max(tips, key=lambda xy: xy[1])
    text_xy = (tip[0] + FRONT_CHAMFER_NOTE_OFFSET[0], tip[1] + FRONT_CHAMFER_NOTE_OFFSET[1])
    note = add_leader_note(
        adapter,
        FRONT_CHAMFER_NOTE,
        text_xy=text_xy,
        attach_xy=(tip[0], tip[1]),
        view=detail,
        label="lift rod front chamfer note",
    )
    _telemetry.info(f"lift rod front chamfer note: tips={tips!r} text={text_xy!r}")
    return note


# The pin station is a location: it carries its value and band only, its
# extension lines already running to the flat end (rule 7; fan-out screen
# 20261107T081227004Z: "FROM FLAT END" under the .16).
DIMENSION_CALLOUTS = {
    # Below the value: SolidWorks stores a multi-line ABOVE callout but prints
    # none of it (r2 layout audit text-unmatched; draw_dt_cone_gear_shaft).
    "RodDia": ROD_DIA_CALLOUT,
    # The match-drill and its mate only: MHA-DT-00 names the hole in its step.
    "PinHoleDia": PIN_HOLE_CALLOUT,
    # The one across-flat size names the cams it seats.  The stations (off
    # the crown rim) and the pin station (off the flat end) carry no words:
    # their extension lines land on that rim and that end (round-6 review #3).
    "AcrossFlat": ACROSS_FLAT_CALLOUT,
}


def _front_end_detail(adapter: Any, side: Any) -> Any:
    """A native 5:1 detail of the rod's front end, where the pin hole sits."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    parent = _early_bound(side, "IView")
    if not drawing.ActivateView(view_name(adapter, side)):
        raise RuntimeError("failed to activate front-end detail parent")
    draw.ClearSelection2(True)
    center = model_point_in_view(
        adapter,
        side,
        (0.0, 0.0, ROD_PIN_HOLE_FROM_END / 1000.0),
        label="front-end detail centre",
    )
    radius = DETAIL_RADIUS_MM * SHEET_SCALE[0] / 1000.0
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
    if manager.CreateCircle(*points[0], *points[1]) is None:
        raise RuntimeError("failed to create front-end detail fence")
    detail = drawing.CreateDetailViewAt4(
        *DETAIL_CENTER,
        0.0,
        0,  # swDetViewSTANDARD
        *DETAIL_SCALE,
        "A",
        1,  # swDetCircleCIRCLE
        True,
        False,
        False,
        5,
    )
    if detail is None:
        raise RuntimeError("failed to create front-end detail")
    detail = _early_bound(detail, "IView")
    detail.ScaleRatio = double_array([float(value) for value in DETAIL_SCALE])
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    outline = tuple(float(value) for value in detail.GetOutline())
    position = tuple(float(value) for value in detail.Position)
    if len(outline) != 4 or len(position) != 2:
        raise RuntimeError("front-end detail has invalid bounds")
    target = [
        position[axis] + DETAIL_CENTER[axis] - (outline[axis] + outline[axis + 2]) / 2.0
        for axis in range(2)
    ]
    if not detail.SetViewPosition(double_array(target), False):
        raise RuntimeError("failed to position front-end detail")
    draw.EditRebuild3()
    notes = tuple(_read_member(detail, "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native detail label, found {len(notes)}")
    note = _early_bound(notes[0], "INote")
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    label_xyz = (*DETAIL_LABEL_XY, 0.0)
    if not annotation.SetPosition2(*label_xyz):
        raise RuntimeError("failed to position front-end detail label")
    draw.EditRebuild3()
    actual = tuple(float(value) for value in _read_member(annotation, "GetPosition"))
    if math.dist(actual, label_xyz) > 1e-8:
        raise RuntimeError(f"front-end detail label did not persist: {actual}")
    return detail


def _show_as_reference(
    adapter: Any,
    annotations: list[Any],
    names: frozenset[str],
    *,
    diameter: bool = False,
) -> None:
    """Parenthesize each named dimension: (199.5) or (Ø.2500), a reference.

    Through the prefix/suffix channel: ShowParenthesis read back True on the
    r2 sheet yet printed a bare 199.5.  Each name must be on the view once.
    """
    for name in sorted(names):
        found = [a for a in annotations if dimension_name(adapter, a) == name]
        if len(found) != 1:
            raise RuntimeError(
                f"expected one {name} on the side view, found {len(found)}"
            )
        set_reference_dimension(
            adapter, found[0], label=f"MHA-DT-17 {name}", diameter=diameter
        )


def _view_b_arrow(adapter: Any, end: Any) -> None:
    """VIEW B's lettered viewing arrow on the end view, parallel to the flats.

    A letter note whose straight leader is the arrow (draw_dt_cone_tip_block:
    the native projected-view arrow is not switchable through the API).  The
    leader leaves the letter's near side, so the leader is read back and the
    letter slid by any miss until the arrow lies along VIEW_B_EYE.
    """
    label = f"view {VIEW_LETTER} viewing arrow"
    note = add_leader_note(
        adapter,
        VIEW_LETTER,
        text_xy=VIEW_B_LETTER_XY,
        attach_xy=VIEW_B_ARROW_TIP,
        view=end,
        label=label,
        height=VIEW_LETTER_HEIGHT,
    )
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    want = math.atan2(-VIEW_B_EYE[1], -VIEW_B_EYE[0])

    def leader_start() -> tuple[float, float]:
        points = [float(value) for value in annotation.GetLeaderPointsAtIndex(0) or ()]
        if len(points) < 6 or math.dist((points[-3], points[-2]), VIEW_B_ARROW_TIP) > 0.001:
            raise RuntimeError(f"{label} tip moved: leader {points}")
        return points[0], points[1]

    def miss_deg(start: tuple[float, float]) -> float:
        got = math.atan2(VIEW_B_ARROW_TIP[1] - start[1], VIEW_B_ARROW_TIP[0] - start[0])
        return abs(math.degrees((got - want + math.pi) % (2.0 * math.pi) - math.pi))

    start = leader_start()
    if miss_deg(start) > VIEW_ARROW_ANGLE_TOL_DEG:
        x, y, z = (float(value) for value in annotation.GetPosition())
        dx, dy = VIEW_B_ARROW_TAIL[0] - start[0], VIEW_B_ARROW_TAIL[1] - start[1]
        if not annotation.SetPosition2(x + dx, y + dy, z):
            raise RuntimeError(f"failed to align the {label}")
        rebuild_drawing(adapter, label=f"align {label}")
        start = leader_start()
        if miss_deg(start) > VIEW_ARROW_ANGLE_TOL_DEG:
            raise RuntimeError(
                f"{label} is {miss_deg(start):.1f} deg off the flats: leader from {start}"
            )
    _telemetry.info(
        f"{label}: leader {start[0]:.5f},{start[1]:.5f} -> "
        f"{VIEW_B_ARROW_TIP[0]:.5f},{VIEW_B_ARROW_TIP[1]:.5f}"
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pinion-lift-rod source", adapter.open_model(str(SOURCE)))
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
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Pinion Lift Rod Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "pinion lift rod; eccentric cam rod; turned steel",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    right = place_view(adapter, str(SOURCE), "*Right", *RIGHT_CENTER, scale=(1, 1))
    # Third-angle right of the side view, at its height: the flat front end.
    end = place_view(adapter, str(SOURCE), "*Back", *END_CENTER, scale=(1, 1))
    # The part's named view square to the flats' plane (build_dt_pinion_lift_rod
    # _name_flats_view), placed like a standard one (draw_dt_cone_pivot_post).
    flats = place_view(adapter, str(SOURCE), FLATS_VIEW, *FLATS_CENTER, scale=(1, 1))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 2))
    for view in (right, end, flats, iso):
        set_hidden_lines_removed(adapter, view)

    right_annotations = curate_view_dimensions(
        adapter,
        right,
        keep=RIGHT_KEEP,
        view_label="rod side",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    detail = _front_end_detail(adapter, right)
    set_hidden_lines_removed(adapter, detail)
    detail_annotations = curate_view_dimensions(
        adapter,
        detail,
        keep=DETAIL_KEEP,
        view_label="front-end detail",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    flats_annotations = curate_view_dimensions(
        adapter,
        flats,
        keep=FLATS_KEEP,
        view_label="set-screw flats",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*right_annotations, *detail_annotations, *flats_annotations]
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    _show_as_reference(adapter, right_annotations, DRAWING_REFERENCE_DIMENSIONS)
    # The ground rod's as-bought O.D. prints REF: "(Ø.2500)" (rule 4).
    _show_as_reference(adapter, right_annotations, STOCK_DIMENSIONS, diameter=True)
    if not auto_center_marks(adapter, detail, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to the pin hole")
    _front_chamfer_note(adapter, detail)

    # drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates): the flank turns in the pivot blocks' bores -- the one running
    # surface.  A cylinder carries no model edge along its side, so the pick
    # is a SILHOUETTE entity.
    add_surface_finish(
        adapter,
        right,
        edge_xy=(RIGHT_CENTER[0] - 0.045, ROD_FLANK_Y),
        symbol_xy=(RIGHT_CENTER[0] - 0.045, ROD_FLANK_Y + 0.020),
        control=surface_finish_by_key(SURFACE_FINISHES, "bearing"),
        label="lift rod bearing finish",
        entity_type="SILHOUETTE",
        char_height=0.0025,  # the pivot-block size; the default read oversized
    )

    _view_b_arrow(adapter, end)
    add_note(adapter, FLATS_LABEL, *FLATS_LABEL_XY)
    # Under the 1:2 isometric (x ~0.104-0.176, bottom y ~0.067).
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Pinion Lift Rod Manufacturing Drawing",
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

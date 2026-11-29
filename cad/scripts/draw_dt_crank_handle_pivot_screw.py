r"""Create the MHA-DT-32 crank handle pivot screw manufacturing drawing.

The SLDPRT remains authoritative.  A screw carries no datum and no
geometric-control frame (drawing-guidelines.md rule 5 (avoid excessive GD&T)): the running-fit shoulder keeps its
native size band and one bearing-surface finish, the tip chamfer its single
MAX limit, and every other size is an ordinary model dimension at its
part-authored places under the title block's bands (#2314).  The thread
relief's 45-degree lead prints in DETAIL A, a 10:1 native detail of the seat
corner (#2172), and the head seat on MHA-DT-35 -- the under-head radius's
single MAX limit and the head break's two limits -- in DETAIL B, a 20:1
native detail of the under-head face (#1757).

The screw axis is model +Z, so the ``*Right`` view already lays it horizontal
as it sits in the lathe: model +Z runs to paper-LEFT, putting the thread tip on
the left and the slotted head on the right.  Axial locations read from the
tip (see ``dt_crank_handle_pivot_screw_spec``).  The head-end view is
the ``*Back`` orientation, which is exactly the third-angle RIGHT view of that
profile, so it sits on the profile's axis to its right and shows the slot.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_crank_handle_pivot_screw.py dt-crank-handle-pivot-screw
"""

from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    dimension_name,
    place_view,
    view_name,
)

from _com import _early_bound, _read_member
from _check import check
from _drawing_centerline import add_view_centerline
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    stamp_drawing_summary,
)
from _drawing_dimensions import (
    assert_imported_precision,
    offset_dimension_text,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_finish import add_surface_finish
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import limits
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_leader_notes import add_attached_note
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
from dt_crank_handle_head_seat_spec import (
    HEAD_CHAMFER,
    HEAD_CHAMFER_LIMITS,
    SCREW_DRAWING_DIMENSIONS as DRAWING_DIMENSIONS,
    SCREW_DRAWING_PRECISION_BY_NAME as DRAWING_PRECISION_BY_NAME,
    UNDER_HEAD_RADIUS_BAND,
    UNDER_HEAD_RADIUS_MAX,
    UNDER_HEAD_RADIUS_TOL_TYPE,
)
from dt_crank_handle_pivot_screw_notes import (
    HEAD_CHAMFER_CALLOUT,
    HEAD_DIA_CALLOUT,
    HEAD_LENGTH_CALLOUT,
    RELIEF_LEAD_CALLOUT,
    SHOULDER_FIT_CALLOUT,
    SHOULDER_LENGTH_CALLOUT,
    SHOULDER_LENGTH_NOTE,
    THREAD_NOTE,
    UNDER_HEAD_RADIUS_CALLOUT,
)
from dt_crank_handle_pivot_screw_spec import (
    END_PLAY_RANGE,
    HEAD_DIA,
    HEAD_LENGTH,
    OVERALL_LENGTH,
    REFERENCE_DIMENSIONS,
    RELIEF_CALLOUT,
    RELIEF_DIA,
    RELIEF_END_STATION,
    RELIEF_LEAD,
    RELIEF_WIDTH,
    SEAT_EDGE_BREAK_MAX,
    SEAT_EDGE_NOTE,
    SEAT_STATION,
    SHOULDER_DIA,
    SHOULDER_DIA_BAND,
    SHOULDER_LENGTH,
    SLOT_DEPTH,
    SLOT_WIDTH,
    SURFACE_FINISHES,
    THREAD_CALLOUT,
    THREAD_LENGTH,
    THREAD_MODEL_DIA,
    THREAD_SIZE,
    TIP_CHAMFER,
    TIP_CHAMFER_CALLOUT,
    UNIT,
)
from _fit_deviations import deviations


SPEC = DRAWINGS_BY_NAME["dt_crank_handle_pivot_screw"]
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE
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

# Both orthographic views print at the sheet scale, so neither needs a caption.
# 3:1 lays the 69.5 profile 208 mm long and the 1.0 slot 3 mm wide.
SHEET_SCALE = (3.0, 1.0)
VIEW_SCALE = (3, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1]
SIDE_CENTER = (0.160, 0.165)
# Third-angle right view of the slotted head end, on the profile's axis.
END_CENTER = (0.322, SIDE_CENTER[1])
ISO_CENTER = (0.380, 0.225)
ISO_SCALE = (1, 1)


def _sheet_x(model_z_mm: float) -> float:
    """Sheet X of a model-Z station on the side view (model +Z runs left).

    The view is centred on the model bbox, head face (z=0) to thread tip.
    """
    return SIDE_CENTER[0] + (OVERALL_LENGTH / 2.0 - model_z_mm) * _S / 1000.0


def _sheet_y(radius_mm: float) -> float:
    """Sheet Y of a point ``radius_mm`` above the screw axis (model +Y up)."""
    return SIDE_CENTER[1] + radius_mm * _S / 1000.0


HEAD_FACE_X = _sheet_x(0.0)
UNDERHEAD_X = _sheet_x(HEAD_LENGTH)
SEAT_X = _sheet_x(SEAT_STATION)
RELIEF_END_X = _sheet_x(RELIEF_END_STATION)
TIP_X = _sheet_x(OVERALL_LENGTH)
# Where the full thread meets the tip chamfer.
THREAD_START_X = _sheet_x(OVERALL_LENGTH - TIP_CHAMFER)
HEAD_TOP_Y = _sheet_y(HEAD_DIA / 2.0)
SHOULDER_TOP_Y = _sheet_y(SHOULDER_DIA / 2.0)
THREAD_TOP_Y = _sheet_y(THREAD_MODEL_DIA / 2.0)
THREAD_BOTTOM_Y = _sheet_y(-THREAD_MODEL_DIA / 2.0)
RELIEF_TOP_Y = _sheet_y(RELIEF_DIA / 2.0)
RELIEF_MID_X = (SEAT_X + RELIEF_END_X) / 2.0
# The relief floor runs from the foot of the 45-degree lead to the flank.
RELIEF_FLOOR_MID_X = (_sheet_x(SEAT_STATION + RELIEF_LEAD) + RELIEF_END_X) / 2.0

# Dimension rows below the profile (15 mm pitch): row 0 holds ThreadLength (left)
# and HeadLength (right), row 1 ShoulderLength, row 2 OverallLength. Row 0 sits
# 34 mm below axis to leave room for ReliefDia and the thread callout above it.
_ROW_Y = (SIDE_CENTER[1] - 0.034, SIDE_CENTER[1] - 0.049, SIDE_CENTER[1] - 0.064)
SIDE_KEEP = {
    "ThreadLength": ((TIP_X + SEAT_X) / 2.0, _ROW_Y[0]),
    # Right of head face outside its extension lines so the 43-mm block clears
    # the head-face, under-head, and overall extension lines.
    "HeadLength": (HEAD_FACE_X + 0.026, _ROW_Y[0]),
    # The fitted shoulder, seat face to under-head, its fit-up as its callout:
    # two 46-character rows (117 mm) between its 158-mm extension lines.
    "ShoulderLength": ((SEAT_X + UNDERHEAD_X) / 2.0, _ROW_Y[1]),
    "OverallLength": ((TIP_X + HEAD_FACE_X) / 2.0, _ROW_Y[2]),
    # Diameters on the side view: ShoulderDia sits right of ReliefDia's 46-mm
    # callout block and clear of the Ra 63 leader; HeadDia clears the head face.
    "ShoulderDia": (SEAT_X + 0.062, SIDE_CENTER[1] + 0.030),
    # Above the head so its callout clears extension lines and SlotDepth text.
    "HeadDia": (HEAD_FACE_X + 0.014, SIDE_CENTER[1] + 0.032),
    # Thread-relief groove against the seat face: ReliefWidth above, ReliefDia
    # below on the groove floor; the 45-degree lead is dimensioned in Detail A.
    "ReliefWidth": (RELIEF_MID_X, SIDE_CENTER[1] + 0.022),
    "ReliefDia": (RELIEF_FLOOR_MID_X, SIDE_CENTER[1] - 0.016),
    # The tip chamfer's axial leg reads below-left of the tip, clear of the
    # thread size's extension line at the tip and of the callout above.
    "TipChamfer": (TIP_X - 0.020, SIDE_CENTER[1] - 0.016),
    # The slot shows as a notch in the head face; its depth reads above it.
    "SlotDepth": (HEAD_FACE_X - 0.0015, SIDE_CENTER[1] + 0.026),
}
# ReliefDia text moves onto an OffsetText leader so the seat-face extension line
# does not cross it. Under OffsetText, the anchor is the center of the Ø line's
# bottom edge (underline ~5.6 mm below). Placing the 46-mm block 12 mm right of
# the seat face and 28 mm below axis keeps the leader clear of the thread callout
# (left) and ShoulderDia arrow (right).
RELIEF_DIA_TEXT_WIDTH = 0.046
RELIEF_DIA_TEXT_UNDERLINE_DROP = 0.0056
RELIEF_DIA_TEXT_CLEARANCE = 0.012
RELIEF_DIA_TEXT_XY = (
    SEAT_X + RELIEF_DIA_TEXT_CLEARANCE + RELIEF_DIA_TEXT_WIDTH / 2.0,
    SIDE_CENTER[1] - 0.028,
)
# The 3-mm slot is narrower than the text, so SlotWidth sits above its extension lines.
END_KEEP = {
    "SlotWidth": (END_CENTER[0] + 0.022, END_CENTER[1] + 0.010),
}
# Thread callout lands on the full thread's lower silhouette just inside the tip
# chamfer, placed 15 mm below axis between the chamfer and seat-face extension lines.
THREAD_PICK = (THREAD_START_X + 0.0015, THREAD_BOTTOM_Y)
THREAD_NOTE_XY = (THREAD_START_X + 0.0021, SIDE_CENTER[1] - 0.015)
# DETAIL A (#2172): 10:1 detail for the 45-degree relief lead (only 0.9 mm at 3:1
# in a crowded groove). The fence captures both lead ends and the seat-face corner
# while staying above the axis and right of ReliefDia's dimension line.
DETAIL_LETTER = "A"
DETAIL_SCALE = (10, 1)
_DS = DETAIL_SCALE[0] / DETAIL_SCALE[1] / 1000.0
# (model station z, radius): mid-lead, halfway from the floor to the shoulder.
DETAIL_FOCUS_MM = (
    SEAT_STATION + RELIEF_LEAD / 2.0,
    (RELIEF_DIA + SHOULDER_DIA) / 4.0,
)
DETAIL_RADIUS_MM = 0.9
_FENCE_MARGIN_MM = 0.3
_LEAD_START = (SEAT_STATION, RELIEF_DIA / 2.0 + RELIEF_LEAD)
_LEAD_FOOT = (SEAT_STATION + RELIEF_LEAD, RELIEF_DIA / 2.0)
_SEAT_CORNER = (SEAT_STATION, SHOULDER_DIA / 2.0)
if (
    any(
        math.dist(DETAIL_FOCUS_MM, point) > DETAIL_RADIUS_MM - _FENCE_MARGIN_MM
        for point in (_LEAD_START, _LEAD_FOOT, _SEAT_CORNER)
    )
    or DETAIL_FOCUS_MM[1] <= DETAIL_RADIUS_MM
):
    raise AssertionError(
        "detail A's fence must take in the relief lead's ends and the seat-face "
        "corner, and stay above the axis"
    )
# Lower left, the sheet's one open field, under the groove: the circle spans
# x 0.096..0.114, y 0.041..0.059, and the lead's block above it (DETAIL_KEEP)
# tops out near y 0.083, 18 mm under the overall's row and left of the title
# block.
DETAIL_CENTER = (0.105, 0.050)
DETAIL_CROP_RADIUS = DETAIL_RADIUS_MM * _DS
# The label hangs from its top centre 5 mm under the circle.
DETAIL_LABEL_XY = (DETAIL_CENTER[0], DETAIL_CENTER[1] - DETAIL_CROP_RADIUS - 0.005)
# Detail A letter sits upper-left of the fence, clear of ReliefWidth extension lines.
DETAIL_LETTER_XY = (RELIEF_END_X - 0.005, SIDE_CENTER[1] + 0.0095)


def _detail_xy(model_z_mm: float, radius_mm: float) -> tuple[float, float]:
    """Sheet point of a model point in detail A (as the side view: +Z left)."""
    return (
        DETAIL_CENTER[0] + (DETAIL_FOCUS_MM[0] - model_z_mm) * _DS,
        DETAIL_CENTER[1] + (radius_mm - DETAIL_FOCUS_MM[1]) * _DS,
    )


# ReliefLead prints value over 3 callout rows with the dimension line below the
# last row; placing the ~41 mm block upper-left keeps its line 4 mm above the
# detail circle and clear of the lead-foot extension line.
RELIEF_LEAD_TEXT_WIDTH = 0.041
RELIEF_LEAD_LINE_DROP = 0.0135
DETAIL_KEEP = {
    "ReliefLead": (
        _detail_xy(*_LEAD_FOOT)[0] - 0.004 - RELIEF_LEAD_TEXT_WIDTH / 2.0,
        DETAIL_CENTER[1] + DETAIL_CROP_RADIUS + 0.004 + RELIEF_LEAD_LINE_DROP,
    ),
}
# DETAIL B (#1757, #3743): 20:1 detail of the flat under-head seat on MHA-DT-35
# carrying UnderHeadRadius (.004 MAX) and HeadChamfer (.021 at .XXX). Fence
# centers on the diagonal between shoulder tangent and OD corner, above axis.
DETAIL_B_LETTER = "B"
DETAIL_B_SCALE = (20, 1)
_DBS = DETAIL_B_SCALE[0] / DETAIL_B_SCALE[1] / 1000.0
_ROUND_ON_SHOULDER = (HEAD_LENGTH + UNDER_HEAD_RADIUS_MAX, SHOULDER_DIA / 2.0)
_ROUND_ON_FACE = (HEAD_LENGTH, SHOULDER_DIA / 2.0 + UNDER_HEAD_RADIUS_MAX)
_BREAK_ON_OD = (HEAD_LENGTH - HEAD_CHAMFER, HEAD_DIA / 2.0)
_BREAK_ON_FACE = (HEAD_LENGTH, HEAD_DIA / 2.0 - HEAD_CHAMFER)
DETAIL_B_FOCUS_MM = (
    (_ROUND_ON_SHOULDER[0] + _BREAK_ON_OD[0]) / 2.0,
    (_ROUND_ON_SHOULDER[1] + _BREAK_ON_OD[1]) / 2.0,
)
DETAIL_B_RADIUS_MM = 0.90
_DETAIL_B_MARGIN_MM = 0.15
if (
    any(
        math.dist(DETAIL_B_FOCUS_MM, point) > DETAIL_B_RADIUS_MM - _DETAIL_B_MARGIN_MM
        for point in (_ROUND_ON_SHOULDER, _ROUND_ON_FACE, _BREAK_ON_OD, _BREAK_ON_FACE)
    )
    or DETAIL_B_FOCUS_MM[1] <= DETAIL_B_RADIUS_MM
):
    raise AssertionError(
        "detail B's fence must take in the under-head round and the head break, "
        "and stay above the axis"
    )
# Bottom middle, right of detail A and left of the title block: the circle
# spans x 0.154..0.190, y 0.038..0.074, under the overall's row, with its
# two-line label at y 0.034 wholly inside the 0.0127 inner border.
DETAIL_B_CENTER = (0.172, 0.056)
DETAIL_B_CROP_RADIUS = DETAIL_B_RADIUS_MM * _DBS
DETAIL_B_LABEL_XY = (
    DETAIL_B_CENTER[0],
    DETAIL_B_CENTER[1] - DETAIL_B_CROP_RADIUS - 0.004,
)
# Detail B letter sits upper-left of the under-head corner, right of finish leader.
DETAIL_B_LETTER_XY = (UNDERHEAD_X - 0.006, SIDE_CENTER[1] + 0.016)


def _detail_b_xy(model_z_mm: float, radius_mm: float) -> tuple[float, float]:
    """Sheet point of a model point in detail B (as the side view: +Z left)."""
    return (
        DETAIL_B_CENTER[0] + (DETAIL_B_FOCUS_MM[0] - model_z_mm) * _DBS,
        DETAIL_B_CENTER[1] + (radius_mm - DETAIL_B_FOCUS_MM[1]) * _DBS,
    )


# HeadChamfer sits right of its extension lines just above the detail circle so
# it clears OverallLength above; UnderHeadRadius sits upper-left on the arc center
# side with its leader reaching the arc over open space.
HEAD_CHAMFER_TEXT_WIDTH = 0.041
DETAIL_B_KEEP = {
    "HeadChamfer": (
        _detail_b_xy(*_BREAK_ON_OD)[0] + 0.004 + HEAD_CHAMFER_TEXT_WIDTH / 2.0,
        DETAIL_B_CENTER[1] + DETAIL_B_CROP_RADIUS + 0.0115,
    ),
    "UnderHeadRadius": (0.135, 0.077),
}
# Running shoulder upper flank, right of ShoulderDia's dimension line and callout.
FINISH_PICK = (UNDERHEAD_X - 0.040, SHOULDER_TOP_Y)
FINISH_SYMBOL = (UNDERHEAD_X - 0.030, SIDE_CENTER[1] + 0.030)
# A point on the shoulder face, clear of the Ø dimension line.
CENTERLINE_PICK = (UNDERHEAD_X - 0.025, SIDE_CENTER[1] + 0.003)
# Seat-edge break note lands on the shoulder silhouette 2.5 mm right of the seat
# corner; anchoring 24 mm right of the seat face routes the leader past
# ReliefWidth's outside arrow and above the relief/shoulder callout blocks.
SEAT_EDGE_PICK = (SEAT_X + 0.0025, SHOULDER_TOP_Y)
SEAT_EDGE_NOTE_XY = (SEAT_X + 0.024, SIDE_CENTER[1] + 0.060)
# Keep ReliefDia arrows inside the groove so the upper arrow clears Detail A's fence.
_ARROWS_INSIDE = 0  # swDimArrowsSide_e.swDimArrowsInside
ISO_NOTE_XY = (0.352, 0.200)
# Numbered note 1's upper-left corner: right of the head length's callout
# (text ends near x 0.305), under the end view (bottom near y 0.158) and
# above the title block; its widest line (~36 characters at ~2.7 mm) ends
# short of the right border (0.4191).
NOTES_XY = (0.315, 0.145)
# The sheet's numbered notes, as printed (export_features reads them).
DRAWING_NOTES = SHOULDER_LENGTH_NOTE

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame (revolve about +Z, slotted head face at Z = 0, tip at OVERALL_LENGTH;
# driver slot runs along X, width across Y, depth from Z = 0). Axial stations read
# from the tip; tip chamfer, relief lead, head break, and under-head round belong
# to their parent feature declarations.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_crank_handle_pivot_screw"
_SEAT = "dt_crank_handle_head_seat_spec"
_NOTES = "dt_crank_handle_pivot_screw_notes"
_BUILD = "build_dt_crank_handle_pivot_screw"
_FRAME = (_BUILD, "__frame__")
_SHOULDER_FINISH = surface_finish_by_key(SURFACE_FINISHES, "pivot_shoulder")
# ASME B1.1 #4-40 UNC-2A major .1061-.1112: the title block's class 2A, not
# a printed band (Machinery's Handbook, as mg_rod_clamp_joint.THREAD_MAJOR_2A).
# The spec's THREAD_MAJOR_2A_MAX_IN (.1114) is the UNR reference its relief
# floor is built from, not the acceptance band.
THREAD_MAJOR_2A_MIN_IN = 0.1061
THREAD_MAJOR_2A_MAX_IN = 0.1112


def _plane(value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": "z", "value": value}


part_metadata(
    model_sources=(_FRAME, "OVERALL_LENGTH", "SEAT_STATION", "HEAD_LENGTH"),
    precision_sources=((_SEAT, "SCREW_DRAWING_PRECISION"),),
)
# The tip, the one faced end every axial location reads from, and the head
# face, the reference overall from it (SIDE_KEEP "OverallLength").
requirement(
    "tip_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), OVERALL_LENGTH),),
    requirements=("plane",),
    fields={"plane": (_plane(OVERALL_LENGTH), (_FRAME, "OVERALL_LENGTH"))},
)
requirement(
    "head_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": (_plane(0.0), (_FRAME,)),
        "station": (OVERALL_LENGTH, ("OVERALL_LENGTH", (_SELF, "SIDE_KEEP"))),
        "station_from": ("tip_face", ((_SELF, "SIDE_KEEP"),)),
        "station_ref": (True, ("REFERENCE_DIMENSIONS",)),
    },
)
# The seat on the arm face, the thread length .38 from the tip (SIDE_KEEP
# "ThreadLength", .XX row), its edge broken .004 max (SEAT_EDGE_NOTE).
requirement(
    "seat_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), SEAT_STATION),),
    requirements=("plane", "station", "edge_break_max"),
    fields={
        "plane": (_plane(SEAT_STATION), (_FRAME, "SEAT_STATION")),
        "station": (
            limits(THREAD_LENGTH, _P["ThreadLength"], unit=UNIT),
            ("THREAD_LENGTH", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "station_nominal": (THREAD_LENGTH, ("THREAD_LENGTH",)),
        "station_from": ("tip_face", ((_SELF, "SIDE_KEEP"),)),
        "edge_break_max": (
            SEAT_EDGE_BREAK_MAX,
            ("SEAT_EDGE_BREAK_MAX", "SEAT_EDGE_NOTE", (_SELF, "SEAT_EDGE_PICK")),
        ),
        "note": (SEAT_EDGE_NOTE, ("SEAT_EDGE_NOTE", (_SELF, "SEAT_EDGE_NOTE_XY"))),
    },
)
# The under-head face, the fitted shoulder length from the seat: a
# reference, turned to suit the bonded handle plus the end play (note 1,
# SIDE_KEEP "ShoulderLength").
requirement(
    "under_head_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), HEAD_LENGTH),),
    requirements=("plane",),
    fields={
        "plane": (_plane(HEAD_LENGTH), (_FRAME, "HEAD_LENGTH")),
        "station": (SHOULDER_LENGTH, ("SHOULDER_LENGTH", (_SELF, "SIDE_KEEP"))),
        "station_from": ("seat_face", ((_SELF, "SIDE_KEEP"),)),
        "station_ref": (True, ("REFERENCE_DIMENSIONS",)),
        "station_callout": (
            SHOULDER_LENGTH_CALLOUT,
            ((_NOTES, "SHOULDER_LENGTH_CALLOUT"),),
        ),
        "note": (SHOULDER_LENGTH_NOTE, ((_NOTES, "SHOULDER_LENGTH_NOTE"),)),
        "end_play": (list(END_PLAY_RANGE), ("END_PLAY_RANGE",)),
    },
)
# The head: Ø.236 and .157 at the .XXX row (SIDE_KEEP "HeadDia",
# "HeadLength"), each clearing MHA-DT-35; its under-head edge broken
# .005 MIN X 45, the title block's edge break its cap (DETAIL_B_KEEP
# "HeadChamfer").
requirement(
    "head",
    kind="outside_cylinder",
    faces=(CylinderFace(HEAD_DIA),),
    requirements=("dia", "length", "chamfer"),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (
            limits(HEAD_DIA, _P["HeadDia"], unit=UNIT),
            ("HEAD_DIA", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (HEAD_DIA, ("HEAD_DIA",)),
        "callout": (HEAD_DIA_CALLOUT, ((_NOTES, "HEAD_DIA_CALLOUT"),)),
        "length": (
            limits(HEAD_LENGTH, _P["HeadLength"], unit=UNIT),
            ("HEAD_LENGTH", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "length_nominal": (HEAD_LENGTH, ("HEAD_LENGTH",)),
        "length_callout": (HEAD_LENGTH_CALLOUT, ((_NOTES, "HEAD_LENGTH_CALLOUT"),)),
        "chamfer": (
            list(HEAD_CHAMFER_LIMITS),
            ("HEAD_CHAMFER_LIMITS", (_SELF, "DETAIL_B_KEEP")),
        ),
        "chamfer_nominal": (HEAD_CHAMFER, ("HEAD_CHAMFER",)),
        "chamfer_callout": (HEAD_CHAMFER_CALLOUT, ((_NOTES, "HEAD_CHAMFER_CALLOUT"),)),
    },
    precision={
        "dia": _P["HeadDia"],
        "length": _P["HeadLength"],
        "chamfer": _P["HeadChamfer"],
    },
)
# The driver slot across the head: .04 wide and deep at .XX (END_KEEP
# "SlotWidth", SIDE_KEEP "SlotDepth").
requirement(
    "slot",
    kind="slot",
    faces=(
        PlanarFace((0.0, 0.0, -1.0), -SLOT_DEPTH),
        PlanarFace((0.0, -1.0, 0.0), -SLOT_WIDTH / 2.0),
        PlanarFace((0.0, 1.0, 0.0), -SLOT_WIDTH / 2.0),
    ),
    requirements=("width", "depth"),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ([1.0, 0.0, 0.0], (_FRAME,)),
        "normal": ([0.0, 0.0, 1.0], (_FRAME,)),
        "width": (
            limits(SLOT_WIDTH, _P["SlotWidth"], unit=UNIT),
            ("SLOT_WIDTH", "UNIT", (_SELF, "END_KEEP")),
        ),
        "width_nominal": (SLOT_WIDTH, ("SLOT_WIDTH",)),
        "depth": (
            limits(SLOT_DEPTH, _P["SlotDepth"], unit=UNIT),
            ("SLOT_DEPTH", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "depth_nominal": (SLOT_DEPTH, ("SLOT_DEPTH",)),
    },
    precision={"width": _P["SlotWidth"], "depth": _P["SlotDepth"]},
)
# The running shoulder: Ø.1535-.1585, the owner's fit-audit Q14 limits, a
# running fit in MHA-DT-08's bore (SHOULDER_FIT_CALLOUT), no matched fit
# (SIDE_KEEP "ShoulderDia"), Ra 63 (SURFACE_FINISHES
# "pivot_shoulder"); its under-head corner R.004 MAX (DETAIL_B_KEEP
# "UnderHeadRadius").  Its length is the fitted reference above.
requirement(
    "shoulder",
    kind="outside_cylinder",
    faces=(_SHOULDER_FINISH.face,),
    requirements=("dia", "finish_ra", "corner_radius_max"),
    fields={
        "at": ([0.0, 0.0, HEAD_LENGTH], (_FRAME, "HEAD_LENGTH")),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (
            limits(SHOULDER_DIA, _P["ShoulderDia"], SHOULDER_DIA_BAND, unit=UNIT),
            ("SHOULDER_DIA", "SHOULDER_DIA_BAND", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (SHOULDER_DIA, ("SHOULDER_DIA",)),
        "length_nominal": (SHOULDER_LENGTH, ("SHOULDER_LENGTH",)),
        "callout": (SHOULDER_FIT_CALLOUT, ((_NOTES, "SHOULDER_FIT_CALLOUT"),)),
        "finish_ra": (_SHOULDER_FINISH.roughness_um, ("SURFACE_FINISHES",)),
        "corner_radius_max": (
            UNDER_HEAD_RADIUS_MAX,
            (
                (_SEAT, "UNDER_HEAD_RADIUS_MAX"),
                (_SEAT, "UNDER_HEAD_RADIUS_TOL_TYPE"),
                (_SELF, "DETAIL_B_KEEP"),
            ),
        ),
        "corner_callout": (
            UNDER_HEAD_RADIUS_CALLOUT,
            ((_NOTES, "UNDER_HEAD_RADIUS_CALLOUT"),),
        ),
    },
    precision={
        "dia": _P["ShoulderDia"],
        "finish_ra": 1,
        "corner_radius_max": _P["UnderHeadRadius"],
    },
)
# The #4-40 thread from the seat to the tip, die-cut (CENTRE OK at the tip:
# THREAD_NOTE), its start chamfered .015 MAX X 45 (SIDE_KEEP "TipChamfer").
requirement(
    "thread",
    kind="outside_cylinder",
    faces=(CylinderFace(THREAD_MODEL_DIA),),
    requirements=("dia", "thread", "tip_chamfer_max"),
    fields={
        "at": ([0.0, 0.0, SEAT_STATION], (_FRAME, "SEAT_STATION")),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (
            [THREAD_MAJOR_2A_MIN_IN * 25.4, THREAD_MAJOR_2A_MAX_IN * 25.4],
            ((_SELF, "THREAD_MAJOR_2A_MIN_IN"), (_SELF, "THREAD_MAJOR_2A_MAX_IN")),
        ),
        "nominal_dia": (THREAD_MODEL_DIA, ("THREAD_MODEL_DIA",)),
        "length_nominal": (THREAD_LENGTH, ("THREAD_LENGTH",)),
        "thread": (THREAD_CALLOUT, ("THREAD_CALLOUT", "THREAD_SIZE")),
        "callout": (THREAD_NOTE, ((_NOTES, "THREAD_NOTE"),)),
        "tip_chamfer_max": (
            TIP_CHAMFER,
            ("TIP_CHAMFER", "TIP_CHAMFER_TOL_TYPE", (_SELF, "SIDE_KEEP")),
        ),
        "tip_chamfer_callout": (TIP_CHAMFER_CALLOUT, ("TIP_CHAMFER_CALLOUT",)),
    },
    precision={"dia": 4, "tip_chamfer_max": _P["TipChamfer"]},
)
# The thread relief against the seat: Ø.070 at the .XXX row, under the
# thread root (SIDE_KEEP "ReliefDia"), .09 wide at .XX (SIDE_KEEP
# "ReliefWidth"), led up into the seat .012 X 45 (DETAIL_KEEP "ReliefLead").
requirement(
    "relief",
    kind="groove",
    faces=(CylinderFace(RELIEF_DIA),),
    requirements=("dia", "width", "lead"),
    fields={
        "at": ([0.0, 0.0, SEAT_STATION], (_FRAME, "SEAT_STATION")),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (
            limits(RELIEF_DIA, _P["ReliefDia"], unit=UNIT),
            ("RELIEF_DIA", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "dia_nominal": (RELIEF_DIA, ("RELIEF_DIA",)),
        "callout": (RELIEF_CALLOUT, ("RELIEF_CALLOUT",)),
        "width": (
            limits(RELIEF_WIDTH, _P["ReliefWidth"], unit=UNIT),
            ("RELIEF_WIDTH", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "width_nominal": (RELIEF_WIDTH, ("RELIEF_WIDTH",)),
        "lead": (
            limits(RELIEF_LEAD, _P["ReliefLead"], unit=UNIT),
            ("RELIEF_LEAD", "UNIT", (_SELF, "DETAIL_KEEP")),
        ),
        "lead_nominal": (RELIEF_LEAD, ("RELIEF_LEAD",)),
        "lead_callout": (RELIEF_LEAD_CALLOUT, ((_NOTES, "RELIEF_LEAD_CALLOUT"),)),
    },
    precision={
        "dia": _P["ReliefDia"],
        "width": _P["ReliefWidth"],
        "lead": _P["ReliefLead"],
    },
)


def _set_relief_arrows_inside(adapter: Any, annotations: list[Any]) -> None:
    matches = [a for a in annotations if dimension_name(adapter, a) == "ReliefDia"]
    if len(matches) != 1:
        raise RuntimeError("expected one MHA-DT-32 ReliefDia dimension")
    annotation = _early_bound(matches[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    display.ArrowSide = _ARROWS_INSIDE
    if int(display.ArrowSide) != _ARROWS_INSIDE:
        raise RuntimeError("MHA-DT-32 ReliefDia did not keep its arrows inside")


def _dress_head_seat(adapter: Any, annotations: list[Any]) -> None:
    """Prove detail B's imports print the model's head seat (#1757): the
    under-head radius as a radial R.004 MAX, its leader reaching the arc
    through an arc extension (its text stands on the round's centre side,
    off the arc's span), and the head break as its single MIN limit, the
    title block's edge break its native upper deviation."""
    by_name = {dimension_name(adapter, a): a for a in annotations}
    for name in ("UnderHeadRadius", "HeadChamfer"):
        if name not in by_name:
            raise RuntimeError(f"MHA-DT-32 detail B lacks its {name} dimension")
    radius = _early_bound(
        _early_bound(by_name["UnderHeadRadius"], "IAnnotation").GetSpecificAnnotation(),
        "IDisplayDimension",
    )
    if bool(radius.Diametric) or int(radius.Type2) != 5:  # swRadialDimension
        raise RuntimeError(
            "MHA-DT-32 UnderHeadRadius imported as a non-radial dimension"
        )
    dimension = _early_bound(radius.GetDimension2(0), "IDimension")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    lower, upper = deviations(UNDER_HEAD_RADIUS_BAND)
    if (
        not math.isclose(
            float(dimension.SystemValue), UNDER_HEAD_RADIUS_MAX / 1000.0, abs_tol=1e-9
        )
        or int(tolerance.Type) != UNDER_HEAD_RADIUS_TOL_TYPE
        or not math.isclose(
            float(tolerance.GetMinValue()), lower / 1000.0, abs_tol=1e-12
        )
        or not math.isclose(
            float(tolerance.GetMaxValue()), upper / 1000.0, abs_tol=1e-12
        )
        or bool(dimension.IsReference())
    ):
        raise RuntimeError("MHA-DT-32 UnderHeadRadius lost its model MAX limit")
    radius.ArcExtensionLineOrOppositeSide = True
    if not bool(radius.ArcExtensionLineOrOppositeSide):
        raise RuntimeError("MHA-DT-32 UnderHeadRadius refused its arc extension")
    chamfer = _early_bound(
        _early_bound(by_name["HeadChamfer"], "IAnnotation").GetSpecificAnnotation(),
        "IDisplayDimension",
    )
    dimension = _early_bound(chamfer.GetDimension2(0), "IDimension")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    nominal = float(dimension.SystemValue) * 1000.0
    if (
        not math.isclose(nominal, HEAD_CHAMFER, abs_tol=1e-6)
        or int(tolerance.Type) != 0  # swTolNONE: .XXX title-block row governs
        or bool(dimension.IsReference())
    ):
        raise RuntimeError(
            f"MHA-DT-32 HeadChamfer lost its bare .XXX model nominal: {nominal}"
        )


@dataclass(frozen=True)
class SideDetail:
    """One native circular detail of the side view, at sheet coordinates."""

    letter: str
    scale: tuple[int, int]
    focus_mm: tuple[float, float]  # (model station z, radius)
    radius_mm: float
    center: tuple[float, float]
    label_xy: tuple[float, float]
    letter_xy: tuple[float, float]


DETAILS = (
    SideDetail(
        DETAIL_LETTER,
        DETAIL_SCALE,
        DETAIL_FOCUS_MM,
        DETAIL_RADIUS_MM,
        DETAIL_CENTER,
        DETAIL_LABEL_XY,
        DETAIL_LETTER_XY,
    ),
    SideDetail(
        DETAIL_B_LETTER,
        DETAIL_B_SCALE,
        DETAIL_B_FOCUS_MM,
        DETAIL_B_RADIUS_MM,
        DETAIL_B_CENTER,
        DETAIL_B_LABEL_XY,
        DETAIL_B_LETTER_XY,
    ),
)


@_telemetry.traced("crank_handle_pivot_screw.side_detail")
def _side_detail(adapter: Any, side: Any, spec: SideDetail) -> Any:
    """Native detail of the side view (draw_dt_crank_handle._ferrule_seat_detail):
    fence, scale, outline, label and letter each read back."""
    name = f"detail {spec.letter}"
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    parent = _early_bound(side, "IView")
    if not drawing.ActivateView(view_name(adapter, side)):
        raise RuntimeError(f"failed to activate {name}'s parent side view")
    draw.ClearSelection2(True)
    # The profile lies on the Right plane: model (x, y, z) = (0, radius, station).
    center = model_point_in_view(
        adapter,
        side,
        (0.0, spec.focus_mm[1] / 1000.0, spec.focus_mm[0] / 1000.0),
        label=f"{name} fence centre",
    )
    sheet_xy = [center[:2], (center[0] + spec.radius_mm * _S / 1000.0, center[1])]
    sketch = _early_bound(parent.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in sheet_xy:
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    # Use AddToDB so the detail circle does not snap to nearby profile edges;
    # read back the fence coordinates to verify placement.
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        fence = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if fence is None:
        raise RuntimeError(f"failed to create {name}'s fence")
    arc = _early_bound(fence, "ISketchArc")
    placed = _early_bound(arc.GetCenterPoint2(), "ISketchPoint")
    placed_centre = [float(adapter._get_attr_or_call(placed, axis)) for axis in "XY"]
    if math.dist(placed_centre, points[0][:2]) > 1e-9 or not math.isclose(
        float(arc.GetRadius()), math.dist(points[0][:2], points[1][:2]), abs_tol=1e-9
    ):
        raise RuntimeError(f"{name}'s fence moved from where it was placed")
    draw.ClearSelection2(True)
    if not _early_bound(fence, "ISketchSegment").Select4(False, None):
        raise RuntimeError(f"failed to select {name}'s fence")
    detail = drawing.CreateDetailViewAt4(
        *spec.center,
        0.0,
        0,  # swDetViewSTANDARD
        *spec.scale,
        spec.letter,
        1,  # swDetCircleCIRCLE
        True,
        False,
        False,
        5,
    )
    if detail is None:
        raise RuntimeError(f"CreateDetailViewAt4 returned no {name}")
    detail = _early_bound(detail, "IView")
    detail.ScaleRatio = double_array([float(value) for value in spec.scale])
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    ratio = tuple(float(value) for value in detail.ScaleRatio)
    if len(ratio) != 2 or not math.isclose(
        ratio[0] / ratio[1], spec.scale[0] / spec.scale[1]
    ):
        raise RuntimeError(f"{name} scale {ratio!r}, expected {spec.scale!r}")
    outline = tuple(float(value) for value in detail.GetOutline())
    position = tuple(float(value) for value in detail.Position)
    if len(outline) != 4 or len(position) != 2:
        raise RuntimeError(f"{name} has invalid bounds")
    span = 2.0 * spec.radius_mm * spec.scale[0] / spec.scale[1] / 1000.0
    _telemetry.info(
        f"{name} outline {outline[2] - outline[0]:.5f} x "
        f"{outline[3] - outline[1]:.5f} m (fence {span:.5f})"
    )
    if min(outline[2] - outline[0], outline[3] - outline[1]) < 0.95 * span:
        raise RuntimeError(f"{name} is smaller than its fence: {outline}")
    target = [
        position[axis] + spec.center[axis] - (outline[axis] + outline[axis + 2]) / 2.0
        for axis in range(2)
    ]
    if not detail.SetViewPosition(double_array(target), False):
        raise RuntimeError(f"failed to position {name}")
    draw.EditRebuild3()
    notes = tuple(_read_member(detail, "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native {name} label, found {len(notes)}")
    note = _early_bound(notes[0], "INote")
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    label_xyz = (*spec.label_xy, 0.0)
    if not annotation.SetPosition2(*label_xyz):
        raise RuntimeError(f"failed to position {name}'s label")
    draw.EditRebuild3()
    actual = tuple(float(value) for value in _read_member(annotation, "GetPosition"))
    if math.dist(actual, label_xyz) > 1e-8:
        raise RuntimeError(f"{name}'s label position did not persist: {actual}")
    circles = [
        _early_bound(raw, "IDetailCircle")
        for raw in (_read_member(parent, "GetDetailCircles") or ())
    ]
    mine = [circle for circle in circles if str(circle.GetLabel()) == spec.letter]
    if len(mine) != 1:
        raise RuntimeError(
            f"expected one {name} circle on the side view, found "
            f"{[str(circle.GetLabel()) for circle in circles]}"
        )
    mine[0].SetLabelPosition(*spec.letter_xy)
    draw.EditRebuild3()
    letter = tuple(float(value) for value in mine[0].GetLabelPosition())
    if len(letter) != 2 or math.dist(letter, spec.letter_xy) > 1e-8:
        raise RuntimeError(f"{name}'s letter did not persist: {letter}")
    return detail


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open crank-handle-pivot-screw source", adapter.open_model(str(SOURCE)))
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
            0: "Crank Handle Pivot Screw Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: f"crank handle pivot; slotted shoulder screw; {THREAD_SIZE}; steel",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    side = place_view(adapter, str(SOURCE), "*Right", *SIDE_CENTER, scale=VIEW_SCALE)
    end = place_view(adapter, str(SOURCE), "*Back", *END_CENTER, scale=VIEW_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    for view in (side, end, iso):
        set_hidden_lines_removed(adapter, view)

    # Import both details before the side view: SolidWorks skips dimensions already
    # on the sheet, and a detail imports nothing after its parent has already
    # imported and deleted those dims. Each detail keeps its own dim and deletes
    # the rest so the side view reclaims everything else.
    detail, seat_detail = (_side_detail(adapter, side, spec) for spec in DETAILS)
    set_hidden_lines_removed(adapter, detail)
    set_hidden_lines_removed(adapter, seat_detail)
    # The under-head round's tangent edges would draw a second line beside
    # the under-head face and the shoulder (draw_dt_crank_handle).
    for view, label in ((side, "side view"), (seat_detail, "detail B")):
        view.SetDisplayTangentEdges2(0)
        if int(view.GetDisplayTangentEdges2()) != 0:
            raise RuntimeError(f"failed to hide MHA-DT-32 {label} tangent edges")
        view.UpdateViewDisplayGeometry()
    detail_annotations = curate_view_dimensions(
        adapter,
        detail,
        keep=DETAIL_KEEP,
        view_label="relief lead detail",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    seat_annotations = curate_view_dimensions(
        adapter,
        seat_detail,
        keep=DETAIL_B_KEEP,
        view_label="head seat detail",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    side_annotations = curate_view_dimensions(
        adapter,
        side,
        keep=SIDE_KEEP,
        view_label="side",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    end_annotations = curate_view_dimensions(
        adapter,
        end,
        keep=END_KEEP,
        view_label="head-end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [
        *side_annotations,
        *end_annotations,
        *detail_annotations,
        *seat_annotations,
    ]
    set_dimension_callouts(
        adapter, annotations, {"ReliefDia": RELIEF_CALLOUT}, location="below"
    )
    set_dimension_callouts(
        adapter,
        annotations,
        {
            "TipChamfer": TIP_CHAMFER_CALLOUT,
            "ShoulderLength": SHOULDER_LENGTH_CALLOUT,
            "ShoulderDia": SHOULDER_FIT_CALLOUT,
            "HeadDia": HEAD_DIA_CALLOUT,
            "HeadLength": HEAD_LENGTH_CALLOUT,
            "ReliefLead": RELIEF_LEAD_CALLOUT,
            "UnderHeadRadius": UNDER_HEAD_RADIUS_CALLOUT,
            "HeadChamfer": HEAD_CHAMFER_CALLOUT,
        },
        location="below",
    )
    offset_dimension_text(adapter, side_annotations, {"ReliefDia": RELIEF_DIA_TEXT_XY})
    _set_relief_arrows_inside(adapter, side_annotations)
    _dress_head_seat(adapter, seat_annotations)
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    for name in sorted(REFERENCE_DIMENSIONS):
        matches = [
            annotation
            for annotation in annotations
            if dimension_name(adapter, annotation) == name
        ]
        if len(matches) != 1:
            raise RuntimeError(f"expected one MHA-DT-32 {name} reference dimension")
        set_reference_dimension(adapter, matches[0], label=f"MHA-DT-32 {name}")

    if not auto_center_marks(adapter, end, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to MHA-DT-32 head-end view")
    add_view_centerline(
        adapter,
        side,
        face_xy=CENTERLINE_PICK,
        label="MHA-DT-32 turning axis",
    )
    add_attached_note(
        adapter,
        side,
        text=THREAD_NOTE,
        entity_xy=THREAD_PICK,
        note_xy=THREAD_NOTE_XY,
        label="MHA-DT-32 thread callout",
        entity_type="SILHOUETTE",
    )
    add_attached_note(
        adapter,
        side,
        text=SEAT_EDGE_NOTE,
        entity_xy=SEAT_EDGE_PICK,
        note_xy=SEAT_EDGE_NOTE_XY,
        label="MHA-DT-32 seat edge break",
        entity_type="SILHOUETTE",
    )
    add_surface_finish(
        adapter,
        side,
        edge_xy=FINISH_PICK,
        symbol_xy=FINISH_SYMBOL,
        control=surface_finish_by_key(SURFACE_FINISHES, "pivot_shoulder"),
        label="MHA-DT-32 pivot-shoulder finish",
        entity_type="SILHOUETTE",
        char_height=0.0025,
    )
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    if add_note(adapter, SHOULDER_LENGTH_NOTE, *NOTES_XY) is None:
        raise RuntimeError("failed to add the pivot screw's numbered note")

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Crank Handle Pivot Screw Manufacturing Drawing",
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

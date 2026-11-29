r"""Create the curated manufacturing drawing for through hub MHA-DT-31."""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    dimension_name,
    place_view,
)

from _check import check
from _com import _early_bound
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
    set_arc_endpoints_to_center,
    set_dimension_callouts,
    set_reference_dimension,
    set_reference_dimensions,
)
from _drawing_edge_dimensions import add_edge_dimension, assert_dimension_measures
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_leaders import dimension_segments
from _drawing_leader_notes import add_attached_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _hole_spec import blind_cut_dia_mm, drill_process
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _session import run_build
import _telemetry
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import drilled_limits, limits
from _fit_deviations import deviations
from dt_crank_arm_hub_seat_spec import (
    ARM_SEAT_CHAMFER_LIMITS,
    HUB_DRAWING_DIMENSIONS,
    HUB_DRAWING_PRECISION_BY_NAME,
    SHOULDER_ROOT_R_BAND,
    SHOULDER_ROOT_R_MAX,
    SHOULDER_ROOT_TOL_TYPE,
)
from dt_crank_arm_spec import SEAM_BOND_CLEARANCE_MM
from dt_crank_hub_geometry import (
    HUB_BARREL_LENGTH,
    HUB_LENGTH_BAND,
    HUB_SEAT_DIA,
    RELIEF_DIA,
    RELIEF_LENGTH,
    SEAT_SLIP_CLEARANCE,
    SHAFT_CLEARANCE_MAX,
    SHAFT_CLEARANCE_MIN,
    UNIT,
)
from dt_crank_hub_notes import (
    BORE_CALLOUT,
    CROSS_HOLE_CALLOUT,
    CROSS_HOLE_NOTE,
    HUB_LENGTH_CALLOUT,
    SEAM_CALLOUT,
    SEAT_CALLOUT,
    SEAT_LENGTH_CALLOUT,
    SEAT_LENGTH_MATCH_BAND,
    SEAT_LENGTH_NOTE,
    SHEET_NOTES,
    SHOULDER_ROOT_CALLOUT,
)
from dt_crank_hub_spec import (
    AXIAL_PIN_DIA,
    AXIAL_PIN_RADIUS_FROM_AXIS,
    HUB_BARREL_DIA,
    HUB_BORE_DIA,
    HUB_LENGTH,
    HUB_SEAT_LENGTH,
    REFERENCE_DIMENSIONS,
    RELIEF_STATION,
    SEAM_DEPTH,
    SERVICE_PIN_HOLE_SPEC,
    SERVICE_PIN_STATION,
)


MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_crank_hub"]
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

SHEET_SCALE = (2.0, 1.0)
VIEW_SCALE = (2, 1)
_S = VIEW_SCALE[0] / 1000.0  # sheet metres per model millimetre
# Turned part, laid as it sits in the lathe (drawing-guidelines.md rule 11 (turned parts read like the lathe)): the *Right view
# rotated a quarter turn so the axis is horizontal, inboard end on the left
# and the faced outboard end on the right.  +90 degrees sends model +Y to
# paper-left and model +Z (the six-o'clock MHA-DT-VN-59 seam) to paper-down.  The
# outboard end view is the *Bottom orientation turned half a turn, which is
# exactly the third-angle RIGHT view of that profile: it sits on the profile's
# axis to its right, with the seam at six o'clock as the notes call it.
SIDE_VIEW_ANGLE = math.pi / 2.0
END_VIEW_ANGLE = math.pi
SIDE_CENTER = (0.200, 0.160)
END_CENTER = (0.295, SIDE_CENTER[1])
# 4 mm higher than farm run 20261101T035809796Z, with its label: the
# four-line pin-proud block stacks up from its dimension line and its value
# overlapped the label by 0.49 mm.
ISO_CENTER = (0.380, 0.232)


def _sheet_x(station_mm: float) -> float:
    """Sheet X of a model-Y station (0 = outboard face) on the side view."""
    return SIDE_CENTER[0] - (station_mm - HUB_LENGTH / 2.0) * _S


def _sheet_y(z_mm: float) -> float:
    """Sheet Y of a model-Z offset from the axis on the side view (+Z down)."""
    return SIDE_CENTER[1] - z_mm * _S


OUTBOARD_X = _sheet_x(0.0)
SHOULDER_X = _sheet_x(HUB_SEAT_LENGTH)
INBOARD_X = _sheet_x(HUB_LENGTH)
RELIEF_X = _sheet_x(RELIEF_STATION)
SEAM_END_X = _sheet_x(SEAM_DEPTH)
SEAT_BOTTOM = _sheet_y(AXIAL_PIN_RADIUS_FROM_AXIS)
SEAT_TOP = _sheet_y(-HUB_SEAT_DIA / 2.0)
SEAT_BOTTOM_ROOT = _sheet_y(HUB_SEAT_DIA / 2.0)
SERVICE_PIN_CENTER = (_sheet_x(SERVICE_PIN_STATION), SIDE_CENTER[1])
SERVICE_PIN_DIA = blind_cut_dia_mm(SERVICE_PIN_HOLE_SPEC)
SERVICE_PIN_TOP_RIM = (
    SERVICE_PIN_CENTER[0],
    SERVICE_PIN_CENTER[1] + SERVICE_PIN_DIA / 2.0 * _S,
)
BARREL_TOP = _sheet_y(-HUB_BARREL_DIA / 2.0)
BARREL_BOTTOM = _sheet_y(HUB_BARREL_DIA / 2.0)
# Pick the barrel's cylindrical face between the rear relief and the MHA-DT-09
# cross-hole, above the axis.  The through hole is seen end-on here, so a pick
# inside its circle sees no face (run 20260923T023246758Z-97bfca38).
BARREL_FACE_PICK = ((RELIEF_X + SERVICE_PIN_CENTER[0]) / 2.0, SIDE_CENTER[1] + 0.015)
# Every size and callout sits outside the silhouettes.
# - Lengths: the MHA-DT-09 station from the faced outboard end (the
#   machinist's baseline; its ligament to the shoulder is drawing-guidelines.md
#   rule 17 (walls and webs)) and the relief from the rear face on
#   rows below the profile; the toleranced overall, front face to rear
#   face, on the row below them.  The barrel is the remainder, not printed.
#   The banded lengths print their value and band only (rule 7: a reason on
#   an overall or plain length is narration).  The seat length is a plain
#   reference: its value prints right of the outboard end, short of the end
#   view.  The
#   seat and station row stands above the relief's: the overall's stacked
#   +/- band reached the shared row's extension lines (farm run
#   20261031T205208603Z).  The overall's text stands clear under the
#   relief's dimension line, which read into it (machinist review, farm run
#   20261031T233549214Z).
# - Relief and barrel diameters: left of the inboard end, the relief nearer.
#   Seat diameter: between the profile and the end view, its value and
#   light-press callout above.
# - Cross-hole callout: above the barrel, its leader rising almost straight
#   from the hole's top rim, clear of the barrel diameter's extension lines.
#   It flags numbered note 1, which states the matched taper ream and its
#   acceptance; the note block stands bottom left, under the side view and
#   left of the title block.
# - Bore callout: right of the end view, its leader entering the bore from the
#   right, clear of the six-o'clock seam; the seam callout below the end view.
_ROW_Y = (0.120, 0.090)
_STATION_ROW_Y = _ROW_Y[0] + 0.006
END_KEEP = {
    "BoreDia": (END_CENTER[0] + 0.070, END_CENTER[1] - 0.020),
}
# The seat length is a reference (the seat length is the arm's thickness as
# made; owner ruling 2026-11-01 on the r9 review) flagged to numbered note 2,
# so nothing chains through it: the cross-hole station prints from the faced
# outboard end.  The seam depth prints in the seam callout (rule 26), so its
# native side-view dimension is a reference too.
REFERENCE_LENGTHS = ("SeatLength", "SeamDepth")
# The hub's half of the seam is the arc bulging from the seat edge toward the
# bore; the callout attaches 45 degrees up its right flank.
SEAM_CENTER = (END_CENTER[0], END_CENTER[1] - AXIAL_PIN_RADIUS_FROM_AXIS * _S)
SEAM_EDGE_PICK = (
    SEAM_CENTER[0] + AXIAL_PIN_DIA / 2.0 * _S * math.cos(math.pi / 4.0),
    SEAM_CENTER[1] + AXIAL_PIN_DIA / 2.0 * _S * math.sin(math.pi / 4.0),
)
# Below the end view with its LEFT end just right of the seam, so the leader
# drops almost straight to it; a block centred under the view attached at its
# far end and crossed both its own text and the bore leader (run a2e1cd67).
SEAM_CALLOUT_XY = (0.303, 0.105)
# The seam's radial station: a vertical dimension from the bore's axis to the
# seam's centre (rule 10: from a real feature; rule 26: a location is a
# dimension), picked on the bore 135 degrees round, clear of the centre mark
# and of the bore callout's leader entering from the right, and on the seam
# arc where its callout attaches.  The text stands left of the end view,
# right of the seat diameter's dimension line (OUTBOARD_X + 0.020).
BORE_EDGE_PICK = (
    END_CENTER[0] - HUB_BORE_DIA / 2.0 * _S * math.cos(math.pi / 4.0),
    END_CENTER[1] + HUB_BORE_DIA / 2.0 * _S * math.sin(math.pi / 4.0),
)
SEAM_STATION_TEXT_XY = (0.262, (END_CENTER[1] + SEAM_CENTER[1]) / 2.0)
# The inch sheet's two places (swUnitsLinearDecimalPlaces, the document
# default new_project_drawing sets): the seam station is a .XX location.
SEAM_STATION_PLACES = 2
SIDE_KEEP = {
    # Right of the seat diameter's dimension line (OUTBOARD_X + 0.020), which
    # crossed its text there (farm run 20261101T074739942Z), so none of it
    # sits under the line's lower arrow (Opus review at 7fe9d97bd), and short
    # of the end view.
    "SeatLength": (OUTBOARD_X + 0.034, _STATION_ROW_Y),
    # The station from the faced outboard end, on its own row under the seat
    # length's (farm run 20261101T234626714Z: .53 sat on that dimension line
    # at 0.113) (machinist review of the inch sheet: no chain through the
    # shoulder).
    "ServicePinStation": ((OUTBOARD_X + SERVICE_PIN_CENTER[0]) / 2.0, 0.104),
    # The seam's depth from the faced outboard end, level with the notch the
    # seam cuts in the seat's bottom edge.  A reference: the seam callout
    # carries the depth (rule 26).  "(.17)" is wider than its 8.6-mm span and
    # sat struck by both extension lines (round-2 review, 2 of 3 runs), so it
    # prints right of the outboard end, the dimension line running out to it,
    # short of the seat diameter's dimension line (OUTBOARD_X + 0.020).
    "SeamDepth": (OUTBOARD_X + 0.010, SEAT_BOTTOM - 0.007),
    # The toleranced .990 and its two-line stack callout filled the span
    # between its extension lines and sat on its own dimension line
    # (machinist review of the inch sheet, r2): they print right of the
    # outboard face instead, the dimension line running out to them, clear
    # of the seam callout.
    "HubLength": (OUTBOARD_X + 0.032, _ROW_Y[1]),
    # Its text prints outside the span, left of the rear face, the dimension
    # line running out to it.
    "ReliefLength": (INBOARD_X - 0.030, _ROW_Y[0]),
    "ReliefDia": (INBOARD_X - 0.012, SIDE_CENTER[1]),
    "BarrelDia": (INBOARD_X - 0.034, SIDE_CENTER[1]),
    "SeatDia": (OUTBOARD_X + 0.020, 0.225),
    # The shoulder root's R.004 MAX: above the seat, right of the shoulder,
    # its leader dropping to the root's arc; its two-line callout stands
    # clear of the barrel, short of the seat diameter's dimension line
    # (OUTBOARD_X + 0.020) and right of the cross-hole callout's leader.
    "ShoulderR": (SHOULDER_X + 0.012, 0.206),
}
HOLE_CALLOUT_XY = (0.150, 0.222)
ISO_NOTE_XY = (0.345, 0.195)
# The isometric is drawn at the sheet's 2:1, so its label states no scale
# (rule 9: a view prints its scale only where it differs; integration proof
# 20261109T105251629Z, 3 of 3 runs).  The part's "Isometric View Note"
# property still reads SCALE 2:1: dt_crank_hub_spec is in every crank part's
# closure, so the sheet prints its own label rather than re-key them.
ISO_NOTE = "ISOMETRIC VIEW"
# The numbered notes' top-left corner: under the overall's row (y 0.090) and
# left of the title block (x 0.216).
NOTES_XY = (0.020, 0.062)
DIMENSION_CALLOUTS = {
    "BoreDia": BORE_CALLOUT,
    "SeatDia": SEAT_CALLOUT,
    "SeatLength": SEAT_LENGTH_CALLOUT,
    "HubLength": HUB_LENGTH_CALLOUT,
    "ShoulderR": SHOULDER_ROOT_CALLOUT,
}

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_dt_crank_hub: one revolve about model +Y, the faced outboard (front)
# face at y = 0, +Y inboard to the rear face at y = HUB_LENGTH; the seam at
# +Z; the MHA-DT-09 pilot radial along X). The seat is a REF turned to the
# measured MHA-DT-06 bore for the stated interference, its length the arm's
# measured thickness +.000/-.002 (note 2); the barrel, relief and their
# lengths take the title block's .XX row; the overall its +.004/-.010; the
# bore the 3/8 drill's DRILLED HOLES row (D27); the #14 pilot the same row,
# stationed .XX from the front face and taper-reamed at assembly (note 1); the seam is
# match-reamed at assembly, never by the part's traveler. The declarations
# print nothing.
DRAWING_NOTES = SHEET_NOTES
_P = HUB_DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_crank_hub"
_GEOM = "dt_crank_hub_geometry"
_NOTES = "dt_crank_hub_notes"
_SEAT = "dt_crank_arm_hub_seat_spec"
# The printed one-sided match on the arm's measured thickness, (low, high) mm
# from that thickness.
_SEAT_MATCH = [
    round(float(text) * 25.4, 6) for text in reversed(SEAT_LENGTH_MATCH_BAND.split("/"))
]
part_metadata(
    model_sources=(
        (_GEOM, "HUB_LENGTH"),
        (_GEOM, "HUB_SEAT_DIA"),
        (_GEOM, "HUB_SEAT_LENGTH"),
        (_GEOM, "HUB_BARREL_DIA"),
        (_GEOM, "RELIEF_DIA"),
        (_GEOM, "HUB_BORE_DIA"),
    ),
    precision_sources=(
        "DRAWING_PRECISION",
        "DRAWING_PRECISION_BY_NAME",
        (_SEAT, "HUB_DRAWING_PRECISION_BY_NAME"),
    ),
)
requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "y", "value": 0.0}, ("__frame__",)),
        "outward": ([0.0, -1.0, 0.0], ("__frame__",)),
    },
)
requirement(
    "rear_face",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), HUB_LENGTH),),
    requirements=("length",),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": HUB_LENGTH},
            ((_GEOM, "HUB_LENGTH"),),
        ),
        "outward": ([0.0, 1.0, 0.0], ((_GEOM, "HUB_LENGTH"),)),
        "length": (
            limits(HUB_LENGTH, _P["HubLength"], HUB_LENGTH_BAND, unit=UNIT),
            ((_GEOM, "HUB_LENGTH"), (_GEOM, "HUB_LENGTH_BAND"), (_SELF, "SIDE_KEEP")),
        ),
        "length_nominal": (HUB_LENGTH, ((_GEOM, "HUB_LENGTH"),)),
        "length_from": ("front_face", ((_SELF, "SIDE_KEEP"),)),
        "callout": (HUB_LENGTH_CALLOUT, ((_NOTES, "HUB_LENGTH_CALLOUT"),)),
    },
    precision={"length": _P["HubLength"]},
)
# The arm shoulder: the seat's inboard end, where the barrel steps up.  Its
# root corner prints R.004 MAX, the corner the HSS sharp-nose tool leaves,
# which MHA-DT-06's inboard mouth chamfer clears (owner audit 2026-11-29).
requirement(
    "shoulder",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), -HUB_SEAT_LENGTH),),
    requirements=("station_match", "corner_radius_max"),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": HUB_SEAT_LENGTH},
            ((_GEOM, "HUB_SEAT_LENGTH"),),
        ),
        "outward": ([0.0, -1.0, 0.0], ((_GEOM, "HUB_SEAT_LENGTH"),)),
        "station_nominal": (HUB_SEAT_LENGTH, ((_GEOM, "HUB_SEAT_LENGTH"),)),
        "station_from": ("front_face", ((_SELF, "SIDE_KEEP"),)),
        "station_match": (
            _SEAT_MATCH,
            ((_NOTES, "SEAT_LENGTH_MATCH_BAND"), (_NOTES, "SEAT_LENGTH_NOTE")),
        ),
        "station_mate": (
            "MHA-DT-06 CRANK ARM THICKNESS",
            ((_NOTES, "SEAT_LENGTH_NOTE"),),
        ),
        "callout": (SEAT_LENGTH_CALLOUT, ((_NOTES, "SEAT_LENGTH_CALLOUT"),)),
        "note": (SEAT_LENGTH_NOTE, ((_NOTES, "SEAT_LENGTH_NOTE"),)),
        "corner_radius_max": (
            SHOULDER_ROOT_R_MAX,
            ((_SEAT, "SHOULDER_ROOT_R_MAX"), (_SELF, "SIDE_KEEP")),
        ),
        "corner_callout": (
            SHOULDER_ROOT_CALLOUT,
            ((_NOTES, "SHOULDER_ROOT_CALLOUT"),),
        ),
        "corner_mate_chamfer_min": (
            ARM_SEAT_CHAMFER_LIMITS[0],
            ((_SEAT, "ARM_SEAT_CHAMFER_LIMITS"),),
        ),
    },
    precision={"corner_radius_max": _P["ShoulderR"]},
)
requirement(
    "seat",
    kind="outside_cylinder",
    faces=(CylinderFace(HUB_SEAT_DIA),),
    requirements=("dia_ref", "diametral_clearance"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 1.0, 0.0], ("__frame__",)),
        "dia_ref": (
            HUB_SEAT_DIA,
            ((_GEOM, "HUB_SEAT_DIA"), "REFERENCE_DIMENSIONS", (_SELF, "SIDE_KEEP")),
        ),
        # The bonded slip fit's design clearance (fit audit question 21): the
        # traveler turns the seat until the arm slides on by hand.
        "diametral_clearance": (
            list(SEAT_SLIP_CLEARANCE),
            ((_GEOM, "SEAT_SLIP_CLEARANCE"), (_NOTES, "SEAT_CALLOUT")),
        ),
        "mate": ("MHA-DT-06 CRANK ARM BORE", ((_NOTES, "SEAT_CALLOUT"),)),
        "length_nominal": (HUB_SEAT_LENGTH, ((_GEOM, "HUB_SEAT_LENGTH"),)),
        "callout": (SEAT_CALLOUT, ((_NOTES, "SEAT_CALLOUT"),)),
    },
)
requirement(
    "barrel",
    kind="outside_cylinder",
    faces=(CylinderFace(HUB_BARREL_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, HUB_SEAT_LENGTH, 0.0], ((_GEOM, "HUB_SEAT_LENGTH"),)),
        "axis": ([0.0, 1.0, 0.0], ("__frame__",)),
        "dia": (
            limits(HUB_BARREL_DIA, _P["BarrelDia"], unit=UNIT),
            ((_GEOM, "HUB_BARREL_DIA"), (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (HUB_BARREL_DIA, ((_GEOM, "HUB_BARREL_DIA"),)),
        "length_nominal": (HUB_BARREL_LENGTH, ((_GEOM, "HUB_BARREL_LENGTH"),)),
    },
    precision={"dia": _P["BarrelDia"]},
)
requirement(
    "relief",
    kind="outside_cylinder",
    faces=(CylinderFace(RELIEF_DIA),),
    requirements=("dia", "length"),
    fields={
        "at": ([0.0, RELIEF_STATION, 0.0], ((_GEOM, "RELIEF_STATION"),)),
        "axis": ([0.0, 1.0, 0.0], ("__frame__",)),
        "dia": (
            limits(RELIEF_DIA, _P["ReliefDia"], unit=UNIT),
            ((_GEOM, "RELIEF_DIA"), (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (RELIEF_DIA, ((_GEOM, "RELIEF_DIA"),)),
        # Printed back from the rear face (SIDE_KEEP "ReliefLength").
        "length": (
            limits(RELIEF_LENGTH, _P["ReliefLength"], unit=UNIT),
            ((_GEOM, "RELIEF_LENGTH"), (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "length_nominal": (RELIEF_LENGTH, ((_GEOM, "RELIEF_LENGTH"),)),
        "length_end": ("rear_face", ((_SELF, "SIDE_KEEP"),)),
    },
    precision={"dia": _P["ReliefDia"], "length": _P["ReliefLength"]},
)
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(HUB_BORE_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 1.0, 0.0], ("__frame__",)),
        # The sheet prints the 3/8 drill's Ø.375 under DRILLED HOLES (rule 3;
        # D27, delegated ruling 2026-11-25 (Main), precedent: the fit-necessity
        # rule of the owner-approved fit policy (owner ruling 2026-11-24);
        # owner review #2144); MHA-DT-11's shank is turned to
        # the measured bore.
        "dia": (
            drilled_limits(HUB_BORE_DIA, _P["BoreDia"], unit=UNIT),
            ((_GEOM, "HUB_BORE_DIA"), (_GEOM, "UNIT"), (_SELF, "END_KEEP")),
        ),
        "nominal_dia": (HUB_BORE_DIA, ((_GEOM, "HUB_BORE_DIA"),)),
        "thru": (True, ((_NOTES, "BORE_CALLOUT"),)),
        "process": ("drill", ((_NOTES, "BORE_CALLOUT"),)),
        "mate": ("MHA-DT-11", ((_NOTES, "BORE_CALLOUT"),)),
        "diametral_clearance": (
            [SHAFT_CLEARANCE_MIN, SHAFT_CLEARANCE_MAX],
            ((_GEOM, "SHAFT_CLEARANCE_MIN"), (_GEOM, "SHAFT_CLEARANCE_MAX")),
        ),
        "callout": (BORE_CALLOUT, ((_NOTES, "BORE_CALLOUT"),)),
    },
    precision={"dia": _P["BoreDia"]},
)
# The MHA-DT-09 pilot: #14 through both walls on the X axis, at its .XX
# station from the faced front face; note 1 taper-reams it at assembly.
requirement(
    "pin_hole",
    kind="hole",
    faces=(CylinderFace(SERVICE_PIN_DIA),),
    requirements=("dia", "station"),
    fields={
        "at": (
            [-HUB_BARREL_DIA / 2.0, SERVICE_PIN_STATION, 0.0],
            ((_GEOM, "HUB_BARREL_DIA"), (_GEOM, "SERVICE_PIN_STATION")),
        ),
        "axis": ([1.0, 0.0, 0.0], ("SERVICE_PIN_HOLE_SPEC",)),
        "dia": (
            drilled_limits(SERVICE_PIN_DIA, 3, unit=UNIT),
            ("SERVICE_PIN_HOLE_SPEC", (_GEOM, "UNIT"), (_SELF, "HOLE_CALLOUT_XY")),
        ),
        "nominal_dia": (SERVICE_PIN_DIA, ("SERVICE_PIN_HOLE_SPEC",)),
        "thru": (True, ("SERVICE_PIN_HOLE_SPEC",)),
        "process": ("drill", ("SERVICE_PIN_HOLE_SPEC",)),
        "drill": (SERVICE_PIN_HOLE_SPEC.size, ("SERVICE_PIN_HOLE_SPEC",)),
        "station": (
            limits(SERVICE_PIN_STATION, _P["ServicePinStation"], unit=UNIT),
            ((_GEOM, "SERVICE_PIN_STATION"), (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "station_nominal": (SERVICE_PIN_STATION, ((_GEOM, "SERVICE_PIN_STATION"),)),
        "station_from": ("front_face", ((_SELF, "SIDE_KEEP"),)),
        "callout": (CROSS_HOLE_CALLOUT, ((_NOTES, "CROSS_HOLE_CALLOUT"),)),
        "note": (CROSS_HOLE_NOTE, ((_NOTES, "CROSS_HOLE_NOTE"),)),
    },
    precision={"dia": 3, "station": _P["ServicePinStation"]},
)
# The MHA-DT-VN-59 seam: half in the seat, half in the arm, match-reamed with
# the arm at assembly (its callout); no part of this traveler.
requirement(
    "seam",
    kind="assembly_hole",
    faces=(CylinderFace(AXIAL_PIN_DIA),),
    requirements=("depth",),
    fields={
        "at": (
            [0.0, 0.0, AXIAL_PIN_RADIUS_FROM_AXIS],
            ((_GEOM, "AXIAL_PIN_RADIUS_FROM_AXIS"),),
        ),
        "axis": ([0.0, 1.0, 0.0], ("__frame__",)),
        "dia_ref": (
            AXIAL_PIN_DIA,
            ((_GEOM, "AXIAL_PIN_DIA"), (_NOTES, "SEAM_CALLOUT")),
        ),
        "depth": (
            limits(SEAM_DEPTH, _P["SeamDepth"], unit=UNIT),
            ((_GEOM, "SEAM_DEPTH"), (_GEOM, "UNIT"), (_NOTES, "SEAM_CALLOUT")),
        ),
        "depth_nominal": (SEAM_DEPTH, ((_GEOM, "SEAM_DEPTH"),)),
        "made_at": ("assembly", ((_NOTES, "SEAM_CALLOUT"),)),
        "diametral_clearance": (
            list(SEAM_BOND_CLEARANCE_MM),
            (
                ("dt_crank_arm_spec", "SEAM_BOND_CLEARANCE_MM"),
                ("dt_crank_arm_spec", "SEAM_BOND_CLEARANCE_TEXT"),
                (_NOTES, "SEAM_CALLOUT"),
            ),
        ),
        "callout": (
            SEAM_CALLOUT.replace("<MOD-DIAM>", "\u00d8").replace(
                "<HOLE-DEPTH>", "\u21a7"
            ),
            ((_NOTES, "SEAM_CALLOUT"),),
        ),
    },
    precision={"depth": _P["SeamDepth"]},
)


def _set_callout_below(display: Any, text: str, label: str) -> None:
    """Put the matched-operation prose UNDER a native hole callout.

    The drill size reads first, in the order the work is done; the fit and
    mate prose follows in the callout-below compartment (the Ø9.55 bore
    callout's order).  ``SetText`` reports nothing, so it is read back.
    """
    display = _early_bound(display, "IDisplayDimension")
    display.SetText(4, text)  # swDimensionTextCalloutBelow
    applied = str(display.GetText(4) or "")
    if applied.replace("\r", "") != text:
        raise RuntimeError(f"{label}: callout-below text did not persist: {applied!r}")


def _add_seam_station(adapter: Any, view: Any) -> None:
    """Locate the seam's centre radially from the bore axis on the end view.

    Picks the bore and the seam's hub-side arc, re-anchors both ends to the
    arc centres and proves the measured value is the model's seam radius, so
    a mis-pick can never print a wrong location (#1105).  The printed places
    follow the inch sheet's document default; read back, never set.
    """
    label = "MHA-DT-VN-59 seam radial station"
    dimension = add_edge_dimension(
        adapter,
        view,
        p0=BORE_EDGE_PICK,
        p1=SEAM_EDGE_PICK,
        text_xy=SEAM_STATION_TEXT_XY,
        label=label,
        orientation="vertical",
    )
    set_arc_endpoints_to_center(adapter, dimension, label=label)
    assert_dimension_measures(
        adapter, dimension, expected_mm=AXIAL_PIN_RADIUS_FROM_AXIS, label=label
    )
    display = _early_bound(dimension, "IDisplayDimension")
    places = int(display.GetPrimaryPrecision2())
    if places == -2:  # swPrecisionFollowsDocumentSetting
        extension = _early_bound(adapter.currentModel.Extension, "IModelDocExtension")
        places = int(extension.GetUserPreferenceInteger(49, 0))  # swUnitsLinearDecimalPlaces
    if places != SEAM_STATION_PLACES:
        raise RuntimeError(f"{label} prints {places} places, not {SEAM_STATION_PLACES}")


def _dress_shoulder_root(adapter: Any, annotations: list[Any]) -> None:
    """Prove the side view's import prints the model's shoulder root as a
    radial R.004 MAX (dt_crank_arm_hub_seat_spec) on the root's top arc, the
    one under its text (SIDE_KEEP), its leader reaching the arc through an
    arc extension: the text stands off the round's span
    (draw_dt_crank_handle_pivot_screw._dress_head_seat)."""
    matches = [a for a in annotations if dimension_name(adapter, a) == "ShoulderR"]
    if len(matches) != 1:
        raise RuntimeError(f"expected one MHA-DT-31 ShoulderR, got {len(matches)}")
    ends = [point for segment in dimension_segments(matches[0]) for point in segment]
    top = min(math.dist(point, (SHOULDER_X, SEAT_TOP)) for point in ends)
    bottom = min(math.dist(point, (SHOULDER_X, SEAT_BOTTOM_ROOT)) for point in ends)
    if not top < bottom:
        raise RuntimeError(
            "MHA-DT-31 ShoulderR attached to the root's lower arc "
            f"({bottom * 1000:.2f} mm off it, {top * 1000:.2f} mm off the top one)"
        )
    radius = _early_bound(
        _early_bound(matches[0], "IAnnotation").GetSpecificAnnotation(),
        "IDisplayDimension",
    )
    if bool(radius.Diametric) or int(radius.Type2) != 5:  # swRadialDimension
        raise RuntimeError("MHA-DT-31 ShoulderR imported as a non-radial dimension")
    dimension = _early_bound(radius.GetDimension2(0), "IDimension")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    lower, upper = deviations(SHOULDER_ROOT_R_BAND)
    if (
        not math.isclose(
            float(dimension.SystemValue), SHOULDER_ROOT_R_MAX / 1000.0, abs_tol=1e-9
        )
        or int(tolerance.Type) != SHOULDER_ROOT_TOL_TYPE
        or not math.isclose(float(tolerance.GetMinValue()), lower / 1000.0, abs_tol=1e-12)
        or not math.isclose(float(tolerance.GetMaxValue()), upper / 1000.0, abs_tol=1e-12)
        or bool(dimension.IsReference())
    ):
        raise RuntimeError("MHA-DT-31 ShoulderR lost its model MAX limit")
    radius.ArcExtensionLineOrOppositeSide = True
    if not bool(radius.ArcExtensionLineOrOppositeSide):
        raise RuntimeError("MHA-DT-31 ShoulderR refused its arc extension")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open crank-hub source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        ("Number", "Revision", "Title", "Material Specification", "Finish", "Quantity"),
        required=("Number", "Material Specification", "Finish", "Quantity"),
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
            0: "Crank Through Hub Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "crank hub; through sleeve; matched shoulder fit; taper pin",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(adapter, str(SOURCE), "*Bottom", *END_CENTER, scale=VIEW_SCALE)
    right = place_view(adapter, str(SOURCE), "*Right", *SIDE_CENTER, scale=VIEW_SCALE)
    for view, angle, label in (
        (front, END_VIEW_ANGLE, "outboard end view"),
        (right, SIDE_VIEW_ANGLE, "side view"),
    ):
        native = _early_bound(view, "IView")
        native.Angle = angle
        if abs(math.remainder(float(native.Angle) - angle, 2.0 * math.pi)) > 1e-9:
            raise RuntimeError(f"failed to rotate the crank-hub {label}")
    drawing_model.EditRebuild3()
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(2, 1))
    for view in (front, right, iso):
        set_hidden_lines_removed(adapter, view)
    # The shoulder root's tangent edges would draw a second line beside the
    # seat and the shoulder (draw_dt_crank_handle_pivot_screw).
    for view, label in ((front, "outboard end view"), (right, "side view")):
        native = _early_bound(view, "IView")
        native.SetDisplayTangentEdges2(0)  # swTangentEdgesHidden
        if int(native.GetDisplayTangentEdges2()) != 0:
            raise RuntimeError(f"failed to hide the crank-hub {label} tangent edges")
        native.UpdateViewDisplayGeometry()

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=END_KEEP,
        view_label="outboard end",
        dimensions_by_feature=HUB_DRAWING_DIMENSIONS,
    )
    right_annotations = curate_view_dimensions(
        adapter,
        right,
        keep=SIDE_KEEP,
        view_label="side",
        dimensions_by_feature=HUB_DRAWING_DIMENSIONS,
    )
    annotations = [*front_annotations, *right_annotations]
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    assert_imported_precision(adapter, annotations, HUB_DRAWING_PRECISION_BY_NAME)
    _dress_shoulder_root(adapter, right_annotations)
    set_reference_dimensions(adapter, annotations, REFERENCE_DIMENSIONS)
    for name in REFERENCE_LENGTHS:
        matches = [a for a in annotations if dimension_name(adapter, a) == name]
        if len(matches) != 1:
            raise RuntimeError(
                f"expected one crank-hub {name} dimension, got {len(matches)}"
            )
        set_reference_dimension(adapter, matches[0], label=f"crank hub {name}")

    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to crank-hub end view")
    if not auto_center_marks(adapter, right, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to crank-hub side view")
    add_view_centerline(
        adapter,
        right,
        face_xy=BARREL_FACE_PICK,
        label="crank hub axis centerline",
    )
    cross_hole = add_native_hole_callout(
        adapter,
        right,
        edge_xy=SERVICE_PIN_TOP_RIM,
        callout_xy=HOLE_CALLOUT_XY,
        label="MHA-DT-09 hub pilot",
        process=drill_process(SERVICE_PIN_HOLE_SPEC),
    )
    # The drilled size prints .XXX, the Hole Wizard callout's places.
    set_hole_callout_precision(cross_hole, {"hw-diam": 3}, label="MHA-DT-09 hub pilot")
    _set_callout_below(cross_hole, CROSS_HOLE_CALLOUT, "MHA-DT-09 hub pilot")
    add_attached_note(
        adapter,
        front,
        text=SEAM_CALLOUT,
        entity_xy=SEAM_EDGE_PICK,
        note_xy=SEAM_CALLOUT_XY,
        label="MHA-DT-VN-59 seam callout",
    )
    _add_seam_station(adapter, front)
    if add_note(adapter, SHEET_NOTES, *NOTES_XY) is None:
        raise RuntimeError("failed to add the crank hub's numbered notes")
    if add_note(adapter, ISO_NOTE, *ISO_NOTE_XY) is None:
        raise RuntimeError("failed to add the crank hub's isometric label")

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Crank Through Hub Manufacturing Drawing",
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

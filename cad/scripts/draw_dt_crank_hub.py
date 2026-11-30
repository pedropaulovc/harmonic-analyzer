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
# Lathe orientation: *Right rotated +90 deg puts axis horizontal, inboard end
# left, outboard end right, and +Z (MHA-DT-VN-59 seam) down. *Bottom rotated
# 180 deg forms the aligned third-angle right (outboard end) view with the
# seam at six o'clock.
SIDE_VIEW_ANGLE = math.pi / 2.0
END_VIEW_ANGLE = math.pi
# The 1.10 hub (owner ruling 2026-11-29, #3902) grew toward the inboard end:
# the side view's centre moved left by half the .11 so the outboard end, and
# every callout keyed to it, stays where the .99 hub's sheet had it.
SIDE_CENTER = (0.1972, 0.160)
END_CENTER = (0.295, SIDE_CENTER[1])
# Raised 4 mm so ISO_NOTE clears the four-line pin-proud block below.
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
# Pick the barrel cylinder between the rear relief and the MHA-DT-09 cross
# hole, above the axis (picking inside the end-on hole circle misses the face).
BARREL_FACE_PICK = ((RELIEF_X + SERVICE_PIN_CENTER[0]) / 2.0, SIDE_CENTER[1] + 0.015)
# Dimension layout outside silhouettes:
# - Below side view: SeatLength (REF, right of outboard end), ServicePinStation
#   and ReliefLength on upper rows, toleranced HubLength below them.
# - Left of inboard end: ReliefDia and BarrelDia. Right of outboard end: SeatDia.
# - Above barrel: MHA-DT-09 cross-hole callout referencing note 1 (notes at
#   bottom left, clear of the title block).
# - End view: BoreDia to the right, MHA-DT-VN-59 seam callout below.
_ROW_Y = (0.120, 0.090)
_STATION_ROW_Y = _ROW_Y[0] + 0.006
END_KEEP = {
    "BoreDia": (END_CENTER[0] + 0.070, END_CENTER[1] - 0.020),
}
# SeatLength is a reference matching arm thickness (owner ruling 2026-11-01,
# note 2), so ServicePinStation runs from the outboard face. SeamDepth also
# prints as reference because the seam callout specifies depth.
REFERENCE_LENGTHS = ("SeatLength", "SeamDepth")
# The hub's half of the seam is the arc bulging from the seat edge toward the
# bore; the callout attaches 45 degrees up its right flank.
SEAM_CENTER = (END_CENTER[0], END_CENTER[1] - AXIAL_PIN_RADIUS_FROM_AXIS * _S)
SEAM_EDGE_PICK = (
    SEAM_CENTER[0] + AXIAL_PIN_DIA / 2.0 * _S * math.cos(math.pi / 4.0),
    SEAM_CENTER[1] + AXIAL_PIN_DIA / 2.0 * _S * math.sin(math.pi / 4.0),
)
# Left edge sits just right of the seam so the leader drops cleanly without
# crossing its own text or the bore leader.
SEAM_CALLOUT_XY = (0.303, 0.105)
# Seam radial station: vertical dimension from bore center (picked at 135 deg)
# to seam arc center; text sits left of the end view, right of SeatDia's line.
BORE_EDGE_PICK = (
    END_CENTER[0] - HUB_BORE_DIA / 2.0 * _S * math.cos(math.pi / 4.0),
    END_CENTER[1] + HUB_BORE_DIA / 2.0 * _S * math.sin(math.pi / 4.0),
)
SEAM_STATION_TEXT_XY = (0.262, (END_CENTER[1] + SEAM_CENTER[1]) / 2.0)
# The inch sheet's two places (swUnitsLinearDecimalPlaces, the document
# default new_project_drawing sets): the seam station is a .XX location.
SEAM_STATION_PLACES = 2
SIDE_KEEP = {
    # Right of SeatDia's dimension line (OUTBOARD_X + 0.020) and short of end view.
    "SeatLength": (OUTBOARD_X + 0.034, _STATION_ROW_Y),
    # From outboard face (no chain through shoulder), on its own row below SeatLength.
    "ServicePinStation": ((OUTBOARD_X + SERVICE_PIN_CENTER[0]) / 2.0, 0.104),
    # Reference depth from outboard face; text sits right of outboard end because
    # "(.17)" exceeds the 8.6 mm span between extension lines.
    "SeamDepth": (OUTBOARD_X + 0.010, SEAT_BOTTOM - 0.007),
    # Text sits right of outboard face so the two-line callout clears its span.
    "HubLength": (OUTBOARD_X + 0.032, _ROW_Y[1]),
    # Text sits left of rear face outside the narrow relief span.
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
# Isometric uses the 2:1 sheet scale, so omit scale from its label. Set
# locally instead of editing dt_crank_hub_spec to avoid re-keying all crank parts.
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

# Feature-export declarations in model frame (revolve about +Y, outboard front
# face at y = 0, rear face at y = HUB_LENGTH, seam at +Z, MHA-DT-09 pilot
# along X). Seat is REF turned to MHA-DT-06 bore (length matched to arm per
# note 2); barrel/relief use .XX; overall uses +.004/-.010; bore and #14 pilot
# use DRILLED HOLES (pilot taper-reamed at assembly, note 1); seam is
# match-reamed at assembly.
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
        # 3/8 drill Ø.375 under DRILLED HOLES (D27, delegated ruling
        # 2026-11-25, fit policy owner ruling 2026-11-24, #2144); MHA-DT-11
        # shank is turned to the measured bore.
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

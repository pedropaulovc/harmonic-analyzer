r"""Create the MHA-PD-23 transgear pin manufacturing drawing.

The SLDPRT remains authoritative.  A turned pin carries no datum and no
geometric-control frame (drawing-guidelines.md rule 5 (avoid excessive GD&T)): the turned shank prints its
reference Ø, linked by SEE NOTE 1 to the numbered note giving its fits (made
to fit its mates' reamed bores; bonded in the arm), and one bearing-surface
finish; the tail prints its reference Ø under the #4-40 UNC-2A thread the
MHA-PD-29 front nut runs on (owner ruling 2026-11-30, #3902, design F), and
every other size is an ordinary model dimension at its part-authored places.

The pin axis is model +Z, so the ``*Right`` view lays it horizontal as it
sits in the lathe: model +Z runs to paper-LEFT, putting the domed tip on the
left and the head on the right.  Every feature is visible, so the side view
removes hidden lines.  The head's underside (its seat on the MHA-PD-18 arm) is
the one origin: the tail's shoulder and the tip's apex are dimensioned from
it, and the head land runs back from it.  The dome heights and the
apex-to-tip overall print as references.  The sheet prints decimal inch (the
part's ``drawing_unit``); the model keeps its millimetre nominals.

Run with SolidWorks open::

    uv run python cad\scripts\draw_pd_transgear_pin.py pd-transgear-pin
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import dimension_name, place_view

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
    set_arc_endpoints_to_max,
    set_reference_dimension,
)
from _drawing_edge_dimensions import add_edge_dimension, assert_dimension_measures
from _drawing_finish import add_surface_finish
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_points_in_view
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_face_resolve import resolve_faces
from _gtol_planar import PlanarFace
from _gtol_sphere import SphereFace
from _gtol_torus import TorusFace
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import limits
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
import pd_transgear_pin_callouts as callouts
from pd_transgear_pin_spec import (
    ARM_NUMBER,
    DIA,
    DIA_BAND,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    DRAWING_REFERENCE_PRECISION,
    HEAD_DIA,
    HEAD_DOME_R,
    HEAD_DOME_SAG,
    HEAD_HEIGHT,
    HEAD_LAND,
    LENGTH,
    OVERALL_LENGTH,
    RUNNING_CLEARANCE,
    RUNNING_MATES,
    SEAT_FILLET_R,
    SURFACE_FINISHES,
    TAIL_DIA,
    TAIL_SHOULDER_STATION,
    TAIL_SHOULDER_STATION_BAND,
    TAIL_THREAD,
    TAIL_THREAD_RUNOUT,
    TAIL_THREAD_RUNOUT_PLACES,
    TIP_DOME_R,
    TIP_DOME_SAG,
    TIP_STATION,
    TIP_STATION_BAND,
    UNIT,
)

MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_transgear_pin"]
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

# The side view prints at the sheet scale, so it needs no caption.  3:1 lays
# the 1.97 in pin 150 mm long and the Ø.112 tail 8.5 mm across.
SHEET_SCALE = (3.0, 1.0)
VIEW_SCALE = (3, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1]
SIDE_CENTER = (0.170, 0.165)
ISO_CENTER = (0.345, 0.225)
ISO_SCALE = (2, 1)
_MID_Z = (LENGTH - HEAD_HEIGHT) / 2.0


def _sheet_x(model_z_mm: float) -> float:
    """Sheet X of a model-Z station on the side view (model +Z runs left)."""
    return SIDE_CENTER[0] + (_MID_Z - model_z_mm) * _S / 1000.0


def _sheet_y(radius_mm: float) -> float:
    """Sheet Y of a point ``radius_mm`` above the pin axis (model +Y up)."""
    return SIDE_CENTER[1] + radius_mm * _S / 1000.0


HEAD_APEX_X = _sheet_x(-HEAD_HEIGHT)
HEAD_BACK_X = _sheet_x(-HEAD_LAND)
SEAT_X = _sheet_x(0.0)
SHOULDER_X = _sheet_x(TAIL_SHOULDER_STATION)
TIP_X = _sheet_x(LENGTH)
HEAD_TOP_Y = _sheet_y(HEAD_DIA / 2.0)
SHANK_TOP_Y = _sheet_y(DIA / 2.0)
SHANK_MID_X = (SEAT_X + SHOULDER_X) / 2.0
TAIL_MID_X = (SHOULDER_X + _sheet_x(LENGTH - TIP_DOME_SAG)) / 2.0
HEAD_LAND_MID_X = (HEAD_BACK_X + SEAT_X) / 2.0

# Axial tiers below the profile: row 1 carries the tail's shoulder station
# (head seat to shoulder) and the head land; row 2 carries the tip apex
# station from the seat; row 3 carries the reference overall length.  The
# head-dome height sits right of the head.  Diameters sit above the profile,
# the shank's and the tail's each over its own length with its callout;
# seat-root R MAX sits left of the seat.
_ROW_Y = SIDE_CENTER[1] - 0.036
SIDE_KEEP = {
    "TailShoulderStation": ((SEAT_X + SHOULDER_X) / 2.0, _ROW_Y),
    "HeadLand": (HEAD_APEX_X + 0.010, _ROW_Y),
    "HeadDia": (HEAD_LAND_MID_X, HEAD_TOP_Y + 0.010),
    # At shank mid-length so the SEE NOTE 1 callout clears the Ra symbol and
    # head Ø.
    "ShankDia": (SHANK_MID_X, SHANK_TOP_Y + 0.046),
    # Over the tail, its thread callout under the reference Ø, right of the
    # tip dome's height.
    "TailDia": (TAIL_MID_X, SHANK_TOP_Y + 0.046),
    "HeadDomeR": (HEAD_APEX_X + 0.012, SIDE_CENTER[1] + 0.006),
    # Lowered clear of HeadDia's lower outside arrow stem (which ends around
    # SIDE_CENTER[1] - 0.014) while staying well above HeadLand at _ROW_Y.
    "HeadDomeSagDim": (HEAD_APEX_X + 0.012, SIDE_CENTER[1] - 0.025),
    "TipDomeR": (TIP_X - 0.012, SIDE_CENTER[1] - 0.016),
    "TipDomeSagDim": (TIP_X - 0.012, SIDE_CENTER[1] + 0.016),
    # Tip apex from the head seat (the pin's faced origin), below the
    # shoulder's station.
    "TipDomeZ": ((SEAT_X + TIP_X) / 2.0, _ROW_Y - 0.027),
    # Seat-root R MAX under the shank, 40 mm left of the seat so its shelf
    # stays clear of the seat extension line.
    "SeatRadius": (SEAT_X - 0.040, SIDE_CENTER[1] - 0.016),
}
# Callouts and dome-height REF parentheses are authored on the part
# (pd_transgear_pin_callouts); the sheet verifies they arrived.
OVERALL_TEXT_XY = (SIDE_CENTER[0], _ROW_Y - 0.047)
# Shank finish attaches as the model FACE of the journal cylinder (35 mm ahead
# of the seat, right of ShankDia). Avoid SILHOUETTE picks: ISilhouetteEdge::
# GetFace fails IsSame against the resolved cylinder face.
FINISH_STATION_MM = 0.035 * 1000.0 / _S
FINISH_SYMBOL = (_sheet_x(FINISH_STATION_MM), SHANK_TOP_Y + 0.008)
# A point on the shank face, clear of the Ø dimension line.
CENTERLINE_PICK = (SHANK_MID_X + 0.010, SIDE_CENTER[1] + 0.001)
ISO_NOTE_XY = (ISO_CENTER[0] - 0.030, ISO_CENTER[1] - 0.040)
NOTES_XY = (0.016, 0.070)

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame (revolve about +Z; z = 0 is the head underside / seat). Domed ends
# sit at z = -HEAD_HEIGHT (datum end) and z = LENGTH (far end), overall is REF.
# Head land, tail shoulder and tip apex station from the seat. The shank
# prints as REF made-to-fit (note 1); ``dia`` and ``diametral_clearance`` carry
# spec analysis values (DIA_BAND) because prechips' turned_shaft adapter needs
# a band to size cuts and diagrams. Each ``span`` is a model-Z extent.
_ANALYSIS_PLACES = 4
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_transgear_pin"
_KEEP = (_SELF, "SIDE_KEEP")
_NOTES = ("pd_transgear_pin_callouts", "DRAWING_NOTES")
_TIP_ROOT = LENGTH - TIP_DOME_SAG
# #4-40 UNC-2A major diameter limits, ASME B1.1 (draw_mg_wheel_axle and
# mg_rod_clamp_joint state the same pair): the die-cut tail's band.
THREAD_MAJOR_2A_IN = (0.1061, 0.1112)
# The tail's callout states its FULL thread to within TAIL_THREAD_RUNOUT of
# the shoulder (machinist review, farm run 4: a die cannot cut full thread
# to a dead shoulder).  The thread itself runs the tail's whole length, the
# tip dome's root back to the shoulder, so its length is the tail's, banded
# by the two .XX stations that bound it (tip apex and shoulder, both from
# the seat); the die's incomplete turns at the shoulder are at most
# TAIL_THREAD_RUNOUT, the extent the callout prints.
_THREAD_LENGTH = _TIP_ROOT - TAIL_SHOULDER_STATION
_THREAD_LENGTH_BAND = TIP_STATION_BAND + TAIL_SHOULDER_STATION_BAND
part_metadata(
    model_sources=(
        "LENGTH",
        "OVERALL_LENGTH",
        "HEAD_DIA",
        "HEAD_LAND",
        "HEAD_DOME_R",
        "TIP_DOME_R",
        "DIA",
        "TAIL_DIA",
        "TAIL_SHOULDER_STATION",
        "SEAT_FILLET_R",
    ),
    precision_sources=(
        "DRAWING_PRECISION_BY_NAME",
        "DRAWING_REFERENCE_PRECISION",
        "TAIL_THREAD_RUNOUT_PLACES",
    ),
)
requirement(
    "datum_end",
    kind="dome",
    faces=(SphereFace(2.0 * HEAD_DOME_R),),
    requirements=("radius", "height_ref"),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": -HEAD_HEIGHT},
            ("HEAD_HEIGHT",),
        ),
        "outward": ([0.0, 0.0, -1.0], ("HEAD_HEIGHT",)),
        "radius": (
            limits(HEAD_DOME_R, _P["HeadDomeR"], unit=UNIT),
            ("HEAD_DOME_R", "UNIT", _KEEP),
        ),
        "radius_nominal": (HEAD_DOME_R, ("HEAD_DOME_R",)),
        "height_ref": (HEAD_DOME_SAG, ("HEAD_DOME_SAG", _KEEP)),
    },
    precision={"radius": _P["HeadDomeR"], "height_ref": _P["HeadDomeSagDim"]},
)
requirement(
    "far_end",
    kind="dome",
    faces=(SphereFace(2.0 * TIP_DOME_R),),
    requirements=("radius", "height_ref", "length_ref", "station"),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": LENGTH}, ("LENGTH",)),
        "outward": ([0.0, 0.0, 1.0], ("LENGTH",)),
        "radius": (
            limits(TIP_DOME_R, _P["TipDomeR"], unit=UNIT),
            ("TIP_DOME_R", "UNIT", _KEEP),
        ),
        "radius_nominal": (TIP_DOME_R, ("TIP_DOME_R",)),
        "height_ref": (TIP_DOME_SAG, ("TIP_DOME_SAG", _KEEP)),
        "length_ref": (
            OVERALL_LENGTH,
            (
                "OVERALL_LENGTH",
                "DRAWING_REFERENCE_PRECISION",
                (_SELF, "OVERALL_TEXT_XY"),
            ),
        ),
        "length_from": ("datum_end", ((_SELF, "OVERALL_TEXT_XY"),)),
        "station": (
            limits(TIP_STATION, _P["TipDomeZ"], unit=UNIT),
            ("TIP_STATION", "UNIT", _KEEP),
        ),
        "station_nominal": (TIP_STATION, ("TIP_STATION",)),
        "station_from": ("shoulder", (_KEEP,)),
    },
    precision={
        "radius": _P["TipDomeR"],
        "height_ref": _P["TipDomeSagDim"],
        "length_ref": DRAWING_REFERENCE_PRECISION,
        "station": _P["TipDomeZ"],
    },
)
requirement(
    "shoulder",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), 0.0),),
    requirements=("station",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("HEAD_LAND",)),
        "outward": ([0.0, 0.0, 1.0], ("HEAD_LAND",)),
        "origin": (True, ((_SELF, "SIDE_KEEP"),)),
        "station": (
            limits(HEAD_LAND, _P["HeadLand"], unit=UNIT),
            ("HEAD_LAND", "UNIT", _KEEP),
        ),
        "station_nominal": (HEAD_LAND, ("HEAD_LAND",)),
        "station_from": ("datum_root", (_KEEP,)),
        "seats_on": (ARM_NUMBER, ("ARM_NUMBER",)),
    },
    precision={"station": _P["HeadLand"]},
)
requirement(
    "step_head",
    kind="diameter",
    faces=(CylinderFace(HEAD_DIA),),
    requirements=("dia",),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("HEAD_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("HEAD_DIA",)),
        "span": ([-HEAD_LAND, 0.0], ("HEAD_LAND",)),
        "dia": (
            limits(HEAD_DIA, _P["HeadDia"], unit=UNIT),
            ("HEAD_DIA", "UNIT", _KEEP),
        ),
        "dia_nominal": (HEAD_DIA, ("HEAD_DIA",)),
    },
    precision={"dia": _P["HeadDia"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(DIA, contains_z_mm=TAIL_SHOULDER_STATION / 2.0),),
    requirements=("dia", "diametral_clearance"),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("DIA",)),
        "at": ([0.0, 0.0, 0.0], ("DIA",)),
        "span": ([0.0, TAIL_SHOULDER_STATION], ("TAIL_SHOULDER_STATION",)),
        "dia": (
            limits(DIA, _ANALYSIS_PLACES, DIA_BAND, unit=UNIT),
            ("DIA", "DIA_BAND", "UNIT", _NOTES),
        ),
        "dia_nominal": (DIA, ("DIA",)),
        "diametral_clearance": (
            list(RUNNING_CLEARANCE),
            ("RUNNING_CLEARANCE", "RUNNING_BORE_DIA_BAND", "DIA_BAND"),
        ),
        "mates": (list(RUNNING_MATES), ("RUNNING_MATES", _NOTES)),
        "bonded_in": (ARM_NUMBER, ("ARM_NUMBER", _NOTES)),
        "callout": (
            callouts.SHANK_CALLOUT,
            (("pd_transgear_pin_callouts", "SHANK_CALLOUT"), _NOTES),
        ),
    },
    precision={"dia": _ANALYSIS_PLACES},
)
# The tail (owner ruling 2026-11-30, #3902, design F): turned Ø.112 from the
# shoulder (SIDE_KEEP "TailShoulderStation", from the seat) to the tip dome
# and die-cut #4-40 UNC-2A, full thread to within the runout of the shoulder
# (SIDE_KEEP "TailDia", its reference Ø under the thread).  Its ``dia`` is
# the class 2A major the die is started on.
requirement(
    "step",
    kind="diameter",
    faces=(
        CylinderFace(
            TAIL_DIA, contains_z_mm=(TAIL_SHOULDER_STATION + _TIP_ROOT) / 2.0
        ),
    ),
    requirements=(
        "dia",
        "thread",
        "thread_length",
        "thread_incomplete_max",
        "station",
    ),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("TAIL_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("TAIL_DIA",)),
        "span": (
            [TAIL_SHOULDER_STATION, _TIP_ROOT],
            ("TAIL_SHOULDER_STATION", "LENGTH", "TIP_DOME_SAG"),
        ),
        "dia": (
            [round(value * 25.4, 12) for value in THREAD_MAJOR_2A_IN],
            ((_SELF, "THREAD_MAJOR_2A_IN"),),
        ),
        "dia_nominal": (TAIL_DIA, ("TAIL_DIA",)),
        "thread": (f"{TAIL_THREAD} UNC", ("TAIL_THREAD",)),
        "thread_end": ("far_end", ("TAIL_THREAD",)),
        "thread_process": ("die", ("TAIL_THREAD",)),
        "thread_length": (
            [
                round(_THREAD_LENGTH - _THREAD_LENGTH_BAND, 6),
                round(_THREAD_LENGTH + _THREAD_LENGTH_BAND, 6),
            ],
            (
                "LENGTH",
                "TIP_DOME_SAG",
                "TIP_STATION_BAND",
                "TAIL_SHOULDER_STATION",
                "TAIL_SHOULDER_STATION_BAND",
                ("pd_transgear_pin_callouts", "TAIL_CALLOUT"),
            ),
        ),
        "thread_length_nominal": (
            round(_THREAD_LENGTH, 6),
            ("LENGTH", "TIP_DOME_SAG", "TAIL_SHOULDER_STATION"),
        ),
        "thread_incomplete_max": (
            TAIL_THREAD_RUNOUT,
            (
                "TAIL_THREAD_RUNOUT",
                ("pd_transgear_pin_callouts", "TAIL_CALLOUT"),
            ),
        ),
        "station": (
            limits(TAIL_SHOULDER_STATION, _P["TailShoulderStation"], unit=UNIT),
            ("TAIL_SHOULDER_STATION", "UNIT", _KEEP),
        ),
        "station_nominal": (TAIL_SHOULDER_STATION, ("TAIL_SHOULDER_STATION",)),
        "station_from": ("shoulder", (_KEEP,)),
        "callout": (
            callouts.TAIL_CALLOUT,
            (("pd_transgear_pin_callouts", "TAIL_CALLOUT"),),
        ),
    },
    precision={
        "dia": 4,
        "station": _P["TailShoulderStation"],
        "thread_incomplete_max": TAIL_THREAD_RUNOUT_PLACES,
    },
)
requirement(
    "fillet_seat",
    kind="fillet",
    faces=(TorusFace(DIA / 2.0 + SEAT_FILLET_R, SEAT_FILLET_R),),
    requirements=("radius_max",),
    fields={
        "radius_max": (SEAT_FILLET_R, ("SEAT_FILLET_R", _KEEP)),
        "radius_nominal": (SEAT_FILLET_R, ("SEAT_FILLET_R",)),
        "axis": ([0.0, 0.0, 1.0], ("SEAT_FILLET_R",)),
        "at": ([0.0, 0.0, 0.0], ("SEAT_FILLET_R",)),
        "between": (["shoulder", "outer"], ("SEAT_FILLET_R",)),
    },
    precision={"radius_max": _P["SeatRadius"]},
)


def _assert_part_authored_text(adapter: Any, annotations: list[Any]) -> None:
    """Every imported dimension prints the text lanes its part authored.

    The mates, the stack and the reference marks print nowhere else on the
    sheet, so a lost lane must fail the drawing.  Read-only: text set from
    the sheet would write through to the source part (#1942).
    """
    wanted = callouts.authored_by_name()
    displays: dict[str, list[Any]] = {name: [] for name in wanted}
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name in displays:
            displays[name].append(
                _early_bound(
                    _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(),
                    "IDisplayDimension",
                )
            )
    counts = {name: len(found) for name, found in displays.items() if len(found) != 1}
    if counts:
        raise RuntimeError(f"authored dimensions not printed exactly once: {counts!r}")
    printed = {
        (name, lane): str(displays[name][0].GetText(lane) or "")
        for name, lanes in wanted.items()
        for lane in lanes
    }
    wrong = {
        key: text
        for key, text in printed.items()
        if callouts.callout_rows(text) != callouts.callout_rows(wanted[key[0]][key[1]])
    }
    if wrong:
        raise RuntimeError(
            f"imported dimension text differs from the part's: {wrong!r}"
        )


def _dress_seat_radius(adapter: Any, annotations: list[Any]) -> None:
    """The seat root's R MAX prints radial, and its leader stops at the
    corner: ``ArcExtensionLineOrOppositeSide`` False keeps it from running
    on through the arc centre (draw_pn_pen_rod's shoulder)."""
    name = "SeatRadius"
    found = [a for a in annotations if dimension_name(adapter, a) == name]
    if len(found) != 1:
        raise RuntimeError(f"expected one {name} on the side view, found {len(found)}")
    annotation = _early_bound(found[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    if bool(display.Diametric):
        raise RuntimeError(f"the imported {name} is not radial")
    display.ArcExtensionLineOrOppositeSide = False
    if display.ArcExtensionLineOrOppositeSide is not False:
        raise RuntimeError(f"{name} leader still runs to the opposite side")


def _shank_finish_pick(adapter: Any, side: Any) -> tuple[Any, tuple[float, float]]:
    """The shank finish's target: ``(controlled face, sheet landing)``.

    The face is the one the part's own Ra PMI names (``SURFACE_FINISHES``'
    ``journal``), resolved on the part the side view references; the landing
    is the upper of the shank's two outline points at ``FINISH_STATION_MM``.
    """
    document = _early_bound(
        _early_bound(side, "IView").ReferencedDocument, "IModelDoc2"
    )
    control = surface_finish_by_key(SURFACE_FINISHES, "journal")
    face = resolve_faces(document, {control.key: control.face})[control.key]
    flanks = model_points_in_view(
        adapter,
        side,
        tuple(
            (0.0, sign * DIA / 2000.0, FINISH_STATION_MM / 1000.0)
            for sign in (1.0, -1.0)
        ),
        label="MHA-PD-23 shank finish landing",
        names=("flank +Y", "flank -Y"),
    )
    return face, max(flanks, key=lambda xy: xy[1])


def _overall_reference(adapter: Any, side: Any) -> None:
    """The overall REF, head apex to tip apex (rule 10), for the bar cut.

    A drawing-owned dimension, so its reference parentheses are the sheet's
    own text, not an imported part dimension's.
    """
    label = "pin overall length reference"
    head_apex, tip_apex = model_points_in_view(
        adapter,
        side,
        ((0.0, 0.0, -HEAD_HEIGHT / 1000.0), (0.0, 0.0, LENGTH / 1000.0)),
        label=label,
        names=("head apex", "tip apex"),
    )
    display = add_edge_dimension(
        adapter,
        side,
        p0=tip_apex,
        p1=head_apex,
        text_xy=OVERALL_TEXT_XY,
        label=label,
        orientation="horizontal",
        entity_type="SILHOUETTE",
    )
    display = _early_bound(display, "IDisplayDimension")
    dimension_type = int(display.Type2)
    # swLinearDimension, swHorLinearDimension: the curved silhouette picks
    # must still give a length before SystemValue is read as metres.
    if dimension_type not in (2, 11):
        raise RuntimeError(
            f"{label}: expected a linear dimension, got type {dimension_type}"
        )
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    measured_mm = abs(float(dimension.SystemValue) * 1000.0)
    if not math.isclose(measured_mm, OVERALL_LENGTH, abs_tol=1e-4):
        # A pick on a dome may resolve to its centre; the overall runs to
        # each apex, the arcs' far extremes.
        set_arc_endpoints_to_max(adapter, display, label=label)
    # Value-only: both picks are dome apexes located by coordinate, and the
    # apex-to-apex sum is the one value a centre-anchored pick cannot give.
    # Rejects a non-finite readback too.
    assert_dimension_measures(
        adapter, display, expected_mm=OVERALL_LENGTH, label=label, tolerance_mm=1e-4
    )
    set_reference_dimension(adapter, display.GetAnnotation(), label=label)
    display.SetPrecision3(DRAWING_REFERENCE_PRECISION, -1, -1, -1)
    if int(display.GetPrimaryPrecision2()) != DRAWING_REFERENCE_PRECISION:
        raise RuntimeError(f"{label} precision did not persist")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open transgear-pin source", adapter.open_model(str(SOURCE)))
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
            0: "Transgear Pin Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "transgear pin; turned steel; #4-40 UNC-2A tail",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    side = place_view(adapter, str(SOURCE), "*Right", *SIDE_CENTER, scale=VIEW_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    set_hidden_lines_removed(adapter, side)
    set_hidden_lines_removed(adapter, iso)

    annotations = curate_view_dimensions(
        adapter,
        side,
        keep=SIDE_KEEP,
        view_label="side",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    _assert_part_authored_text(adapter, annotations)
    _dress_seat_radius(adapter, annotations)
    _overall_reference(adapter, side)

    add_view_centerline(
        adapter,
        side,
        face_xy=CENTERLINE_PICK,
        label="MHA-PD-23 turning axis",
    )
    shank_face, shank_landing = _shank_finish_pick(adapter, side)
    add_surface_finish(
        adapter,
        side,
        entity=shank_face,
        leader_attach_xy=shank_landing,
        symbol_xy=FINISH_SYMBOL,
        control=surface_finish_by_key(SURFACE_FINISHES, "journal"),
        label="MHA-PD-23 shank finish",
        entity_type="FACE",
        char_height=0.0025,
    )
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Transgear Pin Manufacturing Drawing",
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

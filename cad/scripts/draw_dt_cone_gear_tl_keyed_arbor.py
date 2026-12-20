r"""Create the manufacturing drawing for MHA-DT-03-TL-03, the keyed cutting arbor.

Shop tooling (issue #2465). The side view draws the arbor as it lies on the
lathe (rule 11): every diameter on its own step, every length a baseline
from the grip's end face with the overall tying the thread's end (rule 10),
the tail centre hole in symbol form, on a broken-out window at the thread
end that cuts the hole on its axis plane. The end view from the thread
end, projected left of it, prints the keyseat's width and S on the seat's
outline. One note states the seat's matched fit and the keyseat's key; the
kit's fitting steps (MHA-DT-03-TL-05) say how the key is set. Detail A
(``_arbor_root_detail``) enlarges the shoulder's relief groove and the
seat's end root, and says the keyseat's end may run into the groove.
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

import _telemetry
import dt_cone_gear_tl_keyed_arbor_spec as spec
from _arbor_root_detail import (
    DETAIL_NAMES,
    RootDetail,
    dimension_then_crop,
    mark_and_label,
    place_detail,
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
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_dimension_text,
)
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_leader_notes import add_leader_note
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_torus import TorusFace
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import limits
from _session import run_build
from _transgear_zone_line import sheet_to_sketch

MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cone_gear_tl_keyed_arbor"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)

# Feature-export declarations (cad/docs/pipeline/features-travelers.md), in
# the model frame: axis +Z, z = 0 the grip's end face (every length's datum),
# the keyseat centred on +X. Each station is a face's plane, so the traveler
# reads every length from the grip's end face as the sheet prints it.
_P = spec.DRAWING_PRECISION_BY_NAME
_FRAME = ("build_dt_cone_gear_tl_keyed_arbor", "__frame__")
_PRINT = ("UNIT", "DRAWING_PRECISION_BY_NAME")
_GRIP_END = ("GRIP_LENGTH",)
# The sheet's one note (seat fit and bonded key), as the part's property
# prints it, for the feature manifest's notes.
DRAWING_NOTES = spec.SHEET_NOTES


def _xx(value: float, name: str) -> list[float]:
    """``value``'s printed limits at the places the sheet prints ``name`` at."""
    return limits(value, _P[name], unit=spec.UNIT)


def _station_fields(z: float, dim: str, sources: tuple[str, ...]) -> dict:
    """A turned step's face square to the axis at ``z``: its station from the
    grip's end face, banded at the places the sheet prints ``dim`` at."""
    outward = 1.0 if z > 0.0 else -1.0
    return {
        "plane": ({"frame": "model", "axis": "z", "value": abs(z)}, sources),
        "outward": ([0.0, 0.0, outward], (_FRAME,)),
        "station": (_xx(abs(z), dim), (*sources, *_PRINT)),
        "station_nominal": (abs(z), sources),
        "station_from": ("grip_end", _GRIP_END),
    }


def _turned_fields(
    dia: float, start: float, end: float, dim: str, sources: tuple[str, ...]
) -> dict:
    """A turned diameter from ``start`` to ``end`` at its printed band."""
    return {
        "at": ([0.0, 0.0, start], sources),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (_xx(dia, dim), (*sources, *_PRINT)),
        "nominal_dia": (dia, sources),
        "length_nominal": (end - start, sources),
    }


part_metadata(
    model_sources=(_FRAME, "GRIP_LENGTH", "SHOULDER_Z", "OVERALL_LENGTH"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "grip_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, _GRIP_END),
        "outward": ([0.0, 0.0, -1.0], (_FRAME,)),
    },
)
requirement(
    "thread_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), spec.ARBOR_END_Z),),
    requirements=("overall",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": spec.ARBOR_END_Z},
            ("ARBOR_END_Z",),
        ),
        "outward": ([0.0, 0.0, 1.0], (_FRAME,)),
        "overall": (
            _xx(spec.OVERALL_LENGTH, "CentreOverall"),
            ("OVERALL_LENGTH", *_PRINT),
        ),
        "overall_nominal": (spec.OVERALL_LENGTH, ("OVERALL_LENGTH",)),
        "overall_from": ("grip_end", _GRIP_END),
    },
    precision={"overall": _P["CentreOverall"]},
)
requirement(
    "grip",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.GRIP_DIA),),
    requirements=("dia", "length"),
    fields={
        "at": ([0.0, 0.0, 0.0], _GRIP_END),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (_xx(spec.GRIP_DIA, "GripDia"), ("GRIP_DIA", *_PRINT)),
        "nominal_dia": (spec.GRIP_DIA, ("GRIP_DIA",)),
        "length": (_xx(spec.GRIP_LENGTH, "GripLength"), ("GRIP_LENGTH", *_PRINT)),
        "length_nominal": (spec.GRIP_LENGTH, ("GRIP_LENGTH",)),
        "stock_dia": (spec.STOCK_DIA, ("STOCK_DIA",)),
    },
    precision={"dia": _P["GripDia"], "length": _P["GripLength"]},
)
requirement(
    "neck",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.STANDOFF_DIA),),
    requirements=("dia",),
    fields=_turned_fields(
        spec.STANDOFF_DIA,
        spec.GRIP_LENGTH,
        spec.SHOULDER_Z,
        "StandoffDia",
        ("STANDOFF_DIA", "GRIP_LENGTH", "SHOULDER_Z"),
    ),
    precision={"dia": _P["StandoffDia"]},
)
requirement(
    "shoulder",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), spec.SHOULDER_Z),),
    requirements=("station",),
    fields=_station_fields(spec.SHOULDER_Z, "Shoulder", ("SHOULDER_Z",)),
    precision={"station": _P["Shoulder"]},
)
# The seat: note 1's matched fit, .0000-.0013 clearance in every keyed bore.
# Its ``dia`` is the window that fit leaves over the bores' printed limits
# (the largest bore less the most clearance, to the smallest bore), the
# traveler's acceptance band; the sheet prints Ø.376 SEE NOTE 1.
requirement(
    "seat",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.SEAT_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, spec.SHOULDER_Z], ("SHOULDER_Z",)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (
            [spec.SEAT_DIA_MIN, spec.SEAT_DIA],
            ("SEAT_DIA_MIN", "SEAT_DIA", "SEAT_CLEARANCE_MM"),
        ),
        "nominal_dia": (spec.SEAT_DIA, ("SEAT_DIA",)),
        "length_nominal": (spec.SEAT_LENGTH, ("SEAT_LENGTH",)),
        "clearance": (list(spec.SEAT_CLEARANCE_MM), ("SEAT_CLEARANCE_MM",)),
        "bores": ([spec.BORE_MIN_MM, spec.BORE_MAX_MM], ("BORE_MIN_MM", "BORE_MAX_MM")),
        "mates": (spec.SEAT_MATES_TEXT, ("SEAT_MATES_TEXT",)),
        "callout": (spec.SEAT_NOTE_FLAG, ("SEAT_NOTE_FLAG", "SHEET_NOTES")),
    },
    precision={"dia": 4},
)
requirement(
    "seat_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), spec.SEAT_END_Z),),
    requirements=("station",),
    fields=_station_fields(spec.SEAT_END_Z, "SeatEnd", ("SEAT_END_Z",)),
    precision={"station": _P["SeatEnd"]},
)
requirement(
    "pilot",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.PILOT_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, spec.SEAT_END_Z], ("SEAT_END_Z",)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (_xx(spec.PILOT_DIA, "PilotDia"), ("PILOT_DIA", *_PRINT)),
        "nominal_dia": (spec.PILOT_DIA, ("PILOT_DIA",)),
        "length_nominal": (
            spec.PILOT_END_Z - spec.SEAT_END_Z,
            ("PILOT_END_Z", "SEAT_END_Z"),
        ),
    },
    precision={"dia": _P["PilotDia"]},
)
requirement(
    "pilot_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), spec.PILOT_END_Z),),
    requirements=("station",),
    fields=_station_fields(spec.PILOT_END_Z, "PilotEnd", ("PILOT_END_Z",)),
    precision={"station": _P["PilotEnd"]},
)
requirement(
    "relief",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.RELIEF_DIA),),
    requirements=("dia",),
    fields=_turned_fields(
        spec.RELIEF_DIA,
        spec.PILOT_END_Z,
        spec.RELIEF_END_Z,
        "ReliefDia",
        ("RELIEF_DIA", "PILOT_END_Z", "RELIEF_END_Z"),
    ),
    precision={"dia": _P["ReliefDia"]},
)
# The relief's end is the thread's step, facing the grip (outward -Z).
requirement(
    "relief_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -spec.RELIEF_END_Z),),
    requirements=("station",),
    fields=_station_fields(-spec.RELIEF_END_Z, "ReliefEnd", ("RELIEF_END_Z",)),
    precision={"station": _P["ReliefEnd"]},
)
# The thread: single-pointed 1/4-28 UNF, class 2A by the title block, from
# the relief to the end; its schematic major cylinder carries it.
requirement(
    "thread",
    kind="external_thread",
    faces=(CylinderFace(spec.THREAD_MAJOR),),
    requirements=("designation",),
    fields={
        "at": ([0.0, 0.0, spec.RELIEF_END_Z], ("RELIEF_END_Z",)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "designation": (spec.THREAD_CALLOUT, ("THREAD_CALLOUT",)),
        "pitch_nominal": (spec.THREAD_PITCH, ("THREAD_PITCH",)),
        "length_nominal": (spec.THREAD_LENGTH, ("THREAD_LENGTH",)),
    },
)
requirement(
    "tail_centre",
    kind="centre_hole",
    faces=(ConeFace(spec.CENTRE_HALF_ANGLE_DEG),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, spec.ARBOR_END_Z], ("ARBOR_END_Z",)),
        "axis": ([0.0, 0.0, -1.0], (_FRAME,)),
        "dia": (_xx(spec.TAIL_CENTRE_DIA, "TailCentreDia"), ("TAIL_CENTRE_DIA", *_PRINT)),
        "dia_nominal": (spec.TAIL_CENTRE_DIA, ("TAIL_CENTRE_DIA",)),
        "angle_deg": (spec.CENTRE_INCLUDED_ANGLE_DEG, ("CENTRE_INCLUDED_ANGLE_DEG",)),
        "depth_ref": (
            spec.centre_depth_mm(spec.TAIL_CENTRE_DIA),
            ("TAIL_CENTRE_DIA", "centre_depth_mm"),
        ),
        "wall_min": (spec.TAIL_CENTRE_WALL_MIN, ("TAIL_CENTRE_WALL_MIN",)),
    },
    precision={"dia": _P["TailCentreDia"]},
)
# The shoulder's relief groove (detail A): Ø and width at .XX, both roots
# the sharp-nose tool's R.004 MAX.
_GROOVE_FAR = spec.SHOULDER_Z + spec.SHOULDER_GROOVE_WIDTH
_GROOVE_ROOT = spec.SHOULDER_GROOVE_DIA / 2.0 + spec.SHOULDER_GROOVE_R
requirement(
    "shoulder_groove",
    kind="groove",
    faces=(
        CylinderFace(spec.SHOULDER_GROOVE_DIA),
        PlanarFace((0.0, 0.0, -1.0), -_GROOVE_FAR),
        TorusFace(
            _GROOVE_ROOT,
            spec.SHOULDER_GROOVE_R,
            (0.0, 0.0, spec.SHOULDER_Z + spec.SHOULDER_GROOVE_R),
        ),
        TorusFace(
            _GROOVE_ROOT,
            spec.SHOULDER_GROOVE_R,
            (0.0, 0.0, _GROOVE_FAR - spec.SHOULDER_GROOVE_R),
        ),
    ),
    requirements=("dia", "width", "corner_r_max"),
    fields={
        "at": ([0.0, 0.0, spec.SHOULDER_Z], ("SHOULDER_Z",)),
        "dia": (
            _xx(spec.SHOULDER_GROOVE_DIA, "ShoulderGrooveDia"),
            ("SHOULDER_GROOVE_DIA", *_PRINT),
        ),
        "dia_nominal": (spec.SHOULDER_GROOVE_DIA, ("SHOULDER_GROOVE_DIA",)),
        "width": (
            _xx(spec.SHOULDER_GROOVE_WIDTH, "ShoulderGrooveWidth"),
            ("SHOULDER_GROOVE_WIDTH", *_PRINT),
        ),
        "width_nominal": (spec.SHOULDER_GROOVE_WIDTH, ("SHOULDER_GROOVE_WIDTH",)),
        "corner_r_max": (spec.SHOULDER_GROOVE_R, ("SHOULDER_GROOVE_R", "CORNER_R_SUFFIX")),
    },
    precision={"dia": _P["ShoulderGrooveDia"], "width": _P["ShoulderGrooveWidth"]},
)
requirement(
    "seat_end_root",
    kind="fillet",
    faces=(
        TorusFace(
            spec.PILOT_DIA / 2.0 + spec.SEAT_END_R,
            spec.SEAT_END_R,
            (0.0, 0.0, spec.SEAT_END_Z + spec.SEAT_END_R),
        ),
    ),
    requirements=("radius_max",),
    fields={
        "at": ([0.0, 0.0, spec.SEAT_END_Z], ("SEAT_END_Z",)),
        "radius_max": (spec.SEAT_END_R, ("SEAT_END_R", "CORNER_R_SUFFIX")),
    },
)
# The keyseat (end view): S from its floor to the seat's far side at .001
# with its explicit band, the width a reference (note 1: cut to the bonded
# key, its clearance), the end radius's centre set from the shoulder at .XX,
# the floor corners R.004 MAX. ``at`` is the end radius's centre on the floor.
requirement(
    "keyseat",
    kind="keyseat",
    faces=(
        PlanarFace((1.0, 0.0, 0.0), spec.KEYSEAT_FLOOR_OFFSET),
        PlanarFace((0.0, 1.0, 0.0), -spec.KEYSEAT_WIDTH / 2.0),
        PlanarFace((0.0, -1.0, 0.0), -spec.KEYSEAT_WIDTH / 2.0),
        CylinderFace(spec.KEYSEAT_WIDTH),
    ),
    requirements=("s", "end_set", "corner_r_max"),
    fields={
        "at": (
            [spec.KEYSEAT_FLOOR_OFFSET, 0.0, spec.KEY_END_Z],
            ("KEYSEAT_FLOOR_OFFSET", "KEY_END_Z"),
        ),
        "s": (
            limits(spec.KEYSEAT_S, _P["KeyseatS"], spec.KEYSEAT_S_BAND, unit=spec.UNIT),
            ("KEYSEAT_S", "KEYSEAT_S_BAND", *_PRINT),
        ),
        "s_nominal": (spec.KEYSEAT_S, ("KEYSEAT_S",)),
        "width_ref": (spec.KEYSEAT_WIDTH, ("KEYSEAT_WIDTH", "DIMENSION_PREFIXES")),
        "end_set": (_xx(spec.KEY_END_SET, "KeyseatEndSet"), ("KEY_END_SET", *_PRINT)),
        "end_set_nominal": (spec.KEY_END_SET, ("KEY_END_SET",)),
        "end_set_from": ("shoulder", ("SHOULDER_Z",)),
        "end_set_axis": ("z", (_FRAME,)),
        "corner_r_max": (spec.KEYSEAT_CORNER_R, ("KEYSEAT_CORNER_R", "CORNER_R_SUFFIX")),
        "floor_nominal": (spec.KEYSEAT_FLOOR_OFFSET, ("KEYSEAT_FLOOR_OFFSET",)),
        "cut_length_nominal": (spec.KEYSEAT_CUT_LENGTH, ("KEYSEAT_CUT_LENGTH",)),
        "key": (spec.KEY_NUMBER, ("KEY_NUMBER",)),
        "key_clearance": (list(spec.KEY_CLEARANCE_MM), ("KEY_CLEARANCE_MM",)),
        "callout": (spec.SEAT_NOTE_FLAG, ("SEAT_NOTE_FLAG", "SHEET_NOTES")),
    },
    precision={"s": _P["KeyseatS"], "end_set": _P["KeyseatEndSet"]},
)
# The witness flat on the grip (note 2: in the keyseat's setup): its across
# from the grip's far side at .XXX, its length from the neck's step at .XX.
# ``at`` is the flat's end wall on the axis plane.
requirement(
    "flat_witness",
    kind="flat",
    faces=(
        PlanarFace((1.0, 0.0, 0.0), spec.WITNESS_FLAT_X),
        PlanarFace((0.0, 0.0, 1.0), spec.WITNESS_FLAT_START_Z),
    ),
    requirements=("across", "length"),
    fields={
        "at": (
            [spec.WITNESS_FLAT_X, 0.0, spec.WITNESS_FLAT_START_Z],
            ("WITNESS_FLAT_X", "WITNESS_FLAT_START_Z"),
        ),
        "across": (
            _xx(spec.WITNESS_FLAT_ACROSS, "WitnessFlatAcross"),
            ("WITNESS_FLAT_ACROSS", *_PRINT),
        ),
        "across_nominal": (spec.WITNESS_FLAT_ACROSS, ("WITNESS_FLAT_ACROSS",)),
        "length": (
            _xx(spec.WITNESS_FLAT_LENGTH, "WitnessFlatLength"),
            ("WITNESS_FLAT_LENGTH", *_PRINT),
        ),
        "length_nominal": (spec.WITNESS_FLAT_LENGTH, ("WITNESS_FLAT_LENGTH",)),
        "callout": (spec.FLAT_NOTE_FLAG, ("FLAT_NOTE_FLAG", "SHEET_NOTES")),
    },
    precision={"across": _P["WitnessFlatAcross"], "length": _P["WitnessFlatLength"]},
)

# Sheet metres. The 2.98 arbor at 3:1 spans 227 mm of the B sheet, its grip
# end right; the end view from the thread end stands left of it at the same
# scale and height (third-angle), the keyseat's width between the two.
# The two views stand .011 further apart than for the 2.58 arbor, so the
# end view's keyseat callouts clear the thread end (Codjiflo round 1 on
# #3940). Detail A (_arbor_root_detail) stands right of the grip's end over the
# isometric, which sits above the title block, the note block lower left.
# Nothing stands in the field below the title block's top (0.066).
SHEET_SCALE = (3.0, 1.0)
SIDE_SCALE = (3, 1)
ISO_SCALE = (1, 1)
SIDE_CENTER = (0.2133, 0.170)
END_CENTER = (0.039, 0.170)
ISO_CENTER = (0.375, 0.105)
NOTES_XY = (0.020, 0.060)
ISO_NOTE_XY = (0.345, 0.080)
# Detail A at 4:1, over the grip's end.
DETAIL = RootDetail(
    spec=spec,
    source=str(SOURCE),
    scale=(4, 1),
    center=(0.368, 0.230),
    side_scale=SIDE_SCALE[0] / SIDE_SCALE[1],
)

# Side view, above the arbor: each diameter's text stands off its own step's
# dimension line (TEXT_GAP) on one side, at a rise over the grip's top. A
# text that reaches over a neighbouring step's dimension line stands above
# that line's own text, so no line strikes it. At the tail face the thread's
# line stands on the threaded step itself, its designation toward the head,
# low, and the tail centre's line outside the face, its callout toward the
# tail and above: the two never share a line (machinist reviews of farms
# 20261113T090619426Z and 20261113T171903293Z), and the end view's
# concentric circles carry no designation. The relief's, toward the tail,
# stands over the thread's text; the seat's and the pilot's toward the head
# in a staircase over the keyseat end's set (KEYSEAT_END_SET_RISE), the
# pilot's highest. The standoff's stands at its step's middle: at the
# shoulder its dimension line crossed the keyseat end set's outside arrow
# (machinist review of farm 20261113T071241685Z).
TOWARD_HEAD = 1.0
TOWARD_TAIL = -1.0
TEXT_GAP = 0.003
DIA_TEXT: dict[str, tuple[float, float, float]] = {
    # name: (model station z mm, side, rise over the grip's top, m)
    "ThreadDia": (spec.ARBOR_END_Z, TOWARD_HEAD, 0.011),
    "TailCentreDia": (spec.ARBOR_END_Z, TOWARD_TAIL, 0.028),
    "ReliefDia": (spec.RELIEF_END_Z, TOWARD_TAIL, 0.021),
    "PilotDia": (spec.PILOT_END_Z, TOWARD_HEAD, 0.036),
    "SeatDia": (spec.SEAT_END_Z, TOWARD_HEAD, 0.023),
    "StandoffDia": ((spec.GRIP_LENGTH + spec.SHOULDER_Z) / 2.0, TOWARD_HEAD, 0.014),
    "GripDia": (0.0, TOWARD_TAIL, 0.014),
}
# The keyseat end's set: its short text toward the head, past the shoulder's
# extension line and over the standoff, so its dimension line runs away from
# the seat's Ø leader (on the tail side it crossed that leader: machinist
# review of farm 20261129T171344244Z), just over the grip's top.
KEYSEAT_END_SET_RUN = 0.0075
KEYSEAT_END_SET_RISE = 0.006
# The witness flat's length: its text over the flat at the same low rise,
# under the standoff's Ø text and clear of the keyseat end's set by the
# shoulder.
FLAT_LENGTH_RISE = 0.006
# Below the arbor: every length a baseline from the grip's end face, the
# shortest nearest, each text at its span's middle (a longer span's
# extension line ends above a nearer tier, so none strikes a text).
LENGTH_SPANS_Z: dict[str, tuple[float, float, int]] = {
    "GripLength": (0.0, spec.GRIP_LENGTH, 1),
    "Shoulder": (0.0, spec.SHOULDER_Z, 2),
    "SeatEnd": (0.0, spec.SEAT_END_Z, 3),
    "PilotEnd": (0.0, spec.PILOT_END_Z, 4),
    "ReliefEnd": (0.0, spec.RELIEF_END_Z, 5),
    "CentreOverall": (0.0, spec.ARBOR_END_Z, 6),
}
LENGTH_BASE = 0.012
LENGTH_TIER = 0.009
# End view: S under the view, the width toward the side view. The width's
# stacked text (.0625 +.0020/.0000 over SEE NOTE 1) runs END_WIDTH_TEXT right
# of its position (farm 20261113T042822797Z's sheet); at END_WIDTH_RUN 0.027
# it reached over the tail centre's dimension line (machinist review r1-r3,
# rule 14), so it stands between the end view and that line. S's stacked text
# (.335 +.000/-.004) prints END_S_TEXT wide, about the span between its
# extension lines, so centred there the floor's extension line struck its
# limits (machinist review of farm 20261113T071241685Z, rule 14): it stands
# outside, right of the floor's.
END_S_DROP = 0.014
END_S_TEXT = 0.026
END_WIDTH_RUN = 0.012
END_WIDTH_RISE = 0.012
END_WIDTH_TEXT = 0.027
# The witness flat's across (.560 over SEE NOTE 2): above the end view, its
# stacked callout clear of the grip's outline.
END_ACROSS_RISE = 0.014
# The keyseat's floor corners (2X R.004 MAX): below the width's text, right
# of the end view's outer circle and left of the tail centre's line.
END_CORNER_RUN = 0.026
END_CORNER_DROP = 0.012
# The tail centre hole lies inside the thread's end, so the side view drew
# its Ø.070 X 60° on two witness ticks off the end face and nothing between
# them (machinist review r1/r3, [dwg.views.sections], #4689). A broken-out
# window at the thread end opens the hole: the closed spline below (inches
# along the axis from the tail face, negative toward the head; inches up)
# stays inside the thread's Ø.25 and reaches .015 past the face so the
# hole's mouth reads open. The
# view looks at the keyseat (+X), and the part's nearest point there is the
# grip's full Ø.61, so a cut GRIP_DIA / 2 deep from it ends on the axis
# plane, the centre sketch's plane, where TailCentreDia's witnesses start.
CENTRE_WINDOW_IN = (
    (-0.100, 0.0),
    (-0.085, 0.060),
    (-0.040, 0.085),
    (0.015, 0.075),
    (0.025, 0.0),
    (0.015, -0.075),
    (-0.040, -0.085),
    (-0.085, -0.060),
)
CENTRE_WINDOW_DEPTH = spec.GRIP_DIA / 2.0
if spec.GRIP_DIA <= max(spec.STANDOFF_DIA, spec.SEAT_DIA, spec.PILOT_DIA, spec.THREAD_MAJOR):
    raise AssertionError("the grip is no longer the arbor's largest diameter")
if max(abs(y) for _z, y in CENTRE_WINDOW_IN) * spec.INCH >= spec.THREAD_MAJOR_MIN / 2.0:
    raise AssertionError("the centre-hole window reaches the thread's outline")
if -min(z for z, _y in CENTRE_WINDOW_IN) * spec.INCH <= spec.centre_depth_mm(
    spec.TAIL_CENTRE_DIA
):
    raise AssertionError("the centre-hole window stops short of the hole's point")
# Owner ruling 2026-12-20 on #4689 (option B, "accept and print the note"),
# declared as exception RV-04 (cad/config/exceptions/
# dt-cone-gear-tl-keyed-arbor.yaml): the keyseat's round end may break into
# the shoulder's relief groove or leave a thin web before it, both harmless;
# detail A says so on a leader to
# the end's apex. The note stands upper left of the detail's crop, under
# the border and left of the groove's Ø.34 text.
KEYSEAT_RUNOUT_NOTE = "KEYSEAT END MAY\nRUN INTO GROOVE"
KEYSEAT_RUNOUT_NOTE_XY = (0.296, 0.262)


def _sheet_points(
    adapter: Any,
    view: Any,
    points_mm: dict[str, tuple[float, float, float]],
    label: str,
) -> dict[str, tuple[float, float]]:
    names = list(points_mm)
    projected = model_points_in_view(
        adapter,
        view,
        [tuple(value / 1000.0 for value in points_mm[name]) for name in names],
        label=label,
        names=names,
    )
    return dict(zip(names, projected, strict=True))


def _side_keep(adapter: Any, side: Any) -> dict[str, tuple[float, float]]:
    """Every side-view dimension's text position from the projected model."""
    top = spec.GRIP_DIA / 2.0
    points = {
        **{f"{name}@": (0.0, 0.0, z) for name, (z, _side, _rise) in DIA_TEXT.items()},
        **{
            f"{name}@": (0.0, 0.0, (a + b) / 2.0)
            for name, (a, b, _tier) in LENGTH_SPANS_Z.items()
        },
        "top": (0.0, top, 0.0),
        "bottom": (0.0, -top, 0.0),
        "head": (0.0, 0.0, 0.0),
        "tail": (0.0, 0.0, spec.ARBOR_END_Z),
        "keyend": (0.0, 0.0, spec.KEY_END_Z),
        "flat": (0.0, 0.0, (spec.WITNESS_FLAT_START_Z + spec.GRIP_LENGTH) / 2.0),
        "shoulder": (0.0, 0.0, spec.SHOULDER_Z),
    }
    sheet = _sheet_points(adapter, side, points, "keyed arbor side stations")
    top_y, bottom_y = sheet["top"][1], sheet["bottom"][1]
    if top_y <= bottom_y:
        raise RuntimeError("the side view does not draw model +Y up")
    outward = math.copysign(1.0, sheet["head"][0] - sheet["tail"][0])
    keep: dict[str, tuple[float, float]] = {}
    for name, (_z, toward, rise) in DIA_TEXT.items():
        x = sheet[f"{name}@"][0] + toward * outward * TEXT_GAP
        keep[name] = (x, top_y + rise)
    for name, (_a, _b, tier) in LENGTH_SPANS_Z.items():
        keep[name] = (
            sheet[f"{name}@"][0],
            bottom_y - LENGTH_BASE - (tier - 1) * LENGTH_TIER,
        )
    keep["KeyseatEndSet"] = (
        sheet["shoulder"][0] + outward * KEYSEAT_END_SET_RUN,
        top_y + KEYSEAT_END_SET_RISE,
    )
    keep["WitnessFlatLength"] = (sheet["flat"][0], top_y + FLAT_LENGTH_RISE)
    if set(keep) & set(DETAIL_NAMES):
        raise AssertionError("a detail-A dimension is laid out in the side view")
    return keep


def _end_keep(adapter: Any, end: Any) -> dict[str, tuple[float, float]]:
    """The keyseat's S under the end view, its width toward the side view,
    its floor corners' radius under the width, the witness flat's across
    above the view."""
    radius = spec.SEAT_DIA / 2.0
    z = spec.SEAT_END_Z
    sheet = _sheet_points(
        adapter,
        end,
        {
            "keyseat": (radius, 0.0, z),
            "far": (-radius, 0.0, z),
            "floor": (spec.KEYSEAT_FLOOR_OFFSET, 0.0, z),
            "centre": (0.0, 0.0, z),
            "bottom": (0.0, -spec.GRIP_DIA / 2.0, z),
            "top": (0.0, spec.GRIP_DIA / 2.0, z),
            "flat": (spec.WITNESS_FLAT_X, 0.0, z),
            "grip_far": (-spec.GRIP_DIA / 2.0, 0.0, z),
        },
        "end view keyseat",
    )
    if sheet["keyseat"][0] <= sheet["far"][0]:
        raise RuntimeError(
            "the end view draws the keyseat away from the side view: "
            f"keyseat {sheet['keyseat']}, far side {sheet['far']}"
        )
    return {
        "KeyseatS": (
            sheet["floor"][0] + TEXT_GAP + END_S_TEXT / 2.0,
            sheet["bottom"][1] - END_S_DROP,
        ),
        "KeyseatWidth": (
            sheet["keyseat"][0] + END_WIDTH_RUN,
            sheet["centre"][1] + END_WIDTH_RISE,
        ),
        "KeyseatCornerR": (
            sheet["keyseat"][0] + END_CORNER_RUN,
            sheet["centre"][1] - END_CORNER_DROP,
        ),
        "WitnessFlatAcross": (
            (sheet["flat"][0] + sheet["grip_far"][0]) / 2.0,
            sheet["top"][1] + END_ACROSS_RISE,
        ),
    }


def _set_affixes(adapter: Any, annotations: list[Any]) -> None:
    """Each DIMENSION_PREFIXES / DIMENSION_SUFFIXES text, read back
    (draw_pd_transgear_thumbnut's countersink form)."""
    wanted = {
        (name, part): text
        for part, table in ((1, spec.DIMENSION_PREFIXES), (2, spec.DIMENSION_SUFFIXES))
        for name, text in table.items()
    }
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        for (target, part), text in list(wanted.items()):
            if target != name:
                continue
            display = _early_bound(
                _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(),
                "IDisplayDimension",
            )
            display.SetText(part, text)
            if str(display.GetText(part) or "") != text:
                raise RuntimeError(f"keyed arbor {name} text {text!r} did not persist")
            del wanted[(target, part)]
    if wanted:
        raise RuntimeError(f"keyed arbor affixes not applied: {sorted(wanted)}")
    rebuild_drawing(adapter, label="keyed arbor centre-hole affixes")


@_telemetry.traced("keyed_arbor.break_out_centre_hole")
def _break_out_centre_hole(adapter: Any, side: Any) -> None:
    """Cut CENTRE_WINDOW_IN out of the side view to the axis plane, read back."""
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    native = _early_bound(side, "IView")
    sheet = model_points_in_view(
        adapter,
        side,
        [
            (0.0, y * spec.INCH / 1000.0, (spec.ARBOR_END_Z + z * spec.INCH) / 1000.0)
            for z, y in CENTRE_WINDOW_IN
        ],
        label="centre-hole window",
    )
    if not ddoc.ActivateView(view_name(adapter, side)):
        raise RuntimeError("failed to activate the side view for the centre-hole window")
    draw.ClearSelection2(True)
    points = sheet_to_sketch(adapter, side, [*sheet, sheet[0]])
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        spline = manager.CreateSpline(
            double_array([value for point in points for value in point[:3]])
        )
    finally:
        manager.AddToDB = previous
    if spline is None:
        raise RuntimeError("failed to sketch the centre-hole window")
    selection = _early_bound(draw.SelectionManager, "ISelectionMgr")
    data = selection.CreateSelectData()
    data.View = native
    if not _early_bound(spline, "ISketchSegment").Select4(False, data):
        raise RuntimeError("failed to select the centre-hole window")
    if ddoc.CreateBreakOutSection(CENTRE_WINDOW_DEPTH / 1000.0) is not True:
        raise RuntimeError("the centre-hole broken-out section was refused")
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="centre-hole broken-out window")
    count = int(native.GetBreakOutSectionCount())
    if count != 1:
        raise RuntimeError(f"side view holds {count} broken-out sections, not 1")
    _telemetry.info(
        f"centre-hole window cut {CENTRE_WINDOW_DEPTH:.3f} mm deep from the grip's top"
    )


@_telemetry.traced("keyed_arbor.keyseat_runout_note")
def _add_keyseat_runout_note(adapter: Any, detail: Any) -> None:
    """KEYSEAT_RUNOUT_NOTE on a leader detail A owns, its tip on the apex of
    the keyseat's round end, toward the shoulder."""
    tip = model_point_in_view(
        adapter,
        detail,
        (
            spec.SEAT_DIA / 2.0 / 1000.0,
            0.0,
            (spec.KEY_END_Z - spec.KEYSEAT_WIDTH / 2.0) / 1000.0,
        ),
        label="detail A keyseat end",
    )
    add_leader_note(
        adapter,
        KEYSEAT_RUNOUT_NOTE,
        text_xy=KEYSEAT_RUNOUT_NOTE_XY,
        attach_xy=tip,
        view=detail,
        label="keyseat run-out note",
    )
    _telemetry.info(
        f"keyseat run-out note: tip ({tip[0] * 1000:.2f}, {tip[1] * 1000:.2f}) mm"
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open keyed arbor source", adapter.open_model(str(SOURCE)))
    required = (
        "Number",
        "Material Specification",
        "Finish",
        "Quantity",
        "Manufacturing Notes",
        "Isometric View Note",
    )
    read_required_properties(
        adapter.currentModel, ("Revision", "Title", *required), required=required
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
            0: "Keyed Cone Gear Cutting Arbor Drawing",
            1: "Harmonic Analyzer shop tooling drawing",
            2: "Harmonic Analyzer Project",
            3: f"keyed tooth-cutting arbor; low-carbon steel; {spec.PART_NUMBER}",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    side = place_view(adapter, str(SOURCE), "*Right", *SIDE_CENTER, scale=SIDE_SCALE)
    end = place_view(adapter, str(SOURCE), "*Front", *END_CENTER, scale=SIDE_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    for view in (side, end, iso):
        set_hidden_lines_removed(adapter, view)

    end_annotations = curate_view_dimensions(
        adapter,
        end,
        keep=_end_keep(adapter, end),
        view_label="end",
        dimensions_by_feature=spec.DRAWING_DIMENSIONS,
    )
    side_annotations = curate_view_dimensions(
        adapter,
        side,
        keep=_side_keep(adapter, side),
        view_label="side",
        dimensions_by_feature=spec.DRAWING_DIMENSIONS,
    )
    annotations = [*side_annotations, *end_annotations]
    detail = place_detail(adapter, DETAIL)
    set_hidden_lines_removed(adapter, detail)
    annotations += dimension_then_crop(adapter, DETAIL, detail)
    assert_imported_precision(adapter, annotations, spec.DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, annotations, dict(spec.CALLOUTS_BELOW))
    set_dimension_callouts(
        adapter, annotations, dict(spec.CALLOUTS_ABOVE), location="above"
    )
    _set_affixes(adapter, annotations)
    set_dimension_text(adapter, annotations, dict(spec.DIMENSION_TEXT))
    _break_out_centre_hole(adapter, side)
    mark_and_label(adapter, DETAIL, detail, side, SHEET_SCALE)
    _add_keyseat_runout_note(adapter, detail)
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Keyed Cone Gear Cutting Arbor Drawing",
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

r"""Create the manufacturing drawing for MHA-DT-03-TL-07, the round cutting arbor.

Shop tooling (issue #2356; owner ruling 2026-11-20, Option 2). The keyed
arbor's sheet (``draw_dt_cone_gear_tl_keyed_arbor``) without its keyseat and
centre holes: the side view draws the arbor as it lies in the lathe (rule
11), every diameter on its own step, every length a baseline from the grip's
end face with the overall tying the thread's end (rule 10). No end view: with
no keyseat it would only repeat the side view's diameters as concentric
circles. One note states the seat's matched fit. Detail A
(``_arbor_root_detail``) enlarges the shoulder's relief groove and the
seat's end root.
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import place_view

import _telemetry
import dt_cone_gear_tl_round_arbor_spec as spec
from _arbor_root_detail import (
    DETAIL_NAMES,
    RootDetail,
    _crop,
    _view_dimension_names,
    detail_keep,
    mark_and_label,
    place_detail,
)
from _check import check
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
    set_dimension_text,
)
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_torus import TorusFace
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import limits
from _printed_tolerance import printed_band_mm
from _session import run_build

MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cone_gear_tl_round_arbor"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)

# Sheet metres. The 2.33 arbor at 3:1 spans 178 mm of the B sheet, its grip
# end right (the keyed arbor's side view); detail A stands right of the grip
# end over the isometric, which sits above the title block, the note block
# lower left. Nothing stands in the field below the title block's top (0.066).
SHEET_SCALE = (3.0, 1.0)
SIDE_SCALE = (3, 1)
ISO_SCALE = (1, 1)
SIDE_CENTER = (0.190, 0.170)
ISO_CENTER = (0.375, 0.105)
NOTES_XY = (0.020, 0.060)
ISO_NOTE_XY = (0.345, 0.080)
# Detail A at 5:1 (the smaller seat fills the keyed arbor's 4:1 crop), at
# the keyed arbor's place.
DETAIL = RootDetail(
    spec=spec,
    source=str(SOURCE),
    scale=(5, 1),
    center=(0.366, 0.222),
    side_scale=SIDE_SCALE[0] / SIDE_SCALE[1],
)
# Detail A callout offsets (sheet metres, relative to the crop circle).
# Kept local to this sheet so _arbor_root_detail callers do not re-key:
# Ø.22 stands outside the crop's right edge at mid-height (clear of the crop
# arc and border), and 2X R.004 MAX sits above the crop's upper left so its
# leader enters the open groove mouth to the upper-right root without
# crossing Ø.22's dimension line or the shoulder geometry.
DETAIL_DIA_RUN = 0.011
DETAIL_ROOTS_RUN = 0.0045
DETAIL_ROOTS_RISE = 0.010

# Side view, above the arbor: each diameter's text stands off its own step's
# dimension line (TEXT_GAP) on one side, at a rise over the grip's top (the
# keyed arbor's layout). A text that reaches over a neighbouring step's
# dimension line stands above that line's own text, so no line strikes it:
# the thread's designation beyond the arbor's end (toward the tail), low, so
# the relief's dimension line beside it strikes no text; the relief's toward
# the tail above it, high enough that its UNDER THREAD ROOT row clears the
# thread's designation; the seat's and the pilot's toward the head in a
# staircase, the pilot's highest; the standoff's at its step's middle.
TOWARD_HEAD = 1.0
TOWARD_TAIL = -1.0
TEXT_GAP = 0.003
DIA_TEXT: dict[str, tuple[float, float, float]] = {
    # name: (model station z mm, side, rise over the grip's top, m)
    "ThreadDia": (spec.ARBOR_END_Z, TOWARD_TAIL, 0.011),
    "ReliefDia": (spec.RELIEF_END_Z, TOWARD_TAIL, 0.030),
    "PilotDia": (spec.PILOT_END_Z, TOWARD_HEAD, 0.036),
    "SeatDia": (spec.SEAT_END_Z, TOWARD_HEAD, 0.023),
    "StandoffDia": ((spec.GRIP_LENGTH + spec.SHOULDER_Z) / 2.0, TOWARD_HEAD, 0.014),
    "GripDia": (0.0, TOWARD_TAIL, 0.014),
}
# Below the arbor: every length a baseline from the grip's end face, the
# shortest nearest, each text at its span's middle (a longer span's
# extension line ends above a nearer tier, so none strikes a text).
LENGTH_SPANS_Z: dict[str, tuple[float, float, int]] = {
    "GripLength": (0.0, spec.GRIP_LENGTH, 1),
    "Shoulder": (0.0, spec.SHOULDER_Z, 2),
    "SeatEnd": (0.0, spec.SEAT_END_Z, 3),
    "PilotEnd": (0.0, spec.PILOT_END_Z, 4),
    "ReliefEnd": (0.0, spec.RELIEF_END_Z, 5),
    "Overall": (0.0, spec.ARBOR_END_Z, 6),
}
LENGTH_BASE = 0.012
LENGTH_TIER = 0.009

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame (axis +Z through origin; the grip's end face at z = 0 is the
# length datum every printed station runs from; the thread's end at
# ARBOR_END_Z). The diameters tile the arbor end to end: the grip (outer), the
# Ø.40 neck, the seat (a REF matched to T024's bore, note 1), the pilot, the
# thread relief and the #8-32 thread blank (its class 2A major, ASME B1.1, the
# title block's THREADS UNC/UNF CLASS 2A/2B). The shoulder relief groove cuts
# into the seat at the shoulder; the seat's end root is a fillet at its step
# to the pilot. The groove's floor and the pilot share Ø.22: each selector
# names the station its face spans.
# The sheet's one manufacturing note, the seat's matched fit.
DRAWING_NOTES = spec.SHEET_NOTES
_P = spec.DRAWING_PRECISION_BY_NAME
_U = spec.UNIT
_Z = [0.0, 0.0, 1.0]
_ON_AXIS = [0.0, 0.0, 0.0]
# The thread runs from the relief's end to the arbor's end, both printed .XX
# stations from the grip's end face: its length holds both bands.
_XX = printed_band_mm(2, unit=_U)
_THREAD_SPAN_BAND = (spec.THREAD_LENGTH - 2.0 * _XX, spec.THREAD_LENGTH + 2.0 * _XX)
part_metadata(
    model_sources=("SECTIONS", "SHOULDER_Z", "OVERALL_LENGTH"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("SECTIONS",)),
        "outward": ([0.0, 0.0, -1.0], ("SECTIONS",)),
    },
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), spec.ARBOR_END_Z),),
    requirements=("length",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": spec.ARBOR_END_Z},
            ("ARBOR_END_Z",),
        ),
        "outward": (_Z, ("ARBOR_END_Z",)),
        "length": (
            limits(spec.OVERALL_LENGTH, _P["Overall"], unit=_U),
            ("OVERALL_LENGTH", "UNIT", "DRAWING_PRECISION_BY_NAME"),
        ),
        "length_nominal": (spec.OVERALL_LENGTH, ("OVERALL_LENGTH",)),
        "length_from": ("datum_end", ("OVERALL_LENGTH",)),
    },
    precision={"length": _P["Overall"]},
)
requirement(
    "shoulder",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), spec.SHOULDER_Z),),
    requirements=("station",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": spec.SHOULDER_Z},
            ("SHOULDER_Z",),
        ),
        "outward": (_Z, ("SHOULDER_Z",)),
        "station": (
            limits(spec.SHOULDER_Z, _P["Shoulder"], unit=_U),
            ("SHOULDER_Z", "UNIT", "DRAWING_PRECISION_BY_NAME"),
        ),
        "station_nominal": (spec.SHOULDER_Z, ("SHOULDER_Z",)),
        "station_from": ("datum_end", ("SHOULDER_Z",)),
    },
    precision={"station": _P["Shoulder"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(spec.GRIP_DIA),),
    requirements=("dia", "length"),
    fields={
        "axis": (_Z, ("SECTIONS",)),
        "at": (_ON_AXIS, ("SECTIONS",)),
        "span": ([0.0, spec.GRIP_LENGTH], ("GRIP_LENGTH",)),
        "dia": (
            limits(spec.GRIP_DIA, _P["GripDia"], unit=_U),
            ("GRIP_DIA", "UNIT", "DRAWING_PRECISION_BY_NAME"),
        ),
        "dia_nominal": (spec.GRIP_DIA, ("GRIP_DIA",)),
        "length": (
            limits(spec.GRIP_LENGTH, _P["GripLength"], unit=_U),
            ("GRIP_LENGTH", "UNIT", "DRAWING_PRECISION_BY_NAME"),
        ),
        "length_nominal": (spec.GRIP_LENGTH, ("GRIP_LENGTH",)),
        "length_from": ("datum_end", ("GRIP_LENGTH",)),
    },
    precision={"dia": _P["GripDia"], "length": _P["GripLength"]},
)
requirement(
    "step_neck",
    kind="diameter",
    faces=(CylinderFace(spec.STANDOFF_DIA),),
    requirements=("dia",),
    fields={
        "axis": (_Z, ("SECTIONS",)),
        "at": (_ON_AXIS, ("SECTIONS",)),
        "span": ([spec.GRIP_LENGTH, spec.SHOULDER_Z], ("GRIP_LENGTH", "SHOULDER_Z")),
        "dia": (
            limits(spec.STANDOFF_DIA, _P["StandoffDia"], unit=_U),
            ("STANDOFF_DIA", "UNIT", "DRAWING_PRECISION_BY_NAME"),
        ),
        "dia_nominal": (spec.STANDOFF_DIA, ("STANDOFF_DIA",)),
    },
    precision={"dia": _P["StandoffDia"]},
)
# The seat: note 1's matched fit, .0000-.0013 clearance to T024's bore. Its
# ``dia`` is the window that fit leaves over the bore's printed limits (the
# largest bore less the most clearance, to the smallest bore), the
# traveler's acceptance band: any seat in it slides in any T024 bore inside
# its limits with .0000-.0013 clearance. The sheet prints Ø.251 SEE NOTE 1.
requirement(
    "step_seat",
    kind="diameter",
    faces=(CylinderFace(spec.SEAT_DIA),),
    requirements=("dia",),
    fields={
        "axis": (_Z, ("SECTIONS",)),
        "at": (_ON_AXIS, ("SECTIONS",)),
        "span": ([spec.SHOULDER_Z, spec.SEAT_END_Z], ("SHOULDER_Z", "SEAT_END_Z")),
        "dia": (
            [spec.SEAT_DIA_MIN, spec.SEAT_DIA],
            ("SEAT_DIA_MIN", "SEAT_DIA", "SEAT_CLEARANCE_MM", "SEAT_CLEARANCE_TEXT"),
        ),
        "dia_nominal": (spec.SEAT_DIA, ("SEAT_DIA",)),
        "mate": (spec.BLANK.number, ("BLANK", "SEAT_MATE_TEXT")),
        "callout": (spec.SEAT_NOTE_FLAG, ("SEAT_NOTE_FLAG", "CALLOUTS_BELOW")),
        "note": (spec.SHEET_NOTES, ("SHEET_NOTES",)),
    },
    precision={"dia": 4},
)
requirement(
    "step_pilot",
    kind="diameter",
    faces=(
        CylinderFace(
            spec.PILOT_DIA, contains_z_mm=(spec.SEAT_END_Z + spec.PILOT_END_Z) / 2.0
        ),
    ),
    requirements=("dia",),
    fields={
        "axis": (_Z, ("SECTIONS",)),
        "at": (_ON_AXIS, ("SECTIONS",)),
        "span": ([spec.SEAT_END_Z, spec.PILOT_END_Z], ("SEAT_END_Z", "PILOT_END_Z")),
        "dia": (
            limits(spec.PILOT_DIA, _P["PilotDia"], unit=_U),
            ("PILOT_DIA", "UNIT", "DRAWING_PRECISION_BY_NAME"),
        ),
        "dia_nominal": (spec.PILOT_DIA, ("PILOT_DIA",)),
        "callout": (spec.CALLOUTS_BELOW["PilotDia"], ("CALLOUTS_BELOW",)),
    },
    precision={"dia": _P["PilotDia"]},
)
requirement(
    "step_relief",
    kind="diameter",
    faces=(CylinderFace(spec.RELIEF_DIA),),
    requirements=("dia",),
    fields={
        "axis": (_Z, ("SECTIONS",)),
        "at": (_ON_AXIS, ("SECTIONS",)),
        "span": (
            [spec.PILOT_END_Z, spec.RELIEF_END_Z],
            ("PILOT_END_Z", "RELIEF_END_Z"),
        ),
        "dia": (
            limits(spec.RELIEF_DIA, _P["ReliefDia"], unit=_U),
            ("RELIEF_DIA", "UNIT", "DRAWING_PRECISION_BY_NAME"),
        ),
        "dia_nominal": (spec.RELIEF_DIA, ("RELIEF_DIA",)),
        "callout": (spec.RELIEF_CALLOUT, ("RELIEF_CALLOUT",)),
    },
    precision={"dia": _P["ReliefDia"]},
)
requirement(
    "step_thread",
    kind="diameter",
    faces=(CylinderFace(spec.THREAD_MAJOR),),
    requirements=("dia", "thread_length"),
    fields={
        "axis": (_Z, ("SECTIONS",)),
        "at": (_ON_AXIS, ("SECTIONS",)),
        "span": (
            [spec.RELIEF_END_Z, spec.ARBOR_END_Z],
            ("RELIEF_END_Z", "ARBOR_END_Z"),
        ),
        "dia": (
            [spec.THREAD_MAJOR_MIN, spec.THREAD_MAJOR_MAX],
            ("THREAD_MAJOR_MIN", "THREAD_MAJOR_MAX"),
        ),
        "dia_nominal": (spec.THREAD_MAJOR, ("THREAD_MAJOR",)),
        "thread": (spec.THREAD_CALLOUT, ("THREAD_CALLOUT",)),
        "thread_length": (
            list(_THREAD_SPAN_BAND),
            ("THREAD_LENGTH", "RELIEF_END_Z", "OVERALL_LENGTH", "UNIT"),
        ),
        "thread_length_nominal": (spec.THREAD_LENGTH, ("THREAD_LENGTH",)),
        "thread_end": ("far_end", ("THREAD_LENGTH_EXPRESSION",)),
        "thread_process": ("single_point", ("THREAD_CALLOUT",)),
    },
    precision={"dia": 4, "thread_length": _P["ReliefEnd"]},
)
requirement(
    "groove",
    kind="groove",
    faces=(
        CylinderFace(
            spec.SHOULDER_GROOVE_DIA,
            contains_z_mm=spec.SHOULDER_Z + spec.SHOULDER_GROOVE_WIDTH / 2.0,
        ),
    ),
    requirements=("dia", "width", "corner_radius_max"),
    fields={
        "axis": (_Z, ("SECTIONS",)),
        "at": (_ON_AXIS, ("SECTIONS",)),
        "span": (
            [spec.SHOULDER_Z, spec.SHOULDER_Z + spec.SHOULDER_GROOVE_WIDTH],
            ("SHOULDER_Z", "SHOULDER_GROOVE_WIDTH"),
        ),
        "dia": (
            limits(spec.SHOULDER_GROOVE_DIA, _P["ShoulderGrooveDia"], unit=_U),
            ("SHOULDER_GROOVE_DIA", "UNIT", "DRAWING_PRECISION_BY_NAME"),
        ),
        "dia_nominal": (spec.SHOULDER_GROOVE_DIA, ("SHOULDER_GROOVE_DIA",)),
        "width": (
            limits(spec.SHOULDER_GROOVE_WIDTH, _P["ShoulderGrooveWidth"], unit=_U),
            ("SHOULDER_GROOVE_WIDTH", "UNIT", "DRAWING_PRECISION_BY_NAME"),
        ),
        "width_nominal": (spec.SHOULDER_GROOVE_WIDTH, ("SHOULDER_GROOVE_WIDTH",)),
        "corner_radius_max": (
            spec.SHOULDER_GROOVE_R,
            ("SHOULDER_GROOVE_R", "CORNER_R_SUFFIX", "CALLOUTS_ABOVE"),
        ),
    },
    precision={
        "dia": _P["ShoulderGrooveDia"],
        "width": _P["ShoulderGrooveWidth"],
        "corner_radius_max": _P["ShoulderGrooveR"],
    },
)
requirement(
    "fillet_seat_end",
    kind="fillet",
    faces=(TorusFace(spec.PILOT_DIA / 2.0 + spec.SEAT_END_R, spec.SEAT_END_R),),
    requirements=("radius_max",),
    fields={
        "axis": (_Z, ("SECTIONS",)),
        "at": ([0.0, 0.0, spec.SEAT_END_Z], ("SEAT_END_Z",)),
        "radius_max": (spec.SEAT_END_R, ("SEAT_END_R", "CORNER_R_SUFFIX")),
        "radius_nominal": (spec.SEAT_END_R, ("SEAT_END_R",)),
    },
    precision={"radius_max": _P["SeatEndR"]},
)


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
        "shoulder": (0.0, 0.0, spec.SHOULDER_Z),
    }
    sheet = _sheet_points(adapter, side, points, "round arbor side stations")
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
    if set(keep) & set(DETAIL_NAMES):
        raise AssertionError("a detail-A dimension is laid out in the side view")
    return keep


def _detail_keep_adjusted(
    detail: RootDetail,
    base_keep: dict[str, tuple[float, float]],
) -> dict[str, tuple[float, float]]:
    """Relocate Detail A's groove Ø and root radius clear of each other."""
    cx, cy = detail.center
    crop = detail.crop_radius
    outward = math.copysign(1.0, base_keep["ShoulderGrooveR"][0] - cx)
    return {
        **base_keep,
        "ShoulderGrooveDia": (cx + outward * (crop + DETAIL_DIA_RUN), cy),
        "ShoulderGrooveR": (
            cx - outward * DETAIL_ROOTS_RUN,
            cy + crop + DETAIL_ROOTS_RISE,
        ),
    }


def _dimension_then_crop_detail(
    adapter: Any, detail: RootDetail, view: Any
) -> list[Any]:
    """Import and curate Detail A's dimensions with adjusted positions, then crop."""
    keep = _detail_keep_adjusted(detail, detail_keep(adapter, detail, view))
    if set(keep) != set(DETAIL_NAMES):
        raise AssertionError("detail A's layout and its dimensions disagree")
    annotations = curate_view_dimensions(
        adapter,
        view,
        keep=keep,
        view_label="arbor detail",
        dimensions_by_feature=detail.spec.DRAWING_DIMENSIONS,
    )
    _crop(adapter, detail, view)
    lost = sorted(set(keep) - set(_view_dimension_names(adapter, view)))
    if lost:
        raise RuntimeError(f"arbor detail lost {lost} to its crop")
    return annotations


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open round arbor source", adapter.open_model(str(SOURCE)))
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
            0: "Round Cutting Arbor Drawing",
            1: "Harmonic Analyzer shop tooling drawing",
            2: "Harmonic Analyzer Project",
            3: f"round tooth-cutting arbor; low-carbon steel; {spec.PART_NUMBER}",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    side = place_view(adapter, str(SOURCE), "*Right", *SIDE_CENTER, scale=SIDE_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    for view in (side, iso):
        set_hidden_lines_removed(adapter, view)

    annotations = curate_view_dimensions(
        adapter,
        side,
        keep=_side_keep(adapter, side),
        view_label="side",
        dimensions_by_feature=spec.DRAWING_DIMENSIONS,
    )
    detail = place_detail(adapter, DETAIL)
    set_hidden_lines_removed(adapter, detail)
    annotations += _dimension_then_crop_detail(adapter, DETAIL, detail)
    assert_imported_precision(adapter, annotations, spec.DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, annotations, dict(spec.CALLOUTS_BELOW))
    set_dimension_callouts(
        adapter, annotations, dict(spec.CALLOUTS_ABOVE), location="above"
    )
    set_dimension_text(adapter, annotations, dict(spec.DIMENSION_TEXT))
    mark_and_label(adapter, DETAIL, detail, side, SHEET_SCALE)
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Round Cutting Arbor Drawing",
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

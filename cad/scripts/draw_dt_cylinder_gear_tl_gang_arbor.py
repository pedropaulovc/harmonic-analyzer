r"""Create the manufacturing drawing for MHA-DT-12-TL-04, the gang arbor.

Shop tooling (issue #3891). The side view draws the arbor as it lies on the
lathe (rule 11): every diameter on its own step, every length a baseline from
the grip's end face with the overall tying the thread's end (rule 10), the
tail centre hole in symbol form. One note states the seat's matched fit to
the cylinder gears' bores. Detail A (``_arbor_groove_detail``) enlarges the
shoulder's relief groove; the seat's end keeps the title block's inside
corner.
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import dimension_name, place_view

import _telemetry
import dt_cylinder_gear_tl_gang_arbor_spec as spec
from _arbor_groove_detail import (
    GROOVE_NAMES,
    GrooveDetail,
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
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_points_in_view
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

MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cylinder_gear_tl_gang_arbor"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)

# Feature-export declarations (cad/docs/pipeline/features-travelers.md), in
# the model frame: axis +Z, z = 0 the grip's end face (every length's datum).
# Each station is a face's plane, so the traveler reads every length from the
# grip's end face as the sheet prints it.
_P = spec.DRAWING_PRECISION_BY_NAME
_FRAME = ("build_dt_cylinder_gear_tl_gang_arbor", "__frame__")
_PRINT = ("UNIT", "DRAWING_PRECISION_BY_NAME")
_GRIP_END = ("SECTIONS",)
# The sheet's one note (the seat's fit), as the part's property prints it.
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


part_metadata(
    model_sources=(_FRAME, "SECTIONS", "SHOULDER_Z", "OVERALL_LENGTH"),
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
# The grip: the BS-0's and the lathe's 3-jaw hold it; it runs to the shoulder.
requirement(
    "grip",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.GRIP_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, 0.0], _GRIP_END),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (_xx(spec.GRIP_DIA, "GripDia"), ("GRIP_DIA", *_PRINT)),
        "nominal_dia": (spec.GRIP_DIA, ("GRIP_DIA",)),
        "length_nominal": (spec.GRIP_LENGTH, ("GRIP_LENGTH",)),
        "stock_dia": (spec.STOCK_DIA, ("STOCK_DIA",)),
        "grip_min": (spec.CHUCK_GRIP_MIN, ("CHUCK_GRIP_MIN",)),
        "standoff_min": (spec.CHUCK_STANDOFF_SET, ("CHUCK_STANDOFF_SET",)),
    },
    precision={"dia": _P["GripDia"]},
)
requirement(
    "shoulder",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), spec.SHOULDER_Z),),
    requirements=("station",),
    fields=_station_fields(spec.SHOULDER_Z, "Shoulder", ("SHOULDER_Z",)),
    precision={"station": _P["Shoulder"]},
)
# The seat: note 1's matched fit, .000-.001 clearance in every bore of the
# set. Its ``dia`` is the window that fit leaves over the bores' analysis
# limits (the largest bore less the most clearance, to the smallest bore),
# the traveler's acceptance band; the sheet prints Ø.376 SEE NOTE 1.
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
    fields={
        "at": ([0.0, 0.0, spec.PILOT_END_Z], ("PILOT_END_Z",)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (_xx(spec.RELIEF_DIA, "ReliefDia"), ("RELIEF_DIA", *_PRINT)),
        "nominal_dia": (spec.RELIEF_DIA, ("RELIEF_DIA",)),
        "length_nominal": (
            spec.RELIEF_END_Z - spec.PILOT_END_Z,
            ("RELIEF_END_Z", "PILOT_END_Z"),
        ),
    },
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

# Sheet metres. The 5.95 arbor at 2:1 spans 302 mm of the B sheet, its grip
# end right, high on the sheet so its five length tiers end above the field
# where detail A (lower left, the note block under its label) and the
# isometric (lower right, over the title block) stand. The view's tail end
# stands 59 mm inside the border, room for the centre hole's three-line
# callout toward the tail. The isometric at 1:2 stands below the length
# tiers and left of the grip end's extension line. Nothing stands in the
# field below the title block's top (0.066) right of its left edge (0.216).
SHEET_SCALE = (2.0, 1.0)
SIDE_SCALE = (2, 1)
ISO_SCALE = (1, 2)
SIDE_CENTER = (0.222, 0.200)
ISO_CENTER = (0.335, 0.104)
NOTES_XY = (0.020, 0.045)
ISO_NOTE_XY = (0.300, 0.078)
DETAIL = GrooveDetail(
    spec=spec,
    source=str(SOURCE),
    scale=(4, 1),
    center=(0.170, 0.100),
    side_scale=SIDE_SCALE[0] / SIDE_SCALE[1],
    span_z=spec.DETAIL_SPAN_Z,
)

# Side view, above the arbor: each diameter's text stands off its own step's
# dimension line (TEXT_GAP) on one side, at a rise over the grip's top (the
# keyed arbor's layout). A text that reaches over a neighbouring step's
# dimension line stands above that line's own text, so no line strikes it:
# at the tail face the tail centre's callout toward the tail and the
# thread's designation toward the head over the thread, above the relief's
# text (toward the tail from the relief, over the thread), so the relief's
# line drops clear of the designation; the seat's and the pilot's toward
# the head in a staircase, the pilot's highest.
TOWARD_HEAD = 1.0
TOWARD_TAIL = -1.0
TEXT_GAP = 0.003
DIA_TEXT: dict[str, tuple[float, float, float]] = {
    # name: (model station z mm, side, rise over the grip's top, m)
    "ThreadDia": (spec.ARBOR_END_Z, TOWARD_HEAD, 0.032),
    "TailCentreDia": (spec.ARBOR_END_Z, TOWARD_TAIL, 0.028),
    "ReliefDia": (spec.RELIEF_END_Z, TOWARD_TAIL, 0.021),
    "PilotDia": (spec.PILOT_END_Z, TOWARD_HEAD, 0.036),
    "SeatDia": (spec.SEAT_END_Z, TOWARD_HEAD, 0.023),
    "GripDia": (0.0, TOWARD_TAIL, 0.014),
}
# Below the arbor: every length a baseline from the grip's end face, the
# shortest nearest, each text at its span's middle.
LENGTH_SPANS_Z: dict[str, tuple[float, float, int]] = {
    "Shoulder": (0.0, spec.SHOULDER_Z, 1),
    "SeatEnd": (0.0, spec.SEAT_END_Z, 2),
    "PilotEnd": (0.0, spec.PILOT_END_Z, 3),
    "ReliefEnd": (0.0, spec.RELIEF_END_Z, 4),
    "CentreOverall": (0.0, spec.ARBOR_END_Z, 5),
}
LENGTH_BASE = 0.012
LENGTH_TIER = 0.009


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
    }
    sheet = _sheet_points(adapter, side, points, "gang arbor side stations")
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
    if set(keep) & set(GROOVE_NAMES):
        raise AssertionError("a detail-A dimension is laid out in the side view")
    return keep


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
                raise RuntimeError(f"gang arbor {name} text {text!r} did not persist")
            del wanted[(target, part)]
    if wanted:
        raise RuntimeError(f"gang arbor affixes not applied: {sorted(wanted)}")
    rebuild_drawing(adapter, label="gang arbor centre-hole affixes")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open gang arbor source", adapter.open_model(str(SOURCE)))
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
            0: "Cylinder Gear Gang Arbor Drawing",
            1: "Harmonic Analyzer shop tooling drawing",
            2: "Harmonic Analyzer Project",
            3: f"gang tooth-cutting arbor; low-carbon steel; {spec.PART_NUMBER}",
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
    annotations += dimension_then_crop(adapter, DETAIL, detail)
    assert_imported_precision(adapter, annotations, spec.DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, annotations, dict(spec.CALLOUTS_BELOW))
    set_dimension_callouts(
        adapter, annotations, dict(spec.CALLOUTS_ABOVE), location="above"
    )
    _set_affixes(adapter, annotations)
    set_dimension_text(adapter, annotations, dict(spec.DIMENSION_TEXT))
    mark_and_label(adapter, DETAIL, detail, side, SHEET_SCALE)
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cylinder Gear Gang Arbor Drawing",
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

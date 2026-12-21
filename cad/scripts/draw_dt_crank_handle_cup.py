r"""Create the curated machinist drawing for MHA-DT-40, the crank handle cup.

Owner ruling 2026-12-20 (#4694): a steel cup glued in the crank handle
MHA-DT-08's end, its rim flush with the end face; MHA-DT-32's shoulder runs
in the #15 hole in its floor and the slotted head sits inside it.  The end
view carries only its centre mark and the cutting plane; the longitudinal
section A-A is the cup's length view (drawing-guidelines.md rule 9 (show
internal shape in solid lines)) and takes every dimension: OD, bore, depth,
length, the floor's drilled hole and the floor corner's single MAX limit.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_crank_handle_cup.py dt-crank-handle-cup
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import (
    auto_center_marks,
    dimension_name,
    place_view,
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
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _section_axis import create_section_axis_centerline, position_section_caption
from _session import run_build
import _telemetry
from dt_crank_handle_cup_notes import (
    BORE_CALLOUT,
    DEPTH_CALLOUT,
    FLOOR_HOLE_CALLOUT,
    LENGTH_CALLOUT,
    OUTER_DIA_CALLOUT,
)
from dt_crank_handle_cup_spec import (
    BORE_DIA,
    DEPTH,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    FLOOR_HOLE_DIA,
    FLOOR_HOLE_DRILL,
    FLOOR_HOLE_MOUTH_BREAK_MAX,
    FLOOR_MIN,
    FLOOR_THICKNESS,
    INSIDE_CORNER_R_MAX,
    LENGTH,
    OUTER_DIA,
    UNIT,
    WALL_MIN,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_crank_handle_cup"]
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

# Ø.410 x .245 at 5:1 reads 52 x 31 on the sheet; the R.012 corner 1.5.
SHEET_SCALE = (5.0, 1.0)
VIEW_SCALE = (5, 1)
ISO_SCALE = (2, 1)
END_CENTER = (0.065, 0.160)
SECTION_CENTER = (0.205, 0.160)
ISO_CENTER = (0.365, 0.205)
CAPTION_XY = (0.205, 0.098)
ISO_NOTE_POS = (0.355, 0.160)

_S = VIEW_SCALE[0] / 1000.0
OUTER_R = OUTER_DIA * _S / 2.0  # 0.026
HALF_LENGTH = LENGTH * _S / 2.0  # 0.0156
# A-A arrows point right (looking along model -Z): local +X runs right, so
# the bottom face (x=0) is the section's left edge and the rim its right.
BOTTOM_X = SECTION_CENTER[0] - HALF_LENGTH
RIM_X = SECTION_CENTER[0] + HALF_LENGTH

SECTION_KEEP = {
    # The OD left of the section, its callout under the value.
    "OuterDia": (BOTTOM_X - 0.034, SECTION_CENTER[1]),
    # The floor hole and the bore right of the section, the smaller nearer,
    # each block centred between its arrows so its line breaks round it and
    # neither crosses the other's extension lines.
    "FloorHoleDia": (RIM_X + 0.033, SECTION_CENTER[1]),
    "BoreDia": (RIM_X + 0.088, SECTION_CENTER[1]),
    # The length below the section, its floor callout under it, clear of the
    # depth's extension lines; the depth above the section.
    "Length": (SECTION_CENTER[0], SECTION_CENTER[1] - OUTER_R - 0.012),
    "Depth": (RIM_X - DEPTH * _S / 2.0, SECTION_CENTER[1] + OUTER_R + 0.024),
    # The floor corner's value right of the rim, outside the part, between the
    # bore's extension line and the hole's arrow: its leader runs in through
    # the open rim to the corner and crosses no hatch.
    "InsideCornerR": (RIM_X + 0.015, SECTION_CENTER[1] + 0.016),
}
DIMENSION_CALLOUTS = {
    "OuterDia": OUTER_DIA_CALLOUT,
    "BoreDia": BORE_CALLOUT,
    "FloorHoleDia": FLOOR_HOLE_CALLOUT,
    "Length": LENGTH_CALLOUT,
}
CUT_START = (END_CENTER[0], END_CENTER[1] - OUTER_R - 0.006)
CUT_END = (END_CENTER[0], END_CENTER[1] + OUTER_R + 0.006)


_CAPTION_SCALE_LINE = re.compile(r"[^\r\n]*<VLSCALE[^\r\n]*")


def _drop_section_caption_scale(adapter: Any, section: Any) -> None:
    """Remove the scale line from section A-A's native caption.

    A view states its scale only when it differs from the sheet's
    ([dwg.views.sections]).  The section is drawn at the sheet's 5:1
    (asserted here), yet its native caption prints SCALE 5 : 1; tying the
    view to the sheet scale read back 4:1 on the farm (the retired butt cup,
    d29674e97).  So the caption keeps its label fields and loses only the
    scale line.
    """
    bound = _early_bound(section, "IView")
    ratio = tuple(float(value) for value in bound.ScaleRatio)
    if not math.isclose(ratio[0] / ratio[1], SHEET_SCALE[0] / SHEET_SCALE[1]):
        raise RuntimeError(f"cup section is not at the sheet scale: {ratio}")
    notes = [_early_bound(raw, "INote") for raw in (bound.GetNotes() or ())]
    captions = [
        note for note in notes if "<VLLABEL>" in str(note.PropertyLinkedText or "")
    ]
    if len(captions) != 1:
        raise RuntimeError(f"cup section: expected one caption, found {len(captions)}")
    note = captions[0]
    linked = str(note.PropertyLinkedText or "")
    if "<VLSCALE" not in linked:
        return
    stripped = _CAPTION_SCALE_LINE.sub("", linked).strip("\r\n")
    note.PropertyLinkedText = stripped
    rebuild_drawing(adapter, label="cup section caption without scale")
    after = str(note.PropertyLinkedText or "")
    if after != stripped or "<VLLABEL>" not in after or "SCALE" in str(note.GetText() or ""):
        raise RuntimeError(
            f"cup section caption kept its scale: {after!r} / {note.GetText()!r}"
        )


# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md) in part frame (revolve about +X; the bottom face at
# x=0, the inner floor at x=FLOOR_THICKNESS, the rim at x=LENGTH).  Prints
# nothing.
_P = DRAWING_PRECISION_BY_NAME
_NOTES = "dt_crank_handle_cup_notes"
_SELF = "draw_dt_crank_handle_cup"
part_metadata(
    model_sources=("LENGTH", "DEPTH", "FLOOR_THICKNESS", "OUTER_DIA", "BORE_DIA"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
# The bottom face, the turner's Z0 before the cup is parted off the rod.
requirement(
    "bottom_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": 0.0}, ("LENGTH",)),
        "outward": ([-1.0, 0.0, 0.0], ("LENGTH",)),
    },
)
# The rim, flush with MHA-DT-08's end face: the length from the bottom.
requirement(
    "rim",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), LENGTH),),
    requirements=("length",),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": LENGTH}, ("LENGTH",)),
        "outward": ([1.0, 0.0, 0.0], ("LENGTH",)),
        "length": (
            limits(LENGTH, _P["Length"], unit=UNIT),
            ("LENGTH", "LENGTH_PLACES", "UNIT", (_SELF, "SECTION_KEEP")),
        ),
        "length_nominal": (LENGTH, ("LENGTH",)),
        "length_from": ("bottom_end", ((_SELF, "SECTION_KEEP"),)),
        "length_callout": (LENGTH_CALLOUT, ((_NOTES, "LENGTH_CALLOUT"),)),
    },
    precision={"length": _P["Length"]},
)
requirement(
    "outer",
    kind="outside_cylinder",
    faces=(CylinderFace(OUTER_DIA),),
    requirements=("dia",),
    fields={
        "axis": ([1.0, 0.0, 0.0], ("OUTER_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("OUTER_DIA",)),
        "span": ([0.0, LENGTH], ("LENGTH",)),
        "dia": (
            limits(OUTER_DIA, _P["OuterDia"], unit=UNIT),
            ("OUTER_DIA", "OUTER_DIA_TOL", "UNIT", (_NOTES, "OUTER_DIA_CALLOUT")),
        ),
        "nominal_dia": (OUTER_DIA, ("OUTER_DIA",)),
        "length_nominal": (LENGTH, ("LENGTH",)),
        "wall_min": (WALL_MIN, ("WALL_MIN",)),
    },
    precision={"dia": _P["OuterDia"]},
)
# The bore, flat-bottomed to the floor: its diameter and its depth from the
# rim (an end-play term), the floor corner's single limit.
requirement(
    "bore",
    kind="counterbore",
    faces=(CylinderFace(BORE_DIA),),
    requirements=("dia", "depth", "corner_radius_max"),
    fields={
        "axis": ([-1.0, 0.0, 0.0], ("BORE_DIA",)),
        "at": ([LENGTH, 0.0, 0.0], ("LENGTH",)),
        "dia": (
            limits(BORE_DIA, _P["BoreDia"], unit=UNIT),
            ("BORE_DIA", "BORE_DIA_TOL", "UNIT", (_NOTES, "BORE_CALLOUT")),
        ),
        "dia_nominal": (BORE_DIA, ("BORE_DIA",)),
        "depth": (
            limits(DEPTH, _P["Depth"], unit=UNIT),
            ("DEPTH", "DEPTH_PLACES", "UNIT", (_NOTES, "DEPTH_CALLOUT")),
        ),
        "depth_nominal": (DEPTH, ("DEPTH",)),
        "corner_radius_max": (
            INSIDE_CORNER_R_MAX,
            ("INSIDE_CORNER_R_MAX", "INSIDE_CORNER_R_TOL_TYPE"),
        ),
    },
    precision={
        "dia": _P["BoreDia"],
        "depth": _P["Depth"],
        "corner_radius_max": _P["InsideCornerR"],
    },
)
# The floor, MHA-DT-32's head seat: FLOOR_THICKNESS from the bottom.
requirement(
    "floor",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), FLOOR_THICKNESS),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "x", "value": FLOOR_THICKNESS},
            ("FLOOR_THICKNESS",),
        ),
        "outward": ([1.0, 0.0, 0.0], ("FLOOR_THICKNESS",)),
        "thickness_min": (FLOOR_MIN, ("FLOOR_MIN",)),
    },
)
# The floor's hole: the #15 drill's at DRILLED HOLES, its floor-side mouth
# broken .005 MAX.
requirement(
    "floor_hole",
    kind="hole",
    faces=(CylinderFace(FLOOR_HOLE_DIA),),
    requirements=("dia", "thru"),
    fields={
        "axis": ([1.0, 0.0, 0.0], ("FLOOR_HOLE_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("FLOOR_HOLE_DIA",)),
        "span": ([0.0, FLOOR_THICKNESS], ("FLOOR_THICKNESS",)),
        "dia": (
            drilled_limits(FLOOR_HOLE_DIA, _P["FloorHoleDia"], unit=UNIT),
            ("FLOOR_HOLE_DIA", "FLOOR_HOLE_DIA_MIN", "FLOOR_HOLE_DIA_MAX", "UNIT"),
        ),
        "nominal_dia": (FLOOR_HOLE_DIA, ("FLOOR_HOLE_DIA",)),
        "thru": (True, ((_NOTES, "FLOOR_HOLE_CALLOUT"),)),
        "process": ("drill", ((_NOTES, "FLOOR_HOLE_CALLOUT"),)),
        "drill": (FLOOR_HOLE_DRILL, ("FLOOR_HOLE_DRILL",)),
        "mouth_break_max": (
            FLOOR_HOLE_MOUTH_BREAK_MAX,
            ("FLOOR_HOLE_MOUTH_BREAK_MAX", (_NOTES, "FLOOR_HOLE_CALLOUT")),
        ),
    },
    precision={"dia": _P["FloorHoleDia"]},
)


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open crank-handle-cup source", adapter.open_model(str(SOURCE)))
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
        unit=UNIT,
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Crank Handle Cup Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "crank handle cup; turned steel cup",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # The cup revolves about local +X: *Right is the end view, and a vertical
    # cut through it is the longitudinal section on the profile's Front plane.
    end = place_view(adapter, str(SOURCE), "*Right", *END_CENTER, scale=VIEW_SCALE)
    section = create_section_view(
        adapter,
        end,
        line_start=CUT_START,
        line_end=CUT_END,
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="cup longitudinal section",
    )
    _drop_section_caption_scale(adapter, section)
    position_section_caption(adapter, section, CAPTION_XY, label="cup")
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    for view in (end, section, iso):
        set_hidden_lines_removed(adapter, view)

    annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="longitudinal section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS, location="below")
    set_dimension_callouts(adapter, annotations, {"Depth": DEPTH_CALLOUT}, location="above")
    names = sorted(dimension_name(adapter, a) for a in annotations)
    _telemetry.info(f"cup section dimensions: {names}")
    if not auto_center_marks(adapter, end, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to the cup end view")
    create_section_axis_centerline(adapter, section, length_mm=LENGTH, label="cup axis")

    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_POS)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Crank Handle Cup Manufacturing Drawing",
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

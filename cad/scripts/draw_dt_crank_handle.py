r"""Create the curated machinist drawing for the crank handle.

A turned, ebonized oak grip (book ch. 11).  Owner rulings 2026-12-20 (#4694):
the P4 outline the owner adjusted, its end re-fitted blunter to Ø.440, a 3/16
hole straight through for the MHA-DT-32 shoulder, the nose at Ø.500 bearing
on the loose brass ring MHA-DT-34, and a counterbore in the end that takes
the glued steel cup MHA-DT-40, its rim flush with the end face.

The sheet is plain (user ruling 2026-09-29): no datums, feature-control frames
or basic dimensions, and no general notes.  The longitudinal section A-A,
taken on the end view's vertical centre line, is the handle's length view
(drawing-guidelines.md rule 11 (turned parts read like the lathe)): the
profile, the drilled hole and the counterbore sketch on the Front plane the
section lies in, so their sizes print there: the nose and end diameters, the
overall length that sets the end play, the drill, the counterbore's diameter
and its floor from the nose face.  The grip between is a freeform outline, so
its diameters print in the turning-station table above the section, from the
nose face, read from the same outline the model is built on.  The end view
stands on the section's axis and carries the cutting plane.
The sheet prints decimal inch (#290, ``drawing_unit: in``).

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_crank_handle.py dt-crank-handle
"""

from __future__ import annotations

import argparse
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
from _drawing_dimensions import (
    assert_imported_precision,
    offset_dimension_text,
    set_dimension_callouts,
)
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _general_table import insert_general_table
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_revolved import RevolvedFace
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _section_axis import create_section_axis_centerline, position_section_caption
from _session import run_build
import _telemetry
import dt_crank_handle_spec as spec
from dt_crank_handle_spec import (
    COUNTERBORE_FLOOR_X,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    HANDLE_MAX_DIA,
    NOSE_X,
    OAK_END_X,
    OD_BAND,
    OD_PLACES,
    PEAK_X,
    TABLE_HEADER,
    TABLE_ROWS,
    TABLE_TITLE,
    UNIT,
)
from dt_crank_handle_notes import (
    COUNTERBORE_CALLOUT,
    END_WALL_CALLOUT,
    OVERALL_LENGTH_CALLOUT,
    PIVOT_BORE_CALLOUT,
)

_NOTES = "dt_crank_handle_notes"


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_crank_handle"]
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

# The traveler's requirements (cad/process/dt_crank_handle): the model frame
# is the revolve's, X along the axis from the MHA-DT-34 ring's arm face, the
# nose face at NOSE_X; every station prints from that face.
_P = DRAWING_PRECISION_BY_NAME


def _od(value: float) -> list[float]:
    """An outside diameter's printed limits: three places, +/-.010."""
    return limits(value, OD_PLACES, OD_BAND, unit=UNIT)


def _station(value: float) -> list[float]:
    """A table station's printed limits: two places, the title block's."""
    return limits(value, 2, unit=UNIT)


part_metadata(
    model_sources=("NOSE_X", "WAIST_X", "PEAK_X", "COUNTERBORE_FLOOR_X", "OAK_END_X"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
# The nose face, bearing on the loose MHA-DT-34 ring: the stations' origin.
requirement(
    "nose_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), -NOSE_X),),
    requirements=("plane", "dia"),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": NOSE_X}, ("NOSE_X",)),
        "outward": ([-1.0, 0.0, 0.0], ("NOSE_X",)),
        "dia": (_od(spec.NOSE_DIA), ("NOSE_DIA", "OD_BAND", "OD_PLACES", "UNIT")),
        "dia_nominal": (spec.NOSE_DIA, ("NOSE_DIA",)),
        "bears_on": (spec.RING_NUMBER, ("RING_NUMBER",)),
        "wall_min": (spec.NOSE_WALL_MIN, ("NOSE_WALL_MIN",)),
    },
    precision={"dia": OD_PLACES},
)
# The grip's outline between the faces: the table's stations from the nose
# face and their diameters, the waist and the swell named among them.
_TABLE_SOURCES = ("OUTLINE_IN", "TABLE_STATIONS", "OD_BAND", "UNIT")
requirement(
    "grip",
    kind="profile",
    faces=(RevolvedFace(),),
    requirements=("waist_station", "waist_dia", "peak_station", "peak_dia", "stations"),
    fields={
        "axis": ([1.0, 0.0, 0.0], ("NOSE_X",)),
        "station_from": ("nose_end", ("NOSE_X",)),
        "corners": (
            [
                [PEAK_X, spec.PEAK_R, 0.0],
                [PEAK_X, -spec.PEAK_R, 0.0],
                [PEAK_X, 0.0, spec.PEAK_R],
                [PEAK_X, 0.0, -spec.PEAK_R],
            ],
            ("PEAK_X", "PEAK_R"),
        ),
        "waist_station": (_station(spec.WAIST_STATION), ("WAIST_STATION", "UNIT")),
        "waist_station_nominal": (spec.WAIST_STATION, ("WAIST_STATION",)),
        "waist_dia": (_od(spec.station_dia(spec.WAIST_STATION)), _TABLE_SOURCES),
        "waist_dia_nominal": (spec.station_dia(spec.WAIST_STATION), _TABLE_SOURCES),
        "waist_wall_min": (spec.WAIST_WALL_MIN, ("WAIST_WALL_MIN",)),
        "peak_station": (_station(spec.SWELL_STATION), ("SWELL_STATION", "UNIT")),
        "peak_station_nominal": (spec.SWELL_STATION, ("SWELL_STATION",)),
        "peak_dia": (_od(spec.station_dia(spec.SWELL_STATION)), _TABLE_SOURCES),
        "peak_dia_nominal": (spec.station_dia(spec.SWELL_STATION), _TABLE_SOURCES),
        "stations": (
            [[station, spec.station_dia(station)] for station in spec.TABLE_STATIONS],
            _TABLE_SOURCES,
        ),
        "table_rows": ([list(row) for row in TABLE_ROWS], ("TABLE_ROWS",)),
    },
    precision={
        "waist_station": 2,
        "waist_dia": OD_PLACES,
        "peak_station": 2,
        "peak_dia": OD_PLACES,
    },
)
# The end face, the oak round the MHA-DT-40 cup's rim: its diameter and its
# station from the nose face, the overall length at .XXX (it sets the end
# play).
requirement(
    "end_face",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), OAK_END_X),),
    requirements=("plane", "dia", "station"),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": OAK_END_X}, ("OAK_END_X",)),
        "outward": ([1.0, 0.0, 0.0], ("OAK_END_X",)),
        "dia": (limits(spec.END_DIA, OD_PLACES, unit=UNIT), ("END_DIA", "END_TOL", "OD_PLACES", "UNIT")),
        "dia_nominal": (spec.END_DIA, ("END_DIA",)),
        "station": (
            limits(spec.OVERALL_LENGTH, _P["OverallLength"], unit=UNIT),
            (
                "OVERALL_LENGTH",
                "OVERALL_LENGTH_PLACES",
                "UNIT",
                (_NOTES, "OVERALL_LENGTH_CALLOUT"),
            ),
        ),
        "station_nominal": (spec.OVERALL_LENGTH, ("OVERALL_LENGTH",)),
        "station_from": ("nose_end", ("NOSE_X",)),
        "lip_min": (spec.END_LIP_MIN, ("END_LIP_MIN", (_NOTES, "END_WALL_CALLOUT"))),
    },
    precision={"dia": OD_PLACES, "station": _P["OverallLength"]},
)
# The counterbore MHA-DT-40 is glued in: its diameter at .XXX for the glue
# clearance, its floor from the nose face at .XX (the cup does not bottom).
requirement(
    "counterbore",
    kind="counterbore",
    faces=(CylinderFace(spec.COUNTERBORE_DIA),),
    requirements=("dia", "depth"),
    fields={
        "axis": ([-1.0, 0.0, 0.0], ("COUNTERBORE_DIA",)),
        "at": ([OAK_END_X, 0.0, 0.0], ("OAK_END_X",)),
        "dia": (
            limits(spec.COUNTERBORE_DIA, _P["CounterboreDia"], unit=UNIT),
            ("COUNTERBORE_DIA", "COUNTERBORE_PLACES", "UNIT", (_NOTES, "COUNTERBORE_CALLOUT")),
        ),
        "dia_nominal": (spec.COUNTERBORE_DIA, ("COUNTERBORE_DIA",)),
        "depth": (
            [
                round(spec.COUNTERBORE_DEPTH_MIN, 6),
                round(2.0 * spec.COUNTERBORE_DEPTH - spec.COUNTERBORE_DEPTH_MIN, 6),
            ],
            ("COUNTERBORE_DEPTH", "COUNTERBORE_DEPTH_MIN"),
        ),
        "depth_nominal": (spec.COUNTERBORE_DEPTH, ("COUNTERBORE_DEPTH",)),
        "takes": (spec.CUP_NUMBER, ("CUP_NUMBER", (_NOTES, "COUNTERBORE_CALLOUT"))),
    },
    precision={"dia": _P["CounterboreDia"]},
)
# The counterbore's floor, from the nose face at .XX.
requirement(
    "counterbore_floor",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), COUNTERBORE_FLOOR_X),),
    requirements=("plane", "station"),
    fields={
        "plane": (
            {"frame": "model", "axis": "x", "value": COUNTERBORE_FLOOR_X},
            ("COUNTERBORE_FLOOR_X",),
        ),
        "outward": ([1.0, 0.0, 0.0], ("COUNTERBORE_FLOOR_X",)),
        "station": (
            limits(spec.NOSE_TO_FLOOR, _P["NoseToFloor"], unit=UNIT),
            ("NOSE_TO_FLOOR", "NOSE_TO_FLOOR_PLACES", "UNIT"),
        ),
        "station_nominal": (spec.NOSE_TO_FLOOR, ("NOSE_TO_FLOOR",)),
        "station_from": ("nose_end", ("NOSE_X",)),
    },
    precision={"station": _P["NoseToFloor"]},
)
# The pivot hole: the 3/16 drill's, at DRILLED HOLES, from the counterbore's
# floor through the nose.
requirement(
    "pivot_bore",
    kind="hole",
    faces=(CylinderFace(spec.PIVOT_BORE_DIA),),
    requirements=("dia", "thru"),
    fields={
        "axis": ([-1.0, 0.0, 0.0], ("PIVOT_BORE_DIA",)),
        "at": ([COUNTERBORE_FLOOR_X, 0.0, 0.0], ("COUNTERBORE_FLOOR_X",)),
        "span": ([NOSE_X, COUNTERBORE_FLOOR_X], ("NOSE_X", "COUNTERBORE_FLOOR_X")),
        "dia": (
            drilled_limits(spec.PIVOT_BORE_DIA, _P["PivotBoreDia"], unit=UNIT),
            ("PIVOT_BORE_DIA", "PIVOT_BORE_BAND", "UNIT"),
        ),
        "nominal_dia": (spec.PIVOT_BORE_DIA, ("PIVOT_BORE_DIA",)),
        "thru": (True, ((_NOTES, "PIVOT_BORE_CALLOUT"),)),
        "process": ("drill", ((_NOTES, "PIVOT_BORE_CALLOUT"),)),
        "drill": (spec.PIVOT_BORE_DRILL, ("PIVOT_BORE_DRILL", (_NOTES, "PIVOT_BORE_CALLOUT"))),
        "eccentricity_max": (spec.BORE_ECCENTRICITY, ("BORE_ECCENTRICITY",)),
        "depth_over_dia": (spec.PIVOT_HOLE_DEPTH_OVER_DIA, ("PIVOT_HOLE_DEPTH_OVER_DIA",)),
    },
    precision={"dia": _P["PivotBoreDia"]},
)

# 4:1 gives the grip room for its diameters: the section reads 193 x 87 on
# the sheet.
SHEET_SCALE = (4.0, 1.0)
VIEW_SCALE = (4, 1)
_S = SHEET_SCALE[0] / 1000.0

# Section lays the handle axis horizontal (nose left, end face right),
# centred on the oak extent; the end view shares the axis height.
FRONT_BBOX_CX = (NOSE_X + OAK_END_X) / 2.0
FRONT_CENTER = (0.162, 0.130)
RIGHT_CENTER = (0.362, FRONT_CENTER[1])
# Section caption centred beneath Section A-A, left of the title block.  The
# 1:1 isometric sits above the end view with its label beneath it.
CAPTION_XY = (FRONT_CENTER[0], 0.056)
ISO_CENTER = (RIGHT_CENTER[0], 0.234)
ISO_NOTE_POS = (0.333, 0.204)
# The station table, two station/diameter column pairs, in the open field
# above the section's nose half, under the top border.
TABLE_TOP_LEFT = (0.022, 0.262)
TABLE_PAIRS = 2

# swUserPreferenceIntegerValue_e.swDetailingSectionViewLineStyleDisplay = 542,
# StandardWithConnector = 0 (swconst.tlb R2026x): draw the cutting-plane line
# whole from arrow to arrow (rule 9).
_SECTION_LINE_STYLE_PREFERENCE = 542
_SECTION_LINE_WITH_CONNECTOR = 0
# swAnnotationType_e.swCenterMarkSym: the template auto-places the end view's
# bore centre mark, so only insert one if absent (avoids duplicate-annotation).
_CENTER_MARK_ANNOTATION = 13

END_VIEW_R = HANDLE_MAX_DIA * _S / 2.0


def _front_x(model_x_mm: float) -> float:
    """Sheet X of a model station (x from the arm face) on the section."""
    return FRONT_CENTER[0] + (model_x_mm - FRONT_BBOX_CX) * _S


def _front_y(model_y_mm: float) -> float:
    """Sheet Y of a model height (up from the axis) on the section."""
    return FRONT_CENTER[1] + model_y_mm * _S


# The section's lowest ink: the swell's underside; its highest the swell's top.
_UNDER_SWELL_Y = _front_y(-HANDLE_MAX_DIA / 2.0)
_OVER_SWELL_Y = _front_y(HANDLE_MAX_DIA / 2.0)
FRONT_KEEP = {
    # The nose's diameter left of the nose face, its shelf under the nose.
    "NoseDia": (_front_x(NOSE_X) - 0.004, _front_y(-spec.NOSE_R) - 0.007),
    # The counterbore's diameter nearest the end, its line between the end's
    # extension lines; its text offset below (COUNTERBORE_TEXT_XY). The end's
    # outside it, its value over the upper extension line, so neither line
    # runs through the other's text.
    "CounterboreDia": (_front_x(OAK_END_X) + 0.016, FRONT_CENTER[1]),
    # Its wall statement above its value, both clear of the end view.
    "EndDia": (_front_x(OAK_END_X) + 0.034, _front_y(spec.END_R) + 0.008),
    # The overall length under the section, its text toward the nose so the
    # caption below the middle stays clear of its callout.
    "OverallLength": (_front_x(NOSE_X) + 0.040, _UNDER_SWELL_Y - 0.012),
    # The floor's station over the section, its line clear of the swell.
    "NoseToFloor": (_front_x(NOSE_X) + 0.070, _OVER_SWELL_Y + 0.006),
    # The drill above the section's end half, over the floor's line.
    "PivotBoreDia": (_front_x(OAK_END_X) - 0.020, _OVER_SWELL_Y + 0.024),
}
# The counterbore's three-line bonded-fit callout is too wide for the gap
# between the end face and the end's dimension line: its text moves on an
# OffsetText leader right of the dimension line and under the end view, above
# the title block (the anchor is the Ø line's bottom centre, the callout's
# lines hang under it; 4 mm higher than the two-line block so the third line
# clears the title block).  The leader meets the underline's left end from up
# and left, so it passes left of every line (the first offset put the block
# left of the dimension line and the leader struck MHA-DT-40, run
# 20261221T032113313Z).
COUNTERBORE_TEXT_XY = (_front_x(OAK_END_X) + 0.050, _front_y(-spec.END_R) - 0.024)

DIMENSION_CALLOUTS = {
    "PivotBoreDia": PIVOT_BORE_CALLOUT,
    "OverallLength": OVERALL_LENGTH_CALLOUT,
    "CounterboreDia": COUNTERBORE_CALLOUT,
}
# Above the value: below it the extension line from the end face runs.
DIMENSION_CALLOUTS_ABOVE = {"EndDia": END_WALL_CALLOUT}
CUT_START = (RIGHT_CENTER[0], RIGHT_CENTER[1] - END_VIEW_R - 0.006)
CUT_END = (RIGHT_CENTER[0], RIGHT_CENTER[1] + END_VIEW_R + 0.006)


def table_columns() -> tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]:
    """The station table folded into TABLE_PAIRS station/diameter pairs, read
    down the first pair, then the next."""
    depth = -(-len(TABLE_ROWS) // TABLE_PAIRS)
    header = TABLE_HEADER * TABLE_PAIRS
    rows = tuple(
        tuple(
            cell
            for pair in range(TABLE_PAIRS)
            for cell in (
                TABLE_ROWS[pair * depth + row]
                if pair * depth + row < len(TABLE_ROWS)
                else ("", "")
            )
        )
        for row in range(depth)
    )
    return header, rows


def _drop_sheet_scale_from_caption(adapter: Any, view: Any, *, label: str) -> None:
    """Rule 9: a view prints its scale only when it differs from the sheet's.

    Section A-A runs at the sheet's 4:1, yet its native linked caption carries
    a ``SCALE <VLSCALEV>`` row, so that row goes; the label row keeps its
    native fields.  No scale row: nothing to do.
    """
    if VIEW_SCALE[0] / VIEW_SCALE[1] != SHEET_SCALE[0] / SHEET_SCALE[1]:
        raise AssertionError(f"{label}: section scale differs from the sheet's")
    bound_view = _early_bound(view, "IView")
    notes = [_early_bound(raw, "INote") for raw in (bound_view.GetNotes() or ())]
    captions = [
        note for note in notes if "<VLLABEL>" in str(note.PropertyLinkedText or "")
    ]
    if len(captions) != 1:
        raise RuntimeError(f"{label}: expected one native linked section caption")
    (note,) = captions
    linked = str(note.PropertyLinkedText or "")
    rows = linked.splitlines()
    kept = [row for row in rows if "<VLSCALE" not in row]
    if len(kept) == len(rows):
        return
    if not any("<VLLABEL>" in row for row in kept):
        raise RuntimeError(f"{label}: caption scale shares the label's row: {linked!r}")
    note.PropertyLinkedText = "\r\n".join(kept)
    rebuild_drawing(adapter, label=f"drop {label} caption scale")
    if "<VLSCALE" in str(note.PropertyLinkedText or ""):
        raise RuntimeError(f"{label}: caption scale row did not go: {linked!r}")


def _set_connected_section_lines(drawing_model: Any) -> None:
    """Draw the A-A cutting-plane line whole from arrow to arrow (rule 9)."""
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceInteger(
        _SECTION_LINE_STYLE_PREFERENCE, 0, _SECTION_LINE_WITH_CONNECTOR
    ):
        raise RuntimeError("failed to set connected section cutting line")
    if (
        extension.GetUserPreferenceInteger(_SECTION_LINE_STYLE_PREFERENCE, 0)
        != _SECTION_LINE_WITH_CONNECTOR
    ):
        raise RuntimeError("section cutting-line style did not persist")


def _center_mark_count(view: Any) -> int:
    """Count centre-mark annotations on ``view`` (a bare view answers None)."""
    return len(
        _early_bound(view, "IView").GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ()
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open crank-handle source", adapter.open_model(str(SOURCE)))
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
    drawing_model, sheet = new_project_drawing(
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
            0: "Crank Handle Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "crank handle; turned oak grip; drilled through, cup counterbore, P4 outline",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    _set_connected_section_lines(drawing_model)
    # Sheet-owned text first, while no view on this sheet is active.
    header, rows = table_columns()
    insert_general_table(
        adapter,
        title=TABLE_TITLE,
        header=header,
        rows=rows,
        top_left=TABLE_TOP_LEFT,
        label="crank handle turning stations",
    )
    right = place_view(adapter, str(SOURCE), "*Right", *RIGHT_CENTER, scale=VIEW_SCALE)
    front = create_section_view(
        adapter,
        right,
        line_start=CUT_START,
        line_end=CUT_END,
        view_xy=FRONT_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="crank handle longitudinal section",
    )
    _drop_sheet_scale_from_caption(adapter, front, label="crank handle")
    position_section_caption(adapter, front, CAPTION_XY, label="crank handle")
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 1))
    for view in (front, right, iso):
        set_hidden_lines_removed(adapter, view)
    front.SetDisplayTangentEdges2(0)
    if int(front.GetDisplayTangentEdges2()) != 0:
        raise RuntimeError("failed to hide crank-handle section A-A tangent edges")
    front.UpdateViewDisplayGeometry()

    annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="longitudinal section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS_ABOVE, location="above")
    offset_dimension_text(adapter, annotations, {"CounterboreDia": COUNTERBORE_TEXT_XY})
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    names = sorted(dimension_name(adapter, a) for a in annotations)
    _telemetry.info(f"crank handle section dimensions: {names}")
    rebuild_drawing(adapter, label="crank-handle dimensions")
    create_section_axis_centerline(
        adapter, front, length_mm=OAK_END_X - NOSE_X, label="crank handle axis"
    )
    if _center_mark_count(right) == 0 and not auto_center_marks(
        adapter, right, holes=True, size=0.0025
    ):
        raise RuntimeError("failed to add ASME center mark to crank-handle end view")
    found_marks = _center_mark_count(right)
    if found_marks != 1:
        raise RuntimeError(
            f"expected 1 centre mark on crank-handle end view, found {found_marks}"
        )

    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_POS)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Crank Handle Manufacturing Drawing",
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

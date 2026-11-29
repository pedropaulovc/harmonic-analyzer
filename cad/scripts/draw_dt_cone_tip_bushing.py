r"""Create the machinist drawing for MHA-DT-38, the cone tip bushing.

A turned brass ring (owner decision C1 keyed, 2026-11-09): OD and length at
the title block's .XXX, the bore reamed .0615 for its LOCTITE 638 bonded fit
on the MHA-DT-37 pivot (owner ruling 2026-11-20, #2469).  The MHA-DT-34
ferrule's layout: the end view carries only its centre mark and the cutting
plane; the longitudinal section A-A is the ring's length view
(drawing-guidelines.md rule 9) and takes every dimension, so the bore reads on
cut edges.  The bore's callout names the fit, its compound and the mate
(rule 4).

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_cone_tip_bushing.py dt-cone-tip-bushing
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import auto_center_marks, place_view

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
from _drawing_leader_notes import add_leader_note
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _printed_limits import limits
from _section_axis import create_section_axis_centerline, position_section_caption
from _session import run_build
import _telemetry
from dt_cone_tip_bushing_spec import (
    BORE_CALLOUT,
    BORE_DIA,
    BORE_DIA_BAND,
    BORE_EDGE_BREAK_MAX,
    BORE_EDGE_BREAK_MIN,
    BORE_EDGE_BREAK_NOTE,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    END_CHAMFER,
    END_CHAMFER_CALLOUT,
    ISOMETRIC_VIEW_SCALE,
    LENGTH,
    LENGTH_CALLOUT,
    OUTER_DIA,
    OUTER_DIA_CALLOUT,
    UNIT,
    WALL_WORST,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cone_tip_bushing"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)

# Ø5.8 x 4.1 at 5:1 reads 29 x 20 on the sheet.  The isometric stays 8:1, so
# its label states a real scale; the section, at the sheet's, prints none
# (``_drop_sheet_scale_from_caption``).
SHEET_SCALE = (5.0, 1.0)
VIEW_SCALE = (5, 1)
if tuple(ISOMETRIC_VIEW_SCALE) == VIEW_SCALE:
    raise AssertionError("MHA-DT-38 isometric label would repeat the sheet scale")
END_CENTER = (0.070, 0.165)
SECTION_CENTER = (0.200, 0.165)
ISO_CENTER = (0.355, 0.205)
CAPTION_XY = (0.185, 0.118)
ISO_NOTE_POS = (0.335, 0.160)

_S = VIEW_SCALE[0] / VIEW_SCALE[1] / 1000.0  # model mm -> sheet m
OUTER_R = OUTER_DIA * _S / 2.0
BORE_R = BORE_DIA * _S / 2.0
HALF_LENGTH = LENGTH * _S / 2.0
# A-A's arrows point right, so the section looks along model -Z: local +X runs
# right and the north face (x = LENGTH) is the section's right edge.
NORTH_FACE_X = SECTION_CENTER[0] + HALF_LENGTH

# Measured on the farm sheet (layout audit, run 20261110T001845485Z): a block
# placed inside its extension lines centres on the keep point; one placed
# outside them hangs on a shelf that starts at the keep x, and its rows run
# down from the value, one 3.5 mm text row each (the bore's callout rows).
_ROW = 0.0056
# The last row's baseline.
_BORE_BLOCK_BELOW_KEEP = 0.0038 - len(BORE_CALLOUT.splitlines()) * _ROW
# The OD's two-row block (value, wall) sits between its extension lines left
# of the section.  The bore's block stands above and right of the north face,
# wholly above its upper extension line (the bore edge at 5:1 leaves 7.8 mm
# between them, under the block's ~25 mm), short of the isometric.  The
# length's three-row block is wider than the 20 mm between its extension
# lines, so it stands off to the right under the section, where no extension
# line runs through it (draw_pd_transgear_front_bushing's RingLength).  Round
# 2 (farm run 20261110T035403233Z): the "above" callout lane stored the
# length's stack rows but never printed them, so every callout rides the
# "below" lane that prints.  The chamfer's leg (#2697) stands above the
# section's south corner, its text right of both extension lines so neither
# runs through it (draw_pd_transgear_front_bushing's FrontChamferSize) and its
# rows above the bore's block.
SECTION_KEEP = {
    "OuterDia": (SECTION_CENTER[0] - HALF_LENGTH - 0.030, SECTION_CENTER[1]),
    "BoreDia": (
        NORTH_FACE_X + 0.015,
        SECTION_CENTER[1] + BORE_R + 0.004 - _BORE_BLOCK_BELOW_KEEP,
    ),
    "Length": (NORTH_FACE_X + 0.045, SECTION_CENTER[1] - OUTER_R - 0.022),
    "EndChamferSize": (
        SECTION_CENTER[0] - HALF_LENGTH + END_CHAMFER * _S + 0.004,
        SECTION_CENTER[1] + OUTER_R + 0.028,
    ),
}
DIMENSION_CALLOUTS = {
    "BoreDia": BORE_CALLOUT,
    "OuterDia": OUTER_DIA_CALLOUT,
    "Length": LENGTH_CALLOUT,
    "EndChamferSize": END_CHAMFER_CALLOUT,
}
CUT_START = (END_CENTER[0], END_CENTER[1] - OUTER_R - 0.006)
CUT_END = (END_CENTER[0], END_CENTER[1] + OUTER_R + 0.006)
# Both bore edges' break (owner audit 2026-11-29, inside-corner seats): a
# leader note on the end view, whose open field the section's dimensions
# leave free, its tip on the bore circle's lower-left point, the text down
# and left of the ring, clear of the cutting line's lower arrow and letter.
BORE_BREAK_NOTE_XY = (END_CENTER[0] - 0.050, END_CENTER[1] - 0.025)
if BORE_DIA >= OUTER_DIA:
    raise AssertionError("MHA-DT-38 bore is not inside its OD")

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_dt_cone_tip_bushing: one revolve about model +X; the south face at
# x = 0 is the datum end the length runs from, the north face at x =
# LENGTH). The O.D. and length take the title block's .XXX row, the bore its
# reamed +.0005/.0000 band, each O.D. corner's 45 deg chamfer the .XX row
# (one callout, BOTH ENDS). Each ``span`` is a diameter's model-X extent.
# The declarations print nothing.
# The sheet prints no manufacturing note: every requirement is a dimension,
# its band or its native callout, so the feature manifest's notes are empty.
DRAWING_NOTES = ""
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_cone_tip_bushing"
part_metadata(
    model_sources=("LENGTH", "OUTER_DIA", "BORE_DIA", "END_CHAMFER"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": 0.0}, ("LENGTH",)),
        "outward": ([-1.0, 0.0, 0.0], ("LENGTH",)),
    },
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), LENGTH),),
    requirements=("length",),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": LENGTH}, ("LENGTH",)),
        "outward": ([1.0, 0.0, 0.0], ("LENGTH",)),
        "length": (
            limits(LENGTH, _P["Length"], unit=UNIT),
            ("LENGTH", "UNIT", (_SELF, "SECTION_KEEP")),
        ),
        "length_nominal": (LENGTH, ("LENGTH",)),
        "length_from": ("datum_end", ((_SELF, "SECTION_KEEP"),)),
        "callout": (LENGTH_CALLOUT, ("LENGTH_CALLOUT",)),
    },
    precision={"length": _P["Length"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(OUTER_DIA),),
    requirements=("dia",),
    fields={
        "axis": ([1.0, 0.0, 0.0], ("OUTER_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("OUTER_DIA",)),
        "span": ([0.0, LENGTH], ("LENGTH",)),
        "dia": (
            limits(OUTER_DIA, _P["OuterDia"], unit=UNIT),
            ("OUTER_DIA", "UNIT", (_SELF, "SECTION_KEEP")),
        ),
        "dia_nominal": (OUTER_DIA, ("OUTER_DIA",)),
        "callout": (OUTER_DIA_CALLOUT, ("OUTER_DIA_CALLOUT",)),
    },
    precision={"dia": _P["OuterDia"]},
)
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(BORE_DIA),),
    requirements=("dia", "thru", "edge_break"),
    fields={
        "axis": ([1.0, 0.0, 0.0], ("BORE_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("BORE_DIA",)),
        "span": ([0.0, LENGTH], ("LENGTH",)),
        "dia": (
            limits(BORE_DIA, _P["BoreDia"], BORE_DIA_BAND, unit=UNIT),
            ("BORE_DIA", "BORE_DIA_BAND", "UNIT", (_SELF, "SECTION_KEEP")),
        ),
        "nominal_dia": (BORE_DIA, ("BORE_DIA",)),
        "thru": (True, ("BORE_CALLOUT",)),
        "process": ("ream", ("BORE_CALLOUT",)),
        "wall_min": (WALL_WORST, ("WALL_WORST",)),
        # Both bore edges' hand break (BORE_EDGE_BREAK_NOTE), which the model
        # leaves sharp: a field of the bore, whose face it breaks (a record of
        # its own would claim the bore's face twice).
        "edge_break": (
            [BORE_EDGE_BREAK_MIN, BORE_EDGE_BREAK_MAX],
            ("BORE_EDGE_BREAK_MIN", "BORE_EDGE_BREAK_MAX", "BORE_EDGE_BREAK_NOTE"),
        ),
        "callout": (BORE_CALLOUT, ("BORE_CALLOUT",)),
    },
    precision={"dia": _P["BoreDia"]},
)
for _name, _end, _x in (
    ("chamfer_datum", "datum_end", END_CHAMFER / 2.0),
    ("chamfer_far", "far_end", LENGTH - END_CHAMFER / 2.0),
):
    requirement(
        _name,
        kind="chamfer",
        faces=(ConeFace(45.0, contains_x_mm=_x),),
        requirements=("leg",),
        fields={
            "leg": (
                limits(END_CHAMFER, _P["EndChamferSize"], unit=UNIT),
                ("END_CHAMFER", "UNIT", (_SELF, "SECTION_KEEP")),
            ),
            "leg_nominal": (END_CHAMFER, ("END_CHAMFER",)),
            "angle_deg": (45.0, ("END_CHAMFER_CALLOUT",)),
            "edge_of": ("outer", ("END_CHAMFER_CALLOUT",)),
            "at_end": (_end, ("END_CHAMFER_CALLOUT",)),
            "callout": (END_CHAMFER_CALLOUT, ("END_CHAMFER_CALLOUT",)),
        },
        precision={"leg": _P["EndChamferSize"]},
    )


def _add_bore_break_note(adapter: Any, end: Any) -> Any:
    """The bore edges' break: a leader note owned by the end view, its tip
    on the bore circle where it projects furthest down and left."""
    radius = BORE_DIA / 2000.0
    half = radius * 0.5**0.5
    candidates = model_points_in_view(
        adapter,
        end,
        tuple((0.0, sy * half, sz * half) for sy in (-1.0, 1.0) for sz in (-1.0, 1.0)),
        label="bushing bore circle diagonals",
    )
    tip = min(candidates, key=lambda xy: xy[0] + xy[1])
    note = add_leader_note(
        adapter,
        BORE_EDGE_BREAK_NOTE,
        text_xy=BORE_BREAK_NOTE_XY,
        attach_xy=(tip[0], tip[1]),
        view=end,
        label="bushing bore edge break note",
    )
    _telemetry.info(f"bushing bore break note: candidates={candidates!r} tip={tip!r}")
    return note


def _drop_sheet_scale_from_caption(adapter: Any, section: Any) -> None:
    """SECTION A-A is drawn at the sheet's scale, so its caption prints no
    scale (rule 9).  SolidWorks links a scale line into the native caption of
    a section given its own ratio (``create_section_view`` sets one) whether
    or not it equals the sheet's: farm runs 20261110T001845485Z (8:1) and
    20261110T035403233Z (5:1) both printed it.  The line is removed from the
    caption's linked fields (draw_pd_transgear_disc_hub's recipe)."""
    native = _early_bound(section, "IView")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if abs(ratio[0] / ratio[1] - SHEET_SCALE[0] / SHEET_SCALE[1]) > 1e-9:
        raise RuntimeError(
            f"MHA-DT-38 section A-A is not at the sheet scale: {ratio!r}"
        )
    captions = []
    for raw_note in native.GetNotes() or ():
        note = _early_bound(raw_note, "INote")
        linked_text = str(note.PropertyLinkedText or "")
        if "<VLLABEL>" in linked_text:
            captions.append((note, linked_text))
    if len(captions) != 1:
        raise RuntimeError(
            f"expected one MHA-DT-38 section caption, found {len(captions)}"
        )
    note, linked_text = captions[0]
    _telemetry.info(f"MHA-DT-38 section A-A caption fields {linked_text!r}")
    if "<VLSCALE" not in linked_text:
        return
    wanted = caption_without_scale(linked_text)
    note.PropertyLinkedText = wanted
    rebuild_drawing(adapter, label="MHA-DT-38 section caption without scale")
    if str(note.PropertyLinkedText or "") != wanted:
        raise RuntimeError("MHA-DT-38 section caption fields did not persist")


def caption_without_scale(linked_text: str) -> str:
    """The caption's label line (``<VLNAME>`` and ``<VLLABEL>``) alone; any
    other field layout fails loud rather than print the scale."""
    lines = [
        line for line in linked_text.replace("\r\n", "\n").split("\n") if line.strip()
    ]
    kept = [line for line in lines if "<VLSCALE" not in line]
    if (
        len(lines) - len(kept) != 1
        or len(kept) != 1
        or "<VLNAME>" not in kept[0]
        or "<VLLABEL>" not in kept[0]
    ):
        raise RuntimeError(f"caption scale line is not separable: {linked_text!r}")
    return kept[0]


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open cone-tip-bushing source", adapter.open_model(str(SOURCE)))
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
            0: "Cone Tip Bushing Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "cone tip bushing; turned brass ring",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # The ring revolves about local +X: *Right is the end view, and a vertical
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
        label="bushing longitudinal section",
    )
    _drop_sheet_scale_from_caption(adapter, section)
    position_section_caption(adapter, section, CAPTION_XY, label="bushing")
    iso = place_view(
        adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISOMETRIC_VIEW_SCALE
    )
    for view in (end, section, iso):
        set_hidden_lines_removed(adapter, view)

    annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="longitudinal section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # Places and the bore's band are authored on the part; the sheet only
    # proves the import kept them.
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS, location="below")
    rebuild_drawing(adapter, label="MHA-DT-38 dimensions")
    if not auto_center_marks(adapter, end, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to the bushing end view")
    create_section_axis_centerline(
        adapter, section, length_mm=LENGTH, label="bushing axis"
    )
    _add_bore_break_note(adapter, end)

    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_POS)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cone Tip Bushing Manufacturing Drawing",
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

r"""Create the manufacturing drawing for the magnifying-wheel drum (MHA-MG-10).

Run with SolidWorks open::

    uv run python cad\scripts\draw_mg_wheel_drum.py mg-wheel-drum
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

import _telemetry
from _check import check
from _com import _early_bound
from _paths import CAD_ROOT
from _session import run_build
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
    move_model_dimension,
    set_dimension_callouts,
)
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _section_axis import create_section_axis_centerline, position_section_caption
from solidworks_mcp.adapters.solidworks.drawing import dimension_name
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import drilled_limits, limits
from mg_wheel_drum_geom import WALL_WORST
from mg_wheel_drum_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    DRUM_BORE,
    DRUM_BORE_CHAMFER,
    DRUM_BORE_CHAMFER_LIMITS,
    DRUM_BORE_DRILL,
    DRUM_LEN,
    DRUM_OD,
    UNIT,
)
from solidworks_mcp.adapters.solidworks.drawing import place_view

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["mg_wheel_drum"]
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

# A Ø19.5 x 9 ring at 3:1: the face view, the longitudinal section A-A and
# the isometric sit on one row midway between the top border and the title
# block (top at about 65 mm), with no general note left to anchor
# (drawing-guidelines.md rule 7 (notes: few, flagged, never a method)).
# A-A replaces the plain side view so the bore's two mouth chamfers, which
# the drum seats over the MHA-MG-05 spigot's root with, show and carry their
# size (drawing-guidelines.md rule 9: show internal shape in section).
SHEET_SCALE = (3.0, 1.0)
VIEW_SCALE = (3, 1)
FRONT_CENTER = (0.100, 0.155)
SECTION_CENTER = (0.230, 0.155)
ISO_CENTER = (0.365, 0.155)
_S = VIEW_SCALE[0] / VIEW_SCALE[1] / 1000.0
# A-A's cutting line runs up the face view's vertical centreline, past the
# O.D. at each end; its caption stands under the section, above the title
# block.
_OD_HALF = DRUM_OD / 2.0 * _S
CUT_START = (FRONT_CENTER[0], FRONT_CENTER[1] - _OD_HALF - 0.006)
CUT_END = (FRONT_CENTER[0], FRONT_CENTER[1] + _OD_HALF + 0.006)
CAPTION_XY = (SECTION_CENTER[0], 0.094)
_SECTION_LEFT = SECTION_CENTER[0] - DRUM_LEN / 2.0 * _S
_SECTION_RIGHT = SECTION_CENTER[0] + DRUM_LEN / 2.0 * _S
_BORE_TOP = SECTION_CENTER[1] + DRUM_BORE / 2.0 * _S

DRAWING_PRECISION_BY_NAME = {
    name: digits
    for names in DRAWING_PRECISION.values()
    for name, digits in names.items()
}

# Both diameters import on the face view, where every diameter line runs
# through the centre: two would cross there. The bore keeps the face view;
# the O.D. is a donor there and moves onto A-A, left of the ring, clear of
# the chamfer's block on the right.  The bore's two-line callout stands up
# and right of the face view, far enough right that its leader runs in on a
# slant, clear of A-A's cutting line up the centreline; the length's
# one-line callout hangs under the section, above its caption, so the two
# text blocks never share a row.  The length's block is wider than the ring
# (about 76 mm), so it stands LEFT of the section's extension lines rather
# than centred between them.
_RECESS_BLOCK_HALF = 0.039
FRONT_KEEP = {
    "DrumOd": (0.060, 0.090),
    "DrumBore": (0.175, 0.228),
}
# The mouth chamfer's leg on A-A's upper bore corner at the right-hand face:
# its dimension line inside the bore's mouth under the corner, its value and
# two callout rows right of the face, short of the isometric.
SECTION_KEEP = {
    "DrumLen": (_SECTION_LEFT - 0.004 - _RECESS_BLOCK_HALF, 0.112),
    "BoreChamferSize": (_SECTION_RIGHT + 0.012, _BORE_TOP - 0.006),
}
OD_ON_SECTION = (_SECTION_LEFT - 0.030, SECTION_CENTER[1])


# Each size names its mate once, on its own callout (rules 4 and 7): the
# drilled bore (owner ruling 2026-11-24, fit audit question 17) is made
# first, and the wheel spigot is turned to slide in it and bonded, so this
# sheet names the spigot as made to the bore and prints no acceptance (the
# spigot's sheet, MHA-MG-05 note 2, carries the bonded fit's clearance);
# the length's third place (the title block's .XXX) sets the drum's stack
# on that spigot; the mouth chamfer's minimum clears the spigot's root
# radius (owner audit 2026-11-29, inside-corner seats), at both ends so the
# drum goes on either way round. Seating against the boss and the
# front-face recess are the assembly's drum-bonded step, not part-sheet text.
BORE_CHAMFER_CALLOUT = "X 45° BOTH ENDS\nCLEARS MHA-MG-05 SPIGOT ROOT"
DIMENSION_CALLOUTS = {
    "DrumBore": f"{DRUM_BORE_DRILL} DRILL THRU\nMHA-MG-05 SPIGOT IS TURNED TO THIS BORE",
    "DrumLen": "SETS STACK ON MHA-MG-05 SPIGOT",
    "BoreChamferSize": BORE_CHAMFER_CALLOUT,
}

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_mg_wheel_drum: the Front-plane annulus extruded mid-plane, axis +Z
# through the origin; the -Z face is the datum end the length runs from).
# The length takes the title block's .XXX row, the O.D. its .XX row (on the
# printed .77, round the exact wire-seat model value), the bore its 1/2
# drill under the DRILLED HOLES row, each bore mouth's 45 deg chamfer its
# single .005 MIN with the title block's edge-break chamfer over it (one
# native feature on both mouths, so one requirement holds both cone faces).
# Each ``span`` is a diameter's model-Z extent. The declarations print
# nothing.
# The sheet prints no manufacturing note: every requirement is a dimension,
# its band or its native callout, so the feature manifest's notes are empty.
DRAWING_NOTES = ""
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_mg_wheel_drum"
_GEOM = "mg_wheel_drum_geom"
_HALF = DRUM_LEN / 2.0
part_metadata(
    model_sources=((_GEOM, "DRUM_LEN"), (_GEOM, "DRUM_OD"), (_GEOM, "DRUM_BORE")),
    precision_sources=("DRAWING_PRECISION", (_SELF, "DRAWING_PRECISION_BY_NAME")),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), _HALF),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": -_HALF},
            ((_GEOM, "DRUM_LEN"),),
        ),
        "outward": ([0.0, 0.0, -1.0], ((_GEOM, "DRUM_LEN"),)),
    },
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), _HALF),),
    requirements=("length",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": _HALF},
            ((_GEOM, "DRUM_LEN"),),
        ),
        "outward": ([0.0, 0.0, 1.0], ((_GEOM, "DRUM_LEN"),)),
        "length": (
            limits(DRUM_LEN, _P["DrumLen"], unit=UNIT),
            ((_GEOM, "DRUM_LEN"), (_GEOM, "UNIT"), (_SELF, "SECTION_KEEP")),
        ),
        "length_nominal": (DRUM_LEN, ((_GEOM, "DRUM_LEN"),)),
        "length_from": ("datum_end", ((_SELF, "SECTION_KEEP"),)),
        "callout": (
            DIMENSION_CALLOUTS["DrumLen"],
            ((_SELF, "DIMENSION_CALLOUTS"),),
        ),
    },
    precision={"length": _P["DrumLen"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(DRUM_OD),),
    requirements=("dia",),
    fields={
        "axis": ([0.0, 0.0, 1.0], ((_GEOM, "DRUM_OD"),)),
        "at": ([0.0, 0.0, 0.0], ((_GEOM, "DRUM_OD"),)),
        "span": ([-_HALF, _HALF], ((_GEOM, "DRUM_LEN"),)),
        "dia": (
            limits(DRUM_OD, _P["DrumOd"], unit=UNIT),
            ((_GEOM, "DRUM_OD"), (_GEOM, "UNIT"), (_SELF, "OD_ON_SECTION")),
        ),
        "dia_nominal": (DRUM_OD, ((_GEOM, "DRUM_OD"),)),
    },
    precision={"dia": _P["DrumOd"]},
)
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(DRUM_BORE),),
    requirements=("dia", "thru"),
    fields={
        "axis": ([0.0, 0.0, 1.0], ((_GEOM, "DRUM_BORE"),)),
        "at": ([0.0, 0.0, 0.0], ((_GEOM, "DRUM_BORE"),)),
        "span": ([-_HALF, _HALF], ((_GEOM, "DRUM_LEN"),)),
        "dia": (
            drilled_limits(DRUM_BORE, _P["DrumBore"], unit=UNIT),
            (
                (_GEOM, "DRUM_BORE"),
                (_GEOM, "DRUM_BORE_BAND"),
                (_GEOM, "UNIT"),
                (_SELF, "FRONT_KEEP"),
            ),
        ),
        "nominal_dia": (DRUM_BORE, ((_GEOM, "DRUM_BORE"),)),
        "thru": (True, ((_SELF, "DIMENSION_CALLOUTS"),)),
        "process": ("drill", ((_SELF, "DIMENSION_CALLOUTS"),)),
        "wall_min": (WALL_WORST, ((_GEOM, "WALL_WORST"),)),
        "mate": ("MHA-MG-05", ((_SELF, "DIMENSION_CALLOUTS"),)),
        "callout": (
            DIMENSION_CALLOUTS["DrumBore"],
            ((_SELF, "DIMENSION_CALLOUTS"),),
        ),
    },
    precision={"dia": _P["DrumBore"]},
)
requirement(
    "chamfer_bore",
    kind="chamfer",
    faces=(ConeFace(45.0),),
    requirements=("leg",),
    fields={
        "leg": (
            list(DRUM_BORE_CHAMFER_LIMITS),
            (
                (_GEOM, "DRUM_BORE_CHAMFER_LIMITS"),
                (_GEOM, "DRUM_BORE_CHAMFER_TOL_TYPE"),
                (_SELF, "SECTION_KEEP"),
            ),
        ),
        "leg_nominal": (DRUM_BORE_CHAMFER, ((_GEOM, "DRUM_BORE_CHAMFER"),)),
        "angle_deg": (45.0, ((_SELF, "BORE_CHAMFER_CALLOUT"),)),
        "edge_of": ("bore", ((_GEOM, "DRUM_BORE_CHAMFER"),)),
        "at_end": ("datum_end", ((_SELF, "BORE_CHAMFER_CALLOUT"),)),
        "count": (2, ((_SELF, "BORE_CHAMFER_CALLOUT"),)),
        "callout": (BORE_CHAMFER_CALLOUT, ((_SELF, "BORE_CHAMFER_CALLOUT"),)),
    },
    precision={"leg": _P["BoreChamferSize"]},
)


def _drop_sheet_scale_from_caption(adapter: Any, section: Any) -> None:
    """SECTION A-A is drawn at the sheet's scale, so its caption prints no
    scale (rule 9).  SolidWorks may link a scale line into the native caption
    of a section given its own ratio (``create_section_view`` sets one); the
    line is removed from the caption's linked fields
    (draw_dt_cone_tip_bushing's recipe)."""
    native = _early_bound(section, "IView")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if abs(ratio[0] / ratio[1] - SHEET_SCALE[0] / SHEET_SCALE[1]) > 1e-9:
        raise RuntimeError(f"MHA-MG-10 section A-A is not at the sheet scale: {ratio!r}")
    captions = []
    for raw_note in native.GetNotes() or ():
        note = _early_bound(raw_note, "INote")
        linked_text = str(note.PropertyLinkedText or "")
        if "<VLLABEL>" in linked_text:
            captions.append((note, linked_text))
    if len(captions) != 1:
        raise RuntimeError(
            f"expected one MHA-MG-10 section caption, found {len(captions)}"
        )
    note, linked_text = captions[0]
    _telemetry.info(f"MHA-MG-10 section A-A caption fields {linked_text!r}")
    if "<VLSCALE" not in linked_text:
        return
    wanted = caption_without_scale(linked_text)
    note.PropertyLinkedText = wanted
    rebuild_drawing(adapter, label="MHA-MG-10 section caption without scale")
    if str(note.PropertyLinkedText or "") != wanted:
        raise RuntimeError("MHA-MG-10 section caption fields did not persist")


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

    check("open wheel-drum source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
        ),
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
            0: "Magnifying Wheel Drum Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "magnifying wheel drum; turned brass",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    # The ring's axis is model Z: *Front is the face view, and a vertical
    # cut up its centreline is the longitudinal section.
    section = create_section_view(
        adapter,
        front,
        line_start=CUT_START,
        line_end=CUT_END,
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="drum longitudinal section",
    )
    _drop_sheet_scale_from_caption(adapter, section)
    position_section_caption(adapter, section, CAPTION_XY, label="drum")
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    for view in (front, section, iso):
        set_hidden_lines_removed(adapter, view)

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    section_annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="longitudinal section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    od_donors = [a for a in front_annotations if dimension_name(adapter, a) == "DrumOd"]
    if len(od_donors) != 1:
        raise RuntimeError("expected one drum O.D. donor dimension")
    moved_od = move_model_dimension(
        adapter, od_donors[0], section, OD_ON_SECTION, source_view=front
    )
    annotations = [
        *(a for a in front_annotations if dimension_name(adapter, a) != "DrumOd"),
        *section_annotations,
        moved_od,
    ]
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them.
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    rebuild_drawing(adapter, label="MHA-MG-10 dimensions")
    create_section_axis_centerline(
        adapter, section, length_mm=DRUM_LEN, label="drum axis"
    )
    # The template centre-marks the bore as the view is placed, so an
    # explicit AutoInsertCenterMarks2 would print a duplicate mark.  The bonded bore takes
    # no roughness symbol (drawing-guidelines.md rule 6): it neither runs nor
    # slides, and the spigot is turned to it.

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Magnifying Wheel Drum Manufacturing Drawing",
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

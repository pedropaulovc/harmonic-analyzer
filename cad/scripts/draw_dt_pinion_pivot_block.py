r"""Create the curated machinist drawing for the pinion pivot block.

The SLDPRT remains authoritative.  This recipe supplies only the block's
views, dimension layout, hole callouts, and manufacturing notes;
sheet/template and export behavior lives in ``_drawing_common``.
Dimension import and curation live in ``_drawing_dimension_import``.

The sheet runs at 3:1 with the raised envelope from the spec; the isometric carries an
explicit 2:1 override so it stays clear of the title block.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_pinion_pivot_block.py dt-pinion-pivot-block
"""

from __future__ import annotations

import argparse
import inspect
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
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import set_dimension_callouts
from _drawing_edge_dimensions import add_edge_dimension
from _drawing_finish import add_surface_finish
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _session import run_build
from _surface_finish import MACHINED_UM, surface_finish_by_key
import _telemetry
from dt_pinion_pivot_block_notes import (
    DRAWING_NOTES,
    LIFT_BORE_NOTE as LIFT_BORE_NOTE,
    LIFT_BORE_NOTE_NUMBER,
    LIFT_BORE_NOTE_TEXT,
    PAIR_NOTE_NUMBER,
)
from dt_pinion_pivot_block_spec import (
    BLOCK_DEPTH,
    BLOCK_EAST,
    BLOCK_HEIGHT,
    BLOCK_TOP_Y,
    BLOCK_WEST,
    BLOCK_WIDTH as BLOCK_WIDTH,
    BORE_UP,
    DRAWING_PRECISION,
    FRONT_BBOX_CX,
    FRONT_BBOX_CY,
    LIFT_BORE_BAND as LIFT_BORE_BAND,
    LIFT_BORE_DIA,
    LIFT_BORE_RISE,
    LIFT_BORE_SPACING,
    LIFT_ROD_MATE,
    PIVOT_BORE_BAND,
    PIVOT_BORE_DIA,
    PIVOT_SHAFT_MATE,
    SCREW_HALF_SPACING,
    SCREW_HOLE_CALLOUT_PRECISION,
    SCREW_HOLE_DIA,
    SURFACE_FINISHES,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_pinion_pivot_block"]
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

SHEET_SCALE = (3.0, 1.0)

# Sheet layout (meters). The part origin is the pivot bore; the front
# bounding box follows the raised stock's spec spans at 3:1. Third angle:
# the top view carrying the two hold-down holes sits above the front;
# the right view carries the block-height by depth section.
FRONT_CENTER = (0.140, 0.128)
TOP_CENTER = (0.140, 0.222)
RIGHT_CENTER = (0.285, 0.128)
# Keeps the isometric top vertex clear of the inner border (#1014).
ISO_CENTER = (0.360, 0.212)
ISO_NOTE_XY = (0.335, 0.167)


def _front_x(model_x_mm: float) -> float:
    """Sheet X of a model-X point in the front/top views (3:1, bbox-centred)."""
    return FRONT_CENTER[0] + (model_x_mm - FRONT_BBOX_CX) * SHEET_SCALE[0] / 1000.0


def _front_y(model_y_mm: float) -> float:
    """Sheet Y of a model-Y point in the front view (3:1, bbox-centred)."""
    return FRONT_CENTER[1] + (model_y_mm - FRONT_BBOX_CY) * SHEET_SCALE[0] / 1000.0


PIVOT_BORE_R_SHEET = PIVOT_BORE_DIA * SHEET_SCALE[0] / 2000.0
LIFT_BORE_R_SHEET = LIFT_BORE_DIA * SHEET_SCALE[0] / 2000.0
SCREW_R_SHEET = SCREW_HOLE_DIA * SHEET_SCALE[0] / 2000.0
FRONT_TOP_Y = _front_y(BLOCK_HEIGHT - BORE_UP)
PIVOT_SHEET_XY = (_front_x(0.0), _front_y(0.0))
PIVOT_FINISH_XY = (0.208, FRONT_TOP_Y + 0.01125)

# Per-view survivors of marked-dimension import: parametric name -> sheet xy.
# Front view uses one datum (pivot bore, part origin) with ASME origin circles
# (PIVOT_ORIGIN_DIMENSIONS, #1014): keeping lift-bore spacing directly off the
# pivot bore preserves the 1.83 nominal cap clearance without doubling the band.
# Lift-bore spacing sits above, west station and width below, pivot/overall
# heights east, lift-bore rise outside the west end, and diameters in open corners.
FRONT_KEEP = {
    "BlockWidth": (_front_x(FRONT_BBOX_CX), 0.074),
    "AnchorX": (_front_x(-BLOCK_WEST / 2.0), 0.084),
    # Raised to compensate for the callout line above the value, keeping the
    # dimension line ~8 mm above the block top edge (#1014).
    "LiftBoreX": (_front_x(-LIFT_BORE_SPACING / 2.0), FRONT_TOP_Y + 0.0135),
    "BlockHeight": (0.226, 0.123),
    "AnchorZ": (0.212, 0.113),
    # Outside the west end (~20 mm west, below the pivot witness and above the
    # lift bore's Ra symbol) so the text clears the witness lines and outline
    # (#2106).
    "LiftBoreCz": (
        _front_x(-BLOCK_WEST) - 0.0205,
        _front_y(0.0) - 0.008,
    ),
    # Up-right of the bore so the leader climbs clear of the 0/90 witnesses and
    # the ~37 deg Ra sector, with the 4-row callout above Ra, right of the top
    # view (x_max ~0.200), and clear of the isometric view.
    "PivotBoreDia": (0.244, 0.205),
    # Up-left of the lift bore, keeping the ~58 mm widest row inside the left
    # border (x ~0.0124) and left of the .728 extension line (x ~0.1025).
    "LiftBoreDia": (0.055, 0.182),
}
RIGHT_KEEP = {"Depth": (RIGHT_CENTER[0], FRONT_TOP_Y + 0.00925)}
TOP_KEEP = {}
# Each bore: size, then process, then at most two rows of words
# (rule 7; rule 26 size-process-depth order).  The lift bore's .728/.085
# locations carry value and band only; their reason is numbered note 1
# (dt_pinion_pivot_block_notes, which the feature export reads), flagged from
# the lift-bore callout.
# Upper-left, in the open band under the front view's 1.57 row (y ~0.074)
# and left of the title block (x 0.216): ~140 mm at the note font.
LIFT_BORE_NOTE_XY = (0.020, 0.058)
DIMENSION_CALLOUTS = {
    "PivotBoreDia": "\n".join(
        (
            "REAM THRU",
            f"{PIVOT_SHAFT_MATE[0]} ENTERS, TURNS BY HAND",
            f"SEE NOTE {PAIR_NOTE_NUMBER}",
        )
    ),
    "LiftBoreDia": "\n".join(
        (
            "F DRILL THRU",
            f"{LIFT_ROD_MATE[0]} TURNS FREELY",
            f"SEE NOTES {LIFT_BORE_NOTE_NUMBER}, {PAIR_NOTE_NUMBER}",
        )
    ),
}
# Front-view locations that start at the pivot bore: name -> the sheet axis
# each measures along (0 = x, 1 = y).
PIVOT_ORIGIN_DIMENSIONS = {"AnchorX": 0, "LiftBoreX": 0, "AnchorZ": 1, "LiftBoreCz": 1}
_ORIGIN_ARROWHEAD = 4  # swArrowStyle_e.swORIGIN_ARROWHEAD (no-fill circle)
_CLOSED_ARROWHEAD = 1  # swArrowStyle_e.swCLOSED_ARROWHEAD

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame: origin at pivot bore axis on back face (z = 0), +X west to east,
# +Y bottom to top, extruded +Z to front face (z = BLOCK_DEPTH). Both bores run
# along Z from the front face; the two #8 hold-down holes run along Y from the
# top face at mid-depth. Bands match the printed precision rows, DRILLED HOLES,
# or the reamer's analysis band. Top-view hold-down edge dimensions carry no
# per-dimension precision and print at document default places.
EDGE_DIMENSION_PLACES = (
    inspect.signature(new_project_drawing).parameters["decimals"].default
)
_P = DRAWING_PRECISION["BlockProfile"]
_DEPTH_P = DRAWING_PRECISION["Block"]["Depth"]
_SELF = "draw_dt_pinion_pivot_block"
_GEOM = "dt_pinion_pivot_block_geometry"
_BUILD = "build_dt_pinion_pivot_block"
_NOTES = "dt_pinion_pivot_block_notes"
_FRAME = ("__frame__", (_BUILD, "build"), (_GEOM, "BLOCK_EAST"))
_UNIT = (_GEOM, "UNIT")


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    model_sources=(
        (_BUILD, "build"),
        (_GEOM, "BLOCK_EAST"),
        (_GEOM, "BLOCK_WEST"),
        (_GEOM, "BORE_UP"),
        (_GEOM, "BLOCK_HEIGHT"),
        (_GEOM, "BLOCK_DEPTH"),
    ),
    precision_sources=(
        "DRAWING_PRECISION",
        "SCREW_HOLE_CALLOUT_PRECISION",
        (_GEOM, "BLOCK_DEPTH_PLACES"),
        (_SELF, "EDGE_DIMENSION_PLACES"),
        ("_drawing_edge_dimensions", "add_edge_dimension"),
        ("_drawing_common", "new_project_drawing"),
    ),
)
# The four ends and sides of the front view: the width 1.57 from the west end
# (FRONT_KEEP "BlockWidth"), the height .99 from the bottom ("BlockHeight").
requirement(
    "west_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), BLOCK_WEST),),
    requirements=("plane",),
    fields={"plane": (_plane("x", -BLOCK_WEST), (*_FRAME, (_GEOM, "BLOCK_WEST")))},
)
requirement(
    "east_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), BLOCK_EAST),),
    requirements=("width",),
    fields={
        "plane": (_plane("x", BLOCK_EAST), _FRAME),
        "width": (
            limits(BLOCK_WIDTH, _P["BlockWidth"], unit=UNIT),
            ((_GEOM, "BLOCK_WIDTH"), _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "width_nominal": (BLOCK_WIDTH, ((_GEOM, "BLOCK_WIDTH"),)),
        "width_from": ("west_end", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"width": _P["BlockWidth"]},
)
requirement(
    "bottom_face",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), BORE_UP),),
    requirements=("plane",),
    fields={"plane": (_plane("y", -BORE_UP), (*_FRAME, (_GEOM, "BORE_UP")))},
)
requirement(
    "top_face",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), BLOCK_TOP_Y),),
    requirements=("height",),
    fields={
        "plane": (_plane("y", BLOCK_TOP_Y), (*_FRAME, (_GEOM, "BLOCK_TOP_Y"))),
        "height": (
            limits(BLOCK_HEIGHT, _P["BlockHeight"], unit=UNIT),
            ((_GEOM, "BLOCK_HEIGHT"), _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "height_nominal": (BLOCK_HEIGHT, ((_GEOM, "BLOCK_HEIGHT"),)),
        "height_from": ("bottom_face", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"height": _P["BlockHeight"]},
)
# The broad faces: the depth .44 between them (RIGHT_KEEP "Depth").  The front
# face is the one the top view locates the hold-down holes from.
requirement(
    "back_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={"plane": (_plane("z", 0.0), _FRAME)},
)
requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), BLOCK_DEPTH),),
    requirements=("depth",),
    fields={
        "plane": (_plane("z", BLOCK_DEPTH), (*_FRAME, (_GEOM, "BLOCK_DEPTH"))),
        "depth": (
            limits(BLOCK_DEPTH, _DEPTH_P, unit=UNIT),
            (
                (_GEOM, "BLOCK_DEPTH"),
                (_GEOM, "BLOCK_DEPTH_PLACES"),
                _UNIT,
                (_SELF, "RIGHT_KEEP"),
            ),
        ),
        "depth_nominal": (BLOCK_DEPTH, ((_GEOM, "BLOCK_DEPTH"),)),
        "depth_from": ("back_face", ((_SELF, "RIGHT_KEEP"),)),
    },
    precision={"depth": _DEPTH_P},
)
# Pivot bore: .2510 REAM THRU, no band, MHA-DT-19 shaft as gauge (owner ruling
# 2026-11-24, fit audit Q12 option B; ``dia`` holds the reamer's analysis band).
# Lift bore: F DRILL THRU, MHA-DT-17 turning freely (fit audit F26). Both carry
# Ra 63. Pivot bore is the front-view datum (1.02 from west, .66 from bottom);
# lift bore sits .728 west and .085 above it (.XXX).
_CALLOUTS = ((_SELF, "DIMENSION_CALLOUTS"),)
_FINISH = ("SURFACE_FINISHES", ("_surface_finish", "MACHINED_UM"))
requirement(
    "pivot_bore",
    kind="hole",
    faces=(surface_finish_by_key(SURFACE_FINISHES, "pivot_bore").face,),
    # Keep ``dia`` (reamer analysis band) in requirements (#3492): prechips'
    # drilled_block adapter rejects a hole without one. Sheet prints no band.
    requirements=(
        "dia",
        "thru",
        "process",
        "mate",
        "finish_ra",
        "x_from_west",
        "height",
    ),
    fields={
        "at": ([0.0, 0.0, BLOCK_DEPTH], (*_FRAME, (_GEOM, "BLOCK_DEPTH"))),
        "axis": ((0.0, 0.0, -1.0), _FRAME),
        "dia": (
            limits(PIVOT_BORE_DIA, _P["PivotBoreDia"], PIVOT_BORE_BAND, unit=UNIT),
            ((_GEOM, "PIVOT_BORE_DIA"), "PIVOT_BORE_BAND", _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "nominal_dia": (PIVOT_BORE_DIA, ((_GEOM, "PIVOT_BORE_DIA"),)),
        "process": ("ream", _CALLOUTS),
        "thru": (True, _CALLOUTS),
        "callout": (DIMENSION_CALLOUTS["PivotBoreDia"], _CALLOUTS),
        "mate": (PIVOT_SHAFT_MATE[0], _CALLOUTS),
        "mates": (" ".join(PIVOT_SHAFT_MATE), ("PIVOT_SHAFT_MATE",)),
        "finish_ra": (MACHINED_UM, _FINISH),
        "x_from_west": (
            limits(BLOCK_WEST, _P["AnchorX"], unit=UNIT),
            ((_GEOM, "BLOCK_WEST"), _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "x_from_west_nominal": (BLOCK_WEST, ((_GEOM, "BLOCK_WEST"),)),
        "x_from_west_from": ("west_end", ((_SELF, "FRONT_KEEP"),)),
        "height": (
            limits(BORE_UP, _P["AnchorZ"], unit=UNIT),
            ((_GEOM, "BORE_UP"), _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "height_nominal": (BORE_UP, ((_GEOM, "BORE_UP"),)),
        "height_from": ("bottom_face", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={
        "dia": _P["PivotBoreDia"],
        "x_from_west": _P["AnchorX"],
        "height": _P["AnchorZ"],
    },
)
requirement(
    "lift_bore",
    kind="hole",
    faces=(surface_finish_by_key(SURFACE_FINISHES, "lift_bore").face,),
    requirements=("dia", "thru", "process", "mate", "finish_ra", "spacing", "rise"),
    fields={
        "at": (
            [-LIFT_BORE_SPACING, LIFT_BORE_RISE, BLOCK_DEPTH],
            (
                (_GEOM, "LIFT_BORE_SPACING"),
                (_GEOM, "LIFT_BORE_RISE"),
                (_GEOM, "BLOCK_DEPTH"),
            ),
        ),
        "axis": ((0.0, 0.0, -1.0), _FRAME),
        "dia": (
            drilled_limits(LIFT_BORE_DIA, _P["LiftBoreDia"], unit=UNIT),
            ((_GEOM, "LIFT_BORE_DIA"), "LIFT_BORE_BAND", _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "nominal_dia": (LIFT_BORE_DIA, ((_GEOM, "LIFT_BORE_DIA"),)),
        "process": ("drill", _CALLOUTS),
        "drill": ("F", _CALLOUTS),
        "thru": (True, _CALLOUTS),
        "callout": (DIMENSION_CALLOUTS["LiftBoreDia"], _CALLOUTS),
        "mate": (LIFT_ROD_MATE[0], _CALLOUTS),
        "mates": (" ".join(LIFT_ROD_MATE), ("LIFT_ROD_MATE",)),
        "note": (
            LIFT_BORE_NOTE_TEXT,
            ((_NOTES, "LIFT_BORE_NOTE_TEXT"), (_NOTES, "DRAWING_NOTES")),
        ),
        "finish_ra": (MACHINED_UM, _FINISH),
        "spacing": (
            limits(LIFT_BORE_SPACING, _P["LiftBoreX"], unit=UNIT),
            ((_GEOM, "LIFT_BORE_SPACING"), _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "spacing_nominal": (LIFT_BORE_SPACING, ((_GEOM, "LIFT_BORE_SPACING"),)),
        "spacing_from": ("pivot_bore", ((_SELF, "PIVOT_ORIGIN_DIMENSIONS"),)),
        "spacing_axis": ("x", ((_SELF, "PIVOT_ORIGIN_DIMENSIONS"),)),
        "rise": (
            limits(LIFT_BORE_RISE, _P["LiftBoreCz"], unit=UNIT),
            ((_GEOM, "LIFT_BORE_RISE"), _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "rise_nominal": (LIFT_BORE_RISE, ((_GEOM, "LIFT_BORE_RISE"),)),
        "rise_from": ("pivot_bore", ((_SELF, "PIVOT_ORIGIN_DIMENSIONS"),)),
        "rise_axis": ("y", ((_SELF, "PIVOT_ORIGIN_DIMENSIONS"),)),
    },
    precision={
        "dia": _P["LiftBoreDia"],
        "spacing": _P["LiftBoreX"],
        "rise": _P["LiftBoreCz"],
    },
)
# The two #8 normal-clearance hold-down holes: one native callout (2X Ø.196
# THRU ALL, its drill at SCREW_HOLE_CALLOUT_PRECISION's .XXX), each located
# along X from the west end (.69, 1.35) and both by the one .22 from the front
# face (build's top-view edge dimensions).  Through-all from the top face to
# the base seat; the base's #8-32 seats are transferred through them at
# assembly (that base's own sheet), not by this part.
_SCREW_DIA = (
    drilled_limits(SCREW_HOLE_DIA, SCREW_HOLE_CALLOUT_PRECISION, unit=UNIT),
    (
        (_GEOM, "SCREW_HOLE_DIA"),
        _UNIT,
        "SCREW_HOLE_CALLOUT_PRECISION",
        (_SELF, "build"),
    ),
)
_SCREW_THRU = ((_GEOM, "SCREW_HOLE_SPEC"), (_BUILD, "build"), (_SELF, "build"))
_EDGE_DIMENSIONS = ((_SELF, "build"), (_SELF, "EDGE_DIMENSION_PLACES"))
for _name, _sign in (("west_hold_down", -1.0), ("east_hold_down", 1.0)):
    _station = BLOCK_WEST + _sign * SCREW_HALF_SPACING
    requirement(
        _name,
        kind="hole",
        faces=(CylinderFace(SCREW_HOLE_DIA, contains_x_mm=_sign * SCREW_HALF_SPACING),),
        requirements=("dia", "thru", "x_from_west", "z_from_front"),
        fields={
            "at": (
                [_sign * SCREW_HALF_SPACING, BLOCK_TOP_Y, BLOCK_DEPTH / 2.0],
                (
                    (_GEOM, "SCREW_HALF_SPACING"),
                    (_GEOM, "BLOCK_TOP_Y"),
                    (_GEOM, "BLOCK_DEPTH"),
                ),
            ),
            "axis": ((0.0, -1.0, 0.0), _SCREW_THRU),
            "dia": _SCREW_DIA,
            "nominal_dia": (SCREW_HOLE_DIA, ((_GEOM, "SCREW_HOLE_DIA"),)),
            "process": ("drill", _SCREW_THRU),
            "thru": (True, _SCREW_THRU),
            "x_from_west": (
                limits(_station, EDGE_DIMENSION_PLACES, unit=UNIT),
                (
                    (_GEOM, "BLOCK_WEST"),
                    (_GEOM, "SCREW_HALF_SPACING"),
                    _UNIT,
                    *_EDGE_DIMENSIONS,
                ),
            ),
            "x_from_west_nominal": (
                _station,
                ((_GEOM, "BLOCK_WEST"), (_GEOM, "SCREW_HALF_SPACING")),
            ),
            "x_from_west_from": ("west_end", _EDGE_DIMENSIONS),
            "z_from_front": (
                limits(BLOCK_DEPTH / 2.0, EDGE_DIMENSION_PLACES, unit=UNIT),
                ((_GEOM, "BLOCK_DEPTH"), _UNIT, *_EDGE_DIMENSIONS),
            ),
            "z_from_front_nominal": (BLOCK_DEPTH / 2.0, ((_GEOM, "BLOCK_DEPTH"),)),
            "z_from_front_from": ("front_face", _EDGE_DIMENSIONS),
        },
        precision={
            "dia": SCREW_HOLE_CALLOUT_PRECISION,
            "x_from_west": EDGE_DIMENSION_PLACES,
            "z_from_front": EDGE_DIMENSION_PLACES,
        },
    )


def _arrowheads(annotation: Any, label: str) -> list[tuple[tuple[float, float], int]]:
    """Each arrowhead's tip on the sheet and its style (draw_mg_wheel_axle)."""
    data = annotation.GetDisplayData()
    if data is None:
        raise RuntimeError(f"{label} has no display data")
    data = _early_bound(data, "IDisplayData")
    heads = []
    for index in range(int(data.GetArrowHeadCount() or 0)):
        values = [float(value) for value in (data.GetArrowHeadAtIndex2(index) or ())]
        if len(values) < 9:
            raise RuntimeError(f"{label} arrowhead {index} is incomplete: {values!r}")
        heads.append(((values[0], values[1]), round(values[8])))
    if len(heads) != 2:
        raise RuntimeError(f"{label} has {len(heads)} arrowheads, expected 2")
    return heads


def _set_dimension_origin(
    adapter: Any, annotation: Any, *, origin: float, axis: int, label: str
) -> None:
    """Put the dimension-origin circle on the arrowhead nearest ``origin``
    along sheet ``axis``, read back from the ink (draw_mg_magnifying_vertical_rod)."""
    annotation = _early_bound(annotation, "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")

    def offset(head: tuple[tuple[float, float], int]) -> float:
        return abs(head[0][axis] - origin)

    heads = _arrowheads(annotation, label)
    near = min(range(2), key=lambda index: offset(heads[index]))
    styles = [_CLOSED_ARROWHEAD, _CLOSED_ARROWHEAD]
    styles[near] = _ORIGIN_ARROWHEAD
    for attempt in (styles, styles[::-1]):
        if not display.SetArrowHeadStyle2(False, *attempt):
            raise RuntimeError(f"failed to set the {label} arrowhead styles")
        rebuild_drawing(adapter, label=f"{label} dimension origin")
        heads = _arrowheads(annotation, label)
        at_origin = min(heads, key=offset)
        far = max(heads, key=offset)
        if (at_origin[1], far[1]) == (_ORIGIN_ARROWHEAD, _CLOSED_ARROWHEAD):
            return
    raise RuntimeError(f"{label} origin circle is not at the pivot bore: {heads!r}")


def _named(adapter: Any, annotations: list[Any], name: str) -> Any:
    matches = [a for a in annotations if dimension_name(adapter, a) == name]
    if len(matches) != 1:
        raise RuntimeError(f"expected one pinion-pivot-block {name} dimension")
    return matches[0]


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pinion-pivot-block source", adapter.open_model(str(SOURCE)))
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
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Pinion Pivot Block Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "pinion pivot block; manufacturing drawing; pivot bores",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # Explicit per-view scale: a view placed without one can silently
    # auto-scale, which shifts every coordinate-based pick on it.
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(3, 1))
    top = place_view(adapter, str(SOURCE), "*Top", *TOP_CENTER, scale=(3, 1))
    right = place_view(adapter, str(SOURCE), "*Right", *RIGHT_CENTER, scale=(3, 1))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(2, 1))
    # Standard drilled/reamed holes are fully defined by callouts, so use HLR.
    for view in (front, top, right, iso):
        set_hidden_lines_removed(adapter, view)

    front_annotations = curate_view_dimensions(
        adapter, front, keep=FRONT_KEEP, view_label="front"
    )
    # Right view: the stock section carries only the block depth.
    right_annotations = curate_view_dimensions(
        adapter, right, keep=RIGHT_KEEP, view_label="right"
    )
    # Top view: the hold-downs are located by sheet dimensions below.
    top_annotations = curate_view_dimensions(
        adapter, top, keep=TOP_KEEP, view_label="top"
    )
    set_dimension_callouts(
        adapter,
        [*front_annotations, *top_annotations, *right_annotations],
        DIMENSION_CALLOUTS,
    )
    for name, axis in PIVOT_ORIGIN_DIMENSIONS.items():
        _set_dimension_origin(
            adapter,
            _named(adapter, front_annotations, name),
            origin=PIVOT_SHEET_XY[axis],
            axis=axis,
            label=f"pinion pivot block {name}",
        )

    for view, label in ((front, "front"), (top, "top")):
        if not auto_center_marks(adapter, view, holes=True, size=0.0025):
            raise RuntimeError(f"failed to add ASME center marks to {label} view")

    # Hold-down holes baselined from the west end (top-view datum; pivot bore
    # is not visible here), plus one mid-depth coordinate from the broad face.
    west_end = (_front_x(-BLOCK_WEST), TOP_CENTER[1])
    for x_mm, text_y, label in (
        (-SCREW_HALF_SPACING, 0.248, "west hold-down station"),
        (SCREW_HALF_SPACING, 0.258, "east hold-down station"),
    ):
        add_edge_dimension(
            adapter,
            top,
            p0=west_end,
            p1=(_front_x(x_mm), TOP_CENTER[1] + SCREW_R_SHEET),
            text_xy=((west_end[0] + _front_x(x_mm)) / 2.0, text_y),
            label=label,
            orientation="horizontal",
        )
    add_edge_dimension(
        adapter,
        top,
        p0=(
            _front_x(-SCREW_HALF_SPACING - 5.0),
            TOP_CENTER[1] - BLOCK_DEPTH * SHEET_SCALE[0] / 2000.0,
        ),
        p1=(_front_x(-SCREW_HALF_SPACING), TOP_CENTER[1] - SCREW_R_SHEET),
        text_xy=(0.062, 0.212),
        label="hold-down depth location",
    )
    # Callout on the east hole in clear paper right of the top view so the
    # leader does not cross the block.
    east_screw_edge = (
        _front_x(SCREW_HALF_SPACING),
        TOP_CENTER[1] + SCREW_R_SHEET,
    )
    # Size first, then depth (rule 26): no process prefix.
    screw_callout = add_native_hole_callout(
        adapter,
        top,
        edge_xy=east_screw_edge,
        callout_xy=(0.245, 0.250),
        label="hold-down screw hole",
    )
    # Declared exception RV-01 in cad/config/parts/dt-pinion-pivot-block.yaml
    # (owner ruling 2026-11-08, Pedro, #2144 item 1.2): part-authored precision
    # does not propagate to native hole callouts.
    set_hole_callout_precision(
        screw_callout, {"hw-diam": SCREW_HOLE_CALLOUT_PRECISION}, label="hold-down screw hole"
    )
    # Bore Ra anchored at ~30 deg (clear of 0/90 witnesses and ~70 deg Ø
    # leader), lifted 11 mm above the top edge so it reads as the bore finish
    # rather than the top face and stays below PivotBoreDia.
    pivot_right_edge = (
        _front_x(0.0) + PIVOT_BORE_R_SHEET * 0.866,
        _front_y(0.0) + PIVOT_BORE_R_SHEET * 0.5,
    )
    add_surface_finish(
        adapter,
        front,
        edge_xy=pivot_right_edge,
        symbol_xy=PIVOT_FINISH_XY,
        control=surface_finish_by_key(SURFACE_FINISHES, "pivot_bore"),
        label="pivot bore finish",
        char_height=0.0025,
    )
    # Lift-bore Ra (running surface for MHA-DT-17) anchored at 250 deg, clear
    # of the 180/270 centrelines and the pivot-centre witness (~223 deg); symbol
    # sits left of the block between the lift-bore rise and length rows.
    lift_lower_edge = (
        _front_x(-LIFT_BORE_SPACING) - LIFT_BORE_R_SHEET * 0.342,
        _front_y(LIFT_BORE_RISE) - LIFT_BORE_R_SHEET * 0.940,
    )
    add_surface_finish(
        adapter,
        front,
        edge_xy=lift_lower_edge,
        symbol_xy=(0.048, 0.118),
        control=surface_finish_by_key(SURFACE_FINISHES, "lift_bore"),
        label="lift bore finish",
        char_height=0.0025,
    )

    # The sheet's two numbered notes (lift-bore stations reason and
    # matched-pair bore spacing, #2376), flagged from the lift-bore callout;
    # the isometric's scale override is labelled.
    if add_note(adapter, DRAWING_NOTES, *LIFT_BORE_NOTE_XY) is None:
        raise RuntimeError("failed to add the pivot-block manufacturing notes")
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Pinion Pivot Block Manufacturing Drawing",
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

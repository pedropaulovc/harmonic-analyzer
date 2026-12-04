r"""Create the curated manufacturing drawing for the crank pinion (16T).

Recreated under ``cad/docs/drawing-guidelines.md``. The sheet has an end
view, longitudinal section and isometric of a toothed disc with a hub boss.
Every turned diameter sits beside its axial extent on the longitudinal
section: tooth-tip blank, turned north band, reamed bore and boss, with
shoulder length, face width and overall length from the toothed south face.
The retention pin's reference diameter, its station from the boss's north
face and the normal-pitch gear-data block carry the requirements geometry
cannot convey.

No datums, no feature control frames, no roughness symbol: a custom pinion
pinned to its crankshaft is not on the GD&T allowlist, and its pinned bore
neither runs, slides nor locates (drawing-guidelines.md rule 5 (avoid
excessive GD&T) and rule 6 (roughness symbols only where a surface runs,
slides or locates)). The bore's native limits and REAM callout link the
numbered note naming its mating crankshaft, standard fit and clearance. The
decimal places are the PART's (``crank_pinion_spec.DRAWING_PRECISION``,
applied natively by ``build_crank_pinion``); this script only reads them back
off the sheet.

Drawn 3:1: the longitudinal section and its diameter/length dimensions
clear the end view and isometric at this common sheet scale. The sheet
prints decimal inch (the part's ``drawing_unit: in``).
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any, Sequence

from solidworks_mcp.adapters.solidworks.drawing import (
    auto_center_marks,
    dimension_name,
    place_view,
    view_name,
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
from _drawing_curve_quality import set_precise_curve_quality
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimensions,
)
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _session import run_build
import _telemetry
import dt_crank_pinion_spec as _spec
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import limits
from dt_crank_pinion_notes import (
    BORE_FIT_NOTE_NUMBER,
    MESH_NOTE_NUMBER,
    PIN_HOLE_CALLOUT,
)
from dt_crank_pinion_spec import (
    BORE_PROCESS_CALLOUT,
    BOSS_DIA,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    FACE_WIDTH,
    MESH_GEAR_NUMBER,
    OUTSIDE_DIA,
    OVERALL_LENGTH,
    SHOULDER_LENGTH,
    SHOULDER_RADIUS,
    SHOULDER_RADIUS_TOL_TYPE,
)

# Feature-export declarations (cad/docs/pipeline/features-travelers.md), in
# the model frame: the pinion's axis +Z, z = 0 the toothed south face, the
# boss toward +Z. The teeth are B-spline flanks no selector names, so the
# gear data the traveler cuts to rides on the tip cylinder.
_P = DRAWING_PRECISION_BY_NAME
_PRINT = ("UNIT", "DRAWING_PRECISION_BY_NAME")
_BORE_MODEL_DIA = _spec.BORE_DIA + min(_spec.BORE_DIA_BAND)

part_metadata(
    model_sources=("FACE_WIDTH", "OVERALL_LENGTH", "OUTSIDE_DIA", "BORE_DIA"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "south_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("FACE_WIDTH",)),
        "outward": ([0.0, 0.0, -1.0], ("FACE_WIDTH",)),
    },
)
requirement(
    "boss_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), OVERALL_LENGTH),),
    requirements=("length",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": OVERALL_LENGTH}, ("OVERALL_LENGTH",)),
        "outward": ([0.0, 0.0, 1.0], ("OVERALL_LENGTH",)),
        "length": (
            limits(OVERALL_LENGTH, _P["OverallLength"], unit=_spec.UNIT),
            ("OVERALL_LENGTH", *_PRINT),
        ),
        "length_nominal": (OVERALL_LENGTH, ("OVERALL_LENGTH",)),
        "length_from": ("south_face", ("OVERALL_LENGTH",)),
    },
    precision={"length": _P["OverallLength"]},
)
requirement(
    "tips",
    kind="outside_cylinder",
    faces=(CylinderFace(OUTSIDE_DIA),),
    requirements=("dia", "shoulder_length", "face_width", "runout_max"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("FACE_WIDTH",)),
        "axis": ([0.0, 0.0, 1.0], ("FACE_WIDTH",)),
        "dia": (
            limits(
                OUTSIDE_DIA,
                _P["OutsideDia"],
                (_spec.OUTSIDE_DIA_TOLERANCE_MM, -_spec.OUTSIDE_DIA_TOLERANCE_MM),
                unit=_spec.UNIT,
            ),
            ("OUTSIDE_DIA", "OUTSIDE_DIA_TOLERANCE_MM", *_PRINT),
        ),
        "nominal_dia": (OUTSIDE_DIA, ("OUTSIDE_DIA",)),
        "length_nominal": (SHOULDER_LENGTH, ("SHOULDER_LENGTH",)),
        # The full-tip shoulder's length and the teeth's whole width, both
        # from the south face.
        "shoulder_length": (
            limits(SHOULDER_LENGTH, _P["ShoulderLength"], _spec.SHOULDER_LENGTH_BAND, unit=_spec.UNIT),
            ("SHOULDER_LENGTH", "SHOULDER_LENGTH_BAND", *_PRINT),
        ),
        "face_width": (
            limits(FACE_WIDTH, _P["FaceWidth"], _spec.FACE_WIDTH_BAND, unit=_spec.UNIT),
            ("FACE_WIDTH", "FACE_WIDTH_BAND", *_PRINT),
        ),
        "face_width_nominal": (FACE_WIDTH, ("FACE_WIDTH",)),
        # Gear data (dt_crank_pinion_notes): the base tangent span is the
        # cut's reference (REF), the mesh accepted at assembly.
        "span_ref": (
            list(_spec.BASE_TANGENT_SPAN_LIMITS_MM),
            ("BASE_TANGENT_SPAN_LIMITS_MM",),
        ),
        "span_teeth": (_spec.BASE_TANGENT_SPAN_TEETH, ("BASE_TANGENT_SPAN_TEETH",)),
        "runout_max": (_spec.TOOTH_RUNOUT_TIR_MM, ("TOOTH_RUNOUT_TIR_MM",)),
        "teeth": (_spec.TEETH, ("TEETH",)),
        "cutter_dp": (_spec.DIAMETRAL_PITCH, ("DIAMETRAL_PITCH",)),
        "cutter_number": (_spec.CUTTER_NUMBER, ("CUTTER_NUMBER",)),
        "plunge_ref_mm": (_spec.TOOL_PLUNGE_MM, ("TOOL_PLUNGE_MM",)),
        "root_dia_ref_mm": (_spec.ROOT_DIA, ("ROOT_DIA",)),
    },
    precision={
        "dia": _P["OutsideDia"],
        "shoulder_length": _P["ShoulderLength"],
        "face_width": _P["FaceWidth"],
    },
)
requirement(
    "turned_band",
    kind="outside_cylinder",
    faces=(CylinderFace(_spec.TURNED_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, SHOULDER_LENGTH], ("SHOULDER_LENGTH",)),
        "axis": ([0.0, 0.0, 1.0], ("FACE_WIDTH",)),
        "dia": (
            limits(
                _spec.TURNED_DIA,
                _P["TurnedDia"],
                (_spec.TURNED_DIA_TOLERANCE_MM, -_spec.TURNED_DIA_TOLERANCE_MM),
                unit=_spec.UNIT,
            ),
            ("TURNED_DIA", "TURNED_DIA_TOLERANCE_MM", *_PRINT),
        ),
        "nominal_dia": (_spec.TURNED_DIA, ("TURNED_DIA",)),
        "length_nominal": (_spec.TURNED_LENGTH, ("TURNED_LENGTH",)),
    },
    precision={"dia": _P["TurnedDia"]},
)
requirement(
    "boss",
    kind="outside_cylinder",
    faces=(CylinderFace(BOSS_DIA, contains_z_mm=(FACE_WIDTH + OVERALL_LENGTH) / 2.0),),
    requirements=("dia", "shoulder_radius_max"),
    fields={
        "at": ([0.0, 0.0, FACE_WIDTH], ("FACE_WIDTH",)),
        "axis": ([0.0, 0.0, 1.0], ("FACE_WIDTH",)),
        "dia": (limits(BOSS_DIA, _P["BossDia"], unit=_spec.UNIT), ("BOSS_DIA", *_PRINT)),
        "nominal_dia": (BOSS_DIA, ("BOSS_DIA",)),
        "length_nominal": (_spec.BOSS_LENGTH, ("BOSS_LENGTH",)),
        "shoulder_radius_max": (SHOULDER_RADIUS, ("SHOULDER_RADIUS",)),
    },
    precision={"dia": _P["BossDia"], "shoulder_radius_max": _P["ShoulderRadius"]},
)
# The bore prints REAM THRU with no band (note 2: the crankshaft's seat is
# turned to it); ``dia`` is the fit's analysis band.
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(_BORE_MODEL_DIA),),
    requirements=("dia", "thru"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("BORE_DIA",)),
        "axis": ([0.0, 0.0, 1.0], ("BORE_DIA",)),
        "dia": (
            [_spec.BORE_DIA + min(_spec.BORE_DIA_BAND), _spec.BORE_DIA + max(_spec.BORE_DIA_BAND)],
            ("BORE_DIA", "BORE_DIA_BAND"),
        ),
        "nominal_dia": (_BORE_MODEL_DIA, ("BORE_DIA", "BORE_DIA_BAND")),
        "thru": (True, ("BORE_PROCESS_CALLOUT",)),
        "process": ("ream", ("BORE_PROCESS_CALLOUT",)),
    },
    precision={"dia": _P["BoreDia"]},
)
# The Ø1/8 retention-pin cross hole (REF), match-drilled and reamed through
# the boss and MHA-DT-11 together at assembly (note 3); its station from the
# boss end prints its own band (PinFromBossEnd). An assembly_hole, as
# dt_crank_hub's seam: no traveler makes it and its diameter is a REF, which
# a plain hole's banded `dia` would claim.
_PIN_CALLOUT = (("dt_crank_pinion_notes", "PIN_HOLE_CALLOUT"),)
requirement(
    "pin_hole",
    kind="assembly_hole",
    faces=(CylinderFace(_spec.PIN_DIA),),
    requirements=("thru", "process", "station"),
    fields={
        "at": ([-BOSS_DIA / 2.0, 0.0, _spec.PIN_STATION], ("BOSS_DIA", "PIN_STATION")),
        "axis": ([1.0, 0.0, 0.0], ("PIN_STATION",)),
        "dia_ref_mm": (_spec.PIN_DIA, ("PIN_DIA", *_PIN_CALLOUT)),
        "thru": (True, _PIN_CALLOUT),
        "process": ("match_drill", _PIN_CALLOUT),
        "made_at": ("assembly", _PIN_CALLOUT),
        "crosses": ("bore", ("PIN_STATION",)),
        "station": (
            limits(
                _spec.PIN_FROM_BOSS_END,
                _spec.PIN_FROM_BOSS_END_PLACES,
                (_spec.PIN_FROM_BOSS_END_TOL, -_spec.PIN_FROM_BOSS_END_TOL),
                unit=_spec.UNIT,
            ),
            ("PIN_FROM_BOSS_END", "PIN_FROM_BOSS_END_PLACES", "PIN_FROM_BOSS_END_TOL", "UNIT"),
        ),
        "station_nominal": (_spec.PIN_FROM_BOSS_END, ("PIN_FROM_BOSS_END",)),
        "station_from": ("boss_end", ("PIN_FROM_BOSS_END",)),
    },
    precision={"station": _spec.PIN_FROM_BOSS_END_PLACES},
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_crank_pinion"]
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
VIEW_SCALE = (3, 1)
FRONT_CENTER = (0.110, 0.150)
RIGHT_CENTER = (0.210, 0.150)
# Leave the current full-depth blank's isometric clear of the boss-diameter
# text and the border. The native bounding-box guard remains authoritative.
ISO_CENTER = (0.363, 0.150)

# Half the printed tooth-tip circle, in sheet metres: the face-view silhouette
# radius and the section's half-height, which every dimension is placed clear
# of; and half the printed boss, the section's height past the teeth.
HALF_OD = OUTSIDE_DIA * VIEW_SCALE[0] / 2000.0
HALF_BOSS = BOSS_DIA * VIEW_SCALE[0] / 2000.0


def _side_x(z_mm: float) -> float:
    """Sheet x of a model-z station in the longitudinal section.

    SolidWorks centres the derived view on its geometry, and this section lays
    model +Z to the RIGHT: the toothed south face (z = 0) is the left edge and
    the boss end is the right edge.
    """
    return RIGHT_CENTER[0] + (z_mm - OVERALL_LENGTH / 2.0) * VIEW_SCALE[0] / 1000.0

@_telemetry.traced("drawing.planar_centerline", label_param="label")
def _create_section_axis_centerline(
    adapter: Any,
    view: Any,
    *,
    label: str,
) -> Any:
    """Create the retained turning axis in the longitudinal-section sketch."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    name = view_name(adapter, view)
    if not drawing.ActivateView(name):
        raise RuntimeError(f"failed to activate section view {name!r} ({label})")
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(sketch_manager.AddToDB)
    previous_display = bool(sketch_manager.DisplayWhenAdded)
    sketch_manager.AddToDB = True
    sketch_manager.DisplayWhenAdded = True
    half_length = OVERALL_LENGTH / 2000.0
    try:
        centerline = sketch_manager.CreateCenterLine(
            -half_length - 0.001,
            0.0,
            0.0,
            half_length + 0.001,
            0.0,
            0.0,
        )
    finally:
        sketch_manager.AddToDB = previous_add_to_db
        sketch_manager.DisplayWhenAdded = previous_display
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    if centerline is None:
        raise RuntimeError(f"failed to create section-axis centerline ({label})")
    return centerline

def _position_section_caption(
    adapter: Any,
    view: Any,
    target: tuple[float, float],
) -> None:
    """Drop the A-A caption's scale and move it clear of the length dimensions.

    The section is drawn at the sheet's 3:1, so the caption keeps only its
    native name and letter fields (drawing-guidelines.md rule 9: a scale
    equal to the sheet's restates the title block), as
    draw_dt_cone_pivot_post captions its A-A.
    """
    bound_view = _early_bound(view, "IView")
    candidates = []
    for raw_note in bound_view.GetNotes() or ():
        note = _early_bound(raw_note, "INote")
        linked_text = str(note.PropertyLinkedText or "")
        if all(token in linked_text for token in ("<VLNAME>", "<VLLABEL>")):
            candidates.append(note)
    if len(candidates) != 1:
        raise RuntimeError(
            f"expected one native linked section caption, found {len(candidates)}"
        )
    note = candidates[0]
    note.PropertyLinkedText = SECTION_CAPTION_TEXT
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    if not annotation.SetPosition2(*target, 0.0):
        raise RuntimeError("failed to position crank-pinion section caption")
    rebuild_drawing(adapter, label="position crank-pinion section caption")
    position = tuple(float(value) for value in annotation.GetPosition())
    if math.dist(position[:2], target) > 1e-6:
        raise RuntimeError("crank-pinion section caption position did not persist")
    if str(note.PropertyLinkedText or "") != SECTION_CAPTION_TEXT:
        raise RuntimeError("crank-pinion section caption did not keep name-and-letter fields only")



# End view is pictorial (center mark only). All turned diameters sit on the
# longitudinal section beside their axial extents; BossProfile supplies the
# tooth-tip and bore as construction-only model dimensions so they import natively.
FRONT_KEEP: dict[str, tuple[float, float]] = {}
# Longitudinal section layout:
# - Above: BoreDia, OutsideDia, and the turned band step upward on the toothed
#   face side so dimension lines do not cross text; each links its mate note (#1652).
# - Below: lengths stack baseline from the toothed south face (shortest innermost).
#   ShoulderLength sits left of the faced end and FaceWidth right of the boss end
#   so their multi-line callouts clear extension lines; PinFromBossEnd reads from
#   the boss north face on row 1.
# - Right: BossDia sits on a vertical line past the boss end (centered on axis,
#   checked by _boss_dia_text_crossings); PinHoleDia leads up-right above the boss.
_SIDE_BOTTOM = RIGHT_CENTER[1] - HALF_OD
_SIDE_TOP = RIGHT_CENTER[1] + HALF_OD
BOSS_DIA_TEXT_X = _side_x(OVERALL_LENGTH) + 0.049
# Outside the faced end: centred clear of the end view's A arrow, with the
# widest stack callout still left of the faced end's extension line.
_LENGTH_TEXT_X = _side_x(0.0) - 0.0295
# Right of the boss-end extension line so overall/pin-station lines do not cross text.
_FACE_WIDTH_TEXT_X = _side_x(OVERALL_LENGTH) + 0.030
# Turned diameter and pin-hole callouts share the top row; turned diameter grows
# left from its leader, staying clear of the gear-data rows.
_TOP_ROW_Y = _SIDE_TOP + 0.065
# Tooth-face shoulder radius (R.016 MAX), tighter than title-block inside corners
# for MHA-DT-07 64T tooth-tip clearance (dt_crank_pinion_spec.SHOULDER_RADIUS).
# Leader rises nearly plumb 3 mm right of the arc center to an elbow 26 mm above
# the tooth tips, leaving the 3-row block (R.016 MAX / MHA-DT-07 / TIP CLR) clear
# of both the turned-diameter line (left) and the pin-hole leader (right, #290).
SHOULDER_ARC_CENTRE = (
    _side_x(FACE_WIDTH + SHOULDER_RADIUS),
    RIGHT_CENTER[1] + HALF_BOSS + SHOULDER_RADIUS * VIEW_SCALE[0] / 1000.0,
)
SHOULDER_RADIUS_ELBOW = (SHOULDER_ARC_CENTRE[0] + 0.003, _SIDE_TOP + 0.026)
SHOULDER_RADIUS_CALLOUT = "\n".join((MESH_GEAR_NUMBER, "TIP CLR"))
SHOULDER_RADIUS_ROWS = 3
SHOULDER_RADIUS_TEXT_HALF_WIDTH = 0.02428 / 2.0
SHOULDER_RADIUS_RUN_IN = SHOULDER_RADIUS_TEXT_HALF_WIDTH + 0.0035
SHOULDER_RADIUS_OVERRUN = 0.00174
RADIUS_SHOULDER_DROP = SHOULDER_RADIUS_ROWS * 0.0027781
# PinHoleDia leader runs from hole center to the left end of its callout
# underline (55.4 mm left of keep for a 43-char widest row, scaled by row width,
# sitting half the 5.56 mm row stack below the keep point).
PIN_HOLE_WIDEST_ROW = max(len(row) for row in PIN_HOLE_CALLOUT.splitlines())
PIN_HOLE_LINE_RUN_IN = 0.0554 * PIN_HOLE_WIDEST_ROW / 43
# The underline's left end stays where the 43-character callout put it
# (keep x 0.322), so the reference line keeps its slope off the boss top.
PIN_HOLE_ATTACH_X = 0.322 - 0.0554
PIN_HOLE_ROWS = 1 + len(PIN_HOLE_CALLOUT.splitlines())
PIN_HOLE_UNDERLINE_DROP = PIN_HOLE_ROWS * 0.0027781
RIGHT_KEEP = {
    # Two mm lower than the one-row callout's keep: the REAM row's link
    # grows the block by a row, which stays clear of the tip diameter's.
    "BoreDia": (_side_x(0.0) - 0.0095, _SIDE_TOP + 0.010),
    "OutsideDia": (_side_x(0.0) - 0.003, _SIDE_TOP + 0.027),
    "TurnedDia": (_side_x(SHOULDER_LENGTH + 1.5), _TOP_ROW_Y),
    "BossDia": (BOSS_DIA_TEXT_X, RIGHT_CENTER[1]),
    "PinHoleDia": (PIN_HOLE_ATTACH_X + PIN_HOLE_LINE_RUN_IN, _TOP_ROW_Y),
    "ShoulderLength": (_LENGTH_TEXT_X, _SIDE_BOTTOM - 0.019),
    # Banded text exceeds the hole-to-end span, so it sits right of the end witness.
    "PinFromBossEnd": (_side_x(OVERALL_LENGTH) + 0.016, _SIDE_BOTTOM - 0.006),
    "FaceWidth": (_FACE_WIDTH_TEXT_X, _SIDE_BOTTOM - 0.026),
    "OverallLength": (RIGHT_CENTER[0], _SIDE_BOTTOM - 0.043),
    "ShoulderRadius": (
        SHOULDER_RADIUS_ELBOW[0] + SHOULDER_RADIUS_RUN_IN,
        SHOULDER_RADIUS_ELBOW[1] + RADIUS_SHOULDER_DROP,
    ),
}
# Section caption top-center: below OverallLength's extension lines and left of
# the title block (x 216 mm), reading SECTION A-A only (_position_section_caption).
SECTION_CAPTION_XY = (0.190, 0.072)
# The native caption's fields: name and letter only, no scale compartment.
SECTION_CAPTION_TEXT = "<VLNAME> <VLLABEL>"
DIMENSION_TEXT_LINE_GAP = 0.0005
# BossDia text is centered on its dimension line (~13.1 mm wide); its right edge
# plus clearance sets the minimum X for the isometric outline.
BOSS_DIA_TEXT_HALF_WIDTH = 0.0075
ISO_TEXT_CLEARANCE = 0.003

# Each tight band links its mate note once (dt_crank_pinion_notes.DRAWING_NOTES):
# note 1 for 64T mesh and 120T cone-gear clearance, note 2 for crankshaft bore fit,
# and note 3 for pin fit.
DIMENSION_CALLOUTS = {
    "BoreDia": f"{BORE_PROCESS_CALLOUT}\nSEE NOTE {BORE_FIT_NOTE_NUMBER}",
    "OutsideDia": f"SEE NOTE {MESH_NOTE_NUMBER}",
    "TurnedDia": f"SEE NOTE {MESH_NOTE_NUMBER}",
    "ShoulderLength": f"SEE NOTE {MESH_NOTE_NUMBER}",
    "FaceWidth": f"SEE NOTE {MESH_NOTE_NUMBER}",
    # Reamed to the pin, so the size is a reference; the words carry the
    # operation and its mate, and link the pin's fit.
    "PinHoleDia": PIN_HOLE_CALLOUT,
    # The shoulder's R MAX is tighter than the title block's inside corners
    # for the 64T's tip clearance over the corner.
    "ShoulderRadius": SHOULDER_RADIUS_CALLOUT,
}
REFERENCE_DIMENSIONS = ("PinHoleDia",)


Point = tuple[float, float]


def _text_line_crossings(
    texts: Sequence[tuple[float, float, float]],
    lines: Sequence[tuple[Point, Point]],
    gap: float,
) -> list[tuple[Point, Point]]:
    """The horizontal ink lines that run through a dimension's text.

    ``texts`` are the display data's (x, y, height) text origins. The origin
    may be the text's base or its middle, so a text claims y - height ..
    y + height, widened by ``gap``; a horizontal line crosses it when its y is
    in that band and its x-span reaches the origin.
    """
    crossings = []
    for (x0, y0), (x1, y1) in lines:
        if abs(y1 - y0) > 1e-6:
            continue
        for x, y, height in texts:
            if abs(y0 - y) <= height + gap and min(x0, x1) <= x <= max(x0, x1):
                crossings.append(((x0, y0), (x1, y1)))
                break
    return crossings


def _boss_dia_text_crossings(adapter: Any, annotations: Sequence[Any]) -> None:
    """Fail when the boss diameter's text sits on one of its own lines."""
    for annotation in annotations:
        annotation = _early_bound(annotation, "IAnnotation")
        if dimension_name(adapter, annotation) != "BossDia":
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        data = _early_bound(display.GetDisplayData(), "IDisplayData")
        lines = []
        for index in range(int(data.GetLineCount())):
            line = tuple(float(value) for value in data.GetLineAtIndex2(index))
            if len(line) < 10:
                raise RuntimeError("BossDia: incomplete native dimension line")
            lines.append(((line[4], line[5]), (line[7], line[8])))
        texts = [
            (
                *(float(v) for v in tuple(data.GetTextPositionAtIndex(index))[:2]),
                float(data.GetTextHeightAtIndex(index)),
            )
            for index in range(int(data.GetTextCount()))
        ]
        crossings = _text_line_crossings(texts, lines, DIMENSION_TEXT_LINE_GAP)
        _telemetry.event(
            "drawing.boss_dia_text", texts=str(texts), lines=len(lines), crossings=len(crossings)
        )
        if not texts or crossings:
            raise RuntimeError(f"BossDia text {texts} sits on its lines {crossings}")
        return
    raise RuntimeError("BossDia never reached the longitudinal section")


def _dress_shoulder_radius(adapter: Any, annotations: Sequence[Any]) -> None:
    """Prove the section's imported ShoulderRadius prints the part's R MAX
    with its mate callout, and stop its leader at the corner arc.

    Read back: radial (not a diameter), measuring SHOULDER_RADIUS, the native
    swTolMAX the part set, the callout under it. ``ArcExtensionLineOrOppositeSide``
    False keeps the leader from running on through the arc centre into the boss
    (draw_pn_pen_rod._dress_shoulder_radius, draw_mg_output_fixture).
    """
    found = [
        annotation
        for annotation in annotations
        if dimension_name(adapter, annotation) == "ShoulderRadius"
    ]
    if len(found) != 1:
        raise RuntimeError(
            f"expected one ShoulderRadius on the longitudinal section, found {len(found)}"
        )
    annotation = _early_bound(found[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    if bool(display.Diametric):
        raise RuntimeError("the imported shoulder radius is not radial")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    if int(tolerance.Type) != SHOULDER_RADIUS_TOL_TYPE:
        raise RuntimeError(
            f"ShoulderRadius lost its native MAX type: {int(tolerance.Type)}"
        )
    if not math.isclose(
        float(dimension.SystemValue), SHOULDER_RADIUS / 1000.0, abs_tol=1e-9
    ):
        raise RuntimeError("ShoulderRadius does not measure the shoulder radius")
    callout = str(display.GetText(4) or "")  # swDimensionTextCalloutBelow
    if callout != SHOULDER_RADIUS_CALLOUT:
        raise RuntimeError(f"ShoulderRadius callout did not persist: {callout!r}")
    display.ArcExtensionLineOrOppositeSide = False
    if display.ArcExtensionLineOrOppositeSide is not False:
        raise RuntimeError("ShoulderRadius leader still runs to the opposite side")
    _telemetry.info(
        f"shoulder radius: text {display.GetText(1)!r}, MAX type, callout {callout!r}"
    )


def _isometric_clears_boss_dia(iso: Any) -> None:
    """Fail when the isometric starts under the boss diameter's text or leaves the border."""
    outline = tuple(float(value) for value in iso.GetOutline())
    if len(outline) != 4:
        raise RuntimeError(f"isometric has invalid bounds {outline}")
    _telemetry.event("drawing.isometric_outline", outline=str(outline))
    text_right = BOSS_DIA_TEXT_X + BOSS_DIA_TEXT_HALF_WIDTH + ISO_TEXT_CLEARANCE
    if outline[0] < text_right:
        raise RuntimeError(
            f"isometric outline {outline} starts left of the boss diameter text's {text_right:.4f}"
        )
    if outline[2] > SHEET_INNER_BORDER[2]:
        raise RuntimeError(
            f"isometric outline {outline} left the inner border {SHEET_INNER_BORDER}"
        )

SHEET_INNER_BORDER = (0.0127, 0.0127, 0.4191, 0.2667)
# The numbered notes' top-left corner: under the section caption (one row,
# top 0.072) and the length stack, left of the title block (x 0.216), so the
# block's 2.5 mm rows run the full width to the title block.
MANUFACTURING_NOTES_XY = (0.016, 0.060)


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open crank-pinion source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Gear Data",
            "Manufacturing Notes",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Gear Data",
            "Manufacturing Notes",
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
            0: "Crank Pinion Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "crank pinion; steel; 16T spur",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # Set highest curve resolution before placing views so involute tooth ends
    # render smoothly in the 3:1 isometric instead of faceted polygons.
    set_precise_curve_quality(adapter, label="crank-pinion")

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    right = create_section_view(
        adapter,
        front,
        line_start=(FRONT_CENTER[0], FRONT_CENTER[1] - HALF_OD - 0.005),
        line_end=(FRONT_CENTER[0], FRONT_CENTER[1] + HALF_OD + 0.005),
        view_xy=RIGHT_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="crank pinion longitudinal centre section",
    )
    _position_section_caption(adapter, right, SECTION_CAPTION_XY)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    for view in (front, right, iso):
        set_hidden_lines_removed(adapter, view)
    _isometric_clears_boss_dia(iso)
    # Hide isometric tangent edges to remove the tooth-band shoulder seam while
    # keeping sharp flank/tip boundaries and silhouettes.
    iso.SetDisplayTangentEdges2(0)  # swTangentEdgesHidden
    if int(iso.GetDisplayTangentEdges2()) != 0:
        raise RuntimeError("failed to hide isometric tangent edges")
    iso.UpdateViewDisplayGeometry()

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    right_annotations = curate_view_dimensions(
        adapter,
        right,
        keep=RIGHT_KEEP,
        view_label="longitudinal section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    set_dimension_callouts(
        adapter, [*front_annotations, *right_annotations], DIMENSION_CALLOUTS
    )
    # The hole is reamed to fit the pin, so its modeled size reads as a
    # reference nominal; the callout under it carries what governs.
    set_reference_dimensions(adapter, right_annotations, REFERENCE_DIMENSIONS)
    assert_imported_precision(
        adapter, front_annotations + right_annotations, DRAWING_PRECISION_BY_NAME
    )
    _boss_dia_text_crossings(adapter, right_annotations)
    _dress_shoulder_radius(adapter, right_annotations)
    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to pinion bore")
    if not auto_center_marks(adapter, right, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to the pin cross-hole")
    # Longitudinal section centerline marks the lathe axis; cutting the bore
    # exposes visible edges so BoreDia never attaches to hidden lines.
    _create_section_axis_centerline(
        adapter,
        right,
        label="crank pinion axis",
    )

    add_property_linked_note(adapter, "Gear Data", 0.016, 0.258, char_height=0.0025)
    add_property_linked_note(
        adapter, "Manufacturing Notes", *MANUFACTURING_NOTES_XY, char_height=0.0025
    )
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Crank Pinion Manufacturing Drawing",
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

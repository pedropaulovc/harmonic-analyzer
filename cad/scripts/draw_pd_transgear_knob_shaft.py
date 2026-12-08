r"""Create the manufacturing drawing for the transgear knob shaft (MHA-PD-08).

A turned side view, aligned rear and front end views, a 10:1 detail of the
front neck, VIEW C (the gear end from the stud tip at 4:1, named by a viewing
arrow on the side view), and an isometric.
The side view imports the source-owned turned sizes; each chucking's
lengths run from its faced end: the stud's stations from the tip face, the
controlled overall to the rear face, the journal a reference.  Each tight
band names its mate once (drawing-guidelines.md rule 4): the journal's
running fit is a numbered note its callout links by "SEE NOTE n"; the
knurled band's press fit in the MHA-PD-22 drive collar is the knurl Ø's own
callout, authored on the part and read back here (owner ruling 2026-11-29
(#3902, operation video 2:07/3:35)); the mesh with the disc is the gear
data block's, which prints the depth of cut (.0467 MAX, the pinion cut to
mesh with the made disc) and the span as a reference.  The front end view
carries the leadered tooth-edge note.  VIEW C carries the gear's native root
envelope (MIN).  The rear view identifies the actual running journal datum
and calls out the rear #2-56 tap natively.  The 1/4-20 thread callout
belongs to its real thread blank.  Cutter identity and approved inspection
controls are properties of the saved source, never values retyped here.
The source-linked formed-flank callout carries radial TIR, the paid
pitch-index range at REF pitch diameter, all-space/wrap receiving and the
certified pin. Neither span thickness nor a pin-centre radius substitutes
for that independent index control.
The rear end is tapped #2-56 for the MHA-PD-VN-71 cup screw. This script
does not certify a native build or release a prototype toothspace runout
grade.
"""

from __future__ import annotations

import argparse
import itertools
import math
import sys
import textwrap
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    dimension_name,
    place_view,
    remove_notes_matching,
)

import _config
from _check import check
from _com import _early_bound
from _drawing_centerline import add_view_centerline
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
    view_name,
)
from _column_clamp_drawing import set_hole_callout_below
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_edge_dimensions import add_edge_dimension
from _drawing_edges import visible_view_entities
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_finish import add_surface_finish
from _drawing_gdt import add_datum_feature
from _drawing_leader_notes import add_attached_note, add_leader_note
from _drawing_view_arrow import square_view_arrow
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _gear_drawing_entities import visible_circle_edge
from _hole_callout_thread_class import omit_title_block_thread_class
from _holes import DIAMETER_TOLERANCE_MM, _verify_tap_metadata
from _gtol_face_resolve import resolve_faces
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from paper_drive_stock_drawing import add_toothspace_callout, require_source_control
import pd_transgear_knob_bush_geometry as BUSH
from pd_paper_drive_assembly_steps import step_ref
from _layout_audit import TEXT_CLEARANCE_HEIGHTS, TEXT_SEPARATION_HEIGHTS
from _layout_geometry import Box
from pd_transgear_knob_shaft_spec import (
    CUTTER_NUMBER,
    CUTTER_TOOTH_RANGE,
    FRONT_CORNER_RADIUS,
    FRONT_RELIEF_DIA,
    FRONT_RELIEF_WIDTH,
    DIAMETRAL_PITCH,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    FACE_WIDTH,
    FACE_WIDTH_CALLOUT,
    JOURNAL_DIA,
    JOURNAL_DIA_BAND,
    KNURL_CALLOUT,
    KNURL_DIA,
    KNURL_DIA_TEXT_PREFIX,
    KNURL_DIA_TEXT_SUFFIX,
    KNURL_FRONT_Z,
    KNURL_LENGTH,
    KNURL_REAR_Z,
    OUTSIDE_DIA,
    PRESSURE_ANGLE_DEG,
    PART_DATUMS,
    REAR_END_Z,
    REAR_TAP_DEPTH_PLACES,
    REAR_TAP_DRILL_DEPTH,
    REAR_TAP_DRILL_DIA,
    REAR_TAP_DRILL_DIA_PLACES,
    REAR_TAP_FULL_THREAD_MIN,
    REAR_TAP_SPEC,
    PITCH_DIA,
    SURFACE_FINISHES,
    STOCK_PROFILE,
    GAP_AZIMUTH_DEG,
    SPAN_TEETH,
    SINGLE_MAX_SUFFIX,
    SINGLE_MIN_SUFFIX,
    TOOTH_SPACE_GAUGE_PIN_DIA_MM,
    TOOTH_SPACE_CALLOUT,
    TOOTH_SPACE_CALLOUT_PROPERTY,
    TEETH,
    THREAD_CALLOUT,
    THREAD_END_Z,
    TIP_CHAMFER,
    TIP_CHAMFER_CALLOUT,
    TIP_STATION,
    WHOLE_DEPTH,
    TIP_Z,
    inch_text,
)
from pd_transgear_knob_shaft_drawing_spec import DRAWING_REFERENCE_PRECISION
import pd_transgear_knob_shaft_spec as _spec
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import drilled_limits, limits

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_transgear_knob_shaft"]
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

# The retained shaft stations fit at 3:1. Inspection carriers use a separate
# aligned front end view, not the journal-obscured rear projection.
SHEET_SCALE = (3.0, 1.0)
VIEW_SCALE = (3, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1]
# The rear end and F keep the sheet places they had before the stud
# shortened to the 1/4-20 (owner ruling 2026-11-29, #3902): the GEAR DATA
# block on the left and the journal's callouts are laid out against them,
# and the shorter stud leaves the right more room for the notes.
SIDE_CENTER = (0.1745, 0.160)
# Third-angle: rear face is the side view's left end, so the rear view sits
# left of it on the shaft axis.
END_CENTER = (0.045, SIDE_CENTER[1])
FRONT_CENTER = (0.335, SIDE_CENTER[1])
# Upper right, over the tooth-edge note.
ISO_CENTER = (0.370, 0.228)
ISO_SCALE = (1, 1)
_BBOX_MID_Z = (TIP_Z + REAR_END_Z) / 2.0


def _sheet_x(model_z_mm: float) -> float:
    """Sheet X of a model-Z station on the side view (model +Z runs left).

    The view is centred on the model bbox, stud tip to rear face.
    """
    return SIDE_CENTER[0] + (_BBOX_MID_Z - model_z_mm) * _S / 1000.0


def _sheet_y(radius_mm: float) -> float:
    """Sheet Y of a point ``radius_mm`` above the shaft axis (model +Y up)."""
    return SIDE_CENTER[1] + radius_mm * _S / 1000.0


REAR_X = _sheet_x(REAR_END_Z)
PINION_REAR_X = _sheet_x(FACE_WIDTH)
F_X = _sheet_x(0.0)
NECK_X = _sheet_x(-FRONT_RELIEF_WIDTH)
KNURL_END_X = _sheet_x(KNURL_FRONT_Z)
THREAD_END_X = _sheet_x(THREAD_END_Z)
TIP_X = _sheet_x(TIP_Z)
# Where the thread blank meets the tip chamfer.
CHAMFER_START_X = _sheet_x(-(TIP_STATION - TIP_CHAMFER))
HALF_OD = OUTSIDE_DIA * _S / 2000.0

# Turned sizes stay beside their own axial regions. Baseline lengths nest
# below F.
_ABOVE_Y = SIDE_CENTER[1] + HALF_OD + 0.016
_ROW_PITCH = 0.010
_ROW_Y = tuple(SIDE_CENTER[1] - HALF_OD - 0.016 - i * _ROW_PITCH for i in range(6))
# Raise overall text 5 mm above its row so its dimension line stands clear
# over VIEW C below.
_OVERALL_LIFT = 0.005
# The face width's value and its two-row stack callout, ~58 mm wide.
FACE_WIDTH_BLOCK_HALF_WIDTH = 0.029
# Mates named once at their tight bands (drawing-guidelines rule 4), by the
# config's part name (less the family's "TRANSGEAR") and number.
THUMBNUT_NUMBER = _config.parts("pd-transgear-thumbnut")["number"]


def _mate_name(part: dict) -> str:
    """A mate as the shop reads it: its config title, less the family word
    every part on the sheet shares, and its part number. Callers read the row
    by a literal key, so the drawing's config inputs stay per-row."""
    title = part["title"].upper().removeprefix("TRANSGEAR ")
    return f"{title} {part['number']}"


# The journal is made to fit (drawing-guidelines rule 4, form 2): turned
# last to the MHA-PD-28 bush's reamed bore and tried
# in it, so it prints REF and no limits.  JOURNAL_DIA_BAND stays the
# analysis band (the modelled result of that fitting) and this the
# clearance the stacks consume; neither prints.
JOURNAL_CLEARANCE_MM = (
    BUSH.BORE_DIA + min(BUSH.BORE_DIA_LIMITS) - (JOURNAL_DIA + max(JOURNAL_DIA_BAND)),
    BUSH.BORE_DIA + max(BUSH.BORE_DIA_LIMITS) - (JOURNAL_DIA + min(JOURNAL_DIA_BAND)),
)
# Numbered notes linked by "SEE NOTE n": the journal's running fit, the
# knurl's engaged length in the collar (linked from the knurl's reference
# length, the one dimension that is that length) and the thread's end.  The
# knurl's press fit is its own callout (KNURL_CALLOUT).  Placed right of the
# overall's tip witness line above the title block (<=70 chars/line at
# 2.2 mm font height).
JOURNAL_FIT_NOTE = 1
KNURL_LENGTH_NOTE = 2
THREAD_NOTE = 3
NOTES_LINE_CHARS_MAX = 70
_COLLAR = _mate_name(_config.parts("pd-transgear-drive-collar"))
NOTE_TEXTS = (
    (
        JOURNAL_FIT_NOTE,
        f"RUNNING FIT IN {_mate_name(_config.parts('pd-transgear-knob-bush'))}: "
        "TURN TO ITS REAMED BORE, TURNS FREE WITH NO SHAKE.",
    ),
    # Owner ruling 2026-11-29 (#3902, operation video 3:35): the knurl ends
    # inside the collar's body, so the press never loads its pilot.
    (KNURL_LENGTH_NOTE, f"KNURL LENGTH ENGAGED IN {_COLLAR} BODY."),
    (THREAD_NOTE, f"FULL THREAD FOR {_mate_name(_config.parts('pd-transgear-thumbnut'))}."),
)
# Rule 7: a note runs to four short lines at most.
NOTE_LINES_MAX = 4
NOTE_LINES = tuple(
    tuple(
        textwrap.wrap(f"{number}. {text}", NOTES_LINE_CHARS_MAX, break_on_hyphens=False)
    )
    for number, text in NOTE_TEXTS
)
if max(map(len, NOTE_LINES)) > NOTE_LINES_MAX:
    raise AssertionError("a numbered note runs past four lines")
NOTES = "\n".join(("NOTES:", *(line for lines in NOTE_LINES for line in lines)))
if max(map(len, NOTES.splitlines())) > NOTES_LINE_CHARS_MAX:
    raise AssertionError("a numbered note line runs past the open field")
JOURNAL_FIT_LINK = f"SEE NOTE {JOURNAL_FIT_NOTE}"
KNURL_LENGTH_LINK = f"SEE NOTE {KNURL_LENGTH_NOTE}"
THREAD_LINK = f"SEE NOTE {THREAD_NOTE}"

# Feature-export declarations (cad/docs/pipeline/features-travelers.md), in
# the model frame: the shaft's axis +Z rearward, z = 0 the pinion's front
# face F; the stud runs forward (-Z) to the tip face, the journal rearward
# (+Z) from the pinion's rear face to the rear end. The teeth are B-spline
# flanks no selector names, so the gear data the traveler cuts and checks to
# rides on the tip cylinder.
_P = DRAWING_PRECISION_BY_NAME
_PRINT = ("UNIT", "DRAWING_PRECISION_BY_NAME")
_FACE_BAND = (_spec.FACE_WIDTH_BAND, -_spec.FACE_WIDTH_BAND)

part_metadata(
    model_sources=("FACE_WIDTH", "OUTSIDE_DIA", "JOURNAL_DIA", "TIP_STATION", "JOURNAL_LENGTH"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "tip_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), TIP_STATION),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": TIP_Z}, ("TIP_Z",)),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
        # CHAMFER 45° TO MINOR: the leg that reaches the thread's basic minor.
        "chamfer_ref_mm": (TIP_CHAMFER, ("TIP_CHAMFER",)),
    },
)
requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("station",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("__frame__",)),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
        "station": (
            limits(TIP_STATION, _P["TipStation"], unit=_spec.UNIT),
            ("TIP_STATION", *_PRINT),
        ),
        "station_nominal": (TIP_STATION, ("TIP_STATION",)),
        "station_from": ("tip_face", ("TIP_STATION",)),
    },
    precision={"station": _P["TipStation"]},
)
requirement(
    "pinion_rear",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), FACE_WIDTH),),
    requirements=("width", "root_radius_max"),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": FACE_WIDTH}, ("FACE_WIDTH",)),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
        "width": (
            limits(FACE_WIDTH, _P["FaceWidth"], _FACE_BAND, unit=_spec.UNIT),
            ("FACE_WIDTH", "FACE_WIDTH_BAND", *_PRINT),
        ),
        "width_nominal": (FACE_WIDTH, ("FACE_WIDTH",)),
        "width_from": ("front_face", ("FACE_WIDTH",)),
        "root_radius_max": (
            _spec.JOURNAL_CORNER_RADIUS_MAX,
            ("JOURNAL_CORNER_RADIUS_MAX",),
        ),
    },
    precision={"width": _P["FaceWidth"], "root_radius_max": _P["JournalCornerRadius"]},
)
requirement(
    "rear_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), REAR_END_Z),),
    requirements=("length", "chamfer"),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": REAR_END_Z}, ("REAR_END_Z",)),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
        "length": (
            limits(_spec.JOURNAL_LENGTH, _P["JournalLength"], unit=_spec.UNIT),
            ("JOURNAL_LENGTH", *_PRINT),
        ),
        "length_nominal": (_spec.JOURNAL_LENGTH, ("JOURNAL_LENGTH",)),
        "length_from": ("pinion_rear", ("JOURNAL_LENGTH",)),
        "overall_ref_mm": (_spec.OVERALL_LENGTH, ("OVERALL_LENGTH",)),
        "chamfer": (
            [_spec.REAR_CHAMFER_MIN, _spec.REAR_CHAMFER_MAX],
            ("REAR_CHAMFER_MIN", "REAR_CHAMFER_MAX"),
        ),
        "chamfer_nominal": (_spec.REAR_CHAMFER, ("REAR_CHAMFER",)),
    },
    precision={"length": _P["JournalLength"], "chamfer": _P["RearChamferSize"]},
)
requirement(
    "tips",
    kind="outside_cylinder",
    faces=(CylinderFace(OUTSIDE_DIA),),
    requirements=("dia", "plunge_max", "runout_max", "root_dia_min_mm"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            limits(OUTSIDE_DIA, _P["OutsideDia"], _spec.OUTSIDE_DIA_BAND, unit=_spec.UNIT),
            ("OUTSIDE_DIA", "OUTSIDE_DIA_BAND", *_PRINT),
        ),
        "nominal_dia": (OUTSIDE_DIA, ("OUTSIDE_DIA",)),
        "length_nominal": (FACE_WIDTH, ("FACE_WIDTH",)),
        # Gear data: the depth of cut's one limit below the nominal tip
        # circle (the pinion is cut to mesh with the made MHA-PD-06 disc,
        # owner ruling 2026-12-02, Q51 C2; ``plunge_ref_mm`` is the nominal
        # REF), the base tangent span over ``span_teeth`` teeth as its
        # reference (REF), and the tooth-space runout to the journal over
        # the gauge pin.
        "plunge_max": (_spec.DEPTH_MAX, ("DEPTH_MAX",)),
        "mesh_mate": (_spec.MESH_MATE_NUMBER, ("MESH_MATE_NUMBER",)),
        # The fitting window's shallow end (REF): a pinion fitted to any
        # disc inside MHA-PD-06's band lands at or below it; the fit's first
        # pass.
        "plunge_fit_min_mm": (_spec.DEPTH_LIMITS[0], ("DEPTH_LIMITS",)),
        "span_ref": (list(_spec.SPAN_LIMITS), ("SPAN_LIMITS",)),
        "span_teeth": (SPAN_TEETH, ("SPAN_TEETH",)),
        "runout_max": (_spec.TOOTH_SPACE_RUNOUT_TIR_MM, ("TOOTH_SPACE_RUNOUT_TIR_MM",)),
        "runout_pin_dia_mm": (
            TOOTH_SPACE_GAUGE_PIN_DIA_MM,
            ("TOOTH_SPACE_GAUGE_PIN_DIA_MM",),
        ),
        "teeth": (TEETH, ("TEETH",)),
        "cutter_dp": (DIAMETRAL_PITCH, ("DIAMETRAL_PITCH",)),
        "cutter_number": (CUTTER_NUMBER, ("CUTTER_NUMBER",)),
        "cutter_dia_mm": (_spec.CUTTER_DIA, ("CUTTER_DIA",)),
        "plunge_ref_mm": (WHOLE_DEPTH, ("WHOLE_DEPTH",)),
        "root_dia_min_mm": (_spec.ROOT_DIA_MIN, ("ROOT_DIA_MIN",)),
    },
    precision={
        "dia": _P["OutsideDia"],
        "plunge_max": _spec.DEPTH_PLACES,
        "root_dia_min_mm": _P["RootDia"],
    },
)
# (Ø.2490) is a reference: the journal is turned to the MHA-PD-28 bush's
# reamed bore (note 1); ``dia_ref`` is that one reference size, its analysis
# band stays in the spec.
requirement(
    "journal",
    kind="journal",
    faces=(CylinderFace(JOURNAL_DIA),),
    requirements=("dia_ref", "finish_ra"),
    fields={
        "at": ([0.0, 0.0, FACE_WIDTH], ("FACE_WIDTH",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia_ref": (JOURNAL_DIA, ("JOURNAL_DIA", *_PRINT)),
        "nominal_dia": (JOURNAL_DIA, ("JOURNAL_DIA",)),
        "length_nominal": (_spec.JOURNAL_LENGTH, ("JOURNAL_LENGTH",)),
        "datum": ("A", ("PART_DATUMS",)),
        # The drawing's Ra 63 on the journal.
        "finish_ra": (_spec.MACHINED_UM, ("SURFACE_FINISHES",)),
    },
    precision={"dia_ref": _P["JournalDia"], "finish_ra": 1},
)
# The neck at F: the knurl wheel's run-out, .030 wide, corners R.004 MAX.
requirement(
    "neck",
    kind="groove",
    faces=(CylinderFace(FRONT_RELIEF_DIA),),
    requirements=("dia", "width", "corner_radius_max"),
    fields={
        "at": ([0.0, 0.0, _spec.KNURL_REAR_Z], ("KNURL_REAR_Z",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            [_spec.FRONT_RELIEF_DIA_MIN, _spec.FRONT_RELIEF_DIA_MAX],
            ("FRONT_RELIEF_DIA_MIN", "FRONT_RELIEF_DIA_MAX"),
        ),
        "nominal_dia": (FRONT_RELIEF_DIA, ("FRONT_RELIEF_DIA",)),
        "width": (
            [_spec.FRONT_RELIEF_WIDTH_MIN, _spec.FRONT_RELIEF_WIDTH_MAX],
            ("FRONT_RELIEF_WIDTH_MIN", "FRONT_RELIEF_WIDTH_MAX"),
        ),
        "width_nominal": (FRONT_RELIEF_WIDTH, ("FRONT_RELIEF_WIDTH",)),
        "width_from": ("front_face", ("FRONT_RELIEF_WIDTH",)),
        "corner_radius_max": (FRONT_CORNER_RADIUS, ("FRONT_CORNER_RADIUS",)),
    },
    precision={
        "dia": _P["FrontReliefDia"],
        "width": _P["FrontReliefWidth"],
        "corner_radius_max": _P["FrontCornerRadius"],
    },
)
# (Ø.2510) is a reference: the crests are turned last to the MHA-PD-22
# collar's measured bore plus ``diametral_interference``; the band's front
# edge prints from the tip. Its own kind, not an outside cylinder: its one
# station is the front edge, located from the tip face.
requirement(
    "knurl",
    kind="knurl",
    faces=(CylinderFace(KNURL_DIA),),
    requirements=("front_station", "diametral_interference"),
    fields={
        "at": ([0.0, 0.0, KNURL_FRONT_Z], ("KNURL_FRONT_Z",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia_ref": (KNURL_DIA, ("KNURL_DIA",)),
        "diametral_interference": (list(_spec.KNURL_INTERFERENCE), ("KNURL_INTERFERENCE",)),
        "tpi": (_spec.KNURL_TPI, ("KNURL_TPI",)),
        "blank_dia_ref_mm": (_spec.KNURL_BLANK_DIA, ("KNURL_BLANK_DIA",)),
        "front_station": (
            limits(_spec.KNURL_FRONT_FROM_TIP, _P["KnurlFromTip"], unit=_spec.UNIT),
            ("KNURL_FRONT_FROM_TIP", *_PRINT),
        ),
        "front_station_nominal": (_spec.KNURL_FRONT_FROM_TIP, ("KNURL_FRONT_FROM_TIP",)),
        "front_station_from": ("tip_face", ("KNURL_FRONT_FROM_TIP",)),
        "length_min_mm": (_spec.KNURL_LENGTH_MIN, ("KNURL_LENGTH_MIN",)),
        "length_nominal": (
            _spec.KNURL_REAR_Z - KNURL_FRONT_Z, ("KNURL_REAR_Z", "KNURL_FRONT_Z")
        ),
    },
    precision={"front_station": _P["KnurlFromTip"], "diametral_interference": 4},
)
requirement(
    "relief",
    kind="relief",
    faces=(CylinderFace(_spec.RELIEF_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, THREAD_END_Z], ("THREAD_END_Z",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            [_spec.RELIEF_DIA_MIN, _spec.RELIEF_DIA_MAX],
            ("RELIEF_DIA_MIN", "RELIEF_DIA_MAX"),
        ),
        "nominal_dia": (_spec.RELIEF_DIA, ("RELIEF_DIA",)),
    },
    precision={"dia": _P["ReliefDia"]},
)
# 1/4-20 UNC, class 2A by the title block, full thread to the relief; the
# blank's (Ø.245) is a reference inside the 2A major's limits. Located at
# the thread's end, running toward the tip, so its end station reads from
# the tip face.
requirement(
    "thread",
    kind="external_thread",
    faces=(CylinderFace(_spec.THREAD_BLANK_DIA),),
    requirements=("major", "end_station"),
    fields={
        "at": ([0.0, 0.0, THREAD_END_Z], ("THREAD_END_Z",)),
        "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
        "thread": (_spec.THREAD, ("THREAD",)),
        "tpi": (_spec.THREADS_PER_IN, ("THREADS_PER_IN",)),
        "major": (list(_spec.THREAD_MAJOR_2A), ("THREAD_MAJOR_2A",)),
        "nominal_dia": (_spec.THREAD_BLANK_DIA, ("THREAD_BLANK_DIA",)),
        "minor_basic_mm": (_spec.THREAD_BASIC_MINOR, ("THREAD_BASIC_MINOR",)),
        "end_station": (
            limits(_spec.THREAD_END_FROM_TIP, _P["ThreadEndFromTip"], unit=_spec.UNIT),
            ("THREAD_END_FROM_TIP", *_PRINT),
        ),
        "end_station_nominal": (_spec.THREAD_END_FROM_TIP, ("THREAD_END_FROM_TIP",)),
        "end_station_from": ("tip_face", ("THREAD_END_FROM_TIP",)),
    },
    precision={"major": 4, "end_station": _P["ThreadEndFromTip"]},
)
# Ø.070 ↓.42, 2-56 UNC ↓.34 min, on the axis in the rear end; class 2B by
# the title block.
requirement(
    "rear_tap",
    kind="threaded_hole",
    faces=(CylinderFace(REAR_TAP_DRILL_DIA),),
    requirements=("dia", "drill_depth", "thread_depth_min"),
    fields={
        "at": ([0.0, 0.0, REAR_END_Z], ("REAR_END_Z",)),
        "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
        "thread": (f"{_spec.REAR_TAP_THREAD} UNC-2B", ("REAR_TAP_THREAD",)),
        "dia": (
            drilled_limits(REAR_TAP_DRILL_DIA, REAR_TAP_DRILL_DIA_PLACES, unit=_spec.UNIT),
            ("REAR_TAP_DRILL_DIA", "REAR_TAP_DRILL_DIA_PLACES", "UNIT"),
        ),
        "nominal_dia": (REAR_TAP_DRILL_DIA, ("REAR_TAP_DRILL_DIA",)),
        "drill_depth": (
            limits(REAR_TAP_DRILL_DEPTH, REAR_TAP_DEPTH_PLACES, unit=_spec.UNIT),
            ("REAR_TAP_DRILL_DEPTH", "REAR_TAP_DEPTH_PLACES", "UNIT"),
        ),
        "drill_depth_nominal": (REAR_TAP_DRILL_DEPTH, ("REAR_TAP_DRILL_DEPTH",)),
        "thread_depth_min": (REAR_TAP_FULL_THREAD_MIN, ("REAR_TAP_FULL_THREAD_MIN",)),
    },
    precision={
        "dia": REAR_TAP_DRILL_DIA_PLACES,
        "drill_depth": REAR_TAP_DEPTH_PLACES,
        "thread_depth_min": REAR_TAP_DEPTH_PLACES,
    },
)

# The sheet's notes for the feature manifest (export_features._notes_module).
DRAWING_NOTES = NOTES

# GEAR DATA block: cutting rows, the depth of cut and the mate (MHA-PD-06).
# Owner ruling 2026-12-02 (Pedro), Q51 C2: the pinion is cut to mesh with
# the made disc, depth .0467 MAX (the cutter's supported deepest), nominal
# REF (the WHOLE DEPTH row); rule 4 form 2, the member made last prints the
# acceptance, so the disc is made first. No backlash number prints (owner
# ruling 2026-11-24, #2417). The span prints as a reference in parentheses
# (Q45 c). Wrap long rows so the block ends left of REAR_X (#2019).
# The trial mesh on the made disc at DETAIL K's extended centre is MHA-PD-00's
# located step: the pair is accepted there.
TRIAL_MESH_STEP = step_ref("arm-plate-located")
GEAR_DATA_ROWS = (
    ("NUMBER OF TEETH", f"{TEETH}"),
    ("DIAMETRAL PITCH", f"{DIAMETRAL_PITCH:.2f}"),
    ("PRESSURE ANGLE", f"{PRESSURE_ANGLE_DEG:.1f} DEG"),
    ("PITCH DIAMETER (REF)", inch_text(PITCH_DIA, 4)),
    ("WHOLE DEPTH (REF)", inch_text(WHOLE_DEPTH, 4)),
    ("CUTTER", f"#{CUTTER_NUMBER}, {CUTTER_TOOTH_RANGE[0]}-{CUTTER_TOOTH_RANGE[1]}T"),
    (
        "DEPTH OF CUT",
        f"{_spec.DEPTH_MAX_TEXT}\n"
        f"   BELOW THE \u00d8{inch_text(OUTSIDE_DIA, 4)} TIP",
    ),
    (
        f"SPAN OVER {SPAN_TEETH} TEETH",
        f"\n   ({inch_text(_spec.SPAN_LIMITS[0], _spec.SPAN_PLACES)} TO "
        f"{inch_text(_spec.SPAN_LIMITS[1], _spec.SPAN_PLACES)})",
    ),
    ("MATES WITH", "\n   ".join(_mate_name(_config.parts("pd-rack-pinion")).rsplit(" ", 1))),
    (
        f"CUT TO MESH WITH {_spec.MESH_MATE_NUMBER}",
        f"\n   RUNS WITH NO TIGHT SPOT\n   AT {TRIAL_MESH_STEP}",
    ),
)
GEAR_DATA_NOTE = "\n".join(
    ("GEAR DATA", *(f"{label}:  {value}" for label, value in GEAR_DATA_ROWS))
)
# SolidWorks above-callouts print as one line only (newlines are ignored),
# centred on the dimension text (~110.6 mm for 40 chars).
ABOVE_CALLOUT_CHAR_WIDTH = 0.1106243 / 40
# The lowest row of the vertical Ø texts, 3 mm under the first above-row
# (its shoulder 10 mm over the journal).
_DIA_ROW_Y0 = _ABOVE_Y - 0.003
# The printed text of the side view's vertical Ø dimensions, the journal
# root's R.004 MAX, the overall and the face width as the layout audit read
# it on the farm sheet (run 20261130T103659311Z, layout-audit text boxes):
# (left, bottom, right, top) from each keep, over every row of value,
# tolerance and callouts.  The knurl's value prints over its callout's
# three rows.  They hold while the text does.
TEXT_EXTENTS: dict[str, tuple[float, float, float, float]] = {
    "OutsideDia": (-0.0351, -0.0064, -0.0001, 0.0062),
    "KnurlDia": (-0.0942, -0.0106, -0.0002, 0.0101),
    "ReliefDia": (-0.0685, -0.0046, -0.0002, 0.0045),
    "JournalDia": (0.0001, -0.0055, 0.0234, 0.0045),
    "JournalCornerRadius": (-0.0115, -0.0018, 0.0117, 0.0017),
    "OverallLength": (-0.0057, -0.0027, 0.0056, 0.0018),
    "FaceWidth": (-0.0287, -0.0077, 0.0287, 0.0073),
}
# Each leader shoulder's depth under its keep, same run.
SHOULDER_DROP = {"OutsideDia": 0.0073, "JournalCornerRadius": 0.0028}
# The sheet's text rows are 3.57 mm high (same run); the audit's text
# clearance and separation are fractions of that height.
TEXT_HEIGHT = 0.00357
TEXT_CLEARANCE = TEXT_CLEARANCE_HEIGHTS * TEXT_HEIGHT
TEXT_SEPARATION = TEXT_SEPARATION_HEIGHTS * TEXT_HEIGHT
# The overall's dimension line runs 2.7 mm under its keep (same run).
OVERALL_LINE_DROP = 0.0027
# The knurl's Ø (KNURL_CALLOUT under it, three rows) climbs over the
# tooth-tip Ø's block and the relief's climbs over the knurl's: each line's
# left-hanging block passes over the lines to its left.
_KNURL_DIA_Y = _DIA_ROW_Y0 + 0.038
_RELIEF_DIA_Y = _KNURL_DIA_Y + 0.019
# Vertical Ø texts climb in a staircase: journal hangs right of its line
# (ending left of the pinion's line); all others hang left so lines to the
# right rise clear of blocks to their left.
SIDE_KEEP: dict[str, tuple[float, float]] = {
    # 7 mm over the journal's row: its block and shoulder stand clear over
    # R.004 MAX's (run 20261130T103659311Z: the two overprinted, their
    # shoulders 0.5 mm apart).
    "OutsideDia": (F_X - 0.0015, _DIA_ROW_Y0 + 0.007),
    "KnurlDia": ((NECK_X + KNURL_END_X) / 2.0, _KNURL_DIA_Y),
    # Placed 3/4 along the relief so its line rises 3 mm left of the thread
    # callout.
    "ReliefDia": ((KNURL_END_X + 3.0 * THREAD_END_X) / 4.0, _RELIEF_DIA_Y),
    # Placed 9 mm in from the chamfer so its left-hanging shoulder clears the
    # relief's line on the left and the thread callout leader on the right.
    "ThreadBlankDia": (CHAMFER_START_X - 0.009, _ABOVE_Y),
    # 1.5 mm left of mid-journal, right of detail B's crop: its one-line run
    # hangs right of the line, short of the pinion's line.
    "JournalDia": ((PINION_REAR_X + REAR_X) / 2.0 - 0.0015, _DIA_ROW_Y0),
    # Three-line block (~58 mm wide) sits outside left of the pinion's rear
    # witness line (the stud from F to the tip is shorter than it), right of
    # the rear tap's callout and over the overall's text.
    "FaceWidth": (PINION_REAR_X - 0.003 - FACE_WIDTH_BLOCK_HALF_WIDTH, _ROW_Y[3]),
    # The stud chucking's stations run from the faced tip (rule 11): the
    # thread's end and the knurl's front stack outward on rows 0-1 from the
    # tip's witness line, the knurl's reference length (KNURL_LENGTH_KEEP)
    # on row 2 and F on row 4, past it; each starts right of the next one's
    # foot, so no witness line crosses a dimension line.
    "ThreadEndFromTip": ((THREAD_END_X + TIP_X) / 2.0, _ROW_Y[0]),
    "KnurlFromTip": ((KNURL_END_X + TIP_X) / 2.0, _ROW_Y[1]),
    "TipStation": ((F_X + TIP_X) / 2.0, _ROW_Y[4]),
    # The journal, pinion rear face to rear end: controlled, .XX.
    "JournalLength": ((PINION_REAR_X + REAR_X) / 2.0, _ROW_Y[0]),
    # Reference overall (.XX) on the last row, between the rear and
    # pinion-rear witness lines, left of the face width's block;
    # OVERALL_TEXT_* below checks both ends.
    "OverallLength": (REAR_X + 0.043, _ROW_Y[5] + _OVERALL_LIFT),
    # #2425: the rear chamfer's leg, under the rear end (REAR_CHAMFER_FUNCTION).
    "RearChamferSize": (REAR_X + 0.030, _sheet_y(-JOURNAL_DIA / 2.0) - 0.0065),
    # The journal's root at the pinion's rear face (the MHA-PD-15 ring's
    # seat), R.004 MAX: over the journal left of the pinion, right of the
    # journal Ø's text and under the tooth-tip Ø's raised block, its leader
    # down to the corner.
    "JournalCornerRadius": (PINION_REAR_X - 0.016, _sheet_y(JOURNAL_DIA / 2.0) + 0.012),
}


def text_box(name: str, keep: tuple[float, float] | None = None) -> Box:
    """Sheet box of ``name``'s printed text at ``keep`` (SIDE_KEEP's by
    default), from TEXT_EXTENTS."""
    x, y = SIDE_KEEP[name] if keep is None else keep
    left, bottom, right, top = TEXT_EXTENTS[name]
    return Box(x + left, y + bottom, x + right, y + top)


def text_gap(first: Box, second: Box) -> float:
    """The layout audit's signed clearance: the largest separating gap,
    negative when the boxes overlap."""
    return max(
        first.xmin - second.xmax, second.xmin - first.xmax,
        first.ymin - second.ymax, second.ymin - first.ymax,
    )


# No two of the side view's measured texts read as one callout (the audit's
# text-separation, which also covers its text-clearance), and each leader
# shoulder over the journal stands a text height off the next (run
# 20261130T103659311Z: the tip Ø's and R.004 MAX's ran 0.5 mm apart).
for _first, _second in itertools.combinations(TEXT_EXTENTS, 2):
    if text_gap(text_box(_first), text_box(_second)) < TEXT_SEPARATION:
        raise AssertionError(f"{_first}'s text reads as one callout with {_second}'s")
if (
    SIDE_KEEP["OutsideDia"][1] - SHOULDER_DROP["OutsideDia"]
    - (SIDE_KEEP["JournalCornerRadius"][1] - SHOULDER_DROP["JournalCornerRadius"])
) < TEXT_SEPARATION:
    raise AssertionError("the tooth-tip Ø's and the journal root's shoulders run together")
if text_box("ReliefDia").ymax > 0.2667 - 0.003:
    raise AssertionError("the relief Ø's callout runs into the top border")
KNURL_BLOCK = text_box("KnurlDia")
# Callouts over the vertical Ø texts (a below-callout there would sit on
# the Ø's own line unless it starts a space off it, as the journal's rear
# chamfer row does), each one line.  Every kept tight band prints its
# matched-fit route at its callout (delegated ruling 2026-11-07 (Main) F5):
# the tooth tips link the gear data block, which names the mesh mate and its
# backlash acceptance; the thread relief's is a plain clearance.
GEAR_DATA_LINK = "SEE GEAR DATA"
DIMENSION_CALLOUTS_ABOVE = {
    "JournalDia": JOURNAL_FIT_LINK,
    "OutsideDia": GEAR_DATA_LINK,
    "ReliefDia": f"CLEARS THUMBNUT {THUMBNUT_NUMBER}",
}
if any("\n" in text for text in DIMENSION_CALLOUTS_ABOVE.values()):
    raise AssertionError("an above-callout with a line break does not print")
# Face width names the disc cluster stack.
# #2425: rear .015 X 45° chamfer prints as its own JournalProfile sketch
# dimension under the rear end (" X 45°" suffix, pilot-corner clearance below;
# a native chamfer dimension on the toothed side view crashed SolidWorks).
# Centred 30 mm right of the rear end between REAR_X and the journal Ø arrow.
REAR_CHAMFER_SUFFIX = " X 45\u00b0"
REAR_CHAMFER_FUNCTION = f"CLEARS {_config.parts('pd-transgear-knob-cup')['number']}"
REAR_CHAMFER_BLOCK_HALF_WIDTH = (
    len(REAR_CHAMFER_FUNCTION) * ABOVE_CALLOUT_CHAR_WIDTH / 2.0
)
DIMENSION_CALLOUTS_BELOW = {
    "FaceWidth": FACE_WIDTH_CALLOUT,
    "RearChamferSize": REAR_CHAMFER_FUNCTION,
}
# The knurl's below-callout is authored on the part
# (build_pd_transgear_knob_shaft._knurl_dia_reference) and only read back
# here: text set from a drawing writes through to the part (fleet issue
# #1942).
PART_DIMENSION_CALLOUTS = {"KnurlDia": KNURL_CALLOUT}
if set(PART_DIMENSION_CALLOUTS) & (
    set(DIMENSION_CALLOUTS_ABOVE) | set(DIMENSION_CALLOUTS_BELOW)
):
    raise AssertionError("the sheet writes a callout the part authors")
# Suffixes: the thread end links note 3, and single limits print MAX/MIN as
# suffixes because SolidWorks native limits print lowercase.  Note 2 is
# linked from the knurl's reference length alone (KNURL_LENGTH_TEXT).
DIMENSION_SUFFIXES = {
    "RearChamferSize": REAR_CHAMFER_SUFFIX,
    "ThreadEndFromTip": f" {THREAD_LINK}",
    "FrontCornerRadius": SINGLE_MAX_SUFFIX,
    "JournalCornerRadius": SINGLE_MAX_SUFFIX,
    "RootDia": SINGLE_MIN_SUFFIX,
}
# The knurled band's length, neck step to knurl front: a pure reference (the
# neck width and the knurl front's station control it), dimensioned on the
# side view between the band's two crest circles, parenthesized, at the
# stud stations' places, and the one dimension note 2 is linked from
# (machinist review of farm 20261208T171618198Z: note 2 named a length no
# dimension printed).  Its line runs under the band on row 2, its text
# right of the knurl front's witness line, under the knurl front's row,
# short of the tip's witness line; the thread end's witness line stops at
# row 0, over it.
KNURL_LENGTH_PREFIX = "("
KNURL_LENGTH_SUFFIX = f") {KNURL_LENGTH_LINK}"
KNURL_LENGTH_TEXT = (
    f"{KNURL_LENGTH_PREFIX}{inch_text(KNURL_LENGTH, DRAWING_REFERENCE_PRECISION)}"
    f"{KNURL_LENGTH_SUFFIX}"
)
# ~2.3 mm a character at the side view's 3.57 mm text (".560 SEE NOTE 3"
# measured 34.6 mm on the run 20261208T171618198Z sheet).
SIDE_CHAR_WIDTH = 0.0024
KNURL_LENGTH_HALF_WIDTH = len(KNURL_LENGTH_TEXT) * SIDE_CHAR_WIDTH / 2.0
KNURL_LENGTH_KEEP = (KNURL_END_X + 0.004 + KNURL_LENGTH_HALF_WIDTH, _ROW_Y[2])
if KNURL_LENGTH_KEEP[0] + KNURL_LENGTH_HALF_WIDTH > TIP_X - 0.004:
    raise AssertionError("the knurl length's text runs into the tip's witness line")
if not (
    SIDE_KEEP["KnurlFromTip"][1] > KNURL_LENGTH_KEEP[1] > SIDE_KEEP["TipStation"][1]
):
    raise AssertionError("the knurl length's row is not between the knurl front's and F's")
# Overall prints .XX REF (journal length is the controlled dimension).
# Text (~2.75 mm/char) clears both REAR_X and the face-width witness line.
OVERALL_TEXT_CHARS = len(f"({inch_text(REAR_END_Z - TIP_Z, 2)})")
_OVERALL_HALF = OVERALL_TEXT_CHARS * 0.00275 / 2.0
OVERALL_TEXT_LEFT = SIDE_KEEP["OverallLength"][0] - _OVERALL_HALF
OVERALL_TEXT_RIGHT = SIDE_KEEP["OverallLength"][0] + _OVERALL_HALF
if OVERALL_TEXT_RIGHT > PINION_REAR_X - 0.005:
    raise AssertionError("the overall's text runs into the face width's witness line")
if OVERALL_TEXT_LEFT < REAR_X + 0.005:
    raise AssertionError("the overall's text runs over the rear witness line")
# Reference sizes (parenthesized): the overall (the journal's length
# controls the rear end), the journal's Ø (made to fit the bush's reamed
# bore, note 1) and the thread blank the 1/4-20 UNC-2A class governs.  Name
# -> diameter glyph.  The knurl's Ø prints its parentheses from the part
# (KNURL_DIA_TEXT_PREFIX/SUFFIX), with its callout.
REFERENCE_DIMENSIONS = {
    "OverallLength": False,
    "JournalDia": True,
    "ThreadBlankDia": True,
}

# Thread callout lands where thread blank meets tip chamfer, positioned so
# its right end stops 0.5 mm left of the pick and the leader drops plumb
# without crossing its second line.
THREAD_PICK = (CHAMFER_START_X, SIDE_CENTER[1] + 0.002)
THREAD_NOTE_XY = (THREAD_PICK[0] - 0.0397, _ABOVE_Y + 0.020)
# Tip chamfer callout sits under the tip, wrapped to two lines so it clears
# the tooth-space note's leader to the right.
TIP_CHAMFER_NOTE = TIP_CHAMFER_CALLOUT.replace(" TO ", "\nTO ")
CHAMFER_PICK = (CHAMFER_START_X, SIDE_CENTER[1] - 0.002)
CHAMFER_NOTE_XY = (TIP_X + 0.004, SIDE_CENTER[1] - HALF_OD - 0.002)
# Journal finish sits under the journal's right half (clear of the rear
# chamfer dimension left, journal Ø arrow, and pinion). Attaches to the
# journal's cylindrical model FACE on the referenced part rather than a
# hit-tested silhouette, which can re-resolve onto another face (#2425).
JOURNAL_FINISH_PICK = (REAR_X + 0.083, _sheet_y(-JOURNAL_DIA / 2.0))
JOURNAL_FINISH_SYMBOL = (REAR_X + 0.088, JOURNAL_FINISH_PICK[1] - 0.0135)
# A point on the journal's face for the turning axis.
CENTERLINE_PICK = ((PINION_REAR_X + REAR_X) / 2.0, SIDE_CENTER[1] + 0.003)
# Lower-left GEAR DATA block under the journal length row; width (~0.68 x
# char height) ends left of the rear witness line REAR_X.
GEAR_DATA_XY = (0.016, 0.118)
GEAR_DATA_CHAR_HEIGHT = 0.0022
NOTE_CHAR_WIDTH_PER_HEIGHT = 0.68
NOTE_LINE_PITCH_PER_HEIGHT = 1.24
GEAR_DATA_RIGHT = GEAR_DATA_XY[0] + max(
    map(len, GEAR_DATA_NOTE.splitlines())
) * NOTE_CHAR_WIDTH_PER_HEIGHT * GEAR_DATA_CHAR_HEIGHT
if GEAR_DATA_RIGHT > REAR_X - 0.003:
    raise AssertionError("the GEAR DATA block runs under the rear witness line")
# The numbered notes in the open field right of the overall's tip witness
# line (289.7) at the gear data's height: their top under the tooth-space
# note (bottom ~0.106), their bottom over the title block (top ~0.0663),
# their right end inside the border (0.4191 - 0.0127).
NOTES_XY = (0.300, 0.100)
TITLE_BLOCK_TOP = 0.0663
NOTES_CHAR_HEIGHT = GEAR_DATA_CHAR_HEIGHT
# Datum A attaches to the journal's upper silhouette in the side view
# (unambiguous vs the tooth-root circle on the rear view), between Detail B
# and the journal Ø line.
DATUM_A_PICK = (REAR_X + 0.041, _sheet_y(JOURNAL_DIA / 2.0))
DATUM_A_SYMBOL = (DATUM_A_PICK[0], DATUM_A_PICK[1] + 0.011)
# Rear #2-56 tap native callout: placed right of REAR_X under the journal
# length and above overall length (and right of GEAR DATA) so its leader
# lands cleanly without striking the text and stays inside the left border.
REAR_TAP_CALLOUT_XY = (REAR_X + 0.0295, 0.110)
REAR_TAP_CALLOUT_HALF_WIDTH = 0.0235
REAR_TAP_CALLOUT_HALF_HEIGHT = 0.0073
REAR_TAP_CALLOUT_PRECISION = {
    "hw-tapdrldia": REAR_TAP_DRILL_DIA_PLACES,
    "hw-threaddepth": REAR_TAP_DEPTH_PLACES,
    "hw-tapdrldepth": REAR_TAP_DEPTH_PLACES,
}
REAR_TAP_CALLOUT_BELOW = (
    f"FOR {_config.parts('pd-vn-transgear-knob-cup-screw')['number']}"
)
# SolidWorks pins its own "#2-56 Tapped Hole" note beside a tap's native
# callout; the callout already states the thread.
TAPPED_HOLE_NOTE = "Tapped Hole"
# Edge-break exception sits above the front end view (mirrored: sheet angle
# = 180° - model angle), leader landing on tooth 5's tip (sheet 60°) under
# the isometric. Protects the fine tooth from the title block's .010 break.
TOOTH_EDGE_NOTE = "NO EDGE BREAK ON TEETH"
TOOTH_EDGE_TOOTH = 5
TOOTH_EDGE_NOTE_XY = (0.345, 0.200)

# --- Detail B: the front neck at 10:1 -----------------------------------------
# Cropped 10:1 *Right model view (native detail views failed to import model
# dimensions) separating the .030 neck's Ø, width and corner R.
DETAIL_SCALE = (10, 1)
_DS = DETAIL_SCALE[0] / DETAIL_SCALE[1]
DETAIL_LETTER = "B"  # A is the journal datum.
DETAIL_LABEL_TEXT = f"DETAIL {DETAIL_LETTER}\nSCALE {DETAIL_SCALE[0]} : {DETAIL_SCALE[1]}"
# The fence, model mm (z, y): over the neck, 0.27 above the axis.  Radius
# 3.05 holds both neck floors (the Ø's two arrows land on drawn floor) and
# the Ø's lower arrow tail, the neck step's corners, the axis and F origin
# that FrontReliefDia and FrontReliefWidth reference, the corner arc, and
# the knurl's top just behind the step, where the placement is proved: a
# crop drops a dimension whose reference it cuts away.
DETAIL_FOCUS_MM = (-0.42, 0.27)
_DETAIL_FOCUS_M = (0.0, DETAIL_FOCUS_MM[1] / 1000.0, DETAIL_FOCUS_MM[0] / 1000.0)
DETAIL_RADIUS_MM = 3.05
DETAIL_CROP_RADIUS = DETAIL_RADIUS_MM * _DS / 1000.0
# Upper left above the rear view and the journal, left of the knurl Ø's
# left-hanging block (KNURL_BLOCK, checked below) and under the top
# border with the neck Ø's text over the crop.
DETAIL_CENTER = (0.080, 0.225)
CROP_NO_ERROR = 1  # swCropViewErrors_e.swCropViewErrors_NoError
# The focus, and the knurl landing that proves the view's scale and handing,
# must land within 0.1 mm of where this script places them.
DETAIL_POSITION_TOL_M = 1e-4


def _detail_xy(z_mm: float, y_mm: float) -> tuple[float, float]:
    """Sheet point of model (z, y) mm in detail B (model +Z runs left)."""
    return (
        DETAIL_CENTER[0] + (DETAIL_FOCUS_MM[0] - z_mm) * _DS / 1000.0,
        DETAIL_CENTER[1] + (y_mm - DETAIL_FOCUS_MM[1]) * _DS / 1000.0,
    )


_NECK_FLOOR_R = FRONT_RELIEF_DIA / 2.0
_STEP_X = _detail_xy(-FRONT_RELIEF_WIDTH, 0.0)[0]
_CORNER_CENTER = _detail_xy(-FRONT_CORNER_RADIUS, _NECK_FLOOR_R + FRONT_CORNER_RADIUS)
_F_DETAIL_X = _detail_xy(0.0, 0.0)[0]
_DETAIL_TOP = DETAIL_CENTER[1] + DETAIL_CROP_RADIUS
_DETAIL_BOTTOM = DETAIL_CENTER[1] - DETAIL_CROP_RADIUS
# Detail B's placement is proved on the knurl's top just behind the neck
# step, inside the crop.
KNURL_LANDING_Z_MM = -0.85
KNURL_LANDING = _detail_xy(KNURL_LANDING_Z_MM, KNURL_DIA / 2.0)
# Estimated character width (m) for Detail B dimension text clearance checks.
DETAIL_CHAR_WIDTH = 0.0026
# The neck width prints its value alone (note 2 is the knurl length's).
_WIDTH_HALF = len(inch_text(FRONT_RELIEF_WIDTH, 3)) * DETAIL_CHAR_WIDTH / 2.0
DETAIL_KEEP: dict[str, tuple[float, float]] = {
    # Rises 0.20 from F, its one-line text over the crop.
    "FrontReliefDia": (_detail_xy(-0.20, 0.0)[0], _DETAIL_TOP + 0.0045),
    # Below the crop, its text ending 5 mm left of F's witness line, over
    # the rear view.
    "FrontReliefWidth": (_F_DETAIL_X - 0.005 - _WIDTH_HALF, _DETAIL_BOTTOM - 0.0060),
    # Left of the crop, leader entering the corner's quadrant from below
    # level; text ends 2 mm clear of the crop circle.
    "FrontCornerRadius": (_CORNER_CENTER[0] - 0.0385, _CORNER_CENTER[1] - 0.006),
}
_WIDTH_X, _WIDTH_Y = DETAIL_KEEP["FrontReliefWidth"]
DETAIL_TEXT_WIDTH_BOX = (
    _WIDTH_X - _WIDTH_HALF, _WIDTH_Y - 0.0028, _WIDTH_X + _WIDTH_HALF, _WIDTH_Y + 0.0015
)
_left, _line, _right, _top = DETAIL_TEXT_WIDTH_BOX
if _right > _F_DETAIL_X - 0.003:
    raise AssertionError("the neck width's text runs into F's witness line")
if math.dist((_right, _top), DETAIL_CENTER) < DETAIL_CROP_RADIUS + 0.003:
    raise AssertionError("the neck width's text runs into detail B's crop")
if _line < END_CENTER[1] + HALF_OD + 0.005:
    raise AssertionError("the neck width's line runs into the rear view")
if _left < 0.0127 + 0.005:
    raise AssertionError("the neck width's text runs past the border")
if DETAIL_CENTER[0] + DETAIL_CROP_RADIUS + 0.002 > KNURL_BLOCK.xmin:
    raise AssertionError("detail B's crop runs under the knurl Ø's block")
# Top-left anchors. The label sits left of the crop, under the corner R's
# text.
DETAIL_LABEL_XY = (0.016, _CORNER_CENTER[1] - 0.014)
# Detail-B mark letter sits under the pinion, right of the face-width rear
# witness line and clear of the tooth-tip Ø lower arrow and mark circle.
PARENT_LETTER_XY = (PINION_REAR_X + 0.007, SIDE_CENTER[1] - HALF_OD - 0.0025)

# Lower right: the gauge gap is TOOTH_SPACE_GAP_INDEX pitches round from
# the first, so its landing sits low right of the front view and the note's
# leader climbs to it from below.
TOOTH_SPACE_GAP_INDEX = 9
TOOTHSPACE_NOTE_XY = (0.330, 0.115)

# --- VIEW C: the gear end, enlarged 4:1 ---------------------------------------
# Removed *Back view in the lower-left field (under the overall length, left
# of the title block), named by a viewing arrow on the side view (rule 9).
# Carries the native two-tooth span and root-envelope dimensions at 4:1 so
# they stay clear of the bores and overall text.
ENLARGED_SCALE = (4, 1)
_ES = ENLARGED_SCALE[0] / ENLARGED_SCALE[1]
ENLARGED_CENTER = (0.160, 0.036)
ENLARGED_HALF_OD = OUTSIDE_DIA * _ES / 2000.0
ENLARGED_LETTER = "C"  # A is the journal datum, B the neck detail.
ENLARGED_LABEL_TEXT = (
    f"VIEW {ENLARGED_LETTER}\nSCALE {ENLARGED_SCALE[0]} : {ENLARGED_SCALE[1]}"
)
# Top-left anchor: left of the view, over the root's text, under the
# numbered notes (bottom ~0.056) and the (70.74) row.
ENLARGED_LABEL_XY = (0.060, 0.052)
# VIEW C's viewing arrow on the side view: a letter note whose straight
# leader points -X, square onto the stud's tip face 0.8 mm over the axis
# (clear of the turning axis's centreline),
# its tip just right of the face, the letter right of it in the open field
# short of the front end view's teeth (from ~321 mm), level with the tip
# (draw_fr_top_frame's VIEW G arrow, turned end for end).
VIEW_ARROW_FACE_RADIUS_MM = 0.8
VIEW_ARROW_TIP_GAP = 0.0035
VIEW_ARROW_LENGTH = 0.013
VIEW_LETTER_HEIGHT = 0.005


def _enlarged_sheet_angle(model_deg: float) -> float:
    """Sheet angle (rad) of a model direction in a *Back view (mirrored x)."""
    return math.pi - math.radians(model_deg)


# Root envelope text sits along sheet 192° (10 mm left of the teeth, under
# the VIEW C label); its leader runs from the text's right shoulder along
# the sheet 216° gap bisector onto a gap floor.
ROOT_LEADER_SHEET_RAD = _enlarged_sheet_angle(GAP_AZIMUTH_DEG + 14 * 360.0 / TEETH)
_ROOT_TEXT_OUT = 0.0565
# Root leader shoulder offset from the root text anchor.
ROOT_SHOULDER_FROM_TEXT = (0.0350, -0.00305)
ENLARGED_KEEP: dict[str, tuple[float, float]] = {
    "RootDia": (
        ENLARGED_CENTER[0] + _ROOT_TEXT_OUT * math.cos(ROOT_LEADER_SHEET_RAD),
        ENLARGED_CENTER[1] + _ROOT_TEXT_OUT * math.sin(ROOT_LEADER_SHEET_RAD),
    ),
}


def _activate_view(adapter: Any, view: Any, *, label: str) -> str:
    """Make ``view`` the active view (sketch entities and notes land in it)."""
    name = view_name(adapter, view)
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(name):
        raise RuntimeError(f"failed to activate the {label} {name!r}")
    adapter.currentModel.ClearSelection2(True)
    return name


def _sketch_circle(
    adapter: Any,
    view: Any,
    center: tuple[float, float],
    radius: float,
    *,
    label: str,
    add_to_db: bool = False,
) -> Any:
    """Sketch a circle in the ACTIVE ``view``'s own sketch from sheet points.

    The sheet points go through the view sketch's ModelToSketchTransform.
    Without ``add_to_db`` the circle is left SELECTED, which Crop2 consumes.
    """
    sketch = _early_bound(_early_bound(view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (center, (center[0] + radius, center[1])):
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = add_to_db
    try:
        circle = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if circle is None:
        raise RuntimeError(f"failed to sketch the {label} circle")
    return circle


def _moved_model_view(
    adapter: Any,
    orientation: str,
    center: tuple[float, float],
    scale: tuple[int, int],
    focus_m: tuple[float, float, float],
    proof: tuple[tuple[float, float, float], tuple[float, float], str],
    *,
    label: str,
) -> Any:
    """A model view at ``scale`` moved so ``focus_m`` lands on ``center``.

    ``proof`` (a model point, the sheet point it must land on, its label) is
    projected too, so a view at another scale or handing than the script's
    sheet mapping assumes raises."""
    draw = adapter.currentModel
    view = _early_bound(
        place_view(adapter, str(SOURCE), orientation, *center, scale=scale), "IView"
    )
    ratio = tuple(float(value) for value in view.ScaleRatio)
    if ratio != tuple(float(value) for value in scale):
        raise RuntimeError(f"{label} scale {ratio!r}, expected {scale!r}")
    found = model_point_in_view(adapter, view, focus_m, label=f"{label} focus")
    position = tuple(float(value) for value in view.Position)
    target = [position[axis] + center[axis] - found[axis] for axis in range(2)]
    if not view.SetViewPosition(double_array(target), False):
        raise RuntimeError(f"failed to move the {label} onto its sheet position")
    draw.EditRebuild3()
    for point, expected, point_label in ((focus_m, center, f"{label} focus"), proof):
        found = model_point_in_view(adapter, view, point, label=point_label)
        if math.dist(found, expected) > DETAIL_POSITION_TOL_M:
            raise RuntimeError(f"{point_label} sits at {found!r}, not {expected!r}")
    return view


def _placed_detail_view(adapter: Any) -> Any:
    """Detail B, uncropped: a 10:1 *Right model view whose fence focus lands
    on DETAIL_CENTER, proved by the knurl landing (_detail_xy's mapping)."""
    landing_m = (0.0, KNURL_DIA / 2000.0, KNURL_LANDING_Z_MM / 1000.0)
    return _moved_model_view(
        adapter, "*Right", DETAIL_CENTER, DETAIL_SCALE, _DETAIL_FOCUS_M,
        (landing_m, KNURL_LANDING, "knurl landing"),
        label="neck detail",
    )


def _placed_enlarged_view(adapter: Any) -> Any:
    """The 4:1 *Back view whose axis at F lands on ENLARGED_CENTER, proved by
    the tip of tooth 0 (model +X): the mirrored view prints it left of the
    axis, ENLARGED_HALF_OD out, the mapping ENLARGED_KEEP assumes."""
    tip_m = (OUTSIDE_DIA / 2000.0, 0.0, 0.0)
    tip_xy = (ENLARGED_CENTER[0] - ENLARGED_HALF_OD, ENLARGED_CENTER[1])
    return _moved_model_view(
        adapter, "*Back", ENLARGED_CENTER, ENLARGED_SCALE, (0.0, 0.0, 0.0),
        (tip_m, tip_xy, "enlarged tooth tip"),
        label="enlarged gear end",
    )


def _crop_detail_view(adapter: Any, view: Any) -> None:
    """Crop detail B to its fence circle round DETAIL_CENTER.

    Sketch the circle in the active view's own sketch and Crop2 while it is
    still selected, with the circle as the outline.  Crop status,
    IsCropped, the outline and its style are read back and raise.
    """
    draw = adapter.currentModel
    view = _early_bound(view, "IView")
    uncropped = tuple(float(value) for value in view.GetOutline())
    name = _activate_view(adapter, view, label="neck detail")
    _sketch_circle(
        adapter, view, DETAIL_CENTER, DETAIL_CROP_RADIUS, label="neck-detail crop"
    )
    status = int(view.Crop2(False, False, 1))
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    view.UpdateViewDisplayGeometry()
    cropped = bool(view.IsCropped())
    outline = tuple(float(value) for value in view.GetOutline())
    _telemetry.info(
        f"knob-shaft: neck detail {name!r}, Crop2 status {status}, IsCropped "
        f"{cropped}, outline {tuple(round(value * 1000, 1) for value in outline)} mm",
        crop_status=status,
        cropped=cropped,
    )
    if status != CROP_NO_ERROR or not cropped:
        raise RuntimeError(
            f"neck detail is not cropped: Crop2 status {status}, IsCropped {cropped}"
        )
    # Uncropped, the 10:1 view spans the whole 70.7 mm shaft (~707 mm of
    # sheet), the crop 48 mm, so a crop that took at least halves the width.
    if (
        len(outline) != 4
        or len(uncropped) != 4
        or outline[2] - outline[0] > (uncropped[2] - uncropped[0]) / 2.0
    ):
        raise RuntimeError(
            f"neck-detail crop did not take: outline {outline!r}, before {uncropped!r}"
        )
    boundary = (bool(view.CropViewJaggedOutline), bool(view.CropViewNoOutline))
    if boundary != (False, False):
        raise RuntimeError(
            f"neck detail's crop boundary is not its plain circle: jagged, "
            f"no-outline {boundary!r}"
        )


def _view_dimension_names(adapter: Any, view: Any) -> list[str]:
    """The model-dimension names ``view`` holds, sorted."""
    return sorted(
        name
        for name in (
            dimension_name(adapter, _early_bound(annotation, "IAnnotation"))
            for annotation in (_early_bound(view, "IView").GetAnnotations() or ())
        )
        if name
    )


def _dimension_then_crop_detail(adapter: Any, detail: Any) -> list[Any]:
    """Import and curate detail B's dimensions uncropped, then crop it.

    The names are read back before and after the crop as one
    ``neck_detail.crop`` event; any kept dimension missing afterwards raises.
    """
    annotations = curate_view_dimensions(
        adapter,
        detail,
        keep=DETAIL_KEEP,
        view_label="neck detail",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    before = _view_dimension_names(adapter, detail)
    _crop_detail_view(adapter, detail)
    after = _view_dimension_names(adapter, detail)
    lost = sorted(set(DETAIL_KEEP) - set(after))
    _telemetry.event(
        "neck_detail.crop",
        dimensions_before=",".join(before),
        dimensions_after=",".join(after),
        lost=",".join(lost),
    )
    if lost:
        raise RuntimeError(
            f"neck detail lost {lost} to its crop; before {before}, after {after}"
        )
    return annotations


def _mark_detail_on_side(adapter: Any, side: Any) -> None:
    """Circle detail B's fence on the side view in the outline's black."""
    _activate_view(adapter, side, label="side view")
    center = model_point_in_view(adapter, side, _DETAIL_FOCUS_M, label="neck detail mark")
    circle = _sketch_circle(
        adapter,
        side,
        center,
        DETAIL_RADIUS_MM * _S / 1000.0,
        label="neck-detail mark",
        add_to_db=True,
    )
    segment = _early_bound(circle, "ISketchSegment")
    segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
    if int(segment.Color) != 0:
        raise RuntimeError("neck-detail mark circle colour did not persist")
    adapter.currentModel.ClearSelection2(True)
    adapter.currentModel.EditRebuild3()


def _plain_text(text: str) -> str:
    """A note's words with its line breaks and spacing folded to single spaces."""
    return " ".join(str(text).split())


def _label_views(adapter: Any, detail: Any, side: Any, enlarged: Any) -> None:
    """Label detail B beside its crop, letter its mark on the side view and
    label VIEW C: both differ from the sheet's 3:1.

    A note lands in the ACTIVE view, so each view is activated first; a
    note that did not land in its view raises.
    """
    sheet = _early_bound(
        _early_bound(adapter.currentModel, "IDrawingDoc").GetCurrentSheet(), "ISheet"
    )
    if not sheet.SetScale(*SHEET_SCALE, False, False):
        raise RuntimeError("failed to pin sheet scale before labelling the views")
    for view, text, xy, label in (
        (detail, DETAIL_LABEL_TEXT, DETAIL_LABEL_XY, "neck-detail label"),
        (side, DETAIL_LETTER, PARENT_LETTER_XY, "neck-detail letter"),
        (enlarged, ENLARGED_LABEL_TEXT, ENLARGED_LABEL_XY, "enlarged-view label"),
    ):
        _activate_view(adapter, view, label=label)
        if add_note(adapter, text, *xy) is None:
            raise RuntimeError(f"failed to add the {label} note")
        texts = [
            _plain_text(_early_bound(found, "INote").GetText() or "")
            for found in (_early_bound(view, "IView").GetNotes() or ())
        ]
        if texts.count(_plain_text(text)) != 1:
            raise RuntimeError(f"{label} note did not land in its view: {texts!r}")


def _knurl_crest_circles(view: Any) -> tuple[Any, Any]:
    """The knurled band's two visible crest circles (Ø KNURL_DIA): its neck
    step (KNURL_REAR_Z) and its front face (KNURL_FRONT_Z), from one scan of
    the view's edges.  The neck's root circle shares the step's station and
    the relief's the front's, so each pick is by station AND diameter.  The
    station is matched on |z|, as draw_dt_cone_gear_shaft._end_circle does:
    no crest-size circle stands at +|z| (the pinion's teeth are there)."""
    edges = visible_view_entities(view, 1, label="knurl crest edges")
    found: list[Any] = []
    for z_mm, label in ((KNURL_REAR_Z, "knurl neck step"), (KNURL_FRONT_Z, "knurl front face")):
        matches: list[Any] = []
        for raw in edges:
            curve = _early_bound(raw, "IEdge").GetCurve()
            if curve is None:
                continue
            curve = _early_bound(curve, "ICurve")
            if not curve.IsCircle():
                continue
            params = tuple(float(value) for value in curve.CircleParams)
            if abs(abs(params[2]) * 1000.0 - abs(z_mm)) > 1e-3:
                continue
            if abs(params[6] * 2000.0 - KNURL_DIA) > 1e-3:
                continue
            matches.append(raw)
        if len(matches) != 1:
            raise RuntimeError(
                f"{label}: {len(matches)} crest circles at z {z_mm:g} of "
                f"Ø{KNURL_DIA:g}, expected 1"
            )
        found.append(matches[0])
    return found[0], found[1]


def _add_knurl_length_reference(adapter: Any, side: Any) -> None:
    """The knurled band's length as a parenthesized reference between its two
    crest circles, linked to note 2 (KNURL_LENGTH_TEXT), its value proved
    against the part and its places the stud stations'."""
    label = "knurl length reference"
    rear, front = _knurl_crest_circles(side)
    display = add_edge_dimension(
        adapter,
        side,
        p0=(0.0, 0.0),
        p1=(0.0, 0.0),
        text_xy=KNURL_LENGTH_KEEP,
        label=label,
        orientation="horizontal",
        entities=(rear, front),
    )
    display = _early_bound(display, "IDisplayDimension")
    measured = abs(
        float(_early_bound(display.GetDimension2(0), "IDimension").SystemValue)
    ) * 1000.0
    if abs(measured - KNURL_LENGTH) > 1e-4:
        raise RuntimeError(
            f"{label} measured {measured:.4f} mm, expected {KNURL_LENGTH:.4f}"
        )
    display.SetText(1, KNURL_LENGTH_PREFIX)  # swDimensionTextPrefix
    display.SetText(2, KNURL_LENGTH_SUFFIX)  # swDimensionTextSuffix
    got = (str(display.GetText(1) or ""), str(display.GetText(2) or ""))
    if got != (KNURL_LENGTH_PREFIX, KNURL_LENGTH_SUFFIX):
        raise RuntimeError(f"{label} text did not persist: {got!r}")
    display.SetPrecision3(DRAWING_REFERENCE_PRECISION, -1, -1, -1)
    if int(display.GetPrimaryPrecision2()) != DRAWING_REFERENCE_PRECISION:
        raise RuntimeError(f"{label} precision did not persist")
    rebuild_drawing(adapter, label=label)


def _set_dimension_suffixes(adapter: Any, annotations: list[Any]) -> None:
    """Write each DIMENSION_SUFFIXES dimension's native suffix (after its
    value, on its one line) and read it back; the value stays the model's."""
    remaining = dict(DIMENSION_SUFFIXES)
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        text = remaining.pop(dimension_name(adapter, annotation), None)
        if text is None:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.SetText(2, text)  # swDimensionTextSuffix
        got = str(display.GetText(2) or "")
        if got != text:
            raise RuntimeError(f"dimension suffix {text!r} did not persist: {got!r}")
    if remaining:
        raise RuntimeError(f"dimension suffixes not applied: {sorted(remaining)}")


def _assert_part_callouts(adapter: Any, annotations: list[Any]) -> None:
    """Read back each PART_DIMENSION_CALLOUTS dimension's part-authored
    below-callout and the knurl's reference parentheses; the sheet never
    writes them (fleet issue #1942)."""
    remaining = dict(PART_DIMENSION_CALLOUTS)
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        text = remaining.pop(name, None)
        if text is None:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        got = str(display.GetText(4) or "").replace("\r\n", "\n")
        if got != text:
            raise RuntimeError(f"{name}: the part's callout {text!r} imported as {got!r}")
        form = (str(display.GetText(1) or ""), str(display.GetText(2) or ""))
        if name == "KnurlDia" and form != (KNURL_DIA_TEXT_PREFIX, KNURL_DIA_TEXT_SUFFIX):
            raise RuntimeError(f"KnurlDia: the part's reference form imported as {form!r}")
    if remaining:
        raise RuntimeError(f"part callouts not on the sheet: {sorted(remaining)}")


def _add_tooth_edge_note(adapter: Any, front: Any) -> None:
    """Leader the edge-break note to a tooth tip in the front end view
    (TOOTH_EDGE_NOTE_XY)."""
    tip_r = OUTSIDE_DIA / 2000.0
    tooth = TOOTH_EDGE_TOOTH * 2.0 * math.pi / TEETH
    tooth_tip = model_point_in_view(
        adapter,
        front,
        (tip_r * math.cos(tooth), tip_r * math.sin(tooth), 0.0),
        label="tooth-edge note landing",
    )
    add_attached_note(
        adapter,
        front,
        text=TOOTH_EDGE_NOTE,
        entity_xy=tooth_tip,
        note_xy=TOOTH_EDGE_NOTE_XY,
        label="MHA-PD-08 tooth edge note",
    )


def _add_view_arrow(adapter: Any, side: Any) -> None:
    """VIEW C's lettered viewing arrow on the side view, square onto the stud
    tip face (draw_fr_top_frame._add_view_arrow, pointing -X)."""
    face = model_point_in_view(
        adapter,
        side,
        (0.0, VIEW_ARROW_FACE_RADIUS_MM / 1000.0, TIP_Z / 1000.0),
        label="view C arrow tip face",
    )
    tip_xy = (face[0] + VIEW_ARROW_TIP_GAP, face[1])
    text_xy = (tip_xy[0] + VIEW_ARROW_LENGTH, tip_xy[1] + VIEW_LETTER_HEIGHT / 2.0)
    label = f"view {ENLARGED_LETTER} viewing arrow"
    note = add_leader_note(
        adapter, ENLARGED_LETTER, text_xy=text_xy, attach_xy=tip_xy, view=side, label=label,
    )
    square_view_arrow(
        adapter, note, text_xy=text_xy, tip_xy=tip_xy, axis=1, label=label,
        letter_height=VIEW_LETTER_HEIGHT,
    )


def _add_sheet_note(
    adapter: Any, text: str, xy: tuple[float, float], *, char_height: float, label: str
) -> None:
    """A sheet note at ``xy`` (top-left) at ``char_height``; its last line is
    read back, so a note that lost its own text raises."""
    note = add_note(adapter, text, *xy)
    if note is None:
        raise RuntimeError(f"failed to add the {label}")
    annotation = _early_bound(_early_bound(note, "INote").GetAnnotation(), "IAnnotation")
    text_format = annotation.GetTextFormat(0)
    if text_format is None:
        raise RuntimeError(f"{label} has no text format")
    text_format.CharHeight = float(char_height)
    if annotation.SetTextFormat(0, False, text_format) is not True:
        raise RuntimeError(f"failed to set the {label} text height")
    got = str(_early_bound(note, "INote").GetText() or "").splitlines()
    if not got or got[-1].strip() != text.splitlines()[-1].strip():
        raise RuntimeError(f"{label} reads back {got!r}")


def _require_saved_rear_tap(model: Any) -> None:
    """Require the saved native rear tap's size, class, blind ends, drill Ø
    and both depths before the callout reads them."""
    feature = _early_bound(model, "IPartDoc").FeatureByName("RearTap")
    if feature is None:
        raise RuntimeError("saved knob shaft has no native RearTap")
    feature = _early_bound(feature, "IFeature")
    if str(feature.GetTypeName2()) != "HoleWzd":
        raise RuntimeError("saved knob shaft RearTap is not a native Hole Wizard tap")
    definition = feature.GetDefinition()
    if definition is None:
        raise RuntimeError("saved knob shaft RearTap has no hole definition")
    definition = _early_bound(definition, "IWizardHoleFeatureData2")
    if str(definition.FastenerSize).strip() != REAR_TAP_SPEC.size:
        raise RuntimeError("saved knob shaft RearTap has the wrong thread size")
    _verify_tap_metadata(definition, REAR_TAP_SPEC, "saved knob shaft RearTap")
    for member, expected, what in (
        ("TapDrillDiameter", REAR_TAP_DRILL_DIA, "tap drill"),
        ("TapDrillDepth", REAR_TAP_DRILL_DEPTH, "tap drill depth"),
        ("ThreadDepth", REAR_TAP_FULL_THREAD_MIN, "thread depth"),
    ):
        value = float(getattr(definition, member)) * 1000.0
        if not math.isfinite(value) or abs(value - expected) > DIAMETER_TOLERANCE_MM:
            raise RuntimeError(
                f"saved knob shaft rear tap {what} {value:.3f} != {expected:.3f} mm"
            )


def _print_full_thread_as_min(callout: Any) -> None:
    """The full thread's depth prints as a MIN (rule 12; the spec's
    REAR_TAP_FULL_THREAD_MIN): callout variables own their presentation,
    apart from the source dimension (draw_sm_summing_lever's bracket tap)."""
    from win32com.client.dynamic import Dispatch as dynamic_dispatch

    for raw in callout.GetHoleCalloutVariables() or ():
        # Concrete callout interfaces alias the generic metadata DISPIDs.
        variable = dynamic_dispatch(raw._oleobj_)
        if str(variable.VariableName) != "hw-threaddepth":
            continue
        variable.ToleranceType = 5  # swTolType_e.swTolMIN
        if int(variable.ToleranceType) != 5:
            raise RuntimeError("knob shaft rear tap full thread did not persist as MIN")
        return
    raise RuntimeError("knob shaft rear tap callout has no hw-threaddepth variable")


def _add_rear_tap_callout(adapter: Any, end: Any) -> None:
    """The rear #2-56 tap, natively called out on the rear view: the title
    block's THREADS row owns the 2B class (rule 2), the full thread prints as
    a MIN and the deeper drill at .XX, and the screw it takes prints under
    the native rows."""
    callout = add_native_hole_callout(
        adapter,
        end,
        edge=visible_circle_edge(adapter, end, REAR_TAP_DRILL_DIA),
        callout_xy=REAR_TAP_CALLOUT_XY,
        label=f"knob shaft rear {REAR_TAP_SPEC.size} blind tap",
    )
    omit_title_block_thread_class(callout, label="knob shaft rear tap")
    set_hole_callout_precision(
        callout, REAR_TAP_CALLOUT_PRECISION, label="knob shaft rear tap depths"
    )
    _print_full_thread_as_min(callout)
    set_hole_callout_below(
        callout, REAR_TAP_CALLOUT_BELOW, label="knob shaft rear tap"
    )
    rebuild_drawing(adapter, label="knob shaft rear tap callout")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open transgear-knob-shaft source", adapter.open_model(str(SOURCE)))
    _require_saved_rear_tap(adapter.currentModel)
    source_properties = read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            TOOTH_SPACE_CALLOUT_PROPERTY,
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            TOOTH_SPACE_CALLOUT_PROPERTY,
        ),
    )
    require_source_control(
        source_properties[TOOTH_SPACE_CALLOUT_PROPERTY], TOOTH_SPACE_CALLOUT,
        label="knob shaft toothspace grade",
    )
    drawing_model, _sheet = new_project_drawing(
        adapter, property_view=PART_STEM, scale=SHEET_SCALE, layout=SPEC.layout,
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Transgear Knob Shaft Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: (
                f"transgear knob shaft; steel; {TEETH}T {DIAMETRAL_PITCH:g}DP "
                f"PA{PRESSURE_ANGLE_DEG:g}; finite stock #{CUTTER_NUMBER}; 1/4-20 stud; "
                "knurled press band"
            ),
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    side = place_view(adapter, str(SOURCE), "*Right", *SIDE_CENTER, scale=VIEW_SCALE)
    end = place_view(adapter, str(SOURCE), "*Front", *END_CENTER, scale=VIEW_SCALE)
    front = place_view(adapter, str(SOURCE), "*Back", *FRONT_CENTER, scale=VIEW_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    for view in (side, end, front, iso):
        set_hidden_lines_removed(adapter, view)

    # Place and dimension Detail B first (uncropped, then cropped): its three
    # dimensions share StudProfile with the side view, and SolidWorks skips
    # dimensions already on the sheet on subsequent imports.
    detail = _placed_detail_view(adapter)
    set_hidden_lines_removed(adapter, detail)
    detail_annotations = _dimension_then_crop_detail(adapter, detail)
    # The 4:1 view from the tip shows the hidden span and root sketches, in
    # it alone (curate_view_dimensions shows each per view), and takes their
    # two dimensions; no other view's keep names them.
    enlarged = _placed_enlarged_view(adapter)
    set_hidden_lines_removed(adapter, enlarged)
    enlarged_annotations = curate_view_dimensions(
        adapter,
        enlarged,
        keep=ENLARGED_KEEP,
        view_label="enlarged gear end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    side_annotations = curate_view_dimensions(
        adapter,
        side,
        keep=SIDE_KEEP,
        view_label="side",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*side_annotations, *detail_annotations, *enlarged_annotations]
    set_dimension_callouts(
        adapter, annotations, DIMENSION_CALLOUTS_ABOVE, location="above"
    )
    set_dimension_callouts(
        adapter, annotations, DIMENSION_CALLOUTS_BELOW, location="below"
    )
    _set_dimension_suffixes(adapter, annotations)
    _assert_part_callouts(adapter, annotations)
    for annotation in annotations:
        name = dimension_name(adapter, _early_bound(annotation, "IAnnotation"))
        if name in REFERENCE_DIMENSIONS:
            set_reference_dimension(
                adapter, annotation, label=f"knob shaft {name} reference",
                diameter=REFERENCE_DIMENSIONS[name],
            )
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them.
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)

    _add_knurl_length_reference(adapter, side)

    add_view_centerline(
        adapter, side, face_xy=CENTERLINE_PICK, label="MHA-PD-08 turning axis"
    )
    add_attached_note(
        adapter,
        side,
        text=THREAD_CALLOUT,
        entity_xy=THREAD_PICK,
        note_xy=THREAD_NOTE_XY,
        label="MHA-PD-08 stud thread callout",
    )
    add_attached_note(
        adapter,
        side,
        text=TIP_CHAMFER_NOTE,
        entity_xy=CHAMFER_PICK,
        note_xy=CHAMFER_NOTE_XY,
        label="MHA-PD-08 tip chamfer callout",
    )

    # Journal is the one running surface, authored on the part and read back
    # here (rule 6).
    part_model = _early_bound(
        _early_bound(side, "IView").ReferencedDocument, "IModelDoc2"
    )
    journal_finish = surface_finish_by_key(SURFACE_FINISHES, "journal")
    add_surface_finish(
        adapter,
        side,
        entity=resolve_faces(part_model, {journal_finish.key: journal_finish.face})[
            journal_finish.key
        ],
        symbol_xy=JOURNAL_FINISH_SYMBOL,
        control=journal_finish,
        label="journal finish",
        entity_type="FACE",
        leader_attach_xy=JOURNAL_FINISH_PICK,
        char_height=0.0025,
    )
    # The saved source owns datum semantics. The drawing attaches that same
    # source declaration to the actual journal entity.
    journal_datum = PART_DATUMS[0]
    add_datum_feature(
        adapter,
        side,
        edge_xy=DATUM_A_PICK,
        entity_type="SILHOUETTE",
        symbol_xy=DATUM_A_SYMBOL,
        datum=journal_datum.letter,
        label="knob running journal datum",
    )
    _add_rear_tap_callout(adapter, end)
    add_toothspace_callout(
        adapter, front, profile=STOCK_PROFILE,
        actual_pin_diameter_mm=TOOTH_SPACE_GAUGE_PIN_DIA_MM,
        rotate_rad=math.pi / TEETH + TOOTH_SPACE_GAP_INDEX * 2.0 * math.pi / TEETH,
        axial_station_mm=0.0,
        property_name=TOOTH_SPACE_CALLOUT_PROPERTY,
        note_xy=TOOTHSPACE_NOTE_XY,
    )
    _add_tooth_edge_note(adapter, front)
    _add_view_arrow(adapter, side)
    # The mark and the labels go on once every pick is done, so no
    # coordinate pick in the side view meets the mark circle.
    _mark_detail_on_side(adapter, side)
    _label_views(adapter, detail, side, enlarged)
    # The GEAR DATA block, its matched-fit backlash acceptance as the last row.
    _add_sheet_note(
        adapter,
        GEAR_DATA_NOTE,
        GEAR_DATA_XY,
        char_height=GEAR_DATA_CHAR_HEIGHT,
        label="gear data block",
    )
    _add_sheet_note(
        adapter, NOTES, NOTES_XY, char_height=NOTES_CHAR_HEIGHT, label="numbered notes"
    )
    removed_tap_labels = remove_notes_matching(adapter, TAPPED_HOLE_NOTE)
    _telemetry.info(f"removed {removed_tap_labels} automatic tapped-hole label(s)")
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Transgear Knob Shaft Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        redundant_note_substrings=(TAPPED_HOLE_NOTE,),
        expected_redundant_notes=0,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

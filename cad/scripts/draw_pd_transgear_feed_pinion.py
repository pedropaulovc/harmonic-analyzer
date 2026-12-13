r"""Create the curated manufacturing drawing for the feed-pinion sleeve (MHA-PD-10).

An end view, a longitudinal section B-B, VIEW D on the rear face, VIEW C
outside in the section's direction, VIEW E on the nose and an isometric at
3:1 (the section takes B: A names the bore datum). The end view looks at the
rear face (*Back), the third-angle left view of the section, whose rear face
stands left (the 2026-10-27 ENFORCE review: a nose view there broke the
projection). It carries the finish, datum A and VIEW C's viewing arrow; VIEW D, named by an arrow on VIEW C, carries the
toothspace inspection callout on a full-depth flank and the root's MIN
across two gap floors; VIEW C carries the cutter's full-depth station and
run-out limit from the floor of the gap facing it; VIEW E, named by an
arrow on the section, carries the D-flat's chord from the axis; the section
carries diameters beside their axial extent, the flat's end wall, the
lengths baselined from the rear face (drawing-guidelines.md rule 11 (turned
parts read like the lathe)) and the step face (the disc hub's seat) square to
the bore, all imported natively from the part with the places, bands and
callout text the part authored (``pd_transgear_feed_pinion_spec``,
``pd_transgear_feed_pinion_callouts``).  The GEAR DATA block is the
drawing's own note: it prints the depth of cut, the two-tooth span as a
reference, and its mesh row cites the MHA-PD-00 step that sets the mesh.  The oil hole is drilled through the seated hub into the bore at
assembly, so the section carries its drill note with its station as REF and
the MHA-PD-00 step that drills it at the station the hub's sheet prints.  Decimal-inch sheet (#290); the model
keeps its millimetre nominals.  Views C, D and E print at the sheet's 3:1, so
no caption restates a scale (rule 9).
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Sequence
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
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
from _drawing_annotation_extent import move_annotation
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision
from _drawing_finish import add_surface_finish
from _drawing_gdt import add_feature_control_frame
from _drawing_leader_notes import add_leader_note
from _drawing_view_arrow import square_view_arrow
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _gear_drawing_entities import visible_circle_edge
from _native_axis_datum import add_native_axis_datum
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
import pd_paper_drive_assembly_steps as assembly_steps
import pd_transgear_feed_pinion_callouts as callouts
from paper_drive_stock_drawing import add_toothspace_callout, require_source_control
from pd_rack_pinion_spec import inch_text
from pd_transgear_disc_hub_spec import (
    OIL_HOLE_DIA,
    OIL_HOLE_NOSE_WALL_TEXT,
    OIL_HOLE_PLACES,
    OIL_HOLE_SLEEVE_Z,
)
from pd_transgear_feed_pinion_spec import (
    BORE_DATUM,
    BORE_DIA,
    BOSS_DIA,
    CUTTER_NUMBER,
    CUTTER_RUNOUT_MAX,
    CUTTER_TOOTH_RANGE,
    DIAMETRAL_PITCH,
    DRAWING_PRECISION_BY_NAME,
    FACE_WIDTH,
    GEOMETRIC_TOLERANCES_IN,
    HUB_NUMBER,
    OUTSIDE_DIA,
    OVERALL_LENGTH,
    PITCH_DIA,
    PRESSURE_ANGLE_DEG,
    RADIAL_SETTING,
    SURFACE_FINISHES,
    TEETH,
    STOCK_PROFILE,
    TOOTHSPACE_GAUGE_DIA_MM,
    TOOTH_SPACE_INSPECTION_END_MM,
    TOOTH_SPACE_INSPECTION_PHASE_RAD,
    TOOTH_SPACE_CALLOUT_PROPERTY,
    TOOTH_EDGE_NOTE,
    WHOLE_DEPTH,
)
import pd_transgear_feed_pinion_spec as _spec
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import limits

# Feature-export declarations (cad/docs/pipeline/features-travelers.md), in
# the model frame: the sleeve's axis +Z, z = 0 the rear face, the step onto
# the boss at z = FACE_WIDTH, the nose at z = OVERALL_LENGTH, the D-flat on
# -Y. The teeth are B-spline flanks no selector names, so the gear data the
# traveler cuts and checks to rides on the tip cylinder. The Ø.043 set-screw
# hole is match-drilled at assembly (MHA-PD-00) and is not declared: no
# traveler op cuts it.
_P = DRAWING_PRECISION_BY_NAME
_PRINT = ("UNIT", "DRAWING_PRECISION_BY_NAME")
_FIT = (_spec.FACE_WIDTH_BAND, -_spec.FACE_WIDTH_BAND)
_NOSE = (_spec.OVERALL_LENGTH_BAND, -_spec.OVERALL_LENGTH_BAND)

part_metadata(
    model_sources=("FACE_WIDTH", "OVERALL_LENGTH", "OUTSIDE_DIA", "BOSS_DIA", "BORE_DIA"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "rear_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("__frame__",)),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
    },
)
requirement(
    "step_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), FACE_WIDTH),),
    requirements=("station", "perpendicularity", "root_radius_max"),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": FACE_WIDTH}, ("FACE_WIDTH",)),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
        "station": (
            limits(FACE_WIDTH, _P["FaceWidth"], _FIT, unit=_spec.UNIT),
            ("FACE_WIDTH", "FACE_WIDTH_BAND", *_PRINT),
        ),
        "station_nominal": (FACE_WIDTH, ("FACE_WIDTH",)),
        "station_from": ("rear_face", ("FACE_WIDTH",)),
        "perpendicularity": (
            _spec.STEP_FACE_PERPENDICULARITY,
            ("STEP_FACE_PERPENDICULARITY",),
        ),
        "perpendicularity_to": ("bore", ("BORE_DATUM",)),
        "root_radius_max": (_spec.BOSS_ROOT_RADIUS_MAX, ("BOSS_ROOT_RADIUS_MAX",)),
    },
    precision={"station": _P["FaceWidth"], "root_radius_max": _P["BossRootRadius"]},
)
requirement(
    "nose_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), OVERALL_LENGTH),),
    requirements=("station",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": OVERALL_LENGTH}, ("OVERALL_LENGTH",)),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
        "station": (
            limits(OVERALL_LENGTH, _P["OverallLength"], _NOSE, unit=_spec.UNIT),
            ("OVERALL_LENGTH", "OVERALL_LENGTH_BAND", *_PRINT),
        ),
        "station_nominal": (OVERALL_LENGTH, ("OVERALL_LENGTH",)),
        "station_from": ("rear_face", ("OVERALL_LENGTH",)),
    },
    precision={"station": _P["OverallLength"]},
)
requirement(
    "tips",
    kind="outside_cylinder",
    faces=(CylinderFace(OUTSIDE_DIA),),
    requirements=(
        "dia", "plunge", "runout_max", "full_depth_min", "cutter_runout_max", "root_dia_min_mm",
    ),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            limits(OUTSIDE_DIA, _P["OutsideDia"], _spec.OUTSIDE_DIA_BAND, unit=_spec.UNIT),
            ("OUTSIDE_DIA", "OUTSIDE_DIA_BAND", *_PRINT),
        ),
        "nominal_dia": (OUTSIDE_DIA, ("OUTSIDE_DIA",)),
        "length_nominal": (FACE_WIDTH, ("FACE_WIDTH",)),
        # Gear data: the controlled depth of cut below the nominal tip circle
        # (cut to number), the base tangent span over ``span_teeth`` teeth as
        # its reference (REF), and the tooth-space runout to the bore over
        # the gauge pin.
        "plunge": (list(_spec.DEPTH_LIMITS), ("DEPTH_LIMITS",)),
        "span_ref": (list(_spec.SPAN_LIMITS), ("SPAN_LIMITS",)),
        "span_teeth": (_spec.SPAN_TEETH, ("SPAN_TEETH",)),
        "runout_max": (_spec.TOOTH_SPACE_RUNOUT_TIR_MM, ("TOOTH_SPACE_RUNOUT_TIR_MM",)),
        "runout_pin_dia_mm": (TOOTHSPACE_GAUGE_DIA_MM, ("TOOTHSPACE_GAUGE_DIA_MM",)),
        "teeth": (TEETH, ("TEETH",)),
        "cutter_dp": (DIAMETRAL_PITCH, ("DIAMETRAL_PITCH",)),
        "cutter_number": (CUTTER_NUMBER, ("CUTTER_NUMBER",)),
        "cutter_dia_max_mm": (_spec.CUTTER_DIA_MAX, ("CUTTER_DIA_MAX",)),
        "plunge_ref_mm": (WHOLE_DEPTH, ("WHOLE_DEPTH",)),
        "root_dia_min_mm": (_spec.ROOT_DIA_MIN, ("ROOT_DIA_MIN",)),
        # The spaces stand at full depth this far from the rear face at
        # least; the cutter's run-out on the boss ends by ``cutter_runout_max``.
        "full_depth_min": (_spec.FULL_DEPTH_MIN, ("FULL_DEPTH_MIN",)),
        "cutter_runout_max": (CUTTER_RUNOUT_MAX, ("CUTTER_RUNOUT_MAX",)),
    },
    precision={
        "dia": _P["OutsideDia"],
        "plunge": _spec.DEPTH_PLACES,
        "full_depth_min": _P["FullDepth"],
        "cutter_runout_max": _P["CutterRunout"],
        "root_dia_min_mm": _P["RootDia"],
    },
)
# (Ø.313) is a reference: the boss is turned to the MHA-PD-17 hub's bore, so
# it exports the one reference size; its analysis band stays in the spec.
requirement(
    "boss",
    kind="outside_cylinder",
    faces=(CylinderFace(BOSS_DIA),),
    requirements=("dia_ref",),
    fields={
        "at": ([0.0, 0.0, FACE_WIDTH], ("FACE_WIDTH",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia_ref": (BOSS_DIA, ("BOSS_DIA", *_PRINT)),
        "length_nominal": (OVERALL_LENGTH - FACE_WIDTH, ("OVERALL_LENGTH", "FACE_WIDTH")),
        "fit_to": (HUB_NUMBER, ("HUB_NUMBER",)),
    },
    precision={"dia_ref": _P["BossDia"]},
)
# Ø.126 REAM THRU prints no band (MHA-PD-23 is turned to this bore);
# ``dia`` is the analysis band, what the reamer is taken to cut.
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(BORE_DIA),),
    requirements=("dia", "thru", "finish_ra"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            limits(BORE_DIA, _P["BoreDia"], _spec.BORE_DIA_BAND, unit=_spec.UNIT),
            ("BORE_DIA", "BORE_DIA_BAND", *_PRINT),
        ),
        "nominal_dia": (BORE_DIA, ("BORE_DIA",)),
        "thru": (True, (("pd_transgear_feed_pinion_callouts", "BORE_CALLOUT"),)),
        "process": ("ream", (("pd_transgear_feed_pinion_callouts", "BORE_CALLOUT"),)),
        "datum": (BORE_DATUM, ("BORE_DATUM",)),
        # The drawing's Ra 63 on the running bore.
        "finish_ra": (_spec.MACHINED_UM, ("SURFACE_FINISHES",)),
    },
    precision={"dia": _P["BoreDia"], "finish_ra": 1},
)
# The D-flat on -Y, from the nose back to its end wall; the cutter's corner
# radius is free between the end wall's printed limits.
requirement(
    "flat",
    kind="flat",
    faces=(PlanarFace((0.0, -1.0, 0.0), _spec.FLAT_TO_AXIS),),
    requirements=("to_axis", "end_station", "wall_min"),
    fields={
        "normal": ([0.0, -1.0, 0.0], ("__frame__",)),
        "span": ([_spec.FLAT_END_STATION, OVERALL_LENGTH], ("FLAT_END_STATION", "OVERALL_LENGTH")),
        "to_axis": (
            limits(_spec.FLAT_TO_AXIS, _P["FlatToAxis"], _spec.FLAT_TO_AXIS_BAND, unit=_spec.UNIT),
            ("FLAT_TO_AXIS", "FLAT_TO_AXIS_BAND", *_PRINT),
        ),
        "to_axis_nominal": (_spec.FLAT_TO_AXIS, ("FLAT_TO_AXIS",)),
        "depth_ref_mm": (_spec.FLAT_DEPTH, ("FLAT_DEPTH",)),
        "end_station": (
            [_spec.FLAT_END_MIN, _spec.FLAT_END_STATION],
            ("FLAT_END_MIN", "FLAT_END_STATION"),
        ),
        "end_station_from": ("rear_face", ("FLAT_END_STATION",)),
        "wall_min": (_spec.FLAT_WALL_PRINTED, ("FLAT_WALL_PRINTED",)),
    },
    precision={"to_axis": _P["FlatToAxis"], "end_station": _P["FlatEnd"], "wall_min": 3},
)

MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_transgear_feed_pinion"]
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
# The end view looks at the rear face (*Back): the section looks along
# model +X with
# the rear face left, so its third-angle left view sees the rear face.
END_VIEW_ORIENTATION = "*Back"
FRONT_CENTER = (0.080, 0.160)
RIGHT_CENTER = (0.230, 0.160)
# The isometric (94 x 88 mm at 3:1) stands upper right, clear of the title
# block and right of VIEW E, high enough that VIEW E's two-row .141 callout
# passes cleanly beneath it and well above the boss's upper extension line.
ISO_CENTER = (0.372, 0.231)
# The toothspace pin seats on the straight pass's full-depth flank at the
# REAR face (TOOTH_SPACE_INSPECTION_END_MM).  The nose view once used as the
# end view looked at the step face, where the cutter's run-out leaves only
# partial-depth gaps (run 11's pick there found a flank 0.23 mm off the
# contact).  The end view now sees the rear face, but its lanes hold the
# span, finish, datum and VIEW C's arrow, so the callout and the root's MIN
# land on a second rear-face view in the free lane below the section, left
# of the title block (left edge 216 mm, top 66 mm) and under the section
# caption (bottom ~78 mm).  It is not projected, so it is VIEW D, named by a
# viewing arrow on VIEW C (rule 9; the 2026-11-07 screen read the prose
# "VIEW FROM GEAR END" as unlabelled); its caption hangs centred below the
# view's measured outline (run 12: at a fixed point it overlapped the
# outline by 2.4 mm; the outline runs 6 mm past the tip circle).
# 2 mm lower than run 12 left room for the tooth length's stack row above.
REAR_CENTER = (0.165, 0.044)
OUTSIDE_VIEW_LETTER = "C"
REAR_VIEW_LETTER = "D"
REAR_CAPTION = f"VIEW {REAR_VIEW_LETTER}"
REAR_CAPTION_XY = (REAR_CENTER[0] - 0.020, REAR_CENTER[1] - 0.0215)
REAR_CAPTION_GAP_M = 0.002
# INote.GetExtent reads ~0.3 mm apart between sessions; settle within twice.
CAPTION_SETTLE_M = 0.0006
# Every gap is the patterned seed. Gap 3 (model 105 deg) mirrors to the rear
# view's upper side, where the contact flank faces up-left into its own gap,
# toward the callout lane, so the leader arrives through air.
TOOTH_SPACE_GAP_INDEX = 3
SHEET_INNER_BORDER = (0.0127, 0.0127, 0.4191, 0.2667)

# Half the printed tooth-tip circle in sheet metres: the section's half-height,
# which every dimension is placed clear of.
HALF_OD = OUTSIDE_DIA * VIEW_SCALE[0] / 2000.0
# The cutting line through the end view's axis, drawn top to bottom so its
# arrows point left: in the rear-face view that is model +X, the section's
# direction of sight, so the section keeps its rear face left (drawn bottom
# to top, the arrows point right and the section would lay the nose left).
# It overshoots the tips 8 mm, so the lower "B" clears datum A's tag below
# the bore (run 20261027T054041865Z layout audit: 5 mm left 1.35 mm).
_SECTION_LINE_OVERSHOOT = 0.008
SECTION_LINE = (
    (FRONT_CENTER[0], FRONT_CENTER[1] + HALF_OD + _SECTION_LINE_OVERSHOOT),
    (FRONT_CENTER[0], FRONT_CENTER[1] - HALF_OD - _SECTION_LINE_OVERSHOOT),
)


def _side_x(z_mm: float) -> float:
    """Sheet x of a model-z station in the longitudinal section.

    The section lays model +Z to the RIGHT (the crank pinion's read-back): the
    rear face (z = 0) is the left edge and the nose the right edge.
    """
    return RIGHT_CENTER[0] + (z_mm - OVERALL_LENGTH / 2.0) * VIEW_SCALE[0] / 1000.0


# The end view is pictorial and carries its center mark and the bore finish.
# On the section, the tip and boss diameters print inline on the axis,
# between their own extension lines and off the part (the crank hub's and
# the disc hub's layout): the tip left of the rear face, where its witness
# starts; the boss right of the nose, beyond VIEW E's arrow.  Each prints its
# mate under its value.  The flat's distance from the axis prints on VIEW E,
# the nose view, where the flat shows as a chord.  The bore keeps its shelf
# above-left of the rear
# face, which holds its two-row band, process and fit callout clear of its
# own extension lines (the fit there, not on a separate end-view note: run
# 20261101T054343686Z's note overlapped the oil hole note's leader extent).
# The lengths stay baseline-stacked below from the rear
# face, shortest innermost, so no extension line crosses an inner row; the
# tooth length's and the flat end's texts, wider than their spans with their
# mates, stand left of the rear face, clear of every station's extension
# line, and the overall's stands centred in its span.  The section plane
# passes through teeth, where neither the root nor the cutter's stations
# have an edge (2026-10-24 ENFORCE review): the root prints on the rear-face
# view, where the full-depth gaps show their floors, and the cutter's
# full-depth station and run-out limit (R9-67) on an outside view in the
# section's direction, from the floor of the gap that faces it.  The
# two-tooth span is a reference in the GEAR DATA block (owner ruling Q45 c),
# so the end view imports no dimension.
FRONT_KEEP: dict[str, tuple[float, float]] = {}
_SIDE_TOP = RIGHT_CENTER[1] + HALF_OD
_SIDE_BOTTOM = RIGHT_CENTER[1] - HALF_OD
_REAR_X = _side_x(0.0)
_NOSE_X = _side_x(OVERALL_LENGTH)
# Text left of the rear face ends this far short of its extension line.
_LEFT_OF_REAR_AIR = 0.004


def _left_of(edge_x: float, width: float) -> float:
    """Centre x of a text ``width`` wide that ends ``_LEFT_OF_REAR_AIR`` short
    of ``edge_x``."""
    return edge_x - _LEFT_OF_REAR_AIR - width / 2.0


# Widths of the texts that stand left of a rear face, as the drawing test
# estimates them (3.5 mm caps, 2.61 mm advance, a space padding either side;
# test_pd_transgear_feed_pinion_drawing): the rows are placed by their text
# centres, each a 3 mm gap under the row above.
_FACE_WIDTH_TEXT_WIDTH = 0.0627
_FLAT_END_TEXT_WIDTH = 0.0131
# The boss's fit rows (the mate's name and number and the acceptance) are the
# sheet's widest: centred here, the text clears VIEW E's letter on the left
# and ends inside the right border, while its lower vertical arrow stands left
# of VIEW C's rear face so VIEW C can rise clear of the title block.
BOSS_TEXT_OFFSET = 0.0840
RIGHT_KEEP: dict[str, tuple[float, float]] = {
    # 4 mm farther out than run 20261027T064211655Z, whose "RACK" touched
    # the bore dimension's lower extension line (r1, r3).
    "OutsideDia": (_REAR_X - 0.044, RIGHT_CENTER[1]),
    "BossDia": (_NOSE_X + BOSS_TEXT_OFFSET, RIGHT_CENTER[1]),
    # 4 mm right of its r1 place: the 32-character mate row stands off the
    # gear data block on its left and, 13 mm left of the rear face since the
    # overall shortened to .892, off VIEW E on its right.
    "BoreDia": (_REAR_X - 0.013, _SIDE_TOP + 0.040),
    # The tooth length's band and its mate's row make a two-row text,
    # centred on its point.
    "FaceWidth": (_left_of(_REAR_X, _FACE_WIDTH_TEXT_WIDTH), _SIDE_BOTTOM - 0.0099),
    "FlatEnd": (_left_of(_REAR_X, _FLAT_END_TEXT_WIDTH), _SIDE_BOTTOM - 0.0278),
    "OverallLength": (RIGHT_CENTER[0], _SIDE_BOTTOM - 0.0452),
    # The boss's root at the step (the hub spigot's seat), R.004 max.: the
    # text's right end stands about 7 mm right of the step, 17 mm over the
    # gear's top, above the step frame, so its leader leaves that end and
    # drops to the root corner from the upper right, wholly right of the
    # step face and of the frame's leader, and left of the oil hole note's
    # leader (drawing review of ph-pd-decl-1202: centred 4 mm right of the
    # step, its leader left the text's left end and crossed the frame's
    # leader at the step's outer corner).
    "BossRootRadius": (_side_x(FACE_WIDTH) - 0.0055, _SIDE_TOP + 0.0195),
    # The match-drilled oil hole's station on +Y, printed as an associative
    # REF dimension from the rear face above BoreDia and below OIL_HOLE_NOTE;
    # its right extension line stays left of OIL_HOLE_NOTE's leader.
    "OilHoleStation": (
        (_REAR_X + _side_x(OIL_HOLE_SLEEVE_Z)) / 2.0,
        _SIDE_TOP + 0.0565,
    ),
}

# VIEW C: the *Left view looks along +X, the section's direction of sight,
# so it lays the rear face left like the section and imports the section
# plane's (Right plane's) dimensions.  It stands lower right, above the
# title block and below the boss's callout; its two cutter rows hang below
# it with their texts left of its rear face.  Its tangent edges are hidden.
# It is not projected from any view, so it takes a letter and a viewing
# arrow on the end view (rule 9; the 2026-11-07 screen read the prose
# "OUTSIDE VIEW SAME SIDE AS B-B" as unlabelled and private).  It is cropped
# (below) and a break line closes the boss stub at the crop (2026-10-28
# ENFORCE review, r1, r2: without one, the 13.80 MAX's extension line
# landed past the drawn end and the view read as the whole part).
# It stands 8 mm higher than the uncropped view did, so the full depth's
# extra row and the run-out's second callout row (#2423) stay above the
# title block, and 21 mm farther right than round 2, so the full depth's
# text, naming the rack, clears the overall's: raised, the rack row stands
# level with the foot of the overall's nose extension line (B-B, x 271.0
# mm), so it starts right of it (run 20261120T234009484Z, text-on-line,
# 6 mm left of here).
# The view stands at x = 351.0 mm, y = 125.0 mm: raised 5 mm above r2 so
# .543 max.'s dimension line and extension overrun stand ~5 mm clear of the
# title block's top border (66.0 mm), and shifted 2 mm left so the visible
# boss stub and the two-line VIEW C PARTIAL caption stay comfortably inside
# the right border while .400 min. and .543 max. still clear B-B's nose line.
_LEFT_REAR_X = 0.3510
LEFT_CENTER = (_LEFT_REAR_X + OVERALL_LENGTH / 2.0 * VIEW_SCALE[0] / 1000.0, 0.125)
LEFT_CAPTION = f"VIEW {OUTSIDE_VIEW_LETTER}\nPARTIAL"
# The caption's estimated width (the drawing test's 3.5 mm text box).
_LEFT_CAPTION_WIDTH = 0.020
TANGENT_EDGES_HIDDEN = 0  # swDisplayTangentEdges_e.swTangentEdgesHidden
_LEFT_BOTTOM = LEFT_CENTER[1] - HALF_OD
# The view is a partial view cropped across the plain cylindrical Ø.313 boss
# stub (z = 15.8 mm: 2.21 mm model / 6.6 mm on sheet past the .535 step and
# 2.01 mm model / 6.0 mm on sheet past .543 max., short of the .63 D-flat end
# wall), terminated by a prominent conventional break line and explicitly
# labelled VIEW C PARTIAL.  At 0.2 mm past .543 max. (1.2 mm on paper past
# the step), the stub and break line were visually buried under .543 max.'s
# extension line (gemini-4-neon-high blind review, 2/2 blocker).
OUTSIDE_CROP_Z = 15.8
OUTSIDE_CROP_FENCE = (
    _LEFT_REAR_X - 0.004,
    _LEFT_BOTTOM - 0.004,
    _LEFT_REAR_X + OUTSIDE_CROP_Z * VIEW_SCALE[0] / 1000.0,
    LEFT_CENTER[1] + HALF_OD + 0.004,
)
# Conventional long-break line on the crop across the Ø.313 boss stub, well
# right of .543 max.'s extension line (4.4 mm clear on paper).  Model (radial
# y, axial z) in mm; the view prints model +Y up.
_BREAK_OVERRUN = 1.0
_BREAK_Z_MID_Y = 0.0
_BREAK_Z_HALF_HEIGHT = 1.0
_BREAK_Z_TIP = 0.55
OUTSIDE_BREAK = (
    (-(BOSS_DIA / 2.0 + _BREAK_OVERRUN), OUTSIDE_CROP_Z),
    (_BREAK_Z_MID_Y - _BREAK_Z_HALF_HEIGHT, OUTSIDE_CROP_Z),
    (_BREAK_Z_MID_Y - _BREAK_Z_HALF_HEIGHT / 2.0, OUTSIDE_CROP_Z - _BREAK_Z_TIP),
    (_BREAK_Z_MID_Y + _BREAK_Z_HALF_HEIGHT / 2.0, OUTSIDE_CROP_Z + _BREAK_Z_TIP),
    (_BREAK_Z_MID_Y + _BREAK_Z_HALF_HEIGHT, OUTSIDE_CROP_Z),
    (BOSS_DIA / 2.0 + _BREAK_OVERRUN, OUTSIDE_CROP_Z),
)


def _outside_sheet_xy(radial_y: float, axial_z: float) -> tuple[float, float]:
    """A model (y, z) point of the outside view on the sheet."""
    s = VIEW_SCALE[0] / 1000.0
    return (_LEFT_REAR_X + axial_z * s, LEFT_CENTER[1] + radial_y * s)


_FULL_DEPTH_TEXT_WIDTH = 0.0757
_CUTTER_TEXT_WIDTH = 0.0810
LEFT_KEEP: dict[str, tuple[float, float]] = {
    "FullDepth": (_left_of(_LEFT_REAR_X, _FULL_DEPTH_TEXT_WIDTH), _LEFT_BOTTOM - 0.0100),
    "CutterRunout": (_left_of(_LEFT_REAR_X, _CUTTER_TEXT_WIDTH), _LEFT_BOTTOM - 0.0275),
}
# The caption stands under the cropped view, below the view's NATIVE box and
# right of the cutter rows' extension lines, the lane there being empty down
# to the title block.  Over the view it read as one of B-B's callouts (round
# 2, run 20261107T121559938Z); right of it, it ended ~1 mm from the border
# (final-head review, run 20261108T014931710Z).  The native box is not the
# crop fence: round 3 (run 20261107T163331267Z) measured the fence (342.97,
# 94.75)-(388.94, 137.25) mm become the box (337.18, 89.71)-(398.73, 142.29),
# and a caption 1.7 mm inside it failed the layout audit.  The margins below
# are those, rounded up to 0.1 mm (left, bottom, right, top), and the two-line
# caption's extent covers "VIEW C\nPARTIAL" at 3.5 mm caps.
VIEW_C_NATIVE_MARGINS = (0.0058, 0.0051, 0.0098, 0.0051)
VIEW_C_NATIVE_BOX = (
    OUTSIDE_CROP_FENCE[0] - VIEW_C_NATIVE_MARGINS[0],
    OUTSIDE_CROP_FENCE[1] - VIEW_C_NATIVE_MARGINS[1],
    OUTSIDE_CROP_FENCE[2] + VIEW_C_NATIVE_MARGINS[2],
    OUTSIDE_CROP_FENCE[3] + VIEW_C_NATIVE_MARGINS[3],
)
LEFT_CAPTION_EXTENT = (0.0185, 0.0102)  # native width, height (2 lines)
# The rightmost extension line under the view: the run-out limit's station.
VIEW_C_LAST_WITNESS_X = _outside_sheet_xy(0.0, CUTTER_RUNOUT_MAX)[0]
# Each air plus the extent's 0.05 mm offset from its anchor.
LEFT_CAPTION_WITNESS_AIR = 0.0036
LEFT_CAPTION_VIEW_AIR = 0.0031
LEFT_CAPTION_XY = (
    VIEW_C_LAST_WITNESS_X + LEFT_CAPTION_WITNESS_AIR,
    VIEW_C_NATIVE_BOX[1] - LEFT_CAPTION_VIEW_AIR,
)

# Viewing arrows (rule 9): a letter note whose straight leader is the arrow
# (draw_fr_top_frame._add_view_arrow), the letter at the cutting-plane
# letters' height, the tip a small gap off the face it looks at, level
# with the letter's mid-height.
VIEW_LETTER_HEIGHT = 0.005
# The letter's estimated width (the drawing test's text box at that height).
VIEW_LETTER_WIDTH = 0.0037
VIEW_ARROW_TIP_GAP = 0.0035
VIEW_ARROW_LEADER = 0.009
# The letter slides until the leader stands square, read zoomed onto the
# arrow (_drawing_view_arrow: a fitted readback is a seat window's pixel off).
# C's arrow points left at the end view's tooth tip level with the bore:
# model +X in the mirrored *Back view, the sight of B-B's arrows, so VIEW C
# (*Left) sees that side uncut.  The letter stands right of the tip, short
# of the tip diameter's text left of the section's rear face.
_VIEW_C_TIP = (FRONT_CENTER[0] + HALF_OD + VIEW_ARROW_TIP_GAP, FRONT_CENTER[1])
VIEW_C_ARROW = (
    (_VIEW_C_TIP[0] + VIEW_ARROW_LEADER, _VIEW_C_TIP[1] + VIEW_LETTER_HEIGHT / 2.0),
    _VIEW_C_TIP,
)
# D's arrow points right (model +Z) at VIEW C's rear face, 6 mm under the
# axis: VIEW D (*Back) looks at the rear face from behind.  The letter
# stands left of the face, over the cutter rows.
_VIEW_D_TIP = (_LEFT_REAR_X - VIEW_ARROW_TIP_GAP, LEFT_CENTER[1] - 0.006)
VIEW_D_ARROW = (
    (
        _VIEW_D_TIP[0] - VIEW_ARROW_LEADER - VIEW_LETTER_WIDTH,
        _VIEW_D_TIP[1] + VIEW_LETTER_HEIGHT / 2.0,
    ),
    _VIEW_D_TIP,
)

# The rear-face view's root diameter reads along a gap bisector (the *Back
# view mirrors model x; model gaps at 15° + k·30° print at 165° - k·30°), so
# its arrows land on two gap floors; the text stands lower left, clear of the
# view, under the notes and over its caption.
_ROOT_TEXT_ANGLE = math.radians(195.0)
_ROOT_TEXT_RADIUS = 0.057
REAR_KEEP: dict[str, tuple[float, float]] = {
    "RootDia": (
        REAR_CENTER[0] + _ROOT_TEXT_RADIUS * math.cos(_ROOT_TEXT_ANGLE),
        REAR_CENTER[1] + _ROOT_TEXT_RADIUS * math.sin(_ROOT_TEXT_ANGLE),
    )
}

# VIEW E: the *Front view looks at the nose along -Z, where the D-flat shows
# as a chord (r8 machinist review: the flat showed only edge-on, as a step
# in B-B; the end view and VIEW D look at the gear face, the teeth hiding the
# hub).  It prints the flat's distance from the axis, imported from the
# hidden FlatReference sketch, with the hub's set screw that lands on it.
# It stands in the free field over B-B's nose, left of the isometric and
# right of the oil hole note's leader.  SolidWorks prints a vertical
# distance's text on the far side of its dimension line from the measured
# points (B-B's flat text ran right of its line, run 20261027T032128736Z;
# r9's, its line left of the view, ran left onto the oil hole's leader), so
# the line stands just right of the tooth tips, the text running right
# under the isometric and over the boss's upper extension line, the caption
# under the view.  The view's native outline (the tips plus 6.25 mm, r10's
# View6) stands 3.5 mm over B-B's (183.5 mm top, r10), which it overlapped
# at 204.5 mm.
NOSE_VIEW_LETTER = "E"
NOSE_CAPTION = f"VIEW {NOSE_VIEW_LETTER}"
# Raised 17.5 mm (and 2 mm right) above r2 so .141's horizontal witnesses and
# arrowheads pull 8 mm clear outside the gear silhouette and its two-word-line
# callout shelf sits >13 mm above SECTION B-B's upper (Ø.313) extension line
# (and >6.5 mm above its upper arrow tail), cleanly under the isometric.
NOSE_CENTER = (0.294, 0.228)
NOSE_TEXT_AIR = 0.008
NOSE_KEEP: dict[str, tuple[float, float]] = {
    "FlatToAxis": (NOSE_CENTER[0] + HALF_OD + NOSE_TEXT_AIR, 0.1905)
}
# The caption hangs REAR_CAPTION_GAP_M under the view's measured outline (the
# tips plus 6.25 mm), as the rear view's does.  Centered using VIEW E's
# measured native caption width (15.1 mm on r2).
NOSE_OUTLINE_MARGIN = 0.00625
NOSE_CAPTION_TOP = (
    NOSE_CENTER[0],
    NOSE_CENTER[1] - HALF_OD - NOSE_OUTLINE_MARGIN - REAR_CAPTION_GAP_M,
)
NOSE_CAPTION_WIDTH = 0.0152
NOSE_CAPTION_XY = (NOSE_CAPTION_TOP[0] - NOSE_CAPTION_WIDTH / 2.0, NOSE_CAPTION_TOP[1])
# E's arrow points left (model -Z) at B-B's nose, level with the axis, the
# letter right of the tip and left of the boss's fit text.
_VIEW_E_TIP = (_NOSE_X + VIEW_ARROW_TIP_GAP, RIGHT_CENTER[1])
VIEW_E_ARROW = (
    (_VIEW_E_TIP[0] + VIEW_ARROW_LEADER, _VIEW_E_TIP[1] + VIEW_LETTER_HEIGHT / 2.0),
    _VIEW_E_TIP,
)

# The oil hole lies in the section plane (+Y, opposite the D-flat on -Y), so
# the cut shows it as a gap in the upper boss wall; the note's leader lands
# mid-wall on its front edge.  Its axial station prints above the section as
# the native associative REF dimension ``OilHoleStation`` from the rear face
# (rules 7 & 26: a location is a dimension, not prose).  The note stands above
# that dimension, its last (longer) row ending 2.5 mm right of the hole's front
# edge (4.1 mm right of OilHoleStation's extension line), so its leader drops
# down the corridor between that extension line and VIEW E without crossing
# OilHoleStation or striking the text.  It is match drilled with the hub
# seated, so the note names the hub once (2026-11-07 screen: a second statement
# of the hub was narration): size/depth row, then the two word lines allowed by
# rule 7 — the hole's least ligament to the nose (rule 20: owner-accepted RV-10
# in pd-transgear-disc-hub.yaml, and this sheet's own RV-08 on its precedent,
# delegated rulings 2026-11-30 (Main), #3902) and the match-drill process
# naming the assembly step that owns the location (rule 4 form 2; v57 release
# machinist review).
OIL_HOLE_STEP = assembly_steps.step_ref("oil-hole-drilled")
OIL_HOLE_NOTE = "\n".join(
    (
        f"\u00d8{inch_text(OIL_HOLE_DIA, OIL_HOLE_PLACES)} INTO BORE",
        OIL_HOLE_NOSE_WALL_TEXT,
        f"MATCH-DRILL THRU {HUB_NUMBER}, LOCATE PER {OIL_HOLE_STEP}",
    )
)
OIL_HOLE_EDGE = (
    _side_x(OIL_HOLE_SLEEVE_Z + OIL_HOLE_DIA / 2.0),
    RIGHT_CENTER[1] + (BORE_DIA + BOSS_DIA) / 4.0 * VIEW_SCALE[0] / 1000.0,
)
# Its last row: run 20261027T064211655Z drew 61 characters 151 mm wide
# (r2 measured 143.0 mm for 56 characters, +4.4 mm wider than linear scaling,
# so +0.5 mm anchor puts the rendered leader cleanly centered at x ~ 265 mm
# between OilHoleStation's 258.0 mm extension line and VIEW E's 270.5 mm box).
_OIL_HOLE_NOTE_WIDTH = 0.151 * len(OIL_HOLE_NOTE.splitlines()[-1]) / 61
OIL_HOLE_CALLOUT = (OIL_HOLE_EDGE[0] + 0.0005 - _OIL_HOLE_NOTE_WIDTH, 0.262)
NOTE_HEIGHT = 0.0025

_BORE_SHEET_RADIUS = BORE_DIA * VIEW_SCALE[0] / 2000.0
# The finite-form data block uses the upper-left lane.  It is the drawing's
# own note (draw_pd_transgear_knob_shaft's pattern), not a part property: its
# mesh row cites the MHA-PD-00 step that sets the mesh, and a part property
# would re-key the part on every renumbering of that sequence.  What a
# machinist needs to cut and check the teeth (Main ruling 2026-10-10): the
# depth of cut is cut to number (owner ruling 2026-12-02 (Pedro), Q51 B,
# .0680-.0700 below the nominal tip circle, the table's milled row); the
# two-tooth span prints as a reference in parentheses (Q45 c).  MHA-PD-00
# sets the feed mesh depth with the arm and accepts it on function, so the
# mesh row states that acceptance in words, names the step and prints no
# backlash window (owner direction 2026-11-11, #2416; rule 4 wants the
# acceptance on the part, codjiflo P2 on e690ffe).
GEAR_DATA_XY = (0.016, 0.262)
GEAR_DATA_CHAR_HEIGHT = 0.0025
MESH_SET_STEP = assembly_steps.step_ref("hanger-meshed")
GEAR_DATA_ROWS = (
    ("NUMBER OF TEETH", f"{TEETH}"),
    ("DIAMETRAL PITCH", f"{DIAMETRAL_PITCH:.2f}"),
    ("PRESSURE ANGLE", f"{PRESSURE_ANGLE_DEG:.1f} DEG"),
    ("PITCH DIAMETER (REF)", inch_text(PITCH_DIA, 4)),
    ("WHOLE DEPTH (REF)", inch_text(WHOLE_DEPTH, 4)),
    ("CUTTER", f"#{CUTTER_NUMBER}, {CUTTER_TOOTH_RANGE[0]}-{CUTTER_TOOTH_RANGE[1]}T"),
    # Short lines keep the block left of the bore's callout.
    (
        "DEPTH OF CUT",
        f"{inch_text(_spec.DEPTH_LIMITS[0], _spec.DEPTH_PLACES)} TO "
        f"{inch_text(_spec.DEPTH_LIMITS[1], _spec.DEPTH_PLACES)}\n"
        f"   BELOW THE \u00d8{inch_text(OUTSIDE_DIA, 4)} TIP",
    ),
    (
        f"SPAN OVER {_spec.SPAN_TEETH} TEETH",
        f"\n   ({inch_text(_spec.SPAN_LIMITS[0], _spec.SPAN_PLACES)} TO "
        f"{inch_text(_spec.SPAN_LIMITS[1], _spec.SPAN_PLACES)})",
    ),
    ("MATES WITH", f"FEED RACK {callouts.RACK_NUMBER}"),
    (
        "MESH",
        "RUNS ON MATE WITH NO\n"
        "   TIGHT SPOT OR SKIPPED TOOTH,\n"
        f"   SET AT ASSY PER {MESH_SET_STEP}",
    ),
)
GEAR_DATA_NOTE = "\n".join(
    ("GEAR DATA", *(f"{label}:  {value}" for label, value in GEAR_DATA_ROWS))
)
# Separate radial-runout and relative-index controls share one source-linked
# callout on the real finite tooth flank, not the OD. Its three rows use the
# standard 3.5 mm font; at x 50 mm its lower-right corner stands up-left of
# the rear-view contact, inside the flank's open quarter (run 12: at 16 mm
# the shorter callout's leader arrived from behind the flank).
TOOTH_SPACE_CALLOUT_XY = (0.050, 0.102)
# The tooth-edge exception stands below the callout's leader (run 12: at
# y 70 mm the notes overlapped the leader's extent down to the 60 mm
# landing), flagged at the teeth: its leader runs from its longer last row's
# right end to the tip land of the gear-end view's upper-left tooth (sheet
# 150°; model 30°, a tooth, as *Back mirrors x), clear above the root's
# 165° arrow (2026-10-27 ENFORCE review, r2, r3: a loose "do not cut" note
# reached no feature, rule 7).  The remaining notes hang below it.
TOOTH_EDGE_LEADER_NOTE = TOOTH_EDGE_NOTE.replace(" ON TOOTH", "\nON TOOTH")
TOOTH_EDGE_NOTE_XY = (0.016, 0.056)
TOOTH_EDGE_ATTACH = (
    REAR_CENTER[0]
    + (OUTSIDE_DIA / 2.0 - 0.05) * VIEW_SCALE[0] / 1000.0 * math.cos(math.radians(150.0)),
    REAR_CENTER[1]
    + (OUTSIDE_DIA / 2.0 - 0.05) * VIEW_SCALE[0] / 1000.0 * math.sin(math.radians(150.0)),
)
NOTES_XY = (0.016, TOOTH_EDGE_NOTE_XY[1] - 0.0100)
TOOTH_SPACE_CALLOUT_CHAR_HEIGHT = 0.0035
# The section's native caption, placed by its top centre, sits below the
# stacked lengths, the overall's two-row callout the lowest.
SECTION_CAPTION = (RIGHT_CENTER[0], _SIDE_BOTTOM - 0.0548)
# The finish stands lower LEFT of the end view: when the section line's
# arrows and their "B" labels pointed right, toward the section, a
# lower-right leader ran through the lower label (run 20261001T035353825Z
# layout audit).  They now point left, the lower label below the finish's
# leader, which lands level with the bore centre.  It
# stands farther out and nearer level with the bore, so its leader climbs
# shallowly and passes right of the symbol's own "Ra" text rather than through
# it (run 20261001T110844152Z layout audit).  The symbol grows up and right
# from its insertion point in proportion to its text, so its text keeps the
# note height: at the document's 6.35 mm default (run 20261002T153039266Z)
# "Ra 1.6" printed 13.5-37.4 mm right of and 10.8-17.2 mm above the point,
# over the teeth.  At 2.5 mm the symbol's ink stands well below the bore
# centre and its text ends
# 7 mm left of the tip circle.  The leader lands on the bore's 170° point:
# the nose view once ran the two-tooth span's extension lines along the
# lower-left diagonal (machinist review, stack6: a -135° finish leader
# crossed them); the rear-face view mirrors them lower right.  On the .125
# bore (#290) the 180° point stood too near that diagonal, so the landing
# climbs 10°, still shallow enough to pass right of the symbol's own text.
# The symbol stands 10 mm below the centre.
FINISH_ATTACH = (
    FRONT_CENTER[0] + _BORE_SHEET_RADIUS * math.cos(math.radians(170.0)),
    FRONT_CENTER[1] + _BORE_SHEET_RADIUS * math.sin(math.radians(170.0)),
)
FINISH_SYMBOL = (FRONT_CENTER[0] - HALF_OD - 0.022, FRONT_CENTER[1] - 0.010)
FINISH_CHAR_HEIGHT = 0.0025

# The step face (the disc hub's seat) shows edge-on in the section where the
# cut passes through the tooth on +Y: the pick lands mid-face between the
# boss and the tip.  The frame stands above the section, left of the step
# and under the R.004 max. text, clear of the bore's shelf; its right end
# stops about 8 mm short of the step, so its leader's shoulder ends just
# short of the step face and the leader drops steeply onto the face, while
# the root's R.004 max. leader comes down right of the face.
STEP_FACE_EDGE = (
    _side_x(FACE_WIDTH),
    RIGHT_CENTER[1] + (BOSS_DIA + OUTSIDE_DIA) / 4.0 * VIEW_SCALE[0] / 1000.0,
)
STEP_FRAME = (_side_x(FACE_WIDTH) - 0.0347, _SIDE_TOP + 0.0135)


@_telemetry.traced("drawing.planar_centerline", label_param="label")
def _create_section_axis_centerline(
    adapter: Any, view: Any, *, label: str, nose_mm: float = OVERALL_LENGTH
) -> Any:
    """Create the turning axis in a side view's sketch, 1 mm past the rear face
    and past ``nose_mm`` (a cropped view's last station)."""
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
    nose = (nose_mm - OVERALL_LENGTH / 2.0) / 1000.0
    try:
        centerline = sketch_manager.CreateCenterLine(
            -half_length - 0.001, 0.0, 0.0, nose + 0.001, 0.0, 0.0
        )
    finally:
        sketch_manager.AddToDB = previous_add_to_db
        sketch_manager.DisplayWhenAdded = previous_display
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    if centerline is None:
        raise RuntimeError(f"failed to create section-axis centerline ({label})")
    return centerline


# swUserPreferenceIntegerValue_e.swDetailingSectionViewLineStyleDisplay (542)
# and swDetailingSectionViewLineStyleDisplay_StandardWithConnector (0).
_SECTION_LINE_STYLE_DISPLAY = 542
_SECTION_LINE_STYLE_CONNECTED = 0


def _set_connected_section_lines(drawing_model: Any) -> None:
    """One whole cutting-plane line joins each pair of section arrows.

    Sets ``swDetailingSectionViewLineStyleDisplay`` (542) to
    ``StandardWithConnector`` (0) with readback before creating section B-B
    (rule 9: arrows standing alone are not a cutting plane).
    """
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceInteger(
        _SECTION_LINE_STYLE_DISPLAY, 0, _SECTION_LINE_STYLE_CONNECTED
    ):
        raise RuntimeError("failed to set connected section cutting lines")
    if (
        extension.GetUserPreferenceInteger(_SECTION_LINE_STYLE_DISPLAY, 0)
        != _SECTION_LINE_STYLE_CONNECTED
    ):
        raise RuntimeError("section cutting-line style did not persist")


def _pin_sheet_scale(adapter: Any) -> None:
    """Hold the sheet at its printed 3:1, read back.

    Placing a model view drifts the sheet scale, and a native section caption
    carries a scale field when its view's scale differs from the sheet's at
    creation (draw_fr_top_frame._pin_sheet_scale): the 2026-11-07 screen read
    SECTION B-B's "SCALE 3 : 1" as restating the title block (rule 9).  The
    rear view's caption is placed against the pinned scale too, so
    finalization re-applying it cannot move the view after that readback.
    """
    sheet = _early_bound(
        _early_bound(adapter.currentModel, "IDrawingDoc").GetCurrentSheet(), "ISheet"
    )
    if not sheet.SetScale(*SHEET_SCALE, False, False):
        raise RuntimeError("cannot pin the pinion-sleeve sheet at 3:1")
    properties = list(sheet.GetProperties2() or ())
    if len(properties) < 4 or (float(properties[2]), float(properties[3])) != SHEET_SCALE:
        raise RuntimeError(f"pinion-sleeve sheet scale did not persist: {properties!r}")


def _position_section_caption(
    adapter: Any, view: Any, target: tuple[float, float]
) -> None:
    """Move the native linked section caption clear of the length dimensions.

    It is found by its label field (``_section_axis.position_section_caption``)
    and must carry no scale field: B-B prints at the sheet's scale."""
    bound_view = _early_bound(view, "IView")
    candidates = []
    for raw_note in bound_view.GetNotes() or ():
        note = _early_bound(raw_note, "INote")
        linked_text = str(note.PropertyLinkedText or "")
        if "<VLLABEL>" in linked_text:
            candidates.append((note, linked_text))
    if len(candidates) != 1:
        raise RuntimeError(
            f"expected one native linked section caption, found {len(candidates)}"
        )
    note, linked_text = candidates[0]
    if "<VLSCALEV>" in linked_text:
        raise RuntimeError(
            f"section B-B caption {linked_text!r} restates the sheet's scale"
        )
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    if not annotation.SetPosition2(*target, 0.0):
        raise RuntimeError("failed to position the pinion-sleeve section caption")
    rebuild_drawing(adapter, label="position pinion-sleeve section caption")
    position = tuple(float(value) for value in annotation.GetPosition())
    if math.dist(position[:2], target) > 1e-6:
        raise RuntimeError("pinion-sleeve section caption position did not persist")
    if str(note.PropertyLinkedText or "") != linked_text:
        raise RuntimeError("pinion-sleeve section caption lost its native fields")


def _add_view_arrow(
    adapter: Any,
    parent: Any,
    letter: str,
    arrow: tuple[tuple[float, float], tuple[float, float]],
) -> None:
    """A horizontal letter arrow on ``parent`` naming a removed view, square
    onto the face it looks at: the letter slides in y by any miss
    (_drawing_view_arrow.square_view_arrow)."""
    text_xy, tip_xy = arrow
    label = f"view {letter} viewing arrow"
    note = add_leader_note(
        adapter, letter, text_xy=text_xy, attach_xy=tip_xy, view=parent, label=label,
    )
    square_view_arrow(
        adapter, note, text_xy=text_xy, tip_xy=tip_xy, axis=1, label=label,
        letter_height=VIEW_LETTER_HEIGHT,
    )
    _assert_note_inside_border(note, label)


def _assert_note_inside_border(note: Any, label: str) -> None:
    extent = tuple(float(v) for v in (_early_bound(note, "INote").GetExtent() or ()))
    _telemetry.info(f"{label} extent {extent}")
    x0, y0, x1, y1 = SHEET_INNER_BORDER
    if len(extent) < 5 or not (
        x0 <= extent[0] and y0 <= extent[1] and extent[3] <= x1 and extent[4] <= y1
    ):
        raise RuntimeError(
            f"{label} extent {extent} left the inner border {SHEET_INNER_BORDER}"
        )


_OWNER_VIEW = 0  # swAnnotationOwner_e.swAnnotationOwner_DrawingView


def _insert_view_caption(
    adapter: Any, view: Any, text: str, xy: tuple[float, float], label: str
) -> Any:
    """Insert a caption owned by ``view``, read back.

    A note joins the active view, so the view is activated first: after the
    outside view's crop the gear-end caption joined the outside view
    (codjiflo P2 on edb402b).  The owner is read back
    (``IAnnotation.OwnerType``/``Owner``)."""
    name = view_name(adapter, view)
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(name):
        raise RuntimeError(f"failed to activate {name!r} for the {label} caption")
    raw_note = add_note(adapter, text, *xy)
    if raw_note is None:
        raise RuntimeError(f"the {label} caption was not inserted")
    note = _early_bound(raw_note, "INote")
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    owner_type = int(annotation.OwnerType)
    owner = view_name(adapter, annotation.Owner) if owner_type == _OWNER_VIEW else None
    if owner != name:
        raise RuntimeError(
            f"the {label} caption is owned by {owner!r} (OwnerType {owner_type}), not {name!r}"
        )
    return note


def _hang_caption(
    adapter: Any,
    view: Any,
    text: str,
    xy: tuple[float, float],
    target: tuple[float, float],
    label: str,
) -> tuple[float, ...]:
    """Insert ``view``'s caption at ``xy`` and settle its measured top centre
    (``INote.GetExtent``) on ``target``; returns the extent."""
    note = _insert_view_caption(adapter, view, text, xy, label)
    for _attempt in range(4):
        extent = tuple(float(value) for value in note.GetExtent())
        error = (target[0] - (extent[0] + extent[3]) / 2.0, target[1] - extent[4])
        if max(abs(error[0]), abs(error[1])) < CAPTION_SETTLE_M:
            break
        move_annotation(adapter, note.GetAnnotation(), *error, label=f"{label} caption")
    else:
        raise RuntimeError(
            f"{label} caption stayed at {extent}, its top centre requested at {target}"
        )
    if extent[1] < SHEET_INNER_BORDER[1]:
        raise RuntimeError(f"{label} caption {extent} left the inner border")
    return extent


def _place_rear_caption(adapter: Any, view: Any) -> None:
    """Hang the rear view's caption, centred, below the view's measured outline.

    Both boxes are measured (``IView.GetOutline``, ``INote.GetExtent``), as
    main's draw_dt_cone_gear_shaft places its view captions, against the
    pinned sheet scale."""
    _pin_sheet_scale(adapter)
    outline = tuple(float(value) for value in _early_bound(view, "IView").GetOutline())
    target = ((outline[0] + outline[2]) / 2.0, outline[1] - REAR_CAPTION_GAP_M)
    extent = _hang_caption(
        adapter, view, REAR_CAPTION, REAR_CAPTION_XY, target, "rear view"
    )
    _telemetry.info(f"rear view caption: outline {outline}, extent {extent}")


def _place_nose_caption(adapter: Any, view: Any) -> None:
    """Hang VIEW E's caption, centred, below the view's measured outline
    (:data:`NOSE_CAPTION_TOP`)."""
    _pin_sheet_scale(adapter)
    outline = tuple(float(value) for value in _early_bound(view, "IView").GetOutline())
    target = ((outline[0] + outline[2]) / 2.0, outline[1] - REAR_CAPTION_GAP_M)
    extent = _hang_caption(
        adapter, view, NOSE_CAPTION, NOSE_CAPTION_XY, target, "nose view"
    )
    _telemetry.info(f"nose view caption: outline {outline}, extent {extent}")


def _hide_tangent_edges(view: Any) -> None:
    """Hide the outside view's tangent edges, read back.

    Run 20261027T032128736Z printed them in their phantom font along every
    tooth space, and all three reviewers read them as hidden-line clutter.
    """
    bound = _early_bound(view, "IView")
    bound.SetDisplayTangentEdges2(TANGENT_EDGES_HIDDEN)
    if int(bound.GetDisplayTangentEdges2()) != TANGENT_EDGES_HIDDEN:
        raise RuntimeError("failed to hide the outside view's tangent edges")
    bound.UpdateViewDisplayGeometry()


def _sheet_points_in_view_sketch(
    adapter: Any, native: Any, points: Sequence[tuple[float, float]]
) -> list[tuple[float, float, float]]:
    """Sheet points (m) in ``native``'s own sketch space, through the sketch's
    ModelToSketchTransform (the drawing's model space is the sheet)."""
    sketch = _early_bound(native.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    projected_points = []
    for x, y in points:
        point = _early_bound(
            math_utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        projected_points.append(tuple(float(value) for value in projected.ArrayData))
    return projected_points


def _sketch_line_ends_on_sheet(
    adapter: Any, native: Any, segments: Sequence[Any]
) -> list[tuple[float, float]]:
    """Every end of ``segments`` (view-sketch lines) read back on the sheet,
    through the view's frame as it stands now."""
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    settled = _early_bound(native.GetSketch(), "ISketch")
    to_sheet = _early_bound(
        _early_bound(settled.ModelToSketchTransform, "IMathTransform").Inverse(),
        "IMathTransform",
    )
    ends = []
    for segment in segments:
        line = _early_bound(segment, "ISketchLine")
        for raw in (line.GetStartPoint2(), line.GetEndPoint2()):
            point = _early_bound(raw, "ISketchPoint")
            sheet_point = _early_bound(
                _early_bound(
                    math_utility.CreatePoint(double_array([point.X, point.Y, point.Z])),
                    "IMathPoint",
                ).MultiplyTransform(to_sheet),
                "IMathPoint",
            )
            ends.append(tuple(float(value) for value in sheet_point.ArrayData)[:2])
    return ends


@_telemetry.traced("drawing.outside_view_crop")
def _crop_outside_view(adapter: Any, view: Any) -> None:
    """Crop the outside view to OUTSIDE_CROP_FENCE (sheet left, foot, right,
    head) with no outline, read back.

    The fence is sketched direct to the database in the view's own sketch
    and handed to ``IView.Crop2`` (draw_dt_cone_swing_platform's section
    crop).  The proof is the fence's own endpoints, read back in sheet
    coordinates (codjiflo P2 on edb402b); the outline, which pads past the
    fence (5.8-9.8 mm on run 20261027T072743812Z), is only a sanity check
    that the view shrank to about the fence.
    """
    left, foot, right, head = OUTSIDE_CROP_FENCE
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    native = _early_bound(view, "IView")
    if not ddoc.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate the outside view for its crop")
    draw.ClearSelection2(True)
    before = tuple(float(value) for value in native.GetOutline())
    corners = _sheet_points_in_view_sketch(adapter, native, ((left, head), (right, foot)))
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    try:
        segments = tuple(
            sketch_manager.CreateCornerRectangle(*corners[0], *corners[1]) or ()
        )
    finally:
        sketch_manager.AddToDB = previous_add_to_db
    if len(segments) != 4:
        raise RuntimeError(f"outside view crop fence has {len(segments)} segments, not 4")
    for segment in segments:
        if not _early_bound(segment, "ISketchSegment").Select4(True, None):
            raise RuntimeError("failed to select the outside view's crop fence")
    # IView.Crop2(jagged, no outline, intensity) returns swCropViewErrors_e,
    # where 1 is NoError.
    status = int(native.Crop2(False, True, 0))
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    native.UpdateViewDisplayGeometry()
    if status != 1 or not bool(native.IsCropped()):
        raise RuntimeError(f"outside view crop did not take: Crop2 status {status}")
    if not bool(native.CropViewNoOutline):
        raise RuntimeError("the outside view's crop prints an outline; expected none")
    # The view's frame as it stands after the crop and rebuild, not the
    # transform the fence was drawn with (codjiflo advisory on 09d0c82).
    ends = _sketch_line_ends_on_sheet(adapter, native, segments)
    fence = (
        min(x for x, _ in ends),
        min(y for _, y in ends),
        max(x for x, _ in ends),
        max(y for _, y in ends),
    )
    after = tuple(float(value) for value in native.GetOutline())
    _telemetry.info(f"outside view crop: fence {fence}, outline {before} -> {after}")
    if max(abs(a - b) for a, b in zip(fence, OUTSIDE_CROP_FENCE)) > 1e-6:
        raise RuntimeError(
            f"outside view crop fence reads back {fence}, not {OUTSIDE_CROP_FENCE}"
        )
    pad = 0.015
    removed = (OVERALL_LENGTH - OUTSIDE_CROP_Z) * VIEW_SCALE[0] / 1000.0
    if (
        len(after) != 4
        or after[0] < left - pad
        or after[1] < foot - pad
        or after[2] > right + pad
        or after[3] > head + pad
        or before[2] - after[2] < 0.5 * removed
    ):
        raise RuntimeError(
            f"outside view outline {before} -> {after} is not about its fence "
            f"{OUTSIDE_CROP_FENCE}"
        )


@_telemetry.traced("drawing.outside_view_break")
def _sketch_outside_break(adapter: Any, view: Any) -> None:
    """Draw OUTSIDE_BREAK into the cropped outside view's own sketch as thin
    lines (draw_fr_nameplate's section break), read back on the sheet.

    AddToDB keeps sketch inference from snapping the short Z segments onto
    the step's or the boss's edges."""
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    native = _early_bound(view, "IView")
    if not ddoc.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate the outside view for its break line")
    draw.ClearSelection2(True)
    sheet_points = [_outside_sheet_xy(y, z) for y, z in OUTSIDE_BREAK]
    points = _sheet_points_in_view_sketch(adapter, native, sheet_points)
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    segments = []
    try:
        for index, (start, end) in enumerate(zip(points, points[1:])):
            segment = sketch_manager.CreateLine(*start, *end)
            if segment is None:
                raise RuntimeError(f"outside view break line segment {index} failed")
            bound_segment = _early_bound(segment, "ISketchSegment")
            # Force black thin lineweight (ASME Y14.2 long-break line); without
            # Color = 0 SolidWorks exports under-defined view-sketch lines as
            # faint light gray in PDF.
            bound_segment.Color = 0  # COLORREF black
            bound_segment.Width = 0  # swLineWeights_e.swLW_THIN
            if int(bound_segment.Color) != 0 or int(bound_segment.Width) != 0:
                raise RuntimeError(
                    f"outside view break line segment {index} style did not persist: "
                    f"color={int(bound_segment.Color)}, width={int(bound_segment.Width)}"
                )
            segments.append(segment)
    finally:
        sketch_manager.AddToDB = previous_add_to_db
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    ends = _sketch_line_ends_on_sheet(adapter, native, segments)
    expected = [xy for pair in zip(sheet_points, sheet_points[1:]) for xy in pair]
    _telemetry.info(f"outside view break line: {ends}")
    if len(ends) != len(expected) or any(
        math.dist(got, want) > 1e-6 for got, want in zip(ends, expected)
    ):
        raise RuntimeError(f"outside view break line reads back {ends}, not {expected}")


def _place_outside_caption(adapter: Any, view: Any) -> None:
    """Insert the outside view's caption at LEFT_CAPTION_XY, owned by that
    view, read back.

    ``add_note`` returns the note even when SetPosition fails, leaving it at
    SolidWorks' default spot (codjiflo P2 on 0772285), so its native position
    and border containment are checked here."""
    note = _insert_view_caption(adapter, view, LEFT_CAPTION, LEFT_CAPTION_XY, "outside view")
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    position = tuple(float(value) for value in annotation.GetPosition())
    if math.dist(position[:2], LEFT_CAPTION_XY) > 1e-6:
        raise RuntimeError(
            f"outside view caption stands at {position[:2]}, not {LEFT_CAPTION_XY}"
        )
    _assert_note_inside_border(note, "outside view caption")


@_telemetry.traced("drawing.part_authored_text")
def _assert_part_authored_text(adapter: Any, annotations: list[Any]) -> None:
    """Every imported dimension prints the text lanes its part authored.

    The mates, stacks and station names print nowhere else on the sheet, so
    a lost lane must fail the drawing.  Read-only: text set from the sheet
    would write through to the source part (#1942).
    """
    wanted = callouts.authored_by_name()
    displays: dict[str, list[Any]] = {name: [] for name in wanted}
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name in displays:
            displays[name].append(
                _early_bound(
                    _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(),
                    "IDisplayDimension",
                )
            )
    counts = {name: len(found) for name, found in displays.items() if len(found) != 1}
    if counts:
        raise RuntimeError(f"authored dimensions not printed exactly once: {counts!r}")
    wrong = {
        (name, lane): text
        for name, lanes in wanted.items()
        for lane in lanes
        if callouts.callout_rows(text := str(displays[name][0].GetText(lane) or ""))
        != callouts.callout_rows(lanes[lane])
    }
    if wrong:
        raise RuntimeError(f"imported dimension text differs from the part's: {wrong!r}")


def _add_sheet_note(
    adapter: Any, text: str, xy: tuple[float, float], *, char_height: float, label: str
) -> None:
    """A sheet note at ``xy`` (top-left) at ``char_height``; its last line is
    read back, so a note that lost its own text raises
    (draw_pd_transgear_knob_shaft._add_sheet_note)."""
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


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open transgear-feed-pinion source", adapter.open_model(str(SOURCE)))
    source_properties = read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
            TOOTH_SPACE_CALLOUT_PROPERTY,
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
            TOOTH_SPACE_CALLOUT_PROPERTY,
        ),
    )
    require_source_control(
        source_properties[TOOTH_SPACE_CALLOUT_PROPERTY], callouts.TOOTH_SPACE_CALLOUT,
        label="feed pinion toothspace/index control",
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("pd-transgear-feed-pinion"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Transgear Pinion Sleeve Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: (
                f"transgear pinion sleeve; steel; {TEETH}T {DIAMETRAL_PITCH:g}DP "
                f"PA{PRESSURE_ANGLE_DEG:g} finite stock form s={inch_text(RADIAL_SETTING, 4)} in; "
                "D-flat boss"
            ),
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(
        adapter, str(SOURCE), END_VIEW_ORIENTATION, *FRONT_CENTER, scale=VIEW_SCALE
    )
    _pin_sheet_scale(adapter)
    _set_connected_section_lines(drawing_model)
    right = create_section_view(
        adapter,
        front,
        line_start=SECTION_LINE[0],
        line_end=SECTION_LINE[1],
        view_xy=RIGHT_CENTER,
        section_label="B",
        scale=VIEW_SCALE,
        label="pinion sleeve longitudinal centre section",
    )
    _position_section_caption(adapter, right, SECTION_CAPTION)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    rear = place_view(adapter, str(SOURCE), "*Back", *REAR_CENTER, scale=VIEW_SCALE)
    outside = place_view(adapter, str(SOURCE), "*Left", *LEFT_CENTER, scale=VIEW_SCALE)
    nose = place_view(adapter, str(SOURCE), "*Front", *NOSE_CENTER, scale=VIEW_SCALE)
    for view in (front, right, iso, rear, outside, nose):
        set_hidden_lines_removed(adapter, view)
    _hide_tangent_edges(outside)
    _crop_outside_view(adapter, outside)
    _place_rear_caption(adapter, rear)
    _place_outside_caption(adapter, outside)
    _place_nose_caption(adapter, nose)

    annotations = []
    # The section first: the outside view then imports only the cutter
    # stations the section deleted (a model dimension prints in one view).
    for view, keep, view_label in (
        (front, FRONT_KEEP, "front"),
        (right, RIGHT_KEEP, "longitudinal section"),
        (outside, LEFT_KEEP, "outside"),
        (rear, REAR_KEEP, "rear face"),
        (nose, NOSE_KEEP, "nose"),
    ):
        annotations += curate_view_dimensions(
            adapter,
            view,
            keep=keep,
            view_label=view_label,
            dimensions_by_feature=callouts.DRAWING_DIMENSIONS,
        )
    assert_imported_precision(adapter, annotations, callouts.DRAWING_PRECISION_BY_NAME)
    _assert_part_authored_text(adapter, annotations)
    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to the sleeve bore")
    _create_section_axis_centerline(adapter, right, label="pinion sleeve axis")
    _create_section_axis_centerline(
        adapter, outside, label="outside view axis", nose_mm=OUTSIDE_CROP_Z - 1.0
    )
    _sketch_outside_break(adapter, outside)
    _add_view_arrow(adapter, front, OUTSIDE_VIEW_LETTER, VIEW_C_ARROW)
    _add_view_arrow(adapter, outside, REAR_VIEW_LETTER, VIEW_D_ARROW)
    _add_view_arrow(adapter, right, NOSE_VIEW_LETTER, VIEW_E_ARROW)

    oil_note = add_leader_note(
        adapter,
        OIL_HOLE_NOTE,
        text_xy=OIL_HOLE_CALLOUT,
        attach_xy=OIL_HOLE_EDGE,
        label="oil hole drill note",
        view=right,
        height=NOTE_HEIGHT,
    )
    adapter.currentModel.GraphicsRedraw2()
    _assert_note_inside_border(oil_note, "oil hole note")
    # The bore is the part's one running surface: its finish is authored on
    # the part and read back here (drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates)).
    add_surface_finish(
        adapter,
        front,
        symbol_xy=FINISH_SYMBOL,
        control=surface_finish_by_key(SURFACE_FINISHES, "bore"),
        label="sleeve bore finish",
        entity=visible_circle_edge(adapter, front, BORE_DIA),
        leader_attach_xy=FINISH_ATTACH,
        char_height=FINISH_CHAR_HEIGHT,
    )
    # Datum A, the bore, where it shows round; the end view has no datum tag
    # yet, as the native placement requires.
    add_native_axis_datum(
        adapter,
        front,
        entity=visible_circle_edge(adapter, front, BORE_DIA),
        source_path=SOURCE,
        radius_m=BORE_DIA / 2000.0,
        datum=BORE_DATUM,
        label="sleeve bore axis",
        shoulder=True,
        stability_tolerance_m=0.0001,
    )
    add_feature_control_frame(
        adapter,
        right,
        edge_xy=STEP_FACE_EDGE,
        frame_xy=STEP_FRAME,
        characteristic="perpendicularity",
        tolerance=GEOMETRIC_TOLERANCES_IN["step face perpendicularity to bore"],
        datums=(BORE_DATUM,),
        label="step face perpendicularity",
    )

    _add_sheet_note(
        adapter,
        GEAR_DATA_NOTE,
        GEAR_DATA_XY,
        char_height=GEAR_DATA_CHAR_HEIGHT,
        label="gear data block",
    )
    add_property_linked_note(
        adapter, "Manufacturing Notes", *NOTES_XY, char_height=0.0025
    )
    add_leader_note(
        adapter,
        TOOTH_EDGE_LEADER_NOTE,
        text_xy=TOOTH_EDGE_NOTE_XY,
        attach_xy=TOOTH_EDGE_ATTACH,
        label="tooth edge note",
        view=rear,
        height=0.0025,
    )
    toothspace_callout = add_toothspace_callout(
        adapter, rear, profile=STOCK_PROFILE,
        actual_pin_diameter_mm=TOOTHSPACE_GAUGE_DIA_MM,
        rotate_rad=TOOTH_SPACE_INSPECTION_PHASE_RAD
        + TOOTH_SPACE_GAP_INDEX * 2.0 * math.pi / TEETH,
        axial_station_mm=TOOTH_SPACE_INSPECTION_END_MM,
        property_name=TOOTH_SPACE_CALLOUT_PROPERTY, note_xy=TOOTH_SPACE_CALLOUT_XY,
    )
    _assert_note_inside_border(toothspace_callout, "toothspace inspection callout")
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Transgear Pinion Sleeve Manufacturing Drawing",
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

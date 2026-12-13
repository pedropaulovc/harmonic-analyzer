r"""Create the curated machinist drawing for the connecting rod.

The SLDPRT remains authoritative.  This recipe supplies only the connecting-rod
views, dimension layout, callout text, and manufacturing notes;
sheet/template and export behavior lives in ``_drawing_common``.
Dimension import and curation live in ``_drawing_dimension_import``; the
side view's reference sketch, which the part saves hidden, is shown there by
``_drawing_hidden_sketches``.

The rod is a tall thin lollipop (~184 mm ring-bottom to fork crown), so the
sheet runs at 1:1 with a 1:2 isometric and one enlarged broken side view
(VIEW C, SCALE 2:1, named by a viewing arrow on the front view). Breaking the
uniform shank brings the fork's left outer datum face directly above the ring
so the tines, slot, shank (.05 from that face, .13 thick), ring (.035 +/-.002
from that same face, .170 +/-.002 thick) and overall length all read together
in one enlarged view.

Run with SolidWorks open::

    uv run python cad\scripts\draw_ch_connecting_rod.py ch-connecting-rod
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    curate_dimensions,
    dimension_name,
    place_view,
    view_name,
)

import _config
from _check import check
from _com import _early_bound, _read_member
from _drawing_attachment import _silhouette_face
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
# The ring's near face is owned by a reference sketch the part saves hidden.
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_dimensions import (
    assert_imported_precision,
    set_arc_endpoints_to_center,
    set_basic_dimension,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_edge_dimensions import add_edge_dimension, assert_dimension_measures
from _drawing_edges import face_silhouettes_through
from _drawing_finish import add_surface_finish
from _drawing_precision import set_dimension_display_precision
from _drawing_gdt import add_datum_feature, add_feature_control_frame
from _drawing_leader_notes import add_leader_note
from _drawing_leaders import set_near_side_diameter
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_points_in_view
from _drawing_view_arrow import square_view_arrow
from _gear_drawing_entities import visible_circle_edge
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import limits
from _printed_tolerance import inside_corner_radius_mm
from _session import run_build
from _surface_finish import MACHINED_UM, surface_finish_by_key
import _telemetry
from ch_connecting_rod_ring_seat_spec import (
    RING_BORE_CHAMFER,
    RING_BORE_CHAMFER_LIMITS,
    RING_BORE_CHAMFER_PLACES,
)
from dt_cylinder_gear_cam_root_spec import CAM_ROOT_R_MAX
from ch_connecting_rod_notes import (
    CAM_SLOT_NOTE_NUMBER,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    PIN_FIT_NOTE_NUMBER,
    PIN_NUMBER,
    SHANK_CORNER_CALLOUT,
    SHANK_CORNER_COUNT,
    SHANK_CORNER_R,
    SLOT_FIT_NOTE_NUMBER,
)
from ch_connecting_rod_spec import (
    CENTER_DISTANCE,
    FORK_BASE_Y,
    FORK_CROTCH_Y,
    FORK_SLOT_BAND,
    FORK_SLOT_WIDTH,
    FORK_THICKNESS,
    FORK_THICKNESS_BAND,
    FORK_TOP_Y,
    FORK_WIDTH,
    GEOMETRIC_TOLERANCES_IN,
    GEOMETRIC_TOLERANCES_MM,
    PIN_HOLE_DIA,
    PIN_HOLE_LIMITS,
    RING_BORE_DIA,
    RING_BORE_DIA_BAND,
    RING_BOTTOM_Y,
    RING_FACE_BAND,
    RING_FACE_NEAR,
    RING_OUTER_DIA,
    RING_OUTER_RADIUS,
    RING_THICKNESS,
    RING_THICKNESS_BAND,
    SHANK_FACE_BAND,
    SHANK_FACE_NEAR,
    SHANK_THICKNESS,
    SHANK_THICKNESS_BAND,
    SHANK_WIDTH,
    STRAP_DIAMETRAL_CLEARANCE,
    SURFACE_FINISHES,
    TINE_BAND,
    TINE_THICKNESS,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["ch_connecting_rod"]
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
_PIN_HOLE_DIA = PIN_HOLE_DIA

SHEET_SCALE = (1.0, 1.0)  # 1:1
# The BASIC centre distance (6.235): three inch places hold the printed value
# within .0005 of the closure, well inside the pin's Ø.014 position zone.
CENTRE_DISTANCE_PLACES = 3

# Front-view model bbox: X symmetric about 0, Y from the ring bottom up to the
# fork crown.
_BBOX_CY = (RING_BOTTOM_Y + FORK_TOP_Y) / 2.0

# Front view owns the left half of the sheet (no title block under x < 0.216);
# VIEW C (2:1 broken side view) sits right of it above the title block.
FRONT_CENTER = (0.125, 0.130)
ISO_CENTER = (0.398, 0.212)
ISO_NOTE_XY = (0.352, 0.262)
# Numbered fit notes: top-left above the front view.
NOTES_XY = (0.022, 0.262)
CENTRE_DISTANCE_TEXT_XY = (0.072, FRONT_CENTER[1])

# The mates the tight bands name (drawing-guidelines.md rule 7).
CAM_NUMBER = str(_config.parts("dt-cylinder-gear")["number"])


def _sheet_xy(mx: float, my: float) -> tuple[float, float]:
    """Sheet (x, y) of a model point in the bbox-centred front view (1:1)."""
    return (
        FRONT_CENTER[0] + mx / 1000.0,
        FRONT_CENTER[1] + (my - _BBOX_CY) / 1000.0,
    )


FRONT_KEEP = {
    # Both ring diameters stand outside the ring, down-left, their leaders
    # meeting the rims (inside the ring the texts sat on the ring's ink). The
    # outer's text stands clear right of the centre distance's line.
    "RingOuterDia": (0.090, 0.095),
    # Clear left of the ring's left edge (x 0.1046) and below the centre
    # distance's lower witness (y 0.0586), well inside the left/bottom borders.
    "StrapBoreDia": (0.068, 0.038),
    # Right of the shank, so the flanks never strike the value.
    "ShankWidthDim": (0.143, 0.145),
    "ForkWidthDim": _sheet_xy(0.0, FORK_TOP_Y + 8.0),
    # The reamed pin hole's value stands right of the fork, below the position
    # FCF's level leader, so the two leaders cannot cross.
    "PinHoleDia": (0.163, 0.191),
    # The shank's four corners, 4X R.065 (owner ruling 2026-11-23, tool audit
    # Q9): up-right of the ring, right of the shank, above the bore's finish.
    "ShankCornerR": (0.159, 0.101),
}
# One arrow on the rim nearest each text (set_near_side_diameter).
NEAR_SIDE_DIAMETERS = ("RingOuterDia", "StrapBoreDia")
# Descriptive text beneath each native value/band: the strap bore and its
# cam, named by the standard fit with its clearance as REF (rule 4); the
# fork's crown, a full round on the pin tangent to its sides; the reamed
# press hole, size then process (rules 12 and 26) and the flag of the note
# that names its pin and the matched fit once (rule 4, fan-out round 4: named
# at the callout too, the mate printed twice).  The bore's two mouths carry
# .010 X 45° at .XXX, typed from ch_connecting_rod_ring_seat_spec on the
# process line (pd_transgear_arm_plate_notes.PRESS_HOLE_CALLOUT's form); what
# they clear (MHA-DT-12's cam root, R.004 MAX, owner audit 2026-11-29) is the
# necessity register's, not a third line of words (rule 7).
_CLEARANCE_LEAST, _CLEARANCE_MOST = STRAP_DIAMETRAL_CLEARANCE


def _inch(value_mm: float, places: int) -> str:
    """A millimetre value as inch text at ``places``, no leading zero."""
    return f"{value_mm / 25.4:.{places}f}".removeprefix("0")


FRONT_CALLOUTS = {
    "StrapBoreDia": (
        f"BORE, {_inch(RING_BORE_CHAMFER, RING_BORE_CHAMFER_PLACES)} X 45\u00b0 BOTH ENDS\n"
        f"RUNNING FIT ON {CAM_NUMBER}\n"
        f"(CLEARANCE {_inch(_CLEARANCE_LEAST, 3)}-{_inch(_CLEARANCE_MOST, 3)})"
    ),
    "ForkWidthDim": "FULL R",
    "PinHoleDia": f"REAM THRU\nSEE NOTE {PIN_FIT_NOTE_NUMBER}",
    "ShankCornerR": SHANK_CORNER_CALLOUT,
}

# VIEW C: the left side view (*Left) enlarged 2:1 and broken horizontally
# across the uniform straight shank. Removing the middle 116 mm of plain shank
# brings the fork's left outer datum face directly above the ring at 2:1 scale
# so the fork tines (.067 +/-.002), slot (.106 +/-.002), shank (.05 from that
# datum face, .13 thick), ring (.035 +/-.002 from that same datum face,
# .170 +/-.002 thick) and overall length (7.23) all read together in one view
# with no 166 mm 1:1 witness line.
VIEW_C_LETTER = "C"
VIEW_C_SCALE = (2, 1)
VIEW_C_LABEL_TEXT = f"VIEW {VIEW_C_LETTER}\nSCALE {VIEW_C_SCALE[0]} : {VIEW_C_SCALE[1]}"
VIEW_C_CENTER = (0.302, 0.166)
VIEW_C_LABEL_XY = (0.382, 0.115)
# Horizontal break across the uniform straight shank (ring top +20.447 mm to
# fork base +145.285 mm): keeps 5.05 mm of shank above the ring (10.1 mm at
# 2:1, centring .13 clear of both the break line and the ring shoulder) and
# 5.79 mm below the fork root (11.6 mm at 2:1, keeping .05 clear above the
# upper break line).
VIEW_C_BREAK_BOT_MM = 25.5
VIEW_C_BREAK_TOP_MM = 139.5
VIEW_C_BREAK_GAP = 0.004
VIEW_C_BREAK_ORIENTATION = 1  # swBreakLineOrientation_e.swBreakLineHorizontal
VIEW_C_BREAK_STYLE = 4  # swBreakLineStyle_e.swBreakLine_SmallZigZag
_VIEW_C_MM = VIEW_C_SCALE[0] / VIEW_C_SCALE[1] / 1000.0
_VIEW_C_TOP_H = (FORK_TOP_Y - VIEW_C_BREAK_TOP_MM) * _VIEW_C_MM
_VIEW_C_BOT_H = (VIEW_C_BREAK_BOT_MM - RING_BOTTOM_Y) * _VIEW_C_MM
VIEW_C_BROKEN_HEIGHT = _VIEW_C_TOP_H + VIEW_C_BREAK_GAP + _VIEW_C_BOT_H
VIEW_C_PLACEMENT_TOL_M = 0.001
VIEW_C_HEIGHT_TOL_M = 0.006

# VIEW C viewing arrow on the front view (rule 9): horizontal arrow pointing
# +X (right) onto the rod's left side, matching *Left projection (model -Z
# fork datum face on the left, +Z on the right), clear left of 6.235 BASIC.
VIEW_LETTER_HEIGHT = 0.005
VIEW_ARROW_LENGTH = 0.013
_VIEW_C_TIP = (0.056, _sheet_xy(0.0, 125.0)[1])
VIEW_C_ARROW = (
    (_VIEW_C_TIP[0] - VIEW_ARROW_LENGTH, _VIEW_C_TIP[1] + VIEW_LETTER_HEIGHT / 2.0),
    _VIEW_C_TIP,
)


def _view_c_xy(z_mm: float, y_mm: float) -> tuple[float, float]:
    """Sheet (x, y) of side-view point (model z, model y) in broken VIEW C:
    the *Left view runs model +Z to the right, so the fork's datum face
    (model -Z, the build's sketch +x) stands on the LEFT."""
    ring_bot_y = VIEW_C_CENTER[1] - VIEW_C_BROKEN_HEIGHT / 2.0
    fork_top_y = VIEW_C_CENTER[1] + VIEW_C_BROKEN_HEIGHT / 2.0
    if y_mm >= VIEW_C_BREAK_TOP_MM:
        sheet_y = fork_top_y - (FORK_TOP_Y - y_mm) * _VIEW_C_MM
    elif y_mm <= VIEW_C_BREAK_BOT_MM:
        sheet_y = ring_bot_y + (y_mm - RING_BOTTOM_Y) * _VIEW_C_MM
    else:
        sheet_y = ring_bot_y + _VIEW_C_BOT_H + VIEW_C_BREAK_GAP / 2.0
    return (VIEW_C_CENTER[0] + z_mm * _VIEW_C_MM, sheet_y)


_FACE_X = _view_c_xy(-FORK_THICKNESS / 2.0, FORK_TOP_Y)[0]
_FAR_X = _view_c_xy(FORK_THICKNESS / 2.0, FORK_TOP_Y)[0]
_TINE_TOP_Y = _view_c_xy(0.0, FORK_TOP_Y)[1]
_ROOT_Y = _view_c_xy(0.0, FORK_BASE_Y)[1]
_RING_TOP_Y = _view_c_xy(0.0, RING_OUTER_RADIUS)[1]
_RING_BOT_Y = _view_c_xy(0.0, RING_BOTTOM_Y)[1]
_BREAK_BOT_Y = _view_c_xy(0.0, VIEW_C_BREAK_BOT_MM)[1]
VIEW_C_KEEP = {
    # Over the tines, nearest first: the near tine (text wholly left of the
    # datum face's witness), the slot (text right of the far face), the
    # reference thickness centred over the fork with visible air under the
    # top border.
    "TineNear": (_FACE_X - 0.030, _TINE_TOP_Y + 0.010),
    "SlotWidth": (_FAR_X + 0.030, _TINE_TOP_Y + 0.014),
    "ForkThick": (VIEW_C_CENTER[0], _TINE_TOP_Y + 0.021),
    # Down the right-hand side of the fork from the crown top: the slot depth
    # inside, the boss length outside.
    "SlotDepth": (_FAR_X + 0.016, (_TINE_TOP_Y + _ROOT_Y) / 2.0 + 0.002),
    "ForkBossLength": (_FAR_X + 0.032, (_TINE_TOP_Y + _ROOT_Y) / 2.0 - 0.001),
    # At the broken shank stubs (#3114): shank near face (.05) from the fork's
    # left outer datum face on the upper stub clear above the break line, shank
    # thickness (.13) centred on the lower stub clear of the break line and the
    # ring shoulder. Both take the title block's .XX.
    "ShankFaceNear": (_FACE_X - 0.020, _ROOT_Y - 0.005),
    "ShankThick": (_FAR_X + 0.016, (_BREAK_BOT_Y + _RING_TOP_Y) / 2.0),
    # Below the ring (#3114): nearest the ring, the ring's near face (.035
    # +/-.002) from that same fork datum face; under it, the ring's thickness
    # (.170 +/-.002), both clear above the title block (y 0.065).
    "RingFaceNear": (_FACE_X - 0.024, _RING_BOT_Y - 0.006),
    "RingThick": (_FACE_X - 0.052, _RING_BOT_Y - 0.016),
}
# Each tight band links the note naming the mate it serves (rule 4; fan-out
# rounds 1-2). The shank's two dimensions take the title block's .XX and fit
# nothing, so they carry no flag.
VIEW_C_CALLOUTS = {
    "TineNear": f"2X TINE WALL\nSEE NOTE {SLOT_FIT_NOTE_NUMBER}",
    "SlotWidth": f"SEE NOTE {SLOT_FIT_NOTE_NUMBER}",
    "RingFaceNear": f"SEE NOTE {CAM_SLOT_NOTE_NUMBER}",
    "RingThick": f"SEE NOTE {CAM_SLOT_NOTE_NUMBER}",
}

# The overall length, ring bottom to crown top, as a reference on VIEW C: the
# side view's ring-bottom silhouette and the far tine's crown-top silhouette
# (SolidWorks preserves the true unbroken 7.23 in length across the break).
OVERALL_LENGTH = FORK_TOP_Y - RING_BOTTOM_Y
OVERALL_BOTTOM_MM = (0.0, RING_BOTTOM_Y, 0.0)
OVERALL_TOP_MM = (0.0, FORK_TOP_Y, (FORK_THICKNESS + FORK_SLOT_WIDTH) / 4.0)
OVERALL_FACES = {
    "ring bottom": CylinderFace(2.0 * RING_OUTER_RADIUS),
    # The slot splits the crown's full round into one face per tine.
    "crown top": CylinderFace(FORK_WIDTH, contains_z_mm=OVERALL_TOP_MM[2]),
}
OVERALL_TEXT_XY = (0.358, 0.160)


def _kept_precision(keep: dict[str, tuple[float, float]]) -> dict[str, int]:
    """The part-authored decimal places of the dimensions a view keeps."""
    places = {
        name: digits
        for by_name in DRAWING_PRECISION.values()
        for name, digits in by_name.items()
    }
    return {name: places[name] for name in keep}


BORE_FINISH_EDGE = _sheet_xy(RING_BORE_DIA / 2.0, 0.0)
# At the plate's 2.5 mm character height (the default printed 5 mm and its
# roughness text ran into the detail's lower-left callout, r1 and r2).
BORE_FINISH_SYMBOL = (BORE_FINISH_EDGE[0] + 0.020, BORE_FINISH_EDGE[1] + 0.015)
BORE_FINISH_CHAR_HEIGHT = 0.0025
# Datum A on the strap bore at 5 o'clock, its tag below the ring: at 9
# o'clock its leader lay on the centre distance's witness (r1); inside the
# bore (r2) the tag crowded the two diameters' leaders and the centre lines.
# The edge attachment lands where the tag's leader meets the bore, so the
# tag stands on the pick's ray, between the outer diameter's leader (-55
# deg) and the vertical centre line.
_DATUM_A_ANGLE = math.radians(-72.0)
DATUM_A_EDGE = _sheet_xy(
    RING_BORE_DIA / 2.0 * math.cos(_DATUM_A_ANGLE),
    RING_BORE_DIA / 2.0 * math.sin(_DATUM_A_ANGLE),
)
_DATUM_A_TAG_R = 34.0
DATUM_A_SYMBOL = _sheet_xy(
    _DATUM_A_TAG_R * math.cos(_DATUM_A_ANGLE),
    _DATUM_A_TAG_R * math.sin(_DATUM_A_ANGLE),
)
# Datum B on the shank's left flank. The tag's edge attachment re-solves
# square to the flank, so its leader runs level at the tag's height, 4.5 mm
# above the shank width's dimension line (its text stands right of the shank).
DATUM_B_EDGE = _sheet_xy(-SHANK_WIDTH / 2.0, 100.0)
DATUM_B_SYMBOL = (DATUM_B_EDGE[0] - 0.016, FRONT_KEEP["ShankWidthDim"][1] + 0.0045)
# The .16 BASIC (datum B to the pin axis) runs on the shank, its text out
# to the left: over the pin its line lay on the position FCF's level leader
# and under the ream leader (baseline review); inside the head it crowded
# the hole and the ream callout's leader crossed it (#982 review r3); just
# below the fork root the leader still crossed its right-hand arrow
# (ENFORCE review). Below the ream callout's lowest line the leader, which
# runs up-left from that line to the hole, cannot reach it; above datum B's
# tag. On the shank its arrow lands on the flank itself, datum B's edge.
PIN_OFFSET_TEXT_XY = (0.095, _sheet_xy(0.0, 111.0)[1])
# The .16 BASIC from datum A (the bore axis) to datum B (the shank's left
# flank) completes the frame (ENFORCE review: nothing placed B sideways from
# A): its witness rises from the bore centre up the shank, its text out to
# the left on the shank above the ring, clear over the ring OD's text.
DATUM_B_FROM_A_TEXT_XY = (0.095, _sheet_xy(0.0, 55.0)[1])
PIN_FCF_XY = (0.167, _sheet_xy(0.0, CENTER_DISTANCE)[1])

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame (_sheet_xy
# and _view_c_xy: the strap bore's axis on Z at the origin, the rod up +Y to
# the pin at CENTER_DISTANCE, X across, Z through the thickness with the
# fork's datum face at -Z). Every Z face and the slot locate from that datum
# face; a band is the dimension's own native band, else the title block's row
# for its printed places. The declarations print nothing.
_P = {name: places for by in DRAWING_PRECISION.values() for name, places in by.items()}
_SELF = "draw_ch_connecting_rod"
_SPEC = "ch_connecting_rod_spec"
_NOTES = "ch_connecting_rod_notes"
_SEAT = "ch_connecting_rod_ring_seat_spec"
_ROOT = "dt_cylinder_gear_cam_root_spec"
_FRAME = ((_SELF, "_sheet_xy"), (_SELF, "_view_c_xy"))
_Z = (0.0, 0.0, 1.0)
_DATUM_Z = -FORK_THICKNESS / 2.0
_SLOT_HALF = FORK_SLOT_WIDTH / 2.0
_RING_NEAR_Z = _DATUM_Z + RING_FACE_NEAR
_SHANK_NEAR_Z = _DATUM_Z + SHANK_FACE_NEAR
# The rod's one geometric tolerance, the pin hole's position zone (its FCF
# below subscripts the same row): unpacked, so a second row fails here.
(_PIN_POSITION_MM,) = GEOMETRIC_TOLERANCES_MM.values()


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    model_sources=(
        *_FRAME,
        (_SPEC, "CENTER_DISTANCE"),
        (_SPEC, "FORK_THICKNESS"),
        (_SPEC, "RING_OUTER_DIA"),
    ),
    precision_sources=((_NOTES, "DRAWING_PRECISION"), (_SEAT, "RING_BORE_CHAMFER_PLACES")),
)
# The fork's datum face (model -Z, the near tine's outer face): the near
# tine, the slot, the ring's near face and the shank's near face all run from
# it (DETAIL_KEEP, LEFT_KEEP).
requirement(
    "datum_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -_DATUM_Z),),
    requirements=("plane",),
    fields={"plane": (_plane("z", _DATUM_Z), (*_FRAME, (_SPEC, "FORK_THICKNESS")))},
)
# The other faces normal to Z, each one band from the face it runs from: the
# fork over the tines, .240, as their reference sum with its worst-case
# spread (DETAIL_KEEP "ForkThick"); the ring's near face .035 +/-.002 from the
# datum face and its thickness .170 +/-.002 (LEFT_KEEP, note 3: its sliding
# fit in the cam slot); the stepped shank's near face .05 from the datum face
# and its thickness .13, both at the title block's .XX (DETAIL_KEEP).
_Z_FACES = (
    # (feature, z, field, printed dimension, nominal, source, from, keep)
    ("fork_far_face", -_DATUM_Z, "thickness", "ForkThick", FORK_THICKNESS,
     "FORK_THICKNESS", "datum_face", "VIEW_C_KEEP"),
    ("ring_near_face", _RING_NEAR_Z, "offset", "RingFaceNear", RING_FACE_NEAR,
     "RING_FACE_NEAR", "datum_face", "VIEW_C_KEEP"),
    ("ring_far_face", _RING_NEAR_Z + RING_THICKNESS, "thickness", "RingThick",
     RING_THICKNESS, "RING_THICKNESS", "ring_near_face", "VIEW_C_KEEP"),
    ("shank_near_face", _SHANK_NEAR_Z, "offset", "ShankFaceNear", SHANK_FACE_NEAR,
     "SHANK_FACE_NEAR", "datum_face", "VIEW_C_KEEP"),
    ("shank_far_face", _SHANK_NEAR_Z + SHANK_THICKNESS, "thickness", "ShankThick",
     SHANK_THICKNESS, "SHANK_THICKNESS", "shank_near_face", "VIEW_C_KEEP"),
)
_Z_BANDS = {
    "ForkThick": FORK_THICKNESS_BAND,
    "RingFaceNear": RING_FACE_BAND,
    "RingThick": RING_THICKNESS_BAND,
    "ShankFaceNear": SHANK_FACE_BAND,
    "ShankThick": SHANK_THICKNESS_BAND,
}
for _name, _z, _field, _dim, _nominal, _source, _from, _keep in _Z_FACES:
    _fields: dict[str, Any] = {
        "plane": (_plane("z", _z), (*_FRAME, (_SPEC, _source))),
        _field: (
            limits(_nominal, _P[_dim], _Z_BANDS[_dim]),
            ((_SPEC, _source), (_SELF, "_Z_BANDS"), (_SELF, _keep)),
        ),
        f"{_field}_nominal": (_nominal, ((_SPEC, _source),)),
        f"{_field}_from": (_from, ((_SELF, _keep),)),
    }
    if _dim in VIEW_C_CALLOUTS and _dim in ("RingFaceNear", "RingThick"):
        _fields["callout"] = (VIEW_C_CALLOUTS[_dim], ((_SELF, "VIEW_C_CALLOUTS"),))
    if _dim == "ForkThick":
        _fields["dimension_type"] = ("reference", ((_SELF, "VIEW_C_KEEP"),))
    requirement(
        _name,
        kind="face",
        faces=(PlanarFace((0.0, 0.0, math.copysign(1.0, _z)), abs(_z)),),
        requirements=(_field,),
        fields=_fields,
        precision={_field: _P[_dim]},
    )
# The shank's flanks, .32 apart (FRONT_KEEP "ShankWidthDim"): the left one is
# datum B, .16 BASIC from datum A (DATUM_B_FROM_A_TEXT_XY). Both flanks round
# into the ring's OD and onto the fork's step at 4X R.065, .060-.070 at the
# title block's .XXX (FRONT_KEEP "ShankCornerR"; owner ruling 2026-11-23,
# tool audit Q9), the 1/8 in end mill's radius.
requirement(
    "shank_left_flank",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), SHANK_WIDTH / 2.0),),
    requirements=("plane", "basic_from_a"),
    fields={
        "plane": (_plane("x", -SHANK_WIDTH / 2.0), (*_FRAME, (_SPEC, "SHANK_WIDTH"))),
        "datum": ("B", ((_SELF, "DATUM_B_EDGE"),)),
        "basic_from_a": (
            SHANK_WIDTH / 2.0,
            ((_SPEC, "SHANK_WIDTH"), (_SELF, "DATUM_B_FROM_A_TEXT_XY")),
        ),
    },
)
requirement(
    "shank_right_flank",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), SHANK_WIDTH / 2.0),),
    requirements=("width", "corner_r"),
    fields={
        "plane": (_plane("x", SHANK_WIDTH / 2.0), (*_FRAME, (_SPEC, "SHANK_WIDTH"))),
        "width": (
            limits(SHANK_WIDTH, _P["ShankWidthDim"], unit=UNIT),
            ((_SPEC, "SHANK_WIDTH"), (_SPEC, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "width_nominal": (SHANK_WIDTH, ((_SPEC, "SHANK_WIDTH"),)),
        "width_from": ("shank_left_flank", ((_SELF, "FRONT_KEEP"),)),
        "corner_r": (
            limits(SHANK_CORNER_R, _P["ShankCornerR"], unit=UNIT),
            ((_NOTES, "SHANK_CORNER_R"), (_SPEC, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "corner_r_nominal": (SHANK_CORNER_R, ((_NOTES, "SHANK_CORNER_R"),)),
        "corner_count": (SHANK_CORNER_COUNT, ((_NOTES, "DIMENSION_PREFIXES"),)),
        "corner_callout": (SHANK_CORNER_CALLOUT, ((_SELF, "FRONT_CALLOUTS"),)),
    },
    precision={"width": _P["ShankWidthDim"], "corner_r": _P["ShankCornerR"]},
)
# The ring's outside, 1.61 (FRONT_KEEP "RingOuterDia"), concentric with the
# strap bore.
requirement(
    "ring",
    kind="boss",
    faces=(CylinderFace(RING_OUTER_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, 0.0], _FRAME),
        "axis": (_Z, _FRAME),
        "dia": (
            limits(RING_OUTER_DIA, _P["RingOuterDia"], unit=UNIT),
            ((_SPEC, "RING_OUTER_DIA"), (_SPEC, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "dia_nominal": (RING_OUTER_DIA, ((_SPEC, "RING_OUTER_DIA"),)),
        # Covered material, for the stock check: no face bounds Y, and the
        # ring is the widest across X.
        "extent_x": (
            [-RING_OUTER_RADIUS, RING_OUTER_RADIUS],
            ((_SPEC, "RING_OUTER_RADIUS"),),
        ),
        "extent_y": (
            [-RING_OUTER_RADIUS, RING_OUTER_RADIUS],
            ((_SPEC, "RING_OUTER_RADIUS"),),
        ),
    },
    precision={"dia": _P["RingOuterDia"]},
)
# The fork's outside: its flanks .39 apart with the full-round crown on the
# pin (FRONT_KEEP "ForkWidthDim", FULL R) and the boss's underside .71 below
# the crown top (DETAIL_KEEP "ForkBossLength"). The overall length, ring
# bottom to crown top, is a reference (OVERALL_TEXT_XY).
requirement(
    "fork",
    kind="profile",
    faces=(
        PlanarFace((1.0, 0.0, 0.0), FORK_WIDTH / 2.0),
        PlanarFace((-1.0, 0.0, 0.0), FORK_WIDTH / 2.0),
        CylinderFace(FORK_WIDTH),
        PlanarFace((0.0, -1.0, 0.0), -FORK_BASE_Y),
    ),
    requirements=("width", "boss_length"),
    fields={
        "width": (
            limits(FORK_WIDTH, _P["ForkWidthDim"], unit=UNIT),
            ((_SPEC, "FORK_WIDTH"), (_SPEC, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "width_nominal": (FORK_WIDTH, ((_SPEC, "FORK_WIDTH"),)),
        "callout": (FRONT_CALLOUTS["ForkWidthDim"], ((_SELF, "FRONT_CALLOUTS"),)),
        "crown_at": ([0.0, CENTER_DISTANCE, 0.0], ((_SPEC, "CENTER_DISTANCE"),)),
        "boss_length": (
            limits(FORK_TOP_Y - FORK_BASE_Y, _P["ForkBossLength"], unit=UNIT),
            ((_SPEC, "FORK_BASE_BELOW_PIN"), (_SPEC, "UNIT"), (_SELF, "VIEW_C_KEEP")),
        ),
        "boss_length_nominal": (
            FORK_TOP_Y - FORK_BASE_Y,
            ((_SPEC, "FORK_BASE_BELOW_PIN"),),
        ),
        "overall_length_ref": (
            OVERALL_LENGTH,
            ((_SPEC, "FORK_TOP_Y"), (_SPEC, "RING_BOTTOM_Y"), (_SELF, "OVERALL_LENGTH")),
        ),
        # Covered material: the fork from its boss's underside to the crown.
        "extent_x": ([-FORK_WIDTH / 2.0, FORK_WIDTH / 2.0], ((_SPEC, "FORK_WIDTH"),)),
        "extent_y": ([FORK_BASE_Y, FORK_TOP_Y], ((_SPEC, "FORK_BASE_Y"), (_SPEC, "FORK_TOP_Y"))),
    },
    precision={"width": _P["ForkWidthDim"], "boss_length": _P["ForkBossLength"]},
)
# The slot between the tines: its two walls and its floor. The near tine
# .067 +/-.002 from the datum face locates it; the slot .106 +/-.002; the far
# tine the same size from the far face (2X TINE WALL); its depth .58 from the
# crown top; its floor corners at the title block's INSIDE CORNERS R.040 MAX
# (DETAIL_KEEP, DETAIL_CALLOUTS, note 2).
_TINE = limits(TINE_THICKNESS, _P["TineNear"], TINE_BAND)
_VIEW_C_SRC = ((_SELF, "VIEW_C_KEEP"), (_SELF, "VIEW_C_CALLOUTS"))
requirement(
    "fork_slot",
    kind="slot",
    faces=(
        PlanarFace(_Z, -_SLOT_HALF),
        PlanarFace((0.0, 0.0, -1.0), -_SLOT_HALF),
        PlanarFace((0.0, 1.0, 0.0), FORK_CROTCH_Y),
    ),
    requirements=("width", "near_tine", "far_tine", "depth", "corner_radius_max"),
    fields={
        "open_to": ("crown", _FRAME),
        "thru": (True, _VIEW_C_SRC),
        "width": (
            limits(FORK_SLOT_WIDTH, _P["SlotWidth"], FORK_SLOT_BAND),
            ((_SPEC, "FORK_SLOT_WIDTH"), (_SPEC, "FORK_SLOT_BAND"), *_VIEW_C_SRC),
        ),
        "width_nominal": (FORK_SLOT_WIDTH, ((_SPEC, "FORK_SLOT_WIDTH"),)),
        "near_tine": (_TINE, ((_SPEC, "TINE_THICKNESS"), (_SPEC, "TINE_BAND"), *_VIEW_C_SRC)),
        "near_tine_nominal": (TINE_THICKNESS, ((_SPEC, "TINE_THICKNESS"),)),
        "near_tine_from": ("datum_face", _VIEW_C_SRC),
        "far_tine": (_TINE, ((_SPEC, "TINE_THICKNESS"), (_SPEC, "TINE_BAND"), *_VIEW_C_SRC)),
        "far_tine_nominal": (TINE_THICKNESS, ((_SPEC, "TINE_THICKNESS"),)),
        "far_tine_from": ("fork_far_face", _VIEW_C_SRC),
        "depth": (
            limits(FORK_TOP_Y - FORK_CROTCH_Y, _P["SlotDepth"], unit=UNIT),
            ((_SPEC, "FORK_CROTCH_BELOW_PIN"), (_SPEC, "UNIT"), *_VIEW_C_SRC),
        ),
        "depth_nominal": (FORK_TOP_Y - FORK_CROTCH_Y, ((_SPEC, "FORK_CROTCH_BELOW_PIN"),)),
        "depth_from": ("fork", _VIEW_C_SRC),
        "corner_radius_max": (
            inside_corner_radius_mm(unit=UNIT),
            (("_printed_tolerance", "inside_corner_radius_mm"), (_SPEC, "UNIT")),
        ),
        "tine_callout": (VIEW_C_CALLOUTS["TineNear"], _VIEW_C_SRC),
        "width_callout": (VIEW_C_CALLOUTS["SlotWidth"], _VIEW_C_SRC),
    },
    precision={
        "width": _P["SlotWidth"],
        "near_tine": _P["TineNear"],
        "far_tine": _P["TineNear"],
        "depth": _P["SlotDepth"],
    },
)
# The strap bore (datum A): 1.213 +.005/.000, Ra, running on the cam
# (FRONT_KEEP "StrapBoreDia").
requirement(
    "strap_bore",
    kind="hole",
    faces=(surface_finish_by_key(SURFACE_FINISHES, "strap_bore").face,),
    requirements=("dia", "thru", "finish_ra", "process", "mouth_chamfer"),
    fields={
        "at": ([0.0, 0.0, 0.0], _FRAME),
        "axis": (_Z, _FRAME),
        "dia": (
            limits(RING_BORE_DIA, _P["StrapBoreDia"], RING_BORE_DIA_BAND),
            ((_SPEC, "RING_BORE_DIA"), (_SPEC, "RING_BORE_DIA_BAND"), (_SELF, "FRONT_KEEP")),
        ),
        "nominal_dia": (RING_BORE_DIA, ((_SPEC, "RING_BORE_DIA"),)),
        "thru": (True, ((_SELF, "FRONT_CALLOUTS"),)),
        "process": ("bore", ((_SELF, "FRONT_CALLOUTS"),)),
        "finish_ra": (MACHINED_UM, ((_SPEC, "SURFACE_FINISHES"),)),
        "datum": ("A", ((_SELF, "DATUM_A_EDGE"),)),
        "callout": (FRONT_CALLOUTS["StrapBoreDia"], ((_SELF, "FRONT_CALLOUTS"),)),
        "mouth_chamfer": (
            list(RING_BORE_CHAMFER_LIMITS),
            ((_SEAT, "RING_BORE_CHAMFER_LIMITS"), (_SELF, "FRONT_CALLOUTS")),
        ),
        "mouth_chamfer_nominal": (RING_BORE_CHAMFER, ((_SEAT, "RING_BORE_CHAMFER"),)),
        "mouth_chamfer_ends": ("both", ((_SELF, "FRONT_CALLOUTS"),)),
        "mouth_chamfer_clears": (CAM_ROOT_R_MAX, ((_ROOT, "CAM_ROOT_R_MAX"),)),
    },
    precision={
        "dia": _P["StrapBoreDia"],
        "finish_ra": 1,
        "mouth_chamfer": RING_BORE_CHAMFER_PLACES,
    },
)
# The reamed press hole through both tines on the rod axis: the .0775
# reamer's size, no band, and REAM THRU / SEE NOTE 1 (owner ruling
# 2026-11-24, fit audit question 3), at the BASIC centre distance from A and
# .16 BASIC from B, inside a diameter-.014 position zone to A and B. "dia" is
# the spec's ANALYSIS band (what the reamer is modelled to cut), not a
# printed limit.
requirement(
    "pin_hole",
    kind="hole",
    faces=(CylinderFace(PIN_HOLE_DIA),),
    requirements=("dia", "thru", "process", "position_dia"),
    fields={
        "at": ([0.0, CENTER_DISTANCE, 0.0], ((_SPEC, "CENTER_DISTANCE"),)),
        "axis": (_Z, _FRAME),
        "dia": (
            list(PIN_HOLE_LIMITS),
            ((_SPEC, "PIN_HOLE_LIMITS"), (_SELF, "FRONT_KEEP")),
        ),
        "nominal_dia": (PIN_HOLE_DIA, ((_SPEC, "PIN_HOLE_DIA"),)),
        "thru": (True, ((_SELF, "FRONT_CALLOUTS"),)),
        "process": ("ream", ((_SELF, "FRONT_CALLOUTS"),)),
        "callout": (FRONT_CALLOUTS["PinHoleDia"], ((_SELF, "FRONT_CALLOUTS"),)),
        "press_fit_on": (PIN_NUMBER, ((_NOTES, "PIN_NUMBER"),)),
        "basic_from_a": (
            CENTER_DISTANCE,
            ((_SPEC, "CENTER_DISTANCE"), (_SELF, "CENTRE_DISTANCE_PLACES")),
        ),
        "basic_from_b": (
            SHANK_WIDTH / 2.0,
            ((_SPEC, "SHANK_WIDTH"), (_SELF, "PIN_OFFSET_TEXT_XY")),
        ),
        "position_dia": (
            _PIN_POSITION_MM,
            ((_SPEC, "GEOMETRIC_TOLERANCES_MM"), (_SPEC, "GEOMETRIC_TOLERANCES_IN")),
        ),
        "position_datums": (["A", "B"], ((_SELF, "build"),)),
    },
    precision={"dia": _P["PinHoleDia"]},
)


def _add_view_c_arrow(adapter: Any, front: Any) -> None:
    """VIEW C's level letter arrow on the front view, running east (+X) toward
    the rod's left side to match the *Left projection (rule 9)."""
    text_xy, tip_xy = VIEW_C_ARROW
    label = f"view {VIEW_C_LETTER} viewing arrow"
    note = add_leader_note(
        adapter,
        VIEW_C_LETTER,
        text_xy=text_xy,
        attach_xy=tip_xy,
        view=front,
        label=label,
    )
    points = square_view_arrow(
        adapter,
        note,
        text_xy=text_xy,
        tip_xy=tip_xy,
        axis=1,
        label=label,
        letter_height=VIEW_LETTER_HEIGHT,
    )
    if points[0] >= tip_xy[0]:
        raise RuntimeError(f"{label} does not run east onto the view: leader {points}")


def _break_and_place_view_c(
    adapter: Any,
    view_c: Any,
    view_c_annotations: list[Any],
    overall: Any,
) -> list[Any]:
    """Break VIEW C horizontally across the uniform shank, centre the broken
    outline on VIEW_C_CENTER, and place every side dimension in broken-view
    sheet coordinates."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    view = _early_bound(view_c, "IView")
    name = view_name(adapter, view_c)
    bot_xy, top_xy = model_points_in_view(
        adapter,
        view_c,
        (
            (0.0, VIEW_C_BREAK_BOT_MM / 1000.0, 0.0),
            (0.0, VIEW_C_BREAK_TOP_MM / 1000.0, 0.0),
        ),
        label="VIEW C break lines",
        names=("break bottom", "break top"),
    )
    origin = tuple(float(value) for value in view.Position)
    if len(origin) != 2:
        raise RuntimeError(f"VIEW C has invalid position before break: {origin}")
    pos1 = bot_xy[1] - origin[1]
    pos2 = top_xy[1] - origin[1]
    if not drawing.ActivateView(name):
        raise RuntimeError(f"failed to activate {name!r} for break")
    draw.ClearSelection2(True)
    if not draw.Extension.SelectByID2(
        name, "DRAWINGVIEW", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(f"failed to select {name!r} for break")
    break_line = view.InsertBreak3(
        VIEW_C_BREAK_ORIENTATION,
        pos1,
        pos2,
        VIEW_C_BREAK_STYLE,
        1,
        True,
    )
    if break_line is None:
        raise RuntimeError("InsertBreak3 returned None on VIEW C")
    break_line = _early_bound(break_line, "IBreakLine")
    view.BreakLineGap = VIEW_C_BREAK_GAP
    if not bool(view.IsBroken()):
        draw.ClearSelection2(True)
        if not draw.Extension.SelectByID2(
            name, "DRAWINGVIEW", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
        ):
            raise RuntimeError(f"failed to select {name!r} for BreakView")
        drawing.BreakView()
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    view.UpdateViewDisplayGeometry()
    if not bool(view.IsBroken()):
        raise RuntimeError("VIEW C is not broken after BreakView")
    outline = tuple(float(value) for value in view.GetOutline())
    position = tuple(float(value) for value in view.Position)
    if len(outline) != 4 or len(position) != 2:
        raise RuntimeError("broken VIEW C has invalid bounds")
    # IView.GetOutline() pads all four sides of a view box equally (~5.6 mm).
    # Subtract the X padding (measured from the known 2:1 fork width) to check
    # the true broken geometry height.
    outline_pad = (outline[2] - outline[0]) - FORK_THICKNESS * _VIEW_C_MM
    broken_height = (outline[3] - outline[1]) - outline_pad
    _telemetry.info(
        f"VIEW C break: pos=({pos1:.5f}, {pos2:.5f}), "
        f"readback=({float(break_line.GetPosition(0)):.5f}, "
        f"{float(break_line.GetPosition(1)):.5f}), "
        f"outline={outline}, pad={outline_pad:.5f} m, "
        f"broken_height={broken_height:.5f} m "
        f"(expected {VIEW_C_BROKEN_HEIGHT:.5f} m)"
    )
    if abs(broken_height - VIEW_C_BROKEN_HEIGHT) > VIEW_C_HEIGHT_TOL_M:
        raise RuntimeError(
            f"broken VIEW C height {broken_height:.5f} m differs from expected "
            f"{VIEW_C_BROKEN_HEIGHT:.5f} m"
        )
    target = [
        position[axis] + VIEW_C_CENTER[axis] - (outline[axis] + outline[axis + 2]) / 2.0
        for axis in range(2)
    ]
    if not view.SetViewPosition(double_array(target), False):
        raise RuntimeError("failed to centre broken VIEW C")
    draw.EditRebuild3()
    view.UpdateViewDisplayGeometry()
    settled = tuple(float(value) for value in view.GetOutline())
    centre = ((settled[0] + settled[2]) / 2.0, (settled[1] + settled[3]) / 2.0)
    if math.dist(centre, VIEW_C_CENTER) > VIEW_C_PLACEMENT_TOL_M:
        raise RuntimeError(
            f"broken VIEW C settled at {centre}, expected {VIEW_C_CENTER}"
        )
    repositioned = curate_dimensions(
        adapter, view_c_annotations, reposition=dict(VIEW_C_KEEP)
    )
    overall_ann = _early_bound(overall.GetAnnotation(), "IAnnotation")
    if not overall_ann.SetPosition2(*OVERALL_TEXT_XY, 0.0):
        raise RuntimeError("failed to position overall length after VIEW C break")
    rebuild_drawing(adapter, label="broken VIEW C dimensions")
    hidden = [
        dimension_name(adapter, annotation)
        for annotation in repositioned
        if int(_read_member(_early_bound(annotation, "IAnnotation"), "Visible"))
        in (2, 3)
    ]
    if hidden:
        raise RuntimeError(f"VIEW C break hid dimensions: {hidden}")
    return repositioned


def _label_view_c(adapter: Any, view_c: Any) -> None:
    """Attach VIEW C's caption (name and 2:1 scale) to VIEW C (rule 9)."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    name = view_name(adapter, view_c)
    if not drawing.ActivateView(name):
        raise RuntimeError(f"failed to activate {name!r} for its label")
    if add_note(adapter, VIEW_C_LABEL_TEXT, *VIEW_C_LABEL_XY) is None:
        raise RuntimeError("failed to add VIEW C label note")
    want = " ".join(VIEW_C_LABEL_TEXT.split())
    notes = tuple(_read_member(_early_bound(view_c, "IView"), "GetNotes") or ())
    texts = [
        " ".join(str(_early_bound(note, "INote").GetText() or "").split())
        for note in notes
    ]
    if want not in texts:
        raise RuntimeError(f"VIEW C label did not land in {name!r}: {texts}")


def _land_shank_corner_leader(adapter: Any, annotations: list[Any]) -> None:
    """Carry ShankCornerR's leader onto the corner it measures.

    SolidWorks ends a radial leader at the circle point facing its text and
    does not carry it through the centre; the 4X R.065 text stands up-right
    of the ring, off the corner's arc, so the arrow met the circle in air
    (farm r1 of #3445). ``ArcExtensionLineOrOppositeSide`` True draws the
    arc's extension out to that point (draw_mg_magnifying_vertical_rod's
    relief roots)."""
    found = [a for a in annotations if dimension_name(adapter, a) == "ShankCornerR"]
    if len(found) != 1:
        raise RuntimeError(f"expected one ShankCornerR dimension, found {len(found)}")
    annotation = _early_bound(found[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    if bool(display.Diametric):
        raise RuntimeError("the imported shank corner radius is not radial")
    display.ArcExtensionLineOrOppositeSide = True
    if not bool(display.ArcExtensionLineOrOppositeSide):
        raise RuntimeError("ShankCornerR refused its arc extension line")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open connecting-rod source", adapter.open_model(str(SOURCE)))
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
            "Manufacturing Notes",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Isometric View Note",
            "Manufacturing Notes",
        ),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("ch-connecting-rod"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Connecting Rod Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "connecting rod; 1018 steel; fork and cam strap",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(1, 1))
    # VIEW C: the left side view (*Left) at 2:1, broken horizontally across the
    # uniform shank after model dimensions and overall silhouettes attach, so
    # the fork's left outer datum face, the shank (.05 / .13) and the ring
    # (.035 +/-.002 / .170 +/-.002) all read together in one enlarged view.
    view_c = place_view(
        adapter, str(SOURCE), "*Left", *VIEW_C_CENTER, scale=VIEW_C_SCALE
    )
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 2))
    for view in (front, view_c, iso):
        set_hidden_lines_removed(adapter, view)

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    view_c_annotations = curate_view_dimensions(
        adapter,
        view_c,
        keep=VIEW_C_KEEP,
        view_label="VIEW C",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # The bands import with their named model dimensions, at the part's
    # places; the drawing owns only the callout text beneath them.
    assert_imported_precision(
        adapter,
        front_annotations,
        DRAWING_PRECISION["PinHoleProfile"],
    )
    assert_imported_precision(
        adapter, front_annotations, DRAWING_PRECISION["ShankCorners"]
    )
    assert_imported_precision(
        adapter, view_c_annotations, _kept_precision(VIEW_C_KEEP)
    )
    set_dimension_callouts(adapter, front_annotations, FRONT_CALLOUTS)
    set_dimension_callouts(adapter, view_c_annotations, VIEW_C_CALLOUTS)
    # Native, both ring diameters ran rim to rim through the bore's centre and
    # crossed there, under datum A's leader (#982 review r2): one arrow each on
    # the rim nearest its text keeps the bore clear.
    for name in NEAR_SIDE_DIAMETERS:
        matches = [
            annotation
            for annotation in front_annotations
            if dimension_name(adapter, annotation) == name
        ]
        if len(matches) != 1:
            raise RuntimeError(f"expected one {name} dimension, found {len(matches)}")
        set_near_side_diameter(matches[0], f"ring {name}")
    _land_shank_corner_leader(adapter, front_annotations)
    rebuild_drawing(adapter, label="ring diameters' and shank corner leaders")
    # Two tines and the slot set the fork over the tines: it prints as a
    # reference.
    fork_thick = [
        annotation
        for annotation in view_c_annotations
        if dimension_name(adapter, annotation) == "ForkThick"
    ]
    if len(fork_thick) != 1:
        raise RuntimeError("VIEW C does not carry exactly one fork thickness")
    set_reference_dimension(adapter, fork_thick[0], label="fork over the tines")
    # Overall length, ring bottom to crown top: picked on the unbroken VIEW C's
    # horizontal silhouettes before the break so SolidWorks keeps the true
    # unbroken 7.23 in length across the break.
    picks = model_points_in_view(
        adapter,
        view_c,
        [
            tuple(v / 1000.0 for v in point)
            for point in (OVERALL_BOTTOM_MM, OVERALL_TOP_MM)
        ],
        label="overall length picks",
        names=tuple(OVERALL_FACES),
    )
    silhouettes = face_silhouettes_through(
        adapter,
        view_c,
        {
            key: (face, xy)
            for (key, face), xy in zip(OVERALL_FACES.items(), picks, strict=True)
        },
        label="overall length",
    )
    ends = tuple(silhouettes[key] for key in OVERALL_FACES)
    end_faces = tuple(_silhouette_face(end, label="overall length") for end in ends)
    overall = add_edge_dimension(
        adapter,
        view_c,
        p0=picks[0],
        p1=picks[1],
        text_xy=OVERALL_TEXT_XY,
        label="overall length",
        orientation="vertical",
        entity_type="SILHOUETTE",
        entities=ends,
    )
    assert_dimension_measures(
        adapter,
        overall,
        expected_mm=OVERALL_LENGTH,
        label="overall length",
        entities=ends,
        entity_types=("SILHOUETTE", "SILHOUETTE"),
        picked_faces=end_faces,
    )
    overall = _early_bound(overall, "IDisplayDimension")
    set_reference_dimension(adapter, overall.GetAnnotation(), label="overall length")
    _break_and_place_view_c(adapter, view_c, view_c_annotations, overall)
    _label_view_c(adapter, view_c)

    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to front view")

    # Centre distance: ring bore edge to the rocker-pin bore edge (SolidWorks
    # dimensions circle edges centre-to-centre); box it BASIC.  Pick each bore's
    # LEFT rim -- the pin bore is tiny and sits inside the fork crown, so a TOP
    # pick snapped to the crown arc (read 145.07); the left rim is on the pin
    # circle, clear of the wider crown.
    ring_rim = _sheet_xy(-RING_BORE_DIA / 2.0, 0.0)
    # The strap bore's own rim, by its radius: the mouth chamfers ring it with
    # a second circle .010 out on this 1:1 view, .25 mm from every pick on
    # the bore (ch_connecting_rod_ring_seat_spec), so the centre distance,
    # datum A, datum B's offset and the bore's finish take the edge itself
    # and keep their sheet points only as landings.
    bore_edge = visible_circle_edge(adapter, front, RING_BORE_DIA)
    pin_rim = _sheet_xy(-_PIN_HOLE_DIA / 2.0, CENTER_DISTANCE)
    centre_distance = add_edge_dimension(
        adapter,
        front,
        p0=ring_rim,
        p1=pin_rim,
        text_xy=CENTRE_DISTANCE_TEXT_XY,
        label="rod centre distance",
        entities=(bore_edge, None),
    )
    assert_dimension_measures(
        adapter,
        centre_distance,
        expected_mm=CENTER_DISTANCE,
        label="rod centre distance",
    )
    # A sheet-made dimension takes the document's two places (6.24, .005 in
    # off the closure, most of the pin's Ø.014 zone's radius); it prints at
    # CENTRE_DISTANCE_PLACES, read back.
    set_dimension_display_precision(
        adapter,
        "front view",
        "rod centre distance",
        CENTRE_DISTANCE_PLACES,
        display=centre_distance,
    )
    set_basic_dimension(adapter, centre_distance, label="rod centre distance")

    # Datum A on the strap bore axis (picked at 5 o'clock, the tag below the
    # ring), Ra on the bore at 3 o'clock, and a position FCF tying the rocker
    # pin hole to A.
    add_datum_feature(
        adapter,
        front,
        entity=bore_edge,
        leader_attach_xy=DATUM_A_EDGE,
        symbol_xy=DATUM_A_SYMBOL,
        datum="A",
        label="strap bore axis",
    )
    # Datum B: the shank's left flank.  A alone leaves rotation about the bore
    # axis unconstrained, so the pin-hole position (and the centre distance's
    # direction) could not be inspected; B clocks the rod, the .16 BASIC from
    # A places B, and the .16 BASIC from B places the pin on the shank
    # centreline.
    add_datum_feature(
        adapter,
        front,
        edge_xy=DATUM_B_EDGE,
        symbol_xy=DATUM_B_SYMBOL,
        datum="B",
        label="shank left flank",
    )
    # Both .16 BASICs run from the flank to a circle's CENTRE (datum A's bore,
    # the pin's axis), set explicitly rather than left to the arc condition the
    # pick resolves to. Value-only: both picks are coordinate hits.
    datum_b_offset = add_edge_dimension(
        adapter,
        front,
        # The bore's edge first: picked second, after the flank's coordinate
        # hit (where datum B's tag stands), it read back as the selection's
        # third object (farm run 20261129T175635552Z); first, as the centre
        # distance takes it, it is the only one.
        p0=ring_rim,
        p1=DATUM_B_EDGE,
        text_xy=DATUM_B_FROM_A_TEXT_XY,
        label="datum B from datum A",
        entities=(bore_edge, None),
        orientation="horizontal",
    )
    set_arc_endpoints_to_center(adapter, datum_b_offset, label="datum B from datum A")
    assert_dimension_measures(
        adapter,
        datum_b_offset,
        expected_mm=SHANK_WIDTH / 2.0,
        label="datum B from datum A",
    )
    set_basic_dimension(adapter, datum_b_offset, label="datum B from datum A")
    pin_offset = add_edge_dimension(
        adapter,
        front,
        p0=DATUM_B_EDGE,
        p1=pin_rim,
        text_xy=PIN_OFFSET_TEXT_XY,
        label="pin C/L from shank flank",
        orientation="horizontal",
    )
    set_arc_endpoints_to_center(adapter, pin_offset, label="pin C/L from shank flank")
    assert_dimension_measures(
        adapter,
        pin_offset,
        expected_mm=SHANK_WIDTH / 2.0,
        label="pin C/L from shank flank",
    )
    set_basic_dimension(adapter, pin_offset, label="pin C/L from shank flank")
    add_surface_finish(
        adapter,
        front,
        entity=bore_edge,
        leader_attach_xy=BORE_FINISH_EDGE,
        symbol_xy=BORE_FINISH_SYMBOL,
        control=surface_finish_by_key(SURFACE_FINISHES, "strap_bore"),
        label="strap bore finish",
        char_height=BORE_FINISH_CHAR_HEIGHT,
    )
    # The position FCF attaches at the reamed pin hole's 3-o'clock rim with a
    # level leader, above the Ø callout's lane.
    pin_fcf_rim = _sheet_xy(_PIN_HOLE_DIA / 2.0, CENTER_DISTANCE)
    add_feature_control_frame(
        adapter,
        front,
        edge_xy=pin_fcf_rim,
        frame_xy=PIN_FCF_XY,
        characteristic="position",
        tolerance=GEOMETRIC_TOLERANCES_IN["rocker pin hole position"],
        datums=("A", "B"),
        diameter=True,
        label="rocker pin hole position",
    )
    _add_view_c_arrow(adapter, front)

    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Connecting Rod Manufacturing Drawing",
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

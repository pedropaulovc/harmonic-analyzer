r"""Create the manufacturing drawing for the transgear disc hub (MHA-PD-17).

The edge view is the ``*Top`` orientation turned a quarter turn so the hub's
axis lies horizontal, as it sits in the lathe (drawing-guidelines.md rule 11 (turned parts read like the lathe)): the hub front
face on the left, the flange and the spigot on the right.  It carries the
turned profile: the four diameters beside their steps, the spigot's, the
flange's and the base step's lengths from the flange's rear face, the
overall (spigot end to hub front) printed to the disc cluster stack's band,
and the flange's rear face and the spigot's end square to the bore, datum A.
Looking down on +Y it sees the radial oil hole end-on, so it also carries
the hole's size, its match-drill callout and the station of the radial
holes' shared axis from the flange's rear face (a hidden reference line on
the base step's O.D.).  The face view is the ``*Back`` orientation (looking
at the hub front) turned to match -- exactly the third-angle LEFT view of
that profile -- so it sits on the profile's axis to its left and carries the
reamed bore (datum A) and the screw holes on their printed bolt circle.
VIEW A, removed below the face view, looks along +Y at the base step from
the -Y side, as the arrow on the face view's horizontal centreline shows: it
sees the set screw's radial tap end-on and carries its drill size under the
thread and its station from the flange's rear face, the edge view's .XXX.
A standard tap through into the bore is fully defined by its callout (rule
9), so no section is cut.

The bore imports its reamer's size with no band; the spigot, made to the
disc's bore, prints in parentheses as a reference.  Decimal-inch sheet
(#290); the model keeps its millimetre nominals.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import math
import sys
import textwrap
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
from _drawing_detail_crop import native_circle_geometry
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimensions,
)
from _drawing_edges import ViewEdge, ViewEdges, scan_view_edges
from _drawing_gdt import add_datum_feature, add_feature_control_frame
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_leader_notes import add_leader_note
from _drawing_leaders import set_near_side_diameter
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_arrow import square_view_arrow
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gear_drawing_entities import visible_circle_edge
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_face_read import face_geometry
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _session import run_build
import _telemetry
import pd_transgear_disc_hub_geometry as _geom
from pd_transgear_disc_hub_geometry import BOLT_CIRCLE_DIA
import pd_transgear_disc_hub_spec as _spec
from pd_transgear_disc_hub_spec import (
    BORE_CALLOUT_BELOW,
    BORE_DATUM,
    BORE_DIA,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    FLANGE_DIA,
    FLANGE_THICK,
    FLANGE_THICK_CALLOUT,
    GEOMETRIC_TOLERANCES_IN,
    HUB_DIA,
    HUB_FRONT_Z,
    HUB_LENGTH_CALLOUT,
    OIL_HOLE_CALLOUT_BELOW,
    SCREW_HOLE_CALLOUT_ABOVE,
    SCREW_HOLE_CALLOUT_BELOW,
    SET_SCREW_CALLOUT_BELOW,
    SET_SCREW_STATION,
    SET_SCREW_TAP_TEXT,
    SET_SCREW_Z,
    SPIGOT_CALLOUT_BELOW,
    SPIGOT_DIA,
    SPIGOT_LENGTH,
    SPIGOT_LENGTH_CALLOUT,
    STACK_TEXT,
    STEP_DIA,
    STEP_LENGTH,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_transgear_disc_hub"]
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

# A Ø.84 × .539 part: 3:1 keeps the #0-80 holes and tap, the #57 oil hole
# and the thin flange legible with three views across the landscape sheet.
SHEET_SCALE = (3.0, 1.0)
VIEW_SCALE = (3, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1] / 1000.0  # sheet metres per model mm
# *Top turned +90 degrees: model -Z (the hub front) to paper-left, model +X
# up.  *Back turned -90 degrees: model +X up, model +Y (the oil hole) right,
# which is the third-angle left view of that profile.
SIDE_VIEW_ANGLE = math.pi / 2.0
END_VIEW_ANGLE = -math.pi / 2.0
AXIS_Y = 0.165
SIDE_CENTER = (0.225, AXIS_Y)
END_CENTER = (0.090, AXIS_Y)
# Right of the flange's diameter, below the overall's stack callout: the
# view's top-left arc (run 20261028T041908587Z) sat under the callout's
# widest line, so the view drops below that row and steps right of its end.
ISO_CENTER = (0.379, 0.188)
# The part's z span, which every view of its profile centres on.
_Z_MID = (HUB_FRONT_Z + SPIGOT_LENGTH) / 2.0


def _side_x(z_mm: float) -> float:
    """Sheet X of a model-Z station on the edge view (the view centres on the
    part's z span, HUB_FRONT_Z..SPIGOT_LENGTH)."""
    return SIDE_CENTER[0] + (z_mm - _Z_MID) * _S


HUB_FRONT_X = _side_x(HUB_FRONT_Z)
SPIGOT_END_X = _side_x(SPIGOT_LENGTH)
STEP_FRONT_X = _side_x(-STEP_LENGTH)
_STATION_X = _side_x(SET_SCREW_Z)
_FLANGE_R = FLANGE_DIA / 2.0 * _S
_STEP_R = STEP_DIA / 2.0 * _S
_SPIGOT_R = SPIGOT_DIA / 2.0 * _S

# The numbered notes the callouts link (the stack the overall and the
# spigot's length set, and the two fits: the bore's and the spigot's), one
# line each; top-left anchored in the empty field above the face view, left
# of the overall's callout.
_NOTE_WIDTH = 96
# The spigot's root corner, its largest radius on a leader to the corner
# itself (rule 16): the upper corner on the edge view, where the flange's
# rear face meets the spigot.  Under the spigot the Ø.84 flange leaves its
# perpendicularity frame no room for the row beside it, so the row stands
# above: right of the spigot end's extension line, 3.6 mm over the
# spigot Ø's upper extension line, under the flange Ø's and well under the
# spigot length's dimension line, clear above the spigot end's frame.  Its
# leader runs down-left to the corner.
SPIGOT_ROOT_XY = (_side_x(0.0), AXIS_Y + _SPIGOT_R)
SPIGOT_ROOT_TEXT_XY = (SPIGOT_ROOT_XY[0] + 0.0143, SPIGOT_ROOT_XY[1] + 0.0071)


def _numbered(number: int, text: str) -> str:
    return "\n".join(
        textwrap.wrap(
            f"{number}. {text}",
            width=_NOTE_WIDTH,
            subsequent_indent="   ",
            break_on_hyphens=False,
        )
    )


NOTES_TEXT = "\n".join(
    _numbered(number, text) for number, text in _spec.NOTE_TEXTS.items()
)
NOTES_XY = (0.020, 0.262)

# Every size and callout sits outside the silhouettes.
# - Face view: the bolt circle diameter above-left, its arrows on the
#   circle's centreline drawn through the three hole centres (machinist
#   review: with no circle they ended in air; near-side, its shelf ran
#   into the screw holes' callout), the screw-hole size (3X,
#   drilled through the flange, its wall to the rim) above-right, each with
#   its callout under it.  The bore's size and fit hang below-left, one
#   arrow on the bore (near-side): through the centre its line crossed the
#   bolt circle's and ran almost on the vertical centreline (machinist
#   review r6).  SolidWorks lands that arrow on the bore's radius toward the
#   shelf's near end, so the leader runs on the ray from the bore's centre
#   to that end.  Hung below-right, the block's lower-left corner put that
#   ray at about 287 degrees, beside the bolt circle diameter's line, which
#   runs through the centre from its text above-left and leaves at about
#   298 degrees: the two lines ran almost on top of each other through the
#   view (machinist review 2026-11-24, two runs of three; rule 14).
#   Below-left, the near end is the block's lower-right corner, the
#   shoulder, on a ray chosen first (_BORE_LEADER_DEG): the leader leaves
#   the bore down-left, well off the diameter's line, between the
#   210-degree hole and the vertical centreline and clear of both
#   centrelines, the holes' centre marks and datum A's leader.  The block
#   extends left from the shoulder, left of VIEW A and well clear of the
#   title block.  VIEW A's viewing arrow points right onto the flange's
#   rim on the horizontal centreline, left of the view.
# - Edge view: the hub body's and then the base step's diameters inline
#   left of the hub front face, the step's outermost so the body's
#   extension lines end inside it; the spigot's and then the flange's
#   inline right of the spigot's end, the flange's outermost so the
#   spigot's extension lines end inside it, the spigot's callout under its
#   text, clear of the part, the block set a little low between its
#   extension lines to leave the spigot end's frame room above it.  The
#   lengths run from the flange's rear face in rows above the part, the
#   shorter inside: on the first row the radial holes' station, its text
#   left of the base step's extension line in the air before the hub front
#   face's, and the spigot's length, at the title block's row, its text
#   right of the spigot, its whole callout block (the stack note's link)
#   right of the spigot end's extension line (the overall's rises through
#   that row) and so clear of the flange's dimension line; on the second
#   the base step's length, its text between its extension lines; the
#   overall, printed to the disc cluster stack's band, on the third row,
#   outermost, its text and stack callout right of the spigot end's
#   extension line.  Its ends are the spigot's and the hub's +X corners, so
#   from a row above its extension lines rise off the part; from below they
#   ran down across the hub front and the spigot end.  Below the part: the
#   flange's thickness, its text and reach callout wholly right of the
#   flange's extension lines (machinist review: they ran through the text),
#   under the flange's frame; and the oil hole's size with its match-drill
#   callout below-left of the hole, its block ending left of the hole so its
#   leader leaves the block's lower-right corner (SolidWorks' shoulder) and
#   rises steeply to the hole through the base step's underside, crossing no
#   dimension (machinist review: from a block centred under the hole the
#   leader left its right end and ran through the flange thickness).
# - The two perpendicularity frames stand right of the spigot's end, each
#   level with its leader's landing so the leader runs square onto its face's
#   line: the flange's below the spigot, between the spigot's and the
#   flange's extension lines; the spigot end's inside the spigot's, between
#   its upper extension line and its diameter's text, left of that
#   dimension's line.
# Estimated (width, height) of the bore's block: the size row, REAM THRU,
# the mouths' chamfer, the fit note's link and the wall row (5.3 mm a row
# with its spacing, 2.73 mm a character on the r1 render of 2026-11-23; the
# chamfer row, 17 characters, is the widest).
BORE_TEXT_BLOCK = (0.0464, 0.0335)
# The bore leader's ray from the face view's centre (degrees counter-
# clockwise from sheet +X) and the shoulder's distance along it: 51 degrees
# off the bolt circle diameter's line, 23 off the vertical centreline and
# 37 off the 210-degree hole; at that reach the block's upper-right corner
# stands well off the flange.
_BORE_LEADER_DEG = 247.0
_BORE_LEADER_REACH = 0.070
_BORE_SHOULDER = (
    END_CENTER[0] + _BORE_LEADER_REACH * math.cos(math.radians(_BORE_LEADER_DEG)),
    AXIS_Y + _BORE_LEADER_REACH * math.sin(math.radians(_BORE_LEADER_DEG)),
)
END_KEEP = {
    "BoltCircleDia": (END_CENTER[0] - 0.030, AXIS_Y + _FLANGE_R + 0.016),
    "ScrewHoleDia": (END_CENTER[0] + 0.036, AXIS_Y + _FLANGE_R + 0.016),
    "BoreDia": (
        _BORE_SHOULDER[0] - BORE_TEXT_BLOCK[0] / 2.0,
        _BORE_SHOULDER[1] + BORE_TEXT_BLOCK[1] / 2.0,
    ),
}
# Estimated (width, height) of the oil hole's (four rows) and the flange
# thickness's (three rows) text blocks (3.5 mm caps, 2.61 mm advance).
OIL_HOLE_TEXT_BLOCK = (0.076, 0.023)
FLANGE_THICK_TEXT_BLOCK = (0.047, 0.017)
# The hub body's and the base step's sizes, one row each, inline in the
# lane between the face view's datum tag and the hub: the body's 5 mm
# clear of the hub's front face, the step's 6 mm left of the body's.
DIA_TEXT_WIDTH = 0.0105
_HUB_DIA_X = HUB_FRONT_X - 0.005 - DIA_TEXT_WIDTH / 2.0
_STEP_DIA_X = _HUB_DIA_X - DIA_TEXT_WIDTH - 0.006
# The length rows above the part, from the flange's Ø's upper extension line.
_LENGTH_ROWS = tuple(AXIS_Y + _FLANGE_R + rise for rise in (0.009, 0.019, 0.030))
_OIL_HOLE_SHOULDER = (_STATION_X - 0.008, AXIS_Y - _FLANGE_R - 0.033)
SIDE_KEEP = {
    "HubDia": (_HUB_DIA_X, AXIS_Y),
    "StepDia": (_STEP_DIA_X, AXIS_Y),
    "SpigotDia": (SPIGOT_END_X + 0.040, AXIS_Y - 0.003),
    # Clear the spigot's whole fit-callout box, not just its dimension line.
    "FlangeDia": (SPIGOT_END_X + 0.083, AXIS_Y),
    "FlangeThick": (
        _side_x(0.0) + 0.004 + FLANGE_THICK_TEXT_BLOCK[0] / 2.0,
        AXIS_Y - _FLANGE_R - 0.014,
    ),
    # Midway between the hub front face's and the base step's extension
    # lines, which rise past this row.
    "SetScrewStation": ((HUB_FRONT_X + STEP_FRONT_X) / 2.0, _LENGTH_ROWS[0]),
    "SpigotLength": (SPIGOT_END_X + 0.026, _LENGTH_ROWS[0]),
    "StepLength": ((STEP_FRONT_X + _side_x(0.0)) / 2.0, _LENGTH_ROWS[1]),
    "HubLength": (SPIGOT_END_X + 0.056, _LENGTH_ROWS[2]),
    "OilHoleDia": (
        _OIL_HOLE_SHOULDER[0] - OIL_HOLE_TEXT_BLOCK[0] / 2.0,
        _OIL_HOLE_SHOULDER[1] + OIL_HOLE_TEXT_BLOCK[1] / 2.0,
    ),
}
# Datum A on the bore's round side, its symbol right of the flange, in the
# lane between the face view and the edge view's diameters: SolidWorks' own
# placement of an axis datum put the tag inside the flange, on the
# lower-left hole (machinist review).  Once the symbol moves, SolidWorks
# re-solves the triangle onto the bore circle on the RADIAL line from the
# bore centre toward the symbol, whatever landing was requested: with the
# symbol at atan2(.015, _FLANGE_R + .014) = 15.95°, a 15° request printed
# at 15.95° (run 20261101T070124857Z), and a 0° request still printed its
# tip there, the readback's nearest point being the triangle's base corner
# 1.4 mm along the tangent (run 20261101T082409337Z).  So the landing is
# requested at that radial projection itself (_datum_a_landing).  The
# leader climbs from it to the symbol above the lower-right hole's centre
# mark, on the bore's round side.
DATUM_A_SYMBOL = (END_CENTER[0] + _FLANGE_R + 0.014, AXIS_Y + 0.015)

# VIEW A, removed: the hub seen along +Y from the -Y side, so the set
# screw's radial tap shows end-on (the edge view sees the oil hole there,
# on +Y).  Projected from the face view along its arrow, it stands as that
# projection would (model +X up, the hub front -Z to the right), so it is
# not rotated; it is at the sheet's 3:1, so its label prints no scale
# (rule 9).  It stands in the free field under the face view, left of the
# oil hole's callout and right of the bore's, over the bottom border.
VIEW_A_LETTER = "A"
VIEW_A_LABEL = f"VIEW {VIEW_A_LETTER}"
VIEW_A_CENTER = (0.100, 0.075)  # where the hub axis at the part's mid-span lands
VIEW_POSITION_TOL_M = 1e-4
# A projected 1 mm step reads off the sheet's axes by less than this.
_VIEW_FRAME_TOL_M = 1e-8


def _view_a_xy(x_mm: float, z_mm: float) -> tuple[float, float]:
    """Sheet point of the model point (``x_mm``, 0, ``z_mm``) on VIEW A
    (model +X up, -Z right, centred on the part's z span)."""
    return VIEW_A_CENTER[0] - (z_mm - _Z_MID) * _S, VIEW_A_CENTER[1] + x_mm * _S


# The label, top-left anchored, 4 mm under the flange's lower rim and set
# left of the view's middle so the tap's leader passes right of it.
VIEW_A_LABEL_XY = (VIEW_A_CENTER[0] - 0.016, VIEW_A_CENTER[1] - _FLANGE_R - 0.004)
# The tap's size (its thread above, the run and its wall below) hangs
# right of the view and under it: the block's lower-left corner is its
# shoulder, and the leader rises from it steeply to the tap, entering
# through the base step's underside short of the step's front corner so it
# crosses neither the hub body's line nor the flange's.
SET_SCREW_TAP_TEXT_BLOCK = (0.038, 0.0235)
_SET_SCREW_TAP_SHOULDER = (VIEW_A_CENTER[0] + 0.011, 0.024)
# The tap's station from the flange's rear face, the same .XXX the edge
# view prints to the oil hole (machinist review, farm run
# 20261130T103659311Z: the tap's axial place stood on no dimension): on a
# row 9 mm over the flange's upper rim, its text right of the tap's
# extension line (the .135 span, 10 mm on the sheet, is about the text's
# own width), over the base step and clear of the face view above.
_VIEW_A_STATION_ROW = VIEW_A_CENTER[1] + _FLANGE_R + 0.009
VIEW_A_KEEP = {
    "SetScrewTapDia": (
        _SET_SCREW_TAP_SHOULDER[0] + SET_SCREW_TAP_TEXT_BLOCK[0] / 2.0,
        _SET_SCREW_TAP_SHOULDER[1] + SET_SCREW_TAP_TEXT_BLOCK[1] / 2.0,
    ),
    "SetScrewTapStation": (
        _view_a_xy(0.0, SET_SCREW_Z)[0] + 0.008,
        _VIEW_A_STATION_ROW,
    ),
}
# The letter arrow on the face view naming VIEW A: on the horizontal
# centreline left of the flange, its tip short of the rim, pointing right
# (the sight along +Y; draw_pd_transgear_feed_pinion's view arrows).
VIEW_LETTER_HEIGHT = 0.005
VIEW_LETTER_WIDTH = 0.0037
VIEW_ARROW_TIP_GAP = 0.0035
VIEW_ARROW_LEADER = 0.009
_VIEW_A_TIP = (END_CENTER[0] - _FLANGE_R - VIEW_ARROW_TIP_GAP, AXIS_Y)
VIEW_A_ARROW = (
    (
        _VIEW_A_TIP[0] - VIEW_ARROW_LEADER - VIEW_LETTER_WIDTH,
        _VIEW_A_TIP[1] + VIEW_LETTER_HEIGHT / 2.0,
    ),
    _VIEW_A_TIP,
)

DIMENSION_CALLOUTS_BELOW = {
    "BoreDia": BORE_CALLOUT_BELOW,
    "ScrewHoleDia": SCREW_HOLE_CALLOUT_BELOW,
    "OilHoleDia": OIL_HOLE_CALLOUT_BELOW,
    "SetScrewTapDia": SET_SCREW_CALLOUT_BELOW,
    "SpigotDia": SPIGOT_CALLOUT_BELOW,
    "SpigotLength": SPIGOT_LENGTH_CALLOUT,
    "HubLength": HUB_LENGTH_CALLOUT,
    "FlangeThick": FLANGE_THICK_CALLOUT,
}
# The tap's thread stands over its drill's size (build_pd_support_bar's
# pivot tap form).
DIMENSION_CALLOUTS_ABOVE = {
    "ScrewHoleDia": SCREW_HOLE_CALLOUT_ABOVE,
    "SetScrewTapDia": SET_SCREW_TAP_TEXT,
}
# The bolt circle's centreline: thin, black, centre-line font (Y14.2), in
# the face view's sketch, straight to the database so no inference snaps it
# onto a hole (draw_ch_connecting_rod's detail fence recipe).
CENTER_LINE_STYLE = 4  # swLineStyles_e.swLineCENTER
CENTER_LINE_WEIGHT = 0  # swLineWeights_e.swLW_THIN

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_pd_transgear_disc_hub: the gear axis on model Z, the flange's rear
# face at z = 0, the spigot toward +Z, the flange, the base step and the hub
# body toward -Z; screw 0° on +X; the set screw's tap on -Y and the oil hole
# on +Y, both at the station from the flange's rear face).  The bore is
# reamed through, datum A; the flange's rear face and the spigot's end are
# square to it; the overall prints the disc cluster stack's band (note 1);
# the flange, the base step, the hub, the spigot's length, the flange
# thickness, the step's length, the station and the bolt circle the title
# block's rows; the screw holes and the tap drill its DRILLED HOLES row.
# The tap's clocking is the face view's: on the horizontal centreline
# (VIEW A's arrow), 90° from the 0° screw hole on the vertical one.  The
# oil hole is match-drilled with MHA-PD-10 at assembly, never by the part's
# traveler.  The hub body and the base step are plain "diameter"s, not
# outside cylinders: the screw holes run past the flange beside the step,
# never along it.  The declarations print nothing.
DRAWING_NOTES = NOTES_TEXT
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_transgear_disc_hub"
_GEOM = "pd_transgear_disc_hub_geometry"
_UNIT = _geom.UNIT
_PLUS_MINUS = {"HubLength": (_spec.HUB_LENGTH_BAND, -_spec.HUB_LENGTH_BAND)}
part_metadata(
    model_sources=(
        (_GEOM, "SPIGOT_LENGTH"),
        "FLANGE_THICK",
        "STEP_LENGTH",
        "HUB_LENGTH",
        "HUB_FRONT_Z",
        "SET_SCREW_Z",
    ),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
    datums={
        BORE_DATUM: (
            {"feature": "bore", "surface": "reamed bore cylinder"},
            ("BORE_DATUM", (_SELF, "DATUM_A_SYMBOL")),
        )
    },
)

requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -HUB_FRONT_Z),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": HUB_FRONT_Z},
            ("HUB_FRONT_Z",),
        ),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
    },
)
# The spigot's end: the overall from the hub front face (note 1) and its
# square to datum A.
requirement(
    "spigot_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), SPIGOT_LENGTH),),
    requirements=("length", "perpendicularity_max"),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": SPIGOT_LENGTH},
            ((_GEOM, "SPIGOT_LENGTH"),),
        ),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
        "length": (
            limits(
                _spec.HUB_LENGTH, _P["HubLength"], _PLUS_MINUS["HubLength"], unit=_UNIT
            ),
            ("HUB_LENGTH", "HUB_LENGTH_BAND", (_SELF, "SIDE_KEEP")),
        ),
        "length_nominal": (_spec.HUB_LENGTH, ("HUB_LENGTH",)),
        "length_from": ("front_face", ((_SELF, "SIDE_KEEP"),)),
        "callout": (HUB_LENGTH_CALLOUT, ("HUB_LENGTH_CALLOUT",)),
        "note": (STACK_TEXT, ("STACK_TEXT", (_SELF, "DRAWING_NOTES"))),
        "perpendicularity_max": (
            _spec.SPIGOT_END_PERPENDICULARITY,
            ("SPIGOT_END_PERPENDICULARITY", "GEOMETRIC_TOLERANCES_IN"),
        ),
        "perpendicularity_datum": (
            BORE_DATUM,
            ("BORE_DATUM", (_SELF, "SPIGOT_END_FRAME")),
        ),
    },
    precision={"length": _P["HubLength"]},
)
# The flange's rear face: it clamps the disc's front face, square to datum A;
# the spigot's length and the flange's thickness run from it.
requirement(
    "flange_rear_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), 0.0),),
    requirements=("perpendicularity_max",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("__frame__",)),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
        "perpendicularity_max": (
            _spec.FLANGE_FACE_PERPENDICULARITY,
            ("FLANGE_FACE_PERPENDICULARITY", "GEOMETRIC_TOLERANCES_IN"),
        ),
        "perpendicularity_datum": (
            BORE_DATUM,
            ("BORE_DATUM", (_SELF, "FLANGE_FACE_FRAME")),
        ),
    },
)
requirement(
    "flange_front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), FLANGE_THICK),),
    requirements=("thickness",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": -FLANGE_THICK},
            ("FLANGE_THICK",),
        ),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
        "thickness": (
            limits(FLANGE_THICK, _P["FlangeThick"], unit=_UNIT),
            ("FLANGE_THICK", (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "thickness_nominal": (FLANGE_THICK, ("FLANGE_THICK",)),
        "thickness_from": ("flange_rear_face", ((_SELF, "SIDE_KEEP"),)),
        "callout": (FLANGE_THICK_CALLOUT, ("FLANGE_THICK_CALLOUT",)),
    },
    precision={"thickness": _P["FlangeThick"]},
)
requirement(
    "flange",
    kind="outside_cylinder",
    faces=(CylinderFace(FLANGE_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
        "dia": (
            limits(FLANGE_DIA, _P["FlangeDia"], unit=_UNIT),
            ("FLANGE_DIA", (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (FLANGE_DIA, ("FLANGE_DIA",)),
        "length_nominal": (FLANGE_THICK, ("FLANGE_THICK",)),
    },
    precision={"dia": _P["FlangeDia"]},
)
# The spigot: made to the MHA-PD-06 disc's reamed bore (its size REF, the
# clearance in that bore the requirement, note 3), its root sharp, its
# length from the flange's rear face at the title block's row.
requirement(
    "spigot",
    kind="outside_cylinder",
    faces=(CylinderFace(SPIGOT_DIA),),
    requirements=("dia_ref", "diametral_clearance", "length", "root_radius_max"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia_ref": (
            SPIGOT_DIA,
            ((_GEOM, "SPIGOT_DIA"), "REFERENCE_DIMENSIONS", (_SELF, "SIDE_KEEP")),
        ),
        "diametral_clearance": (
            list(_geom.SPIGOT_CLEARANCE),
            ((_GEOM, "SPIGOT_CLEARANCE"), "SPIGOT_NOTE_TEXT"),
        ),
        "length": (
            limits(SPIGOT_LENGTH, _P["SpigotLength"], unit=_UNIT),
            ((_GEOM, "SPIGOT_LENGTH"), (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "length_nominal": (SPIGOT_LENGTH, ((_GEOM, "SPIGOT_LENGTH"),)),
        "length_end": ("flange_rear_face", ((_SELF, "SIDE_KEEP"),)),
        "length_callout": (SPIGOT_LENGTH_CALLOUT, ("SPIGOT_LENGTH_CALLOUT",)),
        "length_note": (STACK_TEXT, ("STACK_TEXT", (_SELF, "DRAWING_NOTES"))),
        "root_radius_max": (
            _spec.CORNER_RADIUS_MAX,
            ("CORNER_RADIUS_MAX", "SPIGOT_ROOT_CALLOUT", (_SELF, "SPIGOT_ROOT_XY")),
        ),
        "mate": ("MHA-PD-06", ("DISC_NUMBER", "SPIGOT_CALLOUT_BELOW")),
        "fit": ("clearance", ("SPIGOT_NOTE_TEXT",)),
        "callout": (SPIGOT_CALLOUT_BELOW, ("SPIGOT_CALLOUT_BELOW",)),
        "note": (_spec.SPIGOT_NOTE_TEXT, ("SPIGOT_NOTE_TEXT", (_SELF, "DRAWING_NOTES"))),
    },
    precision={"dia_ref": _P["SpigotDia"], "length": _P["SpigotLength"]},
)
# The base step, from its own front face back to the flange's front face:
# it carries the radial tap and the oil hole; its length, its front face's
# distance from the flange's rear face, is read from ``at`` (hub_body's way).
requirement(
    "step",
    kind="diameter",
    faces=(CylinderFace(STEP_DIA),),
    requirements=("dia", "length"),
    fields={
        "at": ([0.0, 0.0, _spec.STEP_FRONT_Z], ("STEP_FRONT_Z",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            limits(STEP_DIA, _P["StepDia"], unit=_UNIT),
            ("STEP_DIA", (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (STEP_DIA, ("STEP_DIA",)),
        "length": (
            limits(STEP_LENGTH, _P["StepLength"], unit=_UNIT),
            ("STEP_LENGTH", (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "length_nominal": (STEP_LENGTH, ("STEP_LENGTH",)),
        "length_from": ("flange_rear_face", ((_SELF, "SIDE_KEEP"),)),
    },
    precision={"dia": _P["StepDia"], "length": _P["StepLength"]},
)
# The hub body, from the base step's front face to the hub front face.
requirement(
    "hub_body",
    kind="diameter",
    faces=(CylinderFace(HUB_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, HUB_FRONT_Z], ("HUB_FRONT_Z",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            limits(HUB_DIA, _P["HubDia"], unit=_UNIT),
            ("HUB_DIA", (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (HUB_DIA, ("HUB_DIA",)),
        "length_nominal": (_spec.HUB_BODY_LENGTH, ("HUB_BODY_LENGTH",)),
    },
    precision={"dia": _P["HubDia"]},
)
# The bore, datum A: reamed through, a sliding fit on the MHA-PD-10 boss.
# The sheet prints the reamer's size and no band: ``dia`` and the clearance
# are the ANALYSIS bands (what the reamer is taken to cut, and the boss
# turned to it), which ``dia_basis`` says so no consumer reads them as
# printed limits; a hole's manifest record needs the band.
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(BORE_DIA),),
    requirements=("dia", "wall_min"),
    fields={
        "at": ([0.0, 0.0, SPIGOT_LENGTH], ((_GEOM, "SPIGOT_LENGTH"),)),
        "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
        "dia": (
            limits(BORE_DIA, _P["BoreDia"], _spec.BORE_BAND, unit=_UNIT),
            ("BORE_DIA", "BORE_BAND", (_SELF, "END_KEEP")),
        ),
        "dia_basis": ("analysis", ("BORE_BAND", "BORE_CALLOUT_BELOW")),
        "nominal_dia": (BORE_DIA, ("BORE_DIA",)),
        "thru": (True, ("BORE_CALLOUT_BELOW",)),
        "process": ("ream", ("BORE_CALLOUT_BELOW",)),
        "mate": ("MHA-PD-10", ("SLEEVE_NUMBER", "BORE_NOTE_TEXT")),
        "fit": ("sliding", ("BORE_NOTE_TEXT",)),
        "diametral_clearance": (
            list(_spec.BOSS_CLEARANCE_LIMITS),
            ("BOSS_CLEARANCE_LIMITS",),
        ),
        "wall_min": (
            _spec.DISC.inch_floor_mm(_spec.BORE_WALL_FINISHED_MIN, 3),
            ("BORE_WALL_FINISHED_MIN", "BORE_WALL_TEXT"),
        ),
        "datum": (BORE_DATUM, ("BORE_DATUM", (_SELF, "DATUM_A_SYMBOL"))),
        "callout": (BORE_CALLOUT_BELOW, ("BORE_CALLOUT_BELOW",)),
        "note": (_spec.BORE_NOTE_TEXT, ("BORE_NOTE_TEXT", (_SELF, "DRAWING_NOTES"))),
    },
    precision={"dia": _P["BoreDia"]},
)
# Both bore mouths: 2X .006 MIN X 45° (the bore's callout row), clearing
# the MHA-PD-10 boss's root at the step the spigot seats on; the title
# block's chamfer break caps them.
requirement(
    "bore_mouths",
    kind="chamfer",
    faces=(ConeFace(45.0),),
    requirements=("leg",),
    fields={
        "leg": (
            list(_spec.BORE_MOUTH_CHAMFER_LIMITS),
            ("BORE_MOUTH_CHAMFER_LIMITS", "BORE_CALLOUT_BELOW"),
        ),
        "leg_nominal": (_spec.BORE_MOUTH_CHAMFER, ("BORE_MOUTH_CHAMFER",)),
        "angle_deg": (45.0, ("BORE_MOUTH_CHAMFER_TEXT",)),
        "edge_of": ("bore", ("BORE_CALLOUT_BELOW",)),
        "at_face": (["spigot_end", "front_face"], ("BORE_MOUTH_CHAMFER_TEXT",)),
        "callout": (
            _spec.BORE_MOUTH_CHAMFER_TEXT,
            ("BORE_MOUTH_CHAMFER_TEXT", "BORE_CALLOUT_BELOW"),
        ),
    },
    precision={"leg": _spec.BORE_MOUTH_CHAMFER_PLACES},
)
# The three #0-80 screws' holes (MHA-SH-VN-59), drilled through the flange
# from its rear face, equally spaced on the printed circle; the disc's taps
# are spotted through them at assembly.
for _index, (_x, _y) in enumerate(_geom.screw_centres(), 1):
    requirement(
        f"flange_hole_{_index}",
        kind="hole",
        faces=(CylinderFace(_geom.SCREW_HOLE_DIA, contains_x_mm=_x, contains_y_mm=_y),),
        requirements=("dia", "bolt_circle_dia"),
        fields={
            "at": (
                [_x, _y, 0.0],
                ((_GEOM, "screw_centres"), (_GEOM, "SCREW_ANGLES_DEG")),
            ),
            "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
            "dia": (
                drilled_limits(_geom.SCREW_HOLE_DIA, _P["ScrewHoleDia"], unit=_UNIT),
                ((_GEOM, "SCREW_HOLE_DIA"), (_GEOM, "UNIT"), (_SELF, "END_KEEP")),
            ),
            "nominal_dia": (_geom.SCREW_HOLE_DIA, ((_GEOM, "SCREW_HOLE_DIA"),)),
            "thru": (True, ("SCREW_HOLE_CALLOUT_BELOW",)),
            "process": ("drill", ("SCREW_HOLE_CALLOUT_BELOW",)),
            "bolt_circle_dia": (
                limits(BOLT_CIRCLE_DIA, _P["BoltCircleDia"], unit=_UNIT),
                ((_GEOM, "BOLT_CIRCLE_DIA"), (_GEOM, "UNIT"), (_SELF, "END_KEEP")),
            ),
            "bolt_circle_dia_nominal": (BOLT_CIRCLE_DIA, ((_GEOM, "BOLT_CIRCLE_DIA"),)),
            "angle_deg": (
                _geom.SCREW_ANGLES_DEG[_index - 1],
                ((_GEOM, "SCREW_ANGLES_DEG"), "SCREW_HOLE_CALLOUT_BELOW"),
            ),
            "count": (
                _geom.SCREW_COUNT,
                ((_GEOM, "SCREW_COUNT"), "SCREW_HOLE_CALLOUT_ABOVE"),
            ),
            "mate": ("MHA-SH-VN-59", ("SCREW_NUMBER",)),
            "rim_wall_min": (
                _spec.DISC.inch_floor_mm(_spec.HOLE_TO_RIM_WORST, 3),
                ("HOLE_TO_RIM_WORST", "SCREW_HOLE_RIM_WALL_TEXT"),
            ),
            "callout": (
                f"{SCREW_HOLE_CALLOUT_ABOVE} {SCREW_HOLE_CALLOUT_BELOW}",
                ("SCREW_HOLE_CALLOUT_ABOVE", "SCREW_HOLE_CALLOUT_BELOW"),
            ),
        },
        precision={"dia": _P["ScrewHoleDia"], "bolt_circle_dia": _P["BoltCircleDia"]},
    )
# The set screw's #0-80 tap (VIEW A): radial on -Y, its drill from the base
# step's O.D. through into the bore, at the station from the flange's rear
# face, on the face view's horizontal centreline 90° from the 0° screw hole;
# its least ligament to the step's faces stated under it.
requirement(
    "set_screw_tap",
    kind="threaded_hole",
    faces=(CylinderFace(_spec.SET_SCREW_TAP_DRILL_DIA),),
    requirements=("thread", "dia", "station"),
    fields={
        "at": (
            [0.0, -STEP_DIA / 2.0, SET_SCREW_Z],
            ("STEP_DIA", "SET_SCREW_Z", "SET_SCREW_AZIMUTH_DEG"),
        ),
        "axis": ([0.0, 1.0, 0.0], ("SET_SCREW_AZIMUTH_DEG",)),
        "thread": (
            SET_SCREW_TAP_TEXT,
            ("SET_SCREW_TAP_TEXT", (_SELF, "DIMENSION_CALLOUTS_ABOVE")),
        ),
        "dia": (
            drilled_limits(
                _spec.SET_SCREW_TAP_DRILL_DIA, _P["SetScrewTapDia"], unit=_UNIT
            ),
            ("SET_SCREW_TAP_DRILL_DIA", (_GEOM, "UNIT"), (_SELF, "VIEW_A_KEEP")),
        ),
        "nominal_dia": (_spec.SET_SCREW_TAP_DRILL_DIA, ("SET_SCREW_TAP_DRILL_DIA",)),
        "process": ("drill", ("SET_SCREW_TAP_SPEC",)),
        "into": ("bore", ("SET_SCREW_CALLOUT_BELOW",)),
        "station": (
            limits(SET_SCREW_STATION, _P["SetScrewTapStation"], unit=_UNIT),
            ("SET_SCREW_STATION", (_GEOM, "UNIT"), (_SELF, "VIEW_A_KEEP")),
        ),
        "station_nominal": (SET_SCREW_STATION, ("SET_SCREW_STATION",)),
        "station_from": ("flange_rear_face", ((_SELF, "VIEW_A_KEEP"),)),
        "angle_deg": (
            _spec.SET_SCREW_AZIMUTH_DEG,
            ("SET_SCREW_AZIMUTH_DEG", (_SELF, "VIEW_A_ARROW")),
        ),
        "wall_min": (
            _spec.DISC.inch_floor_mm(min(_spec.SET_SCREW_TAP_TO_STEP_FACES_WORST), 3),
            ("SET_SCREW_TAP_TO_STEP_FACES_WORST", "SET_SCREW_TAP_WALL_TEXT"),
        ),
        "view": (VIEW_A_LABEL, ((_SELF, "VIEW_A_LABEL"),)),
        "callout": (
            f"{SET_SCREW_TAP_TEXT}\n{SET_SCREW_CALLOUT_BELOW}",
            ("SET_SCREW_TAP_TEXT", "SET_SCREW_CALLOUT_BELOW"),
        ),
    },
    precision={"dia": _P["SetScrewTapDia"], "station": _P["SetScrewTapStation"]},
)
# The oil hole: match-drilled with MHA-PD-10 into the bore at assembly
# (MHA-PD-00), on +Y at the set screw's station; no part of this traveler.
requirement(
    "oil_hole",
    kind="hole",
    faces=(CylinderFace(_spec.OIL_HOLE_DIA),),
    requirements=("dia",),
    fields={
        "at": (
            [0.0, STEP_DIA / 2.0, SET_SCREW_Z],
            ("STEP_DIA", "SET_SCREW_Z", "OIL_HOLE_AZIMUTH_DEG"),
        ),
        "axis": ([0.0, -1.0, 0.0], ("OIL_HOLE_AZIMUTH_DEG",)),
        "dia": (
            drilled_limits(_spec.OIL_HOLE_DIA, _P["OilHoleDia"], unit=_UNIT),
            ("OIL_HOLE_DIA", (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (_spec.OIL_HOLE_DIA, ("OIL_HOLE_DIA",)),
        "into": ("bore", ("OIL_HOLE_CALLOUT_BELOW",)),
        "station_nominal": (SET_SCREW_STATION, ("SET_SCREW_STATION",)),
        "station_from": ("flange_rear_face", ((_SELF, "SIDE_KEEP"),)),
        "angle_deg": (_spec.OIL_HOLE_AZIMUTH_DEG, ("OIL_HOLE_AZIMUTH_DEG",)),
        "made_at": ("assembly", ("OIL_HOLE_CALLOUT_BELOW",)),
        "mate": ("MHA-PD-10", ("SLEEVE_NUMBER", "OIL_HOLE_CALLOUT_BELOW")),
        "wall_min": (
            _spec.DISC.inch_floor_mm(min(_spec.OIL_HOLE_TO_STEP_FACES_WORST), 3),
            ("OIL_HOLE_TO_STEP_FACES_WORST", "OIL_HOLE_WALL_TEXT"),
        ),
        "callout": (OIL_HOLE_CALLOUT_BELOW, ("OIL_HOLE_CALLOUT_BELOW",)),
    },
    precision={"dia": _P["OilHoleDia"]},
)


@_telemetry.traced("drawing.disc_hub.bolt_circle_centerline")
def _add_bolt_circle_centerline(adapter: Any, view: Any) -> None:
    """Draw the screw holes' bolt circle as a centreline circle on the face
    view and read its centre and radius back."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    native = _early_bound(view, "IView")
    if not drawing.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate the hub face view for its bolt circle")
    draw.ClearSelection2(True)
    centre = model_point_in_view(
        adapter, view, (0.0, 0.0, HUB_FRONT_Z / 1000.0), label="hub bolt circle centre"
    )
    radius = BOLT_CIRCLE_DIA / 2.0 * _S
    sketch = _early_bound(native.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (centre, (centre[0] + radius, centre[1])):
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        circle = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if circle is None:
        raise RuntimeError("failed to sketch the hub bolt circle centreline")
    placed_centre, placed_radius = native_circle_geometry(
        circle, label="hub bolt circle"
    )
    if math.dist(placed_centre[:2], points[0][:2]) > 1e-9 or not math.isclose(
        placed_radius, math.dist(points[0][:2], points[1][:2]), abs_tol=1e-9
    ):
        raise RuntimeError(
            "the hub bolt circle centreline moved from where it was placed"
        )
    segment = _early_bound(circle, "ISketchSegment")
    # COLORREF black: a view sketch line otherwise prints in the sketch's
    # grey or under-defined blue, which reads as a hidden line.
    segment.Color = 0
    segment.Style = CENTER_LINE_STYLE
    segment.Width = CENTER_LINE_WEIGHT
    font = (int(segment.Color), int(segment.Style), int(segment.Width))
    if font != (0, CENTER_LINE_STYLE, CENTER_LINE_WEIGHT):
        raise RuntimeError(f"hub bolt circle centreline font reads {font!r}")
    draw.ClearSelection2(True)


def _set_near_side_bore(adapter: Any, annotations: list[Any]) -> None:
    """The face view's bore diameter: one arrow on the bore, its leader to
    the block's shelf, no line through the centre."""
    matches = [a for a in annotations if dimension_name(adapter, a) == "BoreDia"]
    if len(matches) != 1:
        raise RuntimeError(f"expected one hub BoreDia dimension, found {len(matches)}")
    set_near_side_diameter(matches[0], "hub bore near-side leader")
    rebuild_drawing(adapter, label="hub bore near-side leader")


def _datum_a_landing(adapter: Any, view: Any) -> tuple[float, float]:
    """The bore circle's point on the ray from the projected bore centre
    toward datum A's symbol: where SolidWorks re-solves the triangle."""
    centre = model_point_in_view(
        adapter, view, (0.0, 0.0, HUB_FRONT_Z / 1000.0), label="hub bore centre"
    )
    dx = DATUM_A_SYMBOL[0] - centre[0]
    dy = DATUM_A_SYMBOL[1] - centre[1]
    reach = math.hypot(dx, dy)
    radius = BORE_DIA / 2.0 * _S
    if not reach > radius:
        raise RuntimeError(f"hub datum A symbol {DATUM_A_SYMBOL!r} is inside the bore")
    return (centre[0] + radius * dx / reach, centre[1] + radius * dy / reach)


# The two perpendicularity frames attach by entity, not by a sheet pick, and
# to the controlled FACE, not to its rim.  A face seen edge-on draws as its
# outer rim, a circle on the hub's axis (model Z) whose projection is the
# face's line; SelectByID2 on such a line found no edge here twice (runs
# 20261002T153039266Z and 20261002T160324403Z, sheet x 0.2346 above and
# below the axis), as it once did on the crankshaft's collar rim (run
# 20261001T035353825Z).  So each frame finds its rim by model geometry, which
# the scan must match exactly once, and takes the one plane of the rim's two
# faces square to the hub axis at the face's station: the rim is also the
# end of a turned diameter, and a frame left on the rim edge (MR #1166 review
# of 6de7230aa) read as controlling the spigot's cylinder, which no cylinder
# can satisfy.  The leader lands on the face's projected line at a model x,
# placed between the rim's projected ends at run time, and the frame stands
# level with the landing, so the leader runs square onto the face's line.
# - Flange rear face, z 0, rim r 10.67: its line spans r 6.06-10.67 each side
#   of the axis.  On +X the 0-degree screw hole's edge on the face projects
#   across r 8.04-9.74 (BC 8.89 +/- 0.85) and the spigot length's extension
#   line rises from the spigot's +X corner along the whole stretch; on -X the
#   120- and 240-degree holes project at r 3.59-5.30, behind the spigot.  The
#   leader lands at x -8.67, 2.00 (6.0 on the sheet) inside the rim, its
#   frame in the band between the spigot's and the flange's extension lines.
# - Spigot end, z 3.66, rim r 6.06: an annulus out from its round bore.
#   Its frame stands inside the spigot's extension
#   lines, its top FRAME_AIR under the upper one; the leader lands level with
#   the frame's middle, at x +4.22, on the annulus at the view's mid-depth
#   and 5.5 on the sheet from the corner the face shares with the spigot's
#   O.D.  The spigot's length and the overall end at its +X corner and print
#   above, so their extension lines rise off the line.
# Each frame stands right of the spigot's end on its landing's side of the
# axis (model +X up: *Top's +X right, turned +90 degrees).
#
# A frame's box, measured on run 20261002T180658288Z: 7.03 tall on the
# sheet, its position its top-left corner, its bent leader leaving its left
# side at mid-height.
FRAME_HEIGHT = 0.00703
FRAME_AIR = 0.002
FRAME_X = SPIGOT_END_X + 0.008
_HUB_AXIS = (0.0, 0.0, 1.0)


@dataclass(frozen=True)
class FaceFrame:
    """A perpendicularity frame on a planar face the edge view shows edge-on:
    the face's station on the hub axis and its outer rim's radius (model mm),
    and the model x its leader lands at on the face's line."""

    label: str
    face_z_mm: float
    rim_radius_mm: float
    landing_x_mm: float

    @property
    def face(self) -> PlanarFace:
        """The controlled face: the plane square to the hub axis at the
        frame's station, facing +Z (toward the spigot's end)."""
        return PlanarFace(normal=_HUB_AXIS, offset_mm=self.face_z_mm)


def frame_position(landing: tuple[float, float]) -> tuple[float, float]:
    """The frame's sheet position for a leader landing at ``landing``: its
    middle level with the landing, so the leader runs square onto the line."""
    return FRAME_X, landing[1] + FRAME_HEIGHT / 2.0


FLANGE_FACE_FRAME = FaceFrame(
    label="flange rear face perpendicularity",
    face_z_mm=0.0,
    rim_radius_mm=FLANGE_DIA / 2.0,
    landing_x_mm=-(FLANGE_DIA / 2.0 - 2.0),
)
SPIGOT_END_FRAME = FaceFrame(
    label="spigot end perpendicularity",
    face_z_mm=SPIGOT_LENGTH,
    rim_radius_mm=SPIGOT_DIA / 2.0,
    landing_x_mm=(_SPIGOT_R - FRAME_AIR - FRAME_HEIGHT / 2.0) / _S,
)
# A rim matches within these of its modelled centre and radius (the part is
# built to the spec's sizes), its axis along the hub's.
_RIM_CENTER_TOL_MM = 1e-4
_RIM_RADIUS_TOL_MM = 1e-4
# Seen edge-on, a rim's +Y point projects onto its line's midpoint; the
# projection is exact to ~1e-9 m.
_EDGE_ON_TOL_M = 1e-6


def face_rim(edges: ViewEdges, frame: FaceFrame) -> ViewEdge:
    """The one visible circle on the hub axis at ``frame``'s face station and
    rim radius; none or several raise, listing every circle the scan holds."""
    centre = (0.0, 0.0, frame.face_z_mm)

    def is_rim(circle: tuple[float, ...]) -> bool:
        offset = sum(abs(a - b) for a, b in zip(circle[:3], centre))
        tilt = 1.0 - abs(sum(a * b for a, b in zip(circle[3:6], _HUB_AXIS)))
        return (
            offset <= _RIM_CENTER_TOL_MM
            and abs(circle[6] - frame.rim_radius_mm) <= _RIM_RADIUS_TOL_MM
            and tilt <= 1e-6
        )

    matches = [item for item in edges.circles if is_rim(item.circle)]
    if len(matches) != 1:
        candidates = "; ".join(
            "r {6:.4f} at ({0:.4f}, {1:.4f}, {2:.4f}) axis ({3:.3f}, {4:.3f}, {5:.3f})".format(
                *item.circle
            )
            for item in edges.circles
        )
        raise RuntimeError(
            f"{frame.label}: expected one visible rim r {frame.rim_radius_mm:g} mm "
            f"at z {frame.face_z_mm:g} mm on the hub axis in the {edges.label!r} "
            f"scan, matched {len(matches)} of {len(edges.circles)} circles: "
            f"{candidates or 'none'}"
        )
    return matches[0]


def controlled_face(rim: ViewEdge, frame: FaceFrame) -> Any:
    """The face ``frame`` controls, of the two its rim joins (the face and the
    turned diameter it ends): the one plane matching ``frame.face``.  Two
    faces with exactly one such plane, or this raises naming each face."""
    adjacent = rim.edge.GetTwoAdjacentFaces2() or ()
    faces = tuple(face for face in adjacent if face is not None)
    geometries = [face_geometry(face) for face in faces]
    matches = [
        geometry.face
        for geometry in geometries
        if geometry is not None and frame.face.matches(geometry)
    ]
    if len(faces) != 2 or len(matches) != 1:
        described = "; ".join(
            "unreadable"
            if geometry is None
            else (
                f"surface {geometry.identity} normal {geometry.outward_normal} "
                f"parameters {tuple(round(value, 6) for value in geometry.parameters)}"
            )
            for geometry in geometries
        )
        raise RuntimeError(
            f"{frame.label}: expected the rim's two faces to hold one plane "
            f"{frame.face!r}, matched {len(matches)} of {len(faces)} faces: "
            f"{described or 'none'}"
        )
    return matches[0]


def face_landing(
    frame: FaceFrame,
    minus_end: tuple[float, float],
    plus_end: tuple[float, float],
) -> tuple[float, float]:
    """Where ``frame``'s leader lands: its model x along the face's projected
    line, from the rim's -X end to its +X end (sheet metres)."""
    t = (frame.landing_x_mm + frame.rim_radius_mm) / (2.0 * frame.rim_radius_mm)
    return (
        minus_end[0] + t * (plus_end[0] - minus_end[0]),
        minus_end[1] + t * (plus_end[1] - minus_end[1]),
    )


def _face_attachment(
    adapter: Any, view: Any, edges: ViewEdges, frame: FaceFrame
) -> tuple[Any, tuple[float, float]]:
    """``frame``'s face and its leader's landing, projected from the face's
    rim at run time; logs where the face's line lies on the sheet."""
    face = controlled_face(face_rim(edges, frame), frame)
    r_m, z_m = frame.rim_radius_mm / 1000.0, frame.face_z_mm / 1000.0
    minus_end, plus_end, side_point = model_points_in_view(
        adapter,
        view,
        ((-r_m, 0.0, z_m), (r_m, 0.0, z_m), (0.0, r_m, z_m)),
        label=f"{frame.label} rim",
        names=("-X end", "+X end", "+Y point"),
    )
    middle = ((minus_end[0] + plus_end[0]) / 2.0, (minus_end[1] + plus_end[1]) / 2.0)
    if math.dist(side_point, middle) > _EDGE_ON_TOL_M:
        raise RuntimeError(
            f"{frame.label}: the face is not edge-on in the edge view: its rim's "
            f"+Y point projects to {side_point}, its line's midpoint is {middle}"
        )
    landing = face_landing(frame, minus_end, plus_end)
    _telemetry.info(
        f"{frame.label} face projects from ({minus_end[0]:.5f}, {minus_end[1]:.5f}) "
        f"at -X to ({plus_end[0]:.5f}, {plus_end[1]:.5f}) at +X; leader lands at "
        f"({landing[0]:.5f}, {landing[1]:.5f}); the layout puts the face at sheet "
        f"x {_side_x(frame.face_z_mm):.5f}"
    )
    return face, landing




def _view_a_frame(
    adapter: Any, view: Any
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """VIEW A's sheet point of the hub axis at the part's mid-span and the
    sheet steps of 1 mm along model +X and +Z."""
    z = _Z_MID / 1000.0
    centre, plus_x, plus_z = model_points_in_view(
        adapter,
        view,
        ((0.0, 0.0, z), (0.001, 0.0, z), (0.0, 0.0, z + 0.001)),
        label="disc hub view A frame",
        names=("hub axis", "plus x", "plus z"),
    )
    return (
        centre,
        (plus_x[0] - centre[0], plus_x[1] - centre[1]),
        (plus_z[0] - centre[0], plus_z[1] - centre[1]),
    )


def _orient_view_a(adapter: Any, view: Any) -> None:
    """Hold VIEW A to its projection from the face view's arrow: model +X up
    the sheet, +Z left (the hub front to the right).  Any turn between +X and
    the sheet's up is taken out and logged; a view still showing +Z to the
    right looks from +Y, the wrong side, and fails."""
    native = _early_bound(view, "IView")
    _, plus_x, plus_z = _view_a_frame(adapter, native)
    turn = math.remainder(
        math.pi / 2.0 - math.atan2(plus_x[1], plus_x[0]), 2.0 * math.pi
    )
    if abs(turn) > 1e-9:
        native.Angle = float(native.Angle) + turn
        rebuild_drawing(adapter, label="disc hub view A turned")
        _telemetry.info(
            f"disc hub view A turned {math.degrees(turn):.3f} deg to stand "
            "model +X up the sheet"
        )
        _, plus_x, plus_z = _view_a_frame(adapter, native)
    if (
        plus_x[1] <= 0.0
        or abs(plus_x[0]) > _VIEW_FRAME_TOL_M
        or plus_z[0] >= 0.0
        or abs(plus_z[1]) > _VIEW_FRAME_TOL_M
    ):
        raise RuntimeError(f"disc hub view A has the wrong frame: {plus_x=}, {plus_z=}")
    _telemetry.info(f"disc hub view A angle={float(native.Angle):.6f} rad")


def _centre_view_a(adapter: Any, view: Any) -> None:
    """Land the hub axis at the part's mid-span on VIEW_A_CENTER, read back
    (draw_ch_rocker_arm_tl_oblique_end_bracket ``_centre_section``)."""
    native = _early_bound(view, "IView")
    for _attempt in range(3):
        centre, _, _ = _view_a_frame(adapter, native)
        shift = (VIEW_A_CENTER[0] - centre[0], VIEW_A_CENTER[1] - centre[1])
        if math.hypot(*shift) <= VIEW_POSITION_TOL_M:
            return
        position = tuple(float(value) for value in native.Position)
        if not native.SetViewPosition(
            double_array([position[0] + shift[0], position[1] + shift[1]]), False
        ):
            raise RuntimeError("failed to centre the disc hub view A")
        rebuild_drawing(adapter, label="disc hub view A centred")
    centre, _, _ = _view_a_frame(adapter, native)
    if math.dist(centre, VIEW_A_CENTER) > VIEW_POSITION_TOL_M:
        raise RuntimeError(f"disc hub view A hub axis sits at {centre}, not {VIEW_A_CENTER}")


def _add_view_a_arrow(adapter: Any, face: Any) -> None:
    """The letter arrow on the face view naming VIEW A, square onto the
    flange's rim along the horizontal centreline: the letter slides in y by
    any miss (_drawing_view_arrow.square_view_arrow)."""
    text_xy, tip_xy = VIEW_A_ARROW
    label = f"view {VIEW_A_LETTER} viewing arrow"
    note = add_leader_note(
        adapter, VIEW_A_LETTER, text_xy=text_xy, attach_xy=tip_xy, view=face, label=label,
    )
    square_view_arrow(
        adapter, note, text_xy=text_xy, tip_xy=tip_xy, axis=1, label=label,
        letter_height=VIEW_LETTER_HEIGHT,
    )


def _precision_of(keep: dict[str, tuple[float, float]]) -> dict[str, int]:
    """The part-authored places of the dimensions one view keeps: each view's
    import proves its own, never another view's."""
    return {name: DRAWING_PRECISION_BY_NAME[name] for name in keep}


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open disc-hub source", adapter.open_model(str(SOURCE)))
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
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
        ),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("pd-transgear-disc-hub"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Transgear Disc Hub Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "transgear disc hub; turned brass hub and flange",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    end = place_view(adapter, str(SOURCE), "*Back", *END_CENTER, scale=VIEW_SCALE)
    side = place_view(adapter, str(SOURCE), "*Top", *SIDE_CENTER, scale=VIEW_SCALE)
    for view, angle, label in (
        (end, END_VIEW_ANGLE, "face view"),
        (side, SIDE_VIEW_ANGLE, "edge view"),
    ):
        native = _early_bound(view, "IView")
        native.Angle = angle
        if abs(math.remainder(float(native.Angle) - angle, 2.0 * math.pi)) > 1e-9:
            raise RuntimeError(f"failed to rotate the disc-hub {label}")
    drawing_model.EditRebuild3()
    view_a = place_view(adapter, str(SOURCE), "*Bottom", *VIEW_A_CENTER, scale=VIEW_SCALE)
    _orient_view_a(adapter, view_a)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    for view in (end, side, view_a, iso):
        set_hidden_lines_removed(adapter, view)
    # Centred after the display change so it cannot shift the ink.
    _centre_view_a(adapter, view_a)

    end_annotations = curate_view_dimensions(
        adapter,
        end,
        keep=END_KEEP,
        view_label="face",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    side_annotations = curate_view_dimensions(
        adapter,
        side,
        keep=SIDE_KEEP,
        view_label="edge",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    view_a_annotations = curate_view_dimensions(
        adapter,
        view_a,
        keep=VIEW_A_KEEP,
        view_label="view A",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*end_annotations, *side_annotations, *view_a_annotations]
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them.
    # Each view proves the names it keeps; every marked name is kept in
    # exactly one view, so the three prove them all.
    for view_annotations, keep in (
        (end_annotations, END_KEEP),
        (side_annotations, SIDE_KEEP),
        (view_a_annotations, VIEW_A_KEEP),
    ):
        assert_imported_precision(adapter, view_annotations, _precision_of(keep))
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS_BELOW)
    set_dimension_callouts(
        adapter, annotations, DIMENSION_CALLOUTS_ABOVE, location="above"
    )
    set_reference_dimensions(adapter, side_annotations, _spec.REFERENCE_DIMENSIONS)
    for view, label in ((end, "face"), (side, "edge"), (view_a, "view A")):
        if not auto_center_marks(adapter, view, holes=True, size=0.0025):
            raise RuntimeError(
                f"failed to add ASME center marks to the hub {label} view"
            )
    # The bore's diameter lands one arrow from below-left (machinist review).
    _set_near_side_bore(adapter, end_annotations)
    # The bolt circle draws as its centreline, the diameter's arrows on it.
    _add_bolt_circle_centerline(adapter, end)
    # Datum A, the bore, on the face view where it shows round.
    add_datum_feature(
        adapter,
        end,
        entity=visible_circle_edge(adapter, end, BORE_DIA),
        symbol_xy=DATUM_A_SYMBOL,
        leader_attach_xy=_datum_a_landing(adapter, end),
        datum=BORE_DATUM,
        label="hub bore axis",
    )
    side_edges = scan_view_edges(side, label="hub edge view rims")
    for frame, key in (
        (FLANGE_FACE_FRAME, "flange rear face perpendicularity to bore"),
        (SPIGOT_END_FRAME, "spigot end perpendicularity to bore"),
    ):
        face, landing = _face_attachment(adapter, side, side_edges, frame)
        add_feature_control_frame(
            adapter,
            side,
            entity=face,
            entity_type="FACE",
            leader_attach_xy=landing,
            frame_xy=frame_position(landing),
            characteristic="perpendicularity",
            tolerance=GEOMETRIC_TOLERANCES_IN[key],
            datums=(BORE_DATUM,),
            label=frame.label,
        )
    # The spigot root's single limit, on a leader to the corner (rule 16).
    add_leader_note(
        adapter,
        _spec.SPIGOT_ROOT_CALLOUT,
        text_xy=SPIGOT_ROOT_TEXT_XY,
        attach_xy=SPIGOT_ROOT_XY,
        view=side,
        label="spigot root radius",
    )
    # VIEW A: its arrow on the face view and its label under it.
    _add_view_a_arrow(adapter, end)
    if add_note(adapter, VIEW_A_LABEL, *VIEW_A_LABEL_XY) is None:
        raise RuntimeError("failed to label the disc hub's view A")
    # The stack note the overall's callout links, and the two fit notes.
    if add_note(adapter, NOTES_TEXT, *NOTES_XY) is None:
        raise RuntimeError("failed to add the disc hub's stack note")
    # Re-assert the display mode now the last annotation has landed: an
    # annotation attached after placement can leave a view's edge set
    # unregenerated, and only a real mode change rebuilds it.
    for view in (end, side, view_a):
        set_hidden_lines_removed(adapter, view)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Transgear Disc Hub Manufacturing Drawing",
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

r"""Create the manufacturing drawing for the transgear disc hub (MHA-PD-17).

The edge view is the ``*Top`` orientation turned a quarter turn so the hub's
axis lies horizontal, as it sits in the lathe (drawing-guidelines.md rule 11 (turned parts read like the lathe)): the hub front
face on the left, the flange and the spigot on the right.  It carries the
turned profile: the three diameters beside their steps, the spigot's and
flange's lengths from the flange's rear face, the overall (spigot end to hub
front) printed to the disc cluster stack's band, and the flange's rear face
and the spigot's end square to the bore, datum A.  Looking down on +Y it sees the
radial oil hole end-on, so it also carries the hole's size and its
match-drill callout, and the station of the key pin's chord hole, which
the oil hole shares (a hidden reference line on the hub's O.D.).  The face
view is the ``*Back`` orientation (looking at the hub front) turned to
match -- exactly the third-angle LEFT view of that profile -- so it sits
on the profile's axis to its left and carries the reamed bore (datum A)
and the screw holes on their printed bolt circle.  SECTION A-A, cut across
the edge view at that station and removed right of it, carries the chord
hole: its ream with the pin's press fit, its #56 knockout, its chord
offset and its stop.

The bore and the key-pin ream import their reamers' sizes with no band; the
spigot, made to the disc's bore, prints in parentheses as a reference.
Decimal-inch sheet (#290); the model keeps its millimetre nominals.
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
    set_dimension_suffixes,
    set_reference_dimensions,
)
from _drawing_edges import ViewEdge, ViewEdges, scan_view_edges
from _drawing_gdt import add_datum_feature, add_feature_control_frame
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_leader_notes import add_leader_note
from _drawing_leaders import set_near_side_diameter
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gear_drawing_entities import visible_circle_edge
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_face_read import face_geometry
from _gtol_planar import PlanarFace
from _layout_geometry import Box
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _section_axis import position_section_caption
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
    HUB_DIA_CALLOUT_BELOW,
    HUB_FRONT_Z,
    HUB_LENGTH_CALLOUT,
    KEY_PIN_CALLOUT_BELOW,
    KEY_PIN_CHORD_OFFSET,
    KEY_PIN_DRILL_CALLOUT_BELOW,
    KEY_PIN_SUFFIX,
    KEY_PIN_STOP,
    KEY_PIN_STOP_SUFFIX,
    KEY_PIN_Z,
    OIL_HOLE_CALLOUT_BELOW,
    SCREW_HOLE_CALLOUT_ABOVE,
    SCREW_HOLE_CALLOUT_BELOW,
    SPIGOT_CALLOUT_BELOW,
    SPIGOT_DIA,
    SPIGOT_LENGTH,
    SPIGOT_LENGTH_CALLOUT,
    STACK_TEXT,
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

# A Ø1.01 × .539 part: 3:1 keeps the #0-80 holes, the #57 oil hole and the
# thin flange legible with two views across the landscape sheet.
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


def _side_x(z_mm: float) -> float:
    """Sheet X of a model-Z station on the edge view (the view centres on the
    part's z span, HUB_FRONT_Z..SPIGOT_LENGTH)."""
    return SIDE_CENTER[0] + (z_mm - (HUB_FRONT_Z + SPIGOT_LENGTH) / 2.0) * _S


HUB_FRONT_X = _side_x(HUB_FRONT_Z)
SPIGOT_END_X = _side_x(SPIGOT_LENGTH)
_FLANGE_R = FLANGE_DIA / 2.0 * _S
_SPIGOT_R = SPIGOT_DIA / 2.0 * _S

# The numbered notes the callouts link (the stack the overall and the
# spigot's length set, and the three fits: the bore's, the key pin's and
# the spigot's), one line each; top-left anchored in the empty field above
# the face view, left of the overall's callout.
_NOTE_WIDTH = 96
# The spigot's root corner, its largest radius on a leader to the corner
# itself (rule 16): the lower corner on the edge view, where the flange's
# rear face meets the spigot.  The row stands in the air under the spigot
# Ø's lower extension line and over the flange face's perpendicularity
# frame (12 mm apart on the render of run 20261124T033556296Z), right of
# the corner: top-left anchored, 3.6 mm under the extension line, 24 mm
# wide, ending 6 mm short of the frame's right end.
SPIGOT_ROOT_XY = (_side_x(0.0), AXIS_Y - _SPIGOT_R)
SPIGOT_ROOT_TEXT_XY = (SPIGOT_ROOT_XY[0] + 0.0143, SPIGOT_ROOT_XY[1] - 0.0036)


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
#   drilled through the flange) above-right, each with its callout under
#   it.  The bore's size and fit hang below-left, one arrow on the bore
#   (near-side): through the centre its line crossed the bolt circle's and
#   ran almost on the vertical centreline (machinist review r6).
#   SolidWorks lands that arrow on the bore's radius toward the shelf's near
#   end, so the leader runs on the ray from the bore's centre to that end.
#   Hung below-right, the block's lower-left corner put that ray at about
#   287 degrees, beside the bolt circle diameter's line, which runs through
#   the centre from its text above-left and leaves at about 298 degrees: the
#   two lines ran almost on top of each other through the view (machinist
#   review 2026-11-24, two runs of three; rule 14).  Below-left, the near
#   end is the block's lower-right corner, the shoulder, on a ray chosen
#   first (_BORE_LEADER_DEG): the leader leaves the bore down-left, well off
#   the diameter's line, between the 210-degree hole and the vertical
#   centreline and clear of both centrelines, the holes' centre marks and
#   datum A's leader.  The block extends left from the shoulder, under the
#   flange, left of the oil hole's block and well clear of the title block.
# - Edge view: the hub's diameter inline left of the hub front face; the
#   spigot's and then the flange's inline right of the spigot's end, the
#   flange's outermost so the spigot's extension lines end inside it, the
#   spigot's callout under its text, clear of the part, the block set a
#   little low between its extension lines to leave the spigot end's frame
#   room above it.  One row above: the key-pin hole's station from the hub
#   front face, its text between its extension lines left of the flange, and
#   the spigot's length from the flange's rear face, at the title block's
#   row, its text right of the spigot, its whole callout block (the stack
#   note's link) right of the spigot end's extension line (the overall's
#   rises through that row) and so clear of the flange's
#   dimension line.  The overall, printed to the disc cluster stack's band, on the
#   next row up, outermost, its text and stack callout right of the spigot end's
#   extension line.  Its ends are the spigot's and the hub's +X corners, so
#   from a row above its extension lines rise off the part; from below they
#   ran down across the hub front and the spigot end.  Below the part: the
#   flange's thickness, its text and reach callout wholly right of the
#   flange's extension lines (machinist review: they ran through the text),
#   under the flange's frame; and the oil hole's size with its match-drill
#   callout below-left of the hole, its block ending left of the hole so its
#   leader leaves the block's lower-right corner (SolidWorks' shoulder) and
#   rises steeply to the hole through the hub's underside, crossing no
#   dimension (machinist review: from a block centred under the hole the
#   leader left its right end and ran through the flange thickness), and
#   leaning off section A-A's cutting line at the same station.
# - The two perpendicularity frames stand right of the spigot's end, each
#   level with its leader's landing so the leader runs square onto its face's
#   line: the flange's below the spigot, between the spigot's and the
#   flange's extension lines; the spigot end's inside the spigot's, between
#   its upper extension line and its diameter's text, left of that
#   dimension's line.
# Estimated (width, height) of the bore's block: the size row, REAM THRU,
# the mouths' chamfer, the fit note's link and the wall row (5.3 mm a row
# with its spacing, 2.73 mm a character on the r1 render of 2026-11-23; the
# chamfer row, 18 characters since ruling Q10 printed its band, is the
# widest).
BORE_TEXT_BLOCK = (0.0491, 0.0335)
# The bore leader's ray from the face view's centre (degrees counter-
# clockwise from sheet +X) and the shoulder's distance along it: 49 degrees
# off the bolt circle diameter's line, 21 off the vertical centreline and
# 39 off the 210-degree hole.  Ruling Q10's wider chamfer row moved the
# shoulder 2 degrees round and 1.5 mm out (247 degrees, 0.070), so the
# block keeps 3 mm inside the border and 4 mm off the flange.
_BORE_LEADER_DEG = 249.0
_BORE_LEADER_REACH = 0.0715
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
_KEY_PIN_X = _side_x(KEY_PIN_Z)
# Estimated (width, height) of the oil hole's and the flange thickness's
# text blocks (3.5 mm caps, 2.61 mm advance).
OIL_HOLE_TEXT_BLOCK = (0.076, 0.017)
FLANGE_THICK_TEXT_BLOCK = (0.047, 0.017)
# The hub O.D.'s size and the wall it holds, in the lane between the face
# view's datum tag and the hub, 4 mm clear of the hub's front face.
HUB_DIA_TEXT_BLOCK = (0.040, 0.016)
_OIL_HOLE_SHOULDER = (_KEY_PIN_X - 0.008, AXIS_Y - _FLANGE_R - 0.033)
SIDE_KEEP = {
    "HubDia": (HUB_FRONT_X - 0.004 - HUB_DIA_TEXT_BLOCK[0] / 2.0, AXIS_Y),
    "SpigotDia": (SPIGOT_END_X + 0.040, AXIS_Y - 0.003),
    # Clear the spigot's whole fit-callout box, not just its dimension line.
    "FlangeDia": (SPIGOT_END_X + 0.083, AXIS_Y),
    "FlangeThick": (
        _side_x(0.0) + 0.004 + FLANGE_THICK_TEXT_BLOCK[0] / 2.0,
        AXIS_Y - _FLANGE_R - 0.014,
    ),
    "KeyPinStation": (
        (HUB_FRONT_X + _KEY_PIN_X) / 2.0,
        AXIS_Y + _FLANGE_R + 0.009,
    ),
    "SpigotLength": (SPIGOT_END_X + 0.026, AXIS_Y + _FLANGE_R + 0.009),
    "HubLength": (SPIGOT_END_X + 0.056, AXIS_Y + _FLANGE_R + 0.026),
    "OilHoleDia": (
        _OIL_HOLE_SHOULDER[0] - OIL_HOLE_TEXT_BLOCK[0] / 2.0,
        _OIL_HOLE_SHOULDER[1] + OIL_HOLE_TEXT_BLOCK[1] / 2.0,
    ),
}
# Datum A on the bore's round side, its symbol right of the flange, in the
# lane between the face view and the edge view's Ø.540: SolidWorks' own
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
DIMENSION_CALLOUTS_BELOW = {
    "BoreDia": BORE_CALLOUT_BELOW,
    "HubDia": HUB_DIA_CALLOUT_BELOW,
    "ScrewHoleDia": SCREW_HOLE_CALLOUT_BELOW,
    "OilHoleDia": OIL_HOLE_CALLOUT_BELOW,
    "SpigotDia": SPIGOT_CALLOUT_BELOW,
    "SpigotLength": SPIGOT_LENGTH_CALLOUT,
    "HubLength": HUB_LENGTH_CALLOUT,
    "FlangeThick": FLANGE_THICK_CALLOUT,
}
DIMENSION_CALLOUTS_ABOVE = {"ScrewHoleDia": SCREW_HOLE_CALLOUT_ABOVE}
# The bolt circle's centreline: thin, black, centre-line font (Y14.2), in
# the face view's sketch, straight to the database so no inference snaps it
# onto a hole (draw_ch_connecting_rod's detail fence recipe).
CENTER_LINE_STYLE = 4  # swLineStyles_e.swLineCENTER
CENTER_LINE_WEIGHT = 0  # swLineWeights_e.swLW_THIN

# SECTION A-A cuts across the hub at the key pin's station (rule 9: the
# chord hole runs through the bore's wall, which no outside view shows) and
# carries the chord hole's ream, knockout, chord offset and stop.  The
# cutting plane is the hidden station plane the hole's profile is sketched
# on, so those dimensions import from it.  On the edge view (model +X up,
# -Z left) that plane is the vertical at the station.  Drawn bottom to top
# (-X to +X), the line's arrows point right (draw_pd_transgear_feed_pinion:
# drawn top to bottom they point left), so the sight runs along model +Z,
# toward the flange; the section prints its cut face only, so the flange
# beyond never shows.
#
# SolidWorks sets each letter just past its arrow's tip: GetTextInfo's
# upper-left origin .0050 right of the tip and .0019 above the arrow, the
# letter CharHeight .00635 tall, the arrows .0120 long (r6 layout audit).
# That column (x .233-.239) is the flange's: its rear face's line, with the
# spigot length's extension line rising off it to y .2094 and the flange
# thickness's falling to .1017 (r6 audit), struck both letters when the line
# ended 2 mm past the hub's O.D. (r6 machinist review, rule 14).  So the
# line runs on past that ink each side: the upper letter between the spigot
# length's extension end and the overall's dimension line (y .2254), the
# lower under the flange thickness's extension end, each with its air.
SECTION_LABEL = "A"
SECTION_ARROW_LENGTH = 0.012
SECTION_LETTER_ORIGIN = (0.0050, 0.0019)
SECTION_LETTER_HEIGHT = 0.00635
SECTION_LETTER_AIR = 0.0045
REAR_FACE_INK_Y = (0.1017, 0.2094)
OVERALL_LINE_Y = 0.2254
_SECTION_ARROW_Y = (
    REAR_FACE_INK_Y[0] - SECTION_LETTER_AIR - SECTION_LETTER_ORIGIN[1],
    OVERALL_LINE_Y - SECTION_LETTER_AIR - SECTION_LETTER_ORIGIN[1],
)
_HUB_R_MM = HUB_DIA / 2.0
SECTION_LINE_MODEL = tuple(
    ((y - AXIS_Y) / _S, 0.0, KEY_PIN_Z) for y in _SECTION_ARROW_Y
)


def _side_view_xy(point_mm: tuple[float, float, float]) -> tuple[float, float]:
    """Sheet point of a model point on the edge view (model -Z left, +X up,
    the bore's axis on AXIS_Y)."""
    x, _y, z = point_mm
    return _side_x(z), AXIS_Y + x * _S


SECTION_LINE = tuple(_side_view_xy(point) for point in SECTION_LINE_MODEL)


def section_letter_box(tail: tuple[float, float]) -> Box:
    """The letter SolidWorks prints at the right-pointing arrow whose tail is
    ``tail``: one CharHeight square from its upper-left origin."""
    left = tail[0] + SECTION_ARROW_LENGTH + SECTION_LETTER_ORIGIN[0]
    top = tail[1] + SECTION_LETTER_ORIGIN[1]
    return Box(left, top - SECTION_LETTER_HEIGHT, left + SECTION_LETTER_HEIGHT, top)


# The section stands removed at the sheet's 3:1 (so its caption prints no
# scale) in the field right of the edge view's Ø1.05 and over the title
# block, which run 20261107T180459203Z left empty at x .290-.418, y
# .068-.124 (the isometric's shaded ink reaches down to y .147 from x .335).
# Seen along +Z with model +X up, model +Y runs right: the oil hole on the
# right, the key pin's chord hole on the left, the ream entering from the
# top -- the face view's frame.  _orient_section reads that frame back.
SECTION_CENTER = (0.3735, 0.105)  # where the hub axis lands
SECTION_POSITION_TOL_M = 1e-4
# A projected 1 mm step reads off the sheet's axes by less than this.
_SECTION_FRAME_TOL_M = 1e-8


def _section_xy(x_mm: float, y_mm: float) -> tuple[float, float]:
    """Sheet point of the model point (``x_mm``, ``y_mm``) on the cutting
    plane, in the laid and centred section."""
    return (
        SECTION_CENTER[0] + y_mm * _S,
        SECTION_CENTER[1] + x_mm * _S,
    )


# The centrelines run 1 mm (3 on the sheet) past the O.D., as the hole's
# profile does past it; the chord's ream starts there.
SECTION_CENTERLINE_OVERRUN_MM = 1.0
_SECTION_REACH_MM = _HUB_R_MM + SECTION_CENTERLINE_OVERRUN_MM
# The chord hole's dimensions, imported from its station-plane profile,
# print left of the section, in the air between the flange thickness's
# block and the ring: the ream's size, REF depth and note link beside the
# ream, three rows under the Ø1.05's lower extension line (y .125), the
# knockout's beside the knockout, their dimension lines running straight
# across the hole; the chord offset above the ring, its text right of the
# hub axis's extension line and clear of the chord hole's (r5 review: a
# line ran into the .17).  The ream's stop, its floor from the hub axis,
# controls the callout's REF depth (rule 26) and prints between the two
# blocks as run 20261124T013305458Z printed it, the same model dimension:
# SolidWorks set its arrows outside the 12 mm between its extension lines
# (the hub axis's level and the floor's), centred its text on the arrows'
# column between them and drew no line there, so the ream's dimension line,
# 2.6 mm over the text, passes between the extension lines and crosses
# nothing.  Its note link rides the value's row (a row under it would sit on
# the floor's extension line), so the text runs 15 characters, centred 6 mm
# left of that run's column to stay 5 mm off the ring; the ream's block keeps
# that run's point, three rows as then (one row more had the stop's upper
# arrow run through the callout text, run 20261124T050324452Z), now
# narrower, its right end 4 mm left of the arrows.  The knockout's block
# drops 2 mm so the stop's lower arrow ends 2.7 mm over its second row.
SECTION_STOP_ARROW_X = 0.329
SECTION_KEEP = {
    "KeyPinChord": (
        SECTION_CENTER[0] + 0.019,
        _section_xy(_SECTION_REACH_MM, 0.0)[1] + 0.004,
    ),
    "KeyPinStop": (
        SECTION_STOP_ARROW_X,
        _section_xy(-KEY_PIN_STOP / 2.0, 0.0)[1],
    ),
    "KeyPinDia": (0.3125, SECTION_CENTER[1] + 0.0065),
    "KeyPinDrillDia": (
        0.315,
        _section_xy(-(KEY_PIN_STOP + _SECTION_REACH_MM) / 2.0, 0.0)[1] - 0.002,
    ),
}
SECTION_CALLOUTS_BELOW = {
    "KeyPinDia": KEY_PIN_CALLOUT_BELOW,
    "KeyPinDrillDia": KEY_PIN_DRILL_CALLOUT_BELOW,
}
# REAM stands beside the ream's size, and the stop's note link beside the
# stop, each on the value's own row.
SECTION_SUFFIXES = {"KeyPinDia": KEY_PIN_SUFFIX, "KeyPinStop": KEY_PIN_STOP_SUFFIX}
# Centrelines across the cut, each ending 1 mm past the O.D. where it crosses
# it: the bore's two, the horizontal one the oil hole's axis, and the chord
# hole's axis.  The section arrives centre-marked, the mark's arms running
# far past the ring through the dimensions, the caption and the isometric
# (r5 review, rule 14); the mark is deleted and these drawn instead.
_CENTER_MARK_ANNOTATION = 13  # swAnnotationType_e.swCenterMarkSym
_SECTION_CHORD_REACH_MM = (
    math.sqrt(_HUB_R_MM**2 - KEY_PIN_CHORD_OFFSET**2) + SECTION_CENTERLINE_OVERRUN_MM
)
SECTION_CENTERLINES_MODEL = (
    ((-_SECTION_REACH_MM, 0.0), (_SECTION_REACH_MM, 0.0)),
    ((0.0, -_SECTION_REACH_MM), (0.0, _SECTION_REACH_MM)),
    (
        (-_SECTION_CHORD_REACH_MM, -KEY_PIN_CHORD_OFFSET),
        (_SECTION_CHORD_REACH_MM, -KEY_PIN_CHORD_OFFSET),
    ),
)
# The native caption, top-centre anchored, stands 3 mm under the lowest
# centreline end, over the title block.
SECTION_CAPTION_XY = (
    SECTION_CENTER[0],
    _section_xy(-_SECTION_REACH_MM, 0.0)[1] - 0.006,
)

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_pd_transgear_disc_hub: the gear axis on model Z, the flange's rear
# face at z = 0, the spigot toward +Z, the flange and the hub body toward -Z;
# screw 0° on +X; the key pin's chord parallel to X on -Y, its ream entering
# from +X; the oil hole on +Y).  The bore is reamed through, datum A; the
# flange's rear face and the spigot's end are square to it; the overall
# prints the disc cluster stack's band (note 1); the flange, the hub, the
# spigot's length, the flange thickness and the bolt circle the title
# block's rows; the screw holes and the #56 knockout its DRILLED HOLES row;
# the chord ream its press-fit band, its chord offset and stop from the hub
# axis and its station .XX from the hub front face (SECTION A-A).  The oil
# hole is match-drilled with MHA-PD-10 at assembly, never by the part's
# traveler.  The hub body is a plain "diameter", not an outside cylinder:
# the screw holes run through the flange beside it, never along it.  The
# declarations print nothing.
DRAWING_NOTES = NOTES_TEXT
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_transgear_disc_hub"
_GEOM = "pd_transgear_disc_hub_geometry"
_UNIT = _geom.UNIT
_PLUS_MINUS = {
    "HubLength": (_spec.HUB_LENGTH_BAND, -_spec.HUB_LENGTH_BAND),
    "KeyPinChord": (_spec.KEY_PIN_CHORD_BAND, -_spec.KEY_PIN_CHORD_BAND),
}
KEY_PIN_STOP_LIMITS = limits(
    KEY_PIN_STOP, _spec.KEY_PIN_LOCATION_PLACES, unit=_UNIT
)
part_metadata(
    model_sources=(
        (_GEOM, "SPIGOT_LENGTH"),
        "FLANGE_THICK",
        "HUB_LENGTH",
        "HUB_FRONT_Z",
        "KEY_PIN_Z",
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
# clearance in that bore the requirement, note 4), its root sharp, its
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
# The hub body, from the hub front face to the flange: its third place holds
# the wall over the chord ream, printed under the size.
requirement(
    "hub_body",
    kind="diameter",
    faces=(CylinderFace(HUB_DIA),),
    requirements=("dia", "pin_ream_wall_min"),
    fields={
        "at": ([0.0, 0.0, HUB_FRONT_Z], ("HUB_FRONT_Z",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            limits(HUB_DIA, _P["HubDia"], unit=_UNIT),
            ("HUB_DIA", (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (HUB_DIA, ("HUB_DIA",)),
        "length_nominal": (_spec.HUB_BODY_LENGTH, ("HUB_BODY_LENGTH",)),
        "pin_ream_wall_min": (
            _spec.DISC.inch_floor_mm(_spec.KEY_PIN_WALL_WORST, 3),
            ("KEY_PIN_WALL_WORST", "HUB_DIA_CALLOUT_BELOW"),
        ),
        "callout": (HUB_DIA_CALLOUT_BELOW, ("HUB_DIA_CALLOUT_BELOW",)),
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
# Both bore mouths: 2X .006-.010 X 45° (the bore's callout row), clearing
# the MHA-PD-10 boss's root at the step the spigot seats on; the title
# block's chamfer break is the printed maximum (ruling Q10, auto-selected
# after timeout 2026-12-01, owner may reverse; delegated ruling 2026-12-01, no precedent, owner review #2144).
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
            "callout": (
                f"{SCREW_HOLE_CALLOUT_ABOVE} {SCREW_HOLE_CALLOUT_BELOW}",
                ("SCREW_HOLE_CALLOUT_ABOVE", "SCREW_HOLE_CALLOUT_BELOW"),
            ),
        },
        precision={"dia": _P["ScrewHoleDia"], "bolt_circle_dia": _P["BoltCircleDia"]},
    )
# The key pin's chord ream (SECTION A-A): from the +X O.D. to its stop
# short of the -X O.D., a press fit for the MHA-PD-VN-69 pin, its chord
# offset and stop from the hub axis, its station from the hub front face.
# Its blind depth runs from the entry (the nominal O.D. meeting the chord) to
# the printed stop's band: the callout prints its nominal as REF, and the
# stop on the section controls it.
requirement(
    "pin_ream",
    kind="hole",
    faces=(CylinderFace(_spec.KEY_PIN_HOLE_DIA),),
    requirements=("dia", "chord", "stop", "station", "depth"),
    fields={
        "at": (
            [_spec.KEY_PIN_ENTRY_X, -KEY_PIN_CHORD_OFFSET, KEY_PIN_Z],
            ("HUB_DIA", "KEY_PIN_CHORD_OFFSET", "KEY_PIN_Z", "KEY_PIN_ENTRY_X"),
        ),
        "axis": ([-1.0, 0.0, 0.0], ("__frame__",)),
        "dia": (
            limits(
                _spec.KEY_PIN_HOLE_DIA,
                _P["KeyPinDia"],
                _spec.KEY_PIN_HOLE_BAND,
                unit=_UNIT,
            ),
            ("KEY_PIN_HOLE_DIA", "KEY_PIN_HOLE_BAND", (_SELF, "SECTION_KEEP")),
        ),
        "dia_basis": ("analysis", ("KEY_PIN_HOLE_BAND", "KEY_PIN_SUFFIX")),
        "nominal_dia": (_spec.KEY_PIN_HOLE_DIA, ("KEY_PIN_HOLE_DIA",)),
        "process": ("ream", ("KEY_PIN_SUFFIX",)),
        "depth": (
            [_spec.KEY_PIN_ENTRY_X + stop for stop in KEY_PIN_STOP_LIMITS],
            ("KEY_PIN_ENTRY_X", (_SELF, "KEY_PIN_STOP_LIMITS")),
        ),
        "depth_nominal": (
            _spec.KEY_PIN_DEPTH_REF,
            ("KEY_PIN_DEPTH_REF", "KEY_PIN_CALLOUT_BELOW"),
        ),
        "chord": (
            limits(
                KEY_PIN_CHORD_OFFSET,
                _P["KeyPinChord"],
                _PLUS_MINUS["KeyPinChord"],
                unit=_UNIT,
            ),
            ("KEY_PIN_CHORD_OFFSET", "KEY_PIN_CHORD_BAND", (_SELF, "SECTION_KEEP")),
        ),
        "chord_nominal": (KEY_PIN_CHORD_OFFSET, ("KEY_PIN_CHORD_OFFSET",)),
        "chord_from": ("bore", ((_SELF, "SECTION_KEEP"),)),
        "chord_axis": ("y", ("__frame__",)),
        "stop": (
            KEY_PIN_STOP_LIMITS,
            ("KEY_PIN_STOP", (_GEOM, "UNIT"), (_SELF, "SECTION_KEEP")),
        ),
        "stop_nominal": (KEY_PIN_STOP, ("KEY_PIN_STOP",)),
        "stop_x": (-KEY_PIN_STOP, ("KEY_PIN_STOP_X",)),
        "stop_callout": (KEY_PIN_STOP_SUFFIX.strip(), ("KEY_PIN_STOP_SUFFIX",)),
        "station": (
            limits(_spec.KEY_PIN_STATION, _P["KeyPinStation"], unit=_UNIT),
            ("KEY_PIN_STATION", (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "station_nominal": (_spec.KEY_PIN_STATION, ("KEY_PIN_STATION",)),
        "station_from": ("front_face", ((_SELF, "SIDE_KEEP"),)),
        "mate": ("MHA-PD-VN-69", ("KEY_PIN_NUMBER", "KEY_PIN_NOTE_TEXT")),
        "fit": ("press", ("KEY_PIN_NOTE_TEXT",)),
        "diametral_interference": (
            list(_spec.KEY_PIN_INTERFERENCE),
            ("KEY_PIN_INTERFERENCE",),
        ),
        "callout": (KEY_PIN_CALLOUT_BELOW, ("KEY_PIN_CALLOUT_BELOW",)),
        "note": (
            _spec.KEY_PIN_NOTE_TEXT,
            ("KEY_PIN_NOTE_TEXT", (_SELF, "DRAWING_NOTES")),
        ),
    },
    precision={
        "dia": _P["KeyPinDia"],
        "chord": _P["KeyPinChord"],
        "stop": _spec.KEY_PIN_LOCATION_PLACES,
        "depth": _spec.KEY_PIN_LOCATION_PLACES,
        "station": _P["KeyPinStation"],
    },
)
# The #56 knockout, drilled on through from the ream's entry past the -X O.D.
requirement(
    "pin_knockout",
    kind="hole",
    faces=(CylinderFace(_spec.KEY_PIN_DRILL_DIA),),
    requirements=("dia",),
    fields={
        "at": (
            [_spec.KEY_PIN_ENTRY_X, -KEY_PIN_CHORD_OFFSET, KEY_PIN_Z],
            ("HUB_DIA", "KEY_PIN_CHORD_OFFSET", "KEY_PIN_Z", "KEY_PIN_ENTRY_X"),
        ),
        "axis": ([-1.0, 0.0, 0.0], ("__frame__",)),
        "dia": (
            drilled_limits(_spec.KEY_PIN_DRILL_DIA, _P["KeyPinDrillDia"], unit=_UNIT),
            ("KEY_PIN_DRILL_DIA", (_GEOM, "UNIT"), (_SELF, "SECTION_KEEP")),
        ),
        "nominal_dia": (_spec.KEY_PIN_DRILL_DIA, ("KEY_PIN_DRILL_DIA",)),
        "thru": (True, ("KEY_PIN_DRILL_CALLOUT_BELOW",)),
        "process": ("drill", ("KEY_PIN_DRILL_CALLOUT_BELOW",)),
        "drill": ("#56", ("KEY_PIN_DRILL_CALLOUT_BELOW",)),
        "callout": (KEY_PIN_DRILL_CALLOUT_BELOW, ("KEY_PIN_DRILL_CALLOUT_BELOW",)),
    },
    precision={"dia": _P["KeyPinDrillDia"]},
)
# The oil hole: match-drilled with MHA-PD-10 into the bore at assembly
# (MHA-PD-00), at the key pin's station; no part of this traveler.
requirement(
    "oil_hole",
    kind="hole",
    faces=(CylinderFace(_spec.OIL_HOLE_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, HUB_DIA / 2.0, KEY_PIN_Z], ("HUB_DIA", "KEY_PIN_Z")),
        "axis": ([0.0, -1.0, 0.0], ("__frame__",)),
        "dia": (
            drilled_limits(_spec.OIL_HOLE_DIA, _P["OilHoleDia"], unit=_UNIT),
            ("OIL_HOLE_DIA", (_GEOM, "UNIT"), (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (_spec.OIL_HOLE_DIA, ("OIL_HOLE_DIA",)),
        "into": ("bore", ("OIL_HOLE_CALLOUT_BELOW",)),
        "station_nominal": (_spec.KEY_PIN_STATION, ("KEY_PIN_STATION",)),
        "made_at": ("assembly", ("OIL_HOLE_CALLOUT_BELOW",)),
        "mate": ("MHA-PD-10", ("SLEEVE_NUMBER", "OIL_HOLE_CALLOUT_BELOW")),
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
# - Flange rear face, z 0, rim r 13.34: its line spans r 6.36-13.34 each side
#   of the axis.  On +X the 0-degree screw hole's edge on the face projects
#   across r 8.65-10.35 (BC 9.50 +/- 0.85) and the spigot length's extension
#   line rises from the spigot's +X corner along the whole stretch; on -X the
#   120- and 240-degree holes project at r 3.90-5.60, behind the spigot.  The
#   leader lands at x -11.34, 2.00 (6.0 on the sheet) inside the rim: at
#   mid-stretch (r 9.85) it ran level through section A-A's lower letter,
#   then on the flange (r4 layout audit, leader-through-text); the letter now
#   stands under the flange, and the leader keeps its landing, its frame in
#   the band between the spigot's and the flange's extension lines.
# - Spigot end, z 3.65, rim r 6.55: an annulus out from its round bore.
#   Its frame stands inside the spigot's extension
#   lines, its top FRAME_AIR under the upper one; the leader lands level with
#   the frame's middle, at x +4.71, on the annulus at the view's mid-depth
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


def _section_frame(
    adapter: Any, view: Any
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """Section A-A's sheet point of the hub axis on the cutting plane and the
    sheet steps of 1 mm along model +X and +Y (draw_pd_transgear_drive_collar)."""
    station = KEY_PIN_Z / 1000.0
    centre, plus_x, plus_y = model_points_in_view(
        adapter,
        view,
        ((0.0, 0.0, station), (0.001, 0.0, station), (0.0, 0.001, station)),
        label="disc hub section A-A frame",
        names=("hub axis", "plus x", "plus y"),
    )
    return (
        centre,
        (plus_x[0] - centre[0], plus_x[1] - centre[1]),
        (plus_y[0] - centre[0], plus_y[1] - centre[1]),
    )


def _orient_section(adapter: Any, section: Any) -> None:
    """Hold A-A to its designed frame: seen along +Z (the arrows right),
    model +X up the sheet and +Y right, the chord hole on the left.

    The handedness of +Y and +X on the sheet says which way the section
    looks: seen along -Z, +Y would run left, so the cut is reversed
    (draw_dt_crank_drive_gear).  Then any turn left between +X and the
    sheet's up is taken out (draw_ch_rocker_arm_tl_oblique_end_bracket);
    a turn is logged.
    """
    native = _early_bound(section, "IView")
    _, plus_x, plus_y = _section_frame(adapter, native)
    if plus_y[0] * plus_x[1] - plus_y[1] * plus_x[0] < 0.0:
        raw_cut = native.GetSection()
        if raw_cut is None:
            raise RuntimeError("disc hub section A-A has no native cutting direction")
        cut = _early_bound(raw_cut, "IDrSection")
        reversed_cut = not bool(cut.GetReversedCutDirection())
        cut.SetReversedCutDirection(reversed_cut)  # VT_VOID; read back.
        rebuild_drawing(adapter, label="disc hub section A-A cut reversed")
        if bool(cut.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("disc hub section A-A cutting direction did not persist")
        _telemetry.info("disc hub section A-A looked along -Z; its cut was reversed")
        _, plus_x, plus_y = _section_frame(adapter, native)
    turn = math.remainder(
        math.pi / 2.0 - math.atan2(plus_x[1], plus_x[0]), 2.0 * math.pi
    )
    if abs(turn) > 1e-9:
        native.Angle = float(native.Angle) + turn
        rebuild_drawing(adapter, label="disc hub section A-A turned")
        _telemetry.info(
            f"disc hub section A-A turned {math.degrees(turn):.3f} deg to stand "
            "model +X up the sheet"
        )
        _, plus_x, plus_y = _section_frame(adapter, native)
    if (
        plus_x[1] <= 0.0
        or abs(plus_x[0]) > _SECTION_FRAME_TOL_M
        or plus_y[0] <= 0.0
        or abs(plus_y[1]) > _SECTION_FRAME_TOL_M
    ):
        raise RuntimeError(
            f"disc hub section A-A has the wrong frame: {plus_x=}, {plus_y=}"
        )
    _telemetry.info(f"disc hub section A-A angle={float(native.Angle):.6f} rad")


def _show_cut_face_only(adapter: Any, section: Any) -> None:
    """A-A prints its cut face only: looking along +Z the flange stands
    beyond the plane, and a station section shows the hole, not the flange
    (draw_pd_transgear_arm section D-D)."""
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    # R2026x declares SetDisplayOnlySurfaceCut as a void setter; only its
    # dedicated bool getter may be truth-tested.
    cut.SetDisplayOnlySurfaceCut(True)
    rebuild_drawing(adapter, label="disc hub section A-A cut face")
    if not bool(cut.GetDisplayOnlySurfaceCut()):
        raise RuntimeError("disc hub section A-A still prints beyond its cut face")


def _centre_section(adapter: Any, section: Any) -> None:
    """Land the hub axis on SECTION_CENTER: a section's Position is its
    cut-plane origin, not its outline's centre
    (draw_ch_rocker_arm_tl_oblique_end_bracket ``_centre_section``)."""
    native = _early_bound(section, "IView")
    for _attempt in range(3):
        centre, _, _ = _section_frame(adapter, native)
        shift = (SECTION_CENTER[0] - centre[0], SECTION_CENTER[1] - centre[1])
        if math.hypot(*shift) <= SECTION_POSITION_TOL_M:
            return
        position = tuple(float(value) for value in native.Position)
        if not native.SetViewPosition(
            double_array([position[0] + shift[0], position[1] + shift[1]]), False
        ):
            raise RuntimeError("failed to centre the disc hub section A-A")
        rebuild_drawing(adapter, label="disc hub section A-A centred")
    centre, _, _ = _section_frame(adapter, native)
    if math.dist(centre, SECTION_CENTER) > SECTION_POSITION_TOL_M:
        raise RuntimeError(
            f"disc hub section A-A hub axis sits at {centre}, not {SECTION_CENTER}"
        )


def _delete_section_centre_marks(adapter: Any, section: Any) -> None:
    """Delete every centre mark the section arrived with and read none back
    (draw_dt_cone_gear_shaft ``_delete_centre_mark``: a full section gets
    one); A-A's own centrelines replace them."""
    label = "disc hub section A-A centre marks"
    native = _early_bound(section, "IView")
    marks = tuple(native.GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ())
    if not marks:
        _telemetry.info(f"{label}: none drawn")
        return
    draw = adapter.currentModel
    draw.ClearSelection2(True)
    for index, mark in enumerate(marks):
        if not _early_bound(mark, "IAnnotation").Select2(index > 0, 0):
            raise RuntimeError(f"cannot select {label} {index}")
    draw.EditDelete()  # VT_VOID: the re-read below is the proof
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label=f"delete {label}")
    left = tuple(native.GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ())
    if left:
        raise RuntimeError(f"{label} survived deletion ({len(left)} left)")
    _telemetry.info(f"{label}: {len(marks)} deleted")


def _precision_of(keep: dict[str, tuple[float, float]]) -> dict[str, int]:
    """The part-authored places of the dimensions one view keeps: each view's
    import proves its own, never another view's."""
    return {name: DRAWING_PRECISION_BY_NAME[name] for name in keep}


@_telemetry.traced("drawing.disc_hub.key_pin_dimensions")
def _key_pin_dimensions(adapter: Any, section: Any) -> None:
    """The chord hole in A-A: the model's marked ream and knockout sizes
    and chord offset, their authored places proven, REAM beside the
    ream's size, its depth, pin and the knockout's drill callouts under
    them."""
    annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="section A-A",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    assert_imported_precision(adapter, annotations, _precision_of(SECTION_KEEP))
    set_dimension_callouts(adapter, annotations, SECTION_CALLOUTS_BELOW)
    set_dimension_suffixes(adapter, annotations, SECTION_SUFFIXES)


@_telemetry.traced("drawing.disc_hub.section_centerlines")
def _add_section_centerlines(adapter: Any, section: Any) -> None:
    """Draw SECTION_CENTERLINES_MODEL across A-A, in the section's own sketch
    frame and straight to the database so no inference snaps them onto the
    bore's or the hole's lines (draw_fr_top_frame ``_add_view_centerlines``);
    their ends are read back."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    native = _early_bound(section, "IView")
    if not drawing.ActivateView(view_name(adapter, section)):
        raise RuntimeError(
            "failed to activate the disc hub section A-A for its centrelines"
        )
    draw.ClearSelection2(True)
    sketch = _early_bound(native.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    station = KEY_PIN_Z / 1000.0
    for index, (start, end) in enumerate(SECTION_CENTERLINES_MODEL):
        label = f"disc hub section A-A centreline {index}"
        ends = model_points_in_view(
            adapter,
            native,
            tuple(
                (x / 1000.0, y / 1000.0, station) for x, y in (start, end)
            ),
            label=label,
            names=("start", "end"),
        )
        points = []
        for x, y in ends:
            point = _early_bound(
                utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
            )
            projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
            points.append(tuple(float(value) for value in projected.ArrayData))
        previous_add_to_db = bool(manager.AddToDB)
        previous_display = bool(manager.DisplayWhenAdded)
        manager.AddToDB = True
        manager.DisplayWhenAdded = True
        try:
            centerline = manager.CreateCenterLine(*points[0], *points[1])
        finally:
            manager.AddToDB = previous_add_to_db
            manager.DisplayWhenAdded = previous_display
        if centerline is None:
            raise RuntimeError(f"failed to sketch {label}")
        line = _early_bound(centerline, "ISketchLine")
        for expected, accessor in zip(points, ("GetStartPoint2", "GetEndPoint2")):
            raw = adapter._get_attr_or_call(line, accessor)
            if raw is None:
                raise RuntimeError(f"{label} has no {accessor} point")
            placed = _early_bound(raw, "ISketchPoint")
            actual = [
                float(adapter._get_attr_or_call(placed, axis))
                for axis in ("X", "Y", "Z")
            ]
            drift = max(abs(a - b) for a, b in zip(actual, expected))
            if drift > 1e-9:
                raise RuntimeError(
                    f"{label} {accessor} point sits "
                    f"{drift * 1000.0:.4g} mm from where it was authored"
                )
        segment = _early_bound(centerline, "ISketchSegment")
        segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
        if int(segment.Color) != 0:
            raise RuntimeError(f"{label} colour did not persist")
        draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="disc hub section A-A centrelines")


def caption_without_scale(linked_text: str) -> str | None:
    """The section caption's linked fields with its scale line removed: the
    label line (``<VLNAME>`` and ``<VLLABEL>``) alone; None unless the text
    is exactly a label line and one scale line (blank lines aside)."""
    lines = [line for line in linked_text.replace("\r\n", "\n").split("\n") if line.strip()]
    scale_lines = [line for line in lines if "<VLSCALE" in line]
    kept = [line for line in lines if "<VLSCALE" not in line]
    if (
        len(scale_lines) != 1
        or len(kept) != 1
        or "<VLNAME>" not in kept[0]
        or "<VLLABEL>" not in kept[0]
    ):
        return None
    return kept[0]


@_telemetry.traced("drawing.disc_hub.section_caption_scale")
def _drop_sheet_scale_from_caption(adapter: Any, section: Any) -> None:
    """SECTION A-A is drawn at the sheet's scale, so its caption prints no
    scale (rule 9: a scale equal to the sheet's restates the title block;
    round 5 machinist review).  SolidWorks links one anyway for a section
    given its own ratio, so the scale line is removed from the native
    caption's linked fields, as draw_pd_transgear_arm sets a section
    caption's fields."""
    native = _early_bound(section, "IView")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if abs(ratio[0] / ratio[1] - SHEET_SCALE[0] / SHEET_SCALE[1]) > 1e-9:
        raise RuntimeError(f"disc hub section A-A is not at the sheet scale: {ratio!r}")
    captions = []
    for raw_note in native.GetNotes() or ():
        note = _early_bound(raw_note, "INote")
        linked_text = str(note.PropertyLinkedText or "")
        if "<VLLABEL>" in linked_text:
            captions.append((note, linked_text))
    if len(captions) != 1:
        raise RuntimeError(
            f"expected one native section A-A caption, found {len(captions)}"
        )
    note, linked_text = captions[0]
    _telemetry.info(f"disc hub section A-A caption fields {linked_text!r}")
    if "<VLSCALE" not in linked_text:
        return
    wanted = caption_without_scale(linked_text)
    if wanted is None:
        # An unforeseen field layout keeps its scale line rather than lose
        # the sheet: the caption's text is logged above.
        _telemetry.warn(
            f"disc hub section A-A caption scale line not separable: {linked_text!r}"
        )
        return
    note.PropertyLinkedText = wanted
    rebuild_drawing(adapter, label="disc hub section A-A caption without scale")
    if str(note.PropertyLinkedText or "") != wanted:
        raise RuntimeError("disc hub section A-A caption fields did not persist")


def _section_a_a(adapter: Any, side: Any) -> Any:
    """SECTION A-A, cut across the edge view at the key pin's station: cut
    face only, laid +X up, hidden lines removed, centred, captioned, the
    chord hole dimensioned and the centrelines drawn."""
    section = create_section_view(
        adapter,
        side,
        line_start=SECTION_LINE[0],
        line_end=SECTION_LINE[1],
        view_xy=SECTION_CENTER,
        section_label=SECTION_LABEL,
        scale=VIEW_SCALE,
        label="disc hub key-pin chord section A-A",
    )
    _show_cut_face_only(adapter, section)
    _orient_section(adapter, section)
    # A section shows no hidden lines (rule 9), set before centring so the
    # display change cannot shift the ink.
    set_hidden_lines_removed(adapter, section)
    _centre_section(adapter, section)
    _delete_section_centre_marks(adapter, section)
    position_section_caption(
        adapter, section, SECTION_CAPTION_XY, label="disc hub section A-A"
    )
    _drop_sheet_scale_from_caption(adapter, section)
    _key_pin_dimensions(adapter, section)
    _add_section_centerlines(adapter, section)
    _assert_section_letters_clear(section)
    return section


# Each printed letter lands within this of where section_letter_box puts it.
SECTION_LETTER_SETTLE_M = 0.0005


def flange_ink_boxes() -> tuple[Box, Box]:
    """The edge view's flange outline and the vertical ink through the
    letters' column at its rear face (the face's line with the spigot
    length's and the flange thickness's extension lines off it)."""
    rear_x = _side_x(0.0)
    flange = Box(
        _side_x(-FLANGE_THICK), AXIS_Y - _FLANGE_R, rear_x, AXIS_Y + _FLANGE_R
    )
    return flange, Box(rear_x, REAR_FACE_INK_Y[0], rear_x, REAR_FACE_INK_Y[1])


def _assert_section_letters_clear(section: Any) -> None:
    """Read A-A's arrows and letters back (IDrSection.GetArrowInfo: each
    arrow's start and end; GetTextInfo: each letter's upper-left origin, both
    on the sheet, draw_dt_cone_gear_shaft) and fail unless each letter
    printed where section_letter_box puts it, clear of the flange's ink."""
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    arrows = [float(value) for value in cut.GetArrowInfo() or ()]
    texts = [float(value) for value in cut.GetTextInfo() or ()]
    height = float(_early_bound(cut.GetTextFormat(), "ITextFormat").CharHeight)
    if len(arrows) != 12 or len(texts) != 6:
        raise RuntimeError(f"section A-A: arrows {arrows!r}, letters {texts!r}")
    ink = flange_ink_boxes()
    for index in range(2):
        tail = (arrows[6 * index], arrows[6 * index + 1])
        tip = (arrows[6 * index + 3], arrows[6 * index + 4])
        left, top = texts[3 * index], texts[3 * index + 1]
        printed = Box(left, top - height, left + height, top)
        planned = section_letter_box(tail)
        drift = max(
            abs(a - b)
            for a, b in zip(
                (printed.xmin, printed.ymin, printed.xmax, printed.ymax),
                (planned.xmin, planned.ymin, planned.xmax, planned.ymax),
            )
        )
        _telemetry.info(
            f"section A-A letter {index}: tail={tail!r} tip={tip!r} "
            f"printed={printed!r} planned={planned!r}"
        )
        if drift > SECTION_LETTER_SETTLE_M:
            raise RuntimeError(
                f"section A-A letter {index} printed at {printed!r}, not {planned!r}"
            )
        if any(printed.gap(box) < SECTION_LETTER_AIR - SECTION_LETTER_SETTLE_M for box in ink):
            raise RuntimeError(f"section A-A letter {index} meets the flange's ink: {printed!r}")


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
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    for view in (end, side, iso):
        set_hidden_lines_removed(adapter, view)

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
    annotations = [*end_annotations, *side_annotations]
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them.
    # Each view proves the names it keeps; every marked name is kept in
    # exactly one view, so the face and edge views here and section A-A
    # (_key_pin_dimensions) prove them all.
    assert_imported_precision(
        adapter, annotations, _precision_of({**END_KEEP, **SIDE_KEEP})
    )
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS_BELOW)
    set_dimension_callouts(
        adapter, annotations, DIMENSION_CALLOUTS_ABOVE, location="above"
    )
    set_reference_dimensions(adapter, side_annotations, _spec.REFERENCE_DIMENSIONS)
    for view, label in ((end, "face"), (side, "edge")):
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
    # The stack note the overall's callout links, and the three fit notes.
    if add_note(adapter, NOTES_TEXT, *NOTES_XY) is None:
        raise RuntimeError("failed to add the disc hub's stack note")
    # SECTION A-A, cut last so every face- and edge-view step above runs on
    # the views it was proven on; it imports only the chord hole's sizes and
    # locations.
    section = _section_a_a(adapter, side)
    # Re-assert the display mode now the last annotation has landed: an
    # annotation attached after placement can leave a view's edge set
    # unregenerated, and only a real mode change rebuilds it.
    for view in (end, side, section):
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

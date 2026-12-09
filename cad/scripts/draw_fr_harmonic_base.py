r"""Create the curated machinist drawing for the two-plate harmonic base.

The SLDPRT remains authoritative.  This recipe supplies only the base's views,
native footprint/socket dimensions, the ordinary-coordinate mounting-hole table,
and manufacturing notes;
sheet/template and export behavior lives in ``_drawing_common``.
Dimension import and curation live in ``_drawing_dimension_import``.

The base is a stepped frame welded from seven 1018 pieces (owner rulings
#3891 Q19 A and Q23; sheet 6 names them): a raised black deck stands .12
proud of a green land on the pad, four column sockets open on that land, and
eighteen through-tapped hardware seats retain their original stations and
threads. A ribbed pocket below the deck carries the socket bosses
and cross-tap lugs. The plate is 457 mm long, so the package runs 1:4 except
the pictorial isometric (1:6) and the underside section and lug layout (1:2).
Four sheets define the exterior, holes and sockets, pocket and ribs, and lug
locations from the hole table's X0 Y0. Transferred block, spring-foot,
pedestal and nameplate seats remain outside the coordinate table: their
associative native through-tap callouts identify the mating parts and the
rig-set step or assembly transfer requirement.

Run with SolidWorks open::

    uv run python cad\scripts\draw_fr_harmonic_base.py fr-harmonic-base
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from typing import Any, NamedTuple

from solidworks_mcp.adapters.com_variant import dispatch_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    dimension_name,
    iter_views,
    place_view,
    view_name,
    visible_component_entities,
)
from win32com.client.dynamic import Dispatch as dynamic_dispatch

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
from _drawing_dimension_import import curate_view_dimensions, import_cosmetic_threads
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_edges import visible_view_entities
from _drawing_finish import add_surface_finish
from _drawing_hidden_sketches import (
    curate_view_dimensions as curate_hidden_owner_dimensions,
)
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_leader_notes import add_leader_note
from _drawing_leaders import set_near_side_diameter
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_sheets import create_blank_drawing_sheets
from _drawing_tables import create_view_theoretical_datum, insert_hole_table, merged_rows
from _drawing_view_display import set_hidden_lines_removed
from _drawing_weld import BEVEL_GROOVE, FILLET, WeldSymbol, add_weld_symbol
from _general_table import add_note_block, anchor_note, insert_general_table
from _gtol_face_resolve import resolve_faces
from _hole_callout_thread_class import omit_title_block_thread_class
from _inch_fraction import inch_fraction
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _session import run_build
from _surface_finish import surface_finish_by_key
from _title_block_units import LENGTH_UNITS
from _transgear_zone_line import require_placed, sketch_lines
from _weld_notes import WELD_NOTES
import _telemetry
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import drilled_limits, limits
from _printed_tolerance import printed_band_mm, printed_deviations
import build_fr_harmonic_base as _build
import fr_frame_attachment_spec as _attach
import fr_harmonic_base_spec as _spec
from build_fr_harmonic_base import (
    BASE_CROSS_TAP_DRILL_DIA,
    BASE_CROSS_TAP_SPEC,
    BASE_SPOTFACE_DEPTH,
    BLOCK_SCREW_HOLE_DIA,
    BLOCK_SCREW_XZ,
    COLUMN_SOCKET_DIAMETER,
    CROSS_TAP_LUG_SHAPES,
    FOOT_SCREW_HOLE_DIA,
    FOOT_SCREW_XZ,
    HOLD_DOWN_TAP_DRILL_DIA,
    HOLE_XZ,
    LOCK_KNOB_XZ,
    LOCK_SCREW_HOLE_DIA,
    LONG_RIB_SHAPE,
    NAMEPLATE_SCREW_HOLE_DIA,
    NAMEPLATE_SCREW_XZ,
    PEDESTAL_SCREW_HOLE_DIA,
    PEDESTAL_SCREW_XZ,
    PIVOT_SCREW_HOLE_DIA,
    PIVOT_SCREW_XZ,
    POCKET_FILLET_COUNT,
    SERIAL_HEIGHT_MM,
    REFERENCE_HOLE_DIA,
    REFERENCE_HOLE_XZ,
    SERIAL_TEXT,
    SERIAL_XZ,
    SOCKET_BOSS_SHAPES,
    STOP_SCREW_HOLE_DIA,
    STOP_SCREW_XZ,
)
from dt_drive_train_steps import step_ref
from fr_frame_attachment_spec import (
    BASE_SCREW_SEAT_Z,
    BASE_SCREW_Y,
    CASTING_TAP_DRILL_DEPTH,
    SCREW_SPOTFACE_DIAMETER,
)
from fr_frame_cross_screw import NEAR_WALL_CLEARANCE_DIAMETER
from fr_harmonic_base_notes import (
    SOCKET_FLOOR_CORNER_R_MAX,
    SOCKET_FLOOR_CORNER_TEXT,
    SPOTFACE_FLOOR_CORNER_R_MAX,
    SPOTFACE_FLOOR_CORNER_TEXT,
    WELD_FILLET_SIZE,
    WELD_GROOVE_DEPTH,
    WELD_JOINT_COUNTS,
    WELD_W1_GROOVE_DEPTH,
    WELDMENT_ITEMS,
    WELDMENT_TABLE_HEADER,
    WELDMENT_TABLE_TITLE,
)
from fr_harmonic_base_spec import (
    BOTTOM_FRONT_Z,
    BOTTOM_LENGTH,
    BOTTOM_REAR_Z,
    BOTTOM_WIDTH,
    COLUMN_SOCKET_XZ,
    COLUMN_X,
    CROSS_RIB_CENTER_X,
    DECK_HALF_X,
    DECK_RISE,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    DRAWING_REFERENCE_PRECISION,
    GREEN_TOP,
    HOLE_TABLE_PRECISION,
    PART_SURFACE_FINISHES,
    PIVOT_SEAT_DIMENSIONS,
    STACK_HEIGHT,
    LONG_RIB_CENTER_Z,
    POCKET_CEILING_Y,
    POCKET_HALF_X,
    POCKET_HALF_Z,
    RIB_RELIEF,
    RIB_THICKNESS,
    UNIT,
    socket_bore_finish_key,
)

MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["fr_harmonic_base"]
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

SHEET_SCALE = (1.0, 4.0)
VIEW_SCALE = SHEET_SCALE[0] / SHEET_SCALE[1]
# Sheet 5 carries the front cross-tap elevation alone (see HOLE_SIDE_CENTER).
SHEET_NAMES = (
    "GEOMETRY", "HOLES-SOCKETS", "UNDERSIDE", "UNDERSIDE-LUGS", "CROSS-TAPS", "WELDMENT",
)
CROSS_TAP_SHEET_SCALE = (1.0, 2.0)
# Its sheet scale is the view's, so the label names the view and nothing else
# (rule 9: a scale prints only where it differs from the sheet's).
CROSS_TAP_VIEW_LABEL = "FRONT VIEW"

# Section B-B is turned 90 degrees clockwise after it is cut, and that
# qualifier rides in the NATIVE view label beside its 1:2 scale, so the sheet
# carries exactly one "SECTION B-B" and it is the one under the view.
# The custom-scale compartment PREFIXES the scale SolidWorks formats itself
# (label renders "<this text> 1 : 2"), so spelling the ratio here too printed
# it twice -- state the rotation and let the native value follow. The text is
# a document preference, so it would label every scaled section; A-A is a
# direct projection of its vertical cutting line at its sheet's own 1:4, so it
# is cut with that sheet pinned at 1:4 and its caption carries no scale
# compartment at all (novice-rubric screen 20261107T081227004Z: a view scale
# equal to the sheet's restates the title block).
SECTION_LABEL_SCALE_TEXT = "ROTATED 90 DEG CW  SCALE"

if abs((BOTTOM_REAR_Z - BOTTOM_FRONT_Z) - BOTTOM_WIDTH) > 1e-12:
    raise AssertionError("base drawing extents disagree with the overall depth")

# Four landscape B sheets keep each annotation authoritative and readable:
# exterior geometry; hole table, sockets and cross-taps; underside pocket and
# ribs; retained lug and rib locations.
TOP_CENTER = (0.145, 0.185)
SIDE_CENTER = (0.145, 0.100)
# The isometric owns the whole field right of the sheet-1 dimension envelope
# (x 0.275-0.410, y 0.070-0.265). At 1:6 the pictorial spans ~0.083 x 0.041,
# so it is centred in that region instead of floating above a dead strip.
ISO_SCALE = (1, 6)
ISO_CENTER = (0.3425, 0.175)
# The stamped ID's leader note sits off the part, below the plan's rear edge
# and left of the X reference dimension's extension line, its leader rising
# across the flange to the serial (run 20261107T121814924Z, 2/3: text inside
# the deck outline with open sheet outside it, rule 14). The two reference
# dimensions below the plan and right of it locate the serial from X0 Y0
# (novice-rubric screen 20261107T081227004Z: "APPROX AS SHOWN" on a DO NOT
# SCALE sheet located it by words only and gave no character height). The
# height is the purchased set's size, named rather than printed as a decimal
# (owner decision 2026-11-19, #3124 item 1: a .14 decimal read .13-.15 at
# .XX, which no standard set meets). The note's rows (the 16-glyph tool row,
# about 40 mm x 9 mm) stand in the empty band above the X dimension's
# (15.34) row, ending left of its extension line at the serial.
SERIAL_NOTE_XY = (0.141, 0.1455)
SERIAL_NOTE = (
    f'STAMP "{SERIAL_TEXT}"\n'
    f"{inch_fraction(SERIAL_HEIGHT_MM, what='serial figure stamp')} FIGURE STAMP"
)
# Serial location from the table corner, the X on a third baseline row clear
# below DeckX's line and witness ends, the Y right of the plan with its text
# below the flange's rear edge.
SERIAL_X_TEXT_XY = (0.137, 0.1315)
SERIAL_Y_LINE_X = 0.2085
SERIAL_Y_TEXT_XY = (SERIAL_Y_LINE_X, 0.1455)
# The deck Ra symbol remains left of the plan and below the R22.2 callout.
DECK_FINISH_XY = (0.040, 0.1855)
DECK_FINISH_FACE_INSET_M = 0.004
HOLE_TOP_CENTER = (0.280, 0.195)
# The front cross-tap view has sheet 5 to itself, at CROSS_TAP_SHEET_SCALE.
# On sheet 2 the band between the plan and this view was too shallow for its
# callouts: the 1.030 D1 dimension pressed on the tap callout and both
# cross-screw leaders landed on one tap (machinist review, run
# 20261106T181023655Z, rule 15). Under sheet 3's bottom view it read as a
# first-angle projection of that third-angle view (run 20261106T183437225Z).
# At 1:2 the view spans x 0.075-0.325 and y 0.126-0.174 about this centre,
# its +X cross-screw axis at (0.299, 0.157).
HOLE_SIDE_CENTER = (0.200, 0.150)
SECTION_CENTER = (0.375, 0.135)
HOLE_TABLE_ANCHOR = (0.018, 0.260)
# drawing-guidelines.md rule 7 (notes: few, flagged, never a method): the socket matched fit is a
# numbered note, flagged from the sockets' hole-table rows (novice-rubric
# screen 20261107T081227004Z: the six-line leader note on A2 broke the two-line
# limit, and the rows named MHA-FR-02 while the leader named MHA-FR-03). It
# names the tube the bores fit and the frame whose sockets they are
# transferred from: MHA-FR-02's bored sockets follow its welded bosses, so the
# top frame is the master and its pattern is carried to the base (#2386,
# owner comment 2026-11-10); the pattern's 8.820 row pitch is past the
# mill's 8.75 Y travel, so neither part can hold it to the table grid in one
# clamping. The table's SIZE cells are generated by SolidWorks and are not
# text-editable, so the note marks their diameter, and now the rows' X/Y, as
# reference. The socket floor corner's limit leads the second row: the
# tube's bottom-end break clears it, so the tube seats flat on the floor
# (owner audit 2026-11-29, inside-corner seats). Two rows under note 1, left
# of the title block (74 glyphs reach x 0.204).
SOCKET_NOTE_NUMBER = 2
SOCKET_FLAG = f"SEE NOTE {SOCKET_NOTE_NUMBER}"
SOCKET_NOTE_XY = (0.020, 0.080)


def socket_note(tags: list[str]) -> str:
    """Numbered note 2 for the socket rows ``tags`` (the generated table tags)."""
    if len(tags) != len(COLUMN_SOCKET_XZ):
        raise ValueError(f"socket note needs {len(COLUMN_SOCKET_XZ)} tags, got {tags!r}")
    return (
        f"{SOCKET_NOTE_NUMBER}. {tags[0]}-{tags[-1]}: MATCHED FIT TO MHA-FR-03 TUBE:"
        " SLIDES IN BY HAND, NO ROCK.\n"
        f"{SOCKET_FLOOR_CORNER_TEXT}. TRANSFER FROM MHA-FR-02 SOCKETS;"
        " TABLE X/Y, <MOD-DIAM> REF."
    )


# The PM-30MV reaches 180 mm of Y (owner measurement 2026-12-08, #4225), so
# the deck is finished in two clampings, the frame turned end for end between
# them: A drills the seats in front of the middle (C1, C3, C5, with R1/R2), B
# finishes the rear face their Y LOC runs from and re-picks A through R1/R2.
# Probed and turned, those three Y LOC stack to 0.156-0.178 mm worst case,
# past the .XXX row's ±.005. Delegated ruling, option (c) (owner question
# timed out 2026-12-08; default applied; owner may reverse; no precedent;
# #2144): their mates take the .XX row's ±.01 -- MHA-FR-05's Ø.313
# drills still float its 1/4-20 hold-downs .011 past C3/C5's bands, and
# MHA-DT-20's .31 notch keeps the lock stud .001 off its walls at the plate's
# nominal pose (.006 at ±.005); test_fr_harmonic_base_drawing books both at
# the printed bands. The native table prints one location precision, so
# each of those rows' NOTE cells names its mate, as C2/C4 and B1 do (machinist
# review of farm run 20261208T231132938Z: a .XXX row with no mate is over-
# specified), over the Y LOC band beside the .XXX cell (review of run
# 20261208T230245067Z: not in a numbered note away from it); X LOC keeps
# ±.005. The two-row cells grow those three rows, so the R table stands lower.
FRONT_BAND_Y_PLACES = 2  # the title block row whose ±.01 the cells print
FRONT_BAND_SEATS = tuple(xz for xz in (LOCK_KNOB_XZ, STOP_SCREW_XZ, *HOLE_XZ) if xz[1] < 0.0)
if FRONT_BAND_SEATS != (LOCK_KNOB_XZ, *(xz for xz in HOLE_XZ if xz[1] < 0.0)) or len(FRONT_BAND_SEATS) != 3:
    raise AssertionError("the Y LOC band is the lock's and the two front hold-downs' only")


def front_band_row_note(mate: str) -> str:
    """A front seat's NOTE cell: its mate over its Y LOC band, the title
    block's FRONT_BAND_Y_PLACES row as printed (.01 for .XX)."""
    band = f"{printed_band_mm(FRONT_BAND_Y_PLACES, unit=UNIT) / LENGTH_UNITS[UNIT]:.{FRONT_BAND_Y_PLACES}f}".removeprefix("0")
    return f"{mate}\nY LOC <MOD-PM>{band}"


# hb-render-6's sheet-2 notes at the default note height: 2.49 mm per
# character and 4.6 mm per row, the text hanging from its top-left anchor.
NOTE_CHAR_M = 0.00249
NOTE_ROW_M = 0.0046
# Sheet-2 hole callout text anchors. The layout audit proves each clears the
# others, the notes, the table, the table's datum origin and every view, and
# that no leader runs through another text (``STEM_ENFORCED_KINDS``).
# SolidWorks centres a callout's text block on its anchor, 1 mm below it
# (hb-callout-cal display data), so the four-line transfer blocks share the
# 0.252 row and grow evenly, with no upward nudge towards the frame. The
# spring and cross-tap callouts moved 0.009 down together, so the spring text
# clears the plan's bottom rim, which struck through it (hb-notes-2 eye pass);
# the spring then moved right, off the datum origin's X axis and its "X"
# label (hb-render-2 eye pass), and on until its whole text sits right of the
# hole it points at (x 0.2716, hb-render-3 display data): its leader leaves
# the near, left shoulder end and rises clear of its own rows, which a leader
# from anywhere under the text cannot. Lowered with the cross-tap by 1 mm, it
# clears the section line's lower "A" arrow and label. The cross-tap block,
# cut to three rows (hb-render-4 eye pass), is centred in the gap between the
# front view and the spring block, about 10 mm clear of each. Naming the
# rig-set step put the spring's thread on a fourth row: its block, now ~20 mm
# tall, drops 2 mm to stay ~2.4 mm under arrow A, and the cross-tap 3 mm, so
# the gap between them stays ~8 mm and the cross-tap still clears the front
# view by ~7 mm.
PEDESTAL_CALLOUT_XY = (0.200, 0.252)
BLOCK_CALLOUT_XY = (0.272, 0.252)
SPRING_CALLOUT_XY = (0.315, 0.1428)
# Sheet 5's cross-tap and clearance callouts stand over the front view
# (HOLE_SIDE_CENTER). A callout
# block centres on its anchor and its shoulder runs about 8.4 mm below it,
# here about 6 mm over the view's top edge. The tap block's right shoulder
# end stops 24 mm short of the +X axis, so its leader drops onto the tap's far
# mouth from the upper left.
CROSS_TAP_CALLOUT_XY = (0.237, 0.188)
# The near-wall clearance block stands right of the +X boss on the same row:
# its leader reaches the same entry from the upper right, so the two
# arrowheads land on opposite sides of the tap instead of one on top of the
# other (machinist review r3, run 20261106T172701582Z).
CROSS_CLEARANCE_CALLOUT_XY = (0.345, 0.188)
# The nameplate callout (#628): three rows, its top row level with the block
# callout's, right of it in the band above the plan and high over section
# arrow A's head and letter. Its near, left shoulder end stands over the
# rear-east nameplate tap, so its leader drops almost straight onto it, east
# of E4's tag and west of section arrow A's shank.
NAMEPLATE_CALLOUT_XY = (0.362, 0.255)
# The holes-sheet plan's view label, top-left corner. Centred over the plan it
# sat under the transfer callouts, and the MHA-DT-02 leader, which has to reach
# the pedestal seats beneath it, ran through "TOP" (hb-render-2 eye pass).
# It now reads beside the plan's top-left corner, left of every leader.
HOLES_TOP_LABEL_XY = (0.170, 0.237)

# Section A-A cuts the socket pair at x = +COLUMN_X and lays machine -Z up the
# sheet, so the lower-Z (front) socket of that pair is the UPPER one on paper.
# Its inner bore wall is the leader target, picked midway between the top of
# the window the cross tap opens through the wall and the socket's mouth on
# the green land: that puts the arrowhead 3.84 mm (1 mm on paper) clear of
# BOTH, so the symbol reads as the bore's and cannot be mistaken for the
# tapped cross hole whose cosmetic thread crowds the same wall. The deck-era
# 4 mm cannot survive: the mouth dropped 3.0 to the land, leaving 7.7 mm of
# bore wall between the window and the mouth.
SECTION_SOCKET_XZ = min(
    (station for station in COLUMN_SOCKET_XZ if station[0] > 0.0),
    key=lambda station: station[1],
)
SOCKET_LEADER_POINT_MM = (
    COLUMN_X,
    (BASE_SCREW_Y + BASE_CROSS_TAP_DRILL_DIA / 2.0 + GREEN_TOP) / 2.0,
    SECTION_SOCKET_XZ[1] + COLUMN_SOCKET_DIAMETER / 2.0,
)
# The symbol sits in the open field on the TOP side of the section, between
# the upper-rim and underside chamfer callouts, so its leader reaches the bore
# by crossing the land outline alone and its text clears both. The shoulder is
# short so the elbow stays out of the cut geometry it points into.
SOCKET_FINISH_SYMBOL_XY = (0.387, 0.1435)
SOCKET_FINISH_SHOULDER = 0.004

# Per-view survivors of the native marked-dimension import. Sheet 1 owns the
# exterior envelope and edge geometry. Sheet 2 owns socket and hole definition.
# Sheet 3 owns the underside pocket.
# Every manufacturing value on the sheets is imported here: the part marks
# and precises them (harmonic_base_spec.DRAWING_DIMENSIONS / DRAWING_PRECISION)
# and these tables only say WHICH view shows each one and WHERE its text sits
# -- the placement-only division drawing-guidelines.md rule 3 (decimal places carry the tolerance) draws. The keeps partition
# SHOWN_PRECISION_BY_NAME exactly, which assert_imported_precision proves at
# the end of the build.
GEOMETRY_TOP_KEEP = {
    # Three lengths stacked above the plan, shortest nearest the outline, and
    # three widths right of it the same way. The widths' texts stagger in y
    # so no value sits on a neighbour's dimension line.
    "BottomLen": (TOP_CENTER[0], 0.256),
    "TopLen": (TOP_CENTER[0], 0.244),
    "DeckLen": (TOP_CENTER[0], 0.230),
    "BottomWid": (0.250, 0.172),
    "TopWid": (0.236, 0.200),
    "DeckWid": (0.222, 0.186),
    "PadCornerRadius": (0.070, 0.236),
    "FlangeCornerRadius": (0.040, 0.215),
    # On the top-left deck corner, reading above the pad radius so the two
    # radial leaders do not cross.
    "DeckCornerRadius": (0.062, 0.252),
    # Pad and deck placed from X0 Y0, the flange's outer sharp corner, at the
    # plan's bottom-left (0.0879, 0.1491): the rear edge runs along the bottom
    # and the west edge up the left (PlanReference, build_fr_harmonic_base).
    # The X baselines stack below the plan, shortest innermost; both texts read
    # right of X0, the 6.35's past its 1.6 mm span and clear of the DeckX
    # witness line at x 0.1033, the 61.6 inside its 15.4 mm span. The Y
    # baselines stack left of the west edge, shortest innermost: their 1.6 mm
    # and 3.3 mm spans are narrower than any text, so the inner one reads below
    # the corner and the outer one above its span, and neither extended line
    # meets the other dimension's witness lines. Each Y text prints LEFT of
    # its dimension line (the leader meets the text box's right border, ~1.6
    # mm short of the line), and DeckY's lower arrow, outside its span, runs
    # ~6.4 mm below X0 Y0, down through the PadY text's rows: on the r4 render
    # (run 20261015T235155114Z) its line at 74.0 mm struck the 6.35 text
    # (68.8-78.9 mm). DeckY's line now stands clear left of that text.
    "PadX": (0.0960, 0.1446),
    "DeckX": (0.0975, 0.1388),
    "PadY": (0.0805, 0.1440),
    "DeckY": (0.0660, 0.1570),
}
SIDE_KEEP = {
    "BottomThickness": (0.073, 0.085),
    # r2b's lower caption row crossed its own witness and the overall-height
    # reference. Lift the whole native text block above both arrow spans.
    "GreenTopHeight": (0.0625, 0.125),
    # Right of the front view, above the deck step it measures at its right
    # end; the 0.75 mm span on paper puts the arrows outside.
    "DeckRise": (0.228, 0.116),
    # The front view, not the plan: a chamfer dimension imports only where its
    # edge shows in profile (farm leaf 20261010T064423Z: the plan import
    # delivered every other plan dimension but this one). Above DeckRise in
    # the strip right of the front view and below the plan, right of the
    # serial's Y reference text (SERIAL_Y_TEXT_XY).
    "DeckEdgeChamfer": (0.218, 0.134),
}
# D1 shows no view offsets: it is transfer-punched through the MHA-DT-20
# pivot bore at MHA-DT-00 step 23 (owner ruling 2026-11-08), so the model's
# nominal PivotSeatReference offsets from the MHA-DT-02 seat are unbanded
# references and cone_set_stack books the transfer instead (#2366). Run
# 20261107T191011860Z (2/3): the two dimensions ran from an untagged
# transferred hole beside a hole table that already locates D1, and read as
# cut-to values against the transfer.
SHOWN_PRECISION_BY_NAME = {
    name: places
    for name, places in DRAWING_PRECISION_BY_NAME.items()
    if name not in PIVOT_SEAT_DIMENSIONS
}
# D1's hole-table row cites numbered note 1, its transfer route.
PIVOT_SEAT_FLAG = "SEE NOTE 1"
# The free origin note sits 8.5 mm below the plan's west edge, a full native
# row pitch clear of the socket-fit note. The theoretical origin, native axes
# and table stay fixed.
HOLE_ORIGIN_NOTE_XY = (0.165, 0.1775)
# #1744: the D1 row carries the same flag where its reference X/Y print. The
# hole table's generated cells are not editable (ITableAnnotation
# IsCellTextEditable: only the header row and custom columns are), so the
# flag sits in a custom NOTE column after SIZE and D1's X/Y stay the native
# model-linked values. The column takes its width from the TAG and LOC
# columns' slack, so the table keeps its native extent beside the notes lane.
# Review b2: the other .XXX-located taps name the part whose pattern they
# match -- the four MHA-FR-05 hold-downs and MHA-DT-20's lock and stop; C1,
# C3 and C5 add their Y LOC band on a second row (front_band_row_note). The
# A1-A4 sockets cite numbered note 2, which names both the tube they fit and
# MHA-FR-02, whose four column sockets their pattern matches.
HOLE_TABLE_NOTE_COLUMN = "NOTE"
HOLE_TABLE_NOTE_COLUMN_WIDTH = 0.029  # SEE NOTE 1 prints ~24.7 mm
HOLE_TABLE_ROW_NOTES: dict[tuple[float, float], str] = {
    PIVOT_SCREW_XZ: PIVOT_SEAT_FLAG,
    STOP_SCREW_XZ: "MHA-DT-20",
    **dict.fromkeys(HOLE_XZ, "MHA-FR-05"),
    **dict.fromkeys(COLUMN_SOCKET_XZ, SOCKET_FLAG),
    LOCK_KNOB_XZ: front_band_row_note("MHA-DT-20"),
    **dict.fromkeys(FRONT_BAND_SEATS[1:], front_band_row_note("MHA-FR-05")),
}
if len(HOLE_TABLE_ROW_NOTES) != 3 + len(HOLE_XZ) + len(COLUMN_SOCKET_XZ) or max(
    len(line.replace("<MOD-PM>", "±"))
    for note in HOLE_TABLE_ROW_NOTES.values()
    for line in note.split("\n")
) > len(PIVOT_SEAT_FLAG):
    raise AssertionError("hole-table notes overlap or outgrow the NOTE column")
HOLE_TABLE_TAG_WIDTH = 0.013
HOLE_TABLE_MIN_LOCATION_WIDTH = 0.018  # 425.60 / Y LOC print ~14 mm
_INSERT_COLUMN_AFTER = 3  # swTableItemInsertPosition_After
_INSERT_COLUMN_DEFAULT_WIDTH = 0  # swInsertColumn_DefaultWidth
_TABLE_SIZE_CAN_CHANGE = 0  # swTableRowColChange_TableSizeCanChange
# Section A-A lays machine +Y across the sheet, so the spotface depth -- a
# machine-Z value, which the rotation lays UP the sheet -- sits off the rear
# end it cuts.
# Both edge breaks land on the view's top-left corner, so their text stacks in
# the strip between the view (right edge 387.3 mm) and the sheet's right inner
# border (419.1 mm). The native layout audit measured what that strip costs:
# the underside break's text parked 67 mm below its own feature ran its
# dimension line straight through the socket-bore Ra symbol, and both chamfer
# captions ran off the sheet edge -- 433.6 mm on a 431.8 mm sheet. Both texts
# now sit beside the corner they dimension, captions inside the border.
SECTION_KEEP = {
    "TopRimChamfer": (0.400, 0.189),
    "BottomEdgeChamfer": (0.385, 0.1633),
    # Right of the section, not left: a display dimension anchors where
    # its leader meets the text box border, so a position LEFT of the
    # spotface ran the block back across the front cross-tap view (seen
    # on the 200 dpi sheet-2 render).  This lands it in the same
    # 382-418 mm callout column the two dimensions above use, ABOVE its own
    # dimension line: the leader drops from the arrow to the block's bottom-left
    # corner, so a block straddling the dimension line gets its widest row
    # struck by that drop (measured at y 0.103).
    "SpotFaceDepth": (0.3845, 0.1186),
}
# Sheet 5 stations at 1:2 around HOLE_SIDE_CENTER (view x 0.075-0.325, y
# 0.126-0.174; cross-screw axes at x 0.101 and 0.299, y 0.157).
HOLE_SIDE_KEEP = {
    # Upper left of the -X boss, its leader dropping onto that spotface.
    "SpotFaceDia": (0.062, 0.200),
    # The dimension line 10.6 mm left of the flange; its value and three
    # caption lines centre about 22 mm further left (sheet-2 display data),
    # 7 mm inside the frame.
    "CrossScrewAxisHeight": (0.064, 0.1215),
    # Two baselines beneath the front view, above its label, both from the
    # flange's west face (the table's X0), shortest innermost: at 1:2 the near
    # tap's 15.8 mm witness span (x 85.7-101.5 mm) holds its 10.9 mm text
    # centred, 2.4 mm clear of each extension line (at x 0.088 the flange's
    # line struck it, run 20261106T191202377Z), and the far tap's text sits
    # mid-span on the outer row.
    "CrossTapX": (0.0936, 0.117),
    "CrossTapFarX": (0.186, 0.106),
}
# The front view's label, centred under the view and about 6 mm under the
# 16.756 text (the label anchors at its left end).
HOLE_SIDE_LABEL_XY = (0.1875, 0.093)
# Location and height dimensions print value and band only (rule 7); the
# extension lines show the faces (novice-rubric screen 20261107T081227004Z
# struck GREEN LAND FROM UNDERSIDE, DECK ABOVE LAND, CROSS-SCREW AXIS FROM
# FLANGE UNDERSIDE and 4X TAPS ON SOCKET AXES). A size callout may still name
# its feature.
GEOMETRY_CALLOUTS = {
    "PadCornerRadius": "PAD",
    "FlangeCornerRadius": "FLANGE",
    "DeckCornerRadius": "DECK",
    "DeckEdgeChamfer": "X 45<MOD-DEG>\nDECK EDGE",
}
# One chamfer feature breaks both plates' top edges all round, so its caption
# names both edges rather than whichever one the import attached to: "TOP
# RIMS" left the builder asking which edges (machinist review run
# 20261113T004626415Z, 2/3, rule 1). Each row stays inside this 32 mm column;
# a wider caption row leaves the sheet (see SECTION_KEEP).
SECTION_CALLOUTS = {
    "TopRimChamfer": "X 45<MOD-DEG>\nFLANGE + PAD\nTOP EDGES",
    "BottomEdgeChamfer": "X 45<MOD-DEG>\nUNDERSIDE",
}
# One spotface callout in symbol form (rule 26): sheet 5's diameter carries
# count, symbol, size, the depth as REF and the mate beside the seat it
# makes, and section A-A's banded depth is the plain dimension that locates
# the floor the REF points at (the rule's own `<HOLE-DEPTH> (.235)` form).
# The depth keeps its count but no spotface or depth symbol: dressed as
# '4X <spot> <depth> .169 +.020/.000' it read as a second spotface callout
# missing its diameter (machinist review run
# 20261117T111407559Z, 2/3, rule 26). The count rides the lane above the
# value: the value row alone is 29 mm from x 385 mm, and a longer row runs its
# stacked +.020/.000 through the right border (run 20261107T121814924Z, 3/3).
SPOTFACE_DEPTH_REF = f"({BASE_SPOTFACE_DEPTH / 25.4:.3f})".replace("(0.", "(.")
SECTION_ABOVE_CALLOUTS = {"SpotFaceDepth": "4X"}
HOLE_SIDE_AFFIXES = {
    "SpotFaceDia": ("4X <HOLE-SPOT> <MOD-DIAM>", f" <HOLE-DEPTH> {SPOTFACE_DEPTH_REF}"),
}
# Counts, not words, on section B-B's heights: the four lug bottoms share one
# level, and the cross rib's relief is the long rib's by equation.
UNDERSIDE_SECTION_AFFIXES = {"LugBottom": ("4X ", ""), "RibRelief": ("2X ", "")}
# The floor-corner limit rides over the mate it lets seat flat (owner audit
# 2026-11-29, inside-corner seats; fr_harmonic_base_notes).
HOLE_SIDE_CALLOUTS = {
    "SpotFaceDia": f"{SPOTFACE_FLOOR_CORNER_TEXT}\nSEATS MHA-FR-VN-53"
}

# Layout belongs to physical model X/Z stations, never generated tag letters.
# Keep the proven anchors when native size families merge or re-letter.
HOLE_TAG_STATION_POSITIONS = {
    # Native R7 A1/A2 crossed the deck's west edge at x238.25 mm. Move
    # the lower tag below the flange and the upper tag into the clear west
    # green-land lane. Native leaders retain the physical socket attachments.
    **dict(zip(
        sorted((xz for xz in COLUMN_SOCKET_XZ if xz[0] < 0.0), key=lambda xz: -xz[1]),
        ((0.229, 0.1555), (0.229, 0.212)),
        strict=True,
    )),
    # Larger Z is lower on the top view. Both east socket labels stay in the
    # clear gutter beyond the A-A cut line at x329.2 mm.
    **dict(zip(
        sorted((xz for xz in COLUMN_SOCKET_XZ if xz[0] > 0.0), key=lambda xz: -xz[1]),
        ((0.344, 0.176), (0.344, 0.215)),
        strict=True,
    )),
    # Native R6 stop/lock ink: 3.52 mm gap against a 5.40 mm row pitch.
    # Lower only the stop text 4 mm: 3.52 + 4 = 7.52 mm, 2.12 mm headroom.
    # Keep its physical rim and the R6-proven lock/callout routes unchanged.
    STOP_SCREW_XZ: (0.247, 0.212),
    PIVOT_SCREW_XZ: (0.2456, 0.1550),
    # Native R5: the lock's default tag (then C1) crossed the pedestal leader.
    # Put its text between the measured A2 and stop-tag boxes, not over A2 at
    # x232 mm. The R5 replay includes the fixed lock rim and the whole proposed
    # text/shoulder/leader envelope: 1.04 mm west of the unchanged pedestal
    # diagonal, 1.80 mm east of A2. The stop's 4 mm drop widens that old
    # whole-annotation gap from 1.78 to 5.78 mm; the enforced merged-blocks
    # budget above uses R6's actual ink, not these leader-inclusive boxes.
    LOCK_KNOB_XZ: (0.2425, 0.2230),
    # West pair, then east pair; larger Z before smaller Z in each pair.
    # These are the support pattern's source geometry semantics, not native
    # table row order. The west/larger-Z label stays short of its east neighbor
    # and west of the transferred nameplate tap.
    **dict(zip(
        sorted(HOLE_XZ, key=lambda xz: (xz[0], -xz[1])),
        ((0.297, 0.1895), (0.289, 0.206), (0.312, 0.173), (0.312, 0.214)),
        strict=True,
    )),
}
_CRITICAL_HOLE_TAG_STATIONS = (
    PIVOT_SCREW_XZ,
    *sorted(HOLE_XZ, key=lambda xz: math.dist(xz, PIVOT_SCREW_XZ))[:2],
)
_TABLE_LOCATION_TOLERANCE_MM = 0.02
# The tap drill prints its .XXX drill size; its MIN depth and the full-thread
# depth print .XX (machinist review at 1db35fba4: only a continuous lead
# through both walls is stated, which the .010 band serves; the bottoming
# lead is proven at that band in fr_harmonic_base_fasteners).
CROSS_TAP_CALLOUT_PRECISION = {"hw-tapdrldia": 3, "hw-tapdrldepth": 2, "hw-threaddepth": 2}

# Hole-table origin is the finished plate's lower-left theoretical sharp
# corner. The physical corner is filleted, so the native table is seeded from
# the two visible outer edges and reattached to a retained view point there.
_TABLE_ORIGIN_XY = (
    HOLE_TOP_CENTER[0] - BOTTOM_LENGTH * VIEW_SCALE / 2000.0,
    HOLE_TOP_CENTER[1] - BOTTOM_REAR_Z * VIEW_SCALE / 1000.0,
)


def _plan_xy(
    x_mm: float, z_mm: float, *, center: tuple[float, float] = TOP_CENTER
) -> tuple[float, float]:
    """Sheet point for a machine X/Z station in one top view."""
    return (
        center[0] + x_mm * VIEW_SCALE / 1000.0,
        center[1] - z_mm * VIEW_SCALE / 1000.0,
    )


def _hole_rim(x_mm: float, z_mm: float, diameter_mm: float) -> tuple[float, float]:
    """Sheet pick on a hole-sheet plan rim, offset in machine +X."""
    return _plan_xy(x_mm + diameter_mm / 2.0, z_mm, center=HOLE_TOP_CENTER)


def _cross_hole_circle(
    view: Any, *, z_mm: float, radius_mm: float, x_mm: float, label: str
) -> Any:
    """The one visible cross-screw circle of ``radius_mm`` at ``z_mm``."""
    center = (x_mm / 1000.0, BASE_SCREW_Y / 1000.0, z_mm / 1000.0)
    radius = radius_mm / 1000.0
    matches = []
    for raw in visible_view_entities(view, 1, label=label):
        edge = _early_bound(raw, "IEdge")
        curve = _early_bound(edge.GetCurve(), "ICurve")
        if not curve.IsCircle():
            continue
        values = tuple(float(value) for value in curve.CircleParams)
        if abs(values[6] - radius) > 1e-7:
            continue
        if any(abs(values[index] - center[index]) > 1e-7 for index in range(3)):
            continue
        if abs(abs(values[5]) - 1.0) > 1e-7:
            continue
        matches.append(edge)
    if len(matches) != 1:
        raise RuntimeError(f"expected one {label} edge, found {len(matches)}")
    return matches[0]


# The Hole Wizard's own feature names (build_fr_harmonic_base).
CROSS_TAP_FEATURES = ("BaseCrossTapsFront", "BaseCrossTapsRear")


@_telemetry.traced("drawing.base_cross_tap_edge")
def _cross_tap_edge(view: Any, *, x_mm: float = COLUMN_X) -> Any:
    """Pick the far-wall tap's mouth where its drill breaks into the socket.

    The near-wall clearance consumes the tap's entry rim on the spotface
    floor. Looking down the axis, the drill-bottom circle projects onto the
    far mouth and is hidden behind it: the view lists no such circle (leaf
    20261105T200327Z) and maps none (20261105T203243Z). The mouth itself, the
    tap cylinder's intersection with the socket bore, is the visible edge --
    the one a radial hole in a shaft shows. It is found on the tap feature's
    far-wall cylinder, the face that ends at the drill-bottom circle.
    """
    center = (
        x_mm / 1000.0,
        BASE_SCREW_Y / 1000.0,
        (BASE_SCREW_SEAT_Z - CASTING_TAP_DRILL_DEPTH) / 1000.0,
    )
    radius = BASE_CROSS_TAP_DRILL_DIA / 2000.0
    part = _early_bound(_early_bound(view, "IView").ReferencedDocument, "IPartDoc")
    far_walls = []
    for name in CROSS_TAP_FEATURES:
        feature = part.FeatureByName(name)
        if feature is None:
            raise RuntimeError(f"base cross-tap feature {name!r} is missing")
        for raw_face in _early_bound(feature, "IFeature").GetFaces() or ():
            face = _early_bound(raw_face, "IFace2")
            if not _early_bound(face.GetSurface(), "ISurface").IsCylinder():
                continue
            edges = [_early_bound(raw, "IEdge") for raw in face.GetEdges() or ()]
            for edge in edges:
                curve = _early_bound(edge.GetCurve(), "ICurve")
                if not curve.IsCircle():
                    continue
                values = tuple(float(value) for value in curve.CircleParams)
                if (
                    abs(values[6] - radius) <= 1e-7
                    and all(abs(values[i] - center[i]) <= 1e-7 for i in range(3))
                    and abs(abs(values[5]) - 1.0) <= 1e-7
                ):
                    far_walls.append(edges)
                    break
    # The kernel may split the cylinder (and its bottom circle) at a seam.
    if not far_walls:
        raise RuntimeError("found no base cross-tap far-wall cylinder")
    mouths = []
    for edge in (edge for edges in far_walls for edge in edges):
        curve = _early_bound(edge.GetCurve(), "ICurve")
        if curve.IsCircle() or curve.IsLine():
            continue
        shown = _early_bound(view, "IView").GetCorrespondingEntity(edge)
        if shown is not None:
            start = tuple(round(float(v), 7) for v in tuple(edge.GetCurveParams2())[:3])
            mouths.append((start, shown))
    if not mouths:
        raise RuntimeError("base cross-tap far mouth has no visible view edge")
    _telemetry.info(f"base cross-tap far mouth: {len(mouths)} visible edge(s)")
    return min(mouths, key=lambda item: item[0])[1]


@_telemetry.traced("drawing.base_cross_clearance_edge")
def _cross_clearance_edge(view: Any, *, x_mm: float = COLUMN_X) -> Any:
    """Pick the near-wall clearance entry, not the larger spotface circle."""
    return _cross_hole_circle(
        view,
        z_mm=BASE_SCREW_SEAT_Z,
        radius_mm=NEAR_WALL_CLEARANCE_DIAMETER / 2.0,
        x_mm=x_mm,
        label="base cross near-wall clearance entry",
    )


# The near-wall clearance is drilled full diameter until it opens into the
# socket: its native blind depth ("<HOLE-DEPTH> <hw-depth>") becomes that
# instruction on its own row, the count aggregates both two-hole features
# like the cross-tap's, and the diameter stays the Hole Wizard variable.
CROSS_CLEARANCE_EXTENT_TEXT = "DRILL TO SOCKET"
CROSS_CLEARANCE_PRECISION = {"hw-diam": 3}
_BLIND_DEPTH_TOKENS = re.compile(r"<HOLE-DEPTH>\s*<hw-depth>")


def _cross_clearance_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """Aggregate the count and swap the one blind depth for DRILL TO SOCKET."""
    if set(definitions) != {5, 6, 7, 8}:
        raise RuntimeError(f"unexpected cross clearance callout parts: {definitions!r}")
    depths = {
        part: len(_BLIND_DEPTH_TOKENS.findall(text))
        for part, text in definitions.items()
    }
    counts = {part: text.count("<NUM_INST>") for part, text in definitions.items()}
    if sorted(depths.values()) != [0, 0, 0, 1] or sorted(counts.values()) != [
        0,
        0,
        0,
        1,
    ]:
        raise RuntimeError(
            f"cross clearance callout has no single count and blind depth: {definitions!r}"
        )
    quantity = str(len(COLUMN_SOCKET_XZ))
    updated = {
        part: _BLIND_DEPTH_TOKENS.sub(
            f"\n{CROSS_CLEARANCE_EXTENT_TEXT}", text.replace("<NUM_INST>", quantity)
        )
        for part, text in definitions.items()
    }
    rewritten = "\n".join(updated.values())
    if "<hw-depth>" in rewritten or "<HOLE-DEPTH>" in rewritten:
        raise RuntimeError(f"cross clearance rewrite left a depth: {updated!r}")
    return updated


@_telemetry.traced("drawing.base_cross_clearance_callout_text")
def _set_cross_clearance_callout_text(display: Any) -> None:
    """State 4X and DRILL TO SOCKET without severing the diameter variable."""
    definitions = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    updated = _cross_clearance_callout_definitions(definitions)
    for definition_part, writable_part in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition_part] != definitions[definition_part]:
            display.SetText(writable_part, updated[definition_part])
    persisted = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    resolved = "\n".join(str(display.GetText(part) or "") for part in (1, 2, 3, 4))
    diameter = f"{NEAR_WALL_CLEARANCE_DIAMETER / 25.4:.3f}".lstrip("0")
    if (
        persisted != updated
        or resolved.count(CROSS_CLEARANCE_EXTENT_TEXT) != 1
        or f"{len(COLUMN_SOCKET_XZ)}X " not in resolved
        or "<HOLE-DEPTH>" in resolved
        or diameter not in resolved
    ):
        raise RuntimeError(
            "cross clearance count or DRILL TO SOCKET did not persist: "
            f"definitions={persisted!r}, resolved={resolved!r}"
        )


@_telemetry.traced("drawing.base_cross_tap_readback")
def _check_cross_tap_callout(display: Any) -> None:
    expected = {
        "hw-tapdrldia": BASE_CROSS_TAP_DRILL_DIA,
        "hw-tapdrldepth": BASE_CROSS_TAP_SPEC.depth_mm,
        "hw-threaddepth": BASE_CROSS_TAP_SPEC.overrides_mm["ThreadDepth"],
    }
    expected_strings = {
        "hw-threaddesc": "10-32 UNF",
        "hw-threadclass": BASE_CROSS_TAP_SPEC.thread_class,
    }
    found = set()
    for raw in display.GetHoleCalloutVariables() or ():
        late = dynamic_dispatch(raw._oleobj_)
        name = str(late.VariableName)
        if name in expected_strings:
            if int(late.Type) != 3:
                raise RuntimeError(f"base tap callout {name} is not a string variable")
            actual = str(_early_bound(raw, "ICalloutStringVariable").String or "")
            if actual.strip(" -") != expected_strings[name]:
                raise RuntimeError(
                    f"base tap callout {name}: {actual!r} != {expected_strings[name]!r}"
                )
            found.add(name)
            continue
        if name not in expected:
            raise RuntimeError(f"unexpected base tap callout variable {name!r}")
        if int(late.Type) != 1:
            raise RuntimeError(f"base tap callout {name} is not a length variable")
        length = _early_bound(raw, "ICalloutLengthVariable")
        actual_mm = float(length.Length) * 1000.0
        if abs(actual_mm - expected[name]) > 1e-5:
            raise RuntimeError(
                f"base tap callout {name}: {actual_mm} != {expected[name]} mm"
            )
        if int(length.Precision) != CROSS_TAP_CALLOUT_PRECISION[name]:
            raise RuntimeError(
                f"base tap callout {name} prints {length.Precision} decimals, "
                f"not {CROSS_TAP_CALLOUT_PRECISION[name]}"
            )
        found.add(name)
    required = set(expected) | set(expected_strings)
    # Formatting can remove the unused class variable from the returned list.
    # If SolidWorks retains it, its model-owned value still has to agree.
    required.discard("hw-threadclass")
    found.discard("hw-threadclass")
    if found != required:
        raise RuntimeError(
            f"base tap callout is missing native variables: {required - found}"
        )


def _set_cross_tap_callout_text(display: Any) -> None:
    """Aggregate both two-hole features and call the drill depth a minimum.

    Neither edit resolves a native size/depth token: the writable callout part
    keeps them, so the Hole Wizard variables stay associative.
    """
    definitions = {
        definition_part: str(display.GetText(definition_part) or "")
        for definition_part in (5, 6, 7, 8)
    }
    # swDimensionTextCalloutAboveDefinition=7 pairs with writable
    # swDimensionTextCalloutAbove=3; the raw count is not its resolved "2X".
    definition = definitions[7]
    if (
        not definition.lstrip().startswith("<NUM_INST>X ")
        or definition.count("<NUM_INST>") != 1
        or "<hw-tapdrldia>" not in definition
        or "<hw-tapdrldepth>" not in definition
        or not str(display.GetText(3) or "").lstrip().startswith("2X ")
    ):
        raise RuntimeError(f"expected one native two-instance drill definition: {definitions!r}")
    quantity = len(COLUMN_SOCKET_XZ)
    # The tap drill only has to reach deep enough for the bottoming tap to cut
    # full thread, so its depth is a MINIMUM, not the two-place band "48.00"
    # asked the shop to hold (2026-09 review).
    updated = definition.replace("<NUM_INST>", str(quantity), 1).replace(
        "<hw-tapdrldepth>", "<hw-tapdrldepth> MIN", 1
    )
    display.SetText(3, updated)
    resolved = str(display.GetText(3) or "")
    if (
        str(display.GetText(7)) != updated
        or not resolved.lstrip().startswith(f"{quantity}X ")
        or " MIN" not in resolved
        or any(
            str(display.GetText(part) or "") != definitions[part]
            for part in (5, 6, 8)
        )
    ):
        raise RuntimeError("aggregate cross-tap quantity or untouched native definitions did not persist")


def _omit_base_callout_thread_class(display: Any, *, label: str) -> None:
    """Omit only the title-block default, never a nondefault native class."""
    classes = []
    for raw in display.GetHoleCalloutVariables() or ():
        variable = dynamic_dispatch(raw._oleobj_)
        if str(variable.VariableName) == "hw-threadclass":
            if int(variable.Type) != 3:
                raise RuntimeError(f"{label}: native thread class is not a string")
            classes.append(str(_early_bound(raw, "ICalloutStringVariable").String or "").strip(" -"))
    if classes != ["2B"]:
        raise RuntimeError(f"{label}: expected one title-block-default native class, got {classes!r}")
    omit_title_block_thread_class(display, label=label)
    resolved = [str(display.GetText(part) or "") for part in (1, 2, 3, 4)]
    if any("2B" in text for text in resolved):
        raise RuntimeError(f"{label}: callout still prints its class: {resolved!r}")


def _horizontal_base_edge(view: Any, height_mm: float) -> Any:
    candidates = []
    for raw in visible_view_entities(view, 1, label="base height edges"):
        edge = _early_bound(raw, "IEdge")
        if not _early_bound(edge.GetCurve(), "ICurve").IsLine():
            continue
        x0, y0, z0, x1, y1, z1 = tuple(edge.GetCurveParams2())[:6]
        if (
            abs(y0 - height_mm / 1000.0) < 1e-7
            and abs(y1 - y0) < 1e-7
            and abs(z1 - z0) < 1e-7
            and abs(x1 - x0) > 1e-6
        ):
            candidates.append((abs(x1 - x0), edge))
    if not candidates:
        raise RuntimeError(f"base front lacks a horizontal edge at {height_mm} mm")
    return max(candidates, key=lambda item: item[0])[1]


def _add_base_height(
    adapter: Any,
    view: Any,
    upper_edge: Any,
    expected_mm: float,
    text_xy: tuple[float, float],
    label: str,
    *,
    lower_entity: Any | None = None,
) -> Any:
    drawing = adapter.currentModel
    if not _early_bound(drawing, "IDrawingDoc").ActivateView(view_name(adapter, view)):
        raise RuntimeError(f"failed to activate {label} view")
    drawing.ClearSelection2(True)
    lower = _horizontal_base_edge(view, 0.0) if lower_entity is None else lower_entity
    for index, edge in enumerate((lower, upper_edge)):
        if not view.SelectEntity(edge, index > 0):
            raise RuntimeError(f"failed to select {label} edge {index}")
    display = drawing.AddVerticalDimension2(*text_xy, 0.0)
    drawing.ClearSelection2(True)
    if display is None:
        raise RuntimeError(f"failed to create {label}")
    display = _early_bound(display, "IDisplayDimension")
    actual_mm = (
        float(_early_bound(display.GetDimension2(0), "IDimension").SystemValue) * 1000.0
    )
    if abs(actual_mm - expected_mm) > 1e-5:
        raise RuntimeError(f"{label} measured {actual_mm}, expected {expected_mm} mm")
    return display


def _attached_note(
    adapter: Any,
    view: Any,
    edge: Any,
    text: str,
    position: tuple[float, float],
) -> None:
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(
        view_name(adapter, view)
    ):
        raise RuntimeError("failed to activate base feature-note view")
    note = add_note(adapter, text, *position)
    if note is None:
        raise RuntimeError(f"failed to create base feature note {text!r}")
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    if not annotation.SetAttachedEntities(dispatch_array([edge])):
        raise RuntimeError(f"failed to attach base feature note {text!r}")
    if annotation.SetLeader3(1, 0, True, False, False, False) != 0:
        raise RuntimeError(f"failed to give base feature note a leader: {text!r}")
    if not annotation.SetPosition2(*position, 0.0):
        raise RuntimeError(f"failed to position base feature note {text!r}")
    if int(annotation.GetAttachedEntityCount3()) != 1:
        raise RuntimeError(f"base feature note lost its source edge: {text!r}")


def _serial_edge(view: Any) -> Any:
    candidates = []
    for raw in visible_view_entities(view, 1, label="base stamped identifier"):
        edge = _early_bound(raw, "IEdge")
        values = tuple(float(value) for value in edge.GetCurveParams2())
        x0, y0, z0, x1, y1, z1 = values[:6]
        if max(abs(y0 - STACK_HEIGHT / 1000.0), abs(y1 - STACK_HEIGHT / 1000.0)) > 1e-7:
            continue
        distance = (
            ((x0 + x1) / 2.0 - SERIAL_XZ[0] / 1000.0) ** 2
            + ((z0 + z1) / 2.0 - SERIAL_XZ[1] / 1000.0) ** 2
        ) ** 0.5
        if distance < SERIAL_HEIGHT_MM / 1000.0:
            candidates.append((distance, edge))
    if not candidates:
        raise RuntimeError("base stamped identifier lacks a visible source edge")
    return min(candidates, key=lambda item: item[0])[1]


def _table_cells(table: Any, columns: int) -> tuple[tuple[str, ...], ...]:
    return tuple(
        tuple(
            str(table.DisplayedText2(row, column, False) or "").strip()
            for column in range(columns)
        )
        for row in range(int(table.RowCount))
    )


class _HoleTableRow(NamedTuple):
    index: int
    tag: str
    location_mm: tuple[float, float]


def _hole_table_station_rows(table: Any) -> dict[tuple[float, float], _HoleTableRow]:
    """Resolve every native row to exactly one model station, independent of tag order.

    LOC cells use the theoretical lower-left datum and print .XXX in the
    sheet's unit; within the same 0.02 mm tolerance as the insertion helper.
    """
    row_count, column_count = int(table.RowCount), int(table.ColumnCount)
    # Include one excess row in a bounded failure inventory, never a COM repr.
    cells = tuple(
        tuple(str(table.DisplayedText2(row, column, False) or "").strip()
              for column in range(min(column_count, 4)))
        for row in range(min(row_count, len(TABLE_HOLES) + 2))
    )
    _telemetry.info(
        f"native base hole-table rows: shape={row_count}x{column_count}, "
        f"cells={tuple(tuple(value[:160] for value in row) for row in cells)!r}"
    )
    if row_count != len(TABLE_HOLES) + 1 or column_count not in (4, 5):
        raise RuntimeError("native base hole-table station/row bijection has wrong row/column count")
    expected = {
        (x, z): (x + BOTTOM_LENGTH / 2.0, BOTTOM_WIDTH / 2.0 - z)
        for x, z, _diameter in TABLE_HOLES
    }
    if len(expected) != len(TABLE_HOLES):
        raise RuntimeError("base hole-table model stations are not unique")
    resolved = {}
    tags = set()
    for index, row in enumerate(cells[1:], 1):
        tag = row[0]
        if not tag or tag in tags:
            raise RuntimeError(f"duplicate or empty native hole-table tag at row {index}: {tag!r}")
        tags.add(tag)
        try:
            location = tuple(float(row[k]) * LENGTH_UNITS[UNIT] for k in (1, 2))
        except ValueError as error:
            raise RuntimeError(f"invalid native hole-table coordinates at row {index}: {row!r}") from error
        if not all(math.isfinite(value) for value in location):
            raise RuntimeError(f"nonfinite native hole-table coordinates at row {index}: {row!r}")
        matches = [
            station for station, wanted in expected.items()
            if all(abs(actual - target) <= _TABLE_LOCATION_TOLERANCE_MM
                   for actual, target in zip(location, wanted))
        ]
        if len(matches) != 1:
            raise RuntimeError(
                f"native hole-table row {index} needs one model station, "
                f"got {matches!r}: {row!r}; bound={tuple(resolved.items())!r}"
            )
        station = matches[0]
        if station in resolved:
            raise RuntimeError(f"duplicate native hole-table station {station!r} at row {index}")
        resolved[station] = _HoleTableRow(index, tag, location)
    if set(resolved) != set(expected):
        raise RuntimeError(f"native hole-table stations missing: {set(expected) - set(resolved)!r}")
    _telemetry.info(f"native base hole-table station binding: {tuple(resolved.items())!r}")
    return resolved


def _annotate_hole_table_rows(table: Any) -> tuple[tuple[tuple[str, ...], ...], float]:
    """Write HOLE_TABLE_ROW_NOTES into a custom NOTE column of the generated table.

    Returns the generated TAG/X LOC/Y LOC/SIZE cells and the native table
    width, which the notes must leave unchanged through every rebuild.
    """
    if int(table.ColumnCount) != 4:
        raise RuntimeError("hole-table notes expect the native four-column hole table")
    stations = _hole_table_station_rows(table)
    generated = _table_cells(table, 4)
    widths = tuple(float(table.GetColumnWidth(column)) for column in range(4))
    location_width = (
        sum(widths[:3]) - HOLE_TABLE_TAG_WIDTH - HOLE_TABLE_NOTE_COLUMN_WIDTH
    ) / 2.0
    if location_width < HOLE_TABLE_MIN_LOCATION_WIDTH:
        raise RuntimeError(
            f"hole-table TAG/LOC slack cannot hold the NOTE column: widths={widths!r}"
        )
    inserted = table.InsertColumn2(
        _INSERT_COLUMN_AFTER, 3, HOLE_TABLE_NOTE_COLUMN, _INSERT_COLUMN_DEFAULT_WIDTH
    )
    if inserted is not True:
        raise RuntimeError("native hole table refused the NOTE column")
    if table.SetColumnTitle2(4, HOLE_TABLE_NOTE_COLUMN, False) is not True:
        raise RuntimeError("native hole-table NOTE column title did not set")
    for station, note in HOLE_TABLE_ROW_NOTES.items():
        row = stations[station].index
        if table.IsCellTextEditable(row, 4) is not True:
            raise RuntimeError(f"native hole-table NOTE cell at row {row} is not editable")
        table.SetText2(row, 4, False, note)
    for column, width in (
        (0, HOLE_TABLE_TAG_WIDTH),
        (1, location_width),
        (2, location_width),
        (4, HOLE_TABLE_NOTE_COLUMN_WIDTH),
    ):
        actual = float(table.SetColumnWidth(column, width, _TABLE_SIZE_CAN_CHANGE))
        if abs(actual - width) > 1e-6:
            raise RuntimeError(f"hole-table column {column} width did not persist: {actual!r}")
    _check_hole_table_notes(table, generated, sum(widths))
    _telemetry.info(
        f"hole-table notes: rows={ {stations[s].tag: n for s, n in HOLE_TABLE_ROW_NOTES.items()}!r}, "
        f"column_type={table.GetColumnType2(4, False)!r}, "
        f"native_widths_mm={tuple(round(w * 1000.0, 3) for w in widths)!r}, "
        f"location_width_mm={location_width * 1000.0:.3f}"
    )
    return generated, sum(widths)


def _check_hole_table_notes(
    table: Any, generated: tuple[tuple[str, ...], ...], width: float
) -> None:
    """Only the custom column changed: rows noted, generated cells and extent kept."""
    if int(table.ColumnCount) != 5:
        raise RuntimeError("hole table lost or duplicated the NOTE column")
    cells = _table_cells(table, 5)
    if tuple(row[:4] for row in cells) != generated:
        raise RuntimeError(f"NOTE column changed generated hole-table cells: {cells!r}")
    stations = _hole_table_station_rows(table)
    notes = {
        stations[station].index: note for station, note in HOLE_TABLE_ROW_NOTES.items()
    }
    expected = tuple(
        HOLE_TABLE_NOTE_COLUMN if index == 0 else notes.get(index, "")
        for index, row in enumerate(cells)
    )
    # A two-row cell may read back with CRLF breaks.
    actual = tuple(
        row[4].upper() if index == 0 else row[4].replace("\r\n", "\n")
        for index, row in enumerate(cells)
    )
    if actual != expected:
        raise RuntimeError(f"hole-table NOTE column did not persist: {actual!r}")
    actual_width = sum(float(table.GetColumnWidth(column)) for column in range(5))
    if abs(actual_width - width) > 1e-5:
        raise RuntimeError(
            f"NOTE column changed the hole-table width: {actual_width!r} != {width!r}"
        )



def _spread_hole_tags(view: Any, table: Any) -> None:
    # Inventory before resolving/moving: a failure must distinguish missing
    # native rows from a traversal/text mismatch. Ordinary notes are not tags.
    notes = []
    inventory = []
    type_counts = {}
    for raw in _early_bound(view, "IView").GetAnnotations() or ():
        annotation = _early_bound(raw, "IAnnotation")
        kind = int(annotation.GetType())
        type_counts[kind] = type_counts.get(kind, 0) + 1
        if kind != 6:  # swNote
            continue
        note = _early_bound(annotation.GetSpecificAnnotation(), "INote")
        text = str(note.GetText())
        notes.append((annotation, note, text.strip()))
        if len(inventory) < 64:
            inventory.append(text[:160])
    _telemetry.info(
        f"native base hole-view inventory: types={type_counts!r}, "
        f"notes={inventory!r}, note_count={len(notes)}"
    )
    rows = _hole_table_station_rows(table)
    if not set(HOLE_TAG_STATION_POSITIONS) <= set(rows):
        raise RuntimeError("native hole-tag layout contains a station outside the hole table")
    table_tags = {row.tag for row in rows.values()}
    annotations = {}
    duplicates = set()
    extras = set()
    for annotation, note, tag in notes:
        if tag not in table_tags:
            # InsertHoleTable3 uses automatic alphanumeric tags. Keep unrelated
            # manufacturing notes, but refuse orphan native tag-shaped notes.
            if re.fullmatch(r"[A-Z]+[0-9]+", tag):
                extras.add(tag)
            continue
        if tag in annotations:
            duplicates.add(tag)
        annotations[tag] = (annotation, note)
    missing = table_tags - set(annotations)
    if missing or duplicates or extras:
        raise RuntimeError(
            f"native table/view tag bijection failed: missing={sorted(missing)!r}, "
            f"duplicate={sorted(duplicates)!r}, extra={sorted(extras)!r}"
        )
    for station, position in HOLE_TAG_STATION_POSITIONS.items():
        row = rows[station]
        annotation, note = annotations[row.tag]
        if annotation.SetLeader3(1, 0, True, False, False, False) != 0:
            raise RuntimeError(f"failed to give native hole tag {row.tag} a leader")
        if not annotation.SetPosition2(*position, 0.0):
            raise RuntimeError(f"failed to reposition native hole tag {row.tag}")
        if str(note.GetText()).strip() != row.tag:
            raise RuntimeError(f"moving native hole tag changed its text: {row.tag}")
        if station in _CRITICAL_HOLE_TAG_STATIONS:
            points = tuple(float(value) for value in annotation.GetLeaderPointsAtIndex(0) or ())
            if len(points) < 6 or len(points) % 3 or not all(math.isfinite(v) for v in points):
                raise RuntimeError(f"native hole tag {row.tag} has no complete finite leader: {points!r}")
            expected = tuple(
                origin + coordinate * VIEW_SCALE / 1000.0
                for origin, coordinate in zip(_TABLE_ORIGIN_XY, row.location_mm)
            )
            endpoint = points[-3:-1]
            if math.dist(endpoint, expected) > 0.001:
                raise RuntimeError(
                    f"native {row.tag} leader does not reach its table hole: "
                    f"station={station!r}, table_mm={row.location_mm!r}, "
                    f"end={endpoint!r}, centre={expected!r}"
                )
            _telemetry.info(
                f"native hole binding: tag={row.tag}, station={station!r}, "
                f"table_mm={row.location_mm!r}, leader_end={endpoint!r}, centre={expected!r}"
            )


def _insert_reference_table(
    adapter: Any,
    view: Any,
    rims: tuple[Any, ...],
    *,
    datum_point: Any,
    datum_axes: tuple[Any, Any],
) -> Any:
    """The R-family table for the two machining reference holes.

    Located from the main table's X0 Y0 at .XX, SIZE merged across both rows
    (rule 10: one size per tag group), and one merged NOTE cell naming what
    they are for. Inserted after the main table has bound and placed its own
    tags, whose bijection check would otherwise see R1/R2 as orphans.
    """
    table = insert_hole_table(
        adapter,
        view,
        datum_xy=_TABLE_ORIGIN_XY,
        datum_point=datum_point,
        hole_points=tuple(_hole_rim(x, z, diameter) for x, z, diameter in REFERENCE_TABLE_HOLES),
        datum_axes=datum_axes,
        hole_entities=rims,
        expected_locations_mm=tuple(
            (x + BOTTOM_LENGTH / 2.0, BOTTOM_WIDTH / 2.0 - z)
            for x, z, _diameter in REFERENCE_TABLE_HOLES
        ),
        anchor_xy=REFERENCE_TABLE_ANCHOR,
        basic_locations=False,
        label="harmonic-base reference holes",
        starting_hole_tag=REFERENCE_TABLE_TAG,
        unit=UNIT,
        location_places=REFERENCE_TABLE_PRECISION,
        combine_same_size=True,
    )
    rows = len(REFERENCE_TABLE_HOLES)
    if int(table.RowCount) != rows + 1 or int(table.ColumnCount) != 4:
        raise RuntimeError("reference hole table changed its rows or columns")
    if table.InsertColumn2(
        _INSERT_COLUMN_AFTER, 3, HOLE_TABLE_NOTE_COLUMN, _INSERT_COLUMN_DEFAULT_WIDTH
    ) is not True:
        raise RuntimeError("reference hole table refused the NOTE column")
    if table.SetColumnTitle2(4, HOLE_TABLE_NOTE_COLUMN, False) is not True:
        raise RuntimeError("reference hole table NOTE title did not set")
    if table.IsCellTextEditable(1, 4) is not True:
        raise RuntimeError("reference hole table NOTE cell is not editable")
    table.SetText2(1, 4, False, REFERENCE_TABLE_NOTE)
    if not table.MergeCells(1, 4, rows, 4):
        raise RuntimeError("reference hole table NOTE rows did not merge")
    actual = float(
        table.SetColumnWidth(4, REFERENCE_TABLE_NOTE_COLUMN_WIDTH, _TABLE_SIZE_CAN_CHANGE)
    )
    if abs(actual - REFERENCE_TABLE_NOTE_COLUMN_WIDTH) > 1e-6:
        raise RuntimeError(f"reference hole table NOTE width did not persist: {actual!r}")
    for row in range(rows + 1):
        table.SetRowHeight(row, 0.007, 0)
    # Both tables share X0 Y0, and the main table's origin mark already
    # prints it: this table's own mark printed a second X/Y/0 set 1.4 mm off
    # the first (farm run 20261208T211227070Z, text-clearance). It goes on a
    # non-printing layer, the route draw_fr_top_frame proved for annotations
    # whose Visible state does not hold; layer and placement are read back.
    manager = _early_bound(adapter.currentModel.GetLayerManager(), "ILayerMgr")
    if manager.GetLayer(REFERENCE_ORIGIN_LAYER) is None and int(
        manager.AddLayer(REFERENCE_ORIGIN_LAYER, "second hole table's origin mark", 0, 0, 0)
    ) != 1:
        raise RuntimeError("failed to add the reference table's hidden origin layer")
    layer = _early_bound(manager.GetLayer(REFERENCE_ORIGIN_LAYER), "ILayer")
    layer.Visible = False
    if bool(layer.Visible) or bool(layer.Printable):
        raise RuntimeError("reference table origin layer did not hide")
    feature = _early_bound(_early_bound(table, "IHoleTableAnnotation").HoleTable, "IHoleTable")
    origin = _early_bound(
        _early_bound(feature.DatumOrigin, "IDatumOrigin").GetAnnotation(), "IAnnotation"
    )
    origin.Layer = REFERENCE_ORIGIN_LAYER
    if str(origin.Layer or "") != REFERENCE_ORIGIN_LAYER:
        raise RuntimeError("reference table origin mark refused the hidden layer")
    adapter.currentModel.EditRebuild3()
    cells = _table_cells(table, 5)
    by_station = {}
    for row in cells[1:]:
        location = tuple(float(row[k]) * LENGTH_UNITS[UNIT] for k in (1, 2))
        matches = [
            (x, z) for x, z, _d in REFERENCE_TABLE_HOLES
            if math.dist(location, (x + BOTTOM_LENGTH / 2.0, BOTTOM_WIDTH / 2.0 - z)) <= 0.02
        ]
        if len(matches) != 1 or not re.fullmatch(f"{REFERENCE_TABLE_TAG}[0-9]+", row[0]):
            raise RuntimeError(f"reference hole table row does not bind one hole: {row!r}")
        by_station[matches[0]] = row[0]
    if sorted(by_station.values()) != [f"{REFERENCE_TABLE_TAG}{i}" for i in range(1, rows + 1)] or (
        by_station[min(REFERENCE_HOLE_XZ)] != f"{REFERENCE_TABLE_TAG}1"
    ):
        raise RuntimeError(f"reference hole tags are not R1 west, R2 east: {by_station!r}")
    if str(table.DisplayedText2(1, 4, False) or "").strip() != REFERENCE_TABLE_NOTE:
        raise RuntimeError(f"reference hole table NOTE did not persist: {cells!r}")
    _telemetry.info(f"reference hole table: cells={cells!r}, merged={sorted(merged_rows(table, 4))!r}")
    tags = {}
    for raw in _early_bound(view, "IView").GetAnnotations() or ():
        annotation = _early_bound(raw, "IAnnotation")
        if int(annotation.GetType()) != 6:  # swNote
            continue
        note = _early_bound(annotation.GetSpecificAnnotation(), "INote")
        text = str(note.GetText()).strip()
        if text in by_station.values():
            if text in tags:
                raise RuntimeError(f"reference hole tag {text} printed twice")
            tags[text] = (annotation, note)
    if set(tags) != set(by_station.values()):
        raise RuntimeError(f"reference hole tags missing on the plan: {sorted(tags)!r}")
    for station, position in REFERENCE_TAG_POSITIONS.items():
        annotation, note = tags[by_station[station]]
        if annotation.SetLeader3(1, 0, True, False, False, False) != 0:
            raise RuntimeError(f"failed to give reference hole tag {by_station[station]} a leader")
        if not annotation.SetPosition2(*position, 0.0):
            raise RuntimeError(f"failed to reposition reference hole tag {by_station[station]}")
        if str(note.GetText()).strip() != by_station[station]:
            raise RuntimeError(f"moving reference hole tag changed its text: {by_station[station]}")
    return table


# U28 assembly corollary (Main ruling 2026-09-23, from the user's U27/U28):
# the pinion rig is located by the drive-train rig-set step, then the
# pivot-block and spring-foot seats are spotted THROUGH their finished mating
# parts. U34c does the same for the arbor pedestals: each is stood on the base
# with the arbor running in both straps, and its seat is spotted through the
# ledge hole. The sheet therefore prints no position for any of them: they
# leave the hole table and carry their native size on a callout naming their
# source. Along the bank nothing in the frame fixes the rig until the fitter
# sets it (user ruling P1-2), so the two rig callouts cite the MHA-DT-00 step
# that sets it (dt_drive_train_steps "rig-set"): the settings live on the
# drive-train assembly print, which the fitter has open for that step, and a
# copy here (the old RIG SET note) was a second source to drift (plate-r1
# review, over-specification). The pedestal seats are not rig seats and keep
# AT ASSEMBLY.
TRANSFER_BLOCK_HOLES = tuple((x, z, BLOCK_SCREW_HOLE_DIA) for x, z in BLOCK_SCREW_XZ)
TRANSFER_SPRING_HOLE = (*FOOT_SCREW_XZ[0], FOOT_SCREW_HOLE_DIA)
TRANSFER_PEDESTAL_HOLES = tuple(
    (x, z, PEDESTAL_SCREW_HOLE_DIA) for x, z in PEDESTAL_SCREW_XZ
)
# The prefix lands before the tap line. The block and pedestal callouts
# share the band above the plan, so their thread goes on its own fourth
# line: side by side, two "AT ASSEMBLY; 8-32 UNC - 2B" lines ran into each
# other (hb-notes-2 eye pass). The spring callout's thread goes on its own
# row too: joined to the step citation the row would run ~110 mm. The
# trailing line break reaches the sheet through
# _drawing_hole_callout.compose_hole_callout_prefix.
_TRANSFER_AFTER_RIG_SET = f"AFTER {step_ref('rig-set')};\n"
TRANSFER_BLOCK_CALLOUT = f"TRANSFER FROM MHA-DT-18\n{_TRANSFER_AFTER_RIG_SET}"
TRANSFER_SPRING_CALLOUT = f"TRANSFER FROM MHA-DT-24\n{_TRANSFER_AFTER_RIG_SET}"
TRANSFER_PEDESTAL_CALLOUT = "TRANSFER FROM MHA-DT-02\nAT ASSEMBLY;\n"
# #628 (owner-ratified 2026-10-15, fr-harmonic-base machinist exception
# RV-01, a rule-19 fit-up): the base's #4-40 nameplate taps are spotted
# through the finished MHA-FR-04 plate's corner holes, its frame-assembly
# step setting the plate first. Like the spring callout, the instruction joins
# the thread line, so the callout stays three rows in the band above the plan.
TRANSFER_NAMEPLATE_HOLES = tuple(
    (x, z, NAMEPLATE_SCREW_HOLE_DIA) for x, z in NAMEPLATE_SCREW_XZ
)
TRANSFER_NAMEPLATE_CALLOUT = "TRANSFER FROM MHA-FR-04\nAT ASSEMBLY;"
# Its leader lands on the rear-east tap (right and upper on the plan).
TRANSFER_NAMEPLATE_LEADER_HOLE = max(
    TRANSFER_NAMEPLATE_HOLES, key=lambda hole: (round(hole[0], 1), -hole[1])
)
# The cone swing set is made against the arbor carried by MHA-DT-02. The
# physical pivot's hole-table row cites numbered note 1 in the B4 notes lane:
# D1 is transfer-punched through the MHA-DT-20 platform's reamed pivot bore at
# MHA-DT-00 step 23 (rule 4's transfer route; owner ruling 2026-11-08), and
# its table X/Y are reference. No sentence repeats an offset: run
# 20261107T171816615Z (2/3) counted that line over rule 7's four-line note
# block. The note is the sheet's own, kept out of fr_harmonic_base_spec so
# presentation text does not re-key the base and every assembly.
PIVOT_SEAT_NOTE_XY = (0.020, 0.100)


def pivot_seat_step(tag: str) -> str:
    """Numbered note 1 for the physical pivot, by its native hole-table tag."""
    return (
        f"1. {tag}: TRANSFER FROM MHA-DT-20 PIVOT BORE AT ASSEMBLY;\n"
        f"{tag} TABLE X/Y ARE REFERENCE."
    )

# The cross-tap callout carries hole facts only, in three rows: count, drill
# and depth; the depths' datum; the thread and its depth after FAR WALL
# ONLY. The Hole Wizard seats each tap ON the spotface floor
# (build_harmonic_base places it at BASE_SCREW_SEAT_Z) and its depths run
# from that face, but the print has to say so: with the near wall cleared
# and the thread starting past the socket, two of three machinist reviews
# asked which face 1.93 and 1.81 start from (run 20261106T172701582Z), as
# the top frame's DEPTHS FROM COUNTERBORE FLOOR answers. "ON A1-A4 X
# CENTRES" was a location, now the CrossTapX/CrossTapFarX dimensions, and
# the spotface callout's 4X FRONT/REAR already counts the faces. The near
# wall is the ⌀.206 clearance (owner ruling 2026-11-05), called out on its
# own, so the thread is the far wall's only.
CROSS_TAP_PROCESS = "DEPTHS FROM SPOTFACE FLOOR\nFAR WALL ONLY"
TRANSFER_HOLES = (
    *TRANSFER_BLOCK_HOLES,
    TRANSFER_SPRING_HOLE,
    *TRANSFER_PEDESTAL_HOLES,
    *TRANSFER_NAMEPLATE_HOLES,
)

# One row per native Hole Wizard tapped-seat FEATURE build_harmonic_base cuts
# down into the deck (its SupportHoldDownSeats call plus its seat-group loop),
# in hole-table order: later seat groups stay after the earlier mounting-seat
# groups. The front/rear BaseCrossTaps and BaseCrossClearance features are
# side-face holes outside the table and outside this list.
DECK_TAPPED_SEAT_FEATURES = (
    ("SupportHoldDownSeats", HOLE_XZ, HOLD_DOWN_TAP_DRILL_DIA),
    ("PivotSeat", (PIVOT_SCREW_XZ,), PIVOT_SCREW_HOLE_DIA),
    ("StopSeat", (STOP_SCREW_XZ,), STOP_SCREW_HOLE_DIA),
    ("BlockScrewHoles", BLOCK_SCREW_XZ, BLOCK_SCREW_HOLE_DIA),
    ("FootScrewHoles", FOOT_SCREW_XZ, FOOT_SCREW_HOLE_DIA),
    ("PedestalSeats", PEDESTAL_SCREW_XZ, PEDESTAL_SCREW_HOLE_DIA),
    ("NameplateSeats", NAMEPLATE_SCREW_XZ, NAMEPLATE_SCREW_HOLE_DIA),
    ("LockSeat", (LOCK_KNOB_XZ,), LOCK_SCREW_HOLE_DIA),
)
ALL_HOLES = (
    *(
        (x, z, diameter)
        for _feature, stations, diameter in DECK_TAPPED_SEAT_FEATURES
        for x, z in stations
    ),
    *((x, z, COLUMN_SOCKET_DIAMETER) for x, z in COLUMN_SOCKET_XZ),
)
# SolidWorks adds descriptive "<size> Tapped Hole" notes per deck-seat
# FEATURE in the first view placed on each sheet: the four plan views, and
# sheet 5's front cross-tap view, which has its sheet to itself (run
# 20261106T185913892Z); sheets 1 and 2 placed their front views after a plan,
# and those carried none. These notes are not manufacturing callouts; the
# native table and transfer callouts own the through-tap definitions. Keep
# the strict per-view inventory so a native regeneration change is reported
# rather than hidden during final cleanup.
TAPPED_HOLE_NOTE = "Tapped Hole"
# finalize_drawing deletes every note containing one of these (case-blind, the
# adapter's remove_notes_matching), so none of them reaches the final sheet.
FINAL_SHEET_REMOVED_NOTES = (TAPPED_HOLE_NOTE,)
FIRST_SHEET_VIEWS = (
    (SHEET_NAMES[0], "*Top"),
    (SHEET_NAMES[1], "*Top"),
    (SHEET_NAMES[2], "*Bottom"),
    (SHEET_NAMES[3], "*Bottom"),
    (SHEET_NAMES[4], "*Front"),
    (SHEET_NAMES[5], "*Bottom"),
)
TAPPED_HOLE_NOTES = len(DECK_TAPPED_SEAT_FEATURES) * len(FIRST_SHEET_VIEWS)
TABLE_HOLES = tuple(hole for hole in ALL_HOLES if hole not in TRANSFER_HOLES)
if len(TABLE_HOLES) != len(ALL_HOLES) - len(TRANSFER_HOLES):
    raise AssertionError("a transferred seat is not a unique base hole")
# The two machining reference holes (owner ruling 2026-12-08 (Pedro, via
# Main), #4225: probe-able holes near the middle for the finish re-pick) take
# their own small table, tag family R, located from the same X0 Y0 at .XX:
# nothing fails if they stand .002 off, so they keep the title block (rule 4)
# where the main table's .XXX cells would band them to ±.005, and their own
# family leaves the main table's A-D tags as they were (tags letter by X LOC).
# Their one NOTE cell says what they are for, which the views cannot (rule 7).
REFERENCE_TABLE_HOLES = tuple((x, z, REFERENCE_HOLE_DIA) for x, z in REFERENCE_HOLE_XZ)
REFERENCE_TABLE_TAG = "R"
REFERENCE_TABLE_PRECISION = 2
REFERENCE_TABLE_NOTE = "TOOLING HOLE"
# Left of the plan, under the main table and over note 1's block: 14 mm
# lower than before C1, C3 and C5's NOTE cells took a second row each (about
# 4.1 mm a row, the two-row B1 row against a one-row row on farm run
# 20261208T225611175Z's sheet 2), keeping the 6 mm gap under the main table.
REFERENCE_TABLE_ANCHOR = (0.018, 0.143)
REFERENCE_TABLE_NOTE_COLUMN_WIDTH = 0.033  # 12 glyphs at ~2.47 mm
# The R table's own origin mark repeats the main table's X0 Y0; it is parked
# on this non-printing layer.
REFERENCE_ORIGIN_LAYER = "REF-TABLE-ORIGIN-HIDDEN"
# R1 (west) in the green-land strip under A2's tag; R2 (east) between the
# two west nameplate seats, clear of the C-group tags and section A-A's line.
REFERENCE_TAG_POSITIONS = {
    min(REFERENCE_HOLE_XZ): (0.230, 0.2015),
    max(REFERENCE_HOLE_XZ): (0.306, 0.2015),
}
if set(REFERENCE_TAG_POSITIONS) != set(REFERENCE_HOLE_XZ) or set(REFERENCE_TABLE_HOLES) & set(ALL_HOLES):
    raise AssertionError("each reference hole needs one tag position, outside the main table")

# --- Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what these sheets print, in the part frame
# (build_fr_harmonic_base: X along the 18.00 length, +Y up from the flange
# underside at Y 0 to the deck top, Z across the 11.31 width, the rear at +Z).
# The hole table's X0 Y0 is the flange's rear-west sharp corner: X LOC runs
# off the west end face, Y LOC (model -Z) off the rear face. A band is the
# title block's row for the places the sheet prints (DRAWING_PRECISION,
# HOLE_TABLE_PRECISION, CROSS_TAP_CALLOUT_PRECISION), the as-welded ±.03 where
# AS_WELDED_DIMENSIONS gives it, the ±.01 C1, C3 and C5's NOTE cells print on
# their Y LOC, or the dimension's own native band. The declarations print
# nothing.
# The sheets' numbered notes as printed (sheet 2's two, the hole table's tags
# A1-A4 and D1; sheet 6's weld notes): the manifest's manufacturing notes.
# The base is one welded part with no built-up permission.
DRAWING_NOTES = "\n".join(
    (pivot_seat_step("D1"), socket_note(["A1", "A2", "A3", "A4"]), WELD_NOTES)
)
_SPEC = "fr_harmonic_base_spec"
_SELF = "draw_fr_harmonic_base"
_BUILD = "build_fr_harmonic_base"
_NOTES = "fr_harmonic_base_notes"
_FASTENERS = "fr_harmonic_base_fasteners"
_ATTACH = "fr_frame_attachment_spec"
_P = DRAWING_PRECISION_BY_NAME
_HALF_LENGTH = BOTTOM_LENGTH / 2.0
_PAD_HALF_X = _spec.TOP_LENGTH / 2.0
_PAD_HALF_Z = _spec.TOP_WIDTH / 2.0
_DECK_HALF_Z = _spec.DECK_HALF_Z
_WELDED = (-_spec.AS_WELDED_BAND_MM, _spec.AS_WELDED_BAND_MM)
_WELDED_SOURCES = ("AS_WELDED_BAND_MM", "AS_WELDED_DIMENSIONS", "UNIT")
_PRECISION = ("DRAWING_PRECISION", "UNIT")
_TABLE = ((_SELF, "TABLE_HOLES"), "HOLE_TABLE_PRECISION", "UNIT")


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


def _general(nominal: float, name: str) -> list[float]:
    """The title block's band on a dimension the sheet prints at ``_P[name]``."""
    return limits(nominal, _P[name], unit=UNIT)


def _welded(nominal: float) -> list[float]:
    """The sheet's as-welded ±.03 on a dimension AS_WELDED_DIMENSIONS names,
    about the nominal as the sheet prints it at two places: 1.245 prints
    "1.25 ±.03", so a part is good from 1.22 to 1.28."""
    return _noted(nominal, 2, _WELDED)


def _noted(nominal: float, places: int, band: tuple[float, float]) -> list[float]:
    """``band`` ``(lower, upper)`` about the nominal as the sheet prints it at ``places``."""
    low, high = printed_deviations(nominal, places, band, unit=UNIT)
    return [round(nominal + low, 12), round(nominal + high, 12)]


def _pocket_wall(nominal: float, name: str) -> list[float]:
    """A flange-to-pocket-wall .72: as welded when AS_WELDED_DIMENSIONS names it."""
    if name in _spec.AS_WELDED_DIMENSIONS.get("PlanReference", ()):
        return _welded(nominal)
    return _general(nominal, name)


_finish = {
    control.key: control for control in PART_SURFACE_FINISHES
}

part_metadata(
    model_sources=(
        "BOTTOM_LENGTH",
        "BOTTOM_WIDTH",
        "STACK_HEIGHT",
        "COLUMN_SOCKET_XZ",
    ),
    precision_sources=(
        (_SPEC, "DRAWING_PRECISION"),
        (_SPEC, "HOLE_TABLE_PRECISION"),
        (_SELF, "CROSS_TAP_CALLOUT_PRECISION"),
    ),
)
# The faced underside the base stands on (Ra 125): the heights' baseline.
requirement(
    "underside",
    kind="face",
    faces=(_finish["underside"].face,),
    requirements=("plane", "finish_ra"),
    fields={
        "plane": (_plane("y", 0.0), ("SURFACE_FINISHES",)),
        "finish_ra": (_finish["underside"].roughness_um, ("SURFACE_FINISHES",)),
    },
)
# The black deck's top (Ra 125), .12 proud of the green land; the overall
# (2.00) prints as a reference.
requirement(
    "deck_top",
    kind="face",
    faces=(_finish["deck"].face,),
    requirements=("plane", "finish_ra", "rise"),
    fields={
        "plane": (_plane("y", STACK_HEIGHT), ("STACK_HEIGHT",)),
        "finish_ra": (_finish["deck"].roughness_um, ("SURFACE_FINISHES",)),
        "rise": (_general(DECK_RISE, "DeckRise"), ("DECK_RISE", *_PRECISION)),
        "rise_nominal": (DECK_RISE, ("DECK_RISE",)),
        "rise_from": ("green_land", ((_SELF, "SIDE_KEEP"),)),
        "height_ref": (STACK_HEIGHT, ("STACK_HEIGHT", "DRAWING_REFERENCE_PRECISION")),
    },
    precision={"rise": _P["DeckRise"]},
)
# The green land round the deck, where the sockets open: 1.88 off the underside.
requirement(
    "green_land",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), GREEN_TOP),),
    requirements=("plane", "height"),
    fields={
        "plane": (_plane("y", GREEN_TOP), ("GREEN_TOP",)),
        "height": (_general(GREEN_TOP, "GreenTopHeight"), ("GREEN_TOP", *_PRECISION)),
        "height_nominal": (GREEN_TOP, ("GREEN_TOP",)),
        "height_from": ("underside", ((_SELF, "SIDE_KEEP"),)),
    },
    precision={"height": _P["GreenTopHeight"]},
)
# The flange's top face round the pad: the .50 flange.
requirement(
    "flange_top",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), _spec.BOTTOM_THICKNESS),),
    requirements=("plane", "thickness"),
    fields={
        "plane": (_plane("y", _spec.BOTTOM_THICKNESS), ("BOTTOM_THICKNESS",)),
        "thickness": (
            _general(_spec.BOTTOM_THICKNESS, "BottomThickness"),
            ("BOTTOM_THICKNESS", *_PRECISION),
        ),
        "thickness_nominal": (_spec.BOTTOM_THICKNESS, ("BOTTOM_THICKNESS",)),
        "thickness_from": ("underside", ((_SELF, "SIDE_KEEP"),)),
    },
    precision={"thickness": _P["BottomThickness"]},
)
# The flange outline, 18.00 x 11.31: the west end is the table's X0, the rear
# face its Y0.
requirement(
    "flange_west",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), _HALF_LENGTH),),
    requirements=("plane",),
    fields={"plane": (_plane("x", -_HALF_LENGTH), ("BOTTOM_LENGTH",))},
)
requirement(
    "flange_east",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), _HALF_LENGTH),),
    requirements=("plane", "length"),
    fields={
        "plane": (_plane("x", _HALF_LENGTH), ("BOTTOM_LENGTH",)),
        "length": (_general(BOTTOM_LENGTH, "BottomLen"), ("BOTTOM_LENGTH", *_PRECISION)),
        "length_nominal": (BOTTOM_LENGTH, ("BOTTOM_LENGTH",)),
        "length_from": ("flange_west", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"length": _P["BottomLen"]},
)
requirement(
    "flange_rear",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), BOTTOM_REAR_Z),),
    requirements=("plane",),
    fields={"plane": (_plane("z", BOTTOM_REAR_Z), ("BOTTOM_REAR_Z",))},
)
requirement(
    "flange_front",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -BOTTOM_FRONT_Z),),
    requirements=("plane", "width"),
    fields={
        "plane": (_plane("z", BOTTOM_FRONT_Z), ("BOTTOM_FRONT_Z",)),
        "width": (_general(BOTTOM_WIDTH, "BottomWid"), ("BOTTOM_WIDTH", *_PRECISION)),
        "width_nominal": (BOTTOM_WIDTH, ("BOTTOM_WIDTH",)),
        "width_from": ("flange_rear", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"width": _P["BottomWid"]},
)
# The pad outline, 17.50 x 10.81, .25 in from the flange's west end and rear
# face (PadX / PadY).
requirement(
    "pad_west",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), _PAD_HALF_X),),
    requirements=("plane", "station"),
    fields={
        "plane": (_plane("x", -_PAD_HALF_X), ("TOP_LENGTH",)),
        "station": (_general(_HALF_LENGTH - _PAD_HALF_X, "PadX"), ("TOP_LENGTH", "BOTTOM_LENGTH", *_PRECISION)),
        "station_nominal": (_HALF_LENGTH - _PAD_HALF_X, ("TOP_LENGTH", "BOTTOM_LENGTH")),
        "station_from": ("flange_west", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"station": _P["PadX"]},
)
requirement(
    "pad_east",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), _PAD_HALF_X),),
    requirements=("plane", "length"),
    fields={
        "plane": (_plane("x", _PAD_HALF_X), ("TOP_LENGTH",)),
        "length": (_general(_spec.TOP_LENGTH, "TopLen"), ("TOP_LENGTH", *_PRECISION)),
        "length_nominal": (_spec.TOP_LENGTH, ("TOP_LENGTH",)),
        "length_from": ("pad_west", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"length": _P["TopLen"]},
)
requirement(
    "pad_rear",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), _PAD_HALF_Z),),
    requirements=("plane", "station"),
    fields={
        "plane": (_plane("z", _PAD_HALF_Z), ("TOP_REAR_Z",)),
        "station": (_general(BOTTOM_REAR_Z - _PAD_HALF_Z, "PadY"), ("TOP_REAR_Z", "BOTTOM_REAR_Z", *_PRECISION)),
        "station_nominal": (BOTTOM_REAR_Z - _PAD_HALF_Z, ("TOP_REAR_Z", "BOTTOM_REAR_Z")),
        "station_from": ("flange_rear", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"station": _P["PadY"]},
)
requirement(
    "pad_front",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), _PAD_HALF_Z),),
    requirements=("plane", "width"),
    fields={
        "plane": (_plane("z", -_PAD_HALF_Z), ("TOP_FRONT_Z",)),
        "width": (_general(_spec.TOP_WIDTH, "TopWid"), ("TOP_WIDTH", *_PRECISION)),
        "width_nominal": (_spec.TOP_WIDTH, ("TOP_WIDTH",)),
        "width_from": ("pad_rear", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"width": _P["TopWid"]},
)
# The deck outline, 13.16 x 10.25, 2.42 in from the flange's west end and .53
# in from its rear face (DeckX / DeckY).
requirement(
    "deck_west",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), DECK_HALF_X),),
    requirements=("plane", "station"),
    fields={
        "plane": (_plane("x", -DECK_HALF_X), ("DECK_HALF_X",)),
        "station": (_general(_HALF_LENGTH - DECK_HALF_X, "DeckX"), ("DECK_HALF_X", "BOTTOM_LENGTH", *_PRECISION)),
        "station_nominal": (_HALF_LENGTH - DECK_HALF_X, ("DECK_HALF_X", "BOTTOM_LENGTH")),
        "station_from": ("flange_west", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"station": _P["DeckX"]},
)
requirement(
    "deck_east",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), DECK_HALF_X),),
    requirements=("plane", "length"),
    fields={
        "plane": (_plane("x", DECK_HALF_X), ("DECK_HALF_X",)),
        "length": (_general(_spec.DECK_LENGTH, "DeckLen"), ("DECK_LENGTH", *_PRECISION)),
        "length_nominal": (_spec.DECK_LENGTH, ("DECK_LENGTH",)),
        "length_from": ("deck_west", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"length": _P["DeckLen"]},
)
requirement(
    "deck_rear",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), _DECK_HALF_Z),),
    requirements=("plane", "station"),
    fields={
        "plane": (_plane("z", _DECK_HALF_Z), ("DECK_HALF_Z",)),
        "station": (_general(BOTTOM_REAR_Z - _DECK_HALF_Z, "DeckY"), ("DECK_HALF_Z", "BOTTOM_REAR_Z", *_PRECISION)),
        "station_nominal": (BOTTOM_REAR_Z - _DECK_HALF_Z, ("DECK_HALF_Z", "BOTTOM_REAR_Z")),
        "station_from": ("flange_rear", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"station": _P["DeckY"]},
)
requirement(
    "deck_front",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), _DECK_HALF_Z),),
    requirements=("plane", "width"),
    fields={
        "plane": (_plane("z", -_DECK_HALF_Z), ("DECK_HALF_Z",)),
        "width": (_general(_spec.DECK_WIDTH, "DeckWid"), ("DECK_WIDTH", *_PRECISION)),
        "width_nominal": (_spec.DECK_WIDTH, ("DECK_WIDTH",)),
        "width_from": ("deck_rear", ((_SELF, "GEOMETRY_TOP_KEEP"),)),
    },
    precision={"width": _P["DeckWid"]},
)
# The plan corners: R.88 flange, R.63 pad, R.25 deck (GEOMETRY_CALLOUTS).
for _name, _radius, _dim, _sources in (
    ("flange_corners", _build.FLANGE_CORNER_R, "FlangeCornerRadius", ((_BUILD, "FLANGE_CORNER_R"),)),
    ("pad_corners", _build.PAD_CORNER_R, "PadCornerRadius", ((_BUILD, "PAD_CORNER_R"),)),
    ("deck_corners", _spec.DECK_CORNER_R, "DeckCornerRadius", ("DECK_CORNER_R",)),
):
    requirement(
        _name,
        kind="corner_radius",
        faces=(CylinderFace(2.0 * _radius),),
        requirements=("radius",),
        fields={
            "radius": (_general(_radius, _dim), (*_sources, *_PRECISION)),
            "radius_nominal": (_radius, _sources),
            "count": (4, ((_SELF, "GEOMETRY_CALLOUTS"),)),
        },
        precision={"radius": _P[_dim]},
    )
# The edge breaks: .06 X 45° on the flange and pad top edges and on the
# underside rim (section A-A), .03 X 45° on the deck's top edge.
# Each feature names its chamfer faces on the east end's edges: a 45° plane
# through the edge's two legs.
_ROOT2 = math.sqrt(2.0)
_RIM = _build.RIM_CHAMFER
for _name, _leg, _dim, _sources, _edges, _faces in (
    (
        "top_rim_chamfer", _RIM, "TopRimChamfer", ((_BUILD, "RIM_CHAMFER"),),
        "flange and pad top edges",
        (
            PlanarFace((1.0, 1.0, 0.0), (_HALF_LENGTH + _spec.BOTTOM_THICKNESS - _RIM) / _ROOT2),
            PlanarFace((1.0, 1.0, 0.0), (_PAD_HALF_X + GREEN_TOP - _RIM) / _ROOT2),
        ),
    ),
    (
        "underside_chamfer", _RIM, "BottomEdgeChamfer", ((_BUILD, "RIM_CHAMFER"),),
        "underside rim",
        (PlanarFace((1.0, -1.0, 0.0), (_HALF_LENGTH - _RIM) / _ROOT2),),
    ),
    (
        "deck_chamfer", _spec.DECK_EDGE_BREAK, "DeckEdgeChamfer", ("DECK_EDGE_BREAK",),
        "deck top edge",
        (PlanarFace((1.0, 1.0, 0.0), (DECK_HALF_X + STACK_HEIGHT - _spec.DECK_EDGE_BREAK) / _ROOT2),),
    ),
):
    requirement(
        _name,
        kind="chamfer",
        faces=_faces,
        requirements=("leg",),
        fields={
            "leg": (_general(_leg, _dim), (*_sources, *_PRECISION)),
            "leg_nominal": (_leg, _sources),
            "angle_deg": (45.0, ((_SELF, "SECTION_CALLOUTS"),)),
            "edges": (_edges, ((_SELF, "SECTION_CALLOUTS"), (_SELF, "GEOMETRY_CALLOUTS"))),
        },
        precision={"leg": _P[_dim]},
    )
# The underside pocket: 16.56 x 9.87 as welded, 1.49 deep off the faced
# underside to the deck plate's underside, every vertical corner R.26 MAX.
requirement(
    "pocket",
    kind="pocket",
    faces=(
        PlanarFace((-1.0, 0.0, 0.0), -POCKET_HALF_X),
        PlanarFace((1.0, 0.0, 0.0), -POCKET_HALF_X),
        PlanarFace((0.0, 0.0, -1.0), -POCKET_HALF_Z),
        PlanarFace((0.0, 0.0, 1.0), -POCKET_HALF_Z),
        CylinderFace(2.0 * _spec.POCKET_CORNER_FILLET_R),
    ),
    requirements=("length", "width", "depth", "corner_radius_max", "wall_x", "wall_y"),
    fields={
        "length": (_welded(2.0 * POCKET_HALF_X), ("POCKET_HALF_X", *_WELDED_SOURCES)),
        "length_nominal": (2.0 * POCKET_HALF_X, ("POCKET_HALF_X",)),
        "width": (_welded(2.0 * POCKET_HALF_Z), ("POCKET_HALF_Z", *_WELDED_SOURCES)),
        "width_nominal": (2.0 * POCKET_HALF_Z, ("POCKET_HALF_Z",)),
        "depth": (_general(POCKET_CEILING_Y, "PocketDepth"), ("POCKET_CEILING_Y", *_PRECISION)),
        "depth_nominal": (POCKET_CEILING_Y, ("POCKET_CEILING_Y",)),
        "depth_from": ("underside", ((_SELF, "UNDERSIDE_SECTION_TEXT_MM"),)),
        "corner_radius_max": (_spec.POCKET_CORNER_FILLET_R, ("POCKET_CORNER_FILLET_R", "POCKET_FILLET_SUFFIX")),
        "corner_count": (POCKET_FILLET_COUNT, ((_BUILD, "POCKET_FILLET_COUNT"),)),
        # The flange's end and face to the pocket's end and side walls (.72):
        # as-welded once AS_WELDED_DIMENSIONS names PocketX/PocketY.
        "wall_x": (_pocket_wall(_HALF_LENGTH - POCKET_HALF_X, "PocketX"), ("BOTTOM_LENGTH", "POCKET_HALF_X", *_WELDED_SOURCES, *_PRECISION)),
        "wall_x_nominal": (_HALF_LENGTH - POCKET_HALF_X, ("BOTTOM_LENGTH", "POCKET_HALF_X")),
        "wall_y": (_pocket_wall(_spec.BOTTOM_WIDTH / 2.0 - POCKET_HALF_Z, "PocketY"), ("BOTTOM_WIDTH", "POCKET_HALF_Z", *_WELDED_SOURCES, *_PRECISION)),
        "wall_y_nominal": (_spec.BOTTOM_WIDTH / 2.0 - POCKET_HALF_Z, ("BOTTOM_WIDTH", "POCKET_HALF_Z")),
    },
    precision={"length": 2, "width": 2, "depth": _P["PocketDepth"], "wall_x": _P["PocketX"], "wall_y": _P["PocketY"]},
)
# The two ribs (3/8 bar), .38 thick, half-lapped where they cross: the long
# rib's rear face 5.46 off the rear face, the cross rib's west face 9.24 off
# the west end, both as welded; their bottoms .12 above the underside.
_LONG_RIB_REAR_Z = LONG_RIB_CENTER_Z + RIB_THICKNESS / 2.0
_CROSS_RIB_WEST_X = CROSS_RIB_CENTER_X - RIB_THICKNESS / 2.0
requirement(
    "long_rib",
    kind="rib",
    faces=(
        PlanarFace((0.0, 0.0, 1.0), _LONG_RIB_REAR_Z),
        PlanarFace((0.0, 0.0, -1.0), RIB_THICKNESS / 2.0 - LONG_RIB_CENTER_Z),
    ),
    requirements=("thickness", "station", "relief"),
    fields={
        "thickness": (_general(RIB_THICKNESS, "LongRibThickness"), ("RIB_THICKNESS", *_PRECISION)),
        "thickness_nominal": (RIB_THICKNESS, ("RIB_THICKNESS",)),
        "station": (_welded(BOTTOM_REAR_Z - _LONG_RIB_REAR_Z), ("LONG_RIB_CENTER_Z", "RIB_THICKNESS", *_WELDED_SOURCES)),
        "station_nominal": (BOTTOM_REAR_Z - _LONG_RIB_REAR_Z, ("LONG_RIB_CENTER_Z", "RIB_THICKNESS")),
        "relief": (_welded(RIB_RELIEF), ("RIB_RELIEF", *_WELDED_SOURCES)),
        "relief_nominal": (RIB_RELIEF, ("RIB_RELIEF",)),
    },
    precision={"thickness": _P["LongRibThickness"], "station": 2, "relief": 2},
)
requirement(
    "cross_rib",
    kind="rib",
    faces=(
        PlanarFace((-1.0, 0.0, 0.0), -_CROSS_RIB_WEST_X),
        PlanarFace((1.0, 0.0, 0.0), CROSS_RIB_CENTER_X + RIB_THICKNESS / 2.0),
    ),
    requirements=("thickness", "station"),
    fields={
        "thickness": (_general(RIB_THICKNESS, "CrossRibThickness"), ("RIB_THICKNESS", *_PRECISION)),
        "thickness_nominal": (RIB_THICKNESS, ("RIB_THICKNESS",)),
        "station": (_welded(_HALF_LENGTH + _CROSS_RIB_WEST_X), ("CROSS_RIB_CENTER_X", "RIB_THICKNESS", *_WELDED_SOURCES)),
        "station_nominal": (_HALF_LENGTH + _CROSS_RIB_WEST_X, ("CROSS_RIB_CENTER_X", "RIB_THICKNESS")),
    },
    precision={"thickness": _P["CrossRibThickness"], "station": 2},
)
# The four Ø1.63 socket bosses standing in the pocket, located as welded from
# X0 Y0 (sheet 4: 2X 1.24 / 2X 16.76, 2X 1.25 / 2X 10.07).
_BOSS_X = sorted({_HALF_LENGTH + x for x, _z in COLUMN_SOCKET_XZ})
_BOSS_Y = sorted({BOTTOM_REAR_Z - z for _x, z in COLUMN_SOCKET_XZ})
requirement(
    "socket_bosses",
    kind="boss",
    faces=(CylinderFace(_spec.SOCKET_BOSS_DIA),),
    requirements=("dia", "near_x", "far_x", "near_y", "far_y"),
    fields={
        "dia": (_general(_spec.SOCKET_BOSS_DIA, "SocketBossDia"), ("SOCKET_BOSS_DIA", *_PRECISION)),
        "dia_nominal": (_spec.SOCKET_BOSS_DIA, ("SOCKET_BOSS_DIA",)),
        "near_x": (_welded(_BOSS_X[0]), ("COLUMN_SOCKET_XZ", *_WELDED_SOURCES)),
        "far_x": (_welded(_BOSS_X[1]), ("COLUMN_SOCKET_XZ", *_WELDED_SOURCES)),
        "near_y": (_welded(_BOSS_Y[0]), ("COLUMN_SOCKET_XZ", *_WELDED_SOURCES)),
        "far_y": (_welded(_BOSS_Y[1]), ("COLUMN_SOCKET_XZ", *_WELDED_SOURCES)),
        "count": (len(COLUMN_SOCKET_XZ), ("COLUMN_SOCKET_XZ",)),
    },
    precision={"dia": _P["SocketBossDia"], "near_x": 2, "far_x": 2, "near_y": 2, "far_y": 2},
)
# The four cross-tap lugs, their inner faces located as welded from X0 Y0
# (sheet 4: 2X 1.56 / 2X 16.44, 2X 2.70 / 2X 8.61), their bottoms 1.04 off
# the underside (section B-B, 4X).
_LUG_SOURCES = ("CROSS_TAP_LUG_INNER_X", "CROSS_TAP_LUG_INNER_Z", "BOTTOM_LENGTH", "BOTTOM_REAR_Z")
requirement(
    "lugs",
    kind="lug",
    faces=(
        PlanarFace((-1.0, 0.0, 0.0), -_spec.CROSS_TAP_LUG_INNER_X),
        PlanarFace((1.0, 0.0, 0.0), -_spec.CROSS_TAP_LUG_INNER_X),
        PlanarFace((0.0, 0.0, -1.0), -_spec.CROSS_TAP_LUG_INNER_Z),
        PlanarFace((0.0, 0.0, 1.0), -_spec.CROSS_TAP_LUG_INNER_Z),
        PlanarFace((0.0, -1.0, 0.0), -_spec.CROSS_TAP_LUG_BOTTOM_Y),
    ),
    requirements=("near_x", "far_x", "near_y", "far_y", "bottom"),
    fields={
        "near_x": (_welded(_HALF_LENGTH - _spec.CROSS_TAP_LUG_INNER_X), (*_LUG_SOURCES, *_WELDED_SOURCES)),
        "far_x": (_welded(_HALF_LENGTH + _spec.CROSS_TAP_LUG_INNER_X), (*_LUG_SOURCES, *_WELDED_SOURCES)),
        "near_y": (_welded(BOTTOM_REAR_Z - _spec.CROSS_TAP_LUG_INNER_Z), (*_LUG_SOURCES, *_WELDED_SOURCES)),
        "far_y": (_welded(BOTTOM_REAR_Z + _spec.CROSS_TAP_LUG_INNER_Z), (*_LUG_SOURCES, *_WELDED_SOURCES)),
        "bottom": (_welded(_spec.CROSS_TAP_LUG_BOTTOM_Y), ("CROSS_TAP_LUG_BOTTOM_Y", *_WELDED_SOURCES)),
        "bottom_nominal": (_spec.CROSS_TAP_LUG_BOTTOM_Y, ("CROSS_TAP_LUG_BOTTOM_Y",)),
        "count": (len(CROSS_TAP_LUG_SHAPES), ((_BUILD, "CROSS_TAP_LUG_SHAPES"),)),
    },
    precision={"near_x": 2, "far_x": 2, "near_y": 2, "far_y": 2, "bottom": 2},
)
# The four column sockets A1-A4 (hole table; note 2): Ø1.004 ↧.880 from the
# green land, a matched fit to the MHA-FR-03 tube (slides in by hand, no
# rock), transferred from the MHA-FR-02 sockets, so the table's X/Y and Ø are
# reference; floor corner R.008 MAX; Ra 125.
_SOCKET_TAGS = {(-1, 1): "a1", (-1, -1): "a2", (1, 1): "a3", (1, -1): "a4"}
for (_sx, _sz), _tag in _SOCKET_TAGS.items():
    _x, _z = _sx * COLUMN_X, _sz * abs(COLUMN_SOCKET_XZ[0][1])
    requirement(
        f"socket_{_tag}",
        kind="socket",
        faces=(CylinderFace(COLUMN_SOCKET_DIAMETER, contains_x_mm=_x, contains_z_mm=_z),),
        requirements=("depth", "floor_corner_radius_max", "finish_ra"),
        fields={
            "at": ([_x, GREEN_TOP, _z], ("COLUMN_SOCKET_XZ", "GREEN_TOP")),
            "axis": ((0.0, -1.0, 0.0), ("COLUMN_SOCKET_XZ",)),
            "dia_ref": (COLUMN_SOCKET_DIAMETER, (("frame_column_stations", "COLUMN_SOCKET_DIAMETER"), *_TABLE)),
            "depth": (
                limits(_attach.COLUMN_SOCKET_DEPTH, HOLE_TABLE_PRECISION, unit=UNIT),
                (("frame_column_stations", "COLUMN_SOCKET_DEPTH"), *_TABLE),
            ),
            "depth_nominal": (_attach.COLUMN_SOCKET_DEPTH, (("frame_column_stations", "COLUMN_SOCKET_DEPTH"),)),
            "floor_corner_radius_max": (
                SOCKET_FLOOR_CORNER_R_MAX,
                ((_NOTES, "SOCKET_FLOOR_CORNER_R_MAX"), (_NOTES, "SOCKET_FLOOR_CORNER_TEXT")),
            ),
            "finish_ra": (
                _finish[socket_bore_finish_key(_x, _z)].roughness_um,
                ("SOCKET_BORE_FINISHES",),
            ),
            "tag": (_tag.upper(), _TABLE),
            "station_ref": (_HALF_LENGTH + _x, ("COLUMN_SOCKET_XZ", *_TABLE)),
            "lateral_ref": (BOTTOM_REAR_Z - _z, ("COLUMN_SOCKET_XZ", *_TABLE)),
            "note": (socket_note([t.upper() for t in _SOCKET_TAGS.values()]), ((_SELF, "socket_note"), (_SELF, "SOCKET_NOTE_NUMBER"))),
        },
        precision={"depth": HOLE_TABLE_PRECISION},
    )
# The hole table's tapped seats made here, each THRU ALL into the pocket: B1
# 4-40 (MHA-DT-20's stop), C1 1/4-20 (MHA-DT-20's lock), C2-C5 1/4-20
# (MHA-FR-05's hold-downs). X LOC off the west end, Y LOC off the rear face.
_TAPPED_SEATS = (
    ("b1", STOP_SCREW_XZ, _build.STOP_SEAT_SPEC, STOP_SCREW_HOLE_DIA, "MHA-DT-20", "STOP_SCREW_XZ", (_BUILD, "STOP_SEAT_SPEC")),
    ("c1", LOCK_KNOB_XZ, _build.LOCK_SEAT_SPEC, LOCK_SCREW_HOLE_DIA, "MHA-DT-20", "LOCK_KNOB_XZ", (_BUILD, "LOCK_SEAT_SPEC")),
    *(
        (f"c{index}", xz, _build.HOLD_DOWN_SEAT_SPEC, HOLD_DOWN_TAP_DRILL_DIA, "MHA-FR-05", "HOLE_XZ", (_FASTENERS, "HOLD_DOWN_SEAT_SPEC"))
        for index, xz in zip(range(2, 6), (HOLE_XZ[0], HOLE_XZ[1], HOLE_XZ[2], HOLE_XZ[3]))
    ),
)
_FRONT_BAND = (
    -printed_band_mm(FRONT_BAND_Y_PLACES, unit=UNIT),
    printed_band_mm(FRONT_BAND_Y_PLACES, unit=UNIT),
)
_FRONT_BAND_SOURCES = ((_SELF, "FRONT_BAND_SEATS"), (_SELF, "FRONT_BAND_Y_PLACES"), (_SELF, "HOLE_TABLE_ROW_NOTES"))
for _tag, (_x, _z), _seat, _drill, _mate, _station_name, _spec_source in _TAPPED_SEATS:
    _sources = ((_BUILD, _station_name), *_TABLE)
    # The front seats' Y LOC prints .XXX, its NOTE cell banding it ±.01.
    _front = (_x, _z) in FRONT_BAND_SEATS
    requirement(
        f"seat_{_tag}",
        kind="threaded_hole",
        faces=(CylinderFace(_drill, contains_x_mm=_x, contains_z_mm=_z),),
        requirements=("thread", "dia", "thru", "station", "lateral"),
        fields={
            "at": ([_x, STACK_HEIGHT, _z], ((_BUILD, _station_name), "STACK_HEIGHT")),
            "axis": ((0.0, -1.0, 0.0), (_spec_source,)),
            "thread": (f"{_seat.size} UNC-{_seat.thread_class}", (_spec_source,)),
            "dia": (drilled_limits(_drill, HOLE_TABLE_PRECISION, unit=UNIT), (_spec_source, *_TABLE)),
            "nominal_dia": (_drill, (_spec_source,)),
            "thru": (True, (_spec_source,)),
            "tag": (_tag.upper(), _TABLE),
            "mates": (_mate, ((_SELF, "HOLE_TABLE_ROW_NOTES"),)),
            "station": (limits(_HALF_LENGTH + _x, HOLE_TABLE_PRECISION, unit=UNIT), _sources),
            "station_nominal": (_HALF_LENGTH + _x, ((_BUILD, _station_name),)),
            "station_from": ("flange_west", _TABLE),
            "lateral": (
                _noted(BOTTOM_REAR_Z - _z, HOLE_TABLE_PRECISION, _FRONT_BAND)
                if _front
                else limits(BOTTOM_REAR_Z - _z, HOLE_TABLE_PRECISION, unit=UNIT),
                (*_sources, *_FRONT_BAND_SOURCES) if _front else _sources,
            ),
            "lateral_nominal": (BOTTOM_REAR_Z - _z, ((_BUILD, _station_name),)),
            "lateral_from": ("flange_rear", _TABLE),
            "lateral_axis": ("z", _TABLE),
        },
        precision={"dia": HOLE_TABLE_PRECISION, "station": HOLE_TABLE_PRECISION, "lateral": HOLE_TABLE_PRECISION},
    )
# The two machining reference holes R1 (west) and R2 (east): #7 (Ø.201)
# THRU ALL into the pocket, in their own table at .XX off the same X0 Y0.
_REFERENCE_TABLE = ((_SELF, "REFERENCE_TABLE_HOLES"), (_SELF, "REFERENCE_TABLE_PRECISION"), "UNIT")
_REFERENCE_SPEC = (_BUILD, "REFERENCE_HOLE_SPEC")
for _index, (_x, _z) in enumerate(sorted(REFERENCE_HOLE_XZ), 1):
    _tag = f"{REFERENCE_TABLE_TAG}{_index}"
    _sources = ((_BUILD, "REFERENCE_HOLE_XZ"), *_REFERENCE_TABLE)
    requirement(
        f"ref_hole_{_tag.lower()}",
        kind="hole",
        faces=(CylinderFace(REFERENCE_HOLE_DIA, contains_x_mm=_x, contains_z_mm=_z),),
        requirements=("dia", "thru", "station", "lateral"),
        fields={
            "at": ([_x, STACK_HEIGHT, _z], ((_BUILD, "REFERENCE_HOLE_XZ"), "STACK_HEIGHT")),
            "axis": ((0.0, -1.0, 0.0), (_REFERENCE_SPEC,)),
            "dia": (drilled_limits(REFERENCE_HOLE_DIA, 3, unit=UNIT), ((_BUILD, "REFERENCE_HOLE_DIA"), *_REFERENCE_TABLE)),
            "nominal_dia": (REFERENCE_HOLE_DIA, ((_BUILD, "REFERENCE_HOLE_DIA"),)),
            "drill": (_build.REFERENCE_HOLE_SPEC.size, (_REFERENCE_SPEC,)),
            "process": ("drill", (_REFERENCE_SPEC,)),
            "thru": (True, (_REFERENCE_SPEC,)),
            "tag": (_tag, _REFERENCE_TABLE),
            "purpose": (REFERENCE_TABLE_NOTE, ((_SELF, "REFERENCE_TABLE_NOTE"),)),
            "station": (limits(_HALF_LENGTH + _x, REFERENCE_TABLE_PRECISION, unit=UNIT), _sources),
            "station_nominal": (_HALF_LENGTH + _x, ((_BUILD, "REFERENCE_HOLE_XZ"),)),
            "station_from": ("flange_west", _REFERENCE_TABLE),
            "lateral": (limits(BOTTOM_REAR_Z - _z, REFERENCE_TABLE_PRECISION, unit=UNIT), _sources),
            "lateral_nominal": (BOTTOM_REAR_Z - _z, ((_BUILD, "REFERENCE_HOLE_XZ"),)),
            "lateral_from": ("flange_rear", _REFERENCE_TABLE),
            "lateral_axis": ("z", _REFERENCE_TABLE),
        },
        precision={"dia": 3, "station": REFERENCE_TABLE_PRECISION, "lateral": REFERENCE_TABLE_PRECISION},
    )
# The seats made at assembly through their mates (hole table D1, note 1, and
# the transfer callouts): not made by the part's traveler.
for _name, _stations, _seat, _drill, _mate, _station_source, _spec_source, _callout in (
    ("pivot_seat", (PIVOT_SCREW_XZ,), _build.PIVOT_SEAT_SPEC, PIVOT_SCREW_HOLE_DIA, "MHA-DT-20", ("cone_line", "PIVOT_XZ"), (_BUILD, "PIVOT_SEAT_SPEC"), "PIVOT_SEAT_FLAG"),
    ("pedestal_seats", PEDESTAL_SCREW_XZ, _build.PEDESTAL_SEAT_SPEC, PEDESTAL_SCREW_HOLE_DIA, "MHA-DT-02", (_BUILD, "PEDESTAL_SCREW_XZ"), (_BUILD, "PEDESTAL_SEAT_SPEC"), "TRANSFER_PEDESTAL_CALLOUT"),
    ("block_seats", BLOCK_SCREW_XZ, _build.BLOCK_SEAT_SPEC, BLOCK_SCREW_HOLE_DIA, "MHA-DT-18", (_BUILD, "BLOCK_SCREW_XZ"), (_BUILD, "BLOCK_SEAT_SPEC"), "TRANSFER_BLOCK_CALLOUT"),
    ("nameplate_seats", NAMEPLATE_SCREW_XZ, _build.NAMEPLATE_SEAT_SPEC, NAMEPLATE_SCREW_HOLE_DIA, "MHA-FR-04", (_FASTENERS, "NAMEPLATE_SCREW_XZ"), (_FASTENERS, "NAMEPLATE_SEAT_SPEC"), "TRANSFER_NAMEPLATE_CALLOUT"),
    ("spring_seat", FOOT_SCREW_XZ, _build.FOOT_SEAT_SPEC, FOOT_SCREW_HOLE_DIA, "MHA-DT-24", (_BUILD, "FOOT_SCREW_XZ"), (_BUILD, "FOOT_SEAT_SPEC"), "TRANSFER_SPRING_CALLOUT"),
):
    requirement(
        _name,
        kind="assembly_seats",
        faces=tuple(
            CylinderFace(_drill, contains_x_mm=x, contains_z_mm=z) for x, z in _stations
        ),
        requirements=("thread", "count"),
        fields={
            "thread": (f"{_seat.size} UNC-{_seat.thread_class}", (_spec_source,)),
            "count": (len(_stations), (_station_source,)),
            "dia_ref": (_drill, (_spec_source,)),
            "made_at": ("assembly", ((_SELF, _callout),)),
            "transfer_part": (_mate, ((_SELF, _callout),)),
        },
    )
# The four cross-screw seats (sheet 5, section A-A): in the front and rear
# pad faces on each socket's X, 1.50 up from the underside, a Ø.35 spotface
# ↧(.169) +.020/0 (floor corner R.010 MAX), a Ø.206 clearance drilled to the
# socket, then the Ø.159 ↧1.93 MIN tap drill and 10-32 UNF ↧1.81 in the far
# wall, both depths from the spotface floor.
_CROSS = ((_ATTACH, "BASE_SCREW_Y"), (_ATTACH, "BASE_SCREW_SEAT_Z"), "COLUMN_SOCKET_XZ")
_CROSS_CALLOUT = ((_SELF, "CROSS_TAP_PROCESS"), (_SELF, "CROSS_TAP_CALLOUT_PRECISION"))
_CROSS_DRILL_DEPTH = BASE_CROSS_TAP_SPEC.depth_mm
_CROSS_THREAD_DEPTH = BASE_CROSS_TAP_SPEC.overrides_mm["ThreadDepth"]
for _sx in (-1, 1):
    for _sz, _face in ((-1, "front"), (1, "rear")):
        _x = _sx * COLUMN_X
        _name = f"cross_seat_{'west' if _sx < 0 else 'east'}_{_face}"
        _nominal_x = _HALF_LENGTH + _x
        requirement(
            _name,
            kind="cross_seat",
            faces=(
                CylinderFace(SCREW_SPOTFACE_DIAMETER, contains_x_mm=_x, contains_z_mm=_sz * BASE_SCREW_SEAT_Z),
                CylinderFace(BASE_CROSS_TAP_DRILL_DIA, contains_x_mm=_x, contains_z_mm=_sz * (abs(COLUMN_SOCKET_XZ[0][1]) - COLUMN_SOCKET_DIAMETER / 2.0 - 2.0)),
            ),
            requirements=(
                "spotface_dia",
                "spotface_depth",
                "spotface_floor_corner_radius_max",
                "clearance_dia",
                "dia",
                "drill_depth_min",
                "thread",
                "thread_depth",
                "station",
                "height",
            ),
            fields={
                "at": ([_x, BASE_SCREW_Y, _sz * BASE_SCREW_SEAT_Z], _CROSS),
                "axis": ((0.0, 0.0, -float(_sz)), _CROSS),
                "face": (_face, ((_BUILD, "BASE_SCREW_FACES"),)),
                "spotface_dia": (
                    _general(SCREW_SPOTFACE_DIAMETER, "SpotFaceDia"),
                    ((_ATTACH, "SCREW_SPOTFACE_DIAMETER"), *_PRECISION),
                ),
                "spotface_dia_nominal": (SCREW_SPOTFACE_DIAMETER, ((_ATTACH, "SCREW_SPOTFACE_DIAMETER"),)),
                "spotface_depth": (
                    limits(BASE_SPOTFACE_DEPTH, _P["SpotFaceDepth"], _spec.SPOTFACE_DEPTH_BAND_MM, unit=UNIT),
                    ((_BUILD, "BASE_SPOTFACE_DEPTH"), "SPOTFACE_DEPTH_BAND_MM", "UNIT"),
                ),
                "spotface_depth_nominal": (BASE_SPOTFACE_DEPTH, ((_BUILD, "BASE_SPOTFACE_DEPTH"),)),
                "spotface_floor_corner_radius_max": (
                    SPOTFACE_FLOOR_CORNER_R_MAX,
                    ((_NOTES, "SPOTFACE_FLOOR_CORNER_R_MAX"), (_NOTES, "SPOTFACE_FLOOR_CORNER_TEXT")),
                ),
                "clearance_dia": (
                    drilled_limits(NEAR_WALL_CLEARANCE_DIAMETER, CROSS_CLEARANCE_PRECISION["hw-diam"], unit=UNIT),
                    (("fr_frame_cross_screw", "NEAR_WALL_CLEARANCE_DIAMETER"), (_SELF, "CROSS_CLEARANCE_PRECISION"), "UNIT"),
                ),
                "clearance_dia_nominal": (NEAR_WALL_CLEARANCE_DIAMETER, (("fr_frame_cross_screw", "NEAR_WALL_CLEARANCE_DIAMETER"),)),
                "clearance_extent": (CROSS_CLEARANCE_EXTENT_TEXT, ((_SELF, "CROSS_CLEARANCE_EXTENT_TEXT"),)),
                "dia": (
                    drilled_limits(BASE_CROSS_TAP_DRILL_DIA, CROSS_TAP_CALLOUT_PRECISION["hw-tapdrldia"], unit=UNIT),
                    ((_FASTENERS, "BASE_CROSS_TAP_DRILL_DIA"), *_CROSS_CALLOUT, "UNIT"),
                ),
                "nominal_dia": (BASE_CROSS_TAP_DRILL_DIA, ((_FASTENERS, "BASE_CROSS_TAP_DRILL_DIA"),)),
                "drill_depth_min": (_CROSS_DRILL_DEPTH, ((_FASTENERS, "BASE_CROSS_TAP_SPEC"), *_CROSS_CALLOUT)),
                "thread": (f"{BASE_CROSS_TAP_SPEC.size} UNF-{BASE_CROSS_TAP_SPEC.thread_class}", ((_FASTENERS, "BASE_CROSS_TAP_SPEC"),)),
                "thread_depth": (
                    limits(_CROSS_THREAD_DEPTH, CROSS_TAP_CALLOUT_PRECISION["hw-threaddepth"], unit=UNIT),
                    ((_FASTENERS, "BASE_CROSS_TAP_SPEC"), *_CROSS_CALLOUT, "UNIT"),
                ),
                "thread_depth_nominal": (_CROSS_THREAD_DEPTH, ((_FASTENERS, "BASE_CROSS_TAP_SPEC"),)),
                "depth_datum": ("spotface floor", _CROSS_CALLOUT),
                "far_wall_only": (True, _CROSS_CALLOUT),
                "mates": ("MHA-FR-VN-53", ((_SELF, "HOLE_SIDE_CALLOUTS"),)),
                "station": (
                    _general(_nominal_x, "CrossTapX" if _sx < 0 else "CrossTapFarX"),
                    ("COLUMN_SOCKET_XZ", *_PRECISION, (_SELF, "HOLE_SIDE_KEEP")),
                ),
                "station_nominal": (_nominal_x, ("COLUMN_SOCKET_XZ",)),
                "station_from": ("flange_west", ((_SELF, "HOLE_SIDE_KEEP"),)),
                "height": (
                    _general(BASE_SCREW_Y, "CrossScrewAxisHeight"),
                    ((_ATTACH, "BASE_SCREW_Y"), *_PRECISION, (_SELF, "HOLE_SIDE_KEEP")),
                ),
                "height_nominal": (BASE_SCREW_Y, ((_ATTACH, "BASE_SCREW_Y"),)),
                "height_from": ("underside", ((_SELF, "HOLE_SIDE_KEEP"),)),
                "height_axis": ("y", ((_SELF, "HOLE_SIDE_KEEP"),)),
            },
            precision={
                "spotface_dia": _P["SpotFaceDia"],
                "spotface_depth": _P["SpotFaceDepth"],
                "clearance_dia": CROSS_CLEARANCE_PRECISION["hw-diam"],
                "dia": CROSS_TAP_CALLOUT_PRECISION["hw-tapdrldia"],
                "thread_depth": CROSS_TAP_CALLOUT_PRECISION["hw-threaddepth"],
                "station": _P["CrossTapX"],
                "height": _P["CrossScrewAxisHeight"],
            },
        )
# The stamped serial "2", 1/8 figure stamp (sheet 1, located by reference).
requirement(
    "serial_stamp",
    kind="stamp",
    faces=(PlanarFace((0.0, 1.0, 0.0), STACK_HEIGHT - _build.SERIAL_DEPTH),),
    requirements=("text",),
    fields={
        "text": (SERIAL_TEXT, ((_BUILD, "SERIAL_TEXT"),)),
        "depth_ref": (_build.SERIAL_DEPTH, ((_BUILD, "SERIAL_DEPTH"),)),
        "height_in_ref": (SERIAL_HEIGHT_MM / 25.4, ((_BUILD, "SERIAL_HEIGHT_MM"),)),
        "station_ref": (_HALF_LENGTH + SERIAL_XZ[0], ((_BUILD, "SERIAL_XZ"), (_SELF, "SERIAL_NOTE"))),
        "lateral_ref": (BOTTOM_REAR_Z - SERIAL_XZ[1], ((_BUILD, "SERIAL_XZ"), (_SELF, "SERIAL_NOTE"))),
    },
)
# The weldment (sheet 6): the items and the four joints' AWS symbols, and
# the general weld notes.
requirement(
    "weldment",
    kind="weldment",
    faces=(PlanarFace((0.0, -1.0, 0.0), -POCKET_CEILING_Y),),
    requirements=("w1_groove", "w2_groove", "w3_groove", "w4_fillet"),
    fields={
        "w1_groove": (WELD_W1_GROOVE_DEPTH, ((_NOTES, "WELD_W1_GROOVE_DEPTH"),)),
        "w2_groove": (WELD_GROOVE_DEPTH, ((_NOTES, "WELD_GROOVE_DEPTH"),)),
        "w3_groove": (WELD_GROOVE_DEPTH, ((_NOTES, "WELD_GROOVE_DEPTH"),)),
        "w4_fillet": (WELD_FILLET_SIZE, ((_NOTES, "WELD_FILLET_SIZE"),)),
        "w1_places": (WELD_JOINT_COUNTS["W1"], ((_NOTES, "WELD_JOINT_COUNTS"),)),
        "w2_places": (WELD_JOINT_COUNTS["W2"], ((_NOTES, "WELD_JOINT_COUNTS"),)),
        "w3_places": (WELD_JOINT_COUNTS["W3"], ((_NOTES, "WELD_JOINT_COUNTS"),)),
        "w4_places": (WELD_JOINT_COUNTS["W4"], ((_NOTES, "WELD_JOINT_COUNTS"),)),
        "notes": (" ".join(WELD_NOTES.splitlines()), (("_weld_notes", "WELD_NOTES"),)),
        **{
            f"item{item}_{key}": (value, ((_NOTES, "WELDMENT_ITEMS"),))
            for item, qty, description, stock in WELDMENT_ITEMS
            for key, value in (("qty", int(qty)), ("description", description), ("stock", stock))
        },
    },
)

# Sheet 3, the underside. The bottom view holds sheet 1's plan station, so it
# reads as the plan turned over. SolidWorks' *Bottom view keeps machine +X to
# the right and lays +Z UP the sheet (the plan mirrored top to bottom); the
# build proves that mapping before any pick or text position relies on it.
BOTTOM_CENTER = TOP_CENTER
UNDERSIDE_SECTION_SCALE = (1, 2)
# Right of the bottom view and its pocket-width dimension, above the title
# block: at 1:2 the section's 287.2 mm runs 143.6 mm up the sheet and its
# 50.8 mm height 25.4 mm across. Its caption hangs 31.2 mm under the cut's
# lowest edge (bp3 render: at y 0.160 the caption ran into the title block).
UNDERSIDE_SECTION_CENTER = (0.300, 0.176)
# R7's lower B ink is y143.7122..149.8844 mm, across the y149.1 flange
# stroke. Extend the actual cutting sketch 10 mm south: arrows and native B
# follow; the full cut's X station, upper end and direction do not.
UNDERSIDE_CUT_START_Y = BOTTOM_CENTER[1] - 0.050
UNDERSIDE_CUT_END_Y = BOTTOM_CENTER[1] + 0.040


def _bottom_xy(x_mm: float, z_mm: float) -> tuple[float, float]:
    """Sheet point for a machine X/Z station in the sheet-3 bottom view."""
    return (
        BOTTOM_CENTER[0] + x_mm * VIEW_SCALE / 1000.0,
        BOTTOM_CENTER[1] + z_mm * VIEW_SCALE / 1000.0,
    )


# Section B-B crosses the retained +X lugs and the long rib. Its X station
# lies between the cross-tap spotface's outer edge and the pocket wall, so
# neither the horizontal taps nor the deck-seat threads clutter the cut.
# The socket bore/boss is intentionally sectioned as retained structure.
UNDERSIDE_CUT_X = (COLUMN_X + SCREW_SPOTFACE_DIAMETER / 2.0 + POCKET_HALF_X) / 2.0
if any(
    abs(UNDERSIDE_CUT_X - x) <= diameter / 2.0
    for _feature, stations, diameter in DECK_TAPPED_SEAT_FEATURES
    for x, _z in stations
):
    raise AssertionError("section B-B would cut a deck-seat bore")
if any(
    abs(UNDERSIDE_CUT_X - x) <= SCREW_SPOTFACE_DIAMETER / 2.0
    for x, _z in COLUMN_SOCKET_XZ
):
    raise AssertionError("section B-B would cut a cross-tap or its spotface")
if not any(
    shape[1] < UNDERSIDE_CUT_X < min(shape[2], POCKET_HALF_X)
    for shape in CROSS_TAP_LUG_SHAPES
):
    raise AssertionError("section B-B misses the retained lug inside the pocket")
if not LONG_RIB_SHAPE[1] < UNDERSIDE_CUT_X < LONG_RIB_SHAPE[2]:
    raise AssertionError("section B-B misses the long rib that carries RibRelief")

# Bottom-view texts, sheet metres, outside the weldment's footprint. The
# pocket size reads below the view, the socket/fillet group to its left,
# and rib thicknesses clear of their witness lines. PocketX/PocketY remain
# baselines from the hole table's real flange-corner origin.
UNDERSIDE_BOTTOM_KEEP = {
    "PocketLen": (0.163, 0.130),
    "PocketWid": (0.222, 0.200),
    # ".72 ±.03" (as welded; delegated ruling (Main) 2026-12-05, Q67 a;
    # precedent owner ruling B2, 2026-11-10; #2144): wider than the bare ".72".
    "PocketX": (0.1060, 0.2267),
    "PocketY": (0.0750, 0.2120),
    "SocketBossDia": (0.055, 0.140),
    "PocketFilletRadius": (0.050, 0.165),
    "LongRibThickness": (0.070, 0.198),
    "CrossRibThickness": (0.128 + CROSS_RIB_CENTER_X * VIEW_SCALE / 1000.0, 0.247),
}
UNDERSIDE_BOTTOM_NOTE_XY = (0.030, 0.258)
# The pocket depth's band is the title block's: it ends on the deck plate's
# welded underside, and the frame's underside is faced to it after welding
# (fr_harmonic_base_spec, AS_WELDED_DIMENSIONS), which the deck seats' thread
# stacks book (fr_harmonic_base_fasteners.POCKET_CEILING_BAND_MM). The sheet
# says so under SECTION B-B's 1.49 (machinist reviews of farm runs
# 20261209T141301901Z and main's v55: the band's basis was not shown).
UNDERSIDE_FACED_NOTE = (
    f"UNDERSIDE FACED TO {POCKET_CEILING_Y / LENGTH_UNITS[UNIT]:.2f}\nAFTER WELDING"
)
UNDERSIDE_FACED_NOTE_XY = (0.236, 0.147)
# The socket bosses stand on the sockets' own ColumnX/ColumnZ stations, and
# sheet 4 locates their centres from X0 Y0 (2X 1.24/16.76, 2X 1.25/10.07).
# 'COAXIAL WITH SOCKETS' was the only location before (PR #2702 proof); it
# left the bosses unlocated, the sockets being reference stations
# transferred from MHA-FR-02 (machinist review, #3124 farm run
# 20261119T202848942Z), and now would only restate the dimensions.
UNDERSIDE_BOTTOM_CALLOUTS = {
    "PocketLen": "POCKET",
    "SocketBossDia": f"{len(SOCKET_BOSS_SHAPES)}X SOCKET BOSSES",
    "PocketFilletRadius": f"{POCKET_FILLET_COUNT}X POCKET\nCORNERS",
    "LongRibThickness": "RIB",
    "CrossRibThickness": "RIB",
}
# Section B-B texts as machine (Y, Z) points projected through the section.
# Heights read outside the underside. PocketDepth crosses open pocket air;
# LugBottom refers to the retained lug, independently of every removed pad.
UNDERSIDE_OUTSIDE_Y_MM = -24.0
UNDERSIDE_SECTION_TEXT_MM = {
    "PocketDepth": (UNDERSIDE_OUTSIDE_Y_MM, -40.0),
    # Its 4X text ends short of the underside's line (farm run
    # 20261202T210050933Z: at -24 it ran .9 mm over it).
    "LugBottom": (-30.0, 80.0),
    "RibRelief": (UNDERSIDE_OUTSIDE_Y_MM, 0.0),
}
# B-B cuts only the long rib, but the cross rib's relief is the same
# "RibRelief" by equation, so its one height counts both ribs (plate-r5
# review: the cross rib's level was in no view); the four lug bottoms share
# LugBottom the same way. The counts ride as prefixes (DIMENSION_AFFIXES).

# Sheet 4: retained lug and rib locations from the table's X0 Y0 -- the
# flange's rear-west theoretical corner. One *Bottom view at 1:2 carries
# ordinary baselines, shortest innermost, without locating transferred seats.
LUGS_SCALE = (1.0, 2.0)
_LUGS_M_PER_MM = LUGS_SCALE[0] / LUGS_SCALE[1] / 1000.0
LUGS_CENTER = (0.2395, 0.1401)


def _lugs_xy(x_mm: float, z_mm: float) -> tuple[float, float]:
    """Sheet point for a machine X/Z station in the sheet-4 bottom view."""
    return (
        LUGS_CENTER[0] + x_mm * _LUGS_M_PER_MM,
        LUGS_CENTER[1] + z_mm * _LUGS_M_PER_MM,
    )


LUGS_DATUM = _lugs_xy(-BOTTOM_LENGTH / 2.0, BOTTOM_REAR_Z)
LUGS_BASELINE_FIRST_M = 0.0052
LUGS_BASELINE_ROW_M = 0.0057
# X rows compact after removing the interior-island dimensions. Y columns
# keep the proven positions so their texts remain clear of extension lines.
# The socket-boss stations (#3124) nest outside them by length: the 1.24
# nearest, its text right of the 1.56's extension line (its span is shorter
# than the text), the 16.76 outermost. The 1.25 is too short for its arrows,
# whose upper one overruns X0 by about 10 mm, so its column stands just
# right of the 2.70's dimension line (farm leaf drawing:fr_harmonic_base
# 20261119T225309Z: text-on-line at 14 mm).
LUGS_X_ROWS = (
    # Right of the boss station and the 1.56's extension line, under the
    # 1.56's own text: left of X0 its text straddled X0's extension line and
    # the 1.25's dimension line (farm run 20261202T210050933Z).
    ("SocketBossNearX", -158.0),
    # Its text's leading end about 7 mm right of its own extension line
    # (sheet x 145.0): at
    # -166.5 the line ran into its leading '2' (machinist review, farm runs
    # 20261204T220709352Z, 20261204T222726269Z).
    ("Lug1X", -150.0),
    ("CrossRibX", CROSS_RIB_CENTER_X - 90.0),
    ("Lug3X", -19.8),
    ("SocketBossFarX", 100.0),
)
LUGS_Y_COLUMNS = (
    ("SocketBossNearY", 19.0, 8.0),
    ("Lug1Y", 34.25, 28.0),
    ("LongRibY", 54.75, 52.0),
    ("Lug0Y", 76.25, 86.0),
    ("SocketBossFarY", 96.0, 105.0),
)
UNDERSIDE_LUGS_KEEP = {
    **{
        name: (
            _lugs_xy(x_mm, 0.0)[0],
            LUGS_DATUM[1] + LUGS_BASELINE_FIRST_M + row * LUGS_BASELINE_ROW_M,
        )
        for row, (name, x_mm) in enumerate(LUGS_X_ROWS)
    },
    **{
        name: (
            LUGS_DATUM[0] - offset_mm / 1000.0,
            LUGS_DATUM[1] - depth_mm / 1000.0,
        )
        for name, offset_mm, depth_mm in LUGS_Y_COLUMNS
    },
}
# The view's plain name under its left half, left of the title block: the
# baselines' extension lines show their X0 Y0 corner (novice-rubric screen
# 20261107T081227004Z struck the prose label block, its scale equal to the
# sheet's, and the LUG BOTTOMS pointer that deferred to section B-B).
LUGS_NOTE = "BOTTOM VIEW"
LUGS_NOTE_XY = (0.140, 0.062)

# Sheet 6 (WELDMENT), owner ruling Q23 (#3891): one drawing for the
# weldment, the pieces as items.  The underside at the sheet's 1:4, the
# front elevation over it (third angle: the bottom view under the front),
# each spanning x 0.068-0.182; the item table and the weld note right of
# them, over the title block.
WELDMENT_BOTTOM_CENTER = (0.125, 0.150)
WELDMENT_FRONT_CENTER = (0.125, 0.228)
WELDMENT_BOTTOM_NOTE_XY = (0.110, 0.080)
# Thin continuous (swLineCONTINUOUS, swLW_THIN): a joint line the weld
# arrows land on; drawn phantom it read as a hidden line (machinist review,
# rule 9; farm run 20261202T220956944Z).
WELD_SEAM_LINE_STYLE = 0
WELD_SEAM_LINE_WEIGHT = 0
# The rib seam W4 points at: the long rib's north side between the west end
# bar's seam and the cross rib, as model -X distances (mm).
WELD_W4_SEAM_X = (150.0, 40.0)
# The item balloons (the ITEMS table's numbers): each tip on its piece's
# underside (model mm; the plate seen in the pocket ceiling, the ribs on
# their relieved bottoms), each balloon in a margin beside the view.
WELDMENT_BALLOONS: tuple[tuple[str, tuple[float, float, float], tuple[float, float]], ...] = (
    ("1", (-60.0, POCKET_CEILING_Y, 60.0), (0.035, 0.200)),
    ("2", (-220.0, 0.0, -60.0), (0.035, 0.120)),
    ("3", (0.0, 0.0, -134.0), (0.095, 0.095)),
    ("4", (-120.0, RIB_RELIEF, 0.0), (0.035, 0.160)),
    ("5", (CROSS_RIB_CENTER_X, RIB_RELIEF, -60.0), (0.150, 0.095)),
)
_SW_BALLOON_CIRCULAR = 1  # swBalloonStyle_e.swBS_Circular
_SW_BALLOON_FIT_2_CHARS = 2  # swBalloonFit_e
# Each joint symbol's leader end (sheet m), the reference line running
# _drawing_weld.REFERENCE_LENGTH from it toward its tail (+1 right, -1
# left).  W1 right of the views, its arrow running up-left to the
# elevation's east W1 seam; W4 right of the underside, its arrow running
# down-left into the view; W2 over the elevation's west end, its arrow down-right to
# the plate edge's middle; W3 under the elevation, left of its seam (166.8,
# 226.4 mm), its arrow running up: a symbol over the seam put its text on
# the item table (farm runs 20261202T213911849Z, 20261202T215840511Z).
WELD_W1_SYMBOL_XY = (0.200, 0.200)
WELD_W4_SYMBOL_XY = (0.200, 0.110)
WELD_W2_SYMBOL_XY = (0.084, 0.255)
WELD_W3_SYMBOL_XY = (0.169, 0.203)
WELD_TAIL_DIRS = {"W1": 1, "W4": 1, "W2": -1, "W3": -1}
WELDMENT_TABLE_TOP_LEFT = (0.240, 0.262)
WELD_NOTE_XY = (0.240, 0.175)


_SW_NOTE = 6  # swAnnotationType_e.swNote


def _log_tapped_hole_notes(adapter: Any, ddoc: Any) -> None:
    """Log each descriptive tapped-hole note by sheet and view before the final
    cleanup deletes them, so a TAPPED_HOLE_NOTES mismatch names where it is."""
    per_view: dict[str, list[str]] = {}
    for sheet_name in SHEET_NAMES:
        if not ddoc.ActivateSheet(sheet_name):
            raise RuntimeError(f"failed to activate {sheet_name} for the note inventory")
        for view in iter_views(adapter):
            texts = []
            annotation = _early_bound(view, "IView").GetFirstAnnotation3()
            while annotation is not None:
                annotation = _early_bound(annotation, "IAnnotation")
                if annotation.GetType() == _SW_NOTE:
                    text = str(_early_bound(annotation.GetSpecificAnnotation(), "INote").GetText() or "")
                    if TAPPED_HOLE_NOTE.lower() in text.lower():
                        texts.append(text)
                annotation = annotation.GetNext3()
            if texts:
                per_view[f"{sheet_name}/{view_name(adapter, view)}"] = texts
    _telemetry.info(
        f"tapped-hole notes before cleanup: {sum(map(len, per_view.values()))} "
        f"(expected {TAPPED_HOLE_NOTES}): {per_view!r}"
    )


Segment = tuple[float, float, float, float]  # x0, y0, x1, y1 in sheet metres

# swLeaderSide_e (R2026x swconst.dll): which end of the shoulder the leader
# leaves from.
_LEADER_SIDE_LEFT = 1
_LEADER_SIDE_RIGHT = 2


def _callout_display_data(
    display: Any, label: str
) -> tuple[list[float], list[Segment], list[tuple[str, list[float], float]]]:
    """A native hole callout's IDisplayData: its text anchor, its lines and
    its text rows (text, lower-left, height), all in sheet metres."""
    display = _early_bound(display, "IDisplayDimension")
    annotation = _early_bound(display.GetAnnotation(), "IAnnotation")
    anchor = [float(v) for v in annotation.GetPosition()][:2]
    data = _early_bound(display.GetDisplayData(), "IDisplayData")
    # GetLineAtIndex2 -> [color, lineType, ?, ?, start xyz, end xyz].
    lines = []
    for index in range(int(data.GetLineCount())):
        values = [float(v) for v in data.GetLineAtIndex2(index)]
        lines.append((values[4], values[5], values[7], values[8]))
    texts = [
        (
            str(data.GetTextAtIndex(index)),
            [float(v) for v in (data.GetTextPositionAtIndex(index) or ())],
            float(data.GetTextHeightAtIndex(index)),
        )
        for index in range(int(data.GetTextCount()))
    ]
    _telemetry.info(
        f"callout {label} display data: anchor={anchor!r} lines={lines!r} texts={texts!r}"
    )
    return anchor, lines, texts


def _is_shoulder(line: Segment) -> bool:
    return abs(line[1] - line[3]) < 1e-7


def leader_segments(lines: list[Segment]) -> list[Segment]:
    """A callout's leader: every line of its display data but the horizontal
    shoulder under its text."""
    return [line for line in lines if not _is_shoulder(line)]


def leader_sides(lines: list[Segment], label: str) -> tuple[int, int]:
    """(attached, nearest) as swLeaderSide_e: the shoulder end the leader
    leaves from now, and the end nearer the leader's tip (the hole)."""
    shoulders = [line for line in lines if _is_shoulder(line)]
    leaders = leader_segments(lines)
    if not shoulders or not leaders:
        raise RuntimeError(f"callout {label} has no shoulder or no leader: {lines!r}")
    left = min(x for line in shoulders for x in (line[0], line[2]))
    right = max(x for line in shoulders for x in (line[0], line[2]))
    shoulder_y = shoulders[0][1]
    ends = [(x, y) for line in leaders for x, y in ((line[0], line[1]), (line[2], line[3]))]
    joint = min(ends, key=lambda end: abs(end[1] - shoulder_y))
    tip = max(ends, key=lambda end: abs(end[1] - shoulder_y))
    attached = _LEADER_SIDE_LEFT if abs(joint[0] - left) < abs(joint[0] - right) else _LEADER_SIDE_RIGHT
    nearest = _LEADER_SIDE_LEFT if abs(tip[0] - left) < abs(tip[0] - right) else _LEADER_SIDE_RIGHT
    return attached, nearest


def _attach_leader_nearest_hole(adapter: Any, display: Any, label: str) -> None:
    """Ask SolidWorks to run ``display``'s leader from the shoulder end nearest
    its hole, and log what it did. IAnnotation.SetLeader3 documents leader-side
    control for notes and symbols, not dimensions, so a refusal or no change is
    logged as evidence rather than failing the build."""
    _anchor, lines, _texts = _callout_display_data(display, f"{label} (leader side)")
    attached, nearest = leader_sides(lines, label)
    if attached == nearest:
        _telemetry.info(f"callout {label} leader already leaves the shoulder end nearest its hole")
        return
    annotation = _early_bound(_early_bound(display, "IDisplayDimension").GetAnnotation(), "IAnnotation")
    side_before = int(annotation.GetLeaderSide())
    style = int(annotation.GetLeaderStyle())
    smart = bool(annotation.GetSmartArrowHeadStyle())
    try:
        status: Any = int(annotation.SetLeader3(style, nearest, smart, False, False, False))
    except Exception as error:  # the evidence is the point: record a refusal, keep building
        status = f"raised {error!r}"
    _early_bound(adapter.currentModel, "IModelDoc2").GraphicsRedraw2()
    _anchor, lines_after, _texts = _callout_display_data(display, f"{label} (leader side, after)")
    attached_after, _ = leader_sides(lines_after, label)
    _telemetry.info(
        f"callout {label} leader side: attached {attached} -> {attached_after}, wanted {nearest}; "
        f"GetLeaderSide {side_before} -> {int(annotation.GetLeaderSide())}; "
        f"SetLeader3(style={style}, side={nearest}, smart={smart}) returned {status}"
    )


# A drawn station a hundredth of a millimetre off its intended sheet point is
# still that point; a wrong axis mapping is tens of millimetres off.
_PROJECTION_TOLERANCE_M = 1e-5


def _require_bottom_view_mapping(
    adapter: Any, view: Any, sheet_xy: Any = _bottom_xy, *, sheet: str = "sheet 3"
) -> None:
    """Fail unless the bottom view maps machine X/Z the way ``sheet_xy`` (and
    so the cutting line and every bottom-view text position) assumes."""
    stations = ((0.0, 0.0), (100.0, 0.0), (0.0, 100.0))
    drawn = model_points_in_view(
        adapter,
        view,
        [(x / 1000.0, 0.0, z / 1000.0) for x, z in stations],
        label=f"{sheet} bottom view mapping",
    )
    for (x, z), point in zip(stations, drawn, strict=True):
        expected = sheet_xy(x, z)
        error = max(abs(point[0] - expected[0]), abs(point[1] - expected[1]))
        if error > _PROJECTION_TOLERANCE_M:
            raise RuntimeError(
                f"bottom view draws machine X/Z ({x}, {z}) mm at {point}, not {expected}: "
                f"{sheet} assumes +X right and +Z up"
            )


def _section_turns_clockwise(adapter: Any, section: Any) -> bool:
    """True when ``section`` lays machine +Y rightward and +Z up or down the
    sheet: the upright section turned 90 degrees clockwise, as the shared
    section-label text says."""
    underside, deck, rear = model_points_in_view(
        adapter,
        section,
        [
            (UNDERSIDE_CUT_X / 1000.0, 0.0, 0.0),
            (UNDERSIDE_CUT_X / 1000.0, STACK_HEIGHT / 1000.0, 0.0),
            (UNDERSIDE_CUT_X / 1000.0, 0.0, BOTTOM_REAR_Z / 1000.0),
        ],
        label="section B-B orientation",
    )
    return (
        deck[0] - underside[0] > _PROJECTION_TOLERANCE_M
        and abs(deck[1] - underside[1]) <= _PROJECTION_TOLERANCE_M
        and abs(rear[0] - underside[0]) <= _PROJECTION_TOLERANCE_M
    )


def _turn_underside_section_clockwise(adapter: Any, section: Any) -> None:
    """Make section B-B read the way its label says.

    The label's rotation text is a document preference that A-A's orientation
    fixes, and which way a section from a bottom view looks is SolidWorks'
    choice. If B-B lays +Y leftward, reversing its cut direction flips it;
    if neither way is clockwise, the build fails rather than print a false
    label."""
    if _section_turns_clockwise(adapter, section):
        return
    _early_bound(section.GetSection(), "IDrSection").SetReversedCutDirection(True)
    rebuild_drawing(adapter, label="section B-B reversed")
    if not _section_turns_clockwise(adapter, section):
        raise RuntimeError(
            "section B-B lays machine +Y leftward or along the cut either way round, "
            "so its 'ROTATED 90 DEG CW' label would be false"
        )


def _set_active_sheet_scale(adapter: Any, scale: tuple[float, float]) -> None:
    """Set the active sheet's scale and verify it persisted natively."""
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    sheet = adapter._get_attr_or_call(ddoc, "GetCurrentSheet")
    if sheet is None:
        raise RuntimeError("no active sheet to scale before a section")
    name = str(adapter._get_attr_or_call(sheet, "GetName") or "")
    wanted = (float(scale[0]), float(scale[1]))
    if not sheet.SetScale(wanted[0], wanted[1], False, False):
        raise RuntimeError(f"failed to set sheet {name!r} to {wanted[0]:g}:{wanted[1]:g}")
    properties = list(adapter._get_attr_or_call(sheet, "GetProperties2") or [])
    if len(properties) < 4 or (float(properties[2]), float(properties[3])) != wanted:
        raise RuntimeError(f"sheet {name!r} scale did not persist: {properties!r}")


_CENTER_MARK_ANNOTATION = 13  # swAnnotationType_e.swCenterMarkSym
# One mark per plan hole (the four sockets, eighteen deck seats and the two
# reference holes), and one per cross-tap X station on the front view.
HOLE_TOP_CENTER_MARKS = len(ALL_HOLES) + len(REFERENCE_TABLE_HOLES)
HOLE_SIDE_CENTER_MARKS = len({x for x, _z in COLUMN_SOCKET_XZ})


def _center_mark_count(view: Any) -> int:
    """The view's centre-mark annotations (a bare view answers None)."""
    return len(
        _early_bound(view, "IView").GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ()
    )


def _require_single_center_marks(
    adapter: Any, view: Any, expected: int, *, label: str
) -> None:
    """Exactly one ASME mark per hole: the template inserts them when a view
    is placed, and a second auto_center_marks pass printed every one twice
    (inch review b2 layout audit). Insert only on a bare view, then prove it."""
    if _center_mark_count(view) == 0 and not auto_center_marks(
        adapter, view, holes=True, size=0.0025
    ):
        raise RuntimeError(f"failed to add ASME center marks to the {label}")
    count = _center_mark_count(view)
    if count != expected:
        raise RuntimeError(f"{label} carries {count} center marks, expected {expected}")


def _require_section_caption_scale(
    adapter: Any, section: Any, *, label: str, scaled: bool
) -> None:
    """The section's one native caption carries the scale compartment that
    prints SECTION_LABEL_SCALE_TEXT exactly when ``scaled``: B-B's 1:2 on a
    1:4 sheet does, A-A at its sheet's own 1:4 must not restate it."""
    notes = [
        _early_bound(raw, "INote")
        for raw in (_early_bound(section, "IView").GetNotes() or ())
    ]
    linked = [str(note.PropertyLinkedText or "") for note in notes]
    captions = [text for text in linked if "<VLLABEL>" in text]
    if len(captions) != 1 or ("<VLSCALEV>" in captions[0]) != scaled:
        raise RuntimeError(
            f"{label} caption {'lacks' if scaled else 'carries'} the scale compartment "
            f"that prints {SECTION_LABEL_SCALE_TEXT!r}: linked notes {linked!r}"
        )


def _set_dimension_affixes(
    adapter: Any, annotations: list[Any], affixes: dict[str, tuple[str, str]]
) -> None:
    """Write and read back the prefix and suffix of named model dimensions."""
    remaining = dict(affixes)
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        if name not in remaining:
            continue
        prefix, suffix = remaining.pop(name)
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.SetText(1, prefix)  # swDimensionTextPrefix
        display.SetText(2, suffix)  # swDimensionTextSuffix
        actual = (str(display.GetText(1) or ""), str(display.GetText(2) or ""))
        if actual != (prefix, suffix):
            raise RuntimeError(f"{name} prefix/suffix did not persist: {actual!r}")
    if remaining:
        raise RuntimeError(f"dimension affixes not applied: {sorted(remaining)}")


def _add_serial_location(adapter: Any, view: Any) -> None:
    """Locate the stamped ID from X0 Y0 with two reference dimensions.

    The serial is a cosmetic DXF cut with no model dimension to import, so the
    sheet measures it: a view-owned point on the serial station, X from a
    second point on the table's theoretical corner (its extension line drops
    below the plan with PadX/DeckX's) and Y from the flange's rear edge, the
    Y0 line, so no extension line lies along an outline. Both read as REF at
    the spec's reference places; the leader note gives the character height.
    """
    corner = create_view_theoretical_datum(
        adapter,
        view,
        point_xy=(-BOTTOM_LENGTH / 2000.0, -BOTTOM_REAR_Z / 1000.0),
        label="stamped-ID X0 Y0 corner",
    )
    serial = create_view_theoretical_datum(
        adapter,
        view,
        point_xy=(SERIAL_XZ[0] / 1000.0, -SERIAL_XZ[1] / 1000.0),
        label="stamped-ID station",
    )
    # The flange's rear edge as an entity, the hole table's own X axis: a sheet
    # pick at its line took the pad's rear edge 6.35 mm inboard (run
    # 20261107T105311094Z measured 13.037 mm, not 19.387).
    _rims, rear_edge, _west_edge = _visible_hole_table_entities(adapter, view, ())
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    name = view_name(adapter, view)
    for label, first, text_xy, expected_mm in (
        ("stamped-ID X", corner, SERIAL_X_TEXT_XY, SERIAL_XZ[0] + BOTTOM_LENGTH / 2.0),
        ("stamped-ID Y", None, SERIAL_Y_TEXT_XY, BOTTOM_REAR_Z - SERIAL_XZ[1]),
    ):
        if not ddoc.ActivateView(name):
            raise RuntimeError(f"failed to activate the {label} view {name!r}")
        draw.ClearSelection2(True)
        manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
        data = manager.CreateSelectData()
        data.View = view
        if first is None:
            picked = _early_bound(rear_edge, "IEntity").Select4(False, data)
        else:
            picked = first.Select4(False, data)
        if not picked or not serial.Select4(True, data):
            raise RuntimeError(f"failed to select the {label} dimension's ends")
        if first is None:
            dimension = draw.AddVerticalDimension2(*text_xy, 0.0)
        else:
            dimension = draw.AddHorizontalDimension2(*text_xy, 0.0)
        draw.ClearSelection2(True)
        if dimension is None:
            raise RuntimeError(f"failed to add the {label} dimension")
        display = _early_bound(dimension, "IDisplayDimension")
        model_dimension = _early_bound(display.GetDimension2(0), "IDimension")
        model_dimension.DrivenState = 1  # swDimensionDriven
        measured_mm = float(model_dimension.SystemValue) * 1000.0
        if abs(measured_mm - expected_mm) > 0.01:
            raise RuntimeError(
                f"{label} measures {measured_mm:.3f} mm, expected {expected_mm:.3f} mm"
            )
        set_reference_dimension(adapter, display.GetAnnotation(), label=label)
        display.SetPrecision3(DRAWING_REFERENCE_PRECISION, -1, -1, -1)
        if int(display.GetPrimaryPrecision2()) != DRAWING_REFERENCE_PRECISION:
            raise RuntimeError(f"{label} reference precision did not persist")


def _visible_hole_table_entities(
    adapter: Any, view: Any, holes: tuple[tuple[float, float, float], ...]
) -> tuple[tuple[Any, ...], Any, Any]:
    """Return hole rims and the two outer edges used as ordinary table axes.

    The plan corners are broken by the modelled corner radii, so no finished
    vertex exists at the table origin.  The caller supplies these visible
    outer edges to establish their virtual intersection, while the retained
    view point makes that same theoretical corner visible on the sheet.
    """
    components = adapter._attempt(lambda: view.GetVisibleComponents(), default=()) or ()
    circles: list[tuple[float, float, float, Any]] = []
    lines: list[tuple[tuple[float, ...], Any]] = []

    for component in components:
        visible_edges = (
            adapter._attempt(
                lambda c=component: visible_component_entities(
                    view, c, 1
                ),  # swViewEntityType_Edge
                default=(),
            )
            or ()
        )
        for edge in visible_edges:
            edge = _early_bound(edge, "IEdge")
            curve = _early_bound(edge.GetCurve(), "ICurve")
            if curve.IsCircle():
                parameters = tuple(float(value) for value in curve.CircleParams)
                circles.append((parameters[0], parameters[2], parameters[6], edge))
                continue
            if curve.IsLine():
                parameters = tuple(float(value) for value in curve.LineParams)
                lines.append((parameters, edge))

    selected_edges: list[Any] = []
    used: set[int] = set()
    for x_mm, z_mm, diameter_mm in holes:
        expected = (
            x_mm / 1000.0,
            z_mm / 1000.0,
            diameter_mm / 2000.0,
        )
        candidates = sorted(
            (
                abs(x - expected[0]) + abs(z - expected[1]) + abs(radius - expected[2]),
                index,
                edge,
            )
            for index, (x, z, radius, edge) in enumerate(circles)
            if index not in used
        )
        if not candidates or candidates[0][0] > 5e-5:
            nearest = candidates[0][0] if candidates else None
            raise RuntimeError(
                "harmonic-base plan has no visible circular rim for hole "
                f"({x_mm:g}, {z_mm:g}) diameter {diameter_mm:g} mm; "
                f"nearest error={nearest!r} m"
            )
        _, index, edge = candidates[0]
        used.add(index)
        selected_edges.append(edge)

    x_axis_candidates = [
        edge
        for parameters, edge in lines
        if abs(parameters[2] - BOTTOM_REAR_Z / 1000.0) <= 2e-6
        and abs(parameters[3]) >= 0.99
    ]
    y_axis_candidates = [
        edge
        for parameters, edge in lines
        if abs(parameters[0] + BOTTOM_LENGTH / 2000.0) <= 2e-6
        and abs(parameters[5]) >= 0.99
    ]
    if not x_axis_candidates or not y_axis_candidates:
        raise RuntimeError(
            "harmonic-base plan is missing a visible outer table-axis edge"
        )

    return (
        tuple(selected_edges),
        x_axis_candidates[0],
        y_axis_candidates[0],
    )


def _weldment_sheet(adapter: Any, ddoc: Any) -> None:
    """Sheet 6: the weldment (owner ruling Q23, #3891).

    The underside carries the item balloons and a rib's seam (W4); the front
    elevation over it carries the deck plate's end (W1), plate-to-wall (W2)
    and wall-to-end-bar (W3) seams; the item table and the weld note stand
    right of the views.  No dimension is imported here.
    """
    if not ddoc.ActivateSheet(SHEET_NAMES[5]):
        raise RuntimeError("failed to activate harmonic-base weldment sheet")
    # The underside first: SolidWorks hangs the tapped-hole notes on the
    # sheet's first view (FIRST_SHEET_VIEWS).
    bottom = place_view(
        adapter, str(SOURCE), "*Bottom", *WELDMENT_BOTTOM_CENTER, scale=SHEET_SCALE
    )
    front = place_view(
        adapter, str(SOURCE), "*Front", *WELDMENT_FRONT_CENTER, scale=SHEET_SCALE
    )
    set_hidden_lines_removed(adapter, bottom)
    set_hidden_lines_removed(adapter, front)

    def sheet(view: Any, x: float, y: float, z: float, label: str) -> tuple[float, float]:
        point = model_point_in_view(
            adapter, view, (x / 1000.0, y / 1000.0, z / 1000.0), label=label,
        )
        return (float(point[0]), float(point[1]))

    font = {"style": WELD_SEAM_LINE_STYLE, "width": WELD_SEAM_LINE_WEIGHT}
    # The long rib's rear side on the plate (W4), west of the cross rib. The
    # deck plate's ends (W1) are drawn on the elevation only, where W1's
    # symbol lands: a W1 line in one pocket of the underside, with no symbol
    # on it, read as a stray edge (machinist review of farm run
    # 20261209T143852210Z, and main's v55 review).
    rib_side = LONG_RIB_CENTER_Z + RIB_THICKNESS / 2.0
    bottom_lines = {
        "W4 long rib": (
            sheet(bottom, -WELD_W4_SEAM_X[0], POCKET_CEILING_Y, rib_side, "W4 seam west end"),
            sheet(bottom, -WELD_W4_SEAM_X[1], POCKET_CEILING_Y, rib_side, "W4 seam east end"),
        ),
    }
    # On the front face: the plate's edge on the long wall (W2) between the
    # end bars, and at each end bar the wall's end (W3) under the plate's
    # end (W1).
    front_lines = {
        "W2": (
            sheet(front, -DECK_HALF_X, POCKET_CEILING_Y, 0.0, "W2 seam west end"),
            sheet(front, DECK_HALF_X, POCKET_CEILING_Y, 0.0, "W2 seam east end"),
        ),
    }
    for sx, end in ((1.0, "east"), (-1.0, "west")):
        front_lines[f"W3 {end}"] = (
            sheet(front, sx * DECK_HALF_X, 0.0, 0.0, f"W3 {end} seam foot"),
            sheet(front, sx * DECK_HALF_X, POCKET_CEILING_Y, 0.0, f"W3 {end} seam top"),
        )
        front_lines[f"W1 {end}"] = (
            sheet(front, sx * DECK_HALF_X, POCKET_CEILING_Y, 0.0, f"W1 {end} seam foot"),
            sheet(front, sx * DECK_HALF_X, GREEN_TOP, 0.0, f"W1 {end} seam top"),
        )
    seams = {
        **sketch_lines(adapter, bottom, bottom_lines, label="weldment seam", **font),
        **sketch_lines(adapter, front, front_lines, label="weldment seam", **font),
    }
    rebuild_drawing(adapter, label="weldment seams")
    require_placed(adapter, seams, label="weldment seam", stage="drawn", **font)

    # The item balloons, each on its piece's underside, from the margins.
    for item, (x, y, z), text_xy in WELDMENT_BALLOONS:
        note = _early_bound(
            add_leader_note(
                adapter,
                item,
                text_xy=text_xy,
                attach_xy=sheet(bottom, x, y, z, f"item {item}"),
                label=f"weldment item {item}",
                view=bottom,
            ),
            "INote",
        )
        if not note.SetBalloon(_SW_BALLOON_CIRCULAR, _SW_BALLOON_FIT_2_CHARS):
            raise RuntimeError(f"weldment item {item}: balloon style refused")
    rebuild_drawing(adapter, label="weldment balloons")

    # Each symbol's arrow lands on the middle of its joint's seam line.
    ends = {**bottom_lines, **front_lines}
    symbols = (
        ("W1 east", WELD_W1_SYMBOL_XY, BEVEL_GROOVE, WELD_W1_GROOVE_DEPTH, False,
         "W1", "deck plate end joint W1"),
        ("W4 long rib", WELD_W4_SYMBOL_XY, FILLET, WELD_FILLET_SIZE, False,
         "W4", "rib joint W4"),
        ("W2", WELD_W2_SYMBOL_XY, BEVEL_GROOVE, WELD_GROOVE_DEPTH, True,
         "W2", "plate edge joint W2"),
        ("W3 east", WELD_W3_SYMBOL_XY, BEVEL_GROOVE, WELD_GROOVE_DEPTH, True,
         "W3", "wall end joint W3"),
    )
    for seam, leader_end, glyph, size, flush, joint, label in symbols:
        (x0, y0), (x1, y1) = ends[seam]
        add_weld_symbol(
            adapter, ddoc, SHEET_NAMES[5],
            WeldSymbol(
                tip=((x0 + x1) / 2.0, (y0 + y1) / 2.0),
                leader_end=leader_end,
                tail_dir=WELD_TAIL_DIRS[joint],
                glyph=glyph,
                size=size,
                both_sides=False,
                flush=flush,
                all_around=False,
                tail=WELD_JOINT_COUNTS[joint],
            ),
            label=label,
        )

    insert_general_table(
        adapter,
        title=WELDMENT_TABLE_TITLE,
        header=WELDMENT_TABLE_HEADER,
        rows=WELDMENT_ITEMS,
        top_left=WELDMENT_TABLE_TOP_LEFT,
        label="weldment items",
    )
    weld_note = add_note_block(adapter, WELD_NOTES, WELD_NOTE_XY, label="weld note")
    anchor_note(adapter, weld_note, WELD_NOTE_XY, label="weld note")
    add_note(adapter, "BOTTOM VIEW", *WELDMENT_BOTTOM_NOTE_XY)


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open harmonic-base source", adapter.open_model(str(SOURCE)))
    for index in range(len(COLUMN_SOCKET_XZ)):
        name = "SocketDia" if index == 0 else f"Socket{index}Dia"
        raw = adapter.currentModel.Parameter(f"{name}@ColumnSocketProfile")
        if raw is None:
            raise RuntimeError(f"source is missing the native {name} socket dimension")
        dimension = _early_bound(raw, "IDimension")
        tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
        if int(tolerance.Type) != 0:  # swTolNONE; the assigned tube governs fit
            raise RuntimeError(f"{name} retains a fixed bore tolerance; rebuild the match-fit source")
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
        unit=UNIT,
        decimals=HOLE_TABLE_PRECISION,
    )
    create_blank_drawing_sheets(adapter, SHEET_NAMES, label="harmonic-base package")
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Harmonic Base Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "harmonic base; stepped; welded 1018 frame",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    # swDetailingSectionViewLineStyleDisplay: 0 draws each cutting-plane line
    # whole, arrow to arrow (novice-rubric screen 20261107T081227004Z: the
    # end-only stubs left A-A and B-B with no line across the part, rule 9).
    if not extension.SetUserPreferenceInteger(542, 0, 0):
        raise RuntimeError("failed to set whole section cutting lines")
    if extension.GetUserPreferenceInteger(542, 0) != 0:
        raise RuntimeError("section cutting-line style did not persist")
    # swDetailingSectionViewLabels_{PerStandard,Scale,CustomScale} = 242/247/84
    # and swDetailingViewLabelsScale_SCALEcustom = 3, read off this install's
    # swconst.tlb (R2026x). The custom scale compartment is the only writable
    # text in a native section label, and it is where the rotation qualifier
    # belongs: a second free-note label beside the view is what the 2026-09
    # review read as Section A-A labelled twice.
    if not extension.SetUserPreferenceToggle(242, 0, False):
        raise RuntimeError("failed to release the standard section-label defaults")
    if not extension.SetUserPreferenceInteger(247, 0, 3):
        raise RuntimeError("failed to select custom section-label scale text")
    if not extension.SetUserPreferenceString(84, 0, SECTION_LABEL_SCALE_TEXT):
        raise RuntimeError("failed to write the section-label scale text")
    if (
        extension.GetUserPreferenceToggle(242, 0)
        or int(extension.GetUserPreferenceInteger(247, 0)) != 3
        or str(extension.GetUserPreferenceString(84, 0)) != SECTION_LABEL_SCALE_TEXT
    ):
        raise RuntimeError("native section-label scale text did not persist")
    ddoc = _early_bound(drawing_model, "IDrawingDoc")

    if not ddoc.ActivateSheet(SHEET_NAMES[0]):
        raise RuntimeError("failed to activate harmonic-base geometry sheet")
    top = place_view(adapter, str(SOURCE), "*Top", *TOP_CENTER, scale=SHEET_SCALE)
    side = place_view(adapter, str(SOURCE), "*Front", *SIDE_CENTER, scale=SHEET_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    # drawing-guidelines.md rule 9 (show internal shape in solid lines): hidden lines only where they inform. Nothing on this sheet is
    # communicated by a dashed edge -- the envelope, the corner radii, the
    # heights and the stamped ID all read off the outline, and every internal
    # feature is defined by sheet 2's hole table, its callouts and section A-A
    # -- so both orthographic views stay hidden-lines-REMOVED and their
    # dimensions sit on clean geometry. The dashed B1-H4 tap haystack the front
    # elevation used to carry was the 2026-09 review's clarity finding: the
    # hole table already states every size and depth it drew.
    for view in (top, side, iso):
        set_hidden_lines_removed(adapter, view)

    # HeightReference's point-only baselines and PlanReference's plan stations
    # are saved blanked in the model, so their own views use hidden-owner curation.
    top_dimensions = curate_hidden_owner_dimensions(
        adapter,
        top,
        keep=GEOMETRY_TOP_KEEP,
        view_label="geometry top",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    side_dimensions = curate_hidden_owner_dimensions(
        adapter,
        side,
        keep=SIDE_KEEP,
        view_label="geometry front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    set_dimension_callouts(
        adapter,
        [*top_dimensions, *side_dimensions],
        GEOMETRY_CALLOUTS,
    )
    for annotation in top_dimensions:
        name = dimension_name(adapter, annotation)
        if name not in ("PadCornerRadius", "FlangeCornerRadius", "DeckCornerRadius"):
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.ArcExtensionLineOrOppositeSide = False
        if display.ArcExtensionLineOrOppositeSide:
            raise RuntimeError(f"{name} leader did not stay on its native corner arc")
    # Independent manufacturing heights start on the faced underside:
    # BottomThickness and GreenTopHeight, with DeckRise above the green land.
    # The overall deck height is only their derived GreenTopHeight + DeckRise
    # reference, not another tolerance chained through the flange thickness.
    overall_height = _add_base_height(
        adapter,
        side,
        _horizontal_base_edge(side, STACK_HEIGHT),
        GREEN_TOP + DECK_RISE,
        (0.0425, 0.099),
        "overall deck height",
    )
    set_reference_dimension(
        adapter,
        overall_height.GetAnnotation(),
        label="derived overall deck height",
    )
    overall_height.SetPrecision3(DRAWING_REFERENCE_PRECISION, -1, -1, -1)
    if int(overall_height.GetPrimaryPrecision2()) != DRAWING_REFERENCE_PRECISION:
        raise RuntimeError("base overall reference precision did not persist")

    # The plan and front view project from each other at the sheet's scale,
    # so neither carries a label (rule 9); only the 1:6 pictorial does.
    add_note(adapter, "ISOMETRIC VIEW SCALE 1:6", 0.3183, 0.145)
    _attached_note(adapter, top, _serial_edge(top), SERIAL_NOTE, SERIAL_NOTE_XY)
    _add_serial_location(adapter, top)
    deck_control = surface_finish_by_key(PART_SURFACE_FINISHES, "deck")
    deck_face = resolve_faces(
        _early_bound(top.ReferencedDocument, "IModelDoc2"),
        {"deck": deck_control.face},
    )["deck"]
    deck_box = tuple(float(value) for value in deck_face.GetBox())
    if len(deck_box) != 6:
        raise RuntimeError("qualified deck face has no native bounding box")
    deck_point = tuple(float(value) for value in (deck_face.GetClosestPointOn(
        deck_box[0] + DECK_FINISH_FACE_INSET_M,
        (deck_box[1] + deck_box[4]) / 2.0,
        (deck_box[2] + deck_box[5]) / 2.0,
    ) or ()))
    if len(deck_point) != 5 or abs(deck_point[1] - STACK_HEIGHT / 1000.0) > 1e-7:
        raise RuntimeError(f"native deck leader point is not on the deck plane: {deck_point!r}")
    deck_finish = add_surface_finish(
        adapter, top,
        symbol_xy=DECK_FINISH_XY,
        control=deck_control,
        label="deck seat finish",
        char_height=0.0025,
        entity_type="FACE",
        entity=deck_face,
        leader_attach_xy=model_point_in_view(
            adapter, top, deck_point[:3], label="qualified deck face finish anchor",
        ),
    )
    underside_finish = add_surface_finish(
        adapter, side,
        symbol_xy=(0.040, 0.052),
        control=surface_finish_by_key(PART_SURFACE_FINISHES, "underside"),
        label="underside seat finish",
        char_height=0.0025,
        entity=_horizontal_base_edge(side, 0.0),
        leader_attach_xy=model_point_in_view(
            adapter, side, (-BOTTOM_LENGTH / 4000.0, 0.0, 0.0),
            label="underside finish edge",
        ),
    )
    for label, symbol in (
        ("deck", deck_finish),
        ("underside", underside_finish),
    ):
        annotation = _early_bound(symbol.GetAnnotation(), "IAnnotation")
        annotation.BentLeaderLength = 0.035
        if abs(float(annotation.BentLeaderLength) - 0.035) > 1e-7:
            raise RuntimeError(f"{label} finish leader did not clear its roughness text")

    if not ddoc.ActivateSheet(SHEET_NAMES[1]):
        raise RuntimeError("failed to activate harmonic-base holes sheet")
    hole_top = place_view(
        adapter, str(SOURCE), "*Top", *HOLE_TOP_CENTER, scale=SHEET_SCALE
    )
    section_line_x = _plan_xy(COLUMN_X, 0.0, center=HOLE_TOP_CENTER)[0]
    # Pinned at its own 1:4 so the native caption carries no scale compartment
    # (see SECTION_LABEL_SCALE_TEXT): a sheet scale drifted off 1:4 would add one.
    _set_active_sheet_scale(adapter, SHEET_SCALE)
    section = create_section_view(
        adapter,
        hole_top,
        line_start=(section_line_x, HOLE_TOP_CENTER[1] - 0.040),
        line_end=(section_line_x, HOLE_TOP_CENTER[1] + 0.040),
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=SHEET_SCALE,
        label="base column-socket section",
    )
    _require_section_caption_scale(adapter, section, label="section A-A", scaled=False)
    # drawing-guidelines.md rule 12 (hole and slot callouts say what to do) again: the hole table plus the spotface depth
    # define every hole on this sheet, and section A-A shows the socket, its
    # depth and the cross tap through it in SOLID lines, so no view here needs
    # dashed edges -- plan and section are both hidden-lines-removed, as is
    # sheet 3's front cross-tap elevation. Every pick below therefore runs
    # against the same visible-entity set the sheet exports.
    for view in (hole_top, section):
        set_hidden_lines_removed(adapter, view)

    section_dimensions = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="section A-A",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    set_dimension_callouts(adapter, section_dimensions, SECTION_CALLOUTS)
    set_dimension_callouts(
        adapter, section_dimensions, SECTION_ABOVE_CALLOUTS, location="above"
    )
    # No root-radius callout: a 0.5 mm internal root at the pad-to-flange
    # junction is not measurable with hobby-shop kit, so the model keeps its
    # fillet and the deck cutter's own corner radius defines it (2026-09
    # review over-specification item).
    _require_single_center_marks(
        adapter, hole_top, HOLE_TOP_CENTER_MARKS, label="base hole pattern"
    )

    table_origin = create_view_theoretical_datum(
        adapter,
        hole_top,
        point_xy=(-BOTTOM_LENGTH / 2000.0, -BOTTOM_REAR_Z / 1000.0),
        label="harmonic-base finished-corner table origin",
    )
    rim_entities, table_x_axis, table_y_axis = _visible_hole_table_entities(
        adapter,
        hole_top,
        (
            *TABLE_HOLES,
            TRANSFER_BLOCK_HOLES[1],
            TRANSFER_SPRING_HOLE,
            TRANSFER_PEDESTAL_HOLES[0],
            TRANSFER_NAMEPLATE_LEADER_HOLE,
            *REFERENCE_TABLE_HOLES,
        ),
    )
    hole_entities = rim_entities[: len(TABLE_HOLES)]
    reference_entities = rim_entities[len(rim_entities) - len(REFERENCE_TABLE_HOLES) :]
    (
        transfer_block_rim,
        transfer_spring_rim,
        transfer_pedestal_rim,
        transfer_nameplate_rim,
    ) = rim_entities[len(TABLE_HOLES) : len(rim_entities) - len(REFERENCE_TABLE_HOLES)]
    hole_table = insert_hole_table(
        adapter,
        hole_top,
        datum_xy=_TABLE_ORIGIN_XY,
        datum_point=table_origin,
        hole_points=tuple(
            _hole_rim(x, z, diameter) for x, z, diameter in TABLE_HOLES
        ),
        datum_axes=(table_x_axis, table_y_axis),
        hole_entities=hole_entities,
        expected_locations_mm=tuple(
            (x + BOTTOM_LENGTH / 2.0, BOTTOM_WIDTH / 2.0 - z)
            for x, z, _diameter in TABLE_HOLES
        ),
        anchor_xy=HOLE_TABLE_ANCHOR,
        basic_locations=False,
        label="harmonic-base mounting",
        unit=UNIT,
        location_places=3,
        combine_same_size=True,
    )
    if int(hole_table.RowCount) != len(TABLE_HOLES) + 1:
        raise RuntimeError("combining base hole sizes changed individual table rows")
    size_merges = merged_rows(hole_table, 3)
    table_flag = _annotate_hole_table_rows(hole_table)
    for row in range(int(hole_table.RowCount)):
        hole_table.SetRowHeight(row, 0.007, 0)
    table_height = sum(
        float(hole_table.GetRowHeight(row)) for row in range(int(hole_table.RowCount))
    )
    if table_height > HOLE_TABLE_ANCHOR[1] - 0.025:
        raise RuntimeError(
            f"base hole table exceeds the inner border: {table_height} m"
        )
    if HOLE_TABLE_ANCHOR[1] - table_height < REFERENCE_TABLE_ANCHOR[1] + 0.003:
        raise RuntimeError(
            f"base hole table ({table_height} m) leaves less than 3 mm above the R table"
        )
    drawing_model.EditRebuild3()
    _spread_hole_tags(hole_top, hole_table)
    _check_hole_table_notes(hole_table, *table_flag)
    # The NOTE column goes in after SIZE; the A1-A4 and C1-C5 SIZE merges
    # must survive it and the rebuild (rule 10: one size per tag group).
    if merged_rows(hole_table, 3) != size_merges:
        raise RuntimeError(
            f"base hole-table SIZE merges changed under the NOTE column: "
            f"{sorted(size_merges)!r} -> {sorted(merged_rows(hole_table, 3))!r}"
        )
    station_rows = _hole_table_station_rows(hole_table)
    pivot_tag = station_rows[PIVOT_SCREW_XZ].tag
    add_note(adapter, pivot_seat_step(pivot_tag), *PIVOT_SEAT_NOTE_XY)
    socket_tags = sorted(station_rows[station].tag for station in COLUMN_SOCKET_XZ)
    add_note(adapter, socket_note(socket_tags), *SOCKET_NOTE_XY)
    _insert_reference_table(
        adapter,
        hole_top,
        reference_entities,
        datum_point=table_origin,
        datum_axes=(table_x_axis, table_y_axis),
    )
    drawing_model.EditRebuild3()
    # The transferred seats: each group is its own native Hole Wizard
    # feature, so one associative callout per group carries its size and
    # count -- 4X for the block seats, 2X for the pedestal seats, and the lone
    # spring-foot seat (U34c moved the pedestals off its #4-40 feature, so it
    # no longer needs a note pointing at a table row). The block and pedestal
    # callouts share the clear band above the plan, the pedestal one left of
    # the block one so their leaders fan apart onto the rear seats. The
    # spring callout keeps the band between the plan's bottom edge and the
    # cross-screw callout, left of the section-A arrow (render r4 had it
    # colliding with the 4X cross-screw callout). The 4X nameplate callout
    # (#628) takes the same band right of the block one.
    block_callout = add_native_hole_callout(
        adapter,
        hole_top,
        edge=transfer_block_rim,
        callout_xy=BLOCK_CALLOUT_XY,
        label="pinion-block transfer seats",
        process=TRANSFER_BLOCK_CALLOUT,
    )
    pedestal_callout = add_native_hole_callout(
        adapter,
        hole_top,
        edge=transfer_pedestal_rim,
        callout_xy=PEDESTAL_CALLOUT_XY,
        label="arbor-pedestal transfer seats",
        process=TRANSFER_PEDESTAL_CALLOUT,
    )
    spring_callout = add_native_hole_callout(
        adapter,
        hole_top,
        edge=transfer_spring_rim,
        callout_xy=SPRING_CALLOUT_XY,
        label="pinion-spring transfer seat",
        process=TRANSFER_SPRING_CALLOUT,
    )
    nameplate_callout = add_native_hole_callout(
        adapter,
        hole_top,
        edge=transfer_nameplate_rim,
        callout_xy=NAMEPLATE_CALLOUT_XY,
        label="nameplate transfer seats",
        process=TRANSFER_NAMEPLATE_CALLOUT,
    )
    for label, display in (
        ("pinion-block transfer seats", block_callout),
        ("arbor-pedestal transfer seats", pedestal_callout),
        ("pinion-spring transfer seat", spring_callout),
        ("nameplate transfer seats", nameplate_callout),
    ):
        _omit_base_callout_thread_class(display, label=label)
    # The four sockets locate the frame columns, so their bores carry the seat
    # grade (drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates)) -- the deck symbol stops at the deck plane and the hole
    # table's bore diameters are reference-only match-fit sizes. Section A-A is
    # the one view that draws a controlled bore wall in SOLID lines, so the
    # single sheet symbol lives here and its target names all four tags; the
    # part owns one native control per bore, and add_surface_finish validates
    # this leader against the very face the control qualifies.
    socket_control = surface_finish_by_key(
        PART_SURFACE_FINISHES, socket_bore_finish_key(*SECTION_SOCKET_XZ)
    )
    socket_face = resolve_faces(
        _early_bound(hole_top.ReferencedDocument, "IModelDoc2"),
        {"socket": socket_control.face},
    )["socket"]
    socket_point = tuple(
        float(value)
        for value in (
            socket_face.GetClosestPointOn(
                *(station / 1000.0 for station in SOCKET_LEADER_POINT_MM)
            )
            or ()
        )
    )
    if len(socket_point) != 5:
        raise RuntimeError(
            f"socket bore face returned no closest point: {socket_point!r}"
        )
    bore_radius = math.hypot(
        socket_point[0] - COLUMN_X / 1000.0,
        socket_point[2] - SECTION_SOCKET_XZ[1] / 1000.0,
    )
    if abs(bore_radius - COLUMN_SOCKET_DIAMETER / 2000.0) > 1e-7:
        raise RuntimeError(
            f"native socket leader point is not on the bore wall: {socket_point!r}"
        )
    socket_finish = add_surface_finish(
        adapter, section,
        symbol_xy=SOCKET_FINISH_SYMBOL_XY,
        control=socket_control,
        label="column socket bore finish",
        char_height=0.0025,
        entity_type="FACE",
        entity=socket_face,
        leader_attach_xy=model_point_in_view(
            adapter, section, socket_point[:3],
            label="qualified socket bore finish anchor",
        ),
    )
    socket_annotation = _early_bound(socket_finish.GetAnnotation(), "IAnnotation")
    socket_annotation.BentLeaderLength = SOCKET_FINISH_SHOULDER
    if abs(float(socket_annotation.BentLeaderLength) - SOCKET_FINISH_SHOULDER) > 1e-7:
        raise RuntimeError("socket bore finish leader shoulder did not persist")
    add_note(adapter, "TOP VIEW", *HOLES_TOP_LABEL_XY)
    # Two nested outlines (flange, pad side) sit 1.6 mm apart at the table
    # origin, so the corner is named instead of left to
    # be inferred from A1-A4 symmetry. The note reads from the open field left
    # of the plan view: against the corner itself it ran into the E1/F3 hole
    # tags and the table's own X0/Y0 axis labels (2026-09 review clarity item).
    # That field is only 60 mm wide -- the hole table ends at x 0.163 and the
    # X0/Y0 arrows start at x 0.207 -- so the note is reflowed to three short
    # lines and sits BESIDE the arrows it explains, clear of the table border
    # and of the spotface callout below it.
    add_note(
        adapter, "ORIGIN: FLANGE\nOUTER SHARP\nCORNER (X0 Y0)", *HOLE_ORIGIN_NOTE_XY,
    )
    section_threads = import_cosmetic_threads(adapter, section)
    if section_threads[1] == 0:
        raise RuntimeError("section A-A has no native cosmetic-thread instances")
    _telemetry.info(f"section A-A native cosmetic threads: seeds/instances={section_threads!r}")

    # Sheet 3, the underside: the pocket in plan from below, and section B-B
    # through it for the heights. drawing-guidelines.md rule 9 (show internal shape in solid lines): both views hidden-lines-removed --
    # the pocket opens downward, so every rib, boss and fillet the bottom view
    # dimensions is a visible edge, and the section draws its cut solid.
    if not ddoc.ActivateSheet(SHEET_NAMES[2]):
        raise RuntimeError("failed to activate harmonic-base underside sheet")
    bottom = place_view(
        adapter, str(SOURCE), "*Bottom", *BOTTOM_CENTER, scale=SHEET_SCALE
    )
    _require_bottom_view_mapping(adapter, bottom)
    cut_line_x = _bottom_xy(UNDERSIDE_CUT_X, 0.0)[0]
    _set_active_sheet_scale(adapter, SHEET_SCALE)
    underside_section = create_section_view(
        adapter,
        bottom,
        line_start=(cut_line_x, UNDERSIDE_CUT_START_Y),
        line_end=(cut_line_x, UNDERSIDE_CUT_END_Y),
        view_xy=UNDERSIDE_SECTION_CENTER,
        section_label="B",
        scale=UNDERSIDE_SECTION_SCALE,
        label="base underside section",
    )
    _require_section_caption_scale(
        adapter, underside_section, label="section B-B", scaled=True
    )
    _turn_underside_section_clockwise(adapter, underside_section)
    for view in (bottom, underside_section):
        set_hidden_lines_removed(adapter, view)
    # PocketX/PocketY are owned by the blanked PlanReference sketch, so this
    # view takes the hidden-owner curate too.
    bottom_dimensions = curate_hidden_owner_dimensions(
        adapter,
        bottom,
        keep=UNDERSIDE_BOTTOM_KEEP,
        view_label="underside bottom",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    section_text_xy = model_points_in_view(
        adapter,
        underside_section,
        [
            (UNDERSIDE_CUT_X / 1000.0, y / 1000.0, z / 1000.0)
            for y, z in UNDERSIDE_SECTION_TEXT_MM.values()
        ],
        label="section B-B dimension texts",
        names=tuple(UNDERSIDE_SECTION_TEXT_MM),
    )
    underside_section_dimensions = curate_view_dimensions(
        adapter,
        underside_section,
        keep=dict(zip(UNDERSIDE_SECTION_TEXT_MM, section_text_xy, strict=True)),
        view_label="section B-B",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    set_dimension_callouts(adapter, bottom_dimensions, UNDERSIDE_BOTTOM_CALLOUTS)
    _set_dimension_affixes(adapter, underside_section_dimensions, UNDERSIDE_SECTION_AFFIXES)
    add_note(adapter, "BOTTOM VIEW", *UNDERSIDE_BOTTOM_NOTE_XY)
    add_note(adapter, UNDERSIDE_FACED_NOTE, *UNDERSIDE_FACED_NOTE_XY)

    # Sheet 4 defines retained lug/rib locations, never the removed interior
    # islands. The model owns the locations, prefixes and decimal places.
    if not ddoc.ActivateSheet(SHEET_NAMES[3]):
        raise RuntimeError("failed to activate harmonic-base underside lugs sheet")
    lugs = place_view(adapter, str(SOURCE), "*Bottom", *LUGS_CENTER, scale=LUGS_SCALE)
    _require_bottom_view_mapping(adapter, lugs, _lugs_xy, sheet="sheet 4")
    set_hidden_lines_removed(adapter, lugs)
    lugs_dimensions = curate_view_dimensions(
        adapter,
        lugs,
        keep=UNDERSIDE_LUGS_KEEP,
        view_label="underside lugs",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    add_note(adapter, LUGS_NOTE, *LUGS_NOTE_XY)

    # Sheet 5, the front cross-tap elevation on its own at 1:2, with its
    # spotface, tap and clearance callouts and its axis-height and X
    # baselines: sheet 2 had no room for them (rule 15, add a sheet), and on
    # sheet 3 under the bottom view it read as a mis-projected view.
    if not ddoc.ActivateSheet(SHEET_NAMES[4]):
        raise RuntimeError("failed to activate harmonic-base cross-tap sheet")
    hole_side = place_view(
        adapter, str(SOURCE), "*Front", *HOLE_SIDE_CENTER, scale=CROSS_TAP_SHEET_SCALE
    )
    set_hidden_lines_removed(adapter, hole_side)
    # CrossTapX/CrossTapFarX are owned by a reference sketch the part saves
    # blanked, so this view takes the hidden-owner curate.
    hole_side_dimensions = curate_hidden_owner_dimensions(
        adapter,
        hole_side,
        keep=HOLE_SIDE_KEEP,
        view_label="holes front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    set_dimension_callouts(adapter, hole_side_dimensions, HOLE_SIDE_CALLOUTS)
    _set_dimension_affixes(adapter, hole_side_dimensions, HOLE_SIDE_AFFIXES)
    tap_callout = add_native_hole_callout(
        adapter,
        hole_side,
        edge=_cross_tap_edge(hole_side),
        callout_xy=CROSS_TAP_CALLOUT_XY,
        label="base column-retention taps",
        process=CROSS_TAP_PROCESS,
    )
    _set_cross_tap_callout_text(tap_callout)
    # The drill size prints .XXX and both depths .XX, the MIN drill depth
    # included (per-variable, see set_hole_callout_precision).
    set_hole_callout_precision(
        tap_callout, CROSS_TAP_CALLOUT_PRECISION, label="base cross-tap drill depth"
    )
    clearance_callout = add_native_hole_callout(
        adapter,
        hole_side,
        edge=_cross_clearance_edge(hole_side),
        callout_xy=CROSS_CLEARANCE_CALLOUT_XY,
        label="base cross near-wall clearances",
    )
    set_hole_callout_precision(
        clearance_callout,
        CROSS_CLEARANCE_PRECISION,
        label="base cross near-wall clearance diameter",
    )
    _set_cross_clearance_callout_text(clearance_callout)
    _omit_base_callout_thread_class(tap_callout, label="base column-retention taps")
    _check_cross_tap_callout(tap_callout)
    # The point-only HeightReference dimensions this actual cross-screw centre
    # from the same faced underside as GreenTopHeight. The spec-owned caption
    # names that seating face; no flange-to-deck chain controls either height.
    # Keep the axis-height text below its extension-line band.
    _require_single_center_marks(
        adapter, hole_side, HOLE_SIDE_CENTER_MARKS, label="base cross-screw entries"
    )
    # Under the two cross-tap baselines' outer row, clear of the 16.756 text.
    add_note(adapter, CROSS_TAP_VIEW_LABEL, *HOLE_SIDE_LABEL_XY)

    _weldment_sheet(adapter, ddoc)

    # drawing-simplicity-policy.md `How the repository implements the guidelines`'s proof obligation, now that no sheet code writes places:
    # every imported dimension must still print what its PART authored. A
    # silent fallback to the drawing document's two places would ask the shop
    # for a band nobody specified, and nothing else on the sheet would look
    # wrong. The keeps partition this map, so a missing name fails too.
    assert_imported_precision(
        adapter,
        [
            *top_dimensions,
            *side_dimensions,
            *section_dimensions,
            *hole_side_dimensions,
            *bottom_dimensions,
            *underside_section_dimensions,
            *lugs_dimensions,
        ],
        SHOWN_PRECISION_BY_NAME,
    )

    hole_sheet_callouts = {
        "MHA-DT-18 block transfer": block_callout,
        "MHA-DT-02 pedestal transfer": pedestal_callout,
        "MHA-DT-24 spring transfer": spring_callout,
        "MHA-FR-04 nameplate transfer": nameplate_callout,
    }
    cross_tap_sheet_callouts = {
        "MHA-FR-VN-53 cross-tap": tap_callout,
        "MHA-FR-VN-53 near-wall clearance": clearance_callout,
    }
    if not ddoc.ActivateSheet(SHEET_NAMES[1]):
        raise RuntimeError("failed to activate the holes sheet for the leader sides")
    for label, display in hole_sheet_callouts.items():
        _attach_leader_nearest_hole(adapter, display, label)
    if not ddoc.ActivateSheet(SHEET_NAMES[4]):
        raise RuntimeError("failed to activate the cross-tap sheet for the leader sides")
    for label, display in cross_tap_sheet_callouts.items():
        _attach_leader_nearest_hole(adapter, display, label)
    # Both leaders reach the +X axis, the tap's to its far mouth: drawn
    # diametric, their lines through the shared centre crossed (run
    # 20261106T190540434Z). The clearance's single arrow stops at its near
    # rim instead, outside the tap's far-mouth circle (as on MHA-FR-02).
    set_near_side_diameter(
        _early_bound(clearance_callout, "IDisplayDimension").GetAnnotation(),
        "base cross near-wall clearance callout",
    )
    rebuild_drawing(adapter, label="base cross near-wall clearance near-side leader")
    _log_tapped_hole_notes(adapter, ddoc)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Harmonic Base Manufacturing Drawing",
        scale=SHEET_SCALE,
        sheet_scales={
            **dict.fromkeys(SHEET_NAMES[:3], SHEET_SCALE),
            SHEET_NAMES[3]: LUGS_SCALE,
            SHEET_NAMES[4]: CROSS_TAP_SHEET_SCALE,
            SHEET_NAMES[5]: SHEET_SCALE,
        },
        redundant_note_substrings=FINAL_SHEET_REMOVED_NOTES,
        expected_redundant_notes=TAPPED_HOLE_NOTES,
        layout=SPEC.layout,
        expected_sheet_names=SHEET_NAMES,
        sheet_layouts={name: SPEC.layout for name in SHEET_NAMES},
        # The export prints the table the last rebuild leaves.
        settled_checks=(lambda: _check_hole_table_notes(hole_table, *table_flag),),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

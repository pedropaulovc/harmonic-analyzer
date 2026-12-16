r"""Create the curated machinist drawing for the rocker-arm support.

The SLDPRT remains authoritative.  This recipe supplies only the support's
views, dimension layout, hole table, and make-critical annotations;
sheet/template and export behavior lives in ``_drawing_common``.
Dimension import and curation live in ``_drawing_dimension_import``.

The support is a painted 1018-bar frame with a trapezoidal wall, two opposed
pockets leaving a .50 central web, a through cavity, a chamfered window rim,
four 5/16 clearance holes through its mounting foot, and the rocker brackets'
two #8-32 seats in its top face, transferred from the set brackets at
assembly. The sheet runs 1:2 in decimal inch, with each view's scale pinned explicitly.

Run with SolidWorks open::

    uv run python cad\scripts\draw_fr_rocker_arm_support.py fr-rocker-arm-support
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    place_view,
    remove_notes_matching,
    view_name,
    visible_component_entities,
)

from _check import check
from _com import _early_bound
import _config
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_dimension_import import import_cosmetic_threads
from _drawing_dimensions import (
    assert_imported_precision,
    offset_dimension_text,
    set_dimension_callouts,
    set_dimension_precision,
    set_reference_dimension,
)
from _drawing_edge_dimensions import add_edge_dimension
from _drawing_finish import add_surface_finish
from _drawing_hidden_sketches import (
    curate_view_dimensions as curate_hidden_owner_dimensions,
    part_sketches_shown,
)
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_leader_notes import add_leader_note
from _drawing_projection import model_point_in_view
from _part_properties import part_drawing_unit
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_tables import (
    create_view_theoretical_datum,
    drop_hole_table_leading_zeros,
    insert_hole_table,
)
from _drawing_view_display import set_hidden_lines_removed
from _gtol_cylinder import CylinderFace
from _gtol_face_resolve import resolve_faces
from _hole_spec import blind_cut_dia_mm
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from _feature_requirements import part_metadata, requirement
from _gtol_planar import PlanarFace
from _printed_limits import drilled_limits, limits
from _printed_tolerance import inside_corner_radius_mm
from build_fr_rocker_arm_support import (
    BIG_X,
    BIG_Y,
    BOSS_DEPTH,
    CAV_X,
    CAV_Y,
    CAVITY_END_STATION,
    CAVITY_TOP_STATION,
    CHAMFER,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    END_LOCATION_PLACES,
    FILLET_R,
    HALF_Y,
    HEIGHT_LOCATION_PLACES,
    HOLD_DOWN_LOCAL_HALF_X,
    HOLD_DOWN_LOCAL_HALF_Z,
    HOLE_DIA,
    HOLES,
    NARROW,
    POCKET_BOTTOM_STATION,
    POCKET_END_STATION,
    POCKET_FILLET_R,
    RECESS_SIZE_PLACES,
    RIM_CHAMFER_PLACES,
    SEAT_STATION_PLACES,
    SECTION_LOCATION_PLACES,
    WEB,
    WEB_FACE_STATION,
    WIDE,
)
from fr_rocker_arm_support_drawing_spec import SURFACE_FINISHES
from fr_rocker_arm_support_spec import UNIT
from rocker_bracket_seat_layout import (
    SEAT_DRILL_DEPTH,
    SEAT_LOCAL_X,
    SEAT_SPEC,
    SEAT_THREAD_DEPTH,
    TOP_FLAT_EDGE_FROM_WEB,
    TOP_FLAT_PLACES,
    WEB_PLACES,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["fr_rocker_arm_support"]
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

SHEET_SCALE = (1.0, 2.0)

# Sheet layout (meters). A 192.0 mm casting with four views needs a 1:2 ASME B
# sheet. Section A-A replaces the side view, exposing the opposed pocket floors
# and web; the clearance-hole setup stays aligned below the front. The front
# shifts left of the section, and the bottom view drops to open an exterior
# annotation lane below the front without breaking the projected group.
VIEW_SCALE = SHEET_SCALE[0] / SHEET_SCALE[1]
FRONT_CENTER = (0.105, 0.185)
RIGHT_CENTER = (0.205, 0.185)
BOTTOM_CENTER = (0.105, 0.075)
ISO_CENTER = (0.350, 0.201)

# Per-view survivors of the marked-dimension import: parametric name -> sheet
# position (meters). Every front-view callout is outside the part silhouette:
# overall size above, nested pocket and cavity lengths below, their heights
# beside the view (the cavity's left, the pocket's right), radii beside
# their corners.
FRONT_KEEP = {
    "Depth": (0.105, 0.258),
    # Leader shelf sits between the pocket's bottom wall, the PocketBottomStation
    # extension line, and the CavHeight extension line above it, high enough
    # that the leader passes over the station's upper arrow (r3 render: from
    # 0.1515 it crossed the arrow's tail).
    "PocketRadius": (0.035, 0.157),
    # CornerFillet's dimension attaches to the cavity's top-right corner, so
    # place text up-right on the arc's bisector so the leader lands on the arc.
    "CavityRadius": (0.1625, 0.240),
    # Stacked lengths print text above their dimension lines; leave a full
    # band between WinWidth and CavWidth.
    "WinWidth": (0.105, 0.110),
    "CavWidth": (0.105, 0.128),
    # The heights. The cavity's runs down its -X side, chained under
    # CavityTopStation on the same line left of the view; the pocket's runs
    # down its +X side, its BOTH SIDES text in the lane between the front
    # view and the section.
    "CavHeight": (0.0505, 0.185),
    "WinHeight": (0.170, 0.190),
    # RimChamfer's size lands on its first edge, the -X end face's foot edge,
    # which the front view sees end-on at its bottom-left outside corner
    # (build_fr_rocker_arm_support.CHAMFER_EDGES). The dimension line sits just
    # outside that corner; text rides an OffsetText leader down-left, into the
    # open band under the pocket's bottom station and above the bottom view.
    "RimChamferSize": (
        FRONT_CENTER[0] - BOSS_DEPTH / 2.0 * VIEW_SCALE / 1000.0 - 0.0025,
        FRONT_CENTER[1] - HALF_Y * VIEW_SCALE / 1000.0 - 0.0025,
    ),
    # Cavity and pocket locations (CavityLocationReference, hidden in part) sit
    # above the left end: .31 inner band and 1.08 outer band off the -X end
    # face, 1.00 CavityTopStation left of the view. .31 BOTH SIDES sits left of
    # 1.00's line and above its outside arrow tail; 1.08's text centres in
    # its band.
    "PocketEndStation": (0.0345, 0.244),
    "CavityEndStation": (0.0639, 0.249),
    "CavityTopStation": (0.0505, 0.2231),
    # Pocket bottom wall up from the mounting face. At 3.2 mm span, SolidWorks
    # places BOTH SIDES text left of the extended dimension line; x=0.046 keeps
    # the block inside the left border while staying clear of the view.
    "PocketBottomStation": (0.046, 0.132),
}
# The cavity corner CornerFillet's dimension attaches to, as sheet signs.
CAVITY_RADIUS_CORNER = (1, 1)
# RimChamfer is one model feature: .06 x 45 on every slant-face edge, both
# end-face foot edges, and pocket/cavity rims. End-face top edges keep the
# title block's edge break to preserve bracket-seat end wall (#1038). The
# governed edge list moves to note 1 (SEE NOTE 1) with its exception on a
# separate line.
CHAMFER_NOTE_NUMBER = 1
CHAMFER_NOTE = (
    f"{CHAMFER_NOTE_NUMBER}. CHAMFER ON ALL OUTSIDE EDGES AND ON THE POCKET AND CAVITY RIMS,\n"
    "    EXCEPT THE TOP EDGES OF BOTH END FACES."
)
# The sheet's one numbered note, for the feature manifest's notes.
DRAWING_NOTES = CHAMFER_NOTE
# Bottom-left, under the bottom view's origin arrows and left of the title
# block: the sheet's one open band (y 15-40 mm).
CHAMFER_NOTE_XY = (0.022, 0.033)
DIMENSION_CALLOUTS = {
    "PocketRadius": "8X",
    "CavityRadius": "4X",
    # One length and one height cover both opposed pockets; the front view
    # shows the near one.
    "WinWidth": "POCKET BOTH SIDES",
    "WinHeight": "BOTH SIDES",
    "CavWidth": "CAVITY THRU",
    "RimChamferSize": f" X 45<MOD-DEG>\nSEE NOTE {CHAMFER_NOTE_NUMBER}",
    # One location covers both opposed pockets, as their size does.
    "PocketEndStation": "BOTH SIDES",
    "PocketBottomStation": "BOTH SIDES",
    # One flat edge prints for both (the section is symmetric about the web).
    # A location carries its value and nothing else (rule 7): the reason it
    # keeps the transferred seats clear of the web (owner Q13d,
    # rocker_bracket_seat_layout's stack) is design rationale, not printed.
    "TopFlatPlusZStation": "BOTH SIDES",
}
# The sheet's own places. RimChamferSize's, the seat REF stations', the
# locations', and the cavity's and pockets' lengths and heights are the
# part's (build_fr_rocker_arm_support.DRAWING_PRECISION): read back
# (PART_PRECISION), never set here.
# Decimal inch: every size .XX (the 7.56 length's half locates the cavity
# and the pockets at .XX).
DIMENSION_PRECISION = {
    "Depth": 2,
    "PocketRadius": 2,
    "CavityRadius": 2,
    "WallHeight": 2,
    "FootSpan": 2,
    # A held thickness, .50 at the routine ±.01: the seats' thread-wall
    # stack reads the same places (rocker_bracket_seat_layout).
    "WebThickness": WEB_PLACES,
    "FootThickness": 2,
}


def imported_precision(kept: Any) -> dict[str, int]:
    """Precision for the imported model dimensions one curate pass keeps. The
    sheet-made ones (web, foot) set their own when they are created, after the
    import; set_dimension_precision fails on a name it cannot find, which
    is how the #743 rail's RailDepth entry broke r743-rocker-fix."""
    return {
        name: digits for name, digits in DIMENSION_PRECISION.items() if name in kept
    }


# The part-authored places by dimension name (each name is unique on the part).
PART_PRECISION = {
    name: digits
    for dimensions in DRAWING_PRECISION.values()
    for name, digits in dimensions.items()
}


def _assert_part_precision(adapter: Any, annotations: list[Any], kept: Any) -> None:
    """Read back the places the part build authored for the dimensions one
    curate pass ``kept`` (drawing-simplicity-policy.md): the sheet never
    rewrites them, and an import that lost them fails here instead of
    printing the sheet default."""
    assert_imported_precision(
        adapter,
        annotations,
        {name: digits for name, digits in PART_PRECISION.items() if name in kept},
    )


# Bracket seats print as one native Hole Wizard callout so count, thread, and
# depths track BracketSeats automatically; trailing newline puts native size
# on its own row.
SEAT_CALLOUT_PROCESS = (
    f"TRANSFER FROM {_config.parts('ch-pivot-bracket')['number']}\nAT ASSEMBLY;\n"
)
# The tap drill prints .XXX (.136); both depths .XX (.46 thread, .59 drill).
SEAT_CALLOUT_PRECISION = {
    "hw-tapdrldia": 3,
    "hw-tapdrldepth": 2,
    "hw-threaddepth": 2,
}
SEAT_CALLOUT_X_MM = max(SEAT_LOCAL_X)
# VIEW B (Main's ruling): partial top view of the rail strip showing the
# bracket seats, relocated below Section A-A and right of the bottom view.
# Crop keeps the rail top (half-width NARROW) short of the foot holes seen
# through the cavity; hole table shifts right for the 7.56 length (#1038).
VIEW_B_CENTER = (0.2112, 0.108)
VIEW_B_CROP_HALF_Z_MM = 12.0
FOOT_HOLE_INNER_Z = min(abs(z) for _, z in HOLES) - HOLE_DIA / 2.0
if not NARROW < VIEW_B_CROP_HALF_Z_MM < FOOT_HOLE_INNER_Z:
    raise AssertionError(
        f"VIEW B fence half-width {VIEW_B_CROP_HALF_Z_MM} must keep the rail top "
        f"({NARROW}) and clear the foot holes ({FOOT_HOLE_INNER_Z:.2f})"
    )
VIEW_B_CAPTION = "VIEW B"
VIEW_B_CAPTION_XY = (
    VIEW_B_CENTER[0] - BOSS_DEPTH / 2.0 * VIEW_SCALE / 1000.0,
    VIEW_B_CENTER[1] - VIEW_B_CROP_HALF_Z_MM * VIEW_SCALE / 1000.0 - 0.004,
)
SEAT_CALLOUT_XY = (0.300, 0.081)
# The seats' REF stations (SeatStationReference, blanked in the part): each
# text sits just above VIEW B's fence, outboard of its end face, so its
# dimension line runs from the seat's centre mark out past the end line. The
# east text clears the hole table's left edge; the west one the front view's
# pocket-length extension lines (3.3 mm out: the 6.94 pocket's +X line runs
# 3.9 mm in from the front view's end) and the section label.
VIEW_B_REF_RISE = 0.0055
VIEW_B_REF_OUTBOARD = 0.0033
VIEW_B_KEEP = {
    name: (
        VIEW_B_CENTER[0]
        + sign * (BOSS_DEPTH / 2.0 * VIEW_SCALE / 1000.0 + VIEW_B_REF_OUTBOARD),
        VIEW_B_CENTER[1]
        + VIEW_B_CROP_HALF_Z_MM * VIEW_SCALE / 1000.0
        + VIEW_B_REF_RISE,
    )
    for name, sign in (("SeatEastStation", 1), ("SeatWestStation", -1))
}
# Offset each REF text above its dimension line on a leader so the extension
# and dimension lines do not strike the parentheses.
VIEW_B_REF_TEXT_LIFT = 0.005
VIEW_B_REF_TEXT_XY = {
    name: (x, y + VIEW_B_REF_TEXT_LIFT) for name, (x, y) in VIEW_B_KEEP.items()
}
# The letter matches the section's A (~5 mm) and sits square above its
# tip, clear of the section line (the cone-tip-block pattern). VIEW_B_ARROW
# is (note upper-left, leader tip) in sheet metres.
VIEW_LETTER_HEIGHT = 0.005
VIEW_B_ARROW = (
    (
        FRONT_CENTER[0] - 0.020 - 0.36 * VIEW_LETTER_HEIGHT,
        FRONT_CENTER[1] + HALF_Y * VIEW_SCALE / 1000.0 + 0.013,
    ),
    (FRONT_CENTER[0] - 0.020, FRONT_CENTER[1] + HALF_Y * VIEW_SCALE / 1000.0),
)
# Web thickness text sits right of the section, clear of the slanted wall and
# the 177.8 dimension line at x=0.240.
WEB_TEXT_XY = (RIGHT_CENTER[0] + 0.026, RIGHT_CENTER[1] - 0.0122)
# Foot's 3.2 mm span is too narrow for text between extension lines; place it
# above the foot's top extension line between front view and slanted wall.
FOOT_TEXT_XY = (RIGHT_CENTER[0] - 0.025, RIGHT_CENTER[1] - 0.0365)
# PocketFloorFillet prints no size (title block INSIDE CORNERS governs). One
# top-flat edge prints off its nearer web face (WebLocationReference, owner
# Q13d) with BOTH SIDES outboard of the +Z edge. FootSpan (63.5) sits right
# of WebFaceStation's extension line and high enough to clear SECTION A-A.
RIGHT_KEEP = {
    "WallHeight": (0.256, 0.185),
    "FootSpan": (0.2125, 0.133),
    "TopFlatPlusZStation": (0.2385, 0.2475),
    "WebFaceStation": (0.1958, 0.1375),
}
# The chamfer text on its OffsetText leader (the text centres on its point),
# down-left of the front view's corner: under PocketBottomStation's BOTH
# SIDES, right of the left border, above the bottom view's origin arrows.
RIM_CHAMFER_TEXT_XY = (0.040, 0.110)

# Top-left anchor; the native four-row table grows down and right while
# remaining clear of the isometric and title block.
HOLE_TABLE_ANCHOR = (0.2735, 0.130)
HOLE_TABLE_DATUM_XZ_MM = (-BOSS_DEPTH / 2.0, -WIDE)
# Native hole tags land up-right; shift A3 and A4 to the mirrored left side
# of their holes to clear the pocket's end lines.
RIGHT_END_HOLE_TAGS = ("A3", "A4")
HOLE_TAG_MIRROR_SHIFT = -0.0150
# The LOC cells print .XXX in the sheet's inch: X from the -X end face
# (3.78 -/+ 2.375), Y from the -Z foot edge (1.250 +/- .687). The table
# check converts them back to these millimetres.
EXPECTED_HOLE_TABLE_LOCATIONS_MM = tuple(
    (BOSS_DEPTH / 2.0 + sx * HOLD_DOWN_LOCAL_HALF_X, WIDE + sz * HOLD_DOWN_LOCAL_HALF_Z)
    for sz in (1, -1)
    for sx in (1, -1)
)
# Native SIZE cells are read-only ("Ø .313 THRU ALL"), so rename the column
# header to DRILL to specify the process while keeping size and depth native.
HOLE_TABLE_SIZE_COLUMN = 3
HOLE_TABLE_SIZE_HEADING = "DRILL"
# Foot clearances match MHA-FR-01 hold-down taps (C2-C5, 4.750 x 1.374);
# add a MATE column to the hole table directly.
HOLE_TABLE_MATE_HEADING = "MATE"
HOLE_TABLE_MATE = _config.parts("fr-harmonic-base")["number"]
_INSERT_COLUMN_AFTER = 3  # swTableItemInsertPosition_After
_TABLE_SIZE_CAN_CHANGE = 0  # swTableRowColChange_TableSizeCanChange
HOLE_TABLE_MATE_COLUMN = HOLE_TABLE_SIZE_COLUMN + 1
# Column widths (sheet m). The native widths (19/31/31/63 mm) left no room
# for a fifth column before the right border (x 419 mm); the table text runs
# about 3.0 mm a glyph: "X LOC" 15 mm, "Ø .313 THRU ALL" 45 mm, "MHA-FR-01"
# 27 mm. At the 273.5 mm anchor the table ends at x 413.5 mm.
HOLE_TABLE_COLUMN_WIDTHS = {0: 0.014, 1: 0.022, 2: 0.022, 3: 0.050, 4: 0.032}
_RIGHT_BORDER_X = 0.419
if HOLE_TABLE_ANCHOR[0] + sum(HOLE_TABLE_COLUMN_WIDTHS.values()) > _RIGHT_BORDER_X - 0.005:
    raise AssertionError("rocker-arm-support hole table would reach the right border")
# The native hole table's places: its LOC cells (.XXX stations) and its SIZE
# cells (the 5/16 drill as .313) print the drawing document's decimals.
HOLE_TABLE_PLACES = 3

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, beside the constants of the
# code that prints it, in the part frame (build_fr_rocker_arm_support: origin
# at the body's centre, X along the 7.56 length, +Y up from the foot at
# Y = -HALF_Y to the top face, Z across the wall, the trapezoid WIDE half-wide
# at the foot and NARROW at the top, the web the +/-WEB band about Z = 0). A
# band is the title block's row for the places the sheet prints
# (DIMENSION_PRECISION, the part's DRAWING_PRECISION, the hole table's
# HOLE_TABLE_PLACES) on the printed nominal; the drills take the DRILLED
# HOLES row. Every X location runs off the -X end face and every Y location
# off the foot or the top face, as the front view prints them; the hole
# table's Y LOC (model Z) and the web's 1.00 run off the -Z foot edge, the
# -Z slant face's foot line. Both pockets print once with BOTH SIDES, so one
# feature owns both. The declarations print nothing.
_SELF = "draw_fr_rocker_arm_support"
_BUILD = "build_fr_rocker_arm_support"
_SECTION = "fr_rocker_arm_support_section_spec"
_WEB = "fr_rocker_arm_support_web_spec"
_SEATS = "rocker_bracket_seat_layout"
_FRONT_KEEP = ((_SELF, "FRONT_KEEP"),)
_RIGHT_KEEP = ((_SELF, "RIGHT_KEEP"),)
_P = DIMENSION_PRECISION
_HALF_LENGTH = BOSS_DEPTH / 2.0
_SEAT_FINISH = surface_finish_by_key(SURFACE_FINISHES, "mounting_face")
_FINISHES = ("fr_rocker_arm_support_drawing_spec", "SURFACE_FINISHES")


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    model_sources=(
        "SUPPORT_HALF_MACHINE_Z",
        (_SECTION, "WIDE"),
        (_SECTION, "NARROW"),
        (_SECTION, "HALF_Y"),
        (_BUILD, "BOSS_DEPTH"),
    ),
    precision_sources=(
        (_SELF, "DIMENSION_PRECISION"),
        (_BUILD, "DRAWING_PRECISION"),
        (_SELF, "HOLE_TABLE_PLACES"),
        (_SELF, "SEAT_CALLOUT_PRECISION"),
    ),
)
# The mounting foot's underside on MHA-FR-01: the Ra 125 face (the one face
# the seat grade flags), the height's datum, and the face the hole table's
# drills run up from. The section's .25 foot (FootThickness, sheet-made)
# runs from it to the pockets' bottom wall, the front view's .25 BOTH SIDES.
requirement(
    "foot",
    kind="face",
    faces=(_SEAT_FINISH.face,),
    requirements=("plane", "finish_ra", "thickness"),
    fields={
        "plane": (_plane("y", -HALF_Y), ("__frame__", _FINISHES)),
        "finish_ra": (_SEAT_FINISH.roughness_um, (_FINISHES,)),
        "thickness": (
            limits(POCKET_BOTTOM_STATION, _P["FootThickness"], unit=UNIT),
            (
                (_BUILD, "POCKET_BOTTOM_STATION"),
                "UNIT",
                (_SELF, "DIMENSION_PRECISION"),
                (_SELF, "FOOT_TEXT_XY"),
            ),
        ),
        "thickness_nominal": (
            POCKET_BOTTOM_STATION,
            ((_BUILD, "POCKET_BOTTOM_STATION"),),
        ),
        "thickness_from": ("pockets", ((_SELF, "FOOT_TEXT_XY"),)),
        "thickness_axis": ("y", ((_SELF, "FOOT_TEXT_XY"),)),
    },
    precision={"thickness": _P["FootThickness"]},
)
# The top face the MHA-CH-08 brackets stand on (masked under the enamel):
# the 7.00 height off the foot (RIGHT_KEEP "WallHeight").
requirement(
    "top_face",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), HALF_Y),),
    requirements=("height",),
    fields={
        "plane": (_plane("y", HALF_Y), ((_SECTION, "HALF_Y"),)),
        "height": (
            limits(2.0 * HALF_Y, _P["WallHeight"], unit=UNIT),
            ((_SECTION, "HALF_Y"), "UNIT", *_RIGHT_KEEP),
        ),
        "height_nominal": (2.0 * HALF_Y, ((_SECTION, "HALF_Y"),)),
        "height_from": ("foot", _RIGHT_KEEP),
    },
    precision={"height": _P["WallHeight"]},
)
# The two end faces: the -X one is the X origin of every front-view location
# and of the hole table; the +X one closes the 7.56 length (FRONT_KEEP
# "Depth").
requirement(
    "west_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), _HALF_LENGTH),),
    requirements=("plane",),
    fields={"plane": (_plane("x", -_HALF_LENGTH), ("SUPPORT_HALF_MACHINE_Z",))},
)
requirement(
    "east_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), _HALF_LENGTH),),
    requirements=("length",),
    fields={
        "plane": (_plane("x", _HALF_LENGTH), ("SUPPORT_HALF_MACHINE_Z",)),
        "length": (
            limits(BOSS_DEPTH, _P["Depth"], unit=UNIT),
            ((_BUILD, "BOSS_DEPTH"), "UNIT", *_FRONT_KEEP),
        ),
        "length_nominal": (BOSS_DEPTH, ((_BUILD, "BOSS_DEPTH"),)),
        "length_from": ("west_end", _FRONT_KEEP),
    },
    precision={"length": _P["Depth"]},
)
# The two slant faces of the trapezoidal wall, each a plane through the foot
# edge WIDE off the centre plane and the top-flat edge NARROW off it, run the
# whole length. Each is located at its foot line (the section's 2.50 foot,
# RIGHT_KEEP "FootSpan", across the two), and each top-flat edge sits .08
# off its nearer web face (RIGHT_KEEP "TopFlatPlusZStation", BOTH SIDES): a
# station from an edge, so it binds by its band. ``corners`` are the face's
# four model corners before the rim chamfer: the box a slant face bounds.
_SLANT_RUN = WIDE - NARROW
_SLANT_RISE = 2.0 * HALF_Y
_SLANT_LENGTH = math.hypot(_SLANT_RUN, _SLANT_RISE)
_SLANT_OFFSET = (_SLANT_RISE * WIDE - _SLANT_RUN * HALF_Y) / _SLANT_LENGTH
_SLANT_SOURCES = ((_SECTION, "WIDE"), (_SECTION, "NARROW"), (_SECTION, "HALF_Y"))
_TOP_FLAT = (
    limits(TOP_FLAT_EDGE_FROM_WEB, TOP_FLAT_PLACES, unit=UNIT),
    (
        (_SEATS, "TOP_FLAT_EDGE_FROM_WEB"),
        (_SEATS, "TOP_FLAT_PLACES"),
        "UNIT",
        (_BUILD, "TOP_FLAT_STATIONS"),
        *_RIGHT_KEEP,
    ),
)


def _slant_fields(sign: float) -> dict[str, tuple[Any, tuple[Any, ...]]]:
    """The slant face on the ``sign`` side of the web: its outward normal,
    its foot line, its corners and its top-flat edge's station."""
    web_face = "web_plus_z" if sign > 0 else "web_minus_z"
    return {
        "normal": (
            [0.0, _SLANT_RUN / _SLANT_LENGTH, sign * _SLANT_RISE / _SLANT_LENGTH],
            _SLANT_SOURCES,
        ),
        "at": ([0.0, -HALF_Y, sign * WIDE], _SLANT_SOURCES),
        "corners": (
            [
                [x, y, sign * half]
                for x in (-_HALF_LENGTH, _HALF_LENGTH)
                for y, half in ((-HALF_Y, WIDE), (HALF_Y, NARROW))
            ],
            (*_SLANT_SOURCES, "SUPPORT_HALF_MACHINE_Z"),
        ),
        "foot_half_width_nominal": (WIDE, ((_SECTION, "WIDE"),)),
        "top_half_width_nominal": (NARROW, ((_SECTION, "NARROW"),)),
        "top_flat_station": _TOP_FLAT,
        "top_flat_station_nominal": (
            TOP_FLAT_EDGE_FROM_WEB,
            ((_SEATS, "TOP_FLAT_EDGE_FROM_WEB"),),
        ),
        "top_flat_station_web_face": (web_face, ((_BUILD, "TOP_FLAT_STATIONS"),)),
        "callout": (
            DIMENSION_CALLOUTS["TopFlatPlusZStation"],
            ((_SELF, "DIMENSION_CALLOUTS"),),
        ),
    }


requirement(
    "slant_minus_z",
    kind="tapered_side",
    faces=(PlanarFace((0.0, _SLANT_RUN, -_SLANT_RISE), _SLANT_OFFSET),),
    requirements=("top_flat_station",),
    fields=_slant_fields(-1.0),
    precision={"top_flat_station": TOP_FLAT_PLACES},
)
requirement(
    "slant_plus_z",
    kind="tapered_side",
    faces=(PlanarFace((0.0, _SLANT_RUN, _SLANT_RISE), _SLANT_OFFSET),),
    requirements=("width", "top_flat_station"),
    fields={
        **_slant_fields(1.0),
        "width": (
            limits(2.0 * WIDE, _P["FootSpan"], unit=UNIT),
            ((_SECTION, "WIDE"), "UNIT", *_RIGHT_KEEP),
        ),
        "width_nominal": (2.0 * WIDE, ((_SECTION, "WIDE"),)),
        "width_from": ("slant_minus_z", _RIGHT_KEEP),
        "width_axis": ("z", _RIGHT_KEEP),
    },
    precision={"width": _P["FootSpan"], "top_flat_station": TOP_FLAT_PLACES},
)
# The web's two faces, each pocket's floor: the -Z one 1.00 off the -Z foot
# edge (RIGHT_KEEP "WebFaceStation"), the +Z one closing the .50 web
# (WebThickness, sheet-made between the two cut floors). Inside faces, so a
# floor kind: a ``face`` kind bounds the part's envelope.
requirement(
    "web_minus_z",
    kind="pocket_floor",
    faces=(PlanarFace((0.0, 0.0, -1.0), WEB),),
    requirements=("station",),
    fields={
        "plane": (_plane("z", -WEB), ((_WEB, "WEB"),)),
        "station": (
            limits(WEB_FACE_STATION, SECTION_LOCATION_PLACES, unit=UNIT),
            (
                (_BUILD, "WEB_FACE_STATION"),
                (_BUILD, "SECTION_LOCATION_PLACES"),
                "UNIT",
                *_RIGHT_KEEP,
            ),
        ),
        "station_nominal": (WEB_FACE_STATION, ((_BUILD, "WEB_FACE_STATION"),)),
        "station_from": ("slant_minus_z", _RIGHT_KEEP),
        "station_axis": ("z", _RIGHT_KEEP),
    },
    precision={"station": SECTION_LOCATION_PLACES},
)
requirement(
    "web_plus_z",
    kind="pocket_floor",
    faces=(PlanarFace((0.0, 0.0, 1.0), WEB),),
    requirements=("thickness",),
    fields={
        "plane": (_plane("z", WEB), ((_WEB, "WEB"),)),
        "thickness": (
            limits(2.0 * WEB, _P["WebThickness"], unit=UNIT),
            ((_WEB, "WEB"), "UNIT", (_SELF, "WEB_TEXT_XY")),
        ),
        "thickness_nominal": (2.0 * WEB, ((_WEB, "WEB"),)),
        "thickness_from": ("web_minus_z", ((_SELF, "WEB_TEXT_XY"),)),
    },
    precision={"thickness": _P["WebThickness"]},
)
# The two opposed pockets, one 6.94 x 6.50 size BOTH SIDES (FRONT_KEEP
# "WinWidth", "WinHeight"): their walls sit square to the web from its faces
# to the slant faces, the corners R.25 8X ("PocketRadius"); located .31 off
# the -X end face ("PocketEndStation") and .25 up from the foot
# ("PocketBottomStation"), both BOTH SIDES. ``at`` is the +Z pocket's
# -X/-Y floor corner. The floor-to-wall corners print no size: the title
# block's INSIDE CORNERS max governs them.
requirement(
    "pockets",
    kind="pocket",
    faces=(
        PlanarFace((-1.0, 0.0, 0.0), -BIG_X),
        PlanarFace((1.0, 0.0, 0.0), -BIG_X),
        PlanarFace((0.0, -1.0, 0.0), -BIG_Y),
        PlanarFace((0.0, 1.0, 0.0), -BIG_Y),
        CylinderFace(2.0 * POCKET_FILLET_R),
    ),
    requirements=(
        "length",
        "height",
        "corner_radius",
        "end_station",
        "bottom_station",
        "floor_corner_radius_max",
    ),
    fields={
        "at": (
            [-BIG_X, -BIG_Y, WEB],
            ((_SECTION, "BIG_X"), (_SECTION, "BIG_Y"), (_WEB, "WEB")),
        ),
        "length": (
            limits(2.0 * BIG_X, RECESS_SIZE_PLACES, unit=UNIT),
            ((_SECTION, "BIG_X"), (_BUILD, "RECESS_SIZE_PLACES"), "UNIT", *_FRONT_KEEP),
        ),
        "length_nominal": (2.0 * BIG_X, ((_SECTION, "BIG_X"),)),
        "height": (
            limits(2.0 * BIG_Y, RECESS_SIZE_PLACES, unit=UNIT),
            ((_SECTION, "BIG_Y"), (_BUILD, "RECESS_SIZE_PLACES"), "UNIT", *_FRONT_KEEP),
        ),
        "height_nominal": (2.0 * BIG_Y, ((_SECTION, "BIG_Y"),)),
        "corner_radius": (
            limits(POCKET_FILLET_R, _P["PocketRadius"], unit=UNIT),
            ((_BUILD, "POCKET_FILLET_R"), "UNIT", *_FRONT_KEEP),
        ),
        "corner_radius_nominal": (POCKET_FILLET_R, ((_BUILD, "POCKET_FILLET_R"),)),
        "end_station": (
            limits(POCKET_END_STATION, END_LOCATION_PLACES, unit=UNIT),
            (
                (_BUILD, "POCKET_END_STATION"),
                (_BUILD, "END_LOCATION_PLACES"),
                "UNIT",
                *_FRONT_KEEP,
            ),
        ),
        "end_station_nominal": (POCKET_END_STATION, ((_BUILD, "POCKET_END_STATION"),)),
        "end_station_from": ("west_end", _FRONT_KEEP),
        "bottom_station": (
            limits(POCKET_BOTTOM_STATION, HEIGHT_LOCATION_PLACES, unit=UNIT),
            (
                (_BUILD, "POCKET_BOTTOM_STATION"),
                (_BUILD, "HEIGHT_LOCATION_PLACES"),
                "UNIT",
                *_FRONT_KEEP,
            ),
        ),
        "bottom_station_nominal": (
            POCKET_BOTTOM_STATION,
            ((_BUILD, "POCKET_BOTTOM_STATION"),),
        ),
        "bottom_station_from": ("foot", _FRONT_KEEP),
        "floor_corner_radius_max": (
            inside_corner_radius_mm(unit=UNIT),
            (("_printed_tolerance", "inside_corner_radius_mm"), "UNIT"),
        ),
        "floor_face_plus_z": ("web_plus_z", ((_BUILD, "__frame__"),)),
        "floor_face_minus_z": ("web_minus_z", ((_BUILD, "__frame__"),)),
        "both_sides": (True, ((_SELF, "DIMENSION_CALLOUTS"),)),
        "callout": (DIMENSION_CALLOUTS["WinWidth"], ((_SELF, "DIMENSION_CALLOUTS"),)),
        "corner_callout": (
            DIMENSION_CALLOUTS["PocketRadius"],
            ((_SELF, "DIMENSION_CALLOUTS"),),
        ),
    },
    precision={
        "length": RECESS_SIZE_PLACES,
        "height": RECESS_SIZE_PLACES,
        "corner_radius": _P["PocketRadius"],
        "end_station": END_LOCATION_PLACES,
        "bottom_station": HEIGHT_LOCATION_PLACES,
    },
)
# The 5.40 x 5.00 cavity through the web ("CavWidth" CAVITY THRU,
# "CavHeight"), its corners R.50 4X ("CavityRadius"), 1.08 off the -X end
# face ("CavityEndStation") and 1.00 down from the top face
# ("CavityTopStation"). ``at`` is its -X/+Y corner on the centre plane.
requirement(
    "cavity",
    kind="cavity",
    faces=(
        PlanarFace((-1.0, 0.0, 0.0), -CAV_X),
        PlanarFace((1.0, 0.0, 0.0), -CAV_X),
        PlanarFace((0.0, -1.0, 0.0), -CAV_Y),
        PlanarFace((0.0, 1.0, 0.0), -CAV_Y),
        CylinderFace(2.0 * FILLET_R),
    ),
    requirements=("length", "height", "corner_radius", "end_station", "top_station"),
    fields={
        "at": ([-CAV_X, CAV_Y, 0.0], ((_SECTION, "CAV_X"), (_SECTION, "CAV_Y"))),
        "length": (
            limits(2.0 * CAV_X, RECESS_SIZE_PLACES, unit=UNIT),
            ((_SECTION, "CAV_X"), (_BUILD, "RECESS_SIZE_PLACES"), "UNIT", *_FRONT_KEEP),
        ),
        "length_nominal": (2.0 * CAV_X, ((_SECTION, "CAV_X"),)),
        "height": (
            limits(2.0 * CAV_Y, RECESS_SIZE_PLACES, unit=UNIT),
            ((_SECTION, "CAV_Y"), (_BUILD, "RECESS_SIZE_PLACES"), "UNIT", *_FRONT_KEEP),
        ),
        "height_nominal": (2.0 * CAV_Y, ((_SECTION, "CAV_Y"),)),
        "corner_radius": (
            limits(FILLET_R, _P["CavityRadius"], unit=UNIT),
            ((_BUILD, "FILLET_R"), "UNIT", *_FRONT_KEEP),
        ),
        "corner_radius_nominal": (FILLET_R, ((_BUILD, "FILLET_R"),)),
        "end_station": (
            limits(CAVITY_END_STATION, END_LOCATION_PLACES, unit=UNIT),
            (
                (_BUILD, "CAVITY_END_STATION"),
                (_BUILD, "END_LOCATION_PLACES"),
                "UNIT",
                *_FRONT_KEEP,
            ),
        ),
        "end_station_nominal": (CAVITY_END_STATION, ((_BUILD, "CAVITY_END_STATION"),)),
        "end_station_from": ("west_end", _FRONT_KEEP),
        "top_station": (
            limits(CAVITY_TOP_STATION, HEIGHT_LOCATION_PLACES, unit=UNIT),
            (
                (_BUILD, "CAVITY_TOP_STATION"),
                (_BUILD, "HEIGHT_LOCATION_PLACES"),
                "UNIT",
                *_FRONT_KEEP,
            ),
        ),
        "top_station_nominal": (CAVITY_TOP_STATION, ((_BUILD, "CAVITY_TOP_STATION"),)),
        "top_station_from": ("top_face", _FRONT_KEEP),
        "thru": (True, ((_SELF, "DIMENSION_CALLOUTS"),)),
        "callout": (DIMENSION_CALLOUTS["CavWidth"], ((_SELF, "DIMENSION_CALLOUTS"),)),
        "corner_callout": (
            DIMENSION_CALLOUTS["CavityRadius"],
            ((_SELF, "DIMENSION_CALLOUTS"),),
        ),
    },
    precision={
        "length": RECESS_SIZE_PLACES,
        "height": RECESS_SIZE_PLACES,
        "corner_radius": _P["CavityRadius"],
        "end_station": END_LOCATION_PLACES,
        "top_station": HEIGHT_LOCATION_PLACES,
    },
)
# The four 5/16 clearance drills through the foot, the hole table's rows
# A1-A4 (DRILL Ø.313 THRU ALL, MATE MHA-FR-01): X LOC off the -X end face,
# Y LOC (model Z) off the -Z foot edge, both .XXX. Each enters at the foot's
# underside, where the base's hold-down pattern meets it.
_FOOT_HOLE_TAGS = {"a1": (-1, -1), "a2": (-1, 1), "a3": (1, -1), "a4": (1, 1)}
_FOOT_HOLE_SOURCES = (
    "HOLD_DOWN_LOCAL_HALF_X",
    "HOLD_DOWN_LOCAL_HALF_Z",
    "SUPPORT_HALF_MACHINE_Z",
    (_SECTION, "WIDE"),
    (_SELF, "EXPECTED_HOLE_TABLE_LOCATIONS_MM"),
)
for _tag, (_sx, _sz) in _FOOT_HOLE_TAGS.items():
    _x = _sx * HOLD_DOWN_LOCAL_HALF_X
    _z = _sz * HOLD_DOWN_LOCAL_HALF_Z
    requirement(
        f"foot_hole_{_tag}",
        kind="hole",
        faces=(CylinderFace(HOLE_DIA, contains_x_mm=_x, contains_z_mm=_z),),
        requirements=("dia", "thru", "station", "lateral"),
        fields={
            "at": ([_x, -HALF_Y, _z], _FOOT_HOLE_SOURCES),
            "axis": ((0.0, 1.0, 0.0), ("HOLE_SPEC",)),
            "dia": (
                drilled_limits(HOLE_DIA, HOLE_TABLE_PLACES, unit=UNIT),
                ("HOLE_DIA", "HOLE_SPEC", "UNIT", (_SELF, "HOLE_TABLE_PLACES")),
            ),
            "nominal_dia": (HOLE_DIA, ("HOLE_DIA", "HOLE_SPEC")),
            "thru": (True, ("HOLE_SPEC",)),
            "process": ("drill", ((_SELF, "HOLE_TABLE_SIZE_HEADING"),)),
            "tag": (_tag.upper(), ((_SELF, "EXPECTED_HOLE_TABLE_LOCATIONS_MM"),)),
            "mates": (HOLE_TABLE_MATE, ((_SELF, "HOLE_TABLE_MATE"),)),
            "station": (
                limits(_HALF_LENGTH + _x, HOLE_TABLE_PLACES, unit=UNIT),
                (*_FOOT_HOLE_SOURCES, "UNIT", (_SELF, "HOLE_TABLE_PLACES")),
            ),
            "station_nominal": (_HALF_LENGTH + _x, _FOOT_HOLE_SOURCES),
            "station_from": ("west_end", ((_SELF, "HOLE_TABLE_DATUM_XZ_MM"),)),
            "lateral": (
                limits(WIDE + _z, HOLE_TABLE_PLACES, unit=UNIT),
                (*_FOOT_HOLE_SOURCES, "UNIT", (_SELF, "HOLE_TABLE_PLACES")),
            ),
            "lateral_nominal": (WIDE + _z, _FOOT_HOLE_SOURCES),
            "lateral_from": ("slant_minus_z", ((_SELF, "HOLE_TABLE_DATUM_XZ_MM"),)),
            "lateral_axis": ("z", ((_SELF, "HOLE_TABLE_DATUM_XZ_MM"),)),
        },
        precision={
            "dia": HOLE_TABLE_PLACES,
            "station": HOLE_TABLE_PLACES,
            "lateral": HOLE_TABLE_PLACES,
        },
    )
# The MHA-CH-08 brackets' two #8-32 seats down the top face on the
# centreline (VIEW B, one native callout: 2X Ø.136 ↧ .59, TRANSFER FROM
# MHA-CH-08 AT ASSEMBLY; 8-32 UNC-2B ↧ .46): drilled and tapped at assembly
# through the set brackets, so no traveler makes them. Each prints its REF
# station off its nearer end face (SeatEastStation / SeatWestStation).
_SEAT_TAP_DRILL = blind_cut_dia_mm(SEAT_SPEC)
_SEAT_CALLOUT = ((_SELF, "SEAT_CALLOUT_PROCESS"), (_SELF, "SEAT_CALLOUT_PRECISION"))
for _name, _x, _end in (
    ("seat_west", min(SEAT_LOCAL_X), "west_end"),
    ("seat_east", max(SEAT_LOCAL_X), "east_end"),
):
    requirement(
        _name,
        kind="threaded_hole",
        faces=(CylinderFace(_SEAT_TAP_DRILL, contains_x_mm=_x),),
        requirements=("thread", "dia", "drill_depth", "thread_depth"),
        fields={
            "at": ([_x, HALF_Y, 0.0], ((_SEATS, "SEAT_LOCAL_X"), (_SECTION, "HALF_Y"))),
            "axis": ((0.0, -1.0, 0.0), ((_SEATS, "SEAT_SPEC"),)),
            "thread": (
                f"{SEAT_SPEC.size} UNC-{SEAT_SPEC.thread_class}",
                ((_SEATS, "SEAT_SPEC"),),
            ),
            "dia": (
                drilled_limits(
                    _SEAT_TAP_DRILL, SEAT_CALLOUT_PRECISION["hw-tapdrldia"], unit=UNIT
                ),
                ((_SEATS, "SEAT_SPEC"), ("_hole_spec", "TAP_DRILL_MM"), "UNIT", *_SEAT_CALLOUT),
            ),
            "nominal_dia": (
                _SEAT_TAP_DRILL,
                ((_SEATS, "SEAT_SPEC"), ("_hole_spec", "TAP_DRILL_MM")),
            ),
            "drill_depth": (
                limits(SEAT_DRILL_DEPTH, SEAT_CALLOUT_PRECISION["hw-tapdrldepth"], unit=UNIT),
                ((_SEATS, "SEAT_DRILL_DEPTH"), "UNIT", *_SEAT_CALLOUT),
            ),
            "drill_depth_nominal": (SEAT_DRILL_DEPTH, ((_SEATS, "SEAT_DRILL_DEPTH"),)),
            "thread_depth": (
                limits(SEAT_THREAD_DEPTH, SEAT_CALLOUT_PRECISION["hw-threaddepth"], unit=UNIT),
                ((_SEATS, "SEAT_THREAD_DEPTH"), "UNIT", *_SEAT_CALLOUT),
            ),
            "thread_depth_nominal": (SEAT_THREAD_DEPTH, ((_SEATS, "SEAT_THREAD_DEPTH"),)),
            "made_at": ("assembly", _SEAT_CALLOUT),
            "transfer_part": (
                _config.parts("ch-pivot-bracket")["number"],
                ((_SELF, "SEAT_CALLOUT_PROCESS"),),
            ),
            "station_ref": (
                _HALF_LENGTH - abs(_x),
                ((_SEATS, "SEAT_LOCAL_X"), "SUPPORT_HALF_MACHINE_Z", (_BUILD, "SEAT_STATION_LINES")),
            ),
            "station_ref_from": (_end, ((_SELF, "VIEW_B_KEEP"),)),
            "dimension_type": ("reference", ((_SELF, "VIEW_B_KEEP"),)),
        },
        precision={
            "dia": SEAT_CALLOUT_PRECISION["hw-tapdrldia"],
            "drill_depth": SEAT_CALLOUT_PRECISION["hw-tapdrldepth"],
            "thread_depth": SEAT_CALLOUT_PRECISION["hw-threaddepth"],
            "station_ref": SEAT_STATION_PLACES,
        },
    )
# The one .06 X 45° chamfer callout (FRONT_KEEP "RimChamferSize", SEE NOTE
# 1): its size sits on the -X end face's foot edge; the note puts the same
# chamfer on every outside edge and on the pocket and cavity rims except the
# end faces' top edges. The feature owns the two end faces' foot-edge
# chamfers (build_fr_rocker_arm_support.CHAMFER_EDGES' first two).
_FOOT_CHAMFER_OFFSET = (_HALF_LENGTH + HALF_Y - CHAMFER) / math.sqrt(2.0)
requirement(
    "rim_chamfer",
    kind="chamfer",
    faces=(
        PlanarFace((1.0, -1.0, 0.0), _FOOT_CHAMFER_OFFSET),
        PlanarFace((-1.0, -1.0, 0.0), _FOOT_CHAMFER_OFFSET),
    ),
    requirements=("leg",),
    fields={
        "leg": (
            limits(CHAMFER, RIM_CHAMFER_PLACES, unit=UNIT),
            ((_BUILD, "CHAMFER"), (_BUILD, "RIM_CHAMFER_PLACES"), "UNIT", *_FRONT_KEEP),
        ),
        "leg_nominal": (CHAMFER, ((_BUILD, "CHAMFER"),)),
        "angle_deg": (45.0, ((_SELF, "DIMENSION_CALLOUTS"),)),
        "callout": (
            DIMENSION_CALLOUTS["RimChamferSize"],
            ((_SELF, "DIMENSION_CALLOUTS"),),
        ),
        "note": (CHAMFER_NOTE, ((_SELF, "CHAMFER_NOTE"),)),
        "except_edges": (
            "top edges of both end faces",
            ((_SELF, "CHAMFER_NOTE"), (_BUILD, "CHAMFER_EDGES")),
        ),
    },
    precision={"leg": RIM_CHAMFER_PLACES},
)


@_telemetry.traced("drawing.rocker_support.hole_table_mate")
def _add_hole_table_mate_column(adapter: Any, table: Any) -> None:
    """Append the MATE column naming MHA-FR-01 on every row and set widths."""
    column = HOLE_TABLE_MATE_COLUMN
    if (
        table.InsertColumn2(_INSERT_COLUMN_AFTER, HOLE_TABLE_SIZE_COLUMN, HOLE_TABLE_MATE_HEADING, 0)
        is not True
    ):
        raise RuntimeError("rocker-arm-support hole table refused its MATE column")
    if table.SetColumnTitle2(column, HOLE_TABLE_MATE_HEADING, False) is not True:
        raise RuntimeError("rocker-arm-support MATE column title did not set")
    for row in range(1, int(table.RowCount)):
        if table.IsCellTextEditable(row, column) is not True:
            raise RuntimeError(f"rocker-arm-support MATE cell at row {row} is not editable")
        table.SetText2(row, column, False, HOLE_TABLE_MATE)
    for index, width in HOLE_TABLE_COLUMN_WIDTHS.items():
        actual = float(table.SetColumnWidth(index, width, _TABLE_SIZE_CAN_CHANGE))
        if abs(actual - width) > 1e-6:
            raise RuntimeError(f"hole-table column {index} width did not persist: {actual!r}")
    rebuild_drawing(adapter, label="rocker-arm-support hole-table mate")
    heading = str(table.DisplayedText2(0, column, False) or "").strip()
    mates = {
        str(table.DisplayedText2(row, column, False) or "").strip()
        for row in range(1, int(table.RowCount))
    }
    if heading.upper() != HOLE_TABLE_MATE_HEADING or mates != {HOLE_TABLE_MATE}:
        raise RuntimeError(f"hole-table MATE column reads {heading!r} over {mates!r}")
    _telemetry.info(f"hole-table MATE column {heading!r} over {sorted(mates)!r}")


@_telemetry.traced("drawing.rocker_support.hole_table_process")
def _name_hole_table_process(adapter: Any, table: Any) -> None:
    """Retitle the native SIZE column with the foot holes' process."""
    column = HOLE_TABLE_SIZE_COLUMN
    if not table.IsCellTextEditable(0, column):
        raise RuntimeError("native hole-table SIZE header is not editable")
    table.SetText2(0, column, False, HOLE_TABLE_SIZE_HEADING)
    rebuild_drawing(adapter, label="rocker-arm-support hole-table process")
    heading = str(table.DisplayedText2(0, column, False) or "")
    if heading.upper() != HOLE_TABLE_SIZE_HEADING:
        raise RuntimeError(f"hole-table process header did not persist: {heading!r}")
    sizes = {
        str(table.DisplayedText2(row, column, False) or "")
        for row in range(1, int(table.RowCount))
    }
    if len(sizes) != 1 or "THRU" not in next(iter(sizes)).upper():
        raise RuntimeError(f"hole-table DRILL column holds unexpected sizes: {sizes!r}")
    _telemetry.info(f"hole-table process header {heading!r} over sizes {sizes!r}")


# Inch sheets drop leading zeros (ASME Y14.5): _drawing_tables'
# drop_hole_table_leading_zeros sets the option before the table exists.
HOLE_TABLE_LOC_COLUMNS = (1, 2)


def _assert_no_leading_zero_locations(table: Any) -> None:
    """Read every LOC cell back: none prints a leading zero."""
    cells = [
        str(table.DisplayedText2(row, column, False) or "")
        for row in range(1, int(table.RowCount))
        for column in HOLE_TABLE_LOC_COLUMNS
    ]
    if any(cell.startswith(("0.", "-0.")) for cell in cells):
        raise RuntimeError(f"hole-table LOC cells kept a leading zero: {cells!r}")


def _bottom_sheet_xy(hole_xz: tuple[float, float]) -> tuple[float, float]:
    """Sheet pick point on a foot-hole rim in the bottom view."""
    x_mm, z_mm = hole_xz
    return (
        BOTTOM_CENTER[0] + x_mm * VIEW_SCALE / 1000.0,
        BOTTOM_CENTER[1] + (z_mm + HOLE_DIA / 2.0) * VIEW_SCALE / 1000.0,
    )


def _seat_entry_edge(view: Any) -> Any:
    """The east seat's entry rim on the rail top, as a part edge.

    Resolved through the part's typed seat cylinder rather than a sheet pick:
    the north seat straddles the pocket's side edge, among the post's and
    web's edges on a 1:2 sheet. It is the
    drill-diameter circle on the top face, not the one where the drill point
    starts.
    """
    model = _early_bound(_early_bound(view, "IView").ReferencedDocument, "IModelDoc2")
    diameter = blind_cut_dia_mm(SEAT_SPEC)
    face = resolve_faces(
        model, {"seat": CylinderFace(diameter, contains_x_mm=SEAT_CALLOUT_X_MM)}
    )["seat"]
    matches = []
    for raw in _early_bound(face, "IFace2").GetEdges() or ():
        edge = _early_bound(raw, "IEdge")
        curve = _early_bound(edge.GetCurve(), "ICurve")
        if not curve.IsCircle():
            continue
        _x, centre_y, _z, *_axis, radius = (float(v) for v in curve.CircleParams)
        if abs(radius - diameter / 2000.0) > 1e-7:
            continue
        if abs(centre_y - HALF_Y / 1000.0) > 1e-7:
            continue
        matches.append(edge)
    if len(matches) != 1:
        raise RuntimeError(f"expected one east-seat entry rim, found {len(matches)}")
    return matches[0]


def _crop_view_b_to_rail(adapter: Any, view: Any) -> None:
    """Crop VIEW B to the rail strip: the whole rail length and the rail top
    with the upper slopes, not the full 63.5 mm foot width."""
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    native_view = _early_bound(view, "IView")
    # Rebuild after placing so the view's model transform is live, then verify
    # where the part landed and build the crop fence from that actual position.
    rebuild_drawing(adapter, label="VIEW B placement")
    half_len = (BOSS_DEPTH / 2.0 + 2.0) * VIEW_SCALE / 1000.0
    half_z = VIEW_B_CROP_HALF_Z_MM * VIEW_SCALE / 1000.0
    origin = model_point_in_view(
        adapter, native_view, (0.0, 0.0, 0.0), label="VIEW B part origin"
    )
    east = model_point_in_view(
        adapter, native_view, (BOSS_DEPTH / 2000.0, 0.0, 0.0), label="VIEW B east end"
    )
    _telemetry.info(f"VIEW B part origin at {origin!r}, east end at {east!r}")
    end_run = BOSS_DEPTH / 2.0 * VIEW_SCALE / 1000.0
    if (
        math.dist(origin, VIEW_B_CENTER) > 0.001
        or abs(abs(east[0] - origin[0]) - end_run) > 1e-4
        or abs(east[1] - origin[1]) > 1e-4
    ):
        raise RuntimeError(
            f"VIEW B is not the rail at 1:2 on {VIEW_B_CENTER!r}: part origin "
            f"{origin!r}, east end {east!r}"
        )
    if not ddoc.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate VIEW B for its crop")
    draw.ClearSelection2(True)
    before = tuple(float(value) for value in native_view.GetOutline())
    sketch = _early_bound(native_view.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    corners = []
    for x, y in (
        (origin[0] - half_len, origin[1] + half_z),
        (origin[0] + half_len, origin[1] - half_z),
    ):
        point = _early_bound(
            math_utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        corners.append(tuple(float(value) for value in projected.ArrayData))
    _telemetry.info(
        f"VIEW B before crop: outline={before!r}, "
        f"scale={float(native_view.ScaleDecimal)!r}, "
        f"position={tuple(native_view.Position)!r}, "
        f"fence corners in view-sketch space={corners!r}"
    )
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    # Add directly to the sketch DB so SolidWorks does not snap the fence's
    # east corner onto the rail end edge (which Crop2 would then trim away).
    previous_add_to_db = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    try:
        segments = tuple(
            sketch_manager.CreateCornerRectangle(*corners[0], *corners[1]) or ()
        )
    finally:
        sketch_manager.AddToDB = previous_add_to_db
    if len(segments) != 4:
        raise RuntimeError(f"VIEW B crop fence has {len(segments)} segments, not 4")
    # Crop2 consumes the selected closed profile; select all four rectangle
    # segments explicitly and log the selection count.
    for segment in segments:
        if not _early_bound(segment, "ISketchSegment").Select4(True, None):
            raise RuntimeError("failed to select the VIEW B crop fence")
    selected = int(draw.SelectionManager.GetSelectedObjectCount2(-1))
    # IView.Crop2 returns swCropViewErrors_e, where 1 is NoError.
    status = int(native_view.Crop2(False, True, 0))
    _telemetry.info(f"VIEW B Crop2 status {status} with {selected} entities selected")
    if status != 1:
        raise RuntimeError(
            f"failed to crop VIEW B to the rail strip: Crop2 status {status}"
        )
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    native_view.UpdateViewDisplayGeometry()
    if not bool(native_view.IsCropped()):
        raise RuntimeError("VIEW B did not retain its crop")
    outline = tuple(float(value) for value in native_view.GetOutline())
    _telemetry.info(f"VIEW B outline after crop: {outline!r}")
    # Crop2 == 1 and IsCropped do not guarantee the fence took; verify the
    # post-crop outline is narrower across the rail and remains centred.
    centre = ((outline[0] + outline[2]) / 2.0, (outline[1] + outline[3]) / 2.0)
    if (
        len(outline) != 4
        or outline[3] - outline[1] >= before[3] - before[1] - 0.002
        or math.dist(centre, origin) > 0.001
    ):
        raise RuntimeError(
            f"VIEW B crop is not the rail strip: before={before!r}, after={outline!r}"
        )


def _add_view_b_arrow(adapter: Any, front: Any) -> None:
    """The letter arrow on the front view that names VIEW B."""
    text_xy, tip_xy = VIEW_B_ARROW
    note = add_leader_note(
        adapter,
        "B",
        text_xy=text_xy,
        attach_xy=tip_xy,
        view=front,
        label="view B viewing arrow",
    )
    # add_note leaves text at the document height; size the letter here and
    # prove the leader tip did not move with it.
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    text_format = annotation.GetTextFormat(0)
    if text_format is None:
        raise RuntimeError("view B arrow note has no text format")
    text_format.CharHeight = VIEW_LETTER_HEIGHT
    if not annotation.SetTextFormat(0, False, text_format):
        raise RuntimeError("failed to size the view B arrow letter")
    rebuild_drawing(adapter, label="view B arrow letter")
    points = list(annotation.GetLeaderPointsAtIndex(0) or ())
    if len(points) < 6 or math.dist((points[-3], points[-2]), tip_xy) > 0.001:
        raise RuntimeError("view B arrow tip moved when its letter was sized")


def _mirror_right_end_hole_tags(view: Any) -> dict[str, tuple[float, float]]:
    """Shift the right-end hole tags left of their holes; return old -> new x."""
    moved: dict[str, tuple[float, float]] = {}
    for raw in _early_bound(view, "IView").GetAnnotations() or ():
        annotation = _early_bound(raw, "IAnnotation")
        if int(annotation.GetType()) != 6:  # swNote
            continue
        note = _early_bound(annotation.GetSpecificAnnotation(), "INote")
        tag = str(note.GetText()).strip()
        if tag not in RIGHT_END_HOLE_TAGS:
            continue
        if tag in moved:
            raise RuntimeError(f"duplicate bottom-view hole tag {tag}")
        x, y = (float(value) for value in annotation.GetPosition()[:2])
        if x < BOTTOM_CENTER[0]:
            raise RuntimeError(f"hole tag {tag} is not at the right end: x={x:.4f}")
        target = (x + HOLE_TAG_MIRROR_SHIFT, y)
        if not annotation.SetPosition2(*target, 0.0):
            raise RuntimeError(f"failed to move hole tag {tag}")
        after = tuple(float(value) for value in annotation.GetPosition()[:2])
        if max(abs(a - b) for a, b in zip(after, target)) > 1e-6:
            raise RuntimeError(f"hole tag {tag} landed at {after!r}, not {target!r}")
        if str(note.GetText()).strip() != tag:
            raise RuntimeError(f"moving hole tag {tag} changed its text")
        moved[tag] = (x, after[0])
    if set(moved) != set(RIGHT_END_HOLE_TAGS):
        raise RuntimeError(
            f"bottom-view hole tags {sorted(set(RIGHT_END_HOLE_TAGS) - set(moved))} "
            "not found"
        )
    _telemetry.info(f"bottom-view hole tags moved left of their holes: {moved}")
    return moved


def _bottom_datum_axes(adapter: Any, view: Any) -> tuple[Any, Any]:
    """Return the chamfer-inset edges used to create the native table."""
    components = adapter._attempt(lambda: view.GetVisibleComponents(), default=()) or ()
    x_axes: list[Any] = []
    y_axes: list[Any] = []
    for component in components:
        edges = (
            adapter._attempt(
                lambda c=component: visible_component_entities(view, c, 1),
                default=(),
            )
            or ()
        )
        for raw_edge in edges:
            edge = _early_bound(raw_edge, "IEdge")
            curve = _early_bound(edge.GetCurve(), "ICurve")
            if not curve.IsLine():
                continue
            parameters = tuple(float(value) for value in curve.LineParams)
            if (
                abs(parameters[2] + (WIDE - CHAMFER) / 1000.0) <= 2e-6
                and abs(parameters[3]) >= 0.99
            ):
                x_axes.append(edge)
            if (
                abs(parameters[0] + (BOSS_DEPTH / 2.0 - CHAMFER) / 1000.0) <= 2e-6
                and abs(parameters[5]) >= 0.99
            ):
                y_axes.append(edge)
    if not x_axes or not y_axes:
        raise RuntimeError("bottom view is missing a chamfer-inset datum edge")
    return x_axes[0], y_axes[0]


def _right_seat_edge(adapter: Any, view: Any) -> Any:
    """Return the longest right-view edge on the mounting-face plane."""
    span, edge = _longest_right_z_edge(adapter, view, -HALF_Y, label="mounting-face")
    if span < (2.0 * WIDE - 2.0 * CHAMFER - 0.1) / 1000.0:
        raise RuntimeError(f"mounting-face edge spans only {span * 1000.0:.3f} mm")
    return edge


def _longest_right_z_edge(
    adapter: Any, view: Any, y_mm: float, *, label: str
) -> tuple[float, Any]:
    """The longest visible model line along Z lying at local height ``y_mm``."""
    components = adapter._attempt(lambda: view.GetVisibleComponents(), default=()) or ()
    candidates: list[tuple[float, Any]] = []
    for component in components:
        edges = (
            adapter._attempt(
                lambda c=component: visible_component_entities(view, c, 1),
                default=(),
            )
            or ()
        )
        for raw_edge in edges:
            edge = _early_bound(raw_edge, "IEdge")
            curve = _early_bound(edge.GetCurve(), "ICurve")
            if not curve.IsLine():
                continue
            parameters = tuple(float(value) for value in curve.LineParams)
            if abs(parameters[1] - y_mm / 1000.0) > 2e-6 or abs(parameters[5]) < 0.99:
                continue
            start = _early_bound(edge.GetStartVertex(), "IVertex").GetPoint()
            end = _early_bound(edge.GetEndVertex(), "IVertex").GetPoint()
            candidates.append((abs(float(end[2]) - float(start[2])), edge))
    if not candidates:
        raise RuntimeError(f"right view has no model edge on the {label} plane")
    return max(candidates, key=lambda item: item[0])


@_telemetry.traced("drawing.planar_centerline", label_param="label")
def _create_view_centerline(
    adapter: Any,
    view: Any,
    *,
    start_xy: tuple[float, float],
    end_xy: tuple[float, float],
    label: str,
) -> Any:
    """Create a retained centerline in one drawing view's sketch."""
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    name = view_name(adapter, view)
    if not ddoc.ActivateView(name):
        raise RuntimeError(f"failed to activate centerline view {name!r}")
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(sketch_manager.AddToDB)
    previous_display = bool(sketch_manager.DisplayWhenAdded)
    sketch_manager.AddToDB = True
    sketch_manager.DisplayWhenAdded = True
    try:
        centerline = sketch_manager.CreateCenterLine(
            start_xy[0],
            start_xy[1],
            0.0,
            end_xy[0],
            end_xy[1],
            0.0,
        )
    finally:
        sketch_manager.AddToDB = previous_add_to_db
        sketch_manager.DisplayWhenAdded = previous_display
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    if centerline is None:
        raise RuntimeError(f"failed to create {label} centerline")
    return centerline


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open rocker-arm-support source", adapter.open_model(str(SOURCE)))
    source_model = adapter.currentModel
    read_required_properties(
        source_model,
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
    # Three document places: the native hole table's LOC and SIZE cells print
    # them (the .XXX stations and the 5/16 drill as .313).
    drawing_model, sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        decimals=HOLE_TABLE_PLACES,
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Rocker-Arm Support Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "rocker-arm support; manufacturing drawing; machined from bar",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # swDetailingSectionViewLineStyleDisplay (swconst.tlb R2026x): 0 draws the
    # cutting-plane line whole, from one arrow to the other (rule 9; the
    # end-segments-only style, 1, read as loose arrows). Span the full parent
    # view so SolidWorks derives a stable, complete centre section; the
    # dimensions occupy exterior lanes away from its arrows.
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceInteger(542, 0, 0):
        raise RuntimeError("failed to set connected section cutting line")
    if extension.GetUserPreferenceInteger(542, 0) != 0:
        raise RuntimeError("section cutting-line style did not persist")

    # Explicit per-view scale: a view placed without one can silently
    # auto-scale, which shifts every coordinate-based pick on it.
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(1, 2))
    # WebLocationReference lies in A-A's cut plane and is saved hidden; show
    # it on the part while cutting and curating A-A so the section imports it.
    with part_sketches_shown(
        adapter,
        source_model,
        ("WebLocationReference",),
        label="section A-A web location",
        base_view=front,
    ):
        right = create_section_view(
            adapter,
            front,
            line_start=(FRONT_CENTER[0], FRONT_CENTER[1] - 0.050),
            line_end=(FRONT_CENTER[0], FRONT_CENTER[1] + 0.050),
            view_xy=RIGHT_CENTER,
            section_label="A",
            scale=(1, 2),
            label="rocker-arm support centre section",
        )
        set_hidden_lines_removed(adapter, right)
        right_dimensions = curate_hidden_owner_dimensions(
            adapter,
            right,
            keep=RIGHT_KEEP,
            view_label="right",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        )
    bottom = place_view(adapter, str(SOURCE), "*Bottom", *BOTTOM_CENTER, scale=(1, 2))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 2))
    # Hide hidden edges in all views: A-A shows pockets/web/cavity and View B
    # shows seats, keeping A1-A4 holes uncluttered.
    for view in (front, bottom, iso):
        set_hidden_lines_removed(adapter, view)

    # The cavity's and the pockets' locations: CavityLocationReference is
    # saved hidden, so the hidden-owner curate shows it in this view only.
    front_dimensions = curate_hidden_owner_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    dimensions = [*front_dimensions, *right_dimensions]
    set_dimension_callouts(adapter, dimensions, DIMENSION_CALLOUTS)
    set_dimension_precision(
        adapter, dimensions, imported_precision(set(FRONT_KEEP) | set(RIGHT_KEEP))
    )
    _assert_part_precision(adapter, dimensions, set(FRONT_KEEP) | set(RIGHT_KEEP))
    offset_dimension_text(
        adapter, front_dimensions, {"RimChamferSize": RIM_CHAMFER_TEXT_XY}
    )
    _create_view_centerline(
        adapter,
        front,
        start_xy=(-BOSS_DEPTH / 2000.0, 0.0),
        end_xy=(BOSS_DEPTH / 2000.0, 0.0),
        label="front wall",
    )
    _create_view_centerline(
        adapter,
        front,
        start_xy=(0.0, -HALF_Y / 1000.0),
        end_xy=(0.0, HALF_Y / 1000.0),
        label="front vertical",
    )
    _create_view_centerline(
        adapter,
        right,
        start_xy=(0.0, -HALF_Y / 1000.0),
        end_xy=(0.0, HALF_Y / 1000.0),
        label="section web",
    )
    # Pick the two cut pocket floors in the lower web band, between the cavity
    # and the foot. HLR ensures the selected edges are visible section edges.
    web_y = RIGHT_CENTER[1] - (BIG_Y + CAV_Y) / 2.0 * VIEW_SCALE / 1000.0
    half_web = WEB * VIEW_SCALE / 1000.0
    web_dimension = _early_bound(
        add_edge_dimension(
            adapter,
            right,
            p0=(RIGHT_CENTER[0] - half_web, web_y),
            p1=(RIGHT_CENTER[0] + half_web, web_y),
            text_xy=WEB_TEXT_XY,
            orientation="horizontal",
            label="section web thickness",
        ),
        "IDisplayDimension",
    )
    measured = float(
        _early_bound(web_dimension.GetDimension2(0), "IDimension").SystemValue
    )
    if abs(measured * 1000.0 - 2.0 * WEB) > 1e-5:
        raise RuntimeError(f"section web dimension measured {measured * 1000.0:.6f} mm")
    web_dimension.SetPrecision3(DIMENSION_PRECISION["WebThickness"], -1, -1, -1)
    if web_dimension.GetPrimaryPrecision2() != DIMENSION_PRECISION["WebThickness"]:
        raise RuntimeError("section web dimension precision did not persist")
    foot_pick_x = RIGHT_CENTER[0] + 0.010
    foot_dimension = _early_bound(
        add_edge_dimension(
            adapter,
            right,
            p0=(
                foot_pick_x,
                RIGHT_CENTER[1] - HALF_Y * VIEW_SCALE / 1000.0,
            ),
            p1=(
                foot_pick_x,
                RIGHT_CENTER[1] - BIG_Y * VIEW_SCALE / 1000.0,
            ),
            text_xy=FOOT_TEXT_XY,
            orientation="vertical",
            label="section foot thickness",
        ),
        "IDisplayDimension",
    )
    measured = float(
        _early_bound(foot_dimension.GetDimension2(0), "IDimension").SystemValue
    )
    if abs(measured * 1000.0 - (HALF_Y - BIG_Y)) > 1e-5:
        raise RuntimeError(
            f"section foot dimension measured {measured * 1000.0:.6f} mm"
        )
    foot_dimension.SetPrecision3(DIMENSION_PRECISION["FootThickness"], -1, -1, -1)
    if not auto_center_marks(adapter, bottom, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to bottom view")

    # Mounting face is the trapezoid's bottom edge in section A-A. Land the
    # leader 8 mm in from the foot corner to clear the rim chamfer and 63.5.
    seat_y = RIGHT_CENTER[1] - HALF_Y * VIEW_SCALE / 1000.0
    seat_half_w = WIDE * VIEW_SCALE / 1000.0
    add_surface_finish(
        adapter,
        right,
        edge_entity=_right_seat_edge(adapter, right),
        symbol_xy=(RIGHT_CENTER[0] + seat_half_w + 0.020, seat_y - 0.010),
        control=surface_finish_by_key(SURFACE_FINISHES, "mounting_face"),
        label="mounting face finish",
        char_height=0.0025,
        leader_attach_xy=(RIGHT_CENTER[0] + seat_half_w - 0.008, seat_y),
    )

    datum_axes = _bottom_datum_axes(adapter, bottom)
    datum_point = create_view_theoretical_datum(
        adapter,
        bottom,
        point_xy=(
            HOLE_TABLE_DATUM_XZ_MM[0] / 1000.0,
            HOLE_TABLE_DATUM_XZ_MM[1] / 1000.0,
        ),
        label="rocker-arm-support lower-left theoretical corner",
    )
    # No position FCF on this part, so hole-table coordinates stay ordinary
    # .XXX dimensions under the title block's ±.005 (not basic).
    drop_hole_table_leading_zeros(adapter)
    hole_table = insert_hole_table(
        adapter,
        bottom,
        datum_xy=(
            BOTTOM_CENTER[0] + HOLE_TABLE_DATUM_XZ_MM[0] * VIEW_SCALE / 1000.0,
            BOTTOM_CENTER[1] + HOLE_TABLE_DATUM_XZ_MM[1] * VIEW_SCALE / 1000.0,
        ),
        hole_points=tuple(_bottom_sheet_xy(hole) for hole in HOLES),
        datum_point=datum_point,
        expected_locations_mm=EXPECTED_HOLE_TABLE_LOCATIONS_MM,
        unit=part_drawing_unit(PART_STEM),
        location_places=HOLE_TABLE_PLACES,
        datum_axes=datum_axes,
        anchor_xy=HOLE_TABLE_ANCHOR,
        basic_locations=False,
        label="rocker-arm-support",
    )
    _name_hole_table_process(adapter, hole_table)
    _assert_no_leading_zero_locations(hole_table)
    _add_hole_table_mate_column(adapter, hole_table)
    if add_note(adapter, CHAMFER_NOTE, *CHAMFER_NOTE_XY) is None:
        raise RuntimeError("failed to add the rim-chamfer note")
    _mirror_right_end_hole_tags(bottom)
    # The drawing-sketch datum and hole table leave the bottom view's edge set
    # stale, so regenerate it before export.
    set_hidden_lines_removed(adapter, bottom)
    _telemetry.info(
        f"bottom view outline (uncropped 1:2 control): "
        f"{tuple(_early_bound(bottom, 'IView').GetOutline())!r}"
    )
    view_b = place_view(adapter, str(SOURCE), "*Top", *VIEW_B_CENTER, scale=(1, 2))
    set_hidden_lines_removed(adapter, view_b)
    _crop_view_b_to_rail(adapter, view_b)
    if not auto_center_marks(adapter, view_b, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to VIEW B")
    # The seats' stations off the end faces, as REF: the part saves their
    # sketch blanked, so the hidden-owner curate shows it in this view only.
    view_b_dimensions = curate_hidden_owner_dimensions(
        adapter,
        view_b,
        keep=VIEW_B_KEEP,
        view_label="VIEW B",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    _assert_part_precision(adapter, view_b_dimensions, VIEW_B_KEEP)
    for annotation in view_b_dimensions:
        set_reference_dimension(adapter, annotation, label="VIEW B seat station")
    offset_dimension_text(adapter, view_b_dimensions, VIEW_B_REF_TEXT_XY)
    if add_note(adapter, VIEW_B_CAPTION, *VIEW_B_CAPTION_XY) is None:
        raise RuntimeError("failed to caption VIEW B")
    _add_view_b_arrow(adapter, front)
    seat_callout = add_native_hole_callout(
        adapter,
        view_b,
        edge=_seat_entry_edge(view_b),
        callout_xy=SEAT_CALLOUT_XY,
        label="rocker-bracket transfer seats",
        process=SEAT_CALLOUT_PROCESS,
    )
    set_hole_callout_precision(
        seat_callout, SEAT_CALLOUT_PRECISION, label="rocker-bracket transfer seats"
    )

    # Import cosmetic threads on iso and VIEW B before note cleanup so any
    # auto-generated BracketSeats label is caught before saving.
    import_cosmetic_threads(adapter, iso)
    import_cosmetic_threads(adapter, view_b)
    # SolidWorks may emit a duplicate "#8-32 Tapped Hole" note on the iso;
    # remove any matching labels and let finalize_drawing verify none remain.
    removed_tap_labels = remove_notes_matching(adapter, "Tapped Hole")
    _telemetry.info(f"removed {removed_tap_labels} automatic tapped-hole label(s)")

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Rocker-Arm Support Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        # The sweep stays, so a label that appears after the removal above
        # fails the count instead of printing.
        redundant_note_substrings=("Tapped Hole",),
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

r"""Create the cone-gear-shaft manufacturing drawing under drawing-guidelines.md.

The turned shaft is shown horizontally at 1:1 with baseline lengths below it,
one origin per chucking (rule 11): the journal and the collar web from the
collar's thrust face, the gear lands and the tip from its tip-side face; every
diameter is above it on that same side
view, each dimension line inside the land it measures (the 3.2 mm collar
instead takes one near-side arrow on its rim).  Land 1's keyseat is shown in
its own enlarged cut-only section A-A, carrying its sizes.  The tip end view,
projected left of the side view, carries the reamed socket's callout (owner
decision C1 keyed, 2026-11-09, PR #1992).  A standard isometric supplies
pictorial clarity.  Every tight band names its mate at its own callout or in
the numbered note linked from it.  Source geometry and native model fits stay
authoritative.  The front-to-tip overall is a reference and takes its display
precision from the spec.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_cone_gear_shaft.py dt-cone-gear-shaft
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping, Sequence
import math
import sys
from typing import Any, NamedTuple

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    delete_view,
    dimension_name,
    iter_views,
    place_view,
    view_name,
)

from _check import check
from _com import _early_bound, _read_member
from _drawing_annotation_extent import (
    CLEAR_GAP_M,
    PLACE_SETTLE_M,
    Box,
    callout_ink,
    gdt_box,
    move_annotation,
    require_clear,
    require_inside,
    require_leader_clear,
    sheet_region,
)
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import set_dimension_callouts, set_reference_dimension
from _drawing_edge_dimensions import add_edge_dimension
from _drawing_edges import visible_view_entities
from _drawing_finish import add_surface_finish
from _drawing_leaders import (
    Segment,
    dimension_segments,
    dimension_text_points,
    distance_to_box,
    leader_segments,
    set_near_side_diameter,
)
from _drawing_leader_notes import add_leader_note
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DRAWING_TEMPLATES
from _drawing_sections import create_section_view
from _drawing_sheets import create_blank_drawing_sheets
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_torus import TorusFace
from _layout_geometry import estimate_text_box
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import limits
from _session import run_build
from _supplier_dimensions import supplier_reference_dimension
from _surface_finish import surface_finish_by_key
import _telemetry
import cone_land_key
import cone_tip_cluster
import dt_cone_gear_shaft_spec as spec
from dt_cone_gear_shaft_spec import (
    COLLAR_DIA,
    COLLAR_DIA_FRACTION_DENOMINATOR,
    COLLAR_END_STATION,
    COLLAR_STOCK_CALLOUT,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    DRAWING_REFERENCE_PRECISION,
    KEYED_LAND,
    KEYSEAT_FLOOR_CORNER_NOTE,
    KEYSEAT_MATE_SUFFIXES,
    KEYSEAT_REFERENCES,
    LAND_NOTE,
    JOURNAL_DIA,
    MADE_TO_FIT_DIAMETERS,
    SEAT_MATE_CALLOUTS,
    SEAT_MATE_SUFFIXES,
    STACK_NOTE,
    SECTION_DIAS,
    SECTION_ENDS,
    SHAFT_LENGTH,
    SOCKET_CALLOUT,
    SURFACE_FINISHES,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["dt_cone_gear_shaft"]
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

# Feature-export declarations (cad/docs/pipeline/features-travelers.md), in
# the model frame: axis +Z, z = 0 the front stub face, the keyseat on +X.
# The lengths keep the sheet's two origins: the journal runs back from the
# collar's thrust face, the lands and the tip forward from its tip-side face.
_P = spec.DRAWING_PRECISION_BY_NAME
_FRAME = ("build_dt_cone_gear_shaft", "__frame__")
_PRINT = (("cone_shaft_land_bands", "UNIT"), "DRAWING_PRECISION_BY_NAME")
_KEY = "cone_land_key"
_TIP = "cone_tip_cluster"
_COLLAR_END = spec.COLLAR_END_STATION
_STEP_Z = spec.SECTION_ENDS[1]
_TIP_Z = spec.SECTION_ENDS[2]


def _xx(value: float, name: str) -> list[float]:
    """``value``'s printed limits at the places the sheet prints ``name`` at."""
    return limits(value, _P[name], unit=spec.UNIT)


part_metadata(
    model_sources=(_FRAME, "SECTION_ENDS", "COLLAR_END_STATION"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "front_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, (_FRAME,)),
        "outward": ([0.0, 0.0, -1.0], (_FRAME,)),
    },
)
# The journal: a reference size turned to MHA-DT-05's bore (its callout's
# clearance), its length back from the collar's thrust face at .XX, Ra 63.
requirement(
    "journal",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.JOURNAL_DIA),),
    requirements=("dia_ref", "diametral_clearance", "length", "finish_ra"),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia_ref": (spec.JOURNAL_DIA, ("JOURNAL_DIA", "MADE_TO_FIT_DIAMETERS")),
        "diametral_clearance": (
            list(spec.JOURNAL_DIAMETRAL_CLEARANCE_MM),
            ("JOURNAL_DIAMETRAL_CLEARANCE_MM", "JOURNAL_FIT_CALLOUT"),
        ),
        "mates": ("MHA-DT-05", ("JOURNAL_FIT_CALLOUT",)),
        "length": (_xx(spec.JOURNAL_END, "Sec0End"), ("JOURNAL_END", *_PRINT)),
        "length_nominal": (spec.JOURNAL_END, ("JOURNAL_END",)),
        "finish_ra": (
            surface_finish_by_key(spec.SURFACE_FINISHES, "pivot_journal").roughness_um,
            ("SURFACE_FINISHES",),
        ),
    },
    precision={"dia_ref": _P["Sec0Dia"], "length": _P["Sec0End"], "finish_ra": 1},
)
# The collar: the 5/8 bar as supplied, its web at .XXX (note 4), both thrust
# faces' edge break and roots as its stock callout prints them.
requirement(
    "thrust_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -spec.COLLAR_START_STATION),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": spec.COLLAR_START_STATION},
            ("COLLAR_START_STATION",),
        ),
        "outward": ([0.0, 0.0, -1.0], (_FRAME,)),
    },
)
requirement(
    "collar",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.COLLAR_DIA),),
    requirements=("dia_ref", "length", "edge_break_max", "root_r_max"),
    fields={
        "at": ([0.0, 0.0, spec.COLLAR_START_STATION], ("COLLAR_START_STATION",)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia_ref": (spec.COLLAR_DIA, ("COLLAR_DIA", "COLLAR_STOCK_CALLOUT")),
        "dia_ref_min": (
            spec.STOCK_DIA + spec.STOCK_DIA_BAND[1],
            ("STOCK_DIA", "STOCK_DIA_BAND"),
        ),
        "length": (
            _xx(spec.COLLAR_THICKNESS, "CollarWidth"),
            ("COLLAR_THICKNESS", *_PRINT),
        ),
        "length_nominal": (spec.COLLAR_THICKNESS, ("COLLAR_THICKNESS",)),
        "edge_break_max": (
            spec.THRUST_EDGE_BREAK_MAX,
            ("THRUST_EDGE_BREAK_MAX", "COLLAR_STOCK_CALLOUT"),
        ),
        "root_r_max": (
            spec.COLLAR_ROOT_RADIUS_MAX,
            ("COLLAR_ROOT_RADIUS_MAX", "COLLAR_STOCK_CALLOUT"),
        ),
    },
    precision={"length": _P["CollarWidth"]},
)
requirement(
    "collar_seat",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), _COLLAR_END),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": _COLLAR_END},
            ("COLLAR_END_STATION",),
        ),
        "outward": ([0.0, 0.0, 1.0], (_FRAME,)),
    },
)
# Land 1 (note 1): a reference size turned last to its gears' bores; its
# step from the collar's tip-side face at .XXX (note 4).
requirement(
    "land_1",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.SECTION_DIAS[1], contains_z_mm=(_COLLAR_END + _STEP_Z) / 2.0),),
    requirements=("dia_ref", "length"),
    fields={
        "at": ([0.0, 0.0, _COLLAR_END], ("COLLAR_END_STATION",)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia_ref": (spec.SECTION_DIAS[1], ("SECTION_DIAS", "MADE_TO_FIT_DIAMETERS")),
        "mates": ("MHA-DT-03 30T-120T, MHA-DT-07", ("DRAWING_NOTES",)),
        "length": (
            _xx(spec.SECTION_KNOBS[1], "Sec1End"),
            ("SECTION_KNOBS", *_PRINT),
        ),
        "length_nominal": (spec.SECTION_KNOBS[1], ("SECTION_KNOBS",)),
    },
    precision={"dia_ref": _P["Sec1Dia"], "length": _P["Sec1End"]},
)
requirement(
    "step_root",
    kind="fillet",
    faces=(
        TorusFace(
            spec.SECTION_DIAS[2] / 2.0 + spec.FILLET_RADIUS,
            spec.FILLET_RADIUS,
            (0.0, 0.0, _STEP_Z + spec.FILLET_RADIUS),
        ),
    ),
    requirements=("radius_max",),
    fields={
        "at": ([0.0, 0.0, _STEP_Z], ("SECTION_ENDS",)),
        "radius_max": (spec.FILLET_RADIUS, ("FILLET_RADIUS", "FILLET_R_TOL_TYPE")),
    },
)
# Land 2 (note 2): a reference size turned last to the 24T's bore, its bond
# clearance; the tip from the collar's tip-side face at .XXX (note 4).
requirement(
    "land_2",
    kind="outside_cylinder",
    faces=(CylinderFace(spec.SECTION_DIAS[2]),),
    requirements=("dia_ref", "diametral_clearance"),
    fields={
        "at": ([0.0, 0.0, _STEP_Z], ("SECTION_ENDS",)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia_ref": (spec.SECTION_DIAS[2], ("SECTION_DIAS", "MADE_TO_FIT_DIAMETERS")),
        "diametral_clearance": (
            list(spec.T024_BOND_CLEARANCE_MM),
            ("T024_BOND_CLEARANCE_MM", "DRAWING_NOTES"),
        ),
        "mates": ("MHA-DT-03 24T", ("DRAWING_NOTES",)),
        "length_nominal": (_TIP_Z - _STEP_Z, ("SECTION_ENDS",)),
    },
    precision={"dia_ref": _P["Sec2Dia"]},
)
requirement(
    "tip_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), _TIP_Z),),
    requirements=("station",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": _TIP_Z}, ("SECTION_ENDS",)),
        "outward": ([0.0, 0.0, 1.0], (_FRAME,)),
        "station": (_xx(spec.SECTION_KNOBS[2], "Sec2End"), ("SECTION_KNOBS", *_PRINT)),
        "station_nominal": (spec.SECTION_KNOBS[2], ("SECTION_KNOBS",)),
        "station_from": ("collar_seat", ("SECTION_ORIGINS",)),
    },
    precision={"station": _P["Sec2End"]},
)
# The socket (note 3): the .0615 reamer's hole, no band printed (its "dia" is
# the modelled reamer band, for the hole checks), .20 deep at .XX.
requirement(
    "socket",
    kind="hole",
    faces=(
        CylinderFace(spec.SOCKET_DIA, contains_z_mm=_TIP_Z - spec.SOCKET_DEPTH / 2.0, tolerance_mm=0.01),
        PlanarFace((0.0, 0.0, 1.0), spec.SOCKET_FLOOR_STATION + spec.FRONT_STUB),
    ),
    requirements=("dia", "depth"),
    fields={
        "at": ([0.0, 0.0, _TIP_Z], ("SECTION_ENDS",)),
        "axis": ([0.0, 0.0, -1.0], (_FRAME,)),
        "dia": (
            limits(spec.SOCKET_DIA, _P["SocketDia"], spec.SOCKET_DIA_BAND, unit=spec.UNIT),
            ("SOCKET_DIA", "SOCKET_DIA_BAND"),
        ),
        "nominal_dia": (spec.SOCKET_DIA, ("SOCKET_DIA",)),
        "reamer_dia": (spec.SOCKET_DIA, ("SOCKET_DIA", "SOCKET_CALLOUT")),
        "process": ("ream", ("SOCKET_CALLOUT",)),
        "depth": (
            limits(spec.SOCKET_DEPTH, spec.SOCKET_DEPTH_PLACES, unit=spec.UNIT),
            ("SOCKET_DEPTH", "SOCKET_DEPTH_PLACES", ("cone_shaft_land_bands", "UNIT")),
        ),
        "depth_nominal": (spec.SOCKET_DEPTH, ("SOCKET_DEPTH",)),
        "mates": ("MHA-DT-37", ("DRAWING_NOTES",)),
        "diametral_clearance_ref": (
            list(cone_tip_cluster.SPIGOT_BOND_CLEARANCE_MM),
            ((_TIP, "SPIGOT_BOND_CLEARANCE_MM"), "DRAWING_NOTES"),
        ),
    },
    precision={"depth": spec.SOCKET_DEPTH_PLACES},
)
# The keyseat (section A-A): S from its floor to land 1's far side with its
# explicit band, the width a reference (note 1: the key slides in it), the
# end radius's centre from the collar's tip-side face at .XX, the floor
# corners R.004 MAX. ``at`` is the end radius's centre on the floor.
requirement(
    "keyseat",
    kind="keyseat",
    faces=(
        PlanarFace((1.0, 0.0, 0.0), cone_land_key.KEYSEAT_FLOOR_OFFSET_MM),
        PlanarFace((0.0, 1.0, 0.0), -cone_land_key.KEYSEAT_WIDTH_MM / 2.0),
        PlanarFace((0.0, -1.0, 0.0), -cone_land_key.KEYSEAT_WIDTH_MM / 2.0),
        CylinderFace(
            cone_land_key.KEYSEAT_WIDTH_MM,
            contains_z_mm=_COLLAR_END + cone_land_key.KEY_END_SET_MM,
            tolerance_mm=0.01,
        ),
    ),
    requirements=("s", "end_set", "corner_r_max"),
    fields={
        "at": (
            [
                cone_land_key.KEYSEAT_FLOOR_OFFSET_MM,
                0.0,
                _COLLAR_END + cone_land_key.KEY_END_SET_MM,
            ],
            ((_KEY, "KEYSEAT_FLOOR_OFFSET_MM"), (_KEY, "KEY_END_SET_MM"), "COLLAR_END_STATION"),
        ),
        "s": (
            limits(
                cone_land_key.KEYSEAT_S_MM,
                _P["Sec1KeyseatS"],
                cone_land_key.KEYSEAT_S_BAND,
                unit=spec.UNIT,
            ),
            ((_KEY, "KEYSEAT_S_MM"), (_KEY, "KEYSEAT_S_BAND")),
        ),
        "s_nominal": (cone_land_key.KEYSEAT_S_MM, ((_KEY, "KEYSEAT_S_MM"),)),
        "width_ref": (
            cone_land_key.KEYSEAT_WIDTH_MM,
            ((_KEY, "KEYSEAT_WIDTH_MM"), "KEYSEAT_REFERENCES"),
        ),
        "end_set": (
            _xx(cone_land_key.KEY_END_SET_MM, "Sec1KeyseatEndSet"),
            ((_KEY, "KEY_END_SET_MM"), *_PRINT),
        ),
        "end_set_nominal": (cone_land_key.KEY_END_SET_MM, ((_KEY, "KEY_END_SET_MM"),)),
        "end_set_from": ("collar_seat", ("SECTION_ORIGINS",)),
        "end_set_axis": ("z", (_FRAME,)),
        "corner_r_max": (
            cone_land_key.KEYSEAT_FLOOR_CORNER_R_MAX_MM,
            ((_KEY, "KEYSEAT_FLOOR_CORNER_R_MAX_MM"), "KEYSEAT_FLOOR_CORNER_NOTE"),
        ),
        "floor_nominal": (
            cone_land_key.KEYSEAT_FLOOR_OFFSET_MM,
            ((_KEY, "KEYSEAT_FLOOR_OFFSET_MM"),),
        ),
        "key": ("MHA-DT-VN-71", ("DRAWING_NOTES",)),
    },
    precision={"s": _P["Sec1KeyseatS"], "end_set": _P["Sec1KeyseatEndSet"]},
)


SHEET_SCALE = (1.0, 1.0)
SIDE_SCALE = (1, 1)
ISO_SCALE = (1, 2)
# Single sheet: tip-side lengths run directly from the collar's tip-side face.
SHEET_NAMES = ("Shaft Controls",)


# Landscape sheet (0.4318 x 0.2794 m; title block bottom right, x > ~0.216,
# y < ~0.066). Shaft at 1:1 ends at BIG_END_X, leaving the right third for iso
# over section A-A and lower left for notes. Placed from the large end datum so
# tip-length changes move only the tip.
BIG_END_X = 0.2526
SIDE_CENTER = (BIG_END_X - SHAFT_LENGTH / 2000.0, 0.150)
TIP_END_X = BIG_END_X - SHAFT_LENGTH / 1000.0
# Far enough right to clear the collar's two-line callout (~x = 0.330).
ISO_CENTER = (0.373, 0.232)
# At the left frame, as the other part sheets' note blocks: the note lines
# run up to 72 characters before the title block.
NOTES_XY = (0.020, 0.060)
# Temporary end-on donor view: circular profile diameters only import into a
# view facing the circles. Import them here, drag onto the side view, then delete.
DONOR_CENTER = (0.360, 0.090)

# Lengths use one origin per chucking: collar thrust face (x = 0.2096) for
# journal and collar web on tier 1; collar tip-side face for land step and tip
# (#917 R5(a)) baselined below, shortest nearest the part, with overall ref
# lowest above the title block. Web text sits left of its north witness (3.18
# span is too narrow). ShoulderR sits above the 3/8-to-1/4 step, offset right
# of the Ø.2500 line and clear of section A-A's upper arrow.
SIDE_KEEP = {
    "CollarWidth": (0.1740, 0.1355),
    "Sec0End": (0.2311, 0.1355),
    # Shifted right so the ~37 mm " SEE NOTE 2" flag clears section A's lower
    # letter (x <= 0.1409) one tier above it.
    "Sec1End": (0.1620, 0.1275),
    "Sec2End": (0.1464, 0.1195),
    "ShoulderR": (BIG_END_X - SECTION_ENDS[1] / 1000.0 + 0.0124, 0.1640),
    # Keyseat end setback from collar face (.05, #2331). Placed below land 1
    # with arrows outside, clearing the collar web's outside left arrow above
    # and Sec1End's line below.
    "Sec1KeyseatEndSet": (0.1945, 0.1293),
}
OVERALL_REFERENCE_TEXT_XY = (0.1515, 0.0795)
# Approximate character widths at the dimension font and clearance from crossing
# extension lines.
LENGTH_CHAR_WIDTH = 0.0023
# Approximate width of one capital letter in callout/suffix text.
CALLOUT_CHAR_WIDTH = 0.0026
STATION_TEXT_CLEARANCE = 0.002
# Diameters imported on the donor view and dragged onto the side view. Each
# vertical dimension line sits at its text x with text hanging right (~32 mm
# wide), so each x stays inside its land: Ø12.231 off the faced end above the
# extension lines, land 2 one-third back from the tip, land 1 right of it clear
# above section A-A's letter.
SIDE_DIAMETERS = {
    # Just off the faced end so the text hangs right (clear of section A-A on
    # the right) and stays between the journal extension line below and the
    # collar callout above.
    "Sec0Dia": (0.2575, 0.1785),
    "Sec1Dia": (0.1600, 0.1800),
    "Sec2Dia": (BIG_END_X - (2.0 * SECTION_ENDS[2] + SECTION_ENDS[1]) / 3000.0, 0.1785),
    # #914: the collar ring is 3.181 wide, too narrow for a dimension line
    # and two arrows inside it, so the collar alone takes the near-side
    # diametric style: one arrow on the top rim from outside, leader up to
    # the text, nothing drawn inside the ring.
    "CollarDia": (0.2088, 0.1760),
}
NEAR_SIDE_DIAMETERS = ("CollarDia",)
# The collar is the 5/8 bar's OD as supplied (user ruling 2026-09-26), so
# its diameter prints as a reference with the stock statement beside it,
# the U41 plate's form.
REFERENCE_DIAMETERS = ("CollarDia",)
# Sheet width of one diameter text with its stacked band, for the layout test.
DIAMETER_TEXT_WIDTH = 0.032
# One-line suffixes linking land 2 to the bond note and three-place stack
# lengths (including Sec2End, whose .XXX band keeps the shaft tip recessed
# inside T024's bore so T018 butts T024) to the stack note.
STACK_FLAG_SUFFIX = f" SEE NOTE {STACK_NOTE}"
STACK_LENGTHS = ("Sec1End", "Sec2End", "CollarWidth")
DIMENSION_SUFFIXES = {
    **SEAT_MATE_SUFFIXES,
    **{name: STACK_FLAG_SUFFIX for name in STACK_LENGTHS},
}
# Collar callout lines ("5/8 BAR AS SUPPLIED", etc.) are wider than the journal
# land, so _clear_collar_callout lifts the block above the pivot-journal finish
# symbol's measured ink while keeping the leader anchored on the collar rim.
COLLAR_CALLOUT_LINES = ("(Ø5/8 in)", *COLLAR_STOCK_CALLOUT.split("\n"))
COLLAR_CALLOUT_WIDTH = max(len(line) for line in COLLAR_CALLOUT_LINES) * LENGTH_CHAR_WIDTH
# A measured block narrower than this is a misread (a box around the value
# line alone), not a layout: the proof refuses it rather than clearing it.
COLLAR_CALLOUT_MIN_READ = 0.9 * COLLAR_CALLOUT_WIDTH
DONOR_KEEP = {
    name: (DONOR_CENTER[0], DONOR_CENTER[1] - 0.012 * index)
    for index, name in enumerate(SIDE_DIAMETERS)
}
# One step root, one radius dimension (the collar's roots stay sharp, #914,
# their limit in the collar callout).  The journal and land 1 name their
# mates below their diameters.
DIMENSION_CALLOUTS = {
    "CollarDia": COLLAR_STOCK_CALLOUT,
    **SEAT_MATE_CALLOUTS,
}
# Pivot-journal finish symbol (collar callout lifts above its ink); leader
# lands on the top flank PIVOT_FINISH_ATTACH_INSET from the faced end.
PIVOT_FINISH_XY = (0.2400, 0.1800)
PIVOT_FINISH_ATTACH_INSET = 0.020


# Tip end view (*Front looking along -Z) projected left of the side view at
# sheet scale on the shared axis (no label needed). SocketDia imports here
# facing its circle, placed up-left (~43 mm wide) clear of the left frame and
# land 2's diameter line. TIP_END_VIEW_GAP keeps 12 mm between axis overrun and
# the collar's Ø5/8 circle.
TIP_END_VIEW_GAP = 0.020
TIP_END_VIEW_CENTER = (TIP_END_X - TIP_END_VIEW_GAP, SIDE_CENTER[1])
TIP_END_VIEW_KEEP = {"SocketDia": (0.033, 0.185)}
SOCKET_CALLOUTS = {"SocketDia": SOCKET_CALLOUT}


class DSection(NamedTuple):
    """The keyed land's section: the station its cutting line crosses on the
    side view, how far the line reaches either side of the axis, where the
    removed section stands, and its own scale."""

    land: int
    label: str
    station_mm: float
    reach: float
    centre: tuple[float, float]
    scale: tuple[int, int]


# Land 1 keyseat section A-A (owner decision 2026-11-09, C1 keyed, PR #1992):
# cut-only 2:1 cross section right of the side view under the iso. Cut sits
# A_CUT_FROM_STEP_MM north of land 1's step (left of Ø9.525, arrows clear of
# ShoulderR); 15 mm cutting-line reach keeps the lower letter clear under land 1.
# Prints Sec1KeyseatS above the cut and Sec1KeyseatWidth on the +X keyseat side.
A_CUT_FROM_STEP_MM = 31.0
# Far enough right that Sec1KeyseatS clears Sec0Dia's wide MHA-DT-05 row while
# Sec1KeyseatWidth stays inside the right frame.
A_SECTION_CENTRE_X = 0.3451
D_SECTIONS = (
    DSection(1, "A", SECTION_ENDS[1] - A_CUT_FROM_STEP_MM, 0.0150, (A_SECTION_CENTRE_X, 0.165), (2, 1)),
)
# The dimensions each section prints; the first is centred over its section
# (A-A's S shifted at build time, below).
SECTION_DIMENSION_NAMES = {
    KEYED_LAND: ("Sec1KeyseatS", "Sec1KeyseatWidth"),
}
D_SECTION_KEEP = {
    SECTION_DIMENSION_NAMES[section.land][0]: (section.centre[0], section.centre[1] + 0.017)
    for section in D_SECTIONS
}
# Shift S away from the keyseat with inside arrows (swDimArrowsInside) so the
# vertical keyseat-width line clears S's text and dimension line, while S stays
# right of the Ø.4825 block.
KEYSEAT_S_SHIFT = 0.0070
# Lift S to compensate for the NOTE flag row above its centered text block,
# keeping S clear above the section face and below the iso.
KEYSEAT_S_FLAG_LIFT = 0.0030
ARROWS_INSIDE = 0  # swDimensionArrowsSide_e.swDimArrowsInside
# Keyseat width text (~46 mm wide, extending right of its vertical line) sits
# centered in the ~14.6 mm band between section A-A's S block and the iso above
# (PR #2331).
KEYSEAT_WIDTH_RISE = 0.0283
# Land-note flag above Sec1KeyseatS (an after-suffix would cross the keyseat
# width line). Must be single-line: SolidWorks drops line breaks in above text.
SECTION_ABOVE_CALLOUTS = {"Sec1KeyseatS": f"NOTE {LAND_NOTE}"}
# The keyseat's floor-corner limit (KEYSEAT_FLOOR_CORNER_NOTE): a one-row
# leader note whose tip is the keyseat's lower floor corner on A-A, its text
# right of the section at the corner's height, over the SECTION A-A caption
# (top ~0.153) and under the keyseat width's shelf (y 0.1888), inside the
# frame.
KEYSEAT_CORNER_NOTE_OFFSET = (0.008, 0.004)


def _set_dimension_suffixes(
    adapter: Any, annotations: Iterable[Any], suffixes: Mapping[str, str]
) -> None:
    """Write each named dimension's native suffix (after its value and band,
    on its one line) and read it back; the value stays the model's."""
    remaining = dict(suffixes)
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


# Approximate "SECTION A-A / SCALE 2 : 1" caption box, hung SECTION_CAPTION_GAP
# under section ink.
SECTION_CAPTION_SIZE = (0.046, 0.017)
SECTION_CAPTION_GAP = 0.003
# Caption placement snap tolerance (SolidWorks note extents quantize by ~0.3 mm
# across seats; the layout proof still checks the actual placed box).
CAPTION_SETTLE_M = 0.0006
# swAnnotationType_e.swCenterMarkSym: deleted on full sections so only the cut
# face prints.
_CENTER_MARK_ANNOTATION = 13
# An arrowhead's half-width across its shaft (the audit's 12.1 x 3.4 mm head).
SECTION_ARROW_HALF_WIDTH = 0.0017
if tuple(section.land for section in D_SECTIONS) != (KEYED_LAND,):
    raise AssertionError("the keyed land, and only it, takes a section")


@_telemetry.traced("drawing.cylindrical_face_scan")
def _cylindrical_face(adapter: Any, view: Any, diameter_mm: float) -> Any:
    """Return the visible cylindrical face for one shaft diameter."""
    candidates: list[tuple[float, Any]] = []
    for face in visible_view_entities(view, 3, label="gear-shaft side faces"):
        face = _early_bound(face, "IFace2")
        surface = face.GetSurface()
        if surface is None:
            continue
        surface = _early_bound(surface, "ISurface")
        if not surface.IsCylinder():
            continue
        radius_mm = float(surface.CylinderParams[6]) * 1000.0
        candidates.append((radius_mm, face))
    if not candidates:
        raise RuntimeError("side view has no visible cylindrical faces")
    target_radius = diameter_mm / 2.0
    radius_mm, face = min(candidates, key=lambda item: abs(item[0] - target_radius))
    if abs(radius_mm - target_radius) > 0.01:
        raise RuntimeError(
            f"no cylindrical face matches radius {target_radius:.4f} mm; "
            f"nearest is {radius_mm:.4f} mm"
        )
    return face


@_telemetry.traced("drawing.end_face_circle", label_param="label")
def _end_circle(view: Any, *, station_mm: float, diameter_mm: float, label: str) -> Any:
    """The one visible end-face circle (or arc) at ``station_mm`` of ``diameter_mm``.

    The journal's circle also stands at the collar face and the socket's
    mouth on the tip face, so the pick is by station AND diameter.  The
    station is matched on |z|: the shaft runs along model Z from the front face, and the sign of
    that axis is the part's, not an assumption made here.
    """
    matches: list[Any] = []
    for raw in visible_view_entities(view, 1, label=f"{label} edges"):
        curve = _early_bound(raw, "IEdge").GetCurve()
        if curve is None:
            continue
        curve = _early_bound(curve, "ICurve")
        if not curve.IsCircle():
            continue
        params = tuple(float(value) for value in curve.CircleParams)
        if abs(abs(params[2]) * 1000.0 - station_mm) > 1e-3:
            continue
        if abs(params[6] * 2000.0 - diameter_mm) > 1e-3:
            continue
        matches.append(raw)
    if len(matches) != 1:
        raise RuntimeError(
            f"{label}: {len(matches)} end-face circles at z {station_mm:g} "
            f"of Ø{diameter_mm:g}, expected 1"
        )
    return matches[0]


def _add_overall_reference(adapter: Any, side: Any) -> Any:
    """Dimension front stub to tip as a REFERENCE (#917 R5 (a)).

    The journal and the collar web chain the front stub to the collar's
    tip-side face, the tip is a station from that face (rule 11, round 6), so
    the overall is the read-only sum of the three: a sheet-derived dimension
    between the two end faces, parenthesized, with the places the spec hands
    over, and its value proved against the part.
    """
    front = _end_circle(
        side, station_mm=0.0, diameter_mm=SECTION_DIAS[0], label="front end face"
    )
    tip = _end_circle(
        side,
        station_mm=SHAFT_LENGTH,
        diameter_mm=SECTION_DIAS[-1],
        label="tip end face",
    )
    display = add_edge_dimension(
        adapter,
        side,
        p0=(0.0, 0.0),
        p1=(0.0, 0.0),
        text_xy=OVERALL_REFERENCE_TEXT_XY,
        label="front-to-tip overall",
        orientation="horizontal",
        entities=(front, tip),
    )
    display = _early_bound(display, "IDisplayDimension")
    measured = abs(
        float(_early_bound(display.GetDimension2(0), "IDimension").SystemValue)
    )
    if abs(measured * 1000.0 - SHAFT_LENGTH) > 1e-4:
        raise RuntimeError(
            f"front-to-tip overall measured {measured * 1000.0:.4f} mm, "
            f"expected {SHAFT_LENGTH:.4f}"
        )
    set_reference_dimension(
        adapter, display.GetAnnotation(), label="front-to-tip overall reference"
    )
    display.SetPrecision3(DRAWING_REFERENCE_PRECISION, -1, -1, -1)
    if int(display.GetPrimaryPrecision2()) != DRAWING_REFERENCE_PRECISION:
        raise RuntimeError("front-to-tip overall reference precision did not persist")
    return display


# A centreline runs a short way past the part it marks.
AXIS_OVERRUN = 0.003


def _add_shaft_axis(adapter: Any, view: Any) -> None:
    """Draw the shaft axis end to end as ONE sheet centreline.

    A face-derived centreline (``add_view_centerline``) stops at its own land,
    so the first sheet showed an axis under the journal only (review
    2026-09-23), and ``InsertCenterLine2`` returned nothing for the third land
    (Ø6.35) on the farm (run 772bf5f3), after the first two had succeeded.
    So the axis is sketched on the sheet, as the swing platform's cone axis
    is: through the projected axis the finish leaders already attach to,
    checked against the view outline's mid-height, and AXIS_OVERRUN past each
    end face.
    """
    big_end_x = SIDE_CENTER[0] + SHAFT_LENGTH / 2000.0
    tip_end_x = big_end_x - SHAFT_LENGTH / 1000.0
    axis_y = SIDE_CENTER[1]
    outline = tuple(float(value) for value in view.GetOutline())
    if abs(0.5 * (outline[1] + outline[3]) - axis_y) > 0.0005:
        raise RuntimeError(
            f"side view outline {outline!r} is not centred on the axis y={axis_y}"
        )
    drawing = _early_bound(adapter.currentModel, "IDrawingDoc")
    drawing.EditSheet()
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    centerline = manager.CreateCenterLine(
        tip_end_x - AXIS_OVERRUN, axis_y, 0.0, big_end_x + AXIS_OVERRUN, axis_y, 0.0
    )
    if centerline is None:
        raise RuntimeError("failed to sketch the shaft axis centreline")
    # Force black (COLORREF 0) so the sheet sketch line does not print blue.
    segment = _early_bound(centerline, "ISketchSegment")
    segment.Color = 0
    if int(segment.Color) != 0:
        raise RuntimeError("shaft axis centreline colour did not persist")
    adapter.currentModel.ClearSelection2(True)
    adapter.currentModel.EditRebuild3()


def _move_dimension(
    adapter: Any,
    annotation: Any,
    target: Any,
    text_xy: tuple[float, float],
    *,
    source_view: Any,
) -> Any:
    """Move, never copy, a fitted model dimension and verify its new owner."""
    name = dimension_name(adapter, annotation)
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    if not ddoc.ActivateView(view_name(adapter, source_view)):
        raise RuntimeError(f"{name}: failed to activate source dimension view")
    draw.ClearSelection2(True)
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    selection_name = str(display.GetNameForSelection() or "")
    if not selection_name or not draw.Extension.SelectByID2(
        selection_name, "DIMENSION", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(
            f"failed to select model dimension {name}: {selection_name!r}"
        )
    ddoc.DragModelDimension(view_name(adapter, target), 2, text_xy[0], text_xy[1], 0.0)
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    annotations = [
        _early_bound(item, "IAnnotation")
        for item in (_early_bound(target, "IView").GetAnnotations() or ())
    ]
    matches = [item for item in annotations if dimension_name(adapter, item) == name]
    if len(matches) != 1:
        raise RuntimeError(f"{name}: native dimension did not move into target view")
    return matches[0]


def _collar_callout_dy(text: Box, finish: Box, finish_leader: Sequence[Segment]) -> float:
    """How far to lift the collar callout so its text clears the pivot-journal
    finish from above: the symbol and every leader run under the text's span.

    Only up: the collar diameter's dimension line stands at its text's left
    edge, so a sideways move drags that line off the ring and its extension
    lines along the rim (mha014-1 moved it 74 mm left, onto land 1's
    Ø9.525 text)."""
    left, right = text[0] - CLEAR_GAP_M, text[2] + CLEAR_GAP_M
    under = [finish[3]] if finish[0] < right and left < finish[2] else []
    under += [
        max(a[1], b[1])
        for a, b in finish_leader
        if min(a[0], b[0]) < right and left < max(a[0], b[0])
    ]
    return max([0.0] + [top + CLEAR_GAP_M + PLACE_SETTLE_M - text[1] for top in under])


def _display_text_box(display_data: Any, label: str) -> Box:
    """An annotation's rendered text block: every text item its display data
    draws (a dimension's value, stacked band and callout lines; a note's
    rows), boxed by the layout audit's estimator, since no API returns a
    text's width.  Lines (a leader, a dimension line) are not text."""
    data = _early_bound(display_data, "IDisplayData")
    boxes = []
    for index in range(int(data.GetTextCount())):
        anchor = [float(value) for value in data.GetTextPositionAtIndex(index)]
        reference = int(data.GetTextRefPositionAtIndex(index))
        box = estimate_text_box(
            str(data.GetTextAtIndex(index) or ""),
            anchor=(anchor[0], anchor[1]),
            height=float(data.GetTextHeightAtIndex(index)),
            reference=reference if 0 <= reference <= 5 else 0,
            angle=float(data.GetTextAngleAtIndex(index)),
        )
        if box is not None:
            boxes.append(box)
    if not boxes:
        raise RuntimeError(f"{label} draws no text to measure")
    return (
        min(box.xmin for box in boxes),
        min(box.ymin for box in boxes),
        max(box.xmax for box in boxes),
        max(box.ymax for box in boxes),
    )


def _dimension_text_box(annotation: Any, label: str) -> Box:
    """A dimension's rendered text block (``_display_text_box``)."""
    annotation = _early_bound(annotation, "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    return _display_text_box(display.GetDisplayData(), label)


def _collar_text(adapter: Any, collar: Any, label: str) -> tuple[Any, Box]:
    """The collar callout's ink and its whole text block, refusing a misread.

    ``callout_ink`` boxes the text from its shoulder; the text positions widen
    that box to every line, so a stock line hung below the shoulder counts.
    """
    ink = callout_ink(adapter, collar, label=label)
    points = dimension_text_points(collar)
    xs = [ink.text[0], ink.text[2], *(x for x, _y in points)]
    ys = [ink.text[1], ink.text[3], *(y for _x, y in points)]
    text = (min(xs), min(ys), max(xs), max(ys))
    if text[2] - text[0] < COLLAR_CALLOUT_MIN_READ:
        raise RuntimeError(
            f"{label} read {text[2] - text[0]:.4f} m wide, under the "
            f"{COLLAR_CALLOUT_MIN_READ:.4f} its widest line needs: a misread"
        )
    return ink, text


@_telemetry.traced("drawing.collar_callout_clear")
def _clear_collar_callout(
    adapter: Any, collar: Any, finish: Any, dimensions: Mapping[str, Any]
) -> None:
    """Lift the collar's stock callout above the pivot-journal finish, then
    prove it from measured ink: its dimension line still on the ring, its
    text clear of the symbol and of every other dimension's text, its leader
    through none of them, no finish leader or dimension line by its text,
    and inside the frame."""
    label = "collar stock callout"
    rebuild_drawing(adapter, label=f"measure {label}")
    finish_annotation = finish.GetAnnotation()
    finish_box = gdt_box(adapter, finish_annotation, label="pivot journal finish")
    finish_leader = leader_segments(finish_annotation)
    _telemetry.info(f"pivot journal finish leader: {finish_leader}")
    _ink, placed = _collar_text(adapter, collar, label)
    dy = _collar_callout_dy(placed, finish_box, finish_leader)
    if dy:
        move_annotation(adapter, collar, 0.0, dy, label=label)
    ink, text = _collar_text(adapter, collar, label)
    if abs(text[0] - placed[0]) > PLACE_SETTLE_M:
        raise RuntimeError(
            f"{label} moved sideways ({placed[0]:.4f} -> {text[0]:.4f}): its "
            "dimension line left the collar ring"
        )
    neighbours = {"pivot journal finish": finish_box}
    lines = {"pivot journal finish": finish_leader}
    for name, dimension in dimensions.items():
        neighbours[name] = _dimension_text_box(dimension, name)
        lines[name] = dimension_segments(dimension)
    require_clear(label, text, neighbours)
    require_leader_clear(ink, neighbours)
    near = [
        name
        for name, segments in lines.items()
        if any(distance_to_box(segment, text) < CLEAR_GAP_M for segment in segments)
    ]
    if near:
        raise RuntimeError(f"{near} lines run by the {label} {text}")
    require_inside(label, text, sheet_region(adapter))
    _telemetry.success(
        f"{label} lifted {dy:.4f} m, clear of the pivot journal finish and "
        f"{len(dimensions)} dimensions"
    )


def _prepare_d_section(adapter: Any, view: Any, section: DSection) -> None:
    """Keep only the D's cut face, at the section's own independent scale."""
    bound = _early_bound(view, "IView")
    bound.UseParentScale = False
    bound.UseSheetScale = 0
    bound.ScaleRatio = double_array([float(section.scale[0]), float(section.scale[1])])
    cut = _early_bound(bound.GetSection(), "IDrSection")
    # R2026x declares SetDisplayOnlySurfaceCut as a void setter; only its
    # dedicated bool getter may be truth-tested.
    cut.SetDisplayOnlySurfaceCut(True)
    rebuild_drawing(adapter, label=f"section {section.label} cut face and scale")
    ratio = tuple(float(value) for value in bound.ScaleRatio)
    if (
        bool(bound.UseParentScale)
        or int(bound.UseSheetScale) != 0
        or not math.isclose(ratio[0] / ratio[1], section.scale[0] / section.scale[1])
    ):
        raise RuntimeError(f"section {section.label} scale did not persist: {ratio}")
    if not bool(cut.GetDisplayOnlySurfaceCut()):
        raise RuntimeError(f"section {section.label} kept geometry beyond the cut")
    if bool(cut.GetPartialSection()):
        raise RuntimeError(f"section {section.label} is a partial section")


class NoteInk(NamedTuple):
    """A leader note's text block (no leader) and its leader's runs."""

    text: Box
    leader: tuple[Segment, ...]


class PlacedSection(NamedTuple):
    """The built section and the ink its layout proof measures."""

    section: DSection
    view: Any
    face: Box
    dimensions: tuple[Any, ...]
    caption: Box
    # Leader notes the section owns (A-A's keyseat corner note), by name.
    notes: Mapping[str, NoteInk]


def _axis_sign(adapter: Any, side: Any) -> int:
    """+1 when stations run along model +Z, -1 along -Z, read off the side view.

    A station is measured from the front face (the big end, sheet x
    BIG_END_X) toward the tip, leftward on the sheet.  The part owns the sign
    of its axis (``_end_circle`` matches |z|), so it is measured here, and a
    front face projecting anywhere but the big end fails before a cut is drawn
    on a wrong station."""
    front, along = model_points_in_view(
        adapter,
        side,
        ((0.0, 0.0, 0.0), (0.0, 0.0, 0.001)),
        label="shaft axis direction",
        names=("front face", "1 mm along +Z"),
    )
    step = along[0] - front[0]
    if (
        abs(front[0] - BIG_END_X) > 5e-4
        or abs(front[1] - SIDE_CENTER[1]) > 5e-4
        or abs(abs(step) - 0.001 * SIDE_SCALE[0] / SIDE_SCALE[1]) > 1e-6
        or abs(along[1] - front[1]) > 1e-6
    ):
        raise RuntimeError(
            f"the side view does not run the axis along sheet x from the big end: "
            f"front face {front}, 1 mm along +Z {along}"
        )
    return 1 if step < 0 else -1


def _station_point(
    station_mm: float, offset: float, sign: int
) -> tuple[float, float, float]:
    """The model point ``offset`` metres off the axis, in the side view's
    plane (model Y), at ``station_mm`` from the front face."""
    return (0.0, offset, sign * station_mm / 1000.0)


def _note_box(note: Any) -> Box:
    extent = tuple(float(value) for value in note.GetExtent())
    return (extent[0], extent[1], extent[3], extent[4])


def _caption_anchor(box: Box) -> tuple[float, float]:
    """A caption box's top centre."""
    return ((box[0] + box[2]) / 2.0, box[3])


def _place_view_caption(
    adapter: Any,
    view: Any,
    target: tuple[float, float],
    *,
    label: str,
) -> Box:
    """Move a view's native caption so its box's top centre lands on
    ``target``, its linked fields intact, and return the measured box.

    The caption's position is not its box, so the move is measured
    (``INote.GetExtent``), as draw_cone_swing_platform places its labels.
    The sheet scale is pinned first; finalization re-applying it must not
    move a dynamic caption after this readback."""
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    sheet = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
    if not sheet.SetScale(*SHEET_SCALE, False, False):
        raise RuntimeError(f"cannot pin sheet scale before {label} placement")
    notes = tuple(_read_member(_early_bound(view, "IView"), "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native {label}, found {len(notes)} notes")
    note = _early_bound(notes[0], "INote")
    linked = str(note.PropertyLinkedText or "")
    if not linked:
        raise RuntimeError(f"{label} carries no linked view fields")
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    for _attempt in range(4):
        box = _note_box(note)
        point = _caption_anchor(box)
        error = (target[0] - point[0], target[1] - point[1])
        if max(abs(error[0]), abs(error[1])) < CAPTION_SETTLE_M:
            break
        x, y, z = (float(value) for value in annotation.GetPosition())
        if not annotation.SetPosition2(x + error[0], y + error[1], z):
            raise RuntimeError(f"failed to move the {label}")
        rebuild_drawing(adapter, label=f"place {label}")
    else:
        raise RuntimeError(
            f"{label} stayed at {box}, its top centre requested at {target}"
        )
    if str(note.PropertyLinkedText or "") != linked:
        raise RuntimeError(f"{label} lost its linked view fields")
    _telemetry.info(f"{label}: top centre at {target}, box {box}")
    return box


def _delete_centre_mark(adapter: Any, view: Any, section: DSection) -> None:
    """Delete the section's centre mark, if SolidWorks gave it one, and read
    none back (a full section gets one)."""
    label = f"section {section.label} centre mark"
    iview = _early_bound(view, "IView")
    marks = tuple(iview.GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ())
    if not marks:
        _telemetry.info(f"{label}: none drawn")
        return
    if len(marks) != 1:
        raise RuntimeError(f"expected at most one {label}, found {len(marks)}")
    draw = adapter.currentModel
    draw.ClearSelection2(True)
    if not _early_bound(marks[0], "IAnnotation").Select2(False, 0):
        raise RuntimeError(f"cannot select {label}")
    draw.EditDelete()  # VT_VOID: the re-read below is the proof
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label=f"delete {label}")
    left = tuple(iview.GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ())
    if left:
        raise RuntimeError(f"{label} survived deletion ({len(left)} left)")
    _telemetry.info(f"{label}: deleted")


def _cut_endpoints(
    adapter: Any, parent: Any, section: DSection, sign: int
) -> tuple[tuple[float, float], tuple[float, float]]:
    """The cutting line's sheet endpoints on the side view, bottom first:
    drawn upward, the arrows look toward the big end."""
    offset = section.reach * SIDE_SCALE[1] / SIDE_SCALE[0]
    first, second = model_points_in_view(
        adapter,
        parent,
        (
            _station_point(section.station_mm, -offset, sign),
            _station_point(section.station_mm, offset, sign),
        ),
        label=f"section {section.label} cutting line",
        names=("one end", "other end"),
    )
    return (first, second) if first[1] < second[1] else (second, first)


@_telemetry.traced("drawing.d_sections")
def _add_d_sections(adapter: Any, side: Any, sign: int) -> list[PlacedSection]:
    """Cut the keyed land across and print its keyseat in the section, its
    centre mark deleted and its caption hung under it.

    ``curate_view_dimensions`` fails the build if a section's dimensions
    do not arrive, so every cut on the sheet carries its size."""
    placed = []
    for section in D_SECTIONS:
        start, end = _cut_endpoints(adapter, side, section, sign)
        view = create_section_view(
            adapter,
            side,
            line_start=start,
            line_end=end,
            view_xy=section.centre,
            section_label=section.label,
            scale=section.scale,
            partial=False,
            label=f"land {section.land} section",
        )
        _prepare_d_section(adapter, view, section)
        names = SECTION_DIMENSION_NAMES[section.land]
        keep = {names[0]: D_SECTION_KEEP[names[0]]}
        if section.land == KEYED_LAND:
            keyseat_x = _keyseat_side_x(adapter, view, section, sign)
            s_x, s_y = keep[names[0]]
            away = -math.copysign(KEYSEAT_S_SHIFT, keyseat_x - section.centre[0])
            keep[names[0]] = (s_x + away, s_y + KEYSEAT_S_FLAG_LIFT)
            keep[names[1]] = (keyseat_x, section.centre[1] + KEYSEAT_WIDTH_RISE)
        dimensions = curate_view_dimensions(
            adapter,
            view,
            keep=keep,
            view_label=f"section {section.label}",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        )
        by_name = {dimension_name(adapter, dimension): dimension for dimension in dimensions}
        kept = tuple(by_name[name] for name in names)
        _delete_centre_mark(adapter, view, section)
        face = _section_face(adapter, view, section, sign)
        caption = _place_view_caption(
            adapter,
            view,
            (section.centre[0], face[1] - SECTION_CAPTION_GAP),
            label=f"section {section.label} caption",
        )
        # Keyseat width prints as a reference; suffix below closes the paren.
        for name, dimension in zip(names, kept):
            if name in KEYSEAT_REFERENCES:
                set_reference_dimension(
                    adapter,
                    dimension,
                    label=f"section {section.label} {name} reference",
                )
        _set_dimension_suffixes(
            adapter,
            kept,
            {
                name: text
                for name, text in KEYSEAT_MATE_SUFFIXES.items()
                if name in names
            },
        )
        notes: dict[str, NoteInk] = {}
        if section.land == KEYED_LAND:
            set_dimension_callouts(
                adapter,
                [kept[0]],
                {names[0]: SECTION_ABOVE_CALLOUTS[names[0]]},
                location="above",
            )
            _set_arrows_inside(kept[0], f"section {section.label} {names[0]}")
            rebuild_drawing(adapter, label=f"section {section.label} arrows inside")
            notes[f"section {section.label} keyseat corner note"] = _add_keyseat_corner_note(
                adapter, view, section, sign
            )
        placed.append(PlacedSection(section, view, face, kept, caption, notes))
    return placed


def _add_keyseat_corner_note(adapter: Any, view: Any, section: DSection, sign: int) -> NoteInk:
    """The keyseat's floor corners on A-A: a leader note, owned by the
    section, its tip on the floor corner that projects lower on the sheet.

    Returns the note's text block and its leader, apart: ``INote.GetExtent``
    boxes the leader too, and its tip lies inside the face by design, so the
    extent could never clear the face (Codjiflo review of #3841, round 2).
    The section layout proof holds the text inside the frame and clear of its
    neighbours, and the leader off every neighbour but the face it points at."""
    floor = cone_land_key.KEYSEAT_FLOOR_OFFSET_MM / 1000.0
    half = cone_land_key.KEYSEAT_WIDTH_MM / 2000.0
    corners = model_points_in_view(
        adapter,
        view,
        tuple((floor, side * half, sign * section.station_mm / 1000.0) for side in (-1.0, 1.0)),
        label=f"section {section.label} keyseat floor corners",
    )
    tip = min(corners, key=lambda xy: xy[1])
    text_xy = (tip[0] + KEYSEAT_CORNER_NOTE_OFFSET[0], tip[1] + KEYSEAT_CORNER_NOTE_OFFSET[1])
    label = f"section {section.label} keyseat floor corner note"
    note = add_leader_note(
        adapter,
        KEYSEAT_FLOOR_CORNER_NOTE,
        text_xy=text_xy,
        attach_xy=(tip[0], tip[1]),
        view=view,
        label=label,
    )
    annotation = _early_bound(_early_bound(note, "INote").GetAnnotation(), "IAnnotation")
    text = _display_text_box(annotation.GetDisplayData(), label)
    leader = tuple(leader_segments(annotation))
    if not leader:
        raise RuntimeError(f"{label}: the note's leader is unreadable")
    _telemetry.info(
        f"keyseat corner note: tip={tip!r} text_xy={text_xy!r} text={text!r} "
        f"leader={leader!r} extent={tuple(note.GetExtent() or ())!r}"
    )
    return NoteInk(text, leader)


def _set_arrows_inside(raw: Any, label: str) -> None:
    """Put a dimension's arrows inside its extension lines and read it back."""
    annotation = _early_bound(raw, "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    display.ArrowSide = ARROWS_INSIDE
    if int(display.ArrowSide) != ARROWS_INSIDE:
        raise RuntimeError(f"{label}: arrows did not move inside")


def _keyseat_side_x(adapter: Any, view: Any, section: DSection, sign: int) -> float:
    """Sheet x of the land's +X edge on its section, where the keyseat is
    (the section states which side)."""
    (keyseat,) = model_points_in_view(
        adapter,
        view,
        ((SECTION_DIAS[section.land] / 2000.0, 0.0, sign * section.station_mm / 1000.0),),
        label=f"section {section.label} keyseat side",
    )
    return keyseat[0]


def _section_face(adapter: Any, view: Any, section: DSection, sign: int) -> Box:
    """The land's cut face on its section, boxed round the land's full circle.

    A section's outline is no measure of its ink: SolidWorks boxes the whole
    part's depth (the Ø15.9 collar) and the cutting line's length, plus 5.6
    mm (leaf 20260929T212933Z-1-e35ef0ba: a section's outline ran 29 mm either
    side of its 9.5 mm face, past the right border).  The face is centred on the
    axis, which must stand where the layout put the section."""
    (centre,) = model_points_in_view(
        adapter,
        view,
        (_station_point(section.station_mm, 0.0, sign),),
        label=f"section {section.label} axis",
    )
    if math.dist(centre, section.centre) > 0.001:
        raise RuntimeError(
            f"section {section.label} centres its face at {centre}, not {section.centre}"
        )
    half = SECTION_DIAS[section.land] / 2000.0 * section.scale[0] / section.scale[1]
    return (centre[0] - half, centre[1] - half, centre[0] + half, centre[1] + half)


def _section_line_ink(view: Any) -> dict[str, dict[str, Box]]:
    """Each cutting line a view carries: its two arrows and two letters as
    boxes, by section letter.  ``GetArrowInfo`` gives each arrow's start and
    end, ``GetTextInfo`` each letter's upper-left corner, both on the sheet;
    a letter is boxed one character height square (the audit's 6.35 mm "A"
    measured 5.9 wide)."""
    ink: dict[str, dict[str, Box]] = {}
    for raw in _read_member(_early_bound(view, "IView"), "GetSectionLines") or ():
        cut = _early_bound(raw, "IDrSection")
        name = str(cut.GetLabel())
        height = float(_early_bound(cut.GetTextFormat(), "ITextFormat").CharHeight)
        arrows = [float(value) for value in cut.GetArrowInfo() or ()]
        texts = [float(value) for value in cut.GetTextInfo() or ()]
        if len(arrows) != 12 or len(texts) != 6:
            raise RuntimeError(f"section line {name}: arrows {arrows}, letters {texts}")
        pad = SECTION_ARROW_HALF_WIDTH
        boxes: dict[str, Box] = {}
        for index, base in enumerate((0, 6), start=1):
            x0, y0, x1, y1 = (
                arrows[base],
                arrows[base + 1],
                arrows[base + 3],
                arrows[base + 4],
            )
            boxes[f"section {name} arrow {index}"] = (
                min(x0, x1) - pad,
                min(y0, y1) - pad,
                max(x0, x1) + pad,
                max(y0, y1) + pad,
            )
        for index, base in enumerate((0, 3), start=1):
            x, y = texts[base], texts[base + 1]
            boxes[f"section {name} letter {index}"] = (x, y - height, x + height, y)
        _telemetry.info(f"section line {name} ink: {boxes}")
        ink[name] = boxes
    return ink


def _union(boxes: Iterable[Box]) -> Box:
    boxes = list(boxes)
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def _view_outline(view: Any) -> Box:
    return tuple(float(value) for value in _early_bound(view, "IView").GetOutline())


def _land_boxes(adapter: Any, view: Any, sign: int, *, label: str) -> dict[str, Box]:
    """Each gear land's silhouette on ``view``, clipped to its outline."""
    outline = _view_outline(view)
    starts = (COLLAR_END_STATION, *SECTION_ENDS[1:-1])
    boxes = {}
    for land, start in enumerate(starts, start=KEYED_LAND):
        radius = SECTION_DIAS[land] / 2000.0
        corners = model_points_in_view(
            adapter,
            view,
            (
                _station_point(start, -radius, sign),
                _station_point(SECTION_ENDS[land], radius, sign),
            ),
            label=f"{label} land {land}",
        )
        box = (
            max(min(x for x, _ in corners), outline[0]),
            max(min(y for _, y in corners), outline[1]),
            min(max(x for x, _ in corners), outline[2]),
            min(max(y for _, y in corners), outline[3]),
        )
        if box[0] < box[2] and box[1] < box[3]:
            boxes[f"{label} land {land}"] = box
    return boxes


def _require_apart(groups: Mapping[str, Mapping[str, Box]]) -> None:
    """Every box of each group clear of every box of every other group."""
    names = list(groups)
    for index, name in enumerate(names):
        others = {
            box_name: box
            for other in names[index + 1 :]
            for box_name, box in groups[other].items()
        }
        for box_name, box in groups[name].items():
            require_clear(box_name, box, others)


@_telemetry.traced("drawing.section_layout_proof")
def _prove_section_layout(
    adapter: Any,
    *,
    side: Any,
    tip_end: Any,
    iso: Any,
    sections: Sequence[PlacedSection],
    dimensions: Mapping[str, Any],
    sign: int,
) -> None:
    """Prove from measured ink what the codex review of #1128 found broken:
    every section, caption, cutting line, the tip end view and the pictorial
    inside the frame and off the title block; the cutting line's arrows and
    letters clear of each other, of every dimension text and of the lands;
    and each section's caption and dimensions clear of its neighbours."""
    region = sheet_region(adapter)
    template = DRAWING_TEMPLATES[SPEC.layout]
    keep_out = {
        "title block": (
            template.title_block_left_m,
            0.0,
            template.width_m,
            template.title_block_top_m,
        )
    }
    texts = {
        name: _dimension_text_box(annotation, name)
        for name, annotation in dimensions.items()
    }
    side_lines = _section_line_ink(side)
    expected = sorted(s.label for s in D_SECTIONS)
    if sorted(side_lines) != expected:
        raise RuntimeError(
            f"cutting lines: side view {sorted(side_lines)}; expected {expected}"
        )
    groups: dict[str, dict[str, Box]] = {}
    # Each section leader note's leader and the boxes of its own section it
    # must stay off (all but the face its tip lands on and its own text).
    leaders: dict[str, tuple[tuple[Segment, ...], dict[str, Box]]] = {}
    for placed in sections:
        label = f"section {placed.section.label}"
        if _early_bound(placed.view, "IView").GetAnnotationsByType(
            _CENTER_MARK_ANNOTATION
        ):
            raise RuntimeError(
                f"{label} carries a centre mark again after its deletion"
            )
        texts_in_section = {
            f"{label} dimension {index}": _dimension_text_box(
                dimension, f"{label} dimension {index}"
            )
            for index, dimension in enumerate(placed.dimensions, start=1)
        }
        cell = {
            f"{label} face": placed.face,
            f"{label} dimension 1": texts_in_section[f"{label} dimension 1"],
            f"{label} caption": placed.caption,
        }
        if placed.section.land == KEYED_LAND:
            # A-A's S and its NOTE flag above it stand over the face; as one
            # box with the face they would reach up beside the width's row.
            # So S rides on its own, clear of the face and of the width.
            del cell[f"{label} dimension 1"]
        # A-A's keyseat width rides above the section (KEYSEAT_WIDTH_RISE):
        # its own box, clear of every other group, not part of A's cell.
        riders = {
            name: box for name, box in texts_in_section.items() if name not in cell
        }
        # The section's own leader notes (A-A's keyseat corner note) ride the
        # same way: their text inside the frame, off the face, its dimensions,
        # caption and every other group (Codjiflo review of #3841).  The
        # leader ends on the face by design, so only the text box rides; the
        # leader is held off everything else below.
        for name, ink in placed.notes.items():
            require_clear(
                name,
                ink.text,
                {f"{label} face": placed.face, f"{label} caption": placed.caption, **riders},
            )
        riders.update({name: ink.text for name, ink in placed.notes.items()})
        if placed.section.land == KEYED_LAND:
            s_name = f"{label} dimension 1"
            require_clear(
                s_name,
                riders[s_name],
                {
                    f"{label} face": placed.face,
                    **{name: box for name, box in riders.items() if name != s_name},
                },
            )
        require_clear(
            f"{label} caption",
            placed.caption,
            {
                name: box
                for name, box in (*cell.items(), *riders.items())
                if name != f"{label} caption"
            },
        )
        groups[label] = {label: _union(cell.values()), **riders}
        leaders.update(
            {
                name: (
                    ink.leader,
                    {
                        f"{label} caption": placed.caption,
                        **{other: box for other, box in riders.items() if other != name},
                    },
                )
                for name, ink in placed.notes.items()
            }
        )
    lands = _land_boxes(adapter, side, sign, label="side view")
    for name, boxes in side_lines.items():
        for box_name, box in boxes.items():
            if "letter" in box_name:
                require_clear(box_name, box, lands)
        groups[f"cutting line {name}"] = boxes
    groups["tip end view"] = {"tip end view": _view_outline(tip_end)}
    groups["isometric"] = {"isometric": _view_outline(iso)}
    groups["dimension texts"] = texts
    for group in groups.values():
        for name, box in group.items():
            require_inside(name, box, region)
            require_clear(name, box, keep_out)
    _require_apart(groups)
    for name, (leader, own) in leaders.items():
        others = {
            box_name: box
            for group in groups.values()
            if name not in group
            for box_name, box in group.items()
        }
        hits = [
            box_name
            for box_name, box in {**own, **others}.items()
            if any(distance_to_box(segment, box) < CLEAR_GAP_M for segment in leader)
        ]
        if hits:
            raise RuntimeError(f"{name} leader {leader} runs by {hits}")
    _telemetry.success(
        f"section layout proved: {len(sections)} sections, "
        f"{len(side_lines)} cutting lines, {len(texts)} dimension texts"
    )


# swUserPreferenceDoubleValue_e.swDetailingWitnessLineExtension (document scope):
# shorten extension-line overrun from 0.9 mm to 0.4 mm so extension tips do not
# strike wider-than-flat section dimension text.
_PREF_WITNESS_LINE_EXTENSION = 14
_PREF_OPTION_NONE = 0
WITNESS_LINE_EXTENSION = 0.0004


def _pin_witness_line_extension(drawing_model: Any) -> None:
    """Set this sheet's extension-line overrun, read back, raise on mismatch."""
    extension = drawing_model.Extension
    key, scope = _PREF_WITNESS_LINE_EXTENSION, _PREF_OPTION_NONE
    before = float(extension.GetUserPreferenceDouble(key, scope))
    ok = extension.SetUserPreferenceDouble(key, scope, WITNESS_LINE_EXTENSION)
    applied = float(extension.GetUserPreferenceDouble(key, scope))
    if not ok or abs(applied - WITNESS_LINE_EXTENSION) > 1e-7:
        raise RuntimeError(
            f"failed to set the extension-line overrun to {WITNESS_LINE_EXTENSION} m "
            f"(set returned {ok!r}, document reads {applied}, was {before})"
        )
    _telemetry.info(f"extension-line overrun {before * 1000:.2f} -> {applied * 1000:.2f} mm")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open cone-gear-shaft source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
        ),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("dt-cone-gear-shaft"),
    )
    create_blank_drawing_sheets(adapter, SHEET_NAMES, label="cone gear shaft package")
    drawing = _early_bound(drawing_model, "IDrawingDoc")
    if not drawing.ActivateSheet(SHEET_NAMES[0]):
        raise RuntimeError("failed to activate shaft controls sheet")
    _pin_witness_line_extension(drawing_model)
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Cone Gear Shaft Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "cone gear shaft; stepped turned steel; gear seats",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    side = place_view(adapter, str(SOURCE), "*Right", *SIDE_CENTER, scale=SIDE_SCALE)
    donor = place_view(adapter, str(SOURCE), "*Front", *DONOR_CENTER, scale=SIDE_SCALE)
    tip_end = place_view(
        adapter, str(SOURCE), "*Front", *TIP_END_VIEW_CENTER, scale=SIDE_SCALE
    )
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    # The isometric too (PR #1436 fleet invariant): finalization's shaded
    # pass is then a real mode change, so its cosmetic edges print at quality.
    for view in (side, donor, tip_end, iso):
        set_hidden_lines_removed(adapter, view)

    pivot_face = _cylindrical_face(adapter, side, JOURNAL_DIA)
    _add_shaft_axis(adapter, side)

    # Curate the donor first so diameters are not claimed and deleted by views
    # that cannot display them.
    donor_annotations = curate_view_dimensions(
        adapter,
        donor,
        keep=DONOR_KEEP,
        view_label="diameter donor",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    side_annotations = curate_view_dimensions(
        adapter,
        side,
        keep=SIDE_KEEP,
        view_label="side",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # The socket's diameter, native to the view that faces its circle, with
    # its ream-and-depth callout and bond flag under it.
    socket_annotations = curate_view_dimensions(
        adapter,
        tip_end,
        keep=TIP_END_VIEW_KEEP,
        view_label="tip end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    set_dimension_callouts(adapter, socket_annotations, SOCKET_CALLOUTS)
    annotations = list(side_annotations)
    collar = None
    for annotation in donor_annotations:
        name = dimension_name(adapter, annotation)
        moved = _move_dimension(
            adapter, annotation, side, SIDE_DIAMETERS[name], source_view=donor
        )
        if name == "CollarDia":
            collar = moved
        if name in NEAR_SIDE_DIAMETERS:
            set_near_side_diameter(moved, f"{name} near-side diameter")
        if name in REFERENCE_DIAMETERS:
            # The bar's own size as supplied: an untoleranced 5/8 fraction
            # reference; its stock statement rides below (DIMENSION_CALLOUTS).
            supplier_reference_dimension(
                adapter,
                _early_bound(moved, "IAnnotation").GetSpecificAnnotation(),
                label=f"{name} stock reference",
                units="in",
                precision=DRAWING_PRECISION_BY_NAME[name],
                expected_mm=COLLAR_DIA,
                presentation="diameter",
                fraction_denominator=COLLAR_DIA_FRACTION_DENOMINATOR,
            )
        annotations.append(moved)
    # Every diameter is now native to the view that shows its shoulder; an
    # empty end view carries no manufacturing information.
    donor_name = view_name(adapter, donor)
    delete_view(adapter, donor)
    if any(view_name(adapter, view) == donor_name for view in iter_views(adapter)):
        raise RuntimeError("failed to delete the empty diameter donor view")
    if collar is None:
        raise RuntimeError("the donor view gave no CollarDia dimension")
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    # The journal and both lands are turned last to their mates: their sizes
    # print as references (rule 4, form 2); a suffix written after this
    # (land 2's flag) closes the parenthesis itself.
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name in MADE_TO_FIT_DIAMETERS:
            set_reference_dimension(
                adapter, annotation, label=f"{name} made-to-fit reference", diameter=True
            )
    _set_dimension_suffixes(adapter, annotations, DIMENSION_SUFFIXES)
    sign = _axis_sign(adapter, side)
    sections = _add_d_sections(adapter, side, sign)
    # Force high-quality HLR on every section after attaching dimensions so
    # circular rounds do not facet into straight segments.
    for placed in sections:
        set_hidden_lines_removed(adapter, placed.view)
    overall = _add_overall_reference(adapter, side)
    # Every other dimension on the side view, which the collar callout's
    # proof measures it against.
    collar_neighbours = {
        dimension_name(adapter, annotation): annotation
        for annotation in annotations
        if annotation is not collar
    }
    collar_neighbours["front-to-tip overall"] = overall.GetAnnotation()
    if len(collar_neighbours) != len(annotations):
        raise RuntimeError(
            f"side view dimensions {sorted(collar_neighbours)} do not name "
            f"the {len(annotations) - 1} beside the collar uniquely"
        )

    # Leader anchor for the running journal (sheet m): top flank,
    # PIVOT_FINISH_ATTACH_INSET in from the faced end.
    big_end_x = SIDE_CENTER[0] + SHAFT_LENGTH / 2000.0
    pivot_top = (
        big_end_x - PIVOT_FINISH_ATTACH_INSET,
        SIDE_CENTER[1] + SECTION_DIAS[0] / 2000.0,
    )
    pivot_finish = add_surface_finish(
        adapter,
        side,
        symbol_xy=PIVOT_FINISH_XY,
        control=surface_finish_by_key(SURFACE_FINISHES, "pivot_journal"),
        label="pivot journal finish",
        char_height=0.0025,
        entity_type="FACE",
        entity=pivot_face,
        leader_attach_xy=pivot_top,
    )
    _clear_collar_callout(adapter, collar, pivot_finish, collar_neighbours)
    _prove_section_layout(
        adapter,
        side=side,
        tip_end=tip_end,
        iso=iso,
        sections=sections,
        dimensions={
            **collar_neighbours,
            "CollarDia": collar,
            **{
                dimension_name(adapter, annotation): annotation
                for annotation in socket_annotations
            },
        },
        sign=sign,
    )
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cone Gear Shaft Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        expected_sheet_names=SHEET_NAMES,
        sheet_scales={SHEET_NAMES[0]: SHEET_SCALE},
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

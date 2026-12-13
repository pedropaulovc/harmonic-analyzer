r"""Create the curated machinist drawing for the platen clip (MHA-PD-03).

The clip is one .032 brass sheet, 3.29 long: a flat screw rail carrying the two
#2 loose screw holes, an open-ended slit from each end, and a spring rail
joined to the screw rail only at the centre bridge, formed into two shallow
bows.  The sheet runs at 3:1: the plan (front view) is the formed part seen
square to its screw rail (the length, called FORMED since forming draws the
spring tips back flush with the rail ends, the bridge's two ends
from the near end, the hole row, the screw rail's and the overall width
from the outer edge, the slit, the corner radii,
the hole stations), the profile (top view) above it the bows' rise and the four
controlling stations where the bows leave and rejoin the flat plus, as
references, their radius, the developed finger and the sheet stock; a 2:1
isometric shows the form.

The sheet prints decimal inch (the part's ``drawing_unit: in``).  Every
printed dimension is an associative model dimension whose places the
part authors (``build_pd_platen_clip.DRAWING_PRECISION``); the overall width,
the rise, the stations and the developed finger live in hidden reference
sketches the views show to import them (``_drawing_hidden_sketches``).  The
hole size ships as a native Hole Wizard callout.

Run (SolidWorks already open)::

    uv run python cad\scripts\draw_pd_platen_clip.py pd-platen-clip
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import (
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
    stamp_drawing_summary,
)
from _drawing_dimensions import (
    assert_imported_precision,
    offset_dimension_text,
    set_dimension_callouts,
)
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _session import run_build
import _telemetry
from build_pd_platen_clip import (
    ARCH_RISE,
    BEND_ANGLE,
    BEND_RADIUS,
    BOW_FAR_X,
    BOW_INSET,
    BRIDGE_X0,
    BRIDGE_X1,
    CENTER_BRIDGE_LENGTH,
    CLIP_LENGTH,
    CLIP_WIDTH,
    DRAWING_DIMENSIONS,
    DRAWN_TANGENT_STATIONS,
    DRAWING_PRECISION_BY_NAME,
    FAR_CREST_X,
    FLAT_FINGER_LENGTH,
    HOLE_CALLOUT_PRECISION,
    HOLE_DIA,
    HOLE_WALL_TEXT,
    HOLE_INSET,
    HOLE_Y,
    NOTCH_WIDTH,
    REFERENCE_DIMENSIONS,
    SCREW_RAIL_END_RADIUS,
    SCREW_RAIL_SLIT_RADIUS,
    SCREW_RAIL_WIDTH,
    SHEET_T,
    SPRING_END_RADIUS,
    SPRING_RAIL_Y0,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_platen_clip"]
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
ISO_SCALE = (2, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1] / 1000.0  # sheet m per model mm, 3:1

# Sheet layout (meters; the B-size field is x 0.0127..0.4191, y 0.0127..0.2667
# and the title block holds x >= 0.216, y <= 0.066).  The plan (250.5 x 34.1
# at 3:1) sits mid-sheet with its hole stations below and its bridge and
# length above; the profile, third-angle above it, hangs its four bow stations
# between the two and carries the developed finger and the bend radius above
# itself; the 2:1 isometric runs down-right in the free field
# bottom-centre, clear of the title block and of the plan's left-side texts,
# its note in the empty corner above it.
FRONT_CENTER = (0.200, 0.140)
TOP_CENTER = (0.200, 0.2405)
ISO_CENTER = (0.145, 0.058)
ISO_NOTE_XY = (0.160, 0.092)
# The profile's sheet-normal span (Top-plane s = -Z): the sheet's back face
# at s = -SHEET_T up to the bows' crests at s = ARCH_RISE.
_PROFILE_S_MID = (ARCH_RISE - SHEET_T) / 2.0


def _plan_x(model_x_mm: float) -> float:
    """Sheet X of a model-X point in the plan or the profile (bbox-centred)."""
    return FRONT_CENTER[0] + (model_x_mm - CLIP_LENGTH / 2.0) * _S


def _plan_y(model_y_mm: float) -> float:
    """Sheet Y of a model-Y point in the plan (bbox-centred)."""
    return FRONT_CENTER[1] + (model_y_mm - CLIP_WIDTH / 2.0) * _S


def _profile_y(s_mm: float) -> float:
    """Sheet Y of a Top-plane s (= -Z) point in the profile (bbox-centred)."""
    return TOP_CENTER[1] + (s_mm - _PROFILE_S_MID) * _S


LEFT_EDGE_X = _plan_x(0.0)
RIGHT_EDGE_X = _plan_x(CLIP_LENGTH)
BOTTOM_EDGE_Y = _plan_y(0.0)
TOP_EDGE_Y = _plan_y(CLIP_WIDTH)
PROFILE_BOTTOM_Y = _profile_y(-SHEET_T)
PROFILE_TOP_Y = _profile_y(ARCH_RISE)
HOLE_FAR_X = CLIP_LENGTH - HOLE_INSET

# Per-view survivors of marked-dimension import: name -> text centre.
# Plan: hole stations stack below; bridge ends and length stack above (slit
# text offset beneath them). Vertical dimensions sit in staggered columns left
# of the plan with text past each span's end (screw rail below, hole row below
# that, spring rail and overall width above). Because vertical text hangs left
# of its dimension line, screw-rail's column sits at x=0.062 so its ~45 mm
# callout clears the left border. Corner radii sit off the right end.
_BELOW_PLAN_ROWS = (0.116, 0.110)
# Length carries the FORMED line above its value, shifting its dimension line
# below its text centre; raise the top row so it clears the bridge-end text.
_ABOVE_PLAN_ROWS = (0.172, 0.178, 0.189)
_HOLE_ROW_COLUMN = 0.0725
_RAIL_COLUMN = 0.062
_SPRING_RAIL_COLUMN = 0.066
_OVERALL_COLUMN = 0.030
FRONT_KEEP = {
    "LeftX": (_plan_x(HOLE_INSET / 2.0), _BELOW_PLAN_ROWS[0]),
    "RightX": (_plan_x(HOLE_FAR_X / 2.0), _BELOW_PLAN_ROWS[1]),
    "BridgeX0": (_plan_x(BRIDGE_X0 / 2.0), _ABOVE_PLAN_ROWS[0]),
    "BridgeX1": (_plan_x(BRIDGE_X1 / 2.0), _ABOVE_PLAN_ROWS[1]),
    "Length": (FRONT_CENTER[0], _ABOVE_PLAN_ROWS[2]),
    "LeftZ": (_HOLE_ROW_COLUMN, 0.0800),
    "RailWidth": (_RAIL_COLUMN, 0.1025),
    "SpringRailWidth": (_SPRING_RAIL_COLUMN, 0.1652),
    "OverallWidth": (_OVERALL_COLUMN, 0.1625),
    # The slit's dimension line sits inside the far (right) slit just short of
    # its rounded end at the bridge; its text is offset into the open field
    # above the right spring finger, clear of the bridge baseline stack.
    "SlitWidth": (
        _plan_x(BRIDGE_X1) + 0.003,
        _plan_y(SCREW_RAIL_WIDTH + (SPRING_RAIL_Y0 - SCREW_RAIL_WIDTH) / 2.0),
    ),
    "EndR1": (0.345, 0.112),
    "SlitCornerR1": (0.355, 0.158),
}
# swDimensionArrowsSide_e.swDimArrowsInside: smart outside arrows on LeftX ran
# left of the plan across the 2X 3.300 hole-row line; its 21.6 mm span fits
# both arrows and text inside.
ARROWS_INSIDE = ("LeftX",)
_DIM_ARROWS_INSIDE = 0
# Profile: the four bow stations stack below from the near end (smallest
# nearest) so extension lines never cross; each value sits just short of its
# station with arrows outside. Developed finger and bend radius sit above,
# rise off the far end, and sheet thickness off the near end.
_STATION_ROW_PITCH = 0.008
_STATION_ROWS = tuple(
    PROFILE_BOTTOM_Y - 0.0075 - _STATION_ROW_PITCH * index
    for index in range(len(DRAWN_TANGENT_STATIONS))
)
# Estimated character width for station text (e.g. "3.01") and right gap.
_STATION_CHAR_WIDTH = 0.00205
_STATION_TEXT_GAP = 0.001


def _station_text_x(name: str, x: float) -> float:
    value = f"{x / 25.4:.{DRAWING_PRECISION_BY_NAME[name]}f}"
    if value.startswith("0."):
        value = value[1:]
    text = f"({value})" if name in REFERENCE_DIMENSIONS else value
    return _plan_x(x) - _STATION_TEXT_GAP - len(text) * _STATION_CHAR_WIDTH / 2.0


TOP_KEEP = {
    **{
        name: (_station_text_x(name, x), row)
        for (name, x, _drive), row in zip(DRAWN_TANGENT_STATIONS, _STATION_ROWS)
    },
    "CrestRise": (RIGHT_EDGE_X + 0.008, _profile_y(ARCH_RISE / 2.0)),
    "FlatFinger": (_plan_x(BRIDGE_X0 - FLAT_FINGER_LENGTH / 2.0), 0.2555),
    "BendR5": (_plan_x(FAR_CREST_X), 0.256),
    "SheetDepth": (LEFT_EDGE_X - 0.008, _profile_y(-SHEET_T / 2.0)),
}
# Narrow linear dimensions whose text would sit between their own arrows:
# each moves off its line on a leader to clear field.
OFFSET_TEXT = {
    "SlitWidth": (0.268, 0.173),
    "CrestRise": (RIGHT_EDGE_X + 0.024, 0.2515),
    "SheetDepth": (0.040, 0.2515),
}
# Native prefix and suffix per imported dimension: one printed size represents
# its equal set ("2X", "6X") and references print parenthesised with the count
# outside. A custom prefix replaces SolidWorks' "R", so radial prefixes keep it.
_COUNTS = {
    "LeftZ": "2X ",
    "SlitWidth": "2X ",
    "EndR1": "2X ",
    "SlitCornerR1": "2X ",
    "CrestRise": "2X ",
    "FlatFinger": "2X ",
    "BendR5": "6X ",
}
_RADII = frozenset({"EndR1", "SlitCornerR1", "BendR5"})
DIMENSION_AFFIXES = {
    name: (
        _COUNTS.get(name, "")
        + ("(" if name in REFERENCE_DIMENSIONS else "")
        + ("R" if name in _RADII else ""),
        ")" if name in REFERENCE_DIMENSIONS else "",
    )
    for name in sorted({*_COUNTS, *REFERENCE_DIMENSIONS})
}
# Callout text per dimension. Hole-row .XXX prints value only (the hole
# callout names the mating platen, pd-platen-clip RV-01). Developed finger is
# measured along the bows from bridge to tip; rise is each bow's crest height.
DIMENSION_CALLOUTS = {
    # The holes' finished walls at the floor (rule 20; pd-platen-clip RV-02).
    "RailWidth": f"SCREW RAIL\n{HOLE_WALL_TEXT}",
    "SheetDepth": "SHEET STOCK",
    "SpringRailWidth": "FULL R ENDS",
    "SlitWidth": "SLIT, FULL R END",
    "FlatFinger": "DEVELOPED FINGER LENGTH\nBRIDGE TO TIP, ALONG BOWS",
    "CrestRise": "BOW RISE",
}
# Clarify that the plan shows the formed clip with spring tips flush with the
# rail ends; blank fingers use the profile's developed length.
DIMENSION_CALLOUTS_ABOVE = {"Length": "FORMED, SPRING TIPS FLUSH WITH RAIL ENDS"}
# Bend radius arrow sits outside the arc with no line to the centre below the
# views, avoiding crossings through the stations and plan.
RADIUS_LEADER_OUTSIDE = "BendR5"

# Hole callout attaches to the far hole, leader dropping below the right end
# left of the outer radius centre so it crosses neither that radius nor the
# length extension line.
_DIAG = math.sqrt(0.5)
HOLE_R_SHEET = HOLE_DIA / 2.0 * _S
HOLE_EDGE_XY = (
    _plan_x(HOLE_FAR_X) + HOLE_R_SHEET * _DIAG,
    _plan_y(HOLE_Y) - HOLE_R_SHEET * _DIAG,
)
HOLE_CALLOUT_XY = (0.360, 0.098)
# Size, then process, then depth (rule 26): the native through extent becomes
# DRILL THRU, and the mate the pattern matches follows on its own line.
HOLE_EXTENT_TEXT = "DRILL THRU"
HOLE_CALLOUT_MATE = "PATTERN MATCHES MHA-PD-02"  # pd-platen-clip RV-01
# Where the slit-side corner radius lands (its leader target), for the layout
# tests: the screw rail's top-right corner.
SLIT_CORNER_XY = (
    _plan_x(CLIP_LENGTH - SCREW_RAIL_SLIT_RADIUS),
    _plan_y(SCREW_RAIL_WIDTH - SCREW_RAIL_SLIT_RADIUS),
)

_VIEW_KEEPS = {"front": FRONT_KEEP, "top": TOP_KEEP}
if set().union(*_VIEW_KEEPS.values()) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError(
        "the platen-clip views must keep exactly the marked dimensions"
    )

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (pd_platen_clip_spec's docstring; the nominals are build_pd_platen_clip's).
# The clip is one strip blank, slit, drilled and formed: the blank's straight
# length is the bridge plus both developed fingers, its width the overall
# width; the bows' printed radius is the sheet's mid-surface (a centreline
# radius) and each bow's lift and return arcs turn BEND_ANGLE, the crown twice
# that. The declarations print nothing.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_platen_clip"
_BUILD = "build_pd_platen_clip"


def _b(*names: str) -> tuple[tuple[str, str], ...]:
    return tuple((_BUILD, name) for name in names)


def _band(value: float, name: str, *sources: str) -> tuple[list[float], tuple]:
    return (
        limits(value, _P[name], unit=UNIT),
        (*_b(*sources, "UNIT"), (_SELF, "FRONT_KEEP" if name in FRONT_KEEP else "TOP_KEEP")),
    )


part_metadata(
    model_sources=_b("CLIP_LENGTH", "CLIP_WIDTH", "SHEET_T", "ARCH_RISE"),
    precision_sources=_b("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "sheet",
    kind="blank",
    faces=(PlanarFace((0.0, 0.0, 1.0), SHEET_T),),
    requirements=("thickness",),
    fields={
        "section": ("strip", _b("SHEET_T")),
        "width": (CLIP_WIDTH, _b("CLIP_WIDTH")),
        "thickness": (SHEET_T, (*_b("SHEET_T"), (_SELF, "TOP_KEEP"))),
        "dimension_type": ("reference", _b("REFERENCE_DIMENSIONS")),
        "callout": (DIMENSION_CALLOUTS["SheetDepth"], ((_SELF, "DIMENSION_CALLOUTS"),)),
        "developed_length": (
            CENTER_BRIDGE_LENGTH + 2.0 * FLAT_FINGER_LENGTH,
            _b("CENTER_BRIDGE_LENGTH", "FLAT_FINGER_LENGTH"),
        ),
    },
)
requirement(
    "outer_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={"plane": ({"frame": "model", "axis": "z", "value": 0.0}, _b("SHEET_T"))},
)
requirement(
    "near_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={"plane": ({"frame": "model", "axis": "x", "value": 0.0}, _b("CLIP_LENGTH"))},
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), CLIP_LENGTH),),
    requirements=("length",),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": CLIP_LENGTH}, _b("CLIP_LENGTH")),
        "length": _band(CLIP_LENGTH, "Length", "CLIP_LENGTH"),
        "length_nominal": (CLIP_LENGTH, _b("CLIP_LENGTH")),
        "length_from": ("near_end", ((_SELF, "FRONT_KEEP"),)),
        "callout": (DIMENSION_CALLOUTS_ABOVE["Length"], ((_SELF, "DIMENSION_CALLOUTS_ABOVE"),)),
    },
    precision={"length": _P["Length"]},
)
requirement(
    "outer_edge",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={"plane": ({"frame": "model", "axis": "y", "value": 0.0}, _b("CLIP_WIDTH"))},
)
requirement(
    "rail_edge",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), SCREW_RAIL_WIDTH),),
    requirements=("width",),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": SCREW_RAIL_WIDTH},
            _b("SCREW_RAIL_WIDTH"),
        ),
        "width": _band(SCREW_RAIL_WIDTH, "RailWidth", "SCREW_RAIL_WIDTH"),
        "width_nominal": (SCREW_RAIL_WIDTH, _b("SCREW_RAIL_WIDTH")),
        "width_from": ("outer_edge", ((_SELF, "FRONT_KEEP"),)),
        "callout": (DIMENSION_CALLOUTS["RailWidth"], ((_SELF, "DIMENSION_CALLOUTS"),)),
    },
    precision={"width": _P["RailWidth"]},
)
requirement(
    "spring_edge",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), CLIP_WIDTH),),
    requirements=("width",),
    fields={
        "plane": ({"frame": "model", "axis": "y", "value": CLIP_WIDTH}, _b("CLIP_WIDTH")),
        "width": _band(CLIP_WIDTH, "OverallWidth", "CLIP_WIDTH"),
        "width_nominal": (CLIP_WIDTH, _b("CLIP_WIDTH")),
        "width_from": ("outer_edge", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"width": _P["OverallWidth"]},
)
requirement(
    "slits",
    kind="slot",
    faces=(
        PlanarFace((0.0, -1.0, 0.0), -SPRING_RAIL_Y0),
        CylinderFace(NOTCH_WIDTH),
    ),
    requirements=("width", "bridge_near", "bridge_far"),
    fields={
        "width": _band(NOTCH_WIDTH, "SlitWidth", "NOTCH_WIDTH"),
        "width_nominal": (NOTCH_WIDTH, _b("NOTCH_WIDTH")),
        "width_from": ("rail_edge", ((_SELF, "FRONT_KEEP"),)),
        "bridge_near": _band(BRIDGE_X0, "BridgeX0", "BRIDGE_X0"),
        "bridge_near_nominal": (BRIDGE_X0, _b("BRIDGE_X0")),
        "bridge_far": _band(BRIDGE_X1, "BridgeX1", "BRIDGE_X1"),
        "bridge_far_nominal": (BRIDGE_X1, _b("BRIDGE_X1")),
        "bridge_near_from": ("near_end", ((_SELF, "FRONT_KEEP"),)),
        "end_radius": (NOTCH_WIDTH / 2.0, _b("SLIT_END_RADIUS")),
        "count": (2, ((_SELF, "_COUNTS"),)),
        "callout": (DIMENSION_CALLOUTS["SlitWidth"], ((_SELF, "DIMENSION_CALLOUTS"),)),
    },
    precision={"width": _P["SlitWidth"], "bridge_near": _P["BridgeX0"], "bridge_far": _P["BridgeX1"]},
)
requirement(
    "rail_end_corners",
    kind="profile",
    faces=(CylinderFace(2.0 * SCREW_RAIL_END_RADIUS),),
    requirements=("radius",),
    fields={
        "radius": _band(SCREW_RAIL_END_RADIUS, "EndR1", "SCREW_RAIL_END_RADIUS"),
        "radius_nominal": (SCREW_RAIL_END_RADIUS, _b("SCREW_RAIL_END_RADIUS")),
        "count": (2, ((_SELF, "_COUNTS"),)),
    },
    precision={"radius": _P["EndR1"]},
)
requirement(
    "slit_corners",
    kind="profile",
    faces=(CylinderFace(2.0 * SCREW_RAIL_SLIT_RADIUS),),
    requirements=("radius",),
    fields={
        "radius": _band(SCREW_RAIL_SLIT_RADIUS, "SlitCornerR1", "SCREW_RAIL_SLIT_RADIUS"),
        "radius_nominal": (SCREW_RAIL_SLIT_RADIUS, _b("SCREW_RAIL_SLIT_RADIUS")),
        "count": (2, ((_SELF, "_COUNTS"),)),
    },
    precision={"radius": _P["SlitCornerR1"]},
)
requirement(
    "spring_tips",
    kind="profile",
    faces=(CylinderFace(2.0 * SPRING_END_RADIUS),),
    requirements=("width",),
    fields={
        "width": (2.0 * SPRING_END_RADIUS, (*_b("SPRING_END_RADIUS"), (_SELF, "FRONT_KEEP"))),
        "dimension_type": ("reference", _b("REFERENCE_DIMENSIONS")),
        "callout": (DIMENSION_CALLOUTS["SpringRailWidth"], ((_SELF, "DIMENSION_CALLOUTS"),)),
        "count": (2, _b("SPRING_END_RADIUS")),
    },
)
requirement(
    "screw_holes",
    kind="hole",
    faces=(CylinderFace(HOLE_DIA),),
    requirements=("dia", "x_near", "x_far", "y", "thru"),
    fields={
        "at": ([HOLE_INSET, HOLE_Y, 0.0], _b("HOLE_INSET", "HOLE_Y")),
        "axis": ([0.0, 0.0, 1.0], _b("SHEET_T")),
        "dia": (
            drilled_limits(HOLE_DIA, HOLE_CALLOUT_PRECISION["hw-diam"], unit=UNIT),
            _b("HOLE_DIA", "HOLE_CALLOUT_PRECISION", "UNIT"),
        ),
        "nominal_dia": (HOLE_DIA, _b("HOLE_DIA")),
        "x_near": _band(HOLE_INSET, "LeftX", "HOLE_INSET"),
        "x_near_nominal": (HOLE_INSET, _b("HOLE_INSET")),
        "x_far": _band(HOLE_FAR_X, "RightX", "HOLE_INSET", "CLIP_LENGTH"),
        "x_far_nominal": (HOLE_FAR_X, _b("HOLE_INSET", "CLIP_LENGTH")),
        "x_near_from": ("near_end", ((_SELF, "FRONT_KEEP"),)),
        "y": _band(HOLE_Y, "LeftZ", "HOLE_Y"),
        "y_nominal": (HOLE_Y, _b("HOLE_Y")),
        "y_from": ("outer_edge", ((_SELF, "FRONT_KEEP"),)),
        "thru": (True, ((_SELF, "HOLE_EXTENT_TEXT"),)),
        "process": ("drill", ((_SELF, "HOLE_EXTENT_TEXT"),)),
        "count": (2, _b("HOLE_INSET")),
        "callout": (HOLE_CALLOUT_MATE, ((_SELF, "HOLE_CALLOUT_MATE"),)),
    },
    precision={
        "dia": HOLE_CALLOUT_PRECISION["hw-diam"],
        "x_near": _P["LeftX"],
        "x_far": _P["RightX"],
        "y": _P["LeftZ"],
    },
)
requirement(
    "bows",
    kind="bend",
    faces=(
        CylinderFace(2.0 * (BEND_RADIUS - SHEET_T / 2.0)),
        CylinderFace(2.0 * (BEND_RADIUS + SHEET_T / 2.0)),
    ),
    requirements=("centreline_radius", "rise", "developed_finger", "leave_near", "rejoin_near"),
    fields={
        "centreline_radius": (BEND_RADIUS, (*_b("BEND_RADIUS"), (_SELF, "TOP_KEEP"))),
        "angle": (math.degrees(BEND_ANGLE), _b("BEND_ANGLE")),
        "crown_angle_deg": (2.0 * math.degrees(BEND_ANGLE), _b("BEND_ANGLE")),
        "rise": _band(ARCH_RISE, "CrestRise", "ARCH_RISE"),
        "rise_nominal": (ARCH_RISE, _b("ARCH_RISE")),
        "rise_from": ("outer_face", ((_SELF, "TOP_KEEP"),)),
        "developed_finger": (FLAT_FINGER_LENGTH, (*_b("FLAT_FINGER_LENGTH"), (_SELF, "TOP_KEEP"))),
        "dimension_type": ("reference", _b("REFERENCE_DIMENSIONS")),
        "callout": (DIMENSION_CALLOUTS["FlatFinger"], ((_SELF, "DIMENSION_CALLOUTS"),)),
        "leave_near": (BOW_INSET, (*_b("BOW_INSET", "TANGENT_STATIONS"), (_SELF, "TOP_KEEP"))),
        "leave_near_band": _band(BOW_INSET, "TangentX1", "BOW_INSET"),
        "rejoin_near": (BRIDGE_X0, (*_b("BRIDGE_X0", "TANGENT_STATIONS"), (_SELF, "TOP_KEEP"))),
        "rejoin_near_band": _band(BRIDGE_X0, "TangentX4", "BRIDGE_X0"),
        "rejoin_far": (BRIDGE_X1, (*_b("BRIDGE_X1", "TANGENT_STATIONS"), (_SELF, "TOP_KEEP"))),
        "rejoin_far_band": _band(BRIDGE_X1, "TangentX5", "BRIDGE_X1"),
        "leave_far": (BOW_FAR_X, (*_b("BOW_FAR_X", "TANGENT_STATIONS"), (_SELF, "TOP_KEEP"))),
        "leave_far_band": _band(BOW_FAR_X, "TangentX8", "BOW_FAR_X"),
        "count": (6, ((_SELF, "_COUNTS"),)),
    },
    precision={
        "rise": _P["CrestRise"],
        "leave_near": _P["TangentX1"],
        "rejoin_near": _P["TangentX4"],
    },
)


def _set_dimension_affixes(
    adapter: Any, annotations: list[Any], affixes: dict[str, tuple[str, str]]
) -> None:
    """Write a native prefix and suffix on named imported dimensions, read back."""
    remaining = dict(affixes)
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        affix = remaining.pop(dimension_name(adapter, annotation), None)
        if affix is None:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        prefix, suffix = affix
        display.SetText(1, prefix)  # swDimensionTextPrefix
        display.SetText(2, suffix)  # swDimensionTextSuffix
        written = (str(display.GetText(1) or ""), str(display.GetText(2) or ""))
        if written != affix:
            raise RuntimeError(f"dimension affixes {affix!r} read back {written!r}")
    if remaining:
        raise RuntimeError(f"dimension affixes not applied: {sorted(remaining)}")


def hole_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """Swap the one native through extent for DRILL THRU and add the mate row.

    The plain through-hole format is ``<MOD-DIAM> <hw-diam> <hw-thru>``
    (draw_fr_top_frame._hanger_hole_callout_definitions); the size stays the
    Hole Wizard variable, so the printed order is size, process, depth.
    """
    native = "\n".join(definitions.values())
    if (
        set(definitions) != {5, 6, 7, 8}
        or native.count("<hw-diam>") != 1
        or native.count("<hw-thru>") != 1
        or any(token in native for token in ("<hw-thruholedia>", "<HOLE-SPOT>", "<HOLE-SINK>"))
    ):
        raise RuntimeError(f"unexpected native platen-clip hole callout: {definitions!r}")
    return {
        part: (
            text.replace("<hw-thru>", HOLE_EXTENT_TEXT).rstrip("\r\n")
            + "\n"
            + HOLE_CALLOUT_MATE
            if "<hw-thru>" in text
            else text
        )
        for part, text in definitions.items()
    }


def _set_hole_callout(display: Any) -> None:
    """Edit only native definition fields and require their exact readback."""
    display = _early_bound(display, "IDisplayDimension")
    definitions = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    updated = hole_callout_definitions(definitions)
    for definition, writable in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition] != definitions[definition]:
            display.SetText(writable, updated[definition])
    persisted = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    resolved = "\n".join(str(display.GetText(part) or "") for part in (1, 2, 3, 4))
    if (
        {part: text.replace("\r", "") for part, text in persisted.items()} != updated
        or resolved.count(HOLE_EXTENT_TEXT) != 1
    ):
        raise RuntimeError(
            f"platen-clip hole callout definition did not persist: {persisted!r}, "
            f"resolved {resolved!r}"
        )


def _radius_leader_outside(adapter: Any, annotations: list[Any], name: str) -> None:
    """Put a radius's arrow outside its arc, with no line on to its centre.

    The arrow outside alone (swDimArrowsOutside) keeps the solid line from the
    arrow to the centre (draw_dt_pinion_arbor); with the solid leader off as
    well, the leader reaches the arc from its text and stops there.
    """
    matches = [a for a in annotations if dimension_name(adapter, a) == name]
    if len(matches) != 1:
        raise RuntimeError(f"expected one {name} dimension, found {len(matches)}")
    annotation = _early_bound(matches[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    display.ArrowSide = 1  # swDimArrowsOutside
    display.SolidLeader = False
    if int(display.ArrowSide) != 1 or bool(display.SolidLeader):
        raise RuntimeError(f"{name} kept its leader to the arc's centre")


def _set_arrows_inside(adapter: Any, annotations: list[Any]) -> None:
    """Stand each ARROWS_INSIDE dimension's arrows inside its extension lines,
    read back (draw_fr_harmonic_base's _set_pads_arrows_inside)."""
    remaining = set(ARROWS_INSIDE)
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        if name not in remaining:
            continue
        remaining.discard(name)
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.ArrowSide = _DIM_ARROWS_INSIDE
        if int(display.ArrowSide) != _DIM_ARROWS_INSIDE:
            raise RuntimeError(f"{name} did not keep its arrows inside")
    if remaining:
        raise RuntimeError(f"no dimension to set arrows inside: {sorted(remaining)}")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open platen-clip source", adapter.open_model(str(SOURCE)))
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
            0: "Platen Clip Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "platen clip; manufacturing drawing; sheet brass spring; #2 holes",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # Explicit per-view scale: a view placed without one can silently
    # auto-scale, which shifts every coordinate-based pick on it.
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    top = place_view(adapter, str(SOURCE), "*Top", *TOP_CENTER, scale=VIEW_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    # The through holes are fully defined by their callout; the formed sheet
    # seen edge-on needs no hidden lines.
    for view in (front, top, iso):
        set_hidden_lines_removed(adapter, view)
    # Hide tangent edges on the plan so bow tangents and the bridge/spring-rail
    # transition do not read as cuts; the profile locates the tangents.
    front.SetDisplayTangentEdges2(0)  # swTangentEdgesHidden
    if int(front.GetDisplayTangentEdges2()) != 0:
        raise RuntimeError("failed to hide the plan's tangent edges")
    front.UpdateViewDisplayGeometry()
    # The overall width's and the profile references' owner sketches are
    # saved hidden (build_pd_platen_clip); each view shows its own to import
    # the dimensions.
    annotations = [
        *curate_view_dimensions(
            adapter,
            front,
            keep=FRONT_KEEP,
            view_label="front",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
        *curate_view_dimensions(
            adapter,
            top,
            keep=TOP_KEEP,
            view_label="top",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
    ]
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    _set_dimension_affixes(adapter, annotations, DIMENSION_AFFIXES)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    set_dimension_callouts(
        adapter, annotations, DIMENSION_CALLOUTS_ABOVE, location="above"
    )
    _radius_leader_outside(adapter, annotations, RADIUS_LEADER_OUTSIDE)
    _set_arrows_inside(adapter, annotations)
    offset_dimension_text(adapter, annotations, OFFSET_TEXT)

    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to front view")

    callout = add_native_hole_callout(
        adapter,
        front,
        edge_xy=HOLE_EDGE_XY,
        callout_xy=HOLE_CALLOUT_XY,
        label="platen-clip screw holes",
    )
    _set_hole_callout(callout)
    set_hole_callout_precision(
        callout, HOLE_CALLOUT_PRECISION, label="platen-clip screw holes"
    )
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    _telemetry.info("platen-clip sheet: views, dimensions and callouts placed")

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Platen Clip Manufacturing Drawing",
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

r"""Create the manufacturing drawing for the transgear thumbnut (MHA-PD-13).

The nut lies as it sits in the lathe, axis horizontal (drawing-guidelines.md
rule 11; machinist review round 4).  The face view is the ``*Top``
orientation turned a quarter, looking at the dished front face: it carries
the native 1/4-20 UNC-2B through-thread callout and the cutting line, and
stands left of section A-A on one horizontal centreline, the rim end's view
beside the rim end (third angle; knob-cup layout). Both entry cones print as one
countersink callout in symbol form (``⌵ Ø.27 MAX X 90°  BOTH ENDS``,
rule 26): the model-owned MAX diameter and the included angle.
Section A-A uses the Front plane through the axis and two knurl crests, so the
knurl diameter, the head's rear face and the overall length from the seat
face, the concave neck (owner ruling 2026-11-29 (#3902, operation video
2:07/3:35): its seat and waist diameters and its arc's radius, which fix it) and
the dish's rim and floor diameters and its depth to the floor print on solid
cut edges.  The waist's wall over the thread, under the rule 17 target, is
stated once as a sheet note (rule 20).  No roughness symbol: the seat face
clamps the wheel (drawing-guidelines.md rule 6 (roughness symbols only where
a surface runs, slides or locates)).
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
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
)
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gear_drawing_entities import visible_circle_edge
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_torus import TorusFace
from _hole_callout_thread_class import omit_title_block_thread_class
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _printed_tolerance import angular_band_deg
from _section_axis import position_section_caption
from _session import run_build
import _telemetry
from pd_transgear_thumbnut_spec import (
    CSK_DIA,
    CSK_DIA_SUFFIX,
    CSK_HALF_ANGLE_DEG,
    CSK_INCLUDED_ANGLE_DEG,
    CSK_QUALIFIER,
    DISH_DEPTH,
    DISH_DIA,
    DISH_FLOOR_DIA,
    DISH_FLOOR_Y,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    HEAD_DIA,
    HEAD_REAR_Y,
    KNURL_CALLOUT,
    KNURL_DIA_SUFFIX,
    KNURL_FLANK_ANGLE_DEG,
    KNURL_ROOT_DIA,
    KNURL_TEETH,
    KNURL_TPI,
    NECK_CENTRE,
    NECK_RADIUS,
    OVERALL_LENGTH,
    RIM_Y,
    SEAT_DIA,
    TAP_DRILL_DIA,
    TAP_SPEC,
    THREAD,
    UNIT,
    WAIST_DIA,
    WAIST_WALL_NOTE,
    WAIST_WALL_WORST,
    WAIST_Y,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["pd_transgear_thumbnut"]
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

# A Ø.81 × .55 nut: 3:1 leaves room round the section for its nine
# dimensions and the knurl callout on the landscape sheet.
SHEET_SCALE = (3.0, 1.0)
VIEW_SCALE = (3, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1]
# Lathe orientation: *Top (dished rim face) sits left of section A-A on one
# horizontal axis (third-angle: rim left, seat face right); isometric right.
FACE_CENTER = (0.066, 0.150)
SECTION_CENTER = (0.209, FACE_CENTER[1])
ISO_CENTER = (0.345, 0.165)
# Half the knurl diameter on the sheet, and the cutting line's overrun past it.
HALF_HEAD = HEAD_DIA * _S / 2000.0
SECTION_LINE_OVERRUN = 0.005
# The face view turned a quarter: sheet Y is then model -X, so a vertical cut
# on the nut axis is the Front plane, the plane of the turned profiles, and
# A-A projects to the right with the axis horizontal.  The quarter is the
# clockwise one: A-A then looks at the Front plane from the side that, once
# turned seat right, prints the profile sketch's half (+X) on top, so the
# neck radius dimensions the upper arc and its leader stays in the hollow
# above the neck.  Run 20261130T123926464Z turned it counter-clockwise: the
# sketch's half printed below, and the (R.22) leader ran from the hollow
# above down across the hatching and the bore to the lower arc.
FACE_VIEW_ANGLE = -math.pi / 2.0
SECTION_LINE = (
    (FACE_CENTER[0], FACE_CENTER[1] - HALF_HEAD - SECTION_LINE_OVERRUN),
    (FACE_CENTER[0], FACE_CENTER[1] + HALF_HEAD + SECTION_LINE_OVERRUN),
)


def _section_x(station_mm: float) -> float:
    """Sheet X of a model-Y station (from the seat face) on the section,
    seat face right."""
    return SECTION_CENTER[0] + (OVERALL_LENGTH / 2.0 - station_mm) * _S / 1000.0


def _section_y(radius_mm: float) -> float:
    """Sheet Y of a model-X offset from the axis on the section."""
    return SECTION_CENTER[1] + radius_mm * _S / 1000.0


SEAT_X = _section_x(0.0)
RIM_X = _section_x(OVERALL_LENGTH)
HEAD_TOP = _section_y(HEAD_DIA / 2.0)
HEAD_BOTTOM = _section_y(-HEAD_DIA / 2.0)

# SolidWorks places a horizontal dimension line ~2.9 mm below its text anchor,
# so length anchors sit DIM_LINE_BELOW_TEXT above each target lane.
DIM_LINE_BELOW_TEXT = 0.0029
# The baseline lengths' lines above the knurl, from the seat face: the
# head's rear face (inner), the overall length (outer).
LENGTH_LANES = (0.009, 0.019)


def _length_anchor(station_mm: float, lane: float) -> tuple[float, float]:
    """Text anchor of a seat-face length to ``station_mm``, its text mid-span
    and its line ``lane`` above the knurl."""
    return (
        (SEAT_X + _section_x(station_mm)) / 2.0,
        HEAD_TOP + lane + DIM_LINE_BELOW_TEXT,
    )


# HeadDia, DishDia, and DishFloorDia sit left of the rim (staggered vertically
# with nested extension lines). The neck's two diameters print across their
# own stations with their text below the part, in two tiers: the waist Ø on
# the upper one, its shelf run left under the head, and the seat Ø, just
# inside the seat face, its extension lines in the neck's hollow, on the
# lower one, its shelf run left too.  The seat Ø's line passes the waist's
# tier right of the waist value, and the waist's line ends on its own tier,
# above the seat value: run 20261130T123926464Z printed the seat Ø's shelf
# above the waist's, so the waist Ø's line ran through the seat value's Ø.
# CountersinkDia sits right of the seat face; DishDepth above the rim (its
# measured lines are the sketch's, on the upper half: FACE_VIEW_ANGLE).
HEAD_DIA_LINE_X = RIM_X - 0.054
DISH_DIA_LINE_X = RIM_X - 0.018
DISH_FLOOR_DIA_LINE_X = RIM_X - 0.008
# The seat Ø's line, model mm in from the seat face: past the rear
# countersink's cone, short of the waist.
SEAT_DIA_STATION = 1.0
# A diameter's shelf runs the way its anchor stands off the measured points
# (draw_dt_crank_handle's _SHELF): the waist Ø's anchor stands this far left
# of the waist so its shelf runs left.  The seat Ø's stands 3 mm left of the
# seat face already.
WAIST_SHELF_OFFSET = 0.0015
WAIST_TEXT_Y = HEAD_BOTTOM - 0.003
SEAT_TEXT_Y = WAIST_TEXT_Y - 0.009
CSK_LINE_X = SEAT_X + 0.008
CSK_TEXT_Y = HEAD_BOTTOM - 0.021
# The dish depth's text left of the rim, above the knurl's extension line and
# below the overall length's lane.
DISH_DEPTH_ABOVE_HEAD = 0.008
# The neck radius's text inside the upper arc's circle, in the hollow above
# the neck: NECK_RADIUS_TEXT_MM from the arc's centre, NECK_RADIUS_TEXT_DEG
# off the line through the waist, toward the head (negative), so the radius
# line from the centre through the text meets the arc between the head's
# rear face and the waist Ø's arrow, clear of both.
NECK_RADIUS_TEXT_MM = 7.0 / _S
NECK_RADIUS_TEXT_DEG = -30.0


def _neck_dia_anchor(
    station_mm: float, text_y: float, shelf_left: float = 0.0
) -> tuple[float, float]:
    """Text anchor whose vertical dimension line crosses the neck at
    ``station_mm``, its text below the part at ``text_y``; ``shelf_left``
    stands it left of the station so its shelf runs left."""
    return (_section_x(station_mm) - shelf_left, text_y)


def _neck_radius_anchor(distance_mm: float, degrees: float) -> tuple[float, float]:
    """Sheet point ``distance_mm`` from the upper neck arc's centre, turned
    ``degrees`` from the axis-ward line through the waist toward the seat
    (negative: toward the head)."""
    centre_r, centre_y = NECK_CENTRE
    angle = math.radians(degrees)
    return (
        _section_x(centre_y - distance_mm * math.sin(angle)),
        _section_y(centre_r - distance_mm * math.cos(angle)),
    )


# Section A-A's caption hangs under the cone diameter's two rows.
CAPTION_BELOW_HEAD = 0.035


SECTION_KEEP = {
    "HeadDia": (HEAD_DIA_LINE_X, SECTION_CENTER[1]),
    "DishDia": (DISH_DIA_LINE_X, SECTION_CENTER[1] - 0.006),
    "DishFloorDia": (DISH_FLOOR_DIA_LINE_X, SECTION_CENTER[1] + 0.006),
    "DishDepth": (RIM_X - 0.004, HEAD_TOP + DISH_DEPTH_ABOVE_HEAD),
    "HeadRearY": _length_anchor(HEAD_REAR_Y, LENGTH_LANES[0]),
    "OverallLength": _length_anchor(OVERALL_LENGTH, LENGTH_LANES[1]),
    "SeatDia": _neck_dia_anchor(SEAT_DIA_STATION, SEAT_TEXT_Y),
    "WaistDia": _neck_dia_anchor(WAIST_Y, WAIST_TEXT_Y, WAIST_SHELF_OFFSET),
    "NeckRadius": _neck_radius_anchor(NECK_RADIUS_TEXT_MM, NECK_RADIUS_TEXT_DEG),
    "CountersinkDia": (CSK_LINE_X, CSK_TEXT_Y),
}
# Keep arrows inside on wide spans so arrowheads do not extend past the seat
# face or under the wide knurl callout.  The neck radius's text stands inside
# its arc's circle, where SolidWorks' own choice hangs the arrow outside the
# arc with a tail into the section (dt_crank_handle's SConcaveR prints such
# a tail): inside, the arrow ends on the arc from the hollow.
ARROWS_INSIDE = ("HeadRearY", "HeadDia", "NeckRadius")
_DIM_ARROWS_INSIDE = 0  # swDimensionArrowsSide_e.swDimArrowsInside
# The native caption's top centre, under the countersink callout.
SECTION_CAPTION_XY = (SECTION_CENTER[0], HEAD_BOTTOM - CAPTION_BELOW_HEAD)
# The face view prints only the native thread callout.
FACE_KEEP: dict[str, tuple[float, float]] = {}
# Above the knurl diameter's value: one row of the knurl designation.
# "OVER KNURL" is the value's suffix.
DIMENSION_CALLOUTS_ABOVE = {"HeadDia": KNURL_CALLOUT}
# The countersink in symbol form (rule 26): size, then the included angle;
# the cone half-angle the part marks is not printed separately.  A custom
# prefix replaces the native Ø glyph, so it carries SolidWorks' own token.
DIMENSION_CALLOUTS_BELOW = {"CountersinkDia": "BOTH ENDS"}
DIMENSION_PREFIXES = {
    "CountersinkDia": "<HOLE-SINK><MOD-DIAM>",
}
# The neck's radius prints in its native R form, a controlling size: with the
# seat and waist diameters it fixes the arc (machinist review of farm run
# 20261130T143443479Z: as the reference (R.22) nothing that controlled the
# profile set the arc's axial place).
DIMENSION_SUFFIXES = {
    "HeadDia": KNURL_DIA_SUFFIX,
    "CountersinkDia": f"{CSK_DIA_SUFFIX} X {CSK_INCLUDED_ANGLE_DEG:.0f}°",
}
_DIMENSION_TEXT_PREFIX = 1  # swDimensionTextParts_e.swDimensionTextPrefix
_DIMENSION_TEXT_SUFFIX = 2  # swDimensionTextParts_e.swDimensionTextSuffix


def _printable_above_callouts(callouts: dict[str, str]) -> dict[str, str]:
    """Refuse an above-callout SolidWorks would keep but not print.

    A line break in the above compartment is stored (``GetDisplayData`` reads
    it back) yet nothing of the callout reaches the PDF: the two-line knurl
    designation over Ø20.5 (run 20261001T154021634Z) and the drive collar's
    two-line slot callout (run 20261001T151531763Z) both went unprinted,
    while one-line above callouts ("2X") print.
    """
    broken = sorted(name for name, text in callouts.items() if "\n" in text)
    if broken:
        raise RuntimeError(f"above-callouts with a line break do not print: {broken}")
    return callouts


# Up and left of the face view so the leader enters diagonally off the
# vertical cutting line and stays inside the left border.
THREAD_CALLOUT_XY = (FACE_CENTER[0] - 0.020, FACE_CENTER[1] + 0.062)
# How far the section's axis centreline runs past the seat face and the rim
# (model mm).
AXIS_OVERSHOOT_MM = 1.0

# Feature-export declarations in model frame (axis +Y, seat datum face at
# y = 0, rim at y = OVERALL_LENGTH; spans are model-Y extents). Turned sizes
# use .XX, tap drill uses DRILLED HOLES, countersink half-angle uses angular
# tolerance, countersink OD is MAX.  The sheet's one note states the waist's
# wall over the thread (rule 20; owner ruling 2026-11-29 (#3902) 1/4-20
# stud), under the name export_features reads a drawing's notes by.
DRAWING_NOTES = WAIST_WALL_NOTE
# Top-left of the note, under the face view, clear of the views and inside
# the left border.
NOTES_XY = (0.016, 0.085)
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_transgear_thumbnut"
_KEEP = (_SELF, "SECTION_KEEP")


def _knurl_flanks() -> tuple[PlanarFace, ...]:
    """Every flank of the straight knurl: the build cuts one V flute from a
    root at angle pi/N, between crests at 0 and 2 pi/N, and patterns it N
    times about the axis, so each flank is the plane through a crest and its
    neighbouring root, parallel to the axis.  Its outward normal points into
    the flute (the air at crest radius over the root)."""
    crest_r, root_r = HEAD_DIA / 2.0, KNURL_ROOT_DIA / 2.0
    pitch = 2.0 * math.pi / KNURL_TEETH
    flanks = []
    for tooth in range(KNURL_TEETH):
        crest_at = tooth * pitch
        for side in (-1.0, 1.0):
            root_at = crest_at + side * pitch / 2.0
            crest = (crest_r * math.cos(crest_at), crest_r * math.sin(crest_at))
            root = (root_r * math.cos(root_at), root_r * math.sin(root_at))
            air = (crest_r * math.cos(root_at), crest_r * math.sin(root_at))
            run = (crest[0] - root[0], crest[1] - root[1])
            normal = (-run[1], run[0])
            if normal[0] * (air[0] - crest[0]) + normal[1] * (air[1] - crest[1]) < 0:
                normal = (-normal[0], -normal[1])
            size = math.hypot(*normal)
            normal = (normal[0] / size, normal[1] / size)
            # Model X and Z: the flute is sketched on the Top plane.
            flanks.append(
                PlanarFace(
                    (normal[0], 0.0, normal[1]),
                    normal[0] * crest[0] + normal[1] * crest[1],
                )
            )
    return tuple(flanks)


part_metadata(
    model_sources=(
        "OVERALL_LENGTH",
        "HEAD_DIA",
        "HEAD_REAR_Y",
        "SEAT_DIA",
        "WAIST_DIA",
        "NECK_RADIUS",
        "DISH_DIA",
        "DISH_FLOOR_DIA",
        "DISH_DEPTH",
        "TAP_SPEC",
        "CSK_DIA",
    ),
    precision_sources=("DRAWING_PRECISION_BY_NAME",),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "y", "value": 0.0}, ("OVERALL_LENGTH",)),
        "outward": ([0.0, -1.0, 0.0], ("OVERALL_LENGTH",)),
    },
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), RIM_Y),),
    requirements=("length",),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": OVERALL_LENGTH},
            ("OVERALL_LENGTH", "RIM_Y"),
        ),
        "outward": ([0.0, 1.0, 0.0], ("RIM_Y",)),
        "length": (
            limits(OVERALL_LENGTH, _P["OverallLength"], unit=UNIT),
            ("OVERALL_LENGTH", "UNIT", _KEEP),
        ),
        "length_nominal": (OVERALL_LENGTH, ("OVERALL_LENGTH",)),
        "length_from": ("datum_end", (_KEEP,)),
    },
    precision={"length": _P["OverallLength"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=_knurl_flanks(),
    requirements=("dia", "knurl"),
    fields={
        "axis": ([0.0, 1.0, 0.0], ("HEAD_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("HEAD_DIA",)),
        "span": ([HEAD_REAR_Y, OVERALL_LENGTH], ("HEAD_REAR_Y", "OVERALL_LENGTH")),
        "dia": (
            limits(HEAD_DIA, _P["HeadDia"], unit=UNIT),
            ("HEAD_DIA", "UNIT", "KNURL_DIA_SUFFIX", _KEEP),
        ),
        "dia_nominal": (HEAD_DIA, ("HEAD_DIA",)),
        "knurl": (
            {
                "pattern": "straight",
                "tpi": KNURL_TPI,
                "tooth_angle_deg": KNURL_FLANK_ANGLE_DEG,
            },
            ("KNURL_TPI", "KNURL_FLANK_ANGLE_DEG", "KNURL_CALLOUT"),
        ),
        "callout": (
            f"{KNURL_CALLOUT}, Ø OVER KNURL",
            ("KNURL_CALLOUT", "KNURL_DIA_SUFFIX"),
        ),
    },
    precision={"dia": _P["HeadDia"]},
)
# The concave neck (owner ruling 2026-11-29 (#3902, operation video
# 2:07/3:35)): one toroidal face, the arc revolved about the axis, from the
# seat face to the head's rear face.  Its least diameter is the waist (the
# smallest the neck is turned); the seat Ø is the arc's end on the seat face;
# the radius is the form tool's; the three fix the arc.  The waist's wall
# over the thread is the sheet's note (rule 20).
requirement(
    "step_neck",
    kind="diameter",
    faces=(TorusFace(NECK_CENTRE[0], NECK_RADIUS),),
    requirements=("dia", "seat_dia", "radius", "wall_min"),
    fields={
        "axis": ([0.0, 1.0, 0.0], ("WAIST_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("WAIST_DIA",)),
        "span": ([0.0, HEAD_REAR_Y], ("HEAD_REAR_Y",)),
        "profile": ("concave_arc", ("NECK_CENTRE", "NECK_RADIUS")),
        "dia": (
            limits(WAIST_DIA, _P["WaistDia"], unit=UNIT),
            ("WAIST_DIA", "UNIT", _KEEP),
        ),
        "dia_nominal": (WAIST_DIA, ("WAIST_DIA",)),
        "dia_at": (WAIST_Y, ("WAIST_Y",)),
        "seat_dia": (
            limits(SEAT_DIA, _P["SeatDia"], unit=UNIT),
            ("SEAT_DIA", "UNIT", _KEEP),
        ),
        "seat_dia_nominal": (SEAT_DIA, ("SEAT_DIA",)),
        "radius": (
            limits(NECK_RADIUS, _P["NeckRadius"], unit=UNIT),
            ("NECK_RADIUS", "UNIT", _KEEP),
        ),
        "radius_nominal": (NECK_RADIUS, ("NECK_RADIUS",)),
        "wall_min": (
            WAIST_WALL_WORST,
            ("WAIST_WALL_WORST", "WAIST_WALL_NOTE", (_SELF, "DRAWING_NOTES")),
        ),
    },
    precision={
        "dia": _P["WaistDia"],
        "seat_dia": _P["SeatDia"],
        "radius": _P["NeckRadius"],
    },
)
requirement(
    "shoulder_head",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), -HEAD_REAR_Y),),
    requirements=("station",),
    fields={
        "plane": ({"frame": "model", "axis": "y", "value": HEAD_REAR_Y}, ("HEAD_REAR_Y",)),
        "outward": ([0.0, -1.0, 0.0], ("HEAD_REAR_Y",)),
        "station": (
            limits(HEAD_REAR_Y, _P["HeadRearY"], unit=UNIT),
            ("HEAD_REAR_Y", "UNIT", _KEEP),
        ),
        "station_nominal": (HEAD_REAR_Y, ("HEAD_REAR_Y",)),
        "station_from": ("datum_end", (_KEEP,)),
    },
    precision={"station": _P["HeadRearY"]},
)
requirement(
    "recess",
    kind="recess",
    faces=(
        ConeFace(
            math.degrees(math.atan2((DISH_DIA - DISH_FLOOR_DIA) / 2.0, DISH_DEPTH))
        ),
        PlanarFace((0.0, 1.0, 0.0), DISH_FLOOR_Y),
    ),
    requirements=("dia", "floor_dia", "depth"),
    fields={
        "axis": ([0.0, 1.0, 0.0], ("DISH_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("DISH_DIA",)),
        "span": ([DISH_FLOOR_Y, OVERALL_LENGTH], ("DISH_FLOOR_Y", "OVERALL_LENGTH")),
        "dia": (
            limits(DISH_DIA, _P["DishDia"], unit=UNIT),
            ("DISH_DIA", "UNIT", _KEEP),
        ),
        "dia_nominal": (DISH_DIA, ("DISH_DIA",)),
        "floor_dia": (
            limits(DISH_FLOOR_DIA, _P["DishFloorDia"], unit=UNIT),
            ("DISH_FLOOR_DIA", "UNIT", _KEEP),
        ),
        "floor_dia_nominal": (DISH_FLOOR_DIA, ("DISH_FLOOR_DIA",)),
        "depth": (
            limits(DISH_DEPTH, _P["DishDepth"], unit=UNIT),
            ("DISH_DEPTH", "UNIT", _KEEP),
        ),
        "depth_nominal": (DISH_DEPTH, ("DISH_DEPTH",)),
        "depth_from": ("far_end", (_KEEP,)),
        "shape": ("cone_to_flat_floor", ("DISH_DIA", "DISH_FLOOR_DIA", "DISH_DEPTH")),
    },
    precision={
        "dia": _P["DishDia"],
        "floor_dia": _P["DishFloorDia"],
        "depth": _P["DishDepth"],
    },
)
requirement(
    "tap",
    kind="threaded_hole",
    faces=(CylinderFace(TAP_DRILL_DIA),),
    requirements=("thread", "dia", "thru"),
    fields={
        "axis": ([0.0, 1.0, 0.0], ("TAP_SPEC",)),
        "at": ([0.0, 0.0, 0.0], ("TAP_SPEC",)),
        "span": ([0.0, OVERALL_LENGTH], ("OVERALL_LENGTH",)),
        "thread": (f"{THREAD} UNC-2B", ("THREAD", "TAP_SPEC")),
        "dia": (
            drilled_limits(TAP_DRILL_DIA, 3, unit=UNIT),
            ("TAP_DRILL_DIA", "UNIT", (_SELF, "THREAD_CALLOUT_XY")),
        ),
        "nominal_dia": (TAP_DRILL_DIA, ("TAP_DRILL_DIA",)),
        "thru": (True, ("TAP_SPEC",)),
        "callout": (f"{THREAD} UNC THRU ALL", ("THREAD", (_SELF, "THREAD_CALLOUT_XY"))),
    },
    precision={"dia": 3},
)
requirement(
    "countersinks",
    kind="countersink",
    faces=(ConeFace(CSK_HALF_ANGLE_DEG),),
    requirements=("dia_max", "half_angle"),
    fields={
        "axis": ([0.0, 1.0, 0.0], ("CSK_DIA",)),
        "dia_max": (CSK_DIA, ("CSK_DIA", "CSK_DIA_SUFFIX", _KEEP)),
        "half_angle": (
            limits(
                CSK_HALF_ANGLE_DEG,
                _P["CountersinkHalfAngle"],
                (angular_band_deg(), -angular_band_deg()),
            ),
            (
                "CSK_HALF_ANGLE_DEG",
                ("pd_transgear_thumbnut_spec", "CSK_HALF_ANGLE_MIN"),
                "CSK_INCLUDED_ANGLE_DEG",
            ),
        ),
        "half_angle_nominal": (CSK_HALF_ANGLE_DEG, ("CSK_HALF_ANGLE_DEG",)),
        "at_ends": (["datum_end", "recess"], ("CSK_QUALIFIER",)),
        "edge_of": ("tap", ("CSK_QUALIFIER",)),
        "callout": (
            f"Ø.{round(CSK_DIA / 0.254):02d}{CSK_DIA_SUFFIX} X {CSK_INCLUDED_ANGLE_DEG:.0f}° {CSK_QUALIFIER}",
            ("CSK_DIA", "CSK_DIA_SUFFIX", "CSK_INCLUDED_ANGLE_DEG", "CSK_QUALIFIER"),
        ),
    },
    precision={"half_angle": _P["CountersinkHalfAngle"]},
)
_SW_LINE_CENTER = 4  # swLineStyles_e.swLineCENTER

# How far A-A's axis may sit from where SECTION_KEEP assumes it, or off
# level, before it is moved or refused (sheet metres).
_SECTION_POSITION_TOL = 1e-4


def _turn_face_view(adapter: Any, face: Any) -> None:
    """Turn the face view a quarter so the cut on its vertical centreline is
    the Front plane (``FACE_VIEW_ANGLE``; draw_pd_transgear_knob_cup)."""
    native = _early_bound(face, "IView")
    native.Angle = FACE_VIEW_ANGLE
    if abs(math.remainder(float(native.Angle) - FACE_VIEW_ANGLE, 2.0 * math.pi)) > 1e-9:
        raise RuntimeError("failed to turn the thumbnut face view a quarter")
    rebuild_drawing(adapter, label="thumbnut face view turned")


def _axis_turn(seat: tuple[float, float], rim: tuple[float, float]) -> float:
    """The sheet angle of the rim-to-seat direction: 0 when the axis lies
    horizontal with the seat face right."""
    return math.atan2(seat[1] - rim[1], seat[0] - rim[0])


def _orient_section(adapter: Any, section: Any) -> None:
    """Lay A-A axis-horizontal, seat face right, its axis on SECTION_CENTER.

    Cut from the quarter-turned face view, A-A lies axis-horizontal; which
    end the seat takes is read, not assumed, and a half turn (no change to a
    solid of revolution's section) puts it on the right.  Any other turn
    means the cut is not the expected projection: refuse it.  The view is
    then moved by the axis's miss from where SECTION_KEEP puts it:
    ``SetViewPosition`` moves the ink by the difference from the Position it
    reads (run 20261001T142942518Z), so each pass moves by the measured miss
    and re-reads.
    """
    native = _early_bound(section, "IView")
    seat, rim = _seat_and_rim(adapter, native)
    turn = _axis_turn(seat, rim)
    if abs(turn) > 1e-6:
        if abs(abs(turn) - math.pi) > 1e-6:
            raise RuntimeError(
                f"thumbnut A-A axis runs {math.degrees(turn):.3f} deg off the "
                f"sheet's horizontal (seat {seat}, rim {rim})"
            )
        native.Angle = float(native.Angle) - turn
        rebuild_drawing(adapter, label="thumbnut section turned")
        seat, rim = _seat_and_rim(adapter, native)
    expected = ((SEAT_X, SECTION_CENTER[1]), (RIM_X, SECTION_CENTER[1]))
    for attempt in range(4):
        if all(
            math.dist(actual, wanted) <= _SECTION_POSITION_TOL
            for actual, wanted in zip((seat, rim), expected, strict=True)
        ):
            break
        middle = ((seat[0] + rim[0]) / 2.0, (seat[1] + rim[1]) / 2.0)
        position = tuple(float(value) for value in native.Position)
        moved = [
            position[axis] + SECTION_CENTER[axis] - middle[axis] for axis in (0, 1)
        ]
        _telemetry.info(
            f"thumbnut section pass {attempt}: position={position} seat={seat} rim={rim}"
        )
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to centre thumbnut section A-A")
        rebuild_drawing(adapter, label="thumbnut section centred")
        seat, rim = _seat_and_rim(adapter, native)
    else:
        raise RuntimeError(
            f"thumbnut A-A axis ends at seat {seat}, rim {rim}; wanted {expected}"
        )
    _telemetry.info(
        f"thumbnut A-A axis horizontal: angle={float(native.Angle):.6f} rad, "
        f"turn={turn:.6f}, seat={seat}, rim={rim}"
    )


def _seat_and_rim(
    adapter: Any, view: Any
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Sheet points of the seat face and the rim on the nut axis."""
    seat = model_point_in_view(adapter, view, (0.0, 0.0, 0.0), label="thumbnut seat")
    rim = model_point_in_view(
        adapter, view, (0.0, OVERALL_LENGTH / 1000.0, 0.0), label="thumbnut rim"
    )
    return seat, rim


def _assert_native_thread(display: Any) -> None:
    """Read the real Hole Wizard callout; never substitute typed dimensions."""
    display = _early_bound(display, "IDisplayDimension")
    texts = [display.GetText(part) for part in (1, 2, 3, 4)]
    if any(not isinstance(text, str) for text in texts):
        raise RuntimeError("thumbnut native thread callout has an invalid readback")
    resolved = "".join(texts).replace(" ", "").replace("#", "").upper()
    if THREAD.replace("#", "") not in resolved or "UNC" not in resolved or "2B" not in resolved:
        raise RuntimeError(f"thumbnut native thread callout does not carry the source thread: {texts!r}")


@_telemetry.traced("drawing.thumbnut.tap_callout_thread_class")
def _omit_thread_class(display: Any) -> None:
    """Rule 2: the title block's THREADS row owns class 2B; the native tap
    variables stay live (draw_dt_cone_swing_platform's pattern).  Run
    20261024T041438788Z's review gated on the callout restating it."""
    if TAP_SPEC.thread_class != "2B":
        raise RuntimeError(
            "thumbnut tap: only the title block's default class 2B may be "
            f"omitted, got {TAP_SPEC.thread_class!r}"
        )
    omit_title_block_thread_class(display, label=f"thumbnut {THREAD} tap")
    native = _early_bound(display, "IDisplayDimension")
    resolved = [str(native.GetText(part) or "") for part in (1, 2, 3, 4)]
    if any(TAP_SPEC.thread_class in text for text in resolved):
        raise RuntimeError(f"thumbnut tap callout still prints its class: {resolved!r}")


def _set_dimension_affixes(adapter: Any, annotations: list[Any]) -> None:
    """Write each DIMENSION_PREFIXES / DIMENSION_SUFFIXES text, read back."""
    remaining = {
        (name, part): text
        for part, texts in (
            (_DIMENSION_TEXT_PREFIX, DIMENSION_PREFIXES),
            (_DIMENSION_TEXT_SUFFIX, DIMENSION_SUFFIXES),
        )
        for name, text in texts.items()
    }
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        for key in [key for key in remaining if key[0] == name]:
            text = remaining.pop(key)
            display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
            display.SetText(key[1], text)
            if str(display.GetText(key[1]) or "") != text:
                raise RuntimeError(f"thumbnut {name} text {text!r} did not persist")
    if remaining:
        raise RuntimeError(f"no thumbnut dimension for affixes: {sorted(remaining)}")


def _pin_sheet_scale(adapter: Any) -> None:
    """Hold the sheet at its printed 3:1 before section A-A is cut.

    Placing a model view drifts the sheet scale, and a native section caption
    carries a scale field when its view's scale differs from the sheet's at
    creation (draw_fr_top_frame._pin_sheet_scale): the screen review read
    SECTION A-A's "SCALE 3 : 1" as restating the title block (rule 9).
    """
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    sheet = adapter._get_attr_or_call(ddoc, "GetCurrentSheet")
    if sheet is None:
        raise RuntimeError("no active thumbnut sheet to pin before section A-A")
    if not sheet.SetScale(SHEET_SCALE[0], SHEET_SCALE[1], False, False):
        raise RuntimeError("failed to pin the thumbnut sheet at 3:1")
    properties = list(adapter._get_attr_or_call(sheet, "GetProperties2") or [])
    if len(properties) < 4 or (float(properties[2]), float(properties[3])) != SHEET_SCALE:
        raise RuntimeError(f"thumbnut sheet scale did not persist: {properties!r}")


@_telemetry.traced("drawing.thumbnut.arrows_inside")
def _set_arrows_inside(adapter: Any, annotations: list[Any]) -> None:
    """Stand each ARROWS_INSIDE dimension's arrows inside its extension lines,
    read back (draw_mg_magnifying_wheel's _set_arrows_inside)."""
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
            raise RuntimeError(f"thumbnut {name} did not keep its arrows inside")
    if remaining:
        raise RuntimeError(f"no thumbnut dimension to set arrows inside: {sorted(remaining)}")


# How far past the part A-A's outline may stand before it is read as holding
# stray ink (sheet m): SolidWorks pads a view's outline 5.588 mm past its
# ink (runs 20261129T103739606Z and 20261130T123926464Z, on the edges the
# stray axis left alone).
_SECTION_OUTLINE_SLACK = 0.008


def _section_outline_limits() -> tuple[float, float, float, float]:
    """The box A-A's outline must stay in: the turned profile and the axis's
    overshoot, padded by ``_SECTION_OUTLINE_SLACK``."""
    overshoot = AXIS_OVERSHOOT_MM * _S / 1000.0
    return (
        RIM_X - overshoot - _SECTION_OUTLINE_SLACK,
        HEAD_BOTTOM - _SECTION_OUTLINE_SLACK,
        SEAT_X + overshoot + _SECTION_OUTLINE_SLACK,
        HEAD_TOP + _SECTION_OUTLINE_SLACK,
    )


def _assert_section_outline(native: Any) -> None:
    """Refuse A-A's outline grown past its profile: ink authored in the
    view's sketch at sheet coordinates prints elsewhere and drags the
    view's linked caption with the outline."""
    outline = tuple(float(value) for value in native.GetOutline())
    limits = _section_outline_limits()
    if len(outline) != 4 or not (
        outline[0] >= limits[0]
        and outline[1] >= limits[1]
        and outline[2] <= limits[2]
        and outline[3] <= limits[3]
    ):
        raise RuntimeError(
            f"thumbnut section A-A outline {outline!r} leaves its profile's box {limits!r}"
        )


def _assert_axis_placed(
    adapter: Any, centerline: Any, points: list[tuple[float, ...]]
) -> None:
    """Fail when the axis's endpoints are not where they were authored
    (draw_pn_pen_v_block ``_assert_centreline_placed``)."""
    line = _early_bound(centerline, "ISketchLine")
    for expected, accessor in zip(points, ("GetStartPoint2", "GetEndPoint2")):
        point = _early_bound(adapter._get_attr_or_call(line, accessor), "ISketchPoint")
        actual = [
            float(adapter._get_attr_or_call(point, axis)) for axis in ("X", "Y", "Z")
        ]
        drift = max(abs(a - b) for a, b in zip(actual, expected))
        if drift > 1e-9:
            raise RuntimeError(
                f"thumbnut section axis {accessor[3:-6].lower()} point sits "
                f"{drift * 1000.0:.4g} mm from where it was authored "
                f"({actual} instead of {list(expected)})"
            )


@_telemetry.traced("drawing.thumbnut.section_axis")
def _add_section_axis(adapter: Any, section: Any) -> None:
    """Draw the nut's axis through section A-A, past the seat and the rim.

    A short stub of the countersink sketch's axis left the reader to infer
    the cone's reference (machinist review round 2).  The ends are the model
    axis projected through the section's own transform, so the line is the
    axis itself whichever way the section was turned to lie seat right.

    Run 20261130T123926464Z drew it sheet-owned after ``EditSheet`` at the
    sheet sketch's scale, as every run before had, but A-A held the sketch:
    the axis printed off the sheet's lower left, A-A's outline grew to hold
    it and its linked SECTION A-A caption followed the outline below the
    sheet.  So this is draw_pn_pen_v_block's view-owned recipe: A-A
    activated, each sheet point mapped through the view sketch's
    ModelToSketchTransform, the line added straight to the database, its
    endpoints read back, then A-A's outline held to the profile's box.
    """
    native = _early_bound(section, "IView")
    overshoot = AXIS_OVERSHOOT_MM / 1000.0
    ends = [
        model_point_in_view(adapter, section, (0.0, y, 0.0), label=f"thumbnut axis {name}")
        for name, y in (
            ("past the seat", -overshoot),
            ("past the rim", OVERALL_LENGTH / 1000.0 + overshoot),
        )
    ]
    if abs(ends[0][1] - ends[1][1]) > 1e-6 or ends[0][0] <= ends[1][0]:
        raise RuntimeError(f"thumbnut section axis is not horizontal seat right: {ends!r}")
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, section)):
        raise RuntimeError("failed to activate thumbnut section A-A for its axis")
    draw.ClearSelection2(True)
    sketch = _early_bound(native.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = [
        tuple(
            float(value)
            for value in _early_bound(
                _early_bound(
                    utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
                ).MultiplyTransform(transform),
                "IMathPoint",
            ).ArrayData
        )
        for x, y in ends
    ]
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        centerline = manager.CreateCenterLine(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if centerline is None:
        raise RuntimeError("failed to create the thumbnut axis in section A-A")
    _assert_axis_placed(adapter, centerline, points)
    # A view sketch line otherwise prints in the under-defined sketch blue.
    segment = _early_bound(centerline, "ISketchSegment")
    segment.Color = 0  # COLORREF black
    segment.Style = _SW_LINE_CENTER
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="thumbnut section axis")
    if int(segment.Color) != 0 or int(segment.Style) != _SW_LINE_CENTER:
        raise RuntimeError(
            "thumbnut section axis did not keep black centerline font: "
            f"color={int(segment.Color)}, style={int(segment.Style)}"
        )
    _assert_axis_placed(adapter, centerline, points)
    _assert_section_outline(native)
    _telemetry.info(
        f"thumbnut section axis drawn {ends[0]!r} -> {ends[1]!r} "
        f"(view sketch {points[0]!r} -> {points[1]!r})"
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open thumbnut source", adapter.open_model(str(SOURCE)))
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
        adapter, property_view=PART_STEM, scale=SHEET_SCALE, layout=SPEC.layout,
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Transgear Thumbnut Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "transgear thumbnut; turned and knurled brass",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    face = place_view(adapter, str(SOURCE), "*Top", *FACE_CENTER, scale=VIEW_SCALE)
    _turn_face_view(adapter, face)
    _pin_sheet_scale(adapter)
    section = create_section_view(
        adapter,
        face,
        line_start=SECTION_LINE[0],
        line_end=SECTION_LINE[1],
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="thumbnut axial section",
    )
    _orient_section(adapter, section)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    for view in (face, section, iso):
        set_hidden_lines_removed(adapter, view)

    face_annotations = curate_view_dimensions(
        adapter,
        face,
        keep=FACE_KEEP,
        view_label="face",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    section_annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="axial section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them
    # on the dimensions it prints (the half angle is curated away: the
    # countersink callout states its 90°).
    assert_imported_precision(
        adapter,
        [*face_annotations, *section_annotations],
        {
            name: places
            for name, places in DRAWING_PRECISION_BY_NAME.items()
            if name in FACE_KEEP or name in SECTION_KEEP
        },
    )
    set_dimension_callouts(
        adapter,
        section_annotations,
        _printable_above_callouts(DIMENSION_CALLOUTS_ABOVE),
        location="above",
    )
    set_dimension_callouts(
        adapter, section_annotations, DIMENSION_CALLOUTS_BELOW, location="below"
    )
    _set_dimension_affixes(adapter, section_annotations)
    _set_arrows_inside(adapter, section_annotations)
    if not auto_center_marks(adapter, face, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to the thumbnut face view")
    _add_section_axis(adapter, section)
    # The tap-drill edge under the front countersink: the one visible circle
    # of the Hole Wizard feature from the front.
    thread_callout = add_native_hole_callout(
        adapter,
        face,
        edge=visible_circle_edge(adapter, face, TAP_DRILL_DIA),
        callout_xy=THREAD_CALLOUT_XY,
        label=f"{THREAD} UNC-2B through thread",
    )
    _assert_native_thread(thread_callout)
    _omit_thread_class(thread_callout)
    set_hole_callout_precision(
        thread_callout, {"hw-thrutapdrldia": 3}, label=f"{THREAD} through thread"
    )
    # Rule 20: the waist's wall over the thread, stated once as a fact.
    if add_note(adapter, DRAWING_NOTES, *NOTES_XY) is None:
        raise RuntimeError("failed to add the thumbnut's waist wall note")
    # Last, once A-A's ink is complete: the linked caption moves with the
    # view's outline, so its read-back position is the one that prints.
    position_section_caption(
        adapter, section, SECTION_CAPTION_XY, label="thumbnut section A-A"
    )

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Transgear Thumbnut Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        # Remove SolidWorks' automatic "Tapped Hole" note on the face view,
        # which duplicates the native hole callout and crosses its leader.
        redundant_note_substrings=("Tapped Hole",),
        expected_redundant_notes=1,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

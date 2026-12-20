r"""Create the curated machinist drawing for the crank handle.

A turned, ebonized oak pear grip (book ch. 11).  Owner ruling 2026-12-02
(Q40 B, simplified custom handle): one piece of oak turned in one chucking,
no tenon -- the nose at Ø.50 bears on the loose brass ring MHA-DT-34, a 3/16
hole runs through for the MHA-DT-32 shoulder, and the butt is counterbored
for that screw's head, the bright disc.  A flared waist, an S-curve swell to
the maximum and a domed butt whose end round crests on the flat oak end
(user rulings 2026-09-30, concept v4).

The sheet is plain (user ruling 2026-09-29): no datums, feature-control frames
or basic dimensions, and no general notes (MHA-DT-08 machinist review of
2026-10-18).  The longitudinal section A-A, taken on the end view's vertical
centre line, is the handle's length view (drawing-guidelines.md rule 11
(turned parts read like the lathe)): the profile, the drilled hole and the
counterbore all sketch on the Front plane the section lies in, so every size
prints there.  The stations stack above it in a baseline from the nose face,
with the tangency-fixed radii as references beneath them; the nose-to-floor
length, which sets the handle's end play, runs inside the open hole; the
diameters are dimensioned across their own cut, their text on shelves clear of
the section; the counterbore's floor corner carries its R.012 MAX single limit
with the head that seats on it.  The end view stands on the section's axis
and carries the cutting plane.  The sheet prints decimal inch (#290,
``drawing_unit: in``).

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_crank_handle.py dt-crank-handle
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
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_torus import TorusFace
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _section_axis import create_section_axis_centerline, position_section_caption
from _session import run_build
import _telemetry
import dt_crank_handle_spec as spec
from dt_crank_handle_spec import (
    COUNTERBORE_DEPTH,
    COUNTERBORE_FLOOR_X,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    END_ROUND_CENTER,
    FLARE_CENTER,
    HANDLE_MAX_DIA,
    INFLECTION,
    INSIDE_CORNER_R_MAX,
    INSIDE_CORNER_R_TOL_TYPE,
    NOSE_X,
    OAK_END_X,
    PEAK_X,
    REFERENCE_DIMENSIONS,
    REFERENCE_RADII,
    S_CONCAVE_CENTER,
    S_CONVEX_CENTER,
    S_CONVEX_R,
    TANGENT_POINT_DIAMETERS,
    WAIST_X,
    UNIT,
)
from dt_crank_handle_notes import (
    COUNTERBORE_FLOOR_CALLOUT,
    NOSE_TO_FLOOR_CALLOUT,
    PIVOT_BORE_CALLOUT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_crank_handle"]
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

# The traveler's requirements (cad/process/dt_crank_handle): the model frame
# is the revolve's, X along the axis from the MHA-DT-10 arm face, the nose
# face at NOSE_X; every station prints from that face.
_P = DRAWING_PRECISION_BY_NAME
_NOTES = "dt_crank_handle_notes"


def _xx(value: float, name: str) -> list[float]:
    """``value``'s printed limits at the places the sheet prints ``name`` at."""
    return limits(value, _P[name], unit=UNIT)


part_metadata(
    model_sources=("NOSE_X", "WAIST_X", "PEAK_X", "COUNTERBORE_FLOOR_X", "OAK_END_X"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
# The nose face, bearing on the loose MHA-DT-34 ring: the stations' origin;
# its diameter at .XX is the edge where the flare starts.
requirement(
    "nose_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), -NOSE_X),),
    requirements=("plane", "dia"),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": NOSE_X}, ("NOSE_X",)),
        "outward": ([-1.0, 0.0, 0.0], ("NOSE_X",)),
        "dia": (_xx(spec.NOSE_DIA, "NoseDia"), ("NOSE_DIA", "UNIT")),
        "dia_nominal": (spec.NOSE_DIA, ("NOSE_DIA",)),
        "bears_on": (spec.RING_NUMBER, ("RING_NUMBER",)),
        "wall_min": (spec.NOSE_WALL_MIN, ("NOSE_WALL_MIN",)),
    },
    precision={"dia": _P["NoseDia"]},
)
# The grip's profile: the flare to the waist, the S-curve to the swell and
# the dome to the end round; the stations from the nose face and the
# diameters at .XX, the tangency-fixed radii and the tangent point's diameter
# references.  The faces named are the profile's tori with their tube
# centres off the axis (the S-curve's convex arc and the dome turn about
# centres below it); the corners at the swell bound the part across the axis.
requirement(
    "grip",
    kind="profile",
    faces=(
        TorusFace(spec.WAIST_R + spec.FLARE_R, spec.FLARE_R, (WAIST_X, 0.0, 0.0)),
        TorusFace(spec.WAIST_R + spec.S_CONCAVE_R, spec.S_CONCAVE_R, (WAIST_X, 0.0, 0.0)),
        TorusFace(spec.END_ROUND_CY, spec.END_ROUND_R, (spec.END_ROUND_CX, 0.0, 0.0)),
    ),
    requirements=(
        "waist_station",
        "waist_dia",
        "inflection_station",
        "peak_station",
        "peak_dia",
        "crest_dia",
        "end_round_r",
    ),
    fields={
        "axis": ([1.0, 0.0, 0.0], ("NOSE_X",)),
        "station_from": ("nose_end", ("NOSE_X",)),
        "corners": (
            [
                [PEAK_X, spec.PEAK_R, 0.0],
                [PEAK_X, -spec.PEAK_R, 0.0],
                [PEAK_X, 0.0, spec.PEAK_R],
                [PEAK_X, 0.0, -spec.PEAK_R],
            ],
            ("PEAK_X", "PEAK_R"),
        ),
        "waist_station": (_xx(WAIST_X - NOSE_X, "WaistStation"), ("WAIST_X", "NOSE_X", "UNIT")),
        "waist_station_nominal": (WAIST_X - NOSE_X, ("WAIST_X", "NOSE_X")),
        "waist_dia": (_xx(2.0 * spec.WAIST_R, "WaistDia"), ("WAIST_R", "UNIT")),
        "waist_dia_nominal": (2.0 * spec.WAIST_R, ("WAIST_R",)),
        "waist_wall_min": (spec.WAIST_WALL_MIN, ("WAIST_WALL_MIN",)),
        "inflection_station": (
            _xx(spec.INFLECTION_X - NOSE_X, "InflectionStation"),
            ("INFLECTION_X", "NOSE_X", "UNIT"),
        ),
        "inflection_station_nominal": (spec.INFLECTION_X - NOSE_X, ("INFLECTION_X", "NOSE_X")),
        "inflection_dia_ref": (2.0 * INFLECTION[1], ("INFLECTION", "TANGENT_POINT_DIAMETERS")),
        "peak_station": (_xx(PEAK_X - NOSE_X, "PeakStation"), ("PEAK_X", "NOSE_X", "UNIT")),
        "peak_station_nominal": (PEAK_X - NOSE_X, ("PEAK_X", "NOSE_X")),
        "peak_dia": (_xx(HANDLE_MAX_DIA, "PeakDia"), ("HANDLE_MAX_DIA", "UNIT")),
        "peak_dia_nominal": (HANDLE_MAX_DIA, ("HANDLE_MAX_DIA",)),
        "crest_dia": (_xx(spec.CREST_DIA, "CrestDia"), ("CREST_DIA", "UNIT")),
        "crest_dia_nominal": (spec.CREST_DIA, ("CREST_DIA",)),
        "end_round_r": (_xx(spec.END_ROUND_R, "EndRoundR"), ("END_ROUND_R", "UNIT")),
        "end_round_r_nominal": (spec.END_ROUND_R, ("END_ROUND_R",)),
        "flare_r_ref": (spec.FLARE_R, ("FLARE_R", "REFERENCE_RADII")),
        "s_concave_r_ref": (spec.S_CONCAVE_R, ("S_CONCAVE_R", "REFERENCE_RADII")),
        "s_convex_r_ref": (S_CONVEX_R, ("S_CONVEX_R", "REFERENCE_RADII")),
        "dome_r_ref": (spec.DOME_R, ("DOME_R", "REFERENCE_RADII")),
        "flare_center": (list(FLARE_CENTER), ("FLARE_CENTER",)),
        "s_concave_center": (list(S_CONCAVE_CENTER), ("S_CONCAVE_CENTER",)),
        "s_convex_center": (list(S_CONVEX_CENTER), ("S_CONVEX_CENTER",)),
        "dome_center": (list(spec.DOME_CENTER), ("DOME_CENTER",)),
        "end_round_center": (list(END_ROUND_CENTER), ("END_ROUND_CENTER",)),
        "dome_end": (list(spec.DOME_END), ("DOME_END",)),
    },
    precision={
        "waist_station": _P["WaistStation"],
        "waist_dia": _P["WaistDia"],
        "inflection_station": _P["InflectionStation"],
        "peak_station": _P["PeakStation"],
        "peak_dia": _P["PeakDia"],
        "crest_dia": _P["CrestDia"],
        "end_round_r": _P["EndRoundR"],
    },
)
# The oak's butt end, flat round the counterbore: the overall from the nose
# face, a reference (the nose-to-floor length and the depth print).
requirement(
    "butt_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), OAK_END_X),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": OAK_END_X}, ("OAK_END_X",)),
        "outward": ([1.0, 0.0, 0.0], ("OAK_END_X",)),
        "station": (spec.OVERALL_LENGTH, ("OVERALL_LENGTH", "REFERENCE_DIMENSIONS")),
        "station_from": ("nose_end", ("NOSE_X",)),
    },
)
# The counterbore the MHA-DT-32 head sits in: diameter and depth at .XX; the
# floor corner's single limit.
requirement(
    "counterbore",
    kind="counterbore",
    faces=(CylinderFace(spec.COUNTERBORE_DIA),),
    requirements=("dia", "depth", "corner_radius_max"),
    fields={
        "axis": ([-1.0, 0.0, 0.0], ("COUNTERBORE_DIA",)),
        "at": ([OAK_END_X, 0.0, 0.0], ("OAK_END_X",)),
        "dia": (_xx(spec.COUNTERBORE_DIA, "CounterboreDia"), ("COUNTERBORE_DIA", "UNIT")),
        "dia_nominal": (spec.COUNTERBORE_DIA, ("COUNTERBORE_DIA",)),
        "depth": (_xx(COUNTERBORE_DEPTH, "CounterboreDepth"), ("COUNTERBORE_DEPTH", "UNIT")),
        "depth_nominal": (COUNTERBORE_DEPTH, ("COUNTERBORE_DEPTH",)),
        "corner_radius_max": (
            INSIDE_CORNER_R_MAX,
            ("INSIDE_CORNER_R_MAX", "INSIDE_CORNER_R_TOL_TYPE"),
        ),
        "wall_min": (spec.BUTT_WALL_MIN, ("BUTT_WALL_MIN",)),
    },
    precision={
        "dia": _P["CounterboreDia"],
        "depth": _P["CounterboreDepth"],
        "corner_radius_max": _P["CounterboreFloorRadius"],
    },
)
# The counterbore's floor, the MHA-DT-32 head's seat: it stands the
# nose-to-floor length from the nose face at .XXX (it sets the end play).
requirement(
    "head_seat",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), COUNTERBORE_FLOOR_X),),
    requirements=("plane", "station"),
    fields={
        "plane": (
            {"frame": "model", "axis": "x", "value": COUNTERBORE_FLOOR_X},
            ("COUNTERBORE_FLOOR_X",),
        ),
        "outward": ([1.0, 0.0, 0.0], ("COUNTERBORE_FLOOR_X",)),
        "station": (
            limits(spec.NOSE_TO_FLOOR, _P["NoseToFloor"], unit=UNIT),
            ("NOSE_TO_FLOOR", "NOSE_TO_FLOOR_PLACES", "UNIT", (_NOTES, "NOSE_TO_FLOOR_CALLOUT")),
        ),
        "station_nominal": (spec.NOSE_TO_FLOOR, ("NOSE_TO_FLOOR",)),
        "station_from": ("nose_end", ("NOSE_X",)),
        "seats": (spec.SCREW_NUMBER, ("SCREW_NUMBER", (_NOTES, "COUNTERBORE_FLOOR_CALLOUT"))),
    },
    precision={"station": _P["NoseToFloor"]},
)
# The pivot hole: the 3/16 drill's, at DRILLED HOLES, drilled from the
# counterbore's floor through the nose.
requirement(
    "pivot_bore",
    kind="hole",
    faces=(CylinderFace(spec.PIVOT_BORE_DIA),),
    requirements=("dia", "thru"),
    fields={
        "axis": ([-1.0, 0.0, 0.0], ("PIVOT_BORE_DIA",)),
        "at": ([COUNTERBORE_FLOOR_X, 0.0, 0.0], ("COUNTERBORE_FLOOR_X",)),
        "span": ([NOSE_X, COUNTERBORE_FLOOR_X], ("NOSE_X", "COUNTERBORE_FLOOR_X")),
        "dia": (
            drilled_limits(spec.PIVOT_BORE_DIA, _P["PivotBoreDia"], unit=UNIT),
            ("PIVOT_BORE_DIA", "PIVOT_BORE_BAND", "UNIT"),
        ),
        "nominal_dia": (spec.PIVOT_BORE_DIA, ("PIVOT_BORE_DIA",)),
        "thru": (True, ((_NOTES, "PIVOT_BORE_CALLOUT"),)),
        "process": ("drill", ((_NOTES, "PIVOT_BORE_CALLOUT"),)),
        "drill": (spec.PIVOT_BORE_DRILL, ("PIVOT_BORE_DRILL", (_NOTES, "PIVOT_BORE_CALLOUT"))),
        "eccentricity_max": (spec.BORE_ECCENTRICITY, ("BORE_ECCENTRICITY",)),
    },
    precision={"dia": _P["PivotBoreDia"]},
)

# 4:1 gives the five-arc profile room for its stations, diameters and radii:
# the section reads 224 x 84 on the sheet.
SHEET_SCALE = (4.0, 1.0)
VIEW_SCALE = (4, 1)
_S = SHEET_SCALE[0] / 1000.0

# Section lays the handle axis horizontal (nose left, butt right), centred on
# the oak extent; end view shares the axis height. The axis sits low enough
# that the S-curve concave centre falls below the station rows so its radius
# line crosses none of them.
FRONT_BBOX_CX = (NOSE_X + OAK_END_X) / 2.0
FRONT_CENTER = (0.162, 0.130)
RIGHT_CENTER = (0.362, FRONT_CENTER[1])
# Section caption sits centred directly beneath Section A-A, clear of the
# nose-to-floor length line and left of the title block.  The 1:1 isometric
# sits in Zone D1 above the end view (aligned on RIGHT_CENTER[0]) with its
# label paired directly beneath it, clear of the A-A top cutting-plane letter.
CAPTION_XY = (FRONT_CENTER[0], 0.058)
ISO_CENTER = (RIGHT_CENTER[0], 0.234)
ISO_NOTE_POS = (0.333, 0.204)

# swUserPreferenceIntegerValue_e.swDetailingSectionViewLineStyleDisplay = 542,
# StandardWithConnector = 0 (swconst.tlb R2026x): draw the cutting-plane line
# whole from arrow to arrow (rule 9).
_SECTION_LINE_STYLE_PREFERENCE = 542
_SECTION_LINE_WITH_CONNECTOR = 0
# swAnnotationType_e.swCenterMarkSym: the template auto-places the end view's
# bore centre mark, so only insert one if absent (avoids duplicate-annotation).
_CENTER_MARK_ANNOTATION = 13

END_R = HANDLE_MAX_DIA * _S / 2.0


def _front_x(model_x_mm: float) -> float:
    """Sheet X of a model station (x from the arm face) on the section."""
    return FRONT_CENTER[0] + (model_x_mm - FRONT_BBOX_CX) * _S


def _front_y(model_y_mm: float) -> float:
    """Sheet Y of a model height (up from the axis) on the section."""
    return FRONT_CENTER[1] + model_y_mm * _S


def _on_radius(
    center: tuple[float, float], distance_mm: float, degrees: float
) -> tuple[float, float]:
    """Sheet point ``distance_mm`` from a model arc centre at ``degrees`` CCW."""
    angle = math.radians(degrees)
    return (
        _front_x(center[0] + distance_mm * math.cos(angle)),
        _front_y(center[1] + distance_mm * math.sin(angle)),
    )


# Rows above the section, the stations in a baseline from the nose face: the
# one that ends at the waist below the S-curve's concave centre but above the
# flare radius's foreshortened jog, the three that run past it above it; the
# counterbore depth from the oak end on the second row.
_ROW = (0.226, 0.205, 0.242, 0.250, 0.258)
# Offset diameter text right of its target endpoint so every shelf runs right.
_SHELF = 0.0015
_BELOW = 0.098
_CALLOUT_ROW = 0.080
# The nose-to-floor length runs under the section, below the swell, its
# extension lines down from the nose face and the counterbore floor, its text
# left of the drilled hole's so the hole's leader stops above its line.
_UNDER_SWELL_Y = _front_y(-HANDLE_MAX_DIA / 2.0)
# Its line prints about 5 mm under the text: kept 5 mm over the title block.
_LENGTH_ROW = _UNDER_SWELL_Y - 0.013
FRONT_KEEP = {
    "WaistStation": (_front_x((NOSE_X + WAIST_X) / 2.0), _ROW[0]),
    "InflectionStation": (_front_x((NOSE_X + INFLECTION[0]) / 2.0), _ROW[2]),
    "PeakStation": (_front_x((NOSE_X + PEAK_X) / 2.0), _ROW[3]),
    "OverallLength": (_front_x(FRONT_BBOX_CX), _ROW[4]),
    "CounterboreDepth": (_front_x(OAK_END_X - COUNTERBORE_DEPTH / 2.0), _ROW[1]),
    "NoseToFloor": (_front_x(NOSE_X) + 0.040, _LENGTH_ROW),
    # Place the concave callouts just above their arcs, between station
    # extensions. Route the convex leader right of the head-seat block. The
    # flare's foreshortened jog runs on past its text toward the centre, its
    # centre mark 52 mm (sheet) over this point, under the waist row.
    "FlareR": _on_radius(FLARE_CENTER, spec.FLARE_R - 2.5, 261.0),
    "SConcaveR": _on_radius(S_CONCAVE_CENTER, spec.S_CONCAVE_R - 6.0, 284.0),
    "SConvexR": _on_radius(S_CONVEX_CENTER, S_CONVEX_R + 10.5, 97.0),
    # Left-side keep keeps the dome radius clear of the counterbore depth's
    # extension lines and the end-round callout.
    "DomeR": (_front_x(OAK_END_X) - 0.030, 0.185),
    "EndRoundR": _on_radius(END_ROUND_CENTER, 8.1, 42.5),
    # Diameters across their own cut: the nose's left of the nose face, its
    # shelf running left; the waist's shelf under the section; the
    # counterbore's below it, above the title block; the drilled hole's under
    # the swell's left flank, clear of the swell and above the nose-to-floor
    # line.
    "NoseDia": (_front_x(NOSE_X) - 0.004, _BELOW),
    "WaistDia": (_front_x(WAIST_X) + _SHELF, _BELOW),
    # InflectionDia sits 7 mm below the waist row so it clears the dropping
    # swell outline.
    "InflectionDia": (_front_x(INFLECTION[0]) + _SHELF, _BELOW - 0.007),
    "PivotBoreDia": (_front_x(PEAK_X) - 0.035, _UNDER_SWELL_Y - 0.007),
    "CounterboreDia": (
        _front_x(OAK_END_X - COUNTERBORE_DEPTH) + 0.0055,
        _CALLOUT_ROW + 0.0015,
    ),
    # The swell's diameter reads above the section, beside the swell
    # station's extension line.
    "PeakDia": (_front_x(PEAK_X) + 2.0 * _SHELF, 0.225),
    # Crest diameter sits mid-span between its extension lines (y=0.096..0.164),
    # clear of both arrowheads, the counterbore text on the left and the end
    # view outline on the right.
    "CrestDia": (_front_x(OAK_END_X) + 0.025, FRONT_CENTER[1]),
    # Counterbore floor corner block sits up-left over the swell's left flank,
    # left of the swell station's extension line, its leader entering the oak
    # under the swell's top and landing on the corner's upper-left quarter
    # (about 160 deg from the arc centre).
    "CounterboreFloorRadius": (_front_x(COUNTERBORE_FLOOR_X) - 0.085, 0.1852),
}

# Every band renders from its model dimension; the callouts carry the drill,
# the end play the nose-to-floor length sets and the head seating on the
# inside corner (drawing-guidelines.md rules 4 and 7).
DIMENSION_CALLOUTS = {
    "PivotBoreDia": PIVOT_BORE_CALLOUT,
    "NoseToFloor": NOSE_TO_FLOOR_CALLOUT,
    "CounterboreFloorRadius": COUNTERBORE_FLOOR_CALLOUT,
}
# The inside corner's text sits inside its arc's span (up-left of its centre,
# its upper-left quarter), so its leader lands on the arc itself.
INSIDE_CORNER_ARC_EXTENSION = {
    "CounterboreFloorRadius": False,
}
RADII = (*sorted(REFERENCE_RADII), "EndRoundR")
# The flare's centre lies above the sheet: drawn in full, its radius line
# would run from the arc through the station rows and out of the border.
SHORTENED_RADII = frozenset({"FlareR"})
CUT_START = (RIGHT_CENTER[0], RIGHT_CENTER[1] - END_R - 0.006)
CUT_END = (RIGHT_CENTER[0], RIGHT_CENTER[1] + END_R + 0.006)
_ARROWS_OUTSIDE = 1  # swDimensionArrowsSide_e.swDimArrowsOutside


def _style_radius(
    adapter: Any, annotation: Any, *, name: str, reference: bool, shortened: bool
) -> None:
    """Arrow outside, no solid leader: the convex arcs' leaders run from the
    text to the arc and stop there, since the swell and dome centres lie off
    the sheet (draw_ch_fulcrum_keeper._set_crown_reference).
    A tangency-fixed radius prints as the reference "(R59.5)"; the bare "("
    prefix of set_reference_dimension would replace SolidWorks' own radius
    glyph, so whatever prefix the display carries stays behind it.
    A shortened radius (``IDisplayDimension::ShortenedRadius``) draws the
    jogged line that stops short of a centre beyond the sheet; an ignored put
    still returns, so the flag is read back (draw_pd_latch_hook._shorten_radii)."""
    annotation = _early_bound(annotation, "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    if bool(display.Diametric):
        raise RuntimeError(f"MHA-DT-08 {name} imported as a diameter")
    if reference:
        existing = str(display.GetText(1) or "")  # swDimensionTextPrefix
        prefix = "(" + existing
        display.SetText(1, prefix)
        display.SetText(2, ")")  # swDimensionTextSuffix
        applied = (str(display.GetText(1) or ""), str(display.GetText(2) or ""))
        _telemetry.info(f"{name}: radial reference prefix {existing!r} -> {applied[0]!r}")
        if applied != (prefix, ")"):
            raise RuntimeError(f"failed to mark MHA-DT-08 {name} as a reference: {applied}")
    display.ArcExtensionLineOrOppositeSide = False
    display.ArrowSide = _ARROWS_OUTSIDE
    display.SolidLeader = False
    if (
        bool(display.ArcExtensionLineOrOppositeSide)
        or int(display.ArrowSide) != _ARROWS_OUTSIDE
        or bool(display.SolidLeader)
    ):
        raise RuntimeError(f"MHA-DT-08 {name} kept its leader to the arc's centre")
    if shortened:
        display.ShortenedRadius = True
        if not bool(display.ShortenedRadius):
            raise RuntimeError(f"MHA-DT-08 {name} did not keep its shortened radius")


def _dress_inside_corner(adapter: Any, annotation: Any, *, name: str) -> None:
    """Prove an imported inside-corner radius prints the part's R0.3 MAX with
    its mate callout, and land its leader on the corner
    (draw_mg_magnifying_vertical_rod._dress_relief_roots).

    Read back: radial (not a diameter), measuring INSIDE_CORNER_R_MAX, the
    native swTolMAX the part set, and the callout under the value.
    SolidWorks ends a radial leader at the circle point facing its text, so a
    text standing off the arc's span takes ``ArcExtensionLineOrOppositeSide``
    True to draw the arc's extension out to that point (farm r4 of the
    magnifying rod); one inside the span lands on the arc itself."""
    annotation = _early_bound(annotation, "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    if bool(display.Diametric):
        raise RuntimeError(f"MHA-DT-08 {name} imported as a diameter")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    if int(tolerance.Type) != INSIDE_CORNER_R_TOL_TYPE:
        raise RuntimeError(
            f"MHA-DT-08 {name} lost its native MAX type: {int(tolerance.Type)}"
        )
    if not math.isclose(
        float(dimension.SystemValue), INSIDE_CORNER_R_MAX / 1000.0, abs_tol=1e-9
    ):
        raise RuntimeError(f"MHA-DT-08 {name} does not measure the inside corner")
    callout = str(display.GetText(4) or "")  # swDimensionTextCalloutBelow
    if callout != DIMENSION_CALLOUTS[name]:
        raise RuntimeError(f"MHA-DT-08 {name} callout did not persist: {callout!r}")
    extension = INSIDE_CORNER_ARC_EXTENSION[name]
    display.ArcExtensionLineOrOppositeSide = extension
    if bool(display.ArcExtensionLineOrOppositeSide) is not extension:
        raise RuntimeError(f"MHA-DT-08 {name} refused its arc extension setting")
    _telemetry.info(
        f"{name}: text {display.GetText(1)!r}, MAX type, callout {callout!r}"
    )


def _drop_sheet_scale_from_caption(adapter: Any, view: Any, *, label: str) -> None:
    """Rule 9: a view prints its scale only when it differs from the sheet's.

    Section A-A runs at the sheet's 4:1, yet its native linked caption carried
    a ``SCALE <VLSCALEV>`` row (screen f21dfcdd C0), so that row goes; the
    label row keeps its native fields.  No scale row: nothing to do.
    """
    if VIEW_SCALE[0] / VIEW_SCALE[1] != SHEET_SCALE[0] / SHEET_SCALE[1]:
        raise AssertionError(f"{label}: section scale differs from the sheet's")
    bound_view = _early_bound(view, "IView")
    notes = [_early_bound(raw, "INote") for raw in (bound_view.GetNotes() or ())]
    captions = [
        note for note in notes if "<VLLABEL>" in str(note.PropertyLinkedText or "")
    ]
    if len(captions) != 1:
        raise RuntimeError(f"{label}: expected one native linked section caption")
    (note,) = captions
    linked = str(note.PropertyLinkedText or "")
    rows = linked.splitlines()
    kept = [row for row in rows if "<VLSCALE" not in row]
    if len(kept) == len(rows):
        return
    if not any("<VLLABEL>" in row for row in kept):
        raise RuntimeError(f"{label}: caption scale shares the label's row: {linked!r}")
    note.PropertyLinkedText = "\r\n".join(kept)
    rebuild_drawing(adapter, label=f"drop {label} caption scale")
    if "<VLSCALE" in str(note.PropertyLinkedText or ""):
        raise RuntimeError(f"{label}: caption scale row did not go: {linked!r}")


def _set_connected_section_lines(drawing_model: Any) -> None:
    """Draw the A-A cutting-plane line whole from arrow to arrow (rule 9)."""
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceInteger(
        _SECTION_LINE_STYLE_PREFERENCE, 0, _SECTION_LINE_WITH_CONNECTOR
    ):
        raise RuntimeError("failed to set connected section cutting line")
    if (
        extension.GetUserPreferenceInteger(_SECTION_LINE_STYLE_PREFERENCE, 0)
        != _SECTION_LINE_WITH_CONNECTOR
    ):
        raise RuntimeError("section cutting-line style did not persist")


def _center_mark_count(view: Any) -> int:
    """Count centre-mark annotations on ``view`` (a bare view answers None)."""
    return len(
        _early_bound(view, "IView").GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ()
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open crank-handle source", adapter.open_model(str(SOURCE)))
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
    drawing_model, sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=UNIT,
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Crank Handle Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "crank handle; turned oak pear grip; drilled through, head counterbore at the butt",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    _set_connected_section_lines(drawing_model)
    right = place_view(adapter, str(SOURCE), "*Right", *RIGHT_CENTER, scale=VIEW_SCALE)
    front = create_section_view(
        adapter,
        right,
        line_start=CUT_START,
        line_end=CUT_END,
        view_xy=FRONT_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="crank handle longitudinal section",
    )
    _drop_sheet_scale_from_caption(adapter, front, label="crank handle")
    position_section_caption(adapter, front, CAPTION_XY, label="crank handle")
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 1))
    for view in (front, right, iso):
        set_hidden_lines_removed(adapter, view)
    front.SetDisplayTangentEdges2(0)
    if int(front.GetDisplayTangentEdges2()) != 0:
        raise RuntimeError("failed to hide crank-handle section A-A tangent edges")
    front.UpdateViewDisplayGeometry()

    annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="longitudinal section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    by_name = {dimension_name(adapter, a): a for a in annotations}
    # The oak overall follows from the nose-to-floor length and the
    # counterbore depth, and the S-curve's tangent point is fixed by its arcs,
    # so both print as references; the drilled hole prints bare.
    for name in sorted(REFERENCE_DIMENSIONS | TANGENT_POINT_DIAMETERS):
        set_reference_dimension(
            adapter,
            by_name[name],
            label=f"MHA-DT-08 {name}",
            diameter=name.endswith("Dia"),
        )
    for name in RADII:
        _style_radius(
            adapter,
            by_name[name],
            name=name,
            reference=name in REFERENCE_RADII,
            shortened=name in SHORTENED_RADII,
        )
    for name in sorted(INSIDE_CORNER_ARC_EXTENSION):
        _dress_inside_corner(adapter, by_name[name], name=name)
    rebuild_drawing(adapter, label="crank-handle radii")
    create_section_axis_centerline(
        adapter, front, length_mm=OAK_END_X - NOSE_X, label="crank handle axis"
    )
    if _center_mark_count(right) == 0 and not auto_center_marks(
        adapter, right, holes=True, size=0.0025
    ):
        raise RuntimeError("failed to add ASME center mark to crank-handle end view")
    found_marks = _center_mark_count(right)
    if found_marks != 1:
        raise RuntimeError(
            f"expected 1 centre mark on crank-handle end view, found {found_marks}"
        )

    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_POS)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Crank Handle Manufacturing Drawing",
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

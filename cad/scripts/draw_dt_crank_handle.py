r"""Create the curated machinist drawing for the crank handle.

A turned, ebonized oak pear grip (book ch. 11).  User ruling 2026-09-29: the
brass ferrule MHA-DT-34 and the steel butt cup MHA-DT-35 are separate parts, so
this sheet prints only the oak -- a tenon for the ferrule at the crank end, a
flared waist, an S-curve swell to the maximum, and a domed butt whose end
round crests on a flat oak end round the cup bonded into its counterbore
(user rulings 2026-09-30, concept v4).

The sheet is plain (user ruling 2026-09-29): no datums, feature-control frames
or basic dimensions, and no general notes (MHA-DT-08 machinist review of
2026-10-18).  The longitudinal section A-A, taken on the end view's vertical
centre line, is the handle's length view (drawing-guidelines.md rule 11
(turned parts read like the lathe)): the profile, the reamed bore and the
counterbore all sketch on the Front plane the section lies in, so nearly every
size prints there.  The stations stack above it in a baseline from the tenon
end face, with the tangency-fixed radii as references beneath them; the
diameters are dimensioned across their own cut, their text on shelves clear of
the section; the fitted tenon and counterbore carry their mates and clearances
as callouts, and the counterbore's floor corner its R.012 MAX single limit with
the cup that seats on it.  The tenon root's relief cut into the ferrule
shoulder (owner ruling 2026-10-24, #1900) prints in detail B, an 8:1 native
detail of the section: the 45-degree relief's band with the ferrule it serves
and the root's R.012 MAX, each on its own leader (MHA-DT-08 machinist review of
3de09b959: at 4:1 the two crowded one tiny corner).  The end view stands on
the section's axis and carries the cutting plane.  The sheet prints decimal
inch (#290, ``drawing_unit: in``).

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_crank_handle.py dt-crank-handle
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
from _com import _early_bound, _read_member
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
from _drawing_projection import model_point_in_view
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
    OAK_END_X,
    PEAK_X,
    REFERENCE_DIMENSIONS,
    REFERENCE_RADII,
    S_CONCAVE_CENTER,
    S_CONVEX_CENTER,
    S_CONVEX_R,
    SHOULDER_R,
    SHOULDER_X,
    TANGENT_POINT_DIAMETERS,
    TENON_R,
    TENON_ROOT_RELIEF,
    TENON_ROOT_ROUND_REACH,
    TENON_X0,
    WAIST_X,
    UNIT,
)
from dt_crank_handle_notes import (
    COUNTERBORE_CALLOUT,
    COUNTERBORE_FLOOR_CALLOUT,
    PIVOT_BORE_CALLOUT,
    SHEET_NOTES,
    TENON_CALLOUT,
    TENON_ROOT_CALLOUT,
    TENON_ROOT_RELIEF_CALLOUT,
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
# is the revolve's, X along the axis from the MHA-DT-10 arm face, the tenon's
# end face at TENON_X0; every station prints from that face.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_crank_handle"
_NOTES = "dt_crank_handle_notes"
# The sheet's notes as the feature export cites them: declared here, not in
# the notes module, so the declaration re-keys the drawing only.
DRAWING_NOTES = SHEET_NOTES


def _thou_floor(value: float) -> float:
    """``value`` (mm) at the thousandth of an inch a stated minimum prints at:
    never rounded up past the derived worst case (as the notes print it)."""
    return round(math.floor(value / 0.0254 + 1e-9) * 0.0254, 6)


def _xx(value: float, name: str) -> list[float]:
    """``value``'s printed limits at the places the sheet prints ``name`` at."""
    return limits(value, _P[name], unit=UNIT)


part_metadata(
    model_sources=("TENON_X0", "SHOULDER_X", "WAIST_X", "PEAK_X", "OAK_END_X"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "tenon_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), -TENON_X0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": TENON_X0}, ("TENON_X0",)),
        "outward": ([-1.0, 0.0, 0.0], ("TENON_X0",)),
    },
)
# The tenon: a reference size turned to the MHA-DT-34 ferrule's bore for the
# epoxy line its callout prints; its length to the shoulder at .XX.
requirement(
    "tenon",
    kind="outside_cylinder",
    faces=(CylinderFace(2.0 * TENON_R, contains_x_mm=(TENON_X0 + SHOULDER_X) / 2.0),),
    requirements=("dia_ref", "diametral_clearance", "length", "wall_min", "end_wall_min"),
    fields={
        "at": ([TENON_X0, 0.0, 0.0], ("TENON_X0",)),
        "axis": ([1.0, 0.0, 0.0], ("TENON_X0",)),
        "dia_ref": (2.0 * TENON_R, ("TENON_DIA", "REFERENCE_DIMENSIONS")),
        "diametral_clearance": (
            list(spec.TENON_GLUE_LINE),
            ("TENON_GLUE_LINE", (_NOTES, "TENON_CALLOUT")),
        ),
        "mates": (spec.FERRULE_NUMBER, ("FERRULE_NUMBER", (_NOTES, "TENON_CALLOUT"))),
        "length": (_xx(spec.TENON_LENGTH, "TenonLength"), (("dt_crank_handle_ferrule_spec", "TENON_LENGTH"), "UNIT")),
        "length_nominal": (spec.TENON_LENGTH, (("dt_crank_handle_ferrule_spec", "TENON_LENGTH"),)),
        "wall_min": (
            _thou_floor(spec.TENON_STRAIGHT_WALL_MIN),
            ("TENON_STRAIGHT_WALL_MIN", (_NOTES, "TENON_NOTE")),
        ),
        "end_wall_min": (
            _thou_floor(spec.TENON_WALL_MIN),
            ("TENON_WALL_MIN", (_NOTES, "TENON_NOTE")),
        ),
    },
    precision={"dia_ref": _P["TenonDia"], "length": _P["TenonLength"]},
)
# The tenon's root (detail B): the round's single limit, in the 45° relief
# cut into the shoulder, whose band keeps the round behind the ferrule's seat.
requirement(
    "tenon_root",
    kind="fillet",
    faces=(TorusFace(TENON_R + INSIDE_CORNER_R_MAX, INSIDE_CORNER_R_MAX),),
    requirements=("radius_max", "relief"),
    fields={
        "at": ([SHOULDER_X, 0.0, 0.0], ("SHOULDER_X",)),
        "radius_max": (INSIDE_CORNER_R_MAX, ("INSIDE_CORNER_R_MAX", "INSIDE_CORNER_R_TOL_TYPE")),
        "relief": (
            # The band the leg prints (nominal +/- its tolerance), inside the
            # spec's limits where their span is odd in thousandths.
            [
                round(TENON_ROOT_RELIEF - spec.TENON_ROOT_RELIEF_TOL, 6),
                round(TENON_ROOT_RELIEF + spec.TENON_ROOT_RELIEF_TOL, 6),
            ],
            ("TENON_ROOT_RELIEF", "TENON_ROOT_RELIEF_TOL"),
        ),
        "relief_nominal": (TENON_ROOT_RELIEF, ("TENON_ROOT_RELIEF",)),
        "relief_angle_deg": (45.0, ((_NOTES, "TENON_ROOT_RELIEF_CALLOUT"),)),
    },
    precision={"radius_max": _P["TenonRootRadius"], "relief": _P["TenonRootRelief"]},
)
# The shoulder the ferrule seats on (note 3), at the ferrule's outside size.
requirement(
    "shoulder",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), -SHOULDER_X),),
    requirements=("plane", "dia"),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": SHOULDER_X}, ("SHOULDER_X",)),
        "outward": ([-1.0, 0.0, 0.0], ("SHOULDER_X",)),
        "dia": (_xx(2.0 * SHOULDER_R, "ShoulderDia"), ("SHOULDER_R", "UNIT")),
        "dia_nominal": (2.0 * SHOULDER_R, ("SHOULDER_R",)),
        "seats": (spec.FERRULE_NUMBER, ("FERRULE_NUMBER", (_NOTES, "SHEET_NOTES"))),
    },
    precision={"dia": _P["ShoulderDia"]},
)
# The grip's profile: the flare to the waist, the S-curve to the swell and
# the dome to the end round; the stations from the tenon's end face and the
# diameters at .XX, the tangency-fixed radii and the tangent point's diameter
# references.
requirement(
    "grip",
    kind="profile",
    faces=(
        TorusFace(spec.WAIST_R + spec.FLARE_R, spec.FLARE_R, (WAIST_X, 0.0, 0.0)),
        TorusFace(spec.WAIST_R + spec.S_CONCAVE_R, spec.S_CONCAVE_R, (WAIST_X, 0.0, 0.0)),
        TorusFace(spec.PEAK_R - S_CONVEX_R, S_CONVEX_R, (PEAK_X, 0.0, 0.0)),
        TorusFace(spec.PEAK_R - spec.DOME_R, spec.DOME_R, (PEAK_X, 0.0, 0.0)),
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
        "axis": ([1.0, 0.0, 0.0], ("TENON_X0",)),
        "station_from": ("tenon_end", ((_SELF, "FRONT_KEEP"),)),
        "waist_station": (_xx(WAIST_X - TENON_X0, "WaistStation"), ("WAIST_X", "TENON_X0", "UNIT")),
        "waist_station_nominal": (WAIST_X - TENON_X0, ("WAIST_X", "TENON_X0")),
        "waist_dia": (_xx(2.0 * spec.WAIST_R, "WaistDia"), ("WAIST_R", "UNIT")),
        "waist_dia_nominal": (2.0 * spec.WAIST_R, ("WAIST_R",)),
        "inflection_station": (
            _xx(spec.INFLECTION_X - TENON_X0, "InflectionStation"),
            ("INFLECTION_X", "TENON_X0", "UNIT"),
        ),
        "inflection_station_nominal": (spec.INFLECTION_X - TENON_X0, ("INFLECTION_X", "TENON_X0")),
        "inflection_dia_ref": (2.0 * INFLECTION[1], ("INFLECTION", "TANGENT_POINT_DIAMETERS")),
        "peak_station": (_xx(PEAK_X - TENON_X0, "PeakStation"), ("PEAK_X", "TENON_X0", "UNIT")),
        "peak_station_nominal": (PEAK_X - TENON_X0, ("PEAK_X", "TENON_X0")),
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
# The oak's butt end, flat round the cup: the overall from the tenon's end.
requirement(
    "butt_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), OAK_END_X),),
    requirements=("station",),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": OAK_END_X}, ("OAK_END_X",)),
        "outward": ([1.0, 0.0, 0.0], ("OAK_END_X",)),
        "station": (_xx(spec.OVERALL_LENGTH, "OverallLength"), ("OVERALL_LENGTH", "UNIT")),
        "station_nominal": (spec.OVERALL_LENGTH, ("OVERALL_LENGTH",)),
        "station_from": ("tenon_end", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"station": _P["OverallLength"]},
)
# The pivot bore: the #20 drill's hole at DRILLED HOLES, through.
requirement(
    "pivot_bore",
    kind="hole",
    faces=(CylinderFace(spec.PIVOT_BORE_DIA),),
    requirements=("dia", "thru"),
    fields={
        "axis": ([1.0, 0.0, 0.0], ("PIVOT_BORE_DIA",)),
        "at": ([TENON_X0, 0.0, 0.0], ("TENON_X0",)),
        "span": ([TENON_X0, COUNTERBORE_FLOOR_X], ("TENON_X0", "COUNTERBORE_FLOOR_X")),
        "dia": (
            drilled_limits(spec.PIVOT_BORE_DIA, _P["PivotBoreDia"], unit=UNIT),
            ("PIVOT_BORE_DIA", "PIVOT_BORE_BAND", "UNIT"),
        ),
        "nominal_dia": (spec.PIVOT_BORE_DIA, ("PIVOT_BORE_DIA",)),
        "thru": (True, ((_NOTES, "PIVOT_BORE_CALLOUT"),)),
        "process": ("drill", ((_NOTES, "PIVOT_BORE_CALLOUT"),)),
        "eccentricity_max": (spec.BORE_ECCENTRICITY, ("BORE_ECCENTRICITY",)),
    },
    precision={"dia": _P["PivotBoreDia"]},
)
# The butt counterbore: a reference size bored for the MHA-DT-35 cup's body
# and the epoxy line its callout prints; its depth, a reference, sets the
# cup's face flush with the oak's end (note 2); the floor corner's single
# limit is the cup's seat.
requirement(
    "counterbore",
    kind="counterbore",
    faces=(
        CylinderFace(spec.COUNTERBORE_DIA),
        PlanarFace((1.0, 0.0, 0.0), COUNTERBORE_FLOOR_X),
    ),
    requirements=("dia_ref", "diametral_clearance", "depth_ref", "corner_radius_max"),
    fields={
        "axis": ([-1.0, 0.0, 0.0], ("COUNTERBORE_DIA",)),
        "at": ([OAK_END_X, 0.0, 0.0], ("OAK_END_X",)),
        "dia_ref": (spec.COUNTERBORE_DIA, ("COUNTERBORE_DIA", "REFERENCE_DIMENSIONS")),
        "dia_max": (spec.COUNTERBORE_DIA_MAX, ("COUNTERBORE_DIA_MAX",)),
        "diametral_clearance": (
            list(spec.COUNTERBORE_GLUE_LINE),
            ("COUNTERBORE_GLUE_LINE", (_NOTES, "COUNTERBORE_CALLOUT")),
        ),
        "mates": (spec.CUP_NUMBER, ("CUP_NUMBER", (_NOTES, "COUNTERBORE_CALLOUT"))),
        "depth_ref": (COUNTERBORE_DEPTH, ("COUNTERBORE_DEPTH", "REFERENCE_DIMENSIONS")),
        "dia_nominal": (spec.COUNTERBORE_DIA, ("COUNTERBORE_DIA",)),
        "depth_nominal": (COUNTERBORE_DEPTH, ("COUNTERBORE_DEPTH",)),
        "corner_radius_max": (
            INSIDE_CORNER_R_MAX,
            ("INSIDE_CORNER_R_MAX", "INSIDE_CORNER_R_TOL_TYPE"),
        ),
        "wall_min": (spec.BUTT_WALL_MIN, ("BUTT_WALL_MIN",)),
    },
    precision={
        "dia_ref": _P["CounterboreDia"],
        "depth_ref": _P["CounterboreDepth"],
        "corner_radius_max": _P["CounterboreFloorRadius"],
    },
)

# 4:1 gives the five-arc profile room for its stations, diameters and radii:
# the section reads 224 x 84 on the sheet.
SHEET_SCALE = (4.0, 1.0)
VIEW_SCALE = (4, 1)
_S = SHEET_SCALE[0] / 1000.0

# Section lays the handle axis horizontal (tenon left, butt right, matching
# MHA-DT-35), centred on the oak extent; end view shares the axis height. The
# axis sits low enough that the S-curve concave centre falls below the station
# rows so its radius line crosses none of them.
FRONT_BBOX_CX = (TENON_X0 + OAK_END_X) / 2.0
FRONT_CENTER = (0.162, 0.130)
RIGHT_CENTER = (0.362, FRONT_CENTER[1])
# Lower-left stack (under the tenon callout): numbered notes at y=0.062,
# section caption at y=0.041, iso note at y=0.026. The 1:1 isometric sits
# right of the notes, under the reamed-bore block and left of the title block.
ISO_CENTER = (0.172, 0.036)
ISO_NOTE_POS = (0.016, 0.026)
CAPTION_XY = (0.045, 0.041)
NOTES_XY = (0.016, 0.062)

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


# Rows above the section, the stations in a baseline from the tenon end face,
# shortest nearest: the two that end left of the waist below the S-curve's
# concave centre, the three that run past it above it; the counterbore depth
# from the oak end on the second row.
_ROW = (0.195, 0.205, 0.242, 0.250, 0.258)
# Offset diameter text right of its target endpoint so every shelf runs right.
_SHELF = 0.0015
_BELOW = 0.098
_CALLOUT_ROW = 0.080
# Fitted tenon's four-row block sits below the shoulder/waist shelves
# (y=0.0951) and above the numbered notes so "(Ø.299)" clears the shelves.
_TENON_CALLOUT_ROW = 0.078
FRONT_KEEP = {
    "TenonLength": (_front_x((TENON_X0 + SHOULDER_X) / 2.0), _ROW[0]),
    "WaistStation": (_front_x((TENON_X0 + WAIST_X) / 2.0), _ROW[1]),
    "InflectionStation": (_front_x((TENON_X0 + INFLECTION[0]) / 2.0), _ROW[2]),
    "PeakStation": (_front_x((TENON_X0 + PEAK_X) / 2.0), _ROW[3]),
    "OverallLength": (_front_x(FRONT_BBOX_CX), _ROW[4]),
    "CounterboreDepth": (_front_x(OAK_END_X - COUNTERBORE_DEPTH / 2.0), _ROW[1]),
    # Radii sit between station extension lines below the rows: convex arcs
    # outside, concave arcs between centre and arc. SConvexR at 105 deg clears
    # the inflection extension line and the counterbore floor block.
    "FlareR": _on_radius(FLARE_CENTER, 5.3, 245.0),
    "SConcaveR": _on_radius(S_CONCAVE_CENTER, 15.5, 285.0),
    "SConvexR": _on_radius(S_CONVEX_CENTER, S_CONVEX_R + 5.0, 105.0),
    # Left-side keep keeps R77.3 clear of the oak-end extension line and the
    # end-round callout.
    "DomeR": (_front_x(OAK_END_X) - 0.0125, 0.185),
    "EndRoundR": _on_radius(END_ROUND_CENTER, 8.1, 42.5),
    # Diameters across their own cut: shoulder and waist shelves under the
    # section; tenon and counterbore callouts below, above the title block;
    # reamed bore lower still between them, clear of the swell.
    "ShoulderDia": (_front_x(SHOULDER_X) + _SHELF, _BELOW),
    "WaistDia": (_front_x(WAIST_X) + _SHELF, _BELOW),
    # InflectionDia "(Ø12.6)" sits 7 mm below the waist row so it clears the
    # dropping swell outline and stays right of the tenon block.
    "InflectionDia": (_front_x(INFLECTION[0]) + _SHELF, _BELOW - 0.007),
    "TenonDia": (_front_x(TENON_X0) + 4.0 * _SHELF, _TENON_CALLOUT_ROW),
    # Reamed bore's five-row block sits below the tangent-point shelf, right of
    # the isometric, with its leader shoulder ~6 mm left of the title block.
    "PivotBoreDia": (0.146, 0.068),
    "CounterboreDia": (
        _front_x(OAK_END_X - COUNTERBORE_DEPTH) + 0.0055,
        _CALLOUT_ROW + 0.0015,
    ),
    # The swell's diameter reads above the section, clear of the bore's
    # callout, beside the 40.0 station's extension line.
    "PeakDia": (_front_x(PEAK_X) + 2.0 * _SHELF, 0.225),
    # Crest line at x=0.299 clears the fitted bore text on the left and the end
    # view outline on the right.
    "CrestDia": (_front_x(OAK_END_X) + 0.025, 0.165),
    # Counterbore floor corner block sits up-left over the swell's left flank,
    # clear of the swell-diameter line and the depth extension line. At 149 deg
    # from the arc centre its leader lands directly on the upper-left arc.
    "CounterboreFloorRadius": (_front_x(COUNTERBORE_FLOOR_X) - 0.0605, 0.1877),
}

# DETAIL B: 8:1 native detail of section A-A showing the tenon root relief leg
# and R0.3 MAX root clearly separated. Fence includes the tenon-end corner (so
# the leg dimension imports), relief, root round, shoulder face, and bore.
DETAIL_LETTER = "B"
DETAIL_SCALE = (8, 1)
_DS = DETAIL_SCALE[0] / DETAIL_SCALE[1] / 1000.0
DETAIL_FOCUS_MM = (4.9, 4.5)
DETAIL_RADIUS_MM = 3.4
_TENON_END_CORNER = (TENON_X0, TENON_R)
_RELIEF_TOP = (SHOULDER_X, TENON_R + TENON_ROOT_RELIEF)
_ROOT_CENTER = (
    SHOULDER_X + TENON_ROOT_RELIEF - TENON_ROOT_ROUND_REACH,
    TENON_R + INSIDE_CORNER_R_MAX,
)
_ROOT_EXTENT = (_ROOT_CENTER[0] + INSIDE_CORNER_R_MAX, _ROOT_CENTER[1])
_FENCE_MARGIN_MM = 0.3
if any(
    math.dist(DETAIL_FOCUS_MM, point) > DETAIL_RADIUS_MM - _FENCE_MARGIN_MM
    for point in (
        _TENON_END_CORNER,
        _RELIEF_TOP,
        _ROOT_EXTENT,
        (SHOULDER_X, SHOULDER_R),
    )
):
    raise AssertionError(
        "detail B's fence must take in the tenon end's corner, the relief, its "
        "root round and the ferrule shoulder's OD corner"
    )
# Upper right, clear of the top border, station rows, and end-view A arrow.
DETAIL_CENTER = (0.345, 0.228)
DETAIL_CROP_RADIUS = DETAIL_RADIUS_MM * _DS
# Label hangs under the circle's lower left, between the 15.2 text and A arrow.
DETAIL_LABEL_XY = (0.333, 0.197)
# Detail-B fence letter sits up-left of the fence on section A-A.
DETAIL_LETTER_XY = (0.036, 0.166)


def _detail_xy(model_x_mm: float, model_y_mm: float) -> tuple[float, float]:
    """Sheet point of a model point in detail B (as the section: +X right)."""
    return (
        DETAIL_CENTER[0] + (model_x_mm - DETAIL_FOCUS_MM[0]) * _DS,
        DETAIL_CENTER[1] + (model_y_mm - DETAIL_FOCUS_MM[1]) * _DS,
    )


DETAIL_KEEP = {
    # Relief leg (owner ruling 2026-10-24, #1900): vertical linear dimension
    # placed outside the detail circle's left side so its four-row shelf sits
    # above the upper extension line, clear of the top border and station rows.
    "TenonRootRelief": (
        _detail_xy(*_TENON_END_CORNER)[0] - 0.010,
        _detail_xy(*_RELIEF_TOP)[1] + 0.0173,
    ),
    # Root R0.3 MAX block sits right of the detail circle, leader running left
    # onto the arc and clear of the right border.
    "TenonRootRadius": (0.394, _detail_xy(*_ROOT_CENTER)[1]),
}
# Every band renders from its model dimension; the callouts carry the reamed
# bore's mate, the fitted tenon's and counterbore's mates and clearances, and
# the part seating on each inside corner (drawing-guidelines.md rules 4 and 7).
DIMENSION_CALLOUTS = {
    "PivotBoreDia": PIVOT_BORE_CALLOUT,
    "TenonDia": TENON_CALLOUT,
    "CounterboreDia": COUNTERBORE_CALLOUT,
    "TenonRootRadius": TENON_ROOT_CALLOUT,
    "TenonRootRelief": TENON_ROOT_RELIEF_CALLOUT,
    "CounterboreFloorRadius": COUNTERBORE_FLOOR_CALLOUT,
}
# Each inside corner's text sits inside its arc's span, so its leader lands
# on the arc itself: the tenon root's right of its centre in detail B (the
# round turns from the tenon OD at -90 degrees to the relief at 45), the
# counterbore floor's up-left of its centre (its upper-left quarter).
INSIDE_CORNER_ARC_EXTENSION = {
    "TenonRootRadius": False,
    "CounterboreFloorRadius": False,
}
RADII = (*sorted(REFERENCE_RADII), "EndRoundR")
CUT_START = (RIGHT_CENTER[0], RIGHT_CENTER[1] - END_R - 0.006)
CUT_END = (RIGHT_CENTER[0], RIGHT_CENTER[1] + END_R + 0.006)
_ARROWS_OUTSIDE = 1  # swDimensionArrowsSide_e.swDimArrowsOutside


def _style_radius(adapter: Any, annotation: Any, *, name: str, reference: bool) -> None:
    """Arrow outside, no solid leader: the convex arcs' leaders run from the
    text to the arc and stop there, since the swell and dome centres lie off
    the sheet (draw_ch_fulcrum_keeper._set_crown_reference).
    A tangency-fixed radius prints as the reference "(R59.5)"; the bare "("
    prefix of set_reference_dimension would replace SolidWorks' own radius
    glyph, so whatever prefix the display carries stays behind it."""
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


def _ferrule_seat_detail(adapter: Any, section: Any) -> Any:
    """Native 8:1 detail B of the tenon root's relief in section A-A
    (draw_dt_pinion_lever._hub_detail): fence, scale, outline, label and
    letter each read back."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    parent = _early_bound(section, "IView")
    if not drawing.ActivateView(view_name(adapter, section)):
        raise RuntimeError("failed to activate detail B's parent section")
    draw.ClearSelection2(True)
    center = model_point_in_view(
        adapter,
        section,
        (DETAIL_FOCUS_MM[0] / 1000.0, DETAIL_FOCUS_MM[1] / 1000.0, 0.0),
        label="detail B fence centre",
    )
    sheet_xy = [center[:2], (center[0] + DETAIL_RADIUS_MM * _S, center[1])]
    sketch = _early_bound(parent.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in sheet_xy:
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    # Add directly to the sketch DB so SolidWorks does not snap the circle to
    # nearby section edges; read the fence back before creating the detail.
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        fence = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if fence is None:
        raise RuntimeError("failed to create detail B's fence")
    arc = _early_bound(fence, "ISketchArc")
    placed = _early_bound(arc.GetCenterPoint2(), "ISketchPoint")
    placed_centre = [float(adapter._get_attr_or_call(placed, axis)) for axis in "XY"]
    if math.dist(placed_centre, points[0][:2]) > 1e-9 or not math.isclose(
        float(arc.GetRadius()), math.dist(points[0][:2], points[1][:2]), abs_tol=1e-9
    ):
        raise RuntimeError("detail B's fence moved from where it was placed")
    draw.ClearSelection2(True)
    if not _early_bound(fence, "ISketchSegment").Select4(False, None):
        raise RuntimeError("failed to select detail B's fence")
    detail = drawing.CreateDetailViewAt4(
        *DETAIL_CENTER,
        0.0,
        0,  # swDetViewSTANDARD
        *DETAIL_SCALE,
        DETAIL_LETTER,
        1,  # swDetCircleCIRCLE
        True,
        False,
        False,
        5,
    )
    if detail is None:
        raise RuntimeError("CreateDetailViewAt4 returned no detail B")
    detail = _early_bound(detail, "IView")
    detail.ScaleRatio = double_array([float(value) for value in DETAIL_SCALE])
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    ratio = tuple(float(value) for value in detail.ScaleRatio)
    if len(ratio) != 2 or not math.isclose(
        ratio[0] / ratio[1], DETAIL_SCALE[0] / DETAIL_SCALE[1]
    ):
        raise RuntimeError(f"detail B scale {ratio!r}, expected {DETAIL_SCALE!r}")
    outline = tuple(float(value) for value in detail.GetOutline())
    position = tuple(float(value) for value in detail.Position)
    if len(outline) != 4 or len(position) != 2:
        raise RuntimeError("detail B has invalid bounds")
    span = 2.0 * DETAIL_CROP_RADIUS
    _telemetry.info(
        f"detail B outline {outline[2] - outline[0]:.5f} x "
        f"{outline[3] - outline[1]:.5f} m (fence {span:.5f})"
    )
    if min(outline[2] - outline[0], outline[3] - outline[1]) < 0.95 * span:
        raise RuntimeError(f"detail B is smaller than its fence: {outline}")
    target = [
        position[axis] + DETAIL_CENTER[axis] - (outline[axis] + outline[axis + 2]) / 2.0
        for axis in range(2)
    ]
    if not detail.SetViewPosition(double_array(target), False):
        raise RuntimeError("failed to position detail B")
    draw.EditRebuild3()
    notes = tuple(_read_member(detail, "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native detail B label, found {len(notes)}")
    note = _early_bound(notes[0], "INote")
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    label_xyz = (*DETAIL_LABEL_XY, 0.0)
    if not annotation.SetPosition2(*label_xyz):
        raise RuntimeError("failed to position detail B's label")
    draw.EditRebuild3()
    actual = tuple(float(value) for value in _read_member(annotation, "GetPosition"))
    if math.dist(actual, label_xyz) > 1e-8:
        raise RuntimeError(f"detail B's label position did not persist: {actual}")
    circles = tuple(_read_member(parent, "GetDetailCircles") or ())
    if len(circles) != 1:
        raise RuntimeError(
            f"expected one detail circle on section A-A, found {len(circles)}"
        )
    circle = _early_bound(circles[0], "IDetailCircle")
    circle.SetLabelPosition(*DETAIL_LETTER_XY)
    draw.EditRebuild3()
    letter = tuple(float(value) for value in circle.GetLabelPosition())
    if len(letter) != 2 or math.dist(letter, DETAIL_LETTER_XY) > 1e-8:
        raise RuntimeError(f"detail B's letter did not persist: {letter}")
    return detail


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
            3: "crank handle; turned oak pear grip; ferrule tenon and cup counterbore",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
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
    detail = _ferrule_seat_detail(adapter, front)
    set_hidden_lines_removed(adapter, detail)
    for view, label in ((front, "section A-A"), (detail, "detail B")):
        view.SetDisplayTangentEdges2(0)
        if int(view.GetDisplayTangentEdges2()) != 0:
            raise RuntimeError(f"failed to hide crank-handle {label} tangent edges")
        view.UpdateViewDisplayGeometry()

    # Dimension Detail B first: its two dimensions live in HandleProfile with
    # the section's, and SolidWorks won't re-import dimensions already on the
    # sheet (nor import deleted ones into a detail after parent deletion).
    # Detail keeps its two and deletes the rest; the section then takes those.
    detail_annotations = curate_view_dimensions(
        adapter,
        detail,
        keep=DETAIL_KEEP,
        view_label="ferrule seat detail",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="longitudinal section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*front_annotations, *detail_annotations]
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    by_name = {dimension_name(adapter, a): a for a in annotations}
    # The tenon and the counterbore are bonded fits to the ferrule and cup,
    # and the S-curve's tangent point is fixed by its arcs, so their sizes
    # print as references; the #20 drilled pivot bore prints bare (D26,
    # delegated ruling 2026-11-25 (Main), precedent: owner ruling 2026-11-24
    # merging the fit policy; owner review #2144).
    for name in sorted(REFERENCE_DIMENSIONS | TANGENT_POINT_DIAMETERS):
        set_reference_dimension(
            adapter,
            by_name[name],
            label=f"MHA-DT-08 {name}",
            diameter=name.endswith("Dia"),
        )
    for name in RADII:
        _style_radius(
            adapter, by_name[name], name=name, reference=name in REFERENCE_RADII
        )
    for name in sorted(INSIDE_CORNER_ARC_EXTENSION):
        _dress_inside_corner(adapter, by_name[name], name=name)
    rebuild_drawing(adapter, label="crank-handle radii")
    create_section_axis_centerline(
        adapter, front, length_mm=OAK_END_X - TENON_X0, label="crank handle axis"
    )
    if not auto_center_marks(adapter, right, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to crank-handle end view")

    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_POS)
    if add_note(adapter, SHEET_NOTES, *NOTES_XY) is None:
        raise RuntimeError("failed to add the crank handle's numbered notes")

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

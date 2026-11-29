r"""Create the curated machinist drawing for the column clamp, front arc.

The SLDPRT remains authoritative.  This recipe supplies only the front-arc
views, dimension layout and hole callout; sheet/template and export behavior
lives in ``_drawing_common``.  Dimension import and curation live in
``_drawing_dimension_import``.

The sheet prints decimal inch (the part's ``drawing_unit: in``) and runs at
2:1 (the arc is 1.890 ear tip to ear tip); the isometric carries an explicit
1:1 override so it stays clear of the title block.  Two views in third-angle
projection: the top view (the .685 x 1.890 plan carrying the column-relief
arc, the bore axis centre-marked on the split face) and, projected to its
left, the split face (the 1.890 x .630 face the relief opens into, turned so
its 1.890 runs up the sheet beside the plan's, with the bore
axis drawn as a centerline the ear-hole stations measure from).  No frames
and no datums (drawing-guidelines.md rule 5; clamps are not on the
drawing-simplicity allowlist): the bore axis locates the bar face, one side
face and the ear holes by +/- dimensions authored on the part.

Run with SolidWorks open::

    uv run python cad\scripts\draw_sh_column_clamp_front.py sh-column-clamp-front
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    auto_center_marks,
    place_view,
    view_name,
)

import _config
from _check import check
from _column_clamp_drawing import (
    add_bore_axis_centerline,
    set_dimension_prefixes,
    set_drill_thru,
    set_hole_callout_below,
)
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
    set_dimension_callouts,
    set_reference_dimensions,
)
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _session import run_build
import _telemetry
from _column_clamp_interface import ARC_DEPTH
from fr_tube_frame_spec import MM_PER_IN, OUTER_DIA as COLUMN_DIA
from sh_column_clamp_front_spec import (
    ANCHOR_Z_BAND,
    ARC_HEIGHT,
    ARC_WIDTH,
    BACK_ARC_MATE,
    BORE_CLEARANCE_TEXT,
    BORE_DIAMETRAL_CLEARANCE,
    COLUMN_BORE,
    COLUMN_MATE,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    EAR_HEIGHT_BAND,
    EAR_HOLE_CALLOUT_PLACES,
    EAR_HOLE_DIA,
    EAR_HOLE_HEIGHT,
    EAR_HOLE_SPEC,
    EAR_HOLE_Z,
    EAR_STATION_BAND,
    EAR_WALL_MIN,
    EAR_WALL_NOTE,
    REFERENCE_DIMENSIONS,
    SCREW_LINE_NOTE,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["sh_column_clamp_front"]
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

SHEET_SCALE = (2.0, 1.0)
_M = SHEET_SCALE[0] / 1000.0  # model mm -> sheet meters

# Sheet layout (meters). Model bbox: X 0..17.4 (split face on bore axis to bar
# face), Y +/-8 (height), Z +/-24 (width). At 2:1, top view is 34.8 x 96 mm (+X
# right, +Z down, split face on left edge). Split-face view is *Left rotated 90°
# CW (+Z down, +Y facing top view), giving a true left-side projection (32 x 96 mm).
TOP_CENTER = (0.222, 0.175)
FACE_CENTER = (0.095, 0.175)
FACE_VIEW_ANGLE = -math.pi / 2.0
ISO_CENTER = (0.355, 0.205)
ISO_NOTE_XY = (0.330, 0.168)
# Manufacturing notes sit in the open lower-left field below the split-face
# height callout and left of the title block (x < 0.216, y <= 0.070).
NOTES_XY = (0.020, 0.070)
# Ear-height text X offset from face-view center (sheet m): bottom-face witness
# is at 0.016 and the widest callout row is ~0.040, leaving ~4 mm clearance.
EAR_HEIGHT_TEXT_OFFSET = 0.040


def _face_xy(y_mm: float, z_mm: float) -> tuple[float, float]:
    """Sheet point of a model (Y, Z) in the turned split-face view."""
    return (FACE_CENTER[0] + y_mm * _M, FACE_CENTER[1] - z_mm * _M)


# Per-view marked dimensions (parametric name -> sheet position):
# - Top view: Depth above (centered on its three-line block, clear of top border),
#   Width right, AnchorZ left of the split face, and reference BoreDia leadered
#   into the upper half of the open bore mouth from upper-left.
# - Split-face view: EarHole1Z left of the bore centerline; Height and EarHoleHeight
#   below. EarHoleHeight (~40 mm wide) exceeds its 16 mm witness span, so it sits
#   outside the witnesses to the left with its dimension line extended out to it.
TOP_KEEP = {
    "Depth": (TOP_CENTER[0], 0.248),
    "Width": (0.262, TOP_CENTER[1]),
    "AnchorZ": (0.180, 0.151),
    "BoreDia": (0.155, 0.212),
}
FACE_KEEP = {
    "Height": (FACE_CENTER[0], 0.090),
    "EarHole1Z": (0.055, 0.1575),
    "EarHoleHeight": (FACE_CENTER[0] - EAR_HEIGHT_TEXT_OFFSET, 0.113),
}

# Both ear holes share the printed station (EarHole1Z) and height (EarHoleHeight).
DIMENSION_PREFIXES = {"EarHole1Z": "2X ", "EarHoleHeight": "2X "}
# Tight-band dimensions name their mate once: BoreDia is a matched sliding fit
# on the purchased column (sh_column_clamp_fit), Depth sets clamp-screw engagement
# in MHA-SH-02 taps, and the ear stations/height reference those taps via
# HOLE_CALLOUT_BELOW. Keep multi-line callouts below the value because SolidWorks
# drops above-callouts containing line breaks (see draw_dt_cone_gear_shaft).
COLUMN_NUMBER = _config.parts("fr-tube-frame")["number"]
# Matched clearance callout (~76 mm wide) fits between the face view and plan.
DIMENSION_CALLOUTS = {
    "BoreDia": (
        f"SLIDING FIT ON {COLUMN_NUMBER} COLUMN\n"
        f"CLEARANCE {BORE_CLEARANCE_TEXT} DIAMETRAL"
    ),
    "Depth": f"SETS SCREW ENGAGEMENT\nIN {BACK_ARC_MATE}",
}
HOLE_CALLOUT_BELOW = f"MATCHES {BACK_ARC_MATE} TAPS"

# Model points (mm) the sheet picks project from, on the split face (X = 0).
# The drill callout lands on ear 2's rim up and right of its centre; the bore
# centerline runs midway between the two straight edges where the relief
# meets the split face.
_EAR_R = EAR_HOLE_DIA / 2.0
_EAR_2_RIM_MM = (0.0, 0.6 * _EAR_R, -EAR_HOLE_Z - 0.8 * _EAR_R)
_RELIEF_EDGES_MM = tuple((0.0, -4.0, s * COLUMN_BORE / 2.0) for s in (1.0, -1.0))
# The relief arc's far point on the top face, where its centre mark picks it.
_RELIEF_ARC_MM = (COLUMN_BORE / 2.0, ARC_HEIGHT / 2.0, 0.0)
HOLE_CALLOUT_XY = (0.110, 0.250)
# Native Hole Wizard drill diameter at the sheet's .XXX (Ø.196).
HOLE_CALLOUT_PRECISION = {"hw-diam": EAR_HOLE_CALLOUT_PLACES}
# A turned view that is off by a sign misplaces every recipe position, so the
# build proves ear 1's centre lands where _face_xy puts it.
_PROJECTION_TOL = 0.0005
# The top view's frame: the bbox centre in X (model mm), for the same proof.
_X_MID = ARC_DEPTH / 2.0

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame (bore axis along Y through origin, split face at X = 0, block runs
# +X to bar face, ear screw line along X at Z = +/-EAR_HOLE_Z on Y = 0 with ear 1
# at +Z, AnchorZ near side face at +Z). Bands come from DRAWING_PRECISION_BY_NAME,
# explicit part bands (AnchorZ, ear stations/height), or DRILLED HOLES for ears.
# Ear stations are signed model Z. Declarations emit no sheet annotations.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_sh_column_clamp_front"
_GEOM = "sh_column_clamp_front_geom"
_FIT = "sh_column_clamp_fit"
_FRAME = ("_clamp_arc", "__frame__")
_DEPTH_SOURCE = ("_column_clamp_interface", "ARC_DEPTH")
_HALF_HEIGHT = ARC_HEIGHT / 2.0
_HALF_WIDTH = ARC_WIDTH / 2.0


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    model_sources=(
        _FRAME,
        _DEPTH_SOURCE,
        (_GEOM, "ARC_WIDTH"),
        (_GEOM, "ARC_HEIGHT"),
    ),
    precision_sources=(
        "DRAWING_PRECISION",
        "DRAWING_PRECISION_BY_NAME",
        (_FIT, "EAR_HOLE_CALLOUT_PLACES"),
        (_SELF, "HOLE_CALLOUT_PRECISION"),
    ),
)
# The split face, on the bore axis: the face the bar-face depth runs from. The
# relief splits it into two patches, one each side of the bore.
requirement(
    "mating_face",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={"plane": (_plane("x", 0.0), (_FRAME,))},
)
# The bar face: the depth .685 from the split face (TOP_KEEP "Depth") with
# its mate callout.
requirement(
    "bar_face",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), ARC_DEPTH),),
    requirements=("depth",),
    fields={
        "plane": (_plane("x", ARC_DEPTH), (_DEPTH_SOURCE,)),
        "depth": (
            limits(ARC_DEPTH, _P["Depth"], unit=UNIT),
            (_DEPTH_SOURCE, "UNIT", (_SELF, "TOP_KEEP")),
        ),
        "depth_nominal": (ARC_DEPTH, (_DEPTH_SOURCE,)),
        "depth_from": ("mating_face", ((_SELF, "TOP_KEEP"),)),
        "callout": (DIMENSION_CALLOUTS["Depth"], ((_SELF, "DIMENSION_CALLOUTS"),)),
    },
    precision={"depth": _P["Depth"]},
)
# Both ends of the column's run: the height .63 between them (FACE_KEEP
# "Height"); the bottom is the face the ears' height runs from.
_HEIGHT = (
    limits(ARC_HEIGHT, _P["Height"], unit=UNIT),
    ((_GEOM, "ARC_HEIGHT"), "UNIT", (_SELF, "FACE_KEEP")),
)
for _name, _sign in (("bottom_face", -1.0), ("top_face", 1.0)):
    requirement(
        _name,
        kind="face",
        faces=(PlanarFace((0.0, _sign, 0.0), _HALF_HEIGHT),),
        requirements=("height",),
        fields={
            "plane": (_plane("y", _sign * _HALF_HEIGHT), ((_GEOM, "ARC_HEIGHT"),)),
            "height": _HEIGHT,
            "height_nominal": (ARC_HEIGHT, ((_GEOM, "ARC_HEIGHT"),)),
        },
        precision={"height": _P["Height"]},
    )
# The side faces: the near one (+Z) locates the bore (AnchorZ, on the bore
# below); the far one closes the width 1.89 (TOP_KEEP "Width").
requirement(
    "near_side",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), _HALF_WIDTH),),
    requirements=("plane",),
    fields={"plane": (_plane("z", _HALF_WIDTH), (_FRAME, (_GEOM, "ARC_WIDTH")))},
)
requirement(
    "far_side",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), _HALF_WIDTH),),
    requirements=("width",),
    fields={
        "plane": (_plane("z", -_HALF_WIDTH), (_FRAME, (_GEOM, "ARC_WIDTH"))),
        "width": (
            limits(ARC_WIDTH, _P["Width"], unit=UNIT),
            ((_GEOM, "ARC_WIDTH"), "UNIT", (_SELF, "TOP_KEEP")),
        ),
        "width_nominal": (ARC_WIDTH, ((_GEOM, "ARC_WIDTH"),)),
        "width_from": ("near_side", ((_SELF, "TOP_KEEP"),)),
    },
    precision={"width": _P["Width"]},
)
# Half-bore relief open to the split face: (Ø1.008) is a reference governed by
# matched diametral clearance on the column (sh_column_clamp_fit); AnchorZ
# .945 +/-.010 locates its axis from the near side face.
requirement(
    "bore",
    kind="half_bore",
    faces=(CylinderFace(COLUMN_BORE),),
    requirements=("diametral_clearance", "location_from_near_side"),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ((0.0, 1.0, 0.0), (_FRAME,)),
        "thru": (True, (("_clamp_arc", "build_arc"),)),
        "open_to": ("mating_face", (_FRAME,)),
        "dia_ref": (
            COLUMN_BORE,
            ((_GEOM, "COLUMN_BORE"), "REFERENCE_DIMENSIONS", (_SELF, "TOP_KEEP")),
        ),
        "dimension_type": (
            "reference",
            (
                "REFERENCE_DIMENSIONS",
                ("_drawing_dimensions", "set_reference_dimensions"),
            ),
        ),
        "diametral_clearance": (
            list(BORE_DIAMETRAL_CLEARANCE),
            (
                (_FIT, "BORE_DIAMETRAL_CLEARANCE"),
                (_FIT, "BORE_CLEARANCE_TEXT"),
                (_SELF, "DIMENSION_CALLOUTS"),
            ),
        ),
        "mate": (COLUMN_MATE, ((_FIT, "COLUMN_MATE"), (_SELF, "COLUMN_NUMBER"))),
        "mate_od_nominal": (COLUMN_DIA, (("fr_tube_frame_spec", "OUTER_DIA"),)),
        "callout": (DIMENSION_CALLOUTS["BoreDia"], ((_SELF, "DIMENSION_CALLOUTS"),)),
        "location_from_near_side": (
            limits(
                _HALF_WIDTH,
                _P["AnchorZ"],
                (ANCHOR_Z_BAND, -ANCHOR_Z_BAND),
                unit=UNIT,
            ),
            ((_GEOM, "ARC_WIDTH"), "ANCHOR_Z_BAND", (_SELF, "TOP_KEEP")),
        ),
        "location_nominal": (_HALF_WIDTH, ((_GEOM, "ARC_WIDTH"),)),
        "location_from": ("near_side", ((_SELF, "TOP_KEEP"),)),
    },
    precision={"dia_ref": _P["BoreDia"], "location_from_near_side": _P["AnchorZ"]},
)
# The two #8 clearance ears, drilled through from the bar face: one native
# callout (2X Ø.196 DRILL THRU, MATCHES MHA-SH-02 TAPS), the 2X station from
# the bore axis and the 2X height off the bottom face (FACE_KEEP,
# DIMENSION_PREFIXES), and the two flag notes they carry (RV-01 MIN EAR WALL,
# the least web from either ear to the bore; RV-02 the screw line).
_EAR_DIA = (
    drilled_limits(EAR_HOLE_DIA, EAR_HOLE_CALLOUT_PLACES, unit=UNIT),
    ((_GEOM, "EAR_HOLE_DIA"), "UNIT", (_SELF, "HOLE_CALLOUT_PRECISION")),
)
_EAR_DRILL_THRU = (("_column_clamp_drawing", "set_drill_thru"), (_SELF, "build"))
_EAR_PREFIXED = ((_SELF, "FACE_KEEP"), (_SELF, "DIMENSION_PREFIXES"))
for _index, _sign in ((1, 1.0), (2, -1.0)):
    requirement(
        f"ear_hole_{_index}",
        kind="hole",
        faces=(CylinderFace(EAR_HOLE_DIA, contains_z_mm=_sign * EAR_HOLE_Z),),
        requirements=("dia", "thru", "station", "height"),
        fields={
            "at": (
                [ARC_DEPTH, 0.0, _sign * EAR_HOLE_Z],
                (_DEPTH_SOURCE, (_GEOM, "EAR_HOLE_Z")),
            ),
            "axis": ((-1.0, 0.0, 0.0), (_FRAME,)),
            "dia": _EAR_DIA,
            "nominal_dia": (EAR_HOLE_DIA, ((_GEOM, "EAR_HOLE_DIA"),)),
            "clearance_for": (
                EAR_HOLE_SPEC.size,
                ((_GEOM, "EAR_HOLE_SPEC"), "SCREW_LINE_NOTE"),
            ),
            "thru": (True, _EAR_DRILL_THRU),
            "process": ("drill", _EAR_DRILL_THRU),
            "station": (
                limits(
                    _sign * EAR_HOLE_Z,
                    _P["EarHole1Z"],
                    (EAR_STATION_BAND, -EAR_STATION_BAND),
                    unit=UNIT,
                ),
                ((_GEOM, "EAR_HOLE_Z"), (_FIT, "EAR_STATION_BAND"), *_EAR_PREFIXED),
            ),
            "station_nominal": (_sign * EAR_HOLE_Z, ((_GEOM, "EAR_HOLE_Z"),)),
            "station_from": ("bore", ((_SELF, "FACE_KEEP"),)),
            "height": (
                limits(
                    EAR_HOLE_HEIGHT,
                    _P["EarHoleHeight"],
                    (EAR_HEIGHT_BAND, -EAR_HEIGHT_BAND),
                    unit=UNIT,
                ),
                ("EAR_HOLE_HEIGHT", (_FIT, "EAR_HEIGHT_BAND"), *_EAR_PREFIXED),
            ),
            "height_nominal": (EAR_HOLE_HEIGHT, ("EAR_HOLE_HEIGHT",)),
            "height_from": ("bottom_face", ((_SELF, "FACE_KEEP"),)),
            "mates": (HOLE_CALLOUT_BELOW, ((_SELF, "HOLE_CALLOUT_BELOW"),)),
            "web_to_bore_min": (
                round(EAR_WALL_MIN * MM_PER_IN, 12),
                ("EAR_WALL_MIN", ("fr_tube_frame_spec", "MM_PER_IN"), "DRAWING_NOTES"),
            ),
            "web_note": (EAR_WALL_NOTE, ("EAR_WALL_NOTE", "DRAWING_NOTES")),
            "screw_line_note": (SCREW_LINE_NOTE, ("SCREW_LINE_NOTE", "DRAWING_NOTES")),
        },
        precision={
            "dia": EAR_HOLE_CALLOUT_PLACES,
            "station": _P["EarHole1Z"],
            "height": _P["EarHoleHeight"],
        },
    )


def _mm_to_m(point: tuple[float, float, float]) -> tuple[float, float, float]:
    return (point[0] / 1000.0, point[1] / 1000.0, point[2] / 1000.0)


def _assert_lands(
    adapter: Any,
    view: Any,
    point_mm: tuple[float, float, float],
    expected: tuple[float, float],
    *,
    label: str,
) -> None:
    landed = model_point_in_view(adapter, view, _mm_to_m(point_mm), label=label)
    if math.dist(landed, expected) > _PROJECTION_TOL:
        raise RuntimeError(f"{label} projects to {landed}, not {expected}")


def _turn_face_view(adapter: Any, drawing_model: Any, view: Any) -> None:
    """Turn the split-face view upright beside the plan and prove its frame."""
    native = _early_bound(view, "IView")
    native.Angle = FACE_VIEW_ANGLE
    if abs(math.remainder(float(native.Angle) - FACE_VIEW_ANGLE, 2.0 * math.pi)) > 1e-9:
        raise RuntimeError("failed to turn the split-face view beside the plan")
    drawing_model.EditRebuild3()
    _assert_lands(
        adapter,
        view,
        (0.0, 0.0, EAR_HOLE_Z),
        _face_xy(0.0, EAR_HOLE_Z),
        label="split-face view ear 1 centre",
    )


def _add_relief_center_mark(adapter: Any, top: Any) -> None:
    """Centre-mark the relief arc: the bore axis the plan dimensions from is
    drawn rather than implied."""
    _assert_lands(
        adapter,
        top,
        (0.0, ARC_HEIGHT / 2.0, 0.0),
        (TOP_CENTER[0] - _X_MID * _M, TOP_CENTER[1]),
        label="top view bore axis",
    )
    draw = adapter.currentModel
    drawing_doc = _sw_type_info.early_bound_or_flag(
        draw, "IDrawingDoc", "ActivateView", "InsertCenterMark3"
    )
    if not drawing_doc.ActivateView(view_name(adapter, top)):
        raise RuntimeError("failed to activate the clamp-front top view")
    arc_xy = model_point_in_view(
        adapter, top, _mm_to_m(_RELIEF_ARC_MM), label="relief arc"
    )
    draw.ClearSelection2(True)
    if not draw.Extension.SelectByID2(
        "", "EDGE", arc_xy[0], arc_xy[1], 0.0, False, 0, null_callout(), 0
    ):
        raise RuntimeError("failed to select the column-relief arc")
    center_mark = drawing_doc.InsertCenterMark3(2, False, False)
    draw.ClearSelection2(True)
    if center_mark is None:
        raise RuntimeError("failed to centre-mark the bore axis")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open column-clamp-front source", adapter.open_model(str(SOURCE)))
    required = (
        "Number",
        "Material Specification",
        "Finish",
        "Quantity",
        "Manufacturing Notes",
        "Isometric View Note",
    )
    read_required_properties(
        adapter.currentModel, ("Revision", "Title", *required), required=required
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
            0: "Column Clamp Front Arc Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "column clamp; front arc; #8 clearance ears; manufacturing drawing",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # Set explicit per-view scales so SolidWorks cannot auto-scale and shift picks.
    top = place_view(adapter, str(SOURCE), "*Top", *TOP_CENTER, scale=(2, 1))
    face = place_view(adapter, str(SOURCE), "*Left", *FACE_CENTER, scale=(2, 1))
    _turn_face_view(adapter, drawing_model, face)
    # finalize_drawing shades the pictorial isometric with edges; the iso
    # first gets local HLR settings so its cosmetic threads export at full
    # quality (_drawing_common.set_high_quality_shaded_with_edges).
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 1))
    for view in (top, face, iso):
        set_hidden_lines_removed(adapter, view)

    annotations = [
        *curate_view_dimensions(
            adapter,
            top,
            keep=TOP_KEEP,
            view_label="top",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
        *curate_view_dimensions(
            adapter,
            face,
            keep=FACE_KEEP,
            view_label="split face",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
    ]
    # Places and bands are authored on the part; the sheet only proves the
    # import kept the places, then marks the reference bore, the pair count
    # and the mates.
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    set_reference_dimensions(adapter, annotations, REFERENCE_DIMENSIONS)
    set_dimension_prefixes(adapter, annotations, DIMENSION_PREFIXES)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)

    _add_relief_center_mark(adapter, top)
    picks = model_points_in_view(
        adapter,
        face,
        [_mm_to_m(point) for point in (_EAR_2_RIM_MM, *_RELIEF_EDGES_MM)],
        label="split-face picks",
        names=("ear 2 rim", "relief edge +Z", "relief edge -Z"),
    )
    ear_2_rim, *relief_edges = picks
    # The ear-hole stations measure from the bore axis: draw it.
    add_bore_axis_centerline(adapter, face, relief_edges)
    if not auto_center_marks(adapter, face, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to the split-face view")

    ear_holes = add_native_hole_callout(
        adapter,
        face,
        edge_xy=ear_2_rim,
        callout_xy=HOLE_CALLOUT_XY,
        label="ear holes",
    )
    set_drill_thru(ear_holes, label="ear holes")
    set_hole_callout_precision(ear_holes, HOLE_CALLOUT_PRECISION, label="ear holes")
    set_hole_callout_below(ear_holes, HOLE_CALLOUT_BELOW, label="ear holes")
    # sh-column-clamp-front RV-01 (EAR_WALL_NOTE) and RV-02 (SCREW_LINE_NOTE).
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Column Clamp Front Arc Manufacturing Drawing",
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

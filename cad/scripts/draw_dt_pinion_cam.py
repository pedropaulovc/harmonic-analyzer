r"""Create the curated machinist drawing for the pinion lift cam.

An eccentric steel collar: the Ø.257 F-drilled bore is offset .079 from the Ø.575 OD
axis (so the collar and bore are NOT concentric -- the drawing dimensions that
offset explicitly, per the cam-note precedent).  Decimal-inch sheet (#290); the
model keeps its millimetre nominals.  The collar/bore sketches live
on the Front plane (front view carries bore/eccentricity); the side profile
carries collar length/OD, while the set-screw end view owns the #2-56 tapped
hole and its station (U28: the raised boss is gone).

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_pinion_cam.py dt-pinion-cam
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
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
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_finish import add_surface_finish
from _drawing_leader_notes import add_leader_note
from _drawing_view_arrow import square_view_arrow
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _drawing_view_display import set_hidden_lines_removed, set_hidden_lines_visible
from _machinist_review_mode import MachinistReviewMode
from _named_views import octant_view_name
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from dt_pinion_cam_geometry import SET_SCREW_HOLE_SPEC
from dt_pinion_cam_spec import (
    BORE,
    BORE_BAND as BORE_BAND,
    BORE_CALLOUT,
    BORE_DRILL,
    CAM_LEN,
    CAM_OD,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION_BY_NAME,
    ECC,
    FOLLOWER_PIN_NUMBER,
    LIFT_ROD_NUMBER,
    ROD_CLEARANCE_MAX,
    ROD_CLEARANCE_MIN,
    SCREW_NOTE_NUMBER,
    SET_SCREW_Z,
    SURFACE_FINISHES,
    TAP_DRILL_CALLOUT,
    TAP_DRILL_DIA,
    THIN_WALL_CALLOUT,
    THIN_WALL_MIN_MM,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_pinion_cam"]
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

# Front view (XY): the collar circle is centred ECC below the origin and the
# bore sits on the origin, so the view bbox is the collar circle itself.
FRONT_BBOX_CY = ((CAM_OD / 2.0 - ECC) + (-(ECC + CAM_OD / 2.0))) / 2.0
FRONT_CENTER = (0.105, 0.150)
# Third angle: right-side profile projects right of the front view; the
# set-screw end view is offset from that projection.
SIDE_CENTER = (0.260, 0.150)
ISO_CENTER = (0.365, 0.165)
BOTTOM_CENTER = (0.320, 0.105)

def _front_x(model_x_mm: float) -> float:
    return FRONT_CENTER[0] + model_x_mm * SHEET_SCALE[0] / 1000.0


def _front_y(model_y_mm: float) -> float:
    return FRONT_CENTER[1] + (model_y_mm - FRONT_BBOX_CY) * SHEET_SCALE[0] / 1000.0


OD_R_SHEET = CAM_OD * SHEET_SCALE[0] / 2000.0
_SQRT_HALF = 0.5**0.5

# Each diameter goes on a view showing it as a solid edge: OD on the profile
# view (sharing the front view with the bore crosses their diagonals), tapped
# hole on its end view, and bore on the front view. RV-01 thin-side wall
# (".0705 MIN") sits above the OD between the bore and eccentricity callouts.
FRONT_KEEP = {
    # Centred right of 0.055 so the bore callout's widest line stays 3 mm
    # inside the left border.
    "BoreDia": (0.058, 0.180),
    "CollarCy": (0.150, 0.200),
    # High enough for both rows to clear the bore callout.
    "ThinWallMin": (FRONT_CENTER[0], 0.204),
}
SIDE_KEEP = {
    "Depth": (SIDE_CENTER[0], SIDE_CENTER[1] + 0.055),
    # Centred between the profile and isometric views, clear of the right face.
    "CollarOd": (SIDE_CENTER[0] + 0.051, SIDE_CENTER[1]),
}
# Tap-drill callout sits left of the end view so its leader clears the view
# title and diameter line. Set-screw station stays on VIEW A where the hole is
# solid with its centre mark.
BOTTOM_KEEP = {
    "TapDrillDia": (0.215, 0.100),
    "TapCz": (BOTTOM_CENTER[0] + 0.036, BOTTOM_CENTER[1] + 0.007),
}
# The eccentricity is a location at the title block's +/-.005 (fit audit S3):
# value only, no flag.
DIMENSION_CALLOUTS = {
    "BoreDia": BORE_CALLOUT,
    "TapDrillDia": TAP_DRILL_CALLOUT,
    "ThinWallMin": THIN_WALL_CALLOUT,
}
# Removed view along the set-screw axis: lettered, with its viewing arrow on
# the front view looking up into the tap mouth at the bottom of the OD.
SET_SCREW_VIEW_LETTER = "A"
SET_SCREW_VIEW_LABEL = f"VIEW {SET_SCREW_VIEW_LETTER}"
SET_SCREW_VIEW_LABEL_XY = (BOTTOM_CENTER[0] - 0.009, 0.082)
VIEW_LETTER_HEIGHT = 0.005
_TAP_MOUTH = (_front_x(0.0), _front_y(-ECC - CAM_OD / 2.0))
# (letter's upper-left, leader tip): the letter hangs below the mouth and
# its leader rises from the letter's left side, squared on readback.
SET_SCREW_VIEW_ARROW = (
    (_TAP_MOUTH[0] - 0.0004, _TAP_MOUTH[1] - 0.010),
    _TAP_MOUTH,
)
# Decimal places are the part's (dt_pinion_cam_spec.DRAWING_PRECISION, applied
# by build_dt_pinion_cam).  The sheet only reads them back.

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame: bore axis on model Z through the origin, collar Z 0..CAM_LEN from
# the front face (tap station datum), OD axis at -Y by ECC (thin wall +Y, heavy
# side -Y), radial #2-56 tap entering at the OD bottom on X = 0 toward +Y. OD
# and eccentricity carry native +/-.002 on exact nominals; length and station
# use the .XX title-block row; tap drill uses DRILLED HOLES.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_pinion_cam"
_GEOM = "dt_pinion_cam_geometry"
_BUILD = "build_dt_pinion_cam"
_FRAME = (_BUILD, "__frame__")
_NOTES = DRAWING_NOTES.splitlines()
_CAM_OD_FINISH = surface_finish_by_key(SURFACE_FINISHES, "cam_od")


def _plane(value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": "z", "value": value}


part_metadata(
    model_sources=(_FRAME, (_GEOM, "CAM_OD"), (_GEOM, "CAM_LEN"), (_GEOM, "ECC")),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
# Both end faces, square to the bore: the front (Z = 0) is the face the tap
# station runs from; the length between them is the OD's.
requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={"plane": (_plane(0.0), (_FRAME,))},
)
requirement(
    "rear_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), CAM_LEN),),
    requirements=("plane",),
    fields={"plane": (_plane(CAM_LEN), (_FRAME, (_GEOM, "CAM_LEN")))},
)
# The turned OD the MHA-DT-25 follower pin rides: Ø.575 at the title block's
# +/-.005 (SIDE_KEEP "CollarOd", fit audit S3), its length .35 (SIDE_KEEP
# "Depth") and the sheet's one roughness symbol (SURFACE_FINISHES "cam_od").
requirement(
    "cam_od",
    kind="outside_cylinder",
    faces=(_CAM_OD_FINISH.face,),
    requirements=("dia", "length", "finish_ra"),
    fields={
        "at": ([0.0, -ECC, 0.0], (_FRAME, (_GEOM, "ECC"))),
        "axis": ((0.0, 0.0, 1.0), (_FRAME,)),
        "dia": (
            limits(CAM_OD, _P["CollarOd"], unit=UNIT),
            ((_GEOM, "CAM_OD"), "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (CAM_OD, ((_GEOM, "CAM_OD"),)),
        "length": (
            limits(CAM_LEN, _P["Depth"], unit=UNIT),
            ((_GEOM, "CAM_LEN"), "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "length_nominal": (CAM_LEN, ((_GEOM, "CAM_LEN"),)),
        "finish_ra": (_CAM_OD_FINISH.roughness_um, ("SURFACE_FINISHES",)),
        "mates": (FOLLOWER_PIN_NUMBER, ("FOLLOWER_PIN_NUMBER",)),
    },
    precision={"dia": _P["CollarOd"], "length": _P["Depth"], "finish_ra": 1},
)
# Eccentric bore on the origin, F drilled through from the front face (BoreDia
# .257 under the title block's DRILLED HOLES row; the set screw locks the
# MHA-DT-17 rod in it: owner question timed out 2026-12-06; default A
# (rule-clean); supersedes F19/U27 for this bore; owner may reverse; #2144).
# Eccentricity .079 (CollarCy, +/-.005, fit audit S3) locates it along Y;
# thin-side wall prints as a minimum limit .0705 MIN (ThinWallMin, owner minor
# RV-01).
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(BORE),),
    requirements=("dia", "thru", "process", "mates", "eccentricity", "thin_wall_min"),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ((0.0, 0.0, 1.0), (_FRAME,)),
        "dia": (
            drilled_limits(BORE, _P["BoreDia"], unit=UNIT),
            ((_GEOM, "BORE"), "BORE_BAND", "UNIT", (_SELF, "FRONT_KEEP")),
        ),
        "nominal_dia": (BORE, ((_GEOM, "BORE"),)),
        "thru": (True, ("BORE_CALLOUT",)),
        "process": ("drill", ("BORE_CALLOUT",)),
        "drill": (BORE_DRILL, ("BORE_DRILL", "BORE_CALLOUT")),
        "callout": (BORE_CALLOUT, ("BORE_CALLOUT", (_SELF, "DIMENSION_CALLOUTS"))),
        "mates": (LIFT_ROD_NUMBER, ("LIFT_ROD_NUMBER",)),
        "diametral_clearance": (
            [ROD_CLEARANCE_MIN, ROD_CLEARANCE_MAX],
            ("ROD_CLEARANCE_MIN", "ROD_CLEARANCE_MAX"),
        ),
        "eccentricity": (
            limits(ECC, _P["CollarCy"], unit=UNIT),
            ((_GEOM, "ECC"), "UNIT", (_SELF, "FRONT_KEEP")),
        ),
        "eccentricity_nominal": (ECC, ((_GEOM, "ECC"),)),
        "eccentricity_from": ("cam_od", ((_SELF, "FRONT_KEEP"),)),
        "eccentricity_axis": ("y", (_FRAME,)),
        "thin_wall_min": (
            THIN_WALL_MIN_MM,
            ("THIN_WALL_MIN_MM", "THIN_WALL_MIN_TOL_TYPE", (_SELF, "FRONT_KEEP")),
        ),
        "thin_wall_callout": (
            THIN_WALL_CALLOUT,
            ("THIN_WALL_CALLOUT", (_SELF, "DIMENSION_CALLOUTS")),
        ),
        "thin_side": ((0.0, 1.0, 0.0), (_FRAME, (_GEOM, "ECC"))),
    },
    precision={
        "dia": _P["BoreDia"],
        "eccentricity": _P["CollarCy"],
        "thin_wall_min": _P["ThinWallMin"],
    },
)
# Radial #2-56 set-screw tap (#50 drill, DRILLED HOLES row, through heavy wall
# to bore) at .16 from the front face on VIEW A. Enters at the OD bottom on the
# bore/OD centreline opposite the thin wall (shown hidden on front view and
# directly on VIEW A). Note 2 supplies its loose set screw.
_TAP_ENTRY = [0.0, -(ECC + CAM_OD / 2.0), SET_SCREW_Z]
_TAP_FROM_THIN_SIDE_DEG = math.degrees(math.atan2(_TAP_ENTRY[0], _TAP_ENTRY[1]))
_TAP_ENTRY_SOURCES = (_FRAME, (_BUILD, "_TAP_PLANE_Y"), (_BUILD, "build"))
requirement(
    "set_screw_tap",
    kind="threaded_hole",
    faces=(CylinderFace(TAP_DRILL_DIA),),
    requirements=("thread", "dia", "station", "angle_from_thin_side_deg"),
    fields={
        "at": (_TAP_ENTRY, (*_TAP_ENTRY_SOURCES, (_GEOM, "SET_SCREW_Z"))),
        "axis": ((0.0, 1.0, 0.0), _TAP_ENTRY_SOURCES),
        "thread": (
            f"{TAP_DRILL_CALLOUT.splitlines()[-1]}-{SET_SCREW_HOLE_SPEC.thread_class}",
            ("TAP_DRILL_CALLOUT", (_GEOM, "SET_SCREW_HOLE_SPEC")),
        ),
        "dia": (
            drilled_limits(TAP_DRILL_DIA, _P["TapDrillDia"], unit=UNIT),
            ((_GEOM, "TAP_DRILL_DIA"), "UNIT", (_SELF, "BOTTOM_KEEP")),
        ),
        "nominal_dia": (TAP_DRILL_DIA, ((_GEOM, "TAP_DRILL_DIA"),)),
        "process": ("drill", ("TAP_DRILL_CALLOUT",)),
        "into": ("bore", ("TAP_DRILL_CALLOUT", (_GEOM, "SET_SCREW_HOLE_SPEC"))),
        "callout": (
            TAP_DRILL_CALLOUT,
            ("TAP_DRILL_CALLOUT", (_SELF, "DIMENSION_CALLOUTS")),
        ),
        "station": (
            limits(SET_SCREW_Z, _P["TapCz"], unit=UNIT),
            ((_GEOM, "SET_SCREW_Z"), "UNIT", (_SELF, "BOTTOM_KEEP")),
        ),
        "station_nominal": (SET_SCREW_Z, ((_GEOM, "SET_SCREW_Z"),)),
        "station_from": ("front_face", ((_SELF, "BOTTOM_KEEP"),)),
        "angle_from_thin_side_deg": (
            _TAP_FROM_THIN_SIDE_DEG,
            (*_TAP_ENTRY_SOURCES, (_SELF, "SET_SCREW_VIEW_ARROW")),
        ),
        "view": (SET_SCREW_VIEW_LABEL, ((_SELF, "SET_SCREW_VIEW_LABEL"),)),
        "hardware_note": (
            _NOTES[SCREW_NOTE_NUMBER - 1],
            ("DRAWING_NOTES", "SCREW_NOTE_NUMBER"),
        ),
    },
    precision={"dia": _P["TapDrillDia"], "station": _P["TapCz"]},
)


def _limit_witness_lines(
    adapter: Any, annotations: list[Any], names: set[str], length: float
) -> None:
    """Keep long axis witnesses from running through the circular profile."""
    remaining = set(names)
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name not in remaining:
            continue
        native_annotation = _early_bound(annotation, "IAnnotation")
        display = _early_bound(
            native_annotation.GetSpecificAnnotation(), "IDisplayDimension"
        )
        display.MaxWitnessLineLength = float(length)
        if abs(float(display.MaxWitnessLineLength) - length) > 1e-9:
            raise RuntimeError(f"{name}: maximum witness-line length did not persist")
        remaining.remove(name)
    if remaining:
        raise RuntimeError(
            f"missing dimensions for witness-line limits: {sorted(remaining)!r}"
        )
    adapter.currentModel.GraphicsRedraw2()


def _add_view_arrow(adapter: Any, front: Any) -> None:
    """The letter arrow on the front view naming the removed set-screw view:
    square up onto the tap's mouth (draw_sm_summing_lever's view G arrow)."""
    text_xy, tip_xy = SET_SCREW_VIEW_ARROW
    label = f"view {SET_SCREW_VIEW_LETTER} viewing arrow"
    note = add_leader_note(
        adapter,
        SET_SCREW_VIEW_LETTER,
        text_xy=text_xy,
        attach_xy=tip_xy,
        view=front,
        label=label,
    )
    square_view_arrow(
        adapter, note, text_xy=text_xy, tip_xy=tip_xy, axis=0, label=label,
        letter_height=VIEW_LETTER_HEIGHT,
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pinion-cam source", adapter.open_model(str(SOURCE)))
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
            "Isometric View Note",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
            "Isometric View Note",
        ),
    )
    drawing_model, sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("dt-pinion-cam"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Pinion Lift Cam Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "pinion lift cam; eccentric collar; steel",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(3, 1))
    side = place_view(adapter, str(SOURCE), "*Right", *SIDE_CENTER, scale=(3, 1))
    bottom = place_view(adapter, str(SOURCE), "*Bottom", *BOTTOM_CENTER, scale=(3, 1))
    # Built-in isometric looks from +Y and hides the -Y set-screw opening; use
    # the front-bottom-right octant so the tapped opening is visible.
    iso = place_view(
        adapter, str(SOURCE), octant_view_name(1, -1, 1), *ISO_CENTER, scale=(2, 1)
    )
    # Keep hidden lines on the front view to show the tap entering the heavy
    # wall opposite the bore offset.
    set_hidden_lines_visible(adapter, front)
    for view in (side, bottom, iso):
        set_hidden_lines_removed(adapter, view)

    # The construction-only tap reference is now unabsorbed and saved hidden;
    # opt into the established per-view import without changing its ownership.
    bottom_annotations = curate_view_dimensions(
        adapter,
        bottom,
        keep=BOTTOM_KEEP,
        view_label="set-screw end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    side_annotations = curate_view_dimensions(
        adapter,
        side,
        keep=SIDE_KEEP,
        view_label="profile",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*bottom_annotations, *front_annotations, *side_annotations]
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    _limit_witness_lines(
        adapter,
        front_annotations,
        {"CollarCy"},
        0.008,
    )
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    # Skip explicit centre marks: the template auto-marks each hole on view
    # placement, and AutoInsertCenterMarks2 would duplicate them (#913).

    # Cam-OD roughness (the follower's running surface): the lower-right OD
    # rim, clear of the bore callout's upper-left diagonal and of the tap
    # drill's hidden lines at the bottom, with a small routine callout below.
    od_center = (FRONT_CENTER[0], _front_y(-ECC))
    od_finish_edge = (
        od_center[0] + OD_R_SHEET * _SQRT_HALF,
        od_center[1] - OD_R_SHEET * _SQRT_HALF,
    )
    add_surface_finish(
        adapter,
        front,
        edge_xy=od_finish_edge,
        symbol_xy=(0.150, 0.105),
        control=surface_finish_by_key(SURFACE_FINISHES, "cam_od"),
        label="cam OD finish",
        char_height=0.0025,
    )

    add_property_linked_note(adapter, "Manufacturing Notes", 0.020, 0.060)
    _add_view_arrow(adapter, front)
    if add_note(adapter, SET_SCREW_VIEW_LABEL, *SET_SCREW_VIEW_LABEL_XY) is None:
        raise RuntimeError("failed to label the cam's set-screw view")
    add_property_linked_note(adapter, "Isometric View Note", 0.325, 0.205)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Pinion Lift Cam Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        # One native tap adds one redundant automatic thread note; the
        # dimension's curated callout already releases the same thread.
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

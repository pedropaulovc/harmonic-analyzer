r"""Create the drawing for MHA-DT-12-TL-03, the cam fixture's clamp washer.

Shop tooling (the cylinder gears' cam turning kit MHA-DT-12-TL-00). The PART
owns the print (``dt_cylinder_gear_tl_cam_clamp_washer_spec``): places and
every callout; this recipe places the marked dimensions and proves the
import kept them.

At 4:1 (the hub plug's recipe, ``draw_ch_rocker_strap_tl_hub_plug``):

* the PROFILE (``*Front`` turned a quarter turn, so the axis lies
  horizontal as in the lathe and model +Y runs left; rule 11) carries the
  OD, moved from the face view where it crosses the centre, right of it,
  and the thickness under it;
* the FACE VIEW left of it (third angle: looking along -Y at the profile's
  left end, the screw-head face) keeps the bore with its #9 DRILL THRU;
* the isometric at the sheet scale.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_cylinder_gear_tl_cam_clamp_washer.py dt-cylinder-gear-tl-cam-clamp-washer
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import dimension_name, place_view

import _telemetry
import dt_cylinder_gear_tl_cam_clamp_washer_spec as spec
from _check import check
from _com import _early_bound
from _drawing_centerline import add_view_centerline
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    stamp_drawing_summary,
)
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision, move_model_dimension
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _session import run_build

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cylinder_gear_tl_cam_clamp_washer"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)

SHEET_SCALE = (4.0, 1.0)
VIEW_SCALE = (4, 1)
# The isometric at the sheet scale, so it carries no scale note (rule 9).
ISO_SCALE = VIEW_SCALE
_S = VIEW_SCALE[0] / VIEW_SCALE[1] / 1000.0  # sheet metres per model mm
# *Front turned +90 deg (counter-clockwise): model +Y, up in *Front, runs
# left (draw_pd_transgear_pivot_spacer turns its *Top the other way).
PROFILE_ANGLE = math.pi / 2.0
PROFILE_CENTER = (0.200, 0.165)
# Third angle: the view from the profile's left (+Y) end stands left of it,
# level with its axis.
FACE_CENTER = (0.080, PROFILE_CENTER[1])
ISO_CENTER = (0.330, 0.190)
OD_HALF = spec.OD / 2.0 * _S
HEAD_X = PROFILE_CENTER[0] - spec.THICKNESS / 2.0 * _S  # y = THICKNESS, left
BEARING_X = PROFILE_CENTER[0] + spec.THICKNESS / 2.0 * _S  # y = 0, right
PROFILE_TOP = PROFILE_CENTER[1] + OD_HALF
PROFILE_BOTTOM = PROFILE_CENTER[1] - OD_HALF

# Text blocks, from the hub plug's farm layout audit: a block placed beside
# its dimension's extension lines centres on the keep point, rows from about
# 8 mm above to 7 mm below it; rows about 2 mm a character wide (the bare
# Ø.47 OD is 4 characters, the thickness's 19, the bore's 13).
LENGTH_BLOCK_HALF_WIDTH = 0.020
OD_BLOCK_HALF_WIDTH = 0.008
BORE_BLOCK_HALF_WIDTH = 0.016
BLOCK_BELOW = 0.008
BLOCK_ABOVE = 0.009

# The face view keeps the bore, its rows up and right of the circles; the OD
# imports there too and is parked under the view until it moves.
FACE_KEEP = {
    "WasherBore": (
        FACE_CENTER[0] + OD_HALF + 0.020,
        FACE_CENTER[1] + OD_HALF + 0.015,
    ),
    "WasherOD": (FACE_CENTER[0], FACE_CENTER[1] - OD_HALF - 0.030),
}
# The thickness's block stands OUTSIDE its extension lines (the hub plug's
# r1: lines through their own text), right of the bearing face and under the
# OD's lower extension line, its dimension line carried out to it.
PROFILE_KEEP = {
    "WasherThick": (
        BEARING_X + LENGTH_BLOCK_HALF_WIDTH + 0.007,
        PROFILE_BOTTOM - 0.012,
    ),
}
# The OD's dimension line runs right of the profile, between its extension
# lines, its bare Ø.47 value centred on it.
OD_ON_PROFILE = (BEARING_X + OD_BLOCK_HALF_WIDTH + 0.014, PROFILE_CENTER[1])
MOVED = {"WasherOD": OD_ON_PROFILE}
if set(FACE_KEEP) | set(PROFILE_KEEP) != set().union(*spec.DRAWING_DIMENSIONS.values()):
    raise AssertionError("the clamp washer sheet does not place every marked dimension")
if set(MOVED) | set(PROFILE_KEEP) | {"WasherBore"} != set(
    spec.DRAWING_PRECISION_BY_NAME
):
    raise AssertionError("every clamp washer dimension ends on exactly one view")

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_dt_cylinder_gear_tl_cam_clamp_washer: axis +Y through the origin,
# y = 0 the bearing face, the screw-head face at the thickness). The bearing
# face is the datum end the thickness runs from; each ``span`` is a
# diameter's model-Y extent. The OD takes the .XX row, the thickness the
# .XXX row, the bore the DRILLED HOLES row. The declarations print nothing.
_P = spec.DRAWING_PRECISION_BY_NAME
_C = spec.DIMENSION_CALLOUTS_BY_NAME
_SELF = "draw_dt_cylinder_gear_tl_cam_clamp_washer"
part_metadata(
    model_sources=("THICKNESS", "OD", "BORE_DIA"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "y", "value": 0.0}, ("THICKNESS",)),
        "outward": ([0.0, -1.0, 0.0], ("THICKNESS",)),
    },
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), spec.THICKNESS),),
    requirements=("length",),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": spec.THICKNESS},
            ("THICKNESS",),
        ),
        "outward": ([0.0, 1.0, 0.0], ("THICKNESS",)),
        "length": (
            limits(spec.THICKNESS, _P["WasherThick"], unit=spec.UNIT),
            ("THICKNESS", "UNIT", (_SELF, "PROFILE_KEEP")),
        ),
        "length_nominal": (spec.THICKNESS, ("THICKNESS",)),
        "length_from": ("datum_end", ((_SELF, "PROFILE_KEEP"),)),
        "callout": (_C["WasherThick"], ("DIMENSION_CALLOUTS",)),
    },
    precision={"length": _P["WasherThick"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(spec.OD),),
    requirements=("dia",),
    fields={
        "axis": ([0.0, 1.0, 0.0], ("OD",)),
        "at": ([0.0, 0.0, 0.0], ("OD",)),
        "span": ([0.0, spec.THICKNESS], ("THICKNESS",)),
        "dia": (
            limits(spec.OD, _P["WasherOD"], unit=spec.UNIT),
            ("OD", "UNIT", (_SELF, "OD_ON_PROFILE")),
        ),
        "dia_nominal": (spec.OD, ("OD",)),
    },
    precision={"dia": _P["WasherOD"]},
)
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(spec.BORE_DIA),),
    requirements=("dia", "thru"),
    fields={
        "axis": ([0.0, 1.0, 0.0], ("BORE_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("BORE_DIA",)),
        "span": ([0.0, spec.THICKNESS], ("THICKNESS",)),
        "dia": (
            drilled_limits(spec.BORE_DIA, _P["WasherBore"], unit=spec.UNIT),
            ("BORE_DIA", "UNIT", (_SELF, "FACE_KEEP")),
        ),
        "nominal_dia": (spec.BORE_DIA, ("BORE_DIA",)),
        "thru": (True, ("DIMENSION_CALLOUTS",)),
        "process": ("drill", ("DIMENSION_CALLOUTS",)),
        "wall_min": (spec.WALL_MIN, ("WALL_MIN",)),
        "callout": (_C["WasherBore"], ("DIMENSION_CALLOUTS",)),
    },
    precision={"dia": _P["WasherBore"]},
)


def _assert_part_text(adapter: Any, annotations: list[Any]) -> None:
    """The part authors every callout below its value (and leaves unannotated
    dimensions empty); the import must carry each unchanged (the drawing never
    writes them, #1942)."""
    # swDimensionTextCalloutBelow 4.
    expected = {
        (4, name): spec.DIMENSION_CALLOUTS_BY_NAME.get(name, "")
        for name in spec.DRAWING_PRECISION_BY_NAME
    }
    found: dict[tuple[int, str], str] = {}
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        slots = [slot for slot, expected_name in expected if expected_name == name]
        if not slots:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        for slot in slots:
            found[(slot, name)] = str(display.GetText(slot) or "").replace("\r\n", "\n")
    if found != expected:
        raise RuntimeError(
            f"clamp washer dimension text did not import: {found!r} != {expected!r}"
        )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open clamp washer source", adapter.open_model(str(SOURCE)))
    required = ("Number", "Material Specification", "Finish", "Quantity")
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
            0: "Cylinder Gear Cam Fixture Clamp Washer Drawing",
            1: "Harmonic Analyzer shop tooling drawing",
            2: "Harmonic Analyzer Project",
            3: f"cam fixture clamp washer; turned 4140; {spec.NUMBER}",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    face = place_view(adapter, str(SOURCE), "*Top", *FACE_CENTER, scale=VIEW_SCALE)
    profile = place_view(
        adapter, str(SOURCE), "*Front", *PROFILE_CENTER, scale=VIEW_SCALE
    )
    native_profile = _early_bound(profile, "IView")
    native_profile.Angle = PROFILE_ANGLE
    if (
        abs(math.remainder(float(native_profile.Angle) - PROFILE_ANGLE, 2.0 * math.pi))
        > 1e-9
    ):
        raise RuntimeError("failed to lay the clamp washer profile horizontal")
    drawing_model.EditRebuild3()
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    # A turned part needs no hidden lines (drawing-guidelines.md rule 9).
    for view in (face, profile, iso):
        set_hidden_lines_removed(adapter, view)

    face_annotations = curate_view_dimensions(
        adapter,
        face,
        keep=FACE_KEEP,
        view_label="face",
        dimensions_by_feature=spec.DRAWING_DIMENSIONS,
    )
    profile_annotations = curate_view_dimensions(
        adapter,
        profile,
        keep=PROFILE_KEEP,
        view_label="profile",
        dimensions_by_feature=spec.DRAWING_DIMENSIONS,
    )
    moved = []
    for name, text_xy in MOVED.items():
        donors = [a for a in face_annotations if dimension_name(adapter, a) == name]
        if len(donors) != 1:
            raise RuntimeError(f"expected one {name} donor dimension on the face view")
        moved.append(
            move_model_dimension(adapter, donors[0], profile, text_xy, source_view=face)
        )
    annotations = [
        *(a for a in face_annotations if dimension_name(adapter, a) not in MOVED),
        *profile_annotations,
        *moved,
    ]
    # Places (and so each dimension's title-block row) are the part's; the
    # sheet only proves the import kept them, and its text.
    assert_imported_precision(adapter, annotations, spec.DRAWING_PRECISION_BY_NAME)
    _assert_part_text(adapter, annotations)
    # The profile's axis (the template centre-marks the face view's circles
    # as the view is placed, draw_mg_wheel_drum).
    add_view_centerline(
        adapter,
        profile,
        face_xy=(PROFILE_CENTER[0], PROFILE_CENTER[1] + OD_HALF / 2.0),
        label="clamp washer axis centerline",
    )
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cylinder Gear Cam Fixture Clamp Washer Drawing",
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

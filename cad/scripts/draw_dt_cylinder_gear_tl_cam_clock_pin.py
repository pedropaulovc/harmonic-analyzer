r"""Create the drawing for MHA-DT-12-TL-02, the cam fixture's clock pin.

Shop tooling (the cylinder-gear cam-turning kit MHA-DT-12-TL-00). The PART
owns the print (``dt_cylinder_gear_tl_cam_clock_pin_spec``): places, the
tip's band, the shank's reference brackets and its callout; this recipe
places the marked dimensions and proves the import kept them.

At 10:1 on one landscape sheet:

* the SIDE VIEW (``*Front`` turned -90 deg, so model +Y runs to paper-right:
  the shank's pressed end on the left, the tip at the free end as it stands
  in the lathe; rule 11) carries both diameters and both lengths: the
  shank's REF Ø below-left with the ream it is turned to press into, the
  tip's banded Ø right of it, the two lengths in one row under it; datum A
  on the shank and the tip's circular runout to A above it;
* the isometric at the sheet scale.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_cylinder_gear_tl_cam_clock_pin.py dt-cylinder-gear-tl-cam-clock-pin
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import dimension_name, place_view

import _telemetry
import dt_cylinder_gear_tl_cam_clock_pin_spec as spec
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
from _drawing_dimensions import assert_imported_precision
from _drawing_gdt import add_datum_feature, add_feature_control_frame
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _gtol_cylinder import CylinderFace
from _gtol_face_resolve import resolve_faces
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _session import run_build

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cylinder_gear_tl_cam_clock_pin"]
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

# A .280 x Ø.0615 pin: 10:1 keeps both diameters, their text and the frame
# legible on the landscape sheet.
SHEET_SCALE = (10.0, 1.0)
VIEW_SCALE = (10, 1)
_S = VIEW_SCALE[0] / VIEW_SCALE[1] / 1000.0  # sheet metres per model mm
# The *Front view turned -90 deg: model +Y (the pin axis) runs to paper-right.
SIDE_ANGLE = -math.pi / 2.0
SIDE_CENTER = (0.150, 0.165)
ISO_CENTER = (0.330, 0.190)
SHANK_HALF = spec.SHANK_DIA / 2.0 * _S
TIP_HALF = spec.TIP_DIA / 2.0 * _S


def side_x(model_y: float) -> float:
    """Sheet x of model y on the side view, which centres the pin's box
    (y 0..PIN_LENGTH) and lays model +Y to the right."""
    return SIDE_CENTER[0] + (model_y - spec.PIN_LENGTH / 2.0) * _S


SHANK_END_X = side_x(0.0)  # the pressed end face, the view's left edge
SHOULDER_X = side_x(spec.SHANK_LENGTH)
TIP_END_X = side_x(spec.PIN_LENGTH)  # the tip's end, its right edge
SHANK_MID_X = side_x(spec.SHANK_LENGTH / 2.0)
TIP_MID_X = side_x(spec.SHANK_LENGTH + spec.TIP_LENGTH / 2.0)

# Text blocks (keep points are each value's centre). The shank's REF Ø
# stands below-left of the pressed end, so its dimension line runs down from
# the lower extension line to the value and its two callout rows hang under
# the value, clear of the line. The tip's banded Ø stands right of the tip
# on its own dimension line. Both lengths share one row under the view, each
# between its own extension lines.
LENGTH_ROW_Y = SIDE_CENTER[1] - SHANK_HALF - 0.017
SIDE_KEEP = {
    "ShankDia": (SHANK_END_X - 0.030, SIDE_CENTER[1] - 0.025),
    "TipDia": (TIP_END_X + 0.028, SIDE_CENTER[1]),
    "ShankLength": (SHANK_MID_X, LENGTH_ROW_Y),
    "TipLength": (TIP_MID_X, LENGTH_ROW_Y),
}
if set(SIDE_KEEP) != set().union(*spec.DRAWING_DIMENSIONS.values()):
    raise AssertionError("the clock pin sheet does not place every marked dimension")

# Datum A, the shank: its triangle on the shank's upper silhouette, left of
# the middle, the symbol straight above (draw_pd_transgear_knob_shaft's
# journal datum). The tip's runout frame (top-left anchored, about 7.0 x
# 26.8 mm, draw_pd_transgear_pivot_spacer) stands above the tip, right of
# the datum symbol, its leader down to the tip's upper silhouette.
DATUM_A_MODEL_Y = 0.4 * spec.SHANK_LENGTH
DATUM_A_PICK = (side_x(DATUM_A_MODEL_Y), SIDE_CENTER[1] + SHANK_HALF)
DATUM_A_SYMBOL = (DATUM_A_PICK[0], DATUM_A_PICK[1] + 0.011)
RUNOUT_LANDING = (TIP_MID_X, SIDE_CENTER[1] + TIP_HALF)
RUNOUT_FRAME = (SHOULDER_X + 0.004, SIDE_CENTER[1] + 0.032)
FRAME_HEIGHT = 0.00703
FRAME_WIDTH = 0.02675
RUNOUT_LABEL = "clock pin tip circular runout to the shank"
# A projected landing may sit this far from its laid-out point.
_LANDING_TOL_M = 0.0005


def _assert_layout_projection(adapter: Any, view: Any) -> None:
    """The turned view lays the pin where the layout constants assume: the
    datum pick and the runout landing project onto their laid-out points
    (a wrong turn would put the tip on the left)."""
    expected = {"datum A pick": DATUM_A_PICK, "runout landing": RUNOUT_LANDING}
    projected = model_points_in_view(
        adapter,
        view,
        (
            # Model -X is paper-up once +Y turns to paper-right.
            (-spec.SHANK_DIA / 2000.0, DATUM_A_MODEL_Y / 1000.0, 0.0),
            (
                -spec.TIP_DIA / 2000.0,
                (spec.SHANK_LENGTH + spec.TIP_LENGTH / 2.0) / 1000.0,
                0.0,
            ),
        ),
        label="clock pin layout points",
        names=tuple(expected),
    )
    for (name, laid_out), actual in zip(expected.items(), projected, strict=True):
        if math.dist(laid_out, actual) > _LANDING_TOL_M:
            raise RuntimeError(
                f"clock pin {name} projects to {actual!r}, not its laid-out {laid_out!r}"
            )


def _assert_part_text(adapter: Any, annotations: list[Any]) -> None:
    """The part brackets the shank Ø as a reference and authors its callout
    below; the import must carry both unchanged (the drawing never writes
    them, #1942), or the sheet would print a bare Ø.0615 with no row."""
    # swDimensionTextPrefix 1, Suffix 2, CalloutBelow 4.
    expected = {
        (slot, name): text
        for name in set().union(*spec.REFERENCE_DIMENSIONS.values())
        for slot, text in ((1, spec.REFERENCE_PREFIX), (2, spec.REFERENCE_SUFFIX))
    }
    expected.update(
        {(4, name): text for name, text in spec.DIMENSION_CALLOUTS_BY_NAME.items()}
    )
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
            f"clock pin dimension text did not import: {found!r} != {expected!r}"
        )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open clock-pin source", adapter.open_model(str(SOURCE)))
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
            0: "Cylinder Gear Cam Fixture Clock Pin Drawing",
            1: "Harmonic Analyzer shop tooling drawing",
            2: "Harmonic Analyzer Project",
            3: f"cam fixture clock pin; turned; {spec.NUMBER}",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    side = place_view(adapter, str(SOURCE), "*Front", *SIDE_CENTER, scale=VIEW_SCALE)
    native_side = _early_bound(side, "IView")
    native_side.Angle = SIDE_ANGLE
    if abs(math.remainder(float(native_side.Angle) - SIDE_ANGLE, 2.0 * math.pi)) > 1e-9:
        raise RuntimeError("failed to lay the clock pin's side view horizontal")
    drawing_model.EditRebuild3()
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    # A turned part needs no hidden lines (drawing-guidelines.md rule 9).
    for view in (side, iso):
        set_hidden_lines_removed(adapter, view)
    _assert_layout_projection(adapter, side)

    annotations = curate_view_dimensions(
        adapter,
        side,
        keep=SIDE_KEEP,
        view_label="side",
        dimensions_by_feature=spec.DRAWING_DIMENSIONS,
    )
    # Places (and so each dimension's title-block row), the tip's band and the
    # shank's text are the part's; the sheet only proves the import kept them.
    assert_imported_precision(adapter, annotations, spec.DRAWING_PRECISION_BY_NAME)
    _assert_part_text(adapter, annotations)
    add_view_centerline(
        adapter,
        side,
        face_xy=(SHANK_MID_X, SIDE_CENTER[1] + SHANK_HALF / 2.0),
        label="clock pin axis centerline",
    )
    # Datum A, the shank, on its upper silhouette.
    add_datum_feature(
        adapter,
        side,
        edge_xy=DATUM_A_PICK,
        entity_type="SILHOUETTE",
        symbol_xy=DATUM_A_SYMBOL,
        datum=spec.SHANK_DATUM,
        label="clock pin shank datum",
    )
    # The tip runs true to A: its centre is the station that clocks the cam.
    tip_face = resolve_faces(
        _early_bound(native_side.ReferencedDocument, "IModelDoc2"),
        {"tip": CylinderFace(spec.TIP_DIA)},
    )["tip"]
    add_feature_control_frame(
        adapter,
        side,
        entity=tip_face,
        entity_type="FACE",
        leader_attach_xy=RUNOUT_LANDING,
        frame_xy=RUNOUT_FRAME,
        characteristic="circular_runout",
        tolerance=spec.GEOMETRIC_TOLERANCES_IN["tip circular runout to shank"],
        datums=(spec.SHANK_DATUM,),
        label=RUNOUT_LABEL,
    )
    # Re-assert the display mode now the last annotation has landed: an
    # annotation attached after placement can leave a view's edge set
    # unregenerated (draw_pd_transgear_pivot_spacer).
    set_hidden_lines_removed(adapter, side)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cylinder Gear Cam Fixture Clock Pin Drawing",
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

r"""Create the manufacturing drawing for the south cylinder-bank end disc (MHA-DT-26)."""

from __future__ import annotations

import argparse
import sys
from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.solidworks.drawing import (
    auto_center_marks,
    dimension_name,
    place_view,
)

from _check import check
from _com import _read_member
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    stamp_drawing_summary,
)
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _session import run_build
import _telemetry
from dt_cylinder_end_disc_spec import (
    BORE_CALLOUT,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    UNIT,
    WASHER_BORE,
    WASHER_OD,
    WASHER_THICK,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cylinder_end_disc"]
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

# A native axial section puts both turned diameters on solid side-view edges.
# The end view carries only its cutting line and centre mark.
SHEET_SCALE = (2.0, 1.0)
VIEW_SCALE = (2, 1)
FRONT_CENTER = (0.105, 0.175)
SECTION_CENTER = (0.225, 0.175)
ISO_CENTER = (0.350, 0.175)

HALF_OD = WASHER_OD * VIEW_SCALE[0] / (2.0 * VIEW_SCALE[1] * 1000.0)
SECTION_LINE = (
    (FRONT_CENTER[0], FRONT_CENTER[1] - HALF_OD - 0.005),
    (FRONT_CENTER[0], FRONT_CENTER[1] + HALF_OD + 0.005),
)
# Offset the .11 thickness right of the 2.8 mm extension-line pair so their
# overshoot does not strike the text. Prints value alone (compensated at
# pedestal installation).
SECTION_KEEP = {
    "DiscDia": (0.195, 0.175),
    "BoreDia": (0.270, 0.175),
    "DiscThick": (0.265, 0.255),
}
DIMENSION_CALLOUTS = {
    "BoreDia": BORE_CALLOUT,
}

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_dt_cylinder_end_disc: axis +Z through the origin, the annulus
# extruded +Z by the thickness; z = 0 is the datum end the thickness runs
# from). The O.D. and thickness take the title block's .XX row, the bore the
# DRILLED HOLES row. Each ``span`` is a diameter's model-Z extent. The
# declarations print nothing.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_cylinder_end_disc"
part_metadata(
    model_sources=("WASHER_OD", "WASHER_BORE", "WASHER_THICK"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("WASHER_THICK",)),
        "outward": ([0.0, 0.0, -1.0], ("WASHER_THICK",)),
    },
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), WASHER_THICK),),
    requirements=("length",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": WASHER_THICK},
            ("WASHER_THICK",),
        ),
        "outward": ([0.0, 0.0, 1.0], ("WASHER_THICK",)),
        "length": (
            limits(WASHER_THICK, _P["DiscThick"], unit=UNIT),
            ("WASHER_THICK", "UNIT", (_SELF, "SECTION_KEEP")),
        ),
        "length_nominal": (WASHER_THICK, ("WASHER_THICK",)),
        "length_from": ("datum_end", ((_SELF, "SECTION_KEEP"),)),
    },
    precision={"length": _P["DiscThick"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(WASHER_OD),),
    requirements=("dia",),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("WASHER_OD",)),
        "at": ([0.0, 0.0, 0.0], ("WASHER_OD",)),
        "span": ([0.0, WASHER_THICK], ("WASHER_THICK",)),
        "dia": (
            limits(WASHER_OD, _P["DiscDia"], unit=UNIT),
            ("WASHER_OD", "UNIT", (_SELF, "SECTION_KEEP")),
        ),
        "dia_nominal": (WASHER_OD, ("WASHER_OD",)),
    },
    precision={"dia": _P["DiscDia"]},
)
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(WASHER_BORE),),
    requirements=("dia", "thru"),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("WASHER_BORE",)),
        "at": ([0.0, 0.0, 0.0], ("WASHER_BORE",)),
        "span": ([0.0, WASHER_THICK], ("WASHER_THICK",)),
        "dia": (
            drilled_limits(WASHER_BORE, _P["BoreDia"], unit=UNIT),
            ("WASHER_BORE", "WASHER_BORE_BAND", "UNIT", (_SELF, "SECTION_KEEP")),
        ),
        "nominal_dia": (WASHER_BORE, ("WASHER_BORE",)),
        "thru": (True, ("BORE_CALLOUT",)),
        "process": ("drill", ("BORE_CALLOUT",)),
        "callout": (BORE_CALLOUT, ("BORE_CALLOUT",)),
    },
    precision={"dia": _P["BoreDia"]},
)

# swDimensionTextParts_e.swDimensionTextCalloutBelow. These are ordinary
# model display dimensions, not Hole Wizard callouts (GetText excludes those).
_CALLOUT_BELOW = 4


def _set_required_callouts(adapter: Any, annotations: list[Any]) -> None:
    """Refuse export unless the process and datum requirements persist."""
    remaining = dict(DIMENSION_CALLOUTS)
    for annotation in annotations:
        annotation = _sw_type_info.early_bound_or_flag(
            annotation, "IAnnotation", "GetSpecificAnnotation"
        )
        name = dimension_name(adapter, annotation)
        if name not in remaining:
            continue
        text = remaining[name]
        display = annotation.GetSpecificAnnotation()
        if display is None:
            raise RuntimeError(f"disc dimension {name!r} has no display annotation")
        display = _sw_type_info.early_bound_or_flag(
            display, "IDisplayDimension", "SetText", "GetText"
        )
        # SetText returns void: do not route either call through _attempt,
        # which swallows COM exceptions. DRILL THRU selects the bore limits
        # used by the clearance proof, so an ineffective write must fail too.
        display.SetText(_CALLOUT_BELOW, text)
        actual = display.GetText(_CALLOUT_BELOW)
        if actual != text:
            raise RuntimeError(
                f"disc dimension {name!r} below callout did not persist: "
                f"{actual!r} != {text!r}"
            )
        del remaining[name]
    if remaining:
        raise RuntimeError(f"disc required callouts missing: {sorted(remaining)}")


def _close_open_documents(adapter: Any) -> None:
    """Close resident documents by title before reopening the saved sheet."""
    app = adapter.swApp
    for _ in range(50):
        doc = adapter._attempt(
            lambda: _read_member(app, "IActiveDoc2"), default=None
        )
        if doc is None:
            break
        title = str(_read_member(doc, "GetTitle") or "")
        if not title:
            raise RuntimeError(
                "resident document has an empty title; refusing CloseDoc('')"
            )
        adapter._attempt(lambda t=title: app.CloseDoc(t), default=None)
    adapter._attempt(lambda: app.CloseAllDocuments(True), default=None)


def _reopen_settled_drawing(adapter: Any, *, pdf_title: str) -> dict[str, str]:
    """Reopen the just-saved drawing from disk and re-export PDF/PNG (#4558).

    SolidWorks computes slightly different section-view hatch boundary clipping
    between initial ``CreateSectionViewAt5`` creation and deserializing the
    saved ``.SLDDRW`` via ``OpenDoc6``, while subsequent reopens match the
    first reopened state identically. Reopening from a sibling staging copy
    keeps ``OUTPUTS.slddrw`` unlocked for ``finalize_drawing``'s save and puts
    the built PDF/PNG on the exact post-open rendering state without altering
    the material hatch pattern or scale.
    """
    staging = OUTPUTS.slddrw.with_name(f".{OUTPUTS.slddrw.stem}.reopen.SLDDRW")
    if staging.exists():
        staging.unlink()
    _close_open_documents(adapter)
    OUTPUTS.slddrw.replace(staging)
    try:
        check(f"reopen saved {PART_STEM} drawing", adapter.open_model(str(staging)))
        return finalize_drawing(
            adapter,
            OUTPUTS,
            pdf_title=pdf_title,
            scale=SHEET_SCALE,
            layout=SPEC.layout,
        )
    finally:
        if staging.exists():
            try:
                staging.unlink()
            except OSError:
                _close_open_documents(adapter)
                staging.unlink(missing_ok=True)


def _require_horizontal_axis(adapter: Any, section: Any) -> None:
    south, north = model_points_in_view(
        adapter,
        section,
        ((0.0, 0.0, 0.0), (0.0, 0.0, WASHER_THICK / 1000.0)),
        label="disc turning axis",
        names=("south face", "north face"),
    )
    if abs(north[0] - south[0]) <= 1e-8 or abs(north[1] - south[1]) > 1e-8:
        raise RuntimeError("disc axial section does not have a horizontal turning axis")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open cylinder-end-disc source", adapter.open_model(str(SOURCE)))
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
        required=("Number", "Material Specification", "Finish", "Quantity"),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("dt-cylinder-end-disc"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Cylinder Bank South End Disc Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "cylinder bank south end disc; C36000 brass",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    # Reuse the pinion-sleeve longitudinal-section recipe. The shared helper
    # reads back the exact centre cut; targeted import below must deliver the
    # real model diameters or fail, never substitute numeric drawing text.
    section = create_section_view(
        adapter,
        front,
        line_start=SECTION_LINE[0],
        line_end=SECTION_LINE[1],
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="south end disc axial centre section",
    )
    _require_horizontal_axis(adapter, section)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    for view in (front, section, iso):
        set_hidden_lines_removed(adapter, view)

    annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="disc axial section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    _set_required_callouts(adapter, annotations)
    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center mark to the disc face view")

    pdf_title = "Cylinder Bank South End Disc Manufacturing Drawing"
    finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title=pdf_title,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
    )
    return _reopen_settled_drawing(adapter, pdf_title=pdf_title)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

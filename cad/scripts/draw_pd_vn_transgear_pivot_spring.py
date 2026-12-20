"""The as-supplied 9715K43 curved disc spring, with its four catalogue sizes on the views.

The sheet shows the ``AS SUPPLIED STOCK`` configuration (the true single-axis
cylindrically curved disc spring at ``FREE_HEIGHT``) in third-angle Front, Top,
and Right views plus a shaded Isometric. The four physical catalogue reference
sizes import natively from the part's transformed-frame reference sketches
(``SupplierPlanRef`` on Front for ``(Ø.200)`` and ``(Ø.423)``; ``SupplierHeightRef``
on Top for ``(.047) FREE`` and ``(.011)``), keeping the footer to the four
purchased-part identification lines (rules 7 and 10).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
import math
import sys
from typing import Any

from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    dimension_name,
    iter_views,
    view_name,
)

import _telemetry
from _com import _early_bound
from _drawing_annotation_extent import PLACE_SETTLE_M
from _drawing_common import rebuild_drawing
from _drawing_dimension_import import _model_item_paths
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_layout_audit import _Reader, _dump_annotation
from _drawing_leaders import set_near_side_diameter
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _layout_audit import display_box
from _layout_geometry import ARROW_TEXT_CLEARANCE_M
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _purchased_fastener_drawing import build_purchased_fastener_drawing
from _session import run_build
from _supplier_dimensions import (
    assert_supplier_reference_dimension,
    supplier_reference_dimension,
)
from _supplier_screw_dimensions import _assert_dimension_source, _binding
import pd_vn_transgear_pivot_spring_spec as supplier_spec

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_vn_transgear_pivot_spring"]
# The footer's ITEM row: the catalogue designation in plain text.
ITEM = "CURVED DISC SPRING"

CONFIGURATION = supplier_spec.SUPPLIER_STOCK_CONFIGURATION
# Pre-fit annotation lanes (left, bottom, right, top) in sheet metres.
SUPPLIER_MARGINS = {
    "*Front": (0.042, 0.0, 0.042, 0.0),
    "*Top": (0.045, 0.0, 0.045, 0.0),
}
# Imported reference dimensions by view orientation.
VIEW_DIMENSIONS: dict[str, tuple[str, ...]] = {
    "*Front": ("SupplierID", "SupplierOD"),
    "*Top": ("SupplierFreeHeight", "SupplierThickness"),
}
_DIMENSION_OWNER = {
    name: feature
    for feature, names in supplier_spec.SUPPLIER_REFERENCE_DIMENSIONS.items()
    for name in names
}
_DIMENSION_SPECS: dict[str, dict[str, Any]] = {
    "SupplierID": {
        "field": "ID",
        "expected_mm": supplier_spec.ID,
        "presentation": "diameter",
        "callout": None,
        "side": -1,
    },
    "SupplierOD": {
        "field": "OD",
        "expected_mm": supplier_spec.OD,
        "presentation": "diameter",
        "callout": None,
        "side": 1,
    },
    "SupplierFreeHeight": {
        "field": "FREE_HEIGHT",
        "expected_mm": supplier_spec.FREE_HEIGHT,
        "presentation": "length",
        "callout": "FREE",
        "side": -1,
    },
    "SupplierThickness": {
        "field": "THICKNESS",
        "expected_mm": supplier_spec.THICKNESS,
        "presentation": "length",
        "callout": None,
        "side": 1,
    },
}

# Template arrowhead geometry (3.556 mm long x 0.762 mm wide) and station offset.
_ARROW_REACH_M = 0.003556 + 0.000762 / 2.0
_HEIGHT_STATION_M = 0.010
_DIAMETER_IMPORT_M = 0.018
_LEADER_LINE_NONE = 3  # swLeaderLineVisibility_e.swLeaderLineNone
_SW_TOL_NONE = 0  # swTolType_e.swTolNONE
_SW_SPECIFY_CONFIG = 3  # swInConfigurationOpts_e.swSpecifyConfiguration
# Each view keeps its reference sketch shown so its dimensions print
# (_drawing_hidden_sketches), and that sketch's construction segments lie on
# the outline: SolidWorks prints them in light grey over the black edges,
# dashed on the TOP view's left flat run, which read as hidden lines with
# nothing to show (machinist review of farm 20261220T024302915Z, 3 of 3 runs,
# [dwg.views.sections]). They are drawn in the outline's black, as
# draw_ch_fulcrum_keeper's reference lines.
_REFERENCE_SKETCHES = {"*Front": "SupplierPlanRef", "*Top": "SupplierHeightRef"}
if any(
    _DIMENSION_OWNER[name] != _REFERENCE_SKETCHES[orientation]
    for orientation, names in VIEW_DIMENSIONS.items()
    for name in names
):
    raise AssertionError("each view's dimensions must come from its reference sketch")
_REFERENCE_SEGMENT_COUNT = 2  # build_pd_vn_transgear_pivot_spring's per sketch
_REFERENCE_LINE_COLOR = 0  # COLORREF black, the outline's colour
_SW_SEL_EXT_SKETCH_SEGS = 24  # swSelectType_e.swSelEXTSKETCHSEGS


def _blacken_reference_segments(adapter: Any, view: Any, orientation: str) -> None:
    """Draw ``view``'s reference-sketch construction segments in black.

    Each segment is named on the model's sketch feature and selected in the
    view as ``<segment>@<sketch>@<component>@<view>``; a point pick on the
    outline would resolve to the edge under it.
    """
    sketch_name = _REFERENCE_SKETCHES[orientation]
    label = f"{supplier_spec.SKU} {orientation} {sketch_name}"
    native = _early_bound(view, "IView")
    model = native.ReferencedDocument
    if model is None:
        raise RuntimeError(f"{label}: the view references no model")
    feature = _early_bound(model, "IPartDoc").FeatureByName(sketch_name)
    if feature is None:
        raise RuntimeError(f"{label}: no such feature in the spring model")
    sketch = _early_bound(
        _early_bound(feature, "IFeature").GetSpecificFeature2(), "ISketch"
    )
    segments = [
        _early_bound(raw, "ISketchSegment") for raw in sketch.GetSketchSegments() or ()
    ]
    if len(segments) != _REFERENCE_SEGMENT_COUNT:
        raise RuntimeError(
            f"{label}: expected {_REFERENCE_SEGMENT_COUNT} segments, found {len(segments)}"
        )
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, view)):
        raise RuntimeError(f"{label}: failed to activate the view")
    paths = _model_item_paths(adapter, view)
    selection = _early_bound(draw.SelectionManager, "ISelectionMgr")
    for source in segments:
        name = str(source.GetName())
        length_mm = float(source.GetLength()) * 1000.0
        draw.ClearSelection2(True)
        picked = any(
            draw.Extension.SelectByID2(
                f"{name}@{sketch_name}@{component}@{in_view}",
                "EXTSKETCHSEGMENT",
                0.0,
                0.0,
                0.0,
                False,
                0,
                null_callout(),
                0,
            )
            for component, in_view in paths
        )
        if not picked:
            # The view's own instance of the model segment.
            mapped = native.GetCorresponding(source)
            if mapped is not None:
                data = selection.CreateSelectData()
                data.View = view
                picked = bool(_early_bound(mapped, "ISketchSegment").Select4(False, data))
        if not picked:
            raise RuntimeError(f"{label}: cannot select {name} in the view")
        kind = int(selection.GetSelectedObjectType3(1, -1))
        if kind != _SW_SEL_EXT_SKETCH_SEGS:
            raise RuntimeError(f"{label}: {name} pick resolved to type {kind}")
        segment = _early_bound(selection.GetSelectedObject6(1, -1), "ISketchSegment")
        picked_mm = float(segment.GetLength()) * 1000.0
        if abs(picked_mm - length_mm) > 1e-4 or not bool(segment.ConstructionGeometry):
            raise RuntimeError(
                f"{label}: {name} pick resolved to {segment.GetName()} "
                f"({picked_mm:.4f} mm, want {length_mm:.4f}; "
                f"construction={bool(segment.ConstructionGeometry)})"
            )
        drawing.SetLineColor(_REFERENCE_LINE_COLOR)
        draw.ClearSelection2(True)
        _telemetry.info(f"{label}: {name} drawn black")
    rebuild_drawing(adapter, label=f"{label} reference segments")


def _view_scale(view: Any) -> float:
    numerator, denominator = (
        float(value) for value in _early_bound(view, "IView").ScaleRatio
    )
    return numerator / denominator


def _presentation(name: str) -> dict[str, Any]:
    spec = _DIMENSION_SPECS[name]
    feature = _DIMENSION_OWNER[name]
    return {
        "label": f"{name}@{feature}",
        "units": supplier_spec.SUPPLIER_DRAWING_UNITS,
        "precision": supplier_spec.SUPPLIER_DRAWING_PRECISION[spec["field"]],
        "expected_mm": float(spec["expected_mm"]),
        "presentation": spec["presentation"],
        "callout": spec["callout"],
        "configuration": CONFIGURATION,
    }


def _place_front_diameter_texts(
    adapter: Any,
    displays: Mapping[str, Any],
    *,
    centre: tuple[float, float],
    od_radius_m: float,
) -> None:
    """Style each diameter with a single near-side arrow and clear the OD rim."""
    for name, display in displays.items():
        set_near_side_diameter(display.GetAnnotation(), f"{supplier_spec.SKU} {name}")
        _early_bound(display, "IDisplayDimension").LeaderVisibility = _LEADER_LINE_NONE
    rebuild_drawing(adapter, label=f"{supplier_spec.SKU} front diameter styles")

    reach = od_radius_m + _ARROW_REACH_M + ARROW_TEXT_CLEARANCE_M + PLACE_SETTLE_M
    cx, cy = centre
    for name, display in displays.items():
        reader = _Reader(adapter)
        record = _dump_annotation(reader, display.GetAnnotation())
        errors = reader.take_errors()
        pos = tuple(float(v) for v in (record or {}).get("pos") or ())
        text = display_box(
            {"texts": ((record or {}).get("display") or {}).get("texts") or ()}
        )
        if errors or record is None or len(pos) != 3 or text is None:
            raise RuntimeError(
                f"{supplier_spec.SKU} {name}: unreadable native diameter text {errors!r}"
            )
        side = int(_DIMENSION_SPECS[name]["side"])
        dx = cx + side * reach - (text.xmin if side > 0 else text.xmax)
        dy = cy - (text.ymin + text.ymax) / 2.0
        annotation = _early_bound(display.GetAnnotation(), "IAnnotation")
        if not annotation.SetPosition2(pos[0] + dx, pos[1] + dy, 0.0):
            raise RuntimeError(
                f"{supplier_spec.SKU} {name}: diameter text placement was rejected"
            )
    rebuild_drawing(adapter, label=f"{supplier_spec.SKU} front diameter texts")


def annotate_pivot_spring(
    adapter: Any, views: Mapping[str, Any]
) -> Callable[[], None]:
    """Import and format the four as-supplied reference dimensions on Front and Top."""
    bindings = {orientation: _binding(adapter, view) for orientation, view in views.items()}
    front = _early_bound(views["*Front"], "IView")
    top = _early_bound(views["*Top"], "IView")

    front_centre = model_point_in_view(
        adapter, front, (0.0, 0.0, 0.0), label=f"{supplier_spec.SKU} front centre"
    )
    front_od_r = (supplier_spec.OD / 2000.0) * _view_scale(front)
    front_keep = {
        name: (
            front_centre[0]
            + int(_DIMENSION_SPECS[name]["side"]) * (front_od_r + _DIAMETER_IMPORT_M),
            front_centre[1],
        )
        for name in VIEW_DIMENSIONS["*Front"]
    }
    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=front_keep,
        view_label=f"{supplier_spec.SKU} front",
        dimensions_by_feature=supplier_spec.SUPPLIER_REFERENCE_DIMENSIONS,
    )
    front_displays: dict[str, Any] = {}
    for annotation in front_annotations:
        name = dimension_name(adapter, annotation)
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        supplier_reference_dimension(adapter, display, **_presentation(name))
        front_displays[name] = display
    _place_front_diameter_texts(
        adapter, front_displays, centre=front_centre, od_radius_m=front_od_r
    )
    _blacken_reference_segments(adapter, front, "*Front")

    top_base = model_point_in_view(
        adapter, top, (0.0, 0.0, 0.0), label=f"{supplier_spec.SKU} top base"
    )
    top_crest = model_point_in_view(
        adapter,
        top,
        (0.0, 0.0, supplier_spec.FREE_HEIGHT / 1000.0),
        label=f"{supplier_spec.SKU} top crest",
    )
    top_od_r = (supplier_spec.OD / 2000.0) * _view_scale(top)
    top_mid_y = (top_base[1] + top_crest[1]) / 2.0
    top_keep = {
        name: (
            top_base[0]
            + int(_DIMENSION_SPECS[name]["side"]) * (top_od_r + _HEIGHT_STATION_M),
            top_mid_y,
        )
        for name in VIEW_DIMENSIONS["*Top"]
    }
    top_annotations = curate_view_dimensions(
        adapter,
        top,
        keep=top_keep,
        view_label=f"{supplier_spec.SKU} top",
        dimensions_by_feature=supplier_spec.SUPPLIER_REFERENCE_DIMENSIONS,
    )
    for annotation in top_annotations:
        name = dimension_name(adapter, annotation)
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        supplier_reference_dimension(adapter, display, **_presentation(name))
    _blacken_reference_segments(adapter, top, "*Top")

    def settled() -> None:
        """Reacquire live views and annotations after the final rebuild and verify them."""
        actual = list(iter_views(adapter))
        by_name = {str(view_name(adapter, view)): view for view in actual}
        if len(by_name) != len(actual):
            raise RuntimeError(f"{supplier_spec.SKU}: duplicate settled drawing view names")
        found: set[str] = set()
        for orientation, (native_name, source, configuration) in bindings.items():
            if native_name not in by_name:
                raise RuntimeError(
                    f"{supplier_spec.SKU} {orientation}: settled view {native_name!r} missing"
                )
            final_view = _early_bound(by_name[native_name], "IView")
            if (
                _binding(adapter, final_view) != (native_name, source, configuration)
                or str(final_view.GetOrientationName()) != orientation
                or configuration != CONFIGURATION
            ):
                raise RuntimeError(
                    f"{supplier_spec.SKU} {orientation}: settled view changed "
                    "source/configuration/orientation"
                )
            expected_names = set(VIEW_DIMENSIONS.get(orientation, ()))
            if int(final_view.GetDisplayDimensionCount()) != len(expected_names):
                raise RuntimeError(
                    f"{supplier_spec.SKU} {orientation}: final dimension count changed"
                )
            if not expected_names:
                continue
            present: set[str] = set()
            for raw_annotation in final_view.GetAnnotations() or ():
                annotation = _early_bound(raw_annotation, "IAnnotation")
                if int(annotation.GetType()) != 4:  # swDisplayDimension
                    continue
                final_display = _early_bound(
                    annotation.GetSpecificAnnotation(), "IDisplayDimension"
                )
                raw_dim = final_display.GetDimension2(0)
                if raw_dim is None:
                    raise RuntimeError(
                        f"{supplier_spec.SKU} {orientation}: settled annotation has no dimension"
                    )
                native = _early_bound(raw_dim, "IDimension")
                name = str(native.Name)
                if name not in expected_names or name in present:
                    raise RuntimeError(
                        f"{supplier_spec.SKU} {orientation}: unexpected dimension {name!r}"
                    )
                owner = _DIMENSION_OWNER[name]
                # Proves drawing-view ownership (IsSame(Owner, view) == 1) and
                # model Parameter vs source_feature IDimension identity
                # (IsSame(source_dimension, feature_dim) == 1) with exact
                # FullName match. Cross-context IsSame(native, source_dimension)
                # returns swObjectNotSupported (2) on SolidWorks 2026; mapped
                # sketch-entity correspondence (_assert_source) requires the
                # read-only source part's active configuration to match the
                # view configuration, whereas build_purchased_fastener_drawing
                # leaves the read-only source on Default.
                _assert_dimension_source(
                    adapter, final_view, final_display, name=name, feature=owner
                )
                values = tuple(
                    native.GetSystemValue3(_SW_SPECIFY_CONFIG, CONFIGURATION) or ()
                )
                expected_mm = float(_DIMENSION_SPECS[name]["expected_mm"])
                if len(values) != 1 or not math.isclose(
                    float(values[0]) * 1000.0, expected_mm, rel_tol=0.0, abs_tol=1e-5
                ):
                    raise RuntimeError(
                        f"{supplier_spec.SKU} {name}: source value {values!r} != {expected_mm}"
                    )
                if int(_early_bound(native.Tolerance, "IDimensionTolerance").Type) != _SW_TOL_NONE:
                    raise RuntimeError(
                        f"{supplier_spec.SKU} {name}: supplier REF gained a tolerance"
                    )
                if (
                    orientation == "*Front"
                    and int(final_display.LeaderVisibility) != _LEADER_LINE_NONE
                ):
                    raise RuntimeError(
                        f"{supplier_spec.SKU} {name}: diametral leader line is showing"
                    )
                assert_supplier_reference_dimension(
                    adapter, final_display, **_presentation(name)
                )
                present.add(name)
                found.add(name)
            if present != expected_names:
                raise RuntimeError(
                    f"{supplier_spec.SKU} {orientation}: missing dimensions "
                    f"{sorted(expected_names - present)}"
                )
        if found != set(_DIMENSION_SPECS):
            raise RuntimeError(
                f"{supplier_spec.SKU}: settled inventory mismatch {sorted(found)}"
            )

    return settled


def build(adapter: Any) -> dict[str, str]:
    settled_checks: list[Callable[[], None]] = []

    def add_dimensions(target: Any, views: dict[str, Any]) -> None:
        settled_checks.append(annotate_pivot_spring(target, views))

    return build_purchased_fastener_drawing(
        adapter,
        SPEC,
        item=ITEM,
        configuration=CONFIGURATION,
        supplier_dimensions=add_dimensions,
        supplier_margins=SUPPLIER_MARGINS,
        settled_checks=settled_checks,
        unit=part_drawing_unit(SPEC.artifact_stem),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[SPEC.artifact_stem])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

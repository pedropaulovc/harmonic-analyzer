r"""Purchased MHA-PD-VN-63 transgear pivot spring: McMaster 9715K43.

A single-axis curved disc spring for a 0.190 shaft
(``pd_vn_transgear_pivot_spring_spec``); on the MHA-PD-VN-57 pivot screw's
shoulder, between its head and the MHA-PD-18 arm's spot-face floor, it preloads
the arm onto the MHA-PD-20 spacer.  The stock recipe
``diagnostics/diag_build_9715K43.py`` models the true cylindrically curved disc
spring from catalogue dimensions; no vendor model was fetched, so its standalone
run is catalog-only.

Frame: the recipe is built about +Y (bowing along recipe Z) and turned by
Rx(+90 deg) so its axis is +Z and its cylindrical bow runs along part Y: the
two outer-rim contact points sit on z = 0 (the Front Plane) at y = +/-OD/2 and
the crest sits at z = MODEL_HEIGHT (the installed height in ``Default``) along
y = 0.  The axis is published as ``ScrewAxis`` (Top ∩ Right), the stock-part
mate contract.  Child configuration ``AS SUPPLIED STOCK`` holds the same curved
disc spring at ``FREE_HEIGHT`` for the purchased-part drawing.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_vn_transgear_pivot_spring.py
"""

from __future__ import annotations

import math
import sys

from solidworks_mcp.adapters.com_variant import null_variant

from _check import check
from _com import _early_bound, _read_member
from _drawing_marks import clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_precision import _named_dimension
from _fastener_catalog import fastener
from _feature_tree import name_last_feature
from _part_checks import volume_check
from _part_save import save_part_and_images
from _rebuild import (
    active_configuration_name,
    assert_saved_configurations_regenerate,
    stale_configurations,
    whats_wrong,
)
from _session import run_build
from _simplified_bom import USER_SPECIFIED, child_bom_identity
from _sketch import (
    SketchDims,
    _record_origin_anchor,
    add_line_chain,
    anchor_point_to_origin,
    blank_reference_sketches,
    dimension_between,
    ensure_fully_defined,
)
from _sketch_circle import define_circle
from _stock_fastener import RigidTransform, StockComponent, build_stock_fastener
from diagnostics.diag_build_9715K43 import (
    ARCH_PROFILE_FEATURE,
    build_9715K43,
)
from diagnostics.diag_mcmaster_lib import no_sketch_inference
from pd_vn_transgear_pivot_spring_spec import (
    FREE_HEIGHT,
    ID,
    MODEL_HEIGHT,
    OD,
    SKU,
    SUPPLIER_REFERENCE_DIMENSIONS,
    SUPPLIER_STOCK_CONFIGURATION,
    THICKNESS,
    arch_geometry,
    spring_volume,
)

PART_NAME = "pd-vn-transgear-pivot-spring"
SPEC = fastener(PART_NAME)
MATERIAL = SPEC.material

# Rx(+90 deg) takes the recipe's +Y axis to +Z and its Z bow to -Y; the two
# outer-rim contact points (recipe y = 0) stay on z = 0.
TRANSFORM = RigidTransform(rotation_radians=(math.pi / 2.0, 0.0, 0.0))

_SW_SET_VALUE_THIS_CONFIG = 1  # swSetValueInConfiguration_e.swSetValue_InThisConfiguration
_SW_SPECIFY_CONFIG = 3  # swInConfigurationOpts_e.swSpecifyConfiguration
_SW_REPLACE_VALUE = 2  # swCustomPropertyAddOption_e.swCustomPropertyReplaceValue
_SW_SAVE_SILENT = 1  # swSaveAsOptions_e.swSaveAsOptions_Silent


def _close_part(adapter) -> None:
    adapter.swApp.CloseDoc(
        str(_early_bound(adapter.currentModel, "IModelDoc2").GetTitle())
    )
    adapter.currentModel = None


def _configuration(model, name: str):
    raw = model.GetConfigurationByName(name)
    if raw is None:
        raise RuntimeError(f"configuration {name!r} not found")
    return _early_bound(raw, "IConfiguration")


def _bom_identity(configuration):
    return (
        int(configuration.BOMPartNoSource),
        str(configuration.AlternateName or ""),
        bool(configuration.UseAlternateNameInBOM),
        str(configuration.Description or ""),
        bool(configuration.UseDescriptionInBOM),
    )


def _property_manager(model, configuration: str):
    extension = _read_member(model, "Extension")
    manager = (
        extension.CustomPropertyManager(configuration)
        if extension is not None
        else None
    )
    if manager is None:
        raise RuntimeError(f"CustomPropertyManager unavailable for {configuration!r}")
    return _early_bound(manager, "ICustomPropertyManager")


def _configuration_properties(model, name: str) -> dict[str, tuple[int, str]]:
    manager = _property_manager(model, name)
    properties: dict[str, tuple[int, str]] = {}
    for field in manager.GetNames() or ():
        field = str(field)
        result = manager.Get6(field, False)
        properties[field] = (int(manager.GetType2(field)), str(result[1] or ""))
    return properties


def _copy_bom_identity(model, parent: str, child: str) -> None:
    parent_cfg = _configuration(model, parent)
    grandparent = parent_cfg.GetParent()
    expected = child_bom_identity(
        _bom_identity(parent_cfg),
        parent,
        None
        if grandparent is None
        else str(_early_bound(grandparent, "IConfiguration").Name),
    )
    target = _configuration(model, child)
    target.BOMPartNoSource = expected[0]
    if expected[0] == USER_SPECIFIED:
        target.AlternateName = expected[1]
    target.UseAlternateNameInBOM = expected[2]
    target.Description = expected[3]
    target.UseDescriptionInBOM = expected[4]
    applied = _bom_identity(target)
    if applied != expected:
        raise RuntimeError(
            f"{child}: BOM identity did not persist: {applied!r} != {expected!r}"
        )
    properties = _configuration_properties(model, parent)
    if properties:
        manager = _property_manager(model, child)
        for field, (kind, value) in properties.items():
            manager.Add3(field, kind, value, _SW_REPLACE_VALUE)
    copied = _configuration_properties(model, child)
    missing = {
        field: value
        for field, value in properties.items()
        if copied.get(field) != value
    }
    if missing:
        raise RuntimeError(
            f"{child}: configuration properties did not copy from {parent}: {missing!r}"
        )


def persist_configurations_in_place(adapter, part_name: str) -> None:
    """Finalize every configuration on the reopened part and save in place."""
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    active = active_configuration_name(adapter, model)
    names = [str(name) for name in (model.GetConfigurationNames() or ())]
    if active not in names:
        raise RuntimeError(f"{part_name}: active configuration {active!r} not in {names}")
    for name in [n for n in names if n != active] + [active]:
        _activate_configuration(adapter, model, name)
        if not bool(model.ForceRebuild3(False)):
            raise RuntimeError(f"{part_name}: {name}: ForceRebuild3 returned False")
        faults = [
            f"{feat} ({code})"
            for feat, code, warning in whats_wrong(adapter, model)
            if not warning
        ]
        if faults:
            raise RuntimeError(f"{part_name}: {name}: rebuilt with faults {faults}")
        cfg = _configuration(model, name)
        cfg.AddRebuildSaveMark = True
        if not bool(cfg.AddRebuildSaveMark):
            raise RuntimeError(f"{part_name}: {name}: rebuild-save mark did not set")
    stale = stale_configurations(model, names)
    if stale:
        raise RuntimeError(f"{part_name}: configurations {stale} are stale at final save")
    result = model.Save3(_SW_SAVE_SILENT, 0, 0)
    if isinstance(result, (list, tuple)):
        ok, errors, warnings = bool(result[0]), int(result[1] or 0), int(result[2] or 0)
    else:
        ok, errors, warnings = bool(result), 0, 0
    if not ok or errors:
        raise RuntimeError(
            f"{part_name}: Save3 failed: ok={ok}, errors={errors}, warnings={warnings}"
        )


def _mark_construction_segments(adapter, feature: str, expected_count: int) -> None:
    sketch = _early_bound(adapter.currentModel.GetActiveSketch2(), "ISketch")
    segments = tuple(
        _early_bound(raw, "ISketchSegment") for raw in (sketch.GetSketchSegments() or ())
    )
    if len(segments) != expected_count:
        raise RuntimeError(
            f"{feature}: expected {expected_count} reference segments, found {len(segments)}"
        )
    for segment in segments:
        segment.ConstructionGeometry = True
        if not segment.ConstructionGeometry:
            raise RuntimeError(f"{feature}: reference segment must be construction geometry")


def _add_transformed_supplier_references(adapter) -> None:
    """Author hidden reference sketches aligned with the as-supplied solid edges.

    ``SupplierPlanRef`` on the Front plane carries ID and OD circles;
    ``SupplierHeightRef`` on the Top plane carries the as-supplied free height
    (origin contact tip at z = 0 to the flat crest edge at z = FREE_HEIGHT) and
    the right-hand vertical thickness edge at x = +OD/2.
    """
    clear_dimensions_for_drawing(adapter)

    # 1. Plan circles on Front plane (true size in *Front view).
    check("create SupplierPlanRef sketch", adapter.create_sketch("Front"))
    plan_dims = SketchDims()
    with no_sketch_inference(adapter):
        define_circle(
            adapter, 0.0, 0.0, ID / 2.0, "supplier spring ID", dims=plan_dims,
            names=(None, None, "SupplierID"),
        )
        define_circle(
            adapter, 0.0, 0.0, OD / 2.0, "supplier spring OD", dims=plan_dims,
            names=(None, None, "SupplierOD"),
        )
    _mark_construction_segments(adapter, "SupplierPlanRef", 2)
    ensure_fully_defined(adapter, "SupplierPlanRef")
    check("exit SupplierPlanRef sketch", adapter.exit_sketch())
    name_last_feature(adapter, "SupplierPlanRef")
    plan_dims.apply(adapter, "SupplierPlanRef")

    # 2. Free-height and thickness edges on Top plane (true size in *Top view;
    #    Top-plane sketch +X = model +X and sketch +Y = model -Z).
    check("create SupplierHeightRef sketch", adapter.create_sketch("Top"))
    height_dims = SketchDims()
    with no_sketch_inference(adapter):
        base_pt = adapter.currentSketchManager.CreatePoint(0.0, 0.0, 0.0)
        if base_pt is None:
            raise RuntimeError("SupplierHeightRef: cannot create contact-tip point")
        base_ref = adapter._register_sketch_entity("Point", base_pt)
        check(
            "coincident contact tip to origin",
            adapter.add_sketch_constraint(base_ref, "origin", "coincident"),
        )
        # Top crest flat edge at z = FREE_HEIGHT (sketch y = -FREE_HEIGHT), left side.
        crest_line, = add_line_chain(
            adapter,
            [(-OD / 2.0, -FREE_HEIGHT), (-ID / 2.0, -FREE_HEIGHT)],
            close=False,
        )
        check(
            "horizontal crest edge",
            adapter.add_sketch_constraint(crest_line, None, "horizontal"),
        )
        dimension_between(
            adapter,
            f"{crest_line}.start",
            "origin",
            "horizontal_distance",
            OD / 2.0,
            "crest outer X",
        )
        height_dims.record(None)
        dimension_between(
            adapter,
            f"{crest_line}.end",
            "origin",
            "horizontal_distance",
            ID / 2.0,
            "crest inner X",
        )
        height_dims.record(None)
        dimension_between(
            adapter,
            base_ref,
            f"{crest_line}.start",
            "vertical_distance",
            FREE_HEIGHT,
            "as-supplied free height",
        )
        height_dims.record("SupplierFreeHeight")

        # Right-hand vertical thickness edge at x = +OD/2, z = FREE_HEIGHT - t .. FREE_HEIGHT.
        thick_top_y = -(FREE_HEIGHT - THICKNESS)
        thick_line, = add_line_chain(
            adapter,
            [(OD / 2.0, thick_top_y), (OD / 2.0, -FREE_HEIGHT)],
            close=False,
        )
        check(
            "vertical thickness edge",
            adapter.add_sketch_constraint(thick_line, None, "vertical"),
        )
        anchor_point_to_origin(
            adapter, f"{thick_line}.start", OD / 2.0, thick_top_y, "thickness edge start"
        )
        _record_origin_anchor(height_dims, OD / 2.0, thick_top_y, None, None, None, None)
        check(
            "dimension strip thickness",
            adapter.add_sketch_dimension(thick_line, None, "linear", THICKNESS),
        )
        height_dims.record("SupplierThickness")

    _mark_construction_segments(adapter, "SupplierHeightRef", 2)
    ensure_fully_defined(adapter, "SupplierHeightRef")
    check("exit SupplierHeightRef sketch", adapter.exit_sketch())
    name_last_feature(adapter, "SupplierHeightRef")
    height_dims.apply(adapter, "SupplierHeightRef")

    for feature, names in SUPPLIER_REFERENCE_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature, set(names))
    blank_reference_sketches(adapter, tuple(SUPPLIER_REFERENCE_DIMENSIONS))


def _activate_configuration(adapter, model, name: str) -> None:
    if (
        active_configuration_name(adapter, model) != name
        and model.ShowConfiguration2(name) is not True
    ):
        raise RuntimeError(f"cannot activate configuration {name!r}")
    if active_configuration_name(adapter, model) != name:
        raise RuntimeError(f"configuration {name!r} did not become active")


def _assert_spring_z_span(adapter, expected_height_mm: float, *, label: str) -> None:
    part = _early_bound(adapter.currentModel, "IPartDoc")
    bodies = tuple(part.GetBodies2(0, False) or ())
    if len(bodies) != 1:
        raise RuntimeError(f"{label}: expected 1 solid body, found {len(bodies)}")
    body = _early_bound(bodies[0], "IBody2")
    low = body.GetExtremePoint(0.0, 0.0, -1.0)
    high = body.GetExtremePoint(0.0, 0.0, 1.0)
    if not low[0] or not high[0]:
        raise RuntimeError(f"{label}: cannot read extreme Z points")
    z_min_mm = float(low[3]) * 1000.0
    z_max_mm = float(high[3]) * 1000.0
    if not math.isclose(z_min_mm, 0.0, abs_tol=1e-4) or not math.isclose(
        z_max_mm, expected_height_mm, abs_tol=1e-4
    ):
        raise RuntimeError(
            f"{label}: Z span [{z_min_mm:.5f}, {z_max_mm:.5f}] mm != "
            f"[0.0, {expected_height_mm:.5f}] mm"
        )


def _add_stock_configuration(adapter) -> str:
    """Create the as-supplied free-state configuration at FREE_HEIGHT."""
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    installed = active_configuration_name(adapter, model)
    if model.GetConfigurationByName(SUPPLIER_STOCK_CONFIGURATION) is not None:
        raise RuntimeError("as-supplied stock configuration already exists")

    installed_r_i, installed_r_o, installed_cy = arch_geometry(MODEL_HEIGHT)
    free_r_i, free_r_o, free_cy = arch_geometry(FREE_HEIGHT)
    targets = (
        ("ArchInnerRadius", installed_r_i, free_r_i),
        ("ArchOuterRadius", installed_r_o, free_r_o),
        ("ArchCenterOffset", abs(installed_cy), abs(free_cy)),
    )

    manager = _early_bound(model.ConfigurationManager, "IConfigurationManager")
    created = manager.AddConfiguration2(
        SUPPLIER_STOCK_CONFIGURATION,
        "As-supplied free state at catalogue FREE_HEIGHT",
        "",
        0,
        installed,
        "",
        False,
    )
    if created is None:
        raise RuntimeError("cannot create as-supplied stock configuration")
    try:
        parent = _early_bound(created, "IConfiguration").GetParent()
        if parent is None or str(_early_bound(parent, "IConfiguration").Name) != installed:
            raise RuntimeError("as-supplied stock configuration is not derived from installed")
        _activate_configuration(adapter, model, SUPPLIER_STOCK_CONFIGURATION)
        for dim_name, _installed_mm, free_mm in targets:
            _, dimension = _named_dimension(adapter, ARCH_PROFILE_FEATURE, dim_name)
            status = dimension.SetSystemValue3(
                free_mm / 1000.0, _SW_SET_VALUE_THIS_CONFIG, null_variant()
            )
            if int(status) != 0:
                raise RuntimeError(
                    f"{dim_name}@{ARCH_PROFILE_FEATURE}: free-state value rejected ({status})"
                )
        if not model.ForceRebuild3(False):
            raise RuntimeError("as-supplied stock configuration did not rebuild")
        _copy_bom_identity(model, installed, SUPPLIER_STOCK_CONFIGURATION)
        # Prove free-state values took effect and installed values stayed intact.
        for dim_name, installed_mm, free_mm in targets:
            _, dimension = _named_dimension(adapter, ARCH_PROFILE_FEATURE, dim_name)
            free_vals = tuple(
                dimension.GetSystemValue3(_SW_SPECIFY_CONFIG, SUPPLIER_STOCK_CONFIGURATION)
                or ()
            )
            inst_vals = tuple(
                dimension.GetSystemValue3(_SW_SPECIFY_CONFIG, installed) or ()
            )
            if (
                len(free_vals) != 1
                or len(inst_vals) != 1
                or not math.isclose(float(free_vals[0]) * 1000.0, free_mm, abs_tol=1e-5)
                or not math.isclose(float(inst_vals[0]) * 1000.0, installed_mm, abs_tol=1e-5)
            ):
                raise RuntimeError(
                    f"{dim_name}: configured values mismatch "
                    f"(free={free_vals!r}, installed={inst_vals!r})"
                )
        _assert_spring_z_span(adapter, FREE_HEIGHT, label="as-supplied curved disc spring")
        free_vol = spring_volume(FREE_HEIGHT)
        volume_check(adapter, "as-supplied curved disc spring", free_vol, 0.005 * free_vol)
    except BaseException as primary:
        try:
            _activate_configuration(adapter, model, installed)
        except Exception as restore:
            primary.add_note(f"restoring installed configuration also failed: {restore!r}")
        raise

    _activate_configuration(adapter, model, installed)
    if not model.ForceRebuild3(False):
        raise RuntimeError("installed configuration did not rebuild after stock authoring")
    _assert_spring_z_span(adapter, MODEL_HEIGHT, label="installed curved disc spring")
    return installed


def _save_supplier_reference_part(adapter, part_name: str) -> dict[str, str]:
    _add_transformed_supplier_references(adapter)
    _assert_spring_z_span(adapter, MODEL_HEIGHT, label="installed curved disc spring")
    artefacts = save_part_and_images(adapter, part_name)
    _close_part(adapter)
    check(
        f"reopen saved {part_name} to add stock configuration",
        adapter.open_model(artefacts["part"]),
    )
    _add_stock_configuration(adapter)
    persist_configurations_in_place(adapter, part_name)
    _close_part(adapter)
    check("reopen pivot spring", adapter.open_model(artefacts["part"]))
    assert_saved_configurations_regenerate(adapter, part_name)
    return artefacts


def build(adapter) -> dict[str, str]:
    return build_stock_fastener(
        adapter,
        part_name=PART_NAME,
        components=(
            StockComponent(sku=SKU, author=build_9715K43, transform=TRANSFORM),
        ),
        material=MATERIAL,
        screw_axis_planes=("Top Plane", "Right Plane"),
        save_unthreaded_part=_save_supplier_reference_part,
    )


if __name__ == "__main__":
    sys.exit(run_build(build))

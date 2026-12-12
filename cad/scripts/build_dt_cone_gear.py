r"""Build the cutter-native configured cone gear family, T012 through T120.

``dt_cone_gear_spec.stock_form_profile`` defines the tooth geometry. Each
configuration owns its own finite literal equation-curve gap (8 curves
below-base, 6 above-base), through cut, and physical-tooth-count pattern, with
other configurations' tooth features suppressed. T006 is a separate part
(MHA-DT-37, ``build_dt_cone_tip_gear``).

The extruded blank and configured bores keep configuration-owned native
dimensions: a round reamed bore on T012..T024 (bonded) and a keyed hub bore on
T030..T120 (``cone_land_key``) cut over the round bore, which stays live in
every configuration while the keyed bore is suppressed on T012..T024. Gap
bisectors rotate by pi/N so tooth 0 and the keyway centreline remain on +X.
Inspection sketches carry pitch tooth thickness and functional root-envelope
limits.

Every configuration checks blank, single-cut, and full-pattern volumes against
the core Green-area property, plus saved body, face, pattern, rebuild,
root-envelope, and bore-web guards. All 19 configurations must qualify before
the native build starts.
"""

from __future__ import annotations

import math
import sys
from typing import Any

import _config
from _document_units import apply_package_model_units
from _part_properties import part_drawing_unit
from _single_limit_tolerance import set_single_limit
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_prefix import set_dimension_prefix
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import (
    _set_tolerance_precision,
    set_dimension_bilateral_tolerance,
)
from _simplified_part import (
    assert_simplified_configurations,
    derive_simplified_on_saved_part,
)
from _fit_deviations import deviations
from _grouped_bom_properties import apply_grouped_bom_properties
from _cone_gear_geometry import bore_area_mm2
from _cone_gear_native import (
    _as_construction,
    _author_blank_dia_reference,
    _author_gap_floor_reference,
    _author_tooth_thickness_reference,
    native_gap_segments,
)
from _cone_gear_readback import (
    BORE_CUT,
    KEYED_BORE_CUT,
    MARKING_CONFIGURATION,
    _BANDED_DIMENSIONS,
    _TOL_LIMIT,
    foreign_bore_features,
    _activate_configuration,
    _assert_gap_floor_limits,
    _configuration_topology,
    _expected_configuration_volume,
    _gap_floor_tolerance,
    assert_saved_configuration_topology,
)
from dt_cone_gear_notes import (
    BLANK_DIA_REFERENCE_SKETCH,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    REFERENCE_SKETCHES,
    drawing_notes,
    gear_data,
)
from dt_cone_gear_spec import (
    BLANK_DIA_BAND,
    BORE_SKETCH,
    FACE_WIDTH_BAND,
    CONFIGS,
    DEFAULT_TEETH,
    DIAMETRAL_PITCH,
    FACE_WIDTH,
    GAP_FLOOR_SKETCH,
    KEYED_BORE_SKETCH,
    KEYWAY_HALF_WIDTH_MM,
    MM_PER_IN,
    SIMPLIFIED_FEATURES_BY_CONFIGURATION,
    TOOTH_REFERENCE_SKETCH,
    TOOTH_THICKNESS_BAND,
    UNIT,
    WEB_MIN_TOL_TYPE,
    WEB_REFERENCE_ANGLE_DEG,
    WEB_REFERENCE_SKETCH,
    web_reference_mm,
    bore_dia_mm,
    configuration_number,
    floor_limits_mm,
    gap_floor_deviations_mm,
    floor_radius_min_mm,
    keyed,
    keyway_top_offset_mm,
    material_specification,
    material_title,
    stock_form_profile,
    tooth_features,
)
import cone_land_key
from _appearance import apply_material
from _check import check
from _com import _early_bound, _read_member
from _custom_properties import apply_custom_properties
from _dimensions import drive_dimension, name_dimensions
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _paths import OUT_PNG, OUT_SLDPRT
from _rebuild import (
    active_configuration_name,
    assert_saved_configurations_regenerate,
    force_rebuild,
)
from _session import run_build
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _gear import equation_curve
from _visibility import (
    assert_reference_geometry_hidden,
    assert_reference_geometry_hidden_in_every_configuration,
    blank_reference_geometry,
)

# Reuse only the equation-parser and unit helpers from involute_gear.

import _telemetry
from involute_gear import (
    pattern_count_dimension,
    read_dimension,
    set_global,
)

PART_NAME = "dt-cone-gear"
MATERIAL = "Brass"  # ch. 13 text: polished brass gear stock; cone set matches
# The three smallest family gears read "more yellow ... a harder metal" (ch.12
# p.21), a high-zinc yellow metal (Muntz/manganese bronze). That muntz_yellow
# tint is applied per component instance in build_dt_drive_train_assembly.py:
# a per-config part color loses to the brass material appearance and a body
# color bleeds across all 19 configs, whereas export_models comp_rgb reads
# IComponent2.GetMaterialPropertyValues2 per instance. See cad/config/materials.yaml.

# Exact-tracking mesh sets shaft pitch at Z_PITCH*cos(INCLINE_DEG); face width
# floors that pitch to four decimal places (dt_cone_gear_spec.FACE_WIDTH) so
# adjacent gears bear on each other.


_SET_IN_SPECIFIC_CONFIGURATIONS = 3  # swSetValueInConfiguration_e
_VISIBILITY_HIDDEN = 1  # swVisibilityState_e

def bore_dia_in(teeth: int) -> float:
    """Configured bore diameter in inches, matching the stepped-shaft seat."""
    return bore_dia_mm(teeth) / MM_PER_IN


def floor_dia_in(teeth: int) -> float:
    """Functional minimum root envelope diameter in inches (distinct from cutter root radius)."""
    return 2.0 * floor_radius_min_mm(teeth) / MM_PER_IN


@_telemetry.traced("part.cone_gear.t012_web_reference")
def _author_web_reference(adapter: Any) -> None:
    """Author RV-03's accepted T012 web natively (rule 20): a construction ray
    from the axis to the largest printed T012 bore, continued collinearly to
    the smallest printed root envelope along a T012 gap bisector. Its driving
    length prints ".0679 MIN" via set_single_limit. Saved hidden; only the
    T012 sheet imports it."""
    start, web, _band = web_reference_mm()
    angle = math.radians(WEB_REFERENCE_ANGLE_DEG)
    ux, uy = math.cos(angle), math.sin(angle)
    check("create_sketch web reference", adapter.create_sketch("Front"))
    # Direct-to-DB: creation-time inference would snap the ray to the
    # sketch's other references.
    set_sketch_direct_db(adapter, True)
    ray = check(
        "web reference ray",
        adapter.add_line(0.0, 0.0, start * ux, start * uy),
    )
    line = check(
        "web reference line",
        adapter.add_line(start * ux, start * uy, (start + web) * ux, (start + web) * uy),
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, ray)
    _as_construction(adapter, line)
    anchor_point_to_origin(adapter, f"{ray}.start", 0.0, 0.0, "web reference axis")
    anchor_point_to_origin(
        adapter, f"{ray}.end", start * ux, start * uy, "web reference bore point"
    )
    check(
        "web reference line starts on the bore point",
        adapter.add_sketch_constraint(f"{line}.start", f"{ray}.end", "coincident"),
    )
    check(
        "web reference line on the ray",
        adapter.add_sketch_constraint(line, ray, "collinear"),
    )
    dimension_between(
        adapter, f"{line}.start", f"{line}.end", "distance", web, "T012 web"
    )
    ensure_fully_defined(adapter, "web reference sketch")
    check("exit_sketch web reference", adapter.exit_sketch())
    name_last_feature(adapter, WEB_REFERENCE_SKETCH)
    name_dimensions(adapter, WEB_REFERENCE_SKETCH, ["WebBoreX", "WebBoreY", "WebMin"])


@_telemetry.traced("part.cone_gear.keyed_bore")
def _author_keyed_bore(adapter: Any) -> SketchDims:
    """Author the T030..T120 keyed bore (owner decision 2026-11-09, C1 keyed,
    PR #1992): an origin-centred arc (driving KeyedBoreDia linked to "BoreDia")
    with one +X hub keyway (cone_land_key).

    A construction centreline from the -X arc point through the origin to the
    keyway top midpoint centres the slot on +X and measures ANSI B17.1 KeywayT;
    the vertical top measures KeywayWidth. Both stay literal across all keyed
    configurations. Keyway clocking shares the +X centreline with tooth 0 at
    the title-block angle (error_budget.yaml cone_flat_clock).

    DOF: arc 5 + sides 8 + top 4 + centreline 4 = 21 = centre on origin 2 +
    four corner joins 8 + sides horizontal 2 + top vertical 1 + centreline
    horizontal 1 + start on arc 1 + start level with origin 1 + end at top
    midpoint 2 + KeyedBoreDia 1 + KeywayT 1 + KeywayWidth 1.
    """
    radius = bore_dia_mm(DEFAULT_TEETH) / 2.0
    half = KEYWAY_HALF_WIDTH_MM
    top_x = keyway_top_offset_mm(DEFAULT_TEETH)
    side_x = math.sqrt(radius * radius - half * half)
    keyed_bore = SketchDims()
    check("create_sketch keyed bore", adapter.create_sketch("Front"))
    # Direct-to-DB: the round bore's edge lies under this profile, and
    # creation-time inference would snap to it.
    set_sketch_direct_db(adapter, True)
    # CCW from the upper side's inner end round through -X to the lower's.
    arc = check(
        "keyed bore arc", adapter.add_arc(0.0, 0.0, side_x, half, side_x, -half)
    )
    lower = check(
        "keyway lower side", adapter.add_line(side_x, -half, top_x, -half)
    )
    top = check("keyway top", adapter.add_line(top_x, -half, top_x, half))
    upper = check("keyway upper side", adapter.add_line(top_x, half, side_x, half))
    clock_line = check(
        "keyway clock centreline",
        adapter.add_centerline(-radius, 0.0, top_x, 0.0),
    )
    set_sketch_direct_db(adapter, False)
    for label, first, second, relation in (
        ("keyed bore arc centre on origin", f"{arc}.center", "origin", "coincident"),
        ("keyway lower side joins arc", f"{lower}.start", f"{arc}.end", "coincident"),
        ("keyway lower corner", f"{top}.start", f"{lower}.end", "coincident"),
        ("keyway upper corner", f"{upper}.start", f"{top}.end", "coincident"),
        ("keyway upper side joins arc", f"{upper}.end", f"{arc}.start", "coincident"),
        ("keyway lower side horizontal", lower, None, "horizontal"),
        ("keyway upper side horizontal", upper, None, "horizontal"),
        ("keyway top vertical", top, None, "vertical"),
        ("keyway centreline horizontal", clock_line, None, "horizontal"),
        ("keyway centreline starts on the arc", f"{clock_line}.start", arc, "coincident"),
        (
            "keyway centreline on the bore axis",
            f"{clock_line}.start",
            "origin",
            "horizontal_points",
        ),
        ("keyway centreline ends mid-top", f"{clock_line}.end", top, "midpoint"),
    ):
        check(label, adapter.add_sketch_constraint(first, second, relation))
    check(
        "keyed bore diameter dim (driving)",
        adapter.add_sketch_dimension(arc, None, "diameter", 2.0 * radius),
    )
    keyed_bore.record("KeyedBoreDia", '"BoreDia"')
    dimension_between(
        adapter,
        f"{clock_line}.start",
        f"{clock_line}.end",
        "horizontal_distance",
        cone_land_key.KEYWAY_T_MM,
        "keyway T",
    )
    keyed_bore.record("KeywayT")
    dimension_between(
        adapter,
        f"{top}.start",
        f"{top}.end",
        "vertical_distance",
        cone_land_key.KEYWAY_WIDTH_MM,
        "keyway width",
    )
    keyed_bore.record("KeywayWidth")
    ensure_fully_defined(adapter, "keyed bore sketch")
    check("exit_sketch keyed bore", adapter.exit_sketch())
    return keyed_bore


def _set_gap_floor_limits(adapter: Any) -> None:
    """Store each configuration's printed LIMIT bounds on FloorDia.

    ``SetValues2`` with ``swSetValue_InSpecificConfigurations`` and a one-name
    BSTR array writes a configuration without activating it (verified on probe
    leaf 834-gapfloor-c301 after save/reopen and across all 19 configs).
    """
    import pythoncom
    from win32com.client import VARIANT

    tolerance = _gap_floor_tolerance(adapter)
    tolerance.Type = _TOL_LIMIT
    if int(tolerance.Type) != _TOL_LIMIT:
        raise RuntimeError("FloorDia: LIMIT tolerance type did not persist")
    for name, teeth in CONFIGS:
        lower, upper = gap_floor_deviations_mm(teeth)
        names = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, [name])
        accepted = tolerance.SetValues2(
            lower / 1000.0, upper / 1000.0, _SET_IN_SPECIFIC_CONFIGURATIONS, names
        )
        if not bool(accepted):
            raise RuntimeError(
                f"FloorDia@{name}: SetValues2 rejected the limits "
                f"{floor_limits_mm(teeth)} mm"
            )
    _telemetry.success(f"FloorDia: LIMIT set in {len(CONFIGS)} configurations")


def _set_keyway_t_limits(adapter: Any, places: int) -> None:
    """Set KeywayT as stacked LIMIT bounds (.4055 / .3995) from
    ``cone_land_key.KEYWAY_T_BAND`` (.4025 +/-.003, a plain inch step; T MAX is
    .001 shallower than RV-07's .4065, thickening T030's web; see #2519,
    PR #2557 and main R5 machinist reviews). Applies to all configurations."""
    lower, upper = deviations(cone_land_key.KEYWAY_T_BAND)
    display, dimension = _named_dimension(adapter, KEYED_BORE_SKETCH, "KeywayT")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = _TOL_LIMIT
    if not tolerance.SetValues(lower / 1000.0, upper / 1000.0):
        raise RuntimeError(f"KeywayT: SetValues rejected the limits {lower}/{upper} mm")
    if int(tolerance.Type) != _TOL_LIMIT:
        raise RuntimeError("KeywayT: LIMIT tolerance type did not persist")
    observed = (
        float(tolerance.GetMinValue()) * 1000.0,
        float(tolerance.GetMaxValue()) * 1000.0,
    )
    if any(abs(o - e) > 1e-6 for o, e in zip(observed, (lower, upper))):
        raise RuntimeError(
            f"KeywayT: limits read back {observed} mm, expected {(lower, upper)}"
        )
    _set_tolerance_precision(
        display,
        (lower, upper),
        display_unit=UNIT,
        label="KeywayT",
        places=places,
    )
    _telemetry.success(f"KeywayT: LIMIT {lower:+g}/{upper:+g} mm")


def _set_configuration_bands(adapter: Any) -> None:
    """Write per-configuration bilateral bands (``_BANDED_DIMENSIONS``: blank
    and tooth thickness; bores carry no band per fit audit 2026-11-23).

    Uses ``SetValues2`` with ``swSetValue_InSpecificConfigurations`` while T120
    is active. Readback is deferred to ``_assert_configuration_bands`` on the
    reopened part because the just-written tolerance object echoes the last
    write instead of the active configuration (part:dt_cone_gear at 039e557da).
    """
    import pythoncom
    from win32com.client import VARIANT

    for feature, name, band_for in _BANDED_DIMENSIONS:
        _display, dimension = _named_dimension(adapter, feature, name)
        tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
        for configuration, teeth in CONFIGS:
            band = band_for(teeth)
            lower, upper = deviations(band)
            names = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, [configuration])
            if not bool(tolerance.SetValues2(
                lower / 1000.0, upper / 1000.0, _SET_IN_SPECIFIC_CONFIGURATIONS, names
            )):
                raise RuntimeError(
                    f"{name}@{configuration}: SetValues2 rejected the band {band} mm"
                )
    _telemetry.success(
        f"BlankDia and ToothThickness bands set in {len(CONFIGS)} configurations"
    )


def _blank_reference_sketches(adapter: Any) -> None:
    """Hide the reference sketches so they stay out of part/assembly renders.
    Drawing front views unhide them to import dimensions (``_drawing_hidden_sketches``)."""
    part = _early_bound(adapter.currentModel, "IPartDoc")
    for sketch in REFERENCE_SKETCHES:
        blank_sketch(adapter, sketch)
        feature = part.FeatureByName(sketch)
        if feature is None:
            raise RuntimeError(f"{sketch}: sketch missing after BlankSketch")
        visible = int(_read_member(_early_bound(feature, "IFeature"), "Visible"))
        if visible != _VISIBILITY_HIDDEN:
            raise RuntimeError(
                f"{sketch}: still visible after BlankSketch (Visible={visible})"
            )


_SW_DISPLAY_ANNOTATIONS = 31  # swUserPreferenceToggle_e.swDisplayAnnotations
_SW_DETAILING_NO_OPTION = 0  # swUserPreferenceOption_e.swDetailingNoOptionSpecified


def _display_model_annotations(adapter: Any, shown: bool) -> None:
    """Show or hide the part's model annotations in every view, and prove it."""
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    extension = _early_bound(model.Extension, "IModelDocExtension")
    toggle = (_SW_DISPLAY_ANNOTATIONS, _SW_DETAILING_NO_OPTION)
    extension.SetUserPreferenceToggle(*toggle, shown)
    if bool(extension.GetUserPreferenceToggle(*toggle)) != shown:
        raise RuntimeError(f"cone-gear model annotations did not set displayed={shown}")


def _apply_configuration_properties(
    adapter: Any, configuration: str, properties: dict[str, str]
) -> None:
    """Write and verify configuration-specific title/data-block properties."""
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    extension = _read_member(model, "Extension")
    manager = adapter._attempt(
        lambda: extension.CustomPropertyManager(configuration), default=None
    )
    if manager is None:
        raise RuntimeError(
            f"CustomPropertyManager unavailable for configuration {configuration}"
        )
    manager = _early_bound(manager, "ICustomPropertyManager")
    for name, value in properties.items():
        text = str(value)
        adapter._attempt(
            lambda n=name, v=text: manager.Add3(n, 30, v, 2), default=None
        )
        observed = str(
            adapter._attempt(
                lambda n=name: model.GetCustomInfoValue(configuration, n), default=""
            )
        )
        if observed != text:
            raise RuntimeError(
                f"{configuration} property {name!r} readback "
                f"{observed!r} != {text!r}"
            )


def _restrict_to_configuration(adapter: Any, teeth: int) -> None:
    """Suppress a row's real sketch/cut/pattern in every other configuration."""
    from solidworks_mcp.adapters.com_variant import bstr_array

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    part = _early_bound(model, "IPartDoc")
    selected = f"T{teeth:03d}"
    others = [str(name) for name in model.GetConfigurationNames() if str(name) != selected]
    for name in reversed(tooth_features(teeth)):
        raw = part.FeatureByName(name)
        if raw is None:
            raise RuntimeError(f"{selected}: missing configured feature {name}")
        feature = _early_bound(raw, "IFeature")
        if not bool(feature.SetSuppression2(0, 3, bstr_array(others))):
            raise RuntimeError(f"{selected}: cannot suppress {name} in {others}")


def _suppress_in_active_configuration(
    part: Any, configuration: str, names: tuple[str, ...]
) -> None:
    """Suppress ``names`` (dependents first) in the active ``configuration``
    only, and read each state back."""
    from solidworks_mcp.adapters.com_variant import null_variant

    for name in names:
        raw = part.FeatureByName(name)
        if raw is None:
            raise RuntimeError(f"{configuration}: missing configured feature {name}")
        feature = _early_bound(raw, "IFeature")
        states = feature.IsSuppressed2(1, null_variant())
        if isinstance(states, (list, tuple)) and len(states) == 1 and states[0] is True:
            continue
        if feature.SetSuppression2(0, 1, null_variant()) is not True:
            raise RuntimeError(f"cannot suppress {name} in {configuration}")
        states = feature.IsSuppressed2(1, null_variant())
        if not isinstance(states, (list, tuple)) or len(states) != 1 or states[0] is not True:
            raise RuntimeError(f"{name}: suppression did not persist in {configuration}")


def _restrict_bores(adapter: Any) -> None:
    """Suppress the keyed bore (``foreign_bore_features``) in each round-bore
    configuration while every configuration still holds T120's Ø.375 bore
    (Ø.0615 configurations would fail the keyed sketch). The round bore stays
    live in every configuration as the round portion of the keyed bore."""
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    part = _early_bound(model, "IPartDoc")
    for configuration in [str(name) for name in model.GetConfigurationNames()]:
        foreign = foreign_bore_features(configuration)
        if not foreign:
            continue
        _activate_configuration(model, configuration)
        _suppress_in_active_configuration(part, configuration, foreign)
    _telemetry.success(
        "the keyed bore suppressed on T012-T024; the round bore live everywhere"
    )


def _suppress_rows_and_hide_references(adapter: Any, pattern_axis: str) -> None:
    """Activate each configuration, suppress foreign tooth rows and bores, and
    hide construction geometry.

    ``SetSuppression2`` targeting inactive configurations can return True yet
    leave cuts live (probe 3, 187ab61f2; crank-v4-10 ferrule finding), so each
    configuration suppresses foreign features while active (dependents first)
    and verifies state. Visibility is also per configuration (7e88be269), and
    ``IsSuppressed2(3, [name])`` returns None.
    """
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    part = _early_bound(model, "IPartDoc")
    for configuration in [str(name) for name in model.GetConfigurationNames()]:
        _activate_configuration(model, configuration)
        foreign = tuple(
            name
            for row, row_teeth in CONFIGS
            if row != configuration
            for name in reversed(tooth_features(row_teeth))
        )
        _suppress_in_active_configuration(
            part, configuration, (*foreign, *foreign_bore_features(configuration))
        )
        blank_reference_geometry(adapter, ((pattern_axis, "AXIS"),))
        _blank_reference_sketches(adapter)
    _telemetry.success(
        "foreign tooth rows and bores suppressed and construction geometry "
        "hidden with each configuration active"
    )


def require_complete_stock_family() -> None:
    """Refuse publication of any absent/unqualified configured native member."""
    refused = []
    for name, teeth in CONFIGS:
        try:
            stock_form_profile(teeth)
        except (ValueError, RuntimeError) as exc:
            refused.append(f"{name}: {exc}")
    if refused:
        raise RuntimeError("cutter-native cone family is unqualified: " + "; ".join(refused))


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CircularPatternParameters,
        CreateAxisParameters,
        CreateConfigurationParameters,
        ExtrusionParameters,
    )


    # Deferred equation bindings for non-tooth dimensions, applied once the
    # base model and rebuild exist. Tooth-gap curves stay literal.
    drive_jobs: list[tuple[str, str]] = []
    require_complete_stock_family()

    check("create_part", adapter.create_part())
    # #290: set inch calculation units before creating the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    # Seed T120 before creating globals so equations use IEquationMgr.Add3;
    # single-config models fall back to Add2, which loses per-config updates
    # on reopen. Remaining configurations are added after the base geometry.
    name, teeth = CONFIGS[-1]
    check(
        f"create_configuration {name}",
        adapter.create_configuration(
            CreateConfigurationParameters(
                name=name, comment=f"{teeth}-tooth cone gear"
            )
        ),
    )

    profile = stock_form_profile(DEFAULT_TEETH)
    set_global(adapter, "ToothCount", str(DEFAULT_TEETH), DEFAULT_TEETH)
    set_global(adapter, "DP", f"{DIAMETRAL_PITCH:.17g}", DIAMETRAL_PITCH)
    for global_name, value in (
        ("Ra", profile.blank_radius_mm / MM_PER_IN),
        ("ToothThickness", profile.pitch_tooth_thickness_mm / MM_PER_IN),
    ):
        set_global(adapter, global_name, f"{value:.17g}", value)

    # Extruded blank at tip radius Ra (must be an extrude, not a revolve: on
    # SW 2026 a dimension-driven cut through a revolved body fails to rebuild
    # when its diameter changes; see probe_bore11 vs probe_bore12).
    ra_default_mm = profile.blank_radius_mm
    blank = SketchDims()
    check("create_sketch blank", adapter.create_sketch("Front"))
    # Direct-to-DB skips inference; define_circle constrains centre to origin
    # and records BlankDia = 2 * "Ra".
    define_circle(
        adapter,
        0.0,
        0.0,
        ra_default_mm,
        "blank",
        dims=blank,
        names=(None, None, "BlankDia"),
        drives=(None, None, '2 * "Ra"'),
    )
    status = adapter.check_sketch_fully_defined()
    state = status.data.get("definition_state") if status.is_success else None
    if state != "fully_defined":
        raise RuntimeError(
            f"blank sketch is {state!r} -- centre-to-origin coincidence missing; "
            "a fix would break the Ra configuration link, aborting"
        )
    _telemetry.success("blank sketch fully defined (driving dim, no fix)")
    check("exit_sketch blank", adapter.exit_sketch())
    blank_sketch = name_last_feature(adapter, "BlankProfile")
    drive_jobs += blank.apply(adapter, blank_sketch)
    check(
        "extrude blank",
        adapter.create_extrusion(ExtrusionParameters(depth=FACE_WIDTH)),
    )
    name_last_feature(adapter, "Blank")
    # Name FaceWidth so it prints as a native model dimension
    # (drawing-simplicity-policy.md). Stays literal (shared across all configs).
    name_dimensions(adapter, "Blank", ["FaceWidth"])

    mass = adapter.get_mass_properties()
    if not mass.is_success:
        raise RuntimeError(f"blank mass properties failed: {mass.error}")
    com_z = float(mass.data.center_of_mass[2])
    if abs(com_z - FACE_WIDTH / 2.0) > 0.1:
        raise RuntimeError(
            f"blank centre of mass z = {com_z:.2f}, expected {FACE_WIDTH / 2.0:.2f}"
            " -- Front-plane extrusion direction flipped"
        )
    blank_volume = float(mass.data.volume)
    expected_blank = math.pi * ra_default_mm**2 * FACE_WIDTH
    if abs(blank_volume - expected_blank) > 0.02 * expected_blank:
        raise RuntimeError(
            f"blank volume {blank_volume:.1f} mm^3, expected {expected_blank:.1f}"
        )
    _telemetry.success(f"blank volume {blank_volume:.1f} mm^3 (com z {com_z:.2f})")

    # Probe whether Parameter().Value reports inches or mm so per-config
    # dimension assertions compare in the matching unit.
    od_dim = f"BlankDia@{blank_sketch}"
    before = read_dimension(adapter, od_dim)
    ra_in = ra_default_mm / MM_PER_IN
    if abs(before - 2.0 * ra_in) < 1e-6 * ra_in:
        dim_unit = 1.0  # Value reads in inches
    elif abs(before - 2.0 * ra_default_mm) < 1e-6 * ra_default_mm:
        dim_unit = 25.4  # Value reads in millimetres
    else:
        raise RuntimeError(
            f"{od_dim} reads {before!r}, matches neither {2 * ra_in:.6g} in "
            f"nor {2 * ra_default_mm:.6g} mm"
        )
    _telemetry.debug(f"{od_dim} reads {before:g} (unit factor {dim_unit:g})")

    # Configured round bore (owner decision 2026-11-09, C1 keyed, PR #1992):
    # live in every configuration, reamed/bonded on T012..T024, marked in T120.
    # Both bores must precede the circular pattern: cut after the pattern on
    # SW 2026, BoreDia cuts fail to solve in configs whose diameter differs
    # from the creation-time value (probe_bore5/6).
    bore_default_in = bore_dia_in(DEFAULT_TEETH)
    set_global(adapter, "BoreDia", f"{bore_default_in:g}", bore_default_in)
    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        0.0,
        bore_dia_mm(DEFAULT_TEETH) / 2.0,
        "round bore",
        dims=bore,
        names=(None, None, "BoreCutDia"),
        drives=(None, None, '"BoreDia"'),
    )
    ensure_fully_defined(adapter, "round bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    bore_sketch = name_last_feature(adapter, BORE_SKETCH)
    drive_jobs += bore.apply(adapter, bore_sketch)
    check(
        "cut bore",
        adapter.create_cut_extrude(ExtrusionParameters(depth=FACE_WIDTH + 2.0)),
    )
    name_last_feature(adapter, BORE_CUT)
    bore_dim = f"BoreCutDia@{bore_sketch}"
    bore_before = read_dimension(adapter, bore_dim)
    if not (
        abs(bore_before - bore_default_in) < 1e-6
        or abs(bore_before - bore_default_in * 25.4) < 1e-4
    ):
        raise RuntimeError(f"{bore_dim} reads {bore_before!r}, not the bore diameter")
    # Keyed bore cut over the round bore; _restrict_bores suppresses it on
    # T012..T024 while the round bore stays live everywhere.
    keyed_bore = _author_keyed_bore(adapter)
    keyed_sketch = name_last_feature(adapter, KEYED_BORE_SKETCH)
    drive_jobs += keyed_bore.apply(adapter, keyed_sketch)
    check(
        "cut keyed bore",
        adapter.create_cut_extrude(ExtrusionParameters(depth=FACE_WIDTH + 2.0)),
    )
    name_last_feature(adapter, KEYED_BORE_CUT)
    keyed_dia_dim = f"KeyedBoreDia@{keyed_sketch}"
    keyed_dia_before = read_dimension(adapter, keyed_dia_dim)
    if not (
        abs(keyed_dia_before - bore_default_in) < 1e-6
        or abs(keyed_dia_before - bore_default_in * 25.4) < 1e-4
    ):
        raise RuntimeError(f"{keyed_dia_dim} reads {keyed_dia_before!r}, not the bore diameter")
    mass = adapter.get_mass_properties()
    bored_volume = float(mass.data.volume)
    expected_bored = expected_blank - bore_area_mm2(DEFAULT_TEETH) * FACE_WIDTH
    if abs(bored_volume - expected_bored) > 0.02 * expected_bored:
        raise RuntimeError(
            f"bored blank volume {bored_volume:.1f} mm^3, expected {expected_bored:.1f}"
        )
    _telemetry.success(f"bored blank volume {bored_volume:.1f} mm^3")

    # Model-owned inspection dimensions from the installed cutter profile.
    tooth_reference = _author_tooth_thickness_reference(adapter)
    tooth_sketch = name_last_feature(adapter, TOOTH_REFERENCE_SKETCH)
    thickness_dim = f"ToothThickness@{tooth_sketch}"
    drive_jobs += tooth_reference.apply(adapter, tooth_sketch)

    # Functional MIN/MAX root envelope (separate from the cutter floor arc).
    floor_default_in = floor_dia_in(DEFAULT_TEETH)
    set_global(adapter, "FloorDia", f"{floor_default_in:.12g}", floor_default_in)
    floor_reference = _author_gap_floor_reference(adapter)
    floor_sketch = name_last_feature(adapter, GAP_FLOOR_SKETCH)
    floor_dim = f"FloorDia@{floor_sketch}"
    drive_jobs += floor_reference.apply(adapter, floor_sketch)
    _author_web_reference(adapter)
    blank_reference = _author_blank_dia_reference(adapter, ra_default_mm)
    drive_jobs += blank_reference.apply(adapter, BLANK_DIA_REFERENCE_SKETCH)

    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(adapter, "inspection sketches are neutral", expected_bored, 0.01 * expected_bored)

    apply_material(adapter, MATERIAL)

    # ------------------------------------------------------------------
    # Configuration and regeneration determinism: switch through every
    # configuration, asserting instance count, volume bounds and monotonic
    # growth, then return to the first and require its volume to reproduce.
    # ------------------------------------------------------------------
    for name, teeth in CONFIGS[:-1]:
        check(
            f"create_configuration {name}",
            adapter.create_configuration(
                CreateConfigurationParameters(
                    name=name, comment=f"{teeth}-tooth cone gear"
                )
            ),
        )
    _restrict_bores(adapter)
    check(
        "activate T120 after the bore restriction",
        adapter.set_active_configuration("T120"),
    )
    from solidworks_mcp.adapters.base import SetGlobalVariableParameters

    for name, teeth in CONFIGS:
        check(
            f"ToothCount = {teeth} in {name}",
            adapter.set_global_variable(
                SetGlobalVariableParameters(
                    name="ToothCount", expression=str(teeth), configuration=name
                )
            ),
        )
        check(
            f"BoreDia = {bore_dia_in(teeth):g} in {name}",
            adapter.set_global_variable(
                SetGlobalVariableParameters(
                    name="BoreDia",
                    expression=f"{bore_dia_in(teeth):g}",
                    configuration=name,
                )
            ),
        )
        profile = stock_form_profile(teeth)
        for global_name, number in (
            ("Ra", profile.blank_radius_mm / MM_PER_IN),
            ("ToothThickness", profile.pitch_tooth_thickness_mm / MM_PER_IN),
            ("FloorDia", floor_dia_in(teeth)),
        ):
            check(
                f"{global_name} in {name}",
                adapter.set_global_variable(
                    SetGlobalVariableParameters(
                        name=global_name, expression=f"{number:.17g}", configuration=name
                    )
                ),
            )
    _set_gap_floor_limits(adapter)

    pattern_axis = check(
        "create_axis Z (Top x Right)",
        adapter.create_axis(
            CreateAxisParameters(mode="two_planes", planes=["Top Plane", "Right Plane"])
        ),
    ).name
    count_dimensions: dict[int, str] = {}
    for configuration, teeth in CONFIGS:
        check(f"activate native row {configuration}", adapter.set_active_configuration(configuration))
        profile = stock_form_profile(teeth)
        bored = (math.pi * profile.blank_radius_mm**2 - bore_area_mm2(teeth)) * FACE_WIDTH
        volume_check(adapter, f"{configuration} bored blank", bored, 0.01 * bored)
        check(f"create {configuration} gap sketch", adapter.create_sketch("Front"))
        curves = [
            equation_curve(adapter, f"{configuration} {label}", x, y)
            for label, x, y in native_gap_segments(teeth)
        ]
        ensure_fully_defined(
            adapter, f"{configuration} finite gap", fix_entities=curves,
            allow_fix_escalation=True,
        )
        check(f"exit {configuration} gap sketch", adapter.exit_sketch())
        sketch_name, cut_name, pattern_name = tooth_features(teeth)
        name_last_feature(adapter, sketch_name)
        check(
            f"cut {configuration} finite gap",
            adapter.create_cut_extrude(ExtrusionParameters(depth=FACE_WIDTH + 1.0)),
        )
        name_last_feature(adapter, cut_name)
        single_cut = bored - profile.gap_area_mm2 * FACE_WIDTH
        removed = profile.gap_area_mm2 * FACE_WIDTH
        area_error = profile.gap_area_error_bound_mm2 * FACE_WIDTH
        volume_check(
            adapter, f"{configuration} single stock gap", single_cut,
            0.01 * removed - area_error,
        )
        adapter._zoom_to_fit(adapter.currentModel)
        candidates = [[0.0, 0.0, FACE_WIDTH / 2.0]]
        for degrees in (-45.0, -90.0, -135.0, 135.0, 45.0):
            angle = math.radians(degrees)
            candidates.append([
                profile.blank_radius_mm * math.cos(angle),
                profile.blank_radius_mm * math.sin(angle), FACE_WIDTH / 2.0,
            ])
        for point in candidates:
            result = adapter.circular_pattern_feature(CircularPatternParameters(
                axis_point=point, features=[cut_name], count=teeth, geometry_pattern=True,
            ))
            if result.is_success:
                break
        else:
            raise RuntimeError(f"{configuration}: no circular pattern axis selectable")
        name_last_feature(adapter, pattern_name)
        count_dimensions[teeth] = pattern_count_dimension(adapter, pattern_name, teeth)
        expected = _expected_configuration_volume(teeth)
        volume_check(
            adapter, f"{configuration} complete stock pattern", expected,
            teeth * (0.01 * removed - area_error),
        )
        _restrict_to_configuration(adapter, teeth)
    _suppress_rows_and_hide_references(adapter, pattern_axis)
    check("activate T120 for the save", adapter.set_active_configuration("T120"))

    # Establish the save path while T120 is active so later saves can call
    # IModelDoc2.Save3 directly (adapter.save_file passes AvoidRebuildOnSave,
    # which drops rebuilt inactive-config bodies). Reference geometry is
    # verified hidden here for T120 and across all configs after reopen.
    assert_reference_geometry_hidden(adapter, PART_NAME)
    OUT_SLDPRT.mkdir(parents=True, exist_ok=True)
    part_path = (OUT_SLDPRT / f"{PART_NAME}.SLDPRT").resolve()
    check(
        f"establish cone-gear part path -> {part_path}",
        adapter.save_file(str(part_path)),
    )

    png_dir = OUT_PNG / PART_NAME
    png_dir.mkdir(parents=True, exist_ok=True)
    artefacts: dict[str, str] = {}
    volumes: dict[str, float] = {}
    # Hide model annotations during PNG capture (7e88be269 showed the bore Ra
    # symbol in T006 renders), then restore them before saving.
    _display_model_annotations(adapter, False)
    for name, teeth in CONFIGS:
        activation = adapter.set_active_configuration(name)
        check(f"activate {name}", activation)
        if not bool(activation.data.get("rebuilt")):
            raise RuntimeError(
                f"{name}: configuration activation did not rebuild cleanly"
            )
        # Configuration switches regenerate lazily; force a full rebuild before
        # measuring (otherwise get_mass_properties can read a partially
        # re-patterned body, e.g. T006 reading 182.7 vs 108.3 mm^3).
        model = _early_bound(adapter.currentModel, "IModelDoc2")
        if not bool(model.ForceRebuild3(False)):
            raise RuntimeError(f"{name}: ForceRebuild3 reported failure")

        count = read_dimension(adapter, count_dimensions[teeth])
        if abs(count - teeth) > 1e-9:
            raise RuntimeError(
                f"{name}: pattern instance count reads {count:g}, expected {teeth}"
            )
        _telemetry.success(f"{name}: pattern count = {count:g}")

        volume, observation, issues = _configuration_topology(
            adapter,
            name,
            teeth,
            phase="pre-save",
            # The saved part's reopened audit reads the roots and bore webs.
            measure_roots=False,
        )
        if issues:
            raise RuntimeError(f"{observation}; issues={issues!r}")
        volumes[name] = volume
        profile = stock_form_profile(teeth)

        # Check OD via the equation-driven dimension (selection-free; point
        # picks on the patterned gear often grab gap-wall faces).
        od = read_dimension(adapter, od_dim)
        expected_od = 2.0 * profile.blank_radius_mm / MM_PER_IN * dim_unit
        if abs(od - expected_od) > 1e-4 * expected_od:
            raise RuntimeError(
                f"{name}: {od_dim} reads {od:g}, expected {expected_od:g}"
            )
        _telemetry.success(f"{name}: blank diameter dim = {od:g}")
        # The native inspection value is derived from the actual core profile.
        thickness = read_dimension(adapter, thickness_dim)
        expected_thickness = profile.pitch_tooth_thickness_mm / MM_PER_IN * dim_unit
        if abs(thickness - expected_thickness) > 1e-6 * expected_thickness:
            raise RuntimeError(
                f"{name}: {thickness_dim} reads {thickness:g}, expected "
                f"{expected_thickness:g} -- ToothThickness did not regenerate"
            )
        _telemetry.success(f"{name}: tooth thickness dim = {thickness:g}")
        # The gap-floor dimension: its nominal follows FloorDia and its LIMIT
        # band is this configuration's own.
        floor = read_dimension(adapter, floor_dim)
        expected_floor = floor_dia_in(teeth) * dim_unit
        if abs(floor - expected_floor) > 1e-6 * expected_floor:
            raise RuntimeError(
                f"{name}: {floor_dim} reads {floor:g}, expected "
                f"{expected_floor:g} -- FloorDia did not regenerate"
            )
        _assert_gap_floor_limits(adapter, name, teeth)
        # Either bore's diameter follows BoreDia (the keyway is literal).
        bore_check_dim = keyed_dia_dim if keyed(teeth) else bore_dim
        expected_bore = bore_dia_in(teeth)
        bore_value = read_dimension(adapter, bore_check_dim)
        expected_bore *= dim_unit
        if abs(bore_value - expected_bore) > 1e-6 * expected_bore:
            raise RuntimeError(
                f"{name}: {bore_check_dim} reads {bore_value:g}, expected "
                f"{expected_bore:g} -- the bore did not regenerate"
            )
        _telemetry.success(f"{name}: {bore_check_dim} = {bore_value:g}")

        img = (png_dir / f"{PART_NAME}_{name}_isometric.png").resolve()
        check(
            f"export_image {name}",
            adapter.export_image(
                {
                    "file_path": str(img),
                    "format_type": "png",
                    "width": 1600,
                    "height": 1000,
                    "view_orientation": "isometric",
                }
            ),
        )
        artefacts[f"iso_{name}"] = str(img)

    ordered = [volumes[name] for name, _ in CONFIGS]
    if not all(a < b for a, b in zip(ordered, ordered[1:], strict=False)):
        raise RuntimeError(f"volumes not monotonically increasing: {volumes}")
    _telemetry.success(f"volumes monotonic: {ordered}")


    # Determinism: revisit the first configuration after the full cycle.
    first_name, _ = CONFIGS[0]
    check(f"re-activate {first_name}", adapter.set_active_configuration(first_name))
    mass = adapter.get_mass_properties()
    if not mass.is_success:
        raise RuntimeError(f"re-check {first_name}: {mass.error}")
    revisit = float(mass.data.volume)
    if abs(revisit - volumes[first_name]) > abs(volumes[first_name]) * 1e-6:
        raise RuntimeError(
            f"{first_name} volume drifted on revisit: {revisit} vs "
            f"{volumes[first_name]} -- regeneration is not deterministic"
        )
    _telemetry.success(f"{first_name} volume reproduced on revisit: {revisit:.1f} mm^3")

    check("activate T120 for saved views", adapter.set_active_configuration("T120"))
    grouped_spec = _config.parts(PART_NAME)
    part_number = str(grouped_spec.get("number", ""))
    description = str(grouped_spec.get("description", "")).strip()
    apply_grouped_bom_properties(
        adapter,
        [name for name, _teeth in CONFIGS],
        part_number=part_number,
        description=description,
    )
    apply_custom_properties(adapter, {"Description": description})
    report_mass_properties(adapter)

    # Mark manufacturing dimensions while T120 is active so every owner feature
    # is unsuppressed (marks on features suppressed in the active config did
    # not reach drawings; see 7f1dedc).
    clear_dimensions_for_drawing(adapter)
    if active_configuration_name(adapter) != MARKING_CONFIGURATION:
        raise RuntimeError(f"drawing marks need {MARKING_CONFIGURATION} active")
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    # Bands are mm; UNIT displays them in decimal inches at the nominal places.
    places = {
        name: decimals for names in DRAWING_PRECISION.values() for name, decimals in names.items()
    }
    # Tip diameter prints from the side-view witness; BlankProfile stays unmarked.
    set_dimension_bilateral_tolerance(
        adapter, BLANK_DIA_REFERENCE_SKETCH, "BlankDia", *deviations(BLANK_DIA_BAND),
        places=places["BlankDia"], display_unit=UNIT,
    )
    # Linear diameter witnesses print bare unless prefixed with <MOD-DIAM>
    # (draw_dt_alignment_pinion r6).
    set_dimension_prefix(adapter, BLANK_DIA_REFERENCE_SKETCH, "BlankDia", "<MOD-DIAM>")
    set_dimension_bilateral_tolerance(
        adapter, "Blank", "FaceWidth", *deviations(FACE_WIDTH_BAND),
        places=places["FaceWidth"], display_unit=UNIT,
    )
    # Bores print reamer size with no band (drawing-guidelines rule 4; fit audit
    # 2026-11-23; MHA-DT-04 lands and MHA-DT-37 spigot are turned to fit, note 1).
    # Keyway width also carries no band: cut with a 1/16 A broach and gauged by
    # the bought key (rule 4, form 3; machinist review r1, 20261124T110807008Z;
    # cone_land_key.KEYWAY_WIDTH_BAND remains the broach analysis band).
    _set_keyway_t_limits(adapter, places["KeywayT"])
    set_dimension_bilateral_tolerance(
        adapter,
        TOOTH_REFERENCE_SKETCH,
        "ToothThickness",
        *deviations(TOOTH_THICKNESS_BAND),
        places=places["ToothThickness"],
        display_unit=UNIT,
    )

    _start, web_min, web_band = web_reference_mm()
    set_single_limit(
        adapter,
        WEB_REFERENCE_SKETCH,
        "WebMin",
        limit=web_min,
        band=web_band,
        tol_type=WEB_MIN_TOL_TYPE,
    )
    # Each configuration's own blank, thickness and round-bore bands,
    # written with T120 still active: SetValues2 names the configurations it
    # writes, so no other configuration is activated and the marks stay put.
    _set_configuration_bands(adapter)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Gear Data": gear_data(DEFAULT_TEETH),
            "Manufacturing Notes": drawing_notes(DEFAULT_TEETH),
        },
    )
    _apply_configuration_properties(
        adapter,
        "Default",
        {
            "Gear Data": "UNPLACED SEED BLANK - NOT A FINISHED FAMILY GEAR",
            "Manufacturing Notes": "REFERENCE BLANK ONLY.",
        },
    )
    for configuration, teeth in CONFIGS:
        _apply_configuration_properties(
            adapter,
            configuration,
            {
                # The title block's DWG. NO. reads $PRPSHEET:"Number", and a
                # configuration property wins over the file one, so each sheet
                # names its own gear (Fable, 2026-09-23: twenty sheets carried
                # one number).  The grouped BOM keeps MHA-DT-03 (AlternateName).
                "Number": configuration_number(part_number, teeth),
                "Gear Data": gear_data(teeth),
                "Manufacturing Notes": drawing_notes(teeth),
                "Material Specification": material_specification(teeth),
                "Material Title": material_title(teeth),
            },
        )
    _display_model_annotations(adapter, True)
    artefacts.update(save_part_and_images(adapter, PART_NAME, views=()))
    # derive_simplified_on_saved_part closes this document without saving, so
    # the hidden-annotation toggle never reaches the saved part.
    _display_model_annotations(adapter, False)
    image = (png_dir / f"{PART_NAME}_isometric.png").resolve()
    check(
        "export_image isometric (annotations hidden)",
        adapter.export_image(
            {
                "file_path": str(image),
                "format_type": "png",
                "width": 1600,
                "height": 1000,
                "view_orientation": "isometric",
            }
        ),
    )
    artefacts["isometric"] = str(image)
    part_path = artefacts["part"]
    # Derive "<T> Simplified" (teeth suppressed) for each placed T-config on
    # the reopened saved part: authoring-doc derivation raised a modal dialog
    # (c85a21ec4), and Default is excluded (#1102). Finalize activates and
    # force-rebuilds each config before Save3 (no-switch rebuild-all left T00x
    # tooth gaps faulted, cg-fx1).
    placed = [name for name, _teeth in CONFIGS]
    derive_simplified_on_saved_part(
        adapter, PART_NAME, SIMPLIFIED_FEATURES_BY_CONFIGURATION, part_path, placed
    )
    check("reopen saved cone-gear", adapter.open_model(part_path))
    assert_saved_configurations_regenerate(adapter, PART_NAME)
    assert_saved_configuration_topology(adapter, phase="reopened")
    # Hide/show is per configuration: every saved configuration, the derived
    # simplified ones included, is read with itself active.
    assert_reference_geometry_hidden_in_every_configuration(adapter, PART_NAME)
    assert_simplified_configurations(
        adapter, PART_NAME, SIMPLIFIED_FEATURES_BY_CONFIGURATION, placed
    )

    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

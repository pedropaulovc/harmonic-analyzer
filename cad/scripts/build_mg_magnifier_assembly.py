r"""Reproduction script: magnifier subassembly (book ch. 20-21).

Amplification stage in machine coordinates (assembly origin = base origin,
output side -Z). The magnifying lever amplifies the summing lever's motion,
and the magnifying wheel multiplies it again via the wire to the pen.

* magnifying-bracket: attaches the lever rod to the pivoted summing bar via
  its 1/4-20 thread and rides the lever as a rigid body. The lever pivots
  with the summing bar about the knife-edge ridge line (engineerguy video
  2/4 and 4/4; tip arc ~6 mm), giving one rock DOF. The sliding clamp, thumb
  screw, vertical rod, and output fixture ride the lever as one rigid body
  at the set magnification radius (<=4x from the knife edge). Wire 1 to the
  wheel drum hooks at the output fixture.
* wheel-bar: half-width bar clamped at one column with a free end past the
  pen hanger, paired with its two-piece column clamp (front/back arcs and
  two clamp screws, ch30 p005).
* wheel-axle: plain pin pressed into the bar's reamed bore, carrying the
  spacer, back washer, magnifying wheel (revolute on the pin), front washer,
  nut, and locknut (stations in ``mg_wheel_group``). The brass wheel-drum is
  pressed onto the wheel's front spigot and rides it; the wheel rim drives
  the pen rod via Wire 2 (``pn-pen.SLDASM``). Axle-stack settings and lever
  clamp/fixture settings live in blanked construction chains
  (``mg_magnifier_assembly_spec``) printed by MHA-MG-00, alongside the
  ``MG_MAGNIFIER_EXPLODED`` view (``_mg_magnifier_explode``).
* lever-wire: Wire 1's straight rest-pose run from the output fixture's
  spigot groove down to the drum tangent. A ball joint at the hook
  (``HookPoint`` coincident to ``HookAnchorPoint``) and a 0.25 mm stand-off
  tangency to the drum keep the hook on the lever and the drum end tangent
  to the drum (two residual freed operational DOF: swing and spin). Its Top
  plane carries the Wire-1 coupling mate: ``WireYokePoint`` on the wheel
  coincident to it ties wheel rotation to wire travel along the wire axis
  (linearized inextensible-wire constraint).

Cross-subassembly fits (checked at the top level): column-clamp arcs ride
the Ø25.4 column (``fr-frame.SLDASM``); ``pn-pen-hanger`` (``pn-pen.SLDASM``)
clamps the wheel bar; Wire 2 couples the wheel rim to the pen rod.

Documented simplifications (Appendix C): both thumb screws are modeled
backed out with tips tangent to the clamped rods to avoid overlap. The
output fixture models the photographed hex body, grooved spigot, and axial
screw. Wires are straight rest-pose runs only (groove wraps, tie-offs, and
compliance omitted), and kinematic couplings stay Motion-study mates
(``cad/docs/motion-policy.md``).

Fix-all strategy (M6.2): structural components are inserted at final
transforms and fixed; the lever, bracket, wheel, and wire stay free under
mates. Transforms are asserted by readback with zero interference.

Dimensions: ``cad/DIMENSIONS.md`` ch. 20-21.
Render artifacts come from ``save_assembly_and_images`` standard views.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_mg_magnifier_assembly.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from types import SimpleNamespace

import mg_magnifier_assembly_spec as stack_spec
from _check import check
from _com import _early_bound, _read_member
from _custom_properties import apply_custom_properties
from _dimensions import drive_dimension, set_global
from _session import run_build
from _drawing_marks import DRAWN_BY, mark_dimensions_for_drawing
from _drawing_precision import apply_drawing_precision, _named_dimension
from _drawing_tolerances import set_dimension_symmetric_tolerance
from _limit_tolerance import set_limits
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _assembly_named_views import name_standard_views
from _gtol_face_read import face_geometry
from _gtol_face_resolve import resolve_faces
from _gtol_planar import PlanarFace
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _assembly import (
    activate_assembly_contract,
    angle_driver,
    assembly_title_properties,
    author_in_drawing_configurations,
    assert_component_placed,
    assert_free_dof_necessity,
    check_no_interference,
    coincident_mate,
    component_named_ref,
    component_origin,
    component_transform,
    distance_driver,
    lock_mate,
    named_ref,
    place_component,
    part_path,
    reset_dof_manifest,
    remap_front_to_machine_front,
    save_assembly_and_images,
    write_dof_manifest,
    world_point,
)
from _assembly_patterns import (
    assert_pattern_targets,
    linear_component_pattern,
    PatternDirection,
)
from _mg_magnifier_interference import ALLOWED_PAIRS
from _mg_magnifier_explode import create_mg_magnifier_explode
from _transforms import (
    IDENTITY,
    ROT_X_NEG90,
    ROT_Y_180,
    ROT_Y_POS90,
    compose_rows,
    euler_from_rows,
    rot_z_rows,
    rows_from_euler,
)
from _cone_axis_constants import FRAME_FRONT_COLUMN_Z
from frame_column_stations import COLUMN_X  # West column (machine +x is west; crank side -x is east)
from mg_wheel_bar_geom import WHEEL_BAR_Y
from magnifying_bracket_joint_layout import (
    BRACKET_ORIGIN,
    SCREW_POSITIONS,
)

ASM_NAME = "mg-magnifier"
BRACKET_SCREW_POSITIONS = SCREW_POSITIONS
BRACKET_SCREW_ROWS = ROT_X_NEG90

# --- machine anchors ---------------------------------------------------------
# ch30 p002 front view (2026-07-17): WHEEL_BAR_Y clears the platen box top.
COLUMN_Z = FRAME_FRONT_COLUMN_Z
# Shared two-piece column clamp seat (PR #196 E2): front arc face (-129.4)
# seats the bar back face, placing the bar front face on -138.9.
from _clamp_arc import EAR_HOLE_Z as CLAMP_EAR_DX  # noqa: E402
from _column_clamp_interface import (  # noqa: E402
    ARC_DEPTH as ARC_FRONT_DEPTH,
    BAR_DEPTH as WHEEL_BAR_DEPTH,
)
from mg_wheel_bar_geom import (  # noqa: E402
    WHEEL_BAR_X0,
)

BAR_BACK_Z = COLUMN_Z - ARC_FRONT_DEPTH  # -129.4
BAR_FRONT_Z = BAR_BACK_Z - WHEEL_BAR_DEPTH  # -138.9: bar front = platen-back plane
BAR_Z = (BAR_FRONT_Z + BAR_BACK_Z) / 2.0  # -134.15 bar centre

# --- magnifying group --------------------------------------------------------
# Coplanar with the summing knife line (top_frame_plane.KNIFE_Y = 979.6932).
# Kept as a literal for web/scripts/native_identity_source.py AST parsing.
LEVER_ROD_Y = 979.6932
# Option A1 (#1559, ch30 p.4 side view): lever rod, thumb screw, vertical rod,
# fixture hook, and drum wire lane (sh_vn_music_wire_lever_geom.DRUM_END_Z) lie
# in one plumb plane so Wire 1 has no depth lean. Kept as a literal for the AST
# reader; clearances checked offline (RUN_GAPS, ~45.8 mm to column at -124.7).
LEVER_ROD_Z = -173.5192

LEVER_X0 = 200.0  # lever part origin (free dome tip; rod spans +32.5..+200,
# placed Ry(180) so local +x runs east toward the summing knife)

# Knife-edge pivot (engineerguy video 2/4 and 4/4): the lever rocks with the
# summing bar about the Z knife-edge ridge line rather than spinning about its
# 1/4-20 bracket thread. KnifeAxis is asserted onto that line.
from mg_lever_thread_joint import ROD_DIA as LEVER_ROD_DIA  # noqa: E402
from mg_magnifying_lever_geom import (  # noqa: E402
    CLAMP_LOCAL_X,
    BRACKET_LOCAL_X,
)
from spring_mount_geom import KNIFE, KNIFE_CONTACT_Y  # noqa: E402

from sh_vn_thumb_screw_spec import (  # noqa: E402
    HEAD_DIA as THUMB_HEAD_DIA,
    HEAD_STACK_LEN as THUMB_HEAD_STACK_LEN,
    SHANK_LEN as THUMB_SHANK_LEN,
    TIP_FLAT_R as THUMB_TIP_FLAT_R,
)
from mg_magnifying_clamp_geom import THUMB_CONTACT_ANGLE_MAX  # noqa: E402
from top_frame_plane import TOP_FRAME_UNDERSIDE_Y  # noqa: E402

TOP_FRAME_RAIL_UNDERSIDE_Y = TOP_FRAME_UNDERSIDE_Y
THUMB_SCREW_TIP_Y = LEVER_ROD_Y + LEVER_ROD_DIA / 2.0
THUMB_SCREW_OUTER_FACE_Y = THUMB_SCREW_TIP_Y + THUMB_SHANK_LEN + THUMB_HEAD_STACK_LEN
THUMB_SCREW_RAIL_CLEARANCE = TOP_FRAME_RAIL_UNDERSIDE_Y - THUMB_SCREW_OUTER_FACE_Y
# Lower bound in the horizontal-lever pose: includes tip and head-radius
# vertical excursions at THUMB_CONTACT_ANGLE_MAX and drops cos(angle) shortening.
THUMB_SCREW_RAIL_CLEARANCE_WORST = THUMB_SCREW_RAIL_CLEARANCE - (THUMB_TIP_FLAT_R + THUMB_HEAD_DIA / 2.0) * math.sin(THUMB_CONTACT_ANGLE_MAX)
# Sliding clamp (p.46/48 insets) and bracket stations in machine X (Ry(180):
# machine x = LEVER_X0 - local x); shared with error_budget.py.
CLAMP_X = LEVER_X0 - CLAMP_LOCAL_X  # 150
BRACKET_X = LEVER_X0 - BRACKET_LOCAL_X  # 40
# Clamp placed unrotated (hex axis = machine +Y, lever bore along X through
# corners), origin at bottom face LEVER_BORE_Y below the lever axis. Vertical
# rod seats on that bottom face via #4-40 tap; mg_rod_clamp_joint asserts fit.
import mg_rod_clamp_joint  # noqa: E402, F401
from mg_magnifying_clamp_geom import LEVER_BORE_Y as CLAMP_BORE_Y  # noqa: E402

CLAMP_POS = (CLAMP_X, LEVER_ROD_Y - CLAMP_BORE_Y, LEVER_ROD_Z)
VROD_Z = LEVER_ROD_Z  # coaxial with clamp and thumb screw
# Thread tip Y (shoulder seats on clamp bottom face); literal for AST reader.
VROD_TOP_Y = 967.2432
from mg_output_fixture_geom import (  # noqa: E402
    FIXTURE_AXIS_Y,
    FIXTURE_YAW_DEG,
    HOOK_LOCAL,
    SPIGOT_FACE_X,
)
from mg_magnifying_vertical_rod_geom import ROD_DIA as VROD_DIA  # noqa: E402

# Local +X points through the spigot toward the bracket (+Z); local +Z is the
# machine-front groove tangent.
FIXTURE_ROWS = rows_from_euler([0.0, 180.0 + FIXTURE_YAW_DEG, 0.0])
FIXTURE_POSITION = (CLAMP_X, FIXTURE_AXIS_Y, VROD_Z)
FIXTURE_SCREW_ROWS = compose_rows(ROT_Y_180, FIXTURE_ROWS)
FIXTURE_SCREW_TIP_X = VROD_DIA / 2.0
FIXTURE_SCREW_COLLAR_X = FIXTURE_SCREW_TIP_X + THUMB_SHANK_LEN
FIXTURE_SCREW_OUTER_X = FIXTURE_SCREW_COLLAR_X + THUMB_HEAD_STACK_LEN
FIXTURE_SCREW_STANDOFF = FIXTURE_SCREW_COLLAR_X - SPIGOT_FACE_X
FIXTURE_SCREW_POSITION = tuple(
    origin + FIXTURE_SCREW_OUTER_X * FIXTURE_ROWS[0][axis]
    for axis, origin in enumerate(FIXTURE_POSITION)
)

# --- wheel -------------------------------------------------------------------
WHEEL_X = 53.0
# Clamp screws flank the column (heads on bar front face, ch30 p002). West
# screw first to keep stable component instance ordering.
CLAMP_SCREW_X = (COLUMN_X + CLAMP_EAR_DX, COLUMN_X - CLAMP_EAR_DX)
# Axial stack stations on the axle pin (bar front face -> spacer -> back
# washer -> wheel hub -> endshake -> front washer -> nut -> locknut) live in
# mg_wheel_group; machine z = BAR_FRONT_Z - d.
from mg_wheel_group import (  # noqa: E402
    BACK_WASHER_D,
    FRONT_WASHER_D,
    LOCKNUT_D,
    NUT_D,
    SPACER_D,
    WHEEL_MID_Z,
)

# --- amplification wire 1 (fixture -> drum) ----------------------------------
# Endpoints and length live in sh_vn_music_wire_lever_geom;
# test_mg_magnifier_assembly_stack cross-checks them against this layout.
from sh_vn_music_wire_lever_geom import (  # noqa: E402
    CLEARANCE as WIRE_CLEARANCE,
    CONFIGURATION as LEVER_WIRE_CONFIGURATION,
    DRUM_DIA,
    WIRE_DIA as HUB_WIRE_DIA,
    WIRE_END as HUB_WIRE_END,
    WIRE_START as HUB_WIRE_START,
)
from mg_magnifying_wheel_geom import (  # noqa: E402
    DRUM_SEATED_MID_Z,
)

# Lever wire, pen wire, and wheel stack share _recording_geometry.PEN_Z_MID.
DRUM_Z = WHEEL_MID_Z + DRUM_SEATED_MID_Z  # drum centre, seated on boss

# Rotate the model-owned groove front tangent directly so its nonzero local X
# is transformed once.
_HOOK_EXPECTED = tuple(
    origin + sum(HOOK_LOCAL[i] * FIXTURE_ROWS[i][axis] for i in range(3))
    for axis, origin in enumerate(FIXTURE_POSITION)
)


def _lever_wire_rows() -> list[list[float]]:
    """Rotation rows mapping part +Y (wire axis) onto the hub-to-hook vector.

    Part origin is the hub end (Top plane at tangency); X' is the horizontal
    perpendicular and Z' = X' x Y'.
    """
    delta = [s - e for s, e in zip(HUB_WIRE_START, HUB_WIRE_END, strict=True)]
    length = math.hypot(*delta)
    d = [v / length for v in delta]
    n = math.hypot(d[0], d[1])
    x = [d[1] / n, -d[0] / n, 0.0]
    z = [
        x[1] * d[2] - x[2] * d[1],
        x[2] * d[0] - x[0] * d[2],
        x[0] * d[1] - x[1] * d[0],
    ]
    return [x, d, z]


def _assert_fixture_hook_anchor(adapter, fixture: str) -> None:
    """Verify the saved part's HookAnchorPoint meets HUB_WIRE_START."""
    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    component = assembly.GetComponentByName(fixture)
    if component is None:
        raise RuntimeError(f"fixture component missing: {fixture}")
    model = _early_bound(component, "IComponent2").GetModelDoc2()
    if model is None:
        raise RuntimeError(f"fixture part document not loaded: {fixture}")
    feature = _early_bound(model, "IPartDoc").FeatureByName("HookAnchorPoint")
    if feature is None:
        raise RuntimeError("output fixture is missing HookAnchorPoint")
    ref = _early_bound(feature, "IFeature").GetSpecificFeature2()
    if ref is None:
        raise RuntimeError("HookAnchorPoint is not native reference geometry")
    point = _early_bound(ref, "IRefPoint").GetRefPoint()
    if point is None:
        raise RuntimeError("HookAnchorPoint has no native point")
    local = [
        float(value) * 1000.0
        for value in _read_member(_early_bound(point, "IMathPoint"), "ArrayData")
    ]
    actual = world_point(adapter, fixture, local)
    if not all(
        math.isclose(a, b, abs_tol=1e-3)
        for a, b in zip(actual, HUB_WIRE_START, strict=True)
    ):
        raise RuntimeError(
            f"HookAnchorPoint {actual} != WIRE_START {HUB_WIRE_START} mm"
        )


# Wire articulation (ball joint + hub stand-off). The stand-off uses an
# axis-axis distance (Axis1 <-> wheel Axis1): skew lines have a unique minimal
# distance (no far-side flip), and named-axis selection survives solver motion,
# unlike point-picked FACE selection which breaks during flip recovery.
# Free-DOF drivers avoid Jacobian singularities caught in closure-replay
# (2026-07-05): swing pins hub-end depth (full wire lever arm; an angle to a
# fixed plane near 0.74 deg is cone-apex singular), and spin pins
# angle(Front@wire, Right Plane) (~89.8 deg, ~0.97 sensitivity; Right@wire vs
# Right has its gradient perpendicular to wire spin).
_HW_ROWS = _lever_wire_rows()
_STANDOFF_R = DRUM_DIA / 2.0 + HUB_WIRE_DIA / 2.0 + WIRE_CLEARANCE  # 10.1
_WIRE_SPIN_ANGLE = math.degrees(math.acos(min(1.0, abs(_HW_ROWS[2][0]))))


def _author_setting_callouts(adapter, feature: str) -> None:
    """Persist native setting text on its model dimensions before save.

    Imported IDisplayDimension.SetText writes through to this same source;
    the drawing must only assert the text it inherits. SetText is void, so
    read its own compartment back, as in build_pd_transgear_arm.
    """
    callouts = stack_spec.SETTING_CALLOUTS[feature]
    broken = sorted(
        name for name, (part, text) in callouts.items() if part == 3 and "\n" in text
    )
    if broken:
        raise RuntimeError(f"above-callouts with a line break do not print: {broken}")
    for name, (part, text) in callouts.items():
        display, _dimension = _named_dimension(adapter, feature, name)
        display.SetText(part, text)
        actual = str(display.GetText(part) or "").replace("\r\n", "\n")
        if actual != text:
            raise RuntimeError(
                f"{name}@{feature}: native setting callout reads {actual!r}, "
                f"not {text!r}"
            )


# Each axle-stack leg's driving expression, by its dimension name: every
# station comes from the globals the chain sets, so one source drives the
# chain and the stack it reports.
_AXLE_STACK_DRIVES = {
    stack_spec.BACK_END_SUNK_DIMENSION: '"AxleBackEndSunk"',
    "PlainEndToFrontFace": '"AxleBarDepth" - "AxleBackEndSunk"',
    "FrontFaceToSpacerFace": '"AxleSpacerLength"',
    stack_spec.PRESS_GAUGE_DIMENSION: '"AxlePressGauge"',
    "StepToDrumFace": (
        '"HubFrontStation" - "AxleSpacerLength" - "AxlePressGauge" - "WheelDrumRecess"'
    ),
    stack_spec.DRUM_RECESS_DIMENSION: '"WheelDrumRecess"',
    stack_spec.ENDSHAKE_DIMENSION: '"WheelEndshake"',
    "WasherToLocknutFace": '"LocknutFaceStation" - "HubFrontStation" - "WheelEndshake"',
    stack_spec.THREAD_PAST_LOCKNUT_DIMENSION: '"AxleThreadPastLocknut"',
}
if tuple(_AXLE_STACK_DRIVES) != stack_spec.CHAIN_LEG_DIMENSIONS:
    raise AssertionError("every axle stack leg needs its drive, in chain order")


def _author_axle_stack_reference(adapter) -> None:
    """The axle-stack settings as model dimensions: no solid or pose edits,
    one construction chain on the axle centreline through the stations of
    mg_magnifier_assembly_spec.CHAIN_D (the bar's far face to the axle's
    thread end), dimensioned from globals, banded, printed as limits or shown
    as a reference, marked for the drawing and blanked (the ms ClampedSetting
    pattern).
    On the Right plane, sketch x is machine -z and sketch y is machine y."""
    spec = stack_spec
    for name, value in (
        ("AxleBarFrontFace", -spec.BAR_FRONT_Z),
        ("AxleAxisY", spec.AXLE_Y),
        ("AxleBarDepth", -spec.BAR_FAR_D),
        ("AxleBackEndSunk", spec.BACK_END_D - spec.BAR_FAR_D),
        ("AxleSpacerLength", spec.SPACER_FACE_D),
        ("AxlePressGauge", spec.PRESS_GAUGE),
        ("WheelDrumRecess", spec.DRUM_RECESS),
        ("HubFrontStation", spec.HUB_FRONT_D),
        ("WheelEndshake", spec.ENDSHAKE),
        ("LocknutFaceStation", spec.LOCKNUT_FACE_D),
        ("AxleThreadPastLocknut", spec.THREAD_END_D - spec.LOCKNUT_FACE_D),
    ):
        set_global(adapter, name, f"{value}mm")
    xs = [-spec.BAR_FRONT_Z + d for d in spec.CHAIN_D]
    y = spec.AXLE_Y
    origin = spec.CHAIN_ORIGIN_INDEX
    dims = SketchDims()
    check("create axle stack sketch", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    legs = [
        check(f"axle stack leg {index}", adapter.add_line(x0, y, x1, y))
        for index, (x0, x1) in enumerate(zip(xs, xs[1:]))
    ]
    set_sketch_direct_db(adapter, False)
    for index, leg in enumerate(legs):
        segment = _early_bound(adapter._sketch_entities[leg], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"axle stack leg {index} is not construction")
        check(
            f"axle stack leg {index} horizontal",
            adapter.add_sketch_constraint(leg, None, "horizontal"),
        )
    for index, (leg, after) in enumerate(zip(legs, legs[1:])):
        check(
            f"axle stack leg {index} chained",
            adapter.add_sketch_constraint(
                f"{leg}.end", f"{after}.start", "coincident"
            ),
        )
    anchor_point_to_origin(
        adapter, f"{legs[origin]}.start", xs[origin], y, "bar front face"
    )
    dims.record("StackFaceX", '"AxleBarFrontFace"')
    dims.record("StackAxisY", '"AxleAxisY"')
    for leg, length, (name, drive) in zip(
        legs,
        (x1 - x0 for x0, x1 in zip(xs, xs[1:])),
        _AXLE_STACK_DRIVES.items(),
        strict=True,
    ):
        dimension_between(
            adapter, f"{leg}.start", f"{leg}.end", "horizontal_distance", length, name
        )
        dims.record(name, drive)
    ensure_fully_defined(adapter, "axle stack")
    check("exit axle stack sketch", adapter.exit_sketch())
    name_last_feature(adapter, spec.FEATURE)
    for name, expression in dims.apply(adapter, spec.FEATURE):
        drive_dimension(adapter, name, expression)
    for name, band in spec.DIMENSION_TOLERANCES.items():
        set_dimension_symmetric_tolerance(
            adapter,
            spec.FEATURE,
            name,
            band,
            places=spec.TOLERANCE_PRECISION,
            display_unit=spec.UNIT,
        )
    for name, limits in spec.LIMIT_DIMENSIONS.items():
        set_limits(
            adapter,
            spec.FEATURE,
            name,
            limits=limits,
            places=spec.LIMIT_PRECISION,
            display_unit=spec.UNIT,
        )
    for name in sorted(spec.REFERENCE_DIMENSIONS):
        # A reference nominal, (.024), through the native prefix/suffix
        # channel around the live value (ShowParenthesis can read True and
        # print bare); no band: no step sets or reads it.
        display, dimension = _named_dimension(adapter, spec.FEATURE, name)
        tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
        tolerance.Type = 0  # swTolNONE; property put, no success retval
        display.ShowParenthesis = False
        display.SetText(1, "(")  # swDimensionTextPrefix
        display.SetText(2, ")")  # swDimensionTextSuffix
        if (
            int(tolerance.Type) != 0
            or bool(display.ShowParenthesis)
            or str(display.GetText(1) or "") != "("
            or str(display.GetText(2) or "") != ")"
        ):
            raise RuntimeError(f"{name}@{spec.FEATURE}: reference form did not persist")
    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    _author_setting_callouts(adapter, spec.FEATURE)
    mark_dimensions_for_drawing(
        adapter, spec.FEATURE, set(spec.DRAWING_PRECISION[spec.FEATURE])
    )
    # Blanked so no view of this assembly or of the top assembly renders the
    # chain; the MHA-MG-00 detail shows it in that view only.
    blank_sketch(adapter, spec.FEATURE)
    feature = _early_bound(
        _early_bound(adapter.currentModel, "IAssemblyDoc").FeatureByName(spec.FEATURE),
        "IFeature",
    )
    if int(feature.Visible) != 1:  # swVisibilityStateHide
        raise RuntimeError(f"{spec.FEATURE} still visible after BlankSketch")


def _physical_thread_projection(adapter, lever_name: str, bracket_name: str) -> tuple[float, float]:
    """Measure the two physical end planes in their actual installed frame."""
    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    positions = []
    for name, stem, feature, dimension_name, normal, factor in (
        (lever_name, "mg-magnifying-lever", "RodProfile", "OverallLength", (1.0, 0.0, 0.0), 1.0),
        (bracket_name, "mg-magnifying-bracket", "Neck", "NeckThickness", (-1.0, 0.0, 0.0), 0.5),
    ):
        component = _early_bound(assembly.GetComponentByName(name), "IComponent2")
        if component is None:
            raise RuntimeError(f"thread projection component is unavailable: {name!r}")
        model = _early_bound(component.GetModelDoc2(), "IModelDoc2")
        if model is None or Path(model.GetPathName()).resolve() != Path(part_path(stem)).resolve():
            raise RuntimeError(f"thread projection component is not the intended part: {name!r}")
        active = _early_bound(model.ConfigurationManager, "IConfigurationManager").ActiveConfiguration
        if _early_bound(active, "IConfiguration").Name != component.ReferencedConfiguration:
            raise RuntimeError(f"thread projection component configuration differs: {name!r}")
        _, dimension = _named_dimension(SimpleNamespace(currentModel=model), feature, dimension_name)
        distance = float(dimension.SystemValue) * 1000.0 * factor
        if not math.isfinite(distance) or distance <= 0.0:
            raise RuntimeError(f"thread projection physical dimension is invalid: {name!r}")
        face = resolve_faces(model, {stem: PlanarFace(normal, distance)})[stem]
        geometry = face_geometry(face)
        if geometry is None:
            raise RuntimeError(f"thread projection physical face is unavailable: {name!r}")
        transform = component_transform(adapter, name)
        if (
            len(transform) != 16 or not all(math.isfinite(value) for value in transform)
            or not math.isclose(transform[12], 1.0, abs_tol=1e-9)
            or not math.isclose(abs(transform[0]), 1.0, abs_tol=1e-9)
            or abs(transform[1]) > 1e-9 or abs(transform[2]) > 1e-9
        ):
            raise RuntimeError(f"thread projection component is not in the authored axial reference pose: {name!r}")
        point = geometry.parameters[3:6]
        positions.append(sum(point[index] * transform[index * 3] for index in range(3)) * 1000.0 + transform[9] * 1000.0)
    if not math.isclose(positions[1] - positions[0], stack_spec.THREAD_PROJECTION, abs_tol=1e-6):
        raise RuntimeError(f"physical lever tip/far bracket face do not have the installed projection: {positions!r}")
    return positions[0], positions[1]


def _assert_thread_projection_faces(adapter, lever_name: str, bracket_name: str) -> None:
    """Refuse a constant witness that no longer measures the installed faces."""
    expected = _physical_thread_projection(adapter, lever_name, bracket_name)
    _, dimension = _named_dimension(adapter, stack_spec.THREAD_FEATURE, stack_spec.THREAD_PROJECTION_DIMENSION)
    if not math.isclose(float(dimension.SystemValue) * 1000.0, expected[1] - expected[0], abs_tol=1e-6):
        raise RuntimeError("ThreadProjection differs from the actual installed face separation")
    feature = _early_bound(_early_bound(adapter.currentModel, "IAssemblyDoc").FeatureByName(stack_spec.THREAD_FEATURE), "IFeature")
    sketch = _early_bound(feature.GetSpecificFeature2(), "ISketch")
    segments = tuple(sketch.GetSketchSegments() or ())
    if len(segments) != 1:
        raise RuntimeError("ThreadProjection must have one native construction witness")
    segment = _early_bound(segments[0], "ISketchSegment")
    if segment.GetType() != 0 or not segment.ConstructionGeometry:
        raise RuntimeError("ThreadProjection is not its native straight construction witness")
    line = _early_bound(segment, "ISketchLine")
    points = tuple(_early_bound(point, "ISketchPoint") for point in (line.GetStartPoint2(), line.GetEndPoint2()))
    actual = tuple(float(point.X) * 1000.0 for point in points)
    if any(not math.isfinite(value) for value in actual) or any(abs(value - want) > 1e-6 for value, want in zip(actual, expected, strict=True)):
        raise RuntimeError(f"ThreadProjection endpoints do not lie on the actual installed face planes: {actual!r}, {expected!r}")


def _author_lever_setting_reference(adapter, *, lever_name: str, bracket_name: str) -> None:
    """The clamp station and the fixture drop as model dimensions: one
    construction chain on the Front plane (sketch x, y = machine x, y) from
    the lever rod's west tip along its axis to the clamp centre, then down the
    vertical-rod line to the output fixture's axis (mg_magnifier_assembly_spec
    LEVER_FEATURE). Dimensioned from globals, marked for the drawing and
    blanked, as the axle stack chain is; no tolerance band: the title block's
    general tolerance governs these operator settings."""
    spec = stack_spec
    for name, value in (
        ("LeverTipX", spec.LEVER_TIP_X),
        ("LeverAxisY", spec.LEVER_AXIS_Y),
        ("LeverClampStation", spec.CLAMP_STATION),
        ("LeverFixtureDrop", spec.FIXTURE_DROP),
    ):
        set_global(adapter, name, f"{value}mm")
    points = (
        (spec.LEVER_TIP_X, spec.LEVER_AXIS_Y),
        (spec.CLAMP_CENTRE_X, spec.LEVER_AXIS_Y),
        (spec.CLAMP_CENTRE_X, spec.FIXTURE_AXIS_Y),
    )
    dims = SketchDims()
    check("create lever settings sketch", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    legs = [
        check(f"lever settings leg {index}", adapter.add_line(*p0, *p1))
        for index, (p0, p1) in enumerate(zip(points, points[1:]))
    ]
    set_sketch_direct_db(adapter, False)
    for index, (leg, relation) in enumerate(zip(legs, ("horizontal", "vertical"))):
        segment = _early_bound(adapter._sketch_entities[leg], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"lever settings leg {index} is not construction")
        check(
            f"lever settings leg {index} {relation}",
            adapter.add_sketch_constraint(leg, None, relation),
        )
    check(
        "lever settings legs chained",
        adapter.add_sketch_constraint(
            f"{legs[0]}.end", f"{legs[1]}.start", "coincident"
        ),
    )
    anchor_point_to_origin(adapter, f"{legs[0]}.start", *points[0], "lever tip")
    dims.record("LeverTipX", '"LeverTipX"')
    dims.record("LeverAxisY", '"LeverAxisY"')
    dimension_between(
        adapter,
        f"{legs[0]}.start",
        f"{legs[0]}.end",
        "horizontal_distance",
        spec.CLAMP_STATION,
        spec.CLAMP_STATION_DIMENSION,
    )
    dims.record(spec.CLAMP_STATION_DIMENSION, '"LeverClampStation"')
    dimension_between(
        adapter,
        f"{legs[1]}.start",
        f"{legs[1]}.end",
        "vertical_distance",
        spec.FIXTURE_DROP,
        spec.FIXTURE_DROP_DIMENSION,
    )
    dims.record(spec.FIXTURE_DROP_DIMENSION, '"LeverFixtureDrop"')
    ensure_fully_defined(adapter, "lever settings")
    check("exit lever settings sketch", adapter.exit_sketch())
    name_last_feature(adapter, spec.LEVER_FEATURE)
    for name, expression in dims.apply(adapter, spec.LEVER_FEATURE):
        drive_dimension(adapter, name, expression)
    apply_drawing_precision(adapter, spec.LEVER_DRAWING_PRECISION)
    _author_setting_callouts(adapter, spec.LEVER_FEATURE)
    mark_dimensions_for_drawing(
        adapter, spec.LEVER_FEATURE, spec.LEVER_DRAWING_DIMENSIONS[spec.LEVER_FEATURE]
    )
    blank_sketch(adapter, spec.LEVER_FEATURE)
    feature = _early_bound(
        _early_bound(adapter.currentModel, "IAssemblyDoc").FeatureByName(
            spec.LEVER_FEATURE
        ),
        "IFeature",
    )
    if int(feature.Visible) != 1:  # swVisibilityStateHide
        raise RuntimeError(f"{spec.LEVER_FEATURE} still visible after BlankSketch")

    # Read actual native face planes and live component transforms.
    tip_x, far_face_x = _physical_thread_projection(adapter, lever_name, bracket_name)
    dims = SketchDims()
    check("create threaded lever setting", adapter.create_sketch("Front"))
    leg = check("thread projection witness", adapter.add_line(tip_x, spec.LEVER_AXIS_Y, far_face_x, spec.LEVER_AXIS_Y))
    segment = _early_bound(adapter._sketch_entities[leg], "ISketchSegment")
    segment.ConstructionGeometry = True
    anchor_point_to_origin(adapter, f"{leg}.start", tip_x, spec.LEVER_AXIS_Y, "flat threaded tip")
    dims.record("ThreadedTipX")
    dims.record("ThreadAxisY")
    check("thread projection along lever", adapter.add_sketch_constraint(leg, None, "horizontal"))
    dimension_between(adapter, f"{leg}.start", f"{leg}.end", "horizontal_distance", spec.THREAD_PROJECTION, spec.THREAD_PROJECTION_DIMENSION)
    dims.record(spec.THREAD_PROJECTION_DIMENSION)
    ensure_fully_defined(adapter, "threaded lever setting")
    check("exit threaded lever setting", adapter.exit_sketch())
    name_last_feature(adapter, spec.THREAD_FEATURE)
    dims.apply(adapter, spec.THREAD_FEATURE)
    apply_drawing_precision(adapter, spec.THREAD_DRAWING_PRECISION)
    _author_setting_callouts(adapter, spec.THREAD_FEATURE)
    mark_dimensions_for_drawing(adapter, spec.THREAD_FEATURE, spec.THREAD_DRAWING_DIMENSIONS[spec.THREAD_FEATURE])
    blank_sketch(adapter, spec.THREAD_FEATURE)
    feature = _early_bound(_early_bound(adapter.currentModel, "IAssemblyDoc").FeatureByName(spec.THREAD_FEATURE), "IFeature")
    if int(feature.Visible) != 1:
        raise RuntimeError(f"{spec.THREAD_FEATURE} still visible after BlankSketch")
    _assert_thread_projection_faces(adapter, lever_name, bracket_name)


def build(adapter) -> dict[str, str]:
    # Flip seeds + free-DOF contract: cad/config/assemblies/<ASM_NAME>.yaml.
    activate_assembly_contract(ASM_NAME)
    # Reset the free-DOF manifest buffer before any *_driver(free_dof_key=...)
    # call: each freed DOF is recorded (never authored) and persisted below.
    reset_dof_manifest()
    check("create_assembly", adapter.create_assembly())
    apply_package_model_units(adapter, stack_spec.UNIT, label=ASM_NAME)

    # --- wheel bar + clamp ---------------------------------------------------
    # Inserted first so SolidWorks auto-fixes structure instead of the mated
    # lever. Half-width bar (ch30 plates; M6.8 8-view pass) clamped at one
    # column, spanning -8..+192 across the axle (+53) and hanger strap (+3..+19).
    place_component(
        adapter,
        "mg-wheel-bar",
        [WHEEL_BAR_X0, WHEEL_BAR_Y, BAR_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
    )
    # Two-piece column clamp (ch30 p005, PR #196 E2): front arc seats the bar
    # back face, back arc closes on the column, and two clamp screws (heads on
    # bar front face, ch30 p002) clamp the stack. Ry(+90) maps local +X to -Z.
    for arc in ("sh-column-clamp-front", "sh-column-clamp-back"):
        place_component(
            adapter,
            arc,
            [COLUMN_X, WHEEL_BAR_Y, COLUMN_Z],
            [0.0, 90.0, 0.0],
            ROT_Y_POS90,
            label=f"{arc} (wheel x{COLUMN_X:.0f})",
        )
    # Fixed seed at the lower-X hole plus native linear component pattern
    # matching the bar's two Hole Wizard stations.
    seed_x, patterned_x = sorted(CLAMP_SCREW_X)
    clamp_seed = place_component(
        adapter,
        "sh-vn-clamp-screw",
        [seed_x, WHEEL_BAR_Y, BAR_FRONT_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        label=f"clamp-screw seed (wheel x{seed_x:+.1f})",
    )
    clamp_instances = linear_component_pattern(
        adapter,
        [clamp_seed],
        axis="x",
        spacing_mm=patterned_x - seed_x,
        instances=2,
        direction=PatternDirection.REVERSE,
        label="wheel clamp-screw pattern",
    )
    assert_pattern_targets(
        adapter,
        clamp_instances,
        [[patterned_x, WHEEL_BAR_Y, BAR_FRONT_Z]],
        IDENTITY,
        "wheel clamp-screw pattern",
    )

    # --- magnifying group ----------------------------------------------------
    # The lever pivots about the summing bar's knife-edge ridge (see the
    # knife-pivot block above); the rock drive spec uses the Top-plane angle
    # (Y-normal, mirror-invariant -> no flip).
    ml = place_component(
        adapter,
        "mg-magnifying-lever",
        [LEVER_X0, LEVER_ROD_Y, LEVER_ROD_Z],
        [0.0, 180.0, 0.0],
        ROT_Y_180,
        ground=False,
    )
    ml_o = component_origin(adapter, ml)
    # Knife-edge pivot: KnifeAxis (Axis2, local Z along the summing knife-edge
    # ridge) held by two axis-to-plane distances plus a Front-plane depth mate.
    # The remaining rock DOF (~6 mm tip arc, video 2/4 and 4/4) is recorded in
    # the DOF manifest (never authored), so the lever, bracket, and clamped
    # group swing together and drive the wheel through the Wire-1 yoke.
    distance_driver(
        adapter,
        named_ref(f"Axis2@{ml}", "AXIS"),
        named_ref("Right Plane", "PLANE"),
        abs(KNIFE[0]),
        label="mag-lever knife line across",
        verify=(ml, ml_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Axis2@{ml}", "AXIS"),
        named_ref("Top Plane", "PLANE"),
        KNIFE_CONTACT_Y,
        label="mag-lever knife line height",
        verify=(ml, ml_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{ml}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        abs(LEVER_ROD_Z),
        label="mag-lever depth",
        verify=(ml, ml_o),
    )
    angle_driver(
        adapter,
        named_ref(f"Top Plane@{ml}", "PLANE"),
        named_ref("Top Plane", "PLANE"),
        0.0,
        label="mag-lever rock PARK driver (freed in default build)",
        verify=(ml, ml_o),
        free_dof_key="lever_rock",
    )
    # Bracket attaches the lever to the rocking summing bar (1/4-20 thread set
    # to dimensioned depth). Lock-mated to the lever so it rocks with it.
    bracket = place_component(
        adapter,
        "mg-magnifying-bracket",
        list(BRACKET_ORIGIN),
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{bracket}", "PLANE"),
        named_ref(f"Front Plane@{ml}", "PLANE"),
        label="mag-bracket locked to lever",
    )
    # Stock shank is -Y: Rx(-90) points it +Z into the lever's front taps.
    # Heads bear on the flange's front face; both ride the knife-edge rock.
    for index, position in enumerate(BRACKET_SCREW_POSITIONS, start=1):
        screw = place_component(
            adapter,
            "mg-vn-magnifying-bracket-screw",
            list(position),
            [-90.0, 0.0, 0.0],
            BRACKET_SCREW_ROWS,
            ground=False,
            label=f"magnifying-bracket screw {index}",
        )
        lock_mate(
            adapter,
            named_ref(f"Front Plane@{screw}", "PLANE"),
            named_ref(f"Front Plane@{bracket}", "PLANE"),
            label=f"magnifying-bracket screw {index} locked to bracket",
        )
        assert_component_placed(adapter, screw, list(position), BRACKET_SCREW_ROWS)
    # Clamp, thumb screw, vertical rod, and output fixture ride the lever as
    # one rigid body at the set magnification radius, driving Wire 1 on rock.
    # Clamp is unrotated (hex axis = machine +Y, lever bore along X).
    clamp = place_component(
        adapter,
        "mg-magnifying-clamp",
        list(CLAMP_POS),
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{clamp}", "PLANE"),
        named_ref(f"Front Plane@{ml}", "PLANE"),
        label="mag-clamp locked to lever",
    )
    # Backed-out 91882A221 thumb screw: tip tangent to lever top (avoids
    # overlap); wrapper local origin is the outer head face.
    # THUMB_SCREW_RAIL_CLEARANCE_WORST bounds this horizontal-lever pose;
    # clamp's interval stack accounts for tip chamfer, finite tip contact, and
    # bore wander. Rz(-90) + Ry(180) (Euler [180, 0, -90]) aims shank down -Y.
    _rz90_ry180 = compose_rows(rot_z_rows(-90.0), ROT_Y_180)
    tscrew = place_component(
        adapter,
        "sh-vn-thumb-screw",
        [CLAMP_X, THUMB_SCREW_OUTER_FACE_Y, LEVER_ROD_Z],
        [180.0, 0.0, -90.0],
        _rz90_ry180,
        ground=False,
        label="thumb-screw (clamp)",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{tscrew}", "PLANE"),
        named_ref(f"Front Plane@{clamp}", "PLANE"),
        label="thumb-screw locked to clamp",
    )
    vrod = place_component(
        adapter,
        "mg-magnifying-vertical-rod",
        [CLAMP_X, VROD_TOP_Y, VROD_Z],
        [180.0, 0.0, -90.0],
        _rz90_ry180,
        ground=False,
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{vrod}", "PLANE"),
        named_ref(f"Front Plane@{clamp}", "PLANE"),
        label="vertical-rod locked to clamp",
    )
    fixture = place_component(
        adapter,
        "mg-output-fixture",
        list(FIXTURE_POSITION),
        euler_from_rows(FIXTURE_ROWS),
        FIXTURE_ROWS,
        ground=False,
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{fixture}", "PLANE"),
        named_ref(f"Front Plane@{vrod}", "PLANE"),
        label="output-fixture locked to vertical-rod",
    )
    assert_component_placed(adapter, fixture, list(FIXTURE_POSITION), FIXTURE_ROWS)
    fixture_screw = place_component(
        adapter,
        "sh-vn-thumb-screw",
        list(FIXTURE_SCREW_POSITION),
        euler_from_rows(FIXTURE_SCREW_ROWS),
        FIXTURE_SCREW_ROWS,
        ground=False,
        label="thumb-screw (output fixture)",
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{fixture_screw}", "PLANE"),
        named_ref(f"Front Plane@{fixture}", "PLANE"),
        label="output-fixture thumb-screw locked to fixture",
    )
    assert_component_placed(
        adapter, fixture_screw, list(FIXTURE_SCREW_POSITION), FIXTURE_SCREW_ROWS
    )

    # --- magnifying wheel ----------------------------------------------------
    # Rx(-90): the pin's +Y axis points -Z (pressed to its gauge from the bar
    # front face, the origin; back end about flush). The pin is structure
    # (fixed, pressed in the bar's reamed bore); the wheel spins on its shank
    # (revolute).
    ax = place_component(
        adapter,
        "mg-wheel-axle",
        [WHEEL_X, WHEEL_BAR_Y, BAR_FRONT_Z],
        [-90.0, 0.0, 0.0],
        ROT_X_NEG90,
    )

    def _stack_part(stem: str, d: float) -> None:
        """A spacer/washer/nut on the pin at stack station d (mg_wheel_group):
        the part's local +Z axis (z 0..thickness, Front Plane at z 0) turned
        onto machine -Z by Ry(180), its back face at z BAR_FRONT_Z - d, fixed
        like the axle it sits on."""
        place_component(
            adapter,
            stem,
            [WHEEL_X, WHEEL_BAR_Y, BAR_FRONT_Z - d],
            [0.0, 180.0, 0.0],
            ROT_Y_180,
            label=f"{stem} d{d:.4g}",
        )

    _stack_part("mg-wheel-axle-spacer", SPACER_D)
    _stack_part("mg-vn-wheel-axle-back-washer", BACK_WASHER_D)
    wh = place_component(
        adapter,
        "mg-magnifying-wheel",
        [WHEEL_X, WHEEL_BAR_Y, WHEEL_MID_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
    )
    wh_o = component_origin(adapter, wh)
    # Revolute: radial coincident (wheel axis Z || axle stud Z) plus axial
    # distance(Front, |z|). Wheel spin is coupled to the lever via Wire 1 below.
    coincident_mate(
        adapter,
        named_ref(f"Axis1@{wh}", "AXIS"),
        named_ref(f"Axis1@{ax}", "AXIS"),
        label="magnifying-wheel pivot",
        verify=(wh, wh_o),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{wh}", "PLANE"),
        named_ref("Front Plane", "PLANE"),
        abs(wh_o[2]),
        label="magnifying-wheel axial",
        verify=(wh, wh_o),
    )
    # Brass drum pressed on the wheel's front spigot: rides the wheel.
    drum_target = [WHEEL_X, WHEEL_BAR_Y, DRUM_Z]
    drum = place_component(
        adapter,
        "mg-wheel-drum",
        drum_target,
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
    )
    lock_mate(
        adapter,
        named_ref(f"Front Plane@{drum}", "PLANE"),
        named_ref(f"Front Plane@{wh}", "PLANE"),
        label="wheel drum locked to the wheel",
    )
    # Front washer, nut and locknut close the stack at the set endshake.
    _stack_part("mg-vn-wheel-axle-front-washer", FRONT_WASHER_D)
    _stack_part("mg-vn-wheel-axle-nut", NUT_D)
    _stack_part("mg-vn-wheel-axle-nut", LOCKNUT_D)
    # --- amplification wire 1 (fixture -> drum) ------------------------------
    # Straight rest-pose run from the fixture spigot-groove front tangent to
    # the drum tangent (wraps implied). Part origin is the drum end, +Y toward
    # the hook.
    hw = place_component(
        adapter,
        "sh-vn-music-wire",
        list(HUB_WIRE_END),
        euler_from_rows(_HW_ROWS),
        _HW_ROWS,
        ground=False,
        configuration=LEVER_WIRE_CONFIGURATION,
        component_reference="LeverWire:1",
    )
    hw_o = component_origin(adapter, hw)
    # Articulated wire (locking it to the lever sweeps the hub tip ~10 mm off
    # the drum over ~1.6 deg rock): ball joint at the hook plus 0.25 mm
    # axis-axis stand-off to the drum. Reference points require GetCorresponding
    # (component_named_ref) because SelectByID2 does not resolve name@comp.
    coincident_mate(
        adapter,
        component_named_ref(hw, "HookPoint", "POINT"),
        component_named_ref(fixture, "HookAnchorPoint", "POINT"),
        label="lever-wire hook ball joint",
        verify=(hw, hw_o),
    )
    _assert_fixture_hook_anchor(adapter, fixture)
    distance_driver(
        adapter,
        component_named_ref(hw, "Axis1", "AXIS"),
        component_named_ref(wh, "Axis1", "AXIS"),
        _STANDOFF_R,
        label="lever-wire hub stand-off tangency",
        verify=(hw, hw_o),
    )
    # Residual wire DOF (swing and spin) recorded in the DOF manifest as freed
    # operational DOF. Swing pins hub-end depth (full wire lever arm, avoiding
    # the 0.74 deg plane-angle singularity caught 2026-07-05).
    distance_driver(
        adapter,
        component_named_ref(hw, "HubPoint", "POINT"),
        named_ref("Front Plane", "PLANE"),
        HUB_WIRE_END[2],  # signed (z < 0) so distance_driver seeds the side
        # and transient replay stays flip-free (abs() triggers error-47 recovery)
        label="lever-wire swing PARK driver (hub depth, freed in default build)",
        verify=(hw, hw_o),
        free_dof_key="wire_swing",
    )
    angle_driver(
        adapter,
        named_ref(f"Front Plane@{hw}", "PLANE"),
        named_ref("Right Plane", "PLANE"),
        _WIRE_SPIN_ANGLE,
        label="lever-wire spin PARK driver (freed in default build)",
        verify=(hw, hw_o),
        free_dof_key="wire_spin",
    )

    # Wire-1 coupling: wheel's WireYokePoint (drum pitch circle at wire
    # tangency) coincident to lever-wire Top plane (perpendicular to wire axis
    # at drum end; coplanar A1 route in sh_vn_music_wire_lever_geom). Ties
    # wheel rotation to lever travel along the wire; residual-free at rest pose.
    # Uses component_named_ref (GetCorresponding) because reference points do
    # not resolve via SelectByID2 name@comp strings.
    coincident_mate(
        adapter,
        component_named_ref(wh, "WireYokePoint", "POINT"),
        named_ref(f"Top Plane@{hw}", "PLANE"),
        label="WIRE1 yoke fixture->wheel",
        verify=(wh, wh_o),
    )
    assert_component_placed(adapter, wh, [WHEEL_X, WHEEL_BAR_Y, WHEEL_MID_Z], IDENTITY)
    assert_component_placed(adapter, drum, drum_target, IDENTITY)

    # Certify as-built DOF: three freed operational DOF (lever rock, wire swing
    # and spin). Both the yoke-coupled wheel and lock-mated bracket must read
    # under-constrained with them.
    assert_free_dof_necessity(
        adapter,
        3,
        required_stems=(
            "mg-magnifying-lever",
            "mg-magnifying-wheel",
            "sh-vn-music-wire",
            "mg-magnifying-bracket",
        ),
    )
    write_dof_manifest(ASM_NAME)
    check_no_interference(
        adapter,
        allowed_pairs=ALLOWED_PAIRS,
    )
    _author_axle_stack_reference(adapter)
    _author_lever_setting_reference(adapter, lever_name=ml, bracket_name=bracket)
    # Title-block properties for draw_mg_magnifier_assembly.py (BOM has no
    # material/finish columns; component drawings carry those).
    apply_custom_properties(
        adapter,
        {
            **assembly_title_properties(ASM_NAME),
            "Revision Description": "Initial release",
            "Material": "SEE COMPONENT DRAWINGS",
            "Material Specification": "SEE COMPONENT DRAWINGS",
            "Finish": "SEE COMPONENT DRAWINGS",
            "Quantity": "1",
            "Drawn By": DRAWN_BY,
        },
    )
    # Both drawing configurations own the explode and its native-verified
    # offset metadata. The drawing's simplified views consume those file-level
    # readbacks without activating a configuration on the released source.
    author_in_drawing_configurations(
        adapter,
        ASM_NAME,
        lambda configuration: create_mg_magnifier_explode(adapter, configuration),
    )
    # Keep the fitter projections independent of the saved machine-front views.
    # Only cameras change: +Y remains up and the physical front remains -Z.
    name_standard_views(
        adapter, views=stack_spec.DRAWING_STANDARD_VIEWS, label=ASM_NAME
    )
    remap_front_to_machine_front(adapter)
    artefacts = save_assembly_and_images(adapter, ASM_NAME)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

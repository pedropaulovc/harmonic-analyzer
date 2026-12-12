"""Assembly-only helpers: mates, drivers, component placement, health/
interference gates, assembly save/refresh. Imported only by the assembly
build scripts (never by a leaf part), so edits here never invalidate parts.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from contextlib import contextmanager
from enum import StrEnum
from typing import Any

import _telemetry
from _assembly_contract import AssemblyContract, assembly_contract
from _bore_axis import _MATE_TOL_MM
from _check import check, log
from _com import FULLY_CONSTRAINED, UNDER_CONSTRAINED, _early_bound, _read_member
from _component_order import by_name, natural_key
from _component_references import (
    bind_component_selectors,
    component_identity,
    semantic_reference_identity,
)
from _custom_properties import apply_custom_properties
from _part_properties import _SUMMARY_TITLE, apply_summary_info, title_block_properties
from _part_save import set_isometric_view
from _source_identity import BUILD_REVISION, _git_commit_year, _git_sha
from _paths import DEFAULT_VIEWS, OUT_PNG, OUT_SLDASM, OUT_SLDPRT
from _rebuild import _FEATURE_ERROR, active_configuration_name, whats_wrong
from _saved_display_data import assert_saved_display_data
from _simplified_identity import components_identity
from _simplified_names import (
    SIMPLIFIED_COMMENT,
    SIMPLIFIED_SUFFIX,
    is_simplified,
    simplified_comment,
    simplified_name,
)
from _visibility import assert_reference_geometry_hidden, blank_reference_geometry


ASSEMBLY_TITLE_MATERIAL = "SEE COMPONENT DRAWINGS"


def assembly_title_properties(assembly_name: str) -> dict[str, str]:
    """Return title-block properties for an assembly document.

    Assemblies carry the constant build revision (``DEV``), matching leaf parts
    so native assemblies and linked title blocks stay in lockstep; the release
    number is stamped only onto packaged copies (``package_native.py``).
    ``TOL_*`` rows use the contract's ``drawing_unit``.
    """
    contract = assembly_contract(assembly_name)
    return {
        "Title": assembly_name,
        "Number": contract.number,
        "Revision": BUILD_REVISION,
        "Generator": f"harmonic-analyzer @ {_git_sha()}",
        "COPYRIGHT_YEAR": _git_commit_year(),
        "Material Title": ASSEMBLY_TITLE_MATERIAL,
        **title_block_properties(unit=contract.drawing_unit),
    }


@_telemetry.traced("assembly.ensure_revision")
def _ensure_assembly_identity(adapter: Any, asm_name: str, model: Any = None) -> bool:
    """Restamp stale build Revision (``DEV``), frozen Number, and Material Title."""
    target = adapter.currentModel if model is None else model
    expected = BUILD_REVISION
    current = str(
        adapter._attempt(lambda: target.GetCustomInfoValue("", "Revision"), default="")
        or ""
    )
    changed = current != expected
    if changed:
        apply_custom_properties(adapter, {"Revision": expected}, model=target)
        _telemetry.event(
            "assembly.revision_restamped",
            previous=current,
            revision=expected,
        )
        log(f"assembly Revision {current!r} -> {expected}")

    number = assembly_contract(asm_name).number
    current_number = str(
        adapter._attempt(lambda: target.GetCustomInfoValue("", "Number"), default="")
        or ""
    )
    if current_number != number:
        apply_custom_properties(adapter, {"Number": number}, model=target)
        log(f"assembly Number {current_number!r} -> {number!r}")
        changed = True

    current_material = str(
        adapter._attempt(
            lambda: target.GetCustomInfoValue("", "Material Title"), default=""
        )
        or ""
    )
    if current_material != ASSEMBLY_TITLE_MATERIAL:
        apply_custom_properties(
            adapter, {"Material Title": ASSEMBLY_TITLE_MATERIAL}, model=target
        )
        log(f"assembly Material Title {current_material!r} -> {ASSEMBLY_TITLE_MATERIAL!r}")
        changed = True
    return changed


@_telemetry.traced("assembly.ensure_title")
def _ensure_assembly_title(adapter: Any, asm_name: str, model: Any = None) -> bool:
    """Restamp an assembly's document summary Title with its slug if stale.

    The drawing template's PART cell resolves the summary Title, and every
    sheet prints the slug (user ruling 2026-09-26).  Both save chokepoints call
    this beside ``_ensure_assembly_identity``, so a refresh restamps a file
    saved under an older title as surely as a full build stamps a new one.
    """
    target = _early_bound(adapter.currentModel if model is None else model, "IModelDoc2")
    current = str(
        adapter._attempt(lambda: target.SummaryInfo(_SUMMARY_TITLE), default="") or ""
    )
    if current == asm_name:
        return False
    apply_summary_info(adapter, title=asm_name, model=target)
    _telemetry.event("assembly.title_restamped", previous=current, title=asm_name)
    log(f"assembly summary Title {current!r} -> {asm_name!r}")
    return True


# Chain mesh is an assembly-only policy: a configuration names a tooth count,
# not a mounted wheel, and a loose spare can share the same configuration.
# Only the authored mount's root-world pose and selected configuration qualify;
# chain-carrying assemblies pass ``_chain_mounts.mounted_wheels()`` in so the
# cone line and channel table stay out of other assemblies' recipes.
_CHAIN_SPROCKET_PREFIXES = ("pd-transgear-removable",)
# Exact native member identities; Name2 basenames are allocator-controlled and
# cannot prove that an occurrence is a chain link.
_CHAIN_LINK_IDENTITIES = {
    ("sh-vn-chain-link", "InnerLink"): "InnerLink",
    ("sh-vn-chain-link", "OuterLink"): "OuterLink",
}


# COM readback tolerances (not manufacturing allowances): 0.00001 mm for the
# authored centre/band, 0.00000001 for a rigid unit-scale rotation.
_CHAIN_MOUNT_READBACK_MM = 1e-5
_CHAIN_MOUNT_READBACK_UNIT = 1e-8


def _chain_component_family(name: str, families: tuple[str, ...]) -> bool:
    """Match the actual leaf family, including qualified nested ``Name2``."""
    stem, separator, instance = name.rsplit("/", 1)[-1].rpartition("-")
    return (
        bool(separator)
        and stem in families
        and re.fullmatch(r"[1-9][0-9]*", instance) is not None
    )


def _is_chain_link(component: Any) -> bool:
    """Prove an installed link by its native file, member and semantic role."""
    try:
        component = _early_bound(component, "IComponent2")
        role = _CHAIN_LINK_IDENTITIES.get(component_identity(component))
        reference = str(component.ComponentReference or "")
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return False
    return role is not None and re.fullmatch(
        rf"{role}:[1-9][0-9]*", reference
    ) is not None


def _mounted_chain_sprocket(component: Any, configuration: str, mounts: Any) -> bool:
    """Prove one selected crank/knob mount, never infer a role from its suffix.

    ``component`` comes directly from the active root assembly's interference
    manager, not from a separately opened subassembly document. Its collapsed
    total transform therefore includes any nesting in HA; do not compose a
    parent again or fall back to a relative/identity transform on missing data.
    ``mounts`` is the caller's ``_chain_mounts.WheelMounts``; without one no
    contact is mesh.
    """
    if mounts is None:
        return False
    try:
        mounts.configuration_teeth(configuration)
        transform = _early_bound(component, "IComponent2").GetTotalTransform(False)
        if transform is None:
            return False
        values = tuple(
            float(value)
            for value in _early_bound(transform, "IMathTransform").ArrayData
        )
    except Exception:
        # An unmeasured pose is an unexpected contact, never intended mesh.
        return False
    if len(values) != 16 or not all(math.isfinite(value) for value in values):
        return False

    unit_tol = _CHAIN_MOUNT_READBACK_UNIT
    if abs(values[12] - 1.0) > unit_tol:
        return False
    rows = (values[0:3], values[3:6], values[6:9])
    for i in range(3):
        for j in range(i, 3):
            dot = sum(a * b for a, b in zip(rows[i], rows[j]))
            if abs(dot - (1.0 if i == j else 0.0)) > unit_tol:
                return False
    determinant = (
        values[0] * (values[4] * values[8] - values[5] * values[7])
        - values[1] * (values[3] * values[8] - values[5] * values[6])
        + values[2] * (values[3] * values[7] - values[4] * values[6])
    )
    if abs(determinant - 1.0) > unit_tol:
        return False
    if abs(values[6]) > unit_tol or abs(values[7]) > unit_tol:
        return False

    x, y, z = (value * 1000.0 for value in values[9:12])
    # The part's plate is local z=0..PLATE. Authored mounts place that origin
    # on the front face, with the rear face on the seat; Z spin is free, tilt
    # or reversal is not the same axial band (the stored spare is Rx(-90)).
    mm_tol = _CHAIN_MOUNT_READBACK_MM
    if (
        abs(z - mounts.band_front_z) > mm_tol
        or abs(z + values[8] * mounts.plate - mounts.seat_face_z) > mm_tol
    ):
        return False
    roles = mounts.roles
    mounted = [
        selected
        for centre, selected in roles
        if all(math.isfinite(value) for value in centre)
        and abs(x + centre[0]) <= mm_tol
        and abs(y - centre[1]) <= mm_tol
    ]
    # Check physical ambiguity before selection: even unequal selections must
    # not choose a role when the two centre readback windows coincide.
    return len(mounted) == 1 and configuration == mounted[0]


def insert_sketch_text(
    adapter: Any,
    text: str,
    x_mm: float,
    y_mm: float,
    *,
    height_mm: float,
    width_pct: int = 100,
    space_pct: int = 100,
    alignment: int = 0,
    label: str = "text",
) -> Any:
    """Insert sized sketch text into the open 2D sketch and return the ISketchText.

    Uses raw COM (``IModelDoc2::InsertSketchText`` plus ``GetTextFormat`` /
    ``CharHeight`` / ``SetTextFormat``) because the adapter has no text primitive.
    The caller opens the sketch before and runs ``exit_sketch`` +
    ``create_cut_extrude`` after.

    ``x_mm``/``y_mm`` are the insertion point in the Front-sketch frame (model X/Y).
    Without a guide curve SolidWorks ignores ``alignment`` and left-anchors the
    block, so callers precompute left X to center. ``height_mm`` is cap height;
    ``width_pct`` (6..1667) and ``space_pct`` scale glyph width and spacing.
    """
    model = adapter.currentModel
    sketch_mgr = adapter.currentSketchManager
    prev_add_to_db = bool(sketch_mgr.AddToDB)
    sketch_mgr.AddToDB = True
    try:
        sk_text = model.InsertSketchText(
            x_mm / 1000.0,
            y_mm / 1000.0,
            0.0,
            text,
            int(alignment),  # 0=left 1=centre 2=right 3=justified
            0,  # FlipDirection (guide-curve only)
            0,  # HorizontalMirror
            int(width_pct),  # WidthFactor %
            int(space_pct),  # SpaceBetweenChars %
        )
    finally:
        sketch_mgr.AddToDB = prev_add_to_db
    if sk_text is None:
        raise RuntimeError(
            f"insert_sketch_text {label!r}: InsertSketchText returned None"
        )
    fmt = _read_member(sk_text, "GetTextFormat")
    if fmt is None:
        raise RuntimeError(f"insert_sketch_text {label!r}: GetTextFormat returned None")
    fmt.CharHeight = height_mm / 1000.0  # ITextFormat.CharHeight is metres
    ok = adapter._attempt(lambda: sk_text.SetTextFormat(False, fmt), default=False)
    if not ok:
        raise RuntimeError(
            f"insert_sketch_text {label!r}: SetTextFormat returned False"
        )
    model.ClearSelection2(True)
    _telemetry.success(f"sketch text {label!r} h{height_mm:g} @ ({x_mm:g}, {y_mm:g})")
    return sk_text


def add_ellipse(
    adapter: Any,
    cx_mm: float,
    cy_mm: float,
    rx_mm: float,
    ry_mm: float,
    label: str = "ellipse",
) -> Any:
    """Add a full ellipse to the open 2D sketch; return the sketch segment.

    Raw-COM (``ISketchManager::CreateEllipse``: centre + a point on each axis,
    metres). ``rx_mm``/``ry_mm`` are the semi-axes along sketch X/Y. Inference is
    suppressed via ``AddToDB`` like the other raw draws here. Used for the
    nameplate's central cartouche oval (no ellipse primitive on the adapter).
    """
    sketch_mgr = adapter.currentSketchManager
    prev_add_to_db = bool(sketch_mgr.AddToDB)
    sketch_mgr.AddToDB = True
    try:
        seg = sketch_mgr.CreateEllipse(
            cx_mm / 1000.0,
            cy_mm / 1000.0,
            0.0,
            (cx_mm + rx_mm) / 1000.0,
            cy_mm / 1000.0,
            0.0,  # major-axis point (+X)
            cx_mm / 1000.0,
            (cy_mm + ry_mm) / 1000.0,
            0.0,  # minor-axis point (+Y)
        )
    finally:
        sketch_mgr.AddToDB = prev_add_to_db
    if seg is None:
        raise RuntimeError(f"add_ellipse {label!r}: CreateEllipse returned None")
    adapter.currentModel.ClearSelection2(True)
    _telemetry.success(
        f"ellipse {label!r} r({rx_mm:g}, {ry_mm:g}) @ ({cx_mm:g}, {cy_mm:g})"
    )
    return seg


def apply_component_color(
    adapter: Any,
    name: str,
    rgb: tuple[float, float, float],
) -> None:
    """Set per-instance component display color in an assembly.

    A part colour cannot tint one instance of a multi-config part differently
    from another: a per-config part colour loses to the part's material
    appearance, and a body colour is global to the part document. The component
    instance appearance sits above both and is per-occurrence, so the four
    muntz_yellow cone tip-gear instances tint without touching the brass part or
    the other 16 cone gears. It is also what the render pipeline reads
    (export_models comp_rgb -> IComponent2.GetMaterialPropertyValues2).

    Sets via IComponent2.SetMaterialPropertyValues2(values, swThisConfiguration,
    None) and asserts the readback (SW quantises to 8 bit/channel).
    """
    from solidworks_mcp.adapters.com_variant import double_array

    comp = _early_bound(adapter.currentModel, "IAssemblyDoc").GetComponentByName(name)
    if comp is None:
        raise RuntimeError(f"component not found for colour: {name!r}")
    # No flag: Set/GetMaterialPropertyValues2 take arguments, so late binding
    # dispatches them as methods unambiguously (issue #87).
    values = double_array([*rgb, 1.0, 1.0, 0.3, 0.31, 0.0, 0.0])
    # [R,G,B, ambient, diffuse, specular, shininess, transparency, emission]
    comp.SetMaterialPropertyValues2(values, 1, None)  # swThisConfiguration
    back_raw = adapter._attempt(
        lambda: comp.GetMaterialPropertyValues2(1, None), default=None
    )
    back = tuple(float(v) for v in (back_raw or ())[:3])
    if len(back) != 3 or any(abs(b - w) > 1 / 255 for b, w in zip(back, rgb)):
        raise RuntimeError(
            f"component colour readback mismatch on {name}: set {rgb}, got {back}"
        )
    adapter._attempt(lambda: adapter.currentModel.GraphicsRedraw2(), default=None)
    log(f"component colour {name}: {tuple(round(v, 3) for v in back)}")


def component_transform(adapter: Any, name: str) -> list[float]:
    """Return a component's ``Transform2`` ArrayData (rotation rows in
    [0:9], translation in metres in [9:12])."""
    component = _early_bound(adapter.currentModel, "IAssemblyDoc").GetComponentByName(
        name
    )
    if component is None:
        raise RuntimeError(f"component not found for transform readback: {name!r}")
    return [
        float(v)
        for v in _read_member(_read_member(component, "Transform2"), "ArrayData")
    ]


def world_point(adapter: Any, name: str, local_mm: list[float]) -> list[float]:
    """Map a component-local point (mm) to the assembly frame (mm).

    Uses the live ``Transform2`` ArrayData: world = local·R + t. Lets callers
    locate a named bore (its sketch-local centre) in the assembly after the
    component has been placed/mated, without re-deriving the mirror algebra.
    """
    a = component_transform(adapter, name)
    r, t = a[0:9], a[9:12]
    return [
        sum(local_mm[i] * r[i * 3 + k] for i in range(3)) + t[k] * 1000.0
        for k in range(3)
    ]


def component_origin(adapter: Any, name: str) -> list[float]:
    """A component's current origin (mm) in the assembly frame."""
    a = component_transform(adapter, name)
    return [a[9] * 1000.0, a[10] * 1000.0, a[11] * 1000.0]


def part_path(part: str) -> str:
    """Resolve ``<part>.SLDPRT`` under the part-output dir, or raise."""
    path = (OUT_SLDPRT / f"{part}.SLDPRT").resolve()
    if not path.exists():
        raise RuntimeError(
            f"missing part {path}; run build_{part.replace('-', '_')}.py first"
        )
    return str(path)


# As-authored pose ledger (2026-07-05): ``place_component`` and
# ``place_components_batch`` record every component's world position and
# rotation rows, and ``save_assembly_and_images`` re-verifies all of them after
# the final solve. Mid-build checks miss later re-solves that hop a distance
# branch (16T crank pinion floated ~200 mm) or spin a component about its origin
# (Codex, 2026-07-05). Builds never actuate freed DOF, so any drift is a defect.
_POSE_LEDGER: dict[str, tuple[list[float], list[float]]] = {}


def _ledger_record(name: str, position: list[float], rows: list[list[float]]) -> None:
    _POSE_LEDGER[name] = (list(position), [c for row in rows for c in row])


def _rebuilt_component_name(previous: str, current: str) -> str:
    """Keep the observed native occurrence and its pose witness across a rebuild."""
    if current == previous:
        return current
    _telemetry.event(
        "assembly.component_name.observed_change",
        previous_name=previous,
        current_name=current,
    )
    previous_parent, _, previous_leaf = previous.replace("\\", "/").rpartition("/")
    current_parent, _, current_leaf = current.replace("\\", "/").rpartition("/")
    previous_index = previous_leaf.rsplit("-", 1)[-1]
    current_index = current_leaf.rsplit("-", 1)[-1]
    if (
        not previous_index.isdigit()
        or previous_index != current_index
        or previous_parent != current_parent
    ):
        raise RuntimeError(
            f"rebuild changed native component index or scope: {previous!r} -> {current!r}"
        )
    if previous in _POSE_LEDGER:
        if current in _POSE_LEDGER:
            raise RuntimeError(f"component binding collides with pose ledger {current!r}")
        _POSE_LEDGER[current] = _POSE_LEDGER.pop(previous)
    return current


def reledger_to_solved(adapter: Any, name: str) -> None:
    """Re-anchor a placed component's pose-ledger entry to its current solved pose.

    Use for components whose final orientation is owned by a feature solved after
    placement (e.g., a chain-component-pattern seed pulled straight onto the wrap
    chord by its two pin axes), so ``assert_pose_ledger`` checks the intended
    post-feature pose instead of the placeholder.
    """
    array = component_transform(adapter, name)
    _ledger_record(
        name,
        [array[9] * 1000.0, array[10] * 1000.0, array[11] * 1000.0],
        [list(array[0:3]), list(array[3:6]), list(array[6:9])],
    )


def assert_pose_ledger(
    adapter: Any,
    tol_mm: float = 0.5,
    rot_tol: float = 1e-3,
) -> None:
    """Verify every ledger component still sits at its authored world pose."""
    offenders: list[str] = []
    for name, (expected, exp_rows) in _POSE_LEDGER.items():
        array = component_transform(adapter, name)
        actual = [array[9] * 1000.0, array[10] * 1000.0, array[11] * 1000.0]
        delta = max(abs(a - e) for a, e in zip(actual, expected, strict=True))
        if delta > tol_mm:
            offenders.append(
                f"{name}: {[round(v, 2) for v in actual]} != authored "
                f"{[round(v, 2) for v in expected]} (drift {delta:.2f})"
            )
            continue
        rot_drift = max(abs(a - e) for a, e in zip(array[0:9], exp_rows, strict=True))
        if rot_drift > rot_tol:
            offenders.append(
                f"{name}: rotation {[round(v, 4) for v in array[0:9]]} != "
                f"authored {[round(v, 4) for v in exp_rows]} "
                f"(drift {rot_drift:.4f})"
            )
    n = len(_POSE_LEDGER)
    _POSE_LEDGER.clear()
    if offenders:
        raise RuntimeError(
            f"pose ledger: {len(offenders)} component(s) drifted from the "
            "authored pose after the final solve:\n  " + "\n  ".join(offenders)
        )
    _telemetry.success(f"pose ledger: all {n} placed components at authored pose")


def assert_component_placed(
    adapter: Any,
    name: str,
    origin_mm: list[float],
    rotation_rows: list[list[float]] | None = None,
    tol_mm: float = 0.5,
) -> None:
    """Assert a component sits at ``origin_mm`` with the given rotation.

    ``rotation_rows`` are the images of the component X/Y/Z axes in assembly
    space (``Transform2`` rows). Catches both wrong-side distance-mate flips
    (translation) and silent 180-degree plane-mate flips (rotation).
    """
    array = component_transform(adapter, name)
    actual = [array[9] * 1000.0, array[10] * 1000.0, array[11] * 1000.0]
    deltas = [abs(a - e) for a, e in zip(actual, origin_mm, strict=True)]
    if max(deltas) > tol_mm:
        raise RuntimeError(
            f"{name}: origin {actual} != expected {origin_mm} (tol {tol_mm} mm)"
        )
    if rotation_rows is not None:
        flat = [c for row in rotation_rows for c in row]
        drift = max(abs(a - e) for a, e in zip(array[0:9], flat, strict=True))
        if drift > 1e-3:
            raise RuntimeError(
                f"{name}: rotation {array[0:9]} != expected {flat} (drift {drift:.4f})"
            )
    _telemetry.success(f"{name} placed at {[round(v, 3) for v in actual]}")


def named_ref(name: str, entity_type: str) -> Any:
    """A ``MateEntityRef`` selecting an entity by qualified name."""
    from solidworks_mcp.adapters.base import MateEntityRef

    return MateEntityRef(entity_type=entity_type, name=name)


@contextmanager
def suspend_automatic_assembly_rebuilds(adapter: Any):
    """Defer automatic root-assembly rebuilds across a mutation batch.

    SOLIDWORKS' unusually named ``IAssemblyDoc.EnableAssemblyRebuild`` is
    ``True`` when automatic rebuilding is *suspended*.  Restore the caller's
    state even when a COM write fails; the caller remains responsible for one
    explicit closing solve after the complete batch.
    """
    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    previous = bool(_read_member(assembly, "EnableAssemblyRebuild"))
    assembly.EnableAssemblyRebuild = True
    try:
        yield
    finally:
        assembly.EnableAssemblyRebuild = previous


def component_named_ref(
    component: str,
    name: str,
    entity_type: str = "AXIS",
) -> Any:
    """A ``MateEntityRef`` selecting a named reference feature inside a nested
    component via ``IComponent2.GetCorresponding``.

    ``component`` is the slash path ``"sub/part"`` (e.g.
    ``"channel-1/connecting-rod-1"``); ``name`` is the part-local named feature
    (e.g. ``"Axis1"``). This is the depth-2-safe selection path: a hand-built
    ``Axis1@part@sub@title`` string resolves one level deep but returns False
    for a part nested in a flexible subassembly, whereas the adapter maps the
    base ``IFeature`` through the component's ``GetCorresponding`` (depth-
    agnostic, mirror-safe, ~600x faster than a cylindrical-face walk). See the
    phase-f-motion-study memory + PR #64.
    """
    from solidworks_mcp.adapters.base import MateEntityRef

    return MateEntityRef(entity_type=entity_type, component=component, name=name)


def bore_axis_ref(point_mm: list[float], entity_type: str = "FACE") -> Any:
    """A ``MateEntityRef`` selecting a cylindrical face/axis by a point on it.

    ``point_mm`` is in the final (mirrored) machine frame (the same frame the
    component occupies after :func:`place_component`), so concentric /
    coincident selections land on the as-built geometry. Use a point on the
    bore wall at mid-depth; ``entity_type="AXIS"`` with a name is the fallback
    when no stable face point exists.
    """
    from solidworks_mcp.adapters.base import MateEntityRef

    return MateEntityRef(entity_type=entity_type, point=list(point_mm))


def _add_mate(
    adapter: Any,
    kind: str,
    entities: list[Any],
    *,
    distance: float = 0.0,
    angle: float = 0.0,
    alignment: str = "closest",
    lock_rotation: bool = False,
    gear_ratio: Iterable[float] | None = None,
    pinion_pitch_diameter: float = 0.0,
    rack_travel_per_revolution: float = 0.0,
    flip: bool = False,
) -> Any:
    from solidworks_mcp.adapters.base import AddMateParameters

    return adapter.add_mate(
        AddMateParameters(
            mate_type=kind,
            entities=entities,
            alignment=alignment,
            flip=flip,
            distance=abs(distance),
            angle=angle,
            lock_rotation=lock_rotation,
            gear_ratio=list(gear_ratio) if gear_ratio else [],
            pinion_pitch_diameter=pinion_pitch_diameter,
            rack_travel_per_revolution=rack_travel_per_revolution,
        )
    )


def _mate_hard_error(adapter: Any, name: str) -> int:
    """Return the mate feature's hard ``swFeatureError_e`` code (0 if clean or warning).

    SolidWorks can create a mate in an error state (e.g., 47, "dimension flipped")
    without moving the part, which motion readback misses (magnifier wire-swing
    park replay, 2026-07-05). Warnings stay tolerated.
    """
    if not name:
        return 0
    model = _early_bound(
        adapter.currentModel, "IAssemblyDoc"
    )  # IAssemblyDoc for FeatureByName (same dispatch)
    feat = adapter._attempt(lambda: model.FeatureByName(name), default=None)
    if feat is None:
        return 0
    # Early-bound IFeature::GetErrorCode2 returns the [out] IsWarning in the tuple
    # (code, is_warning); pass nothing and consume the tuple. The old byref-VARIANT
    # arg is a dynamic-dispatch idiom; under InvokeTypes the call returns the tuple
    # regardless, so int(result) would crash on it.
    feat = _early_bound(feat, "IFeature")
    result = adapter._attempt(lambda: feat.GetErrorCode2(), default=None)
    if not result:
        return 0
    code = int(result[0] or 0)
    if code and bool(result[1]):
        return 0
    return code


# Deterministic flip seeding for distance drivers: ``flip = (signed < 0)``
# picks the correct side for most mates in one solve. Signatures whose default
# plane normal opposes the datum live in the assembly's contract
# (``flip_invert`` in ``cad/config/assemblies/<stem>.yaml``) and XOR that rule.
# Contracts are per assembly (shared signatures appear in each querying file;
# the reverted #193 disjoint split starved drive-train). ``_mate`` fails loud on
# a miss, and ``audit_flip_seeds`` warns on unused contract entries at save time.
_ACTIVE_CONTRACT: AssemblyContract | None = None
# signature (+ orientation suffix) -> whether it was inverted, this build.
_SEED_QUERIES: dict[str, bool] = {}


def activate_assembly_contract(stem: str) -> AssemblyContract:
    """Select the contract of the dashed assembly ``stem`` for this process.

    Every ``build_<stem>_assembly.build()`` calls this first, with its own stem
    (``check:recipe`` pins that), because dodo narrows the assembly's recipe to
    that contract file. Resets the seed-query record so a multi-build process
    never leaks one assembly's audit into the next."""
    global _ACTIVE_CONTRACT
    _ACTIVE_CONTRACT = assembly_contract(stem)
    _SEED_QUERIES.clear()
    return _ACTIVE_CONTRACT


def _active_contract() -> AssemblyContract:
    if _ACTIVE_CONTRACT is None:
        raise RuntimeError(
            "no active assembly contract: call activate_assembly_contract("
            "'<dashed-stem>') at the top of the build before authoring drivers"
        )
    return _ACTIVE_CONTRACT


def _contract_location() -> str:
    """Where a seed for the current process lives, for error messages."""
    if _ACTIVE_CONTRACT is None:
        return "the building assembly's cad/config/assemblies/<stem>.yaml"
    return f"cad/config/assemblies/{_ACTIVE_CONTRACT.path.name}"


def allowed_free_stems(stem: str) -> tuple[str, ...]:
    """Return the under-constrained families the dashed assembly ``stem`` may
    ship with. Shared by incremental refresh and verify:soundness so neither
    path can save or approve a stray freedom the other rejects."""
    return assembly_contract(stem).allowed_free_stems


def audit_flip_seeds(asm_name: str) -> None:
    """End-of-build seed audit: prove this build's contract against the
    signatures its drivers actually queried.

    Raises if the active contract is not ``asm_name``'s (the recipe would not
    carry the file the seeds came from). Logs every queried signature with its
    polarity (the empirical per-assembly mapping, visible in the task log)
    and warns (plus a ``flip_seeds.dead`` span event) on contract entries no
    mate queried, so dead seeds cannot silently accumulate. A queried signature
    that seeded the wrong side never reaches here: ``_mate`` raises on the miss.
    """
    contract = _active_contract()
    if contract.stem != asm_name:
        raise RuntimeError(
            f"{asm_name}: active assembly contract is {contract.stem!r}; the "
            f"build must activate_assembly_contract({asm_name!r})"
        )
    inverted = sorted(sig for sig, inv in _SEED_QUERIES.items() if inv)
    dead = sorted(contract.flip_invert - _SEED_QUERIES.keys())
    _telemetry.event(
        "flip_seeds.audit",
        assembly=asm_name,
        queried=sorted(_SEED_QUERIES),
        inverted=inverted,
        dead=dead,
    )
    _telemetry.success(
        f"flip-seed audit ({asm_name}): {len(_SEED_QUERIES)} signature(s) queried,"
        f" {len(inverted)} inverted {inverted}; plain sign rule"
        f" {sorted(sig for sig, inv in _SEED_QUERIES.items() if not inv)}"
    )
    if not dead:
        return
    _telemetry.event("flip_seeds.dead", assembly=asm_name, dead=dead)
    _telemetry.warn(
        f"flip-seed audit ({asm_name}): {len(dead)} flip_invert entr(y/ies) no"
        f" mate queried -- dead seed(s), drop from {_contract_location()}: {dead}"
    )


def _flip_sig(label: str) -> str:
    """Canonical, index- and coordinate-free signature of a driver ``label``.

    Strips volatile per-instance parts (``-> x,y`` target, ``d=<dist>``, and
    digit-bearing tokens like ``-7``, ``ch16``, ``T120``, ``J4``), leaving the
    structural descriptor (e.g. ``"spring hook datum y"``) shared across pattern
    instances. Keys the contract's ``flip_invert`` using the same transform as
    mined flip logs.
    """
    s = re.sub(r"\s*->.*$", "", label)
    s = re.sub(r"\bd=[+-]?[0-9.]+", "", s)
    s = re.sub(r"\b\w*\d\w*\b", " ", s)
    s = re.sub(r"[-\s]+", " ", s).strip()
    return s


def _orient_suffix(adapter: Any, comp_name: str) -> str:
    """Orientation fingerprint of a component, disambiguating a flip signature.

    A fixed rotation flips a part's plane normals (e.g. the north arbor pedestal
    is the south casting rotated 180 deg about Y, inverting its X/Z normals), so
    siblings sharing a :func:`_flip_sig` need opposite flips. Appends ``@<signs>``
    from the rotation-matrix diagonal (omitted for identity ``ppp``; ry180 is
    ``npn``) so identically oriented instances share one entry while rotated or
    mirrored twins get separate ones. Empty if ``comp_name`` is empty.
    """
    if not comp_name:
        return ""
    xf = component_transform(adapter, comp_name)
    signs = "".join("n" if xf[i] < -1e-6 else "p" for i in (0, 4, 8))
    return "" if signs == "ppp" else " @" + signs


def _seed_flip(label: str, signed: float, suffix: str = "") -> bool:
    """Return the first-solve side for a distance driver: ``(signed < 0)`` XOR
    the reference's polarity in the active assembly contract. ``suffix`` is the
    caller's orientation fingerprint (:func:`_orient_suffix`) to separate rotated
    or mirrored siblings. Records the query for :func:`audit_flip_seeds`."""
    sig = _flip_sig(label) + suffix
    inverted = sig in _active_contract().flip_invert
    _SEED_QUERIES[sig] = inverted
    return (signed < 0.0) ^ inverted


def witness_from_ledger(comp_name: str, local_mm: list[float]) -> list[float]:
    """Return the authored world position (mm) of a component-local point from the
    pose ledger. Because components are inserted on-solution, this gives the
    target for an off-origin mate witness (issue #154). Raises if the component
    was not placed through :func:`place_component` or :func:`place_components_batch`.
    """
    if comp_name not in _POSE_LEDGER:
        raise RuntimeError(
            f"witness_from_ledger: {comp_name!r} has no pose-ledger entry -- "
            "witness points require a component placed on-solution"
        )
    pos, rows = _POSE_LEDGER[comp_name]
    return [
        sum(local_mm[i] * rows[i * 3 + k] for i in range(3)) + pos[k] for k in range(3)
    ]


def _mate(
    adapter: Any,
    label: str,
    kind: str,
    entities: list[Any],
    *,
    verify: tuple[str, list[float]] | None = None,
    witness: tuple[list[float], list[float]] | None = None,
    flip: bool = False,
    **kw: Any,
) -> Any:
    """Add a mate, ``check`` it, and raise on a wrong-side flip when ``verify`` is set.

    ``verify=(comp_name, target_origin_mm)`` checks that the component origin
    stays within ``_MATE_TOL_MM`` after solving and that ``_mate_hard_error`` is 0
    (SolidWorks can create a wrong-side mate in error state without moving the part).

    ``witness=(local_mm, expected_world_mm)`` (issue #154; requires ``verify``)
    checks an off-origin point for angle/parallel mates whose rotation axis passes
    through the component origin.

    ``flip`` seeds the solve side deterministically (:func:`_seed_flip`). A miss
    raises with the exact ``flip_invert`` signature to toggle instead of reflips.
    """
    if witness is not None and verify is None:
        raise RuntimeError(f"{label!r}: witness requires verify (the component name)")
    # Span every mate here so the build waterfall stays contiguous. Use the
    # caller's descriptive ``label`` as the span name and keep ``kind`` as an attribute.
    with _telemetry.span(label, kind=kind, label=label) as msp:
        res = check(label, _add_mate(adapter, kind, entities, flip=flip, **kw))
        err = _mate_hard_error(adapter, res.get("name", ""))
        if verify is None and not err:
            return res
        moved = 0.0
        comp_name: str | None = None
        target_origin: list[float] = []
        if verify is not None:
            comp_name, target_origin = verify
            array = component_transform(adapter, comp_name)
            moved = max(abs(array[9 + i] * 1000.0 - target_origin[i]) for i in range(3))
        w_moved = 0.0
        if witness is not None and comp_name:
            w_local, w_expected = witness
            w_actual = world_point(adapter, comp_name, list(w_local))
            w_moved = max(abs(a - e) for a, e in zip(w_actual, w_expected, strict=True))
        if moved <= _MATE_TOL_MM and w_moved <= _MATE_TOL_MM and not err:
            return res
        if w_moved > _MATE_TOL_MM >= moved and not err:
            # Origin held but witness moved: solved the opposite branch about an
            # axis through the component origin (#154).
            msp.set_attribute("witness_miss", True)
            _telemetry.event(
                "mate.witness_miss", label=label, moved_mm=round(w_moved, 3)
            )
            raise RuntimeError(
                f"witness MISS: {label!r} solved the WRONG branch -- the witness"
                f" point drifted {w_moved:.2f} mm from its authored pose while the"
                f" component origin held (origin on the mate axis). The intended"
                f" branch is no longer pinned by the mate graph: fix the mate's"
                f" angle/alignment or restore the ordering that pinned it."
            )
        msp.set_attribute("flip_miss", True)
        # Mate landed on the wrong side (deterministic seeding bug): record the
        # event and raise with the exact contract signature to toggle.
        _telemetry.event(
            "mate.flip_miss", label=label, moved_mm=round(moved, 3), error=err
        )
        _seed_sig = _flip_sig(label) + (
            _orient_suffix(adapter, comp_name) if comp_name else ""
        )
        raise RuntimeError(
            f"flip-seed MISS: {label!r} landed on the WRONG side"
            f" (off by {moved:.2f} mm, error={err}). The correct side is"
            f" DETERMINISTIC -- seed it: toggle sig {_seed_sig!r} in"
            f" flip_invert (add it if absent, remove it if present) in"
            f" {_contract_location()}, then rebuild. It XORs the sign rule for"
            f" this reference so the mate lands on-target in ONE solve. Do NOT"
            f" rely on a runtime reflip -- there is none any more."
        )


def plane_distance_mate(
    adapter: Any,
    comp_name: str,
    comp_plane: str,
    base_plane: str,
    base_name: str,
    distance: float,
    target_origin: list[float],
) -> Any:
    """Place ``comp_plane`` at a signed offset from ``base_plane``, flip-free.

    Grounds a part against the assembly's origin-fixed ``base_name`` principal
    planes. For non-zero ``distance``, creates a hidden offset reference plane
    along ``base_plane`` (sign alone picks the side) and mates ``comp_plane``
    coincident to it; for ``distance == 0``, mates coincident directly to
    ``base_plane@base_name``. ``target_origin`` feeds the readback guard in
    :func:`coincident_mate`.
    """
    label = f"mate {comp_plane}@{comp_name} <-> {base_plane}@{base_name} d={distance:g}"
    if abs(distance) <= 1e-9:
        target_ref = named_ref(f"{base_plane}@{base_name}", "PLANE")
    else:
        from solidworks_mcp.adapters.base import CreatePlaneParameters

        plane = check(
            f"create_plane {base_plane}{distance:+g} for {comp_name}",
            adapter.create_plane(
                CreatePlaneParameters(
                    mode="offset", base_plane=base_plane, offset=distance
                )
            ),
        )
        plane_name = getattr(plane, "name", plane)
        # Hidden at creation: the mate selects it by name, and a shown plane
        # prints in the assembly's renders.
        blank_reference_geometry(adapter, ((plane_name, "PLANE"),))
        target_ref = named_ref(plane_name, "PLANE")
    return coincident_mate(
        adapter,
        named_ref(f"{comp_plane}@{comp_name}", "PLANE"),
        target_ref,
        label=label,
        verify=(comp_name, target_origin),
    )


def concentric_mate(
    adapter: Any,
    ref_a: Any,
    ref_b: Any,
    *,
    lock_rotation: bool = False,
    alignment: str = "closest",
    label: str = "concentric",
    verify: tuple[str, list[float]] | None = None,
) -> Any:
    """Concentric (coaxial) mate; ``lock_rotation`` removes the spin DOF too."""
    return _mate(
        adapter,
        label,
        "concentric",
        [ref_a, ref_b],
        lock_rotation=lock_rotation,
        alignment=alignment,
        verify=verify,
    )


def coincident_mate(
    adapter: Any,
    ref_a: Any,
    ref_b: Any,
    *,
    alignment: str = "closest",
    label: str = "coincident",
    verify: tuple[str, list[float]] | None = None,
) -> Any:
    """Coincident mate between two faces / planes / points."""
    return _mate(
        adapter,
        label,
        "coincident",
        [ref_a, ref_b],
        alignment=alignment,
        verify=verify,
    )


def parallel_mate(
    adapter: Any,
    ref_a: Any,
    ref_b: Any,
    *,
    alignment: str = "closest",
    label: str = "parallel",
    verify: tuple[str, list[float]] | None = None,
    witness_local: list[float] | None = None,
) -> Any:
    """Parallel mate between two planes or faces; pins one rotational DOF.

    Pins spin on a concentric or collinear solid without forcing planes flush.
    ``witness_local`` (issue #154) is a component-local point off the rotation
    axis for a ``verify`` component whose origin lies on it; its expected world
    position comes from the pose ledger.
    """
    witness = None
    if witness_local is not None:
        if verify is None:
            raise RuntimeError(f"{label!r}: witness_local requires verify")
        witness = (list(witness_local), witness_from_ledger(verify[0], witness_local))
    return _mate(
        adapter,
        label,
        "parallel",
        [ref_a, ref_b],
        alignment=alignment,
        verify=verify,
        witness=witness,
    )


def distance_driver(
    adapter: Any,
    ref_a: Any,
    ref_b: Any,
    distance: float,
    *,
    label: str = "",
    verify: tuple[str, list[float]] | None = None,
    free_dof_key: str | None = None,
    flip: bool | None = None,
) -> Any:
    """Distance mate driving one slide DOF.

    ``distance`` is signed: its magnitude sets the gap and its sign selects the
    side via :func:`_seed_flip` (override with an explicit ``flip``). Passing
    ``free_dof_key`` skips authoring the mate so the slide stays free and
    records the resolved spec into the DOF manifest for ``verify:kinematics``.
    """
    label = label or f"distance driver d={distance:g}"
    if flip is None:
        comp = verify[0] if verify else ""
        flip = _seed_flip(label, distance, _orient_suffix(adapter, comp))
    return _driver_or_record(
        adapter,
        "distance",
        ref_a,
        ref_b,
        label=label,
        verify=verify,
        free_dof_key=free_dof_key,
        flip=flip,
        distance=abs(distance),
    )


def angle_driver(
    adapter: Any,
    ref_a: Any,
    ref_b: Any,
    angle: float,
    *,
    label: str = "",
    verify: tuple[str, list[float]] | None = None,
    free_dof_key: str | None = None,
    witness_local: list[float] | None = None,
) -> Any:
    """Angle mate driving one rotational DOF.

    Passing ``free_dof_key`` skips authoring the mate so the rotation stays free
    and records the spec into the DOF manifest (see :func:`distance_driver`).
    ``witness_local`` (issue #154) is a component-local point off the rotation
    axis to separate the two angle-mate leans when the component origin lies on
    the axis; its pose-ledger world position is checked at build and recorded
    for transient replay.
    """
    label = label or f"angle driver a={angle:g}"
    witness = None
    if witness_local is not None:
        if verify is None:
            raise RuntimeError(f"{label!r}: witness_local requires verify")
        witness = (list(witness_local), witness_from_ledger(verify[0], witness_local))
    return _driver_or_record(
        adapter,
        "angle",
        ref_a,
        ref_b,
        label=label,
        verify=verify,
        free_dof_key=free_dof_key,
        witness=witness,
        angle=angle,
    )


def spin_driver(
    adapter: Any,
    off_axis_ref: Any,
    pivot_xy: tuple[float, float],
    target_xy: tuple[float, float],
    *,
    label: str = "",
    verify: tuple[str, list[float]] | None = None,
    free_dof_key: str | None = None,
) -> Any:
    """Pin a revolute's spin via the distance from an off-pivot bore to a plane.

    Avoids plane-plane angle mates, which fail when mirrored parts flip plane
    normals. Locks whichever coordinate of ``off_axis_ref`` (a Z-parallel named
    ``AXIS``) has higher rotation sensitivity: ``y`` to ``Top Plane`` when
    ``|Δx| >= |Δy|`` (Δ = ``target_xy - pivot_xy``), else ``x`` to ``Right Plane``.
    ``free_dof_key`` forwards to :func:`distance_driver` so the resolved plane
    and target distance are recorded into the DOF manifest instead of authored.
    """
    dx = target_xy[0] - pivot_xy[0]
    dy = target_xy[1] - pivot_xy[1]
    if abs(dx) >= abs(dy):
        plane, target = "Top Plane", target_xy[1]
    else:
        plane, target = "Right Plane", target_xy[0]
    label = label or f"spin driver via {plane} d={abs(target):g}"
    return distance_driver(
        adapter,
        off_axis_ref,
        named_ref(plane, "PLANE"),
        target,  # signed: distance_driver uses the sign to seed the seat side
        # (passing abs() broke rod_swing replay seeding by 108.95 mm, 2026-07-05).
        label=label,
        verify=verify,
        free_dof_key=free_dof_key,
    )


def tangent_mate(
    adapter: Any,
    ref_a: Any,
    ref_b: Any,
    *,
    alignment: str = "closest",
    label: str = "tangent",
    verify: tuple[str, list[float]] | None = None,
) -> Any:
    """Tangent mate (e.g. an amplitude-bar notch riding a rocker arc)."""
    return _mate(
        adapter,
        label,
        "tangent",
        [ref_a, ref_b],
        alignment=alignment,
        verify=verify,
    )


def lock_mate(
    adapter: Any, ref_a: Any, ref_b: Any, *, label: str = "lock"
) -> Any:
    """Lock mate: rigidly fix two components' relative pose (e.g. crank parts)."""
    return _mate(adapter, label, "lock", [ref_a, ref_b])


def _set_component_reference(component: Any, reference: str) -> str:
    component = _early_bound(component, "IComponent2")
    expected = semantic_reference_identity(f"@{reference}")
    actual = component_identity(component)
    if expected is None or actual != expected:
        raise RuntimeError(
            f"reference {reference!r} requires {expected!r}, not {actual!r}"
        )
    name = str(component.Name2)
    with _telemetry.span(
        "assembly.component_reference.read", component=name, reference=reference
    ):
        current_reference = str(component.ComponentReference or "")
    _telemetry.event(
        "assembly.component_reference.observed",
        component=name,
        reference=current_reference,
        requested_reference=reference,
    )
    if current_reference != reference:
        with _telemetry.span(
            "assembly.component_reference.write",
            component=name,
            reference=reference,
            previous_reference=current_reference,
        ):
            component.ComponentReference = reference
    with _telemetry.span(
        "assembly.component_reference.readback", component=name, reference=reference
    ):
        if str(component.ComponentReference or "") != reference:
            raise RuntimeError(f"component reference {reference!r} did not persist")
    with _telemetry.span(
        "assembly.component_name.readback", component=name, phase="after_reference"
    ):
        actual_name = str(component.Name2)
        if actual_name != name:
            raise RuntimeError(
                f"component reference {reference!r} changed native name "
                f"{name!r} to {actual_name!r}"
            )
    return name


def _component_reference_selector(name: str, reference: str) -> str:
    parent, separator, _leaf = name.replace("\\", "/").rpartition("/")
    return f"{parent}/@{reference}" if separator else f"@{reference}"


@_telemetry.traced("assembly.set_component_reference", label_param="reference")
def set_component_reference(
    adapter: Any,
    name: str,
    reference: str,
    *,
    rebuild: bool = True,
) -> str:
    """Assign a shared member's role-local reference, returning its live name.

    Native names are selection addresses, never semantic display aliases.
    Pattern callers assign every member with ``rebuild=False``, then force one
    rebuild and resolve all references again. A seed's inherited reference is
    never evidence that its generated occurrences have unique references.
    """
    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    component = assembly.GetComponentByName(name)
    if component is None:
        raise RuntimeError(f"component not found for reference {reference!r}: {name!r}")
    result = _set_component_reference(component, reference)
    if rebuild:
        model = _early_bound(adapter.currentModel, "IModelDoc2")
        if not model.ForceRebuild3(False):
            raise RuntimeError(f"rebuilding component reference {reference!r} failed")
        selector = _component_reference_selector(result, reference)
        resolved = bind_component_selectors(model, (selector,))[selector]
        result = _rebuilt_component_name(result, resolved)
    return result


def _inserted_configuration(part: str, configuration: str) -> str:
    """An omitted shared selection permits only a uniform Default part."""
    return configuration or ("Default" if part.casefold().startswith("sh-vn-") else "")


def place_component(
    adapter: Any,
    part: str,
    position: list[float],
    rotation: list[float],
    rows: list[list[float]],
    *,
    ground: bool = True,
    configuration: str = "",
    component_reference: str = "",
    label: str = "",
) -> str:
    """Insert a part at its machine-frame transform and verify placement.

    ``position``/``rotation``/``rows`` are in machine coordinates (crank at -X,
    output side at -Z, #151). ``ground=True`` fixes structural parts;
    ``ground=False`` leaves moving parts free for mates. ``configuration`` picks
    a part configuration (omitting it on a shared vendor part permits only
    native ``Default``). Parts are inserted on-solution so mate readback holds.
    """
    from solidworks_mcp.adapters.base import (
        ComponentRefParameters,
        InsertComponentParameters,
    )

    label = label or part
    expected_configuration = _inserted_configuration(part, configuration)
    # One span per component covering insert, optional fix, and placement assert.
    with _telemetry.span(
        f"part {label}",
        part=part,
        ground=ground,
        configuration=configuration or "default",
    ) as psp:
        path = (OUT_SLDPRT / f"{part}.SLDPRT").resolve()
        if not path.exists():
            raise RuntimeError(
                f"missing part {path}; run build_{part.replace('-', '_')}.py first"
            )
        data = check(
            f"insert {label} @ ({position[0]:.2f}, {position[1]:.2f}, {position[2]:.2f})",
            adapter.insert_component(
                InsertComponentParameters(
                    file_path=str(path),
                    position=position,
                    rotation=rotation,
                    configuration=configuration,
                )
            ),
        )
        name = data["name"]
        if expected_configuration or component_reference:
            assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
            component = assembly.GetComponentByName(name)
            if component is None:
                raise RuntimeError(f"inserted component not found: {name!r}")
            actual_configuration = str(component.ReferencedConfiguration or "")
            if (
                expected_configuration
                and actual_configuration != expected_configuration
            ):
                raise RuntimeError(
                    f"{label}: selected configuration {actual_configuration!r}, "
                    f"expected {expected_configuration!r}"
                )
            if component_reference:
                name = set_component_reference(adapter, name, component_reference)
            elif configuration:
                model = _early_bound(adapter.currentModel, "IModelDoc2")
                if not model.EditRebuild3():
                    raise RuntimeError(f"{label}: configuration rebuild failed")
                name = _rebuilt_component_name(name, str(component.Name2))
            component = assembly.GetComponentByName(name)
            if component is None:
                raise RuntimeError(f"rebuilt component not found: {name!r}")
        psp.set_attribute("component", name)
        if ground and not data.get("fixed"):
            check(
                f"fix {label}",
                adapter.fix_component(ComponentRefParameters(name=name)),
            )
        if (
            expected_configuration
            and str(component.ReferencedConfiguration or "") != expected_configuration
        ):
            raise RuntimeError(
                f"{label}: rebuild changed the selected member; "
                f"expected {expected_configuration!r}"
            )
        assert_component_placed(adapter, name, position, rows)
        _ledger_record(name, position, rows)
        return name


def _placement_transform(
    rows: list[list[float]], position_mm: list[float]
) -> list[float]:
    """Return the 16-double ``IMathTransform`` for ``rows`` and ``position_mm``.

    Matches SolidWorks ``Transform2.ArrayData`` layout: 3x3 rotation row-major
    in [0:9], translation in metres in [9:12], scale 1.0 at [12], three trailing
    zeros.
    """
    flat_rows = [c for row in rows for c in row]
    return [
        *flat_rows,
        position_mm[0] / 1000.0,
        position_mm[1] / 1000.0,
        position_mm[2] / 1000.0,
        1.0,
        0.0,
        0.0,
        0.0,
    ]


def place_components_batch(
    adapter: Any,
    specs: list[dict[str, Any]],
    *,
    label: str = "batch",
) -> list[str]:
    """Insert multiple components in one ``AddComponents3`` call and fix grounded ones.

    Fast COM path for repeated grounded parts (cosmetic springs, bushings); moving
    parts use :func:`place_component`. Each ``spec`` dict takes ``part``,
    ``position`` (mm), ``rows``, optional ``rotation``, ``ground`` (default True),
    ``configuration``, ``component_reference``, and optional ``label``.

    Matches returned components to specs bijectively by origin (tolerating
    reordering), verifies translation, rotation, and configuration/reference
    after rebuild, fixes grounded parts via ``Select2`` + one ``FixComponent``,
    and returns ``Name2`` in ``specs`` order.
    """
    import pythoncom
    from win32com.client import VARIANT

    if not specs:
        return []

    names: list[str] = []
    transforms: list[float] = []
    finals: list[list[float]] = []  # final machine-frame origin per spec, mm
    expected_rows: list[list[float]] = []  # final rotation, flat 9, per spec
    grounds: list[bool] = []
    for spec in specs:
        part = spec["part"]
        position = list(spec["position"])
        rows = [list(r) for r in spec["rows"]]
        names.append(str(part_path(part)))  # raises if the .SLDPRT is missing
        transforms.extend(_placement_transform(rows, position))
        finals.append(position)
        expected_rows.append([c for row in rows for c in row])
        grounds.append(bool(spec.get("ground", True)))

    raw_model = adapter.currentModel
    asm = _early_bound(raw_model, "IAssemblyDoc")
    model_doc = _early_bound(raw_model, "IModelDoc2")
    names_arg = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, names)
    xforms_arg = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, transforms)
    coordsys_arg = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, [""] * len(names))

    # COM-touching entry point -> open a span (AGENTS.md no-gap tracing invariant),
    # segmented into insert | readback+assert | fix child spans so the slow batch
    # op is never an unsegmented hole under the task span.
    out_names: list[str] = [""] * len(specs)
    matched_components: list[Any] = [None] * len(specs)
    with _telemetry.span(
        f"batch {label}",
        count=len(specs),
        grounded=sum(grounds),
    ):
        with _telemetry.span("batch.insert", count=len(names)):
            raw = adapter._attempt(
                lambda: asm.AddComponents3(names_arg, xforms_arg, coordsys_arg),
                default=None,
            )
        if raw is None:
            raise RuntimeError(
                f"{label}: AddComponents3 returned None for {len(names)} components"
            )
        comps = list(raw) if isinstance(raw, (list, tuple)) else [raw]
        if len(comps) != len(specs):
            raise RuntimeError(
                f"{label}: AddComponents3 returned {len(comps)} components, "
                f"expected {len(specs)}"
            )
        _telemetry.debug(f"{label}: AddComponents3 inserted {len(comps)} components")

        # Match each returned component to its spec bijectively by origin (0.5 mm
        # tol) because AddComponents3 may reorder its return array. One Transform2
        # read covers both matching and rotation verification before FixComponent.
        # Skip per-component _flag(comp, "IComponent2") (~165 GetIDsOfNames calls
        # each, ~26 s across 58 parts): Name2/Transform2/ArrayData are properties
        # and Select2 takes args, so late binding dispatches them directly.
        with _telemetry.span("batch.readback", count=len(comps)):
            used = [False] * len(specs)
            for comp in comps:
                array = [
                    float(v)
                    for v in _read_member(_read_member(comp, "Transform2"), "ArrayData")
                ]
                actual = [array[9] * 1000.0, array[10] * 1000.0, array[11] * 1000.0]
                best, best_i = float("inf"), -1
                for i, exp in enumerate(finals):
                    if used[i]:
                        continue
                    d = max(abs(a - e) for a, e in zip(actual, exp))
                    if d < best:
                        best, best_i = d, i
                if best_i < 0 or best > 0.5:
                    raise RuntimeError(
                        f"{label}: a component landed at "
                        f"{[round(v, 3) for v in actual]} matching no expected "
                        f"origin (nearest {best:.3f} mm > 0.5 mm tol)"
                    )
                rot_drift = max(
                    abs(a - e)
                    for a, e in zip(array[0:9], expected_rows[best_i], strict=True)
                )
                if rot_drift > 1e-3:
                    raise RuntimeError(
                        f"{label}: component at {[round(v, 3) for v in actual]} "
                        f"rotation {[round(v, 4) for v in array[0:9]]} != expected "
                        f"{[round(v, 4) for v in expected_rows[best_i]]} "
                        f"(drift {rot_drift:.4f})"
                    )
                used[best_i] = True
                matched_components[best_i] = comp
                configuration = str(specs[best_i].get("configuration", ""))
                if configuration:
                    comp.ReferencedConfiguration = configuration
                    if str(comp.ReferencedConfiguration or "") != configuration:
                        raise RuntimeError(
                            f"{label}: component refused configuration {configuration!r}"
                        )
                expected_configuration = _inserted_configuration(
                    str(specs[best_i]["part"]), configuration
                )
                if (
                    expected_configuration
                    and str(comp.ReferencedConfiguration or "") != expected_configuration
                ):
                    raise RuntimeError(
                        f"{label}: selected configuration "
                        f"{str(comp.ReferencedConfiguration or '')!r}, "
                        f"expected {expected_configuration!r}"
                    )
                reference = str(specs[best_i].get("component_reference", ""))
                if reference:
                    _set_component_reference(comp, reference)
                out_names[best_i] = str(_read_member(comp, "Name2"))
                # Same save-time pose guarantee as the per-part path: batched
                # components (grounded or not) enter the ledger too (Codex,
                # 2026-07-05; the channel build batches ground=False banks).
                _POSE_LEDGER[out_names[best_i]] = (
                    list(finals[best_i]),
                    list(expected_rows[best_i]),
                )

        if any(
            _inserted_configuration(
                str(spec["part"]), str(spec.get("configuration", ""))
            )
            or spec.get("component_reference")
            for spec in specs
        ):
            with _telemetry.span("batch.member_rebuild", count=len(specs)):
                if not model_doc.ForceRebuild3(False):
                    raise RuntimeError(f"{label}: configured member rebuild failed")
                reference_selectors = {
                    index: _component_reference_selector(
                        out_names[index], str(spec["component_reference"])
                    )
                    for index, spec in enumerate(specs)
                    if spec.get("component_reference")
                }
                resolved_names = bind_component_selectors(
                    raw_model, reference_selectors.values()
                )
                for index, spec in enumerate(specs):
                    current_name = (
                        resolved_names[reference_selectors[index]]
                        if index in reference_selectors
                        else str(matched_components[index].Name2)
                    )
                    name = _rebuilt_component_name(out_names[index], current_name)
                    component = asm.GetComponentByName(name)
                    if component is None:
                        raise RuntimeError(
                            f"{label}: configured member disappeared: {name!r}"
                        )
                    matched_components[index] = component
                    out_names[index] = name
                    configuration = _inserted_configuration(
                        str(spec["part"]), str(spec.get("configuration", ""))
                    )
                    if (
                        configuration
                        and str(component.ReferencedConfiguration or "") != configuration
                    ):
                        raise RuntimeError(f"{label}: rebuild changed {name!r}'s member")
                    reference = str(spec.get("component_reference", ""))
                    if (
                        reference
                        and str(component.ComponentReference or "") != reference
                    ):
                        raise RuntimeError(f"{label}: rebuild lost {reference!r}")
                    assert_component_placed(
                        adapter,
                        name,
                        list(spec["position"]),
                        [list(row) for row in spec["rows"]],
                    )

        grounded_comps: list[Any] = [
            component
            for component, ground in zip(matched_components, grounds, strict=True)
            if ground
        ]

        # Select all grounded components via raw IComponent2::Select2(Append, Mark)
        # and pin them in one FixComponent solve. Under late binding, MultiSelect2
        # silently selects 0 (SAFEARRAY of dispatch wrappers fails to marshal) and
        # Select4 raises "Type mismatch" on ISelectData.
        if grounded_comps:
            with _telemetry.span("batch.fix", grounded=len(grounded_comps)):
                adapter._attempt(lambda: model_doc.ClearSelection2(True), default=None)
                n_sel = sum(
                    1
                    for comp in grounded_comps
                    if adapter._attempt(
                        lambda c=comp: c.Select2(True, 0), default=False
                    )
                )
                if n_sel != len(grounded_comps):
                    raise RuntimeError(
                        f"{label}: Select2 selected {n_sel}/{len(grounded_comps)} "
                        f"grounded components"
                    )
                adapter._attempt(lambda: asm.FixComponent(), default=None)
                adapter._attempt(lambda: model_doc.ClearSelection2(True), default=None)

    _telemetry.success(
        f"{label}: inserted {len(specs)} components"
        f" (1x AddComponents3), fixed {len(grounded_comps)}"
        f" (Select2 + 1x FixComponent)"
    )
    return out_names


def _reads_constrained_status(adapter: Any, component: Any) -> bool:
    """Whether the DOF gate must read this component's solver-owned
    ``GetConstrainedStatus``: it is neither fixed nor a pattern instance."""
    component = _early_bound(component, "IComponent2")
    if bool(_read_member(component, "IsFixed")):
        return False
    return not bool(
        adapter._attempt(lambda: component.IsPatternInstance(), default=False)
    )


def assert_components_fully_defined(adapter: Any, *, resolve: bool = True) -> None:
    """Raise when any top-level component is neither fixed, fully defined,
    nor a pattern instance.

    ``IComponent2::GetConstrainedStatus`` returns swConstrainedStatus_e
    (2 = under, 3 = fully, 4 = over constrained). Component-pattern
    instances (chain pattern beads) report under-constrained even though
    the owning feature drives their transforms; ``IsPatternInstance``
    exempts them, and their actual positions are gate-asserted by the pattern
    creator. ``GetComponents`` hands back transient dispatches, so each is
    wrapped as ``IComponent2`` before its zero-argument methods are invoked.
    """
    asm = adapter.currentModel
    # Inserting/fixing dirties the solver so GetConstrainedStatus can report a
    # stale swNoSolution (5) until ForceRebuild3 runs.
    problems = []
    with _telemetry.span("gate.dof") as gsp:
        asm_h = _early_bound(
            asm, "IAssemblyDoc"
        )  # IAssemblyDoc for GetComponents; keep `asm` for ForceRebuild3

        def _collect() -> list[tuple[str, Any]] | None:
            # None means enumeration failed, not an empty assembly; never certify 0 DOF.
            with _telemetry.span("dof.collect_components"):
                found = adapter._attempt(lambda: asm_h.GetComponents(True), default=None)
            return None if found is None else by_name(found)

        components = _collect()
        # IsFixed and IsPatternInstance do not go stale before a solve, so skip
        # the deep ForceRebuild3 when every top-level component is already fixed
        # or patterned (saves ~133 s rebuild + 24 s collect on the top assembly).
        # Empty or failed enumerations still rebuild. With ``resolve=False``,
        # soundness already ran its shared ``verify.rebuild``.
        rebuilt = False
        if resolve and (
            not components
            or any(_reads_constrained_status(adapter, c) for _, c in components)
        ):
            with _telemetry.span("dof.rebuild"):
                adapter._attempt(lambda: asm.ForceRebuild3(False), default=None)
            rebuilt = True
            components = _collect()
        if components is None:
            raise RuntimeError(
                "cannot certify free DOF: IAssemblyDoc.GetComponents(True) failed"
            )
        gsp.set_attribute("rebuild_skipped", resolve and not rebuilt)
        gsp.set_attribute("components", len(components))
        log(f"checking {len(components)} components for free DOF ...")
        # Keep per-component status in debug logs instead of opening a leaf span
        # per component (144 for channel, 335 across soundness). The gate.dof span
        # carries aggregate counts and any offender appears in the raised error.
        fixed = pattern = 0
        for comp_name, component in components:
            # Bound as IComponent2 by by_name, so both zero-arg methods invoke
            # known DISPIDs; IsFixed remains a property read.
            if bool(_read_member(component, "IsFixed")):
                fixed += 1
                log(f"{comp_name}: fixed")
                continue
            if bool(
                adapter._attempt(
                    lambda c=component: c.IsPatternInstance(), default=False
                )
            ):
                pattern += 1
                log(f"{comp_name}: pattern instance (feature-driven)")
                continue
            status = int(
                adapter._attempt(
                    lambda c=component: c.GetConstrainedStatus(), default=-1
                )
            )
            log(f"{comp_name}: constrained status {status}")
            if status != FULLY_CONSTRAINED:
                kind = "under" if status == UNDER_CONSTRAINED else f"status={status}"
                problems.append(f"{comp_name} ({kind})")
        gsp.set_attribute("fixed", fixed)
        gsp.set_attribute("pattern", pattern)
        gsp.set_attribute("not_fully_defined", len(problems))
        _telemetry.success(f"checked {len(components)} components for free DOF")
    if problems:
        raise RuntimeError("components not fully defined: " + ", ".join(problems))


# Kinematic DOF manifest: builds leave operational DOF (crank spin, rocker
# swing, carriage travel) free instead of authoring driver mates, relying on
# exact placement plus contact mates for a deterministic rest pose. Each freed
# ``*_driver`` records its entity refs, rest value, and flip side into a
# ``.<stem>.dof.json`` sidecar that ``verify:kinematics`` replays transiently
# (``_assembly_postbuild.author_dof_drives``) without saving. Soundness checks
# the free-DOF set via ``assert_free_dof_necessity``.
_DOF_SPECS: list[dict[str, Any]] = []


def reset_dof_manifest() -> None:
    """Clear the recorded free-DOF specs. Call once near the top of a build so a
    multi-build process never leaks one assembly's manifest into the next."""
    _DOF_SPECS.clear()


def collected_dof_specs() -> list[dict[str, Any]]:
    """The free-DOF specs recorded so far this build (a shallow copy)."""
    return list(_DOF_SPECS)


def _record_dof_spec(
    key: str,
    kind: str,
    entities: list[Any],
    *,
    verify: tuple[str, list[float]] | None = None,
    witness: tuple[list[float], list[float]] | None = None,
    flip: bool = False,
    **params: Any,
) -> None:
    """Record one freed operational DOF drive spec for ``verify:kinematics`` replay.

    Stores entity refs by name, geometry scalars, and the resolved ``flip`` side
    (:func:`_seed_flip` for distance/spin; ``False`` for angle) so transient
    replay lands on the same side in one solve (#185; fixed wire-swing error 47
    on 2026-07-05). Persists ``witness`` ``(local_mm, expected_world_mm)`` (#154)
    so fresh-process angle replays are branch-guarded without a pose ledger.
    """
    _DOF_SPECS.append(
        {
            "key": key,
            "kind": kind,
            "entities": [e.model_dump() for e in entities],
            "verify": [verify[0], [float(v) for v in verify[1]]] if verify else None,
            "witness": (
                [[float(v) for v in witness[0]], [float(v) for v in witness[1]]]
                if witness
                else None
            ),
            "flip": bool(flip),
            "params": {
                k: (float(v) if isinstance(v, (int, float)) else v)
                for k, v in params.items()
            },
        }
    )
    _telemetry.debug(
        f"dof manifest {key}: {kind} drive recorded (not authored, flip={flip})"
    )


def _driver_or_record(
    adapter: Any,
    kind: str,
    ref_a: Any,
    ref_b: Any,
    *,
    label: str,
    verify: tuple[str, list[float]] | None,
    free_dof_key: str | None,
    witness: tuple[list[float], list[float]] | None = None,
    flip: bool = False,
    **params: Any,
) -> Any:
    """Author a driver mate, or record it into the DOF manifest when ``free_dof_key``
    is set so the DOF stays free in the saved model.

    Returns the mate result dict when authored, or a ``{"free_dof": key}``
    sentinel when recorded. ``flip`` seeds the authored mate side (see
    :func:`_mate`) and is saved in the spec for flip-free transient replay."""
    if free_dof_key is not None:
        _record_dof_spec(
            free_dof_key,
            kind,
            [ref_a, ref_b],
            verify=verify,
            witness=witness,
            flip=flip,
            **params,
        )
        return {"free_dof": free_dof_key, "name": ""}
    return _mate(
        adapter,
        label,
        kind,
        [ref_a, ref_b],
        verify=verify,
        witness=witness,
        flip=flip,
        **params,
    )


def dof_manifest_path(name: str) -> Any:
    """Sidecar path (next to ``<name>.SLDASM``) holding the free-DOF drive
    specs. ``name`` is the dashed assembly stem (``"drive-train"``)."""
    return OUT_SLDASM / f".{name}.dof.json"


def write_dof_manifest(name: str) -> Any:
    """Persist this build's recorded free-DOF specs beside ``<name>.SLDASM`` (a
    doit assembly output that rides the remote cache). With nothing recorded any
    stale sidecar is removed and ``None`` returned."""
    path = dof_manifest_path(name)
    if not _DOF_SPECS:
        path.unlink(missing_ok=True)
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"stem": name, "specs": _DOF_SPECS}, indent=2))
    _telemetry.success(f"wrote {len(_DOF_SPECS)} free-DOF drive spec(s) -> {path.name}")
    return path


def assert_manifest_dof_state(
    adapter: Any,
    asm_name: str,
    *,
    resolve: bool = True,
) -> None:
    """Apply the refresh DOF gate that matches the assembly's saved contract.

    A non-empty DOF manifest means the assembly intentionally ships with those
    operational freedoms. Prove their exact recorded witness instances remain
    under-constrained; assemblies without a manifest retain the strict 0-DOF gate.
    The exhaustive coupled-family check remains in ``verify:soundness``.
    ``resolve=False`` reuses a model the caller has already deep-rebuilt.
    """
    path = dof_manifest_path(asm_name)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        assert_components_fully_defined(adapter, resolve=resolve)
        return
    except (OSError, ValueError, TypeError) as exc:
        raise RuntimeError(f"invalid free-DOF manifest {path}: {exc}") from exc
    specs = payload.get("specs") if isinstance(payload, dict) else None
    if not isinstance(specs, list) or not specs:
        raise RuntimeError(f"free-DOF manifest {path} has no specs")
    instances: list[str] = []
    for spec in specs:
        verify = spec.get("verify") if isinstance(spec, dict) else None
        instance = verify[0] if isinstance(verify, list) and verify else None
        if not isinstance(instance, str) or not instance:
            raise RuntimeError(f"free-DOF manifest {path} has a spec without a witness")
        instances.append(instance)
    assert_free_dof_necessity(
        adapter,
        len(specs),
        resolve=resolve,
        required_instances=tuple(dict.fromkeys(instances)),
        allowed_stems=allowed_free_stems(asm_name),
    )


def _under_constrained_components(adapter: Any, *, resolve: bool = True) -> list[str]:
    """Return non-fixed, non-pattern top-level components that read under-constrained
    (status 2). Mirrors :func:`assert_components_fully_defined`; ``resolve=False``
    skips the rebuild when the caller already solved (soundness shared rebuild)."""
    asm = adapter.currentModel
    if resolve:
        adapter._attempt(lambda: asm.ForceRebuild3(False), default=None)
    asm_h = _early_bound(
        asm, "IAssemblyDoc"
    )  # IAssemblyDoc for GetComponents; keep `asm` for ForceRebuild3
    components = adapter._attempt(lambda: asm_h.GetComponents(True), default=None)
    under = []
    for comp_name, component in by_name(components):
        if bool(_read_member(component, "IsFixed")):
            continue
        if bool(
            adapter._attempt(lambda c=component: c.IsPatternInstance(), default=False)
        ):
            continue
        status = int(
            adapter._attempt(lambda c=component: c.GetConstrainedStatus(), default=-1)
        )
        if status == UNDER_CONSTRAINED:
            under.append(comp_name)
    return under


def assert_free_dof_necessity(
    adapter: Any,
    expected_count: int,
    *,
    resolve: bool = True,
    required_stems: tuple[str, ...] = (),
    required_instances: tuple[str, ...] = (),
    allowed_stems: tuple[str, ...] = (),
) -> None:
    """Verify the free-DOF set for an assembly with freed operational DOF.

    Checks necessity (at least ``expected_count`` components read
    under-constrained) plus specific targets because one crank DOF can free
    multiple linked parts (codex 2026-07-04): ``required_stems`` requires each
    listed family to be free, and ``required_instances`` requires exact instance
    names when siblings share a stem (e.g. paper-drive T12 crank vs T24/T18,
    codex #189). When ``allowed_stems`` is given, also rejects any stray
    under-constrained family outside that set. ``expected_count == 0`` delegates
    to :func:`assert_components_fully_defined`; ``resolve=False`` skips rebuild.
    """
    if expected_count == 0:
        assert_components_fully_defined(adapter, resolve=resolve)
        return
    with _telemetry.span("gate.dof_free_necessity") as gsp:
        under = _under_constrained_components(adapter, resolve=resolve)
        gsp.set_attribute("expected_free_dof", expected_count)
        gsp.set_attribute("free_under_constrained", len(under))
        if len(under) < expected_count:
            raise RuntimeError(
                f"expected >= {expected_count} free operational DOF but only "
                f"{len(under)} component(s) read under-constrained: {sorted(under)} "
                "-- a freed DOF is pinned by another mate, or the model is "
                "over-constrained (the 'free' model is actually frozen)"
            )
        if required_stems:
            present = {re.sub(r"-\d+$", "", n) for n in under}
            missing = [s for s in required_stems if s not in present]
            gsp.set_attribute("required_stems", ",".join(required_stems))
            if missing:
                raise RuntimeError(
                    f"free-DOF necessity: required famil(ies) {missing} read fully "
                    f"defined -- that freed DOF is pinned. Under-constrained: "
                    f"{sorted(under)}"
                )
        if required_instances:
            missing_inst = [n for n in required_instances if n not in under]
            gsp.set_attribute("required_instances", ",".join(required_instances))
            if missing_inst:
                raise RuntimeError(
                    f"free-DOF necessity: required instance(s) {missing_inst} read "
                    f"fully defined -- that freed DOF is pinned (a sibling instance "
                    f"may be free instead). Under-constrained: {sorted(under)}"
                )
        if allowed_stems:
            allowed = set(allowed_stems)
            stray = sorted(n for n in under if re.sub(r"-\d+$", "", n) not in allowed)
            gsp.set_attribute("stray_under_constrained", len(stray))
            if stray:
                raise RuntimeError(
                    f"free-DOF exact-set: component(s) {stray} read under-"
                    f"constrained but are NOT in the allowed free set "
                    f"{sorted(allowed)} -- an unintended freedom (a missing/"
                    "dropped mate on a structural part), or a newly coupled "
                    "family that must be added to the allowed list"
                )
        _telemetry.success(
            f"{len(under)} under-constrained component(s) >= {expected_count} expected "
            "free DOF (necessity"
            + ("; exact-set: no strays)" if allowed_stems else ")")
        )


def component_names(adapter: Any) -> list[str]:
    """Top-level component names (``Name2``) of the active assembly, in natural
    name order (never the seat's enumeration order, issue #2686); an unnamed
    component fails closed (:mod:`_component_order`)."""
    asm = _early_bound(adapter.currentModel, "IAssemblyDoc")
    components = adapter._attempt(lambda: asm.GetComponents(True), default=None)
    return [name for name, _component in by_name(components)]


def delete_assembly_feature(adapter: Any, name: str) -> None:
    """Delete an assembly feature by name (Select2 + DeleteSelection2).

    Used by the component-pattern sense retries (channel bushing banks, frame
    column/screw pairs): a flipped pattern is removed whole (instances go with
    the feature; the seeds survive) before re-creating it with ``FlipDir1``.
    Fails loud when the feature is still present after."""
    model = adapter.currentModel
    asm_h = _early_bound(
        model, "IAssemblyDoc"
    )  # IAssemblyDoc for FeatureByName; keep `model` for ClearSelection2/Extension/EditDelete
    feat = adapter._attempt(lambda: asm_h.FeatureByName(name), default=None)
    if feat is None:
        raise RuntimeError(f"feature to delete not found: {name!r}")
    adapter._attempt(lambda: model.ClearSelection2(True), default=None)
    if not adapter._attempt(lambda: feat.Select2(False, 0), default=False):
        raise RuntimeError(f"failed to select feature for delete: {name!r}")
    if not adapter._attempt(lambda: model.Extension.DeleteSelection2(0), default=False):
        adapter._attempt(lambda: model.EditDelete(), default=None)
    if adapter._attempt(lambda: asm_h.FeatureByName(name), default=None) is not None:
        raise RuntimeError(f"feature {name!r} still present after delete")


def configured_interference_manager(adapter: Any) -> Any:
    """Return the native gate's manager; the caller must release it with Done."""
    asm = _early_bound(adapter.currentModel, "IAssemblyDoc")
    manager = _read_member(asm, "InterferenceDetectionManager")
    if manager is None:
        raise RuntimeError("InterferenceDetectionManager unavailable")
    manager = _early_bound(manager, "IInterferenceDetectionMgr")
    manager.TreatCoincidenceAsInterference = False
    manager.TreatSubAssembliesAsComponents = True
    manager.IncludeMultibodyPartInterferences = True
    manager.MakeInterferingPartsTransparent = False
    manager.CreateFastenersFolder = False
    manager.UseTransform = False
    return manager


def check_no_interference(
    adapter: Any,
    *,
    allowed_pairs: Mapping[frozenset[str], float] | None = None,
    chain_mounts: Any = None,
) -> None:
    """Run interference detection on the active assembly; raise on any hit.

    Uses raw ``IAssemblyDoc::InterferenceDetectionManager`` because the adapter
    has no native implementation. Coincident and tangent contacts are ignored.

    ``allowed_pairs`` maps a two-component name set to its max intentional fit
    overlap in mm^3, summed across all reported interference bodies for that
    pair (e.g. thread annulus slivers, #853). Link-to-link roller-chain contact
    is tolerated; link-to-sprocket mesh is allowed only against mounted wheels
    supplied in ``chain_mounts`` (``_chain_mounts.mounted_wheels()``), never
    against a spare.
    """
    asm = _early_bound(adapter.currentModel, "IAssemblyDoc")
    selector_names = bind_component_selectors(
        adapter.currentModel,
        (name for pair in (allowed_pairs or {}) for name in pair),
    )
    native_allowed_pairs: dict[frozenset[str], float] = {}
    for selectors, limit in (allowed_pairs or {}).items():
        pair = frozenset(selector_names[name].replace("\\", "/") for name in selectors)
        if len(pair) != 2 or pair in native_allowed_pairs:
            raise RuntimeError(
                f"interference selectors {sorted(selectors)!r} do not identify "
                "one distinct native component pair"
            )
        native_allowed_pairs[pair] = limit
    with _telemetry.span("gate.interference") as isp:
        log("interference detection: starting ...")
        adapter._attempt(lambda: asm.ToolsCheckInterference(), default=None)
        mgr = configured_interference_manager(adapter)
        with _telemetry.span("interference.compute"):
            log("interference detection: computing interferences ...")
            interferences = adapter._attempt(
                lambda: mgr.GetInterferences(), default=None
            )
        # (natural-key name pair, volume, text): sorted before the failure
        # text is joined, so results sharing a pair read the same either way.
        details: list[tuple[list[Any], float, str]] = []
        bounded_contacts = []
        # frozenset(names) -> (names in name order, [body volumes])
        allowed_bodies: dict[frozenset[str], tuple[list[str], list[float]]] = {}
        chain_contacts = []
        chain_mesh_contacts = []
        # Each result's components are named first, one read each in the
        # report's order, and every later read follows the results sorted by
        # their name pair (issue #2759): only the name answers follow the
        # seat. Results sharing a pair (a thread annulus's slivers, #853)
        # keep the report's order among themselves; their volumes are sorted
        # before they are summed or reported.
        try:
            reported = []
            for interference in list(interferences or []):
                interference = _early_bound(interference, "IInterference")
                named = by_name(_read_member(interference, "Components"))
                names = [name.replace("\\", "/") for name, _component in named]
                reported.append(
                    (names, interference, [component for _, component in named])
                )
            reported.sort(key=lambda row: [natural_key(name) for name in row[0]])
            for names, interference, components in reported:
                # No flag: ReferencedConfiguration is a property read (issue #87).
                configs = [
                    str(_read_member(comp, "ReferencedConfiguration") or "")
                    for comp in components
                ]
                volume_mm3 = float(_read_member(interference, "Volume") or 0.0) * 1e9
                pair = frozenset(names)
                if len(names) == 2 and pair in native_allowed_pairs:
                    allowed_bodies.setdefault(pair, (names, []))[1].append(volume_mm3)
                    continue
                links = [
                    index
                    for index, component in enumerate(components)
                    if _is_chain_link(component)
                ]
                if len(links) == 2 and len(names) == 2:
                    chain_contacts.append(volume_mm3)
                    continue
                # Tooth selection alone cannot distinguish an active wheel from a
                # loose spare. Match the real leaf families, then prove exactly one
                # authored mounted role from the raw component's root-world pose.
                sprockets = [
                    i
                    for i, name in enumerate(names)
                    if _chain_component_family(name, _CHAIN_SPROCKET_PREFIXES)
                ]
                if (
                    len(names) == 2
                    and len(links) == 1
                    and len(sprockets) == 1
                    and _mounted_chain_sprocket(
                        components[sprockets[0]], configs[sprockets[0]], chain_mounts
                    )
                ):
                    chain_mesh_contacts.append(volume_mm3)
                    continue
                _telemetry.event(
                    "interference.unexpected",
                    components=names,
                    configurations=configs,
                    volume_mm3=volume_mm3,
                )
                details.append(
                    (
                        [natural_key(name) for name in names],
                        volume_mm3,
                        f"{' & '.join(names)}: {volume_mm3:.9g} mm^3",
                    )
                )
        finally:
            # The caller must release the manager, also when a result is
            # unnamed: verify's motion sweep collects the error and runs this
            # gate again on the same document.
            adapter._attempt(lambda: mgr.Done(), default=None)
        for pair, (names, bodies) in allowed_bodies.items():
            total_mm3 = sum(sorted(bodies))
            allowed_volume = native_allowed_pairs[pair]
            if total_mm3 <= allowed_volume:
                bounded_contacts.append((names, total_mm3, len(bodies), allowed_volume))
                continue
            _telemetry.event(
                "interference.unexpected",
                components=names,
                volume_mm3=total_mm3,
                body_count=len(bodies),
                limit_mm3=allowed_volume,
            )
            details.append(
                (
                    [natural_key(name) for name in names],
                    total_mm3,
                    f"{' & '.join(names)}: {total_mm3:.9g} mm^3 over {len(bodies)} "
                    f"bodies (limit {allowed_volume:.9g} mm^3)",
                )
            )
        details.sort(key=lambda row: (row[0], row[1]))
        isp.set_attribute("hits", len(details))
        isp.set_attribute("bounded_contacts", len(bounded_contacts))
        isp.set_attribute("chain_contacts", len(chain_contacts))
        isp.set_attribute("chain_mesh_contacts", len(chain_mesh_contacts))
        if chain_contacts:
            _telemetry.debug(
                f"{len(chain_contacts)} chain-internal link contacts"
                f" (<= {max(chain_contacts):.2f} mm^3) allowed -- articulating chain"
            )
        if chain_mesh_contacts:
            _telemetry.debug(
                f"{len(chain_mesh_contacts)} chain<->sprocket mesh contacts"
                f" (<= {max(chain_mesh_contacts):.2f} mm^3) allowed -- chain seated"
                f" on the pitch circle"
            )
        # Info, not debug, and a span event: a farm leaf keeps only its
        # info-level task.log, and a bounded limit is calibrated from these
        # readings.
        for names, volume_mm3, body_count, allowed_volume in bounded_contacts:
            _telemetry.event(
                "interference.bounded_pair",
                pair=names,
                overlap_mm3=volume_mm3,
                body_count=body_count,
                limit_mm3=allowed_volume,
            )
            _telemetry.info(
                f"{' <-> '.join(names)} intentional fit overlap "
                f"{volume_mm3:.4f} mm^3 over {body_count} bodies allowed "
                f"(limit {allowed_volume:.4f} mm^3)"
            )
        if details:
            raise RuntimeError(
                f"{len(details)} interference(s): "
                + "; ".join(text for _, _, text in details)
            )
        _telemetry.success("interference check: none found")


_REBUILD_UNSET: Any = object()


def assert_model_healthy(
    adapter: Any,
    *,
    label: str = "",
    model: Any = None,
    deep: bool = True,
    rebuilt: Any = _REBUILD_UNSET,
) -> None:
    """Force-rebuild and raise on any error-state feature or mate.

    A non-warning What's Wrong entry or ``ForceRebuild3`` returning ``False``
    raises immediately (warnings are logged only). With ``deep=True``, each
    top-level component's document is also checked because a flexible
    subassembly's internal mate errors do not appear in the parent's What's
    Wrong.
    """
    raw_model = model or adapter.currentModel
    model_doc = _early_bound(raw_model, "IModelDoc2")
    asm_doc = _early_bound(raw_model, "IAssemblyDoc")
    with _telemetry.span("gate.health", label=label or "top", deep=deep) as hsp:
        # ``rebuilt`` may be supplied by a caller that already re-solved this
        # model (the soundness suite's single shared rebuild). Emit a rebuild span
        # only when this function actually calls ForceRebuild3; otherwise the old
        # span name falsely made target discovery look like another rebuild.
        if rebuilt is _REBUILD_UNSET:
            with _telemetry.span("health.rebuild"):
                rebuilt = adapter._attempt(
                    lambda: model_doc.ForceRebuild3(False), default=None
                )

        # Deep sub-document collection can be material on a large assembly, so
        # keep it visible under its own truthful phase name.
        with _telemetry.span("health.collect_targets") as csp:
            targets = [(label or "top", model_doc)]
            if deep:
                # The gate checks top-level instance documents below. Ask the
                # native API for those directly; enumerating descendants only
                # to discard slash-qualified names adds hundreds of COM reads.
                # Paired native repro: diagnostics/probe_assembly_health_targets.py.
                comps = adapter._attempt(
                    lambda: asm_doc.GetComponents(True), default=None
                )
                # Bound as IComponent2 by by_name, so GetModelDoc2 invokes its
                # known DISPID.
                for name, comp in by_name(comps):
                    if (
                        "/" in name
                    ):  # top-level instances only; their docs cover nested parts
                        continue
                    sub = adapter._attempt(
                        lambda c=comp: c.GetModelDoc2(), default=None
                    )
                    if sub is not None and sub is not raw_model:
                        targets.append((name, sub))
            csp.set_attribute("targets", len(targets))

        errors: list[str] = []
        warnings: list[str] = []
        # Wrap the whole What's Wrong sweep in one span instead of one per
        # target (up to 144 for channel, 343 across soundness).
        with _telemetry.span("health.whats_wrong", targets=len(targets)) as wsp:
            for tlabel, doc in targets:
                for name, code, warn in whats_wrong(adapter, doc):
                    entry = f"{tlabel}:{name} [{_FEATURE_ERROR.get(code, code)}]"
                    (warnings if warn else errors).append(entry)
            wsp.set_attribute("errors", len(errors))
            wsp.set_attribute("warnings", len(warnings))
        if rebuilt is False:
            errors.append(f"{label or 'top'}: ForceRebuild3 returned False")

        hsp.set_attribute("targets", len(targets))
        hsp.set_attribute("warnings", len(warnings))
        hsp.set_attribute("errors", len(errors))
        if warnings:
            _telemetry.warn(
                f"{len(warnings)} health warning(s): " + "; ".join(warnings[:12])
            )
        if errors:
            raise RuntimeError(
                f"model unhealthy ({label or 'top'}): {len(errors)} error(s) -- "
                + "; ".join(errors[:20])
            )
        _telemetry.success(f"model healthy ({label or 'top'})")


def body_faults(adapter: Any, model: Any) -> list[tuple[str, int]]:
    """Return ``[(body_name, fault_count), ...]`` for any faulty solid bodies.

    ``IBody2.Check3`` -> ``IFaultEntity`` flags degenerate geometry (touching
    edge vertices, sub-tolerance faces/edges, poorly defined curves) that a
    rebuild can leave behind after a boolean on a near-singular feature (the
    on-axis-revolve / 0.00 mm^3 sliver failure class). Catches part-level
    corruption that What's Wrong (feature/mate state) does not. Empty = clean.
    """
    model = _early_bound(model, "IPartDoc")  # IPartDoc for GetBodies2 (same dispatch)
    bodies = adapter._attempt(lambda: model.GetBodies2(0, False), default=None)
    if bodies is None:
        return []
    if not isinstance(bodies, (list, tuple)):
        bodies = [bodies]
    faults: list[tuple[str, int]] = []
    for body in bodies:
        if body is None:
            continue
        body = _early_bound(body, "IBody2")
        fault = adapter._attempt(lambda b=body: b.Check3, default=None)
        if fault is None:
            continue
        fault = _early_bound(fault, "IFaultEntity")
        count = int(_read_member(fault, "Count") or 0)
        if count > 0:
            faults.append((str(_read_member(body, "Name")), count))
    return faults


def remap_front_to_machine_front(adapter: Any) -> None:
    """Redefine standard views so SolidWorks ``Front`` shows the machine front (-Z).

    The machine's output side sits at -Z (see ``build_harmonic_analyzer_assembly``),
    so SolidWorks' native Front view shows the back. Calls
    ``IModelDocExtension.UpdateStandardViews`` from Back so Front faces -Z with
    the crank on the right; no geometry moves and comparison-render azimuth
    (az 0 = +Z) is unchanged. Leaves Front active.
    """
    SW_FRONT, SW_BACK = 1, 2  # swStandardViews_e
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    model.ShowNamedView2("", SW_BACK)  # orient to the machine front
    ok = model.Extension.UpdateStandardViews("", SW_FRONT)
    if not ok:
        raise RuntimeError("UpdateStandardViews(swFrontView) returned False")
    model.ShowNamedView2("", SW_FRONT)  # activate the (now machine-front) Front
    adapter._zoom_to_fit(model)
    log("standard views remapped: Front now shows the machine front (-Z paper side)")


def _export_assembly_images(
    adapter: Any, asm_name: str, views: Iterable[str]
) -> dict[str, str]:
    """Export PNG views to ``cad/out/png/<asm>`` (gitignored build output).

    Shared by :func:`save_assembly_and_images` and :func:`refresh_assembly`.
    Returns ``{<view>: path}``. Does not touch tracked ``cad/docs/images``
    renders, which are updated from a release via ``trim_renders.py``.
    """
    png_dir = OUT_PNG / asm_name
    png_dir.mkdir(parents=True, exist_ok=True)
    artefacts: dict[str, str] = {}
    views = list(views)
    requested = {f"{asm_name}_{view}.png" for view in views}
    for stale in png_dir.glob(f"{asm_name}_*.png"):
        if stale.name not in requested:
            stale.unlink()
    with _telemetry.span("export_images", count=len(views)):
        for view in views:
            img_path = (png_dir / f"{asm_name}_{view}.png").resolve()
            with _telemetry.span("export_image", view=view):
                # A freshly created anonymous assembly can have a partially
                # painted viewport even after ShowNamedView2/ZoomToFit. SaveBMP
                # then captures large black tiles; reopening the saved copy
                # fixes it only because activation forces a repaint. Stage and
                # redraw the view here, then ask the adapter to capture "current"
                # so it does not change orientation again after the repaint.
                view_constants = {
                    "front": 1,
                    "back": 2,
                    "left": 3,
                    "right": 4,
                    "top": 5,
                    "bottom": 6,
                    "isometric": 7,
                    "dimetric": 8,
                    "trimetric": 9,
                }
                view_const = view_constants.get(view.lower())
                if view_const is None:
                    raise ValueError(f"unsupported assembly render view: {view!r}")
                model = adapter.currentModel
                model.ShowNamedView2("", view_const)
                adapter._zoom_to_fit(model)
                model.GraphicsRedraw2()
                check(
                    f"export_image {view}",
                    adapter.export_image(
                        {
                            "file_path": str(img_path),
                            "format_type": "png",
                            "width": 1600,
                            "height": 1000,
                            "view_orientation": "current",
                        }
                    ),
                )
            artefacts[view] = str(img_path)

    return artefacts


@_telemetry.traced("simplified.assembly_config", label_param="asm_name")
def sync_simplified_configuration(
    adapter: Any, asm_name: str, *, verify: bool = True
) -> int:
    """Ensure ``Default Simplified`` (derived from ``Default``) points each
    top-level component at its ``<referenced> Simplified`` configuration.

    Drawing views at 1:2 or smaller reference this configuration so modeled
    teeth and threads do not print solid black (``_simplified_names``);
    components without a simplified configuration keep their parent one.

    Returns the count of changes (config created, components re-pointed, or
    fingerprint comment updated) so refreshes know when to re-save. The comment
    hashes each referenced configuration and its comment. When ``verify=True``,
    force-rebuilds and checks What's Wrong, then re-activates ``Default``.
    """
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    names = [str(name) for name in (model.GetConfigurationNames() or ())]
    rest = "Default"
    if rest not in names:
        raise RuntimeError(f"{asm_name}: no {rest!r} configuration among {names}")
    child = simplified_name(rest)
    changes = 0
    if child not in names:
        manager = _early_bound(model.ConfigurationManager, "IConfigurationManager")
        created = manager.AddConfiguration2(child, SIMPLIFIED_COMMENT, "", 0, rest, "", False)
        if created is None:
            raise RuntimeError(f"{asm_name}: AddConfiguration2({child!r}) returned None")
        changes += 1
    raw = model.GetConfigurationByName(child)
    configuration = _early_bound(raw, "IConfiguration") if raw is not None else None
    parent = configuration.GetParent() if configuration is not None else None
    if parent is None or str(_early_bound(parent, "IConfiguration").Name) != rest:
        raise RuntimeError(f"{asm_name}: {child!r} is not derived from {rest!r}")
    if active_configuration_name(adapter, model) != child and not bool(
        model.ShowConfiguration2(child)
    ):
        raise RuntimeError(f"{asm_name}: ShowConfiguration2({child!r}) refused")

    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    known: dict[str, set[str]] = {}
    comments: dict[tuple[str, str], str] = {}
    rows: list[tuple[str, str, str]] = []
    swapped = kept = 0
    refused: list[str] = []
    for name, component in by_name(assembly.GetComponents(True)):
        path = str(component.GetPathName())
        if path not in known:
            known[path] = {
                str(name) for name in (adapter.swApp.GetConfigurationNames(path) or ())
            }
        current = str(component.ReferencedConfiguration)
        base = current.removesuffix(SIMPLIFIED_SUFFIX)
        want = simplified_name(base) if simplified_name(base) in known[path] else base
        if want == current:
            kept += 1
        else:
            component.ReferencedConfiguration = want
            if str(component.ReferencedConfiguration) != want:
                refused.append(f"{name}: {current!r} -> {want!r}")
                continue
            swapped += 1
        rows.append(
            (
                name,
                want,
                _referenced_comment(asm_name, component, path, want, comments),
            )
        )
    changes += swapped
    if refused:
        raise RuntimeError(
            f"{asm_name}: {child} refused component configurations: " + "; ".join(refused)
        )
    comment = simplified_comment(components_identity(rows))
    if str(configuration.Comment or "") != comment:
        configuration.Comment = comment
        if str(configuration.Comment or "") != comment:
            raise RuntimeError(f"{asm_name}: {child} comment did not persist")
        changes += 1
    if verify:
        rebuilt = adapter._attempt(lambda: model.ForceRebuild3(False), default=None)
        faults = _rebuild_faults(adapter)
        if rebuilt is False or rebuilt is None or faults:
            raise RuntimeError(
                f"{asm_name}: {child} rebuild returned {rebuilt!r} with faults {faults}"
            )
    if not bool(model.ShowConfiguration2(rest)):
        raise RuntimeError(f"{asm_name}: re-activating {rest!r} refused")
    _telemetry.annotate(swapped=swapped, kept=kept, changes=changes, verified=verify)
    _telemetry.success(
        f"{asm_name}: {child} re-points {swapped} component(s), {kept} unchanged "
        f"({comment})"
    )
    return changes


@_telemetry.traced("simplified.author_in_drawing_configurations", label_param="asm_name")
def author_in_drawing_configurations(
    adapter: Any, asm_name: str, author: Callable[[str], None]
) -> None:
    """Run a configuration-owned authoring step in ``Default`` and in ``Default
    Simplified``, each while it is the active configuration.

    An exploded view belongs to one configuration, and a drawing view shows
    the explode of the configuration it references (``IView.ShowExploded``),
    so the small exploded drawing views (which reference ``Default
    Simplified``) need the same steps authored there. The simplified
    configuration is created first, before anything configuration-owned
    exists to be copied into it; ``author`` receives the active
    configuration's name. ``Default`` is active again on return.
    """
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    rest = "Default"
    if active_configuration_name(adapter, model) != rest:
        raise RuntimeError(f"{asm_name}: drawing configurations are authored from {rest!r}")
    sync_simplified_configuration(adapter, asm_name, verify=False)
    author(rest)
    child = simplified_name(rest)
    if not bool(model.ShowConfiguration2(child)):
        raise RuntimeError(f"{asm_name}: ShowConfiguration2({child!r}) refused")
    try:
        if active_configuration_name(adapter, model) != child:
            raise RuntimeError(f"{asm_name}: {child!r} did not become active")
        author(child)
    finally:
        primary_error = sys.exception()
        try:
            if not bool(model.ShowConfiguration2(rest)) or (
                active_configuration_name(adapter, model) != rest
            ):
                raise RuntimeError(f"{asm_name}: re-activating {rest!r} refused")
        except Exception as cleanup_error:
            if primary_error is None:
                raise
            _telemetry.warn(f"{asm_name}: cleanup after {child} authoring: {cleanup_error}")



def _referenced_comment(
    asm_name: str,
    component: Any,
    path: str,
    configuration: str,
    cache: dict[tuple[str, str], str],
) -> str:
    """The comment of the simplified configuration ``component`` references.

    Empty for a component kept on its parent configuration; a suppressed one
    contributes no geometry, so its model (unloaded) is not read."""
    if not is_simplified(configuration):
        return ""
    if bool(component.IsSuppressed()):
        return "<suppressed>"
    key = (path, configuration)
    if key not in cache:
        raw = component.GetModelDoc2()
        found = (
            _early_bound(raw, "IModelDoc2").GetConfigurationByName(configuration)
            if raw is not None
            else None
        )
        if found is None:
            raise RuntimeError(
                f"{asm_name}: {component.Name2} ({path}) has no loaded {configuration!r}"
            )
        cache[key] = str(_early_bound(found, "IConfiguration").Comment or "")
    return cache[key]


def save_assembly_and_images(
    adapter: Any,
    asm_name: str,
    views: Iterable[str] = DEFAULT_VIEWS,
    *,
    native_contact_check: Callable[[Any, str], None] | None = None,
    solved_gates: Callable[[Any], None] | None = None,
    dof_manifest: bool = False,
) -> dict[str, str]:
    """Save the assembly to ``cad/out/sldasm`` and PNG views to ``cad/out/png``.

    ``solved_gates`` runs right after the final deep rebuild, before any other
    gate reads the model: a builder whose own gates need a fully solved model
    (``resolve=False``) certifies the exact state being saved there, instead of
    paying a second deep rebuild of its own before the last mutation (see
    :func:`_run_solved_gates`).

    ``dof_manifest`` publishes the recorded free-DOF manifest only once the
    assembly it describes is saved and fingerprinted; the previous manifest is
    retired with the previous mass-property proof, so a failed build never
    leaves a manifest beside an assembly it does not describe."""
    if asm_name in ("ch-channel", "sm-summing") and native_contact_check is None:
        raise ValueError(f"{asm_name} assembly requires native_contact_check")
    # The drawings' views at 1:2 and smaller print this derived configuration
    # (gear teeth and screw threads suppressed); Default stays the solved,
    # gated, rendered and saved-active pose.
    sync_simplified_configuration(adapter, asm_name)
    # Establish a clean solved state for the health and pose gates.
    final_rebuild_before_save(adapter, asm_name)
    if solved_gates is not None:
        _run_solved_gates(adapter, asm_name, solved_gates)
    # Fail fast: never save a broken assembly. Catches mate errors (e.g. a gear
    # mate whose entity went suppressed = the silent drive-train corruption) that
    # the DOF and interference gates miss, because a fixed/grounded component
    # passes the DOF gate even with broken mates. deep=True also inspects each
    # subassembly's own document, where a sub's internal mate errors live.
    assert_model_healthy(adapter, label=asm_name, deep=True, rebuilt=True)
    # Verify every placed component still sits at its authored pose after the
    # final solve (see _POSE_LEDGER).
    assert_pose_ledger(adapter)
    # Every driver is authored by now: prove the contract's flip seeds against
    # the signatures this build actually queried.
    audit_flip_seeds(asm_name)
    # ... nor one whose own sketches, planes, axes or points render; each
    # placed part's tree was proved at that part's save.
    assert_reference_geometry_hidden(adapter, asm_name)
    OUT_SLDASM.mkdir(parents=True, exist_ok=True)
    asm_path = (OUT_SLDASM / f"{asm_name}.SLDASM").resolve()
    sidecar = _massprops_sidecar(asm_name)
    # Retire mass-properties proof before replacing the assembly bytes; an
    # unlink failure aborts the save.
    _invalidate_massprops_proof(sidecar)
    if dof_manifest:
        dof_manifest_path(asm_name).unlink(missing_ok=True)
    # Save on isometric so the .SLDASM opens isometric; runs after
    # remap_front_to_machine_front so re-based standard views stay intact.
    set_isometric_view(adapter)
    # View setup dirties the document so the camera persists, but does not dirty
    # the solve state. Avoid repeating the 7-32 s deep rebuild unless SolidWorks
    # explicitly reports that a gate or view operation requested one. Such a
    # rebuild replaces the state the solved gates certified, so they run again
    # on the new one: nothing may re-solve between their certification and the
    # save (_run_solved_gates leaves the model clean or raises).
    if rebuild_if_needed_before_save(adapter, asm_name) and solved_gates is not None:
        _run_solved_gates(adapter, asm_name, solved_gates, trigger="save_rebuild")
    _save_new_assembly_as_copy(adapter, asm_path)
    try:
        artefacts = {"assembly": str(asm_path)}
        artefacts.update(_export_assembly_images(adapter, asm_name, views))
    finally:
        _discard_copy_source(adapter)
    # Reopen and reconcile the persisted rebuild mark (issue #267):
    # ForceRebuild3(False) dirtied referenced child parts in memory, so the
    # copy-save recorded rebuild stamps absent on disk. Runs after discarding
    # the copy source so the reopen loads clean children from disk.
    reconcile_saved_rebuild_state(adapter, asm_name, asm_path)
    if asm_name in ("ch-channel", "sm-summing"):
        if native_contact_check is None:
            raise ValueError(f"{asm_name} assembly requires native_contact_check")
        native_contact_check(adapter, asm_name)
    # Fingerprint the actual reconciled persisted model and publish its proof
    # only after every strict native contact has succeeded.
    digest = assembly_geometry_digest(adapter, asm_name)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(digest + "\n", encoding="utf-8")
    if dof_manifest:
        write_dof_manifest(asm_name)
    return artefacts


def _run_solved_gates(
    adapter: Any,
    label: str,
    gates: Callable[[Any], None],
    *,
    trigger: str = "final_rebuild",
) -> None:
    """Run builder gates on the collapsed model a deep rebuild just solved.

    Verifies the model is not exploded, runs ``gates(adapter)``, and confirms
    ``NeedsRebuild2 == 0`` afterward. If a gate dirtied solve state, re-solves
    and re-runs ``gates`` once; if still dirty, refuses the save. ``trigger``
    tags the telemetry span.
    """
    model = adapter.currentModel
    with _telemetry.span("assembly.solved_gates", asm=label, trigger=trigger) as sp:
        exploded = _early_bound(model, "IModelDoc2").IsExploded()
        if exploded is None or bool(exploded):
            raise RuntimeError(
                f"{label}: solved gates need the collapsed working model, "
                f"IsExploded() returned {exploded!r}"
            )
        gates(adapter)
        status = saved_rebuild_status(adapter, model)
        sp.set_attribute("post_gate_rebuild", status != 0)
        if status == 0:
            return
        _telemetry.event("assembly.solved_gates_dirtied", asm=label, status=status)
        final_rebuild_before_save(adapter, label, model)
        gates(adapter)
        status = saved_rebuild_status(adapter, model)
        if status != 0:
            raise RuntimeError(
                f"{label}: solved gates leave NeedsRebuild2={status} even on a "
                "re-solved model; refusing to save a state they did not certify"
            )


class _DisplayDataMarkOutcome(StrEnum):
    MARKED = "marked"
    NOT_APPLICABLE = "single_configuration"
    FAILED = "failed"


def _mark_assembly_display_data(adapter: Any, model: Any, asm_name: str) -> None:
    """Request saved display data in every existing multi-config assembly pose.

    IConfiguration.LargeDesignReviewMark is valid only with multiple
    configurations. It stores a save request, not a geometry change; do not
    activate configurations or rebuild while marking them.
    """
    with _telemetry.span(
        "assembly.mark_all_configuration_display_data", asm=asm_name
    ) as sp:
        sp.set_attribute("outcome", _DisplayDataMarkOutcome.FAILED.value)
        model = _early_bound(model, "IModelDoc2")
        names = [str(name) for name in (model.GetConfigurationNames() or ())]
        sp.set_attribute("configuration_count", len(names))
        sp.set_attribute("configuration_names", names)
        rest = active_configuration_name(adapter, model)
        if not names or rest not in names:
            raise RuntimeError(f"{asm_name}: active configuration {rest!r} not in {names}")
        if len(names) == 1:
            sp.set_attribute("outcome", _DisplayDataMarkOutcome.NOT_APPLICABLE.value)
            return
        for name in names:
            configuration = _early_bound(
                model.GetConfigurationByName(name), "IConfiguration"
            )
            if configuration is None:
                raise RuntimeError(
                    f"{asm_name}: display-data configuration {name!r} is unavailable"
                )
            if configuration.LargeDesignReviewMark is not True:
                configuration.LargeDesignReviewMark = True
                if configuration.LargeDesignReviewMark is not True:
                    raise RuntimeError(
                        f"{asm_name}: {name!r} display-data mark did not set"
                    )
        if active_configuration_name(adapter, model) != rest:
            raise RuntimeError(
                f"{asm_name}: display-data marking changed active configuration {rest!r}"
            )
        sp.set_attribute("outcome", _DisplayDataMarkOutcome.MARKED.value)


@_telemetry.traced("assembly.save_copy")
def _save_new_assembly_as_copy(adapter: Any, asm_path: Any) -> None:
    """Save a freshly built assembly without rewriting referenced artifacts.

    Native component patterns mark their seed documents dirty, causing a plain
    ``SaveAs3(..., options=0)`` to show a blocking save dialog. Saves as a copy
    with Silent (1) | Copy (2) | AvoidRebuildOnSave (8) so dirty seeds stay
    untouched (refreshes use :func:`save_assembly_in_place`). Because
    ``SaveAs3``'s return code is unreliable over late-bound COM, verifies that
    a non-empty target file was written.
    """
    _ensure_assembly_identity(adapter, asm_path.stem)
    # The PART cell prints the bare slug; the frozen 000 Number marks an assembly.
    _ensure_assembly_title(adapter, asm_path.stem)
    options = 1 | 2 | 8
    model = adapter.currentModel
    _mark_assembly_display_data(adapter, model, asm_path.stem)
    if asm_path.exists():
        adapter._attempt(lambda: adapter.swApp.CloseDoc(str(asm_path)), default=None)
        asm_path.unlink()

    result = adapter._attempt(
        lambda: model.SaveAs3(str(asm_path), 0, options), default=None
    )
    if not asm_path.exists() or asm_path.stat().st_size <= 0:
        raise RuntimeError(
            f"SaveAs3(Silent|Copy|AvoidRebuild) produced no file: "
            f"{asm_path} (rc={result!r})"
        )
    _telemetry.success(f"save assembly copy -> {asm_path} (rc={result!r})")


@_telemetry.traced("assembly.discard_copy_source")
def _discard_copy_source(adapter: Any) -> None:
    """Close the dirty untitled source left active by ``SaveAs3(..., Copy)``."""
    model = adapter.currentModel
    title = adapter._attempt(lambda: str(model.GetTitle()), default="")
    if not title:
        raise RuntimeError("cannot discard copy-saved assembly without its title")

    adapter.swApp.CloseDoc(title)
    still_open = adapter._attempt(
        lambda: adapter.swApp.GetOpenDocument(title), default=None
    )
    if still_open is not None:
        raise RuntimeError(f"copy-saved assembly source remained open: {title}")
    adapter.currentModel = None
    _telemetry.success(f"discard dirty assembly source {title!r}")


def _massprops_sidecar(asm_name: str):
    """Return the sidecar path holding an assembly's resolved-geometry fingerprint.

    SolidWorks updates save metadata (and therefore md5) on every in-place save,
    which would cascade no-op refreshes up parent assemblies in doit. Gating
    re-saves on this fingerprint keeps unchanged assemblies byte-stable. Stored
    under gitignored ``cad/out/sldasm``.
    """
    return OUT_SLDASM / f".{asm_name}.massprops.sha"


def _invalidate_massprops_proof(sidecar: Any) -> None:
    """Revoke persisted mass-properties proof before replacing or certifying it."""
    sidecar.unlink(missing_ok=True)


def saved_rebuild_status(adapter: Any, model: Any = None) -> int:
    """Read ``IModelDocExtension.NeedsRebuild2`` from the active document."""
    target = adapter.currentModel if model is None else model
    extension = _read_member(target, "Extension")
    if extension is None:
        raise RuntimeError("active document has no IModelDocExtension")
    status = _read_member(extension, "NeedsRebuild2")
    if status is None:
        raise RuntimeError("IModelDocExtension.NeedsRebuild2 is unavailable")
    return int(status)


def assert_saved_rebuild_clean(adapter: Any, label: str) -> None:
    """Fail when a freshly opened saved assembly still requests a rebuild."""
    status = saved_rebuild_status(adapter)
    if status != 0:  # swModelRebuildStatus_e bitmask: 1 non-frozen, 2 frozen
        raise RuntimeError(
            f"{label}.SLDASM opens with NeedsRebuild2={status}; "
            "the persisted model was not fully rebuilt before save"
        )
    _telemetry.success(f"saved rebuild state clean ({label})")


def final_rebuild_before_save(adapter: Any, label: str, model: Any = None) -> None:
    """Deep-rebuild after all gates and prove the exact state being saved clean.

    Interference/health inspection can touch solve state after an earlier
    rebuild.  This final chokepoint runs after every mutating/gating operation,
    immediately before Save3/SaveAs3, so the persisted assembly cannot inherit
    a non-frozen ``NeedsRebuild2`` flag (issue #202).
    """
    target = adapter.currentModel if model is None else model
    with _telemetry.span("assembly.final_rebuild", asm=label) as sp:
        rebuilt = adapter._attempt(lambda: target.ForceRebuild3(False), default=None)
        status = saved_rebuild_status(adapter, target)
        sp.set_attribute("needs_rebuild", status)
        if rebuilt is False or rebuilt is None:
            raise RuntimeError(f"{label}: final ForceRebuild3 returned {rebuilt!r}")
        if status != 0:
            raise RuntimeError(
                f"{label}: final rebuild left NeedsRebuild2={status}; refusing save"
            )
        _telemetry.success(f"final rebuild clean before save ({label})")


def _save_native_assembly(
    adapter: Any, model: Any, asm_name: str, options: int
) -> tuple[bool, int, int]:
    """Consume makepy's Save3 retval/errors/warnings, never a truthy failure tuple."""
    _mark_assembly_display_data(adapter, model, asm_name)
    result = adapter._attempt(lambda: model.Save3(options, 0, 0), default=None)
    if (
        not isinstance(result, tuple)
        or len(result) != 3
        or not isinstance(result[0], bool)
        or not isinstance(result[1], int)
        or not isinstance(result[2], int)
    ):
        raise RuntimeError(f"{asm_name}: Save3 returned invalid native result {result!r}")
    ok, errors, warnings = result
    _telemetry.info(
        f"{asm_name}: Save3({options}) ok={ok}, errors={errors}, warnings={warnings}"
    )
    if not ok or errors:
        raise RuntimeError(
            f"{asm_name}: Save3 failed: ok={ok}, errors={errors}, warnings={warnings}"
        )
    return ok, errors, warnings


def reconcile_saved_rebuild_state(
    adapter: Any, asm_name: str, asm_path: Any
) -> None:
    """Reconcile saved rebuild state and display flags without writing children.

    ``ForceRebuild3(False)`` dirties referenced child parts in memory, causing
    a copy or in-place save to write rebuild stamps absent from disk so a fresh
    open reports ``NeedsRebuild2 != 0`` (proven by ``probe_rebuild_matrix.py``
    and ``probe_child_dirty.py``). Reopening from disk leaves children clean,
    and ``EditRebuild3`` does not dirty them.

    Every non-rest configuration is shown, ``EditRebuild3``-ed, and marked with
    ``AddRebuildSaveMark`` before the rest configuration (needed once
    ``Default Simplified`` existed, paper-drive c85a21ec4), followed by one
    ``Save3`` and a clean reopen check. Clean artifacts stay byte-identical.
    """
    assert_saved_display_data(asm_path)
    adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
    with _telemetry.span("assembly.reconcile_rebuild", asm=asm_name) as sp:
        adapter.open_model(str(asm_path))
        model = _early_bound(adapter.currentModel, "IModelDoc2")
        status = saved_rebuild_status(adapter, model)
        sp.set_attribute("needs_rebuild_on_open", status)
        if status == 0:
            _telemetry.success(
                f"saved artifact already clean and display-complete, no reconcile ({asm_name})"
            )
            return
        rest = active_configuration_name(adapter, model)
        _invalidate_massprops_proof(_massprops_sidecar(asm_name))
        names = [str(name) for name in (model.GetConfigurationNames() or ())]
        if rest not in names:
            raise RuntimeError(f"{asm_name}: active configuration {rest!r} not in {names}")
        for name in [name for name in names if name != rest] + [rest]:
            if active_configuration_name(adapter, model) != name and not bool(
                model.ShowConfiguration2(name)
            ):
                raise RuntimeError(f"{asm_name}: reconcile ShowConfiguration2({name!r}) refused")
            rebuilt = adapter._attempt(lambda: model.EditRebuild3(), default=None)
            if rebuilt is False or rebuilt is None:
                raise RuntimeError(
                    f"{asm_name}: reconcile EditRebuild3 in {name!r} returned {rebuilt!r}"
                )
            configuration = _early_bound(model.GetConfigurationByName(name), "IConfiguration")
            configuration.AddRebuildSaveMark = True
            if not bool(configuration.AddRebuildSaveMark):
                raise RuntimeError(f"{asm_name}: {name!r} rebuild-save mark did not set")
        result = _save_native_assembly(adapter, model, asm_name, 1)
        in_mem = saved_rebuild_status(adapter, model)
        if in_mem != 0:
            raise RuntimeError(
                f"{asm_name}: reconcile left NeedsRebuild2={in_mem} after EditRebuild3+Save3 "
                f"(save result={result!r})"
            )
        adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
        adapter.open_model(str(asm_path))
        model = _early_bound(adapter.currentModel, "IModelDoc2")
        if active_configuration_name(adapter, model) != rest:
            raise RuntimeError(f"{asm_name}: reconciled saved active configuration changed from {rest!r}")
        status_on_reopen = saved_rebuild_status(adapter, model)
        sp.set_attribute("needs_rebuild_on_reopen", status_on_reopen)
        if status_on_reopen != 0:
            states = "; ".join(
                f"{name}: NeedsRebuild={bool(configuration.NeedsRebuild)}, "
                f"AddRebuildSaveMark={bool(configuration.AddRebuildSaveMark)}"
                for name in names
                for configuration in [
                    _early_bound(model.GetConfigurationByName(name), "IConfiguration")
                ]
            )
            raise RuntimeError(
                f"{asm_name}: reconciled .SLDASM still opens with "
                f"NeedsRebuild2={status_on_reopen} ({states})"
            )
        assert_saved_display_data(asm_path)
        _telemetry.success(
            f"saved rebuild state and display data complete ({asm_name}, was {status})"
        )


def rebuild_if_needed_before_save(adapter: Any, label: str, model: Any = None) -> bool:
    """Rebuild at the save chokepoint only if ``NeedsRebuild2`` is non-zero;
    return whether it rebuilt.

    Ignores ``GetSaveFlag`` because camera changes set it without invalidating
    model geometry.
    """
    target = adapter.currentModel if model is None else model
    status = saved_rebuild_status(adapter, target)
    if status != 0:
        _telemetry.event("assembly.final_rebuild_required", asm=label, status=status)
        final_rebuild_before_save(adapter, label, target)
        return True
    _telemetry.event("assembly.final_rebuild_skipped", asm=label)
    _telemetry.success(f"solve state already clean before save ({label})")
    return False


def _solved_mass_properties(adapter: Any, span: Any) -> Any:
    """Read mass properties of the active model without a redundant deep rebuild.

    ``adapter.get_mass_properties()`` calls ``ForceRebuild3(False)`` (median
    169 s on top assembly, 79 s on drive-train, 30 days to 2026-09-27). When
    ``NeedsRebuild2 == 0``, reads ``CreateMassProperty2`` (``IMassProperty2``)
    directly using the adapter's unit conversions; falls back to
    ``adapter.get_mass_properties()`` if dirty or unavailable.

    Raises on any incomplete or non-finite read instead of zero-filling, so two
    placeholder digests can never falsely match and skip refresh gates.
    """
    from solidworks_mcp.adapters.base import (
        AdapterResult,
        AdapterResultStatus,
        MassProperties,
    )

    model = adapter.currentModel
    status = saved_rebuild_status(adapter, model)
    span.set_attribute("needs_rebuild", status)
    mass_props = None
    if status == 0:
        # Clear pre-selection so CreateMassProperty2 measures the whole model.
        adapter._attempt(lambda: model.ClearSelection2(True), default=None)
        ext = adapter._attempt(
            lambda: _early_bound(model.Extension, "IModelDocExtension"),
            default=None,
        )
        if ext is not None:
            mass_props = adapter._attempt(
                lambda: _early_bound(ext.CreateMassProperty2(), "IMassProperty2"),
                default=None,
            )
    if mass_props is None:
        span.set_attribute("rebuild_skipped", False)
        return adapter.get_mass_properties()
    span.set_attribute("rebuild_skipped", True)
    return AdapterResult(
        status=AdapterResultStatus.SUCCESS,
        data=MassProperties(**_fast_mass_properties(adapter, mass_props)),
    )


def _fast_mass_properties(adapter: Any, mass_props: Any) -> dict[str, Any]:
    """``MassProperties`` fields from an ``IMassProperty2`` in the adapter's units.
    Raises when any read fails or is not the expected finite number(s)."""
    mass_props.UseSystemUnits = True
    recalc = adapter._attempt(lambda: mass_props.Recalculate(), default=None)
    if not recalc:
        raise RuntimeError(
            f"IMassProperty2.Recalculate() returned {recalc!r}; refusing to "
            "fingerprint an incomplete mass-property read"
        )

    def _numbers(label: str, value: Any, count: int) -> list[float]:
        if isinstance(value, (list, tuple)) and len(value) >= count:
            items = value[:count]
            if all(
                isinstance(v, (int, float))
                and not isinstance(v, bool)
                and math.isfinite(v)
                for v in items
            ):
                return [float(v) for v in items]
        raise RuntimeError(
            f"IMassProperty2.{label} returned {value!r}; refusing to fingerprint "
            "an incomplete mass-property read"
        )

    def _scalar(name: str) -> float:
        value = adapter._attempt(lambda: getattr(mass_props, name), default=None)
        return _numbers(name, [value], 1)[0]

    volume, surface_area, mass = (_scalar(n) for n in ("Volume", "SurfaceArea", "Mass"))
    com = _numbers(
        "CenterOfMass", adapter._attempt(lambda: mass_props.CenterOfMass, default=None), 3
    )
    moi = _numbers(
        "GetMomentOfInertia(0)",
        adapter._attempt(lambda: mass_props.GetMomentOfInertia(0), default=None),
        9,
    )
    return {
        "volume": volume * 1e9,
        "surface_area": surface_area * 1e6,
        "mass": mass,
        "center_of_mass": [com[0] * 1000, com[1] * 1000, com[2] * 1000],
        "moments_of_inertia": {
            "Ixx": moi[0],
            "Iyy": moi[4],
            "Izz": moi[8],
            "Ixy": moi[1],
            "Ixz": moi[2],
            "Iyz": moi[5],
        },
    }


@_telemetry.traced("assembly.geometry_digest", label_param="asm_name")
def assembly_geometry_digest(adapter: Any, asm_name: str) -> str:
    """Deterministic fingerprint of resolved assembly geometry across non-simplified configs.

    Hashes exact-BREP mass properties plus every top-level component's rounded
    pose (aggregates alone miss light components shifting, codex #241). Changes
    when geometry changes or a part moves >= 0.1 mm, while ignoring save metadata
    and PID churn on from-scratch part rebuilds (codex #83; observed pivot-shaft
    61710 -> 61000 B). Leaves the rest configuration active.

    Part-level appearance-only edits do not change this digest (re-render
    ancestors by deleting the target). ``Default Simplified`` is tracked via its
    configuration comment in ``sync_simplified_configuration`` to avoid doubling
    the ~80-160 s config switch on every refresh.
    """
    configs = [
        cfg
        for cfg in check("list configurations", adapter.list_configurations())
        if not is_simplified(cfg)
    ]
    rest = "Default" if "Default" in configs else (configs[0] if configs else None)
    # Skip config switching for single-config assemblies (~80-160 s on top).
    multi = len(configs) > 1

    def activate_resolved(cfg: str) -> None:
        """Activate and explicitly solve one config after a lazy switch."""
        if active_configuration_name(adapter) == cfg:
            return
        check(f"activate {cfg}", adapter.set_active_configuration(cfg))
        with _telemetry.span(
            "geometry_digest.resolve_configuration", configuration=cfg
        ) as rsp:
            rebuilt = adapter._attempt(
                lambda: adapter.currentModel.ForceRebuild3(False), default=None
            )
            status = saved_rebuild_status(adapter)
            rsp.set_attribute("needs_rebuild", status)
            if rebuilt is False or rebuilt is None:
                raise RuntimeError(
                    f"{asm_name}: ForceRebuild3 failed after activating {cfg!r}"
                )
            if status != 0:
                raise RuntimeError(
                    f"{asm_name}: configuration {cfg!r} still has "
                    f"NeedsRebuild2={status} after ForceRebuild3"
                )

    rows: list[Any] = []
    for cfg in configs:
        if multi:
            activate_resolved(cfg)
        with _telemetry.span(
            "geometry_digest.mass_properties", configuration=cfg
        ) as msp:
            res = _solved_mass_properties(adapter, msp)
        if not res.is_success:
            raise RuntimeError(
                f"{asm_name}: get_mass_properties failed for config {cfg!r}: "
                f"{res.error}"
            )
        mp = res.data
        moi = mp.moments_of_inertia
        rows.append(
            (
                cfg,
                round(float(mp.mass), 6),
                round(float(mp.volume), 3),
                round(
                    float(mp.surface_area), 3
                ),  # catches edits that preserve mass+volume+inertia
                tuple(round(float(c), 4) for c in mp.center_of_mass),
                tuple(
                    round(float(moi[k]), 4)
                    for k in ("Ixx", "Iyy", "Izz", "Ixy", "Ixz", "Iyz")
                ),
            )
        )
        # Fold rounded top-level component poses into the digest (codex #241) so
        # light-part branch flips (>= 0.1 mm) invalidate the fingerprint while
        # ~1e-12 solver noise stays absorbed. Child-internal clashes are caught
        # by verify:soundness. Use one GetComponents walk instead of per-name
        # component_transform() lookups (~140 s on 122 parts vs ~seconds) with
        # identical row shape and sorting.
        asm = _early_bound(
            adapter.currentModel, "IAssemblyDoc"
        )  # IAssemblyDoc for GetComponents (same dispatch)
        with _telemetry.span(
            "geometry_digest.component_poses", configuration=cfg
        ) as psp:
            comps = by_name(
                adapter._attempt(lambda: asm.GetComponents(True), default=None)
            )
            psp.set_attribute("components", len(comps))
            pose_rows = []
            for name, comp in comps:
                a16 = [
                    float(v)
                    for v in _early_bound(comp.Transform2, "IMathTransform").ArrayData
                ]
                pose_rows.append(
                    (
                        name,
                        tuple(round(v, 6) for v in a16[0:9]),
                        tuple(round(v, 4) for v in a16[9:12]),
                    )
                )
        rows.extend((cfg, *pr) for pr in sorted(pose_rows))
    if multi and rest is not None:
        activate_resolved(rest)
    return hashlib.sha256(repr(rows).encode("utf-8")).hexdigest()


def select_mates_folder(adapter: Any, model: Any = None) -> bool:
    """Select the active assembly's Mates folder (``MateGroup``) for ``AutoMateRepair``.

    Scans from the end of the feature tree first (usually the last feature),
    falling back to a full forward walk if an in-context feature pushed it back."""
    if model is None:
        model = adapter.currentModel
    model = _early_bound(model, "IModelDoc2")
    count = int(adapter._attempt(lambda: model.GetFeatureCount(), default=0) or 0)
    for i in range(min(count, 8)):  # MateGroup is the last top-level feature (i=0)
        feat = adapter._attempt(
            lambda i=i: model.FeatureByPositionReverse(i), default=None
        )
        if feat is None:
            continue
        feat = _early_bound(feat, "IFeature")
        if (
            str(adapter._attempt(lambda f=feat: f.GetTypeName2(), default=""))
            == "MateGroup"
        ):
            return bool(
                adapter._attempt(lambda f=feat: f.Select2(False, 0), default=False)
            )
    feat = adapter._attempt(lambda: model.FirstFeature(), default=None)
    while feat is not None:
        feat = _early_bound(feat, "IFeature")
        if (
            str(adapter._attempt(lambda f=feat: f.GetTypeName2(), default=""))
            == "MateGroup"
        ):
            return bool(
                adapter._attempt(lambda f=feat: f.Select2(False, 0), default=False)
            )
        feat = adapter._attempt(lambda f=feat: f.GetNextFeature(), default=None)
    return False


def _rebuild_faults(adapter: Any) -> list[str]:
    """Non-warning What's Wrong entries for the active model, formatted for a log."""
    return [
        f"{name} [{_FEATURE_ERROR.get(code, code)}]"
        for name, code, warn in whats_wrong(adapter, adapter.currentModel)
        if not warn
    ]


def repair_dangling_mates(adapter: Any, model: Any = None) -> int:
    """Run ``IAssemblyDoc.AutoMateRepair`` to re-bind mates dangling after a part rebuild.

    Returns the reported repaired count. Its return code is advisory (it
    reports ``PartialSuccess`` with already-valid mates in ``FailedMates``),
    so callers must check a fresh ``whats_wrong`` and the standard gates.
    """
    raw_model = adapter.currentModel if model is None else model
    asm = _early_bound(raw_model, "IAssemblyDoc")
    if not select_mates_folder(adapter, raw_model):
        log("AutoMateRepair: could not select the Mates folder -- skipping repair")
        return 0
    # Early-bound IAssemblyDoc::AutoMateRepair returns its two [out] arrays in the
    # tuple (retval, processed, failed); pass nothing and consume the tuple.
    result = adapter._attempt(lambda: asm.AutoMateRepair(), default=None)
    ret, processed, failed = result if result else (-1, None, None)
    n_proc = len(list(processed or [])) if processed is not None else 0
    n_fail = len(list(failed or [])) if failed is not None else 0
    log(
        f"AutoMateRepair: ret={ret} (1=PartialSuccess is normal) "
        f"re-bound {n_proc} mate(s), {n_fail} already-valid skipped"
    )
    return n_proc


def save_assembly_in_place(
    adapter: Any,
    asm_name: str,
    geometry_changed: bool,
    *,
    model: Any = None,
) -> bool:
    """Save ``<asm_name>.SLDASM`` in place with a silent ``ModelDoc2.Save3``.

    Bypasses ``adapter.save_file`` because ``save_file(path)`` closes and
    deletes an opened-in-place doc (destroyed ``dt-drive-train.SLDASM`` twice),
    and ``save_file()`` passes ``None`` for byref args and falls back to the
    blocking ``Save()`` modal. Uses ``Silent (1) | AvoidRebuildOnSave (8)``
    with literal 0 for the two [out] slots (proven by ``repro_inplace_save.py``)
    and omits ``SaveReferenced (4)`` so referenced parts are never rewritten.

    Skips saving when ``geometry_changed``, Number/Revision/Material Title, and
    Title are all unchanged so no-op refreshes stay byte-identical; otherwise
    forces a rewrite via ``SetSaveFlag`` + ``Save3`` and asserts mtime advanced.
    """
    asm = _early_bound(adapter.currentModel if model is None else model, "IModelDoc2")
    identity_changed = _ensure_assembly_identity(adapter, asm_name, asm)
    title_changed = _ensure_assembly_title(adapter, asm_name, asm)
    must_save = geometry_changed or identity_changed or title_changed
    sldasm = OUT_SLDASM / f"{asm_name}.SLDASM"
    if not must_save:
        assert_saved_display_data(sldasm)
        # No-op refresh: geometry and metadata match last save; skip rewrite to keep md5.
        log(
            f"{sldasm.name}: geometry, Number, Revision, Material Title and Title "
            "unchanged -- .SLDASM left intact (no md5 bump)"
        )
        return False

    assert_saved_display_data(sldasm)
    # This is the shared last-mile chokepoint for refreshes, config hooks, and
    # verify --auto-repair. The caller may already have deep-rebuilt and then run
    # read-only gates; trust that resolved state while NeedsRebuild2 stays clean,
    # but rebuild loud if any intervening operation actually dirtied the solver.
    rebuild_if_needed_before_save(adapter, asm_name, asm)

    if not bool(adapter._attempt(lambda: asm.GetSaveFlag(), default=True)):
        log(f"{sldasm.name} reported clean -- forcing rewrite for md5 propagation")
        adapter._attempt(lambda: asm.SetSaveFlag(), default=None)

    _invalidate_massprops_proof(_massprops_sidecar(asm_name))
    before = sldasm.stat().st_mtime
    options = 1 | 8  # swSaveAsOptions_Silent | swSaveAsOptions_AvoidRebuildOnSave
    ret, err, warn = _save_native_assembly(adapter, asm, asm_name, options)

    after = sldasm.stat().st_mtime
    if after <= before:
        raise RuntimeError(
            f"{sldasm.name} mtime unchanged after Save3(Silent) "
            f"(ret={ret}, err={err}, warn={warn})"
        )
    assert_saved_display_data(sldasm)
    log(f"saved {sldasm.name} via Save3(Silent) (ret={ret}, err={err}, warn={warn})")
    return True


def refresh_assembly(
    adapter: Any,
    asm_name: str,
    views: Iterable[str] = DEFAULT_VIEWS,
    allowed_pairs: Mapping[frozenset[str], float] | None = None,
    *,
    native_contact_check: Callable[[Any, str], None] | None = None,
) -> dict[str, str]:
    """Reload an assembly's referenced parts in place (incremental rebuild).

    Reopens the ``.SLDASM`` and force-rebuilds every configuration to pick up
    updated parts without a ~500 s from-scratch rebuild. If What's Wrong reports
    a non-warning fault (e.g. a mate dangling after part re-IDing), runs
    ``AutoMateRepair`` and re-checks before raising.

    When the geometry fingerprint moved, a mate was repaired, or metadata
    changed, runs the DOF, interference, and deep-health gates and re-saves.
    Channel and summing assemblies also run static native spring contact on
    every refresh because its bounds are finer than the 0.1 mm pose rounding.
    """
    if asm_name in ("ch-channel", "sm-summing") and native_contact_check is None:
        raise ValueError(f"{asm_name} assembly requires native_contact_check")
    asm_path = (OUT_SLDASM / f"{asm_name}.SLDASM").resolve()
    if not asm_path.exists():
        raise RuntimeError(f"missing assembly {asm_path}; build it from scratch first")
    # Refuse incomplete, unknown or damaged persisted data before any native write.
    assert_saved_display_data(asm_path)
    with _telemetry.span("open", asm=asm_name):
        check(f"open {asm_name}", adapter.open_model(str(asm_path)))
        opened_rebuild_status = saved_rebuild_status(adapter)
    # A refreshed part may have gained, lost or changed its "<cfg> Simplified",
    # so the drawing configuration is re-pointed and re-fingerprinted before
    # the per-config rebuild below proves it clean; any change forces the save.
    simplified_changes = sync_simplified_configuration(adapter, asm_name, verify=False)
    configs = check("list configurations", adapter.list_configurations())
    log(f"refresh {asm_name}: {len(configs)} configuration(s): {configs}")
    # The deterministic export/rest pose: Default is the saved, rendered pose the
    # top-level assembly references, and the DOF gate runs on it.
    rest = "Default" if "Default" in configs else (configs[0] if configs else None)

    # Force-rebuild every configuration to catch config-specific breaks;
    # intentional free DOF are not What's Wrong faults.
    repaired_any = False
    with _telemetry.span("rebuild_configs", count=len(configs)):
        for cfg in configs:
            with _telemetry.span("rebuild_config", config=cfg):
                if active_configuration_name(adapter) != cfg:
                    check(
                        f"activate {cfg}", adapter.set_active_configuration(cfg)
                    )
                adapter._attempt(
                    lambda: adapter.currentModel.ForceRebuild3(False), default=None
                )
                faults = _rebuild_faults(adapter)
                if faults:
                    # A from-scratch part rebuild can re-ID faces its mates
                    # selected. Auto-heal with AutoMateRepair and verify via
                    # the re-read below plus the standard gates.
                    log(
                        f"refresh {asm_name}: configuration {cfg!r} has {len(faults)} "
                        f"rebuild fault(s) (dangling mate / re-IDed face?); auto-healing ..."
                    )
                    repaired_any = repair_dangling_mates(adapter) > 0 or repaired_any
                    adapter._attempt(
                        lambda: adapter.currentModel.ForceRebuild3(False), default=None
                    )
                    faults = _rebuild_faults(adapter)
                if faults:
                    raise RuntimeError(
                        f"refresh {asm_name}: configuration {cfg!r} STILL has rebuild faults "
                        f"after AutoMateRepair (unhealable -- escalate to a full rebuild: "
                        f"delete the .SLDASM target + `doit assembly:{asm_name}`): "
                        + ", ".join(faults)
                    )
                log(f"refresh {asm_name}: configuration {cfg} rebuilt clean")

    # Back to the rest pose for the gates + save: the saved active config and the
    # exported PNGs must match the from-scratch build's deterministic pose.
    if rest is not None and active_configuration_name(adapter) != rest:
        with _telemetry.span("reactivate", config=rest):
            check(f"re-activate {rest}", adapter.set_active_configuration(rest))

    # Establish the solved state inspected by the fingerprint and gates. The save
    # chokepoint performs one final idempotent rebuild after those reads.
    final_rebuild_before_save(adapter, asm_name)

    # Fingerprint before the broad gates (v0.18 perf finding 4) to skip
    # Save3 and broad DOF/interference/health gates on unchanged geometry
    # (AutoMateRepair still forces the changed path). Static spring contact
    # always runs below for channel/summing because its calibrated bounds are
    # finer than the 0.1 mm pose rounding.
    digest = assembly_geometry_digest(adapter, asm_name)
    sidecar = _massprops_sidecar(asm_name)
    try:
        prev = sidecar.read_text(encoding="utf-8").strip()
    except OSError:
        prev = None
    persisted_dirty = opened_rebuild_status != 0
    geometry_changed = (
        prev != digest or repaired_any or persisted_dirty or simplified_changes > 0
    )
    if persisted_dirty:
        _telemetry.warn(
            f"refresh {asm_name}: saved artifact opened with "
            f"NeedsRebuild2={opened_rebuild_status}; forcing gates + clean re-save"
        )
    if asm_name in ("ch-channel", "sm-summing"):
        # Revoke the previous certificate before either the changed-save path or
        # the byte-stable no-op path attempts strict native certification.
        # Failure to remove it aborts before any save or reconciliation.
        _invalidate_massprops_proof(sidecar)

    if geometry_changed:
        # Gates: each already raises a RuntimeError naming the culprit. No
        # fallback: a failure leaves the .SLDASM untouched (the save below
        # never runs).
        # The explicit final rebuild immediately above established the solved
        # state. Reuse it across the read-only gates instead of paying two more
        # whole-model ForceRebuild3 calls (issue #326).
        assert_manifest_dof_state(adapter, asm_name, resolve=False)
        # allowed_pairs is threaded in by refresh_assembly.py instead of looked
        # up here so press-fit contract modules stay out of every assembly
        # script's recipe closure (codex #359).
        check_no_interference(adapter, allowed_pairs=allowed_pairs)
        assert_model_healthy(adapter, label=asm_name, deep=True, rebuilt=True)
    else:
        # The expensive broad gates may reuse the previous proof for identical
        # resolved geometry. Strict spring contact cannot: the pose fingerprint's
        # 0.1 mm rounding is much coarser than its calibrated distance bounds.
        _telemetry.event("refresh.noop_broad_gates_skipped", asm=asm_name)
        log(
            f"refresh {asm_name}: fingerprint unchanged, no repairs -- broad "
            "DOF/interference/health gates reused"
        )

    with _telemetry.span("save", asm=asm_name, changed=geometry_changed):
        if geometry_changed:
            set_isometric_view(
                adapter
            )  # opens isometric; only when we actually re-save
        saved = save_assembly_in_place(adapter, asm_name, geometry_changed)

    # Same #267 reconcile the full-build path runs: the in-place Save3 followed a
    # final_rebuild_before_save (ForceRebuild3(False)) that dirtied the children in
    # memory, so a fresh open would report needs-rebuild. Only when we actually
    # re-saved: a no-op reload leaves the reconciled artifact byte-stable.
    if saved:
        reconcile_saved_rebuild_state(adapter, asm_name, asm_path)

    if asm_name in ("ch-channel", "sm-summing"):
        if native_contact_check is None:
            raise ValueError(f"{asm_name} assembly requires native_contact_check")
        native_contact_check(adapter, asm_name)

    # Publish proof only after every persisted native check has succeeded.
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(digest + "\n", encoding="utf-8")
    artefacts = {"assembly": str(asm_path)}
    artefacts.update(_export_assembly_images(adapter, asm_name, views))
    return artefacts

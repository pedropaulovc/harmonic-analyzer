"""Blind extrudes and cuts that start off their sketch plane.

Separate module so edits affect only recipes that use this scope.

A wall of a built-up part is often sized where it meets a faced plane that
is not its sketch plane.  ``FeatureExtrusion3`` / ``FeatureCut3`` take the
start offset and the direction as flags whose meaning the seat decides
(``build_ms_stick``: a flag read the other way flared a cut), so each
feature is asked for in its likeliest form first and accepted by what it
does to the solid: its volume change must be the closed form of its prism.
A form that changes the solid by anything else is undone and the next one
tried.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import _telemetry
from _com import _bind, _com_invoke, _early_bound
from _dimensions import _display_dimensions
from _feature_tree import _feature_by_name, name_last_feature

_BLIND = 0  # swEndConditions_e.swEndCondBlind
_START_OFFSET = 3  # swStartConditions_e.swStartOffset
# An undone trial must leave the solid as it found it (mm^3).
_UNDO_VOLUME_TOL = 1e-3


@dataclass(frozen=True)
class OffsetForm:
    """One way to ask for the feature: Dir, StartOffset (signed mm) and
    FlipStartOffset."""

    reverse: bool
    start: float
    flip_start: bool

    def __str__(self) -> str:
        return f"Dir={self.reverse} StartOffset={self.start:+g} FlipStartOffset={self.flip_start}"


def offset_forms(*, cut: bool, start: float, along_normal: bool) -> tuple[OffsetForm, ...]:
    """The forms to try for a feature that starts ``start`` mm along the sketch
    normal and runs along that normal or against it; likeliest first.

    Proven on bosses: (Dir False, offset s) starts at s for either sign of s
    and runs along the normal; (Dir True, offset s, flipped) starts at -s and
    runs against it.  A boss runs along the normal by default, a cut against
    it.  The first start below is the one every reading of those agrees on;
    the others cover the readings that differ.
    """
    reverse = along_normal if cut else not along_normal
    first = (start, False) if along_normal else (-start, True)
    starts = [first]
    for candidate in ((start, False), (-start, True), (-start, False), (start, True)):
        if candidate not in starts:
            starts.append(candidate)
    if start == 0.0:
        starts = [(0.0, False)]
    return tuple(OffsetForm(reverse, offset, flipped) for offset, flipped in starts)


def _arguments(form: OffsetForm, cut: bool, depth: float) -> tuple:
    """FeatureExtrusion3's 23 arguments, or FeatureCut3's 26."""
    head = (
        True,  # Sd: single-ended
        False,  # Flip side to cut
        form.reverse,  # Dir
        _BLIND,
        _BLIND,  # T1, T2
        depth / 1000.0,
        0.0,  # D1, D2
        False,
        False,  # Dchk1, Dchk2: no draft
        False,
        False,  # Ddir1, Ddir2
        0.0,
        0.0,  # Dang1, Dang2
        False,
        False,  # OffsetReverse1/2
        False,
        False,  # TranslateSurface1/2
    )
    tail = (_START_OFFSET, form.start / 1000.0, form.flip_start)
    if cut:
        # NormalCut, UseFeatScope, UseAutoSelect, then the assembly-feature flags.
        return (*head, False, False, True, False, False, False, *tail)
    return (*head, True, False, True, *tail)  # Merge, UseFeatScope, UseAutoSelect


def _create(adapter: Any, sketch_name: str, cut: bool, arguments: tuple) -> Any:
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = adapter.currentModel
    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(
        sketch_name, "SKETCH", 0, 0, 0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(f"offset extrude: cannot select sketch {sketch_name!r}")
    manager = model.FeatureManager
    create = manager.FeatureCut3 if cut else manager.FeatureExtrusion3
    feature, error = adapter._attempt_with_error(lambda: create(*arguments))
    model.ClearSelection2(True)
    if not feature:
        return None, str(error)
    return feature, ""


def _solid_volume(adapter: Any, label: str) -> float:
    """The part's volume (mm^3); zero before the first solid exists."""
    part = _early_bound(adapter.currentModel, "IPartDoc")
    if not tuple(part.GetBodies2(0, False) or ()):  # swBodyType_e.swSolidBody
        return 0.0
    mass = adapter.get_mass_properties()
    if not mass.is_success:
        raise RuntimeError(f"{label}: get_mass_properties failed: {mass.error}")
    return float(mass.data.volume)


def assert_undrafted(adapter: Any, feature_name: str, depth: float) -> None:
    """Read one feature's depth back and prove it carries no draft."""
    feature = _early_bound(_feature_by_name(adapter, feature_name), "IFeature")
    definition = feature.GetDefinition()
    if definition is None:
        raise RuntimeError(f"{feature_name}: missing native extrusion definition")
    definition = _early_bound(definition, "IExtrudeFeatureData2")
    read_depth = float(definition.GetDepth(True)) * 1000.0
    drafted = bool(definition.GetDraftWhileExtruding(True))
    if drafted or abs(read_depth - depth) > 1e-6:
        raise RuntimeError(
            f"{feature_name}: expected {depth:g} mm without draft; got"
            f" depth {read_depth:.6g}, drafted={drafted}"
        )


@_telemetry.traced("feature.offset_extrude", label_param="label")
def offset_extrude(
    adapter: Any,
    sketch_name: str,
    feature_name: str,
    label: str,
    *,
    cut: bool,
    depth: float,
    forms: tuple[OffsetForm, ...],
    volume: float,
    change: float,
    tol: float,
) -> float:
    """Extrude (or cut) ``sketch_name`` blind ``depth`` mm, named
    ``feature_name``; returns the solid's new volume.

    ``volume`` is the solid before the feature and ``change`` what the prism
    must add to it (negative for a cut), to within ``tol`` mm^3.  Each form in
    ``forms`` is created in turn; the first that changes the solid by
    ``change`` stays, any other is undone and the solid proved restored.
    """
    tried: list[str] = []
    for form in forms:
        feature, error = _create(adapter, sketch_name, cut, _arguments(form, cut, depth))
        if feature is None:
            tried.append(f"[{form}] refused ({error})")
            continue
        after = _solid_volume(adapter, label)
        if abs(after - volume - change) <= tol:
            name_last_feature(adapter, feature_name)
            assert_undrafted(adapter, feature_name, depth)
            _telemetry.success(
                f"{label}: {feature_name} [{form}] changed the solid by"
                f" {after - volume:+.1f} mm^3 (prism {change:+.1f})"
            )
            return after
        tried.append(f"[{form}] changed the solid by {after - volume:+.1f} mm^3")
        adapter.currentModel.EditUndo2(1)
        restored = _solid_volume(adapter, label)
        if abs(restored - volume) > _UNDO_VOLUME_TOL:
            raise RuntimeError(
                f"{label}: undoing [{form}] left {restored - volume:+.4f} mm^3;"
                f" tried {tried}"
            )
    raise RuntimeError(
        f"{label}: no form changed the solid by the prism's"
        f" {change:+.1f} mm^3 (+/-{tol:g}): " + "; ".join(tried)
    )


def name_feature_dimensions(adapter: Any, feature_name: str, *, lengths: dict[str, float]) -> None:
    """Name an offset feature's own dimensions by what each reads.

    An offset extrude carries its depth and its start offset in an order
    nothing promises; ``lengths`` (mm) gives each wanted name's value, and
    each must match exactly one of the feature's dimensions.
    """
    wanted = {name: abs(value) / 1000.0 for name, value in lengths.items()}
    feature = _feature_by_name(adapter, feature_name)
    readings = [
        (dimension, abs(float(_com_invoke(dimension, "IDimension", "SystemValue"))))
        for dimension in _display_dimensions(feature, feature_name)
    ]
    for name, value in wanted.items():
        matches = [
            dimension for dimension, reading in readings if abs(reading - value) < 1e-9
        ]
        if len(matches) != 1:
            raise RuntimeError(
                f"{feature_name}: {len(matches)} dimensions read {name}'s {value:g};"
                f" the feature reads {[reading for _d, reading in readings]}"
            )
        _bind(matches[0], "IDimension").Name = name
        _telemetry.success(f"dim {name}@{feature_name} = {value:g} (by value)")

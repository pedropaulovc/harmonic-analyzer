"""Declared process-global preference baselines and overrides.

Separate module so edits affect only recipes that use this scope.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

import _telemetry

# STL export preferences (swconst R2026x), shared with export_models.py:
# fine binary mesh in millimetres at the model origin (parsed by stl_bbox_mm).
PREF_STL_QUALITY = 78  # swSTLQuality -> 2 = fine


PREF_STL_UNITS = 211  # swExportStlUnits -> 0 = swMM


TOGGLE_STL_BINARY = 69  # swSTLBinaryFormat


TOGGLE_STL_ONE_FILE = 72  # swSTLComponentsIntoOneFile


TOGGLE_STL_NO_TRANSLATE = 71  # swSTLDontTranslateToPositive: keep model origin


TOGGLE_STL_SHOW_INFO = 70  # swSTLShowInfoOnSave: the per-file "Save <name>.STL?" modal


# Process-global SolidWorks preferences use declared baselines, not captured-and-restored
# ambient values: watchdog exits (86/87/88) call os._exit and skip finally, which would
# strand a mutated preference forever (2026-09-17 incident).
# Use enforce_preferences when required state == baseline, or depth-counted
# preference_override for temporary overrides.
@dataclass(frozen=True)
class PreferenceSpec:
    """Immutable family of SolidWorks user preferences and its declared baseline.

    Keys are swconst member names (resolved at runtime) or raw IDs for legacy
    export prefs. Mappings are wrapped in ``MappingProxyType`` so recipes cannot
    mutate declared baselines.
    """

    label: str
    integers: Mapping[str | int, int] = field(default_factory=dict)
    toggles: Mapping[str | int, bool] = field(default_factory=dict)
    baseline_integers: Mapping[str | int, int] = field(default_factory=dict)
    baseline_toggles: Mapping[str | int, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("integers", "toggles", "baseline_integers", "baseline_toggles"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))


# SHOW_INFO=False suppresses the save confirmation modal during unattended runs
# (codex review #12). Applied state matches the declared baseline.
STL_EXPORT_PREFERENCES = PreferenceSpec(
    label="stl-export",
    integers={PREF_STL_QUALITY: 2, PREF_STL_UNITS: 0},
    toggles={
        TOGGLE_STL_BINARY: True,
        TOGGLE_STL_ONE_FILE: True,
        TOGGLE_STL_NO_TRANSLATE: True,
        TOGGLE_STL_SHOW_INFO: False,
    },
)


def _preference_key(adapter: Any, key: str | int) -> int | None:
    """A raw id passes through; a member name is resolved through swconst."""
    if isinstance(key, int) and not isinstance(key, bool):
        return key
    return _preference_id(adapter, str(key))


def _read_preferences(adapter: Any, spec: PreferenceSpec) -> dict[str | int, Any]:
    """Current seat values for every key in ``spec`` (missing ones omitted)."""
    sw = adapter.swApp
    current: dict[str | int, Any] = {}
    for keys, accessor, cast in (
        (spec.integers or spec.baseline_integers, "GetUserPreferenceIntegerValue", int),
        (spec.toggles or spec.baseline_toggles, "GetUserPreferenceToggle", bool),
    ):
        read = getattr(sw, accessor, None)
        for key in keys:
            pref = _preference_key(adapter, key)
            if pref is None or read is None:
                continue
            value = adapter._attempt(lambda p=pref, r=read: r(p), default=None)
            if value is not None:
                current[key] = cast(value)
    return current


def _write_preferences(
    adapter: Any,
    spec: PreferenceSpec,
    integers: Mapping[str | int, int],
    toggles: Mapping[str | int, bool],
) -> dict[str, Any]:
    """Write ``integers`` and ``toggles``, then verify via readback.

    Returns a dict of refused keys instead of raising, because some prefs
    (e.g. document-scoped ``swSketchAddConstToRectEntity``) ignore system writes.
    """
    sw = adapter.swApp
    refused: dict[str, Any] = {}
    for values, writer, reader, cast in (
        (
            integers,
            "SetUserPreferenceIntegerValue",
            "GetUserPreferenceIntegerValue",
            int,
        ),
        (toggles, "SetUserPreferenceToggle", "GetUserPreferenceToggle", bool),
    ):
        write = getattr(sw, writer, None)
        read = getattr(sw, reader, None)
        for key, wanted in values.items():
            pref = _preference_key(adapter, key)
            if pref is None or write is None:
                refused[str(key)] = "unresolved"
                continue
            adapter._attempt(lambda p=pref, v=wanted, w=write: w(p, v), default=None)
            if read is None:
                continue
            got = adapter._attempt(lambda p=pref, r=read: r(p), default=None)
            if got is None or cast(got) != wanted:
                refused[str(key)] = f"wanted {wanted}, seat reports {got!r}"
    return refused


def _report_preference_state(
    spec: PreferenceSpec,
    stage: str,
    drift: Mapping[str | int, tuple[Any, Any]],
    refused: dict[str, Any],
) -> None:
    """One span event per stage (never one per preference), and a WARN only when
    the seat actually disagreed (drift is the evidence a seat was stranded)."""
    _telemetry.event(
        f"seat.preferences.{stage}",
        family=spec.label,
        drift=json.dumps({str(k): list(v) for k, v in drift.items()}, sort_keys=True),
        refused=json.dumps(refused, sort_keys=True),
    )
    if drift:
        _telemetry.warn(
            f"[seat] {spec.label}: {len(drift)} preference(s) differed from the "
            f"declared baseline at {stage} "
            + ", ".join(
                f"{key}={actual!r} (want {wanted!r})"
                for key, (actual, wanted) in sorted(drift.items(), key=repr)
            )
            + " -- a seat left mutated by an earlier run, now corrected",
            family=spec.label,
            stage=stage,
        )
    if refused:
        _telemetry.warn(
            f"[seat] {spec.label}: the seat refused {len(refused)} preference "
            f"write(s) at {stage}: {refused}",
            family=spec.label,
            stage=stage,
        )


def _drift_against(
    current: Mapping[str | int, Any],
    integers: Mapping[str | int, int],
    toggles: Mapping[str | int, bool],
) -> dict[str | int, tuple[Any, Any]]:
    """Keys whose read value differs from what this family declares."""
    wanted: dict[str | int, Any] = {**integers, **toggles}
    return {
        key: (current[key], value)
        for key, value in wanted.items()
        if key in current and current[key] != value
    }


def enforce_preferences(adapter: Any, spec: PreferenceSpec) -> dict[str | int, Any]:
    """Assert ``spec``'s required state on the seat; return the drift corrected.

    For families whose required state IS the declared baseline: there is no
    save and no restore, so no leaf (however it dies) can strand a value,
    and the next leaf cannot mistake a stranded value for "the original".
    Ambient state is never inherited: whatever the seat carried in is compared
    against the declaration, reported, and overwritten.
    """
    current = _read_preferences(adapter, spec)
    drift = _drift_against(current, spec.integers, spec.toggles)
    refused = _write_preferences(adapter, spec, spec.integers, spec.toggles)
    _report_preference_state(spec, "enforce", drift, refused)
    return {key: actual for key, (actual, _wanted) in drift.items()}


# Nesting depth per preference family (see preference_override). Module-global
# because the seat is: two nested overrides of the same family share one seat,
# whatever objects hold them.
_override_depth: dict[str, int] = {}


@contextlib.contextmanager
def preference_override(adapter: Any, spec: PreferenceSpec) -> Iterator[None]:
    """Apply ``spec``'s override and restore its declared baseline on outermost exit.

    Depth-counted per family so nested blocks do not restore the baseline while
    an outer block still relies on the override.
    """
    depth = _override_depth.get(spec.label, 0)
    _override_depth[spec.label] = depth + 1
    try:
        if depth == 0:
            current = _read_preferences(adapter, spec)
            drift = _drift_against(
                current, spec.baseline_integers, spec.baseline_toggles
            )
            refused = _write_preferences(adapter, spec, spec.integers, spec.toggles)
            _report_preference_state(spec, "override", drift, refused)
        yield
    finally:
        # Decrement depth before restoring so a restore error cannot pin depth > 0.
        _override_depth[spec.label] = depth
        if depth == 0:
            refused = _write_preferences(
                adapter, spec, spec.baseline_integers, spec.baseline_toggles
            )
            _report_preference_state(spec, "restore", {}, refused)


def _preference_id(adapter: Any, name: str) -> int | None:
    """Resolve a ``swUserPreference*_e`` member name to its runtime ID via swconst."""
    constants: Any = None
    with contextlib.suppress(Exception):  # not on a seat: offline gate / no pywin32
        from win32com.client import constants as sw_constants

        constants = sw_constants
    value = getattr(constants, name, None) if constants is not None else None
    if value is None:
        value = getattr(adapter, "constants", {}).get(name)
    return (
        int(value) if isinstance(value, int) and not isinstance(value, bool) else None
    )

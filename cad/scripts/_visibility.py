"""Saved-document display hygiene: hide construction geometry, and prove it."""

from __future__ import annotations

import time
from collections.abc import Iterator, Mapping
from typing import Any

from opentelemetry import trace

import _telemetry


@_telemetry.traced("appearance.blank_reference_geometry")
def blank_reference_geometry(
    adapter: Any, references: tuple[tuple[str, str], ...]
) -> None:
    """Keep named planes/axes selectable while hiding them from saved renders."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = adapter.currentModel
    model.ClearSelection2(True)
    for index, (name, kind) in enumerate(references):
        selected = model.Extension.SelectByID2(
            name,
            kind,
            0,
            0,
            0,
            index > 0,
            0,
            null_callout(),
            0,
        )
        if not selected:
            raise RuntimeError(f"cannot select {name!r} to hide reference geometry")
    model.BlankRefGeom()
    model.ClearSelection2(True)
    _telemetry.success(f"blanked {len(references)} reference entities")


# swVisibilityState_e: IFeature.Visible reads 1 (Hide) once a sketch or
# reference entity is blanked and 2 (Shown) while it renders.
_HIDDEN = 1
_SHOWN = 2
# Feature types whose shown state draws construction geometry in every render
# of the document and of every assembly that places it: sketch points and lines
# (a Hole Wizard's placement points included), planes, axes, points and
# reference curves.  Solid features also read Visible == 2 (their bodies are
# shown), so only these types are checked.
REFERENCE_FEATURE_KINDS = {
    "ProfileFeature": "sketch",
    "3DProfileFeature": "3D sketch",
    "RefPlane": "plane",
    "RefAxis": "axis",
    "RefPoint": "point",
    "Helix": "curve",
    "CompositeCurve": "curve",
}
# An assembly lists each placed component as a feature of this type.  Its
# sub-features are the component's own tree, which that part's save proved.
_COMPONENT_FEATURE_TYPES = frozenset({"Reference"})
_MAX_FEATURES = 20000


class FeatureWalk:
    """Every feature of a model and, recursively, its sub-features, in tree order.

    The stock-fastener cleanup's walk.  It does not descend into an assembly's
    components (each part's own save proved its tree), counts what it visits in
    ``visited`` for the span that owns the walk, and refuses a runaway
    traversal.  It yields RAW dispatches: read them with
    ``_com._com_invoke`` (one round trip a member) rather than paying the
    three a generated wrapper spends binding each feature it steps over.
    """

    def __init__(self, model: Any) -> None:
        self.model = model
        self.visited = 0

    def __iter__(self) -> Iterator[Any]:
        from _com import _com_invoke, _early_bound

        def siblings(feature: Any, next_member: str) -> Iterator[Any]:
            while feature is not None:
                self.visited += 1
                if self.visited > _MAX_FEATURES:
                    raise RuntimeError(
                        f"feature traversal exceeded {_MAX_FEATURES} features"
                    )
                yield feature
                kind = str(_com_invoke(feature, "IFeature", "GetTypeName2"))
                if kind not in _COMPONENT_FEATURE_TYPES:
                    child = _com_invoke(feature, "IFeature", "GetFirstSubFeature")
                    yield from siblings(child, "GetNextSubFeature")
                feature = _com_invoke(feature, "IFeature", next_member)

        model = _early_bound(self.model, "IModelDoc2")
        yield from siblings(
            _com_invoke(model, "IModelDoc2", "FirstFeature"), "GetNextFeature"
        )


def visible_reference_geometry(model: Any, label: str = "") -> list[tuple[str, str]]:
    """``(name, kind)`` of every shown sketch, plane, axis, point or curve.

    One ``IFeatureManager.GetFeatures(False)`` call returns every feature and
    child feature, and none inside an assembly's components (the SolidWorks
    API reference), so nothing is walked.  Every call after the first hop goes
    straight to a RAW dispatch by dispid (``_com._com_header``), because pywin32
    wraps what a wrapper returns, and each wrap costs round trips: it reads
    the element's type info (GetTypeInfo, GetTypeAttr), and the generated
    class it builds runs a QueryInterface in its constructor, as
    ``_early_bound`` does on a raw dispatch.  Three per ``GetFeatures``
    element: 1.94 s of harmonic_base's 3.18 s check on a farm seat (~6-9 ms
    a round trip).

    So each feature costs one round trip, ``GetTypeName2``; ``Visible`` is read
    only on the reference types and ``Name`` only on a shown one.  Plus three
    per check: ``FeatureManager``, ``GetFeatures``, and a ``GetIDsOfNames`` on
    the first feature proving the elements answer ``IFeature``'s dispids (the
    array is untyped, and a foreign table would read every type as unknown,
    so the check would pass blind).  #880's save bar is <= 1 s."""
    from _com import _com_header, _early_bound

    started = time.perf_counter()
    model = _early_bound(model, "IModelDoc2")
    manager = getattr(model, "_oleobj_", model).InvokeTypes(
        *_com_header("IModelDoc2", "FeatureManager")
    )
    returned = manager.InvokeTypes(
        *_com_header("IFeatureManager", "GetFeatures"), False
    )
    fetch_s = time.perf_counter() - started
    com_calls = 2
    # Every document has at least its origin and default planes, so None or
    # nothing is a failed read; counting it as a clean part passes blind.
    if not returned:
        raise RuntimeError(
            f"{label}: GetFeatures(False) returned {returned!r}, no features"
        )
    features = tuple(returned)
    if len(features) > _MAX_FEATURES:
        raise RuntimeError(f"{label}: {len(features)} features exceed {_MAX_FEATURES}")
    type_name = _com_header("IFeature", "GetTypeName2")
    answered = features[0].GetIDsOfNames(0, "GetTypeName2")
    com_calls += 1
    if answered != type_name[0]:
        raise RuntimeError(
            f"{label}: GetFeatures returned a dispatch whose GetTypeName2 is "
            f"dispid {answered}, not IFeature's {type_name[0]}"
        )
    visible = _com_header("IFeature", "Visible")
    feature_name = _com_header("IFeature", "Name")
    shown: list[tuple[str, str]] = []
    seen: set[str] = set()
    for feature in features:
        kind = REFERENCE_FEATURE_KINDS.get(str(feature.InvokeTypes(*type_name)))
        com_calls += 1
        if kind is None:
            continue
        com_calls += 1
        if int(feature.InvokeTypes(*visible)) != _SHOWN:
            continue
        name = str(feature.InvokeTypes(*feature_name))
        com_calls += 1
        if name in seen:
            continue
        seen.add(name)
        shown.append((name, kind))
    _record_scan(
        label, len(features), com_calls, fetch_s, time.perf_counter() - started
    )
    return shown


def _record_scan(
    label: str, features: int, com_calls: int, fetch_s: float, scan_s: float
) -> None:
    """Put the check's size and cost on its span AND in the console log.

    A farm leaf uploads only its task.log, so this line is the per-save
    visibility cost that leaves the worker (#880's <= 1 s save bar)."""
    span = trace.get_current_span()
    span.set_attribute("features_visited", features)
    span.set_attribute("com_calls", com_calls)
    span.set_attribute("fetch_s", fetch_s)
    span.set_attribute("walk_s", scan_s)
    _telemetry.info(
        f"{label}: check scanned {features} features with {com_calls} COM calls "
        f"in {scan_s:.3f}s (GetFeatures {fetch_s:.3f}s)",
        features_visited=features,
        com_calls=com_calls,
        fetch_s=fetch_s,
        walk_s=scan_s,
        walk_purpose="check",
    )


@_telemetry.traced("appearance.blank_sketch_feature", label_param="label")
def blank_sketch_feature(model: Any, feature: Any, label: str) -> None:
    """Hide one 2D or 3D sketch feature and prove it by re-reading Visible.

    Closes any stale active sketch edit session first (``BlankSketch`` is a
    no-op while a sketch is open for editing), selects the exact ``IFeature``
    via ``Select2(False, 0)`` (falling back to ``SelectByID2`` only if
    ``Select2`` returns ``False``), calls ``BlankSketch()``, and verifies
    ``Visible == _HIDDEN`` (#1444).
    """
    from _com import _early_bound
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = _early_bound(model, "IModelDoc2")
    feature = _early_bound(feature, "IFeature")
    if int(feature.Visible) != _SHOWN:
        return
    name = str(feature.Name)
    sketch_manager = getattr(model, "SketchManager", None)
    active_sketch_closed = False
    if sketch_manager is not None:
        sketch_manager = _early_bound(sketch_manager, "ISketchManager")
        if sketch_manager.ActiveSketch is not None:
            sketch_manager.InsertSketch(True)
            active_sketch_closed = True
            _telemetry.event(
                "visibility.closed_stale_sketch",
                label=label,
                sketch=name,
            )
            if int(feature.Visible) == _HIDDEN:
                return
    model.ClearSelection2(True)
    select2 = getattr(feature, "Select2", None)
    select_method = "Select2"
    selected = bool(select2(False, 0)) if callable(select2) else False
    if not selected:
        select_method = "SelectByID2"
        selected = bool(
            model.Extension.SelectByID2(
                name, "SKETCH", 0, 0, 0, False, 0, null_callout(), 0
            )
        )
    if not selected:
        raise RuntimeError(
            f"{label}: cannot select sketch {name!r} to hide it "
            "(Select2 and SelectByID2 both returned False)"
        )
    model.BlankSketch()
    model.ClearSelection2(True)
    state = int(feature.Visible)
    if state != _HIDDEN:
        still_active = (
            sketch_manager is not None and sketch_manager.ActiveSketch is not None
        )
        feature_type = (
            str(feature.GetTypeName2())
            if callable(getattr(feature, "GetTypeName2", None))
            else "unknown"
        )
        raise RuntimeError(
            f"{label}: sketch {name!r} ({feature_type}) still visible "
            f"(state={state}, expected={_HIDDEN}, selected_via={select_method}, "
            f"closed_stale_sketch={active_sketch_closed}, "
            f"active_sketch_after={still_active})"
        )


@_telemetry.traced("appearance.assert_reference_geometry_hidden", label_param="label")
def assert_reference_geometry_hidden(
    adapter: Any, label: str, allowed: Mapping[str, str] | None = None
) -> None:
    """Fail when ``label``'s document is about to save construction geometry shown.

    A shown sketch, plane, axis, point or curve renders in the document's own
    images and in every assembly that places it (the drive-train isometric
    carried grey dots and a line from them).  ``allowed`` maps an entity name
    to the owner and reason it may stay shown for now
    (``reference_visibility_allowances``); an entry that matches nothing shown
    fails too, so the list can only shrink.
    """
    allowed = dict(allowed or {})
    shown = visible_reference_geometry(adapter.currentModel, label)
    names = {name for name, _kind in shown}
    for name, kind in shown:
        if name in allowed:
            _telemetry.warn(f"{label}: {kind} {name!r} saves shown ({allowed[name]})")
            _telemetry.event("visibility.allowed", label=label, entity=name, kind=kind)
    unexpected = [f"{kind} {name!r}" for name, kind in shown if name not in allowed]
    stale = sorted(set(allowed) - names)
    _telemetry.event(
        "visibility.checked",
        label=label,
        shown=len(shown),
        allowed=len(shown) - len(unexpected),
        stale=len(stale),
    )
    # One error names every problem, so a single seat run enumerates them all.
    problems = []
    if unexpected:
        problems.append(
            "construction geometry would save shown, and it renders in every "
            f"assembly that places it: {', '.join(unexpected)}; hide it "
            "(blank_sketch / blank_reference_geometry) before the save"
        )
    if stale:
        problems.append(
            f"visibility allowance {stale} matches nothing shown; delete it "
            "from reference_visibility_allowances"
        )
    if problems:
        raise RuntimeError(f"{label}: " + "; ".join(problems))


@_telemetry.traced(
    "appearance.assert_reference_geometry_hidden_every_configuration",
    label_param="label",
)
def assert_reference_geometry_hidden_in_every_configuration(
    adapter: Any, label: str, allowed: Mapping[str, str] | None = None
) -> None:
    """Run :func:`assert_reference_geometry_hidden` with each configuration active.

    Hide/show is per configuration and ``IFeature.Visible`` reads the active
    one: the cone gear's pattern axis, blanked with T120 active, passed the
    single-configuration check and rendered in T006..T114 (7e88be269).  Every
    configuration is checked, one error names them all, and the originally
    active configuration is active again at the end.  ``allowed`` applies to
    each configuration, so an allowance must be shown in all of them.
    """
    from _com import _early_bound
    from _rebuild import active_configuration_name

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    original = active_configuration_name(adapter, model)
    names = [str(name) for name in (model.GetConfigurationNames() or ())]
    if original not in names:
        raise RuntimeError(f"{label}: active configuration {original!r} not in {names}")
    problems: list[str] = []
    for name in [name for name in names if name != original] + [original]:
        if active_configuration_name(adapter, model) != name and not bool(
            model.ShowConfiguration2(name)
        ):
            problems.append(f"{name}: ShowConfiguration2 refused")
            continue
        try:
            assert_reference_geometry_hidden(adapter, f"{label} [{name}]", allowed)
        except RuntimeError as exc:
            problems.append(str(exc))
    if problems:
        raise RuntimeError(f"{label}: " + "; ".join(problems))

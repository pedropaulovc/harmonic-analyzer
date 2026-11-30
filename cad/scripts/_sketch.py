"""Sketch definition, anchoring, and dimension recording for part recipes.

Sketch geometry is authored in millimetres (dimensions traceable to
``cad/DIMENSIONS.md``) and checked with :func:`ensure_fully_defined` before
feature consumption. Use :func:`define_circle` for circles,
:func:`define_rectilinear_chain` or :func:`define_polygon_chain` for closed
line chains (anchoring one vertex via :func:`anchor_point_to_origin` so merged
endpoints stay non-redundant), and reserve ``fix`` for equation-driven curves
with an inline justification.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable, Iterable
from typing import Any

import _telemetry
from _check import check
from _com import _early_bound, _read_member, _scalar
from _dimensions import _display_dimensions, _rename_dimensions
from _feature_tree import _feature_by_name


_CONSTRAINT_STATUS_NAMES = {
    1: "swUnknownConstraint",
    2: "swUnderConstrained",
    3: "swFullyConstrained",
    4: "swOverConstrained",
    5: "swNoSolution",
    6: "swInvalidSolution",
    7: "swAutosolveOff",
}


def _sketch_relation_snapshot(adapter: Any, label: str) -> dict[str, Any]:
    """Read actual native relations; never infer a relation's SolveStatus.

    ISketchRelation declares no SolveStatus/Status/IsDangling accessor. Its
    status evidence is the manager's actual filtered inventories, while point
    and segment Status properties use swConstrainedStatus_e. Filter entries
    are not joined by Python object identity or by non-unique entity IDs.
    """
    def probe(read: Callable[[], Any]) -> Any:
        try:
            return read()
        except Exception as exc:
            return {"unavailable": str(exc)}

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    snapshot: dict[str, Any] = {
        "label": label,
        "path": probe(model.GetPathName),
    }
    sketch = _early_bound(model.GetActiveSketch2(), "ISketch")
    if sketch is None:
        raise RuntimeError("No active sketch for relation diagnostics")
    raw_status = probe(sketch.GetConstrainedStatus)
    snapshot["sketch_status"] = raw_status
    snapshot["sketch_status_name"] = (
        _CONSTRAINT_STATUS_NAMES.get(raw_status, "UNKNOWN")
        if type(raw_status) is int else "UNKNOWN"
    )
    manager = _early_bound(adapter.currentSketchManager, "ISketchManager")
    snapshot["AddToDB"] = probe(lambda: manager.AddToDB)
    snapshot["AutoInference"] = probe(lambda: manager.AutoInference)
    snapshot["AutoSolve"] = probe(lambda: manager.AutoSolve)
    relmgr = _early_bound(sketch.RelationManager, "ISketchRelationManager")
    if relmgr is None:
        raise RuntimeError("Active sketch has no RelationManager")
    inventories: dict[str, Any] = {}
    # swSketchRelationFilterType_e: swAll, swOverDefining, swDangling, swBroken.
    for filter_name, filter_value in (
        ("swAll", 0), ("swOverDefining", 2), ("swDangling", 1), ("swBroken", 6)
    ):
        raw = probe(lambda: relmgr.GetRelations(filter_value))
        if raw is not None and not isinstance(raw, (list, tuple)):
            inventories[filter_name] = {"unavailable": raw}
            continue
        rows = []
        for index, relation in enumerate(() if raw is None else raw):
            row: dict[str, Any] = {
                "index": index,
                "returned_by_filter": filter_name,
                "relation_solve_status": "UNKNOWN (no native accessor)",
            }
            rows.append(row)
            if relation is None:  # documented nullable array entries
                row["null_relation"] = True
                continue
            try:
                relation = _early_bound(relation, "ISketchRelation")
                row["relation_type"] = probe(relation.GetRelationType)
                types = probe(relation.GetEntitiesType)
                entities = probe(relation.GetEntities)
                row["entity_types"] = types
                if not isinstance(types, (list, tuple)) or not isinstance(
                    entities, (list, tuple)
                ):
                    row["entities_unavailable"] = entities
                    continue
                row["entity_array_lengths"] = [len(types), len(entities)]
                descriptions = []
                row["entities"] = descriptions
                for slot, entity in enumerate(entities):
                    entity_type = types[slot] if slot < len(types) else None
                    description: dict[str, Any] = {"relation_entity_type": entity_type}
                    descriptions.append(description)
                    if entity is None:
                        description["null_entity"] = True
                        continue
                    # swSketchRelationEntityTypes_e, not swSketchSegments_e.
                    interface = (
                        "ISketchPoint" if entity_type == 2 else
                        "ISketchSegment" if entity_type in (3, 4, 5, 6, 7) else None
                    )
                    if interface is None:
                        description["status"] = "UNKNOWN (unhandled entity type)"
                        continue
                    try:
                        typed = _early_bound(entity, interface)
                        description["interface"] = interface
                        description["native_id"] = probe(typed.GetID)
                        status = probe(lambda: typed.Status)
                        description["status"] = status
                        description["status_name"] = (
                            _CONSTRAINT_STATUS_NAMES.get(status, "UNKNOWN")
                            if type(status) is int else "UNKNOWN"
                        )
                    except Exception as exc:
                        description["unavailable"] = str(exc)
            except Exception as exc:
                row["unavailable"] = str(exc)
        inventories[filter_name] = rows
    snapshot["relations"] = inventories
    return snapshot


def _log_sketch_relations(adapter: Any, label: str, phase: str, severity: str) -> None:
    """Best-effort evidence must not mask the strict sketch failure."""
    try:
        snapshot = _sketch_relation_snapshot(adapter, label)
        getattr(_telemetry, severity)(
            f"{label}: native sketch relations ({phase}): "
            f"{json.dumps(snapshot, default=repr, sort_keys=True)}"
        )
    except Exception as exc:
        with contextlib.suppress(Exception):
            _telemetry.error(
                f"{label}: native sketch relations ({phase}) unavailable: {exc}"
            )


@_telemetry.traced("sketch.ensure_defined", label_param="label")
def ensure_fully_defined(
    adapter: Any,
    label: str,
    fix_entities: Iterable[str] = (),
    allow_fix_escalation: bool = False,
) -> None:
    """Assert the active sketch is fully defined.

    Raises on under- or over-defined sketches and logs native relation
    inventories (including ``get_over_defining_relations()`` on over-defined).
    ``fix_entities`` with ``allow_fix_escalation=True`` enables progressive
    fixing with a warning, reserved for whitelisted equation-driven gear-gap
    sketches (``_gear.cut_tooth_gap`` and variants) that re-solve across
    configurations.
    """

    def _state() -> str | None:
        res = adapter.check_sketch_fully_defined()
        if res.is_success and res.data:
            state = res.data.get("definition_state")
            if state not in ("fully_defined", "under_defined", "over_defined"):
                _telemetry.debug(f"check payload: {res.data!r}")
            return state
        return None

    state = _state()
    if state == "fully_defined":
        _telemetry.success(f"fully defined: {label}")
        return

    if state == "over_defined":
        _log_sketch_relations(adapter, label, "over_defined", "error")
        over = adapter.get_over_defining_relations()
        detail = over.data if over.is_success else over.error
        raise RuntimeError(
            f"{label}: sketch OVER-defined; over-defining relations: {detail!r}"
        )

    fix_entities = list(fix_entities)
    if not (allow_fix_escalation and fix_entities):
        hint = (
            " (legacy fix escalation disabled; anchor a point to the origin "
            "with semantic relations/dims instead)"
            if fix_entities
            else ""
        )
        raise RuntimeError(f"{label}: sketch not fully defined (state={state!r}){hint}")

    # Whitelisted equation-curve path: escalate one entity at a time
    # (fixing everything at once makes the driving dimensions redundant
    # and over-defines the sketch). "unknown" is kept fixable as a safety
    # net: the status probe can transiently fail (pywin32 property/method
    # resolution drift on GetConstrainedStatus) and a later read may recover.
    _telemetry.warn(
        f"{label}: fix escalation (equation-curve whitelist only"
        " — anything else must use semantic anchors)"
    )
    for entity_id in fix_entities:
        if state not in ("under_defined", "unknown"):
            break
        fixed = adapter.add_sketch_constraint(entity_id, None, "fix")
        if not fixed.is_success:
            raise RuntimeError(f"{label}: fix {entity_id} failed: {fixed.error}")
        state = _state()
        _telemetry.debug(f"fixed {entity_id} -> {state}")
        if state == "fully_defined":
            _telemetry.success(f"fully defined after fixing {entity_id}: {label}")
            return

    _log_sketch_relations(adapter, label, "not_fully_defined", "error")
    raise RuntimeError(f"{label}: sketch not fully defined (state={state!r})")


def dimension_between(
    adapter: Any, ref1: str, ref2: str, kind: str, value: float, label: str
) -> str:
    """Driving dimension between two point refs (``horizontal_distance``,
    ``vertical_distance``, or aligned ``distance``); value in mm."""
    result = adapter.add_sketch_dimension(ref1, ref2, kind, value)
    return check(f"{kind} {label} = {value:g}", result)


def anchor_point_to_origin(
    adapter: Any, point_ref: str, x: float, y: float, label: str
) -> None:
    """Fully anchor a sketch point at (x, y) relative to the sketch origin.

    * (0, 0): coincident to the origin (safe even when creation-time
      inference already snapped it, probed live).
    * On-axis: an alignment relation supplies the zero coordinate (zero-
      valued dims are invalid) plus one distance dim for the other.
    * General: horizontal + vertical distance dims (absolute values; the
      solver keeps the side the geometry was created on, probed live).

    Sub-nanometre coordinates snap to zero (as in :func:`anchor_point_to_point`):
    trig-derived vertices land within ulps of an axis, and a 1e-16 distance dim
    is as invalid to SolidWorks as a zero one.
    """
    if abs(x) < 1e-9:
        x = 0.0
    if abs(y) < 1e-9:
        y = 0.0
    if x == 0.0 and y == 0.0:
        check(
            f"coincident {label} -> origin",
            adapter.add_sketch_constraint(point_ref, "origin", "coincident"),
        )
        return
    if y == 0.0:
        check(
            f"horizontal_points {label} -> origin",
            adapter.add_sketch_constraint(
                point_ref, "origin", "horizontal_points"
            ),
        )
        dimension_between(
            adapter, point_ref, "origin", "horizontal_distance", abs(x), label
        )
        return
    if x == 0.0:
        check(
            f"vertical_points {label} -> origin",
            adapter.add_sketch_constraint(point_ref, "origin", "vertical_points"),
        )
        dimension_between(
            adapter, point_ref, "origin", "vertical_distance", abs(y), label
        )
        return
    dimension_between(
        adapter, point_ref, "origin", "horizontal_distance", abs(x), label
    )
    dimension_between(
        adapter, point_ref, "origin", "vertical_distance", abs(y), label
    )


def anchor_point_to_point(
    adapter: Any, ref1: str, ref2: str, dx: float, dy: float, label: str
) -> None:
    """Pin ``ref2`` at offset (dx, dy) from ``ref1``: an alignment relation
    supplies a zero component (zero-valued dims are invalid), distance dims
    the rest. Offsets are unsigned at the dim level: the solver keeps the
    side the geometry was created on (probed live). Sub-nanometre offsets
    snap to zero: trig-derived polygon vertices land within ulps of the
    axes, and a 1e-16 dim is as invalid as a zero one."""
    if abs(dx) < 1e-9:
        dx = 0.0
    if abs(dy) < 1e-9:
        dy = 0.0
    if dx == 0.0 and dy == 0.0:
        raise ValueError(f"{label}: coincident points want a merge, not an anchor")
    if dx == 0.0:
        check(
            f"vertical_points {label}",
            adapter.add_sketch_constraint(ref1, ref2, "vertical_points"),
        )
        dimension_between(
            adapter, ref1, ref2, "vertical_distance", abs(dy), label
        )
        return
    if dy == 0.0:
        check(
            f"horizontal_points {label}",
            adapter.add_sketch_constraint(ref1, ref2, "horizontal_points"),
        )
        dimension_between(
            adapter, ref1, ref2, "horizontal_distance", abs(dx), label
        )
        return
    dimension_between(adapter, ref1, ref2, "horizontal_distance", abs(dx), label)
    dimension_between(adapter, ref1, ref2, "vertical_distance", abs(dy), label)


class SketchDims:
    """Ordered record of friendly names and driving equations for sketch dimensions.

    ``define_*`` helpers record each dimension as they emit it (e.g., one dim
    for an on-axis circle centre vs two off-axis), keeping naming aligned with
    creation order without positional hand-written lists. Pass one instance per
    sketch, then call :meth:`apply` after ``exit_sketch`` + :func:`name_sketch`
    to rename dimensions and collect deferred equation jobs.
    """

    def __init__(self) -> None:
        self._rows: list[tuple[str | None, str | None]] = []

    def record(self, name: str | None, drive: str | None = None) -> None:
        """Append one dim's friendly ``name`` (``None`` = leave it auto-named)
        and optional ``drive`` equation expression, in creation order."""
        self._rows.append((name, drive))

    def apply(self, adapter: Any, feature_name: str) -> list[tuple[str, str]]:
        """Rename this sketch's dims (creation order) to the recorded names and
        return the ``(dim@feature, expr)`` drive jobs to run once the whole model
        exists. Naming is immediate; driving is deferred by the caller so every
        equation target resolves after a final rebuild.

        Asserts the recorded count equals the feature's actual display-dimension
        count, the structural guard that fails loud (naming the sketch) if a
        helper's emission ever drifts from what it recorded, instead of silently
        mis-naming."""
        feat = _feature_by_name(adapter, feature_name)
        return self.apply_feature(adapter, feat, feature_name)

    def apply_feature(
        self, adapter: Any, feature: Any, feature_name: str
    ) -> list[tuple[str, str]]:
        """Apply this record to an already-resolved feature dispatch.

        Hole Wizard placement sketches are subfeatures and therefore absent
        from the document's top-level feature walk. Callers that already hold
        the subfeature use this path; ordinary sketches keep :meth:`apply`.
        """
        dims = list(_display_dimensions(feature, feature_name))
        if len(dims) != len(self._rows):
            raise RuntimeError(
                f"{feature_name}: recorded {len(self._rows)} dims but the feature "
                f"has {len(dims)} -- a define_* helper's dim emission drifted from "
                "what it recorded into SketchDims"
            )
        _rename_dimensions(dims, feature_name, [name for name, _ in self._rows])
        return [
            (f"{name}@{feature_name}", drive)
            for name, drive in self._rows
            if name and drive
        ]


def _record_origin_anchor(
    dims: SketchDims | None,
    x: float,
    y: float,
    name_x: str | None,
    name_y: str | None,
    drive_x: str | None,
    drive_y: str | None,
) -> None:
    """Record into ``dims`` exactly the centre/anchor dims that
    :func:`anchor_point_to_origin` emits for ``(x, y)``: none at the origin, one
    on an axis, two in general, so the record mirrors the geometry."""
    if dims is None:
        return
    sx = 0.0 if abs(x) < 1e-9 else x
    sy = 0.0 if abs(y) < 1e-9 else y
    if sx != 0.0:
        dims.record(name_x, drive_x)
    if sy != 0.0:
        dims.record(name_y, drive_y)


def add_line_chain(
    adapter: Any, points: list[tuple[float, float]], close: bool = True
) -> list[str]:
    """Draw consecutive lines through ``points`` and return their entity IDs.

    Places segments with ``SketchManager.AddToDB = True`` to prevent inference
    snaps or collapsed vertices (exact endpoints still merge in the sketch DB);
    constraints are added afterwards by ``define_*`` helpers. Redundant with
    ``adapter.add_line``'s own direct-to-DB wrap (retirement tracked in #3001).
    """
    vertices = list(points) + ([points[0]] if close else [])
    sketch_mgr = adapter.currentSketchManager
    prev_add_to_db = bool(sketch_mgr.AddToDB)
    sketch_mgr.AddToDB = True
    ids: list[str] = []
    try:
        for (x1, y1), (x2, y2) in zip(vertices, vertices[1:], strict=False):
            result = adapter.add_line(x1, y1, x2, y2)
            ids.append(check(f"add_line ({x1:g},{y1:g})->({x2:g},{y2:g})", result))
    finally:
        sketch_mgr.AddToDB = prev_add_to_db
    return ids


def blank_sketch(adapter: Any, sketch_name: str) -> None:
    """Hide (blank) a sketch so it stops rendering in assemblies.

    Unabsorbed sketches default to shown and render in every assembly instance.
    """
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = adapter.currentModel
    model.ClearSelection2(True)
    selected = model.Extension.SelectByID2(
        sketch_name, "SKETCH", 0, 0, 0, False, 0, null_callout(), 0
    )
    if not selected:
        raise RuntimeError(f"blank_sketch: cannot select sketch {sketch_name!r}")
    model.BlankSketch()
    model.ClearSelection2(True)
    _telemetry.success(f"blanked sketch {sketch_name}")


@_telemetry.traced("appearance.hide_reference_sketches")
def blank_reference_sketches(adapter: Any, sketches: tuple[str, ...]) -> None:
    """Blank a part's reference sketches before it is saved, and prove it.

    A dimension-carrying reference sketch stays in the part for the drawing to
    import (``_drawing_hidden_sketches`` shows it per view), but saved shown it
    prints grey dots and lines in every assembly render (#880).  Each sketch is
    read back through ``IPartDoc.FeatureByName`` and must be hidden, so a
    BlankSketch that silently did nothing fails the build.
    """
    part_doc = _early_bound(adapter.currentModel, "IPartDoc")
    for sketch in sketches:
        blank_sketch(adapter, sketch)
        feature = _early_bound(part_doc.FeatureByName(sketch), "IFeature")
        state = int(feature.Visible)
        if state != 1:  # swVisibilityState_e: swVisibilityStateHide
            raise RuntimeError(
                f"{sketch} still visible after BlankSketch (state {state})"
            )
    _telemetry.event(
        "part.reference_sketches_hidden",
        sketches=", ".join(sketches),
        count=len(sketches),
    )


def set_sketch_direct_db(adapter: Any, enabled: bool) -> None:
    """Toggle ``SketchManager.AddToDB`` around non-axis-parallel geometry.

    With inferencing on (the default), a nearly-horizontal sloped line gets
    snapped to an automatic ``horizontal`` relation: a tapered revolve
    profile silently flattens into a rectangle (caught live on the crank
    pin: the frustum came back as a perfect cylinder; on the channel lever
    a step profile picked up redundant auto-relations and went straight to
    over-defined). ``AddToDB=True`` bypasses inference relations; exactly
    coincident endpoints still merge in the sketch DB (proven live: the
    pin chain closed and defined through fixed neighbours).
    """
    manager = adapter.currentSketchManager
    previous = adapter._attempt(
        lambda: bool(_read_member(manager, "AddToDB")), default=None
    )
    manager.AddToDB = enabled
    # AddToDB is seat session state that outlives this leaf, so record every
    # transition to detect an earlier leaf that died before resetting it.
    _telemetry.event(
        "seat.sketch_add_to_db", enabled=enabled, previous=_scalar(previous)
    )
    if enabled and previous:
        # Already enabled before this build turned it on (leaked by a prior leaf).
        _telemetry.warn(
            "sketch AddToDB was already True before this build set it -- a "
            "previous leaf on this seat left its session state behind",
            add_to_db=enabled,
        )
    _telemetry.success(f"sketch AddToDB = {enabled} (was {previous})")

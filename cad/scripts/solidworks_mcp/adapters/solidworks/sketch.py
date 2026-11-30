"""Sketch-domain mixin for PyWin32 SolidWorks operations."""

from __future__ import annotations

import math
import sys
import time
from typing import Any, cast

from .. import sw_type_info as _sw_type_info
from ..base import AdapterResult, AdapterResultStatus
from ..com_variant import null_callout

# swConstraintType_e values per the official SolidWorks API enum docs
# (SolidWorks.Interop.swconst). The legacy IModelDoc2.SketchAddConstraints
# API takes string identifiers but on SW 2026/3DEXPERIENCE silently no-ops
# without adding the relation. ISketchRelationManager.AddRelation takes
# these integer enum values and works reliably.
RELATION_NAME_MAP: dict[str, int] = {
    "horizontal": 4,  # works on lines AND between two points (probed live)
    "vertical": 5,
    "tangent": 6,
    "parallel": 7,
    "perpendicular": 8,
    "coincident": 9,  # accepts point refs, e.g. ("Circle_1.center", "origin")
    "concentric": 10,
    "symmetric": 11,  # swConstraintType_SYMMETRIC (requires entity3 centerline)
    "midpoint": 12,  # swConstraintType_ATMIDDLE (point + segment)
    "equal": 14,  # swConstraintType_SAMELENGTH
    "fix": 17,  # swConstraintType_FIXED
    "horizontal_points": 25,  # swConstraintType_HORIZPOINTS (two points)
    "vertical_points": 26,  # swConstraintType_VERTPOINTS (two points)
    "collinear": 27,  # swConstraintType_COLINEAR (single-l spelling)
    "coradial": 28,  # swConstraintType_CORADIAL (two arcs/circles)
    "merge": 42,  # swConstraintType_MERGEPOINTS (two points; the absorbed
    # point's COM dispatch dies ("disconnected from its clients"), so point
    # refs must be re-resolved after a merge, which lazy resolution does.)
    "intersection": 56,  # swConstraintType_INTERSECTION (point + two segments)
}

# Relations that take a third entity: the centerline of symmetry for
# ``symmetric``; the second segment for ``intersection`` (point at the
# intersection of two segments). All other relations reject a non-null
# ``entity3``.
_THREE_ENTITY_RELATIONS: frozenset[str] = frozenset({"symmetric", "intersection"})

# Point refs: ``"<EntityID>.<suffix>"`` resolves a sketch point belonging to
# a registered segment, and the reserved ref ``"origin"`` resolves the sketch
# origin's external sketch point. Resolution is lazy: the ISketchPoint
# dispatch is fetched from the live segment handle at constraint/dimension
# time and never stored, so refs cannot go stale across sketch-registry
# resets or a ``merge`` relation (which destroys the absorbed point's
# dispatch, probed live on SW 2026).
POINT_REF_SUFFIXES: dict[str, str] = {
    "center": "GetCenterPoint2",  # circles, arcs, ellipses
    "start": "GetStartPoint2",  # lines, arcs, splines (circumference point
    "end": "GetEndPoint2",  # on full circles, rarely what you want)
}
ORIGIN_REF = "origin"

_UNKNOWN_ENTITY_HINT = (
    "Use IDs returned by add_line/add_arc/add_circle/add_spline/"
    "add_centerline, point refs like 'Circle_1.center' / 'Line_2.start' / "
    "'Line_2.end', or 'origin' for the sketch origin."
)


def _resolve_origin_point(adapter: Any) -> Any:
    """Resolve (and cache) the sketch origin's external sketch point.

    Selects ``"Point1@Origin"`` as ``EXTSKETCHPOINT`` and recovers the
    dispatch from the selection manager. The ``Callout`` argument must be
    the typed null from :func:`null_callout`; a bare ``None`` makes
    ``SelectByID2`` return ``False`` for every name (probed live on
    SW 2026). Falls back to an empty-name location select at (0, 0, 0).

    The dispatch is cached on ``adapter._sketch_origin_point`` and cleared
    by the per-sketch registry reset, so each sketch re-selects its own
    origin point.
    """
    cached = getattr(adapter, "_sketch_origin_point", None)
    if cached is not None:
        return cached

    model = adapter.currentModel
    if model is None:
        raise Exception("No active model — cannot resolve the sketch origin")

    try:
        from .. import sw_type_info as _sw_type_info
    except ImportError:
        _sw_type_info = None  # type: ignore[assignment]
    if _sw_type_info is not None:
        model = _sw_type_info.early_bound_or_flag(
            model, "IModelDoc2", "ClearSelection2"
        )

    ext = adapter._attempt(lambda: model.Extension, default=None)
    sel_mgr = adapter._attempt(lambda: model.SelectionManager, default=None)
    if ext is None or sel_mgr is None:
        raise Exception("Active model has no Extension/SelectionManager")
    if _sw_type_info is not None:
        ext = _sw_type_info.early_bound_or_flag(
            ext, "IModelDocExtension", "SelectByID2"
        )
        sel_mgr = _sw_type_info.early_bound_or_flag(
            sel_mgr, "ISelectionMgr", "GetSelectedObject6"
        )

    origin_obj = None
    for name in ("Point1@Origin", ""):  # "" = select by location (0,0,0)
        adapter._attempt(lambda: model.ClearSelection2(True))
        selected = adapter._attempt(
            lambda n=name: bool(
                ext.SelectByID2(
                    n, "EXTSKETCHPOINT", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
                )
            ),
            default=False,
        )
        if not selected:
            continue
        origin_obj = adapter._attempt(
            lambda: sel_mgr.GetSelectedObject6(1, -1), default=None
        )
        adapter._attempt(lambda: model.ClearSelection2(True))
        if origin_obj is not None:
            break
    if origin_obj is None:
        raise Exception(
            "Could not select the sketch origin ('Point1@Origin' as "
            "EXTSKETCHPOINT) — is a sketch active on a part document?"
        )
    # Bind to ISketchPoint (which declares Select*/Select2/Select4 by DISPID) so a
    # downstream origin select resolves early instead of through the fallback.
    if _sw_type_info is not None:
        origin_obj = _sw_type_info.early_bound(origin_obj, "ISketchPoint")
    adapter._sketch_origin_point = origin_obj
    return origin_obj


def _resolve_entity_ref(adapter: Any, ref: str) -> Any:
    """Resolve a registry ID, a ``"<ID>.<suffix>"`` point ref, or ``"origin"``.

    Plain IDs return the registered segment dispatch unchanged. Point refs
    fetch the ISketchPoint freshly from the live segment (method-flagged
    call, probed to resolve as a method, not a property, on SW 2026).
    """
    if ref == ORIGIN_REF:
        return _resolve_origin_point(adapter)

    if "." not in ref:
        entity = adapter._sketch_entities.get(ref)
        if entity is None:
            raise Exception(f"Unknown sketch entity '{ref}'. {_UNKNOWN_ENTITY_HINT}")
        return entity

    base, _, suffix = ref.rpartition(".")
    accessor = POINT_REF_SUFFIXES.get(suffix)
    if accessor is None:
        valid = ", ".join(sorted(POINT_REF_SUFFIXES))
        raise Exception(
            f"Unknown point suffix '.{suffix}' in '{ref}'. Valid suffixes: "
            f"{valid}; or use 'origin' for the sketch origin."
        )
    entity = adapter._sketch_entities.get(base)
    if entity is None:
        raise Exception(
            f"Unknown sketch entity '{base}' in '{ref}'. {_UNKNOWN_ENTITY_HINT}"
        )
    if isinstance(entity, (list, tuple)):
        raise Exception(
            f"'{base}' registers as a group of segments (polygon/rectangle) — "
            f"it has no single '.{suffix}' point. Address one of its segments "
            "instead."
        )

    # Registry entries are heterogeneous (lines, arcs, ellipses, splines).
    # Re-bind from base ``ISketchSegment`` to the derived interface
    # (``ISketchLine``, ``ISketchArc``, ...) for DISPID access to
    # ``GetStartPoint2`` etc. Idempotent safeguard in case a dispatch bypassed
    # ``register_entity``.
    from .. import sw_type_info as _sw_type_info

    typed = _sw_type_info.concrete_sketch_segment(entity)
    point = adapter._attempt(lambda: getattr(typed, accessor)(), default=None)
    if point is None:
        raise Exception(
            f"Could not resolve point '{ref}' — '{base}' has no {accessor} "
            "dispatch ('.center' needs a circle/arc/ellipse; '.start'/'.end' "
            "need a line/arc/spline)."
        )
    # Bind to ISketchPoint so a downstream select resolves Select*/Select2/Select4
    # by DISPID (declared there, DISPID 25/19/7) instead of through the fallback.
    return _sw_type_info.early_bound(point, "ISketchPoint")


# swConstrainedStatus_e values (SolidWorks.Interop.swconst) returned by
# ``ISketch::GetConstrainedStatus``, the authoritative sketch definition
# probe. Maps raw value -> (definition_state, is_fully_defined).
CONSTRAINED_STATUS_MAP: dict[int, tuple[str, bool | None]] = {
    1: ("unknown", None),  # swUnknownConstraint
    2: ("under_defined", False),  # swUnderConstrained
    3: ("fully_defined", True),  # swFullyConstrained
    4: ("over_defined", False),  # swOverConstrained
    5: ("no_solution", False),  # swNoSolution
    6: ("invalid_solution", False),  # swInvalidSolution
    7: ("autosolve_off", None),  # swAutosolveOff
}


class SolidWorksSketchMixin:
    """Expose sketch creation and editing methods via mixin-local implementation."""

    @staticmethod
    def _adapter(obj: Any) -> Any:
        """Return the runtime adapter object for dynamic attribute access."""
        return cast(Any, obj)

    def _point_xyz(self, point_obj: Any) -> tuple[float, float, float] | None:
        adapter = self._adapter(self)
        return cast(
            tuple[float, float, float] | None,
            adapter._sketch_geometry.point_xyz(point_obj),
        )

    def _set_point_xyz(self, point_obj: Any, x: float, y: float, z: float) -> bool:
        adapter = self._adapter(self)
        return cast(bool, adapter._sketch_geometry.set_point_xyz(point_obj, x, y, z))

    def _read_segment_endpoints(
        self, entity: Any
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
        adapter = self._adapter(self)
        return cast(
            tuple[tuple[float, float, float], tuple[float, float, float]] | None,
            adapter._sketch_geometry.read_segment_endpoints(entity),
        )

    def _segment_point_objects(self, entity: Any) -> tuple[Any | None, Any | None]:
        adapter = self._adapter(self)
        return cast(
            tuple[Any | None, Any | None],
            adapter._sketch_geometry.segment_point_objects(entity),
        )

    def _shared_segment_vertex(
        self, entity1: Any, entity2: Any
    ) -> tuple[Any, Any, Any] | None:
        adapter = self._adapter(self)
        return cast(
            tuple[Any, Any, Any] | None,
            adapter._sketch_geometry.shared_segment_vertex(entity1, entity2),
        )

    def _smart_dimension_direction(self, dx: float, dy: float) -> int:
        adapter = self._adapter(self)
        return cast(int, adapter._sketch_geometry.smart_dimension_direction(dx, dy))

    def _single_line_dimension_placement(
        self, entity: Any
    ) -> tuple[float, float, float, int] | None:
        adapter = self._adapter(self)
        return cast(
            tuple[float, float, float, int] | None,
            adapter._sketch_geometry.single_line_dimension_placement(entity),
        )

    def _angular_dimension_placement(
        self, entity1: Any, entity2: Any
    ) -> tuple[float, float, float, int] | None:
        adapter = self._adapter(self)
        return cast(
            tuple[float, float, float, int] | None,
            adapter._sketch_geometry.angular_dimension_placement(entity1, entity2),
        )

    def create_sketch(self, plane: str) -> AdapterResult[str]:
        return _create_sketch_impl(self, plane)

    def add_line(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        return _add_line_impl(self, x1, y1, x2, y2)

    def add_circle(
        self, center_x: float, center_y: float, radius: float
    ) -> AdapterResult[str]:
        return _add_circle_impl(self, center_x, center_y, radius)

    def add_rectangle(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        return _add_rectangle_impl(self, x1, y1, x2, y2)

    def add_arc(
        self,
        center_x: float,
        center_y: float,
        start_x: float,
        start_y: float,
        end_x: float,
        end_y: float,
    ) -> AdapterResult[str]:
        return _add_arc_impl(self, center_x, center_y, start_x, start_y, end_x, end_y)

    def add_spline(self, points: list[dict[str, float]]) -> AdapterResult[str]:
        return _add_spline_impl(self, points)

    def add_centerline(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        return _add_centerline_impl(self, x1, y1, x2, y2)

    def add_polygon(
        self, center_x: float, center_y: float, radius: float, sides: int
    ) -> AdapterResult[str]:
        return _add_polygon_impl(self, center_x, center_y, radius, sides)

    def add_ellipse(
        self, center_x: float, center_y: float, major_axis: float, minor_axis: float
    ) -> AdapterResult[str]:
        return _add_ellipse_impl(self, center_x, center_y, major_axis, minor_axis)

    def add_sketch_constraint(
        self,
        entity1: str,
        entity2: str | None,
        relation_type: str,
        entity3: str | None = None,
    ) -> AdapterResult[str]:
        return _add_sketch_constraint_impl(
            self, entity1, entity2, relation_type, entity3
        )

    def add_sketch_dimension(
        self, entity1: str, entity2: str | None, dimension_type: str, value: float
    ) -> AdapterResult[str]:
        return _add_sketch_dimension_impl(self, entity1, entity2, dimension_type, value)

    def sketch_linear_pattern(
        self,
        entities: list[str],
        direction_x: float,
        direction_y: float,
        spacing: float,
        count: int,
    ) -> AdapterResult[str]:
        return _sketch_linear_pattern_impl(
            self, entities, direction_x, direction_y, spacing, count
        )

    def sketch_circular_pattern(
        self,
        entities: list[str],
        angle: float,
        count: int,
    ) -> AdapterResult[str]:
        return _sketch_circular_pattern_impl(self, entities, angle, count)

    def sketch_mirror(
        self, entities: list[str], mirror_line: str
    ) -> AdapterResult[str]:
        return _sketch_mirror_impl(self, entities, mirror_line)

    def sketch_offset(
        self, entities: list[str], offset_distance: float, reverse_direction: bool
    ) -> AdapterResult[str]:
        return _sketch_offset_impl(self, entities, offset_distance, reverse_direction)

    def exit_sketch(self) -> AdapterResult[None]:
        return _exit_sketch_impl(self)

    def blank_sketch(self, sketch: str) -> AdapterResult[None]:
        return _blank_sketch_impl(self, sketch)

    def check_sketch_fully_defined(
        self, sketch_name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        return _check_sketch_fully_defined_impl(self, sketch_name)

    def get_over_defining_relations(self) -> AdapterResult[dict[str, Any]]:
        return _get_over_defining_relations_impl(self)


def _create_sketch_impl(adapter: Any, plane: str) -> AdapterResult[str]:
    """Open a new sketch on a named reference plane.

    Resolves shorthand names (``"Top"``, ``"Front"``, ``"Right"``, ``"XY"``,
    ``"XZ"``, ``"YZ"``), Spanish aliases (``"Planta"``, ``"Alzado"``,
    ``"Vista lateral"``), or exact FeatureManager plane names, falling back to
    ``SelectByID2`` callout variants. Updates ``currentSketchManager``,
    ``currentSketch``, ``_sketch_count``, and ``_last_sketch_name``. Returns
    the sketch name (e.g. ``"Sketch1"``).
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")

    def _sketch_operation() -> str:
        """Inner COM closure that selects the plane and opens the sketch.

        Iterates through all locale aliases and ``SelectByID2`` fallbacks.
        Updates adapter sketch state on success.

        Returns:
            str: The resolved SolidWorks sketch name.

        Raises:
            Exception: If no plane candidate could be selected.
        """
        plane_name_map = {
            "Top": "Top Plane",
            "Front": "Front Plane",
            "Right": "Right Plane",
            "XY": "Top Plane",
            "XZ": "Front Plane",
            "YZ": "Right Plane",
        }

        semantic_plane_aliases = {
            "Top": ["Top Plane", "Planta", "上视基准面", "上視基準面"],
            "Front": ["Front Plane", "Alzado", "前视基准面", "前視基準面"],
            "Right": ["Right Plane", "Vista lateral", "右视基准面", "右視基準面"],
            "XY": ["Top Plane", "Planta", "上视基准面"],
            "XZ": ["Front Plane", "Alzado", "前视基准面"],
            "YZ": ["Right Plane", "Vista lateral", "右视基准面"],
        }

        actual_plane = plane_name_map.get(plane, plane)
        selected = False
        selection_error = None

        plane_candidates = [
            *semantic_plane_aliases.get(plane, []),
            actual_plane,
            plane,
            "Top Plane",
            "Front Plane",
            "Right Plane",
            "Planta",
            "Alzado",
            "Vista lateral",
            "上视基准面",
            "前视基准面",
            "右视基准面",
            "上視基準面",
            "前視基準面",
            "右視基準面",
        ]
        for candidate in plane_candidates:
            if not candidate:
                continue
            plane_feature, selection_error_candidate = adapter._attempt_with_error(
                lambda c=candidate: _sw_type_info.early_bound_doc(
                    adapter.currentModel
                ).FeatureByName(c)
            )
            if selection_error_candidate:
                selection_error = selection_error_candidate
                continue
            selected = bool(
                plane_feature
                and adapter._attempt(
                    lambda pf=plane_feature: pf.Select2(False, 0), default=False
                )
            )
            if selected:
                break

        if not selected:
            # The Callout arg must be a typed-null VARIANT, not bare ``None``
            # (bare None marshals as VT_NULL and SolidWorks rejects it with
            # "Type mismatch"). See com_variant.null_callout.
            selected, selection_error_candidate = adapter._attempt_with_error(
                lambda: adapter.currentModel.Extension.SelectByID2(
                    actual_plane,
                    "PLANE",
                    0,
                    0,
                    0,
                    False,
                    0,
                    null_callout(),
                    0,
                )
            )
            if selection_error_candidate:
                selection_error = selection_error_candidate
            elif selected:
                pass

        if not selected:
            if selection_error:
                raise Exception(
                    f"Failed to select plane: {actual_plane} ({selection_error})"
                )
            raise Exception(f"Failed to select plane: {actual_plane}")

        adapter.currentSketchManager = adapter.currentModel.SketchManager
        adapter._reset_sketch_entity_registry()
        try:
            adapter.currentSketch = adapter.currentSketchManager.InsertSketch(True)
        except Exception:
            adapter.currentSketch = adapter.currentSketchManager.InsertSketch()

        if not adapter.currentSketch:
            # Prefer the method-flagged ``currentModel`` dispatch: a bare
            # ``swApp.ActiveDoc`` is not flagged, so its ``GetActiveSketch2``
            # resolves to a non-callable and silently yields ``None``, which
            # forces the synthetic ``Sketch_N`` fallback name and makes the
            # sketch unselectable by later features.
            adapter.currentSketch = adapter._attempt(
                lambda: adapter.currentModel.GetActiveSketch2()
            ) or adapter._attempt(lambda: adapter.swApp.ActiveDoc.GetActiveSketch2())

        adapter._sketch_count += 1

        if adapter.currentSketch and hasattr(adapter.currentSketch, "Name"):
            sketch_name = str(adapter.currentSketch.Name)
            adapter._last_sketch_name = sketch_name
            return sketch_name

        sketch_name = f"Sketch_{adapter._sketch_count}"
        adapter._last_sketch_name = sketch_name
        return sketch_name

    return cast(
        AdapterResult[str],
        adapter._handle_com_operation("create_sketch", _sketch_operation),
    )


def _add_line_impl(
    adapter: Any, x1: float, y1: float, x2: float, y2: float
) -> AdapterResult[str]:
    """Add a straight line segment (mm) via ``SketchManager.CreateLine``.

    Registers the entity in the sketch-entity registry and returns its ID
    (e.g. ``"Line_1"``).
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _line_operation() -> str:
        """Inner COM closure that calls CreateLine and registers the entity.

        Returns:
            str: Registered entity ID for the new line.

        Raises:
            Exception: If ``CreateLine`` returns ``None``.
        """
        line = adapter.currentSketchManager.CreateLine(
            x1 / 1000.0, y1 / 1000.0, 0, x2 / 1000.0, y2 / 1000.0, 0
        )
        if not line:
            raise Exception("Failed to create line")
        return cast(AdapterResult[str], adapter._register_sketch_entity("Line", line))

    return _create_direct_to_db(adapter, "add_line", _line_operation)


def _create_direct_to_db(
    adapter: Any, operation_name: str, operation: Any
) -> AdapterResult[str]:
    """Run one entity-creating closure with ``SketchManager.AddToDB`` enabled.

    With ``AddToDB`` off, SolidWorks snaps endpoints within a screen-pixel
    radius (dependent on window size/zoom) and inserts automatic relations.
    ``AddToDB`` writes exact coordinates instead (coincident endpoints still
    merge; relations must be added explicitly) and restores the prior flag
    afterward. Leaves ``DisplayWhenAdded`` unchanged.
    """

    def direct() -> str:
        manager = adapter.currentSketchManager
        previous = bool(manager.AddToDB)
        manager.AddToDB = True
        try:
            return cast(str, operation())
        finally:
            manager.AddToDB = previous

    return cast(
        AdapterResult[str], adapter._handle_com_operation(operation_name, direct)
    )


def _add_circle_impl(
    adapter: Any, center_x: float, center_y: float, radius: float
) -> AdapterResult[str]:
    """Add a circle by centre and radius (mm) via ``CreateCircleByRadius``.

    Registers the entity and returns its ID (e.g. ``"Circle_2"``).
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _circle_operation() -> str:
        """Inner COM closure that calls CreateCircleByRadius and registers the entity.

        Returns:
            str: Registered entity ID for the new circle.

        Raises:
            Exception: If ``CreateCircleByRadius`` returns ``None``.
        """
        circle = adapter.currentSketchManager.CreateCircleByRadius(
            center_x / 1000.0, center_y / 1000.0, 0, radius / 1000.0
        )
        if not circle:
            raise Exception("Failed to create circle")
        return cast(
            AdapterResult[str], adapter._register_sketch_entity("Circle", circle)
        )

    return _create_direct_to_db(adapter, "add_circle", _circle_operation)


def _add_rectangle_impl(
    adapter: Any, x1: float, y1: float, x2: float, y2: float
) -> AdapterResult[str]:
    """Add a corner-defined rectangle (mm) via ``CreateCornerRectangle``.

    Registers the returned four-line array as one composite entity and returns
    its ID (e.g. ``"Rectangle_3"``).
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _rectangle_operation() -> str:
        """Inner COM closure that calls CreateCornerRectangle and registers the entity.

        Returns:
            str: Registered entity ID for the new rectangle.

        Raises:
            Exception: If ``CreateCornerRectangle`` returns ``None``.
        """
        lines = adapter.currentSketchManager.CreateCornerRectangle(
            x1 / 1000.0, y1 / 1000.0, 0, x2 / 1000.0, y2 / 1000.0, 0
        )
        if not lines:
            raise Exception("Failed to create rectangle")
        entity_id = cast(str, adapter._register_sketch_entity("Rectangle", lines))
        # Like polygons, rectangles register as a SAFEARRAY tuple of segment
        # handles, with no single dispatch ``GetCenterPoint`` to recover the
        # geometric centre from later. Stash it now so the rectangle ID is a
        # valid seed for ``sketch_circular_pattern``.
        adapter._sketch_entity_centers[entity_id] = (
            (x1 + x2) / 2.0,
            (y1 + y2) / 2.0,
        )
        return entity_id

    return _create_direct_to_db(adapter, "add_rectangle", _rectangle_operation)


def _add_arc_impl(
    adapter: Any,
    center_x: float,
    center_y: float,
    start_x: float,
    start_y: float,
    end_x: float,
    end_y: float,
) -> AdapterResult[str]:
    """Add a CCW circular arc (coords in mm, Z=0) via ``SketchManager.CreateArc``.

    Registers the entity and returns its ID (e.g. ``"Arc_4"``).
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _arc_operation() -> str:
        """Inner COM closure that calls CreateArc and registers the entity.

        Returns:
            str: Registered entity ID for the new arc.

        Raises:
            Exception: If ``CreateArc`` returns ``None``.
        """
        arc = adapter.currentSketchManager.CreateArc(
            center_x / 1000.0,
            center_y / 1000.0,
            0,
            start_x / 1000.0,
            start_y / 1000.0,
            0,
            end_x / 1000.0,
            end_y / 1000.0,
            0,
            1,
        )
        if not arc:
            raise Exception("Failed to create arc")
        return cast(AdapterResult[str], adapter._register_sketch_entity("Arc", arc))

    return _create_direct_to_db(adapter, "add_arc", _arc_operation)


def _add_spline_impl(
    adapter: Any, points: list[dict[str, float]]
) -> AdapterResult[str]:
    """Add a NURBS spline via ``CreateSpline2(points, simulateNaturalEnds=False)``.

    ``points`` is a list of at least 2 ``{"x", "y"}`` dicts in mm (Z forced to 0).
    Registers the entity and returns its ID (e.g. ``"Spline_5"``).
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _spline_operation() -> str:
        if len(points) < 2:
            raise Exception("add_spline requires at least 2 points")

        spline_points: list[float] = []
        for point in points:
            spline_points.extend([point["x"] / 1000.0, point["y"] / 1000.0, 0.0])

        # pywin32 late binding unpacks a bare list into N positional
        # VARIANTs, so SolidWorks sees 3*N+1 arguments instead of 2 and
        # rejects the call with DISP_E_BADPARAMCOUNT. Wrap the doubles in a
        # SAFEARRAY VARIANT (VT_ARRAY|VT_R8), using the same lazy-import dance as
        # add_sketch_constraint so non-Windows CI still exercises this path.
        try:
            import pythoncom as _pythoncom
            from win32com.client import VARIANT as _VARIANT
        except ImportError:
            _pythoncom = None  # type: ignore[assignment]
            _VARIANT = None  # type: ignore[assignment]

        points_arg: Any
        if _pythoncom is not None and _VARIANT is not None:
            points_arg = _VARIANT(_pythoncom.VT_ARRAY | _pythoncom.VT_R8, spline_points)
        elif sys.platform == "win32":
            raise Exception("pywin32 is required for add_spline on Windows")
        else:
            points_arg = spline_points

        spline = adapter.currentSketchManager.CreateSpline2(points_arg, False)
        if not spline:
            raise Exception("Failed to create spline")
        return cast(str, adapter._register_sketch_entity("Spline", spline))

    return _create_direct_to_db(adapter, "add_spline", _spline_operation)


def _add_centerline_impl(
    adapter: Any, x1: float, y1: float, x2: float, y2: float
) -> AdapterResult[str]:
    """Add a construction centre-line (mm) via ``SketchManager.CreateCenterLine``.

    Used as a revolve axis or mirror line. Returns an ID string (e.g.
    ``"Centerline_9341"``).
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _centerline_operation() -> str:
        """Inner COM closure that calls CreateCenterLine and registers
        the resulting entity so it can be referenced by subsequent
        dimension and constraint calls (e.g. as the centerline of a
        ``symmetric`` relation).

        Returns:
            str: Registered entity ID (e.g. ``"Centerline_3"``).

        Raises:
            Exception: If ``CreateCenterLine`` returns ``None``.
        """
        centerline = adapter.currentSketchManager.CreateCenterLine(
            x1 / 1000.0, y1 / 1000.0, 0, x2 / 1000.0, y2 / 1000.0, 0
        )
        if not centerline:
            raise Exception("Failed to create centerline")
        return cast(str, adapter._register_sketch_entity("Centerline", centerline))

    return _create_direct_to_db(adapter, "add_centerline", _centerline_operation)


def _add_polygon_impl(
    adapter: Any,
    center_x: float,
    center_y: float,
    radius: float,
    sides: int,
) -> AdapterResult[str]:
    """Add a regular polygon inscribed in a circle via ``CreatePolygon``.

    Passes all 8 required COM args (fewer triggers ``Parameter not optional``).
    Places the vertex on +X at circumradius ``radius`` (mm, ``Inscribed=True``)
    for deterministic orientation; ``sides`` must be 3-40. Registers in
    ``adapter._sketch_entities`` and returns the ID (e.g. ``"Polygon_3"``).
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _polygon_operation() -> str:
        """Inner COM closure that calls CreatePolygon.

        Returns:
            str: Registered entity ID for the polygon (e.g. ``"Polygon_3"``).

        Raises:
            Exception: If ``CreatePolygon`` returns ``None``.
        """
        polygon = adapter.currentSketchManager.CreatePolygon(
            center_x / 1000.0,
            center_y / 1000.0,
            0,
            (center_x + radius) / 1000.0,
            center_y / 1000.0,
            0,
            sides,
            True,
        )
        if not polygon:
            raise Exception("Failed to create polygon")
        # Register so the returned ID is usable by sketch_linear_pattern,
        # sketch_circular_pattern, sketch_mirror, and sketch_offset; without
        # this the polygon string is opaque and every downstream op fails
        # with "Unknown sketch entity 'Polygon_*'".
        entity_id = cast(str, adapter._register_sketch_entity("Polygon", polygon))
        # Polygons register as a SAFEARRAY tuple of segments, so there's no
        # single dispatch ``GetCenterPoint`` to recover the center from later.
        # Stash the known center so ``sketch_circular_pattern`` can derive the
        # seed-to-axis offset for polygon seeds.
        adapter._sketch_entity_centers[entity_id] = (center_x, center_y)
        return entity_id

    return _create_direct_to_db(adapter, "add_polygon", _polygon_operation)


def _add_ellipse_impl(
    adapter: Any,
    center_x: float,
    center_y: float,
    major_axis: float,
    minor_axis: float,
) -> AdapterResult[str]:
    """Add an axis-aligned ellipse via ``SketchManager.CreateEllipse``.

    Centre and full ``major_axis`` / ``minor_axis`` lengths are in mm (major on
    +X, minor on +Y; not rotatable). Registers the entity and returns its ID
    (e.g. ``"Ellipse_4"``).
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _ellipse_operation() -> str:
        """Inner COM closure that calls CreateEllipse and registers the entity.

        Returns:
            str: Registered entity ID for the new ellipse.

        Raises:
            Exception: If ``CreateEllipse`` returns ``None``.
        """
        ellipse = adapter.currentSketchManager.CreateEllipse(
            center_x / 1000.0,
            center_y / 1000.0,
            0,
            (center_x + major_axis / 2) / 1000.0,
            center_y / 1000.0,
            0,
            center_x / 1000.0,
            (center_y + minor_axis / 2) / 1000.0,
            0,
        )
        if not ellipse:
            raise Exception("Failed to create ellipse")
        return cast(str, adapter._register_sketch_entity("Ellipse", ellipse))

    return _create_direct_to_db(adapter, "add_ellipse", _ellipse_operation)


def _add_sketch_constraint_impl(
    adapter: Any,
    entity1: str,
    entity2: str | None,
    relation_type: str,
    entity3: str | None = None,
) -> AdapterResult[str]:
    """Add a geometric relation via ``ISketchRelationManager.AddRelation``.

    Uses ``AddRelation`` with ``VARIANT(VT_ARRAY | VT_DISPATCH, [...])``
    because legacy ``SketchAddConstraints`` no-ops on SW 2026/3DEXPERIENCE and
    pywin32 cannot marshal a plain list of CDispatch objects.

    Entities may be registered IDs, point refs (``"Circle_1.center"``,
    ``"Line_2.start"``), or ``"origin"``. ``entity3`` is valid only for
    ``"symmetric"`` (the centerline of symmetry). Returns the constraint ID.
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _constraint_operation() -> str:
        if not adapter.currentModel:
            raise Exception("No active model")

        rt_norm = (relation_type or "").strip().lower()
        relation_type_enum = RELATION_NAME_MAP.get(rt_norm)
        if relation_type_enum is None:
            supported = ", ".join(sorted(RELATION_NAME_MAP))
            raise Exception(
                f"Unsupported relation type '{relation_type}'. Supported: {supported}"
            )

        # Arity validation per relation type
        if rt_norm in _THREE_ENTITY_RELATIONS:
            if entity2 is None or entity3 is None:
                raise Exception(
                    f"Relation '{relation_type}' requires entity1, entity2, "
                    "and entity3 ('symmetric': the centerline of symmetry; "
                    "'intersection': the second segment)"
                )
        elif entity3 is not None:
            raise Exception(
                f"Relation '{relation_type}' does not accept entity3 — only "
                "'symmetric' and 'intersection' take a third entity"
            )

        # Each ref may be a plain registry ID, a "<ID>.<suffix>" point ref,
        # or "origin"; _resolve_entity_ref raises with a targeted message.
        entities = [_resolve_entity_ref(adapter, entity1)]
        if entity2:
            entities.append(_resolve_entity_ref(adapter, entity2))
        if entity3:
            entities.append(_resolve_entity_ref(adapter, entity3))

        # Flag IModelDoc2 + ISketch + ISketchRelationManager so late-binding
        # resolves GetActiveSketch2, RelationManager, and AddRelation as
        # methods/properties correctly.
        try:
            from .. import sw_type_info as _sw_type_info
        except ImportError:
            _sw_type_info = None  # type: ignore[assignment]
        if _sw_type_info is not None:
            model = _sw_type_info.early_bound_or_flag(
                adapter.currentModel, "IModelDoc2", "GetActiveSketch2"
            )
        else:
            model = adapter.currentModel

        # Prefer the method-flagged ``currentModel`` dispatch (flagged just
        # above); a bare ``swApp.ActiveDoc`` is unflagged, so on a drifted
        # gen_py cache its ``GetActiveSketch2`` raises ``Member not found``
        # or resolves non-callable and yields ``None`` (issue #29).
        active_sketch = adapter._attempt(
            lambda: model.GetActiveSketch2(), default=None
        ) or adapter._attempt(
            lambda: adapter.swApp.ActiveDoc.GetActiveSketch2(), default=None
        )
        if active_sketch is None:
            raise Exception(
                "No active sketch on the model — create_sketch first or "
                "open the existing sketch for edit."
            )
        relmgr = adapter._attempt(lambda: active_sketch.RelationManager, default=None)
        if relmgr is None:
            raise Exception("Active sketch has no RelationManager")

        # pywin32 won't auto-marshal a Python list of CDispatch entities to a
        # SAFEARRAY; the VT_ARRAY|VT_DISPATCH variant is the shape SolidWorks
        # accepts. Mirror the lazy-import dance used for sw_type_info above so
        # non-Windows CI (where pywin32 isn't installed) still exercises this
        # call path; fake adapters used in unit tests accept any sequence.
        try:
            import pythoncom as _pythoncom
            from win32com.client import VARIANT as _VARIANT
        except ImportError:
            _pythoncom = None  # type: ignore[assignment]
            _VARIANT = None  # type: ignore[assignment]

        ents_variant: Any
        if _pythoncom is not None and _VARIANT is not None:
            ents_variant = _VARIANT(
                _pythoncom.VT_ARRAY | _pythoncom.VT_DISPATCH, entities
            )
        elif sys.platform == "win32":
            # On Windows the real adapter feeds entities to a live COM method
            # that requires the SAFEARRAY shape. Fail clearly instead of letting
            # AddRelation surface a low-level "server threw an exception" COM
            # error from an unwrappable list argument.
            raise Exception("pywin32 is required for add_sketch_constraint on Windows")
        else:
            # Non-Windows: this branch is exercised only by mocked unit tests
            # whose fake AddRelation accepts any sequence.
            ents_variant = entities
        sketch_relation, add_err = adapter._attempt_with_error(
            lambda: relmgr.AddRelation(ents_variant, relation_type_enum)
        )
        if add_err is not None or sketch_relation is None:
            target = f"'{entity1}'" + (f" and '{entity2}'" if entity2 else "")
            detail = f": {add_err}" if add_err else ""
            raise Exception(
                f"SolidWorks rejected '{relation_type}' relation on {target}{detail}"
            )

        return cast(
            str,
            adapter._register_sketch_entity("Constraint", sketch_relation),
        )

    return cast(
        AdapterResult[str],
        adapter._handle_com_operation("add_sketch_constraint", _constraint_operation),
    )


# Dimension types that measure between two sketch POINTS (point refs like
# "Circle_1.center" / "Line_2.start" / "Line_2.end", or "origin"). These are
# the driving-dimension building blocks that anchor geometry semantically
# instead of with "fix" relations.
_POINT_DISTANCE_TYPES: frozenset[str] = frozenset(
    {"horizontal_distance", "vertical_distance", "distance"}
)


def _point_pair_dimension_placement(
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
    dim_type: str,
    constants: dict[str, int],
) -> tuple[float, float, float, int]:
    """Compute the dimension-text placement for a point-pair dimension.

    Text sits at the pair's midpoint, pushed perpendicular to the measured
    direction so it doesn't land on the geometry: below for horizontal
    dimensions, to the right for vertical, along the left-hand normal for
    aligned ("distance"). Coordinates are in metres (COM units).

    Returns:
        tuple[float, float, float, int]: ``(x, y, z, direction)`` with
        ``direction`` one of the ``swSmartDimensionDirection*`` constants.
    """
    mid_x = (p1[0] + p2[0]) / 2.0
    mid_y = (p1[1] + p2[1]) / 2.0
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    span = max(abs(dx), abs(dy), 0.01)
    offset = max(0.005, 0.25 * span)

    if dim_type == "horizontal_distance":
        return (
            mid_x,
            mid_y - offset,
            0.0,
            constants["swSmartDimensionDirectionDown"],
        )
    if dim_type == "vertical_distance":
        return (
            mid_x + offset,
            mid_y,
            0.0,
            constants["swSmartDimensionDirectionRight"],
        )
    # Aligned: push along the left-hand normal of p1->p2.
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length, dx / length
    if abs(nx) >= abs(ny):
        direction = constants[
            "swSmartDimensionDirectionRight"
            if nx >= 0
            else "swSmartDimensionDirectionLeft"
        ]
    else:
        direction = constants[
            "swSmartDimensionDirectionUp"
            if ny >= 0
            else "swSmartDimensionDirectionDown"
        ]
    return (mid_x + nx * offset, mid_y + ny * offset, 0.0, direction)


def _add_sketch_dimension_impl(
    adapter: Any,
    entity1: str,
    entity2: str | None,
    dimension_type: str,
    value: float,
) -> AdapterResult[str]:
    """Add a driving dimension to one or two registered sketch entities.

    Supported ``dimension_type`` values (``value`` in mm, or degrees for angular):
    - ``linear``: single-entity horizontal/vertical smart dim.
    - ``angular``: angle between two lines sharing a vertex.
    - ``radial`` / ``diameter``: arc/circle via ``AddRadialDimension2`` /
      ``AddDiameterDimension2`` (avoids the interactive Modify dialog).
    - ``horizontal_distance`` / ``vertical_distance`` / ``distance``: between
      two point refs (``"Circle_1.center"``, ``"Line_2.start"``) or ``"origin"``.

    Returns the registered dimension entity ID.
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _dimension_operation() -> str:
        """Resolve entities, place the dimension, and set its value via ``SetSystemValue3``/``2``."""
        import math as _math_dim

        # Re-assert per-call: SolidWorks resets swInputDimValOnCreate (10)
        # when entering a new sketch, so the global connect-time suppression
        # is not sufficient. Setting it to False here prevents the Modify
        # dialog from blocking unattended automation.
        _sw = getattr(adapter, "swApp", None)
        if _sw:
            adapter._attempt(lambda: _sw.SetUserPreferenceToggle(10, False))
            adapter._attempt(lambda: _sw.SetUserPreferenceToggle(372, False))
            adapter._attempt(lambda: _sw.SetUserPreferenceToggle(520, False))

        def _radial_dimension_placement() -> tuple[float, float, float, int]:
            """Compute a deterministic placement for radial/diameter dimensions.

            Avoids additional COM geometry reads that can block on some live sessions.
            """
            offset = max(0.01, min(0.05, abs(value) / 1000.0 + 0.01))
            return (
                offset,
                offset,
                0.0,
                adapter.constants["swSmartDimensionDirectionUp"],
            )

        if not adapter.currentModel:
            return f"Dimension_{int(time.time() * 1000) % 10000}"

        entity1_obj = _resolve_entity_ref(adapter, entity1)
        entity2_obj = _resolve_entity_ref(adapter, entity2) if entity2 else None

        dim_type = (dimension_type or "linear").strip().lower()
        placement = None
        if dim_type == "angular" and entity2_obj is not None:
            placement = adapter._angular_dimension_placement(entity1_obj, entity2_obj)
        elif dim_type == "linear":
            placement = adapter._single_line_dimension_placement(entity1_obj)
        elif dim_type in {"radial", "diameter"}:
            placement = _radial_dimension_placement()
        elif dim_type in _POINT_DISTANCE_TYPES:
            if entity2_obj is None:
                raise Exception(
                    f"Dimension type '{dim_type}' requires two point refs "
                    f'(e.g. "Circle_1.center" and "origin")'
                )
            p1 = adapter._point_xyz(entity1_obj)
            p2 = adapter._point_xyz(entity2_obj)
            if p1 is None or p2 is None:
                bad = entity1 if p1 is None else entity2
                raise Exception(
                    f"Dimension type '{dim_type}' requires two point refs; "
                    f"'{bad}' did not resolve to a sketch point. Use "
                    f'"<EntityId>.center/.start/.end" or "origin".'
                )
            placement = _point_pair_dimension_placement(
                p1, p2, dim_type, adapter.constants
            )

        if placement is None:
            raise Exception(
                f"Unsupported or ambiguous dimension placement for type '{dim_type}'"
            )

        text_x, text_y, text_z, direction = placement

        def _try_create_angular_dimension() -> Any:
            """Attempt to create an angular dimension between two line segments.

            Finds the shared vertex between ``entity1_obj`` and
            ``entity2_obj``, then iterates through every (segment, vertex,
            direction) combination until SolidWorks accepts the placement.

            Returns:
                Any: The SolidWorks display-dimension COM object on success,
                or ``None`` if all attempts fail.
            """
            shared_vertex = adapter._shared_segment_vertex(entity1_obj, entity2_obj)
            if shared_vertex is None:
                return None

            _, vertex1, vertex2 = shared_vertex
            segment_attempts = ((entity1_obj, vertex1), (entity2_obj, vertex2))
            direction_attempts = [direction] + [
                candidate
                for candidate in (
                    adapter.constants["swSmartDimensionDirectionRight"],
                    adapter.constants["swSmartDimensionDirectionUp"],
                    adapter.constants["swSmartDimensionDirectionLeft"],
                    adapter.constants["swSmartDimensionDirectionDown"],
                )
                if candidate != direction
            ]

            for segment_obj, vertex_obj in segment_attempts:
                for candidate_direction in direction_attempts:
                    adapter.currentModel.ClearSelection2(True)
                    if not adapter._select_sketch_entity(segment_obj, append=False):
                        continue
                    if not adapter._attempt(
                        lambda vo=vertex_obj: bool(vo.Select2(True, 0)), default=False
                    ):
                        continue
                    display_dim = adapter._attempt(
                        lambda d=candidate_direction: (
                            adapter.currentModel.Extension.AddDimension(
                                text_x, text_y, text_z, d
                            )
                        ),
                        default=None,
                    )
                    if display_dim:
                        return display_dim
            return None

        if dim_type == "angular":
            display_dim = _try_create_angular_dimension()
        else:
            adapter.currentModel.ClearSelection2(True)
            if not adapter._select_sketch_entity(entity1_obj, append=False):
                raise Exception(f"Failed to select primary entity '{entity1}'")
            if entity2_obj is not None and not adapter._select_sketch_entity(
                entity2_obj, append=True
            ):
                raise Exception(f"Failed to select secondary entity '{entity2}'")

            if dim_type == "radial":
                display_dim = adapter._attempt(
                    lambda: adapter.currentModel.AddRadialDimension2(
                        text_x, text_y, text_z
                    ),
                    default=None,
                )
            elif dim_type == "diameter":
                display_dim = adapter._attempt(
                    lambda: adapter.currentModel.AddDiameterDimension2(
                        text_x, text_y, text_z
                    ),
                    default=None,
                )
            elif dim_type == "horizontal_distance":
                display_dim = adapter._attempt(
                    lambda: adapter.currentModel.AddHorizontalDimension2(
                        text_x, text_y, text_z
                    ),
                    default=None,
                ) or adapter._attempt(
                    lambda: adapter.currentModel.Extension.AddDimension(
                        text_x, text_y, text_z, direction
                    ),
                    default=None,
                )
            elif dim_type == "vertical_distance":
                display_dim = adapter._attempt(
                    lambda: adapter.currentModel.AddVerticalDimension2(
                        text_x, text_y, text_z
                    ),
                    default=None,
                ) or adapter._attempt(
                    lambda: adapter.currentModel.Extension.AddDimension(
                        text_x, text_y, text_z, direction
                    ),
                    default=None,
                )
            elif dim_type == "distance":
                # Aligned point-pair dim: swSmartDimensionDirection_e has no
                # aligned member, so Extension.AddDimension cannot create one
                # between two points (returns None, verified live on
                # SW 2026). AddDimension2 places the classic smart dimension
                # on the selection, which for two points with the text pushed
                # along the pair's normal is the aligned distance.
                display_dim = adapter._attempt(
                    lambda: adapter.currentModel.AddDimension2(text_x, text_y, text_z),
                    default=None,
                )
            else:
                # Use a single deterministic AddDimension call for non-angular
                # dimensions that require extension-line direction.
                display_dim = adapter._attempt(
                    lambda: adapter.currentModel.Extension.AddDimension(
                        text_x, text_y, text_z, direction
                    ),
                    default=None,
                )

        if not display_dim:
            raise Exception(
                f"SolidWorks failed to create '{dim_type}' sketch dimension"
            )

        if dim_type == "angular":
            value_si = value * _math_dim.pi / 180.0
        else:
            value_si = value / 1000.0

        dim_obj = (
            adapter._attempt(lambda: display_dim.GetDimension2(0), default=None)
            or adapter._attempt(lambda: display_dim.GetDimension(), default=None)
            or display_dim
        )
        if (
            adapter._attempt(
                lambda: dim_obj.SetSystemValue3(value_si, 1, None), default=None
            )
            is None
        ):
            if (
                adapter._attempt(
                    lambda: dim_obj.SetSystemValue2(value_si, 1), default=None
                )
                is None
            ):
                if hasattr(dim_obj, "SystemValue"):
                    dim_obj.SystemValue = value_si

        return cast(
            AdapterResult[str],
            adapter._register_sketch_entity("Dimension", display_dim),
        )

    return cast(
        AdapterResult[str],
        adapter._handle_com_operation("add_sketch_dimension", _dimension_operation),
    )


def _select_sketch_entities(adapter: Any, entity_ids: list[str], mark: int) -> None:
    """Select registered sketch entities under ``mark`` via ``ISketchSegment.Select4``.

    Flags ``ISelectionMgr`` via ``sw_type_info`` so ``CreateSelectData`` does
    not fail with ``Member not found`` under late binding. Raises if any ID is
    missing from ``adapter._sketch_entities`` or ``Select4`` returns ``False``.
    """
    try:
        from .. import sw_type_info as _sw_type_info
    except ImportError:
        _sw_type_info = None  # type: ignore[assignment]

    sel_mgr = adapter.currentModel.SelectionManager
    if _sw_type_info is not None:
        sel_mgr = _sw_type_info.early_bound_or_flag(
            sel_mgr, "ISelectionMgr", "CreateSelectData"
        )
    select_data = sel_mgr.CreateSelectData()
    select_data.Mark = mark
    for ent_id in entity_ids:
        entity = adapter._sketch_entities.get(ent_id)
        if entity is None:
            raise Exception(
                f"Unknown sketch entity '{ent_id}'. Use IDs returned by "
                "add_line/add_arc/add_circle/add_spline/add_centerline."
            )
        # ``CreatePolygon`` returns a SAFEARRAY (tuple) of segments, not one
        # dispatch; iterate tuples/lists so group IDs work like single entities.
        if isinstance(entity, (list, tuple)):
            for segment in entity:
                # Bind to ``ISketchSegment`` for ``Select4`` (derived
                # ``ISketchArc``/``ISketchLine`` omit it; avoid ``IEntity``
                # because its Select4 DISPID 65556 collides with
                # ``ISketchSegment.Select2``).
                ok = _sw_type_info.early_bound(segment, "ISketchSegment").Select4(
                    True, select_data
                )
                if not ok:
                    raise Exception(
                        f"Failed to select segment of sketch entity '{ent_id}'"
                    )
        else:
            ok = _sw_type_info.early_bound(entity, "ISketchSegment").Select4(
                True, select_data
            )
            if not ok:
                raise Exception(f"Failed to select sketch entity '{ent_id}'")


def _sketch_linear_pattern_impl(
    adapter: Any,
    entities: list[str],
    direction_x: float,
    direction_y: float,
    spacing: float,
    count: int,
) -> AdapterResult[str]:
    """Create a 1D linear sketch pattern via ``CreateLinearSketchStepAndRepeat``.

    ``spacing`` is in mm (converted to m); ``(direction_x, direction_y)`` sets
    ``AngleX`` via ``atan2`` with ``NumY=1`` and ``count >= 2``. Returns a
    synthesized ``"LinearPattern_<count>x<spacing>_<rand>"`` ID because the COM
    call only returns a bool.
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _linear_pattern_operation() -> str:
        if not entities:
            raise Exception("sketch_linear_pattern requires at least one entity")
        if count < 2:
            raise Exception("sketch_linear_pattern requires count >= 2")
        if spacing <= 0:
            raise Exception("sketch_linear_pattern requires spacing > 0")
        if math.hypot(direction_x, direction_y) < 1e-9:
            raise Exception(
                "sketch_linear_pattern requires a non-zero direction vector"
            )

        # Validate every entity ID exists in the registry before mutating
        # selection state, so an unknown ID doesn't leave SW with a
        # half-built selection.
        for ent_id in entities:
            if ent_id not in adapter._sketch_entities:
                raise Exception(
                    f"Unknown sketch entity '{ent_id}'. Use IDs returned by "
                    "add_line/add_arc/add_circle/add_spline/add_centerline."
                )

        # Clear any pre-existing selection so SW only sees the seed entities.
        adapter.currentModel.ClearSelection2(True)
        try:
            _select_sketch_entities(adapter, entities, mark=0)

            angle_x = math.atan2(direction_y, direction_x)
            # Direction 2 (Y) goes 90° from direction 1; NumY=1 keeps it
            # single-row so the second-axis spacing/angle aren't actually
            # consumed, but SW still wants well-formed values.
            angle_y = angle_x + math.pi / 2.0

            ok = adapter.currentSketchManager.CreateLinearSketchStepAndRepeat(
                count,  # NumX
                1,  # NumY
                spacing / 1000.0,  # SpacingX (metres)
                0.0,  # SpacingY
                angle_x,  # AngleX (radians)
                angle_y,  # AngleY (radians)
                "",  # DeleteInstances
                False,  # XSpacingDim
                False,  # YSpacingDim
                False,  # AngleDim
                False,  # CreateNumOfInstancesDimInXDir
                False,  # CreateNumOfInstancesDimInYDir
            )
            if not ok:
                raise Exception("Failed to create linear sketch pattern")
        finally:
            adapter.currentModel.ClearSelection2(True)

        return f"LinearPattern_{count}x{spacing}_{int(time.time() * 1000) % 10000}"

    return cast(
        AdapterResult[str],
        adapter._handle_com_operation(
            "sketch_linear_pattern", _linear_pattern_operation
        ),
    )


def _sketch_circular_pattern_impl(
    adapter: Any,
    entities: list[str],
    angle: float,
    count: int,
) -> AdapterResult[str]:
    """Create a circular sketch pattern about the sketch origin via ``CreateCircularSketchStepAndRepeat``.

    Derives ``(ArcRadius, ArcAngle)`` from the first seed's centre relative to
    the sketch origin (the COM API has no pattern-centre parameter). ``angle``
    is total sweep in degrees (``angle / count`` for 360°, else
    ``angle / (count - 1)``), ``count >= 2``. Returns a synthesized ID since
    the COM call only returns a bool.
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _circular_pattern_operation() -> str:
        if not entities:
            raise Exception("sketch_circular_pattern requires at least one entity")
        if count < 2:
            raise Exception("sketch_circular_pattern requires count >= 2")
        if angle <= 0:
            raise Exception("sketch_circular_pattern requires angle > 0")

        # Validate every entity ID exists before mutating selection state.
        for ent_id in entities:
            if ent_id not in adapter._sketch_entities:
                raise Exception(
                    f"Unknown sketch entity '{ent_id}'. Use IDs returned by "
                    "add_line/add_arc/add_circle/add_spline/add_centerline."
                )

        adapter.currentModel.ClearSelection2(True)
        try:
            _select_sketch_entities(adapter, entities, mark=0)

            # ArcRadius is the seed-to-axis distance; ArcAngle is the angle (rad)
            # from the seed toward the axis (not a starting angle; ArcAngle=0 puts
            # the axis at +X from the seed). Compute both from the seed's centre
            # relative to the sketch origin (non-zero centers are rejected above;
            # wrong values collapse instances to a 1 mm ring, see #17).
            try:
                from .. import sw_type_info as _sw_type_info
            except ImportError:
                _sw_type_info = None  # type: ignore[assignment]

            first_entity = adapter._sketch_entities.get(entities[0])

            seed_xy: tuple[float, float] | None = None

            # Polygons/rectangles register as segment tuples without
            # GetCenterPoint, so read the centre stashed in _sketch_entity_centers.
            if isinstance(first_entity, (list, tuple)):
                seed_xy = adapter._sketch_entity_centers.get(entities[0])
                if seed_xy is None:
                    # Polygons and rectangles always reach the cached branch
                    # above, so naming them here would be misleading: the
                    # caller is hitting this with a group seed whose
                    # ``add_*`` writer never stashed a centre. List only the
                    # always-works primitive types.
                    raise Exception(
                        f"sketch_circular_pattern can't derive the seed centre "
                        f"for '{entities[0]}' — this entity type registers as "
                        f"a group (tuple of segments) with no cached centre. "
                        f"Use a circle, arc, or ellipse seed."
                    )

            if (
                seed_xy is None
                and first_entity is not None
                and _sw_type_info is not None
            ):
                # Flag GetCenterPoint by name (shared by ISketchArc and
                # ISketchEllipse, whose DISPIDs may differ) so pywin32 invokes
                # it as a method instead of a property.
                _sw_type_info.flag_method_names(first_entity, "GetCenterPoint")
                point = adapter._attempt(lambda: first_entity.GetCenterPoint())
                if point is not None and hasattr(point, "__len__") and len(point) >= 2:
                    seed_xy = (float(point[0]) * 1000.0, float(point[1]) * 1000.0)

            # Reject seeds without GetCenterPoint (lines, splines, centerlines)
            # instead of falling back to a bogus 1 mm pattern radius.
            if seed_xy is None:
                raise Exception(
                    f"sketch_circular_pattern can't derive the seed centre "
                    f"for '{entities[0]}' — this seed type has no "
                    f"GetCenterPoint dispatch on ISketchArc/ISketchEllipse. "
                    f"Use a circle, arc, ellipse, or polygon seed."
                )

            # Rotation axis is always the sketch origin (0, 0); SW's
            # ``CreateCircularSketchStepAndRepeat`` has no pattern-centre
            # parameter, so dx/dy from seed to axis is just ``-seed``.
            dx_mm = -seed_xy[0]
            dy_mm = -seed_xy[1]
            arc_radius_mm = math.hypot(dx_mm, dy_mm)
            arc_angle_rad = math.atan2(dy_mm, dx_mm) if arc_radius_mm > 0 else 0.0

            # ``CreateCircularSketchStepAndRepeat`` silently returns False on
            # negative ``ArcAngle`` values; the bundled VBA/C# examples all
            # pass positive radians (e.g. ``4.732863934409`` ≈ 271°).  Python's
            # ``atan2`` produces ``-π`` for a seed on the +X axis (because
            # ``-seed_xy[1]`` is ``-0.0``), which is geometrically equivalent
            # to ``+π`` but fails the COM call.  Normalise to ``[0, 2π)``.
            if arc_angle_rad < 0:
                arc_angle_rad += 2.0 * math.pi

            # ``CreateCircularSketchStepAndRepeat`` silently returns False on
            # negative ``ArcAngle`` values; the bundled VBA/C# examples all
            # pass positive radians (e.g. ``4.732863934409`` ≈ 271°).  Python's
            # ``atan2`` produces ``-π`` for a seed on the +X axis (because
            # ``-seed_xy[1]`` is ``-0.0``), which is geometrically equivalent
            # to ``+π`` but fails the COM call.  Normalise to ``[0, 2π)``.
            if arc_angle_rad < 0:
                arc_angle_rad += 2.0 * math.pi

            # 1 mm minimum keeps SW from silently rejecting the call when
            # the seed sits right on the pattern centre.
            arc_radius_m = max(arc_radius_mm / 1000.0, 0.001)
            # For a full 360° pattern, ``angle / count`` keeps adjacent
            # instances evenly spaced (instance ``count`` would coincide
            # with the seed). For partial sweeps the last instance should
            # land at the full requested angle, so divide by ``count - 1``
            # instead; otherwise ``angle=180, count=3`` would reach only
            # 120°.
            angle_rad = math.radians(angle)
            if abs(angle - 360.0) < 1e-9:
                pattern_spacing = angle_rad / count
            else:
                pattern_spacing = angle_rad / (count - 1)

            ok = adapter.currentSketchManager.CreateCircularSketchStepAndRepeat(
                arc_radius_m,  # ArcRadius: seed-to-axis distance (metres)
                arc_angle_rad,  # ArcAngle: direction from seed to axis (radians)
                count,  # PatternNum
                pattern_spacing,  # PatternSpacing (radians)
                True,  # PatternRotate
                "",  # DeleteInstances
                False,  # RadiusDim
                False,  # AngleDim
                False,  # CreateNumOfInstancesDim
            )
            if not ok:
                raise Exception("Failed to create circular sketch pattern")
        finally:
            adapter.currentModel.ClearSelection2(True)

        return f"CircularPattern_{count}x{angle}deg_{int(time.time() * 1000) % 10000}"

    return cast(
        AdapterResult[str],
        adapter._handle_com_operation(
            "sketch_circular_pattern", _circular_pattern_operation
        ),
    )


def _sketch_mirror_impl(
    adapter: Any, entities: list[str], mirror_line: str
) -> AdapterResult[str]:
    """Mirror registered sketch entities about a centreline via ``IModelDoc2::SketchMirror``.

    Selects ``entities`` under mark 1 and ``mirror_line`` (from
    ``add_centerline``) under mark 2. ``SketchMirror`` returns void, so on
    success returns a synthesized ``"Mirror_<mirror_line_id>_<rand>"`` ID.
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _mirror_operation() -> str:
        if not entities:
            raise Exception("sketch_mirror requires at least one entity")
        if not mirror_line:
            raise Exception(
                "sketch_mirror requires a mirror_line entity ID (add_centerline)"
            )
        if mirror_line not in adapter._sketch_entities:
            raise Exception(
                f"Unknown mirror_line entity '{mirror_line}'. Use the ID "
                "returned by add_centerline."
            )
        # SketchMirror requires a centreline under mark=2 (any other segment
        # no-ops). Reject non-Centerline_ IDs up front.
        # TODO(#24-followup): inspect ConstructionGeometry on the live dispatch
        # instead of parsing the ID prefix (keep prefix check for mocks).
        if not mirror_line.startswith("Centerline_"):
            raise Exception(
                f"mirror_line must be a centerline (from add_centerline), "
                f"got '{mirror_line}'"
            )

        # Validate every source entity ID up front so an unknown ID does
        # not leave SW with a half-built selection state.
        for ent_id in entities:
            if ent_id not in adapter._sketch_entities:
                raise Exception(
                    f"Unknown sketch entity '{ent_id}'. Use IDs returned by "
                    "add_line/add_arc/add_circle/add_spline/add_centerline."
                )

        adapter.currentModel.ClearSelection2(True)
        try:
            # Mark 1 for the source segments per IModelDoc2::SketchMirror docs.
            _select_sketch_entities(adapter, entities, mark=1)
            # Mark 2 for the centreline.
            _select_sketch_entities(adapter, [mirror_line], mark=2)

            # IModelDoc2::SketchMirror is VT_VOID (no return value), so a
            # successful invocation is its own success signal.
            adapter.currentModel.SketchMirror()
        finally:
            adapter.currentModel.ClearSelection2(True)

        return f"Mirror_{mirror_line}_{int(time.time() * 1000) % 10000}"

    return cast(
        AdapterResult[str],
        adapter._handle_com_operation("sketch_mirror", _mirror_operation),
    )


def _sketch_offset_impl(
    adapter: Any,
    entities: list[str],
    offset_distance: float,
    reverse_direction: bool,
) -> AdapterResult[str]:
    """Offset selected sketch entities via ``ISketchManager::SketchOffset2``.

    ``offset_distance`` is in mm (> 0, converted to m; negated when
    ``reverse_direction`` is true). Pins ``BothDirections=False``,
    ``Chain=False``, ``CapEnds=False``, ``MakeConstruction=False``, and
    ``AddDimensions=False``. Returns a synthesized offset ID.
    """
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _offset_operation() -> str:
        if not entities:
            raise Exception("sketch_offset requires at least one entity")
        if offset_distance <= 0:
            raise Exception(
                "sketch_offset requires offset_distance > 0 — use "
                "reverse_direction to flip the side"
            )

        # Validate every entity ID up front so an unknown ID does not
        # leave SW with a half-built selection.
        for ent_id in entities:
            if ent_id not in adapter._sketch_entities:
                raise Exception(
                    f"Unknown sketch entity '{ent_id}'. Use IDs returned by "
                    "add_line/add_arc/add_circle/add_spline/add_centerline."
                )

        adapter.currentModel.ClearSelection2(True)
        try:
            _select_sketch_entities(adapter, entities, mark=0)

            # Negative Offset flips the side per SketchOffset2 docs.
            offset_m = (
                -offset_distance / 1000.0
                if reverse_direction
                else offset_distance / 1000.0
            )

            ok = adapter.currentSketchManager.SketchOffset2(
                offset_m,  # Offset (metres)
                False,  # BothDirections
                False,  # Chain
                0,  # CapEnds (swSkOffsetCapEndType_e: 0 = no caps)
                0,  # MakeConstruction (swSkOffsetMakeConstructionType_e: 0 = none)
                False,  # AddDimensions
            )
            if not ok:
                raise Exception("Failed to offset sketch entities")
        finally:
            adapter.currentModel.ClearSelection2(True)

        direction = "inward" if reverse_direction else "outward"
        return f"Offset_{offset_distance}_{direction}_{int(time.time() * 1000) % 10000}"

    return cast(
        AdapterResult[str],
        adapter._handle_com_operation("sketch_offset", _offset_operation),
    )


def _blank_sketch_impl(adapter: Any, sketch: str) -> AdapterResult[None]:
    """Hide a named sketch (e.g. a construction path) via ``IModelDoc2::BlankSketch``.

    Returns ``ERROR`` if no model is active or the sketch cannot be selected.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")

    def _op() -> None:
        model = adapter.currentModel
        ext = model.Extension
        adapter._attempt(lambda: model.ClearSelection2(True), default=None)
        ok = adapter._attempt(
            lambda: ext.SelectByID2(
                sketch, "SKETCH", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
            ),
            default=False,
        )
        if not ok:
            raise Exception(f"Failed to select sketch {sketch!r} to blank")
        adapter._attempt(lambda: model.BlankSketch(), default=None)
        adapter._attempt(lambda: model.ClearSelection2(True), default=None)

    return cast(
        AdapterResult[None], adapter._handle_com_operation("blank_sketch", _op)
    )


def _exit_sketch_impl(adapter: Any) -> AdapterResult[None]:
    """Exit any active sketch-edit mode on the model and clear adapter sketch state.

    Queries ``IModelDoc2.GetActiveSketch2`` in addition to checking
    ``adapter.currentSketchManager`` so sketches left open by prior runs or
    manual edits are also closed via ``SketchManager.InsertSketch(True)``.
    Returns ``WARNING`` when no model or sketch is active.
    """
    if adapter.currentModel is None:
        # No document means nothing can be in sketch-edit mode either.
        # Match the legacy "already exited" semantics so cleanup callers
        # that fire exit_sketch defensively don't see spurious errors.
        return AdapterResult(
            status=AdapterResultStatus.WARNING,
            error="No active sketch to exit",
        )

    def _exit_operation() -> str:
        try:
            from .. import sw_type_info as _sw_type_info
        except ImportError:
            _sw_type_info = None  # type: ignore[assignment]

        # ``GetActiveSketch2`` is a real zero-arg method on IModelDoc2.
        # Without flagging, pywin32 late binding resolves it as a property
        # and SW returns ``Member not found`` (the same root cause as
        # the cross-thread bugs in runbook #5).
        if _sw_type_info is not None:
            model = _sw_type_info.early_bound_or_flag(
                adapter.currentModel, "IModelDoc2", "GetActiveSketch2"
            )
        else:
            model = adapter.currentModel

        # Flagged ``currentModel`` first; unflagged ``ActiveDoc`` only as a
        # fallback (issue #29: gencache-state-dependent ``Member not found``).
        sw_active = adapter._attempt(
            lambda: model.GetActiveSketch2()
        ) or adapter._attempt(lambda: adapter.swApp.ActiveDoc.GetActiveSketch2())
        adapter_active = adapter.currentSketchManager

        # Already out of sketch-edit mode; clean up adapter state so a
        # future create_sketch starts from a known-good baseline, then
        # warn.  Using ``data`` to signal "no_op" lets callers tell the
        # difference between "I exited a sketch" and "nothing was open".
        if sw_active is None and adapter_active is None:
            return "no_active_sketch"

        # Prefer the adapter's SketchManager handle when available (it was
        # captured at create_sketch time on the executor thread, so it's
        # apartment-safe); fall back to a fresh ``currentModel.SketchManager``
        # for the SW-only state case.
        sketch_manager = adapter_active or adapter.currentModel.SketchManager
        if _sw_type_info is not None:
            sketch_manager = _sw_type_info.early_bound_or_flag(
                sketch_manager, "ISketchManager", "InsertSketch"
            )
        sketch_manager.InsertSketch(True)
        adapter.currentSketch = None
        adapter.currentSketchManager = None
        adapter._reset_sketch_entity_registry()
        return "exited"

    result = cast(
        AdapterResult[str],
        adapter._handle_com_operation("exit_sketch", _exit_operation),
    )
    # Translate "no sketch was open" into a WARNING so callers that branch
    # on ``is_error`` still treat already-exited as benign.  ``data`` is
    # the operation tag; ``error`` carries the human message.
    if result.is_success and result.data == "no_active_sketch":
        return cast(
            AdapterResult[None],
            AdapterResult(
                status=AdapterResultStatus.WARNING,
                error="No active sketch to exit",
            ),
        )
    if result.is_success:
        return cast(
            AdapterResult[None],
            AdapterResult(status=AdapterResultStatus.SUCCESS, data=None),
        )
    return cast(AdapterResult[None], result)


def _check_sketch_fully_defined_impl(
    adapter: Any,
    sketch_name: str | None = None,
) -> AdapterResult[dict[str, Any]]:
    """Check whether ``sketch_name`` (or the last/active sketch) is fully constrained.

    Probes ``ISketch.IsFullyConstrained``, ``GetStatus``, and ``FullyDefined``
    across SW API versions, normalizing via ``_probe_to_flag``. Returns
    ``{sketch_name, fully_defined, state, source_api}``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")

    def _to_bool(value: Any) -> bool | None:
        """Normalise an arbitrary raw value to a Python bool.

        Handles booleans, 0/1 integers and floats, truthy/falsy strings, and
        single-element sequences.

        Args:
            value: Raw value from a SolidWorks COM attribute or method return.

        Returns:
            bool | None: ``True``, ``False``, or ``None`` when the value is
            ambiguous or unrecognised.
        """
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and int(value) in (0, 1):
            return bool(int(value))
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "yes", "fully_defined", "fully defined"}:
                return True
            if normalized in {
                "false",
                "no",
                "under_defined",
                "under defined",
                "over_defined",
                "over defined",
            }:
                return False
        if isinstance(value, (list, tuple)) and value:
            return _to_bool(value[0])
        return None

    def _to_number(value: Any) -> float | None:
        """Normalise an arbitrary raw value to a float.

        Args:
            value: Raw value from a COM attribute or method return.

        Returns:
            float | None: Numeric value, or ``None`` when conversion fails.
        """
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value.strip())
            except ValueError:
                return None
        if isinstance(value, (list, tuple)) and value:
            return _to_number(value[0])
        return None

    def _probe_to_flag(source: str, raw: Any) -> bool | None:
        """Normalize a raw COM probe value to ``True``/``False``/``None`` using ``source``'s polarity."""
        source_lower = source.lower()
        text_value = str(raw).strip().lower() if raw is not None else ""
        numeric_value = _to_number(raw)

        if "underdefined" in source_lower or "under_defined" in source_lower:
            if numeric_value is not None:
                return numeric_value == 0
            bool_value = _to_bool(raw)
            if bool_value is not None:
                return not bool_value

        if "overdefined" in source_lower or "over_defined" in source_lower:
            if numeric_value is not None and numeric_value > 0:
                return False
            bool_value = _to_bool(raw)
            if bool_value is True:
                return False

        if "fullydefined" in source_lower or "fully_defined" in source_lower:
            bool_value = _to_bool(raw)
            if bool_value is not None:
                return bool_value

        if (
            "fully" in text_value
            and "under" not in text_value
            and "over" not in text_value
        ):
            return True
        if "under" in text_value or "over" in text_value:
            return False

        return _to_bool(raw)

    def _state_from_bool(flag: bool | None) -> str:
        """Convert a nullable bool flag to a descriptive state string.

        Args:
            flag: The fully-defined flag value.

        Returns:
            str: ``"fully_defined"``, ``"not_fully_defined"``, or
            ``"unknown"``.
        """
        if flag is True:
            return "fully_defined"
        if flag is False:
            return "not_fully_defined"
        return "unknown"

    def _get_sketch_payload() -> dict[str, Any]:
        """Main inner closure that locates the sketch and probes its constraint status.

        Resolves the sketch feature by name (falling back to the last-known
        name and then the currently open sketch).  Iterates through multiple
        API probes in priority order, stops at the first conclusive result.

        Returns:
            dict[str, Any]: Payload dict with keys ``sketch_name``,
            ``fully_defined``, ``state``, and ``source_api``.

        Raises:
            Exception: On unexpected COM errors during feature lookup.
        """
        sketch_feature = None
        sketch_obj = None
        resolved_name = sketch_name

        if sketch_name:
            sketch_feature = adapter._attempt(
                lambda: _sw_type_info.early_bound_doc(
                    adapter.currentModel
                ).FeatureByName(sketch_name),
                default=None,
            )
            if not sketch_feature:
                raise Exception(f"Sketch not found: {sketch_name}")
            sketch_obj = adapter._attempt(
                lambda: sketch_feature.GetSpecificFeature2(), default=None
            )
        else:
            sketch_obj = (
                adapter.currentSketch
                or adapter._attempt(
                    lambda: adapter.currentModel.GetActiveSketch2(), default=None
                )
                or adapter._attempt(
                    lambda: adapter.swApp.ActiveDoc.GetActiveSketch2(), default=None
                )
            )
            if sketch_obj is None and adapter._last_sketch_name:
                sketch_feature = adapter._attempt(
                    lambda: _sw_type_info.early_bound_doc(
                        adapter.currentModel
                    ).FeatureByName(adapter._last_sketch_name),
                    default=None,
                )
                sketch_obj = adapter._attempt(
                    lambda: sketch_feature.GetSpecificFeature2(), default=None
                )
                resolved_name = adapter._last_sketch_name

        if sketch_obj is None and sketch_feature is None:
            raise Exception("No active sketch found")

        if resolved_name is None and sketch_feature is not None:
            resolved_name = adapter._attempt(
                lambda: str(sketch_feature.Name), default=None
            )

        # Authoritative probe: ``ISketch::GetConstrainedStatus`` returns a
        # ``swConstrainedStatus_e`` value (verified live on SW 2026). The
        # speculative attribute probes below remain only as a fallback for
        # builds whose type info does not expose it.
        if sketch_obj is not None:
            sketch_obj = _sw_type_info.early_bound_or_flag(
                sketch_obj, "ISketch", "GetConstrainedStatus"
            )

            # Late-bound dispatches sometimes resolve ``GetConstrainedStatus``
            # as a property instead of a method (verified live on SW 2026:
            # ``GetActiveSketch2`` objects fetched after relations exist on
            # the sketch drift to property resolution even when freshly
            # flagged, same class as issue #29). Attribute access then
            # already performs the COM property-get and returns the int, so
            # only call when the member is callable.
            def _read_constrained_status() -> Any:
                member = getattr(sketch_obj, "GetConstrainedStatus", None)
                return member() if callable(member) else member

            raw_status = adapter._attempt(_read_constrained_status, default=None)
            numeric_status = _to_number(raw_status)
            mapped = (
                CONSTRAINED_STATUS_MAP.get(int(numeric_status))
                if numeric_status is not None
                else None
            )
            if mapped is not None:
                state, flag = mapped
                return {
                    "sketch_name": resolved_name,
                    "is_fully_defined": flag,
                    "definition_state": state,
                    "source": "sketch.GetConstrainedStatus",
                    "raw_status": int(numeric_status),
                }

        probes: list[tuple[str, Any]] = []

        for label, obj in (("sketch", sketch_obj), ("feature", sketch_feature)):
            if obj is None:
                continue
            for attr_name in (
                "GetFullyDefined",
                "IsFullyDefined",
                "FullyDefined",
                "GetFullyDefinedStatus",
                "GetSketchStatus",
                "GetStatus",
                "GetUnderDefined",
                "IsUnderDefined",
                "UnderDefined",
                "GetUnderDefinedCount",
                "UnderDefinedCount",
                "GetUnderDefinedEntitiesCount",
                "GetUnderDefinedSketchEntitiesCount",
                "GetOverDefinedCount",
                "OverDefinedCount",
                "GetFullyDefineStatus",
            ):
                value = adapter._attempt(
                    lambda o=obj, a=attr_name: adapter._get_attr_or_call(o, a),
                    default=None,
                )
                if value is None:
                    continue
                probes.append((f"{label}.{attr_name}", value))

        for source, raw in probes:
            flag = _probe_to_flag(source, raw)
            if flag is None:
                continue

            return {
                "sketch_name": resolved_name,
                "is_fully_defined": flag,
                "definition_state": _state_from_bool(flag),
                "source": source,
                "raw_status": raw,
            }

        return {
            "sketch_name": resolved_name,
            "is_fully_defined": None,
            "definition_state": "unknown",
            "source": "unavailable",
            "raw_status": None,
        }

    return cast(
        AdapterResult[str],
        adapter._handle_com_operation(
            "check_sketch_fully_defined", _get_sketch_payload
        ),
    )


# Reverse of RELATION_NAME_MAP for diagnostics: maps swConstraintType_e
# values back to the names accepted by add_sketch_constraint.
_RELATION_TYPE_NAMES: dict[int, str] = {v: k for k, v in RELATION_NAME_MAP.items()}

# swSketchRelationFilterType_e.swOverDefining
_SW_OVER_DEFINING_FILTER = 2


def _get_over_defining_relations_impl(adapter: Any) -> AdapterResult[dict[str, Any]]:
    """List over-defining relations on the active sketch via ``GetRelations(swOverDefining)``.

    Maps each relation's ``GetRelationType()`` to the ``add_sketch_constraint``
    name (or ``None`` if outside ``RELATION_NAME_MAP``). Returns
    ``{"count": int, "relations": [{"relation_type": int, "relation_name": str | None}]}``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")

    def _list_operation() -> dict[str, Any]:
        try:
            from .. import sw_type_info as _sw_type_info
        except ImportError:
            _sw_type_info = None  # type: ignore[assignment]
        if _sw_type_info is not None:
            model = _sw_type_info.early_bound_or_flag(
                adapter.currentModel, "IModelDoc2", "GetActiveSketch2"
            )
        else:
            model = adapter.currentModel

        active_sketch = adapter._attempt(
            lambda: model.GetActiveSketch2(), default=None
        ) or adapter._attempt(
            lambda: adapter.swApp.ActiveDoc.GetActiveSketch2(), default=None
        )
        if active_sketch is None:
            raise Exception(
                "No active sketch on the model — create_sketch first or "
                "open the existing sketch for edit."
            )
        if _sw_type_info is not None:
            active_sketch = _sw_type_info.early_bound_or_flag(
                active_sketch, "ISketch"
            )

        relmgr = adapter._attempt(lambda: active_sketch.RelationManager, default=None)
        if relmgr is None:
            raise Exception("Active sketch has no RelationManager")
        if _sw_type_info is not None:
            relmgr = _sw_type_info.early_bound_or_flag(
                relmgr, "ISketchRelationManager", "GetRelations"
            )

        raw = adapter._attempt(
            lambda: relmgr.GetRelations(_SW_OVER_DEFINING_FILTER), default=None
        )
        relations: list[dict[str, Any]] = []
        for relation in raw or ():
            if relation is None:  # API docs: array members may be NULL
                continue
            if _sw_type_info is not None:
                relation = _sw_type_info.early_bound_or_flag(
                    relation, "ISketchRelation", "GetRelationType"
                )
            def _relation_type(r: Any = relation) -> Any:
                member = getattr(r, "GetRelationType", None)
                return member() if callable(member) else member

            raw_type = adapter._attempt(_relation_type, default=None)
            type_int = int(raw_type) if isinstance(raw_type, (int, float)) else None
            relations.append(
                {
                    "relation_type": type_int,
                    "relation_name": (
                        _RELATION_TYPE_NAMES.get(type_int)
                        if type_int is not None
                        else None
                    ),
                }
            )

        return {"count": len(relations), "relations": relations}

    return cast(
        AdapterResult[dict[str, Any]],
        adapter._handle_com_operation("get_over_defining_relations", _list_operation),
    )

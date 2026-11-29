"""Drawing-view visible edges and silhouette geometry.

Geometry-driven annotations scan visible edges and silhouettes here without
making session-only drawings depend on geometry probes.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence

from solidworks_mcp.adapters.solidworks.drawing import (
    visible_component_entities as visible_component_entities,
)

from _com import _com_invoke, _early_bound
from _component_order import by_name
from _drawing_projection import model_points_in_view
import _telemetry


def _edge_endpoint_key(adapter: Any, edge: Any) -> tuple[float, ...] | None:
    """Return a model edge's endpoints as a sortable key, or ``None``.

    ``IEdge.GetID`` only applies to imported bodies, so model-space endpoints
    from ``GetCurveParams2`` provide a stable ordering key. ``GetCurve()`` must
    run first because SolidWorks does not retain the underlying curve. Returns
    ``None`` if unreadable so callers only fail when no edge yields a key.
    """
    edge = _early_bound(edge, "IEdge")
    if adapter._attempt(lambda e=edge: e.GetCurve(), default=None) is None:
        return None
    params = adapter._attempt(lambda e=edge: e.GetCurveParams2(), default=None)
    if not params or len(params) < 6:
        return None
    return tuple(float(value) for value in params[:6])


@_telemetry.traced("drawing.visible_entity_scan", label_param="label")
def visible_view_entities(view: Any, entity_kind: int, *, label: str) -> list[Any]:
    """Return all visible entities of ``entity_kind`` across the view's components.

    Single traced entry point for ``GetVisibleComponents``/``GetVisibleEntities2``
    scans (``swViewEntityType_e``: 1=edge, 2=vertex, 3=face, 4=silhouette).
    Scan cost varies sharply by kind (e.g., kind 4 silhouette extraction is much
    slower than kind 1 edges). Results are not cached here so display-mode or
    visibility changes cannot leave stale entity lists; recipes picking multiple
    edges should scan once with :func:`scan_view_edges` and re-scan after any
    display change.
    """
    drawing_view = _early_bound(view, "IView")
    entities: list[Any] = []
    components = drawing_view.GetVisibleComponents() or []
    # An assembly view's components come back in the seat's order (issue
    # #2686); a part view's one component has no order to fix.
    if len(components) > 1:
        components = [component for _, component in by_name(components)]
    for component in components:
        entities.extend(
            visible_component_entities(drawing_view, component, entity_kind)
        )
    # Record scan size on the span to distinguish large views from slow seats.
    span = _telemetry.trace.get_current_span()
    span.set_attribute("components", len(components))
    span.set_attribute("entities", len(entities))
    span.set_attribute("entity_kind", entity_kind)
    return entities


_VIEW_ENTITY_SILHOUETTE = 4  # swViewEntityType_SilhouetteEdge


# How far a silhouette's projected line may pass from the sheet point it is
# asked for.  Projection is exact to ~1e-9 m, and the lines this separates are
# a cylinder's two flanks, a diameter apart on the sheet.
_SILHOUETTE_POINT_TOLERANCE_M = 1e-5


def _segment_distance(
    point: Sequence[float], start: Sequence[float], end: Sequence[float]
) -> float:
    """Distance on the sheet from ``point`` to the segment ``start``-``end``."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_sq = dx * dx + dy * dy
    if length_sq == 0.0:
        return math.dist(point[:2], start[:2])
    t = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_sq
    t = min(1.0, max(0.0, t))
    return math.dist(point[:2], (start[0] + t * dx, start[1] + t * dy))


def _same_segment(first: Sequence[Any], second: Sequence[Any]) -> bool:
    """Whether two ``(entity, keys, start, end)`` lines draw the same segment."""
    a0, a1, b0, b1 = first[2], first[3], second[2], second[3]
    tol = _SILHOUETTE_POINT_TOLERANCE_M
    forward = math.dist(a0, b0) <= tol and math.dist(a1, b1) <= tol
    return forward or (math.dist(a0, b1) <= tol and math.dist(a1, b0) <= tol)


@_telemetry.traced("drawing.pick_face_silhouettes", label_param="label")
def face_silhouettes_through(
    adapter: Any,
    view: Any,
    picks: Mapping[str, tuple[Any, tuple[float, float]]],
    *,
    label: str,
) -> dict[str, Any]:
    """Resolve each pick to the silhouette of its face passing through its sheet point.

    ``picks`` maps keys to ``(face_spec, sheet_point)``, where ``face_spec`` is
    a ``_gtol_face.FaceSpec`` and ``sheet_point`` disambiguates multiple flanks
    of the same cylinder. Uses one ``GetVisibleEntities2(..., 4)`` model sweep
    instead of window-dependent ``SelectByID2`` hit-tests, deduplicating
    coincident twin silhouettes from the same face (seen on ``dt_pinion_arbor``).
    Raises unless each key resolves to one silhouette line.
    """
    from _gtol_face_read import face_geometry

    silhouettes = visible_view_entities(view, _VIEW_ENTITY_SILHOUETTE, label=label)
    matched: list[
        tuple[Any, tuple[str, ...], tuple[float, ...], tuple[float, ...]]
    ] = []
    for silhouette in silhouettes:
        face = _com_invoke(silhouette, "ISilhouetteEdge", "GetFace")
        geometry = face_geometry(face) if face is not None else None
        if geometry is None:
            continue
        keys = tuple(
            key for key, (spec, _xy) in picks.items() if spec.matches(geometry)
        )
        if not keys:
            continue
        ends = []
        for member in ("GetStartPoint", "GetEndPoint"):
            point = _com_invoke(silhouette, "ISilhouetteEdge", member)
            values = (
                _com_invoke(point, "IMathPoint", "ArrayData")
                if point is not None
                else None
            )
            ends.append(tuple(float(v) for v in (values or ())[:3]))
        if all(len(end) == 3 for end in ends):
            matched.append((silhouette, keys, ends[0], ends[1]))
    projected = model_points_in_view(
        adapter,
        view,
        [end for _silhouette, _keys, start, stop in matched for end in (start, stop)],
        label=f"{label} silhouette ends",
    )
    lines = [
        (silhouette, keys, projected[2 * index], projected[2 * index + 1])
        for index, (silhouette, keys, _start, _stop) in enumerate(matched)
    ]
    _telemetry.annotate(silhouettes=len(silhouettes), face_matched=len(matched))
    resolved: dict[str, Any] = {}
    for key, (spec, xy) in picks.items():
        own = [line for line in lines if key in line[1]]
        hits = [
            line
            for line in own
            if _segment_distance(xy, line[2], line[3]) <= _SILHOUETTE_POINT_TOLERANCE_M
        ]
        # One drawn line can come back as several silhouettes of the same face:
        # the arbor's front-land lower flank read twice, (240.55, 166)-(260.55,
        # 166) mm both times, on swmaker000004@4 (run 20260929T224917539Z).
        # Coincident twins are one line; different lines through the point are
        # ambiguous.
        distinct = [
            line
            for index, line in enumerate(hits)
            if not any(_same_segment(line, other) for other in hits[:index])
        ]
        _telemetry.annotate(**{f"{key}_hits": len(hits), f"{key}_lines": len(distinct)})
        if len(distinct) == 1:
            hits = distinct
        if len(hits) != 1:
            drawn = "; ".join(
                f"({a[0] * 1000:.3f}, {a[1] * 1000:.3f})-({b[0] * 1000:.3f}, "
                f"{b[1] * 1000:.3f}) mm"
                for _silhouette, _keys, a, b in own
            )
            raise RuntimeError(
                f"{label}: {len(hits)} silhouettes of {key}'s face {spec!r} pass "
                f"through sheet ({xy[0] * 1000:.3f}, {xy[1] * 1000:.3f}) mm; want "
                f"exactly 1 of the {len(own)} that face draws: {drawn or 'none'} "
                f"({len(silhouettes)} silhouettes in the view)"
            )
        resolved[key] = hits[0][0]
    return resolved


@dataclass(frozen=True)
class ViewEdge:
    """One visible model edge of a drawing view with pre-read geometry.

    ``line`` is ``(start_mm, end_mm)`` for a straight edge; ``circle`` is
    ``(cx, cy, cz, nx, ny, nz, r)`` with centre/radius in mm and unit axis from
    ``ICurve::CircleParams``. Both are ``None`` for other curves. ``vertices``
    holds ``(start, end)`` ``IVertex`` objects for vertex-to-vertex picks.
    """

    edge: Any
    line: tuple[tuple[float, float, float], tuple[float, float, float]] | None
    circle: tuple[float, float, float, float, float, float, float] | None
    vertices: tuple[Any, Any] | None

    @property
    def midpoint_mm(self) -> tuple[float, float, float]:
        if self.line is None:
            raise ValueError("midpoint of a non-linear edge")
        start, end = self.line
        return tuple((a + b) / 2.0 for a, b in zip(start, end))

    @property
    def length_mm(self) -> float:
        if self.line is None:
            raise ValueError("length of a non-linear edge")
        return math.dist(*self.line)


@dataclass(frozen=True)
class ViewEdges:
    """Classified visible edges of a view from a single COM sweep.

    Allows picking multiple dimensions via Python filters instead of repeating
    per-edge COM curve/vertex queries. Valid only for the display state at scan
    time; call :func:`scan_view_edges` again after changing display mode, crop,
    or section cut direction.
    """

    label: str
    edges: tuple[ViewEdge, ...]

    @property
    def lines(self) -> tuple[ViewEdge, ...]:
        return tuple(item for item in self.edges if item.line is not None)

    @property
    def circles(self) -> tuple[ViewEdge, ...]:
        return tuple(item for item in self.edges if item.circle is not None)

    def exact_line_through(
        self, point_mm: tuple[float, float, float], *, label: str
    ) -> ViewEdge:
        """Return the straight visible edge passing through ``point_mm``.

        Requires squared distance <= 1e-8 mm^2 within the segment span; raises
        with the five nearest endpoints if no visible line matches.
        """
        matches = []
        for item in self.lines:
            start, end = item.line
            vector = tuple(b - a for a, b in zip(start, end))
            length_sq = sum(value * value for value in vector)
            if length_sq == 0.0:
                continue
            t = sum((p - a) * v for p, a, v in zip(point_mm, start, vector)) / length_sq
            if not -1e-6 <= t <= 1.0 + 1e-6:
                continue
            error = sum(
                (p - a - t * v) ** 2 for p, a, v in zip(point_mm, start, vector)
            )
            matches.append((error, item))
        if not matches or min(matches, key=lambda pair: pair[0])[0] > 1e-8:
            nearest = sorted(
                (
                    (
                        min(math.dist(point_mm, start), math.dist(point_mm, end)),
                        start,
                        end,
                    )
                    for start, end in (item.line for item in self.lines)
                ),
                key=lambda row: row[0],
            )[:5]
            raise RuntimeError(
                f"{label}: no exact visible line through {point_mm} in the "
                f"{self.label!r} scan; {len(self.lines)} visible lines, "
                f"nearest by endpoint={nearest}"
            )
        return min(matches, key=lambda pair: pair[0])[1]

    def exact_vertex_at(
        self, point_mm: tuple[float, float, float], *, label: str
    ) -> Any:
        """The ``IVertex`` of a visible straight edge sitting exactly at ``point_mm``."""
        best = None
        for item in self.lines:
            for point, vertex in zip(item.line, item.vertices):
                error = sum((a - b) ** 2 for a, b in zip(point_mm, point))
                if best is None or error < best[0]:
                    best = (error, vertex)
        if best is None or best[0] > 1e-8:
            raise RuntimeError(
                f"{label}: no exact visible vertex at {point_mm} in the "
                f"{self.label!r} scan"
            )
        return best[1]

    def circle_at(
        self,
        center_mm: tuple[float, float, float],
        radius_mm: float,
        *,
        axis: tuple[float, float, float] | None = None,
        label: str,
        center_tol_mm: float = 0.02,
        radius_tol_mm: float = 0.01,
    ) -> ViewEdge:
        """The visible circular edge nearest ``center_mm``/``radius_mm``.

        ``axis`` (a unit vector, either sign) pins the circle's plane so the
        two rims of one bore (same centre in the view, opposite normals)
        cannot be confused. Fails loud past the tolerances with the nearest
        candidate's numbers, so a moved feature is a build error, never a
        dimension silently hung on the wrong rim.
        """
        best = None
        for item in self.circles:
            cx, cy, cz, nx, ny, nz, r = item.circle
            center_error = sum(abs(a - b) for a, b in zip((cx, cy, cz), center_mm))
            radius_error = abs(r - radius_mm)
            axis_error = 0.0
            if axis is not None:
                dot = nx * axis[0] + ny * axis[1] + nz * axis[2]
                axis_error = 1.0 - abs(dot)
            score = center_error + radius_error + axis_error
            if best is None or score < best[0]:
                best = (score, center_error, radius_error, axis_error, item)
        if best is None:
            raise RuntimeError(f"{label}: the {self.label!r} scan has no circular edge")
        _score, center_error, radius_error, axis_error, item = best
        if (
            center_error > center_tol_mm
            or radius_error > radius_tol_mm
            or axis_error > 1e-6
        ):
            raise RuntimeError(
                f"{label}: no visible circle at {center_mm} r={radius_mm:g} mm in "
                f"the {self.label!r} scan; nearest centre error {center_error:.4g} mm, "
                f"radius error {radius_error:.4g} mm, axis error {axis_error:.2g}"
            )
        return item


@_telemetry.traced("drawing.view_edge_scan", label_param="label")
def scan_view_edges(view: Any, *, label: str) -> ViewEdges:
    """Sweep ``view``'s visible edges once and classify each edge's geometry.

    Calls :func:`visible_view_entities` (kind 1) and pre-reads line vertices
    and circle parameters once per view, tagging the span with edge/line/circle
    counts.
    """
    items: list[ViewEdge] = []
    for raw_edge in visible_view_entities(view, 1, label=label):
        edge = _early_bound(raw_edge, "IEdge")
        curve = edge.GetCurve()
        if curve is None:
            continue
        curve = _early_bound(curve, "ICurve")
        line = circle = vertices = None
        if curve.IsLine():
            raw_vertices = (edge.GetStartVertex(), edge.GetEndVertex())
            if all(vertex is not None for vertex in raw_vertices):
                bound = tuple(
                    _early_bound(vertex, "IVertex") for vertex in raw_vertices
                )
                start, end = (
                    tuple(float(value) * 1000.0 for value in vertex.GetPoint())
                    for vertex in bound
                )
                line, vertices = (start, end), bound
        elif curve.IsCircle():
            raw = tuple(float(value) for value in curve.CircleParams)
            circle = (
                raw[0] * 1000.0,
                raw[1] * 1000.0,
                raw[2] * 1000.0,
                raw[3],
                raw[4],
                raw[5],
                raw[6] * 1000.0,
            )
        items.append(ViewEdge(edge=edge, line=line, circle=circle, vertices=vertices))
    span = _telemetry.trace.get_current_span()
    span.set_attribute("edges", len(items))
    span.set_attribute("lines", sum(1 for item in items if item.line is not None))
    span.set_attribute("circles", sum(1 for item in items if item.circle is not None))
    return ViewEdges(label=label, edges=tuple(items))

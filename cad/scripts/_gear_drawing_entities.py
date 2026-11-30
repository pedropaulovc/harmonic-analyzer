"""Topology helpers shared by the curated gear drawings.

Gear end views contain many closely spaced tooth edges.  A sheet-coordinate
pick at the bore's 12 o'clock point can therefore select a tooth silhouette
instead of the bore itself.  Resolve the circular model edge by its exact
radius and pass that entity to the drawing annotation helpers.
"""

from __future__ import annotations

import math
import time
from typing import Any

from _com import _early_bound
from _drawing_edges import visible_view_entities
import _telemetry


def _span_attrs(**attributes: float) -> None:
    """Attach aggregate scan counts to the active ``@traced`` span (no-op if none)."""
    span = _telemetry.trace.get_current_span()
    for key, value in attributes.items():
        span.set_attribute(key, value)


@_telemetry.traced("drawing.pick_circle_edge")
def visible_circle_edge(adapter: Any, view: Any, diameter_mm: float) -> Any:
    """Return the visible circular model edge matching ``diameter_mm``.

    Measured on cone_gear (481 visible edges, 121 circles): 27.7 s split across
    the ``GetVisibleEntities2`` sweep (7.5 s), ``GetCurve``/``IsCircle``/``CircleParams``
    COM reads (11.2 s), and ``_early_bound`` wrapper resolution (7.0 s).
    Pre-filtering via ``GetCurveParams2`` failed because full circles do not
    report coincident endpoints (1/121), and radius pre-filtering fails on
    off-axis holes. Breaks ties on circle centre coordinates so ``GetVisibleEntities2``
    enumeration order cannot vary across runs.
    """
    candidates: list[tuple[float, tuple[float, float, float], Any]] = []
    raw_edges = visible_view_entities(view, 1, label=f"circle dia {diameter_mm:g}")
    bind_s = 0.0
    curve_s = 0.0
    classify_s = 0.0
    params_s = 0.0
    for edge in raw_edges:
        # Time wrapper binding separately from COM calls so per-call costs stay accurate.
        bind_started = time.perf_counter()
        edge = _early_bound(edge, "IEdge")
        edge_bound = time.perf_counter()
        raw_curve = edge.GetCurve()
        got_curve = time.perf_counter()
        curve = _early_bound(raw_curve, "ICurve")
        curve_bound = time.perf_counter()
        is_circle = curve.IsCircle()
        classified = time.perf_counter()
        bind_s += (edge_bound - bind_started) + (curve_bound - got_curve)
        curve_s += got_curve - edge_bound
        classify_s += classified - curve_bound
        if not is_circle:
            continue
        # CircleParams = (centre xyz, axis xyz, radius).
        params = curve.CircleParams
        params_s += time.perf_counter() - classified
        radius_mm = float(params[6]) * 1000.0
        centre = (float(params[0]), float(params[1]), float(params[2]))
        candidates.append((radius_mm, centre, edge))

    # Record each phase separately on the span so profiling sees where time went.
    _span_attrs(edges=len(raw_edges), circles=len(candidates),
                diameter_mm=diameter_mm, curve_s=round(curve_s, 3),
                classify_s=round(classify_s, 3), params_s=round(params_s, 3),
                bind_s=round(bind_s, 3))
    target_radius = diameter_mm / 2.0
    if not candidates:
        raise RuntimeError("drawing view has no visible circular model edge")
    radius_mm, _centre, edge = min(
        candidates, key=lambda item: (abs(item[0] - target_radius), item[1])
    )
    if abs(radius_mm - target_radius) > 0.01:
        raise RuntimeError(
            f"no visible circle matches radius {target_radius:.4f} mm; "
            f"nearest is {radius_mm:.4f} mm"
        )
    return edge


@_telemetry.traced("drawing.pick_tooth_silhouette")
def visible_tooth_tip_silhouette(
    adapter: Any, view: Any, outside_diameter_mm: float
) -> Any:
    """Return the upper side-view silhouette at ``outside_diameter_mm``/2.

    Cost is dominated by ``GetVisibleEntities2(..., 4)`` (26.7 s of 35.2 s on
    crank_drive_gear; 20.6 s on spring_hook), which recomputes every time
    (21.2 s vs. 20.8 s on repeat). Breaks ties on endpoint coordinates after
    ``mean_y`` so periodic tooth tips cannot vary with enumeration order.
    """
    target_radius_m = outside_diameter_mm / 2000.0
    candidates: list[tuple[tuple[float, ...], Any]] = []
    raw_silhouettes = visible_view_entities(
        view, 4, label=f"tooth tip od {outside_diameter_mm:g}"
    )
    for raw_silhouette in raw_silhouettes:
        silhouette = _early_bound(raw_silhouette, "ISilhouetteEdge")
        start = adapter._attempt(lambda s=silhouette: s.GetStartPoint())
        end = adapter._attempt(lambda s=silhouette: s.GetEndPoint())
        if start is None or end is None:
            continue
        start_xyz = adapter._get_attr_or_call(start, "ArrayData")
        end_xyz = adapter._get_attr_or_call(end, "ArrayData")
        if not start_xyz or not end_xyz:
            continue
        start_radius = math.hypot(float(start_xyz[0]), float(start_xyz[1]))
        end_radius = math.hypot(float(end_xyz[0]), float(end_xyz[1]))
        if abs(start_radius - target_radius_m) > 0.00001:
            continue
        if abs(end_radius - target_radius_m) > 0.00001:
            continue
        mean_y = (float(start_xyz[1]) + float(end_xyz[1])) / 2.0
        # Sort by mean_y, then endpoint coordinates for deterministic tie-breaking.
        key = (mean_y,) + tuple(float(v) for v in start_xyz[:3]) + tuple(
            float(v) for v in end_xyz[:3]
        )
        candidates.append((key, silhouette))

    # Record both scanned and matched counts since COM cost scales with scanned silhouettes.
    _span_attrs(silhouettes=len(raw_silhouettes), matched=len(candidates),
                outside_diameter_mm=outside_diameter_mm)
    if not candidates:
        raise RuntimeError(
            "no visible tooth-tip silhouette matches radius "
            f"{target_radius_m * 1000.0:.4f} mm"
        )
    return max(candidates, key=lambda candidate: candidate[0])[1]

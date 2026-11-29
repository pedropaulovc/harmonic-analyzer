"""Sketch closure checks: verify whether a closed profile formed loops and merged endpoints.

Tracked as a recipe dependency (unlike ``_seat_forensics``) because builds raise
on this verdict mid-authoring (``diag_mcmaster_lib.assert_profile_closed``), so
stricter checks must invalidate cached parts. Failure capture also reads
:func:`_sketch_state` from here.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Sequence
from typing import Any

import _com
import _feature_tree
import _session
import _telemetry


# swConstrainedStatus_e, for the captured sketch's solve state.
_CONSTRAINED_STATUS = {
    1: "unknown",
    2: "under-constrained",
    3: "fully-constrained",
    4: "over-constrained",
    5: "no-solution",
    6: "invalid-solution",
    7: "autosolve-off",
}
# Two endpoints at the same place within a nanometre are the same point: far
# below any modelling tolerance in this project (dimensions are millimetres) and
# far above float noise on coordinates computed in metres.
_COINCIDENT_TOL_M = 1e-9


def _resolve_sketch(adapter: Any, sketch: Any | None) -> tuple[Any | None, str]:
    """Resolve the sketch to inspect and its feature name.

    Accepts a live dispatch, a feature name, or ``None`` (the last exited
    ``ProfileFeature``). Returns the name alongside the sketch because
    ``ISketch`` does not expose ``Name`` (it lives on ``IFeature``) and offers
    no back-reference to its feature. Returns ``""`` when resolved from a live
    dispatch or ``GetActiveSketch2``.
    """
    if sketch is not None and not isinstance(sketch, str):
        return sketch, ""
    model = adapter.currentModel
    if model is None:
        return None, ""
    name = sketch or _feature_tree.feature_name_by_type(adapter, "ProfileFeature")
    if not name:
        active = adapter._attempt(
            lambda: _com._read_member(model, "GetActiveSketch2"), default=None
        )
        return active, ""
    feature = adapter._attempt(lambda: _feature_tree._feature_by_name(adapter, str(name)), default=None)
    if feature is None:
        return None, str(name)
    resolved = adapter._attempt(
        lambda: _com._read_member(feature, "GetSpecificFeature2"), default=None
    )
    return resolved, str(name)


def _point_census(sketch: Any) -> dict[str, Any]:
    """Compare total sketch points against distinct point positions.

    A closed N-segment chain with merged endpoints has N points at N distinct
    positions; with unmerged endpoints it has 2N points in coincident pairs and
    fails to close contours. ``coincident_point_pairs > 0`` indicates unmerged
    endpoints.
    """
    points = list(sketch.GetSketchPoints2() or [])
    places: list[tuple[float, float, float]] = []
    for point in points:
        coords = tuple(_com._read_member(point, axis) for axis in ("X", "Y", "Z"))
        if all(isinstance(value, (int, float)) for value in coords):
            quantum = _COINCIDENT_TOL_M
            places.append(
                tuple(round(float(value) / quantum) * quantum for value in coords)
            )
    census: dict[str, Any] = {"point_count": len(points)}
    if places:
        census["distinct_point_positions"] = len(set(places))
        census["coincident_point_pairs"] = len(places) - len(set(places))
    return census


def _sketch_state(
    adapter: Any, sketch: Any | None, expected_points: int | None = None
) -> dict[str, Any]:
    """Collect contour, region, and point counts for a sketch.

    ``contour_count`` and ``region_count`` report whether the profile closed;
    :func:`_point_census` reports whether endpoints merged. Checking immediately
    after ``exit_sketch`` catches open profiles before a later
    ``FeatureExtrusion3`` returns ``None``.
    """
    resolved, name = _resolve_sketch(adapter, sketch)
    if resolved is None:
        return {"sketch": None}
    probes: dict[str, Callable[[], Any]] = {
        "contour_count": lambda: int(resolved.GetSketchContourCount()),
        "region_count": lambda: int(resolved.GetSketchRegionCount()),
        "segment_count": lambda: len(list(resolved.GetSketchSegments() or [])),
        "line_count": lambda: int(resolved.GetLineCount()),
        "arc_count": lambda: int(resolved.GetArcCount()),
        "automatic_solve": lambda: bool(resolved.GetAutomaticSolve()),
    }
    state: dict[str, Any] = {
        key: adapter._attempt(probe, default=None) for key, probe in probes.items()
    }
    if name:
        # Absent, not blank, when nothing resolved the sketch by name: a "name"
        # that is always "" reads in the artefact as "the seat would not tell
        # us", a claim no read was ever made to support. Same rule the point
        # census follows: a number nobody measured is omitted, not defaulted.
        state["name"] = name
    status = adapter._attempt(lambda: int(resolved.GetConstrainedStatus()), default=None)
    state["constrained_status"] = status
    state["constrained"] = _CONSTRAINED_STATUS.get(status, "unknown")
    try:
        state.update(_point_census(resolved))
    except Exception as exc:  # noqa: BLE001 - record census failure explicitly
        state["point_census_error"] = f"{type(exc).__name__}: {exc}"
    if expected_points is not None:
        # Compare against point_count, not distinct positions: coincident
        # endpoints share one position either way, so only point_count moves
        # (N when merged, 2N when unmerged). Values > 0 mean missed merges.
        state["expected_distinct_points"] = expected_points
        points = state.get("point_count")
        if isinstance(points, int):
            state["unmerged_points"] = points - expected_points
    return state



def log_profile_geometry(
    label: str, points: Sequence[Sequence[float]]
) -> dict[str, Any]:
    """Log authored profile endpoint counts and expected merges before COM.

    Records total emitted endpoints, distinct coordinates, and expected merges
    in one line per profile so passing and failing runs can be compared against
    :func:`record_sketch_closure`.
    """
    places = [
        tuple(round(float(value) / _COINCIDENT_TOL_M) * _COINCIDENT_TOL_M for value in point)
        for point in points
    ]
    distinct = len(set(places))
    intent: dict[str, Any] = {
        "profile": label,
        "authored_points": len(places),
        "distinct_places": distinct,
        "expected_merges": len(places) - distinct,
    }
    _telemetry.success(
        f"profile {label}: {len(places)} authored points over {distinct} places "
        f"({intent['expected_merges']} coincidences to merge)",
        **intent,
    )
    return intent


def record_sketch_closure(
    adapter: Any,
    label: str,
    sketch: Any | None = None,
    *,
    expected_points: int | None = None,
    expect_contours: int | None = None,
) -> dict[str, Any]:
    """Read a just-closed sketch's closure verdict once, log it, and return it.

    Returns the same dict shape used by failure capture so callers can guard on
    this verdict and pass ``contour_count``/``unmerged_points`` into
    :func:`capture_com_failure` without re-reading ``ISketch.CheckFeatureUse``.
    Never raises: an unreadable verdict logs ``unknown`` and leaves enforcement
    to the caller.
    """
    verdict = adapter._attempt(
        lambda: _sketch_state(adapter, sketch, expected_points), default=None
    )
    if not verdict:
        _telemetry.warn(f"sketch {label}: closure verdict unavailable", sketch=label)
        return {"sketch": label, "closure": "unknown"}
    contours = verdict.get("contour_count")
    unmerged = verdict.get("unmerged_points")
    # Keep "open" (measured 0 contours) distinct from "unknown" (unreadable).
    readable = isinstance(contours, int)
    closed = readable and contours > 0
    verdict = {
        **verdict,
        "sketch_label": label,
        "closure": ("closed" if closed else "open") if readable else "unknown",
    }
    summary = (
        f"sketch {label}: {contours} contour(s), "
        f"{verdict.get('segment_count')} segment(s), "
        f"{verdict.get('point_count')} point(s), {verdict.get('constrained')}"
    )
    short = {
        key: value
        for key, value in verdict.items()
        if key
        in {
            "sketch_label",
            "closure",
            "contour_count",
            "region_count",
            "segment_count",
            "point_count",
            "distinct_point_positions",
            "coincident_point_pairs",
            "unmerged_points",
            "constrained",
            "point_census_error",
        }
    }
    wanted = 1 if expect_contours is None else expect_contours
    if not readable:
        _telemetry.warn(
            f"sketch {label}: closure verdict unreadable -- a later feature "
            f"failure on this profile cannot be told from a seat-state failure",
            **short,
        )
    elif contours < wanted:
        # The earliest detectable symptom of the 2026-09-17 mechanism: the seat
        # accepted the sketch, so only this count says the loops did not close.
        _telemetry.warn(
            f"{summary} -- expected at least {wanted} closed contour(s); "
            f"a feature consuming this profile will get no usable contour",
            **short,
        )
    elif unmerged:
        _telemetry.warn(
            f"{summary} -- {unmerged} endpoint(s) did not merge", **short
        )
    else:
        _telemetry.success(summary, **short)
    with contextlib.suppress(Exception):
        _telemetry.event("sketch.closure", **_session._attributes_of(short))
    return verdict

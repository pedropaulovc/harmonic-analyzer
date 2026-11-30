r"""Settings-independent closed-profile geometry for replica recipes (no COM).

Profiles drawn with raw ``CreateLine`` / ``Create3PointArc`` calls rely on
SolidWorks sketch inference (``swSketchInference`` /
``swSketchAutomaticRelations``) to merge coincident endpoints, which varies
across unnormalized farm seats (observed 2026-09-17 on ``swmaker000005`` in
``diag_build_91247A720.py``, since deleted in #2896). Three-point arcs also
re-fit endpoints when centers are 6-decimal literals (~1e-17 mm concyclicity).

Replica recipes instead write bit-identical endpoint coordinates directly to
the sketch database under ``ISketchManager.AddToDB = True`` (as in
``_sketch.add_line_chain``), which welds coincident endpoints at creation,
and author arcs center-based (:func:`minor_arc`). No
``swConstraintType_MERGEPOINTS`` relation is added because ``AddRelation``
returns ``None`` on already-welded endpoints (which failed on three workers on
2026-09-18 for ``part:pn_vn_pen_set_screw`` and
``part:sm_vn_knife_hanger_stud``).

:func:`endpoint_merges` verifies offline (exact float equality) that every
vertex is shared by two segment ends before any COM call runs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

type Vertex = tuple[float, float]
type EndpointRef = tuple[int, str]
type Merge = tuple[EndpointRef, EndpointRef]

# The two ends every segment kind exposes, in a fixed order so the pairing and
# the relations it drives are emitted deterministically.
ENDS: tuple[str, str] = ("start", "end")


class OpenProfileError(ValueError):
    """Raised offline when profile endpoints do not pair into closed loops."""


@dataclass(frozen=True, slots=True)
class Line:
    """Straight profile segment in sketch millimeters."""

    start: Vertex
    end: Vertex


@dataclass(frozen=True, slots=True)
class Arc:
    """Circular profile segment in sketch millimeters, CCW from ``start`` to ``end``.

    Matches ``ISketchManager.CreateArc`` with direction ``1`` (build via
    :func:`minor_arc`). Center-based authoring keeps exact center/radius and
    passes shared endpoint floats for DB welding.
    """

    center: Vertex
    start: Vertex
    end: Vertex


type Segment = Line | Arc


def _ccw_sweep_deg(center: Vertex, start: Vertex, end: Vertex) -> float:
    """Counter-clockwise sweep in degrees from ``start`` to ``end``, in [0, 360)."""
    a0 = math.atan2(start[1] - center[1], start[0] - center[0])
    a1 = math.atan2(end[1] - center[1], end[0] - center[0])
    return math.degrees(a1 - a0) % 360.0


def minor_arc(center: Vertex, first: Vertex, second: Vertex) -> Arc:
    """Return the CCW minor arc (< 180 deg) about ``center`` between ``first`` and ``second``.

    Preserves exact endpoint floats so :func:`endpoint_merges` pairs them
    identically. Rejects zero-radius arcs (endpoint == center, as happened when
    inference snapped an arc endpoint 0.400 mm onto its center in 91247A720)
    and degenerate/180-deg spans offline before any COM call.
    """
    for label, point in (("start", first), ("end", second)):
        if point == center:
            raise OpenProfileError(
                f"arc about {center}: its {label} endpoint IS the centre, so the "
                "arc has zero radius -- this is the shape an inference snap to "
                "an arc centre produces"
            )
    sweep = _ccw_sweep_deg(center, first, second)
    if sweep == 0.0 or sweep == 180.0:
        raise OpenProfileError(
            f"arc about {center} between {first} and {second} sweeps {sweep} deg: "
            "a degenerate or semicircular span has no unique minor arc"
        )
    return Arc(center, first, second) if sweep < 180.0 else Arc(center, second, first)


def arc_sweep_deg(arc: Arc) -> float:
    """Counter-clockwise sweep of ``arc`` in degrees."""
    return _ccw_sweep_deg(arc.center, arc.start, arc.end)


def arc_radii_mm(arc: Arc) -> tuple[float, float]:
    """Return distances from ``arc.center`` to ``arc.start`` and ``arc.end``.

    May differ by an ULP because replica arc centers are rounded decimal
    literals; ``CreateArc`` projects the end point onto the start radius.
    """
    return (
        math.hypot(arc.start[0] - arc.center[0], arc.start[1] - arc.center[1]),
        math.hypot(arc.end[0] - arc.center[0], arc.end[1] - arc.center[1]),
    )


def endpoint_merges(segments: tuple[Segment, ...]) -> tuple[Merge, ...]:
    """Pair coincident segment endpoints by exact float equality.

    Raises ``OpenProfileError`` if any segment is zero-length or any vertex is
    not shared by exactly two segment ends.
    """
    groups: dict[Vertex, list[EndpointRef]] = {}
    for index, segment in enumerate(segments):
        ends = tuple(getattr(segment, end) for end in ENDS)
        # Reject zero-length segments explicitly; otherwise they self-pair at
        # degree 2 and pass closed_loops as a zero-area loop.
        if ends[0] == ends[1]:
            raise OpenProfileError(
                f"segment {index} starts and ends at {ends[0]}: a zero-length "
                "segment pairs with itself, so it would pass the degree-two "
                "test and be authored as a loop enclosing nothing"
            )
        for end, vertex in zip(ENDS, ends, strict=True):
            groups.setdefault(vertex, []).append((index, end))
    merges: list[Merge] = []
    for vertex, refs in groups.items():
        if len(refs) != 2:
            detail = ", ".join(f"segment {i} {end}" for i, end in refs)
            raise OpenProfileError(
                f"vertex {vertex} is shared by {len(refs)} segment ends "
                f"({detail or 'none'}), expected exactly 2: the profile is open, "
                "so no inference setting can make it extrude reliably"
            )
        merges.append((refs[0], refs[1]))
    return tuple(merges)


def closed_loops(segments: tuple[Segment, ...]) -> tuple[tuple[int, ...], ...]:
    """Group segment indices into loops connected through shared vertices.

    Call :func:`endpoint_merges` first: with every vertex of degree two, each
    group returned here is a closed loop.  The count is what the caller asserts
    (a ring profile is two loops, a plain region one).
    """
    parent = list(range(len(segments)))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    seen: dict[Vertex, int] = {}
    for index, segment in enumerate(segments):
        for end in ENDS:
            vertex = getattr(segment, end)
            other = seen.setdefault(vertex, index)
            root_a, root_b = find(index), find(other)
            if root_a != root_b:
                parent[root_b] = root_a
    loops: dict[int, list[int]] = {}
    for index in range(len(segments)):
        loops.setdefault(find(index), []).append(index)
    return tuple(tuple(group) for group in loops.values())

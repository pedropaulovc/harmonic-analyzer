"""Leader geometry read back off a drawing sheet, and a near-side diameter style.

Reads each annotation's display lines and leader segments in sheet metres so
drawings can fail builds on leader crossings or hole-centre intrusions. Opt-in
per drawing script to avoid re-keying unrelated sheets when changed.

Note: ``GetSectionLineInfo2`` returns chain points in model coordinates and
arrows in sheet coordinates, so ``section_line_segments`` maps chain points
through ``IView.ModelToViewTransform`` before crossing checks.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Collection, Mapping, Sequence

import _telemetry
from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.com_variant import double_array

Point = tuple[float, float]
Point3 = tuple[float, float, float]
Segment = tuple[Point, Point]
Box = tuple[float, float, float, float]  # (x0, y0, x1, y1), x0 <= x1, y0 <= y1

# An arrowhead or its tail nearer foreign text than this reads as part of
# that text: keep 2 mm of ink between them.
ARROW_TEXT_CLEARANCE = 0.002

_ARROWS_OUTSIDE = 1  # swDimensionArrowsSide_e.swDimArrowsOutside
_BROKEN_LEADER_HORIZONTAL = 2  # SetBrokenLeader2 style: horizontal text


def set_near_side_diameter(annotation: Any, label: str) -> None:
    """One arrow on the rim nearest the text; no line through the centre.

    The same native style ``draw_alignment_pinion`` gives its OD: diametric,
    arrow outside, no second arrow, a broken leader with horizontal text.
    """
    annotation = _sw_type_info.early_bound_or_flag(
        annotation, "IAnnotation", "GetSpecificAnnotation"
    )
    display = _sw_type_info.early_bound_or_flag(
        annotation.GetSpecificAnnotation(),
        "IDisplayDimension",
        "SetSecondArrow",
        "GetUseDocSecondArrow",
        "GetSecondArrow",
        "SetBrokenLeader2",
        "GetUseDocBrokenLeader",
        "GetBrokenLeader2",
    )
    display.Diametric = True
    display.ArrowSide = _ARROWS_OUTSIDE
    display.SetSecondArrow(False, False)
    display.SolidLeader = False
    if display.SetBrokenLeader2(False, _BROKEN_LEADER_HORIZONTAL) != 0:
        raise RuntimeError(f"{label}: failed to apply the broken horizontal leader")
    if (
        int(display.ArrowSide) != _ARROWS_OUTSIDE
        or bool(display.SolidLeader)
        or bool(display.GetUseDocBrokenLeader())
        or int(display.GetBrokenLeader2()) != _BROKEN_LEADER_HORIZONTAL
        or bool(display.GetUseDocSecondArrow())
        or bool(display.GetSecondArrow())
    ):
        raise RuntimeError(f"{label}: near-side single-arrow style did not persist")


def dimension_segments(annotation: Any) -> list[Segment]:
    """A display dimension's lines (dimension, extension, leader) in sheet metres."""
    annotation = _sw_type_info.early_bound_or_flag(
        annotation, "IAnnotation", "GetSpecificAnnotation"
    )
    display = _sw_type_info.early_bound_or_flag(
        annotation.GetSpecificAnnotation(), "IDisplayDimension", "GetDisplayData"
    )
    data = _sw_type_info.early_bound_or_flag(
        display.GetDisplayData(), "IDisplayData", "GetLineAtIndex2", "GetLineCount"
    )
    segments = []
    for index in range(int(data.GetLineCount())):
        line = tuple(float(value) for value in data.GetLineAtIndex2(index))
        if len(line) < 10:
            raise RuntimeError(f"display line {index} is incomplete: {line}")
        segments.append(((line[4], line[5]), (line[7], line[8])))
    return segments


# Per section line in GetSectionLineInfo2: layer, nSegments, then 7 values a
# segment, 2 arrows of 9, two text points and the text height.
_SECTION_LINE_HEAD = 2
_SECTION_SEGMENT = 7
_SECTION_ARROW = 9
_SECTION_TEXT = 7

# How far the reported shaft's end stands in from its chain end along the
# chain (sheet metres): 2.00 mm on every seat read so far (drawing:
# dt_crank_pinion 20260925T210727Z, drawing:mg_magnifying_wheel A-A and B-B
# in runs 20261121T071639071Z and 20261122T184921959Z).
_SECTION_ARROW_INSET = 0.002
_SECTION_ARROW_TOLERANCE = 1e-4


def parse_section_line_info(
    values: Sequence[float],
    chain_to_sheet: Callable[[Point3], Point] | None = None,
) -> list[Segment]:
    """Parse printed section-line strokes from ``IView.GetSectionLineInfo2``.

    Reads the seat's per-line layout ``[count, (layer, nSegments, nSegments x
    (lineType, start[3], end[3]), arrow1[9], arrow2[9], text1[3], text2[3],
    textHeight) x count]`` (#3346: the API help states a single leading layer,
    which misreads the second line when a view carries more than one section).

    Returns chain-line segments, printed arrow shafts, and arrowhead outlines
    (not text label points). Chain points come back in model coordinates and
    are mapped onto the sheet by ``chain_to_sheet``; arrows come back in sheet
    coordinates one shaft length behind and 2 mm in from their printed tail on
    the chain end (see :func:`_printed_arrow`).
    """
    values = [float(v) for v in values]
    if not values:
        return []
    count, index, segments = int(values[0]), 1, []
    for _ in range(count):
        n = int(values[index + 1])
        index += _SECTION_LINE_HEAD
        chain: list[Segment] = []
        for _ in range(n):
            start = (values[index + 1], values[index + 2], values[index + 3])
            end = (values[index + 4], values[index + 5], values[index + 6])
            if chain_to_sheet is None:
                stroke = ((start[0], start[1]), (end[0], end[1]))
            else:
                stroke = (chain_to_sheet(start), chain_to_sheet(end))
            chain.append(stroke)
            index += _SECTION_SEGMENT
        segments.extend(chain)
        for arrow in (1, 2):
            raw = values[index : index + _SECTION_ARROW]
            shaft = _printed_arrow((raw[0], raw[1]), (raw[3], raw[4]), chain, arrow)
            segments.append(shaft)
            segments.extend(arrowhead_outline(shaft, raw[6], raw[7]))
            index += _SECTION_ARROW
        index += _SECTION_TEXT
    if index != len(values):
        raise RuntimeError(f"section-line info has {len(values)} values, parsed {index}")
    return segments


def _printed_arrow(
    start: Point, end: Point, chain: Sequence[Segment], arrow: int
) -> Segment:
    """The section arrow as printed, tail to tip: tail ON the chain's nearer
    end, pointing along the reported ``start -> end``.

    The reported shaft is not the printed one (#3346). MHA-MG-05's A-A
    (mg-magnifying-wheel.pdf of run 20261121T201300466Z; run
    20261122T184921959Z logged the same view's array) prints its left arrow
    from the chain's end (0.042, 0.150) up to (0.042, 0.162), and the array
    reports it from (0.044, 0.138) to (0.044, 0.150): the same direction, one
    shaft length back and 2 mm in along the chain. The direction is the view's
    sight line, the reported end sits 2 mm in along the chain, and the printed
    tail is the chain's own end.

    Raises unless ``end`` sits ``_SECTION_ARROW_INSET`` in from a chain end
    along that end's stroke and the shaft stands square to it.
    """
    if not chain:
        raise RuntimeError(f"section arrow {arrow}: no chain to stand on")
    vector = (end[0] - start[0], end[1] - start[1])
    length = math.hypot(*vector)
    candidates = []
    for chain_end, other_end in (
        (chain[0][0], chain[0][1]),
        (chain[-1][1], chain[-1][0]),
    ):
        along = math.dist(chain_end, other_end)
        if along == 0.0 or length == 0.0:
            continue
        ix, iy = (other_end[0] - chain_end[0]) / along, (other_end[1] - chain_end[1]) / along
        dx, dy = end[0] - chain_end[0], end[1] - chain_end[1]
        inward = dx * ix + dy * iy
        candidates.append(
            (
                abs(inward - _SECTION_ARROW_INSET),
                abs(dx * iy - dy * ix),
                abs(vector[0] * ix + vector[1] * iy) / length,
                chain_end,
            )
        )
    if not candidates:
        raise RuntimeError(f"section arrow {arrow}: zero-length shaft or chain")
    inset_error, off_line, slant, tail = min(candidates, key=lambda item: item[0])
    if (
        inset_error > _SECTION_ARROW_TOLERANCE
        or off_line > _SECTION_ARROW_TOLERANCE
        or slant > 1e-3
    ):
        raise RuntimeError(
            f"section arrow {arrow}: reported {start} -> {end} is not "
            f"{_SECTION_ARROW_INSET * 1000:.1f} mm in from a chain end and square to "
            f"the chain {list(chain)} (inset error {inset_error:.6f}, off line "
            f"{off_line:.6f}, slant {slant:.6f})"
        )
    tip = (tail[0] + vector[0], tail[1] + vector[1])
    _telemetry.info(f"section arrow {arrow}: printed {tail} -> {tip}")
    return (tail, tip)


def arrowhead_outline(shaft: Segment, width: float, height: float) -> list[Segment]:
    """The outline of an arrowhead whose tip is the shaft's end.

    The API names the head's two sizes but not which one runs along the
    shaft, so both readings are returned (a head ``width`` long and
    ``height`` across, and ``height`` long and ``width`` across), and a
    crossing with either counts.  Each reading is three strokes: the two
    wings from the tip back to the base corners, and the base across the
    shaft between them.
    """
    (x0, y0), (x1, y1) = shaft
    length = math.dist((x0, y0), (x1, y1))
    if length == 0.0:
        return []
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    wings = []
    for along, across in ((width, height), (height, width)):
        bx, by = x1 - ux * along, y1 - uy * along
        half = across / 2.0
        left = (bx - uy * half, by + ux * half)
        right = (bx + uy * half, by - ux * half)
        wings.extend((((x1, y1), left), ((x1, y1), right), (left, right)))
    return wings


def section_line_segments(adapter: Any, view: Any) -> list[Segment]:
    """Return the cutting-plane strokes carried by ``view`` in sheet metres.

    Maps model-space chain points through ``IView.ModelToViewTransform`` (via
    SolidWorks' matrix multiplication); arrows are already in sheet coordinates.
    Raises on broken views because ``ModelToViewTransform`` ignores break gaps,
    and raises in ``parse_section_line_info`` if arrow tails miss the mapped
    chain.
    """
    view = _sw_type_info.early_bound_or_flag(
        view, "IView", "GetSectionLineInfo2", "ModelToViewTransform", "IsBroken", "GetName2"
    )
    name = str(view.GetName2())
    if view.IsBroken():
        raise RuntimeError(
            f"section line on broken view {name!r}: its model-to-view transform "
            "does not carry the break gap"
        )
    utility = _sw_type_info.early_bound_or_flag(
        adapter.swApp.GetMathUtility(), "IMathUtility", "CreatePoint"
    )
    transform = _sw_type_info.early_bound_or_flag(
        view.ModelToViewTransform, "IMathTransform", "ArrayData"
    )
    _telemetry.info(
        f"section view {name!r} model-to-view transform {list(transform.ArrayData)}"
    )

    def to_sheet(point: Point3) -> Point:
        # A bare list marshals as VT_ARRAY | VT_VARIANT, which CreatePoint
        # silently reads as the origin (seat, drawing:crank_pinion leaf
        # 20260925T215656Z: both chain ends landed on the view's translation).
        model = utility.CreatePoint(double_array(list(point)))
        if model is None:
            raise RuntimeError(f"section line: could not create model point {point}")
        model = _sw_type_info.early_bound_or_flag(
            model, "IMathPoint", "MultiplyTransform", "ArrayData"
        )
        created = tuple(float(v) for v in tuple(model.ArrayData)[:3])
        if not all(math.isclose(a, b, abs_tol=1e-12) for a, b in zip(created, point)):
            raise RuntimeError(
                f"section line: CreatePoint({point}) made {created}; the array did not marshal"
            )
        mapped = model.MultiplyTransform(transform)
        if mapped is None:
            raise RuntimeError(f"section line: could not map model point {point}")
        mapped = _sw_type_info.early_bound_or_flag(mapped, "IMathPoint", "ArrayData")
        x, y = (float(v) for v in tuple(mapped.ArrayData)[:2])
        _telemetry.debug(f"section chain point {point} -> sheet ({x:.6f}, {y:.6f})")
        return (x, y)

    raw = tuple(view.GetSectionLineInfo2() or ())
    _telemetry.info(f"section view {name!r} GetSectionLineInfo2 {list(raw)}")
    return parse_section_line_info(raw, to_sheet)


def dimension_text_points(annotation: Any) -> list[Point]:
    """A display dimension's text positions in sheet metres (same space as its lines)."""
    annotation = _sw_type_info.early_bound_or_flag(
        annotation, "IAnnotation", "GetSpecificAnnotation"
    )
    display = _sw_type_info.early_bound_or_flag(
        annotation.GetSpecificAnnotation(), "IDisplayDimension", "GetDisplayData"
    )
    data = _sw_type_info.early_bound_or_flag(
        display.GetDisplayData(), "IDisplayData", "GetTextPositionAtIndex", "GetTextCount"
    )
    return [
        tuple(float(v) for v in tuple(data.GetTextPositionAtIndex(index))[:2])
        for index in range(int(data.GetTextCount()))
    ]


def points_inside(points: Sequence[Point], box: tuple[float, float, float, float]) -> list[Point]:
    """Return points inside the open ``box`` = (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    return [p for p in points if x0 < p[0] < x1 and y0 < p[1] < y1]


def leader_segments(annotation: Any) -> list[Segment]:
    """An annotation's leader polylines (straight or bent) in sheet metres."""
    annotation = _sw_type_info.early_bound_or_flag(
        annotation, "IAnnotation", "GetLeaderCount", "GetLeaderPointsAtIndex"
    )
    segments = []
    for index in range(int(annotation.GetLeaderCount())):
        flat = tuple(float(value) for value in (annotation.GetLeaderPointsAtIndex(index) or ()))
        points = [(flat[i], flat[i + 1]) for i in range(0, len(flat) - 2, 3)]
        segments.extend(zip(points, points[1:]))
    return segments


def _orientation(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


# Two lines closer than this, and sharing more than this of their length,
# read as one stroke on a printed sheet (sheet metres: 0.1 mm).
COLLINEAR_TOLERANCE = 1e-4


def _collinear_overlap(first: Segment, second: Segment, tolerance: float) -> bool:
    """True when ``second`` lies along ``first`` for more than ``tolerance``."""
    (a, b), (c, d) = first, second
    length = math.dist(a, b)
    if length <= tolerance:
        return False
    if max(distance_to_line(first, c), distance_to_line(first, d)) > tolerance:
        return False
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    tc = (c[0] - a[0]) * ux + (c[1] - a[1]) * uy
    td = (d[0] - a[0]) * ux + (d[1] - a[1]) * uy
    return min(length, max(tc, td)) - max(0.0, min(tc, td)) > tolerance


def _ends_on_interior(segment: Segment, other: Segment, tolerance: float) -> bool:
    """True when an end of ``segment`` lands on ``other`` away from its ends."""
    for end in segment:
        if min(math.dist(end, other[0]), math.dist(end, other[1])) <= tolerance:
            continue
        if distance_to_point(other, end) <= tolerance:
            return True
    return False


def segments_cross(
    first: Segment,
    second: Segment,
    tolerance: float = COLLINEAR_TOLERANCE,
    *,
    touching: str = "crossing",
) -> bool:
    """True when the segments intersect, meet in a T or one lies along the other.

    Only a shared endpoint (within ``tolerance``) is exempt.  A stroke that
    ends on another's interior (a T-junction) is a crossing unless the
    caller declares the pair ``touching="allowed"`` (a leader tip landed on
    its own feature line); a proper crossing and a collinear overlap longer
    than ``tolerance`` always count, since the strokes print as one.
    """
    if touching not in ("crossing", "allowed"):
        raise ValueError(f"touching must be 'crossing' or 'allowed', not {touching!r}")
    (a, b), (c, d) = first, second
    d1, d2 = _orientation(c, d, a), _orientation(c, d, b)
    d3, d4 = _orientation(a, b, c), _orientation(a, b, d)
    if d1 * d2 < 0.0 and d3 * d4 < 0.0:
        return True
    if _collinear_overlap(first, second, tolerance) or _collinear_overlap(
        second, first, tolerance
    ):
        return True
    if touching == "allowed":
        return False
    return _ends_on_interior(first, second, tolerance) or _ends_on_interior(
        second, first, tolerance
    )


def distance_to_line(segment: Segment, point: Point) -> float:
    """Distance from ``point`` to the infinite line through the segment."""
    (x0, y0), (x1, y1) = segment
    length = math.dist((x0, y0), (x1, y1))
    if length == 0.0:
        return math.dist((x0, y0), point)
    return abs((x1 - x0) * (y0 - point[1]) - (x0 - point[0]) * (y1 - y0)) / length


def distance_to_point(segment: Segment, point: Point) -> float:
    """Shortest distance from ``point`` to the segment."""
    (x0, y0), (x1, y1) = segment
    dx, dy = x1 - x0, y1 - y0
    length_sq = dx * dx + dy * dy
    if length_sq == 0.0:
        return math.dist((x0, y0), point)
    t = max(0.0, min(1.0, ((point[0] - x0) * dx + (point[1] - y0) * dy) / length_sq))
    return math.dist((x0 + t * dx, y0 + t * dy), point)


def distance_to_box(segment: Segment, box: Box) -> float:
    """Shortest distance from the segment to an axis-aligned box.

    0 when it touches or enters the box, or runs along an edge within
    ``COLLINEAR_TOLERANCE`` (``segments_cross``).
    """
    x0, y0, x1, y1 = box
    if any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in segment):
        return 0.0
    corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    edges = tuple(zip(corners, corners[1:] + corners[:1]))
    if any(segments_cross(segment, edge) for edge in edges):
        return 0.0
    return min(
        *(distance_to_point(segment, corner) for corner in corners),
        *(distance_to_point(edge, end) for edge in edges for end in segment),
    )


def leader_crossings(
    groups: Mapping[str, Sequence[Segment]],
    touching: Collection[frozenset[str]] = (),
) -> list[tuple[str, str]]:
    """Every pair of named annotations whose ink crosses.

    ``touching`` lists the pairs (as frozensets of two names) declared to meet
    in a T (one's tip landed on the other's line); they still may not cross.
    """
    names = list(groups)
    crossings = []
    for i, first in enumerate(names):
        for second in names[i + 1 :]:
            mode = "allowed" if frozenset((first, second)) in touching else "crossing"
            if any(
                segments_cross(a, b, touching=mode)
                for a in groups[first]
                for b in groups[second]
            ):
                crossings.append((first, second))
    return crossings


def landing_distance(segments: Sequence[Segment], centre: Point) -> float:
    """Return the distance from ``centre`` to the nearest segment endpoint."""
    return min(math.dist(end, centre) for segment in segments for end in segment)


def arrows_near_text(
    arrows: Mapping[str, Sequence[Segment]],
    texts: Mapping[str, Box],
    *,
    clearance: float = ARROW_TEXT_CLEARANCE,
    half_width: float = 0.0,
) -> list[tuple[str, str, float]]:
    """Every (owner, text, gap) where an owner's arrowhead stands nearer than
    ``clearance`` to another annotation's text box.

    ``arrows`` gives each annotation's arrowheads (and any outside arrow's
    tail) as segments along their axis; ``half_width`` is half an arrowhead's
    breadth, taken off the axis distance.  A text keyed like the owner is its
    own and is skipped.  The gap is the nearest arrow's, floored at 0.
    """
    near = []
    for owner, segments in arrows.items():
        if not segments:
            continue
        for name, box in texts.items():
            if name == owner:
                continue
            nearest = min(distance_to_box(segment, box) for segment in segments)
            gap = nearest - half_width
            if gap < clearance:
                near.append((owner, name, max(gap, 0.0)))
    return near


def assert_leaders_clear(
    groups: Mapping[str, Sequence[Segment]],
    *,
    centre: Point,
    keep_out: Mapping[str, float],
    lands_within: Mapping[str, tuple[float, float]],
    label: str,
    touching: Collection[frozenset[str]] = (),
) -> None:
    """Fail unless every named annotation lands at its feature and none cross.

    ``lands_within[name] = (low, high)``: the annotation's nearest segment end
    lies that far from ``centre`` (its rim, or the centre itself). Every
    annotation must have a band, which proves the segments are sheet metres
    before the crossing and keep-out checks can pass. ``keep_out[name]``: no
    segment of it comes closer to ``centre`` than that. ``touching``: pairs
    declared to meet in a T (``leader_crossings``); every other T is a
    crossing.
    """
    missing = sorted(set(groups) - set(lands_within))
    if missing:
        raise ValueError(f"{label}: no landing band for {missing}")
    empty = [name for name, segments in groups.items() if not segments]
    landings = {
        name: landing_distance(segments, centre)
        for name, segments in groups.items()
        if segments
    }
    astray = {
        name: distance
        for name, distance in landings.items()
        if not lands_within[name][0] <= distance <= lands_within[name][1]
    }
    crossings = leader_crossings(groups, touching)
    intrusions = {
        name: min(distance_to_point(segment, centre) for segment in groups[name])
        for name, radius in keep_out.items()
        if groups[name] and min(distance_to_point(s, centre) for s in groups[name]) < radius
    }
    summary = {
        name: f"{len(segments)} seg, lands {landings.get(name, float('nan')) * 1000:.2f} mm"
        for name, segments in groups.items()
    }
    _telemetry.event(
        "drawing.leaders_clear",
        label=label,
        segments=str(summary),
        crossings=str(crossings),
        intrusions=str(intrusions),
        astray=str(astray),
    )
    if empty or astray or crossings or intrusions:
        raise RuntimeError(
            f"{label}: leaders not clear -- no ink read for {empty}, landing off its "
            f"feature {astray}, crossings {crossings}, inside the keep-out of {centre}: "
            f"{intrusions}; segments {dict(groups)}"
        )
    _telemetry.info(f"{label}: leaders clear {summary}")

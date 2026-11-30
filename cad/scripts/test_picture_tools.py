"""Setup pictures draw their tools in the tool's shape and the tool's colour.

Owner (Pedro) feedback 2026-11-29 on the ch_fulcrum_keeper traveler's
pictures, applied to every plan's (cad/process/README.md, "Setup pictures"):
the 1/2 in end mill was a plain yellow rectangle, not to scale, with no break
line and no round-end cue; the 1/16 drill was a plain rectangle without its
point; the Setup 7 T-handle tap wrench (and the tap) were drawn grey, though
colour follows what moves and the wrench turns with the tap.

What a parse of the SVG and its plan can check, over every
``cad/process/*/diagrams/*.svg`` (a picture "names" a tool when its text
does, or when its plan's setup or operation that shows it uses the tool):

* A picture that names an end mill (and no tap wrench, whose hub is a small
  rectangle) draws no ``cutter`` as a plain ``rect`` of the old stand-in's
  proportions (at least 20 px wide and at least 0.6 as tall as wide): a
  round tool seen from the side is a ``path`` ending in an elliptical arc
  (the near half of its end face) and seen from above a ``circle``. Wrench
  bars (flat), collets (wider than tall, mg_magnifying_bracket's neck) and
  saw blades pass.
* A picture that names a drill (and no saw, blade, file or wrench, whose
  bars and blades are long thin rectangles) draws no ``cutter`` as a long
  thin plain ``rect`` (under 20 px across, at least 3 times as long): a drill
  keeps its point.
* A label naming a tap wrench, a T-handle, a tap guide, a die stock or a drill
  chuck points at a ``cutter``: the element its leader's dot lands on, or,
  with no leader, the shape within 30 px of the label's start.

Not checked, left to the review of the rendered page: a label tied to no
shape (no leader and nothing that near, or a dot in empty space); a reamer or
tap drawn as a plain rectangle (a lathe's 3-jaw is drawn as tool-coloured
rectangles beside them, which a parse cannot tell from a stand-in); the
tool's scale, its station and its stick-out, which no parse can read.
"""

from __future__ import annotations

import functools
import math
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

PROCESS = Path(__file__).resolve().parents[1] / "process"
NS = "{http://www.w3.org/2000/svg}"
SHAPES = {"rect", "circle", "ellipse", "path", "polygon", "polyline"}
# Drawn marks, not things: never what a label names.
MARKS = {
    "paper",
    "leader",
    "leader-dot",
    "centre-line",
    "datum",
    "dims",
    "hidden",
    "active-face",
    "arrow",
    "axis",
    "part-removed",
    "part-arriving",
    "holes",
    "part-threads",
    "bond",
}
NUMBER = re.compile(r"-?\d*\.?\d+(?:[eE]-?\d+)?")
END_MILL = re.compile(r"\bend mill", re.I)
DRILL = re.compile(r"\bdrill(?:s|ed|ing)?\b", re.I)
LONG_THIN_TOOLS = re.compile(r"\b(?:saw|blade|file|wrench|T-handle)", re.I)
WRENCH = re.compile(r"\b(?:wrench|T-handle)", re.I)
HELD_TOOL = re.compile(
    r"\b(?:tap wrench|T-handle|wrench|tap guide|die stock|drill chuck)\b", re.I
)
CHAR_PX = 7.0  # 13 px sans-serif, an average glyph's advance
LEADER_GAP_PX = 8.0  # a leader's free end this near its label
DOT_HIT_PX = 5.0  # a leader's dot this near the shape it marks
NEAR_PX = 30.0  # an unleadered label this near the shape it names


def pictures() -> list[Path]:
    return sorted(PROCESS.glob("*/diagrams/*.svg"))


@functools.cache
def plan_tools() -> dict[Path, str]:
    """Each picture a plan shows: the names of the plan tools its setup (the
    operations up to the first with its own picture) or its operation uses."""
    shown: dict[Path, list[str]] = {}
    for plan_path in sorted(PROCESS.glob("*/plan.toml")):
        plan = tomllib.loads(plan_path.read_text(encoding="utf-8"))
        names = {t.get("id"): t.get("name", "") for t in plan.get("tools", [])}
        for setup in plan.get("setups", []):
            current: list[str] | None = None
            for owner in [setup, *setup.get("operations", [])]:
                diagram = owner.get("diagram")
                file = diagram.get("file") if isinstance(diagram, dict) else diagram
                if isinstance(file, str):
                    current = shown.setdefault((plan_path.parent / file).resolve(), [])
                tool = owner.get("tool") if owner is not setup else None
                if current is not None and isinstance(tool, str):
                    current.append(names.get(tool, tool))
    return {path: " ".join(tools) for path, tools in shown.items()}


def _tag(element: ET.Element) -> str:
    return element.tag.removeprefix(NS)


def _classes(element: ET.Element) -> set[str]:
    return set((element.get("class") or "").split())


def _text(element: ET.Element) -> str:
    return "".join(element.itertext())


def _labels(root: ET.Element) -> str:
    return " ".join(_text(t) for t in root.iter(NS + "text"))


def _cutter_rects(root: ET.Element) -> list[tuple[float, float]]:
    return [
        (float(e.get("width", 0)), float(e.get("height", 0)))
        for e in root.iter(NS + "rect")
        if "cutter" in _classes(e)
    ]


# Containers whose shapes are never drawn where they sit.
NOT_DRAWN = {"defs", "clipPath", "mask", "pattern", "marker", "symbol"}
# Numbers each path command takes per segment.
_ARITY = {"M": 2, "L": 2, "T": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "A": 7}


def _drawn(element: ET.Element) -> list[ET.Element]:
    """The shapes drawn under ``element``, in painter's order, skipping the
    subtrees of defs, clip paths, masks, patterns, markers and symbols."""
    found = []
    for child in element:
        if _tag(child) in NOT_DRAWN:
            continue
        if _tag(child) in SHAPES:
            found.append(child)
        found += _drawn(child)
    return found


def _path_points(d: str) -> list[tuple[float, float]]:
    """Every end and control point of a path, relative commands resolved."""
    points: list[tuple[float, float]] = []
    x = y = start_x = start_y = 0.0
    for command, args in re.findall(
        r"([MLHVCSQTAZmlhvcsqtaz])([^MLHVCSQTAZmlhvcsqtaz]*)", d
    ):
        upper = command.upper()
        if upper == "Z":
            x, y = start_x, start_y
            continue
        numbers = [float(n) for n in NUMBER.findall(args)]
        size = _ARITY[upper]
        for i in range(0, len(numbers) - size + 1, size):
            seg = numbers[i : i + size]
            dx, dy = (x, y) if command.islower() else (0.0, 0.0)
            if upper == "H":
                x = seg[0] + dx
            elif upper == "V":
                y = seg[0] + dy
            elif upper == "A":
                x, y = seg[5] + dx, seg[6] + dy
            else:
                pairs = [(seg[j] + dx, seg[j + 1] + dy) for j in range(0, size, 2)]
                points += pairs[:-1]
                x, y = pairs[-1]
            points.append((x, y))
            if upper == "M" and i == 0:
                start_x, start_y = x, y
    return points


def _bbox(element: ET.Element) -> tuple[float, float, float, float] | None:
    """The shape's box, or None when it has no points."""
    tag = _tag(element)

    def get(key: str) -> float:
        return float(element.get(key, 0))

    if tag == "rect":
        return get("x"), get("y"), get("x") + get("width"), get("y") + get("height")
    if tag == "circle":
        r = get("r")
        return get("cx") - r, get("cy") - r, get("cx") + r, get("cy") + r
    if tag == "ellipse":
        rx, ry = get("rx"), get("ry")
        return get("cx") - rx, get("cy") - ry, get("cx") + rx, get("cy") + ry
    if tag in ("polygon", "polyline"):
        numbers = [float(n) for n in NUMBER.findall(element.get("points", ""))]
        points = list(zip(numbers[0::2], numbers[1::2]))
    else:
        points = _path_points(element.get("d", ""))
    if not points:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _distance(
    box: tuple[float, float, float, float], point: tuple[float, float]
) -> float:
    dx = max(box[0] - point[0], 0.0, point[0] - box[2])
    dy = max(box[1] - point[1], 0.0, point[1] - box[3])
    return math.hypot(dx, dy)


def _text_box(text: ET.Element) -> tuple[float, float, float, float]:
    width = len(_text(text)) * CHAR_PX
    x, y = float(text.get("x", 0)), float(text.get("y", 0))
    anchor = text.get("text-anchor", "start")
    left = x - width if anchor == "end" else x - width / 2 if anchor == "middle" else x
    return left, y - 13, left + width, y + 3


def end_mill_stand_ins(root: ET.Element, tools: str = "") -> list[str]:
    """Plain-rectangle cutters of the old end-mill stand-in's proportions in a
    picture that names an end mill."""
    labels = _labels(root)
    if not END_MILL.search(f"{labels} {tools}") or WRENCH.search(labels):
        return []
    return [
        f"a plain {w:g} x {h:g} rect cutter: draw the end mill as a path with "
        "its round-end arc (a circle from above)"
        for w, h in _cutter_rects(root)
        if w >= 20 and h >= 0.6 * w
    ]


def pointless_drills(root: ET.Element, tools: str = "") -> list[str]:
    """Long thin plain-rectangle cutters in a picture that names a drill and no
    tool drawn as a long thin rectangle."""
    named = f"{_labels(root)} {tools}"
    if not DRILL.search(named) or LONG_THIN_TOOLS.search(named):
        return []
    return [
        f"a plain {w:g} x {h:g} rect cutter: a drill keeps its point"
        for w, h in _cutter_rects(root)
        if min(w, h) < 20 and max(w, h) >= 3 * min(w, h)
    ]


def grey_tools(root: ET.Element, tools: str = "") -> list[str]:
    """Labels naming a held tool whose shape is not in the tool's class."""
    boxes = [
        (e, box)
        for e in _drawn(root)
        if not (_classes(e) & MARKS) and (box := _bbox(e)) is not None
    ]
    leaders = [e for e in root.iter(NS + "line") if "leader" in _classes(e)]
    found = []
    for text in root.iter(NS + "text"):
        label = _text(text)
        if "title" in _classes(text) or not HELD_TOOL.search(label):
            continue
        if re.search(r"not drawn|off the picture", label):
            continue
        box = _text_box(text)
        target = None
        for line in leaders:
            ends = [
                (float(line.get("x1", 0)), float(line.get("y1", 0))),
                (float(line.get("x2", 0)), float(line.get("y2", 0))),
            ]
            if _distance(box, ends[0]) <= LEADER_GAP_PX:
                dot, hit = ends[1], DOT_HIT_PX
                break
            if _distance(box, ends[1]) <= LEADER_GAP_PX:
                dot, hit = ends[0], DOT_HIT_PX
                break
        else:
            start = box[2] if text.get("text-anchor") == "end" else box[0]
            dot, hit = (start, (box[1] + box[3]) / 2), NEAR_PX
        near = [(e, box) for e, box in boxes if _distance(box, dot) <= hit]
        if near:
            # The nearest shape; of equals, the one drawn last (on top).
            target = min(reversed(near), key=lambda pair: _distance(pair[1], dot))[0]
        if target is not None and "cutter" not in _classes(target):
            found.append(
                f"{label!r} names a {_tag(target)} of class "
                f"{target.get('class')!r}: a tool is drawn as 'cutter'"
            )
    return found


CHECKS = (end_mill_stand_ins, pointless_drills, grey_tools)


def _failures(check) -> list[str]:
    tools = plan_tools()
    return [
        f"{path.relative_to(PROCESS).as_posix()}: {message}"
        for path in pictures()
        for message in check(ET.parse(path).getroot(), tools.get(path.resolve(), ""))
    ]


def test_pictures_found() -> None:
    assert len(pictures()) > 100


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_every_picture(check) -> None:
    assert _failures(check) == []


# The keeper's pictures before the 2026-11-29 fix, cut to their tool elements
# and the labels naming them: each check must refuse them.
OLD_WEST = """<svg xmlns="http://www.w3.org/2000/svg">
  <rect class="part-kept" x="190" y="80.6" width="95.25" height="88.9"/>
  <rect class="cutter" x="205.88" y="16.25" width="63.5" height="48"/>
  <text class="label" x="197.62" y="40.25" text-anchor="end">1/2 in end mill</text>
</svg>"""
OLD_APEX = """<svg xmlns="http://www.w3.org/2000/svg">
  <text class="title" x="20" y="20">Setup 7: spot and drill 1/16 through the crown into the bore</text>
  <polygon class="part-kept" points="330,380 214.43,380 214.43,339.6 273.1,339.6 273.1,154.7 330,154.7"/>
  <rect class="cutter" x="296.25" y="94.7" width="10.6" height="55"/>
</svg>"""
OLD_APEX_TAP = """<svg xmlns="http://www.w3.org/2000/svg">
  <polygon class="part-kept" points="330,380 214.43,380 214.43,339.6 273.1,339.6 273.1,154.7 330,154.7"/>
  <rect class="part-rest" x="261.55" y="114.64" width="80" height="10"/>
  <text class="label" x="347.55" y="124.64">T-handle wrench</text>
  <rect class="part-rest" x="298.55" y="124.64" width="5" height="30"/>
  <polygon class="cutter" points="289.55,44.64 313.55,44.64 301.55,110.64"/>
  <text class="label" x="321.55" y="74.64">tap guide in the spindle, spindle OFF</text>
</svg>"""


@pytest.mark.parametrize(
    ("check", "svg"),
    [
        (end_mill_stand_ins, OLD_WEST),
        (pointless_drills, OLD_APEX),
        (grey_tools, OLD_APEX_TAP),
    ],
    ids=["end mill rect", "pointless drill", "grey wrench"],
)
def test_checks_refuse_the_old_keeper_pictures(check, svg) -> None:
    assert check(ET.fromstring(svg))

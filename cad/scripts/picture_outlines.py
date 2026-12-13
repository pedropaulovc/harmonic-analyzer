"""Drawn outlines crossing a setup picture's text (Rule T13: no colliding labels).

``picture_clip`` checks a picture's text against its other text, its edge and
its leaders. It does not look at the rest of the drawing, so a label laid across
the table's edge, a clamp, a part outline, a centre line or a hidden line passes
it: MHA-FR-01's traveler review r25 and MHA-FR-02's r28 gated on exactly that.
This module checks those: every text box, measured as ``picture_clip``
measures it, against every stroked edge of a ``<line>``, ``<polyline>``,
``<polygon>``, ``<path>``, ``<rect>``, ``<circle>`` or ``<ellipse>``.

prechips draws some classes with no stroke (:data:`UNSTROKED`: a fill or a
hatch only); those, and an element whose own ``stroke`` is ``none``, have no
edge to cross. A leader crossing text is ``picture_clip``'s ``LEADER``
finding, so leaders are left to it.

usage: uv run --frozen python cad/scripts/picture_outlines.py <picture.svg>...
"""

from __future__ import annotations

import functools
import math
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import _process_plans
import picture_clip
from picture_clip import Finding

# Classes prechips renders with stroke="none" (fill or hatch only).
UNSTROKED = frozenset({"paper", "bond", "coating", "leader-dot", "part-removed"})
# Chords of a circle or an ellipse.
_ROUND_STEPS = 48
# Text classes prechips prints bold (the datum's label).
BOLD = frozenset({"datum-label"})


def _polylines(tag: str, element: ET.Element) -> list[list[tuple[float, float]]]:
    """An element's stroked edges as polylines, in its own coordinates."""
    if tag in {"line", "polyline", "polygon", "path"}:
        return picture_clip._leader_polylines(tag, element)
    if tag == "rect":
        x, y, w, h = (float(element.get(k, 0)) for k in ("x", "y", "width", "height"))
        return [[(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]]
    if tag in {"circle", "ellipse"}:
        cx, cy = float(element.get("cx", 0)), float(element.get("cy", 0))
        rx = float(element.get("r") or element.get("rx", 0))
        ry = float(element.get("r") or element.get("ry", 0))
        return [
            [
                (cx + rx * math.cos(2 * math.pi * k / _ROUND_STEPS), cy + ry * math.sin(2 * math.pi * k / _ROUND_STEPS))
                for k in range(_ROUND_STEPS + 1)
            ]
        ]
    return []


def outline_segments(root: ET.Element) -> list[tuple[float, float, float, float, str]]:
    """Every stroked edge of the picture but its leaders and text, in the
    root's coordinates: ``(x1, y1, x2, y2, "tag.class")``."""
    segments: list[tuple[float, float, float, float, str]] = []

    def visit(element: ET.Element, m, top: bool, skip: bool) -> None:
        tag = element.tag.removeprefix(picture_clip._SVG)
        if tag in picture_clip._SKIPPED or tag == "text":
            return
        if tag == "svg" and not top:
            m = picture_clip._multiply(m, picture_clip._nested(element))
        m = picture_clip._multiply(m, picture_clip._transform(element.get("transform", "")))
        classes = (element.get("class") or "").split()
        skip = skip or "leader" in classes
        if not skip and not UNSTROKED.intersection(classes) and element.get("stroke") != "none":
            for points in _polylines(tag, element):
                placed = [picture_clip._apply(m, x, y) for x, y in points]
                segments.extend(
                    (*p, *q, f"{tag}.{'.'.join(classes)}") for p, q in zip(placed, placed[1:], strict=False) if p != q
                )
        for child in element:
            visit(child, m, False, skip)

    visit(root, picture_clip._IDENTITY, True, False)
    return segments


def svg_findings(svg: str, picture: str) -> list[Finding]:
    """One ``OUTLINE`` finding per text box an outline crosses, naming the
    first edge that does."""
    root = ET.fromstring(svg)
    # A source picture names a class; prechips prints these classes bold.
    for element in root.iter(f"{picture_clip._SVG}text"):
        if BOLD.intersection((element.get("class") or "").split()) and element.get("font-weight") is None:
            element.set("font-weight", "bold")
    boxes, _leaders = picture_clip._walk(root)
    segments = outline_segments(root)
    found = []
    for box in boxes:
        crossing = next((s for s in segments if picture_clip._crosses(*s[:4], box)), None)
        if crossing is not None:
            x1, y1, x2, y2, what = crossing
            found.append(Finding("OUTLINE", picture, box[4], f"{what} ({x1:.0f},{y1:.0f})->({x2:.0f},{y2:.0f})"))
    return found


@functools.cache
def _plan_ref_numbers(plan_file: Path) -> dict[str, dict[str, int]]:
    return _process_plans.ref_numbers(tomllib.loads(plan_file.read_text(encoding="utf-8")), plan_file)


def bound_svg_text(path: Path) -> str:
    """Read ``path`` and resolve any ``{{setup.*}}`` / ``{{op.*}}`` tokens from
    its sibling ``../plan.toml`` so text boxes measure printed label widths."""
    svg_text = path.read_text(encoding="utf-8")
    if "{{setup." not in svg_text and "{{op." not in svg_text:
        return svg_text
    plan_file = path.resolve().parent.parent / "plan.toml"
    if not plan_file.is_file():
        return svg_text
    return _process_plans.bind_ref_tokens(svg_text, _plan_ref_numbers(plan_file))


def findings(path: Path) -> list[Finding]:
    resolved = Path(path)
    return svg_findings(bound_svg_text(resolved), resolved.name)


def main(argv: list[str] | None = None) -> int:
    total = 0
    for arg in argv if argv is not None else sys.argv[1:]:
        for finding in findings(Path(arg)):
            print(f"{arg}: {finding}")
            total += 1
    print(f"picture_outlines: {total} finding(s)")
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())

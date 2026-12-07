"""AWS A2.4 weld symbols drawn on a drawing sheet.

Separate module so edits affect only the recipes that print a weldment.

SolidWorks' ``IWeldSymbol`` cannot print a one-sided AWS symbol: a symbol the
API inserts carries ISO 2553's dashed identification line beside its
reference line under every base standard, ANSI included (farm runs
20261202T220956944Z and 20261204T214208304Z: the standard read back ANSI and
the sheet printed the dashed line), and its symmetric form, the only one
without that line, draws the same weld on both sides (farm run
20261204T220709352Z: a one-sided symbol switched to it printed no weld at
all).  An AWS reader cannot place either.  So ``add_weld_symbol`` draws the
symbol itself, on the sheet's own sketch: the arrow from the reference line's
leader end to the joint, the reference line, the weld's glyph from the ANSI
weld library's shapes (``gtol.sym`` ``#AWLD``: FILL, a right triangle with
its vertical leg on the left; GBVL, a vertical leg and a 45 degree leg
meeting on the line) below the line for the arrow side and above it for the
other side, the flush contour bar past a groove's open end, the all-around
circle at the leader's corner and the tail; the size stands left of each
glyph and the count in the tail, each a note whose printed text is measured
and moved into place, then read back and refused if it comes near a stroke.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from _com import _early_bound
from _drawing_annotation_extent import move_annotation
from _drawing_common import rebuild_drawing
from _drawing_layout_audit import annotation_display
from _layout_audit import display_box, estimated_text_runs
from _layout_geometry import Box, Segment, segment_box_distance
from _transgear_zone_line import sheet_to_sketch
from solidworks_mcp.adapters.solidworks.drawing import add_note, view_name
import _telemetry

# The two AWS glyphs the frames use (gtol.sym #AWLD names).
FILLET = "FILL"
BEVEL_GROOVE = "GBVL"
_GLYPHS = (FILLET, BEVEL_GROOVE)

# Sheet sizes (m).  The glyph is the size text's printed cap height (the
# frames' notes are 3.5 mm: caps print 1.02 h, 3.57 mm), so the two read as
# one row; the size note's printed text stands 2 mm left of it, about a
# character, and 0.8 mm clear of the line; a flush contour bar 0.8 mm past a
# groove's open end; the tail's legs 2.5 mm at 45 degrees with the count 1 mm
# past their ends; the arrowhead 3 mm long and 1.2 mm wide (ASME Y14.2's
# 3:1), closed and filled with strokes; the all-around circle 1.6 mm in
# radius.  The glyph starts 13.5 mm along the 24 mm line, leaving the size
# room between it and the line's start.
REFERENCE_LENGTH = 0.024
GLYPH = 0.0036
_GLYPH_FROM_LINE_START = 0.0135
_SIZE_GAP = 0.002
_TEXT_CLEAR = 0.0008
_CONTOUR_GAP = 0.0008
_TAIL_LEG = 0.0025
_TAIL_TEXT_GAP = 0.001
_ARROW_LENGTH = 0.003
_ARROW_HALF_WIDTH = 0.0006
_ARROW_FILL_STROKES = 4
_ALL_AROUND_RADIUS = 0.0016
# A placed note's printed text lands within this of where it was sent.
_TEXT_TOL = 0.0003
# Read back, every printed text stays clear of the glyph by the size's gap,
# and of every other stroke and the all-around circle by the line's
# clearance, each less the placing tolerance; and the glyph is the size's
# printed cap height within the placing tolerance.
_GLYPH_CLEAR = _SIZE_GAP - _TEXT_TOL
_STROKE_CLEAR = _TEXT_CLEAR - _TEXT_TOL
# A level note run's printed glyphs against its ``IDisplayData`` run, whose
# ``display_box`` spans its position to position + h (h its height).  The
# glyphs stand higher: on the 147 sheets of farm run 20261206T052918497Z
# (232 single-run level notes, h 2.5, 3.0 and 3.5 mm; the readback is the
# same before the R2027x cutover, farm runs 20261201T164026583Z and
# 20261204T233337732Z) the caps' and digits' baseline sat 0.27 h above the
# position and their tops 1.29 h, every glyph's top at most 1.304 h and every
# foot (a slash's, a descender's) at least 0.01 h above it.  So the printed
# text spans position .. position + 1.31 h, and its cap band 0.27 h .. 1.29 h
# (the count's middle, the glyph's height).  Read as position .. position + h,
# the arrow-side size top-aligned 0.8 mm under the line printed 0.2 mm across
# it on both frames (farm run 20261206T173553109Z).
_INK_TOP = 1.31
_CAP_FOOT = 0.27
_CAP_TOP = 1.29
# swLineStyles_e.swLineCONTINUOUS, swLineWeights_e.swLW_THIN; COLORREF black.
_SOLID = 0
_THIN = 0
_BLACK = 0


@dataclass(frozen=True)
class WeldSymbol:
    """One joint kind's symbol.

    ``tip`` is the arrow's point on the joint and ``leader_end`` the
    reference line's end the arrow leaves (sheet m); the line runs
    ``REFERENCE_LENGTH`` from it toward ``tail_dir`` (+1 right, -1 left),
    where the tail opens.  ``glyph`` is FILLET or BEVEL_GROOVE, ``size`` its
    size text; ``both_sides`` draws it on the other side too; ``flush`` adds
    the flush contour bar to a groove; ``tail`` is the count."""

    tip: tuple[float, float]
    leader_end: tuple[float, float]
    tail_dir: int
    glyph: str
    size: str
    both_sides: bool
    flush: bool
    all_around: bool
    tail: str

    def __post_init__(self) -> None:
        if self.glyph not in _GLYPHS:
            raise ValueError(f"no AWS glyph {self.glyph!r}; known: {_GLYPHS}")
        if self.tail_dir not in (1, -1):
            raise ValueError("tail_dir is +1 (tail right) or -1 (tail left)")
        if self.flush and self.glyph != BEVEL_GROOVE:
            raise ValueError("a flush contour bar belongs to a groove")
        if math.dist(self.tip, self.leader_end) < 3.0 * _ARROW_LENGTH:
            raise ValueError("the arrow is too short to read")

    @property
    def line(self) -> tuple[float, float, float]:
        """The reference line: (left x, right x, y)."""
        x, y = self.leader_end
        far = x + self.tail_dir * REFERENCE_LENGTH
        return min(x, far), max(x, far), y

    @property
    def glyph_x(self) -> float:
        """The glyph's left edge (its vertical leg)."""
        return self.line[0] + _GLYPH_FROM_LINE_START


def symbol_strokes(symbol: WeldSymbol) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Every straight stroke of ``symbol`` (sheet m), the circle aside."""
    left, right, y = symbol.line
    strokes = [((left, y), (right, y))]
    # The arrow: its shaft stops at the head's base; the head is closed and
    # filled with strokes from its point to its base.
    tx, ty = symbol.tip
    lx, ly = symbol.leader_end
    run = math.dist(symbol.tip, symbol.leader_end)
    ux, uy = (tx - lx) / run, (ty - ly) / run
    bx, by = tx - ux * _ARROW_LENGTH, ty - uy * _ARROW_LENGTH
    nx, ny = -uy * _ARROW_HALF_WIDTH, ux * _ARROW_HALF_WIDTH
    base = ((bx + nx, by + ny), (bx - nx, by - ny))
    strokes.append(((lx, ly), (bx, by)))
    strokes += [(symbol.tip, base[0]), (base[0], base[1]), (base[1], symbol.tip)]
    for step in range(1, _ARROW_FILL_STROKES):
        f = step / _ARROW_FILL_STROKES
        strokes.append((
            symbol.tip,
            (base[0][0] + f * (base[1][0] - base[0][0]), base[0][1] + f * (base[1][1] - base[0][1])),
        ))
    # The tail opens away from the line's far end.
    end = right if symbol.tail_dir > 0 else left
    out = symbol.tail_dir * _TAIL_LEG
    strokes += [((end, y), (end + out, y + _TAIL_LEG)), ((end, y), (end + out, y - _TAIL_LEG))]
    return strokes + glyph_strokes(symbol)


def glyph_strokes(symbol: WeldSymbol) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """The weld glyph's strokes, with a groove's flush contour bar: below the
    line for the arrow side, above for the other."""
    _left, _right, y = symbol.line
    a = symbol.glyph_x
    strokes = []
    for sign in _sides(symbol):
        foot = y + sign * GLYPH
        strokes.append(((a, y), (a, foot)))
        if symbol.glyph == FILLET:
            strokes.append(((a, foot), (a + GLYPH, y)))
        else:
            strokes.append(((a, y), (a + GLYPH, foot)))
        if symbol.flush:
            bar = foot + sign * _CONTOUR_GAP
            strokes.append(((a, bar), (a + GLYPH, bar)))
    return strokes


def _sides(symbol: WeldSymbol) -> tuple[int, ...]:
    return (-1, 1) if symbol.both_sides else (-1,)


def _sheet_scale(ddoc: Any) -> float:
    sheet = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
    properties = [float(value) for value in sheet.GetProperties()]
    return properties[2] / properties[3]


def printed_box(box: Box, height: float) -> Box:
    """A level note run's printed glyphs from its ``display_box`` and its
    height (see ``_INK_TOP``)."""
    return Box(box.xmin, box.ymin, box.xmax, box.ymin + _INK_TOP * height)


def _text_box(adapter: Any, annotation: Any, text: str, *, label: str) -> Box:
    display, refused = annotation_display(adapter, annotation)
    runs = [raw for raw in display.get("texts", ()) if str(raw.get("t", "")).strip() == text]
    box = display_box({"texts": runs}) if len(runs) == 1 else None
    if refused or box is None or estimated_text_runs({"texts": runs}):
        raise RuntimeError(
            f"{label}: {text!r} is not one measured run ({len(runs)} runs, refused {refused})"
        )
    return printed_box(box, float(runs[0]["h"]))


def text_faults(symbol: WeldSymbol, texts: Sequence[tuple[str, Box]]) -> list[str]:
    """Each printed text (``(text, printed box)``) of ``symbol`` that comes
    nearer than ``_GLYPH_CLEAR`` to a glyph stroke (a contour bar included),
    or nearer than ``_STROKE_CLEAR`` to another stroke (the reference line,
    the arrow, the tail) or to its all-around circle, and each size whose
    printed cap height is not the glyph's, as a message; empty when every
    text fits."""
    glyph = set(glyph_strokes(symbol))
    faults = []
    for text, box in texts:
        gaps = [
            (
                segment_box_distance(Segment(x0, y0, x1, y1), box),
                _GLYPH_CLEAR if ((x0, y0), (x1, y1)) in glyph else _STROKE_CLEAR,
                f"{'glyph ' if ((x0, y0), (x1, y1)) in glyph else ''}stroke "
                f"({x0 * 1000:.2f}, {y0 * 1000:.2f})-({x1 * 1000:.2f}, {y1 * 1000:.2f}) mm",
            )
            for (x0, y0), (x1, y1) in symbol_strokes(symbol)
        ]
        if symbol.all_around:
            gap = _circle_box_distance(symbol.leader_end, _ALL_AROUND_RADIUS, box)
            gaps.append((gap, _STROKE_CLEAR, "all-around circle"))
        faults += [
            f"{text!r} printed at {box.format_mm()} is {gap * 1000:.2f} mm from the {what}"
            f" (needs {need * 1000:.2f})"
            for gap, need, what in gaps
            if gap < need
        ]
        cap = box.height * (_CAP_TOP - _CAP_FOOT) / _INK_TOP
        if text == symbol.size and abs(cap - GLYPH) > _TEXT_TOL:
            faults.append(
                f"{text!r} prints {cap * 1000:.2f} mm caps beside a {GLYPH * 1000:.2f} mm glyph"
            )
    return faults


def _circle_box_distance(centre: tuple[float, float], radius: float, box: Box) -> float:
    """Shortest distance from a circle's outline to ``box``; 0 when the
    outline touches or enters it."""
    cx, cy = centre
    near = math.hypot(max(box.xmin - cx, 0.0, cx - box.xmax), max(box.ymin - cy, 0.0, cy - box.ymax))
    far = max(math.dist(centre, corner) for corner in (
        (box.xmin, box.ymin), (box.xmax, box.ymin), (box.xmax, box.ymax), (box.xmin, box.ymax)
    ))
    if near > radius:
        return near - radius
    return max(radius - far, 0.0)


def _place_text(
    adapter: Any,
    text: str,
    *,
    edge_x: float,
    align: str,
    y: float,
    valign: str,
    label: str,
) -> Any:
    """A sheet note whose printed ``text`` has its ``align`` side ("left" or
    "right") on ``edge_x`` and its ``valign`` side ("top", "bottom" or
    "middle", the cap band's) on ``y``, measured after placing."""
    note = add_note(adapter, text, edge_x, y)
    if note is None:
        raise RuntimeError(f"{label}: failed to add {text!r}")
    annotation = _early_bound(_early_bound(note, "INote").GetAnnotation(), "IAnnotation")
    for _attempt in range(3):
        box = _text_box(adapter, annotation, text, label=label)
        at_x = box.xmin if align == "left" else box.xmax
        middle = box.ymin + box.height * (_CAP_FOOT + _CAP_TOP) / 2.0 / _INK_TOP
        at_y = {"top": box.ymax, "bottom": box.ymin, "middle": middle}[valign]
        dx, dy = edge_x - at_x, y - at_y
        if math.hypot(dx, dy) <= _TEXT_TOL:
            return annotation
        move_annotation(adapter, annotation, dx, dy, label=label)
    raise RuntimeError(f"{label}: {text!r} did not settle at ({edge_x:.4f}, {y:.4f})")


def place_symbol_text(adapter: Any, symbol: WeldSymbol, *, label: str) -> list[tuple[str, Box]]:
    """Place ``symbol``'s size (beside each glyph, ``_TEXT_CLEAR`` off the
    line) and its tail count (centred on the line past the tail), then read
    each printed box back and refuse any that comes near a stroke or a size
    whose cap height the glyph does not match.  Returns ``(text, printed
    box)`` per note."""
    left, right, y = symbol.line
    placed = [
        (symbol.size, _place_text(
            adapter, symbol.size,
            edge_x=symbol.glyph_x - _SIZE_GAP, align="right",
            y=y + sign * _TEXT_CLEAR, valign="top" if sign < 0 else "bottom",
            label=f"{label} size",
        ))
        for sign in _sides(symbol)
    ]
    tail_x = (right + _TAIL_LEG + _TAIL_TEXT_GAP) if symbol.tail_dir > 0 else (
        left - _TAIL_LEG - _TAIL_TEXT_GAP
    )
    placed.append((symbol.tail, _place_text(
        adapter, symbol.tail,
        edge_x=tail_x, align="left" if symbol.tail_dir > 0 else "right",
        y=y, valign="middle",
        label=f"{label} tail",
    )))
    printed = [
        (text, _text_box(adapter, annotation, text, label=label)) for text, annotation in placed
    ]
    faults = text_faults(symbol, printed)
    if faults:
        raise RuntimeError(f"{label}: weld symbol text does not fit its strokes: {faults}")
    return printed


@_telemetry.traced("drawing.weld_symbol", label_param="label")
def add_weld_symbol(
    adapter: Any,
    ddoc: Any,
    sheet_name: str,
    symbol: WeldSymbol,
    *,
    view: Any | None = None,
    label: str,
) -> None:
    """Draw ``symbol`` on the sheet ``sheet_name`` and check every stroke's
    font.  With no ``view``, in the sheet's own sketch (scaled by the sheet's
    scale), so no view's box grows; with a ``view``, in that view's sketch
    through its own transform, for a sheet whose views are drawn at another
    scale than the sheet's (farm run 20261204T222726269Z: on the top frame's
    1:3 sheet the sheet sketch put the strokes off their points)."""
    if not ddoc.ActivateSheet(sheet_name):
        raise RuntimeError(f"{label}: failed to activate sheet {sheet_name!r}")
    draw = adapter.currentModel
    draw.ClearSelection2(True)
    strokes = symbol_strokes(symbol)
    points = [point for stroke in strokes for point in stroke]
    circle_points = (
        [symbol.leader_end, (symbol.leader_end[0] + _ALL_AROUND_RADIUS, symbol.leader_end[1])]
        if symbol.all_around else []
    )
    if view is None:
        scale = _sheet_scale(ddoc)
        mapped = [(x / scale, y / scale, 0.0) for x, y in points + circle_points]
    else:
        if not ddoc.ActivateView(view_name(adapter, view)):
            raise RuntimeError(f"{label}: failed to activate the view")
        mapped = sheet_to_sketch(adapter, view, points + circle_points)
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous = bool(manager.AddToDB)
    manager.AddToDB = True
    created = []
    try:
        for index in range(len(strokes)):
            start, end = mapped[2 * index], mapped[2 * index + 1]
            line = manager.CreateLine(*start, *end)
            if line is None:
                raise RuntimeError(f"{label}: failed to sketch stroke {index}")
            created.append(_early_bound(line, "ISketchSegment"))
        if circle_points:
            centre, rim = mapped[-2], mapped[-1]
            circle = manager.CreateCircleByRadius(*centre, math.dist(centre, rim))
            if circle is None:
                raise RuntimeError(f"{label}: failed to sketch the all-around circle")
            created.append(_early_bound(circle, "ISketchSegment"))
    finally:
        manager.AddToDB = previous
    for segment in created:
        segment.Color = _BLACK
        segment.Style = _SOLID
        segment.Width = _THIN
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label=label)
    fonts = {(int(s.Color), int(s.Style), int(s.Width)) for s in created}
    if fonts != {(_BLACK, _SOLID, _THIN)}:
        raise RuntimeError(f"{label}: strokes print {fonts!r}, not thin solid black")

    printed = place_symbol_text(adapter, symbol, label=label)
    _telemetry.info(
        f"{label} weld symbol",
        strokes=len(strokes),
        all_around=symbol.all_around,
        line=tuple(round(value * 1000.0, 2) for value in symbol.line),
        tip=tuple(round(value * 1000.0, 2) for value in symbol.tip),
        texts="; ".join(f"{text} {box.format_mm()}" for text, box in printed),
    )

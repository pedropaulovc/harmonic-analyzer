"""Offline contracts for the weld symbols' printed text (``_drawing_weld``).

Farm run 20261206T173553109Z printed every arrow-side size across its
reference line on both frames: the size was top-aligned 0.8 mm under the line
by its ``IDisplayData`` box (position .. position + h), and the glyphs stand
0.3 h above that box.  The owner also read the 3.2 mm glyph as smaller than
the 3.57 mm caps beside it, and the size 1 mm from it as cramped.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

import _drawing_weld
from _drawing_weld import BEVEL_GROOVE, FILLET, WeldSymbol, place_symbol_text, printed_box, text_faults
from _layout_audit import display_box

H = 0.0035  # the frames' note height (m)

# Farm run 20261206T173553109Z, fr-harmonic-base sheet 6: each arrow-side
# size's display run (x, y, w) and the PDF glyph span it printed (ymin, ymax).
RECORDED_SIZES = (
    ((0.2012, 0.1057, 0.0098), (0.1062606, 0.1101993)),
    ((0.0612, 0.2507, 0.0098), (0.2512606, 0.2551993)),
    ((0.1462, 0.1987, 0.0098), (0.1992606, 0.2031993)),
)


def _run(x: float, y: float, w: float, text: str = "3/16") -> dict:
    return {"texts": [{"t": text, "pos": [x, y, 0.0], "h": H, "ref": 1, "ang": 0.0, "w": w}]}


def _w4(**changes) -> WeldSymbol:
    """Base W4 as printed on sheet 6: the leader leaves the line's left end
    up and to the left, the tail opens right."""
    fields = dict(
        tip=(0.185, 0.118), leader_end=(0.200, 0.110), tail_dir=1, glyph=FILLET, size="3/16",
        both_sides=False, flush=False, all_around=False, tail="2 PLACES",
    )
    fields.update(changes)
    return WeldSymbol(**fields)


@pytest.mark.parametrize(("run", "ink"), RECORDED_SIZES)
def test_printed_box_covers_the_glyphs_the_display_box_missed(run, ink) -> None:
    box = display_box(_run(*run))
    assert box.ymax < ink[1]  # the defect: the glyphs stand above the display box
    printed = printed_box(box, H)
    assert printed.ymin <= ink[0] and printed.ymax >= ink[1]


def test_the_recorded_arrow_side_size_is_refused() -> None:
    # W4's line ran at y 110.0 mm, its glyph from x 212.0 mm; the size was
    # placed with its display box's top 0.8 mm under the line.
    size = printed_box(display_box(_run(*RECORDED_SIZES[0][0])), H)
    tail = printed_box(display_box(_run(0.2275, 0.10825, 0.0208639, "2 PLACES")), H)
    faults = text_faults(_w4(), [("3/16", size), ("2 PLACES", tail)])
    assert len(faults) == 1
    assert faults[0].startswith("'3/16'") and "(200.00, 110.00)-(224.00, 110.00)" in faults[0]


def _below_line(symbol: WeldSymbol, right: float, height: float = H) -> tuple[str, object]:
    """The size printed under ``symbol``'s line, 0.8 mm clear, its right
    edge at ``right``."""
    y = symbol.line[2] - 0.0008 - 1.31 * height
    return symbol.size, printed_box(display_box({"texts": [
        {"t": symbol.size, "pos": [right - 0.0098, y, 0.0], "h": height, "ref": 1, "ang": 0.0, "w": 0.0098}
    ]}), height)


def test_a_size_tight_against_the_glyph_is_refused() -> None:
    symbol = _w4()
    faults = text_faults(symbol, [_below_line(symbol, symbol.glyph_x - 0.001)])
    # The vertical leg and the hypotenuse's foot on it.
    assert len(faults) == 2 and all("1.00 mm from the glyph stroke" in fault for fault in faults)
    assert text_faults(symbol, [_below_line(symbol, symbol.glyph_x - 0.002)]) == []


def test_a_glyph_smaller_than_the_size_caps_is_refused() -> None:
    symbol = _w4()
    assert text_faults(symbol, [_below_line(symbol, symbol.glyph_x - 0.002)]) == []
    (fault,) = text_faults(symbol, [_below_line(symbol, symbol.glyph_x - 0.002, height=0.0045)])
    assert "mm caps beside a 3.60 mm glyph" in fault


def _flat(strokes) -> list[float]:
    return [value for stroke in strokes for point in stroke for value in point]


def test_glyph_vertices_follow_aws_a2_4() -> None:
    """In sheet coordinates (m): a fillet is a right triangle whose horizontal
    leg is the reference line, its perpendicular leg on the left; a bevel is
    a perpendicular leg and a 45 degree leg meeting on the line; a flush
    contour bar lies 0.8 mm past the glyph.  Arrow side below, other side
    above."""
    g, line_y = _drawing_weld.GLYPH, 0.110
    fillet = _w4(both_sides=True)
    a = fillet.glyph_x
    assert fillet.line == pytest.approx((0.200, 0.224, line_y)) and a == pytest.approx(0.2135)
    assert _flat(_drawing_weld.glyph_strokes(fillet)) == pytest.approx(_flat([
        ((a, line_y), (a, line_y - g)), ((a, line_y - g), (a + g, line_y)),
        ((a, line_y), (a, line_y + g)), ((a, line_y + g), (a + g, line_y)),
    ]))
    bevel = _w4(glyph=BEVEL_GROOVE, both_sides=True, flush=True)
    bar = g + 0.0008
    assert _flat(_drawing_weld.glyph_strokes(bevel)) == pytest.approx(_flat([
        ((a, line_y), (a, line_y - g)), ((a, line_y), (a + g, line_y - g)),
        ((a, line_y - bar), (a + g, line_y - bar)),
        ((a, line_y), (a, line_y + g)), ((a, line_y), (a + g, line_y + g)),
        ((a, line_y + bar), (a + g, line_y + bar)),
    ]))


@dataclass
class _Annotation:
    text: str
    x: float
    y: float

    @property
    def width(self) -> float:
        return 0.0026 * len(self.text)

    def ink(self) -> tuple[float, float]:
        """The printed glyphs' (bottom, top): the caps' baseline 0.27 h above
        the run's position, the tallest glyph 1.304 h (the calibration's
        worst)."""
        return self.y + 0.27 * H, self.y + 1.304 * H


class _Note:
    def __init__(self, annotation: _Annotation) -> None:
        self.annotation = annotation

    def GetAnnotation(self) -> _Annotation:
        return self.annotation


@pytest.fixture
def seat(monkeypatch):
    """A seat whose notes land off the requested point, as SolidWorks'
    do, and move by exactly what they are asked."""
    notes: list[_Annotation] = []

    def add_note(_adapter, text, x, y):
        notes.append(_Annotation(text, x + 0.0004, y - 0.0021))
        return _Note(notes[-1])

    def display(_adapter, annotation):
        return _run(annotation.x, annotation.y, annotation.width, annotation.text), {}

    def move(_adapter, annotation, dx, dy, *, label):
        annotation.x += dx
        annotation.y += dy

    monkeypatch.setattr(_drawing_weld, "add_note", add_note)
    monkeypatch.setattr(_drawing_weld, "_early_bound", lambda value, _type: value)
    monkeypatch.setattr(_drawing_weld, "annotation_display", display)
    monkeypatch.setattr(_drawing_weld, "move_annotation", move)
    return notes


@pytest.mark.parametrize(
    "symbol",
    [
        _w4(),
        # Top frame J2: a flush bevel groove both sides, the tail left.
        _w4(tip=(0.230, 0.125), leader_end=(0.224, 0.110), tail_dir=-1, glyph=BEVEL_GROOVE,
            both_sides=True, flush=True),
        # Top frame J1: all around, the circle at the leader's end, the tail left.
        _w4(tip=(0.226, 0.095), leader_end=(0.224, 0.110), tail_dir=-1, all_around=True),
    ],
    ids=["fillet-arrow-side", "groove-both-sides-flush", "all-around"],
)
def test_sizes_print_clear_of_the_line_and_the_count_on_it(seat, symbol) -> None:
    place_symbol_text(None, symbol, label="joint")
    left, right, y = symbol.line
    sizes = [note for note in seat if note.text == symbol.size]
    assert len(sizes) == (2 if symbol.both_sides else 1)
    clear = _drawing_weld._TEXT_CLEAR - _drawing_weld._TEXT_TOL
    for note in sizes:
        bottom, top = note.ink()
        assert y - top >= clear or bottom - y >= clear
        assert note.x + note.width <= symbol.glyph_x - _drawing_weld._SIZE_GAP + _drawing_weld._TEXT_TOL
    below = [note for note in sizes if note.ink()[1] < y]
    assert len(below) == 1  # the arrow side's size is below the line
    (tail,) = [note for note in seat if note.text == symbol.tail]
    # The count's cap band is centred on the line.
    assert abs(sum(tail.ink()) / 2.0 - y) <= _drawing_weld._TEXT_TOL + 0.02 * H
    assert (tail.x > right) if symbol.tail_dir > 0 else (tail.x + tail.width < left)


@pytest.mark.parametrize(
    ("symbol", "stroke"),
    [
        # The arrow leaves the line's left end down and right, through the size.
        (_w4(tip=(0.208, 0.098)), "stroke (200.00, 110.00)-"),
        # The all-around circle at the left end reaches the size's left end.
        (_w4(all_around=True), "all-around circle"),
    ],
    ids=["arrow-through-size", "circle-on-size"],
)
def test_a_size_a_stroke_reaches_is_refused(seat, symbol, stroke) -> None:
    with pytest.raises(RuntimeError, match="does not fit its strokes") as refused:
        place_symbol_text(None, symbol, label="joint")
    assert stroke in str(refused.value)

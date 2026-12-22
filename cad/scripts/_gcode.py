"""Read posted G-code and check it against the CAD-derived expectations of a CAM recipe.

A CAM system's toolpaths are only as right as the selections and heights the
recipe gave it, and three of the four errors found while first programming the
oblique base bar (spot depth measured from the counterbore floor, a feed height
below the stock top, slots cut from outside the slot) left every toolpath valid
with no warning. These checks read the posted file, the artefact that reaches
the machine, and compare it with positions derived from the part's
``features.toml``. :func:`cycle_time` reads the same file for the time each
program spends cutting, feeding through the air and rapiding.

Only absolute programs with feed per minute are modelled. Every posted
program runs in inches (``G20``, :func:`check_inches`); the reader converts
each length and feed to millimetres (mm/min) as it reads, under whichever of
``G20``/``G21`` is in force, so every check and :func:`cycle_time` works in
the millimetres the recipes compute in. :func:`to_inches` writes a line a
recipe wrote in millimetres in inches, as the post does.
Arcs may lie in any principal plane (G17/G18/G19) with I/J/K centre offsets
relative to their start; the R form is refused, not modelled. Endpoint checks
see an arc's endpoints, which is enough for every check here because each
bounds positions that toolpaths reach at a segment end; :func:`cycle_time` and
:func:`check_air_feed` use its true length.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Iterable, Sequence

_COMMENT = re.compile(r"\(.*?\)|;.*")
_WORD = re.compile(r"([A-Z])\s*([+-]?\d*\.?\d+)")
# The same words as written, in either case (the controller reads both).
_ANY_CASE_WORD = re.compile(_WORD.pattern, re.IGNORECASE)
_TOOL_WORD = re.compile(r"\bT([1-9]\d*)\b")
_HAAS_SKU = re.compile(r"\bHaas(?:\s+Tooling)?\s+(\d{2}-\d{4})\b", re.IGNORECASE)
# Structured single-tool comment: header "(T1 D=0.5000 label)" or "(T6 label)"
# and FreeCAD's post-emitted "(T1 label)" comment. Excludes multi-tool lines
# separated by ";" and nested parentheses (which GRBL refuses).
_TOOL_COMMENT = re.compile(r"^\(\s*T([1-9]\d*)\s+(?:D=[+-]?\d*\.?\d+\s+)?([^;()]+?)\s*\)$")
_TOOL_CHANGE_MSG = re.compile(
    r"^%msg\s+TOOL\s+CHANGE:\s+T([1-9]\d*)\s+(.+?)(?:,\s*(?:SET\s+SPINDLE\b|SPINDLE\b).*)?$",
    re.IGNORECASE,
)
_SUPPRESSED_TOOL_CHANGE = re.compile(r"^\(\s*Tool change suppressed:", re.IGNORECASE)
# Two posted inch values each round within 0.00127 mm (INCH_PLACES), so a
# step between two posted positions is off its true value by up to 0.00254 mm.
_TOL_MM = 0.003
MM_PER_INCH = 25.4
# The places a posted inch value carries: pm-30mv.fcm's output precision.
INCH_PLACES = 4
# The words that carry a length (or, F, a length per minute): converted
# between units. G, M, S, T, and G10's L and P, are not.
_LENGTH_LETTERS = frozenset("XYZIJKRQF")
# A plunge requested at a point lands on the toolpath vertex nearest it.
_ENTRY_TOL_MM = 0.01
# The machine's rapid rate is an ASSUMPTION until the converted PM-30MV's GRBL
# $110/$111 (X/Y max rate) and $112 (Z) are read off the controller: 100 in/min
# on every axis. cycle_time() takes the rate as an argument; this is the
# default the cam driver reports with.
RAPID_MM_MIN = 2540.0
# A feed move wholly above the stock top cuts nothing. Plunges and approaches
# cross the top, so they are never wholly above it; this allowance only admits
# the short entry a post may split off a plunge. Anything longer is air at feed.
AIR_FEED_MAX_MM = 2.0
# The milling directions a recipe may declare for a side cut: conventional,
# each tooth's chip thin to thick (the stock on the cutter's left of its
# travel under M3), and climb, thick to thin.
CUT_DIRECTIONS = ("conventional", "climb")
# Principal plane -> (first, second) in-plane axes, ordered so their cross
# product is the plane normal (+Z, +Y, +X): G2 runs clockwise viewed from it.
_PLANE_AXES = {17: (0, 1), 18: (2, 0), 19: (1, 2)}
_OFFSET_LETTER = "IJK"


class Motion(Enum):
    RAPID = 0
    LINEAR = 1
    ARC_CW = 2
    ARC_CCW = 3


@dataclass(frozen=True)
class Move:
    motion: Motion
    start: tuple[float, float, float]
    end: tuple[float, float, float]
    # mm/min in force for a feed move (None for a rapid, or before any F word).
    feed: float | None = None
    # Arc centre and principal plane (17/18/19), for G2/G3 only.
    centre: tuple[float, float, float] | None = None
    plane: int = 17
    # The file line the move is on (1-based; 0 when built by hand).
    line: int = 0
    # The spindle's turn in force: +1 under M3 (clockwise seen from above),
    # -1 under M4, 0 when stopped (M5) or before either.
    spindle: int = 0

    def _arc(self) -> tuple[int, int, float, float, float]:
        """In-plane axes, radius, start angle and swept angle (always positive)."""
        assert self.centre is not None
        a, b = _PLANE_AXES[self.plane]
        radius = math.hypot(self.start[a] - self.centre[a], self.start[b] - self.centre[b])
        begin = math.atan2(self.start[b] - self.centre[b], self.start[a] - self.centre[a])
        finish = math.atan2(self.end[b] - self.centre[b], self.end[a] - self.centre[a])
        sweep = (begin - finish if self.motion is Motion.ARC_CW else finish - begin) % (2 * math.pi)
        if sweep < 1e-9:  # start and end coincide in the plane: a full circle
            sweep = 2 * math.pi
        return a, b, radius, begin, sweep

    @property
    def length(self) -> float:
        """Path length in mm: chord for a line, true (helical) length for an arc."""
        if self.centre is None:
            return math.dist(self.start, self.end)
        a, b, radius, _begin, sweep = self._arc()
        h = 3 - a - b
        return math.hypot(radius * sweep, self.end[h] - self.start[h])

    def extremes(self) -> list[tuple[float, float, float]]:
        """The end, plus an arc's in-plane axis extremes it sweeps through: with
        the endpoints these bound the whole path."""
        points = [self.end]
        if self.centre is None:
            return points
        a, b, radius, begin, sweep = self._arc()
        sense = -1.0 if self.motion is Motion.ARC_CW else 1.0
        for quarter in range(4):
            angle = quarter * math.pi / 2
            if (sense * (angle - begin)) % (2 * math.pi) < sweep:
                point = list(self.start)
                point[a] = self.centre[a] + radius * math.cos(angle)
                point[b] = self.centre[b] + radius * math.sin(angle)
                points.append(tuple(point))  # type: ignore[arg-type]
        return points


@dataclass(frozen=True)
class Stop:
    """An ``M0`` program stop or an ``M6`` tool change: its line, the comment
    line just before it (the operator's instruction; ``None`` when the previous
    line is not a comment), the tool position there (``None`` per axis while
    unknown), how many moves precede it, the tool an ``M6`` calls (``T`` on its
    line) and whether the spindle was still on (an ``M3``/``M4`` since the last
    ``M5``), and whether a CNCjs ``%wait`` came after the last line sent to the
    controller (``waited``). For an ``M6``, what follows it in its section: the G words
    restated before the first line that holds a length or feed word or moves
    the machine (``restated``); whether a part-coordinate Z move came before
    X and Y were both positioned in part coordinates (``z_first``; ``None``
    when the section moves no axis in part coordinates); whether a motion
    G word came on or before its first part-coordinate move (``moded``); and
    whether an F word under ``G20`` came on or before its first feed or
    probing move (``fed``; ``None`` when there is none)."""

    line: int
    kind: str  # "M0" or "M6"
    comment: str | None
    position: tuple[float | None, float | None, float | None]
    moves_before: int
    tool: int | None = None
    spindle_on: bool = False
    restated: frozenset[float] = frozenset()
    z_first: bool | None = None
    moded: bool | None = None
    fed: bool | None = None
    waited: bool = False


@dataclass(frozen=True)
class Probe:
    """A probing move (``G38.2``-``G38.5``, ``code`` 38.2...) or a work-offset
    setting (``G10 L20 P1``, ``code`` 10.0): its line, how many moves precede
    it, the axis words it names, and whether the spindle was on."""

    line: int
    code: float
    moves_before: int
    axes: tuple[tuple[str, float], ...]
    spindle_on: bool = False


@dataclass(frozen=True)
class Program:
    path: Path
    moves: tuple[Move, ...]
    stops: tuple[Stop, ...] = ()
    # Every S word in file order, as (line, rpm).
    spindle: tuple[tuple[int, float], ...] = ()
    # Lines holding a machine-coordinate move (G28/G30/G53).
    machine_moves: tuple[int, ...] = ()
    # G38.x probing moves and G10 L20 P1 settings, in file order.
    probes: tuple[Probe, ...] = ()
    # Set on the slices :meth:`tool_sections` returns.
    section: int | None = None
    # Every G20 (inch) and G21 (mm) word in file order, as (line, 20 or 21).
    units: tuple[tuple[int, int], ...] = ()
    # Every line holding a length or feed word (an axis of any move, probe or
    # G10 setting, an arc's centre, a feed): the units read it.
    length_lines: tuple[int, ...] = ()
    # Every part-coordinate target in file order, as (line, (X, Y, Z)), an
    # axis None while unknown there (after a machine move): a hand-tap stop
    # retracts in machine coordinates, then moves X and Y in part ones.
    visits: tuple[tuple[int, tuple[float | None, float | None, float | None]], ...] = ()

    @property
    def name(self) -> str:
        """The file name, with ``@k`` for its ``k``-th tool section."""
        return self.path.name if self.section is None else f"{self.path.name}@{self.section}"

    @property
    def pauses(self) -> tuple[Stop, ...]:
        return tuple(s for s in self.stops if s.kind == "M0")

    @property
    def tool_changes(self) -> tuple[Stop, ...]:
        return tuple(s for s in self.stops if s.kind == "M6")

    @property
    def spindle_rpm(self) -> frozenset[float]:
        return frozenset(rpm for _line, rpm in self.spindle)

    @property
    def cutting(self) -> tuple[Move, ...]:
        return tuple(m for m in self.moves if m.motion is not Motion.RAPID)

    def tool_sections(self) -> list[Program]:
        """The program split at its ``M6`` tool changes: the tool loaded
        before the program runs (when anything happens before the first
        ``M6``), then one slice from each ``M6`` on."""
        changes = self.tool_changes
        bounds = [(stop.line, stop.moves_before) for stop in changes]
        if not changes or changes[0].moves_before or any(line < changes[0].line for line, _rpm in self.spindle):
            bounds.insert(0, (0, 0))
        sections = []
        for index, (first, start) in enumerate(bounds):
            last, end = bounds[index + 1] if index + 1 < len(bounds) else (math.inf, len(self.moves))
            sections.append(Program(
                self.path,
                self.moves[start:end],
                tuple(replace(s, moves_before=s.moves_before - start) for s in self.stops if first <= s.line < last),
                tuple(w for w in self.spindle if first <= w[0] < last),
                tuple(n for n in self.machine_moves if first <= n < last),
                tuple(replace(p, moves_before=p.moves_before - start) for p in self.probes if first <= p.line < last),
                index,
                tuple(u for u in self.units if first <= u[0] < last),
                tuple(n for n in self.length_lines if first <= n < last),
                tuple(v for v in self.visits if first <= v[0] < last),
            ))
        return sections

    def tool_section(self, index: int) -> Program:
        sections = self.tool_sections()
        if not 0 <= index < len(sections):
            raise ValueError(f"{self.path.name}: no tool section {index} (it has {len(sections)})")
        return sections[index]


def read_program(path: Path) -> Program:
    """Parse one posted file.

    A machine-coordinate block (G28/G30/G53) still applies its modal G words:
    the motion, and the distance mode the Grbl post sets with ``G28 G91 Z0``
    before its ``G90``. Its axis words are skipped because they are not part
    coordinates, and the axes it moves are unknown until a later block sets
    them; its line is recorded. A probing move (G38.2-G38.5) stops where the
    probe trips, so the axes it names become unknown; ``G10 L20 P1`` makes the
    current position read the values it names. Both record a :class:`Probe`.
    A part move made in incremental mode (G91), an R-form arc and any other
    ``G10`` are refused, not modelled. ``M0`` and ``M6`` record a
    :class:`Stop`. ``G20``/``G21`` set the units of the words on their own
    line and after it (millimetres until one does, the controller's power-on
    mode); every length and feed is recorded in millimetres.
    """
    position: list[float | None] = [None, None, None]
    motion: Motion | None = None
    incremental = False
    plane = 17
    feed: float | None = None
    rotation = 0
    moves: list[Move] = []
    stops: list[Stop] = []
    spindle: list[tuple[int, float]] = []
    machine_moves: list[int] = []
    probes: list[Probe] = []
    units: list[tuple[int, int]] = []
    length_lines: list[int] = []
    visits: list[tuple[int, tuple[float | None, float | None, float | None]]] = []
    scale = 1.0
    previous = ""
    # The M6 whose section has not moved (or fed) yet: what follows it.
    after: dict | None = None
    following: dict[int, dict] = {}
    # A %wait since the last line sent to the controller: CNCjs holds the
    # stream there until the controller has run every queued move.
    waited = False
    # A %msg not yet taken: CNCjs's %wait takes it as its own hold message.
    pending_msg = False
    for number, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        # A CNCjs "%msg" line is the operator's instruction CNCjs shows at the
        # next pause (it sends no comment); "%wait" holds the stream until the
        # planner is empty, taking any %msg before it; any other "%" directive
        # is not modelled.
        if raw.strip().startswith("%"):
            if raw.strip().lower() == "%wait":
                waited = True
                if pending_msg:
                    previous, pending_msg = "", False
                continue
            if not raw.strip().lower().startswith("%msg "):
                raise ValueError(f"{Path(path).name}:{number}: only the CNCjs %msg and %wait directives are modelled: {raw.strip()}")
            previous, pending_msg = f"({raw.strip()[5:].strip()})", True
            continue
        line = _COMMENT.sub("", raw).strip().upper()
        words = [(letter, float(value)) for letter, value in _WORD.findall(line)]
        if line and not words:
            # Text left outside a comment (comments do not nest: the first ")"
            # ends one) reaches the controller as code, which refuses it.
            raise ValueError(f"{Path(path).name}:{number}: text outside a comment, sent as code: {raw.strip()}")
        codes = {value for letter, value in words if letter == "G"}
        mcodes = {value for letter, value in words if letter == "M"}
        if codes & {20, 21}:
            if codes >= {20, 21}:
                raise ValueError(f"{Path(path).name}:{number}: G20 and G21 on one line: {raw.strip()}")
            units.append((number, 20 if 20 in codes else 21))
            scale = MM_PER_INCH if 20 in codes else 1.0
        words = _in_mm(words, scale)
        for kind, code in (("M0", 0), ("M6", 6)):
            if code in mcodes:
                comment = previous[1:-1].strip() if previous.startswith("(") and previous.endswith(")") else None
                tool = next((int(v) for letter, v in words if letter == "T"), None) if code == 6 else None
                stops.append(Stop(number, kind, comment, (position[0], position[1], position[2]), len(moves), tool, rotation != 0, waited=waited))
                if code == 6:
                    after = following[number] = {
                        "restated": set(), "frozen": False, "inches": False, "f": False, "moded": None,
                        "motion": False, "xy": set(), "z_first": None, "fed": None,
                    }
                    # The tool-change macros move the head (over the setter,
                    # parked high): where the section starts from is unknown.
                    position = [None, None, None]
        if mcodes & {3, 4}:
            rotation = 1 if 3 in mcodes else -1
        if 5 in mcodes:
            rotation = 0
        if raw.strip():
            previous, pending_msg = raw.strip(), False
        if words:
            waited = False
        for letter, value in words:
            if letter == "G" and value in (0, 1, 2, 3):
                motion = Motion(int(value))
            elif letter == "G" and value in (90, 91):
                incremental = value == 91
            elif letter == "G" and value in (17, 18, 19):
                plane = int(value)
            elif letter == "S":
                spindle.append((number, value))
            elif letter == "F":
                feed = value
        if any(letter in _LENGTH_LETTERS for letter, _value in words):
            length_lines.append(number)
        axes = {letter: value for letter, value in words if letter in "XYZ"}
        if after is not None and after is not following.get(number):
            machine = bool(codes & {28, 30, 53})
            probing_here = bool(codes & {38.2, 38.3, 38.4, 38.5})
            part = bool(axes) and not machine and 10 not in codes
            if not after["frozen"]:
                after["restated"] |= codes
                after["frozen"] = machine or 10 in codes or any(letter in _LENGTH_LETTERS for letter, _value in words)
            after["inches"] |= 20 in codes
            after["f"] |= after["inches"] and any(letter == "F" for letter, _value in words)
            after["motion"] |= bool(codes & {0, 1, 2, 3, 38.2, 38.3, 38.4, 38.5})
            # G53 is no motion of its own: its move runs in the modal motion.
            modal_move = part or bool(axes and 53 in codes and not codes & {28, 30})
            if modal_move and after["moded"] is None:
                after["moded"] = after["motion"]
            if part and after["z_first"] is None and "Z" in axes:
                after["z_first"] = not after["xy"] >= {"X", "Y"}
            if machine or probing_here:
                # A machine move or a probe leaves the axis it moves unknown in
                # part coordinates (a bare G28/G30 moves every axis).
                after["xy"] -= set("XY") if codes & {28, 30} and not axes else set(axes)
            elif part:
                after["xy"] |= set(axes) - {"Z"}
            feeding = codes & {38.2, 38.3, 38.4, 38.5} or (modal_move and motion is not None and motion is not Motion.RAPID)
            if after["fed"] is None and feeding:
                after["fed"] = after["f"]
        if codes & {28, 30, 53}:
            machine_moves.append(number)
            # A bare G28/G30 homes every axis; otherwise only the named axes move.
            moved = "XYZ" if codes & {28, 30} and not axes else axes
            for i, axis in enumerate("XYZ"):
                if axis in moved:
                    position[i] = None
            continue
        probing = sorted(codes & {38.2, 38.3, 38.4, 38.5})
        if probing or 10 in codes:
            if 10 in codes and (("L", 20.0) not in words or ("P", 1.0) not in words):
                raise ValueError(f"{Path(path).name}:{number}: only G10 L20 P1 is modelled: {raw.strip()}")
            probes.append(Probe(number, probing[0] if probing else 10.0, len(moves), tuple(axes.items()), rotation != 0))
            for i, axis in enumerate("XYZ"):
                if axis in axes:
                    position[i] = None if probing else axes[axis]
            if probing:
                motion = None  # G38 is modal: a later bare axis word would probe again
            continue
        if not axes:
            continue
        if incremental:
            raise ValueError(f"{Path(path).name}:{number}: incremental (G91) part move is not supported: {raw.strip()}")
        target = [axes.get(axis, position[i]) for i, axis in enumerate("XYZ")]
        if motion is not None:
            visits.append((number, tuple(target)))  # type: ignore[arg-type]
        if None not in target and motion is not None:
            # From an unknown start (program start, after a home) the path is
            # unknown but the endpoint is not: record it as a zero-length move
            # so endpoint checks (rapids into the stock, depth) still see it.
            known = None not in position
            start = tuple(position if known else target)
            centre = None
            if motion in (Motion.ARC_CW, Motion.ARC_CCW) and known:
                if any(letter == "R" for letter, _ in words):
                    raise ValueError(f"{Path(path).name}:{number}: R-form arc is not supported: {raw.strip()}")
                offsets = {letter: value for letter, value in words if letter in _OFFSET_LETTER}
                centre = tuple(start[i] + offsets.get(_OFFSET_LETTER[i], 0.0) for i in range(3))
            moves.append(Move(
                motion, start, tuple(target),  # type: ignore[arg-type]
                feed=None if motion is Motion.RAPID else feed, centre=centre, plane=plane,
                line=number, spindle=rotation,
            ))
        position = target
    stops = [
        replace(stop, restated=frozenset(record["restated"]), z_first=record["z_first"], moded=record["moded"],
                fed=record["fed"])
        if (record := following.get(stop.line)) is not None and stop.kind == "M6" else stop
        for stop in stops
    ]
    return Program(Path(path), tuple(moves), tuple(stops), tuple(spindle), tuple(machine_moves), tuple(probes),
                   units=tuple(units), length_lines=tuple(length_lines), visits=tuple(visits))


def strip_comments(line: str) -> str:
    """``line`` with parenthetical ``(...)`` and semicolon ``;...`` comments removed."""
    return _COMMENT.sub("", line)


def _in_mm(words: list[tuple[str, float]], scale: float) -> list[tuple[str, float]]:
    """``words`` with every length and feed times ``scale``: 25.4 under G20."""
    return [(letter, value * scale if letter in _LENGTH_LETTERS else value) for letter, value in words]


def _inch_word(match: re.Match) -> str:
    letter, value = match[1].upper(), float(match[2])
    if letter not in _LENGTH_LETTERS:
        return match[0]
    text = f"{value / MM_PER_INCH:.{INCH_PLACES}f}"
    return letter + ("0." + "0" * INCH_PLACES if float(text) == 0 else text)


def to_inches(line: str) -> str:
    """A G-code line a recipe wrote in millimetres (mm/min) as the inch post
    writes it: every length and feed word in inches (in/min) to
    :data:`INCH_PLACES`; comments, a ``%msg`` line and every other word as
    written. A recipe's own sections (operator stops, probing, tap stops) are
    computed in millimetres and posted through this."""
    if line.strip().startswith("%"):
        return line
    out, end = [], 0
    for comment in _COMMENT.finditer(line):
        out += [_ANY_CASE_WORD.sub(_inch_word, line[end:comment.start()]), comment[0]]
        end = comment.end()
    return "".join(out) + _ANY_CASE_WORD.sub(_inch_word, line[end:])


def check_inches(program: Program) -> list[Finding]:
    """The program runs in inches: a ``G20`` on or before the first line
    holding a length or feed word (any move, even of one axis, a probe, a G10
    setting, a modal feed) and before any machine-coordinate move, and no
    ``G21`` anywhere (the controller is never switched to millimetres)."""
    findings = [Finding(program.name, "inches", f"line {line}: G21 (millimetres)") for line, code in program.units if code == 21]
    first = min([*program.length_lines, *program.machine_moves], default=math.inf)
    inch = [line for line, code in program.units if code == 20]
    if not inch:
        findings.append(Finding(program.name, "inches", "no G20"))
    elif inch[0] > first:
        findings.append(Finding(program.name, "inches", f"no G20 before line {first}, its first length, feed or machine move"))
    return findings


@dataclass(frozen=True)
class CycleTime:
    """Minutes a program spends feeding at or below the stock top (``cutting``,
    an upper bound: it includes feed moves beside the part), feeding wholly
    above it (``air``), and rapiding (``rapid``). Dwells, spindle ramp-up and
    machine-coordinate moves (G28/G53) are not counted."""

    cutting: float
    air: float
    rapid: float

    @property
    def total(self) -> float:
        return self.cutting + self.air + self.rapid


def cycle_time(nc: Program, rapid_mm_min: float = RAPID_MM_MIN, z_top: float = 0.0) -> CycleTime:
    """Split ``nc``'s motion time at the stock top ``z_top``. A straight feed
    move that crosses the top is split at the crossing; an arc counts as air
    only when both its ends are above the top."""
    cutting = air = rapid = 0.0
    for m in nc.moves:
        length = m.length
        if m.motion is Motion.RAPID:
            rapid += length / rapid_mm_min
            continue
        if length == 0.0:
            continue
        if not m.feed:
            raise ValueError(f"{nc.name}: feed move to {m.end} without a feed rate")
        low, high = sorted((m.start[2], m.end[2]))
        if _wholly_above(m, z_top):
            above = 1.0
        elif high <= z_top + _TOL_MM or m.centre is not None:
            above = 0.0
        else:
            above = (high - z_top) / (high - low)
        air += length * above / m.feed
        cutting += length * (1.0 - above) / m.feed
    return CycleTime(cutting, air, rapid)


@dataclass(frozen=True)
class Finding:
    program: str
    check: str
    detail: str

    def __str__(self) -> str:
        return f"{self.program}: {self.check}: {self.detail}"


def check_tool_identifiers(program: Program) -> list[Finding]:
    """A posted file gives each tool number one unambiguous tool label and Haas SKU,
    and carries no leaked FreeCAD ``(Tool change suppressed: ...)`` comments.

    Checks structured tool headers ``(T<n> [D=...] <label>)``, ``%msg TOOL CHANGE:``
    banners and single-tool comments so every ``T`` number carries one consistent
    label across live SKU-free recipes as well as SKU-bearing files, and groups
    Haas catalogue SKUs by tool number so conflicting SKUs for the same ``T``
    number are rejected even when the motions, feeds and tool changes remain valid.
    """
    skus_by_tool: dict[int, dict[str, list[int]]] = {}
    labels_by_tool: dict[int, dict[str, list[int]]] = {}
    suppressed_lines: list[int] = []
    for line_no, line in enumerate(program.path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if _SUPPRESSED_TOOL_CHANGE.match(stripped):
            suppressed_lines.append(line_no)
            continue
        structured = _TOOL_COMMENT.match(stripped) or _TOOL_CHANGE_MSG.match(stripped)
        if structured:
            tool = int(structured.group(1))
            label = " ".join(structured.group(2).split())
            labels_by_tool.setdefault(tool, {}).setdefault(label, []).append(line_no)
            for sku_match in _HAAS_SKU.finditer(label):
                skus_by_tool.setdefault(tool, {}).setdefault(sku_match.group(1), []).append(line_no)
            continue
        if not _HAAS_SKU.search(line):
            continue
        for clause in line.split(";"):
            tools = list(_TOOL_WORD.finditer(clause))
            if not tools:
                continue
            for sku_match in _HAAS_SKU.finditer(clause):
                if len(tools) == 1:
                    tool_match = tools[0]
                else:
                    preceding = [t for t in tools if t.start() < sku_match.start()]
                    if not preceding:
                        continue
                    tool_match = preceding[-1]
                skus_by_tool.setdefault(int(tool_match.group(1)), {}).setdefault(sku_match.group(1), []).append(line_no)
    findings: list[Finding] = []
    if suppressed_lines:
        lines_text = ",".join(map(str, suppressed_lines))
        findings.append(
            Finding(program.name, "tool_identifiers", f"leaked FreeCAD suppressed tool-change comment (lines {lines_text})")
        )
    sku_conflicts: set[int] = set()
    for tool, skus in sorted(skus_by_tool.items()):
        if len(skus) > 1:
            sku_conflicts.add(tool)
            evidence = ", ".join(
                f"{sku} (lines {','.join(map(str, dict.fromkeys(lines)))})"
                for sku, lines in sorted(skus.items())
            )
            findings.append(Finding(program.name, "tool_identifiers", f"T{tool} names conflicting Haas SKUs: {evidence}"))
    for tool, labels in sorted(labels_by_tool.items()):
        if tool in sku_conflicts or len(labels) <= 1:
            continue
        evidence = ", ".join(
            f"'{label}' (lines {','.join(map(str, dict.fromkeys(lines)))})"
            for label, lines in sorted(labels.items())
        )
        findings.append(Finding(program.name, "tool_identifiers", f"T{tool} names conflicting tool labels: {evidence}"))
    return findings


def _close(a: float, b: float, tol: float = _TOL_MM) -> bool:
    return abs(a - b) <= tol


def check_depth(program: Program, z_min: float) -> list[Finding]:
    """The deepest point any move reaches equals the recipe's expected depth."""
    lowest = min(min(m.start[2], m.end[2]) for m in program.moves)
    if _close(lowest, z_min):
        return []
    return [Finding(program.name, "depth", f"deepest Z {lowest:.3f}, expected {z_min:.3f}")]


def _speeds(program: Program) -> list[float]:
    """The speeds the S words set, in order, repeats of the running one dropped."""
    speeds: list[float] = []
    for _line, rpm in program.spindle:
        if not speeds or speeds[-1] != rpm:
            speeds.append(rpm)
    return speeds


def check_spindle(program: Program, rpm: float | Sequence[float | Sequence[float]]) -> list[Finding]:
    """``rpm`` alone: every S word sets that speed. A sequence: one entry per
    tool section (the program split at its M6 tool changes), each the speed,
    or the speeds in order, that section sets; an empty entry is a section
    with the spindle off. Within a tool section a speed change needs an M0
    stop between the two S words: the PM-30MV's speed is set by hand."""
    findings = []
    if isinstance(rpm, (int, float)):
        if program.spindle_rpm != {float(rpm)}:
            findings.append(Finding(program.name, "spindle", f"S words {sorted(program.spindle_rpm)}, expected {float(rpm)}"))
    else:
        actual = [_speeds(section) for section in program.tool_sections()]
        expected = [[float(r)] if isinstance(r, (int, float)) else [float(v) for v in r] for r in rpm]
        if actual != expected:
            findings.append(Finding(program.name, "spindle", f"speeds per tool section {actual}, expected {expected}"))
    for section in program.tool_sections():
        for (before, old), (line, new) in zip(section.spindle, section.spindle[1:]):
            if old != new and not any(before < stop.line < line for stop in section.pauses):
                findings.append(Finding(program.name, "spindle", f"line {line}: S{new:g} after S{old:g} without an M0 stop between"))
    return findings


def _retracted(stop: Stop, z_top: float) -> bool:
    z = stop.position[2]
    return z is not None and z > z_top + _TOL_MM


def check_pauses(
    program: Program, z_top: float, count: int, at: Sequence[tuple[float, float]] | None = None, spindle_off: bool = False,
) -> list[Finding]:
    """``count`` M0 stops, each with the tool retracted above the stock top
    and an operator comment on the line before it; with ``at``, the stops sit
    over those XY points, in order; with ``spindle_off``, an ``M5`` has stopped
    the spindle before each (the operator's hands are at the tool or bar)."""
    findings = []
    if len(program.pauses) != count:
        findings.append(Finding(program.name, "pauses", f"{len(program.pauses)} M0 stops, expected {count}"))
    for pause in program.pauses:
        if not _retracted(pause, z_top):
            findings.append(Finding(program.name, "pauses", f"line {pause.line}: M0 with Z {pause.position[2]}, not retracted above {z_top:.3f}"))
        if not pause.comment:
            findings.append(Finding(program.name, "pauses", f"line {pause.line}: M0 without an operator comment before it"))
        if spindle_off and pause.spindle_on:
            findings.append(Finding(program.name, "pauses", f"line {pause.line}: M0 with the spindle on (no M5 before it)"))
    if at is not None:
        got = [(p.position[0], p.position[1]) for p in program.pauses]
        if len(got) != len(at) or not all(
            x is not None and y is not None and _close(x, ex) and _close(y, ey) for (x, y), (ex, ey) in zip(got, at)
        ):
            findings.append(Finding(program.name, "pauses", f"M0 stops at {got}, expected at {[tuple(p) for p in at]}"))
    return findings


# The G words every section restates after its M6, before it moves. At an M6
# CNCjs pauses (its "Ignore M6" policy) and the operator runs the tool-change
# macros, which leave G21 G94 G90 G49 and the head parked at machine Z -5
# over the tool setter, with F30 (cncjs-whb04b6-el400-integration PR #38,
# "Tool change during a program").
RESUME_MODAL = frozenset({17.0, 20.0, 90.0, 94.0, 54.0})
RESUME_LINE = "G17 G20 G90 G94 G54"


def check_tool_change_resume(program: Program) -> list[Finding]:
    """After each ``M6`` the program restates :data:`RESUME_MODAL` before any
    line with a length or feed word or a machine move (else it runs on in the
    macros' millimetres); it positions X and Y in part coordinates before any
    part-coordinate Z move (the head is parked high over the tool setter; a
    ``G53`` retract to the top may come first); its first part-coordinate move
    names its motion (else it runs in the macros' ``G1``); and an F word in
    inches comes on or before its first feed or probing move (else it feeds
    at the macros' F30)."""
    findings = []
    for stop in program.tool_changes:
        where = f"line {stop.line}: M6 T{stop.tool}"
        if missing := sorted(RESUME_MODAL - stop.restated):
            restate = " ".join(f"G{g:g}" for g in missing)
            findings.append(Finding(program.name, "tools", f"{where}: {restate} not restated before its first move (the tool-change macros leave G21 G94 G90 G49)"))
        if stop.z_first:
            findings.append(Finding(program.name, "tools", f"{where}: a Z move before X and Y are both positioned from the parked head"))
        if stop.moded is False:
            findings.append(Finding(program.name, "tools", f"{where}: its first move names no motion (the macros leave G1 F30)"))
        if stop.fed is False:
            findings.append(Finding(program.name, "tools", f"{where}: no F word in inches before its first feed (the macros leave F30)"))
    return findings


def _words(line: str) -> list[tuple[str, str]]:
    """A line's words as written (a ``%`` directive has none)."""
    return [] if line.lstrip().startswith("%") else _WORD.findall(_COMMENT.sub("", line).upper())


def _g_codes(words: list[tuple[str, str]]) -> set[float]:
    return {float(value) for letter, value in words if letter == "G"}


def _xy_first(body: list[str]) -> list[str]:
    """``body`` with a ``G0`` to X and Y before its first part-coordinate Z
    move when X and Y are not both positioned by then: each axis where an
    earlier move left it, else where the first later absolute move in part
    coordinates (not a probe) names it. Machine moves (G28, G30, G53) and
    G10 move nothing here, and an axis a probe moved is not positioned (it
    stops where it trips). A Z move that names no motion of its own gets the
    section's motion back after the inserted ``G0``; with none to give back,
    or in an incremental section, nothing is inserted and
    :func:`check_tool_change_resume` refuses the section."""
    known: dict[str, str] = {}
    relative = False
    active: float | None = None
    for index, line in enumerate(body):
        words = _words(line)
        codes = _g_codes(words)
        relative = (relative or 91 in codes) and 90 not in codes
        moving = codes & {0, 1, 2, 3, 38.2, 38.3, 38.4, 38.5}
        axes = {letter: value for letter, value in words if letter in "XYZ"}
        if codes & {28, 30, 53}:
            for letter in ("XY" if codes & {28, 30} and not axes else axes):
                known.pop(letter, None)
        if not axes or codes & {10, 28, 30, 53}:
            active = max(moving) if moving else active
            continue
        if "Z" in axes and {"X", "Y"} <= known.keys():
            return body
        if "Z" in axes:
            if relative or not (moving or active is not None):
                return body
            target = dict(known)
            later_relative = relative
            for later in body[index:]:
                found = _words(later)
                later_codes = _g_codes(found)
                later_relative = (later_relative or 91 in later_codes) and 90 not in later_codes
                if later_relative or later_codes & {10, 28, 30, 53, 38.2, 38.3, 38.4, 38.5}:
                    continue
                for letter, value in found:
                    if letter in "XY":
                        target.setdefault(letter, value)
                if {"X", "Y"} <= target.keys():
                    restored = line if moving else f"G{active:g} {line}"
                    return [*body[:index], f"G0 X{target['X']} Y{target['Y']}", restored, *body[index + 1:]]
            return body
        active = max(moving) if moving else active
        if codes & {38.2, 38.3, 38.4, 38.5}:
            for letter in axes:
                known.pop(letter, None)
        elif not relative:
            known.update({letter: value for letter, value in axes.items() if letter != "Z"})
    return body


def resume_after_tool_changes(lines: list[str]) -> list[str]:
    """A joined program's ``lines`` resumed as :func:`check_tool_change_resume`
    requires after each ``M6``: :data:`RESUME_LINE` right after it, then its
    section (up to the next ``M6``) with a ``G0`` to X and Y before its first
    part-coordinate Z move (:func:`_xy_first`), as the head is parked high over
    the tool setter. The section's own moves name their motion and its feed
    moves carry their F words."""
    changes = [i for i, line in enumerate(lines) if any(letter == "M" and float(value) == 6 for letter, value in _words(line))]
    out = list(lines[: changes[0] + 1] if changes else lines)
    for n, at in enumerate(changes):
        end = changes[n + 1] if n + 1 < len(changes) else len(lines)
        out += [RESUME_LINE, *_xy_first(list(lines[at + 1:end]))]
        if n + 1 < len(changes):
            out.append(lines[end])
    return out


WAIT_LINE = "%wait"


def _is_stop(line: str) -> bool:
    return any(letter == "M" and float(value) in (0, 6) for letter, value in _words(line))


def _silent(line: str) -> bool:
    """CNCjs sends the controller nothing for ``line``: blank, a comment, a
    ``%msg`` or a ``%wait``."""
    text = line.strip().lower()
    if text.startswith("%"):
        return text == WAIT_LINE or text.startswith("%msg ")
    return not _words(line)


def wait_before_stops(lines: list[str]) -> list[str]:
    """``lines`` with :data:`WAIT_LINE` before each ``M0`` and ``M6``, ahead of
    the ``%msg`` lines that introduce it, as :func:`check_stops_wait`
    requires. CNCjs streams ahead of the machine and pauses at a stop when it
    queues the line, while the moves before it still run; ``%wait`` holds the
    stream there until the controller has run them (its ``G4`` dwell is
    answered only once the planner is empty), so the pause and its banner come
    with the machine stopped."""
    out: list[str] = []
    for line in lines:
        if _is_stop(line):
            # The lines CNCjs sends nothing for (%msg, %wait, comments, blank)
            # since the last code line: one %wait goes first among them.
            at = len(out)
            while at and _silent(out[at - 1]):
                at -= 1
            out[at:] = [WAIT_LINE, *(kept for kept in out[at:] if kept.strip().lower() != WAIT_LINE)]
        out.append(line)
    return out


def prepare_for_sender(lines: list[str]) -> list[str]:
    """A joined program's ``lines`` as CNCjs must receive them: each ``M6``
    resumed (:func:`resume_after_tool_changes`) and each stop held until the
    machine has stopped (:func:`wait_before_stops`)."""
    return wait_before_stops(resume_after_tool_changes(lines))


def check_stops_wait(program: Program) -> list[Finding]:
    """Every ``M0`` and ``M6`` has a CNCjs ``%wait`` after the last line sent
    before it. Without one CNCjs pauses when it queues the stop, up to a
    planner's worth of moves early: it shows the pause (an ``M6`` is never sent,
    so nothing stops the machine) while the previous tool still cuts, and a
    Resume pressed then runs the next section on that tool."""
    return [
        Finding(program.name, "stops", f"line {stop.line}: {stop.kind} without a %wait before it (CNCjs would pause while the moves before it still run)")
        for stop in program.stops
        if not stop.waited
    ]


# The PM-30MV's FluidNC has no spindle class (cad/config/shop-equipment/cnc.toml,
# cnc.pm-30mv-controller: NoSpindle, the speed set by hand): a file's M5, an M0
# or M6 stop, Feed Hold and Reset all leave the spindle turning, and only its
# own switch stops it (#4346, #4353). An operator message saying the spindle
# is stopped or off reads as done what the builder still has to do; "SPINDLE
# OFF AT ITS SWITCH" (an instruction) and "SPINDLE STAYS OFF" pass.
_CONTROLLER_STOP = re.compile(
    r"\bSPINDLE\s+(?:IS\s+)?(?:STOPPED|STOPS|OFF)\b(?!\s+AT\s+ITS\s+SWITCH)|\bSTOPS\s+THE\s+SPINDLE\b",
    re.IGNORECASE,
)


def check_spindle_claims(program: Program) -> list[Finding]:
    """No operator message in the file, a ``%msg`` CNCjs shows at a stop or a
    comment, credits the controller with stopping the spindle
    (:data:`_CONTROLLER_STOP`): the builder reads it on the CNCjs console at
    the machine, beside a cutter still turning."""
    findings = []
    for number, raw in enumerate(program.path.read_text(encoding="utf-8").splitlines(), 1):
        text = raw.strip()
        messages = [text[5:]] if text.lower().startswith("%msg ") else _COMMENT.findall(text)
        findings += [
            Finding(
                program.name, "spindle_claim",
                f"line {number}: {claim[0]!r} says the spindle stopped, but no controller stop reaches it "
                "(cnc.toml NoSpindle): say SPINDLE OFF AT ITS SWITCH",
            )
            for message in messages
            for claim in _CONTROLLER_STOP.finditer(message)
        ]
    return findings


def check_no_probing(program: Program) -> list[Finding]:
    """The file neither probes (``G38.2``-``G38.5``) nor sets a work zero
    (``G10 L20 P1``): the operator zeroes with the probe's widget by the
    standing page's Zeroing row, never from a posted file
    (cad/docs/traveler-guidelines.md)."""
    return [
        Finding(
            program.name, "probing",
            f"line {probe.line}: "
            f"{'G10 L20 P1 sets a work zero' if probe.code == 10.0 else f'G{probe.code:g} probes'}; "
            "no posted file probes or zeroes (the operator zeroes by the standing page)",
        )
        for probe in program.probes
    ]


# An M0 whose operator message asks for a setup change: the part or its
# clamps moved, turned or fastened down. Owner decision 2026-11-11 (Pedro):
# a hands-on stop is a file boundary, never an M0. FluidNC refuses jogs in
# the Hold an M0 leaves, so the head cannot be moved out of the operator's
# way, and the shop's rerun rule (cad/process/shop/standing.toml, Feed Hold
# and Chatter: run the file again from its start, cuts made cut air) fails
# across the change: a rerun sends the cutter through the moved clamps, the
# screws driven, the part turned over. Look-only stops pass (witness lines, a
# feeler under the stopped cutter, a tube tried and taken out again, a speed
# set by hand): the setup is as it was. Each pattern is one instruction,
# matched within a clause (no '.', ':' or ';' between its words).
HANDS_ON_STOP_WORDS = (
    r"\bUN-?CLAMP",  # UNCLAMP, UNCLAMPS
    r"\bRE-?CLAMP",  # RE-CLAMP
    r"(?:^|[.:;,]\s*)CLAMP\b",  # CLAMP opening an instruction (not "CLAMP POCKETS")
    r"\bMOVE[SD]?\b[^.:;]*\bCLAMPS?\b",  # MOVE THE TWO CLAMPS ...
    r"\bCLAMPS?\b[^.:;]*\bMOVED?\b",  # CLAMPS MOVED
    r"\bTURN\b[^.:;]*\bOVER\b",  # TURN THE BLANK OVER
    r"\bFLIP",  # FLIP, FLIPPED
    r"\bSCREWS?\b",  # a screw driven into the part or the board
    r"\bBOLTS?\b",
    r"\bINSERT\b[^.:;]*\bINTO\b",  # INSERT ... INTO, a part left in place
)
_HANDS_ON_STOP = re.compile("|".join(HANDS_ON_STOP_WORDS), re.IGNORECASE)


def check_hands_on_stops(program: Program) -> list[Finding]:
    """No ``M0``'s operator message (its ``%msg``) asks for a setup change
    (:data:`HANDS_ON_STOP_WORDS`): split the file there, the first part
    ending lifted and the instruction given on the traveler between files."""
    return [
        Finding(
            program.name, "hands_on_stop",
            f"line {stop.line}: M0 asks for a setup change ({found[0].strip(' .:;,')!r}): end the file lifted there"
            " and give the change on the traveler between files (FluidNC refuses jogs in an M0's Hold, and a rerun"
            " from the file's start would cut into the changed setup)",
        )
        for stop in program.pauses
        if stop.comment and (found := _HANDS_ON_STOP.search(stop.comment))
    ]


def check_tool_changes(
    program: Program, z_top: float, tools: Sequence[int], loads_first: bool = False
) -> list[Finding]:
    """The M6 tool changes call ``tools`` in order (without ``loads_first``,
    the tool loaded before the program runs is not one). Each comes with the
    spindle stopped (M5), the tool retracted above the stock top ``z_top`` and
    an operator comment on the line before it. Between an M6 and the new
    tool's first feed move only rapids run, and any that moves X or Y stays
    above the stock top. With ``loads_first`` the program's first M6 comes
    before any move or S word: the program never runs on the tool length the
    previous program left. No G28/G30/G53 anywhere: the operator's
    tool-change macros make every tool-change move. Each M6 resumes as
    :func:`check_tool_change_resume` requires."""
    findings = check_tool_change_resume(program)
    changes = program.tool_changes
    called = [stop.tool for stop in changes]
    if called != list(tools):
        findings.append(Finding(program.name, "tools", f"M6 calls {called}, expected {list(tools)}"))
    if loads_first and (
        not changes
        or changes[0].moves_before
        or any(line < changes[0].line for line, _rpm in program.spindle)
    ):
        detail = "moves or spindle words before the first M6: the program runs on the previous tool's length"
        findings.append(Finding(program.name, "tools", detail))
    for index, stop in enumerate(changes):
        if stop.moves_before and not _retracted(stop, z_top):
            findings.append(Finding(program.name, "tools", f"line {stop.line}: M6 with Z {stop.position[2]}, not retracted above {z_top:.3f}"))
        if stop.spindle_on:
            findings.append(Finding(program.name, "tools", f"line {stop.line}: M6 with the spindle on (no M5 before it)"))
        if not stop.comment:
            findings.append(Finding(program.name, "tools", f"line {stop.line}: M6 without an operator comment before it"))
        end = changes[index + 1].moves_before if index + 1 < len(changes) else len(program.moves)
        for m in program.moves[stop.moves_before:end]:
            if m.motion is not Motion.RAPID:
                break
            lateral = not (_close(m.start[0], m.end[0]) and _close(m.start[1], m.end[1]))
            if lateral and min(m.start[2], m.end[2]) <= z_top + _TOL_MM:
                findings.append(Finding(
                    program.name, "tools",
                    f"T{stop.tool}: G0 to X{m.end[0]:.3f} Y{m.end[1]:.3f} at Z{min(m.start[2], m.end[2]):.3f}, "
                    f"not above the stock top {z_top:.3f}, before its first feed",
                ))
    if program.machine_moves:
        findings.append(Finding(program.name, "tools", f"machine-coordinate moves (G28/G30/G53) on lines {list(program.machine_moves)}"))
    return findings


def check_tap_stop(program: Program, tool: int, at: tuple[float, float], machine_top: float) -> list[Finding]:
    """A hand-tap stop file: the controller ends Idle over one hole so the
    operator can jog Z (FluidNC, like Grbl, refuses jogs in the Hold an M0
    leaves). Its one ``M6`` calls ``tool`` (the guide) before any motion; its
    first motion is ``G53 G0`` naming Z alone (the top, in machine
    coordinates: Z was left jogged down by the operator); then only rapids
    in X and Y, ending over ``at``; no feed move, no spindle word, no Z move
    in part coordinates (nothing lowers the guide but the operator's jog);
    the last command is ``M30``. ``machine_top`` is the lowest machine Z the
    retract may name. Its M6 resumes as :func:`check_tool_change_resume`
    requires (the retract is a G53 move, so it may come first)."""
    findings: list[Finding] = check_tool_change_resume(program)

    def fail(detail: str) -> None:
        findings.append(Finding(program.name, "tap_stop", detail))

    if program.section is not None:
        fail("a tap stop is a whole file, not a tool section")
        return findings
    if [stop.tool for stop in program.tool_changes] != [tool]:
        fail(f"M6 calls {[stop.tool for stop in program.tool_changes]}, expected [{tool}]")
    if program.pauses:
        fail(f"M0 on lines {[p.line for p in program.pauses]}: an M0 holds the controller, where jogging is refused")
    if program.spindle:
        fail(f"spindle words on lines {[line for line, _rpm in program.spindle]}: the spindle stays off")
    commands: list[tuple[int, set[float], set[float], dict[str, float]]] = []
    scale = 1.0
    for number, raw in enumerate(Path(program.path).read_text(encoding="utf-8").splitlines(), 1):
        if raw.strip().startswith("%"):
            continue
        words = [(letter, float(value)) for letter, value in _WORD.findall(_COMMENT.sub("", raw).strip().upper())]
        if words:
            g = {v for letter, v in words if letter == "G"}
            m = {v for letter, v in words if letter == "M"}
            if g & {20, 21}:
                scale = MM_PER_INCH if 20 in g else 1.0
            commands.append((number, g, m, {k: v for k, v in _in_mm(words, scale) if k in "XYZ"}))
    for number, g, m, _axes in commands:
        if m & {3, 4}:
            fail(f"line {number}: M3/M4 starts the spindle; the spindle stays off")
        if g & {28, 30}:
            fail(f"line {number}: G28/G30 moves the guide to a stored position")
    m6 = next((number for number, _g, m, _a in commands if 6 in m), None)
    motions = [(number, g, axes) for number, g, _m, axes in commands if axes]
    if m6 is None or (motions and motions[0][0] < m6):
        fail("motion before the M6: the guide's length is not set")
    if not motions or not (53 in motions[0][1] and 0 in motions[0][1] and set(motions[0][2]) == {"Z"}):
        fail("the first motion is not a G53 G0 Z retract to the top")
    xy = None
    for number, g, axes in motions[1:]:
        if g & {1, 2, 3} or g & {28, 30, 53}:
            fail(f"line {number}: only G0 in part coordinates may follow the retract")
        if "Z" in axes:
            fail(f"line {number}: a Z move in part coordinates; the operator jogs the guide down")
        if "X" in axes and "Y" in axes:
            xy = (axes["X"], axes["Y"])
    if program.cutting:
        fail(f"{len(program.cutting)} feed moves")
    if xy is None or not (_close(xy[0], at[0]) and _close(xy[1], at[1])):
        fail(f"ends over {xy}, expected over {tuple(at)}")
    if not commands or 30 not in commands[-1][2]:
        fail("the last command is not M30, the program end (the controller is Idle at the file's end; M30 does not make it so)")
    if 53 in (motions[0][1] if motions else set()) and motions[0][2].get("Z", -math.inf) < machine_top:
        fail(f"the G53 retract names Z{motions[0][2]['Z']:.3f}, below the machine top {machine_top:.3f}")
    return findings


def check_holes(program: Program, centres: Iterable[Sequence[float]], z_bottom: float) -> list[Finding]:
    """Every expected hole is plunged to ``z_bottom`` and nothing else is plunged.

    A plunge is a straight Z-only feed move that descends. Its XY is the hole
    centre; the deepest plunge at that XY is the hole bottom. A centre given as
    ``(x, y, z)`` is a hole with its own bottom ``z`` (one tool spotting holes
    to two depths).
    """
    bottoms: dict[tuple[float, float], float] = {}
    for m in program.cutting:
        if m.motion is Motion.LINEAR and m.end[2] < m.start[2] and _close(m.start[0], m.end[0]) and _close(m.start[1], m.end[1]):
            key = _grid(m.end[0], m.end[1])
            bottoms[key] = min(bottoms.get(key, m.end[2]), m.end[2])
    expected = {_grid(c[0], c[1]): (c[2] if len(c) > 2 else z_bottom) for c in centres}
    findings = []
    missing = sorted(set(expected) - set(bottoms))
    extra = sorted(set(bottoms) - set(expected))
    if missing:
        findings.append(Finding(program.name, "holes", f"no plunge at {[_mm(xy) for xy in missing]}"))
    if extra:
        findings.append(Finding(program.name, "holes", f"unexpected plunge at {[_mm(xy) for xy in extra]}"))
    shallow = sorted((xy, z) for xy, z in bottoms.items() if xy in expected and not _close(z, expected[xy]))
    if shallow:
        findings.append(
            Finding(
                program.name,
                "holes",
                f"bottom off its {[round(expected[xy], 3) for xy, _z in shallow]} at {[(_mm(xy), round(z, 3)) for xy, z in shallow]}",
            )
        )
    return findings


def check_pecks(program: Program, z_top: float, peck: float, feed: float, start: Sequence[float] | None = None) -> list[Finding]:
    """A pecked drill: each peck (a straight Z-only feed plunge that
    descends, or a run of them one after another with no move between)
    cuts at most ``peck`` past the deepest point drilled at its XY before
    it, the first from ``z_top`` (the Z its cut starts at), and every feed
    move runs at ``feed`` or slower. With ``start`` = ``(depth,
    start_feed)``, a plunge that cuts any of the first ``depth`` below
    ``z_top`` runs at ``start_feed`` or slower (a drill entering at a
    reduced feed). A program with no plunge is a finding: there is nothing
    to hold to the peck."""
    findings = []
    deepest: dict[tuple[float, float], float] = {}
    peck_from: float | None = None  # the deepest point before the running peck
    previous: Move | None = None

    def is_plunge(m: Move) -> bool:
        return m.motion is Motion.LINEAR and m.end[2] < m.start[2] and _close(m.start[0], m.end[0]) and _close(m.start[1], m.end[1])

    for m in program.moves:
        if m.motion is not Motion.RAPID and m.feed is not None and m.feed > feed + _TOL_MM:
            findings.append(Finding(program.name, "pecks", f"line {m.line}: F{m.feed:.2f} over the peck feed {feed:.2f}"))
        if is_plunge(m):
            key = _grid(m.end[0], m.end[1])
            reached = deepest.get(key, z_top)
            if peck_from is None or previous is None or not is_plunge(previous) or _grid(previous.end[0], previous.end[1]) != key:
                peck_from = reached
            if peck_from - m.end[2] > peck + _TOL_MM:
                findings.append(
                    Finding(program.name, "pecks", f"line {m.line}: at {_mm(key)} cuts {peck_from - m.end[2]:.3f} in one peck, over {peck:.3f}")
                )
            if (
                start is not None
                and m.end[2] < reached - _TOL_MM
                and reached > z_top - start[0] + _TOL_MM
                and (m.feed is None or m.feed > start[1] + _TOL_MM)
            ):
                findings.append(
                    Finding(program.name, "pecks", f"line {m.line}: at {_mm(key)} cuts the first {start[0]:.3f} over the start feed {start[1]:.2f}")
                )
            deepest[key] = min(reached, m.end[2])
        previous = m
    if not deepest:
        findings.append(Finding(program.name, "pecks", "no plunge to hold to the peck"))
    return findings


def _grid(x: float, y: float) -> tuple[float, float]:
    """``(x, y)`` (mm) on the posted grid, in inches to :data:`INCH_PLACES`: a
    position the recipe computed and the same position read back from the
    post share one key."""
    return round(x / MM_PER_INCH, INCH_PLACES), round(y / MM_PER_INCH, INCH_PLACES)


def _mm(key: tuple[float, float]) -> tuple[float, float]:
    """A :func:`_grid` key back in millimetres, to 3 places, for a finding."""
    return round(key[0] * MM_PER_INCH, 3), round(key[1] * MM_PER_INCH, 3)


def check_rapids_clear(program: Program, z_top: float, open_holes: Iterable[Sequence[float]] = ()) -> list[Finding]:
    """No rapid move reaches below the stock top, except straight down into a hole
    this same program has already fed to that depth (expanded peck re-entries).
    An open hole given as ``(x, y, z)`` has its own stock top ``z`` (one tool
    spotting holes on two surfaces): no rapid goes under it at that XY."""
    reached: dict[tuple[float, float], float] = {}
    tops = {_grid(h[0], h[1]): (h[2] if len(h) > 2 else z_top) for h in open_holes}
    findings = []
    for m in program.moves:
        xy = _grid(m.end[0], m.end[1])
        if m.motion is not Motion.RAPID:
            reached[xy] = min(reached.get(xy, m.end[2]), m.end[2])
            continue
        top = tops.get(xy, z_top)
        if m.end[2] >= top - _TOL_MM:
            continue
        reentry = xy in tops and m.end[2] >= reached.get(xy, float("inf")) - _TOL_MM
        if not reentry:
            findings.append(Finding(program.name, "rapid", f"G0 to Z{m.end[2]:.3f} at X{m.end[0]:.3f} Y{m.end[1]:.3f} below stock top {top:.3f}"))
    return findings


def check_vertical_below_top(program: Program, z_top: float) -> list[Finding]:
    """Below the stock top a hole program only moves along Z: any move there that
    changes X or Y, rapid or feed, drags the tool through the part. Feeds matter
    as much as rapids because Fusion Personal may post linking moves as G1."""
    findings = []
    for m in program.moves:
        low = min(m.start[2], m.end[2]) < z_top - _TOL_MM
        lateral = not (_close(m.start[0], m.end[0]) and _close(m.start[1], m.end[1]))
        if low and lateral:
            findings.append(Finding(
                program.name, "lateral",
                f"{m.motion.name} X{m.start[0]:.3f} Y{m.start[1]:.3f} -> X{m.end[0]:.3f} Y{m.end[1]:.3f} below stock top {z_top:.3f}",
            ))
    return findings


def check_bounds(
    program: Program,
    window: tuple[tuple[float, float], tuple[float, float]],
    x: tuple[float, float],
    y: tuple[float, float],
    z_min: float,
    arc: str,
    entry: tuple[float, float] | None = None,
    z_top: float = 0.0,
) -> list[Finding]:
    """Cutting moves below the stock top ``z_top`` whose endpoint lies in the XY
    ``window`` sweep a path spanning exactly ``x`` × ``y`` (the cutter-centre
    envelope of a pocket or slot, arcs included), reach exactly ``z_min``, and
    turn every arc one way: ``arc`` is ``"G2"`` (clockwise; conventional inside
    a pocket with a right-hand spindle) or ``"G3"``. With ``entry``, every
    plunge (a descending Z-only feed) in the window is within ``_ENTRY_TOL_MM``
    of that XY: a CAM system enters at the path vertex nearest the point asked."""
    (wx0, wx1), (wy0, wy1) = window
    inside = [
        m for m in program.cutting
        if m.end[2] < z_top and wx0 <= m.end[0] <= wx1 and wy0 <= m.end[1] <= wy1
    ]
    if not inside:
        return [Finding(program.name, "bounds", f"no cutting move in window {window}")]
    points = [p for m in inside for p in (*m.extremes(), *([m.start] if m.start[2] < z_top else []))]
    got_x = (min(p[0] for p in points), max(p[0] for p in points))
    got_y = (min(p[1] for p in points), max(p[1] for p in points))
    findings = []
    if not all(_close(a, b) for a, b in zip((*got_x, *got_y), (*x, *y))):
        findings.append(Finding(
            program.name, "bounds",
            f"cutter centre X[{got_x[0]:.3f},{got_x[1]:.3f}] Y[{got_y[0]:.3f},{got_y[1]:.3f}], "
            f"expected X[{x[0]:.3f},{x[1]:.3f}] Y[{y[0]:.3f},{y[1]:.3f}]",
        ))
    if entry is not None:
        plunges = sorted({
            (round(m.end[0], 3), round(m.end[1], 3)) for m in inside
            if m.motion is Motion.LINEAR and m.end[2] < m.start[2] and _close(m.start[0], m.end[0]) and _close(m.start[1], m.end[1])
        })
        if not plunges or any(math.dist((px, py), entry) > _ENTRY_TOL_MM for px, py in plunges):
            findings.append(Finding(program.name, "bounds", f"plunges at {plunges}, expected only at X{entry[0]:.3f} Y{entry[1]:.3f}"))
    lowest = min(m.end[2] for m in inside)
    if not _close(lowest, z_min):
        findings.append(Finding(program.name, "bounds", f"deepest Z {lowest:.3f} in {window}, expected {z_min:.3f}"))
    wanted = {"G2": Motion.ARC_CW, "G3": Motion.ARC_CCW}[arc]
    senses = {m.motion for m in inside if m.motion in (Motion.ARC_CW, Motion.ARC_CCW)}
    if senses != {wanted}:
        findings.append(Finding(program.name, "bounds", f"arcs {sorted(s.name for s in senses)}, expected only {arc}"))
    return findings


def check_side_passes(
    program: Program,
    axis: str,
    final: float,
    raw: float,
    max_step: float,
    direction: float,
    span: float,
    below_z: float,
    finish: float | None = None,
    max_stepdown: float | None = None,
    cut: str | None = None,
) -> list[Finding]:
    """Straight side-cut passes along the other axis, longer than ``span``, at
    constant ``axis`` coordinate and below ``below_z``: the last pass sits at
    ``final``, every pass runs in ``direction`` (+1/-1) along the other axis (the
    side's measured settings are for one milling direction), and no pass
    removes more than ``max_step``. ``raw`` is the cutter-centre coordinate that
    just touches the raw face, so each step is the distance between consecutive
    pass positions, starting from ``raw``. With ``finish``, the final pass
    removes no more than that finishing step. With ``max_stepdown``, the pass
    depths step down from ``below_z`` (the stock top) by no more than that.

    With ``cut`` ("conventional" or "climb", the recipe's declaration), every
    pass cuts that way: the stock lies on the side of the passes that ``raw``
    steps toward ``final`` (each pass cuts into it), and under the spindle's
    turn in force at the pass (M3 clockwise seen from above) stock on the
    cutter's left of its travel is conventional, on its right climb (M4 the
    reverse). A pass with the spindle stopped fails. Without ``cut`` the
    passes' milling direction is not judged."""
    if cut not in (None, *CUT_DIRECTIONS):
        raise ValueError(f"cut {cut!r} is not one of {CUT_DIRECTIONS}")
    a = "XY".index(axis)
    b = 1 - a
    passes = [
        m for m in program.cutting
        if m.motion is Motion.LINEAR and _close(m.start[a], m.end[a]) and abs(m.end[b] - m.start[b]) > span
        and m.end[2] < below_z and _close(m.start[2], m.end[2])
        and min(raw, final) - _TOL_MM <= m.end[a] <= max(raw, final) + _TOL_MM
    ]
    if not passes:
        return [Finding(program.name, "passes", f"no {axis}-constant pass longer than {span}")]
    toward = 1.0 if final > raw else -1.0
    # Posted positions sit on the inch grid (4 places, exact at 5 in mm): a
    # coarser rounding here would add its own error to the grid's.
    stations = sorted({round(m.end[a], 5) for m in passes}, key=lambda v: toward * v)
    findings = []
    if not _close(stations[-1], final):
        findings.append(Finding(program.name, "passes", f"final {axis} {stations[-1]:.3f}, expected {final:.3f}"))
    previous = raw
    for index, station in enumerate(stations):
        step = toward * (station - previous)
        limit = finish if finish is not None and index == len(stations) - 1 else max_step
        if step > limit + _TOL_MM:
            findings.append(Finding(program.name, "passes", f"{axis} {station:.3f} removes {step:.3f} > {limit:.3f}"))
        previous = station
    if max_stepdown is not None:
        for station in stations:
            levels = sorted({round(m.end[2], 5) for m in passes if _close(m.end[a], station)}, reverse=True)
            previous = below_z
            for level in levels:
                if previous - level > max_stepdown + _TOL_MM:
                    findings.append(Finding(
                        program.name, "passes",
                        f"{axis} {station:.3f}: Z {level:.3f} steps down {previous - level:.3f} > {max_stepdown:.3f}",
                    ))
                previous = level
    sign = "+" if direction > 0 else "-"
    for m in passes:
        if (m.end[b] - m.start[b]) * direction <= 0:
            findings.append(Finding(
                program.name, "passes",
                f"{axis} {m.end[a]:.3f} Z {m.end[2]:.3f}: pass does not run {sign}{'XY'[b]}",
            ))
    if cut is not None:
        findings += _cut_direction_findings(program, passes, a, toward, cut)
    return findings


def _cut_direction_findings(program: Program, passes: list[Move], a: int, toward: float, cut: str) -> list[Finding]:
    """Each straight pass along axis ``1 - a`` with the stock ``toward`` along
    axis ``a``: the way it cuts against the declared ``cut``."""
    b = 1 - a
    findings = []
    for m in passes:
        travel = [0.0, 0.0]
        travel[b] = math.copysign(1.0, m.end[b] - m.start[b])
        stock = [0.0, 0.0]
        stock[a] = toward
        # Seen from above (+Z): the stock is on the travel's left when travel x stock points up.
        left = travel[0] * stock[1] - travel[1] * stock[0] > 0
        where = f"{'XY'[a]} {m.end[a]:.3f} Z {m.end[2]:.3f}"
        if m.spindle == 0:
            findings.append(Finding(program.name, "cut", f"{where}: spindle stopped (no M3/M4 in force), declared {cut}"))
            continue
        ran = CUT_DIRECTIONS[0] if (1 if left else -1) * m.spindle > 0 else CUT_DIRECTIONS[1]
        if ran != cut:
            findings.append(Finding(
                program.name, "cut",
                f"{where}: pass runs {'+' if travel[b] > 0 else '-'}{'XY'[b]} with the stock on the cutter's "
                f"{'left' if left else 'right'} under M{3 if m.spindle > 0 else 4}: {ran}, declared {cut}",
            ))
    return findings


def _wholly_above(m: Move, z_top: float) -> bool:
    return min(m.start[2], m.end[2]) >= z_top - _TOL_MM


def check_air_feed(program: Program, z_top: float, max_mm: float = AIR_FEED_MAX_MM) -> list[Finding]:
    """No feed move lies wholly above the stock top for longer than ``max_mm``:
    above the stock every move is a rapid (G0), and a feed move there is time
    spent cutting air at feed rate."""
    return [
        Finding(
            program.name, "air_feed",
            f"{m.motion.name} {m.length:.3f} mm at feed above stock top {z_top:.3f}: "
            f"X{m.start[0]:.3f} Y{m.start[1]:.3f} Z{m.start[2]:.3f} -> X{m.end[0]:.3f} Y{m.end[1]:.3f} Z{m.end[2]:.3f}",
        )
        for m in program.cutting
        if _wholly_above(m, z_top) and m.length > max_mm
    ]


def check_column(program: Program, solids: list[dict], reach: float, floor: float) -> list[Finding]:
    """Everything standing on the table (``solids``: the table itself, the
    fixtures, clamps and part, each a ``y`` span or a ``centre``/``radius``
    in program coordinates) stays ``floor`` short of the column at every Y
    the program takes the spindle to. The column face (or what stands proud
    of it) is ``reach`` behind the spindle's axis; all of them ride the
    table, so at program Y a solid whose rear-most point is R comes within
    Y + reach - R of it, and only the rear-most solid at the front-most Y
    decides. A piece overhanging the table's back edge counts by what it
    actually puts behind the spindle, not by the table's edge."""
    front = min(p[1] for m in program.moves for p in (m.start, m.end, *m.extremes()))
    rear, name = max((s["y"][1], s["name"]) if "y" in s else (s["centre"][1] + s["radius"], s["name"]) for s in solids)
    gap = front + reach - rear
    if gap >= floor:
        return []
    return [Finding(program.name, "column", f"at Y{front:.3f} {name} (back to Y{rear:.3f}) reaches within {gap:.3f} of the column "
                    f"({reach:.3f} behind the spindle), under {floor:.3f}")]


def reach(program: Program) -> tuple[tuple[float, float] | None, ...]:
    """The lowest and highest X, Y and Z the program takes the tool to in
    part coordinates (every move's ends, the in-plane extremes of its arcs
    and every axis a move names while another is unknown, as a hand-tap
    stop's X and Y after its machine-coordinate retract); ``None`` for an
    axis the program never moves there."""
    points = [p for m in program.moves for p in (m.start, *m.extremes())] + [t for _line, t in program.visits]
    spans: list[tuple[float, float] | None] = []
    for i in range(3):
        values = [p[i] for p in points if p[i] is not None]
        spans.append((min(values), max(values)) if values else None)
    return tuple(spans)


def check_no_return(program: Program, axis: str, span: float) -> list[Finding]:
    """No rapid travels farther than ``span`` along ``axis``. A one-way side cut
    returns to its start through the air after every pass; cutting two
    opposite sides in opposite directions ends each pass where the next begins."""
    i = "XYZ".index(axis)
    return [
        Finding(program.name, "return", f"G0 {axis}{m.start[i]:.3f} -> {axis}{m.end[i]:.3f} travels {abs(m.end[i] - m.start[i]):.3f} > {span:.3f}")
        for m in program.moves
        if m.motion is Motion.RAPID and abs(m.end[i] - m.start[i]) > span
    ]


def check_face_passes(
    program: Program,
    z: float,
    y: tuple[float, float],
    max_engagement: float,
    radius: float,
    corner: float,
    span: float,
    overhang: float = 0.0,
) -> list[Finding]:
    """A zigzag face of the stock's Y extent ``y``: the straight X passes
    longer than ``span`` at depth ``z`` alternate direction pass to pass; each
    pass, in cutting order, takes at most ``max_engagement`` of stock no
    earlier pass cut (the radial width the plan's force estimate assumes, the
    first pass included); together the cutter (``radius``) clears all of ``y``
    and its flat end (``radius`` less the ``corner`` chamfer's leg or corner
    radius, ``_cam_face.corner_mm``) sweeps all of it, neighbouring passes'
    flat ends meeting, and reaches ``overhang`` past both edges: a corner
    over an edge or between two passes leaves its ramp standing there."""
    flat = radius - corner
    passes = [
        m for m in program.cutting
        if m.motion is Motion.LINEAR and _close(m.start[2], z) and _close(m.end[2], z)
        and _close(m.start[1], m.end[1]) and abs(m.end[0] - m.start[0]) > span
    ]
    if not passes:
        return [Finding(program.name, "face", f"no X pass longer than {span} at Z {z:.3f}")]
    findings = []
    for before, after in zip(passes, passes[1:]):
        if (before.end[0] - before.start[0]) * (after.end[0] - after.start[0]) > 0:
            findings.append(Finding(program.name, "face", f"passes at Y {before.end[1]:.3f} and Y {after.end[1]:.3f} run the same way"))
    cut: list[tuple[float, float]] = []  # disjoint Y intervals of stock already cut
    for m in passes:
        low, high = max(m.end[1] - radius, y[0]), min(m.end[1] + radius, y[1])
        reach = max(high - low, 0.0)
        engaged = reach - sum(max(0.0, min(high, b) - max(low, a)) for a, b in cut)
        if engaged > max_engagement + _TOL_MM:
            findings.append(Finding(program.name, "face", f"pass at Y {m.end[1]:.3f} engages {engaged:.3f} > {max_engagement:.3f}"))
        if reach > 0:
            merged = [(low, high)]
            for a, b in cut:
                if b < merged[0][0] or a > merged[0][1]:
                    merged.append((a, b))
                else:
                    merged[0] = (min(a, merged[0][0]), max(b, merged[0][1]))
            cut = merged
    stations = sorted(m.end[1] for m in passes)
    for a, b in zip(stations, stations[1:]):
        if b - a > 2 * flat + _TOL_MM and a + flat < y[1] and b - flat > y[0]:
            findings.append(Finding(program.name, "face", f"flat ends of passes at Y {a:.3f} and Y {b:.3f} leave Y[{a + flat:.3f},{b - flat:.3f}] uncut"))
    cleared = sum(b - a for a, b in cut)
    if (cleared < y[1] - y[0] - _TOL_MM or stations[0] - flat > y[0] - overhang + _TOL_MM
            or stations[-1] + flat < y[1] + overhang - _TOL_MM):
        findings.append(Finding(
            program.name, "face",
            f"flat end covers Y[{stations[0] - flat:.3f},{stations[-1] + flat:.3f}] clearing {cleared:.3f} of "
            f"face Y[{y[0]:.3f},{y[1]:.3f}] ±{overhang:.3f}",
        ))
    return findings


def check_feed_out(program: Program, z_top: float) -> list[Finding]:
    """No rapid leaves from below the stock top: a reamer (or anything else in
    a finished bore) is fed out, never rapided out, which can score the bore."""
    return [
        Finding(
            program.name,
            "feed_out",
            f"G0 from X{m.start[0]:.3f} Y{m.start[1]:.3f} Z{m.start[2]:.3f}, "
            f"below the stock top {z_top:.3f}",
        )
        for m in program.moves
        if m.motion is Motion.RAPID and m.start[2] < z_top - _TOL_MM
    ]


# Outline checks sample each feed move at most this far apart along XY.
_SAMPLE_MM = 0.25
# How many offending points an outline finding lists before summarising.
_SHOWN = 3

Point = Sequence[float]


def _xy_points(m: Move, step: float = _SAMPLE_MM) -> list[tuple[float, ...]]:
    """Points along ``m`` no more than ``step`` apart in XY, its end included, its
    start not. A G17 arc is sampled on its circle; any other arc as its chord."""
    if m.centre is not None and m.plane == 17:
        a, b, radius, begin, sweep = m._arc()
        sense = -1.0 if m.motion is Motion.ARC_CW else 1.0
        n = max(1, math.ceil(radius * sweep / step))
        angles = [begin + sense * sweep * k / n for k in range(1, n + 1)]
        rise = m.end[2] - m.start[2]
        return [
            (
                m.centre[a] + radius * math.cos(angle),
                m.centre[b] + radius * math.sin(angle),
                m.start[2] + rise * k / n,
            )
            for k, angle in enumerate(angles, 1)
        ]
    n = max(1, math.ceil(math.dist(m.start[:2], m.end[:2]) / step))
    pairs = list(zip(m.start, m.end))
    return [tuple(s + (e - s) * k / n for s, e in pairs) for k in range(1, n + 1)]


def _first_inside(m: Move, lo: Point, hi: Point) -> Point | None:
    """The first point of ``m`` (start included) inside the closed box from
    ``lo`` to ``hi``: exact for a line, the start and :func:`_xy_points`
    samples for an arc."""
    if m.centre is not None:
        points = (m.start, *_xy_points(m))
        return next(
            (p for p in points if all(a <= v <= b for v, a, b in zip(p, lo, hi))),
            None,
        )
    t0, t1 = 0.0, 1.0
    for s, e, a, b in zip(m.start, m.end, lo, hi):
        if s == e:
            if not a <= s <= b:
                return None
            continue
        ta, tb = sorted(((a - s) / (e - s), (b - s) / (e - s)))
        t0, t1 = max(t0, ta), min(t1, tb)
        if t0 > t1:
            return None
    return tuple(s + (e - s) * t0 for s, e in zip(m.start, m.end))


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _element_distance(element: dict, p: Point) -> tuple[float, Point | None]:
    """XY distance from ``p`` to an outline element (a line from ``start`` to
    ``end``, or with ``centre`` the minor arc between them on its circle), and
    the element's direction (start to end) where ``p`` projects onto its
    interior; ``None`` where its nearest point is an end (a corner)."""
    s, e = element["start"], element["end"]
    c = element.get("centre")
    if c is not None:
        turn = _cross(c, s, e)
        # Within the arc's sector: between its end radii, on the arc's side.
        mid = (s[0] + e[0] - 2 * c[0], s[1] + e[1] - 2 * c[1])
        bisector = (p[0] - c[0]) * mid[0] + (p[1] - c[1]) * mid[1]
        if _cross(c, s, p) * turn > 0 and _cross(c, p, e) * turn > 0 and bisector > 0:
            sign = 1.0 if turn > 0 else -1.0
            tangent = (-sign * (p[1] - c[1]), sign * (p[0] - c[0]))
            return abs(math.dist(c, p[:2]) - math.dist(c, s)), tangent
        return min(math.dist(s, p[:2]), math.dist(e, p[:2])), None
    dx, dy = e[0] - s[0], e[1] - s[1]
    if dx == 0.0 and dy == 0.0:  # a Z-only move
        return math.dist(s, p[:2]), None
    t = ((p[0] - s[0]) * dx + (p[1] - s[1]) * dy) / (dx * dx + dy * dy)
    clamped = max(0.0, min(1.0, t))
    foot = (s[0] + clamped * dx, s[1] + clamped * dy)
    return math.dist(foot, p[:2]), ((dx, dy) if 0.0 < t < 1.0 else None)


def _element_samples(element: dict, step: float) -> list[tuple[float, float]]:
    s, e = element["start"], element["end"]
    c = element.get("centre")
    if c is None:
        n = max(1, math.ceil(math.dist(s, e) / step))
        dx, dy = e[0] - s[0], e[1] - s[1]
        return [(s[0] + dx * k / n, s[1] + dy * k / n) for k in range(n + 1)]
    radius = math.dist(c, s)
    begin = math.atan2(s[1] - c[1], s[0] - c[0])
    end = math.atan2(e[1] - c[1], e[0] - c[0])
    sweep = (end - begin + math.pi) % (2 * math.pi) - math.pi  # minor arc
    n = max(1, math.ceil(radius * abs(sweep) / step))
    angles = [begin + sweep * k / n for k in range(n + 1)]
    return [(c[0] + radius * math.cos(a), c[1] + radius * math.sin(a)) for a in angles]


def _report(
    findings: list[Finding], name: str, what: str, items: list[str], check="outline"
) -> None:
    """One finding listing the first offending ``items``."""
    if items:
        shown = "; ".join(items[:_SHOWN])
        more = f" (+{len(items) - _SHOWN} more)" if len(items) > _SHOWN else ""
        detail = f"{len(items)} {what}: {shown}{more}"
        findings.append(Finding(name, check, detail))


def _where(p: Point) -> str:
    return f"X{p[0]:.3f} Y{p[1]:.3f} Z{p[2]:.3f}"


def _element_side(element: dict, p: Point) -> str:
    """Which side of an outline element's running way (start to end) ``p``
    lies on, seen from above: ``"left"`` or ``"right"``. On an arc the left
    of an anticlockwise run is inside its circle."""
    s, e = element["start"], element["end"]
    c = element.get("centre")
    if c is None:
        return "left" if _cross(s, e, p) > 0 else "right"
    inside = math.dist(c, p[:2]) < math.dist(c, s)
    return "left" if inside == (_cross(c, s, e) > 0) else "right"


def _judge_cut(
    point: Point,
    step: tuple[float, float],
    tangent: tuple[float, float] | None,
    element: dict,
    part: str,
    cut: str,
    spindle: int,
    wrong: dict[str, list[str]],
) -> None:
    """One outline pass point against the declared ``cut``, the part lying on
    ``part`` of its nearest ``element``'s way (:func:`check_outline`); each
    fault is added to ``wrong`` under its description."""
    where = _where(point)
    if spindle == 0:
        wrong.setdefault(f"pass points with the spindle stopped (no M3/M4 in force), declared {cut}", []).append(where)
        return
    if tangent is not None:
        if _element_side(element, point) == part:
            wrong.setdefault(f"cutter centres on the part's side ({part}) of their element", []).append(
                f"{where} ({element['name']})"
            )
            return
        along = step[0] * tangent[0] + step[1] * tangent[1] >= 0
        part_left = (part == "left") == along
    else:
        # A corner: the part is on the side the corner point lies from the centre.
        s, e = element["start"], element["end"]
        corner = s if math.dist(s, point[:2]) <= math.dist(e, point[:2]) else e
        turn = step[0] * (corner[1] - point[1]) - step[1] * (corner[0] - point[0])
        if abs(turn) < 1e-12:
            return
        part_left = turn > 0
    ran = CUT_DIRECTIONS[0] if (1 if part_left else -1) * spindle > 0 else CUT_DIRECTIONS[1]
    if ran != cut:
        side = "left" if part_left else "right"
        what = f"pass points cutting {ran} (the part on the cutter's {side} under M{3 if spindle > 0 else 4}), declared {cut}"
        wrong.setdefault(what, []).append(where)


def check_arcs(
    program: Program,
    z_top: float,
    centres: Iterable[tuple[float, float]],
    part: str,
    cut: str,
    radius: float | None = None,
    arc: str | None = None,
) -> list[Finding]:
    """The G17 arcs fed below ``z_top`` about each of ``centres`` (XY, a bore's
    or a round's axis; with ``radius``, only the cutter-centre circle of that
    radius about it; with ``arc``, ``"G2"`` or ``"G3"``, only the arcs turning
    that way, for a path that must turn both ways round one circle) cut the
    declared way. ``part`` says where the part
    lies from the arc's circle, as the recipe states: ``"outside"`` (a bore,
    a counterbore: the wall beyond the cutter's outer edge) or ``"inside"``
    (a round, a boss: the wall inside its inner edge). The part is on the
    cutter's left when it lies outside a clockwise (G2) arc or inside an
    anticlockwise (G3) one: under M3 conventional, else climb (M4 the
    reverse). An arc with the spindle stopped fails, and so does a centre
    no selected arc is fed about. Straight moves (entries, plunges) are not
    judged."""
    if cut not in CUT_DIRECTIONS:
        raise ValueError(f"cut {cut!r} is not one of {CUT_DIRECTIONS}")
    if part not in ("inside", "outside"):
        raise ValueError(f"part {part!r} is not 'inside' or 'outside'")
    if arc not in (None, "G2", "G3"):
        raise ValueError(f"arc {arc!r} is not 'G2' or 'G3'")
    sense = {None: None, "G2": Motion.ARC_CW, "G3": Motion.ARC_CCW}[arc]
    findings: list[Finding] = []
    for centre in centres:
        arcs = [
            m for m in program.cutting
            if m.centre is not None and m.plane == 17 and min(m.start[2], m.end[2]) < z_top - _TOL_MM
            and _close(m.centre[0], centre[0]) and _close(m.centre[1], centre[1])
            and (radius is None or abs(math.dist(m.start[:2], m.centre[:2]) - radius) <= _ENTRY_TOL_MM)
            and (sense is None or m.motion is sense)
        ]
        if not arcs:
            about = f"X{centre[0]:.3f} Y{centre[1]:.3f}" + ("" if radius is None else f" at R{radius:.3f}")
            which = "arc" if arc is None else f"{arc} arc"
            findings.append(Finding(program.name, "cut", f"no {which} fed below Z{z_top:.3f} about {about}"))
        for m in arcs:
            code = "G2" if m.motion is Motion.ARC_CW else "G3"
            where = f"line {m.line} {code} about X{centre[0]:.3f} Y{centre[1]:.3f} to Z{m.end[2]:.3f}"
            if m.spindle == 0:
                findings.append(Finding(program.name, "cut", f"{where}: spindle stopped (no M3/M4 in force), declared {cut}"))
                continue
            left = (part == "outside") == (m.motion is Motion.ARC_CW)
            ran = CUT_DIRECTIONS[0] if (1 if left else -1) * m.spindle > 0 else CUT_DIRECTIONS[1]
            if ran != cut:
                findings.append(Finding(
                    program.name, "cut",
                    f"{where}, the part {part} it, under M{3 if m.spindle > 0 else 4}: {ran}, declared {cut}",
                ))
    return findings


def check_outline(
    program: Program,
    elements: Sequence[dict],
    passes: Sequence[dict],
    z_top: float,
    clearing: Sequence[dict] = (),
    tabs: Sequence[dict] = (),
    leads: Sequence[dict] = (),
    cut: str | None = None,
    part: str | None = None,
    within: Sequence[dict] = (),
) -> list[Finding]:
    """Profile passes round a closed part outline. ``elements`` are its lines
    and minor arcs (``start``, ``end``, optional ``centre``) in the order and
    direction the cutter runs, each with a ``name`` and the ``tol`` the cutter
    centre may stray from its offset there; ``passes``, in the order they are
    cut, are each a cutter-centre ``offset`` from the outline and its depth
    ``levels``. Below the stock top ``z_top`` every feed move that moves in XY
    runs level, every point of it lies at a pass's offset from the nearest
    element at one of that pass's levels (no gouge, no stray), no pass's
    point comes after a later pass's, and every point runs the element's way
    (anticlockwise elements: conventional outside the part with a clockwise
    spindle). Each pass covers the whole outline at each of its levels; one
    with an ``x``, a list of X ranges, runs round only the outline there and
    has no point outside them.

    Each of ``clearing`` is waste cleared before the passes, an ``x`` range
    and its ``levels``: there a point farther from the outline than every
    pass offset (plus the element's ``tol``) at one of those levels is
    clearing, not a stray; :func:`check_cleared` checks what it clears and
    :func:`check_keep_out` what it must miss.

    Each of ``leads`` is a ``centre`` and ``radius`` inside waste the
    clearing has already cut, with its ``levels``, where a pass is entered
    and left on arcs (a bore's finish circle, from and back to its centre):
    a waste point inside one at one of its levels is neither clearing nor a
    stray and is in no order, so each pass's lead-out and the next one's
    lead-in may follow it. The direction rule still holds there.

    With ``within``, circles (``centre``, ``radius``) the outline's cuts lie
    in, a feed move wholly outside every one of them is other work in the
    same tool section (a face or a pocket before a bore), not the outline's:
    this check skips it, and :func:`check_keep_out` keeps such work out of
    the part round the outline. A move with any point inside one is judged.

    Each of ``tabs`` is a bridge the passes leave standing to hold the part:
    a ``name``, an ``x`` × ``y`` box spanning the outline and every pass's
    cutter-centre path across the tab (its ends square to the path; the tab
    is the box's length along the path less the cutter's diameter), the
    tab's ``top`` and ``floor`` Z and the recipe's ``thickness``. Below its
    top no cutter centre enters the box on any feed move, plunges and ramps
    included; every pass cut below its top hops over it level at exactly its
    top and at the pass's offset, and that hop is the only XY feed allowed
    off the levels. Only there, and only at levels under its top, is the
    outline excused coverage. Each tab must stand: its top less its floor is
    the recipe's thickness, a level reaches its floor, its box holds outline
    and every pass cut below its top hops it.

    With ``cut`` ("conventional" or "climb", the recipe's declaration) and
    ``part`` ("left" or "right": the side of the elements' running way the
    part lies on, which the recipe states), every pass point is judged
    from the posted path: the cutter centre must lie on the other side of
    its nearest element (a centre on the part's side is in the part), and
    with the part's side of the travel (the element's side for a point
    running the element's way, the reverse for one running against it; at
    a corner, the side the corner lies on from the centre) and the
    spindle's turn in force (M3 clockwise seen from above: the part on
    the cutter's left is conventional, on its right climb; M4 the
    reverse), it must cut the declared way. A pass point with the spindle
    stopped fails. Clearing and lead points are not judged: their stock is
    not the outline's. G2 or G3 alone cannot say it: on an anticlockwise
    outside outline the convex corners are G3 and the concave ones G2,
    all conventional."""
    if cut not in (None, *CUT_DIRECTIONS):
        raise ValueError(f"cut {cut!r} is not one of {CUT_DIRECTIONS}")
    if (cut is None) != (part is None) or part not in (None, "left", "right"):
        raise ValueError(f"cut and part go together (part 'left' or 'right'), got cut {cut!r}, part {part!r}")
    name = program.name
    findings: list[Finding] = []
    levels = {round(z, 3) for p in passes for z in p["levels"]}
    levels |= {round(z, 3) for c in clearing for z in c["levels"]}
    levels |= {round(z, 3) for c in leads for z in c["levels"]}

    def inside(tab: dict, p: Point, margin: float = 0.0) -> bool:
        (x0, x1), (y0, y1) = tab["x"], tab["y"]
        return x0 - margin <= p[0] <= x1 + margin and y0 - margin <= p[1] <= y1 + margin

    def hop_of(p: Point) -> dict | None:
        """The tab whose top ``p`` rides, inside its box."""
        return next(
            (t for t in tabs if _close(p[2], t["top"]) and inside(t, p, _TOL_MM)),
            None,
        )

    def hop(m: Move) -> bool:
        return (
            bool(tabs)
            and _close(m.start[2], m.end[2])
            and all(hop_of(q) is not None for q in (m.start, *_xy_points(m)))
        )

    def ours(m: Move) -> bool:
        return not within or any(
            math.dist(c["centre"], q[:2]) <= c["radius"] + _TOL_MM
            for q in (m.start, *_xy_points(m))
            for c in within
        )

    moves = [
        m
        for m in program.cutting
        if min(m.start[2], m.end[2]) < z_top - _TOL_MM
        and not (_close(m.start[0], m.end[0]) and _close(m.start[1], m.end[1]))
        and ours(m)
    ]
    if not moves:
        return [Finding(name, "outline", f"no XY feed move below Z{z_top:.3f}")]
    off_level = [
        f"{_where(m.end)} from Z{m.start[2]:.3f}"
        for m in moves
        if not hop(m)
        and (
            not _close(m.start[2], m.end[2])
            or not any(_close(m.end[2], z) for z in levels)
        )
    ]
    _report(findings, name, f"XY feed moves off the levels {sorted(levels)}", off_level)

    def at(z: float, zs: Iterable[float]) -> bool:
        return any(_close(z, v) for v in zs)

    def spans(p: dict, x: float) -> bool:
        return "x" not in p or any(
            lo - _TOL_MM <= x <= hi + _TOL_MM for lo, hi in p["x"]
        )

    # (pass index, level) -> grid cell -> that pass's cutter-centre points
    grids: dict[tuple[int, float], dict[tuple[int, int], list[Point]]] = {}
    stray: list[str] = []
    backward: list[str] = []
    late: list[str] = []
    stage = 0  # 0 clearing, k + 1 pass k: the latest cut so far
    hops: dict[str, set[int]] = {t["name"]: set() for t in tabs}
    bites: dict[str, list[str]] = {t["name"]: [] for t in tabs}
    for t in tabs:
        (x0, x1), (y0, y1) = t["x"], t["y"]
        lo = (x0 + _TOL_MM, y0 + _TOL_MM, -math.inf)
        hi = (x1 - _TOL_MM, y1 - _TOL_MM, t["top"] - _TOL_MM)
        for m in program.cutting:
            point = _first_inside(m, lo, hi)
            if point is not None:
                bites[t["name"]].append(_where(point))
    farthest = max(p["offset"] for p in passes)
    # What a declared cut finds, by kind, each with its points.
    wrong: dict[str, list[str]] = {}
    cell = farthest + max(e["tol"] for e in elements) + _SAMPLE_MM
    run_end: Point | None = None
    for m in moves:
        previous = m.start
        # A run's first point is cut too, though _xy_points leaves it out.
        opens = _close(m.start[2], m.end[2]) and (
            run_end is None or math.dist(run_end, m.start) > _TOL_MM
        )
        run_end = m.end
        for point in (*([m.start] if opens else []), *_xy_points(m)):
            nearest = [(*_element_distance(e, point), e) for e in elements]
            distance, tangent, element = min(nearest, key=lambda item: item[0])
            step = (point[0] - previous[0], point[1] - previous[1])
            if tangent is not None:
                # Backward: the step runs back along its element by more than
                # a posted position's rounding (the tangent is not unit length:
                # an edge's span or an arc's radius). A step square to its
                # element (a lead out from a bore's centre, along the normal)
                # runs neither way, though rounding tilts it by a few microns.
                if step[0] * tangent[0] + step[1] * tangent[1] < -_TOL_MM * math.hypot(*tangent):
                    backward.append(_where(point))
            previous = point
            level = next((z for z in levels if _close(point[2], z)), None)
            tab = hop_of(point)
            if tab is not None:
                riding = {
                    k
                    for k, p in enumerate(passes)
                    if abs(distance - p["offset"]) <= element["tol"]
                }
                hops[tab["name"]] |= riding
                if riding:
                    # If the active pass is riding over a tab and does not own
                    # this Z level, keep it as a hop so a later same-offset pass
                    # with a level at tab["top"] cannot steal it and advance stage.
                    active_hop = (
                        hop(m)
                        and stage > 0
                        and (stage - 1) in riding
                        and not at(point[2], passes[stage - 1]["levels"])
                    )
                    if active_hop or not any(
                        k + 1 >= stage and at(point[2], passes[k]["levels"])
                        for k in riding
                    ):
                        continue
            waste = distance > farthest + element["tol"]
            if waste and any(
                math.dist(c["centre"], point[:2]) <= c["radius"] + _TOL_MM
                and at(point[2], c["levels"])
                for c in leads
            ):
                continue
            if waste and any(
                c["x"][0] <= point[0] <= c["x"][1] and at(point[2], c["levels"])
                for c in clearing
            ):
                stages = [0]
            else:
                stages = [
                    k + 1
                    for k, p in enumerate(passes)
                    if abs(distance - p["offset"]) <= element["tol"]
                    and at(point[2], p["levels"])
                    and spans(p, point[0])
                ]
                if not stages:
                    where = f"{_where(point)} is {distance:.3f}"
                    stray.append(f"{where} from {element['name']}")
                    continue
                if cut is not None and step != (0.0, 0.0):
                    _judge_cut(point, step, tangent, element, part, cut, m.spindle, wrong)
            # A point two passes could own goes to the earliest not yet done.
            chosen = min((s for s in stages if s >= stage), default=min(stages))
            if chosen < stage:
                late.append(_where(point))
            stage = max(stage, chosen)
            key = (int(point[0] // cell), int(point[1] // cell))
            for k in (s - 1 for s in stages if s and level is not None):
                grid = grids.setdefault((k, level), {})
                grid.setdefault(key, []).append(point[:2])
    what = "cutter-centre points off every pass offset or its levels"
    _report(findings, name, what, stray)
    _report(findings, name, "points running against the outline's way", backward)
    for what, items in wrong.items():
        _report(findings, name, what, items, check="cut")
    _report(findings, name, "points of a pass cut after a later pass", late)
    samples = [(e, s) for e in elements for s in _element_samples(e, 1.0)]

    def reached(p: dict, element: dict, s: Point) -> bool:
        """Whether pass ``p`` cuts outline point ``s``: its ``x`` ranges limit
        the cutter's centre, which stands the offset off ``s``, square to the
        element on the side away from the part (its left when not stated)."""
        start, end, c = element["start"], element["end"], element.get("centre")
        if c is None:
            tangent = (end[0] - start[0], end[1] - start[1])
        else:
            sign = 1.0 if _cross(c, start, end) > 0 else -1.0
            tangent = (-sign * (s[1] - c[1]), sign * (s[0] - c[0]))
        off = p["offset"] if part != "right" else -p["offset"]
        return spans(p, s[0] + off * tangent[1] / math.hypot(*tangent))

    for k, p in enumerate(passes):
        reach = p["offset"]
        for z in p["levels"]:
            grid = grids.get((k, round(z, 3)), {})
            excused = [t for t in tabs if z < t["top"] - _TOL_MM]
            uncovered = []
            for element, s in samples:
                if not reached(p, element, s) or any(inside(t, s) for t in excused):
                    continue
                limit = reach + element["tol"]
                cx, cy = int(s[0] // cell), int(s[1] // cell)
                cells = [(cx + i, cy + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
                near = (q for c in cells for q in grid.get(c, ()))
                if not any(math.dist(q, s) <= limit for q in near):
                    uncovered.append(f"{element['name']} at X{s[0]:.3f} Y{s[1]:.3f}")
            what = f"outline points the offset-{reach:.3f} pass leaves uncut at"
            _report(findings, name, f"{what} Z{z:.3f}", uncovered)
    pass_levels = [z for p in passes for z in p["levels"]]
    for t in tabs:
        tab = f"tab {t['name']}"
        thick = t["top"] - t["floor"]
        if not _close(thick, t["thickness"]):
            detail = f"{tab} is {thick:.3f} thick, the recipe's {t['thickness']:.3f}"
            findings.append(Finding(name, "outline", detail))
        if not any(z <= t["floor"] + _TOL_MM for z in pass_levels):
            detail = f"{tab}: no level reaches its floor Z{t['floor']:.3f}"
            findings.append(Finding(name, "outline", detail))
        if not any(inside(t, s) for _e, s in samples):
            findings.append(
                Finding(name, "outline", f"{tab}: its box holds no outline")
            )
        if not hops[t["name"]]:
            detail = f"{tab}: no pass hops it at Z{t['top']:.3f}"
            findings.append(Finding(name, "outline", detail))
        else:
            for k, p in enumerate(passes):
                below = any(z < t["top"] - _TOL_MM for z in p["levels"])
                if below and k not in hops[t["name"]]:
                    detail = (
                        f"{tab}: the offset-{p['offset']:.3f} pass, cut below its "
                        f"top, never hops it at Z{t['top']:.3f}"
                    )
                    findings.append(Finding(name, "outline", detail))
        what = f"cutter centres below {tab}'s top Z{t['top']:.3f} in its box"
        _report(findings, name, what, bites[t["name"]])
    return findings


def check_cleared(
    program: Program, points: Sequence[Point], radius: float, z: float
) -> list[Finding]:
    """Waste cleared to depth: a level feed move at ``z`` passes within the
    cutter ``radius`` of every XY point in ``points``."""
    cutting = program.cutting
    level = [m for m in cutting if _close(m.start[2], z) and _close(m.end[2], z)]
    uncut = [
        f"X{p[0]:.3f} Y{p[1]:.3f}"
        for p in points
        if not any(_move_distance(m, p) <= radius + _TOL_MM for m in level)
    ]
    findings: list[Finding] = []
    what = f"points no cut at Z{z:.3f} clears"
    _report(findings, program.name, what, uncut, "cleared")
    return findings


def _box_distance(box: dict, p: Point) -> float:
    (x0, x1), (y0, y1) = box["x"], box["y"]
    dx = max(x0 - p[0], 0.0, p[0] - x1)
    dy = max(y0 - p[1], 0.0, p[1] - y1)
    return math.hypot(dx, dy)


# A vise jaw, a clamp or a strap clamp, by its keep-out shape's name: the noun
# (jaw, clamp, strap, singular or plural) after at most two qualifiers, then
# optionally an index or a side, then optionally a parenthesised tool part
# ("fixed jaw", "left step clamps", "step clamp 3", "plate strap left",
# "moving jaw (the arbor's cap below the saw)": a recipe that checks an
# arbor's parts shifts the jaw's top by the part's reach, so the gap is that
# part's air over the jaw). Supports under or beside them ("fixed-jaw
# parallel", "stacks at the moving jaw", "vise bed", the strap's "plate block
# left"), the vise body ("the vise past the plate") and stock between them
# ("the bars between the jaws") are not. test_cam_nc lists every fixture name
# the posted recipes declare with "jaw", "clamp" or "strap" in it.
_JAW_SHAPE = re.compile(
    r"^(?:(?!(?:the|at|between|past|on|under|beside)\b)[\w-]+ ){0,2}"
    r"(?:jaw|jaws|clamp|clamps|strap|straps)(?: (?:\d+|left|right))?(?: \(.*\))?$",
    re.IGNORECASE,
)


def is_jaw_shape(name: str) -> bool:
    return bool(_JAW_SHAPE.match(name))


def _ring_distance(c: dict, p: Point) -> float:
    """XY distance from ``p`` to a keep-out circle: a disc, or with ``inner``
    the annulus between it and the ``radius``; with ``clip`` ({``axis``: 0 or
    1, ``value``, ``keep``: ``"below"`` or ``"above"``}) only its part on that
    side of the line. A clipped shape's distance is the larger of the two
    parts' (exact square to the clip line, short of it near the cut ends)."""
    rho = math.dist(c["centre"], p[:2])
    near = max(rho - c["radius"], c.get("inner", 0.0) - rho, 0.0) if "inner" in c else rho - c["radius"]
    clip = c.get("clip")
    if clip is not None:
        beyond = p[clip["axis"]] - clip["value"]
        near = max(near, beyond if clip["keep"] == "below" else -beyond, 0.0)
    return near


def _polygon_distance(poly: dict, p: Point) -> float:
    """XY distance from ``p`` to a keep-out convex polygon's ``points``
    (either winding); 0 inside it."""
    pts = poly["points"]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, [*pts[1:], pts[0]]))
    inside = True
    best = math.inf
    for a, b in zip(pts, [*pts[1:], pts[0]]):
        ex, ey = b[0] - a[0], b[1] - a[1]
        if (ex * (p[1] - a[1]) - ey * (p[0] - a[0])) * area < 0:
            inside = False
        t = max(0.0, min(1.0, ((p[0] - a[0]) * ex + (p[1] - a[1]) * ey) / (ex * ex + ey * ey)))
        best = min(best, math.hypot(p[0] - a[0] - t * ex, p[1] - a[1] - t * ey))
    return 0.0 if inside else best


def check_keep_out(
    program: Program,
    radius: float,
    boxes: Sequence[dict] = (),
    circles: Sequence[dict] = (),
    clearance: float = 0.0,
    polys: Sequence[dict] = (),
) -> list[Finding]:
    """No move, rapid or feed, brings the cutter (``radius``) into a fixture
    shape, or a feature the part keeps, below its top: each of ``boxes`` an
    ``x`` × ``y`` rectangle, each of ``circles`` a ``centre`` and ``radius``
    (with ``inner`` an annulus, a boss round a bore the same program cuts;
    with ``clip`` only its part on one side of a line, :func:`_ring_distance`),
    each of ``polys`` a convex polygon's ``points``, each with a ``name`` and a
    ``z_top`` below which the cutter must miss it. A shape with a
    ``z_bottom`` (stock overhanging its support, air under it) spans only the
    band between the two: there the cutter's path from one sampled point to
    the next must not cross the band within reach of either point. A recipe
    whose tool reaches above or below its programmed point (an arbor's
    spacers and nut round a slitting saw) checks each such part with every
    shape's band shifted by the part's reach.

    Over a vise jaw or a clamp (:func:`is_jaw_shape`; no ``z_bottom``) the
    cutter keeps ``clearance`` of air: a point within its reach of the shape
    and at or above the top but less than ``clearance`` over it is a
    ``jaw_clearance`` finding naming the file, the least clearance and its
    line. The programmed point is the tool's lowest (an end mill's end, a
    drill's or chamfer mill's point)."""
    shapes = [(b, lambda p, b=b: _box_distance(b, p)) for b in boxes]
    shapes += [(c, lambda p, c=c: _ring_distance(c, p)) for c in circles]
    shapes += [(g, lambda p, g=g: _polygon_distance(g, p)) for g in polys]
    hits: dict[str, list[str]] = {}
    # shape name -> (count, least clearance, its line, its point)
    thin: dict[str, tuple[int, float, int, Point]] = {}
    for m in program.moves:
        previous = m.start
        for point in (m.start, *_xy_points(m)):
            for shape, distance in shapes:
                low, high = point[2], point[2]
                near = distance(point)
                if "z_bottom" in shape:
                    low, high = sorted((previous[2], point[2]))
                    near = min(near, distance(previous))
                if low < shape["z_top"] - _TOL_MM and high > shape.get("z_bottom", -math.inf) + _TOL_MM:
                    if near < radius - _TOL_MM:
                        hits.setdefault(shape["name"], []).append(_where(point))
                elif (
                    clearance > 0.0
                    and "z_bottom" not in shape
                    and is_jaw_shape(shape["name"])
                    and near < radius - _TOL_MM
                    and point[2] - shape["z_top"] < clearance - _TOL_MM
                ):
                    gap = point[2] - shape["z_top"]
                    count, least, line, at = thin.get(shape["name"], (0, math.inf, 0, point))
                    if gap < least:
                        least, line, at = gap, m.line, point
                    thin[shape["name"]] = (count + 1, least, line, at)
            previous = point
    findings: list[Finding] = []
    for shape, items in hits.items():
        what = f"cutter points into {shape}"
        _report(findings, program.name, what, items, "keep_out")
    for shape, (count, least, line, at) in thin.items():
        detail = (
            f"{count} cutter points over {shape}'s top under the {clearance:.3f} mm floor: "
            f"least {least:.3f} mm ({least / 25.4:.3f} in) at line {line} ({_where(at)})"
        )
        findings.append(Finding(program.name, "jaw_clearance", detail))
    return findings


@dataclass(frozen=True)
class JawReach:
    """How low one tool section goes at a vise's jaws and between them
    (:func:`jaw_reach`). ``milled``: the section feeds sideways somewhere (a
    drill, spot or reamer section only plunges). ``cut_z``: the lowest Z a
    feed move of a milling section reaches over a jaw or with its cutter's
    edge within ``near`` of a jaw's face, inside the jaw's length, at line
    ``cut_line`` (None when it never comes that near: a pocket or a bore
    inside the part, an end overhanging the jaws). ``milled_z``: the lowest
    Z a milling section's feed reaches anywhere between the jaws. ``low_z``:
    the lowest Z any move reaches between the jaws, drill points included.
    Each is None when no such point exists."""

    milled: bool
    cut_z: float | None
    cut_line: int
    milled_z: float | None
    low_z: float | None


def _jaw_axes(spans: Sequence[tuple[tuple[float, float], tuple[float, float]]]) -> tuple[int, int]:
    """(across, along) axis indices of vise jaws given as sorted (X, Y)
    spans: across is the axis the first two are apart on; one jaw alone
    lies along its longer side."""
    if len(spans) >= 2:
        (_ax, ay), (_bx, by) = spans[:2]
        across = 1 if (ay[1] <= by[0] or by[1] <= ay[0]) else 0
    else:
        (ax, ay), = spans
        across = 1 if ay[1] - ay[0] <= ax[1] - ax[0] else 0
    return across, 1 - across


def _between_jaws(spans, x, y):
    """Which (``x``, ``y``) (arrays) lie between the jaws' sorted (X, Y)
    ``spans`` in plan: across the jaws, between the two facing sides of the
    first two; along them, inside their span. One jaw alone (its mate a
    block the recipe declares otherwise) bounds only one side: every point
    off it inside its length counts."""
    across, along = _jaw_axes(spans)
    coords = (x, y)
    lo = min(s[along][0] for s in spans)
    hi = max(s[along][1] for s in spans)
    inside = (coords[along] >= lo - _TOL_MM) & (coords[along] <= hi + _TOL_MM)
    c = coords[across]
    if len(spans) >= 2:
        first, second = sorted((spans[0][across], spans[1][across]))
        return inside & (c > first[1] - _TOL_MM) & (c < second[0] + _TOL_MM)
    lo_a, hi_a = spans[0][across]
    return inside & ((c <= lo_a + _TOL_MM) | (c >= hi_a - _TOL_MM))


def jaw_reach(section: Program, radius: float, jaws: Sequence[dict], near: float) -> JawReach:
    """Read :class:`JawReach` off ``section``, whose cutter has ``radius``,
    against the vise ``jaws`` ({``x``, ``y``} spans, in the section's
    coordinates). Moves are sampled every :data:`_FIXTURE_STEP_MM` in XY."""
    import numpy as np

    # A feed that moves in plan mills; so does a full circle in XY (G2/G3
    # ending where it began).
    milled = any(
        m.motion is not Motion.RAPID
        and (math.dist(m.start[:2], m.end[:2]) > _TOL_MM or (m.centre is not None and m.plane == 17))
        for m in section.moves
    )
    x, y, low, _high, rapid, lines = _section_samples(section)
    if not len(x):
        return JawReach(milled, None, 0, None, None)
    spans = [(tuple(sorted(j["x"])), tuple(sorted(j["y"]))) for j in jaws]
    between = _between_jaws(spans, x, y)
    low_z = float(low[between].min()) if between.any() else None
    if not milled:
        return JawReach(False, None, 0, None, low_z)
    cutting = ~rapid
    milled_z = float(low[between & cutting].min()) if (between & cutting).any() else None
    across, along = _jaw_axes(spans)
    coords = (x, y)
    at = np.zeros(np.shape(x), dtype=bool)
    for span in spans:
        (a0, a1), (c0, c1) = span[along], span[across]
        # Over the jaw: the cutter overlaps its top in plan, past its end
        # too. Beside it: the cutter's edge within ``near`` of its face,
        # inside its length (an end overhanging the jaws is not at them).
        at |= _footprint_distance({"x": span[0], "y": span[1]}, x, y) - radius < -_TOL_MM
        gap = np.maximum(np.maximum(c0 - coords[across], coords[across] - c1), 0.0)
        at |= (coords[along] >= a0 - _TOL_MM) & (coords[along] <= a1 + _TOL_MM) & (gap - radius < near - _TOL_MM)
    at &= cutting
    if not at.any():
        return JawReach(True, None, 0, milled_z, low_z)
    k = int(np.argmin(np.where(at, low, math.inf)))
    return JawReach(True, float(low[k]), int(lines[k]), milled_z, low_z)


def _move_distance(m: Move, point: Point) -> float:
    """XY distance from ``point`` to the path of move ``m``."""
    if m.centre is not None and m.plane == 17:
        a, b, radius, begin, sweep = m._arc()
        sense = -1.0 if m.motion is Motion.ARC_CW else 1.0
        dx, dy = point[0] - m.centre[a], point[1] - m.centre[b]
        if (sense * (math.atan2(dy, dx) - begin)) % (2 * math.pi) <= sweep:
            return abs(math.hypot(dx, dy) - radius)
        return min(math.dist(m.start[:2], point[:2]), math.dist(m.end[:2], point[:2]))
    return _element_distance({"start": m.start[:2], "end": m.end[:2]}, point)[0]


# The engagement simulation's height-field cell (mm): engagements are
# measured to within one cell.
ENGAGEMENT_CELL_MM = 0.05
# A feed move is cut in straight pieces no longer than this (arcs, ramps).
_PIECE_MM = 0.25
# A move's radial engagement is the stock it removes per unit of travel,
# averaged over each stretch of this length.
_RATE_MM = 0.5


@dataclass(frozen=True)
class Engagement:
    """What one feed move cut of the simulated stock: its index in
    ``program.moves``; its radial engagement (``radial``, mm): the stock
    area it removes per mm of the face it cuts (a line's travel; an arc's
    turn at the removed band's mean radius), the most over any ``_RATE_MM`` of
    it, which is the width of a steady side or face cut and the diameter of
    a slot (a plunge: the span of what it removed); the
    deepest stock it met below the stock's surface (``axial``, mm); and on
    which side of its travel that stock lay with a right-hand (M3) cutter,
    by its centroid: ``"climb"`` (the right), ``"conventional"`` (the
    left), ``"both"`` (on the centre line: a slot, a plunge) or ``""`` (it
    met none). With a ``shank`` (:func:`engagements`), ``shank_gap`` is the
    least XY distance from the shank's surface to stock standing above the
    flutes' reach anywhere along the move (negative: the shank is in it;
    ``math.inf``: none within the shank's reach), read on the cell centres.
    """

    index: int
    move: Move
    radial: float
    axial: float
    side: str
    shank_gap: float = math.inf


def _trap_cdf(x, a: float, b: float):
    """CDF of ``Uniform(-a, a) + Uniform(-b, b)``: the fraction of a grid cell
    with projected half-extents ``(a, b)`` along the travel axis that lies at
    or below ``x``."""
    import numpy as np

    if b > a:
        a, b = b, a
    if a <= 0.0:
        return (x >= 0.0).astype(float)
    if b <= 0.0:
        return np.clip((x + a) / (2.0 * a), 0.0, 1.0)
    span, flat = a + b, a - b
    out = np.zeros_like(x, dtype=float)
    left = (x > -span) & (x < -flat)
    mid = (x >= -flat) & (x <= flat)
    right = (x > flat) & (x < span)
    out[left] = (x[left] + span) ** 2 / (8.0 * a * b)
    out[mid] = (x[mid] + a) / (2.0 * a)
    out[right] = 1.0 - (span - x[right]) ** 2 / (8.0 * a * b)
    out[x >= span] = 1.0
    return out


def _bin_counts(s, total: float, n: int, a1: float, a2: float):
    """Distribute each removed cell's unit weight across ``n`` equal bins of
    ``[0, total]`` by its 1D projection ``Uniform(-a1, a1) + Uniform(-a2, a2)``.
    Splitting cells that straddle a bin boundary removes the per-bin count
    quantization jump when ``total / n`` is not a multiple of the cell pitch."""
    import numpy as np

    if n == 1:
        return np.array([float(len(s))])
    step = total / n
    span = a1 + a2
    if span <= 0.0:
        clipped = np.clip(s, 0.0, total)
        return np.bincount(np.minimum((clipped / step).astype(int), n - 1), minlength=n).astype(float)
    if span > step:
        s_sorted = np.sort(s)
        edges = np.arange(n + 1, dtype=float) * step
        cum = np.empty(n + 1, dtype=float)
        lo_idx = np.searchsorted(s_sorted, edges - span, side="right")
        hi_idx = np.searchsorted(s_sorted, edges + span, side="left")
        for idx, (edge, lo, hi) in enumerate(zip(edges, lo_idx, hi_idx)):
            lo_i, hi_i = int(lo), int(hi)
            cum[idx] = lo_i + (float(_trap_cdf(edge - s_sorted[lo_i:hi_i], a1, a2).sum()) if lo_i < hi_i else 0.0)
        counts = np.diff(cum)
        before = s_sorted[s_sorted < 0.0]
        if len(before):
            counts[0] += float(_trap_cdf(-before, a1, a2).sum())
        return counts
    k = np.floor(s / step).astype(int)
    d_left = s - k * step
    d_right = (k + 1) * step - s
    f_left = np.where(d_left < span, _trap_cdf(-d_left, a1, a2), 0.0)
    f_right = np.where(d_right < span, _trap_cdf(-d_right, a1, a2), 0.0)
    f_mid = 1.0 - f_left - f_right
    counts = np.zeros(n, dtype=float)
    in_range = (k >= 0) & (k < n)
    if in_range.any():
        counts += np.bincount(k[in_range], weights=f_mid[in_range], minlength=n)
    to_left = (f_left > 0.0) & (k >= 1) & (k <= n)
    if to_left.any():
        counts += np.bincount(k[to_left] - 1, weights=f_left[to_left], minlength=n)
    to_right = (f_right > 0.0) & (k >= -1) & (k < n - 1)
    if to_right.any():
        counts += np.bincount(k[to_right] + 1, weights=f_right[to_right], minlength=n)
    before = s < 0.0
    if before.any():
        counts[0] += float((1.0 - np.where(k[before] == -1, f_right[before], 0.0)).sum())
    return counts


def engagements(
    program: Program,
    stock: Sequence[Sequence[float]],
    radius: float,
    cell: float = ENGAGEMENT_CELL_MM,
    tops: Sequence[dict] = (),
    rate: float = _RATE_MM,
    shank: tuple[float, float, float] | None = None,
) -> list[Engagement]:
    """Cut the box ``stock`` ((x0, x1), (y0, y1), (z0, z1), its top z1) with a
    flat end mill of ``radius``, every move in order (rapids too, so the
    stock stays true), on a height field of ``cell`` squares, and return one
    :class:`Engagement` per feed move. Each of ``tops`` (an ``x`` × ``y``
    rectangle and its ``z_top``, a later one over an earlier) sets the
    stock's top there instead: a weldment's pieces standing at their own
    heights, none over z1. Each removed cell is placed along the
    move where its leading edge reached it (a line's offset from its path,
    an arc's from its circle, G17 only); the radial engagement is the most
    over any ``rate`` of travel (a coarse ``cell`` wants a longer one: its
    count per stretch is noisier). With ``shank`` (its radius, the flute
    length under it, and how far past its surface it looks) each move also
    measures its ``shank_gap`` before it cuts: the stock standing more than
    the flute length over the cutter's end, which only the shank can meet."""
    import numpy as np

    (x0, x1), (y0, y1), (_z0, top) = stock
    reach = radius if shank is None else max(radius, shank[0] + shank[2])
    nx, ny = max(1, round((x1 - x0) / cell)), max(1, round((y1 - y0) / cell))
    dx_cell, dy_cell = (x1 - x0) / nx, (y1 - y0) / ny
    xs = x0 + (np.arange(nx) + 0.5) * dx_cell
    ys = y0 + (np.arange(ny) + 0.5) * dy_cell
    height = np.full((nx, ny), float(top))
    for piece in tops:
        if piece["z_top"] > top:
            raise ValueError(f"a stock top at Z{piece['z_top']:.3f} stands over the stock's Z{top:.3f}")
        (px0, px1), (py0, py1) = piece["x"], piece["y"]
        height[np.ix_((xs >= px0) & (xs <= px1), (ys >= py0) & (ys <= py1))] = piece["z_top"]
    area = dx_cell * dy_cell
    r2_limit = radius * radius * (1.0 - 1e-12)
    result: list[Engagement] = []
    for index, m in enumerate(program.moves):
        if m.start == m.end and m.centre is None:
            continue
        arc = m.centre is not None and m.plane == 17 and m.motion is not Motion.RAPID
        points = [m.start, *(_xy_points(m, _PIECE_MM) if arc else _pieces(m))]
        removed_x: list = []
        removed_y: list = []
        axial = 0.0
        nearest = math.inf
        for a, b in zip(points, points[1:]):
            z = min(a[2], b[2])
            if z >= top - _TOL_MM:
                continue
            i = np.nonzero((xs >= min(a[0], b[0]) - reach) & (xs <= max(a[0], b[0]) + reach))[0]
            j = np.nonzero((ys >= min(a[1], b[1]) - reach) & (ys <= max(a[1], b[1]) + reach))[0]
            if not len(i) or not len(j):
                continue
            gx, gy = np.meshgrid(xs[i], ys[j], indexing="ij")
            dx, dy = b[0] - a[0], b[1] - a[1]
            span = dx * dx + dy * dy
            t = np.clip(((gx - a[0]) * dx + (gy - a[1]) * dy) / span, 0.0, 1.0) if span > 0 else 0.0
            d2 = (gx - a[0] - t * dx) ** 2 + (gy - a[1] - t * dy) ** 2
            inside = d2 < r2_limit
            window = height[i[0]:i[-1] + 1, j[0]:j[-1] + 1]
            if shank is not None:
                over = window > z + shank[1] + _TOL_MM
                if over.any():
                    nearest = min(nearest, float(np.sqrt(d2[over].min())))
            cut = inside & (window > z + _TOL_MM)
            if cut.any():
                axial = max(axial, float((window[cut] - z).max()))
                removed_x.append(gx[cut])
                removed_y.append(gy[cut])
                window[cut] = z
        if m.motion is Motion.RAPID:
            continue
        gap = nearest - shank[0] if shank is not None and nearest <= reach else math.inf
        if not removed_x:
            result.append(Engagement(index, m, 0.0, 0.0, "", gap))
            continue
        rx, ry = np.concatenate(removed_x), np.concatenate(removed_y)
        if arc:
            a_, b_, r_arc, begin, sweep = m._arc()
            cx, cy = m.centre[a_], m.centre[b_]
            rho = np.hypot(rx - cx, ry - cy)
            outward = rho - r_arc
            sense = -1.0 if m.motion is Motion.ARC_CW else 1.0
            turned = (sense * (np.arctan2(ry - cy, rx - cx) - begin)) % (2 * math.pi)
            # Cells behind the start come out just under a full turn.
            turned = np.where(turned > (sweep + 2 * math.pi) / 2, turned - 2 * math.pi, turned)
            # The cutter centre first comes within the radius of a cell this
            # far (radians) before the cell's own angle.
            lead = np.arccos(np.clip((rho**2 + r_arc**2 - radius**2) / (2 * np.maximum(rho, 1e-9) * r_arc), -1.0, 1.0))
            # Per mm along the removed band's mean radius: an annular band w
            # wide (a side cut, a slot) then reads w.
            contact = max(r_arc + float(outward.mean()), cell)
            n = max(1, math.ceil(r_arc * sweep / rate - 1e-9))
            per_bin = contact * sweep / n
            half_angle = (dx_cell + dy_cell) / (4.0 * contact)
            counts = _bin_counts(turned - lead, sweep, n, half_angle, half_angle)
            # Moving clockwise, the left of travel is outward of the circle.
            offset = outward if m.motion is Motion.ARC_CW else -outward
        else:
            dx, dy = m.end[0] - m.start[0], m.end[1] - m.start[1]
            length = math.hypot(dx, dy)
            if length < _TOL_MM:  # a plunge: what it removed, its span along X
                span = float(rx.max() - rx.min()) + cell
                result.append(Engagement(index, m, span, axial, "both", gap))
                continue
            along = ((rx - m.start[0]) * dx + (ry - m.start[1]) * dy) / length
            offset = ((rx - m.start[0]) * -dy + (ry - m.start[1]) * dx) / length
            reached = along - np.sqrt(np.clip(radius**2 - offset**2, 0.0, None))
            n = max(1, math.ceil(length / rate - 1e-9))
            per_bin = length / n
            counts = _bin_counts(
                reached, length, n, dx_cell * abs(dx) / (2.0 * length), dy_cell * abs(dy) / (2.0 * length)
            )
        radial = float(counts.max() * area / per_bin)
        centroid = float(offset.mean())
        side = "climb" if centroid < -cell else ("conventional" if centroid > cell else "both")
        result.append(Engagement(index, m, radial, axial, side, gap))
    return result


def _pieces(m: Move) -> list[tuple[float, ...]]:
    """A line's end, or for a ramp (XY and Z both changing) its points every
    ``_PIECE_MM``: each piece then cuts at its lower end's Z."""
    if _close(m.start[2], m.end[2]) or math.dist(m.start[:2], m.end[:2]) < _TOL_MM:
        return [m.end]
    n = max(1, math.ceil(m.length / _PIECE_MM))
    return [tuple(s + (e - s) * k / n for s, e in zip(m.start, m.end)) for k in range(1, n + 1)]


def check_engagement(
    program: Program,
    stock: Sequence[Sequence[float]],
    radius: float,
    max_radial: float | None,
    z: float | Sequence[float] | None = None,
    window: Sequence[Sequence[float]] | None = None,
    min_length: float = 0.0,
    cut: str | None = None,
    cell: float = ENGAGEMENT_CELL_MM,
    max_axial: float | None = None,
    tops: Sequence[dict] = (),
    rate: float = _RATE_MM,
    plunge_feed: float | None = None,
    opening_radial: float | None = None,
    max_plunge: float | None = None,
    wide_feed: float | None = None,
    cuts: Sequence[Sequence[float]] = (),
    lead_ins: Sequence[Sequence[float]] = (),
) -> list[Finding]:
    """The passes a plan declares a radial width for meet no more stock than
    that: the program cuts the box ``stock`` (:func:`engagements`, with its
    ``tops`` and ``rate``), and every
    feed move selected (both ends at ``z``, or at one of several, when given, both ends' XY inside
    ``window`` ((x0, x1), (y0, y1)) when given, at least ``min_length`` long)
    meets at most ``max_radial`` across its travel (unless None) and at most
    ``max_axial`` of stock depth (when given: a level's depth, which a pass
    through stock some earlier level left standing exceeds), each to within
    one ``cell``; with ``plunge_feed``, every selected plunge (a straight
    descending feed move along Z alone: a helix, a G2/G3 ending over its
    start, is a ramp) that meets stock runs at most that feed: a
    plunge that enters stock some earlier cut was to clear first is met
    at the side-cutting feed otherwise;
    with ``opening_radial``, a level's opening pass (the first feed move at
    its Z to meet stock, both ends at that Z: a pocket's first slot, a
    face's first row, whose overhang the holding bounds) may meet up to that
    instead of ``max_radial``, every later pass at that Z at most
    ``max_radial``: a row that meets more than the declared width after the
    level is open met stock an earlier row left; with ``wide_feed``, a move
    may meet more than its width limit when it runs at most that feed (the
    cutter's full-width setting); with ``cuts``, each (depth, width) the
    plan declares, every pass fits one of them in both (a plunge, or the
    level step into a bore's wall ending at one of ``lead_ins``, each its
    (x, y) and the most it steps: in depth); with ``max_plunge``, no
    selected plunge meets more than that depth of stock (0: every descent
    into stock is a ramp or a helix, or enters from the air beside it);
    with ``cut`` (``"conventional"``/``"climb"``, declared as on
    :func:`check_side_passes`) every one that meets stock meets it the
    declared way: on the cutter's left for conventional under M3, on its
    right for climb (M4 the reverse); one that meets stock on both sides
    (a slot, a plunge) or with the spindle stopped fails. Stations alone
    cannot show this: what a pass meets depends on what every earlier move
    left, at the part's edges too."""
    if cut not in (None, *CUT_DIRECTIONS):
        raise ValueError(f"cut {cut!r} is not one of {CUT_DIRECTIONS}")
    (wx0, wx1), (wy0, wy1) = window if window is not None else ((-math.inf, math.inf),) * 2

    def selected(m: Move) -> bool:
        return (
            (z is None or any(_close(m.start[2], v) and _close(m.end[2], v) for v in (z if isinstance(z, Sequence) else (z,))))
            and all(wx0 - _TOL_MM <= p[0] <= wx1 + _TOL_MM and wy0 - _TOL_MM <= p[1] <= wy1 + _TOL_MM for p in (m.start, m.end))
            and m.length >= min_length
        )

    found = engagements(program, stock, radius, cell, tops, rate)
    opening: set[int] = set()
    if opening_radial is not None:
        open_at: set[int] = set()
        for e in found:
            m = e.move
            if e.axial > 0.0 and m.centre is None and _close(m.start[2], m.end[2]):
                level = round(m.end[2] / _TOL_MM)
                if level not in open_at:
                    open_at.add(level)
                    opening.add(e.index)
    chosen = [e for e in found if selected(e.move)]
    if not chosen:
        return [Finding(program.name, "engagement", f"no feed move at Z {z} in {window} at least {min_length} long")]
    findings = []
    for e in chosen:
        m = e.move
        where = f"X{m.start[0]:.3f} Y{m.start[1]:.3f} -> X{m.end[0]:.3f} Y{m.end[1]:.3f} Z{m.end[2]:.3f}"
        limit = opening_radial if e.index in opening else max_radial
        slowed = wide_feed is not None and m.feed is not None and m.feed <= wide_feed + _TOL_MM
        if limit is not None and e.radial > limit + cell and not slowed:
            findings.append(Finding(program.name, "engagement", f"{where} meets {e.radial:.3f} radial > {limit:.3f}"))
        travel = math.dist(m.start[:2], m.end[:2])
        depth_only = m.motion is Motion.LINEAR and (travel < _TOL_MM or (
            abs(m.end[2] - m.start[2]) < _TOL_MM
            and any(math.dist(m.end[:2], (x, y)) < _TOL_MM and travel <= most + _TOL_MM for x, y, most in lead_ins)
        ))
        # A short ramp's stock over its travel can average wider than the cutter.
        width = 0.0 if depth_only else min(e.radial, 2 * radius)
        if cuts and not any(e.axial <= a + cell and width <= w + cell for a, w in cuts):
            findings.append(Finding(
                program.name, "engagement", f"{where} meets {e.axial:.3f} deep x {e.radial:.3f} wide, over every declared cut"
            ))
        if max_axial is not None and e.axial > max_axial + cell:
            findings.append(Finding(program.name, "engagement", f"{where} meets {e.axial:.3f} deep > {max_axial:.3f}"))
        plunging = (
            m.motion is Motion.LINEAR and math.dist(m.start[:2], m.end[:2]) < _TOL_MM and m.end[2] < m.start[2] - _TOL_MM
        )
        if plunge_feed is not None and plunging and e.axial > 0.0 and (m.feed or 0.0) > plunge_feed + _TOL_MM:
            findings.append(Finding(
                program.name, "engagement",
                f"{where}: plunges {e.axial:.3f} into stock at F{m.feed:.1f}, over the plunge feed {plunge_feed:.1f}",
            ))
        if max_plunge is not None and plunging and e.axial > max_plunge + _TOL_MM:
            findings.append(Finding(
                program.name, "engagement",
                f"{where}: plunges {e.axial:.3f} into stock, over {max_plunge:.3f} (ramp, helix or enter from the air)",
            ))
        if cut is None or not e.side:
            continue
        if m.spindle == 0:
            findings.append(Finding(program.name, "engagement", f"{where}: spindle stopped (no M3/M4 in force), declared {cut}"))
        elif e.side == "both":
            findings.append(Finding(program.name, "engagement", f"{where} meets stock on both sides, declared {cut}"))
        else:
            # engagements() reads the side for a clockwise (M3) cutter; M4 swaps it.
            ran = e.side if m.spindle > 0 else CUT_DIRECTIONS[1 - CUT_DIRECTIONS.index(e.side)]
            if ran != cut:
                findings.append(Finding(
                    program.name, "engagement",
                    f"{where} cuts {ran} under M{3 if m.spindle > 0 else 4}, declared {cut}",
                ))
    return findings


def check_shank(
    program: Program,
    stock: Sequence[Sequence[float]],
    radius: float,
    shank_radius: float,
    flute_length: float,
    min_clear: float,
    cell: float = ENGAGEMENT_CELL_MM,
    tops: Sequence[dict] = (),
) -> list[Finding]:
    """No feed move's shank passes nearer than ``min_clear`` to stock standing
    above its flutes: the program cuts the box ``stock`` (:func:`engagements`,
    with its ``tops``) with the cutter at ``radius`` and the shank at
    ``shank_radius`` over ``flute_length`` of flute. Give the cutter its
    smallest radius and the shank its largest (the tool's record): a wall the
    flutes finished then stands where the smallest cutter leaves it, and the
    shank is as wide as it comes. The gap is read on the cell centres, which
    stand up to a cell's diagonal beyond the stock's true edge, so each gap
    is taken that much nearer. A box no feed move cuts is a finding: it
    missed the program."""
    slack = cell * math.sqrt(2.0)
    # The shank looks a cell past the gap that fails, so every failing gap is measured.
    found = engagements(program, stock, radius, cell, tops, shank=(shank_radius, flute_length, min_clear + slack + cell))
    if not any(e.axial > 0.0 for e in found):
        return [Finding(program.name, "shank", f"no feed move cuts the stock {stock}")]
    findings = []
    for e in found:
        if e.shank_gap - slack < min_clear:
            m = e.move
            findings.append(Finding(
                program.name, "shank",
                f"X{m.start[0]:.3f} Y{m.start[1]:.3f} -> X{m.end[0]:.3f} Y{m.end[1]:.3f} Z{m.end[2]:.3f}: "
                f"the shank passes {e.shank_gap - slack:.4f} from stock above the flutes, under {min_clear:.4f}",
            ))
    return findings


# --- workholding -----------------------------------------------------------------
#
# A setup's workholding as solids in its program's frame: each a ``name``, a
# ``z`` band (lo, hi; ``None`` for no bound) and one footprint: ``x`` and
# ``y`` ranges (a box), a ``centre`` and ``radius`` (an upright cylinder), or
# a convex polygon's ``points``. The tool is an upright stack over the
# programmed point (an end mill's end, a drill's point): the cutter
# (``radius``) up to ``reach`` above it, then the holder (``holder_radius``:
# the collet, chuck or spindle nose round it) above that, and with a
# ``collar`` (its radius and its underside's height over the programmed
# point: the quill's collar round the spindle) that above its underside,
# each with no top.

# The fixture check samples each move at most this far apart along XY.
_FIXTURE_STEP_MM = 0.5


def _footprint_distance(solid: dict, x, y):
    """XY distance from each (``x``, ``y``) (arrays) to ``solid``'s footprint, 0 inside."""
    import numpy as np

    if "centre" in solid:
        return np.maximum(np.hypot(x - solid["centre"][0], y - solid["centre"][1]) - solid["radius"], 0.0)
    if "points" in solid:
        pts = solid["points"]
        pairs = list(zip(pts, [*pts[1:], pts[0]]))
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in pairs)
        inside = np.ones(np.shape(x), dtype=bool)
        best = np.full(np.shape(x), math.inf)
        for a, b in pairs:
            ex, ey = b[0] - a[0], b[1] - a[1]
            inside &= (ex * (y - a[1]) - ey * (x - a[0])) * area >= 0
            t = np.clip(((x - a[0]) * ex + (y - a[1]) * ey) / (ex * ex + ey * ey), 0.0, 1.0)
            best = np.minimum(best, np.hypot(x - a[0] - t * ex, y - a[1] - t * ey))
        return np.where(inside, 0.0, best)
    (x0, x1), (y0, y1) = solid["x"], solid["y"]
    return np.hypot(np.maximum(np.maximum(x0 - x, 0.0), x - x1), np.maximum(np.maximum(y0 - y, 0.0), y - y1))


def _section_samples(section: Program):
    """Every move of ``section`` sampled along XY (:data:`_FIXTURE_STEP_MM`):
    arrays of X, Y, the lowest and highest Z the tool's point passes between
    a sample and the one before it, whether the move is a rapid, and its line."""
    import numpy as np

    xs, ys, lows, highs, rapid, lines = [], [], [], [], [], []
    for m in section.moves:
        previous = m.start
        for point in _xy_points(m, _FIXTURE_STEP_MM):
            xs.append(point[0])
            ys.append(point[1])
            lows.append(min(previous[2], point[2]))
            highs.append(max(previous[2], point[2]))
            rapid.append(m.motion is Motion.RAPID)
            lines.append(m.line)
            previous = point
    return (np.array(xs), np.array(ys), np.array(lows), np.array(highs), np.array(rapid, dtype=bool), np.array(lines))


def vise_solids(
    jaw_width: float,
    jaw_height: float,
    across: float,
    parallel_height: float,
    parallel_length: float,
    parallel_thickness: float,
    x_centre: float = 0.0,
    jaw_depth: float = 50.8,
) -> list[dict]:
    """A vise's jaws, bed and parallels as workholding solids in the frame
    most vise setups use: X along the jaws (the jaws centred on
    ``x_centre``), Y0 the fixed jaw's face with +Y into it, the moving jaw's
    face ``across`` below, Z0 the parallels' top (the bed ``parallel_height``
    under it, the jaws' tops ``jaw_height`` over the bed). The pair of
    parallels stands against the jaws, centred on the jaws."""
    half, pl = jaw_width / 2, parallel_length / 2
    bed, jaw_top = -parallel_height, jaw_height - parallel_height
    xs = (x_centre - half, x_centre + half)
    return [
        {"name": "the fixed jaw", "x": xs, "y": (0.0, jaw_depth), "z": (bed, jaw_top)},
        {"name": "the moving jaw", "x": xs, "y": (-across - jaw_depth, -across), "z": (bed, jaw_top)},
        {"name": "the vise bed", "x": xs, "y": (-across, 0.0), "z": (None, bed)},
        {"name": "the fixed-jaw parallel", "x": (x_centre - pl, x_centre + pl), "y": (-parallel_thickness, 0.0),
         "z": (bed, 0.0)},
        {"name": "the moving-jaw parallel", "x": (x_centre - pl, x_centre + pl),
         "y": (-across, -across + parallel_thickness), "z": (bed, 0.0)},
    ]


def check_fixtures(
    program: Program,
    tools: Sequence[dict],
    solids: Sequence[dict] = (),
    clearance: float = 0.0,
    vise: dict | None = None,
) -> list[Finding]:
    """No move of the file, rapid or feed, brings its tool into the setup's
    workholding: each tool section ``k`` (:meth:`Program.tool_sections`) runs
    ``tools[k]`` ({``radius``, ``reach``, ``holder_radius``, and optionally
    ``collar``}: the stack
    above) past every one of ``solids`` (the module's workholding solids;
    with ``vise``, :func:`vise_solids` of it too). Any part of the tool
    overlapping a solid is a ``fixture`` finding (the solid, the lowest part
    of the tool in it, rapid or cut, and where): a row run past the part onto
    a clamp, a rapid under a clamp's top across it, a through cut into a
    block. A part passing a solid it does not overlap with less than
    ``clearance`` between them, over it or beside it, is a
    ``fixture_clearance`` finding."""
    import numpy as np

    sections = program.tool_sections()
    if len(sections) != len(tools):
        return [Finding(program.name, "fixture", f"{len(sections)} tool sections, {len(tools)} tools declared")]
    solids = [*solids, *(vise_solids(**vise) if vise else ())]
    hits: dict[tuple[str, str], list[str]] = {}
    thin: dict[tuple[str, str], tuple[int, float, int]] = {}
    for section, tool in zip(sections, tools):
        x, y, low, high, rapid, lines = _section_samples(section)
        if not len(x):
            continue
        r, reach, holder = tool["radius"], tool["reach"], tool["holder_radius"]
        for solid in solids:
            lo, hi = solid["z"]
            lo = -math.inf if lo is None else lo
            hi = math.inf if hi is None else hi
            d = _footprint_distance(solid, x, y)
            # Each part's air to the solid: across (XY) and along Z.
            parts = [
                ("cutter", d - r, np.maximum(low - hi, lo - high - reach)),
                ("holder", d - holder, low + reach - hi),
            ]
            if "collar" in tool:
                collar_radius, collar_over = tool["collar"]
                parts.append(("collar", d - collar_radius, low + collar_over - hi))
            # A point in the solid is reported once, by the lowest part in it.
            reported = np.zeros(np.shape(x), dtype=bool)
            for part, across, along in parts:
                overlap = (across < -_TOL_MM) & (along < -_TOL_MM)
                hit = overlap & ~reported
                reported |= overlap
                for kind, which in (("rapid", hit & rapid), ("cut", hit & ~rapid)):
                    for k in np.nonzero(which)[0]:
                        hits.setdefault((solid["name"], f"{kind}: {part}"), []).append(
                            f"line {lines[k]} X{x[k]:.3f} Y{y[k]:.3f} Z{low[k]:.3f}"
                        )
                if clearance <= 0.0:
                    continue
                gap = np.hypot(np.maximum(across, 0.0), np.maximum(along, 0.0))
                side = float(solid.get("side_clearance", clearance))
                top_cl = float(solid.get("top_clearance", clearance))
                if side == clearance and top_cl == clearance:
                    short = ~overlap & (gap < clearance - _TOL_MM)
                elif side <= 0.0 and top_cl <= 0.0:
                    short = np.zeros_like(overlap)
                elif side <= 0.0:
                    short = ~overlap & (across <= 0.0) & (along < top_cl - _TOL_MM)
                elif top_cl <= 0.0:
                    short = ~overlap & (along <= 0.0) & (across < side - _TOL_MM)
                else:
                    ax = np.maximum(across, 0.0) / side
                    az = np.maximum(along, 0.0) / top_cl
                    short = ~overlap & (np.hypot(ax, az) < 1.0 - _TOL_MM / max(side, top_cl))
                if short.any():
                    k = int(np.argmin(np.where(short, gap, math.inf)))
                    key = (solid["name"], part)
                    count, least, line = thin.get(key, (0, math.inf, 0))
                    if gap[k] < least:
                        least, line = float(gap[k]), int(lines[k])
                    thin[key] = (count + int(short.sum()), least, line)
    findings: list[Finding] = []
    for (name, what), items in hits.items():
        _report(findings, program.name, f"{what} into {name}", items, "fixture")
    for (name, part), (count, least, line) in thin.items():
        detail = (
            f"{count} {part} points within the {clearance:.3f} mm floor of {name}: "
            f"least {least:.3f} mm ({least / MM_PER_INCH:.3f} in) at line {line}"
        )
        findings.append(Finding(program.name, "fixture_clearance", detail))
    return findings


# The support check's height-field cell (mm).
SUPPORT_CELL_MM = 0.25
# A support's seat agrees with its plane to this.
_SEAT_TOL_MM = 0.01


def check_supports(
    program: Program, tools: Sequence[dict], supports: Sequence[dict], cell: float = SUPPORT_CELL_MM
) -> list[Finding]:
    """What this file leaves where a later run's supports stand: the part
    still seats on them at the height that run assumes. Each tool section
    ``k`` cuts with ``tools[k]`` ({``radius``, ``shape``: ``"flat"`` or
    ``"ball"``}). Each of ``supports`` is a support's top mapped into this
    file's frame: ``x`` and ``y`` ranges (where it meets the part's face),
    the face's height ``top`` before this file, the ``plane`` the later run
    takes it at, the coordinate it runs ``along`` (0 X, 1 Y) and its
    ``min_contact_mm``. The part bears on the highest metal the file leaves
    over the support (its seat): a seat off the plane is a ``support``
    finding (the later run's zero is off by that much), and so is a seat
    that bears for less than ``min_contact_mm`` along either half of the
    support (it rocks)."""
    import numpy as np

    sections = program.tool_sections()
    if len(sections) != len(tools):
        return [Finding(program.name, "support", f"{len(sections)} tool sections, {len(tools)} tools declared")]
    findings: list[Finding] = []
    for support in supports:
        (x0, x1), (y0, y1) = support["x"], support["y"]
        nx, ny = max(1, round((x1 - x0) / cell)), max(1, round((y1 - y0) / cell))
        xs = x0 + (np.arange(nx) + 0.5) * (x1 - x0) / nx
        ys = y0 + (np.arange(ny) + 0.5) * (y1 - y0) / ny
        height = np.full((nx, ny), float(support["top"]))
        for section, tool in zip(sections, tools):
            r, ball = tool["radius"], tool["shape"] == "ball"
            for m in section.cutting:
                arc = m.centre is not None and m.plane == 17
                points = [m.start, *(_xy_points(m, _PIECE_MM) if arc else _pieces(m))]
                for a, b in zip(points, points[1:]):
                    z = min(a[2], b[2])
                    if z >= support["top"] - _TOL_MM:
                        continue
                    i = np.nonzero((xs >= min(a[0], b[0]) - r) & (xs <= max(a[0], b[0]) + r))[0]
                    j = np.nonzero((ys >= min(a[1], b[1]) - r) & (ys <= max(a[1], b[1]) + r))[0]
                    if not len(i) or not len(j):
                        continue
                    gx, gy = np.meshgrid(xs[i], ys[j], indexing="ij")
                    dx, dy = b[0] - a[0], b[1] - a[1]
                    span = dx * dx + dy * dy
                    t = np.clip(((gx - a[0]) * dx + (gy - a[1]) * dy) / span, 0.0, 1.0) if span > 0 else 0.0
                    d2 = (gx - a[0] - t * dx) ** 2 + (gy - a[1] - t * dy) ** 2
                    inside = d2 < r * r
                    bottom = z + r - np.sqrt(np.clip(r * r - d2, 0.0, None)) if ball else np.full(d2.shape, z)
                    window = height[i[0]:i[-1] + 1, j[0]:j[-1] + 1]
                    np.minimum(window, np.where(inside, bottom, math.inf), out=window)
        name = support["name"]
        seat = float(height.max())
        if abs(seat - support["plane"]) > _SEAT_TOL_MM:
            way = "drops" if seat < support["plane"] else "stands"
            findings.append(Finding(
                program.name, "support",
                f"{name}: the part seats at Z{seat:.3f}, not the Z{support['plane']:.3f} the later run takes: it {way} "
                f"{abs(seat - support['plane']):.3f} mm ({abs(seat - support['plane']) / MM_PER_INCH:.3f} in)",
            ))
        along = support["along"]
        coords, step = (xs, (x1 - x0) / nx) if along == 0 else (ys, (y1 - y0) / ny)
        bearing = (height >= seat - _SEAT_TOL_MM).any(axis=1 - along)
        middle = (coords[0] + coords[-1]) / 2
        for half, mask in (("low", coords < middle), ("high", coords >= middle)):
            length = float(bearing[mask].sum() * step)
            if length < support["min_contact_mm"] - step:
                findings.append(Finding(
                    program.name, "support",
                    f"{name}: the part bears on {length:.2f} mm of the support's {half} half, under "
                    f"{support['min_contact_mm']:.2f} mm",
                ))
    return findings

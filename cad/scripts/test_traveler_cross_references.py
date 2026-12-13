"""A traveler's text names ops and NC programs that exist.

prechips numbers every op 10, 20, … in route order across the setups, so an
op added, deleted or moved renumbers every op after it, and a recipe that
splits a file renumbers the programs after it. The text that cites them is
written by hand. MHA-FR-02's traveler review r25 (2026-12-07) stopped on a
Programs row that still said ``fr-top-frame-01 to -22`` after the cross
holes' two files became four (the recipe posts 01-24), and on two steps that
sent the builder to Ops 560 and 580 for a probe that had moved to Ops 500
and 540.

- Every op a plan's printed text or picture names (``Op 500``, ``Ops 560
  and 580``, ``Ops 880–940``) is an op of that plan. A reference to another
  traveler's op (``MHA-MS-02's Op 30``, ``its own traveler's Op 30``) is
  not checked.
- Every program number a plan's printed text names for its own recipe
  (``fr-top-frame-22-cross-rear``, ``fr-top-frame-21 to -24``) is a program
  the recipe posts, and a "Programs" row that numbers the files lists
  exactly the recipe's programs.

Neither can tell that an existing op no longer does what the text says it
does: Ops 560 and 580 still existed. That reading stays the review's.
"""

from __future__ import annotations

import html
import re
import tomllib
from collections.abc import Iterator

import pytest

import _cam_programs
import _process_plans
from test_traveler_printed_text import ALL_PLANS, printed

# "Op 500", "Ops 560 and 580", "Ops 500/540", "Ops 880–940", "Op 70's".  A
# number after a separator is an op only when no decimal follows ("Op 70,
# 1.00 out").
OP_REFERENCE = re.compile(
    r"\bOps?\s+(\d+(?:\s*(?:,|/|and|or|to|through|-|–|&)\s*\d+(?![\d.]))*)"
)
_RANGE = re.compile(r"(\d+)\s*(?:-|–|to|through)\s*(\d+)")
# Another traveler's op: "MHA-MS-02's Op 30", "its own traveler's Op 30".
_FOREIGN = re.compile(r"(?:MHA-[A-Z]+-[\w-]+|traveler)['’]s\s*$")
_SVG_TEXT = re.compile(r"<text\b[^>]*>(.*?)</text>", re.DOTALL)
_TAG = re.compile(r"<[^<>]+>")


def op_numbers(plan: dict) -> set[int]:
    """The numbers prechips gives the plan's ops: 10 per op, in route order."""
    count = sum(len(setup.get("operations", ())) for setup in plan["setups"])
    return set(range(10, 10 * count + 1, 10))


def cited_ops(text: str) -> Iterator[int]:
    """Every op number ``text`` cites for its own traveler, a range's every
    op included and its endpoints as given (``Ops 880–935`` cites 935)."""
    for match in OP_REFERENCE.finditer(text):
        if _FOREIGN.search(text[: match.start()]):
            continue
        cited = match.group(1)
        for low, high in _RANGE.findall(cited):
            yield int(low)
            yield from range(int(low) + 10, int(high), 10)
            yield int(high)
        yield from (int(number) for number in re.findall(r"\d+", _RANGE.sub("", cited)))


_CITED_TOKEN = re.compile(r"(?<!\{)\{\{(setup|op)\.([^{}:.]+\.[^{}:]+)(?::d)?\}\}(?!\})")


def _resolve_local_text(text: str, numbers: dict[str, dict[str, int]]) -> str:
    return _process_plans.bind_ref_tokens(_CITED_TOKEN.sub("cited_ref", text), numbers)


def printed_texts(stem: str) -> Iterator[tuple[str, str]]:
    """The plan's printed strings and its pictures' text, with local
    ``{{setup.*}}`` / ``{{op.*}}`` tokens resolved and cross-plan citations masked."""
    path = _process_plans.plan_path(stem)
    plan = tomllib.loads(path.read_text(encoding="utf-8"))
    numbers = _process_plans.ref_numbers(plan, path)
    for where, text in printed(plan, stem):
        yield where, _resolve_local_text(text, numbers)
    for svg in sorted(path.parent.glob("diagrams/*.svg")):
        for text in _SVG_TEXT.findall(svg.read_text(encoding="utf-8")):
            yield f"diagrams/{svg.name}", _resolve_local_text(html.unescape(_TAG.sub("", text)), numbers)


def _plan(stem: str) -> dict:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_every_op_a_traveler_cites_exists(stem: str) -> None:
    ops = op_numbers(_plan(stem))
    dangling = [
        f"{where}: Op {number} (the ops run 10-{max(ops, default=0)})"
        for where, text in printed_texts(stem)
        for number in cited_ops(text)
        if number not in ops
    ]
    assert dangling == []


def _program_number(name: str) -> int:
    return int(re.search(r"-(\d\d)-", name).group(1))


def _slugs(stem: str) -> str:
    slugs = {name.replace("_", "-") for name in (stem, *_cam_programs.cam_parts(stem))}
    return "|".join(map(re.escape, sorted(slugs, key=len, reverse=True)))


def cited_programs(text: str, slugs: str) -> Iterator[tuple[str, int]]:
    """``(what the text says, program number)`` for each of its own recipe's
    programs ``text`` names: a full name or a bare ``<slug>-NN`` on its own,
    then each further number of a ``<slug>-NN to -MM`` range, or the one
    number of ``<slug>-NN and -MM``."""
    for match in re.finditer(rf"\b((?:{slugs})-(\d\d)(?:-[a-z0-9]+)*)(?:\s+(to|and)\s+-(\d\d)\b)?", text):
        name, low, joint, high = match.group(1), int(match.group(2)), match.group(3), match.group(4)
        yield name, low
        if joint == "to":
            yield from ((match.group(0), number) for number in range(low + 1, int(high) + 1))
        elif joint == "and":
            yield match.group(0), int(high)


@pytest.mark.parametrize("stem", _cam_programs.CAM_STEMS)
def test_every_program_a_traveler_names_is_posted(stem: str) -> None:
    names = set(_cam_programs.program_names(stem))
    posted = {_program_number(name) for name in names}
    slugs = _slugs(stem)
    wrong = []
    for where, text in printed_texts(stem):
        for said, number in cited_programs(text, slugs):
            full = re.fullmatch(rf"(?:{slugs})-\d\d-[a-z0-9-]+", said)
            if (full and said not in names) or number not in posted:
                wrong.append(f"{where}: {said!r} (the recipe posts {sorted(posted)})")
    assert wrong == []


def programs_row_numbers(row: str) -> set[int]:
    """The program numbers a "Programs" row lists: ``-NN``, ``NN-<what>``,
    ``-NN to -MM`` and ``-NN and -MM``; empty when it numbers none."""
    numbers: set[int] = set()
    for low, high in re.findall(r"(?<![\w.])-?(\d\d)(?:-[a-z][\w-]*)?\s+to\s+-(\d\d)\b", row):
        numbers.update(range(int(low), int(high) + 1))
    for after_dash, before_name in re.findall(r"(?:(?<=-)(\d\d)\b|\b(\d\d)(?=-[a-z]))", row):
        numbers.add(int(after_dash or before_name))
    return numbers


def _programs_rows() -> list[tuple[str, str]]:
    return [
        (stem, row[1])
        for stem in _cam_programs.CAM_STEMS
        for note in _plan(stem).get("notes", ())
        for row in note.get("rows", ())
        if row and row[0] == "Programs"
    ]


# The rows that number their files (sh_column_clamp's names a pattern, NN).
NUMBERED_ROWS = [(stem, row) for stem, row in _programs_rows() if programs_row_numbers(row)]


@pytest.mark.parametrize(("stem", "row"), NUMBERED_ROWS, ids=[stem for stem, _row in NUMBERED_ROWS])
def test_a_programs_row_lists_the_posted_files(stem: str, row: str) -> None:
    posted = {_program_number(name) for name in _cam_programs.program_names(stem)}
    listed = programs_row_numbers(row)
    assert listed == posted, f"{stem}: the row lists {sorted(listed)}, the recipe posts {sorted(posted)}"


def test_the_scans_reach_the_plans_that_number_their_files() -> None:
    assert len(NUMBERED_ROWS) >= 4
    assert sum(1 for stem in ALL_PLANS for _w, text in printed_texts(stem) for _n in cited_ops(text)) > 1000


@pytest.mark.parametrize(
    ("text", "ops"),
    [
        ("Ops 560 and 580 use it", [560, 580]),
        ("Ops 500/540 probe each boss", [500, 540]),
        ("as in Ops 880–910", [880, 890, 900, 910]),
        ("Ops 880–935, an endpoint off the 10s", [880, 890, 900, 910, 920, 930, 935]),
        ("Op 70, 1.00 out", [70]),
        ("Op 500's place", [500]),
        ("MHA-MS-02's Op 30 cuts it", []),
    ],
)
def test_an_op_citation_is_read(text: str, ops: list[int]) -> None:
    assert list(cited_ops(text)) == ops


@pytest.mark.parametrize(
    ("text", "cited"),
    [
        # A full name followed by a second number is still checked whole.
        ("fr-top-frame-22-cross-rear and -24", [("fr-top-frame-22-cross-rear", 22), ("fr-top-frame-22-cross-rear and -24", 24)]),
        # "and" names two files, not the files between them.
        ("fr-top-frame-21 and -24", [("fr-top-frame-21", 21), ("fr-top-frame-21 and -24", 24)]),
        ("fr-top-frame-21 to -23", [("fr-top-frame-21", 21), ("fr-top-frame-21 to -23", 22), ("fr-top-frame-21 to -23", 23)]),
    ],
)
def test_a_program_citation_is_read(text: str, cited: list[tuple[str, int]]) -> None:
    assert list(cited_programs(text, "fr-top-frame")) == cited


@pytest.mark.parametrize(
    ("row", "numbers"),
    [
        # MHA-FR-02's row before r26: the recipe posts 01-24.
        ("fr-top-frame-01 to -22, in the order of the setups; Setup 10's file -10 only parks the tap guide.", set(range(1, 23))),
        ("sm-summing-lever-01 to -10 the body, -11 to -31 the hand taps, -32 the end faces, -33 to -38 the inserts, -39 and -40 the slot floors.", set(range(1, 41))),
        ("12 teeth: 01-t12-hub, 02-t12-holes. Any wheel, only if Op 110 calls it: 07-bore-open.", {1, 2, 7}),
        ("An sh-column-clamp-NN file cuts any blank", set()),
    ],
)
def test_a_programs_row_is_read(row: str, numbers: set[int]) -> None:
    assert programs_row_numbers(row) == numbers

"""Every G-code word and console command a traveler prints is a code span.

Owner (Pedro, 2026-11-29): G-code, MDI and console commands and parameter
names are wrapped in backticks, which prechips (0.11.57 onward) prints
monospaced on a grey ground in every text field, so the operator reads what
to type apart from the prose around it. Outside backticks, no string prechips
prints from an enrolled plan or from the shop directory holds

- a G or M word: ``G10 L20 P1 Z.0020``, ``G0``, ``G54``, ``M6 T1``, ``M5``
  (a metric thread size, ``M8 x 1.25`` or "its M8 screw", is not an M word);
- a FluidNC console command: ``$H``, ``$#``;
- a ``cam:`` task name.

A whole command is one span (``G10 L20 P1 Z<the DRO Z + d>``, ``M6 T1``);
this test holds the words only. The walk follows the fields prechips prints;
identifier and data fields (``ref``, ``tool``, ``file``, a picture's ``alt``,
the checks' tables) are not printed. Picture ``<text>`` prints as typed, so
it takes no backticks and is not held to this.

Inside a span, a number the builder works out is ``<...>`` after its word's
letter (rule T12, #4009), never ``(...)``: FluidNC reads a parenthesis as a
comment, so ``G10 L20 P1 Z(the DRO Z + .0100)`` sent as printed is a valid
line with no Z word, while ``Z<...>`` is refused (``printed_text.
COMMENTED_VALUE``, which the render gate also applies to the sheet).
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterator

import pytest

import _process_plans
from printed_text import commented_value

CODE_SPAN = re.compile(r"`[^`\n]*`")
G_WORD = re.compile(r"(?<![\w$#-])G\d{1,2}(?:\.\d)?(?!\w|\.\d)")
M_WORD = re.compile(
    r"(?<![\w$#-])M\d{1,2}(?!\w|\.\d)(?!\s?[x×]\s?\d)"
    r"(?!\s+(?:[a-z-]+\s+){0,2}(?:screw|bolt|nut|thread|tap|washer|stud)s?\b)"
)
CONSOLE = re.compile(r"(?<![\w$])\$[A-Z#$]")
TASK = re.compile(r"(?<![\w-])cam:[a-z0-9_]+")
BARE = (G_WORD, M_WORD, CONSOLE, TASK)

# The sheet's own title prints as typed (no markup), like part and revision.
PLAN_TEXT = ("material", "stock", "note", "standing")
SETUP_TEXT = ("title", "holding", "datum")
ZERO_TEXT = ("offset", "x", "y", "z")
OPERATION_TEXT = ("instruction", "instruction_detailed", "feed", "inspection")


def _fields(record: dict, keys: tuple[str, ...], where: str) -> Iterator[tuple[str, str]]:
    for key in keys:
        if isinstance(record.get(key), str):
            yield f"{where}.{key}", record[key]


def _notes(blocks: list | dict, where: str) -> Iterator[tuple[str, str]]:
    named = blocks.items() if isinstance(blocks, dict) else enumerate(blocks)
    for name, block in named:
        at = f"{where}[{name}]"
        yield from _fields(block, ("title",), at)
        for i, item in enumerate(block.get("items", [])):
            yield f"{at}.items[{i}]", item
        for i, row in enumerate(block.get("rows", [])):
            for j, cell in enumerate(row):
                yield f"{at}.rows[{i}][{j}]", cell


def _record(record: dict, where: str) -> Iterator[tuple[str, str]]:
    """A tool or stock record's name and description, and a turning tool's
    holder and insert names."""
    yield from _fields(record, ("name", "description"), where)
    for part in ("holder", "insert"):
        if isinstance(record.get(part), dict):
            yield from _fields(record[part], ("name", "description"), f"{where}.{part}")


def plan_text(plan: dict, where: str) -> Iterator[tuple[str, str]]:
    """Each string prechips prints from a plan, with where it sits."""
    yield from _fields(plan, PLAN_TEXT, where)
    yield from _notes(plan.get("notes", []), f"{where}.notes")
    for i, tool in enumerate(plan.get("tools", [])):
        yield from _record(tool, f"{where}.tools[{i}]")
    for s, setup in enumerate(plan.get("setups", [])):
        at = f"{where}.setups[{s}]"
        yield from _fields(setup, SETUP_TEXT, at)
        yield from _fields(setup.get("zero", {}), ZERO_TEXT, f"{at}.zero")
        checks = setup.get("inspection", [])
        for i, check in enumerate([checks] if isinstance(checks, str) else checks):
            yield f"{at}.inspection[{i}]", check
        for o, operation in enumerate(setup.get("operations", [])):
            op = f"{at}.operations[{o}]"
            yield from _fields(operation, OPERATION_TEXT, op)
            for key in ("steps", "steps_detailed"):
                for i, step in enumerate(operation.get(key, [])):
                    yield f"{op}.{key}[{i}]", step["text"]
            table = operation.get("table", {})
            for i, column in enumerate(table.get("columns", [])):
                yield f"{op}.table.columns[{i}]", column
            for i, row in enumerate(table.get("rows", [])):
                for j, cell in enumerate(row):
                    yield f"{op}.table.rows[{i}][{j}]", cell


def shop_text(shop: dict, where: str) -> Iterator[tuple[str, str]]:
    """Each string prechips prints from the shop directory: tool and stock
    records, shared note blocks, and the standing page's intro and the
    pointer every ``standing = true`` traveler prints (its title prints as
    typed)."""
    for section in ("tools", "stock"):
        for key, record in shop.get(section, {}).items():
            if isinstance(record, dict):
                yield from _record(record, f"{where}.{section}.{key}")
    yield from _notes(shop.get("notes", {}), f"{where}.notes")
    yield from _fields(shop.get("standing", {}), ("intro", "pointer"), f"{where}.standing")


def findings(texts: Iterator[tuple[str, str]]) -> list[str]:
    found = []
    for where, text in texts:
        bare = CODE_SPAN.sub("", text)
        for pattern in BARE:
            found += [f"{where}: {m[0]!r} outside backticks" for m in pattern.finditer(bare)]
        found += [
            f"{where}: {span[0]!r} puts a number to work out in parentheses (a controller comment); write <...>"
            for span in CODE_SPAN.finditer(text)
            if commented_value(span[0])
        ]
    return found


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_printed_command_is_a_code_span(stem: str) -> None:
    path = _process_plans.plan_path(stem)
    plan = tomllib.loads(path.read_text(encoding="utf-8"))
    assert findings(plan_text(plan, stem)) == []


@pytest.mark.parametrize("path", _process_plans.shop_files(), ids=lambda p: p.name)
def test_every_printed_shop_command_is_a_code_span(path) -> None:
    shop = tomllib.loads(path.read_text(encoding="utf-8"))
    assert findings(shop_text(shop, path.name)) == []


def test_bare_commands_are_caught() -> None:
    plan = {
        "note": "Home (`$H`) once; never $# or G10 L2.",
        "tools": [{"description": "R8 arbor, M8 x 1.25 countersunk screw"}],
        "setups": [{
            "zero": {"offset": "G54", "z": "the plate's top (`G10 L20 P1 Z0`)"},
            "datum": "Program p-01 (cam:p). `G54`: X0 the left end.",
            "operations": [
                {"instruction": "Console M6 T1. Spindle stopped: `G10 L20 P1 Z.0020`; its M8 screw."},
                {"steps": [{"kind": "action", "text": "MDI G0 X.5000, then `M3 S600`."}]},
            ],
        }],
    }
    assert findings(plan_text(plan, "plan")) == [
        "plan.note: 'G10' outside backticks",
        "plan.note: '$#' outside backticks",
        "plan.setups[0].datum: 'cam:p' outside backticks",
        "plan.setups[0].zero.offset: 'G54' outside backticks",
        "plan.setups[0].operations[0].instruction: 'M6' outside backticks",
        "plan.setups[0].operations[1].steps[0]: 'G0' outside backticks",
    ]
    shop = {
        "standing": {"title": "G-code page", "intro": "Home ($H) first.", "pointer": "See `$H`."},
        "notes": {"mill": {"title": "Mill", "rows": [["Tool changes", "At an M6 the file stops."]]}},
        "tools": {"saw": {"name": "Saw", "description": "M8 x 1.25 screw; M3 spindle"}},
    }
    assert findings(shop_text(shop, "shop")) == [
        "shop.tools.saw.description: 'M3' outside backticks",
        "shop.notes[mill].rows[0][1]: 'M6' outside backticks",
        "shop.standing.intro: '$H' outside backticks",
    ]


def test_a_parenthesised_number_in_a_span_is_caught() -> None:
    plan = {
        "setups": [{
            "operations": [
                {"instruction": "Over: `G10 L20 P1 Z(the DRO Z + .0100)`; run it again (the file's first part)."},
                {"inspection": "Short: `G10 L20 P1 X−(R + .0549)`, then `G0 Y<half that reading>`, `G10 L20 P1 Z<L-(the reading − T)>` and `M0 (MSG, CHECK)`."},
            ],
        }],
    }
    assert findings(plan_text(plan, "plan")) == [
        "plan.setups[0].operations[0].instruction: '`G10 L20 P1 Z(the DRO Z + .0100)`' puts a number to work out"
        " in parentheses (a controller comment); write <...>",
        "plan.setups[0].operations[1].inspection: '`G10 L20 P1 X−(R + .0549)`' puts a number to work out"
        " in parentheses (a controller comment); write <...>",
    ]

"""No traveler op re-checks the stock's material against its tag or order.

Owner (Pedro, 2026-11-30): an op that checks the bar's tag or the order
against the drawing's material is redundant; the traveler's Stock/Material
line already names what the operator picks (rule T4 in
``cad/docs/traveler-guidelines.md``). This holds the phrasing of such an op
in every op's printed text; the Stock/Material line itself is not an op.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterator

import pytest

import _process_plans

MATERIAL_RECHECK = re.compile(
    r"\b(?:check|confirm|verify|compare)\b[^.:;]{0,40}"
    r"\b(?:tag|label|order|mill cert\w*|certificate)\b"
    r"|against the drawing's material",
    re.IGNORECASE,
)
OPERATION_TEXT = ("instruction", "instruction_detailed", "inspection")


def operation_text(plan: dict, where: str) -> Iterator[tuple[str, str]]:
    for s, setup in enumerate(plan.get("setups", [])):
        for o, operation in enumerate(setup.get("operations", [])):
            at = f"{where}.setups[{s}].operations[{o}]"
            for key in OPERATION_TEXT:
                if isinstance(operation.get(key), str):
                    yield f"{at}.{key}", operation[key]
            for key in ("steps", "steps_detailed"):
                for i, step in enumerate(operation.get(key, [])):
                    yield f"{at}.{key}[{i}]", step["text"]


def findings(plan: dict, where: str) -> list[str]:
    return [
        f"{at}: {m[0]!r}"
        for at, text in operation_text(plan, where)
        for m in MATERIAL_RECHECK.finditer(text)
    ]


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_no_op_rechecks_the_stock_material(stem: str) -> None:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    assert findings(plan, stem) == []


def test_material_rechecks_are_caught() -> None:
    plan = {"setups": [{"operations": [
        {"instruction": "Check the bar's tag: 1/4 in 1018 precision-ground round."},
        {"instruction": "Check the bar's tag or the order against the drawing's material: 4140."},
        {"steps": [{"text": "Verify the mill certificate reads 6061-T6."}]},
        {"instruction": "Tag the plug with the recorded bore; write it on a tag wired to it."},
        {"instruction": "Mike the bar before sawing: width .240–.260."},
        {"inspection": "H written on the block's tag."},
    ]}]}
    assert [f.split(":")[0] for f in findings(plan, "plan")] == [
        "plan.setups[0].operations[0].instruction",
        "plan.setups[0].operations[1].instruction",
        "plan.setups[0].operations[1].instruction",
        "plan.setups[0].operations[2].steps[0]",
    ]

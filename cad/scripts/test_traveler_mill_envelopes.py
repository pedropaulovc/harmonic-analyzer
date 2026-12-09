"""Every mill setup declares a measured machine-capacity envelope.

Issue #4264: setting ``envelope = "other"`` on a ``pm-30mv`` setup silences
prechips' mill-capacity checks (X/Y travel, Z headroom and Z reach). Every
setup whose ``machine_ref`` points to a shop machine with ``kind == "mill"``
must declare the six-field ``envelope`` table so prechips checks the real
stack on every build.
"""

from __future__ import annotations

import tomllib

import pytest

import _process_plans

ALL_PLANS = sorted(path.parent.name for path in _process_plans.PROCESS_ROOT.glob("*/plan.toml"))
REQUIRED_ENVELOPE_KEYS = frozenset(
    {
        "x_span_mm",
        "y_span_mm",
        "work_top_mm",
        "deepest_cut_mm",
        "longest_tool_mm",
        "shortest_tool_mm",
    }
)


def mill_machine_refs(shop: dict) -> set[str]:
    """Shop machine keys whose ``kind`` is ``"mill"``."""
    return {
        key
        for key, record in shop.get("machines", {}).items()
        if isinstance(record, dict) and record.get("kind") == "mill"
    }


def findings(document: dict, stem: str, mill_refs: set[str]) -> list[str]:
    """Return every mill setup in ``document`` lacking a complete ``envelope`` table."""
    found: list[str] = []
    for index, setup in enumerate(document.get("setups", []), 1):
        machine_ref = setup.get("machine_ref")
        if machine_ref not in mill_refs:
            continue
        envelope = setup.get("envelope")
        title = setup.get("title", "")
        where = f"{stem} Setup {index} ({title!r}, machine_ref={machine_ref!r})"
        if not isinstance(envelope, dict):
            found.append(f"{where}: envelope is {envelope!r}, expected a 6-field table")
            continue
        missing = sorted(REQUIRED_ENVELOPE_KEYS - set(envelope))
        if missing:
            found.append(f"{where}: envelope missing required keys {missing}")
    return found


def test_shop_declares_pm_30mv_as_a_mill() -> None:
    mill_refs = mill_machine_refs(_process_plans.load_shop())
    assert "pm-30mv" in mill_refs


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_every_mill_setup_declares_a_measured_envelope(stem: str) -> None:
    mill_refs = mill_machine_refs(_process_plans.load_shop())
    document = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    found = findings(document, stem, mill_refs)
    assert found == [], "\n".join(found)


def test_envelope_other_on_a_mill_setup_is_refused() -> None:
    mill_refs = {"pm-30mv"}
    document = {
        "setups": [
            {"title": "Mill cross hole", "machine_ref": "pm-30mv", "envelope": "other"},
        ]
    }
    found = findings(document, "synthetic", mill_refs)
    assert len(found) == 1
    assert "envelope is 'other'" in found[0]


def test_missing_or_incomplete_envelope_on_a_mill_setup_is_refused() -> None:
    mill_refs = {"pm-30mv"}
    document = {
        "setups": [
            {"title": "Missing", "machine_ref": "pm-30mv"},
            {
                "title": "Incomplete",
                "machine_ref": "pm-30mv",
                "envelope": {
                    "x_span_mm": 50.0,
                    "y_span_mm": 50.0,
                    "work_top_mm": 120.0,
                    "deepest_cut_mm": 100.0,
                    "longest_tool_mm": 100.0,
                },
            },
        ]
    }
    found = findings(document, "synthetic", mill_refs)
    assert len(found) == 2
    assert "envelope is None" in found[0]
    assert "shortest_tool_mm" in found[1]


def test_complete_mill_envelope_and_non_mill_setups_pass() -> None:
    mill_refs = {"pm-30mv"}
    document = {
        "setups": [
            {"title": "Bench", "envelope": "other"},
            {"title": "Lathe", "machine_ref": "pm-1127vf-lb", "envelope": "other"},
            {
                "title": "Mill",
                "machine_ref": "pm-30mv",
                "envelope": {
                    "x_span_mm": 50.0,
                    "y_span_mm": 50.0,
                    "work_top_mm": 120.0,
                    "deepest_cut_mm": 100.0,
                    "longest_tool_mm": 100.0,
                    "shortest_tool_mm": 40.0,
                },
            },
        ]
    }
    assert findings(document, "synthetic", mill_refs) == []

"""Every plan that breaks edges with the mini air chamfer tool names the blade
its material takes and a depth the tool sets (owner 2026-12-01; the tool's
manual, cad/config/shop-equipment/tools-hand.toml tools.air-chamfer-tool):
the C-type blades for steel (tools.air-chamfer-inserts-steel) on a steel
plan, the included non-ferrous blades on brass and aluminium, and a depth
inside the manual's C0.1-1.5 mm."""

from __future__ import annotations

import re
import tomllib

import pytest

import _process_plans
import _shop_equipment

TOOL = "air-chamfer-tool"
STEEL_BLADES = "air-chamfer-inserts-steel"
DEPTH = re.compile(r"air chamfer tool[^.]*?depth (\d+(?:\.\d+)?) mm")


def _plans() -> list[str]:
    stems = []
    for stem in _process_plans.TRAVELER_STEMS:
        plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
        if any(tool.get("ref") == TOOL for tool in plan.get("tools", [])):
            stems.append(stem)
    return stems


def air_chamfer_findings(plan_text: str, steel: bool, range_in: list[float]) -> list[str]:
    plan = tomllib.loads(plan_text)
    refs = {tool.get("ref") for tool in plan.get("tools", [])}
    found = []
    if steel and STEEL_BLADES not in refs:
        found.append(f"a steel plan without tools.{STEEL_BLADES}")
    if not steel and STEEL_BLADES in refs:
        found.append(f"a non-ferrous plan naming tools.{STEEL_BLADES}")
    for depth in DEPTH.findall(plan_text):
        inches = float(depth) / 25.4
        if not range_in[0] - 1e-9 <= inches <= range_in[1] + 1e-9:
            found.append(f"depth {depth} mm is outside the tool's C range")
    return found


@pytest.mark.parametrize("stem", _plans())
def test_every_air_chamfer_op_takes_its_materials_blade_and_range(stem: str) -> None:
    text = _process_plans.plan_path(stem).read_text(encoding="utf-8")
    plan = tomllib.loads(text)
    steel = "1018" in plan["material_key"] or "steel" in plan.get("material", "").lower()
    range_in = _shop_equipment.load()["tools"][TOOL]["chamfer_range_in"]
    assert air_chamfer_findings(text, steel, range_in) == []


def test_air_chamfer_findings_are_caught() -> None:
    plan = '[[tools]]\nid = "a"\nref = "air-chamfer-tool"\n[[setups]]\ninstruction = "the air chamfer tool (depth 2.0 mm)"\n'
    assert air_chamfer_findings(plan, True, [0.004, 0.059]) == [
        "a steel plan without tools.air-chamfer-inserts-steel",
        "depth 2.0 mm is outside the tool's C range",
    ]

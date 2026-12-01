"""Every plan that breaks edges with the mini air chamfer tool names the blade
its material takes and a depth the tool sets (owner 2026-12-01; the tool's
manual, cad/config/shop-equipment/tools-hand.toml tools.air-chamfer-tool):
the C-type blades for steel (tools.air-chamfer-inserts-steel) on a steel
plan (cad/process/shop/fluids.toml cutting_fluids.steel), the included
non-ferrous blades on brass and aluminium, and a depth inside the manual's
C0.1-1.5 mm."""

from __future__ import annotations

import re
import tomllib

import pytest

import _process_plans
import _shop_equipment

TOOL = "air-chamfer-tool"
STEEL_BLADES = "air-chamfer-inserts-steel"
DEPTH = re.compile(r"depth (?:to )?(\d+(?:\.\d+)?) mm")


def _plans() -> list[str]:
    stems = []
    for stem in _process_plans.TRAVELER_STEMS:
        plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
        if any(tool.get("ref") == TOOL for tool in plan.get("tools", [])):
            stems.append(stem)
    return stems


def _strings(node: object) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for value in node.values() for s in _strings(value)]
    if isinstance(node, list):
        return [s for value in node for s in _strings(value)]
    return []


def air_chamfer_findings(plan: dict, steel: bool, range_mm: list[float]) -> list[str]:
    refs = {tool.get("ref") for tool in plan.get("tools", [])}
    found = []
    if steel and STEEL_BLADES not in refs:
        found.append(f"a steel plan without tools.{STEEL_BLADES}")
    if not steel and STEEL_BLADES in refs:
        found.append(f"a non-ferrous plan naming tools.{STEEL_BLADES}")
    depths = [
        depth
        for text in _strings(plan.get("setups", []))
        if "air chamfer tool" in text
        for depth in DEPTH.findall(text)
    ]
    if not depths:
        found.append("no air chamfer depth set")
    for depth in depths:
        if not range_mm[0] <= float(depth) <= range_mm[1]:
            found.append(f"depth {depth} mm is outside the tool's C range")
    return found


@pytest.mark.parametrize("stem", _plans())
def test_every_air_chamfer_op_takes_its_materials_blade_and_range(stem: str) -> None:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    steel_keys = _process_plans.load_shop()["cutting_fluids"]["steel"]["materials"]
    steel = plan.get("material_key", "") in steel_keys
    range_mm = _shop_equipment.load()["tools"][TOOL]["chamfer_range_mm"]
    assert air_chamfer_findings(plan, steel, range_mm) == []


def test_air_chamfer_findings_are_caught() -> None:
    def plan(text: str, ref: str = TOOL) -> dict:
        return {"tools": [{"ref": ref}], "setups": [{"operations": [{"instruction": text}]}]}

    assert air_chamfer_findings(plan("the air chamfer tool, .010 max (set its depth to 2.0 mm)"), True, [0.1, 1.5]) == [
        "a steel plan without tools.air-chamfer-inserts-steel",
        "depth 2.0 mm is outside the tool's C range",
    ]
    assert air_chamfer_findings(plan("the air chamfer tool"), False, [0.1, 1.5]) == ["no air chamfer depth set"]
    assert air_chamfer_findings(plan("the air chamfer tool (depth 0.1 mm)"), False, [0.1, 1.5]) == []
    assert air_chamfer_findings(plan("the air chamfer tool (depth 1.5 mm)"), False, [0.1, 1.5]) == []

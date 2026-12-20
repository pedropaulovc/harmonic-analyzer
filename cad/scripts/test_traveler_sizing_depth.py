"""Every ``sizing = { kind = "band" }`` or ``{ kind = "ref" }`` operation declares ``depth_mm`` and uses a tool with ``flute_length_mm`` (#4267).

``prechips`` checks flute reach on a band- or ref-sized operation (a ref: a
hole printed at its tool's size, no band) only when the operation declares
``depth_mm``; omitting it silently skips the reach check. This contract holds
every enrolled process plan to declaring ``depth_mm`` on every such
operation, keeping it consistent with
``hole_depth_mm`` when both are present, and declaring ``flute_length_mm`` on
the tool that cuts it.
"""

from __future__ import annotations

import re
import tomllib

import pytest

import _process_plans

TEMPLATE_RE = re.compile(r"^\{\{(?:cad|process)\.\w+\}\}$")


def _valid_depth(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return value > 0
    if isinstance(value, str):
        return TEMPLATE_RE.fullmatch(value) is not None
    return False


def findings(plan: dict, shop_tools: dict[str, dict], where: str) -> list[str]:
    tool_by_id: dict[str, dict] = {}
    for entry in plan.get("tools", ()):
        if "id" not in entry:
            continue
        merged = dict(shop_tools.get(entry.get("ref", entry["id"]), {}))
        merged.update(entry)
        tool_by_id[entry["id"]] = merged

    found: list[str] = []
    for s_idx, setup in enumerate(plan.get("setups", ()), 1):
        for o_idx, operation in enumerate(setup.get("operations", ()), 1):
            sizing = operation.get("sizing")
            if not isinstance(sizing, dict) or sizing.get("kind") not in ("band", "ref"):
                continue
            at = f"{where} S{s_idx} op#{o_idx}"
            if "depth_mm" not in sizing:
                found.append(f"{at}: sizing = {{ kind = '{sizing['kind']}' }} omits depth_mm")
            else:
                depth = sizing["depth_mm"]
                if not _valid_depth(depth):
                    found.append(f"{at}: invalid sizing.depth_mm {depth!r}")
                elif "hole_depth_mm" in operation and operation["hole_depth_mm"] != depth:
                    found.append(
                        f"{at}: sizing.depth_mm {depth!r} differs from "
                        f"hole_depth_mm {operation['hole_depth_mm']!r}"
                    )
            tool_id = operation.get("tool")
            tool = tool_by_id.get(tool_id, {})
            flute = tool.get("flute_length_mm")
            if isinstance(flute, bool) or not isinstance(flute, (int, float)) or flute <= 0:
                found.append(
                    f"{at}: tool {tool_id!r} (ref={tool.get('ref', tool_id)!r}) "
                    "omits positive flute_length_mm"
                )
            if "reach_mm" in tool:
                reach = tool["reach_mm"]
                if not _valid_depth(reach):
                    found.append(f"{at}: tool {tool_id!r} invalid reach_mm {reach!r}")
                shank = tool.get("shank_diameter_mm")
                dia = tool.get("diameter_mm")
                if (
                    isinstance(shank, bool)
                    or not isinstance(shank, (int, float))
                    or shank <= 0
                    or isinstance(dia, bool)
                    or not isinstance(dia, (int, float))
                    or shank >= dia
                ):
                    found.append(
                        f"{at}: tool {tool_id!r} declares reach_mm without "
                        f"reduced shank_diameter_mm ({shank!r}) < diameter_mm ({dia!r})"
                    )
    return found


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_band_sizing_declares_depth_and_tool_flute_length(stem: str) -> None:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    shop_tools = _process_plans.load_shop()["tools"]
    assert findings(plan, shop_tools, stem) == []


def test_missing_or_invalid_band_depth_or_flute_is_caught() -> None:
    shop = {
        "drill-ok": {"diameter_mm": 4.0, "flute_length_mm": 50.0},
        "drill-no-flute": {"diameter_mm": 4.0},
    }
    plan = {
        "tools": [
            {"id": "d1", "ref": "drill-ok"},
            {"id": "d2", "ref": "drill-no-flute"},
        ],
        "setups": [
            {
                "operations": [
                    {
                        "tool": "d1",
                        "sizing": {"kind": "band", "band_mm": [3.9, 4.1]},
                    },
                    {
                        "tool": "d1",
                        "hole_depth_mm": 10.0,
                        "sizing": {"kind": "band", "band_mm": [3.9, 4.1], "depth_mm": 12.0},
                    },
                    {
                        "tool": "d1",
                        "sizing": {"kind": "band", "band_mm": [3.9, 4.1], "depth_mm": -1.0},
                    },
                    {
                        "tool": "d2",
                        "sizing": {"kind": "band", "band_mm": [3.9, 4.1], "depth_mm": "{{cad.run_mm}}"},
                    },
                    {
                        "tool": "d1",
                        "hole_depth_mm": "{{cad.run_mm}}",
                        "sizing": {"kind": "band", "band_mm": [3.9, 4.1], "depth_mm": "{{cad.run_mm}}"},
                    },
                    {
                        "tool": "d2",
                        "sizing": "other",
                    },
                ]
            }
        ],
    }
    result = findings(plan, shop, "demo")
    assert len(result) == 4, result
    assert "S1 op#1: sizing = { kind = 'band' } omits depth_mm" in result[0]
    assert "S1 op#2: sizing.depth_mm 12.0 differs from hole_depth_mm 10.0" in result[1]
    assert "S1 op#3: invalid sizing.depth_mm -1.0" in result[2]
    assert "S1 op#4: tool 'd2' (ref='drill-no-flute') omits positive flute_length_mm" in result[3]


def test_reduced_shank_reach_requires_valid_shank_and_flute() -> None:
    shop = {
        "reamer-reduced": {
            "diameter_mm": 11.1379,
            "flute_length_mm": 44.45,
            "shank_diameter_mm": 9.4742,
        },
        "reamer-full-shank": {
            "diameter_mm": 11.1379,
            "flute_length_mm": 44.45,
            "shank_diameter_mm": 11.1379,
        },
    }
    good = {
        "tools": [{"id": "r1", "ref": "reamer-reduced", "reach_mm": "{{process.proj_mm}}"}],
        "setups": [{"operations": [{
            "tool": "r1",
            "sizing": {"kind": "band", "band_mm": [11.13, 11.15], "depth_mm": 72.0},
        }]}],
    }
    assert findings(good, shop, "good") == []

    bad = {
        "tools": [{"id": "r2", "ref": "reamer-full-shank", "reach_mm": 100.0}],
        "setups": [{"operations": [{
            "tool": "r2",
            "sizing": {"kind": "band", "band_mm": [11.13, 11.15], "depth_mm": 72.0},
        }]}],
    }
    result = findings(bad, shop, "bad")
    assert len(result) == 1 and "without reduced shank_diameter_mm" in result[0], result

"""Cross-check traveler plans against CAM recipes: program names, M6 tools,
manual spindle speeds, and M0 stops (#3061).

Deterministic handoff checks between ``cad/process/<stem>/plan.toml`` and
``cad/process/<stem>/cam.py`` for every stem in ``_cam_programs.CAM_STEMS``,
running seat-free and FreeCAD-free inside ``check:recipe``. (The posted
``.nc`` handoff check runs beside them in ``cam_nc.handoff_findings``.)
"""

from __future__ import annotations

import ast
from pathlib import Path
import re
import tomllib
from types import ModuleType
from typing import Any

import pytest

import _cam_programs
import _process_plans

# Program name pattern: <slug>-<NN>-<what-it-cuts>
_PROG_RE = re.compile(r"\b([a-z][a-z0-9]*(?:-[a-z0-9]+)*)-(\d\d)-([a-z0-9]+(?:-[a-z0-9]+)*)\b")
# Program range in prose:
#   "<slug>-<N1>-<s1> through/to/– <slug>-<N2>-<s2>"
#   "<slug>-<N1>-<s1> through/to/– -<N2>-<s2>"
_PROG_RANGE_RE = re.compile(
    r"\b([a-z][a-z0-9]*(?:-[a-z0-9]+)*)-(\d\d)-[a-z0-9]+(?:-[a-z0-9]+)*"
    r"\s*(?:[–—-]|\b(?:to|through)\b)\s*"
    r"(?:\1-|-)?(\d\d)-[a-z0-9]+(?:-[a-z0-9]+)*\b",
    re.IGNORECASE,
)
# Shorthand numeric range after naming a program in the same string: "-12 to -30"
_SHORT_NUM_RANGE_RE = re.compile(
    r"(?<![a-z0-9])-(\d\d)\s*(?:[–—-]|\b(?:to|through)\b)\s*-(\d\d)(?![a-z0-9-])",
    re.IGNORECASE,
)
_RUN_PROG_RE = re.compile(r"\b[Rr]un\s+([a-z][a-z0-9]*(?:-[a-z0-9]+)*-\d\d-[a-z0-9]+(?:-[a-z0-9]+)*)\b")
_M6_RE = re.compile(r"\bM6\s+T(\d+)\b")
_M0_RE = re.compile(r"\bM0\b")
_STOP_MENTION_RE = re.compile(
    r"\bM0\b|\bAt\s+(?:its|the\s+file['’]s|each\s+file['’]s)\s+stop\b|\bstops\s+for\b|\bpauses?\b",
    re.IGNORECASE,
)
_SET_RPM_RE = re.compile(r"\bset\s+(\d{2,5})\b(?!\s*(?:in|mm|deg|°|to\b))", re.IGNORECASE)
_PROBE_TOOL = 99


def _all_strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _all_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _all_strings(v)]
    return []


def _op_primary_text(op: dict[str, Any]) -> str:
    if isinstance(op.get("instruction"), str):
        return op["instruction"]
    return "\n".join(
        step["text"]
        for step in op.get("steps", ())
        if isinstance(step, dict) and isinstance(step.get("text"), str)
    )


def _op_all_text(op: dict[str, Any]) -> str:
    parts = [op[k] for k in ("instruction", "instruction_detailed") if isinstance(op.get(k), str)]
    parts += [
        step["text"]
        for step in op.get("steps", ())
        if isinstance(step, dict) and isinstance(step.get("text"), str)
    ]
    return "\n".join(parts)


def _recipe_tool_map(recipe: ModuleType, plan: dict[str, Any] | None = None) -> dict[int, set[str]]:
    """Map 1-based tool number -> set of valid plan tool IDs in ``recipe``,
    honouring explicit ``tool['number']`` and ``plan['tools']`` ordering."""
    plan_tools = [
        t for t in (plan or {}).get("tools", ()) if isinstance(t, dict) and isinstance(t.get("id"), str)
    ]
    if hasattr(recipe, "CAM_TOOLS"):
        allowed_ids = tuple(recipe.CAM_TOOLS)
    else:
        allowed_ids = tuple(
            dict.fromkeys((*getattr(recipe, "FRONT_TOOLS", ()), *getattr(recipe, "BACK_TOOLS", ())))
        )
    allowed_set = set(allowed_ids)

    # Explicit per-tool numbers in plan.toml (e.g. sh_column_clamp).
    explicit = [t for t in plan_tools if "number" in t and (not allowed_set or t["id"] in allowed_set)]
    if explicit:
        mapping: dict[int, set[str]] = {}
        for tool in explicit:
            mapping.setdefault(int(tool["number"]), set()).add(tool["id"])
        return mapping

    # Recipes filter plan["tools"] in plan order by membership in CAM_TOOLS.
    ordered = [t["id"] for t in plan_tools if t["id"] in allowed_set] if plan_tools else list(allowed_ids)
    if not ordered:
        ordered = list(allowed_ids)

    # Explicit override used by pd_transgear_feed_pinion (cutter=T1, endmill=ENDMILL_NUMBER=T2).
    if hasattr(recipe, "ENDMILL_NUMBER") and "endmill" in ordered:
        endmill_n = int(recipe.ENDMILL_NUMBER)
        others = [t for t in ordered if t != "endmill"]
        mapping = {endmill_n: {"endmill"}}
        next_n = 1
        for tool_id in others:
            while next_n == endmill_n:
                next_n += 1
            mapping[next_n] = {tool_id}
            next_n += 1
        return mapping
    return {i: {tool_id} for i, tool_id in enumerate(ordered, 1)}


def _recipe_emits_m0(recipe_path: Path) -> bool:
    """True when ``cam.py`` contains an ``M0`` G-code string literal (not a comment/docstring)."""
    tree = ast.parse(recipe_path.read_text(encoding="utf-8"))
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                docstrings.add(id(node.body[0].value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            for line in node.value.splitlines():
                stripped = line.strip()
                if stripped == "M0" or re.match(r"^M0(?:\s|\(|;|$)", stripped):
                    return True
    return False


def program_name_findings(
    stem: str, plan: dict[str, Any], programs: tuple[str, ...], slugs: set[str]
) -> list[str]:
    """Every program name cited in ``plan`` exists in ``programs``, and every
    program in ``programs`` is referenced by ``plan`` (directly, by range, or by
    its ``NN-<suffix>`` short form)."""
    prog_set = set(programs)
    texts = _all_strings(plan)
    findings: list[str] = []
    referenced: set[str] = set()
    range_covered: set[tuple[str, int]] = set()
    short_covered: set[str] = set()

    for text in texts:
        seen_slugs_in_text: set[str] = set()
        for match in _PROG_RE.finditer(text):
            slug, num_s, suffix = match.groups()
            if slug not in slugs:
                continue
            seen_slugs_in_text.add(slug)
            full = f"{slug}-{num_s}-{suffix}"
            if full not in prog_set:
                findings.append(f"{stem}: plan references unknown program {full!r}")
            else:
                referenced.add(full)
        for rm in _PROG_RANGE_RE.finditer(text):
            slug, lo_s, hi_s = rm.groups()
            if slug in slugs:
                lo, hi = int(lo_s), int(hi_s)
                if lo <= hi:
                    for n in range(lo, hi + 1):
                        range_covered.add((slug, n))
        if len(seen_slugs_in_text) == 1:
            (only_slug,) = seen_slugs_in_text
            for srm in _SHORT_NUM_RANGE_RE.finditer(text):
                lo, hi = int(srm.group(1)), int(srm.group(2))
                if lo <= hi:
                    for n in range(lo, hi + 1):
                        range_covered.add((only_slug, n))
        for prog in programs:
            # Short form "<NN>-<suffix>" (e.g. pd_transgear_removable program table)
            match = _PROG_RE.fullmatch(prog)
            if match:
                short = f"{match.group(2)}-{match.group(3)}"
                if re.search(rf"(?<![a-z0-9-]){re.escape(short)}(?![a-z0-9-])", text):
                    short_covered.add(prog)

    for prog in programs:
        if prog in referenced or prog in short_covered:
            continue
        match = _PROG_RE.fullmatch(prog)
        if match and (match.group(1), int(match.group(2))) in range_covered:
            continue
        findings.append(f"{stem}: recipe program {prog!r} is never referenced in plan.toml")
    return findings


def m6_tool_findings(
    stem: str, plan: dict[str, Any], tool_map: dict[int, set[str]], prog_set: set[str]
) -> list[str]:
    """Every ``M6 T<n>`` (excluding probe T99) in a CAM-program op is in range
    and agrees with ``op['tool']`` when a single cutting tool is loaded."""
    findings: list[str] = []
    for si, setup in enumerate(plan.get("setups", ()), 1):
        in_program = False
        for oi, op in enumerate(setup.get("operations", ()), 1):
            primary = _op_primary_text(op)
            all_text = _op_all_text(op)
            runs = [m.group(1) for m in _RUN_PROG_RE.finditer(all_text) if m.group(1) in prog_set]
            if runs or re.search(r"\b[Rr]un\s+the\s+wheel's\b|\bSame\s+file\b", primary):
                in_program = True
            else:
                in_program = False
                continue
            if re.search(r"\b(?:console|MDI)\s+`?M6\b", primary, re.IGNORECASE):
                # Hand/MDI fixture op outside a posted CAM program.
                continue
            t_nums = [int(m.group(1)) for m in _M6_RE.finditer(primary) if int(m.group(1)) != _PROBE_TOOL]
            for tn in t_nums:
                if tn not in tool_map:
                    findings.append(
                        f"{stem} Setup {si} Op {oi}: M6 T{tn} not in recipe tools {sorted(tool_map)}"
                    )
            unique = sorted(set(t_nums))
            op_tool = op.get("tool")
            if len(unique) == 1 and op_tool and unique[0] in tool_map:
                allowed = tool_map[unique[0]]
                # Hand-tap ops load the spring-loaded tap-guide in the spindle while
                # op.tool names the hand tap itself.
                if "tap-guide" in allowed and str(op_tool).startswith("tap-"):
                    continue
                if op_tool not in allowed:
                    findings.append(
                        f"{stem} Setup {si} Op {oi}: M6 T{unique[0]} loads {sorted(allowed)}, "
                        f"but op.tool is {op_tool!r}"
                    )
    return findings


def rpm_findings(stem: str, plan: dict[str, Any]) -> list[str]:
    """Every manual ``set <RPM>`` in an op with declared cuts matches a cut RPM."""
    findings: list[str] = []
    for si, setup in enumerate(plan.get("setups", ()), 1):
        for oi, op in enumerate(setup.get("operations", ()), 1):
            cuts = [*op.get("milling_cuts", ()), *op.get("drilling_cuts", ())]
            cut_rpms = {int(c["rpm"]) for c in cuts if isinstance(c.get("rpm"), (int, float))}
            if not cut_rpms:
                continue
            primary = _op_primary_text(op)
            text_rpms = {int(m.group(1)) for m in _SET_RPM_RE.finditer(primary)}
            if text_rpms and not (text_rpms <= cut_rpms):
                findings.append(
                    f"{stem} Setup {si} Op {oi}: manual speed set {sorted(text_rpms - cut_rpms)} "
                    f"does not match declared cut RPMs {sorted(cut_rpms)}"
                )
    return findings


def m0_stop_findings(stem: str, plan: dict[str, Any], emits_m0: bool) -> list[str]:
    """Cross-check ``M0`` pause references in ``plan`` against ``cam.py`` ``M0`` emissions."""
    findings: list[str] = []
    plan_mentions_m0 = False
    plan_mentions_stop = False
    for setup in plan.get("setups", ()):
        for op in setup.get("operations", ()):
            text = _op_all_text(op)
            if _M0_RE.search(text):
                plan_mentions_m0 = True
            if _STOP_MENTION_RE.search(text):
                plan_mentions_stop = True
    if plan_mentions_m0 and not emits_m0:
        findings.append(f"{stem}: plan.toml references M0 stop, but cam.py emits no M0")
    if emits_m0 and not plan_mentions_stop:
        findings.append(f"{stem}: cam.py emits M0 pause, but plan.toml describes no stop/pause")
    return findings


@pytest.mark.parametrize("stem", _cam_programs.CAM_STEMS)
def test_plan_program_references_match_recipe_programs(stem: str) -> None:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    programs = _cam_programs.program_names(stem)
    slugs = {s.replace("_", "-") for s in (stem, *_cam_programs.cam_parts(stem))}
    assert program_name_findings(stem, plan, programs, slugs) == []


@pytest.mark.parametrize("stem", _cam_programs.CAM_STEMS)
def test_plan_m6_tool_numbers_match_recipe_tools(stem: str) -> None:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    recipe = _cam_programs.load_recipe(stem)
    tool_map = _recipe_tool_map(recipe, plan)
    assert tool_map, f"{stem}: recipe defines no tool table"
    programs = set(_cam_programs.program_names(stem))
    assert m6_tool_findings(stem, plan, tool_map, programs) == []


@pytest.mark.parametrize("stem", _cam_programs.CAM_STEMS)
def test_plan_manual_rpm_matches_declared_cuts(stem: str) -> None:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    assert rpm_findings(stem, plan) == []


@pytest.mark.parametrize("stem", _cam_programs.CAM_STEMS)
def test_plan_m0_stops_match_recipe_m0_emissions(stem: str) -> None:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    emits_m0 = _recipe_emits_m0(_cam_programs.recipe_path(stem))
    assert m0_stop_findings(stem, plan, emits_m0) == []


def test_handoff_mismatches_are_caught() -> None:
    plan = {
        "setups": [
            {
                "operations": [
                    {
                        "tool": "drill-47",
                        "instruction": "Run foo-part-01-face (`M6 T1`; set 1200). At its `M0`: flip. Also see foo-part-99-ghost.",
                        "milling_cuts": [{"name": "face", "rpm": 2800}],
                    },
                    {
                        "tool": "spot",
                        "instruction": "Same file, `M6 T9`: spot.",
                    },
                ]
            }
        ]
    }
    assert program_name_findings(
        "foo_part", plan, ("foo-part-01-face", "foo-part-02-unused"), {"foo-part"}
    ) == [
        "foo_part: plan references unknown program 'foo-part-99-ghost'",
        "foo_part: recipe program 'foo-part-02-unused' is never referenced in plan.toml",
    ]
    assert m6_tool_findings(
        "foo_part", plan, {1: {"em-half"}, 2: {"drill-47"}}, {"foo-part-01-face"}
    ) == [
        "foo_part Setup 1 Op 1: M6 T1 loads ['em-half'], but op.tool is 'drill-47'",
        "foo_part Setup 1 Op 2: M6 T9 not in recipe tools [1, 2]",
    ]
    assert rpm_findings("foo_part", plan) == [
        "foo_part Setup 1 Op 1: manual speed set [1200] does not match declared cut RPMs [2800]"
    ]
    # Subset check: one matching RPM plus one drifted RPM must still fail;
    # lowercase 'run' enters program mode and non-program ops reset it.
    mixed_plan = {
        "setups": [
            {
                "operations": [
                    {
                        "tool": "em-half",
                        "instruction": "Lock; run foo-part-01-face (`M6 T2`; set 2800, then set 9999).",
                        "milling_cuts": [{"name": "face", "rpm": 2800}],
                    },
                    {
                        "tool": "hand-file",
                        "instruction": "Manual deburr; mentions `M6 T99` and `M6 T8` outside program.",
                    },
                ]
            }
        ]
    }
    assert m6_tool_findings(
        "foo_part", mixed_plan, {1: {"em-half"}, 2: {"drill-47"}}, {"foo-part-01-face"}
    ) == [
        "foo_part Setup 1 Op 1: M6 T2 loads ['drill-47'], but op.tool is 'em-half'",
    ]
    assert rpm_findings("foo_part", mixed_plan) == [
        "foo_part Setup 1 Op 1: manual speed set [9999] does not match declared cut RPMs [2800]"
    ]
    # _recipe_tool_map honours explicit tool['number'] and plan['tools'] ordering.
    fake_recipe = ModuleType("fake_recipe")
    fake_recipe.CAM_TOOLS = ("b", "a")  # type: ignore[attr-defined]
    plan_order = {"tools": [{"id": "a"}, {"id": "not-cam"}, {"id": "b"}]}
    assert _recipe_tool_map(fake_recipe, plan_order) == {1: {"a"}, 2: {"b"}}
    plan_explicit = {"tools": [{"id": "a", "number": 4}, {"id": "b", "number": 2}]}
    assert _recipe_tool_map(fake_recipe, plan_explicit) == {4: {"a"}, 2: {"b"}}
    assert m0_stop_findings("foo_part", plan, emits_m0=False) == [
        "foo_part: plan.toml references M0 stop, but cam.py emits no M0"
    ]
    assert m0_stop_findings("foo_part", {"setups": [{"operations": [{"instruction": "Run it."}]}]}, emits_m0=True) == [
        "foo_part: cam.py emits M0 pause, but plan.toml describes no stop/pause"
    ]

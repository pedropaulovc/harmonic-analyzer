"""Every rod collet session member holds its rod in a collet that grips it.

Owner ruling 2026-12-06 (audit Q-T2): the rod regrips run in one lathe
session in the ER-32 collet holder in the 4-jaw (standing page, the lathe's
"Rod collet session" row). A member is any plan setup whose ``lathe_hold``
names ``workholding.er32-shank-4jaw``; no roster is kept by hand. Each one:

- starts its Holding with "Rod collet session" (the standing page's row
  covers the holder's set-up and its runout, so the setup has none of its
  own);
- names its collet in the Holding as ``the {{process.<key>:d}} mm collet``,
  a size of ``holders.er32-collets-maritool``, whose S holds the gripped
  diameter's whole band in (S - 1, S] (each collet grips from 1 mm under its
  size to its size);
- grips at least 2/3 of the collet's length (the REGO-FIX ER system manual's
  least grip; shorter cocks or bellmouths the collet): the plan parameter
  ``s<N>_collet_grip_mm`` is the rod's length in the collet in Setup N, or,
  with a filler slug behind a short grip, ``s<N>_slug_mm`` the slug's length
  and an operation or holding that names the "filler slug".

The gripped diameter is the setup's ``lathe_hold.grip_diameter_mm``: a
number, a ``{{process.*}}`` parameter in mm, or a ``{{cad.<feature>_dia*}}``
binding read as that feature's band in the part's requirement manifest.
"""

from __future__ import annotations

import copy
import re
import tomllib

import pytest

import _config
import _process_plans
import _shop_equipment
import export_features

CHUCK = "er32-shank-4jaw"
PREFIX = "Rod collet session"
COLLETS = _shop_equipment.load()["holders"]["er32-collets-maritool"]
SIZES = COLLETS["sizes_mm"]
LENGTH_MM = COLLETS["length_mm"]
FLOOR_MM = 2 / 3 * LENGTH_MM
# The session's tools, by shop record: each member setup uses all three.
SESSION_TOOLS = {"er32-shank-holder-shars-202-1430", "er32-collets-maritool", "er32-spanner-lms-6824"}
COLLET = re.compile(r"\bthe \{\{process\.([a-z0-9_]+):d\}\} mm collet\b")
BINDING = re.compile(r"\{\{(cad|process)\.([a-z0-9_]+)\}\}")
# A cad key's feature: the key less its diameter suffix. An adapter key that
# is not a manifest feature's name maps here: the turned-shaft adapter's
# ``stock`` is the ground rod as supplied, the drawing's ``outer``.
DIA_SUFFIX = re.compile(r"_dia(?:_ref)?(?:_mm)?$")
FEATURE_ALIASES = {"stock": "outer"}


def _plan(stem: str) -> dict:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


def members(plans: dict[str, dict]) -> list[tuple[str, int]]:
    return [
        (stem, number)
        for stem, plan in sorted(plans.items())
        for number, setup in enumerate(plan.get("setups", []), 1)
        if isinstance(setup.get("lathe_hold"), dict) and setup["lathe_hold"].get("chuck") == CHUCK
    ]


def grip_band(stem: str, plan: dict, value: object) -> tuple[float, float]:
    """The gripped diameter's band in mm, from ``lathe_hold.grip_diameter_mm``."""
    if isinstance(value, (int, float)):
        return float(value), float(value)
    match = BINDING.fullmatch(str(value))
    if match is None:
        raise ValueError(f"{stem}: grip_diameter_mm {value!r} is not a number or one binding")
    source, key = match.groups()
    if source == "process":
        return float(plan["parameters"][key]), float(plan["parameters"][key])
    name = DIA_SUFFIX.sub("", key)
    feature = export_features.requirement_manifest(stem)["features"][FEATURE_ALIASES.get(name, name)]
    if "dia" in feature:
        low, high = feature["dia"]
        return low, high
    return feature["dia_ref"], feature["dia_ref"]


def findings(stem: str, plan: dict, number: int) -> list[str]:
    setup = plan["setups"][number - 1]
    where = f"{stem} Setup {number}"
    out = []
    holding = setup.get("holding", "")
    if not holding.startswith(PREFIX):
        out.append(f"{where}: Holding does not start {PREFIX!r}")
    refs = {tool["id"]: tool.get("ref") for tool in plan.get("tools", [])}
    missing = SESSION_TOOLS - {refs.get(tool) for tool in setup.get("uses", [])}
    if missing:
        out.append(f"{where}: uses lacks {sorted(missing)}")
    named = COLLET.findall(holding)
    if len(named) != 1:
        return out + [f"{where}: Holding names {len(named)} collets, not one"]
    p = plan["parameters"]
    size = p[named[0]]
    if size not in SIZES:
        return out + [f"{where}: no {size} mm collet in the set {SIZES}"]
    low, high = grip_band(stem, plan, setup["lathe_hold"]["grip_diameter_mm"])
    if not (size - 1 < low and high <= size):
        out.append(f"{where}: the {size} mm collet does not hold Ø{low:g}-{high:g} mm")
    grip = p.get(f"s{number}_collet_grip_mm")
    if grip is None:
        return out + [f"{where}: no s{number}_collet_grip_mm"]
    if not 0 < grip <= LENGTH_MM:
        out.append(f"{where}: {grip:g} mm in a {LENGTH_MM:g} mm collet")
    slug = p.get(f"s{number}_slug_mm", 0)
    if slug < 0 or grip + slug > LENGTH_MM:
        out.append(f"{where}: slug {slug:g} mm with {grip:g} mm of rod in a {LENGTH_MM:g} mm collet")
    if grip + slug < FLOOR_MM:
        out.append(f"{where}: grips {grip:g} mm (slug {slug:g}), under 2/3 of the collet, {FLOOR_MM:g} mm")
    if slug:
        # Plan-wide: the slug may be sawn in an earlier setup (with the blank)
        # and only loaded here.
        texts = [s.get("holding", "") for s in plan["setups"]]
        texts += [op.get("instruction", "") for s in plan["setups"] for op in s.get("operations", [])]
        if not any("filler slug" in text for text in texts):
            out.append(f"{where}: s{number}_slug_mm but no operation or holding names the filler slug")
    return out


PLANS = {stem: _plan(stem) for stem in _process_plans.TRAVELER_STEMS}
MEMBERS = members(PLANS)


def test_the_session_has_members() -> None:
    assert MEMBERS


@pytest.mark.parametrize(("stem", "number"), MEMBERS)
def test_each_member_grips_its_rod_in_a_collet_that_holds_it(stem: str, number: int) -> None:
    assert findings(stem, PLANS[stem], number) == []


def _member() -> tuple[str, int, dict]:
    stem, number = MEMBERS[0]
    return stem, number, copy.deepcopy(PLANS[stem])


def test_a_holding_outside_the_session_is_caught() -> None:
    stem, number, plan = _member()
    plan["setups"][number - 1]["holding"] = "3-jaw" + plan["setups"][number - 1]["holding"]
    assert any("does not start" in f for f in findings(stem, plan, number))


def test_a_collet_that_does_not_hold_the_grip_is_caught() -> None:
    stem, number, plan = _member()
    key = COLLET.findall(plan["setups"][number - 1]["holding"])[0]
    size = plan["parameters"][key]
    plan["parameters"][key] = next(s for s in SIZES if s != size)
    assert any("does not hold" in f for f in findings(stem, plan, number))


def test_a_short_grip_is_caught_and_a_named_slug_makes_it_up() -> None:
    stem, number, plan = _member()
    plan["parameters"][f"s{number}_collet_grip_mm"] = FLOOR_MM - 5
    assert any("under 2/3" in f for f in findings(stem, plan, number))
    plan["parameters"][f"s{number}_slug_mm"] = 5.0
    assert any("names the filler slug" in f for f in findings(stem, plan, number))
    plan["setups"][number - 1]["holding"] += " A filler slug behind the rod."
    assert findings(stem, plan, number) == []


def test_a_member_without_the_session_tools_is_caught() -> None:
    stem, number, plan = _member()
    plan["setups"][number - 1]["uses"] = []
    assert any("uses lacks" in f for f in findings(stem, plan, number))


# --- The staging list, cad/process/rod-collet-session.md (#4731) ---

STAGING = (_process_plans.plan_path("dt_crankshaft").parents[1] / "rod-collet-session.md").read_text(encoding="utf-8")


def _part_number(stem: str) -> str:
    return _config.parts(stem.replace("_", "-"))["number"]


def _staged() -> list[tuple[int, str, int, str]]:
    """The list's ticked rows: collet, part number, setup, the setup's title."""
    rows, collet = [], 0
    for line in STAGING.splitlines():
        if line.startswith("## "):
            size = re.fullmatch(r"## (\d+) mm collet", line)
            collet = int(size.group(1)) if size else 0
        elif line.startswith("| ☐ |"):
            _done, part, number, title = (cell.strip() for cell in line.strip("|").split("|"))
            rows.append((collet, part, int(number), title))
    return rows


def test_the_staging_list_is_the_session() -> None:
    """Every member once, under its own collet, and each traveler in setup order."""
    wanted = []
    for stem, number in MEMBERS:
        setup = PLANS[stem]["setups"][number - 1]
        size = PLANS[stem]["parameters"][COLLET.findall(setup["holding"])[0]]
        wanted.append((size, _part_number(stem), number, setup["title"]))
    staged = _staged()
    assert sorted(staged) == sorted(wanted)
    for part in {row[1] for row in staged}:
        numbers = [row[2] for row in staged if row[1] == part]
        assert numbers == sorted(numbers), part
    travelers = {row[1] for row in staged}
    count = {9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}[len(travelers)]
    words = " ".join(STAGING.split())
    per_collet = {size: sum(row[0] == size for row in staged) for size in SIZES}
    assert f"{len(staged)} setups from {count} travelers" in words
    assert f"{per_collet[7]} in the 7 mm collet, {per_collet[5]} in the 5 mm, {per_collet[12]} in the 12 mm" in words


def test_the_staging_list_keeps_each_bars_own_trial() -> None:
    """A part's staged blank, offcut and ball-turner reading are its plan's."""
    for stem in {stem for stem, _number in MEMBERS}:
        p, part = PLANS[stem]["parameters"], _part_number(stem)
        row = next(line for line in STAGING.splitlines() if line.startswith(f"| {part} | ") and line.count("|") == 6)
        offcut = f"{p['trial_offcut_in']:.2f}" if "trial_offcut_in" in p else "none"
        assert row.split("|")[4].strip() == offcut, part
        length = next(p[key] for key in ("rod_saw_length_in", "saw_length_in", "blank_length_in") if key in p)
        # The slug's own length is what parting off left.
        blank = "none" if "slug" in row.split("|")[2] else f"{length:.2f}"
        assert row.split("|")[3].strip() == blank, part
        if "ball_turner_rule_in" not in p:
            continue
        reading = f"{p['ball_turner_rule_in']:.4f}".lstrip("0")
        own = f"| {part} | {reading} |" in STAGING
        section = STAGING.split("### Ball turner near ")[1].split("###")[0]
        assert own or (section.startswith(reading) and part in section.splitlines()[0]), part

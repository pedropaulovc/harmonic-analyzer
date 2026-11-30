"""Every traveler names its cutting fluid or lubricant, from the shop's table.

Owner (Pedro, 2026-11-30), with Viper's Venom, Tap Magic Aluminum, Sta-Plex
red grease, WD-40 and way oil newly on hand: "should any traveler change to use
a different lubricant or cutting fluid?" The answer is
``cad/process/shop/fluids.toml``: one product per material group and
operation. An operation's or a shop setting's ``fluid = "<operation>"`` and a
``{{fluid.<operation>}}`` token in plan or picture text resolve through the
group holding the plan's ``material_key`` (or ``<group>.<operation>`` for a
plan without one, or a second material in a plan), and prechips prints the
product. So:

- no plan string, picture text or shop string names a fluid vaguely ("cutting
  oil", "light machine oil", "grease", "the stone lubricant") or types a
  product by hand: only the table names products;
- every reference resolves to a group and operation the table defines, and
  every product the table names is an inventory consumable;
- no copper alloy takes a fluid the inventory marks ``stains_copper_alloys``
  (Machinery's Handbook, printed p. 1145: brasses, bronzes and copper are
  stained by active sulfur and chlorine), and every brass, bronze or copper
  material key is in the ``copper_alloys`` group.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterator

import pytest

import _process_plans
import _shop_equipment
from printed_text import VAGUE_FLUID

# Fields that hold a key, a path or a fluid reference, never printed text.
IDENTIFIERS = frozenset({"ref", "tool", "settings", "gauge", "file", "shop", "cad", "uses", "fluid"})
TOKEN = re.compile(r"\{\{fluid\.(?:([a-z][a-z0-9_]*)\.)?([a-z][a-z0-9_]*)\}\}")
SVG_TEXT = re.compile(r"<text\b[^>]*>(.*?)</text>", re.DOTALL)
COPPER = re.compile(r"brass|bronze|copper|\bc[1-9]\d\d(?:\d\d)?\b|(?:^|-)c[1-9]\d\d(?:-|$)", re.IGNORECASE)
COPPER_GROUP = "copper_alloys"
ALL_PLANS = sorted(path.parent.name for path in _process_plans.PROCESS_ROOT.glob("*/plan.toml"))


def _shop() -> dict:
    return _process_plans.load_shop()


def _products(shop: dict) -> re.Pattern[str]:
    """A hand-typed product: a table product's name, or a fluid the table
    does not use."""
    names = [record["name"] for record in shop["fluids"].values()]
    names += ["Tapmatic", "Anchorlube", "Viper's Venom", "Tap Magic", "Sta-Plex", "WD-40", "ISO VG 32"]
    return re.compile("|".join(re.escape(name) for name in sorted(set(names), key=len, reverse=True)), re.IGNORECASE)


def printed(value: object, where: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield where, value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in IDENTIFIERS:
                yield from printed(item, f"{where}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from printed(item, f"{where}[{i}]")


def plan(stem: str) -> dict:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


def picture_text(stem: str) -> Iterator[tuple[str, str]]:
    for svg in sorted((_process_plans.plan_path(stem).parent / "diagrams").glob("*.svg")):
        for i, match in enumerate(SVG_TEXT.finditer(svg.read_text(encoding="utf-8"))):
            yield f"{svg.name} text[{i}]", re.sub(r"<[^>]+>", "", match[1])


def plan_texts(stem: str) -> Iterator[tuple[str, str]]:
    yield from printed(plan(stem), stem)
    yield from picture_text(stem)


def shop_texts(shop: dict) -> Iterator[tuple[str, str]]:
    yield from printed(shop["standing"], "standing")
    yield from printed(shop["notes"], "notes")
    for section in ("tools", "settings"):
        for key, record in shop.get(section, {}).items():
            for field in ("feed", "name", "short", "description"):
                if isinstance(record.get(field), str):
                    yield f"{section}.{key}.{field}", record[field]


def vague_or_typed(texts: Iterator[tuple[str, str]], products: re.Pattern[str]) -> list[str]:
    found = []
    for where, text in texts:
        bare = TOKEN.sub("", text)
        for pattern, what in ((VAGUE_FLUID, "unnamed fluid"), (products, "hand-typed product")):
            if match := pattern.search(bare):
                found.append(f"{where}: {what} {match[0]!r}: …{bare[max(0, match.start() - 40) : match.end() + 40]}…")
    return found


def groups_by_material(shop: dict) -> dict[str, str]:
    by_material: dict[str, str] = {}
    for group, record in shop["cutting_fluids"].items():
        for material in record["materials"]:
            assert material not in by_material, f"{material} is in {by_material[material]} and {group}"
            by_material[material] = group
    return by_material


def resolve(shop: dict, reference: str, material: str | None, where: str) -> str:
    """The product key (or "dry") a reference resolves to, as prechips does."""
    group, _, operation = reference.rpartition(".")
    if not group:
        assert material, f"{where}: {reference!r} needs a material_key or a group"
        group = groups_by_material(shop).get(material)
        assert group, f"{where}: material {material!r} is in no cutting_fluids group"
    record = shop["cutting_fluids"].get(group)
    assert record is not None, f"{where}: unknown group {group!r}"
    assert operation in record and operation != "materials", f"{where}: group {group} has no {operation!r}"
    return record[operation]


def references(document: dict, stem: str) -> Iterator[tuple[str, str]]:
    """(where, reference) for each op field and each token in plan and picture text."""
    for i, setup in enumerate(document.get("setups", [])):
        for j, op in enumerate(setup.get("operations", [])):
            if "fluid" in op:
                yield f"{stem}.setups[{i}].operations[{j}].fluid", op["fluid"]
    for where, text in [*printed(document, stem), *picture_text(stem)]:
        for match in TOKEN.finditer(text):
            yield where, f"{match[1]}.{match[2]}" if match[1] else match[2]


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_no_plan_names_a_fluid_by_hand(stem: str) -> None:
    found = vague_or_typed(plan_texts(stem), _products(_shop()))
    assert not found, (
        "name the fluid by operation (`fluid = \"<operation>\"` or {{fluid.<operation>}}, "
        "cad/process/shop/fluids.toml):\n" + "\n".join(found)
    )


def test_no_shop_string_names_a_fluid_by_hand() -> None:
    shop = _shop()
    found = vague_or_typed(shop_texts(shop), _products(shop))
    assert not found, "a setting takes `fluid = \"<operation>\"`; shop text names no product:\n" + "\n".join(found)


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_every_plan_fluid_reference_resolves(stem: str) -> None:
    shop = _shop()
    document = plan(stem)
    for where, reference in references(document, stem):
        resolve(shop, reference, document.get("material_key"), where)


def test_every_setting_fluid_reference_resolves() -> None:
    shop = _shop()
    for key, setting in shop["settings"].items():
        if "fluid" in setting:
            resolve(shop, setting["fluid"], setting["material"], f"settings.{key}")


def test_every_table_product_is_an_inventory_consumable() -> None:
    shop = _shop()
    consumables = _shop_equipment.load()["consumables"]
    for group, record in shop["cutting_fluids"].items():
        for operation, product in record.items():
            if operation == "materials" or product == "dry":
                continue
            assert product in shop["fluids"], f"cutting_fluids.{group}.{operation}: {product!r} is no [fluids] record"
    for key in shop["fluids"]:
        assert key in consumables, f"fluids.{key}: no consumables.{key} in the inventory"
        assert consumables[key].get("status"), f"consumables.{key}: no status"


def test_no_copper_alloy_takes_a_fluid_that_stains_it() -> None:
    shop = _shop()
    consumables = _shop_equipment.load()["consumables"]
    staining = {key for key, record in consumables.items() if record.get("stains_copper_alloys") is True}
    assert "vipers-venom" in staining
    by_material = groups_by_material(shop)
    materials = {setting["material"] for setting in shop["settings"].values() if "material" in setting}
    materials |= {plan(stem)["material_key"] for stem in ALL_PLANS if "material_key" in plan(stem)}
    for material in sorted(materials | set(by_material)):
        if COPPER.search(material):
            assert by_material.get(material) == COPPER_GROUP, f"{material}: a copper alloy outside {COPPER_GROUP}"
    for operation, product in shop["cutting_fluids"][COPPER_GROUP].items():
        if operation == "materials":
            continue
        assert product not in staining, f"cutting_fluids.{COPPER_GROUP}.{operation}: {product} stains copper alloys"


# The table's operation each cutting tool runs, by its inventory kind; an end
# mill whose shop description says HSS is `mill_hss`, the lathe's insert
# turning tools are `turn`.
OPERATION_BY_KIND = {
    "adjustable_reamer_set": "ream", "reamer": "ream",
    "ball_endmill": "mill", "endmill": "mill", "chamfer_mill": "mill", "engraving_bit": "mill",
    "centre_drill": "drill", "centre_drill_set": "drill", "drill": "drill", "spot_drill": "drill",
    "countersink": "drill",
    "cutoff_blade": "form", "grooving_tool": "form", "form_tool": "form", "turning_tool": "form",
    "threading_tool_bit": "form",
    "die_set": "thread", "knurling_tool": "knurl", "slitting_saw": "saw", "tap": "tap",
}
HAND_CUTS = frozenset({"ream", "tap", "thread"})
# An op's `milling_cuts` material (prechips' speed tables) -> the fluid group
# of the metal that op cuts: a 6061 fixture or spoil plate in a steel plan,
# a brass part's 6061 fixture bar.
GROUP_BY_CUT_MATERIAL = {
    "aluminum_6061": "aluminium",
    "brass": COPPER_GROUP,
    "steel_1018": "steel",
    "steel_o1": "steel",
    "stainless_304": "steel",
}


def cutting_operation(shop: dict, inventory: dict, ref: str | None) -> str | None:
    if not ref:
        return None
    if re.fullmatch(r"lathe-a[rl](?:-.*)?", ref):
        return "turn"
    operation = OPERATION_BY_KIND.get(inventory.get(ref, {}).get("kind"))
    if operation == "mill" and "HSS" in shop["tools"].get(ref, {}).get("description", ""):
        return "mill_hss"
    return operation


def cut_group(op: dict, where: str) -> str | None:
    """The fluid group of the metal an op cuts, where the op records it (its
    `milling_cuts` material); None for an op that does not (its text says
    which piece it cuts)."""
    cut = {GROUP_BY_CUT_MATERIAL[c["material"]] for c in op.get("milling_cuts", []) if c.get("material")}
    assert len(cut) <= 1, f"{where}: milling_cuts in two fluid groups {sorted(cut)}"
    return cut.pop() if cut else None


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_every_cut_names_its_fluid(stem: str) -> None:
    """Every op that cuts metal with a drill, reamer, tap, die, mill, saw or
    lathe tool, under power or by hand, prints its fluid (or Dry): its own
    ``fluid`` or its setting's, for the operation its tool runs and the metal
    it cuts. A 6061 fixture in a steel plan takes the aluminium column (its
    ``milling_cuts`` say so); a cut between two cuts that name one other group
    (a brass split bush's centre drill in a steel pin's plan) names it too."""
    shop = _shop()
    inventory = _shop_equipment.load()["tools"]
    document = plan(stem)
    material = document.get("material_key")
    by_material = groups_by_material(shop)
    refs = {tool["id"]: tool.get("ref") for tool in document.get("tools", [])}
    found = []
    for i, setup in enumerate(document.get("setups", [])):
        cuts_in_setup = []
        for j, op in enumerate(setup.get("operations", [])):
            expected = cutting_operation(shop, inventory, refs.get(op.get("tool")))
            powered = op.get("rpm") or op.get("settings") or op.get("feed")
            if expected is None or not (powered or expected in HAND_CUTS):
                continue
            where = f"{stem}.setups[{i}].operations[{j}] ({refs[op['tool']]})"
            setting = shop["settings"].get(op.get("settings", ""), {})
            if "fluid" in op:
                reference, through = op["fluid"], material
            else:
                reference, through = setting.get("fluid"), setting.get("material")
            if reference is None:
                found.append(f"{where}: no fluid; `fluid = \"{expected}\"`")
                continue
            named, _, operation = reference.rpartition(".")
            group = named or by_material.get(through)
            if operation != expected:
                found.append(f"{where}: fluid {reference!r}, its tool runs {expected!r}")
            cuts = cut_group(op, where)
            if cuts and group != cuts:
                found.append(f"{where}: fluid {reference!r} resolves through {group}, the op cuts {cuts}")
            if not cuts:
                cuts_in_setup.append((where, reference, named, group))
        for before, (where, reference, named, group), after in zip(cuts_in_setup, cuts_in_setup[1:], cuts_in_setup[2:]):
            if not named and before[2] and before[2] == after[2] != group:
                found.append(f"{where}: fluid {reference!r} resolves through {group}; the cuts either side name {before[2]}")
    assert not found, "\n".join(found)


@pytest.mark.parametrize(
    "text",
    [
        "Cutting oil.",
        "drill 2800, cutting oil",
        "a drop of tap fluid",
        "the stone lubricant (a light oil)",
        "a light coat of light machine oil",
        "Wipe the pin with machine oil",
        "set 2800, brush oil",
        "a dab of grease on its point",
        "the dead centre, greased",
        "oil the bore and try the arbor",
    ],
)
def test_an_unnamed_fluid_is_caught(text: str) -> None:
    assert VAGUE_FLUID.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "Wipe on ISO VG 32 machine oil all over",
        "a dab of Sta-Plex red grease on its point",
        "Degrease with alcohol",
        "Birchwood Casey Cleaner-Degreaser",
        "Wash off the oil and chips",
        "Wipe on Barricade oil; leave it overnight",
        "the oil hole match-drilled",
    ],
)
def test_a_named_fluid_or_a_cleaning_step_passes(text: str) -> None:
    assert not VAGUE_FLUID.search(text)


def test_a_typed_product_and_a_material_outside_its_group_are_caught() -> None:
    shop = _shop()
    assert vague_or_typed(iter([("x", "Tap by hand, Tapmatic Gold")]), _products(shop))
    assert not vague_or_typed(iter([("x", "Tap by hand, {{fluid.tap}}: the spring")]), _products(shop))
    assert COPPER.search("lathe-c360") and COPPER.search("c260-h02") and COPPER.search("rack-brass")
    assert not COPPER.search("lathe-1018-cold-finished") and not COPPER.search("mill-12l14")
    with pytest.raises(AssertionError, match="no 'peen'"):
        resolve(shop, "steel.peen", None, "x")

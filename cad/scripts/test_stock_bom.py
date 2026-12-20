"""stock_bom: the process plans' stock and tools stay joined to live registry
parts and inventory keys."""

from __future__ import annotations

import tomllib
import zipfile

import pytest

import _config
import stock_bom

ON_HAND = stock_bom.StockStatus.ON_HAND
TO_ORDER = stock_bom.StockStatus.TO_ORDER
REGISTRY = {"gear": {"number": "MHA-XX-01", "process": "turned"}}


def test_every_plan_names_a_live_made_part_and_known_stock() -> None:
    # A retired or vendor (-vn-) stem, an unknown stock key, or a tool ref missing
    # from the shop raises InventoryError.
    stock_bom.build_bom(_config.parts(), stock_bom.load_stock(), stock_bom.load_plans())


def test_every_plan_stock_ref_is_a_shop_stock_record() -> None:
    # prechips resolves stock_refs against the shop directory, not the
    # equipment inventory: a record dropped from cad/process/shop/ while a plan
    # still names it fails the traveler ("unknown shared stock reference").
    stock = stock_bom._process_plans.load_shop().get("stock", {})
    missing = [
        f"{stem}: {ref}"
        for stem in stock_bom.plan_stems()
        for ref in tomllib.loads(
            stock_bom._process_plans.plan_path(stem).read_text(encoding="utf-8")
        ).get("stock_refs", ())
        if ref not in stock
    ]
    assert missing == []


def test_a_shop_key_in_two_files_is_refused(tmp_path) -> None:
    # prechips refuses it too: one record, one file.
    (tmp_path / "common.toml").write_text("[tools.t]\n", encoding="utf-8")
    (tmp_path / "pd.toml").write_text("[tools.t]\n[tools.u]\n", encoding="utf-8")
    with pytest.raises(
        stock_bom._shop_equipment.DuplicateRecordError, match="common.toml and pd.toml"
    ):
        stock_bom._process_plans.load_shop(tmp_path)


def test_complementary_rows_report_the_missing_stock() -> None:
    stock = {
        "brass": stock_bom.StockRow("brass", "brass bar", ON_HAND),
        "bronze": stock_bom.StockRow("bronze", "bronze bar", TO_ORDER),
        "spare": stock_bom.StockRow("spare", "spare bar", ON_HAND),
    }
    plan = stock_bom.PlanRefs(stock_keys=("brass", "bronze"), tools=())
    (line,) = stock_bom.build_bom(REGISTRY, stock, {"gear": plan})
    assert line.placeholder is None
    rows = stock_bom.requirements([line], stock)
    assert [(row.part, row.type.value, row.ref, row.status) for row in rows] == [
        ("gear", "stock", "brass", "on_hand"),
        ("gear", "stock", "bronze", "to_order"),
        ("", "stock", "spare", "on_hand"),
    ]
    (entry,) = stock_bom.readiness(rows)
    assert (entry.missing_stock, entry.missing_tools) == (1, 0)
    assert entry.state is stock_bom.ReadinessState.MISSING


def test_a_part_without_a_plan_reads_no_traveler() -> None:
    (line,) = stock_bom.build_bom(REGISTRY, {}, {})
    assert line.placeholder is stock_bom.StockPlaceholder.NO_TRAVELER
    (entry,) = stock_bom.readiness(stock_bom.requirements([line], {}))
    assert entry.state is stock_bom.ReadinessState.NO_TRAVELER


def test_a_plan_naming_unknown_stock_is_refused() -> None:
    plan = stock_bom.PlanRefs(stock_keys=("gone",), tools=())
    try:
        stock_bom.build_bom(REGISTRY, {}, {"gear": plan})
    except stock_bom.InventoryError as exc:
        assert "gone" in str(exc)
    else:
        raise AssertionError("unknown stock key accepted")


def test_a_part_is_bought_by_vendor_identity_not_process_text() -> None:
    # Bought hardware with added machining is made; a -vn- stem is bought
    # finished unless it has an enrolled plan, which makes it a modified
    # bought part (owner ruling 2026-11-29 (Pedro), DT-05 counterbores option
    # C), its blank the registry SKU. A placeholder plan does not, and a plan
    # for a stem the registry lacks is refused.
    registry = {
        "xx-reworked-screw": {
            "number": "MHA-XX-02",
            "process": "purchased screw; ream",
        },
        "xx-vn-pin": {
            "number": "MHA-XX-VN-03",
            "process": "turned",
            "supplier_skus": ["123A45"],
        },
    }
    (line,) = stock_bom.build_bom(registry, {}, {})
    assert line.stem == "xx-reworked-screw"
    plan = stock_bom.PlanRefs(stock_keys=(), tools=())
    lines = stock_bom.build_bom(registry, {}, {"xx-vn-pin": plan})
    modified = {entry.stem: entry for entry in lines}["xx-vn-pin"]
    assert modified.placeholder is stock_bom.StockPlaceholder.VENDOR_SKU
    assert modified.supplier_skus == ("123A45",)
    assert modified.tools == ()
    placeholder = stock_bom.PlanRefs(stock_keys=(), tools=(), enrolled=False)
    with pytest.raises(
        stock_bom.InventoryError, match=r"vendor \(-vn-\) part 'xx-vn-pin'"
    ):
        stock_bom.build_bom(registry, {}, {"xx-vn-pin": placeholder})
    with pytest.raises(stock_bom.InventoryError, match=r"unknown part 'xx-gone'"):
        stock_bom.build_bom(registry, {}, {"xx-gone": plan})


def test_a_part_is_ready_only_with_its_stock_and_every_tool_on_hand() -> None:
    stock = {"brass": stock_bom.StockRow("brass", "brass bar", ON_HAND)}
    owned = stock_bom.ToolLine("t", "owned", stock_bom.ToolStatus.ON_HAND)
    unknown = stock_bom.ToolLine("u", "unknown", stock_bom.ToolStatus.UNRECORDED)
    ready = stock_bom.build_bom(
        REGISTRY, stock, {"gear": stock_bom.PlanRefs(("brass",), (owned,))}
    )
    blocked = stock_bom.build_bom(
        REGISTRY, stock, {"gear": stock_bom.PlanRefs(("brass",), (owned, unknown))}
    )
    (ready_entry,) = stock_bom.readiness(stock_bom.requirements(ready, stock))
    (blocked_entry,) = stock_bom.readiness(stock_bom.requirements(blocked, stock))
    assert ready_entry.state is stock_bom.ReadinessState.READY
    assert (blocked_entry.missing_tools, blocked_entry.state) == (
        1,
        stock_bom.ReadinessState.MISSING,
    )


def test_tool_ownership_follows_the_shared_equipment_key(tmp_path, monkeypatch) -> None:
    plan_dir = tmp_path / "part_a"
    plan_dir.mkdir()
    (plan_dir / "plan.toml").write_text(
        'stock_refs = ["bar"]\n[cad]\npart = "part-a"\n'
        '[[tools]]\nid = "a"\nname = "owned"\nref = "t-owned"\n'
        '[[tools]]\nid = "b"\nname = "to buy"\nref = "t-buy"\n'
        '[[tools]]\nid = "c"\nname = "shop only"\nref = "t-shop"\n'
        '[[tools]]\nid = "d"\nname = "described"\ndescription = "x"\n'
        '[[tools]]\nid = "e"\nname = "to make"\nref = "t-make"\n',
        encoding="utf-8",
    )
    shop = tmp_path / "shop"
    shop.mkdir()
    (shop / "common.toml").write_text(
        "[tools.t-owned]\n[tools.t-buy]\n[tools.t-shop]\n[tools.t-make]\n",
        encoding="utf-8",
    )
    equipment = tmp_path / "equipment"
    equipment.mkdir()
    (equipment / "tools.toml").write_text(
        '[tools.t-owned]\nstatus = "on_hand"\n[tools.t-buy]\nstatus = "to_order"\n'
        '[tools.t-make]\nstatus = "to_make"\nsupply = "shop_made"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(stock_bom._process_plans, "PROCESS_ROOT", tmp_path)
    plans = stock_bom.load_plans(("part_a",), shop, equipment)
    assert plans["part-a"].stock_keys == ("bar",)
    statuses = [tool.status for tool in plans["part-a"].tools]
    assert statuses == [
        stock_bom.ToolStatus.ON_HAND,
        stock_bom.ToolStatus.TO_ORDER,
        stock_bom.ToolStatus.UNRECORDED,
        stock_bom.ToolStatus.UNRECORDED,
        stock_bom.ToolStatus.TO_MAKE,
    ]
    # Every status but on_hand keeps the part from being made.
    assert set(stock_bom.MISSING_TOOLS) == {
        status.value for status in stock_bom.ToolStatus
    } - {"on_hand"}


def test_an_indexable_tool_is_owned_as_its_less_ready_part(tmp_path, monkeypatch) -> None:
    """A turning tool naming a holder and an insert has no inventory record of
    its own: it waits for whichever of the two is not on hand."""
    shop, equipment = _plan_dir(
        tmp_path,
        monkeypatch,
        '[cad]\npart = "part-a"\n'
        '[[tools]]\nid = "a"\nname = "both owned"\nref = "turn-owned"\n'
        '[[tools]]\nid = "b"\nname = "insert to buy"\nref = "turn-buy"\n'
        '[[tools]]\nid = "c"\nname = "insert unrecorded"\nref = "turn-bare"\n',
        '[tools.holder]\nhand = "right"\ninserts = ["TCMT1102"]\n'
        '[tools.insert-owned]\n[tools.insert-buy]\n[tools.insert-bare]\n'
        '[tools.turn-owned]\nholder = "holder"\ninsert = "insert-owned"\n'
        '[tools.turn-buy]\nholder = "holder"\ninsert = "insert-buy"\n'
        '[tools.turn-bare]\nholder = "holder"\ninsert = "insert-bare"\n',
        '[tools.holder]\nstatus = "on_hand"\n[tools.insert-owned]\nstatus = "on_hand"\n'
        '[tools.insert-buy]\nstatus = "to_order"\n',
    )
    plans = stock_bom.load_plans(("part_a",), shop, equipment)
    assert [tool.status for tool in plans["part-a"].tools] == [
        stock_bom.ToolStatus.ON_HAND,
        stock_bom.ToolStatus.TO_ORDER,
        stock_bom.ToolStatus.UNRECORDED,
    ]


@pytest.mark.parametrize(
    "tool",
    [
        'holder = "holder"\n',  # no insert
        'insert = "insert"\n',  # no holder
        'holder = "holder"\ninsert = "insrt"\n',  # a dangling key
    ],
)
def test_an_indexable_tool_without_both_shop_parts_is_refused(
    tmp_path, monkeypatch, tool
) -> None:
    shop, equipment = _plan_dir(
        tmp_path,
        monkeypatch,
        '[cad]\npart = "part-a"\n[[tools]]\nid = "a"\nname = "x"\nref = "turn"\n',
        f'[tools.holder]\n[tools.insert]\n[tools.turn]\n{tool}',
        '[tools.holder]\nstatus = "on_hand"\n[tools.insert]\nstatus = "on_hand"\n',
    )
    with pytest.raises(stock_bom.InventoryError, match="needs a shop holder and insert"):
        stock_bom.load_plans(("part_a",), shop, equipment)


def test_an_unknown_tool_status_is_refused(tmp_path, monkeypatch) -> None:
    plan_dir = tmp_path / "part_a"
    plan_dir.mkdir()
    (plan_dir / "plan.toml").write_text(
        '[cad]\npart = "part-a"\n[[tools]]\nid = "a"\nname = "x"\nref = "t"\n',
        encoding="utf-8",
    )
    shop = tmp_path / "shop"
    shop.mkdir()
    (shop / "common.toml").write_text("[tools.t]\n", encoding="utf-8")
    equipment = tmp_path / "equipment"
    equipment.mkdir()
    (equipment / "tools.toml").write_text(
        '[tools.t]\nstatus = "to_buy"\n', encoding="utf-8"
    )
    monkeypatch.setattr(stock_bom._process_plans, "PROCESS_ROOT", tmp_path)
    with pytest.raises(stock_bom.InventoryError, match="to_buy"):
        stock_bom.load_plans(("part_a",), shop, equipment)


def _plan_dir(tmp_path, monkeypatch, plan: str, shop: str, equipment: str):
    (tmp_path / "part_a").mkdir()
    (tmp_path / "part_a" / "plan.toml").write_text(plan, encoding="utf-8")
    (tmp_path / "shop").mkdir()
    (tmp_path / "shop" / "common.toml").write_text(shop, encoding="utf-8")
    (tmp_path / "equipment").mkdir()
    (tmp_path / "equipment" / "inventory.toml").write_text(equipment, encoding="utf-8")
    monkeypatch.setattr(stock_bom._process_plans, "PROCESS_ROOT", tmp_path)
    return tmp_path / "shop", tmp_path / "equipment"


def test_tools_and_gauges_read_ownership_from_any_inventory_section(
    tmp_path, monkeypatch
) -> None:
    shop, equipment = _plan_dir(
        tmp_path,
        monkeypatch,
        '[cad]\npart = "gear"\n'
        '[[tools]]\nid = "a"\nname = "fixture"\nref = "t-fixture"\n'
        '[[tools]]\nid = "b"\nname = "tape"\nref = "t-tape"\n'
        '[[setups]]\ngauge_checks = [{ gauge = "g-owned" }]\n'
        "[[setups.operations]]\n"
        'gauge_checks = [{ gauge = "g-buy" }, { gauge = "g-owned" }]\n'
        "[[setups.operations]]\n"
        'gauge_checks = [{ gauge = "g-shop" }]\n',
        "[tools.t-fixture]\n[tools.t-tape]\n"
        "[gauges.g-owned]\n[gauges.g-buy]\n[gauges.g-shop]\n",
        '[fixtures.t-fixture]\nstatus = "to_make"\n'
        '[consumables.t-tape]\nstatus = "on_hand"\n'
        '[gauges.g-owned]\nstatus = "on_hand"\n'
        '[gauges.g-buy]\nstatus = "to_order"\n',
    )
    plan = stock_bom.load_plans(("part_a",), shop, equipment)["part-a"]
    assert [(t.ref, t.status.value) for t in plan.tools] == [
        ("t-fixture", "to_make"),
        ("t-tape", "on_hand"),
    ]
    # Setup and operation checks, in plan order, each gauge once; a shop
    # gauge with no inventory record is unrecorded.
    assert [(g.ref, g.status.value) for g in plan.gauges] == [
        ("g-owned", "on_hand"),
        ("g-buy", "to_order"),
        ("g-shop", "unrecorded"),
    ]
    stock = {"brass": stock_bom.StockRow("brass", "brass bar", ON_HAND)}
    plan = stock_bom.PlanRefs(("brass",), (), plan.gauges)
    rows = stock_bom.requirements(
        stock_bom.build_bom(REGISTRY, stock, {"gear": plan}), stock
    )
    assert [(r.type.value, r.ref) for r in rows][1:] == [
        ("gauge", "g-owned"),
        ("gauge", "g-buy"),
        ("gauge", "g-shop"),
    ]
    (entry,) = stock_bom.readiness(rows)
    assert (entry.missing_stock, entry.missing_tools, entry.missing_gauges) == (0, 0, 2)
    assert entry.state is stock_bom.ReadinessState.MISSING


@pytest.mark.parametrize(
    ("shop", "equipment", "message"),
    [
        ("[tools.t]\n", "", "gauge ref 'g' not in the shop"),
        (
            "[tools.t]\n[gauges.g]\n",
            '[tools.g]\nstatus = "on_hand"\n[gauges.g]\nstatus = "on_hand"\n',
            "'g' is in tools and gauges",
        ),
    ],
)
def test_an_unknown_gauge_or_a_key_owned_twice_is_refused(
    tmp_path, monkeypatch, shop, equipment, message
) -> None:
    paths = _plan_dir(
        tmp_path,
        monkeypatch,
        '[cad]\npart = "gear"\n[[setups]]\ngauge_checks = [{ gauge = "g" }]\n',
        shop,
        equipment,
    )
    with pytest.raises(stock_bom.InventoryError, match=message):
        stock_bom.load_plans(("part_a",), *paths)


def test_the_readiness_sheet_counts_missing_gauges_and_consumables(tmp_path) -> None:
    stock = {"brass": stock_bom.StockRow("brass", "brass bar", ON_HAND)}
    gauge = stock_bom.ToolLine("g", "g", stock_bom.ToolStatus.TO_ORDER)
    oil = stock_bom.ToolLine("oil-iso-vg32", "ISO VG 32 machine oil", stock_bom.ToolStatus.TO_ORDER)
    lines = stock_bom.build_bom(
        REGISTRY, stock, {"gear": stock_bom.PlanRefs(("brass",), (), (gauge,), (oil,))}
    )
    path = tmp_path / "bom.xlsx"
    stock_bom.write_xlsx(lines, stock, path)
    with zipfile.ZipFile(path) as book:
        sheet = book.read("xl/worksheets/sheet1.xml").decode("utf-8")
    # The gauge (E2) and consumable (F2) counts are COUNTIFS over the BOM sheet
    # and both feed the state (G2).
    assert ',"gauge",' in sheet
    assert ',"consumable",' in sheet
    assert '<c r="E2"><f>' in sheet and "<v>1</v></c>" in sheet
    assert '<c r="F2"><f>' in sheet and "<v>1</v></c>" in sheet
    assert "C2+D2+E2+F2&gt;0" in sheet
    assert "<v>missing</v>" in sheet


def test_plan_fluids_appear_as_consumables_and_gate_readiness(tmp_path, monkeypatch) -> None:
    # #3933: non-dry cutting fluids (_fluid_keys) appear as consumable BOM rows
    # and keep a part out of READY when any used fluid is not on hand.
    shop, equipment = _plan_dir(
        tmp_path,
        monkeypatch,
        'material_key = "1018"\n'
        'stock_refs = ["brass"]\n'
        '[cad]\npart = "gear"\n'
        '[[setups]]\n'
        'diagram = { file = "rinse.svg" }\n'
        '[[setups.operations]]\n'
        'fluid = "mill"\n'
        '[[setups.operations]]\n'
        'settings = "tap-brass"\n'
        '[[setups.operations]]\n'
        'fluid = "drill"\n'
        'instruction = "Coat with {{fluid.fit}} before checking."\n',
        '[settings.tap-brass]\nmaterial = "c360"\nfluid = "tap"\n'
        '[fluids.venom]\nname = "Viper\'s Venom"\n'
        '[fluids.magic]\nname = "Tap Magic Aluminum"\n'
        '[fluids.wd]\nname = "WD-40"\n'
        '[fluids.oil-iso-vg32]\nname = "ISO VG 32 machine oil"\n'
        '[cutting_fluids.steel]\nmaterials = ["1018"]\n'
        'mill = "dry"\ndrill = "venom"\nfit = "wd"\nfinish = "oil-iso-vg32"\n'
        '[cutting_fluids.copper]\nmaterials = ["c360"]\ntap = "magic"\n',
        '[consumables.venom]\nstatus = "on_hand"\n'
        '[consumables.magic]\nstatus = "on_hand"\n'
        '[consumables.wd]\nstatus = "on_hand"\n'
        '[consumables.oil-iso-vg32]\nstatus = "to_order"\n',
    )
    (tmp_path / "part_a" / "rinse.svg").write_text(
        "<svg><text>{{fluid.steel.finish}}</text></svg>", encoding="utf-8"
    )
    plan = stock_bom.load_plans(("part_a",), shop, equipment)["part-a"]
    assert [(c.ref, c.name, c.status.value) for c in plan.consumables] == [
        ("oil-iso-vg32", "ISO VG 32 machine oil", "to_order"),
        ("magic", "Tap Magic Aluminum", "on_hand"),
        ("venom", "Viper's Venom", "on_hand"),
        ("wd", "WD-40", "on_hand"),
    ]
    stock = {"brass": stock_bom.StockRow("brass", "brass bar", ON_HAND)}
    rows = stock_bom.requirements(
        stock_bom.build_bom(REGISTRY, stock, {"gear": plan}), stock
    )
    assert [(r.type.value, r.ref, r.item, r.status) for r in rows if r.type is stock_bom.RequirementType.CONSUMABLE] == [
        ("consumable", "oil-iso-vg32", "ISO VG 32 machine oil", "to_order"),
        ("consumable", "magic", "Tap Magic Aluminum", "on_hand"),
        ("consumable", "venom", "Viper's Venom", "on_hand"),
        ("consumable", "wd", "WD-40", "on_hand"),
    ]
    (entry,) = stock_bom.readiness(rows)
    assert (
        entry.missing_stock,
        entry.missing_tools,
        entry.missing_gauges,
        entry.missing_consumables,
        entry.state,
    ) == (0, 0, 0, 1, stock_bom.ReadinessState.MISSING)

    # Once the oil is on hand, the same part becomes ready.
    (equipment / "inventory.toml").write_text(
        '[consumables.venom]\nstatus = "on_hand"\n'
        '[consumables.magic]\nstatus = "on_hand"\n'
        '[consumables.wd]\nstatus = "on_hand"\n'
        '[consumables.oil-iso-vg32]\nstatus = "on_hand"\n',
        encoding="utf-8",
    )
    ready_plan = stock_bom.load_plans(("part_a",), shop, equipment)["part-a"]
    ready_rows = stock_bom.requirements(
        stock_bom.build_bom(REGISTRY, stock, {"gear": ready_plan}), stock
    )
    (ready_entry,) = stock_bom.readiness(ready_rows)
    assert (ready_entry.missing_consumables, ready_entry.state) == (
        0,
        stock_bom.ReadinessState.READY,
    )


def test_an_unknown_or_unresolved_plan_fluid_is_refused(tmp_path, monkeypatch) -> None:
    shop, equipment = _plan_dir(
        tmp_path,
        monkeypatch,
        'material_key = "1018"\n[cad]\npart = "gear"\n'
        '[[setups]]\n[[setups.operations]]\nfluid = "drill"\n',
        '[cutting_fluids.steel]\nmaterials = ["1018"]\ndrill = "missing-oil"\n',
        "",
    )
    with pytest.raises(stock_bom.InventoryError, match="fluid ref 'missing-oil' not in the shop"):
        stock_bom.load_plans(("part_a",), shop, equipment)

    (shop / "common.toml").write_text(
        '[cutting_fluids.steel]\nmaterials = ["1018"]\n', encoding="utf-8"
    )
    with pytest.raises(stock_bom.InventoryError, match="resolves to no product"):
        stock_bom.load_plans(("part_a",), shop, equipment)


def test_a_placeholder_plans_tools_appear_unenrolled(tmp_path, monkeypatch) -> None:
    # Every plan under cad/process counts, enrolled or not, named by its
    # directory.
    shop, equipment = _plan_dir(
        tmp_path,
        monkeypatch,
        'revision = "placeholder"\n[[tools]]\nid = "pins"\nname = "pins"\nref = "pins"\n',
        '[tools.pins]\ndescription = "pin gauges"\n',
        '[gauges.pins]\nstatus = "to_order"\n',
    )
    monkeypatch.setattr(stock_bom._process_plans, "TRAVELER_STEMS", ())
    plans = stock_bom.load_plans(shop_dir=shop, equipment_dir=equipment)
    assert plans["part-a"].tools == (
        stock_bom.ToolLine("pins", "pins", stock_bom.ToolStatus.TO_ORDER),
    )
    assert plans["part-a"].enrolled is False


def test_a_part_two_plans_cover_is_refused(tmp_path, monkeypatch) -> None:
    # A family plan and a leftover placeholder plan of one of its parts.
    shop, equipment = _plan_dir(tmp_path, monkeypatch, 'revision = "placeholder"\n', "", "")
    family = tmp_path / "fam"
    family.mkdir()
    (family / "plan.toml").write_text(
        '[[parts]]\nid = "a"\nfile = "../../out/features/part_a/features.toml"\n'
        '[[parts]]\nid = "b"\nfile = "../../out/features/part_b/features.toml"\n',
        encoding="utf-8",
    )
    with pytest.raises(stock_bom.InventoryError, match="'part-a' is covered by two plans: fam and part_a"):
        stock_bom.load_plans(("fam", "part_a"), shop, equipment)


# Made parts with no process plan, each with the reason it has none. A placeholder
# lists the tools a source names (cad/process/README.md, "Placeholder plans"), and
# prechips refuses a plan with no [[tools]]. The reasons are prose no file holds,
# so the list is written by hand; a part that later gets a plan needs no edit here
# to stay green (its plan supersedes the reason; drop the entry when convenient).
PLANLESS_MADE_PARTS = {
    "dt-cone-gear-tl-arbor-key": "cut to length from key stock; no source names a tool",
    "dt-cone-gear-tl-phasing-comb": "U outline cut from .020 sheet; no source names a tool",
    "dt-pinion-cam-pin": "cut from drill rod, crown turned; no source names a tool",
    "dt-pinion-lever-pin": "cut from drill rod, trimmed and peened at assembly; no source names a tool",
    "pd-platen-paper": "consumable recording paper; not manufactured (no drawing)",
}


def test_every_made_part_has_a_process_plan_or_a_reason() -> None:
    made = {stem for stem in _config.parts() if stock_bom._is_made(stem)}
    planned = set(stock_bom.load_plans())
    assert made - planned <= set(PLANLESS_MADE_PARTS)
    assert set(PLANLESS_MADE_PARTS) <= made


def test_plan_availability_reads_each_used_item_as_prechips_derives_it(tmp_path) -> None:
    # prechips availability lists each item a plan's setups use; the stock list
    # reads the same plan the same way, and every prechips:<stem> render
    # refuses a disagreement (prechips_traveler.availability_mismatch). An
    # indexable tool is its holder and its insert; a tool only ``uses`` names
    # counts; a gauge a check reads is the plan tool of that ref, else its own
    # item; a tool no setup uses is no item. A fluid counts from an op's
    # ``fluid`` (through the plan's material) else its setting's (through the
    # setting's), and a ``{{fluid.*}}`` token in the plan's text or a setup's
    # picture; dry is none.
    (tmp_path / "rinse.svg").write_text("<svg><text>{{fluid.steel.finish}}</text></svg>", encoding="utf-8")
    shop = {
        "tools": {
            "ar": {"holder": "ar-holder", "insert": "ar-insert"},
            "jaws": {},
            "spare": {},
            "pins": {},
        },
        "settings": {"tap-brass": {"material": "c360", "fluid": "tap"}},
        "cutting_fluids": {
            "steel": {"materials": ["1018"], "drill": "venom", "tap": "venom", "mill": "dry", "fit": "wd", "finish": "vg32"},
            "copper": {"materials": ["c360"], "tap": "magic"},
        },
    }
    inventory = {
        "tools": {
            "ar-holder": {"status": "on_hand"},
            "ar-insert": {"status": "to_order"},
            "jaws": {"status": "to_order"},
            "spare": {"status": "on_hand"},
        },
        "gauges": {"pins": {"status": "not_received"}, "calipers": {"status": "on_hand"}},
        "consumables": {
            "venom": {"status": "on_hand"},
            "magic": {"status": "not_received"},
            "wd": {"status": "on_hand"},
            "vg32": {"status": "to_order"},
        },
    }
    stock = {"bar": stock_bom.StockRow("bar", "1/4 bar", TO_ORDER)}
    plan = {
        "material_key": "1018",
        "stock_refs": ["bar"],
        "tools": [
            {"id": "ar", "ref": "ar"},
            {"id": "jaws", "ref": "jaws"},
            {"id": "spare", "ref": "spare"},
            {"id": "pins", "ref": "pins"},
            {"id": "own"},
        ],
        "setups": [
            {
                "operations": [
                    {"tool": "ar", "settings": "tap-brass"},
                    {"tool": "own", "fluid": "mill"},
                    {"tool": "own", "fluid": "drill"},
                ]
            },
            {
                "uses": ["jaws"],
                "diagram": {"file": "rinse.svg"},
                "operations": [
                    {"gauge_checks": [{"gauge": "pins"}, {"gauge": "calipers"}]},
                    {"instruction": "Try the pin, {{fluid.fit}} on it."},
                ],
            },
        ],
    }
    assert stock_bom.plan_availability(plan, shop, inventory, stock, tmp_path) == {
        "ar-holder": "on_hand",
        "ar-insert": "to_order",
        "own": "unrecorded",
        "jaws": "to_order",
        "pins": "not_received",
        "calipers": "on_hand",
        "venom": "on_hand",
        "magic": "not_received",
        "vg32": "to_order",
        "wd": "on_hand",
        "bar": "to_order",
    }


def test_load_stock_prefers_shop_description_with_inventory_fallback(tmp_path) -> None:
    # #3121: stock_bom.load_stock reads [stock.<key>].description from the shop
    # directory when present, preserves bought lengths/piece counts and
    # inventory-authoritative alloy overrides, and falls back to _describe(row)
    # for inventory-only stock rows not referenced by any process plan.
    inv_dir = tmp_path / "inv"
    shop_dir = tmp_path / "shop"
    inv_dir.mkdir()
    shop_dir.mkdir()
    (inv_dir / "stock.toml").write_text(
        '[stock.shop-bar]\n'
        'material = "AISI 1018"\n'
        'form = "flat_bar"\n'
        'section_mm = [25.4, 6.35]\n'
        'length_mm = 304.8\n'
        'pieces = 2\n'
        'status = "on_hand"\n'
        '\n'
        '[stock.alloy-override]\n'
        'material = "12L14 free-machining carbon steel, precision ground"\n'
        'form = "round_bar"\n'
        'dia_in = [0.25]\n'
        'status = "to_order"\n'
        '\n'
        '[stock.spare-rod]\n'
        'material = "C360 brass"\n'
        'form = "round_bar"\n'
        'dia_in = [0.25]\n'
        'length_in = [12.0]\n'
        'status = "to_order"\n',
        encoding="utf-8",
    )
    (shop_dir / "common.toml").write_text(
        '[stock.shop-bar]\n'
        'description = "1/4 x 1 in 1018 flat bar (shop description), 12 in length"\n'
        '\n'
        '[stock.alloy-override]\n'
        'description = "AISI 1018 steel, precision ground, round bar, 1/4 in"\n',
        encoding="utf-8",
    )
    rows = stock_bom.load_stock(inv_dir, shop_dir=shop_dir)
    assert rows["shop-bar"].description == "1/4 x 1 in 1018 flat bar (shop description), 2 x 12 in"
    assert rows["alloy-override"].description == "12L14 free-machining carbon steel, precision ground, round bar, Ø1/4"
    assert rows["spare-rod"].description == "C360 brass, round bar, Ø1/4, 12 in"
    # Live repo check: owner-ruled 12L14 ground-round rows keep 12L14 and
    # shop-backed rows keep their bought lengths/piece counts.
    live_rows = stock_bom.load_stock()
    assert live_rows["12l14-ground-round-1-4"].description.startswith("12L14 ")
    assert live_rows["12l14-ground-round-3-8"].description.startswith("12L14 ")
    assert live_rows["1020-dom-tube-1x0120"].description.endswith(", 5 x 41 in")
    assert live_rows["1018-flat-1-4x2-72in"].description.endswith(", 2 x 72 in")
    assert live_rows["1018-flat-3x8"].description.endswith(", 8 in")
    assert live_rows["c360-flat-3-8x1-1-4"].description.endswith(", 4 in")
    assert live_rows["6061-flat-1-2x3-1-2"].description.endswith(", 12.950 in")
    assert "cut to 12.95 in" not in live_rows["6061-flat-1-2x3-1-2"].description

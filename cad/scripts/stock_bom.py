"""Stock bill of materials: every part the shop makes, with the stock, tools,
gauges and cutting fluids its process plan names.

A part is made in the shop unless its stem names a vendor identity (``-vn-``,
cad/docs/subsystem-identities.md): a vendor part is bought finished, cut to
length at most, while bought hardware with added machining is a made part
whatever its registry ``process`` text says (cad/config/parts/*.yaml through
``_config.parts``). A ``-vn-`` part with an enrolled process plan (not a
placeholder) is a modified bought part and is made (owner ruling 2026-11-29
(Pedro), DT-05 counterbores option C: MHA-DT-VN-61's head edge is turned on
the lathe), its blank the registry SKU, as MHA-DT-39's is. Parts
point at what they need from their process plans, never the other way round:
every plan under cad/process (``<stem>/plan.toml``: the enrolled plans of
``_process_plans.TRAVELER_STEMS`` and the placeholder plans that only list a
part's tools until its traveler is written; the directory names the part,
``<stem>`` with ``_`` for ``-``, or a family of parts made on one plan, which
names each under ``[[parts]]``, ``_process_plans.family_parts``) names its
stock in ``stock_refs`` (keys of the
cad/config/shop-equipment/ ``[stock.<key>]`` rows), its tools in
``[[tools]]``, whose ``ref`` is a ``tools`` key of the shop directory
cad/process/shop/ (``_process_plans.load_shop``), its gauges in the
setups' and operations' ``gauge_checks``, whose ``gauge`` is a shop
``gauges`` key, and its non-dry cutting fluids (``_fluid_keys``), whose keys
are shop ``fluids`` keys. A stock row's ``status`` says whether
it is on hand, bought but not received, or still to order. A tool's, gauge's
or consumable's ownership reads the same key in the inventory
(``_shop_equipment.load``),
in whichever of its ``tools``, ``fixtures``, ``consumables``, ``gauges`` and
``holders`` sections holds it: its ``status`` (``on_hand``, ``not_received``,
``to_order`` or ``to_make``), or ``unrecorded`` when there is no record, the
record has no status, or the plan tool has no ``ref``. An indexable turning
tool (a shop record naming a ``holder`` and an ``insert``) reads the less
ready of its holder's and its insert's records. A part without stock
reads one placeholder stock row:
``vendor_sku`` when its registry row names supplier SKUs (bought hardware
reworked in the shop) and its plan names no stock, ``no_stock_record`` for any
other part with a plan but no stock, ``no_traveler`` for a part without a plan.

The output is normalized: one row per part and requirement, ``type`` ``stock``
(``ref`` the stock key), ``tool``, ``gauge`` or ``consumable`` (``ref`` the
shop key),
with that requirement's own ``status``. A part without stock reads one stock
row with its placeholder status, a part without a plan one ``no_traveler``
tool row, and stock no plan names closes the table with its part columns
empty. The md summary line counts the parts ``ready``, ``missing`` and
``no_traveler`` (``readiness``): a part is ready only with no stock, tool,
gauge or consumable missing.

Usage:
    uv run --frozen python cad/scripts/stock_bom.py [--format md|csv|xlsx] [--out PATH]

``xlsx`` writes a Readiness sheet and the table and needs ``--out``.

Exits 2 when a stock row or an inventory record carries an unknown status, an
inventory key sits in two ownership sections, or a plan names an unknown part,
a vendor (``-vn-``) part by a placeholder plan, an unknown stock key, or a tool
``ref``, gauge or cutting fluid missing from the shop: the plans must not
point at a retired or bought identity.
"""

from __future__ import annotations

import argparse
import csv
import enum
import io
import re
import sys
import tomllib
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import xlsxwriter

import _config
import _process_plans
import _shop_equipment
import _telemetry

NO_TRAVELER = "no_traveler"
MM_PER_IN = 25.4
REQUIREMENT_COLUMNS = (
    "number",
    "part",
    "kind",
    "quantity",
    "material",
    "type",
    "ref",
    "item",
    "status",
)
# Excel column widths, in characters, for the REQUIREMENT_COLUMNS cells.
XLSX_WIDTHS = (18, 34, 9, 8, 40, 12, 26, 70, 16)


class StockStatus(enum.Enum):
    ON_HAND = "on_hand"
    NOT_RECEIVED = "not_received"
    TO_ORDER = "to_order"


class StockPlaceholder(enum.Enum):
    """The status of the one stock row a part with no stock row reads."""

    VENDOR_SKU = "vendor_sku"
    NO_STOCK_RECORD = "no_stock_record"
    NO_TRAVELER = "no_traveler"


class ToolStatus(enum.Enum):
    ON_HAND = "on_hand"
    NOT_RECEIVED = "not_received"
    TO_ORDER = "to_order"
    TO_MAKE = "to_make"
    UNRECORDED = "unrecorded"


@dataclass(frozen=True)
class ToolLine:
    ref: str
    name: str
    status: ToolStatus


@dataclass(frozen=True)
class StockRow:
    key: str
    description: str
    status: StockStatus


@dataclass(frozen=True)
class PlanRefs:
    """What one process plan points at, in plan order."""

    stock_keys: tuple[str, ...]
    tools: tuple[ToolLine, ...]
    gauges: tuple[ToolLine, ...] = ()
    consumables: tuple[ToolLine, ...] = ()
    # False for a placeholder plan (``revision = "placeholder"``).
    enrolled: bool = True


@dataclass(frozen=True)
class BomLine:
    stem: str
    number: str
    kind: str
    quantity: str
    material: str
    stock: tuple[StockRow, ...]
    supplier_skus: tuple[str, ...]
    # None when the part has stock rows; else the status its one stock row reads.
    placeholder: StockPlaceholder | None
    # None: the part has no process plan, so its tools are not recorded.
    tools: tuple[ToolLine, ...] | None
    # The gauges its plan's operations check with; empty without a plan.
    gauges: tuple[ToolLine, ...] = ()
    # The non-dry cutting fluids its plan uses; empty without a plan.
    consumables: tuple[ToolLine, ...] = ()


class InventoryError(ValueError):
    pass


def _inch(value_in: float) -> str:
    """Nominal inch size as a fraction when it is a 1/64 multiple, else 3 places."""
    sixty_fourths = round(value_in * 64)
    if abs(sixty_fourths / 64 - value_in) > 1e-6:
        return f"{value_in:.3f}"
    whole, rest = divmod(Fraction(sixty_fourths, 64), 1)
    if rest == 0:
        return str(whole)
    if whole == 0:
        return str(rest)
    return f"{whole}-{rest}"


def _size(row: dict) -> str:
    if "section_mm" in row:
        width, thick = row["section_mm"]
        return f"{_inch(thick / MM_PER_IN)} x {_inch(width / MM_PER_IN)}"
    if "dia_in" in row:
        return " / ".join(f"Ø{_inch(d)}" for d in row["dia_in"])
    if "across_flats_mm" in row:
        return f"{_inch(row['across_flats_mm'] / MM_PER_IN)} hex"
    if "od_mm" in row:
        return f"{_inch(row['od_mm'] / MM_PER_IN)} OD x {row['wall_mm'] / MM_PER_IN:.3f} wall"
    return ""


def _length(row: dict) -> str:
    if "length_mm" in row:
        lengths = [row["length_mm"] / MM_PER_IN]
    else:
        lengths = row.get("length_in", [])
    text = " / ".join(f"{_inch(length)} in" for length in lengths)
    pieces = row.get("pieces")
    if pieces is None:
        return text
    return f"{pieces} x {text}" if text else f"{pieces} pcs"


_MATERIAL_STD_PREFIXES = frozenset({"AISI", "SAE", "ASTM", "UNS", "AMS"})
_SHOP_TRAILING_LENGTH_RE = re.compile(
    r",\s*(?:cut\s+to\s+\d+(?:\.\d+)?\s+in|\d+(?:-\d+/\d+|/\d+)?\s+in\s+length)$",
    re.IGNORECASE,
)


def _leading_alloy_token(material: str) -> str:
    """First non-standard-prefix alloy identifier (e.g. '12L14', '1018', 'O1')."""
    for raw in material.split():
        token = raw.strip(",()").rstrip("-")
        if token and token.upper() not in _MATERIAL_STD_PREFIXES:
            return token
    return ""


def _describe_stock(row: dict, shop_desc: str | None) -> str:
    """Prefer the shop's ``[stock.<key>].description``, preserving bought
    lengths/piece counts and inventory-authoritative alloy overrides."""
    if not isinstance(shop_desc, str) or not shop_desc:
        return _describe(row)
    alloy = _leading_alloy_token(row.get("material", ""))
    if alloy and alloy.lower() not in shop_desc.lower():
        return _describe(row)
    desc = shop_desc
    length = _length(row)
    if length:
        desc, stripped = _SHOP_TRAILING_LENGTH_RE.subn("", desc)
        has_length_clause = any(
            clause.strip().lower() == length.lower() for clause in desc.split(",")
        )
        if stripped or not has_length_clause:
            desc = f"{desc}, {length}"
    return desc


def _describe(row: dict) -> str:
    form = row["form"].replace("_", " ")
    parts = [row["material"], form, _size(row), _length(row)]
    return ", ".join(part for part in parts if part)


def load_stock(
    directory: Path = _shop_equipment.DIRECTORY,
    shop_dir: Path | None = None,
) -> dict[str, StockRow]:
    resolved_shop_dir = (
        shop_dir
        if shop_dir is not None
        else (_process_plans.SHOP_DIR if directory == _shop_equipment.DIRECTORY else None)
    )
    shop_stock = (
        _process_plans.load_shop(resolved_shop_dir).get("stock", {})
        if resolved_shop_dir is not None
        else {}
    )
    rows = {}
    for key, row in _shop_equipment.load(directory)["stock"].items():
        try:
            status = StockStatus(row["status"])
        except (KeyError, ValueError) as exc:
            raise InventoryError(
                f"stock.{key}: bad status {row.get('status')!r}"
            ) from exc
        shop_desc = shop_stock.get(key, {}).get("description")
        description = _describe_stock(row, shop_desc)
        rows[key] = StockRow(key=key, description=description, status=status)
    return rows


def _tool_status(record: dict | None) -> ToolStatus:
    if record is None or "status" not in record:
        return ToolStatus.UNRECORDED
    status = ToolStatus(record["status"])
    if status is ToolStatus.UNRECORDED:
        raise ValueError(record["status"])
    return status


def _least_ready(statuses) -> ToolStatus:
    """The status furthest from on hand, in ``ToolStatus`` order."""
    order = list(ToolStatus)
    return max(statuses, key=order.index)


# Inventory sections a plan tool or gauge's key is owned under: a plan's fixture,
# tape or die stock is a shop ``tools`` record to prechips but a fixtures,
# consumables or holders record here.
OWNERSHIP_SECTIONS = ("tools", "fixtures", "consumables", "gauges", "holders")


def _owned_record(inventory: dict, key: str) -> dict | None:
    """The one inventory record under ``key`` in ``OWNERSHIP_SECTIONS``."""
    found = [s for s in OWNERSHIP_SECTIONS if key in inventory.get(s, {})]
    if len(found) > 1:
        raise ValueError(f"{key!r} is in {' and '.join(found)}")
    return inventory[found[0]][key] if found else None


def _gauge_refs(plan: dict) -> list[str]:
    """The gauges a plan's setups and operations check with, in plan order,
    once each. A ``gauge_checks = "other"`` (prechips: checked by sight or
    feel, no gauge) names none, nor does a ``{ mate = ... }`` entry (accepted
    by trying the named mate, no gauge)."""
    refs = [
        check["gauge"]
        for setup in plan.get("setups", ())
        for checker in (setup, *setup.get("operations", ()))
        if checker.get("gauge_checks") != "other"
        for check in checker.get("gauge_checks", ())
        if "mate" not in check
    ]
    return list(dict.fromkeys(refs))


def _used_tool_ids(plan: dict) -> set[str]:
    """The plan tools its setups use, as prechips' availability derives them:
    an operation's ``tool``, a setup's or operation's ``uses``, and the tool
    whose ``ref`` is a gauge a ``gauge_checks`` reads."""
    by_ref = {tool.get("ref"): tool["id"] for tool in plan.get("tools", ()) if "ref" in tool}
    used = set()
    for setup in plan.get("setups", ()):
        for table in (setup, *setup.get("operations", ())):
            if "tool" in table:
                used.add(table["tool"])
            used.update(table.get("uses", ()))
    used.update(by_ref[ref] for ref in _gauge_refs(plan) if ref in by_ref)
    return used


FLUID_TOKEN = re.compile(r"\{\{fluid\.(?:([a-z][a-z0-9_]*)\.)?([a-z][a-z0-9_]*)\}\}")


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []


def _fluid_product(shop: dict, reference: str, material: str | None) -> str:
    """The product key (or ``dry``) of a fluid reference, as prechips resolves
    it: ``<operation>`` through the group holding ``material``, or
    ``<group>.<operation>``."""
    group, _, operation = reference.rpartition(".")
    table = shop.get("cutting_fluids", {})
    if not group:
        group = next((g for g, record in table.items() if material in record["materials"]), "")
    product = table.get(group, {}).get(operation) if operation != "materials" else None
    if not isinstance(product, str):
        raise ValueError(f"fluid {reference!r} (material {material!r}) resolves to no product")
    return product


def _fluid_keys(plan: dict, shop: dict, plan_dir: Path) -> list[str]:
    """The non-dry fluids a plan uses, as prechips' availability derives them:
    each operation's ``fluid`` (else its setting's, through the setting's
    material), and each ``{{fluid.*}}`` token in the plan's text and in its
    setups' and operations' pictures."""
    material = plan.get("material_key")
    references: list[tuple[str, str | None]] = []
    for setup in plan.get("setups", ()):
        for table in (setup, *setup.get("operations", ())):
            if table is not setup:
                setting = shop.get("settings", {}).get(table.get("settings", ""), {})
                if "fluid" in table:
                    references.append((table["fluid"], material))
                elif "fluid" in setting:
                    references.append((setting["fluid"], setting.get("material")))
            if "diagram" in table:
                picture = plan_dir / table["diagram"]["file"]
                if picture.is_file():
                    text = picture.read_text(encoding="utf-8")
                    references += [(_token_reference(m), material) for m in FLUID_TOKEN.finditer(text)]
    references += [
        (_token_reference(m), material) for text in _strings(plan) for m in FLUID_TOKEN.finditer(text)
    ]
    keys = [_fluid_product(shop, reference, through) for reference, through in references]
    return list(dict.fromkeys(key for key in keys if key != "dry"))


def _token_reference(match: re.Match) -> str:
    return f"{match[1]}.{match[2]}" if match[1] else match[2]


def plan_availability(
    plan: dict, shop: dict, inventory: dict, stock: dict[str, StockRow], plan_dir: Path
) -> dict[str, str]:
    """Inventory key -> status of every item an enrolled plan's setups use,
    the items ``prechips availability`` lists for the same plan: each used
    tool's ref (an indexable tool's holder and insert instead), each gauge no
    plan tool names, each non-dry fluid (``_fluid_keys``; ``plan_dir`` holds
    its pictures), and the stock. ``unrecorded`` where the inventory has no
    status; a tool without a ``ref`` is keyed by its plan id."""
    used = _used_tool_ids(plan)
    keys: list[str] = []
    for tool in plan.get("tools", ()):
        if tool["id"] not in used:
            continue
        record = shop.get("tools", {}).get(tool.get("ref", ""), {})
        if "holder" in record and "insert" in record:
            keys += [record["holder"], record["insert"]]
        else:
            keys.append(tool.get("ref", tool["id"]))
    refs = {tool.get("ref") for tool in plan.get("tools", ())}
    keys += [ref for ref in _gauge_refs(plan) if ref not in refs]
    keys += _fluid_keys(plan, shop, plan_dir)
    items = {
        key: _tool_status(_owned_record(inventory, key)).value for key in keys
    }
    for key in plan.get("stock_refs", ()):
        items[key] = stock[key].status.value if key in stock else ToolStatus.UNRECORDED.value
    return items


def plan_stems() -> tuple[str, ...]:
    """Every ``cad/process/<stem>/plan.toml``, enrolled or placeholder."""
    root = _process_plans.PROCESS_ROOT
    return tuple(sorted(path.parent.name for path in root.glob("*/plan.toml")))


def load_plans(
    stems: tuple[str, ...] | None = None,
    shop_dir: Path = _process_plans.SHOP_DIR,
    equipment_dir: Path = _shop_equipment.DIRECTORY,
) -> dict[str, PlanRefs]:
    """Registry stem -> the stock keys, tools, gauges and cutting fluids its
    process plan names.

    ``stems`` defaults to every plan under cad/process (``plan_stems``). A
    tool's, gauge's or fluid's ownership is the inventory record under its shop
    key in any of ``OWNERSHIP_SECTIONS``; a tool without a ``ref`` has none. An
    indexable turning tool (a shop record naming ``holder`` and ``insert``)
    is owned as the less ready of its holder's and its insert's records.
    """
    shop = _process_plans.load_shop(shop_dir)
    inventory = _shop_equipment.load(equipment_dir)
    errors = []
    by_part = {}
    covered: dict[str, str] = {}  # part -> the plan that lists it

    def line(plan_name: str, kind: str, ref: str, name: str) -> ToolLine | None:
        if ref and ref not in shop.get(kind, {}):
            errors.append(f"{plan_name}: {kind[:-1]} ref {ref!r} not in the shop")
            return None
        record = shop.get(kind, {}).get(ref, {}) if ref else {}
        owned: tuple[str, ...] = (ref,)
        if kind == "tools" and ("holder" in record or "insert" in record):
            parts = (record.get("holder"), record.get("insert"))
            missing = [p for p in parts if p not in shop["tools"]]
            if missing:
                errors.append(
                    f"{plan_name}: tool {ref!r} needs a shop holder and insert, "
                    f"not {missing!r}"
                )
                return None
            owned = parts
        try:
            status = _least_ready(
                _tool_status(_owned_record(inventory, key) if key else None)
                for key in owned
            )
        except ValueError as exc:
            errors.append(f"{plan_name}: {kind[:-1]} {ref!r}: {exc}")
            return None
        return ToolLine(ref=ref, name=name, status=status)

    for stem in plan_stems() if stems is None else stems:
        plan_file = _process_plans.plan_path(stem)
        whole = tomllib.loads(plan_file.read_text(encoding="utf-8"))
        name = plan_file.parent.name
        # A family plan lists each of its parts with the tools and gauges
        # of the setups and operations that part goes through.
        family = _process_plans.family_parts(stem)
        views = {
            part: _process_plans.part_view(whole, part_id)
            for part_id, part in family.items()
        } or {stem: whole}
        for part, plan in views.items():
            used = _used_tool_ids(plan)
            tools = [
                line(name, "tools", tool.get("ref", ""), tool["name"])
                for tool in plan.get("tools", ())
                if not family or tool["id"] in used
            ]
            gauges = [line(name, "gauges", ref, ref) for ref in _gauge_refs(plan)]
            try:
                fluid_refs = _fluid_keys(plan, shop, plan_file.parent)
            except ValueError as exc:
                errors.append(f"{name}: {exc}")
                fluid_refs = []
            consumables = [
                line(
                    name,
                    "fluids",
                    ref,
                    shop.get("fluids", {}).get(ref, {}).get("name", ref),
                )
                for ref in fluid_refs
            ]
            key = part.replace("_", "-")
            # A family plan and a leftover plan of one of its parts would
            # each list it: neither may silently replace the other.
            if key in covered:
                errors.append(f"part {key!r} is covered by two plans: {covered[key]} and {name}")
                continue
            covered[key] = name
            by_part[key] = PlanRefs(
                stock_keys=tuple(plan.get("stock_refs", ())),
                tools=tuple(t for t in tools if t is not None),
                gauges=tuple(g for g in gauges if g is not None),
                consumables=tuple(c for c in consumables if c is not None),
                enrolled=whole.get("revision") == _process_plans.ENROLLED_REVISION,
            )
    if errors:
        raise InventoryError("; ".join(errors))
    return by_part


def _is_made(stem: str, plan: PlanRefs | None = None) -> bool:
    """Made unless ``stem`` is a vendor identity (``-vn-``), bought finished;
    a ``-vn-`` part with an enrolled plan is a modified bought part, made."""
    return "-vn-" not in stem or (plan is not None and plan.enrolled)


def _placeholder(
    plan: PlanRefs | None,
    stock: tuple[StockRow, ...],
    supplier_skus: tuple[str, ...],
) -> StockPlaceholder | None:
    if stock:
        return None
    if supplier_skus:
        return StockPlaceholder.VENDOR_SKU
    if plan is None:
        return StockPlaceholder.NO_TRAVELER
    return StockPlaceholder.NO_STOCK_RECORD


def build_bom(
    registry: dict[str, dict],
    stock: dict[str, StockRow],
    plans: dict[str, PlanRefs],
) -> list[BomLine]:
    made = {
        stem: row for stem, row in registry.items() if _is_made(stem, plans.get(stem))
    }
    errors = [
        f"process plan for {'unknown' if stem not in registry else 'vendor (-vn-)'} part {stem!r}"
        for stem in plans
        if stem not in made
    ]
    errors += [
        f"process plan for {stem!r} names unknown stock {key!r}"
        for stem, plan in plans.items()
        for key in plan.stock_keys
        if key not in stock
    ]
    if errors:
        raise InventoryError("; ".join(errors))

    lines = []
    for stem in sorted(made, key=lambda s: str(made[s].get("number", s))):
        row = made[stem]
        plan = plans.get(stem)
        rows = tuple(stock[key] for key in plan.stock_keys) if plan else ()
        skus = tuple(row.get("supplier_skus", ()))
        quantity = row.get("quantity")
        lines.append(
            BomLine(
                stem=stem,
                number=str(row.get("number", "")),
                kind="fixture" if "-tl-" in stem else "machine",
                quantity="" if quantity is None else str(quantity),
                material=str(
                    row.get("material_specification") or row.get("material") or ""
                ),
                stock=rows,
                supplier_skus=skus,
                placeholder=_placeholder(plan, rows, skus),
                tools=plan.tools if plan else None,
                gauges=plan.gauges if plan else (),
                consumables=plan.consumables if plan else (),
            )
        )
    return lines


class RequirementType(enum.Enum):
    STOCK = "stock"
    TOOL = "tool"
    GAUGE = "gauge"
    CONSUMABLE = "consumable"


@dataclass(frozen=True)
class Requirement:
    """One stock row, tool, gauge or consumable a part needs; part fields empty
    for spare stock."""

    number: str
    part: str
    kind: str
    quantity: str
    material: str
    type: RequirementType
    ref: str
    item: str
    status: str

    def cells(self) -> list[str]:
        return [
            self.number,
            self.part,
            self.kind,
            self.quantity,
            self.material,
            self.type.value,
            self.ref,
            self.item,
            self.status,
        ]


def requirements(lines: list[BomLine], stock: dict[str, StockRow]) -> list[Requirement]:
    """One row per part and stock row, tool, gauge or consumable, then the
    stock no plan names.

    A part with no stock row still gets one stock line (``vendor_sku`` naming
    its supplier SKUs, or an empty ``no_stock_record`` / ``no_traveler``), and
    a part with no process plan one empty ``no_traveler`` tool line, so every
    made part appears under the stock and tool types. Gauge lines come only
    from a plan's ``gauge_checks``, and consumable lines from its non-dry
    cutting fluids (``_fluid_keys``).
    """
    out = []
    for line in lines:
        part = (line.number, line.stem, line.kind, line.quantity, line.material)
        stock_items = [
            (row.key, row.description, row.status.value) for row in line.stock
        ]
        if line.placeholder is not None:
            skus = ", ".join(line.supplier_skus)
            stock_items = [
                ("", f"supplier SKU {skus}" if skus else "", line.placeholder.value)
            ]
        out += [
            Requirement(*part, RequirementType.STOCK, *item) for item in stock_items
        ]
        if line.tools is None:
            out.append(Requirement(*part, RequirementType.TOOL, "", "", NO_TRAVELER))
            continue
        out += [
            Requirement(*part, kind, tool.ref, tool.name, tool.status.value)
            for kind, tools in (
                (RequirementType.TOOL, line.tools),
                (RequirementType.GAUGE, line.gauges),
                (RequirementType.CONSUMABLE, line.consumables),
            )
            for tool in tools
        ]
    named = {row.key for line in lines for row in line.stock}
    out += [
        Requirement(
            "",
            "",
            "",
            "",
            "",
            RequirementType.STOCK,
            row.key,
            row.description,
            row.status.value,
        )
        for row in stock.values()
        if row.key not in named
    ]
    return out


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render_markdown(lines: list[BomLine], stock: dict[str, StockRow]) -> str:
    out = io.StringIO()
    rows = requirements(lines, stock)
    states = [entry.state for entry in readiness(rows)]
    out.write("# Stock BOM\n\n")
    out.write(f"{len(lines)} made parts. Readiness: ")
    out.write(
        ", ".join(f"{state.value}: {states.count(state)}" for state in ReadinessState)
        + ".\n\n"
    )
    out.write("|" + "|".join(REQUIREMENT_COLUMNS) + "|\n")
    out.write("|" + "---|" * len(REQUIREMENT_COLUMNS) + "\n")
    for row in rows:
        out.write("|" + "|".join(_md_escape(cell) for cell in row.cells()) + "|\n")
    return out.getvalue()


def render_csv(lines: list[BomLine], stock: dict[str, StockRow]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(REQUIREMENT_COLUMNS)
    writer.writerows(row.cells() for row in requirements(lines, stock))
    return out.getvalue()


class ReadinessState(enum.Enum):
    READY = "ready"
    MISSING = "missing"
    NO_TRAVELER = "no_traveler"


# Statuses that keep a part from being made now. An ``unrecorded`` tool,
# gauge or consumable counts: the shop's ownership of it is not on record.
MISSING_STOCK = (
    StockStatus.NOT_RECEIVED.value,
    StockStatus.TO_ORDER.value,
    StockPlaceholder.NO_STOCK_RECORD.value,
)
MISSING_TOOLS = tuple(
    status.value for status in ToolStatus if status is not ToolStatus.ON_HAND
)
MISSING_GAUGES = MISSING_TOOLS
MISSING_CONSUMABLES = MISSING_TOOLS
READINESS_COLUMNS = (
    "number",
    "part",
    "missing_stock",
    "missing_tools",
    "missing_gauges",
    "missing_consumables",
    "state",
)


@dataclass(frozen=True)
class PartReadiness:
    number: str
    part: str
    missing_stock: int
    missing_tools: int
    missing_gauges: int
    missing_consumables: int
    state: ReadinessState


def readiness(rows: list[Requirement]) -> list[PartReadiness]:
    """Per part, in BOM order: missing stock, tools, gauges and consumables,
    and its state.

    A part without a process plan reads ``no_traveler`` whatever its counts:
    its tools are not known. Otherwise it is ``ready`` only with nothing missing.
    """
    by_part: dict[str, list[Requirement]] = {}
    for row in rows:
        if row.part:
            by_part.setdefault(row.part, []).append(row)
    out = []
    for part, reqs in by_part.items():
        missing = [
            sum(r.type is kind and r.status in statuses for r in reqs)
            for kind, statuses in (
                (RequirementType.STOCK, MISSING_STOCK),
                (RequirementType.TOOL, MISSING_TOOLS),
                (RequirementType.GAUGE, MISSING_GAUGES),
                (RequirementType.CONSUMABLE, MISSING_CONSUMABLES),
            )
        ]
        state = ReadinessState.READY
        if any(missing):
            state = ReadinessState.MISSING
        if any(r.status == NO_TRAVELER for r in reqs):
            state = ReadinessState.NO_TRAVELER
        out.append(PartReadiness(reqs[0].number, part, *missing, state))
    return out


def _xlsx_list(values: tuple[str, ...]) -> str:
    return "{" + ",".join(f'"{value}"' for value in values) + "}"


def write_xlsx(lines: list[BomLine], stock: dict[str, StockRow], path: Path) -> None:
    """A Readiness sheet of COUNTIFS formulas over the BOM sheet, then the BOM.

    xlsxwriter cannot author a native PivotTable; the formulas keep the summary
    live when the BOM sheet is edited, and carry the values computed here.
    """
    workbook = xlsxwriter.Workbook(str(path))
    header = workbook.add_format({"bold": True})
    cell = workbook.add_format({"text_wrap": True, "valign": "top"})
    summary = workbook.add_worksheet("Readiness")
    sheet = workbook.add_worksheet("BOM")
    sheet.write_row(0, 0, REQUIREMENT_COLUMNS, header)
    rows = requirements(lines, stock)
    quantity = REQUIREMENT_COLUMNS.index("quantity")
    for index, row in enumerate(rows, start=1):
        cells: list = row.cells()
        if row.quantity.isdigit():
            cells[quantity] = int(row.quantity)
        sheet.write_row(index, 0, cells, cell)
    for column, width in enumerate(XLSX_WIDTHS):
        sheet.set_column(column, column, width)
    sheet.freeze_panes(1, 0)
    sheet.autofilter(0, 0, len(rows), len(REQUIREMENT_COLUMNS) - 1)

    last = len(rows) + 1

    def bom_range(name: str) -> str:
        letter = chr(ord("A") + REQUIREMENT_COLUMNS.index(name))
        return f"BOM!${letter}$2:${letter}${last}"

    part, kind, status = bom_range("part"), bom_range("type"), bom_range("status")
    parts = readiness(rows)
    summary.write_row(0, 0, READINESS_COLUMNS, header)
    for index, entry in enumerate(parts, start=1):
        excel_row = index + 1
        match = f"{part},$B{excel_row}"
        summary.write_row(index, 0, (entry.number, entry.part))
        for column, (type_, statuses, value) in enumerate(
            (
                (RequirementType.STOCK, MISSING_STOCK, entry.missing_stock),
                (RequirementType.TOOL, MISSING_TOOLS, entry.missing_tools),
                (RequirementType.GAUGE, MISSING_GAUGES, entry.missing_gauges),
                (
                    RequirementType.CONSUMABLE,
                    MISSING_CONSUMABLES,
                    entry.missing_consumables,
                ),
            ),
            start=2,
        ):
            summary.write_formula(
                index,
                column,
                f'=SUM(COUNTIFS({match},{kind},"{type_.value}",'
                f"{status},{_xlsx_list(statuses)}))",
                None,
                value,
            )
        summary.write_formula(
            index,
            6,
            f'=IF(COUNTIFS({match},{status},"{NO_TRAVELER}")>0,"{NO_TRAVELER}",'
            f"IF(C{excel_row}+D{excel_row}+E{excel_row}+F{excel_row}>0,"
            f'"{ReadinessState.MISSING.value}","{ReadinessState.READY.value}"))',
            None,
            entry.state.value,
        )
    for column, width in enumerate((18, 34, 14, 14, 14, 20, 12)):
        summary.set_column(column, column, width)
    summary.freeze_panes(1, 0)
    summary.autofilter(0, 0, len(parts), len(READINESS_COLUMNS) - 1)

    # Parts per state beside the table.
    summary.write_row(0, 8, ("state", "parts"), header)
    states = [entry.state for entry in parts]
    for index, state in enumerate(ReadinessState, start=1):
        summary.write(index, 8, state.value)
        summary.write_formula(
            index,
            9,
            f"=COUNTIF($G$2:$G${len(parts) + 1},I{index + 1})",
            None,
            states.count(state),
        )
    summary.set_column(8, 8, 14)
    workbook.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--format", choices=("md", "csv", "xlsx"), default="md")
    parser.add_argument("--out", type=Path, help="write here instead of stdout")
    args = parser.parse_args(argv)
    if args.format == "xlsx" and args.out is None:
        parser.error("--format xlsx needs --out")

    try:
        stock = load_stock()
        lines = build_bom(_config.parts(), stock, load_plans())
    except InventoryError as exc:
        _telemetry.error(f"stock_bom: {exc}")
        return 2

    if args.format == "xlsx":
        write_xlsx(lines, stock, args.out)
        return 0
    if args.format == "md":
        text = render_markdown(lines, stock)
    else:
        text = render_csv(lines, stock)
    if args.out is None:
        sys.stdout.write(text)
        return 0
    args.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

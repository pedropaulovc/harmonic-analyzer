"""No traveler prints a shop-record key as if it were a shop item.

A plan's tools reach the shop through ``ref``; prechips prints the record's
name and description, never its key. A key typed into printed text
("aluminium soft jaws (tools.soft-jaws-aluminium-6)") reads to the machinist
as a part number nobody can buy (#3814's traveler review). Every string in an
enrolled plan is printed or is an identifier field that holds a bare key
(``ref``, ``tool``, ``settings``, ``gauge``), so a key cited in printed text
is a leak in either form: dotted (``<section>.<key>``) or spelled out after
its section or "shop" ("(shop vise-pm-6)", "(stock 12l14-ground-round-1-4)",
"(shop key saw-arbor-r8-stepped)"). The sections and keys are read from the
shop directory and the inventory, so a new section or record is covered
without editing this test. Setup and operation pictures print their SVG
``<text>`` the same way. TOML comments are not printed and may cite keys.
"""

from __future__ import annotations

import re
import tomllib
import xml.etree.ElementTree as ET
from collections.abc import Iterator

import pytest

import _process_plans
import _shop_equipment


def _registry_id() -> re.Pattern[str]:
    sections: set[str] = set()
    keys: set[str] = set()
    for document in (_process_plans.load_shop(), _shop_equipment.load()):
        for section, records in document.items():
            if isinstance(records, dict) and all(
                isinstance(record, dict) for record in records.values()
            ):
                sections.add(section)
                keys |= set(records)
    section = "|".join(sorted(map(re.escape, sections)))
    key = "|".join(sorted(map(re.escape, keys), key=len, reverse=True))
    return re.compile(
        rf"\b(?:(?:{section})\.[a-z0-9][a-z0-9-]*"
        rf"|(?:shop(?: key)?|{section}) (?:{key})(?![a-z0-9-]))"
    )


REGISTRY_ID = _registry_id()
SVG_TEXT = "{http://www.w3.org/2000/svg}text"
# Path fields prechips reads and never prints: a picture named
# diagrams/stock.svg is not a printed key.
PATH_KEYS = frozenset({"file", "shop"})


def strings(value: object, where: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield where, value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in PATH_KEYS:
                yield from strings(item, f"{where}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from strings(item, f"{where}[{i}]")


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_no_printed_text_names_a_shop_record_key(stem: str) -> None:
    path = _process_plans.plan_path(stem)
    plan = tomllib.loads(path.read_text(encoding="utf-8"))
    found = [
        f"{where}: {match.group(0)}"
        for where, text in strings(plan, stem)
        for match in REGISTRY_ID.finditer(text)
    ]
    for svg in sorted((path.parent / "diagrams").glob("*.svg")):
        for element in ET.parse(svg).getroot().iter(SVG_TEXT):
            text = "".join(element.itertext())
            found += [f"{svg.name}: {m.group(0)}" for m in REGISTRY_ID.finditer(text)]
    assert not found, "printed shop-record keys (print the item's name):\n" + "\n".join(found)

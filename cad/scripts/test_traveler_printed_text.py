"""What a traveler prints is for the machinist at the machine, who is the owner.

Owner feedback (Pedro, 2026-11-29, on the channel lever's traveler):

- **No provenance.** Who ruled what and when, which listing or logbook a fact
  came from, an issue number or whether a thing is on hand tells the
  machinist nothing at the machine ("Oxpho-Blue (on hand; owner ruling
  2026-11-28: accepted as the drawing's black oxide)"). Provenance stays in
  TOML comments and the inventory's ``cite`` fields, which prechips does not
  print.
- **No owner.** The machinist is the owner: "stop and tell the owner" leaves
  the reader nowhere to go. A failed check says what to do (measure again,
  scrap and remake, take the cut again, note it in the logbook); the shop
  standing page's "A failed check" row says the rest once.
- **Every tool the text names is on the Tools list.** A step that sends the
  machinist to the India stone, while the Tools list does not name a stone,
  is found at the bench. A curated table maps the names a step uses to the
  shop records that satisfy them (best effort: a name not in the table is
  not checked, and no generic word such as "file" is matched).
- **Availability is derived** (owner direction 2026-11-29). The "To buy",
  "Bought, not received" and "To make" rows are prechips', from the
  inventory's one status per item and the setups that use it; no plan writes
  one, and no plan tool or shop record carries a ``status``. A tool a setup's
  text names is in that setup's usage: an operation's ``tool``, a check's
  ``gauge`` or the setup's or an operation's ``uses``, so the row names the
  setup that waits for it.
- **No acceptance statements** (owner 2026-11-30, on the phasing comb's
  "Bond: strength accepted by the shop, not from a data sheet"): who accepts
  a figure, "data sheet" and "on record" are provenance too. prechips printed
  that line from a bond's ``accepted_by``, a key no plan string carries, so
  ``printed_text.check`` also reads each rendered sheet (a render gate in
  ``prechips_traveler.py``).
- **No unqualified "hand"** (owner 2026-11-30): no tool, feed or setting
  cell is "hand", "by hand" or "hand, light". It names what is used ("by
  hand, T-handle tap wrench", "cross-slide handwheel", "saw arm lowered by
  hand") or the op leaves it out.
- **No generic tool names**: a Tools-list entry prints its shop record's
  description, so one that is a bare "Pliers", "Clamp" or "Wrench" leaves
  the machinist to guess which; the record names type and size.
- **Picture leaders draw as lines.** An open ``<path>`` or ``<polyline>``
  fills black unless something sets ``fill="none"``: a bent callout leader
  drawn with the ``arrow`` role (which sets no fill) printed as a black
  triangle on the lever's saw picture.
- **Nothing the standing page says, re-worded** (rule T18; the traveler
  review of 2026-11-30 confirmed each across several sheets):
  ``printed_text.STANDING_REPEATS`` refuses the finishing chemicals'
  protective gear and air, "axes stopped" and the sign's effect on a
  ``G10 L20 P1`` shift, a unit reminder, a list of when to home again, and
  the 3D probe's "spindle off" and "radius short". A step's own value and its
  departure pass.

The printed text is every string of an enrolled plan (its ``[cad]`` binding
and the identifier fields ``ref``, ``tool``, ``settings`` and ``gauge`` hold
keys, not text), the shop's standing page and the descriptions of the shop's
tools, which the Tools tables print.
"""

from __future__ import annotations

import base64
import re
import tomllib
import xml.etree.ElementTree as ET
from collections.abc import Iterator

import pytest

import _process_plans
from printed_text import BUILD_METADATA, OWNER, PROVENANCE, STANDING_REPEATS, VENDOR_SKU, bare_hand, findings

# Fields that hold a key or a path, never printed text.
IDENTIFIERS = frozenset({"ref", "tool", "settings", "gauge", "file", "shop", "cad", "uses", "fluid", "id", "plans"})

# A cut's speed not proven on the machine, and what to do on chatter: the
# standing page's one "Chatter" row says what to do on chatter, and
# prechips marks each proven speed ✓ from the inventory's measured_cuts, with
# the shop's one footnote on every sheet (owner 2026-11-29: "Remove it from
# every op"; mark the feed and speed, not an op per untested cut). "Chatter
# rings" in a bore's acceptance is a finish defect, not this.
CHATTER = re.compile(
    r"chatter-tested|\buntested\b|\bunproven\b|not yet proven|\blisten through\b|\bon chatter\b",
    re.IGNORECASE,
)
CHATTER_ROW = "Chatter"

# (what a step calls the tool, the shop ``tools`` records that satisfy it).
# A plan that names the tool lists one of them, by ``ref`` in its Tools list
# or as the ``gauge`` of a check.
NAMED_TOOLS: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = tuple(
    (re.compile(pattern, flags), frozenset(keys))
    for pattern, flags, keys in (
        (r"\bIndia stone\b|\btwo-grit (?:sharpening )?stone\b|\bsharpening stone\b", re.I, {"india-stone-ib8", "sharpening-stone-two-grit"}),
        (r"\bair chamfer tool\b", re.I, {"air-chamfer-tool"}),
        (r"(?<!junior )\bhacksaw\b", re.I, {"hacksaw-12", "junior-hacksaw"}),
        (r"\bjunior hacksaw\b", re.I, {"junior-hacksaw"}),
        (r"\bneedle files?\b", re.I, {"needle-files-swiss"}),
        (r"\bdeburring set\b", re.I, {"deburring-set"}),
        (r"\bfeeler\b", re.I, {"feeler-gauges"}),
        (r"\btransfer punch", re.I, {"transfer-punches"}),
        (r"\bcentre punch\b", re.I, {"centre-punch-starrett-18a"}),
        (r"\bnumber stamps?\b", re.I, {"number-stamps"}),
        (r"\bpainter's tape\b|\bScotchBlue\b", re.I, {"tape-scotchblue-2090"}),
        (r"\bCA glue\b|\bGH1200\b", 0, {"ca-glue-gh1200"}),
        (r"\bCA accelerator\b", re.I, {"ca-accelerator-starbond"}),
        (r"\baviation snips\b", re.I, {"aviation-snips-straight"}),
        (r"\b220 (?:sanding )?roll\b|\bsanding roll\b", re.I, {"sanding-roll-220"}),
        (r"\bsoft jaws\b", re.I, {"soft-jaws-aluminium-6"}),
        (r"\btorque wrench\b", re.I, {"torque-wrench"}),
        (r"\barbor press\b", re.I, {"arbor-press"}),
        (r"\bBarricade\b", 0, {"barricade-birchwood-casey"}),
        (r"\bstraightedge\b", re.I, {"straightedge", "straightedge-24"}),
        (r"\bprotractor\b", re.I, {"protractor"}),
        (r"\bV-blocks?\b", 0, {"v-blocks"}),
        (r"\bpliers\b", re.I, {"pliers-chain-nose-smooth"}),
        (r"\bdigital angle gauge\b", re.I, {"digital-angle-gauge"}),
        (r"\bcombination square\b", re.I, {"combination-square-starrett-c11h-12"}),
        (r"\bwork stop\b", re.I, {"work-stop-hhip-3900-2125"}),
        (r"\btap guide\b", re.I, {"tap-guide-fisher"}),
        (r"\btouch probe\b|\b3D probe\b", re.I, {"touch-probe-3d"}),
        (r"\bfollow rest\b", re.I, {"follow-rest-pm-1127"}),
        (r"\bsteady rest\b", re.I, {"steady-rest-pm-1127"}),
        (r"\bdead centre\b", re.I, {"dead-centre-mt3"}),
        (r"\blive centre\b", re.I, {"live-centre-mt3"}),
        # The tool, not the knurled head it leaves.
        (r"\bknurl(?:ing)? (?:wheel|tool|holder)\b|\bknurl (?:the|it)\b|\bknurl and\b", re.I, {"knurl-straight-25tpi"}),
        (r"\bball turner\b", re.I, {"ball-radius-turner-lms-2569"}),
        (r"\bdie stock\b", re.I, {"die-stock-13-16"}),
        (r"\b48 in (?:steel )?rule\b", re.I, {"steel-rule-48"}),
        (r"\bgauge blocks?\b", re.I, {"gauge-blocks-mitutoyo"}),
        (r"\bradius gauges?\b", re.I, {"radius-gauges"}),
        (r"\btelescoping gauge", re.I, {"telescoping-gauges-starrett-s579gz"}),
        (r"\b(?:lever|test) indicator\b", re.I, {"dti"}),
        (r"\bsteel wool\b", re.I, {"steel-wool-0"}),
        (r"\bcotton swabs?\b", re.I, {"cotton-swabs"}),
        (r"\bClean Metal Primer\b|\b7780830\b", 0, {"rust-oleum-clean-metal-primer"}),
        (r"\b376855\b|\bblack enamel\b", re.I, {"black-alkyd-enamel"}),
        (r"\bBrass Black\b", 0, {"brass-black-birchwood-casey"}),
        (r"\bCleaner-Degreaser\b", 0, {"cleaner-degreaser-birchwood-casey"}),
        (r"\bwet-or-dry\b|\b600-grit\b", re.I, {"wetordry-paper-600"}),
        (r"\bmetal polish\b|\bSimichrome\b", re.I, {"metal-polish-simichrome"}),
        (r"\bfender washers?\b", re.I, {"mandrel-bolt-set-3-8-16"}),
        (r"\bpen rod MHA-PN-04\b", 0, {"pn-pen-rod-try-rod"}),
        (r"\bcollet holder\b", re.I, {"er32-shank-holder-shars-202-1430"}),
        (r"\bmm collet\b|\bER-32 collets?\b(?! holder)", 0, {"er32-collets-maritool"}),
        (r"\bER-32 (?:nut )?spanner\b", 0, {"er32-spanner-lms-6824"}),
    )
)

SVG = "{http://www.w3.org/2000/svg}"
# prechips palette roles that draw with fill none (prechips.palette.ROLES);
# any other role, ``arrow`` included, leaves an open shape filled black.
STROKE_ONLY_ROLES = frozenset({"leader", "dims", "axis", "hidden", "centre-line", "active-face"})
NOT_DRAWN = frozenset({"defs", "pattern", "marker", "clipPath", "mask", "symbol"})
CLOSED = re.compile(r"[Zz]\s*$")
NUMBER = re.compile(r"-?\d*\.?\d+")
COMMAND = re.compile(r"[A-Za-z]")
# One straight segment: (the commands, the numbers they take) of a path that
# encloses nothing.
STRAIGHT = {("M",): 4, ("M", "L"): 4, ("M", "l"): 4, ("M", "H"): 3, ("M", "h"): 3, ("M", "V"): 3, ("M", "v"): 3}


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
    path = _process_plans.plan_path(stem)
    return _process_plans.resolve_plan_refs(
        tomllib.loads(path.read_text(encoding="utf-8")), path
    )


def shop_printed() -> Iterator[tuple[str, str]]:
    shop = _process_plans.load_shop()
    yield from printed(shop["standing"], "standing")
    yield from printed(shop["notes"], "notes")
    for section in ("tools", "stock"):
        for key, record in shop.get(section, {}).items():
            if not isinstance(record, dict):
                continue
            for field in ("name", "short", "description"):
                if isinstance(record.get(field), str):
                    yield f"{section}.{key}.{field}", record[field]
            for part in ("holder", "insert"):
                sub = record.get(part)
                if isinstance(sub, dict):
                    for field in ("name", "short", "description"):
                        if isinstance(sub.get(field), str):
                            yield f"{section}.{key}.{part}.{field}", sub[field]


def _found(pattern: re.Pattern[str], texts: Iterator[tuple[str, str]]) -> list[str]:
    return [
        f"{where}: …{text[max(0, m.start() - 40) : m.end() + 40]}…"
        for where, text in texts
        for m in pattern.finditer(text)
    ]


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_a_traveler_prints_no_provenance(stem: str) -> None:
    found = _found(PROVENANCE, printed(plan(stem), stem))
    assert not found, "printed provenance (keep it in a TOML comment or a cite):\n" + "\n".join(found)


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_a_traveler_prints_no_build_metadata(stem: str) -> None:
    found = _found(BUILD_METADATA, printed(plan(stem), stem))
    assert not found, "printed build/repo/audit metadata (keep it in TOML comments):\n" + "\n".join(found)


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_a_traveler_prints_no_vendor_skus_outside_stock(stem: str) -> None:
    # Rule T1 allows supplier/SKU in arriving stock/material when stock
    # condition or blank geometry depends on it (e.g. bought sprocket blanks).
    texts = (
        (where, text)
        for where, text in printed(plan(stem), stem)
        if where not in {f"{stem}.stock", f"{stem}.material"}
    )
    found = _found(VENDOR_SKU, texts)
    assert not found, "printed distributor catalog SKU (keep it in TOML comments):\n" + "\n".join(found)


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_a_traveler_never_sends_the_machinist_to_the_owner(stem: str) -> None:
    found = _found(OWNER, printed(plan(stem), stem))
    assert not found, "printed 'owner' (the machinist is the owner: say what to do):\n" + "\n".join(found)


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_no_op_says_a_speed_is_untested_or_what_to_do_on_chatter(stem: str) -> None:
    found = _found(CHATTER, printed(plan(stem), stem))
    assert not found, (
        "printed chatter / untested-speed text (the standing page's Chatter row and the ✓ "
        "prechips derives from measured_cuts say it):\n" + "\n".join(found)
    )


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_no_step_re_words_the_standing_page(stem: str) -> None:
    found = [
        f"{row}: {hit}" for pattern, row in STANDING_REPEATS for hit in _found(pattern, printed(plan(stem), stem))
    ]
    assert not found, "says again what the standing page says (keep the step's own value):\n" + "\n".join(found)


def test_each_standing_repeat_names_a_standing_row() -> None:
    shop = _process_plans.load_shop()
    headings = [
        heading
        for key in shop["standing"]["notes"]
        for heading in (
            [shop["notes"][key].get("title", "")]
            + [label for label, _ in shop["notes"][key].get("rows", [])]
        )
        if heading
    ]
    for _, row in STANDING_REPEATS:
        name = row.partition(" (")[0]
        assert any(heading.startswith(name) for heading in headings), row


@pytest.mark.parametrize(
    "text",
    [
        "Gloves, apron and goggles on. Wipe the levers clean with alcohol.",
        "Gloves and goggles on. Degrease the strap front.",
        "hold by its edges after degreasing; gloves, apron, goggles on",
        "Bench, ventilated",
        "A sawn patch left: with the axes stopped, `G10 L20 P1 Z<the DRO Z + .0100>`; run it again.",
        "Torn: Reset; axes stopped, `G10 L20 P1 Z<the DRO Z + .0020>`; run the file again.",
        "Then `G10 L20 P1 Z<the DRO Z − the written excess>`, the axes stopped, back for the next blank.",
        "`G10 L20 P1 Z<the DRO Z + (the reading − .3000)>`, which lowers Z0 by the excess; run it again.",
        "`G10 L20 P1 Z<the DRO Z + .0100>` lowers Z0 .010; run it again.",
        "shallow: `G10 L20 P1 X<the DRO X + the shortfall>` (X0 toward −X), the file again",
        "`G10 L20 P1 X<the DRO X + s>` moves X0 toward −X by s; rerun the file",
        "G10 L20 P1 Z<the DRO Z + .0100> lowers Z0 .010; run it again.",
        "Every value in inches (mm = in × 25.4).",
        "After homing again here (a power cycle, an E-stop, an alarm or a crash), look at the blank.",
        "since T1 parked (a controller reset, an alarm, a stall or an E-stop): from the homed Z",
        "`G10 L20 P1 Y-.0549` (the ball's centre stops its radius short of Y0)",
        "3D probe in, spindle off, its ball level with the shaft's axis.",
        "3D probe, spindle off: touch the fixed jaw's face.",
        "PM-30MV CNC (FluidNC, CNCjs)",
        "The file starts with an `M6` for T1.",
        "Every file starts with an M6.",
    ],
)
def test_a_standing_repeat_is_caught(text: str) -> None:
    assert any(pattern.search(text) for pattern, _ in STANDING_REPEATS)


@pytest.mark.parametrize(
    "text",
    [
        "A sawn patch left: `G10 L20 P1 Z<the DRO Z + .0100>`; run it again.",
        "Then `G10 L20 P1 Z<the DRO Z − the written excess>`: Z0 goes back for the next blank.",
        "`G10 L20 P1 Z<the DRO Z − s>`, s = .1040 − the largest block that enters + .001; run it again.",
        "`G10 L20 P1 Y<−.0549 + (W − 4.0000)>`, which moves Y0 4.0000 − W toward +Y from the jaw's face.",
        "on the foot end toward +X: `G10 L20 P1 X-.0749` (the probe's radius .0549 plus the .020 skim to its left)",
        "From here to the end of ms-stop-block-04-height do not home.",
        "Only after homing (`$H`) since T1 parked: from the homed Z, MDI `G0 X1.0000`.",
        "the tap guide in the 1/2 in collet, pointed end out, spindle off",
        "Spray outdoors or in a well-ventilated space, at 50–90 °F.",
        "read the highest point on the lever indicator (mm ÷ 25.4)",
        "X0 on the LEFT end, the axes stopped: MDI `G53 G0 Z0`, then `G0 X1.0000`.",
        # A rendered line has no backticks: the shift ends at its own `>`.
        "G10 L20 P1 Z<the DRO Z + .0100>. Check the gap (the .002 shim) the axes stopped.",
        "G10 L20 P1 Z<the DRO Z + .0100>. Then the strap (the next load) moves X0 by hand.",
        "Bench",
    ],
)
def test_a_steps_own_value_or_departure_passes(text: str) -> None:
    assert not any(pattern.search(text) for pattern, _ in STANDING_REPEATS)


def test_the_standing_page_says_chatter_once_and_the_footnote_points_to_it() -> None:
    shop = _process_plans.load_shop()
    rows = [
        (key, label, text)
        for key, block in shop["notes"].items()
        if key in shop["standing"]["notes"]
        for label, text in block.get("rows", [])
    ]
    chatter = [row for row in rows if _found(CHATTER, iter([(row[0], row[2])]))]
    assert [label for _, label, _ in chatter] == [CHATTER_ROW]
    assert "On chatter: Feed Hold and stop the spindle" in chatter[0][2]
    # The sheet note is the ✓ legend; the standing row must not define ✓ again.
    assert "✓" not in chatter[0][2] and "proven" not in chatter[0][2]
    note = shop["sheet"]["unproven_note"]
    assert "✓" in note and "Chatter" in note
    # A sheet with no ✓ prints nothing under the Tools list: the Chatter row
    # already says the speeds are starting values.
    assert shop["sheet"]["all_unproven_note"] == ""


def test_the_shop_prints_no_provenance_and_no_owner() -> None:
    found = (
        _found(PROVENANCE, shop_printed())
        + _found(OWNER, shop_printed())
        + _found(BUILD_METADATA, shop_printed())
        + _found(VENDOR_SKU, shop_printed())
    )
    assert not found, "\n".join(found)


@pytest.mark.parametrize(
    "text",
    [
        "Program ch-fulcrum-keeper-01-far (`cam:ch_fulcrum_keeper`).",
        "Edit plan.toml and run prechips:pd_latch_hook via doit.",
        "R8 stepped saw arbor (owned): 1 in arbor",
        "the owned 1/2 x 6 in bar",
        "0.0549 in (tools.touch-probe-3d)",
        "1018 bar (stock.1018-flat-3x8) in holders.er32-r8",
        "ball runout .0001 (measured_runout.pm-30mv-touch-probe)",
        "1018 CF (the drawing's MATERIAL: Plain Carbon Steel)",
        "1018 CF (the part's spec: 1018)",
        "DXF in the release bundle's pdf folder beside the drawing",
        "Not gauged, the program's interpolated path: profile.",
        "Program posted for 1/4 in end mill.",
        "Finish (drawing: bright machined, oiled): wipe clean.",
        "Wipe clean (FINISH: bright machined, oiled).",
        "Check wall thickness ([dwg.dfm.walls]).",
        "Verify drill entry ([trv.setup.drill-entry]).",
        "Check per trv.inspect.checks.",
    ],
)
def test_build_metadata_is_caught(text: str) -> None:
    assert BUILD_METADATA.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "1/8 in 3-flute carbide end mill (McMaster 88815A18)",
        "HSS 4-flute end mill from the LMS 6784 set",
        "Fisher tap guide (Shars 313-0073)",
        "1/4 in drill (Haas Tooling 03-0060)",
        "1018 bar (OnlineMetals 4807)",
        "1/4-28 screw (MSC 40923906)",
    ],
)
def test_vendor_sku_is_caught(text: str) -> None:
    assert VENDOR_SKU.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "PM-30MV CNC",
        "Program ch-fulcrum-keeper-01-far; it loads no tool.",
        "ScotchBlue 2090 painter's tape and Loctite 638",
        "Mitee-Bite Pitbull 26000 edge clamp",
        "Fisher spring tap guide No. 20 MTG",
        "DWG. NO. MHA-DT-01",
    ],
)
def test_shop_floor_text_passes_metadata_guards(text: str) -> None:
    assert not BUILD_METADATA.search(text) and not VENDOR_SKU.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "Brownells Oxpho-Blue (on hand; owner ruling 2026-11-28: accepted)",
        "delegated ruling 2026-11-26 (Main)",
        "logbook 2026-11-04, tools",
        "not chatter-tested on this end mill (test list #3428)",
        "the maker's step 2",
    ],
)
def test_provenance_is_caught(text: str) -> None:
    assert PROVENANCE.search(text)


@pytest.mark.parametrize("text", ["Outside: stop and tell the owner.", "the owner decides", "ask the owner"])
def test_an_owner_instruction_is_caught(text: str) -> None:
    assert OWNER.search(text)


@pytest.mark.parametrize("text", ["the #47 drill", "#10-32 tap", "to order, not on hand", "the shop's 1/2 in end mill"])
def test_shop_words_are_not_provenance(text: str) -> None:
    assert not PROVENANCE.search(text) and not OWNER.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "strength accepted by the shop, not from a data sheet",
        "Bond: accepted by the shop",
        "alloy not on record",
        "the jaws' step depth is not on record",
    ],
)
def test_an_acceptance_statement_is_caught(text: str) -> None:
    assert PROVENANCE.search(text)


@pytest.mark.parametrize(
    "text", ["The ream is accepted by its mate: the dowel", "the strap is accepted by the inspection below"]
)
def test_an_acceptance_by_a_gauge_or_mate_is_not_provenance(text: str) -> None:
    assert not PROVENANCE.search(text)


def _cells(document: dict, where: str) -> Iterator[tuple[str, str]]:
    """Each tool or setting cell a plan or the shop prints: operations' and
    settings' ``feed``, tools' ``name`` and ``short``."""
    for i, setup in enumerate(document.get("setups", [])):
        for j, op in enumerate(setup.get("operations", [])):
            if isinstance(op.get("feed"), str):
                yield f"{where}.setups[{i}].operations[{j}].feed", op["feed"]
    for section in ("tools", "settings"):
        records = document.get(section, {})
        items = records.items() if isinstance(records, dict) else enumerate(records)
        for key, record in items:
            for field in ("feed", "name", "short", "description"):
                if isinstance(record, dict) and isinstance(record.get(field), str):
                    yield f"{where}.{section}.{key}.{field}", record[field]


ALL_PLANS = sorted(path.parent.name for path in _process_plans.PROCESS_ROOT.glob("*/plan.toml"))


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_no_plan_cell_is_an_unqualified_hand(stem: str) -> None:
    bare = [f"{where}: {value!r}" for where, value in _cells(plan(stem), stem) if bare_hand(value)]
    assert not bare, "name what is used (tap wrench, handwheel, saw arm) or leave the feed out:\n" + "\n".join(bare)


def test_no_shop_cell_is_an_unqualified_hand() -> None:
    bare = [f"{where}: {value!r}" for where, value in _cells(_process_plans.load_shop(), "shop") if bare_hand(value)]
    assert not bare, "\n".join(bare)


@pytest.mark.parametrize(
    "value",
    [
        "hand",
        "by hand",
        "hand, light",
        "Hand feed, steady",
        "hand, light and dry",
        "by hand, steady, cutting oil; back out to clear chips",
    ],
)
def test_a_bare_hand_cell_is_caught(value: str) -> None:
    assert bare_hand(value)


@pytest.mark.parametrize(
    "value",
    [
        "by hand, T-handle tap wrench",
        "carriage and cross-slide handwheels, light",
        "saw arm lowered by hand",
        "tailstock quill by hand",
        "by hand, die stock",
        "3.2 in/min",
    ],
)
def test_a_cell_naming_what_is_used_passes(value: str) -> None:
    assert not bare_hand(value)


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_no_picture_prints_provenance_or_the_owner(stem: str) -> None:
    found = [
        f"{svg.name}: {line}"
        for svg in sorted((_process_plans.plan_path(stem).parent / "diagrams").glob("*.svg"))
        for line in findings(svg.read_text(encoding="utf-8"), check_vendor_sku=True)
    ]
    assert not found, "picture text prints as typed:\n" + "\n".join(found)


def test_the_render_gate_reads_picture_text_and_each_cell_line() -> None:
    picture = '<svg xmlns="http://www.w3.org/2000/svg"><!-- not on record --><title>owner</title>'
    picture += "<text>snips (size not on record)</text><text>the saw&#8217;s vise</text></svg>"
    embedded = base64.b64encode(picture.encode()).decode()
    sheet = (
        f'<html><head><title>owner</title></head><body><img alt="not on record" src="data:image/svg+xml;base64,{embedded}">'
        f'<div>{picture}</div><table><tr><td><div class="text setting-value">3.2 in/min<br>hand</div></td>'
        '<td><div class="tool"><span class="setting-value">cross-slide handwheel</span><br>hand</div>'
        "</td></tr></table></body></html>"
    )
    assert findings(sheet) == [
        "provenance ('on record'): snips (size not on record)",
        "provenance ('on record'): snips (size not on record)",
        "unqualified 'hand' in a tool/settings cell: '3.2 in/min hand'",
        "unqualified 'hand' in a tool/settings cell: 'hand'",
    ]


def test_the_render_gate_breaks_a_line_where_a_block_or_a_placed_tspan_opens() -> None:
    sheet = (
        '<table><tr><td><div class="tool">hand<div>Tap</div></div></td></tr></table>'
        "<p>ask<p>owner</p></p>"
        '<svg><text x="14" y="92"><tspan x="14" y="92">seat</tspan><tspan x="14" y="110">owner</tspan></text></svg>'
    )
    assert findings(sheet) == [
        "owner ('owner'): owner",
        "owner ('owner'): owner",
        "unqualified 'hand' in a tool/settings cell: 'hand Tap'",
    ]


def test_the_render_gate_refuses_a_parenthesised_number_in_a_line_to_type() -> None:
    """Rule T12: FluidNC reads ``(...)`` as a comment, so a number to work out
    is written ``<...>``; a G-code comment after a space, the prose around a
    span and a placeholder pass."""
    sheet = (
        "<p>Over: <code>G10 L20 P1 Z(the DRO Z + .0100)</code>, then <code>G1 X-(R + .0549) F3.0</code>;"
        " under (scrap): <code>G10 L20 P1 Z&lt;the DRO Z + (the reading − .3000)&gt;</code>,"
        " <code>M0 (MSG, CHECK)</code>, <code>M6 T&lt;n&gt;</code>.</p>"
    )
    assert findings(sheet) == [
        "a parenthesis after 'Z' in a line to type is a controller comment; write <...>: 'G10 L20 P1 Z(the DRO Z + .0100)'",
        "a parenthesis after 'X-' in a line to type is a controller comment; write <...>: 'G1 X-(R + .0549) F3.0'",
    ]


GENERIC = frozenset(
    {"pliers", "clamp", "clamps", "wrench", "wrenches", "spanner", "hammer", "mallet", "file", "files",
     "saw", "screwdriver", "punch", "knife", "vise", "tweezers", "cutters", "snips"}
)


def generic_tools(document: dict, shop: dict, where: str) -> list[str]:
    """Each Tools-list entry whose shop description is a bare generic name."""
    found = []
    for tool in document.get("tools", []):
        record = shop["tools"].get(tool.get("ref"), {})
        text = record.get("description") or tool.get("name") or ""
        words = re.sub(r"\b(?:a|an|the|pair of|set of|some)\b", " ", text.lower())
        if " ".join(re.findall(r"[a-z]+", words)) in GENERIC:
            found.append(f"{where}: tool {tool.get('id')!r} prints {text!r}")
    return found


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_listed_tool_names_its_type(stem: str) -> None:
    found = generic_tools(plan(stem), _process_plans.load_shop(), stem)
    assert not found, "name the type and size (chain-nose pliers, smooth jaws, 5 in):\n" + "\n".join(found)


def test_a_generic_tool_name_is_caught() -> None:
    shop = {"tools": {"pliers": {"description": "Pliers"}, "typed": {"description": "Chain-nose pliers, 5 in"}}}
    document = {"tools": [{"id": "a", "ref": "pliers"}, {"id": "b", "ref": "typed"}]}
    assert generic_tools(document, shop, "plan") == ["plan: tool 'a' prints 'Pliers'"]


def _listed(document: dict) -> set[str]:
    """The shop records a plan lists: its tools' refs and its checks' gauges."""
    keys = {tool["ref"] for tool in document.get("tools", []) if "ref" in tool}

    def gauges(value: object) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("gauge"), str):
                keys.add(value["gauge"])
            for item in value.values():
                gauges(item)
        elif isinstance(value, list):
            for item in value:
                gauges(item)

    gauges(document)
    return keys


def unlisted_tools(document: dict, where: str) -> list[str]:
    listed = _listed(document)
    texts = [(w, t) for w, t in printed(document, where) if ".tools[" not in w]
    missing = []
    for pattern, keys in NAMED_TOOLS:
        hit = next(((w, m) for w, t in texts for m in [pattern.search(t)] if m), None)
        if hit and not keys & listed:
            missing.append(f"{hit[0]}: '{hit[1].group(0)}' needs one of {sorted(keys)} in the Tools list")
    return missing


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_tool_a_step_names_is_on_the_tools_list(stem: str) -> None:
    missing = unlisted_tools(plan(stem), stem)
    assert not missing, "\n".join(missing)


def test_a_named_tool_missing_from_the_list_is_caught() -> None:
    document = {
        "tools": [{"id": "files", "ref": "jig-files"}],
        "setups": [{"operations": [{"instruction": "Deburr face B with the India stone laid flat on it."}]}],
    }
    assert unlisted_tools(document, "plan") == [
        "plan.setups[0].operations[0].instruction: 'India stone' needs one of "
        "['india-stone-ib8', 'sharpening-stone-two-grit'] in the Tools list"
    ]
    document["tools"].append({"id": "stone", "ref": "sharpening-stone-two-grit"})
    assert unlisted_tools(document, "plan") == []


def _setup_usage(document: dict, setup: dict) -> set[str]:
    """The shop keys one setup uses, as prechips derives availability: its
    and its operations' ``tool`` and ``uses`` (each plan tool's ``ref``) and
    the gauges their checks read."""
    import stock_bom

    view = {"tools": document.get("tools", []), "setups": [setup]}
    ids = stock_bom._used_tool_ids(view)
    refs = {tool["ref"] for tool in view["tools"] if tool["id"] in ids and "ref" in tool}
    return refs | set(stock_bom._gauge_refs(view))


def named_outside_usage(document: dict, where: str) -> list[str]:
    """Each tool a setup's text names that the setup does not use."""
    missing = []
    for number, setup in enumerate(document.get("setups", []), 1):
        usage = _setup_usage(document, setup)
        texts = list(printed(setup, f"{where}.setups[{number - 1}]"))
        for pattern, keys in NAMED_TOOLS:
            hit = next(((w, m) for w, t in texts for m in [pattern.search(t)] if m), None)
            if hit and not keys & usage:
                missing.append(
                    f"{hit[0]}: '{hit[1].group(0)}' needs one of {sorted(keys)} in "
                    f"Setup {number}'s usage (an operation's tool, a check's gauge, or uses)"
                )
    return missing


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_tool_a_setup_names_is_in_that_setups_usage(stem: str) -> None:
    missing = named_outside_usage(plan(stem), stem)
    assert not missing, "\n".join(missing)


def test_a_named_tool_outside_its_setups_usage_is_caught() -> None:
    document = {
        "tools": [{"id": "stone", "ref": "india-stone-ib8"}, {"id": "tap", "ref": "t"}],
        "setups": [
            {"operations": [{"tool": "tap", "instruction": "Tap the hole."}]},
            {"operations": [{"tool": "tap", "instruction": "Stone the face with the India stone."}]},
        ],
    }
    assert named_outside_usage(document, "plan") == [
        "plan.setups[1].operations[0].instruction: 'India stone' needs one of "
        "['india-stone-ib8', 'sharpening-stone-two-grit'] in Setup 2's usage "
        "(an operation's tool, a check's gauge, or uses)"
    ]
    document["setups"][1]["uses"] = ["stone"]
    assert named_outside_usage(document, "plan") == []


# The rows prechips derives from the inventory, and the labels plans used for
# them before it did.
DERIVED_ROWS = frozenset({"To buy", "Bought, not received", "To make", "Pins to buy", "Waiting on", "To order"})


@pytest.mark.parametrize(
    "stem", sorted(path.parent.name for path in _process_plans.PROCESS_ROOT.glob("*/plan.toml"))
)
def test_no_plan_writes_an_availability_row_or_a_status(stem: str) -> None:
    document = plan(stem)
    written = [
        f"notes[{index}]: {label!r}"
        for index, block in enumerate(document.get("notes", []))
        for label, _text in block.get("rows", [])
        if label in DERIVED_ROWS
    ] + [
        f"tools[{index}] ({tool['id']}).status"
        for index, tool in enumerate(document.get("tools", []))
        if "status" in tool
    ]
    assert not written, "\n".join(written)


def test_no_shop_record_carries_a_status() -> None:
    shop = _process_plans.load_shop()
    assert [
        f"{section}.{key}"
        for section, records in shop.items()
        if isinstance(records, dict)
        for key, record in records.items()
        if isinstance(record, dict) and "status" in record
    ] == []


def filled_open_shapes(root: ET.Element) -> list[str]:
    found = []

    def walk(element: ET.Element, fill: str | None) -> None:
        tag = element.tag.removeprefix(SVG)
        if tag in NOT_DRAWN:
            return
        style_fill = re.search(r"fill:\s*([^;]+)", element.get("style", ""))
        own = element.get("fill") or (style_fill[1].strip() if style_fill else None)
        classes = frozenset((element.get("class") or "").split())
        fill = own or ("none" if classes & STROKE_ONLY_ROLES else fill)
        if tag in {"path", "polyline"} and fill != "none":
            if tag == "polyline":
                # One straight segment (two points) encloses nothing.
                shape = element.get("points") or ""
                open_parts = [] if len(NUMBER.findall(shape)) <= 4 else [shape]
            else:
                # Each subpath fills on its own: one left open with a bend or
                # an arc prints black even when a later subpath closes.
                shape = element.get("d") or ""
                open_parts = [
                    part
                    for part in re.split(r"(?=[Mm])", shape)
                    if part.strip()
                    and not CLOSED.search(part)
                    and STRAIGHT.get(tuple(COMMAND.findall(part)), -1) != len(NUMBER.findall(part))
                ]
            if open_parts:
                found.append(f"<{tag} class={element.get('class')!r} {shape[:40]!r}>")
        for child in element:
            walk(child, fill)

    walk(root, None)
    return found


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_no_picture_fills_an_open_line(stem: str) -> None:
    found = [
        f"{svg.name}: {shape}"
        for svg in sorted((_process_plans.plan_path(stem).parent / "diagrams").glob("*.svg"))
        for shape in filled_open_shapes(ET.parse(svg).getroot())
    ]
    assert not found, 'open shapes that print filled (class="leader" or fill="none"):\n' + "\n".join(found)


def test_a_bent_leader_drawn_as_an_arrow_is_caught() -> None:
    root = ET.fromstring(
        f'<svg xmlns="{SVG[1:-1]}"><path class="arrow" d="M110 172 H50 V152"/>'
        '<path class="leader" d="M10 10 H5 V2"/><g class="leader"><polyline points="1 1 2 2 3 1"/></g>'
        '<path class="arrow" fill="none" d="M0 0 A3 3 0 0 1 3 3"/><path class="part" d="M0 0 H5 V5 Z"/>'
        '<path class="part" style="fill: none ;" d="M0 0 H5 V5"/>'
        '<path class="part" d="M0 0 L10 0 L10 10 M20 20 H30 V30 Z"/></svg>'
    )
    assert filled_open_shapes(root) == [
        "<path class='arrow' 'M110 172 H50 V152'>",
        "<path class='part' 'M0 0 L10 0 L10 10 M20 20 H30 V30 Z'>",
    ]

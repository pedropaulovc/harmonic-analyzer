"""Travelers show where their work-zero numbers come from (#3993).

The owner, reading the sub-plate traveler: "the 3D probe reads X -.5571 on the
LEFT end", and nothing on the sheet says where .5571 comes from. Two rules:

- The shop standing page prints every shop value a traveler's numbers depend
  on (block ``standing-shop-values`` in ``cad/process/shop/standing.toml``),
  so a traveler cites the value by name ("probe radius .0571") instead of a
  bare number. :func:`test_the_standing_page_prints_the_shop_values` holds
  each row to its inventory/shop record (without printing raw record keys on
  the sheet).
- Every work-zero number that is not a bare value shows its terms right
  after it, on both profiles (owner 2026-12-02: the datum prints on both,
  and a pro reader needs the terms to check the reading too). A step zeroes
  with the probe widget (Zero tab, Z zero + setter reference) and puts a
  face not at 0 at its value n by one offset from that zero (the convention
  the owner approved on #4476, 2026-12-12): ``G10 L20 P1 X<the DRO X −
  .5000>`` (left end at −.5000). The offset's n is a sum of signed, named
  terms, which a label naming the place may lead ("the jaw top at +.4405:
  jaw top 1.7695 − parallel height 1.3290"); one named term will do, and two
  or more must add up to n where every term resolves (a literal or the
  plan's ``{{process.*}}`` parameters; a ``{{cad.*}}`` term is held by the
  plan's ``cam.py`` instead). The widget's X or Y zero holds the probe
  radius, so the probe radius is never one of an X or Y offset's terms (a
  face value less the radius is the old touch entry carried over); a face
  put at the radius on purpose names it as the one term ("drum face at
  +probe radius .0571": Y0 at the ball's centre). A reading the operator
  checks ("reads Y -2.5571") is a sum of named terms, one of them the shop
  radius by name, and a Z entry other than zero (a kept hand touch) names
  what it is:
  ``G10 L20 P1 Z.0020`` (the leaf). An X or Y entry set to a value is a
  touch entry, which ``test_traveler_zeroing.py`` refuses.

An n the step writes as words (``Z<the DRO Z + d>``, ``Y<the DRO Y + F/2>``)
is its own derivation, and a number it then works out on the same axis as
an example ("for .500, ``Y<the DRO Y + .2500>``") needs none. A shift with
no widget zero before it in its step (a patch left, a deeper cut) moves a
zero the step already set and is not an entry here.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterator

import pytest

import _process_plans
import _shop_equipment
from test_traveler_inches import printed
from test_traveler_zeroing import IN, plan_texts, probe_radius_in, standing_texts

# A printed number: a literal in inches or a binding, either signed.
_LITERAL = r"[−+-]?\d*\.\d+"
_BINDING = r"[−+-]?\{\{(?:cad|process)\.\w+(?::[^}]*)?\}\}"
VALUE = rf"(?:{_BINDING}|{_LITERAL})"
# An entry the operator types: a whole code span.
SPAN_ENTRY = re.compile(rf"`G10 L20 P[1-6] ([XYZ])({VALUE})`")
# An offset from the DRO; one whose n is a single number, and the widget
# zero it offsets (a Z one after Z zero + setter reference, an X or Y one
# after the Zero tab).
DRO_OFFSET = re.compile(r"`G10 L20 P[1-6] ([XYZ])<the DRO \1 ([^`<>]*)>`")
NUMBER_OFFSET = re.compile(rf"([+−-]) ({VALUE})")
WIDGET_ZERO = {"X": re.compile(r"\bZero tab\b"), "Y": re.compile(r"\bZero tab\b"), "Z": re.compile(r"\bZ zero \+ setter reference\b")}
# A reading off the DRO: every axis value in a clause that opens with
# "reads", up to the clause's end ("reads Y-2.5971 before ..., Y-2.5571 after").
READS = re.compile(r"\breads?\b")
CLAUSE_END = re.compile(r"[.;:](?=\s|$)")
READING = re.compile(rf"(?<![\w{{])([XYZ]) ?({VALUE})(?![\w}}])")
SHOP_RADII = {"probe radius": None}
DERIVATION = re.compile(r"\s\(([^()]*)\)")
# A binary + or − between two terms has a space on each side; a sign does not.
OPERATOR = re.compile(r" ([+−-]) ")
BINDING = re.compile(r"([−+-]?)\{\{(cad|process)\.(\w+)(?::([^}]*))?\}\}")
LITERAL = re.compile(rf"(?<![\w.]){_LITERAL}(?![\w])")


def _number(text: str, params: dict[str, float]) -> float | None:
    """The value a printed number reads, in inches; None for a ``cad`` value
    (or a ``process`` one the plan does not define once)."""
    m = BINDING.fullmatch(text)
    if m is None:
        return float(text.replace("−", "-"))
    sign, scope, key, spec = m[1], m[2], m[3], m[4] or ""
    if scope != "process" or key not in params:
        return None
    value = params[key] / IN if spec.startswith("in") else params[key]
    return -value if sign in ("−", "-") else value


def _bare(axis: str, text: str, params: dict[str, float]) -> bool:
    """Zero, or on X or Y a bare radius (a reading of the ball's centre on
    the face, literal or a parameter that holds it); Z takes no radius."""
    radii = set() if axis == "Z" else {probe_radius_in()}
    if text.lstrip("−+-") in radii:
        return True
    value = _number(text, params)
    return value is not None and round(abs(value), 4) in {0.0, *map(float, radii)}


def _offsets(text: str) -> Iterator[tuple[int, tuple[str, str, str, int, str]]]:
    """Each DRO offset whose n is one number, after its axis's widget zero
    in the same text and not the worked example of a line in words."""
    worded = set()
    for m in DRO_OFFSET.finditer(text):
        axis, n = m[1], m[2].strip()
        number = NUMBER_OFFSET.fullmatch(n)
        if number is None:
            worded.add(axis)
            continue
        if axis in worded or not WIDGET_ZERO[axis].search(text, 0, m.start()):
            continue
        sign, value = number[1], number[2].lstrip("+")
        if sign != "+":
            value = value[1:] if value[0] in "−-" else f"−{value}"
        yield m.start(), ("offset", axis, value, m.end(), m[0])


def entries(text: str) -> list[tuple[str, str, str, int, str]]:
    """(kind, axis, value, end, as printed) for each work-zero entry, in
    order: a Z ``entry`` set to a value, a ``reading`` and an ``offset``.
    An X or Y entry set to a value is a touch entry
    (``test_traveler_zeroing.py``)."""
    found = {m.start(): ("entry", m[1], m[2], m.end(), m[0]) for m in SPAN_ENTRY.finditer(text) if m[1] == "Z"}
    found.update(_offsets(text))
    for r in READS.finditer(text):
        end = CLAUSE_END.search(text, r.end())
        clause_end = end.start() if end else len(text)
        for m in READING.finditer(text, r.end(), clause_end):
            found.setdefault(m.start(), ("reading", m[1], m[2], m.end(), f"reads {m[0]}"))
    return [found[key] for key in sorted(found)]


def _terms(derivation: str) -> list[tuple[str, str]]:
    """(sign, term) for each term of a derivation, the first signed +."""
    parts = OPERATOR.split(f" + {derivation.strip()}")
    return list(zip(parts[1::2], parts[2::2]))


def _term_value(term: str) -> str | None:
    """The one number a term carries, as printed; None unless exactly one."""
    values = [m[0] for m in BINDING.finditer(term)]
    bare = BINDING.sub("", term)
    values += [m[0] for m in LITERAL.finditer(bare)]
    return values[0] if len(values) == 1 else None


def derivation_findings(text: str, params: dict[str, float]) -> list[str]:
    found = []
    for kind, axis, value, end, shown in entries(text):
        if kind != "offset" and _bare(axis, value, params):
            continue
        d = DERIVATION.match(text, end)
        if d is None:
            example = {"offset": "(left end at −.5000)", "reading": "(left end −.5000 − probe radius .0571)"}.get(kind, "(the leaf)")
            found.append(f"{shown}: no derivation after it (#3993: {shown} {example})")
            continue
        inside = d[1]
        # An offset's terms may follow a label naming the place n puts the
        # face at: (the jaw top at +.4405: jaw top 1.7695 − parallel 1.3290).
        terms = _terms(inside.rsplit(": ", 1)[-1] if kind == "offset" else inside)
        # A face value less the probe radius is the old touch entry carried
        # over: the widget's zero already holds the radius. One term may name
        # it, a face put at the radius on purpose (Y0 at the ball's centre).
        if kind == "offset" and axis != "Z" and len(terms) > 1 and any(name in term for _, term in terms for name in SHOP_RADII):
            found.append(f"{shown} ({inside}): the widget's zero holds the probe radius; a face value and the radius is the old touch entry")
            continue
        # One term names the value: an offset's place, a Z entry's leaf, a
        # reading with the ball centred in a bore (the DRO halved).
        centred = kind == "reading" and re.search(r"\bcent(?:re|er)\b", inside)
        if len(terms) == 1 and (kind == "offset" or axis == "Z" or centred):
            if not re.search(r"[A-Za-z]{2}", BINDING.sub("", inside)):
                found.append(f"{shown} ({inside}): the derivation does not name what the value is")
            continue
        if len(terms) < 2:
            found.append(f"{shown} ({inside}): an X or Y reading is a sum of named terms, one a shop radius")
            continue
        values = []
        for sign, term in terms:
            number = _term_value(term)
            if number is None or not re.search(r"[A-Za-z]{2}|\b[A-Z]\b", BINDING.sub("", term)):
                found.append(f"{shown} ({inside}): term {term!r} needs one number and its name")
                values = None
                break
            values.append((sign, term, number))
        if values is None:
            continue
        if kind == "reading" and axis != "Z":
            radii = [(term, number) for _, term, number in values if any(name in term for name in SHOP_RADII)]
            if len(radii) != 1:
                found.append(f"{shown} ({inside}): names no shop radius (probe radius {probe_radius_in()})")
                continue
            term, number = radii[0]
            want = probe_radius_in()
            bound = number.lstrip("−+-") == "{{process.probe_radius_mm:in.4dot}}"
            if number.lstrip("−+-") != want and not bound:
                found.append(f"{shown} ({inside}): {number} is not the shop's {term.strip()} {want}")
                continue
        total = 0.0
        for sign, _, number in values:
            read = _number(number, params)
            if read is None:
                total = None
                break
            total += -read if sign in "−-" else read
        entry = _number(value, params)
        if total is not None and entry is not None and abs(total - entry) > 0.00015:
            found.append(f"{shown} ({inside}): the terms add up to {total:+.4f}, not {entry:+.4f}")
    return found


def _parameters(plan: dict) -> dict[str, float]:
    """The plan's numeric ``[parameters]``; a family plan's part value only
    where every part that defines it agrees."""
    tables = [plan.get("parameters", {})]
    parts = plan.get("parts", [])
    tables += [part.get("parameters", {}) for part in (parts.values() if isinstance(parts, dict) else parts)]
    seen: dict[str, set[float]] = {}
    for table in tables:
        for key, value in table.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                seen.setdefault(key, set()).add(float(value))
    return {key: values.pop() for key, values in seen.items() if len(values) == 1}


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_work_zero_entry_shows_its_derivation(stem: str) -> None:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    params = _parameters(plan)
    found = [f"{where}: {f}" for where, text in plan_texts(stem) for f in derivation_findings(text, params)]
    assert found == [], "\n".join(found)


@pytest.mark.parametrize(
    "text",
    [
        "the 3D probe reads X -.5571 on the LEFT end",
        "the probe reads X -.5571 (its .0571 radius plus the .500 end)",
        "the probe reads X -.5571 (left end −.5000 − probe radius .0550)",
        "the probe reads X -.5571 (left end −.5000 − probe radius .0649)",
        "the probe reads X -.5571 (−.5000 − probe radius .0571)",
        "the probe reads X -.1749 (left end −.1000 − edge finder radius .0749)",
        "the probe reads X -.5571 (left end −.5000 − corner radius .0571)",
        "`G10 L20 P1 Z.0200`.",
        "`G10 L20 P1 Z.0200` (.0200)",
        "`G10 L20 P1 Z.1000`.",
        "`G10 L20 P1 Z-.0571`.",
        "the probe reads Y-2.5971 (front edge −2.5000 − edge stock .0400 − probe radius .0571) before, Y-2.5571 after.",
        "it reads Y-2.5571 (front edge −2.5000 − probe radius .0571) and Z .1970 once faced.",
        # An offset after the widget's zero (#4476): its n shows its terms,
        # which never name the probe radius the widget's zero holds.
        "Zero tab X, corner BL: on the left end. `G10 L20 P1 X<the DRO X − .5000>`.",
        "Zero tab X, corner BL: on the left end. `G10 L20 P1 X<the DRO X − .5000>` (−.5000)",
        "Zero tab X, corner BL: on the left end. `G10 L20 P1 X<the DRO X − .5571>` (left end −.5000 − probe radius .0571)",
        "Zero tab Y, corner TL: on the pin. `G10 L20 P1 Y<the DRO Y + .2761>` (pin radius .2190 + probe radius .0571)",
        "Zero tab Y, corner BL: on the fixed jaw. `G10 L20 P1 Y<the DRO Y − .0060>` (W 3.9940 − 4.0100 nominal)",
        "Zero tab Y, corner BL: on the fixed jaw. `G10 L20 P1 Y<the DRO Y + {{process.y_off_mm:in.4dot}}>`.",
        "Ball over the pad: Z zero + setter reference, then `G10 L20 P1 Z<the DRO Z + .0200>`, then Setter reference with current tool.",
        "Ball over the pad: Z zero + setter reference, then `G10 L20 P1 Z<the DRO Z + .0200>` (.0200), then Setter reference with current tool.",
        "Z zero + setter reference, then `G10 L20 P1 Z<the DRO Z + .8335>` (jaw top 1.7695 − parallels .500 − shank .4260)",
        "Z zero + setter reference on the jaw top: `G10 L20 P1 Z<the DRO Z + .4405>` (the jaw top at +.4405: jaw top 1.7695 − parallel height 1.2500)",
    ],
)
def test_a_bare_or_wrong_derivation_is_caught(text: str) -> None:
    assert derivation_findings(text, {}) != []


@pytest.mark.parametrize(
    "text",
    [
        "the 3D probe reads X -.5571 (left end −.5000 − probe radius .0571) on the LEFT end",
        "`G10 L20 P1 Z0`",
        "`G10 L20 P1 Z.0200` (the skim)",
        "`G10 L20 P1 Z{{process.end_skim_mm:in.4dot}}` (the {{process.end_skim_mm:in.3dot}} skim)",
        "`G10 L20 P1 Z<the DRO Z + .0100>`",
        "the probe reads Y-2.5971 (front edge −2.5000 − edge stock .0400 − probe radius .0571) before, Y-2.5571 (front edge −2.5000 − probe radius .0571) after.",
        "it reads X .0571 at Y0 and Z .1970 (the thickness target).",
        "Zero tab X, corner BL: on the left end. `G10 L20 P1 X<the DRO X − .5000>` (left end at −.5000)",
        "Zero tab Y, corner BL: on the fixed jaw. W = 3.9940 enters `G10 L20 P1 Y<the DRO Y − .0060>` (W 3.9940 − 4.0000 nominal)",
        "Zero tab Y, corner TL: on the pin's far side. `G10 L20 P1 Y<the DRO Y + .2190>` (pin radius .2190)",
        "Zero tab X, corner BL: on the left end. `G10 L20 P1 X<the DRO X + {{process.x_off_mm:in.4dot}}>` (left end {{cad.end_in:.4dot}} − skim {{process.skim_mm:in.4dot}})",
        "Zero tab Y, corner BL, on the fixed jaw; then `G10 L20 P1 Y<the DRO Y + F/2>` (F the reading: the jaw's face at half of it); for .500, `G10 L20 P1 Y<the DRO Y + .2500>`.",
        "Ball over the pad: Z zero + setter reference. SHORT back: then `G10 L20 P1 Z<the DRO Z − .0300>` (takes .0200), and Setter reference with current tool.",
        "Z zero + setter reference, then `G10 L20 P1 Z<the DRO Z + .8335>` (jaw top 1.7695 − parallels .500 − shank .4360), then Setter reference with current tool.",
        # No widget zero before it in the step: a shift, not an entry.
        "Sawn patch left: `G10 L20 P1 X<the DRO X − .0100>` and rerun.",
        "Z zero + setter reference on the jaw top: `G10 L20 P1 Z<the DRO Z + .4405>` (the jaw top at +.4405: jaw top 1.7695 − parallel height 1.3290), then Setter reference with current tool.",
        "Zero tab Y, corner BL: on the drum. `G10 L20 P1 Y<the DRO Y + .0571>` (drum face at +probe radius .0571); Y0 at the ball's centre.",
    ],
)
def test_a_shown_derivation_passes(text: str) -> None:
    assert derivation_findings(text, {}) == []


def test_bound_terms_must_add_up() -> None:
    params = {"x_off_mm": 0.1171 * IN, "skim_mm": 0.06 * IN}
    good = "Zero tab X, corner BL: on the left end. `G10 L20 P1 X<the DRO X − {{process.x_off_mm:in.4dot}}>` (left end −{{process.skim_mm:in.4dot}} skim − stock .0571)"
    assert derivation_findings(good, params) == []
    assert derivation_findings(good, {**params, "skim_mm": 0.07 * IN}) != []


def _in(mm: float) -> str:
    """Inches as the standing page prints a shop size: three places, four
    where the fourth is not zero, no leading zero."""
    text = f"{mm / IN:.4f}"
    return (text[:-1] if text.endswith("0") else text).removeprefix("0")


def shop_value_rows() -> dict[str, str]:
    page = tomllib.loads((_process_plans.SHOP_DIR / "standing.toml").read_text(encoding="utf-8"))
    assert "standing-shop-values" in page["standing"]["notes"], "the standing page prints the shop values block"
    return dict(page["notes"]["standing-shop-values"]["rows"])


def _expected_rows() -> Iterator[tuple[str, str, list[str]]]:
    """(row, record, each value as printed) for every shop value a traveler's
    numbers depend on."""
    inventory = _shop_equipment.load()
    shop = _process_plans.load_shop()
    probe = inventory["cnc"]["touch-probe"]
    yield "Probe radius", "cnc.touch-probe", [probe_radius_in(), f"{probe['effective_tip_dia_mm']:g} mm"]
    body = inventory["gauges"]["touch-probe-3d"]
    # The WP-500's body: the vendor's nominal figures, printed to three places.
    def nominal(mm: float) -> str:
        return f"{mm / IN:.3f}".removeprefix("0")

    yield "Probe body", "gauges.touch-probe-3d", [
        f"Ø{nominal(body['body_diameter_mm'])}",
        f"{nominal(body['body_length_mm'])} long",
        f"{nominal(body['body_face_to_ball_centre_mm'])} above the ball's centre",
    ]
    ball = shop["tools"]["touch-probe-3d"]["diameter_mm"]
    yield "Ball radius", "tools.touch-probe-3d", [_in(ball / 2), f"Ø{ball:g} mm"]
    vise = shop["workholding"]["vise-pm-6"]
    yield "PM 6 in vise", "workholding.vise-pm-6", [
        _in(vise["jaw_height_mm"]),
        _in(vise["jaw_width_mm"]),
        _in(vise["opening_mm"]),
        _in(vise["bed_height_mm"]),
    ]
    long_set = inventory["fixtures"]["parallels-lms-1232"]
    long_sizes = ["1/8", "6 in long", "1/2", "1-5/8"]
    assert all(size in long_set["note"] for size in long_sizes)
    yield "Parallels", "fixtures.parallels-lms-1232", ["6 long", "1/2 to 1-5/8 high by 1/8"]


def test_the_standing_page_prints_the_shop_values() -> None:
    rows = shop_value_rows()
    wrong = []
    for name, record, values in _expected_rows():
        text = rows.get(name)
        if text is None:
            wrong.append(f"no row {name!r}")
            continue
        wrong += [f"{name}: {value!r} not printed (record {record})" for value in values if value not in text]
    assert wrong == [], "\n".join(wrong)


def test_the_standing_page_names_the_radius_its_zeroing_row_uses() -> None:
    texts = dict(standing_texts())
    zeroing = next(text for text in texts.values() if "the trigger the controller latched" in text)
    assert f"plus or minus the probe radius, {probe_radius_in()}" in zeroing
    assert "`G10 L20 P1 X<the DRO X + n>` puts the face just zeroed at n" in zeroing
    assert derivation_findings(zeroing, {}) == []
    assert all(derivation_findings(text, {}) == [] for _, text in printed(texts, "standing"))


def test_the_standing_example_offset_shows_its_terms() -> None:
    # The shop values block's own example is an offset the rules check:
    # its terms are shop values by name and add up to n.
    text = shop_value_rows()["How a traveler uses them"]
    assert [kind for kind, *_ in entries(text)] == ["offset"]
    assert derivation_findings(text, {}) == []
    assert "then Setter reference with current tool" in text

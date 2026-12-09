"""Travelers show where their work-zero numbers come from (#3993).

The owner, reading the sub-plate traveler: "the 3D probe reads X -.5571 on the
LEFT end", and nothing on the sheet says where .5571 comes from. Two rules:

- The shop standing page prints every shop value a traveler's numbers depend
  on, with its value and the record it comes from (block
  ``standing-shop-values`` in ``cad/process/shop/standing.toml``), so a
  traveler cites the value by name ("probe radius .0571") instead of a bare
  number. :func:`test_the_standing_page_prints_the_shop_values` holds each row
  to its record.
- Every work-zero entry that is not a bare value shows its terms right after
  it, on both profiles (owner 2026-12-02: the datum prints on both, and a pro
  reader needs the terms to check the reading too). An X or Y entry set
  with the 3D probe or the edge finder other than the bare radius is a sum of
  named terms, one of them a named shop radius:
  ``G10 L20 P1 X-.5571`` (left end −.5000 − probe radius .0571); a reading
  the operator checks ("reads Y -2.5571") likewise. A Z entry other than zero
  names what it is: ``G10 L20 P1 Z.0200`` (the skim). Where every term
  resolves (a literal or the plan's ``{{process.*}}`` parameters), the terms
  must add up to the entry; a ``{{cad.*}}`` term is held by the plan's
  ``cam.py`` instead, so the sum is not checked here.

A line the builder works out (``Z<the DRO Z + d>``) is its own derivation and
is not an entry here.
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
SPAN_ENTRY = re.compile(rf"`G10 L20 P1 ([XYZ])({VALUE})`")
# A reading off the DRO: every axis value in a clause that opens with
# "reads", up to the clause's end ("reads Y-2.5971 before ..., Y-2.5571 after").
READS = re.compile(r"\breads?\b")
CLAUSE_END = re.compile(r"[.;:](?=\s|$)")
READING = re.compile(rf"(?<![\w{{])([XYZ]) ?({VALUE})(?![\w}}])")
SHOP_RADII = {"probe radius": None, "edge finder radius": ".1000"}
DERIVATION = re.compile(r"\s\(([^()]*)\)")
# A binary + or − between two terms has a space on each side; a sign does not.
OPERATOR = re.compile(r" ([+−-]) ")
BINDING = re.compile(r"([−+-]?)\{\{(cad|process)\.(\w+)(?::([^}]*))?\}\}")
LITERAL = re.compile(rf"(?<![\w.]){_LITERAL}(?![\w])")
EDGE_FINDER_RADIUS = SHOP_RADII["edge finder radius"]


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
    """Zero, or on X or Y a bare radius (the standing Zeroing row's own
    entry, literal or a parameter that holds it); a Z touch takes no radius."""
    radii = set() if axis == "Z" else {probe_radius_in(), EDGE_FINDER_RADIUS}
    if text.lstrip("−+-") in radii:
        return True
    value = _number(text, params)
    return value is not None and round(abs(value), 4) in {0.0, *map(float, radii)}


def entries(text: str) -> list[tuple[str, str, int, str]]:
    """(axis, value, end, as printed) for each work-zero entry, in order."""
    found = {m.start(): (m[1], m[2], m.end(), m[0]) for m in SPAN_ENTRY.finditer(text)}
    for r in READS.finditer(text):
        end = CLAUSE_END.search(text, r.end())
        clause_end = end.start() if end else len(text)
        for m in READING.finditer(text, r.end(), clause_end):
            found.setdefault(m.start(), (m[1], m[2], m.end(), f"reads {m[0]}"))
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
    for axis, value, end, shown in entries(text):
        if _bare(axis, value, params):
            continue
        d = DERIVATION.match(text, end)
        if d is None:
            example = "(the skim)" if axis == "Z" else "(left end −.5000 − probe radius .0571)"
            found.append(f"{shown}: no derivation after it (#3993: {shown} {example})")
            continue
        inside = d[1]
        terms = _terms(inside)
        # A zero set with the ball centred in a bore (the DRO halved) holds
        # no radius: one term naming the centre.
        centred = axis != "Z" and len(terms) == 1 and re.search(r"\bcent(?:re|er)\b", inside)
        if (axis == "Z" or centred) and len(terms) == 1:
            if not re.search(r"[A-Za-z]{2}", BINDING.sub("", inside)):
                found.append(f"{shown} ({inside}): the derivation does not name what the value is")
            continue
        if len(terms) < 2:
            found.append(f"{shown} ({inside}): an X or Y entry is a sum of named terms, one a shop radius")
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
        radii = [(term, number) for _, term, number in values if any(name in term for name in SHOP_RADII)]
        if axis != "Z":
            if len(radii) != 1:
                found.append(f"{shown} ({inside}): names no shop radius (probe radius {probe_radius_in()})")
                continue
            term, number = radii[0]
            want = EDGE_FINDER_RADIUS if "edge finder radius" in term else probe_radius_in()
            bound = number.lstrip("−+-") == "{{process.probe_radius_mm:in.4dot}}" and want != EDGE_FINDER_RADIUS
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
        "the LEFT end toward +X, `G10 L20 P1 X-.1171`.",
        "`G10 L20 P1 X-.1171` (its .0571 radius plus the .060 skim)",
        "`G10 L20 P1 X-.5571` (left end −.5000 − probe radius .0550)",
        "`G10 L20 P1 X-.5571` (left end −.5000 − probe radius .0649)",
        "`G10 L20 P1 X-.5571` (−.5000 − probe radius .0571)",
        "`G10 L20 P1 Z.0200`.",
        "`G10 L20 P1 Z.0200` (.0200)",
        "`G10 L20 P1 Y{{process.y_set_mm:in.4dot}}`.",
        "`G10 L20 P1 X-.1749` (left end −.1000 − edge finder radius .0749)",
        "`G10 L20 P1 Z.1000`.",
        "`G10 L20 P1 Z-.0571`.",
        "the probe reads Y-2.5971 (front edge −2.5000 − edge stock .0400 − probe radius .0571) before, Y-2.5571 after.",
        "it reads Y-2.5571 (front edge −2.5000 − probe radius .0571) and Z .1970 once faced.",
        "`G10 L20 P1 X-.5571` (left end −.5000 − corner radius .0571)",
    ],
)
def test_a_bare_or_wrong_derivation_is_caught(text: str) -> None:
    assert derivation_findings(text, {}) != []


@pytest.mark.parametrize(
    "text",
    [
        "the 3D probe reads X -.5571 (left end −.5000 − probe radius .0571) on the LEFT end",
        "`G10 L20 P1 X-.1171` (left end −.0600 skim − probe radius .0571)",
        "`G10 L20 P1 X.1000` (its .100 radius)",
        "`G10 L20 P1 Y-.0571`; `G10 L20 P1 Z0`",
        "`G10 L20 P1 Z.0200` (the skim)",
        "`G10 L20 P1 Z{{process.end_skim_mm:in.4dot}}` (the {{process.end_skim_mm:in.3dot}} skim)",
        "`G10 L20 P1 Z<the DRO Z + .0100>`",
        "`G10 L20 P1 X{{process.x_set_mm:in.4dot}}` (left end {{cad.end_in:.4dot}} − probe radius .0571)",
        "W = 3.9940 enters `G10 L20 P1 Y-.0631` (W 3.9940 − 4.0000 nominal − probe radius .0571)",
        "`G10 L20 P1 Y.2761` (pin radius .2190 + probe radius .0571)",
        "the probe reads Y-2.5971 (front edge −2.5000 − edge stock .0400 − probe radius .0571) before, Y-2.5571 (front edge −2.5000 − probe radius .0571) after.",
        "it reads X .0571 at Y0 and Z .1970 (the thickness target).",
    ],
)
def test_a_shown_derivation_passes(text: str) -> None:
    assert derivation_findings(text, {}) == []


def test_bound_terms_must_add_up() -> None:
    params = {"x_set_mm": -0.1171 * IN, "skim_mm": 0.06 * IN}
    good = "`G10 L20 P1 X{{process.x_set_mm:in.4dot}}` (left end −{{process.skim_mm:in.4dot}} skim − probe radius .0571)"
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
    finder = inventory["tools"]["edge-finder"]
    tip = re.search(r"(\.\d{3}) in", finder["name"])[1]
    assert f"{float(tip) / 2:.4f}".removeprefix("0") == EDGE_FINDER_RADIUS
    yield "Edge finder radius", "tools.edge-finder", [EDGE_FINDER_RADIUS, tip]
    vise = shop["workholding"]["vise-pm-6"]
    yield "PM 6 in vise", "workholding.vise-pm-6", [
        _in(vise["jaw_height_mm"]),
        _in(vise["jaw_width_mm"]),
        _in(vise["opening_mm"]),
        _in(vise["bed_height_mm"]),
    ]
    parallels = inventory["fixtures"]["parallels-lms-6745"]
    sizes = ["1/8", "1/2", "1/16", "9/64", "5/32"]
    assert all(size in parallels["note"] for size in sizes)
    yield "Parallels", "fixtures.parallels-lms-6745", sizes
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
        if f"({record})" not in text:
            wrong.append(f"{name}: does not name its record ({record})")
    assert wrong == [], "\n".join(wrong)


def test_the_standing_page_names_the_radius_its_zeroing_row_uses() -> None:
    texts = dict(standing_texts())
    zeroing = next(text for text in texts.values() if "the trigger the controller latched" in text)
    assert f"plus or minus the probe radius, {probe_radius_in()}" in zeroing
    assert f"`G10 L20 P1 X<n − {probe_radius_in()}>` touching toward +X" in zeroing
    assert derivation_findings(zeroing, {}) == []
    assert all(derivation_findings(text, {}) == [] for _, text in printed(texts, "standing"))

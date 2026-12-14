"""Printed-text rulings a clean merge can carry in silently (#877 round 4).

A conflict marks a merge that needs a ruling; stale printed text that merges
cleanly does not. The #877 checklist's printed-text rows are therefore pinned
here as assertions on the merge head. A row whose fix has not reached #877 yet
is a strict xfail naming the PR that brings it. When that PR merges, the xfail
XPASSes and fails the suite until its marker is removed, and from then on a
regression fails outright.
"""

from __future__ import annotations

import ast
import functools
import re
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parent
PARTS = SCRIPTS.parent / "config" / "parts"

# Printed text cites no internal governance (Main, S1 round 5; fleet ruling
# 2026-09-26 from the #857 Codex P2): rubric IDs ([dwg.*], [trv.*]), rule
# numbers, ruling ids (U41), policy, rulings, exceptions, "accepted", book
# fidelity.  S1's drive-train package audit covers RULE n, Unn, POLICY, RULING
# and NAMED/ACCEPTED EXCEPTION; this one also bans rubric IDs, a bare
# EXCEPTION(S), a bare ACCEPTED and BOOK FIDELITY, over every part print's text.
INTERNAL_REFERENCE = re.compile(
    r"\[(?:dwg|trv)\.[a-z0-9_.-]+\]"
    r"|\b(?:dwg|trv)\.[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)*\b"
    r"|\bRULE\s*T?\d+|\bU\d{2,}\b|\bPOLIC(?:Y|IES)\b|\bRULINGS?\b"
    r"|\bEXCEPTIONS?\b|\bACCEPTED\b|\bBOOK\s+FIDELITY\b",
    re.IGNORECASE,
)
# Registry fields a sheet prints: the title block's MATERIAL and FINISH cells
# and a purchased part's installation notes.
PRINTED_FIELDS = ("material_specification", "finish", "installation_notes")
# Module-level constants that hold sheet text.
PRINTED_CONSTANT = re.compile(
    r"^[A-Z0-9_]*(?:NOTES?|STEPS?|CALLOUTS?|HEADING|CAPTION|CHECKS|PLACEHOLDER)$"
)
# A lower-case kebab or snake key (a step key such as "axle-accepted", a
# registry stem) names text; the sheet prints the text, never the key.
_KEY = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)+")


def _strings(
    node: ast.AST,
    assigned: dict[str, ast.AST] | None = None,
    seen: frozenset[str] = frozenset(),
) -> list[str]:
    """Every literal string in ``node``, and in the module-level constants it
    names: a sheet's note joined from a rows table prints the table's text
    (MHA-PD-06's GEAR_DATA_NOTE from _GEAR_DATA_ROWS, codjiflo P2 on
    390ddbc582)."""
    found: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            if not _KEY.fullmatch(child.value):
                found.append(child.value)
        elif (
            assigned
            and isinstance(child, ast.Name)
            and child.id in assigned
            and child.id not in seen
        ):
            found.extend(_strings(assigned[child.id], assigned, seen | {child.id}))
    return found


def _assignments(tree: ast.Module) -> list[tuple[str, ast.AST]]:
    """Module-level ``NAME = value`` pairs, in source order."""
    pairs: list[tuple[str, ast.AST]] = []
    for node in tree.body:
        targets = (
            node.targets
            if isinstance(node, ast.Assign)
            else [node.target]
            if isinstance(node, ast.AnnAssign) and node.value is not None
            else []
        )
        pairs.extend(
            (target.id, node.value) for target in targets if isinstance(target, ast.Name)
        )
    return pairs


def _docstrings(tree: ast.Module) -> set[int]:
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(
            node, (ast.Module, ast.FunctionDef, ast.ClassDef)
        )
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }


def printed_constants() -> dict[str, str]:
    """``module.NAME`` -> the literal text of every printed-text constant.

    A ``*_notes.py`` module exists to hold sheet text, so every string in it
    (docstrings aside) counts, including the ones its helpers return.

    The sources do not change during a session, so the tree is parsed once
    per scanned directory; each caller gets its own copy of the result."""
    return dict(_printed_constants_in(SCRIPTS))


@functools.cache
def _printed_constants_in(scripts: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    for path in sorted(scripts.glob("*.py")):
        if path.name.startswith("test_"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if path.stem.endswith("_notes"):
            skip = _docstrings(tree)
            found[f"{path.stem}.*"] = " ".join(
                child.value
                for child in ast.walk(tree)
                if isinstance(child, ast.Constant)
                and isinstance(child.value, str)
                and id(child) not in skip
            )
        pairs = _assignments(tree)
        assigned = dict(pairs)
        for name, value in pairs:
            if PRINTED_CONSTANT.match(name):
                found[f"{path.stem}.{name}"] = " ".join(_strings(value, assigned))
    return found


def printed_registry_fields() -> dict[str, str]:
    found: dict[str, str] = {}
    for path in sorted(PARTS.glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for stem, row in doc.items():
            if not isinstance(row, dict):
                continue
            for field in PRINTED_FIELDS:
                if row.get(field):
                    found[f"{stem}.{field}"] = str(row[field])
    return found


def _internal_hits(texts: dict[str, str]) -> dict[str, list[str]]:
    hits = {
        name: INTERNAL_REFERENCE.findall(" ".join(text.split()))
        for name, text in texts.items()
    }
    return {name: found for name, found in hits.items() if found}


def test_the_internal_reference_pattern_catches_what_it_forbids() -> None:
    for sample, banned in (
        ("THIN WEB: EXCEPTION.", "EXCEPTION"),
        ("TWO EXCEPTIONS APPLY.", "EXCEPTIONS"),
        ("SHORTFALL ACCEPTED.", "ACCEPTED"),
        ("SEE RULING.", "RULING"),
        ("SEE RULINGS.", "RULINGS"),
        ("PER POLICY.", "POLICY"),
        ("BOOK FIDELITY.", "BOOK FIDELITY"),
        ("TO RULE 12.", "RULE 12"),
        ("TO RULE T10.", "RULE T10"),
        ("WALL .065 MIN ([dwg.dfm.walls]).", "[dwg.dfm.walls]"),
        ("CHECK PER [trv.inspect.checks].", "[trv.inspect.checks]"),
        ("PER dwg.spec.gdt.", "dwg.spec.gdt"),
        ("PER U41.", "U41"),
    ):
        assert INTERNAL_REFERENCE.findall(sample) == [banned], sample
    for sample in (
        "THRU",
        "UNC-2B",
        "58-60 HRC",
        "RULED SURFACE",
        "ACCEPT 2.3-2.7",
        "DWG. NO. MHA-DT-01",
    ):
        assert not INTERNAL_REFERENCE.search(sample), sample


def test_the_scan_reaches_known_printed_text() -> None:
    constants = printed_constants()
    assert "draw_sm_knife_mount.PIN_HOLE_CALLOUT" in constants
    assert "draw_dt_drive_train_assembly.CHECKS" in constants
    assert "sm-knife-mount.material_specification" in printed_registry_fields()


def test_the_scan_reads_the_rows_a_printed_note_is_joined_from(tmp_path) -> None:
    (tmp_path / "draw_fake.py").write_text(
        '_ROWS = (("SPAN", "ACCEPTED AT STEP 12"),)\n'
        'GEAR_DATA_NOTE = "\\n".join(f"{k}: {v}" for k, v in _ROWS)\n',
        encoding="utf-8",
    )
    assert _internal_hits(dict(_printed_constants_in(tmp_path))) == {
        "draw_fake.GEAR_DATA_NOTE": ["ACCEPTED"]
    }


def test_no_printed_text_cites_an_internal_rule_or_ruling() -> None:
    assert not _internal_hits({**printed_constants(), **printed_registry_fields()})


def test_no_printed_text_names_the_assembly_instructions_file() -> None:
    """Owner 2026-11-28: a shop reader does not know ASSEMBLY.md; sheets name
    the document as _assembly_instructions.PRINTED_NAME."""
    texts = {**printed_constants(), **printed_registry_fields()}
    assert {name for name, text in texts.items() if "ASSEMBLY.MD" in text.upper()} == set()


def test_post_mount_screw_prints_no_installation_notes() -> None:
    row = yaml.safe_load((PARTS / "dt-vn-post-mount-screw.yaml").read_text(encoding="utf-8"))
    assert "installation_notes" not in row["dt-vn-post-mount-screw"]


def test_knife_mount_prints_its_heat_treatment_in_finish_only() -> None:
    row = yaml.safe_load((PARTS / "sm-knife-mount.yaml").read_text(encoding="utf-8"))
    row = row["sm-knife-mount"]
    # The ruling's contract, not its wording: MATERIAL names the 4140/4142 HT
    # steel (owner ruling 2026-11-10 (Pedro), #2334 option B1), FINISH
    # carries the as-supplied hardness and the unpainted state, no sheet
    # text does.
    assert re.search(r"\b4140/4142 HT\b", row["material_specification"])
    assert "HRC" not in row["material_specification"].upper()
    assert re.search(r"27-32\s*HRC", row["finish"], re.IGNORECASE)
    assert "UNPAINTED" in row["finish"].upper()
    texts = {
        name: text.upper()
        for name, text in printed_constants().items()
        if name.startswith(("sm_knife_mount_spec.", "draw_sm_knife_mount."))
    }
    assert texts
    for name, text in texts.items():
        assert "HRC" not in text and "UNPAINTED" not in text, name


def test_cone_swing_platform_prints_no_minimum_stock_note() -> None:
    """U41: the plate is 1/4 x 2-1/2 bar as supplied, thickness 6.35 REF.
    #932 adds "5/16 IN STOCK MIN." on main; at #877 that note and its pin go."""
    texts = {
        name: text
        for name, text in printed_constants().items()
        if name.startswith(("dt_cone_swing_platform", "draw_dt_cone_swing_platform"))
    }
    assert texts
    for name, text in texts.items():
        assert "5/16 IN STOCK" not in text.upper(), name



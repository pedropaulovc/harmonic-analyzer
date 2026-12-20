"""Locate prechips process plans, the shop directory and the generated travelers.

Each enrolled part has an authored ``cad/process/<stem>/plan.toml`` that the
latest prechips release renders (``prechips_traveler.py``), with the shared
shop directory ``cad/process/shop/``, into two standalone HTML travelers under
``cad/out/travelers/<stem>/``: the concise ``pro`` sheet and the ``hobby``
sheet with its setup pictures. The hobby sheet is also printed to
``<slug>-traveler.pdf`` beside them. ``build`` and ``release`` render every
enrolled part (``build_bare`` none); ``release`` ships those PDFs under the
bundle's ``travelers/``.

Enrolment is the plan file itself: a part is enrolled when its plan carries the
positive revision marker (``revision = "{{cad.revision}}"``). Placeholder plans
(``revision = "placeholder"``) or plans with a missing/mistyped revision are not
enrolled; an unreadable or invalid plan is recorded in ``PLAN_ERRORS`` so its
own ``prechips:<stem>`` task fails without stopping the rest of the build graph
from loading (#3243). No list names the enrolled parts.

A **family plan** (owner rulings 2026-11-24) is one plan for several near-twin
parts made on shared setups: ``cad/process/<family>/plan.toml`` binds each
part's feature manifest under prechips ``[[parts]]`` and none of those parts
has a plan directory of its own. Its stem is the family's, not a part's
(``sh_column_clamp`` for ``sh_column_clamp_front`` and ``sh_column_clamp_back``):
``family_parts`` gives the parts it binds and ``part_stems`` the parts any
plan serves. The family's task
renders the shared sheets and, for each part, a one-page placeholder that
points to the shared one, printed to that part's own ``<slug>-traveler.pdf``:
a release still holds a PDF under every enrolled part's name.
"""

from __future__ import annotations

import functools
import re
import tomllib
from pathlib import Path

import _buildgraph as _bg
import _shop_equipment
from _paths import CAD_ROOT

CAD_OUT = CAD_ROOT / "out"
PROCESS_ROOT = CAD_ROOT / "process"
# The prechips shop: every ``*.toml`` directly in it (``shop_files``), merged
# by section; each plan names it as ``shop = "../shop"``.
SHOP_DIR = PROCESS_ROOT / "shop"
# A placeholder plan's ``revision``: the part is not enrolled.
PLACEHOLDER_REVISION = "placeholder"
# Positive enrolment marker: only a plan bound to the CAD revision enrols (#3243).
ENROLLED_REVISION = "{{cad.revision}}"


_SCOPED_MANIFEST = re.compile(r"\.\./\.\./out/features/([a-z0-9_]+)/features\.toml")


def _bound_parts_from_doc(plan: dict, stem: str) -> tuple[tuple[str, str], ...]:
    parts: dict[str, str] = {}
    for part in plan.get("parts", ()):
        # The scoped manifest of the output root beside this process root,
        # as a one-part plan's [cad] names it, spelled exactly so on every
        # OS: its directory is the part, a plain stem that is not the
        # family's own (whose sheet's PDF the part's placeholder would
        # overwrite).
        bound = _SCOPED_MANIFEST.fullmatch(part["file"])
        if bound is None:
            raise ValueError(
                f"{stem}: part {part['id']!r} binds {part['file']!r}, "
                "not its ../../out/features/<stem>/features.toml manifest"
            )
        part_stem = bound[1]
        if part_stem == stem:
            raise ValueError(f"{stem}: part {part['id']!r} binds the family's own stem {stem!r}")
        if part["id"] in parts:
            raise ValueError(f"{stem}: two [[parts]] share the id {part['id']!r}")
        parts[part["id"]] = part_stem
    if len(set(parts.values())) != len(parts):
        raise ValueError(f"{stem}: two [[parts]] bind one manifest")
    return tuple(parts.items())


@functools.cache
@_bg._persisted_facts("process_plan_summary")
def _plan_summary(text: str, stem: str) -> tuple[str | None, tuple[tuple[str, str], ...]]:
    """Parse one plan's enrolment revision and validated ``[[parts]]`` bindings.

    Persisted by exact content + stem in ``_buildgraph._FACTS`` so repeated
    graph loads do not re-parse ~116 TOML files. Parse or binding errors raise
    and are never stored.
    """
    parsed = tomllib.loads(text)
    revision = parsed.get("revision")
    if revision != ENROLLED_REVISION:
        return (revision if isinstance(revision, str) else None), ()
    return ENROLLED_REVISION, _bound_parts_from_doc(parsed, stem)


@functools.cache
def _bound_parts(text: str, stem: str) -> tuple[tuple[str, str], ...]:
    """``family_parts`` of a plan's ``text``, parsed once per text: task
    loading asks for every enrolled plan's parts many times. Keyed on the
    text, not the file's mtime: a rewrite inside one clock tick keeps the
    mtime."""
    try:
        revision, parts = _plan_summary(text, stem)
        if revision == ENROLLED_REVISION:
            return parts
    except (tomllib.TOMLDecodeError, ValueError, KeyError, TypeError):
        pass
    return _bound_parts_from_doc(tomllib.loads(text), stem)


@functools.cache
@_bg._persisted_facts("process_plan_cited_plans")
def _cited_plan_rels(text: str, stem: str) -> tuple[str, ...]:
    """Validated relative paths from a plan's ``[plans]`` table, persisted so
    repeated graph loads do not re-parse all ~115 TOML files."""
    if not re.search(r"^\s*(?:\[plans\]|plans\s*[.=])", text, re.MULTILINE):
        return ()
    parsed = tomllib.loads(text)
    cited = parsed.get("plans")
    if cited is None:
        return ()
    if not isinstance(cited, dict):
        raise ValueError(f"{stem}: [plans] must be a table")
    rels: list[str] = []
    for alias, rel in cited.items():
        if not isinstance(rel, str) or not rel.strip():
            raise ValueError(f"{stem}: plans.{alias} must be a non-empty relative path string")
        rels.append(rel)
    return tuple(sorted(rels))


def scan_plans(root: Path = PROCESS_ROOT) -> tuple[tuple[str, ...], dict[str, str]]:
    """Scan every ``<stem>/plan.toml`` under ``root`` without failing module
    import (#3243).

    Returns ``(enrolled, errors)``:
    - ``enrolled``: sorted stems whose plan parses cleanly, carries
      ``revision == ENROLLED_REVISION``, has valid ``[[parts]]`` bindings (if a
      family plan), and serves parts claimed by no other enrolled plan.
    - ``errors``: ``stem -> diagnostic`` for any unreadable plan TOML, any
      enrolled family plan with invalid ``[[parts]]``, or any enrolled plans
      that claim the same part. A placeholder plan (or one with a missing or
      mistyped revision) is simply not enrolled and produces no error here.
    """
    candidates: list[tuple[str, tuple[str, ...]]] = []
    errors: dict[str, str] = {}
    served_by: dict[str, list[str]] = {}
    for plan in sorted(root.glob("*/plan.toml")):
        stem = plan.parent.name
        try:
            text = _bg.read_source(plan)
            revision, bound = _plan_summary(text, stem)
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            errors[stem] = f"unreadable process plan {plan}: {exc}"
            continue
        except (ValueError, KeyError, TypeError) as exc:
            errors[stem] = f"invalid process plan {plan}: {exc}"
            continue
        if revision != ENROLLED_REVISION:
            continue
        try:
            cited_rels = _cited_plan_rels(text, stem)
        except ValueError as exc:
            errors[stem] = f"invalid process plan {plan}: {exc}"
            continue
        missing_cited = [rel for rel in cited_rels if not (plan.parent / rel).is_file()]
        if missing_cited:
            errors[stem] = f"invalid process plan {plan}: cited [plans] file(s) not found: {missing_cited}"
            continue
        parts = tuple(dict(bound).values()) or (stem,)
        candidates.append((stem, parts))
        for part in parts:
            served_by.setdefault(part, []).append(stem)
    for part, owners in sorted(served_by.items()):
        if len(owners) > 1:
            joined = ", ".join(sorted(owners))
            for owner in owners:
                errors[owner] = f"part {part!r} served by more than one enrolled plan: {joined}"
    enrolled = tuple(sorted(stem for stem, _parts in candidates if stem not in errors))
    return enrolled, dict(sorted(errors.items()))


def enrolled_stems(root: Path = PROCESS_ROOT) -> tuple[str, ...]:
    """The parts with a valid enrolled traveler under ``root``, sorted."""
    return scan_plans(root)[0]


def plan_errors(root: Path = PROCESS_ROOT) -> dict[str, str]:
    """Per-stem diagnostics for unreadable or invalid plans under ``root``."""
    return scan_plans(root)[1]


TRAVELER_STEMS, PLAN_ERRORS = scan_plans()
# Each traveler file and the built-in prechips profile it is rendered with,
# from the same plan; ``pro`` first.
TRAVELER_PROFILES: dict[str, str] = {
    "traveler.html": "pro",
    "traveler-hobby.html": "hobby",
}
# The profile whose sheet is printed to PDF and shipped in releases.
PDF_PROFILE = "hobby"


def plan_path(stem: str) -> Path:
    return PROCESS_ROOT / stem / "plan.toml"


REF_ID_PATTERN = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_REF_TOKEN = re.compile(r"(?<!\{)\{\{(setup|op)\.([^{}:]*)(?::([^{}]*))?\}\}(?!\})")
_REF_LABELS = {"setup": "Setup", "op": "Op"}
_REF_SKIP_KEYS = frozenset({"file", "shop", "plans", "id"})


def cited_plan_paths(stem: str, root: Path | None = None) -> tuple[Path, ...]:
    """Resolved ``plan.toml`` paths named in a plan's ``[plans]`` table."""
    root = PROCESS_ROOT if root is None else Path(root)
    plan_file = root / stem / "plan.toml"
    if not plan_file.is_file():
        return ()
    rels = _cited_plan_rels(_bg.read_source(plan_file), stem)
    return tuple(sorted((plan_file.parent / rel).resolve() for rel in rels))


def ref_numbers(plan: dict, path: Path | None = None) -> dict[str, dict[str, int]]:
    """``{"setup": {id: 1..}, "op": {id: 10..}}`` for ``plan`` (and its
    ``[plans]`` citations as ``NAME.ID`` when ``path`` is given)."""
    numbers: dict[str, dict[str, int]] = {"setup": {}, "op": {}}
    op_num = 0
    for setup_num, setup in enumerate(plan.get("setups", ()), 1):
        if isinstance(setup, dict) and isinstance(setup.get("id"), str):
            numbers["setup"][setup["id"]] = setup_num
        for op in setup.get("operations", ()) if isinstance(setup, dict) else ():
            op_num += 10
            if isinstance(op, dict) and isinstance(op.get("id"), str):
                numbers["op"][op["id"]] = op_num
    if path is not None and isinstance(plan.get("plans"), dict):
        for alias, rel in plan["plans"].items():
            if not isinstance(rel, str):
                continue
            target = (path.parent / rel).resolve()
            other = tomllib.loads(target.read_text(encoding="utf-8"))
            other_nums = ref_numbers(other)
            for kind, mapping in other_nums.items():
                for ref_id, num in mapping.items():
                    numbers[kind][f"{alias}.{ref_id}"] = num
    return numbers


def bind_ref_tokens(text: str, numbers: dict[str, dict[str, int]]) -> str:
    """Resolve ``{{setup.*}}`` and ``{{op.*}}`` tokens in ``text`` from ``numbers``."""
    if "{{op." not in text and "{{setup." not in text:
        return text

    def replace(match: re.Match[str]) -> str:
        kind, ref_id, spec = match.group(1), match.group(2), match.group(3)
        if spec not in (None, "d"):
            raise ValueError(f"invalid ref format {spec!r} in {match.group(0)}")
        value = numbers[kind][ref_id]
        return str(value) if spec == "d" else f"{_REF_LABELS[kind]} {value}"

    return _REF_TOKEN.sub(replace, text)


def resolve_plan_refs(plan: dict, path: Path | None = None) -> dict:
    """Return a copy of ``plan`` with every printed ``{{setup.*}}`` / ``{{op.*}}``
    token resolved to its printed number."""
    numbers = ref_numbers(plan, path)

    def walk(value: object) -> object:
        if isinstance(value, str):
            return bind_ref_tokens(value, numbers)
        if isinstance(value, list):
            return [walk(item) for item in value]
        if isinstance(value, dict):
            return {
                key: (item if key in _REF_SKIP_KEYS else walk(item))
                for key, item in value.items()
            }
        return value

    return walk(plan)  # type: ignore[return-value]


# The partial prechips turning config a plan whose material is wood renders
# with (owner ruling 2026-12-02, placeholder-traveler question 41, option a:
# a twist drill may run past 10 diameters in wood only).
WOOD_TURNING_CONFIG = PROCESS_ROOT / "wood-turning.toml"
# The same for gray iron (delegated ruling (Main) 2026-12-09, Q78: gray iron drill_pecking max_ld 12 (short, breaking chips; pecked ≤1×D with full retract and reduced feed); precedent owner ruling Q41 a (wood max_ld 12); #2144).
GRAY_IRON_TURNING_CONFIG = PROCESS_ROOT / "gray-iron-turning.toml"


def turning_config(stem: str, root: Path | None = None) -> Path | None:
    """``WOOD_TURNING_CONFIG`` when the stem's plan names a wood
    ``material_key`` (one the shop's ``[cutting_fluids.wood]`` lists),
    ``GRAY_IRON_TURNING_CONFIG`` for a gray iron one (``[cutting_fluids.
    cast_iron]``), else None: prechips' packaged limits."""
    root = PROCESS_ROOT if root is None else Path(root)
    plan = tomllib.loads((root / stem / "plan.toml").read_text(encoding="utf-8"))
    material = plan.get("material_key")
    if material is None:
        return None
    fluids = load_shop(root / "shop")["cutting_fluids"]
    if material in fluids["wood"]["materials"]:
        return root / WOOD_TURNING_CONFIG.name
    if material in fluids["cast_iron"]["materials"]:
        return root / GRAY_IRON_TURNING_CONFIG.name
    return None


def family_parts(stem: str, root: Path | None = None) -> dict[str, str]:
    """A family plan's parts: the id its ``[[parts]]`` gives each, to the
    registry stem whose feature manifest it binds
    (``.../out/features/<part stem>/features.toml``), in plan order. Empty
    for a one-part plan, and for a stem with no plan."""
    root = PROCESS_ROOT if root is None else root
    path = root / stem / "plan.toml"
    if not path.is_file():
        return {}
    return dict(_bound_parts(_bg.read_source(path), stem))


def part_stems(stem: str, root: Path | None = None) -> tuple[str, ...]:
    """The registry parts a plan serves: a family plan's parts, else the
    plan's own stem."""
    return tuple(family_parts(stem, root).values()) or (stem,)


def part_view(plan: dict, part_id: str) -> dict:
    """One part's reading of a family ``plan``: the plan's ``parameters`` with
    the part's own laid over them (as prechips binds them) and only the
    setups and operations the part goes through: those that name this part
    or none, and a setup that lists it in ``serves`` (the bolted pair's bore
    prints the back's values and holds the front too), whose operations it
    takes unless they name another part. An operation naming the part inside
    another part's setup stays, in that setup. This is what a CAM recipe and
    the stock list read for one half of a family."""
    own = next(part for part in plan["parts"] if part["id"] == part_id)

    def mine(table: dict, default: str | None = None) -> bool:
        return table.get("part", default) in (None, part_id)

    setups = []
    for setup in plan.get("setups", ()):
        served = part_id in setup.get("serves", ())
        operations = [
            operation
            for operation in setup.get("operations", ())
            if mine(operation, None if served else setup.get("part"))
        ]
        if mine(setup) or served or operations:
            setups.append({**setup, "operations": operations})
    return {
        **{key: value for key, value in plan.items() if key != "parts"},
        "parameters": plan.get("parameters", {}) | own.get("parameters", {}),
        "setups": setups,
    }


def shop_files(directory: Path | None = None) -> tuple[Path, ...]:
    """The shop's files as prechips reads them: every ``*.toml`` directly in
    ``directory`` (default ``SHOP_DIR``) whose name does not start with ``.``,
    in name order."""
    directory = SHOP_DIR if directory is None else directory
    return tuple(
        sorted(
            path
            for path in directory.glob("*.toml")
            if path.is_file() and not path.name.startswith(".")
        )
    )


# The cad/config files a render reads: picture_clip, drill_entry and
# gauge_choice refuse a finding their file does not list, or a declaration
# the plan does not bear out.
PRECHIPS_CONFIGS = tuple(
    CAD_ROOT / "config" / name for name in ("picture-clip-baseline.toml", "drill-entry.toml", "gauge-choice.toml")
)


def prechips_inputs(stem: str) -> tuple[Path, ...]:
    """Every file ``prechips:<stem>`` renders from except the parts' feature
    manifests and the wrapper's own code: the plan directory (the plan and
    the ``diagrams/*.svg`` the hobby sheet embeds; not a ``__pycache__``,
    which importing the part's ``cam.py`` writes at any moment), the plans
    it cites, the shop, the inventory the shop's ``[sheet] inventory``
    names (every status the sheet prints), ``PRECHIPS_CONFIGS`` and both
    turning configs (``turning_config``). The task's file deps and the
    release's stale-traveler check both read this list."""
    plan_dir = plan_path(stem).parent
    return (
        *sorted(
            path
            for path in plan_dir.rglob("*")
            if path.is_file()
            and "__pycache__" not in path.relative_to(plan_dir).parts
            and path.suffix.lower() != ".pyc"
        ),
        *cited_plan_paths(stem),
        *shop_files(),
        *_shop_equipment.files(),
        *PRECHIPS_CONFIGS,
        WOOD_TURNING_CONFIG,
        GRAY_IRON_TURNING_CONFIG,
    )


def load_shop(directory: Path | None = None) -> dict:
    """Section -> key -> record over every ``shop_files`` file, as prechips
    (0.11.10 and later) merges a shop directory: a key in two files is refused,
    naming both. Every HA reader of the shop goes through here."""
    directory = SHOP_DIR if directory is None else directory
    files = shop_files(directory)
    if not files:
        raise FileNotFoundError(f"no shop .toml files in {directory}")
    return _shop_equipment.merge(files)


def traveler_dir(stem: str, out: Path = CAD_OUT) -> Path:
    return Path(out) / "travelers" / stem


def traveler_paths(stem: str, out: Path = CAD_OUT) -> tuple[Path, ...]:
    """The part's HTML traveler files, in ``TRAVELER_PROFILES`` order."""
    return tuple(traveler_dir(stem, out) / name for name in TRAVELER_PROFILES)


def traveler_pdf_name(stem: str) -> str:
    """``<slug>-traveler.pdf``: the slug is the dashed stem the part's files carry."""
    return f"{stem.replace('_', '-')}-traveler.pdf"


def traveler_pdf_path(stem: str, out: Path = CAD_OUT) -> Path:
    """The ``PDF_PROFILE`` sheet printed to PDF, the file a release ships."""
    return traveler_dir(stem, out) / traveler_pdf_name(stem)


def placeholder_paths(stem: str, out: Path = CAD_OUT) -> dict[str, tuple[Path, Path]]:
    """A family plan's placeholders, by part id: each part's one-page pointer
    to the shared sheet as HTML and as the PDF a release ships under the
    part's own name, ``<part slug>-traveler.pdf``, beside the shared sheets.
    Empty for a one-part plan."""
    directory = traveler_dir(stem, out)
    return {
        part_id: (
            directory / f"{part.replace('_', '-')}-traveler.html",
            directory / traveler_pdf_name(part),
        )
        for part_id, part in family_parts(stem).items()
    }


def traveler_pdf_paths(stem: str, out: Path = CAD_OUT) -> tuple[Path, ...]:
    """Every PDF a release ships for the plan: its sheet, then a family's
    placeholder for each part."""
    return (
        traveler_pdf_path(stem, out),
        *(pdf for _html, pdf in placeholder_paths(stem, out).values()),
    )


def traveler_outputs(stem: str, out: Path = CAD_OUT) -> tuple[Path, ...]:
    """Every file the traveler task writes: the HTML sheets, then the PDF,
    then a family's placeholder HTML and PDF for each part."""
    return (
        *traveler_paths(stem, out),
        traveler_pdf_path(stem, out),
        *(path for pair in placeholder_paths(stem, out).values() for path in pair),
    )

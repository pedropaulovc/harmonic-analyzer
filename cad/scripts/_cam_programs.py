"""Locate CAM recipes and the NC programs they post.

Each part milled on the CNC mill has a recipe at ``cad/process/<stem>/cam.py``
beside its enrolled ``plan.toml``; the recipe file is its enrolment (no list
names the parts). ``cam_nc.py`` runs it in headless FreeCAD (``freecadcmd``,
FreeCAD's CAM workbench) and writes one G-code file per recipe program, their
estimated cycle times (``cycle_times.json``) and a ``manifest.json`` binding
them to their inputs, under ``cad/out/nc/<stem>/``. FreeCAD is part of the
build on the submitter: ``build`` and ``release`` run every enrolled part's
``cam:<stem>`` task there (no farm worker has FreeCAD), and a release ships the
files under ``nc/<stem>/``.

A family plan (``_process_plans.family_parts``) has **one** recipe, beside it,
which posts every program of the family once: the programs every part runs
and each part's own, into the one ``cad/out/nc/<family stem>/`` with one
``cycle_times.json`` and one ``manifest.json`` that binds both parts' feature
bundles. The family's parts have no recipe, task or ``nc/`` directory of their
own; their placeholder travelers name the family's programs.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable
import functools
import importlib.util
from pathlib import Path, PurePosixPath
import re
from types import ModuleType
from typing import Any

import _buildgraph as _bg
import _cam_face
import _process_plans
import _shop_equipment
from export_features import OUT as CAD_OUT, bundle_paths

PROCESS_ROOT = _process_plans.PROCESS_ROOT
# ``EXTRA_INPUTS`` paths are relative to the repository root.
REPO_ROOT = Path(__file__).resolve().parents[2]


def cam_stems(root: Path = PROCESS_ROOT) -> tuple[str, ...]:
    """The parts milled on the CNC mill: each ``<stem>`` under ``root`` with a
    ``cam.py``, sorted. Each one's programs are posted by every build and
    shipped by every release."""
    return tuple(sorted(path.parent.name for path in root.glob("*/cam.py")))


def recipe_path(stem: str, root: Path | None = None) -> Path:
    return (PROCESS_ROOT if root is None else Path(root)) / stem / "cam.py"


def _assigned(tree: ast.Module, name: str) -> ast.expr | None:
    """The value a module-level assignment binds to ``name``, if any (a bare
    annotation binds nothing, so a later assignment still counts)."""
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else (node.targets[0] if isinstance(node, ast.Assign) else None)
        if isinstance(target, ast.Name) and target.id == name and node.value is not None:
            return node.value
    return None


@functools.lru_cache(maxsize=256)
@_bg._persisted_facts("cam_program_names")
def _program_names_from_source(text: str) -> tuple[str, ...]:
    value = _assigned(ast.parse(text), "PROGRAMS")
    if value is None:
        raise ValueError("missing literal PROGRAMS")
    names: list[str] = []
    for entry in ast.literal_eval(value):
        name, _ops = entry
        if not isinstance(name, str):
            raise TypeError(f"PROGRAMS entry name must be str, got {type(name).__name__}")
        names.append(name)
    return tuple(names)


def program_names(stem: str, root: Path | None = None) -> tuple[str, ...]:
    """The recipe's program names, read statically from its literal ``PROGRAMS``
    so a broken recipe fails its own ``cam:<stem>`` task, never task loading."""
    path = recipe_path(stem, root)
    try:
        return _program_names_from_source(_bg.read_source(path))
    except ValueError as exc:
        if str(exc) == "missing literal PROGRAMS":
            raise ValueError(f"{path} has no literal PROGRAMS") from None
        raise


@functools.lru_cache(maxsize=256)
@_bg._persisted_facts("cam_extra_inputs")
def _extra_inputs_from_source(text: str) -> tuple[str, ...]:
    value = _assigned(ast.parse(text), "EXTRA_INPUTS")
    if value is None:
        return ()
    paths = ast.literal_eval(value)
    if not isinstance(paths, tuple) or not all(isinstance(path, str) for path in paths):
        raise TypeError("EXTRA_INPUTS must be a tuple of repository-relative path strings")
    for path in paths:
        pure = PurePosixPath(path)
        # A drive ("C:/...", "C:x") is not absolute to PurePosixPath, yet on
        # Windows it would leave the repository root.
        if ("\\" in path or ":" in path or pure.is_absolute() or ".." in pure.parts
                or str(pure) != path):
            raise ValueError(f"EXTRA_INPUTS {path!r} is not a normalised repository-relative POSIX path")
    if len(set(paths)) != len(paths):
        raise ValueError("EXTRA_INPUTS names a path twice")
    return paths


def extra_inputs(stem: str, root: Path | None = None) -> tuple[str, ...]:
    """The files outside the CAM contract the recipe reads, by repository-
    relative path: its literal ``EXTRA_INPUTS`` (none when it declares none),
    read statically like :func:`program_names`, so a broken declaration fails
    the recipe's own ``cam:<stem>`` task, never task loading."""
    return _extra_inputs_from_source(_bg.read_source(recipe_path(stem, root)))


def extra_input_paths(stem: str, root: Path | None = None) -> dict[str, Path]:
    """Each :func:`extra_inputs` path by its ``manifest.json`` name
    (``extra/<path>``). A declared file that does not exist is refused."""
    paths = {f"extra/{rel}": REPO_ROOT / rel for rel in extra_inputs(stem, root)}
    if missing := [name for name, path in paths.items() if not path.is_file()]:
        raise FileNotFoundError(f"{recipe_path(stem, root)} declares missing EXTRA_INPUTS {missing}")
    return paths


@functools.lru_cache(maxsize=256)
@_bg._persisted_facts("cam_recipe_imports")
def _imports_from_source(text: str) -> tuple[str, ...]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            names.update(alias.name.partition(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.partition(".")[0])
    return tuple(sorted(names))


def recipe_helper_paths(stem: str, root: Path | None = None) -> dict[str, Path]:
    """Each :data:`RECIPE_HELPERS` module the recipe imports, by its
    ``manifest.json`` name."""
    imported = _imports_from_source(_bg.read_source(recipe_path(stem, root)))
    return {name: path for module, (name, path) in RECIPE_HELPERS.items() if module in imported}


def cam_errors(
    root: Path = PROCESS_ROOT,
    enrolled: Iterable[str] | None = None,
) -> dict[str, str]:
    """Per-stem diagnostics for CAM recipes whose plan is unreadable/unenrolled
    or whose literal ``PROGRAMS`` or ``EXTRA_INPUTS`` cannot be read (or
    names a missing file), without failing import (#3243)."""
    if enrolled is None:
        if root == PROCESS_ROOT:
            valid_plans, plan_errs = _process_plans.TRAVELER_STEMS, _process_plans.PLAN_ERRORS
        else:
            valid_plans, plan_errs = _process_plans.scan_plans(root)
        enrolled_set = set(valid_plans)
    else:
        enrolled_set = set(enrolled)
        plan_errs = {}
    errors: dict[str, str] = {}
    for stem in cam_stems(root):
        if stem in plan_errs:
            errors[stem] = plan_errs[stem]
            continue
        if stem not in enrolled_set:
            errors[stem] = (
                f"CAM recipe {stem!r} sits beside no enrolled plan "
                f"(expected revision = {_process_plans.ENROLLED_REVISION!r})"
            )
            continue
        try:
            program_names(stem, root)
            extra_input_paths(stem, root)
        except (OSError, UnicodeError, SyntaxError, ValueError, TypeError) as exc:
            errors[stem] = f"unreadable CAM recipe {recipe_path(stem, root)}: {exc}"
    return errors


CAM_STEMS: tuple[str, ...] = cam_stems()
CAM_ERRORS: dict[str, str] = cam_errors()
SCRIPTS_DIR = Path(__file__).resolve().parent
# Executed by freecadcmd, never imported on the host: an input of every cam task.
RUNTIME_PATH = SCRIPTS_DIR / "_freecad_cam_runtime.py"
# The runtime imports it in freecadcmd to write the recipe's own sections in
# inches (``to_inches``): its text shapes the posted bytes too.
GCODE_PATH = SCRIPTS_DIR / "_gcode.py"
# The shop inventory's CNC records, where cam_nc.verify's jaw-clearance floor
# lives: an input of every cam task (the inventory's other files are not).
CNC_EQUIPMENT_PATH = _shop_equipment.DIRECTORY / "cnc.toml"
# The face pass layout (``_cam_face``, which recipes import in ``context``)
# and the inventory file it reads end mills' corners from: inputs of every
# cam task.
FACE_PATH = SCRIPTS_DIR / "_cam_face.py"
TOOLS_CUTTING_PATH = _cam_face.TOOLS_PATH
# Shared recipe helpers a recipe imports at module level, so freecadcmd runs
# them too, outside cam_nc's import closure: each an input (by the name here)
# of the cam tasks whose recipe imports it, and of no other.
RECIPE_HELPERS = {"_cam_flatbar": ("flatbar", SCRIPTS_DIR / "_cam_flatbar.py")}
# The PM-30MV's FreeCAD machine definition: the runtime posts every Job
# through it (units, precision, post, drill expansion, spindle range), so its
# text shapes the posted bytes: an input of every cam task.
MACHINE_PATH = _shop_equipment.DIRECTORY / "pm-30mv.fcm"
# Also executed by freecadcmd, after the post: the as-machined report
# (``_as_machined``). An input of every cam task, not of the NC it posts, so
# no manifest records it.
AS_MACHINED_RUNTIME_PATH = SCRIPTS_DIR / "_freecad_as_machined.py"
# The runtime reads its job spec's path from this variable (its own SPEC_ENV).
SPEC_ENV = "HARMONIC_CAM_SPEC"
CYCLE_TIMES_NAME = "cycle_times.json"
MANIFEST_NAME = "manifest.json"


def cam_parts(stem: str) -> tuple[str, ...]:
    """The registry parts a recipe posts for: its family plan's parts, else
    its own stem. The plan is the one beside the recipe (``PROCESS_ROOT``),
    the root ``CAM_STEMS`` was read from."""
    return _process_plans.part_stems(stem, PROCESS_ROOT)


def cam_inputs(stem: str, out: Path = CAD_OUT) -> dict[str, Path]:
    """Every file a posted set depends on, by the name ``manifest.json``
    records its SHA-256 under: the scoped feature bundle (``features``,
    ``step``; a family's, one pair per part, ``features/<part stem>`` and
    ``step/<part stem>``), the ``plan`` and its pictures
    (``diagrams/<name>.svg``: ``cam_nc`` holds the coordinates they print to
    the posted ones), each shop file (``shop/<name>.toml``), the shop
    inventory's ``shop-equipment/cnc.toml`` (``cam_nc.verify``'s
    jaw-clearance floor lives there) and ``shop-equipment/tools-cutting.toml``
    (the end mills' corners ``face`` lays face passes out from; no other
    inventory record is an input, so an unrelated record edit leaves every
    posted set fresh) and the machine definition
    ``shop-equipment/pm-30mv.fcm``, the ``recipe``, the FreeCAD ``runtime``,
    the ``gcode`` module it writes the recipe's own sections in inches with,
    the ``face`` layout module, each :data:`RECIPE_HELPERS` module the recipe
    imports (``flatbar``) and each file it declares it reads (``extra/<path>``,
    :func:`extra_input_paths`)."""
    family = _process_plans.family_parts(stem, PROCESS_ROOT)
    bundles: dict[str, Path] = {}
    for part in family.values():
        bundles[f"features/{part}"], bundles[f"step/{part}"] = bundle_paths(part, out)
    if not family:
        bundles["features"], bundles["step"] = bundle_paths(stem, out)
    return {
        **bundles,
        "plan": _process_plans.plan_path(stem),
        **{f"diagrams/{path.name}": path for path in sorted(_process_plans.plan_path(stem).parent.glob("diagrams/*.svg"))},
        **{f"shop/{path.name}": path for path in _process_plans.shop_files()},
        "shop-equipment/cnc.toml": CNC_EQUIPMENT_PATH,
        "shop-equipment/tools-cutting.toml": TOOLS_CUTTING_PATH,
        "shop-equipment/pm-30mv.fcm": MACHINE_PATH,
        "recipe": recipe_path(stem),
        "runtime": RUNTIME_PATH,
        "gcode": GCODE_PATH,
        "face": FACE_PATH,
        **recipe_helper_paths(stem),
        **extra_input_paths(stem),
    }


def load_recipe(stem: str) -> ModuleType:
    """Import the recipe's host side; its ``build`` touches FreeCAD only inside freecadcmd."""
    path = recipe_path(stem)
    spec = importlib.util.spec_from_file_location(f"cam_recipe_{stem}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load CAM recipe {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if module.STEM != stem:
        raise ValueError(f"{path}: STEM {module.STEM!r} is not {stem!r}")
    return module


def nc_dir(stem: str, out: Path = CAD_OUT) -> Path:
    return Path(out) / "nc" / stem


def cam_outputs(stem: str, out: Path = CAD_OUT) -> tuple[Path, ...]:
    """Every file the cam task writes: each program's ``.nc``, the cycle times,
    then the manifest."""
    directory = nc_dir(stem, out)
    return (
        *(directory / f"{name}.nc" for name in program_names(stem)),
        directory / CYCLE_TIMES_NAME,
        directory / MANIFEST_NAME,
    )


# Program name pattern: <slug>-<NN>-<what-it-cuts>. The slug is one of the
# plan's own (:func:`_slug_patterns`): a free slug group would run greedily to
# the last ``-NN-`` of a suffix such as ``tap-10-32``.
_SUFFIX = r"[a-z0-9]+(?:-[a-z0-9]+)*"
# Program range in prose:
#   "<slug>-<N1>-<s1> through/to/– <slug>-<N2>-<s2>"
#   "<slug>-<N1>-<s1> through/to/– -<N2>-<s2>"
_RANGE_SEPARATOR = r"(?:\s*[–—]\s*|\s+-\s+|\s+(?i:to|through)\s+)"


@functools.lru_cache(maxsize=256)
def _slug_patterns(slugs: frozenset[str]) -> tuple[re.Pattern[str], re.Pattern[str]]:
    """The program-name and program-range patterns for exactly ``slugs``,
    longest first so a family part's slug wins over its family's prefix."""
    alternation = "|".join(re.escape(slug) for slug in sorted(slugs, key=lambda s: (-len(s), s))) or r"(?!)"
    start = rf"(?<![\w-])({alternation})-(\d\d)-"
    return (
        re.compile(rf"{start}({_SUFFIX})\b"),
        re.compile(rf"{start}{_SUFFIX}{_RANGE_SEPARATOR}(?:\1-|-)(\d\d)-({_SUFFIX})\b"),
    )


# Shorthand numeric range after naming a program in the same string: "-12 to -30"
_SHORT_NUM_RANGE_RE = re.compile(
    r"(?<![a-z0-9])-(\d\d)\s*(?:[–—-]|\b(?:to|through)\b)\s*-(\d\d)(?![a-z0-9-])",
    re.IGNORECASE,
)


def _all_strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _all_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _all_strings(v)]
    return []


def plan_program_slugs(stem: str, root: Path | None = None) -> set[str]:
    """Dashed program slugs a single or family plan may cite."""
    base = PROCESS_ROOT if root is None else Path(root)
    return {s.replace("_", "-") for s in (stem, *_process_plans.part_stems(stem, base))}


def program_name_findings(
    stem: str,
    plan: dict[str, Any],
    programs: tuple[str, ...],
    slugs: set[str] | None = None,
) -> list[str]:
    """Every program name cited in ``plan`` exists in ``programs``, and every
    program in ``programs`` is referenced by ``plan`` (directly, by range, or by
    its ``NN-<suffix>`` short form). A program name is one of ``slugs`` (by
    default the plan's own), its two-digit number and its suffix."""
    program_re, range_re = _slug_patterns(frozenset(plan_program_slugs(stem) if slugs is None else slugs))
    prog_set = set(programs)
    # Each program as (slug, number, "<NN>-<suffix>" short form).
    parts = {prog: (m.group(1), int(m.group(2)), f"{m.group(2)}-{m.group(3)}")
             for prog in programs if (m := program_re.fullmatch(prog))}
    findings: list[str] = []
    seen_unknown: set[str] = set()
    referenced: set[str] = set()
    range_covered: set[tuple[str, int]] = set()
    short_covered: set[str] = set()

    def cite(full: str) -> None:
        if full in prog_set:
            referenced.add(full)
        elif full not in seen_unknown:
            seen_unknown.add(full)
            findings.append(f"{stem}: plan references unknown program {full!r}")

    for text in _all_strings(plan):
        seen_slugs_in_text: set[str] = set()
        for match in program_re.finditer(text):
            slug, num_s, suffix = match.groups()
            seen_slugs_in_text.add(slug)
            cite(f"{slug}-{num_s}-{suffix}")
        for rm in range_re.finditer(text):
            slug, lo_s, hi_s, hi_suffix = rm.groups()
            cite(f"{slug}-{hi_s}-{hi_suffix}")
            range_covered.update((slug, n) for n in range(int(lo_s), int(hi_s) + 1))
        if len(seen_slugs_in_text) == 1:
            (only_slug,) = seen_slugs_in_text
            for srm in _SHORT_NUM_RANGE_RE.finditer(text):
                range_covered.update((only_slug, n) for n in range(int(srm.group(1)), int(srm.group(2)) + 1))
        # Short form "<NN>-<suffix>" (e.g. pd_transgear_removable program table)
        short_covered.update(
            prog for prog, (_slug, _n, short) in parts.items()
            if re.search(rf"(?<![a-z0-9-]){re.escape(short)}(?![a-z0-9-])", text)
        )

    for prog in programs:
        if prog in referenced or prog in short_covered:
            continue
        if prog in parts and parts[prog][:2] in range_covered:
            continue
        findings.append(f"{stem}: recipe program {prog!r} is never referenced in plan.toml")
    return findings

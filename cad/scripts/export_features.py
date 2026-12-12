"""Bind drawing requirements to an exported labelled STEP, without SolidWorks.

No SolidWorks document is opened or saved. ``export_models --features`` (the
``package:features:<stem>`` COM leaf) labels every face and writes the STEP and
its face inventory; ``write_manifest(stem, step, revision=...)``
(``package:manifest:<stem>``, or ``export_features.py <stem> --revision vNN`` by
hand) runs the drawing's face selectors over that inventory. Face sets come from
the STEP's labels; its unmodified bytes supply ``step_sha256``.

Construction is one_piece unless the actual drawing notes explicitly supply
BUILT_UP_PERMISSION_NOTE, whose exact, nonempty text must occur in DRAWING_NOTES.
A material/process alternative (casting or solid stock) is not built-up permission.

Every non-default registry member is exported as its own STEP,
``member_step_paths``, under the neutral member name the full export already
uses. A requirement declared for a member (``configuration="<Member>"``) binds
to that STEP; the manifest records its ``configuration`` and each member STEP's
digest under ``member_steps``.

Every part with its own drawing has a bundle (``SUPPORTED_PARTS``); only the
parts whose drawing declares requirements (``DECLARED_PARTS``) list features.
An undeclared part's manifest carries what needs no drawing declaration
(identity, units, revision, material, STEP name and digest, construction from
its notes module, general tolerances, the model frame) and an empty
``[features]`` table. It never imports, cites or depends on the drawing module,
so drawing edits do not re-run its manifest.
"""

from __future__ import annotations

import ast
import hashlib
import importlib
import importlib.util
from functools import lru_cache
import json
import math
from pathlib import Path
from types import ModuleType
from typing import Any

import _config
import _part_configuration_exports
import _part_properties
import _surface_finish
from _feature_requirements import (
    discover_parts,
    metadata_for,
    requirements_for,
    source_tree,
)
from _gtol_face import FaceSpec
from _printed_tolerance import (
    angular_band_deg,
    drilled_oversize_mm,
    drilled_undersize_mm,
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_band_mm,
)
from _title_block_units import ANGLE_UNITS, LENGTH_UNITS, edge_break_chamfer_display, edge_break_radius_display, quantity

DECLARED_PARTS = discover_parts(Path(__file__).resolve().parent)


def drawn_parts(scripts: Path) -> tuple[str, ...]:
    """Every part with its own drawing: ``draw_<stem>.py`` beside the part builder
    ``build_<stem>.py`` (assembly drawings pair with ``build_<x>_assembly.py``).

    Static, like :func:`discover_parts`: no drawing or registry is imported, so
    enrolment never enters a bundle's cache key. ``test_part_coverage`` holds this
    equal to the drawing registry's part drawings.
    """
    scripts = Path(scripts)
    return tuple(
        stem
        for path in sorted(scripts.glob("draw_*.py"))
        if not (stem := path.stem.removeprefix("draw_")).endswith("_assembly")
        and (scripts / f"build_{stem}.py").is_file()
    )


SUPPORTED_PARTS = drawn_parts(Path(__file__).resolve().parent)
if _undrawn := sorted(set(DECLARED_PARTS) - set(SUPPORTED_PARTS)):
    raise RuntimeError(f"requirement declarations outside a part drawing: {_undrawn}")
REPO = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO / "cad" / "config"
OUT = REPO / "cad" / "out"
UNKNOWN = "unknown"


def _stem(stem: str) -> str:
    normalized = stem.replace("-", "_")
    if normalized not in SUPPORTED_PARTS:
        raise ValueError(f"unsupported feature-manifest part: {stem!r}")
    return normalized


def _drawing_module(stem: str) -> ModuleType:
    return importlib.import_module(f"draw_{stem}")


def _spec_module(stem: str) -> ModuleType:
    return importlib.import_module(f"{stem}_spec")


def _notes_module(stem: str) -> ModuleType:
    """The first of the notes module, the spec and the drawing that declares
    the sheet's ``DRAWING_NOTES``; a sheet whose notes module the part build
    imports keeps its notes in the drawing, so adding them re-keys no part."""
    name = f"{stem}_notes"
    modules = [importlib.import_module(name)] if importlib.util.find_spec(name) is not None else []
    modules += [_spec_module(stem), _drawing_module(stem)]
    for module in modules:
        if "DRAWING_NOTES" in _declarations(module):
            return module
    return modules[0]


def _undeclared_notes_path(stem: str) -> Path | None:
    """An undeclared part's ``DRAWING_NOTES`` owner: the notes module if it
    defines them, else the spec if it does. Read statically, so a module that
    owns no notes is neither imported nor keyed beyond the file read."""
    scripts = Path(__file__).resolve().parent
    for path in (scripts / f"{stem}_notes.py", scripts / f"{stem}_spec.py"):
        if path.is_file() and "DRAWING_NOTES" in _source_declarations(path.resolve(), source_tree(path.resolve())):
            return path.resolve()
    return None


def _undeclared_notes_module(stem: str) -> ModuleType | None:
    path = _undeclared_notes_path(stem)
    return None if path is None else importlib.import_module(path.stem)


def _builder_path(stem: str) -> Path:
    return Path(__file__).resolve().parent / f"build_{stem}.py"


def _builder_frame_cite(stem: str) -> list[str]:
    """An undeclared part's model frame is its builder's, cited by its docstring."""
    path = _builder_path(stem)
    declarations = _source_declarations(path, source_tree(path))
    if "__frame__" not in declarations:
        raise ValueError(f"build_{stem}: missing module docstring for the model-frame citation")
    return [declarations["__frame__"]]


def _declarations(module: ModuleType) -> dict[str, str]:
    """Resolve cached, current top-level declarations to ``<file>.py#<symbol>`` cites."""
    path = Path(module.__file__).resolve()
    return _source_declarations(path, source_tree(path))


def _target_names(target: ast.AST) -> tuple[str, ...]:
    if isinstance(target, ast.Name):
        return (target.id,)
    if isinstance(target, (ast.Tuple, ast.List)):
        return tuple(name for item in target.elts for name in _target_names(item))
    return ()


@lru_cache(maxsize=256)
def _source_declarations(path: Path, tree: ast.Module) -> dict[str, str]:
    relative = path.relative_to(REPO).as_posix()
    result = {}
    if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant) and isinstance(tree.body[0].value.value, str):
        result["__frame__"] = f"harmonic-analyzer/{relative}#__doc__"
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [name for target in node.targets for name in _target_names(target)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        else:
            continue
        for name in names:
            result[name] = f"harmonic-analyzer/{relative}#{name}"
    return result


def _cite(module: ModuleType, *names: str) -> list[str]:
    declarations = _declarations(module)
    missing = [name for name in names if name not in declarations]
    if missing:
        raise ValueError(f"{module.__name__}: missing citation symbol(s): {', '.join(missing)}")
    return [declarations[name] for name in names]


def _spec_cite(module: ModuleType, sources: tuple[str | tuple[str, str], ...]) -> list[str]:
    citations = []
    for source in sources:
        owner, name = (importlib.import_module(source[0]), source[1]) if isinstance(source, tuple) else (module, source)
        citations.extend(_cite(owner, name))
    return list(dict.fromkeys(citations))


def _title_cite(*keys: str, unit: str = "mm") -> list[str]:
    """Stable YAML paths to the ``unit`` sheet's title-block facts, validated as
    they are read. ``row.quantity`` names a unit-suffixed number without its
    suffix: ``linear_2pl.band`` cites ``linear_2pl.band_mm``, or on an inch
    sheet its ``in:`` row's ``in.linear_2pl.band_in``; rows the ``in:`` block
    does not list stay shared. Any other field (``digits``) is cited as named."""
    inch_rows = _config._doc("title_block")["in"]
    citations = []
    for key in keys:
        row_name, _, field = key.partition(".")
        row = _config.title_block(row_name, unit=unit)
        if field not in row:
            _value, suffix, _digits = quantity(row_name, row, field, {**LENGTH_UNITS, **ANGLE_UNITS})
            field = f"{field}_{suffix}"
        section = "in." if unit == "in" and row_name in inch_rows else ""
        citations.append(f"harmonic-analyzer/cad/config/title_block.yaml:{section}{row_name}.{field}")
    return citations


def _source_module_path(name: str, scripts: Path) -> Path:
    if not name or any(not component.isidentifier() for component in name.split(".")):
        raise ValueError(f"invalid citation source module: {name!r}")
    base = scripts.joinpath(*name.split("."))
    for path in (base.with_suffix(".py"), base / "__init__.py"):
        if path.is_file():
            return path.resolve()
    raise ValueError(f"missing citation source module: {name}")


def _source_modules(tree: ast.Module) -> set[str]:
    """Collect explicit (module, NAME) roots, including helper/runtime sources."""
    assignments = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                for name in _target_names(target):
                    assignments[name] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            assignments[node.target.id] = node.value

    def resolve(node: ast.AST, seen: frozenset[str] = frozenset()) -> ast.AST:
        if isinstance(node, ast.Name) and node.id in assignments and node.id not in seen:
            return resolve(assignments[node.id], seen | {node.id})
        return node

    modules = set()

    def add_sources(node: ast.AST) -> None:
        node = resolve(node)
        if not isinstance(node, (ast.Tuple, ast.List)):
            return
        for source in node.elts:
            if isinstance(source, ast.Starred):
                add_sources(source.value)
                continue
            source = resolve(source)
            if isinstance(source, ast.Tuple) and len(source.elts) == 2:
                owner, symbol = (resolve(item) for item in source.elts)
                if all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in (owner, symbol)):
                    modules.add(owner.value)

    for node in ast.walk(tree):
        if isinstance(node, ast.Tuple) and len(node.elts) == 2:
            # Also covers sourced values returned by declaration helpers.
            add_sources(node.elts[1])
        elif isinstance(node, ast.keyword) and node.arg in {"model_sources", "precision_sources"}:
            add_sources(node.value)
    return modules


def source_paths(stem: str) -> tuple[Path, ...]:
    """Statically cover this draw and its source closures; never import them.

    An undeclared part's manifest reads no drawing: its sources are the
    exporter, the closure of its ``DRAWING_NOTES`` owner, the notes/spec files
    read to find that owner and its builder file (the frame citation), never a
    draw module or drawing helper.
    """
    from _buildgraph import module_deps_of

    stem = _stem(stem)
    scripts = Path(__file__).resolve().parent
    notes = scripts / f"{stem}_notes.py"
    roots = {Path(__file__).resolve()}
    read: set[Path] = set()
    if stem in DECLARED_PARTS:
        if notes.is_file():
            roots.add(notes.resolve())
        drawing = _source_module_path(f"draw_{stem}", scripts)
        roots |= {drawing, _source_module_path(f"{stem}_spec", scripts)}
        roots.update(_source_module_path(name, scripts) for name in _source_modules(source_tree(drawing)))
    else:
        if (owner := _undeclared_notes_path(stem)) is not None:
            roots.add(owner)
        read = {path.resolve() for path in (notes, scripts / f"{stem}_spec.py") if path.is_file()}
        read.add(_builder_path(stem))
    paths = roots | read
    for path in roots:
        paths.update(Path(dependency).resolve() for dependency in module_deps_of(path))
    paths.add(CONFIG_DIR / "parts" / f"{stem.replace('_', '-')}.yaml")
    return tuple(sorted(paths))


def feature_selectors(stem: str, configuration: str | None = None) -> dict[str, tuple[FaceSpec, ...]]:
    """Resolve all STEP patches using each drawing's geometric feature domains.

    ``configuration`` selects one non-default member's requirements; ``None``
    the saved default member's. An undeclared part has none."""
    stem = _stem(stem)
    if stem not in DECLARED_PARTS:
        return {}
    drawing = _drawing_module(stem)
    return {
        name: declared.faces for name, declared in requirements_for(drawing).items()
        if declared.configuration == configuration
    }


def _finish_precision() -> int:
    return len(_surface_finish.ra(_surface_finish.MACHINED_UM).partition(".")[2])


def _drawing_features(
    stem: str, declarations: dict[str, Any], calls: dict[str, list[str]],
    precision_cite: list[str],
) -> dict[str, dict[str, Any]]:
    module = _spec_module(stem)
    result = {}
    for name, declared in declarations.items():
        call = calls[name]
        feature = {"kind": declared.kind, "frame": "model", "requirements": list(declared.requirements)}
        citations = {}
        if declared.configuration is not None:
            if declared.configuration not in member_step_configurations(stem):
                raise ValueError(f"draw_{stem}.{name}: configuration must be a literal non-default member")
            dashed = stem.replace("_", "-")
            feature["configuration"] = declared.configuration
            citations["configuration"] = [
                *call,
                f"harmonic-analyzer/cad/config/parts/{dashed}.yaml:{dashed}.configuration_quantities.{declared.configuration}",
            ]
        for key, (value, sources) in declared.fields.items():
            feature[key] = list(value) if isinstance(value, tuple) else value
            citations[key] = list(dict.fromkeys([*call, *_spec_cite(module, sources)]))
        if declared.precision:
            feature["precision"] = dict(declared.precision)
            if not precision_cite:
                raise ValueError(f"draw_{stem}: feature precision needs nonempty metadata precision_sources")
            citations["precision"] = list(dict.fromkeys([*call, *precision_cite]))
        feature["cite"] = citations
        result[name] = feature
    return result



def _construction(module: ModuleType) -> tuple[str, list[str]]:
    permission = getattr(module, "BUILT_UP_PERMISSION_NOTE", None)
    if permission is None:
        return "one_piece", _cite(module, "DRAWING_NOTES")
    if not isinstance(permission, str) or not permission.strip() or permission not in module.DRAWING_NOTES:
        raise ValueError(f"{module.__name__}.BUILT_UP_PERMISSION_NOTE must be explicit text in DRAWING_NOTES")
    return "built_up_permitted", _cite(module, "DRAWING_NOTES")


def requirement_manifest(stem: str) -> dict[str, Any]:
    """Pure drawing requirement data, before binding it to STEP face names.

    An undeclared part reads no drawing: no metadata, an empty features table,
    its builder's model frame and, when its notes/spec module has
    ``DRAWING_NOTES``, those notes and construction (otherwise ``unknown``)."""
    stem = _stem(stem)
    dashed = stem.replace("_", "-")
    facts = {}
    fact_citations = {}
    precision_cite = []
    if stem in DECLARED_PARTS:
        module = _spec_module(stem)
        drawing = _drawing_module(stem)
        declarations = requirements_for(drawing)
        relative = Path(drawing.__file__).resolve().relative_to(REPO).as_posix()
        calls = {name: [f"harmonic-analyzer/{relative}#requirement:{name}"] for name in declarations}
        metadata = [
            (declared, [f"harmonic-analyzer/{relative}#part_metadata:{ordinal}"])
            for ordinal, declared in enumerate(metadata_for(drawing), 1)
        ]
        frame_cite = [*_cite(module, "__frame__"), *_cite(drawing, "build")]
    else:
        calls, metadata = {}, []
        frame_cite = _builder_frame_cite(stem)
    for declared, call in metadata:
        for key, (value, sources) in declared.fields.items():
            facts[key] = value
            fact_citations[key] = [*call, *_spec_cite(module, sources)]
        if declared.model_sources:
            frame_cite += [*call, *_spec_cite(module, declared.model_sources)]
        if declared.precision_sources:
            if any((source[1] if isinstance(source, tuple) else source) == "__frame__" for source in declared.precision_sources):
                raise ValueError(f"draw_{stem}: precision_sources must cite printed precision, not a module docstring")
            precision_cite += [*call, *_spec_cite(module, declared.precision_sources)]
    if stem in DECLARED_PARTS:
        features = _drawing_features(stem, declarations, calls, precision_cite)
        notes_module = _notes_module(stem)
    else:
        features = {}
        notes_module = _undeclared_notes_module(stem)
    if notes_module is None:
        construction, construction_cite, notes, notes_cite = UNKNOWN, [], UNKNOWN, []
    else:
        construction, construction_cite = _construction(notes_module)
        notes, notes_cite = notes_module.DRAWING_NOTES.splitlines(), _cite(notes_module, "DRAWING_NOTES")
    row = _config.parts(dashed)
    registry = _config._doc("parts")
    registry_row = registry["parts"][dashed]
    registry_reference = f"harmonic-analyzer/cad/config/parts/{dashed}.yaml:{dashed}"
    defaults_reference = "harmonic-analyzer/cad/config/parts/_defaults.yaml"

    def registry_cite(*keys: str) -> list[str]:
        citations = []
        for key in keys:
            if key in {"material", "material_specification"} and "material_family" in registry_row:
                family = registry_row["material_family"]
                citations += [
                    f"{registry_reference}.material_family",
                    f"{defaults_reference}:material_families.{family}.{key}",
                ]
            elif key in registry_row:
                citations.append(f"{registry_reference}.{key}")
            elif key in registry.get("defaults", {}):
                citations.append(f"{defaults_reference}:defaults.{key}")
        return list(dict.fromkeys(citations))

    # The general rows the package's sheet prints, as physical millimetres.
    unit = _part_properties.part_drawing_unit(dashed)
    unit_cite = registry_cite("drawing_unit")
    general = {
        f"linear_{places}pl": printed_band_mm(places, unit=unit) for places in (1, 2, 3)
    }
    general.update({"angular_deg": angular_band_deg(unit=unit), "drilled_hole_plus": drilled_oversize_mm(unit=unit), "drilled_hole_minus": drilled_undersize_mm(unit=unit), "edge_break_r": edge_break_radius_mm(unit=unit), "chamfer_max": edge_break_chamfer_mm(unit=unit)})
    general["cite"] = {
        key: [*_title_cite(source, unit=unit), *unit_cite]
        for key, source in (
            ("linear_1pl", "linear_1pl.band"), ("linear_2pl", "linear_2pl.band"),
            ("linear_3pl", "linear_3pl.band"), ("angular_deg", "angular.value"),
            ("drilled_hole_plus", "drilled_hole.plus"), ("drilled_hole_minus", "drilled_hole.minus"),
            ("edge_break_r", "edge_break.radius"), ("chamfer_max", "edge_break.chamfer_max"),
        )
    }
    for name, feature in features.items():
        call = calls[name]
        for key in feature.get("precision", {}) if isinstance(feature.get("precision"), dict) else ():
            if precision_cite:
                feature["cite"][f"precision.{key}"] = list(dict.fromkeys([*call, *precision_cite]))
            if key in feature["cite"] and isinstance(feature.get(key), list) and len(feature[key]) == 2:
                places = feature["precision"][key]
                # A size finer than the title block's .XXX row carries its own band.
                rows = ("angular.value",) if key.endswith("_deg") else (f"linear_{places}pl.band",) if places <= 3 else ()
                feature["cite"][key] += _title_cite(*rows, "drilled_hole.plus", "drilled_hole.minus", unit=unit)
        if "finish_ra" in feature:
            if isinstance(feature.get("precision"), dict):
                feature["precision"]["finish_ra"] = _finish_precision()
                feature["cite"]["precision.finish_ra"] = [*call, *_cite(_surface_finish, "ra")]
        feature["faces"] = UNKNOWN
    for feature in features.values():
        for key in ("axis", "at", "normal", "plane"):
            if key in feature:
                feature["cite"][key] += frame_cite
        if "z_mm" in feature:
            # Source frames are rigid copies of model; cite each shared fact once.
            feature["cite"]["z_mm"] = list(dict.fromkeys([*feature["cite"]["z_mm"], *frame_cite]))
    frames: dict[str, Any] = {"model": {"origin": [0.0, 0.0, 0.0], "x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0], "cite": frame_cite}, "setup": UNKNOWN}
    datums: dict[str, Any] = {}
    for declared, call in metadata:
        for values, target in ((declared.frames, frames), (declared.datums, datums)):
            for name, (value, sources) in values.items():
                target[name] = {**value, "cite": [*call, *_spec_cite(module, sources)]}
    volume = {"volume_mm3": facts["volume_mm3"], "volume_cite": fact_citations["volume_mm3"]} if "volume_mm3" in facts else {}
    return {
        "part": dashed, "units": "mm", "precision": facts.get("precision", UNKNOWN),
        "step": bundle_paths(stem)[1].name, "step_sha256": UNKNOWN, "construction": construction, **volume, "cite_root": "harmonic-analyzer",
        **_member_steps(stem),
        "cite": {"construction": construction_cite, "units": frame_cite, "precision": fact_citations.get("precision", frame_cite), "frames": frame_cite},
        "drawing": {"number": row["number"], "revision": UNKNOWN, "cite": [*registry_cite("number"), "harmonic-analyzer/cad/config/release.yaml:next_revision", *_cite(_part_properties, "part_properties")]},
        "material": {"spec": row.get("material_specification", UNKNOWN), "name": row.get("material", UNKNOWN), "finish": facts.get("material.finish", row.get("finish", UNKNOWN)), "thickness": facts.get("material.thickness", UNKNOWN), "cite": [*registry_cite("material_specification", "material"), *fact_citations.get("material.finish", registry_cite("finish")), *fact_citations.get("material.thickness", [])]},
        "notes": {"manufacturing": notes, "process": facts.get("notes.process", row.get("process", UNKNOWN)), "edge_break": f"REMOVE BURRS AND BREAK SHARP EDGES {edge_break_radius_display(unit=unit)} OR CHAMFER {edge_break_chamfer_display(unit=unit)} MAX", "cite": [*fact_citations.get("notes.process", registry_cite("process")), *_title_cite("edge_break.radius", "edge_break.chamfer_max", "edge_break.digits", unit=unit), *unit_cite, *notes_cite]},
        "general_tolerances": general, "frames": frames, "datums": datums, "features": features,
    }


def _toml(data: dict[str, Any]) -> str:
    # All manifest containers are dictionaries or scalar/list values; inline
    # tables retain per-value citations without a TOML runtime dependency.
    def value(item: Any) -> str:
        if isinstance(item, str):
            return json.dumps(item, ensure_ascii=False)
        if isinstance(item, bool):
            return "true" if item else "false"
        if isinstance(item, (int, float)):
            if not math.isfinite(item):
                raise ValueError("non-finite manifest number")
            return repr(item)
        if isinstance(item, (list, tuple)):
            return "[" + ", ".join(value(entry) for entry in item) + "]"
        if isinstance(item, dict):
            return "{ " + ", ".join(f"{value(key)} = {value(entry)}" for key, entry in item.items()) + " }"
        raise TypeError(f"unsupported TOML value: {type(item).__name__}")
    lines = ["# Generated from CAD drawing contracts and adjacent raw STEP bytes; do not hand edit."]
    def table(node: dict[str, Any], path: tuple[str, ...] = ()) -> None:
        if path:
            lines.extend(("", "[" + ".".join(value(key) for key in path) + "]"))
        for key, item in node.items():
            if not isinstance(item, dict) or key in {"cite", "precision", "plane", "bounds"}:
                lines.append(f"{value(key)} = {value(item)}")
        for key, item in node.items():
            if isinstance(item, dict) and key not in {"cite", "precision", "plane", "bounds"}:
                table(item, (*path, key))
    table(data)
    return "\n".join(lines) + "\n"


def bundle_paths(stem: str, out: Path = OUT) -> tuple[Path, Path]:
    """Return the requirements manifest and scoped STEP in their shared bundle."""
    stem = _stem(stem)
    directory = Path(out) / "features" / stem
    return directory / "features.toml", directory / f"{stem.replace('_', '-')}.STEP"


@lru_cache(maxsize=256)
def step_configurations(stem: str) -> tuple[str, ...]:
    """The configurations a multi-configuration part also exports, one STEP each.

    Opt-in: the part's spec declares ``FEATURE_STEP_CONFIGURATIONS`` as a
    literal tuple of configuration names, read statically so dodo never
    imports a spec. A part that declares nothing (or has no spec module)
    exports only its bundle STEP (the saved, active configuration).
    """
    stem = _stem(stem)
    path = Path(__file__).resolve().parent / f"{stem}_spec.py"
    if not path.is_file():
        return ()
    for node in source_tree(path).body:
        target = node.target if isinstance(node, ast.AnnAssign) else (
            node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None
        )
        if not (isinstance(target, ast.Name) and target.id == "FEATURE_STEP_CONFIGURATIONS"):
            continue
        names = ast.literal_eval(node.value)
        if (
            not isinstance(names, tuple) or not names or len(set(names)) != len(names)
            or not all(isinstance(name, str) and name.isalnum() for name in names)
        ):
            raise ValueError(
                f"{stem}: FEATURE_STEP_CONFIGURATIONS must be a non-empty tuple of "
                f"distinct alphanumeric configuration names, found {names!r}"
            )
        return names
    return ()


def configuration_step_paths(stem: str, out: Path = OUT) -> dict[str, Path]:
    """Each declared configuration's STEP beside the bundle STEP, named by configuration."""
    _manifest, step = bundle_paths(stem, out)
    return {
        name: step.with_name(f"{step.stem}-{name}{step.suffix}")
        for name in step_configurations(stem)
    }


@lru_cache(maxsize=256)
def member_step_configurations(stem: str) -> tuple[str, ...]:
    """The part's non-default registry members, each exported as its own STEP.

    Every member is exported whether or not the drawing declares requirements
    for it, so a later ``configuration="<Member>"`` declaration binds offline
    to an already-exported member STEP and the COM export never reads a drawing.
    """
    return tuple(_part_configuration_exports.member_configurations(_stem(stem))[1:])


def member_step_paths(stem: str, out: Path = OUT) -> dict[str, Path]:
    """Each member's STEP beside the bundle STEP, under the member's neutral
    name (``<part>--<member>.STEP``), so the full export's member STEP is these
    exact bytes."""
    _manifest, step = bundle_paths(stem, out)
    dashed = _stem(stem).replace("_", "-")
    return {
        name: step.with_name(f"{_part_configuration_exports.mesh_key(dashed, name)}{step.suffix}")
        for name in member_step_configurations(stem)
    }


def shown_step_paths(stem: str, out: Path = OUT) -> dict[str, Path]:
    """Each non-default configuration the COM leaf shows, with its STEP: the
    declared ``FEATURE_STEP_CONFIGURATIONS`` then the registry members. A name
    in both would be shown twice and its configuration STEP never written."""
    configurations = configuration_step_paths(stem, out)
    members = member_step_paths(stem, out)
    overlap = sorted(set(configurations) & set(members))
    if overlap:
        raise ValueError(f"{stem}: {overlap} are both FEATURE_STEP_CONFIGURATIONS and registry members")
    return {**configurations, **members}


def exported_steps(stem: str, out: Path = OUT) -> tuple[Path, ...]:
    """Every STEP the part's COM leaf writes, each with its face inventory."""
    return (bundle_paths(stem, out)[1], *shown_step_paths(stem, out).values())


def _member_steps(stem: str) -> dict[str, Any]:
    """The manifest's ``member_steps`` table, absent for a single-member bundle."""
    paths = member_step_paths(stem)
    if not paths:
        return {}
    return {"member_steps": {name: {"step": path.name, "step_sha256": UNKNOWN} for name, path in paths.items()}}


# A split periodic face labels each STEP half with its native name. The issue
# #1204 spike found the v38 rocker-arm pivot bore as two Ø6.5 halves, so a
# half-labelled split (one patch) must fail, not ship a partial datum A.
STEP_FACE_COUNTS = {"ch_rocker_arm": {"pivot_bore": 2}}


def write_manifest(stem: str, step: Path, *, revision: str) -> Path:
    """Bind the drawing's requirement features to the exported STEP(s) through
    their face inventories and write the adjacent requirements TOML.

    No SolidWorks: the STEPs and inventories already exist beside ``step``."""
    from _export_feature_faces import FeatureFaceError, bind_features

    stem = _stem(stem)
    step = Path(step)
    path = step.with_name(bundle_paths(stem)[0].name)
    # Remove any previous features.toml before rebinding so a failed rebind
    # never leaves a stale manifest behind (#3261).
    path.unlink(missing_ok=True)
    content = step.read_bytes()
    manifest = requirement_manifest(stem)
    step_cite = f"harmonic-analyzer/cad/out/features/{stem}/{step.name}"
    scopes = {None: (step, step_cite)}
    for cfg, member_path in member_step_paths(stem).items():
        member_step = step.with_name(member_path.name)
        member_cite = f"harmonic-analyzer/cad/out/features/{stem}/{member_step.name}"
        scopes[cfg] = (member_step, member_cite)
        manifest["member_steps"][cfg].update(step_sha256=hashlib.sha256(member_step.read_bytes()).hexdigest(), cite=[member_cite])
    for cfg, (scoped, scoped_cite) in scopes.items():
        faces = bind_features(scoped, feature_selectors(stem, cfg))
        for name, refs in faces.items():
            feature = manifest["features"][name]
            feature["faces"] = refs
            feature["cite"]["faces"] = [scoped_cite]
    for name, expected in STEP_FACE_COUNTS.get(stem, {}).items():
        if name not in manifest["features"]:
            raise FeatureFaceError(f"{stem}: STEP_FACE_COUNTS names {name!r}, which the drawing no longer declares")
        found = len(manifest["features"][name].get("faces", ()))
        if found != expected:
            raise FeatureFaceError(f"{stem}.{name}: expected exactly {expected} STEP patches, found {found}")
    manifest["step"] = step.name
    manifest["step_sha256"] = hashlib.sha256(content).hexdigest()
    manifest["cite"]["step_sha256"] = [step_cite]
    manifest["drawing"]["revision"] = revision
    partial = path.with_suffix(".toml.partial")
    partial.write_text(_toml(manifest), encoding="utf-8", newline="\n")
    partial.replace(path)
    return path


def main(argv: list[str] | None = None) -> int:
    """Write ``features.toml`` for parts whose STEP and face inventory exist.

    The ``package:manifest:<stem>`` task, and the seat-free way to bind new or
    changed requirement declarations to an already-exported (or fetched) STEP."""
    import argparse

    import _telemetry

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("stems", nargs="+", help="parts with a feature bundle")
    parser.add_argument("--out", type=Path, default=OUT, help="output root (default: cad/out)")
    parser.add_argument(
        "--revision",
        required=True,
        help="release revision stamped into features.toml drawing.revision",
    )
    args = parser.parse_args(argv)
    _telemetry.set_service("export-features")
    _telemetry.configure()
    for stem in args.stems:
        path = write_manifest(stem, bundle_paths(stem, args.out)[1], revision=args.revision)
        _telemetry.info(f"export-features: wrote {path}", part=stem)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

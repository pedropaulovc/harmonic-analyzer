"""Issue #290 cutover: every drawn package declares its ``drawing_unit`` explicitly.

Each part row (``cad/config/parts/<stem>.yaml``) and assembly contract
(``cad/config/assemblies/<stem>.yaml``) states ``drawing_unit: in``; only the
metric-only supplier packages on ``METRIC_PACKAGES`` state ``drawing_unit: mm``
(drawing-simplicity-policy.md, "How the repository implements the
guidelines"). A part with no sheet (``test_part_coverage.
PART_DRAWING_EXEMPTIONS``) need not declare one, but any unit it does declare
obeys the same rules. ``_package_units.drawing_unit`` still resolves an omitted
key to ``mm``, so this reads each package's own raw row, never the resolved
unit. Pure YAML; no SolidWorks.
"""

from __future__ import annotations

import ast
from pathlib import Path

import yaml

import _buildgraph as bg
from test_part_coverage import PART_DRAWING_EXEMPTIONS

# Metric-only supplier packages: package -> why its sheet stays millimetres.
# Each reason cites one of its row's ``supplier_skus``. None remain since the
# oblique trammel jig's HGR15/KP08/Tr8 packages were deleted (2026-11-17).
METRIC_PACKAGES: dict[str, str] = {}

# Only these infrastructure modules may call ``_package_units.drawing_unit``
# directly. Build/draw entry points read their own package via
# ``part_drawing_unit`` / ``assembly_contract``; shared specs and geometry
# modules state their unit literally so importers do not key on foreign part
# rows (#2701).
_DRAWING_UNIT_CALLERS = frozenset(
    {
        "_assembly_contract.py",
        "_package_units.py",
        "_part_properties.py",
    }
)

# Multi-part or cross-part literal ``*UNIT`` declarations whose filename does
# not map 1:1 to a single ``parts/<stem>`` row: (filename, attr) -> owning
# packages checked against ``cad/config/{parts,assemblies}/*.yaml``.
SPEC_UNIT_PACKAGES: dict[tuple[str, str], tuple[str, ...]] = {
    ("ch_keeper_fitup.py", "UNIT"): ("assemblies/ch-channel",),
    ("ch_pivot_bracket_sides.py", "SUPPORT_UNIT"): ("parts/fr-rocker-arm-support",),
    ("cone_shaft_land_bands.py", "UNIT"): ("parts/dt-cone-gear-shaft",),
    ("dt_cone_swing_platform_checks.py", "_BASE_UNIT"): ("parts/fr-harmonic-base",),
    ("dt_crankshaft_spec.py", "POST_UNIT"): ("parts/dt-cone-pivot-post",),
    ("dt_crankshaft_spec.py", "_SPROCKET_UNIT"): ("parts/pd-transgear-removable",),
    ("dt_pinion_lift_rod_spec.py", "CAM_UNIT"): ("parts/dt-pinion-cam",),
    ("mg_lever_thread_joint.py", "LEVER_UNIT"): ("parts/mg-magnifying-lever",),
    ("ms_stop_spec.py", "UNIT"): ("parts/ms-stop-block", "parts/ms-stop-plate"),
    ("pinion_rig_layout.py", "DRUM_LEN_UNIT"): ("parts/dt-alignment-pinion",),
    ("pinion_rig_layout.py", "LENGTH_UNIT"): (
        "parts/dt-pinion-lift-rod",
        "parts/dt-pinion-pivot-shaft",
    ),
    ("sh_column_clamp_fit.py", "UNIT"): (
        "parts/sh-column-clamp-front",
        "parts/sh-column-clamp-back",
    ),
    ("sm_gooseneck_geom.py", "SHEET_UNIT"): (
        "parts/sm-gooseneck",
        "parts/sm-gooseneck-end-plug",
    ),
    ("sm_summing_lever_interface.py", "UNIT"): ("parts/sm-summing-lever",),
    ("sm_vn_knife_mount_dowel_spec.py", "_MOUNT_UNIT"): ("parts/sm-knife-mount",),
    ("sm_vn_knife_mount_dowel_spec.py", "_FRAME_UNIT"): ("parts/fr-top-frame",),
}

_UNITS = ("in", "mm")
_MISSING = object()
_SPEC_SUFFIXES = ("_spec", "_geom", "_geometry", "_section")


def _source(package: str) -> str:
    return f"cad/config/{package}.yaml"


def _undrawn_parts() -> set[str]:
    """``PART_DRAWING_EXEMPTIONS`` (underscore build stems) as packages."""
    return {f"parts/{stem.replace('_', '-')}" for stem in PART_DRAWING_EXEMPTIONS}


def _load(path: Path) -> object:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _package_rows() -> dict[str, object]:
    """Package (``parts/<stem>`` / ``assemblies/<stem>``) -> its own raw row.

    ``parts/_defaults.yaml`` is registry metadata, not a package. A part file
    holds exactly its own row, as ``_config`` requires."""
    rows: dict[str, object] = {}
    for path in map(Path, bg.parts_registry_files()):
        if path.name == "_defaults.yaml":
            continue
        doc = _load(path)
        assert isinstance(doc, dict) and set(doc) == {path.stem}, (
            f"{_source(f'parts/{path.stem}')}: must define exactly the part "
            f"{path.stem!r}"
        )
        rows[f"parts/{path.stem}"] = doc[path.stem]
    for path in map(Path, bg.assembly_contract_files()):
        rows[f"assemblies/{path.stem}"] = _load(path)
    return rows


def _declarations() -> dict[str, object]:
    """Package -> its declared ``drawing_unit`` (``_MISSING`` when absent)."""
    declared: dict[str, object] = {}
    for package, row in _package_rows().items():
        assert isinstance(row, dict), f"{_source(package)}: row is not a mapping"
        declared[package] = row.get("drawing_unit", _MISSING)
    return declared


def test_census_covers_both_families_and_every_allowlisted_package():
    rows = _package_rows()
    for family in ("parts", "assemblies"):
        assert any(package.startswith(f"{family}/") for package in rows), (
            f"no {family} packages found under cad/config/{family}/"
        )
    absent = sorted(set(METRIC_PACKAGES) - set(rows))
    assert not absent, f"METRIC_PACKAGES names packages with no YAML row: {absent}"
    absent = sorted(_undrawn_parts() - set(rows))
    assert not absent, f"PART_DRAWING_EXEMPTIONS names parts with no YAML row: {absent}"
    for package, reason in METRIC_PACKAGES.items():
        skus = [str(sku) for sku in rows[package].get("supplier_skus") or []]
        assert any(sku in reason for sku in skus), (
            f"{package}: METRIC_PACKAGES reason cites none of its supplier_skus "
            f"{skus}: {reason!r}"
        )


def test_every_drawn_package_declares_a_valid_drawing_unit():
    undrawn = _undrawn_parts()
    problems = []
    for package, unit in sorted(_declarations().items()):
        if unit is _MISSING:
            if package in undrawn:
                continue
            problems.append(
                f"{package} ({_source(package)}): declares no drawing_unit; the "
                "mm fallback is not a declaration"
            )
        elif unit not in _UNITS:
            problems.append(
                f"{package} ({_source(package)}): drawing_unit {unit!r} is not "
                f"one of {_UNITS}"
            )
    assert not problems, "\n".join(problems)


def test_only_allowlisted_metric_supplier_packages_declare_millimetres():
    problems = []
    for package, unit in sorted(_declarations().items()):
        if unit not in _UNITS:
            continue  # test_every_drawn_package_declares_a_valid_drawing_unit
        expected = "mm" if package in METRIC_PACKAGES else "in"
        if unit == expected:
            continue
        if expected == "in":
            problems.append(
                f"{package} ({_source(package)}): declares 'mm' but is not a "
                "metric-only supplier package on METRIC_PACKAGES"
            )
        else:
            problems.append(
                f"{package} ({_source(package)}): on METRIC_PACKAGES but declares "
                f"{unit!r}; declare 'mm' or drop it from the allowlist"
            )
    assert not problems, "\n".join(problems)


def _non_test_scripts() -> list[Path]:
    return [
        path
        for path in sorted(bg.SCRIPTS_DIR.glob("*.py"))
        if not path.name.startswith("test_")
    ]


def _default_spec_package(path: Path, attr: str, rows: dict[str, object]) -> str | None:
    if attr not in ("UNIT", "SHEET_UNIT"):
        return None
    stem = path.stem
    for suffix in _SPEC_SUFFIXES:
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    if stem.startswith("build_"):
        stem = stem[len("build_") :]
    package = f"parts/{stem.replace('_', '-')}"
    return package if package in rows else None


def _literal_unit_assignments(tree: ast.Module) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for stmt in tree.body:
        targets: list[tuple[str, ast.expr]] = []
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    targets.append((target.id, stmt.value))
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.value is not None
        ):
            targets.append((stmt.target.id, stmt.value))
        for name, value in targets:
            if not (name == "UNIT" or name.endswith("_UNIT")):
                continue
            if isinstance(value, ast.Constant) and value.value in _UNITS:
                found.append((name, value.value))
    return found


def test_no_non_infra_script_calls_drawing_unit_directly():
    """#2701: shared specs state their sheet unit literally instead of reading
    ``_config.parts(...)`` through ``drawing_unit(...)`` at import time."""
    offenders: list[str] = []
    for path in _non_test_scripts():
        if path.name in _DRAWING_UNIT_CALLERS:
            continue
        text = path.read_text(encoding="utf-8")
        if "drawing_unit" not in text:
            continue
        tree = ast.parse(text, filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = (
                func.id
                if isinstance(func, ast.Name)
                else (func.attr if isinstance(func, ast.Attribute) else "")
            )
            if name == "drawing_unit":
                offenders.append(f"{path.name}:{node.lineno}")
    assert not offenders, (
        "calling drawing_unit() outside _package_units/_part_properties/"
        "_assembly_contract couples importers to foreign registry rows (#2701): "
        + ", ".join(offenders)
    )


def test_literal_spec_units_match_their_package_rows():
    """Every literal ``*UNIT`` constant in a spec/helper agrees with its owning
    package row's ``drawing_unit`` in ``cad/config/{parts,assemblies}/*.yaml``."""
    declared = _declarations()
    rows = _package_rows()
    seen_explicit: set[tuple[str, str]] = set()
    checked = 0
    problems: list[str] = []

    for path in _non_test_scripts():
        text = path.read_text(encoding="utf-8")
        if "UNIT" not in text:
            continue
        tree = ast.parse(text, filename=str(path))
        for attr, unit in _literal_unit_assignments(tree):
            key = (path.name, attr)
            if key in SPEC_UNIT_PACKAGES:
                seen_explicit.add(key)
                packages = SPEC_UNIT_PACKAGES[key]
            else:
                package = _default_spec_package(path, attr, rows)
                if package is None:
                    problems.append(
                        f"{path.name}.{attr} = {unit!r}: unmapped literal unit; "
                        "register its owning package(s) in SPEC_UNIT_PACKAGES"
                    )
                    continue
                packages = (package,)
            for package in packages:
                checked += 1
                if package not in declared:
                    problems.append(
                        f"{path.name}.{attr}: mapped package {package!r} has no YAML row"
                    )
                    continue
                row_unit = declared[package]
                if row_unit != unit:
                    problems.append(
                        f"{path.name}.{attr} = {unit!r} disagrees with "
                        f"{_source(package)} drawing_unit = {row_unit!r}"
                    )

    stale = sorted(set(SPEC_UNIT_PACKAGES) - seen_explicit)
    if stale:
        problems.append(
            f"SPEC_UNIT_PACKAGES names absent literal unit declarations: {stale}"
        )
    assert checked >= 140, f"expected >=140 spec unit checks, ran {checked}"
    assert not problems, "\n".join(problems)

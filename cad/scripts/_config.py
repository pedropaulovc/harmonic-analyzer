"""Config loader for the YAML source-of-truth files in ``cad/config/``.

Build scripts import parametrics, fits, and materials from here; derived
geometry (centre distances, cam grids, incline trig) stays in the build scripts
and only tabular inputs live in YAML.

    from _config import channels, machine, fit, cone_teeth
    DP = machine("gear_train", "diametral_pitch")
    for ch in channels():
        teeth = ch["cone_teeth"]
    backlash = fit("gear_mesh", "rack_backlash_mm")
"""

from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


_RELEASE_VERSION_RE = re.compile(r"^v([1-9]\d*)$")


def _load(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


@functools.lru_cache(maxsize=None)
def _doc(name: str) -> dict[str, Any]:
    """One config doc as a dict. ``machine``, ``parts`` and ``tolerances`` are
    split across per-concern files to limit cache blast radius; aggregation
    preserves the exact document shape seen by accessors and audits."""
    split_dir = CONFIG_DIR / name
    if split_dir.is_dir():
        if name == "machine":
            # machine/_base.yaml (units) + one file per subsystem dict.
            agg: dict[str, Any] = dict(_load(split_dir / "_base.yaml"))
            for p in sorted(split_dir.glob("*.yaml")):
                if p.name != "_base.yaml":
                    agg.update(_load(p))
            return agg
        if name == "parts":
            # parts/_defaults.yaml (defaults:) + one file per registry entry.
            defaults = _load(split_dir / "_defaults.yaml")
            entries: dict[str, Any] = {}
            for p in sorted(split_dir.glob("*.yaml")):
                if p.name != "_defaults.yaml":
                    # Own-row cache keys omit every other part's file.
                    part = _load(p)
                    if set(part) != {p.stem}:
                        raise ValueError(
                            f"{p} must define exactly the part {p.stem!r}, "
                            f"found {sorted(part)}"
                        )
                    row = part[p.stem]
                    if isinstance(row, dict) and "machinist_exceptions" in row:
                        raise ValueError(
                            f"{p}: machinist_exceptions belong in "
                            f"cad/config/exceptions/{p.stem}.yaml, not the part registry"
                        )
                    entries.update(part)
            return {**defaults, "parts": entries}
        if name == "tolerances":
            # The cache key narrows fit('<g>') to tolerances/<g>.yaml, so a
            # group defined in any other file would be read but not keyed.
            agg = dict(_load(split_dir / "_base.yaml"))
            if "fits" in agg:
                raise ValueError(f"{split_dir / '_base.yaml'} must not define fits")
            fits: dict[str, Any] = {}
            for p in sorted(split_dir.glob("*.yaml")):
                if p.name == "_base.yaml":
                    continue
                group = _load(p)
                if set(group) != {p.stem}:
                    raise ValueError(
                        f"{p} must define exactly the fit group {p.stem!r}, "
                        f"found {sorted(group)}"
                    )
                fits.update(group)
            return {**agg, "fits": fits}
    path = CONFIG_DIR / f"{name}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"config file missing: {path}")
    return _load(path)


def release_revision() -> str:
    """Return the next compact release revision stamped into CAD metadata."""
    value = str(_doc("release")["next_revision"]).strip()
    if not _RELEASE_VERSION_RE.fullmatch(value):
        raise ValueError(f"invalid next_revision in release.yaml: {value!r}")
    return value


def channels() -> list[dict[str, Any]]:
    """The 20 channel rows, ordered by build-loop index (j)."""
    rows = _doc("channels")["channels"]
    return sorted(rows, key=lambda r: r["index"])


def active_count() -> int:
    """Number of channels instantiated in CAD (from ``machine/channels.yaml``).

    Lower this below 20 to speed up debug builds (each channel adds a cylinder
    gear, cam-follower, rocker, amplitude bar, top lever, and spring). Reset to
    20 for validation and release. Limits only the per-channel mechanism to the
    first ``active_count`` channels; all 20 cone gears and all 20
    ``channels.yaml`` rows (gear law, ratios, synthesis truth model) remain.
    """
    return int(machine("channels", "active_count"))


def active_channels() -> list[dict[str, Any]]:
    """The first ``active_count`` channel rows (channels built in CAD)."""
    return channels()[: active_count()]


def cone_teeth(index: int) -> int:
    """Cone-gear tooth count for 0-based channel ``index``."""
    return channels()[index]["cone_teeth"]


def amplitudes() -> list[float]:
    """The a_j coefficient vector, indexed by channel (amplitude-bar stations)."""
    return [ch["amplitude_mm"] for ch in channels()]


def poses() -> dict[str, Any]:
    """The saved assembly pose configurations (poses.yaml): ``amplitude_fan``
    (per-channel amplitude_mm + configuration name) and ``sinusoid``
    (crank_turns + configuration name). Default is never listed here."""
    return _doc("poses")


def machine(*keys: str) -> Any:
    """Walk machine.yaml, e.g. ``machine('gear_train', 'diametral_pitch')``."""
    node: Any = _doc("machine")
    for key in keys:
        node = node[key]
    return node


def fit(group: str, *keys: str) -> Any:
    """A fit value from ``tolerances/<group>.yaml``, e.g. ``fit('gear_mesh', 'rack_backlash_mm')``."""
    node: Any = _doc("tolerances")["fits"][group]
    for key in keys:
        node = node[key]
    return node


def title_block(kind: str, *, unit: str = "mm") -> dict[str, Any]:
    """A title-block general tolerance row from title_block.yaml.

    ``title_block('linear_2pl')`` -> ``{value_in, band_mm, digits}``;
    ``title_block('angular')``    -> ``{value_deg, digits}``.  ``unit="in"``
    reads the ``in:`` section's row where it lists one (``{value_in, band_in,
    digits}``) and the shared top-level row otherwise.  Read printed bands
    through ``_printed_tolerance`` and render title-block text through
    ``_title_block_units``, which own the unit-explicit keys.
    """
    doc = _doc("title_block")
    if unit not in ("mm", "in"):
        raise ValueError(f"unknown title-block unit {unit!r}")
    section = doc["in"] if unit == "in" else {}
    return section.get(kind, doc[kind])


def provenance(doc: str, *keys: str) -> dict[str, Any]:
    """The ``source``/``confidence``/``notes`` triple for a config node.

    Provenance stays inline in the YAML (DIMENSIONS.md is the curated
    narrative) so the Part D custom-property writer can stamp ``Source``,
    ``Confidence``, and ``Notes`` onto parts. ``doc`` is the file stem and
    ``keys`` walk into it (empty returns file-level provenance, as on
    channels.yaml).

        provenance("machine", "cone_incline")   # -> {source, confidence, notes}
        provenance("channels")                  # -> file-level triple
    """
    node: Any = _doc(doc)
    for key in keys:
        node = node[key]
    return {k: node[k] for k in ("source", "confidence", "notes") if k in node}


_FAMILY_OWNED_KEYS = ("material", "material_specification")


@functools.lru_cache(maxsize=None)
def _parts_registry() -> dict[str, Any]:
    """Registry rows with each ``material_family`` replaced by the family's
    owned keys (naming both the family and an owned key is an error)."""
    doc = _doc("parts")
    families = doc.get("material_families", {})
    registry: dict[str, Any] = {}
    for stem, row in doc["parts"].items():
        family = row.get("material_family")
        if family is None:
            registry[stem] = row
            continue
        clash = [k for k in _FAMILY_OWNED_KEYS if k in row]
        if clash:
            raise ValueError(
                f"part {stem!r}: material_family {family!r} owns {clash}; "
                "drop the explicit keys or the family"
            )
        if family not in families:
            raise KeyError(f"part {stem!r}: unknown material_family {family!r}")
        expanded = {k: v for k, v in row.items() if k != "material_family"}
        expanded.update({k: str(families[family][k]) for k in _FAMILY_OWNED_KEYS})
        registry[stem] = expanded
    return registry


def parts(stem: str | None = None) -> dict[str, Any]:
    """Part registry from ``parts.yaml``, with each ``material_family`` expanded
    to ``material`` and ``material_specification`` from ``parts/_defaults.yaml``.
    When ``stem`` is given, returns that part's record merged over ``defaults:``.
    """
    registry = _parts_registry()
    if stem is None:
        return {name: dict(row) for name, row in registry.items()}
    if stem not in registry:
        raise KeyError(f"part not in registry: {stem}")
    return {**_doc("parts").get("defaults", {}), **registry[stem]}


def materials() -> dict[str, Any]:
    return _doc("materials")


def palette(name: str) -> tuple[float, float, float]:
    return tuple(_doc("materials")["palette"][name])  # type: ignore[return-value]

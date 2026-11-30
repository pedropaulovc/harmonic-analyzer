"""Per-assembly build contracts: ``cad/config/assemblies/<dashed-stem>.yaml``.

Each file holds one assembly's flip-seed polarities and free-DOF contract
(freed DOF count, required and allowed under-constrained families), so
``dodo.py`` narrows the ``"assemblies/*"`` config token to the task's own file
instead of re-keying all assemblies when one changes (see ``_config_deps``).

Kept separate from ``_config.py`` because parts do not read this data and
editing ``_config.py`` re-keys every part in the build.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from pathlib import Path

import yaml

from _package_units import DrawingUnit, drawing_unit

CONTRACT_DIR = Path(__file__).resolve().parent.parent / "config" / "assemblies"

_REQUIRED_KEYS = frozenset(
    {"number", "flip_invert", "allowed_free_stems", "required_free_stems", "free_dof"}
)
# The assembly drawing's owner-declared machinist-review exceptions share the
# file (drawing-simplicity-policy.md "Named exceptions"); machinist_exceptions
# reads them and the build ignores them.
_KNOWN_KEYS = _REQUIRED_KEYS | {
    "free_dof_per_active_channel",
    "carries_chain",
    "machinist_exceptions",
    "drawing_unit",
}


@dataclass(frozen=True)
class AssemblyContract:
    """One assembly's contract, loaded from its YAML file.

    ``flip_invert``: ``_assembly._flip_sig`` signatures (with optional ``@<diag>``)
    whose distance drivers seat opposite the plain sign rule; shared signatures are
    listed in each assembly file that queries them.
    ``allowed_free_stems`` / ``required_free_stems``: families allowed vs required to
    read under-constrained during incremental refresh and ``verify:soundness``.
    ``free_dof`` (+ ``free_dof_per_active_channel`` x active channels): freed DOF in
    the saved model. ``carries_chain``: passes authored wheel mounts to soundness
    interference (541011de0) so chain-on-sprocket mesh is not flagged.
    ``drawing_unit``: sheet, TOL_* stamp, and model unit (default ``"mm"``).
    """

    stem: str
    path: Path
    number: str
    flip_invert: frozenset[str]
    allowed_free_stems: tuple[str, ...]
    required_free_stems: tuple[str, ...]
    free_dof: int
    free_dof_per_active_channel: int
    carries_chain: bool
    drawing_unit: DrawingUnit


def contract_path(stem: str) -> Path:
    """Return the contract file path for a dashed assembly stem (e.g. ``"drive-train"``)."""
    return CONTRACT_DIR / f"{stem}.yaml"


def _string_list(path: Path, key: str, value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ValueError(f"{path}: {key} must be a list of non-empty strings")
    duplicates = sorted({v for v in value if value.count(v) > 1})
    if duplicates:
        raise ValueError(f"{path}: {key} lists {duplicates} more than once")
    return tuple(value)


def _text(path: Path, key: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path}: {key} must be a non-empty string")
    return value


def _count(path: Path, key: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{path}: {key} must be a non-negative integer")
    return value


def _flag(path: Path, key: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{path}: {key} must be true or false")
    return value


@functools.lru_cache(maxsize=None)
def assembly_contract(stem: str) -> AssemblyContract:
    """Load and validate one assembly's contract.

    Raises if the file is missing, because an empty seed set would seat inverted
    references on the wrong side and fail mates with a misleading error.
    """
    path = contract_path(stem)
    if not path.is_file():
        raise FileNotFoundError(
            f"assembly contract missing: {path} -- every assembly in "
            "_buildgraph.ASSEMBLY_ORDER needs one (empty lists are fine)"
        )
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: expected a mapping")
    missing = sorted(_REQUIRED_KEYS - doc.keys())
    unknown = sorted(doc.keys() - _KNOWN_KEYS)
    if missing or unknown:
        raise ValueError(f"{path}: missing keys {missing}, unknown keys {unknown}")
    return AssemblyContract(
        stem=stem,
        path=path,
        number=_text(path, "number", doc["number"]),
        flip_invert=frozenset(_string_list(path, "flip_invert", doc["flip_invert"])),
        allowed_free_stems=_string_list(
            path, "allowed_free_stems", doc["allowed_free_stems"]
        ),
        required_free_stems=_string_list(
            path, "required_free_stems", doc["required_free_stems"]
        ),
        free_dof=_count(path, "free_dof", doc["free_dof"]),
        free_dof_per_active_channel=_count(
            path,
            "free_dof_per_active_channel",
            doc.get("free_dof_per_active_channel", 0),
        ),
        carries_chain=_flag(path, "carries_chain", doc.get("carries_chain", False)),
        drawing_unit=drawing_unit(str(path), doc),
    )


def contract_files() -> list[Path]:
    """Every assembly contract file (the ``"assemblies/*"`` family)."""
    return sorted(CONTRACT_DIR.glob("*.yaml"))

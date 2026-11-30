"""Transient free-DOF drive replay for verify and diagnostics paths.

Kept outside ``_assembly.py`` so edits here do not re-key the 8-assembly build
cache (``verify:`` tasks depend on it directly via ``POSTBUILD_PY`` in
``dodo.py``; build-path incremental refresh helpers stay in ``_assembly.py``,
codex #193). Loads ``.<stem>.dof.json`` and authors transient ``DRIVE_*`` mates
on a reopened model; callers must discard the document unsaved via
``_session.discard_open_documents``. Imports from ``_assembly`` one-way only.
"""
from __future__ import annotations

import json

from typing import Any

from _assembly import (
    _mate,
    dof_manifest_path,
)
from _check import check

# Transiently authored drive mates are named ``DRIVE_<key>`` so the kinematics
# sweeps can target them (e.g. the pen equation drives ``D1@DRIVE_pen_travel``).
# They exist only in-memory: the caller discards the document unsaved.
DRIVE_PREFIX = "DRIVE_"


def load_dof_manifest(name: str) -> list[dict[str, Any]]:
    """Read the free-DOF drive specs for ``<name>.SLDASM`` (``[]`` if none)."""
    path = dof_manifest_path(name)
    if not path.exists():
        return []
    return json.loads(path.read_text()).get("specs", [])


def _rename_drive_mate(adapter: Any, mate: Any, key: str) -> str:
    """Rename a just-authored transient drive mate to ``DRIVE_<key>``.

    ``mate`` is the dict :func:`_assembly._mate` returns (it carries the SW
    feature ``name``). Renaming uses ``IFeature::Name`` via the adapter's
    ``rename_feature``. ``DRIVE_<key>`` must be unique in the tree (distinct
    keys) and free of SW-reserved characters. Returns the new name."""
    from solidworks_mcp.adapters.base import RenameFeatureParameters

    old = mate.get("name") if isinstance(mate, dict) else str(mate)
    if not old:
        raise RuntimeError(f"_rename_drive_mate: mate has no resolvable name ({mate!r})")
    new = f"{DRIVE_PREFIX}{key}"
    check(
        f"rename drive mate {old!r} -> {new!r}",
        adapter.rename_feature(RenameFeatureParameters(old_name=old, new_name=new)),
    )
    return new


def author_dof_drives(adapter: Any, specs: list[dict[str, Any]]) -> list[str]:
    """Author transient ``DRIVE_<key>`` mates on the active assembly and rebuild.

    Reconstructs each :class:`MateEntityRef` on its recorded ``flip`` side
    (#185) with optional ``verify``/``witness`` targets (#154). Callers must
    discard the modified document unsaved.
    """
    from solidworks_mcp.adapters.base import MateEntityRef

    names: list[str] = []
    for spec in specs:
        entities = [MateEntityRef(**e) for e in spec["entities"]]
        verify = None
        if spec.get("verify"):
            verify = (spec["verify"][0], list(spec["verify"][1]))
        witness = None
        if spec.get("witness"):
            # The recorded off-origin branch witness (#154): local point +
            # authored world position, so a flip-ambiguous angle replay fails
            # loud on the wrong lean exactly like the build would.
            witness = (list(spec["witness"][0]), list(spec["witness"][1]))
        res = _mate(
            adapter,
            f"transient drive {spec['key']}",
            spec["kind"],
            entities,
            verify=verify,
            witness=witness,
            flip=bool(spec.get("flip", False)),
            **spec.get("params", {}),
        )
        names.append(_rename_drive_mate(adapter, res, spec["key"]))
    if names:
        adapter._attempt(lambda: adapter.currentModel.ForceRebuild3(False), default=None)
    return names

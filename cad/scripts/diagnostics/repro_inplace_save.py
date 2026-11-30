r"""Isolated repro: can an assembly opened from disk be saved in place without dialogs
or a UIAutomation watchdog?

Background: ``build_engagement_configs`` hit a destructive failure calling
``adapter.save_file(PATH)`` on ``dt-drive-train.SLDASM``. Normal builds succeed
through ``save_file`` (via ``save_assembly_and_images``) because they create a new
assembly (active doc title != target path), whereas the engagement build opens the
existing file (active doc title == target path), causing ``save_file``'s SaveAs branch
to run ``CloseDoc(PATH)`` and ``os.remove(PATH)`` on the document being saved.

This repro tests in-place saving via ``ModelDoc2.Save3(swSaveAsOptions_Silent, &err, &warn)``
with proper pywin32 ``VT_BYREF`` VARIANTs for the two ``[out]`` parameters (the
adapter's no-path branch passes ``None, None``, which fails the COM call and falls
through to the blocking ``Save()``).

Runs on a copy so ``dt-drive-train.SLDASM`` stays untouched, trying candidate save
calls in order and logging mtime, ``GetSaveFlag``, and error/warning codes::

    uv run python cad\scripts\diagnostics\repro_inplace_save.py

LATE-BOUND PROBE: this script drives SolidWorks through ``GetObject``/``Dispatch``
(or raw ``adapter.currentModel``) instead of the makepy wrapper, so ``[out]`` params
land in the passed-in ``VT_BYREF`` VARIANTs. The build path uses ``_com._early_bound``,
where ``[out]`` values return in the tuple; mixing the two conventions yields empty
results without raising. See memory/sw-assembly-mate-diagnostics-api.md.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any

# Add cad/scripts to sys.path so sibling CAD helpers resolve from diagnostics/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pythoncom  # noqa: E402
from win32com.client import VARIANT  # noqa: E402

if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check, log  # noqa: E402
from _com import _flag, _read_member  # noqa: E402
from _paths import OUT_SLDASM  # noqa: E402
from _session import run_build  # noqa: E402

SILENT = 1           # swSaveAsOptions_Silent
# swSaveAsOptions_SaveReferenced is 4 (8 is AvoidRebuildOnSave in swSaveAsOptions_e).
SAVE_REFERENCED = 4
SRC = OUT_SLDASM / "dt-drive-train.SLDASM"
COPY = OUT_SLDASM / "_repro_inplace.SLDASM"


def _byref_i4() -> VARIANT:
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)


def _save_flag(model: Any) -> bool:
    return bool(model.GetSaveFlag())


def _dirty_refs(model: Any) -> list[str]:
    comps = model.GetComponents(False) or []
    out = []
    for c in comps:
        _flag(c, "IComponent2")
        md = _read_member(c, "GetModelDoc2")
        if md is not None and bool(_read_member(md, "GetSaveFlag")):
            out.append(str(_read_member(md, "GetPathName")))
    return out


def _try_save3(model: Any, options: int, label: str, path: str) -> bool:
    before = os.path.getmtime(path)
    err, warn = _byref_i4(), _byref_i4()
    try:
        ret = model.Save3(options, err, warn)
    except Exception as exc:  # noqa: BLE001
        log(f"  {label}: Save3 raised {type(exc).__name__}: {exc}")
        return False
    after = os.path.getmtime(path)
    changed = after > before
    log(f"  {label}: ret={ret} err={err.value} warn={warn.value} "
        f"mtime={'CHANGED' if changed else 'unchanged'} "
        f"GetSaveFlag={_save_flag(model)}")
    return changed


def build(adapter: Any) -> dict[str, str]:
    if not SRC.exists():
        raise RuntimeError(f"{SRC} missing -- build the drive-train first")
    shutil.copy2(SRC, COPY)
    log(f"copied {SRC.name} -> {COPY.name} (real file stays untouched)")

    try:
        path = str(COPY)
        check("open copy", adapter.open_model(path))
        model = adapter.currentModel
        log(f"opened copy: GetSaveFlag={_save_flag(model)} (expect False=clean)")
        log(f"dirty referenced docs at open: {_dirty_refs(model)}")

        # Dirty only the assembly (matching the engagement build) by adding a derived
        # config with no part-doc changes.
        from solidworks_mcp.adapters.base import CreateConfigurationParameters
        check("create _repro_cfg", adapter.create_configuration(
            CreateConfigurationParameters(
                name="_repro_cfg", parent="Default",
                comment="repro dirtier", description="repro")))
        log(f"after add config: GetSaveFlag={_save_flag(model)} (expect True=dirty)")
        log(f"dirty referenced docs after config: {_dirty_refs(model)}")

        # In-place Save3(Silent) with byref out params (no path, CloseDoc, or os.remove).
        ok = _try_save3(model, SILENT, "Save3(Silent)", path)
        if not ok:
            # If Silent alone did not write, try Silent|SaveReferenced.
            ok = _try_save3(model, SILENT | SAVE_REFERENCED,
                            "Save3(Silent|SaveReferenced)", path)

        # Confirm persistence: reopen and check the config survived.
        if ok:
            adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
            check("reopen copy", adapter.open_model(path))
            cfgs = check("list configs", adapter.list_configurations())
            persisted = "_repro_cfg" in cfgs
            log(f"reopened: configs={cfgs} -- _repro_cfg persisted={persisted}")
            return {"silent_save_works": str(ok), "persisted": str(persisted)}
        return {"silent_save_works": str(ok), "persisted": "n/a"}
    finally:
        adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
        for p in (COPY,):
            try:
                if p.exists():
                    p.unlink()
                    log(f"cleaned up {p.name}")
            except OSError as exc:
                log(f"could not remove {p.name}: {exc}")


if __name__ == "__main__":
    sys.exit(run_build(build))

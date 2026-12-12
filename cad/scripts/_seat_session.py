"""Seat session document discard, working-directory parking, and teardown.

Recipe-inert (listed in ``_buildgraph.RECIPE_INERT_MODULES``, enforced by
``check:inert`` in ``test_recipe_inert.py`` and ``check:partiso`` in
``test_part_isolation.py``): edits here do not re-key any part, assembly, or
drawing because nothing here can alter a saved artefact. Tracked code reaches
this module only through pinned call sites, and the only COM mutators allowed
are ``CloseDoc`` / ``CloseAllDocuments`` (clearing stale or post-save docs) and
``SetCurrentWorkingDirectory`` (parking the seat outside disposable workspaces).
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import _com
import _paths
import _telemetry


def _normal_path(path: str | Path) -> Path:
    """``path`` comparable to another Windows path (case-folded, links resolved)."""

    return Path(os.path.normcase(os.path.realpath(path)))


def _seat_park_directory() -> Path:
    """Return an existing directory outside this checkout and ``FARM_WORK_ROOT``.

    ``tempfile.gettempdir()`` falls back to the process cwd when temp env vars
    are unusable, which under the farm worker is the workspace being torn down.
    Every candidate is checked against both the current checkout and sibling
    checkouts under ``FARM_WORK_ROOT``, falling back to the drive root.
    """

    checkout = _normal_path(_paths.CAD_ROOT.parent)
    disposable = [checkout]
    work_root = os.environ.get("FARM_WORK_ROOT")
    if work_root:
        disposable.append(_normal_path(work_root))
    windows = os.environ.get("SystemRoot") or os.environ.get("windir")
    candidates = [Path(tempfile.gettempdir())]
    if windows:
        candidates.append(Path(windows) / "Temp")
    candidates.append(Path(_normal_path(_paths.CAD_ROOT).anchor))
    for candidate in candidates:
        if not candidate.is_dir():
            continue
        resolved = _normal_path(candidate)
        if any(root == resolved or root in resolved.parents for root in disposable):
            continue
        return candidate
    raise RuntimeError(
        f"no seat working directory outside {disposable}: tried {candidates}"
    )


def release_seat_working_directory(sw: Any) -> str | None:
    """Park the seat's cwd outside disposable workspaces and return it.

    SolidWorks tracks the directory of opened/saved documents as its process
    cwd; closing documents does not release that lock, causing Windows
    ``WinError 32`` during farm workspace cleanup (observed 2026-09-18 on
    swmaker000006). Runs unconditionally at teardown so a seat left in a
    sibling checkout from an earlier crashed leaf is also released.

    Accepts raw ``ISldWorks`` (``adapter.swApp`` or ``package_native`` comtypes
    pointer). Returns the new directory, ``None`` if already parked, or raises
    if the seat refuses to move.
    """

    target = _seat_park_directory()
    before = sw.GetCurrentWorkingDirectory()
    if type(before) is not str or not before:
        raise RuntimeError(f"seat working directory unreadable: {before!r}")
    if _normal_path(before) == _normal_path(target):
        return None
    if sw.SetCurrentWorkingDirectory(str(target)) is not True:
        raise RuntimeError(f"seat refused working directory {target}")
    # Verify via readback. Reject empty strings before normalizing because
    # os.path.realpath("") resolves to our own process cwd.
    after = sw.GetCurrentWorkingDirectory()
    if type(after) is not str or not after:
        raise RuntimeError(f"seat working directory unreadable after move: {after!r}")
    if _normal_path(after) != _normal_path(target):
        raise RuntimeError(f"seat working directory did not move: {after!r}")
    return after


def _resident_output_documents(adapter: Any) -> list[str]:
    """Paths of resident documents (visible or hidden) under ``cad/out``.

    Hidden residents still hold Windows share locks on their files; Toolbox
    library parts live outside ``cad/out`` and are excluded.
    """
    out_root = (_paths.CAD_ROOT / "out").resolve()
    paths: list[str] = []
    doc = adapter.swApp.GetFirstDocument()
    while doc is not None:
        doc = _com._early_bound(doc, "IModelDoc2")
        path = str(doc.GetPathName() or "")
        if path and Path(path).resolve().is_relative_to(out_root):
            paths.append(path)
        doc = doc.GetNext()
    return paths


def discard_open_documents(adapter: Any) -> None:
    """Close all open documents without triggering a Save Modified Documents prompt.

    ``CloseAllDocuments(True)`` still pops the save modal for dirty referenced
    children in 3DX R2026x, hanging headless runs. Mirrors
    ``package_native._discard_open_documents``: closes active docs by title via
    ``CloseDoc`` first (refusing empty titles, which no-op on assemblies), then
    calls ``CloseAllDocuments(True)`` as a backstop.

    Each ``CloseDoc(<title>)`` and the ``CloseAllDocuments(True)`` backstop run
    inside their own child span under ``seat.discard`` so the watchdog's
    ``last_op`` pinpoints any wedged close (#886).
    """
    for _ in range(500):
        doc = adapter._attempt(
            lambda: _com._read_member(adapter.swApp, "IActiveDoc2"), default=None
        )
        if doc is None:
            break
        title = str(_com._read_member(doc, "GetTitle") or "")
        if not title:
            raise RuntimeError(
                "active document has an empty title -- refusing CloseDoc(''), which "
                "silently no-ops on assemblies and would leave the document resident"
            )
        _telemetry.info(f"closing document {title}", document=title)
        with _telemetry.span(f"seat.discard.close {title}", document=title):
            adapter._attempt(lambda t=title: adapter.swApp.CloseDoc(t), default=None)
    with _telemetry.span("seat.discard.close_all"):
        adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)


def teardown_seat(adapter: Any) -> None:
    """Close ``cad/out`` documents, park the seat's cwd, and disconnect.

    SolidWorks keeps touched documents resident with file share locks after a
    COM session ends, which causes the next task's pre-COM cache restore to fail
    with ``PermissionError`` (observed 2026-09-17 on worker 4). Every step is
    warn-only since failures affect the next task, not this one.
    """
    try:
        discard_open_documents(adapter)
        holding = _resident_output_documents(adapter)
        if holding:
            _telemetry.warn(
                f"{len(holding)} cad/out document(s) still resident "
                f"after teardown close: {holding}"
            )
        else:
            _telemetry.success("all documents closed (seat left clean)")
    except Exception as exc:  # noqa: BLE001
        _telemetry.warn(f"teardown close failed: {exc}")
    # Also move the seat cwd out of cad/out so farm workspace cleanup does not
    # fail with WinError 32; log under seat_working_directory to pair with connect.
    try:
        left = release_seat_working_directory(adapter.swApp)
        if left is not None:
            _telemetry.success(
                f"seat working directory moved to {left}",
                seat_working_directory=left,
            )
    except Exception as exc:  # noqa: BLE001
        _telemetry.warn(f"seat working directory re-point failed: {exc}")
    try:
        adapter.disconnect()
        _telemetry.success("disconnected")
    except Exception as exc:  # noqa: BLE001
        _telemetry.warn(f"disconnect failed: {exc}")

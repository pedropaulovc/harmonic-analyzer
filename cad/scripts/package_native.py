r"""Pack-and-Go and release-stamp the native SolidWorks release tree.

Usage::

    uv run python cad\scripts\package_native.py [--stage all|pack|stamp|assemble]
        [--tree solidworks|slddrw] [--pack-dir <dir>] [--out <dir>]

Runs the release's only COM work so ``cut_release.py`` can publish off-seat.
Every ordinary build writes the constant ``Revision`` ``DEV`` and drawing
``BUILD_ID`` ``DEV`` (or ``DEV-dirty``) so a ``cad/config/release.yaml`` bump
re-keys no part, assembly, drawing, feature-STEP, or neutral export leaf.  Only
the stamping stage here reads ``release.yaml``:

- ``--stage pack`` (``package:pack``, COM, no ``release.yaml`` dep): Pack-and-Go
  of the top assembly and every registered drawing into ``<pack-dir>/``
  (``solidworks/``, ``slddrw/``, ``pack-manifest.json``).
- ``--stage stamp --tree <tree>`` (``package:stamp:solidworks`` /
  ``package:stamp:slddrw``, COM, keyed on ``pack-manifest.json`` and
  ``release.yaml``): copies that tree into ``<out>/<tree>/``, stamps drawings
  FIRST (with ``TOP_ASSEMBLY``'s drawing last) by setting ``Revision = vNN``
  in memory on each drawing's resident tree models + ``BUILD_ID = vNN`` on the
  drawing + cropped shaded-view refresh (``slddrw`` only) + ``EditRebuild3`` +
  ``Save3`` without touching disk models (preventing SolidWorks' automatic
  on-open model-changed regen), then stamps ``Revision = vNN`` onto every
  packaged model on disk (parts then assemblies bottom-up), records per-file
  readback in ``<out>/stamp-<tree>.json``, and for ``slddrw`` re-exports every
  release PDF/PNG and proves each print matches its build PDF outside masked
  BUILD/REV values (``_drawing_diff.compare_drawings``).
- ``--stage assemble`` (``package:release``, seat-free): validates both stamp
  manifests against ``pack-manifest.json`` and ``release.yaml`` and writes
  ``<out>/native-package.json`` (schema 2).
- ``--stage all`` (default): runs Pack-and-Go, both tree stamps, print
  verification, and sidecar assembly in one watchdog-armed COM session.

Every COM session runs under the same watchdog ``_session.run_build`` arms
(``_watchdog``): this entry attaches through comtypes rather than ``run_build``,
so it starts and stops the watchdog itself.  Every COM step is a span named for
its document (``package.open <file>``, ``package.save <file>``, ...), so an
idle abort's ``last_op`` names the document the seat wedged on.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import re
import shutil
import sys
import time
import traceback
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import _config
import _seat_forensics
import _seat_session
import _telemetry
import _watchdog
from _check import log
from _drawing_registry import DRAWINGS
from _drawing_types import DRAWING_TEMPLATES, DrawingLayout
from _paths import CAD_ROOT, OUT_SLDASM
from _source_identity import BUILD_REVISION

REPO_ROOT = CAD_ROOT.parent
TOP_ASSEMBLY = "ha-harmonic-analyzer"
RELEASE_DIR = CAD_ROOT / "out" / "release"
# Default prepared-tree locations; each task owns disjoint outputs under RELEASE_DIR.
PACK_DIR = RELEASE_DIR / "pack"
NATIVE_DIR = RELEASE_DIR / "native"
FAILURES_DIR = CAD_ROOT / "out" / "reports" / "failures" / "package-stamp"
# Layout of the prepared tree. cut_release.py copies each directory into the
# bundle under its own bundle name (``slddrw/`` ships as ``drawings-with-models/``).
NATIVE_SUBDIR = "solidworks"
DRAWING_SUBDIR = "slddrw"
STAMP_TREES = (NATIVE_SUBDIR, DRAWING_SUBDIR)
# Release prints re-exported from the stamped portable drawings.
PDF_SUBDIR = "pdf"
PNG_SUBDIR = "png"
PACK_MANIFEST_NAME = "pack-manifest.json"
PACK_MANIFEST_SCHEMA = 1
STAMP_MANIFEST_SCHEMA = 1
SIDECAR_NAME = "native-package.json"
SIDECAR_SCHEMA = 2

DRAWING_OUTPUTS = {drawing.name: drawing.outputs for drawing in DRAWINGS}
# The model each drawing documents (its $PRPSHEET REV source), by filename.
DRAWING_SOURCES = {drawing.name: drawing.source.name for drawing in DRAWINGS}
# Every sheet orientation a drawing may use; release pages are matched to one.
DRAWING_LAYOUTS = {
    drawing.name: tuple(dict.fromkeys((drawing.layout, *drawing.additional_layouts)))
    for drawing in DRAWINGS
}

# Custom properties the release stamps. ``Revision`` is the model property the
# title block's REV cell links ($PRPSHEET); ``BUILD_ID`` is the drawing's own
# property behind its BUILD cell ($PRP).
REVISION_PROPERTY = "Revision"
BUILD_ID_PROPERTY = "BUILD_ID"

SW_DOC_PART = 1  # swDocumentTypes_e.swDocPART
SW_DOC_ASSEMBLY = 2  # swDocumentTypes_e.swDocASSEMBLY
SW_DOC_DRAWING = 3  # swDocumentTypes_e.swDocDRAWING
SW_OPEN_SILENT = 1  # swOpenDocOptions_e.swOpenDocOptions_Silent
SW_SAVE_SILENT = 1  # swSaveAsOptions_e.swSaveAsOptions_Silent

# swFileLoadWarning_e bits that mean a reference did not resolve as saved: a
# silent open still hands back the parent, which would then be packaged or
# stamped without it -- or, for a missing configuration, with SolidWorks' active
# one substituted, so a released view would depict the wrong configuration.
SW_OPEN_UNRESOLVED_REFERENCES = {
    0x40: "BasePartNotLoaded",
    0x400: "ViewMissingReferencedConfig",
    0x8000: "ComponentMissingReferencedConfig",
    0x100000: "MissingExternalReferences",
}
# Every other swFileLoadWarning_e bit an open may raise, named for the warn line.
SW_OPEN_WARNINGS = {
    0x1: "IdMismatch",
    0x2: "ReadOnly",
    0x4: "SharingViolation",
    0x20: "NeedsRegen",
    0x80: "AlreadyOpen",
    0x2000: "ModelOutOfDate",
    0x4000: "DimensionsReferencedIncorrectlyToModels",
    0x40000: "AutomaticRepair",
    0x80000: "CriticalDataRepair",
    **SW_OPEN_UNRESOLVED_REFERENCES,
}

SW_CUSTOM_TEXT = 30  # swCustomInfoType_e.swCustomInfoText
SW_PROP_REPLACE = 2  # swCustomPropertyAddOption_e.swCustomPropertyReplaceValue
_MODEL_DOC_TYPES = {".sldprt": SW_DOC_PART, ".sldasm": SW_DOC_ASSEMBLY}

# Seat-global preferences pinned around PDF re-export so stamped prints render
# identically to build prints (_drawing_common.py keeps the same constants).
_PREF_COLOR_NON_IMPORTED_ANNOTATION = 232
_PREF_COLOR_IMPORTED_DRIVEN_ANNOTATION = 113
_COLORREF_BLACK = 0
_PREF_PDF_SHADED_DRAFT_DPI = 534
PDF_SHADED_DRAFT_DPI = 300
_PDF_SHADED_DRAFT_DPI_BASELINE = 96

# The typelib module attach_solidworks generated; _as_model uses it to view a
# document enumerated as IDispatch through IModelDoc2.
_SW_MODULE: Any = None
_MAX_RESIDENTS = 10_000


def stamp_manifest_name(tree_name: str) -> str:
    return f"stamp-{tree_name}.json"


# --------------------------------------------------------------------------- #
# SolidWorks Pack-and-Go (COM via comtypes)
# --------------------------------------------------------------------------- #
def _close_active_documents(sw: Any) -> None:
    """Close every open document without triggering a save prompt.

    Closes each active doc by ``GetTitle()``: in 3DX R2026x, ``CloseDoc("")``
    no-ops on assemblies with loaded components, whereas ``CloseDoc(title)``
    discards dirty assemblies and hidden components without a save modal.
    Raises on an empty title or after 500 iterations so an occupied seat is
    never reported released or handed to ``CloseAllDocuments(True)``.
    """
    context: dict[str, Any] = {}
    api = "ISldWorks.IActiveDoc2"
    try:
        for iteration in range(1, 501):
            context = {"close_iteration": iteration}
            api = "ISldWorks.IActiveDoc2"
            _telemetry.info("package close: reading active document", api=api, **context)
            with _telemetry.span("package.close.active", **context):
                doc = sw.IActiveDoc2
            if doc is None:
                return
            api = "IModelDoc2.GetTitle"
            _telemetry.info("package close: reading document title", api=api, **context)
            with _telemetry.span("package.close.title", **context):
                title = doc.GetTitle()
            context["document_title"] = title or ""
            if not title:
                raise RuntimeError(
                    f"active document has an empty title ({title!r}) -- refusing "
                    f"CloseDoc(''), which silently no-ops on assemblies and would "
                    f"leave the document resident"
                )
            # Diagnostic reads must not turn an otherwise valid close into a
            # failure. Keep the title already obtained even if either read fails.
            for key, api, read in (
                ("document_path", "IModelDoc2.GetPathName", lambda: doc.GetPathName()),
                ("document_count", "ISldWorks.GetDocumentCount", lambda: sw.GetDocumentCount()),
            ):
                _telemetry.info("package close: reading document identity", api=api, **context)
                try:
                    with _telemetry.span("package.close.identity", api=api, **context):
                        context[key] = read()
                except Exception as error:
                    context[f"{key}_error"] = f"{type(error).__name__}: {error}"
            api = "ISldWorks.CloseDoc"
            _telemetry.info(f"package close: closing {title!r}", api=api, **context)
            with _telemetry.span("package.close.document", **context):
                sw.CloseDoc(title)
        api = "ISldWorks.IActiveDoc2"
        _telemetry.info("package close: checking iteration limit", api=api, **context)
        with _telemetry.span("package.close.limit", **context):
            if sw.IActiveDoc2 is not None:
                raise RuntimeError(
                    "documents are still open after 500 CloseDoc calls -- the seat is "
                    "not empty, so refusing to report it released; close SolidWorks' "
                    "documents by hand"
                )
    except Exception as error:
        # The server may have faulted inside CloseDoc. Do not attach another
        # adapter or make more COM reads to capture a possibly wedged server.
        _seat_forensics.capture_com_failure(
            None,
            "package-close-documents",
            str(error),
            api=api,
            exception=error,
            **context,
        )


def _discard_open_documents(sw: Any) -> None:
    """Close all open documents without a save prompt.

    In 3DX R2026x, ``CloseAllDocuments(True)`` pops a save modal when an open
    assembly has a dirty child (e.g. after ``verify.py --suite motion``), which
    hangs headless runs. Discards active docs first, then calls it as backstop.
    """
    _close_active_documents(sw)
    _telemetry.info("package close: closing remaining hidden documents")
    with _telemetry.span("package.close.all_documents"):
        sw.CloseAllDocuments(True)


def _release_seat(sw: Any) -> None:
    """Close all open documents and move SolidWorks' cwd out of the checkout.

    Called on every exit path so open documents do not share-lock ``cad/out``
    during the next task's out-of-seat cache restore, and a stale process cwd
    does not block farm source-root cleanup (cwd failure logs a warning only).
    """
    try:
        _discard_open_documents(sw)
        log("seat released: no document left open")
    finally:
        # Kept in finally so a failing close still moves SolidWorks' cwd out of
        # the source root while letting the close exception propagate.
        try:
            left = _seat_session.release_seat_working_directory(sw)
        except Exception as error:  # noqa: BLE001
            _telemetry.warn(f"seat working directory re-point failed: {error}")
        else:
            if left is not None:
                log(f"seat working directory moved to {left}")


def sldworks_type_library() -> str:
    """Path of the installed ``sldworks.tlb``, for ``comtypes.client.GetModule``.

    By path, not by a pinned registry version, so the stubs match whichever
    release is installed (see ``sw_install.server_type_library``).
    """
    from solidworks_mcp.adapters import sw_install

    tlb = sw_install.server_type_library()
    if tlb is None:
        raise RuntimeError(
            "no sldworks.tlb beside the registered SolidWorks COM server"
        )
    return str(tlb)


def attach_solidworks() -> tuple[Any, str]:
    """Attach to the running SolidWorks via comtypes; return (ISldWorks, revision).

    Uses comtypes instead of pywin32 because ``GetPackAndGo`` returns an
    ``[out, retval] IPackAndGo**`` parameter that win32com cannot marshal
    (pywin32 issues #1303/#622). Attaches via GetActiveObject to the user's
    3DEXPERIENCE Platform instance (Makers rejects COM-launched sldworks.exe).
    """
    import comtypes.client

    global _SW_MODULE
    mod = comtypes.client.GetModule(sldworks_type_library())
    _SW_MODULE = mod
    sw = comtypes.client.GetActiveObject(
        "SldWorks.Application", interface=mod.ISldWorks
    )
    revision = sw.RevisionNumber()
    log(f"attached to SolidWorks, revision {revision}")
    return sw, revision


def _save_pack_and_go(active: Any, zip_path: Path) -> tuple[Path, ...]:
    """Pack-and-Go the active document into ``zip_path``; return original sources."""
    ext = active.Extension
    pg = ext.GetPackAndGo()
    if pg is None:
        raise RuntimeError("GetPackAndGo returned None")

    # Bundle CAD only (no drawings/sim/toolbox), including suppressed components
    # so nothing is dropped from the archive.
    pg.IncludeDrawings = False
    pg.IncludeSimulationResults = False
    pg.IncludeToolboxComponents = False
    pg.IncludeSuppressed = True
    pg.FlattenToSingleFolder = True

    names_count = pg.GetDocumentNamesCount()
    document_names, got_names = pg.GetDocumentNames()
    if not got_names:
        raise RuntimeError("Pack-and-Go did not return original document names")
    documents = tuple(Path(str(name)).resolve() for name in document_names)
    if len(documents) != names_count:
        raise RuntimeError(
            "Pack-and-Go document-name count mismatch: "
            f"reported {names_count}, returned {len(documents)}"
        )
    log(f"pack-and-go: {names_count} referenced documents")

    if not pg.SetSaveToName2(True, str(zip_path)):
        raise RuntimeError(f"SetSaveToName2 rejected {zip_path}")

    statuses = ext.SavePackAndGo(pg)
    log(f"pack-and-go: SavePackAndGo statuses = {statuses}")

    # Run-don't-build: the only proof Pack-and-Go succeeded is the file on disk.
    if not zip_path.exists() or zip_path.stat().st_size == 0:
        raise RuntimeError(f"Pack-and-Go produced no zip at {zip_path}")

    return documents


def _pack_and_go_document(
    sw: Any, source: Path, doc_type: int, zip_path: Path
) -> tuple[Path, ...]:
    """Pack-and-Go ``source`` and all references into a flat zip.

    Pack-and-Go bundles a document with every file it references; SetSaveToName2
    with a ``.zip`` target writes a single archive, FlattenToSingleFolder drops
    the original folder tree so the zip opens cleanly anywhere.
    """
    # Discard any open docs silently first: a dirty referenced child (left by a
    # prior motion verify) would make CloseAllDocuments(True) prompt.
    with _telemetry.span(f"package.discard {source.name}", document=source.name):
        _discard_open_documents(sw)
    log("discarded any open documents (clean session)")
    active = _open_document(sw, source, doc_type)
    log(f"opened {source.name}")

    with _telemetry.span(
        f"package.pack_and_go {source.name}", document=source.name
    ) as sp:
        documents = _save_pack_and_go(active, zip_path)
        sp.set_attribute("documents", len(documents))
    return documents


# --------------------------------------------------------------------------- #
# Flat-archive merge (original-source identity decides every collision)
# --------------------------------------------------------------------------- #
def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree_sha256(directory: Path) -> dict[str, str]:
    return {
        path.name: _sha256(path)
        for path in sorted(directory.iterdir())
        if path.is_file()
    }


def _source_index(paths: tuple[Path, ...]) -> dict[str, Path]:
    """Index Pack-and-Go originals by their case-insensitive flat filename."""
    indexed: dict[str, Path] = {}
    for path in paths:
        key = path.name.casefold()
        previous = indexed.get(key)
        if previous is not None and previous != path:
            raise RuntimeError(
                "Pack-and-Go cannot flatten distinct source files with the same "
                f"name: {previous} and {path}"
            )
        indexed[key] = path
    return indexed


def _merge_pack_and_go_zip(
    archive: Path,
    original_sources: tuple[Path, ...],
    destinations: tuple[tuple[Path, dict[str, Path]], ...],
) -> tuple[str, ...]:
    """Merge one flat Pack-and-Go archive using original source identity.

    Pack-and-Go rewrites internal reference paths, so two archives made from the
    same source document can legitimately have different bytes.  A duplicate is
    accepted only when ``GetDocumentNames`` proves both copies came from the exact
    same original path; a same-filename collision from distinct originals remains
    a hard failure.
    """
    unpacked = archive.with_suffix("")
    if unpacked.exists():
        shutil.rmtree(unpacked)
    unpacked.mkdir(parents=True)
    archive_sources = _source_index(original_sources)
    members: list[str] = []
    try:
        shutil.unpack_archive(str(archive), str(unpacked), "zip")
        for source in unpacked.iterdir():
            if not source.is_file():
                raise RuntimeError(
                    f"Pack-and-Go archive is not flat: {source.relative_to(unpacked)}"
                )
            key = source.name.casefold()
            original = archive_sources.get(key)
            if original is None:
                raise RuntimeError(
                    "Pack-and-Go archive member has no original source identity: "
                    f"{source.name}"
                )
            for destination, known_sources in destinations:
                known = known_sources.get(key)
                if known is not None and known != original:
                    raise RuntimeError(
                        "Pack-and-Go filename collision comes from different "
                        f"sources: {known} and {original}"
                    )
                target = destination / source.name
                if not target.exists():
                    shutil.copy2(source, target)
                elif _sha256(source) != _sha256(target):
                    _telemetry.event(
                        "release.pack_collision_same_source",
                        filename=source.name,
                        original_source=str(original),
                        destination=str(destination),
                    )
                    log(
                        "pack-and-go: kept existing rewritten copy of "
                        f"{source.name}; original source identity matches"
                    )
                known_sources[key] = original
            members.append(source.name)
        missing = sorted(
            path.name
            for key, path in archive_sources.items()
            if key not in {name.casefold() for name in members}
        )
        if missing:
            raise RuntimeError(
                "Pack-and-Go archive omitted named source documents: "
                + ", ".join(missing)
            )
    finally:
        shutil.rmtree(unpacked, ignore_errors=True)
    return tuple(sorted(members))


# --------------------------------------------------------------------------- #
# Prepared native tree
# --------------------------------------------------------------------------- #
def _repo_relative(path: Path) -> str:
    """Return a repo-relative POSIX path for package manifests.

    Farm workers and the submitter use different checkout roots, so paths
    outside the repository fail instead of leaking a machine-local path.
    """
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError as exc:
        raise RuntimeError(
            f"cannot record a path outside the repository in {SIDECAR_NAME}: "
            f"{resolved}"
        ) from exc


def _file_count(directory: Path) -> int:
    return sum(1 for path in directory.iterdir() if path.is_file())


def prepare_pack_out(out: Path) -> None:
    """Wipe and recreate the Pack-and-Go output directory."""
    if out.exists():
        shutil.rmtree(out)
    for subdir in (NATIVE_SUBDIR, DRAWING_SUBDIR):
        (out / subdir).mkdir(parents=True)


def prepare_out(out: Path) -> None:
    """Wipe and recreate the full prepared-tree directory.

    Regenerate-don't-repair: a rerun that inherited a member from a previous
    Pack-and-Go would publish a document this run never produced.
    """
    if out.exists():
        shutil.rmtree(out)
    for subdir in (NATIVE_SUBDIR, DRAWING_SUBDIR, PDF_SUBDIR, PNG_SUBDIR):
        (out / subdir).mkdir(parents=True)


def package_top_assembly(sw: Any, out: Path) -> tuple[Path, ...]:
    """Pack-and-Go the top assembly and lay its flat member set down first.

    The top-assembly set takes precedence: later drawing Pack-and-Go runs merge
    into this directory without overwriting an existing model (Pack-and-Go
    rewrites reference paths, so bytes differ for the same original source).
    """
    top = OUT_SLDASM / f"{TOP_ASSEMBLY}.SLDASM"
    archive = RELEASE_DIR / f"_{TOP_ASSEMBLY}-packandgo.zip"
    archive.unlink(missing_ok=True)
    try:
        documents = _pack_and_go_document(sw, top, SW_DOC_ASSEMBLY, archive)
        log(f"pack-and-go: {archive.stat().st_size / 1e6:.1f} MB native archive")
        shutil.unpack_archive(str(archive), str(out / NATIVE_SUBDIR), "zip")
    finally:
        archive.unlink(missing_ok=True)
    return documents


def package_drawings(
    sw: Any,
    out: Path,
    native_sources: dict[str, Path],
) -> dict[str, dict[str, Any]]:
    """Pack each native drawing with its model references into the prepared tree.

    Two destinations per drawing: ``solidworks/`` (merged into the top-assembly
    set, never overwriting it) and ``slddrw/`` (the drawing plus the models it
    references, so the print opens standalone).
    """
    native_dir = out / NATIVE_SUBDIR
    drawing_dir = out / DRAWING_SUBDIR
    drawing_sources: dict[str, Path] = {}
    packaged: dict[str, dict[str, Any]] = {}
    for drawing_name, outputs in DRAWING_OUTPUTS.items():
        source = outputs["slddrw"]
        archive = RELEASE_DIR / f"_{drawing_name}-drawing-packandgo.zip"
        archive.unlink(missing_ok=True)
        with _telemetry.span("package.drawing", drawing=drawing_name) as sp:
            try:
                original_sources = _pack_and_go_document(
                    sw, source, SW_DOC_DRAWING, archive
                )
                members = _merge_pack_and_go_zip(
                    archive,
                    original_sources,
                    (
                        (native_dir, native_sources),
                        (drawing_dir, drawing_sources),
                    ),
                )
            finally:
                archive.unlink(missing_ok=True)

            native_drawing = native_dir / source.name
            if not native_drawing.is_file() or native_drawing.stat().st_size == 0:
                raise RuntimeError(
                    f"drawing Pack-and-Go omitted its source document: {source.name}"
                )
            sp.set_attribute("members", len(members))
            packaged[drawing_name] = {
                "source": _repo_relative(source),
                "native_slddrw": _repo_relative(native_drawing),
                "portable_slddrw": _repo_relative(drawing_dir / source.name),
                "sources": sorted(_repo_relative(path) for path in original_sources),
            }
    return packaged


# --------------------------------------------------------------------------- #
# Release stamping (the ONLY place the real vNN enters a document)
# --------------------------------------------------------------------------- #
def _as_model(document: Any) -> Any:
    """View an enumerated document through IModelDoc2.

    ``GetFirstDocument`` / ``GetNext`` return IDispatch pointers that comtypes
    may wrap as the coclass' default interface (IPartDoc/IAssemblyDoc/
    IDrawingDoc), none of which carries ``GetPathName``; ``IActiveDoc2`` is
    already IModelDoc2.
    """
    query = getattr(document, "QueryInterface", None)
    if query is None or _SW_MODULE is None:
        return document
    return query(_SW_MODULE.IModelDoc2)


def _as_drawing(document: Any) -> Any:
    """View an IModelDoc2 drawing through IDrawingDoc."""
    query = getattr(document, "QueryInterface", None)
    if query is None or _SW_MODULE is None:
        return document
    return query(_SW_MODULE.IDrawingDoc)


def _iter_drawing_views(document: Any) -> Iterator[tuple[str, Any]]:
    """Yield ``(sheet_name, IView)`` for every drawing view across every sheet.

    Walks ``IDrawingDoc.IGetFirstView`` / ``IView.IGetNextView`` (skipping the
    sheet view itself), never ``ISheet.GetViews()`` (SAFEARRAY of IDispatch
    crashes comtypes with ``KeyError: 9``). Restores sheet 0 after walking
    multi-sheet drawings.
    """
    ddoc = _as_drawing(document)
    raw_names = ddoc.GetSheetNames() or ()
    sheet_names = tuple(str(name) for name in raw_names)
    if not sheet_names:
        return
    multi_sheet = len(sheet_names) > 1
    unwinding = True
    try:
        for sheet_name in sheet_names:
            if multi_sheet and not ddoc.ActivateSheet(sheet_name):
                raise RuntimeError(f"ActivateSheet failed on {sheet_name!r}")
            sheet_view = ddoc.IGetFirstView()
            if not sheet_view:
                continue
            view = sheet_view.IGetNextView()
            for _ in range(_MAX_RESIDENTS):
                if not view:
                    break
                yield sheet_name, view
                view = view.IGetNextView()
            else:
                raise RuntimeError(
                    f"more than {_MAX_RESIDENTS} views on sheet {sheet_name!r} -- "
                    "IGetNextView never ended"
                )
        unwinding = False
    finally:
        if multi_sheet:
            try:
                restored = bool(ddoc.ActivateSheet(sheet_names[0]))
            except Exception as exc:  # noqa: BLE001
                if not unwinding:
                    raise
                _telemetry.warn(
                    f"failed to restore first sheet {sheet_names[0]!r} while unwinding: {exc!r}",
                    sheet=sheet_names[0],
                    error=repr(exc),
                )
            else:
                if not restored:
                    message = f"failed to restore first sheet {sheet_names[0]!r}"
                    if unwinding:
                        _telemetry.warn(message, sheet=sheet_names[0])
                    else:
                        raise RuntimeError(message)


_SW_DISPLAY_HLR = 2  # swDisplayMode_e.swHIDDEN (Hidden Lines Removed)
_SW_DISPLAY_SHADED = 3  # swDisplayMode_e.swSHADED
_SW_DISPLAY_SHADED_EDGES = 7  # swDisplayMode_e.swSHADED_EDGES


def _flush_drawing_views(document: Any, label: str) -> int:
    """Refresh cropped shaded-with-edges views before PDF export.

    Cropped Shaded-With-Edges views reopened from disk can export to PDF
    without black edges even when ``GetDisplayMode2()`` reads ``swSHADED`` and
    ``GetDisplayEdgesInShadedMode()`` reads ``True``.  Cycling only cropped
    shaded-with-edges views through HLR -> precision Shaded-With-Edges and
    calling ``UpdateViewDisplayGeometry()`` on those cycled views only forces
    SolidWorks to regenerate the edges without disturbing uncropped shaded
    views (whose cosmetic threads can drop to draft quality on
    ``SetDisplayMode4``, see ``draw_pd_feed_rack.py``) and without flushing
    giant uncropped HLR assembly views (which bloated SolidWorks RAM to 18 GB
    on ``ha-harmonic-analyzer-assembly.SLDDRW``).
    """
    count = 0
    cycled = 0
    with _telemetry.span(f"package.flush_views {label}", document=label) as sp:
        for sheet_name, view in _iter_drawing_views(document):
            mode = int(view.GetDisplayMode2())
            edges = bool(view.GetDisplayEdgesInShadedMode())
            if (
                mode in (_SW_DISPLAY_SHADED, _SW_DISPLAY_SHADED_EDGES)
                and edges
                and bool(view.IsCropped())
            ):
                vname = str(view.GetName2() or "")
                cthread_before = bool(view.GetCThreadQuality())
                view.SetDisplayMode4(False, _SW_DISPLAY_HLR, False, False, True)
                mode_hlr = int(view.GetDisplayMode2())
                if mode_hlr != _SW_DISPLAY_HLR:
                    raise RuntimeError(
                        f"{label} {sheet_name} {vname!r}: HLR transition before "
                        f"Shaded-With-Edges refresh did not take (mode={mode_hlr})"
                    )
                view.SetDisplayMode4(False, _SW_DISPLAY_SHADED, False, True, True)
                mode_after = int(view.GetDisplayMode2())
                edges_after = bool(view.GetDisplayEdgesInShadedMode())
                cthread_after = bool(view.GetCThreadQuality())
                if (
                    mode_after not in (_SW_DISPLAY_SHADED, _SW_DISPLAY_SHADED_EDGES)
                    or not edges_after
                ):
                    raise RuntimeError(
                        f"{label} {sheet_name} {vname!r}: Shaded-With-Edges refresh "
                        f"did not persist (mode={mode_after}, edges={edges_after})"
                    )
                if cthread_before and not cthread_after:
                    raise RuntimeError(
                        f"{label} {sheet_name} {vname!r}: Shaded-With-Edges refresh "
                        "dropped cosmetic thread quality to draft"
                    )
                view.UpdateViewDisplayGeometry()
                cycled += 1
            count += 1
        sp.set_attribute("views", count)
        sp.set_attribute("cycled_shaded_views", cycled)
    return cycled


_DIM_TEXT_PARTS: tuple[tuple[str, int], ...] = (
    ("prefix", 1),  # swDimensionTextPrefix
    ("suffix", 2),  # swDimensionTextSuffix
    ("above", 3),  # swDimensionTextCalloutAbove
    ("below", 4),  # swDimensionTextCalloutBelow
)


def _probe_drawing_state(document: Any) -> dict[str, Any]:
    """Snapshot drawing view display modes and display-dimension text overrides.

    Diagnostic-only: failures are recorded under ``error`` rather than failing a
    valid stamp. Captures ``IDisplayDimension.GetText(1..4)``, ``ShowParenthesis``,
    and each view's ``GetDisplayMode2()`` / ``GetDisplayEdgesInShadedMode()`` so
    any change across ``OpenDoc6`` vs ``EditRebuild3`` is immediately attributable.
    """
    views: list[dict[str, Any]] = []
    decorated: list[dict[str, Any]] = []
    dimension_count = 0
    try:
        for sheet_name, view in _iter_drawing_views(document):
            vname = str(view.GetName2() or "")
            orientation = str(view.GetOrientationName() or "")
            display_mode = int(view.GetDisplayMode2())
            shaded_edges = bool(view.GetDisplayEdgesInShadedMode())
            faceted = bool(view.GetFacettedHlrDisplay())
            cthread_hq = bool(view.GetCThreadQuality())
            views.append(
                {
                    "sheet": sheet_name,
                    "view": vname,
                    "orientation": orientation,
                    "display_mode": display_mode,
                    "shaded_edges": shaded_edges,
                    "faceted": faceted,
                    "cthread_hq": cthread_hq,
                }
            )
            ddim = view.GetFirstDisplayDimension5()
            for _ in range(_MAX_RESIDENTS):
                if not ddim:
                    break
                dimension_count += 1
                dim = ddim.GetDimension2(0)
                dim_name = str(dim.FullName or "") if dim else ""
                text = {
                    part: str(ddim.GetText(code) or "")
                    for part, code in _DIM_TEXT_PARTS
                }
                show_paren = bool(ddim.ShowParenthesis)
                if any(text.values()) or show_paren:
                    decorated.append(
                        {
                            "sheet": sheet_name,
                            "view": vname,
                            "name": dim_name,
                            "text": {k: v for k, v in text.items() if v},
                            "show_parenthesis": show_paren,
                        }
                    )
                ddim = ddim.GetNext5()
            else:
                raise RuntimeError(
                    f"more than {_MAX_RESIDENTS} dimensions on view {vname!r} -- "
                    "GetNext5 never ended"
                )
    except Exception as exc:  # noqa: BLE001
        return {
            "views": views,
            "dimension_count": dimension_count,
            "decorated_dimensions": decorated,
            "error": repr(exc),
        }
    return {
        "views": views,
        "dimension_count": dimension_count,
        "decorated_dimensions": decorated,
    }


def _probe_summary(probe: dict[str, Any] | None) -> str:
    """Compact one-line summary of a ``_probe_drawing_state`` snapshot."""
    if not probe:
        return "none"
    shaded = [
        f"{v['view']}(mode={v['display_mode']},edges={v['shaded_edges']})"
        for v in probe.get("views", ())
        if v.get("display_mode") in {3, 7}
        or "iso" in str(v.get("orientation", "")).lower()
    ]
    err = f",err={probe['error']}" if "error" in probe else ""
    return (
        f"dims={probe.get('dimension_count', 0)}"
        f"(decorated={len(probe.get('decorated_dimensions', ()))})"
        f",shaded={shaded!r}{err}"
    )


def resident_documents(sw: Any) -> list[tuple[Path, Any]]:
    """Every document resident in the session (visible or hidden), with its path.

    Walks ``GetFirstDocument`` / ``GetNext``, never ``GetDocuments``: that
    returns a SAFEARRAY of IDispatch (``VT_ARRAY | VT_DISPATCH``), which
    comtypes cannot unpack (``KeyError: 9``).  A single IDispatch return
    marshals fine.  The walk ends on ``None`` or a NULL comtypes pointer, which
    is falsy.
    """
    residents: list[tuple[Path, Any]] = []
    raw = sw.GetFirstDocument()
    for _ in range(_MAX_RESIDENTS):
        if not raw:
            return residents
        document = _as_model(raw)
        name = str(document.GetPathName() or "")
        if name:
            residents.append((Path(name).resolve(), document))
        raw = document.GetNext()
    raise RuntimeError(
        f"more than {_MAX_RESIDENTS} resident documents -- GetNext never ended"
    )


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def assert_contained(sw: Any, tree: Path, tree_names: set[str]) -> set[str]:
    """Fail unless every packaged model SolidWorks resolved is ``tree``'s own copy.

    Opening a Pack-and-Go copy can resolve a reference through SolidWorks'
    external-reference search rules to a document OUTSIDE the tree -- the
    ``cad/out`` original it was packed from, or a sibling source root on a farm
    worker.  A stamp written through such a reference lands on the wrong file
    and the packaged copy ships unstamped, so any resident whose filename is a
    member of this tree (or that lives under any ``cad/out``) must be the tree
    copy itself.  Residents that are neither -- library documents such as a Hole
    Wizard fastener SolidWorks keeps loaded from its own install -- are allowed
    and returned so the sidecar records them.
    """
    tree = tree.resolve()
    foreign: list[str] = []
    external: set[str] = set()
    for path, _document in resident_documents(sw):
        if _inside(path, tree):
            continue
        parts = [part.casefold() for part in path.parts]
        from_build_tree = any(
            first == "cad" and second == "out"
            for first, second in zip(parts, parts[1:])
        )
        if path.name.casefold() in tree_names or from_build_tree:
            foreign.append(str(path))
            continue
        external.add(path.name)
    if foreign:
        raise RuntimeError(
            f"packaged documents in {tree} resolved {len(foreign)} reference(s) "
            f"outside the package -- a stamp would miss the shipped copy: "
            + ", ".join(sorted(foreign))
        )
    return external


def open_silently(sw: Any, path: Path, doc_type: int) -> None:
    """``OpenDoc6`` without dialogs; fail on a load error or an unresolved reference.

    comtypes returns the [in, out] Errors and Warnings ahead of the document, in
    declaration order (pinned against the typelib in ``test_release_stamp.py``).
    A silent open reports a component that did not load, or a configuration it
    had to substitute, only there: the parent still opens, and the resident walk
    cannot see a document that never loaded.
    Other warnings are logged, not fatal: the warn line names the document, the
    warning bits and every reference resident with it, since ``OpenDoc6`` does
    not say which reference an ``IdMismatch`` came from.
    """
    # Named for the document: the watchdog's idle abort reports the last span
    # boundary, so a wedged open names the file it wedged on.
    with _telemetry.span(
        f"package.open {path.name}", document=path.name, doc_type=doc_type
    ):
        errors, warnings, _document = sw.OpenDoc6(
            str(path), doc_type, SW_OPEN_SILENT, "", 0, 0
        )
    if errors:
        raise RuntimeError(f"OpenDoc6 {path.name}: swFileLoadError_e {errors:#x}")
    unresolved = [
        name for bit, name in SW_OPEN_UNRESOLVED_REFERENCES.items() if warnings & bit
    ]
    if unresolved:
        raise RuntimeError(
            f"OpenDoc6 {path.name}: references did not resolve ({', '.join(unresolved)}, "
            f"swFileLoadWarning_e {warnings:#x})"
        )
    if not warnings:
        return
    named = [name for bit, name in SW_OPEN_WARNINGS.items() if warnings & bit]
    references = sorted(
        resident.name
        for resident, _doc in resident_documents(sw)
        if resident != path.resolve()
    )
    _telemetry.warn(
        f"OpenDoc6 {path.name}: swFileLoadWarning_e {warnings:#x} "
        f"({', '.join(named) or 'unnamed'}); resident references: "
        f"{', '.join(references) or 'none'}",
        document=path.name,
        load_warnings=warnings,
        load_warning_names=named,
        references=references,
    )


def _open_document(sw: Any, path: Path, doc_type: int) -> Any:
    """Open ``path`` silently and return it as the active IModelDoc2."""
    open_silently(sw, path, doc_type)
    active = sw.IActiveDoc2
    if active is None:
        raise RuntimeError(f"SolidWorks did not open {path}")
    active_path = Path(str(active.GetPathName())).resolve()
    if active_path != path.resolve():
        raise RuntimeError(f"active document {active_path} != opened {path.resolve()}")
    return active


def set_document_property(document: Any, name: str, value: str) -> str:
    """Write one file-level text property and prove it by reading it back."""
    manager = document.Extension.CustomPropertyManager("")
    if manager is None:
        raise RuntimeError("CustomPropertyManager unavailable")
    manager.Add3(name, SW_CUSTOM_TEXT, value, SW_PROP_REPLACE)
    back = str(document.GetCustomInfoValue("", name) or "")
    if back != value:
        raise RuntimeError(
            f"custom property {name} reads {back!r} after writing {value!r}"
        )
    return back


def _file_state(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size


def save_document(document: Any, path: Path) -> None:
    """``Save3`` in place: it must report success AND rewrite the file on disk.

    comtypes returns the [in, out] Errors and Warnings ahead of the result, in
    declaration order (pinned against the typelib in ``test_release_stamp.py``).
    A save that touched the file and then failed must not pass as stamped CAD,
    and a reported success that left the file as it was is no proof either.
    """
    before = _file_state(path)
    with _telemetry.span(f"package.save {path.name}", document=path.name):
        errors, warnings, saved = document.Save3(SW_SAVE_SILENT)
    if errors or not saved:
        raise RuntimeError(
            f"Save3 failed on {path.name}: swFileSaveError_e {errors:#x}, "
            f"swFileSaveWarning_e {warnings:#x}, result {saved!r}"
        )
    if _file_state(path) == before:
        raise RuntimeError(f"Save3 did not rewrite {path.name}")


def _pin_annotation_ink(sw: Any) -> None:
    """Pin driven / non-imported annotation ink to black, matching drawing builds."""
    for pref in (
        _PREF_COLOR_NON_IMPORTED_ANNOTATION,
        _PREF_COLOR_IMPORTED_DRIVEN_ANNOTATION,
    ):
        if int(sw.GetUserPreferenceIntegerValue(pref)) == _COLORREF_BLACK:
            continue
        if not sw.SetUserPreferenceIntegerValue(pref, _COLORREF_BLACK):
            raise RuntimeError(f"failed to set annotation colour pref {pref}")
        if int(sw.GetUserPreferenceIntegerValue(pref)) != _COLORREF_BLACK:
            raise RuntimeError(f"annotation colour pref {pref} did not persist")


@contextlib.contextmanager
def _pdf_shaded_raster_dpi(sw: Any, span: Any) -> Iterator[None]:
    """Raise seat-global PDF shaded/draft DPI to 300 during export, then restore 96."""
    pref = _PREF_PDF_SHADED_DRAFT_DPI
    before = int(sw.GetUserPreferenceIntegerValue(pref))
    span.set_attribute("pdf.shaded_draft_dpi.before", before)
    span.set_attribute("pdf.shaded_draft_dpi.baseline", _PDF_SHADED_DRAFT_DPI_BASELINE)
    exporting = True
    try:
        sw.SetUserPreferenceIntegerValue(pref, PDF_SHADED_DRAFT_DPI)
        applied = int(sw.GetUserPreferenceIntegerValue(pref))
        span.set_attribute("pdf.shaded_draft_dpi.applied", applied)
        if applied != PDF_SHADED_DRAFT_DPI:
            raise RuntimeError(
                f"PDF shaded/draft DPI did not persist: wanted "
                f"{PDF_SHADED_DRAFT_DPI}, seat reports {applied}"
            )
        yield
        exporting = False
    finally:
        try:
            sw.SetUserPreferenceIntegerValue(pref, _PDF_SHADED_DRAFT_DPI_BASELINE)
            restored = int(sw.GetUserPreferenceIntegerValue(pref))
        except Exception as exc:  # noqa: BLE001
            if not exporting:
                raise
            _telemetry.warn(
                f"[seat] PDF shaded/draft DPI restore failed during a failed export: {exc!r}",
                error=repr(exc),
            )
        else:
            span.set_attribute("pdf.shaded_draft_dpi.restored", restored)
            refused = (
                f"PDF shaded/draft DPI restore refused: wanted "
                f"{_PDF_SHADED_DRAFT_DPI_BASELINE}, seat reports {restored}"
            )
            if restored != _PDF_SHADED_DRAFT_DPI_BASELINE:
                if exporting:
                    _telemetry.warn(f"[seat] {refused}", restored=restored)
                else:
                    raise RuntimeError(refused)


def export_pdf(sw: Any, document: Any, pdf: Path) -> None:
    """Export ``document`` to ``pdf`` via ``IModelDocExtension.SaveAs3``."""
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.unlink(missing_ok=True)
    _pin_annotation_ink(sw)
    document.ClearSelection2(True)
    with _telemetry.span(f"package.export_pdf {pdf.name}", document=pdf.name) as sp:
        with _pdf_shaded_raster_dpi(sw, sp):
            result = document.Extension.SaveAs3(
                str(pdf), 0, SW_SAVE_SILENT, None, None, 0, 0
            )
    if (
        not isinstance(result, (list, tuple))
        or len(result) != 3
        or type(result[0]) is not int
        or type(result[1]) is not int
        or type(result[2]) is not bool
    ):
        raise RuntimeError(
            f"SaveAs3 returned invalid status for {pdf}: result {result!r}"
        )
    errors, warnings, ok = result
    if warnings:
        _telemetry.warn(
            f"SaveAs3 warnings for {pdf.name}: swFileSaveWarning_e {warnings:#x}",
            document=pdf.name,
            save_warnings=warnings,
        )
    if not ok or errors:
        raise RuntimeError(
            f"SaveAs3 failed for {pdf}: success={ok!r}, "
            f"swFileSaveError_e {errors:#x}, swFileSaveWarning_e {warnings:#x}"
        )
    if not pdf.is_file() or pdf.stat().st_size == 0:
        raise RuntimeError(
            f"SaveAs3 produced no PDF at {pdf} "
            f"(success={ok!r}, errors={errors:#x}, warnings={warnings:#x})"
        )


def _stale_revisions(sw: Any, tree: Path, revision: str) -> list[str]:
    """Tree models resident with a Revision other than ``revision``.

    During ``stamp_drawings`` this verifies every resident tree model carries
    ``revision`` in memory before ``EditRebuild3``; during
    ``_verify_models_round_trip`` after ``stamp_models`` it reopens stamped
    models from disk and proves the saved files persisted ``revision``.
    """
    tree_root = tree.resolve()
    stale = []
    for path, document in resident_documents(sw):
        if path.suffix.casefold() not in _MODEL_DOC_TYPES or not _inside(path, tree_root):
            continue
        value = str(document.GetCustomInfoValue("", REVISION_PROPERTY) or "")
        if value != revision:
            stale.append(f"{path.name}={value!r}")
    return stale


def _require_source_resident(sw: Any, tree: Path, drawing: Path, source: str) -> None:
    """The drawing's own model must have loaded from this tree.

    A silent open never shows the missing-reference dialog: a drawing whose
    model failed to resolve opens on its cached views, nothing foreign is
    resident, nothing stale is found -- and its REV cell would keep the build's
    ``DEV``.  So the model it documents must be resident, as the tree's copy.
    """
    wanted = source.casefold()
    for path, _document in resident_documents(sw):
        if path.name.casefold() == wanted and _inside(path, tree.resolve()):
            return
    raise RuntimeError(
        f"{tree.name}/{drawing.name} opened without its model {source} -- "
        "the reference did not resolve, so its REV cell cannot refresh"
    )


def _assembly_sort_key(path: Path) -> tuple[int, int, str]:
    """Bottom-up assembly stamping order: ``ASSEMBLY_ORDER`` children before ``TOP_ASSEMBLY``.

    Any assembly absent from ``ASSEMBLY_ORDER`` sorts alphabetically ahead of
    ``TOP_ASSEMBLY`` so the top assembly always opens and saves last.
    """
    from _buildgraph import ASSEMBLY_ORDER

    stem = path.stem.casefold()
    if stem == TOP_ASSEMBLY.casefold():
        return (2, 0, stem)
    order = {
        name.replace("_", "-").casefold(): index
        for index, name in enumerate(ASSEMBLY_ORDER)
    }
    if stem in order:
        return (0, order[stem], stem)
    return (1, 0, stem)


def _prime_tree_search_path(
    sw: Any, tree: Path, tree_names: set[str], files: Sequence[Path]
) -> set[str]:
    """Open and close one model from ``tree`` (without saving) before drawings.

    SolidWorks searches the folder it last opened from BEFORE the referencing
    document's own folder.  Because ``stamp_drawings`` runs before
    ``stamp_models``, a reused seat or the second tree in ``--stage all`` could
    otherwise have its "last path" pointing at another tree (e.g. ``solidworks/``
    while opening ``slddrw/`` drawings).  Opening a single tree model without
    modifying or saving it primes the search path to ``tree`` with zero disk
    writes.
    """
    primer = next(
        (path for path in files if path.suffix.casefold() == ".sldprt"),
        None,
    )
    if primer is None:
        assemblies = [path for path in files if path.suffix.casefold() == ".sldasm"]
        primer = min(assemblies, key=_assembly_sort_key) if assemblies else None
    if primer is None:
        return set()
    with _telemetry.span(f"package.prime_tree {primer.name}", document=primer.name):
        _discard_open_documents(sw)
        try:
            _open_document(sw, primer, _MODEL_DOC_TYPES[primer.suffix.casefold()])
            return assert_contained(sw, tree, tree_names)
        finally:
            _discard_open_documents(sw)


def _verify_models_round_trip(
    sw: Any,
    tree: Path,
    tree_names: set[str],
    parts: Sequence[Path],
    assemblies: Sequence[Path],
    revision: str,
) -> set[str]:
    """Reopen stamped models from disk in a clean session and verify ``Revision``.

    Opening the top assembly (last in ``assemblies``) loads and checks every
    referenced subassembly and part from disk in one round trip; also reopening
    the first part covers part-only trees and any standalone tooling part not
    referenced by the top assembly.
    """
    probes: list[Path] = []
    if parts:
        probes.append(parts[0])
    if assemblies:
        probes.append(assemblies[-1])
    external: set[str] = set()
    for probe in probes:
        with _telemetry.span(
            f"package.verify_model_disk {probe.name}", document=probe.name
        ):
            _discard_open_documents(sw)
            try:
                _open_document(sw, probe, _MODEL_DOC_TYPES[probe.suffix.casefold()])
                external |= assert_contained(sw, tree, tree_names)
                stale = _stale_revisions(sw, tree, revision)
                if stale:
                    raise RuntimeError(
                        f"{tree.name}/{probe.name} did not persist Revision {revision} "
                        f"on disk round-trip: {', '.join(stale)}"
                    )
            finally:
                _discard_open_documents(sw)
    return external


def stamp_models(
    sw: Any, tree: Path, revision: str
) -> tuple[dict[str, dict[str, str]], set[str]]:
    """Stamp ``Revision`` into every packaged part, then assemblies bottom-up.

    Parts go first and assemblies follow ``_buildgraph.ASSEMBLY_ORDER`` with
    ``TOP_ASSEMBLY`` last so a parent assembly only ever loads already-stamped
    children.  Each document opens in an empty session, is proven contained,
    stamped, read back and saved; after closing all saves, a disk round-trip
    check reopens the first part and last assembly to prove ``Revision``
    persisted on disk, and final SHA-256 digests are computed after all saves
    close so a parent rewriting a dirty child never leaves a stale hash.
    """
    files = sorted(path for path in tree.iterdir() if path.is_file())
    tree_names = {path.name.casefold() for path in files}
    parts = [path for path in files if path.suffix.casefold() == ".sldprt"]
    assemblies = [path for path in files if path.suffix.casefold() == ".sldasm"]
    assemblies.sort(key=_assembly_sort_key)
    models = [*parts, *assemblies]
    external: set[str] = set()
    readbacks: dict[str, dict[str, str]] = {}
    with _telemetry.span(
        "package.stamp_models", tree=tree.name, documents=len(models)
    ):
        for path in models:
            with _telemetry.span(f"package.discard {path.name}", document=path.name):
                _discard_open_documents(sw)
            document = _open_document(
                sw, path, _MODEL_DOC_TYPES[path.suffix.casefold()]
            )
            external |= assert_contained(sw, tree, tree_names)
            readback = set_document_property(document, REVISION_PROPERTY, revision)
            save_document(document, path)
            readbacks[path.name] = {
                "property": REVISION_PROPERTY,
                "value": readback,
            }
            log(f"stamped {tree.name}/{path.name} Revision={revision}")
        _discard_open_documents(sw)
        external |= _verify_models_round_trip(
            sw, tree, tree_names, parts, assemblies, revision
        )
    for name, entry in readbacks.items():
        entry["sha256"] = _sha256(tree / name)
    return readbacks, external


def _drawing_sort_key(path: Path) -> tuple[int, str]:
    """Order drawings with ``TOP_ASSEMBLY``'s drawing last (#4559).

    Opening and closing ``ha-harmonic-analyzer-assembly.SLDDRW`` loads all ~170
    components and left SolidWorks wedged (>900s op-timeout) when opening the
    next assembly drawing (``mg-magnifier-assembly.SLDDRW``); running it last
    eliminates that seat wedge on both trees.
    """
    top_drawing = f"{TOP_ASSEMBLY}-assembly".casefold()
    return (1 if path.stem.casefold() == top_drawing else 0, path.name.casefold())


def _stamp_resident_models_in_memory(
    sw: Any, tree: Path, revision: str
) -> list[Path]:
    """Set ``Revision`` in memory on every resident tree model without saving.

    Opening drawings while disk models still match their build save-IDs keeps
    SolidWorks from running its automatic on-open model-changed view/BOM/balloon
    regeneration; stamping resident models in memory lets ``EditRebuild3``
    refresh every sheet's ``$PRPSHEET:"Revision"`` cell to ``revision`` while
    ``Save3(SW_SAVE_SILENT)`` leaves the disk models untouched until
    ``stamp_models`` runs afterward.
    """
    tree_root = tree.resolve()
    stamped: list[Path] = []
    seen: set[Path] = set()
    for path, document in resident_documents(sw):
        if path.suffix.casefold() not in _MODEL_DOC_TYPES or not _inside(path, tree_root):
            continue
        if path in seen:
            continue
        set_document_property(document, REVISION_PROPERTY, revision)
        seen.add(path)
        stamped.append(path)
    return stamped


# #4563: reopened after another drawing, mg_magnifier_assembly's release print
# lost one 6.3 pt edge of its DETAIL A break-out on 3 of 12 passes, and on none
# of 12 reopened from an empty session (SolidWorks regenerates the cut on
# reopen; the edge it drops is where the window crosses the bar's contact face
# with the column clamp). A drifted print is stamped once more from an empty
# session; only a second drift fails the pass.
PRINT_DRIFT_ATTEMPTS = 2


def stamp_drawings(
    sw: Any,
    tree: Path,
    revision: str,
    pdf_dir: Path | None,
    *,
    on_exported: Callable[[str, Path, Callable[[], dict[str, Any]]], None]
    | None = None,
) -> tuple[dict[str, Path], dict[str, dict[str, str]], set[str]]:
    """Stamp ``BUILD_ID``, refresh REV in memory via ``EditRebuild3``, and save drawings.

    Runs BEFORE ``stamp_models`` so every drawing opens against its build-time
    model save-IDs without triggering SolidWorks' on-open model-changed view,
    BOM, or balloon regeneration.  Resident tree models receive ``Revision =
    revision`` in memory only (verified not to mutate disk models during the
    drawing pass); ``TOP_ASSEMBLY``'s drawing runs last (#4559).  With
    ``pdf_dir`` (the portable tree), cropped shaded-with-edges views are
    refreshed and each registered drawing is exported to ``pdf_dir/<stem>.pdf``
    after its save; when ``on_exported`` is supplied, it runs immediately after
    each PDF export (with a lazy COM probe factory evaluated only on print
    drift).  A print that drifts gets one more attempt from an empty session
    (see ``PRINT_DRIFT_ATTEMPTS``); a second drift fails the pass.  Returns
    exported PDFs by drawing name, per-file readback records, and external
    library residents seen.
    """
    files = sorted(path for path in tree.iterdir() if path.is_file())
    tree_names = {path.name.casefold() for path in files}
    drawings = sorted(
        (path for path in files if path.suffix.casefold() == ".slddrw"),
        key=_drawing_sort_key,
    )
    model_hashes_before = {
        path.name.casefold(): (path.name, _sha256(path))
        for path in files
        if path.suffix.casefold() in _MODEL_DOC_TYPES
    }
    registered = {
        outputs["slddrw"].name.casefold(): (name, outputs)
        for name, outputs in DRAWING_OUTPUTS.items()
    }
    exported: dict[str, Path] = {}
    readbacks: dict[str, dict[str, str]] = {}
    external: set[str] = set()
    if drawings:
        external |= _prime_tree_search_path(sw, tree, tree_names, files)
    for path in drawings:
        # Attempt 1 saves over the Pack-and-Go copy before its print is
        # verified; a retry restores the unstamped bytes so it reopens what
        # attempt 1 opened, not attempt 1's regenerated save.
        unstamped = (
            path.read_bytes()
            if pdf_dir is not None
            and on_exported is not None
            and path.name.casefold() in registered
            else None
        )
        for attempt in range(1, PRINT_DRIFT_ATTEMPTS + 1):
            with _telemetry.span(
                "package.stamp_drawing", tree=tree.name, drawing=path.name, attempt=attempt
            ) as sp:
                with _telemetry.span(f"package.discard {path.name}", document=path.name):
                    _discard_open_documents(sw)
                if attempt > 1 and unstamped is not None:
                    path.write_bytes(unstamped)
                document = _open_document(sw, path, SW_DOC_DRAWING)
                external |= assert_contained(sw, tree, tree_names)
                entry = registered.get(path.name.casefold())
                if entry is not None:
                    _require_source_resident(sw, tree, path, DRAWING_SOURCES[entry[0]])
                resident_models = _stamp_resident_models_in_memory(sw, tree, revision)
                stale = _stale_revisions(sw, tree, revision)
                if stale:
                    raise RuntimeError(
                        f"{tree.name}/{path.name} references models without Revision "
                        f"{revision}: {', '.join(stale)}"
                    )
                readback = set_document_property(document, BUILD_ID_PROPERTY, revision)
                if pdf_dir is not None:
                    _flush_drawing_views(document, f"{tree.name}/{path.name}")
                with _telemetry.span(
                    f"package.edit_rebuild {path.name}", document=path.name
                ):
                    if not document.EditRebuild3():
                        raise RuntimeError(f"EditRebuild3 failed on {tree.name}/{path.name}")
                save_document(document, path)
                mutated = sorted(
                    model_path.name
                    for model_path in resident_models
                    if (before := model_hashes_before.get(model_path.name.casefold()))
                    is not None
                    and _sha256(model_path) != before[1]
                )
                if mutated:
                    raise RuntimeError(
                        f"saving {tree.name}/{path.name} mutated packaged model(s) on disk "
                        f"during the drawing pass: {', '.join(mutated)}"
                    )
                readbacks[path.name] = {
                    "property": BUILD_ID_PROPERTY,
                    "value": readback,
                    "sha256": _sha256(path),
                }
                if pdf_dir is None or entry is None:
                    break
                name, outputs = entry
                pdf = pdf_dir / outputs["pdf"].name
                export_pdf(sw, document, pdf)
                exported[name] = pdf
                sp.set_attribute("pdf", pdf.name)
                if on_exported is None:
                    break
                try:
                    on_exported(
                        name, pdf, lambda doc=document: _probe_drawing_state(doc)
                    )
                except ReleasePrintDrift as drift:
                    if attempt == PRINT_DRIFT_ATTEMPTS:
                        raise
                    _telemetry.event(
                        "package.print_drift_retry",
                        drawing=name,
                        attempt=attempt,
                        **drift.attrs,
                    )
                    _telemetry.warn(
                        f"{name}: release print drifted on attempt {attempt}; "
                        "closing every document and stamping it again"
                    )
                    continue
                if attempt > 1:
                    _telemetry.event(
                        "package.print_drift_healed", drawing=name, attempt=attempt
                    )
                break
    _discard_open_documents(sw)
    mutated_after = sorted(
        orig_name
        for _key, (orig_name, digest) in model_hashes_before.items()
        if _sha256(tree / orig_name) != digest
    )
    if mutated_after:
        raise RuntimeError(
            f"drawing stamp pass on {tree.name} mutated packaged model(s) on disk: "
            f"{', '.join(mutated_after)}"
        )
    return exported, readbacks, external


def stamp_tree(
    sw: Any,
    tree: Path,
    revision: str,
    pdf_dir: Path | None,
    *,
    on_exported: Callable[[str, Path, Callable[[], dict[str, Any]]], None]
    | None = None,
) -> dict[str, Any]:
    """Stamp every drawing (with in-memory model Revision), then every model on disk."""
    with _telemetry.span(
        "package.stamp_tree", tree=tree.name, revision=revision
    ) as sp:
        exported, drawing_readbacks, drawing_external = stamp_drawings(
            sw, tree, revision, pdf_dir, on_exported=on_exported
        )
        model_readbacks, model_external = stamp_models(sw, tree, revision)
        # Re-hash the settled tree after all drawing and model saves close:
        # a parent assembly save can rewrite a referenced child, so per-save
        # hashes taken mid-pass would go stale.
        combined = {**model_readbacks, **drawing_readbacks}
        final_hashes = _tree_sha256(tree)
        if set(final_hashes) != set(combined):
            raise RuntimeError(
                f"stamped tree {tree} file set disagrees with stamped readbacks "
                f"(extra={sorted(set(final_hashes) - set(combined))}, "
                f"missing={sorted(set(combined) - set(final_hashes))})"
            )
        for name, digest in final_hashes.items():
            combined[name]["sha256"] = digest
        external = sorted(model_external | drawing_external)
        sp.set_attribute("models", len(model_readbacks))
        sp.set_attribute("drawings", len(drawing_readbacks))
        sp.set_attribute("pdfs", len(exported))
        sp.set_attribute("external_residents", len(external))
    return {
        "tree": tree.name,
        "revision": revision,
        "models": len(model_readbacks),
        "drawings": len(drawing_readbacks),
        "files": combined,
        "pdfs": exported,
        "external_residents": external,
    }


def stamp_release(sw: Any, out: Path, revision: str) -> dict[str, Any]:
    """Stamp both packaged trees with ``revision``; export the release PDFs.

    ``solidworks/`` is the flat native set, ``slddrw/`` the portable drawing
    set with its own model copies -- both ship, so both are stamped.  PDFs come
    from the portable copies (the documents a consumer opens standalone).
    """
    stamped: dict[str, Any] = {"revision": revision, "trees": {}}
    pdfs: dict[str, Path] = {}
    external: set[str] = set()
    with _telemetry.span("package.stamp_release", revision=revision) as sp:
        for subdir, pdf_dir in (
            (NATIVE_SUBDIR, None),
            (DRAWING_SUBDIR, out / PDF_SUBDIR),
        ):
            tree_result = stamp_tree(sw, out / subdir, revision, pdf_dir)
            external.update(tree_result["external_residents"])
            pdfs.update(tree_result["pdfs"])
            stamped["trees"][subdir] = {
                "models": tree_result["models"],
                "drawings": tree_result["drawings"],
                "files": tree_result["files"],
            }
        missing = sorted(set(DRAWING_OUTPUTS) - set(pdfs))
        if missing:
            raise RuntimeError(
                f"no stamped portable drawing to export for: {', '.join(missing)}"
            )
        stamped["external_residents"] = sorted(external)
        sp.set_attribute("pdfs", len(pdfs))
        sp.set_attribute("external_residents", len(external))
    stamped["pdfs"] = pdfs
    return stamped


# --------------------------------------------------------------------------- #
# Release prints (offline: no seat needed)
# --------------------------------------------------------------------------- #
def build_pdf_facts(build_pdf: Path) -> tuple[str, int]:
    """Title and page count of the build's own print for this drawing.

    The drawing task sanitized its PDF with the drawing's title and checked its
    page count against the sheets; the release print must match both.
    """
    from pypdf import PdfReader

    if not build_pdf.is_file():
        raise RuntimeError(f"build PDF missing: {build_pdf} -- rerun its drawing task")
    reader = PdfReader(build_pdf)
    title = str((reader.metadata or {}).get("/Title") or "")
    if not title:
        raise RuntimeError(f"build PDF has no /Title: {build_pdf}")
    return title, len(reader.pages)


def page_layouts(pdf: Path, allowed: Sequence[DrawingLayout]) -> tuple[DrawingLayout, ...]:
    """Match each PDF page to the one allowed ASME B orientation it measures.

    Measured with pdfium, the renderer ``render_pdf_png`` validates against.
    """
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(pdf))
    sizes: list[tuple[float, float]] = []
    try:
        for index in range(len(document)):
            page = document[index]
            sizes.append((float(page.get_width()), float(page.get_height())))
            page.close()
    finally:
        document.close()
    layouts: list[DrawingLayout] = []
    for index, size in enumerate(sizes, start=1):
        matches = [
            layout
            for layout in allowed
            if all(
                abs(actual - expected) <= 72.0 / DRAWING_TEMPLATES[layout].dpi + 1e-6
                for actual, expected in zip(
                    size,
                    (
                        DRAWING_TEMPLATES[layout].width_m / 0.0254 * 72.0,
                        DRAWING_TEMPLATES[layout].height_m / 0.0254 * 72.0,
                    ),
                    strict=True,
                )
            )
        ]
        if len(matches) != 1:
            raise RuntimeError(
                f"{pdf.name} page {index} ({size[0]:g} x {size[1]:g} pt) matches "
                f"{len(matches)} of the allowed layouts {[item.value for item in allowed]}"
            )
        layouts.append(matches[0])
    return tuple(layouts)


def assert_pdf_revision(pdf: Path, revision: str, *, pages: int) -> None:
    """Both title-block cells on every page name ``revision``; none says ``DEV``.

    End-to-end proof that the title block's REV (a link to the model) and
    BUILD (the drawing's own property) cells refreshed before the export. The
    BUILD cell extracts as ``BUILD <id>`` and the REV cell as a bare token, so
    each is checked on its own: a stale REV next to a fresh BUILD fails.
    """
    from pypdf import PdfReader

    reader = PdfReader(pdf)
    if len(reader.pages) != pages:
        raise RuntimeError(f"{pdf.name} has {len(reader.pages)} pages, expected {pages}")
    wanted = re.compile(rf"\b{re.escape(revision)}\b")
    build = re.compile(rf"\b{re.escape(BUILD_REVISION)}\b")
    build_cell = re.compile(r"\bBUILD\s+(\S+)")
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if build.search(text):
            raise RuntimeError(f"{pdf.name} page {index} still says {BUILD_REVISION}")
        cells = build_cell.findall(text)
        if cells != [revision]:
            raise RuntimeError(
                f"{pdf.name} page {index} BUILD cell does not name {revision}: {cells}"
            )
        if not wanted.search(build_cell.sub("", text)):
            raise RuntimeError(
                f"{pdf.name} page {index} REV cell does not name {revision}"
            )


def _capture_drift_forensics(
    name: str,
    build_pdf: Path,
    release_pdf: Path,
    comparison: dict[str, Any],
    *,
    probe: dict[str, Any] | None = None,
    seat: dict[str, Any] | None = None,
    ink: list[dict[str, Any]] | None = None,
) -> Path | None:
    """Write failing release PDF, comparison JSON and diff overlays under FAILURES_DIR.

    Uses ``shutil.copyfile`` so every forensic file receives a fresh mtime for
    ``dodo._failure_artefacts(started)``. Never masks the primary drift error.
    """
    import _drawing_diff

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    bundle_dir = FAILURES_DIR / name / stamp
    # A drift retried within the same second must not overwrite the bundle
    # its package.print_drift_retry event already points at.
    suffix = 1
    while bundle_dir.exists():
        suffix += 1
        bundle_dir = FAILURES_DIR / name / f"{stamp}-{suffix}"
    try:
        bundle_dir.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "drawing": name,
            "build_pdf": str(build_pdf),
            "release_pdf": str(release_pdf),
            "comparison": comparison,
        }
        if probe is not None:
            payload["probe"] = probe
        if seat:
            payload["seat"] = seat
        if ink is not None:
            payload["ink"] = ink
        (bundle_dir / "comparison.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
        shutil.copyfile(release_pdf, bundle_dir / f"release-{release_pdf.name}")
        for page_num, png_bytes in _drawing_diff.render_page_diff_overlays(
            build_pdf, release_pdf
        ):
            (bundle_dir / f"diff-page-{page_num}.png").write_bytes(png_bytes)
    except Exception as exc:  # noqa: BLE001
        _telemetry.warn(
            f"[forensics] {name}: failed to write print-drift bundle under {bundle_dir}: {exc}",
            drawing=name,
            error=repr(exc),
        )
        return None
    return bundle_dir


def _format_drift_summary(
    comparison: dict[str, Any],
    forensics_dir: Path | None,
    *,
    probe: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Build a human-readable drift summary and flat OTel attributes."""
    reason = str(comparison.get("reason") or "unknown drift")
    pages = comparison.get("pages") or []
    last_page = pages[-1] if pages else {}
    old_stamp = list(last_page.get("old_stamp") or ())
    new_stamp = list(last_page.get("new_stamp") or ())
    text_diff = last_page.get("text_diff")
    parts = [reason]
    attrs: dict[str, Any] = {
        "drift.reason": reason,
        "drift.old_stamp": json.dumps(old_stamp),
        "drift.new_stamp": json.dumps(new_stamp),
    }
    if pages:
        parts.append(f"old_stamp={old_stamp!r}")
        parts.append(f"new_stamp={new_stamp!r}")
        if "pixels_differing" in last_page:
            attrs["drift.pixels_differing"] = int(last_page["pixels_differing"])
            parts.append(f"pixels_differing={last_page['pixels_differing']}")
    if isinstance(text_diff, dict):
        runs_removed = list(text_diff.get("runs_removed") or ())
        runs_added = list(text_diff.get("runs_added") or ())
        chars_removed = dict(text_diff.get("chars_removed") or {})
        chars_added = dict(text_diff.get("chars_added") or {})
        attrs["drift.runs_removed"] = json.dumps(runs_removed)
        attrs["drift.runs_added"] = json.dumps(runs_added)
        attrs["drift.chars_removed"] = json.dumps(chars_removed)
        attrs["drift.chars_added"] = json.dumps(chars_added)
        parts.append(f"runs_removed={runs_removed!r}")
        parts.append(f"runs_added={runs_added!r}")
        parts.append(f"chars_removed={chars_removed!r}")
        parts.append(f"chars_added={chars_added!r}")
    if probe is not None:
        summary = _probe_summary(probe)
        attrs["drift.probe"] = summary
        parts.append(f"probe=[{summary}]")
    if forensics_dir is not None:
        attrs["drift.forensics_dir"] = str(forensics_dir)
        parts.append(f"forensics={forensics_dir}")
    return "; ".join(parts), attrs


class ReleasePrintDrift(RuntimeError):
    """A stamped release print that does not match its build print.

    ``attrs`` carries the flat drift record (``_format_drift_summary``, the
    seat, and ``drift.ink``: where the ink only one print has lies).
    """

    def __init__(self, message: str, attrs: dict[str, Any]) -> None:
        super().__init__(message)
        self.attrs = attrs


def _drift_ink(build_pdf: Path, release_pdf: Path) -> list[dict[str, Any]]:
    """Per changed page, how much ink only the build print has (``removed``) and
    only the release print has (``added``), with each one's bounding box in
    page points (origin top left). #4563's drift was one 6.3 pt edge segment
    on mg_magnifier_assembly's DETAIL A; a pixel count alone did not say which."""
    import numpy as np

    import _drawing_diff

    old_pages = _drawing_diff.render_pages(build_pdf)
    new_pages = _drawing_diff.render_pages(release_pdf)
    pages: list[dict[str, Any]] = []
    for index in range(max(len(old_pages), len(new_pages))):
        old = old_pages[index] if index < len(old_pages) else None
        new = new_pages[index] if index < len(new_pages) else None
        _before, _after, removed, added, _text, changed = _drawing_diff._changes(old, new)
        if not changed:
            continue
        page = old or new
        scale = page.size_points[0] / page.gray.shape[1]
        entry: dict[str, Any] = {"page": index + 1}
        for label, mask in (("removed", removed), ("added", added)):
            rows, cols = np.nonzero(mask)
            entry[f"{label}_px"] = int(rows.size)
            if rows.size:
                entry[f"{label}_box_pt"] = [
                    round(float(cols.min()) * scale, 2),
                    round(float(rows.min()) * scale, 2),
                    round(float(cols.max() + 1) * scale, 2),
                    round(float(rows.max() + 1) * scale, 2),
                ]
        pages.append(entry)
    return pages


def verify_release_print_matches_build(
    build_pdf: Path,
    release_pdf: Path,
    *,
    name: str,
    probe: dict[str, Any] | None = None,
    probe_factory: Callable[[], dict[str, Any]] | None = None,
    seat: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Prove the re-exported release PDF matches the reviewed build PDF.

    Uses ``_drawing_diff.compare_drawings`` (the same page rule the release
    drawing diff and machinist-review carry use): only masked title-block
    BUILD/REV values may differ. Any geometry, text, or layout drift evaluates
    ``probe_factory`` (if given), logs full stamp/run/character deltas,
    captures failure forensics under ``FAILURES_DIR``, and fails packaging
    before publication. ``seat`` (the seat's uptime and memory when the print
    was compared) rides the drift record and its forensics bundle.
    """
    import _drawing_diff

    result = _drawing_diff.compare_drawings(build_pdf, release_pdf)
    if not result["unchanged"]:
        if probe is None and probe_factory is not None:
            probe = probe_factory()
        try:
            ink: list[dict[str, Any]] | None = _drift_ink(build_pdf, release_pdf)
        except Exception as exc:  # noqa: BLE001 - diagnostics never mask the drift
            _telemetry.warn(f"[forensics] {name}: could not locate the drifted ink: {exc}")
            ink = None
        forensics_dir = _capture_drift_forensics(
            name, build_pdf, release_pdf, result, probe=probe, seat=seat, ink=ink
        )
        detail, attrs = _format_drift_summary(result, forensics_dir, probe=probe)
        if ink is not None:
            attrs["drift.ink"] = json.dumps(ink)
            detail += f"; ink={attrs['drift.ink']}"
        if seat:
            detail += "; seat " + ", ".join(
                f"{key}={value}" for key, value in sorted(seat.items())
            )
        message = f"{name}: stamped release print drifted from build print ({detail})"
        _telemetry.error(message, drawing=name, **attrs, **(seat or {}))
        raise ReleasePrintDrift(message, {**attrs, **(seat or {})})
    return result


def finish_release_print(
    out: Path,
    revision: str,
    name: str,
    pdf: Path,
    *,
    probe: dict[str, Any] | None = None,
    probe_factory: Callable[[], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Sanitize, verify (REV/BUILD + compare_drawings) and render one release PDF."""
    from _drawing_common import render_pdf_png, sanitize_pdf_metadata

    outputs = DRAWING_OUTPUTS[name]
    # Read per print: a stamp leaf reopens ~190 drawings on one seat, and
    # whether a drifted print came late in that session is the question.
    seat = _seat_forensics.running_seat_liveness()
    with _telemetry.span(f"package.verify_print {name}", drawing=name, **seat):
        title, pages = build_pdf_facts(outputs["pdf"])
        sanitize_pdf_metadata(pdf, title=title, expected_pages=pages)
        assert_pdf_revision(pdf, revision, pages=pages)
        comparison = verify_release_print_matches_build(
            outputs["pdf"],
            pdf,
            name=name,
            probe=probe,
            probe_factory=probe_factory,
            seat=seat,
        )
        allowed_layouts = DRAWING_LAYOUTS[name]
        build_layouts = page_layouts(outputs["pdf"], allowed_layouts)
        layouts = page_layouts(pdf, allowed_layouts)
        if layouts != build_layouts:
            raise RuntimeError(
                f"{pdf.name} page orientations {[item.value for item in layouts]} "
                f"!= build PDF {[item.value for item in build_layouts]}"
            )
        png = out / PNG_SUBDIR / outputs["png"].name
        render_pdf_png(
            pdf,
            png,
            layout=layouts[0],
            expected_pages=pages,
            page_layouts=layouts,
        )
    return {
        "pdf": _repo_relative(pdf),
        "pdf_sha256": _sha256(pdf),
        "png": _repo_relative(png),
        "png_sha256": _sha256(png),
        "print_comparison": comparison,
    }


def finish_release_prints(
    out: Path, revision: str, pdfs: dict[str, Path]
) -> dict[str, dict[str, Any]]:
    """Sanitize, verify (REV/BUILD + compare_drawings) and render every release PDF."""
    prints: dict[str, dict[str, Any]] = {}
    with _telemetry.span("package.release_prints", drawings=len(pdfs)):
        for name, pdf in sorted(pdfs.items()):
            prints[name] = finish_release_print(out, revision, name, pdf)
    return prints


# --------------------------------------------------------------------------- #
# Sidecar & stage manifests
# --------------------------------------------------------------------------- #
def write_pack_manifest(
    pack_dir: Path,
    revision: str,
    documents: tuple[Path, ...],
    drawings: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Write ``pack-manifest.json`` describing the unstamped Pack-and-Go trees."""
    native_dir = pack_dir / NATIVE_SUBDIR
    drawing_dir = pack_dir / DRAWING_SUBDIR
    manifest = {
        "schema": PACK_MANIFEST_SCHEMA,
        "solidworks_revision": revision,
        "packaged_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "out_dir": _repo_relative(pack_dir),
        "native_dir": _repo_relative(native_dir),
        "drawing_dir": _repo_relative(drawing_dir),
        "top_assembly": _repo_relative(OUT_SLDASM / f"{TOP_ASSEMBLY}.SLDASM"),
        "documents": len(documents),
        "top_assembly_sources": sorted(_repo_relative(path) for path in documents),
        "native_files": _file_count(native_dir),
        "drawing_files": _file_count(drawing_dir),
        "tree_sha256": {
            NATIVE_SUBDIR: _tree_sha256(native_dir),
            DRAWING_SUBDIR: _tree_sha256(drawing_dir),
        },
        "drawings": drawings,
    }
    path = pack_dir / PACK_MANIFEST_NAME
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    log(
        f"pack manifest: {manifest['native_files']} files in {NATIVE_SUBDIR}/ "
        f"({manifest['documents']} referenced documents), "
        f"{manifest['drawing_files']} in {DRAWING_SUBDIR}/ for "
        f"{len(drawings)} drawings -> {path.name}"
    )
    return manifest


def write_sidecar(
    out: Path,
    revision: str,
    documents: tuple[Path, ...],
    drawings: dict[str, dict[str, Any]],
    *,
    cad_revision: str,
    stamped: dict[str, Any],
    prints: dict[str, dict[str, Any]],
    document_count: int | None = None,
    top_assembly_sources: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Write ``native-package.json``: every COM-derived fact the publisher needs.

    Paths are repo-relative POSIX; ``native_files`` / ``drawing_files`` let the
    publisher prove the tree it restored from the remote cache is the tree this
    run produced.  ``cad_revision`` is the release number every packaged
    document was stamped with; the publisher refuses to ship a tree stamped for
    any other tag.  ``stamped`` records per-tree counts and per-file readback.
    Each drawing entry gains ``pdf``, ``png``, and ``print_comparison`` from
    its stamped portable copy.
    """
    native_dir = out / NATIVE_SUBDIR
    drawing_dir = out / DRAWING_SUBDIR
    missing = sorted(set(drawings) - set(prints))
    if missing:
        raise RuntimeError(f"no release print for drawing(s): {', '.join(missing)}")
    merged_drawings = {
        name: {**entry, **prints[name]} for name, entry in sorted(drawings.items())
    }
    sources_list = (
        list(top_assembly_sources)
        if top_assembly_sources is not None
        else sorted(_repo_relative(path) for path in documents)
    )
    package = {
        "schema": SIDECAR_SCHEMA,
        "solidworks_revision": revision,
        "cad_revision": cad_revision,
        "stamped": {key: value for key, value in stamped.items() if key != "pdfs"},
        "packaged_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "out_dir": _repo_relative(out),
        "native_dir": _repo_relative(native_dir),
        "drawing_dir": _repo_relative(drawing_dir),
        "top_assembly": _repo_relative(OUT_SLDASM / f"{TOP_ASSEMBLY}.SLDASM"),
        "documents": len(documents) if document_count is None else document_count,
        "top_assembly_sources": sources_list,
        "native_files": _file_count(native_dir),
        "drawing_files": _file_count(drawing_dir),
        "drawings": merged_drawings,
    }
    sidecar = out / SIDECAR_NAME
    sidecar.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
    log(
        f"native package: stamped {cad_revision}; "
        f"{package['native_files']} files in {NATIVE_SUBDIR}/ "
        f"({package['documents']} referenced documents), "
        f"{package['drawing_files']} in {DRAWING_SUBDIR}/ for "
        f"{len(merged_drawings)} drawings -> {sidecar.name}"
    )
    return package


# --------------------------------------------------------------------------- #
# Watchdog-guarded COM session runners
# --------------------------------------------------------------------------- #
@contextlib.contextmanager
def _watchdog_seat() -> Iterator[tuple[Any, str]]:
    """Arm the COM watchdog, attach SolidWorks, release before work & on exit."""
    _watchdog.start()
    try:
        with _telemetry.span("package.attach"):
            sw, revision = attach_solidworks()
        failed = False
        try:
            # Release the seat BEFORE wiping outputs: a run that died mid-run
            # (watchdog abort, leaf timeout) can leave a packaged copy open and
            # the seat's working directory parked inside the output tree.
            with _telemetry.span("package.release_seat", phase="before-wipe"):
                _release_seat(sw)
            yield sw, revision
        except Exception:
            failed = True
            raise
        finally:
            try:
                with _telemetry.span("package.release_seat"):
                    _release_seat(sw)
            except Exception:
                _telemetry.error(
                    "could not close every open document -- SolidWorks may still "
                    "share-lock a cad/out document, which fails the next task's "
                    "out-of-seat cache restore with PermissionError(13); close "
                    "SolidWorks' documents (or run release_seat_documents.py)",
                    exc_info=True,
                )
                if not failed:
                    raise
    finally:
        _watchdog.stop()


def _require_pack_prerequisites() -> Path:
    top = OUT_SLDASM / f"{TOP_ASSEMBLY}.SLDASM"
    if not top.exists():
        raise SystemExit(f"!!  {top} not built -- run doit first")
    if not DRAWING_OUTPUTS:
        raise SystemExit("!!  the drawing registry is empty -- nothing to package")
    return top


def package_pack(pack_dir: Path) -> dict[str, Any]:
    """``package:pack``: Pack-and-Go top assembly and drawings without stamping."""
    top = _require_pack_prerequisites()
    with _watchdog_seat() as (sw, revision):
        prepare_pack_out(pack_dir)
        RELEASE_DIR.mkdir(parents=True, exist_ok=True)
        with _telemetry.span("package.top_assembly", document=top.name) as sp:
            documents = package_top_assembly(sw, pack_dir)
            sp.set_attribute("documents", len(documents))
        native_sources = _source_index(documents)
        drawings = package_drawings(sw, pack_dir, native_sources)
    with _telemetry.span("package.pack_manifest"):
        return write_pack_manifest(pack_dir, revision, documents, drawings)


def _load_pack_manifest(pack_dir: Path) -> tuple[dict[str, Any], str]:
    path = pack_dir / PACK_MANIFEST_NAME
    if not path.is_file():
        raise RuntimeError(
            f"{path} missing -- run `doit package:pack` before stamping"
        )
    raw = path.read_bytes()
    manifest = json.loads(raw.decode("utf-8"))
    if manifest.get("schema") != PACK_MANIFEST_SCHEMA:
        raise RuntimeError(
            f"{path} has schema={manifest.get('schema')!r}, expected "
            f"{PACK_MANIFEST_SCHEMA}"
        )
    return manifest, hashlib.sha256(raw).hexdigest()


def _copy_verified_pack_tree(
    pack_dir: Path, out: Path, tree_name: str, expected_hashes: dict[str, str]
) -> Path:
    """Copy one verified Pack-and-Go subtree into ``out / tree_name``."""
    source_dir = pack_dir / tree_name
    if not source_dir.is_dir():
        raise RuntimeError(f"Pack-and-Go tree missing: {source_dir}")
    actual_hashes = _tree_sha256(source_dir)
    if actual_hashes != expected_hashes:
        raise RuntimeError(
            f"Pack-and-Go tree {source_dir} does not match {PACK_MANIFEST_NAME}"
        )
    target_dir = out / tree_name
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_dir, target_dir)
    if tree_name == DRAWING_SUBDIR:
        for subdir in (PDF_SUBDIR, PNG_SUBDIR):
            path = out / subdir
            if path.exists():
                shutil.rmtree(path)
            path.mkdir(parents=True)
    return target_dir


def package_stamp_tree(pack_dir: Path, out: Path, tree_name: str) -> dict[str, Any]:
    """``package:stamp:<tree>``: stamp one tree (and prints for ``slddrw``)."""
    if tree_name not in STAMP_TREES:
        raise ValueError(f"unknown package stamp tree {tree_name!r}")
    pack_manifest, pack_sha = _load_pack_manifest(pack_dir)
    expected_hashes = pack_manifest["tree_sha256"][tree_name]
    cad_revision = _config.release_revision()
    pdf_dir = out / PDF_SUBDIR if tree_name == DRAWING_SUBDIR else None

    prints: dict[str, dict[str, Any]] = {}

    def _verify_exported(
        name: str, pdf: Path, probe_factory: Callable[[], dict[str, Any]]
    ) -> None:
        prints[name] = finish_release_print(
            out, cad_revision, name, pdf, probe_factory=probe_factory
        )

    on_exported = _verify_exported if tree_name == DRAWING_SUBDIR else None
    with _watchdog_seat() as (sw, sw_revision):
        tree_dir = _copy_verified_pack_tree(pack_dir, out, tree_name, expected_hashes)
        tree_result = stamp_tree(
            sw, tree_dir, cad_revision, pdf_dir, on_exported=on_exported
        )

    if tree_name == DRAWING_SUBDIR:
        missing = sorted(set(DRAWING_OUTPUTS) - set(tree_result["pdfs"]))
        if missing:
            raise RuntimeError(
                f"no stamped portable drawing to export for: {', '.join(missing)}"
            )
        remaining = {
            name: pdf
            for name, pdf in tree_result["pdfs"].items()
            if name not in prints
        }
        if remaining:
            prints.update(finish_release_prints(out, cad_revision, remaining))

    receipt = {
        "schema": STAMP_MANIFEST_SCHEMA,
        "tree": tree_name,
        "pack_manifest_sha256": pack_sha,
        "solidworks_revision": sw_revision,
        "cad_revision": cad_revision,
        "stamped_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "models": tree_result["models"],
        "drawings": tree_result["drawings"],
        "files": tree_result["files"],
        "external_residents": tree_result["external_residents"],
        "prints": prints,
    }
    out.mkdir(parents=True, exist_ok=True)
    receipt_path = out / stamp_manifest_name(tree_name)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    log(
        f"stamp manifest ({tree_name}): {cad_revision}, "
        f"{receipt['models']} models, {receipt['drawings']} drawings -> {receipt_path.name}"
    )
    return receipt


def assemble_native_package(pack_dir: Path, out: Path) -> dict[str, Any]:
    """``package:release`` (seat-free): verify both tree stamps and write sidecar."""
    pack_manifest, pack_sha = _load_pack_manifest(pack_dir)
    cad_revision = _config.release_revision()
    receipts: dict[str, dict[str, Any]] = {}
    external: set[str] = set()
    trees: dict[str, Any] = {}

    for tree_name in STAMP_TREES:
        receipt_path = out / stamp_manifest_name(tree_name)
        if not receipt_path.is_file():
            raise RuntimeError(
                f"{receipt_path} missing -- run `doit package:stamp:{tree_name}`"
            )
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt.get("schema") != STAMP_MANIFEST_SCHEMA:
            raise RuntimeError(
                f"{receipt_path} has schema={receipt.get('schema')!r}, expected "
                f"{STAMP_MANIFEST_SCHEMA}"
            )
        if receipt.get("tree") != tree_name:
            raise RuntimeError(
                f"{receipt_path} records tree={receipt.get('tree')!r}, expected {tree_name!r}"
            )
        if receipt.get("pack_manifest_sha256") != pack_sha:
            raise RuntimeError(
                f"{receipt_path} was stamped from a different {PACK_MANIFEST_NAME}"
            )
        if receipt.get("cad_revision") != cad_revision:
            raise RuntimeError(
                f"{receipt_path} was stamped CAD Revision {receipt.get('cad_revision')!r}, "
                f"expected {cad_revision!r}"
            )
        tree_dir = out / tree_name
        if not tree_dir.is_dir():
            raise RuntimeError(f"stamped tree directory missing: {tree_dir}")
        actual_hashes = _tree_sha256(tree_dir)
        expected_files = receipt["files"]
        if set(actual_hashes) != set(expected_files):
            raise RuntimeError(
                f"stamped tree {tree_dir} file set disagrees with {receipt_path.name}"
            )
        for name, entry in expected_files.items():
            if entry.get("value") != cad_revision:
                raise RuntimeError(
                    f"{receipt_path.name}: {name} readback {entry.get('value')!r} != {cad_revision!r}"
                )
            if actual_hashes[name] != entry.get("sha256"):
                raise RuntimeError(
                    f"stamped file {tree_dir / name} digest differs from {receipt_path.name}"
                )
        receipts[tree_name] = receipt
        external.update(receipt.get("external_residents", ()))
        trees[tree_name] = {
            "models": receipt["models"],
            "drawings": receipt["drawings"],
            "files": expected_files,
        }

    # Re-root drawing native/portable paths from pack_dir into out.
    rerooted_drawings: dict[str, dict[str, Any]] = {}
    for drawing_name, entry in pack_manifest["drawings"].items():
        native_name = Path(entry["native_slddrw"]).name
        portable_name = Path(entry["portable_slddrw"]).name
        rerooted_drawings[drawing_name] = {
            "source": entry["source"],
            "native_slddrw": _repo_relative(out / NATIVE_SUBDIR / native_name),
            "portable_slddrw": _repo_relative(out / DRAWING_SUBDIR / portable_name),
            "sources": list(entry["sources"]),
        }

    stamped = {
        "revision": cad_revision,
        "trees": trees,
        "external_residents": sorted(external),
    }
    prints = receipts[DRAWING_SUBDIR].get("prints")
    if not isinstance(prints, dict):
        raise RuntimeError(
            f"{stamp_manifest_name(DRAWING_SUBDIR)} is missing release prints"
        )
    _verify_stamped_prints(
        out,
        prints,
        set(pack_manifest["drawings"]),
        stamp_manifest_name(DRAWING_SUBDIR),
    )
    with _telemetry.span("package.sidecar"):
        return write_sidecar(
            out,
            pack_manifest["solidworks_revision"],
            (),
            rerooted_drawings,
            cad_revision=cad_revision,
            stamped=stamped,
            prints=prints,
            document_count=pack_manifest["documents"],
            top_assembly_sources=pack_manifest["top_assembly_sources"],
        )


def _package_with_seat(
    out: Path, top: Path, cad_revision: str
) -> tuple[str, tuple[Path, ...], dict[str, dict[str, Any]], dict[str, Any]]:
    """Attach, Pack-and-Go top assembly and drawings, stamp both trees, release seat."""
    with _watchdog_seat() as (sw, revision):
        prepare_out(out)
        RELEASE_DIR.mkdir(parents=True, exist_ok=True)
        with _telemetry.span("package.top_assembly", document=top.name) as sp:
            documents = package_top_assembly(sw, out)
            sp.set_attribute("documents", len(documents))
        native_sources = _source_index(documents)
        drawings = package_drawings(sw, out, native_sources)
        stamped = stamp_release(sw, out, cad_revision)
    return revision, documents, drawings, stamped


def package_native(out: Path) -> dict[str, Any]:
    """Produce the whole prepared stamped tree + prints + sidecar under ``out``."""
    top = _require_pack_prerequisites()
    cad_revision = _config.release_revision()
    revision, documents, drawings, stamped = _package_with_seat(out, top, cad_revision)
    prints = finish_release_prints(out, cad_revision, stamped["pdfs"])
    with _telemetry.span("package.sidecar"):
        return write_sidecar(
            out,
            revision,
            documents,
            drawings,
            cad_revision=cad_revision,
            stamped=stamped,
            prints=prints,
        )


def _verify_stamped_prints(
    out: Path,
    prints: dict[str, dict[str, Any]],
    expected_drawings: set[str],
    receipt_name: str,
) -> None:
    """Verify every release PDF/PNG named in ``stamp-slddrw.json`` exists and matches its SHA-256."""
    if set(prints) != expected_drawings:
        raise RuntimeError(
            f"{receipt_name} print set disagrees with {PACK_MANIFEST_NAME} "
            f"(missing={sorted(expected_drawings - set(prints))}, "
            f"extra={sorted(set(prints) - expected_drawings)})"
        )
    repo_root = REPO_ROOT.resolve()
    out_root = out.resolve()
    expected_by_subdir: dict[str, set[str]] = {PDF_SUBDIR: set(), PNG_SUBDIR: set()}
    for drawing_name, entry in sorted(prints.items()):
        for kind, subdir, sha_key in (
            ("pdf", PDF_SUBDIR, "pdf_sha256"),
            ("png", PNG_SUBDIR, "png_sha256"),
        ):
            rel = entry.get(kind)
            expected_sha = entry.get(sha_key)
            if not rel or not expected_sha:
                raise RuntimeError(
                    f"{receipt_name}: {drawing_name} missing {kind}/{sha_key}"
                )
            path = (repo_root / rel).resolve()
            subdir_root = (out_root / subdir).resolve()
            if not _inside(path, subdir_root) or path.parent != subdir_root:
                raise RuntimeError(
                    f"{receipt_name}: {drawing_name} {kind} path {rel!r} "
                    f"is outside {subdir_root}"
                )
            if not path.is_file():
                raise RuntimeError(f"stamped release {kind} missing: {path}")
            if _sha256(path) != expected_sha:
                raise RuntimeError(
                    f"stamped release {kind} {path} digest differs from {receipt_name}"
                )
            expected_by_subdir[subdir].add(path.name)
    for subdir, expected_files in expected_by_subdir.items():
        subdir_root = (out_root / subdir).resolve()
        actual_files = (
            {path.name for path in subdir_root.iterdir() if path.is_file()}
            if subdir_root.is_dir()
            else set()
        )
        if actual_files != expected_files:
            raise RuntimeError(
                f"stamped print directory {subdir_root} file set disagrees with {receipt_name}"
            )


def _paths_overlap(first: Path, second: Path) -> bool:
    a, b = first.resolve(), second.resolve()
    return a == b or _inside(a, b) or _inside(b, a)


def _validate_wipable_out(
    out: Path, dedicated: Path, *, flag: str = "--out"
) -> None:
    """Allow only the dedicated release dir or a new path under RELEASE_DIR."""
    resolved = out.resolve()
    release = RELEASE_DIR.resolve()
    if resolved == dedicated.resolve():
        return
    if resolved == release or not _inside(resolved, release):
        raise SystemExit(
            f"!!  {flag} must be {dedicated.resolve()} or a new subdirectory under "
            f"{release} -- it is wiped before packaging: {resolved}"
        )
    if resolved.exists():
        raise SystemExit(
            f"!!  {flag} already exists and is not the dedicated "
            f"{dedicated.resolve()} -- refusing to wipe it: {resolved}"
        )


def _validate_stamp_out(out: Path, pack_dir: Path) -> None:
    """Allow ``--stage stamp`` to write only under RELEASE_DIR without aliasing ``--pack-dir``."""
    resolved = out.resolve()
    release = RELEASE_DIR.resolve()
    if _paths_overlap(resolved, pack_dir):
        raise SystemExit(
            f"!!  --out must not equal or overlap --pack-dir "
            f"({pack_dir.resolve()}): {resolved}"
        )
    if resolved == NATIVE_DIR.resolve():
        return
    if resolved == release or not _inside(resolved, release):
        raise SystemExit(
            f"!!  --out must be {NATIVE_DIR.resolve()} or a subdirectory under "
            f"{release}: {resolved}"
        )


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Pack-and-Go and release-stamp the native SolidWorks release tree."
    )
    ap.add_argument(
        "--stage",
        choices=("all", "pack", "stamp", "assemble"),
        default="all",
        help="pipeline stage to run (default: all)",
    )
    ap.add_argument(
        "--tree",
        choices=STAMP_TREES,
        default=None,
        help="tree to stamp when --stage=stamp",
    )
    ap.add_argument(
        "--pack-dir",
        type=Path,
        default=PACK_DIR,
        help=f"Pack-and-Go directory (default: {PACK_DIR.relative_to(REPO_ROOT)})",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=NATIVE_DIR,
        help=f"prepared-tree directory (default: {NATIVE_DIR.relative_to(REPO_ROOT)})",
    )
    opts = ap.parse_args(argv)

    if opts.stage == "stamp" and opts.tree is None:
        ap.error("--tree is required when --stage=stamp")

    pack_dir = opts.pack_dir.resolve()
    out = opts.out.resolve()
    if opts.stage == "pack":
        _validate_wipable_out(pack_dir, PACK_DIR, flag="--pack-dir")
    elif opts.stage == "all":
        _validate_wipable_out(out, NATIVE_DIR, flag="--out")
    elif opts.stage == "stamp":
        _validate_stamp_out(out, pack_dir)

    # Advertise "package-native" as this process's telemetry resource (Aspire
    # "resource" column); fallback-only, so dodo's inherited OTEL_SERVICE_NAME wins
    # under the task and this self-labels a standalone run.
    _telemetry.set_service("package-native")
    span_attrs = {"stage": opts.stage, "out": out.name}
    if opts.tree is not None:
        span_attrs["tree"] = opts.tree
    with _telemetry.run_pipeline_span("package_native", **span_attrs) as root:
        _telemetry.info(
            f"packaging native release ({opts.stage}"
            + (f":{opts.tree}" if opts.tree else "")
            + f") -> {pack_dir if opts.stage == 'pack' else out}"
        )
        started = time.perf_counter()
        try:
            if opts.stage == "pack":
                result = package_pack(pack_dir)
            elif opts.stage == "stamp":
                result = package_stamp_tree(pack_dir, out, opts.tree)
            elif opts.stage == "assemble":
                result = assemble_native_package(pack_dir, out)
            else:
                result = package_native(out)
        except Exception as exc:
            # Mark the span ERROR before the early return, else the caught failure
            # would exit the span cleanly and trace as success.
            root.record_exception(exc)
            root.set_status(_telemetry.Status(_telemetry.StatusCode.ERROR, str(exc)))
            traceback.print_exc()
            return 1
        _telemetry.success(f"Done in {time.perf_counter() - started:.1f}s.")
        _telemetry.info(f"revision: {result['solidworks_revision']}")
        if "cad_revision" in result:
            _telemetry.info(f"stamped:  {result['cad_revision']}")
        _telemetry.info(f"tree:     {pack_dir if opts.stage == 'pack' else out}")
        return 0


if __name__ == "__main__":
    sys.exit(main())

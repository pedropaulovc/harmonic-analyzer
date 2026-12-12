r"""Pack-and-Go the native SolidWorks release tree (``package:release`` task).

Usage: ``uv run python cad\scripts\package_native.py [--out <dir>]``

Runs the release's only COM work so ``cut_release.py`` can publish off-seat.
Wipes and rebuilds ``<out>`` with ``solidworks/`` (deduped top-assembly and
drawing Pack-and-Go), ``slddrw/`` (per-drawing models), and
``native-package.json`` (SW revision, counts, repo-relative POSIX paths),
deleting transient zips. Requires an open 3DEXPERIENCE SolidWorks seat;
``_release_seat`` closes all docs and parks SolidWorks' cwd outside the
checkout on every exit (avoids ``PermissionError(13)`` / ``WinError 32``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import _seat_forensics
import _seat_session
from _check import log
from _paths import CAD_ROOT, OUT_SLDASM
from _drawing_registry import DRAWINGS

import _telemetry

REPO_ROOT = CAD_ROOT.parent
TOP_ASSEMBLY = "ha-harmonic-analyzer"
RELEASE_DIR = CAD_ROOT / "out" / "release"
# Default prepared-tree location; the whole directory is this task's cached output.
NATIVE_DIR = RELEASE_DIR / "native"
# Layout of the prepared tree. cut_release.py copies each directory into the
# bundle under its own bundle name (``slddrw/`` ships as ``drawings-with-models/``).
NATIVE_SUBDIR = "solidworks"
DRAWING_SUBDIR = "slddrw"
SIDECAR_NAME = "native-package.json"
SIDECAR_SCHEMA = 1
DRAWING_OUTPUTS = {drawing.name: drawing.outputs for drawing in DRAWINGS}

SW_DOC_ASSEMBLY = 2  # swDocumentTypes_e.swDocASSEMBLY
SW_DOC_DRAWING = 3  # swDocumentTypes_e.swDocDRAWING
SW_OPEN_SILENT = 1  # swOpenDocOptions_e.swOpenDocOptions_Silent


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

    mod = comtypes.client.GetModule(sldworks_type_library())
    sw = comtypes.client.GetActiveObject(
        "SldWorks.Application", interface=mod.ISldWorks
    )
    revision = sw.RevisionNumber()
    log(f"attached to SolidWorks, revision {revision}")
    return sw, revision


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
    _discard_open_documents(sw)
    log("discarded any open documents (clean session)")
    sw.OpenDoc6(str(source), doc_type, SW_OPEN_SILENT, "", 0, 0)
    log(f"opened {source.name}")

    active = sw.IActiveDoc2
    if active is None:
        raise RuntimeError(f"SolidWorks did not open {source}")
    active_path = Path(str(active.GetPathName())).resolve()
    if active_path != source.resolve():
        raise RuntimeError(
            f"active document {active_path} != Pack-and-Go source {source.resolve()}"
        )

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


# --------------------------------------------------------------------------- #
# Flat-archive merge (original-source identity decides every collision)
# --------------------------------------------------------------------------- #
def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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
    """Return a repo-relative POSIX path for ``native-package.json``.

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


def prepare_out(out: Path) -> None:
    """Wipe and recreate the prepared-tree directory.

    Regenerate-don't-repair: a rerun that inherited a member from a previous
    Pack-and-Go would publish a document this run never produced.
    """
    if out.exists():
        shutil.rmtree(out)
    (out / NATIVE_SUBDIR).mkdir(parents=True)
    (out / DRAWING_SUBDIR).mkdir(parents=True)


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


def write_sidecar(
    out: Path,
    revision: str,
    documents: tuple[Path, ...],
    drawings: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Write ``native-package.json``: every COM-derived fact the publisher needs.

    Paths are repo-relative POSIX (see the module docstring); ``native_files`` /
    ``drawing_files`` let the publisher prove the tree it restored from the remote
    cache is the tree this run produced.
    """
    native_dir = out / NATIVE_SUBDIR
    drawing_dir = out / DRAWING_SUBDIR
    package = {
        "schema": SIDECAR_SCHEMA,
        "solidworks_revision": revision,
        "packaged_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "out_dir": _repo_relative(out),
        "native_dir": _repo_relative(native_dir),
        "drawing_dir": _repo_relative(drawing_dir),
        "top_assembly": _repo_relative(OUT_SLDASM / f"{TOP_ASSEMBLY}.SLDASM"),
        "documents": len(documents),
        "top_assembly_sources": sorted(_repo_relative(path) for path in documents),
        "native_files": _file_count(native_dir),
        "drawing_files": _file_count(drawing_dir),
        "drawings": drawings,
    }
    sidecar = out / SIDECAR_NAME
    sidecar.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
    log(
        f"native package: {package['native_files']} files in {NATIVE_SUBDIR}/ "
        f"({package['documents']} referenced documents), "
        f"{package['drawing_files']} in {DRAWING_SUBDIR}/ for "
        f"{len(drawings)} drawings -> {sidecar.name}"
    )
    return package


def package_native(out: Path) -> dict[str, Any]:
    """Produce the whole prepared tree + sidecar under ``out``."""
    top = OUT_SLDASM / f"{TOP_ASSEMBLY}.SLDASM"
    if not top.exists():
        raise SystemExit(f"!!  {top} not built -- run doit first")
    if not DRAWING_OUTPUTS:
        raise SystemExit("!!  the drawing registry is empty -- nothing to package")

    prepare_out(out)
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    sw, revision = attach_solidworks()
    failed = False
    try:
        with _telemetry.span("package.top_assembly", document=top.name) as sp:
            documents = package_top_assembly(sw, out)
            sp.set_attribute("documents", len(documents))
        native_sources = _source_index(documents)
        drawings = package_drawings(sw, out, native_sources)
    except Exception:
        failed = True
        raise
    finally:
        try:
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
    return write_sidecar(out, revision, documents, drawings)


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(
        description="Pack-and-Go the native SolidWorks release tree."
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=NATIVE_DIR,
        help=f"prepared-tree directory (default: {NATIVE_DIR.relative_to(REPO_ROOT)})",
    )
    opts = ap.parse_args()

    out = opts.out.resolve()
    # prepare_out() runs rmtree on this path, so repo containment alone is not
    # safe (`--out .` or `--out cad/out` would wipe sources or build outputs).
    # Allow only NATIVE_DIR or a new path under RELEASE_DIR.
    native = NATIVE_DIR.resolve()
    release = RELEASE_DIR.resolve()
    if out != native:
        try:
            out.relative_to(release)
        except ValueError:
            raise SystemExit(
                f"!!  --out must be {native} or a new path under {release} -- "
                f"it is wiped before packaging: {out}"
            ) from None
        if out.exists():
            raise SystemExit(
                f"!!  --out already exists and is not the dedicated "
                f"{native} -- refusing to wipe it: {out}"
            )

    # Advertise "package-native" as this process's telemetry resource (Aspire
    # "resource" column); fallback-only, so dodo's inherited OTEL_SERVICE_NAME wins
    # under the task and this self-labels a standalone run.
    _telemetry.set_service("package-native")
    # run_pipeline_span extracts the TRACEPARENT dodo._run injected (under
    # `doit package:release`), so this COM work continues the doit task span
    # instead of tracing detached.
    with _telemetry.run_pipeline_span("package_native", out=out.name) as root:
        _telemetry.info(f"packaging the native release tree into {out}")
        started = time.perf_counter()
        try:
            package = package_native(out)
        except Exception as exc:
            # Mark the span ERROR before the early return, else the caught failure
            # would exit the span cleanly and trace as success.
            root.record_exception(exc)
            root.set_status(_telemetry.Status(_telemetry.StatusCode.ERROR, str(exc)))
            traceback.print_exc()
            return 1
        _telemetry.success(f"Done in {time.perf_counter() - started:.1f}s.")
        _telemetry.info(f"revision: {package['solidworks_revision']}")
        _telemetry.info(f"tree:     {out}")
        return 0


if __name__ == "__main__":
    sys.exit(main())

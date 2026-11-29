r"""Cut a tagged release of the harmonic-analyzer and attach its CAD bundle.

doit task: ``release`` (opt-in) -- ``doit release -- [vNN] [--draft]``
forwards args here. Runnable standalone too.


The repository is source-of-truth: ``.SLDPRT/.SLDASM`` are gitignored build
artefacts (Part E). A *release* is therefore the one place a binary snapshot is
published -- a git tag pins the exact source state, and a SolidWorks Pack-and-Go
zip (the top assembly + every referenced part, flattened) is attached to the
matching GitHub release so a consumer can open the model without rebuilding.

What it does, in order:

  1. Resolve the version (``vNN``): explicit positional, or increment the latest
     compact release tag (``v31`` -> ``v32``), and require
     ``cad/config/release.yaml`` to reserve that same CAD Revision.
  2. Pre-flight: tag must not already exist; the committed tree must be clean
     (``--allow-dirty`` to override); ha-harmonic-analyzer.SLDASM must be built.
  3. Stage the bundle. This script opens NO SolidWorks document and needs NO
     seat: ``package_native.py`` (doit task ``package:release``, dispatchable to
     the farm) already ran every Pack-and-Go and left a PREPARED native tree
     under ``cad/out/release/native/`` -- ``solidworks/`` + ``slddrw/`` plus
     ``native-package.json``, the sidecar carrying every COM-derived fact (the
     SolidWorks revision, the referenced-document count, the per-drawing
     members). Here those directories are COPIED in (the second one renamed to
     ``drawings-with-models/``), and the complete
     recipe-keyed neutral set produced by the prerequisite ``export`` task is
     validated and staged: AP214 STEP for parts, declared shared purchased members
     and feature configurations; fine binary STL for parts and scene configurations;
     and the build-owned isometric PNGs. Also copies the millimetre
     scene graph (``cad/out/boxes/ha-harmonic-analyzer.json`` from export_models.py)
     so the comparison gallery renders from the bundle with no SolidWorks.
     The independently produced feature bundles are checked for the same face
     labels and patch counts as the full STEPs, then copied intact under
     ``features/<stem>/`` with their own digest-bound adjacent STEP.
     Every DXF a drawing note names by bundle path (``_release_artwork``, e.g.
     ``pdf/fr-nameplate-outline.dxf``) is copied from its tracked source to that
     path, beside the PDFs; an unresolved or ambiguous name fails the cut.
     Everything is staged and zipped into ONE bundle
     ``cad/out/release/harmonic-analyzer-<version>.zip`` (``solidworks/`` native +
     ``drawings-with-models/`` + ``step/`` + ``stl/`` + ``gltf/`` + ``boxes/`` +
     ``png/`` + ``pdf/`` + ``diff/`` + ``features/`` + ``travelers/`` + ``nc/``).
     Records the SW revision. ``travelers/`` holds each enrolled part's hobby prechips
     traveler printed to ``<slug>-traveler.pdf`` by its ``prechips:<stem>``
     task, beside it ``shop-standing-instructions.pdf`` (the shop's standing
     instructions, common to every traveler) by ``prechips:standing``, and
     ``nc/<stem>/`` each enrolled part's NC programs, cycle times and
     CAM manifest posted by its ``cam:<stem>`` task; a missing one fails the cut.
     (Build logs ship as a SEPARATE logs asset, not in this zip.)
  4. diff: render the changed-parts highlight (this staged bundle vs the previous
     published compact release, fetched from GitHub; a draft, prerelease or
     orphan tag is never a baseline) into ``stage/diff`` so it ships in the zip.
     Separately compare all drawing PDF pages with that same release and write
     ``harmonic-analyzer-<version>-drawing-diff.zip`` beside the
     CAD bundle, including a browsable index and machine-readable summary even
     when no drawing changes remain after BUILD/REV stamp normalization.
  5. Before publication, regenerate every README-generated picture from the
     versioned staged bundle into an untracked temporary directory, and validate
     and stage the ``release.yaml`` next-revision update.
     Missing images, PDF sheets, or rendering tools fail before any tag/push.
     Requires the project's meshprobe/PDFium dependencies and Blender >= 5.2;
     no local COM is used.
  6. git: annotated tag at HEAD, pushed to origin.
  7. gh: create the GitHub release for the tag (auto-generated notes header + our
     provenance block + an inline changed-parts gallery) and upload the bundle,
     the drawing-diff ZIP, the 3D diff PNGs, and a LOGS asset -- the per-task build
     logs (``cad/out/logs``, teed by dodo.py) plus this run's ``*-release.log``,
     zipped into ``<top>-<version>-logs.zip`` when there are several (a lone log
     goes up as-is). ``--no-publish`` reads the previous release and prepares
     everything but does not tag/push, upload assets, or change tracked images/revision.
  8. Only after successful publication, install the prepared README images and
     next-revision updates. The release agent must put those revisions and images
     into one generated-only follow-up PR before the next release; that narrowly
     scoped PR is exempt from regular review and may merge immediately.
     Executable code, README prose, and
     release-process changes still require normal review. A failed post-publication
     install reports the published version and exact manual recovery command.

Run (no SolidWorks needed -- but ``doit package:release`` must have produced
``cad/out/release/native/`` first, on a seat or on a farm worker):

    uv run python cad\scripts\cut_release.py [vNN] [--allow-dirty] [--draft]

``--draft`` makes the GitHub release a draft (asset uploaded, not published).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from _check import log
from _paths import CAD_ROOT, OUT_SLDASM
import _cam_programs
import _config
from _buildgraph import module_deps_of, script_for
from _drawing_registry import DRAWINGS
from _process_plans import (
    TRAVELER_STEMS,
    part_stems,
    shop_files,
    traveler_pdf_name,
    traveler_pdf_paths,
)
from prechips_traveler import STANDING_STEM, standing_paths
from _release_artwork import ARTWORK_DIR, NOTED_ARTWORK
from _release_drawing_diff import extract_release_pdfs, previous_published_release
from export_models import stage_release_neutral
from features_bound import stage_bound_features

import _telemetry
import trim_renders

REPO_ROOT = CAD_ROOT.parent
PROJECT_SLUG = "harmonic-analyzer"
TOP_ASSEMBLY = "ha-harmonic-analyzer"
RELEASE_DIR = CAD_ROOT / "out" / "release"
# Per-task build/verify logs teed by dodo.py:_run (part-*, assembly-*, verify-*,
# check-*). Shipped as a SEPARATE GitHub-release LOGS asset (zipped together with
# this script's own *-release.log when there are several) -- see _logs_asset. Kept
# OUT of the main CAD bundle so they aren't buried in a 100s-of-MB zip.
LOGS_DIR = CAD_ROOT / "out" / "logs"
# Geometry-diff renderer (offscreen pyvista, isolated PEP-723 deps via `uv run`):
# highlights parts whose geometry changed vs the previous release. No SolidWorks.
RENDER_DIFF = CAD_ROOT / "comparisons" / "tools" / "render_diff.py"
# export_models.py render cache: the millimetre scene graph (component transforms
# + per-config mesh keys + colours) that lets a consumer render the bundle with
# cad/comparisons/tools/render_offline.py without SolidWorks.
SCENE_JSON = CAD_ROOT / "out" / "boxes" / f"{TOP_ASSEMBLY}.json"
DRAWING_OUTPUTS = {drawing.name: drawing.outputs for drawing in DRAWINGS}

# Comparison gallery (reference-photo overlays). PRODUCED BY THE ``gallery`` TASK
# (`export_models.py --comparisons`: a SolidWorks-free offline Blender render off
# the stable STLs, which `release` depends on); this module only STAGES the
# result into the bundle's ``cad/comparisons/`` so each release ships an up-to-date
# showcase. The DERIVED refs/renders/composites/scores/index are gitignored +
# regenerable (nothing tracked is touched); the manifest (pose/align source of
# truth) and ATTRIBUTION.md (CC BY credits for the shipped reference imagery) ride
# along so the downloaded bundle is standalone + compliant.
COMPARISONS_DIR = CAD_ROOT / "comparisons"
_GALLERY_STAGE = (
    "ref",
    "render",
    "composite",
    "scores.json",
    "index.html",
    "manifest.json",
    "ATTRIBUTION.md",
)
_VERSION_RE = re.compile(r"^v([1-9]\d*)$")
RELEASE_VERSION_FILE = (CAD_ROOT / "config" / "release.yaml").resolve()

# The prepared native tree + sidecar produced by cad/scripts/package_native.py
# (doit task ``package:release``) -- the release's ONLY SolidWorks work, which is
# why it lives in its own task: it can be dispatched to a farm worker while this
# publisher runs on a machine with no seat. ``PurePosixPath`` everywhere below:
# every path in the sidecar is repo-relative POSIX, written on a worker and read
# here.
NATIVE_PACKAGE_DIR = RELEASE_DIR / "native"
NATIVE_PACKAGE_FILE = NATIVE_PACKAGE_DIR / "native-package.json"
NATIVE_PACKAGE_SCHEMA = 1
_NATIVE_PACKAGE_FIX = "uv run python -m doit package:release"

# Stage-relative bundle directories for the prepared tree's two halves. The
# prepared tree keeps package_native.py's own names (they are part of the cached
# ``package:release`` output); the bundle names its directories here. The
# drawing half holds each drawing beside every part and assembly it references,
# not only ``.SLDDRW`` files, so it ships under a neutral name (#727).
NATIVE_BUNDLE_DIR = "solidworks"
DRAWING_BUNDLE_DIR = "drawings-with-models"


# --------------------------------------------------------------------------- #
# git / gh helpers (plain subprocess -- no SolidWorks involvement)
# --------------------------------------------------------------------------- #
def _git(*args: str, check_rc: bool = True) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    if check_rc and proc.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _gh(*args: str) -> str:
    proc = subprocess.run(
        ["gh", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    if proc.returncode:
        raise RuntimeError(f"gh {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _existing_tags() -> list[int]:
    raw = _git("tag", "--list", "v*").splitlines()
    out: list[int] = []
    for line in raw:
        m = _VERSION_RE.match(line.strip())
        if m:
            out.append(int(m[1]))
    return sorted(out)


def resolve_version(explicit: str | None) -> str:
    """Validate an explicit compact tag, or increment the latest one."""
    if explicit is not None:
        if not _VERSION_RE.match(explicit):
            raise SystemExit(f"!!  version must look like vNN, got {explicit!r}")
        return explicit

    tags = _existing_tags()
    if not tags:
        return "v1"
    return f"v{tags[-1] + 1}"


def configured_revision() -> str:
    """Return the tracked CAD revision reserved for the next release."""
    value = _config.release_revision()
    if not _VERSION_RE.fullmatch(value):
        raise RuntimeError(f"invalid configured CAD revision: {value!r}")
    return value


def require_configured_revision(version: str) -> None:
    """Ensure the release tag matches the revision stamped into native CAD."""
    expected = configured_revision()
    if expected != version:
        raise SystemExit(
            f"!!  release {version} does not match configured CAD Revision {expected}; "
            "update cad/config/release.yaml and rebuild the CAD before cutting it"
        )


class _PreparedRevisionAdvance:
    """Validated revision writes held until the release is published."""

    def __init__(
        self, updates: list[tuple[Path, Path]], next_version: str
    ) -> None:
        self.updates = updates
        self.next_version = next_version

    def commit(self) -> str:
        """Install in order; individual replacements are atomic, the set is not."""
        installed: list[Path] = []
        for source, temporary in self.updates:
            try:
                os.replace(temporary, source)
            except OSError as exc:
                raise RuntimeError(
                    f"partial revision install: installed "
                    f"{', '.join(map(str, installed)) or '(none)'}; "
                    f"could not install {source} at {self.next_version}: {exc}"
                ) from exc
            installed.append(source)
        return self.next_version

    def discard(self) -> None:
        """Remove all remaining temporary files, including after a partial install."""
        for _source, temporary in self.updates:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def prepare_configured_revision_advance(version: str) -> _PreparedRevisionAdvance:
    """Stage the release.yaml next_revision bump until publication succeeds."""
    require_configured_revision(version)
    next_version = f"v{int(version[1:]) + 1}"
    sources = [RELEASE_VERSION_FILE]
    updates: list[tuple[Path, Path]] = []
    prepared = _PreparedRevisionAdvance(updates, next_version)
    try:
        for source in sources:
            text = source.read_bytes().decode("utf-8")
            updated, count = re.subn(
                rf"(?m)^([ \t]*next_revision:[ \t]*){re.escape(version)}"
                r"([ \t]*(?:#[^\r\n]*)?\r?)$",
                rf"\g<1>{next_version}\g<2>",
                text,
            )
            field = "next_revision"
            if count != 1:
                raise RuntimeError(
                    f"expected exactly one {field} = {version} line in {source}; "
                    f"found {count}"
                )
            with tempfile.NamedTemporaryFile(
                "wb",
                dir=source.parent,
                prefix=f".{source.name}.",
                suffix=".tmp",
                delete=False,
            ) as target:
                updates.append((source, Path(target.name)))
                target.write(updated.encode("utf-8"))
                target.flush()
                os.fsync(target.fileno())
    except Exception as exc:
        prepared.discard()
        if isinstance(exc, OSError):
            raise RuntimeError(
                f"could not prepare revision update in {source}: {exc}"
            ) from exc
        raise
    return prepared


def advance_configured_revision(version: str) -> str:
    """Advance the tracked next-release revision after a published release."""
    prepared = prepare_configured_revision_advance(version)
    try:
        return prepared.commit()
    finally:
        prepared.discard()


def _repo_slug() -> str:
    """``owner/repo`` from the origin remote, for building asset URLs."""
    url = _git("config", "--get", "remote.origin.url", check_rc=False)
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url or "")
    return m.group(1) if m else f"pedropaulovc/{PROJECT_SLUG}"


def render_diff(stage: Path, prev_tag: str) -> dict[str, Any]:
    """Render the changed-parts diff (this staged bundle vs the previous release).

    Runs ``cad/comparisons/tools/render_diff.py`` via ``uv run`` (isolated deps): the
    NEW side is this on-disk stage (the release isn't published yet), the OLD side
    is the previous release fetched from GitHub over HTTP ranges. Writes PNGs +
    ``diff_summary.json`` into ``stage/diff`` so they ride inside the bundle zip.
    FATAL: any render error (non-zero exit or missing summary) raises so the
    release is blocked rather than shipping with an empty/absent diff. The diff is
    only skipped *upstream* (caller passes no ``prev_tag``) for the first release.
    """
    diff_dir = stage / "diff"
    summary = diff_dir / "diff_summary.json"
    log(f"rendering changed-parts diff vs {prev_tag} ...")
    # Stream the renderer's stdout line-by-line: the geometry verify (a
    # brute-force Hausdorff per changed mesh) and the per-view render take
    # minutes, so capturing-and-swallowing left the release looking hung.
    proc = subprocess.Popen(
        [
            "uv",
            "run",
            str(RENDER_DIFF),
            "--old-release",
            prev_tag,
            "--new-local",
            str(stage),
            "--out",
            str(diff_dir),
            "--summary-json",
            str(summary),
        ],
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    tail: list[str] = []
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.rstrip()
        log(f"    diff| {line}")
        tail.append(line)
        if len(tail) > 50:
            del tail[0]
    if proc.wait() != 0 or not summary.exists():
        raise RuntimeError(
            f"diff render FAILED (release blocked): {' / '.join(tail)[-400:]}"
        )
    data = json.loads(summary.read_text(encoding="utf-8"))
    data["prev"] = prev_tag
    data["image_paths"] = [diff_dir / n for n in data.get("images", [])]
    log(
        f"diff render: {len(data.get('changed_parts', []))} changed parts, "
        f"{len(data['image_paths'])} views"
    )
    return data


def stage_comparisons(stage: Path) -> dict[str, Any]:
    """Stage the comparison gallery -- PRODUCED BY THE ``gallery`` TASK -- into the
    bundle (``stage/comparisons``), so each release ships an up-to-date "this
    model vs Michelson's ch30 photos" showcase.

    The gallery is refreshed upstream by ``export_models.py --comparisons`` (the
    SolidWorks-free ``gallery`` task: an offline Blender render off the stable
    STLs); here we only COPY the result in. Every gallery output is gitignored +
    regenerable (reference crops included -- re-derived from the pinned
    ``references`` submodule), so nothing TRACKED is staged and the tagged tree
    stays clean.

    Fail loud, NOT best-effort: ``release`` depends on ``gallery``, which exits
    non-zero on any render/composite/scoring fault, so by the time we stage there
    is no legitimate path to a missing, incomplete or stale gallery -- warning and
    shipping anyway would hide a pipeline bug and publish a stale showcase.
    """
    with _telemetry.span("release.comparisons") as sp:
        scores_file = COMPARISONS_DIR / "scores.json"
        # COMPLETE and CURRENT, or the release stops here. A partial gallery
        # (render_offline succeeded but gallery.py/composite died, or an
        # interrupted run left renders without index.html) must not ship: the
        # notes point users at index.html and the reveal slider needs every
        # overlay. Validate the full per-manifest file set + a parseable
        # scores.json covering every pair.
        manifest = json.loads(
            (COMPARISONS_DIR / "manifest.json").read_text(encoding="utf-8")
        )
        ids = [p["id"] for p in manifest["pairs"]]
        required = [COMPARISONS_DIR / "index.html", scores_file]
        for pid in ids:
            required += [
                COMPARISONS_DIR / "render" / f"{pid}.jpg",
                COMPARISONS_DIR / "composite" / f"{pid}_cad.jpg",
                COMPARISONS_DIR / "composite" / f"{pid}_blend.jpg",
                COMPARISONS_DIR / "ref" / f"{pid}.jpg",
            ]
        missing = [
            str(p.relative_to(COMPARISONS_DIR)) for p in required if not p.exists()
        ]
        scores: dict[str, Any] = {}
        if scores_file.exists():
            try:
                scores = json.loads(scores_file.read_text(encoding="utf-8"))
            except ValueError:
                missing.append("scores.json (unparseable)")
        missing += [f"scores.json[{pid}]" for pid in ids if pid not in scores]
        if missing:
            _telemetry.event(
                "comparisons.skipped",
                reason=f"incomplete: {', '.join(missing[:8])}"[:200],
            )
            sp.set_attribute("staged", False)
            raise SystemExit(
                f"!!  comparison gallery absent/incomplete -- {len(missing)} "
                f"missing, e.g. {', '.join(missing[:4])}; the `gallery` task "
                "owns it and fails loud, so this means it never ran (or its "
                "output was deleted) -- regenerate it with "
                "`uv run python -m doit gallery`"
            )

        # Honesty guard: a gallery older than the exported scene graph OR the
        # manifest does not reflect this release (a pose/align/crop edit landed
        # after the last refresh, or the geometry was re-exported since), and a
        # stale showcase is exactly what a release must never publish.
        if scores_file.stat().st_mtime < max(
            SCENE_JSON.stat().st_mtime,
            (COMPARISONS_DIR / "manifest.json").stat().st_mtime,
        ):
            sp.set_attribute("stale", True)
            raise SystemExit(
                "!!  comparison gallery is OLDER than the exported scene graph or "
                "the manifest -- it does not reflect this release's "
                "geometry/poses; refresh it with `uv run python -m doit gallery`"
            )

        dst = stage / "comparisons"
        dst.mkdir(exist_ok=True)
        staged = 0
        for name in _GALLERY_STAGE:
            src = COMPARISONS_DIR / name
            if not src.exists():
                continue
            if src.is_dir():
                shutil.copytree(src, dst / name, dirs_exist_ok=True)
                staged += sum(1 for p in (dst / name).rglob("*") if p.is_file())
            else:
                shutil.copy2(src, dst / name)
                staged += 1

        vals = [v for v in scores.values() if isinstance(v, (int, float))]
        facts = {
            "pairs": len(scores),
            "mean_score": round(sum(vals) / len(vals), 1) if vals else None,
            "files": staged,
        }
        sp.set_attribute("staged", True)
        sp.set_attribute("pairs", facts["pairs"])
        log(
            f"comparison gallery: staged {facts['pairs']} pairs"
            + (f" (mean RMS score {facts['mean_score']})" if vals else "")
            + f", {staged} files"
        )
        return facts


def preflight(version: str, allow_dirty: bool) -> None:
    """Fail fast on configured revision drift or an existing tag before staging."""
    require_configured_revision(version)
    if _git("tag", "--list", version):
        raise SystemExit(f"!!  tag {version} already exists -- pick another version")

    # Only the COMMITTED state matters for what a tag pins; cad/out artefacts are
    # gitignored, so --untracked-files=no keeps the build outputs from tripping it.
    dirty = _git("status", "--porcelain", "--untracked-files=no")
    if dirty and not allow_dirty:
        raise SystemExit(
            "!!  working tree has uncommitted changes -- commit first (or "
            f"--allow-dirty):\n{dirty}"
        )

    top = OUT_SLDASM / f"{TOP_ASSEMBLY}.SLDASM"
    if not top.exists():
        raise SystemExit(f"!!  {top} not built -- run doit first")

    # The bundle ships the render-cache scene graph; it must exist, be in the
    # post-normalization millimetre units (so it pairs with the mm STLs), and be
    # no older than the assembly it describes.
    if not SCENE_JSON.exists():
        raise SystemExit(f"!!  {SCENE_JSON} missing -- run export_models.py first")
    scene = json.loads(SCENE_JSON.read_text(encoding="utf-8"))
    if scene.get("unit") != "mm":
        raise SystemExit(
            f"!!  {SCENE_JSON.name} unit={scene.get('unit')!r}, expected 'mm' -- "
            "re-run export_models.py (post mm-normalization)"
        )
    if SCENE_JSON.stat().st_mtime < top.stat().st_mtime:
        raise SystemExit(
            f"!!  {SCENE_JSON.name} older than {top.name} -- re-run export_models.py"
        )


# --------------------------------------------------------------------------- #
# Prepared native tree (produced on the COM seat by package_native.py)
# --------------------------------------------------------------------------- #
def load_native_package() -> dict[str, Any]:
    """Read ``native-package.json`` -- the COM-derived facts this publisher cannot
    obtain itself, because it runs on a machine with no SolidWorks seat.

    Written by ``cad/scripts/package_native.py`` beside the prepared tree it
    describes; every path inside is repo-relative POSIX, so a sidecar produced on
    a farm worker reads correctly here.
    """
    if not NATIVE_PACKAGE_FILE.is_file():
        raise SystemExit(
            f"!!  {NATIVE_PACKAGE_FILE} missing -- the native Pack-and-Go tree is "
            f"the release's only SolidWorks work and it runs as its own task; "
            f"produce it with `{_NATIVE_PACKAGE_FIX}`"
        )
    package = json.loads(NATIVE_PACKAGE_FILE.read_text(encoding="utf-8"))
    schema = package.get("schema")
    if schema != NATIVE_PACKAGE_SCHEMA:
        raise SystemExit(
            f"!!  {NATIVE_PACKAGE_FILE} has schema={schema!r}, expected "
            f"{NATIVE_PACKAGE_SCHEMA} -- regenerate it with "
            f"`{_NATIVE_PACKAGE_FIX}`"
        )
    log(
        f"native package: {package['documents']} referenced documents, "
        f"SolidWorks revision {package['solidworks_revision']} "
        f"(packaged {package['packaged_utc']})"
    )
    return package


def _copy_prepared(
    stage: Path, package: dict[str, Any], dir_key: str, count_key: str, bundle_dir: str
) -> Path:
    """Copy one prepared directory into the stage as ``bundle_dir``.

    The bundle names its own directories, so renaming one changes this copy
    only, never the cached ``package:release`` tree. The recorded file count is
    the guard that the tree restored from the remote cache is whole.
    """
    source = REPO_ROOT / package[dir_key]
    if not source.is_dir():
        raise SystemExit(
            f"!!  prepared native directory missing: {source} -- regenerate the "
            f"tree with `{_NATIVE_PACKAGE_FIX}`"
        )
    target = stage / bundle_dir
    shutil.copytree(source, target)
    staged = sum(1 for path in target.iterdir() if path.is_file())
    if staged != package[count_key]:
        raise RuntimeError(
            f"prepared native directory {source} holds {staged} files, "
            f"{NATIVE_PACKAGE_FILE.name} recorded {package[count_key]} -- "
            f"regenerate the tree with `{_NATIVE_PACKAGE_FIX}`"
        )
    return target


def stage_native(stage: Path, package: dict[str, Any]) -> dict[str, str]:
    """Stage the prepared native tree and return the drawings' staged paths.

    COM-free by construction: ``package_native.py`` already ran the top assembly's
    Pack-and-Go, every drawing's Pack-and-Go and the merge/dedup between them.
    """
    _copy_prepared(stage, package, "native_dir", "native_files", NATIVE_BUNDLE_DIR)
    _copy_prepared(stage, package, "drawing_dir", "drawing_files", DRAWING_BUNDLE_DIR)

    staged: dict[str, str] = {}
    for drawing_name, entry in package["drawings"].items():
        for fact, member_key, dir_key, bundle_dir in (
            ("solidworks_slddrw", "native_slddrw", "native_dir", NATIVE_BUNDLE_DIR),
            ("slddrw", "portable_slddrw", "drawing_dir", DRAWING_BUNDLE_DIR),
        ):
            relative = PurePosixPath(bundle_dir) / PurePosixPath(
                entry[member_key]
            ).relative_to(package[dir_key])
            member = stage / relative
            if not member.is_file() or member.stat().st_size == 0:
                raise RuntimeError(
                    f"prepared native tree is missing the {drawing_name} member "
                    f"{relative}; regenerate it with `{_NATIVE_PACKAGE_FIX}`"
                )
            staged[f"{drawing_name}:{fact}"] = relative.as_posix()
    log(
        f"native tree: staged {package['native_files']} native files + "
        f"{package['drawing_files']} drawing files for "
        f"{len(package['drawings'])} drawings"
    )
    return staged


# --------------------------------------------------------------------------- #
# Provenance manifest (ships INSIDE the zip)
# --------------------------------------------------------------------------- #
def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dirty_paths(porcelain: str) -> list[str]:
    """Paths from ``git status --porcelain`` output. Splits on the 2-col status
    field rather than slicing fixed columns: ``_git`` strips its output, so the
    first line loses its leading status space and a column slice would clip a char.
    (Paths with spaces are git-quoted; the model has none, so maxsplit=1 is safe.)
    """
    rows = (ln.split(maxsplit=1) for ln in porcelain.splitlines())
    return [parts[1] for parts in rows if len(parts) == 2]


def _git_provenance(version: str) -> dict[str, Any]:
    """Exact source identity of this build. ``tree_clean`` is the load-bearing
    field: when True the tag pins the precise bytes that produced the bundle; the
    dirty file list is recorded (not hidden) when a build is cut with --allow-dirty
    so a consumer can see the build did not come from a pristine checkout.
    """
    dirty = _git("status", "--porcelain", "--untracked-files=no", check_rc=False)
    remote = _git("config", "--get", "remote.origin.url", check_rc=False)
    return {
        "commit": _git("rev-parse", "HEAD"),
        "commit_short": _git("rev-parse", "--short", "HEAD"),
        "describe": _git("describe", "--tags", "--always", "--dirty", check_rc=False),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD", check_rc=False),
        "remote": remote.removesuffix(".git"),
        "commit_utc": _git("show", "-s", "--format=%cI", "HEAD", check_rc=False),
        "subject": _git("show", "-s", "--format=%s", "HEAD", check_rc=False),
        "tag": version,
        "tree_clean": not dirty,
        "dirty_files": _dirty_paths(dirty),
    }


def write_provenance(
    stage: Path, version: str, revision: str, facts: dict[str, Any]
) -> dict[str, Any]:
    """Write ``SHA256SUMS.txt`` + ``PROVENANCE.json`` into the stage so they ride
    inside the release zip. The manifest hashes every *other* shipped file (the two
    provenance files exclude themselves -- self-reference is impossible); the JSON
    then pins the manifest's own hash as the single root-of-trust a verifier checks.
    """
    diff = facts.get("diff") or {}
    prov = {
        "schema": f"{PROJECT_SLUG}/provenance@1",
        "release": {
            "version": version,
            "previous": diff.get("prev"),
            "build_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        "git": _git_provenance(version),
        "toolchain": {
            "solidworks_revision": revision,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "builder": (
                f"{_git('config', '--get', 'user.name', check_rc=False)} "
                f"<{_git('config', '--get', 'user.email', check_rc=False)}>"
            ),
            "entrypoint": "doit release",
        },
        "model": {
            "documents": facts.get("documents"),
            "native_documents": facts.get("native_documents"),
            "parts": facts.get("parts"),
            "assemblies": facts.get("assemblies"),
            "config_meshes": facts.get("config_meshes"),
            "solidworks_files": facts.get("solidworks_files"),
            "changed_vs_previous": diff.get("changed_meshes", {}),
        },
    }

    # SHA256SUMS over every staged file except the two provenance files themselves.
    manifest = stage / "SHA256SUMS.txt"
    prov_json = stage / "PROVENANCE.json"
    files = sorted(
        p for p in stage.rglob("*") if p.is_file() and p not in (manifest, prov_json)
    )
    lines = [f"{_sha256(p)}  {p.relative_to(stage).as_posix()}" for p in files]
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")

    prov["integrity"] = {
        "manifest": manifest.name,
        "manifest_sha256": _sha256(manifest),
        "file_count": len(files),
        "algorithm": "sha256",
    }
    prov_json.write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    log(
        f"provenance: commit {prov['git']['commit_short']} "
        f"(tree {'clean' if prov['git']['tree_clean'] else 'DIRTY'}), "
        f"{prov['integrity']['file_count']} files hashed"
    )
    return prov


# --------------------------------------------------------------------------- #
# Bundle assembly (single zip)
# --------------------------------------------------------------------------- #
def stage_drawings(stage: Path) -> dict[str, str]:
    """Copy required manufacturing drawings into their release directories."""
    staged: dict[str, str] = {}
    for drawing_name, outputs in DRAWING_OUTPUTS.items():
        for kind, source in outputs.items():
            if kind == "slddrw":
                continue
            if not source.is_file() or source.stat().st_size == 0:
                raise RuntimeError(f"required drawing output is missing: {source}")
            destination_dir = stage / kind
            destination_dir.mkdir(parents=True, exist_ok=True)
            destination = destination_dir / source.name
            shutil.copy2(source, destination)
            staged[f"{drawing_name}:{kind}"] = str(
                destination.relative_to(stage)
            ).replace("\\", "/")
    return staged


def _traveler_part_count(staged: list[str]) -> int:
    """Parts with a staged traveler: a family's shared sheet is no part's
    own, each of its placeholders is one part's, and the shop's standing page
    is no part's."""
    shared = {
        f"travelers/{traveler_pdf_name(stem)}"
        for stem in TRAVELER_STEMS
        if part_stems(stem) != (stem,)
    }
    shared.add(f"travelers/{standing_paths()[1].name}")
    return len(set(staged) - shared)


def _nc_part_count(staged: list[str]) -> int:
    """Parts with staged NC programs: a family's one ``nc/<family stem>/``
    counts each part it serves."""
    return sum(len(part_stems(stem)) for stem in {path.split("/")[1] for path in staged})


def stage_travelers(stage: Path) -> list[str]:
    """Copy each enrolled plan's hobby traveler PDF to ``travelers/<slug>-traveler.pdf``.

    A family plan (one plan for several parts) ships its shared sheet once,
    under the family's slug, and beside it each part's one-page placeholder
    under the part's own ``<part slug>-traveler.pdf``, which points to the
    shared one: every enrolled part has a PDF under its name.

    The PDFs are the outputs of ``prechips:<stem>``. A full ``doit release``
    runs those tasks first, but ``doit -s release`` does not, so a missing,
    empty or stale PDF fails the cut: stale means older than a
    ``features/<part>/features.toml`` it was rendered from, the plan's own
    part's or any of a family's (the same mtime refusal ``stage_comparisons``
    applies to the gallery).

    With any traveler staged, the shop's standing instructions page, the
    output of ``prechips:standing``, ships beside them as
    ``travelers/shop-standing-instructions.pdf``; a missing, empty or stale
    one (older than a ``cad/process/shop/*.toml`` file) fails the cut too.
    """
    from export_features import bundle_paths

    out = CAD_ROOT / "out"
    destination_dir = stage / "travelers"
    staged: list[str] = []
    for stem in TRAVELER_STEMS:
        rerun = f"run `doit -s prechips:{stem}`"
        manifests = [bundle_paths(part, out)[0] for part in part_stems(stem)]
        for source in traveler_pdf_paths(stem, out):
            if not source.is_file() or source.stat().st_size == 0:
                raise RuntimeError(f"required traveler is missing: {source} ({rerun})")
            for manifest in manifests:
                if not manifest.is_file():
                    raise RuntimeError(
                        f"traveler {source.name} has no feature manifest at {manifest}"
                    )
                if source.stat().st_mtime < manifest.stat().st_mtime:
                    raise RuntimeError(
                        f"traveler is stale: {source} is older than its manifest "
                        f"{manifest} ({rerun})"
                    )
            destination_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination_dir / source.name)
            staged.append(f"travelers/{source.name}")
    if staged:
        source = standing_paths(out)[1]
        rerun = f"run `doit -s prechips:{STANDING_STEM}`"
        if not source.is_file() or source.stat().st_size == 0:
            raise RuntimeError(f"required traveler is missing: {source} ({rerun})")
        for shop in shop_files():
            if source.stat().st_mtime < shop.stat().st_mtime:
                raise RuntimeError(
                    f"traveler is stale: {source} is older than its shop file {shop} ({rerun})"
                )
        shutil.copy2(source, destination_dir / source.name)
        staged.append(f"travelers/{source.name}")
    return staged


def stage_nc_programs(stage: Path) -> list[str]:
    """Copy each enrolled part's ``cam:<stem>`` outputs to ``nc/<stem>/``: every
    program's ``.nc``, ``cycle_times.json`` and the CAM ``manifest.json``. A
    family's programs (one recipe for several parts) ship once, under the
    family's ``nc/<family stem>/``, with the one manifest that binds every
    part's feature bundle.

    A full ``doit release`` runs those tasks first, but ``doit -s release`` does
    not, so a missing or empty output fails the cut, and so does a stale set:
    the CAM manifest must record exactly the current SHA-256 of every input
    ``_cam_programs.cam_inputs`` names (the feature bundle's ``features.toml``
    and STEP, the part's ``plan.toml``, each ``cad/process/shop/`` file, the recipe and the
    FreeCAD runtime), each program's current bytes and the current
    ``cycle_times.json``. A plan or shop edit since the post would otherwise
    ship programs beside a traveler rendered from the newer plan.
    """
    out = CAD_ROOT / "out"
    staged: list[str] = []
    for stem in _cam_programs.CAM_STEMS:
        rerun = f"run `doit -s cam:{stem}`"
        outputs = _cam_programs.cam_outputs(stem, out)
        for source in outputs:
            if not source.is_file() or source.stat().st_size == 0:
                raise RuntimeError(f"required NC output is missing: {source} ({rerun})")
        manifest_path = _cam_programs.nc_dir(stem, out) / _cam_programs.MANIFEST_NAME
        recorded = json.loads(manifest_path.read_text(encoding="utf-8"))
        inputs = _cam_programs.cam_inputs(stem, out)
        if sorted(recorded["inputs"]) != sorted(inputs):
            raise RuntimeError(
                f"NC programs are stale: {manifest_path} records inputs {sorted(recorded['inputs'])}, "
                f"expected {sorted(inputs)} ({rerun})"
            )
        for name, path in inputs.items():
            if not path.is_file():
                raise RuntimeError(f"NC programs for {stem} have no {name} input at {path}")
            if recorded["inputs"][name]["sha256"] != _sha256(path):
                raise RuntimeError(
                    f"NC programs are stale: {manifest_path} records another {path} ({rerun})"
                )
        for source in outputs:
            if source.suffix == ".nc" and recorded["programs"].get(source.name) != _sha256(source):
                raise RuntimeError(
                    f"NC program {source} differs from its manifest {manifest_path} ({rerun})"
                )
        times = _cam_programs.nc_dir(stem, out) / _cam_programs.CYCLE_TIMES_NAME
        if recorded["cycle_times"] != _sha256(times):
            raise RuntimeError(f"{times} differs from its manifest {manifest_path} ({rerun})")
        destination_dir = stage / "nc" / stem
        destination_dir.mkdir(parents=True, exist_ok=True)
        for source in outputs:
            shutil.copy2(source, destination_dir / source.name)
            staged.append(f"nc/{stem}/{source.name}")
    return staged


def drawing_diff(
    stage: Path, version: str, baseline: dict[str, Any] | None
) -> dict[str, Any]:
    """Create the required separate drawing asset before any tag or publication.

    ``baseline`` is the previous published GitHub release, the same one the 3D
    renderer diffs against. Nothing is written under ``stage``: the CAD bundle
    and its provenance/integrity inventory stay unchanged.
    """
    from _drawing_diff import create_drawing_diff

    if not stage.is_dir():
        raise FileNotFoundError(f"release stage does not exist: {stage}")

    previous = baseline["tag_name"] if baseline is not None else None
    asset = RELEASE_DIR / f"{PROJECT_SLUG}-{version}-drawing-diff.zip"
    log(f"drawing diff baseline: {previous or '(none -- first published release)'}")
    with tempfile.TemporaryDirectory(
        dir=RELEASE_DIR, prefix=f".{version}-drawing-baseline-"
    ) as temporary:
        old = (
            extract_release_pdfs(baseline, Path(temporary) / "old")
            if baseline is not None else None
        )
        new = stage / "pdf"
        if not new.exists():
            # A registry with no current drawings has no staged pdf/ directory.
            # Keep even this empty directory outside the unchanged CAD bundle.
            new = Path(temporary) / "new"
            new.mkdir()
        result = create_drawing_diff(
            old, new, asset,
            old_label=previous or "No previous release", new_label=version,
        )
    result["prev"] = previous
    log(
        f"drawing diff: {asset.name} -- "
        f"{len(result['changed_drawings'])} changed, "
        f"{len(result['added_drawings'])} added, "
        f"{len(result['removed_drawings'])} removed, "
        f"{len(result['unchanged_drawings'])} unchanged drawings"
    )
    return result


def _module_strings(value: Any) -> list[str]:
    """Every string held by one module-level value, through nested containers."""
    found: list[str] = []
    pending = [value]
    seen: set[int] = set()
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            found.append(item)
        elif isinstance(item, (tuple, list, set, frozenset, dict)):
            if id(item) in seen:
                continue
            seen.add(id(item))
            pending.extend(
                (*item.keys(), *item.values()) if isinstance(item, dict) else item
            )
    return found


def drawing_note_texts() -> set[str]:
    """Every string a registered drawing can print as a note.

    A sheet's notes are module data: its draw script's own, or the part build
    script's, which stamps them as custom properties the sheet links, or a
    ``*_spec``/``*_notes`` module either script imports. Imports both scripts of
    every drawing and returns every module-level string in their local import
    closure (dunders such as docstrings excepted).
    """
    scripts_dir = Path(__file__).resolve().parent
    stems: set[str] = set()
    for drawing in DRAWINGS:
        for script in (drawing.script, script_for(drawing.part)):
            stems.add(script.stem)
            stems.update(
                Path(dep).stem
                for dep in module_deps_of(script)
                if Path(dep).parent == scripts_dir
            )
    texts: set[str] = set()
    for stem in sorted(stems):
        for name, value in vars(importlib.import_module(stem)).items():
            if not name.startswith("__"):
                texts.update(_module_strings(value))
    return texts


def noted_artwork(texts: Iterable[str]) -> list[str]:
    """The bundle paths the notes name for artwork files, sorted and distinct.

    A path whose directory is spelled other than ``ARTWORK_DIR``, or a file
    named under two spellings, would print a path the bundle does not hold.
    """
    paths: set[str] = set()
    for text in texts:
        for match in NOTED_ARTWORK.finditer(text):
            if match.group(1) != ARTWORK_DIR:
                raise RuntimeError(
                    f"a drawing note names {match.group(0)!r}, but noted artwork "
                    f"ships under {ARTWORK_DIR}/ (print it with "
                    f"_release_artwork.bundle_path)"
                )
            paths.add(match.group(0))
    spellings: dict[str, list[str]] = {}
    for path in paths:
        spellings.setdefault(path.casefold(), []).append(path)
    clashes = [sorted(names) for names in spellings.values() if len(names) > 1]
    if clashes:
        raise RuntimeError(f"drawing notes spell one artwork file two ways: {clashes}")
    return sorted(paths)


def stage_noted_artwork(stage: Path, texts: Iterable[str]) -> dict[str, str]:
    """Copy every artwork file a drawing note names to the path it prints.

    Each noted file name resolves, without regard to case, to exactly one
    TRACKED file (so it is present at the tag); a name that matches none, or
    several, fails the cut. Returns ``{bundle path: tracked source}``.
    """
    tracked = _git("ls-files", "--", ":(icase)*.dxf").splitlines()
    staged: dict[str, str] = {}
    for noted in noted_artwork(texts):
        name = PurePosixPath(noted).name.casefold()
        sources = [
            path for path in tracked if PurePosixPath(path).name.casefold() == name
        ]
        if len(sources) != 1:
            raise RuntimeError(
                f"a drawing note names {noted}, which matches "
                f"{len(sources)} tracked files {sources} -- it must match exactly one"
            )
        destination = stage / noted
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / sources[0], destination)
        staged[noted] = sources[0]
    log(f"noted artwork: staged {len(staged)} DXF files under {ARTWORK_DIR}/")
    return staged


OPERATING_DOC = "device-operation.md"  # what READOUT.md's arithmetic is and why


def operating_docs() -> list[str]:
    """``OPERATING_DOC`` plus the ``cad/docs`` pages reachable from it through
    ``./`` markdown links (the tolerance policy, the GD&T assessment, the DFM
    notes, the 1898 benchmark): the closure a bundle reader can follow without
    the repository. Links out to config/scripts name repo paths at the tag.

    Every page must be TRACKED: preflight and provenance read the tree with
    ``--untracked-files=no``, so an untracked page would ship inside a bundle
    the manifest calls a clean, tag-pinned tree."""
    seen: list[str] = []
    todo = [OPERATING_DOC]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        require_tracked(f"cad/docs/{name}", name)
        seen.append(name)
        text = (CAD_ROOT / "docs" / name).read_text(encoding="utf-8")
        todo.extend(re.findall(r"\]\(\./([^)#]+)", text))
    return seen


def require_tracked(rel: str, who: str) -> None:
    """Raise unless repo-relative ``rel`` is tracked (i.e. present at the tag)."""
    if not _git("ls-files", "--", rel, check_rc=False).strip():
        raise RuntimeError(f"{who}: not tracked at the tag: {rel}")


_LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\((?!https?:|mailto:|#)([^)\s]+)([^)]*)\)")


def portable_links(text: str, name: str, tag: str, staged: set[str]) -> str:
    """Make every RELATIVE link in a staged doc resolve outside the repository.

    A ``./`` link to another staged page stays as-is. Anything else points at a
    file the bundle does not carry (``../config/*.yaml``, ``../scripts/*.py``)
    or cannot carry (the ``references`` submodule's third-party scans -- the
    2014 book is non-commercial, so the release must not redistribute them):

    - a path inside THIS repository becomes a blob URL at the release tag, so
      the reader gets the exact revision the bundle was cut from;
    - a path inside the ``references`` submodule becomes plain text naming the
      source, since a blob URL of a submodule path does not resolve (and an
      image embed would render broken).

    Raises on a ``./`` link with no staged target -- a broken in-bundle link
    must fail the release, not ship."""
    repo_url = f"https://github.com/{_repo_slug()}/blob/{tag}"

    def fix(m: re.Match[str]) -> str:
        bang, label, target, rest = m.groups()
        if target.startswith("./"):
            page = target[2:].split("#", 1)[0]
            if page not in staged:
                raise RuntimeError(
                    f"{name}: ./{page} is linked but not staged in the bundle"
                )
            return m.group(0)
        path, _, frag = target.partition("#")
        rel = os.path.relpath((CAD_ROOT / "docs" / path).resolve(), REPO_ROOT)
        rel = rel.replace(os.sep, "/")
        if rel.startswith(".."):
            raise RuntimeError(f"{name}: link escapes the repository: {target}")
        if rel.startswith("references/"):
            bare = label.strip("`").split("/")[-1]
            if rel.endswith(bare):
                return f"`{rel}` (pinned references submodule)"
            return f"{label} (`{rel}`, pinned references submodule)"
        require_tracked(rel, f"{name}: link target {target}")
        anchor = f"#{frag}" if frag else ""
        return f"{bang}[{label}]({repo_url}/{rel}{anchor}{rest})"

    return _LINK_RE.sub(fix, text)


# The bundle's docs quote the 2014 Hammack/Kranz/Carpenter book (short,
# attributed excerpts) and cite the pinned reference scans. The repository and
# this release are the project's OPEN, non-commercial artefacts -- the boundary
# kickstarter/campaign/risks.md draws is against the commercial book/campaign,
# which reproduce no book text or photograph. Ship that boundary WITH the zip so
# a downloader cannot mistake the bundle for a commercially reusable set.
NOTICE = """# Notice -- sources and permitted use

**Everything this project made is MIT-licensed** -- see `LICENSE` beside this
file. The CAD, the drawings, the neutral geometry and the derived numbers in
`READOUT.md`, `ASSEMBLY.md`, `HARDWARE.md` and `docs/` are this project's own work, built from `cad/config` +
`cad/scripts`, and you may use them commercially under the MIT terms.

**The machine is public domain.** Michelson and Stratton published in 1898;
Wm. Gaertner & Co. built the instruments between 1896 and 1923.

**The restrictions below apply ONLY to the third-party sources those pages
cite** -- never to the project's own artefacts:

- A. A. Michelson and S. W. Stratton, *A New Harmonic Analyzer*,
  *Am. J. Sci.* 4th ser. vol. V (1898) pp. 1-13 -- public domain; the
  benchmark tables in `docs/michelson-1898-trial-accuracy.md` are read from it.
- B. Hammack, S. Kranz and B. Carpenter, *Albert Michelson's Harmonic
  Analyzer* (2014) -- (c) 2014, distributed free **for non-commercial purposes
  only**. `docs/` quotes short attributed excerpts and cites it generously; no
  photograph or drawing from it is reproduced here, and nothing from it may be
  used commercially.
- Reference scans and photographs live in the pinned `references` submodule and
  are NOT included in this bundle; `docs/` cites them by repository path.
- Comparison-gallery imagery is CC BY -- credits in
  `comparisons/ATTRIBUTION.md` (present when the gallery shipped).
"""


def stage_readout_procedure(stage: Path, tag: str) -> list[str]:
    """Write the operating/readout procedure (error_budget.readout_procedure)
    into the bundle root as ``READOUT.md``, the master build sequence, the
    packages' fit-up steps and the assembly tool list (ha_assembly_package)
    as ``ASSEMBLY.md``, the Master Hardware Schedule (hardware_schedule) as
    ``HARDWARE.md``, plus the
    repository ``LICENSE``,
    ``NOTICE`` (what is MIT, and the permitted use of each third-party source the
    staged pages quote) and ``operating_docs()`` under
    ``docs/`` so every ``./`` cross-link resolves inside the bundle and every
    other relative link is rewritten to the repository at ``tag``
    (``portable_links``). Not COM: the model is offline. Returns the staged
    relative paths."""
    import error_budget
    import ha_assembly_package
    import hardware_schedule

    dst = stage / "READOUT.md"
    dst.write_text(
        error_budget.readout_procedure(error_budget.build_report()),
        encoding="utf-8",
    )
    staged = [dst.name]
    assembly = stage / ha_assembly_package.DOCUMENT_NAME
    assembly.write_text(ha_assembly_package.markdown(), encoding="utf-8")
    staged.append(assembly.name)
    hardware = stage / hardware_schedule.DOCUMENT_NAME
    hardware.write_text(hardware_schedule.markdown(), encoding="utf-8")
    staged.append(hardware.name)
    docs = stage / "docs"
    docs.mkdir(exist_ok=True)
    names = operating_docs()
    for name in names:
        text = (CAD_ROOT / "docs" / name).read_text(encoding="utf-8")
        (docs / name).write_text(
            portable_links(text, name, tag, set(names)), encoding="utf-8"
        )
        staged.append(f"docs/{name}")
    (stage / "NOTICE.md").write_text(NOTICE, encoding="utf-8")
    staged.append("NOTICE.md")
    # NOTICE points at it, and a zip-only consumer has no repository to look in
    require_tracked("LICENSE", "release LICENSE")
    shutil.copyfile(REPO_ROOT / "LICENSE", stage / "LICENSE")
    staged.append("LICENSE")
    return staged


def bundle(
    version: str, baseline: dict[str, Any] | None = None
) -> tuple[Path, dict[str, Any]]:
    """Assemble the single release zip: prepared native tree + cached neutral set.

    One ``harmonic-analyzer-<version>.zip`` with everything a consumer needs:
    ``solidworks/`` the native Pack-and-Go files (open as-is in SolidWorks),
    ``step/`` + ``stl/`` neutral geometry, ``png/`` multi-angle previews, and
    independently bound ``features/<stem>/`` bundles. Staged under the gitignored
    release dir, then zipped whole.

    Opens nothing in SolidWorks: every native document came out of
    ``package_native.py``, whose prepared tree + sidecar this reads.
    """
    # 0. The COM-derived half. Read FIRST: a missing or stale sidecar is the one
    #    prerequisite failure that must not cost a staging rebuild.
    package = load_native_package()
    revision = package["solidworks_revision"]

    stage = RELEASE_DIR / f"{PROJECT_SLUG}-{version}"
    if stage.exists():
        shutil.rmtree(stage)  # regenerate-don't-repair: stale staging never shipped
    stage.mkdir(parents=True)

    # 1. Copy the prepared native tree (stage/solidworks +
    #    stage/drawings-with-models) so the native files ride in the one
    #    bundle. Two counts, two keys:
    #    ``native_documents`` is the Pack-and-Go referenced set (COM-derived,
    #    from the sidecar); ``documents`` is the neutral export inventory
    #    ``stage_release_neutral`` reports below. They are NOT the same number,
    #    and one shared key let the neutral count overwrite the native one and
    #    mislabel it in the release notes (CodeRabbit, PR #770).
    facts: dict[str, Any] = {
        "native_documents": package["documents"],
        "sw_revision": revision,
    }
    native_drawings = stage_native(stage, package)
    sw_dir = stage / NATIVE_BUNDLE_DIR

    # 2. Validate + stage the complete export cache.
    facts.update(stage_release_neutral(stage))
    # The independent bundles share the full STEPs' face labels/patch counts,
    # not bytes; their scoped STEP + manifest are staged outside that inventory.
    facts["features"] = [
        path.relative_to(stage).as_posix()
        for path in stage_bound_features(CAD_ROOT / "out", stage)
    ]
    facts["drawings"] = stage_drawings(stage)
    facts["drawings"].update(native_drawings)
    # Artwork the sheets name by bundle path (e.g. the nameplate's contours),
    # beside the PDFs that name it.
    facts["artwork"] = stage_noted_artwork(stage, drawing_note_texts())
    facts["travelers"] = stage_travelers(stage)
    facts["nc"] = stage_nc_programs(stage)
    facts["solidworks_files"] = sum(1 for path in sw_dir.iterdir() if path.is_file())

    # 3. Scene graph (mm): per-component transforms + mesh keys + colours. The
    #    certified neutral inventory staged it above; never overwrite it from a
    #    live cache path after validation.
    staged_scene = stage / "boxes" / SCENE_JSON.name
    if not staged_scene.is_file() or staged_scene.stat().st_size == 0:
        raise RuntimeError(f"certified release scene missing: {staged_scene}")
    facts["scene_json"] = SCENE_JSON.name

    # 4. Changed-parts diff render vs the previous published release (into
    #    stage/diff, so it ships inside the bundle). Skipped for the first release.
    prev_tag = baseline["tag_name"] if baseline is not None else None
    facts["diff"] = render_diff(stage, prev_tag) if prev_tag else None

    # 4b. Comparison gallery: ship the gallery the `gallery` task produced (offline
    #     Blender render off the stable STLs) under stage/comparisons. Both that
    #     task and this staging fail loud, so a release cannot ship a missing,
    #     incomplete or stale showcase.
    facts["comparisons"] = stage_comparisons(stage)

    # 4c. Operating/readout procedure: the release ships the drawings, and the
    #     accuracy those drawings' limits are derived from (check:budget) is
    #     reached only by the calibration + correction procedure the budget
    #     assumes -- generated from the same model so it cannot drift.
    facts["readout_procedure"] = stage_readout_procedure(stage, version)

    # The independently downloadable drawing comparison is deliberately outside
    # the CAD stage, so it cannot change the existing bundle/provenance contract.
    facts["drawing_diff"] = drawing_diff(stage, version, baseline)

    # 5. Provenance manifest LAST -- it hashes everything staged above, so it must
    #    run after the diff is written and before the zip is sealed. (Build logs
    #    are NOT staged here: they ship as a separate logs asset, see _logs_asset.)
    facts["provenance"] = write_provenance(stage, version, revision, facts)

    # 6. One zip of the whole stage.
    zip_path = RELEASE_DIR / f"{PROJECT_SLUG}-{version}.zip"
    if zip_path.exists():
        zip_path.unlink()
    shutil.make_archive(str(zip_path.with_suffix("")), "zip", root_dir=str(stage))
    if not zip_path.exists() or zip_path.stat().st_size == 0:
        raise RuntimeError(f"release bundle not produced at {zip_path}")
    facts["size_mb"] = zip_path.stat().st_size / 1e6
    log(
        f"release bundle: {zip_path.name} ({facts['size_mb']:.1f} MB) -- "
        f"solidworks/ + {facts['steps']} STEP + {facts['stls']} STL + "
        f"{facts['assemblies']} assembly glTF + "
        f"{facts['pngs']} PNGs + boxes/"
    )
    return zip_path, facts


# --------------------------------------------------------------------------- #
# Release notes + publish
# --------------------------------------------------------------------------- #
def _diff_section(version: str, diff: dict[str, Any] | None) -> str:
    """Markdown 'changed parts' block with inline diff renders, or ''.

    Images are embedded by their release-asset download URL -- deterministic from
    tag + filename, so the notes can reference assets uploaded in the same
    ``gh release create`` call. GitHub renders ``![](.../releases/download/...)``
    image assets inline, so no extra attachment-upload extension is needed.
    """
    if not diff:
        return ""
    changed = diff.get("changed_parts", [])
    if not changed:
        return (
            f"\n## Changed parts vs {diff['prev']}\n\n"
            f"No part geometry changed since `{diff['prev']}`.\n"
        )
    base = f"https://github.com/{_repo_slug()}/releases/download/{version}"
    parts = ", ".join(f"`{p}`" for p in changed)
    imgs = "".join(
        f'<img src="{base}/{name}" width="420" alt="diff {name}">\n'
        for name in diff.get("images", [])[:2]
    )
    extra = diff.get("images", [])[2:]
    more = "".join(f'<img src="{base}/{n}" width="420">\n' for n in extra)
    return (
        f"\n## Changed parts vs {diff['prev']}\n\n"
        f"**{len(changed)} part(s)** changed geometry "
        f"(red = changed, confirmed by Hausdorff distance; tessellation/byte "
        f"noise excluded): {parts}\n\n"
        f"{imgs}"
        + (
            f"<details><summary>more views</summary>\n\n{more}</details>\n"
            if extra
            else ""
        )
        + "\n_Generated by `cad/comparisons/tools/render_diff.py`; renders also ship "
        "in the bundle under `diff/`._\n"
    )


def _drawing_diff_section(version: str, diff: dict[str, Any] | None) -> str:
    """Link the always-produced drawing ZIP, distinct from the 3D part gallery."""
    if diff is None:
        return ""
    name = Path(diff["asset_path"]).name
    url = f"https://github.com/{_repo_slug()}/releases/download/{version}/{name}"
    baseline = f"`{diff['prev']}`" if diff["prev"] else "no previous published release"
    return (
        f"\n## Drawing visual diff vs {baseline}\n\n"
        f"[Download `{name}`]({url}), extract it, and open `index.html`. "
        f"The separate ZIP includes changed-page PNGs and `summary.json`: "
        f"**{len(diff['changed_drawings'])} changed, "
        f"{len(diff['added_drawings'])} added, "
        f"{len(diff['removed_drawings'])} removed, "
        f"{len(diff['unchanged_drawings'])} unchanged drawings**.\n\n"
        "Red = old-only / removed ink; blue = new-only / added ink; "
        "light gray = common ink. All drawing PDFs and all their pages are "
        "compared, including added and removed drawings/pages. BUILD and REV "
        "provenance-only changes and bounded raster differences are skipped: "
        "the index and summary document the pixel/intensity tolerances and their "
        "small-edge/low-contrast blind spots. With no drawing changes the ZIP still "
        "contains the index and summary; on a first release all drawings are added. "
        "This is separate from the existing 3D changed-parts gallery.\n"
    )


def release_notes(version: str, facts: dict[str, Any]) -> str:
    return (
        f"Scripted SolidWorks reproduction of Michelson's 20-channel harmonic "
        f"analyzer.\n\n"
        f"The repository is source-of-truth (`doit` regenerates every "
        f"part). This release attaches a single **CAD bundle** "
        f"`{PROJECT_SLUG}-{version}.zip` so the model can be opened without "
        f"rebuilding -- with or without SolidWorks:\n\n"
        f"- `solidworks/` -- native Pack-and-Go ({facts['native_documents']} referenced "
        f"documents, flattened): open `{TOP_ASSEMBLY}.SLDASM` as-is\n"
        f"- `{DRAWING_BUNDLE_DIR}/` -- each native drawing (`.SLDDRW`) packed with "
        "the parts and assemblies it references, so it opens standalone "
        "(named `slddrw/` in earlier releases)\n"
        f"- `step/` -- {facts['steps']} AP214 STEP files, including declared shared "
        f"purchased members and feature configurations; a bare part filename "
        f"represents its default export member, not every member of a shared SKU\n"
        f"- `stl/` -- {facts['stls']} fine binary STL files (mm), including "
        f"declared shared purchased members and scene configurations "
        f"(cone gears / transgears)\n"
        f"- `gltf/` -- glTF binary (.glb) for all {facts['assemblies']} assemblies "
        f"(metre units, per-component named nodes, appearance materials): drop "
        f"`{TOP_ASSEMBLY}.glb` into any glTF viewer\n"
        f"- `boxes/{TOP_ASSEMBLY}.json` -- assembly scene graph (mm): per-component "
        f"transform, mesh key and colour, so the comparison gallery renders from "
        f"this bundle with `cad/comparisons/tools/render_offline.py` (no SolidWorks)\n"
        f"- `png/` -- isometric preview renders "
        f"({facts['pngs']} images)\n"
        + (
            f"- `travelers/` -- hobby process travelers as `<slug>-traveler.pdf` "
            f"({_traveler_part_count(facts['travelers'])} parts), rendered by prechips, "
            "with `shop-standing-instructions.pdf`, the shop's standing instructions "
            "common to every traveler\n"
            if facts.get("travelers")
            else ""
        )
        + (
            "- `nc/` -- CNC mill G-code for "
            f"{_nc_part_count(facts['nc'])} parts as "
            "`nc/<stem>/<program>.nc`, with `cycle_times.json` and the CAM "
            "`manifest.json`, posted by headless FreeCAD CAM\n"
            if facts.get("nc")
            else ""
        )
        + (
            f"- `comparisons/` -- this model overlaid on Michelson's ch30 photos "
            f"({facts['comparisons']['pairs']} pairs"
            + (
                f", mean RMS score {facts['comparisons']['mean_score']}"
                if facts["comparisons"]["mean_score"] is not None
                else ""
            )
            + "; open `comparisons/index.html`)\n"
        )
        + (
            f"- `diff/` -- changed-parts diff renders vs "
            f"{facts['diff']['prev']} (see below)\n"
            if facts.get("diff")
            else ""
        )
        + f"- Size: {facts['size_mb']:.1f} MB\n"
        + _diff_section(version, facts.get("diff"))
        + _drawing_diff_section(version, facts.get("drawing_diff"))
        + "\n**Provenance**\n"
        + _provenance_section(facts)
        + (
            f"\n**Logs**: `{facts['logs_asset']}` -- the per-task build logs "
            f"(parts, assemblies, verify/check gates) plus the full release log -- "
            f"is attached as a separate asset.\n"
            if facts.get("logs_asset")
            else ""
        )
    )


def _provenance_section(facts: dict[str, Any]) -> str:
    """Human-readable provenance for the release notes, mirroring the machine
    ``PROVENANCE.json`` that ships inside the bundle."""
    prov = facts.get("provenance") or {}
    git = prov.get("git", {})
    integ = prov.get("integrity", {})
    commit = git.get("commit", "")
    remote = git.get("remote", "")
    link = (
        f"[`{git.get('commit_short', sha_fallback(commit))}`]({remote}/commit/{commit})"
        if commit
        else f"`{sha_fallback(commit)}`"
    )
    tree = "clean" if git.get("tree_clean") else "**DIRTY** (see PROVENANCE.json)"
    return (
        f"- Source commit: {link} ({git.get('describe', '?')}), "
        f"working tree {tree}\n"
        f"- Built with SOLIDWORKS 3DEXPERIENCE R2026x, revision "
        f"`{facts['sw_revision']}`\n"
        f"- `PROVENANCE.json` + `SHA256SUMS.txt` ship inside the bundle "
        f"({integ.get('file_count', '?')} files hashed; verify with "
        f"`sha256sum -c SHA256SUMS.txt`)\n"
    )


def sha_fallback(commit: str) -> str:
    return commit[:7] if commit else _git("rev-parse", "--short", "HEAD")


def _logs_asset(version: str, log_path: Path | None) -> Path | None:
    """The single GitHub-release LOGS asset, or None when there is no log.

    Gathers every per-task build log (``cad/out/logs/*.log``, teed by dodo.py's
    ``_run``) plus this run's ``*-release.log``. With 2+ logs they are packed into
    ``<project>-<version>-logs.zip`` -- one tidy asset instead of a scatter of loose
    files; a lone log is attached as-is. Each build log reflects its task's MOST
    RECENT run (doit skips up-to-date tasks), so on an incremental release a log
    may predate this tag.
    """
    logs = sorted(LOGS_DIR.glob("*.log")) if LOGS_DIR.exists() else []
    if log_path is not None and log_path.exists() and log_path not in logs:
        logs.append(log_path)
    if not logs:
        log("logs: none to attach")
        return None
    if len(logs) == 1:
        log(f"logs: 1 file -> attaching loose ({logs[0].name})")
        return logs[0]
    zip_path = RELEASE_DIR / f"{PROJECT_SLUG}-{version}-logs.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for lg in logs:
            zf.write(lg, lg.name)
    log(
        f"logs: {len(logs)} files -> {zip_path.name} "
        f"({zip_path.stat().st_size / 1e3:.0f} KB)"
    )
    return zip_path


def _drawing_diff_asset(facts: dict[str, Any]) -> Path:
    """Require the already-prepared drawing asset before publication starts."""
    asset = Path(facts["drawing_diff"]["asset_path"])
    if not asset.is_file() or asset.stat().st_size == 0:
        raise RuntimeError(f"required drawing-diff asset is missing: {asset}")
    return asset


def _gh_assets(
    version: str, zip_path: Path, facts: dict[str, Any], log_path: Path | None
) -> list[str]:
    """Asset paths shared by publication and dry runs: CAD bundle, required
    drawing-diff ZIP, 3D diff PNGs, and logs. Record the logs asset name for notes.
    Building the logs asset here keeps the release log as fresh as possible."""
    assets = [str(zip_path)]
    assets.append(str(_drawing_diff_asset(facts)))
    if facts.get("diff"):
        assets += [str(p) for p in facts["diff"]["image_paths"]]
    logs = _logs_asset(version, log_path)
    if logs is not None:
        facts["logs_asset"] = logs.name
        assets.append(str(logs))
    return assets


def publish(
    version: str,
    zip_path: Path,
    facts: dict[str, Any],
    draft: bool,
    log_path: Path | None = None,
) -> str:
    """Annotated tag -> push -> gh release + asset upload. Returns release URL."""
    # Validate the new required asset before side effects, but snapshot the logs
    # after tag/push, as before, so that publication trace remains in the asset.
    _drawing_diff_asset(facts)
    log(f"tagging {version} at HEAD")
    _git("tag", "-a", version, "-m", f"Release {version}")
    _git("push", "origin", version)
    assets = _gh_assets(version, zip_path, facts, log_path)

    args = [
        "release",
        "create",
        version,
        *assets,
        "--title",
        f"harmonic-analyzer {version}",
        "--notes",
        release_notes(version, facts),
    ]
    if draft:
        args.append("--draft")
    url = _gh(*args)
    log(f"release published: {url}")
    return url


def report_no_publish(
    version: str, zip_path: Path, facts: dict[str, Any], log_path: Path | None = None
) -> None:
    """``--no-publish``: build and report every asset without tag/push/upload.

    Bundle preparation still reads the published drawing baseline from GitHub.
    """
    assets = _gh_assets(version, zip_path, facts, log_path)
    log("--no-publish: would `gh release create` with these assets (NOT uploaded):")
    for a in assets:
        log(f"    asset: {a}")
    log("release-notes preview follows:")
    print(release_notes(version, facts), flush=True)


# --------------------------------------------------------------------------- #
# Release log capture (the whole run's output, shipped as a standalone asset)
# --------------------------------------------------------------------------- #
class _Tee:
    """Write-through to several text streams at once (the real console + the
    release-log file). Flushes every write so a backgrounded release never looks
    hung and the log file is already current when ``gh`` uploads it mid-run."""

    def __init__(self, *streams: Any) -> None:
        self._streams = streams

    def write(self, data: str) -> int:
        for s in self._streams:
            s.write(data)
            s.flush()
        return len(data)

    def flush(self) -> None:
        for s in self._streams:
            s.flush()


def _start_release_log(version: str) -> tuple[Path, Any]:
    """Tee this run's stdout+stderr into a per-version ``*-release.log`` so the
    full progress trace (preflight, Pack-and-Go, neutral export, diff render,
    provenance) ships as a release asset for post-mortems.

    Returns ``(log_path, restore)``; ``restore()`` puts the original streams back
    and closes the file (call it in a ``finally``). The uploaded copy necessarily
    stops at the ``gh release create`` that uploads it -- the publish tail and the
    final summary print after it are not in the asset (they go to the console).
    """
    log_path = RELEASE_DIR / f"{PROJECT_SLUG}-{version}-release.log"
    fh = log_path.open("w", encoding="utf-8")
    saved_out, saved_err = sys.stdout, sys.stderr
    sys.stdout = _Tee(saved_out, fh)
    sys.stderr = _Tee(saved_err, fh)

    def restore() -> None:
        sys.stdout, sys.stderr = saved_out, saved_err
        fh.flush()
        fh.close()

    return log_path, restore


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="Cut a tagged harmonic-analyzer release.")
    ap.add_argument(
        "version", nargs="?", help="release tag vNN (default: next compact tag)"
    )
    ap.add_argument(
        "--allow-dirty",
        action="store_true",
        help="tag even with uncommitted (tracked) changes",
    )
    ap.add_argument(
        "--draft", action="store_true", help="create the GitHub release as a draft"
    )
    ap.add_argument(
        "--no-publish",
        action="store_true",
        help="prepare the CAD bundle, drawing-diff and logs assets without "
        "tagging, pushing or uploading (reads the published baseline)",
    )
    opts = ap.parse_args()

    version = resolve_version(opts.version)
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)

    # Tee everything below to the per-version release log BEFORE preflight, so the
    # asset captures the whole run (including a preflight bail-out). restore() in
    # the finally puts the real streams back and closes the file no matter what.
    log_path, restore = _start_release_log(version)
    try:
        # Advertise "release" as this process's telemetry resource (Aspire "resource"
        # column); fallback-only, so dodo's inherited OTEL_SERVICE_NAME wins under the
        # spine and this self-labels a standalone `cut_release.py` run.
        _telemetry.set_service("release")
        # Wrap the whole release in a span; run_pipeline_span extracts the
        # TRACEPARENT dodo._run injected (under `doit release`), so the release
        # staging + logs continue the doit task span instead of being detached.
        with _telemetry.run_pipeline_span("release", version=version) as rel:
            _telemetry.info(f"cutting release {version}")
            preflight(version, opts.allow_dirty)

            # Both diffs compare with the previous PUBLISHED release: a draft's
            # assets are not downloadable anonymously, so a local tag whose
            # release is still a draft must not become the baseline.
            baseline = previous_published_release(version, _repo_slug(), _gh)
            prev = baseline["tag_name"] if baseline is not None else None
            log(f"previous published release for diffs: {prev or '(none -- first bundle)'}")

            started = time.perf_counter()
            try:
                zip_path, facts = bundle(version, baseline)
            except Exception as exc:
                # Mark the span ERROR before the early return, else the caught
                # failure would exit the span cleanly and trace as success.
                rel.record_exception(exc)
                rel.set_status(_telemetry.Status(_telemetry.StatusCode.ERROR, str(exc)))
                traceback.print_exc()
                return 1

            release_root = RELEASE_DIR / f"{PROJECT_SLUG}-{version}"
            with tempfile.TemporaryDirectory(
                dir=RELEASE_DIR, prefix=f".{version}-readme-images-"
            ) as temporary:
                prepared_images = Path(temporary)
                # The source is exactly the bundle staged above, never whatever
                # a later build happens to leave in cad/out. Nothing tracked is
                # written until publish() has returned successfully.
                trim_renders.regenerate_readme_images(release_root, prepared_images)
                if opts.no_publish:
                    report_no_publish(version, zip_path, facts, log_path)
                    log(
                        "--no-publish: prepared all README images; tracked images "
                        "and next_revision are unchanged"
                    )
                    url = None
                else:
                    prepared = prepare_configured_revision_advance(version)
                    try:
                        url = publish(version, zip_path, facts, opts.draft, log_path)
                        try:
                            trim_renders.install_readme_images(
                                prepared_images, trim_renders.DOCS_IMAGES
                            )
                            next_revision = prepared.commit()
                        except Exception as exc:
                            message = (
                                f"release {version} was published at {url}, but could not "
                                "install all generated README images and revision bumps; "
                                f"{exc}. Recover with `uv run --frozen python "
                                "cad/scripts/trim_renders.py "
                                f"--release-root cad/out/release/{PROJECT_SLUG}-{version}`, "
                                f"set {RELEASE_VERSION_FILE} to "
                                f"next_revision: {prepared.next_version}, "
                                "and commit that revision and the generated images in one "
                                "generated-only follow-up PR before the next release. "
                                "That image+revision-only PR is exempt from regular review "
                                "and may merge immediately; any code or process changes "
                                "still require normal review"
                            )
                            _telemetry.error(message)
                            rel.record_exception(exc)
                            rel.set_status(
                                _telemetry.Status(_telemetry.StatusCode.ERROR, message)
                            )
                            raise RuntimeError(message) from exc
                    finally:
                        prepared.discard()
                    _telemetry.warn(
                        "POST-RELEASE PR REQUIRED: refreshed generated README images in "
                        f"{trim_renders.DOCS_IMAGES} and advanced "
                        f"{RELEASE_VERSION_FILE} to {next_revision}. Commit the revision "
                        "and images in one "
                        "generated-only follow-up PR before cutting the next release. "
                        "That narrowly image+revision-only PR is exempt from regular review "
                        "and may merge immediately; code, README prose, and release-process "
                        "changes remain subject to normal review"
                    )
            _telemetry.success(f"Done in {time.perf_counter() - started:.1f}s.")
            _telemetry.info(f"version: {version}")
            _telemetry.info(
                f"bundle:  {zip_path} ({facts['size_mb']:.1f} MB) -- solidworks/ + "
                f"{facts['steps']} STEP + {facts['stls']} STL + "
                f"{facts['assemblies']} assembly glTF + {facts['pngs']} PNGs + boxes/"
            )
            _telemetry.info(f"drawings: {facts['drawing_diff']['asset_path']}")
            _telemetry.info(f"log:     {log_path}")
            if facts.get("logs_asset"):
                _telemetry.info(f"logs:    {RELEASE_DIR / facts['logs_asset']}")
            _telemetry.info(f"release: {url or '(--no-publish: not published)'}")
            return 0
    finally:
        restore()


if __name__ == "__main__":
    sys.exit(main())

"""Seat-free prechips traveler verification for PR CI (#4242, #3585).

Renders every enrolled process plan (``--profile pro``, ``--profile hobby``,
plus each family plan's ``--placeholder`` sheets) and the shop standing page
with the latest PyPI ``prechips`` release, using pure requirement manifests
generated directly from ``export_features.requirement_manifest`` — no
SolidWorks seat, no FreeCAD, no STEP bundles, no Azure cache, and no PDF
browser print.

An exit 2 from prechips (unknown ``{{cad.*}}`` binding after a renamed or
demoted manifest field, adapter-contract refusal, stock/deflection/gauge
refusal) fails PR CI immediately instead of landing broken on ``main``.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _config  # noqa: E402
import _process_plans  # noqa: E402
import export_features  # noqa: E402
import prechips_traveler  # noqa: E402


_RUNNER_SOURCE = """
import contextlib
from concurrent.futures import ProcessPoolExecutor
import io
import json
import sys
from prechips.cli import main as cli_main


def _run_one(job):
    stem, tag, argv = job
    err_buf, out_buf = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stderr(err_buf), contextlib.redirect_stdout(out_buf):
            code = cli_main(argv)
    except SystemExit as exc:
        if exc.code is None:
            code = 0
        elif isinstance(exc.code, int):
            code = exc.code
        else:
            code = 1
            err_buf.write(f"\\n{exc.code}\\n")
    except Exception as exc:
        return [stem, tag, 1, repr(exc)]
    return [stem, tag, 0 if code is None else int(code), (err_buf.getvalue() or out_buf.getvalue()).strip()]


if __name__ == "__main__":
    jobs = json.loads(open(sys.argv[1], encoding="utf-8").read())
    workers = int(sys.argv[3])
    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_run_one, jobs))
    else:
        results = [_run_one(job) for job in jobs]
    failures = [row for row in results if row[2] != 0]
    with open(sys.argv[2], "w", encoding="utf-8") as handle:
        json.dump({"total": len(results), "failures": failures}, handle, indent=2)
"""


def _prewarm_win32com_gencache() -> None:
    """Initialize pywin32's ``gen_py/dicts.dat`` before spawning workers.

    Worker processes import ``draw_<stem>`` -> ``sw_type_info`` ->
    ``win32com.client``, whose ``gencache.__init__`` creates ``dicts.dat`` via
    ``_LoadDicts()``/``Rebuild()``. Concurrent first-time imports on a fresh
    Windows runner race on ``dicts.dat`` and raise ``EOFError`` in
    ``pickle.load()``.
    """
    try:
        import win32com.client  # noqa: F401
    except ImportError:
        pass


def _write_requirement_manifest(args: tuple[str, str, str]) -> str:
    """Worker: write one part's seat-free ``features.toml`` from its drawing requirements."""
    part, out_features_dir, revision = args
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    manifest = export_features.requirement_manifest(part)
    manifest["drawing"]["revision"] = revision
    manifest["step_sha256"] = "0" * 64
    for feature in manifest.get("features", {}).values():
        if isinstance(feature, dict) and feature.get("faces") == export_features.UNKNOWN:
            feature["faces"] = ["HAF_F0001"]
    target = Path(out_features_dir) / part / "features.toml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(export_features._toml(manifest), encoding="utf-8", newline="\n")
    return part


def stage_workspace(
    staging: Path,
    stems: tuple[str, ...],
    revision: str,
    *,
    process_root: Path = _process_plans.PROCESS_ROOT,
    equipment_dir: Path | None = None,
    workers: int = 1,
) -> Path:
    """Mirror ``cad/process`` and ``cad/config/shop-equipment`` into ``staging``
    and write seat-free requirement manifests for every part ``stems`` serve."""
    import _shop_equipment

    proc_dir = staging / "process"
    out_features = staging / "out" / "features"
    out_features.mkdir(parents=True, exist_ok=True)
    shutil.copytree(process_root, proc_dir)
    equip_src = _shop_equipment.DIRECTORY if equipment_dir is None else Path(equipment_dir)
    shutil.copytree(equip_src, staging / "config" / "shop-equipment")

    parts = sorted({
        part
        for stem in stems
        for part in _process_plans.part_stems(stem, proc_dir)
    })
    work = [(part, str(out_features), revision) for part in parts]
    if workers > 1 and len(work) > 1:
        _prewarm_win32com_gencache()
        with ProcessPoolExecutor(max_workers=workers) as pool:
            list(pool.map(_write_requirement_manifest, work))
    else:
        for item in work:
            _write_requirement_manifest(item)
    return proc_dir


def build_jobs(
    proc_dir: Path,
    html_dir: Path,
    stems: tuple[str, ...],
    revision: str,
    *,
    include_standing: bool = True,
) -> list[list[Any]]:
    """Build ``[stem, tag, prechips_argv]`` for every profile, family placeholder,
    and optionally the shop standing instructions page."""
    html_dir.mkdir(parents=True, exist_ok=True)
    jobs: list[list[Any]] = []
    for stem in stems:
        plan = proc_dir / stem / "plan.toml"
        turning = _process_plans.turning_config(stem, proc_dir)
        extra = [] if turning is None else ["--turning-config", str(turning)]
        for profile in _process_plans.TRAVELER_PROFILES.values():
            out_html = html_dir / f"{stem}-{profile}.html"
            jobs.append([
                stem,
                profile,
                ["traveler", str(plan), "--profile", profile, "--out", str(out_html), *extra],
            ])
        shared_pdf = _process_plans.traveler_pdf_name(stem)
        for part_id in _process_plans.family_parts(stem, proc_dir):
            out_html = html_dir / f"{stem}-placeholder-{part_id}.html"
            jobs.append([
                stem,
                f"placeholder:{part_id}",
                [
                    "traveler",
                    str(plan),
                    "--profile",
                    _process_plans.PDF_PROFILE,
                    "--out",
                    str(out_html),
                    *extra,
                    "--placeholder",
                    part_id,
                    "--shared-file",
                    shared_pdf,
                ],
            ])
    if include_standing and stems:
        standing_html = html_dir / f"{prechips_traveler.STANDING_NAME}.html"
        jobs.append([
            prechips_traveler.STANDING_STEM,
            "standing",
            [
                "standing",
                str(proc_dir / "shop"),
                "--out",
                str(standing_html),
                "--identifier",
                prechips_traveler.STANDING_NAME,
                "--revision",
                revision,
            ],
        ])
    return jobs


def _summary(lines: list[str]) -> None:
    text = "\n".join(lines) + "\n"
    print(text, flush=True)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text)


def run_jobs(
    uv: str,
    version: str,
    jobs: list[list[Any]],
    staging: Path,
    *,
    workers: int = 1,
) -> tuple[int, dict[str, Any], str]:
    """Execute all ``jobs`` inside one pinned ``prechips==<version>`` runner."""
    jobs_file = staging / "jobs.json"
    results_file = staging / "results.json"
    runner_file = staging / "runner.py"
    jobs_file.write_text(json.dumps(jobs), encoding="utf-8")
    runner_file.write_text(_RUNNER_SOURCE, encoding="utf-8")
    cmd = [
        uv,
        "tool",
        "run",
        "--from",
        f"{prechips_traveler.PACKAGE}=={version}",
        "python",
        str(runner_file),
        str(jobs_file),
        str(results_file),
        str(max(1, workers)),
    ]
    completed = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    stderr = (completed.stderr or "").strip()
    if completed.returncode != 0 or not results_file.is_file():
        return 1, {"total": len(jobs), "failures": []}, stderr or (completed.stdout or "").strip()
    data = json.loads(results_file.read_text(encoding="utf-8"))
    return 0, data, stderr


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--stems",
        nargs="+",
        help="enrolled traveler stems to render (default: all _process_plans.TRAVELER_STEMS)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=min(8, os.cpu_count() or 1),
        help="worker processes for manifest generation and prechips rendering",
    )
    parser.add_argument(
        "--skip-standing",
        action="store_true",
        help="skip rendering the shop standing instructions page",
    )
    args = parser.parse_args(argv)

    if _process_plans.PLAN_ERRORS:
        lines = [
            "## Prechips travelers (seat-free)",
            "",
            f"**{len(_process_plans.PLAN_ERRORS)} process plan(s) failed enrolment:**",
            "",
            *(f"- `{stem}`: {detail}" for stem, detail in sorted(_process_plans.PLAN_ERRORS.items())),
            "",
        ]
        _summary(lines)
        return 2

    stems = tuple(args.stems) if args.stems else _process_plans.TRAVELER_STEMS
    if not stems:
        _summary(["## Prechips travelers (seat-free)", "", "No enrolled travelers.", ""])
        return 0

    started = time.monotonic()
    try:
        uv = prechips_traveler._uv()
        version = prechips_traveler.latest_version(uv)
    except RuntimeError as exc:
        _summary(["## Prechips travelers (seat-free)", "", f"Infrastructure error: {exc}", ""])
        return 1

    revision = _config.release_revision()
    with tempfile.TemporaryDirectory(prefix="ha-traveler-ci-") as temp_dir:
        staging = Path(temp_dir)
        manifest_start = time.monotonic()
        proc_dir = stage_workspace(staging, stems, revision, workers=args.workers)
        manifest_s = time.monotonic() - manifest_start
        jobs = build_jobs(
            proc_dir,
            staging / "html",
            stems,
            revision,
            include_standing=not args.skip_standing,
        )
        render_start = time.monotonic()
        rc, data, stderr = run_jobs(uv, version, jobs, staging, workers=args.workers)
        render_s = time.monotonic() - render_start

    total_s = time.monotonic() - started
    if rc != 0:
        _summary([
            "## Prechips travelers (seat-free)",
            "",
            f"prechips {version} runner failed before producing results ({total_s:.1f} s): {stderr}",
            "",
        ])
        return 1

    failures = data.get("failures", [])
    lines = [
        "## Prechips travelers (seat-free)",
        "",
        f"Rendered {data['total']} sheet(s) for {len(stems)} enrolled plan(s) with "
        f"`prechips {version}` in {total_s:.1f} s "
        f"(manifests {manifest_s:.1f} s, render {render_s:.1f} s): "
        f"{len(failures)} failure(s).",
        "",
    ]
    if failures:
        lines.append("### Refused sheets")
        lines.append("")
        for stem, tag, code, detail in failures:
            first_line = detail.splitlines()[0] if detail else f"exit {code}"
            lines.append(f"- `{stem}` ({tag}, exit {code}): `{first_line}`")
            if detail and "\n" in detail:
                lines.append("  ```")
                lines.extend(f"  {line}" for line in detail.splitlines())
                lines.append("  ```")
        lines.append("")
    _summary(lines)
    return 2 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

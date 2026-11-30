"""Post every CAM recipe's NC programs on a seatless CI runner.

Runs ``doit cam:<stem>`` for every stem in ``_cam_programs.CAM_STEMS`` under
``HARMONIC_EXECUTOR=restore-only`` with the remote cache read-only: each part's
native leaves and labelled-STEP bundle (``part:<stem>``,
``package:features:<stem>``) are restored at this checkout's own cache keys,
then ``package:manifest:<stem>`` and ``cam:<stem>`` run here under FreeCAD. A
leaf the cache does not hold fails the job: the PR author builds it on the farm
first. Writes a Markdown summary to ``$GITHUB_STEP_SUMMARY``.

Posts the checkout it runs in (the working directory), which need not be the
one holding this script: CI runs the workflow commit's copy against the PR
head. From the repository root:

``uv run --frozen python .github/scripts/cam_ci.py``
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path.cwd()
sys.path[:0] = [str(REPO), str(REPO / "cad" / "scripts")]

import _cam_programs  # noqa: E402
import dodo  # noqa: E402

if not hasattr(dodo, "RESTORE_ONLY_EXECUTOR"):
    raise SystemExit(
        f"{REPO} predates the restore-only executor (#3886), so it would build "
        "rather than restore: merge or rebase it onto main"
    )

_FAILED_TASK = re.compile(r"^Task(?:Error|Failed) - taskid:(\S+)")


def main() -> int:
    if os.environ.get("HARMONIC_EXECUTOR") != dodo.RESTORE_ONLY_EXECUTOR:
        raise SystemExit(f"set HARMONIC_EXECUTOR={dodo.RESTORE_ONLY_EXECUTOR}")
    if os.environ.get("HARMONIC_REMOTE_CACHE_MODE") != "ro":
        raise SystemExit("set HARMONIC_REMOTE_CACHE_MODE=ro")
    stems = list(_cam_programs.CAM_STEMS)
    stamps = {stem: Path(dodo._canonical_targets(f"cam:{stem}")[0]) for stem in stems}
    for stamp in stamps.values():
        stamp.unlink(missing_ok=True)
    cmd = [
        sys.executable, "-m", "doit", "--continue",
        "-n", str(os.cpu_count() or 1),
        *(f"cam:{stem}" for stem in stems),
    ]
    started = time.monotonic()
    misses: list[str] = []
    failed: list[str] = []
    with subprocess.Popen(
        cmd, cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    ) as doit:
        assert doit.stdout is not None
        for line in doit.stdout:
            sys.stdout.write(line)
            if dodo.RESTORE_ONLY_MISS in line:
                label = line.split(dodo.RESTORE_ONLY_MISS, 1)[1].split()[0].rstrip(":")
                if label not in misses:
                    misses.append(label)
            if match := _FAILED_TASK.match(line):
                failed.append(match.group(1))
    elapsed = time.monotonic() - started
    posted = [stem for stem in stems if stamps[stem].is_file()]
    unposted = [stem for stem in stems if stem not in posted]
    # A miss is reported once, by the leaf that missed; its dependants fail
    # (or never run) because of it. A part's farm target is its feature bundle,
    # which builds the part on the way.
    rebuild = sorted({
        f"package:features:{label.rpartition(':')[2]}"
        if label.startswith(("part:", "package:features:")) else label
        for label in misses
    })
    other = sorted(set(failed) - set(misses))

    lines = [
        "## CAM (FreeCAD, restored feature bundles)",
        "",
        f"Posted {len(posted)} of {len(stems)} CAM stems in {elapsed / 60:.1f} min.",
        "",
    ]
    if misses:
        lines += [
            f"**{len(misses)} leaves are not in the remote cache at this commit's keys.** "
            "This runner has no SolidWorks seat, so it builds nothing. Build them on "
            "the farm from this commit, then re-run this job:",
            "",
            "```",
            "uv run --frozen python farm_build.py run "
            + ",".join(rebuild)
            + ' --display-name "<you> - CAM CI bundles" --leaf-timeout 90',
            "```",
            "",
            "Missing leaves: " + ", ".join(f"`{label}`" for label in misses),
            "",
        ]
    if other:
        lines += ["Failed tasks: " + ", ".join(f"`{task}`" for task in other), ""]
    if unposted:
        lines += ["Not posted: " + ", ".join(f"`{stem}`" for stem in unposted), ""]
    summary = "\n".join(lines) + "\n"
    print(summary)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(summary)
    return 0 if not unposted and doit.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

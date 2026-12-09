"""Post every CAM recipe's NC programs on a seatless CI runner.

Runs ``doit cam:<stem>`` for every stem in ``_cam_programs.CAM_STEMS`` under
``HARMONIC_EXECUTOR=restore-only`` with the remote cache read-only: each part's
native leaves and labelled-STEP bundle (``part:<stem>``,
``package:features:<stem>``) are restored at this checkout's own cache keys,
then ``package:manifest:<stem>`` and ``cam:<stem>`` run here under FreeCAD. A
leaf the cache does not hold fails the job: the PR author builds it on the farm
first. Writes a Markdown summary to ``$GITHUB_STEP_SUMMARY``.

``--probe-only`` is the fail-fast preflight, run before FreeCAD is installed:
it keys every cache leaf of the ``cam:*`` closure with the leaf's own action
(the key that leaf's run would probe), checks the cache for each (presence
only, like ``doit cache_status``) and lists every missing leaf with the one
``farm_build.py run`` command that publishes them all. A leaf keyed on another
leaf's output (``package:features:<part>`` hashes the restored part's exact
bytes) can only be keyed once that output is here, so the preflight restores
each present part whose bundle it must key; a missing part leaves its bundle
missing too. ``--json PATH`` also writes the result (every leaf, the missing
ones and the farm selection) for ``farm_build.py run --ci-prereqs``.

Posts the checkout it runs in (the working directory), which need not be the
one holding this script: CI runs the workflow commit's copy against the PR
head. From the repository root:

``uv run --frozen python .github/scripts/cam_ci.py [--probe-only [--json PATH]]``
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

REPO = Path.cwd()
sys.path[:0] = [str(REPO), str(REPO / "cad" / "scripts")]

import _artifact_cache  # noqa: E402
import _cam_programs  # noqa: E402
import dodo  # noqa: E402

if not hasattr(dodo, "RESTORE_ONLY_EXECUTOR"):
    raise SystemExit(
        f"{REPO} predates the restore-only executor (#3886), so it would build "
        "rather than restore: merge or rebase it onto main"
    )

_FAILED_TASK = re.compile(r"^Task(?:Error|Failed) - taskid:(\S+)")
# The task generators the cam:* closure is drawn from. _closure() refuses a
# closure that reads a generated file none of them produces, so a cam input
# moving to another generator fails here instead of being keyed as absent.
_GENERATORS = ("task_part", "task_package", "task_cam")
_PROBE_THREADS = 16


def _summary(lines: list[str]) -> None:
    text = "\n".join(lines) + "\n"
    print(text, flush=True)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text)


def _farm_command(targets: list[str]) -> str:
    return (
        "uv run --frozen python farm_build.py run "
        + ",".join(targets)
        + ' --display-name "<you> - CAM CI bundles" --leaf-timeout 90'
    )


# --- the preflight -------------------------------------------------------------


def _closure(stems: list[str]):
    """Every task ``cam:<stem>`` needs, from the generators in ``_GENERATORS``."""
    from doit import loader
    from doit.cmd_base import tasks_and_deps_iter
    from doit.control import TaskControl

    namespace = {
        name: getattr(dodo, name) for name in ("DOIT_CONFIG", *_GENERATORS)
    }
    tasks = loader.load_tasks(namespace, allow_delayed=True, args=[])
    control = TaskControl(tasks)  # adds the file_dep -> target task edges
    control.process([f"cam:{stem}" for stem in stems])
    closure = list(tasks_and_deps_iter(control.tasks, control.selected_tasks))
    produced = {target for task in closure for target in task.targets}
    for task in closure:
        if task.calc_dep:
            raise SystemExit(f"{task.name} has calc_dep, which this preflight cannot follow")
        unproduced = sorted(
            dep for dep in task.file_dep
            if dep not in produced and not Path(dep).exists()
        )
        if unproduced:
            raise SystemExit(
                f"{task.name} reads {unproduced[0]}, which no task in "
                f"{', '.join(_GENERATORS)} produces and this checkout lacks: "
                "add its generator to cam_ci._GENERATORS"
            )
    return closure


def _keyed(task) -> list:
    return [
        action for action in task.actions
        if getattr(getattr(action, "py_callable", None), "_remote_cache_action", False)
    ]


class _Keyed(Exception):
    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def _leaf_key(task) -> str:
    """The key ``task``'s own action computes, stopped at its first cache probe.

    The action runs with spans switched off: stopping it inside its
    ``cache.probe`` span would otherwise log and export a failed probe."""

    def capture(key, outputs, label, span, hit="hit"):
        raise _Keyed(key)

    @contextlib.contextmanager
    def no_span(*args, **kwargs):
        yield None

    with (
        mock.patch.object(dodo, "_probe_cache", capture),
        mock.patch.object(dodo._telemetry, "span", no_span),
    ):
        try:
            for action in _keyed(task):
                action.py_callable(*action.args, **action.kwargs)
        except _Keyed as keyed:
            return keyed.key
    raise SystemExit(f"{task.name}: its action reached no cache probe")


def _restore(task) -> None:
    """Run ``task``'s own cache action: a hit restores and stamps its outputs."""
    for action in _keyed(task):
        action.py_callable(*action.args, **action.kwargs)


def probe(stems: list[str]) -> dict:
    """The cache leaves of the ``cam:<stem>`` closures, and which are missing.

    ``missing`` names every leaf the cache does not hold at this checkout's
    keys, including each leaf keyed on a missing one (it can only be built
    after it). ``rebuild`` is the farm selection that publishes all of them:
    the missing leaves no other missing leaf feeds (a bundle builds its part
    on the way)."""
    closure = _closure(stems)
    leaves = {task.name: task for task in closure if _keyed(task)}
    producer = {target: task for task in closure for target in task.targets}
    upstream: dict[str, set[str]] = {}
    for name, task in leaves.items():
        feeders = {producer[dep].name for dep in task.file_dep if dep in producer}
        if stray := sorted(feeders - leaves.keys()):
            raise SystemExit(
                f"{name} is keyed on {stray[0]}'s output, which is not a cache leaf: "
                "the preflight cannot key it without running that task"
            )
        upstream[name] = feeders
    downstream = {name: {d for d, up in upstream.items() if name in up} for name in leaves}

    backend = _artifact_cache._backend()
    if backend is None:
        raise SystemExit("the remote cache is not reachable from here (cache.connect failed)")

    def present(item: tuple[str, str]) -> bool:
        name, key = item
        try:
            return backend.exists(key)
        except Exception as exc:  # noqa: BLE001 - named, then fatal
            raise SystemExit(f"cache probe failed for {name} ({key[:12]}): {exc!r}") from exc

    missing: set[str] = set()
    restored: set[str] = set()
    pending = set(leaves)
    with ThreadPoolExecutor(_PROBE_THREADS) as pool:
        while pending:
            # Everything keyed, however indirectly, on a missing leaf is missing.
            while blocked := {n for n in pending if upstream[n] & missing}:
                missing |= blocked
                pending -= blocked
            ready = sorted(n for n in pending if upstream[n] <= restored)
            if not ready:
                if pending:
                    raise SystemExit(f"cannot order the cache leaves {sorted(pending)}")
                break
            keys = {name: _leaf_key(leaves[name]) for name in ready}  # one at a time
            hits = dict(zip(ready, pool.map(present, keys.items())))
            missing.update(n for n, hit in hits.items() if not hit)
            feeding = [n for n, hit in hits.items() if hit and downstream[n] & pending]
            list(pool.map(lambda name: _restore(leaves[name]), feeding))
            restored.update(feeding)
            pending.difference_update(ready)
    rebuild = sorted(n for n in missing if not downstream[n] & missing)
    return {"leaves": sorted(leaves), "missing": sorted(missing), "rebuild": rebuild}


def preflight(stems: list[str], json_path: str | None) -> int:
    started = time.monotonic()
    result = probe(stems)
    elapsed = time.monotonic() - started
    if json_path:
        Path(json_path).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    missing, rebuild = result["missing"], result["rebuild"]
    lines = [
        "## CAM cache preflight",
        "",
        f"Probed {len(result['leaves'])} cache leaves for {len(stems)} CAM stems "
        f"in {elapsed:.0f} s: {len(missing)} missing.",
        "",
    ]
    if missing:
        lines += [
            f"**{len(missing)} leaves are not in the remote cache at this commit's keys.** "
            "This runner has no SolidWorks seat, so it builds nothing. Build them on "
            "the farm from this commit, then re-run this job:",
            "",
            "```",
            _farm_command(rebuild),
            "```",
            "",
            "From a clean checkout of this commit, `farm_build.py run --ci-prereqs "
            '--display-name "<you> - CAM CI bundles" --leaf-timeout 90` probes and '
            "launches the same leaves.",
            "",
            "Missing leaves: " + ", ".join(f"`{label}`" for label in missing),
            "",
        ]
        # tools/cam_ci_watcher.py reads the counted selection, first so that
        # GitHub's annotation length cap cuts the missing list instead; a
        # count that disagrees with the labels read means a truncated message.
        print(
            f"::error title=CAM cache preflight::farm selection ({len(rebuild)}): "
            + ", ".join(rebuild)
            + f"; {len(missing)} cache leaves missing: "
            + ", ".join(missing)
        )
    _summary(lines)
    return 1 if missing else 0


# --- the run ---------------------------------------------------------------------


def run(stems: list[str]) -> int:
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
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
    ) as doit:
        assert doit.stdout is not None
        for line in doit.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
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
            "Build them on the farm from this commit, then re-run this job:",
            "",
            "```",
            _farm_command(rebuild),
            "```",
            "",
            "Missing leaves: " + ", ".join(f"`{label}`" for label in misses),
            "",
        ]
    if other:
        lines += ["Failed tasks: " + ", ".join(f"`{task}`" for task in other), ""]
    if unposted:
        lines += ["Not posted: " + ", ".join(f"`{stem}`" for stem in unposted), ""]
    _summary(lines)
    return 0 if not unposted and doit.returncode == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--probe-only", action="store_true",
        help="list the cache leaves the cam:* closure misses, then stop",
    )
    parser.add_argument("--json", metavar="PATH", help="with --probe-only: write the result")
    options = parser.parse_args(argv)
    if options.json and not options.probe_only:
        parser.error("--json requires --probe-only")
    if os.environ.get("HARMONIC_EXECUTOR") != dodo.RESTORE_ONLY_EXECUTOR:
        raise SystemExit(f"set HARMONIC_EXECUTOR={dodo.RESTORE_ONLY_EXECUTOR}")
    if os.environ.get("HARMONIC_REMOTE_CACHE_MODE") != "ro":
        raise SystemExit("set HARMONIC_REMOTE_CACHE_MODE=ro")
    stems = list(_cam_programs.CAM_STEMS)
    if options.probe_only:
        return preflight(stems, options.json)
    return run(stems)


if __name__ == "__main__":
    raise SystemExit(main())

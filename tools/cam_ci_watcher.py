"""Close the CAM CI loop: farm-build what a PR head's ``cam`` job missed, then
re-run the job. Opt-in and OMP-free; run it on the farm submitter box (amet)
from a clean checkout of main, in a terminal or a logon scheduled task:

    uv run --frozen python tools/cam_ci_watcher.py [--once] [--dry-run]
        [--max-leaves 16] [--max-active 2] [--poll-seconds 120]

Every ``--poll-seconds`` it lists this repository's open, non-draft, same-repo
pull requests and the recent ``Offline CAM`` runs. For a PR whose CURRENT
head has a run whose ``cam`` job failed at the ``CAM cache preflight`` step, it
reads that step's ``::error`` annotation (the farm selection the preflight
printed), then, once per head:

* skips it when the selection is wider than ``--max-leaves`` (a re-key that
  wide is main's or a release's to build, not one PR's);
* adopts a farm run of that commit that is already running (the author ran
  ``farm_build.py run --ci-prereqs``) instead of launching a second one;
* otherwise waits until fewer than ``--max-active`` watcher runs are in
  flight, then launches ``farm_build.py run <selection>`` (tag ``cam-watch``)
  from a scratch worktree of the head;
* cancels its run when the PR's head moves or the PR closes or turns draft,
  retrying a cancel that did not settle (``cancelling``, still counted);
* when the farm run succeeded and the workflow run has completed (GitHub
  re-runs only completed runs), ``gh run rerun <run> --failed``.

A failed farm run is reported and never retried. State is kept in
``<runs root>/cam-watch/state.json`` (the ``farm_build.py`` runs root), so a
restart resumes where it stopped.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FARM_BUILD = REPO_ROOT / "farm_build.py"
sys.path.insert(0, str(REPO_ROOT))

import farm_build  # noqa: E402

WORKFLOW_FILE = "offline-cam.yml"
JOB = "cam"
PREFLIGHT_STEP = "CAM cache preflight"
# "farm selection (N): a, b; ..." (cam_ci.py preflight). Require the trailing
# `;` so an annotation cut inside the N-th label does not match with a
# truncated label (#4274).
SELECTION = re.compile(r"farm selection \((\d+)\): ([^;]*);")
TAG = "cam-watch"
# Terminal entry states: nothing more to do for that head.
DONE = frozenset({"ok", "other-failure", "skipped", "farm-failed", "rerun", "superseded"})


def _log(text: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"{stamp} {text}", flush=True)


# --- pure decisions ------------------------------------------------------------


def cam_outcome(job: dict) -> str:
    """``pending`` / ``ok`` / ``preflight`` (failed at the cache preflight) /
    ``other-failure`` for one ``cam`` job of the Actions jobs API."""
    if job.get("status") != "completed":
        return "pending"
    if job.get("conclusion") == "success":
        return "ok"
    failed = [step["name"] for step in job.get("steps", []) if step.get("conclusion") == "failure"]
    return "preflight" if failed == [PREFLIGHT_STEP] else "other-failure"


def selection(annotations: list[dict]) -> list[str] | None:
    """The farm selection in the preflight's ``::error`` annotation, if any.
    None when the labels read disagree with the count the preflight printed
    (GitHub cut a long annotation inside the selection) or there are none."""
    for note in annotations:
        if note.get("title") != PREFLIGHT_STEP:
            continue
        match = SELECTION.search(note.get("message", ""))
        if match is None:
            continue
        labels = [label.strip() for label in match[2].split(",") if label.strip()]
        return labels if labels and len(labels) == int(match[1]) else None
    return None


# --- GitHub and the farm ---------------------------------------------------------


def _gh(*args: str) -> object:
    done = subprocess.run(
        ["gh", *args], capture_output=True, text=True, encoding="utf-8", check=True
    )
    return json.loads(done.stdout) if done.stdout.strip() else None


def _farm(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(FARM_BUILD), *args],
        capture_output=True, text=True, encoding="utf-8", check=check,
    )


def open_heads(repo: str) -> dict[int, str]:
    """PR number -> head SHA for open, non-draft, same-repo PRs."""
    prs = _gh(
        "pr", "list", "--repo", repo, "--state", "open", "--limit", "500",
        "--json", "number,headRefOid,isDraft,isCrossRepository",
    )
    return {
        pr["number"]: pr["headRefOid"]
        for pr in prs
        if not pr["isDraft"] and not pr["isCrossRepository"]
    }


def recent_runs(repo: str) -> list[dict]:
    """The newest ``Offline CAM`` pull-request runs (that workflow only, so
    other workflows' runs cannot push an open PR's run off the page)."""
    return _gh(
        "api", f"repos/{repo}/actions/workflows/{WORKFLOW_FILE}/runs"
        "?event=pull_request&per_page=100",
    )["workflow_runs"]


def running_farm_run(commit: str, targets: list[str]) -> str | None:
    """A farm run of ``commit`` already in flight that builds every one of
    ``targets`` (the author's ``--ci-prereqs``, or ours); a focused run of
    other leaves of the same commit does not count."""
    for line in _farm("list", "--state", "running").stdout.splitlines():
        row = json.loads(line)
        if row.get("commit") == commit and set(targets) <= set(row.get("targets", [])):
            return row["run_id"]
    return None


def farm_state(run_id: str) -> str:
    """The run's state; ``missing`` when it has no record (``status`` exits
    2). Any other failure raises, so the poll retries rather than giving up."""
    done = _farm("status", run_id, check=False)
    if done.returncode == 2:
        return "missing"
    if done.returncode:
        raise subprocess.CalledProcessError(done.returncode, done.args, done.stdout, done.stderr)
    return json.loads(done.stdout)["state"]


def _git(*args: str) -> None:
    subprocess.run(
        ["git", "-C", str(REPO_ROOT), "-c", "core.longpaths=true", *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )


def launch(head: str, number: int, targets: list[str], leaf_timeout: int) -> str:
    """One farm run of ``targets`` at ``head``; its run id. A git failure raises
    ``CalledProcessError`` (retried next poll); a refused launch, RuntimeError."""
    root = farm_build.runs_root(None)
    scratch = root / "snapshots" / f"watch-{head[:12]}-{uuid.uuid4().hex[:8]}"
    _git("fetch", "-q", "origin")
    _git("worktree", "add", "--quiet", "--detach", str(scratch), head)
    try:
        done = _farm(
            "run", ",".join(targets),
            "--display-name", f"CamCiWatcher - PR #{number} CAM bundles at {head[:12]}",
            "--leaf-timeout", str(leaf_timeout), "--tag", TAG,
            "--worktree", str(scratch),
            check=False,
        )
    finally:
        subprocess.run(
            ["git", "-C", str(REPO_ROOT), "-c", "core.longpaths=true",
             "worktree", "remove", "--force", str(scratch)],
            capture_output=True, check=False,
        )
    for line in done.stdout.splitlines():
        if line.startswith("farm-run started "):
            return line.split()[2]
    raise RuntimeError(f"farm_build.py run failed (exit {done.returncode}):\n{done.stdout}{done.stderr}")


class Watcher:
    def __init__(self, options: argparse.Namespace):
        self.options = options
        self.path = farm_build.runs_root(None) / "cam-watch" / "state.json"
        self.state: dict[str, dict] = (
            json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
        )

    def save(self) -> None:
        if self.options.dry_run:
            return  # a dry run decides afresh every time
        self.path.parent.mkdir(parents=True, exist_ok=True)
        farm_build.write_json(self.path, self.state)

    def set(self, key: str, **entry) -> None:
        self.state[key] = {**self.state.get(key, {}), **entry, "at": time.time()}
        _log(f"{key}: {entry}")
        self.save()

    def active(self) -> int:
        return sum(
            1 for entry in self.state.values()
            if entry["state"] in ("launched", "cancelling") and entry.get("owner") == TAG
        )

    def tick(self) -> None:
        heads = open_heads(self.options.repo)
        self.cancel_superseded(heads)
        # Runs in flight first, so a finished one frees its --max-active slot
        # for a head queued behind it in this same poll.
        self.advance()
        self.discover(heads)

    def _settle_cancel(
        self, key: str, entry: dict, *, why: str, terminal: str, terminal_why: str | None = None
    ) -> None:
        """Cancel a watcher-owned farm run and transition to ``terminal`` once
        settled; hold in ``cancelling`` while remote leaves or snapshots remain."""
        if not self.options.dry_run:
            done = _farm("cancel", entry["farm_run"], "--why", why, check=False)
            # 0: settled; 2: no such run record, nothing left to settle.
            if done.returncode not in (0, 2):
                _log(f"{key}: cancel of {entry['farm_run']} did not settle "
                     f"(exit {done.returncode}), retrying: {done.stderr.strip()}")
                if entry["state"] != "cancelling" or entry.get("cancel_target") != terminal:
                    fields: dict[str, object] = {"state": "cancelling", "cancel_target": terminal}
                    if terminal_why is not None:
                        fields["why"] = terminal_why
                    self.set(key, **fields)
                return
        fields = {"state": terminal}
        if terminal_why is not None:
            fields["why"] = terminal_why
        self.set(key, **fields)

    def cancel_superseded(self, heads: dict[int, str]) -> None:
        """Our runs whose PR moved on, closed or turned draft: cancel them. A
        cancel that did not settle (exit 1) leaves the entry ``cancelling``:
        still counted against --max-active, ignored by :meth:`advance` unless
        its target is ``farm-failed``, and retried every poll until it settles."""
        for key, entry in list(self.state.items()):
            number, _, sha = key.partition("@")
            if entry["state"] in DONE:
                continue
            head_matches = heads.get(int(number)) == sha
            if head_matches:
                # Still current head: only retry cancels that were started as
                # superseded; farm-failed cancels are retried in advance().
                if entry["state"] != "cancelling":
                    continue
                if entry.get("cancel_target", "superseded") != "superseded":
                    continue
            ours = entry.get("owner") == TAG and entry["state"] in ("launched", "cancelling")
            if ours:
                self._settle_cancel(
                    key,
                    entry,
                    why=f"superseded: PR #{number} head is {heads.get(int(number), 'closed')}",
                    terminal="superseded",
                )
                continue
            self.set(key, state="superseded")

    def advance(self) -> None:
        """Farm runs in flight, then the CI re-run once one succeeded."""
        repo = self.options.repo
        for key, entry in list(self.state.items()):
            if (
                entry["state"] == "cancelling"
                and entry.get("cancel_target") == "farm-failed"
            ):
                why = entry.get("why", "farm run failed")
                self._settle_cancel(
                    key, entry, why=why, terminal="farm-failed", terminal_why=why
                )
                continue
            if entry["state"] == "launched":
                farm = farm_state(entry["farm_run"])
                if farm == "succeeded":
                    self.set(key, state="built")
                elif farm != "running":
                    why = f"farm run {farm}"
                    if entry.get("owner") == TAG:
                        self._settle_cancel(
                            key, entry, why=why, terminal="farm-failed", terminal_why=why
                        )
                        continue
                    self.set(key, state="farm-failed", why=why)
            if self.state[key]["state"] != "built":
                continue
            ci = _gh("api", f"repos/{repo}/actions/runs/{entry['ci_run']}")
            if ci["status"] != "completed":
                continue  # GitHub re-runs only completed runs
            if ci["conclusion"] == "success":
                self.set(key, state="ok")  # someone re-ran it already
                continue
            if self.options.dry_run:
                continue
            done = subprocess.run(
                ["gh", "run", "rerun", str(entry["ci_run"]), "--failed", "--repo", repo],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
            )
            if done.returncode:
                _log(f"{key}: gh run rerun failed (exit {done.returncode}), retrying: "
                     f"{done.stderr.strip()}")
                continue
            self.set(key, state="rerun")

    def discover(self, heads: dict[int, str]) -> None:
        """Current heads whose ``cam`` job failed its cache preflight."""
        repo, options = self.options.repo, self.options
        latest: dict[int, dict] = {}
        for run in recent_runs(repo):
            for pr in run.get("pull_requests", []):
                if heads.get(pr["number"]) == run["head_sha"] and pr["number"] not in latest:
                    latest[pr["number"]] = run
        for number, run in sorted(latest.items()):
            key = f"{number}@{run['head_sha']}"
            entry = self.state.get(key, {"state": "new"})
            if entry["state"] not in ("new", "pending", "queued"):
                continue
            jobs = _gh("api", f"repos/{repo}/actions/runs/{run['id']}/jobs")["jobs"]
            cam = next((job for job in jobs if job["name"] == JOB), None)
            outcome = "pending" if cam is None else cam_outcome(cam)
            if outcome != "preflight":
                if entry["state"] != outcome:
                    self.set(key, state=outcome, ci_run=run["id"])
                continue
            notes = _gh("api", f"repos/{repo}/check-runs/{cam['id']}/annotations")
            targets = selection(notes)
            if targets is None:
                self.set(key, state="skipped", why="no farm selection in the annotation")
                continue
            if len(targets) > options.max_leaves:
                self.set(key, state="skipped", why=f"{len(targets)} leaves > --max-leaves")
                continue
            if adopted := running_farm_run(run["head_sha"], targets):
                self.set(key, state="launched", owner="adopted", farm_run=adopted,
                         ci_run=run["id"], targets=targets)
                continue
            if self.active() >= options.max_active:
                if entry["state"] != "queued":
                    self.set(key, state="queued", ci_run=run["id"], targets=targets)
                continue
            if options.dry_run:
                _log(f"{key}: dry run, would build {targets}")
                continue
            try:
                farm_run = launch(run["head_sha"], number, targets, options.leaf_timeout)
            except subprocess.CalledProcessError as problem:  # git: retry next poll
                _log(f"{key}: git failed, retrying next poll: {problem.cmd}: "
                     f"{(problem.stderr or '').strip()}")
                continue
            except RuntimeError as problem:  # farm_build.py refused or failed
                self.set(key, state="farm-failed", why=f"launch: {problem}")
                continue
            self.set(key, state="launched", owner=TAG, farm_run=farm_run,
                     ci_run=run["id"], targets=targets)

    def loop(self) -> None:
        while True:
            try:
                self.tick()
            except (subprocess.CalledProcessError, OSError, KeyError, ValueError) as problem:
                _log(f"tick failed, retrying next poll: {problem!r}")
            if self.options.once:
                return
            time.sleep(self.options.poll_seconds)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", default="pedropaulovc/harmonic-analyzer")
    parser.add_argument("--max-leaves", type=int, default=16)
    parser.add_argument("--max-active", type=int, default=2)
    parser.add_argument("--leaf-timeout", type=int, default=90)
    parser.add_argument("--poll-seconds", type=float, default=120)
    parser.add_argument("--once", action="store_true", help="one poll, then exit")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="decide and log, but launch, cancel and re-run nothing",
    )
    options = parser.parse_args(argv)
    try:
        farm_build.require_dispatch_enabled()
    except farm_build.LaunchError as problem:
        print(f"cam-watch: {problem}", file=sys.stderr)
        return 2
    Watcher(options).loop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

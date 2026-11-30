# Evidence

Where the receipts are, and how to pull them. **Nothing goes in a draft that
can't be sourced from one of these.**

## In-repo sources

| source | what it proves | how to read it |
|---|---|---|
| `git log` | what changed, when, and why (commit messages here carry context first, then the change, then verification) | `git log --format='%h %ad %s' --date=short` |
| Hindsight (`omp-harmonic-analyzer`) | 130+ findings, mostly bugs that cost real time (replaced the retired in-repo findings archive, still in git history) | `pedropaulovc/hindsight` bank `omp-harmonic-analyzer` |
| `AGENTS.md` | design decisions with their history: several sections end with a history note explaining what was replaced | read the parenthetical asides; that's where the reversals are |
| `cad/docs/` | the engineering assessments: assumptions, known limitations, DFM, tolerances | `cad/docs/known-limitations.md` is the most honest file in the repo |
| `cad/out/reports/telemetry/` | real span durations and log records per build | `traces.jsonl` / `logs.jsonl`, one OTel record per line |
| `cad/out/reports/cache.jsonl` | every cache hit/miss/store, with keys | append-only event log |
| pre-migration usage log (git history) | historical token/cost accounting | inspect via `git log` for the retired usage log; the only defensible source for early cost claims |
| `cad/comparisons/` | how close the model got to the photographs, over time | `scores.json` is a regression trend, comparable within one render engine |

## GitHub sources

```bash
# every merged PR, oldest first
gh pr list --state merged --limit 1000 --json number,title,mergedAt,additions,deletions \
  --jq 'sort_by(.mergedAt)[] | "\(.number)\t\(.mergedAt[:10])\t+\(.additions)/-\(.deletions)\t\(.title)"'

# review comments on one PR (what automated review actually caught)
gh pr view <N> --json reviews,comments

# releases: what shipped, and when
gh release list --limit 100
```

## Useful queries

```bash
# reversals: mechanisms that were built and then removed
git log --format='%h %s' | rg -i 'revert|remove|retire|replace|kill|drop'

# commits that record a wrong claim or reversal (also query Hindsight bank `omp-harmonic-analyzer`)
git log --format='%h %s' | rg -i 'was wrong|turned out|actually|does not|myth|folklore'

# the slowest operations on record (calibrates every perf claim).
# NOTE: records are unordered, so they must be SORTED by duration — `head` on
# the raw file just gives you the first spans written, not the slowest ones.
# Timestamps are ISO-8601 strings with a fractional part, and jq's
# fromdateiso8601 rejects the fraction, so truncate to whole seconds (fine for
# ranking slow ops; use the raw strings if you need sub-second precision).
jq -r '[.name, ((.end_time[0:19]+"Z"|fromdateiso8601)
              - (.start_time[0:19]+"Z"|fromdateiso8601))] | @tsv' \
  cad/out/reports/telemetry/traces.jsonl | sort -k2 -gr | head -20

# Current registered inventory: 149 part families and 8 assembly identities.
# See ../../cad/docs/subsystem-identities.md; registry counts are not task counts.
# how many parts, assemblies, drawings.
# NOTE: do NOT count `build_*.py` — that file set also contains the 8 assembly
# scripts and the probe/motion-study scripts, which is how "115 parts" (wrong)
# got into an earlier draft of the README and the repo description (corrected
# across 8 files in PR #464, "repo: scaffold the five publishing deliverables").
# The build graph is authoritative for task counts, and listing needs no SolidWorks seat.
# Capture ONE listing and count that: a pipeline hides doit's exit status, so a
# run that dies after partial output still prints a plausible number.
set -euo pipefail
tasks="$(uv run python -m doit list --all)"
printf '%s\n' "$tasks" | rg -c '^part:'
printf '%s\n' "$tasks" | rg -c '^assembly:'
printf '%s\n' "$tasks" | rg -c '^drawing:'
```

## Not evidence

- **`agent-sessions-backup/` and any local transcripts.** They may contain
  paths, keys and personal detail, and they are not public. Quote only after
  the user has reviewed the specific quote.
- **Anything recalled from memory.** Look it up instead, even if you think you
  remember it.
- **Impressions of how much AI "did".** There is no defensible measure of that
  and reaching for one is where this genre loses its credibility.

## The counter-evidence habit

Before publishing an essay that concludes something flattering, spend a pass
looking for the record that contradicts it. Reverted commits, review comments
that caught a real bug, and memory files that begin by correcting an earlier
belief are the highest-yield places to look.

# How I used AI to build a 19th-century computer

This is a first-class project workstream: an evidence-backed account of using
LLM coding agents to reverse-engineer, model, verify and document the machine.
It covers what worked, what wasted weeks and what I would not do again.

Current AI-story workstream status and sequencing live in the
[Harmonic Analyzer project](https://github.com/users/pedropaulovc/projects/1).
The publication format remains an editorial decision owned by
[`outline.md`](outline.md): companion book, main-book appendix or blog series.

## Why this is worth writing

This repo is an unusually complete artefact of AI-assisted engineering:

- [149 registered CAD part families](../cad/docs/subsystem-identities.md), generated
  by Python scripts written almost entirely with agents, driving a COM API that
  is famously badly covered by training data.
- A build pipeline, a verification suite, a remote cache, a watchdog and full
  OpenTelemetry instrumentation, all agent-built and all in git history with the
  reasoning attached.
- Hundreds of PRs with automated review comments, so the failures stay on the
  public record instead of getting softened in memory.
- `memory/`, which is 130+ files of hard-won findings, most of them a bug that
  cost real time.
- `AGENTS.md` sections that read as postmortems: mechanisms built, used, then
  deleted, with the reason recorded.

Most writing about AI-assisted engineering is anecdotal; this repo has the
commits, logs, and review threads to back up claims with primary sources.

## The honesty bar

The value here depends on credibility, so:

- Every claim gets a citation: a commit, a PR, a `memory/` file, a telemetry
  number. If it can't be cited, it doesn't go in.
- Failures get at least as much space as successes; successes are common and
  easy to claim.
- No token counts, hours or costs unless they were measured. `memory/usage.jsonl`
  and `cad/out/reports/telemetry/` have real numbers, so use those.
- No "AI wrote 90% of this" style claims. Say what it actually did, at what
  granularity, under what supervision.

## Layout

| path | what |
|---|---|
| [`outline.md`](outline.md) | The series/book plan: themes, arcs, essays |
| [`posts/`](posts/) | Drafts |
| [`evidence/README.md`](evidence/README.md) | How to mine this repo for the receipts |

## Provisional thesis

Agents worked well wherever a tight mechanical feedback loop existed (a failing
gate, a red test, or a render you can inspect) and caused trouble wherever one
did not. Most of the wasted time in this project came from confident work built
on an unverified premise, while broken code itself was rarely the bottleneck.

This thesis is provisional: if the git history and telemetry point somewhere
else, the thesis changes.

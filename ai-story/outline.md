# Outline

Working title: **_Receipts: what actually happened when I built a
nineteenth-century computer with AI agents_**

Format is undecided (companion book, main-book appendix, or blog series). Write
the essays first so they stand alone, and let the material decide the format.

## Arc

A software engineer with no machining experience sets out to reproduce a
machine that has never been documented, using LLM agents for almost all of the
code. After three years of commits, this series documents how that actually
went.

The reader is a working engineer who is tired of both the hype and the backlash
and wants to inspect the actual artefacts.

## Essays

### 1. The premise problem

The most expensive failure mode in this project was confident, well-written,
reviewed code built on an assumption nobody checked: the code was correct given
the premise, and the premise was wrong.

Material: the "load-bearing claims need a repro" rule (recorded in the Hindsight
bank `omp-harmonic-analyzer` and pre-migration git history:
`load-bearing-claims-need-repro`, `no-untested-failure-assumptions`,
`negative-result-positive-control`) and the incidents that produced them, plus
the rule in `AGENTS.md` that code review verifies written code and never
unstated architectural premises (*"It was reviewed" ≠ "the premise was
checked"*).

### 2. Feedback loops are the whole game

Agents performed reliably wherever a gate failed loudly (interference checks,
degree-of-freedom assertions, mass-property fingerprints, and renders you can
inspect) and caused the worst regressions on geometry that looked plausible on
screen while still being wrong.

Material: the `verify:*` and `check:*` suites; the photo-vs-CAD comparison
gallery as the loop that made the model converge; the merge gate in `AGENTS.md`
that requires visual inspection of renders because "the CAD gates prove volumes
and mates, not that the geometry LOOKS like the machine".

### 3. Building the wrong machine twice

Mechanisms built, used, and later deleted, with the reasons recorded.

Material:
- The park drivers: two-sided deferred mates, a `locked` build mode, and a
  release-time 0-DOF closure proof, removed because placement already made the
  build deterministic and the replay path was a recurring bug source
  (historical note `default-free-dof-park-drivers` in `omp-harmonic-analyzer` / git history).
- The COM `task_dep` spine: a topological linearization of every COM task,
  replaced by a file lock, because the fake edges made the dependency graph lie
  (historical note `com-seat-lock` in `omp-harmonic-analyzer` / git history).
- The `subsystems` verify suite: ~95 % duplicate COM work, folded away
  (historical note `checks-perf-value-audit` in `omp-harmonic-analyzer` / git history).

Each design survived review and turned out to be wrong at a level code review
does not reach.

### 4. Working against an API the model has barely seen

The SolidWorks COM API has ~9,000 methods, inconsistent naming, silent `null`
returns instead of exceptions, and thin training coverage. Making an agent
productive against it required offline docs as a bundled skill, a learnings
log, and a rule that a clean build proves nothing until you run it.

Material: the `developing-solidworks` skill, and the SolidWorks entries in the
Hindsight bank `omp-harmonic-analyzer` / git history (`sw-zombie-doc-lock`,
`mate-flip-determinism`, `solidworks-center-rectangle-determinism`,
`hole-wizard-com-recipe`, …).

### 5. The memory problem

130+ files of findings, because agents don't remember and neither do I. What
makes a memory worth writing, what makes it rot, and what happens when a stale
memory sends you the wrong way.

Material: the retired in-repo findings archive in git history and its
replacement Hindsight bank `omp-harmonic-analyzer` (`pedropaulovc/hindsight`,
including `never-final`).

### 6. Performance work nobody asked for

Agents will happily accept a 25-minute build. The real speedups came once
someone looked closely: a 2-second-per-process stall because an OTLP exporter
resolved `localhost` to IPv6 first; a 274-second no-op assembly refresh doing
gates that re-proved a previous save; a cross-machine cache that missed
everywhere because the digest embedded absolute paths.

Material: `AGENTS.md` telemetry section, historical notes
`release-perf-incremental` and `v018-perf-review` in `omp-harmonic-analyzer` /
git history, `cad/out/reports/telemetry/`.

### 7. Review at scale

Hundreds of PRs with automated review: what automated review caught that I
didn't, what it missed, and what it flagged that was noise. The
diminishing-returns finding (`codex-review-diminishing-returns` in
`omp-harmonic-analyzer` / git history) deserves a real count from the PR record.

### 8. What I'd do differently

Written last, after checking the rest of the essays against the repo.

## Themes running through

- Verification is the product: writing the code was cheap, while proving it was
  right took most of the effort.
- Loud failure beats silent fallback: every major setback came from a step
  succeeding silently when it should have errored.
- A shape can pass every check and still be visibly wrong, which is both the
  literal merge-gate rule and a recurring pattern across the build.
- Cost claims require real numbers from telemetry or the pre-migration usage log
  in git history, or they stay out.

## Open questions

- Format: appendix (reaches machinists who don't care) vs blog series (reaches
  engineers who do) vs companion book (most work). Current lean: blog series
  first, collect later if it lands.
- How much machining to include: machining provides a sharp contrast because
  you cannot fake the physical feedback loop. Probably essay 9.
- Timing: publishing during the campaign draws a different audience than the
  book's, which could help or dilute focus.

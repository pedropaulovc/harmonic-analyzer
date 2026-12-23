# AGENTS.md: harmonic-analyzer

> [!IMPORTANT]
> **Start every session by invoking the `/developing-solidworks` skill as your
> first tool call, before answering or editing anything.** It loads the
> SolidWorks COM conventions and pitfalls the rest of this repo assumes you know;
> reading this file isn't a substitute for loading it. If you've already produced
> output this session without it, invoke it now; do not skip it.
>
> **Scope:** this applies to any session that touches `cad/`, `dodo.py`,
> `cad/comparisons/tools/`, or anything COM. A session confined to the prose and
> web areas below (`book/`, `logbook/`, `kickstarter/`, `ai-story/`, `web/`)
> does not need it, but if such a task sends you into `cad/`, load it before
> the first edit.

Orientation for coding agents. Pairs with `cad/docs/pipeline/` (flow diagrams).

## Repository areas (read the local AGENTS.md first)

The repo now carries the CAD reconstruction **and** the publishing project built
on top of it. Each area has its own `AGENTS.md` with rules that override the
general guidance here; read it before working in that area.

| area | what it is | needs SolidWorks | local AGENTS.md |
|---|---|:---:|---|
| `cad/`, `dodo.py`, `cad/comparisons/` | the CAD reconstruction and its build pipeline (**this file**) | yes | — |
| [`book/`](book/README.md) | *A Project for Hobby Machinists* (Quarto), the main machining and publication deliverable | no | [`book/AGENTS.md`](book/AGENTS.md) |
| [`logbook/`](logbook/README.md) | machining curriculum + practice log; feeds the book | no | [`logbook/AGENTS.md`](logbook/AGENTS.md) |
| [`kickstarter/`](kickstarter/README.md) | campaign planning | no | [`kickstarter/AGENTS.md`](kickstarter/AGENTS.md) |
| [`web/`](web/README.md) | interactive simulator (Vite + three.js, driven by the exported GLB) | no | [`web/AGENTS.md`](web/AGENTS.md) |
| [`ai-story/`](ai-story/README.md) | the write-up of building this with AI agents | no | [`ai-story/AGENTS.md`](ai-story/AGENTS.md) |
| `research/`, `cad/docs/` | notes, design policies, findings (agent memory lives in Hindsight bank `omp-harmonic-analyzer` via `pedropaulovc/hindsight`) | no | — |

The portfolio has seven first-class workstreams: CAD, book, machining learning,
physical manufacture, Kickstarter, website and AI story. Learning and
manufacture share `logbook/` because the same bench entries are the evidence for
both; manufacture is still a separate workstream on the project board.

Four rules cut across all of them, because they are what the project's
credibility rests on:

1. **The CAD is the source of truth for geometry.** Read geometry from
   `cad/config/` and `cad/scripts/build_*.py`; never rely on a remembered number
   or read a figure off a render.
2. **The drawing guidelines are a required CAD design standard.** Read
   [`cad/docs/drawing-guidelines.md`](cad/docs/drawing-guidelines.md) (and
   [`cad/docs/traveler-guidelines.md`](cad/docs/traveler-guidelines.md) for
   process travelers) and their repository governance in
   [`cad/docs/drawing-simplicity-policy.md`](cad/docs/drawing-simplicity-policy.md)
   before changing CAD geometry, manufacturing drawings, or travelers. Both
   rubrics are organized by area and section with stable IDs (`[dwg.<area>]` /
   `[dwg.<area>.<section>]` and `[trv.<area>]` / `[trv.<area>.<section>]`):
   implementers and reviewers MUST always reference rubric rules by stable ID
   (for example `[dwg.spec.fit-necessity]`, `[trv.inspect.checks]`), never by
   number. One machine is
   built once: every size starts at the title block and every hole drilled.
   A REAM, a band tighter than the title block, a printed interference or a
   gauge bought for one size must pass `[dwg.spec.fit-necessity]`'s necessity
   test
   (the package's necessity register says what fails if it is `.002 in`
   loose; the sheet does not. The register is part of the part's registry,
   in its own file `cad/config/necessity/<drawing>.yaml` beside
   `cad/config/parts/<part>.yaml`: the parts row is a cache-key input of the
   part and drawing COM leaves, the register is read by the machinist review
   alone, so a reason never rebuilds a part. No recipe may read it;
   `check:recipe` fails if a COM leaf closure does) and take the least
   demanding form (drilled, made to fit, reamed to the bought mate, and only
   last a printed band); no reamer or gauge is bought for one feature
   without an owner ruling. A check in a spec module or a test is held to
   the same test: its entry in `cad/config/checks/<module>.yaml` names what
   fails, what sets its number and its basis
   (`cad/docs/tolerance-policy.md`, "Checks in spec modules and tests"); a
   joint set at assembly is checked after its setting; a check is never
   closed by tightening a part or by a margin smaller than the shop reads.
   Drawing review is
   the last DFM backstop: a finding that exposes a plausible model omission,
   contradiction, or unmanufacturable feature must be reconciled against the
   source CAD and primary evidence instead of papered over on the sheet. Escalate a
   materially ambiguous geometry or process choice to the user. Before asking
   the user to choose a geometry change, include a clear drawing sketch comparing
   the viable options, with relevant dimensions, interfaces, clearances, and
   manufacturing tradeoffs called out where known; never ask an unillustrated
   geometry question.
3. **The logbook is the source of truth for process.** No machining operation is
   written up in the book that hasn't been performed and logged. Agents write
   entries from the user's own session notes after interviewing the user (see
   [`logbook/AGENTS.md`](logbook/AGENTS.md)); every observation and number in
   an entry comes from the user.
4. **Nothing from the 2014 Hammack/Kranz/Carpenter book goes into a commercial
   product.** It is free for *non-commercial* use; the book and the campaign are
   commercial. See `kickstarter/campaign/risks.md`.

> [!IMPORTANT]
> **Manufacturing premise (owner ruling 2026-11-17, Pedro).** Milled parts are
> authored for **CNC milling** on the owner's CNC-converted PM-30MV (FluidNC
> controller, CNCjs sender, Z touch plate as tool setter, 3D touch probe), from
> G-code posted headless with open-source FreeCAD CAM (`cam:<stem>`, shipped
> in every release under `nc/<stem>/`). **Speed of manufacture is the
> priority**, because makerspace mill time costs too much for manual milling;
> the device's historical accuracy is kept. Turned parts stay on the **manual
> lathe** (PM-1127VF-LB). Do not add rules, process text or tooling that
> assume a manual mill, nor a DRO-simulator or handwheel-pendant workflow that
> makes the CNC mill imitate one. The prechips hobby traveler is the part's
> CNC setup sheet.


The **minimum merge gate below applies to changes under `cad/`**; a
prose-only or `web/`-only PR is gated by its own area's rules (and, for `web/`,
a green `npm run build`).

### Tracking: the board owns portfolio status; files own domain facts

Work is tracked in GitHub issues, grouped by milestone and sequenced on the
[Harmonic Analyzer project](https://github.com/users/pedropaulovc/projects/1).
The project is authoritative for workstream status, priority, cross-workstream
dependencies and target dates. Do not repeat labels such as `pre-launch`,
`scaffold` or `in progress` in a README. Link to the project instead.

Repository files remain authoritative for facts that belong next to the thing
being measured:

| detailed fact | source of truth |
|---|---|
| CAD geometry and configuration | `cad/config/` + `cad/scripts/build_*.py` |
| released CAD state | GitHub release + `cad/config/release.yaml` |
| chapter maturity (`stub` / `drafted` / `verified`) | each `.qmd` file's `status:` frontmatter |
| curriculum maturity (`not started` / `in progress` / `competent` / `applied`) | each `logbook/curriculum/*.md` file's `status:` frontmatter |
| observed machining, measurements, hours and failures | `logbook/entries/` |
| parts made and scrap roll-up | `logbook/progress.md`, reconciled from the entries |
| campaign assets, costs and copy maturity | the relevant file under `kickstarter/` |
| website implementation coverage | `web/src/` + `web/DESIGN.md` |
| AI-story structure, post maturity and evidence | `ai-story/outline.md` + `ai-story/posts/` + `ai-story/evidence/` |
| installed shop equipment | `cad/process/shop/*.toml` (prechips records: `common.toml` plus one file per subsystem family) + `cad/config/shop-equipment/*.toml` (facts prechips has no field for); one fact in one file, never a field in both |

When work changes a domain fact, update its repository source first. Then update
the issue or project item and link the commit, entry or source file. A project
item may summarize the next action, but it must not copy a chapter/module status,
measurement, hour count, accepted quantity or scrap count into a board field.
Summary files may present derived roll-ups only when they name the authoritative
source.

Current part and assembly identities follow
[`cad/docs/subsystem-identities.md`](cad/docs/subsystem-identities.md).
Per-part and per-assembly registry files own frozen two-digit
`MHA-<CATEGORY>-<NN>` Numbers and prefixed stems. Assembly drawings use `00`;
fabricated part families start at `01`. A vendor part with one installed form
used by one assembly takes that parent's prefix plus `vn` and is numbered from
`50` within that parent: `dt-vn-cone-lock-knob` is `MHA-DT-VN-51`. SH means
Shared: one native model per supplier-qualified SKU. A SKU qualifies as Shared
when more than one assembly uses it directly, or when its installed members
take more than one modelled form even inside one assembly (the chain's inner
and outer links). It is one
shared `sh-vn-<name>` native model, registry row and drawing package,
`MHA-SH-VN-NN` from `50`; every consumer references it, and the differing
members are named configurations of that one model, never separate
identities. Do not create per-parent copies of a shared SKU, and
do not add compatibility aliases for the retired parent-scoped identities. Use
prefixed underscore stems in task selections and prefixed dashed stems in
filenames. Historical measurements, releases and bench records retain their
original identifiers; use the migration and shared-vendor transition tables to
find the current model and configuration.

Historical plans stay unchanged as provenance, but their opening notice must say
that they are not current status or schedule and must link to the project.

### Issue priorities and labels (every new issue)

Every new GitHub issue must be labeled at creation time (never open an unlabeled
issue). `P1`/`P2`/`P3` labels record issue-level triage severity (while the
project board sequences portfolio priority and target dates); judge priority by
real impact on building and shipping the machine — not by copying a reviewer's
tag (`Codjiflo P3`, `non-gating`, `machinist review FIX`) verbatim.

#### Priority bar (`P1` / `P2` / `P3`)

- **`P1` — Must have:** cannot safely cut, build, assemble, verify, or ship
  without fixing it.
  - Real physical safety or machine-crash hazards: spindle left on during a
    hands-in, vise-open, or MDI step on the NoSpindle PM-30MV; real probe,
    cutter, vise-jaw, or tailstock collisions; unmeasured machine travel or
    home-switch limits needed before cutting.
  - Real part-scrapping or impossible-to-make defects a machinist would not
    trivially catch: wrong purchased SKU/size/alloy, cuts in a measured chatter
    zone, broken workholding or bonding sequence, missing required tooling or
    stock, truly unmachinable geometry, or hard drawing-vs-traveler/assembly
    numerical contradictions.
  - Broken toolchain or hard launch blockers: `doit` silently skipping tasks,
    SolidWorks COM seat crashes/wedges, SolidWorks export bugs corrupting
    printed dimensions, or legal/external release blockers.
- **`P2` — Should have:** real, practical defect or deliverable worth doing
  even though it does not immediately crash a machine or scrap a part — real
  machining, DFM, tolerance, or drawing issues a machinist genuinely cares
  about; dechatter cutting tests; part manufacturing tasks; missing shop
  equipment/inventory records; real build, farm, cache, or test bugs; and real
  `book/`, `web/`, `kickstarter/`, or `logbook/` work.
- **`P3` — Nice to have:** optional polish, cleanup, and pedantic validation
  theater — stale comments, docstrings, or SVG alt text; dead code or unused
  constants; cosmetic SVG/diagram/spacing nits; `re-key-window` cosmetics;
  automated review rule-lawyering (layout-audit spacing, form-2/form-3 or
  necessity-register wording bureaucracy when a machinist can already read and
  make the part); off-the-shelf hardware, Class ZZ pin, unfailing tap-wrench
  headroom, or loose-cut feeler theater (see `#4408`–`#4418`); speculative
  sub-thousandth worst-case stacks on a qty-1 hand-fitted machine; and obvious
  bench hand-holding.
  - Only keep or open a `P3` when it is cheap to fix and prevents accrual into a
    `P1`/`P2` (for example, a safety/crash regression guard, a live shop trap,
    or compounding drift in shared tooling/specs); avoid filing pure pedantry.
- Omit `P1`/`P2`/`P3` only on umbrella `kind:tracker` issues.

#### Labels to apply to every new issue

1. **Priority (exactly one, unless `kind:tracker`):** `P1`, `P2`, or `P3`.
2. **Kind or workstream area (at least one; combine when dual-nature):**
   - CAD / engineering (`kind:*`): `kind:process` (travelers, CAM/NC, stock,
     shop inventory, purchasing), `kind:drawing` (sheets, annotations,
     templates, `ASSEMBLY.md`), `kind:geometry` (solid model shape, features,
     fit-up, kinematics), `kind:tolerance` (bands, stacks, error budgets,
     `cad/config/checks`), `kind:dfm` (makeability, metrology, assembly
     feasibility), `kind:tooling` (required whenever any `*-tl-*` fixture/jig
     part or kit assembly is in scope), `kind:build` (`doit`, farm, cache,
     telemetry, tests, release, review pipeline), `kind:code-health` (refactors,
     dead code, stale comments), `kind:docs` (CAD repo docs), `kind:dechatter`
     (cutting-test sessions/results), `kind:tracker` (umbrella checklists).
   - Non-CAD workstreams (`area:*`): `area:book`, `area:logbook`, `area:web`,
     `area:kickstarter`, `area:ai-story`.
   - Use `kind:*` rather than generic `bug` / `enhancement`.
3. **CAD scope (when targeting 1–5 specific parts or assemblies):** canonical
   dashed stems `part:<stem>` (from `cad/config/parts/<stem>.yaml`) and/or
   `assembly:<stem>` (from `cad/config/assemblies/<stem>.yaml`). If a current
   registry part or assembly lacks a label, create it (`CAD scope: part:<stem>`,
   `#1D76DB`; `CAD scope: assembly:<stem>`, `#5319E7`). Omit `part:*` on
   fleet-wide issues.
4. **Subsystem (always derived from scope, or added directly on subsystem-wide
   issues):** add `subsystem:<xx>` (`ch`, `dt`, `fr`, `ha`, `mg`, `ms`, `pd`,
   `pn`, `sh`, `sm`) for every `part:<xx>-*` and `assembly:<xx>-*` label on the
   issue.
5. **Special / orthogonal labels (only when directly warranted):**
   `needs:owner` (blocked on an owner decision, ruling, or physical shop
   measurement — not merely citing a past ruling), `blocker` (confirmed
   manufacturing/traveler/drawing blocker that must be fixed before cutting),
   `re-key-window` (explicitly deferred to batch with the next COM re-key
   window), `crash margin` (cutter-to-fixture or jaw clearance below safe
   margin), `solidworks-pool` (SolidWorks farm/pool worker, transport, or
   dispatch correctness), `machinist-review` / `machinist-review-evals`
   (drawings awaiting machinist review, or blind-review eval cases).

## Clone with submodules

This repo has submodules (e.g. `references`). Always clone recursively so they
are pulled in:

```
git clone --recurse-submodules <repo-url>
```

Already cloned without `--recurse-submodules`? Initialize them in place:

```
git submodule update --init --recursive
```

## Every new session (do this first)

1. Invoke `/developing-solidworks` first (see the note at the top of this file).
2. Python tooling: always use `uv`.
3. Ground recipe calls in the vendored `PyWin32Adapter` implementation
   (`cad/scripts/solidworks_mcp/`), including its inherited mixins and delegated
   helpers; never infer an adapter method name from a SolidWorks operation.
   Check that every changed call exists and binds with a cheap source-only AST
   census against the adapter, without importing recipes or constructing an
   adapter. The knob-shaft and feed-pinion census is
   `cad/scripts/test_pd_transgear_adapter_contract.py`; it checks every direct
   `adapter.<method>(...)` call instead of an API allowlist. Offline contracts
   do not replace final-source native geometry/readback proof.
4. The dev host is shared: never run `pkill -f <pattern>`. It matches every
   process whose command line contains the pattern, including other worktrees'
   pytest runs that name `test_<pattern>.py` (#3844). Kill by PID or your own job.

## Minimum merge gate (every PR)

During the rolling-main trial, authors prove their own changes before merge.
Except for the narrowly generated-only post-release PR defined below, each PR
must satisfy all requirements here within the CAD scope stated above. An
individual PR or stack does not need a successful full `build` before merging.
Two GitHub Actions workflows run on pull requests and `main` (`Offline gates` on Windows, `Offline CAM` on Ubuntu); both are advisory for now, and a red run must be explained in the PR. `Offline gates` runs the SolidWorks-free `check:*` gates (`check:recipe` split across four jobs; doit state kept between runs, so a gate whose dependencies are unchanged since it last passed is skipped), and `Offline CAM` posts `cam:<stem>` under FreeCAD from feature bundles restored from the remote cache at the PR head's keys: on a PR only the stems whose inputs or cache keys differ from the PR base, on main every stem. `cam` first probes every cache leaf it needs (step `CAM cache preflight`, a few minutes in) and fails there when any is missing; its summary lists them all with the one `farm_build.py run` command that publishes them.

1. **Focused proof:** run the source checks appropriate to the change and the
   affected native leaves when SolidWorks behavior or saved artifacts change.
   Include affected assembly/mating checks when the changed behavior reaches
   them. Identify downstream drawing inputs from the dependency graph or
   cache-miss scope, regenerate affected sheets and record that scope in the PR.
   Review those sheets under the direct/indirect policy below.
   Record the checked commit, commands, results and native artifacts in the PR.
   Focused proof must exercise the changed behavior; compilation or a cache hit
   alone does not establish a new native side-effect.
2. **Remote reviewer approved:** Codjiflo approved the latest push
   (no findings, or its findings were addressed and re-reviewed clean), or
   the PR has used its two completed review rounds and has no open P0/P1, as
   described below.
   Request `@codjiflo review` in a new PR comment; that is the only remote code
   reviewer (no Codex or CodeRabbit). If the default preset is out of quota,
   request the fallback preset named in the
   [Codjiflo README](https://github.com/vezzadev/codjiflo-reviewer#presets)
   (currently the default is `neon-xhigh` and the fallback is `opus-xhigh`:
   `@codjiflo review opus-xhigh`). If Codjiflo itself is not working (down,
   erroring, or no verdict), file a GitHub issue in `vezzadev/codjiflo-reviewer`
   with failure evidence, then run a local review agent with the `e-code-review`
   skill (`/e-code-review`) against the PR's latest head; its clean result
   substitutes for Codjiflo approval for that push only.
   **At most two code-review rounds per PR, except for P0/P1.** This applies to
   all code reviewers combined: Codjiflo and the local `e-code-review` fallback,
   and any other agent reviewer. A round is one completed review that
   returned a verdict. A failed, rejected or still-pending request does not use
   up a round, and it does not count toward the exemption. After the second
   completed round, fix any P0/P1 finding and request another review only to
   clear P0/P1s. Log every remaining P2/P3 finding that clears the bar under
   *Issue priorities and labels* above as a labeled GitHub issue in this
   repository, link the issue from its review thread and resolve the thread
   (for pure pedantry that would be closed as `P3`, note why on the thread and
   resolve it without opening an issue).
   Those findings no longer block the merge. Open P0/P1 findings always block.
   The other gates still apply to the final head.
3. **Visual inspection of renders:** do an eye pass over the rendered PNGs of
   every part/assembly the PR touched (regenerate them if stale or hard to
   read; move the camera off the standard axes when needed). The CAD gates
   prove volumes and mates, but a shape can pass every check and still look
   visibly wrong compared with the real machine.
   **Drawing sheets have a cached machinist-review leaf; an eye pass does not
   replace it.** `check:machinist_review:<stem>` runs in both `build` and `release`
   for every drawing that opts in, on the submitter without a COM seat. It runs
   three isolated blind Claude reviews (Claude staggers the initial request, then
   continues concurrently), then a judge vets every
   finding against the sheet; the aggregate of confirmed findings is the verdict.
   A confirmed finding gates only when at least two of the three runs raised it,
   blockers included (owner ruling 2026-11-17). Only Claude is validated for
   machinist review (reviewer and judge); Codex is not available.
   This replaces the hand-run review command as the pipeline gate, with reports at
   `cad/out/reports/machinist-review/<stem>/<stem>.aggregate.{json,md}`.
   Review is opt-in: a drawing script's module-level
   `MACHINIST_REVIEW = MachinistReviewMode.ENFORCE` fails on `FIX` or `ERROR`;
   `MachinistReviewMode.LEARN` reports warnings without blocking; absent (or
   explicit `MachinistReviewMode.OFF`) creates no review task, so no model
   tokens are spent until a drawing stabilizes and opts in. The declaration is read by AST,
   never by importing the drawing, and mode changes reuse the same cached verdict.
   `FIX` is cached before enforcement, so a rerun cannot roll the reviewers again;
   provider errors are not cached. An explicitly forced refresh that produces no
   cacheable verdict fails even in LEARN mode: it could not publish the requested
   replacement. Reviewer/judge defaults and their prompts are hashed review inputs.
   The review remains exempt from code review's cross-family rule
   (`cad/docs/drawing-simplicity-policy.md`, "The gate").
   Changed drawing sheets require automated machinist review under
   [the direct/indirect sheet policy](cad/docs/drawing-simplicity-policy.md#the-gate).
   Automated machinist review is the default; substituting human machinist
   review requires explicit owner authorization.

**Codjiflo is source-only code review.** Its scope is defined in
[`.codjiflo/code-review/PROMPT.md`](.codjiflo/code-review/PROMPT.md), including
source-level CAD/drawing defects and available SDK/API contracts. It does not
run native generation, tests or visual sheet review, and those author-side
activities are not prerequisites for completing its review. Codjiflo approval
does not certify the native artifacts or provide sheet/machinist signoff.
Authors must still supply the focused proof, render inspection and exact-sheet
machinist review required above before merge; the direct/indirect sheet policy
and owner-authorization requirement for human substitution are unchanged.

**The gates have no required order.** Codjiflo review, local tests and checks,
farm builds and machinist review may run in parallel, in any order the author
prefers: request `@codjiflo review` without waiting for a farm run, and launch
native proof or machinist review while code review is pending. The merge bar is
unchanged: every gate must cover the final head. A push reopens each gate it
affects (code review while the PR still has review rounds left, or while a
P0/P1 is open; proof and sheet review when their inputs re-key), so batch
fixes into one push per round.

**Stacked PRs may share focused native proof and render inspection** when the
tested top commit contains every covered change and the evidence identifies the
covered commits and artifacts. A stack does not require a full build to merge.
Each PR still needs its own Codjiflo review (or the local fallback described
above) of its latest push, under the same two-round cap;
code review is not shared. Drawing reviews retain the direct/indirect sheet
requirements linked above and count only for the exact sheet version merged.
Order the stack so the riskiest change sits on top;
if its focused proof fails, drop it and prove the remainder.
Merge bottom-up and do NOT pass `--delete-branch`:
deleting a parent branch auto-closes the children still targeting it.

**Rebase on `main` proactively.** Check the branch against `origin/main`
(`git fetch origin main && git status`/`git log HEAD..origin/main`) before
starting new work on it, and always before focused native proof and rendering:
a stale branch risks green proof that still conflicts or drifts
(config/digest/cache-key changes on `main` invalidate what you just built).
Rebase (`git pull --rebase origin main`) as soon as you find `main` has moved
instead of waiting for a merge conflict or a failed gate.

### Rolling main and daily releases

The release manager continuously runs the full `build` pipeline on `main`,
including every part, assembly and check. On the farm, run it through
`farm_build.py`, which keeps 8 leaves in flight (`HARMONIC_FARM_PARALLELISM`).

When rolling-main validation fails, the release manager attributes the failure.
If the repair is simple and bounded, delegate it immediately for a prompt
roll-forward; otherwise roll back the attributable PR. Keep releases blocked
until main is green. Publish the daily release only from a main commit whose
full build and all release checks passed, using artifacts from that commit.
This trial changes PR merge policy only; the build graph, executors, cache
contracts and release qualification stay unchanged.

## Initialize the project (uv)

This repo is a **uv project** (`pyproject.toml` + `uv.lock` at the root). One
command builds the environment from the lockfile without manual `pip install`:

```
git submodule update --init   # optional: ./references (the comparison gallery)
uv sync                       # core deps + the dev group (pytest) — everything the pipeline needs
```

`uv sync` creates `.venv/` (gitignored) and installs everything pinned in
`uv.lock`: `doit`, `pyyaml`, `pillow`, `numpy`, `trimesh`, `matplotlib`,
`pytest`, plus the Windows COM bindings (`pywin32`, `comtypes`). After editing
`pyproject.toml`, re-run `uv sync`; commit `pyproject.toml` **and** `uv.lock`
(never `.venv/`).

## SolidWorks is the source of truth (CadQuery is local-only)

This codebase builds its CAD **primarily with SolidWorks** via the COM API; the
SolidWorks parts/assemblies are the only artefacts that ship. When a SolidWorks
seat isn't available, you MAY use **CadQuery** as a head-less stand-in to
prototype or eyeball a part's geometry, **for local development ONLY**.

**No CadQuery code may be merged.** Keep stand-ins out of commits and PRs; the
SolidWorks build script stays the single tracked source for every part. (Any
CadQuery file that lands on a branch must be removed before merge.)

## The pipeline is one doit graph

`dodo.py` (repo root) drives the **whole** pipeline: build -> verify -> export
-> release. There is no separate orchestrator and no hand-run scripts for the
happy path; every stage is a doit task. Run it through uv:

```
uv run python build.py --local-seat              # = `build` on this machine's own seat
uv run python build.py --local-seat -n 4         # local seat only: check:* fanned out in parallel
uv run python build.py --local-seat build_bare   # quick: parts + assemblies only
uv run python -m doit check:math  # one SolidWorks-free gate (no SW needed)
uv run python build.py --help     # the local wrapper's options, then doit's commands
uv run python farm_build.py --help  # the farm CLI: run / watch / status / list / cancel
```

The SolidWorks-free `check:*` gates and the comparison/diff tooling run from this
`.venv` with nothing else installed; the COM tasks (`part:`/`assembly:`/`drawing:`/
`verify_soundness:`/`verify:`/`export`/`package:release`/`package:features:`)
need a SolidWorks seat, either this machine's own (`build.py --local-seat`,
always local) or the build farm's (`farm_build.py`, which is how a seatless
machine runs them).

**Local native work needs the opt-in (#3946).** A local doit run never starts,
attaches to or drives SolidWorks unless `HARMONIC_LOCAL_SEAT=1`
(`build.py --local-seat` sets it). Without it a COM leaf the remote cache
misses fails in `_com_seat`, before the seat lock or any launch, with
`[local seat refused] <label>` and the `farm_build.py run <label>` to use
instead; a cache hit still restores. That applies to every target whose
closure reaches a COM leaf, not only the COM groups themselves: see the task
table. Opt in only when this machine's seat is yours to use: the owner's
workstation shares one SOLIDWORKS licence with a farm worker, and a seat
already running there is the owner's session. A diagnostic that takes `dodo._com_seat`
directly needs the same opt-in. Farm workers opt in through `build.py`'s
farm-execution mode (the only way a worker runs a leaf, on the pool's seat);
the farm submitter dispatches COM leaves and never takes a local seat.

`check:graph` includes the SolidWorks-free part-coverage contract
(`cad/scripts/test_part_coverage.py`). Every non-tooling part must be reachable
from the final assembly in `ASSEMBLY_ORDER`; shop fixtures (`*_tl_*`) must never
appear in machine assembly references or BOMs (#1239). A shop tool may stand
alone or belong to its own `*_tl_*` kit assembly, which references only fixture
parts and stays outside the top assembly's tree (`_buildgraph.MACHINE_ASSEMBLIES`)
(owner ruling 2026-11-17, #2885). Every part and assembly needs a
drawing sourced from its own model kind, except standard hardware: a tier-1 part
in `cad/config/hardware.yaml` is delivered as its `HARDWARE.md` row
and must not keep a drawing. The named `PART_DRAWING_EXEMPTIONS`
mapping exempts only consumable `pd_platen_paper`, and rejects exemptions for
missing parts or parts that already have drawings.

The `check:recipe` source contracts also cover tooling fixtures. When a builder
loops over fit bands, register its module-level source expression in
`test_fit_bands.py::LOCAL_BAND_SOURCES` (`each` for tuples, `values` for mappings).
Bands used only by indexed inspection/stack calculations belong in
`INDEXED_FIT_BANDS`, which validates them too; do not place them in the non-fit
exemptions. Keep names passed to `blank_reference_geometry` literal at their
authoring site so the offline stale-feature check can see that the builder
creates them.

**When `HARMONIC_FARM_DISPATCH=off`, build locally.** That is the owner's setting on
`amet` since 2026-12-22: the farm's VMs are deallocated, `farm_build.py run` exits 2,
and wherever this file says to use the farm, run
`uv run --frozen python build.py --local-seat TARGET...` instead (releases included:
the same prerequisite targets, built in the release worktree itself). Do not start
the VMs or unset the variable without the owner's say-so.

**Every farm build goes through `farm_build.py`** (the full contract lives in
[`DEVELOPING.md`](DEVELOPING.md#farm-builds-farm_buildpy)):

```
uv run python farm_build.py run part:pn_pen_rod --display-name "Owner - Why" --leaf-timeout 90
uv run python farm_build.py watch <run-id | tag>     # exit 0 succeeded, 20 failed, 21 launcher-died, 22 cancelled
uv run python farm_build.py status <run-id | tag>    # one JSON status
uv run python farm_build.py list [--tag T] [--state S]
uv run python farm_build.py cancel <run-id | tag> --why "superseded by <sha>"
```

- `run` builds the **pushed, clean HEAD** of this worktree (`--worktree` picks
  another). It refuses before writing anything (exit 2) on a dirty tree, a HEAD
  not on origin, `release`, a `name=value` or empty target, a missing/invalid
  `--display-name` (nonblank, single-line, ≤160 characters; owner/session plus
  reason, e.g. `'InchPD - Add detail view to pd_transgear_stub v3'`) or a
  `--leaf-timeout` outside 1-180 minutes. It then starts a detached supervisor
  and returns once the build has passed its preflight and registered with the
  FIFO coordinator (exit 0), or with the build's own exit code if it stopped
  first. The supervisor survives the caller and every harness deadline, so no
  OMP service or `persist` is needed to launch; `watch` is the long-running part
  (run it with no timeout, or poll `status`).
- Right after pushing a PR head, `run --ci-prereqs` (no TARGETs) runs the CAM CI
  job's own cache preflight on a fresh snapshot of HEAD and launches one run of
  exactly the leaves that job would miss (tag `ci-prereqs`), or exits 0 when the
  cache already holds them all.
- Preflight (inside the build, before any farm side effect): doit parses the
  targets (an unknown target exits 3); every would-be leaf in the requested
  closure is checked against the pool's `agent/protocol.py` `leaf_admitted`;
  forced refreshes must name cache-keyed leaves in the closure; the
  `check:undefined_names` Ruff scan must pass; the fleet must advertise protocol
  **7** (`farm.py agents --json`). Any refusal exits 2.
- Forced overwrites: `--force-cache-refresh 'part:pn_pen_rod'
  --force-cache-refresh-reason 'Owner - Why the cached result is replaced'`.
- Records live under `%LOCALAPPDATA%\ha-farm\runs\<run-id>\` (override with
  `--runs-dir`/`HARMONIC_FARM_RUNS`; must be outside every worktree): `run.json`,
  `build.log`, `build.json`, one `leaves/*.json` per farm workflow, `status.json`
  and the build's `out/` (its `cad/out`). The worktree's own `cad/out` is untouched.
- Prove one real remote leaf before fanning agents out over the farm; a green
  `check:math` or a submitter cache hit dispatches nothing.
- A target with a COM leaf anywhere in its closure (last column of the task
  table below, e.g. `check:features_bound`) builds natively when that leaf
  misses the cache, so run it through `farm_build.py run` unless this machine's
  seat is yours. Locally it builds only with `build.py --local-seat`
  (`HARMONIC_LOCAL_SEAT=1`); without that opt-in the miss stops before
  SolidWorks with the exact `farm_build.py run <label>` to launch.
- Never target `build` inside a dev/test loop: a miss cascades into
  `assembly:ha_harmonic_analyzer` and the other slowest leaves. Launch only the
  leaves the change touches (`run drawing:dt_cone_gear drawing:pd_transgear_arm`;
  doit pulls in their real dependencies).
- Hand off the run id (or `--tag`). `launcher-died` means the local outcome is
  unknown and remote leaves may still run, never that they were cancelled; only
  `cancel` stops them, and it exits 1 (retry it) while any leaf is unaccounted for.

## Task groups (the prefix tells you if the task itself needs SolidWorks)

"Needs SolidWorks" is the task's own action. Selecting a task also runs its
dependencies, so a SolidWorks-free task whose closure reaches a COM leaf (last
column) triggers a native build when that leaf misses the remote cache: on the
farm under `farm_build.py`, on this machine only with the local-seat opt-in,
and otherwise it fails fast naming the farm run.

| group | needs SolidWorks | takes the COM seat lock | farm-dispatchable | closure reaches COM leaves |
|-------|:---:|:---:|:---:|:---:|
| `part:<stem>`, `assembly:<stem>`, `drawing:<stem>` | yes | yes | yes | yes |
| `verify_soundness:<stem>`, `verify:kinematics` | yes | yes | yes | yes |
| `export`, `package:release` | yes | yes | yes | yes |
| `package:features:<stem>` (one isolated labelled STEP + face inventory) | yes | yes | yes | yes |
| `package:features` | no (aggregator) | no | — (its leaves are) | yes |
| `package:manifest:<stem>` (binds declarations into `features.toml`), `package:manifest` | **no** | no | no (submitter-side) | **yes** (`package:features:<stem>`) |
| `verify:soundness` | no (aggregator) | no | — (its leaves are) | yes |
| `check` (SolidWorks-free group: every offline `check:*` below, excluding `check:features_bound` and `check:machinist_review:<stem>`) | **no** | no (parallel) | no (runs locally) | no |
| `check:math`, `check:config`, `check:graph`, `check:undefined_names`, `check:nameplate`, `check:numerals`, `check:recipe`, `check:cache`, `check:telemetry`, `check:watchdog`, `check:flagonly`, `check:partiso`, `check:inert`, `check:budget` | **no** | no (parallel) | no (runs locally) | no |
| `check:verify_telemetry` | **no** | no (opt-in; NOT in build/release; inside `check`) | no | no |
| `check:machinist_review:<stem>` (standalone, outside `check`; one cached aggregate per drawing; opt-in enforcement) | **no** | no (parallel) | no (submitter-only) | **yes** (`drawing:<stem>` and its model) |
| `prechips:<stem>` (enrolled process travelers; in `build` and `release`, NOT in `build_bare`) | **no** (latest PyPI prechips via `uv tool run`; headless Edge/Chrome prints the hobby PDF) | no (parallel; needs its own scoped `features.toml`) | no (submitter-only) | **yes** (`package:features:<stem>`) |
| `cam:<stem>` (enrolled NC programs; in `build` and `release`, NOT in `build_bare`) | **no** (needs FreeCAD 26.3+: `$HARMONIC_FREECAD` or a discovered `freecadcmd`; fails loud without it) | no (needs its own scoped `features.toml`) | no (submitter-only; no worker has FreeCAD) | **yes** (`package:features:<stem>`) |
| `check:features_bound` (standalone, outside `check`) | **no** | no (release only; validates scoped face refs and identical full STEP copy) | no | **yes** (`export`, every `package:features:<stem>` and the parts behind them) |
| `gallery` | **no** (Blender + GPU) | no | no (submitter-only; no worker has Blender) | **yes** (`export`) |
| `cache_status` | **no** | no (diagnostic) | no | no |
| `build` (default), `build_bare`, `release` | meta | — | no (`release` publishes) | yes |

The `check:*` pytest subprocesses disable `cacheprovider` at their shared command
definition in `dodo.py`; these gates do not use `--lf`/`--ff`. Under parallel
`doit -n N`, pytest's root-level `pytest-cache-files-*` atomic rename can race
another gate's Windows collection `lstat`, even with an explicit test-file path.
Keep this policy on the gate commands instead of global pytest configuration, so
local interactive pytest retains its cache and unrelated CAD recipes do not
re-key.

`package:features:<stem>` exports a bundle for every part with its own drawing
(`export_features.SUPPORTED_PARTS`: `draw_<stem>.py` beside `build_<stem>.py`,
131 parts; `test_part_coverage` holds it equal to the registry's part drawings).
The COM leaf reads no drawing: it labels every native face (`HAF_F####`),
writes `cad/out/features/<stem>/<dashed-stem>.STEP` and its
`<dashed-stem>.faces.json` inventory (each label's native geometry, bound to the
STEP's sha256), plus one STEP and inventory per non-default registry member, and
uses `uptodate: [False]` to reach the cache probe even with existing local
targets. Its key is the generic exporter closure, the config it reads for that
part and the native part identity. The seat-free `package:manifest:<stem>`
(`export_features.py <stem>`) then runs the drawing's face selectors over the
inventory and writes `features.toml`; it is a plain uncached doit task.
Parts whose `draw_<stem>.py` has module-level
`_feature_requirements.requirement(...)` declarations beside its printed drawing
requirements (`DECLARED_PARTS`, derived by import-free AST discovery instead of
a maintained part list) list features; every other part's
manifest has an empty `[features]` table and reads no drawing. Source-path
construction is also static: neither operation imports draw modules during graph
loading. Each declared manifest depends on its own **entire draw-module
closure** and cited-module/config inputs. A draw-only edit re-runs only that
part's manifest task, never a COM leaf; shared `_drawing_common`, layout-audit,
`_pdf_ink` or drawing-helper edits re-run every declared manifest task.
`Requirement` returns are registry descriptors for inspection or explicit
consumption and do not wire the print path automatically: the rocker consumes
datum/rod-FCF fields and checks four imported native precisions against them.
Feature precision requires explicit `part_metadata.precision_sources`; printed
literals cite their actual notes or drawing function authority instead of
unrelated numeric symbols. Retained non-printed process values cite their route
or native authority without claiming new sheet text.
`package:features` and `package:manifest` are seat-free aggregators.
Python citations are `file.py#symbol` (no line numbers); YAML citations
resolve scalar key paths. Missing cited symbols fail loudly. The manifest's
`step_sha256` binds the raw adjacent STEP; this self-contained bundle is the
consumer artefact. Full `export` waits for the labelled STEPs, checks each
against its inventory and copies their exact bytes into its separate neutral
inventory; it reads no manifest or draw closure. The release-only
`check:features_bound` validates scoped recorded face refs, requires two rocker
pivot-bore patches and identical scoped/full STEP bytes, and reports both
digests. Release staging copies the verified scoped bundles under `features/`.
`check:features_bound` is HA-owned: it checks each inventory against its STEP,
part identity, the adjacent STEP name and sha256, the release revision (an
older one is a stale bundle), a non-empty features table for a declared part
(an empty one for any other) and that each feature's faces exist in that STEP
and cover every face their labels carry; neither it nor `export_features`
validates against a prechips schema.
Without SolidWorks or a farm run, `cad/scripts/fetch_features.py <stem>` fills
`cad/out/features/<stem>/` from the latest release (range-reads only that
bundle; releases after v50 carry every drawn part's), rebinds `features.toml`
to this checkout's declarations, and reports it STALE, writing nothing (no
override), when the part's geometry moved since that release or the release
predates face inventories (every release cut before #3232; it can be neither
rebound nor validated offline). Every bound `features.toml` records its
geometry inputs' digests; `prechips_traveler.py` and `cam_nc.py` refuse with
exit 2 a bundle built from other geometry or recording none (#3668), and
`fetch_features.py --check <stem>` reports it without fetching.

Each part whose `cad/process/<stem>/plan.toml` is not a placeholder (no
`revision = "placeholder"`; `_process_plans.TRAVELER_STEMS` is derived from the
plan files, so enrolling is writing the plan; the rocker strap, `ch_rocker_strap`,
is the first part enrolled under the CNC premise) has a `prechips:<stem>` task.
Its hobby sheet is the part's CNC
setup sheet: the setups, workholding and zeros the NC programs assume.
`build` runs every one, so each build that
produces the drawing PDFs also produces the traveler PDFs; `build_bare` runs
none. `release` runs every one too
and ships each part's hobby sheet as `travelers/<slug>-traveler.pdf` in the
bundle (owner ruling 2026-11-14, superseding the 2026-11-11 ruling that releases
carry no travelers). A family plan (one `cad/process/<family>/plan.toml` for
near-twin parts made on shared setups; `sh_column_clamp` serves both column
clamp halves, owner rulings 2026-11-24) enrols its family stem: its task
renders the shared sheet once and a one-page placeholder
`<part slug>-traveler.pdf` per part that points to it, and a release ships
all of them (`cad/process/README.md`, Family plans). prechips still stays out of `uv.lock`
([#2502](https://github.com/pedropaulovc/harmonic-analyzer/issues/2502): every
prechips release changed the lock, which until #2882 re-keyed every `check:machinist_review:*`).
The plans, the shop directory `cad/process/shop/` and the setup pictures stay in HA. The task runs
`cad/scripts/prechips_traveler.py <stem>`, which runs prechips outside the
project environment with uv's tool runner, always the latest PyPI release:
`uv tool run --from prechips@latest` resolves that release (`@latest` revalidates
uv's cached index and ignores a `uv tool install`-ed copy; a bare
`--from prechips` may reuse either), whose version the wrapper logs once and
records on its spans as `prechips.version`. Then
`uv tool run --from prechips==<version> prechips traveler cad/process/<stem>/plan.toml`
runs twice from the same plan: `--profile pro` writes
`cad/out/travelers/<stem>/traveler.html` and `--profile hobby` writes
`traveler-hobby.html` with the plan's setup pictures
(`cad/process/<stem>/diagrams/*.svg`, which are task inputs). uv's own failures
exit 1, never 2: no `uv` or no PyPI before any sheet, or a render whose
`uv tool run` failed before prechips ran (uv's `error:`/`×` diagnostic).
A headless Edge or Chrome (`HARMONIC_PDF_BROWSER` overrides discovery) then
prints `traveler-hobby.html`, at the sheet's own `@page` Letter size and
margins, to `<slug>-traveler.pdf` beside it (`<slug>` is the dashed stem). No
browser (checked before any sheet) or a failed print also exits 1 and removes
every output.
prechips itself is stdlib-only: no FreeCAD, no geometry kernel, no report or
hash certificate. The plan reads its CAD values from the part's
`features.toml`, which must exist under `cad/out/features/<stem>/` (from a
build's `package:manifest:<stem>` task, the task's only dependency, or fetched
seat-free from a release by `cad/scripts/fetch_features.py <stem>`), and its machines, tools, settings
and gauges from the shop directory `cad/process/shop/` (prechips merges its
`*.toml` by section and refuses a key defined in two files; HA reads it through
`_process_plans.load_shop()`). Run `uv run --frozen python -m doit prechips:<stem>` for
an enrolled part, or by hand
`uvx --from prechips@latest prechips traveler cad/process/<stem>/plan.toml --profile hobby --out <file>`.
Owner rulings (Pedro): the prechips cutover is a
clean cutover that deleted the legacy machinery, including the #1413
placeholder release refusal and the PROVISIONAL sheet stamp; and for prechips
shop data, "no pedantism of not measured value inferred; if it is in the
inputs they will be considered" (2026-11-10). Shop values are used as
written, with no measured/placeholder provenance, and they are HA's own
recorded values (the deleted inventory's, where it had one; tool diameters stay
nominal), never prechips example values. Only exit 0 from both profiles and a printed
PDF passes; exit 2 from either profile is a prechips refusal (bad input or a failed
enforced check) and leaves no traveler file nor a stamp. The task is not cache-keyed and always runs when asked
(`uptodate: [False]`), because its generator version floats. Each plan's `[cad]` table names a neutral prechips
adapter and the manifest's `part` id; see `cad/process/README.md` for
which release brought each binding. prechips adapters are tied to the manifest's
contents, so a drawing change that alters a part's manifest requirements needs
a prechips adapter release before that part's traveler passes again.
A generated traveler is not machining approval.
See [feature exports and travelers](cad/docs/pipeline/features-travelers.md).

Each part with a `cad/process/<stem>/cam.py` (`_cam_programs.CAM_STEMS` is
derived from the recipe files, and each needs an enrolled plan; the rocker strap
is the first) has a `cam:<stem>` task, run by `cad/scripts/cam_nc.py`.
`build` and `release` run every one (`build_bare` none), on the submitter
like `prechips:<stem>` and `gallery`: no farm worker has FreeCAD, so the
submitter needs FreeCAD 26.3+ and the task fails loud without it. `release`
ships each part's outputs under `nc/<stem>/` beside
`travelers/<slug>-traveler.pdf`, and the cut fails if any is missing or
stale. A family plan has one recipe: it posts the programs its parts share
once, with each part's own, into the one `nc/<family stem>/` under one
manifest that binds every part's feature bundle, and one T number names one
tool in every file. Its recipe,
`cad/process/<stem>/cam.py`, derives every part dimension, cut step, cutter
diameter, speed and feed from the part's `features.toml`, its `plan.toml` and
the shop directory; constants that neither record carries are named in
the recipe. The driver writes the recipe's context to a JSON job spec and runs
headless FreeCAD (`freecadcmd` 26.3+, from `$HARMONIC_FREECAD` or the newest
discovered `FreeCAD <version>` install; it fails loud when there is none) on
`_freecad_cam_runtime.py`, which builds one CAM Job per program section and
posts through the PM-30MV machine definition
(`cad/config/shop-equipment/pm-30mv.fcm`: FreeCAD's machine-based `generic` post,
which also refuses a spindle speed outside 100-2800 rpm) in inches (`G20`, 4 places; owner ruling
2026-11-29: every file in inches, never `G21`; recipes compute in mm and their
manual sections are written in inches by `_gcode.to_inches`), joining a
program's sections into one file:
`M5`, a `%msg` and `M6 T<n>` at a new tool (CNCjs pauses there under its
"Ignore M6" policy and shows the `%msg`; the operator runs the tool-change
macros, which leave `G21 G94 G90 G49` and the head parked over the tool
setter), then `G17 G20 G90 G94 G54` and a `G0` to the section's first X Y
before any Z move (`_gcode.resume_after_tool_changes`; every feed carries its
F), a `%msg` and `M0` at a hand-set speed change, and the recipe's own manual
sections (operator stops, touch-probe zeroing). Every `M0` and `M6` follows a
CNCjs `%wait` (`_gcode.prepare_for_sender`, held by `_gcode.check_stops_wait`):
CNCjs streams a planner's worth of moves ahead and would otherwise pause, and
show the stop, when it queues the line, while the previous tool still cuts. A file may also be one
manual section alone, a hand-tap stop: it loads its tool first (`M6`), retracts
with `G53 G0 Z`, rapids over the hole and ends `M30` so the controller is Idle
where FluidNC allows jogging, proved by `_gcode.check_tap_stop`. The driver then
checks every file, and every tool section (`FILE@k`), against the recipe's
`expectations` (`_gcode`, which reads inch files back in mm), holds every
file to `G20` (`_gcode.check_inches`) and every `M6` to that resume
(`_gcode.check_tool_change_resume`), logs each program's
cutting / air-at-feed / rapid minutes, and writes
`cad/out/nc/<stem>/cycle_times.json`
and `manifest.json` (freecadcmd's console output stays in `freecadcmd.log`
there). Any failed check removes every output. Rule T-grip (owner ruling
2026-12-12, `cad/config/shop-equipment/cnc.toml` cnc.vise-grip: the lowest
milled Z at the vise jaws at least 1/8 in over the jaw tops, on the owned
parallel leaving the least such air) is reported per vise setup into
`grip.json` beside the programs (a report, not a task output, kept even when
a check fails) with a warning per setup that breaks it; a recipe declaring
`ENFORCE_GRIP = True` fails on it, except on the setups its `GRIP_WAIVERS`
waives by plan setup id (a waiver whose setup complies fails too).
`cad/scripts/grip_census.py [<stem> ...]`
prints the same report as Markdown for every stem from programs already
posted under `cad/out/nc/`, without FreeCAD. The task's file deps include
the feature bundle, so a CAD change re-posts the programs; the FreeCAD
version and the post file FreeCAD loaded are recorded without entering the
cache key. The FreeCAD positive control, `test_cam_nc_freecad.py`, is in no
`check:*` gate: run it by hand after changing the driver, the runtime or
FreeCAD. The generated NC is never committed. Like a traveler, it is not
machining approval: prove each program in air and check the setup against the
traveler first.

- `build` is the **one** fully-safe entry: every part + assembly + every gate
  (`verify.py` has no `--suite all` anymore; `build` replaced it). It has
  the SAME closure under both executors: every COM task, gates included, is a
  cache-keyed leaf, so `farm_build.py run build` runs the whole thing without a
  local seat.
- On the farm each leaf gets the `--leaf-timeout` budget `farm_build.py run`
  requires (1-180 min). A cold
  run (nothing in the remote cache, workers that must shallow-fetch the exact
  commit and synchronize the locked external environment, and a cold SolidWorks
  start) needs more (the slowest measured pre-migration leaf was `part:fulcrum_keeper`
  at 61.5 min), so give a cold run a generous budget (90); the farm clamps the
  request to 60 s to 3 h. Too small a budget on a cold run costs one retry and
  then a `platform`-style failure per slow leaf.
- `build_bare` = parts + assemblies only (fast, no export). In `rw` cache mode
  each rebuilt assembly still runs its in-leaf soundness battery (see "Verify
  suites"); `build_bare` schedules no standalone gate.
- `release` is opt-in: `doit release` defaults to the next `vNN`; pass an
  explicit tag/options after `--` (for example, `doit release -- v22 --draft`).
  Its COM half is the `package:pack` + parallel `package:stamp:solidworks` /
  `package:stamp:slddrw` leaves (aggregated seat-free by `package:release`).
  The release action and publisher run on the submitter, precompute README
  images before the tag, and install them with the `next_revision` bump only
  after publication succeeds.
- The release follow-up PR is exempt from the ordinary PR requirements ONLY if its
  entire diff is the `cad/config/release.yaml` `next_revision` bump and generated
  README image files. It may merge immediately. Plan or shop changes, code,
  prose, docs, README markup/layout or any other change stays in an ordinary PR
  and MUST satisfy the ordinary PR requirements.
- Merging that follow-up re-keys ONLY the two per-tree stamping leaves
  (`package:stamp:solidworks` and `package:stamp:slddrw`, plus seat-free
  `package:manifest` and `prechips:*` tasks on the submitter): ordinary builds
  carry constant `DEV`, so `part:*`, `assembly:*`, `drawing:*`, `verify_*`,
  `package:features:*`, `export`, and `package:pack` stay warm across release
  bumps (#3734). No post-release warm-up `build` is needed and open PR farm
  evidence stays valid by key.
- For a farm release, run only
  `build export package:release package:manifest check:features_bound` through
  `farm_build.py run` (`build` supplies drawing and check gates; it binds only
  the enrolled parts' `features.toml`, and `release` needs every bundle's, which
  `package:manifest` binds and `check:features_bound` checks on the submitter
  with no extra leaf, #3469). On success copy
  the run's complete `out/` (`status` -> `outputs`) over the owning worktree's
  `cad/out`, then run `uv run --frozen python -m doit -s gallery`,
  `uv run --frozen python -m doit -s prechips` (every enrolled traveler, from the
  restored feature bundles) and `uv run --frozen python -m doit -s release -- vNN`
  there. The NC programs arrive with the restored `out/`: the run's `build`
  posts them on the submitter, which therefore needs FreeCAD 26.3+. This avoids
  postpublish changes being discarded with the snapshot and prevents local COM
  redispatch. See
  [`DEVELOPING.md`](DEVELOPING.md#farm-releases).
- Ordinary builds stamp the constant `Revision = "DEV"` (and drawing
  `BUILD_ID = "DEV"` / `"DEV-dirty"`) on every `.SLDPRT`, `.SLDASM`, and
  drawing title block — never the release number, so no build leaf keys on
  `cad/config/release.yaml`. Only `package:stamp:solidworks` and
  `package:stamp:slddrw` (`package_native.py`) read `release.yaml` in the COM
  graph: they stamp `vNN` into every packaged copy in `solidworks/` and
  `slddrw/`, rebuild each drawing so its `$PRPSHEET:"Revision"` REV cell
  re-reads the stamped model, re-export the release PDFs/PNGs from the portable
  copies, verify every page prints `vNN` (never `DEV`) and matches the build PDF
  outside masked BUILD/REV values (`_drawing_diff.compare_drawings`), and record
  per-file readback in the sidecar. `cut_release.py` ships those stamped prints
  and refuses a package stamped for any other tag. Process plans carry no
  revision literal: they bind it from the exported manifest. The publisher
  stages the `next_revision` update before publishing and advances it
  afterward; the release agent MUST merge that generated-only follow-up before
  the next release. `--no-publish` leaves the tracked revision and images
  byte-identical.

### Release notes

Every release MUST describe what changed since the previous published release.
Use [v37's release notes](https://github.com/pedropaulovc/harmonic-analyzer/releases/tag/v37)
as the editorial pattern:

- Open with a short account of the main changes and their effect on someone
  making, assembling or using the machine.
- Group descriptions by subsystem, with smaller headings where useful. Link
  the relevant PRs or issues and explain the actual geometry, drawing, fit-up,
  manufacturing or user-visible change. A commit-title dump is not sufficient.
- Follow the section order where applicable: subsystems, cross-part drawings,
  build and checks, known issues, decisions that shape this release, also in
  this release, then the bundle appendix.
- Recheck prior limitations and issues opened or closed since the previous
  release against the source being released. Carry forward limitations that
  still apply; remove those fixed in that commit. An issue closed after the
  release commit does not prove that its fix shipped.

Draft while the build runs, before publication, from
`<previous published tag>..<release source commit>`, including merged PRs and
direct commits. Check dimensions against that commit's CAD configuration.
Run the humanizer skill on the authored prose, preserving numbers, part IDs,
units, quoted drawing callouts and links.

After successful publication (including a requested draft release), fetch the
generated Markdown body with `gh release view vNN --json body --jq .body`.
Append that Markdown verbatim after one `## Bundle` heading beneath the authored
descriptions. Preserve its counts, size, changed-parts list, heading levels,
diff images, asset URLs, provenance and logs. When correcting a release that
already has authored notes, preserve everything below its existing `## Bundle`
heading verbatim and replace only the authored prose. Write the complete notes
to a host-visible file and install them immediately
with `gh release edit vNN --notes-file <file>`. Read back the body, verify the
authored descriptions and unchanged appendix, and confirm the tag pins the
intended source commit before reporting completion.

On `--no-publish` or a failed publish, retain the draft without editing GitHub.
If the notes update fails after publication, retry only the notes edit. Do not
rerun the publisher, retag, rebuild or re-upload unchanged artifacts to correct
prose.

## `.farm-sources.json`: submodules the farm does not acquire

Each leaf names one committed `HEAD`. The worker initializes its own disposable
workspace, fetches that exact SHA from the approved repository with depth one and
no tags, checks it out detached, then runs `reset --hard` and `clean -ffdx`.
The second force removes untracked nested Git repositories; `-x` covers ignored
files. These destructive commands run only after the source root is proven to
be an ownership-validated disposable worker root.
Required submodules are fetched shallowly and reset/cleaned at the gitlink SHAs
recorded by that commit. There is no submitter-built source bundle and no shared
submitter-side origin ref to update, so concurrent worktrees cannot race source
selection.

`.farm-sources.json` at the repo root declares submodules to leave uninitialized:

```json
{
  "exclude_submodules": ["references"]
}
```

- It is a property of the **commit being built**, never of the submitter's
  command line. No file means exclude nothing.
- An entry naming no submodule gitlink in the commit fails preparation as
  `restore_mismatch`, so a typo cannot silently fetch an unwanted repository.
- Worker-local `metadata/request.json` records required and excluded submodules
  sorted by normalized path. The worker verifies every required submodule is at
  its pinned gitlink and clean, and every excluded path remains uninitialized
  (`-`).
- The project environment lives outside the cleaned checkout at the source
  root's `environment/`. Every preparation synchronizes `uv.lock` into that
  environment and exports `UV_PROJECT_ENVIRONMENT`; `workspace/.venv` is never
  created, and repeat `clean -ffdx` cannot erase the environment running the
  build.

**Why `references` qualifies.** The release consumer of this excluded
submodule is the comparison gallery:

- The gallery reads reference photographs named by
  `cad/comparisons/manifest.json` pairs (for example,
  `references/albert-michelsons-harmonic-analyzer/...`) through
  `export_models._gallery_inputs` (`REPO / pair["reference"]["path"]`). The
  `gallery` task invokes `export_models.py --comparisons`; it is Blender+GPU
  bound and deliberately NOT farm-dispatchable.

The gallery runs on the submitter and takes no COM seat; it is in
the normal release closure. No farm-dispatchable task's `file_dep` or action
touches the submodule: the `REFERENCES_DIR` every build script imports is
`cad/references` (`_paths.py`), a tracked in-repo directory of vendored
DXF/vendor models, and `cut_release.py` only *string-matches* the `references/`
prefix when it rewrites doc links (it reads no file there, and `release` runs
on the submitter anyway).

**Excluded-submodule guard covers the exported task graph.** Farm graph export
serializes the selected `build` and `release` closures and rejects any serialized
task whose declared `file_dep` or target resolves under an excluded submodule,
including a task whose action otherwise runs on the submitter. A task requiring
a declared file under `references` must stay outside those closures or
`references` must no longer be excluded. Merely
marking it submitter-only does not bypass this check. Keep runtime inputs
declared; do not hide them by dropping `file_dep` or tolerate their absence.
The gallery's existing submitter-side photo read is not a pattern for adding
another undeclared reference input. Do not expect `git submodule status` to
establish release readiness: workers require an excluded path to read `-`, so
absence is exactly what that state asserts.

**Excluded does not mean optional locally.** Farm preflight runs against the
submitter checkout: it requires inputs and initialized non-excluded submodules
to be clean, but permits excluded `references` to remain uninitialized there.
Worker preparation then leaves that excluded submodule uninitialized as
declared. This does not claim dirty local inputs will be rebuilt from committed
`HEAD`. `gallery` is in `release`'s closure, runs on the submitter, and reads
manifest photographs. Thus farm preflight can pass and COM leaves can finish
while `gallery` later fails on the submitter if `references` is uninitialized;
initialize it before a release with `git submodule update --init references`.

## The COM seat lock (do not break this)

Because there is one SolidWorks STA seat, COM tasks must never run concurrently.
Serialization is enforced at **runtime** by a cross-process **file lock**
(`_com_seat` in `dodo.py`, backed by `filelock`), NOT by fake `task_dep` edges.
Every COM subprocess acquires the machine-global seat lock right before it
drives SolidWorks and releases it after, so at most one COM task touches the
seat at a time **even under `-n N`**, while the SolidWorks-free `check:*` tasks
(which never take the lock) fan out in parallel. The lock lives under
`%PROGRAMDATA%/harmonic-analyzer/com-seat.lock` (override with
`HARMONIC_COM_LOCK`) and, being machine-global, also serializes COM **across
worktrees and concurrent `doit` invocations** on the seat.

The task graph now carries only **real** dependency edges (an assembly's `file_dep`
on its parts, `verify`/`export`/`package:release` on the built `.SLDASM` identities,
`release` on `export`+`gallery`+`package:release`+`verify:*`+`check:*`),
so the DAG reads true and a COM failure
no longer skips *unrelated* downstream COM tasks. (History: this replaced the
old `task_dep` **spine** (`_COM_TAIL`/`_spine_dep`/`_assert_spine_complete`, a
topological linearization of every COM task), which distorted the DAG and
coupled ordering to serialization.) The one
COM-to-COM `task_dep` left is the `verify:soundness` aggregator over its own
`verify_soundness:<stem>` leaves: it drives no SolidWorks itself, and that edge is
what puts the leaves inside the graph the farm packages.

**Invariant:** run SolidWorks from a task only through
`_cached_com_action(label, cmd, file_deps, outputs, log_stem, stamp=None)`. It
probes the remote cache, dispatches a farm leaf when the executor is `farm`, and
otherwise takes `_com_seat(...)`, re-probes under the lock, runs `_exec_com` and
stores the result. `_run`/`_run_stamped` have NO `com` parameter (and no seat
access), so a new COM task cannot race the STA seat or silently skip the cache:
route it through `_cached_com_action` (a part/assembly/drawing keeps its
`_cached_part_action`/`_cached_assembly_action`/`_cached_drawing_action` wrapper).
The one sanctioned exception is the assembly leaf's in-leaf soundness proof
(`_prove_soundness_in_leaf`): it runs inside the assembly's own seat, probes the
`verify_soundness:<stem>` key first and stores under it (see "Verify suites").
A cache-keyed COM task must therefore declare its inputs as machine-stable
`file_dep`s and its outputs under `cad/out/`; a gate whose only output is a
verdict passes its stamp path as `stamp=` and that stamp IS the cached artefact.
This is enforced loud at runtime: a doit-launched build that reaches
`sw.connect` without `HARMONIC_COM_SEAT` set raises in `_session.run_build` (the
successor to the removed `_assert_spine_complete` tripwire). The cache RESTORE/STORE
(Azure transfers) normally run **outside** the lock, so cache hits stay parallel;
COM work and mandatory publication-loser adoption hold the seat. Adoption reuses
the release-once/reprobe path and fails if the canonical archive cannot be restored.

**Serializes but does NOT isolate:** SolidWorks keys open documents by *filename* and
carries session-global state, so the lock is a safety belt and does not enable
genuinely independent concurrent builds on one machine. Still, never hand-launch
two SolidWorks build scripts at once. Corollary: **the lock holder owns the
session**. Whoever acquires the seat is right to, and must, discard every open
document and start from an empty session (`_session.run_build` does exactly
that at connect and fails if any `cad/out` document survives). Work left open
across a lock release was never protected: save or discard before releasing,
and never expect a document to be there when you get the seat back. A read-only
probe that opens a drawing also loads its parts read-only by the same filename
a sibling's part build wants, and the fresh start makes that harmless. **And
the holder leaves the seat EMPTY:** `run_build`'s teardown closes every
`cad/out` document too, because a resident document (a part after its own
build, the hidden models behind a closed drawing) share-locks its file past the
COM session, and the NEXT task's remote-cache restore runs *outside* the seat,
before any connect-time discard: the extract fails with `PermissionError`, and
"build locally" would mint a fresh `.execution` token no other seat can
reproduce, silently forking every dependent's cache key (2026-09-17, farm
worker 4). A build that dies before its teardown (crash, kill) is covered on
the restore side: `_artifact_cache.restore` raises `RestoreLocked` instead of
falling through, and the seat-holding action runs `release_seat_documents.py`
(an empty `run_build` session whose only work is the discard) and re-probes;
still locked after that is fatal.

Release packaging records each cleanup operation before calling COM, including
the close iteration, document title, and best-effort path and open-document count.
A cleanup failure remains fatal when packaging otherwise succeeded; it never
produces a trusted sidecar. After a server fault, the terminal
`capture_com_failure(None, ..., exception=original)` mode retains only the
already-observed context, a non-COM desktop image and the failure report. It
makes no follow-up COM reads or exports against the possibly wedged server,
and capture failures must not replace the original exception. This evidence
identifies which close failed; it is not a retry or a claim that cleanup succeeded.

**Empty of directories, too.** SolidWorks moves its own *process current directory*
to follow the documents it opens, so after a build that saved into `cad/out/sldprt`
the seat's `cwd` **is** that directory, and Windows refuses to remove a directory
that is any process's `cwd`. Closing documents does not release it (the `cwd`
belongs to the process, not to a document), so `run_build`'s teardown and
`package_native._release_seat` both park it with
`_seat_forensics.release_seat_working_directory`. The park directory is *checked*, never
assumed: `tempfile.gettempdir()` reads `TMPDIR`/`TEMP`/`TMP` and falls back to the
process `cwd` (which under the farm helper is the workspace being torn down), so
`_seat_park_directory` rejects any candidate inside this checkout or inside
`FARM_WORK_ROOT` and falls through to `%SystemRoot%\Temp`, then the drive root.
Off the farm this is invisible: the
checkout outlives the seat. On a farm worker the checkout is a disposable source
root the agent removes between leaves and evicts to bound the disk, so a seat
parked in one fails an *unrelated* leaf's cleanup with `WinError 32`; the
release's first farm `export` leaf died three times that way (2026-09-18,
swmaker000006, seat parked in an hours-old `drawing:*` root). Park the working
directory at teardown instead of at connect (the seat drifts back in on the
next open/save), and do it unconditionally instead of only out of *this*
checkout: a worker holds several source roots, and the one pinning a seat is
often a sibling whose own leaf died before teardown, so re-pointing every time
heals it.

Tradeoff (documented, accepted): under a cold `-n N` full build, workers that grab a
COM task block on the seat, so the `check:*` gates can be starved toward the end of
the run (they still run N-wide once COM drains), costing a few tens of seconds on
a ~25 min cold build; the incremental/cache-hit common case keeps restores parallel.

## COM watchdog (crash and wedge detection)

Every COM subprocess runs a daemon watchdog thread (`_watchdog.py`;
`_session.run_build` starts it right before `sw.connect` and stops it after
`sw.disconnect`) so a dead SolidWorks can never hold the seat forever.
`package_native.py` (`package:pack`, `package:stamp:*`) attaches through
comtypes instead of `run_build`, so it arms and disarms the same watchdog around
its own seat session; a new COM entry point that bypasses `run_build` must do
the same. Four signals, three fatal, one log-only:

- **Crash (fatal, exit 86).** A NEW `sldexitapp.exe` process (SolidWorks' own
  crash-report handler; owner of the `#32770` dialog titled "SOLIDWORKS Design" /
  "…has encountered a problem… Generating crash report") means SLDWORKS.exe
  crashed. Do NOT wait on the Windows event log: sldexitapp intercepts WER, so
  the `AppCrash_sldworks.exe` entry lands only once the report completes
  (observed stuck 8.5 h+); process appearance is the earliest reliable event.
  A pid already alive when the watchdog starts is a stale dialog from an earlier
  crash and is ignored (warned once), so a healthy new SolidWorks can build next
  to a lingering dialog — UNLESS that crash poisoned the active seat generation
  across a `_com_seat` handoff (`com-seat.crash.json` beside `com-seat.lock`, #381)
  or appeared during `ensure_ready` (#433). A waiting worker acquiring the lock
  stops before `sw.connect` while the crashed generation stays active, and clears
  automatically once the crash dialog is closed and SolidWorks is relaunched (or
  a verified healthy new SolidWorks generation is running beside an old dialog).
- **Modal dialog (fatal, exit 88).** A visible `#32770` message box titled
  "SOLIDWORKS Design" or version-stamped `"SOLIDWORKS <year>"`, owned by
  `sldworks.exe`, blocking the seat (disabled non-splash owner, or standalone
  version-stamped modal). No COM call completes until a human clicks, and the box
  that started this (2026-09-02, mid top-assembly build: "Your system is
  running critically low on committed memory... SOLIDWORKS strongly
  recommends that you do not continue") precedes a crash, so the watchdog
  never clicks Yes: it aborts once the box has survived two consecutive polls
  (a transient box only warns), and `dodo._exec_com` treats 88 like a crash
  (force-recover + retry). The message text rides the abort's `dialog_text`.
- **Op timeout (fatal, exit 87).** No telemetry activity (span boundary or log
  record via `_telemetry.last_activity()`, poked by every span/log) for
  `HARMONIC_COM_OP_TIMEOUT` seconds (default 900). Calibrated from ~3 weeks of
  `traces.jsonl`: the longest single healthy COM op on record is ~230 s
  (`verify.rebuild`), so 15 min is ~4× headroom, while whole COM tasks
  legitimately run ~27 min (measured as pre-migration `assembly:summing`), which is why the timeout keys
  on per-op activity, never on process lifetime. Any task-level watchdog must
  use ≥ 40 min.
- **Hung window (log-only, never fatal).** A SLDWORKS.exe top-level window
  failing `IsHungAppWindow` gets a throttled `!!` warn (once per 5 min):
  SolidWorks legitimately stops pumping messages while resolving complex
  geometry, so "not Responding" alone is too noisy to kill on, while the warn
  makes a wedge visible in the log timeline before the op timeout fires.

A fatal signal logs `xx`, flushes telemetry, and hard-exits (`os._exit`), because
the main thread is blocked inside the dead COM call and only a process exit frees
it. The doit parent then fails the task, and since the seat lock is held by the
PARENT's `_com_seat`, the machine-global seat releases cleanly. Kill switch:
`HARMONIC_COM_WATCHDOG=0`. On a local build, recovery after exit 86/87/88/89
is automatic (`_exec_com`: kill, relaunch, retry). During post-crash relaunch,
`sw_recovery` also watches for the version-stamped `"SOLIDWORKS <year>"` /
`"Graphics Issue"` `#32770` modal (#453) and dismisses it by clicking **`Cancel`
only** — never `Disable Enhanced Graphics Performance` (which mutates a
persistent user preference) and never `Launch Rx System Diagnostics`. A farm leaf
(`HARMONIC_SW_AUTOSTART=0`: the keeper owns the seat) never kills or
relaunches SolidWorks: 86/87/88 fail the leaf for the pool to classify, and 89
re-runs the leaf once on the same, untouched seat. By hand: clear the crash dialog,
relaunch SolidWorks via the 3DEXPERIENCE Platform desktop shortcut (never
COM-start it), if the post-crash `"SOLIDWORKS <year>"` / `"Graphics Issue"`
dialog appears click **`Cancel`** (not `Disable Enhanced Graphics Performance`),
and rerun the build. The fatal/log-only contract is pinned by
`check:watchdog` (`test_watchdog.py`).

**Seat verdict for the farm pool.** doit turns 86/87/88/89 into build exit 2,
which the pool cannot tell from a recipe failure: on 2026-11-29 four exit-87
leaves on one idle, linked, dialog-free W5 seat were each reported
`task_failed` and the next leaf reused the same pid (solidworks-pool#238). So
when `HARMONIC_SEAT_VERDICT` names a path (the pool's execute helper sets it;
local builds never do), the watchdog writes
`{"schema": "harmonic-seat-verdict/1", "exit_code", "reason", "seat_pid",
"seat_started_epoch_s", "last_op", "idle_s"}` there before the hard exit:
from `_abort` for 86/87/88 and a `deadline` 89, from `SeatNotReady` for the
gate's raised 89. Best-effort (never raises, never waits behind the
telemetry flush) and atomic (sibling + rename). `start()` deletes it first, so
the file describes the leaf's last COM session: an 89 the farm re-ran past is
not a verdict on a later recipe failure. The pool reads it only after a failed
build, reports the leaf `platform_unavailable` (retryable) and restarts that
seat pid before the next COM leaf. `_watchdog.py` is in
`RECIPE_SKIP_MODULES`, so this re-keys no recipe. Pinned by `test_watchdog.py`.

**Seat startup gate (exit 89).** A seat launched seconds before a leaf can
answer `GetCustomInfoValue` with `''` for every property of the first part it
opens (2026-09-28 `drawing:crank_hub`, seat uptime 20 s; 2026-09-17
`drawing:pinion_handle`; both drew clean on a warm seat). So `run_build`'s
connect path (`_seat_forensics.await_seat_startup`, inside `seat.identity`,
before the first document operation) reads `ISldWorks.StartupProcessCompleted`
and holds the seat while it says False or rejects the call as busy, regardless
of seat age or origin (those only ride the `sw.startup_wait` span with
`uptime_s`, `seat_origin`, `waited_s`, `reads`, `outcome` ∈
`already_ready`/`ready_after_wait`/`timeout`/`unsupported`/`unreadable`),
bounded at 60 s. `timeout` raises `_watchdog.SeatNotReady` (a `SystemExit`,
so `run_build`'s `except Exception` cannot turn it into exit 1); a read that
never returns is cut off by `_watchdog.deadline` at 65 s (log, flush,
`os._exit(89)`; the flush is best-effort, the exit is not, and a gate that
returns as the deadline fires never proceeds: whichever claims it first
decides, and a gate that lost exits 89 itself if the timer's flush stalls
past 10 s). Either way the process exits 89 (`_telemetry.build_session`
names the exit and flushes on a `SystemExit`), which `_exec_com` recovers and
retries like a crash; on a farm leaf (`HARMONIC_SW_AUTOSTART=0`, the keeper
owns the seat) it instead re-runs once on the untouched seat. Once a seat has
said False or busy, only True or the bound ends the hold: a later unreadable
read is polled again. A seat with no such member (`unsupported`), or whose
first answer is unintelligible (`unreadable`), is released after one read
with a warning. Every poll emits a DEBUG record, the
watchdog's heartbeat, so a lowered `HARMONIC_COM_OP_TIMEOUT` does not cut the
wait short. The seat line reports `startup=`/`startup_completed=`/
`startup_wait_s=`, and a later missing-source-property capture carries them.
Pinned by `test_seat_startup_gate.py` (`check:recipe`) and the startup tests
in `test_failure_forensics.py`.

**Memory preflight (restart before the warning).** SolidWorks'
commit charge grows across a day of builds (66 GB after ~10 h on the 127 GB
seat, 2026-09-02) until it pops that low-memory modal itself. So every COM call
site runs `_sw_preflight` under the seat lock, right after the once-per-worker
`ensure_ready`: if `sldworks.exe`'s private bytes exceed
`HARMONIC_SW_MAX_COMMIT_GB` (default 40; 0 disables) it is force-recovered
BEFORE the task (`sw.memory_restart` span on the `build-infra` resource, one
cold start ~7 min) instead of losing the task to the modal and restarting
anyway. Pinned by `test_dodo_recipe.py` (`check:recipe`).

**Every watchdog action is traceable post-hoc.** All watchdog records carry the
`watchdog_signal` attribute, so `logs.jsonl` yields the full story with one
filter (`rg watchdog_signal … | jq …`): one "COM watchdog armed" info per COM
session (timeout/poll/baseline pids; its absence means the session ran
unprotected), throttled hung-window warns with `hung_s`/`idle_s`, a "responsive
again" info closing each hung episode, and on a fatal an error carrying
`reason`/`idle_s`/`last_op`/`exit_code`. Fatals ALSO emit a `watchdog.abort`
ERROR span (same attrs) so `traces.jsonl` shows the abort even though the
watchdog thread has no ambient span context. `last_op` is
`_telemetry.last_activity_op()`, which remembers *what* last poked the heartbeat
(`span-start <name>` / `span-end <name>` / `log <head>`), so an idle-timeout
abort names the wedged COM operation without needing scrollback.

## Incremental rebuilds (refresh vs full)

doit hashes script + config **content** (immune to git/worktree mtime churn) and
propagates a part-to-assembly DAG. When only a part changed, the dependent
assembly is *refreshed* (reopen + per-config `ForceRebuild3` + health/DOF/
interference gates + in-place `Save3`, taking seconds) instead of a from-scratch
re-insert/re-mate (~500 s). It escalates to a *full* rebuild (+ any post-assembly
hooks) when the assembly script / a shared CAD helper in its recipe closure / a hook changed, or the target is
missing. Force a full rebuild of one assembly by deleting its `.SLDASM` target,
then `doit assembly:<stem>`.

**Named explodes.** A builder authors its drawing explode with
`_explode.author_explode_steps` (in Default and Default Simplified via
`author_in_drawing_configurations`), passing only a plan of steps (instances,
axis, signed mm); the helper owns the native authoring and its world-space
readback, collapse and saved-pose proofs. Never copy the authoring loop.

**Focused helper imports.** Import helpers directly from their owning modules:
`_session` for build sessions, `_paths` for paths/constants, `_com` for COM access,
`_part_save` for part exports, `_rebuild` for rebuilds, and the focused sketch,
property and appearance modules for their respective operations. Recipe closures
are file-granular and follow local imports transitively, including function-local
and `TYPE_CHECKING` imports: importing only the helpers a leaf uses narrows cache
invalidation without hiding any saved-artefact dependency. There is no shared
re-export facade. Diagnostic scripts use `diagnostics/_script_paths.py` only to
bootstrap the scripts path; it exports no CAD helpers.

**Fail loud.** A refresh that hits a dangling mate, free DOF, or interference
exits non-zero and leaves the `.SLDASM` untouched so no stale artefact is written.
A refresh whose mass-properties fingerprint is IDENTICAL to the last gated
save (and that auto-repaired nothing) skips the three health/DOF/interference
gates because they would re-prove what that save already proved (measured 274 s of
a 780 s no-op top-assembly refresh), while `verify:soundness` independently
re-proves every saved assembly (in `rw` mode usually inside this same leaf; see
"Verify suites").

**Idempotent rebuilds (artefact bytes do not drive rebuilds).** Saving an
assembly makes SolidWorks rewrite volatile save metadata into every nested
`.SLDPRT`/`.SLDASM` (the parent-md5 cascade), so a part's *bytes* legitimately
churn after its `part:` task (and after a lower assembly) recorded them. To
stop that churn from re-refreshing every dependent on each build,
`ContentChecker._digest` keys a `.SLDPRT`/`.SLDASM` on its **producing task's
build-input recipe** (script + helper closure + config it reads, folded
transitively through referenced artefacts) instead of its output bytes (see
`_stable_artefact_digest` in `dodo.py`). A real script/config/referenced-part
change still flips the digest; pure save-churn does not, so a no-change
`doit build` is now a true no-op (no phantom refreshes). It is one chokepoint,
so doit staleness and the remote cache key (also `_digest`) stay in lockstep,
and the cache hits cross-machine despite per-build PID/save churn. (The recipe
digest is built from **repo-relative** path tags via `_rel_tag`, so it is
identical across checkout roots; an absolute tag would shift every assembly's
key per seat and silently kill cross-machine hits.) *Migration:* this shifts
every assembly's cache key and each artefact dep's stored digest once; the
build self-heals over one run (one rebuild re-stamps the ledger), or run
`doit reset-dep` to migrate the `.doit.db` in place without a rebuild.

> [!NOTE]
> **Recipe digest and CAD identity are separate signals.** The recipe-derived
> `.SLDPRT`/`.SLDASM` digest stays byte-churn-immune for idempotent doit freshness,
> while each built/restored artefact also gets an exact SHA-256 execution token.
> Assemblies depend on their immediate children's tokens: a same-recipe from-scratch
> rebuild (new PIDs) therefore refreshes dependents, and an assembly cache entry only
> hits against the exact child identities/rebuild stamps it was saved with. Assembly
> tokens propagate this through subassemblies to the top. Pure parent-save metadata
> churn does not restamp tokens, so it still cannot create phantom rebuild cascades.

## Remote build cache (cross-machine)

The cross-machine extension of the above: COM tasks are keyed by their
`file_dep` content hash and their outputs are pulled from / published to a shared
**Azure Blob** cache (over 443) instead of rebuilt on the SolidWorks seat.
Default role is `rw`, so a clean checkout on an authorized seat pulls and
publishes with **zero setup**. Set/override a seat's role with
`HARMONIC_REMOTE_CACHE_MODE` or a gitignored `.harmonic-remote-cache-mode` file
at the repo root (`off`/`ro`/`rw`). Full details (roles, auth, salt-busting,
provisioning, caveats) are in [`DEVELOPING.md`](DEVELOPING.md).

**Canonical publication (epoch 4, #1428).** Ordinary writes are create-only:
the first complete archive wins. A failed upload with a canonical entry returns
`lost`, never `stored`; the action restores that whole archive before succeeding.
Part/assembly execution tokens are re-stamped from the restored native bytes,
assembly ledgers are rewritten for current inputs, and machinist verdicts are
re-read from winning reports. Machinist canonical-adoption failure is fatal even
in LEARN mode; LEARN softens review verdicts, never failure to adopt winning evidence.
Missing-entry ordinary
push failures remain soft; `ro`/`off` roles are unchanged. Archive SHA-256, byte
size and epoch are committed atomically with both small and staged uploads and
verified from download response properties before unpacking. Epoch 4 isolates old
unconditional writers: **every leaf key changes once, with no epoch-3 fallback**.
Use fresh build snapshots for cutover; do not mix persistent old native outputs
with epoch-4 identities. A cold full build requires separate authorization.

**Deterministic COM request order.** Every COM subprocess runs with
`PYTHONHASHSEED=0` (`dodo._COM_ENV_PINS`); never order COM requests by
iterating a set of str, nor by a component enumeration's own order
(`GetComponents`, `GetChildren`, `GetVisibleComponents`, ...): iterate
`_component_order.by_name` on it (#2686) and use the names it returns; it
raises on a component without a name. See DEVELOPING.md "Deterministic COM
request order".

**Per-seat part order (cold builders split work).**
Parts have no inter-part deps, so the order in which their tasks are offered to the
scheduler is free. Two seats cold-building in the *same* order march in lock-step,
each MISS the shared cache on the same next part and build it in parallel (N seats do
N× the COM work). So `task_part` YIELDS the parts in a **per-seat permutation**
(`_seat_part_order` in `dodo.py`) and `build` lists them the same way: seat A climbs
one way, seat B another, so by the time the slower seat reaches a part the faster one
has usually published it (a HIT), and the fleet builds each part ~once. With the spine
gone this is a best-effort **scheduling hint**: correctness comes from the COM seat
lock plus a **re-probe of the cache after the seat is acquired** (`_cached_part_action`
/ `build_or_refresh` restore again under the lock, in case a peer published while we
waited), so an imperfectly honored order costs a little cache-split efficiency, never
a duplicated or skipped build. The seed is the **hostname** (via `hashlib`, *not* the
PYTHONHASHSEED-salted builtin `hash()`, so it is identical across the parent and every
`-n` worker). `HARMONIC_BUILD_ORDER_SEED` overrides it. Order never feeds a cache key
or digest; it is purely scheduling, so permuting is always safe.

**Debugging a miss.** A cache key is `sha256(epoch + salt + Σ(relpath, digest))`,
so a key that shifts unexpectedly is usually one dep digest moving. Three tools
make that visible without scrollback archaeology (all best-effort, never able to
fail a build):

- **`doit cache_status`:** per part/assembly, prints HIT/MISS (a backend presence
  probe, no download) + key + the per-dep digests, so *any miss is explainable
  in one command*. Positional args after `--`: label substrings to filter
  (`doit cache_status -- dt_cone_gear`), `miss` (only misses), `all` (dump dep digests
  for every task, not just misses). A `DRIFT(...)` flag marks a task whose current
  key differs from the last key this seat published.
- **`HARMONIC_CACHE_DEBUG=1`:** during a real build, logs every `(digest, relpath)`
  feeding each key plus the final key, tagged by task.
- **`cad/out/reports/cache.jsonl`:** append-only event log (key + event:
  `store`/`restore_hit`/`restore_miss`/`restore_hit_drift`/…), so post-hoc debugging
  reads a file. On a HIT under a key this seat never published (the
  store-skip-on-hit drift that bit v0.9.0), `restore` emits a `WARN` and a
  `restore_hit_drift` event. A process that *structurally cannot* publish (a
  farm submitter, which dispatches every leaf and never reaches
  `store`; a `ro` seat) hits foreign keys as its normal path, so there the same
  event is recorded with `drift_expected: true` + a `drift_reason` and logged at
  debug; `WARN` keeps meaning "a publishing seat drifted".

**Reasoned, per-leaf refresh.** To deliberately replace an unchanged leaf's cached
result, use `build.py --force-cache-refresh part:pn_pen_rod
--force-cache-refresh-reason "Owner - Investigate unchanged-input result" part:pn_pen_rod`.
The same flags work on `farm_build.py run`.
A forced refresh of a part or assembly re-mints its execution token, which re-keys
every dependent (`package:features`, its drawing, the parent assembly, `export`,
`package:release`). So refresh only when the cached result itself is wrong, and
rebuild those dependents in the same run. Never use it as a worker or farm smoke
test; prove a worker from a throwaway-salt proof branch (a never-merged
`_DEFAULT_SALT` change) instead.
The label option is repeatable and accepts comma-separated exact task names.
Only remote-cache-keyed leaves in the selected dependency closure qualify; ordinary
stamped `check:*` tasks, aggregators, `prechips` and `gallery` do not. New cached
actions declare this contract with `@_cache.keyed_action` instead of a task-name prefix.
With `-s`/`--single`, only explicitly selected leaves qualify; doit omits their
dependencies, so a dependency-only label cannot be refreshed.
Refresh requires `rw`, bypasses doit freshness and every pre-build restore,
including the under-seat re-probe, and fails unless publication returns `stored`.
Forced assembly refreshes rerun the full recipe and hooks instead of reloading
the previous local assembly, even when its recipe sidecar is unchanged.
The farm submitter still restores the newly published bytes after success.
Refresh is the sole explicit same-key replacement: the first refresh probe captures
the ETag (or absence) **before work/seat wait**, and publication compares against
that unchanged snapshot. A conflict or upload failure is fatal.
Concurrent consumers may fail strict `cache_missing`; never accept a different key.
Each new process/redispatch snapshots independently before work. An overlapping
stale/zombie attempt whose precondition changed fails CAS loudly instead of using
last-writer-wins.
Refresh is invocation-scoped; nothing persists in source or changes the salt. The submitter
and the matching worker leaf receive `HARMONIC_CACHE_REFRESH` JSON containing
`labels` and `reason`; never hand-edit that carrier to evade wrapper validation.
Each skipped restore emits a `!!` warning naming label, 12-hex key and reason,
a `cache.refresh` span event, and a `refresh` record with reason in `cache.jsonl`.

`check:machinist_review:<stem>` also uses the shared cache probe/store path, but
executes entirely on the submitter under either executor. Its key includes the
drawing PDF's ink, the package's existing `cad/config/parts/<dashed>.yaml` (or assembly
contract with the `-assembly` suffix removed), its necessity register
`cad/config/necessity/<dashed-drawing-stem>.yaml` when it has one
(`[dwg.spec.fit-necessity]`; read
by the review alone, so an entry re-keys that one review and no SolidWorks
leaf), the review/exception/necessity/sheet-server
code and its pinned local-import closure, the selected kind's reviewer template
and shared reviewer/judge severity contract, shared judge instructions/schemas,
and the integer `major_version` in `cad/docs/drawing-guidelines.md`'s YAML
frontmatter instead of the file's bytes (dodo writes it to a sidecar under
`cad/out/.machinist-review/`, which both the key and doit read; owner ruling
2026-11-17). Bump it when a guidelines edit should change review verdicts.
Any other edit re-keys nothing: cached verdicts are reused unchanged, and only
reviews that run anyway see the new text. A missing or non-integer version
fails graph load. Reviewers receive
the guidelines without the frontmatter, with the stage's instructions, as the
system prompt: byte-identical for every package of a kind and stage, so the
provider's prompt cache serves it to every attempt. The package input (sheet
count, text layer, registers, exceptions) is the user turn. The other kind's template and severity
contract are excluded. Reviewer and judge defaults live in the hashed review
code; there are no model/effort environment overrides. `_drawing_registry.py` is
intentionally excluded because
the leaf supplies PDF, name and kind explicitly; selecting a different kind
selects a different hashed prompt. `machinist_review_cache_ttl.py` is excluded
too: it holds only the provider prompt-cache lifetimes (5 minutes), which change
cost, never a verdict. A test pins it to those two literal settings, so nothing
a reviewer reads can move into it unkeyed. Recipe-skipped modules, including telemetry,
are excluded via the shared `_buildgraph.RECIPE_SKIP_MODULES` policy. The draw
script and learn/enforce declaration are not review inputs. The complete leaf
report directory, including individual run JSON, source snapshots and attempt
evidence, is cached without pruning.
The PDF enters the key as `_pdf_ink_digest.pdf_ink_digest`: each page's size,
printed characters and 144 dpi grayscale raster, with no tolerance. A rebuild
that prints the same sheet differs only in export time, document `/ID` and
font-subset tags, and reuses its verdict, `SHIP` or `FIX`; one changed pixel or
character misses the key. On a miss a reviewed
PDF of the same drawing under the same non-PDF inputs (the key's inputs without
the PDF and without the remote cache salt, so a salt bump alone stops no carry;
#4158) that prints the same
sheet under the release drawing diff's page rule (`_drawing_diff`: BUILD/REV
values masked, characters equal, ink within 1 px or 68 grey levels) carries its
verdict (`_review_carry`, `carry/provenance.json`, `review_carried` in
`cache.jsonl`); any other difference reviews the sheet again. This is the
owner's 2026-11-14 ruling on #2714, and the comparator's documented limits
apply to verdict reuse: an edit within 1 px or 68 grey levels that changes no
character carries the earlier verdict. The carry alone, never the release
diff, also masks each title-block cell value `_review_carry.TITLE_CELL_RENAMES`
declares, at the place the reviewed sheet printed it (today the surface row's
CAST/MACHINED to STOCK/MACHINED; delegated ruling 2026-12-20, #4696, extending
#2714). Delete an entry once every enrolled sheet holds a verdict on the new
value.
The opt-in `review_sweep` task (DEVELOPING.md, "Machinist-review sweep")
reviews older sheets again without replacing a verdict or failing; it is never
part of `build` or `release`.
For Claude this key describes the hashed SDK-first/API-pool, OMP-fallback routing
policy instead of a transport preselected from mutable quota state. The canonical
cached report preserves each attempt's actual transport and routes; adopters
retain that provenance and do not claim SDK and OMP are identical harnesses.

## File-granular recipe helpers

`_buildgraph.module_deps_of()` follows local imports anywhere in a Python file;
moving an import into a function does not narrow a recipe's cache key. Keep
unrelated recipe data and save machinery in separate, statically imported files.

Each imported file enters the key as its **syntax tree** instead of its bytes
(`_buildgraph.syntax_digest`): comments, docstrings, blank lines and layout
re-key nothing, and any change to the program re-keys every leaf that imports
the file. A module that names `__doc__` keeps its docstrings. Never read a
recipe's source text, docstrings or line numbers into a saved artefact; a leaf
whose output holds them (the `cam` manifest) lists `dodo._source_text_dep`, as
every `check:*` gate does, and `check:machinist_review` keys its code by bytes.
DEVELOPING.md, "How keys work".

Stock fasteners declare their SKU and modeled-thread contract beside each
`diagnostics/diag_build_<SKU>.py` callable with `_stock_recipe.stock_recipe`.
There is no shared SKU-to-recipe registry: a production builder imports its own
callable, and `_stock_fastener` validates that callable's declaration and identity.
Only threaded builders import `_simplified_part.save_simplified_part` and pass it
as `save_threaded_part`; the shared stock save still checks the declared thread
against the actual `ThreadGroove` feature before either save path runs.
New purchased SKUs (#2886) read their catalogue values from a pure per-SKU
provider (below) and build visible head and body features with the shared family
geometry helper, with a plain shank at the thread
major diameter: declare `threaded=False` and sweep no `ThreadGroove`, and do not
clone the vendor B-rep through the `diag_mcmaster_lib` replica gate. Existing
threaded SKUs keep their grooves, because assembly `ALLOWED_PAIRS` overlap
budgets and `_stock_fastener`'s declared-thread check are calibrated against
them. Give every new purchased part its COTS tier in `cad/config/hardware.yaml`;
a tier-1 (standard) part also takes its designation and standard there, plus
envelope sources when a head, nut, washer or wire must clear its seat (fits such
as pins, chain, set-screw lengths and retaining rings print `per <standard>` or
`per designation`; a headed set screw keeps its head envelope).
`hardware_schedule.py` prints these rows as the release's `HARDWARE.md`.

Simplified configuration helpers are separated by their real consumers:
`_simplified_names` is naming only, `_simplified_identity` fingerprints assembly
components, `_simplified_bom` is the pure child BOM-number policy needed by part
derivation, and `_simplified_part` derives and saves part configurations.
Drawings and assemblies do not import the part-side machinery.
Vendor dimensions belong in pure per-SKU helpers imported by both the recipe and
the spec, never in a family table or recipe module imported by unrelated specs.
Shared parameterized geometry belongs in its own helper (for example
`_shoulder_screw_geometry`), never in another SKU's decorated recipe module.
Assemblies and drawings read dimensions from specs or these pure providers, never
from part builders. `pd_feed_rack_spec` owns the rack section and receiving
contract; `_platen_rack_receiving` supplies its source receiving controls without
importing the feed-law and loaded-geometry checks in `paper_drive_geom`.
`_paper_drive_placement` owns the pivot, stud, knob-axis and rack placements;
`_recording_geometry` owns the paper and pen anchors. Pen-side consumers read the
wheel rim/wire interface from `_mg_wheel_rim_geometry`, never the wheel's solvers.
`_cone_gear_geometry` and `_cone_gear_readback` share cone calculations and saved
topology checks without importing cone-part derivation.
`_column_clamp_interface` owns the shared bar depth and column-clamp seating
depths; bar and latch consumers import it directly, never the clamp's bore/ear
geometry. The support-bar builder still reads `sh_column_clamp_fit` for its
physically mating clamp-screw clearance budget.
The transgear arm and pivot spacer read the pivot screw's catalogue shoulder
dimensions directly from `_mcmaster_90325a174`; fitted-thread and chamfer checks
remain in `pd_vn_transgear_pivot_screw_spec`. `_transgear_arm_plate_locating_interface`
owns the arm/plate dowel-hole limits (both reamed through), proud set and mouth
breaks; `pd_vn_transgear_arm_plate_locating_pin_spec` retains purchased-pin data
and the stock-to-interface fit and insertion calculations, and the arm spec
asserts the front punch-out air (`LOCATOR_PUNCH_AIR_MIN_MM`). Mating geometry
imports the narrow providers directly, never either full hardware spec.
`_rocker_interface` owns the shared rocker profile dimensions and rod-pin
coordinates. Rod specs, rocker builders and geometry consumers import it
directly; manufacturing limits and fit checks stay in the rocker and rod specs.
Feature citations for these shared dimensions name `_rocker_interface`, never the
full rocker-arm spec or a builder.
`_sprocket_seat_geometry` owns the shared ANSI #25 plate/chain envelope and
shaft-seat/drive-pin interface used by the crank hub, both shafts and their
dowels. Keep sprocket tooth geometry and manufacturing checks in
`pd_transgear_removable_spec`, and crank wall/stack checks in the crank specs;
neither subsystem should import the other's spec merely to read seat dimensions.

`_cone_axis_constants` owns shared cone/channel/frame installation datums and
nominal raised-axis inputs. `cone_stations` owns shaft-local stations;
`cone_line` maps them into the machine frame without importing post, mounting
or tip-block specs. Tip-block placement belongs to `dt_cone_tip_block_spec`.
`dt_cone_swing_platform_geometry` owns the pure outline and base-fixed hardware
placement; `dt_cone_swing_platform_checks` owns spec-dependent mounting/web
checks and the manufactured P1 stop enclosure. Consumers of placement must
not acquire those part checks through a geometry-provider import.

Assembly data splits by consumer: `<stem>_assembly_spec.py` (reaches the .SLDASM),
`<stem>_explode_spec.py` (pure explode the builder authors), and drawing-only
`<stem>_assembly_sheet.py` / `*_steps.py` (BOM, captions, sequence text).
Keep fit-up wording in the assembly sheet too: for example,
`dt_drive_train_assembly_sheet.py` derives its lever-pin drill fraction from
`dt_pinion_lever_geometry.PIN_HOLE_DIA` with `_inch_fraction.inch_fraction`.
Test fit-up behavior through what the fit-up must do: the adjustment covers
the stack that feeds it, the function holds after the setting, the
sequence is possible and the sheet has the space. Do not add a floor for a
quantity the fitter sets.
Do not pin the narration or exact note wording.
Identity changes can make a 70-character line wider in the drawing font.
Use receiver-headed, indented paragraphs for meaningful native-field clearance;
do not loosen the field bounds or its native audit.
`test_assembly_sheet_isolation.py` (`check:graph`) fails if a builder's closure
reaches a sheet/steps/`draw_*` module, their literals type a dimension (`22.0`
or `1/16`), they rebind a name the spec/explode spec defines, or a drawing-only
`<stem>_assembly_*` module carries another name (`_notes`) the guards miss.

## Fine-grained config deps

Each part/assembly depends on ONLY the `cad/config` files it reads,
derived by static analysis of its `_config.<accessor>` calls (`config_files_of`
in `_buildgraph.py`); `dodo.py` honors it as the file_dep + assembly-recipe set.
The config is split per-subsystem (`cad/config/machine/<subsystem>.yaml` +
`_base.yaml`), per-part (`cad/config/parts/<dashed-name>.yaml` +
`_defaults.yaml`), and per-fit-group (`cad/config/tolerances/<group>.yaml` +
`_base.yaml` for units/general classes); `_config._doc` re-aggregates them
transparently, so accessors/verify/provenance are unchanged. Literal
`_config.fit("<group>", ...)` reads depend only on that group's file and ignore
the general classes; dynamic group reads depend on the whole tolerance family.
Net: editing one part's registry row rebuilds only that part; a
`machine channels.active_count` edit (in `machine/channels.yaml`) skips the gear
parts (they read `machine/gear_train.yaml`); the narrative `dimensions.yaml`
(read by no part) rebuilds nothing. It is CONSERVATIVE (any `_config` use the
analyzer can't classify falls back to the whole config), so it can only
over-rebuild and never skip a real change. Don't add a new `_config` accessor
without mapping it in `_buildgraph` (`check:graph`'s coverage test fails loud
otherwise).

Fit helpers are file-granular too: `_fit_deviations.py` owns numerical bands
and validation; `_fit_ream_slide.py`, `_fit_shaft_h.py`, and `_fit_ream_h7.py`
own the individual fit classes. Geometry imports numerical helpers, and a
fit-class edit reaches only consumers that import that class. Drawing tolerances
come from the model/spec instead of separate text renderers.

**Shop TOML files.** `cad/config/shop-equipment/*.toml` and
`cad/process/shop/*.toml` are in no COM leaf's cache key, so no part, assembly or
drawing closure may read them. Both directories are read only through
`_shop_equipment.load()` and `_process_plans.load_shop()` (each merges its
files by section and refuses a record key found in two files), and by
prechips itself: the shop's `[sheet] inventory` (`shop/standing.toml`) points
it at `cad/config/shop-equipment`, which it merges with the same section and
duplicate-key rules for every status its sheets print. The readers (`_shop_equipment.py`,
`ha_assembly_package.py`, `_process_plans.py`, `cam_nc.py`, and the
`prechips:<stem>` leaves) run outside every
COM leaf, and `check:recipe` fails if one joins a part, assembly, drawing,
soundness, feature or export closure
(`test_shop_file_readers_stay_outside_every_com_leaf`). A read by path from any
other module is not caught: add the file to that leaf's deps.

**Per-assembly contracts (`cad/config/assemblies/<dashed-stem>.yaml`).** Data
that belongs to ONE assembly (its learned `flip_invert` seeds and its free-DOF
contract: `free_dof`/`free_dof_per_active_channel`, `required_free_stems`,
`allowed_free_stems`; and `carries_chain`, which hands the soundness
interference gate the chain's wheel mounts) lives in its own file, read through
`_assembly_contract.py`, never as a stem-keyed table in `_assembly.py` (on every
assembly's recipe: one drive-train seed there used to re-key all eight
assemblies and every gate behind them) or `verify.py` (on every soundness
gate's). Any closure reaching `_assembly_contract`
gets the `assemblies/*` token; `dodo._config_deps` narrows it to the task's OWN
file for an assembly task and, for a drawing task, to the contracts its closure
names as `assembly_contract("<literal stem>")` (`_buildgraph.assembly_contract_reads`;
a runtime stem keeps the family), and `_soundness_file_deps` adds the gate's own file.
Each `build_<stem>_assembly.build()` opens with
`activate_assembly_contract(ASM_NAME)` so the file its seeds come from is the
file its recipe depends on. A signature two assemblies both query goes in BOTH
files (the reverted #193 split was disjoint). `_seed_flip` records every
signature it queries, and the save chokepoint's `audit_flip_seeds` logs them and
warns on entries no mate queried. `check:recipe` (`test_assembly_contract.py`)
pins all of this. The accessor is deliberately not in `_config.py`: editing that
re-keys every part.

**Per-assembly allowed-interference tables (`cad/scripts/_<stem>_interference.py`).**
Each assembly's intended-fit pairs and maximum overlap volumes live in its own
module exporting `ALLOWED_PAIRS` (`_buildgraph.interference_module(stem)` /
`interference_contract_file(stem)` name it), importing only the specs its own
pairs need; pure helpers shared by several tables (`smooth_annulus_limit_mm3`,
`numbered_pairs`) live in `_interference_common.py`, which re-keys every
assembly, so nothing assembly-specific goes there. Each builder imports its own
table statically; `verify.py` and `refresh_assembly.py` resolve their stem's
table through `interference_module` (never a central lookup), and
`dodo._soundness_file_deps` folds that table plus its import closure, so a
table edit re-runs only its own assembly, the assemblies that contain it (the
top table imports the magnifier/summing limits it shares), their drawings and
soundness gates. A subassembly table never imports a sibling's.
`check:recipe` (`test_assembly_interference_modules.py`) pins this.

## Vendored SolidWorks adapter (`cad/scripts/solidworks_mcp/`)

The COM adapter (`PyWin32Adapter`, the `adapters/solidworks/*` mixins, the
checked-in makepy bindings `adapters/_generated/sldworks_2026.py`) is vendored
from the `pedropaulovc/SolidworksMCP-python` fork (see the directory's `README.md`
and `LICENSE`). It is an ordinary local package, so `module_deps_of` follows its
imports file by file: an adapter edit re-keys exactly the leaves whose import
closure reaches the edited file. `PyWin32Adapter` mixes in the assembly and
motion mixins, so every part closure includes them; `drawing.py` is standalone
and only drawing closures reach it.

## Recipe-inert modules (`check:inert`)

Some code runs inside every COM build but can never change what the build saves:
seat provenance, failure forensics, the authoring-context snapshot, seat
parking and teardown. It lives in `cad/scripts/_seat_forensics.py`, which
`_buildgraph.RECIPE_INERT_MODULES` puts in `_local_modules`' skip set, like
`_telemetry`/`_watchdog`. An edit confined to that inert module re-keys no CAD
recipe; this is not a claim about a whole change that also edits tracked callers.
In particular, passing the required `sheet_xy=` from
`_drawing_balloons._select_balloon_anchor` changes a tracked drawing helper and
therefore the source keys of closures containing it. Before the split, 8 of the
16 commits to the former shared-helper monolith in two weeks touched only this
code, and each re-keyed all 227 leaves.

For telemetry, "inert" is argued. Here `check:inert` (`test_recipe_inert.py`)
enforces it, and derives its scope from that one constant:

1. **No recipe folds it.** No build script's `module_deps_of` closure contains an
   inert module.
2. **Pinned call sites only.** Tracked code names it only as `<module>.<name>`,
   inside a pinned `(file, function)`: `_session.run_build` (connect-time
   provenance and the startup gate, post-save `teardown_seat`),
   `_rebuild.force_rebuild` (`capture_rebuild_failure`),
   `_drawing_common.read_required_properties` (`capture_missing_properties`),
   `_drawing_selection._select_view_entity` (`capture_pick_miss`, a sheet-point
   pick that selected nothing) and `package_native._release_seat`.
   The pinned failure captures never return, but a caller can catch their
   exceptions and continue: `draw_rocker_arm` retries a missed pivot-bore pick. Therefore
   `capture_pick_miss` preserves the pick's `RuntimeError` and logs WARN instead
   of a terminal-failure verdict. The one exception is `capture_com_failure(...)`
   as a bare statement: it always raises. A new call site fails loud with
   file:line.
3. **No COM write before a save.** The module calls no mutator verb
   (`Save*`/`Set*`/`Add*`/`Insert*`/`Create*`/`Edit*`/`Select*`/…, which covers
   custom-property and dimension writes) and stores no attribute on a foreign
   object. Three calls are pinned exceptions, each reachable only from a
   pinned root: `SaveAs3`/`SaveBMP` under the always-raising
   `capture_com_failure`, and `SetCurrentWorkingDirectory` under
   `teardown_seat`. Nothing reachable from a PRE-save entry point
   (`record_seat_provenance`,
   `note_seats_before_connect`) reaches any of them.
4. **Pinned reads.** The module reads tracked code only as attributes from a
   pinned list (`_com._read_member`, `_com._early_bound`, …,
   `_sketch_closure._sketch_state`). Tracked helpers are accessed through module
   attributes instead of from-imports, keeping the importing helper modules
   cycle-safe.

**What must stay tracked.** A verdict a build raises on stays tracked, because
identical inputs must give an identical verdict. The sketch-closure census and
`record_sketch_closure`/`log_profile_geometry` live in the tracked
`_sketch_closure.py` for that reason. So does anything that writes into the
model before it is saved, such as `_build_id`'s `Generator` property. The
startup gate's exit 89 is not such a verdict: it judges the seat instead of the
model, fires before any document opens, and leaves no artefact, for the same
reason `_watchdog`'s aborts are inert.

If you need a new inert entry point, add it to the gate's `CALL_SITES` only if
it runs after the save or provably reads nothing into the model. Otherwise put
the code in a tracked module.

Pick-miss records preserve each unreadable probe as
`display_capture_error` or `seat_capture_error`, so simultaneous failures
still emit both causes in the event and log. The console summary labels
session 0 as a noninteractive service session while retaining its session ID
and raw WTS state; a service session's `disconnected` state is not an RDP-freeze
diagnosis or a verdict on seat health.

## Verify suites (renamed)

`verify.py --suite <x>` where `<x>` ∈ {`soundness`, `kinematics`, `math`,
`config`}. `math`/`config` need no SolidWorks (wrapped as `check:*`); the other two
open the model (wrapped as `verify:*`). Old names static/isolation/motion/truth,
the `all` aggregate, and the separate `subsystems` suite are gone.

Both COM suites are **cache-keyed farm leaves** instead of local-only gates.
`soundness` is split one leaf per assembly (`verify_soundness:<stem>`, stamping
`cad/out/reports/verify-soundness-<dashed>.ok`), so a change to one assembly
re-proves only that model and a gate a peer or worker already proved RESTORES
instead of reopening anything; the public `verify:soundness` task is a
SolidWorks-free aggregator over those child stamps (it keeps the CLI and the
release edge). `verify:kinematics` is one leaf. A gate's stamp IS its cached
artefact (identical inputs imply an identical verdict), which lets a machine
with no seat run the full gate set through `farm_build.py`.

**The assembly leaf proves its own soundness.** Every `assembly:<stem>` leaf that
builds or refreshes on a seat (FULL or PARTS, including a no-op refresh
that skipped its broad gates) runs `verify.py <stem> --suite soundness` on the
saved file under the same seat, then publishes the stamp under the
`verify_soundness:<stem>` key, so that leaf restores instead of reopening. The
standalone leaf still runs when: only a soundness input changed (`verify.py`,
the contract, the interference table); the assembly was a cache HIT or a COM-free
replay reuse; the assembly publication was lost to another writer (new token,
new key); the soundness label is force-refreshed; the in-leaf battery failed
(WARN in the assembly leaf, which still publishes; the standalone leaf re-runs
and fails the build); or the cache mode cannot publish (`ro`/off locally).

`soundness` opens EVERY built (sub)assembly standalone and runs the shared health
battery on each: **one shared re-solve** (`verify.rebuild`) after open, then DOF /
over-constrained / model-healthy-deep / interference reading that resolved model
(the three gates that each used to `ForceRebuild3` now share one via
`resolve=False`, and model-healthy gets the shared rebuild's result).
**gear-ratios** runs on the two gear-carrying assemblies (it was demoted to a
release preflight when it cost ~80 s; the MateGroup read now costs ~6.5 s, so
the preflight task is gone). Two former members left the every-build battery:
**channel-independence** (the retired `subsystems` suite's one unique gate) is
FOLDED IN (soundness already opens `ch-channel`, so it runs there); and
**component-count is REMOVED** (every failure it ever raised was a stale band or
a gate bug, never a real regression; `_COMPONENT_BAND` stays as reference data).
The **DOF gate splits by whether the assembly has freed operational DOF** (see
"Default-free DOF" below): an assembly with freed DOF (drive-train + channel +
magnifier + paper-drive + summing + pen) is checked by the **free-DOF set gate**
(`assert_free_dof_necessity`): at least the expected number of top-level
components read under-constrained, each freed DOF's own family among them
(necessity), AND, where the assembly's allowed coupled-family list is pinned
(`allowed_free_stems` in its `cad/config/assemblies/<stem>.yaml`), no component
OUTSIDE that list reads under-constrained (the exact-set direction: an
unintended freedom, e.g. a dropped mate on a structural part, fails soundness
loud). Every assembly with nothing freed gets the strict 0-DOF check,
unchanged. All NON-DOF gates always run on the as-built model. gear-ratios
runs on `dt-drive-train` (crank + channel meshes) and `pd-paper-drive` (15T:150T
feed mesh), the only assemblies carrying rotational gear mates (~6.5 s each).
(History: `subsystems` used to re-open all 8 and repeat the whole battery, about
95% duplicate COM work, then was trimmed to only `channel`-independence, and is
now folded into soundness entirely.)

## Default-free DOF (operational kinematics)

The default build saves a **working kinematic model** with the predetermined
operational DOF left FREE instead of frozen. That is drive-train's **crank spin**
(drag the crank in the saved `.SLDASM` and the whole geared train turns),
**cone-platform swing** (the p1 disengage: the plate, carrying the cone set AND
the crank rig on the merged column, swings on its pivot screw), **pinion engage
swing** (PR8: the strap+pinion rigid group swings on the torque shaft, the p2
setup motion, formerly park-driven at the engaged pose) **and lift-rod/cam spin**
(PR8: the eccentric-cam engage path; 4 DOF total for drive-train), plus channel's
**3 DOF per active channel** (rocker swing + connecting-rod follow +
amplitude-bar slide; 2026-07-07 the **channel lever is COUPLED** instead of
separately freed: the J5 foot-on-arc mate, holding the amplitude bar's foot axis
at its as-solved radius from the rocker's arc-centre axis `Axis3@rocker`, closes
the rocker -> bar -> lever chain, so dragging the rocker articulates the whole
channel and the lever reads under-constrained WITH it; the old J4 hard spin pin
is gone), plus magnifier's **lever knife-rock + lever-wire swing/spin** (3 DOF,
2026-07-04: the lever pivots about the summing bar's knife-edge ridge,
engineerguy video 2/4+4/4, ~6 mm tip arc, carrying the clamp/vertical-rod/
fixture group AND the magnifying-bracket (2026-07-07: the bracket AFFIXES the
rod to the rocking summing bar, so it is lock-mated to the lever instead of
grounded, and its collar carries the rod concentric at every rock angle); the
lever-wire ball-joints at the fixture hook and rides the hub drum at its 0.25
stand-off tangency; and the **WIRE-1 yoke mate**, holding the wheel's
`WireYokePoint` coincident to the lever-wire's `YokePlane` as the linearized
inextensible-wire constraint, turns the magnifying wheel with it, so the wheel
is COUPLED instead of separately freed), plus summing's **lever knife-edge
rock** (1 DOF, 2026-07-07: the summing lever rocks live on the knife-mount
ridge, the lock-mated boss-hook riding it), plus pen's **carriage travel**
(1 DOF, 2026-07-07: the rod + lock-mated marker/pen-wire slide vertically in
the v-block; the shipped model carries NO F5 pen-driver equation;
`verify:kinematics` authors the travel drive transiently from the DOF manifest
(`DRIVE_pen_travel`), installs the chained-Fourier equation on it, sweeps
`CrankDeg`, and discards unsaved), plus paper-drive's **crank spin**
(1 DOF, 2026-07-05: the crank-end T12 sprocket spins free; a native **Belt/Chain
feature** (`adapter.insert_belt_chain`, EngageBelt) couples it to the knob T24 at
the 12:24 chain ratio, and a **rack-pinion mate** feeds the platen off the knob
axis at the NET through-train travel `NET_RACK_TRAVEL_PER_KNOB_REV`; knob T24
and knob are COUPLED, and the platen feed is COUPLED instead of separately
freed). paper-drive's engaged path is a documented KINEMATIC coupling at the
faithful ch30 rest geometry: the intermediate transgear (fine-pinion to 96T
disc) keeps its 13.1 mm rest gap and the coupling spans it; the single latch arm
cannot serve both the 66.05 rest and 51.0 engaged centre distances
(DIMENSIONS.md Appendix C #8's open kinematic riddle), so the engage is coupled
instead of geometrically meshed.

The mechanism is the **kinematic DOF manifest**. A freed DOF gets NO driver
mate at all: every part is inserted on its exact Python-solved transform and
the real contact mates hold it, so the saved pose is deterministic without
full definition. The build only RECORDS each freed DOF's drive spec
(`free_dof_key=…` on the `*_driver` helpers, which `_assembly` records as
`entities`/scalars/rest value/mate side) into a sidecar `.<stem>.dof.json`
beside the `.SLDASM` (a cached assembly output, so it rides the remote cache).
`verify:kinematics` authors those specs
TRANSIENTLY (`_assembly_postbuild.author_dof_drives`, mates named
`DRIVE_<key>`) to pin or sweep a DOF on a reopened model, then discards the
model **without saving**, so the shipped `.SLDASM` stays the free kinematic
model.

(History: this replaced the two-sided "park driver" machinery (deferred
`PARK_*` mates, a `locked` build mode in `build_lock.yaml`, and a release
0-DOF closure proof, `assert_park_closure`). Killed 2026-07-09: placement
already made the build deterministic, the closure re-proved what insertion
fixed, and the replay path was a recurring bug source.)

There is **no scalar DOF API** in SolidWorks COM. `soundness` proves the free
set from both directions with one status walk (`assert_free_dof_necessity`):
≥ N components under-constrained with each freed DOF's family present
(necessity), and, where the contract's `allowed_free_stems` pins the assembly's
coupled families, no component outside that list under-constrained (exact set).

## Stamps & incrementality

Gates produce no CAD artefact, so each writes a stamp under `cad/out/reports/`
(`verify-*.ok` / `check-*.ok`) as its doit target, re-running only when a
`file_dep` changes. `cad/out/` is gitignored.

## Observability: OpenTelemetry (do not `print`)

The pipeline is instrumented with **OpenTelemetry** instead of `print()`.
`cad/scripts/_telemetry.py` is the spine; it **configures itself on first use**
(the first log, span or `inject_env`; importing it only registers its exit
flush) with console logging + tracing, zero env, no collector, and is wrapped by
`_check`, so the ~170 scripts that `from _check import log, check` are
instrumented unchanged.

- **Log, don't print.** Use the severity helpers: `_telemetry.debug` (`..`),
  `.info` (`--`), `.success` (the old `  OK  `), `.warn` (`!!`), `.error` (`xx`).
  Each prints the historical glyph line to **stderr** *and* emits a correlated
  OTel log record at the matching `SeverityNumber`. `_check.log`/`check` are thin
  aliases (`log` -> `debug`, a passing `check` -> `success`). New code must not
  add bare `print()` for status; reserve `print` for machine-readable stdout a
  caller pipes.
- **Log vs event (a moment IN a span is a span event).** A fact that belongs to
  a span's timeline (a cache hit/miss, a mate flip-recovery, a transient drive
  authored) is recorded with `_telemetry.event("name", **attrs)` (an OTel
  **span event** on the current span) instead of only a standalone log record.
  It shows *when within the span* it happened and carries structured attrs, and
  is a no-op when no span is recording (so a caller never guards). Keep a
  `warn`/`error` LOG for anything a human scanning the console must see. A
  routine cache miss is a `debug` log plus a `cache.miss` event, so
  warning-level builds stay concise while the trace still shows it right before
  the build it triggered. Use a plain log for narration that isn't tied to one
  span's lifetime.
- **Spans, no gaps.** Wrap work in `with _telemetry.span("name", **attrs):`,
  which sets status OK on clean exit and, on an exception, records it + sets
  ERROR before re-raising, so a failure is never a silent hole. The build is a
  TREE of operation spans instead of a monolith: the per-step focused helpers
  (`define_circle`, `extrude_at_offset`, `volume_check`, `save_part_and_images`,
  …) carry an `@_telemetry.traced("sketch.circle", label_param="label")`
  decorator, so each becomes a child span automatically. `verify.Report.gate`
  opens one per gate. **Any new COM-touching entry point must open a span**
  (mirrors the COM-spine invariant): an unparented operation is a gap. Add
  `@traced` to a new operation helper instead of leaving it inside the parent
  span unsegmented.
- **Right granularity (segment the slow, don't span the trivial).** Two failure
  modes, both regressions: (1) a long gate that is ONE opaque span, with the
  bulk of its wall-clock hidden in an unspanned region (the `no-over-constrained`,
  `gear-ratios`, `component-count` gates were each a single 80-90 s black box).
  Split the expensive COM sub-steps into named child spans (`over.rebuild` /
  `over.scan`, `gear.read_links`, `count.read`, `verify.open`), exactly as
  `gate.dof`/`gate.health` already do. (2) a tight loop that opens a span PER
  item (`dof.check` per component, `health.whats_wrong` per target), flooding
  the trace with hundreds of near-instant "OK" leaves (335 + 343 in one
  soundness pass) that drown the signal. Do NOT span per item: keep ONE span
  around the loop and record the aggregate (counts) as attributes; per-item
  lines stay `debug` logs, and offenders are named in the raised error the gate
  span records. (The retired park-closure gate was the canonical positive
  example: its per-driver suppress/re-engage cycling split into `park.*` phase
  child spans instead of one multi-minute black box; apply the same segmentation
  to any future multi-phase COM gate.)
- **Descriptive span names.** A waterfall of 40 identical
  `mate distance` rows is unreadable. The single mate chokepoint (`_assembly._mate`)
  names its span for the caller's descriptive `label` (`mate top@crank_pin <-> …`),
  keeping the mate `kind` as an attribute. Prefer a name that says WHICH thing over
  one that says only the operation TYPE.
- **The build body is one `<kind>.build` phase span.** `dodo._exec` opens a span
  NAMED for the doit task (`task part:dt_cone_gear`, `task assembly:dt_drive_train`),
  and the build subprocess CONTINUES it via the injected `TRACEPARENT`. Inside the
  subprocess `run_build` opens ONE inner `part.build` / `assembly.build` phase span
  around the `build()` body (a sibling of `sw.connect` / `sw.disconnect`), so the
  ~40 mates + gates read as children of `assembly.build drive-train` instead of a
  flat run under the task span. This is a PHASE instead of the removed `build.<target>`
  ROOT layer that mirrored the task span 1:1; connect/teardown stay OUTSIDE it.
  `build_session` still *continues* the injected doit task span (no second root)
  and opens a local `build.<target>` root only when a build script runs standalone.
  Non-build entries (`verify.py`, `export_models.py`, the `diagnostics/` probes) get
  no phase wrapper (`kind is None`), because their gates already self-group.
- **Resource = pipeline stage.** The OTel resource `service.name` (the Aspire
  "resource" column) is set PER PROCESS to its stage (`part-build` /
  `assembly-build` / `verify-<suite>` / `check-<gate>` / `export` / `release`)
  under the shared `service.namespace = harmonic-analyzer`, so a trace groups by
  subsystem instead of every span reading one umbrella name. `dodo._exec` injects
  `OTEL_SERVICE_NAME` (the standard OTel var, from `_stage_name`) into each
  subprocess env, so the child is labelled the moment it imports `_telemetry`; a
  standalone script self-labels via `_telemetry.set_service(...)` (fallback-only:
  it never clobbers an inherited label; `force=True` overrides). The resource is
  fixed at provider creation, so a relabel just routes the process's later spans
  and logs to the provider for the new resource (`_provider_for_service`); the OTel
  global provider pair is installed once and never replaced. Add a new stage to
  `_stage_name` when a new task family appears. The doit PARENT's `task <label>`
  span uses `_stage_name` too (via `service=` on `_telemetry.span`), so a task
  and the subprocess it spawns share one resource (`task part:dt_cone_gear` reads
  `part-build`, `task assembly:pn_pen` reads `assembly-build`, a drawing reads
  `drawing-export`) instead of the task reading the umbrella name while its own
  children read the stage. `harmonic-analyzer` is now a namespace and a fallback
  for an unmapped label, never a span label.
    - **`build-infra` owns the seat + cache spans.** Queueing for the COM seat and
      pulling/publishing artefacts belong to no pipeline stage, so `com.seat.wait`,
      `cache.probe` and `cache.store` are attributed to a `build-infra` resource
      (`_telemetry.BUILD_INFRA_SERVICE`), never to the stage their task belongs to,
      so the resource column answers "how much of this build was queue and transfer,
      not work?" in one filter. Together with the stage-labelled `task` span above,
      every span now names either the stage doing the work or the infrastructure
      serving it. A resource is fixed per
      provider, so this is a SECOND `TracerProvider` in the same process
      (`_provider_for_service`); every provider emits through ONE shared
      processor set: one console stream, one `traces.jsonl`, one OTLP exporter.
      Pass `service=` to
      `_telemetry.span` to put a span there; it changes only the resource, never the
      parent/child shape. (No provider has an exit hook: `shutdown()` closes the
      shared processors directly, and importing `_telemetry` registers it at exit, so it
      runs after any exit hook registered later, e.g. `_artifact_cache._join_prewarm`.)
      Logs follow their span: the logging bridge (`_ResourceRoutedLoggingHandler`)
      files a record under the resource of the span it is written under (a
      `[cache]` line inside `cache.probe` lands on `build-infra`, beside its span),
      through per-resource `LoggerProvider`s sharing the same log processors.
      A line written after its span closed names its resource explicitly:
      `_telemetry.info(..., service=_telemetry.BUILD_INFRA_SERVICE)`.
      The cache's own phases are child spans of `cache.probe`/`cache.store` on the
      same resource: `cache.connect` (SDK import + client, once per process),
      `cache.credential` (each token fetch), `cache.fetch` (total fetch envelope,
      `found`/`archive_bytes`), and `cache.download` (network-only `probe`/`body`
      phases, `bytes`/`network_bytes`, with `network_bytes_known=false` when a
      partial failure's body count is unknown). `cache.archive` summarizes
      archive/network/probe/reused bytes and local outcomes. Verification,
      local-store operations and eviction have separate `cache.verify`,
      `cache.local_store` and `cache.local_eviction` timing spans.
      `cache.unpack`, `cache.record` (miss provenance), `cache.pack` and
      `cache.upload` retain their existing units. Sidecar blobs (never
      archives) have their own spans: `cache.sidecar.upload` and
      `cache.sidecar.download` (`bytes`: the sidecar's payload) and
      `cache.sidecar.list` (`prefix`, `count`). Never use total archive bytes
      or the enclosing fetch duration as network-throughput measurements.
      A farm leaf execution in rw mode (`farm.execution` in
      `OTEL_RESOURCE_ATTRIBUTES`) opens the connection at dodo import on a daemon
      thread (`_cache.prewarm`, root span `cache.prewarm`), so its first
      `cache.probe` reuses the imported SDK, token and TLS connection; the probe
      waits at most 3 s for it, and a failed prewarm is never memoized.
- **A COM task is a CHAIN of top-level spans, one per phase (never one span that
  swallows the lot).** A cached part/assembly/drawing task emits, all as siblings:
  `cache.probe <label>` (the remote-cache restore attempt; on a HIT this IS the
  task, an Azure download, so the task never vanishes from the trace),
  `com.seat.wait <label>` (blocking on the COM seat), `cache.reprobe <label>` (the
  under-seat re-probe: a peer may have published while we queued, and on a hit that
  is another full download, so it is never inside the work span), `task <label>` (the
  work, starting once the seat is HELD) and `cache.store <label>` (the publish, whose
  `cache` attribute carries the outcome `_cache.store` returns:
  `stored`/`lost`/`skip`/`empty`/`error`/`off`, since a swallowed upload failure must not
  look like a successful publish). Each
  phase is then timed for what it is: the `task` span can no longer absorb queueing
  or network transfer, so "how long does this part take to build?" is finally
  answerable from `traces.jsonl`, which is what the watchdog calibration and every
  perf audit read. Without the split, the same part read 40 s on an idle seat and
  20 min behind a cold assembly build.
    - `_com_seat` opens the wait span and hands the caller the seconds blocked; the
      `task` span carries them as `seat_wait_s` (`_tag_seat_wait`), so the queue is
      answerable from the task span alone. On release (the `task` span having
      already closed), the seat's TOTAL elapsed time goes to a **log** record with
      `wait_s`/`held_s`/`elapsed_s` fields instead of a span event.
    - **Do not nest these.** Putting the wait inside the task span is what this
      replaced, and so is the interim fix that moved the task span's start forward
      to elide the wait: mutating a live span's start is not a spec'd operation
      (start time is recorded at CREATION; only a creation-time `start_time` may
      back-date it), and it left the pre-wait cache events dangling before their own
      span's start. Sibling spans need no timestamp surgery.
    - Cost, accepted: sibling ROOT spans are separate traces (a root has no parent,
      so "sibling" and "one trace" cannot both hold). Correlate by the `label`
      attribute every phase span carries.
- **Cache decisions stay on the phase spans.** A HIT/MISS/STORE is a `cache.*` **span
  event** + a `cache` attribute on the phase span that made the decision (`hit`/`miss`
  on `cache.probe`, `hit-after-wait`/`miss` on `task`), so a miss and the build it
  triggered are backtraceable from the signals instead of only the console. A routine
  miss is `debug`; soft errors and *actionable* drift stay `warn` (`!!`), while drift
  a non-publishing process (farm submitter, `ro` seat) cannot avoid is `debug` with
  `drift_expected` on its event. Every outcome is still appended to `cache.jsonl`.
  (`_artifact_cache.py`.)
- **Cross-process trace continuity.** `dodo._exec` (the span-less core `_run` and
  the cached part/assembly actions both call) injects W3C trace context
  (`TRACEPARENT`) into each subprocess env via `_telemetry.inject_env`; the build
  script's `build_session` extracts it, so the doit task and the process it
  spawns are **one** end-to-end trace. Preserve `env=_telemetry.inject_env()` on any
  new subprocess launch.
- **The process boundary itself is billed.** Between a task span starting and
  the child's first span (`sw.connect`) sat ~2-5 s of nothing: process creation,
  interpreter boot, and the import graph (`solidworks_mcp` + the shared helpers ≈ 0.75 s idle,
  more under `-n` contention). `inject_env` now also stamps `HARMONIC_SPAWN_NS` with
  the launch instant, and the child's `build_session`/`run_pipeline_span` calls
  `_telemetry.record_process_startup()` once, drawing `proc.startup` with children
  `proc.launch` (spawn to `_telemetry` import) and `proc.import` (import to first
  span). The spans are back-dated with OTel's creation-time `start_time`, which is
  exactly its documented use ("SHOULD only be set when span creation time has
  already passed"), so no live span is mutated. A process nobody stamped
  (standalone run) or a stale inherited stamp (>1 h) records nothing.
- **Adapter calls are spans without touching a recipe.** 42.9 h of `part.build`'s
  79.4 h (30 days to 2026-09-27) sat in no child span, and log-gap attribution put
  ~9 h of it on a build script's direct `adapter.<feature>(...)` calls
  (fillet/chamfer 2.7 h, extrude/cut/revolve 1.7 h, sketch open/close 2.3 h, ...).
  `build_session` instruments the already-imported `PyWin32Adapter` class
  (`_telemetry.instrument_adapter`, the OTel instrumentation-library pattern) so
  each document/feature/reference-geometry method in
  `_telemetry.ADAPTER_TRACED_METHODS` runs in an `adapter.<method>` span with its
  leading name/path as `arg` (never `label`: `label` at depth 0 is the farm's leaf
  key). Per-entity sketch calls stay out of the list, because that would cause the
  per-item flood above. A returned `AdapterResult` failure is an `adapter.status` +
  `error.message` attribute instead of an ERROR span (callers probe with failures). The
  wrapper lives in recipe-inert `_telemetry`, so extending the list re-keys no
  leaf; a span in the vendored adapter would re-key every leaf importing it.
- **A log record names its caller, and a failed span names its cause.** App
  Insights maps a dark gap to code through the `code.function.name` /
  `code.file.path` of the record that ends it; `_telemetry`'s helpers pass a
  `stacklevel` that skips `_telemetry`, contextlib and `_check`'s pass-through
  `log`/`check`, where every row used to read `success`/`info` in `_telemetry.py`.
  `_exit_span` also stamps `error.type` / `error.message` on the failed span:
  the exported `exception` event reaches the `exceptions` table with an empty
  message, so `dependencies | where success == false` must explain itself.
- **Telemetry must not cost seat time.** Two measured traps, both fixed, both worth
  remembering before adding an exporter. First, default endpoints are **literal
  loopback addresses, never `localhost`**: Windows resolves `localhost` to `::1`
  first, costing ~2 s per failed connection on this seat. During initial
  configuration, `_resolve_otlp_endpoint` tries IPv4 then IPv6 once per selected
  protocol and pins each reachable signal endpoint together with its protocol.
  OTLP/HTTP-protobuf uses port `18890`; OTLP/gRPC uses `18889`. Choose transport
  with `OTEL_EXPORTER_OTLP_PROTOCOL`, `OTEL_EXPORTER_OTLP_TRACES_PROTOCOL`, or
  `OTEL_EXPORTER_OTLP_LOGS_PROTOCOL`. `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` and
  `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT` win; an explicitly empty value disables only
  that signal. Explicit local endpoints, including `localhost`, are probed once.
  A schemeless local gRPC target is normalized to `http://`; a schemeless remote
  gRPC target keeps the stock exporter behavior and uses a secure channel.
  Plaintext remote collectors therefore require an explicit `http://` URL. HTTP
  global/default bases gain `/v1/traces` or `/v1/logs`. Unsupported protocols,
  unavailable explicit local collectors, and exporter-initialization failures
  disable that signal and emit a warning through the configured console/file
  logging spine. Second, OTLP export is **batched** (`BatchSpanProcessor` /
  `BatchLogRecordProcessor`), never on the calling thread, because a build
  subprocess holds the COM seat for its whole life. Console + `.jsonl` stay on
  Simple processors (live console; capture that cannot lose a record to a queue).
  The batch trade is safe only because `shutdown()` flushes both providers on
  both exit paths (`run_build`'s tail and the watchdog before `os._exit`). Timeout
  environment values use the standard integer-millisecond unit. Signal-specific
  `OTEL_EXPORTER_OTLP_TRACES_TIMEOUT` / `OTEL_EXPORTER_OTLP_LOGS_TIMEOUT` override
  global `OTEL_EXPORTER_OTLP_TIMEOUT`. Empty values fall through; malformed,
  non-positive, or oversized values warn and fall through. If neither setting
  supplies a positive 32-bit millisecond value, each OTel Python export call gets
  a one-second deadline. Shutdown can make one call per queued batch. An export
  that fails (a collector too slow for that deadline, or gone) never touches a
  tool's output or exit code: the SDK's own `opentelemetry` diagnostics are
  dropped, or shown one traceback-free `telemetry (...)` line each at
  `HARMONIC_VERBOSITY=debug`, never Python's last-resort traceback after the
  tool's verdict.
- **Where it goes.** Console (stderr) by default; full span/log JSON is also
  captured (best-effort, never fatal) under `cad/out/reports/telemetry/`
  (`traces.jsonl` / `logs.jsonl`, gitignored), or under `HARMONIC_TELEMETRY_DIR`
  when that is set and non-empty. Pass `configure(console=False)` to
  suppress the console channels without touching capture.
- **Debug from the capture instead of scrollback.** Each line of those two files is one
  OTel record: `traces.jsonl` spans carry `name`, start/end, `status`, the task
  `attributes` (label, cmd) and a `resource` whose `service.name` is the pipeline
  stage; `logs.jsonl` records carry `severity_text`/`body` plus the correlated
  trace/span ids. When diagnosing a failed, slow, or mysteriously rebuilt task,
  query these with `rg`/`jq` (filter by span name, ERROR status, stage, or a
  trace id lifted from a log line), paired with the per-task console logs teed
  under `cad/out/logs/`, instead of scraping the doit console output.
- Safety net: `cad/scripts/test_telemetry.py` (SolidWorks-free, `check:telemetry`)
  asserts the severity split, no-gap span status, log-trace correlation, and
  cross-process propagation. Run it after editing `_telemetry.py`.
  `cad/scripts/test_verify_telemetry.py` (`check:verify_telemetry`) pins the verify-
  gate span SHAPE: it drives the REAL gates through a mock SolidWorks whose COM
  calls sleep at durations calibrated from the release logs (`HARMONIC_MOCK_SCALE`,
  default 0.01 of real; `… --demo` prints the real console span tree), asserting
  the per-item floods stay collapsed and the slow gates keep their child spans. Run
  it after editing a verify gate's span structure (`verify.py` / `_assembly.py`).

## Release-diff parallelism

`cad/comparisons/tools/render_diff.py` (the SolidWorks-free diff `cut_release` runs)
parallelizes its per-mesh Hausdorff classification across a process pool
(`--jobs`, default auto). `cut_release` benefits with no change. `--jobs 1`
forces serial (debugging / a fallback if the spawn-mode pool misbehaves).

## Comparison gallery (its own task, shipped in the release bundle)

The reference-photo comparison gallery (this model overlaid on Michelson's ch30
photos) is **derived**: its CAD renders, composites, RMS scores, `index.html` and
even the prepared reference crops drift as the model (or a crop param) changes.
Tracking them dirtied the tree on every rebuild and shipped a stale gallery, so
the whole gallery is now **gitignored and regenerated**:
`cad/comparisons/{ref,render,composite}/`, `cad/comparisons/scores.json`,
`cad/comparisons/index.html`. Only the **source** stays tracked:
`cad/comparisons/manifest.json` (the pose/align source of truth), `ATTRIBUTION.md`
(CC BY credits) and `tools/`; the reference *photos* live in the pinned
`references` submodule and their crops are re-derived by `prepare_reference`.
Because nothing tracked is rewritten, the refresh can never dirty the worktree
the release tag pins (an earlier version kept `ref/` tracked and could publish a
dirty tree; Codex P2).

**Its own `gallery` task, which `release` depends on.** `gallery` runs
`export_models.py --comparisons` (`refresh_comparison_gallery()` and nothing else:
no COM, no adapter, no seat). It is ordered after `export` by a `file_dep` on
`cad/out/reports/release-neutral.json`, so the offline renderer reads settled
geometry, and renders `--stale-only` so only pairs whose geometry changed
re-render. It first **prunes** any render/composite/score/ref whose pair id left
the manifest (targeted, so it does *not* force a full re-render), so a
removed/renamed pair leaves nothing stale and the pair count stays honest.
`cut_release.py:stage_comparisons` then copies that gallery, along with
`ATTRIBUTION.md` so the redistributed CC BY imagery stays credited, under the
bundle's `cad/comparisons/`. Each release therefore publishes a fresh,
self-contained snapshot (`open cad/comparisons/index.html`).

**It fails LOUD, and that is why it left the export stage.** The refresh needs
Blender (`$HARMONIC_BLENDER` or a discovered install) and no farm worker has it,
so while it lived at the tail of `export_models.main` it had to be best-effort,
which meant a seat without Blender warned, skipped, and let `release` ship a
stale (or missing) gallery. Now the Blender-bound work is a separate task that
runs on the submitter and exits non-zero on any render/composite/scoring fault
(`export.comparisons` span; no digest stamp is written, so the next run still
sees the gallery as stale), while `export` became a farm-dispatchable COM leaf
that never touches `cad/comparisons/`. Refresh the gallery standalone anytime with
`uv run python cad/scripts/export_models.py --comparisons`, or drive the tools
directly (`uv run cad/comparisons/tools/render_offline.py`, then `gallery.py`).

## Considered but NOT done (with reasons)

- **`transcode:<stem>` (dropped).** The build writes PNGs via a single COM
  `export_image()` call (`_part_save.save_part_and_images`); there is no separable
  Pillow/BMP step in the build path to move off the seat, so there is nothing to
  parallelize. (BMP-to-Pillow transcode exists only in `cut_release._export_pngs`,
  inside the already-serial release job, so it is not worth extracting.) The release PNG
  cost is instead addressed by an **incremental render cache** keyed on
  resolved-geometry fingerprint (`cut_release._png_key`), so a geometry-unchanged
  release re-renders nothing. (STEP/STL are still SaveAs3-exported per document;
  `cad/out` is the manifest-driven render cache instead of the full per-document
  neutral set, so it cannot be copied wholesale.)
- **`diff:<stem>` per-part doit fan-out (not a fit).** `render_diff` renders the
  *whole* assembly in 4 views instead of per-part images; the expensive, parallelizable
  work is the Hausdorff loop, which is now parallelized inside the script (above)
  instead of as separate doit tasks.

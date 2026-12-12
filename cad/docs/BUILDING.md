# Building the model

Canonical stems and drawing numbers come from the frozen [subsystem identity registries](subsystem-identities.md): `cad/config/parts/<prefixed-stem>.yaml` for parts and `cad/config/assemblies/<prefixed-stem>.yaml` for assemblies. Task stems use underscores; output basenames use dashes. Assembly drawings use number 00 and retain the `-assembly` artifact suffix; fabricated parts start at 01 within each subsystem; a vendor part unique to one assembly starts at VN-50 within that direct parent; a supplier-qualified SKU used by several assemblies (or by several differing members) is one shared `sh_vn_*` part numbered MHA-SH-VN-50 onward, with heterogeneous members as named configurations, so `part:sh_vn_chain_link` builds both the `InnerLink` and `OuterLink` members and every consuming assembly or drawing selects its member configuration explicitly instead of building a parent-scoped copy.

The CAD model is generated headlessly from a clean checkout. Every task that
drives COM needs a SolidWorks seat, and there are two ways to have one:

- **A local licensed seat.** SolidWorks installed on this machine (launched via
  the 3DEXPERIENCE desktop shortcut instead of `sldworks.exe` directly), used
  only through the explicit opt-in `build.py --local-seat`
  (`HARMONIC_LOCAL_SEAT=1`). This is what the `build.py --local-seat` examples
  below assume. Without the opt-in a local run never starts or attaches to
  SolidWorks: a COM task the remote cache misses fails before the seat with
  `[local seat refused] <label>` and the `farm_build.py run <label>` to use.
  That includes SolidWorks-free targets whose closure reaches a COM task,
  such as `check:features_bound` (see the task table in
  [`AGENTS.md`](../../AGENTS.md#task-groups-the-prefix-tells-you-if-the-task-itself-needs-solidworks)).
- **A seatless submitter.** No SolidWorks here at all: `farm_build.py run`
  dispatches each cache-missing COM task as a farm leaf and restores what the
  worker published, and `watch`/`status`/`list`/`cancel` track the run; see
  [farm builds](../../DEVELOPING.md#farm-builds-farm_buildpy).

The SolidWorks-free `check:*` gates that reach no COM task, and the comparison
tooling, need no seat under either arrangement.

For orientation on how the code is organized, read
[`../../AGENTS.md`](../../AGENTS.md); for machine-local workflow (the remote
build cache, auth, provisioning) and the farm-build contract read
[`../../DEVELOPING.md`](../../DEVELOPING.md).

## One-off setup

```powershell
git submodule update --init --recursive
uv sync
```

The locked core dependencies include `rtree` and `scipy` for the release
comparison's accelerated nearest-surface queries. Filename identity changes
are paired before the Hausdorff comparison; a rename alone is not a geometry
change.

## The pipeline is one doit graph

The entire pipeline (build, verify, export, release) is one
[`doit`](https://pydoit.org) graph (`dodo.py` at the repo root). doit hashes
script + config content (immune to git/worktree mtime churn) to decide what is
stale, and propagates a part → assembly dependency DAG. When only a part
changed, the dependent assembly is refreshed (reopen + per-config
`ForceRebuild3` + health/DOF/interference gates + in-place save, in seconds)
instead of rebuilt from scratch (re-insert + re-mate ~122 components, ~500 s).
A refresh that hits a dangling mate, free DOF, or interference fails loud
(non-zero exit, leaving the `.SLDASM` untouched).

Tasks are grouped by whether they need SolidWorks; the prefix tells you at a
glance:

| group | needs SW? | where it runs | what it does |
|-------|:---:|---|--------------|
| `part:<stem>` / `assembly:<stem>` / `drawing:<stem>` | yes | local seat or farm leaf | build/refresh a part, assembly or drawing |
| `verify_soundness:<stem>` / `verify:kinematics` | yes | local seat or farm leaf | DOF/interference/health gates per (sub)assembly · motion-study pen sweep |
| `verify:soundness` | no (aggregator) | local | fans out to the `verify_soundness:<stem>` leaves; drives no COM itself |
| `export` / `package:release` | yes | local seat or farm leaf | neutral STEP/STL/glTF + scene-graph export · Pack-and-Go |
| `check:math` / `check:config` / `check:graph` / `check:undefined_names` / `check:nameplate` / `check:numerals` / `check:recipe` / `check:cache` / `check:partiso` / `check:inert` / `check:budget` | **no** | local only | Fourier math · config audit · undefined-name lint · pure-python unit tests |
| `check:machinist_review:<stem>` | **no** | submitter only | cached three-run blind review + sheet-grounded judge, only for draw scripts that opt in (default OFF: no task); warns in LEARN mode, blocks FIX/ERROR in ENFORCE |
| `gallery` | **no** (Blender + GPU) | local only | refresh the photo-vs-CAD comparison gallery; no farm worker has Blender |
| `release` | meta | local (publishes) | stages, diffs, tags and publishes; its COM half is the separate `package:release` leaf |
| **`build`** | yes | either executor | **every** part + assembly + **every** gate (the one fully-safe entry) |
| `build_bare` | yes | either executor | parts + assemblies only (a quick rebuild) |

These examples run on a local seat. For the farm, replace
`uv run python build.py --local-seat <tasks>` with
`uv run python farm_build.py run <tasks> --display-name "Owner/session - Reason" --leaf-timeout 90`
(see [farm builds](../../DEVELOPING.md#farm-builds-farm_buildpy));
the same task names select the same closure.

Cylinder-bank retention is proved analytically only, over all phases and
tolerance extremes, in `cylinder_bank_layout`: `SOUTH_DISC_CLEARANCE` (south disc
air to the 64T and the engaged alignment pinion, and the disc's retaining land)
and `RING_SLOT_MARGIN` (the thickest rod ring in the thinnest cam slot: the
ring slides there and locates its rod). The rocker bank is not retained
axially (#3114): each arm floats on the pivot shaft and follows its rod, and
`test_channel_axial_budget.py` holds the hub gaps and the ear clearances of
`rocker_bank_layout` over both banks' tolerance stacks.
No gate reads that air from the saved bodies: `interference-free` catches
overlap of the saved assembly, whose alignment pinion is parked DISENGAGED.

Drive-train drawing acceptance also inspects sheet 3 for separate arbor/spring
balloon landings, and sheet 8 step 9C against sheet 13 Detail A for the same
back MHA-DT-02 (north pedestal) blade-setting face. Explode offsets affect
presentation only; the installed geometry is unchanged.

```powershell
# The one fully-safe build: every part + assembly + every gate (= default task)
uv run python build.py --local-seat

# Local seat only: fan the SolidWorks-free check:* gates out across 4 workers while
# the COM build/verify stream stays serial (safe — see "Parallelism" below).
# Farm (`farm_build.py`): no -n; it keeps 8 leaves in flight so all five
# workers stay busy, and a hand-passed -n 4 would leave one idle.
uv run python build.py --local-seat -n 4

# Quick rebuild — parts + assemblies only, no gates or export
uv run python build.py --local-seat build_bare

# Just one part (doit selection does NOT run reverse dependents — the dependent
# .SLDASM/renders stay stale until you run plain `doit` or select them explicitly)
uv run python build.py --local-seat part:dt_cone_gear

# One shared vendor part: every consuming assembly (here mg, pn) stays stale
# until rebuilt; there is no per-parent copy to select instead
uv run python build.py --local-seat part:sh_vn_music_wire

# Just one assembly (+ its stale prerequisites), or a single gate
uv run python build.py --local-seat assembly:pd_paper_drive
uv run python build.py --local-seat verify:soundness   # one SW gate
uv run python -m doit check:math              # one offline gate (no opt-in needed)

# Neutral export, then cut the next vNN release (explicit tag after `--` is optional)
uv run python build.py --local-seat export
uv run python build.py --local-seat release

# Inspect the graph / clean
uv run python -m doit list --all
uv run python -m doit clean
```

The heterogeneous shared vendor parts preserve **every member's STEP and
isometric PNG** in their own `part:<stem>` task, alongside their one native
SLDPRT. The registry's `configuration_quantities` and `default_configuration`
are the sole member inventory:

| Part | Bare STEP/PNG member | Other members |
| --- | --- | --- |
| `sh-vn-chain-link` | `InnerLink` | `OuterLink` |
| `sh-vn-music-wire` | `LeverWire` | `PenWire` |
| `sh-vn-pivot-pin` | `RodPin` | `BarPin` |

For example, `step/sh-vn-chain-link.STEP` and
`png/sh-vn-chain-link/sh-vn-chain-link_isometric.png` depict **InnerLink only**.
OuterLink uses `step/sh-vn-chain-link--outerlink.STEP` and
`png/sh-vn-chain-link--outerlink/sh-vn-chain-link--outerlink_isometric.png`.
All suffixes use the existing lowercase configuration mesh-key convention.
Scene-generated STLs remain qualified for every named member, including
`sh-vn-chain-link--innerlink.STL`; the bare build STL remains a placement sidecar,
not another released member identity.
Configured purchased drawings read their registry metadata from the native source
part identity, not the drawing's output label. Their cache dependencies therefore
remain scoped to that source part's row.
The split registry loader requires each non-default `parts/<stem>.yaml` to define
exactly its filename-matching row; a foreign or additional row is rejected instead
of silently overriding metadata outside that drawing's cache dependencies.
Changing either member-inventory field invalidates that drawing's local freshness
digest and remote cache key, even with its native execution identity unchanged;
unrelated purchased drawings retain their keys. Keep these reads module-qualified
(`_config.parts(SPEC.source.stem)`): `from _config import parts` forces conservative
whole-config dependency expansion.
For direct `_config.parts(SPEC.source.stem)` reads, the drawing-closure ownership
guard requires the drawing's registered native source and an unshadowed `SPEC`,
not a drawing-filename exemption. The same unshadowed registered `SPEC` binding
is required for `build_supplier_spring_drawing` arguments, including supplier-only
sheets without direct configuration reads. The simplified part wrapper must
forward its caller's part name unchanged. These caller checks do not cover the
purchased-variant or purchased-fastener drawing builders.

Each part task declares and caches its member PNG files, its member STEP files
under `part-neutral/<stem>/`, and its `reports/part-neutral/<stem>.json`
certificate. The certificate records the
configuration for each file, its exact bytes, and the native `.execution`
identity. Subsequent parent-assembly saves may change raw native bytes without
changing that execution identity. The part action validates the complete member
set after execution stamping on every cache/worker return and before publishing.
An invalid restored set fails closed with its part name, cache key, and explicit
refresh recovery instruction; it never silently rebuilds or retries for success.
Full neutral export validates these part-owned files as immutable inputs, even
with `--force`, and stages the certified STEP bytes into the export-owned `step/`
tree. A feature-enrolled member's neutral STEP is instead its feature bundle's
labelled STEP (`check:features_bound` requires that exact copy), so export never
rewrites a part output or its own cache-key inputs. Missing or stale member
outputs fail closed and require an
explicit refresh of their owning part task. The release manifest records the
explicit member-to-format mapping and requires all seven configured scene STLs
instead of silently dropping a member.

Native qualification of these member STEP/PNG outputs needs only the changed
shared-part targets; it does **not** require submitting the aggregate `export`
closure. Select affected assemblies and drawings separately when qualifying
their configuration usage.

`cad/config/release.yaml` reserves the next release's Revision. Ordinary builds
never read it: every native CAD file carries `Revision = DEV` and every drawing
carries `BUILD_ID = DEV` (or `DEV-dirty`). Only the per-tree stamping leaves
(`package:stamp:solidworks`, `package:stamp:slddrw` via `package_native.py`,
aggregated by `package:release`) stamp `vNN` into the packaged copies,
re-export the release PDFs/PNGs, and verify each print matches the build PDF
outside masked BUILD/REV values. Process plans carry no revision literal; they
read the revision from the part's exported feature manifest.
Before tagging or publishing, the publisher prepares the `next_revision` update
and regenerates all README images from the staged, versioned
`cad/out/release/harmonic-analyzer-vNN` package without writing tracked files.
Missing inputs or rendering tools fail before the tag; there is no fallback to
stale images. Only after successful publication does it install those images
under `cad/docs/images/` and advance `next_revision`.

The bundle's `READOUT.md` is rendered from the error-budget report's canonical
`closed_form["mg-magnifier"]` section. The project/archive slug remains
`harmonic-analyzer`; operating-document links stay inside `docs/`, repository
citations are pinned to the release tag, and third-party reference scans retain
their source paths without being redistributed.

Every release also attaches `harmonic-analyzer-vNN-drawing-diff.zip`, separate
from the CAD bundle and geometry-diff PNGs. Extract it and open `index.html`:
added ink is blue, removed ink red, and common drawing content light gray.
It compares all drawing PDFs with the highest earlier published release;
added/removed drawings and pages are included, while unchanged pages and
title-block BUILD/REV-only changes are omitted. At 144 dpi, symmetric ink
matching tolerates one pixel per axis and 68 grayscale levels without a
changed-area cutoff. Isolated higher-contrast features beyond that neighborhood
remain changes. Small edge/thickness movements and low-contrast edits can be
missed, including gaps/bridges up to two pixels (0.35 mm) and pattern changes
inside dense ink. Printed-character inventory changes disable both tolerances,
but text order is not checked semantically. The index and `summary.json` record
the rule.
The first release shows all drawings as additions. A release with no effective
drawing changes still has an index and summary, but no PNGs. Page additions,
removals and size changes remain changes even when blank. Baseline download or
PDF-rendering errors stop publication before tagging. See the
[drawing comparison details](../../DEVELOPING.md#farm-releases).

Submit that post-release refresh in a follow-up PR whose only changes are the
`cad/config/release.yaml` `next_revision` bump and the regenerated README image
files. This exact generated-only PR is exempt
from the ordinary PR requirements and may merge immediately. Any other
plan/shop edit, code, prose, documentation, README markup or layout change
remains an ordinary PR under [the merge requirements](../../AGENTS.md#minimum-merge-gate-every-pr).
Merging it re-keys only the two per-tree stamping leaves
(`package:stamp:solidworks` and `package:stamp:slddrw`, plus seat-free
`package:manifest` and `prechips:*` tasks on the submitter): ordinary builds
carry `DEV`, so `main` stays warm after a release bump and open PR farm
evidence remains valid by key (#3734); see
[`DEVELOPING.md`](../../DEVELOPING.md#farm-releases).
During the rolling-main trial, authors provide focused checks and appropriate
native/review proof; an individual PR or stack does not need a full build to
merge. The release manager continuously full-builds main, and daily releases
still require green main and successful release checks for the released commit.

For a farm release, never run the `release` target in the disposable snapshot
(`farm_build.py` refuses it). Run
`build export package:release package:manifest check:features_bound`
(`build` supplies the drawing and check gates; the other two bind and check
every feature bundle's `features.toml`, #3469), then copy the successful run's
complete `out/` (`status` → `outputs`) over the owning worktree's `cad/out`.
There, run `uv run --frozen python -m doit -s gallery` followed by
`uv run --frozen python -m doit -s release -- vNN`. This keeps the gallery and
publish in the owning checkout and avoids local COM redispatch; see
[`DEVELOPING.md`](../../DEVELOPING.md#farm-releases).

## Parallelism

There is one SolidWorks STA seat per machine, so COM work must stay serial on it,
while the SolidWorks-*free* `check:*` gates need not. Serialization is enforced
at runtime by a cross-process file lock (the COM seat lock): every COM
subprocess grabs it before driving SolidWorks, so at most one COM task touches
the seat even under `-n N`, while `check:*` tasks (which never take the
lock) fan out in parallel. The lock is machine-global
(`%PROGRAMDATA%/harmonic-analyzer/com-seat.lock`, override `HARMONIC_COM_LOCK`),
so it also serializes COM across worktrees on the seat. Outputs land in
`cad/out/` (gitignored).

The same lock is what bounds a farm worker: it serializes that worker's own COM
session, not the fleet. Different workers hold different seats and run different
leaves at the same time, which is why a farm submitter keeps several leaves in
flight: `farm_build.py` runs doit with `-n 8` (`HARMONIC_FARM_PARALLELISM`).

## Forcing a full rebuild of one assembly

Bypass the cheap refresh by deleting its target; a missing target makes doit
take the FULL branch (hooks included):

```powershell
del cad\out\sldasm\pd-paper-drive.SLDASM
uv run python -m doit assembly:pd_paper_drive
```

## Repository layout

```
cad/               everything about the CAD reconstruction
  scripts/         Python reproduction scripts (build_<part>.py, build_<sub>_assembly.py),
                   focused helpers (_session.py, _part_save.py, _gear.py, _chain.py); refresh_assembly.py,
                   _buildgraph.py (the doit build graph lives in dodo.py at the repo root)
  scripts/diagnostics/   archived one-off probe/diag scripts (not part of the build)
  config/          YAML source-of-truth for parametrics, tolerances, materials (data layer)
  docs/            design policies: motion, tolerance, assumptions, known limitations,
                   machining DFM, and this file; docs/images holds the tracked renders
                   and photographs (docs/images/README.md says how to remake each one)
  comparisons/     photo-vs-CAD alignment + render pipeline (manifest-driven)
  out/             generated artefacts — gitignored, regenerated by doit (dodo.py)
references/        source book, video keyframes, manuals (git submodule)
research/          per-phase research notes
book/              the machining book (Quarto)
logbook/           the machining curriculum and practice log
web/               the interactive simulator (Vite + three.js)
kickstarter/       campaign planning
ai-story/          the write-up of building this with AI agents
dodo.py            doit build graph (part→assembly DAG; refresh vs full rebuild)
```

## Toolchain (pinned)

A book supplement must reproduce for years, so the toolchain is pinned like a
compiler:

- **SolidWorks**: 3DEXPERIENCE for Makers, **R2027x** (the COM API surface and
  file format change yearly; readers need a compatible release).
- **Python**: managed by `uv` from `pyproject.toml` + `uv.lock` (always `uv` +
  venv, never `--system`).

# Pose-feedback presentation benchmark (design, NOT yet run)

Which image presentation lets a vision-model subagent read camera-pose error
best? The comparison workflow's `_blend.jpg` (grayscale ref under a red-tinted
render) is the incumbent, but two incidents this cycle raise doubt: the pose
rounds were driven by side-by-side sheets (the blend was too hard to
read for coarse pose work), and a railed `tune_align` fit shipped unnoticed
because nobody re-read the blend after `--write`. This document surveys prior
art and specifies a benchmark that would settle the question empirically.
**Design only: do not run without an explicit go.**

## Prior art

Registration *visualization for humans* is a mature field; none of it has been
evaluated as *VLM input*. That gap is what this benchmark fills.

- **Medical image registration QA** (the richest source). AAPM guidance and
  clinical fusion workstations standardise four displays, all designed to make
  misregistration pop: **checkerboard composite** (alternating tiles from each
  image, where continuous anatomy across tile borders indicates registration),
  **colour fusion** (complementary channels, e.g. green vs magenta: registered
  structure sums to gray, misregistration shows as colour fringes),
  **difference image**, and **linked side-by-side cursors**. See
  [Use of image registration and fusion algorithms and techniques in
  radiotherapy (AAPM TG-132, Med. Phys. 2017)](https://aapm.onlinelibrary.wiley.com/doi/10.1002/mp.12256)
  and the [overlay/checkerboard visual-assessment
  figures](https://www.researchgate.net/figure/Image-overlay-displays-and-checkerboard-images-for-visual-assessment-a-image-overlay_fig4_364593101).
  Colour-scale choice measurably changes human comparative judgement
  ([PMC5148121](https://pmc.ncbi.nlm.nih.gov/articles/PMC5148121/)).
- **Astronomy**: the *blink comparator* (rapid temporal alternation of two
  registered plates) is historically the most sensitive human
  difference-detector (Tombaugh found Pluto with one). VLMs have no temporal
  fusion, but the closest analogue (the same framing presented as two
  sequential messages) is testable.
- **Animation**: *onion-skinning* (semi-transparent superposition of adjacent
  frames) is the direct ancestor of the user-proposed transparency ladder.
- **VLM-specific evidence** (why this needs its own benchmark instead of
  borrowing the human answer):
  - [Set-of-Mark prompting (arXiv 2310.11441)](https://arxiv.org/abs/2310.11441):
    overlaying explicit marks/grids unlocks grounding that raw images do not,
    suggesting a labelled coordinate grid may matter more than the blending
    choice itself.
  - [MuirBench (arXiv 2406.09411)](https://arxiv.org/html/2406.09411v1) and
    [position-bias analysis (arXiv 2503.13792)](https://arxiv.org/html/2503.13792v1):
    multi-image reasoning is a documented VLM weakness with strong order/
    position bias, which cautions against assuming side-by-side is well-served
    and makes randomising which side the ref is on a mandatory control.
  - Render-and-compare pose methods (iNeRF and descendants) optimise
    photometric loss by gradient, not by VLM reading, so they give no
    transferable answer.

No published work was found evaluating which composite lets a VLM estimate a
*pose delta*. The benchmark below is therefore novel.

## Question under test

Given a reference photo and a render from a perturbed camera, which
presentation maximises a vision agent's ability (three subject models; see
"Subject models") to:

1. **Detect** that the pose is off (vs an unperturbed control),
2. **Read the direction and rough magnitude** of the error in camera terms
   (az / el / roll / target-x / target-y / zoom),
3. **Converge** an iterative pose-correction loop in few rounds,

at what token cost?

## Ground truth

The 18 frozen pairs (8 ch30 + 10 book close-ups) with their user-approved
cameras are the zero-error anchors. Perturbed cases are generated, so every
case has an exactly known delta: **no LLM judging anywhere; all scoring is
deterministic.**

Perturbation grid, applied one parameter at a time plus a mixed tier:

| class | levels |
|---|---|
| az, el, roll | ±1°, ±3°, ±7°, ±15° |
| target (image-plane x and y separately) | ±5, ±15, ±40 mm |
| zoom | ×0.85, ×1.18 |
| mixed | 6 seeded 2-3-parameter combos per pair (see below) |
| control | unperturbed (for false-positive rate) |

**Target deltas are image-plane, converted at generation.** The renderer's
camera input is a 3-D world-space `target_mm`; a "target-x +15 mm" case is
produced by offsetting the pair's **resolved** base target (several anchors,
the ch30 pairs, leave `target_mm` null in the manifest and
`blender_worker.resolve_framing` substitutes the model bbox centre at render
time, so `gen_cases.py` resolves that base first) along the **unperturbed
camera's right (x) or up (y) axis** (the same r/u basis `blender_worker.py`
derives from az/el/roll), never along world X/Y (a world-axis move changes
projected sign/magnitude with azimuth and roll, corrupting the scores).
`gen_cases.py` does this conversion once and records the resulting world
target in `cases.jsonl`.

**The mixed tier is seeded, drawn once, and committed.** `gen_cases.py`
draws each pair's 6 mixed cases with `random.Random(f"{pair_id}:mixed")`
(2 or 3 distinct parameters, components sampled uniformly from the
single-parameter levels above) and records them in `cases.jsonl`, the
ground-truth artefact every run shares. Re-generating with the same seed
reproduces the identical cases; the first-pass sub-grid uses the first 4 of
each pair's 6.

Renders come from the existing `render_offline.py` path (Blender, exact
manifest camera model), so generation is pure pipeline reuse. Stratify pairs:
macro vs wide framing, dark vs white background, occlusion-heavy (ch17) vs
open (ch30 standards).

## Presentation arms

All arms consume the same two inputs (the prepared ref and the perturbed
render) and are normalised to the **same total pixel budget** (~1.4 MP per
stimulus, whether one fused image or a sheet), so no arm wins by resolution.

**Fixed framing, NOT the pipeline's content fit.** The shipping composite path
(`trim_render_file` + `composite._fitted_render`) crops the render to its
content and rescales/centres it into the ref frame, which would *silently
cancel* exactly the target- and zoom-perturbation signal this benchmark
measures (a shifted or zoomed render re-centres back onto the ref). Benchmark
renders are therefore produced **untrimmed on a fixed canvas** (skip
`trim_render_file`; the unperturbed camera defines the canvas framing for the
whole case family) and every arm pastes ref and render into that same fixed
frame with no per-image re-fitting. Fixing the canvas is necessary but NOT
sufficient: `blender_worker.aim_camera` **auto-fits the world framing per
camera** (`need_w`/`ortho_scale`/`cam_dist` from the camera's own projected
bbox), so an az/el/roll-perturbed view would silently re-fit to a different
world scale. The fixed-framing mode must therefore also **freeze the fit
basis** (target, base zoom, projected frame width and camera distance
computed ONCE from the unperturbed camera) and reuse it for every case in
the family with only the pose delta applied on top. One carve-out so the
freeze doesn't cancel the very signal it protects: **zoom cases still apply
their zoom factor to the frozen base** (frame width =
`frozen_need_w × 1.05 / (zoom₀ × factor)`), because reusing the control zoom
verbatim would render ×0.85/×1.18 cases at control scale and score a zoom
error the subject never sees. Only rotation reads survive content
fitting; translation/zoom reads require this.

**The pair's baseline 2-D align is frozen into the frame, not re-fit.** Some
approved anchors are only registered *after* the manifest `align` (e.g.
`ch30-p002` carries scale 1.13 / dy −233); pasting raw renders would make
even the zero-error control start misregistered, inflating false positives.
`gen_cases.py` applies each pair's manifest align **once**, as a constant of
the whole case family (same scale/offset for the control and every delta),
so the control sits registered and perturbations move relative to it.

| id | arm | build recipe |
|---|---|---|
| P1 | **blend-red (incumbent)** | grayscale ref + red-tinted render at α 230/255, rebuilt fixed-frame in `presentations.py`; do NOT call `composite.blend_overlay`/`_fitted_render` (their content re-fit would cancel the very target/zoom deltas under test; only the `_render_rgba` tint math is reused) |
| P2 | **side-by-side** | ref \| render, thin neutral gap (the pose-round sheets) |
| P3 | **side-by-side + labelled grid** | P2 with a 10×10 grid, row/column labels on both halves (SoM-style speakable coordinates) |
| P4 | **onion ladder** | 5-tile strip: ref/render opacity 100/0, 75/25, 50/50, 25/75, 0/100 |
| P5 | **blend-subtle** | as P1 but α ≈ 100 and a desaturated tint, so photo texture survives under the render |
| P6 | **checkerboard** | 8×8 alternating tiles ref/render (registered structure reads continuous across tile seams) |
| P7 | **green-magenta fusion** | ref → green channel, render → magenta (R+B); registered = gray, misregistration = complementary fringes |
| P8 | **difference heatmap** | \|ref−render\| grayscale → viridis/inferno colormap, plus the raw pair as thumbnails |
| P9 | **edge overlay** | render's silhouette/Canny edges drawn 2 px in a saturated colour over the untouched colour ref (photo texture fully visible) |
| P10 | **flicker pair** | the two registered full-frame images sent as two consecutive images in one message (blink-comparator analogue); each frame downscaled so the two together fit the shared ~1.4 MP budget (~0.7 MP each) so P10 does not win by carrying twice the pixels |
| P11 | **dashboard** | one sheet: small sbs pair + P7 fusion + P9 edges (does combining views beat any single view?) |

Secondary factor: **coordinate grid on/off**. SoM suggests the grid may
contribute more than the blend mode; measuring it separately avoids
attributing its gain to an arm. The grid phase is scheduled **inside the
first pass, after T1 and before T2** (T2's arm set depends on its outcome):
grid-ON variants of **each subject model's own T1 top-3** (per-model
selection, exactly like T2's) rerun the same 6-pair × 27-case sub-grid at
N = 3 (the grid-OFF numbers are that model's T1) ≈ 1.5k calls ≈ 2.2M tokens
per model (the per-model figure already assumes this). **P3 is exempt**: it
already carries the grid, and its grid-OFF baseline is P2's own T1 numbers.
If P3 makes the top-3 it enters the grid comparison as-is (there is no
"P3+grid" variant to invent), and its grid-phase slot is **backfilled by the
highest-ranked arm with a distinct grid variant**; that also skips P2, whose
grid-ON variant IS P3 and is already measured (pinned, never skipped, so
every execution measures exactly three DISTINCT grid-ON variants). If a grid
variant displaces the plain arm as T1 winner, that exact `arm+grid` variant
enters T2 as an additional arm (budgeted like one), because the decision rule
must check convergence on the presentation being adopted, not its grid-less
sibling.

## Tasks

- **T1: single-shot direction read.** One stimulus, one response. The
  subagent outputs, per parameter, `direction ∈ {-, 0, +}` and a magnitude
  bucket (`small / medium / large`), as structured output. Primary metric.
  The schema names the quantity to kill a sign-inversion landmine: T1's
  field is **`estimated_delta`** (the perturbation applied to the render as
  read from the stimulus, NOT the corrective move, which is its negation;
  T2's schema is the opposite, **`recommended_correction`**). The scorer
  compares `estimated_delta` against the generated delta; a prompt/scorer
  convention mismatch would invert sign accuracy while looking perfectly
  deterministic.
  Bucket ground truth is fixed per parameter class up front: rotations:
  small ≤ 2°, medium 3-8°, large > 8° (so levels 1/3·7/15 map to
  small/medium·medium/large); target: small ≤ 8 mm, medium 9-25 mm, large
  > 25 mm (5/15/40 → small/medium/large); zoom: ×0.85 and ×1.18 both score
  as `large` (only two levels; zoom magnitude is reported but excluded from
  the headline bucket-accuracy number). Mixed-tier components inherit their
  class thresholds.
- **T2: closed loop.** The subagent iterates: read stimulus → propose a
  camera correction → harness re-renders → new stimulus, ≤ 6 rounds. Measures
  what matters in production. Target corrections
  (`recommended_correction` on target-x/y) are applied along the **original
  unperturbed camera's right/up axes on every round** (the same basis
  generation and scoring use), never the current perturbed camera's axes
  (with rotation error present the two bases disagree and convergence paths
  diverge between harnesses). Zoom corrections are a **multiplicative
  factor** on the current zoom (`new_zoom = zoom × factor`; az/el/roll and
  target are additive deltas), and the ±3% zoom gate is
  `|log(zoom/zoom_true)| ≤ log 1.03`. All three subject models run T2
  **stateless per round**: every round is a fresh call (fresh Opus
  subagent / fresh `codex exec`) whose prompt carries the **current
  stimulus image plus a text-only history of prior rounds' corrections**,
  never the prior images (a six-round cell would otherwise carry a
  triangular 1+2+…+6 image history and blow the flat per-call budget; the
  production pose loop also never re-reads old renders). This keeps the two
  backends informationally identical (`codex exec` is one-shot by design,
  and Opus must not get a persistent-conversation advantage) and means the
  budget's one-flat-call-per-round arithmetic holds for both. Run for the **top-3 arms from T1 plus
  P1 whenever it is not already among them** (the decision rule needs the
  incumbent's T2 baseline, so P1 is never skipped) plus the grid phase's
  winning `arm+grid` variant if one displaced a plain arm (≤ 5 arms; T2 is
  ~10× the per-cell cost). Arm selection is **per subject model**: each
  model runs its own T1 ranking's top-3 (+P1 +grid variant), so the Codex
  generalization check has closed-loop data for its own winner, not Opus's. Start deltas are pinned, 6 per pair, one per parameter
  class so T2 is direct evidence for every parameter the decision rule
  leans on: `az +7°`, `el −7°`, `roll +7°`, `zoom ×0.85`, `target-x +25 mm`,
  and the pair's first recorded mixed case (M1 from `cases.jsonl`).
  Convergence covers **every** perturbed parameter: az/el
  ≤ 1°, roll ≤ 1°, target ≤ 5 mm, zoom within ±3%. A roll- or zoom-carrying
  start cannot count as converged on az/el alone.
- **T3: 2AFC discrimination.** Two stimuli of the same pair (deltas d₁ < d₂),
  "which is better aligned?" Sweeping d₂/d₁ yields a psychometric curve per
  arm (the arm's *detection threshold*), cheap to run and insensitive to prompt
  wording. The 8 delta-pairs (d₁, d₂) are pinned, all **positive-signed**
  (+az, +el, +roll, +target: one fixed direction per class, so thresholds
  are reproducible even where discrimination is direction-dependent):
  az (1°, 3°), az (3°, 7°),
  az (7°, 15°), el (3°, 7°), roll (3°, 7°), target-y (5, 15 mm),
  target-y (15, 40 mm), target-x (15, 40 mm). Presentation order is NOT
  "d₁ first" (that would make "first" always correct): which delta is shown
  first follows the same deterministic schedule as the other position-bias
  controls: `(zlib.crc32(f"{pair_id}:{arm}:t3:{delta_class}".encode()) + repeat) % 2`,
  with `+ repeat` outside the hash for the same CRC-linearity reason. It is
  balanced, identical across executions and models, and recorded per row.
  Within a T3 trial the two stimuli share **identical layout**: any
  arm-internal side/order (P2/P3's ref side, P10's frame order) is keyed
  from the **base pair id**, not the delta-tagged case id, so d₁ and d₂
  cannot land on different layouts and the only within-trial difference is
  the delta magnitude; d₁/d₂ presentation order is the ONE thing the T3
  schedule varies. T3
  cells run the same N = 3 repeats as T1 (the schedule's `repeat` term is
  live): 144 trials per arm-model curve instead of a thin 48.

## Metrics

| task | metrics |
|---|---|
| T1 | per-parameter sign accuracy: the headline number is **macro-averaged over {−, 0, +} per parameter class** (≈80% of ground-truth labels are `0`, so a plain average lets an arm that always answers "no error" score ~80% while reading nothing; the macro average makes the active signs carry the score); magnitude bucket accuracy; false-positive rate on controls; per-arm confusion between parameters (e.g. az error read as target-x, the classic degeneracy) |
| T2 | final pose error (rotation geodesic ° + target mm + zoom %); rounds to reach az/el ≤ 1°, roll ≤ 1°, target ≤ 5 mm, zoom ±3% (all must hold); % diverged |
| T3 | psychometric threshold (delta ratio at 75% correct); AUC |
| all | tokens + images per decision; latency |

## Subject models (crossed factor: every cell runs on all three)

| model | invocation | pinning |
|---|---|---|
| **Claude Opus** (the production pose agent) | Agent tool, one fresh subagent per cell | the runner passes `model: "opus"` **explicitly on every spawn**, never relying on inheritance (a subagent inherits the orchestrating session's model by default, which may not be Opus). `run.py` hard-codes the override; a smoke assertion checks the spawned model id before fan-out. |
| **Codex CLI, gpt-5.5, high reasoning** (`--model codex`) | `codex exec` non-interactive, one invocation per cell (per **round** for T2; see Tasks; all three subjects run T2 stateless-per-round) | `--model gpt-5.5` + reasoning effort `high` (config flag, e.g. `-c model_reasoning_effort="high"`), stimulus images attached per cell (`-i`), same prompt template and the same JSON output schema (the runner parses the JSON from stdout). Two more pinned flags: `--skip-git-repo-check` (the sandbox workspace is deliberately NOT a git repo, and `codex exec` refuses to run outside one), and `--ignore-user-config --ignore-rules` (a seat's `$CODEX_HOME/config.toml`, including MCP servers, web search, and persistent instructions, must not silently vary the subject between seats); `run.py` also records the effective Codex config fingerprint per run. Exact flag spellings are verified against the installed `codex` version during harness build and committed in `run.py`. |
| **Codex CLI, gpt-5.6-sol, high reasoning** (`--model codex-sol`) | identical to the gpt-5.5 row: same `codex exec` path, same pinned flags, same prompt/schema; only `--model gpt-5.6-sol` differs | same as above with `--model gpt-5.6-sol`. The two Codex variants share every pinned flag and the same sandbox/schema, so they differ by model id alone, giving a clean 5.5-vs-5.6-sol generalization contrast. `run.py` maps the `--model codex-sol` id to `gpt-5.6-sol` via the `CODEX_MODELS` registry and tags each result row with the resolved model id, so a future run reproduces this exact subject from the recorded id. |

Model is fully crossed with arm × case × task: same stimuli, same prompts,
same N. Report every table per model. The **decision rule applies to the
Opus numbers** (Opus is what runs pose feedback in production); the two Codex
columns are generalization checks: if the winning arm flips between models,
report that prominently instead of averaging it away.

## Controls

- Three fixed subject models (see above), temperature 0 where the backend
  exposes it, fresh context per cell (no bleed), one fixed prompt template
  per arm (prompt text published with the benchmark; no per-arm or per-model
  tuning beyond describing the encoding).
- Balance ref/render side in P2/P3 and order in P10 (position bias is
  documented; report it as its own number). The assignment is
  deterministic, not sampled at run time: side/order =
  `(zlib.crc32(f"{case_id}:{arm}".encode()) + repeat) % 2`. The `+ repeat`
  is OUTSIDE the hash so the assignment provably flips on every repeat
  (hashing the repeat digit does not work: CRC32 is linear, so changing the
  final digit XORs the hash by a constant whose parity is even, and empirically
  the parity never flips across repeats 0/1/2 for ANY cell). Balanced across
  cells, identical across executions and all subject models; each
  `results.jsonl` row records the assignment it used.
- Equal pixel budget per stimulus; JPEG q90 everywhere.
- N ≥ 3 repeats per cell, but at temperature 0 an identical-stimulus repeat
  is a near-deterministic duplicate, so **CIs are bootstrapped over
  cases/pairs, never computed from repeats**. Repeats exist to cover the
  side/order schedule (P2/P3/P10/T3, where `repeat` changes the stimulus)
  and to absorb residual backend nondeterminism, not as independent draws.

## Size & cost envelope

The grid is 45 cases/pair (3 rotation params × 8 levels = 24, 2 target axes ×
6 levels = 12, 2 zoom levels, 6 mixed, 1 control). Full T1 would be 18 pairs
× 45 × 11 arms ≈ 8.9k cells *per model*, so the first pass subsamples: **6
stratified pairs × a 27-case sub-grid** (rotations ±3°/±15° = 12, targets
±15/±40 mm × 2 axes = 8, both zooms, the first 4 mixed, 1 control) × 11 arms
≈ 1.8k cells; with N = 3 repeats ≈ **5.3k calls ≈ 8.0M tokens per subject
model** at ~1.5k tokens/cell, ≈ 16k calls / 24M tokens across all three.
T3: 6 pairs × 8 delta-pairs × 11 arms × N = 3 ≈ 1.6k calls per model. Grid
phase: ≈ 1.5k calls per model (see "Presentation arms"). T2: ≤5 arms
(top-3 + P1 + a winning grid variant, selected per subject model) × 6 pairs
× 6 starts × ≤6 rounds ≈ 1.1k renders + calls per model worst case. First
pass all-in (T1 sub-grid + grid phase + T3 + T2): ≈ **9.5k calls ≈ 14M
tokens per model**, ~42M across all three. Generation: 18 pairs × 45 ≈ 800 Blender renders once (shared by all
arms **and all three models**), minutes on the GPU seat.

**Full-grid confirmation is a separately approved phase, not part of the
first-pass budget.** It covers the **top 3 arms, plus P1 whenever it is not
among them, plus the winning `arm+grid` variant if one displaced a plain
arm** (the retirement comparison must be full-grid vs full-grid; no
adoptable presentation may carry only subset numbers) on the cells the
first pass did not run: ≤5 arms × (18×45 − 6×27) × N = 3 ≈ **9.7k calls ≈
14.6M tokens per model**, larger than the first pass itself. Project it, report it, and get
an explicit go before starting it; the first-pass budget gate does not
authorize it.

## Harness sketch (all new code lives outside the shipping pipeline)

- `cad/comparisons/bench/presentations.py`: the 11 builders, **all** operating
  on the same fixed-frame ref/render pair (~10 lines of Pillow each; P1
  reuses only `composite._render_rgba`'s tint math, never `_fitted_render`;
  see the P1 row).
- `cad/comparisons/bench/gen_cases.py`: perturb manifest cameras (image-plane →
  world target conversion, seeded mixed draws, frozen baseline align; see
  "Ground truth") → temp manifest with synthetic case ids
  (`<pair_id>+<delta_tag>`, e.g. `…-img01+az+7`) → `render_offline.py` →
  stimuli + `cases.jsonl`. **Prerequisite flags on `render_offline.py`** (it
  currently hardcodes `composite.load_manifest()`, writes through
  `composite.pair_paths()` into the shipping `cad/comparisons/render/` tree, and
  ends with `composite.regenerate()`; all three must be bypassable):
  `--manifest <path>`, `--no-trim --canvas WxH` (fixed framing, including
  the frozen `aim_camera` framing solve, see "Presentation arms": the
  perturbed cameras must inherit the unperturbed camera's resolved
  target/zoom/frame-width/distance, not re-fit their own), `--out-root <dir>` (renders + sidecars under
  `<dir>/render/` **and prepared references under `<dir>/ref/`**, because
  `prepare_reference` also writes through `pair_paths()` into
  `cad/comparisons/ref/`, which `cut_release.stage_comparisons` ships wholesale,
  so bench refs must be redirected too, not just renders), and
  `--skip-composites` (no gallery/scores regeneration; bench stimuli are
  built by `presentations.py`). Together these guarantee bench cases never
  touch the shipping gallery cache or release bundle, whatever their ids.
- `cad/comparisons/bench/run.py`: fans out one fresh-context call per cell ×
  subject model: Opus via the Agent tool with the explicit `model: "opus"`
  override, Codex via `codex exec` (see "Subject models"); structured-output
  schema per task, appends `results.jsonl` tagged with the model; resumable
  (skip answered cells). **Ground truth is hidden from subjects**: the
  delta-tagged case ids (`…+az+7`) exist only on the generation/scorer side;
  stimuli served to a subject get **opaque ids/filenames** (a salted hash;
  the id→delta map stays private to the scorer), and each call runs in a
  clean workspace containing only the stimulus images and the prompt. This
  binds hardest on the Codex arm: `codex exec` must run with its cwd in that
  sandbox dir, NOT the repo, or it can simply read `cases.jsonl` (or the
  filename) and answer without looking at the pixels.
- `cad/comparisons/bench/report.py`: tables above + per-arm exemplar sheets.

## Decision rule

Adopt the arm (or arm+grid combo) that wins T1 macro sign accuracy with a
≥5-point margin AND does not lose T2, where "does not lose" is pinned as
**non-inferiority on two T2 metrics simultaneously**: its convergence rate
is within 5 points of the best T2 arm's, and its median rounds-to-converge
is at most 1 round more (non-converged cells enter that median as round 7,
censored at max+1, so divergence can never shrink an arm's median); ties
beyond that break on cost per decision.
Retire `_blend.jpg` generation from
the pipeline if the incumbent P1 is beaten on both, **keeping the exact
winning presentation as the artefact `composite.py` emits**: if the winner
is an `arm+grid` combo, the pipeline must generate that gridded sheet, not
fall back to the ungridded `_cad` (shipping a different presentation than
the one that won would void the benchmark's evidence). If plain P2/P3 win,
the gallery keeps `_cad` (the slider) and the pipeline simply stops paying
for blends.

Retiring the blend is a coordinated change, not a deletion: current consumers
hard-require it. `cut_release.stage_comparisons` lists
`composite/<id>_blend.jpg` in its complete-or-absent gallery validation, and
`gallery.py` renders a blend cell per pair. The retirement PR must swap both
to the winning artefact (or drop the cell) in the same change, or every
release would ship galleryless with a "gallery incomplete" warning.

## Runbook: everything an executor needs

The instruction "run the benchmark in cad/docs/pose-presentation-benchmark.md" is
sufficient given this section. All decisions are pinned; do not re-ask them.

1. **Seat preconditions**: Blender seat (the render_offline path must work),
   `uv sync` done, and a **current `cad/out` STL/boxes cache**. The benchmark
   run itself needs no SolidWorks, but *producing* that cache does
   (`doit export` is a COM-spine task on a SolidWorks seat). On a
   Blender-only seat, pull an already-built tree (remote cache / a seat that
   ran the export); do not attempt `doit export` locally. Also: `codex` CLI
   installed and authenticated, with both `gpt-5.5` and `gpt-5.6-sol` available.
2. **Build the harness first** (nothing exists yet): the four
   `cad/comparisons/bench/` files from the harness sketch, plus the four
   `render_offline.py` flags (`--manifest <path>`, `--no-trim --canvas WxH`,
   `--out-root <dir>`, `--skip-composites`). Bench outputs live in
   `cad/comparisons/bench/out/` (add it to `.gitignore`); the bench *code* is
   tracked, and so is **`cad/comparisons/bench/cases.jsonl`**, because the committed
   ground truth (mixed draws, resolved world targets, schedules) must NOT
   be written under the ignored `out/`, or later runs could silently
   regenerate different cases while reports claim they were fixed. Nothing
   the bench renders may land under `cad/comparisons/render/` or
   `cad/comparisons/composite/`.
3. **First-pass pairs** (stratified, pinned; manifest-exact ids, because the
   renderer's `--only` matches `pair["id"]` verbatim):
   `harmonic_analyzer--ch30-p002-img01` (wide, dark),
   `harmonic_analyzer--ch30-p007-img01` (wide, dark, oblique),
   `harmonic_analyzer--ch12-p002-img09` (macro, dark),
   `harmonic_analyzer--ch12-p001-img02` (macro, white bg),
   `harmonic_analyzer--ch17-p002-img06` (macro, occlusion-heavy),
   `harmonic_analyzer--ch23-p004-img02` (down-look macro).
4. **Runner config** (pinned): all three subject models per "Subject models":
   Opus subagents spawned with the **explicit `model: "opus"` override**
   (never inherited), `codex exec --model gpt-5.5` (`--model codex`) and
   `codex exec --model gpt-5.6-sol` (`--model codex-sol`), both at high
   reasoning effort; temperature 0 where exposed, fresh context per cell,
   structured output, N = 3 repeats, prompt templates committed beside the
   runner before the first full pass.
5. **Smoke before fan-out**: run ~10 hand-picked cells (one easy + one hard
   delta on two arms) **on each subject model**, verify the Opus spawn
   reports the Opus model id and the codex invocation returns parseable
   JSON, eyeball the stimuli sheets and the parsed outputs, THEN fan out. Do
   not launch 5k cells on an unsmoked harness.
6. **Budget gate (per phase, not per benchmark)**: the first pass all-in
   (T1 sub-grid ≈ 5.3k + grid phase ≈ 1.5k + T3 ≈ 1.6k + T2 ≤ 1.1k calls)
   ≈ **9.5k calls / ~14M tokens per subject model** (~42M across all three);
   abort and report if its projected total exceeds 16M tokens per model.
   Phase order within the first pass: T1 → grid phase → T3 ∥ T2 (T2's arm
   set needs T1 + grid results). T3's ladder includes ±1°/±7°/±5 mm levels
   OUTSIDE the T1 sub-grid; they exist because the generation step renders
   the **full** 45-case grid once (≈800 renders). Do not "optimize"
   generation down to the 27-case sub-grid or T3's pairs go missing. The **full-grid
   confirmation (≈ 14.6M tokens per model, see the cost envelope) is NOT
   covered by this gate**: project it after the first-pass report and get
   an explicit go before launching it.
7. **Deliverables**: `results.jsonl` + the report tables per subject model
   (per-arm T1 sign accuracy with CIs, T3 thresholds, cost per decision),
   per-arm exemplar stimulus sheets, and a recommendation applying the
   decision rule above to the Opus numbers, with the two Codex columns as
   generalization checks.

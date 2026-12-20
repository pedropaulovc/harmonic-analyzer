# Harmonic analyzer video companion

Six engineerguy videos share an interactive view of the CAD-exported analyzer.
The original YouTube player sits in the model area's lower-right corner. While
a video plays, the 3D view follows a hand-authored shot table for that video;
drag, scroll or change a control to explore (orbit, pan, zoom, turn the crank,
set the twenty channels). **Follow the video** hands the view back. Compact
mode keeps the same visible player and its audio.

Website workstream status lives on the
[Harmonic Analyzer project](https://github.com/users/pedropaulovc/projects/1).
Design notes are in [`DESIGN.md`](DESIGN.md).

## Run locally

```sh
npm --prefix web ci
npm --prefix web run fetch-model          # GLB from the pinned release
npm --prefix web run dev
```

`fetch-model` downloads only `gltf/ha-harmonic-analyzer.glb` out of the release
zip named by `MODEL_RELEASE` in `scripts/fetch-model.mjs` (HTTP range requests,
about 100 MB), deduplicates and Meshopt-compresses it losslessly
(`scripts/optimize-model.mjs`) and writes the gitignored
`public/models/ha-harmonic-analyzer.glb`. Pass a path to use a local export
instead: `npm --prefix web run fetch-model -- ../cad/out/gltf/ha-harmonic-analyzer.glb`.
Without a model the page still loads, solves the mechanism and shows the force
readout, with a visible message.

Routes accept a slug or the YouTube ID; `t` opens at a time in seconds:

| Page | Query |
|---|---|
| Intro / History | `?video=intro-history` |
| Synthesis | `?video=synthesis` |
| Analysis | `?video=analysis` |
| Operation | `?video=operation` |
| Machine spin | `?video=machine-spin` |
| Rocker arms | `?video=rocker-arms&t=300` |

Checks: `npm --prefix web run build` (strict `tsc`, then Vite) and
`npm --prefix web test` (deployment, chunked-transport, optimizer and magnifier tests).
Look at the result in a browser too: a joint driven on the wrong axis
typechecks perfectly.

## Shot tables

`content/tracks/<slug>.json` says what the 3D view shows while each video
plays; `content/cameras.json` names reusable cameras. A track has `presets`
(twenty channel amplitudes and cam phases) and contiguous `shots`, one per line:

```json
{"start":12.5,"end":19,"mode":"follow","camera":"synthesis-1","crankTurns":[0,2],"preset":"zero","setup":{"gearing":"medium-medium"}}
```

- `follow` interpolates linearly from start to end values: camera (position,
  orientation, `fov`, off-centre `principal` point) towards `cameraEnd`,
  `crankTurns`, `preset` towards `presetEnd`, and any `setupEnd` fields.
  `hold` freezes the previous follow shot's end state.
- A camera is a name from `cameras.json` or `{position, target, up?, fov, principal?}`
  in CAD machine metres; `principal` is a fraction of the view.
- `setup` overrides `MechanismInput` defaults (`gearing`, `magnification`,
  `counterHeightM`, `coneSwingRad`, `pinionCamRad`, `wireFixtureOffsetM`, …).
- `tiles` splits the 1920×1080 frame into several views (`rect` in video
  pixels, optional `mirror`); each tile inherits the shot's fields.
- `"review": "unverified"` marks rows nobody has checked against the footage;
  an optional `note` says what a row is meant to show.

To author shots, open `?video=<slug>&edit=1`. The editor scrubs the YouTube
video, lets you pick a named camera or orbit to frame one, set crank turns and
the channel preset, and copies a shot row to paste into the JSON (Vite reloads
it). It is a separate chunk, loaded only with `edit=1`. The tables were
converted once from the earlier fitted source tracks by
`scripts/convert-source-tracks.py` (in Git history).

## Mechanism data

`src/mechanics-data.ts` holds the dimensions, pivots, spring catalogue values
and chain paths that `src/mechanics.ts`, `src/magnifier.ts` and `src/scene.ts`
use. Regenerate it from the current CAD (pure spec/geometry modules and
`cad/config/`, no SolidWorks) after a CAD change:

```sh
uv run --frozen python web/scripts/export-mechanism.py --glb /path/to/raw/ha-harmonic-analyzer.glb
```

`--glb` is optional; it prints how far the CAD rest datums are from the GLB's
node transforms. To move to a new release, change `MODEL_RELEASE`, regenerate
`mechanics-data.ts`, and fix any renamed part in `src/bindings.ts` (unresolved
bindings are listed in the browser console and under the controls).

The video embeds use the official YouTube IFrame API. The site does not host or
redistribute the footage.

## Deployment

The site deploys to Cloudflare Workers (`https://harmonicanalyzer.com` from
`main`, plus per-branch PPE previews for PRs touching `web/`). Because the
optimized GLB (~31 MB) exceeds Workers Assets' 25 MiB per-file limit,
`npm run build:deploy` splits oversized assets into 24 MiB pieces that the
Worker streams back losslessly.

```sh
npm --prefix web ci
npm --prefix web run build:deploy
# Authenticated local use only; Cloudflare Workers Builds supplies credentials in CI.
npm --prefix web run deploy          # main -> production
npm --prefix web run deploy:preview  # current branch -> PPE preview
```

Full Cloudflare account IDs, preview-cleanup lifecycle rules, and chunked-asset
streaming details live in [`DEPLOYMENT.md`](DEPLOYMENT.md). Deployment never
publishes the raw CAD export.

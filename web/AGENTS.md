# AGENTS.md: web/

TypeScript + Vite + three.js (no SolidWorks, no COM).
The `/developing-solidworks` skill is not required in `web/`. Load it if a task
sends you into `cad/scripts/export_models.py` to change what the GLB contains.

## Rules

1. **Never hand-edit anything under `public/models/`.** The GLB is a CAD build
   artefact. It arrives via `npm run fetch-model` and is gitignored. If the
   model is wrong, fix the CAD instead of patching the asset.
2. **Kinematics stays free of three.js.** `src/kinematics.ts` imports nothing
   and is the only place the machine's ratios live. Motion ratios come from the
   1898 paper and `cad/config/machine/gear_train.yaml`; cite the source in a
   comment when you add a ratio. Dimensions come from `src/mechanics-data.ts`,
   generated from `cad/` by `scripts/export-mechanism.py`; regenerate it, never
   hand-edit it or eyeball a number from the model.
3. **Joints bind by name.** Add a joint by adding a `Binding` in
   `src/bindings.ts`, never by indexing into the glTF node array. An unresolved
   binding must warn and degrade, never throw.
4. **The page must work with no model.** A fresh checkout has no GLB. Treat the
   missing-model load path as a supported state with a useful message, never as
   an unhandled error.
5. **`npm run build` runs `tsc --noEmit` first.** Keep it green: strict mode
   with `noUncheckedIndexedAccess` is enabled because the code indexes
   `arrays[i]` across twenty channels.
6. **Shot tables are data.** Change what the view shows during a video in
   `content/tracks/<slug>.json` (author rows with `?edit=1`) instead of
   hardcoding it. Mark a row you have not checked against the footage
   `"review": "unverified"`. Narration and beat order follow
   `references/engineerguy-youtube/*.vtt`. Paraphrase the wording and never
   paste transcripts; the video scripts are copyrighted while the structural
   beat order is not.

## What this is for

Two audiences: someone who watched the videos and wants to poke at the machine,
and someone deciding whether to back the Kickstarter. Both want to *understand
the mechanism*, so favour clarity over spectacle: a slow crank with a visible
cam and a visible trace beats a cinematic fly-through.

## Verify before claiming done

A passing `npm run build` is necessary on its own, but visual or kinematic
changes also require running `npm run dev` and inspecting the result, because a
joint driven on the wrong axis still passes typechecking.

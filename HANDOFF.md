# HANDOFF: ph/pd-span-ref (#3891, PdSpanRef)

Worktree C:/src/ha-ph-pd-span only (fail closed). Never git stash. No farm run
that builds dt_drive_train / pd_paper_drive / ha_harmonic_analyzer: Stack A's
union proof (StackAIntegrator) is that run; own run = PD-06/08/10 parts,
drawings, features, manifests, 3 sheet reviews only, on the coordinator's
relay. Drop this file before the PR.

## Current figures (owner 2026-12-02, FINAL; supersede everything earlier)
- Q45 c: spans print as REF in parentheses in GEAR DATA on PD-06/08/10;
  "SPAN: CUT TO THE LIMITS SHOWN" removed; RV-04 (PD-06), RV-06 (PD-10)
  removed; Q35a RV-05 only ever on ph/pd-knob-shaft. No exceptions anywhere.
- PD-06 disc depth of cut .0448-.0468 below the nominal tip, cut to number.
- PD-08 cut to mesh with the made MHA-PD-06: .0467 MAX, nominal REF (WHOLE
  DEPTH row), fitting window .0462-.0467 (room .0005, on the PD-08 traveler,
  PdKnobShaft). Gate code in pd_paper_drive_knob_setting_spec: toward-S move
  judged only on pairs reading shake over .008 (moved_pair_binds); printed
  pairs gated at DETAIL K's setting less TRUE (SET_LOWEST_CENTRE_MM). The
  zero-margin gate passes by +.000048 in (necessity entry and PR).
- PD-10 depth .0680-.0700.
- Rack datum contact-ratio floor 1.162 (1.16213); C-03 full-stack floor 0.972
  (0.97220); both unrounded, recorded as owner ruling 2026-12-02, basis C-02
  RSS 1.11305 and all five terms at their limits together for the full stack.
- MHA-PD-00 step text unchanged; printed trial move .0006/.0006 ->
  .0008/.0006 as the gate code computes (PR body, N-17).
- Requirement names: plunge (PD-06, PD-10), plunge_max + mesh_mate +
  plunge_fit_min_mm (PD-08), plunge_ref_mm, span_ref, span_teeth.

## Order of work
1. Full offline gates and tests -> raw output with unrounded margins to the
   coordinator (margins: C:/Users/pedro/AppData/Local/Temp/pdspan/margins.py).
2. Own-sheet run on the coordinator's relay; run id and sha to
   C:/Users/pedro/AppData/Local/Temp/pdspan/own-sheet-run.txt.
3. PR (re-keyed leaves, PD-00 value change, floors, +.000048), Codjiflo,
   StackAIntegrator union proof and bottom-up merge. PD-09 (+-.0015,
   ph/pd-removable) rides on top of this branch.
4. Remove probe worktree C:/src/ha-pdspan-probe after merge.

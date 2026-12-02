# HANDOFF: ph/pd-span-ref (#3891, PdSpanRef)

Worktree C:/src/ha-ph-pd-span only (fail closed). Never git stash. No farm run
that builds dt_drive_train / pd_paper_drive / ha_harmonic_analyzer: Stack A's
union proof (StackAIntegrator) is that run; own run = PD-06/08/10 parts,
drawings, features, manifests, 3 sheet reviews only.

## Rulings applied (owner 2026-12-02, via coordinator; Main where noted)
- Q45 c: spans print as REF in parentheses in GEAR DATA; "SPAN: CUT TO THE
  LIMITS SHOWN" removed; RV-04 (PD-06) and RV-06 (PD-10) removed. Q35a RV-05
  only ever existed on ph/pd-knob-shaft (not here).
- Q51 C2: PD-06 depth of cut .0450-.0468 below nominal tip (DEPTH_LIMITS,
  cut to number). PD-08 cut to mesh with the made disc: .0467 MAX, nominal REF
  (WHOLE DEPTH row), "CUT TO MESH WITH MHA-PD-06: RUNS WITH NO TIGHT SPOT";
  analysis window .0460-.0467. Gate code corrected in
  pd_paper_drive_knob_setting_spec: toward-S move judged on pairs reading over
  the ceiling (moved_pair_binds); printed pairs gated at DETAIL K setting less
  TRUE (SET_LOWEST_CENTRE_MM, binds). PD-00 printed trial move changes
  .0006/.0006 -> .0008/.0006 (list in PR body; N-17 updated).
- Q51 option c: PD-10 .0684-.0700; RACK_CONTACT_RATIO_FLOOR 1.178 (datum
  1.17845 unrounded); C-03 FEED_WORST_CASE_CONTACT_RATIO_FLOOR 0.988 compared
  unrounded (Main: value 0.98852); C-02 reads 1.12937.
- Requirement names (sent to PdGearParts/PdKnobShaft): tips.plunge (PD-06,
  PD-10 bands, mm), tips.plunge_max + mesh_mate (PD-08), plunge_ref_mm,
  span_ref, span_teeth.

## Open
- Coordinator asked for owner exception wording: PD-06 .0018 and PD-10 .0016
  bands are narrower than the table's milled ±.001 row. Alternatives packet
  requested (PD-10 at .0020, PD-06 at .0020, PD-10 fit route, instruments).
- Tests not yet updated (test_pd_rack_pinion_drawing, feed/knob drawing
  tests, test_paper_drive_mesh_check, test_pd_paper_drive_assembly_drawing
  716-729/3530, test_fit_bands RADIAL_SETTING entries, check register test).
- Merge ph/pd-removable (PD-09 ±.0015 head from PdRemovableFix) when sent.
- Offline gate: ruff F821; `uv run doit check:undefined_names check:graph`;
  every check:* and pytest file importing the 3 specs, mesh modules, steps
  module; send raw output + unrounded margins to coordinator.
- Then own run, PR (list re-keyed leaves, the PD-00 value change, the 0.988
  note), Codjiflo, StackAIntegrator for union proof/merge.
- Probe worktree C:/src/ha-pdspan-probe to remove after merge.
- Analysis scripts: C:/Users/pedro/AppData/Local/Temp/pdspan/ (real.py,
  c2.py, c03.py, pd10fig.py, edges.py).

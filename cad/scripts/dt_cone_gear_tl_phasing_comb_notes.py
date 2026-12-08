"""MHA-DT-03-TL-02 phasing comb: the sheet's manufacturing notes, read by the
feature export (export_features) only.

Kept out of ``dt_cone_gear_tl_phasing_comb_spec`` so the part's native recipe does not
re-key on a notes-only change (the drawing and the feature bundle do), as
``dt_crank_pinion_pin_notes``.
"""

from __future__ import annotations

# The sheet prints no numbered note: its dimensions, their callouts, the
# thickness's SHEET STOCK and the edge note below are its requirements.
#
# dt_cone_gear_tl_phasing_comb_spec.PHASE_ERROR_MM takes every blade and the
# seat as square-edged: the window meets the space at the edge's two corners.
# The title block lets the shop break an edge R.010, which on the .020 sheet
# rounds the whole edge and moves the contact out along the flanks, past the
# T006 bond clock's few hundred-thousandths of margin (two-model tooling panel
# 2026-11-30). The stepped arm's inner edge, and the spring arm's (the second
# T030 blade, LEAN_MAX_RAD's other square edge: Codjiflo round 1 on #3940), are
# therefore left sharp, their burr only taken off (necessity register N-01).
# The requirement stands under the U at a leader to the spring arm's inner
# edge (machinist review of farm 20261130T212233792Z: a free-standing general
# note left the builder to find the edges by words; re-key review of farm
# 20261208T171618198Z: a note inside the slot sat inside the part's outline).
EDGE_NOTE = "BOTH ARMS' INNER EDGES: BURRS\nOFF ONLY, NO EDGE BREAK"
DRAWING_NOTES = " ".join(EDGE_NOTE.splitlines()) + "."

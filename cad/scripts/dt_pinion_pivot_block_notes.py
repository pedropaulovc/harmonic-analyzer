"""Pinion pivot block (MHA-DT-18): the sheet's numbered note, printed by
``draw_dt_pinion_pivot_block`` and read by the feature export (export_features).

Kept out of ``dt_pinion_pivot_block_spec`` so the part's native recipe does not
re-key on a notes-only change (the drawing and the feature bundle do), as
``sh_column_clamp_back_notes``.
"""

from __future__ import annotations

import _config

# The lift bore's .728/.085 locations from the pivot bore carry value and band
# only; their one reason and its mates go in numbered note 1, flagged from the
# lift-bore callout (rule 4: mates by drawing number; rule 26: standard words,
# not a coined "park gap"): the lift rod's eccentric cam MHA-DT-23 parks just
# clear of the follower pin MHA-DT-25 (dt_pinion_pivot_block_geometry;
# build_dt_drive_train_assembly's park-gap band).
CAM_NUMBER = _config.parts("dt-pinion-cam")["number"]
FOLLOWER_PIN_NUMBER = _config.parts("dt-pinion-cam-pin")["number"]
BLOCK_NUMBER = _config.parts("dt-pinion-pivot-block")["number"]
LIFT_BORE_NOTE_NUMBER = 1
LIFT_BORE_NOTE_TEXT = (
    f".728 AND .085 SET {CAM_NUMBER} TO {FOLLOWER_PIN_NUMBER} CLEARANCE."
)
LIFT_BORE_NOTE = f"{LIFT_BORE_NOTE_NUMBER}. {LIFT_BORE_NOTE_TEXT}"
# #2376: both blocks carry common shafts MHA-DT-19 and MHA-DT-17 ~6 in apart;
# matched-pair fit route (Form 2: clamped pair or one setup — matches CNC
# running one program on both blocks in dt_pinion_pivot_block/plan.toml).
PAIR_NOTE_NUMBER = 2
PAIR_NOTE_TEXT = (
    f"MATCHED PAIR, 2X {BLOCK_NUMBER}: MAKE BOTH BORES TOGETHER\n"
    "   PER THEIR CALLOUTS; KEEP AS A PAIR."
)
PAIR_NOTE = f"{PAIR_NOTE_NUMBER}. {PAIR_NOTE_TEXT}"
# The sheet's two numbered notes.
DRAWING_NOTES = f"{LIFT_BORE_NOTE}\n{PAIR_NOTE}"

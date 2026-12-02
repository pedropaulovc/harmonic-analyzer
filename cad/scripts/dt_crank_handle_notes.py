"""Callout text for the crank handle sheet (MHA-DT-08).

Built from the part specs so the drawing script owns only their placement.
"""

from __future__ import annotations

from dt_crank_handle_spec import PIVOT_BORE_DRILL, SCREW_NUMBER

# Owner ruling 2026-12-02 (Q40 B, simplified custom handle): the hole is the
# 3/16 drill's, drilled through from the butt in one pecked pass, at DRILLED
# HOLES.  The MHA-DT-32 shoulder runs in it and holds the title block's own
# Ø.172 +/-.005, so the callout is the drill alone (rule 25: the sheets
# agree).
PIVOT_BORE_CALLOUT = f"{PIVOT_BORE_DRILL} DRILL THRU"
# The nose-to-floor length is one of the three printed lengths that set the
# handle's end play on the MHA-DT-32 shoulder (that spec's END_PLAY_RANGE),
# so it prints at three places with its function named (rule 4: a
# three-place size given a function names its mate).
NOSE_TO_FLOOR_CALLOUT = f"SETS END PLAY ON {SCREW_NUMBER}"
# The counterbore floor's single limit names the head that seats on it.
COUNTERBORE_FLOOR_CALLOUT = f"{SCREW_NUMBER}\nHEAD SEAT"

# The sheet prints no numbered note (export_features reads this).
DRAWING_NOTES = ""

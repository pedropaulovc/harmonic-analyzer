"""Callout text for the crank handle sheet (MHA-DT-08).

Built from the part specs so the drawing script owns only their placement.
"""

from __future__ import annotations

from dt_crank_handle_cup_notes import GLUE_CLEARANCE, inch_band
from dt_crank_handle_spec import (
    CUP_NUMBER,
    PIVOT_BORE_DRILL,
    SCREW_NUMBER,
)

# The hole is the 3/16 drill's, drilled straight through, at DRILLED HOLES.
# The MHA-DT-32 shoulder runs in it, so the callout is the drill alone.
PIVOT_BORE_CALLOUT = f"{PIVOT_BORE_DRILL} DRILL THRU"
# The overall length is one of the printed lengths that set the handle's end
# play on the MHA-DT-32 shoulder (that spec's END_PLAY_RANGE), so it prints
# at three places with its function named (rule 4: a three-place size given a
# function names its mate).
OVERALL_LENGTH_CALLOUT = f"SETS END PLAY ON {SCREW_NUMBER}"
# The counterbore's three places are the glue clearance round the MHA-DT-40
# cup (rule 4): the bonded seat names its mate and prints the diametral
# clearance from both printed bands, as the cup's sheet does
# ([dwg.assembly.retention]).  The rim's flush setting is the glue step's
# (the traveler), not this sheet's.
COUNTERBORE_CALLOUT = f"{CUP_NUMBER} EPOXIED IN\n{inch_band(GLUE_CLEARANCE)} CLEARANCE"

# The sheet prints no numbered note (export_features reads this).
DRAWING_NOTES = ""

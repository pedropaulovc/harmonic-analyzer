"""Callout text for the crank handle sheet (MHA-DT-08).

Built from the part specs so the drawing script owns only their placement.
"""

from __future__ import annotations

import math

from dt_crank_handle_spec import (
    CUP_NUMBER,
    END_LIP_MIN,
    GLUE_CLEARANCE,
    PIVOT_BORE_DRILL,
    SCREW_NUMBER,
    UNIT,
)
from _title_block_units import render_number


def _inch(value_mm: float) -> str:
    return render_number(round(value_mm / 25.4, 3), UNIT, 3)


def _inch_down(value_mm: float) -> str:
    """A worst-case minimum at three places, rounded down so it never overstates."""
    return render_number(math.floor(round(value_mm / 25.4 * 1000.0, 9)) / 1000.0, UNIT, 3)


# The hole is the 3/16 drill's, drilled straight through, at DRILLED HOLES.
# The MHA-DT-32 shoulder runs in it, so the callout is the drill alone.
PIVOT_BORE_CALLOUT = f"{PIVOT_BORE_DRILL} DRILL THRU"
# The overall length is one of the printed lengths that set the handle's end
# play on the MHA-DT-32 shoulder (that spec's END_PLAY_RANGE), so it prints
# at three places with its function named ([dwg.spec.fit-necessity]: a
# three-place size given a function names its mate).
OVERALL_LENGTH_CALLOUT = f"SETS END PLAY ON {SCREW_NUMBER}"
# The counterbore's three places are the bonded fit round the MHA-DT-40 cup:
# the seat names its mate, and the printed bands being the requirement, the
# diametral clearance they give prints REF, as on the cup's sheet
# ([dwg.spec.fit-necessity], [dwg.assembly.retention]).  The rim's flush
# setting is an assembly step (MHA-DT-00), not this sheet's.  The end face's
# two edges (the counterbore's mouth and the Ø.440's corner) take no break:
# the title block's R.010 would eat the ring between them and the flat face
# the overall length and the flush cup read from; only the burr comes off.
# The block under the end view carries it: over the Ø.440 the above-callout
# lane prints one line, and a second one ran its shoulder across section
# line A (farm run 20261221T085802558Z).
COUNTERBORE_CALLOUT = (
    f"{CUP_NUMBER} EPOXIED IN\n"
    f"(CLEARANCE {_inch(GLUE_CLEARANCE[0])}-{_inch(GLUE_CLEARANCE[1])})\n"
    "END EDGES SHARP, NO BURR"
)
# The oak between the Ø.440 end and the counterbore, at the end face, is
# under the .060 floor: stated as a fact over the end's diameter
# ([dwg.dfm.shortfalls]; exception RV-01 in
# cad/config/exceptions/dt-crank-handle.yaml).
END_WALL_CALLOUT = f"WALL {_inch_down(END_LIP_MIN)} MIN"

# The sheet prints no numbered note (export_features reads this).
DRAWING_NOTES = ""

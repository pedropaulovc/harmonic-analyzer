r"""MHA-DT-40 cup drawing prose -- its feature callouts.

Split out of ``dt_crank_handle_cup_spec``: the MHA-DT-08 handle spec, the
MHA-DT-32 screw spec and the drive train import that module, so prose living
there would re-key them on every wording edit.  Only the cup's drawing
script imports this module.
"""

from __future__ import annotations

from dt_crank_handle_cup_spec import (
    FLOOR_HOLE_DRILL,
    FLOOR_HOLE_MOUTH_BREAK_MAX,
    FLOOR_MIN,
    HANDLE_NUMBER,
    OUTER_DIA_MAX,
    OUTER_DIA_MIN,
    SCREW_NUMBER,
    UNIT,
)
from dt_crank_handle_spec import COUNTERBORE_DIA_MAX, COUNTERBORE_DIA_MIN
from _title_block_units import render_number


def _inch(value_mm: float) -> str:
    return render_number(round(value_mm / 25.4, 3), UNIT, 3)

def inch_band(band_mm: tuple[float, float]) -> str:
    """``.000-.020``: a band printed at three places."""
    return f"{_inch(band_mm[0])}-{_inch(band_mm[1])}"


# The floor's hole is the #15 drill's at DRILLED HOLES, MHA-DT-32's running
# fit; its mouth under the head breaks .005 MAX, not the title block's .010
# (rule 4: the tighter limit names what it keeps).
FLOOR_HOLE_CALLOUT = (
    f"{FLOOR_HOLE_DRILL} DRILL THRU\nFLOOR SIDE\n"
    f"BREAK {_inch(FLOOR_HOLE_MOUTH_BREAK_MAX)} MAX"
)
# The depth is one of the printed lengths that set the handle's end play.
DEPTH_CALLOUT = f"SETS END PLAY ON {SCREW_NUMBER}"
# The OD's three places are the glue clearance in MHA-DT-08's Ø.420
# counterbore (owner ruling 2026-12-20, #4694): the bonded fit prints its
# diametral clearance range from both printed bands ([dwg.assembly.retention]).
# "+ 0.0" prints the line-to-line end as .000, not -0.000.
GLUE_CLEARANCE = (
    round(COUNTERBORE_DIA_MIN - OUTER_DIA_MAX, 6) + 0.0,
    round(COUNTERBORE_DIA_MAX - OUTER_DIA_MIN, 6) + 0.0,
)
OUTER_DIA_CALLOUT = f"EPOXIED IN {HANDLE_NUMBER}\n{inch_band(GLUE_CLEARANCE)} CLEARANCE"
# The overall's three places hold the floor under the bore at its limits
# (FLOOR_MIN, the .060 floor of [dwg.dfm.walls]); stated once on it, on two
# short rows that sit between its extension lines.
LENGTH_CALLOUT = f"FLOOR\n{_inch(FLOOR_MIN)} MIN"
# The bore's three places clear MHA-DT-32's head through its float.
BORE_CALLOUT = f"CLEARS {SCREW_NUMBER} HEAD"

# The sheet prints no numbered note (export_features reads this).
DRAWING_NOTES = ""

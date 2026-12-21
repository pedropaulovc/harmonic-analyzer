r"""MHA-DT-40 cup drawing prose -- its feature callouts.

Split out of ``dt_crank_handle_cup_spec``: the MHA-DT-08 handle spec, the
MHA-DT-32 screw spec and the drive train import that module, so prose living
there would re-key them on every wording edit.  Only the cup's drawing
script imports this module.
"""

from __future__ import annotations

import math

from dt_crank_handle_cup_spec import (
    FLOOR_HOLE_DRILL,
    FLOOR_MIN,
    HANDLE_NUMBER,
    SCREW_NUMBER,
    UNIT,
    WALL_MIN,
)
from dt_crank_handle_spec import GLUE_CLEARANCE
from _title_block_units import render_number


def _inch(value_mm: float) -> str:
    return render_number(round(value_mm / 25.4, 3), UNIT, 3)


def _inch_down(value_mm: float) -> str:
    """A worst-case minimum at three places, rounded down so it never overstates."""
    return render_number(math.floor(round(value_mm / 25.4 * 1000.0, 9)) / 1000.0, UNIT, 3)


# The floor's hole is the #15 drill's at DRILLED HOLES, MHA-DT-32's running
# fit; its mouth takes the title block's break.
FLOOR_HOLE_CALLOUT = f"{FLOOR_HOLE_DRILL} DRILL THRU"
# The depth is one of the printed lengths that set the handle's end play.
DEPTH_CALLOUT = f"SETS END PLAY ON {SCREW_NUMBER}"
# The OD's three places are the bonded fit in MHA-DT-08's Ø.420 counterbore
# (owner ruling 2026-12-20, #4694): the printed bands are the requirement, so
# the diametral clearance they give prints REF ([dwg.spec.fit-necessity],
# [dwg.assembly.retention]).
OUTER_DIA_CALLOUT = (
    f"EPOXIED IN {HANDLE_NUMBER}\n"
    f"(CLEARANCE {_inch(GLUE_CLEARANCE[0])}-{_inch(GLUE_CLEARANCE[1])})"
)
# The overall's three places hold the floor under the bore at its limits
# (FLOOR_MIN, the .060 floor of [dwg.dfm.walls]); stated once on it, on two
# short rows that sit between its extension lines.
LENGTH_CALLOUT = f"FLOOR\n{_inch(FLOOR_MIN)} MIN"
# The bore's three places clear MHA-DT-32's head through its float; the side
# wall it leaves under the OD is under the .060 floor, stated as a fact
# ([dwg.dfm.shortfalls]; exception RV-01 in
# cad/config/exceptions/dt-crank-handle-cup.yaml).
BORE_CALLOUT = f"CLEARS {SCREW_NUMBER} HEAD\nWALL {_inch_down(WALL_MIN)} MIN"

# The sheet prints no numbered note (export_features reads this).
DRAWING_NOTES = ""

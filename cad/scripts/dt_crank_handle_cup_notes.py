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
    HANDLE_NUMBER,
    SCREW_NUMBER,
    UNIT,
)
from _title_block_units import render_number

# The floor's hole is the #15 drill's at DRILLED HOLES, MHA-DT-32's running
# fit; its mouth under the head breaks .005 MAX, not the title block's .010
# (rule 4: the tighter limit names what it keeps).
FLOOR_HOLE_CALLOUT = (
    f"{FLOOR_HOLE_DRILL} DRILL THRU\nFLOOR SIDE\n"
    f"BREAK {render_number(round(FLOOR_HOLE_MOUTH_BREAK_MAX / 25.4, 3), UNIT, 3)} MAX"
)
# The depth is one of the printed lengths that set the handle's end play.
DEPTH_CALLOUT = f"SETS END PLAY ON {SCREW_NUMBER}"
# The OD's three places are the glue clearance in MHA-DT-08's counterbore.
OUTER_DIA_CALLOUT = f"GLUED IN {HANDLE_NUMBER}"
# The bore's three places clear MHA-DT-32's head through its float.
BORE_CALLOUT = f"CLEARS {SCREW_NUMBER} HEAD"

# The sheet prints no numbered note (export_features reads this).
DRAWING_NOTES = ""

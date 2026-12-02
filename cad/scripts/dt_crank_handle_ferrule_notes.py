r"""MHA-DT-34 ring drawing prose -- its feature callouts.

Split out of ``dt_crank_handle_ferrule_spec``: the MHA-DT-08 handle spec, the
MHA-DT-32 screw spec and the drive train import that module, so prose living
there would re-key them on every wording edit.  Only the ring's drawing
script imports this module.

Owner ruling 2026-12-02 (Q40 B, simplified custom handle): the ring is loose
on the MHA-DT-32 shoulder, nothing bonded or skimmed, so the sheet carries no
note: the hole is the 3/16 drill's, the OD the rod as supplied, and the
length one of the three printed lengths that set the handle's end play.
"""

from __future__ import annotations

from dt_crank_handle_ferrule_spec import BORE_DRILL

# The mating screw, quoted only to identify it (rule 7); the offline test
# checks it against the registry.
SCREW_NUMBER = "MHA-DT-32"

# The hole is the 3/16 drill's at DRILLED HOLES (+.004/0): the native Ø.1875
# is the drill's own decimal and the callout names it (rule 3).  The shoulder
# holds the title block's own Ø.172 +/-.005, so the callout is the drill
# alone, as on MHA-DT-08 (rule 25: the sheets agree).
BORE_CALLOUT = f"{BORE_DRILL} DRILL THRU"
# The OD is the 1/2-in rod as supplied: an untoleranced reference whose
# supplier tolerance governs.
OUTER_DIA_CALLOUT = "ROD AS SUPPLIED"
# Rule 4: a three-place size given a function names its mate.
LENGTH_CALLOUT = f"SETS END PLAY ON {SCREW_NUMBER}"

# The sheet prints no numbered note (export_features reads this).
DRAWING_NOTES = ""

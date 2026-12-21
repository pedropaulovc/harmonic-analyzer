"""Sheet text for the crank handle pivot screw (MHA-DT-32), above its spec.

``dt_crank_handle_pivot_screw_spec`` feeds the crank arm, the handle, the
ring and MHA-DT-00, so the words only this drawing prints live here: editing
them re-keys only this sheet.
"""

from __future__ import annotations

from dt_crank_handle_pivot_screw_spec import (
    CHAMFER_CALLOUT,
    HEAD_FIT_RECESS,
    THREAD_CALLOUT,
    inch_text,
)

# Owner ruling 2026-12-02 (Q40 B, simplified custom handle): the shoulder
# length is a printed size, one of the four lengths (with MHA-DT-34's,
# MHA-DT-08's overall and MHA-DT-40's depth) that set the handle's end play,
# at the title block's .XXX row.  Rule 4: a three-place size given a function names its
# mate.
SHOULDER_LENGTH_CALLOUT = "SETS END PLAY\nOF MHA-DT-08"
# The slender screw wants tailstock support.  The thread end only screws into
# the arm's tap, so a centre there touches no running, seating or slotted
# face (rule 11: say CENTRE OK where it does no harm).  Its own row under the
# thread size, at that end's leader, so it reads as this end only.
THREAD_NOTE = f"{THREAD_CALLOUT}\nCENTRE OK"
TIP_CHAMFER_CALLOUT = f"{CHAMFER_CALLOUT};\nTHREAD START"
RELIEF_CALLOUT = "UNDER THREAD ROOT"
# The relief's 45-degree lead keeps the seat annulus flat by staying inside
# the arm's tapped thread (dt_crank_handle_pivot_screw_spec), said in plain
# words (rule 26).  Rows of 18 characters at most.
RELIEF_LEAD_CALLOUT = f"{CHAMFER_CALLOUT}\nSTAYS INSIDE\nMHA-DT-06 THREAD"
# Rule 4: the shoulder's three-place size names its mates and its fit: it
# runs in MHA-DT-08's, MHA-DT-34's and MHA-DT-40's 3/16 drilled holes at the
# title block's own band.  Rows of 21 characters at most so they clear the
# Ra 63 leader.
SHOULDER_FIT_CALLOUT = "RUNNING FIT IN\nMHA-DT-08, -34, -40"
# The head seat on MHA-DT-40's floor (the cup in MHA-DT-08's end), in
# detail B: the radius
# seats the head on that floor, the head's break clears the floor's R.012
# MAX corner (rule 3's CLEARS form, rule 4).  Rows of 18 characters at most.
UNDER_HEAD_RADIUS_CALLOUT = "SEATS HEAD ON\nMHA-DT-40 FLOOR"
HEAD_CHAMFER_CALLOUT = f"{CHAMFER_CALLOUT}\nCLEARS MHA-DT-40\nFLOOR RADIUS"
# The head's diameter names what its third place keeps (rule 4): it clears
# the cup's bore through the head's float (HEAD_BORE_CLEARANCE_MIN); 18
# characters a row at most.  The head's length is made to fit and prints
# REF: the fit is the requirement, filed at the bench with MHA-DT-08 pushed
# onto MHA-DT-34 on the shoulder ([dwg.spec.fit-necessity], owner feedback
# 2026-12-20, #4694), in two lines of words ([dwg.spec.notes]).
HEAD_DIA_CALLOUT = "CLEARS MHA-DT-40\nBORE"
_FIT = "-".join(inch_text(value, 3) for value in HEAD_FIT_RECESS)
HEAD_LENGTH_CALLOUT = f"FILE {_FIT} BELOW MHA-DT-40\nRIM, MHA-DT-08 ON MHA-DT-34"

# The sheet prints no numbered note (export_features reads this).
DRAWING_NOTES = ""

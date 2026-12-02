"""The general weld note every welded 1018 frame sheet prints.

Owner rulings 2026-12-02 (#3891): Q21 process-neutral welding with ER70S-6
class filler and no preheat; Q54 d (provisional), no stress relief: the
weldments take Q22's fallback, every face roughed leaving .02, unclamped
to let them move, then finished, which is the traveler's (rule 7); Q23 one
drawing per weldment with a general weld note.  Rule 7 (a spec, never a
method): the weld metal's strength and Harvey's tip 5, that the final
sizes are taken after welding.  Pure data, so a spec module may import it.
"""

from __future__ import annotations

WELD_NOTES = (
    "1. WELD METAL 70 KSI MIN (ER70S-6 OR EQUAL). WELD SIZES MIN.\n"
    "2. DIMENSIONS APPLY AFTER WELDING."
)

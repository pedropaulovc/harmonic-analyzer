"""The general weld note every welded 1018 frame sheet prints.

Owner rulings 2026-12-02 (#3891): Q21 process-neutral welding with ER70S-6
class filler and no preheat, Q22 a an outside stress relief at 1100-1250 °F
before finish machining, Q23 one drawing per weldment with a general weld
note.  Rule 7 (a spec, never a method): the weld metal's strength, the
stress relief and Harvey's tip 5, that the final sizes are taken after
welding.  Pure data, so a spec module may import it.
"""

from __future__ import annotations

WELD_NOTES = (
    "1. WELD METAL 70 KSI MIN (ER70S-6 OR EQUAL). WELD SIZES MIN.\n"
    "2. STRESS RELIEVE 1100-1250 °F, 1 HR PER INCH, 1 HR MIN.\n"
    "3. DIMENSIONS APPLY AFTER WELDING AND STRESS RELIEF."
)

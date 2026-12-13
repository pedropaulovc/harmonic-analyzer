"""Purchased reference-sheet notes for the 9432K31 channel spring.

The sheet prints the requirement (drawing-guidelines rule 7): the 20
channel springs are one matched set, their rates within the error budget's
spring_rate tolerance of the set's mean.  The catalogue's +/-10% rate band is
too wide for channel consistency (tolerance-policy.md, spring rate; the
sheet's necessity register, cad/config/necessity/
ch-vn-channel-spring-installed.yaml, carries the check:budget numbers), so the
set is selected by measured rate.  How the set is bought and measured is
method, not geometry (machinist review, #3709): it prints in the release's
ASSEMBLY.md from ch_vn_channel_spring_matched_set, which the part builder
does not import.  Owner ruling 2026-11-28 (Pedro, #3709): the procedure
leaves the sheet, the requirement stays printed on it, and the budget stays
at its tolerance.  The second line names the ASSEMBLY.md section by its
heading, which carries this sheet's registered number, so the builder finds
the selection and its rate check (machinist review).
"""

from __future__ import annotations

import _config
from _assembly_instructions import PRINTED_NAME as INSTRUCTIONS


DRAWING_NUMBER = str(_config.parts("ch-vn-channel-spring-installed")["number"])
MATCHED_SET_SIZE = len(_config.channels())
MATCH_TOLERANCE_PERCENT = float(
    _config._doc("error_budget")["critical_features"]["spring_rate"]["tolerance"]
)

# The ASSEMBLY.md section heading the sheet cites (as printed, upper case);
# ch_vn_channel_spring_matched_set titles its section with these words.
SELECTION_SECTION = f"{DRAWING_NUMBER} MATCHED SET"
REQUIREMENT = (
    f"MATCHED SET OF {MATCHED_SET_SIZE}: RATES "
    f"\u00b1{MATCH_TOLERANCE_PERCENT:.2f}% OF MEAN."
)
DRAWING_NOTES = (
    f"{REQUIREMENT}\nSELECT PER {INSTRUCTIONS}, SECTION {SELECTION_SECTION}."
)

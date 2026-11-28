"""Purchased reference-sheet notes for the 9432K31 channel spring.

The sheet prints one requirement line (drawing-guidelines rule 7): the 20
channel springs are one matched set, their rates within the error budget's
spring_rate tolerance of the set's mean.  The catalogue's +/-10% rate band is
too wide for channel consistency (tolerance-policy.md, spring rate; the
sheet's necessity register, cad/config/necessity/
ch-vn-channel-spring-installed.yaml, carries the check:budget numbers), so the
set is selected by measured rate.  How the set is bought and measured is
method, not geometry (machinist review, #3709): it prints in the release's
ASSEMBLY.md (ha_assembly_package) from ``MATCHED_SET_STEPS`` below.  Owner
ruling 2026-11-28 (Pedro, #3709): the procedure leaves the sheet, the
requirement stays printed on it, and the budget stays at its tolerance.
"""

from __future__ import annotations

import _config
from spring_mount_geom import channel_force_n


MATCHED_SET_SIZE = len(_config.channels())
# Owner ruling relayed with the machinist-review fleet pass: order twice the
# set from one lot; if the lot cannot supply a matched set, select from
# another lot (tolerance-policy.md).
ORDER_QUANTITY = 2 * MATCHED_SET_SIZE
MATCH_TOLERANCE_PERCENT = float(
    _config._doc("error_budget")["critical_features"]["spring_rate"]["tolerance"]
)

# The shop owns no force gauge (drawing-guidelines shop table), so the rate is
# read as the stretch between two dead loads that are the same for every
# spring: the rate is the load step over the stretch, and with one load step a
# stretch within the tolerance of the set's mean is a rate within it.  The
# loads put a catalogue spring at error_budget's SET QC inside-hook lengths.
_LB_N = 4.4482216152605
QC_LENGTHS_MM = (60.0, 80.0)
QC_LOADS_LB = tuple(round(channel_force_n(length) / _LB_N, 1) for length in QC_LENGTHS_MM)

DRAWING_NOTES = (
    f"MATCHED SET OF {MATCHED_SET_SIZE}: RATE WITHIN "
    f"\u00b1{MATCH_TOLERANCE_PERCENT:.2f}% OF SET MEAN (SEE ASSEMBLY.MD)."
)

MATCHED_SET_TITLE = "MHA-CH-VN-50 channel springs: selecting the matched set"
MATCHED_SET_STEPS: tuple[str, ...] = (
    f"1. Order {ORDER_QUANTITY} McMaster-Carr 9432K31 springs from one lot.",
    "2. Hang each spring by one hook from a pin.",
    f"3. Hang a {QC_LOADS_LB[0]:.1f} lb weight from the other hook and caliper "
    "the inside-hook length.",
    f"4. Replace it with a {QC_LOADS_LB[1]:.1f} lb weight and caliper the "
    "inside-hook length again. Use the same two weights for every spring.",
    "5. Record each spring's length change (step 4 less step 3).",
    f"6. Keep {MATCHED_SET_SIZE} springs whose length changes are all within "
    f"\u00b1{MATCH_TOLERANCE_PERCENT:.2f}% of their mean. If the lot cannot "
    "supply them, select from another lot; do not move the lever holes.",
)

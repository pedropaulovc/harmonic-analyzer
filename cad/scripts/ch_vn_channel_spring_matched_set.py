"""How the MHA-CH-VN-50 channel springs' matched set is bought and measured,
the section the release's ASSEMBLY.md prints (ha_assembly_package).

The sheet prints the requirement in one line and points here (owner ruling
2026-11-28, Pedro, #3709): buying and measuring are method, not geometry
(drawing-guidelines rule 7).  The part builder imports the sheet's line from
ch_vn_channel_spring_installed_notes, so this procedure stays out of that
module: a wording edit here re-keys no SolidWorks leaf.  The steps are upper
case, as every other ASSEMBLY.md section prints, so the tool list reads them.
Pure data: no SolidWorks.
"""

from __future__ import annotations

from ch_vn_channel_spring_installed_notes import (
    DRAWING_NUMBER,
    MATCH_TOLERANCE_PERCENT,
    MATCHED_SET_SIZE,
    REQUIREMENT,
    SELECTION_SECTION,
)
from spring_mount_geom import channel_force_n

# Owner ruling relayed with the machinist-review fleet pass: order twice the
# set from one lot; if the lot cannot supply a matched set, select from
# another lot (tolerance-policy.md).
ORDER_QUANTITY = 2 * MATCHED_SET_SIZE

# The shop owns no force gauge (drawing-guidelines shop table), so the rate is
# read as the stretch between two dead loads that are the same for every
# spring: the rate is the load step over the stretch, and with one load step a
# stretch within the tolerance of the set's mean is a rate within it.  The
# loads put a catalogue spring at error_budget's SET QC inside-hook lengths.
_LB_N = 4.4482216152605
QC_LENGTHS_MM = (60.0, 80.0)
QC_LOADS_LB = tuple(
    round(channel_force_n(length) / _LB_N, 1) for length in QC_LENGTHS_MM
)

# The heading starts with the words the sheet cites for this section.
TITLE = f"{SELECTION_SECTION}: selecting the channel springs"
INTRO = (
    f"{DRAWING_NUMBER} prints the requirement: {REQUIREMENT} Select the set "
    "before MHA-CH-00's springs are hooked."
)
STEPS: tuple[str, ...] = (
    f"1. ORDER {ORDER_QUANTITY} MCMASTER-CARR 9432K31 SPRINGS FROM ONE LOT.",
    "2. HANG EACH SPRING BY ONE HOOK FROM A PIN.",
    f"3. HANG A {QC_LOADS_LB[0]:.1f} LB WEIGHT FROM THE OTHER HOOK AND CALIPER "
    "THE INSIDE-HOOK LENGTH.",
    f"4. REPLACE IT WITH A {QC_LOADS_LB[1]:.1f} LB WEIGHT AND CALIPER THE "
    "INSIDE-HOOK LENGTH AGAIN. USE THE SAME TWO WEIGHTS FOR EVERY SPRING.",
    "5. RECORD EACH SPRING'S LENGTH CHANGE (STEP 4 LESS STEP 3).",
    f"6. KEEP {MATCHED_SET_SIZE} SPRINGS WHOSE LENGTH CHANGES ARE ALL WITHIN "
    f"\u00b1{MATCH_TOLERANCE_PERCENT:.2f}% OF THEIR MEAN. IF THE LOT CANNOT "
    "SUPPLY THEM, SELECT FROM ANOTHER LOT; DO NOT MOVE THE LEVER HOLES.",
)

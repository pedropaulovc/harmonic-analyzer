"""Note text MHA-DT-03's keyed sheets state that no part recipe reads.

Only the drawing (and offline tests) import this module, so a change of
wording re-keys the sheets and leaves the cone gear's part recipe, and every
recipe that imports dt_cone_gear_notes, alone.
"""

from __future__ import annotations

# The keyway-to-tooth clock of a keyed gear, T030-T120, on note 1's keyway
# line (owner ruling 2026-11-30, Pedro, option B; rule 7's four lines): the
# keyed arbor kit MHA-DT-03-TL-05 sets it, and its whole stack summed at the
# worst reaches 1.11 deg with the keyseat centred by the shop's two-touch
# centre-find at .0005 (the kit's clock-stack check, #3940), past the title
# block's +/-1 deg; the error budget closes at 1.15 deg (error_budget.yaml
# cone_flat_clock, which test_error_budget pins to this value).
KEYWAY_CLOCK_DEG = 1.15
KEYWAY_CLOCK_TEXT = f"A TOOTH ON ITS CENTERLINE \u00b1{KEYWAY_CLOCK_DEG:.2f}\u00b0"

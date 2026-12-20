"""Note text MHA-DT-03's keyed sheets state that no part recipe reads.

Only the drawing (and offline tests) import this module, so a change of
wording re-keys the sheets and leaves the cone gear's part recipe, and every
recipe that imports dt_cone_gear_notes, alone.
"""

from __future__ import annotations

# The keyway-to-tooth clock of a keyed gear, T030-T120 (owner ruling
# 2026-12-12, Pedro, Q6, #4354, superseding 2026-11-30 option B's 1.15 deg):
# the keyed arbor kit MHA-DT-03-TL-05 sets it, and with its witness-flat sweep
# loosened to .0020 over .250 (0.458 deg, above the shop's .0005
# lever-indicator floor) its whole 6-term stack summed at the worst reaches
# 1.503 deg (the kit's clock-stack check, #3940); the error budget closes at
# 1.55 deg (error_budget.yaml cone_flat_clock, which test_error_budget pins to
# this value).  The band prints at the feature, as the angle from the keyway's
# centreline to the tooth's, on a front-view leader to the keyway: the two
# share one drawn centreline, so no native angular dimension can carry a 0°
# angle, and a band only in note 1 was the [dwg.spec.notes] finding of #4689.
KEYWAY_CLOCK_DEG = 1.55
KEYWAY_CLOCK_TEXT = (
    f"KEYWAY TO\nTOOTH CENTERLINE\n0\u00b0 \u00b1{KEYWAY_CLOCK_DEG:.2f}\u00b0"
)

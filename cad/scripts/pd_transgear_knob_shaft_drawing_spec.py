"""Print-only data for the MHA-PD-08 transgear knob shaft sheet.

Kept out of ``pd_transgear_knob_shaft_spec`` so a print-only edit re-keys
only ``draw_pd_transgear_knob_shaft``, not the part build and the collar,
cup and paper-drive recipes that read the spec.
"""

from __future__ import annotations

from pd_transgear_knob_shaft_spec import STUD_STATION_PLACES

# The knurled band's length (neck step to knurl front) is a pure reference
# the sheet dimensions between the band's crest circles (no model dimension
# carries it: the neck width and the knurl front's station from the tip
# control it).  It prints at the places of the stud stations it derives
# from.
DRAWING_REFERENCE_PRECISION = STUD_STATION_PLACES

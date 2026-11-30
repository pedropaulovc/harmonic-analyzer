"""MHA-DT-12-TL-03 clamp washer: the sheet's manufacturing notes, read by the
feature export (export_features) only.

Kept out of ``dt_cylinder_gear_tl_cam_clamp_washer_spec`` so the part's native
recipe does not re-key on a notes-only change, as
``ch_rocker_strap_tl_hub_plug_notes``.
"""

from __future__ import annotations

# The sheet prints no manufacturing note: every requirement is a dimension,
# its title-block row or its callout, and the material is the title block's.
DRAWING_NOTES = ""

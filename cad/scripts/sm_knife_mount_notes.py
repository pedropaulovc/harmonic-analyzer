"""MHA-SM-02 knife mount: drawing-only printed callout text and numbered general
notes, read by ``draw_sm_knife_mount`` and the feature export (export_features).

``draw_sm_knife_mount`` prints no general notes block: every requirement rides a
dimension, its band, a native callout or its frame, or the title block (the
finish, 27-32 HRC AS SUPPLIED; UNPAINTED, OILED, is the registry row's). Kept
out of ``sm_knife_mount_spec`` so the part's native recipe and the MHA-FR-02
closure that imports that spec do not re-key on a wording edit, as
``ch_pivot_bracket_notes`` and ``ch_rocker_hub_notes``.
"""

from __future__ import annotations

import math

import sm_knife_mount_spec as KM
import sm_vn_knife_mount_dowel_spec as DOWEL

DRAWING_NOTES = ""

# [dwg.spec.decimal-places], [dwg.spec.fit-necessity] (gap kind, register N-02),
# and [dwg.spec.notes]: the ±.002 tap-drill depth band keeps the crown web over
# the Ø.4985 knife bore above the .080 target (STUD_TAP_WEB_WORST = 2.0997 mm =
# .0827 in, vs .0797 in at ±.005). State that held wall once on the callout,
# floored to the .001 reading unit so MIN never overstates the worst-case web.
_TAP_CROWN_WALL_IN = (
    math.floor(round(KM.STUD_TAP_WEB_WORST / DOWEL.MM_PER_IN * 1000, 6)) / 1000
)
TAP_CROWN_WALL_CALLOUT = (
    f"HOLDS WALL {_TAP_CROWN_WALL_IN:.3f} MIN OVER BORE".replace(" 0.", " .")
)
TAP_BELOW_CALLOUT = TAP_CROWN_WALL_CALLOUT

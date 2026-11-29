"""Two-plate frame base (MHA-FR-01) drawing-only data: the inside-corner
limits its seats print (owner audit 2026-11-29, inside-corner seats).

The title block allows INSIDE CORNERS R.040 MAX where a feature prints no
corner, and a mate's edge break has no minimum. Each seat below prints its
own floor-corner limit, and the mate that seats on it clears that corner at
worst case, so it seats flat. The model keeps these corners sharp (inside
each MAX). Imported ONLY by ``draw_fr_harmonic_base`` and the offline tests,
so the many assemblies that read the base's geometry do not re-key on it.
"""

from __future__ import annotations

from _mcmaster_90280a837 import HEAD_DIA as CROSS_SCREW_HEAD_DIA
from _printed_tolerance import printed_band_mm
from fr_frame_attachment_spec import SCREW_SPOTFACE_DIAMETER
import fr_harmonic_base_spec as base
import fr_tube_frame_spec as tube

MM_PER_IN = 25.4
CORNER_PLACES = 3
# A margin is read to .001 in (tolerance-policy.md): each corner clears its
# mate by at least that.
READING = 0.001 * MM_PER_IN


def _corner_text(radius_mm: float) -> str:
    return f"FLOOR CORNER R{radius_mm / MM_PER_IN:.{CORNER_PLACES}f}".replace(
        "R0.", "R."
    ) + " MAX"


# Each column socket's blind floor corner: MHA-FR-03's bottom end seats on
# the socket floor in a hand-slip matched fit (no radial air to count), so
# the tube's .02 X 45° end break at its least leg must clear the corner.
SOCKET_FLOOR_CORNER_R_MAX = 0.008 * MM_PER_IN
TUBE_END_CHAMFER_MIN = tube.END_CHAMFER - printed_band_mm(
    tube.DRAWING_PRECISION["EndBreaks"]["EndChamfer"], unit=tube.UNIT
)
if TUBE_END_CHAMFER_MIN - SOCKET_FLOOR_CORNER_R_MAX < READING:
    raise AssertionError("socket floor corner lifts MHA-FR-03 off the socket floor")
SOCKET_FLOOR_CORNER_TEXT = _corner_text(SOCKET_FLOOR_CORNER_R_MAX)

# Each cross-screw spotface's floor corner: the MHA-FR-VN-53 fillister head
# (sharp under-head edge) is centred by its shank, so the smallest spotface
# leaves it this much radial air; the corner must stay inside that air.
SPOTFACE_FLOOR_CORNER_R_MAX = 0.010 * MM_PER_IN
SPOTFACE_HEAD_RADIAL_AIR_MIN = (
    SCREW_SPOTFACE_DIAMETER
    - printed_band_mm(
        base.DRAWING_PRECISION["BaseSpotFaceRearProfile"]["SpotFaceDia"],
        unit=base.UNIT,
    )
    - CROSS_SCREW_HEAD_DIA
) / 2.0
if SPOTFACE_HEAD_RADIAL_AIR_MIN - SPOTFACE_FLOOR_CORNER_R_MAX < READING:
    raise AssertionError("spotface floor corner lifts the MHA-FR-VN-53 head")
SPOTFACE_FLOOR_CORNER_TEXT = _corner_text(SPOTFACE_FLOOR_CORNER_R_MAX)

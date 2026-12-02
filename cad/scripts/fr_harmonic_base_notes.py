"""Two-plate frame base (MHA-FR-01) drawing-only data: the inside-corner
limits its seats print (owner audit 2026-11-29, inside-corner seats) and
the weldment sheet's items and joints (#3891).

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


# --- Weldment (owner rulings 2026-12-02, #3891: Q19 A a welded box of seven
# 1018 pieces, Q21 process-neutral welding, Q22 a outside stress relief,
# Q23 one drawing with the pieces as items, AWS A2.4 symbols and a general
# weld note, _weld_notes.WELD_NOTES) ----------------------------------------
#
# Each piece is milled before welding; the stock is the cold-finished bar
# or plate it is cut from (cad/config/shop-equipment/stock-to-order.toml),
# each with a saw allowance.  The deck plate spans the deck (13.16, its ends
# the deck's .12 step) and the pad's width (10.81), .51 thick at the deck;
# an end bar runs from the deck step to the flange end (2.42) across the
# flange's width (11.31) and carries its two socket bosses, two lugs and its
# share of the pocket; a long wall runs between the end bars (13.16) under
# the plate's edge, its .72 foot to the flange; the ribs span the pocket
# (16.56 and 9.87), 1.37 tall, half-lapped where they cross.
WELDMENT_TABLE_TITLE = "ITEMS"
WELDMENT_TABLE_HEADER = ("ITEM", "QTY", "DESCRIPTION", "1018 CF STOCK")
WELDMENT_ITEMS: tuple[tuple[str, str, str, str], ...] = (
    ("1", "1", "DECK PLATE", "3/4 X 12 X 13.25"),
    ("2", "2", "END BAR WITH BOSSES AND LUGS", "2 X 2-1/2 X 11.40"),
    ("3", "2", "LONG WALL", "3/4 X 1-3/4 X 13.25"),
    ("4", "1", "LONG RIB, HALF-LAPPED", "3/8 X 1-1/2 X 16.65"),
    ("5", "1", "CROSS RIB, HALF-LAPPED", "3/8 X 1-1/2 X 9.95"),
)
if sum(int(row[1]) for row in WELDMENT_ITEMS) != 7:
    raise AssertionError("the base weldment is seven pieces (#3891 Q19 A)")
# Each joint's AWS A2.4 symbol (owner ruling Q23).  W1, the deck plate's
# end on its end bar, 2 places: a 3/8 bevel groove from the pocket, the
# plate edge's .39 of contact under the deck step.  W2, the plate's edge on
# its long wall, 2 places, and W3, a long wall's end on its end bar, 4
# places: a 3/16 bevel groove from outside, flush (the pad, flange and
# underside are machined after stress relief).  W4, each rib on the deck
# plate, 2 places: a 3/16 fillet one side.  The loads are the instrument's
# own weight and the seated parts', a few pounds: the sizes are the
# smallest that fuse 1018 this thick, and keep the heat low.
WELD_W1_GROOVE_DEPTH = "3/8"
WELD_GROOVE_DEPTH = "3/16"
WELD_FILLET_SIZE = "3/16"
WELD_JOINT_COUNTS = {"W1": "2 PLACES", "W2": "2 PLACES", "W3": "4 PLACES", "W4": "2 PLACES"}

r"""Pure-data contract for MHA-DT-34, the crank handle's brass ring.

Owner ruling 2026-12-02 (Q40 B, simplified custom handle): the bright ring at
the crank end of the ebonized handle is a loose brass ring on the MHA-DT-32
shoulder, the thrust washer between the oak MHA-DT-08 and the crank arm
MHA-DT-06.  Nothing bonds it and nothing skims it: it is 1/2 in rod as
supplied, drilled 3/16 through and parted at .280.  Its length is one of the
three printed lengths that set the handle's end play (MHA-DT-32's
``END_PLAY_RANGE``), so it prints at the title block's .XXX row.

Issue #290: the sheet prints decimal inch (``drawing_unit: in``); lengths
stay physical millimetres, each the exact decimal of its printed inch value.

Local frame: the axis is local +X, the part's origin plane is the arm-bearing
end face (x=0), and the face the oak's nose bears on is at x=LENGTH -- the
handle's own frame, so the drive train places both with one transform.

PURE DATA, no SolidWorks/COM imports.
"""

from __future__ import annotations

import _config
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    drilled_undersize_mm,
    printed_band_mm,
)

UNIT = drawing_unit(
    "parts/dt-crank-handle-ferrule", _config.parts("dt-crank-handle-ferrule")
)

# The owned 1/2 in C36000 round (shop-equipment stock c360-round-1-2), its
# OD left as supplied: the ring's look only, no running or seating face.
STOCK_DIA = 0.5 * 25.4
# Cold-drawn brass rod, 1/2 in, -0.002 in (ASSUMPTION, the supplier's
# commercial tolerance; not sourced in this repo).
STOCK_DIA_MIN = round(STOCK_DIA - 0.002 * 25.4, 6)
OUTER_DIA = STOCK_DIA
# The owned 3/16 jobber drill (the ruling's "3/16 hole"): the hole's limits
# are its DRILLED HOLES row, never under the drill.  It runs loose on the
# MHA-DT-32 shoulder, which clears the smallest hole (that spec's check).
BORE_DRILL = "3/16"
BORE_DIA = 4.7625  # .1875
BORE_DIA_MIN = BORE_DIA - drilled_undersize_mm(unit=UNIT)
BORE_DIA_MAX = BORE_DIA + drilled_oversize_mm(unit=UNIT)
# .280 at the title block's .XXX: one of the end play's three printed terms.
LENGTH = 7.112  # .280
LENGTH_PLACES = 3
LENGTH_TOL = printed_band_mm(LENGTH_PLACES, unit=UNIT)

# Brass wall, on radius: the smallest stock over the largest hole.
WALL_WORST = (STOCK_DIA_MIN - BORE_DIA_MAX) / 2.0
if WALL_WORST < WALL_TARGET_MM:
    raise AssertionError("MHA-DT-34 ring wall is under .080 at the worst case")

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "FerruleProfile": {"OuterDia", "BoreDia", "Length"},
}
# The hole prints the 3/16 drill's own decimal (rule 3: a named drill keeps
# it, under DRILLED HOLES); the OD the rod's fraction as a reference; the
# length at .XXX for the end play it sets.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "FerruleProfile": {"OuterDia": 4, "BoreDia": 4, "Length": LENGTH_PLACES},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked MHA-DT-34 dimension needs authored places")
# The OD is the rod as supplied: a reference, printed as the rod's fraction.
REFERENCE_DIMENSIONS = frozenset({"OuterDia"})
STOCK_FRACTION_DENOMINATOR = 16

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 2:1"

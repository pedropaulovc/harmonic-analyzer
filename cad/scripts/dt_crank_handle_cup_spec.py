r"""Pure-data contract for MHA-DT-40, the steel cup in the crank handle's end.

Owner ruling 2026-12-20 (#4694): "make the end blunter, ring should be
actually a cup glued to handle and screw goes through it", with his section
sketch.  The bright ring at the end of the ebonized grip in the book
photographs is the rim of a steel cup glued into MHA-DT-08's end counterbore,
its rim flush with the end face.  MHA-DT-32 passes through the cup's floor;
its slotted head sits inside the cup, below the rim, and bears on the floor
when the handle is drawn outward.  The cup's depth is one of the printed
lengths that set the handle's end play (MHA-DT-32's ``END_PLAY_RANGE``).

Sizes (derived from the sketch and the photographs' proportions, logged as
delegated rulings on #2144): the floor's #15 hole is the end's running fit on
the Ø.172 shoulder, so it sets the handle's float at the head; the head Ø.300
bears on the floor outside that hole; the bore clears the head through the
float;
the wall is the thinnest that turns soundly in steel; the OD is then .410,
.93 of the grip's Ø.440 end, as in the photographs.

Issue #290: the sheet prints decimal inch (``drawing_unit: in``); lengths
stay physical millimetres, each the exact decimal of its printed inch value.

Local frame: the axis is local +X, in the handle's own frame like MHA-DT-34:
the cup's bottom (outer floor) face at x=0, the inner floor face at
x=FLOOR_THICKNESS and the rim at x=LENGTH.  The drive train places it with
the handle's transform shifted so the rim meets the oak's end face.

PURE DATA, no SolidWorks/COM imports.
"""

from __future__ import annotations

from _inch_wall_limits import WALL_FLOOR_MM
from _printed_tolerance import (
    drilled_oversize_mm,
    drilled_undersize_mm,
    edge_break_chamfer_mm,
    printed_band_mm,
)

UNIT = "in"
MM_PER_IN = 25.4

EDGE_BREAK_MAX_MM = edge_break_chamfer_mm(unit=UNIT)
_GENERAL_3PL = printed_band_mm(3, unit=UNIT)

# The owned 1/2 in 1018 cold-finished round (shop-equipment stock
# 1018-round-1-2), turned down to the OD.
STOCK_DIA = 0.5 * MM_PER_IN

# The OD, .410 at the .XXX row: glued in MHA-DT-08's Ø.420 counterbore.
OUTER_DIA = 10.414  # .410
OUTER_DIA_TOL = _GENERAL_3PL
OUTER_DIA_MIN = OUTER_DIA - OUTER_DIA_TOL
OUTER_DIA_MAX = OUTER_DIA + OUTER_DIA_TOL
# The bore, .345 at the .XXX row, bored flat-bottomed: it clears MHA-DT-32's
# head with the handle anywhere in its float on the shoulder.
BORE_DIA = 8.763  # .345
BORE_DIA_TOL = _GENERAL_3PL
BORE_DIA_MIN = BORE_DIA - BORE_DIA_TOL
BORE_DIA_MAX = BORE_DIA + BORE_DIA_TOL
# Rim to the inner floor face, .175 at the .XXX row: an end-play term.
DEPTH = 4.445  # .175
DEPTH_PLACES = 3
DEPTH_TOL = printed_band_mm(DEPTH_PLACES, unit=UNIT)
# Overall, rim to bottom, .245 at the .XXX row: the floor is the difference.
LENGTH = 6.223  # .245
LENGTH_PLACES = 3
LENGTH_TOL = printed_band_mm(LENGTH_PLACES, unit=UNIT)
FLOOR_THICKNESS = round(LENGTH - DEPTH, 6)  # .070
# The floor's hole, the owned #15 drill (.180): MHA-DT-32's Ø.172 +/-.005
# shoulder runs in it, the closer of the handle's two holes, so it carries the
# handle's end and sets the head's float in the cup (MHA-DT-32's
# CUP_FLOAT_MAX).  The cup is glued on the drill's shank through it and into
# MHA-DT-08's 3/16 hole.
FLOOR_HOLE_DRILL = "#15"
FLOOR_HOLE_DIA = 4.572  # .180
FLOOR_HOLE_DIA_MIN = FLOOR_HOLE_DIA - drilled_undersize_mm(unit=UNIT)
FLOOR_HOLE_DIA_MAX = FLOOR_HOLE_DIA + drilled_oversize_mm(unit=UNIT)
# The hole's mouth on the floor's inner face, under MHA-DT-32's head: the
# title block's break (.010 MAX); the head's bearing annulus is figured over
# it (dt_crank_handle_head_seat_spec).
FLOOR_HOLE_MOUTH_BREAK_MAX = EDGE_BREAK_MAX_MM
# The floor's inside corner: the boring bar's nose, R.012 MAX, so the
# smallest .020 chamfer under MHA-DT-32's head clears it with the head
# against the bore (dt_crank_handle_head_seat_spec).  The title block's
# R.040 would stand the head off the floor.
INSIDE_CORNER_R_MAX = 0.3048  # .012
INSIDE_CORNER_R_BAND = (0.0, -INSIDE_CORNER_R_MAX)  # (upper, lower)
INSIDE_CORNER_R_TOL_TYPE = 6  # swTolType_e.swTolMAX: prints "R.012 MAX"

# Unprinted design margin: the bore's wander off the turned OD in one chucking.
BORE_ECCENTRICITY = 0.0508  # .002

# The wall on radius, smallest OD over largest bore, off by the wander.
WALL_NOMINAL = round((OUTER_DIA - BORE_DIA) / 2.0, 6)  # .0325
WALL_MIN = round((OUTER_DIA_MIN - BORE_DIA_MAX) / 2.0 - BORE_ECCENTRICITY, 6)
FLOOR_MIN = round(FLOOR_THICKNESS - LENGTH_TOL - DEPTH_TOL, 6)  # .060

for _ok, _what in (
    (OUTER_DIA_MAX < STOCK_DIA, "the cup is not turnable from 1/2-in rod"),
    (WALL_MIN > 0.0, "the cup's wall vanishes at its limits"),
    (FLOOR_MIN >= WALL_FLOOR_MM, "the cup's floor is under .060 at its limits"),
    (
        BORE_DIA_MIN / 2.0 - INSIDE_CORNER_R_MAX
        > FLOOR_HOLE_DIA_MAX / 2.0 + FLOOR_HOLE_MOUTH_BREAK_MAX,
        "the floor corner leaves no flat floor round the hole",
    ),
):
    if not _ok:
        raise AssertionError(f"MHA-DT-40: {_what}")

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "CupProfile": {"OuterDia", "BoreDia", "Depth", "Length", "FloorHoleDia", "InsideCornerR"},
}
# The OD, bore, depth and length at the .XXX row; the hole the #15 drill's
# own decimal (rule 3); the corner its single limit.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "CupProfile": {
        "OuterDia": 3,
        "BoreDia": 3,
        "Depth": DEPTH_PLACES,
        "Length": LENGTH_PLACES,
        "FloorHoleDia": 3,
        "InsideCornerR": 3,
    },
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked MHA-DT-40 dimension needs authored places")

HANDLE_NUMBER = "MHA-DT-08"
SCREW_NUMBER = "MHA-DT-32"
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 2:1"

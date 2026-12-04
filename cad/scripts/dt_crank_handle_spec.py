r"""Pure-data dimensional contract shared by the crank handle and its
manufacturing drawing.

PURE DATA, no SolidWorks/COM imports.  A turned, ebonized oak pear grip that
spins on the MHA-DT-32 shoulder.  Owner ruling 2026-12-02 (Q40 B, the
simplified custom handle): the oak is turned in one chucking with no tenon:
the butt faced, a counterbore for the MHA-DT-32 head cut in it, a 3/16 hole
drilled through from the butt in one pecked pass (Q41 a), the outside turned
to the profile below with the nose at Ø.50, parted off and ebonized.  A loose
brass ring MHA-DT-34 sits between the nose and the crank arm as the thrust
washer; the slotted MHA-DT-32 head in the counterbore is the bright disc at
the butt.  Nothing is bonded and nothing is cut to a measured stack: the end
play comes from printed lengths (MHA-DT-32's ``END_PLAY_RANGE``).

User rulings 2026-09-30 (ch30 eight-views-4, the true side view, and the
approved CadQuery concept v4) give the outside: the grip flares from the nose
down to a slim waist, swells in an S-curve to the maximum at 0.72 of the
length, and domes down to an end round on the flat oak butt round the
counterbore.  Five tangent arcs, in turn:

* flare      -- concave, from the nose OD to the waist;
* S concave  -- from the waist (horizontal tangent) to the inflection;
* S convex   -- from the inflection to the swell (horizontal tangent);
* dome       -- convex, from the swell towards the butt;
* end round  -- convex, tangent to the dome, cresting on the flat butt.

The sheet prints what the turner sets out and calipers: the stations from the
nose face, the waist, swell and crest diameters and the end round, at the
title block's .XX band (the walls read them, so .X is not open to them); the
tangencies fix the other radii, which print as references.

Owner ruling B on #1375 derives the butt crest from the counterbore's largest
diameter, the .XX band, both eccentricities, the counterbore mouth's break
(#2170) and the rule-17 oak wall target plus a radial margin.

Issue #290: the sheet prints decimal inch (``drawing_unit: in``).  Every
nominal is the exact millimetre decimal of its printed inch value, and every
band, edge break and wall limit below is the inch title block's.

Frame: the handle axis is local +X and x=0 is the MHA-DT-34 ring's
arm-bearing face, the plane the drive train seats on the arm, with the oak
pushed against the ring.  The oak runs from its nose at the ring's length to
its butt at HANDLE_LENGTH.
"""

from __future__ import annotations

import math

import _config
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    printed_band_mm,
)
from _title_block_units import render_number
from dt_crank_handle_ferrule_spec import LENGTH as RING_LENGTH

UNIT = drawing_unit("parts/dt-crank-handle", _config.parts("dt-crank-handle"))
MM_PER_IN = 25.4


def inch_text(value_mm: float, places: int) -> str:
    """``value_mm`` as this sheet prints it: ``.395``, ``2.28``."""
    return render_number(round(value_mm / MM_PER_IN, places), "in", places)


def _to_grid(value_mm: float, places: int, rounding) -> float:
    """``value_mm`` moved onto the printed inch grid by ``rounding``
    (``math.ceil`` or ``math.floor``), as exact millimetres."""
    steps = rounding(round(value_mm / MM_PER_IN * 10**places, 6))
    return round(steps / 10**places * MM_PER_IN, 6)


EDGE_BREAK_MAX_MM = edge_break_chamfer_mm(unit=UNIT)

# 2026-09-02 user re-read, kept by the 2026-12-02 ruling: 2.28 from the arm
# face to the butt, the ring and the oak together.
HANDLE_LENGTH = 57.912  # 2.28 basic: ring arm face to oak butt
HANDLE_MAX_DIA = 21.082  # .83 at the swell
# The title block's .XX band governs every grip size (MHA-DT-08 machinist
# review of 2026-10-18: a tighter contour allowance had no mate to justify it).
_GENERAL_2PL = printed_band_mm(2, unit=UNIT)
_GENERAL_3PL = printed_band_mm(3, unit=UNIT)
# The pivot hole: the owned 3/16 jobber drill through from the butt, one
# pecked pass (owner ruling 2026-12-02, Q41 a), a plain drilled hole at
# DRILLED HOLES (+.004/0, .1875-.1915) that runs on the MHA-DT-32 shoulder.
# The band below is that drilled range, an analysis band for the walls and
# the shoulder's clearance, not a printed one: the sheet prints the drill.
PIVOT_BORE_DRILL = "3/16"
PIVOT_BORE_DIA = 4.7625  # .1875
PIVOT_BORE_BAND = (drilled_oversize_mm(unit=UNIT), 0.0)  # +.004/0
PIVOT_BORE_FIT_MAX = PIVOT_BORE_DIA + PIVOT_BORE_BAND[0]  # .1915

# The nose: the oak's crank-end face, bearing on the MHA-DT-34 ring (owner
# ruling 2026-12-02: "the nose at Ø.50").  The ring is 1/2 rod as supplied,
# so its OD may stand a few thousandths off the nose: appearance only.
NOSE_X = RING_LENGTH
NOSE_DIA = 12.7  # .50
NOSE_R = NOSE_DIA / 2.0
# Nose face to counterbore floor, 1.830 at .XXX: with MHA-DT-34's .280 and
# MHA-DT-32's 2.135 it sets the end play, so it prints the .XXX row
# (2.135 - .280 - 1.830 = .025 +/-.015).
NOSE_TO_FLOOR = 46.482  # 1.830
NOSE_TO_FLOOR_PLACES = 3
# The counterbore the MHA-DT-32 head sits in (Ø.45 x .17, the ruling's), at
# the title block's .XX row; its floor is the head's outward seat.
COUNTERBORE_DIA = 11.43  # .45
COUNTERBORE_R = COUNTERBORE_DIA / 2.0
COUNTERBORE_DIA_MAX = COUNTERBORE_DIA + _GENERAL_2PL
COUNTERBORE_DIA_MIN = COUNTERBORE_DIA - _GENERAL_2PL
COUNTERBORE_DEPTH = 4.318  # .17
COUNTERBORE_FLOOR_X = NOSE_X + NOSE_TO_FLOOR
OAK_END_X = round(COUNTERBORE_FLOOR_X + COUNTERBORE_DEPTH, 6)
# drawing-guidelines.md rule 16 (design for the cutter: say the largest
# acceptable inside radius): the counterbore's floor corner is modelled AT
# this limit and prints the single limit "R.012 MAX" (swTolMAX prints the
# nominal, so nominal = limit; the band runs from sharp up to it).  The title
# block's R.040 could stand the MHA-DT-32 head off its floor and close the
# end play; the head's .020 X 45 break clears this one
# (dt_crank_handle_head_seat_spec, necessity N-01).
INSIDE_CORNER_R_MAX = 0.3048  # .012
INSIDE_CORNER_R_BAND = (0.0, -INSIDE_CORNER_R_MAX)  # (upper, lower)
INSIDE_CORNER_R_TOL_TYPE = 6  # swTolType_e.swTolMAX: prints "R.012 MAX"

# Grip stations (x from the arm face; the sheet prints them from the nose
# face) and radii, fitted to eight-views-4.
WAIST_X = 11.938  # .47; .19 from the nose
WAIST_R = 9.398 / 2.0  # Ø.37
INFLECTION_X = 20.066  # .79; .51 from the nose
PEAK_X = 41.91  # 1.65; 1.37 from the nose
PEAK_R = HANDLE_MAX_DIA / 2.0

# Unprinted design margin: the walls budget .004 of wander between the
# drilled hole and the turned outside.  The hole is drilled with the work
# turning, so the drill runs on the spindle axis it is fed along; no run-out
# prints (MHA-DT-08 machinist review of 2026-10-18: a TIR on a hand-cranked
# wooden grip is over-specification).
BORE_ECCENTRICITY = 0.1016  # .004
# Owner ruling B on #1375: the flat oak butt keeps the rule-17 wall target
# plus a radial design margin round the counterbore.  Derive its crest from
# the counterbore's .XX upper limit, the .XX diameter band, the outside and
# counterbore each off the hole by the eccentricity in opposite directions,
# and the title-block break on the counterbore's mouth (Owner ruling
# 2026-11-08 (Pedro), #2144 item 7.1: the crest is tangent to the end round,
# so only the mouth is an edge), up to the next printed hundredth.
BUTT_WALL_RULING_MARGIN_MM = 0.0508  # .002
BUTT_WALL_DESIGN_MIN_MM = round(WALL_TARGET_MM + BUTT_WALL_RULING_MARGIN_MM, 6)
CREST_DIA = _to_grid(
    COUNTERBORE_DIA_MAX
    + _GENERAL_2PL
    + 2.0 * (2.0 * BORE_ECCENTRICITY + BUTT_WALL_DESIGN_MIN_MM + EDGE_BREAK_MAX_MM),
    2,
    math.ceil,
)
END_ROUND_R = 1.524  # .06
END_ROUND_CY = CREST_DIA / 2.0

# Flare: concave, centre above the waist, through the nose point.
FLARE_R = ((WAIST_X - NOSE_X) ** 2 + (NOSE_R - WAIST_R) ** 2) / (
    2.0 * (NOSE_R - WAIST_R)
)
FLARE_CENTER = (WAIST_X, WAIST_R + FLARE_R)
# S-curve: two arcs, horizontal at the waist and at the swell, tangent at the
# inflection, so their centres are |S| apart with S = R_concave + R_convex.
_S_DX, _S_DH = PEAK_X - WAIST_X, PEAK_R - WAIST_R
_S = (_S_DX**2 + _S_DH**2) / (2.0 * _S_DH)
S_CONCAVE_R = _S * (INFLECTION_X - WAIST_X) / _S_DX
S_CONVEX_R = _S - S_CONCAVE_R
S_CONCAVE_CENTER = (WAIST_X, WAIST_R + S_CONCAVE_R)
S_CONVEX_CENTER = (PEAK_X, PEAK_R - S_CONVEX_R)
INFLECTION = (
    S_CONCAVE_CENTER[0] + S_CONCAVE_R / _S * (S_CONVEX_CENTER[0] - S_CONCAVE_CENTER[0]),
    S_CONCAVE_CENTER[1] + S_CONCAVE_R / _S * (S_CONVEX_CENTER[1] - S_CONCAVE_CENTER[1]),
)
# End round: crest (rightmost point) on the butt face at END_ROUND_CY, so its
# centre sits END_ROUND_R inside that face.
END_ROUND_CX = OAK_END_X - END_ROUND_R
END_ROUND_CENTER = (END_ROUND_CX, END_ROUND_CY)
# Dome: convex, centre below the swell (horizontal tangent there), internally
# tangent to the end round:
# (Cx - Xp)^2 + (Cy - Yp + Rd)^2 = (Rd - R)^2, solved for Rd in closed form.
_D_DX = END_ROUND_CX - PEAK_X
_D_DY = END_ROUND_CY - PEAK_R
DOME_R = (END_ROUND_R**2 - _D_DX**2 - _D_DY**2) / (2.0 * (_D_DY + END_ROUND_R))
DOME_CENTER = (PEAK_X, PEAK_R - DOME_R)
_d = math.hypot(END_ROUND_CX - DOME_CENTER[0], END_ROUND_CY - DOME_CENTER[1])
DOME_END = (
    DOME_CENTER[0] + DOME_R * (END_ROUND_CX - DOME_CENTER[0]) / _d,
    DOME_CENTER[1] + DOME_R * (END_ROUND_CY - DOME_CENTER[1]) / _d,
)


def profile_radius(x: float) -> float:
    """The grip's nominal radius at station ``x`` (nose to butt)."""

    def upper(center: tuple[float, float], r: float) -> float:
        # Clamped: the end round's crest sits exactly on the butt station.
        return center[1] + math.sqrt(max(0.0, r * r - (x - center[0]) ** 2))

    def lower(center: tuple[float, float], r: float) -> float:
        return center[1] - math.sqrt(r * r - (x - center[0]) ** 2)

    if x <= WAIST_X:
        return lower(FLARE_CENTER, FLARE_R)
    if x <= INFLECTION[0]:
        return lower(S_CONCAVE_CENTER, S_CONCAVE_R)
    if x <= PEAK_X:
        return upper(S_CONVEX_CENTER, S_CONVEX_R)
    if x <= DOME_END[0]:
        return upper(DOME_CENTER, DOME_R)
    return upper(END_ROUND_CENTER, END_ROUND_R)


# The oak, nose to butt: the blank's cut-off length, a reference on the sheet
# (the nose-to-floor length and the counterbore depth print).
OVERALL_LENGTH = round(OAK_END_X - NOSE_X, 6)

# The oak round the largest counterbore at the butt, its thinnest place: the
# crest turned its .XX band small, off the hole by the eccentricity one way
# and the counterbore the other, less the break on the counterbore's mouth.
BUTT_WALL_MIN = round(
    (CREST_DIA - _GENERAL_2PL) / 2.0
    - 2.0 * BORE_ECCENTRICITY
    - COUNTERBORE_DIA_MAX / 2.0
    - EDGE_BREAK_MAX_MM,
    6,
)
# Oak at the waist over the largest hole, the waist turned its .XX band small
# (the ruling's "waist wall .080 min").
WAIST_WALL_MIN = round(
    ((2.0 * WAIST_R - _GENERAL_2PL) - PIVOT_BORE_FIT_MAX) / 2.0 - BORE_ECCENTRICITY,
    6,
)
# Oak at the nose face, the nose turned its .XX band small, where the hole's
# mouth and the OD's edge each take the title block's break.
NOSE_WALL_MIN = round(
    ((NOSE_DIA - _GENERAL_2PL) - PIVOT_BORE_FIT_MAX) / 2.0
    - BORE_ECCENTRICITY
    - 2.0 * EDGE_BREAK_MAX_MM,
    6,
)
# Q41 a: the hole is drilled from the counterbore floor through the nose and
# on past the part-off, so the drill's flutes must reach the nose with the
# whole oak to clear: the hole's own depth over its diameter.
PIVOT_HOLE_DEPTH_OVER_DIA = NOSE_TO_FLOOR / PIVOT_BORE_DIA

for _ok, _what in (
    (
        abs(OAK_END_X - HANDLE_LENGTH) < 1e-6,
        "the ring, the nose-to-floor length and the counterbore do not make the "
        "2.28 envelope",
    ),
    (WAIST_WALL_MIN >= WALL_TARGET_MM, "the waist leaves under .080 over the hole"),
    (NOSE_WALL_MIN >= WALL_TARGET_MM, "the nose leaves under .080 over the hole"),
    (
        BUTT_WALL_MIN >= BUTT_WALL_DESIGN_MIN_MM >= WALL_TARGET_MM,
        "the butt leaves under the .080 target and its margin of oak round the "
        "counterbore (owner ruling B on #1375)",
    ),
    (WAIST_R < NOSE_R and WAIST_R < PEAK_R, "the waist is not the neck's minimum"),
    (
        DOME_CENTER[0] < END_ROUND_CX < OAK_END_X and 0.0 < END_ROUND_R < DOME_R,
        "the end round does not sit inside the dome",
    ),
    (
        DOME_END[0] > PEAK_X and DOME_END[1] > END_ROUND_CY,
        "the dome does not run from the swell down to the end round",
    ),
    (
        COUNTERBORE_R - INSIDE_CORNER_R_MAX > PIVOT_BORE_FIT_MAX / 2.0,
        "the counterbore's floor corner reaches the hole",
    ),
    (WALL_FLOOR_MM < WALL_TARGET_MM, "the rule-17 floor is above its target"),
):
    if not _ok:
        raise AssertionError(f"MHA-DT-08: {_what}")

# Marked dimensions, all on the one revolve profile: the drilled hole, the
# nose, the stations from the nose face, the grip diameters and the end
# round, the nose-to-floor length, the counterbore, its floor corner's single
# limit, and the tangency-fixed radii, the S-curve's tangent-point diameter
# and the oak overall as references.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "HandleProfile": {
        "PivotBoreDia",
        "NoseDia",
        "WaistStation",
        "WaistDia",
        "InflectionStation",
        "InflectionDia",
        "PeakStation",
        "PeakDia",
        "CrestDia",
        "EndRoundR",
        "NoseToFloor",
        "OverallLength",
        "CounterboreDepth",
        "CounterboreDia",
        "FlareR",
        "SConcaveR",
        "SConvexR",
        "DomeR",
        "CounterboreFloorRadius",
    },
}
# Decimal places are the tolerance (drawing-guidelines.md rule 3 (decimal
# places carry the tolerance)): the drilled hole prints the 3/16 drill's own
# decimal, the nose-to-floor length the .XXX row for the end play it sets,
# the floor corner its R.012 MAX at three; every other size at two, the .XX
# band the walls are judged at.
_PRECISION_EXCEPTIONS = {
    "PivotBoreDia": 4,
    "NoseToFloor": NOSE_TO_FLOOR_PLACES,
    "CounterboreFloorRadius": 3,
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "HandleProfile": {
        name: _PRECISION_EXCEPTIONS.get(name, 2)
        for name in DRAWING_DIMENSIONS["HandleProfile"]
    },
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked MHA-DT-08 dimension needs authored places")
# The oak overall is the sum of the nose-to-floor length and the counterbore
# depth, both printed: a reference for the blank's cut-off.
REFERENCE_DIMENSIONS = frozenset({"OverallLength"})
# Driven by the tangencies: references.
REFERENCE_RADII = frozenset({"FlareR", "SConcaveR", "SConvexR", "DomeR"})
# The tangent point the inflection station ends on, where the S-curve's
# concave arc meets its convex one: its diameter, fixed by the tangencies,
# prints as a reference so the turner reads the template point there
# (MHA-DT-08 machinist review of 69eda6e4c).  The convex arc meets the dome
# at the swell, on the peak station, whose diameter already prints.
TANGENT_POINT_DIAMETERS = frozenset({"InflectionDia"})

RING_NUMBER = "MHA-DT-34"
SCREW_NUMBER = "MHA-DT-32"
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:1"

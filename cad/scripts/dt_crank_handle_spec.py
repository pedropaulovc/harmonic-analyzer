r"""Pure-data dimensional contract shared by the crank handle and its
manufacturing drawing.

PURE DATA, no SolidWorks/COM imports.  A turned, ebonized oak grip that spins
on the MHA-DT-32 shoulder.  Owner rulings 2026-12-20 (#4694): the grip takes
the P4 outline the owner adjusted in the Bezier editor, drilled 3/16 straight
through; then "make the end blunter, ring should be actually a cup glued to
handle and screw goes through it" (his section sketch): the last curve is
re-fitted to a Ø.440 end, and a counterbore in the end takes the steel cup
MHA-DT-40, glued with its rim flush with the end face.  MHA-DT-32 passes
through the cup's floor, its head inside the cup.  A loose brass ring
MHA-DT-34 sits between the nose and the crank arm as the thrust washer.
Nothing is cut to a measured stack: the end play comes from printed lengths
(MHA-DT-32's ``END_PLAY_RANGE``).

The outline is five cubic Beziers in inches, x from the nose face (the face
against the ring), y the radius (``OUTLINE_IN``: the owner's
``dt08-p4-adjusted.json``, its last curve re-fitted to the blunter end).  It
is the single source: the builder fits its spline through stations on these
curves, the drawing's station table and the traveler's turning stations read
them.

The sheet prints what the turner sets out and calipers: the nose, end and
station diameters at three places within +/-.010 (the owner's kit, M20-P4
sheet 3: "Finished outside diameters +/-.010 in", the title block's .XX row
written to the outline's thousandths), the overall length at the .XXX row
that sets the end play, the 3/16 drill through and the cup's counterbore.

Frame: the handle axis is local +X and x=0 is the MHA-DT-34 ring's
arm-bearing face, the plane the drive train seats on the arm, with the oak
pushed against the ring.  The oak runs from its nose at the ring's length to
its end face OVERALL_LENGTH further on.
"""

from __future__ import annotations

import math

from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    inside_corner_radius_mm,
    printed_band_mm,
)
from _title_block_units import render_number
from dt_crank_handle_cup_spec import (
    LENGTH as CUP_LENGTH,
    LENGTH_TOL as CUP_LENGTH_TOL,
    OUTER_DIA_MAX as CUP_OUTER_DIA_MAX,
    OUTER_DIA_MIN as CUP_OUTER_DIA_MIN,
)
from dt_crank_handle_ferrule_spec import LENGTH as RING_LENGTH

UNIT = "in"
MM_PER_IN = 25.4


def inch_text(value_mm: float, places: int) -> str:
    """``value_mm`` as this sheet prints it: ``.395``, ``1.900``."""
    return render_number(round(value_mm / MM_PER_IN, places), "in", places)


EDGE_BREAK_MAX_MM = edge_break_chamfer_mm(unit=UNIT)
_GENERAL_2PL = printed_band_mm(2, unit=UNIT)

# Owner ruling 2026-12-20 (#4694): the owner-adjusted P4 outline, five cubic
# Beziers with tangent-continuous joins, inches, x from the nose face, y the
# radius.  The nose is Ø.500 at x=0 (the ring's diameter).  The owner's
# follow-up ruling ("make the end blunter", the cup) re-fits only the last
# curve: its start point and start handle (the tangent there) stay, its end
# moves from Ø.385 to Ø.440 at x=1.900 and its end handle by the same .0275,
# so the end tangent keeps the owner's -47.7 degrees.  Ø.440 is the smallest
# end that holds the cup, its glue clearance and the oak round it at the book
# photographs' proportions (cup : end about .93-.95): MHA-DT-40's OD over END_DIA.
OUTLINE_IN: tuple[tuple[tuple[float, float], ...], ...] = (
    ((0.0, 0.25), (0.080568, 0.191991), (0.191883, 0.18432), (0.287816, 0.186845)),
    ((0.287816, 0.186845), (0.431234, 0.190619), (0.650136, 0.264216), (0.787893, 0.318941)),
    ((0.787893, 0.318941), (1.052441, 0.424035), (1.179801, 0.428392), (1.304955, 0.428392)),
    ((1.304955, 0.428392), (1.448107, 0.428392), (1.618604, 0.380602), (1.737097, 0.309506)),
    ((1.737097, 0.309506), (1.774839, 0.286861), (1.886, 0.2354), (1.9, 0.22)),
)

# The nose: the oak's crank-end face, bearing on the MHA-DT-34 ring.
NOSE_X = RING_LENGTH
# The outline in model millimetres.
SEGMENTS: tuple[tuple[tuple[float, float], ...], ...] = tuple(
    tuple((NOSE_X + x * MM_PER_IN, y * MM_PER_IN) for x, y in segment)
    for segment in OUTLINE_IN
)

# Nose face to end face, 1.900 at .XXX: with MHA-DT-34's .280, MHA-DT-40's
# depth and MHA-DT-32's shoulder it sets the end play (MHA-DT-32's
# END_PLAY_RANGE), so it prints the .XXX row.
OVERALL_LENGTH = 48.26  # 1.900
OVERALL_LENGTH_PLACES = 3
OAK_END_X = round(NOSE_X + OVERALL_LENGTH, 6)
# Arm face to the oak's end face, pushed against the ring.
HANDLE_LENGTH = OAK_END_X
NOSE_DIA = 2.0 * SEGMENTS[0][0][1]  # .500
NOSE_R = NOSE_DIA / 2.0
END_DIA = 2.0 * SEGMENTS[-1][-1][1]  # .440
END_R = END_DIA / 2.0
# The swell: the third curve ends on its horizontal tangent.
PEAK_X = SEGMENTS[2][3][0]
PEAK_R = SEGMENTS[2][3][1]
HANDLE_MAX_DIA = 2.0 * PEAK_R  # .857

# Every finished outside diameter: three places, +/-.010 (the owner's kit,
# M20-P4 sheet 3 note 1), the width of the title block's .XX row, so the
# outline's thousandths stay what the turner reads.  (upper, lower).
OD_PLACES = 3
OD_TOL = _GENERAL_2PL
OD_BAND = (OD_TOL, -OD_TOL)

# The pivot hole: the owned 3/16 jobber drill through, one pecked pass, a
# plain drilled hole at DRILLED HOLES (+.004/0, .1875-.1915) that runs on the
# MHA-DT-32 shoulder.  The band below is that drilled range, an analysis band
# for the walls and the shoulder's clearance, not a printed one.
PIVOT_BORE_DRILL = "3/16"
PIVOT_BORE_DIA = 4.7625  # .1875
PIVOT_BORE_BAND = (drilled_oversize_mm(unit=UNIT), 0.0)  # +.004/0
PIVOT_BORE_FIT_MAX = PIVOT_BORE_DIA + PIVOT_BORE_BAND[0]  # .1915

# Unprinted design margin: the walls budget .004 of wander between the
# drilled hole and the turned outside (the kit's ".004 radial offset").
BORE_ECCENTRICITY = 0.1016  # .004

# The cup's counterbore in the end (owner ruling 2026-12-20, #4694): Ø.420 at
# the .XXX row over MHA-DT-40's Ø.410 +/-.005, a .000-.020 glue clearance.
# The cup is glued with its rim flush with the end face, not bottomed, so the
# floor sits deep enough that the title block's R.040 MAX floor corner never
# meets the cup's bottom edge: nose to floor 1.59 at the .XX row, the depth
# .310 +/-.015 against the cup's .250 at its longest (COUNTERBORE checks).
COUNTERBORE_DIA = 10.668  # .420
COUNTERBORE_R = COUNTERBORE_DIA / 2.0
COUNTERBORE_PLACES = 3
COUNTERBORE_TOL = printed_band_mm(COUNTERBORE_PLACES, unit=UNIT)
COUNTERBORE_DIA_MIN = COUNTERBORE_DIA - COUNTERBORE_TOL
COUNTERBORE_DIA_MAX = COUNTERBORE_DIA + COUNTERBORE_TOL
NOSE_TO_FLOOR = 40.386  # 1.59
NOSE_TO_FLOOR_PLACES = 2
NOSE_TO_FLOOR_TOL = printed_band_mm(NOSE_TO_FLOOR_PLACES, unit=UNIT)
COUNTERBORE_FLOOR_X = round(NOSE_X + NOSE_TO_FLOOR, 6)
COUNTERBORE_DEPTH = round(OVERALL_LENGTH - NOSE_TO_FLOOR, 6)  # .310
COUNTERBORE_DEPTH_MIN = round(
    COUNTERBORE_DEPTH - NOSE_TO_FLOOR_TOL - printed_band_mm(OVERALL_LENGTH_PLACES, unit=UNIT),
    6,
)
INSIDE_CORNER_R_MAX = inside_corner_radius_mm(unit=UNIT)  # the title block's R.040


def _bezier(segment: tuple[tuple[float, float], ...], t: float) -> tuple[float, float]:
    u = 1.0 - t
    a, b, c, d = u**3, 3.0 * u * u * t, 3.0 * u * t * t, t**3
    return (
        a * segment[0][0] + b * segment[1][0] + c * segment[2][0] + d * segment[3][0],
        a * segment[0][1] + b * segment[1][1] + c * segment[2][1] + d * segment[3][1],
    )


def outline_point(segment_index: int, t: float) -> tuple[float, float]:
    """Model point (x, radius) at parameter ``t`` of curve ``segment_index``."""
    return _bezier(SEGMENTS[segment_index], t)


def _segment_parameter(x: float) -> tuple[int, float]:
    """The curve and parameter at station ``x``: each curve's x rises
    monotonically with t (its handles progress in x), so bisection inverts it."""
    for index, segment in enumerate(SEGMENTS):
        if segment[0][0] - 1e-9 <= x <= segment[3][0] + 1e-9:
            low, high = 0.0, 1.0
            for _ in range(60):
                mid = (low + high) / 2.0
                if _bezier(segment, mid)[0] < x:
                    low = mid
                else:
                    high = mid
            return index, (low + high) / 2.0
    raise ValueError(f"station {x} mm lies off the grip")


def profile_radius(x: float) -> float:
    """The grip's nominal radius at station ``x`` (model mm, nose to end)."""
    index, t = _segment_parameter(x)
    return _bezier(SEGMENTS[index], t)[1]


def profile_slope(x: float) -> float:
    """dr/dx of the nominal outline at station ``x``."""
    index, t = _segment_parameter(x)
    p0, p1, p2, p3 = SEGMENTS[index]
    u = 1.0 - t
    dx = 3 * (u * u * (p1[0] - p0[0]) + 2 * u * t * (p2[0] - p1[0]) + t * t * (p3[0] - p2[0]))
    dy = 3 * (u * u * (p1[1] - p0[1]) + 2 * u * t * (p2[1] - p1[1]) + t * t * (p3[1] - p2[1]))
    return dy / dx


# The builder's spline fit points: each curve sampled at equal parameter
# steps no longer than about .010 along x, every join included once.
def _fit_points() -> tuple[tuple[float, float], ...]:
    points: list[tuple[float, float]] = []
    for index, segment in enumerate(SEGMENTS):
        span = segment[3][0] - segment[0][0]
        steps = max(4, math.ceil(span / (0.010 * MM_PER_IN)))
        start = 0 if index == 0 else 1
        points += [_bezier(segment, k / steps) for k in range(start, steps + 1)]
    return tuple(points)


FIT_POINTS = _fit_points()
# The builder reads the native spline back against the outline at these
# samples: no point of the outline may stand further than this from it.
SPLINE_FIT_TOLERANCE_MM = 0.0127  # .0005
READBACK_SAMPLES = tuple(
    outline_point(index, k / 40.0) for index in range(len(SEGMENTS)) for k in range(41)
)

# The table of stations the sheet prints (x from the nose face): every .10,
# with the waist's station added; the waist and the swell named.
WAIST_STATION = round(0.26 * MM_PER_IN, 6)
SWELL_STATION = round(1.30 * MM_PER_IN, 6)
TABLE_STATIONS: tuple[float, ...] = tuple(
    sorted({round(k * 0.10 * MM_PER_IN, 6) for k in range(1, 19)} | {WAIST_STATION})
)
STATION_NAMES = {WAIST_STATION: "WAIST", SWELL_STATION: "SWELL"}
WAIST_X = NOSE_X + WAIST_STATION
WAIST_R = profile_radius(WAIST_X)


def station_dia(station: float) -> float:
    """The nominal diameter at ``station`` mm from the nose face."""
    return 2.0 * profile_radius(NOSE_X + station)


TABLE_TITLE = "TURNING STATIONS"
# The zero names its face by the diameter the sheet prints there (DT-08
# machinist review: "nose face" is the shop's word, not the sheet's).
TABLE_HEADER = (f"FROM Ø{inch_text(NOSE_DIA, 3)} END", f"Ø ±{inch_text(OD_TOL, 3)}")
TABLE_ROWS: tuple[tuple[str, str], ...] = tuple(
    (
        " ".join(
            filter(None, (inch_text(station, 2), STATION_NAMES.get(station, "")))
        ),
        inch_text(station_dia(station), OD_PLACES),
    )
    for station in TABLE_STATIONS
)

# The outline's thinnest diameter, found on a fine grid of the curves.
PROFILE_MIN_DIA = min(
    2.0 * outline_point(index, k / 2000.0)[1]
    for index in range(len(SEGMENTS))
    for k in range(2001)
)

# Oak at the waist over the largest hole, the outline at its thinnest turned
# its band small, off the hole by the eccentricity.
WAIST_WALL_MIN = round(
    ((PROFILE_MIN_DIA - OD_TOL) - PIVOT_BORE_FIT_MAX) / 2.0 - BORE_ECCENTRICITY, 6
)
# The oak round the cup at the end face: the end at its smallest over the
# largest counterbore, off it by END_ECCENTRICITY.  The owner's sketch draws
# no oak lip there (the outline ends at the cup's outer corner, the
# photographs' cup : end .95), so the oak is thinnest there and thickens
# inward along the end's -47.7 degree slope; the glued cup backs it.  Below
# the .060 floor: an exception (cad/config/exceptions/dt-crank-handle.yaml,
# #2144); the sheet states it ([dwg.dfm.shortfalls]).  The end prints the
# title block's .XXX band, not the outline's +/-.010: the lip is what it
# holds.  The ring's edges print SHARP, NO BURR (dt_crank_handle_notes), so
# no edge break comes off it.
END_TOL = printed_band_mm(OD_PLACES, unit=UNIT)  # +/-.005
# The end is turned on the dead centre and the counterbore bored after it
# with the tailstock back, both on the spindle's axis in one chucking: the
# two axes differ by the dead centre's offset from the spindle's axis (the
# tailstock set on its witness line), charged as the cup's one-chucking
# wander is (dt_crank_handle_cup_spec).  The drilled hole's wander off the
# outside (BORE_ECCENTRICITY) does not enter: the counterbore is bored, not
# led by the hole.
END_ECCENTRICITY = 0.0508  # .002
END_LIP_NOMINAL = round((END_DIA - COUNTERBORE_DIA) / 2.0, 6)  # .010
END_LIP_MIN = round(
    ((END_DIA - END_TOL) - COUNTERBORE_DIA_MAX) / 2.0 - END_ECCENTRICITY, 6
)  # .003
# The diametral glue clearance round MHA-DT-40, from both printed bands
# (owner ruling 2026-12-20, #4694: Ø.420 over the cup's Ø.410 +/-.005).
# "+ 0.0" prints the line-to-line end as .000, not -0.000.
GLUE_CLEARANCE = (
    round(COUNTERBORE_DIA_MIN - CUP_OUTER_DIA_MAX, 6) + 0.0,
    round(COUNTERBORE_DIA_MAX - CUP_OUTER_DIA_MIN, 6) + 0.0,
)


def counterbore_wall_min(x: float) -> float:
    """Oak over the largest counterbore at ``x`` (model mm), turned small and
    off the counterbore by END_ECCENTRICITY."""
    return profile_radius(x) - OD_TOL / 2.0 - COUNTERBORE_DIA_MAX / 2.0 - END_ECCENTRICITY


# Depth in from the end face where the oak round the counterbore reaches the
# .060 floor (bisection on the monotone end slope).
def _lip_floor_depth() -> float:
    lo, hi = COUNTERBORE_FLOOR_X, OAK_END_X
    for _ in range(60):
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if counterbore_wall_min(mid) >= WALL_FLOOR_MM else (lo, mid)
    return round(OAK_END_X - lo, 6)


END_LIP_FLOOR_DEPTH = _lip_floor_depth()
# Oak at the nose face, where the hole's mouth and the outside's edge each
# take the title block's break.
NOSE_WALL_MIN = round(
    ((NOSE_DIA - OD_TOL) - PIVOT_BORE_FIT_MAX) / 2.0
    - BORE_ECCENTRICITY
    - 2.0 * EDGE_BREAK_MAX_MM,
    6,
)
# The hole is drilled from one end through the whole oak, so the drill's
# flutes must reach the far end: the hole's depth over its diameter.
PIVOT_HOLE_DEPTH_OVER_DIA = OVERALL_LENGTH / PIVOT_BORE_DIA


def _joins_tangent() -> bool:
    for a, b in zip(OUTLINE_IN, OUTLINE_IN[1:]):
        if a[3] != b[0]:
            return False
        incoming = (a[3][0] - a[2][0], a[3][1] - a[2][1])
        outgoing = (b[1][0] - b[0][0], b[1][1] - b[0][1])
        if abs(incoming[0] * outgoing[1] - incoming[1] * outgoing[0]) > 1e-4 * math.hypot(
            *incoming
        ) * math.hypot(*outgoing):
            return False
    return True


for _ok, _what in (
    (
        abs(OUTLINE_IN[-1][-1][0] * MM_PER_IN - OVERALL_LENGTH) < 1e-6,
        "the outline does not end at the printed 1.900 length",
    ),
    (
        all(s[k][0] < s[k + 1][0] for s in OUTLINE_IN for k in range(3)),
        "an outline handle does not progress along the axis",
    ),
    (_joins_tangent(), "the outline's curves do not meet tangent"),
    (
        abs(2.0 * WAIST_R - PROFILE_MIN_DIA) < 0.001,
        "the waist station is not the outline's thinnest place",
    ),
    (WAIST_WALL_MIN >= WALL_TARGET_MM, "the waist leaves under .080 over the hole"),
    (END_LIP_MIN >= -1e-9, "the end turned small leaves the cup's rim outside the oak"),
    (
        counterbore_wall_min(COUNTERBORE_FLOOR_X) >= WALL_TARGET_MM,
        "the oak round the counterbore's floor is under .080",
    ),
    (
        COUNTERBORE_DIA_MIN >= CUP_OUTER_DIA_MAX - 1e-9,
        "the largest MHA-DT-40 cup does not enter the smallest counterbore",
    ),
    (
        COUNTERBORE_DEPTH_MIN - (CUP_LENGTH + CUP_LENGTH_TOL) >= INSIDE_CORNER_R_MAX,
        "the counterbore's floor corner meets the flush cup's bottom edge",
    ),
    (GLUE_CLEARANCE[1] <= 0.02 * MM_PER_IN + 1e-9, "the cup's glue clearance is over .020"),
    (NOSE_WALL_MIN >= WALL_TARGET_MM, "the nose leaves under .080 over the hole"),
    (
        all(
            ((station_dia(s) - OD_TOL) - PIVOT_BORE_FIT_MAX) / 2.0 - BORE_ECCENTRICITY
            >= WALL_TARGET_MM
            for s in TABLE_STATIONS
        ),
        "a printed station leaves under .080 over the hole",
    ),
    (
        all(
            counterbore_wall_min(NOSE_X + s) >= WALL_TARGET_MM
            for s in TABLE_STATIONS
            if COUNTERBORE_FLOOR_X <= NOSE_X + s < OAK_END_X - END_LIP_FLOOR_DEPTH
        ),
        "a printed station over the counterbore leaves under .080, short of the end's exception band",
    ),
    (WALL_FLOOR_MM < WALL_TARGET_MM, "the rule-17 floor is above its target"),
):
    if not _ok:
        raise AssertionError(f"MHA-DT-08: {_what}")

# Marked dimensions, all on the one revolve profile: the drilled hole, the
# nose and end diameters, the overall length and the cup's counterbore.  The
# stations between print in the sheet's table, read from OUTLINE_IN.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "HandleProfile": {
        "PivotBoreDia",
        "NoseDia",
        "EndDia",
        "OverallLength",
        "CounterboreDia",
        "NoseToFloor",
    },
}
# Decimal places are the tolerance (drawing-guidelines.md rule 3): the
# drilled hole prints the 3/16 drill's own decimal; the overall length the
# .XXX row for the end play it sets; the nose three places with its own
# +/-.010 (OD_BAND), the end three places at the title block's .XXX
# (END_TOL: the oak ring round the cup).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "HandleProfile": {
        "PivotBoreDia": 4,
        "NoseDia": OD_PLACES,
        "EndDia": OD_PLACES,
        "OverallLength": OVERALL_LENGTH_PLACES,
        "CounterboreDia": COUNTERBORE_PLACES,
        "NoseToFloor": NOSE_TO_FLOOR_PLACES,
    },
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked MHA-DT-08 dimension needs authored places")
# The diameters that carry OD_BAND; the end prints the title block's band.
BANDED_DIAMETERS = frozenset({"NoseDia"})

RING_NUMBER = "MHA-DT-34"
SCREW_NUMBER = "MHA-DT-32"
CUP_NUMBER = "MHA-DT-40"
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:1"

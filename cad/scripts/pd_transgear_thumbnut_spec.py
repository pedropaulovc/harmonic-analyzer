r"""MHA-PD-13 transgear-thumbnut: the knurled brass nut on the knob shaft's stud.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure.  The nut runs on the 1/4-20 stud of the knob shaft (MHA-PD-08) and
seats on the drive collar's (MHA-PD-22) pilot, faced at assembly to stand
0.05-0.15 proud of the removable chain wheel's (MHA-PD-09, T24) front face, so
the wheel floats free under it (R9-70, N-A).

Owner ruling 2026-11-29 (#3902, operation video 2:07/2:21: the knob read
side-on at 23.7 px/mm and obliquely from the front), printed in decimal inch
(#290): a mushroom, .55 overall.  A straight-knurled cap Ø.81 x .22 with a
dished front face (a cone from Ø.59 at the rim to a flat Ø.35 floor .04
deep), then a concave neck, one arc, from Ø.55 under the cap in to a Ø.40
waist and out again to the Ø.55 seat face; 1/4-20 UNC-2B through (owner
ruling 2, was #8-32) with an entry countersink at each end.  The stud's side
of the engagement (tip station, tip chamfer, cut-to-fit) is MHA-PD-08's; this
module owns only the nut's side of it.

Part frame: axis local +Y through the origin (``Axis1``, Front Plane ∩ Right
Plane).  The seat face -- the neck's rear face, the one that bears on the
collar's pilot -- is the Top Plane, y = 0; the rim of the dished front face
is the ``RimFace`` plane, y = OVERALL_LENGTH; the dish's flat floor is the
``DishFloor`` plane, y = OVERALL_LENGTH - DISH_DEPTH.  The paper-drive
assembly maps local +Y to machine -Z (the nut's rim faces the machine
front), mates ``Axis1`` to the knob axis and the Top Plane to the pilot's
front face.  The knurl's crests lie on the Front Plane, so the axial section
through it cuts two crests.
"""

from __future__ import annotations

import math

import _config
from _hole_spec import THREAD_MAJOR_MM, HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import angular_band_deg, printed_deviations

# #290: the sheet prints decimal inch; every turned size below is the exact
# millimetre value of its printed .XX inch size.
UNIT = drawing_unit(
    "parts/pd-transgear-thumbnut", _config.parts("pd-transgear-thumbnut")
)
MM_PER_IN = 25.4

# --- Turned outline (owner ruling 2026-11-29, #3902) ---------------------------
HEAD_DIA = 20.574  # .81, knurl crests: the diameter over the knurl
# Straight knurl, 25 TPI with a 90° tooth: the inch wheel's pitch is stated
# in its own unit (machinist review round 2 found the metric "DIN 82-RAA 1.0"
# pitch unlabelled, and an inch sheet prints no mm).  64 teeth round the Ø.81
# (pitch 1.010 mm at the crest, 0.6 % off the wheel's 1.016) and a 0.5 mm
# deep tooth; the sketch's 128-point star puts crests on HEAD_DIA, roots on
# KNURL_ROOT_DIA.
KNURL_TEETH = 64
KNURL_ROOT_DIA = HEAD_DIA - 1.0  # 19.574, not printed
KNURL_TPI = 25
KNURL_DESIGNATION = f"{KNURL_TPI} TPI"  # the standard wheel's 90° tooth
KNURL_PITCH = MM_PER_IN / KNURL_TPI
KNURL_FLANK_ANGLE_DEG = 90.0
OVERALL_LENGTH = 13.97  # .55
# The cap's rear face prints from the faced seat face (drawing-guidelines.md
# rules 10 and 11), baseline with the overall length; the cap's own .22 is
# the remainder, so it does not print.
HEAD_REAR_Y = 8.382  # .33, the cap's rear face from the seat face
HEAD_LENGTH = OVERALL_LENGTH - HEAD_REAR_Y  # 5.588 (.22), not printed
# The concave neck: one circular arc from the seat face's edge (Ø.55) in to
# the waist (Ø.40) and out to the cap's rear face, where it ends at the seat's
# Ø again (the video's symmetric hourglass).  The seat Ø, the waist Ø and the
# arc's radius (the form tool's, 7/32) print and control it: the two
# diameters alone leave the arc's axial place open (machinist review of farm
# run 20261130T143443479Z: the radius printed only as a reference).  The
# waist's station, midway, and the neck's Ø under the cap follow and do not
# print.
SEAT_DIA = 13.97  # .55, the seat face that bears on the collar's pilot
WAIST_DIA = 10.16  # .40
NECK_TOP_DIA = SEAT_DIA  # under the cap, not printed
WAIST_Y = HEAD_REAR_Y / 2.0
_NECK_DEPTH = (SEAT_DIA - WAIST_DIA) / 2.0
NECK_RADIUS = (WAIST_Y**2 + _NECK_DEPTH**2) / (2.0 * _NECK_DEPTH)  # 5.563 (.219)
NECK_RADIUS_PLACES = 2
# The arc's centre stands NECK_RADIUS outside the waist, at the waist's
# station: (WAIST_DIA / 2 + NECK_RADIUS, WAIST_Y) in (radius, y).
NECK_CENTRE = (WAIST_DIA / 2.0 + NECK_RADIUS, WAIST_Y)
if not (_NECK_DEPTH < NECK_RADIUS and NECK_RADIUS > WAIST_Y):
    raise AssertionError("MHA-PD-13 neck arc does not reach the seat and the cap")
# Dished front face: a conical recess from the rim's Ø down to a flat floor,
# centred on the axis; the front countersink is cut in that floor.  The
# machinist review of 6de7230aa found the earlier spherical cap (chord 15,
# sagitta 1.2 to a point on the axis inside the tap drill) ended on the
# countersink at no definite Ø: the floor gives the recess a definite inner
# edge and its depth a real surface.  It still fits the shorter .22 cap (the
# owner's ruling: keep it if it fits; DISH_FLOOR_MARGINS and the floor's wall
# to the cap's rear face below).
DISH_DIA = 14.986  # .59, at the rim
DISH_FLOOR_DIA = 8.89  # .35, the floor's outer edge, where the cone ends
DISH_DEPTH = 1.016  # .04, rim to the floor


def knurl_tooth_angle_deg(crest_dia: float, root_dia: float, teeth: int) -> float:
    """Included angle of one modelled tooth space: the V from a root to the
    two crests either side of it."""
    half = math.pi / teeth
    root = (root_dia / 2.0 * math.cos(half), root_dia / 2.0 * math.sin(half))
    flanks = [
        (
            crest_dia / 2.0 * math.cos(angle) - root[0],
            crest_dia / 2.0 * math.sin(angle) - root[1],
        )
        for angle in (0.0, 2.0 * half)
    ]
    (ax, ay), (bx, by) = flanks
    return math.degrees(
        math.acos((ax * bx + ay * by) / (math.hypot(ax, ay) * math.hypot(bx, by)))
    )


# The modelled knurl is the designated one: its crest pitch within 1 % of
# the wheel's (the wheel tracks the circumference), its V within 2° of 90°,
# and an even tooth count so the section plane cuts a crest on both sides.
KNURL_CREST_PITCH = math.pi * HEAD_DIA / KNURL_TEETH  # 1.010
KNURL_TOOTH_ANGLE_DEG = knurl_tooth_angle_deg(HEAD_DIA, KNURL_ROOT_DIA, KNURL_TEETH)
if (
    abs(KNURL_CREST_PITCH - KNURL_PITCH) > 0.01 * KNURL_PITCH
    or abs(KNURL_TOOTH_ANGLE_DEG - KNURL_FLANK_ANGLE_DEG) > 2.0
    or KNURL_TEETH % 2
):
    raise AssertionError(
        f"MHA-PD-13 knurl {KNURL_TEETH}T Ø{HEAD_DIA}/Ø{KNURL_ROOT_DIA} (pitch "
        f"{KNURL_CREST_PITCH:.3f}, {KNURL_TOOTH_ANGLE_DEG:.1f}° V) is not "
        f"{KNURL_DESIGNATION}"
    )

# --- Stations along the axis (local y) ----------------------------------------
SEAT_FACE_Y = 0.0
if abs(OVERALL_LENGTH - HEAD_LENGTH - HEAD_REAR_Y) > 1e-9:
    raise AssertionError("MHA-PD-13 head rear face off the seat-face station")
RIM_Y = OVERALL_LENGTH
DISH_FLOOR_Y = OVERALL_LENGTH - DISH_DEPTH
# The dish profile's two corners (radius from the axis, local y): the depth
# runs between them, from the rim's edge down to the floor's.
DISH_RIM_CORNER = (DISH_DIA / 2.0, RIM_Y)
DISH_FLOOR_CORNER = (DISH_FLOOR_DIA / 2.0, DISH_FLOOR_Y)


# --- Thread (owner ruling 2026-11-29, ruling 2) --------------------------------
THREAD = "1/4-20"
TAP_SPEC = HoleSpec("tapped", THREAD)  # UNC-2B, through all
TAP_DRILL_DIA = blind_cut_dia_mm(TAP_SPEC)
THREAD_MAJOR = THREAD_MAJOR_MM[THREAD]
# Conservative 1/4-20 UNC-2B minor diameter: the published .196 lower limit,
# ASME B1.1 Class 2B table (Engineers Edge, read 2026-11-29:
# https://www.engineersedge.com/screw_threads_chart.htm).  Where the nut
# stands over the shaft's relief, its crests must clear it.
TAP_MINOR_2B_MIN = 0.196 * 25.4
# 90° entry countersink at each end, opened at least 0.2 mm a side past the
# thread major so the first thread starts full rather than on a feather
# edge.  The sheet prints it as a two-place MAX (a thread-entry chamfer
# needs no more places, drawing-guidelines.md rule 3): the size rounds UP
# to that place (Ø.27 on the 1/4-20), and the thread it removes never
# exceeds the losses below.
CSK_DIA_PLACES = 2
_CSK_SCALE = 10**CSK_DIA_PLACES
CSK_DIA = (
    math.ceil((THREAD_MAJOR + 2.0 * 0.2) / MM_PER_IN * _CSK_SCALE - 1e-9)
    / _CSK_SCALE
    * MM_PER_IN
)  # 6.858 (.27)
# A single limit, the modelled size IS the max: no native tolerance, and the
# part authors " MAX" as the value's suffix (pd_transgear_pin's seat root),
# since SolidWorks' native swTolMAX prints a lowercase "max." (machinist
# review round 6).
CSK_DIA_TOL_TYPE = 0  # swTolType_e.swTolNONE
CSK_DIA_SUFFIX = " MAX"
# The sheet prints the cone's 45° half-angle at the title block's angular
# row: no mate seats in these thread-entry cones, so no tighter band.
CSK_INCLUDED_ANGLE_DEG = 90.0
CSK_HALF_ANGLE_DEG = CSK_INCLUDED_ANGLE_DEG / 2.0
CSK_HALF_ANGLE_PLACES = 1
CSK_HALF_ANGLE_MIN = CSK_HALF_ANGLE_DEG - angular_band_deg()  # shared by both units
if CSK_DIA <= THREAD_MAJOR:
    raise AssertionError("MHA-PD-13 countersink ends inside the thread major")
CSK_QUALIFIER = "CSK, BOTH ENDS"
# Rear countersink: a 45° break on the tap-drill edge of the seat face, its
# cone y = CSK_DIA / 2 - r.  Front: the same break on the dish floor, its
# cone y = FRONT_CSK_APEX_Y + r.
REAR_CSK_BREAK = (CSK_DIA - TAP_DRILL_DIA) / 2.0
REAR_CSK_APEX_Y = CSK_DIA / 2.0
FRONT_CSK_APEX_Y = DISH_FLOOR_Y - CSK_DIA / 2.0
# First full thread from each end: where the cone meets the tap drill, not
# the major (R9-63).
REAR_FULL_THREAD_Y = REAR_CSK_APEX_Y - TAP_DRILL_DIA / 2.0
FRONT_FULL_THREAD_Y = FRONT_CSK_APEX_Y + TAP_DRILL_DIA / 2.0

# --- Places each printed dimension carries (drawing-guidelines.md rule 3 (decimal places carry the tolerance), contract §12) ----
# Every turned size at .XX: the diameters over the thread hold walls, the
# knurl's root wall, the dish's floor margins and the cap's rear-face wall
# read the others, and the stud is cut to fit the nut's rim at assembly, so
# the engagement stack takes the shortest .XX nut
# (pd_transgear_drive_collar_spec.thumbnut_engagement).
HEAD_DIA_PLACES = 2
HEAD_REAR_Y_PLACES = 2
OVERALL_LENGTH_PLACES = 2
SEAT_DIA_PLACES = 2
WAIST_DIA_PLACES = 2
DISH_DIA_PLACES = 2
DISH_FLOOR_DIA_PLACES = 2
DISH_DEPTH_PLACES = 2

# A tap cuts up to 0.05 over the basic major: half of it on a wall.
_TAP_OVERSIZE_R = 0.025


def _deviations(model: float, places: int) -> tuple[float, float]:
    return printed_deviations(model, places, unit=UNIT)


_HEAD_LO, _ = _deviations(HEAD_DIA, HEAD_DIA_PLACES)
_HEAD_REAR_LO, _HEAD_REAR_HI = _deviations(HEAD_REAR_Y, HEAD_REAR_Y_PLACES)
_WAIST_LO, _ = _deviations(WAIST_DIA, WAIST_DIA_PLACES)
_SEAT_LO, _ = _deviations(SEAT_DIA, SEAT_DIA_PLACES)
_DISH_LO, _ = _deviations(DISH_DIA, DISH_DIA_PLACES)
_DISH_FLOOR_LO, _DISH_FLOOR_HI = _deviations(DISH_FLOOR_DIA, DISH_FLOOR_DIA_PLACES)
_DISH_DEPTH_LO, _DISH_DEPTH_HI = _deviations(DISH_DEPTH, DISH_DEPTH_PLACES)
OVERALL_LENGTH_LO, OVERALL_LENGTH_HI = _deviations(
    OVERALL_LENGTH, OVERALL_LENGTH_PLACES
)
_THREAD_R_MAX = THREAD_MAJOR / 2.0 + _TAP_OVERSIZE_R

# --- Walls at the printed worst case (drawing-guidelines.md rule 17) -----------
# (nominal, worst).  The knurl root follows the head's band; the dish floor
# is solid round the thread (informational).
WALLS: dict[str, tuple[float, float]] = {
    "waist over the thread major": (
        (WAIST_DIA - THREAD_MAJOR) / 2.0,
        (WAIST_DIA + _WAIST_LO) / 2.0 - _THREAD_R_MAX,
    ),
    "seat over the thread major": (
        (SEAT_DIA - THREAD_MAJOR) / 2.0,
        (SEAT_DIA + _SEAT_LO) / 2.0 - _THREAD_R_MAX,
    ),
    "knurl root over the thread major": (
        (KNURL_ROOT_DIA - THREAD_MAJOR) / 2.0,
        (KNURL_ROOT_DIA + _HEAD_LO) / 2.0 - _THREAD_R_MAX,
    ),
    "dish floor to the head's rear face": (
        HEAD_LENGTH - DISH_DEPTH,
        (OVERALL_LENGTH + OVERALL_LENGTH_LO)
        - (HEAD_REAR_Y + _HEAD_REAR_HI)
        - (DISH_DEPTH + _DISH_DEPTH_HI),
    ),
}
# Owner ruling 2026-11-29 (#3902) 1/4-20 stud: the Ø.40 waist over the
# 1/4-20 tap leaves the waist's wall under the .080 target and over the .060
# floor; every other wall holds the target.  Rule 20: the sheet states it as
# a plain fact (WAIST_WALL_NOTE), floored to three places so it never claims
# more than is left.
WAIST_WALL = "waist over the thread major"
for _name, (_nominal, _worst) in WALLS.items():
    _floor = WALL_FLOOR_MM if _name == WAIST_WALL else WALL_TARGET_MM
    if _worst < _floor - 1e-9:
        raise AssertionError(
            f"MHA-PD-13 {_name} wall {_worst:.3f} at the printed worst case is "
            f"under the {_floor} floor"
        )
WAIST_WALL_WORST = WALLS[WAIST_WALL][1]  # 1.753 (.0690)
WAIST_WALL_STATED_MIN = math.floor(WAIST_WALL_WORST / MM_PER_IN * 1000.0 + 1e-9) / 1000.0
WAIST_WALL_NOTE = f"WALL AT WAIST {WAIST_WALL_STATED_MIN:.3f} MIN".replace("0.", ".", 1)

# The waist stays inside the neck at every printed corner: the arc's least
# radius is the waist, under the seat's and the cap's edge, and the neck
# keeps its length between the seat face and the cap's lowest rear face.
WAIST_UNDER_SEAT_WORST = ((SEAT_DIA + _SEAT_LO) - (WAIST_DIA - _WAIST_LO)) / 2.0
if WAIST_UNDER_SEAT_WORST <= 0.0 or HEAD_REAR_Y + _HEAD_REAR_LO <= 0.0:
    raise AssertionError("MHA-PD-13 neck has no waist at the printed worst case")


def neck_arc_corner(
    seat_dia: float, waist_dia: float, radius: float, head_rear_y: float
) -> tuple[float, float]:
    """The waist's station from the seat face and the neck's Ø under the cap
    that a seat Ø, waist Ø and radius fix (the cap's rear face at
    ``head_rear_y``); a NaN Ø when the arc misses the cap's face."""
    depth = (seat_dia - waist_dia) / 2.0
    station = math.sqrt(2.0 * radius * depth - depth * depth)
    rise = head_rear_y - station
    if abs(rise) > radius:
        return station, math.nan
    return station, waist_dia + 2.0 * (radius - math.sqrt(radius**2 - rise**2))


# The printed seat Ø, waist Ø and radius fix the arc; at every printed corner
# its waist stays between the seat face and the cap's rear face and the arc
# meets that face over the waist and under the knurl's root.
_SEAT_BAND = _deviations(SEAT_DIA, SEAT_DIA_PLACES)
_WAIST_BAND = _deviations(WAIST_DIA, WAIST_DIA_PLACES)
_RADIUS_BAND = _deviations(NECK_RADIUS, NECK_RADIUS_PLACES)
_HEAD_REAR_BAND = (_HEAD_REAR_LO, _HEAD_REAR_HI)
NECK_ARC_CORNERS = [
    (
        head_rear + HEAD_REAR_Y,
        *neck_arc_corner(seat + SEAT_DIA, waist + WAIST_DIA, radius + NECK_RADIUS, head_rear + HEAD_REAR_Y),
    )
    for seat in _SEAT_BAND
    for waist in _WAIST_BAND
    for radius in _RADIUS_BAND
    for head_rear in _HEAD_REAR_BAND
]
for _cap_face, _station, _top_dia in NECK_ARC_CORNERS:
    if not (0.0 < _station < _cap_face and WAIST_DIA + _WAIST_BAND[1] < _top_dia < KNURL_ROOT_DIA):
        raise AssertionError(
            f"MHA-PD-13 neck arc at a printed corner: waist at {_station:.3f} of "
            f"{_cap_face:.3f}, Ø{_top_dia:.3f} under the cap"
        )


def dish_floor_margins(
    dish_dia: float, floor_dia: float, depth: float, csk_dia: float
) -> dict[str, float]:
    """Worst-case margins (mm, each > 0 when it holds) that keep the dish
    ending on its own floor at every printed size: the floor's edge outside
    the front countersink's MAX, the cone running inward from the rim, and
    the floor below the rim."""
    floor_land = floor_dia + _DISH_FLOOR_LO - csk_dia
    cone_run = dish_dia + _DISH_LO - floor_dia - _DISH_FLOOR_HI
    return {
        "floor land outside the countersink": floor_land / 2.0,
        "cone from the rim to the floor": cone_run / 2.0,
        "floor below the rim": depth + _DISH_DEPTH_LO,
    }


# --- The dish ends on its floor ------------------------------------------------
# So the depth and the floor's Ø stay the recess's inner edge whatever size
# the countersink is cut, and the countersink sits on a flat face like the
# rear one.
DISH_FLOOR_MARGINS = dish_floor_margins(DISH_DIA, DISH_FLOOR_DIA, DISH_DEPTH, CSK_DIA)
for _name, _margin in DISH_FLOOR_MARGINS.items():
    if _margin <= 0.0:
        raise AssertionError(
            f"MHA-PD-13 dish: {_name} is {_margin:.3f} at the printed worst case"
        )

# --- The seat on the collar's pilot (R9-70) -------------------------------------
# The bearing annulus and the seat's cover over the pilot are MHA-PD-22's
# (``pd_transgear_drive_collar_spec``), which reads this module.

# --- The nut's side of the stud engagement (contract §7) ----------------------
# The stack subtracts the thread each countersink takes (at its printed MAX,
# from the seat face and from the rim, the front one on the dish floor at its
# deepest printed depth) and, after cut-to-fit, the nut's shortest printed
# length.  The stud's tip station and chamfer are MHA-PD-08's.
# Smallest accepted included angle makes the largest axial thread loss.
# Charge the printed angular row, not the nominal exactly-45-degree cone.
REAR_THREAD_LOSS = REAR_CSK_BREAK / math.tan(math.radians(CSK_HALF_ANGLE_MIN))
FRONT_THREAD_LOSS = DISH_DEPTH + _DISH_DEPTH_HI + REAR_THREAD_LOSS

# The Ø.81 dimension is the diameter over the knurl; the designation gives
# the pitch, and a standard inch straight-knurl wheel forms the 90° tooth,
# so no tooth count prints (R9-57).  One line above: SolidWorks keeps a
# two-line above callout in the document but prints none of it (run
# 20261001T154021634Z: "...\nDIA OVER KNURL" read back over Ø20.5 and was
# missing from the PDF).  It fits inside the Ø.81's extension lines, and
# "OVER KNURL" rides the value as its suffix: the one-line callout wider
# than the span ran the dimension line out under its text past the left
# extension line (machinist review round 3).
KNURL_CALLOUT = f"STRAIGHT KNURL {KNURL_DESIGNATION}"
KNURL_DIA_SUFFIX = " OVER KNURL"
# The neck's radius prints as a controlling size in the native R form, no
# affixes: with the seat and waist diameters it fixes the arc.

# No roughness symbol: the seat face clamps the wheel (a clamp face, not a
# running, sliding or locating surface; drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates)).

# Marked model dimensions and the places the model authors on them
# (drawing-simplicity-policy.md `How the repository implements the guidelines`).  The head profile carries the knurl
# diameter and, from the seat face, the cap's rear face and the overall
# length; the neck profile the seat and waist diameters and the neck arc's
# radius; the dish its rim and floor diameters and its depth from
# the rim's edge to the floor's.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "HeadProfile": {"HeadDia", "HeadRearY", "OverallLength"},
    "NeckProfile": {"SeatDia", "WaistDia", "NeckRadius"},
    "DishProfile": {"DishDia", "DishFloorDia", "DishDepth"},
    "CountersinkProfile": {"CountersinkDia", "CountersinkHalfAngle"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "HeadProfile": {
        "HeadDia": HEAD_DIA_PLACES,
        "HeadRearY": HEAD_REAR_Y_PLACES,
        "OverallLength": OVERALL_LENGTH_PLACES,
    },
    "NeckProfile": {
        "SeatDia": SEAT_DIA_PLACES,
        "WaistDia": WAIST_DIA_PLACES,
        "NeckRadius": NECK_RADIUS_PLACES,
    },
    "DishProfile": {
        "DishDia": DISH_DIA_PLACES,
        "DishFloorDia": DISH_FLOOR_DIA_PLACES,
        "DishDepth": DISH_DEPTH_PLACES,
    },
    "CountersinkProfile": {
        "CountersinkDia": CSK_DIA_PLACES,
        "CountersinkHalfAngle": CSK_HALF_ANGLE_PLACES,
    },
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for names in DRAWING_PRECISION.values()
    for name, places in names.items()
}

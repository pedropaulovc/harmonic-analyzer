r"""Magnifying-wheel nominal geometry -- the drawing-FREE constant block shared
by the part build, its ``_spec`` (drawing contract), the wire solvers and
``build_mg_magnifier_assembly``.

PURE DATA + math, no SolidWorks/COM and no drawing imports (the
``column_clamp_front_geom`` precedent): the assembly depends on whatever module
it imports a constant from, so the drawing contract must NOT live here.

A steel spider machined from 4 in 1018 round (owner ruling 2026-12-01; the
original, ch21 pp.50-53, is a gray-iron casting): hub, bore, rim and groove
turned, the six tapered spokes left by milling the windows between them.
The hub carries an integral spigot on its front (pen) side; the brass drum
(``mg_wheel_drum_geom``) is bonded on it.

Part frame: wheel axis local Z, origin on the spokes' mid-plane, local +Z
toward the wheel bar (machine +z; the wheel is placed at identity). Front
view = looking along -Z from the pen side; a front-view clock angle phi maps
to local (x, y) = (-cos phi, sin phi), i.e. local angle 180 - phi.
"""

from __future__ import annotations

import math

import _config
from _package_units import drawing_unit
from _printed_tolerance import angular_band_deg, drilled_oversize_mm, printed_deviations
from mg_wheel_drum_geom import (
    DRUM_BORE,
    DRUM_BORE_BAND,
    DRUM_BORE_CHAMFER_LIMITS,
    DRUM_LEN,
    DRUM_LEN_DEVIATIONS,
    DRUM_OD,
    DRUM_OD_DEVIATIONS,
    DRUM_WIRE_R,
    LEVER_WIRE_DIA,
)

import _mg_wheel_rim_geometry as _rim

# #290: the registry row's drawing_unit (in) is this sheet's unit.  The hub
# stations, boss Ø, spoke thickness and rim stay millimetre nominals (the
# lever-wire run, the drum lane and the pen interfaces read them) and print
# rounded; every check takes their PRINTED limits.  The spoke shapes and
# the ties sit on the inch grid.
UNIT = drawing_unit("parts/mg-magnifying-wheel", _config.parts("mg-magnifying-wheel"))


def printed_limits(
    model: float, places: int, band: tuple[float, float] | None = None
) -> tuple[float, float]:
    """(min, max) mm a part may show for ``model`` printed at ``places``:
    the title block's row, or the (upper, lower) ``band`` about the print.
    The model must lie inside them."""
    limits = None if band is None else (band[1], band[0])
    lower, upper = printed_deviations(model, places, limits, unit=UNIT)
    if not lower <= 0.0 <= upper:
        raise AssertionError(f"model {model} lies outside its printed limits")
    return model + lower, model + upper


WIRE_RATIO = _rim.RIM_WIRE_R / DRUM_WIRE_R  # 4.995, the wheel's magnification

# --- hub: Ø30 boss, then the drum spigot -----------------------------------------
# The boss holds TIE 1's wall at the title block's .XX on its Ø and on
# TIE 1's two coordinates, plus the hole's angular allowance and drill wander
# (mg_magnifying_wheel_spec.TIE1_HUB_WALL): the Ø25 boss held it only by
# banding both.
HUB_DIA = 30.0  # prints 1.18
HUB_LEN = 19.6  # back face to spigot front face, both faced; prints .772
# The hub sits off-centre toward the pen, its back face 0.09 proud of the
# rim's back face (RIM_AXIAL / 2), so the lever wire's slant down to the drum
# clears the rim's pen face (sh_vn_music_wire_lever_geom.RUN_GAPS) with the wheel on the
# pen-rod line; at 7.09 (hub about centred) that run hit the rim.
HUB_BACK_Z = 4.09
SPIGOT_DIA = DRUM_BORE
SPIGOT_LEN = 9.0  # prints .354; the drum's .344 face sits .010 under it
HUB_STEP_Z = round(HUB_BACK_Z - (HUB_LEN - SPIGOT_LEN), 6)  # -6.51, boss front face
HUB_FRONT_Z = round(HUB_BACK_Z - HUB_LEN, 6)  # -15.51, spigot front face
DRUM_MID_Z = round((HUB_STEP_Z + HUB_FRONT_Z) / 2.0, 6)  # -11.01, the drum wire lane
# The drum is bonded hard against the boss: its installed centre is half its
# own (shorter) length off the boss face, not the spigot's midpoint.
DRUM_SEATED_MID_Z = HUB_STEP_Z - DRUM_LEN / 2.0
# Reamed on the set's .1885 reamer (on hand, Shars 404-7303 set, shop-equipment
# tools.reamer-1885) with no band, the finished axle its gauge (MHA-MG-05
# note 1; mg_wheel_group HUB_RUNNING is the analysis band), so the Ø prints
# as a reference nominal.
BORE_DIA = 4.7879  # .1885

# The overall is a term of the axle's locknut stack (mg_wheel_group reads
# HUB_LEN_LIMITS) at the title block's .XXX: the +/-.004 it carried is gone
# (fit audit MHA-MG-05.hub_length; owner ruling 2026-11-24, fit audit part 2,
# C11 sets the axle to the trial stack, which takes up the hub's length).
HUB_LEN_PLACES = 3
HUB_LEN_LIMITS = printed_limits(HUB_LEN, HUB_LEN_PLACES)  # .767-.777
# Spigot length against the drum's length, both on the title block's .XXX
# row: the drum, bonded hard against the boss and seated flat on it
# (SPIGOT_ROOT_R_MAX below), never stands proud of the spigot face,
# so the front washer bears on the spigot (the steel), never on the drum: the
# drum's .344 stands .010 (both parts' .005) under the spigot's .354.  Both
# print .XXX, so the comparison is between printed limits.
SPIGOT_LEN_PLACES = 3
SPIGOT_LEN_LIMITS = printed_limits(SPIGOT_LEN, SPIGOT_LEN_PLACES)  # .349-.359
DRUM_RECESS = (
    SPIGOT_LEN_LIMITS[0] - (DRUM_LEN + DRUM_LEN_DEVIATIONS[1]),
    SPIGOT_LEN_LIMITS[1] - (DRUM_LEN + DRUM_LEN_DEVIATIONS[0]),
)  # .000 .. .020: the drum face below the spigot face
if DRUM_RECESS[0] < -1e-9:
    raise AssertionError(f"the drum can stand proud of the spigot: {DRUM_RECESS}")
# The recess holds only while the drum seats flat on the boss face (owner
# audit 2026-11-29, inside-corner seats): the spigot's root, where it leaves
# the boss face, is a turned radius printed as the single limit R.004 MAX,
# which the sharp-nose tool's nose makes (under the title block's R.040 a
# square bore edge would ride it and stand the drum up to .040 off the boss,
# past the recess).  The drum's chamfered bore mouth (.005 MIN) must reach
# the radius's tangent point on the boss face with the drum against the
# spigot on that side: the bond's clearance is centred on an indicator while
# wet, which sets no limit, so the contact gap is 0.  The least chamfer must
# clear the largest root by the .001 in the shop reads a size to
# (tolerance-policy.md "Checks in spec modules and tests"), and its widest
# mouth must leave the drum's smallest face a flat land on the boss.
SPIGOT_ROOT_R_MAX = 0.1016  # .004
DRUM_SEAT_CONTACT_GAP = 0.0
SEAT_MARGIN_MIN = 0.0254  # .001 in
DRUM_SEAT_MARGIN = DRUM_BORE_CHAMFER_LIMITS[0] + DRUM_SEAT_CONTACT_GAP - SPIGOT_ROOT_R_MAX
if DRUM_SEAT_MARGIN < SEAT_MARGIN_MIN - 1e-9:
    raise AssertionError(
        f"the drum's bore chamfer {DRUM_BORE_CHAMFER_LIMITS[0]:.4f} clears the "
        f"spigot root R{SPIGOT_ROOT_R_MAX:.4f} by {DRUM_SEAT_MARGIN:.4f}, under .001 in"
    )
DRUM_SEAT_LAND_MIN = (DRUM_OD + DRUM_OD_DEVIATIONS[0]) / 2.0 - (
    (DRUM_BORE + DRUM_BORE_BAND[0]) / 2.0 + DRUM_BORE_CHAMFER_LIMITS[1]
)  # 3.0: (.76 / 2) - (.504 / 2 + .010) in
if DRUM_SEAT_LAND_MIN < SEAT_MARGIN_MIN - 1e-9:
    raise AssertionError(f"the drum's bore chamfer leaves no seat: {DRUM_SEAT_LAND_MIN}")
# Made to fit (drawing-guidelines.md rule 4, form 2; owner ruling 2026-11-24,
# fit audit question 17): the drum's 1/2 bore is drilled first and the
# spigot is turned last to slide in that finished bore with this diametral
# clearance, bonded with LOCTITE 638 and centred on an indicator while wet
# (MHA-MG-00), so the spigot's Ø prints as a reference nominal.  The range
# is .002 wide (rule 4: no narrower than .001) and inside the 638 TDS gap.
LOCTITE_638_GAP_MAX = 0.25  # 638 TDS diametral gap limit (dt_pinion_arbor_geometry)
DRUM_BOND_CLEARANCE = (0.0127, 0.0635)  # .0005-.0025
if not 0.0 < DRUM_BOND_CLEARANCE[0] < DRUM_BOND_CLEARANCE[1] <= LOCTITE_638_GAP_MAX:
    raise AssertionError(
        f"the drum's bond gap on the spigot leaves LOCTITE 638's: {DRUM_BOND_CLEARANCE}"
    )
# The finished spigot under every drilled bore: its smallest in the smallest
# bore at the loosest clearance.
SPIGOT_DIA_MIN = DRUM_BORE + DRUM_BORE_BAND[1] - DRUM_BOND_CLEARANCE[1]  # .4975

# --- spokes ------------------------------------------------------------------------
# The milled sizes (spokes, fillets, rim bore, the web's plane) print .XX on
# the title block's row: the wheel is machined from bar (owner ruling
# 2026-12-01), so the casting's +/-.03 allowance of #290 ruling (b) is
# dropped (owner ruling 2026-12-02, Q14 a).
SPOKE_COUNT = 6  # counted on the p.51 full-page photo; 0 and 180 deg on the bar
SPOKE_AXIAL = 4.0  # prints .16
SPOKE_OVERLAP = 1.0  # the sketched spoke runs this far into the hub and rim
# Taper: the sketched root end (inside the hub) and tip end (inside the rim).
SPOKE_ROOT_WIDTH = 6.604  # .26
SPOKE_TIP_WIDTH = 5.08  # .20
SPOKE_X0 = HUB_DIA / 2.0 - SPOKE_OVERLAP  # 14.0
SPOKE_X1 = _rim.RIM_INNER_DIA / 2.0 + SPOKE_OVERLAP  # 45.0
HUB_FILLET_R = 3.048  # .12
RIM_FILLET_R = 4.064  # .16
# The rim bore's two edges are turned square and take the title block's
# edge break: the casting's R.03 MAX rounds are dropped with the casting
# (owner ruling 2026-12-02, Q15 a); mg_magnifying_wheel_spec takes that break in TIE 2's
# ligament to the rim's side faces.

# --- wire ties ---------------------------------------------------------------------
# Both ties are drilled: the title block's DRILLED HOLES row governs their
# size (mg_magnifying_wheel_spec takes its plus in every wall).
TIE_HOLE_DIA = 1.016  # .040, a #60 drill
DRILL_POINT_DEG = 118.0  # a twist drill's point
# drawing-guidelines.md rule 17 (walls and webs): a drilled axis may wander
# this far off true over its depth (the fleet's mg_magnifying_clamp_geom and
# fr_top_frame_spec figure), on top of the title block's angular allowance.
DRILL_WANDER_DEG = 0.3
# TIE 1 (lever wire): straight axial hole through the boss, located from the
# bore centre by two coordinates at the title block's .XX (no band of its
# own): 8 o'clock seen from the front at rest (local +x, -y; the front view
# mirrors local x), midway between the 180 and 240 deg spokes.  The drum,
# pressed hard against the boss step, covers that face out to its O.D., so
# the hole stands outboard of the drum: at the largest printed drum (.XX),
# the hole's worst printed station and axis offset, the smallest drilled
# drum-side mouth still opens a full wire diameter beyond the drum for the
# wire's end.  At 6 o'clock no band let the wire both clear the drum and keep
# its wrap (mg_wheel_group.LEVER_WIRE_WRAP_LEFT_DEG): the next spoke gap
# clockwise gives the wrap 60 deg more.
# The #60 runs through, counter-drilled #50 from the boss front (drum) face to
# leave about .10 of #60 at the back face, where the toggle bears on its exit
# (owner ruling 2026-11-20 on #2406: "A"): a #60 drilled through the whole
# boss, 10 x D, was the likeliest way to scrap a finished wheel.
# The depth runs to the #50's shoulder; its 118 deg point narrows on to the
# #60 beyond it.  The depth's one function is that land: it prints at the
# title block's .XX, since its deepest .33 still leaves full #60
# (TIE1_LAND_MIN) and its shallowest .31 still clears the spokes' plane
# (mg_magnifying_wheel_spec._TIE1_R_MAX); .32 leaves the ruled .10 (.097).
TIE1_CDRILL_DIA = 1.778  # .070, a #50 drill
TIE1_CDRILL_PLACES = 3  # the drill's Ø, as the title block's drilled row
TIE1_CDRILL_DEPTH = 8.128  # .32 from the boss front face
TIE1_CDRILL_DEPTH_PLACES = 2
TIE1_PLACES = 2
TIE1_X = 9.652  # .38
TIE1_Y = -5.588  # -.22
TIE1_R = math.hypot(TIE1_X, TIE1_Y)  # 11.153
TIE1_CLOCK_DEG = 180.0 - math.degrees(math.atan2(TIE1_Y, TIE1_X)) - 360.0  # -149.9
TIE1_DEPTH_MAX = HUB_LEN_LIMITS[1] - SPIGOT_LEN_LIMITS[0]  # 10.846
# How far TIE 1's axis may stand off its nominal, anywhere along the hole: a
# disk over both printed coordinates' square, plus the axis's tilt (the
# title block's angle and drill wander) over the boss.
_TIE1_COORD = max(
    abs(d)
    for value in (TIE1_X, TIE1_Y)
    for d in printed_deviations(value, TIE1_PLACES, unit=UNIT)
)
TIE1_OFFSET_MAX = math.hypot(_TIE1_COORD, _TIE1_COORD) + TIE1_DEPTH_MAX * math.tan(
    math.radians(angular_band_deg(unit=UNIT) + DRILL_WANDER_DEG)
)  # 0.605
# The drum's wire-centre radius across its printed O.D. (.XX).
DRUM_WIRE_R_RANGE = (
    (DRUM_OD + DRUM_OD_DEVIATIONS[0]) / 2.0 + LEVER_WIRE_DIA / 2.0,
    (DRUM_OD + DRUM_OD_DEVIATIONS[1]) / 2.0 + LEVER_WIRE_DIA / 2.0,
)  # 9.754 .. 10.008
# The wire enters TIE 1 through its drum-side mouth, the #50.
TIE1_DRUM_OPENING = (
    TIE1_R
    - TIE1_OFFSET_MAX
    + TIE1_CDRILL_DIA / 2.0
    - (DRUM_WIRE_R_RANGE[1] - LEVER_WIRE_DIA / 2.0)
)  # 1.531
if TIE1_DRUM_OPENING < LEVER_WIRE_DIA:
    raise AssertionError(
        f"the drum covers TIE 1: {TIE1_DRUM_OPENING:.3f} open < {LEVER_WIRE_DIA} wire"
    )
# The full #60 left at the back face: the shortest printed boss less the
# deepest printed shoulder and the largest drilled #50's point down to the
# #60's own Ø.
TIE1_CDRILL_POINT_TO_TIE = (
    (TIE1_CDRILL_DIA + drilled_oversize_mm(unit=UNIT) - TIE_HOLE_DIA)
    / 2.0
    / math.tan(math.radians(DRILL_POINT_DEG / 2.0))
)  # 0.260
TIE1_LAND_MIN = (
    (HUB_LEN_LIMITS[0] - SPIGOT_LEN_LIMITS[1])
    - printed_limits(TIE1_CDRILL_DEPTH, TIE1_CDRILL_DEPTH_PLACES)[1]
    - TIE1_CDRILL_POINT_TO_TIE
)  # 1.75
if TIE1_LAND_MIN <= 0.0:
    raise AssertionError(
        f"TIE 1's #50 breaks through the back face: {TIE1_LAND_MIN:.3f}"
    )
# TIE 2 (pen wire): radial hole, groove bottom to rim ID, about 4:30 from the
# front (photographed); 2 deg short of it so the worst printed wheel keeps
# its wall to the 240 deg spoke's rim fillet (mg_magnifying_wheel_spec).
TIE2_CLOCK_DEG = -43.0


def clock_to_local_deg(phi: float) -> float:
    """Front-view clock angle (CCW from 3 o'clock) -> local XY angle."""
    return (180.0 - phi) % 360.0


def spoke_half_width(
    x: float, root: float = SPOKE_ROOT_WIDTH, tip: float = SPOKE_TIP_WIDTH
) -> float:
    """Spoke half-width at seed-frame station ``x`` (seed spoke on local +X),
    for a spoke ``root`` wide at SPOKE_X0 and ``tip`` wide at SPOKE_X1."""
    t = (x - SPOKE_X0) / (SPOKE_X1 - SPOKE_X0)
    return (root + t * (tip - root)) / 2.0


def side_meets_circle(r: float) -> tuple[float, float]:
    """Where the seed spoke's +Y side line crosses the circle of radius ``r``."""
    lo, hi = 0.0, r
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if mid * mid + spoke_half_width(mid) ** 2 < r * r:
            lo = mid
        else:
            hi = mid
    return lo, spoke_half_width(lo)


def _side_normal(root: float, tip: float) -> tuple[tuple[float, float], float]:
    """Unit normal of the +Y side line pointing away from the spoke, and the
    line's offset c (points p on the line satisfy p . n = c)."""
    dx = SPOKE_X1 - SPOKE_X0
    dy = spoke_half_width(SPOKE_X1, root, tip) - spoke_half_width(SPOKE_X0, root, tip)
    length = math.hypot(dx, dy)
    n = (-dy / length, dx / length)
    c = SPOKE_X0 * n[0] + spoke_half_width(SPOKE_X0, root, tip) * n[1]
    return n, c


def fillet(
    circle_r: float,
    fillet_r: float,
    outside: bool,
    root: float = SPOKE_ROOT_WIDTH,
    tip: float = SPOKE_TIP_WIDTH,
) -> dict[str, tuple]:
    """The +Y-side fillet between the seed spoke and a circle about the axis:
    the hub OD (``outside``: the fillet lies outside the circle) or the rim ID
    (inside it). Returns the fillet centre and its two tangent points.
    ``root``/``tip`` are the spoke's widths, so a wall proof can take them at
    their printed limits."""
    n, c = _side_normal(root, tip)
    reach = circle_r + fillet_r if outside else circle_r - fillet_r
    # Centre on the line p . n = c + fillet_r, at distance ``reach`` from 0.
    k = c + fillet_r
    foot = (k * n[0], k * n[1])
    along = math.sqrt(reach * reach - k * k)
    t = (n[1], -n[0])
    centre = (foot[0] + along * t[0], foot[1] + along * t[1])
    if centre[0] < 0.0:
        centre = (foot[0] - along * t[0], foot[1] - along * t[1])
    on_side = (centre[0] - fillet_r * n[0], centre[1] - fillet_r * n[1])
    scale = circle_r / math.hypot(*centre)
    on_circle = (centre[0] * scale, centre[1] * scale)
    return {"centre": centre, "on_side": on_side, "on_circle": on_circle}


def _arc(cx: float, cy: float, r: float, a0: float, a1: float, n: int = 400):
    da = (a1 - a0 + math.pi) % (2.0 * math.pi) - math.pi  # the short way
    return [
        (cx + r * math.cos(a0 + da * i / n), cy + r * math.sin(a0 + da * i / n))
        for i in range(n + 1)
    ]


def fillet_area(circle_r: float, fillet_r: float, outside: bool) -> float:
    """Section area one fillet adds (the region between the spoke side, the
    circle and the fillet arc), by a fine polygon."""
    f = fillet(circle_r, fillet_r, outside)
    vertex = side_meets_circle(circle_r)
    (cx, cy), (sx, sy), (ox, oy) = f["centre"], f["on_side"], f["on_circle"]
    pts = [vertex, (sx, sy)]
    pts += _arc(
        cx, cy, fillet_r, math.atan2(sy - cy, sx - cx), math.atan2(oy - cy, ox - cx)
    )
    pts += _arc(
        0.0, 0.0, circle_r, math.atan2(oy, ox), math.atan2(vertex[1], vertex[0])
    )
    area = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1], strict=True):
        area += x0 * y1 - x1 * y0
    return abs(area) / 2.0


def fillets_volume() -> float:
    """Material the 2 x 6 hub fillets and 2 x 6 rim fillets add."""
    per_side = fillet_area(HUB_DIA / 2.0, HUB_FILLET_R, True) + fillet_area(
        _rim.RIM_INNER_DIA / 2.0, RIM_FILLET_R, False
    )
    return 2 * SPOKE_COUNT * SPOKE_AXIAL * per_side


if not SPOKE_X0 < side_meets_circle(HUB_DIA / 2.0)[0]:
    raise AssertionError("spoke root does not start inside the hub")
if (
    not side_meets_circle(_rim.RIM_INNER_DIA / 2.0)[0]
    < SPOKE_X1
    < _rim.GROOVE_BOTTOM_DIA / 2.0
):
    raise AssertionError("spoke tip must end inside the rim, short of the groove")

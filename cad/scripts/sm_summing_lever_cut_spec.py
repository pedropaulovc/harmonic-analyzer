r"""Lever-only cut geometry of MHA-SM-03: the corners the 1/4 in cutter
leaves and the two knife-insert slots.

Read only by the lever's own builder, drawing and notes. ``sm_summing_lever_spec``
is imported by the knife mount, both summing assemblies, the channel assembly,
the magnifying-bracket layout and the spring-hook specs, so a size only the
lever's body carries lives here and re-keys nothing else.

Knife inserts (owner ruling 2026-12-02 (Pedro), Q29 P: "the knife stubs need
to be hardened or made from prehardened steel"; inserts machined from the
owned .500 x 4.000 heat-treated 4140 bar, bonded with LOCTITE 638 into slots
milled from the top at each end of the lever). Each slot is cut from the
lever's top (+Y) face in its first table setup, both on one line, open at the
body's end face: .4375 wide (the 3/8 in cutter in two passes), 1.22 long, its
floor modelled one half-width below the pivot axis so a square shank of the
slot's width sits on it centred on the axis. The insert is cut from the bar:
the hex (Detail D) and a square shank (four flats, corners left round from
the bar) whose plate-side flat stands VIEW F's .219 from the ridge; where the
hex sits in the bar is the shop's. The shank is 1.00 long and flush with the
end face, so it stops .22 short of the slot's inner end, where the cutter's
R.19 corners stand; nothing seats there. The hex stub beyond the end face is
``sm_summing_lever_spec``'s, unchanged. VIEW F's 2X .064 (the ridge above
datum C) controls each seated insert's height: each floor is made to its
insert (note 2), so the bonded ridge lands in that band. The finished lever
is modelled as one solid: the shank fills the slot's lower part, so the model
shows the open slot above the shank and the .22 gap at its inner end.
"""

from __future__ import annotations

from _printed_tolerance import printed_deviations

import sm_summing_lever_spec as _lever

MM_PER_IN = _lever.MM_PER_IN

# Body inside-fillet radius: owner rulings 2026-12-02 (Pedro), Q28 A and
# Q28b A set R.13 (.12-.14) on the 12 rib-ring and web-side-arc corners;
# delegated ruling 2026-12-14 (following owner precedent 2026-12-02 (Pedro),
# Q28 A / Q28b A; #2144, #4541) widens R.13 across every cast-style body
# fillet — all nine concave body-root fillet families, the four rib-to-cylinder
# rings, and the six in-sketch rib-flank runouts at X1.41 — natively
# 3D-surfaced by the owned 1/4 in carbide ball end mill (radius .125), leaving
# only the Detail E knife slots to their noted END R.19 (floor at the title block's R.040 MAX).
# Prints at two places so the title block's .XX band gives the .12-.14 limit.
# The ribs stand only RIB_WRAP_R - CYL_R = .10 above the cylinder, less than the
# radius: a ring fillet is tangent to the cylinder and ends on the rib's crest,
# beside the wall's plane, and the wall is left only where a flank rises above it.
MILLED_CORNER_R = 0.13 * MM_PER_IN  # 3.302
MILLED_CORNER_R_PLACES = 2

# Knife-insert slots, one at each body end (see the module docstring).
KNIFE_SLOT_W = 0.4375 * MM_PER_IN  # 11.1125, two passes of the 3/8 cutter
# 30.988 from the end face. At 1.19 the .XX bands (1.18 slot, 1.01 shank) let
# the shank's end corners reach .0011 into each R.19 end corner, past the
# bond's clearance; at 1.22 the shortest slot less the longest shank leaves
# the corner's whole radius with .010 to spare (Codjiflo #4123 reviews,
# rounds 1, 2 and 4).
KNIFE_SLOT_L = 1.22 * MM_PER_IN
KNIFE_SLOT_FLOOR_Y = -KNIFE_SLOT_W / 2.0  # -5.55625, the shank centred on the axis
# VIEW F: each seated ridge's theoretical sharp above datum C (the plate's
# top), 2X .064 at the title block's .XXX, the controlling height; the floor
# is cut so the bonded ridge lands in it (note 2).
RIDGE_ABOVE_C = _lever.HEX_H / 2.0 - _lever.COEFFICIENT_TOP_Y  # 1.634 (.0643)
RIDGE_ABOVE_C_PLACES = 3
# VIEW G: the R.60 rib crest (on the cylinder's axis) above datum C, .46 at
# the title block's .XX, the plate's tie to the cylinder (Codjiflo #4123
# round 4). The hidden PlateTopReference owns it.
CREST_ABOVE_C = _lever.RIB_WRAP_R - _lever.COEFFICIENT_TOP_Y  # 11.74 (.4622)
CREST_ABOVE_C_PLACES = 2
KNIFE_SHANK_L = 1.00 * MM_PER_IN  # 25.4, flush with the end face
KNIFE_SHANK_TOP_Y = KNIFE_SLOT_FLOOR_Y + KNIFE_SLOT_W  # +5.55625
# The 3/8 cutter's radius left in the slot's inner corners: a local limit
# over the title block's R.040 MAX (the shank stops short of it).
KNIFE_SLOT_END_R_MAX = 0.19 * MM_PER_IN
KNIFE_SLOT_PLACES = 2
# The insert's stock: the owned .500 4140 HT bar; the shank keeps its round
# corners, so its flats bear .242 wide on each slot wall and the floor.
KNIFE_INSERT_BAR_DIA = 0.500 * MM_PER_IN
# Bonded fit (drawing-guidelines rule 23; ruling Q29 P): the shank is made
# .001-.002 under the slot as measured, inside LOCTITE 638's gap.
KNIFE_SHANK_CLEARANCE = (0.001 * MM_PER_IN, 0.002 * MM_PER_IN)
KNIFE_SHANK_CLEARANCE_PLACES = 3
# The two ridges after bonding: in line within the offset the per-stub
# ridge-to-side band always allowed (2 x .002, N-01).
KNIFE_RIDGES_IN_LINE = _lever.KNIFE_STUB_RIDGE_OFFSET_MAX
# The end each slot opens on, its inner end and the shank's inner end (Z).
KNIFE_SLOT_ENDS = (
    (_lever.PLATE_Z_PLUS, _lever.PLATE_Z_PLUS - KNIFE_SLOT_L, _lever.PLATE_Z_PLUS - KNIFE_SHANK_L),
    (_lever.PLATE_Z_MINUS, _lever.PLATE_Z_MINUS + KNIFE_SLOT_L, _lever.PLATE_Z_MINUS + KNIFE_SHANK_L),
)

# Every printed place the lever's body carries: the shared spec's, plus the
# local corner limit's and the slot detail's.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    **_lever.DRAWING_PRECISION,
    "WebBossCornerFillets": {"MilledCornerRadius": MILLED_CORNER_R_PLACES},
    "KnifeSlotReference": dict.fromkeys(
        ("KnifeSlotLength", "KnifeShankLength", "KnifeSlotWidth"), KNIFE_SLOT_PLACES
    ),
    # VIEW F: each ridge from its slot's plate-side wall, at the ridge band's
    # places (_lever.RIDGE_FROM_SIDE_TOL), and above datum C.
    "KnifeWallReference": {
        "RidgeFromWall": _lever.KNIFE_ENVELOPE_PLACES,
        "RidgeAboveC": RIDGE_ABOVE_C_PLACES,
    },
    "PlateTopReference": {"CrestAboveC": CREST_ABOVE_C_PLACES},
}


def _printed_limits(model: float, places: int) -> tuple[float, float]:
    """The smallest and largest value a conforming part may show (mm): the
    model value as the sheet prints it, at the title block's band."""
    lower, upper = printed_deviations(model, places, unit=_lever.UNIT)
    return model + lower, model + upper


# Every guard below reads the printed limits (cad/config/checks/
# sm-summing-lever-cut-spec.yaml): the slot .44 and lengths at .XX, the rib
# crest R.60 and its .46 above C at .XX, the vertex height .404 at .XXX, the
# ridge .064 above C at .XXX, the cylinder Ø1.00 at .XX; the shank is the
# slot as measured less the bond's .001-.002.
_SLOT_W = _printed_limits(KNIFE_SLOT_W, KNIFE_SLOT_PLACES)
_SLOT_L = _printed_limits(KNIFE_SLOT_L, KNIFE_SLOT_PLACES)
_SHANK_L = _printed_limits(KNIFE_SHANK_L, KNIFE_SLOT_PLACES)
_HEX_H = _printed_limits(_lever.HEX_H, _lever.KNIFE_ENVELOPE_PLACES)
_RIDGE_ABOVE_C = _printed_limits(RIDGE_ABOVE_C, RIDGE_ABOVE_C_PLACES)
_CYL_R = tuple(
    d / 2.0
    for d in _printed_limits(
        _lever.CYL_DIA, _lever.DRAWING_PRECISION["CylinderReference"]["CylinderDia"]
    )
)
_SHANK = (_SLOT_W[0] - KNIFE_SHANK_CLEARANCE[1], _SLOT_W[1] - KNIFE_SHANK_CLEARANCE[0])

# The plate's top (datum C) from the pivot axis: VIEW G's R.60 crest less
# its .46 above C, both at the .XX row (.12-.16).
# sm_summing_lever_profile charges this span to the receiver pilot walls.
_CREST_ABOVE_C = _printed_limits(CREST_ABOVE_C, CREST_ABOVE_C_PLACES)
PLATE_TOP_Y_LIMITS = (
    _lever.RIB_WRAP_R + _lever.RIB_WRAP_R_DEVIATIONS[0] - _CREST_ABOVE_C[1],
    _lever.RIB_WRAP_R + _lever.RIB_WRAP_R_DEVIATIONS[1] - _CREST_ABOVE_C[0],
)
# The hexagon is whole inside the Ø.500 bar it is cut from: the bar leaves
# the tallest hex HEX_INSIDE_BAR_MIN (.0455) about its vertices and
# shoulders, so the hex's centre sits at most that far off the bar's axis.
_BAR_R = KNIFE_INSERT_BAR_DIA / 2.0
HEX_INSIDE_BAR_MIN = _BAR_R - max(
    _HEX_H[1] / 2.0, (_lever.KNIFE_SHOULDER_X_MAX**2 + (_HEX_H[1] / 4.0) ** 2) ** 0.5
)  # 1.16 (.0455)
if HEX_INSIDE_BAR_MIN <= 0.0:
    raise AssertionError("the hex stub must lie inside the .500 bar")
# Each slot's floor below the axis once its insert is seated with the ridge
# in its band: the shank's bottom flat below the hex's centre (both flats lie
# inside the bar, whose axis is within HEX_INSIDE_BAR_MIN of the hex's
# centre: .1325-.2955), plus half the vertex height, less C above the axis
# and the ridge above C. Each floor is made to its insert (note 2), anywhere
# in this range.
_SHANK_BOTTOM_BELOW_HEX = (
    _SHANK[0] - _BAR_R - HEX_INSIDE_BAR_MIN, _BAR_R + HEX_INSIDE_BAR_MIN,
)
KNIFE_SLOT_FLOOR_DEPTH_RANGE = (
    _SHANK_BOTTOM_BELOW_HEX[0] + _HEX_H[0] / 2.0 - PLATE_TOP_Y_LIMITS[1] - _RIDGE_ABOVE_C[1],
    _SHANK_BOTTOM_BELOW_HEX[1] + _HEX_H[1] / 2.0 - PLATE_TOP_Y_LIMITS[0] - _RIDGE_ABOVE_C[0],
)  # .103-.321
if not KNIFE_SLOT_FLOOR_DEPTH_RANGE[0] < -KNIFE_SLOT_FLOOR_Y < KNIFE_SLOT_FLOOR_DEPTH_RANGE[1]:
    raise AssertionError("the modelled floor must lie inside the floor's made-to-insert range")

# Iron left round each slot (drawing-guidelines rules 17/20), the smallest
# cylinder with the deepest floor and the widest slot.
SLOT_SIDE_WALL = (
    _CYL_R[0] ** 2 - KNIFE_SLOT_FLOOR_DEPTH_RANGE[1] ** 2
) ** 0.5 - _SLOT_W[1] / 2.0  # 3.86 (.152)
SLOT_FLOOR_WALL = _CYL_R[0] - KNIFE_SLOT_FLOOR_DEPTH_RANGE[1]  # 4.42 (.174)
for _name, _wall in (("side", SLOT_SIDE_WALL), ("floor", SLOT_FLOOR_WALL)):
    if _wall < _lever.WALL_TARGET_MM:
        raise AssertionError(
            f"knife slot {_name} wall {_wall:.3f} mm is under the "
            f"{_lever.WALL_TARGET_MM} mm target"
        )
# The shank's end corners stand clear of the slot's end corners at the
# printed limits: the shortest slot less the longest shank leaves the
# corner's largest radius with KNIFE_SLOT_CORNER_SPARE to spare (.010).
KNIFE_SLOT_CORNER_SPARE = _SLOT_L[0] - _SHANK_L[1] - KNIFE_SLOT_END_R_MAX
if KNIFE_SLOT_CORNER_SPARE < 0.001 * MM_PER_IN:
    raise AssertionError("the shank must stop clear of the slot's cutter corners")

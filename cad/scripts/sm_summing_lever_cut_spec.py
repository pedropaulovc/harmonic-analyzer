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
body's end face: .4375 wide (the 3/8 in cutter in two passes), its floor one
half-width below the pivot axis so a square shank of the slot's width sits on
it centred on the axis, 1.20 long. The insert's shank is the bar with four
flats (square, corners left round from the bar), 1.00 long and flush with the
end face, so it stops .20 short of the slot's inner end, where the cutter's
R.19 corners stand; nothing seats there. The hex stub beyond the end face is
``sm_summing_lever_spec``'s, unchanged. The finished lever is modelled as one
solid: the shank fills the slot's lower part, so the model shows the open slot
above the shank and the .20 gap at its inner end.
"""

from __future__ import annotations

import sm_summing_lever_spec as _lever

MM_PER_IN = _lever.MM_PER_IN

# Local inside-corner limit (owner rulings 2026-12-02 (Pedro), Q28 A and
# Q28b A: "print 12X R.13 (.12-.14), NOTHING SEATS IN THESE CORNERS"; "R.13
# ring fillets all round each rib wall with the owned 1/4 ball end mill ...
# where the +X flanks have a real wall (.33) the fillet is plain there").
# A 1/4 in cutter is the smallest the shop runs in gray iron to these
# depths, so the title block's R.040 MAX cannot be cut where a rib wall meets
# the pivot cylinder (4 walls, seen from both sides: 8) or where a web side
# arc meets the cylinder (2) or the boss (2). The radius prints at two
# places, so the title block's .XX band is its .12-.14 limit. The ribs stand
# only RIB_WRAP_R - CYL_R = .10 above the cylinder, less than the radius: a
# ring fillet is tangent to the cylinder and ends on the rib's crest, beside
# the wall's plane, and the wall is left only where a flank rises above it.
MILLED_CORNER_R = 0.13 * MM_PER_IN  # 3.302
MILLED_CORNER_R_PLACES = 2
MILLED_CORNER_COUNT = 12

# Knife-insert slots, one at each body end (see the module docstring).
KNIFE_SLOT_W = 0.4375 * MM_PER_IN  # 11.1125, two passes of the 3/8 cutter
# 30.48 from the end face. At 1.19 the .XX bands (1.18 slot, 1.01 shank) let
# the shank's end corners reach .0011 into each R.19 end corner, past the
# bond's clearance (Codjiflo #4123 review).
KNIFE_SLOT_L = 1.20 * MM_PER_IN
KNIFE_SLOT_FLOOR_Y = -KNIFE_SLOT_W / 2.0  # -5.55625, the shank centred on the axis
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
    "KnifeSlotFloorReference": {"KnifeSlotFloor": KNIFE_SLOT_PLACES},
    # VIEW F: each ridge from its slot's plate-side wall, at the ridge band's
    # places (_lever.RIDGE_FROM_SIDE_TOL).
    "KnifeWallReference": {"RidgeFromWall": _lever.KNIFE_ENVELOPE_PLACES},
}

# Iron left around each slot at nominal (drawing-guidelines rules 17/20).
SLOT_SIDE_WALL = (
    (_lever.CYL_R**2 - KNIFE_SLOT_FLOOR_Y**2) ** 0.5 - KNIFE_SLOT_W / 2.0
)  # beside the slot at its floor: 5.87 (.23)
SLOT_FLOOR_WALL = _lever.CYL_R + KNIFE_SLOT_FLOOR_Y  # under the floor: 7.14 (.28)
for _name, _wall in (("side", SLOT_SIDE_WALL), ("floor", SLOT_FLOOR_WALL)):
    if _wall < _lever.WALL_TARGET_MM:
        raise AssertionError(
            f"knife slot {_name} wall {_wall:.3f} mm is under the "
            f"{_lever.WALL_TARGET_MM} mm target"
        )
if not _lever.HEX_H / 2.0 < KNIFE_SHANK_TOP_Y or not _lever.HEX_W / 2.0 < KNIFE_SLOT_W / 2.0:
    raise AssertionError("the hex stub must lie inside the shank's square")
# The shank's end corners stand clear of the slot's end corners at the
# printed limits: the slot short and the shank long by their .XX bands, the
# corner at its largest radius, a flat may reach into the corner's arc no
# more than half the bond's least clearance (one side's share).
_LENGTH_BAND = 0.01 * MM_PER_IN
_WORST_END_GAP = KNIFE_SLOT_L - KNIFE_SHANK_L - 2.0 * _LENGTH_BAND
_CORNER_REACH = max(KNIFE_SLOT_END_R_MAX - _WORST_END_GAP, 0.0)
_CORNER_INTRUSION = KNIFE_SLOT_END_R_MAX - (KNIFE_SLOT_END_R_MAX**2 - _CORNER_REACH**2) ** 0.5
if _CORNER_INTRUSION > KNIFE_SHANK_CLEARANCE[0] / 2.0:
    raise AssertionError("the shank must stop clear of the slot's cutter corners")

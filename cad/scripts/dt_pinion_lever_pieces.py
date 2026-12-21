r"""The two pieces MHA-DT-16 is built up from, the bond, and its sheet text.

Owner ruling 2026-12-20 (Pedro), #4711, superseding Q17 b's rolling R.065
root: "the rod should just be bonded to main barrel".  The pinion lever is a
turned barrel (item 1) with the grip rod (item 2) bonded in a seat drilled
radially into it, LOCTITE 638, and the rod meets the hub sharp, as on ch25
page002_img07.  One part number, one drawing (MHA-DT-05's precedent,
``dt_cone_pivot_post_pieces``): the model stays the finished solid as one
merged body, every finished size stays ``dt_pinion_lever_spec``'s, and the
hub bore is drilled after the cure through the rod's seated end, so that end
is finished by the bore.  These values exist only for the joint.

Only the lever's drawing and its traveler read this module (no native part
or assembly does), so a joint size edited here re-runs that drawing alone.

The seat goes into the bore.  The barrel's wall over the bore is .126 at the
crest and the Ø.24 rod's flanks meet the hub's round .030 lower still, so a
seat stopping .060 short of the bore (the wall floor) would hold the rod by
.02-.06: no joint.  Breaking through is harmless: the bore, drilled after the
cure, cuts the rod's end to its own round, so the bore stays one drilled
surface and the rod engages the whole wall.
"""

from __future__ import annotations

import math

from _inch_wall_limits import WALL_FLOOR_MM
from _printed_tolerance import drilled_oversize_mm, printed_deviations
from dt_pinion_lever_geometry import (
    BORE,
    CAP_RADIUS,
    GRIP_FROM_B_PLACES,
    HUB_LEN,
    HUB_OD,
    OVERALL_FROM_B,
    OVERALL_FROM_B_PLACES,
    PIN_HOLE_DIA,
    PIN_HOLE_FROM_MOUTH,
    ROD_DIA,
    ROD_DIA_PLACES,
    ROD_LEN,
    UNIT,
)

MM_PER_IN = 25.4


def inch_text(value_mm: float, places: int) -> str:
    """``value_mm`` as decimal-inch print text: ``.251``, ``3.39``."""
    text = f"{value_mm / MM_PER_IN:.{places}f}"
    return text[1:] if text.startswith("0.") else text


def _limits(model: float, places: int) -> tuple[float, float]:
    """(min, max) an accepted size may show at its title-block grade."""
    lower, upper = printed_deviations(model, places, unit=UNIT)
    return model + lower, model + upper


# Item 2, the grip rod: the shop's 1/4 in 1018 cold-finished round
# (stock.1018-round-1-4), used as supplied on its diameter: ASTM A108's
# cold-drawn size tolerance for rounds to 1-1/2 in, +0/-.002.  The sheet
# prints the stock in the item table, no diameter ([dwg.spec.fit-necessity]);
# the stock lies inside the model's Ø.24 at .XX (.23-.25) that the pinion
# rig's stacks read (pinion_rig_layout), so the rod is never turned.
ROD_STOCK_DIA = (0.248 * MM_PER_IN, 0.250 * MM_PER_IN)
ROD_STOCK_REF = 0.250 * MM_PER_IN
ROD_STOCK_FORM = "1/4 ROUND AS SUPPLIED"
if (
    not _limits(ROD_DIA, ROD_DIA_PLACES)[0]
    <= ROD_STOCK_DIA[0]
    < ROD_STOCK_DIA[1]
    <= _limits(ROD_DIA, ROD_DIA_PLACES)[1]
):
    raise AssertionError("the 1/4 round as supplied leaves the rig's Ø.24")

# The bond (drawing-guidelines [dwg.assembly.retention]): the rod in its seat
# inside LOCTITE 638's 0.25 mm gap (Henkel TDS, May 2024).  The seat is
# drilled ([dwg.spec.fit-necessity]: a named drill at DRILLED HOLES serves a
# bonded seat whose drilled clearance stays inside its grade's gap): the E
# drill, .250, at the title block's +.004/0, over the rod as supplied makes
# .000-.006, which the note prints.  A seat .002 loose only widens the bond's
# gap, so nothing earns a reamer.
BOND_COMPOUND = "LOCTITE 638"
BOND_CURE_HOURS = 24
LOCTITE_638_GAP_MAX = 0.25  # mm
SEAT_DIA = 0.250 * MM_PER_IN
SEAT_DRILL = "E"
SEAT_PLACES = 3
SEAT_BAND = (SEAT_DIA, SEAT_DIA + drilled_oversize_mm(unit=UNIT))
BOND_CLEARANCE = (
    max(0.0, SEAT_BAND[0] - ROD_STOCK_DIA[1]),
    SEAT_BAND[1] - ROD_STOCK_DIA[0],
)
if not 0.0 <= BOND_CLEARANCE[0] < BOND_CLEARANCE[1] <= LOCTITE_638_GAP_MAX:
    raise AssertionError("the drilled seat's clearance leaves LOCTITE 638's gap")

# The rod as made: cut to reach the seat's floor, which stands on the hub's
# axis (inside the bore, so the bore takes the rod's end away: even at the
# rod's flank, .125 off its axis, the end lies inside the bore's .1285
# radius), with its tip at the sheet's 3.39 from the hub's axis.  REF: the
# rod is cut to the seat as drilled, the tip's 3.39 is the requirement.  On
# the axis, not past it: the E drill's corner and point below the floor
# then stay inside the bore's radius too
# (cad/process/dt_pinion_lever/cam.py checks it), so the bore leaves no
# drilled groove in its wall opposite the rod.
SEAT_FLOOR_PAST_AXIS = 0.0
ROD_PIECE_LEN = ROD_LEN + SEAT_FLOOR_PAST_AXIS
ROD_PIECE_LEN_PLACES = 2
if SEAT_FLOOR_PAST_AXIS + BORE / 2.0 <= 0.0 or SEAT_FLOOR_PAST_AXIS >= BORE / 2.0:
    raise AssertionError("the seat's floor must lie inside the bore")

# Rule [dwg.dfm.walls] beside the seat, along the hub's axis, at the printed
# limits: the grip station .20 from face B (.XX), the seat at its largest
# printed size, and the crown's rim where the .49 overall and the SR.41 crown
# on the largest Ø.51 put it nearest face B.  Nominal .075 a side.  The seat
# is filled by the bonded rod, so these are supported shells, not free webs:
# delegated exception (Main, 2026-12-20, #2144, pending owner review), the
# sheet stating the least as WALL .045 MIN (.0460 at the printed limits).
_SEAT_R_MAX = SEAT_BAND[1] / 2.0
_GRIP_MIN, _GRIP_MAX = _limits(HUB_LEN / 2.0, GRIP_FROM_B_PLACES)
_OD_MAX = _limits(HUB_OD, 2)[1]


def _sagitta(radius: float) -> float:
    return radius - math.sqrt(radius**2 - (_OD_MAX / 2.0) ** 2)


_RIM_MIN = _limits(OVERALL_FROM_B, OVERALL_FROM_B_PLACES)[0] - max(
    _sagitta(r) for r in _limits(CAP_RADIUS, 2)
)
SEAT_WALL_FACE_B_WORST = _GRIP_MIN - _SEAT_R_MAX
SEAT_WALL_CROWN_WORST = _RIM_MIN - (_GRIP_MAX + _SEAT_R_MAX)
SEAT_WALL_NOMINAL = HUB_LEN / 2.0 - SEAT_DIA / 2.0
SEAT_WALL_MIN = 0.045 * MM_PER_IN
if (
    not SEAT_WALL_MIN
    <= min(SEAT_WALL_FACE_B_WORST, SEAT_WALL_CROWN_WORST)
    < WALL_FLOOR_MM
):
    raise AssertionError("the seat's walls are no longer the stated shortfall")
SEAT_WALL_NOTE = f"WALL {inch_text(SEAT_WALL_MIN, 3)} MIN"

# The joint against a hard hand on the grip: 30 N at the tip, the repo's
# hard-hand figure (dt_pinion_arbor_geometry.HAND_TORQUE_NM: 30 N at each end
# of the MHA-DT-15 T-bar).  Swinging the pinion pushes the tip square to the
# rod and to the hub's axis, so the rod bears on the seat's flanks, where it
# engages the wall from the hub's round down to the bore: at the smallest
# hub, the largest bore and the largest rod, .179.  A rod fixed in a socket
# carries the moment as a triangular bearing couple, peak 6M / (d L^2): under
# a third of 1018 cold-drawn's 370 MPa yield (MatWeb, as the plan's side
# tabs).  The bond only keeps the rod in: the same hand pulling along the rod
# against 638's 25 N/mm^2 (ISO 10123, TDS) on the engaged wall, derated as
# MHA-DT-01's drum lands (dt_pinion_arbor_geometry: 0.3 clearance, 0.5 land;
# steel on steel 1.0), holds it nine times over.
HAND_PUSH_N = 30.0
YIELD_1018_CD_MPA = 370.2
LOCTITE_638_SHEAR_MPA = 25.0
BOND_FACTOR = 1.0 * 0.3 * 0.5
_HUB_R_MIN = _limits(HUB_OD, 2)[0] / 2.0
_BORE_R_MAX = (BORE + drilled_oversize_mm(unit=UNIT)) / 2.0
_ROD_R_MAX = ROD_STOCK_DIA[1] / 2.0
_MOUTH_AT_FLANK = math.sqrt(_HUB_R_MIN**2 - _ROD_R_MAX**2)
FLANK_ENGAGEMENT_MIN = _MOUTH_AT_FLANK - math.sqrt(_BORE_R_MAX**2 - _ROD_R_MAX**2)
_TIP_ARM = _limits(ROD_LEN, 2)[1] - _MOUTH_AT_FLANK
SEAT_BEARING_PEAK_MPA = (
    6.0 * HAND_PUSH_N * _TIP_ARM / (ROD_STOCK_DIA[0] * FLANK_ENGAGEMENT_MIN**2)
)
if SEAT_BEARING_PEAK_MPA > YIELD_1018_CD_MPA / 3.0:
    raise AssertionError("a hard hand on the grip yields the seat's flanks")


def _engaged_wall_area(steps: int = 720) -> float:
    """mm^2 of seat wall the rod engages, from the hub's round down to the
    bore, at the smallest hub and largest bore (midpoint sum round the rod)."""
    r = ROD_STOCK_DIA[0] / 2.0
    total = 0.0
    for i in range(steps):
        x = r * math.cos(2.0 * math.pi * (i + 0.5) / steps)
        total += math.sqrt(_HUB_R_MIN**2 - x * x) - math.sqrt(_BORE_R_MAX**2 - x * x)
    return total * 2.0 * math.pi * r / steps


BOND_AREA_MIN = _engaged_wall_area()
BOND_PULL_MARGIN = LOCTITE_638_SHEAR_MPA * BOND_FACTOR * BOND_AREA_MIN / HAND_PUSH_N
if BOND_PULL_MARGIN < 2.0:
    raise AssertionError("the bond does not hold twice a hard pull on the grip")


# The MHA-DT-30 pin hole, match-drilled at assembly round the wall from the
# rod (3 and 9 o'clock), passes .002 from the seat at nominal; at the printed
# limits (pin .17 and grip .19 from B, both holes at their largest) it may
# graze the rod's flank by .003 where the rod meets the bore.  Harmless: the
# hole is drilled through solid steel either way, the barrel and the bonded
# rod, and the pin crosses the lift rod inside the bore.
def pin_hole_web(
    *, grip: float, pin: float, seat_r: float, pin_r: float, bore_r: float
) -> float:
    """Least mm from the pin hole to the seat inside the barrel's wall (the
    pin hole along x at y = 0, ``pin`` from face B; the seat along y,
    ``grip`` from face B), sampled round the pin hole and out through the
    wall."""
    least = math.inf
    for i in range(360):
        angle = 2.0 * math.pi * i / 360
        y, station = pin_r * math.cos(angle), pin + pin_r * math.sin(angle)
        inner = math.sqrt(max(bore_r**2 - y * y, 0.0))
        for j in range(41):
            x = inner + (HUB_OD / 2.0 - inner) * j / 40
            least = min(least, math.hypot(x, station - grip) - seat_r)
    return least


PIN_HOLE_WEB_NOMINAL = pin_hole_web(
    grip=HUB_LEN / 2.0,
    pin=PIN_HOLE_FROM_MOUTH,
    seat_r=SEAT_DIA / 2.0,
    pin_r=PIN_HOLE_DIA / 2.0,
    bore_r=BORE / 2.0,
)
PIN_HOLE_WEB_WORST = pin_hole_web(
    grip=_GRIP_MIN,
    pin=_limits(PIN_HOLE_FROM_MOUTH, 2)[1],
    seat_r=_SEAT_R_MAX,
    pin_r=(PIN_HOLE_DIA + drilled_oversize_mm(unit=UNIT)) / 2.0,
    bore_r=BORE / 2.0,
)
if PIN_HOLE_WEB_NOMINAL <= 0.0:
    raise AssertionError("the pin hole meets the rod's seat at nominal")

# The seams the sheet draws in DETAIL B (section A-A, the rod's axis plane
# x = 0): the seat's two walls run on into the barrel from the hub's round
# down to the bore, model (z, y) mm.  The seat (Ø.250 on the grip's .20)
# reaches .005 past the bore's .32 floor plane at nominal, .027 at the
# printed limits: inside the bore the floor cuts flush through item 2 and its
# bond, and the drill point's sliver past the rod's end (at most .016 along
# item 2, .027 deep) stays under the floor.  The floor carries no fit
# (MHA-DT-17 is held by the MHA-DT-30 pin, not stopped on it).
SEAM_SEGMENTS = tuple(
    ((side * SEAT_DIA / 2.0, BORE / 2.0), (side * SEAT_DIA / 2.0, HUB_OD / 2.0))
    for side in (1.0, -1.0)
)

# Sheet text.  Note 1 is the bond (rule 4's made-to-fit form: the rod is
# fitted to its seat, the clearance is the requirement; [dwg.assembly
# .retention]: grade, clearance, degrease, compound on the rod, cure before
# the first cut).  It is also the explicit built-up statement the feature
# manifest's ``construction`` reads (``export_features._construction``).  Its
# cure before any cut orders the bore, which runs through the joint, after
# the bond.
BOND_NOTE_NUMBER = 1
_CLEARANCE = f"{inch_text(BOND_CLEARANCE[0], 3)}-{inch_text(BOND_CLEARANCE[1], 3)}"
BUILT_UP_PERMISSION_NOTE = "\n".join(
    (
        f"{BOND_NOTE_NUMBER}. ITEM 2 IN ITS SEAT, CLEARANCE {_CLEARANCE}; DEGREASE; {BOND_COMPOUND} ON ITEM 2,",
        f"   NOT THE SEAT; HOLD ITEM 2 SQUARE TO THE BARREL'S AXIS; CURE {BOND_CURE_HOURS} H BEFORE",
        "   ANY CUT. CURED, ITEM 2 DOES NOT TURN BY HAND. THE BORE FINISHES ITS END.",
    )
)
DRAWING_NOTES = BUILT_UP_PERMISSION_NOTE

ITEM_TABLE_TITLE = "ITEMS, AS MADE BEFORE BONDING"
ITEM_TABLE_HEADER = ("ITEM", "QTY", "PIECE")
ITEM_TABLE_ROWS = (
    ("1", "1", "BARREL: THIS SHEET, LESS ITEM 2"),
    (
        "2",
        "1",
        f"GRIP ROD, {ROD_STOCK_FORM} X {inch_text(ROD_PIECE_LEN, ROD_PIECE_LEN_PLACES)} REF, "
        f"NOTE {BOND_NOTE_NUMBER}",
    ),
)
SEAT_CALLOUT = "\n".join(
    (
        f"Ø{inch_text(SEAT_DIA, SEAT_PLACES)} {SEAT_DRILL} DRILL THRU TO BORE FOR ITEM 2",
        f"{SEAT_WALL_NOTE}, SEE NOTE {BOND_NOTE_NUMBER}",
    )
)
ITEM_LABELS = {1: "ITEM 1", 2: "ITEM 2"}

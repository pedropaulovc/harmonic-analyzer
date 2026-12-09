r"""The pieces MHA-DT-05 is built up from, before they are bonded.

Owner ruling 2026-12-02 (Pedro, Q32 C), superseding the integral ruling of
2026-11-20 (#2359, #3140): the cone pivot post is a turned gray-iron body
(item 1) with a solid Ø.86 crank sleeve (item 2) bonded straight through a
cross-bore in its head and two solid Ø.68 pad plugs (item 3) bonded in blind
sockets on the cone bore axis, LOCTITE 638.  One part number, one drawing:
the finished solid, its outside shape and every mating size stay exactly as
``dt_cone_pivot_post_spec`` and the build give them (one merged body, as
MHA-PN-02's), and both Ø.4385 bores, the four seat faces and the mounting
holes are cut after the cure.  These values exist only before the bond.

They live here, not in the spec, because eight modules outside this part
import the spec.  Only the drawing reads this module (no native part or
assembly does), so a piece size edited here re-runs that drawing alone: it
prints the sizes and draws the seams in its sheet-2 sections.

The bond: each solid piece is turned to its hole in item 1 with the shop's
bonded slip-fit clearance (.0005-.003 on the diameter, the band MHA-CH-12 in
MHA-CH-13 and MHA-DT-31's seat print), inside LOCTITE 638's .25 mm gap.  The
holes are cut first, each to its own printed size; the piece is made last.
"""

from __future__ import annotations

import math

from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import angular_band_deg, drilled_oversize_mm, printed_deviations
import dt_cone_pivot_post_spec as post

MM_PER_IN = 25.4
UNIT = post.UNIT


def _limits(model: float, places: int) -> tuple[float, float]:
    """(min, max) an accepted size may show at its title-block grade."""
    lower, upper = printed_deviations(model, places, unit=UNIT)
    return model + lower, model + upper


# Diametral bond clearance of each piece in its hole, (least, greatest):
# .0005-.003 in, the slip fit ch_rocker_hub_fit.BOND_CLEARANCE and
# dt_crank_hub_geometry.SEAT_SLIP_CLEARANCE print.  The least lets the coated
# piece slide in by hand; the greatest keeps the finished crank boss and pads
# inside their sheet-1 bands (SLEEVE_OD_WINDOW, PLUG_OD_WINDOW below) and the
# film far inside LOCTITE 638's gap.
BOND_CLEARANCE = (0.0127, 0.0762)
LOCTITE_638_GAP_MAX = 0.25  # mm, Henkel TDS (May 2024): gap fill to 0.25 mm
if not 0.0 < BOND_CLEARANCE[0] < BOND_CLEARANCE[1] <= LOCTITE_638_GAP_MAX:
    raise AssertionError("the bond clearance leaves LOCTITE 638's gap")
BOND_COMPOUND = "LOCTITE 638"
BOND_CURE_HOURS = 24

# Item 1, the body: turned to the finished outside (sheet 1), then the
# cross-bore through the head on the crank axis and the two sockets on the
# cone bore axis.  The cross-bore prints three places (.857-.867), so the
# sleeve turned to it finishes at .854-.8665, inside sheet 1's Ø.86 boss.
CROSS_BORE_DIA = 0.862 * MM_PER_IN
CROSS_BORE_PLACES = 3
# The sockets: flat-floored, Ø.685 at three places, each floor .42 from the
# post axis along the cone bore axis (two places).  The floor leaves .84 of
# body between them for the cone shaft's middle bearing and keeps every
# socket web to the mounting holes over the .080 target (SOCKET_WEBS_WORST).
SOCKET_DIA = 0.685 * MM_PER_IN
SOCKET_PLACES = 3
SOCKET_FLOOR = 0.42 * MM_PER_IN
SOCKET_FLOOR_PLACES = 2
SOCKET_COUNT = 2

# Item 2, the crank sleeve: solid round, its Ø turned to the cross-bore
# (REF), 2.90 long as made against the finished 2.836, so both ends face
# clean after the cure: SLEEVE_END_STOCK_WORST.
SLEEVE_DIA_REF = post.CRANK_BOSS_DIA
SLEEVE_LENGTH = 2.90 * MM_PER_IN
SLEEVE_LENGTH_PLACES = 2

# Item 3, the pad plug (two off): solid round, its Ø turned to the socket
# (REF), .44 long as made; seated on its floor, its end stands past the
# .827 face at every limit: PLUG_END_STOCK_WORST.
PLUG_DIA_REF = post.CONE_BOSS_DIA
PLUG_LENGTH = 0.44 * MM_PER_IN
PLUG_LENGTH_PLACES = 2
PLUG_COUNT = 2

# The sockets' floor corners and each plug's seated end.  The title block
# alone would let a corner be R.040 and the end's break as little as a
# burr's, and a plug landing on that corner stands off its floor.  The floor
# corners print .020 X 45° MAX (owner ruling 2026-12-09, #4073: the Haas
# 03-0060's .020 x 45 deg corner chamfer finishes them; it was R.010 MAX)
# and the seated end a .030 x 45 deg chamfer (three places, so .025 at its
# least, grown from .020 with the corner so it keeps its .005 over it): a
# chamfer whose leg is longer than the corner's leg clears the whole corner,
# so the plug's end face lands on the flat floor.
SOCKET_FLOOR_CORNER_CHAMFER_MAX = 0.020 * MM_PER_IN
PLUG_SEAT_CHAMFER = 0.030 * MM_PER_IN
PLUG_SEAT_CHAMFER_PLACES = 3
if not _limits(PLUG_SEAT_CHAMFER, PLUG_SEAT_CHAMFER_PLACES)[0] > SOCKET_FLOOR_CORNER_CHAMFER_MAX:
    raise AssertionError("the plug's seated-end chamfer meets the socket's floor chamfer")

# Each piece is made to its hole, so its finished Ø is the hole's limits
# less the clearance; both windows lie inside the finished boss's .XX band.
_CROSS_BORE_LIMITS = _limits(CROSS_BORE_DIA, CROSS_BORE_PLACES)
_SOCKET_LIMITS = _limits(SOCKET_DIA, SOCKET_PLACES)
SLEEVE_OD_WINDOW = (
    _CROSS_BORE_LIMITS[0] - BOND_CLEARANCE[1],
    _CROSS_BORE_LIMITS[1] - BOND_CLEARANCE[0],
)
PLUG_OD_WINDOW = (
    _SOCKET_LIMITS[0] - BOND_CLEARANCE[1],
    _SOCKET_LIMITS[1] - BOND_CLEARANCE[0],
)
for _name, _window, _finished in (
    ("crank sleeve", SLEEVE_OD_WINDOW, _limits(post.CRANK_BOSS_DIA, 2)),
    ("pad plug", PLUG_OD_WINDOW, _limits(post.CONE_BOSS_DIA, 2)),
):
    if not _finished[0] <= _window[0] < _window[1] <= _finished[1]:
        raise AssertionError(f"the {_name} made to its hole leaves its sheet-1 band")

# Rule 17 at the printed limits.  The roof of head over the cross-bore: the
# top at its least, the crank axis at its highest (the cone axis at the top
# of its .XX band plus the whole +.014 spacing band) and the cross-bore at
# its largest printed size.  Between the .060 floor and the .080 target, so
# the sheet states it (rule 20; advisory).  It prints the owner-ruled
# WALL .065 MIN (owner ruling 2026-12-02, Q43a (i)), read on the study's
# basis of the largest sleeve sheet 1 allows plus the bond's greatest
# clearance; the printed cross-bore leaves .068, so the ruled value never
# overstates the minimum.
_CRANK_AXIS_Y_MAX = (
    post.CRANK_BORE_HEIGHT
    + post.JOURNAL_AXIS_HEIGHT_TOLERANCE_MM
    + post.CRANK_ABOVE_CONE_BAND[0]
)
ROOF_WALL_WORST = (
    _limits(post.BLOCK_HEIGHT, 2)[0] - _CRANK_AXIS_Y_MAX - _CROSS_BORE_LIMITS[1] / 2.0
)
ROOF_WALL_MIN = 0.065 * MM_PER_IN
if not WALL_FLOOR_MM <= ROOF_WALL_MIN <= ROOF_WALL_WORST < WALL_TARGET_MM:
    raise AssertionError("the roof over the crank sleeve is no longer a stated shortfall")
ROOF_WALL_NOTE = f"WALL .{round(ROOF_WALL_MIN / MM_PER_IN * 1000):03d} MIN"

# Stock left on each piece for the facing cuts after the cure, at the
# printed limits.  The sleeve: its least length against the finished
# face-to-face's greatest.  The plug: seated on its floor at the floor's
# least distance, its least length, against the .827 face's greatest.
SLEEVE_END_STOCK_WORST = (
    _limits(SLEEVE_LENGTH, SLEEVE_LENGTH_PLACES)[0]
    - _limits(post.CRANK_BOSS_LENGTH, 3)[1]
)
PLUG_END_STOCK_WORST = (
    _limits(SOCKET_FLOOR, SOCKET_FLOOR_PLACES)[0]
    + _limits(PLUG_LENGTH, PLUG_LENGTH_PLACES)[0]
    - _limits(post.CONE_BOSS_NORTH_STATION, 3)[1]
)
for _name, _stock in (("crank sleeve", SLEEVE_END_STOCK_WORST), ("pad plug", PLUG_END_STOCK_WORST)):
    if _stock <= 0.0:
        raise AssertionError(f"the {_name} as made does not reach its finished face")

# Each socket's web to the nearer mounting hole, at the printed limits: in
# the cone axis's horizontal plane (where the socket is widest) from the
# drilled hole's largest radius to the socket's flat-floored outline, the
# holes at their least station and the cone axis turned by the title
# block's angular band either way.
_HOLE_R_MAX = (post.ATTACHMENT_THRU_DIA + drilled_oversize_mm(unit=UNIT)) / 2.0
_SOCKET_R_MAX = _SOCKET_LIMITS[1] / 2.0
_FLOOR_MIN = _limits(SOCKET_FLOOR, SOCKET_FLOOR_PLACES)[0]


def _socket_web(station: float, incline_deg: float) -> float:
    incline = math.radians(incline_deg)
    webs = []
    for side in (1.0, -1.0):
        # The hole's centre in the cone axis's (along, across) coordinates.
        along = side * station * math.sin(incline)
        across = side * station * math.cos(incline)
        for end in (1.0, -1.0):
            nearest_along = end * max(end * along, _FLOOR_MIN)
            nearest_across = max(-_SOCKET_R_MAX, min(_SOCKET_R_MAX, across))
            webs.append(
                math.hypot(along - nearest_along, across - nearest_across) - _HOLE_R_MAX
            )
    return min(webs)


SOCKET_WEBS_WORST = {
    f"incline {sign:+.0f} deg": _socket_web(
        _limits(post.ATTACHMENT_X, 2)[0], post.INCLINE_DEG + sign * angular_band_deg(unit=UNIT)
    )
    for sign in (1.0, -1.0)
}
for _name, _web in SOCKET_WEBS_WORST.items():
    if _web < WALL_TARGET_MM:
        raise AssertionError(f"a pad socket leaves {_web:.3f} mm to a mounting hole ({_name})")

# The joints' seams as the sheet-2 sections draw them (model mm,
# part frame).  Each seam is its hole's wall in item 1 (the piece fills it
# within the bond clearance), so the sections dimension the holes across
# their seams.
#
# Crank sleeve, on the horizontal plane through the crank axis: two lines
# along the crank axis (model z) at x = +/- the cross-bore's radius, each
# running across the head from rim to rim and broken where a mounting hole
# cuts through the seam.
SLEEVE_SEAM_X = CROSS_BORE_DIA / 2.0
SLEEVE_SEAM_HALF_SPAN = math.sqrt((post.HEAD_DIA / 2.0) ** 2 - SLEEVE_SEAM_X**2)
SLEEVE_SEAM_HOLE_HALF_GAP = math.sqrt(
    (post.ATTACHMENT_THRU_DIA / 2.0) ** 2 - (post.ATTACHMENT_X - SLEEVE_SEAM_X) ** 2
)
# Pad plugs, on the horizontal plane through the cone axis: each socket's two
# walls along the cone axis at +/- the socket's radius, from the floor out to
# the body's rim, and the floor from the journal bore out to each wall.
PLUG_SEAM_ACROSS = SOCKET_DIA / 2.0
PLUG_SEAM_RIM_ALONG = math.sqrt((post.BODY_DIA / 2.0) ** 2 - PLUG_SEAM_ACROSS**2)
PLUG_SEAM_BORE_ACROSS = post.BORE_DIA / 2.0
if not 0.0 < SLEEVE_SEAM_HOLE_HALF_GAP < SLEEVE_SEAM_HALF_SPAN:
    raise AssertionError("the sleeve seam no longer meets the mounting holes inside the head")
if not SOCKET_FLOOR < PLUG_SEAM_RIM_ALONG:
    raise AssertionError("the socket floor lies outside the body")


def sleeve_seam_segments() -> tuple[tuple[tuple[float, float], tuple[float, float]], ...]:
    """The sleeve seam's four segments as (x, z) model-mm end pairs."""
    segments = []
    for x in (-SLEEVE_SEAM_X, SLEEVE_SEAM_X):
        for z0, z1 in (
            (-SLEEVE_SEAM_HALF_SPAN, -SLEEVE_SEAM_HOLE_HALF_GAP),
            (SLEEVE_SEAM_HOLE_HALF_GAP, SLEEVE_SEAM_HALF_SPAN),
        ):
            segments.append(((x, z0), (x, z1)))
    return tuple(segments)


def plug_seam_segments() -> tuple[tuple[tuple[float, float], tuple[float, float]], ...]:
    """The two sockets' walls and floors as (x, z) model-mm end pairs."""
    incline = math.radians(post.INCLINE_DEG)
    along = (math.sin(incline), math.cos(incline))
    across = (math.cos(incline), -math.sin(incline))

    def point(s: float, t: float) -> tuple[float, float]:
        return (s * along[0] + t * across[0], s * along[1] + t * across[1])

    segments = []
    for end in (1.0, -1.0):
        floor = end * SOCKET_FLOOR
        rim = end * PLUG_SEAM_RIM_ALONG
        for side in (1.0, -1.0):
            segments.append((point(floor, side * PLUG_SEAM_ACROSS), point(rim, side * PLUG_SEAM_ACROSS)))
            segments.append(
                (point(floor, side * PLUG_SEAM_BORE_ACROSS), point(floor, side * PLUG_SEAM_ACROSS))
            )
    return tuple(segments)

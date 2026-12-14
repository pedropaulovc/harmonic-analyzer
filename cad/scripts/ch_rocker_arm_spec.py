r"""Dimensional contract shared by ``build_ch_rocker_arm.py`` and
``draw_ch_rocker_arm.py``.

Pure data with no SolidWorks/COM imports (see ``dt_crank_arm_spec`` for the
build-graph split). Holds nominal geometry (book ch. 14) and derived spans for
drawing view math. ``test_ch_rocker_arm_drawing.py`` verifies offline that
part marks and drawing keeps both match ``ch_rocker_arm_notes.DRAWING_DIMENSIONS``.

Issue #290: the sheet prints decimal inch (``drawing_unit: in``). Lengths stay
in physical millimetres, each fabricated value the exact decimal of its printed
inch value; the arc system and pivot-to-edge height stay exact as kinematic
closures. Hub length is a toleranced size (.278 +/-.002), independent of the
station pitch (#3114).
"""

from __future__ import annotations

import math

from _hole_spec import HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import drilled_oversize_mm, printed_band_mm
import _rocker_interface
from _surface_finish import SurfaceFinishControl

UNIT = "in"


def inch_text(value_mm: float, places: int) -> str:
    """``value_mm`` as decimal-inch print text: ``.098``, ``31.496``."""
    text = f"{value_mm / 25.4:.{places}f}"
    return text[1:] if text.startswith("0.") else text


# Nominal geometry (DIMENSIONS.md "Chapter 14"). Must match
# build_ch_rocker_arm.py (checked by test_ch_rocker_arm_drawing.py).
# Plate thickness, Z (p.27 callout 2.5 mm), finished from 1/8 in flat.
ARM_THICKNESS = 2.4892  # .098
# Milled strap faces either side of the integral hub, micrometer-checked
# (process plan op 20), printed 3-place natively on the strap's thickness
# (Main ruling 2026-10, option b): each inter-arm gap holds one tine of each
# neighbouring rod fork (sh_vn_pivot_pin_rod_spec.joint_budget).
ARM_THICKNESS_BAND = (0.0254, -0.0254)  # (upper, lower) deviations, +/-.001
# The book outline (ch. 30 back view): an 11.5" top arc on R800, a 10.5"
# bottom arc on R816, and a .22 tip land square to the top edge at each end.
BOOK_TOP_ARC_LEN = 292.1
BOOK_BOT_ARC_LEN = 266.7
BOOK_TIP_FACE = 5.588
# The pivot bore runs on the .250 pivot shaft MHA-CH-05: drilled F (.257) at
# the title block's DRILLED HOLES row (owner ruling 2026-11-24, fit audit
# question 1: all 44 bores on the two 1/4 in shafts are F-drilled, no reamer).
PIVOT_HOLE_SPEC = HoleSpec("drilled_letter", "F")
PIVOT_HOLE_DIA = blind_cut_dia_mm(PIVOT_HOLE_SPEC)  # .257
ROD_HOLE_SPEC = HoleSpec("drilled_number", "#47")
# Two photo-matched low through reference holes flanking the pivot hub
# (owner ruling 2026-12-13, #4540 / PR #4549 Option A, ch14 page002_img01/02):
# same #47 drill (Ø.0785 = 1.9939 mm) as ROD_HOLE_SPEC, symmetric on the two-
# place inch grid at X = +/-1.00 in (+/-25.4 mm), Y = .11 in (2.794 mm) below
# the pivot axis (~4.55 mm / 28.5% up from R_BOTTOM).
REF_HOLE_SPEC = ROD_HOLE_SPEC
REF_HOLE_DIA = blind_cut_dia_mm(REF_HOLE_SPEC)
REF_HOLE_X = 25.4  # 1.00 in each side of pivot axis
REF_HOLE_BELOW_PIVOT = 2.794  # .11 in below pivot axis
REF_HOLE_Y = _rocker_interface.PIVOT_MID_Y - REF_HOLE_BELOW_PIVOT  # 5.206 mm

# drawing-guidelines.md rule 6: no surface carries a roughness symbol. The
# pivot bore only rocks a few degrees against one side of its clearance, so
# it takes none (owner ruling 2026-11-24, fit audit question 1: the 63
# microinch symbol comes off the 40 pivots).
SURFACE_FINISHES: tuple[SurfaceFinishControl, ...] = ()

# Derived spans (mirror build_ch_rocker_arm).
R_TOP = _rocker_interface.CURVE_RADIUS


def _mid_zone_outline() -> tuple[float, float, float]:
    """(top arc length, bottom arc length, tip land) of the mid-zone outline.

    Owner ruling 2026-11-08 (Pedro), #2144 item 10.3: the nominal is the book
    outline with every edge moved to the middle of its former one-sided zone
    (_rocker_interface.PROFILE_MID_ZONE_SHIFT): the top arc outward, the lower
    outline (bottom arc, tapers and tip lands) into the material, each along
    its own normal. The land stays radial to the shared centre, through the
    offset land's top end (0.018 deg off parallel, under 0.002 over its
    length); its foot is on the offset taper, and the taper's foot is on the
    mid-zone bottom arc. Arc-centre frame, +Y up, the arm below the centre.
    """
    shift = _rocker_interface.PROFILE_MID_ZONE_SHIFT
    r_top0, r_bot0 = _rocker_interface.BOOK_TOP_RADIUS, _rocker_interface.BOOK_BOTTOM_RADIUS
    r_top, r_bot = R_TOP, _rocker_interface.R_BOTTOM
    a_top = BOOK_TOP_ARC_LEN / 2.0 / r_top0
    a_bot = BOOK_BOT_ARC_LEN / 2.0 / r_bot0
    top0 = (r_top0 * math.sin(a_top), -r_top0 * math.cos(a_top))
    tip0 = (top0[0] + BOOK_TIP_FACE * math.sin(a_top), top0[1] - BOOK_TIP_FACE * math.cos(a_top))
    bot0 = (r_bot0 * math.sin(a_bot), -r_bot0 * math.cos(a_bot))
    middle = (0.0, -(r_top0 + r_bot0) / 2.0)

    def inward(start: tuple[float, float], end: tuple[float, float]) -> tuple[float, float]:
        dx, dy = end[0] - start[0], end[1] - start[1]
        n = (-dy / math.hypot(dx, dy), dx / math.hypot(dx, dy))
        side = (middle[0] - start[0]) * n[0] + (middle[1] - start[1]) * n[1]
        return n if side > 0.0 else (-n[0], -n[1])

    def on_circle(p: tuple[float, float], d: tuple[float, float], radius: float) -> float:
        """Line parameter of ``p + s d`` on the circle, the root nearest ``p``."""
        a = d[0] ** 2 + d[1] ** 2
        b = 2.0 * (p[0] * d[0] + p[1] * d[1])
        root = math.sqrt(b * b - 4.0 * a * (p[0] ** 2 + p[1] ** 2 - radius**2))
        return min(((-b + root) / (2.0 * a), (-b - root) / (2.0 * a)), key=abs)

    def crossing(
        p: tuple[float, float], d: tuple[float, float], q: tuple[float, float], e: tuple[float, float]
    ) -> float:
        return ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / (d[0] * e[1] - d[1] * e[0])

    land_in, taper_in = inward(top0, tip0), inward(tip0, bot0)
    land_p = (top0[0] + shift * land_in[0], top0[1] + shift * land_in[1])
    land_d = (tip0[0] - top0[0], tip0[1] - top0[1])
    taper_p = (tip0[0] + shift * taper_in[0], tip0[1] + shift * taper_in[1])
    taper_d = (bot0[0] - tip0[0], bot0[1] - tip0[1])
    s = on_circle(land_p, land_d, r_top)
    top = (land_p[0] + s * land_d[0], land_p[1] + s * land_d[1])
    a_top_mid = math.atan2(top[0], -top[1])
    radial = (math.sin(a_top_mid), -math.cos(a_top_mid))
    tip_face = crossing(top, radial, taper_p, taper_d)
    t = on_circle(taper_p, taper_d, r_bot)
    bot = (taper_p[0] + t * taper_d[0], taper_p[1] + t * taper_d[1])
    a_bot_mid = math.atan2(bot[0], -bot[1])
    return 2.0 * r_top * a_top_mid, 2.0 * r_bot * a_bot_mid, tip_face


TOP_ARC_LEN, BOT_ARC_LEN, TIP_FACE = _mid_zone_outline()  # 291.499, 266.460, 5.705

_ALPHA_TOP = (TOP_ARC_LEN / 2.0) / R_TOP
_ALPHA_BOT = (BOT_ARC_LEN / 2.0) / _rocker_interface.R_BOTTOM
TOP_END_X = R_TOP * math.sin(_ALPHA_TOP)
TOP_END_Y = _rocker_interface.CENTER_Y - R_TOP * math.cos(_ALPHA_TOP)
BOT_END_X = _rocker_interface.R_BOTTOM * math.sin(_ALPHA_BOT)

# Rod tip: the top-arc endpoint pushed out along the radius by the tip face.
_RAD_X = TOP_END_X / R_TOP
ROD_TIP_X = TOP_END_X + TIP_FACE * _RAD_X  # widest half-span (~145.98)

# Marked-dimension contract and drawing prose live in ``ch_rocker_arm_notes``
# (codex #354) so drawing-only updates never rebuild importing assemblies.

# Top-edge height above pivot axis (on nominal mirror plane): controls where
# the amplitude-bar foot rides and keeps its cheeks clear of the hub at d = 0.
# Equal-bilateral zone about the mid-zone nominal (owner ruling 2026-11-08,
# #2144 item 10.3; matches the 2026-09-26 one-sided R800 band). Centre distance
# is REF and radius governs curvature only. With ch_amplitude_bar_spec's
# one-sided notch (BOTTOM_NOTCH_DEPTH_BAND), slack and error_budget.hook_displacement
# are pinned by test_rocker_bank_layout. Owned as a model dimension on
# build_ch_rocker_arm's hidden TopEdgeReference sketch (Codex #936
# PRRT_kwDOPHDy386mV3AO).
TOP_EDGE_ABOVE_PIVOT = _rocker_interface.CENTER_Y - _rocker_interface.PIVOT_MID_Y - R_TOP  # 8.254, .325
# Lower arc midpoint under pivot axis, ArmDepth below top edge.
BOTTOM_EDGE_BELOW_PIVOT = _rocker_interface.ARM_DEPTH - TOP_EDGE_ABOVE_PIVOT  # 7.746, .305


# Integral pivot hub (2026-09-02 photo re-derive, ch14 p.28 page002_img02 +
# ch17 p.40): round boss on both faces at pivot (no loose spacer bushings; hubs
# do not space the bank, #3114).
#
# OD floor covers largest bore plus bore-to-OD eccentricity (PR #1354, R9
# machinist review): Ø.004 position control (owner-approved 2026-10-19, RV-04)
# adds zone/2 radial eccentricity to rule 17's .060 floor on each side. Ø.400
# sits above that floor and below the amplitude-bar cheek ceiling at d = 0
# (channel_kinematics bar_bottom; pinned in test_rocker_bank_layout).
#
# Manufacturing GD&T zones in decimal inch (GEOMETRIC_TOLERANCES_MM derives mm).
# #47 rod-pin hole uses the shop's drilled-hole location row (+/-.005 -> Ø.014;
# error_budget.yaml rocker_rod_pin_radius books half; delegated ruling
# 2026-11-07 Main, no precedent, #2144 Q3-A; confirmed by owner ruling
# 2026-11-20 (#2351)).
GEOMETRIC_TOLERANCES_IN: dict[str, str] = {
    "rod-pin hole position": ".014",
    "strap position to hub": ".004",
    "hub OD position to bore": ".004",
    "top edge surface profile": ".020",
}
GEOMETRIC_TOLERANCES_MM: dict[str, float] = {
    name: float(zone) * 25.4 for name, zone in GEOMETRIC_TOLERANCES_IN.items()
}
# (upper, lower) on each edge's height off the pivot axis: the arc-system
# profile zone, equal-bilateral about the mid-zone nominal (owner ruling
# 2026-11-08, #2144 item 10.3). Upper is away from the pivot, outside the
# material, on both edges.
_PROFILE_HALF = GEOMETRIC_TOLERANCES_MM["top edge surface profile"] / 2.0
TOP_EDGE_BAND = (_PROFILE_HALF, -_PROFILE_HALF)
BOTTOM_EDGE_BAND = (_PROFILE_HALF, -_PROFILE_HALF)
# The bore's analysis band: the title block's DRILLED HOLES row (+.004/0),
# printed by the row, not on PivotDia.
PIVOT_HOLE_BAND = (drilled_oversize_mm(unit=UNIT), 0.0)  # (upper, lower)
RULE12_WALL_FLOOR = WALL_FLOOR_MM  # drawing-guidelines.md rule 17 (walls and webs)
# Authoritative diametral zone; the hub OD's position frame prints it.
HUB_COAXIALITY_DIA = GEOMETRIC_TOLERANCES_MM["hub OD position to bore"]
LINEAR_2PL = printed_band_mm(2, unit=UNIT)  # .XX +/-.01, the band the sheet prints
_HUB_FLOOR = (
    PIVOT_HOLE_DIA
    + PIVOT_HOLE_BAND[0]
    + 2.0 * (RULE12_WALL_FLOOR + HUB_COAXIALITY_DIA / 2.0)
    + LINEAR_2PL
)
HUB_DIA_MIN = math.ceil(round(_HUB_FLOOR * 100.0, 9)) / 100.0  # 10.04
HUB_DIA = 10.16  # .400
if HUB_DIA < HUB_DIA_MIN:
    raise AssertionError(
        f"hub Ø{inch_text(HUB_DIA, 3)} is under its drawing-guidelines.md rule 17 (walls and webs) "
        f"wall floor Ø{inch_text(HUB_DIA_MIN, 3)}"
    )
# The hub is shorter than the station pitch, so the arms float on the pivot
# shaft and each is located along the bank by its own connecting rod (owner
# ruling 2026-11-18, #3114; rocker_bank_layout): the rod's ring slides in its
# cam slot and its fork carries the strap. A hub does not space the stations.
# It only bounds how close two neighbours can come, which is what the forks
# and the amplitude bars between them need (sh_vn_pivot_pin_rod_spec,
# ch_channel_assembly_spec.bar_gap_budget), and its top limit keeps the end
# arms off the bracket ears and leaves every rod its float
# (test_channel_axial_budget).
HUB_LENGTH = 7.0612  # .278
HUB_LENGTH_BAND = (0.0508, -0.0508)  # +/-.002; (upper, lower) deviations
HUB_LENGTH_MIN = HUB_LENGTH + HUB_LENGTH_BAND[1]
HUB_LENGTH_MAX = HUB_LENGTH + HUB_LENGTH_BAND[0]
# The strap symmetric to the hub within this (total; #948 ruling R, PR #1292):
# the rod's fork carries the strap and the hub's end faces bound the arm's
# approach to its neighbours, so both are measured from the hub's mid-plane.
# The sheet prints it as a position zone on the strap width to datum G, the
# hub's -Z end face, at a BASIC to the strap mid-plane.
# Owner ruling 2026-10-19 retains this frame and datum scheme (RV-05).
STRAP_HUB_SYMMETRY = GEOMETRIC_TOLERANCES_MM["strap position to hub"]
# The hub-to-strap root fillet (drawing-guidelines rule 16), printed as the
# single limit "R.008 MAX" (Opus #1020 r2 C2). The MHA-CH-01 foot cheeks pass
# over the hub at d = 0 and the bar floats axially in its foot notch, so a
# cheek can run on the strap face, where the fillet stands its full radius
# proud of the hub wall: the radius is capped by the cheeks' radial air over
# the hub (test_rocker_bank_layout pins the worst case).
HUB_ROOT_RADIUS_MAX = 0.2032  # .008

# Verify both photo-matched low reference holes stay well clear of the bottom
# arc (rule 17 target wall) and the pivot hub + root fillet at printed limits.
_REF_HOLE_RADIAL = math.hypot(REF_HOLE_X, _rocker_interface.CENTER_Y - REF_HOLE_Y)
_REF_HOLE_ABOVE_BOTTOM = _rocker_interface.R_BOTTOM - _REF_HOLE_RADIAL
_REF_HOLE_WALL_WORST = (
    _REF_HOLE_ABOVE_BOTTOM
    - (REF_HOLE_DIA + drilled_oversize_mm(unit=UNIT)) / 2.0
    - LINEAR_2PL
    - _PROFILE_HALF
)
if _REF_HOLE_WALL_WORST < WALL_TARGET_MM:
    raise AssertionError(
        f"ref hole worst-case bottom wall {_REF_HOLE_WALL_WORST:.3f} mm "
        f"is under WALL_TARGET_MM ({WALL_TARGET_MM:.3f} mm)"
    )
_REF_HOLE_HUB_CLEAR = (
    math.hypot(REF_HOLE_X, REF_HOLE_BELOW_PIVOT)
    - HUB_DIA / 2.0
    - HUB_ROOT_RADIUS_MAX
    - REF_HOLE_DIA / 2.0
)
if _REF_HOLE_HUB_CLEAR <= 10.0:
    raise AssertionError(
        f"ref hole hub clearance {_REF_HOLE_HUB_CLEAR:.3f} mm is unexpectedly small"
    )

r"""Geometry-only contract for the pinion return leaf spring (MHA-DT-24).

The drive-train assembly imports this module directly so drawing-note edits do
not re-key assembly recipes.

Re-derived 2026-09-24 (swing, handoff dt-pinion-spring-rederive-20260924):
ch25 img01 shows the drum side (east) on image-left, so the mounting screw sits
outboard east of the back strap and the blade leans in toward the strap,
bearing on the east flank about 5 mm below the arbor (img04).

Part-local frame: +x is machine east (assembly places the part with Ry(180)),
+y is up, y = 0 is the base top. The sketch path is the inside surface of the
formed strip (foot top face and blade east face); material lies outside it
(under the foot, west of the blade), making the blade's west face the contact
face.
"""

from __future__ import annotations

import itertools
import math

from _hole_spec import HoleSpec, blind_cut_dia_mm
from _printed_tolerance import drilled_oversize_mm, printed_band_mm
from _title_block_units import LENGTH_UNITS
from dt_pinion_pivot_block_geometry import BORE_UP
from dt_pinion_spring_section import (
    PAD_WIDTH,
    PAD_WIDTH_PLACES as PAD_WIDTH_PLACES,
    SCREW_EAST_OF_PIVOT,
    THICK,
    UNIT,
    WIDTH,
    WIDTH_PLACES as WIDTH_PLACES,
)
from pinion_rig_park_geometry import STRAP_LEAN_DEG

# Strap the blade bears on (asserted equal in the drive train).
STRAP_HALF_WIDTH = 7.5

# Local frame origin; the assembly translates this pivot onto the strap pivot.
PIVOT_LX = -7.88
PIVOT_LY = BORE_UP

# Minimum inside bend radius (#859 ruling 4, Main 2026-09-25). No 17-7 PH
# bulletin publishes one for Condition C (ATI 17-7 TDS; Cleveland-Cliffs
# 17-7 PH 07/2024; ASTM A693-02 Table 6 covers solution-treated only). Using
# NASA SP-5089 (1968) Table XXXI ("Design standard bend radii used for brake
# forming", 17-7 PH STA, 0.012-0.016 in sheet: R 0.13 in) as a proxy. Because
# Condition C is less ductile (A693-02 Table 5: 1% min elongation vs 3-5% STA),
# the bend trial in cad/docs/tolerance-policy.md is required before release.
MIN_INSIDE_BEND_R = 0.13 * 25.4  # 3.302
R_BEND = MIN_INSIDE_BEND_R
R_KINK = MIN_INSIDE_BEND_R  # crest
KINK_DEG = 25.0  # flick turns back east above the crest
FLAT_LEN = 2.032  # .08 (#290: the flick past the contact sets no preload)
FOOT_Y = THICK  # the foot's top face (the path); its underside is the base top

# Contact (img04): the crest bears on the straight east flank 23.0 up the strap
# from the pivot, 5.0 below the arbor.  The model's parked pose keeps 0.15 of
# air there (no exact tangency: the cam's PR5 lesson); physically the crest is
# on the flank, pressed by the preset below.
CONTACT_T = 23.0
PARKED_AIR = 0.15

# Screw-down pad: #4 clearance with end and side webs >= .080 target at printed
# .XX worst case (test_dt_pinion_spring_drawing). O5 (Main, 2026-09-24, option
# c): screw sits 20.0 east of the pivot axis (12.5 east of the flank). Ruling 4
# sets FOOT_FLAT to zero so the bend starts at the pad edge; with the raised
# pivot the blade stays inside O5's 9-13 deg flank-angle band. #290 snaps the
# hole station from the free end to .18 while keeping 5.0 from hole axis to
# bend tangent.
HOLE_SPEC = HoleSpec("clearance", "#4")
HOLE_DIA = blind_cut_dia_mm(HOLE_SPEC)
HOLE_FROM_END = 4.572  # .18
PAD_LEN = HOLE_FROM_END + 5.0
PAD_LEN_PLACES = 2  # PadLen prints .XX (dt_pinion_spring_spec), from the hole axis
FOOT_FLAT = 0.0
FOOT_LEN = PAD_LEN + FOOT_FLAT  # free end to the bend tangent
# Bend relief (machinist review and Codex, PR #1675): the pad's wing beside the
# strip stops short of the bend, and its inside corner takes an R PAD_RELIEF_R
# MAX round, so even with the wing at its longest and the bend tangent at its
# nearest (FootLen's low limit) neither the wing nor the round's tangent end
# reaches the bend.  That clearance, against the hole's web to the wing's
# corner, sets the wing.  Both are measured from the hole's axis (the screw,
# which fixes the foot), so the hole's own location band never enters the
# chain: at .XX the web clears rule 17's target without a tight band.
PAD_RELIEF_R = 0.254  # .010, a single MAX limit
PAD_RELIEF_PLACES = 3
# #859 option (iv): the pad is flush with the strip's aft edge and widens
# forward only (pinion_rig_layout).  Placed Ry(180), the part's local +z
# runs machine -z (forward), so the pad's centre, and the hole's, stand
# PAD_Z local +z of the strip's mid-plane.
PAD_Z = (PAD_WIDTH - WIDTH) / 2.0

# Spring rate and preset, 17-7 PH Condition C (#859 ruling 4). Modeled in its
# installed, parked shape (O2); the maker forms the free shape with the blade
# turned PRESET_DEG further toward the strap about the bend center so the free
# crest stands PRESET into the parked flank.
# E = 200 GPa (29.0e3 ksi), aged-condition value (Cleveland-Cliffs 17-7 PH
# 07/2024 Table 7 for TH 1050 / RH 950; Armco 17-7 PH 10/2022 static CH 900);
# neither bulletin lists Condition C.
MODULUS_MPA = 200_000.0
# Hand-formed profile band (Main's r6 ruling (c)), printed as
# dt_pinion_spring_spec.FORMED_TOLERANCE_MM. Drive train checks preload at the
# low end and stress at the high end, each at its stock corner.
FORMED_BAND_MM = 0.508  # +/-.020
# Pad hole location prints .XX (sheet dimensions on blank edges).
HOLE_PLACES = 2
# Bend, free kink, and wing are baselined from the hole axis (fixed by the
# screw), so the hole's .XX offset from the free end does not move them.
FOOT_FROM_HOLE = FOOT_LEN - HOLE_FROM_END  # the hole axis to the bend tangent
_WING_CLEAR_OF_BEND = (
    FOOT_FROM_HOLE
    - FORMED_BAND_MM
    - printed_band_mm(PAD_LEN_PLACES, unit=UNIT)
    - PAD_RELIEF_R
)
# Hole axis to the wing's straight edge (PadLen): the longest on PadLen's
# printed grid whose round still ends at or before the nearest bend tangent.
_PAD_LEN_STEP = LENGTH_UNITS[UNIT] / 10**PAD_LEN_PLACES
PAD_WING_FROM_HOLE = round(
    math.floor(_WING_CLEAR_OF_BEND / _PAD_LEN_STEP + 1e-9) * _PAD_LEN_STEP, 9
)
PAD_WING_LEN = HOLE_FROM_END + PAD_WING_FROM_HOLE  # the free end to that edge


def pad_hole_webs() -> dict[str, float]:
    """Hole webs at printed worst case: to pad sides and free end, and to the
    wing's inside corner at relief limits (sharp or MAX round) with the wing
    short of the hole axis and the hole nearest the strip's forward edge
    (narrow strip, wide pad, hole near forward edge, all from aft edge)."""
    xx = printed_band_mm(HOLE_PLACES, unit=UNIT)
    pad_band = printed_band_mm(PAD_WIDTH_PLACES, unit=UNIT)
    radius = (HOLE_DIA + drilled_oversize_mm(unit=UNIT)) / 2.0
    across = PAD_WIDTH / 2.0  # hole from the pad's lower edge
    webs = {
        "near side": across - xx - radius,
        "far side": PAD_WIDTH - pad_band - (across + xx) - radius,
        "end": HOLE_FROM_END - xx - radius,
    }
    hole_along = 0.0  # PadLen runs from the hole's axis
    hole_from_aft = (PAD_WIDTH + pad_band) - (across - xx)
    hole_aft_of_strip_edge = (
        WIDTH - printed_band_mm(WIDTH_PLACES, unit=UNIT)
    ) - hole_from_aft
    for relief in (0.0, PAD_RELIEF_R):
        corner_along = (
            PAD_WING_FROM_HOLE - printed_band_mm(PAD_LEN_PLACES, unit=UNIT) + relief
        )
        corner_out = relief  # the round's centre, forward of the strip edge
        webs[f"toward the strip, R{relief:g}"] = (
            math.hypot(corner_along - hole_along, corner_out + hole_aft_of_strip_edge)
            - relief
            - radius
        )
    return webs


# The web the bend's clearance leaves between the hole and the wing's corner,
# printed on PadLen as a plain fact (rule 20), rounded down to the sheet's
# .XXX grid (.076: under the .080 target, over the .060 floor).
_WEB_STEP = LENGTH_UNITS[UNIT] / 1000.0
PAD_HOLE_WEB_MIN = round(
    math.floor(
        min(web for name, web in pad_hole_webs().items() if name.startswith("toward"))
        / _WEB_STEP
    )
    * _WEB_STEP,
    9,
)
# Design yield: ASTM A693-02 Table 5, Type 631 (S17700) cold rolled at mill
# (Condition C), 0.0015-0.050 in: 0.2% yield 175 ksi (1205 MPa) min, tensile
# 200 ksi min. The standard specifies yield directly, so ruling 1's tensile
# scaling does not apply. Optional CH 900 age (482 C, 1 h) is uncounted.
YIELD_MPA = 1205.0
# Raised-pivot design: the longer blade needs more free-form preset.  Owner
# ruling 2026-11-20 (#1037): "B", the option "Re-form the blade ≈0.64° less
# preset (8.2° → ≈7.56°): window centred at ±0.67 mm".  The pad's east-west
# window is centred on the foot hole's station, so the gage-leaf stop fits it.
# 7.52 is the preset that centres it (the drive train's own gates read 0.671
# east before the soft corner's 1.5x preload floor and 0.670 west before the
# stiff corner's 1.5 stress floor; 8.2 left 1.063 east and 0.280 west).
PRESET_DEG = 7.52

_LAM = math.radians(STRAP_LEAN_DEG)
STRAP_U = (math.sin(_LAM), math.cos(_LAM))  # up the strap axis
STRAP_N = (math.cos(_LAM), -math.sin(_LAM))  # east normal of the strap axis


def _add(p: tuple[float, float], v: tuple[float, float], s: float = 1.0):
    return (p[0] + s * v[0], p[1] + s * v[1])


def _cw(v: tuple[float, float], deg: float) -> tuple[float, float]:
    """``v`` turned clockwise (toward +x from +y) by ``deg``."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (v[0] * c + v[1] * s, -v[0] * s + v[1] * c)


_PIVOT = (PIVOT_LX, PIVOT_LY)
HOLE_X = PIVOT_LX + SCREW_EAST_OF_PIVOT
FOOT_END = (HOLE_X + HOLE_FROM_END, FOOT_Y)  # the free end, east
FOOT_TAN = (FOOT_END[0] - FOOT_LEN, FOOT_Y)  # the bend tangent, west
BEND_CX = FOOT_TAN[0]
BEND_CY = FOOT_Y + R_BEND

# The parked contact point on the crest's west (outer) face, and the crest
# centre east of it.
CREST = _add(_add(_PIVOT, STRAP_N, STRAP_HALF_WIDTH + PARKED_AIR), STRAP_U, CONTACT_T)
KINK_C = _add(CREST, STRAP_N, R_KINK + THICK)

# Blade lean: tangent to both inside radii (centers east of path). With W the
# blade's west normal, (bend center - crest center) . W = R_KINK - R_BEND;
# B = (-sin a, cos a) leans a deg west of vertical.
_DX, _DY = BEND_CX - KINK_C[0], BEND_CY - KINK_C[1]
_BLADE_A = math.atan2(_DY, _DX) + math.acos((R_BEND - R_KINK) / math.hypot(_DX, _DY))
BLADE_LEAN_DEG = math.degrees(_BLADE_A)  # west of vertical
BLADE_TO_FLANK_DEG = BLADE_LEAN_DEG + STRAP_LEAN_DEG
_B = (-math.sin(_BLADE_A), math.cos(_BLADE_A))  # up the blade
_W = (-math.cos(_BLADE_A), -math.sin(_BLADE_A))  # the blade's west normal
BEND_EXIT = _add((BEND_CX, BEND_CY), _W, R_BEND)
KINK_START = _add(KINK_C, _W, R_KINK)
_W_FLICK = _cw(_W, KINK_DEG)
_B_FLICK = _cw(_B, KINK_DEG)
KINK_EXIT = _add(KINK_C, _W_FLICK, R_KINK)
FLAT_TIP = _add(KINK_EXIT, _B_FLICK, FLAT_LEN)

BLADE_STRAIGHT_LEN = math.hypot(
    KINK_START[0] - BEND_EXIT[0], KINK_START[1] - BEND_EXIT[1]
)
_BEND_SWEEP = math.radians(90.0 - BLADE_LEAN_DEG)
PATH_LEN = (
    FOOT_LEN
    + R_BEND * _BEND_SWEEP
    + BLADE_STRAIGHT_LEN
    + R_KINK * math.radians(KINK_DEG)
    + FLAT_LEN
)
# Both arcs carry the wall on their convex side: each adds theta * T^2 / 2.
_ARC_SIDE = (math.radians(KINK_DEG) + _BEND_SWEEP) * (THICK / 2.0) * THICK
VOLUME = (PATH_LEN * THICK + _ARC_SIDE) * WIDTH
PAD_VOLUME = (PAD_WIDTH - WIDTH) * PAD_WING_LEN * THICK  # the wing beside the strip
# The relief round's spandrel in the wing's inside corner.
PAD_RELIEF_VOLUME = (1.0 - math.pi / 4.0) * PAD_RELIEF_R**2 * THICK

# Free (as-formed) profile: everything past the bend exit turned PRESET_DEG
# counter-clockwise (toward the strap) about the bend centre.
_BEND_C = (BEND_CX, BEND_CY)


def _free(p: tuple[float, float]) -> tuple[float, float]:
    v = _cw((p[0] - BEND_CX, p[1] - BEND_CY), -PRESET_DEG)
    return _add(_BEND_C, v)


FREE_BEND_EXIT = _free(BEND_EXIT)
FREE_KINK_START = _free(KINK_START)
FREE_KINK_C = _free(KINK_C)
FREE_KINK_EXIT = _free(KINK_EXIT)
FREE_FLAT_TIP = _free(FLAT_TIP)
# Kink prints as its included angle between blade and flat (machinist review,
# PR #1675): 180 - KINK_DEG, which SolidWorks measures between the two
# segments (spring r3/r7/r8 read 155 deg; SupplementaryAngle left it at 155).
# The two lines meet on the convex side, R_KINK / cos(KINK_DEG / 2) along the
# crest mid-normal. The sketch places dimension text down KINK_ANGLE_BISECTOR
# (acute wedge below the crossing); the print places the arc in the convex
# included wedge west of the crest about KINK_INCLUDED_BISECTOR. Both rotate
# by PRESET_DEG about the bend center for the free form.
KINK_INCLUDED_DEG = 180.0 - KINK_DEG
KINK_VERTEX = _add(
    KINK_C, _cw(_W, KINK_DEG / 2.0), R_KINK / math.cos(math.radians(KINK_DEG / 2.0))
)
KINK_ANGLE_BISECTOR = _cw((-_B[0], -_B[1]), KINK_DEG / 2.0)
KINK_INCLUDED_BISECTOR = _cw(_W, KINK_DEG / 2.0)
FREE_KINK_VERTEX = _free(KINK_VERTEX)
FREE_KINK_ANGLE_BISECTOR = _cw(KINK_ANGLE_BISECTOR, -PRESET_DEG)
FREE_KINK_INCLUDED_BISECTOR = _cw(KINK_INCLUDED_BISECTOR, -PRESET_DEG)
KINK_ANGLE_PLACES = 0
# How far the free crest's outer face stands into the parked flank, along the
# flank normal: the free crest circle's centre shift less the parked air. The
# parked contact point turned PRESET_DEG is no longer the face's nearest point
# to the flank; it would understate this by (R_KINK + THICK)(1 - cos PRESET_DEG),
# 0.032 mm at 7.52 degrees. formed_contact measures the same face.
PRESET = (
    (KINK_C[0] - FREE_KINK_C[0]) * STRAP_N[0]
    + (KINK_C[1] - FREE_KINK_C[1]) * STRAP_N[1]
    - PARKED_AIR
)

# Cantilever from the blade root (the bend exit) to the contact.
BLADE_ARM = (CREST[0] - BEND_EXIT[0]) * _B[0] + (CREST[1] - BEND_EXIT[1]) * _B[1]
RATE_N_PER_MM = MODULUS_MPA * WIDTH * THICK**3 / (4.0 * BLADE_ARM**3)


def contact_force(
    deflection_mm: float,
    thick: float = THICK,
    width: float = WIDTH,
    arm: float = BLADE_ARM,
) -> float:
    """Normal force (N) at the crest for a crest deflection (mm), for a strip
    of ``thick`` x ``width`` on a cantilever ``arm`` long (the nominal part by
    default)."""
    return MODULUS_MPA * width * thick**3 / (4.0 * arm**3) * deflection_mm


def root_stress(
    deflection_mm: float, thick: float = THICK, arm: float = BLADE_ARM
) -> float:
    """Bending stress (MPa) at the blade root for a crest deflection (mm)."""
    return 1.5 * MODULUS_MPA * thick * deflection_mm / arm**2


# The formed profile as the print holds it (Codex #859, PRRT_kwDOPHDy386mTao2):
# FootLen and the free kink start's FreeKinkH from the hole's axis (the screw),
# FreeKinkV from the foot's surface, BendR and KinkR each carry FORMED_BAND_MM
# on their own.  FlatLen and the kink angle shape the flick past the crest's
# contact point, so they move neither the contact nor the arm.  A corner is
# one sign per band.
FREE_KINK_H = HOLE_X - FREE_KINK_START[0]
FREE_KINK_V = FREE_KINK_START[1] - FOOT_END[1]
FORMED_CONTACT_BANDS = ("FootLen", "BendR", "FreeKinkH", "FreeKinkV", "KinkR")


def formed_contact(
    deviations: dict[str, float] | None = None, thick: float = THICK
) -> tuple[float, float, float]:
    """(penetration, arm, station) of a formed free profile, mm.

    ``deviations`` moves each named FORMED_CONTACT_BANDS dimension off its
    nominal.  The hole's axis is fixed (the pad screw); the bend starts
    FootLen west of it; the blade is the tangent from the free kink start to
    the bend circle; the crest's outer face is KinkR + ``thick`` round its
    centre.  Penetration is how far that face stands into the parked flank,
    arm runs from the bend exit to the contact along the blade, and station
    is the contact's distance up the strap from the pivot.
    """
    dev = {name: 0.0 for name in FORMED_CONTACT_BANDS}
    dev.update(deviations or {})
    r_bend = R_BEND + dev["BendR"]
    r_kink = R_KINK + dev["KinkR"]
    bend_c = (HOLE_X - (FOOT_FROM_HOLE + dev["FootLen"]), FOOT_Y + r_bend)
    kink_start = (
        HOLE_X - (FREE_KINK_H + dev["FreeKinkH"]),
        FOOT_END[1] + FREE_KINK_V + dev["FreeKinkV"],
    )
    dx, dy = bend_c[0] - kink_start[0], bend_c[1] - kink_start[1]
    lean = math.atan2(dy, dx) + math.acos(r_bend / math.hypot(dx, dy))
    up = (-math.sin(lean), math.cos(lean))
    west = (-math.cos(lean), -math.sin(lean))
    bend_exit = _add(bend_c, west, r_bend)
    kink_c = _add(kink_start, west, -r_kink)
    outer = r_kink + thick
    contact = _add(kink_c, STRAP_N, -outer)
    rel = (kink_c[0] - _PIVOT[0], kink_c[1] - _PIVOT[1])
    penetration = STRAP_HALF_WIDTH - (rel[0] * STRAP_N[0] + rel[1] * STRAP_N[1] - outer)
    arm = (contact[0] - bend_exit[0]) * up[0] + (contact[1] - bend_exit[1]) * up[1]
    station = (contact[0] - _PIVOT[0]) * STRAP_U[0] + (contact[1] - _PIVOT[1]) * STRAP_U[1]
    return penetration, arm, station


FORMED_CORNERS = tuple(
    dict(zip(FORMED_CONTACT_BANDS, (s * FORMED_BAND_MM for s in signs), strict=True))
    for signs in itertools.product((-1.0, 1.0), repeat=len(FORMED_CONTACT_BANDS))
)


# The contact normal (-N) must fall on the crest arc, between the blade's west
# normal and the flick's.
_CONTACT_ANGLE = math.atan2(-STRAP_N[1], -STRAP_N[0])
_ARC_FROM = math.atan2(_W[1], _W[0])
if not (
    math.radians(-KINK_DEG) - 1e-9
    <= (_CONTACT_ANGLE - _ARC_FROM + math.pi) % (2.0 * math.pi) - math.pi
    <= 1e-9
):
    raise AssertionError("the flank contact misses the crest arc")
if (KINK_START[0] - BEND_EXIT[0]) * _B[0] + (KINK_START[1] - BEND_EXIT[1]) * _B[
    1
] <= 0.0:
    raise AssertionError("the blade runs backwards between bend and crest")
if min(R_BEND, R_KINK) < MIN_INSIDE_BEND_R - 1e-9:
    raise AssertionError("an inside radius is tighter than the 17-7 PH minimum")

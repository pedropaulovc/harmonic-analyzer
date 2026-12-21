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
from sh_vn_fillister_screw_90280a108_spec import HEAD_DIA as FOOT_SCREW_HEAD_DIA

# Strap the blade bears on (asserted equal in the drive train).
STRAP_HALF_WIDTH = 7.5

# Local frame origin; the assembly translates this pivot onto the strap pivot.
PIVOT_LX = -7.88
PIVOT_LY = BORE_UP

# Inside bend radii: C26000 H02's published 90 deg minimum bend is R/t 0,
# across and along the rolling direction (Aurubis C26000 datasheet, as
# MHA-PD-14 cites), so the radius is free; both bends keep the .130 formed over
# the #2 drill's shank, so the outline is unchanged (#4712).
R_BEND = 0.13 * 25.4  # 3.302
R_KINK = R_BEND  # crest
KINK_DEG = 25.0  # flick turns back east above the crest
FLAT_LEN = 2.032  # .08 (#290: the flick past the contact sets no preload)
FOOT_Y = THICK  # the foot's top face (the path); its underside is the base top

# Contact (img04): the crest bears on the straight east flank about 5 mm below
# the arbor.  The historical 23.0 target anchored the FREE form (with 7.52 deg
# preset, #1037); re-deriving the installed solid at equal mid-surface developed
# length from that 52.319 mm FREE form (#3778, owner ruling 2026-12-12, Q3
# Option A) settles CONTACT_T below (~22.543) while keeping PARKED_AIR = 0.15
# of air there (no exact tangency: the cam's PR5 lesson).  Physically the crest
# is on the flank, pressed by PRESET below.
_FREE_REF_CONTACT_T = 23.0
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

# Spring rate and preset (#4712). Modeled in its installed, parked shape (O2);
# the maker forms the free shape with the blade turned PRESET_DEG further
# toward the strap about the bend center so the free crest stands PRESET into
# the parked flank, and the fitter sets it by hand at assembly (bends the
# blade until the cam pins stay on their cams through the swing; MHA-DT-00
# check 7A): a half-hard leaf that takes a slight set on its first swing
# settles to its working shape.
# E = 16,000 ksi (110.3 GPa), the C26000 H02 modulus MHA-PD-14 uses
# (pd_latch_hook_spec SHEET_E, McMaster-Carr 8859K86).
MODULUS_MPA = 110_316.112  # 16,000 ksi x 6.894757
# Hand-formed profile band (Main's r6 ruling (c)), printed as
# dt_pinion_spring_spec.FORMED_TOLERANCE_MM. The fit-up absorbs it: the drive
# train gates the nominal leaf and reports the band's stock corners as
# information (Main, 2026-12-20, #4712).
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
# Design yield: C26000 H02 minimum 0.2 % yield 290 MPa, ASTM B888 (Wieland M30
# datasheet), as pd_latch_hook_spec SHEET_YIELD_MIN["H02"]; the stock's ASTM
# B36 and the McMaster-Carr page rate none.
YIELD_MPA = 290.0
# Free-form preset (#4712): the historical _FREE_REF_CONTACT_T reference
# contact turned this much further toward the strap fixes the FREE form, and
# the installed solid is re-derived from it at equal mid-surface developed
# length (#3778, owner ruling 2026-12-12, Q3 Option A), so PRESET_DEG =
# FREE_BLADE_LEAN_DEG - BLADE_LEAN_DEG below (~1.47 deg).  The 17-7 leaf's
# 7.52 deg (#1037) would bend brass past yield; 2.25 deg gives the nominal
# leaf 2.2x the parked gravity moment and holds full swing at 1.2x under
# yield (drive train SPRING_PRELOAD_RATIO, SPRING_STRESS_SF), and stands the
# free leg's inside face .02 clear of the installed leg's outside face, so the
# sheet's FREE phantom reads apart from the solid (machinist review, #4715;
# 1.5 deg laid the two lines on top of each other).
_FREE_REF_PRESET_DEG = 2.25

_LAM = math.radians(STRAP_LEAN_DEG)
STRAP_U = (math.sin(_LAM), math.cos(_LAM))  # up the strap axis
STRAP_N = (math.cos(_LAM), -math.sin(_LAM))  # east normal of the strap axis


def _add(p: tuple[float, float], v: tuple[float, float], s: float = 1.0):
    return (p[0] + s * v[0], p[1] + s * v[1])


def _cw(v: tuple[float, float], deg: float) -> tuple[float, float]:
    """``v`` turned clockwise (toward +x from +y) by ``deg``."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (v[0] * c + v[1] * s, -v[0] * s + v[1] * c)


def _developed_length_mm(bend_sweep_rad: float, blade_straight_len: float) -> float:
    """Mid-surface developed strip length (mm) from pad end to free tip."""
    half_thick = THICK / 2.0
    return (
        FOOT_LEN
        + (R_BEND + half_thick) * bend_sweep_rad
        + blade_straight_len
        + (R_KINK + half_thick) * math.radians(KINK_DEG)
        + FLAT_LEN
    )


_PIVOT = (PIVOT_LX, PIVOT_LY)
HOLE_X = PIVOT_LX + SCREW_EAST_OF_PIVOT
FOOT_END = (HOLE_X + HOLE_FROM_END, FOOT_Y)  # the free end, east
FOOT_TAN = (FOOT_END[0] - FOOT_LEN, FOOT_Y)  # the bend tangent, west
BEND_CX = FOOT_TAN[0]
BEND_CY = FOOT_Y + R_BEND
_BEND_C = (BEND_CX, BEND_CY)

# Free (as-formed) profile, preserved from the #1037 owner ruling (52.319 mm
# mid-surface developed length; .522 / 1.444 FREE, 81.60 deg foot bend, 155 deg
# kink, R.130 radii, .08 flat).  Built from the historical 23.0 mm / 7.52 deg
# seed so it moves with PIVOT_LY and STRAP_LEAN_DEG without frozen coordinates.
_REF_CREST = _add(
    _add(_PIVOT, STRAP_N, STRAP_HALF_WIDTH + PARKED_AIR), STRAP_U, _FREE_REF_CONTACT_T
)
_REF_KINK_C = _add(_REF_CREST, STRAP_N, R_KINK + THICK)
_REF_DX, _REF_DY = BEND_CX - _REF_KINK_C[0], BEND_CY - _REF_KINK_C[1]
_REF_BLADE_A = math.atan2(_REF_DY, _REF_DX) + math.acos(
    (R_BEND - R_KINK) / math.hypot(_REF_DX, _REF_DY)
)
_REF_W = (-math.cos(_REF_BLADE_A), -math.sin(_REF_BLADE_A))
_REF_BEND_EXIT = _add(_BEND_C, _REF_W, R_BEND)
_REF_KINK_START = _add(_REF_KINK_C, _REF_W, R_KINK)

FREE_BLADE_STRAIGHT_LEN = math.hypot(
    _REF_KINK_START[0] - _REF_BEND_EXIT[0], _REF_KINK_START[1] - _REF_BEND_EXIT[1]
)
FREE_BLADE_LEAN_DEG = math.degrees(_REF_BLADE_A) + _FREE_REF_PRESET_DEG
_FREE_BLADE_A = math.radians(FREE_BLADE_LEAN_DEG)
_FREE_BEND_SWEEP = math.radians(90.0 - FREE_BLADE_LEAN_DEG)
_FREE_B = (-math.sin(_FREE_BLADE_A), math.cos(_FREE_BLADE_A))
_FREE_W = (-math.cos(_FREE_BLADE_A), -math.sin(_FREE_BLADE_A))
FREE_BEND_EXIT = _add(_BEND_C, _FREE_W, R_BEND)
FREE_KINK_START = _add(FREE_BEND_EXIT, _FREE_B, FREE_BLADE_STRAIGHT_LEN)
FREE_KINK_C = _add(FREE_KINK_START, _FREE_W, -R_KINK)
_FREE_W_FLICK = _cw(_FREE_W, KINK_DEG)
_FREE_B_FLICK = _cw(_FREE_B, KINK_DEG)
FREE_KINK_EXIT = _add(FREE_KINK_C, _FREE_W_FLICK, R_KINK)
FREE_FLAT_TIP = _add(FREE_KINK_EXIT, _FREE_B_FLICK, FLAT_LEN)
FREE_DEVELOPED_LENGTH = _developed_length_mm(
    _FREE_BEND_SWEEP, FREE_BLADE_STRAIGHT_LEN
)


def _installed_kink_center(blade_lean_rad: float) -> tuple[float, float]:
    """Installed crest center at ``blade_lean_rad`` with the strip conserving
    ``FREE_DEVELOPED_LENGTH`` along its mid-surface."""
    blade_len = FREE_BLADE_STRAIGHT_LEN - (R_BEND + THICK / 2.0) * (
        _FREE_BLADE_A - blade_lean_rad
    )
    up = (-math.sin(blade_lean_rad), math.cos(blade_lean_rad))
    west = (-math.cos(blade_lean_rad), -math.sin(blade_lean_rad))
    bend_exit = _add(_BEND_C, west, R_BEND)
    kink_start = _add(bend_exit, up, blade_len)
    return _add(kink_start, west, -R_KINK)


def _installed_parked_air(blade_lean_rad: float) -> float:
    """Signed east air (mm) from the parked strap flank to the installed crest
    outer face at ``blade_lean_rad``."""
    kink_c = _installed_kink_center(blade_lean_rad)
    rel = (kink_c[0] - _PIVOT[0], kink_c[1] - _PIVOT[1])
    return (
        rel[0] * STRAP_N[0]
        + rel[1] * STRAP_N[1]
        - (R_KINK + THICK)
        - STRAP_HALF_WIDTH
    )


def _solve_installed_blade_lean_rad() -> float:
    """Solve installed blade lean west of vertical (rad) so the installed solid
    conserves ``FREE_DEVELOPED_LENGTH`` and hovers ``PARKED_AIR`` off the
    parked strap east flank (#3778, owner ruling 2026-12-12, Q3 Option A)."""
    lo, hi = math.radians(-10.0), _FREE_BLADE_A
    if not (_installed_parked_air(lo) > PARKED_AIR > _installed_parked_air(hi)):
        raise AssertionError("installed parked-air root is not bracketed")
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if _installed_parked_air(mid) > PARKED_AIR:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


# Installed solid, re-derived from the FREE form at equal mid-surface developed
# length (#3778): wrapping the foot bend from _FREE_BEND_SWEEP to _BEND_SWEEP
# consumes (R_BEND + THICK / 2) * (_BEND_SWEEP - _FREE_BEND_SWEEP) of straight
# blade while keeping PARKED_AIR at the parked strap east flank.
_BLADE_A = _solve_installed_blade_lean_rad()
BLADE_LEAN_DEG = math.degrees(_BLADE_A)  # west of vertical
BLADE_TO_FLANK_DEG = BLADE_LEAN_DEG + STRAP_LEAN_DEG
PRESET_DEG = FREE_BLADE_LEAN_DEG - BLADE_LEAN_DEG
_BEND_SWEEP = math.radians(90.0 - BLADE_LEAN_DEG)
BLADE_STRAIGHT_LEN = FREE_BLADE_STRAIGHT_LEN - (R_BEND + THICK / 2.0) * (
    _BEND_SWEEP - _FREE_BEND_SWEEP
)
_B = (-math.sin(_BLADE_A), math.cos(_BLADE_A))  # up the blade
_W = (-math.cos(_BLADE_A), -math.sin(_BLADE_A))  # the blade's west normal
BEND_EXIT = _add(_BEND_C, _W, R_BEND)
KINK_START = _add(BEND_EXIT, _B, BLADE_STRAIGHT_LEN)
KINK_C = _add(KINK_START, _W, -R_KINK)
_W_FLICK = _cw(_W, KINK_DEG)
_B_FLICK = _cw(_B, KINK_DEG)
KINK_EXIT = _add(KINK_C, _W_FLICK, R_KINK)
FLAT_TIP = _add(KINK_EXIT, _B_FLICK, FLAT_LEN)

# The parked contact point on the crest's west (outer) face, and its station
# up the strap from the pivot.
CREST = _add(KINK_C, STRAP_N, -(R_KINK + THICK))
CONTACT_T = (CREST[0] - _PIVOT[0]) * STRAP_U[0] + (CREST[1] - _PIVOT[1]) * STRAP_U[1]

PATH_LEN = (
    FOOT_LEN
    + R_BEND * _BEND_SWEEP
    + BLADE_STRAIGHT_LEN
    + R_KINK * math.radians(KINK_DEG)
    + FLAT_LEN
)
INSTALLED_DEVELOPED_LENGTH = _developed_length_mm(_BEND_SWEEP, BLADE_STRAIGHT_LEN)
# Both arcs carry the wall on their convex side: each adds theta * T^2 / 2.
_ARC_SIDE = (math.radians(KINK_DEG) + _BEND_SWEEP) * (THICK / 2.0) * THICK
VOLUME = (PATH_LEN * THICK + _ARC_SIDE) * WIDTH
PAD_VOLUME = (PAD_WIDTH - WIDTH) * PAD_WING_LEN * THICK  # the wing beside the strip
# The relief round's spandrel in the wing's inside corner.
PAD_RELIEF_VOLUME = (1.0 - math.pi / 4.0) * PAD_RELIEF_R**2 * THICK

# Kink prints as its included angle between blade and flat (machinist review,
# PR #1675): 180 - KINK_DEG, which SolidWorks measures between the two
# segments (spring r3/r7/r8 read 155 deg; SupplementaryAngle left it at 155).
# The two lines meet on the convex side, R_KINK / cos(KINK_DEG / 2) along the
# crest mid-normal. The sketch places dimension text down KINK_ANGLE_BISECTOR
# (acute wedge below the crossing); the print places the arc in the convex
# included wedge west of the crest about KINK_INCLUDED_BISECTOR.
KINK_INCLUDED_DEG = 180.0 - KINK_DEG
_KINK_VERTEX_REACH = R_KINK / math.cos(math.radians(KINK_DEG / 2.0))
KINK_VERTEX = _add(KINK_C, _cw(_W, KINK_DEG / 2.0), _KINK_VERTEX_REACH)
KINK_ANGLE_BISECTOR = _cw((-_B[0], -_B[1]), KINK_DEG / 2.0)
KINK_INCLUDED_BISECTOR = _cw(_W, KINK_DEG / 2.0)
FREE_KINK_VERTEX = _add(FREE_KINK_C, _cw(_FREE_W, KINK_DEG / 2.0), _KINK_VERTEX_REACH)
FREE_KINK_ANGLE_BISECTOR = _cw((-_FREE_B[0], -_FREE_B[1]), KINK_DEG / 2.0)
FREE_KINK_INCLUDED_BISECTOR = _cw(_FREE_W, KINK_DEG / 2.0)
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

# Elastic leaf (#4712): Castigliano's integral of the bending moment along the
# mid-surface from the screw head's edge, where the pad is clamped, through
# the free foot, the foot bend and the blade to the crest, under a unit force
# along the flank normal through the parked contact.  The free foot carries
# the full moment and lifts off the base under load, so the leaf is softer,
# and less stressed for the swing's deflection, than a cantilever rooted at
# the bend exit (1.6x at this outline).
_CLAMP_X = HOLE_X - FOOT_SCREW_HEAD_DIA / 2.0
_SAMPLES = 400
_HALF_T = THICK / 2.0
_MID_PATH = (
    [
        (_CLAMP_X + (FOOT_TAN[0] - _CLAMP_X) * i / _SAMPLES, FOOT_Y - _HALF_T)
        for i in range(_SAMPLES)
    ]
    + [
        _add(
            _BEND_C,
            (math.cos(-math.pi / 2 - _BEND_SWEEP * i / _SAMPLES),
             math.sin(-math.pi / 2 - _BEND_SWEEP * i / _SAMPLES)),
            R_BEND + _HALF_T,
        )
        for i in range(_SAMPLES)
    ]
    + [
        _add(_add(BEND_EXIT, _B, BLADE_STRAIGHT_LEN * i / _SAMPLES), _W, _HALF_T)
        for i in range(_SAMPLES + 1)
    ]
)


def _moment_arm(p: tuple[float, float]) -> float:
    """Lever arm (mm) of the flank-normal contact force about ``p``."""
    return abs((p[0] - CREST[0]) * STRAP_N[1] - (p[1] - CREST[1]) * STRAP_N[0])


_SEGMENTS = list(zip(_MID_PATH, _MID_PATH[1:]))
LEAF_COMPLIANCE_MM3 = sum(  # integral of arm^2 ds
    _moment_arm(((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0)) ** 2
    * math.hypot(q[0] - p[0], q[1] - p[1])
    for p, q in _SEGMENTS
)
LEAF_MOMENT_ARM_MAX = max(_moment_arm(p) for p in _MID_PATH)  # at the clamp
# The straight blade from the as-formed root (the free bend's exit) to the
# contact: formed_contact's arm. A formed corner that lengthens it by d adds
# d to the peak lever and ((arm + d)^3 - arm^3) / 3 to the integral.
BLADE_ARM = (
    FREE_BLADE_STRAIGHT_LEN
    + (CREST[0] - KINK_START[0]) * _B[0]
    + (CREST[1] - KINK_START[1]) * _B[1]
)


def _compliance(arm: float) -> float:
    return LEAF_COMPLIANCE_MM3 + (arm**3 - BLADE_ARM**3) / 3.0


def contact_force(
    deflection_mm: float,
    thick: float = THICK,
    width: float = WIDTH,
    arm: float = BLADE_ARM,
) -> float:
    """Normal force (N) at the crest for a crest deflection (mm), for a strip
    of ``thick`` x ``width`` whose blade arm is ``arm`` (the nominal part by
    default)."""
    return MODULUS_MPA * width * thick**3 / 12.0 / _compliance(arm) * deflection_mm


def root_stress(
    deflection_mm: float, thick: float = THICK, arm: float = BLADE_ARM
) -> float:
    """Peak bending stress (MPa), at the screw head's edge, for a crest
    deflection (mm)."""
    lever = LEAF_MOMENT_ARM_MAX + arm - BLADE_ARM
    return MODULUS_MPA * thick / 2.0 * lever / _compliance(arm) * deflection_mm


RATE_N_PER_MM = contact_force(1.0)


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
if abs(INSTALLED_DEVELOPED_LENGTH - FREE_DEVELOPED_LENGTH) > 1e-9:
    raise AssertionError(
        "installed solid and FREE form mid-surface developed lengths diverge"
    )
if (
    abs(
        ((CREST[0] - _PIVOT[0]) * STRAP_N[0] + (CREST[1] - _PIVOT[1]) * STRAP_N[1])
        - (STRAP_HALF_WIDTH + PARKED_AIR)
    )
    > 1e-9
):
    raise AssertionError("installed crest missed PARKED_AIR off the parked flank")

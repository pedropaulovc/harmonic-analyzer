r"""Dimensional contract shared by ``build_sm_summing_lever.py`` and
``draw_sm_summing_lever.py``.

Pure data with no SolidWorks/COM imports (``stock_anchor_geom`` is pure
geometry). Models a green-iron casting: a +X coefficients plate carrying 20
channel-spring anchor taps, a solid pivot cylinder with hex knife-edge
trunnions, and a curved -X summation arm ending in the tapped counter-spring
anchor boss. Both purchased eyebolts thread directly into these taps (no
plain anchor bore). Values must match ``build_sm_summing_lever.py``.

Issue #290: the sheet prints decimal inch (``drawing_unit: in``). Lengths stay
in physical millimetres. Kinematic closures (knife ridge, spring stations and
pitch), spring seats, and cross-subsystem values keep their millimetre values
and print rounded; checks below use printed limits. Only R MAX limits
(knife-ridge round, rib blends) and the knife-edge side band use exact inch
values.
"""

from __future__ import annotations

import math

import _config
from _hole_spec import THREAD_MAJOR_MM, HoleSpec
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    angular_band_deg,
    inside_corner_radius_mm,
    printed_band_mm,
    printed_deviations,
)
from stock_anchor_geom import ANCHOR_9489T111, ANCHOR_9490T1


from _gtol_planar import PlanarFace
from _surface_finish import MACHINED_UM, SurfaceFinishControl

MM_PER_IN = 25.4
UNIT = drawing_unit("parts/sm-summing-lever", _config.parts("sm-summing-lever"))

# Nominal geometry (mm); plate/web centring per owner issue #2129.
PLATE_W = 1.75 * MM_PER_IN  # 44.45 coefficients-plate width (X)
# Owner ruling 4 (#1038, 2026-11-11): .300 pitch lengthens the tap row
# 134.07 -> 144.78 mm, extending the front (-Z) end .25 in while keeping rear
# (+Z, datum B), origin (installed SUMMING_Z), counter boss, and mid rib fixed.
# Every Z station references PLATE_Z_PLUS or PLATE_Z_MINUS, never a half length.
PLATE_Z_PLUS = 3.0 * MM_PER_IN  # +76.20 rear body end, datum B
PLATE_Z_MINUS = -3.25 * MM_PER_IN  # -82.55 front body end
PLATE_L = PLATE_Z_PLUS - PLATE_Z_MINUS  # 158.75 plate / pivot length (Z), 6.25
COEFFICIENT_T = 7.0  # uniform plate centred on the pivot/trunnion axis
COUNTER_WEB_T = COEFFICIENT_T  # negative-X web shares the plate's two faces
COEFFICIENT_TOP_Y = COEFFICIENT_T / 2.0  # +3.50 spring-anchor seats
COEFFICIENT_BOTTOM_Y = -COEFFICIENT_T / 2.0  # -3.50 plate underside
CYL_R = 0.5 * MM_PER_IN  # 12.70 pivot-cylinder radius
SUM_H = 3.0 * MM_PER_IN  # 76.20 summation reach (-X)
ANCHOR_R = 0.375 * MM_PER_IN  # 9.525 summation-anchor outer radius
ANCHOR_H = 0.75 * MM_PER_IN  # 19.05 summation-anchor boss height (Y)

# Hex knife-edge trunnion (vertex-up). Narrowed from 8.653 (118.6 deg) to 8.080
# (115.1 deg) so worst-case rock stays >= 5.0 deg inside the sm-knife-mount
# Ø.4985 bore (owner ruling 2026-11-23, tool audit Q13;
# build_sm_summing_assembly.KNIFE_FREE_ROCK_WORST_DEG). Width prints REF;
# vertex height prints .XXX at HEX_BAND. Keeps mm nominals (#290), printed at
# KNIFE_ENVELOPE_PLACES (.318 / .404 / .159).
HEX_W = 8.080
HEX_H = 10.268
KNIFE_ENVELOPE_PLACES = 3
# Title-block .XXX on HEX_H.
HEX_BAND = printed_band_mm(KNIFE_ENVELOPE_PLACES, unit=UNIT)
HEX_DEPTH = 21.717  # .855
# Included angle of the knife-edge ridge (the top vertex of the hexagon).
RIDGE_ANGLE_DEG = 2.0 * math.degrees(math.atan2(HEX_W / 2.0, HEX_H / 4.0))
# Each ridge is truncated by a small round (drawing-guidelines rule 16; owner
# ruling 2026-10-16: the user's ask timed out and the recommended option was
# auto-selected), modelled at its printed limit, R.004 MAX; HEX_H stays the
# theoretical sharp the print dimensions.  KNIFE_RIDGE_TANGENT_XY is the
# (x, y) of the round's +X tangent line on the upper-right face, the visible
# ridge edge the plan picks.
KNIFE_RIDGE_R = 0.1016  # .004
KNIFE_RIDGE_R_PLACES = 3
KNIFE_RIDGE_R_BAND = (0.0, -KNIFE_RIDGE_R)  # (upper, lower)
KNIFE_RIDGE_R_TOL_TYPE = 6  # swTolType_e.swTolMAX: prints "R.004 MAX"
_RIDGE_HALF = math.radians(RIDGE_ANGLE_DEG) / 2.0
_RIDGE_SETBACK = KNIFE_RIDGE_R / math.tan(_RIDGE_HALF)
KNIFE_RIDGE_TANGENT_XY = (
    _RIDGE_SETBACK * math.sin(_RIDGE_HALF),
    HEX_H / 2.0 - _RIDGE_SETBACK * math.cos(_RIDGE_HALF),
)
# Code review C09 (owner ruling T1, 2026-10-17): Detail D holds RIDGE_FROM_SIDE
# from each side face and KNIFE_FLANK_TO_SIDE_DEG on each upper flank (both
# stubs) so neither ridge position nor individual flank angle can drift;
# HexWidth prints as reference. Flank angle uses title-block ±1° (delegated
# ruling 2026-11-25 (Main), precedent: owner-approved fit policy 2026-11-24,
# drawing-simplicity-policy.md; updates T1 ±.5°, #2144 rulings.md D24): worst
# knife rock is 8.16° vs 5.0° floor (8.53° at ±.5°). Worst shoulder sits at
# KNIFE_SHOULDER_X_MAX and KNIFE_SHOULDER_DROP_MIN (flank KNIFE_FLANK_HALF_MAX_DEG
# off vertical). Edge is gray iron as machined, unhardened (#1611).
KNIFE_FLANK_TO_SIDE_DEG = round(180.0 - RIDGE_ANGLE_DEG / 2.0, 1)  # 122.4 printed
KNIFE_FLANK_TO_SIDE_TOL_DEG = angular_band_deg(unit=UNIT)  # the title block's ±1°
RIDGE_FROM_SIDE = HEX_W / 2.0  # 4.040 from each side face, printed .159
RIDGE_FROM_SIDE_TOL = 0.0508  # +/-.002
# The worst shoulder at the printed limit: .159 + .002 = .161 (4.0894).
KNIFE_SHOULDER_X_MAX = (
    RIDGE_FROM_SIDE
    + printed_deviations(
        RIDGE_FROM_SIDE,
        KNIFE_ENVELOPE_PLACES,
        (-RIDGE_FROM_SIDE_TOL, RIDGE_FROM_SIDE_TOL),
        unit=UNIT,
    )[1]
)
KNIFE_FLANK_HALF_MAX_DEG = 180.0 - (
    KNIFE_FLANK_TO_SIDE_DEG - KNIFE_FLANK_TO_SIDE_TOL_DEG
)
KNIFE_SHOULDER_DROP_MIN = KNIFE_SHOULDER_X_MAX / math.tan(
    math.radians(KNIFE_FLANK_HALF_MAX_DEG)
)
# Both stubs are one prism through the body (build_sm_summing_lever._hex_knife,
# verified by _assert_knife_sides_coplanar), so their side faces share planes.
# Each ridge sits RIDGE_FROM_SIDE +/-RIDGE_FROM_SIDE_TOL from the same side
# plane, bounding inter-ridge offset to KNIFE_STUB_RIDGE_OFFSET_MAX over
# KNIFE_RIDGE_CONTACT_SPAN and capping hook-arm spread at
# KNIFE_HOOK_ARM_SPREAD_MAX. Print keeps C09 symmetry wording without a
# separate coplanarity frame.
KNIFE_STUB_RIDGE_OFFSET_MAX = 2.0 * RIDGE_FROM_SIDE_TOL  # 0.1016
KNIFE_RIDGE_CONTACT_SPAN = PLATE_L + HEX_DEPTH  # 180.467 stub mid to stub mid

# Outward normal and plane offset of the upper-right sloping face of the
# vertex-up hexagon. Its upper endpoint is the +Y knife-edge ridge.
_KNIFE_FACE_SCALE = math.hypot(HEX_H / 4.0, HEX_W / 2.0)
KNIFE_FACE_NORMAL = (
    (HEX_H / 4.0) / _KNIFE_FACE_SCALE,
    (HEX_W / 2.0) / _KNIFE_FACE_SCALE,
    0.0,
)
KNIFE_FACE_OFFSET = KNIFE_FACE_NORMAL[1] * HEX_H / 2.0

SURFACE_FINISHES = (
    SurfaceFinishControl(
        "knife_edge_ridge",
        MACHINED_UM,
        PlanarFace(
            KNIFE_FACE_NORMAL,
            KNIFE_FACE_OFFSET,
            contains_z_mm=PLATE_Z_PLUS + HEX_DEPTH / 2.0,
        ),
        display_unit=UNIT,
    ),
    # Both knife edges seat (Detail D's 2X): the -Z ridge carries the same grade.
    SurfaceFinishControl(
        "knife_edge_ridge_minus_z",
        MACHINED_UM,
        PlanarFace(
            KNIFE_FACE_NORMAL,
            KNIFE_FACE_OFFSET,
            contains_z_mm=PLATE_Z_MINUS - HEX_DEPTH / 2.0,
        ),
        display_unit=UNIT,
    ),
)

# 20 channel-spring lower anchors (McMaster 9489T111, ch-vn-spring-hook) thread
# directly into the coefficient plate without their supplied nut (#2326): one
# native through-tap seed + linear pattern, sized from ANCHOR_9489T111.
HOLE_SPEC = HoleSpec("tapped", ANCHOR_9489T111.thread_size)
HOLE_X = 39.85
HOLE_COUNT = 20
CHANNEL_Z0 = -72.1715  # _cone_axis_constants.FORMER_CHANNEL_Z0 (#1038 re-pitch)
CHANNEL_PITCH = 7.62  # machine channels.station_pitch_mm, .300
# Spring stations sit on the channel arm / cam plane
# (rocker_bank_layout.ARM_MID_DZ = cam_plane.CAM_MID_DZ). Kept as a literal
# because _interference_contracts reads this module, so importing channel
# config would pull gear-train and channel config into every assembly's
# closure. test_sm_summing_lever_drawing and test_station_pitch_lockstep pin
# it (-CHANNEL_PITCH / 2).
HOLE_Z_OFFSET = -3.81
# Full coefficient plate supplies the spring tap's 1.5D engagement at .XX, with
# its top as the spring-eye seat (no separate pad or step). All three +X ribs
# share one tangent wrap/flank/root profile.
RIB_T = 5.08  # every edge/middle rib extrusion, .20 on the ordinary .XX band
RIB_WRAP_R = 0.6 * MM_PER_IN  # R15.24 around the unchanged R12.70 pivot
# 1.41 on the .XX grid; at its printed MAX (36.068) clear of the worst
# protruding anchor-shank footprint at X37.970 (no jam nut, #2326).
RIB_REACH = 35.814  # 1.41 in
# Modeled at the title block's inside-corner ceiling, R.040 MAX.
RIB_BLEND_R = inside_corner_radius_mm(unit=UNIT)
RIB_BLEND_R_PLACES = 3
RIB_BLEND_R_BAND = (0.0, -RIB_BLEND_R)  # (upper, lower), R.040 MAX
RIB_BLEND_R_TOL_TYPE = 6  # swTolType_e.swTolMAX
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

# Counter-spring lower anchor (McMaster 9490T1, sm-vn-boss-hook) threads
# directly through the summation-anchor boss without a nut, cut after the
# structural ribs so none can refill it.
COUNTER_HOLE_SPEC = HoleSpec("tapped", ANCHOR_9490T1.thread_size)

# Derived dimensions.
CYL_DIA = 2.0 * CYL_R  # 25.4
TIP_X = -SUM_H  # -76.20 summation tip / anchor X
# Preserve the nominal tangent apex exactly; rounding is drawing-only.
COUNTER_FLANK_ANGLE_DEG = math.degrees(math.asin(RIB_WRAP_R / abs(TIP_X)))
HOLE_Z_FIRST = CHANNEL_Z0 + HOLE_Z_OFFSET
HOLE_Z_LAST = CHANNEL_Z0 + CHANNEL_PITCH * (HOLE_COUNT - 1) + HOLE_Z_OFFSET
HOLE_EDGE_OFFSET = PLATE_W - HOLE_X  # 4.60 from the free +X plate edge
HOLE_END_OFFSET_FIRST = HOLE_Z_FIRST - PLATE_Z_MINUS  # 6.5685 from the -Z end
HOLE_END_OFFSET_LAST = PLATE_Z_PLUS - HOLE_Z_LAST  # 7.4015 from the +Z end
# Each trunnion's inboard face is flush with its body end; its outboard face
# overhangs HEX_DEPTH (-104.267 / +97.917). The ridges rest on the knife
# mounts at the stubs' mid-lengths (-93.4085 / +87.0585).
HEX_Z_OUTER_PLUS = PLATE_Z_PLUS + HEX_DEPTH
HEX_Z_OUTER_MINUS = PLATE_Z_MINUS - HEX_DEPTH
KNIFE_SEAT_Z_PLUS = PLATE_Z_PLUS + HEX_DEPTH / 2.0
KNIFE_SEAT_Z_MINUS = PLATE_Z_MINUS - HEX_DEPTH / 2.0
# The between-stub ridge offset's hook-arm spread over the hole column (0.082).
KNIFE_HOOK_ARM_SPREAD_MAX = (
    KNIFE_STUB_RIDGE_OFFSET_MAX
    * (HOLE_Z_LAST - HOLE_Z_FIRST)
    / KNIFE_RIDGE_CONTACT_SPAN
)

# Model-owned decimal places (applied by build_sm_summing_lever, imported
# unchanged by the drawing). Plain body sizes print .XX (all except stub length
# .86 feed wall or clearance checks); knife envelope and R MAX limits use their
# own places below.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "PlateProfile": {"PlateWidth": 2, "PlateThickness": 2},
    "CoefficientsPlate": {"PlateLength": 2},
    "CylinderReference": {"CylinderDia": 2},
    "SummationAnchorProfile": {"AnchorOuterDia": 2},
    "SummationAnchor": {"AnchorHeight": 2},
    "SummationPlateProfile": {"SummationArcRadius": 2},
    "SummationPlate": {"WebThickness": 2},
    "EdgeRibFrontProfile": {"EdgeRibFrontArcR": 2, "RibReach": 2},
    "EdgeRibFront": {"EdgeRibThickness": 2},
    "MiddleRibProfile": {"MiddleRibCounterAngle": 1},
    "KnifeStubReference": {"KnifeStubLength": 2},
    "KnifeRidgeFillet": {"KnifeRidgeRadius": KNIFE_RIDGE_R_PLACES},
    "WebBossCornerFillets": {"MilledCornerRadius": MILLED_CORNER_R_PLACES},
    "KnifeEnvelopeReference": {
        name: KNIFE_ENVELOPE_PLACES
        for name in ("HexWidth", "HexHeight", "RidgeFromLeft", "RidgeFromRight")
    },
}


def _deviations(model: float, feature: str, name: str) -> tuple[float, float]:
    return printed_deviations(model, DRAWING_PRECISION[feature][name], unit=UNIT)


# (lower, upper) mm about the model each printed size admits: the stacks
# (sm_summing_lever_profile, magnifying_bracket_joint_layout, the notes'
# thread engagement) read these, never a bare title-block row.
PLATE_W_DEVIATIONS = _deviations(PLATE_W, "PlateProfile", "PlateWidth")
PLATE_L_DEVIATIONS = _deviations(PLATE_L, "CoefficientsPlate", "PlateLength")
COEFFICIENT_T_DEVIATIONS = _deviations(COEFFICIENT_T, "PlateProfile", "PlateThickness")
RIB_T_DEVIATIONS = _deviations(RIB_T, "EdgeRibFront", "EdgeRibThickness")
RIB_WRAP_R_DEVIATIONS = _deviations(
    RIB_WRAP_R, "EdgeRibFrontProfile", "EdgeRibFrontArcR"
)
RIB_REACH_DEVIATIONS = _deviations(RIB_REACH, "EdgeRibFrontProfile", "RibReach")


# Drawing prose and marked-dimension contract (DRAWING_DIMENSIONS /
# ISOMETRIC_VIEW_NOTE) live in ``sm_summing_lever_notes`` so notes edits never
# trigger rebuilds of ``build_sm_summing_assembly`` or ``build_sm_knife_mount``
# (codex #354).


# Manufacturing GD&T limits for the drawing projection (inch zones are
# authoritative; mm table is derived).
GEOMETRIC_TOLERANCES_IN: dict[str, str] = {
    # Ø.010: a THRU tap with no REAM, dowel or register word carries no
    # position tighter (drawing-guidelines.md "Necessity, then the shop
    # table"). The hooks thread straight in with no jam nut (#2326), so no
    # neighbour clearance tightens it; half the zone, ±.005 normal to the knife
    # line, is error_budget.yaml's summing_hook_arm allowance.
    "spring-hole pattern position": ".010",
}
GEOMETRIC_TOLERANCES_MM: dict[str, float] = {
    key: float(value) * MM_PER_IN for key, value in GEOMETRIC_TOLERANCES_IN.items()
}

# Spring-tap end walls (drawing-guidelines rule 17) at printed limits.
# Tap row follows channel stations (CHANNEL_Z0, CHANNEL_PITCH), so check both
# ends against the plate (#1038: .300 pitch left 0.22 mm at the front of the
# 6.00 plate). Each end tap's major (purchased hook shank/neck are no larger)
# keeps the rule-17 wall target at worst case: pattern position zone at both
# ends plus plate-length band at -Z (+Z end is datum B, BASIC start Z).
SPRING_TAP_WALL_RADIUS = (
    max(
        THREAD_MAJOR_MM[HOLE_SPEC.size],
        ANCHOR_9489T111.thread_major_dia_mm,
        ANCHOR_9489T111.neck_dia_mm or 0.0,
    )
    / 2.0
)
_SPRING_TAP_POSITION_RADIUS = (
    GEOMETRIC_TOLERANCES_MM["spring-hole pattern position"] / 2.0
)
SPRING_TAP_END_WALL_PLUS = (
    HOLE_END_OFFSET_LAST - _SPRING_TAP_POSITION_RADIUS - SPRING_TAP_WALL_RADIUS
)
SPRING_TAP_END_WALL_MINUS = (
    HOLE_END_OFFSET_FIRST
    + PLATE_L_DEVIATIONS[0]
    - _SPRING_TAP_POSITION_RADIUS
    - SPRING_TAP_WALL_RADIUS
)
SPRING_TAP_END_WALL_MIN = WALL_TARGET_MM
for _end, _wall in (
    ("+Z", SPRING_TAP_END_WALL_PLUS),
    ("-Z", SPRING_TAP_END_WALL_MINUS),
):
    if _wall < SPRING_TAP_END_WALL_MIN:
        raise AssertionError(
            f"spring-tap row: the {_end} end tap keeps {_wall:.3f} mm of wall to "
            f"the plate end at the printed limits, under "
            f"{SPRING_TAP_END_WALL_MIN} mm"
        )

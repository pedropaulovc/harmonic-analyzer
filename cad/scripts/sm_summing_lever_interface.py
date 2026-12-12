"""Narrow pure-geometry interface for MHA-SM-03 (sm-summing-lever).

Non-lever consumers (assemblies, mating parts, interference budgets, spring
mounts, error budget, magnifying-bracket joint) read lever geometry here
instead of importing ``sm_summing_lever_spec``.  This module never reads
``_config`` or ``cad/config/parts/sm-summing-lever.yaml``, so edits to the
lever's registry row (material, finish, process text) do not re-key unrelated
parts, assemblies or sheets (#4042).

``UNIT`` is stated as a literal and pinned by test to ``sm-summing-lever.yaml``
so printed-deviation helpers do not pull the part row into consumers' closures.
"""

from __future__ import annotations

import math

from _hole_spec import HoleSpec
from _printed_tolerance import angular_band_deg, printed_deviations
from stock_anchor_geom import ANCHOR_9489T111, ANCHOR_9490T1

MM_PER_IN = 25.4
# Pinned by test to cad/config/parts/sm-summing-lever.yaml (drawing_unit).
UNIT = "in"

# Nominal geometry (mm); plate/web centring per owner issue #2129.
PLATE_W = 1.75 * MM_PER_IN  # 44.45 coefficients-plate width (X)
# Owner ruling 4 (#1038, 2026-11-11): .300 pitch lengthens the tap row
# 134.07 -> 144.78 mm, extending the front (-Z) end .25 in while keeping rear
# (+Z, datum B), origin (installed SUMMING_Z), counter boss, and mid rib fixed.
PLATE_Z_PLUS = 3.0 * MM_PER_IN  # +76.20 rear body end, datum B
PLATE_Z_MINUS = -3.25 * MM_PER_IN  # -82.55 front body end
PLATE_L = PLATE_Z_PLUS - PLATE_Z_MINUS  # 158.75 plate / pivot length (Z), 6.25
COEFFICIENT_T = 7.0  # uniform plate centred on the pivot/trunnion axis
COEFFICIENT_TOP_Y = COEFFICIENT_T / 2.0  # +3.50 spring-anchor seats
COEFFICIENT_BOTTOM_Y = -COEFFICIENT_T / 2.0  # -3.50 plate underside
SUM_H = 3.0 * MM_PER_IN  # 76.20 summation reach (-X)
TIP_X = -SUM_H  # -76.20 summation tip / anchor X
ANCHOR_R = 0.375 * MM_PER_IN  # 9.525 summation-anchor outer radius
ANCHOR_H = 0.75 * MM_PER_IN  # 19.05 summation-anchor boss height (Y)

# Hex knife-edge trunnion (vertex-up).
HEX_W = 8.080
HEX_H = 10.268
KNIFE_ENVELOPE_PLACES = 3
HEX_DEPTH = 21.717  # .855
RIDGE_ANGLE_DEG = 2.0 * math.degrees(math.atan2(HEX_W / 2.0, HEX_H / 4.0))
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
# Each trunnion's inboard face is flush with its body end; its outboard face
# overhangs HEX_DEPTH (-104.267 / +97.917). The ridges rest on the knife
# mounts at the stubs' mid-lengths (-93.4085 / +87.0585).
HEX_Z_OUTER_PLUS = PLATE_Z_PLUS + HEX_DEPTH
HEX_Z_OUTER_MINUS = PLATE_Z_MINUS - HEX_DEPTH
KNIFE_SEAT_Z_PLUS = PLATE_Z_PLUS + HEX_DEPTH / 2.0
KNIFE_SEAT_Z_MINUS = PLATE_Z_MINUS - HEX_DEPTH / 2.0

# 20 channel-spring lower anchors (McMaster 9489T111, ch-vn-spring-hook).
HOLE_SPEC = HoleSpec("tapped", ANCHOR_9489T111.thread_size)
HOLE_X = 39.85
HOLE_COUNT = 20
RIB_T = 5.08  # every edge/middle rib extrusion, .20 on the ordinary .XX band

# Counter-spring lower anchor (McMaster 9490T1, sm-vn-boss-hook).
COUNTER_HOLE_SPEC = HoleSpec("tapped", ANCHOR_9490T1.thread_size)

# Printed-limit deviations (lower, upper) mm at the lever sheet's 2-place
# precision (pinned by test to sm_summing_lever_spec.DRAWING_PRECISION).
PLATE_L_DEVIATIONS = printed_deviations(PLATE_L, 2, unit=UNIT)
COEFFICIENT_T_DEVIATIONS = printed_deviations(COEFFICIENT_T, 2, unit=UNIT)
RIB_T_DEVIATIONS = printed_deviations(RIB_T, 2, unit=UNIT)

r"""The wheel bar's axle bore limits, MHA-MG-08's LIMIT Ø.1875-.1910.

PURE DATA. Apart from ``mg_wheel_bar_spec`` (the drawing contract, which
re-exports them) so ``mg_wheel_group`` reads the bond's printed limits without
pulling the bar's drawing contract into the magnifying wheel's and the
magnifier assembly's closures, and apart from ``mg_wheel_bar_geom`` so the
assemblies that place the bar keep their keys.

Owner ruling 2026-12-01 (Pedro), traveler campaign Q8 option d: the bore
prints its own limits, tighter than the 3/16 drill's DRILLED HOLES row
(mg_wheel_bar_geom.AXLE_BORE_BAND, .1915). What fails looser: the bond on
MHA-MG-07 opens past its ruled .0042 MAX diametral clearance over the drill
rod's least shank (.1873, the supplier's -.0002; mg_wheel_group asserts the
shank against MHA-MG-07's own band). The upper limit is that sum floored to
the .001 pin-gauge step, so one minus pin of the set is its exact NO-GO
(drawing-guidelines.md rule 4: one pin of the .001-step set used as a single
limit is no special gauge). The model stays at the 3/16 nominal, the LIMIT's
minimum. Necessity: N-01 in cad/config/necessity/mg-wheel-bar.yaml.
"""

from __future__ import annotations

import math

from mg_wheel_bar_geom import AXLE_BORE_BAND, AXLE_BORE_DIA

IN = 25.4
AXLE_BOND_GAP_MAX_IN = 0.0042
AXLE_SHANK_MIN_IN = 0.1873
PIN_GAUGE_STEP_IN = 0.001
_AXLE_BORE_MAX_IN = (
    math.floor((AXLE_SHANK_MIN_IN + AXLE_BOND_GAP_MAX_IN) / PIN_GAUGE_STEP_IN + 1e-9)
    * PIN_GAUGE_STEP_IN
)  # .191
AXLE_BORE_LIMITS = (AXLE_BORE_DIA, round(_AXLE_BORE_MAX_IN * IN, 6))  # (min, max) mm
if not AXLE_BORE_DIA < AXLE_BORE_LIMITS[1] < AXLE_BORE_DIA + AXLE_BORE_BAND[0]:
    raise AssertionError("wheel-bar axle bore limit does not tighten the drilled row")
TOL_TYPE_LIMIT = 3  # swTolType_e.swTolLIMIT, the bore's printed form

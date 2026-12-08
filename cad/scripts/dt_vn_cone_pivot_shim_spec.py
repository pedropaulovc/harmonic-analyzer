r"""MHA-DT-VN-73 cone pivot shim: Precision Brand 25100 steel arbor shim set.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure.

Owner ruling 2026-12-08 (Pedro; Q: pivot relief and shims; his choices
"(c) relief only when needed" and M3, the shim its own modelled part listed
as required): on a MHA-DT-20 bar at or under the MHA-DT-VN-52 shoulder the
platform gets no top relief, and shims of these, stacked under the head on
the shoulder at MHA-DT-00 step 23N, take up the axial shake, .000-.007
(shoulder .250 +.002/0 less the 1/4 bar's .245-.250); a thicker bar gets the
relief cut to fit and no shim.  It supersedes owner ruling 2026-11-22
(#3363, option B: "keep the screw as bought; relief to the sheet's .010
REF; steel shim washers under the head, 1/4 ID, .001 steps, stacked at
assembly until it swings free with no shake") as far as the .010 REF depth
goes.  The shims stay in the machine; the machinist review of the #4203
re-key found step 23N fitting them with no drawing number, BOM row or
quantity.  MHA-DT-00 lists them AS REQ'D and does not place them: at its
nominal (bar = shoulder = .250) the stack is zero and the platform swings
free on the bare head.

Catalogue: Made in USA Tools, 19 Piece 1/4 in ID x 3/8 in OD Steel Arbor
Shim Assortment, Precision Brand PRE-25100, $9.98 (read live 2026-11-22,
https://madeinusatools.com/product/19-piece-1-4-id-x-3-8-od-steel-arbor-shim-assortment/):
one each .001, .0015, .002, .003, .004, .005, .006, .007, .008, .010, .012,
.015, .020, .025, .031, .047, .062, .093, .125 in; low-carbon full-hard
cold-rolled steel.  Not owned: to buy.

The native part is the set's thinnest shim, .001: the least a stack that is
not zero can be.

Part frame: axis +Y, one face on y = 0, the head side at y = MODEL_THICKNESS.
"""

from __future__ import annotations

import math

MM_PER_IN = 25.4

SKU = "25100"
COUNT = 1
ID = 0.250 * MM_PER_IN  # 6.35, the VN-52 shoulder's 1/4
OD = 0.375 * MM_PER_IN  # 9.525, the VN-52 head's 3/8
SET_THICKNESSES_IN = (
    0.001,
    0.0015,
    0.002,
    0.003,
    0.004,
    0.005,
    0.006,
    0.007,
    0.008,
    0.010,
    0.012,
    0.015,
    0.020,
    0.025,
    0.031,
    0.047,
    0.062,
    0.093,
    0.125,
)
MODEL_THICKNESS_IN = min(SET_THICKNESSES_IN)
MODEL_THICKNESS = MODEL_THICKNESS_IN * MM_PER_IN  # 0.0254
# The stack step 23N can need: the shoulder's longest less the thinnest bar
# that gets no relief (inches).
STACK_MAX_IN = 0.007


def shim_volume() -> float:
    """The modelled solid, mm^3."""
    return math.pi / 4.0 * (OD**2 - ID**2) * MODEL_THICKNESS

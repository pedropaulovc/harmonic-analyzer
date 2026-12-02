r"""The pinion lever's root: where the Ø.24 grip rod runs into the Ø.51 hub.

Owner ruling 2026-12-02 (Pedro), Q17 b: "print 2X R.065 (.060-.070) on
MHA-DT-16, cut with the owned 1/8 end mill" (_milled_corner_limit, the tool
audit Q9 limit of MHA-CH-02, CH-03, PN-01 and PN-05).  Nothing seats in the
root: the hub slips on MHA-DT-17 and the MHA-DT-30 pin crosses it well round
the wall from the rod.  The front view looks down the hub's axis and prints
the two corners the rod's sides make with the hub at the rod's axis plane;
there the blend is the end mill's own radius in plan.

The model carries the blend as one rolling fillet round the root (RootFillet),
trimmed at the planes tangent to the rod's crest and its underside
(RootCrestTrim): the end mill cuts the root in levels from the crest and sweeps
the hub's wall across the crest above it, so the corner at the crest stays as
sharp as the title block's INSIDE CORNERS R.040 MAX (section A-A).  The
drawing's radius is a hidden reference arc in the rod's axis plane
(``ROOT_CORNER_SKETCH``), the fillet's own section there.

Kept out of ``dt_pinion_lever_geometry``, which the pinion rig layout imports:
only the lever's spec, part and drawing read this module.
"""

from __future__ import annotations

import math

from _milled_corner_limit import (
    CORNER_PLACES,
    CORNER_R,
    CORNER_REASON,
    corner_prefix,
    corner_r_limits,
)
from dt_pinion_lever_geometry import HUB_LEN, HUB_OD, ROD_DIA, UNIT

ROOT_CORNER_R = CORNER_R  # .065
ROOT_CORNER_R_MIN, ROOT_CORNER_R_MAX = corner_r_limits(unit=UNIT)  # .060, .070
ROOT_CORNER_PLACES = CORNER_PLACES
ROOT_CORNER_COUNT = 2
ROOT_CORNER_PREFIX = corner_prefix(ROOT_CORNER_COUNT)
ROOT_CORNER_REASON = CORNER_REASON
# The hidden reference sketch (Front plane, the rod's axis plane) whose arc
# carries the printed radius.
ROOT_CORNER_SKETCH = "RootCornerReference"

_ROD_R = ROD_DIA / 2.0
_HUB_R = HUB_OD / 2.0
# The +X corner in the front view: the rod's side meets the hub's round.
ROOT_CORNER_XY = (_ROD_R, math.sqrt(_HUB_R**2 - _ROD_R**2))


def root_arc(
    radius: float,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """The +X corner's blend in the rod's axis plane: (centre, tangent point
    on the rod's side, tangent point on the hub's round), model (x, y) mm."""
    reach = _HUB_R + radius
    centre = (_ROD_R + radius, math.sqrt(reach**2 - (_ROD_R + radius) ** 2))
    on_rod = (_ROD_R, centre[1])
    on_hub = (centre[0] * _HUB_R / reach, centre[1] * _HUB_R / reach)
    return centre, on_rod, on_hub


# How far up the rod the blend runs from the sharp corner at the axis plane,
# and the root's width across the hub there (study B: .035 and .29).
ROOT_BLEND_UP_ROD = root_arc(ROOT_CORNER_R)[1][1] - ROOT_CORNER_XY[1]
ROOT_WIDTH_AT_HUB = 2.0 * root_arc(ROOT_CORNER_R)[2][0]

# The rolling fillet runs up the hub's wall to the rod's crest plus its
# radius before the trim; at the printed greatest it still ends inside the
# hub's length, so the fillet never reaches face B or the crown's rim.
ROOT_FILLET_REACH_MAX = _ROD_R + ROOT_CORNER_R_MAX
if ROOT_FILLET_REACH_MAX >= HUB_LEN / 2.0:
    raise AssertionError("the root fillet runs off the hub's wall at R.070")

# The crest trim stands this far off the planes tangent to the rod's crest
# and underside (.001), so the trim's flat face never touches the rod along
# its crest line.
CREST_CLEAR = 0.0254
ROOT_TRIM_Z = _ROD_R + CREST_CLEAR
# The trim is a revolve-cut about the hub's axis: an annulus from the hub's
# round out past the fillet's reach, from the trim plane past each end of the
# hub.
ROOT_TRIM_OUTER_R = _HUB_R + 3.0
ROOT_TRIM_END_Z = HUB_LEN / 2.0 + 1.0
# The fillet lies within its radius of the ball's spine, which runs on the
# hub's cylinder grown by that radius.
if ROOT_TRIM_OUTER_R <= _HUB_R + ROOT_CORNER_R_MAX:
    raise AssertionError("the crest trim stops short of the fillet's reach")


def root_blend_volume(
    radius: float, crest: float | None = None, step: float = 0.05
) -> float:
    """Metal a rolling fillet of ``radius`` adds round the whole root, within
    ``|z| <= crest`` when given, mm^3.

    A point is fillet metal when it lies outside the rod and the hub and
    farther than ``radius`` from every ball centre clear of both by
    ``radius`` (the centres outside the rod's and the hub's cylinders grown
    by ``radius``).  The nearest such centre lies on one of those cylinders
    or on their intersection, the ball's spine.  Midpoint sums over a grid
    of ``step`` in one quadrant (the root is symmetric across x and z);
    step .05 mm reads within 0.5 % of step .03 mm."""
    import numpy as np

    a = _ROD_R + radius
    b = _HUB_R + radius
    top = a if crest is None else min(crest, a)
    xs = np.arange(0.0, a + 0.1, step) + step / 2.0
    ys = np.arange(ROOT_CORNER_XY[1] - 1.0, b + 0.05, step) + step / 2.0
    x, y = np.meshgrid(xs, ys, indexing="ij")
    spine_offsets = np.linspace(-0.7, 0.7, 81)
    total = 0.0
    for i in range(int(math.ceil(top / step))):
        z0 = i * step
        dz = min(step, top - z0)
        z = np.full_like(x, z0 + dz / 2.0)
        rho = np.hypot(x, z)
        sigma = np.hypot(x, y)
        far = np.full(x.shape, np.inf)
        rod_x = a * x / np.maximum(rho, 1e-12)
        on_rod = np.where(rod_x**2 + y**2 >= b * b, a - rho, far)
        hub_x = b * x / np.maximum(sigma, 1e-12)
        on_hub = np.where(hub_x**2 + z**2 >= a * a, b - sigma, far)
        theta = np.arctan2(z, x)
        nearest = far
        for k in spine_offsets:
            t = theta + k
            sx, sz = a * np.cos(t), a * np.sin(t)
            sy = np.sqrt(np.maximum(b * b - sx * sx, 0.0))
            nearest = np.minimum(nearest, (x - sx) ** 2 + (y - sy) ** 2 + (z - sz) ** 2)
        clear = (rho >= a) & (sigma >= b)
        gap = np.where(
            clear, 0.0, np.minimum(np.minimum(on_rod, on_hub), np.sqrt(nearest))
        )
        metal = (rho > _ROD_R) & (sigma > _HUB_R) & (gap > radius)
        total += float(metal.sum()) * step * step * dz
    return 4.0 * total

r"""The micrometer aim the hub traveler turns every MHA-CH-12 land to.

PURE DATA, no SolidWorks/COM imports, and no geometry input: no build or
drawing script imports it, so the traveler's aim can move without re-keying
the hub's or strap's feature bundles (``ch_rocker_hub_fit`` is one).

Owner ruling 2026-11-30 (traveler review Q2, option 3): the strap traveler
proves every hub hole with the minus pins of the pin-gauge set, the .400
entering and the .401 not (minus pins run .0002 under), so each hole is
.3998-.4008. The lot is turned to one window that leaves the drawing's
``BOND_CLEARANCE`` in every proven hole: the largest hole less the greatest
clearance to the smallest hole less the least, -.0022/-.0007 from the .400
nominal (.3978-.3993). It replaces ``ch_rocker_hub_fit.LAND_WINDOW``, which
assumed the reamer's unproven +.0005/.0000 cut.
"""

from __future__ import annotations

from ch_rocker_hub_fit import BOND_CLEARANCE, land_range

STRAP_HOLE_PROVEN = (0.02032, -0.00508)  # (upper, lower) from .400, mm: .3998-.4008

LAND_WINDOW = (
    round(STRAP_HOLE_PROVEN[0] - BOND_CLEARANCE[1], 6),
    round(STRAP_HOLE_PROVEN[1] - BOND_CLEARANCE[0], 6),
)
_PROVEN_RANGE = land_range(BOND_CLEARANCE, STRAP_HOLE_PROVEN)
if not _PROVEN_RANGE[0] <= LAND_WINDOW[0] < LAND_WINDOW[1] <= _PROVEN_RANGE[1]:
    raise AssertionError(f"no land window takes every proven hole: {LAND_WINDOW}")

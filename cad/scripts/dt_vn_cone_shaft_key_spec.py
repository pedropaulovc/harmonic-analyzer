r"""MHA-DT-VN-71 cone shaft key: McMaster 98830A511 key stock cut to length.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure.  Owner decision C1 keyed, 2026-11-09 (PR #1992): one 1/16 square
key in the keyseat along MHA-DT-04's land 1 drives the 64T (MHA-DT-07) and
T030..T120 (MHA-DT-03) through their broached keyways (``cone_land_key``
owns every key, keyseat and keyway number).  The key is bought as 12 in
undersized key stock, cut to ``cone_land_key.KEY_LENGTH_MM`` and its two
bottom long edges filed .010 X 45 (owner ruling 2026-11-29, keyseat option
A: the keyseat's floor corners print R.004 MAX); cutting to length and a
filed break keep it a vendor part (cad/docs/subsystem-identities.md).

Part frame: origin at the key's south (collar) end, on its bottom face, in
the middle of its width; length along local +Z, height along local +X (the
bottom face lies on the Right Plane), width centred on the Top Plane.  In
the drive train the key's frame is the shaft's, set off along +X by the
keyseat floor and along +Z by the collar face plus ``KEY_END_SET_MM``.
"""

from __future__ import annotations

import _config
import _mcmaster_98830a511 as _catalogue
import cone_land_key
from _package_units import drawing_unit
from _printed_tolerance import printed_band_mm

UNIT = drawing_unit("parts/dt-vn-cone-shaft-key", _config.parts("dt-vn-cone-shaft-key"))
SKU = _catalogue.PART_NO

# The section is the stock's as supplied: cone_land_key's key is the
# catalogue's undersized 1/16 square.
SIZE = cone_land_key.KEY_SIZE_MM
SIZE_BAND = cone_land_key.KEY_STOCK_BAND
if (SIZE, SIZE_BAND) != (_catalogue.SIZE, _catalogue.SIZE_BAND):
    raise AssertionError(f"cone_land_key's key is not {SKU}'s section")
# The only made size: the cut length, at the title block's .XX.
LENGTH = cone_land_key.KEY_LENGTH_MM
LENGTH_PLACES = cone_land_key.KEY_LENGTH_PLACES
STOCK_LENGTH = _catalogue.LENGTH
if not LENGTH < STOCK_LENGTH + _catalogue.LENGTH_BAND[1]:
    raise AssertionError(f"one {SKU} bar does not yield the key")

# The two bottom long edges, filed 45 degrees (cone_land_key: the least leg
# clears the keyseat floor corner's R.004 MAX by .001).  The leg prints three places,
# so the title block's .XXX row is its band; cone_land_key restates that row
# (it is import-light), and the two must agree.
BOTTOM_CHAMFER = cone_land_key.KEY_BOTTOM_CHAMFER_MM
BOTTOM_CHAMFER_PLACES = cone_land_key.KEY_BOTTOM_CHAMFER_PLACES
_XXX = printed_band_mm(BOTTOM_CHAMFER_PLACES, unit=UNIT)
if not all(
    abs(a - b) < 1e-9
    for a, b in zip(cone_land_key.KEY_BOTTOM_CHAMFER_BAND, (_XXX, -_XXX), strict=True)
):
    raise AssertionError("the key's bottom chamfer band is not the title block's .XXX row")
# The leader note on the end view's bottom corner: the two edges and their
# leg, with the part they clear (rule 3: a clearance whose .XX band could
# leave no chamfer takes .XXX and names that part). The leader and 2X pick
# the edges the view draws; a direction word would name the face by the
# key's seated pose, which the end view does not show (machinist review).
SHAFT_NUMBER = str(_config.parts("dt-cone-gear-shaft")["number"])
BOTTOM_CHAMFER_NOTE = (
    f"2X .{round(BOTTOM_CHAMFER / 25.4 * 1000.0):03d} X 45\u00b0\n"
    f"CLEARS {SHAFT_NUMBER} KEYSEAT FLOOR CORNERS"
)

# Seat in the shaft frame (cone_land_key's clock: centred on +X).
FLOOR_OFFSET_MM = cone_land_key.KEYSEAT_FLOOR_OFFSET_MM
END_SET_MM = cone_land_key.KEY_END_SET_MM

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "KeyProfile": {"KeyWidth", "KeyHeight"},
    "KeyCutProfile": {"CutLength"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "KeyProfile": {"KeyWidth": 4, "KeyHeight": 4},
    "KeyCutProfile": {"CutLength": LENGTH_PLACES},
}
# The section is the bought stock's, printed as the supplier's fraction
# reference: its tolerance is the catalogue's, not a title-block band.
STOCK_FRACTION_DENOMINATOR = 16
STOCK_FRACTION_DIMENSIONS = {"KeyWidth": SIZE, "KeyHeight": SIZE}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if {name for names in DRAWING_DIMENSIONS.values() for name in names} != set(
    DRAWING_PRECISION_BY_NAME
):
    raise AssertionError("every marked MHA-DT-VN-71 dimension needs authored places")

# One note line names the stock (rule 7); the section's fractions are the
# supplier's reference sizes, so they carry no fit reason of their own: the
# keyseat and keyways print the key's fit on MHA-DT-04, MHA-DT-03 and
# MHA-DT-07, and MHA-DT-00 seats it, bottom edges down.  The cut ends take
# the title block's edge break; the bottom edges print their chamfer.
DRAWING_NOTES = (
    f"CUT FROM McMASTER-CARR {SKU} KEY STOCK; WIDTH AND HEIGHT AS SUPPLIED."
)

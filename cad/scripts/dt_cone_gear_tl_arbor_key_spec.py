r"""Pure-data contract for the keyed arbor's key (MHA-DT-03-TL-06).

Shop tooling (issue #2465). The 1/16 square key bonded in MHA-DT-03-TL-03's
keyseat that carries each keyed blank's clock while its teeth are cut: the
machine key's own undersized section (``cone_land_key``: the blanks' keyways
are sized for it), cut short. McMaster's only undersized 1/16 key stock,
98830A511, is already MHA-DT-VN-71's SKU (one SKU in two identities would
force a Shared identity, AGENTS.md), so this is a made tooling part cut from
such stock, e.g. that bar's offcut; only its length and the chamfers on its
two bottom long edges are made.

Part frame (MHA-DT-VN-71's): origin at the key's shoulder end, on its bottom
face, mid-width; length along +Z, height along +X, width centred on the Top
Plane. In the arbor's frame the key lies on the keyseat floor (+X) with its
end on the end radius's centre line.
"""

from __future__ import annotations

import _config
import cone_land_key
import dt_cone_gear_tl_keyed_arbor_spec as arbor
from _package_units import drawing_unit

PART_NAME = "dt-cone-gear-tl-arbor-key"
_ROW = _config.parts("dt-cone-gear-tl-arbor-key")
if PART_NAME != "dt-cone-gear-tl-arbor-key":
    raise AssertionError("PART_NAME and the registry row it reads disagree")
PART_NUMBER = str(_ROW["number"])
UNIT = drawing_unit("parts/dt-cone-gear-tl-arbor-key", _ROW)

SIZE = cone_land_key.KEY_SIZE_MM
SIZE_BAND = cone_land_key.KEY_STOCK_BAND
LENGTH = arbor.KEY_LENGTH
LENGTH_PLACES = arbor.KEY_LENGTH_PLACES
# The arbor's frame: the key's bottom face on the keyseat floor, its end on
# the end radius's centre line.
FLOOR_OFFSET_MM = arbor.KEYSEAT_FLOOR_OFFSET
END_Z_MM = arbor.KEY_END_Z

# The bottom long edges' chamfer (owner ruling 2026-11-29, Pedro, keyseat
# option A): the key's bottom edges are filed .010 X 45° (.005 MIN at the
# title block's .XXX) past the keyseat's floor corners
# (arbor.KEYSEAT_CORNER_R, printed R.004 MAX for the shop's .001 between
# the two). A 45° chamfer of leg c clears a corner fillet of radius R when
# c >= R: its chord then runs through both tangent points and the arc
# bulges toward the corner. The key then lies flat on the floor, so its top
# keeps the keyseat's KEY_TOP_CLEARANCE_MIN under every blank's keyway.
# Hand-filed (the traveler's bench op).
BOTTOM_CHAMFER = 0.010 * arbor.INCH
BOTTOM_CHAMFER_PLACES = 3
BOTTOM_CHAMFER_MIN = BOTTOM_CHAMFER - 0.005 * arbor.INCH
BOTTOM_CHAMFER_MAX = BOTTOM_CHAMFER + 0.005 * arbor.INCH
BOTTOM_CHAMFER_CORNER_AIR_MIN = BOTTOM_CHAMFER_MIN - arbor.KEYSEAT_CORNER_R
if BOTTOM_CHAMFER_CORNER_AIR_MIN < 0.001 * arbor.INCH - 1e-9:
    raise AssertionError("the key's bottom edges ride the keyseat's floor corners")
# The key's sides still bear on the keyseat's walls above its largest
# chamfers, up to the keyseat's least edge depth.
KEY_WALL_BEARING_MIN = arbor.KEYSEAT_EDGE_DEPTH_MIN - BOTTOM_CHAMFER_MAX
if KEY_WALL_BEARING_MIN < 0.001 * arbor.INCH:
    raise AssertionError("the key's chamfers leave its sides no keyseat wall to bear on")
BOTTOM_CHAMFER_SUFFIX = " X 45°"
BOTTOM_CHAMFER_COUNT = "2X"
# Rule 3: a clearance size names what it clears, here in the sheet's note
# (on the callout its extra lines stood in the chamfer's extension lines).
# The key shares the keyed arbor's MHA-DT-03 parent, so its short form
# (rule 4).
_CONE_NUMBER = str(_config.parts("dt-cone-gear")["number"])
_ARBOR_SHORT = arbor.PART_NUMBER.removeprefix(f"{_CONE_NUMBER}-")
if _ARBOR_SHORT == arbor.PART_NUMBER:
    raise AssertionError("the keyed arbor no longer shares the key's parent number")

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "KeyProfile": {"KeyWidth", "KeyHeight", "KeyChamfer"},
    "KeyBody": {"CutLength"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "KeyProfile": {"KeyWidth": 4, "KeyHeight": 4, "KeyChamfer": BOTTOM_CHAMFER_PLACES},
    "KeyBody": {"CutLength": LENGTH_PLACES},
}
# The section is the stock's, printed as its fraction reference; its
# tolerance is the stock's, not a title-block band.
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
    raise AssertionError("every marked arbor key dimension needs authored places")
if abs(arbor.inch_grid_mm(LENGTH, LENGTH_PLACES) - LENGTH) > 1e-9:
    raise AssertionError("the key's length is off its .XX grid")
if (
    abs(arbor.inch_grid_mm(BOTTOM_CHAMFER, BOTTOM_CHAMFER_PLACES) - BOTTOM_CHAMFER)
    > 1e-9
):
    raise AssertionError("the key's chamfer is off its .XXX grid")

# One note line names the stock (rule 7); the arbor's keyseat and the blanks'
# keyways print the key's fit. The stock's width and height stay as
# supplied; the chamfers are the sheet's own dimension, and the note names
# the corners they clear.
DRAWING_NOTES = (
    "CUT FROM 1/16 SQUARE UNDERSIZED KEY STOCK; WIDTH AND HEIGHT AS SUPPLIED;\n"
    f"BOTTOM CHAMFERS CLEAR THE {_ARBOR_SHORT} KEYSEAT'S FLOOR CORNERS."
)

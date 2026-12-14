r"""Pure-data contract for the MHA-DT-VN-59 axial arm-to-hub seam pin.

Cut from a McMaster-Carr 98381A487 alloy-steel dowel pin (5/32 x 1/2,
Ø.1563 +.0001/+.0003, Round x Chamfer ends; dt_crank_hub_geometry).  The
diameter is the pin's as supplied; only the length is made here.
"""

from __future__ import annotations

from _dowel_dimensions import MM_PER_IN, DowelEnds
from dt_crank_hub_geometry import AXIAL_PIN_DIA as PIN_DIA
from dt_crank_hub_geometry import AXIAL_PIN_LENGTH as PIN_LEN  # noqa: F401 -- re-exported to the build

UNIT = "in"
SKU = "98381A487"

# ASME B18.8.2 hardened ground machine dowel pin, 5/32 in nominal:
# point diameter B = 0.140..0.150 in (midpoint 0.145 in), point angle 4..16 deg
# (16 deg matches the McMaster 98381A473 vendor harvest in _mcmaster_98381a473),
# min crown radius 0.020 in (ground off when cut to PIN_LEN). Modelled on the
# kept inboard lead-in end as an undimensioned supplier feature so the views
# match KEEP FACTORY CHAMFERED END. and MHA-DT-00 step 6D (ground end out).
FACTORY_CHAMFER_POINT_DIA_MIN = 0.140 * MM_PER_IN
FACTORY_CHAMFER_POINT_DIA_MAX = 0.150 * MM_PER_IN
FACTORY_CHAMFER_POINT_DIA = 0.145 * MM_PER_IN
FACTORY_CHAMFER_DEG = 16.0
FACTORY_CHAMFER_ENDS = DowelEnds(
    point_dia=FACTORY_CHAMFER_POINT_DIA,
    chamfer_deg=FACTORY_CHAMFER_DEG,
    crown_r=0.020 * MM_PER_IN,
)
FACTORY_CHAMFER_LEN = FACTORY_CHAMFER_ENDS.chamfer_len(PIN_DIA)

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "PinProfile": {"PinDia", "PinLen"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "PinProfile": {"PinDia": 3, "PinLen": 2},
}
# The diameter is the bought pin's, printed as the supplier's fraction
# reference: its tolerance is the catalogue's, not a title-block band.
STOCK_FRACTION_DENOMINATOR = 32
STOCK_FRACTION_DIMENSIONS = {"PinDia": PIN_DIA}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if {name for names in DRAWING_DIMENSIONS.values() for name in names} != set(
    DRAWING_PRECISION_BY_NAME
):
    raise AssertionError("every marked MHA-DT-VN-59 dimension needs authored places")

# The diameter is uncut as-supplied stock: it prints as the bare fraction REF
# (Ø 5/32) with no narration callout below it (rule 4 / rule 7; general note
# states DIAMETER AS SUPPLIED, and MHA-DT-00 owns the bonded seam installation).
# #2380: 98381A487 is a through-hardened alloy steel dowel pin (not hacksaw/HSS
# cuttable); title block FINISH specifies "ground end, oiled" (rule 7 forbids
# repeating method/finish in the note), and the note keeps the stock line and
# the geometric requirement to preserve one factory chamfered end.
DRAWING_NOTES = (
    f"MADE FROM McMASTER-CARR {SKU} DOWEL PIN; DIAMETER AS SUPPLIED.\n"
    "KEEP FACTORY CHAMFERED END."
)

r"""Pure-data contract for the MHA-DT-VN-59 axial arm-to-hub seam pin.

Cut from a McMaster-Carr 98381A487 alloy-steel dowel pin (5/32 x 1/2,
Ø.1563 +.0001/+.0003, Round x Chamfer ends; dt_crank_hub_geometry).  The
diameter is the pin's as supplied; only the length is made here.
"""

from __future__ import annotations

from dt_crank_hub_geometry import AXIAL_PIN_DIA as PIN_DIA
from dt_crank_hub_geometry import AXIAL_PIN_LENGTH as PIN_LEN  # noqa: F401 -- re-exported to the build

UNIT = "in"
SKU = "98381A487"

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
# (Ø 5/32") with no narration callout below it (rule 4 / rule 7; general note
# states DIAMETER AS SUPPLIED, and MHA-DT-00 owns the bonded seam installation).
# #2380: 98381A487 is a through-hardened alloy steel dowel pin (not hacksaw/HSS
# cuttable); title block FINISH specifies "ground end, oiled" (rule 7 forbids
# repeating method/finish in the note), and the note keeps the stock line and
# the geometric requirement to preserve one factory chamfered end.
DRAWING_NOTES = (
    f"MADE FROM McMASTER-CARR {SKU} DOWEL PIN; DIAMETER AS SUPPLIED.\n"
    "KEEP FACTORY CHAMFERED END."
)

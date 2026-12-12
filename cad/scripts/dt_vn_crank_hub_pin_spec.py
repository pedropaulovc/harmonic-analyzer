r"""Pure-data contract for the MHA-DT-VN-59 axial arm-to-hub seam pin.

Cut from a McMaster-Carr 98381A487 alloy-steel dowel pin (5/32 x 1/2,
Ø.1563 +.0001/+.0003, Round x Chamfer ends; dt_crank_hub_geometry).  The
diameter is the pin's as supplied; only the length is made here.
"""

from __future__ import annotations

import _config
from _package_units import drawing_unit
from dt_crank_hub_geometry import AXIAL_PIN_DIA as PIN_DIA
from dt_crank_hub_geometry import AXIAL_PIN_LENGTH as PIN_LEN  # noqa: F401 -- re-exported to the build

UNIT = drawing_unit("parts/dt-vn-crank-hub-pin", _config.parts("dt-vn-crank-hub-pin"))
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

# The fit and its mates (by drawing number, rule 4) sit under the diameter
# they govern, in two lines of words (rule 7); the seam's 5/32 drill is the
# arm's and hub's callout, the pin bonded in it (fit audit 2026-11-23,
# MHA-DT-06_DT-31.seam_pin: the hub joint is bonded under question 21, so the
# seam's reamed drive fit and its .1562 reamer go), and the .17 seam keeps the cut pin out of the hub
# bore.  Which end goes out and the flush acceptance are assembly facts:
# MHA-DT-00 bonds the pin (rule 7 narration, fan-out screen
# 20261107T081227004Z).
PIN_DIA_CALLOUT = "\n".join(
    (
        "BONDED IN HOLE ACROSS JOINT",
        "OF MHA-DT-06 AND MHA-DT-31",
    )
)
# #2380: 98381A487 is a through-hardened alloy steel dowel pin (not hacksaw/HSS
# cuttable); title block FINISH specifies "ground end, oiled" (rule 7 forbids
# repeating method/finish in the note), and the note keeps the stock line and
# the geometric requirement to preserve one factory chamfered end.
DRAWING_NOTES = (
    f"MADE FROM McMASTER-CARR {SKU} DOWEL PIN; DIAMETER AS SUPPLIED.\n"
    "KEEP FACTORY CHAMFERED END."
)

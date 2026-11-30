r"""Pure-data dimensional contract shared by the pen hanger alignment pin
(MHA-PN-08) and its manufacturing drawing.

PURE DATA, no SolidWorks/COM imports.  Two plain 1/16 in drill-rod pins cut to
length, bonded (LOCTITE 638) into MHA-MG-08's match-drilled blind holes and
slip-fitted through MHA-PN-02's #52 holes at assembly.
"""

from __future__ import annotations

from pn_pen_hanger_pin_geometry import (
    BAR_EMBED_BAND as BAR_EMBED_BAND,
    BAR_EMBED_DEPTH as BAR_EMBED_DEPTH,
    PIN_DIA as PIN_DIA,
    PIN_DIA_BAND as PIN_DIA_BAND,
    PIN_LEN as PIN_LEN,
    PIN_LEN_BAND as PIN_LEN_BAND,
    UNIT as UNIT,
)

BAR_NUMBER = "MHA-MG-08"
HANGER_NUMBER = "MHA-PN-02"
PIN_NUMBER = "MHA-PN-08"

# drawing-guidelines.md rule 11 (turned parts read like the lathe): both
# dimensions live on the revolved half-profile, so the diameter prints on the
# side view beside the length, not on the end view.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "PinProfile": {"PinDia", "PinLen"},
}

# Decimal places ARE the tolerance statement (drawing-guidelines.md rule 3).
# Four on the 1/16 in stock diameter so the printed REF nominal is .0625; two
# on the cut length (.37 +/-.01).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "PinProfile": {"PinDia": 4, "PinLen": 2},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked dimension must state its decimal places")

# drawing-guidelines.md rule 4: a diameter bought to size and never cut prints
# the stock as REF "(Ø.0625)", with no band of its own.
PIN_DIA_CALLOUT = "\n".join(
    (
        "1/16 DRILL ROD, AS SUPPLIED;",
        f"BONDED IN {BAR_NUMBER}, SLIP IN {HANGER_NUMBER}",
    )
)
PIN_LEN_CALLOUT = "CUT LENGTH"
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 4:1"

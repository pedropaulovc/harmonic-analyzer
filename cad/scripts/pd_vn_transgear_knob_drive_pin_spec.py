r"""MHA-PD-VN-54 transgear-knob-drive-pin: McMaster 98381A433 stock dowel.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure.  Two are pressed into the brass knob drive collar (MHA-PD-22) and
stand ``_sprocket_seat_geometry.DRIVE_PIN_PROUD`` out of its front (seat)
face, where the removable sprocket's two holes drop over them.  The knob
takes the 3/16 length of the crank's 3/32 dowel, and its holes are reamed
THROUGH the collar body, the press depth set from the seat face by a stop.

Catalogue: 3/32 x 3/16 alloy-steel dowel, Round x Chamfer ends; the size row
and the diameter tolerance are ``diagnostics.diag_mcmaster_dowel``'s.

Part frame: axis local +Y through the origin; the pressed (chamfered) end
face at y = 0, the rounded lead end at y = LENGTH.
"""

from __future__ import annotations

import _config
from _mcmaster_98381a433 import (
    DIA_BAND_IN,  # noqa: F401  # re-exported: catalogue diameter tolerance (in)
    DOWEL_SIZE,
    MM_PER_IN,  # noqa: F401  # re-exported with the inch band
)
from _package_units import drawing_unit
from _sprocket_seat_geometry import DRIVE_PIN_DIA, DRIVE_PIN_PROUD, PLATE, PLATE_BAND
from _supplier_pin_data import SupplierPinReference

SKU = "98381A433"
DIA, LENGTH = DOWEL_SIZE  # 2.38125 x 4.7625
if abs(DIA - DRIVE_PIN_DIA) > 1e-12:
    raise AssertionError(f"{SKU} is not the seat interface's drive pin")

# No floor sets the depth in a through hole: the fitter presses each pin in
# from the seat face onto a stop that leaves it DRIVE_PIN_PROUD out, within
# PROUD_RANGE (MHA-PD-00's collar-pins-pressed step prints it): the printed
# .094 at the title block's .XXX +/-.005, .089-.099.  Delegated ruling
# (coordinator) 2026-11-29, no precedent, rule 4 default; no engagement
# floor on record; owner review #2144 (machinist review of a9e7b6ebbb: the
# former .091-.098 was tighter than the title block with no mate earning
# it).  The tip-inset check below still
# holds at .099 against the thinnest wheel.  The stop sets the tip, so the
# dowel's length grade moves only the pressed end, inside the collar
# (pd_transgear_drive_collar_spec checks it).
PROUD_PRINTED = 2.3876  # .094, DRIVE_PIN_PROUD on the .001 grid
PROUD_TOLERANCE = 0.127  # .005
PROUD_RANGE = (PROUD_PRINTED - PROUD_TOLERANCE, PROUD_PRINTED + PROUD_TOLERANCE)
if not PROUD_RANGE[0] < DRIVE_PIN_PROUD < PROUD_RANGE[1]:
    raise AssertionError("the model's proud leaves the printed band")
# The nominal pin's pressed end stands this far behind the seat face, inside
# the MHA-PD-22 collar's through hole: the press fit's engaged length.
PRESS_DEPTH = LENGTH - DRIVE_PIN_PROUD  # 2.3625

# The thumbnut's Ø14 neck clamps the T24 on its front face and covers the
# inner half of each pin hole, so a tip standing past that face would take
# the clamp off the wheel.  The highest-set pin stays inside the THINNEST
# wheel by at least .004.
THINNEST_PLATE = PLATE + min(PLATE_BAND)  # 2.7
TIP_INSET_MIN = 0.1016  # .004


def checked_tip_inset(proud_max: float, plate_min: float) -> float:
    """Air from the highest pin tip back to the thinnest wheel's front face,
    where the thumbnut's neck bears; raises below ``TIP_INSET_MIN``."""
    inset = plate_min - proud_max
    if inset < TIP_INSET_MIN - 1e-9:
        raise AssertionError(
            f"a knob drive pin {proud_max:.3f} proud reaches within {inset:.3f} of"
            f" the {plate_min:.2f} wheel's front face (thumbnut clamp)"
        )
    return inset


TIP_INSET_WORST = checked_tip_inset(max(PROUD_RANGE), THINNEST_PLATE)  # 0.185

# Inspected McMaster engineering drawing, 2026-10-19. Exact 3/16 length
# remains .1875 in; supplier presentation is .188 at three decimal places.
# The .0937 source nominal uses equivalent .0938/.0940 native limits
# because exact 3/32 geometry must not be rounded to a print literal.
# The catalogue-derived DIA_BAND_IN and all fit controls remain unchanged.
SUPPLIER_REFERENCE = SupplierPinReference(
    sku=SKU,
    units="in",
    diameter_mm=DIA,
    length_mm=LENGTH,
    diameter_precision=4,
    length_precision=3,
    sheet_unit=drawing_unit(
        "parts/pd-vn-transgear-knob-drive-pin", _config.parts("pd-vn-transgear-knob-drive-pin")
    ),
)

r"""Pure-data contract for MHA-DT-12-TL-02, the cam fixture's clock pin.

Shop tooling for the cylinder-gear cam-turning kit MHA-DT-12-TL-00 (owner
ruling 2026-11-30, Pedro, on the tooling panel review: the clock pin is made,
not bought). A stepped pin turned in one chucking from the owned 1/16 O1
drill rod (``stock.drill-rod-1-16``, .0625 +/-.0005, annealed, used as is, no
heat treat): its shank is pressed to the floor of the MHA-DT-12-TL-01 body's
.0615 ream and its tip stands in each cylinder gear's notched tooth space.
The press, the stand-out and the phase the tip sets are the fixture's
(``dt_cylinder_gear_tl_cam_fixture_spec``).

- Tip: Ø.0375 +/-.0010 (the turned-diameter row of "What the shop holds"),
  .090 long at the title block's .XXX. Its size sets the pin's play in the
  notched tooth space, which the fixture's phase budget reads.
- Shank: made to fit (drawing-guidelines rule 4, form 2): turned last to
  press into the .0615 ream of MHA-DT-12-TL-01, which names this pin as its
  press mate and prints the acceptance. Its size prints as REF, line to line
  with the ream (SHANK_DIA), and carries no band. .190 long at .XXX.
- Tip circular runout .001 to datum A, the shank: the tip's centre is the
  clock-pin station that sets every gear's cam phase (rule 5's cams), and
  the shank is what the ream locates.

Part frame: axis local +Y through the origin; the shank's end face (pressed
onto the ream's floor) at y = 0, the shoulder at y = SHANK_LENGTH, the tip's
end at y = PIN_LENGTH. Edge breaks are the title block's.

PURE DATA, no SolidWorks/COM imports.
"""

from __future__ import annotations

import math

import _config
from _package_units import drawing_unit
from _printed_tolerance import printed_band_mm

PART_NAME = "dt-cylinder-gear-tl-cam-clock-pin"
# Literal row names, so the recipe tracks exactly these registry rows.
_ROW = _config.parts("dt-cylinder-gear-tl-cam-clock-pin")
if PART_NAME != "dt-cylinder-gear-tl-cam-clock-pin":
    raise AssertionError("PART_NAME and the registry row it reads disagree")
NUMBER = str(_ROW["number"])
UNIT = drawing_unit("parts/dt-cylinder-gear-tl-cam-clock-pin", _ROW)
FIXTURE_NUMBER = str(_config.parts("dt-cylinder-gear-tl-cam-fixture")["number"])
INCH = 25.4

# --- The pin -------------------------------------------------------------------
TIP_DIA = 0.0375 * INCH
TIP_DIA_PLACES = 4
TIP_DIA_BAND_IN = (0.0010, -0.0010)  # (upper, lower)
TIP_DIA_TOLERANCE = TIP_DIA_BAND_IN[0] * INCH  # symmetric, mm
TIP_DIA_MIN = TIP_DIA + TIP_DIA_BAND_IN[1] * INCH
TIP_DIA_MAX = TIP_DIA + TIP_DIA_BAND_IN[0] * INCH
if TIP_DIA_BAND_IN[0] != -TIP_DIA_BAND_IN[1]:
    raise AssertionError("the clock pin's tip band is printed symmetric")

LENGTH_PLACES = 3
TIP_LENGTH = 0.090 * INCH
TIP_LENGTH_BAND = printed_band_mm(LENGTH_PLACES, unit=UNIT)
SHANK_LENGTH = 0.190 * INCH
SHANK_LENGTH_BAND = printed_band_mm(LENGTH_PLACES, unit=UNIT)
PIN_LENGTH = TIP_LENGTH + SHANK_LENGTH

# Made to fit the .0615 ream (rule 4, form 2): line to line with the ream in
# the model, printed REF at four places, no band.
SHANK_DIA = 0.0615 * INCH
SHANK_DIA_PLACES = 4

for _value, _places in (
    (TIP_DIA, TIP_DIA_PLACES),
    (SHANK_DIA, SHANK_DIA_PLACES),
    (TIP_LENGTH, LENGTH_PLACES),
    (SHANK_LENGTH, LENGTH_PLACES),
):
    _step = INCH * 10.0**-_places
    if abs(round(_value / _step) * _step - _value) > 1e-9:
        raise AssertionError(f"{_value} mm is off its {_places}-place inch grid")
# Turned from the 1/16 rod: the shank and the tip both clean up inside it.
STOCK_DIA = 0.0625 * INCH
STOCK_DIA_MIN = (0.0625 - 0.0005) * INCH
if not SHANK_DIA < STOCK_DIA_MIN:
    raise AssertionError("the shank does not clean up on the 1/16 drill rod")
if not TIP_DIA_MAX < SHANK_DIA:
    raise AssertionError("the tip does not step down from the shank")

# --- Geometric control (rule 5: the tip clocks the cam phase) -------------------
SHANK_DATUM = "A"
GEOMETRIC_TOLERANCES_IN: dict[str, str] = {
    "tip circular runout to shank": ".001",
}
GEOMETRIC_TOLERANCES_MM: dict[str, float] = {
    key: float(value) * INCH for key, value in GEOMETRIC_TOLERANCES_IN.items()
}
TIP_RUNOUT_TIR = GEOMETRIC_TOLERANCES_MM["tip circular runout to shank"]

# --- Drawing contract: the PART owns places, bands, references and callouts ---
PROFILE = "PinProfile"
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    PROFILE: {"TipDia", "TipLength", "ShankDia", "ShankLength"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    PROFILE: {
        "TipDia": TIP_DIA_PLACES,
        "TipLength": LENGTH_PLACES,
        "ShankDia": SHANK_DIA_PLACES,
        "ShankLength": LENGTH_PLACES,
    },
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places for dims in DRAWING_PRECISION.values() for name, places in dims.items()
}
for _feature, _names in DRAWING_DIMENSIONS.items():
    if set(DRAWING_PRECISION[_feature]) != _names:
        raise AssertionError(f"{_feature}: every marked dimension needs authored places")
# The one explicit band the model carries; both lengths take the title
# block's .XXX row and the shank prints REF.
MODEL_BANDS_MM: dict[tuple[str, str], float] = {
    (PROFILE, "TipDia"): TIP_DIA_TOLERANCE,
}
# The shank's value is bracketed as a reference (the ch_rocker_hub land's
# prefix and suffix), so its callout below does not read as reference too.
REFERENCE_DIMENSIONS: dict[str, frozenset[str]] = {PROFILE: frozenset({"ShankDia"})}
REFERENCE_PREFIX = "(<MOD-DIAM>"
REFERENCE_SUFFIX = ")"
# Callouts the PART authors below each value (#1942): the shank names the
# ream it is turned to; TL-01's ream callout prints the press's acceptance.
DIMENSION_CALLOUTS: dict[str, dict[str, str]] = {
    PROFILE: {"ShankDia": f"TURNED TO PRESS IN\n{FIXTURE_NUMBER}"},
}
DIMENSION_CALLOUTS_BY_NAME: dict[str, str] = {
    name: text for callouts in DIMENSION_CALLOUTS.values() for name, text in callouts.items()
}
# The sheet prints no manufacturing note: material is the title block's and
# every requirement is a dimension, its band, its callout or the frame.
DRAWING_NOTES = ""

# Analytic volume (mm^3): two cylinders.
V_PIN = math.pi / 4.0 * (SHANK_DIA**2 * SHANK_LENGTH + TIP_DIA**2 * TIP_LENGTH)

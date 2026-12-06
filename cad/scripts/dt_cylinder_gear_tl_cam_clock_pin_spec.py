r"""Pure-data contract for MHA-DT-12-TL-02, the cam fixture's clock pin.

Shop tooling for the cylinder-gear cam-turning kit MHA-DT-12-TL-00 (owner
ruling 2026-11-30, Pedro, on the tooling panel review: the clock pin is made,
not bought). A stepped pin turned in a slit brass bush from the owned 1/16 O1
drill rod (``stock.drill-rod-1-16``, .0625 +/-.0005, annealed, used as is, no
heat treat): its shank slides with no shake into the MHA-DT-12-TL-01 body's
.0615 ream, bonded to its floor with Loctite 638 (owner ruling 2026-11-30,
Pedro, A: it replaces the press of Q2 B, which the annealed 1/16 pin cannot
take), and its tip stands in each cylinder gear's notched tooth space. The
bond, the stand-out and the phase the tip sets are the fixture's
(``dt_cylinder_gear_tl_cam_fixture_spec``).

- Tip: Ø.0375 +/-.0010 (the turned-diameter row of "What the shop holds").
  Its size sets the pin's play in the notched tooth space, which the
  fixture's phase budget reads (necessity register N-01).
- Shank: made to fit (drawing-guidelines rule 4, form 2): turned last to
  slide into the .0615 ream of MHA-DT-12-TL-01 with no shake, .0001-.0003
  under the miked reamer (SHANK_UNDER_REAMER). Its size prints as REF, line
  to line with the ream (SHANK_DIA), and carries no band; its callout names
  the mate and the acceptance, printed once, here, on the member made last.
- Lengths from the shank's end face, the datum end (rules 10 and 11): the
  overall .280 and the shoulder .190, each at the title block's .XXX. The
  overall sets how far the tip stands in the tooth space and the shoulder
  keeps below TL-01's face (necessity register N-03); the tip's .090 is
  their difference and does not print.
- Tip circular runout .001 to datum A, the shank: the tip's centre is the
  clock-pin station that sets every gear's cam phase (rule 5's cams), and
  the shank is what the ream locates (necessity register N-02).

Part frame: axis local +Y through the origin; the shank's end face (bonded
on the ream's floor) at y = 0, the shoulder at y = SHANK_LENGTH, the tip's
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
SHANK_LENGTH = 0.190 * INCH
SHANK_LENGTH_BAND = printed_band_mm(LENGTH_PLACES, unit=UNIT)
PIN_LENGTH = 0.280 * INCH
PIN_LENGTH_BAND = printed_band_mm(LENGTH_PLACES, unit=UNIT)
# The tip's length, the overall less the shoulder: modelled, not printed.
TIP_LENGTH = PIN_LENGTH - SHANK_LENGTH

# Made to fit the .0615 ream (rule 4, form 2): line to line with the ream in
# the model, printed REF at four places, no band. Turned to slide in with no
# shake: (least, greatest) diametral clearance under the miked reamer, which
# the fixture's phase budget reads as the bonded pin's float.
SHANK_DIA = 0.0615 * INCH
SHANK_DIA_PLACES = 4
SHANK_UNDER_REAMER = (0.0001 * INCH, 0.0003 * INCH)

for _value, _places in (
    (TIP_DIA, TIP_DIA_PLACES),
    (SHANK_DIA, SHANK_DIA_PLACES),
    (PIN_LENGTH, LENGTH_PLACES),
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
    PROFILE: {"TipDia", "PinLength", "ShankDia", "ShankLength"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    PROFILE: {
        "TipDia": TIP_DIA_PLACES,
        "PinLength": LENGTH_PLACES,
        "ShankDia": SHANK_DIA_PLACES,
        "ShankLength": LENGTH_PLACES,
    },
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places for dims in DRAWING_PRECISION.values() for name, places in dims.items()
}
for _feature, _names in DRAWING_DIMENSIONS.items():
    if set(DRAWING_PRECISION[_feature]) != _names:
        raise AssertionError(
            f"{_feature}: every marked dimension needs authored places"
        )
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
# Callouts the PART authors below each value (#1942), each at most two word
# lines (rule 7). The shank is made last, so its callout names the mate (by
# its short form in the MHA-DT-12-TL-00 kit, and its name) and prints the
# slip fit's acceptance (rule 4). The tip names what it locates in: the
# notched tooth space of each gear it clocks (by the gear's own number).
_KIT_PREFIX = NUMBER[: NUMBER.index("-TL-") + 1]
if not FIXTURE_NUMBER.startswith(_KIT_PREFIX):
    raise AssertionError(f"{FIXTURE_NUMBER} is not a member of {_KIT_PREFIX}TL-00")
FIXTURE_SHORT_FORM = FIXTURE_NUMBER.removeprefix(_KIT_PREFIX)
GEAR_NUMBER = str(_config.parts("dt-cylinder-gear")["number"])
DIMENSION_CALLOUTS: dict[str, dict[str, str]] = {
    PROFILE: {
        "ShankDia": (f"SLIDES INTO {FIXTURE_SHORT_FORM} CAM\nFIXTURE BODY, NO SHAKE"),
        # Not a fit (machinist review r4): the tip's size sets where each gear
        # seats on its flank, the cam phase a trial in the space cannot read
        # (necessity register N-01), so it keeps its band. Its reason is one
        # line of at most six words beyond the gear's number (rule 7).
        "TipDia": f"SETS {GEAR_NUMBER} CAM PHASE",
    },
}
if any(text.count("\n") > 1 for text in DIMENSION_CALLOUTS[PROFILE].values()):
    raise AssertionError("a clock pin callout runs past rule 7's two word lines")
DIMENSION_CALLOUTS_BY_NAME: dict[str, str] = {
    name: text
    for callouts in DIMENSION_CALLOUTS.values()
    for name, text in callouts.items()
}
# The sheet prints no manufacturing note: material is the title block's and
# every requirement is a dimension, its band, its callout or the frame.
DRAWING_NOTES = ""

# Analytic volume (mm^3): two cylinders.
V_PIN = math.pi / 4.0 * (SHANK_DIA**2 * SHANK_LENGTH + TIP_DIA**2 * TIP_LENGTH)

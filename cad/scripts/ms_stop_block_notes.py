"""Measuring-stick stop block (MHA-MS-02): the sheet's numbered notes, printed by
``draw_ms_stop_block`` and read by the feature export (export_features).

Kept out of ``ms_stop_spec``, which the block's and its stop plate's native
recipes share, so neither re-keys on a notes-only change (the drawing and the
feature bundle do), as ``sh_column_clamp_back_notes``.
"""

from __future__ import annotations

import math

import _config
import ms_stop_spec as spec
from _printed_tolerance import angular_band_deg, printed_band_mm

_IN = 25.4

# Rule 4: the rebate is one feature with two tight size bands and a tight
# roof-to-back corner limit (R.003 MAX), so all three carry SEE NOTE 1 and the
# one numbered note names the stick that slides in it.
REBATE_NOTE_NUMBER = 1
REBATE_NOTE = (
    f"{REBATE_NOTE_NUMBER}. SLIDING FIT ON "
    f"{_config.parts('ms-stick')['number']} MEASURING STICK"
)

# Rule 17 / rule 20 shortfall at the cantilevered roof's outer .04 x 45 deg
# chamfered corners (owner ruling 2026-12-13 (Pedro), Option C; MHA-MS-02
# RV-01). The .04 leg is horizontal along the top face and the 45 deg angle is
# measured down from that face, so the worst-case vertical chamfer drop at the
# end face is (.04 + .01) * tan(45 deg + 1 deg), leaving .080 - .050 * tan(46)
# = .0282 in, rounded DOWN to .001 in so the sheet never states more web than
# the printed bands guarantee.
ROOF_CHAMFER_SIZE_MAX = spec.ROOF_END_CHAMFER + printed_band_mm(
    spec.BLOCK_DRAWING_PRECISION_BY_NAME["RoofChamferSize"], unit=spec.UNIT
)
ROOF_CHAMFER_ANGLE_MAX_DEG = spec.ROOF_CHAMFER_ANGLE + angular_band_deg(unit=spec.UNIT)
ROOF_END_WEB_WORST = spec.ROOF_THICKNESS_MIN - ROOF_CHAMFER_SIZE_MAX * math.tan(
    math.radians(ROOF_CHAMFER_ANGLE_MAX_DEG)
)
_WEB_PLACES = 3
ROOF_END_WEB_MIN = (
    math.floor(ROOF_END_WEB_WORST / _IN * 10**_WEB_PLACES + 1e-9)
    / 10**_WEB_PLACES
    * _IN
)
ROOF_END_WEB_ACCEPTED_MIN = 0.028 * _IN
assert ROOF_END_WEB_WORST >= ROOF_END_WEB_ACCEPTED_MIN
assert ROOF_END_WEB_MIN >= ROOF_END_WEB_ACCEPTED_MIN

_ROOF_END_WEB_TEXT = f"{ROOF_END_WEB_MIN / _IN:.{_WEB_PLACES}f}".removeprefix("0")
ROOF_END_WEB_NOTE_NUMBER = 2
ROOF_END_WEB_TEXT = f"ROOF END WEB {_ROOF_END_WEB_TEXT} MIN"
ROOF_END_WEB_NOTE = f"{ROOF_END_WEB_NOTE_NUMBER}. {ROOF_END_WEB_TEXT}"
ROOF_CHAMFER_ANGLE_PREFIX = "2X "
DRAWING_NOTES = f"{REBATE_NOTE}\n{ROOF_END_WEB_NOTE}"

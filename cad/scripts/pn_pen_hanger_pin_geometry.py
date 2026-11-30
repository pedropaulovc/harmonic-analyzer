r"""Geometry-only contract for the pen hanger alignment pin (MHA-PN-08).

Two solid 1/16 in drill-rod pins (qty 2) locate the MHA-PN-02 pen hanger strap
on the MHA-MG-08 wheel bar between its two #4-40 mounting screws (engineerguy
operation video 4/4, 9:30; owner decision 2026-11-29).  At assembly, after the
hanger is squared and clamped on the bar, the two holes are match-drilled 1/16
through the strap .25 in blind into the bar, the strap holes are opened to #52
for a slip fit, and the pins are bonded (LOCTITE 638) to the floor of the bar's
blind holes.

Layout: pin axis along local X, centred on the origin (x +-PIN_LEN/2).
"""

from __future__ import annotations

import _config
from _package_units import drawing_unit
from _printed_tolerance import printed_band_mm

UNIT = drawing_unit("parts/pn-pen-hanger-pin", _config.parts("pn-pen-hanger-pin"))

# 1/16 in oil-hardening O1 drill rod as supplied (McMaster 8893K115,
# stock.drill-rod-1-16 on hand: +/-.0005 in).
PIN_DIA = 25.4 / 16.0  # 1.5875 mm (.0625 in)
PIN_DIA_BAND = (0.0005 * 25.4, -0.0005 * 25.4)  # +/-.0005 in

# Cut length on the .01 in grid (.37 in = 9.398 mm, title block .XX +/-.01 ->
# .36..0.38 in).  Seated to the floor of MHA-MG-08's .25 (+/-.01) blind hole:
# - engagement in MHA-MG-08 >= .240 in (3.84D >= 1.5D);
# - engagement in MHA-PN-02 (.125 +/-.003 strap) >= .360 - .260 = .100 in
#   (1.60D >= 1.5D);
# - nominal outer end sits .005 in inside the strap front (.370 - .250 = .120),
#   and at worst (.380 - .240 = .140 on .122 strap) stands .018 proud, well
#   under the adjacent .107 fillister screw heads.
PIN_LEN = 9.398  # .37 in
PIN_LEN_BAND = printed_band_mm(2, unit=UNIT)  # +/-.01 in
BAR_EMBED_DEPTH = 6.35  # .25 in blind hole in MHA-MG-08
BAR_EMBED_BAND = printed_band_mm(2, unit=UNIT)  # +/-.01 in

if BAR_EMBED_DEPTH - BAR_EMBED_BAND < 1.5 * PIN_DIA:
    raise AssertionError("pen hanger pin embeds under 1.5D in MHA-MG-08")
if (PIN_LEN - PIN_LEN_BAND) - (BAR_EMBED_DEPTH + BAR_EMBED_BAND) < 1.5 * PIN_DIA:
    raise AssertionError("pen hanger pin engages under 1.5D in MHA-PN-02")

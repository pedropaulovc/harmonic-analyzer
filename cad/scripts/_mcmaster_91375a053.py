"""Pure 91375A053 cup-point set screw dimensions; isolate this SKU's cache inputs.

The recipe models no thread (#2886), so the part saves no supplier
reference dimensions.
"""

IN = 25.4
# Live product page read 2026-11-29 (https://www.mcmaster.com/91375A053/):
# black-oxide alloy steel cup-tip set screw, 0-80 UNF, Class 3A, 5/32 in
# long, hex drive 0.028 in, Rockwell C45, ASME B18.3 / ASTM F912.
MAJOR_DIA = 0.060 * IN  # "Screw Size Decimal Equivalent" 0.060 in
PITCH = IN / 80.0
LENGTH = 5.0 / 32.0 * IN  # 3.96875, cup end to socket face
HEX_AF = 0.028 * IN  # "Drive Size" 0.028 in
# ASME B18.3 (MSC Industrial, "Inch Series Socket Set Screws",
# https://www1.mscdirect.com/PDF/FASTENERS/SocketSetScrews.pdf): the #0
# cup point's diameter 0.033 in max, and every length to 5/8 in +/-0.01.
CUP_DIA = 0.033 * IN
LENGTH_TOL = 0.01 * IN

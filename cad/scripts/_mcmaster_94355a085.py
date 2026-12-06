"""Pure 94355A085 flat-point set screw dimensions; isolate this SKU's cache inputs.

The recipe models no thread (#2886), so the part saves no supplier
reference dimensions.
"""

IN = 25.4
# Live product page read 2026-12-06 (https://www.mcmaster.com/94355A085/):
# 18-8 stainless steel flat-tip set screw, 2-56 UNC, Class 3A, 3/16 in long,
# hex drive 0.035 in, Rockwell B80, ASME B18.3.
MAJOR_DIA = 0.086 * IN  # "Screw Size Decimal Equivalent" 0.086 in
PITCH = IN / 56.0
LENGTH = 3.0 / 16.0 * IN  # 4.7625, flat point to socket face
HEX_AF = 0.035 * IN  # "Drive Size" 0.035 in
# ASME B18.3-2012 Table 14 (https://www.finesz.com/pic/ASME%20B18.3.pdf,
# corroborated by https://fullerfasteners.com/tech/ansi-asme-b18-3-specifications-hex-socket-set-screws-flat-point/):
# the #2 flat point's diameter .039-.047 in, and every length to 5/8 in
# +/-0.01.
POINT_DIA = 0.047 * IN
POINT_DIA_MIN = 0.039 * IN
LENGTH_TOL = 0.01 * IN

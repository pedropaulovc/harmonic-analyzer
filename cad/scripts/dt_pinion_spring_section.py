r"""Strip section of the MHA-DT-24 pinion return leaf spring.

Split out of ``pinion_spring_geometry`` (Main, 2026-09-24): the swing-rig
layout (``SPRING_Z`` follows the pad and strip widths: the pad is set a
gage leaf off the back block) and the harmonic base (the foot screw passes
through the thickness, at its station east of the pivot) read only the section, so a change to the
spring's formed profile re-keys neither the layout importers nor the base.
"""

from __future__ import annotations


MM_PER_IN = 25.4
# #290: the sheet prints decimal inch; the rig layout and the drive train read
# its printed rows through this unit.
UNIT = "in"

# C26000 H02 (half-hard) brass, 0.032 in, cut 1/4 in wide from the platen
# clips' sheet (stock.c260-sheet-032-6x6, McMaster-Carr 8956K425; owner ruling
# 2026-12-20, #4712: "dt-pinion-spring should be made of brass; probably same
# material as platen clips").  Replaces #859 ruling 4's 17-7 PH Condition C
# .015 strip.
THICK = 0.032 * MM_PER_IN  # 0.8128
WIDTH = 0.25 * MM_PER_IN  # 6.35
# The thickness band is (upper, lower) deviations in mm, read through
# ``_fit_deviations.deviations``: .032 +/-.002, the band the same C26000 H02
# stock carries on MHA-PD-14 (pd_latch_hook_geometry SHEET_T_PLUS /
# SHEET_T_MINUS, McMaster-Carr 8859K86).  The cut width prints at .XX, so its
# readers take the band that print states
# (``_printed_tolerance.printed_deviations``).
THICK_BAND = (0.002 * MM_PER_IN, -0.002 * MM_PER_IN)
WIDTH_PLACES = 2  # StripWidth prints .XX (dt_pinion_spring_spec)

# Screw-down pad width (dt_pinion_spring_geometry has the rest of the pad).
# #290: .38, whose half (.19) is the printed hole station from the pad's edge.
PAD_WIDTH = 9.652  # .38
PAD_WIDTH_PLACES = 2  # PadWidth prints .XX (dt_pinion_spring_spec)

# The foot screw stands this far east of the swing pivot axis (O5, Main
# 2026-09-24, option c; dt_pinion_spring_geometry places the pad hole on it).
# The harmonic base seats the screw from it, so it lives with the section.
SCREW_EAST_OF_PIVOT = 20.0

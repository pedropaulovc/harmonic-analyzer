r"""Geometry-only contract for the pinion cam-follower pin."""

from __future__ import annotations

import math

# U27 (Main, 2026-09-23): a slip fit bonded with LOCTITE 638, not a press --
# the stud is cut from stock drill rod (U6 drum-to-arbor precedent).  #290
# (owner ruling, 2026-10-30): 5/32 O1 drill rod, McMaster-Carr 8893K162, whose
# page states .1563 +/-.0005 in (read live 2026-10-31), so the model carries
# the page value, not an exact 5/32.
PIN_DIA = 3.97002  # .1563
SEAT_LEN = 4.064  # .16, the MHA-DT-14 seat depth
# The outer crown: its radius prints .XX, and the sagitta follows from it.
CAP_RADIUS = 3.048  # .12
CAP_SAG = CAP_RADIUS - math.sqrt(CAP_RADIUS**2 - (PIN_DIA / 2.0) ** 2)
# The printed length is the faced overall, seated end to crown apex, on its
# .XX grid (drawing-guidelines.md [dwg.views.lathe]: lengths run from a faced
# end; machinist review of farm run 20261220T024302915Z, 3 of 3 runs: a .79
# to the crown root started on a blend edge). The shank to the crown root
# follows from it (.791; U28: the lift rod moved out to 18.5 from the pivot,
# about 16 proud of the seat).
OVERALL_LEN = 20.828  # .82
PIN_LEN = OVERALL_LEN - CAP_SAG

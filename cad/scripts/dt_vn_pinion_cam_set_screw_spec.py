r"""Pure stock specification for the MHA-DT-VN-72 pinion cam set screw.

McMaster 94355A085, 18-8 stainless steel hex socket flat-point set screw,
#2-56 UNC-3A x 3/16, Rockwell B80, ASME B18.3 (product page read live
2026-12-06; see ``_mcmaster_94355a085``).  One screw in each MHA-DT-23 cam's
#2-56 tap, its flat point on the MHA-DT-17 lift rod's flat (rule-23
retention, owner ruling 2026-11-07, PR #2248 option 2-A); the cam drawing
supplies it loose (note 1) and the cam set tightens and stakes it.  It was
an unnumbered ASME designation on the cam's note until 2026-12-06
(machinist review of #4168: rule 4 names every purchased part by number).

Frame: axis +Y, flat point at y = 0, socket face at y = LENGTH; the
assembly stands it point-first on the rod's flat.

This module reads no part: the joint is asserted in ``dt_pinion_cam_spec``.
"""

from __future__ import annotations

from _mcmaster_94355a085 import (
    HEX_AF,
    LENGTH,
    LENGTH_TOL,
    MAJOR_DIA,
    PITCH,
    POINT_DIA,
    POINT_DIA_MIN,
)

SKU = "94355A085"
THREAD = "#2-56"
# ASME B18.3 gives 3/16 nominal a .19 basic length (Table 14 notes 6 and 11),
# so the limits are .18-.20, as dt_pinion_cam_spec analyses them.
BASIC_LENGTH = round(LENGTH / 25.4, 2) * 25.4
LENGTH_LIMITS = (BASIC_LENGTH - LENGTH_TOL, BASIC_LENGTH + LENGTH_TOL)

__all__ = [
    "BASIC_LENGTH",
    "HEX_AF",
    "LENGTH",
    "LENGTH_LIMITS",
    "LENGTH_TOL",
    "MAJOR_DIA",
    "PITCH",
    "POINT_DIA",
    "POINT_DIA_MIN",
    "SKU",
    "THREAD",
]

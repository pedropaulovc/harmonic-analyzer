r"""Pure stock specification for the MHA-PD-VN-73 transgear hub set screw.

McMaster 91375A053, black-oxide alloy steel hex socket cup-point set screw,
#0-80 UNF-3A x 5/32, Rockwell C45, ASME B18.3 / ASTM F912 (product page read
live 2026-11-29; see ``_mcmaster_91375a053``).  One screw, radial on the
MHA-PD-17 hub's -Y side in its base step, cups onto the MHA-PD-10 feed
sleeve's D-flat and drives the hub (owner ruling 2026-11-29, #3902, H2,
refined for rules 17/18: the #2-56 of the first ruling leaves 0.94D of full
thread in the Ø.54 step; the #0-80 keeps 1.5D).  5/32 rather than 1/8: at
the worst flat and the shortest 1/8 screw its full thread stops short of
the hub's (1.36D), and the 5/32 spans the hub's whole full thread
(pd_transgear_disc_hub_spec.SET_SCREW_ENGAGEMENT_WORST).  The second screw
(owner ruling 2026-11-30, #3902 design F) sits radial in the MHA-PD-29 front
nut's #0-80 tap and locks the nut, its cup in a 3/64 spot drilled on the
MHA-PD-23 pin's tail through that tap at fit-up
(``pd_transgear_front_nut_spec``).

Frame: axis +Y, cup end at y = 0, socket face at y = LENGTH (the
91375A942 parts' frame); the assembly stands it cup-down on the flat.

This module reads no part: the joint is asserted in
``pd_transgear_disc_hub_spec``, which reads it.
"""

from __future__ import annotations

from _mcmaster_91375a053 import CUP_DIA, HEX_AF, LENGTH, LENGTH_TOL, MAJOR_DIA, PITCH

SKU = "91375A053"
THREAD = "#0-80"
# The plain cup-end chamfer below the first full thread, one pitch long, and
# the socket-end chamfer, .75 pitch (the 91375A family laws,
# diagnostics/diag_build_91375A942): neither is full thread.
POINT_LENGTH = PITCH
SOCKET_CHAMFER = 0.75 * PITCH
LENGTH_LIMITS = (LENGTH - LENGTH_TOL, LENGTH + LENGTH_TOL)

__all__ = [
    "CUP_DIA",
    "HEX_AF",
    "LENGTH",
    "LENGTH_LIMITS",
    "LENGTH_TOL",
    "MAJOR_DIA",
    "PITCH",
    "POINT_LENGTH",
    "SKU",
    "SOCKET_CHAMFER",
    "THREAD",
]

r"""Column-clamp-back nominal geometry -- the drawing-FREE constant block shared
by the part build, its ``_spec`` (drawing contract) and the paper-drive
assembly's clamp-screw stack checks.

PURE DATA, no SolidWorks/COM and no drawing imports.  Kept SEPARATE from
``sh_column_clamp_back_spec`` for the reason ``sh_column_clamp_front_geom``
gives: an assembly depends on whatever module it imports a constant from, so a
print-note edit must not move the assembly's recipe digest.

Envelope constants mirror ``_clamp_arc`` (the shared semi-arc builder) through
``sh_column_clamp_front_geom``; the offline drawing test pins the mirror.
"""

from __future__ import annotations

from _column_clamp_interface import ARC_DEPTH
from _hole_spec import HoleSpec, blind_cut_dia_mm

# Column axis to the back face: the front arc's own .685 (ARC_DEPTH), owner
# ruling 2026-12-18 (Pedro), so all six clamp blanks are one blank, faced to
# one depth, through the outside-face facing (cad/process/sh_column_clamp).
# The front's depth is not free: the shared platen-back plane fixes it for
# both clamped bars, so the back grows to it (was .610, user ruling
# 2026-10-14; .551 before that).
DEPTH = ARC_DEPTH  # .685
# The mating face stops this far short of the column axis (user ruling
# 2026-10-14). With both half-bores at Ø1.008 and both mating faces on the
# axis the faces met before the bores closed on the Ø1.000 column, so the
# clamp could not grip; the offset keeps a gap between the faces once the
# screws seat both bores on the column (sh_column_clamp_fit.GRIP_GAP_MIN).
GRIP_OFFSET = 0.508  # .020
BLOCK_DEPTH = DEPTH - GRIP_OFFSET  # .665: mating face to back face
# The Ø.164 clamp-screw shanks THREAD IN here (back arc = last in the stack):
# tapped #8-32 through (nearest UNC to the ~Ø4 screw; US customary fastener
# policy). The tapped length is BLOCK_DEPTH.
HOLE_SPEC = HoleSpec("tapped", "#8-32")
TAP_DRILL_DIA = blind_cut_dia_mm(HOLE_SPEC)

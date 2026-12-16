"""Rocker-arm-support casting section nominals.

PURE DATA, no imports: the trapezoid's half-extents, the through cavity's and
the window's (the opposed pockets') length and height halves, and the foot
thickness they leave. The part build authors the casting from these, the
drawing spec pins the foot-seat finish control to ``HALF_Y``,
``fr_harmonic_base_fasteners`` sizes the hold-down engagement from
``FOOT_THICKNESS``, and the frame, the drive train and the rocker-bracket seat
layout read the foot and wall -- all without importing the builder, whose
sketch, drawing-mark and PMI recipe would otherwise ride their cache keys
(#880, #743). Kept apart from ``fr_rocker_arm_support_spec`` (the world-placement
contract, which reads the machine anchors) so a placement edit does not re-key
the casting.

Local frame, as build_fr_rocker_arm_support draws it on the Right plane: Y is the
height with the foot at -HALF_Y, Z the wall thickness; X runs along the length.

The cavity and the pockets are rectangles, longer along X than tall: the
original's end posts read about 27.5 mm and its lip beside the pocket about
8 mm in book ch30 p008 (photo study against the p008 camera). The #1038
lengthening to 7.56 in had kept the source's 127 and 165.1 squares, so the
growth went into the posts (32.51 and 13.46); lengthening the cavity and the
pockets alone puts the stations back at 1.08 and .31 in off each end face.
Their heights, and so the foot and the top rail, are the source's.
"""

from __future__ import annotations

WIDE = 31.75  # foot half-width (local Z) at y = -HALF_Y
NARROW = 8.382  # .330: top half-width (local Z) at y = +HALF_Y; each flat edge .080 off its web face
HALF_Y = 88.9  # trapezoid half-height (Y); the foot is the -Y face at y = -HALF_Y
CAV_X = 68.58  # through cavity half-length (X): 137.16, 5.40 in
CAV_Y = 63.5  # through cavity half-height (Y): 127.0, the source's
BIG_X = 88.138  # window (pocket) half-length (X): 176.276, 6.94 in
BIG_Y = 82.55  # window (pocket) half-height (Y): 165.1, the source's
FOOT_THICKNESS = HALF_Y - BIG_Y

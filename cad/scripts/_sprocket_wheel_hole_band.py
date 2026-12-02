r"""MHA-PD-09's drive-pin hole location band, apart from the shared seat.

Owner ruling 2026-12-02 (Pedro), Q44 A, split the requirement by function:
each wheel hole prints .2756 +/-.0016 from the bore axis, looser than the
+/-.0009 MHA-DT-11 prints for its pins (``_sprocket_seat_geometry.
DRIVE_PIN_OFFSET_TOL``, unchanged).  The band is what the two stacks it
feeds allow: the bore-to-hole web (low side only; .018 MIN at .2740 with
both holes drilled to their largest, pd_transgear_removable_notes) and the
drive train's ANSI chain-plate air to MHA-DT-11's spigot (both sides,
through dt_crankshaft_spec.WHEEL_SEAT_FLOAT: 0.011 mm over its 0.010 mm
floor; +/-.0017 would cross it).  The dowels' slip into the holes is no
longer a spacing stack: it is the wheel sheet's fit requirement on its 2X
callout, accepted by the trial on both shafts' pins.

Its own module so the crankshaft's recipe reads it without the paper
drive's (pd_transgear_removable_spec) and without re-keying every part that
reads the shared seat.
"""

from __future__ import annotations

WHEEL_PIN_HOLE_OFFSET_TOL = 0.04064  # .0016

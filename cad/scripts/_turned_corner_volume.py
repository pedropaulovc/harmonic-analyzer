r"""The metal a fillet of radius r leaves in an inside corner: its spandrel,
(1 - pi/4) r^2 in section, whose centroid stands
r (10 - 3 pi) / (3 (4 - pi)) off each of the corner's two faces.

PURE DATA, no SolidWorks/COM imports: the turned arbors' specs book their
corner fillets into the finished volume their builders gate on.
"""

from __future__ import annotations

import math

SPANDREL_AREA_PER_R2 = 1.0 - math.pi / 4.0
SPANDREL_CENTROID_PER_R = (10.0 - 3.0 * math.pi) / (3.0 * (4.0 - math.pi))


def ring_fillet_volume_mm3(radius: float, corner_radius: float) -> float:
    """A fillet round a turned inside corner at ``corner_radius`` from the
    axis whose spandrel lies outside that radius (a shoulder's or a groove
    floor's root)."""
    centroid = corner_radius + radius * SPANDREL_CENTROID_PER_R
    return SPANDREL_AREA_PER_R2 * radius**2 * 2.0 * math.pi * centroid


def straight_fillet_volume_mm3(radius: float, length: float) -> float:
    """A fillet along a straight inside corner ``length`` long."""
    return SPANDREL_AREA_PER_R2 * radius**2 * length


def arc_fillet_volume_mm3(radius: float, arc_radius: float, angle_rad: float) -> float:
    """A fillet along an arc of ``arc_radius`` turning ``angle_rad``, its
    spandrel on the arc's concave side (a slot's rounded end)."""
    centroid = arc_radius - radius * SPANDREL_CENTROID_PER_R
    return SPANDREL_AREA_PER_R2 * radius**2 * angle_rad * centroid

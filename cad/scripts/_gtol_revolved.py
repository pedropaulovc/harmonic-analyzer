"""Revolved freeform face selector and matching behavior.

Separate from other selectors to keep edits local to specs that construct this type.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from _gtol_face import FaceGeometry

# swSurfaceTypes_e: a sketched spline revolved about an axis is a surface of
# revolution; a kernel may also store it as a B-spline surface.
SURFACE_BSURF = 4006
SURFACE_SREV = 4010


@dataclass(frozen=True)
class RevolvedFace:
    """The part's one freeform face of revolution (a revolved spline profile).

    The native inventory records no parameters for these surfaces, so the
    selector names the part's only face of either identity; a second one makes
    the match ambiguous and ``assign_feature_patches`` refuses it.
    """

    tolerance_mm: float = 0.05

    surface_identity: ClassVar[int] = SURFACE_SREV

    def matches(self, geometry: FaceGeometry) -> bool:
        return geometry.identity in (SURFACE_SREV, SURFACE_BSURF)

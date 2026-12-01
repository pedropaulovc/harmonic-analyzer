r"""Pure-data drawing contract for the magnifying-wheel drum (MHA-MG-10).

A brass ring bonded on the wheel's spigot; the lever wire wraps it. The
nominals and bands live in the drawing-FREE ``mg_wheel_drum_geom`` (the wheel
and the wire solvers import them); they are re-exported here for the build,
the drawing and the offline lockstep test.
"""

from __future__ import annotations

from _surface_finish import SurfaceFinishControl
from mg_wheel_drum_geom import (  # noqa: F401 (re-export)
    DRUM_BORE,
    DRUM_BORE_BAND,
    DRUM_BORE_CHAMFER,
    DRUM_BORE_CHAMFER_LIMITS,
    DRUM_BORE_CHAMFER_PLACES,
    DRUM_BORE_DRILL,
    DRUM_BORE_PLACES,
    DRUM_LEN,
    DRUM_LEN_PLACES,
    DRUM_OD,
    DRUM_OD_PLACES,
    UNIT,
)

# Marked model dimensions and the places the model authors on them
# (drawing-simplicity-policy.md `How the repository implements the guidelines`): the 1/2 drilled bore at three places (the
# DRILLED HOLES row), the length at three on the title block's .XXX row (its stated
# function: the stack on the wheel spigot), the O.D. on the title block's
# .XX row (the geom's WALL_WORST holds the wall under it), and the bore
# mouths' 45 deg chamfer (one native feature on both mouths) as its two
# three-place limits .005-.010 (the geom's DRUM_BORE_CHAMFER_LIMITS: the
# minimum clears the MHA-MG-05 spigot's root radius, the maximum is the title
# block's edge-break chamfer; ruling Q10, auto-selected after timeout
# 2026-12-01, owner may reverse; delegated ruling 2026-12-01, no precedent, owner review #2144).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "DrumProfile": {"DrumOd", "DrumBore", "DrumLen"},
    "BoreChamfer": {"BoreChamferSize"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "DrumProfile": {
        "DrumOd": DRUM_OD_PLACES,
        "DrumBore": DRUM_BORE_PLACES,
        "DrumLen": DRUM_LEN_PLACES,
    },
    "BoreChamfer": {"BoreChamferSize": DRUM_BORE_CHAMFER_PLACES},
}

# drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates): the bore is
# bonded on the wheel's spigot and neither runs nor slides; the drum seats
# axially on its face against the boss, so no surface carries a symbol.
SURFACE_FINISHES: tuple[SurfaceFinishControl, ...] = ()

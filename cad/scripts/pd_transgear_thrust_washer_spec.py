r"""MHA-PD-30 transgear-thrust-washer: the loose steel washer between the sleeve's nose and the front nut (R9-68).

Owner ruling 2026-11-30 (#3902, design F, hub re-read): a loose steel
thrust washer, Ø.45 x .060, bore #30, sits on the MHA-PD-23 pin between the
MHA-PD-10 sleeve's nose and the MHA-PD-29 front nut, so the thrust path
forward is steel nose -> steel washer -> brass nut.  The ruling takes
McMaster stock if a washer fits the shop's reading and makes it otherwise:
none does (read live 2026-11-30: every 1/8-bore steel washer near Ø7/16 is
.036-.047 thick, e.g. 94744A163, ASME B18.21.1 No. 4 Wide, .036-.045; the
1/8-bore ring shims stop at Ø1/4), so it is turned here, a fabricated part
with an MHA-PD number (subsystem-identities.md).  That ruling supersedes,
for this washer, the 2026-10-15 "every washer is a purchased part".

The washer turns free on the pin: it takes the turning nose's drag on its
rear face and slips on the locked nut at its front, whichever face slips
first.  The nut is set on a feeler between this washer and the nut's rear
face (transgear_cluster_fit.FLOAT_RANGE), so the washer's thickness is in no
air stack; it sets where the nut's rear face stands on the tail.

Frame: one revolve about local +Z; local z = 0 is the rear face (on the
nose), +Z toward the machine front.

PURE DATA: the build, the drawing and the stacks import it.
"""

from __future__ import annotations

import _config
import pd_transgear_pin_spec as PIN
from _gtol_planar import PlanarFace
from _hole_spec import HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    drilled_undersize_mm,
    printed_band_mm,
)
from _surface_finish import MACHINED_UM, SurfaceFinishControl

UNIT = drawing_unit(
    "parts/pd-transgear-thrust-washer", _config.parts("pd-transgear-thrust-washer")
)
NUMBER = _config.parts("pd-transgear-thrust-washer")["number"]
SLEEVE_NUMBER = _config.parts("pd-transgear-feed-pinion")["number"]
NUT_NUMBER = _config.parts("pd-transgear-front-nut")["number"]

OD = 11.43  # .45
OD_PLACES = 2
OD_MIN = OD - printed_band_mm(OD_PLACES, unit=UNIT)
OD_MAX = OD + printed_band_mm(OD_PLACES, unit=UNIT)
THICKNESS = 1.524  # .06
# .XX, the title block's row: the thickness is in no air stack (the nut is
# set on a feeler past it, transgear_cluster_fit), and its ±.01 only moves
# where the nut's rear face stands on the tail, which the nut's engagement
# and the pin tip's proudness hold at that band (pd_transgear_front_nut_spec).
THICKNESS_PLACES = 2
THICKNESS_MIN = THICKNESS - printed_band_mm(THICKNESS_PLACES, unit=UNIT)
THICKNESS_MAX = THICKNESS + printed_band_mm(THICKNESS_PLACES, unit=UNIT)
# The bore: a #30 drill, .1285, free on the Ø1/8 shank and the Ø.112 tail
# at the title block's DRILLED HOLES band; nothing locates on it.
# BORE_DIA is the drill's exact .1285 in: _hole_spec's #30 entry (3.264)
# rounds 3.2639 up, and with the DRILLED HOLES minus at zero the band would
# start above the #30 itself. The table stays the cross-check.
BORE_SPEC = HoleSpec("drilled_number", "#30")
NUMBER_30_DRILL_IN = 0.1285
BORE_DIA = NUMBER_30_DRILL_IN * 25.4  # 3.2639
if abs(BORE_DIA - blind_cut_dia_mm(BORE_SPEC)) > 0.001:
    raise AssertionError(f"{NUMBER}: BORE_DIA is not the #30 of _hole_spec's table")
BORE_PLACES = 4  # the #30's exact decimal (rule 3)
ID = BORE_DIA
ID_MIN = BORE_DIA - drilled_undersize_mm(unit=UNIT)
ID_MAX = BORE_DIA + drilled_oversize_mm(unit=UNIT)

WALL_WORST = (OD_MIN - ID_MAX) / 2.0
for _ok, _what in (
    (ID_MIN > PIN.DIA, "the #30 bore does not pass the MHA-PD-23 shank"),
    (WALL_WORST >= WALL_TARGET_MM, "the ring's wall is under the .080 target"),
):
    if not _ok:
        raise AssertionError(f"{NUMBER}: {_what}")

# drawing-guidelines.md rule 6: both faces run (the nose turns on the rear
# face, the front face may slip on the locked nut), each naming its mate
# (rule 7); the bore is a free drilled hole and carries none.
REAR_FACE_TARGET = f"THRUST FROM {SLEEVE_NUMBER}"
FRONT_FACE_TARGET = f"THRUST ON {NUT_NUMBER}"
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "nose_face",
        MACHINED_UM,
        PlanarFace((0.0, 0.0, -1.0), 0.0),
        production_method=REAR_FACE_TARGET,
        display_unit=UNIT,
    ),
    SurfaceFinishControl(
        "nut_face",
        MACHINED_UM,
        PlanarFace((0.0, 0.0, 1.0), THICKNESS),
        production_method=FRONT_FACE_TARGET,
        display_unit=UNIT,
    ),
)

# The O.D. and thickness print; the bore prints through its hole callout.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "WasherProfile": {"WasherOd"},
    "Washer": {"WasherThickness"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "WasherProfile": {"WasherOd": OD_PLACES},
    "Washer": {"WasherThickness": THICKNESS_PLACES},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError(f"every marked {NUMBER} dimension needs authored places")
REFERENCE_DIMENSIONS: frozenset[str] = frozenset()

ISOMETRIC_VIEW_SCALE = (4, 1)
ISOMETRIC_VIEW_NOTE = (
    f"ISOMETRIC VIEW SCALE {ISOMETRIC_VIEW_SCALE[0]}:{ISOMETRIC_VIEW_SCALE[1]}"
)

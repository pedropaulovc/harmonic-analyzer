r"""Pure-data contract for MHA-DT-12-TL-03, the cam fixture's clamp washer.

Shop tooling for the cylinder gears' cam turning kit MHA-DT-12-TL-00: the
washer under the clamp screw MHA-DT-12-TL-VN-52's head, bearing on each
MHA-DT-12 gear's cam face inside the cam circle while the cam is turned.
Owner ruling 2026-11-30 (Pedro, Q3): the bought 18-8 washer is replaced by a
thick washer turned from the owned 1/2 in 4140 bar (``stock.4140-round-1-2``,
pre-hardened 28-32 HRC as supplied, used as is), after the tooling panel
review (F3) found the .017-.047 commercial washer dished between the head and
the bore edge. The fixture (``dt_cylinder_gear_tl_cam_fixture_spec``) checks
its reach into the tool's sweep, its ring on the brass and its stiffness
(``WASHER_BEND_PSI`` against the pre-hardened 4140's yield) from the limits
here; the grade's reason is in the necessity register.

- OD: Ø.47 at the title block's .XX: at .46-.48 the fixture's tool-sweep,
  bearing and brass-margin checks all still hold, so it takes no third
  place (rule 4, 2026-11-30); its callout names the cam it stays inside.
- Bore: #9 drill (.1960) through, under DRILLED HOLES; it clears the 10-32
  screw and the wall to the OD is far over rule 17's target.
- Thickness: .045 at .XXX, off the .XX grid; the fixture's screw-engagement
  stack and its dishing check read both limits.
- Both faces as machined; the bearing face is a clamp face (rule 6: no
  symbol). Edges take the title block's break.

Frame: axis +Y through the origin (Front x Right); y = 0 the bearing face on
the gear's cam face (the Top Plane), the screw-head face at y = THICKNESS.

PURE DATA, no SolidWorks/COM imports.
"""

from __future__ import annotations

import math

import _config
from _hole_spec import NUMBER_DRILL_MM, HoleSpec, drill_process
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    printed_band_mm,
)

PART_NAME = "dt-cylinder-gear-tl-cam-clamp-washer"
# Literal row name, so the recipe tracks exactly this registry row.
_ROW = _config.parts("dt-cylinder-gear-tl-cam-clamp-washer")
if PART_NAME != "dt-cylinder-gear-tl-cam-clamp-washer":
    raise AssertionError("PART_NAME and the registry row it reads disagree")
NUMBER = str(_ROW["number"])
UNIT = drawing_unit("parts/dt-cylinder-gear-tl-cam-clamp-washer", _ROW)
INCH = 25.4

# Mirrored mates (asserted against their registry rows in the pytest). The
# screw prints by its same-parent short form (the TL-nn of this sheet's own
# number); the gear is named as the part whose cam the OD stays inside.
GEAR_NUMBER = "MHA-DT-12"
SCREW_NUMBER = "MHA-DT-12-TL-VN-52"
SCREW_SHORT = SCREW_NUMBER.removeprefix(f"{GEAR_NUMBER}-")
if SCREW_SHORT == SCREW_NUMBER or not NUMBER.startswith(f"{GEAR_NUMBER}-TL-"):
    raise AssertionError("the screw's short form is not this sheet's own parent's")
# The 10-32 clamp screw's basic major diameter, the bore's clearance target.
SCREW_MAJOR_DIA = 0.190 * INCH

_XX = printed_band_mm(2, unit=UNIT)
_XXX = printed_band_mm(3, unit=UNIT)

# --- The washer -----------------------------------------------------------
OD = 0.47 * INCH
OD_PLACES = 2
OD_MIN = OD - _XX  # the title block's .XX row: the OD prints no band
OD_MAX = OD + _XX

BORE_HOLE = HoleSpec("drilled_number", "#9")
BORE_DIA = 0.1960 * INCH
BORE_PLACES = 3
BORE_MAX = BORE_DIA + drilled_oversize_mm(unit=UNIT)
if abs(BORE_DIA - NUMBER_DRILL_MM[BORE_HOLE.size]) > 0.001:
    raise AssertionError("the bore is not the #9 drill's size")

THICKNESS = 0.045 * INCH
THICKNESS_PLACES = 3
THICKNESS_MIN = THICKNESS - _XXX
THICKNESS_MAX = THICKNESS + _XXX
MODEL_THICKNESS = THICKNESS

# The title block's edge break, on both faces' rims (the fixture's bearing
# ring is taken inside it).
EDGE_BREAK = edge_break_chamfer_mm(unit=UNIT)

for _value, _places in (
    (OD, OD_PLACES),
    (BORE_DIA, BORE_PLACES),
    (THICKNESS, THICKNESS_PLACES),
):
    _step = INCH * 10.0**-_places
    if abs(round(_value / _step) * _step - _value) > 1e-9:
        raise AssertionError(f"{_value} mm is off its {_places}-place inch grid")

if not BORE_DIA > SCREW_MAJOR_DIA:
    raise AssertionError("the #9 bore does not clear the 10-32 clamp screw")
# Rule 17 at the worst case: the smallest OD over the largest drilled bore.
WALL_MIN = (OD_MIN - BORE_MAX) / 2.0
if WALL_MIN < WALL_TARGET_MM:
    raise AssertionError(f"washer wall {WALL_MIN:.3f} mm under the rule-17 target")
if not EDGE_BREAK < THICKNESS_MIN / 2.0:
    raise AssertionError("the edge breaks meet across the thinnest washer")

# --- Drawing contract: the PART owns places and callouts ------------------
PROFILE = "WasherProfile"
BODY = "Washer"
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    PROFILE: {"WasherOD", "WasherBore"},
    BODY: {"WasherThick"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    PROFILE: {"WasherOD": OD_PLACES, "WasherBore": BORE_PLACES},
    BODY: {"WasherThick": THICKNESS_PLACES},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places for dims in DRAWING_PRECISION.values() for name, places in dims.items()
}
for _feature, _names in DRAWING_DIMENSIONS.items():
    if set(DRAWING_PRECISION[_feature]) != _names:
        raise AssertionError(
            f"{_feature}: every marked dimension needs authored places"
        )
# Callouts the PART authors below each value (the drawing imports and reads
# them back, #1942). The bore is the drill and DRILLED HOLES (rules 3, 12);
# the OD (.XX) and the thickness (.XXX) each name what they hold, once
# (rules 3, 7).
DIMENSION_CALLOUTS: dict[str, dict[str, str]] = {
    PROFILE: {
        "WasherOD": f"STAYS INSIDE THE CAM OF\n{GEAR_NUMBER} CYLINDER GEAR",
        "WasherBore": f"{drill_process(BORE_HOLE)} THRU",
    },
    BODY: {"WasherThick": f"SETS {SCREW_SHORT} SCREW\nENGAGEMENT"},
}
DIMENSION_CALLOUTS_BY_NAME: dict[str, str] = {
    name: text
    for callouts in DIMENSION_CALLOUTS.values()
    for name, text in callouts.items()
}
if set(DIMENSION_CALLOUTS_BY_NAME) != set(DRAWING_PRECISION_BY_NAME):
    raise AssertionError("every marked clamp washer dimension carries its callout")

# Analytic volume (mm^3): one annulus (edge breaks are not modelled).
V_WASHER = math.pi / 4.0 * (OD**2 - BORE_DIA**2) * THICKNESS

"""Pure-data drawing contract for the rocker pivot bracket (MHA-CH-08).

Split from ``ch_pivot_bracket_spec`` on purpose: that module is the section
contract ``rocker_bank_layout``, ``ch_pivot_shaft_spec``, the channel assembly
and the bracket's two fixtures import, so a drawing-only edit there would
re-key all of them. This module is imported only by the part build (which
authors the marks, places, bands and PMI) and its drawing
(``fr_rocker_arm_support_drawing_spec``'s precedent).
"""

from __future__ import annotations

from _gtol_planar import PlanarFace
from _surface_finish import SEAT_UM, SurfaceFinishControl
from ch_pivot_bracket_sides import HEAD_TO_EAR_FACE_MIN
from ch_pivot_bracket_spec import DRILL_GROWTH, UNIT

# The foot seats on the rocker-arm support's apex and sets the pivot height:
# the one static seat that locates the part (drawing-guidelines.md rule 6), so
# it carries the seat grade. PlanarFace offsets run along the outward normal,
# so the -Y seat at y = 0 sits at 0.
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "foot_seat", SEAT_UM, PlanarFace((0, -1, 0), 0.0), display_unit=UNIT
    ),
)

# The cross-bore's analysis band: the title block's DRILLED HOLES row
# (+.004/0) its F DRILL callout invokes (owner ruling 2026-11-24, fit audit
# question 1); the apex set screw's full thread is counted at this largest
# bore (ch_pivot_bracket_spec.BORE_RADIUS_MAX).
BORE_DIA_BAND = (DRILL_GROWTH, 0.0)

# The foot-to-ear inside corner (drawing-guidelines.md rule 16): the largest
# corner the shop may leave there, so it can pick a rigid cutter. The
# hold-down screw's head seats on the foot top beside the ear's outboard face
# (ch_pivot_bracket_sides.HEAD_TO_EAR_FACE_MIN, the worst-case gap), so a
# corner reaching along the foot top past that gap would lift the head's
# edge. Owner ruling 2026-12-09 (#4073): the corner prints ".020 X 45° MAX",
# the Haas 03-0060's own .020 x 45 deg corner chamfer (it was R.02 MAX,
# that gap rounded down to two places). The part models the chamfer AT the
# limit, a triangle on the corner, and prints its leg along the foot top with
# " X 45° MAX" its suffix and no native tolerance (the arbor key's " X 45°"
# form, dt_cone_gear_tl_arbor_key_spec.BOTTOM_CHAMFER_SUFFIX).
CORNER_CHAMFER_PLACES = 3
CORNER_CHAMFER_MAX = 0.020 * 25.4
CORNER_CHAMFER_SUFFIX = " X 45° MAX"
if not 0.0 < CORNER_CHAMFER_MAX <= HEAD_TO_EAR_FACE_MIN:
    raise AssertionError(
        "the foot-to-ear corner chamfer reaches under the screw head"
        f" ({HEAD_TO_EAR_FACE_MIN:.4f})"
    )

# Hidden reference sketches (drawing-simplicity-policy.md `How the repository
# implements the guidelines`): the bore's and the hold-down hole's lateral
# locations off the west side face, the apex tap's station off the ear's
# inboard face, and the overall height off the seat (rule 10: every height
# from the seat, #1371) are manufacturing dimensions no feature dimension
# measures (the profiles are X-centred, the wizard tap is placed from the
# origin, and the arch's centre sits off the bore). Each gets a one-line
# construction sketch whose single driving dimension IS the value; the part
# saves them blanked and the drawing shows each in the one view that
# dimensions it.
REFERENCE_SKETCHES = (
    "BoreLateralReference",
    "HoleLateralReference",
    "SetScrewReference",
    "HeightReference",
)

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "FootProfile": {"FootW", "FootLen"},
    "Foot": {"FootHt"},
    "Ear": {"EarThick"},
    # The arch: the boss's own RADIUS, printed as modelled.
    "ArchProfile": {"ArchRadius"},
    "ShaftBoreProfile": {"BoreCz", "ShaftBoreDia"},
    "HoleProfile": {"HoleStation", "HoleDia"},
    "BoreLateralReference": {"BoreLateral"},
    "HoleLateralReference": {"HoleLateral"},
    "SetScrewReference": {"SetScrewLocation"},
    "HeightReference": {"OverallHeight"},
    # The foot-to-ear inside corner's single-limit chamfer leg (CORNER_CHAMFER_MAX).
    "CornerChamferProfile": {"CornerChamfer"},
}

# Decimal places ARE the tolerance statement, so the MODEL owns them:
# build_ch_pivot_bracket applies this map to the .SLDPRT and the drawing only
# reads it back. Inch places, .XX unless stated:
# - the foot's sides and the hole's centring ride the .XX band the ligament
#   check spends (ch_pivot_bracket_spec EDGE_BAND, HOLE_X_BAND), and the arch
#   radius, the overall height and the bore height the bands the set screw's
#   full thread is counted at (ARCH_R_BAND, HEIGHT_BAND);
# - the foot length and the hold-down station ride the title block's .XX
#   (ch_pivot_bracket_sides proves the foot for them); the ear thickness
#   carries its own +/-.004, so prints .XXX; the apex tap's station rides
#   the title block's .XX like every other location here (ch-fab-2 r2);
# - the foot height sits at .XX in the support's seat-screw reach
#   (rocker_bracket_seat_layout.FOOT_H_RANGE);
# - the bore lateral is a routine location of a fitted bore; the cross-bore
#   (+.004/0) and the drilled hold-down hole print their size at .XXX;
# - the corner chamfer's leg is a single limit at CORNER_CHAMFER_PLACES
#   (".020 X 45° MAX", the owner's ruling, read as written).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "FootProfile": {"FootW": 2, "FootLen": 2},
    "Foot": {"FootHt": 2},
    "Ear": {"EarThick": 3},
    "ArchProfile": {"ArchRadius": 2},
    "ShaftBoreProfile": {"BoreCz": 2, "ShaftBoreDia": 3},
    "HoleProfile": {"HoleStation": 2, "HoleDia": 3},
    "BoreLateralReference": {"BoreLateral": 2},
    "HoleLateralReference": {"HoleLateral": 2},
    "SetScrewReference": {"SetScrewLocation": 2},
    "HeightReference": {"OverallHeight": 2},
    "CornerChamferProfile": {"CornerChamfer": CORNER_CHAMFER_PLACES},
}

_PRECISION_NAMES = [
    (feature, name) for feature, names in DRAWING_PRECISION.items() for name in names
]
if {feature: set(names) for feature, names in DRAWING_PRECISION.items()} != (
    DRAWING_DIMENSIONS
):
    raise AssertionError("DRAWING_PRECISION and DRAWING_DIMENSIONS disagree")
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: DRAWING_PRECISION[feature][name] for feature, name in _PRECISION_NAMES
}
if len(DRAWING_PRECISION_BY_NAME) != len(_PRECISION_NAMES):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")

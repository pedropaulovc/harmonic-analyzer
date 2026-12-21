r"""Pure-data dimensional contract for the pinion return leaf spring and its
manufacturing drawing.

No SolidWorks/COM imports. Bent C26000 H02 brass leaf spring (0.032 in /
0.813 mm sheet, #4712): flat screw-down foot with a square pad at its free end, R3.3
bend up to a blade leaning BLADE_LEAN_DEG west of vertical toward the strap,
then an R3.3 crest turning 25 deg east to a short free flat. Nominals drive
the part's equation globals and the drawing's coordinate math;
``DRAWING_DIMENSIONS`` matches part marks and drawing keeps
(``test_dt_pinion_spring_drawing.py``). The build re-imports these primitives
from ``dt_pinion_spring_geometry`` so part, drawing, and drive-train assembly
share the same values.
"""

from __future__ import annotations

from _title_block_units import LENGTH_UNITS, render_number
from dt_pinion_spring_geometry import (
    FORMED_BAND_MM,
    FORMED_CONTACT_BANDS,
    BLADE_STRAIGHT_LEN as BLADE_STRAIGHT_LEN,
    BLADE_LEAN_DEG as BLADE_LEAN_DEG,
    FLAT_LEN as FLAT_LEN,
    FOOT_LEN as FOOT_LEN,
    HOLE_DIA as HOLE_DIA,
    HOLE_FROM_END as HOLE_FROM_END,
    KINK_ANGLE_PLACES as KINK_ANGLE_PLACES,
    KINK_DEG as KINK_DEG,
    PAD_HOLE_WEB_MIN,
    PAD_LEN as PAD_LEN,
    PAD_LEN_PLACES as PAD_LEN_PLACES,
    PAD_RELIEF_PLACES as PAD_RELIEF_PLACES,
    PAD_RELIEF_R as PAD_RELIEF_R,
    PAD_WIDTH as PAD_WIDTH,
    PAD_WIDTH_PLACES as PAD_WIDTH_PLACES,
    PAD_Z as PAD_Z,
    R_BEND as R_BEND,
    R_KINK as R_KINK,
    THICK as THICK,
    UNIT as UNIT,
    WIDTH as WIDTH,
    WIDTH_PLACES as WIDTH_PLACES,
)

# U27 + Main's r6 ruling (c): hand-formed profile. The five dimensions that set
# crest preload on the MHA-DT-14 strap flank (FORMED_CONTACT_BANDS) carry
# +/-.020 (wider than an unachievable +/-.004, tighter than a general row that
# would fail preload/stress corner walks) and name the mate (rule 4). They
# print at .XXX (#290, kept millimetre design nominals). FlatLen shapes the
# flick past contact and uses .XX; the kink angle uses the angular row
# (machinist review, PR #1675).
FORMED_TOLERANCE_MM = FORMED_BAND_MM
# O2 (Main, 2026-09-24): the part is modeled installed while the maker forms
# the free shape. Hidden construction-only sketch FreeForm carries the free
# profile (crest location and kink angle); shape-invariant length and radii
# print from the installed profile. Kink angle and FlatLen fix the tip
# (machinist review, PR #1675).
FREE_FORM_SKETCH = "FreeForm"
REFERENCE_SKETCHES = (FREE_FORM_SKETCH,)
FREE_KINK_ANGLE = "FreeKinkAngle"
FORMED_DIMENSIONS: dict[str, set[str]] = {
    "SpringProfile": {"FootLen", "BendR", "KinkR", "FlatLen"},
    FREE_FORM_SKETCH: {"FreeKinkH", "FreeKinkV", FREE_KINK_ANGLE},
}
FORMED_BANDED_DIMENSIONS: dict[str, set[str]] = {
    feature: names & set(FORMED_CONTACT_BANDS)
    for feature, names in FORMED_DIMENSIONS.items()
}
if set().union(*FORMED_BANDED_DIMENSIONS.values()) != set(FORMED_CONTACT_BANDS):
    raise AssertionError("every preload-setting formed dimension must carry the band")
# The pad's bend relief prints as a single limit, R.010 MAX (swTolMAX prints the
# nominal, so the nominal is the limit), down to sharp: the wing, located from
# the hole's axis, keeps either end clear of the bend at FootLen's low limit
# (dt_pinion_spring_geometry.PAD_WING_FROM_HOLE).
PAD_RELIEF_FEATURE = "PadRelief"
PAD_RELIEF_DIMENSION = "PadReliefR"
PAD_RELIEF_TOL_TYPE = 6  # swTolType_e.swTolMAX
# The wing's length states the web it leaves the hole, under rule 17's .080
# target (rule 20; Codex, PR #1675).
# RV-01: the owner-approved hole-to-relief web stays above the .060 floor at
# the printed bands; the package declares the under-target web in its YAML
# (coordinator Main, 2026-10-19, PR #1675 option 1).
PAD_LEN_CALLOUT = (
    "HOLE WEB "
    f"{render_number(round(PAD_HOLE_WEB_MIN / LENGTH_UNITS[UNIT], 3), UNIT, 3)} MIN"
)

# Printed dimensions. Profile is baselined from the pad hole axis
# (drawing-guidelines.md rule 10) because the screw fixes the foot there: bend
# tangent and free kink start locate from that axis, and kink height from the
# foot surface. Pad, strip width, and hole location are cut with the flat blank
# (.XX row; relief round is a single MAX limit). Strip width and hole location
# are sheet dimensions on blank edges (draw_dt_pinion_spring._blank_dimensions).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    **FORMED_DIMENSIONS,
    "PadProfile": {"PadWidth", "PadLen"},
    PAD_RELIEF_FEATURE: {PAD_RELIEF_DIMENSION},
}

# Decimal places state the tolerance (drawing-simplicity-policy.md); the model
# owns them and the drawing reads them back.
_FORMED_PLACES = 3  # the banded, kept millimetre nominals
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "SpringProfile": {
        name: _FORMED_PLACES if name in FORMED_CONTACT_BANDS else 2
        for name in FORMED_DIMENSIONS["SpringProfile"]
    },
    FREE_FORM_SKETCH: {
        name: KINK_ANGLE_PLACES if name == FREE_KINK_ANGLE else _FORMED_PLACES
        for name in FORMED_DIMENSIONS[FREE_FORM_SKETCH]
    },
    "PadProfile": {"PadWidth": PAD_WIDTH_PLACES, "PadLen": PAD_LEN_PLACES},
    PAD_RELIEF_FEATURE: {PAD_RELIEF_DIMENSION: PAD_RELIEF_PLACES},
}

_PRECISION_NAMES = [
    (feature, name) for feature, names in DRAWING_PRECISION.items() for name in names
]
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: DRAWING_PRECISION[feature][name] for feature, name in _PRECISION_NAMES
}
if len(DRAWING_PRECISION_BY_NAME) != len(_PRECISION_NAMES):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked dimension must state its decimal places")

# The #4 clearance Hole Wizard callout prints its drill size at the inch
# sheet's .XXX (#290).
HOLE_CALLOUT_PRECISION = 3

# Notes state requirements only, leaving work sequence to the shop (machinist
# review, PR #1675).  C26000 H02 bends to R/t 0 either way across the grain,
# so the blank takes any orientation (#4712).  The fitter sets the preset by
# hand at assembly (MHA-DT-00 check 7A); an assembly instruction on the part
# sheet is narration (machinist review, #4715), so no note repeats it.  The
# kink is the same shape free and installed, so detail A's sizes, read off
# either crest, hold for both (#4715 machinist review).
DRAWING_NOTES = "\n".join(
    (
        "RADII AND FORMED-PROFILE DIMENSIONS ARE TO THE INSIDE SURFACE.",
        "PHANTOM PROFILE IS THE FREE FORM; SOLID IS AS INSTALLED.",
        "DETAIL A SIZES APPLY TO BOTH PROFILES.",
    )
)
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:1"

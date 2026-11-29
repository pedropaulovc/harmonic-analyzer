r"""Pure-data dimensional contract shared by the cylinder-gear arbor and drawing."""

from __future__ import annotations

import _config
from _fit_shaft_h import SHAFT_H
from _gtol_cylinder import CylinderFace
from _package_units import drawing_unit
from _surface_finish import MACHINED_UM, SurfaceFinishControl


MM_PER_IN = 25.4

# #290: the registry row's drawing_unit (in) is this sheet's unit; the band,
# places and roughness below are authored for it.
UNIT = drawing_unit(
    "parts/dt-cylinder-gear-shaft", _config.parts("dt-cylinder-gear-shaft")
)

SHAFT_DIA = 0.375 * MM_PER_IN  # ch13: = cam bore (legacy parameters.kcl)
SHAFT_RADIUS = SHAFT_DIA / 2.0
# Per #743, the arbor spans the full depth of both pedestal straps (where
# MHA-DT-VN-64 apex set screws bear) with a dome standing proud of each outer
# face (ch13 p.23/25, ch25 p.67). Cylindrical length equals the measured span
# over both installed MHA-DT-02 straps (stock cut two domes longer, then domed
# at assembly). Length prints as reference; nominal length and dome height live
# in cylinder_bank_layout (cannot import here without cycling via
# dt_cylinder_gear_spec).
SHAFT_DIA_BAND = SHAFT_H
# Cut-to-fit callout matches drive-train assembly steps 8-9: dome roots finish
# at MHA-DT-02 outer faces so domes stand proud (r1 machinist review; PR #1658
# Codex review avoided "ENDS FLUSH", which reads as dome tips 3 mm short).
LENGTH_CALLOUT = "CUT TO FIT: DOME ROOTS AT MHA-DT-02 OUTER FACES"
DOME_CALLOUT = "BOTH ENDS"
# Rule 4: OD band serves the 20 running MHA-DT-12 gears and two MHA-DT-02
# strap bores.
SHAFT_DIA_CALLOUT = "RUNNING FIT IN MHA-DT-12 AND MHA-DT-02 BORES"
ARBOR_BEARING_PROBE_Y_MM = 10.0

# Plain cylinder extruded +Y from origin (y 0..ARBOR_LENGTH, domed both ends),
# so the single running OD resolves by diameter alone (rule 6). No datums or
# GD&T frames (rule 5): size limits and title-block grades suffice.
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "arbor_bearing",
        MACHINED_UM,
        # Any station on the cylinder: the gears run on it end to end.
        CylinderFace(SHAFT_DIA, contains_y_mm=ARBOR_BEARING_PROBE_Y_MM),
        display_unit=UNIT,
    ),
)

# Hidden DomeReference sketch (like dt_arbor_pedestal_spec.REFERENCE_SKETCHES)
# owns DomeHeight (equation-bound to the dome global) and reference DomeRadius
# to show the end is a spherical cap (r1 machinist review; matches MHA-CH-05
# and MHA-DT-01).
REFERENCE_SKETCHES = ("DomeReference",)

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "ShaftProfile": {"ShaftDia"},
    "Shaft": {"Depth"},
    "DomeReference": {"DomeHeight", "DomeRadius"},
}

# Model-owned decimal places (drawing-simplicity-policy.md): 4 places on
# ShaftDia (.3750, matching SHAFT_H 0/-.0008), 1 place on Depth (parenthesized
# reference, set by cut-to-fit callout), and 2 places on DomeHeight/DomeRadius.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "ShaftProfile": {"ShaftDia": 4},
    "Shaft": {"Depth": 1},
    # Two places: .X would print the .06 dome as .1 (2.5 mm); reference radius
    # matches.
    "DomeReference": {"DomeHeight": 2, "DomeRadius": 2},
}
_PRECISION_NAMES = [
    (feature, name) for feature, names in DRAWING_PRECISION.items() for name in names
]
if any(
    name not in DRAWING_DIMENSIONS.get(feature, frozenset())
    for feature, name in _PRECISION_NAMES
):
    raise AssertionError("DRAWING_PRECISION names a dimension the part never marks")
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: DRAWING_PRECISION[feature][name] for feature, name in _PRECISION_NAMES
}
if len(DRAWING_PRECISION_BY_NAME) != len(_PRECISION_NAMES):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")

# Part-specific notes (rule 7): 3/8 ground catalog stock meets the .0008 band
# without grinding; lathe centers may remain for turning the slender 7:.375 bar
# and domes; supply 7-1/2 in uncut for assembly cut-and-dome (r1 machinist
# review); cup-point set-screw spots are drilled at assembly (#743), no flats.
DRAWING_NOTES = "\n".join(
    (
        "3/8 GROUND STOCK OK.",
        "CENTRES OK.",
        "SUPPLY 7-1/2 LONG, UNCUT; CUT AND DOME BOTH ENDS AT ASSEMBLY.",
        "NO FLATS; SET-SCREW SPOTS ARE DRILLED AT ASSEMBLY.",
    )
)
# The title block declares 1:1, so the off-scale pictorial must say so
# (codex machinist review).
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:2"

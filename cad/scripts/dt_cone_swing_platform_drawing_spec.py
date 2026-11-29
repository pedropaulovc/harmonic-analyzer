r"""Print-only data for the MHA-DT-20 cone swing platform sheet.

PURE DATA.  ``build_dt_cone_swing_platform`` marks and places these dimensions on
the part (the model owns its decimal places) and ``draw_dt_cone_swing_platform``
imports exactly ``DRAWING_DIMENSIONS``.  Kept out of
``dt_cone_swing_platform_spec`` so a print edit re-keys only the platform part and
its sheet, not the harmonic base or the drive train that read the spec.
"""

from __future__ import annotations


# --- Marked-dimension contract: feature -> the parametric dimension NAMES the
# print shows.  The pivot-hole centre is the layout origin: every plan corner,
# both post-mount taps and the lock notch are located from it in the plate's own
# axes (station along the cone axis, offset across it), so a shop lays the whole
# plate out from one scribed centre.  Corner radii come off their fillets; the
# south-east chamfer's two legs come off its cut sketch, from the sharp corner
# along the south edge and square to it. ---
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "PlateProfile": {
        "NorthEastX",
        "NorthEdgeZ",
        "NorthWestX",
        "SouthWestX",
        "PlateLenDim",
        "SouthEastX",
    },
    "Plate": {"PlateThk"},
    "PivotBearingReliefProfile": {"PivotBearingReliefDia"},
    "PivotBearingRelief": {"PivotBearingReliefDepth"},
    "PostMountHoles": {
        "PostMountWestX",
        "PostMountWestZ",
        "PostMountEastX",
        "PostMountEastZ",
    },
    "LockNotchCapEProfile": {"CapECx", "CapECz", "CapEDia"},
    # The tip-block hold-down's two stations from the pivot bore; the native
    # Hole Wizard callout carries its sizes.
    "HoldDownHole": {"HoldDownX", "HoldDownZ"},
    # Rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample, PR
    # #2248): the tip-block locating dowel's slip ream, its
    # size, its controlling station from the hold-down hole (on the hold-down
    # line by relation) and its REF station from the pivot-bore axis
    # (machinist review of round 6, #6), all in detail B with the hold-down's.
    "TipDowelProfile": {"TipDowelX", "TipDowelPivotX", "TipDowelDia"},
    "CornerNE": {"CornerNER"},
    "CornerNW": {"CornerNWR"},
    "CornerSW": {"CornerSWR"},
    "CornerSEProfile": {"CornerSEStartX", "CornerSERise"},
}

# Decimal places ARE the tolerance statement (drawing-simplicity-policy.md `How the repository implements the guidelines`
# ), so the MODEL owns them: build_dt_cone_swing_platform applies this map to the
# .SLDPRT and draw_dt_cone_swing_platform only reads it back. The whole plate
# outline, its corner radii, the relief diameter and the notch print .XX inch
# (#290); the east edge at the swing stop and the west edge at the notch mouth
# spend the disengaged lock-knob head margin
# (dt_cone_swing_platform_geometry.DISENGAGE_HEAD_MARGIN).  The tapped-hole
# pattern and the hold-down's station along the cone axis are post- and
# tip-block closures, off the grid, so they print .XXX: the title block's
# +/-.005 is the band the tip-block stacks need (dt_cone_swing_platform_spec).  Relief depth is a reference nominal governed
# by the matched fit above. The Hole Wizard owns the pivot- and hold-down-hole
# sizes/callouts.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "PlateProfile": {
        "NorthEastX": 2,
        "NorthEdgeZ": 2,
        "NorthWestX": 2,
        "SouthWestX": 2,
        "PlateLenDim": 2,
        "SouthEastX": 2,
    },
    "Plate": {"PlateThk": 2},
    "PivotBearingReliefProfile": {"PivotBearingReliefDia": 2},
    "PivotBearingRelief": {"PivotBearingReliefDepth": 3},
    "PostMountHoles": {
        "PostMountWestX": 3,
        "PostMountWestZ": 3,
        "PostMountEastX": 3,
        "PostMountEastZ": 3,
    },
    "LockNotchCapEProfile": {"CapECx": 2, "CapECz": 2, "CapEDia": 2},
    # Both at their title-block grades: HoldDownX .XX (HOLDDOWN_LATERAL_TOL_MM)
    # and HoldDownZ .XXX (HOLDDOWN_STATION_TOL_MM).
    "HoldDownHole": {"HoldDownX": 2, "HoldDownZ": 3},
    # Banded on the part: the station with the hold-down's +/-.004
    # (TIP_DOWEL_STATION_TOL_MM), the ream with its REAM_H7 at four places.
    # The pivot-axis station is a reference: no band, printed in parentheses.
    "TipDowelProfile": {"TipDowelX": 3, "TipDowelPivotX": 3, "TipDowelDia": 4},
    "CornerNE": {"CornerNER": 2},
    "CornerNW": {"CornerNWR": 2},
    "CornerSW": {"CornerSWR": 2},
    "CornerSEProfile": {"CornerSEStartX": 2, "CornerSERise": 2},
}


_PRECISION_NAMES = [
    (feature, name) for feature, names in DRAWING_PRECISION.items() for name in names
]
if any(
    name not in DRAWING_DIMENSIONS.get(feature, frozenset())
    for feature, name in _PRECISION_NAMES
):
    raise AssertionError("DRAWING_PRECISION names a dimension the part never marks")
if any(
    name not in {name for names in DRAWING_PRECISION.values() for name in names}
    for names in DRAWING_DIMENSIONS.values()
    for name in names
):
    raise AssertionError("a marked dimension prints without part-authored places")
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: DRAWING_PRECISION[feature][name] for feature, name in _PRECISION_NAMES
}
if len(DRAWING_PRECISION_BY_NAME) != len(_PRECISION_NAMES):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")


# The top relief's round end prints as a drawing-side radial on its arc in
# detail B (draw_dt_cone_swing_platform._add_relief_end_radius), at the
# places of the relief width it halves.
DRAWING_REFERENCE_PRECISION: dict[str, int] = {
    "top relief end": DRAWING_PRECISION_BY_NAME["PivotBearingReliefDia"],
}


# View scales differ from the sheet scale and therefore remain property-linked
# labels.  The split plans are named so each dimension set has an unambiguous
# owner; these are view captions, not manufacturing notes.
PROFILE_VIEW_NOTE = "PLATE PROFILE — SCALE 1:2"
FEATURE_VIEW_NOTE = "HOLE LOCATIONS — SCALE 1:2"
NOTCH_VIEW_NOTE = "LOCK NOTCH — SCALE 1:2"
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:3"

# Feature-callout wording is specification data; the drawing owns placement.
# Name features, not compass directions: the plan maps model north downward.
RELIEF_WIDTH_CALLOUT = "TOP RELIEF\nCTR ON PIVOT\nOPEN THRU\nPIVOT END"
# The pivot bore: the .2510 reamer's size, REAM and the bought shoulder as the
# gauge (drawing-guidelines rule 4, form 3; owner ruling 2026-11-24, fit audit
# question 10).  No band, no fit name: the shoulder entering and the plate
# swinging free is the acceptance, one row like the running-fit row it
# replaces (the callout's height and clearances stay as laid out).  The size
# prints at the reamer's three places (.251).
PIVOT_SHOULDER_NUMBER = "MHA-DT-VN-52"
PIVOT_BORE_CALLOUT_BELOW = (f"{PIVOT_SHOULDER_NUMBER} SHOULDER ENTERS, SWINGS FREE",)
PIVOT_CALLOUT_PLACES = 3
POST_MOUNT_LOCATING_CALLOUT = "LOCATES MHA-DT-05 CONE PIVOT POST"
# A drawing number identifies the hold-down's mate without lengthening its
# leader shelf into the title block.  Its stations print at their
# title-block grades (HOLDDOWN_LATERAL_TOL_MM, HOLDDOWN_STATION_TOL_MM), so the
# hole is drilled to them and no assembly spot is named.  The counterbore's
# floor corner, where the screw head seats (owner audit 2026-11-29,
# inside-corner seats; dt_cone_swing_platform_spec.HOLDDOWN_CBORE_CORNER_R_MAX,
# which the sheet's test holds this row to), rides under the counterbore's
# row: no wider than the THRU row, so the shelf's leader keeps its x.  The
# callout keeps one row of words (rule 7, Codjiflo review of #3841): section
# C-C draws the counterbore opening on the face its UNDERSIDE label names,
# with the leader landing in it, so no FROM UNDERSIDE row repeats the face.
HOLDDOWN_CORNER_CALLOUT = "CORNER R.005 MAX"
HOLDDOWN_CALLOUT_BELOW = (HOLDDOWN_CORNER_CALLOUT, "LOCATES MHA-DT-21")
# The process belongs to the THRU row, not the counterbore-diameter row.
HOLDDOWN_PROCESS = "DRILL"
PIVOT_PROCESS = "REAM"
TOP_FACE_LABEL = "TOP FACE"
UNDERSIDE_LABEL = "UNDERSIDE"
# The top relief's floor corners (owner audit 2026-11-29, inside-corner
# seats; dt_cone_swing_platform_spec.PIVOT_RELIEF_FLOOR_CORNER_R_MAX, which
# the sheet's test holds this text to), after the fit in note 1.
RELIEF_CORNER_TEXT = "FLOOR CORNERS R.015 MAX."

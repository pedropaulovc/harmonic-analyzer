r"""Dimensional contract shared by the pinion lift cam build and drawing.

Pure data with no SolidWorks/COM imports. Eccentric steel collar set-screwed to
the lift rod: the bore is offset by ECC from the collar OD axis, so the drawing
must dimension that offset explicitly. Nominals drive the part's equation
globals and the drawing's coordinate math, and ``test_dt_pinion_cam_drawing.py``
verifies that marked and kept dimensions match.

Loose set-screw source (read 2026-10-19): ASME B18.3-2012, Table 14
(https://www.finesz.com/pic/ASME%20B18.3.pdf). Notes 6, 7, and 11 define overall
length, .13/.16/.19-in standard lengths for sizes 0..3, and +/-.01-in length
tolerance below .63 in (3/16-in nominal -> .19-in basic, limits .18..20 in).
Size #2 gives .086-in basic diameter, .035-in hex socket, and .039..047-in flat
point (corroborated by
https://fullerfasteners.com/tech/ansi-asme-b18-3-specifications-hex-socket-set-screws-flat-point/).
Note 2 sets the point angle at 45 +5/-0 deg below root; note 1 sets the socket-
end chamfer at 30..45 deg slightly below root. The full-thread budget below
deducts max point taper plus a 1.5-pitch socket-end incomplete-thread allowance
(owner-accepted design assumption, as ASME gives no chamfer-depth max).
"""

from __future__ import annotations

import math

import _config
from _package_units import drawing_unit
from _fit_deviations import deviations
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import printed_band_mm, printed_deviations
from _surface_finish import MACHINED_UM, SurfaceFinishControl
from _gtol_cylinder import CylinderFace
from dt_pinion_lift_rod_spec import ACROSS_FLAT as LIFT_ROD_ACROSS_FLAT
from dt_pinion_lift_rod_spec import ACROSS_FLAT_PLACES as LIFT_ROD_ACROSS_FLAT_PLACES
from dt_pinion_lift_rod_spec import ROD_DIA as LIFT_ROD_DIA
from dt_pinion_lift_rod_spec import ROD_DIA_BAND as LIFT_ROD_DIA_BAND
from dt_pinion_lift_rod_spec import UNIT as LIFT_ROD_UNIT
from dt_pinion_cam_geometry import (
    BORE as BORE,
    CAM_LEN as CAM_LEN,
    CAM_OD as CAM_OD,
    ECC as ECC,
    SET_SCREW_Z as SET_SCREW_Z,
    SET_SCREW_MAJOR_DIA as SET_SCREW_MAJOR_DIA,
    TAP_DRILL_DIA as TAP_DRILL_DIA,
)

# #290: the registry row's drawing_unit (in) is this sheet's unit; the bands,
# places and roughness below are authored for it.
UNIT = drawing_unit("parts/dt-pinion-cam", _config.parts("dt-pinion-cam"))

# U27 (Main, 2026-09-23): slip fit on MHA-DT-17 lift rod (0.02-0.10 mm
# clearance against rod h band). Reamed .2510 with owned reamer (#290); per fit
# audit F19, prints .2510 with no band and accepts by hand slip on MHA-DT-17.
# BORE_BAND is an unprinted analysis band (.2510-.2515) used by slip clearance
# and thin-wall checks.
LIFT_ROD_NUMBER = "MHA-DT-17"
BORE_PLACES = 4
BORE_BAND = (0.0127, 0.0)  # analysis (upper, lower) deviations
_BORE_LOWER, _BORE_UPPER = deviations(BORE_BAND)
SLIP_CLEARANCE_MIN = round(
    BORE + _BORE_LOWER - (LIFT_ROD_DIA + LIFT_ROD_DIA_BAND[0]), 6
)
SLIP_CLEARANCE_MAX = round(
    BORE + _BORE_UPPER - (LIFT_ROD_DIA + LIFT_ROD_DIA_BAND[1]), 6
)
if SLIP_CLEARANCE_MIN < 0.02 or SLIP_CLEARANCE_MAX > 0.10:
    raise AssertionError(
        f"cam slip clearance {SLIP_CLEARANCE_MIN}-{SLIP_CLEARANCE_MAX} is outside 0.02-0.10"
    )
# Cam OD and eccentricity use title-block .XXX (+/-.005; fit audit S3, owner
# ruling 2026-11-24). Rig-located assembly absorbs parked offset on MHA-DT-25
# pins, and engage reach stays well over 0.25 mm (batch-dt/rig/derive_f19_s3.py).
FOLLOWER_PIN_NUMBER = "MHA-DT-25"

# Nominals stay in mm from the rig layout and print rounded in inches (#290:
# .575, .079, .35, .16). All walls below are evaluated at printed limits: .XXX
# on OD and eccentricity, .XX on length and tap station (feeds end-face walls
# and rig stack).
COLLAR_OD_PLACES = 3
ECC_PLACES = 3
LENGTH_PLACES = 2
SET_SCREW_Z_PLACES = 2
_OD_LOWER, _OD_UPPER = printed_deviations(CAM_OD, COLLAR_OD_PLACES, unit=UNIT)
_ECC_LOWER, _ECC_UPPER = printed_deviations(ECC, ECC_PLACES, unit=UNIT)
_LENGTH_LOWER, _LENGTH_UPPER = printed_deviations(CAM_LEN, LENGTH_PLACES, unit=UNIT)
_STATION_LOWER, _STATION_UPPER = printed_deviations(
    SET_SCREW_Z, SET_SCREW_Z_PLACES, unit=UNIT
)

# Neither the station nor the length is tightened to rescue an axial wall.
SET_SCREW_FRONT_WALL_MIN_MM = SET_SCREW_Z + _STATION_LOWER - SET_SCREW_MAJOR_DIA / 2.0
SET_SCREW_REAR_WALL_MIN_MM = (
    CAM_LEN + _LENGTH_LOWER - (SET_SCREW_Z + _STATION_UPPER) - SET_SCREW_MAJOR_DIA / 2.0
)
if min(SET_SCREW_FRONT_WALL_MIN_MM, SET_SCREW_REAR_WALL_MIN_MM) < WALL_TARGET_MM:
    raise AssertionError("cam tap leaves less than the .080 in end-face wall target")

THIN_SIDE_WALL_MIN_MM = (
    (CAM_OD + _OD_LOWER) / 2.0 - (BORE + _BORE_UPPER) / 2.0 - (ECC + _ECC_UPPER)
)
THICK_SIDE_WALL_MIN_MM = (
    (CAM_OD + _OD_LOWER) / 2.0 - (BORE + _BORE_UPPER) / 2.0 + (ECC + _ECC_LOWER)
)
# Rule 17 on an inch sheet: .080 in target, .060 in floor.  At the printed
# limits (OD .570, bore .2515, eccentricity .084) the thin side keeps .07525
# in, between the floor and the target: owner minor RV-01
# (cad/config/parts/dt-pinion-cam.yaml), restated for fit audit S3, accepts
# a wall between the two, so anything under the floor must be ruled again.
if THIN_SIDE_WALL_MIN_MM < WALL_FLOOR_MM - 1e-9:
    raise AssertionError("cam thin-side wall falls below the .060 in floor (RV-01)")

# Rule 20: the sheet states RV-01's wall on a native dimension, never in note
# text.  build_dt_pinion_cam draws a hidden construction line up the thin side
# from the bore's top, as long as the printed minimum, and prints it as the
# single limit ".0752 MIN" (swTolMIN prints the nominal plus MIN): .07525
# floored to four places, so the sheet never states more wall than the worst
# case leaves.  Its band runs up to the printed best case (OD .580, bore
# .2510, eccentricity .074).
THIN_WALL_MIN_PLACES = 4
THIN_WALL_MIN_MM = round(
    math.floor(THIN_SIDE_WALL_MIN_MM / 25.4 * 10**THIN_WALL_MIN_PLACES + 1e-9)
    / 10**THIN_WALL_MIN_PLACES
    * 25.4,
    9,
)
THIN_WALL_MIN_TOL_TYPE = 5  # swTolType_e.swTolMIN
_THIN_SIDE_WALL_MAX_MM = (
    (CAM_OD + _OD_UPPER) / 2.0 - (BORE + _BORE_LOWER) / 2.0 - (ECC + _ECC_LOWER)
)
THIN_WALL_MIN_BAND = (round(_THIN_SIDE_WALL_MAX_MM - THIN_WALL_MIN_MM, 6), 0.0)
THIN_WALL_CALLOUT = "THIN-SIDE WALL"

# Table 14 note 6 expresses the fractional nominal as a two-place basic
# length; note 11's tolerance applies to that .19-in basic, not .1875 in.
# The screw's Class 3A major cannot exceed its basic diameter; the native
# hole's basic major remains _hole_spec's authority.
SET_SCREW_LENGTH_IN = 3.0 / 16.0
SET_SCREW_BASIC_LENGTH_IN = round(SET_SCREW_LENGTH_IN, 2)
SET_SCREW_LENGTH_TOLERANCE_IN = 0.01
SET_SCREW_LENGTH_MIN_MM = (
    SET_SCREW_BASIC_LENGTH_IN - SET_SCREW_LENGTH_TOLERANCE_IN
) * 25.4
SET_SCREW_LENGTH_MAX_MM = (
    SET_SCREW_BASIC_LENGTH_IN + SET_SCREW_LENGTH_TOLERANCE_IN
) * 25.4
SET_SCREW_MAJOR_MAX_MM = 0.086 * 25.4
SET_SCREW_POINT_MIN_MM = 0.039 * 25.4
SET_SCREW_PITCH_MM = 25.4 / 56.0
# The source's exact .086-in basic major is slightly larger than the native
# table's rounded 2.184 mm; never gain engagement by that rounding.
_ENGAGEMENT_MAJOR_MM = max(SET_SCREW_MAJOR_DIA, SET_SCREW_MAJOR_MAX_MM)
SET_SCREW_POINT_TAPER_MAX_MM = (
    (_ENGAGEMENT_MAJOR_MM - SET_SCREW_POINT_MIN_MM) / 2.0
) / math.tan(math.radians(45.0))
# Main's owner-ruling integration (2026-10-19): keep the 3/16 nominal/.19
# basic with this explicit 1.5-pitch socket-end allowance. A 1/4-in screw
# cannot replace it without standing proud of the unchanged heavy-side OD.
# ASME note 1 bounds the chamfer angle, but not its "slightly below root"
# depth; the allowance is not an independently guaranteed supplier maximum.
SET_SCREW_SOCKET_END_ALLOWANCE_MM = 1.5 * SET_SCREW_PITCH_MM
SET_SCREW_FULL_THREAD_MIN_MM = (
    SET_SCREW_LENGTH_MIN_MM
    - SET_SCREW_POINT_TAPER_MAX_MM
    - SET_SCREW_SOCKET_END_ALLOWANCE_MM
)
SET_SCREW_FULL_THREAD_REQUIRED_MM = 1.5 * _ENGAGEMENT_MAJOR_MM
SET_SCREW_FULL_THREAD_MARGIN_MM = (
    SET_SCREW_FULL_THREAD_MIN_MM - SET_SCREW_FULL_THREAD_REQUIRED_MM
)
if SET_SCREW_FULL_THREAD_MARGIN_MM < 0.0:
    raise AssertionError("cam screw's assumed full-thread budget is below 1.5D")

# Rule 18 as installed: the screw drives MHA-DT-17 against the thin side, so
# its point stands past the tap-side bore wall by the bore less the rod's
# across-flat (.238 at the title block's .XXX).  Full thread past the point's
# taper would stand in the bore, not in the tapped wall.  The reamed bore
# (.2515) stands it out .0185, inside the .0235 taper, so the whole budget
# above stays in the wall; an F drill (.261) would stand it out .0280 and
# leave 1.46D (necessity N-01, check register C-03).
SET_SCREW_BORE_STANDOUT_MAX_MM = (
    BORE
    + _BORE_UPPER
    - (
        LIFT_ROD_ACROSS_FLAT
        - printed_band_mm(LIFT_ROD_ACROSS_FLAT_PLACES, unit=LIFT_ROD_UNIT)
    )
)
SET_SCREW_INSTALLED_FULL_THREAD_MIN_MM = (
    SET_SCREW_LENGTH_MIN_MM
    - SET_SCREW_SOCKET_END_ALLOWANCE_MM
    - max(SET_SCREW_POINT_TAPER_MAX_MM, SET_SCREW_BORE_STANDOUT_MAX_MM)
)
if SET_SCREW_INSTALLED_FULL_THREAD_MIN_MM < SET_SCREW_FULL_THREAD_REQUIRED_MM:
    raise AssertionError("cam screw's full thread stands into the bore below 1.5D")

# Shallowest seated case: screw against the near bore tangent; outer rim must
# clear the curved OD (sagitta deducted below).
_OD_RADIUS_MIN_MM = (CAM_OD + _OD_LOWER) / 2.0
_SCREW_RIM_SAG_MM = _OD_RADIUS_MIN_MM - math.sqrt(
    _OD_RADIUS_MIN_MM**2 - (SET_SCREW_MAJOR_MAX_MM / 2.0) ** 2
)
SET_SCREW_SUBFLUSH_MIN_MM = (
    THICK_SIDE_WALL_MIN_MM - SET_SCREW_LENGTH_MAX_MM - _SCREW_RIM_SAG_MM
)
if SET_SCREW_SUBFLUSH_MIN_MM <= 0.0:
    raise AssertionError("the longest supplied screw can stand proud of the cam OD")

# Fit audit F19 (rule 4 form 3, necessity N-01 for thin wall): reamed .2510
# with no printed band; MHA-DT-17 rod is the gauge (two lines, rule 7).
BORE_CALLOUT = f"REAM THRU; {LIFT_ROD_NUMBER} ROD\nSLIDES IN BY HAND"
# Tap mouth clears the follower track by >= 45 deg
# (test_cam_set_screw_hole_stays_clear_of_the_follower; omitted from sheet per
# fan-out screen 20261107T081227004Z). OD/eccentricity notes dropped under S3
# (owner ruling 2026-11-24, rule 4 v2).
SCREW_NOTE_NUMBER = 1
# Staking belongs to MHA-DT-00 cam-collars-set (rule 23); this sheet specifies
# only the tap. Thick-side wall exceeds the longest screw
# (SET_SCREW_SUBFLUSH_MIN_MM), so the seated screw sits subflush (machinist
# exception RV-02, review 908ab60c50d2 / farm run 20261117T111407559Z; omitted
# from callout as assembly-state text per rule 7, farm run 20261117T202838704Z).
TAP_DRILL_CALLOUT = "TAP DRILL THRU TO BORE\n#2-56 UNC"

# Roughness symbol only on the cam OD where the follower pin rides (rule 6).
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "cam_od",
        MACHINED_UM,
        CylinderFace(CAM_OD),
        production_method="CAM OD",
        display_unit=UNIT,
    ),
)

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "CollarProfile": {"CollarOd", "CollarCy"},
    "BoreProfile": {"BoreDia"},
    "Collar": {"Depth"},
    "TapDrillProfile": {"TapDrillDia", "TapCz"},
    "ThinWallReference": {"ThinWallMin"},
}

# Model-owned decimal places (build_dt_pinion_cam stamps them; drawing reads
# them back): 4 places on BoreDia (.2510 reamer) and ThinWallMin (RV-01), 3 on
# CollarOd/CollarCy (+/-.005) and #2-56 tap drill, 2 on Depth and TapCz.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "CollarProfile": {"CollarOd": COLLAR_OD_PLACES, "CollarCy": ECC_PLACES},
    "BoreProfile": {"BoreDia": BORE_PLACES},
    "Collar": {"Depth": LENGTH_PLACES},
    "TapDrillProfile": {"TapDrillDia": 3, "TapCz": SET_SCREW_Z_PLACES},
    "ThinWallReference": {"ThinWallMin": THIN_WALL_MIN_PLACES},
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

# Loose hardware note: the screw is the registered MHA-DT-VN-72 (McMaster
# 94355A085, the ASME B18.3 size above), named by its number (drawing
# guidelines, "Every mate is named by its drawing number"). Seated screw depth
# is omitted here (rule 7).
SET_SCREW_NUMBER = str(_config.parts("dt-vn-pinion-cam-set-screw")["number"])
DRAWING_NOTES = (
    f"{SCREW_NOTE_NUMBER}. SUPPLY {SET_SCREW_NUMBER} #2-56 X 3/16 FLAT-POINT SET SCREW LOOSE."
)
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 2:1"

"""Pure dimensional contract for the photo-derived brass measuring-stick stop.

Approved ch16 re-derivation (2026-10-09): X follows the stick, Y points from
its thumbscrew face to the roof, and Z points into the block from the cover.
The cover and block share this frame; stock screw frames have their heads
above Y=0 and their threads extending along -Y. No SolidWorks imports.

User ruling 2026-10-09, option B in stop_roof_options_v1.png: a directly
dimensioned roof over the rebate replaces the original sketch's 14 / 2.

Issue #290: both stop sheets print decimal inch (``drawing_unit: in``).
Lengths stay physical millimetres, each the exact decimal of its printed inch
value on the printed grid. At the inch title block's bands every worst-case
wall and web meets the drawing-guidelines.md rule 17 (walls and webs) .080
target, so neither sheet states a shortfall.
"""

from __future__ import annotations

import math

import _config
from _package_units import drawing_unit
from _gtol_planar import PlanarFace
from _hole_spec import DRILL_POINT_H, HoleSpec, TAP_DRILL_MM
from _inch_wall_limits import WALL_TARGET_MM
from _surface_finish import MACHINED_UM, SurfaceFinishControl
from _printed_tolerance import drilled_oversize_mm, printed_band_mm
from _mcmaster_90114a124 import (
    LENGTH as PLATE_SCREW_LENGTH,
    MAJOR_DIA as PLATE_SCREW_MAJOR_DIA,
    PITCH as PLATE_SCREW_PITCH,
    THREAD as PLATE_SCREW_THREAD,
)
from ms_stick_spec import RULED_EDGE_CHAMFER_LIMITS as STICK_RULED_EDGE_CHAMFER_LIMITS
from sh_vn_thumb_screw_spec import SHANK_DIA as THUMB_MAJOR_DIA

# Both sheets print the block row's unit; the matched pair shares one.
UNIT = drawing_unit("parts/ms-stop-block", _config.parts("ms-stop-block"))
assert drawing_unit("parts/ms-stop-plate", _config.parts("ms-stop-plate")) == UNIT

BLOCK_LENGTH = 21.336  # .84
BLOCK_HEIGHT = 14.224  # .56
BLOCK_DEPTH = 12.192  # .48
PLATE_THICKNESS = 1.016  # .040
PLATE_Z_MAX = 0.0
PLATE_Z_MIN = PLATE_Z_MAX - PLATE_THICKNESS
TOTAL_DEPTH = BLOCK_DEPTH + PLATE_THICKNESS
WINDOW_WIDTH = 8.382  # .330
WINDOW_HEIGHT = 3.4036  # .134
ROOF_THICKNESS = 2.286  # .09
WINDOW_Z_MIN = PLATE_Z_MAX
WINDOW_Z_MAX = WINDOW_Z_MIN + WINDOW_WIDTH
WINDOW_Y_MAX = BLOCK_HEIGHT - ROOF_THICKNESS
WINDOW_Y_MIN = WINDOW_Y_MAX - WINDOW_HEIGHT
FLOOR_THICKNESS = WINDOW_Y_MIN
BACK_WALL_THICKNESS = BLOCK_DEPTH - WINDOW_Z_MAX
# Owner ruling 2026-11-26 (#3739, Option A): delete the plunge-milled corner
# relief and cut the rebate's roof-to-back corner directly with the square
# 1/8 in carbide end mill (88815A18) to R.003 MAX (matching MHA-DT-35's
# square-end-mill corner convention). Side clearance is not guaranteed at
# that corner: the thumbscrew seats the stick's ruled face on the roof and
# the stick may lie against the back wall. Owner audit 2026-11-29
# (inside-corner seats): the stick chamfers both long edges of that face
# .005 MIN x 45 deg, so the corner clears it with no relief slot: the
# chamfer's least leg plus the contact gap (zero, face on roof, edge on wall)
# covers the corner's greatest radius by at least the .001 in the shop reads
# a size to (tolerance-policy.md "Checks in spec modules and tests").
REBATE_CORNER_R_MAX = 0.0762  # .003 MAX
REBATE_CORNER_R_BAND = (0.0, -REBATE_CORNER_R_MAX)  # (upper, lower) mm
REBATE_CORNER_R_TOL_TYPE = 6  # swTolType_e.swTolMAX
STICK_SEAT_CONTACT_GAP = 0.0
SEAT_MARGIN_MIN = 0.0254  # .001 in
if (
    STICK_RULED_EDGE_CHAMFER_LIMITS[0] + STICK_SEAT_CONTACT_GAP - REBATE_CORNER_R_MAX
    < SEAT_MARGIN_MIN - 1e-9
):
    raise AssertionError("the stick's ruled-edge chamfer does not clear the rebate's roof corner")
ROOF_END_CHAMFER = 1.016  # .04
ROOF_CHAMFER_ANGLE = 45.0
CUT_OVERHANG = 1.0

THUMB_AXIS_X = BLOCK_LENGTH / 2.0
# Near mid-rebate on the two-place grid: the tip only has to land on the
# stick's plain face, so the station takes the title block's .XX (machinist
# review, run 20261031T080758471Z-7cdcb16a, found .165 over-specified).
THUMB_AXIS_Z = 4.318  # .17
THUMB_TAP_DRILL = TAP_DRILL_MM["#4-40"]
THUMB_TAP_SPEC = HoleSpec("tapped", "#4-40", end="through_next", thread_class="2B")
THUMB_HOLE_POINTS = ((THUMB_AXIS_X, 0.0, THUMB_AXIS_Z),)
THUMB_HOLE_NORMAL = (0.0, -1.0, 0.0)

PLATE_HOLE_EDGE_OFFSET = 3.81  # .150
PLATE_HOLE_XS = (PLATE_HOLE_EDGE_OFFSET, BLOCK_LENGTH - PLATE_HOLE_EDGE_OFFSET)
PLATE_HOLE_PITCH = PLATE_HOLE_XS[1] - PLATE_HOLE_XS[0]
PLATE_HOLE_Y = 4.064  # .160
PLATE_CLEARANCE_DIA = 2.3876  # .094, #2 close
PLATE_TAP_DRILL_DIA = 1.8542  # #49 (.073), selected for the brass #2-56 receiver
PLATE_TAP_THREAD_DEPTH = 6.35  # .250
PLATE_TAP_DRILL_DEPTH = 7.62  # .300 cylindrical depth; the drill point continues past it
PLATE_SCREW_PENETRATION = PLATE_SCREW_LENGTH - PLATE_THICKNESS
PLATE_TAP_SPEC = HoleSpec(
    "tapped_bottoming", PLATE_SCREW_THREAD, end="blind", depth_mm=PLATE_TAP_DRILL_DEPTH,
    thread_class="2B",
    overrides_mm={"ThreadDepth": PLATE_TAP_THREAD_DEPTH,
                  "TapDrillDiameter": PLATE_TAP_DRILL_DIA},
)
PLATE_CLEARANCE_SPEC = HoleSpec(
    "clearance", "#2", fit="close",
    overrides_mm={"HoleDiameter": PLATE_CLEARANCE_DIA},
)
BLOCK_PLATE_HOLE_POINTS = tuple((x, PLATE_HOLE_Y, PLATE_Z_MAX) for x in PLATE_HOLE_XS)
PLATE_HOLE_POINTS = tuple((x, PLATE_HOLE_Y, PLATE_Z_MIN) for x in PLATE_HOLE_XS)
PLATE_HOLE_NORMAL = (0.0, 0.0, -1.0)
STOP_MARK = 2.0

# The standard-tap drill points and the major-thread envelopes never meet
# either the window or the orthogonal thumbscrew bore.
PLATE_TAP_TIP_Z = PLATE_TAP_DRILL_DEPTH + PLATE_TAP_DRILL_DIA / 2.0 * DRILL_POINT_H
PLATE_TAP_BACK_WALL = BLOCK_DEPTH - PLATE_TAP_TIP_Z
PLATE_TAP_WINDOW_WEB = WINDOW_Y_MIN - PLATE_HOLE_Y - PLATE_SCREW_MAJOR_DIA / 2.0
PLATE_TAP_THUMB_WEB = min(abs(x - THUMB_AXIS_X) for x in PLATE_HOLE_XS) - (
    PLATE_SCREW_MAJOR_DIA + THUMB_MAJOR_DIA
) / 2.0

BLOCK_VOLUME = BLOCK_LENGTH * BLOCK_HEIGHT * BLOCK_DEPTH
WINDOW_VOLUME = BLOCK_LENGTH * WINDOW_HEIGHT * WINDOW_WIDTH
BLOCK_CHAMFER_VOLUME = ROOF_END_CHAMFER**2 * BLOCK_DEPTH
THUMB_HOLE_VOLUME = math.pi * (THUMB_TAP_DRILL / 2.0)**2 * FLOOR_THICKNESS
PLATE_TAP_VOLUME = 2.0 * math.pi * (PLATE_TAP_DRILL_DIA / 2.0)**2 * (
    PLATE_TAP_DRILL_DEPTH + PLATE_TAP_DRILL_DIA / 2.0 * DRILL_POINT_H / 3.0
)
REBATE_CORNER_VOLUME = BLOCK_LENGTH * REBATE_CORNER_R_MAX**2 * (1.0 - math.pi / 4.0)
BLOCK_FINISHED_VOLUME = (BLOCK_VOLUME - WINDOW_VOLUME + REBATE_CORNER_VOLUME - BLOCK_CHAMFER_VOLUME
                         - THUMB_HOLE_VOLUME - PLATE_TAP_VOLUME)
PLATE_VOLUME = BLOCK_LENGTH * BLOCK_HEIGHT * PLATE_THICKNESS
PLATE_CHAMFER_VOLUME = ROOF_END_CHAMFER**2 * PLATE_THICKNESS
PLATE_HOLE_VOLUME = 2.0 * math.pi * (PLATE_CLEARANCE_DIA / 2.0)**2 * PLATE_THICKNESS
PLATE_FINISHED_VOLUME = PLATE_VOLUME - PLATE_CHAMFER_VOLUME - PLATE_HOLE_VOLUME

BLOCK_DRAWING_DIMENSIONS = {
    "BlockProfile": {"BlockLength", "BlockHeight"},
    "Block": {"BlockDepth"},
    # The consumed rebate profile owns all three: its lines never draw.
    "WindowProfile": {"WindowHeight", "WindowWidth", "BackWall"},
    "RebateCorner": {"RebateCornerR"},
    "RoofThicknessReference": {"RoofThickness"},
    "RoofChamfers": {"RoofChamferSize", "RoofChamferAngle"},
    "ThumbLocationReference": {"ThumbFromEnd", "ThumbFromPlate"},
    "PlateLocationReference": {"PlateLeftFromEnd", "PlateRightFromEnd", "PlateFromHeadFace"},
}
PLATE_DRAWING_DIMENSIONS = {
    "PlateProfile": {"PlateLength", "PlateHeight"},
    "Plate": {"PlateThickness"},
    "RoofChamfers": {"RoofChamferSize", "RoofChamferAngle"},
    "PlateLocationReference": {"PlateLeftFromEnd", "PlateRightFromEnd", "PlateFromHeadFace"},
}
# The pair is drilled together, the PLATE on top: the pair drill puts the
# pilot through both at the plate's three stations, which transfer to the
# block only when the X=0 ends and Y=0 edges, both labelled on each sheet, are
# flush. Both sheets print the stations as references (rule 4 form 2), the
# plate's note 1 giving the screw trial on MHA-MS-02.
LOCATING_END_NOTE = "LOCATING END"
LOCATING_EDGE_NOTE = "LOCATING EDGE"
MATCH_DRILL_DATUM_ALIGNMENT = "LOCATING ENDS AND EDGES FLUSH"
# The plate is the .040 brass sheet as supplied: its thickness prints as a
# reference over the stock (rule 4, stock that is good enough stays stock;
# fit audit 2026-11-23, MHA-MS-03.plate_thickness, was +-.004). The analysis
# band is the receiving range, the title block's .XXX: at +-.005 the screws
# still reach 1.5 D into the block's taps and stay short of their full thread
# (asserted below).
PLATE_THICKNESS_TOLERANCE_MM = printed_band_mm(3, unit=UNIT)
# Plain THRU clearance holes: the match-drill, not a band, aligns the pair.
# The stations' analysis band is the title block's .XXX the pair drill's DRO
# places hold: every web below clears the .080 target at it (and still at
# +-.010).
PLATE_HOLE_POSITION_TOLERANCE_MM = printed_band_mm(3, unit=UNIT)
PLATE_LOCATION_DIMENSIONS = frozenset({
    "PlateLeftFromEnd", "PlateRightFromEnd", "PlateFromHeadFace",
})
# The back wall is dimensioned directly, as the 2026-10-09 ruling did for the
# roof, so its .XX band lands on the wall; the .48 envelope depth follows
# from the rebate and the wall and prints as a reference "(.48)".
BLOCK_REFERENCE_DIMENSIONS = frozenset({"BlockDepth"})
# Sizes print the title block's .XX unless they need .XXX: the rebate (its
# +.010/0 for the stick and its R.003 MAX roof-to-back corner); the cover's
# stock thickness and the match-drill stations print as references at their
# exact three-place nominals on both sheets. Angles print whole degrees against
# the title block's +/-1 deg.
_THREE_PLACE = frozenset({
    "WindowWidth", "WindowHeight", "RebateCornerR", "PlateThickness",
    *PLATE_LOCATION_DIMENSIONS,
})


def _places(name: str) -> int:
    if name == "RoofChamferAngle":
        return 0
    return 3 if name in _THREE_PLACE else 2


BLOCK_DRAWING_PRECISION = {
    feature: {name: _places(name) for name in names}
    for feature, names in BLOCK_DRAWING_DIMENSIONS.items()
}
PLATE_DRAWING_PRECISION = {
    feature: {name: _places(name) for name in names}
    for feature, names in PLATE_DRAWING_DIMENSIONS.items()
}
BLOCK_DRAWING_PRECISION_BY_NAME = {name: places for dims in BLOCK_DRAWING_PRECISION.values() for name, places in dims.items()}
PLATE_DRAWING_PRECISION_BY_NAME = {name: places for dims in PLATE_DRAWING_PRECISION.values() for name, places in dims.items()}
BLOCK_MATING_FACE_NOTE = f"{_config.parts('ms-stop-plate')['number']} MATING FACE"
# Native Hole Wizard drill and clearance diameters print .XXX (rule 3, under
# DRILLED HOLES).
HOLE_CALLOUT_PRECISION = 3
# Rule 3: tap and tap-drill depths print two places. At .XX (+-.01) the plate
# taps still hold every proof below: full thread .24 MIN past the screws'
# .225 MAX reach (1.5 D .129 at their .195 MIN), a .03 MIN lead under it,
# and the drill point inside the (.48) block behind a back wall over the
# .080 target (machinist review, run 20261124T113015334Z-32b934c2: the
# .300/.250 depths had no band and no stated function).
TAP_DEPTH_PRECISION = 2
# The rebate's sliding fit on the MS-01 stick: the low limit keeps the least
# clearances (.010 across the width, .004 on the face) and the top limit only
# opens the slide, since the thumb screw seats the stick on the roof. Owner
# ruling 2026-11-21 (tight-tolerance audit, row 12): "MS-02 rebate opens to
# +.010/0 now" (was +.004/0); the plate-tap-to-window web
# (PLATE_TAP_WINDOW_WEB_MIN) drops from .1027 to .0967 against the .080 target.
WINDOW_SIZE_TOLERANCE_MM = (0.0, 0.254)  # +.010/0

assert 0.0 < WINDOW_Y_MIN < WINDOW_Y_MAX < BLOCK_HEIGHT
assert WINDOW_Z_MIN == 0.0 < WINDOW_Z_MAX < BLOCK_DEPTH
assert PLATE_TAP_BACK_WALL > WALL_TARGET_MM
assert PLATE_TAP_WINDOW_WEB > WALL_TARGET_MM and PLATE_TAP_THUMB_WEB > WALL_TARGET_MM
assert PLATE_SCREW_PENETRATION > 1.5 * PLATE_SCREW_MAJOR_DIA
assert PLATE_SCREW_PENETRATION < PLATE_TAP_THREAD_DEPTH < PLATE_TAP_DRILL_DEPTH

BLOCK_DRAWING_VALUES_BY_NAME = {
    "BlockLength": BLOCK_LENGTH, "BlockHeight": BLOCK_HEIGHT,
    "BlockDepth": BLOCK_DEPTH, "WindowHeight": WINDOW_HEIGHT,
    "RoofThickness": ROOF_THICKNESS, "WindowWidth": WINDOW_WIDTH,
    "BackWall": BACK_WALL_THICKNESS,
    "RebateCornerR": REBATE_CORNER_R_MAX,
    "RoofChamferSize": ROOF_END_CHAMFER, "RoofChamferAngle": ROOF_CHAMFER_ANGLE,
    "ThumbFromEnd": THUMB_AXIS_X, "ThumbFromPlate": THUMB_AXIS_Z,
    "PlateLeftFromEnd": PLATE_HOLE_XS[0], "PlateRightFromEnd": PLATE_HOLE_XS[1],
    "PlateFromHeadFace": PLATE_HOLE_Y,
}
PLATE_DRAWING_VALUES_BY_NAME = {
    "PlateLength": BLOCK_LENGTH, "PlateHeight": BLOCK_HEIGHT,
    "PlateThickness": PLATE_THICKNESS,
    "RoofChamferSize": ROOF_END_CHAMFER, "RoofChamferAngle": ROOF_CHAMFER_ANGLE,
    "PlateLeftFromEnd": PLATE_HOLE_XS[0], "PlateRightFromEnd": PLATE_HOLE_XS[1],
    "PlateFromHeadFace": PLATE_HOLE_Y,
}
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 2:1"
# The block's pictorial looks from +X+Y-Z: the stop-plate mating face with its
# taps, the roof and an open rebate end. The built-in *Isometric showed only
# the plain back face (machinist review at a7e406323).
BLOCK_ISOMETRIC_OCTANT = (1, 1, -1)

# Arithmetic print-worst proof, using the title block the sheets actually
# print. The additional stock-length allowance is a design reserve requested
# for this joint, NOT a claim that McMaster certifies that length tolerance.
TAP_DEPTH_TOLERANCE_MM = printed_band_mm(TAP_DEPTH_PRECISION, unit=UNIT)
BLOCK_PRINTED_BANDS_MM = {
    name: printed_band_mm(BLOCK_DRAWING_PRECISION_BY_NAME[name], unit=UNIT)
    for name in ("BlockLength", "BlockHeight", "RoofThickness", "BackWall")
}
PLATE_PRINTED_BANDS_MM = {
    name: printed_band_mm(PLATE_DRAWING_PRECISION_BY_NAME[name], unit=UNIT)
    for name in ("PlateLength", "PlateHeight")
}
DRILL_OVERSIZE_MM = drilled_oversize_mm(unit=UNIT)
PLATE_SCREW_LENGTH_RESERVE_MM = 0.254
PLATE_THICKNESS_MIN = PLATE_THICKNESS - PLATE_THICKNESS_TOLERANCE_MM
PLATE_THICKNESS_MAX = PLATE_THICKNESS + PLATE_THICKNESS_TOLERANCE_MM
PLATE_SCREW_PENETRATION_MIN = PLATE_SCREW_LENGTH - PLATE_SCREW_LENGTH_RESERVE_MM - PLATE_THICKNESS_MAX
PLATE_SCREW_PENETRATION_MAX = PLATE_SCREW_LENGTH + PLATE_SCREW_LENGTH_RESERVE_MM - PLATE_THICKNESS_MIN
PLATE_FULL_THREAD_MIN = PLATE_TAP_THREAD_DEPTH - TAP_DEPTH_TOLERANCE_MM
PLATE_FULL_THREAD_MAX = PLATE_TAP_THREAD_DEPTH + TAP_DEPTH_TOLERANCE_MM
PLATE_TAP_LEAD_MIN = PLATE_TAP_DRILL_DEPTH - TAP_DEPTH_TOLERANCE_MM - PLATE_FULL_THREAD_MAX
# The reference depth is the rebate plus the directly toleranced back wall.
BLOCK_DEPTH_MIN = (WINDOW_WIDTH + WINDOW_SIZE_TOLERANCE_MM[0]
                   + BACK_WALL_THICKNESS - BLOCK_PRINTED_BANDS_MM["BackWall"])
PLATE_TAP_BACK_WALL_MIN = BLOCK_DEPTH_MIN - (
    PLATE_TAP_DRILL_DEPTH + TAP_DEPTH_TOLERANCE_MM
    + (PLATE_TAP_DRILL_DIA + DRILL_OVERSIZE_MM) / 2.0 * DRILL_POINT_H
)
ROOF_THICKNESS_MIN = ROOF_THICKNESS - BLOCK_PRINTED_BANDS_MM["RoofThickness"]
WINDOW_FLOOR_MIN = BLOCK_HEIGHT - BLOCK_PRINTED_BANDS_MM["BlockHeight"] - (
    ROOF_THICKNESS + BLOCK_PRINTED_BANDS_MM["RoofThickness"]
    + WINDOW_HEIGHT + WINDOW_SIZE_TOLERANCE_MM[1]
)
# Reference labels do not make the transferred axes float: retain the plate
# master's absolute .XXX band in both the receiver and cover worst-case proofs.
# A 2B internal thread has no specified maximum major; the tap that cuts it
# does. ASME/ANSI B94.9-1987 machine screw taps, #2-56: cut-thread major max
# 0.0887 in (Table 7), ground-thread 0.0883 in (Table 6). The larger bounds
# the tapped major whichever tap the shop uses.
PLATE_TAP_MAJOR_DIA_MAX = 0.0887 * 25.4
PLATE_TAP_MAJOR_RADIUS_MAX = PLATE_TAP_MAJOR_DIA_MAX / 2.0
PLATE_TAP_WINDOW_WEB_MIN = WINDOW_FLOOR_MIN - (
    PLATE_HOLE_Y + PLATE_HOLE_POSITION_TOLERANCE_MM + PLATE_TAP_MAJOR_RADIUS_MAX
)


def transferred_tap_end_web_min(master_position_band_mm: float) -> float:
    """Receiver end web after transfer from the edge-aligned plate master."""
    radius = PLATE_TAP_MAJOR_RADIUS_MAX
    return min(
        PLATE_HOLE_XS[0] - master_position_band_mm - radius,
        BLOCK_LENGTH - BLOCK_PRINTED_BANDS_MM["BlockLength"] - (
            PLATE_HOLE_XS[1] + master_position_band_mm + radius
        ),
    )


PLATE_TAP_END_WEB_MIN = transferred_tap_end_web_min(PLATE_HOLE_POSITION_TOLERANCE_MM)
WINDOW_BACK_WALL_MIN = BACK_WALL_THICKNESS - BLOCK_PRINTED_BANDS_MM["BackWall"]
PLATE_CLEARANCE_END_WEB_MIN = BLOCK_LENGTH - PLATE_PRINTED_BANDS_MM["PlateLength"] - (
    PLATE_HOLE_XS[1] + PLATE_HOLE_POSITION_TOLERANCE_MM
    + (PLATE_CLEARANCE_DIA + DRILL_OVERSIZE_MM) / 2.0
)
PLATE_CLEARANCE_HEAD_WEB_MIN = BLOCK_HEIGHT - PLATE_PRINTED_BANDS_MM["PlateHeight"] - (
    PLATE_HOLE_Y + PLATE_HOLE_POSITION_TOLERANCE_MM
    + (PLATE_CLEARANCE_DIA + DRILL_OVERSIZE_MM) / 2.0
)
PLATE_RADIAL_CLEARANCE_MIN = (PLATE_CLEARANCE_DIA - PLATE_SCREW_MAJOR_DIA) / 2.0
ROOF_OPEN_END_EDGE = ROOF_THICKNESS - ROOF_END_CHAMFER  # .05 at the approved end-edge break, not the structural roof
# The roof's worst case is exactly the .080 target; allow float rounding only.
_WALL_MIN_MM = WALL_TARGET_MM - 1e-9

assert 0.0 < REBATE_CORNER_R_MAX <= 0.127
assert PLATE_SCREW_PENETRATION_MIN >= 1.5 * PLATE_SCREW_MAJOR_DIA
assert PLATE_SCREW_PENETRATION_MAX < PLATE_FULL_THREAD_MIN
assert PLATE_TAP_LEAD_MIN >= PLATE_SCREW_PITCH  # one-pitch bottoming-tap lead
assert PLATE_TAP_BACK_WALL_MIN >= _WALL_MIN_MM
assert ROOF_THICKNESS_MIN >= _WALL_MIN_MM
assert PLATE_TAP_WINDOW_WEB_MIN >= _WALL_MIN_MM and PLATE_TAP_END_WEB_MIN >= _WALL_MIN_MM
assert WINDOW_BACK_WALL_MIN >= _WALL_MIN_MM
assert PLATE_CLEARANCE_END_WEB_MIN >= _WALL_MIN_MM and PLATE_CLEARANCE_HEAD_WEB_MIN >= _WALL_MIN_MM
assert PLATE_RADIAL_CLEARANCE_MIN > 0.0

# Rule 6: the stick's graduated face slides on the roof underside (the
# rebate ceiling, outward normal -Y at the window top), so that face is the
# one sliding surface the print grades: Ra 63 uin.
BLOCK_SURFACE_FINISHES = (
    SurfaceFinishControl(
        "rebate_slide", MACHINED_UM, PlanarFace((0, -1, 0), -WINDOW_Y_MAX), display_unit=UNIT,
    ),
)

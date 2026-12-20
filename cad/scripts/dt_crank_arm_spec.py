r"""Crank-arm dimensional contract shared by ``build_dt_crank_arm.py`` and
``draw_dt_crank_arm.py``.

Reference pattern for the ``<part>_spec.py`` split. Pure data with no
SolidWorks/COM imports: nominal geometry, derived spans for view layout, and
marked-to-kept dimension names.

Because both scripts import this module while the drawing avoids importing the
build script, ``module_deps_of`` folds spec edits into both recipe digests,
pure build-logic edits skip drawing rebuilds when the ``.SLDPRT`` is unchanged,
and geometry changes re-trigger the drawing through its ``.SLDPRT`` ``file_dep``.

``test_dt_crank_arm_drawing.py`` checks offline (~1 s, no SolidWorks) that the
part marks and the drawing keeps the exact ``DRAWING_DIMENSIONS`` set.
"""

from __future__ import annotations

import math

import _mcmaster_3603t354 as jack_chain
import dt_crank_hub_geometry
from _hole_spec import THREAD_MAJOR_MM, HoleSpec
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import edge_break_chamfer_mm, printed_deviations
from _surface_finish import SurfaceFinishControl
from dt_crank_handle_pivot_screw_spec import THREAD_SIZE as PIVOT_SCREW_THREAD_SIZE
from dt_crank_hub_geometry import (
    ARM_THICKNESS,
    ARM_WIDTH,
    ARM_WIDTH_STOCK_MINUS,
    AXIAL_PIN_DIA,  # noqa: F401 (re-exported to build and drawing)
    AXIAL_PIN_RADIUS_FROM_AXIS,
    FIDUCIAL_MODEL_DEPTH,  # noqa: F401 (re-exported to build)
    FIDUCIAL_MODEL_DIA,  # noqa: F401 (re-exported to build and drawing)
    HUB_SEAT_DIA,
    SEAM_DEPTH,  # noqa: F401 (re-exported to build)
)

# Issue #290: decimal-inch sheet (``drawing_unit: in``). Lengths stay in mm,
# with each arm-owned nominal matching its exact printed inch decimal.
UNIT = "in"
if UNIT != dt_crank_hub_geometry.UNIT:
    raise AssertionError("the matched arm and hub print in different units")
EDGE_BREAK_MAX_MM = edge_break_chamfer_mm(unit=UNIT)


# Nominal geometry
ARM_C2C = 74.93  # 2.95
# User ruling 2026-09-29 (ch11 p.14 photo re-check): the handle end is a full
# semicircle concentric with the handle pivot, the same R.50 as the hub end.
END_RADIUS = ARM_WIDTH / 2.0
# U33: the MHA-DT-32 slotted shoulder screw threads through the arm and carries
# the handle.  The end arc shares the pivot's centre, so its tapped web to the
# end is judged at the printed worst case of the end radius alone (U27).
HANDLE_PIVOT_HOLE_SPEC = HoleSpec("tapped", PIVOT_SCREW_THREAD_SIZE)
_PIVOT_THREAD_R = THREAD_MAJOR_MM[HANDLE_PIVOT_HOLE_SPEC.size] / 2.0
_END_RADIUS_LOWER, _END_RADIUS_UPPER = printed_deviations(END_RADIUS, 2, unit=UNIT)
PIVOT_END_WEB_NOMINAL = END_RADIUS - _PIVOT_THREAD_R
PIVOT_END_WEB_WORST = PIVOT_END_WEB_NOMINAL + _END_RADIUS_LOWER
if PIVOT_END_WEB_WORST < WALL_TARGET_MM:
    raise AssertionError(
        f"handle-pivot thread leaves {PIVOT_END_WEB_WORST:.2f} mm to the arm end"
    )

# The axial MHA-DT-VN-59 groove is match-drilled in the assembled arm/hub.  Its
# centre rides the hub-seat interface at six o'clock (toward the hanging handle);
# its length is shared as exactly half the arm thickness.
AXIAL_PIN_X = AXIAL_PIN_RADIUS_FROM_AXIS
AXIAL_PIN_Y = 0.0

# The arm owns one shallow punched alignment witness; the matching mark is on
# the crankshaft (MHA-DT-11) dome, and the drive-train assembly lines the two up
# before the taper ream.  Its diameter and depth are a visual representation,
# never printed; its centre prints as two ordinates from the hub-seat axis.
#
# The centre must land on the flat outboard face at every accepted part
# (codjiflo P2 on #2005: the first band was checked against the nominal bore).
# That face's worst-case annulus runs from the seat bore's printed upper limit
# plus its edge break out to the boss end's printed lower limit less its break.
FIDUCIAL_FACE_RADII = (
    (HUB_SEAT_DIA + printed_deviations(HUB_SEAT_DIA, 2, unit=UNIT)[1]) / 2.0
    + EDGE_BREAK_MAX_MM,
    END_RADIUS + _END_RADIUS_LOWER - EDGE_BREAK_MAX_MM,
)
# The mark stands at 135 degrees near that annulus's mid-radius, each ordinate
# .31 at the title block's .XX: anywhere in that square band the centre stays
# on the face.
_FIDUCIAL_AXIS = 7.874  # .31
FIDUCIAL_X = -_FIDUCIAL_AXIS
FIDUCIAL_Y = _FIDUCIAL_AXIS
FIDUCIAL_RADIAL_LIMITS = tuple(
    2.0**0.5 * (_FIDUCIAL_AXIS + deviation)
    for deviation in printed_deviations(_FIDUCIAL_AXIS, 2, unit=UNIT)
)
if not (
    FIDUCIAL_FACE_RADII[0]
    < FIDUCIAL_RADIAL_LIMITS[0]
    < FIDUCIAL_RADIAL_LIMITS[1]
    < FIDUCIAL_FACE_RADII[1]
):
    raise AssertionError(
        f"punch witness band reaches {FIDUCIAL_RADIAL_LIMITS} from the hub-seat axis, "
        f"off the worst-case flat face {FIDUCIAL_FACE_RADII}"
    )

# Keeper-chain anchor (ch11 p.14; owner ruling 2026-11-08, #2144 item 9.2): a
# #2-56 brass binding-head screw (MHA-DT-VN-70) clamps the end link of the
# MHA-DT-VN-65 jack chain flat on the outboard face through the link's eye.
# Tapped THRU the 5/16 bar (drawing-guidelines.md rule 17, audit W7) for full
# thread depth with no blind floor. Positioned .11 from the arm's +Y edge
# (crank frame's -X edge) so the link's standing eye clears past that edge.
ANCHOR_SCREW_X = 20.066  # .79
ANCHOR_SCREW_Y = 9.906  # .39
ANCHOR_HOLE_SPEC = HoleSpec("tapped", "#2-56")

# MHA-DT-31 is a light press in MHA-DT-06 and pinned; nothing runs in this part.
SURFACE_FINISHES: tuple[SurfaceFinishControl, ...] = ()

# Derived spans.
ARM_END_X = ARM_C2C + END_RADIUS
HALF_WIDTH = ARM_WIDTH / 2.0
# Locate bore and pivot axis from the top long edge (fan-out round 5, rule 10;
# Main 2026-11-07), at half the as-rolled width on the .XX row (L2, owner
# ruling 2026-11-08 Pedro, #2144 item 6.3). The hub-seat cheek check
# (ARM_CHEEK_WORST_MM) assumes a centered bore in the thinnest bar, so the near
# side deducts the .XX offset plus half the mill width band. The construction
# line sits two-thirds of the way from the anchor tap to the pivot in the only
# open span above the top edge.
AXIS_FROM_EDGE_STATION_X = (ANCHOR_SCREW_X + 2.0 * ARM_C2C) / 3.0
ARM_CHEEK_OFF_CENTRE_WORST_MM = (
    dt_crank_hub_geometry.ARM_CHEEK_WORST_MM
    - dt_crank_hub_geometry.GENERAL_2PL_TOL_MM
    - ARM_WIDTH_STOCK_MINUS / 2.0
)
if ARM_CHEEK_OFF_CENTRE_WORST_MM < WALL_TARGET_MM:
    raise AssertionError(
        f"hub-seat cheek {ARM_CHEEK_OFF_CENTRE_WORST_MM:.3f} mm with the axis at"
        " .XX from the top edge is under the .080 in target"
    )

# The anchor is located from its near edge (AnchorOffset) at .XXX because a .XX
# band would push the tap wall below the rule 17 floor. If measured from the
# centerline, mill minus subtracts ARM_WIDTH_STOCK_MINUS / 2 from the edge
# distance; the wall check uses the tighter of the two.
ANCHOR_OFFSET_PLACES = 3
ANCHOR_EDGE_DIST = HALF_WIDTH - ANCHOR_SCREW_Y  # 2.794 (.110)
_ANCHOR_OFFSET_DEV = printed_deviations(ANCHOR_EDGE_DIST, ANCHOR_OFFSET_PLACES, unit=UNIT)
ANCHOR_EDGE_DIST_MIN = ANCHOR_EDGE_DIST + min(
    _ANCHOR_OFFSET_DEV[0], -ARM_WIDTH_STOCK_MINUS / 2.0
)  # 2.667 (.105)
ANCHOR_EDGE_DIST_MAX = ANCHOR_EDGE_DIST + _ANCHOR_OFFSET_DEV[1]  # 2.921 (.115)
# Owner ruling 2026-11-08 (#2144 item 9.2; Main: the edge move and its wall
# are "minor, within the #989 band"): the #2-56 major's wall to the edge holds
# the .060 floor, under the .080 target, so the tap states it (rule 20).
ANCHOR_TAP_WALL_MIN = (
    ANCHOR_EDGE_DIST_MIN - THREAD_MAJOR_MM[ANCHOR_HOLE_SPEC.size] / 2.0
)  # 1.575 (.062)
if ANCHOR_TAP_WALL_MIN < WALL_FLOOR_MM:
    raise AssertionError(
        f"keeper-chain anchor tap leaves {ANCHOR_TAP_WALL_MIN:.3f} mm to the arm edge, "
        f"under the {WALL_FLOOR_MM} mm floor"
    )
# The modelled end link (owner ruling 2026-11-08): its screw eye lies flat
# round the screw, its standing eye c = A - ID along the link toward the edge.
# The screw eye's outer radius stays on the face at the nearest printed edge;
# the standing eye's wire meets the face plane past the edge at the farthest.
# Measured in the face plane, the wire centre stands off it at least w/2 (the
# assembly adds air, which only moves it further past), so the eye's reach
# toward the screw at the face is sqrt(R^2 - (w/2)^2), R = ID/2 + w.


def standing_eye_face_reach(eye_id: float) -> float:
    """How far from the screw axis the standing eye's wire meets the face plane."""
    outer_r = eye_id / 2.0 + jack_chain.WIRE_DIA
    return jack_chain.eye_centre_spacing(eye_id) - (
        outer_r**2 - (jack_chain.WIRE_DIA / 2.0) ** 2
    ) ** 0.5


ANCHOR_EYE_OUTER_R = jack_chain.EYE_ID / 2.0 + jack_chain.WIRE_DIA  # 2.654 (.1045)
if ANCHOR_EYE_OUTER_R > ANCHOR_EDGE_DIST_MIN:
    raise AssertionError("the keeper chain's screw eye overhangs the arm edge")
ANCHOR_STANDING_EYE_AIR = standing_eye_face_reach(jack_chain.EYE_ID) - ANCHOR_EDGE_DIST_MAX
if ANCHOR_STANDING_EYE_AIR <= 0.0:
    raise AssertionError("the keeper chain's standing eye reaches the arm face")
# At the largest published eye (EYE_ID_MAX, .1535) the screw eye overhangs
# the nearest edge by about .019 (harmless: it is clamped on the face inside
# it) and the standing eye just meets the face plane at the farthest edge
# (0.0000 in, before the assembly's air under the link).
ANCHOR_EYE_MAX_OVERHANG = (
    jack_chain.EYE_ID_MAX / 2.0 + jack_chain.WIRE_DIA - ANCHOR_EDGE_DIST_MIN
)
ANCHOR_STANDING_EYE_AIR_AT_EYE_MAX = (
    standing_eye_face_reach(jack_chain.EYE_ID_MAX) - ANCHOR_EDGE_DIST_MAX
)
if ANCHOR_STANDING_EYE_AIR_AT_EYE_MAX < 0.0:
    raise AssertionError(
        "at the largest published eye the keeper chain's standing eye reaches the arm face"
    )

# Width and thickness are as-rolled bar fractions under the "AS SUPPLIED" stock
# note, governed by mill tolerance so MHA-DT-32 thread engagement holds (Codex
# #892; U41 platform precedent). Width comes from the imported reference sketch;
# thickness is dimensioned across side-view faces on the sheet.
STOCK_FRACTION_DENOMINATOR = 16
STOCK_FRACTION_DIMENSIONS = {"Width": ARM_WIDTH, "Thickness": ARM_THICKNESS}

# Marked dimensions imported by the drawing. The axial seam groove is
# match-drilled at assembly and carries no independent size or location
# dimension; the punch witness prints only its location from the hub-seat axis.
# Both end radii are concentric with the hub seat and handle pivot, locating
# both on the arm's mid-width axis.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "ArmOutline": {"BossRadius", "EndRadius"},
    "FiducialProfile": {"FiducialX", "FiducialY"},
    "HubSeatProfile": {"HubSeatDia"},
    "StationReference": {
        "PivotStation",
        "AnchorStation",
        "AnchorOffset",
        "AxisFromEdge",
        "Width",
    },
}

# Decimal places are authored on the model: every arm dimension takes .XX
# except AnchorOffset (.XXX for the tap wall). The hub-seat bore is machined
# first at .XX and MHA-DT-31 is turned to suit it.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    feature: dict.fromkeys(names, 2) for feature, names in DRAWING_DIMENSIONS.items()
}
DRAWING_PRECISION["StationReference"]["AnchorOffset"] = ANCHOR_OFFSET_PLACES
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}

# Sheet-derived reference dimensions (extreme-to-extreme overall and MHA-DT-VN-59
# seam station from the bore axis). Their precisions live here for the drawing
# to read (drawing-simplicity-policy.md).
DRAWING_REFERENCE_PRECISION: dict[str, int] = {
    "overall length reference": 2,
    "seam station reference": 2,
}

# Rule 7 notes: the as-supplied stock note is required because the U29 cheek
# around the hub seat meets its wall target only under mill width tolerance.
# The fiducial and pivot-tap mouth limit are flagged at their features
# (dt_crank_arm_notes).
STOCK_NOTE = "1. WIDTH AND THICKNESS: CF FLAT BAR AS SUPPLIED."
# Hub seat bonded slip fit, flagged from the seat callout (SEE NOTE 2). Owner
# ruling 2026-11-24, fit audit Q21: bore machined first, MHA-DT-31 seat turned
# to match, bonded with Loctite 638 (no press); hand-slide acceptance prints
# once on the hub (the member made last).
SEAT_PRESS_NOTE = (
    "2. HUB SEAT: MHA-DT-31 IS TURNED TO THIS BORE;"
    " BONDED WITH LOCTITE 638."
)
# MHA-DT-VN-59 pin hole across the bore/hub joint, flagged from its drill
# callout (SEE NOTE 3) to keep the callout concise (rule 7). Drilled 5/32 and
# bonded (fit audit 2026-11-23, MHA-DT-06_DT-31.seam_pin; owner ruling
# 2026-11-01 permanent pair; plain wording per rule 26, fan-out round 3). Line
# width stays clear of the title block (x 0.216 at 2.67 mm/char).
#
# Diametral bond clearance prints in the note (rule 23, machinist review r1
# farm run 20261124T110807008Z). Pin 98381A487 is 5/32 +.0001/+.0003 as
# supplied in a 5/32 drill hole (+.004/0 DRILLED HOLES row): .0003 tight at the
# smallest hole (light tap home, compound wetting pin, as on MHA-DT-VN-69) to
# .0039 clearance at the largest hole, inside Loctite 638's max gap.
_SEAM_PIN_DIA_BAND_IN = (0.0001, 0.0003)  # 98381A487 catalogue
_seam_pin_limits = tuple(AXIAL_PIN_DIA + band * 25.4 for band in _SEAM_PIN_DIA_BAND_IN)
SEAM_BOND_CLEARANCE_MM = (
    AXIAL_PIN_DIA - max(_seam_pin_limits),
    dt_crank_hub_geometry.SEAM_HOLE_DIA_MAX - min(_seam_pin_limits),
)  # (-.0003, .0039) in
# Check against Loctite 638's max gap from dt_crank_hub_geometry (already
# imported; importing cone_tip_cluster would widen crank recipe deps).
if SEAM_BOND_CLEARANCE_MM[1] > dt_crank_hub_geometry._LOCTITE_638_MAX_GAP_MM:
    raise AssertionError("MHA-DT-VN-59's bond gap passes LOCTITE 638's largest")
if SEAM_BOND_CLEARANCE_MM[1] - SEAM_BOND_CLEARANCE_MM[0] < 0.0254 - 1e-9:
    raise AssertionError("MHA-DT-VN-59's bond range is under .001 wide (rule 4)")
# Rounded outward: tight end floored to .0001, loose end ceiled to .001. Prints
# as interference-to-clearance (rule 4 form 1, rule 23) because the tight end
# (.15655 pin in .15625 hole) is actual interference. Shared by arm note 3 and
# hub seam callout.
_SEAM_BOND_MIN_IN = math.floor(round(SEAM_BOND_CLEARANCE_MM[0] / 25.4 * 1e4, 6)) / 1e4
_SEAM_BOND_MAX_IN = math.ceil(round(SEAM_BOND_CLEARANCE_MM[1] / 25.4 * 1e3, 6)) / 1e3
if not _SEAM_BOND_MIN_IN < 0.0 < _SEAM_BOND_MAX_IN:
    raise AssertionError("MHA-DT-VN-59's fit no longer runs interference to clearance")
_SEAM_BOND_LOW_TEXT = f"{-_SEAM_BOND_MIN_IN:.4f}".removeprefix("0")
_SEAM_BOND_HIGH_TEXT = f"{_SEAM_BOND_MAX_IN:.3f}".removeprefix("0")
SEAM_BOND_CLEARANCE_TEXT = (
    f"{_SEAM_BOND_LOW_TEXT} INTERFERENCE TO {_SEAM_BOND_HIGH_TEXT} CLEARANCE"
)
# The seam's station prints REF here; MHA-DT-31 prints it (.38), so the note
# names that sheet as the location's owner ([dwg.spec.fit-necessity]).
SEAM_NOTE = (
    "3. DRILL ACROSS BORE/HUB JOINT AT ASSEMBLY PER MHA-DT-31; PERMANENT PAIR.\n"
    f"   PIN MHA-DT-VN-59, LOCTITE 638 BOND: {SEAM_BOND_CLEARANCE_TEXT}."
)
DRAWING_NOTES = "\n".join((STOCK_NOTE, SEAT_PRESS_NOTE, SEAM_NOTE))
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:1"

r"""Dimensional contract shared by ``build_pn_pen_v_block.py``,
``draw_pn_pen_v_block.py``, and ``pn_pen_carriage_geom``.

Pure data with no SolidWorks/COM imports.

Part frame: length X 0..BLOCK_LENGTH (x = 0 is the paper-end face), height Y
0..BLOCK_HEIGHT (y = 0 is the bottom face), depth Z with z = 0 at the neck's
front face (away from the paper). In plan the block is a simplified E: a neck
(x 0..RELIEF_X0, z 0..NECK_DEPTH) straddled by the stirrup and carrying the V,
and a body (x RELIEF_X0..BLOCK_LENGTH, BODY_Z0..BODY_Z1, wider by
BODY_SIDE_STEP per side) carrying the relief slot, pivot bore, and set screw
entering from z = BODY_Z0.

Derived from the engineerguy 4/4 video (9:15-10:34) and the 2026-10 design
brief (``balance_options.png`` panel C):

* The marker grip (``pn_vn_pen_marker_spec.BARREL_DIA``, Sharpie Fine Point)
  seats in a 90 deg V-groove along the neck underside, pressed up by the
  stirrup thumb screw so the V centres the barrel across barrel tolerances.
* The wider silver marker body clears through a flat-roofed relief slot in the
  body, whose extra width keeps both slot walls above the rule 17 .080 target
  at .XX.
* The rod's turned pivot drops into a #30 drilled pivot bore past the step;
  the rod's square shoulder rests on the block top and a #4-40 front-face set
  screw locks pen yaw to the paper (book: "a small set screw that adjusts the
  angle of the pen").
* ``BLOCK_LENGTH`` trims the carriage CG onto the rod axis
  (solved and asserted in ``pn_pen_carriage_geom``).

Drawing contract: the pivot bore is a sketched drilled cut (diameter under the
title block's DRILLED HOLES row); the set-screw tap is a Hole Wizard feature
printing as a native hole callout with marked station dimensions. The bore
top-edge chamfer prints as an explicit native two-limit band (.012-.016,
owner ruling A3, 2026-12-11, #3252) clearing the rod shoulder-root fillet
while preserving the rod seat flats (guarded below); the set-screw tap wall
prints as a native rule-20 single MIN limit (.064 MIN, RV-01) and exports as
a scalar minimum with no unprinted upper limit.
No GD&T (drawing-simplicity-policy.md rule 5) and no roughness symbols: the
pivot is clamped stationary (rule 6). Material and finish (bright brass) sit in
the title block, so the sheet carries no general note.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import _config
from _hole_spec import HoleSpec, TAP_DRILL_MM, THREAD_MAJOR_MM
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _milled_corner_limit import (
    CORNER_PLACES,
    CORNER_R,
    CORNER_REASON,
    corner_prefix,
    corner_r_limits,
)
from _package_units import drawing_unit
from _printed_tolerance import (
    angular_band_deg,
    drilled_oversize_mm,
    inside_corner_radius_mm,
    printed_deviations,
)
import pn_pen_rod_spec as rod
import pn_vn_pen_marker_spec as marker
import sh_vn_arbor_set_screw_spec as rod_set_screw

# #290: the sheet prints decimal inch (``drawing_unit: in``). Lengths stay in
# millimetres, each the exact decimal of its printed inch value, except two
# carriage closures kept in millimetres and printed rounded: block height (sets
# stud-eye height with pn_pen_rod_spec.SQUARE_LENGTH,
# pn_pen_carriage_geom.STUD_HEAD_TOP_REST_Y) and V mouth width 12.0 (sets
# marker axis, pn_pen_carriage_geom.MARKER_POS). Checks below use printed
# limits (printed_deviations).
UNIT = drawing_unit("parts/pn-pen-v-block", _config.parts("pn-pen-v-block"))
# Undimensioned internal corners (V apex rounds) are governed by the title
# block's INSIDE CORNERS R.040 MAX. Relief-slot corners at the step print their
# own R.065 (RELIEF_CORNER_R below).
INSIDE_CORNER_R_MAX = inside_corner_radius_mm(unit=UNIT)

# X, along the marker: CG solve (pn_pen_carriage_geom) puts carriage plan CG on
# the rod axis at this length on the .XX grid.
BLOCK_LENGTH = 26.162  # 1.03
BLOCK_HEIGHT = 18.0  # Y; closure, prints .71
# Depth (Z): neck and body, centred on DEPTH_MID_Z.
# Rounds down to .70 so the stirrup window clears the neck by .02 per side
# (pn_pen_frame_spec).
NECK_DEPTH = 17.78  # .70; z 0..NECK_DEPTH
BODY_SIDE_STEP = 2.032  # .08; the body stands this proud of the neck each side
BODY_Z0 = -BODY_SIDE_STEP  # the body's front face: the depth datum
BODY_Z1 = NECK_DEPTH + BODY_SIDE_STEP
BODY_DEPTH = round(BODY_Z1 - BODY_Z0, 6)  # 21.844, .86
DEPTH_MID_Z = NECK_DEPTH / 2.0  # the V, the relief and the pivot bore centre here


def depth_station(z: float) -> float:
    """A part-frame z as the print's station from the body's front face."""
    return round(z - BODY_Z0, 6)


# V-groove (grip seat), x 0..RELIEF_X0.
# Defined by each flank's angle to the bottom face and both mouth edges as
# baseline stations from the body's front face (all four driving in
# VGrooveProfile), fixing each flank independently (blind review: an included
# angle left them free to tilt together). Per drawing-guidelines.md rule 16,
# the apex has a V_FLAT_WIDTH driving flat (.XX) matching a 90 deg chamfer mill
# or small end mill; flat height prints as a driven reference.
V_FLANK_ANGLE_DEG = 45.0  # each flank to the bottom face; prints "2X 45" deg
V_ANGLE_DEG = 180.0 - 2.0 * V_FLANK_ANGLE_DEG  # the included angle, 90
# The mouth's 12.0 width is a closure (module docstring): it prints as the
# two rounded mouth stations, centred on the neck.
V_MOUTH_WIDTH = 12.0
V_MOUTH_Z0 = round((NECK_DEPTH - V_MOUTH_WIDTH) / 2.0, 6)  # 2.89 (prints .19)
V_MOUTH_Z1 = round(V_MOUTH_Z0 + V_MOUTH_WIDTH, 6)  # 14.89 (prints .67)
_HALF = math.radians(V_ANGLE_DEG / 2.0)
V_APEX_Y = round(
    (V_MOUTH_WIDTH / 2.0) / math.tan(_HALF), 6
)  # 6.0: apex height above the bottom face, centred in Z
# A barrel of radius r in the V: axis r/sin(half-angle) below the apex, the two
# contact lines r*sin(half-angle) below it.
MARKER_AXIS_Y = V_APEX_Y - (marker.BARREL_DIA / 2.0) / math.sin(_HALF)
V_CONTACT_Y = V_APEX_Y - (marker.BARREL_DIA / 2.0) * math.sin(_HALF)
V_FLAT_WIDTH = 2.032  # .08
V_FLAT_Y = round(V_APEX_Y - (V_FLAT_WIDTH / 2.0) / math.tan(_HALF), 6)  # 4.984
# The groove's section: the V's triangle less the tip the flat leaves standing.
V_GROOVE_AREA = (
    V_APEX_Y * V_MOUTH_WIDTH / 2.0 - V_FLAT_WIDTH * (V_APEX_Y - V_FLAT_Y) / 2.0
)  # 35.0
# The flat meets each flank in an internal corner no cutter leaves sharp: the
# tip radius of a chamfer mill or the corner of an end mill.  Nothing needs it
# smaller than the title block's INSIDE CORNERS R.040 MAX (at that limit the
# grip still clears the rounds and seats on the straight flanks, guard below),
# so the sheet prints no radius and the title block governs (machinist review
# 8c9a0a7: a bare R.020 MAX read as an unexplained tightening).  The model
# carries a .020 tip.
V_APEX_FILLET_R = 0.508  # .020
if V_APEX_FILLET_R > INSIDE_CORNER_R_MAX:
    raise AssertionError("the modelled apex round exceeds the title block's corner")
# Each round turns through 90 deg - half-angle (flat to flank) and fills
# r^2 (tan(turn/2) - turn/2) of its corner.
_APEX_TURN = math.pi / 2.0 - _HALF
V_APEX_FILLET_AREA = (
    2.0 * V_APEX_FILLET_R**2 * (math.tan(_APEX_TURN / 2.0) - _APEX_TURN / 2.0)
)  # 0.011
# The groove's finished section: the trapezoid less the rounds in its corners.
V_GROOVE_SECTION = V_GROOVE_AREA - V_APEX_FILLET_AREA

# Relief slot (body clearance), x RELIEF_X0..BLOCK_LENGTH.
# Placed so the drilled pivot bore drops wholly into the slot at printed limits
# (at 10.0 mm the bore stood 0.5 mm off the step and broke through in a
# crescent at limits; machinist review final4). The neck and V seat end at
# RELIEF_X0, aligned with the body step faces.
RELIEF_X0 = 8.89  # .35
RELIEF_Z0 = 1.016  # .04 near (front) wall; prints .12 from the datum
RELIEF_Z1 = round(NECK_DEPTH - RELIEF_Z0, 6)  # far (back) wall; prints .74
RELIEF_WIDTH = round(RELIEF_Z1 - RELIEF_Z0, 6)
RELIEF_HEIGHT = 6.604  # .26
# Two internal corners at the step (x = RELIEF_X0) keep the end mill's radius.
# Owner ruling 2026-11-23, tool audit Q9: "Print a local corner limit R.065
# (.060-.070), cut with the 1/8 end mill; no 5/64 cutter" (_milled_corner_limit).
# Prints 2X R.065 at .XXX; checks below use R.070 max. Modelled as plan arcs in
# the slot profile.
RELIEF_CORNER_R = CORNER_R  # .065
RELIEF_CORNER_R_MIN, RELIEF_CORNER_R_MAX = corner_r_limits(unit=UNIT)
# V cut runs one corner radius past the step to where the corner arcs end; its
# section lies wholly inside the slot (guarded below), avoiding a sliver under
# a flank on the step face (machinist review final2).
V_CUT_LENGTH = RELIEF_X0 + RELIEF_CORNER_R
if not (RELIEF_Z0 < V_MOUTH_Z0 and V_MOUTH_Z1 < RELIEF_Z1 and V_APEX_Y < RELIEF_HEIGHT):
    raise AssertionError("past the step the V must lie inside the relief slot")

# Pivot bore (rod's turned end): sketched cut from top face into relief slot.
# Owner ruling 2026-11-24, fit audit Q20 ("APPROVED as recommended", option A):
# drilled #30 with #290's .126 rod pivot unchanged since the set screw clamps
# the pivot stationary. Band is the title block's DRILLED HOLES row (analysis
# only, no native band).
PIVOT_BORE_DRILL = "#30"
PIVOT_BORE_DIA = 3.2639  # .1285, a #30 drill
PIVOT_BORE_BAND = (drilled_oversize_mm(unit=UNIT), 0.0)  # (upper, lower): +.004/0
# Just past the step (guard below); the CG solve sets the length.
PIVOT_BORE_X = 12.446  # .49
# 45 deg chamfer on bore top edge where the rod's square shoulder seats: clears
# pn_pen_rod_spec.SHOULDER_FILLET_R MAX and stays inside the rod shoulder's
# seat flats. Printed as explicit native limits .012-.016 (owner ruling A3,
# 2026-12-11, #3252; necessity N-01 in cad/config/necessity/pn-pen-v-block.yaml).
PIVOT_BORE_TOP_CHAMFER = 0.3048  # .012
# (upper, lower): nominal is the lower limit (lower 0); upper is the functional
# cap that still leaves the rod's seat flats (guarded below).
PIVOT_CHAMFER_BAND = (0.1016, 0.0)  # +.004 -> .012-.016
PIVOT_CHAMFER_LIMITS = (
    PIVOT_BORE_TOP_CHAMFER,
    round(PIVOT_BORE_TOP_CHAMFER + PIVOT_CHAMFER_BAND[0], 6),
)
PIVOT_CHAMFER_TOL_TYPE = 3  # swTolType_e.swTolLIMIT: prints ".016 / .012"
PIVOT_CHAMFER_PLACES = 3

# Neck top-edge breaks (owner seat ruling 2026-11-23, withdrawing the stirrup
# PN-01 B1 window change): "break the v-block neck's two top edges .080 x 45°
# (.075 to .085, cut with the 1/4 in 90° chamfer mill that part already uses)".
# Clears the stirrup's R.065 (.060-.070, tool audit Q9) window corners so they
# cannot ride a square edge (pn_pen_carriage_geom.window_corner_ride_max). The
# chamfer mill runs past NECK_BREAK_FULL_X (past the stirrup's .32 max far
# face) and feeds up .02 short of the step so the cone's top-face circle
# (radius .080 = BODY_SIDE_STEP) clears the body's side face.
NECK_EDGE_BREAK = 2.032  # .080
NECK_EDGE_BREAK_PLACES = 3
NECK_EDGE_BREAK_MIN, NECK_EDGE_BREAK_MAX = (
    NECK_EDGE_BREAK + d
    for d in printed_deviations(NECK_EDGE_BREAK, NECK_EDGE_BREAK_PLACES, unit=UNIT)
)
NECK_BREAK_FULL_X = 8.382  # .33

# Rod set screw: #4-40 tapped from the body's front face into the pivot bore.
SET_SCREW_TAP_SPEC = HoleSpec("tapped", rod_set_screw.THREAD, end="through_next")
SET_SCREW_Y = 11.938  # .47
SET_SCREW_TAP_LENGTH = round(
    DEPTH_MID_Z - BODY_Z0 - PIVOT_BORE_DIA / 2.0, 6
)  # 9.3218: body front face to bore wall
# The rod set screw is the shared McMaster 91375A106, #4-40 x 1/4 cup point
# (MHA-SH-VN-54).  Its full-form thread stops one pitch short of the cup and
# 0.75 pitch short of the socket face (the vendor replica,
# diagnostics/diag_build_91375A106).  Its cup seats on the floor of the rod
# pivot's relief groove, .010 inside the bore wall (#2439), so only the
# unthreaded point leaves the tap and all of that full thread engages
# (pn_pen_carriage_geom guards both).
ROD_SET_SCREW_PITCH = 25.4 / 40.0  # #4-40 UNC
ROD_SET_SCREW_FULL_THREAD = round(
    rod_set_screw.LENGTH - rod_set_screw.POINT_LENGTH - 0.75 * ROD_SET_SCREW_PITCH, 6
)  # 5.23875, .206

_WALL = WALL_FLOOR_MM  # drawing-guidelines.md rule 17 (walls and webs) floor
# The carriage hangs the marker on the block's mid-depth: the neck, the body,
# the V and the relief all centre on it (pn_pen_carriage_geom, its mass model).
for _name, _z0, _z1 in (
    ("neck", 0.0, NECK_DEPTH),
    ("body", BODY_Z0, BODY_Z1),
    ("V's mouth edges", V_MOUTH_Z0, V_MOUTH_Z1),
    ("relief's walls", RELIEF_Z0, RELIEF_Z1),
):
    if abs((_z0 + _z1) / 2.0 - DEPTH_MID_Z) > 1e-9:
        raise AssertionError(f"the {_name} must centre on the block's mid-depth")
if min(V_MOUTH_Z0, NECK_DEPTH - V_MOUTH_Z1) < WALL_TARGET_MM:
    raise AssertionError(
        "V-groove leaves under the .080 target lands on the bottom face"
    )
if not 1.0 <= V_CONTACT_Y < V_FLAT_Y:
    raise AssertionError("grip contact lines must lie on the V flanks, under the flat")
if min(RELIEF_Z0 - BODY_Z0, BODY_Z1 - RELIEF_Z1) < WALL_TARGET_MM:
    raise AssertionError("relief slot legs under the rule 17 .080 target")
_BODY_R = marker.BODY_FRONT_DIA / 2.0
_BODY_HALF_CHORD_AT_BOTTOM = math.sqrt(_BODY_R**2 - MARKER_AXIS_Y**2)
if RELIEF_WIDTH / 2.0 - _BODY_HALF_CHORD_AT_BOTTOM < 0.25:
    raise AssertionError("relief slot does not pass the marker body")
if RELIEF_HEIGHT - (MARKER_AXIS_Y + _BODY_R) < 0.25 or RELIEF_HEIGHT <= V_APEX_Y:
    raise AssertionError("relief roof must clear the body and swallow the V apex")
if PIVOT_BORE_X - PIVOT_BORE_DIA / 2.0 <= RELIEF_X0:
    raise AssertionError("pivot bore must drop wholly into the relief slot")
if BLOCK_LENGTH - (PIVOT_BORE_X + PIVOT_BORE_DIA / 2.0) < WALL_TARGET_MM:
    raise AssertionError(
        "the free end leaves under the .080 target past the pivot bore"
    )
if SET_SCREW_TAP_LENGTH < 1.5 * THREAD_MAJOR_MM[rod_set_screw.THREAD]:
    raise AssertionError(
        "rod set-screw tap is under drawing-guidelines.md rule 18 (1.5 D)"
    )
# Rule 18 counts the installed screw's full thread, not the tap's capacity.
if ROD_SET_SCREW_FULL_THREAD < 1.5 * THREAD_MAJOR_MM[rod_set_screw.THREAD]:
    raise AssertionError(
        "rod set screw engages under drawing-guidelines.md rule 18 (1.5 D)"
    )
if rod_set_screw.LENGTH > SET_SCREW_TAP_LENGTH:
    raise AssertionError("rod set screw stands proud of the front face")
# Its hex key reaches the recessed socket down the tap: the key's corners
# clear the tap's minor (drill) diameter.
if (
    rod_set_screw.HEX_AF / math.cos(math.radians(30.0))
    >= TAP_DRILL_MM[rod_set_screw.THREAD]
):
    raise AssertionError("the rod set screw's hex key cannot pass the tap")
if BLOCK_HEIGHT - SET_SCREW_Y - TAP_DRILL_MM[rod_set_screw.THREAD] / 2.0 < _WALL:
    raise AssertionError("rod set-screw tap breaks the block top")
# The relief corners stand RELIEF_CORNER_R into the slot from each wall at the
# step.  The grip seats in the V and may run on past the step (the carriage
# places it 2.5 past); it is widest in the slot at the bottom face (its axis
# is below the block), so the corner must stand clear of it there wherever it
# ends.  The body (wider) must start past x = RELIEF_X0 + RELIEF_CORNER_R; the
# carriage layout owns where it starts.  Both judge the printed R.070.
_GRIP_R = marker.BARREL_DIA / 2.0
_GRIP_GAP_AT_BOTTOM = DEPTH_MID_Z - math.sqrt(_GRIP_R**2 - MARKER_AXIS_Y**2) - RELIEF_Z0
RELIEF_CORNER_GRIP_MARGIN_MIN = _GRIP_GAP_AT_BOTTOM - RELIEF_CORNER_R_MAX
if RELIEF_CORNER_GRIP_MARGIN_MIN < 0.25:
    raise AssertionError("relief corner radius reaches the marker grip")
if RELIEF_Z0 + RELIEF_CORNER_R_MAX >= DEPTH_MID_Z - PIVOT_BORE_DIA / 2.0 - _WALL:
    raise AssertionError("relief corner radius crowds the pivot bore")
# Past the step the V's mouth stands clear of both corner arcs at their
# printed greatest, so the V's run past the step stays inside the slot.
if not (
    RELIEF_Z0 + RELIEF_CORNER_R_MAX < V_MOUTH_Z0
    and V_MOUTH_Z1 < RELIEF_Z1 - RELIEF_CORNER_R_MAX
):
    raise AssertionError("a relief corner arc reaches the V's mouth")
# The rod's shoulder fillet (R MAX) is a quarter round on the pivot, its
# tangent point on the square's seat face R out from the pivot; the set screw
# clamps the pivot against the bore wall, so on that side nothing holds the
# fillet off the bore edge (contact gap 0).  The square seats flat only when
# the chamfer's least leg reaches the tangent point: c_min + gap >= R_max,
# by at least the .001 in the shop reads a size to (tolerance-policy.md
# "Checks in spec modules and tests"; owner audit 2026-11-29, inside-corner
# seats; the R * (2 - sqrt 2) form tested only the fillet's 45 deg point).
# The chamfered mouth must stay inside the square's seat flats.
PIVOT_SEAT_CONTACT_GAP = 0.0
SEAT_MARGIN_MIN = 0.0254  # .001 in
PIVOT_CHAMFER_LEG_MIN = PIVOT_BORE_TOP_CHAMFER + PIVOT_CHAMFER_BAND[1]
if PIVOT_CHAMFER_LEG_MIN + PIVOT_SEAT_CONTACT_GAP - rod.SHOULDER_FILLET_R < SEAT_MARGIN_MIN - 1e-9:
    raise AssertionError("pivot-bore chamfer does not clear the rod shoulder fillet by .001 in")
if (
    PIVOT_BORE_DIA + PIVOT_BORE_BAND[0]
) / 2.0 + PIVOT_BORE_TOP_CHAMFER + PIVOT_CHAMFER_BAND[0] >= (
    rod.ROD_SECTION + rod.SECTION_BAND[1]
) / 2.0:
    raise AssertionError("pivot-bore chamfer eats the rod shoulder's seat flats")


def _on_grid(value_mm: float, places: int) -> bool:
    """True when ``value_mm`` is an exact decimal-inch value at ``places``."""
    inches = value_mm / 25.4
    return math.isclose(round(inches, places), inches, abs_tol=1e-9)


if not _on_grid(PIVOT_BORE_TOP_CHAMFER, PIVOT_CHAMFER_PLACES):
    raise AssertionError("the pivot-bore chamfer must print exactly at its places")

# Marked-dimension contract: feature -> parametric dimension names shown on the
# print. build_pn_pen_v_block marks these and draw_pn_pen_v_block keeps their
# union (enforced offline). SetScrewHole prints as a native Hole Wizard callout
# plus marked station dims (SetScrewX repeats the pivot station on the front
# face). ReliefX0 also sizes the V and neck since the body step aligns with the
# slot (V_CUT_LENGTH runs into the slot).
#
# Depth datum: every Z feature baselines from the body's front face (z = BODY_Z0):
# NeckZ0/NeckZ1, Depth, VMouthZ0/VMouthZ1, ReliefZ0/ReliefZ1, and PivotZ.
# OutlineProfile (Top plane) prints Length plus NeckZ0/NeckZ1/Depth in the
# bottom view (blind reviews final8/final9: end-view step faces read as ribs,
# and omitting Depth made NeckZ1 read as overall). VGrooveProfile (Right plane)
# carries a front-face datum stub for VMouthZ0/VMouthZ1.
#
# ReliefReference and PivotReference lie on section A-A's cutting plane
# (x = PIVOT_BORE_X) since Top-plane relief/bore sketches project edge-on there:
# ReliefReference carries front-face stub, ReliefZ0/ReliefZ1, and ReliefHeight
# on the far wall; PivotReference carries PivotZ and the far-side bore chamfer
# leg. Both save hidden and display in section A-A via _drawing_hidden_sketches.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "OutlineProfile": {"Length", "NeckZ0", "NeckZ1", "Depth"},
    "Block": {"Height"},
    "VGrooveProfile": {
        "VFlankAngle",
        "VFlatWidth",
        "VFlatY",
        "VMouthZ0",
        "VMouthZ1",
    },
    "ReliefProfile": {"ReliefX0", "ReliefCornerR"},
    "ReliefReference": {"ReliefZ0", "ReliefZ1", "ReliefHeight"},
    "PivotBoreProfile": {"PivotX", "PivotDia"},
    "PivotReference": {"PivotZ", "PivotChamferSize"},
    "SetScrewHole": {"SetScrewX", "SetScrewY"},
    "TapWallReference": {"TapWallMin"},
    "NeckBreakProfile": {"NeckBreak"},
}
SECTION_REFERENCE_SKETCHES = ("ReliefReference", "PivotReference")
# TapWallReference (Front plane) prints in the front view only.
REFERENCE_SKETCHES = (*SECTION_REFERENCE_SKETCHES, "TapWallReference")
TAP_WALL_MIN_PLACES = 3
# Places carry the title block's tolerance (drawing-guidelines.md rule 3).
# Every station and size a fit, wall or stack reads prints .XX (+/-.01): the
# outline, the neck faces (the stirrup's window must pass the neck at both
# parts' loosest limits, pn_pen_frame_spec), the V's mouth edges, the
# relief's walls, roof and step, the bore and tap stations.  The V prints
# each flank's angle to the bottom face (one "2X 45°" for both, whole degrees,
# the title block's +/-1); the flat's height the flanks leave is a reference,
# driven in the sketch, at the mouth stations' and flat's two places, so it
# reads what they close to.  The bore chamfer prints its single limit at three
# places, the drilled bore its #30 size at four; the relief's step corners
# their R.065 at three (.060-.070), the neck's edge breaks their .080 at three
# (.075-.085); the V's apex rounds print nothing (the title block's R.040 MAX).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "OutlineProfile": {"Length": 2, "NeckZ0": 2, "NeckZ1": 2, "Depth": 2},
    "Block": {"Height": 2},
    "VGrooveProfile": {
        "VFlankAngle": 0,
        "VFlatWidth": 2,
        "VFlatY": 2,
        "VMouthZ0": 2,
        "VMouthZ1": 2,
    },
    "ReliefProfile": {"ReliefX0": 2, "ReliefCornerR": CORNER_PLACES},
    "ReliefReference": {"ReliefZ0": 2, "ReliefZ1": 2, "ReliefHeight": 2},
    "PivotBoreProfile": {"PivotX": 2, "PivotDia": 4},
    "PivotReference": {"PivotZ": 2, "PivotChamferSize": PIVOT_CHAMFER_PLACES},
    "SetScrewHole": {"SetScrewX": 2, "SetScrewY": 2},
    "TapWallReference": {"TapWallMin": TAP_WALL_MIN_PLACES},
    "NeckBreakProfile": {"NeckBreak": NECK_EDGE_BREAK_PLACES},
}
# The one driven sketch dimension the print shows, parenthesised as a
# reference (no tolerance): the apex flat's height, which the flanks' angles,
# mouth edges and flat width fix.  It follows the closure apex (.196) and
# prints rounded, (.20): what the printed .19 / .67 mouth stations, .08 flat
# and 45° flanks close to (machinist review c03368c: at three places it
# disagreed with them).
REFERENCE_DIMENSIONS: tuple[tuple[str, str], ...] = (("VGrooveProfile", "VFlatY"),)
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if DRAWING_PRECISION.keys() != DRAWING_DIMENSIONS.keys() or any(
    set(DRAWING_PRECISION[feature]) != names
    for feature, names in DRAWING_DIMENSIONS.items()
):
    raise AssertionError("every marked pen v-block dimension needs authored places")


# The model value of every printed tolerance dimension the checks read, so a
# closure that prints rounded is judged at its printed limits.
_PRINTED_VALUES: dict[str, float] = {
    "Length": BLOCK_LENGTH,
    "NeckZ0": depth_station(0.0),
    "NeckZ1": depth_station(NECK_DEPTH),
    "Depth": BODY_DEPTH,
    "VFlatWidth": V_FLAT_WIDTH,
    "VMouthZ0": depth_station(V_MOUTH_Z0),
    "VMouthZ1": depth_station(V_MOUTH_Z1),
    "ReliefX0": RELIEF_X0,
    "ReliefZ0": depth_station(RELIEF_Z0),
    "ReliefZ1": depth_station(RELIEF_Z1),
    "ReliefHeight": RELIEF_HEIGHT,
    "PivotX": PIVOT_BORE_X,
    "PivotZ": depth_station(DEPTH_MID_Z),
    "Height": BLOCK_HEIGHT,
    "SetScrewY": SET_SCREW_Y,
    "SetScrewX": PIVOT_BORE_X,
}


def _dev(name: str) -> tuple[float, float]:
    """``(lower, upper)`` mm the named dimension may deviate from its model
    value at its printed limits (the title block's row at its places)."""
    return printed_deviations(
        _PRINTED_VALUES[name], DRAWING_PRECISION_BY_NAME[name], unit=UNIT
    )


# Printed worst case (every band at its limit simultaneously).
# All depth stations baseline from the body's front face so tolerances do not
# chain. Rule 17: near wall is ReliefZ0, far wall is Depth - ReliefZ1, V lands
# span neck face to mouth edge.
RELIEF_NEAR_WALL_PRINTED_MIN = depth_station(RELIEF_Z0) + _dev("ReliefZ0")[0]  # 2.794
RELIEF_FAR_WALL_PRINTED_MIN = (BODY_DEPTH + _dev("Depth")[0]) - (
    depth_station(RELIEF_Z1) + _dev("ReliefZ1")[1]
)  # 2.54
V_NEAR_LAND_PRINTED_MIN = (depth_station(V_MOUTH_Z0) + _dev("VMouthZ0")[0]) - (
    depth_station(0.0) + _dev("NeckZ0")[1]
)  # 2.286
V_FAR_LAND_PRINTED_MIN = (depth_station(NECK_DEPTH) + _dev("NeckZ1")[0]) - (
    depth_station(V_MOUTH_Z1) + _dev("VMouthZ1")[1]
)  # 2.286
# At the inch title block every wall and land clears the .080 target; compare
# at the micron.
if (
    round(
        min(
            RELIEF_NEAR_WALL_PRINTED_MIN,
            RELIEF_FAR_WALL_PRINTED_MIN,
            V_NEAR_LAND_PRINTED_MIN,
            V_FAR_LAND_PRINTED_MIN,
        ),
        6,
    )
    < WALL_TARGET_MM
):
    raise AssertionError("a printed wall or land falls under the rule 17 .080 target")
# The widest neck the print allows, for the stirrup's window.
NECK_WIDTH_PRINTED_MAX = NECK_DEPTH + _dev("NeckZ1")[1] - _dev("NeckZ0")[0]  # 18.288
# The pivot bore must leave the brass wholly into the slot: its paper-side
# edge (station and drilled diameter at their limits) stays past the step at
# its far limit, or the drill breaks into the step wall in a crescent.
PIVOT_BORE_STEP_CLEARANCE_PRINTED_MIN = (
    PIVOT_BORE_X
    + _dev("PivotX")[0]
    - (PIVOT_BORE_DIA + PIVOT_BORE_BAND[0]) / 2.0
    - (RELIEF_X0 + _dev("ReliefX0")[1])
)  # 1.365
if PIVOT_BORE_STEP_CLEARANCE_PRINTED_MIN < 0.0:
    raise AssertionError("at its printed limits the pivot bore breaks the step wall")
# The tap enters the body's front face just past the step, so over the
# step's .08 (BODY_SIDE_STEP) its thread stands this wall off the step face.
# At the printed worst case (the tap station short, the step long)
# it is .064, under the rule 17 .080 target and over the .060 floor (RV-01):
# neither can move.  The step can't come toward the paper end (the stirrup
# slides on the neck with 0.016 mm to spare, pn_pen_carriage_geom), and the
# bore can't go toward the free end (it carries the block toward the paper:
# 0.212 mm of the carriage's paper clearance is left at the printed worst
# case, pn_pen_carriage_geom).  The sheet states the
# worst case natively, floored to the micron grid it prints at (rod's recipe).
_TAP_THREAD_R = THREAD_MAJOR_MM[SET_SCREW_TAP_SPEC.size] / 2.0
TAP_STEP_WALL_PRINTED_MIN = (
    (PIVOT_BORE_X + _dev("SetScrewX")[0])
    - (RELIEF_X0 + _dev("ReliefX0")[1])
    - _TAP_THREAD_R
)  # 1.6255
if TAP_STEP_WALL_PRINTED_MIN < WALL_FLOOR_MM:
    raise AssertionError("set-screw tap wall to the step under the rule 17 floor")
TAP_WALL_MIN_MM = round(
    round(TAP_STEP_WALL_PRINTED_MIN / 25.4, TAP_WALL_MIN_PLACES) * 25.4, 9
)
if not math.isclose(TAP_STEP_WALL_PRINTED_MIN, TAP_WALL_MIN_MM, abs_tol=0.001):
    raise AssertionError("the stated tap wall is not the printed worst case")
TAP_WALL_MIN_TOL_TYPE = 5  # swTolType_e.swTolMIN: rule 20 / RV-01 stated shortfall
# The upper deviation reaches the wall's printed maximum (station long, step
# short) so SolidWorks's swTolMIN tolerance metadata spans the printed stack;
# the sheet prints ".064 MIN" and the feature export emits only the scalar
# minimum TAP_WALL_MIN_MM (#3252).
_TAP_STEP_WALL_PRINTED_MAX = (
    (PIVOT_BORE_X + _dev("SetScrewX")[1])
    - (RELIEF_X0 + _dev("ReliefX0")[0])
    - _TAP_THREAD_R
)
TAP_WALL_MIN_BAND = (round(_TAP_STEP_WALL_PRINTED_MAX - TAP_WALL_MIN_MM, 6), 0.0)
# The hidden reference line runs -X toward the step from the thread's major
# diameter on the tap's axis, as long as the stated minimum.
TAP_WALL_START_X = PIVOT_BORE_X - _TAP_THREAD_R
if TAP_WALL_START_X - TAP_WALL_MIN_MM <= RELIEF_X0:
    raise AssertionError("the tap wall reference runs past the step")


def _break_runout(leg: float, stop_x: float, step_x: float) -> tuple[float, float]:
    """``(volume mm^3, x centroid)`` of the brass one neck-edge break's
    run-out takes: the chamfer mill's 90° cone, its point ``leg`` under the
    top on the neck face, fed up at ``stop_x``, past the full break.  At a
    height h over the point the cone is a disc of radius h about the neck
    face's line: its quarter on the neck's side past the stop, and past the
    step (``step_x``) also its half on the body's side.  Simpson's rule
    over h."""
    gap = step_x - stop_x

    def slice_(h: float) -> tuple[float, float]:
        area, moment = math.pi * h * h / 4.0, h**3 / 3.0
        if h > gap:
            root = math.sqrt(h * h - gap * gap)
            area += (h * h * math.acos(gap / h) - gap * root) / 2.0
            moment += root**3 / 3.0
        return area, moment

    n = 2000
    step = leg / n
    volume = moment = 0.0
    for i in range(n + 1):
        weight = 1 if i in (0, n) else (4 if i % 2 else 2)
        area, first = slice_(i * step)
        volume += weight * area
        moment += weight * first
    volume *= step / 3.0
    moment *= step / 3.0
    return volume, stop_x + moment / volume


# Per edge: the full break's triangle on the neck from the paper end to the
# stop, then its run-out.
NECK_BREAK_VOLUME = NECK_EDGE_BREAK**2 / 2.0 * NECK_BREAK_FULL_X
NECK_BREAK_RUNOUT_VOLUME, NECK_BREAK_RUNOUT_X = _break_runout(
    NECK_EDGE_BREAK, NECK_BREAK_FULL_X, RELIEF_X0
)
# The stop stands short of the step at its printed nearest, and the cone's
# circle on the top face then stays inside the body's side faces.
if NECK_BREAK_FULL_X >= RELIEF_X0 + _dev("ReliefX0")[0]:
    raise AssertionError("the neck break's stop reaches the step")
if (
    math.sqrt(NECK_EDGE_BREAK**2 - (RELIEF_X0 - NECK_BREAK_FULL_X) ** 2)
    >= BODY_SIDE_STEP
):
    raise AssertionError("the neck break's run-out breaks the body's side face")
# The run-out's circle on the top face, at the greatest leg, keeps the
# target wall to the pivot bore's chamfer and to a circle round the rod
# shoulder's square, which seats on the top over the bore (each at the
# bore's nearest printed station), and stands short of the set-screw
# thread along X.
_RUNOUT_TO_BORE = math.hypot(
    PIVOT_BORE_X + _dev("PivotX")[0] - NECK_BREAK_FULL_X, DEPTH_MID_Z
)
NECK_BREAK_BORE_CHAMFER_WALL_MIN = (
    _RUNOUT_TO_BORE
    - NECK_EDGE_BREAK_MAX
    - (PIVOT_BORE_DIA + PIVOT_BORE_BAND[0]) / 2.0
    - (PIVOT_BORE_TOP_CHAMFER + PIVOT_CHAMFER_BAND[0])
)
NECK_BREAK_ROD_SHOULDER_GAP_MIN = (
    _RUNOUT_TO_BORE - NECK_EDGE_BREAK_MAX - rod.ROD_SECTION / math.sqrt(2.0)
)
NECK_BREAK_TAP_GAP_MIN = (PIVOT_BORE_X + _dev("SetScrewX")[0] - _TAP_THREAD_R) - (
    NECK_BREAK_FULL_X + NECK_EDGE_BREAK_MAX
)
if min(NECK_BREAK_BORE_CHAMFER_WALL_MIN, NECK_BREAK_ROD_SHOULDER_GAP_MIN) < (
    WALL_TARGET_MM
):
    raise AssertionError("the neck break's run-out crowds the pivot bore or the rod")
if NECK_BREAK_TAP_GAP_MIN <= 0.0:
    raise AssertionError("the neck break's run-out reaches the set-screw thread")
# The top flat the stirrup's top rail rests on, between the two breaks.
NECK_TOP_FLAT_PRINTED_MIN = (
    NECK_DEPTH + _dev("NeckZ1")[0] - _dev("NeckZ0")[1] - (2.0 * NECK_EDGE_BREAK_MAX)
)


class SeatedV(NamedTuple):
    """The grip seated against both flanks of one V (part frame z, y)."""

    axis: tuple[float, float]  # the grip's (and the body's) axis
    flat_clearance: float  # the flat over the grip
    round_clearance: float  # the nearer apex round to the grip
    contact_margin: float  # each contact line inside its flank's straight run
    flat_straight: float  # the flat's straight run between its rounds
    body_half_chord: float  # the body's half-width at the bottom face


def _arc_distance(
    point: tuple[float, float],
    centre: tuple[float, float],
    radius: float,
    span: tuple[float, float],
) -> float:
    """Distance from ``point`` to the arc of ``radius`` about ``centre`` that
    runs between the two bearings in ``span`` (radians, the shorter way)."""
    lo, hi = sorted(span)
    bearing = math.atan2(point[1] - centre[1], point[0] - centre[0])
    ends = [
        math.hypot(
            point[0] - centre[0] - radius * math.cos(angle),
            point[1] - centre[1] - radius * math.sin(angle),
        )
        for angle in (lo, hi)
    ]
    if lo <= bearing <= hi:
        ends.append(math.hypot(point[0] - centre[0], point[1] - centre[1]) - radius)
    return min(ends)


def seated_v(
    mouth_z0: float,
    mouth_z1: float,
    front_deg: float,
    back_deg: float,
    flat_width: float,
    round_r: float,
) -> SeatedV:
    """The grip seated in a V cut to these sizes.  Each flank stands on its
    own mouth edge at its own angle to the bottom face, so the two tilt
    independently and the V may lean."""
    a0, a1 = math.radians(front_deg), math.radians(back_deg)
    s0, c0, s1, c1 = math.sin(a0), math.cos(a0), math.sin(a1), math.cos(a1)
    t0, t1 = s0 / c0, s1 / c1
    apex_z = (t0 * mouth_z0 + t1 * mouth_z1) / (t0 + t1)
    apex_y = t0 * (apex_z - mouth_z0)
    # The axis lies _GRIP_R inside each flank: n . (p - mouth) = _GRIP_R with
    # n the flank's normal into the groove, (s0, -c0) front and (-s1, -c1)
    # back.
    det = -(s0 * c1 + c0 * s1)
    front_rhs, back_rhs = _GRIP_R + s0 * mouth_z0, _GRIP_R - s1 * mouth_z1
    axis = (
        (c0 * back_rhs - c1 * front_rhs) / det,
        (s0 * back_rhs + s1 * front_rhs) / det,
    )
    contacts = (axis[1] + _GRIP_R * c0, axis[1] + _GRIP_R * c1)
    flat_y = apex_y - flat_width / (1.0 / t0 + 1.0 / t1)
    flat_ends = (
        apex_z - (apex_y - flat_y) / t0,
        apex_z + (apex_y - flat_y) / t1,
    )
    # Each round turns through its flank's angle: it meets the flat and the
    # flank r tan(angle / 2) from the corner; its arc runs from the flat's
    # normal (up) to the flank's, both into the brass.
    tangents = (round_r * math.tan(a0 / 2.0), round_r * math.tan(a1 / 2.0))
    rounds = (
        (
            (flat_ends[0] + tangents[0], flat_y - round_r),
            (math.pi / 2.0, math.pi / 2.0 + a0),
        ),
        (
            (flat_ends[1] - tangents[1], flat_y - round_r),
            (math.pi / 2.0 - a1, math.pi / 2.0),
        ),
    )
    flank_straight_tops = (
        flat_y - tangents[0] * s0,
        flat_y - tangents[1] * s1,
    )
    return SeatedV(
        axis=axis,
        flat_clearance=flat_y - (axis[1] + _GRIP_R),
        round_clearance=min(
            _arc_distance(axis, centre, round_r, span) for centre, span in rounds
        )
        - _GRIP_R,
        contact_margin=min(
            min(contacts),
            min(top - y for top, y in zip(flank_straight_tops, contacts)),
        ),
        flat_straight=flat_width - sum(tangents),
        body_half_chord=(
            math.sqrt(_BODY_R**2 - axis[1] ** 2) if axis[1] < 0.0 else _BODY_R
        ),
    )


# Every printed corner of the V at once: each mouth edge at its printed .XX
# limits, each flank at the title block's +/-1 deg on its own, the flat at its
# .XX, the rounds at the title block's inside-corner MAX (a smaller round only
# moves brass away from the grip).
V_PRINTED_CORNERS = [
    seated_v(z0, z1, front, back, width, INSIDE_CORNER_R_MAX)
    for z0 in (V_MOUTH_Z0 + dev for dev in _dev("VMouthZ0"))
    for z1 in (V_MOUTH_Z1 + dev for dev in _dev("VMouthZ1"))
    for front in (
        V_FLANK_ANGLE_DEG - angular_band_deg(unit=UNIT),
        V_FLANK_ANGLE_DEG + angular_band_deg(unit=UNIT),
    )
    for back in (
        V_FLANK_ANGLE_DEG - angular_band_deg(unit=UNIT),
        V_FLANK_ANGLE_DEG + angular_band_deg(unit=UNIT),
    )
    for width in (V_FLAT_WIDTH + dev for dev in _dev("VFlatWidth"))
]
# The body, coaxial with the grip, clears both relief walls at their limits
# (the V leaning toward that wall, its mouth shifted there).
BODY_NEAR_CLEARANCE_PRINTED_MIN = min(
    seat.axis[0] - seat.body_half_chord - (RELIEF_Z0 + _dev("ReliefZ0")[1])
    for seat in V_PRINTED_CORNERS
)
BODY_FAR_CLEARANCE_PRINTED_MIN = min(
    (RELIEF_Z1 + _dev("ReliefZ1")[0]) - (seat.axis[0] + seat.body_half_chord)
    for seat in V_PRINTED_CORNERS
)
if min(BODY_NEAR_CLEARANCE_PRINTED_MIN, BODY_FAR_CLEARANCE_PRINTED_MIN) <= 0.0:
    raise AssertionError("a printed relief wall may touch the marker body")
# The grip seats on both flanks, never on the flat or its rounds: under the
# flat, off the rounds, each contact line up its flank and under the round's
# tangent line, and the narrowest flat still runs straight between its rounds.
V_FLAT_GRIP_CLEARANCE_PRINTED_MIN = min(
    seat.flat_clearance for seat in V_PRINTED_CORNERS
)
V_APEX_FILLET_GRIP_CLEARANCE_PRINTED_MIN = min(
    seat.round_clearance for seat in V_PRINTED_CORNERS
)
V_CONTACT_MARGIN_PRINTED_MIN = min(seat.contact_margin for seat in V_PRINTED_CORNERS)
V_FLAT_STRAIGHT_PRINTED_MIN = min(seat.flat_straight for seat in V_PRINTED_CORNERS)
if V_FLAT_GRIP_CLEARANCE_PRINTED_MIN < 0.25:
    raise AssertionError("at its printed limits the apex flat may touch the grip")
if V_APEX_FILLET_GRIP_CLEARANCE_PRINTED_MIN < 0.25:
    raise AssertionError("at its printed limits an apex round may touch the grip")
if V_CONTACT_MARGIN_PRINTED_MIN <= 0.0:
    raise AssertionError("at its printed limits a grip contact leaves its flank")
if V_FLAT_STRAIGHT_PRINTED_MIN <= 0.0:
    raise AssertionError("at its printed limits the apex rounds meet across the flat")
# Every tight limit names its mate on the dimension it governs.  The
# chamfer reads ".012 MIN" over its angle; why it has a floor rides above it,
# clear of the extension lines below (draw_pn_pen_v_block's SECTION_KEEP).
# The drilled diameter names its drill and its mate (rule 4: a drilled hole
# prints the named drill; owner ruling 2026-11-24, fit audit question 20),
# in two short rows; the set screw's own tap callout says what holds it.
# Its callout stands in the bottom view's corner, between the neck's
# depth dimensions and the title block (draw_pn_pen_v_block's BOTTOM_KEEP).
PEN_ROD_NUMBER = _config.parts("pn-pen-rod")["number"]
PEN_FRAME_NUMBER = _config.parts("pn-pen-frame")["number"]
DIMENSION_CALLOUTS: dict[str, str] = {
    "PivotDia": f"{PIVOT_BORE_DRILL} DRILL THRU\n{PEN_ROD_NUMBER} PIVOT",
    "PivotChamferSize": "X 45°",
    "TapWallMin": "TAP WALL",
    "ReliefCornerR": CORNER_REASON,
    "NeckBreak": "X 45°",
}
# One row: SolidWorks stores a line break in the above compartment but prints
# nothing of it, while the dimension line still runs under the unprinted text
# (farm 20261014T005925878Z: no rod callout, the chamfer's line out to the
# right border; draw_pd_transgear_pin ``_printable_above_callouts``).
DIMENSION_CALLOUTS_ABOVE: dict[str, str] = {
    "PivotChamferSize": f"CLEARS ROD {PEN_ROD_NUMBER} FILLET",
    # The breaks clear the stirrup's R.065 window corners.
    "NeckBreak": f"CLEARS {PEN_FRAME_NUMBER}",
}
if any("\n" in text for text in DIMENSION_CALLOUTS_ABOVE.values()):
    raise AssertionError("an above-callout line break would not print")
# Both flanks are one angle to the bottom face; the printed one stands for
# the pair.
DIMENSION_PREFIXES: dict[tuple[str, str], str] = {
    ("VGrooveProfile", "VFlankAngle"): "2X ",
    # One step corner stands for both.
    ("ReliefProfile", "ReliefCornerR"): corner_prefix(2),
    # One neck edge break stands for both.
    ("NeckBreakProfile", "NeckBreak"): "2X ",
}

# Material and finish ride the title block; nothing else needs saying.
DRAWING_NOTES = ""
# The pictorial runs 3:2: at 1:1 the 2.26 tap mouth and the drilled bore read as
# polygons (machinist review r5; pn_pen_frame_spec's 2:1 fix).  2:1 does not
# fit between section A-A and the title block (draw_pn_pen_v_block).
ISOMETRIC_VIEW_SCALE = (3, 2)
ISOMETRIC_VIEW_NOTE = (
    f"ISOMETRIC VIEW SCALE {ISOMETRIC_VIEW_SCALE[0]}:{ISOMETRIC_VIEW_SCALE[1]}"
)

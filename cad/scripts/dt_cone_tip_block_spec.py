r"""Pure-data dimensional contract shared by the cone-tip-block part and drawing.

The sheet prints decimal inch (#290): every nominal it states is authored as
exact millimetres on its printed grid, with the inch value in a comment.
"""

from __future__ import annotations

import math
from typing import Literal

import _config
import _mcmaster_91794a559 as end_screw_stock
import _printed_tolerance
import cone_tip_cluster
import dt_vn_locating_pin_spec as locating_pin
from _fit_deviations import deviations
from _gtol_planar import PlanarFace
from _hole_spec import THREAD_MAJOR_MM, HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _package_units import drawing_unit
from _surface_finish import SEAT_UM, SurfaceFinishControl
from _title_block_units import LENGTH_UNITS, render_number
from _cone_axis_constants import CONE_AXIS_HEIGHT_MM, PLATFORM_THICKNESS_MM
from cone_stack_end_play import SHAFT_END_PLAY
from cone_stations import PIVOT_STATION, T006_NORTH_FACE

# The sheet unit the registry row declares; every band below is read for it.
UNIT = drawing_unit("parts/dt-cone-tip-block", _config.parts("dt-cone-tip-block"))


# Small black-steel clamp block on the swing platform carrying the axial
# end-play adjuster (derivation in build_dt_cone_tip_block.py).
#
# User ruling 2026-09-29 (eight-views-4.png lower right): straight rectangular
# prism standing on the platform top, fastened by a #4-40 SHCS from underneath
# into a blind foot tap. Cross-part stacks check against the exported bands in
# build_dt_drive_train_assembly.
# Width .68 (#2697; U24b 2026-09-23; r3 Main option (a) 2026-09-25): lower
# limit keeps 5/8 pinch screw (McMaster 91794A112) recessed from -X by
# PINCH_SCREW_RECESS_MM, and half-width (.34) and foot tap (.30) sit on .01.
BLOCK_X = 17.272  # .68 plan width across the shaft
# Plan depth along shaft (cone_tip_cluster.BLOCK_DEPTH_MM; owner ruling
# 2026-11-20 #2726): .44 at .XX (+/-.01; rules 3 and 19, PR 2 machinist review).
# Keeps 1.52D full thread (1/4-28 end screw) past both countersinks at shallow
# limit (> 1.5D floor), and places FootTapZ and PinchDepthCenter at .22 on .01.
BLOCK_Z = cone_tip_cluster.BLOCK_DEPTH_MM  # .440

# Block station along cone axis (owner decision C1 keyed, 2026-11-09, PR #1992;
# user ruling 2026-09-29; owner ruling 2026-11-20 #2726): .654 from pivot
# centers the 3/4 end screw (91794A559) embed stack in its 1.5D engagement
# window (~1.26 mm margin on both shallow 1.5D and deep head-clearance ends).
# South face stands TIP_BLOCK_GAP_MM (.34647) north of layout T006 north face.
TIP_BLOCK_PIVOT_OFFSET = 16.6116  # .654
TIP_BLOCK_STATION = PIVOT_STATION - TIP_BLOCK_PIVOT_OFFSET
TIP_BLOCK_NORTH_FACE = TIP_BLOCK_STATION + BLOCK_Z / 2.0
TIP_BLOCK_SOUTH_FACE = TIP_BLOCK_STATION - BLOCK_Z / 2.0
TIP_BLOCK_NORTH_FACE_PIVOT_OFFSET = PIVOT_STATION - TIP_BLOCK_NORTH_FACE  # .434
TIP_BLOCK_GAP_MM = TIP_BLOCK_SOUTH_FACE - T006_NORTH_FACE  # .34647

# Adjuster and cone journal share one height above the platform top.
ADJUSTER_AXIS_HEIGHT = CONE_AXIS_HEIGHT_MM
# U24b (2026-09-23): pinch screw ~8.9 mm above adjuster axis, top ~14.5 mm
# above, keeping slit-mouth web and top ligament above wall target after edge
# breaks. Located directly from the foot as PinchHeight (.XX; r3 codex review
# of 72ab, 2026-09-25).
BLOCK_HEIGHT = 52.578  # 2.07
TOP_ABOVE_AXIS = BLOCK_HEIGHT - ADJUSTER_AXIS_HEIGHT
PINCH_HEIGHT = 46.99  # 1.85
PINCH_RISE = PINCH_HEIGHT - ADJUSTER_AXIS_HEIGHT
# Stack-checked precision grades (verified against DRAWING_PRECISION below;
# general title-block tolerances per machinist review of d84a42ca7).
# Width carries a unilateral +.000/-.020 band (machinist review of 83e3370f9,
# rules 3, 4, 19): PassageCenter and FootTapX reference -X, so width variation
# lands on +X, keeping the block inside the platform's west edge at nominal
# while webs and pinch-screw recess hold at the lower limit.
BLOCK_WIDTH_BAND = (0.0, -0.508)  # +.000/-.020
BLOCK_WIDTH_PLACES = 2
BLOCK_DEPTH_PLACES = 2
BLOCK_HEIGHT_PLACES = 2
# .XX: read by build_dt_drive_train_assembly vertical take-up.
AXIS_HEIGHT_PLACES = 2
PINCH_HEIGHT_PLACES = 2
# .XX (#2697): post swivel on letter M holes absorbs lateral error with margin.
PASSAGE_CENTER_PLACES = 2
# Pinch hole .22 from north face at .XX (PR 2 machinist review, rule 3; #2726).
# PINCH_Z is offset from mid-depth (model +Z north).
PINCH_DEPTH_CENTER = 5.588  # .22
PINCH_DEPTH_PLACES = 2
PINCH_Z = BLOCK_Z / 2.0 - PINCH_DEPTH_CENTER
SLIT_W_PLACES = 2
# Slit depth is omitted from the drawing (printed as SLOT INTO BORE on SlitW)
# because the modeled floor sits 0.65 mm below the axis, wholly inside the
# 1/4-28 tap drill.
SLIT_FLOOR = ADJUSTER_AXIS_HEIGHT - 0.65
# Tool-audit ruling Q10 (owner 2026-11-23 / 2026-11-24, 1 in bore .064 saw):
# .06 at .XX (.050-.070) so the owned 2-3/4 x .064 saw cuts it in one pass.
# Leaves .31 jaws at .68 width, >= .050 slit gap, and 2.14D pinch-screw
# engagement in the far jaw (checks below verify slit-mouth web, drill point
# clearance at far jaw, and 1.5D thread engagement).
SLIT_W = 1.524  # .06
SLIT_DEPTH = BLOCK_HEIGHT - SLIT_FLOOR
# End screw (owner decision C1 keyed, 2026-11-09, PR #1992; owner ruling
# 2026-11-20 #2726): McMaster 91794A559 (1/4-28 x 3/4 slotted fillister, 18-8,
# drilled pivot hole MHA-DT-39) threads through from north face to set shaft
# end play (cone_stack_end_play.SHAFT_END_PLAY), locked by pinch slit. Tapped
# through with 90-deg countersinks at both mouths (rule 18 E11/W1, Main
# 2026-09-24).
ADJUSTER_THREAD = cone_tip_cluster.ADJUSTER_THREAD
if end_screw_stock.THREAD != ADJUSTER_THREAD or (
    end_screw_stock.SKU != cone_tip_cluster.END_SCREW_SKU
):
    raise AssertionError("the end screw stock is not the tip cluster's 1/4-28 screw")
ADJUSTER_BORE_SPEC = HoleSpec("tapped", ADJUSTER_THREAD)
ADJUSTER_BORE_DIA = blind_cut_dia_mm(ADJUSTER_BORE_SPEC)
_ADJ_MAJOR_MM = THREAD_MAJOR_MM[ADJUSTER_THREAD]
_ADJ_TPI = int(ADJUSTER_THREAD.rsplit("-", 1)[1])
ADJUSTER_PITCH_MM = 25.4 / _ADJ_TPI
# ASME B1.1 unified-inch thread data, derived from the size and pitch (in
# inches): the 2B minimum minor is the basic minor D - 1.082532 P and the 2B
# minimum pitch diameter the basic D - 0.649519 P; the 2B pitch-diameter
# tolerance is 1.30 x the 2A one, 0.0015 D^(1/3) + 0.0015 (9P)^(1/2)
# + 0.015 P^(2/3) (length of engagement 9P).  The formula reads .0001 over
# the 1/4-28 table (.0043), the conservative side for every wall and float.
_D_IN, _P_IN = _ADJ_MAJOR_MM / 25.4, 1.0 / _ADJ_TPI
ADJUSTER_MINOR_MIN_DIA = (_D_IN - 1.082532 * _P_IN) * 25.4
if ADJUSTER_BORE_DIA < ADJUSTER_MINOR_MIN_DIA:
    raise AssertionError("the adjuster tap drill cuts under the 2B minimum minor")
_ADJ_PD_2B_TOL_IN = 1.30 * (
    0.0015 * _D_IN ** (1.0 / 3.0) + 0.0015 * math.sqrt(9.0 * _P_IN) + 0.015 * _P_IN ** (2.0 / 3.0)
)
ADJUSTER_PITCH_DIA_LIMITS_MM = (
    (_D_IN - 0.649519 * _P_IN) * 25.4,
    (_D_IN - 0.649519 * _P_IN + _ADJ_PD_2B_TOL_IN) * 25.4,
)
# 90-deg countersink on each mouth (.007 in over major) for a clean first
# thread (Main 2026-09-24). Callout prints .XXX; engagement books max depth.
ADJUSTER_CSK_DIA = _ADJ_MAJOR_MM + 0.007 * 25.4  # .257
ADJUSTER_CSK = (ADJUSTER_CSK_DIA - ADJUSTER_BORE_DIA) / 2.0
if ADJUSTER_CSK_DIA < _ADJ_MAJOR_MM:
    raise AssertionError("adjuster countersink ends inside the thread major")
PINCH_THREAD = "#4-40"  # cross-bore tapped hole that squeezes the top slit
PINCH_BORE_SPEC = HoleSpec("tapped", PINCH_THREAD)
PINCH_BORE_DIA = blind_cut_dia_mm(PINCH_BORE_SPEC)
PINCH_CLEARANCE_SPEC = HoleSpec(
    "clearance",
    "#4",
    fit="normal",
    end="blind",
    depth_mm=(BLOCK_X - SLIT_W) / 2.0,
)
PINCH_CLEARANCE_DIA = blind_cut_dia_mm(PINCH_CLEARANCE_SPEC)

# Check every web at print-worst limits against the .080 in wall target.
_DRILLED_HOLE_PLUS_MM = _printed_tolerance.drilled_oversize_mm(unit=UNIT)


def _printed_limits(nominal: float, places: int) -> tuple[float, float]:
    """(min, max) the print allows a general-tolerance dimension."""
    lower, upper = _printed_tolerance.printed_deviations(nominal, places, unit=UNIT)
    return nominal + lower, nominal + upper


# Width (min, max) from its explicit unilateral band.
_width_lower, _width_upper = deviations(BLOCK_WIDTH_BAND)
BLOCK_WIDTH_LIMITS = (BLOCK_X + _width_lower, BLOCK_X + _width_upper)


def printed_band_mm(places: int) -> float:
    """Half-width of the title block's general band at ``places`` decimals."""
    return _printed_tolerance.printed_band_mm(places, unit=UNIT)


AXIS_HEIGHT_TOL_MM = printed_band_mm(AXIS_HEIGHT_PLACES)


# r3 (Main, 2026-09-25): PassageCenter prints from the -X face, which the
# plate frame puts on the east.  The +X (west) face carries only the pinch
# screw's head, so the width's band lands on that side, where the swing
# platform's trimmed west edge bounds it (BLOCK_WIDTH_BAND;
# build_dt_drive_train_assembly asserts the print-worst containment).
XDatumFace = Literal["-X", "+X"]
PASSAGE_CENTER_DATUM: XDatumFace = "-X"


def worst_half_widths_mm(datum: XDatumFace) -> dict[XDatumFace, float]:
    """Farthest each side face can stand from the adjuster axis at the
    printed limits, with PassageCenter measured from ``datum``: that side is
    PassageCenter's upper limit, the other the width's upper limit less
    PassageCenter's lower."""
    if datum not in ("-X", "+X"):
        raise ValueError(f"unknown PassageCenter datum face {datum!r}")
    passage = _printed_limits(BLOCK_X / 2.0, PASSAGE_CENTER_PLACES)
    width = BLOCK_WIDTH_LIMITS
    far = width[1] - passage[0]
    if datum == "-X":
        return {"-X": passage[1], "+X": far}
    return {"+X": passage[1], "-X": far}


WORST_HALF_WIDTH_MM = worst_half_widths_mm(PASSAGE_CENTER_DATUM)

# Title block: REMOVE BURRS AND BREAK SHARP EDGES.  Where a web ends in two
# exposed edges (the slit mouth, the pinch-hole mouth under the top face) both
# breaks come off the same web.
EDGE_BREAK_MAX_MM = max(
    _printed_tolerance.edge_break_radius_mm(unit=UNIT),
    _printed_tolerance.edge_break_chamfer_mm(unit=UNIT),
)
MIN_WEB_MM = WALL_TARGET_MM
# ASME B1.1 UNF-2B has no specified maximum major diameter; its section
# 5.8.2(a) reference envelope (basic major + 0.14433757P + the 2B
# pitch-diameter tolerance) stands in for the finished thread root.
ADJUSTER_ROOT_REF_DIA = (
    _ADJ_MAJOR_MM + 0.14433757 * ADJUSTER_PITCH_MM + _ADJ_PD_2B_TOL_IN * 25.4
)
_root_r = ADJUSTER_ROOT_REF_DIA / 2.0
_worst_clearance_radius = (PINCH_CLEARANCE_DIA + _DRILLED_HOLE_PLUS_MM) / 2.0
_min_slit_half = _printed_limits(SLIT_W, SLIT_W_PLACES)[0] / 2.0
_adjuster_major_radius = _ADJ_MAJOR_MM / 2.0
_pinch_major_radius = THREAD_MAJOR_MM[PINCH_THREAD] / 2.0
_axis_limits = (
    ADJUSTER_AXIS_HEIGHT - AXIS_HEIGHT_TOL_MM,
    ADJUSTER_AXIS_HEIGHT + AXIS_HEIGHT_TOL_MM,
)
_pinch_limits = _printed_limits(PINCH_HEIGHT, PINCH_HEIGHT_PLACES)
_height_limits = _printed_limits(BLOCK_HEIGHT, BLOCK_HEIGHT_PLACES)
# Both stations are located from the foot, so the pinch centre can sit as low
# as its own lower limit over an axis at its upper one.
_worst_rise = _pinch_limits[0] - _axis_limits[1]
# On the slit wall the pinch clearance hole and the adjuster thread root come
# closest where the wall is narrowest (the minimum slot width).
WORST_SLIT_MOUTH_WEB_MM = (
    _worst_rise
    - _worst_clearance_radius
    - (_root_r**2 - _min_slit_half**2) ** 0.5
    - 2.0 * EDGE_BREAK_MAX_MM
)
WORST_SCREW_ENVELOPE_GAP_MM = (
    _worst_rise - _pinch_major_radius - _adjuster_major_radius
)
# PinchHeight prints .XX for this ligament.
WORST_TOP_LIGAMENT_MM = (
    _height_limits[0]
    - _pinch_limits[1]
    - _worst_clearance_radius
    - 2.0 * EDGE_BREAK_MAX_MM
)
_width_limits = BLOCK_WIDTH_LIMITS
_depth_limits = _printed_limits(BLOCK_Z, BLOCK_DEPTH_PLACES)
WORST_ADJUSTER_SIDE_LIGAMENT_MM = (
    _width_limits[0]
    - _printed_limits(BLOCK_X / 2.0, PASSAGE_CENTER_PLACES)[1]
    - _root_r
)
# The thinner (south) side of the pinch hole: it stands south of half depth.
WORST_PINCH_DEPTH_LIGAMENT_MM = (
    _depth_limits[0]
    - _printed_limits(PINCH_DEPTH_CENTER, PINCH_DEPTH_PLACES)[1]
    - _worst_clearance_radius
)
if PINCH_Z > 0.0:
    raise AssertionError("the pinch hole's thinner side is no longer its south side")
for _name, _web in (
    ("slit-mouth web", WORST_SLIT_MOUTH_WEB_MM),
    ("top ligament", WORST_TOP_LIGAMENT_MM),
    ("adjuster side wall", WORST_ADJUSTER_SIDE_LIGAMENT_MM),
    ("pinch-depth ligament", WORST_PINCH_DEPTH_LIGAMENT_MM),
):
    if round(_web, 6) < MIN_WEB_MM:
        raise AssertionError(
            f"{_name} is {_web:.3f} at the printed limits (< the .080 in wall target)"
        )
if WORST_SCREW_ENVELOPE_GAP_MM <= 0.0:
    raise AssertionError("pinch screw can collide with the installed adjuster")
# The slit must open into the adjuster thread so its jaws grip the screw. The
# drawing states SLOT INTO BORE because the modeled floor stands wholly inside
# the tap drill, leaving no measurable floor face. WORST_SLIT_BREAKTHROUGH_MM
# is the margin below the tap-drill crown.
SLIT_BREAKTHROUGH_MARGIN_MM = 0.25
WORST_SLIT_BREAKTHROUGH_MM = ADJUSTER_AXIS_HEIGHT + ADJUSTER_BORE_DIA / 2.0 - SLIT_FLOOR
if WORST_SLIT_BREAKTHROUGH_MM < SLIT_BREAKTHROUGH_MARGIN_MM - 1e-9:
    raise AssertionError(
        f"slit floor stops {WORST_SLIT_BREAKTHROUGH_MM:.3f} short of breaking "
        f"into the adjuster thread (< {SLIT_BREAKTHROUGH_MARGIN_MM})"
    )
if (
    math.hypot(SLIT_FLOOR - ADJUSTER_AXIS_HEIGHT, SLIT_W / 2.0)
    >= ADJUSTER_BORE_DIA / 2.0
):
    raise AssertionError(
        "the slit floor leaves a face outside the adjuster tap drill; "
        "SLOT INTO BORE no longer describes it"
    )
# Near-jaw pinch clearance prints DRILL TO SLOT (r3 codex review of 72ab: a
# fixed blind depth could stop short of a thick near jaw and thread-lock the
# screw). Modeled blind to the nominal near slit wall.
#
# Check that drilling full diameter PINCH_BREAKTHROUGH_MARGIN_MM past the worst
# near wall keeps the 118-deg drill point inside the far jaw's tap drill.
PINCH_BREAKTHROUGH_MARGIN_MM = 0.25
DRILL_POINT_ANGLE_DEG = 118.0
WORST_PINCH_NEAR_WALL_MM = (
    max(worst_half_widths_mm(datum)["+X"] for datum in ("-X", "+X"))
    - _min_slit_half
)
PINCH_TO_SLOT_DEPTH_MM = WORST_PINCH_NEAR_WALL_MM + PINCH_BREAKTHROUGH_MARGIN_MM
_clearance_max_dia = 2.0 * _worst_clearance_radius
PINCH_DRILL_POINT_MM = _worst_clearance_radius / math.tan(
    math.radians(DRILL_POINT_ANGLE_DEG / 2.0)
)
_point_past_far_wall = (
    PINCH_BREAKTHROUGH_MARGIN_MM + PINCH_DRILL_POINT_MM - 2.0 * _min_slit_half
)
WORST_PINCH_POINT_DIA_AT_FAR_JAW_MM = max(
    0.0, _clearance_max_dia * _point_past_far_wall / PINCH_DRILL_POINT_MM
)
if WORST_PINCH_POINT_DIA_AT_FAR_JAW_MM > PINCH_BORE_DIA:
    raise AssertionError(
        "drilling the pinch clearance to the slot scars the far jaw outside its "
        f"tap drill (point Ø{WORST_PINCH_POINT_DIA_AT_FAR_JAW_MM:.3f} at its face)"
    )
_nominal_point = (PINCH_CLEARANCE_DIA / 2.0) / math.tan(
    math.radians(DRILL_POINT_ANGLE_DEG / 2.0)
)
if (
    PINCH_CLEARANCE_SPEC.end != "blind"
    or abs(PINCH_CLEARANCE_SPEC.depth_mm - (BLOCK_X - SLIT_W) / 2.0) > 1e-9
    or _nominal_point >= SLIT_W
):
    raise AssertionError("the modelled pinch clearance is not the drilled-to-slot solid")
# The far jaw is tapped through (a through Hole Wizard thread, TO SLOT on the
# print), and the Ø3.26 opposite passes the tap, so the tap's lead runs on into
# the slit and every far-jaw thread is full.
if (
    PINCH_BORE_SPEC.end != "through_all"
    or PINCH_CLEARANCE_DIA <= THREAD_MAJOR_MM[PINCH_THREAD]
):
    raise AssertionError("the far jaw is not tapped full-thread through to the slit")
# Rule 18 E1 (user ruling, Main option (a), 2026-09-25): #4-40 x 5/8 18-8
# fillister screw (McMaster 91794A112, 15.875 under head) seats on +X and
# engages only the far jaw (past the slit's far wall; 72ab erroneously credited
# slit width). Must keep >= 1.5D thread engagement at worst case and recess at
# least PINCH_SCREW_RECESS_MM inside -X at minimum width.
PINCH_SCREW_SKU = "91794A112"
PINCH_SCREW_LENGTH = 15.875
PINCH_SCREW_RECESS_MM = 0.25
WORST_PINCH_FAR_WALL_MM = (
    WORST_HALF_WIDTH_MM["+X"] + _printed_limits(SLIT_W, SLIT_W_PLACES)[1] / 2.0
)
WORST_PINCH_ENGAGEMENT_MM = PINCH_SCREW_LENGTH - WORST_PINCH_FAR_WALL_MM
if WORST_PINCH_ENGAGEMENT_MM < 1.5 * THREAD_MAJOR_MM[PINCH_THREAD]:
    raise AssertionError(
        f"pinch screw far-jaw engagement {WORST_PINCH_ENGAGEMENT_MM:.3f} < 1.5D "
        "at the printed worst case"
    )
WORST_PINCH_TIP_RECESS_MM = _width_limits[0] - PINCH_SCREW_LENGTH
if WORST_PINCH_TIP_RECESS_MM < PINCH_SCREW_RECESS_MM - 1e-9:
    raise AssertionError(
        f"pinch screw tip can stand {WORST_PINCH_TIP_RECESS_MM:.3f} inside the -X "
        f"face at the printed width minimum (< {PINCH_SCREW_RECESS_MM})"
    )
# End screw (owner decision C1 keyed, 2026-11-09, PR #1992).
# MHA-DT-00 runs the screw in until shaft shuttling stops, then backs off for
# SHAFT_END_PLAY; the model sits at mid-play against T006's bushing.
END_SCREW_SKU = cone_tip_cluster.END_SCREW_SKU
END_SCREW_LENGTH = end_screw_stock.SHANK_LEN  # 3/4 under the head
# ASME B18.6.3 (cited, the build_pd_platen_clip precedent): length +0/-0.03 in
# through 1 in; a point chamfer of at most 2P; on lengths of three diameters
# and shorter, full form thread to within 1P of the head's bearing surface
# (2P only past 3 D; B18.6.3 as tabled in Machinery's Handbook, 26th ed.,
# Machine Screws).
END_SCREW_LENGTH_MIN = END_SCREW_LENGTH - 0.03 * 25.4
END_SCREW_POINT_MAX_MM = 2.0 * ADJUSTER_PITCH_MM
END_SCREW_HEAD_RUNOUT_MM = ADJUSTER_PITCH_MM
if END_SCREW_LENGTH > 3.0 * _ADJ_MAJOR_MM:
    raise AssertionError("the end screw is past 3 D: B18.6.3's head runout is longer")
END_SCREW_MODEL_END_PLAY_MM = (SHAFT_END_PLAY[0] + SHAFT_END_PLAY[1]) / 2.0  # 0.15
END_SCREW_END_STATION = (
    T006_NORTH_FACE
    + cone_tip_cluster.TIP_SET_SHIFT_MM
    + cone_tip_cluster.BUSHING_LENGTH_MM
    + END_SCREW_MODEL_END_PLAY_MM
)
# The screw's end face measured in from the block's north face (the screw's
# end stands END_SCREW_EMBED - BLOCK_Z proud of the south face toward the
# cone, its head END_SCREW_LENGTH - END_SCREW_EMBED off the north face).
END_SCREW_EMBED = TIP_BLOCK_NORTH_FACE - END_SCREW_END_STATION
# drawing-guidelines.md rule 18: 1.5 D of full thread past both mouth
# countersinks (the deepest the callout's .XXX diameter allows).  The block's
# full thread is its depth less both; the screw's runs from 1P under its
# head to 2P short of its end.  The depth prints .XX (rule 19: no band is
# tightened to rescue a thread), so at its shallowest the block holds
# END_SCREW_ENGAGEMENT_MIN_MM, 1.52 D: the engagement floor is that or 1.5 D,
# whichever is less.  The tip's engagement at the printed limits is
# build_dt_drive_train_assembly's END_SCREW_ENGAGEMENT_WORST_D (1.5 D or
# more over the whole stack, #2726), stated there.
# In embed (from the north face, south positive) the window is: shallow, the
# screw's full thread ends the floor past the north countersink; deep, the
# shortest screw's head runout leaves the floor above the south countersink
# of the shallowest block, and its head stands END_SCREW_HEAD_AIR_MM off the
# north face.  The screw's full thread (L - 3P) is longer than 1.5 D, so
# inside the window the engagement is never under the floor.
END_SCREW_MIN_ENGAGEMENT_D = 1.5
END_SCREW_HEAD_AIR_MM = 0.25
_csk_dia_max = _printed_limits(ADJUSTER_CSK_DIA, 3)[1]
ADJUSTER_CSK_MAX = (_csk_dia_max - ADJUSTER_BORE_DIA) / 2.0
END_SCREW_ENGAGEMENT_MIN_MM = _depth_limits[0] - 2.0 * ADJUSTER_CSK_MAX
_ENGAGEMENT_FLOOR_MM = min(
    END_SCREW_MIN_ENGAGEMENT_D * _ADJ_MAJOR_MM, END_SCREW_ENGAGEMENT_MIN_MM
)
if END_SCREW_LENGTH_MIN - END_SCREW_POINT_MAX_MM - END_SCREW_HEAD_RUNOUT_MM < (
    END_SCREW_MIN_ENGAGEMENT_D * _ADJ_MAJOR_MM
):
    raise AssertionError("the end screw's own full thread is under 1.5 D")
# The deepest the shortest screw can reach before its head comes within
# END_SCREW_HEAD_AIR_MM of the north face.
END_SCREW_REACH_MAX_EMBED_MM = END_SCREW_LENGTH_MIN - END_SCREW_HEAD_AIR_MM


def end_screw_full_thread_mm(embed_mm: float) -> float:
    """Least full thread the end screw shares with the block at ``embed_mm``
    (its end face that far in from the north face): the screw's full thread
    from its 2P point back, or the shortest screw's from 1P under its head,
    whichever ends first, against the shallowest block's thread between its
    deepest countersinks."""
    return min(
        embed_mm - ADJUSTER_CSK_MAX - END_SCREW_POINT_MAX_MM,
        END_SCREW_LENGTH_MIN
        - END_SCREW_HEAD_RUNOUT_MM
        + _depth_limits[0]
        - ADJUSTER_CSK_MAX
        - embed_mm,
        END_SCREW_ENGAGEMENT_MIN_MM,
    )


END_SCREW_EMBED_WINDOW = (
    ADJUSTER_CSK_MAX + _ENGAGEMENT_FLOOR_MM + END_SCREW_POINT_MAX_MM,
    min(
        END_SCREW_LENGTH_MIN
        - END_SCREW_HEAD_RUNOUT_MM
        + _depth_limits[0]
        - ADJUSTER_CSK_MAX
        - _ENGAGEMENT_FLOOR_MM,
        END_SCREW_REACH_MAX_EMBED_MM,
    ),
)
for _edge in END_SCREW_EMBED_WINDOW:
    if end_screw_full_thread_mm(_edge) < _ENGAGEMENT_FLOOR_MM - 1e-9:
        raise AssertionError("the end screw's window edge leaves under its floor")
# At the block's printed limits the screw must reach the bushing over the
# whole set end play: the model's end play less the least lies at the deep
# end, the most at the shallow end.
END_SCREW_EMBED_RANGE_MM = (
    END_SCREW_EMBED - (SHAFT_END_PLAY[1] - END_SCREW_MODEL_END_PLAY_MM),
    END_SCREW_EMBED + (END_SCREW_MODEL_END_PLAY_MM - SHAFT_END_PLAY[0]),
)
if not (
    END_SCREW_EMBED_WINDOW[0] <= END_SCREW_EMBED_RANGE_MM[0]
    and END_SCREW_EMBED_RANGE_MM[1] <= END_SCREW_EMBED_WINDOW[1]
):
    raise AssertionError(
        f"end screw embed {END_SCREW_EMBED_RANGE_MM[0]:.3f}..{END_SCREW_EMBED_RANGE_MM[1]:.3f} "
        f"over the set end play leaves its engagement window {END_SCREW_EMBED_WINDOW[0]:.3f}.."
        f"{END_SCREW_EMBED_WINDOW[1]:.3f}"
    )
# The nominal screw end proud of the south face, and head off the north face.
END_SCREW_END_PROUD_MM = END_SCREW_EMBED - BLOCK_Z
END_SCREW_HEAD_GAP_MM = END_SCREW_LENGTH - END_SCREW_EMBED
if END_SCREW_END_PROUD_MM <= 0.0 or END_SCREW_HEAD_GAP_MM <= END_SCREW_HEAD_AIR_MM:
    raise AssertionError("the end screw does not stand proud at both faces")
# The end screw's radial float in the 1/4-28 thread: the 2B internal pitch
# diameter (ADJUSTER_PITCH_DIA_LIMITS_MM) over the 2A external one (B1.1:
# maximum = basic less the 0.300 x Td2 allowance; the stock row's minimum).
_td2_2a_in = _ADJ_PD_2B_TOL_IN / 1.30
_external_pd_max = ADJUSTER_PITCH_DIA_LIMITS_MM[0] - 0.300 * _td2_2a_in * 25.4
END_SCREW_THREAD_FLOAT_MM = (
    (ADJUSTER_PITCH_DIA_LIMITS_MM[0] - _external_pd_max) / 2.0,
    (ADJUSTER_PITCH_DIA_LIMITS_MM[1] - end_screw_stock.EXTERNAL_PITCH_DIA_MIN_MM) / 2.0,
)
if END_SCREW_THREAD_FLOAT_MM[0] <= 0.0:
    raise AssertionError("the 1/4-28 2A/2B fit leaves the end screw no float")
# Vertical take-up (owner decision 2026-11-09, rule 19 matched fit): AxisHeight
# is made to the measured MHA-DT-05 journal height above MHA-DT-20 within
# +/-.003 (avoiding +/-.020 from two .XX heights). build_dt_drive_train_assembly
# checks this against shaft tilt, thread float, and pivot clearance. Assumption:
# the pinch locks the screw where the seated pivot holds it (MHA-DT-00 steps
# 4J/4S confirm free rotation after locking).
AXIS_HEIGHT_MATCH_RESIDUAL_MM = 0.0762  # +/-.003
AXIS_HEIGHT_MATCH_MATE = "MHA-DT-05"

# Hold-down screw (user ruling 2026-09-29): McMaster 91251A108 (#4-40 x 3/8
# SHCS, MHA-DT-VN-60) rises through MHA-DT-20's underside counterbore into a
# blind foot tap. Sized #4 because a #6 counterbore leaves only a 1.59 mm ledge
# in the 1/4 plate.
HOLDDOWN_THREAD = "#4-40"
HOLDDOWN_SCREW_LENGTH = 0.375 * 25.4
# ASME B18.3 socket head cap screw length tolerance, nominal lengths to 1 in:
# +0 / -0.03 in.
HOLDDOWN_SCREW_LENGTH_MIN = HOLDDOWN_SCREW_LENGTH - 0.03 * 25.4
_HOLDDOWN_MAJOR_MM = THREAD_MAJOR_MM[HOLDDOWN_THREAD]
_HOLDDOWN_PITCH_MM = 25.4 / 40.0
# The ledge the head bears on, counterbore floor to platform top, at the
# plate's stock band and its wizard counterbore depth's .XX grade
# (dt_cone_swing_platform_spec.HOLDDOWN_LEDGE_RANGE, asserted equal in
# build_dt_drive_train_assembly; a copy so this part does not re-key on the
# platform's print).  .097-.127 since the cbore band audit (2026-11-25,
# rule 3, was .102-.122 at .XXX): engagement .218 (1.5D .168), reach .278.
HOLDDOWN_LEDGE_RANGE_MM = (2.4638, 3.2258)
# The block's foot sits on the platform top, so the screw reaches past the
# ledge straight into the tap.
WORST_HOLDDOWN_ENGAGEMENT_MM = HOLDDOWN_SCREW_LENGTH_MIN - HOLDDOWN_LEDGE_RANGE_MM[1]
WORST_HOLDDOWN_REACH_MM = HOLDDOWN_SCREW_LENGTH - HOLDDOWN_LEDGE_RANGE_MM[0]
if WORST_HOLDDOWN_ENGAGEMENT_MM < 1.5 * _HOLDDOWN_MAJOR_MM:
    raise AssertionError(
        f"hold-down engagement {WORST_HOLDDOWN_ENGAGEMENT_MM:.3f} < 1.5D at the "
        "thickest ledge and shortest screw"
    )
# Full-thread depth keeps the longest reach FOOT_TAP_MARGIN_MM clear of
# the tap's incomplete lead; the tap drill runs 1.5P past the deepest
# full thread so a plug tap's lead never eats it.  Both print on the
# tap's Hole Wizard callout at .XX: the reach and lead checks pass at
# the two-place band (machinist review: nothing reads the depths finer).
FOOT_TAP_MARGIN_MM = 0.25
FOOT_THREAD_DEPTH = 8.636  # .34
FOOT_DEPTH = 11.176  # .44
FOOT_DEPTH_PLACES = 2
_FOOT_DEPTH_BAND_MM = printed_band_mm(FOOT_DEPTH_PLACES)
if WORST_HOLDDOWN_REACH_MM > FOOT_THREAD_DEPTH - _FOOT_DEPTH_BAND_MM - FOOT_TAP_MARGIN_MM:
    raise AssertionError("hold-down screw can reach the foot tap's incomplete threads")
if (FOOT_DEPTH - _FOOT_DEPTH_BAND_MM) - (FOOT_THREAD_DEPTH + _FOOT_DEPTH_BAND_MM) < (
    1.5 * _HOLDDOWN_PITCH_MM
):
    raise AssertionError("foot tap drill leaves no lead room past the full thread")
FOOT_BORE_SPEC = HoleSpec(
    "tapped",
    HOLDDOWN_THREAD,
    end="blind",
    depth_mm=FOOT_DEPTH,
    overrides_mm={"ThreadDepth": FOOT_THREAD_DEPTH},
)
FOOT_BORE_DIA = blind_cut_dia_mm(FOOT_BORE_SPEC)
# Foot tap stations: across block from -X (.XX, #2697) and along axis from
# north face (.XX, #2726). Offset FOOT_TAP_OFFSET_X matches
# dt_cone_swing_platform_spec.HOLDDOWN_LOCAL_X so the block centers on the cone
# line; offset toward -X because width tolerance lands on +X.
FOOT_TAP_OFFSET_X = -1.016  # -.04
FOOT_TAP_X = BLOCK_X / 2.0 + FOOT_TAP_OFFSET_X
FOOT_TAP_Z = BLOCK_Z / 2.0
FOOT_TAP_X_PLACES = 2
FOOT_TAP_Z_PLACES = 2
FOOT_TAP_X_TOL_MM = printed_band_mm(FOOT_TAP_X_PLACES)
FOOT_TAP_Z_TOL_MM = printed_band_mm(FOOT_TAP_Z_PLACES)
_tap_r = _HOLDDOWN_MAJOR_MM / 2.0
_tap_drill_top_max = (
    FOOT_DEPTH
    + _FOOT_DEPTH_BAND_MM
    + (FOOT_BORE_DIA / 2.0) / math.tan(math.radians(DRILL_POINT_ANGLE_DEG / 2.0))
)
WORST_FOOT_TAP_WEBS_MM = {
    "-X side": FOOT_TAP_X - FOOT_TAP_X_TOL_MM - _tap_r,
    "+X side": _width_limits[0] - (FOOT_TAP_X + FOOT_TAP_X_TOL_MM) - _tap_r,
    "north face": FOOT_TAP_Z - FOOT_TAP_Z_TOL_MM - _tap_r,
    "south face": _depth_limits[0] - (FOOT_TAP_Z + FOOT_TAP_Z_TOL_MM) - _tap_r,
    "adjuster thread": (
        _axis_limits[0] - ADJUSTER_ROOT_REF_DIA / 2.0 - _tap_drill_top_max
    ),
}
for _name, _web in WORST_FOOT_TAP_WEBS_MM.items():
    if round(_web, 6) < MIN_WEB_MM:
        raise AssertionError(
            f"foot tap {_name} web is {_web:.3f} at the printed limits "
            "(< the .080 in wall target)"
        )

# Locating dowel (rule 23, owner ruling 2026-11-07, PR #2248; owner ruling
# 2026-11-24, fit audit Q11): a 1/16 x 3/8 dowel (MHA-DT-VN-69) prevents the
# block from rotating on its single hold-down screw. At MHA-DT-00 end-play-set,
# drill 1/16 up through MHA-DT-20 into this foot, open the MHA-DT-20 hole to
# #52 from below, and bond the pin to this hole's floor with Loctite 638. Block
# and pin form a permanent pair that lifts off MHA-DT-20 together, so no
# knockout is needed.
#
# Located DOWEL_FROM_TAP (+X from tap on mid-depth line, matching
# dt_cone_swing_platform_spec.TIP_DOWEL_FROM_HOLDDOWN), centering the print-
# worst web window between the platform counterbore and this block's +X face.
# DOWEL_X prints as a reference from -X (machinist review round 6 #9) because
# the hole is match-drilled through MHA-DT-20.
DOWEL_FROM_TAP = 5.7912  # .228
DOWEL_X = FOOT_TAP_X + DOWEL_FROM_TAP  # .523 from the -X face, FOOT_TAP_X's frame
DOWEL_Z = FOOT_TAP_Z
DOWEL_X_PLACES = 3
# Match-drilled from platform: web checks combine platform station band
# (+/-.004) and hold-down screw float, the thinnest screw's: .00855 at the
# 91251A108's class 3A minimum major (owner ruling 2026-11-29 (Pedro), DT-21
# option A: book +/-.0126, no geometry change); unprinted since DOWEL_X is REF.
# A copy (this part does not import the platform), asserted to cover the sum
# in dt_cone_swing_platform_spec.
DOWEL_X_TOL_MM = 0.32004  # +/-.0126
# Along-axis uncertainty adds the platform's .XX in-line relation band.
DOWEL_Z_TOL_MM = DOWEL_X_TOL_MM + printed_band_mm(2)
# 1/16 drill (owner ruling 2026-11-24, fit audit Q11): DRILLED HOLES +.004/0 is
# an unprinted analysis band. Loctite 638 bond clearance runs from light tap
# home (-.0003 in) to .0039 in, inside 638's max gap.
DOWEL_HOLE_DIA = 1.5875  # 1/16 drill
DOWEL_HOLE_BAND = (_DRILLED_HOLE_PLUS_MM, 0.0)  # +.004/-.000, title block
DOWEL_HOLE_PLACES = 4
_dowel_hole_lower, _dowel_hole_upper = deviations(DOWEL_HOLE_BAND)
DOWEL_HOLE_LIMITS = (
    DOWEL_HOLE_DIA + _dowel_hole_lower,
    DOWEL_HOLE_DIA + _dowel_hole_upper,
)
_pin_dia_limits = tuple(
    locating_pin.DIA + band * locating_pin.MM_PER_IN for band in locating_pin.DIA_BAND_IN
)
DOWEL_BOND_CLEARANCE_MM = (
    DOWEL_HOLE_LIMITS[0] - max(_pin_dia_limits),
    DOWEL_HOLE_LIMITS[1] - min(_pin_dia_limits),
)  # (-.0003, .0039) in
if DOWEL_BOND_CLEARANCE_MM[1] > cone_tip_cluster.RETAINING_COMPOUND_MAX_GAP_MM:
    raise AssertionError("MHA-DT-VN-69's bond gap passes LOCTITE 638's largest")
# The clearance as the bottom view's callout prints it (rule 23: a bonded
# joint prints its clearance on the part sheet), at its upper limit.
DOWEL_BOND_CLEARANCE_MAX_IN = (
    math.ceil(round(DOWEL_BOND_CLEARANCE_MM[1] / locating_pin.MM_PER_IN * 1000.0, 6))
    / 1000.0
)  # .004
# Drilled full diameter to this depth from the foot (.XX); the pin is
# bonded up to the floor, so the depth is its stand above the plate top and
# its grip in the foot.  The depth's lower limit keeps the longest pin's
# lower end inside the thinnest plate (the underside slides on the base deck),
# and grips 1.5 pin diameters.
DOWEL_HOLE_DEPTH = 4.064  # .16
DOWEL_HOLE_DEPTH_PLACES = 2
DOWEL_HOLE_DEPTH_LIMITS = (
    DOWEL_HOLE_DEPTH - printed_band_mm(DOWEL_HOLE_DEPTH_PLACES),
    DOWEL_HOLE_DEPTH + printed_band_mm(DOWEL_HOLE_DEPTH_PLACES),
)  # (.15, .17)
if DOWEL_HOLE_DEPTH_LIMITS[0] < 1.5 * locating_pin.DIA:
    raise AssertionError("MHA-DT-VN-69 grips under 1.5D in the foot's bonded hole")
# The pin's lower end above the plate's underside: the plate less the pin's
# reach below the plate top (its length less the depth it stands in the
# foot).  The range takes the pin's +/-.010 length grade, this depth's .XX
# and the plate's mill band (a copy of dt_cone_swing_platform_spec.
# PLATE_STOCK_BAND, asserted equal there, so this part does not re-key on the
# platform's print).
PLATE_STOCK_BAND_MM = 0.127  # +/-.005
DOWEL_END_ABOVE_UNDERSIDE = (
    PLATFORM_THICKNESS_MM + DOWEL_HOLE_DEPTH - locating_pin.LENGTH
)  # .035
DOWEL_END_ABOVE_UNDERSIDE_RANGE_MM = (
    PLATFORM_THICKNESS_MM
    - PLATE_STOCK_BAND_MM
    + DOWEL_HOLE_DEPTH_LIMITS[0]
    - locating_pin.LENGTH_LIMITS_MM[1],
    PLATFORM_THICKNESS_MM
    + PLATE_STOCK_BAND_MM
    + DOWEL_HOLE_DEPTH_LIMITS[1]
    - locating_pin.LENGTH_LIMITS_MM[0],
)  # (.010, .060)
if DOWEL_END_ABOVE_UNDERSIDE_RANGE_MM[0] < 0.0:
    raise AssertionError("MHA-DT-VN-69 can stand proud of MHA-DT-20's underside")
# Its length in the plate's slip hole, which locates the block: the shortest
# pin less the deepest hole, at least 1.5 pin diameters.
DOWEL_IN_PLATE_MIN_MM = locating_pin.LENGTH_LIMITS_MM[0] - DOWEL_HOLE_DEPTH_LIMITS[1]
if DOWEL_IN_PLATE_MIN_MM < 1.5 * locating_pin.DIA:
    raise AssertionError("MHA-DT-VN-69 engages MHA-DT-20 under 1.5D")
# Webs round the hole at the printed limits: its station band from the tap,
# the tap's own band from the faces, the width's lower limit, the depth's
# .XX, the hole at its drilled upper limit; the drill's 118-degree point past
# the deepest hole stays far under the adjuster thread.
_dowel_r = DOWEL_HOLE_LIMITS[1] / 2.0
_dowel_top_max = DOWEL_HOLE_DEPTH_LIMITS[1] + _dowel_r / math.tan(
    math.radians(DRILL_POINT_ANGLE_DEG / 2.0)
)
WORST_DOWEL_WEBS_MM = {
    "+X face": _width_limits[0]
    - (FOOT_TAP_X + FOOT_TAP_X_TOL_MM)
    - (DOWEL_FROM_TAP + DOWEL_X_TOL_MM)
    - _dowel_r,
    "foot tap": DOWEL_FROM_TAP - DOWEL_X_TOL_MM - _tap_r - _dowel_r,
    "north face": DOWEL_Z - FOOT_TAP_Z_TOL_MM - DOWEL_Z_TOL_MM - _dowel_r,
    "south face": _depth_limits[0]
    - (DOWEL_Z + FOOT_TAP_Z_TOL_MM + DOWEL_Z_TOL_MM)
    - _dowel_r,
    "adjuster thread": _axis_limits[0] - ADJUSTER_ROOT_REF_DIA / 2.0 - _dowel_top_max,
}
# Owner ruling 2026-11-24, fit audit question 11, re-accepted by owner ruling
# 2026-11-29 (Pedro), DT-21 option A: the drilled hole leaves the +X-face web
# at .076 (was .078 on the nominal shank), under rule 17's .080 target; the
# owner accepts it (registry wall exception), so these webs gate at the .060
# floor and the shortfall prints on the callout (rule 20).
for _name, _web in WORST_DOWEL_WEBS_MM.items():
    if round(_web, 6) < WALL_FLOOR_MM:
        raise AssertionError(
            f"locating dowel {_name} web is {_web:.3f} at the printed limits "
            "(< the .060 in wall floor)"
        )
DOWEL_WEB_MIN_MM = min(WORST_DOWEL_WEBS_MM.values())
DOWEL_WEB_PRINTED_IN = (
    math.floor(round(DOWEL_WEB_MIN_MM / locating_pin.MM_PER_IN * 1000.0, 6)) / 1000.0
)  # .076
if DOWEL_WEB_MIN_MM >= WALL_TARGET_MM:
    raise AssertionError("the dowel web meets the .080 target; drop its WALL print")

SURFACE_FINISHES = (
    # This face locates the adjuster block on the swing platform. Everything
    # else remains governed by the title-block CAST/MACHINED process row.
    SurfaceFinishControl(
        "foot_seat", SEAT_UM, PlanarFace((0, -1, 0), 0.0), display_unit=UNIT
    ),
)


DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BlockProfile": {"Width", "Depth"},
    "Block": {"BlockHt"},
    # E11/W1: the through thread replaced the passage sketch that used to
    # carry the axis height; a construction reference owns it now.
    "AxisHeightReference": {"AxisHeight"},
    "PassageCenterReference": {"PassageCenter"},
    "PinchDepthReference": {"PinchDepthCenter"},
    # r3: the pinch-hole centre from the foot, no longer chained off the axis.
    "PinchHeightReference": {"PinchHeight"},
    "SlitProfile": {"SlitW"},
    # 2026-09-29: the hold-down tap's stations on the foot (hidden reference
    # sketches; the tap's size and depths print on its Hole Wizard callout).
    "FootTapXReference": {"FootTapX"},
    "FootTapZReference": {"FootTapZ"},
    # Rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample, PR
    # #2248): the locating dowel's drilled hole on the bottom
    # view, its size on the cut's sketch and its REF station from the -X face
    # on a hidden reference sketch.
    "DowelProfile": {"DowelHoleDia"},
    "DowelXReference": {"DowelX"},
}

# Decimal places carry the general tolerance and therefore live on the model.
# .XX: the width, the depth, the height, the axis height (made to the post,
# note 2), the slit width (the drill-to-slot point reaches past the far jaw's
# tap drill at .X), the pinch-hole height (the top ligament closes at 1.92 at
# .X if 46.95 prints 47.0) and the pinch hole's .22 station from the north
# face, the passage centre .34 and the tap's .30 across the block (#2697:
# the post's turn on its screws takes up the tip's lateral error with room)
# and .22 along it (#2726: the 3/4 end screw's embed stack closes at .XX).
# The dowel's station is a reference.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BlockProfile": {"Width": BLOCK_WIDTH_PLACES, "Depth": BLOCK_DEPTH_PLACES},
    "Block": {"BlockHt": BLOCK_HEIGHT_PLACES},
    "AxisHeightReference": {"AxisHeight": AXIS_HEIGHT_PLACES},
    "PassageCenterReference": {"PassageCenter": PASSAGE_CENTER_PLACES},
    "PinchDepthReference": {"PinchDepthCenter": PINCH_DEPTH_PLACES},
    "PinchHeightReference": {"PinchHeight": PINCH_HEIGHT_PLACES},
    "SlitProfile": {"SlitW": SLIT_W_PLACES},
    "FootTapXReference": {"FootTapX": FOOT_TAP_X_PLACES},
    "FootTapZReference": {"FootTapZ": FOOT_TAP_Z_PLACES},
    "DowelProfile": {"DowelHoleDia": DOWEL_HOLE_PLACES},
    "DowelXReference": {"DowelX": DOWEL_X_PLACES},
}
# The stacks above read these grades; the print must carry exactly them.  The
# width's stacks read its own band (BLOCK_WIDTH_LIMITS), not a grade.
_STACK_GRADES = {
    ("BlockProfile", "Depth"): BLOCK_DEPTH_PLACES,
    ("Block", "BlockHt"): BLOCK_HEIGHT_PLACES,
    ("AxisHeightReference", "AxisHeight"): AXIS_HEIGHT_PLACES,
    ("PassageCenterReference", "PassageCenter"): PASSAGE_CENTER_PLACES,
    ("PinchDepthReference", "PinchDepthCenter"): PINCH_DEPTH_PLACES,
    ("PinchHeightReference", "PinchHeight"): PINCH_HEIGHT_PLACES,
    ("SlitProfile", "SlitW"): SLIT_W_PLACES,
    ("FootTapXReference", "FootTapX"): FOOT_TAP_X_PLACES,
    ("FootTapZReference", "FootTapZ"): FOOT_TAP_Z_PLACES,
}
for (_feature, _dimension), _places in _STACK_GRADES.items():
    if DRAWING_PRECISION[_feature][_dimension] != _places:
        raise AssertionError(
            f"a stack reads {_dimension} at {_places} places; the print carries "
            f"{DRAWING_PRECISION[_feature][_dimension]}"
        )
# VIEW B's two sheet-added stations locate the far-jaw tap in its own view
# (fan-out review: located nowhere in VIEW B), at the tap stations' places.
# Sheet-added dimensions take their places from the spec (rule 3; the
# drawing-purity contract).
DRAWING_REFERENCE_PRECISION: dict[str, int] = {
    "ViewBPinchDepth": PINCH_DEPTH_PLACES,
    "ViewBPinchHeight": PINCH_HEIGHT_PLACES,
}
DRAWING_PRECISION_BY_NAME = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if len(DRAWING_PRECISION_BY_NAME) != sum(
    len(dimensions) for dimensions in DRAWING_PRECISION.values()
):
    raise AssertionError("two features share a cone-tip-block drawing dimension name")
for _feature, _dimensions in DRAWING_PRECISION.items():
    _unmarked = sorted(set(_dimensions) - DRAWING_DIMENSIONS.get(_feature, set()))
    if _unmarked:
        raise AssertionError(
            f"DRAWING_PRECISION names unmarked {_feature} dimensions: {_unmarked}"
        )


def length_text(value_mm: float, places: int) -> str:
    """A length as the sheet prints it at ``places``, in its unit."""
    return render_number(round(value_mm / LENGTH_UNITS[UNIT], places), UNIT, places)


def printed_value_text(name: str, nominal: float) -> str:
    """The text a marked dimension prints: the value at its model places."""
    return length_text(nominal, DRAWING_PRECISION_BY_NAME[name])


# The two printed limits the dowel hole's callout and note carry (rules 20
# and 23), owned here with their values, not by the drawing
# (test_drawing_specification_purity).
DOWEL_WALL_TEXT = f"WALL {length_text(DOWEL_WEB_PRINTED_IN * 25.4, 3)} MIN"
DOWEL_BOND_CLEARANCE_TEXT = (
    f"CLEARANCE {length_text(DOWEL_BOND_CLEARANCE_MAX_IN * 25.4, 3)} MAX"
)


# The two dowel values as the bottom view prints them, for the sheet's ink
# estimate: the station in its reference parentheses, and the drilled
# hole's untoleranced size (the drill rides the callout below it).
DOWEL_X_PRINTED_TEXT = f"({printed_value_text('DowelX', DOWEL_X)})"
DOWEL_HOLE_PRINTED_TEXT = f"Ø{printed_value_text('DowelHoleDia', DOWEL_HOLE_DIA)}"
# The matched AxisHeight's requirement, as the sheet's numbered note states
# it (the mate and the residual are this spec's; the drawing only wraps and
# places it).
AXIS_HEIGHT_MATCH_REQUIREMENT = (
    f"AXIS HEIGHT MADE TO THE MEASURED {AXIS_HEIGHT_MATCH_MATE} JOURNAL AXIS "
    f"HEIGHT ABOVE {_config.parts('dt-cone-swing-platform')['number']}, WITHIN "
    f"\u00b1{length_text(AXIS_HEIGHT_MATCH_RESIDUAL_MM, 3)}."
)

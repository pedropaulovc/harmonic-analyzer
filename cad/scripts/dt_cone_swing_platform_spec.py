r"""Pure-data dimensional contract shared by the cone swing platform and drawing.

PURE DATA, no SolidWorks/COM imports: plate stock, holes, the tip-block
hold-down hole and the surface-finish controls.  The print-only data
(marked-dimension names, decimal places, view captions) lives in
``dt_cone_swing_platform_drawing_spec`` and
the plan outline in ``dt_cone_swing_platform_geometry``, so the harmonic base and
the drive train, which read this module and the geometry, do not re-key when
the print changes.

The engaged swing angle is set at assembly (tightest cone against a
feeler/backlash, then lock the cone-lock-knob); the swing stop screw only
limits the disengaged swing.
"""

from __future__ import annotations

import math

import _config
from _fit_deviations import deviations
from _gtol_planar import PlanarFace
from _hole_spec import CLEARANCE_MM, HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    angular_band_deg,
    drilled_oversize_mm,
    printed_band_mm,
    printed_deviations,
)
from _surface_finish import MACHINED_UM, SEAT_UM, SurfaceFinishControl
from _title_block_units import render_number

import _cone_axis_constants as cone_axis
import dt_cone_post_envelope as post_envelope
import dt_cone_tip_block_spec
import dt_vn_locating_pin_spec as locating_pin
import dt_cone_gear_shaft_spec as cone_shaft
import dt_cone_pivot_post_spec
import dt_crank_drive_gear_spec as gear64
import dt_post_mount_stack as post_mount
import dt_cone_swing_platform_pivot_spec as _pivot
import dt_vn_cone_pivot_screw_spec as _pivot_screw
import dt_vn_cone_tip_block_screw_spec as holddown_screw
from cone_land_key import seat_lift_mm
from cone_stack_end_play import CONE_FLOAT_NORTH
from gear_seat_fit import GEAR_SEAT_CLEARANCE

# The sheet unit the registry row declares (#290); every band below is read
# for it.
UNIT = drawing_unit("parts/dt-cone-swing-platform", _config.parts("dt-cone-swing-platform"))

POST_ATTACHMENT_SPACING = dt_cone_pivot_post_spec.ATTACHMENT_SPACING
POST_BLOCK_DIA = post_envelope.BLOCK_DIA
POST_CONE_BORE_HEIGHT = dt_cone_pivot_post_spec.BORE_HEIGHT


PLATE_THICKNESS = cone_axis.PLATFORM_THICKNESS_MM
# User ruling U41 (2026-09-23): the thickness is the stock's, printed as a
# reference "(.25)" with "1/4 PLATE AS SUPPLIED" -- no machined thickness
# band.  drawing-guidelines.md rule 19 (absorb stacks at fit-up, not with tighter bands) stacks through the plate use the stock's mill tolerance.
PLATE_STOCK_BAND = 0.127  # +/-.005
# Two lines: on one, the text hung 49.5 mm left of section A-A into the
# notch plan's 7.0 and 205.81 (81788ce9 render).  Broken after "AS" so the
# last line, beside the dimension's top arrowhead, is the short one and sits
# back from it (aa9766da: "AS SUPPLIED" ran its D into the arrow).
PLATE_STOCK_CALLOUT = "1/4 PLATE AS\nSUPPLIED"
# The top relief is .42 wide, round-ended about the pivot and OPEN through
# the north edge (drawing-guidelines.md rule 17 (walls and webs) W18, Main 2026-09-23, option (d)): as a closed
# spotface 7.0 mm from that edge it left a 1.75 mm web.  The width keeps the
# stock 3/8 head's radial clearance (BDT reads it as the relief diameter):
# .41, the nearer .XX, would not.
PIVOT_BEARING_RELIEF_DIAMETER = 10.668  # .42
PIVOT_HEAD_RADIAL_CLEARANCE = 0.4875
# Owner ruling 2026-12-08 (Pedro; Q: pivot relief and shims; his choice "(c)
# relief only when needed"): a bar thicker than the MHA-DT-VN-52 shoulder
# (t > L) gets the relief, cut to fit (its floor L above the underside: rule
# 4 form 2, made to fit; no shim); a bar at or under it (t <= L) gets no
# relief, and MHA-DT-00 shims the .000-.007 shake (MHA-DT-VN-73).  It
# supersedes, where they conflict, owner ruling 2026-11-22 (#3363, option B:
# "keep the screw as bought; relief to the sheet's .010 REF; steel shim
# washers under the head, 1/4 ID, .001 steps, stacked at assembly until it
# swings free with no shake") and the user decision relayed by Main
# 2026-09-22 ("fit the actual purchased shoulder and finished plate; do not
# invent a numerical axial-clearance band"), which booked a 0.25 mm (.010)
# reference relief on every bar.  The nominal bar is the shoulder (t = L =
# .250), so the model has no relief and bears on the whole plate.
PIVOT_BEARING_THICKNESS = PLATE_THICKNESS
# The deepest relief the fit can take: the thickest bar less the shortest
# shoulder (.005).
PIVOT_RELIEF_FIT_DEPTH_MAX = (
    PLATE_THICKNESS + PLATE_STOCK_BAND - (_pivot_screw.SHOULDER_LEN + min(_pivot_screw.SHOULDER_LEN_BAND))
)
# Note 1, flagged at the pivot in section A-A, states when the relief is cut
# and its fit; the relief itself is drawn in its own view, detail D on sheet
# 2 (.42 wide, R.21 on the pivot, open through the pivot end: Main
# 2026-12-08 and the machinist reviews of 5cbe989cdc and 20f1da266e asking
# for a labelled view), since the model, at nominal, has none.  The drawing
# puts the floor corners (RELIEF_CORNER_TEXT) between the two clauses.
PIVOT_RELIEF_IF_THICKER = (
    "IF THE PLATE IS THICKER THAN THE MHA-DT-VN-52 SHOULDER: CUT THE TOP "
    "RELIEF (DETAIL D, SHEET 2), FLOOR FIT TO THE SHOULDER: SWINGS FREE."
)
PIVOT_RELIEF_IF_NOT = "IF NOT: NO RELIEF; MHA-DT-00 SHIMS THE SHAKE."
PIVOT_RELIEF_FIT_REQUIREMENT = f"{PIVOT_RELIEF_IF_THICKER} {PIVOT_RELIEF_IF_NOT}"


_DRILL_OVERSIZE = drilled_oversize_mm(unit=UNIT)
_XXX = printed_band_mm(3, unit=UNIT)

# The top relief's floor corners (owner audit 2026-11-29, inside-corner
# seats): MHA-DT-VN-52's head seats on the relief's floor, its unknown
# under-head edge taken sharp (c = 0), so the corner seats it flat while its
# radius stays inside the head's least radial gap to the relief's wall: the
# smallest .XX width, the head's nominal (the supplier states no band), the
# shoulder's float in the reamed bore spent toward that wall.  The 1/4 end
# mill's own square corner makes it; it prints R.015 MAX in note 1, at least
# the shop's .001 reading inside that gap (tolerance-policy.md).
PIVOT_RELIEF_FLOOR_CORNER_R_MAX = 0.381  # .015
PIVOT_RELIEF_HEAD_GAP_MIN = (
    (PIVOT_BEARING_RELIEF_DIAMETER - printed_band_mm(2, unit=UNIT) - _pivot_screw.HEAD_DIA)
    / 2.0
    - (
        _pivot.PIVOT_HOLE_DIA
        + max(_pivot.PIVOT_HOLE_BAND)
        - (_pivot_screw.SHOULDER_DIA + min(_pivot_screw.SHOULDER_DIA_BAND))
    )
    / 2.0
)
if PIVOT_RELIEF_HEAD_GAP_MIN - PIVOT_RELIEF_FLOOR_CORNER_R_MAX < 0.0254 - 1e-9:
    raise AssertionError(
        f"the top relief's floor corner R{PIVOT_RELIEF_FLOOR_CORNER_R_MAX / 25.4:.3f} "
        f"is not .001 inside MHA-DT-VN-52's head gap ({PIVOT_RELIEF_HEAD_GAP_MIN / 25.4:.4f} in)"
    )

def crank_gear_platform_budget() -> dict[str, float]:
    """Full rotating 64T envelope above the unrelieved platform, in mm.

    Heights are measured from the seated post foot, so base elevation and
    common plate thickness cancel. Opposite local stock limits still spend
    twice the mill band. Mount-hole float and yaw translate/rotate in the
    plate plane and cannot reduce distance to this infinite-plane bound.
    The retained title-row-sized and relative-crank-FCF deductions are EXTRA
    conservative air reserves, not tolerances on the BASIC cone incline or
    independent whole-post pose. Boss length and collar width spend their
    actual general grades; north float and the far 64T face maximize overhang.
    """
    post = dt_cone_pivot_post_spec

    def upper(nominal: float, places: int, unit: str) -> float:
        return nominal + printed_deviations(nominal, places, unit=unit)[1]

    # The collar face's station prints at the title block (owner ruling
    # 2026-11-24, audit part 2 C9): its own upper limit.
    boss_half_max = (
        post.CONE_BOSS_NORTH_STATION + post.CONE_BOSS_NORTH_STATION_DEVIATIONS_MM[1]
    )
    overhang = (
        upper(
            cone_shaft.COLLAR_THICKNESS,
            cone_shaft.DRAWING_PRECISION_BY_NAME["CollarWidth"],
            cone_shaft.UNIT,
        )
        + gear64.FACE_WIDTH
        + gear64.FACE_WIDTH_BAND[0]
        + CONE_FLOAT_NORTH
    )
    running = cone_shaft.JOURNAL_DIAMETRAL_CLEARANCE_MM[1]
    angular_air_reserve = math.radians(angular_band_deg(unit=post.UNIT))
    height = post.BORE_HEIGHT + sum(
        printed_deviations(
            post.BORE_HEIGHT, post.DRAWING_PRECISION_BY_NAME["JournalAxisY"], unit=post.UNIT
        )
    ) / 2.0
    tip_radius = (
        gear64.OUTSIDE_DIA
        + printed_deviations(
            gear64.OUTSIDE_DIA,
            gear64.DRAWING_PRECISION_BY_NAME["OutsideDia"],
            (-gear64.OUTSIDE_DIA_TOLERANCE_MM, gear64.OUTSIDE_DIA_TOLERANCE_MM),
            unit=gear64.UNIT,
        )[1]
    ) / 2.0
    return {
        "printed journal height": height,
        "journal height lower band": -post.JOURNAL_AXIS_HEIGHT_TOLERANCE_MM,
        "printed maximum tip radius": -tip_radius,
        "gear seat eccentricity": -GEAR_SEAT_CLEARANCE[1] / 2.0,
        "shaft running float and tilt": -(
            running / 2.0
            + running / cone_shaft.JOURNAL_SUPPORT_SPAN_MIN_MM * overhang
        ),
        "relative-crank FCF air reserve (not a cone-axis grade)": -(boss_half_max + overhang) * math.tan(
            math.radians(post.CRANK_BORE_ANGLE_LIMIT_DEG)
        ),
        "conservative angular air reserve (not a BASIC-angle grade)": -(
            (boss_half_max + overhang) * math.tan(angular_air_reserve)
            + height * (1.0 - math.cos(angular_air_reserve))
        ),
        "tooth cutting runout": -gear64.TOOTH_RUNOUT_TIR_MM / 2.0,
        "local platform stock variation": -2.0 * PLATE_STOCK_BAND,
    }


def crank_gear_platform_clearance() -> float:
    """Worst full-turn plate air; the tip cylinder overbounds every tooth."""
    return sum(crank_gear_platform_budget().values())


if crank_gear_platform_clearance() < 0.5:
    raise AssertionError("64T unrelieved platform air is below 0.5 mm at print/service worst")


# The post's 1/4-in fillister clearance bores mate to these platform threads.
# The pitch is imported from the post spec; the tapped-hole size is the
# counterpart required by that purchased screw family.
POST_MOUNT_SPEC = HoleSpec("tapped", "1/4-20")
POST_MOUNT_TAP_DIA = blind_cut_dia_mm(POST_MOUNT_SPEC)
# The MHA-DT-VN-61 post screws (MSC 40923906, 1/4-20 fillister, cut to fit, U37c)
# thread through the plate, flush to this much short of its underside.
POST_SCREW_CUT_TO_FIT_SHORT = post_mount.CUT_TO_FIT_SHORT_MM
POST_MOUNT_THREAD_DIA = 0.25 * 25.4
# The taps take the title block's edge break; rule 4 forbids tightening it to rescue thread (machinist review, Main 2026-11-01).
POST_MOUNT_TAP_EDGE_BREAK = post_mount.PLATE_TAP_EDGE_BREAK_MM  # title block .010 edge break
# U37 (2026-09-23): the user accepted short engagement for MHA-DT-VN-61 as a named
# exception to drawing-guidelines.md rule 18 (thread engagement)'s 1.5D; the plate slides on the deck, so no boss can
# add thread.  Worst case: the thinnest stock plate (U41) less the tap's entry
# break at the top and, at the underside, whichever reaches further: the tap's
# exit break, or the cut-to-fit allowance plus the screw's own cut-end break.
# A MIN never rounds up, so the print floors to two places.
POST_MOUNT_ENGAGEMENT_WORST = round(
    PLATE_THICKNESS
    - PLATE_STOCK_BAND
    - POST_MOUNT_TAP_EDGE_BREAK
    - max(
        POST_MOUNT_TAP_EDGE_BREAK,
        POST_SCREW_CUT_TO_FIT_SHORT + post_mount.SCREW_CUT_END_BREAK_MM,
    ),
    6,
)
POST_MOUNT_ENGAGEMENT_WORST_DIAMETERS = (
    POST_MOUNT_ENGAGEMENT_WORST / POST_MOUNT_THREAD_DIA
)
POST_MOUNT_ENGAGEMENT_PRINTED = (
    math.floor(POST_MOUNT_ENGAGEMENT_WORST_DIAMETERS * 100.0) / 100.0
)
# The owner's floor: 0.84D (owner ruling 2026-11-24, fit audit part 2 S2,
# "all approved (ticked)": cut flush to .015 short; was the rule-18 audit's
# E7 0.87D, ruled 2026-11-01).  The stock band must not print below it
# without a new ruling.
if POST_MOUNT_ENGAGEMENT_PRINTED < 0.84:
    raise AssertionError("MHA-DT-VN-61 engagement fell below the owner's 0.84D floor")
# The sheet states the shortfall as a plain fact, worded like MHA-DT-32's.
# The taps' callout names the post they mount, so the line names no screw
# (machinist review r1). Owner-accepted 2026-11-01: MHA-DT-VN-61's RV-01.
POST_MOUNT_ENGAGEMENT_NOTE = (
    f"1/4-20 THREAD ENGAGEMENT {POST_MOUNT_ENGAGEMENT_PRINTED:.2f}D MIN."
)

# Owner-accepted 2026-11-01 (MHA-DT-VN-61's RV-01).  A MIN never rounds up:
# the length floors to three inch places on MHA-DT-00's decimal-inch sheet.
_POST_MOUNT_ENGAGEMENT_FLOOR_IN = (
    math.floor(POST_MOUNT_ENGAGEMENT_WORST / 25.4 * 1000.0 + 1e-9) / 1000.0
)
POST_MOUNT_ENGAGEMENT_ASSEMBLY_FACT = (
    f"ENGAGEMENT {render_number(_POST_MOUNT_ENGAGEMENT_FLOOR_IN, 'in', 3)} MIN "
    f"({POST_MOUNT_ENGAGEMENT_PRINTED:.2f}D)."
)


# User ruling 2026-09-29 (photo eight-views-4.png, lower right): the cone tip
# block is a plain prism standing straight on this plate, held by ONE #4-40
# socket head cap screw (MHA-DT-VN-60, McMaster 91251A108) rising from under the
# plate into a blind tap in the block's bottom face.  The plate carries one
# counterbored close-clearance hole; the counterbore is on the UNDERSIDE, which
# slides on the base deck, so the head must sit below that face.
# Pivot bore centre to tip-block centre, dt_cone_tip_block_spec.TIP_BLOCK_PIVOT_OFFSET
# (asserted equal by build_dt_drive_train_assembly).  Same frame and sign as the
# pivot-origin plate: -z runs south from the pivot along the cone axis.
HOLDDOWN_LOCAL_Z = -dt_cone_tip_block_spec.TIP_BLOCK_PIVOT_OFFSET
# .04 in to -x of the cone-axis line, with the block's foot tap the same .04
# to -x of its adjuster axis (dt_cone_tip_block_spec.FOOT_TAP_OFFSET_X), so the
# block body still stands centred on the cone line.  The offset exists only
# so the hole's lateral station is a real dimension (HoldDownX): on the line
# it was a zero-valued placement, which a sketch can hold only as a relation
# (user ruling 2026-09-29).  -x (east) rather than +x because it
# leaves the larger webs on both parts: the hole's web to the narrow west edge
# grows on that side, and the block's foot tap moves off its +X side, where
# the width's band sits.
HOLDDOWN_LOCAL_X = -1.016  # -.04
# HoldDownZ, the hole's station along the cone axis, prints .XXX at the
# shop's +/-.005 drilled-hole row (delegated ruling 2026-11-07 (Main), no
# precedent; owner review #2144: was +/-.004 with a spot from MHA-DT-21; a
# sheet cannot print an imported banded station as REF, so the band went to
# the row).
HOLDDOWN_STATION_TOL_MM = 0.127  # +/-.005
# HoldDownX, the lateral station, prints .XX at the title block's band.  It
# carried +/-.005 until machinist review r1 (farm run 20261124T125542720Z,
# over-specification, gating) found no register entry for it, and none is
# owed: re-derived 2026-11-24 with both stations at +/-.010, every check that
# reads them still holds (the tip block's containment on the plate 0.826 mm
# against 0.50, the hold-down and tip-dowel webs over .080, the end screw's
# embed window, the tip lateral take-up, the pivot-head air), and the cone
# tip's air to gear 19 still closes with HoldDownX at +/-.01: the bushing
# tier's full-arithmetic least air 0.036 mm (0.065 at +/-.005), and step
# 23's .010 leaf passes every in-print build (look air 0.291 mm; D18 as
# amended 2026-11-25, delegated ruling (Main), no precedent; owner review
# #2144; screw floats at the thread class minimum and MHA-DT-21's FootTapX
# at .XXX, owner ruling 2026-11-29 (Pedro)).
HOLDDOWN_LATERAL_TOL_MM = printed_band_mm(2, unit=UNIT)  # +/-.01
# The same stacks run through the post-mount taps, whose placement dimensions
# (PostMountWestX/WestZ/EastX/EastZ) print .XXX, so the title-block grade is
# this band: the shop's +/-.005 drilled-hole row. Owner ruling 2026-11-08 (Pedro), #2144 item 9.1
# (was +/-.004; the end screw's embed, tip lateral
# take-up and the hold-down webs still close at +/-.005).
POST_MOUNT_STATION_TOL_MM = 0.127  # +/-.005
if not (
    math.isclose(HOLDDOWN_STATION_TOL_MM, _XXX)
    and math.isclose(POST_MOUNT_STATION_TOL_MM, _XXX)
):
    raise AssertionError(
        "HoldDownZ and the post-tap stations print .XXX with no band of their "
        "own, so their stack band must be the title block's .XXX grade"
    )
# McMaster 91251A108 product page (read 2026-09-29): #4-40 x 3/8 black-oxide
# alloy steel socket head screw, head 0.183 dia x 0.112 high.  Held here as
# numbers so this pure-data module never imports a SolidWorks builder;
# build_dt_drive_train_assembly asserts them equal to the MHA-DT-VN-60 part.
HOLDDOWN_SCREW_HEAD_DIA = 0.183 * 25.4
HOLDDOWN_SCREW_HEAD_H = 0.112 * 25.4
# #4 CLOSE clearance, drilled: the title block's DRILLED HOLES row.
HOLDDOWN_CLEARANCE_DIA = CLEARANCE_MM[("#4", "close")]
# The counterbore's sizes print three places on its Hole Wizard callout,
# toleranced by the .XX grade (drawing-guidelines.md rule 3: a wizard
# pocket's Ø and depth are clearance sizes at +/-.01).  Owner ruling
# 2026-11-25 (#3547, swing-platform web options): "C: counterbore Ø.210,
# web .080, no shortfall (recommended)" (was Ø.219, its web to the tip dowel
# .0777 at +/-.01).
HOLDDOWN_CBORE_DIA = 5.334  # .210
HOLDDOWN_CBORE_DEPTH = 3.5052  # .138, from the underside
HOLDDOWN_CBORE_BAND_MM = printed_band_mm(2, unit=UNIT)  # +/-.01, Ø and depth
HOLDDOWN_HOLE_SPEC = HoleSpec(
    "counterbore_socket",
    "#4",
    overrides_mm={
        "HoleDiameter": HOLDDOWN_CLEARANCE_DIA,
        "CounterBoreDiameter": HOLDDOWN_CBORE_DIA,
        "CounterBoreDepth": HOLDDOWN_CBORE_DEPTH,
    },
)
# Print-worst checks (drawing-guidelines.md rule 17 (walls and webs)): the
# wizard pocket's .XX band, drilled-hole oversize, the stock plate's mill
# band.
HOLDDOWN_HEAD_RECESS = HOLDDOWN_CBORE_DEPTH - HOLDDOWN_CBORE_BAND_MM - HOLDDOWN_SCREW_HEAD_H
# The Ø.183 head in the smallest pocket (Ø.200): .017 in, .0085 a side,
# against the 0.25 mm (.0049 a side) the guard below asks.
HOLDDOWN_CBORE_HEAD_CLEARANCE = (
    HOLDDOWN_CBORE_DIA - HOLDDOWN_CBORE_BAND_MM - HOLDDOWN_SCREW_HEAD_DIA
)
HOLDDOWN_HEAD_BEARING = (
    HOLDDOWN_SCREW_HEAD_DIA - (HOLDDOWN_CLEARANCE_DIA + _DRILL_OVERSIZE)
) / 2.0
# Ledge from the counterbore floor to the top face, both bands.
HOLDDOWN_LEDGE_RANGE = (
    PLATE_THICKNESS - PLATE_STOCK_BAND - (HOLDDOWN_CBORE_DEPTH + HOLDDOWN_CBORE_BAND_MM),
    PLATE_THICKNESS + PLATE_STOCK_BAND - (HOLDDOWN_CBORE_DEPTH - HOLDDOWN_CBORE_BAND_MM),
)
if HOLDDOWN_HEAD_RECESS < 0.1:
    raise AssertionError("hold-down screw head can stand proud of the slide face")
if HOLDDOWN_CBORE_HEAD_CLEARANCE < 0.25:
    raise AssertionError("hold-down counterbore does not clear the screw head")
if HOLDDOWN_HEAD_BEARING < 0.5:
    raise AssertionError("hold-down screw head bears on under 0.5 mm per side")
if HOLDDOWN_LEDGE_RANGE[0] < WALL_TARGET_MM:
    raise AssertionError("hold-down counterbore ledge is below the .080 in wall target")
# The counterbore's floor corner (owner audit 2026-11-29, inside-corner
# seats), where the 91251A108 head seats: R.005 MAX, the 1/8 end mill's own
# square corner, in place of the title block's R.040.  The head's under-head
# edge is unstated (taken sharp).  The thinnest #4-40 shank floats
# HOLDDOWN_SCREW_FLOAT_MAX in the largest drilled #4 hole, past the head's
# .0085 side gap in the narrowest pocket, so the head can lie against the
# wall and the corner lifts that side by its whole radius.  The float takes
# the screw's class 3A minimum major (dt_vn_cone_tip_block_screw_spec.
# SHANK_DIA_MIN).  Owner ruling 2026-11-29 (Pedro), DT-20
# option A: accept up to .005 of lift with the thinnest screw fully pushed;
# the head only clamps and the tip dowel (MHA-DT-VN-69) locates.  The check
# holds the lift to that, so a larger corner reopens the ruling.
HOLDDOWN_CBORE_CORNER_R_MAX = 0.127  # .005
if holddown_screw.THREAD != dt_cone_tip_block_spec.HOLDDOWN_THREAD:
    raise AssertionError("MHA-DT-VN-60 is not the tip block's hold-down thread")
HOLDDOWN_SCREW_FLOAT_MAX = (
    HOLDDOWN_CLEARANCE_DIA + _DRILL_OVERSIZE - holddown_screw.SHANK_DIA_MIN
) / 2.0
HOLDDOWN_HEAD_WALL_GAP_MIN = max(
    0.0, HOLDDOWN_CBORE_HEAD_CLEARANCE / 2.0 - HOLDDOWN_SCREW_FLOAT_MAX
)
HOLDDOWN_CORNER_HEAD_LIFT = seat_lift_mm(
    HOLDDOWN_CBORE_CORNER_R_MAX, 0.0, HOLDDOWN_HEAD_WALL_GAP_MIN
)
HOLDDOWN_CORNER_HEAD_LIFT_ACCEPTED = 0.127  # .005, owner ruling 2026-11-29 (Pedro)
if HOLDDOWN_CORNER_HEAD_LIFT > HOLDDOWN_CORNER_HEAD_LIFT_ACCEPTED + 1e-9:
    raise AssertionError(
        "the hold-down counterbore's floor corner lifts the screw head past "
        f"the accepted .005: {HOLDDOWN_CORNER_HEAD_LIFT:.4f}"
    )
# The webs from this hole to the pivot bore/relief, the post taps and the plate
# outline are asserted in dt_cone_swing_platform_geometry, which owns the outline.


# --- tip-block locating dowel -------------------------------------------------
# Rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample, PR
# #2248).  The one hold-down screw lets the adjuster's thrust turn
# the block on the plate, so a 1/16 x 3/8 dowel (MHA-DT-VN-69) locates it:
# bonded into a blind drilled hole in the block's foot, it slips through
# this plate.  Owner ruling 2026-11-24, fit audit question 11: at MHA-DT-00
# step end-play-set, with the block squared and snug, the fitter
# drills 1/16 up through this plate into the foot
# (dt_cone_tip_block_spec.DOWEL_HOLE_*), opens this hole to #52 from
# underneath with the block still on, then bonds the pin up through it to
# the foot's hole floor.
#
# On the hold-down line (the block's mid-depth), TIP_DOWEL_FROM_HOLDDOWN
# toward +x (machine west) of the hold-down hole: the block's own c-c from its
# foot tap, since the screw is that tap's axis.  Same plate-local frame as
# HOLDDOWN_LOCAL_X/Z.  The station prints from the hold-down hole with its
# own +/-.004 band, tighter than the hole's +/-.005 drilled row
# (HOLDDOWN_STATION_TOL_MM), which the webs to the counterbore here and to
# the block's +X face need: with the drilled pair (fit audit question 11)
# they stand at .0803 here (the Ø.210 counterbore at +/-.01, owner ruling
# 2026-11-25: "C: counterbore Ø.210, web .080, no shortfall
# (recommended)") and .0812 in the foot, with MHA-DT-21's FootTapX at .XXX
# (owner ruling 2026-11-29 (Pedro); necessity register N-02).
#
# Why the controlling station stays chained to the hold-down hole, with the
# pivot-bore axis station printed only as a REF (machinist review of round
# 6, #6; delegated ruling 2026-11-07, option A): the two webs that close on
# the dowel-to-hold-down distance have almost no margin.  At print-worst
# with the chained +/-.004 and the drilled holes (2026-11-25), the plate's
# web to the Ø.210 hold-down counterbore at +/-.01 is .0803 in and
# MHA-DT-21's web from the foot hole to its +X face .0812 in (the foot's
# hole lands within this band plus the thinnest screw's .00855 float,
# .0126, from its tap).
# Located from the pivot at +/-.004 instead, with HoldDownX also +/-.004 from
# the pivot, the dowel-to-hold-down distance takes both bands (+/-.008): the
# counterbore web falls .0037 in under the .080 target, and the foot's
# landing band grows to .0166, its +X face web to about .003 in under it.
# No DOWEL_FROM_TAP closes both
# (the window is short by about .007 in), so the pivot-axis station prints
# as a reference, TIP_DOWEL_LOCAL_X, and the chained station controls.
TIP_DOWEL_FROM_HOLDDOWN = dt_cone_tip_block_spec.DOWEL_FROM_TAP  # .228
TIP_DOWEL_LOCAL_X = HOLDDOWN_LOCAL_X + TIP_DOWEL_FROM_HOLDDOWN  # .188 REF
TIP_DOWEL_LOCAL_Z = HOLDDOWN_LOCAL_Z
TIP_DOWEL_STATION_TOL_MM = 0.1016  # +/-.004
# Slip fit over the pin, drilled #52 (.0635, the DRILLED HOLES row's +.004/0
# its ANALYSIS band) over the pin's .0626/.0628
# (dt_vn_locating_pin_spec.DIA_BAND_IN).  Owner ruling 2026-11-24, fit audit
# question 11.
TIP_DOWEL_HOLE_DIA = 0.0635 * 25.4  # 1.6129, #52
TIP_DOWEL_HOLE_DRILL = "#52"
TIP_DOWEL_HOLE_BAND = (_DRILL_OVERSIZE, 0.0)  # +.004/-.000, title block
_tip_dowel_lower, _tip_dowel_upper = deviations(TIP_DOWEL_HOLE_BAND)
TIP_DOWEL_HOLE_LIMITS = (
    TIP_DOWEL_HOLE_DIA + _tip_dowel_lower,
    TIP_DOWEL_HOLE_DIA + _tip_dowel_upper,
)
_pin_dia_limits = tuple(
    locating_pin.DIA + band * locating_pin.MM_PER_IN for band in locating_pin.DIA_BAND_IN
)
TIP_DOWEL_SLIP_CLEARANCE_MM = (
    TIP_DOWEL_HOLE_LIMITS[0] - max(_pin_dia_limits),
    TIP_DOWEL_HOLE_LIMITS[1] - min(_pin_dia_limits),
)  # (.0007, .0049) in
# The pin slips in the plate (restated 2026-11-24, fit audit question 11:
# was "the plate's slip ream opens the foot's press ream", which the drilled
# pair fails by its print bands though the pin still slips).
if TIP_DOWEL_SLIP_CLEARANCE_MM[0] <= 0.0:
    raise AssertionError("the plate's #52 hole grips MHA-DT-VN-69 at its extremes")
# The pin's lower end above this plate's underside (its range never proud of
# the sliding underside): the block's press depth owns them, and its copy of
# this plate's mill band must agree.
TIP_DOWEL_END_ABOVE_UNDERSIDE = dt_cone_tip_block_spec.DOWEL_END_ABOVE_UNDERSIDE
TIP_DOWEL_END_ABOVE_UNDERSIDE_RANGE_MM = (
    dt_cone_tip_block_spec.DOWEL_END_ABOVE_UNDERSIDE_RANGE_MM
)
if dt_cone_tip_block_spec.PLATE_STOCK_BAND_MM != PLATE_STOCK_BAND:
    raise AssertionError("MHA-DT-21's copy of the plate's mill band drifted")
# The foot's hole is drilled from this one with the block on its screw, so
# it lands from the foot tap within this hole's station band plus the
# screw's float in its close-clearance hole (the thinnest screw,
# HOLDDOWN_SCREW_FLOAT_MAX): MHA-DT-21 books that sum.
TIP_HOLDDOWN_SCREW_FLOAT_MM = HOLDDOWN_SCREW_FLOAT_MAX
if (
    TIP_DOWEL_STATION_TOL_MM + TIP_HOLDDOWN_SCREW_FLOAT_MM
    > dt_cone_tip_block_spec.DOWEL_X_TOL_MM + 1e-9
):
    raise AssertionError(
        "MHA-DT-21's dowel station band does not cover this plate's station "
        "band and the hold-down screw's float"
    )
# Its webs to the hold-down counterbore, the pivot relief/bore and the
# outline are asserted in dt_cone_swing_platform_checks with the hold-down's.


# Only functional sliding/locating surfaces carry roughness.  The existing
# close-clearance pivot hole needs no bearing-finish control; the top locates
# the post and tip block, and the underside slides on the harmonic-base deck.
# The slide face's symbol says why it carries Ra 1.6 (machinist review r7:
# nothing on the sheet said the underside runs, so the finish read as meant
# for the bore), as fr_harmonic_base and dt_pinion_cam name their targets.
BASE_SLIDE_FINISH_TARGET = "SLIDING FACE"
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "post_seat", SEAT_UM, PlanarFace((0, 1, 0), PLATE_THICKNESS), display_unit=UNIT
    ),
    SurfaceFinishControl(
        "base_slide",
        MACHINED_UM,
        PlanarFace((0, -1, 0), 0.0),
        production_method=BASE_SLIDE_FINISH_TARGET,
        display_unit=UNIT,
    ),
)

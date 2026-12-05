r"""Summing-lever drawing prose: view labels stamped into the SLDPRT, mate
callouts, marked-dimension contract, and joint proofs.

Split from ``summing_lever_spec`` (codex #354, matching
``connecting_rod_notes``) so notes edits never trigger full rebuilds of
``build_sm_summing_assembly`` or ``build_sm_knife_mount``. Imported only by
``build_sm_summing_lever``, its drawing, and the offline drawing test.
"""

from __future__ import annotations

import math

# LINEAR_BAND is re-exported for test_ch_vn_spring_hook_drawing (the bracket
# side's millimetre .XX row); the lever's own plate band is
# COEFFICIENT_T_DEVIATIONS.
from magnifying_bracket_joint_layout import LINEAR_BAND as LINEAR_BAND
from sm_summing_lever_cut_spec import (
    KNIFE_INSERT_BAR_DIA,
    KNIFE_RIDGES_IN_LINE,
    KNIFE_SHANK_CLEARANCE,
    KNIFE_SLOT_END_R_MAX,
    KNIFE_SLOT_FLOOR_DEPTH_REF,
    MILLED_CORNER_COUNT,
    RIDGE_ABOVE_C,
    RIDGE_ABOVE_C_PLACES,
)
from sm_summing_lever_spec import COEFFICIENT_T, COEFFICIENT_T_DEVIATIONS, CYL_DIA, HOLE_SPEC
from sm_summing_lever_spec import DRAWING_PRECISION as _LEVER_PRECISION

# Marked-dimension contract. build_sm_summing_lever marks these.
# Sizes every cast contour: coefficient plate, counter-web side radius,
# positive rib profile, boss, and trunnion envelope/length/knife-edge radius.
# The title block governs inside-corner R.040 MAX; modelled rib blends remain
# native controls. The twelve corners a 1/4 in cutter leaves print one local
# limit on a web-to-boss corner (sm_summing_lever_cut_spec.MILLED_CORNER_R).
# Detail E sizes the +Z knife-insert slot (both are one cut) from a hidden
# reference sketch.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "PlateProfile": {"PlateWidth", "PlateThickness"},
    "CoefficientsPlate": {"PlateLength"},
    "CylinderReference": {"CylinderDia"},
    "SummationAnchorProfile": {"AnchorOuterDia"},
    "SummationAnchor": {"AnchorHeight"},
    "SummationPlateProfile": {"SummationArcRadius"},
    "WebBossCornerFillets": {"MilledCornerRadius"},
    "SummationPlate": {"WebThickness"},
    "EdgeRibFrontProfile": {"EdgeRibFrontArcR", "RibReach"},
    "EdgeRibFront": {"EdgeRibThickness"},
    "MiddleRibProfile": {"MiddleRibCounterAngle"},
    "KnifeStubReference": {"KnifeStubLength"},
    "KnifeRidgeFillet": {"KnifeRidgeRadius"},
    "KnifeEnvelopeReference": {
        "HexWidth",
        "HexHeight",
        "RidgeFromLeft",
        "RidgeFromRight",
        "FlankToSide",
        "LowerFlankToSide",
    },
    "KnifeSlotReference": {"KnifeSlotLength", "KnifeShankLength", "KnifeSlotWidth"},
    # VIEW F: each ridge from its slot's plate-side wall, the shank's bonded
    # face (necessity N-03), and above datum C, the seated insert's
    # controlling height (Codjiflo #4123 round 3); the floor is cut to suit.
    "KnifeWallReference": {"RidgeFromWall", "RidgeAboveC"},
    # VIEW G: the R.60 rib crest above datum C, the plate's tie to the
    # cylinder (Codjiflo #4123 round 4).
    "PlateTopReference": {"CrestAboveC"},
}

# Model-owned text the part writes onto its own dimensions (prefix compartment).
# The summation web's two sides share one radius; both trunnions one length,
# one knife-edge radius and one hexagon (Detail D shows the -Z one), whose two
# upper flanks each make the one flank-to-side angle.  A radial prefix
# replaces the native R, so a radius prefix carries its own; the width's
# opening parenthesis marks it a reference (its suffix closes it).
# Keep per-stub prefixes on one line: multiline values disappear when the
# existing SEE NOTE callout is added. EACH STUB is one feature on each;
# 2X PER STUB is the two upper flank angles on each hexagon.
DIMENSION_PREFIXES: dict[tuple[str, str], str] = {
    ("EdgeRibFront", "EdgeRibThickness"): "3X ",
    ("EdgeRibFrontProfile", "RibReach"): "3X ",
    ("EdgeRibFrontProfile", "EdgeRibFrontArcR"): "3X R",
    ("MiddleRibProfile", "MiddleRibCounterAngle"): "2X ",
    ("SummationPlateProfile", "SummationArcRadius"): "2X R",
    ("KnifeStubReference", "KnifeStubLength"): "2X ",
    ("KnifeRidgeFillet", "KnifeRidgeRadius"): "EACH STUB R",
    ("KnifeEnvelopeReference", "HexWidth"): "EACH STUB (",
    ("KnifeEnvelopeReference", "HexHeight"): "EACH STUB ",
    ("KnifeEnvelopeReference", "RidgeFromLeft"): "EACH STUB ",
    ("KnifeEnvelopeReference", "RidgeFromRight"): "EACH STUB ",
    ("KnifeEnvelopeReference", "FlankToSide"): "2X PER STUB ",
    ("KnifeEnvelopeReference", "LowerFlankToSide"): "2X PER STUB ",
    # A linear dimension across the plan's cylinder band prints no Ø itself.
    ("CylinderReference", "CylinderDia"): "<MOD-DIAM>",
    # The local corner limit's count, on the one corner that carries it.
    ("WebBossCornerFillets", "MilledCornerRadius"): f"{MILLED_CORNER_COUNT}X R",
    # Detail E shows the +Z slot; the -Z one is the same cut.
    ("KnifeSlotReference", "KnifeSlotLength"): "2X ",
    ("KnifeSlotReference", "KnifeSlotWidth"): "2X ",
    ("KnifeSlotReference", "KnifeShankLength"): "2X ",
    ("KnifeWallReference", "RidgeFromWall"): "EACH STUB ",
}

# The pivot cylinder's diameter is sized in the plan, across the band its
# two lines draw (machinist review r10: in the end views the R15.24 rib
# outline hides it, so the old Ø25.40 leader landed on a rib slant).
# Both plates merge with the cylinder, so no silhouette sizes it there: a
# hidden Top-plane reference line spans the diameter at this world Z, between
# the mid rib and the +Z end rib, where the dimension prints.  The line lies
# under the dimension line, which prints 2.8 sheet mm below its text (farm r11
# 2026-10-16: at Z 40, under the text, the line printed as a stray dashed
# line over the Ø25.40, machinist review r11).
CYLINDER_REFERENCE_Z = 45.6

KNIFE_MOUNT_NUMBER = "MHA-SM-02"  # sm-knife-mount: the knife-edge seat
BRACKET_NUMBER = "MHA-MG-01"  # mg-magnifying-bracket

# Drawing-side callout text keyed on parametric dimension name (fan-out #2223,
# rules 4, 7, 26): locations/sizes carry value and band only, 3X prefixes
# replace prose labels, and every callout sits below its value.
# AnchorOuterDia notes where the summation-web side arcs run (boss quadrants
# to axis A at plate ends, owner RV-03) since the arc radius has no room for
# text. Receiver coordinates share the bracket tap callout's mate (rule 7).
# RidgeFromLeft/RidgeFromRight, FlankToSide, and HexHeight hold the knife edge
# for worst-case free rock (build_sm_summing_assembly.KNIFE_FREE_ROCK_WORST_DEG,
# code review C09) and link note 1 once (rule 4). Detail D shows the knife
# envelope, ridge round, and datum A at 10:1. Each stub is the hex end of an
# insert (owner ruling 2026-12-02, Q29 P; its material is the title block's):
# note 2 gives the insert's stock with its hex and square shank centred on
# the bar, the floor's depth below the cylinder's axis as a reference aim for
# VIEW F's controlling .064 above C, its bonded fit (drawing-guidelines rule
# 23: grade, clearance, degrease, apply to the shank, how it is held while it
# cures and for how long) and the two ridges' in-line check after the cure
# (sm_summing_lever_spec.KNIFE_STUB_RIDGE_OFFSET_MAX), in four lines with note
# 1 (rule 7). The ridge's place on the shank and the slot's sizes are views'.
KNIFE_SEAT_NOTE = 1
KNIFE_SEAT_NOTE_LINK = f"SEE NOTE {KNIFE_SEAT_NOTE}"
INSERT_NOTE = 2
INSERT_NOTE_LINK = f"SEE NOTE {INSERT_NOTE}"
SLOT_DETAIL_LETTER = "E"


def _inch(mm: float, places: int) -> str:
    """A printed inch value, ``.004`` / ``1.19``: no leading zero."""
    text = f"{mm / 25.4:.{places}f}"
    return text[1:] if text.startswith("0.") else text


# Each insert's stub-to-shoulder root: the 1/4 in end mill's radius left
# there, a local limit over the title block's R.040 MAX (the stub's sides
# are .40 deep, past a smaller cutter's reach). Printed under the stub length.
KNIFE_STUB_ROOT_R_MAX = 0.13 * 25.4

_CLEARANCE = "-".join(_inch(value, 3) for value in KNIFE_SHANK_CLEARANCE)
_FLOOR_REF = "-".join(_inch(value, 2) for value in KNIFE_SLOT_FLOOR_DEPTH_REF)
# The cylinder's axis as the sheet names it: datum A is the knife ridges'.
_CYL_AXIS = f"Ø{_inch(CYL_DIA, _LEVER_PRECISION['CylinderReference']['CylinderDia'])} AXIS"
# Note 2 permits the built-up lever (export_features: construction).
BUILT_UP_PERMISSION_NOTE = "\n".join(
    (
        f"{INSERT_NOTE}. 2X KNIFE INSERT, {_inch(KNIFE_INSERT_BAR_DIA, 3)} BAR, HEX AND SQUARE"
        f" SHANK CENTRED; FLOOR {_FLOOR_REF} REF",
        f"   BELOW {_CYL_AXIS}, CUT FOR RIDGE {_inch(RIDGE_ABOVE_C, RIDGE_ABOVE_C_PLACES)}"
        f" ABOVE C; SHANK {_CLEARANCE} UNDER SLOT;",
        "   DEGREASE, LOCTITE 638 ON SHANK, CLAMP SEATED 24 H; RIDGES IN LINE"
        f" {_inch(KNIFE_RIDGES_IN_LINE, 3)}.",
    )
)
DRAWING_NOTES = "\n".join(
    (f"{KNIFE_SEAT_NOTE}. KNIFE-EDGE SEAT IN {KNIFE_MOUNT_NUMBER}", BUILT_UP_PERMISSION_NOTE)
)
DIMENSION_CALLOUTS_BELOW: dict[str, str] = {
    "RidgeFromLeft": KNIFE_SEAT_NOTE_LINK,
    "RidgeFromRight": KNIFE_SEAT_NOTE_LINK,
    "FlankToSide": KNIFE_SEAT_NOTE_LINK,
    "HexHeight": KNIFE_SEAT_NOTE_LINK,
    "AnchorOuterDia": "WEB ARCS RUN\nFROM QUADRANTS\nTO AXIS A AT ENDS",
    # Note 2's flag stands once in detail E, on the width (rule 4).
    "KnifeShankLength": "SHANK",
    "KnifeSlotWidth": f"END CORNERS R{_inch(KNIFE_SLOT_END_R_MAX, 2)} MAX\n{INSERT_NOTE_LINK}",
    "KnifeStubLength": f"ROOT R{_inch(KNIFE_STUB_ROOT_R_MAX, 2)} MAX",
}
# VIEW F's ridge above datum C stands in the sheet's right-hand lane, which
# holds only a four-character row beside the frame: its count prints above
# the value (both stubs).
DIMENSION_CALLOUTS_ABOVE: dict[str, str] = {"RidgeAboveC": "2X"}

# Blind taps for the magnifying bracket, spotted through its holes at assembly
# (owner ruling 2026-11-08, #2144 item 11.1, Pedro; MHA-SM-00): stations print
# REF (build_sm_summing_lever._receiver_coordinate_dimensions) and the native
# callout owns pilot and full-thread depths.
BRACKET_TAP_CALLOUT_PROCESS = f"SPOT THRU {BRACKET_NUMBER} AT ASSEMBLY\n"

# Decimal places (#290).
# Spring pattern BASIC row X, start Z, and pitch (1.5689 / .2914 / .3000) print
# at 4 places (< .00005 in) from the hidden SpringRowCoordinates sketch (which
# owns BASIC type, places, and 19X count). Boss-top (.24) and 3.00 anchor X/Z
# use document .XX; the knife ridge's .064 above C prints at the model's .XXX
# (both inside sm_summing_lever_profile.PLATE_TOP_Y_ALLOWANCE).
BASIC_PLACES = 4
SPRING_ROW_LOCATORS = ("SpringRowX", "SpringStartZ", "SpringPitch")
# Hole Wizard drill diameters print .XXX (#36 = .107, #25 = .150). THRU ALL
# taps use <hw-thrutapdrldia>; blind bracket taps use <hw-tapdrldia> and both
# depth variables. Written explicitly by the drawing since callouts do not
# inherit part precision (declared exception RV-04 in sm-summing-lever.yaml).
SPRING_TAP_PRECISION = {"hw-thrutapdrldia": 3}
COUNTER_TAP_PRECISION = {"hw-thrutapdrldia": 3}
# Blind bracket tap drill depth prints .XX (rule 3); drill Ø and full-thread
# MIN keep 3 places.
BRACKET_TAP_PRECISION = {
    "hw-tapdrldia": 3,
    "hw-tapdrldepth": 2,
    "hw-threaddepth": 3,
}
# Receiver stations (1.120 / .581 / .128, REF) sit on the .001 grid
# (magnifying_bracket_joint_layout).
RECEIVER_COORDINATE_PLACES = 3

# Joint proofs (drawing-guidelines rules 18 and 20).
# The plate's worst-case thickness at its printed .XX limit, less 1.5
# incomplete threads, must retain at least 1.5D of full #6-32 thread.
if HOLE_SPEC.size != "#6-32":
    raise AssertionError(
        f"spring-anchor engagement assumes #6-32, not {HOLE_SPEC.size}"
    )
SPRING_TAP_MAJOR_DIA = 0.138 * 25.4
SPRING_TAP_PITCH = 25.4 / 32.0
SPRING_TAP_ENGAGEMENT_MIN = (
    COEFFICIENT_T + COEFFICIENT_T_DEVIATIONS[0] - 1.5 * SPRING_TAP_PITCH
)
if SPRING_TAP_ENGAGEMENT_MIN < 1.5 * SPRING_TAP_MAJOR_DIA:
    raise AssertionError(
        f"20X {HOLE_SPEC.size} keeps {SPRING_TAP_ENGAGEMENT_MIN:.3f} of full "
        f"thread, under 1.5D"
    )
# The full thread the plate leaves prints under the 20X callout, floored to
# .XX: the plate's thickness is on VIEW F (sheet 2), and machinist review
# round 3 (farm run 20261107T121714736Z, r1) read VIEW G's .20 counter web
# as the plate and called the taps short of 1.5D.
SPRING_TAP_CALLOUT_BELOW = (
    f"FULL THREAD {math.floor(SPRING_TAP_ENGAGEMENT_MIN / 25.4 * 100.0) / 100.0:.2f} MIN"
).replace(" 0.", " .")

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:4"
# Sheet 2 looks from +X/-Y/-Z: the existing pictorial shows the coefficient
# backing from below and the receiver end, instead of repeating the top view.
RECEIVER_ISOMETRIC_OCTANT = (1, -1, -1)
RECEIVER_ISOMETRIC_VIEW_NOTE = "UNDERSIDE ISOMETRIC VIEW SCALE 1:4"
# Sheet 2's view looks at the -Z end face (the bracket receiver): sheet 1's
# plan carries a lettered viewing arrow onto that face, and the view is
# named by the letter (machinist review r10 read "BACK VIEW" as looking from
# below). A and B are datums; D is the complete knife detail. The view is
# SolidWorks' Back view, +Y up; projected from the plan's arrow it would keep
# the plan's X (boss left) with +Y towards the plan, so it is the projection
# turned half a turn and says so (machinist review bdc033f13: boss on the
# right against the front view and VIEW G).  Drawn as projected, every
# sheet-2 dimension and callout would have to be re-placed upside down.
BACK_VIEW_LETTER = "F"
BACK_VIEW_NOTE = f"VIEW {BACK_VIEW_LETTER} SCALE 1:1 ROTATED 180°"
# Sheet 1's end profile looks at the +Z end face (datum B) but stands above
# the plan, out of third-angle order (machinist review r15 read it as the
# -Z end, so as VIEW F's mirror missing its taps): it is a removed view too,
# named by a letter arrow onto the +Z end.
FRONT_VIEW_LETTER = "G"
# A removed view at the sheet's scale: its letter only (rule 9).
FRONT_VIEW_NOTE = f"VIEW {FRONT_VIEW_LETTER}"

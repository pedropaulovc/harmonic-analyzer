r"""Pure-data contract for the pen hanger: geometry, fit and drawing.

PURE DATA, no SolidWorks/COM imports.  ``build_pn_pen_hanger`` models this
geometry and applies the bands and places below to its model dimensions;
``draw_pn_pen_hanger`` keeps exactly ``DRAWING_DIMENSIONS`` across its
per-view keep maps; ``build_pn_pen_assembly`` places the part at
``HANGER_POS`` and checks the rod's travel against ``GUIDE_SPAN_Y``.

Owner ruling 2026-11-29 (operation video 4/4 at 9:30):
- The two slotted rod guides are ONE single bent U-shaped sheet-metal bracket
  (.063 in ultra-formable C260 brass sheet, R.06 inside 90 deg bends) bonded
  face-to-face onto the front of the full-length 1/8 in 1018 CF steel strap
  with Loctite 638; both slots are cut in line after the 24 h cure.
- Top attachment to MHA-MG-08 uses 2x front-driven MHA-SH-VN-52 (#4-40 x 3/8
  fillister screws) through 2x #4 free-fit (#29) clearance holes plus 2x
  vertically stacked MHA-PN-08 (1/16 x .37 drill-rod alignment pins) through
  2x #52 holes match-drilled at assembly.

Frame: origin at the strap's top edge on the rod line's x, on the wheel bar's
front face (z = 0).  The part is authored MACHINE-handed and placed IDENTITY,
so local axes are machine axes: the strap occupies y -162.052..0, z -3.175..0;
the rod axis is local (0, ., ``ROD_AXIS_Z``).  The rod line itself
(``_recording_geometry.PEN_ROD_X`` / ``PEN_Z_MID``) is never restated here.
"""

from __future__ import annotations

import math

import _config
from _hole_spec import HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_radius_mm,
    printed_band_mm,
    printed_deviations,
)
from _column_clamp_interface import BAR_DEPTH
from mg_wheel_bar_geom import (
    BAR_FRONT_Z,
    BAR_TOP_ABOVE_ROW,
    HANGER_PIN_DROPS,
    HANGER_PIN_MACHINE_X,
    HANGER_SCREW_MACHINE_X,
    HANGER_SCREW_PITCH,
    WHEEL_BAR_Y,
)
from _recording_geometry import PEN_ROD_X, PEN_Z_MID
from _paper_drive_placement import PLATEN_BOTTOM_Y
from pd_platen_spec import PLATE_HEIGHT as PLATEN_HEIGHT
from pn_pen_rod_spec import ROD_SECTION, SECTION_BAND as ROD_SECTION_BAND
from sh_vn_fillister_screw_90280a108_spec import (
    HEAD_DIA as HANGER_SCREW_HEAD_DIA,
    SHANK_DIA as HANGER_SCREW_DIA,
    SHANK_LEN as HANGER_SCREW_LEN,
)


PEN_ROD_NUMBER = _config.parts("pn-pen-rod")["number"]
BAR_NUMBER = _config.parts("mg-wheel-bar")["number"]
PIN_NUMBER = _config.parts("pn-pen-hanger-pin")["number"]
# The registry row's drawing_unit (in) is this sheet's unit.
UNIT = drawing_unit("parts/pn-pen-hanger", _config.parts("pn-pen-hanger"))

# --- Placement: the strap top is flush with the bar top, its back face seats
# on the bar front face, local x = 0 sits on the rod line's x so the slots
# centre on local x 0. ---
HANGER_POS = (PEN_ROD_X, round(WHEEL_BAR_Y + BAR_TOP_ABOVE_ROW, 6), BAR_FRONT_Z)
ROD_AXIS_Z = round(PEN_Z_MID - BAR_FRONT_Z, 6)  # local z of the rod line

# --- Strap: tapered 1/8 x 1-1/2 in 1018 CF flat (stock.1018-flat-1-8x1-1-2,
# on hand; ASTM A108 / OnlineMetals cold-finish rectangle bar thickness band
# +/-.003 in).  Top spans (-0.46, +0.30) in = .76 in wide to carry the two
# #4-40 screw holes (.400 pitch) and two #52 alignment pin holes with >= .080
# walls while staying inside the wheel bar's free -X end (at -0.4645 in).
# Foot is .48 in wide (+/-.24 in), flush with both sides of the bent U-guide. ---
FLAT_BAR_T = 3.175  # .125, 1/8
FLAT_BAR_WIDTH = 38.1  # 1.5, 1-1/2
FLAT_BAR_T_RANGE = (
    round((0.125 - 0.003) * 25.4, 6),
    round((0.125 + 0.003) * 25.4, 6),
)
STRAP_T = FLAT_BAR_T
STRAP_Z = (-STRAP_T, 0.0)
STRAP_T_STOCK_RANGE = FLAT_BAR_T_RANGE
STRAP_T_STOCK_BAND = (
    round(STRAP_T_STOCK_RANGE[1] - STRAP_T, 6),
    round(STRAP_T_STOCK_RANGE[0] - STRAP_T, 6),
)  # (upper, lower) about the .125 nominal: +/-.003
if not (STRAP_T_STOCK_BAND[1] < 0.0 < STRAP_T_STOCK_BAND[0]):
    raise AssertionError("the strap stock band no longer brackets its bar")
STRAP_TOP_X = (round(-0.46 * 25.4, 6), round(0.30 * 25.4, 6))  # .76 wide at bar
STRAP_BOT_X = (-6.096, 6.096)  # .48 wide at foot, centred on the rod
STRAP_TOP_WIDTH = round(STRAP_TOP_X[1] - STRAP_TOP_X[0], 6)  # .76
STRAP_BOT_WIDTH = round(STRAP_BOT_X[1] - STRAP_BOT_X[0], 6)  # .48
STRAP_TAPER_LEFT_DX = round(STRAP_BOT_X[0] - STRAP_TOP_X[0], 6)  # .22
# 6.38 below the bar top: backs the entire vertical web of the U-guide bracket
# (lower flange bottom flush with strap foot) and stops >= 2 mm above the
# platen top while keeping GUIDE_ENGAGE_MARGIN above the pen carriage at top
# travel.
STRAP_RISE = 162.052  # 6.38
STRAP_BOT_Y = -STRAP_RISE
STRAP_OUTLINE = (
    (STRAP_TOP_X[1], 0.0),
    (STRAP_TOP_X[0], 0.0),
    (STRAP_BOT_X[0], STRAP_BOT_Y),
    (STRAP_BOT_X[1], STRAP_BOT_Y),
)  # counter-clockwise from top-right (+X) corner
PLATEN_TOP_CLEARANCE_MIN = 2.0
PLATEN_TOP_CLEARANCE = HANGER_POS[1] + STRAP_BOT_Y - (PLATEN_BOTTOM_Y + PLATEN_HEIGHT)
if PLATEN_TOP_CLEARANCE < PLATEN_TOP_CLEARANCE_MIN:
    raise AssertionError(
        f"hanger foot {PLATEN_TOP_CLEARANCE:.3f} above the platen top "
        f"(< {PLATEN_TOP_CLEARANCE_MIN})"
    )

# --- One-piece bent U-guide bracket: .063 in ultra-formable C260 brass sheet
# (stock.c260-sheet-063-6x6, McMaster 8956K455, on hand; ASTM B248 thickness
# tolerance +/-.003 in), bent 90 deg (R.06 inside bend radius) and bonded
# face-to-face onto the strap front with LOCTITE 638 (owner ruling 2026-11-29).
# Both slots are cut in line through the upper and lower flanges after the
# 24 h cure. ---
GUIDE_SHEET_T = round(0.063 * 25.4, 6)  # 1.6002 mm (.063 in)
GUIDE_SHEET_T_RANGE = (
    round((0.063 - 0.003) * 25.4, 6),
    round((0.063 + 0.003) * 25.4, 6),
)
if not GUIDE_SHEET_T_RANGE[0] < GUIDE_SHEET_T < GUIDE_SHEET_T_RANGE[1]:
    raise AssertionError("the U-guide sheet stock band no longer brackets its sheet")
GUIDE_BEND_R_IN = round(0.06 * 25.4, 6)  # 1.524 mm (R.06 inside bend radius)
GUIDE_BEND_R_OUT = round(GUIDE_BEND_R_IN + GUIDE_SHEET_T, 6)  # 3.1242 mm
UPPER_PLATE_DROP = 119.126  # 4.69 (top of upper flange below strap top)
GUIDE_OUTER_SPAN = round(STRAP_RISE - UPPER_PLATE_DROP, 6)  # 42.926 mm (1.69 in)
GUIDE_PLATE_YS = (
    STRAP_BOT_Y,
    round(-(UPPER_PLATE_DROP + GUIDE_SHEET_T), 6),
)  # bottom faces of lower and upper flanges
GUIDE_PITCH = round(GUIDE_PLATE_YS[1] - GUIDE_PLATE_YS[0], 6)
GUIDE_WEB_FLAT_LEN = round(GUIDE_OUTER_SPAN - 2.0 * GUIDE_BEND_R_OUT, 6)
if GUIDE_WEB_FLAT_LEN <= 0.0:
    raise AssertionError("U-guide bends overlap with no flat web left to bond")
GUIDE_PLATE_WIDTH = 12.192  # .48
if not math.isclose(STRAP_BOT_WIDTH, GUIDE_PLATE_WIDTH):
    raise AssertionError(
        "the U-guide lower flange is no longer flush with both foot corners"
    )
if max(STRAP_TOP_WIDTH, GUIDE_PLATE_WIDTH) > FLAT_BAR_WIDTH:
    raise AssertionError("the strap or U-guide no longer fits across the 1-1/2 bar")
# Verify the .48 U-guide sits completely inside the tapered strap at the upper
# flange top (zero overhang: no lateral overhang dimension needed).
_UPPER_T = UPPER_PLATE_DROP / STRAP_RISE
_STRAP_X_AT_UPPER = (
    STRAP_TOP_X[0] + (STRAP_BOT_X[0] - STRAP_TOP_X[0]) * _UPPER_T,
    STRAP_TOP_X[1] + (STRAP_BOT_X[1] - STRAP_TOP_X[1]) * _UPPER_T,
)
if not (
    _STRAP_X_AT_UPPER[0] <= -GUIDE_PLATE_WIDTH / 2.0
    and GUIDE_PLATE_WIDTH / 2.0 <= _STRAP_X_AT_UPPER[1]
):
    raise AssertionError("the U-guide overhangs the tapered strap at the upper flange")
GUIDE_SPAN_Y = (
    round(HANGER_POS[1] + STRAP_BOT_Y, 6),
    round(HANGER_POS[1] - UPPER_PLATE_DROP, 6),
)  # machine y: lower-flange bottom .. upper-flange top
# The rod's square section must pass both flanges by this much at both travel
# extremes (pn_pen_carriage_geom; asserted by the hanger test and pen assembly).
GUIDE_ENGAGE_MARGIN = 3.0

# --- Slot: the rod's only lateral guide.  Width on the rod, bottom just behind
# the rod's back face, the flange front arms past the rod's front face. ---
SLOT_WIDTH = 5.1054  # (.201) REF, the traveler's two passes
SLOT_FIT_FEELER = 0.1778  # .007 MAX clearance on MHA-PN-04
PLATE_REACH = 24.638  # .97 (strap front to flange free ends)
SLOT_DEPTH = 10.668  # .42 (from flange free ends)
PLATE_FRONT_Z = round(STRAP_Z[0] - PLATE_REACH, 6)
SLOT_BOTTOM_Z = round(PLATE_FRONT_Z + SLOT_DEPTH, 6)
SLOT_BOTTOM = -SLOT_BOTTOM_Z  # from strap back face
# Inside bend tangency z on the flanges: must sit behind SLOT_BOTTOM_Z so the
# slots cut into the flat flanges clear of the 90 deg bend fillets.
GUIDE_BEND_TANGENT_Z = round(STRAP_Z[0] - GUIDE_BEND_R_OUT, 6)
if GUIDE_BEND_TANGENT_Z <= SLOT_BOTTOM_Z:
    raise AssertionError("guide slots encroach on the U-guide 90 deg bends")
SLOT_BOTTOM_GAP = round(SLOT_BOTTOM_Z - (ROD_AXIS_Z + ROD_SECTION / 2.0), 6)
GUIDE_NOSE = round(ROD_AXIS_Z - PLATE_FRONT_Z, 6)
SLOT_CORNER_R = 2.032  # .08
SLOT_CORNER_R_BAND = (0.0, -SLOT_CORNER_R)  # (upper, lower)
SLOT_CORNER_R_TOL_TYPE = 6  # swTolType_e.swTolMAX: prints "2X R.08 MAX"
ARM_WIDTH = (GUIDE_PLATE_WIDTH - SLOT_WIDTH) / 2.0  # .14

_ROD_MAX = ROD_SECTION + ROD_SECTION_BAND[0]
_ROD_MIN = ROD_SECTION + ROD_SECTION_BAND[1]
SLOT_CLEARANCE = (0.0, SLOT_FIT_FEELER)
SLOT_WIDTH_LIMITS = (_ROD_MAX, _ROD_MIN + SLOT_FIT_FEELER)
SLOT_WIDTH_ACCEPTED_MAX = _ROD_MAX + SLOT_FIT_FEELER
if not SLOT_WIDTH_LIMITS[0] < SLOT_WIDTH < SLOT_WIDTH_LIMITS[1]:
    raise AssertionError("the slot's REF width does not fit every stock rod")
# Worst lean of the rod between the two flanges' outer faces (1.69 in span).
GUIDE_TILT_MAX = math.atan(SLOT_CLEARANCE[1] / GUIDE_OUTER_SPAN)
if math.degrees(GUIDE_TILT_MAX) > 0.25:
    raise AssertionError("guide slots let the pen rod lean over 0.25 deg")
_XX_BAND = printed_band_mm(2, unit=UNIT)
SLOT_BOTTOM_GAP_MIN = SLOT_BOTTOM_GAP - 2.0 * _XX_BAND - STRAP_T_STOCK_BAND[0]
if SLOT_BOTTOM_GAP_MIN <= 0.0:
    raise AssertionError("guide slot bottom can bear on the pen rod")
SLOT_CORNER_R_MAX = SLOT_CORNER_R
if SLOT_BOTTOM_GAP_MIN < SLOT_CORNER_R_MAX:
    raise AssertionError(
        "guide slot corner fillets can bear on the pen rod's back corners"
    )
if 2.0 * SLOT_CORNER_R >= SLOT_WIDTH or SLOT_CORNER_R >= SLOT_DEPTH:
    raise AssertionError("guide slot corner radius does not fit the slot")
GUIDE_ARM_COVER_MIN = GUIDE_NOSE - _ROD_MAX / 2.0 - _XX_BAND + STRAP_T_STOCK_BAND[1]
if GUIDE_ARM_COVER_MIN <= 0.0:
    raise AssertionError("guide flange arms can stop short of the rod's front face")
# Developed flat length of the U-guide blank (neutral axis K = 0.40 for C260
# brass at R/t ~= 1.0): 2 flat flanges + flat web + 2 bend allowances.
GUIDE_BEND_K = 0.40
GUIDE_FLAT_FLANGE_LEN = round(PLATE_REACH - GUIDE_BEND_R_OUT, 6)
GUIDE_BEND_ALLOWANCE = (math.pi / 2.0) * (GUIDE_BEND_R_IN + GUIDE_BEND_K * GUIDE_SHEET_T)
GUIDE_DEVELOPED_LEN = round(
    2.0 * GUIDE_FLAT_FLANGE_LEN + GUIDE_WEB_FLAT_LEN + 2.0 * GUIDE_BEND_ALLOWANCE, 6
)

# --- Top attachment to MHA-MG-08 (owner ruling 2026-11-29, video 4/4 at 9:30):
# 2x #29 (Ø.136, free-fit #4 clearance) through holes for front-driven
# MHA-SH-VN-52 (#4-40 x 3/8 fillister screws) threading into MHA-MG-08, plus
# 2x #52 (Ø.0635) through holes match-drilled 1/16 with MHA-MG-08 at assembly
# and opened to #52 for slip fit on 2x MHA-PN-08 (1/16 x .37 drill-rod pins). ---
SCREW_HOLE_SPEC = HoleSpec("drilled_number", "#29")
SCREW_HOLE_DIA = blind_cut_dia_mm(SCREW_HOLE_SPEC)
if SCREW_HOLE_DIA <= HANGER_SCREW_DIA:
    raise AssertionError("hanger screw hole does not clear the #4-40 thread")
SCREW_Y = round(WHEEL_BAR_Y - HANGER_POS[1], 6)  # -5.0 mm
SCREW_HOLES_XY: tuple[tuple[float, float], tuple[float, float]] = tuple(
    (round(mx - HANGER_POS[0], 6), SCREW_Y) for mx in HANGER_SCREW_MACHINE_X
)
# Baseline screw stations from the strap's +X top corner (.179 and .579 in, .XXX).
SCREW_FROM_PLUS_X_CORNER: tuple[float, float] = (
    round(STRAP_TOP_X[1] - SCREW_HOLES_XY[1][0], 6),  # .1795 in (Screw 2, +X)
    round(STRAP_TOP_X[1] - SCREW_HOLES_XY[0][0], 6),  # .5795 in (Screw 1, -X)
)
SCREW_PITCH = HANGER_SCREW_PITCH  # 10.16 mm (.400 in)
if not math.isclose(SCREW_FROM_PLUS_X_CORNER[1] - SCREW_FROM_PLUS_X_CORNER[0], SCREW_PITCH):
    raise AssertionError("screw hole stations do not match mg_wheel_bar_geom pitch")

# Alignment pin holes (2x vertically stacked on the screw midpoint, CNC-drilled
# 1/16 pilot thru on MHA-PN-02 at .379/.125/.295 +/-.005 so the strap acts as
# the match-drill guide for MHA-MG-08 at assembly, then opened to #52 slip fit
# on 1/16 drill rod MHA-PN-08).
PIN_PILOT_DRILL = "1/16"
PIN_PILOT_DIA = round(25.4 / 16.0, 6)  # 1.5875 mm (.0625 in)
PIN_HOLE_DRILL = "#52"
PIN_HOLE_DIA = round(0.0635 * 25.4, 6)  # 1.6129 mm
PIN_X = round(HANGER_PIN_MACHINE_X - HANGER_POS[0], 6)  # -2.0186 mm
PIN_FROM_PLUS_X_CORNER = round(STRAP_TOP_X[1] - PIN_X, 6)  # 9.6386 mm (.3795 in)
PIN_DROPS = HANGER_PIN_DROPS  # (.125, .295 in)
PIN_HOLES_XY: tuple[tuple[float, float], tuple[float, float]] = tuple(
    (PIN_X, round(-drop, 6)) for drop in PIN_DROPS
)

# Full-form thread engagement of #4-40 x 3/8 screw in MHA-MG-08 through the
# thickest strap, charging ASME B18.6.3 screw length minus tolerance (-0.02 in),
# 1.5P incomplete tip threads (40 TPI), and the bar's R.010 entry edge break:
# must stay >= 1.5D (rule 18) and never protrude past the back of the bar.
_SCREW_LEN_MINUS_TOL = 0.02 * 25.4  # ASME B18.6.3 machine screw <= 1/2 in
_SCREW_TIP_INCOMPLETE = 1.5 * (25.4 / 40.0)  # 1.5 pitches on #4-40 tip
_BAR_ENTRY_BREAK = edge_break_radius_mm(unit=UNIT)
HANGER_THREAD_ENGAGEMENT_MIN = (
    HANGER_SCREW_LEN
    - _SCREW_LEN_MINUS_TOL
    - STRAP_T_STOCK_RANGE[1]
    - _SCREW_TIP_INCOMPLETE
    - _BAR_ENTRY_BREAK
)
if HANGER_THREAD_ENGAGEMENT_MIN < 1.5 * HANGER_SCREW_DIA:
    raise AssertionError("hanger screw thread engagement falls below 1.5D")
if HANGER_SCREW_LEN - STRAP_T_STOCK_RANGE[0] > BAR_DEPTH:
    raise AssertionError("hanger screw protrudes past the back of the wheel bar")

# Fillister head bearing radial width over max drilled #29 hole (head must
# stay larger than the max clearance hole so it seats on the strap front).
_SCREW_DIA_MAX = SCREW_HOLE_DIA + drilled_oversize_mm(unit=UNIT)
SCREW_HEAD_BEARING_MIN = (HANGER_SCREW_HEAD_DIA - _SCREW_DIA_MAX) / 2.0
if SCREW_HEAD_BEARING_MIN <= 0.0:
    raise AssertionError("fillister head pulls into the max drilled #29 hole")

# Fixed-fastener baseline stack check: independent baseline .XXX (+/-.005)
# stations on both MHA-MG-08 (.185, .585) and MHA-PN-02 (.179, .579) give
# worst pitch mismatch 4 * .005 = .020 in -> .010 in per screw < .0120 in
# radial clearance (#29 over #4-40 basic major .112).
_XXX_BAND = printed_band_mm(3, unit=UNIT)
SCREW_RADIAL_CLEARANCE = (SCREW_HOLE_DIA - HANGER_SCREW_DIA) / 2.0
if SCREW_RADIAL_CLEARANCE <= 2.0 * _XXX_BAND:
    raise AssertionError("screw hole clearance does not absorb baseline .XXX pitch stack")


def _edge_distance(
    point: tuple[float, float],
    start: tuple[float, float],
    end: tuple[float, float],
) -> float:
    """Signed distance from ``point`` to one outline edge (+ inside)."""
    (x1, y1), (x2, y2) = start, end
    px, py = point
    return ((x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)) / math.hypot(
        x2 - x1, y2 - y1
    )


def _min_edge_distance(point: tuple[float, float]) -> float:
    return min(
        _edge_distance(point, a, b)
        for a, b in zip(STRAP_OUTLINE, STRAP_OUTLINE[1:] + STRAP_OUTLINE[:1])
    )


SCREW_HOLE_EDGE_DISTANCES = tuple(_min_edge_distance(pt) for pt in SCREW_HOLES_XY)
PIN_HOLE_EDGE_DISTANCES = tuple(_min_edge_distance(pt) for pt in PIN_HOLES_XY)
if HANGER_SCREW_HEAD_DIA / 2.0 >= min(SCREW_HOLE_EDGE_DISTANCES):
    raise AssertionError("hanger fillister head overhangs the strap edge")

# --- Marked-dimension contract: feature -> parametric dimension NAMES the
# print shows.
# - Front (*Back, 1:1): StrapProfile (StrapTopRun, StrapTaperDx, StrapRise,
#   StrapBotWidth).
# - Right side (*Left, 1:1): UGuideProfile (UpperPlateDrop, PlateReach).
# - Detail B (3:1, top mounting pattern): HolePatternReference (ScrewX1,
#   ScrewX2, ScrewY, PinX, Pin1Y, Pin2Y), PinHolesProfile (PinHoleDia).
# - Detail C (2:1, upper U-bend): UGuideProfile (PlateThick, GuideBendRIn).
# - Section A-A (2:1, upper flange slot): Strap (StrapThick), UGuide
#   (PlateWidth), GuideSlotsProfile (SlotWidth, SlotDepth, ArmWidth),
#   UpperSlotCorner (SlotCornerR). ---
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "StrapProfile": {"StrapTopRun", "StrapTaperDx", "StrapRise", "StrapBotWidth"},
    "Strap": {"StrapThick"},
    "HolePatternReference": {
        "ScrewX1",
        "ScrewX2",
        "ScrewY",
        "PinX",
        "Pin1Y",
        "Pin2Y",
    },
    "PinHolesProfile": {"PinHoleDia"},
    "UGuideProfile": {"UpperPlateDrop", "PlateReach", "PlateThick", "GuideBendRIn"},
    "UGuide": {"PlateWidth"},
    "GuideSlotsProfile": {"SlotWidth", "SlotDepth", "ArmWidth"},
    "UpperSlotCorner": {"SlotCornerR"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "StrapProfile": {
        "StrapTopRun": 2,
        "StrapTaperDx": 2,
        "StrapRise": 2,
        "StrapBotWidth": 2,
    },
    "Strap": {"StrapThick": 3},
    "HolePatternReference": {
        "ScrewX1": 3,
        "ScrewX2": 3,
        "ScrewY": 3,
        "PinX": 3,
        "Pin1Y": 3,
        "Pin2Y": 3,
    },
    "PinHolesProfile": {"PinHoleDia": 4},
    "UGuideProfile": {
        "UpperPlateDrop": 2,
        "PlateReach": 2,
        "PlateThick": 3,
        "GuideBendRIn": 2,
    },
    "UGuide": {"PlateWidth": 2},
    "GuideSlotsProfile": {
        "SlotWidth": 3,
        "SlotDepth": 2,
        "ArmWidth": 2,
    },
    "UpperSlotCorner": {"SlotCornerR": 2},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if DRAWING_PRECISION.keys() != DRAWING_DIMENSIONS.keys() or any(
    set(DRAWING_PRECISION[feature]) != names
    for feature, names in DRAWING_DIMENSIONS.items()
):
    raise AssertionError("every marked pen-hanger dimension needs authored places")


def _printed_limits(
    model: float, name: str, limits: tuple[float, float] | None = None
) -> tuple[float, float]:
    """``(min, max)`` mm an accepted part may show for the named dimension."""
    lower, upper = printed_deviations(
        model, DRAWING_PRECISION_BY_NAME[name], limits, unit=UNIT
    )
    return model + lower, model + upper


# Rule 17: both slot walls keep the .080 target at printed worst case.
_plate = _printed_limits(GUIDE_PLATE_WIDTH, "PlateWidth")
_arm = _printed_limits(ARM_WIDTH, "ArmWidth")
NEAR_ARM_MIN = _arm[0]
FAR_ARM_MIN = _plate[0] - _arm[1] - SLOT_WIDTH_ACCEPTED_MAX
if min(NEAR_ARM_MIN, FAR_ARM_MIN) < WALL_TARGET_MM:
    raise AssertionError(
        f"guide slot walls {NEAR_ARM_MIN:.3f}/{FAR_ARM_MIN:.3f} at the printed "
        f"worst case (< {WALL_TARGET_MM})"
    )

# Rule 17: screw hole walls to strap edges and to adjacent pin holes keep .080.
# Both screw holes are baseline-dimensioned from the +X top corner (ScrewX1
# .179, ScrewX2 .579, .XXX +/-.005); both sit at ScrewY (.XX) below top edge.
_screw_y_min = _printed_limits(abs(SCREW_Y), "ScrewY")[0]
_screw2_x_min = _printed_limits(SCREW_FROM_PLUS_X_CORNER[0], "ScrewX1")[0]
_top_w_min = _printed_limits(STRAP_TOP_WIDTH, "StrapTopRun")[0]
_screw1_from_plus_x_max = _printed_limits(SCREW_FROM_PLUS_X_CORNER[1], "ScrewX2")[1]
_screw1_x_min = _top_w_min - _screw1_from_plus_x_max
# Slanted side shift at screw row y = -5.0 mm:
_slant_left = abs(SCREW_Y) * abs(STRAP_TAPER_LEFT_DX) / STRAP_RISE
_slant_right = abs(SCREW_Y) * abs(STRAP_TOP_X[1] - STRAP_BOT_X[1]) / STRAP_RISE
SCREW_HOLE_WALL_MIN = (
    min(_screw_y_min, _screw2_x_min - _slant_right, _screw1_x_min - _slant_left)
    - _SCREW_DIA_MAX / 2.0
)
if SCREW_HOLE_WALL_MIN < WALL_TARGET_MM:
    raise AssertionError(
        f"hanger screw hole wall {SCREW_HOLE_WALL_MIN:.3f} at printed worst "
        f"case (< {WALL_TARGET_MM})"
    )
# Pin-to-pin, pin-top, and screw-to-pin webs charging the .XXX (+/-.005)
# printed locating tolerances on PinX, Pin1Y, Pin2Y, ScrewX1, ScrewX2, ScrewY
# with max drilled diameters; all clear the .080 target on the unchamfered
# walls and stay above the .060 floor after 2x R.010 edge breaks + 0.3 deg
# drill runoff across the thickest strap.
_PIN_DIA_MAX = PIN_HOLE_DIA + drilled_oversize_mm(unit=UNIT)
_pin_x_limits = _printed_limits(PIN_FROM_PLUS_X_CORNER, "PinX")
_pin1_y_limits = _printed_limits(PIN_DROPS[0], "Pin1Y")
_pin2_y_limits = _printed_limits(PIN_DROPS[1], "Pin2Y")
_screw1_x_limits = _printed_limits(SCREW_FROM_PLUS_X_CORNER[0], "ScrewX1")
_screw2_x_limits = _printed_limits(SCREW_FROM_PLUS_X_CORNER[1], "ScrewX2")
_screw_y_limits = _printed_limits(abs(SCREW_Y), "ScrewY")
PIN_TO_PIN_WEB_MIN = _pin2_y_limits[0] - _pin1_y_limits[1] - _PIN_DIA_MAX
PIN_TOP_WALL_MIN = _pin1_y_limits[0] - _PIN_DIA_MAX / 2.0
_screw_pin_dx_min = min(
    _pin_x_limits[0] - _screw1_x_limits[1],
    _screw2_x_limits[0] - _pin_x_limits[1],
)
_screw_pin_dy_min = min(
    _screw_y_limits[0] - _pin1_y_limits[1],
    _pin2_y_limits[0] - _screw_y_limits[1],
)
SCREW_TO_PIN_WEB_MIN = (
    math.hypot(_screw_pin_dx_min, _screw_pin_dy_min)
    - _SCREW_DIA_MAX / 2.0
    - _PIN_DIA_MAX / 2.0
)
if min(PIN_TO_PIN_WEB_MIN, PIN_TOP_WALL_MIN, SCREW_TO_PIN_WEB_MIN) < WALL_TARGET_MM:
    raise AssertionError(
        f"hanger pin wall/web below {WALL_TARGET_MM}: "
        f"top={PIN_TOP_WALL_MIN:.3f}, pin-pin={PIN_TO_PIN_WEB_MIN:.3f}, "
        f"screw-pin={SCREW_TO_PIN_WEB_MIN:.3f}"
    )
_STRAP_DRILL_RUNOFF = STRAP_T_STOCK_RANGE[1] * math.tan(math.radians(0.3))
_FINISHED_WALL_MIN = (
    min(SCREW_HOLE_WALL_MIN, PIN_TOP_WALL_MIN, PIN_TO_PIN_WEB_MIN, SCREW_TO_PIN_WEB_MIN)
    - 2.0 * _BAR_ENTRY_BREAK
    - 2.0 * _STRAP_DRILL_RUNOFF
)
if _FINISHED_WALL_MIN < WALL_FLOOR_MM:
    raise AssertionError(
        f"hanger finished edge-broken wall {_FINISHED_WALL_MIN:.3f} below {WALL_FLOOR_MM} floor"
    )

# --- Callouts, references, prefixes and notes ---
BOND_NOTE = 1
SLOTS_NOTE = 2
PIN_NOTE = 3
_FEELER_TEXT = f"{SLOT_FIT_FEELER / 25.4:.3f}".removeprefix("0")
SCREW_HOLE_CALLOUT_BELOW = f"CLEARS {BAR_NUMBER} TAPS"
PIN_HOLE_CALLOUT = f"{PIN_HOLE_DRILL} DRILL THRU\nSEE NOTE {PIN_NOTE}"
DIMENSION_CALLOUTS: dict[str, str] = {
    "SlotWidth": (
        f"2X CLEARANCE {_FEELER_TEXT} MAX\n"
        f"ON {PEN_ROD_NUMBER}, SEE NOTE {SLOTS_NOTE}"
    ),
    "SlotCornerR": "EACH SLOT",
    "StrapThick": "1/8 CF FLAT",
    "PlateThick": f"SHEET, SEE NOTE {BOND_NOTE}",
    "PinHoleDia": PIN_HOLE_CALLOUT,
}
REFERENCE_DIMENSIONS: frozenset[str] = frozenset(
    {"StrapThick", "PlateThick", "SlotWidth"}
)
DIMENSION_PREFIXES: dict[tuple[str, str], str] = {
    ("UpperSlotCorner", "SlotCornerR"): "2X R",
    ("UGuideProfile", "GuideBendRIn"): "2X R",
    ("PinHolesProfile", "PinHoleDia"): "2X <MOD-DIAM>",
}

DRAWING_NOTES = "\n".join(
    (
        f"{BOND_NOTE}. DEGREASE & BOND BRASS U-GUIDE TO STRAP FRONT (LOCTITE 638),",
        "   FLUSH AT FOOT & CORNERS; 24 H CURE; DOES NOT MOVE BY HAND.",
        f"{SLOTS_NOTE}. CUT SLOTS IN LINE AFTER CURE: PEN ROD {PEN_ROD_NUMBER} SLIDES BY WEIGHT.",
        f"{PIN_NOTE}. DRILL {PIN_PILOT_DRILL} THRU; MATCH-DRILL {BAR_NUMBER}, OPEN {PIN_HOLE_DRILL} FOR {PIN_NUMBER}.",
    )
)
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW"
# Viewer octant (_named_views signs: x, y, z) looking onto the -Z strap front
# and bonded U-guide with both slotted flanges open toward the viewer.
ISOMETRIC_OCTANT: tuple[int, int, int] = (-1, 1, -1)

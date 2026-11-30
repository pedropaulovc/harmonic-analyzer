r"""Dimensional contract for the pen hanger: geometry, fit, and drawing.

Pure data with no SolidWorks/COM imports. ``build_pn_pen_hanger`` models this
geometry and applies the bands and decimal places below; ``draw_pn_pen_hanger``
keeps ``DRAWING_DIMENSIONS`` across its two per-view keep maps;
``build_pn_pen_assembly`` places the part at ``HANGER_POS`` and checks rod
travel against ``GUIDE_SPAN_Y``.

Frame: origin is at the strap's top-right back corner, on the wheel bar's front
face, level with the bar top, at the rod line's x. Authored machine-handed and
placed with identity orientation so local axes match machine axes: the strap
occupies y -170..0, z -3..0, and the rod axis is local (0, ., ``ROD_AXIS_Z``).
The rod line itself (``_recording_geometry.PEN_ROD_X`` / ``PEN_Z_MID``) is
imported directly from ``_recording_geometry``.

Issue #290: the sheet prints decimal inch (``drawing_unit: in``). Lengths stay
in physical millimetres, each the exact decimal of its printed inch value.
Exceptions: bar-stock thickness (as supplied, REF), the #8 Hole Wizard hole,
and the hole station derived from the wheel-bar screw axis
(``mg_wheel_bar_geom``) relative to the rod line, which prints rounded at the
title block's .XX (.27, .20) with the model value inside that band.
"""

from __future__ import annotations

import math

import _config
from _hole_spec import HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import drilled_oversize_mm, printed_band_mm, printed_deviations
from mg_wheel_bar_geom import WHEEL_BAR_Y
from mg_wheel_bar_geom import BAR_FRONT_Z, BAR_TOP_ABOVE_ROW, HANGER_SCREW_MACHINE_X
from _recording_geometry import PEN_ROD_X, PEN_Z_MID
from _paper_drive_placement import PLATEN_BOTTOM_Y
from pd_platen_spec import PLATE_HEIGHT as PLATEN_HEIGHT
from pn_pen_rod_spec import ROD_SECTION, SECTION_BAND as ROD_SECTION_BAND
from pn_vn_hanger_screw_spec import SHANK_DIA as HANGER_SCREW_DIA
from pn_vn_pen_hanger_nut_spec import ACROSS_FLATS as NUT_ACROSS_FLATS


PEN_ROD_NUMBER = _config.parts("pn-pen-rod")["number"]
# The registry row's drawing_unit (in) is this sheet's unit.
UNIT = drawing_unit("parts/pn-pen-hanger", _config.parts("pn-pen-hanger"))

# Placement: strap top flush with bar top, back face seated on bar front face,
# top-right corner on the rod line's x so the slots centre on local x = 0.
HANGER_POS = (PEN_ROD_X, round(WHEEL_BAR_Y + BAR_TOP_ABOVE_ROW, 6), BAR_FRONT_Z)
ROD_AXIS_Z = round(PEN_Z_MID - BAR_FRONT_Z, 6)  # local z of the rod line

# Strap (photo: tapers 16 -> 10 mm, black, flat on the bar). Foot width matches
# the guide plates (.48) so the lower plate sits flush with both foot corners
# (note 1) with no lateral dimension needed. Strap and both guide plates cut
# from one bar of 1/8 x 3/4 1018 cold-finish flat (OnlineMetals 4804,
# 2026-11-03 stock order; #2436): the .63 top and .48 plate width lie across
# the .75 bar. Thickness prints as stock REF, so stacks below use the supplier
# commercial band (+/-.003 for 1018 CF rectangle bar up to .75 wide; Online
# Metals cold-roll tolerances, read 2026-11-13).
FLAT_BAR_T = 3.175  # .125, 1/8
FLAT_BAR_WIDTH = 19.05  # .75, 3/4
FLAT_BAR_T_RANGE = (round((0.125 - 0.003) * 25.4, 6), round((0.125 + 0.003) * 25.4, 6))
STRAP_T = FLAT_BAR_T
STRAP_Z = (-STRAP_T, 0.0)
STRAP_T_STOCK_RANGE = FLAT_BAR_T_RANGE
STRAP_T_STOCK_BAND = (
    round(STRAP_T_STOCK_RANGE[1] - STRAP_T, 6),
    round(STRAP_T_STOCK_RANGE[0] - STRAP_T, 6),
)  # (upper, lower) about the .125 nominal: +/-.003
if not (STRAP_T_STOCK_BAND[1] < 0.0 < STRAP_T_STOCK_BAND[0]):
    raise AssertionError("the strap stock band no longer brackets its bar")
STRAP_TOP_X = (-16.002, 0.0)  # .63 wide at the bar (low)
STRAP_BOT_X = (-6.096, 6.096)  # .48 wide at the foot, centred on the rod (low)
# 6.38 below bar top: the strap stays on the bar plane (which the platen and
# paper cross at z -142.75..-138.9 mm), so its foot stops above the platen top
# (157 mm below screw vs ~184 mm in photo, within +-15% parallax). At the top
# of +-25 mm pen travel (#748 owner ruling 2026-11-20), the carriage top keeps
# GUIDE_ENGAGE_MARGIN below the lower plate (6.39 would leave 2.998 mm; 6.38
# leaves 3.252 mm; checked against pn_pen_carriage_geom.CARRIAGE_TOP_Y).
STRAP_RISE = 162.052  # 6.38
STRAP_BOT_Y = -STRAP_RISE
STRAP_OUTLINE = (
    (STRAP_TOP_X[1], 0.0),
    (STRAP_TOP_X[0], 0.0),
    (STRAP_BOT_X[0], STRAP_BOT_Y),
    (STRAP_BOT_X[1], STRAP_BOT_Y),
)  # counter-clockwise from the origin corner
PLATEN_TOP_CLEARANCE_MIN = 2.0
PLATEN_TOP_CLEARANCE = HANGER_POS[1] + STRAP_BOT_Y - (PLATEN_BOTTOM_Y + PLATEN_HEIGHT)
if PLATEN_TOP_CLEARANCE < PLATEN_TOP_CLEARANCE_MIN:
    raise AssertionError(
        f"hanger foot {PLATEN_TOP_CLEARANCE:.3f} above the platen top "
        f"(< {PLATEN_TOP_CLEARANCE_MIN})"
    )

# Two open U guide plates bonded across the strap front with LOCTITE 638 (owner
# ruling 2026-11-14, #2435: no torch, solder, or braze). Plain 1/8 flat blanks
# (printed REF), faced end clamped square on the cold-finished strap face for a
# metal-to-metal bond well inside 638's 0.25 mm gap (TDS May 2024). Slots are
# cut after 24 h cure (~90% strength on steel) and blackened last (638 is rated
# to 180 C and retains ~60% strength at the 141 C hot bath). Thinnest supplied
# bar clears rule 17's .080 web target.
GUIDE_PLATE_T = FLAT_BAR_T
GUIDE_PLATE_T_STOCK_RANGE = FLAT_BAR_T_RANGE
if not GUIDE_PLATE_T_STOCK_RANGE[0] < GUIDE_PLATE_T < GUIDE_PLATE_T_STOCK_RANGE[1]:
    raise AssertionError("the guide plate stock band no longer brackets its bar")
if GUIDE_PLATE_T_STOCK_RANGE[0] < WALL_TARGET_MM:
    raise AssertionError("the thinnest supplied guide plate is under the rule 17 target")
# Upper plate top face below strap top (printed). Pitch follows from this,
# strap rise, and plate thickness (photo ~42 mm). Moved up with the foot for
# #748's +-25 mm travel (6.69 -> 6.38, 5.00 -> 4.69) to keep GUIDE_TILT_MAX
# within its 0.25 deg limit.
UPPER_PLATE_DROP = 119.126  # 4.69
GUIDE_PLATE_YS = (STRAP_BOT_Y, -(UPPER_PLATE_DROP + GUIDE_PLATE_T))  # bottom faces
GUIDE_PITCH = GUIDE_PLATE_YS[1] - GUIDE_PLATE_YS[0]  # lower to upper bottom face
# Each plate's top face below the strap top edge: extrude start offset.
GUIDE_PLATE_DROPS = tuple(round(-(y + GUIDE_PLATE_T), 6) for y in GUIDE_PLATE_YS)
# Wide enough for both slot walls to clear rule 17's target at printed worst
# case; matches the strap foot width.
GUIDE_PLATE_WIDTH = 12.192  # .48
if not math.isclose(STRAP_BOT_X[1] - STRAP_BOT_X[0], GUIDE_PLATE_WIDTH):
    raise AssertionError(
        "the lower guide plate is no longer flush with both foot corners"
    )
if max(STRAP_TOP_X[1] - STRAP_TOP_X[0], GUIDE_PLATE_WIDTH) > FLAT_BAR_WIDTH:
    raise AssertionError("the strap or a guide plate no longer fits across the 3/4 bar")
GUIDE_SPAN_Y = (
    round(HANGER_POS[1] + GUIDE_PLATE_YS[0], 6),
    round(HANGER_POS[1] + GUIDE_PLATE_YS[1] + GUIDE_PLATE_T, 6),
)  # machine y: lower-plate bottom .. upper-plate top
# Rod square section must pass both plates by at least this margin at both
# travel extremes (pn_pen_carriage_geom; asserted in hanger test and assembly).
GUIDE_ENGAGE_MARGIN = 3.0

# Slot: sole lateral guide for the rod. Made to the rod (drawing-guidelines.md
# rule 4 form 2; fit audit 2026-11-23, MHA-PN-02.guide_slots): width prints
# (.201) REF and the fit governs after bonding. Pen rod MHA-PN-04 slides
# through both under its own weight (note 2) and refuses entry with a
# SLOT_FIT_FEELER leaf beside it (checked with owned feelers, no pin gauges).
SLOT_WIDTH = 5.1054  # (.201) REF, traveler's two passes
# .007 clearance upper limit: past .0074, GUIDE_TILT_MAX exceeds its 0.25 deg
# guard (rationale in cad/config/necessity/pn-pen-hanger.yaml).
SLOT_FIT_FEELER = 0.1778
# Plate reach (strap front to plate front) and slot depth, both printed from
# the plate's free end. Both slots are cut in one setup after cure (note 2)
# with the strap back flat on the mill table so slot alignment follows mill
# travel. Because cutter side force pries the butt joint, each plate is backed
# solid up to just below the slot and cut in light passes (see process record).
# Depth keeps the rod's back corners off the R.08 MAX slot-corner fillets at
# printed worst case including strap stock tolerance (guarded below).
PLATE_REACH = 24.638  # .97
SLOT_DEPTH = 10.668  # .42
PLATE_FRONT_Z = round(STRAP_Z[0] - PLATE_REACH, 6)
SLOT_BOTTOM_Z = round(PLATE_FRONT_Z + SLOT_DEPTH, 6)
# Slot bottom distance from strap back face (bar seat): sketch anchor.
SLOT_BOTTOM = -SLOT_BOTTOM_Z
# Nominal gap from largest rod's back face to slot bottom.
SLOT_BOTTOM_GAP = round(SLOT_BOTTOM_Z - (ROD_AXIS_Z + ROD_SECTION / 2.0), 6)
# Plate front edge ahead of rod axis.
GUIDE_NOSE = round(ROD_AXIS_Z - PLATE_FRONT_Z, 6)
# drawing-guidelines.md rule 16: milled internal corners print "R.08 MAX" so
# the shop picks the cutter. swTolMAX prints nominal then MAX, so the modelled
# radius is the upper limit and the band runs down to sharp.
SLOT_CORNER_R = 2.032  # .08
SLOT_CORNER_R_BAND = (0.0, -SLOT_CORNER_R)  # (upper, lower)
SLOT_CORNER_R_TOL_TYPE = 6  # swTolType_e.swTolMAX: prints "2X R.08 MAX"
ARM_WIDTH = (GUIDE_PLATE_WIDTH - SLOT_WIDTH) / 2.0  # .14

_ROD_MAX = ROD_SECTION + ROD_SECTION_BAND[0]
_ROD_MIN = ROD_SECTION + ROD_SECTION_BAND[1]
# (tightest, loosest) side-to-side clearance accepted on any rod.
SLOT_CLEARANCE = (0.0, SLOT_FIT_FEELER)
# Analysis band of slot widths that fit every stock rod (unprinted). The
# widest accepted slot is _ROD_MAX + SLOT_FIT_FEELER (used for wall checks).
SLOT_WIDTH_LIMITS = (_ROD_MAX, _ROD_MIN + SLOT_FIT_FEELER)
SLOT_WIDTH_ACCEPTED_MAX = _ROD_MAX + SLOT_FIT_FEELER
if not SLOT_WIDTH_LIMITS[0] < SLOT_WIDTH < SLOT_WIDTH_LIMITS[1]:
    raise AssertionError("the slot's REF width does not fit every stock rod")
# Worst lean of the rod between the two slots' outer faces (radians).
GUIDE_TILT_MAX = math.atan(SLOT_CLEARANCE[1] / (GUIDE_PITCH + GUIDE_PLATE_T))
if math.degrees(GUIDE_TILT_MAX) > 0.25:
    raise AssertionError("guide slots let the pen rod lean over 0.25 deg")
# The slot bottom stays behind the rod's back face at the worst case.  The
# rod line is set from the strap back face (the bar seat); the plate's root
# seats on the strap front face, the strap's stock thickness away (a
# reference on the sheet, at its commercial band: the thickest strap pushes
# the plate forward), and the sheet prints the plate's reach and its slot
# depth both .XX from the plate's free end, so the slot bottom carries both
# .XX bands as well.
_XX_BAND = printed_band_mm(2, unit=UNIT)
SLOT_BOTTOM_GAP_MIN = SLOT_BOTTOM_GAP - 2.0 * _XX_BAND - STRAP_T_STOCK_BAND[0]
if SLOT_BOTTOM_GAP_MIN <= 0.0:
    raise AssertionError("guide slot bottom can bear on the pen rod")
# The corner fillets are tangent to the walls SLOT_CORNER_R ahead of the slot
# bottom: with the slot bottom at that worst case and the radius at its printed
# MAX, the rod's back corners still pass the fillets' wall tangency.
SLOT_CORNER_R_MAX = SLOT_CORNER_R
if SLOT_BOTTOM_GAP_MIN < SLOT_CORNER_R_MAX:
    raise AssertionError(
        "guide slot corner fillets can bear on the pen rod's back corners"
    )
# The two fillets leave a flat slot bottom between them, inside the slot depth.
if 2.0 * SLOT_CORNER_R >= SLOT_WIDTH or SLOT_CORNER_R >= SLOT_DEPTH:
    raise AssertionError("guide slot corner radius does not fit the slot")
# The arms still cover the rod's front face with the reach at its .XX limit
# and the thinnest strap stock holding the plate back.
GUIDE_ARM_COVER_MIN = GUIDE_NOSE - _ROD_MAX / 2.0 - _XX_BAND + STRAP_T_STOCK_BAND[1]
if GUIDE_ARM_COVER_MIN <= 0.0:
    raise AssertionError("guide plate arms can stop short of the rod's front face")

# M6.10: hanger screw passes through a #8 close-clearance Hole Wizard hole
# (#15 drill, .180, cad/config/tolerances/fastener_clearance.yaml) on the bar's
# screw axis into hex nut MHA-PN-VN-54 and jam nut MHA-PN-VN-55 on the strap
# front (rule 23: jam nut locks against reversing rod friction; rule 18: nuts
# carry the thread on the .125 strap).
SCREW_HOLE_SPEC = HoleSpec("clearance", "#8", fit="close")
SCREW_HOLE_DIA = blind_cut_dia_mm(SCREW_HOLE_SPEC)
if SCREW_HOLE_DIA <= HANGER_SCREW_DIA:
    raise AssertionError("hanger screw hole does not clear the #8 thread")
SCREW_HOLE_XY = (
    round(HANGER_SCREW_MACHINE_X - HANGER_POS[0], 6),
    round(WHEEL_BAR_Y - HANGER_POS[1], 6),
)


def _edge_distance(start: tuple[float, float], end: tuple[float, float]) -> float:
    """Signed distance from the hole axis to one outline edge (+ inside)."""
    (x1, y1), (x2, y2) = start, end
    px, py = SCREW_HOLE_XY
    return ((x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)) / math.hypot(
        x2 - x1, y2 - y1
    )


# Perpendicular distances to all four straight strap edges (the top edge
# governs, .197 above the axis): the hole and the bearing nut's flats must
# both sit inside the whole tapered outline.  The wall is judged at the printed
# worst case below, once the station's places are authored.
SCREW_HOLE_EDGE_DISTANCE = min(
    _edge_distance(a, b)
    for a, b in zip(STRAP_OUTLINE, STRAP_OUTLINE[1:] + STRAP_OUTLINE[:1])
)
if NUT_ACROSS_FLATS / 2.0 >= SCREW_HOLE_EDGE_DISTANCE:
    raise AssertionError("hanger nut flats overhang the strap edge")

# Marked-dimension contract: feature -> parametric dimension names shown on the
# print. Front view shows the strap outline, screw-hole station, upper plate
# drop, and lower plate thickness. Section A-A (just above the upper plate,
# looking down) shows the U outline (slot depth and reach from the plate's free
# end), plate overhang across the strap, slot-corner radius, and strap stock
# thickness (the lower plate is identical and flush with the strap bottom end;
# see notes).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "StrapProfile": {"StrapTopRun", "StrapTaperDx", "StrapRise", "StrapBotWidth"},
    "Strap": {"StrapThick"},
    "ScrewHole": {"ScrewX", "ScrewY"},
    "UpperGuide": {"UpperPlateDrop"},
    "LowerGuide": {"PlateThick"},
    "UpperGuideProfile": {
        "SlotWidth",
        "SlotDepth",
        "ArmWidth",
        "PlateReach",
        "PlateWidth",
        "PlateOverhang",
    },
    "UpperSlotCorner": {"SlotCornerR"},
}
# Places: every strap, plate and slot size feeds a stack, a wall or the
# plate's flush fit on the strap's foot, so nothing prints .X; the title
# block's .XX, except the slot's three-place REF (made to the rod).  The hole
# station keeps the bar's screw axis and prints it rounded at .XX, the model
# inside the band (the wall below is judged about the printed value).  The
# stock references print the bar's three-place decimal.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "StrapProfile": {
        "StrapTopRun": 2,
        "StrapTaperDx": 2,
        "StrapRise": 2,
        "StrapBotWidth": 2,
    },
    "Strap": {"StrapThick": 3},
    "ScrewHole": {"ScrewX": 2, "ScrewY": 2},
    "UpperGuide": {"UpperPlateDrop": 2},
    "LowerGuide": {"PlateThick": 3},
    "UpperGuideProfile": {
        "SlotWidth": 3,
        "SlotDepth": 2,
        "ArmWidth": 2,
        "PlateReach": 2,
        "PlateWidth": 2,
        "PlateOverhang": 2,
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


# drawing-guidelines.md rule 17: both slot walls clear the .080 target at
# printed worst case. Section A-A prints plate width, near (+x) arm, and slot
# REF; far arm is the remainder at the widest accepted slot.
_plate = _printed_limits(GUIDE_PLATE_WIDTH, "PlateWidth")
_arm = _printed_limits(ARM_WIDTH, "ArmWidth")
NEAR_ARM_MIN = _arm[0]
FAR_ARM_MIN = _plate[0] - _arm[1] - SLOT_WIDTH_ACCEPTED_MAX
if min(NEAR_ARM_MIN, FAR_ARM_MIN) < WALL_TARGET_MM:
    raise AssertionError(
        f"guide slot walls {NEAR_ARM_MIN:.3f}/{FAR_ARM_MIN:.3f} at the printed "
        f"worst case (< {WALL_TARGET_MM})"
    )
# Rule 17: screw-hole wall to nearest strap edge clears the target with the
# hole at its DRILLED HOLES upper limit and its printed station at the far end
# of its .XX band (about the printed value).
_station_offset = max(
    abs(deviation)
    for name, model in zip(("ScrewX", "ScrewY"), SCREW_HOLE_XY, strict=True)
    for deviation in printed_deviations(
        model, DRAWING_PRECISION_BY_NAME[name], unit=UNIT
    )
)
SCREW_HOLE_WALL_MIN = (
    SCREW_HOLE_EDGE_DISTANCE
    - _station_offset
    - (SCREW_HOLE_DIA + drilled_oversize_mm(unit=UNIT)) / 2.0
)
if SCREW_HOLE_WALL_MIN < WALL_TARGET_MM:
    raise AssertionError(
        f"hanger screw hole wall {SCREW_HOLE_WALL_MIN:.3f} at the printed worst "
        f"case (< {WALL_TARGET_MM})"
    )
# Every fit names its mate on the dimension it governs.  The two
# numbered notes are flagged from the features they govern (rule 7: SEE NOTE
# n puts the note at the callout; a location dimension carries only its
# value and band): note 1, the plates' bond to the strap front, from the
# plates' stock callout in the front view; note 2, the slots cut together,
# from the slot width.  Rule 7: at most two lines of words under a value.
# The slot's callout states its clearance on the rod (rule 4: a range at
# least .001 wide, here up to the feeler); note 2 gives the rod's free fall.
# Two rows no wider than the 27-character fit row they replace (the parked
# text block's width, draw_pn_pen_hanger.SLOT_WIDTH_TEXT_XY).
BOND_NOTE = 1
SLOTS_NOTE = 2
_FEELER_TEXT = f"{SLOT_FIT_FEELER / 25.4:.3f}".removeprefix("0")
DIMENSION_CALLOUTS: dict[str, str] = {
    "SlotWidth": (
        f"2X CLEARANCE {_FEELER_TEXT} MAX\n"
        f"ON {PEN_ROD_NUMBER}, SEE NOTE {SLOTS_NOTE}"
    ),
    # "2X" counts the two corners of one slot.
    "SlotCornerR": "EACH SLOT",
    # As-supplied bar thickness: printed parenthesised as REF with stock named.
    "StrapThick": "1/8 CF FLAT",
    "PlateThick": f"1/8 CF FLAT\nSEE NOTE {BOND_NOTE}",
}
# Model dimensions parenthesised as reference (stock governs thicknesses, rod
# governs slot width).
REFERENCE_DIMENSIONS: frozenset[str] = frozenset(
    {"StrapThick", "PlateThick", "SlotWidth"}
)
# (feature, dimension) -> native prefix. Custom radius prefix replaces
# SolidWorks' own "R", so it includes "R".
DIMENSION_PREFIXES: dict[tuple[str, str], str] = {
    ("UpperSlotCorner", "SlotCornerR"): "2X R",
}

# Note 1 ties the lower plate to the upper (section A-A draws the upper only)
# and gives bond prep and bench acceptance (rule 23: degrease, apply, cure).
# Note 2 gives post-cure slot alignment and rod free-fall acceptance (rule 7:
# backing during slotting is shop method in the process record; #2435).
DRAWING_NOTES = "\n".join(
    (
        f"{BOND_NOTE}. TWO GUIDE PLATES ALIKE, BONDED (LOCTITE 638) TO STRAP FRONT, BOTH FACES",
        "   DEGREASED; LOWER PLATE FLUSH WITH STRAP END AND BOTH CORNERS; NEITHER MOVES BY HAND.",
        f"{SLOTS_NOTE}. CUT SLOTS AFTER 24 H CURE, BOTH IN LINE: PEN ROD {PEN_ROD_NUMBER} SLIDES",
        "   FREELY THROUGH BOTH UNDER ITS OWN WEIGHT.",
    )
)
# Upper plate's bond station across the strap (rule 10): +x edge overhang past
# the tapered strap edge at the plate's top face (model dimension in
# build_pn_pen_hanger, printed .XX in section A-A). The lower plate registers
# on the strap foot corners (note 1) and both slots are cut together (note 2),
# so relative plate offset affects only the lower plate's arms.
UPPER_PLATE_OVERHANG = GUIDE_PLATE_WIDTH / 2.0 - (
    STRAP_TOP_X[1]
    + (STRAP_BOT_X[1] - STRAP_TOP_X[1])
    * (GUIDE_PLATE_YS[1] + GUIDE_PLATE_T)
    / STRAP_BOT_Y
)
if UPPER_PLATE_OVERHANG <= 0.0:
    raise AssertionError("the upper guide plate no longer overhangs the strap edge")
# The front view is projected and at the sheet's 1:1 (no label, rule 9); the
# one pictorial is named in words, its 1:1 the title block's.
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW"

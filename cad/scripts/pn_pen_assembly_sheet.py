"""Drawing-only data of the pen-carriage fitter package (MHA-PN-00).

The BOM item numbers and descriptions, the settings' display on the sheet
(which is a reference, the nominals and bands it reads back, tolerance
places), setting callouts and their text points, the explode trails, the
detail regions and titles and the as-shipped note the sheets print, and the
assembly steps and checks the release's ASSEMBLY.md prints
(ha_assembly_package, #2889). Only draw_pn_pen_assembly, ha_assembly_package
(and their tests) import this module; no assembly builder may
(``test_assembly_sheet_isolation`` pins it), so a wording edit here does not
rebuild the pen assembly. No SolidWorks.
Printed lengths are decimal inch, the assembly contract's ``drawing_unit``.
"""

from __future__ import annotations

import math

import pn_pen_adjust_screw_spec as stud
import pn_pen_carriage_geom as carriage
import pn_pen_hanger_pin_geometry as hanger_pin
import pn_pen_hanger_spec as hanger
import pn_pen_v_block_spec as v_block
import pn_vn_pen_adjust_nut_spec as stud_nut
import sh_vn_arbor_set_screw_spec as rod_set_screw
import sh_vn_fillister_screw_90280a108_spec as hanger_screw
import _mcmaster_99607a213 as thumb_screw
from _assembly_instructions import PRINTED_NAME as INSTRUCTIONS
import ha_harmonic_analyzer_assembly_steps as ha_steps
from _inch_fraction import inch_fraction
from _assembly_contract import assembly_contract
from pn_pen_assembly_spec import (
    BOM_ORDER,
    CARRIAGE_END_MACHINE,
    FRAME,
    HANGER,
    HANGER_PIN,
    HANGER_SCREW,
    MARKER,
    NIB_DIMENSION,
    NIB_PRECISION,
    NIB_PROTRUSION,
    NIB_TOLERANCE_MM,
    NIB_UV,
    ROD,
    ROD_SET_SCREW,
    STUD,
    STUD_DIMENSION,
    STUD_HEIGHT,
    STUD_LINE,
    STUD_NUT,
    STUD_PRECISION,
    STUD_TOLERANCE_MM,
    STIRRUP_DIMENSION,
    STIRRUP_PRECISION,
    STIRRUP_REAR,
    STIRRUP_TOLERANCE_MM,
    THUMB_SCREW,
    TRAVEL_DIMENSION,
    TRAVEL_LINE,
    TRAVEL_PRECISION,
    TRAVEL_REFERENCE,
    TRAVEL_TOLERANCE_MM,
    V_BLOCK,
    WIRE,
    YAW_DEG,
    YAW_DIMENSION,
    YAW_TOLERANCE_DEG,
)
from pn_pen_explode_spec import EXPLODE_STEPS
from sh_vn_music_wire_pen_spec import BOM_DESCRIPTION as _WIRE_BOM_DESCRIPTION

DRAWING_NUMBER = "MHA-PN-00"
# A literal stem: the build graph narrows this drawing's assemblies/*
# dependency to exactly the contracts its closure names.
UNIT = assembly_contract("pn-pen").drawing_unit
# A top-level BOM numbers its rows in the builder's insertion order
# (pn_pen_assembly_spec.BOM_ORDER); the drawing proves each row against this
# and the steps cite it.
ITEM = {stem: index for index, stem in enumerate(BOM_ORDER, 1)}

# How the sheet shows the builder's setting dimensions. A reference dimension
# carries no band: the stud's band rides on the measured-length setting the
# callout and step 1 print.
REFERENCE_DIMENSIONS = frozenset({STUD_DIMENSION})
DIMENSION_TOLERANCES = {
    NIB_DIMENSION: NIB_TOLERANCE_MM,
    TRAVEL_DIMENSION: TRAVEL_TOLERANCE_MM,
}
# (lower, upper) deviations, mm: the stirrup setting runs from the model's
# flush stirrup one way only.
BILATERAL_TOLERANCES = {STIRRUP_DIMENSION: STIRRUP_TOLERANCE_MM}
ANGULAR_TOLERANCES = {YAW_DIMENSION: YAW_TOLERANCE_DEG}
TOLERANCE_PRECISION = {
    NIB_DIMENSION: NIB_PRECISION,
    YAW_DIMENSION: 0,
    STIRRUP_DIMENSION: STIRRUP_PRECISION,
    TRAVEL_DIMENSION: TRAVEL_PRECISION,
}
DIMENSION_NOMINALS = {
    STUD_DIMENSION: STUD_HEIGHT,
    NIB_DIMENSION: NIB_PROTRUSION,
    STIRRUP_DIMENSION: STIRRUP_REAR,
    TRAVEL_DIMENSION: TRAVEL_REFERENCE,
}


def exploded_point(stem: str, point: tuple[float, float, float]) -> tuple[float, ...]:
    """``point`` (machine mm, assembled) carried by every
    ``pn_pen_explode_spec.EXPLODE_STEPS`` step that moves ``stem``."""
    moved = list(point)
    for _label, stems, key, distance in EXPLODE_STEPS:
        if stem in stems:
            moved["xyz".index(key)] += distance
    return tuple(moved)


def _inch(mm: float) -> str:
    """A purchased size in the vendor's fractional inches (5/32, 1/4, 1)."""
    return inch_fraction(mm, what="pen purchased size")


def _decimal(mm: float, places: int) -> str:
    """A length as the inch sheet prints it at ``places``, rounded, no
    leading zero (.126, 1.024)."""
    if UNIT != "in":
        raise AssertionError(f"pen fitter text is authored in inch, not {UNIT!r}")
    text = f"{mm / 25.4:.{places}f}"
    return text[1:] if text.startswith("0.") else text


STUD_NUT_WRENCH = _inch(stud_nut.ACROSS_FLATS)
ROD_SET_SCREW_KEY = _decimal(rod_set_screw.HEX_AF, 3)

BOM_DESCRIPTIONS = {
    HANGER: "PEN HANGER, STRAP + U-GUIDE",
    ROD: "PEN ROD",
    STUD: f"PEN-HEIGHT EYE STUD, {stud.THREAD}",
    STUD_NUT: f"HEX JAM NUT, {stud_nut.THREAD}, BRASS",
    V_BLOCK: "PEN V-BLOCK",
    ROD_SET_SCREW: (
        f"CUP-POINT SET SCREW, {rod_set_screw.THREAD} X {_inch(rod_set_screw.LENGTH)}"
    ),
    FRAME: "PEN STIRRUP",
    THUMB_SCREW: f"KNURLED THUMB SCREW, #4-40 X {_inch(thumb_screw.SHANK_LEN)}",
    MARKER: "MARKER, SHARPIE FINE (CONSUMABLE)",
    WIRE: _WIRE_BOM_DESCRIPTION,
    HANGER_SCREW: f"SLOTTED FILLISTER SCREW, {hanger_screw.THREAD} X {_inch(hanger_screw.SHANK_LEN)}",
    HANGER_PIN: (
        f"PEN HANGER ALIGNMENT PIN, {_inch(hanger_pin.PIN_DIA)} X "
        f"{_decimal(hanger_pin.PIN_LEN, 2)}"
    ),
}
if set(BOM_DESCRIPTIONS) != set(BOM_ORDER):
    raise AssertionError("every BOM row needs exactly one description")
# The steps call the stud by its BOM name (machinist review c03368c).
_STUD_NAME = BOM_DESCRIPTIONS[STUD].partition(",")[0]
# The rod and everything its pivot carries; the checks call it the carriage,
# defined once by its BOM rows (one run of items).
CARRIAGE_STEMS = (ROD, V_BLOCK, FRAME, THUMB_SCREW, ROD_SET_SCREW, MARKER)
_CARRIAGE_ITEMS = sorted(ITEM[stem] for stem in CARRIAGE_STEMS)
if _CARRIAGE_ITEMS != list(range(_CARRIAGE_ITEMS[0], _CARRIAGE_ITEMS[-1] + 1)):
    raise AssertionError("the carriage's BOM items must run as one range")
# Free-fall check weight: the carriage plus the stud and jam nut installed on
# the rod in steps 1-1C (one contiguous run of BOM items).
_FREE_FALL_ITEMS = sorted(ITEM[stem] for stem in (*CARRIAGE_STEMS, STUD, STUD_NUT))
if _FREE_FALL_ITEMS != list(range(_FREE_FALL_ITEMS[0], _FREE_FALL_ITEMS[-1] + 1)):
    raise AssertionError("the free-fall BOM items must run as one range")
# Step 6: the rod rides up through both guides and the stud and wire stand
# above them; what hangs below the lower guide is the block, its marker and
# the stirrup (one run of BOM items).
_BELOW_GUIDE_ITEMS = sorted(ITEM[stem] for stem in (V_BLOCK, MARKER, FRAME))
if _BELOW_GUIDE_ITEMS != list(range(_BELOW_GUIDE_ITEMS[0], _BELOW_GUIDE_ITEMS[-1] + 1)):
    raise AssertionError("the block, marker and stirrup must run as one range")
_BELOW_GUIDE = (
    "V-BLOCK, MARKER AND STIRRUP "
    f"(ITEMS {_BELOW_GUIDE_ITEMS[0]}-{_BELOW_GUIDE_ITEMS[-1]})"
)

# Explode trails (machine mm, exploded): from moved part back to fit location.
# The rod set screw: from its exploded cup back to its tap's mouth on the
# exploded block's front face. Along the tap's axis the exploded view draws the
# screw's way out down-left, off the face's verticals; the trail lands it on
# the front-face tap step 4 names.
ROD_SET_SCREW_TRAIL = (
    exploded_point(ROD_SET_SCREW, carriage.ROD_SET_SCREW_POS),
    exploded_point(
        V_BLOCK,
        carriage.block_to_machine(
            (v_block.PIVOT_BORE_X, v_block.SET_SCREW_Y, v_block.BODY_Z0)
        ),
    ),
)
# The thumb screw: from its exploded tip up its axis to the tap's mouth on the
# exploded stirrup's bottom-rail underside (step 3).
THUMB_SCREW_TRAIL = (
    exploded_point(
        THUMB_SCREW,
        carriage.block_to_machine(
            (
                carriage.FRAME_X_CENTER_LOCAL,
                carriage.MARKER_BOTTOM_LOCAL_Y,
                v_block.DEPTH_MID_Z,
            )
        ),
    ),
    exploded_point(
        FRAME,
        carriage.block_to_machine(
            (
                carriage.FRAME_X_CENTER_LOCAL,
                carriage.FRAME_ORIGIN_LOCAL[1],
                v_block.DEPTH_MID_Z,
            )
        ),
    ),
)
# The stirrup: from its exploded rod-side face, at the block's mid-height on
# the section's centre line, back along the slide-on axis to the block's
# paper-end face, its modelled flush place (its setting: steps 5A-5D).
_STIRRUP_TRAIL_Y = v_block.BLOCK_HEIGHT / 2.0
STIRRUP_TRAIL = (
    exploded_point(
        FRAME,
        carriage.block_to_machine(
            (carriage.FRAME_ORIGIN_LOCAL[0], _STIRRUP_TRAIL_Y, v_block.DEPTH_MID_Z)
        ),
    ),
    exploded_point(
        V_BLOCK,
        carriage.block_to_machine(
            (carriage.FRAME_X0_LOCAL, _STIRRUP_TRAIL_Y, v_block.DEPTH_MID_Z)
        ),
    ),
)
EXPLODE_TRAILS = {
    "rod set screw": ROD_SET_SCREW_TRAIL,
    "thumb screw": THUMB_SCREW_TRAIL,
    "stirrup": STIRRUP_TRAIL,
}

EXPLODED_CAPTION = f"EXPLODED VIEW - FIT-UP STEPS IN {INSTRUCTIONS}"

# Nib preset text point (sketch mm): opposite the yaw wedge and past the nib
# tip so the 3-line callout (~42 mm on sheet, 21 model mm at 2:1) sits outside
# both extension lines (farm run 20261016T071639431Z: placed between them, the
# end-face extension line struck the text).
NIB_TEXT_OFFSET = 10.0
NIB_TEXT_BEYOND = 13.0
NIB_TEXT_UV = (
    NIB_UV[0] - (NIB_TEXT_BEYOND - NIB_TEXT_OFFSET) * math.sqrt(0.5),
    NIB_UV[1] - (NIB_TEXT_BEYOND + NIB_TEXT_OFFSET) * math.sqrt(0.5),
)
# The stirrup setting's text point, machine mm: beyond the stirrup's rear
# face along the marker axis and toward the neck's front face (VIEW C's
# sheet-up), so the text stands clear of both extension lines, its
# dimension line about 9 sheet mm over the stirrup's top edge and above C's
# title, under RIGHT's label line (farm r1: centred over the stirrup, the
# extension lines struck the text; r2: 19 off, its last line ran into C's
# title).
STIRRUP_TEXT_BEYOND = 15.0
STIRRUP_TEXT_OFFSET = 24.0
STIRRUP_TEXT_MACHINE = carriage.block_to_machine(
    (
        STIRRUP_REAR + STIRRUP_TEXT_BEYOND,
        v_block.MARKER_AXIS_Y,
        v_block.DEPTH_MID_Z - STIRRUP_TEXT_OFFSET,
    )
)
STIRRUP_TEXT_UV = (STIRRUP_TEXT_MACHINE[0], -STIRRUP_TEXT_MACHINE[2])
# The stud height's text point, machine mm: on the sheet-left of the rod axis
# in a Right view (machine +Z), away from the wire, mid-height, far enough out
# that the callout's widest line clears the stud's shank.
STUD_TEXT_POINT = (
    carriage.PEN_ROD_X,
    (STUD_LINE[0][1] + STUD_LINE[1][1]) / 2.0,
    carriage.PEN_Z_MID + 13.0,
)
# The rod travel's text point, machine mm: on the sheet-right of the rod axis
# in a Right view (machine -Z), mid-span between the upper guide top and the
# block top, far enough out that the callout's widest line (about 41 sheet mm,
# 82 model mm at 1:2) clears the U guides' noses and stands over open paper
# above the marker.
TRAVEL_TEXT_POINT = (
    carriage.PEN_ROD_X,
    (TRAVEL_LINE[0][1] + TRAVEL_LINE[1][1]) / 2.0,
    carriage.PEN_Z_MID - 60.0,
)

# The stud is set from its measured length (code review C05): the head top
# stands that length less the nominal engagement, ±STUD_TOLERANCE_MM.
_STUD_LESS_TEXT = _decimal(stud.OVERALL_LENGTH - STUD_HEIGHT, STUD_PRECISION)
_STUD_LESS = f"{_STUD_LESS_TEXT} ±{_decimal(STUD_TOLERANCE_MM, STUD_PRECISION)}"
DIMENSION_CALLOUTS = {
    STUD_DIMENSION: f"STUD HEAD\nABOVE ROD TOP:\nSTUD LENGTH\nLESS {_STUD_LESS}",
    NIB_DIMENSION: "NIB PRESET\nBEYOND END FACE",
    YAW_DIMENSION: "MARKER TO\nROD FLAT",
    STIRRUP_DIMENSION: "STIRRUP REAR FACE\nFROM END FACE",
    TRAVEL_DIMENSION: "FREE ROD TRAVEL:\nBLOCK TOP BELOW\nUPPER GUIDE TOP",
}

# Fitter text
_STUD_SETTING = f"THE STUD'S MEASURED LENGTH LESS {_STUD_LESS}"
# Worked example quotes the nominal stud at three places (1.024) so
# 1.024 - .126 = .898 matches the rule and DETAIL A's native reference.
_STUD_LENGTH_TEXT = _decimal(stud.OVERALL_LENGTH, STUD_PRECISION)
_STUD_HEIGHT_TEXT = _decimal(STUD_HEIGHT, STUD_PRECISION)
if round(
    float(_STUD_LENGTH_TEXT) - float(_STUD_LESS_TEXT) - float(_STUD_HEIGHT_TEXT),
    STUD_PRECISION,
):
    raise AssertionError("the stud setting's worked example does not add up")
_STUD_NOMINAL = f"{_STUD_HEIGHT_TEXT} FOR A {_STUD_LENGTH_TEXT} STUD"
_NIB_SETTING = (
    f"{_decimal(NIB_PROTRUSION, NIB_PRECISION)} "
    f"±{_decimal(NIB_TOLERANCE_MM, NIB_PRECISION)}"
)
_YAW_SETTING = f"{YAW_DEG:.0f}° ±{YAW_TOLERANCE_DEG:.0f}°"
_TRAVEL = f"±{_decimal(TRAVEL_TOLERANCE_MM, TRAVEL_PRECISION)}"
_TRAVEL_SETTING = f"{_decimal(TRAVEL_REFERENCE, TRAVEL_PRECISION)} {_TRAVEL}"
# The stirrup setting as its two limits, which the calipers read.
_STIRRUP_SETTING = (
    f"{_decimal(STIRRUP_REAR + STIRRUP_TOLERANCE_MM[0], STIRRUP_PRECISION)} TO "
    f"{_decimal(STIRRUP_REAR + STIRRUP_TOLERANCE_MM[1], STIRRUP_PRECISION)}"
)

# Detail regions (machine mm): centre and radius of each fitter detail.
STUD_DETAIL_CENTRE = (carriage.PEN_ROD_X, STUD_TEXT_POINT[1], carriage.PEN_Z_MID)
STUD_DETAIL_RADIUS = 14.0
_STRAP_FRONT_Z = hanger.HANGER_POS[2] + min(hanger.STRAP_Z)
_HANGER_HEAD_FRONT_Z = _STRAP_FRONT_Z - hanger_screw.HEAD_H
_HANGER_SCREW_TIP_Z = _STRAP_FRONT_Z + hanger_screw.SHANK_LEN
HANGER_DETAIL_CENTRE = (
    hanger.HANGER_POS[0] + hanger.PIN_X,
    hanger.HANGER_POS[1] + hanger.SCREW_Y,
    (_HANGER_HEAD_FRONT_Z + _HANGER_SCREW_TIP_Z) / 2.0,
)
HANGER_DETAIL_RADIUS = (_HANGER_SCREW_TIP_Z - _HANGER_HEAD_FRONT_Z) / 2.0 + 4.0
# DETAIL C is turned so the marker axis reads left to right (nib left): its
# crop centres a little into the block from the paper-end face, so the nib tip
# and the stirrup's corners fall inside the circle and the block's far end is
# cut off.
CARRIAGE_DETAIL_INSET = 5.0
CARRIAGE_DETAIL_CENTRE = carriage.block_to_machine(
    (CARRIAGE_DETAIL_INSET, v_block.MARKER_AXIS_Y, v_block.DEPTH_MID_Z)
)
CARRIAGE_DETAIL_RADIUS = 20.0
# The two points whose sheet direction the turned detail lays along +X.
CARRIAGE_AXIS_POINTS = (carriage.MARKER_POS, CARRIAGE_END_MACHINE)
# In the plan as placed (sheet x = machine X, sheet y = machine -Z) that axis
# runs up and right, so laying it along +X turns the view clockwise by its
# angle; the title says by how much and the drawing proves it on the sheet.
CARRIAGE_TURN_CW_DEG = round(
    math.degrees(
        math.atan2(
            CARRIAGE_AXIS_POINTS[0][2] - CARRIAGE_AXIS_POINTS[1][2],
            CARRIAGE_AXIS_POINTS[1][0] - CARRIAGE_AXIS_POINTS[0][0],
        )
    ),
    6,
)

# DETAIL D, from the front at 1:1: stirrup on the block's paper end, window
# around the marker grip, and thumb screw through the bottom-rail tap to the
# grip (step 3 in place, hidden in the exploded view). Crop runs from thumb
# screw head to block top, centred on the stirrup's depth.
_THUMB_SCREW_HEAD_LOCAL_Y = carriage.MARKER_BOTTOM_LOCAL_Y - carriage.THUMB_SCREW_REACH
STIRRUP_DETAIL_CENTRE = carriage.block_to_machine(
    (
        carriage.FRAME_X_CENTER_LOCAL,
        (_THUMB_SCREW_HEAD_LOCAL_Y + v_block.BLOCK_HEIGHT) / 2.0,
        v_block.DEPTH_MID_Z,
    )
)
STIRRUP_DETAIL_RADIUS = (v_block.BLOCK_HEIGHT - _THUMB_SCREW_HEAD_LOCAL_Y) / 2.0 + 2.0
# DETAIL C's viewing arrow on FRONT points straight down onto the carriage,
# nib-ward of the rod where FRONT has open paper (the strap stands over the
# rod): its tip just over the stirrup's top, which FRONT draws as the
# carriage's top edge, and clear above D's circle, which crests inside the
# stirrup just over the block top.
_STIRRUP_TOP_Y = carriage.block_to_machine((0.0, carriage.FRAME_TOP_LOCAL_Y, 0.0))[1]
CARRIAGE_ARROW_TIP = (
    carriage.PEN_ROD_X - 13.0,
    _STIRRUP_TOP_Y + 1.0,
    carriage.PEN_Z_MID,
)

# A, B and D are circled on the view they enlarge (A and B on RIGHT, D on
# FRONT) and drawn from its direction. C, the turned plan, is named by a
# viewing arrow on FRONT; its title says which way it looks and how it is
# turned.
DETAIL_LETTERS = {"stud": "A", "hanger": "B", "carriage": "C", "stirrup": "D"}
SHEET_TITLES = {
    "carriage": f"VIEW {DETAIL_LETTERS['carriage']} - FROM ABOVE\n"
    f"ROTATED {CARRIAGE_TURN_CW_DEG:g}° CW\nPEN YAW + NIB PRESET\n"
    "+ STIRRUP SETTING\nSCALE 2 : 1",
    "stud": f"DETAIL {DETAIL_LETTERS['stud']}\nSTUD HEIGHT + LOCK\nSCALE 2 : 1",
    "hanger": f"DETAIL {DETAIL_LETTERS['hanger']}\nHANGER MOUNTING\nSCALE 2 : 1",
    "stirrup": f"DETAIL {DETAIL_LETTERS['stirrup']}\nSTIRRUP + THUMB SCREW\nSCALE 1 : 1",
}
# A view scale prints only where it differs from its sheet's scale (rule 9).
VIEW_TITLES = {
    "front": "FRONT",
    "right": "RIGHT",
    "finished": "AS ASSEMBLED",
}
SETTINGS_NOTE = (
    "AS SHIPPED: STUD SET AND LOCKED (DETAIL A); YAW SET, SET SCREW TIGHT; "
    "NIB PRESET, STIRRUP SET, THUMB SCREW FINGER-TIGHT (VIEW C); ROD FREE IN BOTH "
    f"GUIDES. ITEMS {ITEM[HANGER_SCREW]}-{ITEM[HANGER_PIN]} BAGGED WITH "
    "THE SUB-ASSEMBLY; UPPER END OF THE PEN WIRE LEFT LONG, COILED. "
    "NO LUBRICANT, NO THREAD LOCKER."
)

# A step does one thing (rule 22): a numbered step's own sub-steps carry a
# letter (1A, 1B, ...; no I or O), so the step numbers other sheets cite
# (MHA-PN-VN-57's steps 2 and 8, MHA-HA-00's hanger screw lock) stay put.
_HA_WIRE_TIED = ha_steps.step_number("pen-wire-tied")
_HA_NIB = (ha_steps.step_number("nib-set"), ha_steps.step_number("nib-on-paper"))
_BENCH_STEPS = (
    f"1. STUD HEIGHT: MEASURE THE OVERALL LENGTH OF THE STUD (ITEM {ITEM[STUD]}), "
    "THREAD END TO HEAD END.",
    f"1A. RUN THE JAM NUT (ITEM {ITEM[STUD_NUT]}) ONTO THE STUD UP TO THE HEAD.",
    f"1B. SCREW THE STUD INTO THE TOP TAP OF THE ROD (ITEM {ITEM[ROD]}) UNTIL "
    f"ITS HEAD TOP STANDS {_STUD_SETTING} ABOVE THE ROD TOP ({_STUD_NOMINAL}; "
    "DETAIL A).",
    "1C. STUD LOCK: HOLD THE STUD BY ITS HEAD AND TIGHTEN THE JAM NUT DOWN ON "
    f"THE ROD TOP ({STUD_NUT_WRENCH} WRENCH).",
    f"2. PEN WIRE TO STUD EYE: PASS THE LOWER END OF THE PEN WIRE (ITEM "
    f"{ITEM[WIRE]}) THROUGH THE EYE OF THE {_STUD_NAME} (ITEM {ITEM[STUD]}).",
    # A knot round the standing wire is a running noose (#3086): 2B draws it
    # closed on the eye, so the pen's weight cannot close it later and 2C's
    # check reads the knot alone.
    "2A. KNOT THAT END ROUND THE WIRE ABOVE THE EYE.",
    "2B. SLIDE THE KNOT DOWN UNTIL THE LOOP CLOSES ON THE EYE.",
    "2C. CHECK: THE KNOT DOES NOT SLIP UNDER A LIGHT PULL BY HAND.",
    "2D. TRIM THE TAIL CLOSE TO THE KNOT; THE UPPER END STAYS LONG.",
    f"3. STIRRUP: SLIDE THE STIRRUP (ITEM {ITEM[FRAME]}) ONTO THE V-BLOCK "
    f"(ITEM {ITEM[V_BLOCK]}) OVER THE BLOCK'S END FACE AT THE NIB END "
    "(VIEW C).",
    f"3A. START THE THUMB SCREW (ITEM {ITEM[THUMB_SCREW]}) UP INTO THE "
    "STIRRUP'S BOTTOM-RAIL TAP (DETAIL D).",
    f"4. DROP THE TURNED PIVOT OF THE ROD (ITEM {ITEM[ROD]}) INTO THE BORE OF "
    f"THE V-BLOCK (ITEM {ITEM[V_BLOCK]}), SQUARE SHOULDER DOWN ON THE BLOCK TOP.",
    f"4A. PEN YAW: TURN THE V-BLOCK (ITEM {ITEM[V_BLOCK]}) UNTIL ITS V STANDS "
    f"{_YAW_SETTING} TO A FLAT OF THE ROD (ITEM {ITEM[ROD]}) (VIEW C; "
    "PROTRACTOR ON THE BLOCK SIDE AND THE FLAT).",
    f"4B. TIGHTEN THE CUP-POINT SET SCREW (ITEM {ITEM[ROD_SET_SCREW]}) IN THE "
    f"BLOCK'S FRONT-FACE TAP ({ROD_SET_SCREW_KEY} IN HEX KEY).",
    f"5. NIB PRESET: MARKER (ITEM {ITEM[MARKER]}, CONSUMABLE), CAP OFF, NIB "
    "FIRST INTO THE V AND THROUGH THE STIRRUP WINDOW UNTIL THE NIB TIP STANDS "
    f"{_NIB_SETTING} BEYOND THE END FACE ALONG THE MARKER AXIS (VIEW C).",
    "5A. TIGHTEN THE THUMB SCREW FINGER-TIGHT WITH THE STIRRUP'S PAPER FACE "
    "NOT PROUD OF THE END FACE AND ITS REAR FACE "
    f"{_STIRRUP_SETTING} FROM THE END FACE (VIEW C, CALIPERS): ITS TIP CLAMPS "
    "THE GRIP INTO THE V AND THE STIRRUP ON THE BLOCK.",
    "5B. CHECK: THE MARKER DOES NOT SLIDE OR TURN IN THE V BY HAND, AND THE "
    f"NIB STILL STANDS {_NIB_SETTING} BEYOND THE END FACE (VIEW C).",
    "5C. CHECK: THE STIRRUP'S REAR FACE STILL STANDS "
    f"{_STIRRUP_SETTING} FROM THE END FACE (VIEW C, CALIPERS).",
    "5D. CHECK: WITH A SQUARE'S BLADE ON EDGE ACROSS THE STIRRUP'S TWO SIDE "
    "RAILS AND THE BLOCK'S END FACE BETWEEN THE MARKER AND THE STIRRUP'S TOP "
    "RAIL, NO LIGHT SHOWS BETWEEN THE BLADE AND THE END FACE (THE STIRRUP NOT "
    "PROUD).",
    "5E. IF ANY CHECK FAILS, SLACKEN THE THUMB SCREW AND REPEAT 5-5D.",
    f"6. INTO THE GUIDES: ENTER THE SQUARE OF THE ROD (ITEM {ITEM[ROD]}) INTO BOTH U GUIDES OF THE "
    f"HANGER (ITEM {ITEM[HANGER]}) FROM THEIR OPEN FRONT ENDS, THE {_BELOW_GUIDE} "
    "BELOW THE LOWER GUIDE.",
)
_MACHINE_STEPS = (
    f"7. HANGER MOUNTING: FASTEN THE HANGER (ITEM {ITEM[HANGER]}) TO THE "
    f"MHA-MG-08 WHEEL BAR WITH BOTH FILLISTER SCREWS (ITEM {ITEM[HANGER_SCREW]}), "
    "HEADS ON THE STRAP U-GUIDE (ROD) SIDE (DETAIL B), SNUG ONLY.",
    "7A. SET THE STRAP TOP FLUSH WITH THE MHA-MG-08 BAR TOP.",
    "7B. SQUARE THE ROD (ITEM 2) TO THE MHA-MG-08 BAR TOP WITH A SQUARE.",
    f"7C. TIGHTEN BOTH FILLISTER SCREWS (ITEM {ITEM[HANGER_SCREW]}) FIRM.",
    f"7D. MATCH-DRILL {_inch(hanger_pin.PIN_DIA)} {_decimal(hanger_pin.BAR_EMBED_DEPTH, 2)} "
    f"DEEP INTO MHA-MG-08 THROUGH ITEM {ITEM[HANGER]}'S TWO "
    f"{hanger.PIN_PILOT_DRILL} PILOT HOLES (MHA-MG-08 NOTE 2, MHA-PN-02 NOTE 3).",
    f"7E. REMOVE BOTH SCREWS (ITEM {ITEM[HANGER_SCREW]}) AND LIFT ITEM "
    f"{ITEM[HANGER]} OFF MHA-MG-08.",
    f"7F. OPEN BOTH STRAP PIN HOLES TO {hanger.PIN_HOLE_DRILL} "
    f"(SLIP FIT ON ITEM {ITEM[HANGER_PIN]}).",
    "7G. DEBURR ALL FOUR PIN-HOLE MOUTHS.",
    f"7H. DEGREASE BOTH PINS (ITEM {ITEM[HANGER_PIN]}) AND MHA-MG-08'S BLIND HOLES.",
    f"7J. LIGHTLY WAX ITEM {ITEM[HANGER]}'S {hanger.PIN_HOLE_DRILL} HOLE BORES "
    "AND REAR FACE AROUND THEM TO KEEP LOCTITE 638 OFF THE SLIP LANDS.",
    f"7K. COAT ONLY THE BOTTOM .22 OF EACH PIN (ITEM {ITEM[HANGER_PIN]}) — NOT "
    "THE BLIND HOLES — WITH LOCTITE 638.",
    f"7L. SEAT BOTH PINS (ITEM {ITEM[HANGER_PIN]}) STRAIGHT TO THE MHA-MG-08 "
    "HOLE FLOORS (UNCOATED TOP SHANKS PROTRUDING .12).",
    "7M. WIPE SQUEEZE-OUT OFF THE MHA-MG-08 FACE AND BOTH PROTRUDING PIN SHANKS RIGHT AWAY.",
    f"7N. AT ONCE BEFORE CURE, SEAT THE WAXED ITEM {ITEM[HANGER]} OVER BOTH "
    "PROTRUDING PIN SHANKS FLUSH ON MHA-MG-08.",
    "7P. SQUARE THE ROD (ITEM 2) TO THE MHA-MG-08 BAR TOP WITH A SQUARE.",
    f"7Q. TIGHTEN BOTH FILLISTER SCREWS (ITEM {ITEM[HANGER_SCREW]}) FIRM "
    "(CLAMPING THE STRAP TO HOLD BOTH PINS SQUARE AND ON PITCH DURING CURE).",
    "7R. CURE 24 H UNDISTURBED WITH THE HANGER CLAMPED IN PLACE.",
    f"7S. CHECK AFTER THE 24 H CURE: REMOVE BOTH SCREWS (ITEM {ITEM[HANGER_SCREW]}) "
    f"AND LIFT ITEM {ITEM[HANGER]} CLEANLY OFF BOTH PINS BY HAND.",
    f"7T. CHECK: NEITHER PIN (ITEM {ITEM[HANGER_PIN]}) TURNS OR SLIDES IN "
    "MHA-MG-08 BY HAND.",
    f"7U. RE-SEAT ITEM {ITEM[HANGER]} OVER BOTH PINS FLUSH ON MHA-MG-08.",
    f"7V. INSTALL AND TIGHTEN BOTH FILLISTER SCREWS (ITEM {ITEM[HANGER_SCREW]}) "
    "FIRM, HEADS ON THE STRAP U-GUIDE (ROD) SIDE (DETAIL B).",
    "7W. CHECK: THE SQUARE ON THE BAR TOP READS THE ROD SQUARE TO IT AND "
    "THE HANGER DOES NOT MOVE BY HAND.",
    "8. TIE THE UPPER END OF THE PEN WIRE TO THE MHA-MG-05 WHEEL RIM PER "
    f"MHA-HA-00 STEP {_HA_WIRE_TIED}.",
    f"8A. SET THE NIB TO PAPER PER MHA-HA-00 STEPS {_HA_NIB[0]}-{_HA_NIB[1]}.",
    "8B. TO CHANGE A DRY MARKER, SLACKEN THE THUMB SCREW (ITEM "
    f"{ITEM[THUMB_SCREW]}).",
    f"8C. PULL THE OLD MARKER (ITEM {ITEM[MARKER]}) OUT OF THE V.",
    "8D. FIT THE NEW MARKER PER STEPS 5-5E.",
    "8E. SET ITS NIB TO PAPER PER STEP 8A.",
)
STEP_SECTIONS = (("AT THE BENCH", _BENCH_STEPS), ("AT MHA-HA-00", _MACHINE_STEPS))
ASSEMBLY_STEPS = (*_BENCH_STEPS, *_MACHINE_STEPS)
ASSEMBLY_CHECKS = (
    f"THE ROD SLIDES FREELY THROUGH BOTH GUIDES OVER ITS {_TRAVEL} TRAVEL "
    f"(RIGHT VIEW: BLOCK TOP {_TRAVEL_SETTING} BELOW THE UPPER GUIDE TOP) "
    f"AND FALLS UNDER THE WEIGHT OF ITEMS {_FREE_FALL_ITEMS[0]}-"
    f"{_FREE_FALL_ITEMS[-1]} WHEN LIFTED AND RELEASED.",
    "THE V-BLOCK DOES NOT TURN ON THE PIVOT BY HAND, AND THE YAW STILL "
    f"READS {_YAW_SETTING} (VIEW C) AFTER TRYING IT.",
    f"STUD JAM NUT (ITEM {ITEM[STUD_NUT]}) AND BOTH HANGER SCREWS "
    f"(ITEM {ITEM[HANGER_SCREW]}) TIGHT; NEITHER THE STUD NOR THE HANGER "
    "MOVES BY HAND.",
    "A SQUARE ON THE BAR TOP STILL READS THE ROD SQUARE TO IT.",
)

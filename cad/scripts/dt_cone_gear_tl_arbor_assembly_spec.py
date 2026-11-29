r"""Pure-data contract for the keyed arbor kit (MHA-DT-03-TL-05), a shop fixture.

Issue #2465: the keyed tooth-cutting arbor MHA-DT-03-TL-03 with its bonded key
MHA-DT-03-TL-06, the three backing collars MHA-DT-03-TL-04 and the 1/4-28 nut
MHA-DT-03-TL-VN-50. The ``_tl_`` stem keeps the kit out of every machine
assembly and BOM (``_buildgraph.is_shop_fixture``); it exists so its parts
belong to a registered assembly (test_part_coverage.py) and carry a fitting
sheet.

Kit frame = the arbor's frame (axis +Z, z = 0 the grip's end face, the
keyseat on +X). The kit shows the 64T setup: the key on the keyseat floor,
its square end on the end radius's centre line; the Ø1.75 collar where the
64T's far face stands; the nut on it. The other two collars wait on the axis
beyond the arbor's end. Every part is fixed (0 DOF).
"""

from __future__ import annotations

import math
import textwrap

import _config
import dt_cone_gear_tl_arbor_collar_spec as collar
import dt_cone_gear_tl_arbor_key_spec as key
import dt_cone_gear_tl_keyed_arbor_spec as arbor
import dt_cone_gear_tl_vn_arbor_nut_spec as nut
import dt_crank_drive_gear_spec as crank
from _printed_tolerance import printed_band_mm

ASM_NAME = "dt-cone-gear-tl-arbor"
INCH = arbor.INCH

ARBOR = arbor.PART_NAME
COLLAR = collar.PART_NAME
KEY = key.PART_NAME
NUT = "dt-cone-gear-tl-vn-arbor-nut"


def member(configuration: str) -> str:
    """The logical BOM family of one collar member."""
    return f"{COLLAR}--{configuration}"


# BOM order = insertion order: the steps cite these item numbers.
BOM_ORDER: tuple[str, ...] = (
    ARBOR,
    *(member(name) for name in collar.CONFIGURATIONS),
    KEY,
    NUT,
)
BOM_ITEMS: dict[str, str] = {stem: str(i + 1) for i, stem in enumerate(BOM_ORDER)}
MEMBER_IDENTITIES: dict[str, tuple[str, str | None]] = {
    member(name): (COLLAR, name) for name in collar.CONFIGURATIONS
}
COMPONENT_IDENTITIES: dict[str, tuple[str, str | None]] = {
    stem: MEMBER_IDENTITIES.get(stem, (stem, None)) for stem in BOM_ORDER
}
NUMBERS: dict[str, str] = {
    ARBOR: arbor.PART_NUMBER,
    **{member(name): collar.PART_NUMBER for name in collar.CONFIGURATIONS},
    KEY: key.PART_NUMBER,
    NUT: str(_config.parts("dt-cone-gear-tl-vn-arbor-nut")["number"]),
}
# The three collars are members of one tabulated drawing, one sheet each
# (dt_cone_gear_tl_arbor_collar_spec.SHEET_NAMES): each row names its own
# sheet of TL-04, so a row identifies one part drawing (machinist review of
# farm 20261113T071241685Z).
_COLLAR_SHORT = collar.PART_NUMBER.removeprefix("MHA-DT-03-")
if _COLLAR_SHORT == collar.PART_NUMBER:
    raise AssertionError("the collar no longer shares the kit's MHA-DT-03 prefix")
COLLAR_SHEETS: dict[str, int] = {
    name: index + 1 for index, name in enumerate(collar.CONFIGURATIONS)
}
if collar.SHEET_NAMES != tuple(f"COLLAR {name}" for name in collar.CONFIGURATIONS):
    raise AssertionError("TL-04's sheets no longer run in member order")
# The key's cut length as its sheet prints it (.XX, no leading zero).
_KEY_LENGTH_TEXT = f"{key.LENGTH / arbor.INCH:.{key.LENGTH_PLACES}f}".lstrip("0")
BOM_DESCRIPTIONS: dict[str, str] = {
    ARBOR: "KEYED CUTTING ARBOR",
    **{
        member(name): (
            f"{collar.CONFIGURATION_DESCRIPTIONS[name]}, "
            f"{_COLLAR_SHORT} SHEET {COLLAR_SHEETS[name]}"
        )
        for name in collar.CONFIGURATIONS
    },
    KEY: f"ARBOR KEY, 1/16 SQ X {_KEY_LENGTH_TEXT}",
    NUT: f"HEX NUT {nut.THREAD}, McMASTER-CARR {nut.SKU}",
}

# --- Poses (kit frame, mm; rows are each part's X/Y/Z images) ---------------------
IDENTITY_ROWS = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
KIT_COLLAR = collar.CONFIGURATIONS[0]
if arbor.COLLAR_BY_GEAR[f"{arbor.crank.TEETH}T"] != len(arbor.COLLAR_DIAS) - 1:
    raise AssertionError("the kit's 64T setup no longer takes the largest collar")
BLANK_FACE_Z = arbor.SHOULDER_Z + arbor.KIT_BLANK_FACE
COLLAR_FAR_Z = BLANK_FACE_Z + collar.LENGTH
SPARE_GAP = 0.25 * INCH
SPARE_START_Z = arbor.ARBOR_END_Z + 2.0 * SPARE_GAP
POSITIONS: dict[str, tuple[float, float, float]] = {
    ARBOR: (0.0, 0.0, 0.0),
    member(collar.CONFIGURATIONS[0]): (0.0, 0.0, BLANK_FACE_Z),
    member(collar.CONFIGURATIONS[1]): (0.0, 0.0, SPARE_START_Z),
    member(collar.CONFIGURATIONS[2]): (
        0.0,
        0.0,
        SPARE_START_Z + collar.LENGTH + SPARE_GAP,
    ),
    KEY: (key.FLOOR_OFFSET_MM, 0.0, key.END_Z_MM),
    NUT: (0.0, 0.0, COLLAR_FAR_Z),
}
if COLLAR_FAR_Z + nut.THICKNESS > arbor.ARBOR_END_Z:
    raise AssertionError("the kit's nut runs off the arbor's thread")
if key.END_Z_MM + key.LENGTH >= BLANK_FACE_Z:
    raise AssertionError("the kit's key reaches the collar")

# --- The first cut's index ---------------------------------------------------------
# Both gear families centre a TOOTH, not a gap, on the keyway's centreline
# (+X): the cone gears cut each gap half a pitch either side of it (the core
# gap rotated by pi/N, _cone_gear_native.native_gap_segments; the keyway
# clock in dt_cone_gear_spec), so a cone blank is indexed half a pitch,
# either way, from the key on the cutter's radius before the first cut
# (Codjiflo review of #2664: none would cut the first space on the keyway).
#
# The 64T (MHA-DT-07) is indexed 2.27°, not half a pitch, and rightly. Its
# teeth are straight and inclined beta = 12.02° right hand: each space is a
# prism the cutter makes in one straight pass (straight_gash). The cutter's plane
# crosses the gear axis at one station, TOOTH_SPACE_CROSSING (.07) from the
# chamfered bore face (z = 0; the gear data's row), a quarter face short of
# mid-face, and there the space it cuts is centred on the radius pointing at
# the cutter. Along its straight tooth line a space's centre slides round the
# pitch circle, counter-clockwise about +z as z grows (right hand), by
# asin((F/2 - crossing) tan(beta) / R) = CRANK_MIDFACE_DRIFT_DEG (.54°) from
# that station to mid-face. The model (dt_crank_drive_gear_spec.TOOTH_SPACE,
# straight_gash.midface_gap_azimuth_rad) centres a TOOTH on the keyway at
# mid-face on the pitch circle, the phase the 16T meshes against, so its
# spaces' mid-face centres stand half a pitch (2.81°) either side of the key
# and the seed space's centre at the crossing stands 2.81 - .54 = 2.27°
# counter-clockwise about +z from it. With the key on the cutter's radius,
# turning the blank -2.27° about +z (counter-clockwise seen from the
# chamfered face, which looks along +z) carries that space under the cutter.
# So the model's index puts a tooth on the key at the blank's mid-face, where
# the 64T's tooth is centred on it; at the cutter's station it is .54° off.
# Half a pitch on the 64T would leave its mid-face tooth .54° off the key,
# over the arbor's setting allowance (KEY_SETTING_ALLOWANCE_DEG): the model's
# phase, not a function.
#
# Nothing in the machine reads the 64T's tooth-to-key clock (fit audit part 2,
# B13; drawing-guidelines rule 4: a setting nothing needs takes no
# requirement). The 16T it meshes is match-drilled to MHA-DT-11 wherever it
# meshes (MHA-DT-00 step 4M; dt_crank_pinion_spec's retention pin), so any
# 64T phase on the key is taken up there, and error_budget's crank index
# (timebase.crank_index_deg) is the crank arm's stop repeatability, not this
# clock. So the 64T row prints no index (NONE, NOT CLOCKED: restoration
# round 1, 2026-11-25; the machinist review read "2.27° REF" beside "ANY
# INDEX SERVES" as two instructions); the cone rows keep theirs (a keyed
# cone gear's clock reaches the pen). CRANK_FIRST_INDEX_DEG and
# CRANK_FIRST_INDEX_SENSE stay as the model's phase (the test checks the cut
# against them).
CONE_FIRST_INDEX_PITCHES = 0.5
CRANK_MIDFACE_DRIFT_DEG = math.degrees(
    math.asin(
        (crank.FACE_WIDTH / 2.0 - crank.TOOTH_SPACE_CROSSING)
        * math.tan(math.radians(crank.TOOTH_INCLINATION_DEG))
        / (crank.PITCH_DIA / 2.0)
    )
)
if (
    abs(
        math.degrees(crank.TOOTH_SPACE.azimuth_rad)
        + CRANK_MIDFACE_DRIFT_DEG
        - 180.0 / crank.TEETH
    )
    > 1e-9
):
    raise AssertionError("the 64T's model no longer centres a tooth on +X at mid-face")
CRANK_FIRST_INDEX_DEG = round(math.degrees(crank.TOOTH_SPACE.azimuth_rad), 2)
CRANK_FIRST_INDEX_SENSE = "CCW FROM CHAMFERED FACE"
CRANK_NOT_CLOCKED = ("NONE", "NOT CLOCKED")


def cone_first_index_deg(teeth: int) -> float:
    """A cone blank's first index, degrees as printed (either way)."""
    return round(CONE_FIRST_INDEX_PITCHES * 360.0 / teeth, 2)


def blank_teeth(tag: str) -> int:
    """Tooth count of a keyed blank's tag (``T030`` or ``64T``)."""
    return int(tag[1:]) if tag.startswith("T") else int(tag.removesuffix("T"))


def blank_collar(tag: str) -> str:
    """The collar member that backs blank ``tag``."""
    (name,) = (
        name
        for name in collar.CONFIGURATIONS
        if tag in collar.GEARS_BY_CONFIGURATION[name]
    )
    return name


# --- The machine the kit is set on ------------------------------------------------
# machining-dfm.md (cutter plan; crossed crank pair): the involute cutter runs
# on a stub arbor in the PM-30MV's VERTICAL spindle, so its plane is
# horizontal; the BS-0's axis lies along the table (raised 12° in the
# vertical plane through it for the 64T); the cutter cuts on the operator's
# side of the blank, its plane through the head's axis (for the 64T, at the
# crossing station). The space it cuts is centred on the horizontal radius
# from the axis toward the operator: the steps name that direction AT THE
# CUTTER (machinist review of farm 20261114T203106731Z: "toward you" is tied
# to nothing on the sheet). Directions here are angles about the head's axis
# in its transverse plane: 0 at the cutter, 90 straight up.
CUTTER_SIDE_DEG = 0.0
POINTING_DEG: dict[str, float] = {
    "AT THE CUTTER": CUTTER_SIDE_DEG,
    "AWAY FROM THE CUTTER": CUTTER_SIDE_DEG + 180.0,
}

# --- The hold ------------------------------------------------------------------------
# The BS-0's 3-jaw grips item 1's Ø.62 grip, its jaw faces on the grip's
# step, for the clock and for the whole mount (Codjiflo P2 on #2664: an arbor
# set between centres would ride the head centre and its dog alone while the
# tailstock is backed off for the blank, and the clock just set could
# shift). The chuck holds it while the blank, its collar and item 6 go on, so
# the clock set on the bare key survives. A cone blank then takes the
# tailstock centre in item 1's threaded-end centre hole, brought in after
# item 6 is tight; the 64T's raised head leaves no room for one.
CONE_NUMBER = str(_config.parts("dt-cone-gear")["number"])

# --- The key's clock on the cutter -------------------------------------------------
# Set before the blank goes on: the key lies wholly under every blank
# (dt_cone_gear_tl_keyed_arbor_spec), so nothing touches it once one is on
# (Codjiflo P1 on #2664). Its side faces lie w/2 either side of its centre
# plane, which holds the axis. With the key pointed away from the cutter,
# roughly level, a test indicator in the spindle is zeroed on its upper side
# face at radius r from the axis; the head turns exactly 180° (20 crank
# turns), bringing the other side face up and the key toward the cutter;
# the indicator crosses over item 1 by the cross feed and comes back down to
# the same Z DRO reading on that face, at the mirrored radius. With the
# centre plane e off level, the first touch stood r sin(e) above a level
# face's height and the second stands r sin(e) below it, so the reading is
# 2 r sin(e), whatever w is: equal readings put the centre plane level
# through the axis, the key straight at the cutter, on its radius, or
# straight away from it. A level key is never a quarter turn from the
# cutter (Codjiflo P1 on #2664): the head turns half a turn only if the key
# points away. Turning the head until the indicator reads half
# its reading levels that face (the remedy). Only Y and Z move between the
# touches, so on the 64T's raised head both touches share their axial term
# at one table X and the reading is 2 r sin(e) / cos(12°), only finer. The
# least radius a side face shows is the keyseat's edge. The .001 band at the
# shop's indicator row holds the key's clock well inside the arbor's setting
# allowance, which the index then shares. The head's spindle is then locked
# while the blank, its collar and item 6 go on, and unlocked to index.
KEY_SIDE_READING = 0.001 * INCH
KEY_SIDE_LEVER_MIN = arbor.KEYSEAT_EDGE_DEPTH_MIN + arbor.KEYSEAT_FLOOR_MAX
KEY_CLOCK_FROM_READING_DEG = math.degrees(KEY_SIDE_READING / (2.0 * KEY_SIDE_LEVER_MIN))
if KEY_CLOCK_FROM_READING_DEG >= arbor.KEY_SETTING_ALLOWANCE_DEG / 2.0:
    raise AssertionError("the key's side-face reading spends half the clock allowance")

# --- The blank the views show -------------------------------------------------------
# No blank is in the kit, but the views show the 64T's (this sheet's setup) in
# phantom where it goes (rule 22: order and facing): seated on item 1's
# shoulder under item 2, as MHA-DT-03-TL-00's sheets show the dividing head
# they fit. Its chamfered bore face goes toward item 2: that chamfer's mouth
# can reach past the Ø.50 shoulder at their limits, leaving that face nothing
# to bear on there; the plain face bears flat on the shoulder, and item 2's
# face covers the mouth.
SHOWN_BLANK = arbor.KEYED_GEARS[-1]
SHOWN_BLANK_OD = crank.OUTSIDE_DIA
SHOWN_BLANK_FACE = arbor.KIT_BLANK_FACE
CHAMFER_MOUTH_MAX_DIA = (
    crank.BORE_DIA + max(crank.BORE_DIA_BAND) + 2.0 * crank.BORE_SOUTH_CHAMFER_MAX
)
SHOULDER_MIN_DIA = arbor.STANDOFF_DIA - printed_band_mm(2, unit=arbor.UNIT)
if CHAMFER_MOUTH_MAX_DIA <= SHOULDER_MIN_DIA:
    raise AssertionError("the 64T's chamfered face always bears on the shoulder")
if CHAMFER_MOUTH_MAX_DIA >= collar.OD_BY_CONFIGURATION[KIT_COLLAR]:
    raise AssertionError("item 2 no longer covers the 64T's chamfer mouth")
CHAMFERED_FACE_TOWARD = (
    f"CHAMFERED BORE FACE TOWARD ITEM {BOM_ITEMS[member(KIT_COLLAR)]}"
)
SHOWN_BLANK_LABEL = "\n".join(
    (f"{SHOWN_BLANK.number} {crank.TEETH}T BLANK, NOT IN KIT", CHAMFERED_FACE_TOWARD)
)
_SEAT_TEXT = "Ø" + arbor.inch_text(
    arbor.SEAT_DIA, arbor.DRAWING_PRECISION_BY_NAME["SeatDia"]
)

# --- Sheet words ------------------------------------------------------------------
# The setup table (sheet 1, under the parts list): a ruled table, a row per
# blank by drawing number and tooth count, the collar item that backs it and
# its first index's angle and direction (rule 22's setting table; machinist
# review of farm 20261113T204539922Z: prose lines are not a table). The
# index's acceptance is the title block's angle, set on the dividing head's
# own dial (the last fitting step). The title names the station every
# printed index centres a tooth on the key at: each cone blank's mid-face.
# The 64T row reads NONE under FIRST INDEX and NOT CLOCKED under DIRECTION
# (fit audit part 2, B13; restoration round 1, 2026-11-25): its clock is read
# by nothing, so it takes no index, and step 23's "TURN THE DIVIDING HEAD BY
# THE BLANK'S FIRST INDEX" turns it by none. CRANK_FIRST_INDEX_DEG and
# CRANK_FIRST_INDEX_SENSE stay the model's phase (the test checks the cut
# against them).
SETUP_TABLE_TITLE = "\n".join(
    (
        "SETUP TABLE: EACH BLANK'S COLLAR AND FIRST INDEX",
        f"(EACH {CONE_NUMBER} FIRST INDEX CENTRES A TOOTH ON ITEM {BOM_ITEMS[KEY]} "
        "AT MID-FACE)",
    )
)
# Collar cells read "ITEM n" under COLLAR, and the 64T's cells read NONE and
# NOT CLOCKED, so every cell prints on one line.
SETUP_TABLE_HEADER = ("BLANK", "TEETH", "COLLAR", "FIRST INDEX", "DIRECTION")


def _first_index(tag: str) -> tuple[str, str]:
    """A blank's first index as the table prints it: angle and direction."""
    if tag.startswith("T"):
        return f"{cone_first_index_deg(blank_teeth(tag)):.2f}°", "EITHER WAY"
    return CRANK_NOT_CLOCKED


SETUP_TABLE_ROWS: tuple[tuple[str, ...], ...] = tuple(
    (
        _blank.number,
        str(blank_teeth(_blank.tag)),
        f"ITEM {BOM_ITEMS[member(blank_collar(_blank.tag))]}",
        *_first_index(_blank.tag),
    )
    for _blank in arbor.KEYED_GEARS
)

# Fitting steps (sheet 2, beside the exploded view): one action each, each
# retention or setting followed by its check (rules 22, 23). LOCTITE 638 is
# a consumable: degrease, coat the key (never the keyseat), keep it off the
# seat the blanks slide on, cure before the first cut. Ends and surfaces are
# named by the features the views show, not by a view the package does not
# label (machinist review of farm 20261113T171903293Z).
_K, _A, _N = (BOM_ITEMS[s] for s in (KEY, ARBOR, NUT))
_READING = arbor.inch_text(KEY_SIDE_READING, 3)
_AWAY = "AWAY FROM THE CUTTER"
if _AWAY not in POINTING_DEG:
    raise AssertionError("the steps' pointing words are not a declared direction")
# The key's clock (above): set on its own two side faces before the blank
# goes on, touched in turn by one test indicator at one height, the dividing
# head turned half a turn between them (the cutter's centre plane is nothing a
# builder can touch; machinist review of farm 20261113T204539922Z); then a
# half turn, only if it points away, brings it to the cutter. Rule 26's
# private phrases (BY EYE among them) appear in no step. The work holder is
# the shop's BS-0 dividing head (shop-equipment machines.toml), named so in
# every step, and the indicator rides the MILL SPINDLE (machinist round 1,
# farm 20261125T180203935Z: "THE HEAD" and "THE SPINDLE" read either way).
_FITTING: tuple[str, ...] = (
    f"DEGREASE ITEM {_K} AND ITEM {_A}'S KEYSEAT.",
    f"COAT ITEM {_K} WITH {arbor.KEY_BOND}.",
    f"PUSH ITEM {_K} INTO ITEM {_A}'S KEYSEAT, ITS CHAMFERED EDGES DOWN, AGAINST "
    f"THE KEYSEAT'S END NEAREST ITEM {_A}'S SHOULDER.",
    f"WIPE ALL {arbor.KEY_BOND} OFF ITEM {_A}'S {_SEAT_TEXT} SEAT, LEAVING THE "
    "KEYSEAT FILLED.",
    "LET THE BOND CURE 24 H.",
    f"CHECK: ITEM {_K} DOES NOT MOVE BY HAND.",
    f"GRIP ITEM {_A}'S Ø.62 END IN THE DIVIDING HEAD'S 3-JAW CHUCK AGAINST ITS "
    f"STEP, ONLY ITEM {_K} ON IT.",
    f"TURN THE DIVIDING HEAD UNTIL ITEM {_K} POINTS {_AWAY}, ROUGHLY LEVEL.",
    f"ZERO A TEST INDICATOR, HELD IN THE MILL SPINDLE, ON ITEM {_K}'S UPPER SIDE "
    "FACE.",
)
ZERO_STEP = len(_FITTING)
DRO_STEP = ZERO_STEP + 1
_SETTING: tuple[str, ...] = (
    "NOTE THE Z DRO READING.",
    "TURN THE DIVIDING HEAD 180°.",
    f"CARRY THE INDICATOR OVER ITEM {_A} TO ITEM {_K}'S UPPER SIDE FACE BY Y AND "
    f"Z ONLY, BACK AT THE STEP {DRO_STEP} Z DRO READING.",
    f"CHECK: THE INDICATOR READS ZERO WITHIN {_READING}.",
)
CHECK_STEP = ZERO_STEP + len(_SETTING)
_SETTING += (
    f"IF STEP {CHECK_STEP} FAILS, TURN THE DIVIDING HEAD UNTIL THE INDICATOR READS "
    f"HALF ITS STEP {CHECK_STEP} READING AND REPEAT FROM STEP {ZERO_STEP}.",
    f"IF ITEM {_K} POINTS {_AWAY}, TURN THE DIVIDING HEAD 180°.",
    "LOCK THE DIVIDING HEAD'S SPINDLE.",
    f"SLIDE THE BLANK ONTO ITEM {_A} OVER ITEM {_K}, AGAINST ITEM {_A}'S SHOULDER.",
    f"SLIDE THE BLANK'S COLLAR (SETUP TABLE) ONTO ITEM {_A} AGAINST THE BLANK.",
    f"TIGHTEN ITEM {_N} AGAINST THE COLLAR.",
    f"FOR AN {CONE_NUMBER} BLANK, RUN THE TAILSTOCK CENTRE INTO ITEM {_A}'S "
    "THREADED-END CENTRE HOLE.",
    "CHECK: THE BLANK DOES NOT TURN OR SLIDE BY HAND.",
    "UNLOCK THE DIVIDING HEAD'S SPINDLE.",
    "TURN THE DIVIDING HEAD BY THE BLANK'S FIRST INDEX (SETUP TABLE).",
)
_STEPS: tuple[str, ...] = (*_FITTING, *_SETTING)
INDEX_STEP = len(_STEPS)
STEP_WIDTH = 66  # characters a printed line, inside the sheet's right border


def _numbered(steps: tuple[str, ...]) -> tuple[str, ...]:
    lines: list[str] = []
    for number, step in enumerate(steps, start=1):
        head = f"{number}. "
        lines += textwrap.wrap(
            step,
            STEP_WIDTH,
            initial_indent=head,
            subsequent_indent=" " * len(head),
        )
    return tuple(lines)


ASSEMBLY_STEPS = "\n".join(
    ("FITTING STEPS (PARTS LIST AND SETUP TABLE ON SHEET 1)", *_numbered(_STEPS))
)

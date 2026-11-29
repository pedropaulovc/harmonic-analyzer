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
# The key's cut length as its sheet prints it.
_KEY_LENGTH_TEXT = arbor.inch_text(key.LENGTH, key.LENGTH_PLACES)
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

# Poses (kit frame, mm; rows are each part's X/Y/Z images)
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

# First-cut indexing.
# Both gear families center a tooth on the +X keyway centerline: cone blanks
# index half a pitch either way from the key before the first cut
# (_cone_gear_native.native_gap_segments, dt_cone_gear_spec; Codjiflo #2664).
#
# For the 64T (MHA-DT-07), straight teeth inclined beta = 12.02 deg RH drift
# CCW about +z as z increases. The cutter plane crosses the gear axis at
# TOOTH_SPACE_CROSSING (.07 from the chamfered face z = 0), so from crossing to
# mid-face the gap center shifts by asin((F/2 - crossing) * tan(beta) / R) =
# CRANK_MIDFACE_DRIFT_DEG (.54 deg). Centering a tooth on +X at mid-face places
# the seed space 2.81 - .54 = 2.27 deg CCW about +z at the crossing (turn the
# blank -2.27 deg about +z, CCW viewed from the chamfered face).
#
# Because the mating 16T is match-drilled to MHA-DT-11 at assembly (MHA-DT-00
# step 4M) and timebase.crank_index_deg tracks crank-arm stop repeatability,
# nothing reads the 64T tooth-to-key clock (fit audit part 2 B13, rule 4;
# restoration round 1, 2026-11-25). The setup table prints NONE / NOT CLOCKED
# for 64T while cone blanks keep their first index. CRANK_FIRST_INDEX_DEG and
# CRANK_FIRST_INDEX_SENSE remain for cut-model tests.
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


# Machine setup (machining-dfm.md): involute cutter runs on a stub arbor in the
# PM-30MV vertical spindle (horizontal cutter plane); BS-0 axis lies along the
# table (tilted 12 deg vertically for 64T). Cutter enters on the operator side
# (AT THE CUTTER; machinist review farm 20261114T203106731Z). Angles below are
# in the head's transverse plane: 0 at the cutter, 90 straight up.
CUTTER_SIDE_DEG = 0.0
POINTING_DEG: dict[str, float] = {
    "AT THE CUTTER": CUTTER_SIDE_DEG,
    "AWAY FROM THE CUTTER": CUTTER_SIDE_DEG + 180.0,
}

# Workholding: BS-0 3-jaw grips item 1's Ø.62 end against its step throughout
# clocking and blank mounting (Codjiflo P2 #2664: mounting between centers
# risks losing clock when retracting the tailstock). Cone blanks add the
# tailstock center in item 1's threaded end after tightening item 6; the raised
# 64T head leaves no tailstock clearance.
CONE_NUMBER = str(_config.parts("dt-cone-gear")["number"])

# Key clocking (before mounting the blank, since every blank covers the key;
# Codjiflo P1 #2664). With the key roughly level away from the cutter, zero a
# spindle test indicator on its upper side face at radius r, rotate the dividing
# head 180 deg (20 crank turns), cross over in Y and return to the same Z DRO
# reading on the opposite side face. An angular error e gives 2*r*sin(e)
# independent of key width (or 2*r*sin(e)/cos(12 deg) on the raised 64T head
# since X is fixed). Halving the reading levels the key; if pointing away, a
# 180-deg turn brings it toward the cutter (Codjiflo P1 #2664). Lock the head
# spindle while mounting blank, collar, and nut, then unlock to index.
KEY_SIDE_READING = 0.001 * INCH
KEY_SIDE_LEVER_MIN = arbor.KEYSEAT_EDGE_DEPTH_MIN + arbor.KEYSEAT_FLOOR_MAX
KEY_CLOCK_FROM_READING_DEG = math.degrees(KEY_SIDE_READING / (2.0 * KEY_SIDE_LEVER_MIN))
if KEY_CLOCK_FROM_READING_DEG >= arbor.KEY_SETTING_ALLOWANCE_DEG / 2.0:
    raise AssertionError("the key's side-face reading spends half the clock allowance")

# Phantom blank shown in views (rule 22): 64T blank seated on item 1's shoulder
# under item 2 (matching MHA-DT-03-TL-00). Chamfered bore face goes toward
# item 2 because its mouth can exceed the Ø.50 shoulder at worst-case limits,
# leaving the plain face to bear flat on the shoulder while item 2 covers the
# chamfer mouth.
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

# Sheet text.
# Ruled setup table on sheet 1 under the parts list (rule 22; machinist review
# farm 20261113T204539922Z): blank number, teeth, backing collar, first index
# angle/direction (title-block angle on dividing head dial). The 64T prints
# NONE / NOT CLOCKED (fit audit part 2 B13; restoration round 1, 2026-11-25).
SETUP_TABLE_TITLE = "\n".join(
    (
        "SETUP TABLE: EACH BLANK'S COLLAR AND FIRST INDEX",
        f"(EACH {CONE_NUMBER} FIRST INDEX CENTRES A TOOTH ON ITEM {BOM_ITEMS[KEY]} "
        "AT MID-FACE)",
    )
)
# One-line cell formatting: "ITEM n" under COLLAR, NONE / NOT CLOCKED for 64T.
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

# Fitting steps on sheet 2 beside the exploded view (rules 22, 23): one action
# per step, each retention/setting followed by a check. Loctite 638 is applied to
# the key only, wiped off the blank seat, and cured 24 h. Surfaces are named by
# features shown on the views (machinist review farm 20261113T171903293Z).
_K, _A, _N = (BOM_ITEMS[s] for s in (KEY, ARBOR, NUT))
_READING = arbor.inch_text(KEY_SIDE_READING, 3)
_AWAY = "AWAY FROM THE CUTTER"
if _AWAY not in POINTING_DEG:
    raise AssertionError("the steps' pointing words are not a declared direction")
# Indicator tramming touches the key's two side faces directly because the
# cutter center plane cannot be probed (machinist review farm
# 20261113T204539922Z). Steps name DIVIDING HEAD (BS-0, machines.toml) and MILL
# SPINDLE explicitly to avoid ambiguity (rule 26; machinist review round 1 farm
# 20261125T180203935Z).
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

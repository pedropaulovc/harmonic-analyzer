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
# at the head's axis height (machinist review farm 20261114T203106731Z), so
# item 1's flat faces it standing upright.

# Workholding: BS-0 3-jaw grips item 1's Ø.61 grip, its shoulder clear of the jaws, throughout
# clocking and blank mounting (Codjiflo P2 #2664: mounting between centers
# risks losing clock when retracting the tailstock). Cone blanks add the
# tailstock center in item 1's threaded end after tightening item 6; the raised
# 64T head leaves no tailstock clearance.
CONE_NUMBER = str(_config.parts("dt-cone-gear")["number"])

# Key clocking (before mounting the blank, since every blank covers the key;
# Codjiflo P1 #2664), on item 1's witness flat (owner ruling A2, 2026-11-30):
# the keyseat's setup mills the flat square to the keyseat, and the keyseat is
# cut to the key, so the flat carries the key's clock to within the key's
# centring in that cut. The flat stands upright facing the cutter (so the key
# points at it); a spindle test indicator zeroed FLAT_SWEEP_SPAN / 2 above the
# flat's middle (the head's axis height) and run FLAT_SWEEP_SPAN down by Z
# reads span * tan(e) for a lean e. Turning item 1 in the slackened jaws
# moves the lower point by half that (the sweep is centred on the axis), so
# halving the reading levels the flat. The dividing head is turned only by
# whole holes of the blank's index circle, its index pin always in a hole:
# levelling by the crank would leave the pin between holes, and seating it
# then would cost up to half a hole at the gear, past the clock stack's
# margin (#4148). Owner ruling 2026-12-12 (Q6, #4354, superseding 2026-11-30's
# .0003): .0020 over .250 (0.458 deg) sits above the shop's .0005 lever
# test indicator floor (about 51 graduations of the owned 0.001 mm indicator,
# inside its 0.14 mm range) and closes the 6-term stack inside note 1's 1.55 deg
# (dt_cone_gear_tl_arbor_clock_stack). Lock the head spindle while mounting
# blank, collar, and nut, then unlock to index.
FLAT_SWEEP_READING = 0.0020 * INCH
FLAT_SWEEP_SPAN = arbor.WITNESS_FLAT_SWEEP
# The indicator is taken this far off the flat, square to it, before the head
# turns: the flat lies .050 inside the Ø.61 grip, so the turning grip passes
# .050 short of the stylus.
INDICATOR_CLEAR = 0.10 * INCH
KEY_CLOCK_FROM_FLAT_DEG = math.degrees(math.atan(FLAT_SWEEP_READING / FLAT_SWEEP_SPAN))
KEY_CLOCK_FROM_CENTRING_DEG = math.degrees(
    arbor.KEY_CLEARANCE_MM[1] / 2.0 / (arbor.BORE_MIN_MM / 2.0)
)
KEY_CLOCK_FROM_READING_DEG = KEY_CLOCK_FROM_FLAT_DEG + KEY_CLOCK_FROM_CENTRING_DEG
if KEY_CLOCK_FROM_READING_DEG >= arbor.KEY_SETTING_ALLOWANCE_DEG:
    raise AssertionError("the key's setting spends the whole clock allowance")

# The whole keyway clock of each cut gear, this setting among its terms, is
# dt_cone_gear_tl_arbor_clock_stack's (kept off the kit's build closure).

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
# the key only, wiped off the blank seat and out of the keyseat beyond the key,
# and cured 24 h keyseat up so the key stays on the floor; a blank sliding over
# the key then shows it seated (two-model tooling panel 2026-11-30; machinist
# review of farm 20261130T215242708Z: no four-place micrometer check).
# Surfaces are named by features shown on the views (machinist review farm
# 20261113T171903293Z).
_K, _A, _N = (BOM_ITEMS[s] for s in (KEY, ARBOR, NUT))
_READING = arbor.inch_text(FLAT_SWEEP_READING, 4)
_FLAT_ABOVE = arbor.inch_text(FLAT_SWEEP_SPAN / 2.0, 3)
_FLAT_RUN = arbor.inch_text(FLAT_SWEEP_SPAN, 3)
# The grip's window from the jaw faces (a rule reading): the shoulder at least
# CHUCK_STANDOFF_SET clear of the jaws, the jaws on at least CHUCK_GRIP_MIN.
GRIP_SHOULDER_MIN = arbor.CHUCK_STANDOFF_SET
GRIP_SHOULDER_MAX = GRIP_SHOULDER_MIN + 0.04 * INCH
if arbor.SHOULDER_Z - printed_band_mm(2, unit=arbor.UNIT) - GRIP_SHOULDER_MAX < (
    arbor.CHUCK_GRIP_MIN - 0.05 * INCH - 1e-9
):
    raise AssertionError("at the window's far end the jaws hold under .70 of grip")
# The seat's runout in the head (Fable and Gemini, 2026-11-30): what the seat
# may add to the cut teeth's runout after its play on the blank's bore
# (arbor.SEAT_RUNOUT_ALLOWANCE_MM) is read on the neck and the pilot, turned
# with the seat in one chucking; the reading is the lever test indicator's
# .0005 (drawing-guidelines, What the shop holds).
SEAT_RUNOUT_READING = 0.0005 * INCH
if SEAT_RUNOUT_READING > arbor.SEAT_RUNOUT_ALLOWANCE_MM + 1e-9:
    raise AssertionError("the runout reading passes a seat past its allowance")
# The nut's torque: dry 1/4-28 at the nut factor .2 (Shigley, Table 8-15,
# unplated), the preload over the thread relief's least section under 60% of
# 1018 cold-drawn's 53.7 ksi yield (MatWeb, AISI 1018 cold drawn), so a strong
# hand on a wrench never necks the relief.
NUT_TORQUE_IN_LB = 30
NUT_FACTOR = 0.2
YIELD_1018_CD_PSI = 53_700.0
_relief_min_in = (arbor.RELIEF_DIA - printed_band_mm(2, unit=arbor.UNIT)) / INCH
NUT_PRELOAD_STRESS_PSI = (
    NUT_TORQUE_IN_LB / (NUT_FACTOR * arbor.THREAD_MAJOR / INCH)
) / (math.pi / 4.0 * _relief_min_in**2)
if NUT_PRELOAD_STRESS_PSI > 0.6 * YIELD_1018_CD_PSI:
    raise AssertionError("the nut's torque loads the thread relief past 60% of yield")
_TORQUE_TEXT = f"{NUT_TORQUE_IN_LB} IN-LB"
# The indicator reads item 1's witness flat, not the key: the key's side
# faces are too small to sweep, and the cutter's centre plane cannot be probed
# (machinist review farm 20261113T204539922Z). Steps name DIVIDING HEAD (BS-0,
# machines.toml) and MILL SPINDLE explicitly to avoid ambiguity (rule 26;
# machinist review round 1 farm 20261125T180203935Z).
_GRIP_TEXT = "Ø" + arbor.inch_text(arbor.GRIP_DIA, 2)
_NECK_TEXT = "Ø" + arbor.inch_text(arbor.STANDOFF_DIA, 2)
_PILOT_TEXT = "Ø" + arbor.inch_text(arbor.PILOT_DIA, 3)
_FITTING: tuple[str, ...] = (
    f"DEGREASE ITEM {_K} AND ITEM {_A}'S KEYSEAT.",
    f"COAT ITEM {_K} WITH {arbor.KEY_BOND}.",
    f"PUSH ITEM {_K} INTO ITEM {_A}'S KEYSEAT, ITS CHAMFERED EDGES DOWN, AGAINST "
    f"THE KEYSEAT'S END NEAREST ITEM {_A}'S SHOULDER.",
    f"WIPE {arbor.KEY_BOND} OFF ITEM {_A}'S {_SEAT_TEXT} SEAT AND THE KEYSEAT PAST "
    f"ITEM {_K}.",
    f"PRESS ITEM {_K} ONTO THE KEYSEAT'S FLOOR, ITEM {_A} LYING KEYSEAT UP.",
    "LET THE BOND CURE 24 H.",
    f"CHECK: ITEM {_K} DOES NOT MOVE BY HAND.",
    f"CHECK: A BLANK SLIDES ONTO ITEM {_A} OVER ITEM {_K} TO ITEM {_A}'S SHOULDER.",
)
BOND_CHECK_STEP = len(_FITTING)
# LOCTITE 638 lets go at 250 °C (Henkel technical data sheet, disassembly);
# step 1 cleans the key and the keyseat again.
_FITTING += (
    f"IF STEP {BOND_CHECK_STEP - 1} OR {BOND_CHECK_STEP} FAILS, PUSH ITEM {_K} OUT AT "
    "250 °C, REPEAT FROM STEP 1.",
    f"GRIP ITEM {_A}'S {_GRIP_TEXT} IN THE DIVIDING HEAD'S 3-JAW CHUCK, ITS "
    f"SHOULDER {arbor.inch_text(GRIP_SHOULDER_MIN, 2)} TO "
    f"{arbor.inch_text(GRIP_SHOULDER_MAX, 2)} FROM THE JAW FACES, ONLY ITEM {_K} "
    "ON IT.",
    f"INDICATE ITEM {_A}'S {_NECK_TEXT} AND {_PILOT_TEXT} WITH A LEVER TEST INDICATOR "
    "AS THE DIVIDING HEAD TURNS.",
)
RUNOUT_CHECK_STEP = len(_FITTING) + 1
GRIP_STEP = RUNOUT_CHECK_STEP - 2
_FITTING += (
    f"CHECK: EACH READS {arbor.inch_text(SEAT_RUNOUT_READING, 4)} TOTAL OR LESS.",
    # The foil goes in with the jaws open, so the shoulder is set again too.
    f"IF STEP {RUNOUT_CHECK_STEP} FAILS, ADD A LAYER OF ALUMINIUM FOIL UNDER THE JAW "
    f"AT THE HIGH READING AND REPEAT FROM STEP {GRIP_STEP}.",
)
# The 64T crank gear's flat is not turned toward the cutter (its own traveler
# turns it down, off its probe's Y touch: Codjiflo P1, #4173 round 2), but its
# spindle is locked before the blank's nut is torqued, like a cone blank's
# (Codjiflo P1, #4173 round 3); the gate after the lock sends it to the
# blank. The spindle is locked before the flat is read and stays locked while
# the chuck is slackened to turn item 1 in its jaws, so the chuck key cannot
# turn the head across the worm's backlash (Codjiflo P1, #4173). The remedy
# takes the indicator off the flat, unlocks and repeats from the grip, which
# re-reads the standoff and the runout as the head turns (kit-state walk,
# #4173: the stylus must be off the flat before the head turns).
LOCK_STEP = len(_FITTING) + 2
CRANK_GATE_STEP = LOCK_STEP + 1
_FITTING += (
    f"FOR AN {CONE_NUMBER} BLANK, TURN THE DIVIDING HEAD BY WHOLE HOLES OF ITS "
    f"INDEX CIRCLE UNTIL ITEM {_A}'S FLAT FACES THE CUTTER.",
    "LOCK THE DIVIDING HEAD'S SPINDLE.",
    "",  # the gate's text cites the blank's step, numbered below
    # Rule 22: the .0020 reading names its instrument (kit review, cgfix-kit-a5; #4354).
    f"ZERO THE 0.001 MM LEVER INDICATOR ON THE FLAT {_FLAT_ABOVE} ABOVE ITS MIDDLE.",
)
ZERO_STEP = len(_FITTING)
_SETTING: tuple[str, ...] = (
    f"MOVE THE INDICATOR {_FLAT_RUN} DOWN THE FLAT BY THE MILL'S Z ONLY.",
    f"CHECK: THE INDICATOR READS ZERO WITHIN {_READING}.",
)
CHECK_STEP = ZERO_STEP + len(_SETTING)
# The jaw turn, one action a step (kit machinist review, farm cgfix-kit-a2):
# a passing check skips it to the stylus's retraction, which both outcomes
# take before the blank goes on or the head turns (Codjiflo P2, #4173 r4).
_INDICATOR_OFF = f"MOVE THE INDICATOR {arbor.inch_text(INDICATOR_CLEAR, 2)} OFF THE FLAT BY Y."
RETRACT_STEP = CHECK_STEP + 5
_SETTING += (
    f"IF STEP {CHECK_STEP} PASSES, GO TO STEP {RETRACT_STEP}.",
    "SLACKEN THE DIVIDING HEAD'S 3-JAW CHUCK.",
    f"TURN ITEM {_A} IN ITS JAWS TO HALF THE STEP {CHECK_STEP} READING.",
    "TIGHTEN THE DIVIDING HEAD'S 3-JAW CHUCK.",
    _INDICATOR_OFF,
    f"IF STEP {CHECK_STEP} FAILED, UNLOCK THE DIVIDING HEAD AND REPEAT FROM STEP "
    f"{GRIP_STEP}.",
)
MOUNT_STEP = ZERO_STEP + len(_SETTING) + 1
_SETTING += (
    f"SLIDE THE BLANK ONTO ITEM {_A} OVER ITEM {_K} TO ITEM {_A}'S SHOULDER.",
    "SLIDE THE BLANK'S COLLAR (SETUP TABLE) ON AGAINST THE BLANK.",
    f"TIGHTEN ITEM {_N} AGAINST THE COLLAR TO {_TORQUE_TEXT}, DRY.",
    f"FOR AN {CONE_NUMBER} BLANK, RUN THE TAILSTOCK CENTRE INTO ITEM {_A}'S "
    "THREADED-END CENTRE HOLE, LIGHT CONTACT.",
    "CHECK: THE BLANK DOES NOT TURN OR SLIDE BY HAND.",
)
_SETTING += (f"FOR AN {CONE_NUMBER} BLANK, REPEAT STEPS {ZERO_STEP} AND {ZERO_STEP + 1}.",)
RECHECK_STEP = ZERO_STEP + len(_SETTING) + 1
_SETTING += (
    f"FOR AN {CONE_NUMBER} BLANK, CHECK: THE READING IS ZERO WITHIN {_READING}.",
    f"FOR AN {CONE_NUMBER} BLANK, {_INDICATOR_OFF}",
    f"IF STEP {RECHECK_STEP} FAILS, UNDO STEPS {RECHECK_STEP - 3} TO {MOUNT_STEP} AND "
    f"REPEAT FROM STEP {ZERO_STEP}.",
    "UNLOCK THE DIVIDING HEAD'S SPINDLE.",
    "TURN THE DIVIDING HEAD BY THE BLANK'S FIRST INDEX (SETUP TABLE).",
)
# The 64T is not clocked (setup table): from the spindle lock it skips the
# flat's level to the blank.
_FITTING_GATED = (
    *_FITTING[: CRANK_GATE_STEP - 1],
    f"FOR AN {SHOWN_BLANK.number} BLANK, GO TO STEP {MOUNT_STEP}.",
    *_FITTING[CRANK_GATE_STEP:],
)
_STEPS: tuple[str, ...] = (*_FITTING_GATED, *_SETTING)
INDEX_STEP = len(_STEPS)
STEP_WIDTH = 72  # characters a printed line, inside the sheet's right border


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

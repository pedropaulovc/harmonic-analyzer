r"""Pure-data contract for the rocker-strap sub-plate fixture (MHA-CH-13-TL-00).

PURE DATA, no SolidWorks/COM and no drawing imports. A shop fixture (owner
ask 2026-11-17): the sub-plate MHA-CH-13-TL-01 with its fence and end stop
milled integral, the hub washer MHA-CH-13-TL-VN-52 (an unselected #10 SAE
washer from the owned pack), four Mitee-Bite Pitbull 26000 edge
clamps MHA-CH-13-TL-VN-50 (each with its supplied #4-40 screw) in their
pockets and the #10-32 x 5/8 button-head hub screw MHA-CH-13-TL-VN-51
(owner ruling 2026-11-23 replaced the made washer and 1/4-20 hub screw with
a #10-32 screw and owned #10 SAE washer; owner ruling 2026-12-11 dropped
washer selection since an unselected ASME B18.21.1 washer clears the outline
cutter by 0.367 mm >= 0.22 mm). Owner ruling 2026-11-30: the hub plug
MHA-CH-13-TL-02 is retired ("A, retire TL-02"); the counterbore it sat in
stays empty.
The ``_tl_`` stem keeps the kit out of every machine assembly and BOM
(``_buildgraph.is_shop_fixture``). The strap blank and its tape are not kit
items; the plan view shows the blank in phantom where it lies.

Kit frame = the plate's frame = the strap programs' G54: X0 the end-stop
face, Y0 the fence face, Z0 the plate top, +Z up. The kit shows the outline
setup (ch-rocker-strap-06-outline, Setup 3): the washer on the blank's nominal top
and the hub screw seated on it, every clamp in its pocket, its heel on the
pocket's back wall. Every part is fixed (0 DOF).

The shop TOMLs and the strap plan are never read here (they are not COM-leaf
inputs): the clamp torque below mirrors the strap plan's
``clamp_torque_in_lb``, and ``test_ch_rocker_strap_tl_fixture_assembly``
asserts the two agree.
"""

from __future__ import annotations

import textwrap

import _config
import ch_rocker_strap_tl_sub_plate_spec as plate
import ch_rocker_strap_tl_vn_edge_clamp_spec as clamp
import ch_rocker_strap_tl_vn_hub_washer_spec as washer
import _mcmaster_91255a267 as hub_screw
from _assembly_contract import assembly_contract

ASM_NAME = "ch-rocker-strap-tl-fixture"
# Literal, so only this kit's contract re-keys the sheets that read it.
CONTRACT = assembly_contract("ch-rocker-strap-tl-fixture")
DRAWING_NUMBER = CONTRACT.number
INCH = 25.4

PLATE = "ch-rocker-strap-tl-sub-plate"
WASHER = "ch-rocker-strap-tl-vn-hub-washer"
CLAMP = "ch-rocker-strap-tl-vn-edge-clamp"
SCREW = "ch-rocker-strap-tl-vn-hub-screw"

# BOM order = insertion order: the steps and the screw schedule cite these
# item numbers.
BOM_ORDER: tuple[str, ...] = (PLATE, WASHER, CLAMP, SCREW)
BOM_ITEMS: dict[str, str] = {stem: str(i + 1) for i, stem in enumerate(BOM_ORDER)}
COMPONENT_IDENTITIES: dict[str, tuple[str, str | None]] = {
    stem: (stem, None) for stem in BOM_ORDER
}
QUANTITIES: dict[str, int] = {PLATE: 1, WASHER: 1, CLAMP: 4, SCREW: 1}

# --- The blank the kit holds (not a kit item) ----------------------------------
# The strap plan's tape stack under the blank (blue painter's tape on both
# faces, CA glue between: tape_stack_mm 0.28 nominal, blank 1 verified into
# tape_stack_min_mm..tape_stack_max_mm); the blank at the finished strap
# thickness's nominal (ch_rocker_arm_spec.ARM_THICKNESS, .098), the washer on
# its top. All mirrored, so the kit does not re-key on the rocker arm's spec;
# test_ch_rocker_strap_tl_fixture_assembly asserts them.
TAPE = 0.28
TAPE_MIN = 0.23
TAPE_MAX = 0.33
STRAP_THICKNESS = 2.4892
BLANK_TOP_Z = TAPE + STRAP_THICKNESS

# --- The hub screw (MHA-CH-13-TL-VN-51; owner ruling 2026-11-23: #10-32) -------
HUB_SCREW_THREAD = "#10-32 UNF X 5/8"
(HUB_SCREW_SKU,) = _config.parts("ch-rocker-strap-tl-vn-hub-screw")["supplier_skus"]
HUB_SCREW_HEAD_DIA = hub_screw.HEAD_DIA
HUB_SCREW_HEAD_HEIGHT = hub_screw.HEAD_HEIGHT
HUB_SCREW_LENGTH = hub_screw.LENGTH
BLANK_LENGTH = 12.0 * INCH
BLANK_WIDTH = 1.5 * INCH

# --- Poses (kit frame, mm; rows are each part's X/Y/Z images) ------------------
IDENTITY_ROWS = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
HUB = (plate.HUB_X, plate.HUB_Y)
WASHER_POSITION = (*HUB, BLANK_TOP_Z)
SCREW_POSITION = (*HUB, BLANK_TOP_Z + washer.THICKNESS)
# The clamp's part frame: z = 0 its seat on the pocket floor, its screw axis
# on part z, its knife toward +Y. Each clamp is shown with its heel on the
# pocket's back wall, its knife short of the nominal blank's edge by the
# wall's .002 past C (owner ruling 2026-11-30, #3730 option B); its screw
# then stands off the tap's axis inside the clamp's slot, which the plate's
# spec bounds at every limit.
CLAMP_POSITIONS: tuple[tuple[float, float, float], ...] = tuple(
    (station, plate.POCKET_BACK_WALL_Y - clamp.HEEL_Y, plate.POCKET_FLOOR_Z)
    for station in plate.CLAMP_STATIONS
)
if len(CLAMP_POSITIONS) != QUANTITIES[CLAMP]:
    raise AssertionError("one edge clamp per clamp station")
# The knife's gap to the blank's edge, heel on the wall: the sheet's feeler
# check (a leaf of KNIFE_GAP_MAX_IN must not enter) leaves the clamp at
# least CLAMP_THROW - KNIFE_GAP_MAX_IN of throw to bite with; a gap the leaf
# enters is shimmed behind the heel with a piece of the leaf SHIM_UNDER_IN
# thinner than the thickest that enters (owner ruling 2026-11-30: "use a
# shim if needed"; the strap plan's clamp_knife_gap_max_in and
# clamp_shim_under_in, asserted in the pytest; necessity register N-03).
# The gap left after the shim is under SHIM_UNDER_IN plus the feeler set's
# .001 step between leaves (gauges.feeler-gauges), so a shimmed clamp passes
# the check it is shimmed for. Check register:
# cad/config/checks/ch-rocker-strap-tl-fixture-spec.yaml.
KNIFE_GAP_MAX_IN = 0.004
SHIM_UNDER_IN = 0.002
FEELER_STEP_IN = 0.001
if not 0.0 < KNIFE_GAP_MAX_IN * INCH < plate.CLAMP_THROW:
    raise AssertionError("the knife-gap leaf leaves the clamp no throw")
if not SHIM_UNDER_IN + FEELER_STEP_IN < KNIFE_GAP_MAX_IN:
    raise AssertionError("a shimmed clamp's gap fails its own check")
for _station in CLAMP_POSITIONS:
    if abs(_station[1] + clamp.HEEL_Y - plate.POCKET_BACK_WALL_Y) > 1e-9:
        raise AssertionError("an edge clamp's heel is off its pocket's back wall")
    _knife_gap = plate.BLANK_EDGE_Y - (_station[1] + clamp.KNIFE_Y)
    if not 0.0 <= _knife_gap < KNIFE_GAP_MAX_IN * INCH:
        raise AssertionError("an edge clamp's knife misses the blank's edge")

# --- Sheet words ------------------------------------------------------------
# Torque: the strap plan's clamp_torque_in_lb (6, 0.5 ft-lb), reduced from the
# maker's 1.3 ft-lb maximum so the edge clamps do not bow the thin blank.
CLAMP_TORQUE_FT_LB = 0.5
if CLAMP_TORQUE_FT_LB >= clamp.MAX_TORQUE_FT_LB:
    raise AssertionError("the clamp torque reaches the maker's maximum")
# Printed in in-lb, the unit a torque screwdriver for a #4-40 reads.
CLAMP_TORQUE_IN_LB = CLAMP_TORQUE_FT_LB * 12.0
# The plate top and the fence face are each swept along the table's X travel
# with a test indicator in the spindle (rule 22: a setting finer than .XXX
# names its indicator). The readings mirror the strap plan's
# plate_top_sweep_max_in and fence_sweep_max_in, their sources (asserted in
# the pytest); why each stays at .001 is the necessity register's N-02 and
# N-01 (cad/config/necessity/ch-rocker-strap-tl-fixture-assembly.yaml).
PLATE_TOP_READING_IN = 0.001
FENCE_READING_IN = 0.001
# The hub-hole seat check: the strap plan's clamp-blank-hub leaf (the feeler
# set's thinnest), slid at the fence beside each clamp and at the end stop
# after a faced blank is clamped again (#4596, #4607).
HUB_SEAT_LEAF_IN = 0.0015

SCREW_TABLE_TITLE = "SCREW SCHEDULE"
SCREW_TABLE_HEADER = ("ITEM", "NUMBER", "DESCRIPTION", "QTY", "THREAD", "TORQUE")
SETTING_TABLE_TITLE = "SETTING TABLE"
SETTING_TABLE_HEADER = ("REF", "STEP", "TARGET", "RANGE/LIMIT", "INSTRUMENT")
BLANK_LABEL = "MHA-CH-13 BLANK\n(NOT PART OF FIXTURE)"
# The hold the strap traveler bonds each blank with for its outline
# (shop-equipment consumables.hold-painters-tape-ca; plan tape_stack_mm),
# named without a figure: the stack's band is the traveler's check.
TAPE_NAME = "BLUE TAPE, CA GLUE, BLUE TAPE"

STEP_WIDTH = 66  # characters a printed line, inside the sheet's right border


def numbered(steps: tuple[str, ...], start: int = 1) -> tuple[str, ...]:
    """Each step wrapped under its number, the number's indent kept."""
    lines: list[str] = []
    for number, step in enumerate(steps, start=start):
        head = f"{number}. "
        lines += textwrap.wrap(
            step, STEP_WIDTH, initial_indent=head, subsequent_indent=" " * len(head)
        )
    return tuple(lines)


# --- The parts list and the screw schedule ------------------------------------
# Literal rows, so the sheet re-keys only on its own vendor parts.
CLAMP_NUMBER = str(_config.parts("ch-rocker-strap-tl-vn-edge-clamp")["number"])
SCREW_NUMBER = str(_config.parts("ch-rocker-strap-tl-vn-hub-screw")["number"])
(CLAMP_SKU,) = _config.parts("ch-rocker-strap-tl-vn-edge-clamp")["supplier_skus"]
(WASHER_SKU,) = _config.parts("ch-rocker-strap-tl-vn-hub-washer")["supplier_skus"]
if WASHER_SKU != washer.SKU:
    raise AssertionError("the washer's registry row and its catalogue disagree")
# The washer is an unselected #10 SAE washer (owner ruling 2026-12-11): no
# measurement or selection step is needed on sheet 1.
BOM_DESCRIPTIONS: dict[str, str] = {
    PLATE: "STRAP SUB-PLATE, FENCE AND END STOP INTEGRAL",
    WASHER: f"SAE WASHER NO. 10, McMASTER-CARR {WASHER_SKU}",
    CLAMP: f"EDGE CLAMP, MITEE-BITE {CLAMP_SKU}, WITH ITS SCREW AND O-RING",
    SCREW: f"BUTTON HEAD SCREW {HUB_SCREW_THREAD}, McMASTER-CARR {HUB_SCREW_SKU}",
}
# One row per screw: the screw schedule the steps cite. The clamp's screw is
# supplied with it (item 3 is the clamp with its screw).
SCREW_TABLE_ROWS: tuple[tuple[str, ...], ...] = (
    (
        BOM_ITEMS[CLAMP],
        CLAMP_NUMBER,
        "CLAMP SCREW",
        str(QUANTITIES[CLAMP]),
        clamp.SCREW_THREAD.upper(),
        f"{CLAMP_TORQUE_IN_LB:g} IN-LB",
    ),
    (
        BOM_ITEMS[SCREW],
        SCREW_NUMBER,
        "HUB SCREW",
        str(QUANTITIES[SCREW]),
        HUB_SCREW_THREAD,
        "SNUG",
    ),
)

# --- Fitting steps -------------------------------------------------------------
# One action each, each check followed by its remedy (rules 22, 23). Sheet
# 1: the fixture into the vise once, the fence indicated along X, the work
# zero, the clamps. Sheet 2: the MHA-CH-13 traveler's batch order (#4596,
# #4607), each stage on every blank before the next: setup 2 faces every
# blank under the edge clamps, then clamps each faced blank again for its
# hub hole; setup 3 takes the clamps out once, then bonds and outlines each
# blank on tape, screwed down through the washer, and sets the clamps back
# after the last. Parallels mirror the strap plan's vise_parallel_height
# (1 in).
_P, _W, _C, _S = (BOM_ITEMS[s] for s in BOM_ORDER)
_TOP_READING = f"{PLATE_TOP_READING_IN:.3f}".removeprefix("0")
_READING = f"{FENCE_READING_IN:.3f}".removeprefix("0")
_STEPS: tuple[str, ...] = (
    f"SET ITEM {_P} ON 1.00 IN PARALLELS UNDER ITS LONG EDGES IN THE 6 IN VISE, "
    "CENTRED, THE FENCE TOWARD THE FIXED JAW.",
    f"TIGHTEN THE VISE ON ITEM {_P}'S LONG EDGES.",
    "SWEEP THE PLATE TOP ALONG X OVER 12 IN WITH A TEST INDICATOR IN "
    "THE SPINDLE.",
    f"CHECK: THE INDICATOR READS WITHIN {_TOP_READING} (SETTING TABLE S1).",
)
_TOP_CHECK = len(_STEPS)
# The plate's back edge seats on the fixed jaw each time the vise closes, so
# tapping the plate round cannot square the fence (panel review 2026-11-30):
# the remedy shims between the fixed jaw and the end standing farther back
# toward the fixed jaw (+Y), which the leaf pushes forward (-Y) into line
# (one remedy per step, machinist review 2026-11-30; Codjiflo review of
# #3934 round 1; v57 machinist review named the horizontal +Y end).
_STEPS += (
    f"IF STEP {_TOP_CHECK} FAILS, A FEELER LEAF BETWEEN THE PARALLELS AND THE "
    f"LOWER (-Z) END OF ITEM {_P}; REPEAT FROM STEP 2.",
    "SWEEP THE FENCE FACE ALONG X BETWEEN THE FENCE NOTCHES.",
    f"CHECK: THE INDICATOR READS WITHIN {_READING} (SETTING TABLE S2).",
)
_CHECK_STEP = len(_STEPS)
_STEPS += (
    f"IF STEP {_CHECK_STEP} FAILS, A FEELER LEAF BETWEEN THE FIXED JAW AND "
    f"THE END OF ITEM {_P} STANDING FARTHER BACK (+Y); REPEAT FROM STEP 1.",
    "SET THE WORK ZERO: X0 ON THE END-STOP FACE, Y0 ON THE FENCE FACE OPPOSITE "
    "THE HUB HOLE, Z0 ON THE PLATE TOP.",
    f"SET EACH ITEM {_C} IN ITS POCKET, CLAMPING EDGE TOWARD THE FENCE, BACK "
    "FACE ON THE POCKET WALL FARTHEST FROM THE FENCE.",
    f"RUN EACH ITEM {_C} SCREW IN FINGER TIGHT.",
)
_CLAMP_SET = _CHECK_STEP + 3
ASSEMBLY_STEPS = "\n".join(
    ("FITTING STEPS, ONCE (EACH BLANK: SHEET 2)", *numbered(_STEPS))
)

# The blank is held flat on the plate while the clamps are tightened: they
# push only on its front edge (panel review 2026-11-30). Before that, each
# clamp's knife is felt against the blank's edge, heel on the wall, and a
# gap the leaf enters is shimmed (owner ruling 2026-11-30; KNIFE_GAP_MAX_IN).
_KNIFE_LEAF = f"{KNIFE_GAP_MAX_IN:.3f}".removeprefix("0")
_SHIM_UNDER = f"{SHIM_UNDER_IN:.3f}".removeprefix("0")
_FIRST = len(_STEPS) + 1
_CLAMPED: tuple[str, ...] = (
    "SEAT THE BLANK ON THE PLATE AGAINST FENCE AND END STOP (ORIENT THE "
    "END-MARK NICK PER MHA-CH-13 TRAVELER).",
    f"CHECK: EACH ITEM {_C} AGAINST ITS WALL, A {_KNIFE_LEAF} FEELER LEAF "
    "DOES NOT ENTER ITS CLAMPING EDGE (SETTING TABLE S3, SHEET 1).",
)
_KNIFE_CHECK = _FIRST + len(_CLAMPED) - 1
_CLAMPED += (
    f"IF STEP {_KNIFE_CHECK} FAILS, SHIM BEHIND THAT ITEM {_C}: A PIECE OF THE "
    f"LEAF {_SHIM_UNDER} UNDER THE THICKEST THAT ENTERS; REPEAT STEP "
    f"{_KNIFE_CHECK}.",
    f"TIGHTEN EVERY ITEM {_C} SCREW TO {CLAMP_TORQUE_IN_LB:g} IN-LB, BLANK HELD FLAT.",
    "CHECK: THE BLANK DOES NOT MOVE BY HAND.",
)
_TIGHTEN_STEP = _FIRST + len(_CLAMPED) - 2
_CLAMP_CHECK = _FIRST + len(_CLAMPED) - 1
_CLAMPED += (
    f"IF STEP {_CLAMP_CHECK} FAILS, RESEAT THE BLANK; REPEAT FROM STEP {_FIRST}.",
    f"FACE IT (MHA-CH-13 TRAVELER); NEXT BLANK FROM STEP {_FIRST}.",
)
# Every blank faced, each is clamped again face 2 up against the fence and
# the end stop for its hub hole; a chip or burr at either moves the hub, so
# the leaf finds one before the hole is drilled (plan clamp-blank-hub).
_HUB_FIRST = _FIRST + len(_CLAMPED)
_HUB_LEAF = f"{HUB_SEAT_LEAF_IN:.4f}".removeprefix("0")
_CLAMPED += (
    "EVERY BLANK FACED, EACH AGAIN, FACE 2 UP: WIPE PLATE, FENCE, STOP AND "
    f"BLANK EDGES; SEAT AS STEP {_FIRST}; TIGHTEN AS STEP {_TIGHTEN_STEP}.",
    f"CHECK: A {_HUB_LEAF} FEELER LEAF ENTERS NEITHER AT THE FENCE BESIDE ANY "
    f"ITEM {_C} NOR AT THE END STOP.",
)
_HUB_CHECK = _FIRST + len(_CLAMPED) - 1
_CLAMPED += (
    f"IF STEP {_HUB_CHECK} FAILS, CLEAR THE CHIP OR BURR; REPEAT FROM STEP "
    f"{_HUB_FIRST}.",
    f"MAKE ITS HUB HOLE, THEN THE NEXT FACED BLANK FROM STEP {_HUB_FIRST}.",
)
# Measurable assembly settings and acceptances (rule 22): printed in the
# setting table on sheet 1 and marked S1-S3 on sheet 1's top view.
SETTING_TABLE_ROWS: tuple[tuple[str, ...], ...] = (
    (
        "S1",
        f"{_TOP_CHECK - 1}-{_TOP_CHECK}",
        "PLATE TOP ALONG X (12 IN)",
        f"{_TOP_READING} MAX",
        "TEST INDICATOR",
    ),
    (
        "S2",
        f"{_CHECK_STEP - 1}-{_CHECK_STEP}",
        "FENCE FACE BETWEEN NOTCHES",
        f"{_READING} MAX",
        "TEST INDICATOR",
    ),
    (
        "S3",
        f"{_KNIFE_CHECK}",
        f"ITEM {_C} CLAMPING-EDGE GAP",
        f"{_KNIFE_LEAF} NO-GO",
        "FEELER LEAF",
    ),
)
# Datum, feature and setting callout texts for Sheet 1's top view (owned by
# the spec so the drawing script carries only placement coordinates).
PLAN_FEATURE_CALLOUTS: dict[str, str] = {
    "plate_top_s1": f"Z0: PLATE TOP\nS1: {_TOP_READING} MAX (12 IN X)",
    "fence_face_s2": f"Y0: FENCE FACE\nS2: {_READING} MAX (NOTCH-NOTCH)",
    "fence_notch": "FENCE NOTCH (2X)",
    "end_stop_x0": "X0: END-STOP\nFACE",
    "hub_cbore": f"HUB COUNTERBORE\n& {plate.HUB_TAP_THREAD} TAP",
    "clamp_gap_s3": f"S3: {_KNIFE_LEAF} FEELER NO-GO\nCLAMPING EDGE (4X)",
}
# The bond steps follow the traveler's (cad/process/ch_rocker_strap/plan.toml,
# setup 3; owner rulings 2026-11-23: blue painter's tape on both faces, CA
# glue between, proved by a hand push test, no pull test), terse and one
# action each (rule 22; machinist review of the v52 build: back off and
# lift, tape and cut away, tape and trim, press and wait were each two). The
# traveler carries the stack's band and its blank-1 check (#3491: the sheet
# only pointed at it). The blank goes down against the fence and the end stop
# with its end mark on the stop, as it lay when its hub hole was drilled. The
# clamps come out once, before the plate is first taped: the plate's second
# strip runs over their pockets, and it is cut away at the plate's front
# edge, short of the moving jaw; they stay out until the last strap is cut
# (plan degrease-plate). The counterbore, Setup 2's chip and oil sump, is
# cleaned for each blank (panel review 2026-11-30).
_TAPE_FIRST = _FIRST + len(_CLAMPED)
_TAPED: tuple[str, ...] = (
    f"BEFORE THE FIRST BLANK, TAKE EVERY ITEM {_C} OUT WITH SCREW, O-RING AND "
    "ANY SHIM.",
    "BLOW OUT AND WIPE THE COUNTERBORE AND ITS THREAD.",
    "WIPE PLATE TOP AND BLANK UNDERSIDE WITH ISOPROPYL ALCOHOL.",
    "TAPE THE PLATE: 2 STRIPS ALONG X FROM THE FENCE, BUTTED.",
    "CUT THE PLATE'S TAPE AT THE COUNTERBORE AND FRONT EDGE.",
    "TAPE THE UNDERSIDE: 2 STRIPS BUTTED AT MID-WIDTH.",
    "TRIM THE TAPE FLUSH WITH THE BLANK, CLEAR OF THE HUB HOLE.",
    "BURNISH BOTH TAPES DOWN HARD, EDGES INCLUDED.",
    "RUN A ZIGZAG OF THICK CA ON THE PLATE'S TAPE.",
    "MIST ACCELERATOR ON THE BLANK'S TAPE.",
    "LOWER THE BLANK, ITS END-MARK NICK ON THE END STOP, AGAINST THE FENCE, "
    "IN 10 S.",
    "PRESS THE BLANK DOWN FOR 30 S.",
    "WAIT 1 MINUTE.",
)
_PUSH_CHECK = _TAPE_FIRST + len(_TAPED)
# A failed bond is peeled and cleaned, then made again from the wipe.
_WIPE_STEP = _TAPE_FIRST + next(
    i for i, step in enumerate(_TAPED) if step.startswith("WIPE ")
)
_TAPED += (
    "CHECK: THE BLANK DOES NOT MOVE UNDER A HARD HAND PUSH.",
    f"IF STEP {_PUSH_CHECK} FAILS, PEEL, CLEAN AND REPEAT FROM STEP {_WIPE_STEP}.",
    f"PUT ITEM {_W} ON THE BLANK, CENTRED OVER ITS HUB HOLE.",
    f"RUN ITEM {_S} THROUGH ITEM {_W} INTO ITEM {_P}, SNUG.",
)
# After the outline the hub hardware comes out, the bonded part and waste are
# lifted off and the plate's tape and CA residue are cleaned before the next
# blank is bonded; the clamps go back after the last strap (plan.toml
# clean-strap; v57 machinist review).
_AFTER_FIRST = _TAPE_FIRST + len(_TAPED)
_AFTER: tuple[str, ...] = (
    f"AFTER THE OUTLINE, TAKE ITEM {_S} AND ITEM {_W} OUT.",
    "LIFT WASTE AND PART OFF BY WORKING UNDER THE PLATE'S TAPE.",
    f"PEEL THE PLATE'S TAPE AND CLEAN CA AND ADHESIVE OFF ITEM {_P}.",
    f"NEXT BLANK FROM STEP {_TAPE_FIRST + 1}; AFTER THE LAST STRAP, SET EACH "
    f"ITEM {_C} BACK: STEPS {_CLAMP_SET} AND {_CLAMP_SET + 1}.",
)
BLANK_STEPS = "\n".join(
    (
        f"SETUP 2, UNDER ITEM {_C}, EVERY BLANK FACED, THEN EVERY HUB HOLE:",
        *numbered(_CLAMPED, start=_FIRST),
        f"SETUP 3 (OUTLINE), EACH BLANK ON {TAPE_NAME}:",
        *numbered(_TAPED, start=_TAPE_FIRST),
        *numbered(_AFTER, start=_AFTER_FIRST),
    )
)

"""Print-facing fit-up settings for the pinion rig (imported by tests and
drawing steps only; no model build reads this module).

Each setting uses any one leaf of the shop's inch feeler gauge (FEELER_GAGE),
or two leaves / a 1/16 drill shank for D (owner ruling 2026-11-24, fit audit
part 2 C7: "Yes: ranges, longer flats, no leaf miking."), sized in
pinion_rig_layout. Covers front block off front strap (SMALL_LEAF_RANGE,
RIG SET), MHA-DT-19 match-drill (SMALL_LEAF_RANGE, SHAFT_DRILL_STEP), axial
datum D off actual north MHA-DT-12 face with bank preloaded south (user ruling
P1-2, RIG_SET_D_RANGE), MHA-DT-23 cams off blocks then staked (user ruling
P1-1, COLLAR_SET_STEP), MHA-DT-24 foot pad off back block (LARGE_LEAF_RANGE,
leaf on edge), and ASSEMBLY_SEQUENCE (drawing-guidelines.md rule 7, #814).
"""

from __future__ import annotations

import dt_feeler_leaves
import dt_pinion_arbor_collar_spec
import dt_pinion_arbor_spec
import dt_pinion_cam_pin_spec
import dt_pinion_handle_spec
import dt_pinion_lever_pin_spec
from pinion_rig_layout import (
    BACK_COLLAR_LEAF_F,
    DRUM_END_SHIM,
    FLUSH_SET_ERROR,
    FRONT_BLOCK_FEELER,
    LARGE_LEAF_RANGE,
    RIG_SET_D_RANGE,
    RIG_SET_D_SHANK,
    RIG_SET_LEAF_D,
    RIG_SET_LEAVES,
    SMALL_LEAF_RANGE,
    SPRING_PAD_LEAF,
)
from dt_vn_pinion_strap_pin_spec import HOLE_DIA, PIN_SUB_FLUSH_MAX
from dt_drive_train_assembly_sheet import FEELER_PLACES, inch_max_text, inch_text

# One set, the feeler gauge the shop owns (owner ruling 2026-11-23, #3042;
# dt_feeler_leaves pins its leaves from the maker's page): 31 inch leaf sizes,
# .0015 to .035.  The sheet names it by what it is, not by its brand.
FEELER_GAGE_NAME = "INCH FEELER"
FEELER_GAGE = f"{FEELER_GAGE_NAME} GAUGE SET"
FEELER_GAGE_LEAVES_MM = tuple(
    round(leaf * dt_feeler_leaves.MM_PER_IN, 5) for leaf in dt_feeler_leaves.LEAVES_IN
)

# The front collar sits flush with the front strap's outer face in the model,
# so its leaf is the front block's own (ruling (c)); both take SMALL_LEAF_RANGE.
FRONT_COLLAR_LEAF = FRONT_BLOCK_FEELER

# The model's leaf for every single-leaf setting, by the step that uses it.
SINGLE_LEAF_SETTINGS = {
    "front block feeler": FRONT_BLOCK_FEELER,
    "MHA-DT-19 drum end shim": DRUM_END_SHIM,
    "front collar leaf": FRONT_COLLAR_LEAF,
    "back collar leaf F": BACK_COLLAR_LEAF_F,
    "spring pad leaf": SPRING_PAD_LEAF,
}
for _name, _leaf in SINGLE_LEAF_SETTINGS.items():
    if dt_feeler_leaves.leaf_stack(_leaf) != (_leaf,):
        raise AssertionError(f"{_name} {_leaf} mm is not a leaf of the {FEELER_GAGE}")
# The rig-set D is the one setting that needs a pair of leaves.
if len(RIG_SET_LEAVES) > 2 or not set(RIG_SET_LEAVES) <= set(FEELER_GAGE_LEAVES_MM):
    raise AssertionError(f"rig-set D {RIG_SET_LEAVES} is not one or two gage leaves")
if abs(sum(RIG_SET_LEAVES) - RIG_SET_LEAF_D) > 1e-9:
    raise AssertionError("the rig-set leaves do not make up D")
if RIG_SET_D_SHANK != 25.4 / 16.0:
    raise AssertionError("19A's drill shank is not the 1/16 the step names")


# The bank is seated on its front hard datum before the rig follows actual g19.
RIG_SET_BANK_PRECONDITION = "BANK HELD TO THE FRONT ON MHA-DT-26"


# MHA-DT-00 prints decimal inch (#290) and an inch sheet prints inch values
# only (drawing-guidelines rule 26): each range prints its ends to the gage's
# thousandth.  P2 (owner, 2026-11-24): a leaf is a single limit; the fitter
# picks any leaf of the range, so the set is no longer miked leaf by leaf.
def _leaf_range(leaf_range: tuple[float, float]) -> str:
    return " TO ".join(inch_text(end, FEELER_PLACES) for end in leaf_range)


ONE_LEAF_SMALL = f"ANY ONE LEAF {_leaf_range(SMALL_LEAF_RANGE)}"
ONE_LEAF_LARGE = f"ANY ONE LEAF {_leaf_range(LARGE_LEAF_RANGE)}"
RIG_SET_D_SETTING = f"TWO LEAVES {_leaf_range(RIG_SET_D_RANGE)} OR A 1/16 DRILL SHANK"


# Print steps, uppercase to match sheets; one sub-step per line
# (drawing-guidelines rule 22; MHA-DT-00 letters lines after the first).
# RIG_SET_STEP is named by its first words and referenced by both transfer
# callouts (TRANSFER_AFTER_RIG_SET) because spelling it out on the callouts
# overflowed the sheet (pc-p1) and the sheet uses no numbered notes (Main).
RIG_SET_NAME = "RIG SET"
RIG_SET_STEP = "\n".join(
    (
        f"{RIG_SET_NAME}, BEFORE SPOTTING THE TRANSFER SEATS: SET THE FRONT MHA-DT-18 "
        f"OFF THE FRONT MHA-DT-14 ON {ONE_LEAF_SMALL}.",
        f"WITH THE {RIG_SET_BANK_PRECONDITION}, SET THE MHA-DT-01 BACK END "
        "OFF THE BACK FACE OF GEAR 19 (THE BACK MHA-DT-12) AS FITTED, ON "
        f"{RIG_SET_D_SETTING}.",
        f"SET THE MHA-DT-24 PAD OFF MHA-DT-18 ON {ONE_LEAF_LARGE}.",
    )
)
TRANSFER_AFTER_RIG_SET = f"AFTER {RIG_SET_NAME};"
# Rule 23 (#1176): set screws are the cams' only drive under reversing torque,
# so each tap mouth is staked at >=45 deg off the follower track (unlike
# removable channel fulcrum screws, #2397; "CAMS" matches BOM, 82158b1bb).
# Owner ruling 2026-11-07 (PR #2248, option 2-A): each screw bears on a .012
# flat on MHA-DT-17 sized for the feeler range with the rear rim flush.
COLLAR_SET_STEP = "\n".join(
    (
        "SET MHA-DT-17'S REAR END FLUSH WITH MHA-DT-18'S REAR FACE "
        f"±{inch_max_text(FLUSH_SET_ERROR, 3)}.",
        "TURN MHA-DT-17 UNTIL ITS TWO FLATS FACE THE CAM SET SCREWS.",
        f"SET THE FRONT MHA-DT-23 OFF THE FRONT MHA-DT-18 ON {ONE_LEAF_SMALL}.",
        f"SET THE BACK MHA-DT-23 OFF THE BACK MHA-DT-18 ON {ONE_LEAF_LARGE}.",
        "TIGHTEN EACH MHA-DT-VN-72 ON ITS MHA-DT-17 FLAT.",
        "STAKE EACH TAP MOUTH AT 2 POINTS.",
        # Rule 23 (rubric sample round 5): the bench acceptance.
        "CHECK THAT NEITHER CAM TURNS OR SLIDES ON MHA-DT-17 BY HAND.",
    )
)

# MHA-DT-19 match-drill pose (Main 2026-09-26, superseding #858 rulings 2-3):
# printed once on MHA-DT-00 where the fitter drills it (drawing-guidelines.md
# rule 7); MHA-DT-19 keeps the hole callout and generated step pointer.
# Acceptance (Codex #858, PRRT_kwDOPHDy386mV2GL): pins 0 to PIN_SUB_FLUSH_MAX
# below strap edges (0.38 west air to MHA-DT-23; >=1D grip in strap walls).
# Flush band protects tight back/front bearing and lever air stacks (69eda6e4c).
SHAFT_DRILL_NAME = "SHAFT DRILL SET"
STRAP_PIN_NUMBER = "MHA-DT-VN-63"
# Owner ruling 2026-11-21 (Pedro): match-drill bracket cross holes at assembly.
# Straps arrive undrilled and are drilled together with the shaft using the
# 1/16 drill from dt_vn_pinion_strap_pin_spec (.0625-.0650, ASME B18.8.2).
STRAP_PIN_HOLE_DRILL = "1/16"
if abs(HOLE_DIA - 25.4 / 16.0) > 1e-9:
    raise AssertionError(
        f"{SHAFT_DRILL_NAME} prints a {STRAP_PIN_HOLE_DRILL} drill, but the strap "
        "pin's hole is no longer 1/16"
    )
# The back stop is the back MHA-DT-18's inner face (pinion_rig_layout
# BACK_STOP_Z); the drum's shimmed end play is the feeler between its front
# end and the front strap (STRAP_Z_INNER).  Each line does one thing
# (drawing-guidelines rule 22; rubric sample round 2 named "BACK STOP").
SHAFT_DRILL_STEP = "\n".join(
    (
        f"{SHAFT_DRILL_NAME}: PUSH THE BACK MHA-DT-14 HARD ON THE BACK MHA-DT-18 INNER "
        "FACE.",
        "PUSH MHA-DT-01 BACK, HARD ON THE BACK MHA-DT-14.",
        f"SET THE FRONT MHA-DT-14 OFF THE MHA-DT-01 FRONT END ON {ONE_LEAF_SMALL}.",
        "SET THE MHA-DT-19 REAR END FLUSH WITH THE MHA-DT-18 REAR FACE "
        f"±{inch_max_text(FLUSH_SET_ERROR, 3)}, SO IT BEARS IN BOTH MHA-DT-18 AND CLEARS "
        "MHA-DT-16.",
        f"MATCH-DRILL {STRAP_PIN_HOLE_DRILL} THRU EACH MHA-DT-14 AS PRINTED AND MHA-DT-19.",
        f"DRIVE {STRAP_PIN_NUMBER} PINS, BOTH ENDS 0 TO "
        f"{inch_max_text(PIN_SUB_FLUSH_MAX, 3)} BELOW THE MHA-DT-14 EDGES.",
    )
)

# Assembly order: MHA-DT-33 and front strap go on first (neither passes the
# Ø15 head or bonded drum, Codex #860, PRRT_kwDOPHDy386mTbe7), followed by the
# three LOCTITE 638 bonds, then SHAFT_DRILL_STEP (freezes strap spacing before
# RIG_SET_STEP measures off the drum's back end), COLLAR_SET_STEP, and
# MHA-DT-30 driven last with the grip parked.
ASSEMBLY_SEQUENCE = (
    dt_pinion_arbor_collar_spec.ASSEMBLY_STEP,
    dt_pinion_arbor_spec.ASSEMBLY_STEP,
    dt_pinion_handle_spec.ASSEMBLY_STEP,
    dt_pinion_cam_pin_spec.ASSEMBLY_STEP,
    SHAFT_DRILL_STEP,
    RIG_SET_STEP,
    COLLAR_SET_STEP,
    dt_pinion_lever_pin_spec.ASSEMBLY_STEP,
)

__all__ = [
    "ASSEMBLY_SEQUENCE",
    "BACK_COLLAR_LEAF_F",
    "COLLAR_SET_STEP",
    "DRUM_END_SHIM",
    "FEELER_GAGE",
    "FEELER_GAGE_LEAVES_MM",
    "FEELER_GAGE_NAME",
    "FRONT_BLOCK_FEELER",
    "FRONT_COLLAR_LEAF",
    "LARGE_LEAF_RANGE",
    "ONE_LEAF_LARGE",
    "ONE_LEAF_SMALL",
    "RIG_SET_BANK_PRECONDITION",
    "RIG_SET_D_RANGE",
    "RIG_SET_D_SETTING",
    "RIG_SET_LEAF_D",
    "RIG_SET_LEAVES",
    "RIG_SET_NAME",
    "RIG_SET_STEP",
    "SHAFT_DRILL_NAME",
    "SHAFT_DRILL_STEP",
    "SINGLE_LEAF_SETTINGS",
    "SMALL_LEAF_RANGE",
    "SPRING_PAD_LEAF",
    "STRAP_PIN_NUMBER",
    "TRANSFER_AFTER_RIG_SET",
]

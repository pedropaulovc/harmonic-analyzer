"""First-article qualification hold for the MHA-DT-12 / MHA-CH-03 cam running
fit, the section the release's ASSEMBLY.md prints (ha_assembly_package, #4538).

Every limit is derived directly from ``dt_cylinder_gear_spec`` and
``ch_connecting_rod_spec``, and the cylinder/rod assembly route steps come from
``dt_drive_train_steps`` and ``ch_channel_assembly_steps``, so this procedure
cannot drift from CAD or renumbered assembly sequences.  No SolidWorks builder
or drawing imports this module: edits here re-key no COM leaf.  The steps are
upper case, as every other ASSEMBLY.md section prints, so the tool list reads
them.  Pure data: no SolidWorks.
"""

from __future__ import annotations

import _config
import ch_channel_assembly_steps
import ch_connecting_rod_spec
import dt_cylinder_gear_spec
import dt_drive_train_steps
from _fit_deviations import deviations

DRAWING_NUMBER = str(_config.parts("dt-cylinder-gear")["number"])
CONNECTING_ROD_NUMBER = str(_config.parts("ch-connecting-rod")["number"])
DRIVE_TRAIN_NUMBER = dt_drive_train_steps.DRAWING_NUMBER
CHANNEL_ASSEMBLY_NUMBER = ch_channel_assembly_steps.DRAWING_NUMBER

CYLINDER_STACK_KEY = "cylinder-stack-accepted"
CYLINDER_STACK_REF = dt_drive_train_steps.step_ref(CYLINDER_STACK_KEY)
CYLINDER_ROD_SEAT_REF = f"{CYLINDER_STACK_REF}D"
ARMS_FOLLOW_RODS_KEY = "arms-follow-rods"
ARMS_FOLLOW_RODS_REF = ch_channel_assembly_steps.step_ref(ARMS_FOLLOW_RODS_KEY)

_MM_PER_IN = dt_cylinder_gear_spec.MM_PER_IN
_IN_PLACES = dt_cylinder_gear_spec.CAM_DIA_PLACES
_MM_PLACES = 4

# Printed limits (min, max), derived directly from the CAD specs.
_CAM_LO_DEV, _CAM_HI_DEV = deviations(dt_cylinder_gear_spec.CAM_DIA_BAND)
_BORE_LO_DEV, _BORE_HI_DEV = deviations(ch_connecting_rod_spec.RING_BORE_DIA_BAND)

CAM_OD_LIMITS_MM: tuple[float, float] = (
    round(dt_cylinder_gear_spec.CAM_DIA + _CAM_LO_DEV, 9),
    round(dt_cylinder_gear_spec.CAM_DIA + _CAM_HI_DEV, 9),
)
FOLLOWER_BORE_LIMITS_MM: tuple[float, float] = (
    round(ch_connecting_rod_spec.RING_BORE_DIA + _BORE_LO_DEV, 9),
    round(ch_connecting_rod_spec.RING_BORE_DIA + _BORE_HI_DEV, 9),
)
DIAMETRAL_CLEARANCE_MM: tuple[float, float] = (
    round(ch_connecting_rod_spec.STRAP_DIAMETRAL_CLEARANCE[0], 9),
    round(ch_connecting_rod_spec.STRAP_DIAMETRAL_CLEARANCE[1], 9),
)

CAM_OD_LIMITS_IN: tuple[float, float] = (
    round(CAM_OD_LIMITS_MM[0] / _MM_PER_IN, 9),
    round(CAM_OD_LIMITS_MM[1] / _MM_PER_IN, 9),
)
FOLLOWER_BORE_LIMITS_IN: tuple[float, float] = (
    round(FOLLOWER_BORE_LIMITS_MM[0] / _MM_PER_IN, 9),
    round(FOLLOWER_BORE_LIMITS_MM[1] / _MM_PER_IN, 9),
)
DIAMETRAL_CLEARANCE_IN: tuple[float, float] = (
    round(DIAMETRAL_CLEARANCE_MM[0] / _MM_PER_IN, 9),
    round(DIAMETRAL_CLEARANCE_MM[1] / _MM_PER_IN, 9),
)


def _range_text(limits: tuple[float, float], places: int, unit: str) -> str:
    return f"{limits[0]:.{places}f}\u2013{limits[1]:.{places}f} {unit}"


CAM_OD_IN_TEXT = _range_text(CAM_OD_LIMITS_IN, _IN_PLACES, "in")
CAM_OD_MM_TEXT = _range_text(CAM_OD_LIMITS_MM, _MM_PLACES, "mm")
FOLLOWER_BORE_IN_TEXT = _range_text(FOLLOWER_BORE_LIMITS_IN, _IN_PLACES, "in")
FOLLOWER_BORE_MM_TEXT = _range_text(FOLLOWER_BORE_LIMITS_MM, _MM_PLACES, "mm")
DIAMETRAL_CLEARANCE_IN_TEXT = _range_text(DIAMETRAL_CLEARANCE_IN, _IN_PLACES, "in")
DIAMETRAL_CLEARANCE_MM_TEXT = _range_text(DIAMETRAL_CLEARANCE_MM, _MM_PLACES, "mm")

QUALIFICATION_SECTION = f"{DRAWING_NUMBER} CAM RUNNING-FIT QUALIFICATION"
TITLE = f"{QUALIFICATION_SECTION}: first-article hold before production release"
INTRO = (
    f"First-article qualification hold for the {DRAWING_NUMBER} cam OD "
    f"({CAM_OD_IN_TEXT}, {CAM_OD_MM_TEXT}) and {CONNECTING_ROD_NUMBER} "
    f"follower bore ({FOLLOWER_BORE_IN_TEXT}, {FOLLOWER_BORE_MM_TEXT}) "
    f"running fit (printed diametral clearance {DIAMETRAL_CLEARANCE_IN_TEXT}, "
    f"{DIAMETRAL_CLEARANCE_MM_TEXT}), run across {CYLINDER_ROD_SEAT_REF} "
    f"({CYLINDER_STACK_REF}) and {ARMS_FOLLOW_RODS_REF}."
)
STEPS: tuple[str, ...] = (
    f"1. BEFORE SEATING THE BANK AT {CYLINDER_ROD_SEAT_REF}, MEASURE AND "
    f"RECORD ACTUAL AS-BUILT {DRAWING_NUMBER} CAM OD "
    f"({CAM_OD_IN_TEXT.upper()} / {CAM_OD_MM_TEXT.upper()}) WITH A MICROMETER "
    f"AND {CONNECTING_ROD_NUMBER} FOLLOWER BORE "
    f"({FOLLOWER_BORE_IN_TEXT.upper()} / {FOLLOWER_BORE_MM_TEXT.upper()}) WITH "
    "A TELESCOPING GAUGE AND MICROMETER AT TWO PERPENDICULAR DIAMETERS ON TWO "
    "ADJACENT CHANNELS; COMPUTE ACTUAL DIAMETRAL CLEARANCE AGAINST THE "
    f"PRINTED {DIAMETRAL_CLEARANCE_IN_TEXT.upper()} "
    f"({DIAMETRAL_CLEARANCE_MM_TEXT.upper()}) RANGE.",
    f"2. ASSEMBLE THE TWO ADJACENT {DRAWING_NUMBER}/{CONNECTING_ROD_NUMBER} "
    "CAM/ROD PAIRS WITH THEIR PRODUCTION PIVOTS AND ROCKER ARMS "
    f"({ARMS_FOLLOW_RODS_REF}); TURN THROUGH SLOW FORWARD AND REVERSE "
    "ROTATION (~6 R/MIN, TWO REVOLUTIONS EACH DIRECTION) DRY, RECORDING ANY "
    "BIND OR FOLLOWER LIFT, THEN REPEAT WITH ISO VG 32 MACHINE OIL.",
    "3. MEASURE ROCKER-TIP REVERSAL HYSTERESIS AND REPEATABILITY ON BOTH "
    "ADJACENT CHANNELS WITH A TEST INDICATOR ON A MAGNETIC BASE (OR DIAL "
    "INDICATOR ON A MAGNETIC BASE) BEFORE AND AFTER EACH DIRECTION REVERSAL, "
    "DRY AND WITH ISO VG 32 MACHINE OIL.",
    "4. QUALIFICATION HOLD: DO NOT TIGHTEN OR REWORK CONFORMING "
    f"{DRAWING_NUMBER} OR {CONNECTING_ROD_NUMBER} PARTS BEFORE RECORDING AND "
    "REVIEWING THE FIRST-ARTICLE DATA; ONCE A REVERSAL-HYSTERESIS ACCEPTANCE "
    "LIMIT IS SET FROM THOSE RESULTS, UPDATE ANY CHANGED FIT ACROSS MATING "
    f"DRAWINGS ({DRAWING_NUMBER}, {CONNECTING_ROD_NUMBER}, "
    f"{DRIVE_TRAIN_NUMBER}, {CHANNEL_ASSEMBLY_NUMBER}) BEFORE PRODUCTION "
    "RELEASE.",
)

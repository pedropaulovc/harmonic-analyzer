r"""Axial (machine-z) layout of the rocker-arm bank on the pivot shaft
(#743 PR2, #3114) for the channel assembly, pivot shaft, and bracket stations.

Geometry only (like ``cylinder_bank_layout``): no drawing notes, drawing specs,
or title-block reads. Reads channel stations and ``cam_plane.CAM_MID_DZ``
(MHA-DT-12 spec + gear-train config) because each flat connecting rod puts the
arm plane on the cam plane without re-keying pivot parts on cylinder-bank
hardware. Arms float on the shaft (owner ruling 2026-11-18, #3114): each
MHA-CH-06 arm is located by its rod, hubs are shorter than pitch (no washers or
preload spring; ``test_channel_axial_budget``), the north bracket is DRO-located
with south set to ``EAR_INNER_SPAN`` (+/-``EAR_SPAN_BAND``), and each ear's apex
#4-40 set screw bites a shaft flat to hold the shaft axially and in rotation.
"""

from __future__ import annotations

import _config
from cam_plane import CAM_MID_DZ
import ch_amplitude_bar_spec as _bar
import ch_pivot_bracket_spec as _bracket
import ch_pivot_shaft_spec as _shaft
from ch_rocker_arm_spec import HUB_LENGTH, HUB_LENGTH_MAX

COUNT = 20  # the full bank (the brackets never follow active_count)

# --- stations ----------------------------------------------------------------
# Single station source for the bank (#743 (d), #914 option 1): fit-up sets
# the north bracket in drive-train step 9A off the located drum bank, whose
# nominal cam stations are these channel stations.
STATION_Z0 = _config.machine("channels", "station_z0_mm")  # channel 0 gear plane
PITCH = _config.machine("channels", "station_pitch_mm")
# Arm/bar/lever mid-planes, the rod-pin plane and the spring stations sit on
# the cam plane: z_j + CAM_MID_DZ (-3.81, the integral cam's mid-width).
ARM_MID_DZ = CAM_MID_DZ
if HUB_LENGTH_MAX >= PITCH:
    raise AssertionError("a rocker hub as long as the station pitch cannot float")


def hub_mid_z(j: int) -> float:
    """Machine z of arm j's plate / hub mid-plane (nominal: its rod centred
    in its cam slot)."""
    return STATION_Z0 + PITCH * j + ARM_MID_DZ


STACK_MID_Z = (hub_mid_z(0) + hub_mid_z(COUNT - 1)) / 2.0
# Nominal air between neighbouring hubs at their stations.
HUB_GAP = PITCH - HUB_LENGTH

RUNNING_FLOOR = 0.10  # least running air between oiled steel faces
MARGIN_SPARE = 0.25  # novice spare over every floor (pinion_rig_layout rule)

# --- the ears ------------------------------------------------------------------
# Inner face standoff from each end arm's nominal mid-plane (.189 north, .205
# south on the inch grid -> 6.094 printed span; 6.85 shaft spans both ears).
NORTH_EAR_STANDOFF = 4.8006  # .189
SOUTH_EAR_STANDOFF = 5.207  # .205
# Nominal end faces of the two end hubs, and the ears' faces.
HUB19_NORTH_FACE_Z = hub_mid_z(COUNT - 1) + HUB_LENGTH / 2.0
HUB0_SOUTH_FACE_Z = hub_mid_z(0) - HUB_LENGTH / 2.0
NORTH_EAR_INNER_Z = hub_mid_z(COUNT - 1) + NORTH_EAR_STANDOFF
NORTH_EAR_OUTER_Z = NORTH_EAR_INNER_Z + _bracket.EAR_T
SOUTH_EAR_INNER_Z = hub_mid_z(0) - SOUTH_EAR_STANDOFF
SOUTH_EAR_OUTER_Z = SOUTH_EAR_INNER_Z - _bracket.EAR_T
# Nominal end float: each end hub's face to its ear, (south, north).
END_FLOAT = (
    HUB0_SOUTH_FACE_Z - SOUTH_EAR_INNER_Z,
    NORTH_EAR_INNER_Z - HUB19_NORTH_FACE_Z,
)
# North ear inner face is DRO-located off the drum bank at the title block's .010
# window (MHA-DT-00 row 5: 2.631-2.641; .0052 band off .001 grid, Codjiflo 3550-r5).
# South bracket sets EAR_INNER_SPAN at +/-.005 in (.XXX, delegated ruling 2026-11-25
# under drawing-simplicity-policy.md rule 4 / 2026-11-24; replaces +/-.004 #2144 D20).
# Separate from FRONT_STRAP_LOCATE_BAND (0.10, N-01); END_CLEARANCE_MIN (0.528, 0.249).
NORTH_EAR_LOCATE_BAND = 0.132  # DRO edge-find on the ear's inner face, +/-.0052
EAR_INNER_SPAN = NORTH_EAR_INNER_Z - SOUTH_EAR_INNER_Z
EAR_SPAN_BAND = 0.127  # +/-.005, the title block's .XXX
# Each ear's inner face off its nominal station, (south, north).
EAR_LOCATE_BAND = (NORTH_EAR_LOCATE_BAND + EAR_SPAN_BAND, NORTH_EAR_LOCATE_BAND)
# Max end-arm hub mid-plane offset while following its rod (.034): cam-bank
# stack, ring/fork float, rod bands, and strap symmetry. Declared here so pivot
# parts do not re-key on the cylinder bank; test_channel_axial_budget checks
# both end stations against it.
END_ARM_FOLLOW_MAX = 0.8636
# Least air between each end hub and its ear at that worst case, (south, north).
END_CLEARANCE_MIN = tuple(
    standoff - locate - END_ARM_FOLLOW_MAX - HUB_LENGTH_MAX / 2.0
    for standoff, locate in zip(
        (SOUTH_EAR_STANDOFF, NORTH_EAR_STANDOFF), EAR_LOCATE_BAND, strict=True
    )
)
if min(END_CLEARANCE_MIN) < RUNNING_FLOOR:
    raise AssertionError(
        f"an end rocker hub can reach its bracket ear: {END_CLEARANCE_MIN}"
    )

# Bracket origins (ear mid-planes), (south, north).
PIVOT_BRACKET_Z = (
    SOUTH_EAR_INNER_Z - _bracket.EAR_T / 2.0,
    NORTH_EAR_INNER_Z + _bracket.EAR_T / 2.0,
)

# --- the pivot shaft -----------------------------------------------------------
# Its cylinder spans both ears' outer faces; the shop makes it to the overall
# length, tip to tip, and fit-up sets its north tip DOME_HEIGHT proud of the
# north ear's outer face. The part's origin is the north cylinder end. The
# overall length is the ears' span plus both domes snapped to the printed .XX
# grid, so the south end stands off the south ear's outer face by the snap.
_PRINT_GRID = 25.4 / 10 ** _shaft.DRAWING_PRECISION_BY_NAME["OverallLength"]
PIVOT_SHAFT_OVERALL_LENGTH = (
    round(
        (NORTH_EAR_OUTER_Z - SOUTH_EAR_OUTER_Z + 2.0 * _shaft.DOME_HEIGHT)
        / _PRINT_GRID
    )
    * _PRINT_GRID
)  # 6.85
PIVOT_SHAFT_LENGTH = PIVOT_SHAFT_OVERALL_LENGTH - 2.0 * _shaft.DOME_HEIGHT
PIVOT_SHAFT_NORTH_Z = NORTH_EAR_OUTER_Z
PIVOT_SHAFT_SOUTH_Z = PIVOT_SHAFT_NORTH_Z - PIVOT_SHAFT_LENGTH
# The south cylinder end's nominal offset inboard of the south ear's outer
# face (negative: proud of it), less than half a grid step.
SOUTH_END_INSET = PIVOT_SHAFT_SOUTH_Z - SOUTH_EAR_OUTER_Z
if not abs(SOUTH_END_INSET) <= _PRINT_GRID / 2.0 + 1e-9:
    raise AssertionError("the shaft's overall length is not the ear span's snap")

# Set-screw flats (user, 2026-10-10): one at each end, half an ear from its
# cylinder end, as stations from the shaft's north end (south, north). The
# north one sits under the north ear's apex screw; the south one stands off
# the south ear's by the south end's inset.
PIVOT_SHAFT_FLAT_STATIONS = (
    PIVOT_SHAFT_LENGTH - _shaft.NORTH_FLAT_STATION,
    _shaft.NORTH_FLAT_STATION,
)
if abs(PIVOT_SHAFT_NORTH_Z - PIVOT_BRACKET_Z[1] - _shaft.NORTH_FLAT_STATION) > 1e-9:
    raise AssertionError("the north flat is not under the north ear's set screw")
# Where each flat may sit off its screw at fit-up: the shaft's north tip set
# by depth gauge, and at the south ear the span's set band, which moves the
# south ear along the shaft. The shaft is set on the north ear's outboard
# face, while the south ear is set from the north ear's inboard face, so the
# north ear's thickness band also moves the south flat off its ear.
SHAFT_TIP_SET_BAND = 0.254  # ±.010 in
SOUTH_EAR_SET_RANGE = (-EAR_SPAN_BAND, EAR_SPAN_BAND)
FLAT_OFFSET_MAX = (
    SHAFT_TIP_SET_BAND
    + _bracket.EAR_T_BAND
    + max(abs(v) for v in SOUTH_EAR_SET_RANGE)
    + abs(SOUTH_END_INSET),
    SHAFT_TIP_SET_BAND,
)  # (south, north)
# Each flat is stationed from its own end's tip, so the bar goes in either
# way round; the north one from the tip fit-up sets, the south one from the
# far tip, which the overall length's band also moves (south, north).
FLAT_STATION_ERROR = (
    _shaft.FLAT_STATION_BAND + _shaft.LENGTH_BAND,
    _shaft.FLAT_STATION_BAND,
)
# The south tip stands DOME_HEIGHT less the south end's inset past the south
# ear's outer face, give or take the tip's set, the length's band, both ears'
# thickness bands and the south ear's set: at most this far.
SOUTH_APEX_REACH_MAX = (
    _shaft.DOME_HEIGHT
    - SOUTH_END_INSET
    + SHAFT_TIP_SET_BAND
    + _shaft.LENGTH_BAND
    + 2.0 * _bracket.EAR_T_BAND
    + max(abs(v) for v in SOUTH_EAR_SET_RANGE)
)
# How far a flat may run from its ear's mid-plane before a hub's bore rides
# over its edge: half the thinnest ear plus END_CLEARANCE_MIN (which already
# includes ear location). The north flat is set from the ear's outboard face,
# so the inboard face closes by the full ear-thickness band, not half of it.
FLAT_RUN_MAX = (
    (_bracket.EAR_T - _bracket.EAR_T_BAND) / 2.0 + END_CLEARANCE_MIN[0],
    _bracket.EAR_T / 2.0 - _bracket.EAR_T_BAND + END_CLEARANCE_MIN[1],
)  # (south, north)
# The tap is held from the ear's inboard face. At the south ear that face is
# the flat's reference too; at the north ear the flat is set from the
# outboard face, so the ear-thickness band also lies between flat and tap.
SET_SCREW_TO_FLAT_BAND = (
    _bracket.SET_SCREW_STATION_BAND,
    _bracket.SET_SCREW_STATION_BAND + _bracket.EAR_T_BAND,
)  # (south, north)
for _offset, _station_error, _run_max, _tap_band in zip(
    FLAT_OFFSET_MAX, FLAT_STATION_ERROR, FLAT_RUN_MAX, SET_SCREW_TO_FLAT_BAND, strict=True
):
    _reach = _offset + _station_error + _tap_band
    # The cup lands wholly on the flat...
    if _reach + _shaft.SET_SCREW_CUP_DIA / 2.0 > _shaft.FLAT_LENGTH_RANGE[0] / 2.0:
        raise AssertionError("a set-screw cup runs off its flat at worst case")
    # ...and no hub rides over the flat's edge.
    if (
        _offset + _station_error + _shaft.FLAT_LENGTH_RANGE[1] / 2.0
        > _run_max - RUNNING_FLOOR
    ):
        raise AssertionError("a shaft flat runs under a rocker hub at worst case")

# The ch0 / ch19 amplitude bar's nominal axial air to the ear it faces: the
# ear's stand-off from the arm's mid-plane less the bar's half-width (the bar
# straddles its plate). The north side is the closer.
BAR_TO_EAR = NORTH_EAR_STANDOFF - _bar.BAR_WIDTH / 2.0

__all__ = [
    "ARM_MID_DZ",
    "BAR_TO_EAR",
    "COUNT",
    "EAR_INNER_SPAN",
    "EAR_LOCATE_BAND",
    "EAR_SPAN_BAND",
    "END_ARM_FOLLOW_MAX",
    "END_CLEARANCE_MIN",
    "END_FLOAT",
    "FLAT_OFFSET_MAX",
    "FLAT_RUN_MAX",
    "FLAT_STATION_ERROR",
    "HUB0_SOUTH_FACE_Z",
    "HUB19_NORTH_FACE_Z",
    "HUB_GAP",
    "MARGIN_SPARE",
    "NORTH_EAR_INNER_Z",
    "NORTH_EAR_LOCATE_BAND",
    "NORTH_EAR_OUTER_Z",
    "NORTH_EAR_STANDOFF",
    "PITCH",
    "PIVOT_BRACKET_Z",
    "PIVOT_SHAFT_FLAT_STATIONS",
    "PIVOT_SHAFT_LENGTH",
    "PIVOT_SHAFT_NORTH_Z",
    "PIVOT_SHAFT_OVERALL_LENGTH",
    "PIVOT_SHAFT_SOUTH_Z",
    "RUNNING_FLOOR",
    "SHAFT_TIP_SET_BAND",
    "SOUTH_APEX_REACH_MAX",
    "SOUTH_EAR_INNER_Z",
    "SOUTH_EAR_OUTER_Z",
    "SOUTH_EAR_SET_RANGE",
    "SOUTH_EAR_STANDOFF",
    "SOUTH_END_INSET",
    "STACK_MID_Z",
    "STATION_Z0",
    "hub_mid_z",
]

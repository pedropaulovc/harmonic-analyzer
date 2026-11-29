r"""Dimensional contract shared by ``build_ch_connecting_rod.py`` and
``draw_ch_connecting_rod.py``.

Pure data with no SolidWorks/COM imports (see ``dt_crank_arm_spec`` for the
build-graph split). Nominals must match ``build_ch_connecting_rod.py`` (checked
by the offline drawing test along with ``ch_connecting_rod_notes.DRAWING_DIMENSIONS``).
"""

from __future__ import annotations

import math

import _config
import channel_frame_geom
import _rocker_interface as rocker_interface
import dt_cylinder_gear_spec
from _gtol_cylinder import CylinderFace
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import printed_band_mm
from _surface_finish import MACHINED_UM, SurfaceFinishControl

# #290: the registry row's drawing_unit (in) is this sheet's unit. Lengths
# stay physical millimetres, each the exact decimal of its printed inch value;
# the centre distance is the kinematic closure and stays exact.
UNIT = drawing_unit("parts/ch-connecting-rod", _config.parts("ch-connecting-rod"))

# Nominal geometry (DIMENSIONS.md "Chapter 13 - Connecting rods").
# Close the actual phased cam centre to the level rocker's pin. The rocker
# bank is fixed; raising the drive axis changes this physical rod length.
_HOME_PIN_XY = (
    channel_frame_geom.ROCKER_PIVOT_XY[0] - rocker_interface.ROD_HOLE_X,
    channel_frame_geom.ROCKER_PIVOT_XY[1]
    + rocker_interface.ROD_HOLE_Y - rocker_interface.PIVOT_MID_Y,
)
_CAM_PHASE = math.radians(channel_frame_geom.CAM_HOME_PHASE_DEG)
_HOME_CAM_XY = (
    channel_frame_geom.CAM_SHAFT_XY[0]
    + dt_cylinder_gear_spec.ECCENTRICITY * math.sin(_CAM_PHASE),
    channel_frame_geom.CAM_SHAFT_XY[1]
    + dt_cylinder_gear_spec.ECCENTRICITY * math.cos(_CAM_PHASE),
)
CENTER_DISTANCE = math.dist(_HOME_PIN_XY, _HOME_CAM_XY)
RING_BORE_DIA = 30.8102  # 1.213: strap bore riding the eccentric cam
# +.005/.000 running bore (owner ruling 2026-11-21: "CH-03 strap bore +.003
# -> +.005 only batched with the next CH-03 spec change"); (upper, lower).
RING_BORE_DIA_BAND = (0.127, 0.0)
# The bore runs on the cylinder gear's integral eccentric cam (MHA-DT-12):
# (least, most) diametral clearance over both printed bands.
STRAP_DIAMETRAL_CLEARANCE = (
    RING_BORE_DIA + RING_BORE_DIA_BAND[1]
    - (dt_cylinder_gear_spec.CAM_DIA + dt_cylinder_gear_spec.CAM_DIA_BAND[0]),
    RING_BORE_DIA + RING_BORE_DIA_BAND[0]
    - (dt_cylinder_gear_spec.CAM_DIA + dt_cylinder_gear_spec.CAM_DIA_BAND[1]),
)
# Ring OD 1.61 over the bore: the radial strap wall follows from the two.
RING_OUTER_DIA = 40.894  # 1.61
RING_WALL = (RING_OUTER_DIA - RING_BORE_DIA) / 2.0  # radial strap wall
# Ring and shank at the original's proportions (owner ruling 2026-11-18,
# #3114; references ch13 page001_img02: the ring nearly fills the gap between
# neighbouring gears): the ring .170 thick, the shank stepped down to .13 on
# both faces (the photo reads it about .138; .13 is the two-place size whose
# title-block band stays inside the ring). Both pass between the same two tooth discs of the closed cam
# slot (cylinder_bank_layout), and the slot locates the rod along the bank:
# the ring slides between the two discs, and the fork carries its rocker arm
# with it (the arm floats on the pivot shaft, test_channel_axial_budget).
# The ring's near face prints as a location from the fork's datum face
# (+/-RING_FACE_BAND) and its thickness as a size at the ring
# (+/-RING_THICKNESS_BAND). .170 puts the near face on a three-place
# ordinate from the fork face (.035).
RING_THICKNESS = 4.318  # .170
# .32 (not the .31 nearest 8.0 mm): the shank's half-width is the two BASIC
# datum-B offsets, which print .16 exactly at the sheet's two places.
SHANK_WIDTH = 8.128  # .32
SHANK_THICKNESS = 3.302  # .13
# Fork (U-shaped clevis straddling the .098 +/-.001 rocker strap).
# Ring, shank, and fork share mid-plane z = 0 (cam/arm plane,
# rocker_bank_layout.ARM_MID_DZ). Because each inter-strap gap holds one tine
# from each adjacent rod, tines and slot carry explicit bands (Main ruling
# 2026-10 option b) referenced from one finished fork face (#982): near tine
# from datum face, slot as a size, far tine as 2X tine size, overall fork as
# REF. Floating arms (#3114) are checked hub-on-hub with 0.35 mm MIN clearance
# between adjacent forks (sh_vn_pivot_pin_rod_spec).
FORK_WIDTH = 9.906  # .39 across the fork (X), crown radius FORK_WIDTH / 2 on the pin
# Slot = the arm's thickest strap + the 0.10 running floor at its least,
# centred on its band so the ring-to-slot offset stays even.
FORK_SLOT_WIDTH = 2.6924  # .106
FORK_SLOT_BAND = (0.0508, -0.0508)  # +/-.002; (upper, lower) deviations
# Each tine, outer face to slot wall. The gap between neighbouring straps
# fixes the tine below the .080 wall target: .065 at its thinnest (MHA-CH-03
# RV-02).
TINE_THICKNESS = 1.7018  # .067
TINE_BAND = (0.0508, -0.0508)  # +/-.002; (upper, lower) deviations
TINE_MIN = TINE_THICKNESS + TINE_BAND[1]
FORK_THICKNESS = 6.096  # .240 outer face to outer face (Z): two tines and the slot
if not math.isclose(FORK_THICKNESS, 2.0 * TINE_THICKNESS + FORK_SLOT_WIDTH):
    raise AssertionError("the fork is its two tines and its slot")
# The reference fork thickness's worst-case spread: two tines and the slot.
FORK_THICKNESS_BAND = (
    2.0 * TINE_BAND[0] + FORK_SLOT_BAND[0],
    2.0 * TINE_BAND[1] + FORK_SLOT_BAND[1],
)
# The ring's near face from the fork's datum face (the near tine's outer
# face): the ring centred on the fork.
RING_FACE_NEAR = (FORK_THICKNESS - RING_THICKNESS) / 2.0  # .035
RING_FACE_BAND = (0.0508, -0.0508)  # +/-.002; (upper, lower) deviations
RING_THICKNESS_BAND = (0.0508, -0.0508)  # +/-.002; (upper, lower), at the ring
# The shank's near face from the same datum face, and its thickness: both at
# the title block's .XX (machinist review: a third place there served no
# function). .05 and .13 are the two-place pair whose bands leave neither
# shank face proud of its ring face, so the ring alone meets the tooth
# discs; the shank's mid-plane then stands .005 off the ring's, toward the
# datum face.
SHANK_FACE_NEAR = 1.27  # .05
_LINEAR_2PL = printed_band_mm(2, unit=UNIT)
SHANK_FACE_BAND = (_LINEAR_2PL, -_LINEAR_2PL)
SHANK_THICKNESS_BAND = (_LINEAR_2PL, -_LINEAR_2PL)
# (near, far) least step from each ring face down to its shank face.
SHANK_INSIDE_RING_MIN = (
    SHANK_FACE_NEAR + SHANK_FACE_BAND[1] - (RING_FACE_NEAR + RING_FACE_BAND[0]),
    RING_FACE_NEAR + RING_FACE_BAND[1] + RING_THICKNESS + RING_THICKNESS_BAND[1]
    - (SHANK_FACE_NEAR + SHANK_FACE_BAND[0] + SHANK_THICKNESS + SHANK_THICKNESS_BAND[0]),
)
if min(SHANK_INSIDE_RING_MIN) <= 0.0:
    raise AssertionError("a shank face can stand proud of its ring face")
if SHANK_THICKNESS + SHANK_THICKNESS_BAND[1] < WALL_TARGET_MM:
    raise AssertionError("the rod's thinnest ring/shank section is under drawing-guidelines.md rule 17 (walls and webs)'s .080 in")
# The flat slot floor (the crotch) below the pin centre. The arm's curved
# bottom edge dips into the slot as the arm turns on the pin; the floor clears
# it by 1.0 MIN at the printed worst case of both parts through the solved
# swing (sh_vn_pivot_pin_rod_spec.BUDGET). SlotDepth (crown top to floor) prints
# .58.
FORK_CROTCH_BELOW_PIN = 14.732 - FORK_WIDTH / 2.0  # SlotDepth .58
# The fork boss's root step onto the shank. The bridge below the slot floor
# (ForkBossLength less SlotDepth, both .XX from the crown top) keeps .080 MIN.
FORK_BASE_BELOW_PIN = 18.034 - FORK_WIDTH / 2.0  # ForkBossLength .71
# MHA-SH-VN-58 rod pivot pin presses through both tines and runs in the arm's
# #47 hole (user ruling 2026-10-09, PR #1292 review F1; sh_vn_pivot_pin_rod_spec).
# Owner ruling 2026-11-24 (fit audit Q3): reamed with .0775 reamer, printed
# with no band; the pin is the gauge (hand entry rejects the rod, owner ruling
# 2026-11-28). Model uses reamer size; PIN_HOLE_LIMITS is an unprinted analysis
# band (sh_vn_pivot_pin_spec.HOLE_REAMED_LIMITS). No countersink so full tine
# thickness carries the press fit.
PIN_HOLE_LIMITS = (1.9685, 1.97866)  # .0775-.0779 in, the reamer's cut
PIN_HOLE_DIA = 1.9685  # .0775 in, the reamer
if PIN_HOLE_DIA != PIN_HOLE_LIMITS[0]:
    raise AssertionError("the pin hole's model must be its reamer's size")
# Modelled fillet for slot-floor corners and shank-to-fork-step ledges, inside
# title-block INSIDE CORNERS R.040 MAX (which governs on the print). Shank-to-
# ring and shank-to-fork-step plan corners keep the 1/8 in end mill radius and
# print R.065 (owner ruling 2026-11-23, tool audit Q9;
# ch_connecting_rod_notes.SHANK_CORNER_R). Shank-face-to-ring-OD steps (.015
# near, .025 far at nominal, build_ch_connecting_rod.RING_STEPS) stay sharp
# under title-block MAX. R.040 MAX clears the arm over the slot floor
# (checked against sh_vn_pivot_pin_rod_spec).
INSIDE_CORNER_R = 0.5  # model only, never printed
if 2.0 * INSIDE_CORNER_R >= FORK_SLOT_WIDTH + FORK_SLOT_BAND[1]:
    raise AssertionError("the slot floor's corner radii meet across the slot")

# Derived spans (mirror build_ch_connecting_rod).
RING_OUTER_RADIUS = RING_OUTER_DIA / 2.0
FORK_CROWN_RADIUS = FORK_WIDTH / 2.0  # centred on the pin
FORK_TOP_Y = CENTER_DISTANCE + FORK_CROWN_RADIUS  # crown top
FORK_CROTCH_Y = CENTER_DISTANCE - FORK_CROTCH_BELOW_PIN
FORK_BASE_Y = CENTER_DISTANCE - FORK_BASE_BELOW_PIN
RING_BOTTOM_Y = -RING_OUTER_RADIUS

SURFACE_FINISHES = (
    SurfaceFinishControl(
        "strap_bore", MACHINED_UM, CylinderFace(RING_BORE_DIA), display_unit=UNIT
    ),
)


# Marked-dimension contract and drawing prose (DRAWING_NOTES /
# ISOMETRIC_VIEW_NOTE) live in ``ch_connecting_rod_notes`` (codex #354) so
# drawing-only edits never rebuild ``build_ch_channel_assembly``.


# Manufacturing GD&T limits: the sheet prints the inch text, the budgets read
# the derived millimetre zone. The pin hole's zone is the circle round the
# title block's square ±.005 location (Ø.014): nothing in the joint budgets
# fails at it, so rule 4 leaves the location at the title block (was Ø.008;
# no failure at .002 looser either).
GEOMETRIC_TOLERANCES_IN: dict[str, str] = {
    "rocker pin hole position": ".014",
}
GEOMETRIC_TOLERANCES_MM: dict[str, float] = {
    key: float(value) * 25.4 for key, value in GEOMETRIC_TOLERANCES_IN.items()
}

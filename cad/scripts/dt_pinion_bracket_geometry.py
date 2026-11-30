r"""Geometry-only contract for the pinion swing bracket.

Holds the nominal inputs shared by the part and drive-train assembly, without
drawing notes or annotation metadata so wording edits do not re-key
``build_drive_train_assembly``.
"""

from __future__ import annotations

import _config
from _package_units import drawing_unit
from _printed_tolerance import printed_deviations

# #290: the registry row's drawing_unit (in) is this sheet's unit; every band
# and place below is authored for it, and the drive train, the rig layout and
# the set-pin webs read the printed rows through it.
UNIT = drawing_unit("parts/dt-pinion-bracket", _config.parts("dt-pinion-bracket"))


# cad/config/dimensions.yaml "Chapter 25", photo-scaled (ch25 page002_img01 at
# ~10 px/mm on the Ø22.4 drum, page001_img02): short near-vertical strap (~28
# pivot-to-arbor, ~15 wide) with the pivot block under the drum. Pivot bore is
# at origin, arbor bore at (0, C2C), and the blind follower-pin seat enters the
# -X edge (machine east after assembly Ry(180)) above the pivot, resting on the
# cam collar (p. 68 arrow). #290: WIDTH, C2C, and PIN_DROP are kinematic
# closures, so they keep millimetre nominals and print rounded inches judged at
# their printed limits.
WIDTH = 15.0
C2C = 28.0
# THICKNESS from ch25 page001_img01 (frames both straps; Ø22.433 drum = 174 px,
# 7.76 px/mm; foreshortened face+edge: front 61+62 px -> T=9.4, back 86+40 px
# -> T=7.6). U28 (2026-09-23) set 9.0 inside that band; #290 puts it on the .XX
# grid at .36 (rule 3). Using .36 (rule 17 fixes thin walls with geometry,
# Codjiflo on #2106) keeps both PIN_SEAT_WEB_WORST and STRAP_FACE_WEB_WORST
# above the .080 target with the seat and cross hole centered at .180 and .18.
THICKNESS = 9.144  # .36
THICKNESS_PLACES = 2  # Depth prints .XX (dt_pinion_bracket_spec.DRAWING_PRECISION)
# (thinnest, thickest) at the printed .XX limits (.35/.37).
THICKNESS_LIMITS = tuple(
    THICKNESS + d for d in printed_deviations(THICKNESS, THICKNESS_PLACES, unit=UNIT)
)
# The pivot bore is the .2510 reamer's size, the MHA-DT-19 shaft its gauge
# (fit audit F16); the arbor bore is drilled 5/16 and the MHA-DT-22 journals
# are turned to it (owner ruling 2026-11-24, fit audit question 12).
PIVOT_BORE = 6.3754  # .2510 reamer
# Pivot bore analysis band (.2510-.2515, modelled reamer cut, unprinted); kept
# here so strap-pin stacks read it without importing the drawing spec.
PIVOT_BORE_BAND = (0.0127, 0.0)
# MHA-DT-19 shaft nominal 1/4 in (mirrors dt_pinion_pivot_shaft_spec.SHAFT_DIA
# without a circular import; pinned by test_dt_drive_train_assembly_stack).
PIVOT_SHAFT_DIA = 6.35
ARBOR_BORE = 7.9375  # 5/16 drill
# #290: MHA-DT-25 stud is 5/32 drill rod bonded in a .157 +.003/.000 seat
# finished with a 1/8 end mill (owner ruling 2026-11-23, tool audit Q8).
PIN_BORE = 3.9878  # .157
PIN_DROP = -7.0  # Negative: stud seat is 7 mm above the pivot bore on the
# straight flank (U28 raised from 6 mm for 2.4 mm web to Ø6.35 pivot bore and
# 2.1 mm lift-cam thin wall at the same park gap).
PIN_SEAT = 4.064  # .16
# Option E-a: the 1/16 cross hole runs along local X on the strap mid-plane,
# this far from the part origin face (build_dt_pinion_bracket drives it, the
# drive train reads it to place the MHA-DT-VN-63 pins).
CROSS_HOLE_CZ = THICKNESS / 2.0

R_END = WIDTH / 2.0
HALF_WIDTH = R_END
OVERALL_LENGTH = C2C + 2.0 * R_END

# Printed places of the dimensions whose bands the E-a cross-hole webs read
# (dt_vn_pinion_strap_pin_spec).  dt_pinion_bracket_spec.DRAWING_PRECISION states them
# natively from these, so a precision change reaches the web gates by itself
# (restricted review, ruling 3).
# The end radii are the unmated outline: .XX (R.30), whose band still buries
# the longest set pin in the narrowest foot (PIN_BURIED_MARGIN).
END_RADIUS_PLACES = 2  # BottomCapRadius / TopCapRadius
# CrossHoleCz, from broad face A: half the thickness, at .XX (.18); the far-face
# web clears the .080 target at that row.  The hole's height prints no offset:
# its centre sits on the pivot-axis line the flank view draws, an implied zero
# the webs charge (dt_vn_pinion_strap_pin_spec).
CROSS_HOLE_CZ_PLACES = 2


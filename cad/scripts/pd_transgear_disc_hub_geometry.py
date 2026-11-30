r"""The hub-flange ↔ reducer-disc joint: three #0-80 disc screws on one circle,
and the hub's spigot the disc pilots on.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` import.  The one
authority for what two parts cut and must agree on: the brass hub's flange
(MHA-PD-17, ``transgear_disc_hub_spec``) carries the #51 (.067) clearance
holes and the reducer disc (MHA-PD-06, ``rack_pinion_spec``) the #0-80 taps;
the three 91794A055 fillister screws (MHA-SH-VN-59) join them on a Ø.70
circle, the operation video's reading (owner ruling 2026-11-29, #3902, H2:
video-faithful disc hub, accept thin walls; its tap web to the disc's
Ø.480 bore is an owner-accepted shortfall, ``rack_pinion_spec`` states it,
and the hub's spec keeps the heads wholly on its flange).  The hub's rear
spigot passes the disc's bore and seats on
the MHA-PD-10 sleeve's step face (R9-68): its diameter clears the disc's
bore (the disc is centred at assembly) and its length is the disc front
face's station ahead of the step, so the disc's, the sleeve's and the hub's
specs and the cluster fit read it here.
Nothing here imports either part's spec, so the disc's spec reads the joint
without reaching the hub's (which reads the cluster fit, which reads the
disc).

Decimal inch (#290): both sheets print inches; every nominal below is the
exact millimetre value of its printed inch size.

Both parts' local frames put the gear axis on Z through the origin, with the
pattern's 0° on local +X and the angles counter-clockwise seen from +Z.  Both
parts sit in the machine unrotated, so local +X is the machine's +X.
"""

from __future__ import annotations

import math

import _config
from _package_units import drawing_unit
from _printed_tolerance import printed_band_mm

# The hub sheet prints the bolt circle; the disc reads the same unit.
UNIT = drawing_unit(
    "parts/pd-transgear-disc-hub", _config.parts("pd-transgear-disc-hub")
)


SCREW_THREAD = "#0-80"
# MHA-PD-VN-55, McMaster 91794A055 (_mcmaster_91794a055 sizes it).
SCREW_COUNT = 3
SCREW_ANGLES_DEG = (0.0, 120.0, 240.0)
# The flange's drilled clearance hole the disc's taps are spotted through:
# a #51 drill.
SCREW_HOLE_DIA = 1.7018  # .067
BOLT_CIRCLE_DIA = 17.78  # .70
# The operation video's reading (≈.69 at 3:35, t215 face-on, scaled from the
# disc OD 3.166), owner ruling 2026-11-29 (#3902, H2, refined for rules
# 17/18: BC .70 per video .69, spigot/disc bore reduced).  Printed at .XX:
# ±.01 on the diameter is the ±.005 radial hole-position band every stack
# of the joint uses (contract §8, "hole position").
BOLT_CIRCLE_PLACES = 2
BOLT_CIRCLE_POSITION_TOL = printed_band_mm(BOLT_CIRCLE_PLACES, unit=UNIT) / 2.0

if len(SCREW_ANGLES_DEG) != SCREW_COUNT:
    raise AssertionError("one pattern angle per disc screw")

# The retained hub spigot (R9-68): Ø.477 REF in the disc's bore, made to fit
# (drawing-guidelines.md rule 4, form 2): the disc's bore is reamed with
# a .4800 chucking reamer (tools.reamer-4800, to order, not owned) and
# prints no band, and the spigot is turned last to that bore, so its size
# prints REF with no limits and SPIGOT_CLEARANCE, the diametral clearance in
# the bore, is the printed requirement.  Owner ruling 2026-11-29 (#3902, H2,
# refined for rules 17/18: spigot/disc bore reduced): the spigot is the
# smallest whose finished wall over the hub's .3140 largest bore holds the
# .060 floor (pd_transgear_disc_hub_spec.BORE_WALLS_FINISHED), which takes
# the disc's bore, and with it the disc's tap web at the video's Ø.70
# circle, as far from the taps as the floor allows.  It was Ø.498 in a .501
# bore at the Ø.75 circle.
# What each end of the clearance protects: under the least the disc cannot
# be tapped central to its assembled tooth-space runout
# (pd_rack_pinion_spec.PART_TOOTH_SPACE_RUNOUT_TIR_MM); over the greatest
# the disc floats further off the hub's axis while its taps are spotted and
# the taps' finished web to the disc's bore falls
# (pd_rack_pinion_spec.TAP_TO_BORE_WALL_FINISHED), and a smaller spigot
# thins its own wall over the hub's bore under the floor
# (pd_transgear_disc_hub_spec.BORE_WALLS_FINISHED).
# SPIGOT_DIA_BAND is the ANALYSIS band, the modelled result of that fit
# under the disc bore's own analysis band (.480-.482): .475 (the least bore
# less the greatest clearance) to .479 (the greatest bore less the least),
# never a printed limit; pd_rack_pinion_spec proves the pair.
# Its length runs from the flange's rear face to its end on the sleeve's
# step: a term of the disc cluster's stack (transgear_cluster_fit.SP, and
# the disc front's station, pd_transgear_feed_pinion_spec.
# DISC_FRONT_STATION_BAND) that spends the collar-to-disc air.  It prints
# plain at three places, so its band is the title block's .XXX row (delegated
# ruling D21, 2026-11-25): there the statistical collar air
# (pd_cluster_air.COLLAR_AIR) clears its floor, and the third place is
# functional because the length places the set-screw and oil-hole station
# on MHA-PD-10: at .XX the oil hole thins under RV-10's .042 to the nose
# (pd_transgear_disc_hub_spec.OIL_HOLE_TO_NOSE_WORST).
SPIGOT_DIA = 12.1158  # .477 REF
SPIGOT_CLEARANCE = (0.0762, 0.127)  # printed (least, greatest) diametral: .003-.005
SPIGOT_DIA_BAND = (0.0508, -0.0508)  # analysis (upper, lower) deviations: +.002/-.002
SPIGOT_DIA_PLACES = 3
SPIGOT_LENGTH = 3.6576  # .144
SPIGOT_LENGTH_PLACES = 3
SPIGOT_LENGTH_BAND = printed_band_mm(SPIGOT_LENGTH_PLACES, unit=UNIT)


def screw_centres() -> tuple[tuple[float, float], ...]:
    """``(x, y)`` of each screw axis in either part's local frame (mm)."""
    radius = BOLT_CIRCLE_DIA / 2.0
    return tuple(
        (radius * math.cos(math.radians(angle)), radius * math.sin(math.radians(angle)))
        for angle in SCREW_ANGLES_DEG
    )


# The equation factors both parts' sketches use to drive the 120° and 240°
# centres from the one "BoltCircleDia" global: x = BC / 4, |y| = BC · √3 / 4.
BOLT_CIRCLE_X_FACTOR = 0.25
BOLT_CIRCLE_Y_FACTOR = math.sqrt(3.0) / 4.0

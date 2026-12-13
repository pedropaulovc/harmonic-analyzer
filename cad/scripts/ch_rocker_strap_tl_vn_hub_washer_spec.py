r"""MHA-CH-13-TL-VN-52, the rocker strap fixture's hub washer: McMaster 96659A104.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure. Shop fixture hardware (cad/docs/subsystem-identities.md) for the
rocker-strap sub-plate fixture MHA-CH-13-TL-00: a standard #10 SAE flat washer
under the #10-32 hub screw's head (MHA-CH-13-TL-VN-51), bearing on the strap
blank's top round its reamed hub hole while the outline is cut. Used as
supplied from the owned pack of 100 (PO 1103PCAMPOS, bought as MHA-SM-VN-54).

Owner rulings 2026-11-23 (Pedro): "change the screw to #10-32. The sub-plate's
tapped hole becomes #10-32 ... The washer is then a #10 SAE washer you already
own (McMaster 96659A104, .219 x .500, pack of 100 from PO 1103PCAMPOS), used as
supplied. The made washer, its drawing and its lathe traveler are deleted."
Owner ruling 2026-12-11 (Pedro): dropped the earlier washer measurement and
selection ritual ("rocker strap traveler seems too pedantic telling operator to
mic sae washers"): an unselected ASME B18.21.1 #10 SAE washer clears the
programmed outline cutter (bottom arc nominal 7.746 mm from the hub centre)
centred by eye and even pushed fully to the worst side. With the sub-plate's hub
hole at the title block's .XXX (+/-.005, the drilled-hole row of the shop
table; release v57 review), it clears by 0.91 mm centred and 0.37 mm pushed
aside, over the owner's 0.22 mm floor.

Catalogue (``_mcmaster_96659a104``, read live again 2026-11-23): 18-8
stainless SAE washer for a No. 10 screw, ID .219, OD .500, thickness .036 to
.065, ASME B18.21.1 (Table 11: ID .214-.227, OD .495-.515; section 4.5: "The
runout of the outside diameter to the inside diameter shall not exceed the
inside diameter tolerance", .013). The recipe
is the shared ``diagnostics/diag_build_96659A104.py`` (catalog-only), modelled
at the nominal diameters and the thickness range's mid value.

Part frame: the recipe's +Y axis turned onto +Z; z = 0 the face on the
strap, the face under the screw head at z = THICKNESS; the axis published
as ``ScrewAxis`` (Top ∩ Right).

Mirrored constants: the strap's hub hole and bottom-arc radius, the plan's
keep-out, the programmed bottom-arc nominal distance from the hub and the
plate's hub position band are copied, not imported (the strap spec pulls the
rocker-arm spec into this closure, the plate spec would re-key the washer on
every plate edit, and no COM leaf may read a plan TOML);
``test_ch_rocker_strap_tl_vn_hub_washer_hardware`` asserts each copy.
"""

from __future__ import annotations

import math

import _config
import _mcmaster_91255a267 as screw
from _mcmaster_96659a104 import DIMS

PART_NAME = "ch-rocker-strap-tl-vn-hub-washer"
_ROW = _config.parts("ch-rocker-strap-tl-vn-hub-washer")
PART_NUMBER = str(_ROW["number"])
SKU = DIMS.part_no
QUANTITY = 1
if int(_ROW["quantity"]) != QUANTITY:
    raise AssertionError(f"{SKU}: one washer under the hub screw")
INCH = 25.4

# --- The modelled washer (catalogue nominals, mid thickness) -------------------
OUTER_DIA = DIMS.od
BORE_DIA = DIMS.id
THICKNESS = DIMS.thickness
THICKNESS_MAX = DIMS.thickness_max
THICKNESS_MIN = DIMS.thickness_min

# --- Standard ASME B18.21.1 Table 11 No. 10 limits (unselected) ----------------
OD_MIN = DIMS.od_min  # .495
OD_MAX = DIMS.od_max  # .515
BORE_MIN = DIMS.id_min  # .214
BORE_MAX = DIMS.id_max  # .227
if not BORE_MIN > screw.MAJOR_DIA:
    raise AssertionError("the smallest washer bore does not pass the #10 screw")

# --- Mirrored mates (asserted against their authorities in the pytest) ---------
# The strap plan's hub keep-out: bushing_flange_dia_mm, bushing_clearance_mm
# and bushing_stack_height_mm. 13.94 mm (.549 in) leaves 0.085 mm (.0033 in)
# margin over REACH_CENTRED_MAX while keeping flange/2 + clearance (7.470 mm)
# inside the 7.492 mm lower profile band.
PLAN_FLANGE_DIA = 13.94
PLAN_CLEARANCE = 0.5
PLAN_STACK_HEIGHT = 5.1308
# MHA-CH-13's accepted hub hole (Op 120 / TV-001: .4010 no-go pin,
# ch_rocker_hub_land.STRAP_HOLE_PROVEN[0]).
STRAP_HOLE_DIA_MAX = 10.1854
# MHA-CH-13's nominal bottom-arc distance from the hub centre (the finish pass
# cutter edge in ch-rocker-strap-06-outline; rough pass is 0.2 mm farther out)
# and the arc's radius (_rocker_interface.R_BOTTOM), its centre on the fence
# side of the hub.
PROGRAM_CUTTER_EDGE_MIN = 7.746
BOTTOM_ARC_RADIUS = 815.746
# MHA-CH-13-TL-01: the hub hole's position from X0 and Y0, the title block's
# .XXX (+/-.005) each way: the drilled-hole row of the shop table.
HUB_LOCATION_TOL = 0.127

# --- Reach: an unselected ASME B18.21.1 washer ---------------------------------
# Its bore against the smallest class 3A screw; its OD off its bore by the
# standard's runout; the tapped hole off the programs' hub centre by its
# position band. The screw's own play in the tapped thread is not added:
# snugged, the thread's flanks centre it.
#
# Runout is a full indicator reading: section 4.5's .013 bounds the OD's
# eccentricity to its bore at half that, .0065 (release v57 review; the
# earlier full-offset reading counted it twice).
RADIAL_PLAY_MAX = (BORE_MAX - screw.MAJOR_DIA_MIN) / 2.0  # 0.5461
ECCENTRICITY_MAX = DIMS.od_id_runout_max / 2.0  # 0.1651
# Radially the tap may stand off the hub centre by the band on both axes.
SCREW_AXIS_ERROR_MAX = HUB_LOCATION_TOL * math.sqrt(2.0)  # 0.1796
# Toward the cutter only the Y (fence) band counts: the bottom arc is centred
# on the fence side, 808 mm beyond the hub, so the X band moves the screw
# along the arc and closes the air by its sagitta, 1e-5 mm (release v57
# review; the earlier radial sqrt(2) over-counted it). Taken exactly.
_HUB_TO_ARC_CENTRE = BOTTOM_ARC_RADIUS - PROGRAM_CUTTER_EDGE_MIN
SCREW_TOWARD_CUTTER_MAX = (
    math.hypot(_HUB_TO_ARC_CENTRE + HUB_LOCATION_TOL, HUB_LOCATION_TOL)
    - _HUB_TO_ARC_CENTRE
)  # 0.1270
REACH_CENTRED_MAX = OD_MAX / 2.0 + ECCENTRICITY_MAX + SCREW_AXIS_ERROR_MAX  # 6.8852
REACH_MAX = (
    OD_MAX / 2.0 + ECCENTRICITY_MAX + SCREW_TOWARD_CUTTER_MAX + RADIAL_PLAY_MAX
)  # 7.3787, toward the cutter
# Centred by eye (its bore's play taken up evenly) its rim stays inside the
# plan's flange diameter, so the cutter passes the plan's whole clearance off.
if not REACH_CENTRED_MAX <= PLAN_FLANGE_DIA / 2.0 + 1e-9:
    raise AssertionError("centred, an unselected washer breaks the plan's flange")
# Pushed fully aside, an unselected washer still clears the programmed finish
# cutter edge (7.746 mm) by 0.367 mm (.0145 in), 0.147 mm (.0058 in) above the
# 0.22 mm floor accepted by the owner on 2026-11-24; the traveler centres it
# and watches the first level on the first blank.
ACCEPTED_WORST_CLEARANCE = 0.22
WORST_CLEARANCE = PROGRAM_CUTTER_EDGE_MIN - REACH_MAX  # 0.367
if not WORST_CLEARANCE >= ACCEPTED_WORST_CLEARANCE:
    raise AssertionError(
        f"pushed fully aside an unselected washer is {WORST_CLEARANCE:.3f} mm from "
        f"the programmed cutter, under the {ACCEPTED_WORST_CLEARANCE} mm floor"
    )

# --- Land: it bears on the strap round the hub hole ----------------------------
BEARING_LAND_CENTRED_MIN = (OD_MIN - STRAP_HOLE_DIA_MAX) / 2.0  # 1.194
BEARING_LAND_MIN = (
    BEARING_LAND_CENTRED_MIN - RADIAL_PLAY_MAX - ECCENTRICITY_MAX - SCREW_AXIS_ERROR_MAX
)  # 0.303
if not BEARING_LAND_CENTRED_MIN > 1.0:
    raise AssertionError("the washer leaves no land on the strap round its hub hole")
if not BEARING_LAND_MIN > 0.0:
    raise AssertionError(
        "pushed to one side the washer no longer covers the hub hole all round"
    )
if not BORE_MAX < STRAP_HOLE_DIA_MAX:
    raise AssertionError("the washer bore is larger than the hub hole it covers")
# The smallest head still bears on the washer all round its bore.
HEAD_LAND_MIN = (screw.HEAD_DIA_MIN - BORE_MAX) / 2.0 - RADIAL_PLAY_MAX
if not HEAD_LAND_MIN > 0.5:
    raise AssertionError("the screw head can drop into the washer's bore")

# --- Stack: the thickest washer under the tallest head -------------------------
STACK_HEIGHT_MAX = THICKNESS_MAX + screw.HEAD_HEIGHT  # 4.216, .166
if not STACK_HEIGHT_MAX <= PLAN_STACK_HEIGHT:
    raise AssertionError("washer and screw head break the plan's hub stack height")
if not screw.HEAD_DIA < OD_MIN:
    raise AssertionError("the screw head overhangs the washer")


def washer_volume() -> float:
    """Nominal annulus volume of the modelled washer, in mm^3."""
    return math.pi / 4 * (OUTER_DIA**2 - BORE_DIA**2) * THICKNESS

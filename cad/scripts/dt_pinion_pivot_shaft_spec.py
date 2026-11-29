r"""Pure-data dimensional contract for the pinion strap torque shaft (MHA-DT-19)
and its manufacturing drawing.

No SolidWorks/COM imports. Plain Ø6.35 steel shaft with shallow spherical
crowns at both ends; the two swing straps rock on it.

Part frame: axis along Z, origin on the axis at the front end of the cylinder,
body toward +Z. Modeled as a Right-plane half-profile revolve (sketch u = -z)
so diameter and body length import into the side view (drawing-guidelines.md
rule 11), plus Right-plane revolved crowns at both ends and one Right-plane cut
for both pin holes (carrying overall tip-to-tip length). Nominals drive part
equation globals and drawing coordinate math; ``DRAWING_DIMENSIONS`` matches
part marks and drawing keeps (``test_dt_pinion_pivot_shaft_drawing.py``).
"""

from __future__ import annotations

import _config
from _fit_shaft_h import SHAFT_H
from _gtol_cylinder import CylinderFace
from _package_units import drawing_unit
from _surface_finish import MACHINED_UM, SurfaceFinishControl
import dt_vn_pinion_strap_pin_spec as _strap_pin
from pinion_rig_layout import (
    TORQUE_SHAFT_LEN,
    TORQUE_SHAFT_PIN_HOLE_Z,
)

UNIT = drawing_unit(
    "parts/dt-pinion-pivot-shaft", _config.parts("dt-pinion-pivot-shaft")
)
SHAFT_DIA = 6.35  # 1/4 in: rides both pivot blocks' east bores and the straps
# Set back-flush with the back block's outer face; ruling (c) moved the front
# block inboard to the front strap (pinion_rig_layout), 192 -> 182.0, then
# the worst fitted stack (Codex #854 P1) made it long enough that the
# shortest shaft still bears 9.5 of the front block
# (pinion_rig_layout.torque_shaft_bearing_stack).
SHAFT_LEN = TORQUE_SHAFT_LEN
CAP_SAG = 1.27  # .05; shallow spherical crown height at each end
CAP_RADIUS = ((SHAFT_DIA / 2.0) ** 2 + CAP_SAG**2) / (2.0 * CAP_SAG)
SHAFT_DIA_BAND = SHAFT_H
# U27 (Main, 2026-09-24): length uses the title-block .XX band (#290, read by
# rig stacks). Pinned to the straps (option E-a), the shaft rides the cluster's
# 0.25 +/- 0.10 end play; drilled back-flush at the back stop, its back end
# stays inside the back block while still bearing past its flush floor
# (pinion_rig_layout.torque_shaft_back_bearing_stack).
# Nothing stands on the shaft axis past either block: the nearest body,
# MHA-DT-16 lever, rides the lift rod 18.63 off axis (hub 8.95 radial clear,
# arm >= 12.42 clear across the -82 deg throw;
# test_dt_drive_train_support_layout::test_torque_shaft_length_band_clears_both_ends).
# Decimal places set tolerance (drawing-guidelines.md rule 3): body length,
# crown height, and overall length use .XX; OD carries its running band and the
# spring-pin hole carries +.0025/0 at four places. Crown sphere radius is REF
# because crown height and toleranced diameter fix it.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "ShaftProfile": {"ShaftDia": 4, "ShaftLength": 2},
    "CapFrontProfile": {"CapFrontSag": 2, "CapFrontR": 2},
    "PinHoleProfile": {"PinHoleDia": 4, "OverallLength": 2},
}

# Option E-a set pins (dt_vn_pinion_strap_pin_spec): one cross hole under each
# MHA-DT-14 strap, match-drilled through the undrilled strap (owner ruling
# 2026-11-21) with the shaft back-flush and the cluster at the back stop
# (pinion_rig_layout), placing them at the strap mid-planes from local z 0.
# The print omits the station because the strap sets it at assembly while shaft
# length floats +/-.01.
PIN_HOLE_DIA = _strap_pin.HOLE_DIA
PIN_HOLE_BAND = _strap_pin.HOLE_BAND  # the spring pin's functional band
PIN_HOLE_Z = TORQUE_SHAFT_PIN_HOLE_Z  # (front, back), pinion_rig_layout
# The drilling set-up the pin-hole stations and both bearing stacks assume is
# an assembly step: Main's re-ruling (2026-09-26) moved it to MHA-DT-00's
# SHAFT DRILL SET (pinion_rig_fitup.SHAFT_DRILL_STEP), where the fitter
# drills, superseding the #858 restricted review's rulings 2 and 3.  The
# hole's callout is sheet text (draw_dt_pinion_pivot_shaft), so wording edits
# never re-key the part.

SURFACE_FINISHES = (
    SurfaceFinishControl(
        "bearing", MACHINED_UM, CylinderFace(SHAFT_DIA), display_unit=UNIT
    ),
)

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    feature: set(names) for feature, names in DRAWING_PRECISION.items()
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for names in DRAWING_PRECISION.values()
    for name, places in names.items()
}
if len(DRAWING_PRECISION_BY_NAME) != sum(map(len, DRAWING_PRECISION.values())):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")

# Both crowns share one recipe; the front callout prints "BOTH ENDS".
CROWN_CALLOUT = "BOTH ENDS"
OVERALL_LEN = SHAFT_LEN + 2.0 * CAP_SAG  # tip to tip, a reference

# Part-specific facts a machinist cannot read off the views
# (drawing-guidelines.md rule 7). A 7.4 in long 1/4 in bar is turned between
# centres; nothing bears on either crown apex, so centre holes are acceptable.
DRAWING_NOTES = "CENTRES OK."
# Isometric renders at ISO_SCALE (1, 2) while sheet/title block reads 1:1.
ISO_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:2"

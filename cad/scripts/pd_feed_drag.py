"""The paper feed's operating demand: the platen's drag at the feed pinion.

Pure data for the paper drive's torque checks (#3902): the MHA-PD-17 hub's
set screw on the MHA-PD-10 flat reads ``FEED_TORQUE_AT_SLEEVE_NMM``, and the
knob axis refers the same demand through the 150:15 reducer to its own
shaft.  Owner ruling 2026-11-29 (#3902, via Main): the operating demand is
the platen's drag, not the operator's hand; at abuse (the platen against an
end, the knob forced) the hub slips on the flat before anything breaks, and
the feed rack sets paper position, so a slip costs no part.

The platen (MHA-PD-02, brass) hangs from the support bar on its steel top
guide, which slides on the bar's steel top edge, and the 12T feed pinion
drives it through the rack.  Its weight is estimated, not weighed:

- the plate as a solid block, ``pd_platen_spec.PLATE_WIDTH`` x
  ``PLATE_HEIGHT`` x ``PLATE_THICKNESS`` (holes and pockets not deducted),
  in C36000 brass at 8.50 g/cm^3 (Copper Development Association, C36000
  data sheet: 0.307 lb/in^3);
- times ``MOVING_MASS_ALLOWANCE`` for what travels with it: the two steel
  guides, the MHA-PD-26 rack, the clips, their screws and the paper.

The drag is that weight times ``FRICTION_COEFFICIENT``, the dry static
coefficient of mild steel on mild steel (Engineering ToolBox, "Friction and
Friction Coefficients for Various Materials": 0.74), the highest pair on the
platen's path, taken unlubricated.  The demand at the sleeve is that drag at
the 12T's pitch radius.
"""

from __future__ import annotations

import pd_platen_spec as PLATEN
import pd_transgear_feed_pinion_spec as SLEEVE

GRAVITY_M_S2 = 9.80665
BRASS_DENSITY_G_CM3 = 8.50
MOVING_MASS_ALLOWANCE = 1.5
FRICTION_COEFFICIENT = 0.74

PLATE_VOLUME_MM3 = PLATEN.PLATE_WIDTH * PLATEN.PLATE_HEIGHT * PLATEN.PLATE_THICKNESS
MOVING_MASS_KG = PLATE_VOLUME_MM3 * 1e-3 * BRASS_DENSITY_G_CM3 * 1e-3 * MOVING_MASS_ALLOWANCE
FEED_DRAG_N = MOVING_MASS_KG * GRAVITY_M_S2 * FRICTION_COEFFICIENT
FEED_PINION_PITCH_RADIUS_MM = SLEEVE.PITCH_DIA / 2.0
FEED_TORQUE_AT_SLEEVE_NMM = FEED_DRAG_N * FEED_PINION_PITCH_RADIUS_MM

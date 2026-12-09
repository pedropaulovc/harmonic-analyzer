"""The WP-500 3D probe's body for the travelers' reach tests.

The vendor's nominal dimensions (gauges.touch-probe-3d, from the drawing the
owner supplied in #4213) less a stated clearance: a probe touch is clear when
nothing within BODY_R_IN of the probe's axis stands more than REACH_IN above
the ball's centre.
"""

from __future__ import annotations

import _shop_equipment

IN = 25.4
_PROBE = _shop_equipment.load()["gauges"]["touch-probe-3d"]

# Kept between the body's face and anything under it: the drawing's nominal
# figures carry no tolerance, and the stylus deflects before it triggers.
FACE_CLEARANCE_IN = 0.10
BODY_R_IN = _PROBE["body_diameter_mm"] / 2 / IN
REACH_IN = _PROBE["body_face_to_ball_centre_mm"] / IN - FACE_CLEARANCE_IN

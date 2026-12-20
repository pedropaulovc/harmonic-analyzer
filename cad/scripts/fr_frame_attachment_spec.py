"""Frame cross-screw installation geometry, in millimetres (decimal-inch grid).

Reconstruction approved by the user: stock 90280A837 screws pass through
match-drilled column walls and engage both casting walls. No bonded inserts.
The sockets and recessed purchased caps preserve the finished frame height.
"""

from frame_column_stations import (
    COLUMN_SOCKET_DEPTH,
    COLUMN_SOCKET_DIAMETER,  # noqa: F401  re-exported for existing importers
)
from fr_harmonic_base_spec import GREEN_TOP
from fr_vn_tube_frame_cap_spec import TOTAL_HEIGHT as CAP_HEIGHT, WALL_THICKNESS as CAP_ROOF
from top_frame_plane import TOP_FRAME_RAIL_TOP_Y  # noqa: F401  re-exported for importers
from top_frame_plane import TOP_FRAME_UNDERSIDE_Y

# The socket pair now lives in frame_column_stations: fr_harmonic_base_spec
# authors the socket-bore surface finishes and so needs the bore size, but
# this module derives its heights from fr_harmonic_base_spec and cannot be
# imported from there. The socket mouths open on the green land (user ruling
# 2026-10-09: the black deck is a raised pad clear of the columns), so the
# seated tube end stays at y 25.4 and the cross screws stay 1/2 in above it.
SOCKET_MOUTH_Y = GREEN_TOP
COLUMN_BOTTOM_Y = SOCKET_MOUTH_Y - COLUMN_SOCKET_DEPTH
BASE_SCREW_Y = COLUMN_BOTTOM_Y + 12.7  # .500 above the seated tube end
BASE_SCREW_SEAT_Z = 132.9944  # 5.236
# The top frame's insert plane (its mid plane) and its taps, .72 below its
# rail top (MHA-FR-02 prints them at .XX off that face), .0015 below the mid
# plane. The faced underside (top_frame_plane, 39.358) is the plane the
# summing knife mounts clamp to; the hanger washers seat on the rail top one
# 1.437 rail band (36.4998) above it, and the mid plane is half a band above
# it. The plane's inch-grid station puts the installed tap axis on the .001
# grid too (40.075).
TOP_FRAME_MID_Y = TOP_FRAME_UNDERSIDE_Y + 36.4998 / 2.0  # 1017.9431
TOP_SCREW_Y = TOP_FRAME_MID_Y - 0.0381  # 1017.905, 40.075
if abs(TOP_SCREW_Y / 25.4 - round(TOP_SCREW_Y / 25.4, 3)) > 1e-9:
    raise AssertionError("the installed top cross-screw axis is off the .001 in grid")
# MHA-FR-00 step 3 sets every corner's top cross-bore axis to one height above
# the base underside. It is a dimension on the frame assembly's blanked
# TopAxisSetting sketch (a construction line up the +X column's axis), which
# the drawing imports. It prints three places with no band of its own, so the
# title block's .XXX grade governs it.
TOP_AXIS_SETTING_FEATURE = "TopAxisSetting"
TOP_AXIS_HEIGHT_DIMENSION = "TopCrossBoreAxisHeight"
TOP_AXIS_HEIGHT_PLACES = 3
# Top-frame bosses take a flush counterbore, not a spotface: the stock
# fillister head (HEAD_H 4.572) sits under the Ø.35 mouth's lowest barrel
# point, and the floor stands far enough outboard to keep
# drawing-guidelines.md rule 17 (walls and webs)'s .080 to the socket and the
# cap recess (build_fr_top_frame proves both).  Owner ruling 2026-12-07
# (Pedro, Q64 A for MHA-FR-02), superseding D5's .62 from the socket axis:
# the counterbores, #4 clearances and #21 far-wall holes are cut in each boss
# before welding, so each floor stands .66 from its OWN boss's axis (the
# title block's .XX), and the boss's ⌖Ø.06|A|B carries the welding between
# that axis and the socket bored after it.  Nominally the two axes coincide,
# so the model's seat is .66 off the column line.  MHA-FR-01 keeps its own
# spot-face seat (BASE_SCREW_SEAT_Z, Q64 D).
TOP_SCREW_SEAT_Z = 128.778  # 5.070 (.66 off the column line once it snaps to 4.410)
TOP_SCREW_COUNTERBORE_DIAMETER = 8.89  # .35
# The base keeps its spotface seat at the same diameter.
SCREW_SPOTFACE_DIAMETER = 8.89  # .35
# The casting is tapped continuously across the interrupted column socket.
# Tube walls are clearance-drilled separately after matching their positions.
CASTING_FULL_THREAD_DEPTH = 45.974  # 1.81
# 1.93 MIN: the tap drill keeps two bottoming-tap pitches past the deepest
# printed thread (1.81 + .01 .XX band), not just past its nominal.
CASTING_TAP_DRILL_DEPTH = 49.022  # 1.93
# Upper and lower screws share the same stock 1-3/4 in SKU and full thread.
# The top frame's tap drill runs on into its side rail's cope hole
# (fr_top_frame_spec.CROSS_TAP_DRILL_DEPTH).
TUBE_CROSS_HOLE_DIAMETER = 5.0038  # .197, the #8 drill (.199)

CAP_TOP_Y = 1044.8036  # 41.134
CAP_MOUTH_Y = CAP_TOP_Y - CAP_HEIGHT
TUBE_TOP_Y = CAP_TOP_Y - CAP_ROOF
# 1018.77 (40.11 in).  Owner ruling 2026-11-20 (Pedro), #11 option B: "B but
# limit frame tube height max to 41 in ; thats the stock length bought" (the
# 1020 DOM tube, 5 x 41.000 in, cad/config/shop-equipment/stock-bought.toml):
# the cut and fr_tube_frame_spec's SUPPLY blank stay within one 41 in length
# (test_fr_tube_frame_drawing.test_tube_supply_fits_the_41_in_stock_bought).
TUBE_CUT_LENGTH = TUBE_TOP_Y - COLUMN_BOTTOM_Y
TUBE_TOP_CHAMFER = 0.508  # .02
CAP_RECESS_DIAMETER = 27.5082  # 1.083
CAP_RECESS_DEPTH = 16.3068  # .642

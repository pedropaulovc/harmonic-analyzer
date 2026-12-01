"""The disc cluster's set nut gap as a model dimension (MHA-PD-00 VIEW E).

Owner ruling 2026-11-30 (#3902, design F): the cluster's float is set at
assembly by the MHA-PD-29 front nut on the MHA-PD-23 pin's tail, run up to a
feeler gap between the loose MHA-PD-30 thrust washer on the sleeve's nose and
the nut's rear face with the cluster pushed rearward
(``transgear_cluster_fit.FLOAT_RANGE``), then locked by its MHA-PD-VN-73 set
screw.  The window is an assembly setting, so it is an associative model
dimension, never a note.

``build_pd_paper_drive_assembly`` authors it as one hidden construction
sketch on the assembly's Right plane (sketch u, v = machine -Z, Y): a line
from the nut's rear face rearward along the pin, its length the floor
(``END_FLOAT_MIN``, from the global ``GLOBAL``) toleranced +x/-0 up to the
window's top.  Both limits are the fit source's own, on the three-place inch
grid, so the print rounds neither (rule 3; Codjiflo, #2148) and reads as a
plain inch band, .008 +.006/0 (rule 4; delegated ruling 2026-11-07 (Main),
no precedent; owner review #2144; pending owner confirmation).
MHA-PD-00's VIEW E prints it and the nut-setting step cites it; the step
prints no value of its own.  No solid or pose changes.
"""

from __future__ import annotations

from pd_rack_pinion_spec import MM_PER_IN

import _paper_drive_placement as placement
import pd_transgear_front_nut_spec as nut
import pd_transgear_pin_spec as pin
import transgear_cluster_fit as cluster

FEATURE = "ClusterFloatSetting"
DIMENSION = "NutFloatGap"
GLOBAL = "ClusterNutGap"
DRAWING_DIMENSIONS = {FEATURE: {DIMENSION}}
PLACES = 3
DRAWING_PRECISION = {FEATURE: {DIMENSION: PLACES}}
VIEW_NAME = "VIEW E"

# The printed window is the fit source's: the floor and its top, each exact
# at PLACES.
NOMINAL_MM = cluster.FLOAT_RANGE[0]
TOLERANCE_MM = (0.0, round(cluster.FLOAT_RANGE[1] - NOMINAL_MM, 6))
for _limit in (NOMINAL_MM, NOMINAL_MM + TOLERANCE_MM[1]):
    _grid = _limit / MM_PER_IN * 10**PLACES
    if abs(_grid - round(_grid)) > 1e-6:
        raise AssertionError(
            f"the VIEW E window limit {_limit} mm is off the .001 grid"
        )

# The line on the pin's axis plane, at mid-height of the nut's rear face:
# from the nut's rear face rearward (machine +Z, sketch -u), toward the
# washer.
AXIS_XY = placement.STUD_XY
LINE_Y = AXIS_XY[1] + (pin.DIA / 2.0 + nut.OD / 2.0) / 2.0
START_UV = (-cluster.NUT_REAR_Z, LINE_Y)
END_UV = (START_UV[0] - NOMINAL_MM, LINE_Y)
# The dimension's text point (machine mm): forward of the nut's rear face and
# above the nut, on the dimension line extended past the front extension
# line, clear of the gap's extension lines and the washer's outline.
TEXT_POINT = (
    AXIS_XY[0],
    AXIS_XY[1] + nut.OD / 2.0 + 1.0,
    cluster.NUT_REAR_Z - 3.0,
)

if abs(AXIS_XY[0]) > 1e-9:
    raise AssertionError("the cluster setting's Right-plane sketch needs S on x = 0")
if not NOMINAL_MM + TOLERANCE_MM[1] >= cluster.FLOAT_RANGE[1]:
    raise AssertionError("the printed nut-gap window refuses a set cluster")

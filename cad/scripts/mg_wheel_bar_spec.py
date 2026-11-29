r"""Dimensional contract shared by ``build_mg_wheel_bar.py`` and
``draw_mg_wheel_bar.py``.

Pure data with no SolidWorks/COM imports. Bar nominals live in
``mg_wheel_bar_geom`` (drawing-free so assemblies can import depth and clamp
stations) and are re-exported here for drawing consumers and the offline test
checking part marks and drawing keeps against ``DRAWING_DIMENSIONS``.
"""

from __future__ import annotations

import math

from _column_clamp_interface import BAR_DEPTH
from _fit_deviations import deviations
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import (
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_band_mm,
    printed_deviations,
)
from mg_wheel_bar_geom import (  # noqa: F401 (re-export)
    AXLE_BORE_BAND,
    AXLE_BORE_DIA,
    AXLE_BORE_PLACES,
    AXLE_BORE_X,
    BAR_DEPTH_BAND,
    BAR_DEPTH_PLACES,
    BAR_LENGTH,
    BAR_SIDE,
    BAR_TOP_ABOVE_ROW,
    CLAMP_HOLE_DIA,
    CLAMP_HOLE_SPEC,
    CLAMP_HOLE_X,
    CLAMP_STATIONS,
    DRILLED_HOLE_PLUS,
    HANGER_STATION,
    LEFT_END_X,
    PEN_HANGER_HOLE_DIA,
    PEN_HANGER_HOLE_SPEC,
    PEN_HANGER_MIN_END_WALL,
    PEN_HANGER_STATION_PLACES,
    PEN_HANGER_STATION_TOL,
    SCREW_HOLE_X,
    UNIT,
)

# Bar is modelled centred on the origin along X, so the left end sits at -L/2;
# every hole station reads from that end.
AXLE_BORE_STATION = AXLE_BORE_X - LEFT_END_X  # 61.0

# Height grown downward from the photographed 10 (owner ruling 2026-10-24).
# It prints .XX: at the title block's .X (+/-.1) the walls under the bores
# would fail the floor.
BAR_SIDE_PLACES = 2
# Bore row locates from the top face (flush with pen-hanger strap top; top
# assembly registers the bar here). All four holes share one centreline and
# print once at .197 (.XXX needed by MHA-SH-02 tap stack; machinist review
# fanout/mg r5: printing .20 and .197 on one line read as a .003 offset).
BORE_ROW_FROM_TOP = BAR_TOP_ABOVE_ROW  # 5.0
BORE_ROW_PLACES = 3
# The clamp holes' position band, a fixed-fastener stack as on the support bar
# (build_pd_support_bar.CLAMP_POSITION_BAND): each #8-32 clamp screw stands in
# its MHA-SH-02 back-arc tap (+/-0.1 station and height, sh_column_clamp_fit)
# and passes this bar's #8 clearance hole, whose least size clears the screw
# major by 0.812. A +/-band on a hole's row height and station is a diametral
# zone of 2*sqrt(2)*band; with the taps' 0.283 it must stay inside the 0.812.
# The clamp row and both clamp stations print .XXX with no band of their own:
# the title block's +/-.005 (0.359 + 0.283 = 0.642), tightened from a
# converted-mm +/-.007 (Owner ruling 2026-11-08 (Pedro), #2144 item 11.2).
# test_mg_wheel_bar_drawing derives the stack from the
# clamp's own modules, so the clamp's geometry stays out of this part's
# recipe. Charging drill wander on that screw line (the back-arc tap's and
# this bar's through hole's, 0.3 deg) leaves the screw short of its float by
# 0.053 at the worst corner: owner ruling 2026-11-20 (Pedro), #1988, "Follow
# recommendations unless noted otherwise"; the recommendation accepted:
# "Accept the ~0.046 shortfall as ruled, consistent with RV-02 (0.053) on the
# clamp front screw line" (the same ruling as the support bar's
# build_pd_support_bar.CLAMP_SCREW_LINE_SHORTFALL_RULED; the test holds it).
CLAMP_POSITION_PLACES = 3
CLAMP_POSITION_BAND = printed_band_mm(CLAMP_POSITION_PLACES, unit=UNIT)

# drawing-guidelines.md rule 17 at full worst case:
# - locating bands (row from top face, stations from left end, least bar height),
# - largest bore (DRILLED HOLES +.004),
# - 0.3 deg drill run-off (sh_column_clamp_fit.EAR_DRILL_WANDER_DEG) over
#   maximum printed bar depth (title-block ANGULAR +/-1 deg does not apply to
#   plain drilled squareness, owner ruling 2026-10-27 #2000),
# - title-block edge break on both exposed wall edges (hole rim and bar edge).
# Row and stations keep mm nominals read by other parts, evaluated at their
# rounded printed inch limits. No taps on this bar.
DRILL_RUNOFF_DEG = 0.3
# The title block's BREAK SHARP EDGES row, its larger of radius and chamfer.
EDGE_BREAK = max(edge_break_radius_mm(unit=UNIT), edge_break_chamfer_mm(unit=UNIT))
BAR_DEPTH_MAX = (
    BAR_DEPTH
    + printed_deviations(
        BAR_DEPTH, BAR_DEPTH_PLACES, deviations(BAR_DEPTH_BAND), unit=UNIT
    )[1]
)
DRILL_RUNOFF = BAR_DEPTH_MAX * math.tan(math.radians(DRILL_RUNOFF_DEG))
_WALL_LOSSES = DRILL_RUNOFF + 2.0 * EDGE_BREAK
BAR_SIDE_MIN = BAR_SIDE + printed_deviations(BAR_SIDE, BAR_SIDE_PLACES, unit=UNIT)[0]
_ROW = printed_deviations(BORE_ROW_FROM_TOP, BORE_ROW_PLACES, unit=UNIT)
_CLAMP_ROW = printed_deviations(
    BORE_ROW_FROM_TOP,
    CLAMP_POSITION_PLACES,
    (-CLAMP_POSITION_BAND, CLAMP_POSITION_BAND),
    unit=UNIT,
)
BORE_BANDS = {
    "axle bore": ((AXLE_BORE_DIA + AXLE_BORE_BAND[0]) / 2.0, _ROW),
    "hanger hole": ((PEN_HANGER_HOLE_DIA + DRILLED_HOLE_PLUS) / 2.0, _ROW),
    "clamp holes": ((CLAMP_HOLE_DIA + DRILLED_HOLE_PLUS) / 2.0, _CLAMP_ROW),
}  # bore -> (largest radius, the row's printed (lower, upper) deviations)
BORE_ROW_WALLS = {
    **{
        f"{bore} top": BORE_ROW_FROM_TOP + low - radius - _WALL_LOSSES
        for bore, (radius, (low, _high)) in BORE_BANDS.items()
    },
    **{
        f"{bore} bottom": BAR_SIDE_MIN
        - (BORE_ROW_FROM_TOP + high)
        - radius
        - _WALL_LOSSES
        for bore, (radius, (_low, high)) in BORE_BANDS.items()
    },
    "hanger hole end": HANGER_STATION
    - PEN_HANGER_STATION_TOL
    - BORE_BANDS["hanger hole"][0]
    - _WALL_LOSSES,
}  # top .0743 / .0780 / .0700, bottom .1003 / .1040 / .0960, hanger hole end .0760 in
for _wall, _value in BORE_ROW_WALLS.items():
    if _value < WALL_FLOOR_MM:
        raise AssertionError(
            f"wheel-bar {_wall} wall {_value / 25.4:.4f} in < .060 floor"
        )
# The top walls and the hanger end wall fall under the .080 target: owner
# ruling 2026-10-26 (#1532) accepts each as a minor
# (cad/config/parts/mg-wheel-bar.yaml machinist_exceptions, one per wall). They
# are bound by the interfaces (the strap's top flush with the bar top, the
# row at the axle, wheel and taps' height, the strap's screw line off the
# free end); the sheet states each hole's least wall, floored to .001 in, on
# its callout.
MINOR_WALLS = {
    wall: value for wall, value in BORE_ROW_WALLS.items() if value < WALL_TARGET_MM
}
WALL_CALLOUT_MIN_IN = {
    bore: math.floor(
        min(value for wall, value in MINOR_WALLS.items() if wall.startswith(bore))
        / 25.4
        * 1000
        + 1e-9
    )
    / 1000
    for bore in BORE_BANDS
}  # axle bore .074, hanger hole .076, clamp holes .070

# Marked-dimension contract: feature -> parametric dimension names shown on the
# print. BarDepth prints at title-block .XXX for the axle-end stack
# (mg_wheel_axle_spec). The 3/16 drilled axle bore is a sketch-cut whose
# diameter (DRILLED HOLES row) and left-end station are model dims. The three
# screw bores are Hole Wizard clearance holes (native callouts); their left-end
# stations and top-face row drop ride the hidden BoreRowReference sketch
# (BoreRowFromTop stays off the print since ClampRowFromTop .197 dimensions the
# shared line).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BarProfile": {"Length", "Side"},
    "Bar": {"BarDepth"},
    "AxleBoreProfile": {"AxleBoreDia", "AxleBoreStation"},
    "BoreRowReference": {
        "ClampRowFromTop",
        "HangerStation",
        "ClampStation1",
        "ClampStation2",
    },
}
# The length prints .X (no stack reads it); the height and the bore and hanger
# stations .XX; the depth, the row and the clamp stations .XXX for their
# stacks; the drilled bore .XXXX, the 3/16 drill's .1875.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BarProfile": {"Length": 1, "Side": BAR_SIDE_PLACES},
    "Bar": {"BarDepth": BAR_DEPTH_PLACES},
    "AxleBoreProfile": {"AxleBoreDia": AXLE_BORE_PLACES, "AxleBoreStation": 2},
    "BoreRowReference": {
        "ClampRowFromTop": CLAMP_POSITION_PLACES,
        "HangerStation": PEN_HANGER_STATION_PLACES,
        "ClampStation1": CLAMP_POSITION_PLACES,
        "ClampStation2": CLAMP_POSITION_PLACES,
    },
}

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:2"

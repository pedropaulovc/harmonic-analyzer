r"""Wheel-bar dimensional contract -- the single source of truth shared by the
part build (``build_mg_wheel_bar.py``) and its manufacturing drawing
(``draw_mg_wheel_bar.py``).

PURE DATA, no SolidWorks/COM imports.  The bar nominals live in the drawing-FREE
``mg_wheel_bar_geom`` module (the assembly imports the depth + clamp stations); they
are re-exported here for the drawing-side consumers and the offline lockstep
test, which asserts the part marks and the drawing keeps EXACTLY
``DRAWING_DIMENSIONS``.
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
    HANGER_PIN_DRILL,
    HANGER_PIN_DROPS,
    HANGER_PIN_HOLE_DEPTH,
    HANGER_PIN_HOLE_DEPTH_PLACES,
    HANGER_PIN_HOLE_DIA,
    HANGER_PIN_HOLE_PLACES,
    HANGER_PIN_SPEC,
    HANGER_PIN_STATION,
    HANGER_PIN_STATION_PLACES,
    HANGER_PIN_X,
    HANGER_PIN_YS,
    HANGER_SCREW_PITCH,
    HANGER_SCREW_STATIONS,
    HANGER_SCREW_STATION_PLACES,
    HANGER_SCREW_X,
    HANGER_STATION1_TOL,
    HANGER_TAP_DRILL_DIA,
    HANGER_TAP_MAJOR_DIA,
    HANGER_TAP_ROOT_REF_DIA,
    HANGER_TAP_SPEC,
    LEFT_END_X,
    PEN_HANGER_MIN_END_WALL,
    UNIT,
)

IN = 25.4

# Bar is modelled centred on the origin along X, so the left end sits at -L/2;
# every hole station reads from that end.
AXLE_BORE_STATION = AXLE_BORE_X - LEFT_END_X  # 60.9976

# The axle bore prints its own limits, Ø.1875-.1910 (owner ruling 2026-12-01
# (Pedro), traveler campaign Q8 option d), tighter than the 3/16 drill's
# DRILLED HOLES row (mg_wheel_bar_geom.AXLE_BORE_BAND, .1915). What fails
# looser: the bond on MHA-MG-07 opens past its ruled .0042 MAX diametral
# clearance over the drill rod's least shank (.1873, the supplier's -.0002;
# MHA-MG-07 stays out of this recipe, so mg_wheel_group asserts the literal).
# The upper limit is that sum floored to the .001 pin-gauge step, so one minus
# pin of the set is its exact NO-GO (drawing-guidelines.md rule 4: one pin of
# the .001-step set used as a single limit is no special gauge). The model
# stays at the 3/16 nominal, the LIMIT's minimum. Necessity: N-01 in
# cad/config/necessity/mg-wheel-bar.yaml.
AXLE_BOND_GAP_MAX_IN = 0.0042
AXLE_SHANK_MIN_IN = 0.1873
PIN_GAUGE_STEP_IN = 0.001
_AXLE_BORE_MAX_IN = (
    math.floor((AXLE_SHANK_MIN_IN + AXLE_BOND_GAP_MAX_IN) / PIN_GAUGE_STEP_IN + 1e-9)
    * PIN_GAUGE_STEP_IN
)  # .191
AXLE_BORE_LIMITS = (AXLE_BORE_DIA, round(_AXLE_BORE_MAX_IN * IN, 6))  # (min, max) mm
if not AXLE_BORE_DIA < AXLE_BORE_LIMITS[1] < AXLE_BORE_DIA + AXLE_BORE_BAND[0]:
    raise AssertionError("wheel-bar axle bore limit does not tighten the drilled row")

# Height grown downward from the photographed 10 (owner ruling 2026-10-24).
# It prints .XX: at the title block's .X (+/-.1) the walls under the bores
# would fail the floor.
BAR_SIDE_PLACES = 2
# The bore row reads from the TOP face, the face the pen-hanger strap's top is
# flush with and the top assembly sets the bar by. The two hanger taps, axle
# bore and two clamp holes share the one drawn centreline, so the row prints
# once, at the clamp pair's .197 (the title block's .XXX).
BORE_ROW_FROM_TOP = BAR_TOP_ABOVE_ROW  # 5.0
BORE_ROW_PLACES = 3
# The clamp holes' position band, a fixed-fastener stack as on the support bar
# (build_pd_support_bar.CLAMP_POSITION_BAND): each #8-32 clamp screw stands in
# its MHA-SH-02 back-arc tap (+/-0.1 station and height, sh_column_clamp_fit)
# and passes this bar's #8 clearance hole, whose least size clears the screw
# major by 0.812.
CLAMP_POSITION_PLACES = 3
CLAMP_POSITION_BAND = printed_band_mm(CLAMP_POSITION_PLACES, unit=UNIT)

# drawing-guidelines.md rule 17 (walls and webs), at the FULL worst case:
# - locating bands: bore row at .197 +/-.005, hanger tap station1 .185 +/-.005,
#   direct pitch .400 +/-.005, bar height .43 +/-.01;
# - drilled bores at DRILLED HOLES +.004; #4-40 taps at ASME B1.1 2B root ref
#   Ø.1191 in (conservative over basic major .1120);
# - 0.3 deg drill run-off over the deepest bar (through holes) or deepest blind
#   pin depth (.25 + .01);
# - the title block's edge break (R.010) on both exposed edges of each wall.
DRILL_RUNOFF_DEG = 0.3
EDGE_BREAK = max(edge_break_radius_mm(unit=UNIT), edge_break_chamfer_mm(unit=UNIT))
BAR_DEPTH_MIN, BAR_DEPTH_MAX = (
    BAR_DEPTH
    + printed_deviations(
        BAR_DEPTH, BAR_DEPTH_PLACES, deviations(BAR_DEPTH_BAND), unit=UNIT
    )[i]
    for i in (0, 1)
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

# Blind 1/16 alignment pin holes (match-drilled at assembly through MHA-PN-02;
# judged at the .XXX +/-.005 station/drop bands printed on MHA-PN-02 and .25
# +/-.01 blind depth).
_PIN_DEPTH_MAX = (
    HANGER_PIN_HOLE_DEPTH
    + printed_deviations(
        HANGER_PIN_HOLE_DEPTH, HANGER_PIN_HOLE_DEPTH_PLACES, unit=UNIT
    )[1]
)
PIN_DRILL_RUNOFF = _PIN_DEPTH_MAX * math.tan(math.radians(DRILL_RUNOFF_DEG))
_PIN_LOSSES = PIN_DRILL_RUNOFF + 2.0 * EDGE_BREAK
_PIN_RADIUS_MAX = (HANGER_PIN_HOLE_DIA + DRILLED_HOLE_PLUS) / 2.0
_PIN_DROP1_DEVS = printed_deviations(
    HANGER_PIN_DROPS[0], HANGER_PIN_STATION_PLACES, unit=UNIT
)
_PIN_DROP2_DEVS = printed_deviations(
    HANGER_PIN_DROPS[1], HANGER_PIN_STATION_PLACES, unit=UNIT
)
_PIN_STATION_DEVS = printed_deviations(
    HANGER_PIN_STATION, HANGER_PIN_STATION_PLACES, unit=UNIT
)
_TAP1_STATION_DEVS = printed_deviations(
    HANGER_SCREW_STATIONS[0], HANGER_SCREW_STATION_PLACES, unit=UNIT
)
_TAP2_STATION_DEVS = printed_deviations(
    HANGER_SCREW_STATIONS[1], HANGER_SCREW_STATION_PLACES, unit=UNIT
)
_PIN_118_POINT = (HANGER_PIN_HOLE_DIA / 2.0) / math.tan(math.radians(59.0))

# Closest center-to-center distance between either #4-40 baseline tap
# (.185 +/-.005, .585 +/-.005) and either vertically stacked pin
# (.385 +/-.005, .125/.295 +/-.005).
_TAP1_PIN_DX_MIN = (
    (HANGER_PIN_STATION + _PIN_STATION_DEVS[0])
    - (HANGER_SCREW_STATIONS[0] + _TAP1_STATION_DEVS[1])
)
_TAP2_PIN_DX_MIN = (
    (HANGER_SCREW_STATIONS[1] + _TAP2_STATION_DEVS[0])
    - (HANGER_PIN_STATION + _PIN_STATION_DEVS[1])
)
_TAP_PIN_DX_MIN = min(_TAP1_PIN_DX_MIN, _TAP2_PIN_DX_MIN)
_TAP_PIN_DY_MIN = (
    (BORE_ROW_FROM_TOP + _ROW[0]) - (HANGER_PIN_DROPS[0] + _PIN_DROP1_DEVS[1])
)
_TAP_PIN_C2C_MIN = math.hypot(_TAP_PIN_DX_MIN, _TAP_PIN_DY_MIN)

BORE_BANDS = {
    "axle bore": (AXLE_BORE_LIMITS[1] / 2.0, _ROW),
    "hanger taps": (HANGER_TAP_ROOT_REF_DIA / 2.0, _ROW),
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
    "hanger taps end": HANGER_SCREW_STATIONS[0]
    - HANGER_STATION1_TOL
    - BORE_BANDS["hanger taps"][0]
    - _WALL_LOSSES,
    "hanger pins top": (HANGER_PIN_DROPS[0] + _PIN_DROP1_DEVS[0])
    - _PIN_RADIUS_MAX
    - _PIN_LOSSES,
    "hanger pins bottom": BAR_SIDE_MIN
    - (HANGER_PIN_DROPS[1] + _PIN_DROP2_DEVS[1])
    - _PIN_RADIUS_MAX
    - _PIN_LOSSES,
    "hanger pins web": (
        (HANGER_PIN_DROPS[1] + _PIN_DROP2_DEVS[0])
        - (HANGER_PIN_DROPS[0] + _PIN_DROP1_DEVS[1])
    )
    - 2.0 * _PIN_RADIUS_MAX
    - 2.0 * PIN_DRILL_RUNOFF
    - 2.0 * EDGE_BREAK,
    "hanger tap to pin web": _TAP_PIN_C2C_MIN
    - BORE_BANDS["hanger taps"][0]
    - _PIN_RADIUS_MAX
    - DRILL_RUNOFF
    - PIN_DRILL_RUNOFF
    - 2.0 * EDGE_BREAK,
    "hanger pins back": BAR_DEPTH_MIN - _PIN_DEPTH_MAX - _PIN_118_POINT,
}
for _wall, _value in BORE_ROW_WALLS.items():
    if _value < WALL_FLOOR_MM:
        raise AssertionError(
            f"wheel-bar {_wall} wall {_value / 25.4:.4f} in < .060 floor"
        )

# Walls below the .080 target:
# - axle bore top (.074) and clamp holes top (.070): owner ruling 2026-10-26 (#1532)
# - hanger pins top (.065), bottom (.065), and web (.070): owner ruling
#   2026-11-29 (operation video 4/4 at 9:30 vertical 2-pin stack between two
#   #4-40 screws in the fixed .43 bar).
# Hanger tap top (.110), bottom (.136), end (.098), tap-to-pin web (.083), and
# pin back wall (.090) all meet the .080 target.
MINOR_WALLS = {
    wall: value for wall, value in BORE_ROW_WALLS.items() if value < WALL_TARGET_MM
}
_WALL_CALLOUT_GROUPS = ("axle bore", "clamp holes", "hanger tap", "hanger pins")
WALL_CALLOUT_MIN_IN = {
    group: math.floor(
        min(value for wall, value in MINOR_WALLS.items() if wall.startswith(group))
        / 25.4
        * 1000
        + 1e-9
    )
    / 1000
    for group in _WALL_CALLOUT_GROUPS
    if any(wall.startswith(group) for wall in MINOR_WALLS)
}  # axle bore .074, clamp holes .070, hanger pins .065

# --- Marked-dimension contract: feature -> parametric dimension NAMES the print
# shows. Both the two #4-40 hanger taps and the two 1/16 x .25 blind alignment
# pin holes are native Hole Wizard features (sizes and blind depth live on
# their native hole callouts); their baseline stations and REF pin drops ride
# BoreRowReference (Detail A). ---
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BarProfile": {"Length", "Side"},
    "Bar": {"BarDepth"},
    "AxleBoreProfile": {"AxleBoreDia", "AxleBoreStation"},
    "BoreRowReference": {
        "ClampRowFromTop",
        "HangerStation1",
        "HangerStation2",
        "HangerPinStation",
        "HangerPinTopDrop1",
        "HangerPinTopDrop2",
        "ClampStation1",
        "ClampStation2",
    },
}
# Pin locations print REF because the pin holes are match-drilled through
# MHA-PN-02 at assembly (MHA-PN-00 step 7).
PIN_REFERENCE_DIMENSIONS: tuple[str, ...] = (
    "HangerPinStation",
    "HangerPinTopDrop1",
    "HangerPinTopDrop2",
)
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BarProfile": {"Length": 1, "Side": BAR_SIDE_PLACES},
    "Bar": {"BarDepth": BAR_DEPTH_PLACES},
    "AxleBoreProfile": {"AxleBoreDia": AXLE_BORE_PLACES, "AxleBoreStation": 2},
    "BoreRowReference": {
        "ClampRowFromTop": CLAMP_POSITION_PLACES,
        "HangerStation1": HANGER_SCREW_STATION_PLACES,
        "HangerStation2": HANGER_SCREW_STATION_PLACES,
        "HangerPinStation": HANGER_PIN_STATION_PLACES,
        "HangerPinTopDrop1": HANGER_PIN_STATION_PLACES,
        "HangerPinTopDrop2": HANGER_PIN_STATION_PLACES,
        "ClampStation1": CLAMP_POSITION_PLACES,
        "ClampStation2": CLAMP_POSITION_PLACES,
    },
}

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:2"

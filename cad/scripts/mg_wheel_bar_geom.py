r"""Wheel-bar geometry and hanger registration shared by the part builds, their
drawing contracts and the magnifier/pen assemblies. The bar's fixed support
stations and the pen-guide body's photographic placement do not depend on the
hanger fastener station.

PURE PYTHON, no SolidWorks/COM and no drawing imports (the
``column_clamp_front_geom`` precedent): the assembly depends on whatever module
it imports geometry from, so the drawing contract must NOT live here.
"""

from __future__ import annotations

import _config
from _column_clamp_interface import BAR_FRONT_DEPTH
from _cone_axis_constants import FRAME_FRONT_COLUMN_Z
from frame_column_stations import COLUMN_X
from _hole_spec import HoleSpec, THREAD_MAJOR_MM, blind_cut_dia_mm
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import drilled_oversize_mm, printed_band_mm, printed_deviations

IN = 25.4

# #290: the bar's sheet prints decimal inch. The stations and the section's
# top other subsystems read keep their millimetre nominals and print rounded
# (mg_wheel_bar_spec judges every wall at those printed limits).
UNIT = drawing_unit("parts/mg-wheel-bar", _config.parts("mg-wheel-bar"))

# --- bar section + length (DIMENSIONS.md ch21; M6.8 ch30 8-view pass) ----------
# The top face stands BAR_TOP_ABOVE_ROW over the bore row: the pen-hanger
# strap's top is flush with it and the top assembly sets the bar by it. Below
# the row the bar runs to BAR_SIDE: the photographed 10 grew downward (owner
# ruling 2026-10-24) so the walls under the bores hold the floor
# (mg_wheel_bar_spec.BORE_ROW_WALLS); at .43 they meet the .080 target.
BAR_TOP_ABOVE_ROW = 5.0
BAR_SIDE = 10.922  # .43 tall (Y)
# BAR_DEPTH (deep, Z) is the support-bar stock's (_column_clamp_interface);
# the back face seats on the clamp arc.
# The front face in the machine frame: the column-axis plane less the clamp
# interface's BAR_FRONT_DEPTH (-138.9), the plane the platen's back face
# shares (build_mg_magnifier_assembly asserts it against the clamp chain). The
# wheel axle's step station and the axial stack on it read from here
# (mg_wheel_group).
BAR_FRONT_Z = FRAME_FRONT_COLUMN_Z - BAR_FRONT_DEPTH
BAR_LENGTH = 234.0  # clamped end 29 past the west column + free end (photo, med)

# --- hole stations (local X; the bores run along Z, the front-back axis) --------
# Owner ruling 2026-11-29 (operation video 4/4 at 9:30): the pen hanger mounts
# to the bar's free end with two front-driven #4-40 fillister screws
# (MHA-SH-VN-52) on the bore row and two vertically stacked 1/16 alignment pins
# (MHA-PN-08) centred between them, match-drilled through MHA-PN-02 at assembly.
LEFT_END_X = -BAR_LENGTH / 2.0  # -117.0
HANGER_SCREW_STATIONS = (0.185 * IN, 0.585 * IN)  # (4.699, 14.859) from left end
HANGER_SCREW_PITCH = HANGER_SCREW_STATIONS[1] - HANGER_SCREW_STATIONS[0]  # .400 in
HANGER_SCREW_X = tuple(LEFT_END_X + s for s in HANGER_SCREW_STATIONS)
HANGER_PIN_STATION = 0.385 * IN  # 9.779 from left end (midpoint between taps)
HANGER_PIN_X = LEFT_END_X + HANGER_PIN_STATION  # -107.221
# Vertically stacked 1/16 blind pin holes, symmetric about the .420 worst-case
# bar height so top wall, bottom wall and inter-pin web all stay >= .065 in.
HANGER_PIN_DROPS = (0.125 * IN, 0.295 * IN)  # (3.175, 7.493) below top face
HANGER_PIN_YS = tuple(BAR_TOP_ABOVE_ROW - d for d in HANGER_PIN_DROPS)

COLUMN_LOCAL_X = 88.0  # the west column's line on the bar
# Clamp-screw holes flanking the column line at COLUMN_LOCAL_X, on the column
# clamps' .689 ear stations (_clamp_arc.EAR_HOLE_Z, 17.5006).
CLAMP_HOLE_X = (70.4994, 105.5006)
CLAMP_STATIONS = tuple(x - LEFT_END_X for x in CLAMP_HOLE_X)  # (187.4994, 222.5006)

# Registration: the bar's column line sits on the west column, shared by the
# bar placement and the pen-hanger mounting holes (build_pn_pen_hanger places
# its screw clearance holes and alignment pin holes on these machine Xs).
WHEEL_BAR_X0 = COLUMN_X - COLUMN_LOCAL_X  # 109.0024
WHEEL_BAR_Y = 575.7  # ch30 p002 re-anchor (was 565.0)
HANGER_SCREW_MACHINE_X = tuple(WHEEL_BAR_X0 + x for x in HANGER_SCREW_X)
HANGER_PIN_MACHINE_X = WHEEL_BAR_X0 + HANGER_PIN_X

# Wheel-axle bore: drilled 3/16 through at the wheel station (owner ruling
# 2026-11-24, fit audit question 18; the owned drill index's 3/16,
# shop-equipment tools.drill-3-16). AXLE_BORE_BAND is that drill's DRILLED
# HOLES row (+.004/0); the sheet prints the bond's tighter LIMIT
# (mg_wheel_bar_spec.AXLE_BORE_LIMITS, owner ruling 2026-12-01, traveler
# campaign Q8). The 3/16 mg-wheel-axle is bonded in it with LOCTITE 638
# (mg_wheel_group.BAR_BOND_GAP), its back end near the back face
# (mg_wheel_axle_spec).
WHEEL_X = 53.0  # magnifying-wheel centre, machine x
AXLE_BORE_X = WHEEL_X - WHEEL_BAR_X0  # -56
AXLE_BORE_DRILL = "3/16"
AXLE_BORE_DIA = 4.7625  # .1875
AXLE_BORE_BAND = (drilled_oversize_mm(unit=UNIT), 0.0)  # (upper, lower): +.004/0
AXLE_BORE_PLACES = 4
# Printed depth: .374 (the 9.5 mm stock) at the title block's .XXX, no band
# of its own, loosened from a converted-mm +/-.004.
# Owner ruling 2026-11-08 (Pedro), #2144 item 11.2. Its three places carry a function: with the axle's
# model step station and shank it places the axle's back end in the bore
# (mg_wheel_axle_spec.BACK_END_SUNK_MIN / BACK_END_SUNK_MAX), and the sheet
# names that stack on it.
BAR_DEPTH_PLACES = 3
_BAR_DEPTH_ROW = printed_band_mm(BAR_DEPTH_PLACES, unit=UNIT)
BAR_DEPTH_BAND = (_BAR_DEPTH_ROW, -_BAR_DEPTH_ROW)

# All screw bores and the axle bore share one row, BAR_TOP_ABOVE_ROW under the
# top face; this is the row's height over the bottom face.
BORE_ROW_HEIGHT = BAR_SIDE - BAR_TOP_ABOVE_ROW  # 5.922

# Native Hole Wizard contracts shared by build, drawing, and assemblies.
HANGER_TAP_SPEC = HoleSpec("tapped", "#4-40")
HANGER_TAP_DRILL_DIA = blind_cut_dia_mm(HANGER_TAP_SPEC)  # #43 (2.261 mm)
HANGER_TAP_MAJOR_DIA = THREAD_MAJOR_MM[HANGER_TAP_SPEC.size]  # 2.845 mm (.112 in)
# ASME B1.1 #4-40 UNC-2B conservative max internal major/root reference (.1191 in),
# used in wall calculations so thread crests never encroach on the bar edges.
HANGER_TAP_ROOT_REF_DIA = 0.1191 * IN  # 3.02514 mm
HANGER_PIN_DRILL = "1/16"
HANGER_PIN_HOLE_DEPTH = 0.25 * IN  # 6.350 mm (.25 in blind from front face)
HANGER_PIN_SPEC = HoleSpec(
    "drilled_fractional", HANGER_PIN_DRILL, end="blind", depth_mm=HANGER_PIN_HOLE_DEPTH
)
HANGER_PIN_HOLE_DIA = blind_cut_dia_mm(HANGER_PIN_SPEC)  # 1.5875 mm (.0625 in)
HANGER_PIN_HOLE_PLACES = 4
HANGER_PIN_HOLE_DEPTH_PLACES = 2

CLAMP_HOLE_SPEC = HoleSpec("clearance", "#8")
CLAMP_HOLE_DIA = blind_cut_dia_mm(CLAMP_HOLE_SPEC)
DRILLED_HOLE_PLUS = drilled_oversize_mm(unit=UNIT)

# Finished material remaining between the left hanger tap and the free end.
# The first station and direct pitch print .XXX (+/-.005) so the two #4-40
# screws clear the mating #29 holes in MHA-PN-02 without tight bands.
HANGER_SCREW_STATION_PLACES = 3
HANGER_PIN_STATION_PLACES = 3
PEN_HANGER_MIN_END_WALL = WALL_TARGET_MM
HANGER_STATION1_TOL = -printed_deviations(
    HANGER_SCREW_STATIONS[0], HANGER_SCREW_STATION_PLACES, unit=UNIT
)[0]


def require_hanger_end_wall(
    screw_hole_x: float, thread_outer_dia: float, extra_dia_tolerance: float = 0.0
) -> float:
    """Return nominal ligament; reject a tolerance-minimum wall below .080 in."""
    nominal = BAR_LENGTH / 2.0 - abs(screw_hole_x) - thread_outer_dia / 2.0
    minimum = nominal - HANGER_STATION1_TOL - extra_dia_tolerance / 2.0
    if minimum < PEN_HANGER_MIN_END_WALL:
        raise AssertionError(
            f"hanger tap leaves {minimum:.3f} mm minimum bar end wall; "
            f"requires {PEN_HANGER_MIN_END_WALL:.3f} mm"
        )
    return nominal

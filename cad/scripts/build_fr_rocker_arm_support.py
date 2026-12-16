r"""Reproduction script: rocker-arm support (manual feature-tree replay).

Feature-tree replay of ``fr-rocker-arm-support.SLDPRT`` from 1018 bar with
top-down hold-down clearance holes: trapezoidal wedge wall stood Y-up, window
cavity through the front/back faces, four-hole mounting foot, filleted/chamfered
window rim, and top-face tapped bracket seats.

Standard views match the source SLDPRT: Front (along Z) faces the window;
Right (along X) shows the trapezoid taper; Top (along Y) shows the channels,
central web, and four foot holes.

Feature tree (semantic names matching the source structure): Wall -> CavityCut /
WindowCut1 / WindowCut2 -> CornerFillet -> PocketCornerFillet ->
PocketFloorFillet -> FootClearanceHoles (5/16 drill thru, HoleWzd) ->
RimChamfer -> BracketSeats (#743, HoleWzd) -> SeatStationReference /
CavityLocationReference / WebLocationReference (blanked drawing references).
Per-stage ``volume_check`` targets combine native source measurements with
analytic web/taper/hole/chamfer deltas (200 mm³ check tolerance).

Geometry (mm; X = extrude width, Y = height with foot at Y=-88.9, Z = thickness):

* Wall: Right-plane trapezoid (foot Z ±31.75 at Y=-88.9 to top Z ±8.382 at
  Y=+88.9), mid-plane extrude 192.024 (7.56, X ±96.012; widened from 177.8 for
  .300-pitch pivot brackets, #1038, ``fr_rocker_arm_support_spec.SUPPORT_HALF_MACHINE_Z``).
* CavityCut: Front-plane 137.16 x 127 rectangle (±68.58 x ±63.5), Through-All-Both,
  leaving 27.432 (1.08) end posts and 25.4 rails.
* WindowCut1 / WindowCut2: shared Front-plane 176.276 x 165.1 rectangle (±88.138 x
  ±82.55), each Through-All starting ``WEB`` (6.35) off-plane in opposite directions so a
  12.70 mm (1/2 in) central web remains for bracket seats (owner Q13c, 2026-10-16).
  Both rectangles are the source's squares lengthened along X only, to the
  original's ch30 p008 proportions (``fr_rocker_arm_support_section_spec``).
* CornerFillet: R12.7 on the four cavity corners.
* PocketCornerFillet: R6.35 on the four corners of each opposed pocket.
* PocketFloorFillet: R0.8 around each pocket floor-to-wall corner (inside title-block
  ``INSIDE CORNERS R.040 MAX``).
* FootClearanceHoles: single Hole Wizard feature, 4x 5/16 in thru drills from
  foot top (Y=-82.55) at ``(X ±60.325, Z ±17.4498)`` (2.375, .687) for top-down
  1/4-20 hex screws into the base.
* RimChamfer: .06 x 45° tangent-propagated on the 12 inner-frame edges, both
  end-face foot edges, slant faces, and one fillet face; end-face top edges
  under MHA-CH-08 feet keep only the title-block break (#1038).
* BracketSeats: Hole Wizard 2x #8-32 bottoming taps on top centreline in the
  end posts (``rocker_bracket_seat_layout``; transferred at assembly).
* Reference sketches: blanked Top/Front/Right construction chords locating
  seats (REF), cavity/pockets, and web/top-flat edges (owner Q13d).

Equation-driven via ten mm globals (``FootHalf``, ``TopHalf``, ``HalfHeight``,
``CavHalfX``, ``CavHalfY``, ``WindowHalfX``, ``WindowHalfY``, ``WallWidth``,
``SeatEastX``, ``SeatWestX``) applied in one deferred batch, verified by a final
volume check (see ``build_fr_top_frame.py``).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_fr_rocker_arm_support.py
"""

from __future__ import annotations

import math
import sys
from typing import NamedTuple

from _appearance import CASTING_GREEN, apply_color, apply_material
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _document_units import apply_package_model_units
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    blank_reference_sketches,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_chains import define_polygon_chain, define_rectilinear_chain
from _holes import blind_hole_volume_mm3, wizard_holes
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import apply_drawing_precision
from _hole_spec import blind_cut_dia_mm
from _part_pmi import author_part_pmi
from fr_rocker_arm_support_drawing_spec import SURFACE_FINISHES
from fr_rocker_arm_support_section_spec import (
    BIG_X,
    BIG_Y,
    CAV_X,
    CAV_Y,
    FOOT_THICKNESS,
    HALF_Y,
    NARROW,
    WIDE,
)
from fr_rocker_arm_support_spec import (
    HOLD_DOWN_LOCAL_HALF_X,
    HOLD_DOWN_LOCAL_HALF_Z,
    HOLE_DIA,
    HOLE_SPEC,
    SUPPORT_HALF_MACHINE_Z,
)
from rocker_bracket_seat_layout import (
    SEAT_LOCAL_X,
    SEAT_SPEC,
    TOP_FLAT_EDGE_FROM_WEB,
    TOP_FLAT_PLACES,
    WEB,
    WEB_PLACES,
)

PART_NAME = "fr-rocker-arm-support"
# Machined from 1018 bar (owner ruling 2026-11-20 (Pedro), #635), painted RAL 6005 green (#2394).
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring

# Trapezoid, cavity and window constants (WIDE, NARROW, HALF_Y, CAV_X/CAV_Y,
# BIG_X/BIG_Y, FOOT_THICKNESS) live in fr_rocker_arm_support_section_spec.
# Right plane: sketch x = model Z, y = model Y.
BOSS_DEPTH = 2.0 * SUPPORT_HALF_MACHINE_Z  # mid-plane extrude along X (192.024, 7.56)
# Lengthening from SOURCE_BOSS_DEPTH thickens only the end posts, adding
# trapezoid area * delta_length to every stage volume.
SOURCE_BOSS_DEPTH = 177.8
WALL_GROWTH_VOLUME = (WIDE + NARROW) * 2.0 * HALF_Y * (BOSS_DEPTH - SOURCE_BOSS_DEPTH)
SOURCE_WALL_VOLUME = 1_271_363
SOURCE_CAVITY_CUT_VOLUME = 622_708
# Shifting NARROW from SOURCE_NARROW (to put top-flat edge .080 off web face,
# TOP_FLAT_EDGE_FROM_WEB) adds analytic TAPER_DELTA terms to wall and cuts.
SOURCE_NARROW = 8.4665
TAPER_DELTA = NARROW - SOURCE_NARROW
TAPER_WALL_VOLUME = TAPER_DELTA * 2.0 * HALF_Y * SOURCE_BOSS_DEPTH

# The cavity (halves CAV_X, CAV_Y) and the window (BIG_X, BIG_Y, its long
# edges FOOT_THICKNESS inside the foot and top faces) are the source's 127 and
# 165.1 squares lengthened along X. WEB, the window cuts' start offset (the
# 2*WEB band left as the web), is rocker_bracket_seat_layout's: the seats'
# thread walls ride on it. The source casting's was SOURCE_WEB.
SOURCE_WEB = 3.175
SOURCE_CAV = 63.5  # the source's 127 square cavity half
SOURCE_BIG = 82.55  # the source's 165.1 square window half

FILLET_R = 12.7
FILLET_EDGES = [  # four inner-frame corner edges (run along Z through the web)
    [x_sign * CAV_X, y_sign * CAV_Y, 0.0]
    for y_sign, x_sign in ((1, 1), (1, -1), (-1, 1), (-1, -1))
]
# A cavity corner arc's middle, (+X, +Y) corner.
CAVITY_ARC_MID = (
    CAV_X - FILLET_R * (1.0 - math.sqrt(0.5)),
    CAV_Y - FILLET_R * (1.0 - math.sqrt(0.5)),
)
POCKET_FILLET_R = 6.35


def _wall_half_z_at(y_mm: float) -> float:
    fraction = (y_mm + HALF_Y) / (2.0 * HALF_Y)
    return WIDE + (NARROW - WIDE) * fraction


POCKET_FILLET_EDGES = [
    [
        x_sign * BIG_X,
        y_sign * BIG_Y,
        face_sign * (WEB + _wall_half_z_at(y_sign * BIG_Y)) / 2.0,
    ]
    for x_sign in (-1, 1)
    for y_sign in (-1, 1)
    for face_sign in (-1, 1)
]

# Volume targets: native source measurements plus exact analytic deltas for
# the lengthening of the cavity and the window from the source squares along
# X (LENGTH_*), WEB_GROWTH (shallower pockets, longer R12.7 cavity fillets,
# shorter R6.35 pocket fillets) and TAPER_DELTA (NARROW shift).
SQUARE_WINDOW_CUT1_VOLUME = 434_257
SQUARE_WINDOW_CUT2_VOLUME = 245_806
SQUARE_CORNER_FILLET_VOLUME = 246_685
SQUARE_POCKET_FILLET_VOLUME = 247_860
SQUARE_RIM_CHAMFER_REMOVAL = 3_153
if (CAV_Y, BIG_Y) != (SOURCE_CAV, SOURCE_BIG):
    raise AssertionError(
        "the source measurements hold for the source's cavity and window heights only"
    )
# The lengthening removes the source section's cavity and pocket areas over
# the added length: the cavity through the whole wall, each pocket from the
# source web face out to the slant (a band centred on mid-height has the
# section's mid-height mean half-width), less what the cavity's added length
# already took. WEB_GROWTH and TAPER_DELTA then act on the whole rectangles.
CAVITY_GROWTH_X = 2.0 * (CAV_X - SOURCE_CAV)  # 10.16
WINDOW_GROWTH_X = 2.0 * (BIG_X - SOURCE_BIG)  # 11.176
_SOURCE_MEAN_HALF = (WIDE + SOURCE_NARROW) / 2.0
LENGTH_CAVITY_VOLUME = -CAVITY_GROWTH_X * 2.0 * CAV_Y * 2.0 * _SOURCE_MEAN_HALF
LENGTH_POCKET_VOLUME = -(
    WINDOW_GROWTH_X * 2.0 * BIG_Y - CAVITY_GROWTH_X * 2.0 * CAV_Y
) * (_SOURCE_MEAN_HALF - SOURCE_WEB)
LENGTH_WINDOW_CUT1_VOLUME = LENGTH_CAVITY_VOLUME + LENGTH_POCKET_VOLUME
LENGTH_WINDOW_CUT2_VOLUME = LENGTH_CAVITY_VOLUME + 2.0 * LENGTH_POCKET_VOLUME
WEB_GROWTH = WEB - SOURCE_WEB  # 3.175
CAVITY_AREA = (2.0 * CAV_X) * (2.0 * CAV_Y)
WINDOW_NET_AREA = (2.0 * BIG_X) * (2.0 * BIG_Y) - CAVITY_AREA
WEB_BAND_VOLUME = WINDOW_NET_AREA * WEB_GROWTH  # left per window cut
CORNER_FILLET_GROWTH = 4.0 * (1.0 - math.pi / 4.0) * FILLET_R**2 * 2.0 * WEB_GROWTH
POCKET_FILLET_LOSS = 8.0 * (1.0 - math.pi / 4.0) * POCKET_FILLET_R**2 * WEB_GROWTH
TAPER_CAVITY_VOLUME = TAPER_WALL_VOLUME - TAPER_DELTA * CAVITY_AREA
TAPER_WINDOW_CUT1_VOLUME = TAPER_CAVITY_VOLUME - TAPER_DELTA * WINDOW_NET_AREA / 2.0
TAPER_WINDOW_CUT2_VOLUME = TAPER_CAVITY_VOLUME - TAPER_DELTA * WINDOW_NET_AREA
TAPER_POCKET_FILLET_GROWTH = (
    -4.0 * (1.0 - math.pi / 4.0) * POCKET_FILLET_R**2 * TAPER_DELTA
)
WALL_VOLUME = SOURCE_WALL_VOLUME + WALL_GROWTH_VOLUME + TAPER_WALL_VOLUME
CAVITY_CUT_VOLUME = (
    SOURCE_CAVITY_CUT_VOLUME
    + WALL_GROWTH_VOLUME
    + TAPER_CAVITY_VOLUME
    + LENGTH_CAVITY_VOLUME
)
WINDOW_CUT1_VOLUME = (
    SQUARE_WINDOW_CUT1_VOLUME
    + WEB_BAND_VOLUME
    + WALL_GROWTH_VOLUME
    + TAPER_WINDOW_CUT1_VOLUME
    + LENGTH_WINDOW_CUT1_VOLUME
)
WINDOW_CUT2_VOLUME = (
    SQUARE_WINDOW_CUT2_VOLUME
    + 2.0 * WEB_BAND_VOLUME
    + WALL_GROWTH_VOLUME
    + TAPER_WINDOW_CUT2_VOLUME
    + LENGTH_WINDOW_CUT2_VOLUME
)
CORNER_FILLET_VOLUME = (
    SQUARE_CORNER_FILLET_VOLUME
    + 2.0 * WEB_BAND_VOLUME
    + CORNER_FILLET_GROWTH
    + WALL_GROWTH_VOLUME
    + TAPER_WINDOW_CUT2_VOLUME
    + LENGTH_WINDOW_CUT2_VOLUME
)
POCKET_FILLET_VOLUME = (
    SQUARE_POCKET_FILLET_VOLUME
    + 2.0 * WEB_BAND_VOLUME
    + CORNER_FILLET_GROWTH
    - POCKET_FILLET_LOSS
    + WALL_GROWTH_VOLUME
    + TAPER_WINDOW_CUT2_VOLUME
    + TAPER_POCKET_FILLET_GROWTH
    + LENGTH_WINDOW_CUT2_VOLUME
)

# PocketFloorFillet: R0.8 modelled inside title-block INSIDE CORNERS R.040 MAX
# (r7 machinist review; no local callout per ENFORCE review 2026-10-23, rule 2).
# Volume via straight runs + Pappus quarter-turns around R6.35 pocket corners.
POCKET_FLOOR_R = 0.8
# One point per pocket on its top-rail floor edge (Z = +WEB first);
# tangent propagation takes the rest of each loop.
POCKET_FLOOR_FILLET_EDGES = [[0.0, BIG_Y, WEB], [0.0, BIG_Y, -WEB]]
_FLOOR_SPANDREL = (1.0 - math.pi / 4.0) * POCKET_FLOOR_R**2
_FLOOR_CENTROID = POCKET_FLOOR_R * (10.0 - 3.0 * math.pi) / (3.0 * (4.0 - math.pi))
POCKET_FLOOR_FILLET_GROWTH = (
    2.0
    * _FLOOR_SPANDREL
    * (
        2.0 * (2.0 * BIG_X - 2.0 * POCKET_FILLET_R)
        + 2.0 * (2.0 * BIG_Y - 2.0 * POCKET_FILLET_R)
        + 2.0 * math.pi * (POCKET_FILLET_R - _FLOOR_CENTROID)
    )
)
POCKET_FLOOR_FILLET_VOLUME = POCKET_FILLET_VOLUME + POCKET_FLOOR_FILLET_GROWTH

HOLES = [
    (sx * HOLD_DOWN_LOCAL_HALF_X, sz * HOLD_DOWN_LOCAL_HALF_Z)
    for sz in (1, -1)
    for sx in (1, -1)
]

# Manufacturing print dimensions (must match draw_fr_rocker_arm_support.py keep maps).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    # Each top-flat edge prints off its nearer web face (WebLocationReference,
    # owner Q13d), so the profile's TaperRun and TopSpan stay off the print.
    "WallProfile": {"FootSpan", "WallHeight"},
    "Wall": {"Depth"},
    # An associative length and height define each rectangle: the cavity's
    # height on its -X side, under its top station; the window's on its +X
    # side (CavityProfile / WindowProfile's chain order, draw_fr_rocker_arm_support).
    "WindowProfile": {"WinWidth", "WinHeight"},
    "CavityProfile": {"CavWidth", "CavHeight"},
    "CornerFillet": {"CavityRadius"},
    "PocketCornerFillet": {"PocketRadius"},
    "RimChamfer": {"RimChamferSize"},
    "SeatStationReference": {"SeatEastStation", "SeatWestStation"},
    "CavityLocationReference": {
        "CavityEndStation",
        "CavityTopStation",
        "PocketEndStation",
        "PocketBottomStation",
    },
    # The section is symmetric about the web: one top-flat edge prints, its
    # BOTH SIDES covering the other (r6 review); TopFlatMinusZStation stays
    # in the sketch, unprinted.
    "WebLocationReference": {
        "WebFaceStation",
        "TopFlatPlusZStation",
    },
}

# Part-owned decimal places (drawing-simplicity-policy.md).
# Chamfer prints .XX per drawing-guidelines.md rule 3 (no stack reads it).
RIM_CHAMFER_PLACES = 2
# The cavity's and the pockets' lengths and heights print .XX (no stack reads
# them; rule 3).
RECESS_SIZE_PLACES = 2
# Seat REF stations print .XXX to match MHA-CH-08 stations (rocker_bracket_seat_layout).
SEAT_STATION_PLACES = 3
# Cavity, pocket, web, and top-flat-from-web locations all print .XX (owner Q13d).
END_LOCATION_PLACES = 2
HEIGHT_LOCATION_PLACES = 2
SECTION_LOCATION_PLACES = WEB_PLACES
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "RimChamfer": {"RimChamferSize": RIM_CHAMFER_PLACES},
    "WindowProfile": {
        "WinWidth": RECESS_SIZE_PLACES,
        "WinHeight": RECESS_SIZE_PLACES,
    },
    "CavityProfile": {
        "CavWidth": RECESS_SIZE_PLACES,
        "CavHeight": RECESS_SIZE_PLACES,
    },
    "SeatStationReference": {
        "SeatEastStation": SEAT_STATION_PLACES,
        "SeatWestStation": SEAT_STATION_PLACES,
    },
    "CavityLocationReference": {
        "CavityEndStation": END_LOCATION_PLACES,
        "CavityTopStation": HEIGHT_LOCATION_PLACES,
        "PocketEndStation": END_LOCATION_PLACES,
        "PocketBottomStation": HEIGHT_LOCATION_PLACES,
    },
    "WebLocationReference": {
        "WebFaceStation": SECTION_LOCATION_PLACES,
        "TopFlatPlusZStation": TOP_FLAT_PLACES,
    },
}

# Blanked Top-plane seat REF stations (r7 machinist review) for VIEW B: each
# line runs from an end face ("WallWidth" / 2) to its seat's global so both ends
# track GUI edits (PR #1469 round-3 review).
REFERENCE_SKETCHES = (
    "SeatStationReference",
    "CavityLocationReference",
    "WebLocationReference",
)


class SeatStation(NamedTuple):
    """One REF station: its sketch dimension, the end face's and the seat's
    model X, the seat's global and the placement dimension it drives."""

    dimension: str
    end_x: float
    seat_x: float
    seat_global: str
    placement: str


SEAT_STATION_LINES = (
    SeatStation(
        "SeatEastStation",
        BOSS_DEPTH / 2.0,
        max(SEAT_LOCAL_X),
        "SeatEastX",
        "SeatEastCx",
    ),
    SeatStation(
        "SeatWestStation",
        -BOSS_DEPTH / 2.0,
        min(SEAT_LOCAL_X),
        "SeatWestX",
        "SeatWestCx",
    ),
)
if any(
    row.end_x * row.seat_x <= 0.0 or abs(row.seat_x) >= abs(row.end_x)
    for row in SEAT_STATION_LINES
):
    raise AssertionError("a seat REF station's drive needs the seat inboard of its end")
END_FACE_DRIVE = '"WallWidth" / 2'
SEAT_GLOBALS = {row.seat_global: abs(row.seat_x) for row in SEAT_STATION_LINES}
SEAT_STATION_DRIVES = {
    row.dimension: f'{END_FACE_DRIVE} - "{row.seat_global}"'
    for row in SEAT_STATION_LINES
}

# Blanked location-reference sketches (PR #1469 r4/r6 machinist reviews; owner
# ruling 2026-10-16 rule 10 & Q13d: dimension from real features):
# * CavityLocationReference (Front plane, sketch u/v = model X/Y): cavity and
#   pocket walls from -X end, top, and bottom faces.
# * WebLocationReference (Right plane, sketch u/v = model -Z/Y): web -Z face
#   from base -Z edge, and each top-flat edge from its nearer web face.
# Short construction chords sit on drawn edges (build_fr_nameplate FaceReference
# pattern), offset REFERENCE_EDGE_STATION from corners/fillets, driven by globals.
REFERENCE_CHORD = 1.0
REFERENCE_EDGE_STATION = 5.0
CAVITY_END_STATION = BOSS_DEPTH / 2.0 - CAV_X  # 27.432, 1.08
CAVITY_TOP_STATION = HALF_Y - CAV_Y  # 25.4, 1.00
POCKET_END_STATION = BOSS_DEPTH / 2.0 - BIG_X  # 7.874, .31
POCKET_BOTTOM_STATION = HALF_Y - BIG_Y  # 6.35, .25
WEB_FACE_STATION = WIDE - WEB  # 25.4, 1.00
LOCATION_DRIVES = {
    "CavityEndStation": f'{END_FACE_DRIVE} - "CavHalfX"',
    "CavityTopStation": '"HalfHeight" - "CavHalfY"',
    "PocketEndStation": f'{END_FACE_DRIVE} - "WindowHalfX"',
    "PocketBottomStation": '"HalfHeight" - "WindowHalfY"',
    "WebFaceStation": f'"FootHalf" - {WEB}mm',
    "TopFlatMinusZStation": f'"TopHalf" - {WEB}mm',
    "TopFlatPlusZStation": f'"TopHalf" - {WEB}mm',
}


class TopFlatStation(NamedTuple):
    """One top-flat edge location: sketch u (= model -Z) of its web face's
    chord and of its flat chord's start."""

    face_u: float
    edge_u: float


TOP_FLAT_STATIONS = {
    "TopFlatMinusZStation": TopFlatStation(WEB, NARROW),
    "TopFlatPlusZStation": TopFlatStation(-WEB, -NARROW),
}
if any(
    abs(abs(row.edge_u) - abs(row.face_u) - TOP_FLAT_EDGE_FROM_WEB) > 1e-12
    for row in TOP_FLAT_STATIONS.values()
):
    raise AssertionError("a top-flat station is not the seat stack's edge offset")

# PocketFloorFillet volume minus four through clearance drills.
FOOT_HOLED_VOLUME = (
    POCKET_FLOOR_FILLET_VOLUME
    - len(HOLES) * math.pi / 4.0 * HOLE_DIA**2 * FOOT_THICKNESS
)

# .06 x 45° edge break (fleet ruling: .06 or .03 at .XX).
CHAMFER = 1.524
SOURCE_CHAMFER = 1.27
# Rim lengths are independent of web thickness, so removal scales as leg^2.
RIM_CHAMFER_REMOVAL = SQUARE_RIM_CHAMFER_REMOVAL * (CHAMFER / SOURCE_CHAMFER) ** 2
# Omit chamfer on end-face top edges (#1038: keeps rule-17 end wall at bracket
# seat, rocker_bracket_seat_layout); restores 2 * (2 * NARROW) * leg^2 / 2.
END_TOP_EDGE_CHAMFER_RELIEF = 2 * (2.0 * NARROW) * CHAMFER**2 / 2.0  # 38.9


def _chamfer_section_area(dihedral_rad: float) -> float:
    """The section an angle-distance 45° chamfer of leg CHAMFER takes off an
    edge whose faces meet at ``dihedral_rad`` inside the material: the
    triangle with the leg on one face at 45° to it."""
    return (
        0.5
        * CHAMFER**2
        * math.sin(dihedral_rad)
        * math.sin(math.pi / 4.0)
        / math.sin(3.0 * math.pi / 4.0 - dihedral_rad)
    )


# The lengthened rims run longer by the cavity's and the window's growth:
# along each web face the cavity's two long edges (square corners), and on
# each slant face the pocket opening's two long edges, the top rail's
# underside meeting the slant at 90° less the slant's lean, the foot's top at
# 90° plus it.
_SLANT_LEAN = math.atan((WIDE - NARROW) / (2.0 * HALF_Y))  # 7.5°
RIM_CHAMFER_LENGTH_REMOVAL = 2.0 * 2.0 * CAVITY_GROWTH_X * _chamfer_section_area(
    math.pi / 2.0
) + 2.0 * WINDOW_GROWTH_X * (
    _chamfer_section_area(math.pi / 2.0 - _SLANT_LEAN)
    + _chamfer_section_area(math.pi / 2.0 + _SLANT_LEAN)
)
RIM_CHAMFER_VOLUME = (
    FOOT_HOLED_VOLUME
    - RIM_CHAMFER_REMOVAL
    - RIM_CHAMFER_LENGTH_REMOVAL
    + END_TOP_EDGE_CHAMFER_RELIEF
)
# Two #8-32 bottoming-tapped bracket seats on top centreline outboard of the
# cavity, in the end posts or the web column under the top rail
# (rocker_bracket_seat_layout).
SEAT_POINTS = [[x, HALF_Y, 0.0] for x in SEAT_LOCAL_X]
# Top-face sketch x = model X, Z = 0 takes origin relation (no y dim).
_SEAT_STATION_AT = {row.seat_x: row for row in SEAT_STATION_LINES}
SEAT_PLACEMENT_DIMS = [
    (
        (_SEAT_STATION_AT[x].placement, f'"{_SEAT_STATION_AT[x].seat_global}"'),
        (None, None),
    )
    for x, _y, _z in SEAT_POINTS
]
BRACKET_SEATS_VOLUME = RIM_CHAMFER_VOLUME - len(SEAT_POINTS) * blind_hole_volume_mm3(
    blind_cut_dia_mm(SEAT_SPEC), SEAT_SPEC.depth_mm
)
# Put the -X end-face foot edge first so the chamfer size dimension attaches at
# the front view's bottom-left corner, its text in the open band under the
# pocket's bottom station (r7 machinist review: an outside corner; the right
# lane carries the pocket height). End-face top edges under MHA-CH-08 feet
# stay unchamfered (rocker_bracket_seat_layout.END_WALL_MIN).
CHAMFER_EDGES = [
    [-BOSS_DEPTH / 2.0, -HALF_Y, 0.0],  # -X end face's foot edge (sized)
    [BOSS_DEPTH / 2.0, -HALF_Y, 0.0],  # +X end face's foot edge
    # 12 inner-frame opening edges, both web faces (Z = ±WEB)
    [0.0, -CAV_Y, -WEB],
    [CAV_X, 0.0, -WEB],
    [CAVITY_ARC_MID[0], CAVITY_ARC_MID[1], -WEB],
    [0.0, CAV_Y, -WEB],
    [-CAV_X, 0.0, -WEB],
    [-CAVITY_ARC_MID[0], -CAVITY_ARC_MID[1], -WEB],
    [0.0, -CAV_Y, WEB],
    [-CAVITY_ARC_MID[0], -CAVITY_ARC_MID[1], WEB],
    [-CAV_X, 0.0, WEB],
    [-CAVITY_ARC_MID[0], CAVITY_ARC_MID[1], WEB],
    [0.0, CAV_Y, WEB],
    [CAV_X, 0.0, WEB],
]
CHAMFER_FACES = [  # whole faces whose every edge is chamfered (tangent-propagated)
    [0.0, -85.0, _wall_half_z_at(-85.0)],
    [0.0, -85.0, -_wall_half_z_at(-85.0)],  # ±Z slant window surrounds
    [CAVITY_ARC_MID[0], -CAVITY_ARC_MID[1], 0.0],  # one inner fillet face
]


def _seat_station_reference(adapter) -> list[tuple[str, str]]:
    """The blanked REF sketch: per seat, a construction line on the Top
    plane's x axis from the end face to the seat centre, its length the
    station; returns the drive jobs. The start follows the end face
    (END_FACE_DRIVE) and the length is the end face less the seat's global
    (SEAT_STATION_DRIVES), so the line ends on the seat for any WallWidth or
    seat edit: a REF reports, it does not control."""
    sketch = REFERENCE_SKETCHES[0]
    dims = SketchDims()
    check(f"create_sketch {sketch}", adapter.create_sketch("Top"))
    for row in SEAT_STATION_LINES:
        name = row.dimension
        # Direct-to-DB: both lines lie on the sketch's x axis, so creation-
        # time inference would snap in the relations added below.
        set_sketch_direct_db(adapter, True)
        line = check(
            f"{name} line", adapter.add_line(row.end_x, 0.0, row.seat_x, 0.0)
        )
        set_sketch_direct_db(adapter, False)
        segment = _early_bound(adapter._sketch_entities[line], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"{name} line did not take the construction flag")
        check(
            f"{name} horizontal",
            adapter.add_sketch_constraint(line, None, "horizontal"),
        )
        anchor_point_to_origin(
            adapter, f"{line}.start", row.end_x, 0.0, f"{name} end face"
        )
        dims.record(f"{name}Anchor", END_FACE_DRIVE)
        dimension_between(
            adapter,
            f"{line}.start",
            f"{line}.end",
            "horizontal_distance",
            abs(row.end_x - row.seat_x),
            f"{name} from the end face",
        )
        dims.record(name, SEAT_STATION_DRIVES[name])
    ensure_fully_defined(adapter, f"{sketch} sketch")
    check(f"exit_sketch {sketch}", adapter.exit_sketch())
    name_last_feature(adapter, sketch)
    return dims.apply(adapter, sketch)


def _reference_chord(
    adapter,
    sketch: str,
    dims: SketchDims,
    name: str,
    start: tuple[float, float],
    end: tuple[float, float],
) -> str:
    """One unprinted construction chord from ``start`` along a line its view
    draws, held horizontal or vertical at its length ``name``. Direct-to-DB,
    as the seat lines are, so creation-time inference adds no relation."""
    relation = "horizontal" if start[1] == end[1] else "vertical"
    set_sketch_direct_db(adapter, True)
    line = check(f"{sketch} {name}", adapter.add_line(*start, *end))
    set_sketch_direct_db(adapter, False)
    segment = _early_bound(adapter._sketch_entities[line], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{sketch} {name} did not take the construction flag")
    check(
        f"{sketch} {name} {relation}",
        adapter.add_sketch_constraint(line, None, relation),
    )
    _location(
        adapter,
        sketch,
        dims,
        name,
        f"{line}.start",
        f"{line}.end",
        f"{relation}_distance",
        math.dist(start, end),
    )
    return line


def _location(
    adapter,
    sketch: str,
    dims: SketchDims,
    name: str,
    ref1: str,
    ref2: str,
    kind: str,
    value: float,
    drive: str | None = None,
) -> None:
    """One dimension between two point refs, recorded as ``name``."""
    dimension_between(adapter, ref1, ref2, kind, value, f"{sketch} {name}")
    dims.record(name, drive)


def _cavity_location_reference(adapter) -> list[tuple[str, str]]:
    """CavityLocationReference on the Front plane, sketch (u, v) = model
    (X, Y); returns the drive jobs.

    Chords down the -X end face and along the top and bottom faces, each
    REFERENCE_EDGE_STATION from their corner; down the cavity's and the
    pocket's -X side walls and along the cavity's top wall and the pocket's
    bottom wall, each that far into the wall's straight run. The end chord's
    start locates both side walls (CavityEndStation, PocketEndStation), the
    top chord's the cavity's top wall (CavityTopStation), the bottom chord's
    the pocket's bottom wall (PocketBottomStation). 7 x 4 DOF less: three
    anchored starts (6), seven square relations and lengths (14), four
    locations and four places along a wall (8) = 0.
    """
    sketch = REFERENCE_SKETCHES[1]
    dims = SketchDims()
    station, chord = REFERENCE_EDGE_STATION, REFERENCE_CHORD
    check(f"create_sketch {sketch}", adapter.create_sketch("Front"))
    end_x, end_y = -BOSS_DEPTH / 2.0, HALF_Y - station
    end = _reference_chord(
        adapter, sketch, dims, "EndChord", (end_x, end_y), (end_x, end_y - chord)
    )
    anchor_point_to_origin(
        adapter, f"{end}.start", end_x, end_y, f"{sketch} end face chord"
    )
    dims.record("EndChordX", END_FACE_DRIVE)
    dims.record("EndChordY")
    top_x = end_x + station
    top = _reference_chord(
        adapter, sketch, dims, "TopChord", (top_x, HALF_Y), (top_x + chord, HALF_Y)
    )
    anchor_point_to_origin(
        adapter, f"{top}.start", top_x, HALF_Y, f"{sketch} top face chord"
    )
    dims.record("TopChordX")
    dims.record("TopChordY", '"HalfHeight"')
    cavity_run_x = CAV_X - FILLET_R - station
    cavity_run_y = CAV_Y - FILLET_R - station
    for name, value, chord_name, x, y in (
        (
            "CavityEndStation",
            CAVITY_END_STATION,
            "CavitySideChord",
            -CAV_X,
            cavity_run_y,
        ),
        (
            "PocketEndStation",
            POCKET_END_STATION,
            "PocketSideChord",
            -BIG_X,
            BIG_Y - POCKET_FILLET_R - station,
        ),
    ):
        side = _reference_chord(
            adapter, sketch, dims, chord_name, (x, y), (x, y - chord)
        )
        _location(
            adapter,
            sketch,
            dims,
            name,
            f"{end}.start",
            f"{side}.start",
            "horizontal_distance",
            value,
            LOCATION_DRIVES[name],
        )
        _location(
            adapter,
            sketch,
            dims,
            f"{chord_name}Y",
            f"{side}.start",
            "origin",
            "vertical_distance",
            y,
        )
    cavity_top = _reference_chord(
        adapter,
        sketch,
        dims,
        "CavityTopChord",
        (-cavity_run_x, CAV_Y),
        (-cavity_run_x + chord, CAV_Y),
    )
    _location(
        adapter,
        sketch,
        dims,
        "CavityTopStation",
        f"{top}.start",
        f"{cavity_top}.start",
        "vertical_distance",
        CAVITY_TOP_STATION,
        LOCATION_DRIVES["CavityTopStation"],
    )
    _location(
        adapter,
        sketch,
        dims,
        "CavityTopChordX",
        f"{cavity_top}.start",
        "origin",
        "horizontal_distance",
        cavity_run_x,
    )
    # The pocket's bottom wall up from the bottom (mounting) face, the
    # pocket's vertical location (r6 review).
    bottom = _reference_chord(
        adapter,
        sketch,
        dims,
        "BottomChord",
        (top_x, -HALF_Y),
        (top_x + chord, -HALF_Y),
    )
    anchor_point_to_origin(
        adapter, f"{bottom}.start", top_x, -HALF_Y, f"{sketch} bottom face chord"
    )
    dims.record("BottomChordX")
    dims.record("BottomChordY", '"HalfHeight"')
    pocket_run = BIG_X - POCKET_FILLET_R - station
    pocket_bottom = _reference_chord(
        adapter,
        sketch,
        dims,
        "PocketBottomChord",
        (-pocket_run, -BIG_Y),
        (-pocket_run + chord, -BIG_Y),
    )
    _location(
        adapter,
        sketch,
        dims,
        "PocketBottomStation",
        f"{bottom}.start",
        f"{pocket_bottom}.start",
        "vertical_distance",
        POCKET_BOTTOM_STATION,
        LOCATION_DRIVES["PocketBottomStation"],
    )
    _location(
        adapter,
        sketch,
        dims,
        "PocketBottomChordX",
        f"{pocket_bottom}.start",
        "origin",
        "horizontal_distance",
        pocket_run,
    )
    ensure_fully_defined(adapter, f"{sketch} sketch")
    check(f"exit_sketch {sketch}", adapter.exit_sketch())
    name_last_feature(adapter, sketch)
    return dims.apply(adapter, sketch)


def _web_location_reference(adapter) -> list[tuple[str, str]]:
    """WebLocationReference on the Right plane, section A-A's cutting plane,
    sketch (u, v) = model (-Z, Y); returns the drive jobs.

    Chords along the base from its -Z edge (the sharp the 63.5 measures from
    too) and up the web's -Z face from REFERENCE_CHORD above the lower pocket
    floor's fillet; WebFaceStation spans their starts. Per top-flat edge, a
    chord down its side's web face from REFERENCE_CHORD under the upper floor
    fillet and one in along the top face from the edge; each TopFlat*Station
    spans the face chord's start to the edge's (owner Q13d). 6 x 4 DOF less:
    the base chord's anchored start (2), six square relations and lengths
    (12), the web location and the low web chord's height (2), each high web
    chord's place (4), each flat chord's height and station (4) = 0.
    """
    sketch = REFERENCE_SKETCHES[2]
    dims = SketchDims()
    check(f"create_sketch {sketch}", adapter.create_sketch("Right"))
    base = _reference_chord(
        adapter,
        sketch,
        dims,
        "BaseChord",
        (WIDE, -HALF_Y),
        (WIDE - REFERENCE_EDGE_STATION, -HALF_Y),
    )
    anchor_point_to_origin(
        adapter, f"{base}.start", WIDE, -HALF_Y, f"{sketch} base edge chord"
    )
    dims.record("BaseChordZ", '"FootHalf"')
    dims.record("BaseChordY", '"HalfHeight"')
    web_y = -(BIG_Y - POCKET_FLOOR_R - REFERENCE_CHORD)
    web = _reference_chord(
        adapter, sketch, dims, "WebChord", (WEB, web_y), (WEB, web_y + REFERENCE_CHORD)
    )
    _location(
        adapter,
        sketch,
        dims,
        "WebFaceStation",
        f"{base}.start",
        f"{web}.start",
        "horizontal_distance",
        WEB_FACE_STATION,
        LOCATION_DRIVES["WebFaceStation"],
    )
    _location(
        adapter,
        sketch,
        dims,
        "WebChordY",
        f"{web}.start",
        "origin",
        "vertical_distance",
        -web_y,
    )
    # Each top-flat edge off the web face on its side (owner Q13d): the face
    # chord runs down from under the upper pocket floor's fillet, inside the
    # web's straight run above the cavity's rim chamfer.
    face_y = BIG_Y - POCKET_FLOOR_R - REFERENCE_CHORD
    for name, row in TOP_FLAT_STATIONS.items():
        face = _reference_chord(
            adapter,
            sketch,
            dims,
            f"{name}FaceChord",
            (row.face_u, face_y),
            (row.face_u, face_y - REFERENCE_CHORD),
        )
        _location(
            adapter,
            sketch,
            dims,
            f"{name}FaceChordZ",
            f"{face}.start",
            "origin",
            "horizontal_distance",
            abs(row.face_u),
        )
        _location(
            adapter,
            sketch,
            dims,
            f"{name}FaceChordY",
            f"{face}.start",
            "origin",
            "vertical_distance",
            face_y,
        )
        inward = -math.copysign(REFERENCE_CHORD, row.edge_u)
        flat = _reference_chord(
            adapter,
            sketch,
            dims,
            f"{name}Chord",
            (row.edge_u, HALF_Y),
            (row.edge_u + inward, HALF_Y),
        )
        _location(
            adapter,
            sketch,
            dims,
            f"{name}ChordY",
            f"{flat}.start",
            "origin",
            "vertical_distance",
            HALF_Y,
            '"HalfHeight"',
        )
        _location(
            adapter,
            sketch,
            dims,
            name,
            f"{face}.start",
            f"{flat}.start",
            "horizontal_distance",
            TOP_FLAT_EDGE_FROM_WEB,
            LOCATION_DRIVES[name],
        )
    ensure_fully_defined(adapter, f"{sketch} sketch")
    check(f"exit_sketch {sketch}", adapter.exit_sketch())
    name_last_feature(adapter, sketch)
    return dims.apply(adapter, sketch)


def _select_sketch(adapter, name: str) -> None:
    """Select a sketch by name for the next feature (shared-sketch friendly: a
    second select of an already-consumed sketch is how WindowCut2 reuses
    WindowProfile, which SolidWorks then shows as a ``<2>`` reference)."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = adapter.currentModel
    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(
        name, "SKETCH", 0, 0, 0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(f"select sketch {name!r} failed")


def _cut_through_all(
    adapter,
    sketch_name: str,
    *,
    both: bool,
    reverse_dir: bool,
    start_offset_mm: float = 0.0,
    flip_start: bool = False,
):
    """Through-all ``FeatureCut4`` on the named sketch.

    ``both=True`` cuts Through-All-Both (cavity). Single-direction cuts with
    ``start_offset_mm`` reproduce the opposed windows, starting ``start_offset_mm``
    off the sketch plane so the 2*offset central web survives (matching the
    source's ``FromOffsetDistance`` / ``ReverseDirection`` pair).
    """
    model = adapter.currentModel
    model = _early_bound(model, "IModelDoc2")
    fm = model.FeatureManager
    fm = _early_bound(fm, "IFeatureManager")
    _select_sketch(adapter, sketch_name)

    through = adapter.constants.get("swEndCondThroughAll", 1)
    t0 = (
        adapter.constants.get("swStartOffset", 3)
        if start_offset_mm
        else adapter.constants.get("swStartSketchPlane", 0)
    )
    # 27-param FeatureCut4: T0/StartOffset/FlipStartOffset are the start-condition
    # tail (26-param is the SW-2025 form).
    args = (
        not both,
        False,
        reverse_dir,
        through,
        through,
        0.0,
        0.0,
        False,
        False,
        False,
        False,
        0.0,
        0.0,
        False,
        False,
        False,
        False,
        False,
        False,
        True,
        False,
        False,
        False,
        t0,
        start_offset_mm / 1000.0,
        flip_start,
        False,
    )
    feat = adapter._attempt(lambda: fm.FeatureCut4(*args), default=None)
    if not feat:
        feat = adapter._attempt(lambda: fm.FeatureCut4(*args[:-1]), default=None)
    model.ClearSelection2(True)
    if not feat:
        raise RuntimeError(f"FeatureCut4 on {sketch_name} failed")
    return feat


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (``mm`` suffix required: inch document parses bare numbers
    # in inches; see build_fr_top_frame.py).
    set_global(adapter, "FootHalf", f"{WIDE}mm")  # trapezoid foot half-width (Z)
    set_global(adapter, "TopHalf", f"{NARROW}mm")  # trapezoid top half-width (Z)
    set_global(adapter, "HalfHeight", f"{HALF_Y}mm")  # trapezoid half-height (Y)
    set_global(adapter, "CavHalfX", f"{CAV_X}mm")  # cavity half-length (X)
    set_global(adapter, "CavHalfY", f"{CAV_Y}mm")  # cavity half-height (Y)
    set_global(adapter, "WindowHalfX", f"{BIG_X}mm")  # window half-length (X)
    set_global(adapter, "WindowHalfY", f"{BIG_Y}mm")  # window half-height (Y)
    set_global(
        adapter, "WallWidth", f"{BOSS_DEPTH}mm"
    )  # mid-plane extrude span (X)
    # Seat X stations off the centre plane (shared by Hole Wizard and REF sketch).
    for seat_global, station in SEAT_GLOBALS.items():
        set_global(adapter, seat_global, f"{station}mm")

    # Collected drive equations, applied in one batch after full model rebuild.
    drive_jobs: list[tuple[str, str]] = []

    # 1. Boss: trapezoid on the Right plane (sketch-x -> model Z, sketch-y ->
    #    model Y, so the wide foot sits at Y=-88.9), mid-plane extruded 192.024
    #    along X. A polygon chain (two slanted sides) anchored at the foot's
    #    -Z corner; the six dims drive off FootHalf/TopHalf/HalfHeight.
    trap = SketchDims()
    check("sketch boss", adapter.create_sketch("Right"))
    trap_pts = [(-WIDE, -HALF_Y), (WIDE, -HALF_Y), (NARROW, HALF_Y), (-NARROW, HALF_Y)]
    trap_lines = add_line_chain(adapter, trap_pts)
    define_polygon_chain(
        adapter,
        trap_lines,
        trap_pts,
        anchor=0,
        label="trapezoid",
        dims=trap,
        names=[
            "FootAnchorZ",
            "FootAnchorY",
            "FootSpan",
            "TaperRun",
            "WallHeight",
            "TopSpan",
        ],
        drives=[
            '"FootHalf"',
            '"HalfHeight"',
            '2 * "FootHalf"',
            '"FootHalf" - "TopHalf"',
            '2 * "HalfHeight"',
            '2 * "TopHalf"',
        ],
    )
    ensure_fully_defined(adapter, "trapezoid")
    check("exit boss", adapter.exit_sketch())
    name_last_feature(adapter, "WallProfile")
    drive_jobs += trap.apply(adapter, "WallProfile")
    check(
        "boss",
        adapter.create_extrusion(
            ExtrusionParameters(depth=BOSS_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Wall")
    depth_dim = name_dimensions(adapter, "Wall", ["Depth"])
    drive_jobs += [(depth_dim[0], '"WallWidth"')]
    volume_check(adapter, "Wall", WALL_VOLUME, 200)

    # 2-4. Two Front-plane centred rectangles feed three cuts (source creation
    # order: WindowProfile then CavityProfile; cut order: cavity, then opposed
    # windows). WindowCut1 and WindowCut2 share WindowProfile and start WEB
    # (6.35) off-plane in opposite directions, leaving the 2*WEB central web.
    # Each is a rectilinear chain from a bottom corner: its length on the
    # bottom edge and its height on the next (the window's +X side, the
    # cavity's -X side), where the sheet prints them.
    windows = SketchDims()
    check("sketch windows", adapter.create_sketch("Front"))
    window_pts = [(-BIG_X, -BIG_Y), (BIG_X, -BIG_Y), (BIG_X, BIG_Y), (-BIG_X, BIG_Y)]
    define_rectilinear_chain(
        adapter,
        add_line_chain(adapter, window_pts),
        window_pts,
        label="window",
        dims=windows,
        names=["WinWidth", "WinHeight", "WinAnchorX", "WinAnchorY"],
        drives=[
            '2 * "WindowHalfX"',
            '2 * "WindowHalfY"',
            '"WindowHalfX"',
            '"WindowHalfY"',
        ],
    )
    ensure_fully_defined(adapter, "window")
    check("exit windows", adapter.exit_sketch())
    name_last_feature(adapter, "WindowProfile")
    drive_jobs += windows.apply(adapter, "WindowProfile")

    cavity = SketchDims()
    check("sketch cavity", adapter.create_sketch("Front"))
    cavity_pts = [(CAV_X, -CAV_Y), (-CAV_X, -CAV_Y), (-CAV_X, CAV_Y), (CAV_X, CAV_Y)]
    define_rectilinear_chain(
        adapter,
        add_line_chain(adapter, cavity_pts),
        cavity_pts,
        label="cavity",
        dims=cavity,
        names=["CavWidth", "CavHeight", "CavAnchorX", "CavAnchorY"],
        drives=[
            '2 * "CavHalfX"',
            '2 * "CavHalfY"',
            '"CavHalfX"',
            '"CavHalfY"',
        ],
    )
    ensure_fully_defined(adapter, "cavity")
    check("exit cavity", adapter.exit_sketch())
    name_last_feature(adapter, "CavityProfile")
    drive_jobs += cavity.apply(adapter, "CavityProfile")

    # CavityCut: whole CavityProfile, Through-All-Both.
    _cut_through_all(adapter, "CavityProfile", both=True, reverse_dir=False)
    name_last_feature(adapter, "CavityCut")
    volume_check(adapter, "CavityCut", CAVITY_CUT_VOLUME, 200)

    # WindowCut1: Through-All forward from +WEB offset.
    _cut_through_all(
        adapter,
        "WindowProfile",
        both=False,
        reverse_dir=False,
        start_offset_mm=WEB,
        flip_start=True,
    )
    name_last_feature(adapter, "WindowCut1")
    volume_check(adapter, "WindowCut1", WINDOW_CUT1_VOLUME, 200)

    # WindowCut2: shared WindowProfile, Through-All reverse from -WEB offset.
    _cut_through_all(
        adapter,
        "WindowProfile",
        both=False,
        reverse_dir=True,
        start_offset_mm=WEB,
        flip_start=False,
    )
    name_last_feature(adapter, "WindowCut2")
    volume_check(adapter, "WindowCut2", WINDOW_CUT2_VOLUME, 200)

    # 5. CornerFillet: R12.7 on the four cavity corners.
    check("fillet cavity corners", adapter.add_fillet(FILLET_R, FILLET_EDGES))
    name_last_feature(adapter, "CornerFillet")
    volume_check(adapter, "CornerFillet", CORNER_FILLET_VOLUME, 200)
    name_dimensions(adapter, "CornerFillet", ["CavityRadius"])

    # 6. PocketCornerFillet: R6.35 on both opposed pocket openings.
    check(
        "fillet pocket corners",
        adapter.add_fillet(POCKET_FILLET_R, POCKET_FILLET_EDGES),
    )
    name_last_feature(adapter, "PocketCornerFillet")
    name_dimensions(adapter, "PocketCornerFillet", ["PocketRadius"])
    volume_check(adapter, "PocketCornerFillet", POCKET_FILLET_VOLUME, 20)

    # 6b. PocketFloorFillet: R0.8 around both pocket floors.
    check(
        "fillet pocket floors",
        adapter.add_fillet(
            POCKET_FLOOR_R, POCKET_FLOOR_FILLET_EDGES, propagate=True
        ),
    )
    name_last_feature(adapter, "PocketFloorFillet")
    name_dimensions(adapter, "PocketFloorFillet", ["PocketFloorRadius"])
    volume_check(adapter, "PocketFloorFillet", POCKET_FLOOR_FILLET_VOLUME, 20)

    # 7. FootClearanceHoles: one native Hole Wizard feature, four 5/16 drills.
    wizard_holes(
        adapter,
        HOLE_SPEC,
        [[x, -BIG_Y, z] for x, z in HOLES],
        (0.0, 1.0, 0.0),
        "rocker-support top-down clearance holes (5/16)",
        name="FootClearanceHoles",
        expect_dia_mm=HOLE_DIA,
    )
    volume_check(adapter, "FootClearanceHoles", FOOT_HOLED_VOLUME, 200)

    # 8. RimChamfer: 1.524 mm (.06) x 45° around window rim and 10 of 12 outside
    #    edges (-X foot edge first to carry size; end-face top edges keep title-block break).
    check(
        "chamfer",
        adapter.add_chamfer(
            CHAMFER, CHAMFER_EDGES, face_points=CHAMFER_FACES, tangent_propagation=True
        ),
    )
    name_last_feature(adapter, "RimChamfer")
    name_dimensions(adapter, "RimChamfer", ["RimChamferSize"])
    volume_check(adapter, "RimChamfer", RIM_CHAMFER_VOLUME, 200)

    # 9. BracketSeats: the rocker brackets' two #8-32 bottoming-tapped seats,
    #    down from the top face into the end posts. Located at their nominal
    #    stations; the print says TRANSFER FROM MHA-CH-08 AT ASSEMBLY.
    bracket_seats = wizard_holes(
        adapter,
        SEAT_SPEC,
        SEAT_POINTS,
        (0.0, 1.0, 0.0),
        "rocker-bracket hold-down bottoming-tapped seats (#8-32)",
        name="BracketSeats",
        placement_dims=SEAT_PLACEMENT_DIMS,
    )
    drive_jobs += bracket_seats.placement_drive_jobs
    volume_check(adapter, "BracketSeats", BRACKET_SEATS_VOLUME, 200)

    # 10. SeatStationReference: the seats' REF stations for VIEW B; the
    #     cavity's, the pockets', and the web's locations for the front view
    #     and section A-A.
    drive_jobs += _seat_station_reference(adapter)
    drive_jobs += _cavity_location_reference(adapter)
    drive_jobs += _web_location_reference(adapter)

    # Apply deferred drive equations after full rebuild, then verify volume stays unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven part (equations neutral)", BRACKET_SEATS_VOLUME, 200
    )
    apply_drawing_precision(adapter, DRAWING_PRECISION)

    # Manufacturing drawing support: mark exactly the print's dimensions and
    # stamp the make-critical title-block properties.
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    blank_reference_sketches(adapter, REFERENCE_SKETCHES)

    apply_material(adapter, MATERIAL)
    apply_color(
        adapter, CASTING_GREEN
    )  # RAL 6005 green, like the base/top frame
    report_mass_properties(adapter)
    apply_drawing_properties(adapter, PART_NAME)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

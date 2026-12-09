r"""Dimensional contract shared by ``build_fr_harmonic_base`` and
``draw_fr_harmonic_base``.

Pure data with no SolidWorks/COM imports (see ``dt_crank_arm_spec`` for the
build-graph split). ``build_fr_harmonic_base`` reads plate nominals and the
marked-dimension name map from here; ``draw_fr_harmonic_base`` reads the same
geometry for view math and keeps ``DRAWING_DIMENSIONS`` across its per-view
keep maps so part marks and drawing keeps stay aligned.
"""

from __future__ import annotations

import _config
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import printed_band_mm
from _surface_finish import SEAT_UM, SurfaceFinishControl
from _cone_axis_constants import FRAME_FRONT_COLUMN_Z, FRAME_REAR_COLUMN_Z
from frame_column_stations import COLUMN_SOCKET_DIAMETER, COLUMN_X

# The sheet prints decimal inch (issue #290, ``drawing_unit: in``).
UNIT = drawing_unit("parts/fr-harmonic-base", _config.parts("fr-harmonic-base"))

MM_PER_IN = 25.4

# Two-level base envelope, centred on the part origin.
BOTTOM_LENGTH = 18.0 * MM_PER_IN  # 457.2 (46 cm callout)
BOTTOM_THICKNESS = 0.5 * MM_PER_IN  # 12.7
TOP_LENGTH = 17.5 * MM_PER_IN  # 444.5 (0.25 in reveal per side)
TOP_THICKNESS = 1.5 * MM_PER_IN  # 38.1
# Sockets sit at x = +/-COLUMN_X, z = +/-COLUMN_Z (7.756 / 4.410 snapped;
# 7.7559 / 4.4094 before snap), giving equal socket-to-pad-edge lands on all
# four sides at TOP_WIDTH = TOP_LENGTH - 2 * (COLUMN_X - COLUMN_Z) = 10.808,
# rounded to 10.81 (.001 land difference; .0015 pre-snap). A 10.5 in pad left
# only 1.6 mm in Z vs 5.5 mm in X (rejected by 2026-09 blind machinist review).
# build_fr_harmonic_base checks equal lands within .005 and proves each axis's
# worst case.
TOP_WIDTH = 274.574  # 10.81
# The flange keeps the same 0.25 in reveal per side that it has in X.
BOTTOM_WIDTH = TOP_WIDTH + (BOTTOM_LENGTH - TOP_LENGTH)  # 11.31
BOTTOM_FRONT_Z = -BOTTOM_WIDTH / 2.0
BOTTOM_REAR_Z = BOTTOM_WIDTH / 2.0
BOTTOM_CENTER_Z = (BOTTOM_FRONT_Z + BOTTOM_REAR_Z) / 2.0
TOP_FRONT_Z = -TOP_WIDTH / 2.0
TOP_REAR_Z = TOP_WIDTH / 2.0
TOP_CENTER_Z = (TOP_FRONT_Z + TOP_REAR_Z) / 2.0
STACK_HEIGHT = BOTTOM_THICKNESS + TOP_THICKNESS  # 50.8: the deck top, overall height
# Black machined deck + green land (user ruling 2026-10-09, ch30 p002/p003/p006
# and ch26 p.71 photos): the green raised rim is gone. The black panel is a
# raised machined pad DECK_RISE proud of the green-painted top, centred on the
# pad; everything on the pad top outside it is the green land at GREEN_TOP.
# The deck top stays at STACK_HEIGHT, so nothing seated on the deck moves.
DECK_RISE = 3.048  # .12
GREEN_TOP = STACK_HEIGHT - DECK_RISE  # 1.88: green land, socket mouths
DECK_LENGTH = 334.264  # 13.16 (the nameplate's west edge is .16 inside)
DECK_LAND = 7.112  # .28 green land in front of and behind the deck (z)
DECK_WIDTH = TOP_WIDTH - 2.0 * DECK_LAND  # 10.25
DECK_HALF_X = DECK_LENGTH / 2.0
DECK_HALF_Z = DECK_WIDTH / 2.0
# Plan corners 1/4 in, the original's rounded-corner language (the photographed
# black panel reads round-cornered); the top edge takes a .03 x 45 break,
# half the plates' .06 rim break, so most of the .12 step stays square.
DECK_CORNER_R = 0.25 * MM_PER_IN  # 6.35
DECK_EDGE_BREAK = 0.762  # .03 legs

# Underside lightening (same ruling): one cored pocket from the underside
# inside a POCKET_WALL perimeter wall, its ceiling POCKET_SKIN under the deck
# top (so GREEN_SKIN under the green ends), crossed by two ribs that stop
# RIB_RELIEF above the underside. All 18 deck seats are through-tapped through
# the retained skin and exit into pocket air; no deck-seat islands remain.
# Each column socket retains its full-height boss merged into the walls.
POCKET_WALL = 11.938  # .47
POCKET_HALF_X = TOP_LENGTH / 2.0 - POCKET_WALL
POCKET_HALF_Z = TOP_WIDTH / 2.0 - POCKET_WALL
# Owner-selected through-tap section: the pocket ceiling sits POCKET_SKIN
# under the deck, so every through seat keeps 1.5D of full form at the
# printed limits without changing hardware or tolerances.
POCKET_SKIN = 12.954  # .51
POCKET_CEILING_Y = STACK_HEIGHT - POCKET_SKIN  # 1.49: also the pocket depth
GREEN_SKIN = GREEN_TOP - POCKET_CEILING_Y  # .39
RIB_THICKNESS = 9.652  # .38: 3/8 cold-finished bar (#3891 Q19 A)
# The long rib stands .005 rearward (+Z) of the centre plane, so its rear
# face keeps its 5.46 station from X0 Y0 on the .01 grid (a centred .38
# rib's face would stand at 5.465); the rib is welded to ±.03 anyway.
LONG_RIB_CENTER_Z = 0.127  # .005
# Cross rib spans X=.240 to .620 (whole-rib relocation; joins both end walls
# and the long rib). CrossRibX (9.24) locates its west face from the table
# origin.
CROSS_RIB_CENTER_X = 10.922  # .430
RIB_RELIEF = 3.048  # .12 rib bottoms clear the bench by this much
SOCKET_BOSS_DIA = 41.402  # 1.63
CROSS_TAP_LUG_BOTTOM_Y = 26.416  # 1.04
CROSS_TAP_LUG_WIDTH = 27.0
# The lugs' inner faces are fabricated stations on the .01 grid (Lug1X/Lug3X
# 1.56 / 16.44 and Lug1Y/Lug0Y 2.70 / 8.61 print them), independent of the
# column line: inner X .316 inside the snapped column line, and the unprinted
# length runs from the inner Z face to the column line.
CROSS_TAP_LUG_INNER_X = 188.976  # 7.44
CROSS_TAP_LUG_INNER_Z = 75.057  # 2.955
CROSS_TAP_LUG_LENGTH = abs(FRAME_FRONT_COLUMN_Z) - CROSS_TAP_LUG_INNER_Z
# One radius for every vertical reentrant pocket corner: socket-boss junctions
# (PocketFillets) and rib/lug corners (PocketCornerFillets) print as "R.26 MAX"
# (#3891 Q19 A: the 1/2 end mill's corner at L/D 3.0 in the 1.49 pocket of
# each end bar, milled before welding). Smaller radii down to sharp are
# allowed, so through-seat engagement never depends on fillet metal.
POCKET_CORNER_FILLET_R = 6.604  # .26
# The model sits at the max, so any smaller fillet, down to sharp, keeps
# every wall the proof checked.  It prints as Q19 A words it, "R.26 MAX": no
# native tolerance, " MAX" its suffix, since swTolMAX prints a lowercase
# "max." (build_ch_rocker_strap_tl_sub_plate._max_radius; farm run
# 20261202T220956944Z printed "R.26 max.").
POCKET_FILLET_TOL_TYPE = 0  # swTolType_e.swTolNONE
POCKET_FILLET_SUFFIX = " MAX"

if abs(BOTTOM_CENTER_Z) > 1e-12 or abs(TOP_CENTER_Z) > 1e-12:
    raise AssertionError("base plates are not centred")

# The deck is black in the source photographs. "deck" is the raised deck top
# alone; the green land around it is as-welded. "underside" is the perimeter
# foot the weldment stands on (the socket bosses merge into it); the pocket and
# retained ribs and lugs inside it stay as-welded. Machining and black coating
# of the foot is the user's reconstruction choice, not photo evidence.
# The registry Finish field owns the paint and its masking, so each roughness
# symbol carries the grade alone; there are no locally masked feet.
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "deck", SEAT_UM, PlanarFace((0, 1, 0), STACK_HEIGHT), display_unit=UNIT
    ),
    SurfaceFinishControl(
        "underside", SEAT_UM, PlanarFace((0, -1, 0), 0.0), display_unit=UNIT
    ),
)

# Column sockets (frame interface owned by this weldment).
# Per drawing-guidelines.md rule 6 (roughness only on running/sliding/locating
# surfaces), the four sockets locate the frame columns in close hand-slip fits,
# so each bore requires a machined seat finish on an otherwise as-welded or
# machined part (deck Ra 125 uin stops at the deck plane). Kept in this spec module
# so the sheet takes surface-finish controls from a *_spec source. Stations
# come from the leaf module frame_column_stations to avoid a cycle with
# fr_frame_attachment_spec (which derives heights from STACK_HEIGHT).
COLUMN_SOCKET_XZ = tuple(
    (sx * COLUMN_X, z)
    for sx in (-1.0, 1.0)
    for z in (FRAME_FRONT_COLUMN_Z, FRAME_REAR_COLUMN_Z)
)


def socket_bore_finish_key(x_mm: float, z_mm: float) -> str:
    """Stable surface-finish key for the column socket at one station.

    Keyed by station instead of hole-table tag because SolidWorks assigns
    A1-A4 by table order, which can reorder. The sheet keeps A1-A4 as its
    callout target.
    """
    return (
        f"socket_{'west' if x_mm < 0.0 else 'east'}"
        f"_{'front' if z_mm < 0.0 else 'rear'}"
    )


SOCKET_BORE_TARGET = "A1-A4 BORES"
SOCKET_BORE_FINISHES = tuple(
    SurfaceFinishControl(
        socket_bore_finish_key(x, z),
        SEAT_UM,
        CylinderFace(COLUMN_SOCKET_DIAMETER, contains_x_mm=x, contains_z_mm=z),
        production_method=SOCKET_BORE_TARGET,
        display_unit=UNIT,
    )
    for x, z in COLUMN_SOCKET_XZ
)
PART_SURFACE_FINISHES = (*SURFACE_FINISHES, *SOCKET_BORE_FINISHES)

# Only retained ribs and cross-tap lugs need underside location marks.
# Their ends merge into walls/socket bosses; the hidden overlapping extents
# remain model geometry, not redundant drawing dimensions.
UNDERSIDE_LOCATION_DIMENSIONS: dict[str, tuple[str, ...]] = {
    "CrossTapLugProfile": ("Lug1X", "Lug3X", "Lug1Y", "Lug0Y"),
    "LongRibProfile": ("LongRibY",),
    "CrossRibProfile": ("CrossRibX",),
    "SocketBossProfile": (
        "SocketBossNearX",
        "SocketBossFarX",
        "SocketBossNearY",
        "SocketBossFarY",
    ),
}


def _socket_boss_location(
    x: float, z: float, index: int
) -> tuple[tuple[str, str], ...]:
    """(name, drive) of one boss centre's X and Y from X0 Y0.

    Each station is shared by two bosses, so only the rear-west boss's X
    and Y, the rear-east boss's X and the front-west boss's Y are marked:
    their extension lines reach the sheet-4 baselines without crossing the
    view (rear edge up, X0 Y0 at its top-left corner).
    """
    far_x, rear = x > 0.0, z > 0.0
    x_drive = f'"BottomLength" / 2 {"+" if far_x else "-"} "ColumnX"'
    y_drive = f'"BottomWidth" / 2 {"-" if rear else "+"} "ColumnZ"'
    x_name = (
        ("SocketBossFarX" if far_x else "SocketBossNearX")
        if rear
        else f"SocketBoss{index}X"
    )
    y_name = (
        ("SocketBossNearY" if rear else "SocketBossFarY")
        if not far_x
        else f"SocketBoss{index}Y"
    )
    return (x_name, x_drive), (y_name, y_drive)


SOCKET_BOSS_LOCATIONS = tuple(
    _socket_boss_location(x, z, i) for i, (x, z) in enumerate(COLUMN_SOCKET_XZ)
)
if sorted(
    name
    for location in SOCKET_BOSS_LOCATIONS
    for name, _ in location
    if not name[len("SocketBoss")].isdigit()
) != sorted(UNDERSIDE_LOCATION_DIMENSIONS["SocketBossProfile"]):
    raise AssertionError("each boss X/Y station must be marked exactly once")
UNDERSIDE_LOCATION_PREFIXES: dict[tuple[str, str], str] = {
    (feature, name): "2X "
    for feature, names in (
        # Each lug station is shared by its opposite-side partner.
        ("CrossTapLugProfile", ("Lug1X", "Lug3X", "Lug1Y", "Lug0Y")),
        # Each boss station is shared by the boss across the pocket.
        ("SocketBossProfile", UNDERSIDE_LOCATION_DIMENSIONS["SocketBossProfile"]),
    )
    for name in names
}
# The pivot seat D1 is transferred from the MHA-DT-20 pivot bore at assembly
# (MHA-DT-00 step 23), never located from the MHA-DT-02 seats. The model's
# point-only PivotSeatReference sketch keeps its nominal offsets from the
# nearer pedestal seat as an untoleranced reference; the sheet prints neither.
PIVOT_SEAT_DIMENSIONS = ("PivotSeatX", "PivotSeatY")

# Both heights are baselines from the same faced underside, never a chain
# through the flange thickness and deck rise (#1321). Both print the
# title block's .XX band.
HEIGHT_REFERENCE_DIMENSIONS = ("GreenTopHeight", "CrossScrewAxisHeight")
HEIGHT_REFERENCE_CALLOUTS = {
    "GreenTopHeight": "GREEN LAND\nFROM UNDERSIDE",
    "CrossScrewAxisHeight": "CROSS-SCREW AXIS\nFROM FLANGE\nUNDERSIDE",
}
CROSS_SCREW_TOP_LAND_MIN_MM = WALL_TARGET_MM


def cross_screw_top_land_worst_case_mm(
    axis_height_mm: float, spotface_diameter_mm: float, linear_band_mm: float
) -> float:
    """Green-land ligament above a spotface at the printed limits.

    Both heights start on the faced underside. Neither the independent
    flange thickness nor the deck rise adds another height-stack term.
    """
    return (
        GREEN_TOP - linear_band_mm
        - (axis_height_mm + linear_band_mm)
        - (spotface_diameter_mm + linear_band_mm) / 2.0
    )



# Mark every dimension the drawing imports (drawing-simplicity-policy.md).
# Any toleranced nominal is a model dimension authored on the part and imported
# by the drawing; only the hole table and parenthesised reference heights live
# on the sheet.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BottomProfile": {"BottomLen", "BottomWid"},
    "TopProfile": {"TopLen", "TopWid"},
    "BottomPlate": {"BottomThickness"},
    "PadCorners": {"PadCornerRadius"},
    "FlangeCorners": {"FlangeCornerRadius"},
    "DeckProfile": {"DeckLen", "DeckWid"},
    "Deck": {"DeckRise"},
    "DeckCorners": {"DeckCornerRadius"},
    "DeckEdgeBreak": {"DeckEdgeChamfer"},
    "HeightReference": set(HEIGHT_REFERENCE_DIMENSIONS),
    "CrossTapReference": {"CrossTapX", "CrossTapFarX"},
    "PlanReference": {"PadX", "PadY", "DeckX", "DeckY", "PocketX", "PocketY"},
    "PivotSeatReference": set(PIVOT_SEAT_DIMENSIONS),
    "TopRimBreaks": {"TopRimChamfer"},
    "BottomEdgeBreak": {"BottomEdgeChamfer"},
    "BaseSpotFaceRearProfile": {"SpotFaceDia"},
    "BaseSpotFaceRear": {"SpotFaceDepth"},
    "PocketProfile": {"PocketLen", "PocketWid"},
    "Pocket": {"PocketDepth"},
    "SocketBossProfile": {
        "SocketBossDia",
        *UNDERSIDE_LOCATION_DIMENSIONS["SocketBossProfile"],
    },
    "LongRibProfile": {
        "LongRibThickness",
        *UNDERSIDE_LOCATION_DIMENSIONS["LongRibProfile"],
    },
    "CrossRibProfile": {
        "CrossRibThickness",
        *UNDERSIDE_LOCATION_DIMENSIONS["CrossRibProfile"],
    },
    "LongRib": {"RibRelief"},
    "CrossTapLugProfile": set(UNDERSIDE_LOCATION_DIMENSIONS["CrossTapLugProfile"]),
    "CrossTapLugs": {"LugBottom"},
    "PocketFillets": {"PocketFilletRadius"},
}

# Decimal places carry the tolerance (drawing-simplicity-policy.md), so the
# model owns them: build_fr_harmonic_base applies this map to the .SLDPRT and
# draw_fr_harmonic_base reads it back. General sizes, chamfers, and underside
# features print .XX; .XXX is used for SpotFaceDepth (explicit band) and
# PivotSeatReference (reference offsets). SpotFaceDia (.35) prints .XX (top-land
# proof charges the .010 band). No fabricated dimension prints .X.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BottomProfile": {"BottomLen": 2, "BottomWid": 2},
    "TopProfile": {"TopLen": 2, "TopWid": 2},
    "BottomPlate": {"BottomThickness": 2},
    "PadCorners": {"PadCornerRadius": 2},
    "FlangeCorners": {"FlangeCornerRadius": 2},
    "DeckProfile": {"DeckLen": 2, "DeckWid": 2},
    "Deck": {"DeckRise": 2},
    "DeckCorners": {"DeckCornerRadius": 2},
    "DeckEdgeBreak": {"DeckEdgeChamfer": 2},
    "HeightReference": dict.fromkeys(HEIGHT_REFERENCE_DIMENSIONS, 2),
    # The cross holes need only enter their sockets, which are transferred
    # from MHA-FR-02 (#2386); the tube holes are spotted through them at
    # MHA-FR-00. .XX, not the socket table's .XXX (machinist review run
    # 20261112T192037873Z, rule 3).
    "CrossTapReference": {"CrossTapX": 2, "CrossTapFarX": 2},
    "PlanReference": {
        "PadX": 2,
        "PadY": 2,
        "DeckX": 2,
        "DeckY": 2,
        "PocketX": 2,
        "PocketY": 2,
    },
    # Nominal offsets from the nearer MHA-DT-02 seat; reference only.
    "PivotSeatReference": dict.fromkeys(PIVOT_SEAT_DIMENSIONS, 3),
    "TopRimBreaks": {"TopRimChamfer": 2},
    "BottomEdgeBreak": {"BottomEdgeChamfer": 2},
    "BaseSpotFaceRearProfile": {"SpotFaceDia": 2},
    "BaseSpotFaceRear": {"SpotFaceDepth": 3},
    "PocketProfile": {"PocketLen": 2, "PocketWid": 2},
    "Pocket": {"PocketDepth": 2},
    "SocketBossProfile": {
        "SocketBossDia": 2,
        **dict.fromkeys(UNDERSIDE_LOCATION_DIMENSIONS["SocketBossProfile"], 2),
    },
    "LongRibProfile": {
        "LongRibThickness": 2,
        **dict.fromkeys(UNDERSIDE_LOCATION_DIMENSIONS["LongRibProfile"], 2),
    },
    "CrossRibProfile": {
        "CrossRibThickness": 2,
        **dict.fromkeys(UNDERSIDE_LOCATION_DIMENSIONS["CrossRibProfile"], 2),
    },
    "LongRib": {"RibRelief": 2},
    "CrossTapLugProfile": dict.fromkeys(
        UNDERSIDE_LOCATION_DIMENSIONS["CrossTapLugProfile"], 2
    ),
    "CrossTapLugs": {"LugBottom": 2},
    "PocketFillets": {"PocketFilletRadius": 2},
}
# The native hole table prints its X/Y LOC cells .XXX: the flow-through
# stations other subsystems own are not on the .01 grid.
HOLE_TABLE_PRECISION = 3

# Overall 2.00 (GreenTopHeight + DeckRise) and pocket skins are parenthesised
# reference dimensions (untoleranced sums/differences of model heights); the
# part spec still owns their decimal places for the sheet to pass through.
DRAWING_REFERENCE_PRECISION = 2

# A spotface only has to clean the bar face under a screw head: deeper is
# harmless, shallower leaves an unfaced ring the head would rock on, so the
# general band is wrong in one direction here. The model carries the band.
SPOTFACE_DEPTH_BAND_MM = (0.508, 0.0)  # +.020/0 (upper, lower), like _fit_deviations

_PRECISION_NAMES = [
    (feature, name) for feature, names in DRAWING_PRECISION.items() for name in names
]
if any(
    name not in DRAWING_DIMENSIONS.get(feature, frozenset())
    for feature, name in _PRECISION_NAMES
):
    raise AssertionError("DRAWING_PRECISION names a dimension the part never marks")
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: DRAWING_PRECISION[feature][name] for feature, name in _PRECISION_NAMES
}
if len(DRAWING_PRECISION_BY_NAME) != len(_PRECISION_NAMES):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")
if min(DRAWING_PRECISION_BY_NAME.values()) < 2:
    raise AssertionError("a fabricated base dimension prints .X")
# Every location and size prints .XX or .XXX, so the .XX band bounds each
# machined term of the import-time wall, land and engagement proofs.
LINEAR_BAND_MM = printed_band_mm(2, unit=UNIT)

# --- Weldment (owner rulings 2026-12-02, #3891: Q19 A a welded box of 1018,
# Q21 process-neutral welding, Q54 d no stress relief, Q23 one drawing
# with the pieces as items, AWS A2.4 symbols and a general weld note) -------
#
# The pieces are milled before welding; the deck, green land, underside,
# pad and flange outlines, sockets and every seat are roughed, let move and
# finished after welding.  Every dimension with an end the welding can move carries the top
# frame's as-welded band (owner ruling B2's ±.03, fr_top_frame_spec): the
# pocket outline and the ribs, socket bosses and lugs standing in it, and the
# rib relief and lug bottoms off the faced underside.  The pocket depth, from
# the faced underside to the deck plate's underside, takes it too: the
# facing is measured from that welded face, and a looser band costs nothing
# (machinist review of farm run 20261209T141301901Z, raised non-gating on
# main's v55 review as well; delegated ruling 2026-12-09 (Fr01YTravel),
# precedent owner ruling B2, 2026-11-10, the as-welded ±.03; owner may
# reverse; #2144).
AS_WELDED_BAND_MM = 0.762  # ±.03
AS_WELDED_DIMENSIONS: dict[str, tuple[str, ...]] = {
    "PocketProfile": ("PocketLen", "PocketWid"),
    "Pocket": ("PocketDepth",),
    # The flange's edge to the pocket's wall: the wall is a welded piece's
    # face (delegated ruling (Main) 2026-12-05, Q67 a; precedent owner ruling
    # B2, 2026-11-10, the as-welded ±.03; #2144).
    "PlanReference": ("PocketX", "PocketY"),
    "SocketBossProfile": UNDERSIDE_LOCATION_DIMENSIONS["SocketBossProfile"],
    "LongRibProfile": ("LongRibY",),
    "CrossRibProfile": ("CrossRibX",),
    "LongRib": ("RibRelief",),
    "CrossTapLugProfile": UNDERSIDE_LOCATION_DIMENSIONS["CrossTapLugProfile"],
    "CrossTapLugs": ("LugBottom",),
}
if any(
    name not in DRAWING_DIMENSIONS.get(feature, frozenset())
    for feature, names in AS_WELDED_DIMENSIONS.items()
    for name in names
):
    raise AssertionError("AS_WELDED_DIMENSIONS names a dimension the part never marks")

# No Manufacturing Notes block. The one note it carried, a minimum finished
# land between each bore and the outside edge, put a dimension in a note; the
# land is now a design guarantee that build_fr_harmonic_base proves at import
# from every tolerance the sheet prints (hb-render-4 eye pass).


# Base/frame parts carry no datums or feature-control frames under the drawing
# simplicity policy.
GEOMETRIC_TOLERANCES_IN: dict[str, str] = {}
GEOMETRIC_TOLERANCES_MM = {k: float(v) * MM_PER_IN for k, v in GEOMETRIC_TOLERANCES_IN.items()}

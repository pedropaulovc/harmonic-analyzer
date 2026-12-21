r"""Dimensional contract shared by ``build_pd_guide_lock.py`` and
``draw_pd_guide_lock.py``.

Pure data with no SolidWorks/COM imports: nominal geometry, hole layout for
drawing view math, and the marked-dimension name map (see
``dt_crank_arm_spec.py`` for the build-graph split). Keeping these in one
module lets ``test_pd_guide_lock_drawing.py`` verify offline (~1 s) that
part-side marks and drawing-side keeps both match ``DRAWING_DIMENSIONS``.
"""

from __future__ import annotations

import math

from _hole_spec import HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_FLOOR_MM
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_deviations,
)

# #290: the sheet prints decimal inch; every nominal below is the exact
# millimetre decimal of its printed inch value.
UNIT = "in"

# Nominal geometry (book ch. 22, pp. 54-55; see build_pd_guide_lock.py for the
# bottom-station height derivation). Drives the part's named equation globals
# and the drawing's coordinate math.
# .89 along +X with holes at .157 and .709 from the left edge so the right-end
# wall meets the .080 target at the printed worst case (machinist review
# ENFORCE, PR #1897). The assembly centres the hole pattern on each lock
# station, so the plate overhangs further on the right.
LOCK_WIDTH = 22.606  # .89, along +X
# R9-59: holes sit on the rail tap row, .140 above the rail's bottom face
# (pd_platen_guide_spec.TAP_Y), which is the bottom rail's outer edge and .150
# below the top rail's. At .155 from the guide-side edge the plate laps .015
# past the bottom rail and .005 past the top rail while keeping the .080 wall
# target at the printed worst case (PR #1897).
HOLE_Y = 3.937  # .155
# .45 along +Y (y = 0 is the guide-side edge). One plate fits both rails (user
# ruling 2026-10-11): lip + .29 rail + bar overlap. With the bar at running
# clearance over the bottom rail (pd_support_bar_spec.BAR_HEIGHT), overlap is
# ~3.9 mm at the top rail and ~2.4 mm at the bottom rail. At .XX, the minimum
# height clears the 0.5 mm retention floor on lifted top plates and the maximum
# clears the latch hook and pivot spacer (build_pd_paper_drive_assembly
# lock-station sweep).
LOCK_HEIGHT = 11.43  # .45
# 2026-10-11 (user): 1/16 in low-carbon steel sheet as supplied. The title
# block names the low-carbon steel family since the supplier's band governs
# (rule 2). Thicker 2.0 mm strip left MHA-PD-VN-60 pan heads too proud for
# the arm plate, and spotfacing left too little wall at the 3.5 mm edge
# holes. Per #290, stock prints 1/16 REF and the registry material spec
# carries the band the lock-station sweep and screw engagement spend.
# Owner ruling 2026-12-19 (#4640): the band is +.005/-.006, so the bought
# 1/16 x 5/8 1018 strip, McMaster 7702N136 (-.006/0, read live 2026-12-19),
# is inside it as supplied; the 1388K196 A36 sheet (+/-.005) still is.
LOCK_THICK = 1.5875  # 1/16, extruded +Z
LOCK_THICK_DEVIATIONS = (0.127, -0.1524)  # (upper, lower): +.005/-.006
LOCK_STOCK_SKU = "7702N136"
# One line: SolidWorks keeps a line-broken above-callout but never prints it
# (draw_pd_transgear_drive_collar; farm run 20261012T002237965Z).
LOCK_STOCK_CALLOUT = "SHEET AS SUPPLIED"
# 2026-10-11 (user): rounded plan corners matching the ch22 back photo
# (page001_img01; at 3.60 px/mm platen scale, 269.64 mm = 970 px, corner arcs
# span ~6.3 px, R ~1.75 mm upper bound). R 5/64, printed as the LIMIT pair
# R.0625-.0938, the owned Haas 09-0241 gauge's 1/16 and 3/32 leaves (delegated
# ruling 2026-12-21, R52 option B after the owner's 2026-12-20 ask to fit the
# Haas gauge, #4171/#2144: no .XX band can be read end to end on 1/64 leaves);
# since R is smaller than every hole's edge offset, each hole sits outside its
# corner's R x R square and edge distances measure to straight edges.
CORNER_R = 1.984375  # 5/64
CORNER_R_LIMITS = (1.5875, 2.38252)  # .0625 .. .0938
# Screw-hole layout matching guide pitch: two stations at x +/-.276 about the
# hole pattern's centre on the rail tap row. R9-49: 1/8 DRILL (.125) over #4-40
# major absorbs transfer error (pd_vn_guide_lock_screw_spec.LOCK_SET_OFFSET).
HOLE_XY = ((3.9878, HOLE_Y), (18.0086, HOLE_Y))  # .157, .709
# Plate-frame x of the hole pattern's centre (aligned to the lock station;
# plate centre sits right of it).
HOLE_PATTERN_X = (HOLE_XY[0][0] + HOLE_XY[1][0]) / 2.0
HOLE_SPEC = HoleSpec("drilled_fractional", "1/8")
HOLE_LOCATION_PLACES = 3
# Holes are transferred from MHA-PD-11 lock-screw taps at assembly: place plate
# on rail with guide-side edge lapping datum B, strike through taps with #4-40
# transfer screws, and drill at marks (delegated ruling 2026-11-07 (Main), no
# precedent; owner review #2144; pending owner confirmation). Coordinates print
# at title-block .XXX with no GD&T frame (drawing-guidelines.md rule 5).
# - HOLE_PLACEMENT_BAND (.XXX row): hand placement error from plate edges per
#   axis; charged by ligaments, corner-radius check, and set-plate edge reach.
# - HOLE_TRANSFER_BAND (per axis): transfer-screw and drill error relative to
#   actual tap axis; charged by hole-over-screw fit and set window (each hole
#   follows its tap, independent of the taps' own Ø.008 position).
HOLE_PLACEMENT_BAND = max(
    abs(deviation)
    for xy in HOLE_XY
    for value in xy
    for deviation in printed_deviations(value, HOLE_LOCATION_PLACES, unit=UNIT)
)
HOLE_TRANSFER_BAND = 0.0254  # .001
# MHA-PD-00 checks struck marks from plate edges (.155 guide-side, .157 / .709
# left) to this band before drilling so finished holes stay inside
# HOLE_PLACEMENT_BAND.
TRANSFER_MARK_BAND = HOLE_PLACEMENT_BAND - HOLE_TRANSFER_BAND

# Marked-dimension contract: feature -> parametric dimension names shown on the
# print. build_pd_guide_lock marks these; draw_pd_guide_lock keeps their union
# across per-view keep maps. Screw-hole size prints as a native hole callout;
# placement coordinates from the plate corner print here (both share Hole1Y).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "LockProfile": {"Width", "Height"},
    "Lock": {"Depth"},
    "ScrewHoles": {"Hole1X", "Hole2X", "Hole1Y"},
    "Corners": {"CornerR"},
}
HOLE_LOCATION_DIMENSIONS = DRAWING_DIMENSIONS["ScrewHoles"]

# Printed decimal places used by the paper-drive lock-station sweep
# (drawing-guidelines.md rule 17). Depth prints 1/16 REF (model carries 4
# places, .0625; the supplier band LOCK_THICK_DEVIATIONS governs). Height prints .XX
# to keep bar overlap (_assert_lock_retention) and latch-hook/spacer clearance.
# Width prints .XX so right-end wall stays above target (.X +/-.1 would drop
# below target) and skew overhang stays bounded
# (pd_vn_guide_lock_screw_spec.CORNER_OVERHANG_MAX). CornerR prints its
# CORNER_R_LIMITS at .XXXX (4X); their upper keeps the corner arcs clear of
# the holes.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "LockProfile": {"Width": 2, "Height": 2},
    "Lock": {"Depth": 4},
    "ScrewHoles": {name: HOLE_LOCATION_PLACES for name in HOLE_LOCATION_DIMENSIONS},
    "Corners": {"CornerR": 4},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if DRAWING_PRECISION.keys() != DRAWING_DIMENSIONS.keys() or any(
    set(DRAWING_PRECISION[feature]) != names
    for feature, names in DRAWING_DIMENSIONS.items()
):
    raise AssertionError("every marked guide-lock dimension needs authored places")

# Edge ligaments of the screw holes at the printed worst case: the largest
# drilled hole, its placement band (the .XXX row the transferred holes keep
# from the plate's edges), and the plate's printed outline bands. The holes
# locate from the plate's corner (x from the left edge, y from the
# guide-side edge), so the right and far ligaments also spend the outline's.
# Finished, each also pays the title block's outside edge break and the
# hole's mouth break (Codjiflo, #2124): the guide-side and left walls land
# between the .060 floor and the .080 target, the delegated minor ruling
# RV-01 in pd-guide-lock.yaml, and the sheet states the least (rule 20).
_HOLE_R_MAX = (blind_cut_dia_mm(HOLE_SPEC) + drilled_oversize_mm(unit=UNIT)) / 2.0
_WIDTH_MIN = (
    LOCK_WIDTH
    + printed_deviations(
        LOCK_WIDTH, DRAWING_PRECISION["LockProfile"]["Width"], unit=UNIT
    )[0]
)
_HEIGHT_MIN = (
    LOCK_HEIGHT
    + printed_deviations(
        LOCK_HEIGHT, DRAWING_PRECISION["LockProfile"]["Height"], unit=UNIT
    )[0]
)
HOLE_LIGAMENTS_WORST: dict[str, float] = {
    "guide-side edge": min(y for _, y in HOLE_XY) - HOLE_PLACEMENT_BAND - _HOLE_R_MAX,
    "far edge": _HEIGHT_MIN
    - max(y for _, y in HOLE_XY)
    - HOLE_PLACEMENT_BAND
    - _HOLE_R_MAX,
    "left edge": min(x for x, _ in HOLE_XY) - HOLE_PLACEMENT_BAND - _HOLE_R_MAX,
    "right edge": _WIDTH_MIN
    - max(x for x, _ in HOLE_XY)
    - HOLE_PLACEMENT_BAND
    - _HOLE_R_MAX,
}
_EDGE_BREAK = max(edge_break_radius_mm(unit=UNIT), edge_break_chamfer_mm(unit=UNIT))
HOLE_LIGAMENTS_FINISHED = {
    edge: ligament - 2.0 * _EDGE_BREAK
    for edge, ligament in HOLE_LIGAMENTS_WORST.items()
}
if min(HOLE_LIGAMENTS_FINISHED.values()) < WALL_FLOOR_MM - 1e-9:
    raise AssertionError(
        f"guide-lock screw-hole ligaments {HOLE_LIGAMENTS_FINISHED} under {WALL_FLOOR_MM}"
    )
_HOLE_WALL_IN = (
    math.floor(round(min(HOLE_LIGAMENTS_FINISHED.values()) / 25.4, 4) * 1000) / 1000
)
HOLE_WALL_TEXT = f"WALL {_HOLE_WALL_IN:.3f}".replace(" 0.", " .") + " MIN TO EDGES"

# The rounded corners must not reach the holes: with each hole centre (at its
# printed worst case, from the nearest edges at their printed worst case)
# outside its corner's R x R square at the largest printed radius, the
# nearest boundary to every hole is a straight edge, so the ligaments above
# hold unchanged.
_CORNER_R_MAX = CORNER_R_LIMITS[1]
_HOLE_EDGE_OFFSETS_MIN = (
    min(x for x, _ in HOLE_XY) - HOLE_PLACEMENT_BAND,
    _WIDTH_MIN - max(x for x, _ in HOLE_XY) - HOLE_PLACEMENT_BAND,
)
if min(_HOLE_EDGE_OFFSETS_MIN) <= _CORNER_R_MAX:
    raise AssertionError(
        f"guide-lock corner radius {_CORNER_R_MAX} reaches a screw hole "
        f"(edge offsets {_HOLE_EDGE_OFFSETS_MIN})"
    )

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 2:1"

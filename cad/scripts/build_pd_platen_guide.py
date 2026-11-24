r"""Reproduction script: platen top guide rail (book ch. 22, pp. 54-55).

The top of the two black guide rails screwed across the FULL width of the
platen back, above the bright wear band where the support bar slides -- the
platen HANGS on the bar by it; the bottom rail is MHA-PD-27
(build_pd_platen_bottom_guide.py, #2410). It is fastened by a row of 5 screws
whose heads show on the platen front (ch22 front photo; counterbored flush so
the paper lies flat, shanks threading into the rail) and carries 2 lock
plates (build_pd_guide_lock.py) that bridge behind the bar so the platen cannot
fall off. 10 deep so the lock plates clear the 9-deep bar.

Layout: length along +X, height along +Y from the origin corner, depth
extruded -Z so native Front looks directly at the hole-entry face. The
assembly seats local z 0 on the platen back and rotates the part 180 about Y
to preserve the machine-space rail envelope. Five #4-40 guide-screw receivers
tapped THROUGH from the front face (R9-64) and four lock-screw receivers
tapped THROUGH from the rear face at the two proportional lock stations
(R9-48).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_platen_guide.py
"""

from __future__ import annotations

import math
import sys

from _appearance import PANEL_BLACK, apply_color, apply_material
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _inch_wall_limits import WALL_FLOOR_MM
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import SketchDims, add_line_chain, ensure_fully_defined
from _sketch_chains import define_rectilinear_chain
from _com import _early_bound
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_tolerances import _set_tolerance_precision
from _fit_deviations import deviations
from _hole_spec import THREAD_MAJOR_MM, blind_cut_dia_mm
from _holes import wizard_holes
from _part_pmi import author_part_pmi
from _printed_tolerance import (
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_deviations,
)
from sh_vn_brass_fillister_screw_spec import SHANK_LEN as FILLISTER_SHANK_LEN
from pd_vn_guide_lock_screw_spec import SHANK_LEN as LOCK_SCREW_SHANK_LEN
from pd_vn_guide_lock_screw_spec import TAP_MOUTH_BREAK, TIP_REACH_MAX
from pd_platen_spec import CBORE_DEPTH as PLATEN_CBORE_DEPTH, PLATE_THICKNESS
from pd_platen_spec import GUIDE_HOLE_X, PLATE_WIDTH
from pd_guide_lock_spec import HOLE_XY as LOCK_HOLE_XY, LOCK_THICK
from pd_platen_guide_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    GUIDE_DEPTH_BAND,
    GUIDE_DEPTH_PLACES,
    GUIDE_HEIGHT,
    GUIDE_HEIGHT_PLACES,
    LOCK_GAP_FIT,
    LOCK_TAP_SPEC,
    SURFACE_FINISHES,
    TAPPED_HOLE_SPEC,
    TAP_STATION_BAND,
    TAP_Y,
    TAP_Y_BAND,
    UNIT,
)
from pd_support_bar_spec import BAR_DEPTH_MAX, BAR_DEPTH_MIN

PART_NAME = "pd-platen-guide"
MATERIAL = "Plain Carbon Steel"

# The rail runs the platen's full width and its front taps sit on the
# platen's guide holes: both are the platen's (pd_platen_spec; the width is
# _recording_geometry's, so it keeps its millimetres and prints 10.62).
GUIDE_LENGTH = PLATE_WIDTH
# .383 deep, past the bar's back face by the lock gap MHA-PD-00 step 7 checks
# (owner ruling 2026-11-28, audit part 2 question C4 option B;
# pd_platen_guide_spec.GUIDE_DEPTH_BAND).
GUIDE_DEPTH = 9.7282  # .383
# The fastening screws' stations (the platen's guide holes); the two lock
# stations, 30% and 70% across, are the second and fourth, inboard of the
# east column clamp.
SCREW_STATION_X = GUIDE_HOLE_X
LOCK_STATION_X = (SCREW_STATION_X[1], SCREW_STATION_X[3])
LOCK_SCREW_DX = 7.0104  # .276: 2 screws per lock flank its centre
if abs(LOCK_HOLE_XY[1][0] - LOCK_HOLE_XY[0][0] - 2.0 * LOCK_SCREW_DX) > 1e-9:
    raise AssertionError("MHA-PD-12 guide-lock hole pitch is not the guide's tap pitch")

HOLE_X = tuple(s + d for s in LOCK_STATION_X for d in (-LOCK_SCREW_DX, LOCK_SCREW_DX))

# The front row receives the ten guide screws (MHA-PD-VN-52 fillisters) after each
# shank passes through the platen material left below its stock-head
# counterbore; the rear row receives the eight lock screws (MHA-PD-VN-60 slotted
# pan heads, rulings R9-31, R9-48) after each shank passes through a 1/16
# sheet lock plate. Both are #4-40 tapped through (R9-64, R9-48), the tips
# stopping inside the rail.
GUIDE_SCREW_PASSAGE = PLATE_THICKNESS - PLATEN_CBORE_DEPTH
# The stock 1/4 in shank (length band +0) is the screw's reach into the rail:
# all of it engages full thread.
GUIDE_SCREW_THREAD_ENGAGEMENT = FILLISTER_SHANK_LEN - GUIDE_SCREW_PASSAGE

LOCK_SCREW_PASSAGE = LOCK_THICK
LOCK_SCREW_THREAD_ENGAGEMENT = LOCK_SCREW_SHANK_LEN - LOCK_SCREW_PASSAGE
if TAPPED_HOLE_SPEC.end != "through_all" or TAPPED_HOLE_SPEC.overrides_mm:
    raise AssertionError("platen-guide front receivers must be tapped through")
_MIN_OPPOSED_RECEIVER_C2C = min(
    abs(lock_x - guide_x) for lock_x in HOLE_X for guide_x in SCREW_STATION_X
)
_GUIDE_DEPTH_DEV = printed_deviations(
    GUIDE_DEPTH, GUIDE_DEPTH_PLACES, deviations(GUIDE_DEPTH_BAND), unit=UNIT
)
# The rail's shallowest back, under the locks too: no seat is milled (owner
# rulings 2026-11-24 and 2026-11-28, audit part 2 question C4). The front taps
# at the lock stations exit there.
LOCK_SEAT_DEPTH_MIN = GUIDE_DEPTH + _GUIDE_DEPTH_DEV[0]
# R9-48: the longest lock screw under the thinnest plate stops this far inside
# the rail's platen-mating face at the shallowest seat.
LOCK_SCREW_TIP_INSIDE_MIN = LOCK_SEAT_DEPTH_MIN - TIP_REACH_MAX
# R9-64: the guide screw's tip stops this far inside the rail's rear face at
# the shallowest seat. With the receiver tapped through, that face is the far
# end of the hole, so this is the screw's clearance to it (the assembly's
# bottom-clearance check reads it under that name).
GUIDE_SCREW_TIP_INSIDE_MIN = LOCK_SEAT_DEPTH_MIN - GUIDE_SCREW_THREAD_ENGAGEMENT
GUIDE_SCREW_BOTTOM_CLEARANCE = GUIDE_SCREW_TIP_INSIDE_MIN
# Each row's through taps exit the opposite face beside the other row's taps:
# the least wall between the two thread majors, each station at its printed
# .XXX band (owner ruling 2026-11-08) and with its mouth broken at the title
# block's row. Both rows share one .140 row, so only the stations close them.
LOCK_TAP_EXIT_WALL_MIN = (
    _MIN_OPPOSED_RECEIVER_C2C
    - 2.0 * TAP_STATION_BAND
    - THREAD_MAJOR_MM[LOCK_TAP_SPEC.size]
    - 2.0 * TAP_MOUTH_BREAK
)
RECEIVER_WALL_FLOOR = WALL_FLOOR_MM
# Owner ruling 2026-11-01 (B2): each tap row's wall to the bottom and top
# faces at the height's printed minimum, the tap's major at the row's
# .140 ±.005, the shop's drilled-hole location row (integration review
# 20261109T062834910Z; no fit route on noncritical taps).
# The finished worst case also pays the title block's outside edge break and
# the tap's mouth break (Codjiflo, #2124): .079 unbroken, .059 finished, .001
# under the .060 floor. For this pattern only, RV-01 in pd-platen-guide.yaml
# accepts .059: Delegated ruling 2026-11-09 (Main), pending owner
# confirmation; owner review #2144 item 2.3. The sheet states it
# (TAP_EDGE_WALL_TEXT, rule 20). The floor stays WALL_FLOOR_MM everywhere else.
_HEIGHT_DEV = printed_deviations(GUIDE_HEIGHT, GUIDE_HEIGHT_PLACES, unit=UNIT)
_TAP_REACH = THREAD_MAJOR_MM[TAPPED_HOLE_SPEC.size] / 2.0 + TAP_Y_BAND
_EDGE_BREAK = max(edge_break_radius_mm(unit=UNIT), edge_break_chamfer_mm(unit=UNIT))
TAP_EDGE_WALL_MIN = (
    min(TAP_Y - _TAP_REACH, GUIDE_HEIGHT + _HEIGHT_DEV[0] - TAP_Y - _TAP_REACH)
    - _EDGE_BREAK
    - TAP_MOUTH_BREAK
)
TAP_EDGE_WALL_ACCEPTED = 0.059 * 25.4  # RV-01, this tap pattern only
# THREAD_MAJOR_MM rounds the #4-40's .1120 major up to 2.845 (2.8448), so the
# .059 walls land 0.0001 under 1.4986 in millimetres.
if TAP_EDGE_WALL_MIN < TAP_EDGE_WALL_ACCEPTED - 0.0005:
    raise AssertionError(
        f"MHA-PD-11 platen guide tap wall {TAP_EDGE_WALL_MIN:.4f} < "
        f"{TAP_EDGE_WALL_ACCEPTED:.4f} (RV-01)"
    )
# Printed on the tap pattern's note, floored to .001 in (after absorbing the
# major's 0.0001 rounding).
_TAP_EDGE_WALL_IN = math.floor(round(TAP_EDGE_WALL_MIN / 25.4, 4) * 1000) / 1000
TAP_EDGE_WALL_TEXT = f"WALL {_TAP_EDGE_WALL_IN:.3f}".replace(" 0.", " .") + (
    " MIN, TAPS TO EDGES"
)

if min(GUIDE_SCREW_THREAD_ENGAGEMENT, LOCK_SCREW_THREAD_ENGAGEMENT) <= 0.0:
    raise AssertionError("platen-guide screw stack has no #4-40 thread engagement")
if GUIDE_SCREW_TIP_INSIDE_MIN <= 0.0:
    raise AssertionError(
        "MHA-PD-VN-52 guide screw tip in the MHA-PD-11 platen guide: stands "
        f"{-GUIDE_SCREW_TIP_INSIDE_MIN:.3f} out of the rear face"
    )
if LOCK_SCREW_TIP_INSIDE_MIN <= 0.0:
    raise AssertionError(
        "MHA-PD-VN-60 guide-lock screw tip in the MHA-PD-11 platen guide: stands "
        f"{-LOCK_SCREW_TIP_INSIDE_MIN:.3f} out of the platen-mating face"
    )
if LOCK_TAP_EXIT_WALL_MIN < RECEIVER_WALL_FLOOR:
    raise AssertionError(
        "MHA-PD-11 platen guide through tap beside the other row's tap: wall "
        f"{LOCK_TAP_EXIT_WALL_MIN:.3f} < {RECEIVER_WALL_FLOOR}"
    )
# Owner ruling 2026-11-28, audit part 2 question C4 option B: the as-made lock
# gap, the rail's depth less the bar's, lies inside step 7's leaf check on every
# rail and bar the two sheets allow (.005 to .012 against .004 and .013), so no
# seat is ever milled.
_AS_MADE_LOCK_GAP = (
    GUIDE_DEPTH + _GUIDE_DEPTH_DEV[0] - BAR_DEPTH_MAX,
    GUIDE_DEPTH + _GUIDE_DEPTH_DEV[1] - BAR_DEPTH_MIN,
)
if not LOCK_GAP_FIT[0] < _AS_MADE_LOCK_GAP[0] <= _AS_MADE_LOCK_GAP[1] < LOCK_GAP_FIT[1]:
    raise AssertionError(
        "MHA-PD-11 platen guide on the support bar: as-made lock gap "
        f"{_AS_MADE_LOCK_GAP[0]:.3f}..{_AS_MADE_LOCK_GAP[1]:.3f} outside the leaf "
        f"check {LOCK_GAP_FIT[0]:.3f}..{LOCK_GAP_FIT[1]:.3f}"
    )

# 1:2 (machinist review round 4: at 1:4 the black-oxide bar read as a dark
# sliver); the sheet places the isometric at this scale.
ISOMETRIC_VIEW_SCALE = (1, 2)
ISOMETRIC_VIEW_NOTE = (
    f"ISOMETRIC VIEW SCALE {ISOMETRIC_VIEW_SCALE[0]}:{ISOMETRIC_VIEW_SCALE[1]}"
)

_TOL_LIMIT = 3  # swTolType_e.swTolLIMIT


def _apply_drawing_properties(adapter) -> None:
    apply_drawing_properties(
        adapter, PART_NAME, {"Isometric View Note": ISOMETRIC_VIEW_NOTE}
    )


def _depth_limits(adapter) -> None:
    """The depth's one-sided band as native LIMITs (.40/.39): bilateral, its
    zero upper deviation printed ".00" with no sign (machinist review round
    4); the limits say the same with nothing to misread
    (build_pd_transgear_removable._plate_limits)."""
    label = "Depth@Guide"
    display, dimension = _named_dimension(adapter, "Guide", "Depth")
    lower, upper = deviations(GUIDE_DEPTH_BAND)
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = _TOL_LIMIT
    if tolerance.SetValues(lower / 1000.0, upper / 1000.0) is not True:
        raise RuntimeError(f"{label}: LIMIT deviations were rejected")
    if (
        int(tolerance.Type) != _TOL_LIMIT
        or abs(float(tolerance.GetMinValue()) - lower / 1000.0) > 1e-12
        or abs(float(tolerance.GetMaxValue()) - upper / 1000.0) > 1e-12
    ):
        raise RuntimeError(f"{label}: LIMIT tolerance readback changed")
    _set_tolerance_precision(
        display,
        (lower, upper),
        display_unit=UNIT,
        label=label,
        places=GUIDE_DEPTH_PLACES,
    )


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations). mm suffix load-bearing (INCH document;
    # the equation manager reads bare numbers in document units).
    set_global(adapter, "GuideLength", f"{GUIDE_LENGTH}mm")
    set_global(adapter, "GuideHeight", f"{GUIDE_HEIGHT}mm")
    set_global(adapter, "GuideDepth", f"{GUIDE_DEPTH}mm")
    # Both hole families are native #4-40 taps (front bottoming, rear through);
    # their diameters come from the ANSI-inch table rather than
    # equation-driven sketch dimensions.

    drive_jobs: list[tuple[str, str]] = []

    # Rail outline: corner-at-origin rectangle, length along X, height along Y.
    outline = SketchDims()
    check("create_sketch outline", adapter.create_sketch("Front"))
    rect = [
        (0.0, 0.0),
        (GUIDE_LENGTH, 0.0),
        (GUIDE_LENGTH, GUIDE_HEIGHT),
        (0.0, GUIDE_HEIGHT),
    ]
    lines = add_line_chain(adapter, rect)
    define_rectilinear_chain(
        adapter,
        lines,
        rect,
        label="guide outline",
        dims=outline,
        names=["Length", "Height"],
        drives=['"GuideLength"', '"GuideHeight"'],
    )
    ensure_fully_defined(adapter, "guide outline")
    check("exit_sketch outline", adapter.exit_sketch())
    name_last_feature(adapter, "GuideProfile")
    drive_jobs += outline.apply(adapter, "GuideProfile")
    check(
        "extrude guide",
        adapter.create_extrusion(
            ExtrusionParameters(depth=GUIDE_DEPTH, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "Guide")
    depth_dim = name_dimensions(adapter, "Guide", ["Depth"])
    drive_jobs += [(depth_dim[0], '"GuideDepth"')]
    v_rail = GUIDE_LENGTH * GUIDE_HEIGHT * GUIDE_DEPTH
    volume_check(adapter, "guide rail", v_rail, 0.005 * v_rail)

    # Lock-screw receivers: ONE native Hole Wizard #4-40 tapped THROUGH
    # feature (4 points) from the guide's REAR face (local z=-10, outward
    # normal -Z). The stock 9.525-mm shanks pass through the 1/16 lock plates
    # and stop inside the rail (R9-48).
    lock_spec = LOCK_TAP_SPEC
    wizard_holes(
        adapter,
        lock_spec,
        [[x, TAP_Y, -GUIDE_DEPTH] for x in HOLE_X],
        (0.0, 0.0, -1.0),
        f"lock-screw tapped receivers ({lock_spec.size})",
        name="LockHoles",
    )
    v_holes = (
        len(HOLE_X) * math.pi * (blind_cut_dia_mm(lock_spec) / 2.0) ** 2 * GUIDE_DEPTH
    )
    volume_check(
        adapter, "guide with lock receivers", v_rail - v_holes, 0.05 * v_holes
    )

    # Fastening-screw receivers: ONE native Hole Wizard #4-40 tapped THROUGH
    # feature (5 points) from the front face (R9-64). The deeper stock-head
    # counterbore leaves 1.0822 mm of platen passage, so the 6.35-mm shank
    # engages 5.2678 mm of full thread and stops inside the rail.
    screw_spec = TAPPED_HOLE_SPEC
    wizard_holes(
        adapter,
        screw_spec,
        [[x, TAP_Y, 0.0] for x in SCREW_STATION_X],
        (0.0, 0.0, 1.0),
        f"fastening-screw tapped receivers ({screw_spec.size})",
        name="ScrewHoles",
    )
    v_screws = (
        len(SCREW_STATION_X)
        * math.pi
        * (blind_cut_dia_mm(screw_spec) / 2.0) ** 2
        * GUIDE_DEPTH
    )
    v_final = v_rail - v_holes - v_screws
    volume_check(
        adapter, "guide with screw receivers", v_final, 0.05 * (v_holes + v_screws)
    )

    # Deferred drive equations, then re-check neutrality (each evaluates to the
    # as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven guide (equations neutral)", v_final, 0.02 * v_holes
    )

    # The depth's one-sided band is the paper-drive lock-station sweep's
    # (pd_platen_guide_spec), native on the model so the sheet prints it; every
    # printed dimension's places are authored here too (drawing-simplicity-policy.md `How the repository implements the guidelines`).
    _depth_limits(adapter)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, PANEL_BLACK)
    report_mass_properties(adapter)
    _apply_drawing_properties(adapter)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

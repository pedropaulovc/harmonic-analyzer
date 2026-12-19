r"""Reproduction script: platen support bar (book ch. 21/22, pp. 50-55, 62-63).

THE bar the platen rides on (book p.62 caption, singular): one rectangular
steel bar clamped across the two front columns by the two-piece column
clamps (build_sh_column_clamp_front.py and build_sh_column_clamp_back.py), carrying the hanging platen
(guides + locks on the platen back) and, on its own back face, the ch. 23
transgear hanger (pivot screw MHA-PD-VN-57) and the latch hook (MHA-PD-14).
Cross-section 1.00 tall x 9.5 deep (it fills the platen's guide channel to a
running clearance over the bottom rail; ``pd_support_bar_spec.BAR_HEIGHT``
carries the photo chain), from 3/8 x 1 CF flat with only its top (slide) edge
skimmed (owner ruling 2026-11-20, #2421); 17.8 in long so the ends run ~29
past each column (ch30 p002). The clamp line and hanger row keep their machine
heights under the top edge, so they stand below the bar's centre line.
The part builds in inch document units and its sheet prints decimal inch
(#290); the section and stations keep their millimetre interfaces.

Holes (all along local Z, the machine front-back axis):
* 4x clamp screws flanking each column (x +-197 -+ 17.5): round counterbores
  (a 5/16 end mill's plunge) on the east column (END A, -X), which locate the
  bar, and counterbored
  slots along the bar on the west one, which take up the column pitch (owner
  ruling 2026-10-15, option A). The screw heads sit sub-flush in the BAR's
  front face so the refitted platen can slide across the east clamp, and
  thread into the back clamp arc.
* the hanger's #8-32 blind pivot tap and the latch hook's two #4-40 base-screw
  through taps, all entering the back face (``pd_support_bar_spec``).

The hanger holes make the bar x-ASYMMETRIC, so it is authored MACHINE-
handed and placed on its exact machine transform.

Layout: bar axis along X, origin at the bar centre; height along Y,
depth along Z (front face local z -4.5, back face +4.5; named plane
``BackFace``). Dimensions: ``pd_support_bar_spec``.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_support_bar.py
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass

from _appearance import apply_material
from _check import check
from _com import _bind, _com_invoke, _early_bound
from _dimensions import (
    _feature_display_dimensions,
    drive_dimension,
    name_dimensions,
    set_global,
)
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_tolerances import set_dimension_bilateral_tolerance
from _document_units import apply_package_model_units
from _feature_tree import _feature_by_name, name_last_feature
from _part_pmi import author_part_pmi
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_reference_sketches,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _sketch_rectangle import define_centered_rectangle
from _external_thread_limits import THREAD_MAJOR_MIN_2A_MM
from _hole_spec import THREAD_MAJOR_MM, HoleSpec, blind_cut_dia_mm
from _holes import wizard_holes
from _visibility import blank_reference_geometry
from _drawing_prefix import set_dimension_prefix
import _telemetry
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_band_mm,
    printed_deviations,
)
from sh_column_clamp_fit import BACK_EAR_WANDER, BORE_DIAMETRAL_CLEARANCE
from sh_column_clamp_fit import EAR_DRILL_WANDER_DEG
from sh_column_clamp_fit import EAR_HEIGHT_BAND as BACK_ARC_TAP_HEIGHT_BAND
from sh_column_clamp_fit import EAR_STATION_BAND as BACK_ARC_TAP_STATION_BAND
from sh_vn_clamp_screw_spec import HEAD_DIA as CLAMP_HEAD_DIA
from sh_vn_clamp_screw_spec import HEAD_H as CLAMP_HEAD_H
from sh_vn_clamp_screw_spec import SHANK_DIA as CLAMP_SCREW_MAJOR
from cone_land_key import seat_lift_mm
from _column_clamp_interface import BAR_DEPTH
from frame_column_stations import COLUMN_X  # frame column line (frame assembly)
from pd_support_bar_spec import (
    BACK_FACE_Z,
    BAR_DEPTH_LIMITS,
    BAR_DEPTH_MAX,
    BAR_DEPTH_PLACES,
    BAR_HEIGHT,
    BAR_HEIGHT_PLACES,
    BRACKET_TAP_CSK_DIA,
    BRACKET_TAP_SPEC,
    BRACKET_TAP_X,
    CLAMP_TAP_Y,
    HANGER_TAP_Y,
    PIVOT_TAP_CSK_DIA,
    PIVOT_TAP_DRILL_DIA,
    PIVOT_TAP_X,
    UNIT,
)
from pd_support_bar_drawing_spec import (
    CLAMP_CENTRELINE_OVERRUN,
    CLAMP_EAST_HEIGHT_NAME,
    CLAMP_CBORE_CORNER_R_MAX,
    CLAMP_CBORE_DIA_LIMITS,
    CLAMP_CBORE_DIA_PLACES,
    CLAMP_HOLE_CALLOUT_PLACES,
    CLAMP_POSITION_PLACES,
    CLAMP_SLOT_CBORE_CORNER_R_MAX,
    CLAMP_SLOT_CBORE_WIDTH_LIMITS,
    CLAMP_SLOT_CBORE_WIDTH_PLACES,
    CLAMP_SLOT_PLACES,
    CLAMP_SLOT_WIDTH_PLACES,
    CLAMP_STATION_NAMES,
    DIMENSION_PREFIXES,
    DRAWING_DIMENSIONS,
    HANGER_HEIGHT_X,
    HANGER_STATION_NAMES,
    ISOMETRIC_VIEW_NOTE,
    SHEET_PRECISION,
    SURFACE_FINISHES,
    TAP_CENTRELINE_OVERRUN,
)

PART_NAME = "pd-support-bar"
MATERIAL = "Plain Carbon Steel"

# 17.8: ends at x +-226.06, ~29 past each Ø25.4 column (ch30 p002). An
# unmated overall length, so it prints .X.
BAR_LENGTH = 452.12  # 17.8

# The clamp-screw spacing (the MHA-SH-02 back-arc taps) is the clamps', so it
# keeps its millimetres and the stations print rounded.
CLAMP_SCREW_DX = 17.5006  # clamp screws flank each column (.689 clamp ear stations)
# The stock 90280A201 #8-32 clamp screws pass through #8 clearance holes.
# Their .156 heads sit below the bar front: the right-shifted platen
# travels across the east clamp line, so proud heads would block its slide.
# The depth prints at .XX
# (pd_support_bar_drawing_spec.CLAMP_CBORE_DEPTH_PLACES) and the title block's
# ±.01 still leaves the head about .024 under the face at the shallowest: a
# clearance needs only a minimum, so the nominal moves, not the band (Main
# ruling on the r4 machinist over-specification). The round counterbores are
# Ø.320 +.010/0, a 5/16 end mill's plunge and a .004 orbit (owner ruling 2026-11-29 (Pedro), reopening #2422,
# superseding #2422's Ø.3125 plunge; pd_support_bar_drawing_spec.
# CLAMP_CBORE_DIA_LIMITS): their head clearance is clamp_round_head_clearance
# below.
CLAMP_CBORE_DIA = 8.128  # .320
CLAMP_CBORE_DEPTH = 4.826  # .19
CLAMP_HEAD_RECESS = CLAMP_CBORE_DEPTH - CLAMP_HEAD_H  # .034
CLAMP_THROUGH_HOLE_SPEC = HoleSpec("clearance", "#8")
CLAMP_HOLE_DIA = blind_cut_dia_mm(CLAMP_THROUGH_HOLE_SPEC)
CLAMP_HOLE_SPEC = HoleSpec(
    "counterbore_fillister",
    CLAMP_THROUGH_HOLE_SPEC.size,
    overrides_mm={
        "HoleDiameter": CLAMP_HOLE_DIA,
        "CounterBoreDiameter": CLAMP_CBORE_DIA,
        "CounterBoreDepth": CLAMP_CBORE_DEPTH,
    },
)

CLAMP_HOLE_X = tuple(
    s * (COLUMN_X + d) for s in (-1.0, 1.0) for d in (-CLAMP_SCREW_DX, CLAMP_SCREW_DX)
)

# --- Print rows (pd_support_bar_drawing_spec) ---------------------------------
# The hanger holes on the back face: stations from the left end, the row's
# height from the TOP face, which carries the platen's top rail.
LEFT_END_X = -BAR_LENGTH / 2.0
HANGER_ROW_HEIGHT = BAR_HEIGHT / 2.0 - HANGER_TAP_Y
HANGER_STATIONS = tuple(x - LEFT_END_X for x in (PIVOT_TAP_X, *BRACKET_TAP_X))
# The clamp holes on the front face: stations from the same (left, x = -226)
# end as the hanger row, so one end is the datum on both faces, and the
# height from the top face, its rise on the +X end.
CLAMP_ROW_START_X = LEFT_END_X
CLAMP_ROW_HEIGHT = BAR_HEIGHT / 2.0 - CLAMP_TAP_Y
CLAMP_ROW_X = tuple(sorted(CLAMP_HOLE_X))
CLAMP_STATIONS = tuple(x - CLAMP_ROW_START_X for x in CLAMP_ROW_X)

# The clamp holes' position band: a fixed-fastener stack, as the latch hook's
# on this bar's own taps. Each #8-32 screw stands in its MHA-SH-02 back-arc
# tap, which the clamp pair holds to ±BACK_ARC_TAP_STATION_BAND along the bar
# and ±BACK_ARC_TAP_HEIGHT_BAND in height (sh_column_clamp_fit), and passes
# the bar's #8 clearance hole, whose least size (DRILLED HOLES minus 0) clears
# the basic major by CLAMP_HOLE_FLOAT. A coordinate ±band is a diametral zone of
# 2·√2·band (the rounding to the printed places included), and the bar's
# zone plus the tap's must stay inside the float. The row height and
# stations print .XXX with no band of their own: the title block's ±.005
# holds the stack (delegated ruling 2026-11-07, FoPdFab2 Q2, as on the MHA-MG
# wheel bar; the ±.007 it replaces was the widest .XXX band that fit). The
# .XX row's ±.01 would need more than the whole float.
CLAMP_HOLE_FLOAT = CLAMP_HOLE_DIA - CLAMP_SCREW_MAJOR
BACK_ARC_TAP_ZONE = 2.0 * math.hypot(
    BACK_ARC_TAP_STATION_BAND, BACK_ARC_TAP_HEIGHT_BAND
)


def clamp_position_zone(band: float) -> float:
    """Diametral zone a ±``band`` print of the clamp row gives a hole centre:
    twice its farthest printed corner off the model, over every station."""

    def reach(value: float) -> float:
        deviations = printed_deviations(
            value, CLAMP_POSITION_PLACES, (-band, band), unit=UNIT
        )
        return max(abs(d) for d in deviations)

    return 2.0 * max(
        math.hypot(reach(station), reach(CLAMP_ROW_HEIGHT))
        for station in CLAMP_STATIONS
    )


CLAMP_POSITION_BAND = printed_band_mm(CLAMP_POSITION_PLACES, unit=UNIT)
if clamp_position_zone(CLAMP_POSITION_BAND) + BACK_ARC_TAP_ZONE > CLAMP_HOLE_FLOAT:
    raise AssertionError(
        "MHA-SH-VN-53 screws in the MHA-SH-02 taps through the support bar: the "
        f".XXX title-block clamp-hole position over-runs the {CLAMP_HOLE_FLOAT:.4f} "
        "float"
    )
# Drill wander on the screw line (#1988): the MHA-SH-02 back-arc tap's own
# (sh_column_clamp_fit.BACK_EAR_WANDER) and this bar's through hole's over its
# thickest bar (.375 as supplied, #1563), at the same 0.3 deg, added to both
# position zones' worst corner, run past the hole's radial float. Owner ruling
# 2026-11-20 (Pedro), #1988, "Follow recommendations unless noted otherwise";
# the recommendation accepted: "Accept the ~0.046 shortfall as ruled,
# consistent with RV-02 (0.053) on the clamp front screw line; the worst case
# needs every wander term to stack against the band limits." With the
# stations' rounding to the printed .001 charged (clamp_position_zone) it was
# 0.0500; owner ruling 2026-12-18 (Pedro) re-capped it at 0.060 when the
# MHA-SH-02 back grew to the front's .685 and its tap's wander with it
# (+0.0093): 0.0594 now; it may not grow. The MHA-MG-08 wheel bar's identical screw line is
# held in test_mg_wheel_bar_drawing.
CLAMP_BAR_HOLE_WANDER = BAR_DEPTH_MAX * math.tan(math.radians(EAR_DRILL_WANDER_DEG))
CLAMP_SCREW_LINE_DEMAND = (
    clamp_position_zone(CLAMP_POSITION_BAND) / 2.0
    + BACK_ARC_TAP_ZONE / 2.0
    + BACK_EAR_WANDER
    + CLAMP_BAR_HOLE_WANDER
)
CLAMP_SCREW_LINE_SHORTFALL = CLAMP_SCREW_LINE_DEMAND - CLAMP_HOLE_FLOAT / 2.0
CLAMP_SCREW_LINE_SHORTFALL_RULED = 0.060
if not 0.0 < round(CLAMP_SCREW_LINE_SHORTFALL, 3) <= CLAMP_SCREW_LINE_SHORTFALL_RULED:
    raise AssertionError(
        f"clamp screw-line shortfall {CLAMP_SCREW_LINE_SHORTFALL:.4f} is not the "
        f"owner-ruled (0, {CLAMP_SCREW_LINE_SHORTFALL_RULED}]"
    )

# --- West clamp slots: owner ruling 2026-10-15, option A (PR #1471 r3) -------
# The bar spans the two columns, whose pitch is not the bar's: the top frame
# prints its socket pitch at .XX (fr_top_frame_spec "socket horizontal
# pitch") and the harmonic base's hole table each socket's X at .XX
# (draw_fr_harmonic_base), so at the bar the pitch may stand one .XX band
# off, or two. The round holes' along-bar float takes up neither, so the west
# pair (+X) are slots along the bar and the east pair (END A, -X) stay round
# and locate it. Rule 19 makes slots and fit-up a last resort; the owner chose
# them after seeing that no loose-band geometry closes the span: a looser
# round Ø5.41 holds the ±0.51 top-frame pitch by only 0.141 and fails the
# ±1.02 base-socket pitch, and transfer-drilling the bar off its columns
# makes each bar fit only its own frame. The fit-up this relies on: all four
# screws enter loose, the bar settles on the east pair at its height, then all
# four tighten.
COLUMN_PITCH_PLACES = 2
COLUMN_PITCH_DEVIATIONS = {
    "top frame socket pitch": printed_band_mm(COLUMN_PITCH_PLACES),
    "base socket coordinates": 2.0 * printed_band_mm(COLUMN_PITCH_PLACES),
}
CLAMP_ROUND_X = tuple(x for x in CLAMP_HOLE_X if x < 0.0)
CLAMP_SLOT_X = tuple(x for x in CLAMP_HOLE_X if x > 0.0)
# Each slot is the round hole's width run CLAMP_SLOT_TRAVEL each way along the
# bar, under a counterbore run as far and as deep: the east pair's screw,
# head seat and floor. The slot counterbore stays Ø.335 -.005/+.010, a 5/16
# end mill stepped over (#2422, and the owner ruling 2026-11-29 (Pedro), reopening #2422, changed the round
# counterbores only).
CLAMP_SLOT_RUN = 2.9972  # .118, straight sides, end centre to end centre
CLAMP_SLOT_TRAVEL = CLAMP_SLOT_RUN / 2.0
CLAMP_SLOT_WIDTH = CLAMP_HOLE_DIA
CLAMP_SLOT_CBORE_WIDTH = 8.509  # .335
CLAMP_SLOT_CBORE_RUN = CLAMP_SLOT_RUN
# The round holes print under the title block's DRILLED HOLES row; the milled
# slot carries the same limits on its own width.
DRILLED_HOLE_LIMITS = (0.0, drilled_oversize_mm(unit=UNIT))
CLAMP_SLOT_WIDTH_LIMITS = DRILLED_HOLE_LIMITS
# Each column clamp may stand off its column by half the bore's widest
# diametral clearance (sh_column_clamp_fit), the two clamps independently.
COLUMN_CLAMP_SHIFT = BORE_DIAMETRAL_CLEARANCE[1] / 2.0


def _printed_limits(
    value: float, places: int, limits: tuple[float, float] | None = None
) -> tuple[float, float]:
    lower, upper = printed_deviations(value, places, limits, unit=UNIT)
    return value + lower, value + upper


def clamp_shank_slack_along() -> float:
    """How far a clamp shank may stand along the bar off a round hole's
    centre (or a slot end's) at the worst height: the least hole's radial
    float less the height misalignment (the bar row's band plus the tap's)."""
    radial = CLAMP_HOLE_FLOAT / 2.0
    height = CLAMP_POSITION_BAND + BACK_ARC_TAP_HEIGHT_BAND
    return math.sqrt(radial**2 - height**2)


def clamp_east_pair_margin() -> float:
    """Along-bar slack left between the two round (east) holes: both screws
    stand in one clamp, so only the two bar stations' bands and the two taps'
    station bands open their spacing."""
    demand = 2.0 * (CLAMP_POSITION_BAND + BACK_ARC_TAP_STATION_BAND)
    return 2.0 * clamp_shank_slack_along() - demand


def clamp_slot_closure_margin(pitch_deviation: float) -> float:
    """Along-bar slack left between an east (round) and a west (slotted)
    screw when the columns stand ``pitch_deviation`` off the bar's pitch: the
    shortest slot's travel each way plus both shanks' slack, less the pitch
    error and every band between the two screws (both bar stations, both
    clamps' tap stations, both clamps' shift on their columns). The two west
    screws share the slots, so they close whenever each east-west pair does."""
    shortest_run, _ = _printed_limits(CLAMP_SLOT_RUN, CLAMP_SLOT_PLACES)
    capacity = shortest_run / 2.0 + 2.0 * clamp_shank_slack_along()
    demand = pitch_deviation + 2.0 * (
        CLAMP_POSITION_BAND + BACK_ARC_TAP_STATION_BAND + COLUMN_CLAMP_SHIFT
    )
    return capacity - demand


# The clamp screw's thread (McMaster 90280A201, #8-32 UNC-2A). The slack and
# closure stacks above take the shank at its basic major, the least float;
# a head pushed toward a wall or a hole's edge takes the shank at its class
# 2A minimum major, the most (owner ruling 2026-11-29 (Pedro), counterbore
# floors with the head pushed to the wall).
CLAMP_SCREW_THREAD = "#8-32"
if abs(THREAD_MAJOR_MM[CLAMP_SCREW_THREAD] - CLAMP_SCREW_MAJOR) > 1e-3:
    raise AssertionError("MHA-SH-VN-53's shank is not the #8-32 basic major")
CLAMP_SCREW_MAJOR_MIN = THREAD_MAJOR_MIN_2A_MM[CLAMP_SCREW_THREAD]


def clamp_head_bearing(widest_hole: float) -> float:
    """Least overlap of a clamp-screw head past the edge of a hole (or slot
    side) ``widest_hole`` across onto its counterbore floor: the shank pushed
    its full float across the hole, the head's far edge left nearest the
    hole's edge."""
    float_across = (widest_hole - CLAMP_SCREW_MAJOR_MIN) / 2.0
    return CLAMP_HEAD_DIA / 2.0 - widest_hole / 2.0 - float_across


def clamp_slot_head_clearance() -> float:
    """Least gap from a clamp-screw head to its slot counterbore's wall: the
    head centred anywhere the shank reaches in the widest, longest slot,
    against the narrowest, shortest counterbore. The slot and its counterbore
    are milled about the same centre; this gap is what their co-location
    error may spend."""
    _, widest = _printed_limits(
        CLAMP_SLOT_WIDTH, CLAMP_SLOT_WIDTH_PLACES, CLAMP_SLOT_WIDTH_LIMITS
    )
    _, longest_run = _printed_limits(CLAMP_SLOT_RUN, CLAMP_SLOT_PLACES)
    shortest_cbore_run, _ = _printed_limits(CLAMP_SLOT_CBORE_RUN, CLAMP_SLOT_PLACES)
    narrowest_cbore, _ = _printed_limits(
        CLAMP_SLOT_CBORE_WIDTH,
        CLAMP_SLOT_CBORE_WIDTH_PLACES,
        CLAMP_SLOT_CBORE_WIDTH_LIMITS,
    )
    float_across = (widest - CLAMP_SCREW_MAJOR_MIN) / 2.0
    overrun = max(0.0, (longest_run - shortest_cbore_run) / 2.0)
    return narrowest_cbore / 2.0 - (CLAMP_HEAD_DIA / 2.0 + float_across + overrun)


def clamp_round_head_clearance() -> float:
    """Least gap from a clamp-screw head to its round counterbore's wall: the
    shank pushed its full float across the widest hole, against the narrowest
    counterbore (Ø.320 +.010/0, owner ruling 2026-11-29 (Pedro), reopening #2422). The hole and its counterbore are one
    Hole Wizard feature, cut about one centre; this gap is what their
    co-location error may spend."""
    _, widest = _printed_limits(
        CLAMP_HOLE_DIA, CLAMP_HOLE_CALLOUT_PLACES, DRILLED_HOLE_LIMITS
    )
    narrowest_cbore, _ = _printed_limits(
        CLAMP_CBORE_DIA, CLAMP_CBORE_DIA_PLACES, CLAMP_CBORE_DIA_LIMITS
    )
    float_across = (widest - CLAMP_SCREW_MAJOR_MIN) / 2.0
    return narrowest_cbore / 2.0 - (CLAMP_HEAD_DIA / 2.0 + float_across)


# The head's least bearing beside a slot is held to the round counterbores'
# own worst case (the same screw over the same DRILLED HOLES #8 clearance).
CLAMP_HEAD_BEARING_MIN = clamp_head_bearing(
    _printed_limits(CLAMP_HOLE_DIA, CLAMP_HOLE_CALLOUT_PLACES, DRILLED_HOLE_LIMITS)[1]
)
if clamp_east_pair_margin() < 0.0:
    raise AssertionError(
        "MHA-SH-VN-53 screws in one MHA-SH-02 clamp: the round east holes' "
        f"spacing over-runs their float by {-clamp_east_pair_margin():.3f}"
    )
if clamp_slot_closure_margin(max(COLUMN_PITCH_DEVIATIONS.values())) < 0.0:
    raise AssertionError(
        "MHA-SH-VN-53 screws in the two MHA-SH-02 clamps: the west slots do not "
        "take up the worst column pitch "
        f"({max(COLUMN_PITCH_DEVIATIONS.values()):.2f})"
    )
if (
    clamp_head_bearing(
        _printed_limits(
            CLAMP_SLOT_WIDTH, CLAMP_SLOT_WIDTH_PLACES, CLAMP_SLOT_WIDTH_LIMITS
        )[1]
    )
    < CLAMP_HEAD_BEARING_MIN
):
    raise AssertionError("MHA-SH-VN-53 heads bear less beside a slot than a round hole")
if clamp_slot_head_clearance() < 0.0:
    raise AssertionError(
        "MHA-SH-VN-53 heads reach past the slot counterbores' walls by "
        f"{-clamp_slot_head_clearance():.3f}"
    )
if clamp_round_head_clearance() < 0.0:
    raise AssertionError(
        "MHA-SH-VN-53 heads reach past the round counterbores' walls by "
        f"{-clamp_round_head_clearance():.3f}"
    )
# The counterbores' floor corners (owner audit 2026-11-29, inside-corner
# seats): the stock head has no catalogue edge break (worst case 0), so the
# corner's fillet lifts its rim wherever the head, pushed its full float
# toward the narrowest wall, stands inside the corner's radius
# (pd_support_bar_drawing_spec prints each limit, R.005, the end mills' own
# square corners). With the shank at its 2A minimum major the head stands
# .0035 off both walls, .0015 inside R.005, and the fillet lifts its rim
# .0002. Owner ruling 2026-11-29 (Pedro), counterbore floors with the head
# pushed to the wall: "PD-07: no change (already pushed basis)", the .0002
# from the 2A major tolerance taken as it stands. The check holds the lift
# under the .001 the shop reads (tolerance-policy.md "Checks in spec modules
# and tests"): a lift the shop can read reopens the ruling.
CLAMP_CORNER_MARGIN_MIN = 0.0254  # .001
CLAMP_ROUND_CORNER_HEAD_LIFT = seat_lift_mm(
    CLAMP_CBORE_CORNER_R_MAX, 0.0, clamp_round_head_clearance()
)
CLAMP_SLOT_CORNER_HEAD_LIFT = seat_lift_mm(
    CLAMP_SLOT_CBORE_CORNER_R_MAX, 0.0, clamp_slot_head_clearance()
)
if CLAMP_ROUND_CORNER_HEAD_LIFT >= CLAMP_CORNER_MARGIN_MIN - 1e-9:
    raise AssertionError(
        "MHA-SH-VN-53 heads ride the round counterbores' floor corners: "
        f"lift {CLAMP_ROUND_CORNER_HEAD_LIFT:.4f} at R{CLAMP_CBORE_CORNER_R_MAX}"
    )
if CLAMP_SLOT_CORNER_HEAD_LIFT >= CLAMP_CORNER_MARGIN_MIN - 1e-9:
    raise AssertionError(
        "MHA-SH-VN-53 heads ride the slot counterbores' floor corners: "
        f"lift {CLAMP_SLOT_CORNER_HEAD_LIFT:.4f} at R{CLAMP_SLOT_CBORE_CORNER_R_MAX}"
    )


def clamp_floor_land(narrowest_cbore: float, widest_hole: float, corner_r: float) -> float:
    """Flat counterbore floor left across a hole (or slot) for the head to
    bear on: from the hole's mouth at its widest with the title block's
    break out to where the largest floor corner leaves the narrowest
    counterbore's floor."""
    mouth_break = max(edge_break_chamfer_mm(unit=UNIT), edge_break_radius_mm(unit=UNIT))
    return narrowest_cbore / 2.0 - corner_r - (widest_hole / 2.0 + mouth_break)


CLAMP_ROUND_FLOOR_LAND_MIN = clamp_floor_land(
    _printed_limits(CLAMP_CBORE_DIA, CLAMP_CBORE_DIA_PLACES, CLAMP_CBORE_DIA_LIMITS)[0],
    _printed_limits(CLAMP_HOLE_DIA, CLAMP_HOLE_CALLOUT_PLACES, DRILLED_HOLE_LIMITS)[1],
    CLAMP_CBORE_CORNER_R_MAX,
)
CLAMP_SLOT_FLOOR_LAND_MIN = clamp_floor_land(
    _printed_limits(
        CLAMP_SLOT_CBORE_WIDTH, CLAMP_SLOT_CBORE_WIDTH_PLACES, CLAMP_SLOT_CBORE_WIDTH_LIMITS
    )[0],
    _printed_limits(CLAMP_SLOT_WIDTH, CLAMP_SLOT_WIDTH_PLACES, CLAMP_SLOT_WIDTH_LIMITS)[1],
    CLAMP_SLOT_CBORE_CORNER_R_MAX,
)
if min(CLAMP_ROUND_FLOOR_LAND_MIN, CLAMP_SLOT_FLOOR_LAND_MIN) < 0.0254 - 1e-9:
    raise AssertionError("no flat counterbore floor is left under an MHA-SH-VN-53 head")


def _band_round_counterbores(adapter) -> None:
    """Put the round counterbores' Ø.320 +.010/0 (owner ruling 2026-11-29 (Pedro), reopening #2422,
    superseding #2422's Ø.3125; CLAMP_CBORE_DIA_LIMITS) on the ClampHoles Hole Wizard feature's
    counterbore-diameter dimension IN THE PART, so the sheet's native callout
    displays the model's band (as _holes._tolerance_hole_diameter does for a
    hole's own Ø); the drawing sets only its places. The dimension is found
    by its value, the one Ø on the feature equal to CLAMP_CBORE_DIA, and the
    band is read back."""
    feature = _feature_by_name(adapter, "ClampHoles")
    matches = []
    seen = []
    for display in _feature_display_dimensions(feature):
        raw = _com_invoke(display, "IDisplayDimension", "GetDimension2", 0)
        value = float(_com_invoke(raw, "IDimension", "SystemValue")) * 1000.0
        seen.append((str(_com_invoke(raw, "IDimension", "FullName")), value))
        if abs(value - CLAMP_CBORE_DIA) < 1e-4:
            matches.append(_bind(raw, "IDimension"))
    if len(matches) != 1:
        raise RuntimeError(
            f"ClampHoles: {len(matches)} dimensions read the counterbore Ø "
            f"{CLAMP_CBORE_DIA} mm, not 1; dimensions {seen!r}"
        )
    lower, upper = CLAMP_CBORE_DIA_LIMITS
    tolerance = _early_bound(matches[0].Tolerance, "IDimensionTolerance")
    tolerance.Type = 2  # swTolType_e.swTolBILAT
    if not tolerance.SetValues(lower / 1000.0, upper / 1000.0):
        raise RuntimeError(
            f"ClampHoles counterbore Ø: SetValues rejected {lower}/{upper} mm"
        )
    if (
        int(tolerance.Type) != 2
        or abs(float(tolerance.GetMinValue()) * 1000.0 - lower) > 1e-6
        or abs(float(tolerance.GetMaxValue()) * 1000.0 - upper) > 1e-6
    ):
        raise RuntimeError("ClampHoles counterbore Ø: band did not persist")
    _telemetry.info(
        f"ClampHoles counterbore Ø {matches[0].FullName}: band {lower}/{upper} mm"
    )


REFERENCE_SKETCHES = (
    "HangerRowReference",
    "ClampRowReference",
    "CountersinkReference",
)

# The rows' equations. Every row hole stands at a fixed offset from the bar
# centre (the Hole Wizard points, the pivot circle's undriven PivotTapX/Y),
# while the bar's ends and top face follow the BarLength/BarHeight globals.
# A station from the left end is therefore half the length plus the hole's
# x, and a row's height from the top face is half the height less the hole's
# y. With those equations, a Tools > Equations edit of either global keeps
# every reference row on its real holes.
BAR_HALF_LENGTH_EQUATION = '"BarLength" / 2'
BAR_HALF_HEIGHT_EQUATION = '"BarHeight" / 2'


@dataclass(frozen=True)
class ReferenceRow:
    """One hole row's hidden reference sketch: its feature name, the prefix of
    its anchor dimensions, its height dimension's name, the holes' model y,
    each hole's (station dimension name, model x), and the row's drawn
    centrelines as (start x, end x) runs along the bar (``ROW_CENTRELINES``).
    The height reads off the last run's end: a rise on the +X end's edge when
    the run reaches it, else a point under a stub on the top face. Every
    other run carrying holes names its own height (``run_heights``, read off
    a stub over its end the same way), so no run's holes are left without a
    height (round 7 review blocker: the round pair's run had none)."""

    feature: str
    prefix: str
    height_name: str
    row_y: float
    holes: tuple[tuple[str, float], ...]
    runs: tuple[tuple[float, float], ...]
    run_heights: tuple[str, ...] = ()


# The rows' drawn centrelines (pd_support_bar_drawing_spec.HANGER_HEIGHT_X and
# the overruns): the taps' one run from just short of the pivot to where the
# .571 reads off it; the clamp holes' east run from END A past the round pair,
# its own .551 reading off its end (CLAMP_EAST_HEIGHT_NAME), and their west run
# from short of the slots to the +X end, where the other .551 reads off it.
_CLAMP_EAST = tuple(x for x in CLAMP_ROW_X if x < 0.0)
_CLAMP_WEST = tuple(x for x in CLAMP_ROW_X if x > 0.0)
HANGER_ROW = ReferenceRow(
    "HangerRowReference",
    "Hanger",
    "HangerRowHeight",
    HANGER_TAP_Y,
    tuple(zip(HANGER_STATION_NAMES, (PIVOT_TAP_X, *BRACKET_TAP_X), strict=True)),
    ((PIVOT_TAP_X - TAP_CENTRELINE_OVERRUN, HANGER_HEIGHT_X),),
)
CLAMP_ROW = ReferenceRow(
    "ClampRowReference",
    "Clamp",
    "ClampRowHeight",
    CLAMP_TAP_Y,
    tuple(zip(CLAMP_STATION_NAMES, CLAMP_ROW_X, strict=True)),
    (
        (LEFT_END_X, max(_CLAMP_EAST) + CLAMP_CENTRELINE_OVERRUN),
        (min(_CLAMP_WEST) - CLAMP_CENTRELINE_OVERRUN, BAR_LENGTH / 2.0),
    ),
    (CLAMP_EAST_HEIGHT_NAME,),
)
ROW_CENTRELINES = (HANGER_ROW, CLAMP_ROW)


def _run_holes(row: ReferenceRow, run: tuple[float, float]) -> list[tuple[str, float]]:
    return [(name, x) for name, x in row.holes if run[0] < x < run[1]]


# Rule 26: every hole on exactly one of its row's runs, inside the bar, and
# no stretch of the bar under two rows' runs (round 4 machinist review: one
# line through both rows read as one row).
for _row in ROW_CENTRELINES:
    if sorted(n for run in _row.runs for n, _ in _run_holes(_row, run)) != sorted(
        n for n, _ in _row.holes
    ):
        raise AssertionError(f"{_row.feature}: a hole is on no centreline run, or on two")
    if not all(LEFT_END_X <= a < b <= BAR_LENGTH / 2.0 for a, b in _row.runs):
        raise AssertionError(f"{_row.feature}: a centreline run leaves the bar")
    if len(_row.run_heights) != len(_row.runs) - 1:
        raise AssertionError(f"{_row.feature}: a run carries holes but no height")
for _a in HANGER_ROW.runs:
    for _b in CLAMP_ROW.runs:
        if _a[0] < _b[1] and _b[0] < _a[1]:
            raise AssertionError(
                f"the tap and clamp rows' centrelines share the bar over {_a} and {_b}"
            )



def _plus_mm(equation: str, offset_mm: float) -> str:
    """``equation`` plus a fixed millimetre offset. The suffix is load-bearing:
    the part is an INCH document, whose equations read bare numbers in inches."""
    if offset_mm == 0.0:
        return equation
    sign = "+" if offset_mm > 0.0 else "-"
    return f"{equation} {sign} {abs(offset_mm):.10g}mm"


def row_equations(row: ReferenceRow) -> dict[str, str]:
    """The row's height and stations by dimension name, each as the equation
    that keeps it on the row's holes when BarLength or BarHeight changes."""
    return {
        row.height_name: _plus_mm(BAR_HALF_HEIGHT_EQUATION, -row.row_y),
        **{name: _plus_mm(BAR_HALF_LENGTH_EQUATION, x) for name, x in row.holes},
    }


def _as_construction(adapter, entity_id: str, label: str) -> None:
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{label} did not take the construction flag")


# The bar's front face as a plane, for the west clamp slots' sketches.
FRONT_FACE_PLANE = "FrontFace"


def _sketch_uvw(
    adapter, model_mm: tuple[float, float, float]
) -> tuple[float, float, float]:
    """``model_mm`` in the active sketch's own ``(u, v, w)`` mm, ``w`` off its
    plane (``ModelToSketchTransform``; build_dt_cone_pivot_post_tl_bond_cradle's
    reader)."""
    from solidworks_mcp.adapters.com_variant import double_array

    sketch = _early_bound(adapter.currentModel.SketchManager.ActiveSketch, "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    point = _early_bound(
        utility.CreatePoint(double_array([v / 1000.0 for v in model_mm])), "IMathPoint"
    )
    moved = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
    u, v, w = (float(c) * 1000.0 for c in moved.ArrayData)
    return u, v, w


def stadium_area(width: float, run: float) -> float:
    """A slot's area: ``width`` across, its straight sides ``run`` long."""
    return width * run + math.pi * (width / 2.0) ** 2


def _stadium_points(
    centre: tuple[float, float], *, along_u: bool, half_run: float, half_width: float
) -> tuple[tuple[float, float], ...]:
    """One slot's stadium in sketch ``(u, v)``, counter-clockwise, as
    build_fr_top_frame.slot_stadium_points draws it (copied: importing that
    build would key this part on the top frame's recipe). Returns ``(p1, p2,
    p3, p4, centre_b, centre_a)``: side a runs p1 -> p2, end b arcs about
    centre_b from p2 to p3, side b runs p3 -> p4 and end a arcs about
    centre_a from p4 back to p1. The slot runs along sketch u when
    ``along_u``, else along v."""
    u0, v0 = centre

    def at(du: float, dv: float) -> tuple[float, float]:
        return (u0 + du, v0 + dv) if along_u else (u0 - dv, v0 + du)

    return (
        at(-half_run, -half_width),
        at(half_run, -half_width),
        at(half_run, half_width),
        at(-half_run, half_width),
        at(half_run, 0.0),
        at(-half_run, 0.0),
    )


def _author_clamp_slot_profile(
    adapter, feature: str, base: str, width: float, run: float
) -> tuple[list[tuple[str, str]], bool]:
    """One closed stadium per west clamp slot on the front face
    (``FRONT_FACE_PLANE``): ``width`` across, its straight sides ``run`` long
    along the bar, centred on the slot's station on the clamp line. The outer
    slot's (the detail's) width and run are ``{base}Width`` and
    ``{base}Travel``; the inner slot's carry the same names numbered 1. An
    offset plane's sketch axes are SOLIDWORKS' choice, so the centres map
    through ``_sketch_uvw``. Returns the sketch's drive jobs and whether its
    normal points out of the front face (-Z): a cut runs opposite the sketch
    normal unless reversed (build_fr_top_frame's slip holes and slots)."""
    front_z = -BAR_DEPTH / 2.0
    check(f"create_sketch {feature}", adapter.create_sketch(FRONT_FACE_PLANE))
    outer = max(CLAMP_SLOT_X)
    u0, v0, w0 = _sketch_uvw(adapter, (outer, CLAMP_TAP_Y, front_z))
    u1, v1, _ = _sketch_uvw(adapter, (outer + 1.0, CLAMP_TAP_Y, front_z))
    du, dv = u1 - u0, v1 - v0
    if abs(abs(du) - 1.0) < 1e-4 and abs(dv) < 1e-4:
        u_is_x = True
    elif abs(abs(dv) - 1.0) < 1e-4 and abs(du) < 1e-4:
        u_is_x = False
    else:
        raise RuntimeError(f"{feature}: sketch axes are not along X/Y ({du:g}, {dv:g})")
    w_out = _sketch_uvw(adapter, (outer, CLAMP_TAP_Y, front_z - 1.0))[2] - w0
    if abs(abs(w_out) - 1.0) > 1e-4:
        raise RuntimeError(f"{feature}: sketch normal is not along Z (w {w_out:g})")
    dims = SketchDims()
    for index, x in enumerate(sorted(CLAMP_SLOT_X, reverse=True)):
        tag = str(index) if index else ""
        where = f"{feature} at x {x:g}"
        u, v, w = _sketch_uvw(adapter, (x, CLAMP_TAP_Y, front_z))
        if abs(w) > 1e-4:
            raise RuntimeError(f"{where} lies {w:g} mm off the sketch plane")
        p1, p2, p3, p4, c_end_b, c_end_a = _stadium_points(
            (u, v), along_u=u_is_x, half_run=run / 2.0, half_width=width / 2.0
        )
        set_sketch_direct_db(adapter, True)
        side_a = check(f"{where} side a", adapter.add_line(*p1, *p2))
        end_b = check(f"{where} end b", adapter.add_arc(*c_end_b, *p2, *p3))
        side_b = check(f"{where} side b", adapter.add_line(*p3, *p4))
        end_a = check(f"{where} end a", adapter.add_arc(*c_end_a, *p4, *p1))
        set_sketch_direct_db(adapter, False)
        for join, a, b in (
            ("side a - end b", f"{side_a}.end", f"{end_b}.start"),
            ("end b - side b", f"{end_b}.end", f"{side_b}.start"),
            ("side b - end a", f"{side_b}.end", f"{end_a}.start"),
            ("end a - side a", f"{end_a}.end", f"{side_a}.start"),
        ):
            check(
                f"{where} {join}",
                adapter.add_sketch_constraint(a, b, "coincident"),
            )
        along = "horizontal" if u_is_x else "vertical"
        for side in (side_a, side_b):
            check(
                f"{where} {side} {along}",
                adapter.add_sketch_constraint(side, None, along),
            )
        # Tangency closes the shape: both ends' radii follow from the sides'
        # spacing, the far side's length from the near side's.
        for a, b in (
            (side_a, end_b),
            (end_b, side_b),
            (side_b, end_a),
            (end_a, side_a),
        ):
            check(
                f"{where} {a} tangent {b}",
                adapter.add_sketch_constraint(a, b, "tangent"),
            )
        # Emission order: the width across the sides, the near side's
        # straight run, then end a's centre anchors (one dimension per
        # off-axis coordinate, anchor_point_to_origin).
        dimension_between(
            adapter,
            f"{side_a}.start",
            f"{side_b}.end",
            "vertical_distance" if u_is_x else "horizontal_distance",
            width,
            f"{where} width",
        )
        dims.record(f"{base}Width{tag}")
        dimension_between(
            adapter,
            f"{side_a}.start",
            f"{side_a}.end",
            "horizontal_distance" if u_is_x else "vertical_distance",
            run,
            f"{where} run",
        )
        dims.record(f"{base}Travel{tag}")
        anchor_point_to_origin(
            adapter, f"{end_a}.center", *c_end_a, f"{where} end a"
        )
        for axis, coordinate in zip("UV", c_end_a):
            if abs(coordinate) >= 1e-9:
                dims.record(f"{base}End{axis}{tag}")
    ensure_fully_defined(adapter, f"{feature} sketch")
    check(f"exit_sketch {feature}", adapter.exit_sketch())
    name_last_feature(adapter, feature)
    return dims.apply(adapter, feature), w_out > 0.0


# The tap row's height reads off a stub on the top face over its run's end:
# a plain line, which prints inside the top edge's stroke.
HEIGHT_STUB_LENGTH = 5.0


def _author_row(adapter, row: ReferenceRow) -> list[tuple[str, str]]:
    """One hole row as model dimensions on a hidden Front-plane sketch (the
    build_mg_wheel_bar BoreRowReference pattern): construction runs on the
    row through its holes only (``row.runs``), so each row draws its own
    centrelines (rule 26), the stations reading from END A and the height
    from the top face. A row whose first run does not start at END A drops a
    plain line down END A's edge to the row, the stations' origin; a row
    whose last run reaches the +X end reads its height off a rise down that
    edge, any other off a stub on the top face over the run's end; every
    other run reads its own height (``row.run_heights``) off a stub over its
    end. Lines on the bar's edges are plain sketch lines, which print inside
    the edges' heavier strokes; as construction geometry their grey dashes
    showed along the end (machinist review round 2). Every dimension is
    driven from the bar globals (``row_equations``) or holds a fixed offset
    from the bar's centre, where the holes stand."""
    feature = row.feature
    rise_x = BAR_LENGTH / 2.0
    row_y = row.row_y
    top_y = BAR_HEIGHT / 2.0
    end_x = row.runs[-1][1]
    on_rise = end_x == rise_x
    equations = row_equations(row)
    dims = SketchDims()
    check(f"create_sketch {feature}", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    drop = None
    if row.runs[0][0] != LEFT_END_X:
        drop = check(
            f"{feature} END A drop",
            adapter.add_line(LEFT_END_X, top_y, LEFT_END_X, row_y),
        )
    if on_rise:
        top = check(f"{feature} rise", adapter.add_line(rise_x, top_y, rise_x, row_y))
    else:
        top = check(
            f"{feature} height stub",
            adapter.add_line(end_x - HEIGHT_STUB_LENGTH, top_y, end_x, top_y),
        )
    early = [
        check(
            f"{feature} run {index} height stub",
            adapter.add_line(x - HEIGHT_STUB_LENGTH, top_y, x, top_y),
        )
        for index, (_x0, x) in enumerate(row.runs[:-1])
    ]
    runs = []
    for index, run in enumerate(row.runs):
        xs = (run[0], *(x for _, x in _run_holes(row, run)), run[1])
        runs.append(
            [
                check(
                    f"{feature} run {index} leg {leg}",
                    adapter.add_line(x0, row_y, x1, row_y),
                )
                for leg, (x0, x1) in enumerate(zip(xs, xs[1:]))
            ]
        )
    set_sketch_direct_db(adapter, False)
    if drop is not None:
        check(
            f"{feature} END A drop vertical",
            adapter.add_sketch_constraint(drop, None, "vertical"),
        )
    check(
        f"{feature} {'rise vertical' if on_rise else 'stub horizontal'}",
        adapter.add_sketch_constraint(
            top, None, "vertical" if on_rise else "horizontal"
        ),
    )
    for index, stub in enumerate(early):
        check(
            f"{feature} run {index} stub horizontal",
            adapter.add_sketch_constraint(stub, None, "horizontal"),
        )
    for index, legs in enumerate(runs):
        for leg_index, leg in enumerate(legs):
            label = f"{feature} run {index} leg {leg_index}"
            _as_construction(adapter, leg, label)
            check(
                f"{label} horizontal",
                adapter.add_sketch_constraint(leg, None, "horizontal"),
            )
        ends = [f"{after}.start" for after in legs[1:]]
        if on_rise and index == len(runs) - 1:
            ends.append(f"{top}.end")
        for leg_index, (leg, end) in enumerate(zip(legs, ends)):
            check(
                f"{feature} run {index} leg {leg_index} chained",
                adapter.add_sketch_constraint(f"{leg}.end", end, "coincident"),
            )

    def stub_height(
        stub: str, run_end: str, x: float, prefix: str, name: str, label: str
    ) -> None:
        """A run's height off the stub on the top face over its end: the stub
        held at its fixed offset from the bar's centre on the top face."""
        anchor_point_to_origin(adapter, f"{stub}.end", x, top_y, label)
        dims.record(f"{prefix}StubX", f"{abs(x):.10g}mm")
        dims.record(f"{prefix}StubY", BAR_HALF_HEIGHT_EQUATION)
        dimension_between(
            adapter,
            f"{stub}.start",
            f"{stub}.end",
            "horizontal_distance",
            HEIGHT_STUB_LENGTH,
            f"{label} length",
        )
        dims.record(f"{prefix}StubLength", f"{HEIGHT_STUB_LENGTH:.10g}mm")
        dimension_between(
            adapter, f"{stub}.end", run_end, "vertical_distance", top_y - row_y, name
        )
        dims.record(name, equations[row.height_name])

    if on_rise:
        anchor_point_to_origin(
            adapter, f"{top}.start", rise_x, top_y, f"{feature} top corner"
        )
        dims.record(f"{row.prefix}RiseX", BAR_HALF_LENGTH_EQUATION)
        dims.record(f"{row.prefix}RiseY", BAR_HALF_HEIGHT_EQUATION)
        dimension_between(
            adapter,
            f"{top}.start",
            f"{top}.end",
            "vertical_distance",
            top_y - row_y,
            f"{feature} height",
        )
        dims.record(row.height_name, equations[row.height_name])
    else:
        stub_height(
            top,
            f"{runs[-1][-1]}.end",
            end_x,
            row.prefix,
            row.height_name,
            f"{feature} height stub",
        )
    for index, (stub, name) in enumerate(zip(early, row.run_heights, strict=True)):
        stub_height(
            stub,
            f"{runs[index][-1]}.end",
            row.runs[index][1],
            f"{row.prefix}Run{index}",
            name,
            f"{feature} run {index} height stub",
        )
    if drop is not None:
        anchor_point_to_origin(
            adapter, f"{drop}.start", LEFT_END_X, top_y, f"{feature} END A corner"
        )
        dims.record(f"{row.prefix}StartX", BAR_HALF_LENGTH_EQUATION)
        dims.record(f"{row.prefix}StartY", BAR_HALF_HEIGHT_EQUATION)
        dimension_between(
            adapter,
            f"{drop}.start",
            f"{drop}.end",
            "vertical_distance",
            top_y - row_y,
            f"{feature} END A drop",
        )
        dims.record(f"{row.prefix}StartDrop", equations[row.height_name])
        start = f"{drop}.end"
    else:
        start = f"{runs[0][0]}.start"
        dimension_between(
            adapter,
            start,
            "origin",
            "horizontal_distance",
            abs(LEFT_END_X),
            f"{feature} end",
        )
        dims.record(f"{row.prefix}StartX", BAR_HALF_LENGTH_EQUATION)
    for index, (run, legs) in enumerate(zip(row.runs, runs, strict=True)):
        if f"{legs[0]}.start" != start:
            dimension_between(
                adapter,
                start,
                f"{legs[0]}.start",
                "horizontal_distance",
                run[0] - LEFT_END_X,
                f"{feature} run {index} start",
            )
            dims.record(
                f"{row.prefix}Run{index}StartX",
                _plus_mm(BAR_HALF_LENGTH_EQUATION, run[0]),
            )
        # Each hole ends one leg; the last leg runs on to the run's end.
        for leg, (name, x) in zip(legs[:-1], _run_holes(row, run), strict=True):
            dimension_between(
                adapter,
                start,
                f"{leg}.end",
                "horizontal_distance",
                x - LEFT_END_X,
                name,
            )
            dims.record(name, equations[name])
        if not (on_rise and index == len(runs) - 1):
            dimension_between(
                adapter,
                start,
                f"{legs[-1]}.end",
                "horizontal_distance",
                run[1] - LEFT_END_X,
                f"{feature} run {index} end",
            )
            dims.record(
                f"{row.prefix}Run{index}EndX",
                _plus_mm(BAR_HALF_LENGTH_EQUATION, run[1]),
            )
    ensure_fully_defined(adapter, f"{feature} sketch")
    check(f"exit_sketch {feature}", adapter.exit_sketch())
    name_last_feature(adapter, feature)
    return dims.apply(adapter, feature)


_TOL_NONE = 0  # swTolType_e.swTolNONE
_TEXT_SUFFIX = 2  # swDimensionTextSuffix
MAX_SUFFIX = " MAX"


def _max_limit(adapter, feature: str, name: str, nominal: float) -> None:
    """A dimension printed as a single MAX limit, "Ø.169 MAX": the model value
    is the limit itself, the limit word an authored suffix
    (pd_transgear_pin_callouts.SEAT_FILLET_SUFFIX); SolidWorks' native
    swTolMAX prints "max." (machinist review round 6)."""
    label = f"{name}@{feature}"
    display, dimension = _named_dimension(adapter, feature, name)
    if not math.isclose(float(dimension.SystemValue), nominal / 1000.0, abs_tol=1e-9):
        raise RuntimeError(
            f"{label}: nominal {float(dimension.SystemValue) * 1000.0:.7f} is not "
            f"the limit {nominal:.7f}"
        )
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = _TOL_NONE
    if int(tolerance.Type) != _TOL_NONE:
        raise RuntimeError(f"{label}: tolerance did not clear")
    display = _early_bound(display, "IDisplayDimension")
    display.SetText(_TEXT_SUFFIX, MAX_SUFFIX)  # void; the readback is the proof
    if str(display.GetText(_TEXT_SUFFIX) or "") != MAX_SUFFIX:
        raise RuntimeError(f"{label}: MAX suffix did not persist")
    _telemetry.success(f"{label}: single MAX limit as text")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations): the section and the length. The
    # mm suffix is load-bearing -- this is an INCH document and the equation
    # manager reads BARE numbers in document units (an unsuffixed 452 = 452 in).
    # (The old ClampHoleDia/BracketHoleDia knobs are gone: the screw holes are
    # now native Hole Wizard features whose diameters come from the ANSI-inch
    # clearance/tap tables, not driven dims.)
    set_global(adapter, "BarHeight", f"{BAR_HEIGHT}mm")
    set_global(adapter, "BarDepth", f"{BAR_DEPTH}mm")
    set_global(adapter, "BarLength", f"{BAR_LENGTH}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Bar profile: width along X = length, height along Y; depth extruded along Z.
    bar = SketchDims()
    check("create_sketch bar", adapter.create_sketch("Front"))
    define_centered_rectangle(
        adapter, BAR_LENGTH / 2.0, BAR_HEIGHT / 2.0, "bar", dims=bar,
        name_width="Length", drive_width='"BarLength"',
        name_depth="Height", drive_depth='"BarHeight"',
    )
    ensure_fully_defined(adapter, "bar sketch")
    check("exit_sketch bar", adapter.exit_sketch())
    name_last_feature(adapter, "BarProfile")
    drive_jobs += bar.apply(adapter, "BarProfile")
    check(
        "extrude bar",
        adapter.create_extrusion(
            ExtrusionParameters(depth=BAR_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Bar")
    name_dimensions(adapter, "Bar", ["Depth"])

    expected = BAR_HEIGHT * BAR_DEPTH * BAR_LENGTH
    volume_check(adapter, "bar", expected, 0.005 * expected)

    # Clamp-screw holes, through along Z on the clamp line (CLAMP_TAP_Y), drilled
    # from the bar FRONT face (local z = -BAR_DEPTH/2, where the clamp-screw heads
    # sit -- ch30 p002), while the bar is still a plain prism: one native Hole
    # Wizard feature, the east column's 2 clamp-screw #8 COUNTERBORES, which
    # locate the bar (the west pair are slots, below).
    front_z = -BAR_DEPTH / 2.0
    clamp_dia = CLAMP_HOLE_DIA
    wizard_holes(
        adapter, CLAMP_HOLE_SPEC,
        [[x, CLAMP_TAP_Y, front_z] for x in CLAMP_ROUND_X],
        (0.0, 0.0, -1.0), "clamp-screw counterbores (#8)", name="ClampHoles",
    )
    v_holes = len(CLAMP_ROUND_X) * (
        math.pi * (clamp_dia / 2.0) ** 2 * BAR_DEPTH
        + math.pi
        * ((CLAMP_CBORE_DIA / 2.0) ** 2 - (clamp_dia / 2.0) ** 2)
        * CLAMP_CBORE_DEPTH
    )
    expected -= v_holes
    volume_check(adapter, "bar with clamp holes", expected, 0.02 * v_holes)

    # The west column's clamp screws pass counterbored slots along the bar,
    # which take up the column pitch (owner ruling 2026-10-15, option A; see
    # CLAMP_SLOT_TRAVEL): the round hole's width through, then the round
    # counterbore's width as deep, each run CLAMP_SLOT_RUN along the bar.
    check(
        f"create_plane {FRONT_FACE_PLANE} (Front Plane, {front_z})",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=front_z
            )
        ),
    )
    name_last_feature(adapter, FRONT_FACE_PLANE)
    slot_jobs, _ = _author_clamp_slot_profile(
        adapter, "ClampSlotProfile", "ClampSlot", CLAMP_SLOT_WIDTH, CLAMP_SLOT_RUN
    )
    drive_jobs += slot_jobs
    # Mid-plane, so either sketch normal cuts: half the total depth each way
    # from the front face, a millimetre past the back face.
    check(
        "cut clamp slots (through)",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=2.0 * (BAR_DEPTH + 1.0), both_directions=True)
        ),
    )
    name_last_feature(adapter, "ClampSlots")
    slot_area = stadium_area(CLAMP_SLOT_WIDTH, CLAMP_SLOT_RUN)
    v_slots = len(CLAMP_SLOT_X) * slot_area * BAR_DEPTH
    expected -= v_slots
    # A cut the wrong way leaves the solid untouched and fails here.
    volume_check(adapter, "bar with clamp slots", expected, 0.01 * v_slots)
    cbore_jobs, normal_out = _author_clamp_slot_profile(
        adapter,
        "ClampSlotCboreProfile",
        "ClampSlotCbore",
        CLAMP_SLOT_CBORE_WIDTH,
        CLAMP_SLOT_CBORE_RUN,
    )
    drive_jobs += cbore_jobs
    check(
        "cut clamp slot counterbores",
        adapter.create_cut_extrude(
            ExtrusionParameters(
                depth=CLAMP_CBORE_DEPTH, reverse_direction=not normal_out
            )
        ),
    )
    name_last_feature(adapter, "ClampSlotCounterbores")
    name_dimensions(adapter, "ClampSlotCounterbores", ["ClampSlotCboreDepth"])
    v_slot_cbores = (
        len(CLAMP_SLOT_X)
        * (stadium_area(CLAMP_SLOT_CBORE_WIDTH, CLAMP_SLOT_CBORE_RUN) - slot_area)
        * CLAMP_CBORE_DEPTH
    )
    expected -= v_slot_cbores
    volume_check(
        adapter, "bar with clamp slot counterbores", expected, 0.01 * v_slot_cbores
    )
    blank_reference_geometry(adapter, ((FRONT_FACE_PLANE, "PLANE"),))

    # Latch hook's base screws: two #4-40 taps THROUGH from the back face (their
    # exits on the front face lie under the platen footprint), then a
    # 90-degree countersink on both mouths of each.
    bracket_dia = blind_cut_dia_mm(BRACKET_TAP_SPEC)
    wizard_holes(
        adapter, BRACKET_TAP_SPEC,
        [[x, HANGER_TAP_Y, BACK_FACE_Z] for x in BRACKET_TAP_X],
        (0.0, 0.0, 1.0),
        f"latch-hook base-screw taps ({BRACKET_TAP_SPEC.size} through)",
        name="BracketTaps",
    )
    r_bracket = bracket_dia / 2.0
    v_bracket = len(BRACKET_TAP_X) * math.pi * r_bracket**2 * BAR_DEPTH
    expected -= v_bracket
    volume_check(adapter, "bar with bracket taps", expected, 0.03 * v_bracket)
    bracket_csk = (BRACKET_TAP_CSK_DIA - bracket_dia) / 2.0
    check(
        "countersink bracket-tap mouths",
        adapter.add_chamfer(
            bracket_csk,
            [
                [x + r_bracket, HANGER_TAP_Y, z_face]
                for x in BRACKET_TAP_X
                for z_face in (-BACK_FACE_Z, BACK_FACE_Z)
            ],
        ),
    )
    name_last_feature(adapter, "BracketTapCountersinks")
    v_bracket_csk = (
        2 * len(BRACKET_TAP_X) * math.pi * bracket_csk**2 * (r_bracket + bracket_csk / 3.0)
    )
    expected -= v_bracket_csk
    volume_check(
        adapter, "bracket-tap countersinks", expected, 0.03 * v_bracket_csk + 0.05
    )

    # Hanger pivot: the #8-32 tap runs THROUGH, so the MHA-PD-VN-57 tip can be
    # faced below the front face. A plain cut from the
    # back face, mid-plane past both faces, keeps the print's own TAP callout
    # on the drill diameter.
    check(
        f"create_plane BackFace (Front Plane, +{BACK_FACE_Z})",
        adapter.create_plane(
            CreatePlaneParameters(mode="offset", base_plane="Front Plane", offset=BACK_FACE_Z)
        ),
    )
    name_last_feature(adapter, "BackFace")
    pivot = SketchDims()
    check("create_sketch pivot tap drill", adapter.create_sketch("BackFace"))
    define_circle(
        adapter,
        PIVOT_TAP_X,
        HANGER_TAP_Y,
        PIVOT_TAP_DRILL_DIA / 2.0,
        "pivot tap drill",
        dims=pivot,
        names=("PivotTapX", "PivotTapY", "PivotTapDrillDia"),
        drives=(None, None, None),
    )
    ensure_fully_defined(adapter, "pivot tap drill sketch")
    check("exit_sketch pivot tap drill", adapter.exit_sketch())
    name_last_feature(adapter, "PivotTapProfile")
    drive_jobs += pivot.apply(adapter, "PivotTapProfile")
    check(
        "cut pivot tap drill (through)",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=2.0 * BAR_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "PivotTap")
    r_pivot = PIVOT_TAP_DRILL_DIA / 2.0
    v_pivot = math.pi * r_pivot**2 * BAR_DEPTH
    expected -= v_pivot
    volume_check(adapter, "bar with pivot tap drill", expected, 0.03 * v_pivot)
    pivot_csk = (PIVOT_TAP_CSK_DIA - PIVOT_TAP_DRILL_DIA) / 2.0
    check(
        "countersink pivot-tap mouths",
        adapter.add_chamfer(
            pivot_csk,
            [
                [PIVOT_TAP_X + r_pivot, HANGER_TAP_Y, z_face]
                for z_face in (-BACK_FACE_Z, BACK_FACE_Z)
            ],
        ),
    )
    name_last_feature(adapter, "PivotTapCountersinks")
    v_pivot_csk = 2 * math.pi * pivot_csk**2 * (r_pivot + pivot_csk / 3.0)
    expected -= v_pivot_csk
    volume_check(
        adapter, "pivot-tap countersinks", expected, 0.03 * v_pivot_csk + 0.05
    )

    # Drawing references, hidden in the part (blank_reference_sketches) and
    # shown per view by the drawing: the countersinks' MAX diameters on the
    # back face, and each hole row's stations and height. The hook pair's
    # circle is on its right-hand hole (BRACKET_TAP_X[1]): its stacked callout
    # stands to the right, so the leader never crosses the other hole
    # (draw_pd_support_bar.FRONT_KEEP).
    countersinks = SketchDims()
    check("create_sketch CountersinkReference", adapter.create_sketch("BackFace"))
    for x, dia, label, names in (
        (
            PIVOT_TAP_X,
            PIVOT_TAP_CSK_DIA,
            "pivot countersink",
            ("PivotCskX", "PivotCskY", "PivotCskDia"),
        ),
        (
            BRACKET_TAP_X[1],
            BRACKET_TAP_CSK_DIA,
            "bracket countersink",
            ("BracketCskX", "BracketCskY", "BracketCskDia"),
        ),
    ):
        define_circle(
            adapter,
            x,
            HANGER_TAP_Y,
            dia / 2.0,
            label,
            dims=countersinks,
            names=names,
            drives=(None, None, None),
        )
    ensure_fully_defined(adapter, "CountersinkReference sketch")
    check("exit_sketch CountersinkReference", adapter.exit_sketch())
    name_last_feature(adapter, "CountersinkReference")
    drive_jobs += countersinks.apply(adapter, "CountersinkReference")
    drive_jobs += _author_row(adapter, HANGER_ROW)
    drive_jobs += _author_row(adapter, CLAMP_ROW)
    blank_reference_geometry(adapter, (("BackFace", "PLANE"),))

    # Apply the deferred drive equations after the model exists, then re-check:
    # every equation evaluates to the value just built, so geometry must not move.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(adapter, "driven bar (equations neutral)", expected, 0.005 * expected)

    # The bottom rail's running clearance under the bar and the MHA-PD-12
    # locks' overlap spend the height's band
    # (pd_support_bar_spec.BAR_HEIGHT_BAND), the title block's .XX row (owner
    # ruling 2026-11-20, #2421), so the height carries it as its places alone:
    # an explicit band would restate the title block (drawing-guidelines rule
    # 2; r4 machinist review). The thickness is the 3/8 CF flat's as supplied,
    # .374 +.001/-.003 (owner ruling 2026-11-21 (Pedro), #1563, option C;
    # pd_support_bar_spec.BAR_DEPTH_LIMITS), authored on the model dimension;
    # the pivot screw's tip window and engagement spend it and the sheet
    # names that stack (rule 4).
    apply_drawing_precision(
        adapter,
        {
            "BarProfile": {"Height": BAR_HEIGHT_PLACES},
            "Bar": {"Depth": BAR_DEPTH_PLACES},
        },
    )
    set_dimension_bilateral_tolerance(
        adapter,
        "Bar",
        "Depth",
        *BAR_DEPTH_LIMITS,
        places=BAR_DEPTH_PLACES,
        display_unit=UNIT,
    )

    # The rest of the print's places, then its bands and limits: the hanger
    # row's height and stations print .XXX alone, under the title block's
    # ±.005 (owner ruling 2026-11-20, #2422; paper_drive_geom and
    # transgear_hanger_joints read pd_support_bar_spec.HOLE_POSITION_BAND, its
    # printed reach), the hook taps' as the drawing's REF
    # (HOOK_TAP_REFERENCE_NAMES); the clamp holes' row and stations print .XXX
    # alone, under the title block's CLAMP_POSITION_BAND; the countersinks
    # their single MAX limits. The bands are millimetres; UNIT prints them in
    # inches.
    apply_drawing_precision(adapter, SHEET_PRECISION)
    _max_limit(adapter, "CountersinkReference", "PivotCskDia", PIVOT_TAP_CSK_DIA)
    _max_limit(adapter, "CountersinkReference", "BracketCskDia", BRACKET_TAP_CSK_DIA)
    # The milled west slots' width carries the drilled holes' limits (it is
    # their float the closure and head checks above spend); both slots share
    # one detail, so their widths print their count.
    set_dimension_bilateral_tolerance(
        adapter,
        "ClampSlotProfile",
        "ClampSlotWidth",
        *CLAMP_SLOT_WIDTH_LIMITS,
        places=CLAMP_SLOT_WIDTH_PLACES,
        display_unit=UNIT,
    )
    set_dimension_bilateral_tolerance(
        adapter,
        "ClampSlotCboreProfile",
        "ClampSlotCboreWidth",
        *CLAMP_SLOT_CBORE_WIDTH_LIMITS,
        places=CLAMP_SLOT_CBORE_WIDTH_PLACES,
        display_unit=UNIT,
    )
    # The round counterbores' Ø carries the 5/16 plunge's +.010/0 on the
    # Hole Wizard feature; the callout displays it (draw_pd_support_bar sets
    # its places).
    _band_round_counterbores(adapter)
    for (feature_name, dimension_name), prefix in DIMENSION_PREFIXES.items():
        set_dimension_prefix(adapter, feature_name, dimension_name, prefix)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    blank_reference_sketches(adapter, REFERENCE_SKETCHES)
    # The platen's slide faces (top edge, front face) carry their roughness
    # on the MODEL as plain annotations; the drawing points at them.
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

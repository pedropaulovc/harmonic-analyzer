r"""MHA-PD-14 latch hook: the printed bands, the walls and the screw-head
clearance they hold, and the sheet's marked dimensions.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure.  Geometry and frame: ``pd_latch_hook_geometry``.

One formed .032 in half-hard (H02) C26000 brass part: a base on the support
bar's back face under two #4-40 screws (MHA-SH-VN-52), a 90 deg ear at its +X
end, and an arm hanging from the ear's lower edge, rolled flatwise to
lie square to the MHA-PD-VN-58 latch pin, with a pin hole and a finger tab.
Latching: pull the tab along +U, the arm flexes flatwise and the strip slides
off the pin; lift the hanger and the pin's crowned end rides up the tab and
the strip until it snaps into the hole.

Process (the sheet's notes): the blank is the flat pattern, used as
supplied with no heat treatment; fit to the bar, clamp the hanger at full
feed mesh, set the arm square on the pin with the strip's far face at its
drawn station, transfer the pin's centre to the strip; remove, drill the
pin hole on the mark, reinstall.  The order of cutting, bending and drilling
is the shop's.

The sheet prints decimal inch (the row's ``drawing_unit: in``); every
length here stays physical millimetres.  How the sheet locates things:

* screw-hole X from the ear's outer face (x = 0), Y from the base's low-Y
  edge (y = 0), at the title block's .XXX row: the MHA-PD-07 bar's taps
  are spotted through these holes at assembly, so the screw stack spends
  no printed position and the row is judged only by the walls and the
  head clearance; the hole callout names the taps the holes serve
  (SCREW_HOLE_MATE).  The callout prints the size under DRILLED HOLES with
  no drill named (a named #30 would print its exact .1285, rule 3; the
  shop's #30 is inside the row).  The X stations print off the grid, the
  rounding counted in the walls;
* the base length at the .XX row: it bounds the far screw hole's -X edge
  wall;
* the width at the .XX row: the ear's +Y edge in the guide-lock sweep (the
  paper-drive assembly's check) and the screw holes' y-edge walls;
* the ear height at .XX and the arm's two strip widths (above and below the
  taper, from the ear's top edge) at .XX on the flat pattern: the pin hole's
  walls and the lock sweep;
* the inside bend radius R.05 at the .XX row (INSIDE_BEND_R_MAX, R.06, the
  screw-head clearance reads); the 90 deg bend at the title block's angular
  row;
* every formed arm bend radius (roll, tab) and the roll start ±FORMED_TOL
  at .XX, the radii to the inside surface, and both formed bend angles
  (32.6 deg roll, 35 deg tab) at the title block's angular row: with the
  flat pattern's developed length they uniquely and non-redundantly close
  the formed profile (6 controlling dimensions for 6 DOF), so the straight's
  length, the tab-end X and the formed overall height print only as
  references (REFERENCE_DIMENSIONS).  The roll start, roll radius and tab
  radius sit off the .XX grid; FORMED_BAND, what the assembly's checks read,
  is the band with that rounding counted, and FAR_FACE_DRIFT_WORST proves
  the straight's worst-case drift at the pin axis stays inside FORMED_BAND;
* the pin hole: size and process only (Ø.128 DRILL THRU / SEE NOTE 2),
  drilled (the title block's DRILLED HOLES row), its centre transferred at
  assembly from the MHA-PD-VN-58 latch pin (note 2; the model keeps it at
  the geometry's nominal), called out by PIN_HOLE_NOTE on the side view,
  where the hole shows its outline (the front view has it edge-on, in hidden
  lines only);
* the flat pattern (a hidden reference sketch beside the side view, under
  its own FLAT PATTERN label): the blank's length across the bend
  and the arm's developed stations of the taper and the full round's
  centre (centre-marked on the sheet), at .XX (developed from the formed
  part, so off the grid; no check reads them), the arm's two strip widths
  (the controlling widths above), and the three bends' centrelines located
  as references (BEND_LINE_DIMENSIONS).
* the formed overall height, the ear's top edge to the full round's tip: a
  reference only, at DRAWING_REFERENCE_PRECISION.

Walls (drawing-guidelines.md rule 17 (walls and webs)) are judged at the
worst case of those bands, with the sheet rounding each printed value to its
places, against the .080 in target, unbroken and again finished (both
in-plane edge breaks charged): the screw holes' walls to the base's edges
finish under the target, over the .060 floor, and the screw-hole callout
states the least (SCREW_HOLE_WALL_TEXT).  The pin hole is drilled on the pin, so
its walls take its model place; where the pin sits on the bar is the
paper-drive assembly's to hold.
"""

from __future__ import annotations

import itertools
import math

from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import (
    angular_band_deg,
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_band_mm,
    printed_deviations,
)
from pd_latch_hook_geometry import (
    ARM_U,
    ARM_W,
    ARM_Z0,
    ARM_Z1,
    BASE_LENGTH,
    BBOX_Y,
    DEV_HOLE,
    DEV_TIP,
    EAR_HEIGHT,
    FAR_FACE_STATION,
    HALF_T,
    INNER_ROLL_R,
    INSIDE_BEND_R,
    LOW_W,
    OUTER_ROLL_START,
    OUTER_TAB_R,
    PIN_HOLE_DIA,
    PIN_HOLE_ZL,
    ROLL_TURN_DEG,
    ROUND_R,
    SCREW_HOLE_DIA,
    SCREW_HOLE_X,
    SCREW_HOLE_Y,
    SHEET_T,
    SHEET_T_PLUS,
    TAB_TURN_DEG,
    WIDTH,
    on_arm,
    to_local,
)
from pd_transgear_arm_geometry import TIP_STATION as ARM_TIP_STATION
from pd_vn_transgear_latch_pin_spec import PROUD as LATCH_PIN_PROUD
from pd_latch_hook_bracket_screw_spec import HEAD_DIA, MAJOR_DIA, MAJOR_DIA_MIN

UNIT = "in"

# --- Printed bands -----------------------------------------------------------
# The title block's DRILLED HOLES row: a drilled hole only grows.
HOLE_GROWTH = drilled_oversize_mm(unit=UNIT)
HOLE_PLACES = 3
# The screws' fit: the MHA-PD-07 bar's #4-40 taps are spotted through these
# holes at assembly (delegated ruling 2026-11-07, Q1: the hook is the
# master), so each tap stands on its hole's axis and the screw stack spends
# no printed position; the smallest drilled hole floats over the basic
# major by CLEARANCE_RADIAL_MIN.  The hook's hole positions then take the
# title block's .XXX row with no explicit band (rule 4: a hole over a tapped
# mate is never located tighter than Ø(H-F)/2); the walls and the head
# clearance are judged at that row.
CLEARANCE_RADIAL_MIN = (SCREW_HOLE_DIA - MAJOR_DIA) / 2.0
if CLEARANCE_RADIAL_MIN <= 0.0:
    raise AssertionError("the MHA-PD-14 screw hole does not clear the #4-40 major")
POSITION_PLACES = 3
POSITION_TOL = printed_band_mm(POSITION_PLACES, unit=UNIT)
WIDTH_PLACES = 2
# The .32 width's title-block band (the assembly's sweep reads it).
WIDTH_TOL = printed_band_mm(WIDTH_PLACES, unit=UNIT)
BASE_LENGTH_PLACES = 2
EAR_HEIGHT_PLACES = 2
ARM_WIDTH_PLACES = 2  # the arm's strip widths, from the ear's top edge
FORMED_TOL = 0.508  # ±.020 printed on every formed arm feature
FORMED_PLACES = 2
# The far face where the pin crosses the strip (the straight's split point,
# build_pd_latch_hook's FAR_FACE_POINT), in the part's Front-plane sketch.
FAR_FACE_POINT = to_local(*on_arm(FAR_FACE_STATION))
# The formed dimensions' model values that carry the printed ±.02 band.
# FaceX and FaceY are omitted from the sheet (Note 2 governs the
# assembly-transferred pin hole); RollAngle (32.6 deg) and TabAngle (35 deg)
# take the title block's ±1 deg angular row on the front view, while the flat
# pattern carries parenthesized reference bend callouts.
FORMED_VALUES = {
    "RollStart": -OUTER_ROLL_START[1],
    "RollR": INNER_ROLL_R,
    "TabR": OUTER_TAB_R,
}
# How far the formed arm may lie off the model: the printed band at the
# worst of the .XX roundings (0.6096, .024; the assembly's checks read it).
FORMED_BAND = max(
    abs(deviation)
    for value in FORMED_VALUES.values()
    for deviation in printed_deviations(
        value, FORMED_PLACES, (-FORMED_TOL, FORMED_TOL), unit=UNIT
    )
)
# The formed profile is uniquely closed (6 controlling dimensions for 6 DOF)
# by RollStart (.67 ±.02), RollR (R3.13 ±.02), RollAngle (32.6° ±1° title
# block), TabR (R.38 ±.02), TabAngle (35° ±1° title block), and the flat
# pattern's developed blank length (DevRoundC 3.53 + full round).  The
# flat-pattern bend callouts print as parenthesized references (DOWN (90°)
# (R.05), DOWN (32.6°) (R3.13), UP (35°) (R.38)); StraightLen ((1.06)),
# TabEndX ((1.13)) and the formed overall height ((3.80)) print as
# references, and FaceX/FaceY are omitted because Note 2 transfers the pin
# hole at assembly.
BEND_TOL_DEG = angular_band_deg(unit=UNIT)  # title block angular band (±1 deg)
ROLL_ANGLE_PLACES = 1  # 32.6° on the front view and flat-pattern bend callout
TAB_ANGLE_PLACES = 0  # 35° on the front view and flat-pattern bend callout
BEND_R_PLACES = 2  # the inside bend radius, the title block's .XX row
ROOT_R_PLACES = 2
ROUND_R_PLACES = 3  # the full round's reference, half the .45 low band
FLAT_PLACES = 2  # the flat pattern's lengths


def _far_face_drift_worst() -> float:
    """Worst-case shift of the straight's far face along ARM_U at the pin axis
    over the printed RollStart, RollR and RollAngle bands."""
    rs_devs = printed_deviations(
        -OUTER_ROLL_START[1], FORMED_PLACES, (-FORMED_TOL, FORMED_TOL), unit=UNIT
    )
    rr_devs = printed_deviations(
        INNER_ROLL_R, FORMED_PLACES, (-FORMED_TOL, FORMED_TOL), unit=UNIT
    )
    deg_printed = round(ROLL_TURN_DEG, ROLL_ANGLE_PLACES)
    deg_devs = (
        deg_printed - BEND_TOL_DEG - ROLL_TURN_DEG,
        deg_printed + BEND_TOL_DEG - ROLL_TURN_DEG,
    )
    u0x, u0y = ARM_U
    worst = 0.0
    for drs, drr, ddeg in itertools.product(rs_devs, rr_devs, deg_devs):
        rs = -OUTER_ROLL_START[1] + drs
        rr = INNER_ROLL_R + drr
        a = math.radians(ROLL_TURN_DEG + ddeg)
        rm = rr + HALF_T
        cx, cy = -HALF_T - rm, -rs
        ux, uy = math.cos(a), -math.sin(a)
        rhs = (rr + SHEET_T) - ((FAR_FACE_POINT[0] - cx) * ux + (FAR_FACE_POINT[1] - cy) * uy)
        worst = max(worst, abs(rhs / (u0x * ux + u0y * uy)))
    return worst


# Worst-case far-face drift along U under RollStart/RollR/RollAngle stays
# inside FORMED_BAND, so downstream assembly checks using FORMED_BAND remain
# conservative.
FAR_FACE_DRIFT_WORST = _far_face_drift_worst()
if FAR_FACE_DRIFT_WORST > FORMED_BAND + 1e-9:
    raise AssertionError(
        f"MHA-PD-14 far-face drift {FAR_FACE_DRIFT_WORST:.3f} under "
        f"RollStart/RollR/RollAngle exceeds FORMED_BAND {FORMED_BAND:.3f}"
    )

WALL_TARGET = WALL_TARGET_MM
WALL_FLOOR = WALL_FLOOR_MM
HEAD_CLEARANCE_FLOOR = 0.2  # screw head rim to the inside bend radius


def _position(value: float) -> tuple[float, float]:
    """(lower, upper) deviation of a printed screw-hole position: the title
    block's .XXX row, the rounding to .XXX included."""
    return printed_deviations(value, POSITION_PLACES, unit=UNIT)


def _row(value: float, places: int) -> tuple[float, float]:
    """(lower, upper) deviation of a title-block dimension from the model."""
    return printed_deviations(value, places, unit=UNIT)


_WIDTH_LOW = printed_deviations(
    WIDTH, WIDTH_PLACES, (-WIDTH_TOL, WIDTH_TOL), unit=UNIT
)[0]
_BASE_LOW = _row(BASE_LENGTH, BASE_LENGTH_PLACES)[0]
# How far the arm's front edge may stand forward (-Z) of the model at the
# printed worst case: the shortest ear less the widest strip, the larger of
# the two strips (the paper-drive assembly's lock sweep reads it).
ARM_FRONT_FORWARD = max(
    _row(width, ARM_WIDTH_PLACES)[1] - _row(EAR_HEIGHT, EAR_HEIGHT_PLACES)[0]
    for width in (ARM_W, LOW_W)
)
_HOLE_GROW = HOLE_GROWTH / 2.0
_SCREW_R = SCREW_HOLE_DIA / 2.0
_PIN_R = PIN_HOLE_DIA / 2.0


def _screw_y_edges() -> tuple[float, float]:
    """Screw holes to the nearer of the base's two y edges."""
    low = SCREW_HOLE_Y - _SCREW_R
    high = WIDTH - SCREW_HOLE_Y - _SCREW_R
    pos_low, pos_high = _position(SCREW_HOLE_Y)
    low_worst = low + pos_low - _HOLE_GROW
    high_worst = high + _WIDTH_LOW - pos_high - _HOLE_GROW
    return min(low, high), min(low_worst, high_worst)


def _screw_x_edge() -> tuple[float, float]:
    """The far screw hole to the base's -X end."""
    x = -SCREW_HOLE_X[0]  # printed distance from the ear's outer face
    nominal = BASE_LENGTH - x - _SCREW_R
    return nominal, nominal + _BASE_LOW - _position(x)[1] - _HOLE_GROW


def _screw_web() -> tuple[float, float]:
    """Web between the two screw holes."""
    far, near = -SCREW_HOLE_X[0], -SCREW_HOLE_X[1]
    nominal = far - near - 2.0 * _SCREW_R
    worst = nominal + _position(far)[0] - _position(near)[1] - 2.0 * _HOLE_GROW
    return nominal, worst


def _pin_front_edge() -> tuple[float, float]:
    """The pin hole to the arm's front edge below the taper."""
    nominal = PIN_HOLE_ZL - _PIN_R - ARM_Z0
    # The front edge is the ear height less the low strip width: rearward
    # (toward the hole) with the tallest ear and the narrowest strip.
    rearward = _row(EAR_HEIGHT, EAR_HEIGHT_PLACES)[1] - _row(LOW_W, ARM_WIDTH_PLACES)[0]
    return nominal, nominal - rearward - _HOLE_GROW


def _pin_rear_edge() -> tuple[float, float]:
    """The pin hole to the arm's rear edge (the ear's top)."""
    nominal = ARM_Z1 - PIN_HOLE_ZL - _PIN_R
    return nominal, nominal + _row(EAR_HEIGHT, EAR_HEIGHT_PLACES)[0] - _HOLE_GROW


if abs(ARM_Z1 - EAR_HEIGHT) > 1e-9:
    raise AssertionError("the arm's rear edge is not the ear's top")

WALLS: dict[str, tuple[float, float]] = {
    "screw holes to the base's y edges": _screw_y_edges(),
    "far screw hole to the base's -X end": _screw_x_edge(),
    "web between the screw holes": _screw_web(),
    "pin hole to the arm's front edge": _pin_front_edge(),
    "pin hole to the arm's rear edge": _pin_rear_edge(),
}
for _name, (_nominal, _worst) in WALLS.items():
    if _worst < WALL_TARGET - 1e-9:
        raise AssertionError(
            f"MHA-PD-14 {_name} wall {_worst:.3f} at the printed worst case is "
            f"under the {WALL_TARGET} target"
        )
# Finished, each wall also pays the title block's in-plane edge break at
# both its edges: the outside edge's and the hole mouth's, or both holes'
# mouths (Codjiflo, #2124; the platen clip's .032 sheet, RV-02 on
# MHA-PD-03).  The screw holes' walls to the base's edges land at the .060
# floor (RV-01; the base cannot grow into the lock sweep), and the sheet
# states the least on the screw-hole callout (rule 20); every other wall
# still holds the target.
_EDGE_BREAK = max(edge_break_radius_mm(unit=UNIT), edge_break_chamfer_mm(unit=UNIT))
WALLS_FINISHED: dict[str, float] = {
    name: worst - 2.0 * _EDGE_BREAK for name, (_nominal, worst) in WALLS.items()
}
SCREW_EDGE_WALLS = (
    "screw holes to the base's y edges",
    "far screw hole to the base's -X end",
)
for _name, _finished in WALLS_FINISHED.items():
    _floor = WALL_FLOOR if _name in SCREW_EDGE_WALLS else WALL_TARGET
    if _finished < _floor - 1e-9:
        raise AssertionError(
            f"MHA-PD-14 {_name} wall {_finished:.3f} finished is under {_floor}"
        )
SCREW_EDGE_WALL_FINISHED_MIN = min(WALLS_FINISHED[name] for name in SCREW_EDGE_WALLS)
_SCREW_EDGE_WALL_IN = (
    math.floor(round(SCREW_EDGE_WALL_FINISHED_MIN / 25.4, 4) * 1000) / 1000
)
SCREW_HOLE_WALL_TEXT = f"WALL {_SCREW_EDGE_WALL_IN:.3f}".replace(" 0.", " .") + (
    " MIN TO EDGES"
)


def head_clearance(
    inside_r: float, sheet_t: float, position_dev: float, head_float: float
) -> float:
    """Gap, along X, from the ear-side screw head's rim to where the inside
    bend radius leaves the base's top face.

    The head (Ø``HEAD_DIA``, the catalogue maximum) sits on the base top; the
    radius starts ``sheet_t + inside_r`` in from the ear's outer face and
    only rises away from the head.  ``position_dev`` moves the hole toward the
    ear (+X); ``head_float`` is how far the screw, held by the bar's tap, can
    sit off the hole's axis toward the ear."""
    head_rim = SCREW_HOLE_X[1] + position_dev + head_float + HEAD_DIA / 2.0
    fillet_start = -(sheet_t + inside_r)
    return fillet_start - head_rim


HEAD_CLEARANCE_NOMINAL = head_clearance(INSIDE_BEND_R, SHEET_T, 0.0, 0.0)
# The largest inside bend radius the sheet allows: R.05 at the .XX row.
INSIDE_BEND_R_MAX = INSIDE_BEND_R + _row(INSIDE_BEND_R, BEND_R_PLACES)[1]
# The worst case: the largest bend radius, the thickest sheet, the printed
# distance from the ear's outer face at its lower limit (the hole nearest the
# ear), and the largest drilled hole floating over the smallest 2A major.
HEAD_FLOAT_MAX = (SCREW_HOLE_DIA + HOLE_GROWTH - MAJOR_DIA_MIN) / 2.0
HEAD_CLEARANCE_WORST = head_clearance(
    INSIDE_BEND_R_MAX,
    SHEET_T + SHEET_T_PLUS,
    -_position(-SCREW_HOLE_X[1])[0],
    HEAD_FLOAT_MAX,
)
if HEAD_CLEARANCE_WORST < HEAD_CLEARANCE_FLOOR - 1e-9:
    raise AssertionError(
        f"latch hook screw head to bend radius {HEAD_CLEARANCE_WORST:.3f} under "
        f"{HEAD_CLEARANCE_FLOOR}: move the screw pair -X"
    )

# --- Release flex (#2527) ------------------------------------------------------
# Owner ruling 2026-11-20 (Pedro): "no heat treatment for now; pd-latch-hook
# should be changed to not require heat treatment"; he chose half-hard (H02)
# C26000 brass, McMaster 8859K86, as supplied.  To release, the tab carries
# the strip's near face past the latch pin's end, so the arm flexes along the
# pin by RELEASE_FLEX at the pin hole (the model's nominal pin end and far
# face): a cantilever of its developed length from the ear's lower edge to
# the hole (DEV_HOLE), loaded at the hole, whose root strain is
# 3 * flex * t / (2 * L**2).  The criterion the owner chose option D on is
# this nominal release overpulled RELEASE_OVERPULL times (10.33 mm): the
# thickest sheet's root must stay under the temper's minimum yield, or the
# leaf takes a set toward the pin's end and spends the far-face margin.  The
# printed worst corner's single release (LATCH_RELEASE_FLEX_WORST, the far-
# face stack's corners) is checked against the same yield in
# transgear_hanger_joints, which holds that stack.
# MPa: 16,000 ksi (McMaster 8859K86, read live 2026-11-20).
SHEET_E = 16_000.0 * 6.894757
# Minimum 0.2 % yield by temper, ASTM B888 (Wieland M30 datasheet); the
# stock's ASTM B36 and the McMaster page rate none.  H02 is the ordered
# temper; H01 quarter hard is the next softer one, annealed softer still.
SHEET_YIELD_MIN = {"H01": 145.0, "H02": 290.0}  # MPa
SHEET_TEMPER = "H02"
RELEASE_OVERPULL = 2.0
RELEASE_FLEX = ARM_TIP_STATION + LATCH_PIN_PROUD - (FAR_FACE_STATION - SHEET_T)


def release_flex_to_yield(yield_mpa: float) -> float:
    """Flex along the pin at the pin hole at which the thickest sheet's arm
    root first reaches ``yield_mpa``."""
    thickest = SHEET_T + SHEET_T_PLUS
    return yield_mpa / SHEET_E * 2.0 * DEV_HOLE**2 / (3.0 * thickest)


RELEASE_FLEX_TO_YIELD = release_flex_to_yield(SHEET_YIELD_MIN[SHEET_TEMPER])
if RELEASE_FLEX_TO_YIELD < RELEASE_OVERPULL * RELEASE_FLEX - 1e-9:
    raise AssertionError(
        f"latch hook release: {SHEET_TEMPER} brass yields at {RELEASE_FLEX_TO_YIELD:.2f}"
        f" of flex, under {RELEASE_OVERPULL:g}x the {RELEASE_FLEX:.2f} release"
    )

# --- Sheet text --------------------------------------------------------------
# The title block's MATERIAL cell (the registry row's ``material``) and FINISH
# cell (as supplied, no heat treatment, and the tempers the release check
# excludes): no note restates either (final review).
_THICKNESS_TEXT = f"{SHEET_T / 25.4:.3f}".lstrip("0")
MATERIAL_TITLE = f"{_THICKNESS_TEXT} C260 brass, {SHEET_TEMPER} half hard"
# Part facts only: the fit-up and clamp sequence is the assembly's (the
# registry row's process).  Note 2 says what the pin hole's centre is
# transferred from, when, and the bench acceptance (a solid pin guides no
# drill, so "match-drill on the pin" was no standard form); the hole callout
# points to it.
DRAWING_NOTES = "\n".join(
    (
        "1. RADII TO INSIDE SURFACE.",
        "2. PIN HOLE: TRANSFER MHA-PD-VN-58 PIN",
        "   CENTRE AT ASSEMBLY, DRILL ON MARK.",
        "   PIN ENTERS SQUARE, NO BIND.",
    )
)
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:2"
# The flat pattern stands beside the side view, out of projection: labelled
# in words with no view letter (no parent carries a viewing arrow; round 1,
# 20261107T102905222Z).  Both the 2X mounting holes (drilled from the formed
# ear) and the pin hole (transferred at assembly) are cut after forming, so
# the label states the blank's pre-forming/pre-drilling state (rule 25).
FLAT_PATTERN_NOTE = "FLAT PATTERN\n(BEFORE FORMING AND DRILLING)"


def _inch_trim(value_mm: float, places: int) -> str:
    """Format an inch decimal without a leading zero below 1."""
    text = f"{value_mm / 25.4:.{places}f}"
    return text[1:] if text.startswith("0.") else text


# Standard flat-pattern bend callouts (viewed from the ear's outer +X face,
# matching the right-side view): ear and roll bend away (-X, DOWN), finger
# tab bends toward (+X, UP).  Both bend angles and inside radii print as
# references so the formed views remain the single controlling specification
# (Bottom view 90 deg / R.05, Front view RollAngle 32.6 deg / R3.13 ±.02,
# Front view TabAngle 35 deg / R.38 ±.02).  Authored as part custom
# properties and linked on the sheet via $PRPSHEET.
EAR_BEND_CALLOUT = f"DOWN (90°)\n(R{_inch_trim(INSIDE_BEND_R, BEND_R_PLACES)})"
ROLL_BEND_CALLOUT = (
    f"DOWN ({ROLL_TURN_DEG:.{ROLL_ANGLE_PLACES}f}°)\n"
    f"(R{_inch_trim(INNER_ROLL_R, FORMED_PLACES)})"
)
TAB_BEND_CALLOUT = (
    f"UP ({TAB_TURN_DEG:.{TAB_ANGLE_PLACES}f}°)\n"
    f"(R{_inch_trim(OUTER_TAB_R, FORMED_PLACES)})"
)
FLAT_BEND_CALLOUTS: dict[str, str] = {
    "bend": EAR_BEND_CALLOUT,
    "roll": ROLL_BEND_CALLOUT,
    "tab": TAB_BEND_CALLOUT,
}
FLAT_BEND_PROPERTIES: dict[str, str] = {
    "bend": "Flat Ear Bend Callout",
    "roll": "Flat Roll Bend Callout",
    "tab": "Flat Tab Bend Callout",
}
# Overall flat-blank length (top edge of top bar to bottom tangent of the
# full-round tip), printed outermost as a reference on the flat pattern.
FLAT_OVERALL_LENGTH = WIDTH + DEV_TIP  # 103.592 (4.08)
PAIR_CALLOUT = "2X"
# Size first, then process (rule 26): the dimension prints Ø.128 and this
# line follows it.  No drill is named: Ø.128 is a size under DRILLED HOLES.
SCREW_HOLE_CALLOUT = "DRILL THRU"
# Under the drill line: the taps the holes serve.  The holes are the master:
# the bar's taps are spotted through them at assembly (MHA-PD-07's sheet).
SCREW_HOLE_MATE = "FOR MHA-PD-07 #4-40 TAPS"
# The pin hole's callout, size and process first (rules 12 & 26), then note 2,
# which names the assembly transfer and the pin.  It is a leadered note on the
# side view's rim (round 2: the front view's edge-on Ø.128 ran to hidden lines),
# its size the drilled hole's at the DRILLED HOLES row.
PIN_HOLE_CALLOUT = "SEE NOTE 2"
PIN_HOLE_SIZE_TEXT = f"Ø{PIN_HOLE_DIA / 25.4:.{HOLE_PLACES}f}".replace("Ø0.", "Ø.")
PIN_HOLE_NOTE = f"{PIN_HOLE_SIZE_TEXT} {SCREW_HOLE_CALLOUT}\n{PIN_HOLE_CALLOUT}"
ROUND_CALLOUT = "FULL ROUND"
# drawing-guidelines.md rule 10 (dimension from a real feature): the formed overall height, the ear's top edge to the full round's
# tip, a reference left of the side view (the front view's far-face Y to
# the pin stays its own dimension).
OVERALL_HEIGHT = BBOX_Y[1] - BBOX_Y[0]  # 96.51 (3.80)
DRAWING_REFERENCE_PRECISION = 2

# The flat pattern: a hidden reference sketch on the Right plane, beside the
# formed side view; the drawing shows it there only, its outline at the
# visible-edge weight and its bend centrelines in the chain font.
FLAT_SKETCH = "FlatBlank"
REFERENCE_SKETCHES = (FLAT_SKETCH,)

# Marked model dimensions and the places the model authors on them
# (drawing-simplicity-policy.md `How the repository implements the guidelines`).  The second screw hole shares its size
# and Y with the first (same globals) and prints once under "2X".
FORMED_DIMENSIONS: dict[str, set[str]] = {
    "ArmProfile": {"RollStart", "RollR", "TabR"},
}
# The straight's length and the tab-end X follow from the flat pattern's
# developed length and the five controlling formed bend parameters, so both
# print in parentheses as references (no over-dimensioning).
REFERENCE_DIMENSIONS = frozenset({"StraightLen", "TabEndX"})
# The arm's strip widths, above and below the taper, on the flat pattern.
ARM_WIDTH_DIMENSIONS = frozenset({"FlatArmW", "FlatLowW"})
# The flat pattern's bend centrelines (the ear's bend, the roll, the tab):
# references, the bend's from the ear's top edge, the roll's from the
# stations' baseline, the tab's chained on from the full round's centre.
BEND_LINE_DIMENSIONS = frozenset({"FlatBendC", "FlatRollC", "FlatTabC"})
# The full round's radius follows from the .45 low width it rounds (review
# 6: printed bare it took the .XXX row's tighter band), so a reference on the
# flat pattern's true-shape semicircular tip: (R.225) FULL ROUND.
ROUND_REFERENCE = "FlatRoundR"
# The roll and tab bend angles (32.6 deg, 35 deg): driven angular dimensions
# in ArmProfile governed by the title block's ±1 deg angular row (not in
# FORMED_DIMENSIONS).
ANGLE_DIMENSIONS = frozenset({"RollAngle", "TabAngle"})
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BaseEarProfile": {"BaseLength", "EarHeight"},
    "BaseEar": {"Width"},
    "InsideBend": {"InsideBendR"},
    "ScrewHoleProfile": {"ScrewX1", "ScrewX2", "ScrewY", "ScrewDia"},
    "ArmProfile": (
        FORMED_DIMENSIONS["ArmProfile"]
        | REFERENCE_DIMENSIONS
        | ANGLE_DIMENSIONS
    ),
    "RootRelief": {"RootR"},
    FLAT_SKETCH: {"FlatLength", "DevTaper1", "DevTaper2", "DevRoundC", ROUND_REFERENCE}
    | ARM_WIDTH_DIMENSIONS
    | BEND_LINE_DIMENSIONS,
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BaseEarProfile": {
        "BaseLength": BASE_LENGTH_PLACES,
        "EarHeight": EAR_HEIGHT_PLACES,
    },
    "BaseEar": {"Width": WIDTH_PLACES},
    "InsideBend": {"InsideBendR": BEND_R_PLACES},
    "ScrewHoleProfile": {
        "ScrewX1": POSITION_PLACES,
        "ScrewX2": POSITION_PLACES,
        "ScrewY": POSITION_PLACES,
        "ScrewDia": HOLE_PLACES,
    },
    "ArmProfile": {
        "RollAngle": ROLL_ANGLE_PLACES,
        "TabAngle": TAB_ANGLE_PLACES,
        **{
            name: FORMED_PLACES
            for name in sorted(FORMED_DIMENSIONS["ArmProfile"] | REFERENCE_DIMENSIONS)
        },
    },
    "RootRelief": {"RootR": ROOT_R_PLACES},
    FLAT_SKETCH: {
        name: (
            ROUND_R_PLACES
            if name == ROUND_REFERENCE
            else ARM_WIDTH_PLACES
            if name in ARM_WIDTH_DIMENSIONS
            else FLAT_PLACES
        )
        for name in sorted(DRAWING_DIMENSIONS[FLAT_SKETCH])
    },
}
_PRECISION_NAMES = [
    (feature, name) for feature, names in DRAWING_PRECISION.items() for name in names
]
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: DRAWING_PRECISION[feature][name] for feature, name in _PRECISION_NAMES
}
if len(DRAWING_PRECISION_BY_NAME) != len(_PRECISION_NAMES):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked dimension must state its decimal places")
if abs(2.0 * ROUND_R - (ARM_Z1 - ARM_Z0)) > 1e-9:
    raise AssertionError("the full round is not half the low band")

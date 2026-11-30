r"""MHA-DT-37-TL-00: the DT6-FORM1 fly cutter as set up, pure data.

PURE DATA, no SolidWorks/COM and no drawing imports.  Shop tooling, issue
#2358: the bit MHA-DT-37-TL-01 in the bar MHA-DT-37-TL-02's cross hole,
clamped by one bought #4-40 x 1/4 cup-point set screw (MHA-SH-VN-54, the
shared native).  The ``_tl_`` stem keeps the fixture out of every machine
assembly and BOM (``_buildgraph.is_shop_fixture``).

Assembly frame = the bar's part frame: bar axis +Y, the cutting end face on
y = 0, the collet end up.  The bit lies along +X through the cross hole, its
face (its Top Plane) on the XY plane facing +Z: with the spindle turning
forward (clockwise seen from above, from +Y) the tip moves toward +Z, so the
face leads.  The set screw stands on the axis below the bit, its cup on the
bit's shank.

The setting the fitter makes is the stick-out, the tip's reach beyond the
bar's surface; the swing radius is the tip's radius about the bar axis.
Neither changes the tooth space (the face form makes it at any radius).  The
stick-out prints as its window, the limits the fixture's proofs need, read
with a caliper (rule 22: a setting prints on a view as its native
dimension); the swing radius is a reference.
"""

from __future__ import annotations

import math

import dt_cone_gear_spec as family
import dt_cone_tip_gear_spec as tip
import dt_cone_tip_gear_tl_cutter_bar_spec as bar
import dt_cone_tip_gear_tl_form_cutter_spec as bit
import sh_vn_arbor_set_screw_spec as set_screw
from _assembly_contract import assembly_contract

ASM_NAME = "dt-cone-tip-gear-tl-cutter"
# Literal, so only this kit's contract re-keys the sheets that read it.
CONTRACT = assembly_contract("dt-cone-tip-gear-tl-cutter")
DRAWING_NUMBER = CONTRACT.number
INCH = 25.4

BAR = bar.STEM
BIT = bit.STEM
SET_SCREW = "sh-vn-arbor-set-screw"
QUANTITIES = {BAR: 1, BIT: 1, SET_SCREW: 1}

# --- The setting: stick-out and swing radius ----------------------------------
STICK_OUT = 2.54  # .100 nominal: P1 beyond the bar's surface
STICK_OUT_WINDOW = (2.032, 3.048)  # .080-.120, read with a caliper
SWING_RADIUS = bar.BAR_RADIUS + STICK_OUT
# Both are the assembly's own model dimensions on its hidden settings sketch
# (build_dt_cone_tip_gear_tl_cutter_assembly), one construction chain along
# the bit's axis at the cross-hole station from the bar's axis through the
# bar's surface to P1.  Neither depends on how the bit's form edges are built.
# The stick-out carries STICK_OUT_WINDOW as its native LIMIT tolerance; the
# swing radius prints in parentheses as REF.
SETTINGS_SKETCH = "CutterSettingsReference"
STICK_OUT_DIMENSION = "StickOut"
SWING_RADIUS_DIMENSION = "SwingRadius"
# The chain (assembly X, Y; mm): bar axis, bar surface, P1.
SETTINGS_CHAIN = (
    (0.0, bar.CROSS_HOLE_STATION),
    (bar.BAR_RADIUS, bar.CROSS_HOLE_STATION),
    (SWING_RADIUS, bar.CROSS_HOLE_STATION),
)
# The settings print at the title block's .XXX.
SETTINGS_PLACES = 3
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    SETTINGS_SKETCH: {STICK_OUT_DIMENSION, SWING_RADIUS_DIMENSION},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    SETTINGS_SKETCH: {
        STICK_OUT_DIMENSION: SETTINGS_PLACES,
        SWING_RADIUS_DIMENSION: SETTINGS_PLACES,
    },
}

# --- Poses (assembly frame, mm; rows are the images of the part axes) ----------
BAR_POSITION = (0.0, 0.0, 0.0)
BAR_ROWS = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
# Bit X (toward its tip) -> +X, bit Y (the face normal) -> +Z, bit Z -> -Y.
BIT_ROWS = ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))


def bit_position(stick_out: float = STICK_OUT) -> tuple[float, float, float]:
    """The bit's origin, P1, on the cross-hole axis ``stick_out`` past the bar."""
    return (bar.BAR_RADIUS + stick_out, bar.CROSS_HOLE_STATION, 0.0)


BIT_POSITION = bit_position()
# The screw's cup end (its Y = 0) on the bit's top, its socket toward the
# cutting end: screw Y -> -Y.
SET_SCREW_POSITION = (0.0, bar.CROSS_HOLE_STATION - bit.BIT_RADIUS, 0.0)
SET_SCREW_ROWS = ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0))

# --- Proofs, at every stick-out in the window ---------------------------------
# (a) The tool never reaches inside the T006 root circle: it runs off over
#     both Ø.0615 stems by MHA-DT-37's own margin.
RUNOFF_OVER_STEMS = bit.FORM_RADIUS_MIN - tip.STEM_MAX_DIA_MM / 2.0
if RUNOFF_OVER_STEMS < tip.CUTTER_RUNOFF_MM - 1e-9:
    raise AssertionError("the bit reaches nearer the stems than the T006 root")
# The plunge: blank OD to the root at the gear's standard depth.
PLUNGE_DEPTH = tip.OUTSIDE_DIA / 2.0 - bit.ROOT_RADIUS
# (b) At full depth the bar's surface stands clear of the gear blank.
BAR_CLEARANCE_MIN = STICK_OUT_WINDOW[0] - PLUNGE_DEPTH
if BAR_CLEARANCE_MIN < 0.5:
    raise AssertionError("the bar would come within .020 of the gear blank")
# (c) The cutter's footprint at full depth, along the gear axis, half each way
#     of the bar axis: it clears the leaves' ends over the pivot (the head
#     side holds the spigot, which is longer).
RUNOFF_HALF_CHORD = math.sqrt(
    (bar.BAR_RADIUS + STICK_OUT_WINDOW[1]) ** 2
    - (bar.BAR_RADIUS + STICK_OUT_WINDOW[1] - PLUNGE_DEPTH) ** 2
)
if RUNOFF_HALF_CHORD >= min(tip.PIVOT_LENGTH_MM, tip.SPIGOT_LENGTH_MM):
    raise AssertionError("the cutter cannot run off the leaves over a stem")
# (d) Nothing under the face reaches past the face's own sweep.
TRAILING_REACH_EXCESS = max(
    bit.trailing_reach_excess_mm(bar.BAR_RADIUS + stick_out)
    for stick_out in STICK_OUT_WINDOW
)
if TRAILING_REACH_EXCESS >= 0.0:
    raise AssertionError("the clearance faces recut the tooth space")
# (e) The bit's tail stays inside the bar's far side and under the screw; the
#     tail never swings wider than the tip.  Booked across the bit length's
#     title-block band: the longest bit at the shortest stick-out, the
#     shortest at the longest.
TAIL_X_RANGE = (
    bar.BAR_RADIUS + STICK_OUT_WINDOW[0] - (bit.BIT_LENGTH + bit.BIT_LENGTH_TOL),
    bar.BAR_RADIUS + STICK_OUT_WINDOW[1] - (bit.BIT_LENGTH - bit.BIT_LENGTH_TOL),
)
if not -bar.BAR_RADIUS < TAIL_X_RANGE[0] < TAIL_X_RANGE[1] < -set_screw.MAJOR_DIA:
    raise AssertionError("the bit's tail must stay inside the bar, past the screw")
# (f) Seated on the bit, the screw keeps 1.5D of thread at the bar's shortest
#     cross-hole station (its socket face then stands highest).
if bar.SET_SCREW_ENGAGED_MIN < bar.SET_SCREW_MIN_ENGAGEMENT:
    raise AssertionError("the seated set screw must keep 1.5D of thread")
# (g) The face's offset from the bar's axis: the flat's .063 nominal
#     (bit.FACE_HEIGHT, .0005 above the bit's axis), its band
#     (bit.FLAT_DEPTH_TOL, the title block's .XXX) and the rod's half-band
#     (bit.FLAT_FACE_OFFSET_MAX), plus the cross hole off the bar's axis
#     (bar.CROSS_HOLE_OFFSET_MAX).  The screw's push runs along the bar's
#     axis, in the face's plane, and the hole's round top centres the bit
#     across it, so the hole's slip adds nothing.  At the shortest swing, on
#     the form's deepest point, the offset turns the rake by
#     RAKE_ERROR_DEG_MAX, held under RAKE_ERROR_DEG_LIMIT: a zero-rake brass
#     form tool cuts alike within 3 deg of rake.  Each face point moves
#     outward by sqrt(r^2 + e^2) - r, near-uniform across the form, which the
#     plunge to over-pins absorbs; what changes the tooth space's shape is
#     that shift's spread across the form's depth, held under a quarter of
#     the gear's form tolerance.
#     The flat's own offset slides the cutting edge along the relieved walls
#     against the model's form: the form widens or narrows uniformly by
#     FACE_SHIFT_WIDTH_MAX (2 e tan(side)), which the plunge to over-pins
#     also takes up, held under half the gear's tooth-thickness band so the
#     plunge keeps the other half; and the edge runs forward by
#     FACE_SHIFT_FORWARD_MAX (e tan(front)), still clear of the stems by the
#     (a) runoff.  The hole's offset moves the whole bit, not the face on it.
_SWING_MIN = bar.BAR_RADIUS + STICK_OUT_WINDOW[0]
_FORM_R_MIN = _SWING_MIN - bit.FORM_DEPTH
_FORM_R_MAX = _SWING_MIN + bit.FORM_X_MAX
FACE_OFFSET_MAX = bit.FLAT_FACE_OFFSET_MAX + bar.CROSS_HOLE_OFFSET_MAX


def _face_shift(radius: float) -> float:
    return math.hypot(radius, FACE_OFFSET_MAX) - radius


RAKE_ERROR_DEG_MAX = math.degrees(math.asin(FACE_OFFSET_MAX / _FORM_R_MIN))
RAKE_ERROR_DEG_LIMIT = 3.0
FORM_DISTORTION_MAX = _face_shift(_FORM_R_MIN) - _face_shift(_FORM_R_MAX)
FORM_DISTORTION_LIMIT = 0.25 * family.CUSTOM_SIX_FORM_TOLERANCE_MM
if RAKE_ERROR_DEG_MAX > RAKE_ERROR_DEG_LIMIT:
    raise AssertionError("the face's offset lets the rake drift past its limit")
if FORM_DISTORTION_MAX >= FORM_DISTORTION_LIMIT:
    raise AssertionError("the face's offset would distort the tooth space")
FACE_SHIFT_WIDTH_MAX = 2.0 * bit.FLAT_FACE_OFFSET_MAX * bit.TAN_SIDE
FACE_SHIFT_WIDTH_LIMIT = 0.5 * abs(
    tip.TOOTH_THICKNESS_BAND[1] - tip.TOOTH_THICKNESS_BAND[0]
)
FACE_SHIFT_FORWARD_MAX = bit.FLAT_FACE_OFFSET_MAX * bit.TAN_FRONT
if FACE_SHIFT_WIDTH_MAX >= FACE_SHIFT_WIDTH_LIMIT:
    raise AssertionError("the flat's band would move the form past the gear's band")
if RUNOFF_OVER_STEMS - FACE_SHIFT_FORWARD_MAX < tip.CUTTER_RUNOFF_MM - 1e-9:
    raise AssertionError("a high face would carry the edge nearer the stems")
# (h) Behind the flat the rod is full round, its half ahead of the face
#     sweeping wider than the face's line: at the flat's title-block short end
#     and the shortest stick-out it still clears the blank's OD with the
#     plunge at the gear's deepest floor.
PLUNGE_DEPTH_MAX = (tip.OUTSIDE_DIA - tip.FLOOR_LIMITS_MM[0]) / 2.0
SHANK_SWEEP_CLEARANCE_MIN = min(
    (bar.BAR_RADIUS + s - PLUNGE_DEPTH_MAX)
    - math.hypot(
        bar.BAR_RADIUS + s - (bit.FLAT_LENGTH - bit.FLAT_LENGTH_TOL), bit.BIT_RADIUS
    )
    for s in STICK_OUT_WINDOW
)
if SHANK_SWEEP_CLEARANCE_MIN < 0.25:
    raise AssertionError("the round behind the flat would come within .010 of the blank")
# (i) The spindle nose's face stands an inch over the gear's axis (the
#     cross hole's): room under it for a tailstock centre and its quill on
#     that axis (tl-panel CT-03: at a 1.75 bar it stood .3-.7 over it).
NOSE_RISE_REQUIRED = 25.4
if bar.NOSE_RISE_MIN < NOSE_RISE_REQUIRED:
    raise AssertionError("the spindle nose would ride into the gear's workholding")
# (j) The set screw's cup bears on soft shank: its nearest edge (a thread
#     radius in from the bar's axis, at the shortest stick-out) lies past the
#     bit's hardened end.
CUP_FROM_P1_MIN = _SWING_MIN - set_screw.MAJOR_DIA / 2.0
if CUP_FROM_P1_MIN - bit.HARDENED_LENGTH_MAX < 1.27:
    raise AssertionError("the set screw's cup would bear on the hardened end")

# --- Sheet words ---------------------------------------------------------------
BOM_COMPONENTS = (BAR, BIT, SET_SCREW)
BOM_ITEMS = {BAR: "1", BIT: "2", SET_SCREW: "3"}


# Item 3's cup bears on item 2's plain round: rule 23's adjustable-clamp row
# (a member clamped at a setting along a bore that must stay adjustable,
# light load; a flat would fix the face's setting, which that row never
# counts), so the steps set it, then prove the clamp holds it.  Delegated
# ruling 2026-11-17 by the rolling-main coordinator (MainBuild), no owner
# precedent; owner review on #2144
# (https://github.com/pedropaulovc/harmonic-analyzer/issues/2144).  It answers
# farm run 20261117T111407559Z's blocker (r3: the screw on the round read as
# the bit's only axial/torque retention); step 5 names the clamp it makes.
# The screw starts first, snug, so the bit holds while the stick-out and
# roll are set (tl-panel CT-08); the roll is read with item 1 stood on its
# bottom end, its screw below that face (TL-02 SET_SCREW_PROUD_MAX).  Steps 3
# and 7 set and check the stick-out inside its dimension's limits on the
# front view.  Ends and faces go by view names (rule 22): item 1's cutting
# end is its bottom end in the front view.
ASSEMBLY_STEPS = "\n".join(
    (
        "FITTING",
        "1. SLIDE ITEM 2 INTO ITEM 1'S CROSS HOLE, FORM END RIGHT, FACE",
        "   TOWARD THE VIEWER (FRONT VIEW).",
        "2. START ITEM 3, CUP END FIRST, UP THROUGH ITEM 1'S BOTTOM END",
        "   (FRONT VIEW) UNTIL IT TOUCHES ITEM 2: ITEM 2 STILL SLIDES.",
        "3. SET THE STICK-OUT INSIDE ITS LIMITS ON THE FRONT VIEW (CALIPER).",
        "4. STAND ITEM 1'S BOTTOM END (FRONT VIEW) ON A SURFACE PLATE; TURN",
        "   ITEM 2 UNTIL ITS FACE LIES ON A 1-2-3 BLOCK STOOD ON THE PLATE:",
        "   NO LIGHT BETWEEN THEM.",
        "5. TIGHTEN ITEM 3 ONTO ITEM 2'S ROUND SHANK: A LIGHT-LOAD",
        "   ADJUSTABLE CLAMP HOLDING THE STEP 3 AND 4 SETTINGS.",
        "6. CHECK: ITEM 2 DOES NOT TURN OR SLIDE UNDER A FINGER ON ITS SHANK.",
        "7. CHECK: THE STICK-OUT IS INSIDE ITS LIMITS (CALIPER) AND STEP 4",
        "   STILL SHOWS NO LIGHT.",
        "8. IF STEP 6 OR 7 FAILS, LOOSEN ITEM 3 AND REPEAT FROM STEP 3.",
    )
)
# Named above each value; steps 3 and 7 cite the stick-out's dimension.
DIMENSION_CALLOUTS: dict[str, str] = {
    STICK_OUT_DIMENSION: "STICK-OUT",
    SWING_RADIUS_DIMENSION: "SWING RADIUS",
}
ISO_NOTE = "ISOMETRIC VIEW SCALE 3:2"

r"""Dimensional contract shared by the MHA-DT-VN-61 post mount screw part and drawing.

Modified purchased part: MSC 40923906 (1/4-20 x 4 in slotted fillister) cut to
length, its head's under-head edge chamfered on the lathe. The head seats on
the MHA-DT-05 counterbore floor and the shank threads through the swinging
MHA-DT-20 plate, so the cut end must stay flush or subflush with the plate
underside. CutLength is a model-owned reference dimension
(drawing-simplicity-policy.md; rule 7; Main's eye pass of warm-c486) because no
single fixed length clears both printed post and plate bands (U27 check below);
each screw is cut to fit its own hole at assembly. The head's edge
(HEAD_EDGE_CHAMFER_CALLOUT) clears the counterbore's floor corner with the head
pushed to the wall (owner ruling 2026-11-29 (Pedro), DT-05 counterbores option
C; checks below).

Thread engagement falls below rule 18's 1.5D target: owner accepted 0.87D MIN
on 2026-11-01 (RV-01, 0.88D after #2107) and 0.84D MIN with the cut end flush
to .015 short on 2026-11-24 (fit audit part 2 S2). CUT_TO_FIT_CALLOUT prints
"ENGAGEMENT 0.84D MIN" from the floored worst case POST_MOUNT_ENGAGEMENT_PRINTED.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import _config
import dt_cone_pivot_post_spec as post
from _external_thread_limits import shank_float_max_mm
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_deviations,
)
from cone_land_key import seat_lift_mm
import dt_cone_swing_platform_spec as platform
import dt_post_mount_stack as mount_stack
from _fit_deviations import deviations
from _msc_40923906 import (
    FILLISTER_SIZE,
    SupplierSize,
    SUPPLIER_HEAD_OD,
    SUPPLIER_HEAD_HEIGHT,
    SUPPLIER_STRAIGHT_SKIRT,
    SUPPLIER_SLOT_WIDTH,
    SUPPLIER_SLOT_DEPTH,
    SUPPLIER_STOCK_LENGTH,
    SUPPLIER_THREAD_LENGTH,
    SUPPLIER_THREAD,
    SUPPLIER_PRECISION as SUPPLIER_PRECISION,
    SUPPLIER_SOURCE as SUPPLIER_SOURCE,
)

SKU = "40923906"
# #290: the registry row's drawing_unit (in) is this sheet's unit.
UNIT = drawing_unit("parts/dt-vn-post-mount-screw", _config.parts("dt-vn-post-mount-screw"))
MM_PER_IN = 25.4


def inch_text(value_mm: float, places: int) -> str:
    """An mm length as ASME decimal-inch text (no leading zero)."""
    text = f"{value_mm / MM_PER_IN:.{places}f}"
    return text[1:] if text.startswith("0.") else text


def _on_inch_grid(value_mm: float, places: int) -> bool:
    scaled = value_mm / MM_PER_IN * 10**places
    return abs(scaled - round(scaled)) < 1e-6
THREAD = platform.POST_MOUNT_SPEC.size
THREAD_DIA_MM, STOCK_LENGTH_MM, HEAD_H_MM, _HEAD_DIA, _PITCH = FILLISTER_SIZE

# Source evidence: C:/src/dt-logs/vn-supplier-dimensions-20261019/
# msc-40923906-supplied.png and msc-fit-reconciliation.md. The historical
# comparison SVG's "before" column matches this solid; its proposed "after"
# geometry is not authorized by this reference-only port.
#
# Catalog-family recipe values (skirt .189600 in / 4.815840 mm, slot width
# .055890 in / 1.419606 mm, depth .083835 in / 2.129409 mm) fall outside source
# skirt/slot bands and are not relabeled with supplier limits on installed
# surfaces. The screw is threaded full length, as the recipe models it
# (_msc_40923906: MSC's product photograph, the maker's 1464MSL listing); the
# drawing's 1.500 thread is B18.6.3's minimum. Head OD .414, height .237, and
# stock length 4.000 match source upper limits.
SUPPLIER_STOCK_CONFIGURATION = "SupplierMaxLimitEnvelope"
SUPPLIER_STOCK_FEATURE = "SupplierMaxLimitProfile"
# Sheet 2 caption: supplier limits for reference only; sheet 1 controls the
# finished screw.
SUPPLIER_STOCK_TITLE = (
    "SUPPLIER MAXIMUM-LIMIT ENVELOPE\n"
    "REFERENCE ONLY"
)
_R = SUPPLIER_HEAD_OD.envelope_mm / 2.0
_H = SUPPLIER_HEAD_HEIGHT.envelope_mm
_S = SUPPLIER_STRAIGHT_SKIRT.envelope_mm
_W = SUPPLIER_SLOT_WIDTH.envelope_mm / 2.0
_D = SUPPLIER_SLOT_DEPTH.envelope_mm
_L = SUPPLIER_STOCK_LENGTH.envelope_mm
_T = SUPPLIER_THREAD_LENGTH.envelope_mm
# Thread identity supplies a major envelope (no unspecified shank band).
_r = THREAD_DIA_MM / 2.0
# Connected slot-plane bounding profile; every supplier dimension attaches to
# actual profile vertices.
SUPPLIER_PROFILE_MM = (
    (0.0, _R), (-_S, _R), (-_H, _R), (-_H, _W),
    (-_H + _D, _W), (-_H + _D, -_W), (-_H, -_W),
    (-_H, -_R), (-_S, -_R), (0.0, -_R), (0.0, -_r),
    (_L - _T, -_r), (_L, -_r), (_L, _r), (_L - _T, _r), (0.0, _r),
)
SUPPLIER_PROFILE_SECTIONS = ((1, 8), (11, 14))


@dataclass(frozen=True)
class SupplierProfileDimension:
    name: str
    source: SupplierSize | None
    vertices: tuple[int, int]
    native_type: int
    presentation: str = "length"
    callout: str | None = None
    nominal_mm: float | None = None

    @property
    def expected_mm(self) -> float:
        if self.source is not None:
            return self.source.envelope_mm
        if self.nominal_mm is None:
            raise ValueError(f"{self.name}: reference has no source extent or nominal size")
        return self.nominal_mm

    @property
    def deviations_mm(self) -> tuple[float, float] | None:
        return None if self.source is None else self.source.deviations_mm


SUPPLIER_PROFILE_DIMENSIONS = (
    SupplierProfileDimension("SupplierHeadOD", SUPPLIER_HEAD_OD, (2, 7), 12, "diameter"),
    SupplierProfileDimension("SupplierHeadHeight", SUPPLIER_HEAD_HEIGHT, (0, 2), 11),
    SupplierProfileDimension("SupplierStraightSkirt", SUPPLIER_STRAIGHT_SKIRT, (0, 1), 11),
    SupplierProfileDimension("SupplierSlotWidth", SUPPLIER_SLOT_WIDTH, (4, 5), 12),
    SupplierProfileDimension("SupplierSlotDepth", SUPPLIER_SLOT_DEPTH, (3, 4), 11),
    SupplierProfileDimension(
        "SupplierStockLength", SUPPLIER_STOCK_LENGTH, (15, 13), 11,
        callout="AS-SUPPLIED UNDER-HEAD LENGTH",
    ),
    SupplierProfileDimension(
        "SupplierThreadLength", SUPPLIER_THREAD_LENGTH, (14, 13), 11,
        callout="MIN FULL THREAD",
    ),
)
# Nominal-designation carrier (not an eighth source size/band): measures the
# 1/4-in major envelope vertices at the diagram's distal end.
SUPPLIER_THREAD_MAJOR_DIMENSION = SupplierProfileDimension(
    "SupplierThreadMajor", None, (12, 13), 12, "diameter",
    callout=SUPPLIER_THREAD,
    nominal_mm=THREAD_DIA_MM,
)
SUPPLIER_REFERENCE_DIMENSIONS = (
    *SUPPLIER_PROFILE_DIMENSIONS,
    SUPPLIER_THREAD_MAJOR_DIMENSION,
)
SUPPLIER_STOCK_DIMENSIONS = {
    SUPPLIER_STOCK_FEATURE: {row.name for row in SUPPLIER_REFERENCE_DIMENSIONS}
}

# Head seated on MHA-DT-05 counterbore floor: under-head face to plate top at
# nominal post height.
GRIP_MM = mount_stack.GRIP_MM
# Longest cut whose end sits flush with MHA-DT-20 underside.
FLUSH_LENGTH_MM = mount_stack.FLUSH_LENGTH_MM

# Model-owned drawing controls: CutLength lives on a hidden reference sketch
# (under-head face to cut end); cut-end break uses the title block.
CUT_LENGTH_SKETCH = "CutLengthReference"
CUT_LENGTH_DIMENSION = "CutLength"
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    CUT_LENGTH_SKETCH: {CUT_LENGTH_DIMENSION},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    CUT_LENGTH_SKETCH: {CUT_LENGTH_DIMENSION: mount_stack.CUT_LENGTH_PLACES},
}
DRAWING_PRECISION_BY_NAME = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
REFERENCE_SKETCHES = (CUT_LENGTH_SKETCH, SUPPLIER_STOCK_FEATURE)
# 1:1 Front view carries the cut length.
FRONT_VIEW_DIMENSIONS = {CUT_LENGTH_SKETCH: {CUT_LENGTH_DIMENSION}}

# U27: check whether one fixed cut length can serve all in-band posts and
# plates. Uses post sheet general grades (body height and 2-place counterbore
# depth) and MHA-DT-20 1/4 flat-bar mill tolerance (U41).
_POST_UNIT = drawing_unit("parts/dt-cone-pivot-post", _config.parts("dt-cone-pivot-post"))
_POST_HEIGHT_DEVIATIONS = printed_deviations(
    post.BLOCK_HEIGHT, post.DRAWING_PRECISION_BY_NAME["MainBodyHt"], unit=_POST_UNIT
)
_CBORE_DEPTH_PLACES = 2
_CBORE_DEPTH_DEVIATIONS = printed_deviations(
    post.ATTACHMENT_CBORE_DEPTH, _CBORE_DEPTH_PLACES, unit=_POST_UNIT
)
# Stock thickness is owned by the mating platform.
PLATE_STOCK_BAND_MM = platform.PLATE_STOCK_BAND
# Two breaks eat thread:
# - the screw's cut end: the title block's general edge break at its maximum
#   (the shop hacksaws and files the burr).  Main's ruling on the run-7 sheet:
#   no part-local break limit; the cut-to-fit allowance gave up the thread
#   instead (dt_post_mount_stack.CUT_TO_FIT_SHORT_MM).
# - the platform's tap exit: MHA-DT-20's title-block general break (Main,
#   2026-11-01: no local deburr limit on the taps).
POST_MOUNT_TAP_EDGE_BREAK = mount_stack.PLATE_TAP_EDGE_BREAK_MM
CUT_END_BREAK_MAX_MM = edge_break_chamfer_mm(unit=UNIT)
if CUT_END_BREAK_MAX_MM != mount_stack.SCREW_CUT_END_BREAK_MM:
    raise ValueError("the platform's stack no longer spends this sheet's cut-end break")
ENGAGEMENT_BREAKS_MM = POST_MOUNT_TAP_EDGE_BREAK + CUT_END_BREAK_MAX_MM

# Counterbore floor above PlateTop (the post foot seats on it), both ends.
FLOOR_LOW_MM = (post.BLOCK_HEIGHT + _POST_HEIGHT_DEVIATIONS[0]) - (
    post.ATTACHMENT_CBORE_DEPTH + _CBORE_DEPTH_DEVIATIONS[1]
)
FLOOR_HIGH_MM = (post.BLOCK_HEIGHT + _POST_HEIGHT_DEVIATIONS[1]) - (
    post.ATTACHMENT_CBORE_DEPTH + _CBORE_DEPTH_DEVIATIONS[0]
)
PLATE_THIN_MM = platform.PLATE_THICKNESS - PLATE_STOCK_BAND_MM
# The supplied screw is threaded full length (_msc_40923906).  B18.6.3 lets a
# 4 in machine screw carry as little as SUPPLIER_THREAD_LENGTH of full thread
# up from its tip, so a screw at that minimum starts its thread this far under
# the head.  Even then, on the lowest floor the plate's tapped hole sits wholly
# below the thread start, so only full thread engages it.
MIN_THREAD_START_MM = STOCK_LENGTH_MM - _T  # 2.500 in under the head
if MIN_THREAD_START_MM >= FLOOR_LOW_MM:
    raise ValueError("a minimum-thread screw's plain shank reaches the platform's tapped hole")
PLATE_THICK_MM = platform.PLATE_THICKNESS + PLATE_STOCK_BAND_MM

# Rule 18 wants 1.5D and #1019's 0.90D target is not met; the owner ruling of
# 2026-11-01 (RV-01) accepted the rule-18 audit's 0.87D floor, and owner
# ruling 2026-11-24 (fit audit part 2 S2, "all approved (ticked)") 0.84D, the
# cut end flush to .015 short by straightedge.
MIN_ENGAGEMENT_DIAMETERS = 0.84
MIN_ENGAGEMENT_MM = MIN_ENGAGEMENT_DIAMETERS * THREAD_DIA_MM
# Corner 1, never proud: lowest floor on the thinnest plate.  A fixed length
# must not exceed this.
FIXED_LENGTH_FLUSH_MAX_MM = FLOOR_LOW_MM + PLATE_THIN_MM
# Corner 2, enough thread: highest floor, thickest plate.  A fixed length
# must reach at least this, after both edge breaks.  The thick plate does not
# cap it: cut flush there, the plate still holds the minimum.
FIXED_LENGTH_ENGAGEMENT_MIN_MM = FLOOR_HIGH_MM + MIN_ENGAGEMENT_MM + ENGAGEMENT_BREAKS_MM
if FIXED_LENGTH_ENGAGEMENT_MIN_MM > FLOOR_HIGH_MM + PLATE_THICK_MM:
    raise ValueError("the thick plate cannot hold the engagement minimum even when cut flush")
# No single length satisfies both corners at current bands, so each screw is
# cut to fit at assembly (MHA-DT-00) and CutLength prints as a reference. This
# raises if tightened bands ever make a fixed banded length viable.
FIXED_CUT_LENGTH_EXISTS = FIXED_LENGTH_ENGAGEMENT_MIN_MM <= FIXED_LENGTH_FLUSH_MAX_MM
if FIXED_CUT_LENGTH_EXISTS:
    raise ValueError(
        "a fixed MHA-DT-VN-61 cut length now fits both corners "
        f"({FIXED_LENGTH_ENGAGEMENT_MIN_MM:.2f}..{FIXED_LENGTH_FLUSH_MAX_MM:.2f}): "
        "print it with its band instead of a reference length"
    )

# Fit-to-hole acceptance (MHA-DT-00) in (upper, lower) _fit_deviations format:
# upper 0 means flush/never proud of MHA-DT-20 underside; lower is the max
# subflush allowance from dt_post_mount_stack. Both part engagement stacks
# spend the full allowance.
POST_SCREW_CUT_TO_FIT_BAND = (0.0, -platform.POST_SCREW_CUT_TO_FIT_SHORT)
_fit_lower, _fit_upper = deviations(POST_SCREW_CUT_TO_FIT_BAND)
if _fit_upper != 0.0:
    raise ValueError("the cut-to-fit band must top out flush: never proud")
POST_SCREW_CUT_TO_FIT_SHORT = -_fit_lower
# The acceptance prints where the part sheet delegates the cut: the CutLength
# callout, as well as the drive-train assembly step. The cut length prints
# .XX; the allowance (.015) needs .XXX, and an allowance those places would
# round is refused.
_FIT_PLACES = DRAWING_PRECISION[CUT_LENGTH_SKETCH][CUT_LENGTH_DIMENSION]
if _FIT_PLACES != mount_stack.CUT_LENGTH_PLACES:
    raise ValueError("post screw cut-length precision diverges from its nominal stack")
CUT_TO_FIT_SHORT_PLACES = 3
if not _on_inch_grid(POST_SCREW_CUT_TO_FIT_SHORT, CUT_TO_FIT_SHORT_PLACES):
    raise ValueError("the cut-to-fit allowance does not print at its places")

# The cut-to-fit nominal: MHA-DT-VN-61's own length, applied by its trim (the
# shared size row stays the supplied screw).  It is the nominal post and
# plate's flush length less the middle of the fit-to-hole allowance, at the
# length's printed places, so the model is itself a cut the sheet accepts
# (Codex P2 on #857: a typed 86.0 ended 0.33 short, outside 0.3).
CUT_LENGTH_MM = mount_stack.CUT_LENGTH_MM
CUT_SHORT_NOMINAL_MM = FLUSH_LENGTH_MM - CUT_LENGTH_MM
if not 0.0 <= CUT_SHORT_NOMINAL_MM <= POST_SCREW_CUT_TO_FIT_SHORT:
    raise ValueError(
        f"MHA-DT-VN-61 modelled length {CUT_LENGTH_MM} ends {CUT_SHORT_NOMINAL_MM:.3f} "
        f"short of the nominal MHA-DT-20 underside, outside flush to "
        f"{POST_SCREW_CUT_TO_FIT_SHORT} short"
    )

# Owner-accepted cut-to-fit engagement worst case (RV-01): cutting to each hole
# removes post floor variation, leaving thinnest plate stock minus full
# cut-to-fit allowance and both max edge breaks.
POST_MOUNT_ENGAGEMENT_WORST = round(
    platform.PLATE_THICKNESS
    - PLATE_STOCK_BAND_MM
    - POST_SCREW_CUT_TO_FIT_SHORT
    - POST_MOUNT_TAP_EDGE_BREAK
    - CUT_END_BREAK_MAX_MM,
    6,
)
POST_MOUNT_ENGAGEMENT_WORST_DIAMETERS = POST_MOUNT_ENGAGEMENT_WORST / THREAD_DIA_MM
# A MIN never rounds up: floor to two places.
POST_MOUNT_ENGAGEMENT_PRINTED = (
    math.floor(POST_MOUNT_ENGAGEMENT_WORST_DIAMETERS * 100.0) / 100.0
)
if POST_MOUNT_ENGAGEMENT_PRINTED < MIN_ENGAGEMENT_DIAMETERS:
    raise ValueError(
        f"MHA-DT-VN-61 worst-case engagement {POST_MOUNT_ENGAGEMENT_WORST:.2f} "
        f"({POST_MOUNT_ENGAGEMENT_WORST_DIAMETERS:.3f}D) is under "
        f"{MIN_ENGAGEMENT_DIAMETERS:.2f}D"
    )

# Callout states fit-to-hole acceptance and floored worst-case engagement
# (Codex P2 #857, PRRT_kwDOPHDy386mOxdw). Per Main's fleet ruling, the sheet
# prints the engagement floor directly without rule/ruling labels. Provenance:
# U37c/U41, owner rulings 2026-11-01 (RV-01) and 2026-11-24 (S2, 0.84D).
CUT_TO_FIT_CALLOUT = (
    "CUT TO FIT AT ASSEMBLY\n"
    f"END FLUSH TO {inch_text(POST_SCREW_CUT_TO_FIT_SHORT, CUT_TO_FIT_SHORT_PLACES)} SHORT\n"
    "OF MHA-DT-20 UNDERSIDE,\n"
    "NEVER PROUD,\n"
    f"ENGAGEMENT {POST_MOUNT_ENGAGEMENT_PRINTED:.2f}D MIN"
)

# Nominal cut length also clears the minimum engagement floor.
ENGAGEMENT_NOMINAL_MM = CUT_LENGTH_MM - GRIP_MM
if ENGAGEMENT_NOMINAL_MM < MIN_ENGAGEMENT_MM:
    raise ValueError(
        f"MHA-DT-VN-61 nominal engagement {ENGAGEMENT_NOMINAL_MM:.2f} is under "
        f"{MIN_ENGAGEMENT_DIAMETERS:.2f}D"
    )

# Shop modification (Main's ruling on cut end): builder starts from the stock
# 4 in screw (STOCK_LENGTH_MM, with factory tip chamfer) and trims at CutLength.
if abs(STOCK_LENGTH_MM - 4.0 * 25.4) > 1e-9:
    raise ValueError("the MSC 40923906 row is not the supplied 4 in screw")
# Factory tip chamfer: 45 deg x 0.7P (diag_mcmaster_fillister).
FACTORY_TIP_CHAMFER_MM = 0.7 * _PITCH
# Longest in-band seated assembly, cut flush, must still remove the factory tip.
LONGEST_FITTED_LENGTH_MM = FLOOR_HIGH_MM + PLATE_THICK_MM
STOCK_REACH_MARGIN_MM = (
    STOCK_LENGTH_MM - FACTORY_TIP_CHAMFER_MM - LONGEST_FITTED_LENGTH_MM
)
if STOCK_REACH_MARGIN_MM <= 0.0:
    raise ValueError("MSC 40923906 cannot reach every printed post/plate corner")
MAJOR_RADIUS_MM = THREAD_DIA_MM / 2.0
# Thread groove (same module): root flat P/8 at major minus 0.75 of sharp-V
# height, 30 deg flanks. Axial width at radius r is P/8 + (2/sqrt(3))*(r - root).
_ROOT_RADIUS_MM = MAJOR_RADIUS_MM - 0.75 * (_PITCH * math.sqrt(3.0) / 2.0)


def _groove_per_mm_mm3(section_radius_mm: float) -> float:
    """Exact groove volume removed per mm of height inside ``section_radius_mm``.

    Screw motion preserves volume, so at every radius the groove takes a
    width/pitch share of the circumference regardless of phase
    (see ``stock_anchor_geom.thread_groove_volume_per_mm_mm3``).
    """
    if section_radius_mm <= _ROOT_RADIUS_MM:
        return 0.0
    slope = 2.0 / math.sqrt(3.0)
    offset = _PITCH / 8.0 - slope * _ROOT_RADIUS_MM

    def primitive(r: float) -> float:
        return 2.0 * math.pi / _PITCH * (offset * r * r / 2.0 + slope * r**3 / 3.0)

    return primitive(section_radius_mm) - primitive(_ROOT_RADIUS_MM)


def _metal_per_mm_mm3(section_radius_mm: float) -> float:
    return math.pi * section_radius_mm**2 - _groove_per_mm_mm3(section_radius_mm)


def _simpson(function, low: float, high: float, steps: int = 64) -> float:
    """Composite Simpson: exact here, every integrand being a cubic in height."""
    width = (high - low) / steps
    total = function(low) + function(high)
    for index in range(1, steps):
        total += (4 if index % 2 else 2) * function(low + index * width)
    return total * width / 3.0


def _trim_section_radius(height_above_tip_mm: float) -> float:
    return min(
        MAJOR_RADIUS_MM,
        MAJOR_RADIUS_MM - FACTORY_TIP_CHAMFER_MM + height_above_tip_mm,
    )


# Metal the trim removes: the factory tip (a threaded 45 deg cone) plus the
# plain threaded run up to the cut.  Split where the section radius reaches
# the root, so each piece is one cubic.
_ROOT_REACHED_MM = _ROOT_RADIUS_MM - (MAJOR_RADIUS_MM - FACTORY_TIP_CHAMFER_MM)
TRIM_REMOVED_MM3 = (
    _simpson(
        lambda h: _metal_per_mm_mm3(_trim_section_radius(h)), 0.0, _ROOT_REACHED_MM
    )
    + _simpson(
        lambda h: _metal_per_mm_mm3(_trim_section_radius(h)),
        _ROOT_REACHED_MM,
        FACTORY_TIP_CHAMFER_MM,
    )
    + _metal_per_mm_mm3(MAJOR_RADIUS_MM)
    * (STOCK_LENGTH_MM - FACTORY_TIP_CHAMFER_MM - CUT_LENGTH_MM)
)
if not 0.0 < _ROOT_REACHED_MM < FACTORY_TIP_CHAMFER_MM:
    raise ValueError("the factory tip no longer cuts below the thread root")
if STOCK_LENGTH_MM - FACTORY_TIP_CHAMFER_MM <= CUT_LENGTH_MM:
    raise ValueError("the cut no longer clears the factory tip")

# --- The head's under-head edge (owner ruling 2026-11-29 (Pedro), DT-05 ---
# counterbores option C: "Add HEAD UNDERSIDE EDGE .006 MIN X 45° to
# MHA-DT-VN-61 ...; turned on the lathe (2 screws)").  The head seats on the
# MHA-DT-05 counterbore floor, whose corner prints R.005 MAX
# (dt_cone_pivot_post_spec.MOUNT_CBORE_CORNER_R_MAX), and the post turns on
# its screws in the letter-M holes, so a head can lie against the
# counterbore wall (gap 0).  MSC's drawing states no under-head edge (taken
# sharp), so that corner could lift one side of the head by its whole
# radius.  The shop chamfers the edge on the lathe: .006 MIN X 45°, the
# title block's .010 chamfer its cap.  The sheet prints both ends, .006-.010
# X 45° (ruling Q10, auto-selected after timeout 2026-12-01, owner may
# reverse; delegated ruling 2026-12-01, no precedent, owner review #2144: the title block's CHAMFER .010 MAX caps every MIN-only chamfer and
# the drawing prints that band).  The model cuts the minimum.
HEAD_EDGE_CHAMFER = 0.1524  # .006 MIN
HEAD_EDGE_CHAMFER_PLACES = 3
HEAD_EDGE_CHAMFER_LIMITS = (HEAD_EDGE_CHAMFER, edge_break_chamfer_mm(unit=UNIT))
if not all(_on_inch_grid(leg, HEAD_EDGE_CHAMFER_PLACES) for leg in HEAD_EDGE_CHAMFER_LIMITS):
    raise ValueError("the head edge chamfer does not print at its places")
HEAD_EDGE_CHAMFER_CALLOUT = (
    "HEAD UNDERSIDE EDGE "
    + "-".join(inch_text(leg, HEAD_EDGE_CHAMFER_PLACES) for leg in HEAD_EDGE_CHAMFER_LIMITS)
    + " X 45\u00b0"
)

# The ruling's pushed-head check: the head against the counterbore wall
# (gap 0), its least chamfer covers the largest floor corner by the .001 the
# shop reads (tolerance-policy.md), so the head's flat lies on the floor right
# out to its chamfer (cone_land_key.seat_lift_mm: no lift).
HEAD_EDGE_CORNER_MARGIN_MM = HEAD_EDGE_CHAMFER_LIMITS[0] - post.MOUNT_CBORE_CORNER_R_MAX
HEAD_PUSHED_SEAT_LIFT_MM = seat_lift_mm(
    post.MOUNT_CBORE_CORNER_R_MAX, HEAD_EDGE_CHAMFER_LIMITS[0], 0.0
)
if HEAD_EDGE_CORNER_MARGIN_MM < 0.0254 - 1e-9 or HEAD_PUSHED_SEAT_LIFT_MM > 0.0:
    raise AssertionError(
        f"MHA-DT-VN-61's least head edge {HEAD_EDGE_CHAMFER_LIMITS[0]:.4f} mm is not "
        f".001 over MHA-DT-05's floor corner R {post.MOUNT_CBORE_CORNER_R_MAX:.4f} mm: "
        f"the pushed head lifts {HEAD_PUSHED_SEAT_LIFT_MM:.4f} mm"
    )

# The head's bearing on the counterbore floor, at the printed worst (the
# ruling: "bearing ring ~.037 checked"): the head at MSC's least Ø.389
# (SUPPLIER_HEAD_OD) with its chamfer at the .010 cap, over the letter-M
# hole at its DRILLED HOLES largest with the post title block's largest break
# on its mouth.  The owner's ~.037 is centred at the head's Ø.414.
_HEAD_FLAT_R_MIN_MM = (
    SUPPLIER_HEAD_OD.lower_in * MM_PER_IN / 2.0 - HEAD_EDGE_CHAMFER_LIMITS[1]
)
MOUNT_HOLE_DIA_MAX_MM = post.ATTACHMENT_THRU_DIA + drilled_oversize_mm(unit=_POST_UNIT)
_HOLE_MOUTH_R_MAX_MM = MOUNT_HOLE_DIA_MAX_MM / 2.0 + max(
    edge_break_radius_mm(unit=_POST_UNIT), edge_break_chamfer_mm(unit=_POST_UNIT)
)
# (a) Centred: the ring all round, against the 0.5 mm a side MHA-DT-20's
# hold-down screw heads bear on (dt_cone_swing_platform_spec.
# HOLDDOWN_HEAD_BEARING), the drive train's one stated head-bearing figure.
HEAD_BEARING_FLOOR_MM = 0.5
HEAD_BEARING_CENTRED_MM = _HEAD_FLAT_R_MIN_MM - _HOLE_MOUTH_R_MAX_MM
if HEAD_BEARING_CENTRED_MM < HEAD_BEARING_FLOOR_MM:
    raise AssertionError(
        f"MHA-DT-VN-61's head bears {HEAD_BEARING_CENTRED_MM:.3f} mm a side on "
        f"MHA-DT-05's floor, under {HEAD_BEARING_FLOOR_MM}"
    )
# (b) Pushed: the thinnest shank (class 2A minimum major) across the largest
# hole carries the head that far off the hole's axis, so on the far side the
# head's flat hangs over the mouth.  The arc of its outer edge over the mouth
# stays under half a turn: the head still bears on both sides of its own
# axis and cannot tip into the hole.
HEAD_SHANK_FLOAT_MAX_MM = shank_float_max_mm(MOUNT_HOLE_DIA_MAX_MM, THREAD)


def _arc_over_mouth_deg(flat_r_mm: float, mouth_r_mm: float, offset_mm: float) -> float:
    """Degrees of a circle of radius ``flat_r_mm``, centred ``offset_mm`` off
    the axis of a mouth of radius ``mouth_r_mm``, that lie over the mouth."""
    if offset_mm <= 0.0:
        return 360.0 if flat_r_mm < mouth_r_mm else 0.0
    cosine = (mouth_r_mm**2 - flat_r_mm**2 - offset_mm**2) / (2.0 * flat_r_mm * offset_mm)
    if cosine <= -1.0:
        return 0.0
    if cosine >= 1.0:
        return 360.0
    return 2.0 * (180.0 - math.degrees(math.acos(cosine)))


HEAD_PUSHED_OVERHANG_ARC_DEG = _arc_over_mouth_deg(
    _HEAD_FLAT_R_MIN_MM, _HOLE_MOUTH_R_MAX_MM, HEAD_SHANK_FLOAT_MAX_MM
)
if HEAD_PUSHED_OVERHANG_ARC_DEG >= 180.0:
    raise AssertionError(
        f"the pushed MHA-DT-VN-61 head hangs {HEAD_PUSHED_OVERHANG_ARC_DEG:.1f} deg "
        "of its edge over the letter-M hole's mouth: it can tip"
    )

# Rule 7 note: no dimensions, tolerances, or installation sequence (CutLength
# and CUT_TO_FIT_CALLOUT carry the fit-to-hole acceptance).
MANUFACTURING_NOTES = (
    "UNDIMENSIONED PURCHASED GEOMETRY IS REFERENCE."
)

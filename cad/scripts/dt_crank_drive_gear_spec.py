r"""Dimensional contract shared by ``build_dt_crank_drive_gear.py`` and
``draw_dt_crank_drive_gear.py``.

Dark steel 64T gear at the cone set's large end. Its inclined straight teeth
accommodate the crossed axis of the straight 16T crank pinion (4:1 reduction).

Under ``cad/docs/drawing-guidelines.md``, the six blank, bore, and entry sizes
(outside diameter, face width, round bore, keyway width and T, south bore
chamfer) are native model dimensions with their own decimal places and bands;
the tooth system stays in the gear-data block (rule 7) with generating numbers
marked REF.

Pure data with no SolidWorks/COM imports. ``test_dt_crank_drive_gear_drawing.py``
verifies offline that marked/toleranced model dimensions match the drawing keeps.
"""

from __future__ import annotations

import math

import _config
import cone_land_key
import cone_line
from gear_face_band import GEAR_FACE_WIDTH_BAND
import cone_shaft_land_bands
import gear_seat_fit
from _package_units import drawing_unit
from _printed_tolerance import printed_band_mm, printed_deviations
from _surface_finish import SurfaceFinishControl
from stock_form_cutter import (
    StockFormProfile,
    template_for_teeth,
    translation_for_pitch_tooth_thickness,
    translation_for_tangent_span,
)
from gear_seat_fit import GEAR_SEAT_CLEARANCE, seat_bore_band
from straight_gash import StraightGash, midface_gap_azimuth_rad


MM_PER_IN = 25.4
# #290: the registry row's drawing_unit (in) is this sheet's unit; the bands,
# places and gear-data text below are authored for it.
UNIT = drawing_unit("parts/dt-crank-drive-gear", _config.parts("dt-crank-drive-gear"))


def inch_text(value_mm: float, places: int) -> str:
    """``value_mm`` as decimal-inch print text: ``.375``, ``2.797``."""
    text = f"{value_mm / MM_PER_IN:.{places}f}"
    return text[1:] if text.startswith("0.") else text.replace("-0.", "-.")


def floor_inch_mm(value_mm: float, places: int) -> float:
    """``value_mm`` floored to the ``places``-place inch grid, in mm."""
    scale = 10.0**places
    return round(math.floor(round(value_mm / MM_PER_IN * scale, 6)) / scale * MM_PER_IN, 9)


TEETH = 64

# Straight teeth inclined to the 64T axis by the cone-shaft incline, right hand
# (owner ruling 2026-11-10 on #2332, option A). The straight 16T mate shares the
# configured normal-pitch cutter system, and the crossing equals the cone incline
# because the crankshaft stays parallel to the cylinders.
TOOTH_INCLINATION_DEG = cone_line.INCLINE_DEG

# Face width. On the restored v36 MHA-DT-05 casting, the crank boss north face
# is the collar tangent plane, keeping the 64T south face (seated on MHA-DT-04's
# thrust collar) at the #1126 ruling station: 1.5 north of the 8.0 layout face
# at station 19.9 (crank_boss_rim holds MHA-DT-05 north features off it). Under
# the solid-stack ruling (user ruling 2026-09-28, dt_cone_gear_stack), the 64T
# extends north to bear on T120's south face, floored to 4 mm places (un-snapped
# to inch so it meets T120 directly; printed rounded to 4 inch places).
# FACE_WIDTH_BAND holds the +/-.001 in limits about the printed .XXXX as model
# deviations for stack checks.
LAYOUT_REFERENCE_FACE_WIDTH = 10.0
LAYOUT_CENTRE_STATION = (
    cone_line.SHAFT_T120_STATION
    - (cone_line.CONE_FACE_STATION_REFERENCE + LAYOUT_REFERENCE_FACE_WIDTH) / 2.0
    - 0.1
)
LAYOUT_FACE_WIDTH = 8.0
SOUTH_FACE_SHIFT_NORTH = 1.5
FACE_WIDTH = round(
    cone_line.SHAFT_T120_STATION
    + cone_line.CONE_FACE_STATION_REFERENCE / 2.0
    - math.floor(cone_line.SEAT_PITCH * 1e4) / 1e4
    - (LAYOUT_CENTRE_STATION - LAYOUT_FACE_WIDTH / 2.0 + SOUTH_FACE_SHIFT_NORTH),
    4,
)
FACE_WIDTH_PLACES = 4
_face_lower, _face_upper = printed_deviations(
    FACE_WIDTH,
    FACE_WIDTH_PLACES,
    (GEAR_FACE_WIDTH_BAND[1], GEAR_FACE_WIDTH_BAND[0]),  # +/-.001 in, the cone gears' own
    unit=UNIT,
)
FACE_WIDTH_BAND = (_face_upper, _face_lower)  # (upper, lower), printed limits
# The centre sits CENTRE_SHIFT_NORTH north of the 19.9 layout station.
CENTRE_SHIFT_NORTH = SOUTH_FACE_SHIFT_NORTH + (FACE_WIDTH - LAYOUT_FACE_WIDTH) / 2.0
if not LAYOUT_FACE_WIDTH - SOUTH_FACE_SHIFT_NORTH < FACE_WIDTH < LAYOUT_FACE_WIDTH:
    raise AssertionError(
        f"64T face {FACE_WIDTH} must grow past the #1126 6.5 face "
        f"and stay inside the {LAYOUT_FACE_WIDTH} layout face"
    )

# Both gears use the same standard normal-pitch/pressure-angle system.
# Form milling uses a 14-16T cutter for the straight pinion and a 55-134
# virtual-tooth cutter for the inclined 64T (z / cos(beta)^3 matches the
# normal-section pitch curvature of a helix).
NORMAL_MODULE_MM = _config.machine("gear_train", "crank_drive_normal_module_mm")
_COS_INCLINE = math.cos(math.radians(TOOTH_INCLINATION_DEG))
CUTTER_DIAMETRAL_PITCH = MM_PER_IN / NORMAL_MODULE_MM
CUTTER_PRESSURE_ANGLE_DEG = _config.machine(
    "gear_train", "crank_drive_pressure_angle_deg"
)
DIAMETRAL_PITCH = CUTTER_DIAMETRAL_PITCH * _COS_INCLINE
PRESSURE_ANGLE_DEG = math.degrees(
    math.atan(math.tan(math.radians(CUTTER_PRESSURE_ANGLE_DEG)) / _COS_INCLINE)
)
MODULE_MM = MM_PER_IN / DIAMETRAL_PITCH  # transverse
PITCH_DIA = TEETH / DIAMETRAL_PITCH * MM_PER_IN
# The finite #2 master retains standard normal root placement. The actual
# blank is turned down to support every published manufacturing corner.
DEDENDUM_FACTOR = 1.25

# Right-hand tooth: azimuth advances CCW about +z as z increases
# (straight_gash: d = cos(beta)*z + sin(beta)*t). Stated explicitly in the
# gear-data block to prevent mirroring errors.
TOOTH_HAND = "RIGHT HAND"

# Form-cutter selection uses the equivalent normal-section virtual tooth count.
CUTTER_TEMPLATE = template_for_teeth(
    TEETH / _COS_INCLINE**3, CUTTER_DIAMETRAL_PITCH, CUTTER_PRESSURE_ANGLE_DEG
)
CUTTER_NUMBER = CUTTER_TEMPLATE.cutter_number
CUTTER_TEETH_RANGE = CUTTER_TEMPLATE.teeth_range
VIRTUAL_TEETH = TEETH / _COS_INCLINE**3
# Inclination prints at 1 decimal place under the title block's +/-1 deg. A
# setting error d(beta) shifts normal pitch by p_t * sin(beta) * d(beta)
# (0.013 mm at 1 deg), inside crank_mesh_stack.standard_check mid-face
# worst-corner backlash. Across the face, tooth-line twist makes the south-face
# closing corner negative at +/-1 deg (crank_mesh_stack.station_checks, #2332
# study). Delegated ruling 2026-11-17 on #2481 (option B, pending owner review
# on #2144): keep +/-1 deg, verify mesh by hand at assembly (MHA-DT-00 full
# turn before pinning 16T), and if binding occurs recut the 16T with each tooth
# gap .004 in wider at the same depth.
TOOTH_INCLINATION_TOLERANCE_DEG = 1.0
TOOTH_INCLINATION_PLACES = 1
GEAR_DATA_REFERENCE_PLACES = 3

# Blank OD prints as a native dimension (turned before gear cutting). User
# ruling 2026-09-26 (#906): +/-0.10 mm (+/-.004 in on #290 inch sheet), held
# with a micrometer. Fixed-center mesh (user ruling 2026-09-28):
# crank_mesh_stack books this band in TIP_ROOT_BAND_RADIAL, and crank_boss_rim
# applies half of it toward MHA-DT-05.
OUTSIDE_DIA_TOLERANCE_MM = 0.1016
OUTSIDE_DIA_PLACES = 3
# Critical tooth-cutting setup, indicated to the finished bore. This process
# limit is shared by both shop gears; it is not an AGMA/form accuracy class.
TOOTH_RUNOUT_TIR_MM = _config.fit("crank_mesh", "tooth_cutting_runout_tir_mm")
# Native flank-probe fidelity bound for _straight_gash_gear (not a machining
# tolerance): 1/10 of TIR/2 radial eccentricity = TIR/20 (0.0025 mm at 0.05
# TIR). Wrong hand, inclination, crossing, or seed shifts a 3/4-face flank by
# tenths of a millimeter or more.
NATIVE_FLANK_BOUND_MM = TOOTH_RUNOUT_TIR_MM / 20.0

# Finite-support-qualified tooth geometry (not a crossed-mesh certificate).
# Deviations are from standard-depth pitch thickness and are thin-only (Main
# ruling 2026-10-10) so the fixed-center closing corner keeps positive
# backlash; the CAD model sits at the maximum-material limit (matching 16T).
#
# Printed tooth data (thickness, span, root, plunge, tip support) come from
# StockFormProfile's normal-section screw model at TOOTH_INCLINATION_DEG. At
# the crossing station the straight tooth space matches that normal section,
# and its transverse section differs from the screw model by under 3 um
# (test_straight_gash), inside the .0001 in span printing grid.
TOOTH_THICKNESS_DEVIATIONS = tuple(
    _config.fit("crank_mesh", "gear64_tooth_thickness_deviations_mm")
)
_STANDARD_TRANSLATION_MM = PITCH_DIA / 2.0 - CUTTER_TEMPLATE.pitch_radius_mm
STANDARD_TRANSVERSE_TOOTH_THICKNESS = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, _STANDARD_TRANSLATION_MM, TOOTH_INCLINATION_DEG
).pitch_tooth_thickness_mm
STOCK_TOOL_TRANSLATION_MM = translation_for_pitch_tooth_thickness(
    TEETH, CUTTER_TEMPLATE,
    STANDARD_TRANSVERSE_TOOTH_THICKNESS + max(TOOTH_THICKNESS_DEVIATIONS),
    TOOTH_INCLINATION_DEG,
)
_PITCH_PROBE = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, STOCK_TOOL_TRANSLATION_MM, TOOTH_INCLINATION_DEG
)
TRANSVERSE_CIRCULAR_TOOTH_THICKNESS = _PITCH_PROBE.pitch_tooth_thickness_mm
BASE_TANGENT_SPAN_TEETH = math.floor(TEETH * CUTTER_PRESSURE_ANGLE_DEG / 180.0 + 0.5)
BASE_TANGENT_SPAN_PLACES = 4
_SPAN_SCALE = 10**BASE_TANGENT_SPAN_PLACES
_RAW_TRANSLATIONS = tuple(
    translation_for_pitch_tooth_thickness(
        TEETH, CUTTER_TEMPLATE, STANDARD_TRANSVERSE_TOOTH_THICKNESS + deviation,
        TOOTH_INCLINATION_DEG,
    )
    for deviation in reversed(TOOTH_THICKNESS_DEVIATIONS)
)
_RAW_SPANS = tuple(
    StockFormProfile(TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, value, TOOTH_INCLINATION_DEG)
    .tangent_span_mm(BASE_TANGENT_SPAN_TEETH, normal_plane=True)
    for value in _RAW_TRANSLATIONS
)
BASE_TANGENT_SPAN_MM = _PITCH_PROBE.tangent_span_mm(
    BASE_TANGENT_SPAN_TEETH, normal_plane=True
)
# Round both limits up onto the printed inch grid: lower limit inward to keep
# the source's minimum thickness, upper limit outward so the modeled nominal
# (maximum-material tooth) stays inside the printed band.
BASE_TANGENT_SPAN_LIMITS_MM = tuple(
    math.ceil(round(span / MM_PER_IN * _SPAN_SCALE, 6)) / _SPAN_SCALE * MM_PER_IN
    for span in (min(_RAW_SPANS), max(_RAW_SPANS))
)
# Extra search margin for root-finding only; printed span endpoints define the
# accepted tool-translation interval.
_INVERSE_BRACKET = (
    min(_RAW_TRANSLATIONS) - NORMAL_MODULE_MM / 100.0,
    max(_RAW_TRANSLATIONS) + NORMAL_MODULE_MM / 100.0,
)
STOCK_TOOL_TRANSLATION_LIMITS_MM = tuple(
    translation_for_tangent_span(
        TEETH, CUTTER_TEMPLATE, span, BASE_TANGENT_SPAN_TEETH, TOOTH_INCLINATION_DEG,
        translation_bounds_mm=_INVERSE_BRACKET,
    )
    for span in BASE_TANGENT_SPAN_LIMITS_MM
)
_CORNER_PROBES = tuple(
    StockFormProfile(TEETH, CUTTER_TEMPLATE, PITCH_DIA / 2.0, value, TOOTH_INCLINATION_DEG)
    for value in STOCK_TOOL_TRANSLATION_LIMITS_MM
)
# Floored to the .001 in printing grid so printed size equals the model.
OUTSIDE_DIA = floor_inch_mm(
    2.0 * min(profile.support_radius_max_mm for profile in _CORNER_PROBES)
    - OUTSIDE_DIA_TOLERANCE_MM,
    OUTSIDE_DIA_PLACES,
)
STOCK_PROFILE = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, OUTSIDE_DIA / 2.0, STOCK_TOOL_TRANSLATION_MM, TOOTH_INCLINATION_DEG
)
ROOT_DIA_MIN = 2.0 * STOCK_PROFILE.root_radius_min_mm
ROOT_DIA_MAX = 2.0 * STOCK_PROFILE.root_radius_max_mm
ROOT_DIA = ROOT_DIA_MIN
WHOLE_DEPTH = STOCK_PROFILE.blank_radius_mm - STOCK_PROFILE.root_radius_min_mm
TOOL_PLUNGE_MM = STOCK_PROFILE.plunge_mm

# Straight tooth space (straight_gash). Each space matches the cutter form at
# TOOTH_SPACE_CROSSING north of the south (collar, z = 0) face; elsewhere it
# diverges from the screw model by (1 - rho/R) of its tangential shift (zero on
# the pitch circle). The 16T bears on the south edge where the axes cross in
# plan (crank_mesh_stack.centre_at_station). Setting the crossing a quarter
# face north of the collar face (middle of the south half-face, on the printed
# .XX grid) keeps it within that half-face across the title-block band.
TOOTH_SPACE_CROSSING_PLACES = 2
TOOTH_SPACE_CROSSING = (
    round(FACE_WIDTH / 4.0 / MM_PER_IN, TOOTH_SPACE_CROSSING_PLACES) * MM_PER_IN
)
_CROSSING_ROW = printed_band_mm(TOOTH_SPACE_CROSSING_PLACES, unit=UNIT)
if not 0.0 < TOOTH_SPACE_CROSSING - _CROSSING_ROW < TOOTH_SPACE_CROSSING + _CROSSING_ROW < FACE_WIDTH / 2.0:
    raise AssertionError("the tooth-space crossing band leaves the south half-face")
# Cutter profile extended 0.05 mm past the tip so every blank-cylinder point
# lies inside cutter form (required by StraightGash.removed_volume_mm3); tip
# support remains 0.19 mm beyond that.
TOOTH_SPACE_FORM = StockFormProfile(
    TEETH, CUTTER_TEMPLATE, OUTSIDE_DIA / 2.0 + 0.05, STOCK_TOOL_TRANSLATION_MM, 0.0
)
# Seed space clocked so a tooth is centered on +X at the pitch circle at
# mid-face (the phase the assembly meshes against the 16T).
TOOTH_SPACE = StraightGash(
    TOOTH_INCLINATION_DEG,
    TOOTH_SPACE_CROSSING,
    midface_gap_azimuth_rad(
        TEETH, PITCH_DIA / 2.0, TOOTH_INCLINATION_DEG, TOOTH_SPACE_CROSSING, FACE_WIDTH
    ),
    FACE_WIDTH,
    OUTSIDE_DIA / 2.0,
)


def stock_profile(
    *, outside_dia_mm: float | None = None, tooth_thickness_mm: float | None = None
) -> StockFormProfile:
    """Actual finite normal-tool form; thickness selects total radial translation."""
    translation = (
        STOCK_TOOL_TRANSLATION_MM if tooth_thickness_mm is None
        else translation_for_pitch_tooth_thickness(
            TEETH, CUTTER_TEMPLATE, tooth_thickness_mm, TOOTH_INCLINATION_DEG
        )
    )
    return StockFormProfile(
        TEETH, CUTTER_TEMPLATE,
        (OUTSIDE_DIA if outside_dia_mm is None else outside_dia_mm) / 2.0,
        translation, TOOTH_INCLINATION_DEG,
    )


STOCK_PROFILE_CORNERS = tuple(
    (
        f"span {span_side}, outside diameter {od_side}",
        StockFormProfile(
            TEETH, CUTTER_TEMPLATE, (OUTSIDE_DIA + od_deviation) / 2.0,
            translation, TOOTH_INCLINATION_DEG,
        ),
    )
    for span_side, translation in zip(("lower", "upper"), STOCK_TOOL_TRANSLATION_LIMITS_MM)
    for od_side, od_deviation in (
        ("lower", -OUTSIDE_DIA_TOLERANCE_MM), ("upper", OUTSIDE_DIA_TOLERANCE_MM)
    )
)

# The Ø9.525 MHA-DT-04 land-1 gear seat. This shared spec owns its nominal,
# round slide-fit clearance and the 1/16 keyway's numbers without pulling the
# part builder into drawing recipes.
BORE_DIA = 0.375 * MM_PER_IN  # 9.525
if abs(BORE_DIA - cone_land_key.LAND_DIA_MM) > 1e-9:
    raise AssertionError("the 64T bore no longer matches the keyed land 1")

# A printable slide fit on the land-1 gear seat. BoreDia sets radial runout;
# the key in the +X keyway (owner decision C1 keyed, 2026-11-09, PR #1992)
# carries the drive. No joining compound is involved.
_LAND_UPPER, _LAND_LOWER = cone_shaft_land_bands.SECTION_DIA_BANDS[1]
if (_LAND_UPPER, _LAND_LOWER) != cone_shaft_land_bands.GEAR_SEAT_BAND:
    raise AssertionError("the 64T no longer rides a gear-seat land")
BORE_DIA_BAND = seat_bore_band(cone_shaft_land_bands.GEAR_SEAT_BAND)
BORE_DIAMETRAL_CLEARANCE = (
    round(BORE_DIA_BAND[1] - _LAND_UPPER, 6),
    round(BORE_DIA_BAND[0] - _LAND_LOWER, 6),
)
if BORE_DIAMETRAL_CLEARANCE != GEAR_SEAT_CLEARANCE:
    raise AssertionError("64T bore lost its round slide-fit clearance")

# Broached 1/16 keyway on local +X for the MHA-DT-VN-71 key in MHA-DT-04's
# land-1 keyseat. Width and T (ANSI B17.1) come from cone_land_key.
# KEYWAY_WIDTH_BAND is analysis-only (used by the web check below); the sheet
# prints width as REF and governs it by key trial (draw_dt_crank_drive_gear;
# machinist review r1, farm run 20261124T110807008Z).
KEYWAY_WIDTH = cone_land_key.KEYWAY_WIDTH_MM
KEYWAY_WIDTH_BAND = cone_land_key.KEYWAY_WIDTH_BAND
KEYWAY_T = cone_land_key.KEYWAY_T_MM
KEYWAY_T_BAND = cone_land_key.KEYWAY_T_BAND
KEYWAY_PLACES = cone_land_key.KEYWAY_PLACES
# Nominal distance of keyway top from bore axis on +X.
KEYWAY_TOP_OFFSET = cone_land_key.keyway_top_offset_mm(BORE_DIA)

# Web under the keyway: keyway top corner at print limits vs minimum root
# circle (rule 17 target: .080 in).
WEB_TARGET_MM = 0.080 * MM_PER_IN
KEYWAY_CORNER_RADIUS_MAX = cone_land_key.hub_keyway_corner_radius_max_mm(
    BORE_DIA + BORE_DIA_BAND[1]
)
KEYWAY_WEB_MIN = ROOT_DIA_MIN / 2.0 - KEYWAY_CORNER_RADIUS_MAX
if KEYWAY_WEB_MIN < WEB_TARGET_MM:
    raise AssertionError(
        f"64T web over the keyway {KEYWAY_WEB_MIN:.4f} mm is under the "
        f"{WEB_TARGET_MM:.4f} mm rule-17 target"
    )

# MHA-DT-04 land-1 root into its thrust collar, mirrored here to avoid an
# import cycle with dt_cone_gear_shaft_spec; the offline drawing test
# cross-checks this against COLLAR_ROOT_RADIUS_MAX.
_SHAFT_COLLAR_ROOT_RADIUS_MAX = 0.0508  # .002
# South bore chamfer clears the collar root so the south face seats flat. Uses
# the title block's .XX band (machinist review r1 #1641, rule 4: larger nominal
# with general tolerance). The keyway breaks through the chamfer on +X; the key
# stops KEY_END_SET short of the collar.
BORE_SOUTH_CHAMFER = 1.524  # .06
BORE_SOUTH_CHAMFER_PLACES = 2
# General-tolerance limits for the chamfer leg (no authored fit band).
_CHAMFER_ROW = printed_band_mm(BORE_SOUTH_CHAMFER_PLACES, unit=UNIT)
BORE_SOUTH_CHAMFER_MIN = BORE_SOUTH_CHAMFER - _CHAMFER_ROW
BORE_SOUTH_CHAMFER_MAX = BORE_SOUTH_CHAMFER + _CHAMFER_ROW
if BORE_SOUTH_CHAMFER_MIN <= _SHAFT_COLLAR_ROOT_RADIUS_MAX:
    raise AssertionError("the south bore chamfer no longer clears the collar root")

# Verify the chamfer mouth stays inside the collar's outer bearing annulus at
# worst case (5/8-in stock lower bound vs max bore/chamfer). Mirrored here to
# avoid an import cycle with dt_cone_gear_shaft_spec; cross-checked in tests.
_COLLAR_MIN_R = (0.625 * MM_PER_IN - 0.002 * MM_PER_IN) / 2.0
_BORE_MAX_R = (
    BORE_DIA + gear_seat_fit.seat_bore_band(cone_shaft_land_bands.GEAR_SEAT_BAND)[0]
) / 2.0
COLLAR_BEARING_ANNULUS = _COLLAR_MIN_R - (_BORE_MAX_R + BORE_SOUTH_CHAMFER_MAX)
if COLLAR_BEARING_ANNULUS <= 0:
    raise AssertionError("the chamfer reaches the collar's bearing outer rim")
BORE_ENGAGEMENT_MIN = FACE_WIDTH + FACE_WIDTH_BAND[1] - BORE_SOUTH_CHAMFER_MAX

# No roughness symbols: the keyed seat bore does not run (rule 6; machinist
# review r1 of #1641, all three runs), and the title block covers teeth and end
# faces.
SURFACE_FINISHES: tuple[SurfaceFinishControl, ...] = ()

# Marked-dimension contract: feature -> parametric dimension names shown on the
# print. build_dt_crank_drive_gear marks these; draw_dt_crank_drive_gear keeps
# their union across per-view keep maps.
#
# OutsideDiaReference is a construction sketch whose single driving dimension
# carries the blank OD band independently of the tooth-cut recipe
# (drawing-simplicity-policy.md). Inclination, hand, and crossing station live
# in the gear-data block because no view shows a tooth line on a drawn edge
# (machinist review of farm proof r3 on #2482 rejected an angle between
# construction rays in the bore).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "OutsideDiaReference": {"OutsideDia"},
    "GearBlank": {"FaceWidth"},
    "BoreProfile": {"BoreDia", "KeywayWidth", "KeywayT"},
    "BoreSouthChamfer": {"BoreSouthChamferSize"},
}

# Model-authored decimal places (drawing-simplicity-policy.md):
# build_dt_crank_drive_gear stamps these via _drawing_precision, and the
# drawing verifies GetPrimaryPrecision2() on import.
# - 4 places: BoreDia (reamed), KeywayWidth (REF), KeywayT (banded), FaceWidth
#   (+/- .001 stack member; south face seats on collar so tolerance shifts the
#   north face).
# - 3 places: OutsideDia (+/-.004).
# - 2 places: BoreSouthChamferSize (title-block .XX).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "OutsideDiaReference": {"OutsideDia": OUTSIDE_DIA_PLACES},
    "GearBlank": {"FaceWidth": FACE_WIDTH_PLACES},
    "BoreProfile": {"BoreDia": 4, "KeywayWidth": KEYWAY_PLACES, "KeywayT": KEYWAY_PLACES},
    "BoreSouthChamfer": {"BoreSouthChamferSize": BORE_SOUTH_CHAMFER_PLACES},
}

# Flat precision map read back off the sheet; ensures unique names across
# features and explicit precision on every marked dimension.
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: decimals
    for dimensions in DRAWING_PRECISION.values()
    for name, decimals in dimensions.items()
}
if len(DRAWING_PRECISION_BY_NAME) != sum(
    len(dimensions) for dimensions in DRAWING_PRECISION.values()
):
    raise AssertionError("two features share a drawing-precision dimension name")
for _feature, _dimensions in DRAWING_PRECISION.items():
    _unmarked = sorted(set(_dimensions) - DRAWING_DIMENSIONS.get(_feature, set()))
    if _unmarked:
        raise AssertionError(
            f"{_feature}: precision authored for unmarked dimensions {_unmarked}"
        )

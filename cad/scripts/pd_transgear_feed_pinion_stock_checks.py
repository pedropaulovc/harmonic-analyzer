"""Stock-form cutter end-envelope and toothspace-gauge checks for MHA-PD-10 / MHA-PD-17.

Check-only module (#1637): kept out of ``pd_transgear_feed_pinion_spec`` and
``pd_transgear_disc_hub_spec`` so geometry-only consumers (shared vendor chain
links, wires, and disc screws) do not inherit ``paper_drive_stock_envelope`` or
``paper_drive_stock_inspection`` in their cache-key closures.
"""

from __future__ import annotations

import math

import pd_transgear_disc_hub_spec as HUB
import pd_transgear_feed_pinion_spec as SLEEVE
from paper_drive_stock_envelope import (
    cutter_end_section_area_bounds_mm2,
    cutter_end_volume_bounds_mm3,
)
from paper_drive_stock_inspection import toothspace_gauge_contact_mm
from stock_form_cutter import StockFormProfile

# Numerical integration interval widths (distinct from part tolerances).
ENDCUT_VOLUME_ERROR_MM3 = 0.02
STEP_SEAT_AREA_ERROR_MM2 = 0.002


def endcut_volume_bounds_mm3(
    *,
    profile: StockFormProfile = SLEEVE.STOCK_PROFILE,
    face_width_mm: float = SLEEVE.FACE_WIDTH,
    full_depth_mm: float = SLEEVE.FULL_DEPTH,
    boss_radius_mm: float = SLEEVE.BOSS_DIA / 2.0,
    overall_length_mm: float = SLEEVE.OVERALL_LENGTH,
    absolute_error_mm3: float = ENDCUT_VOLUME_ERROR_MM3,
) -> tuple[float, float]:
    """Single indexed gap's extra endcut behind its straight axial pass."""
    if profile.teeth != SLEEVE.TEETH or profile.template != SLEEVE.CUTTER_TEMPLATE:
        raise ValueError("feed end-envelope requires its declared stock master")
    if not 0.0 < full_depth_mm < face_width_mm < overall_length_mm:
        raise ValueError("invalid straight-pass/face/boss stations")
    intervals = (
        (profile.blank_radius_mm, 0.0, face_width_mm - full_depth_mm),
        (
            boss_radius_mm,
            face_width_mm - full_depth_mm,
            overall_length_mm - full_depth_mm,
        ),
    )
    bounds = [
        cutter_end_volume_bounds_mm3(
            profile,
            SLEEVE.CUTTER_DIA_MAX,
            outer_radius_mm=radius,
            inner_radius_mm=0.0,
            start_offset_mm=start,
            end_offset_mm=end,
            absolute_error_mm3=absolute_error_mm3 / 2.0,
        )
        for radius, start, end in intervals
    ]
    return (
        max(0.0, math.nextafter(math.fsum(row[0] for row in bounds), -math.inf)),
        math.nextafter(math.fsum(row[1] for row in bounds), math.inf),
    )


def step_seat_area_bounds_mm2(
    inner_radius_mm: float,
    outer_radius_mm: float,
    *,
    profile: StockFormProfile = SLEEVE.STOCK_PROFILE,
    station_mm: float = SLEEVE.FACE_WIDTH,
    full_depth_mm: float = SLEEVE.FULL_DEPTH,
    absolute_error_mm2: float = STEP_SEAT_AREA_ERROR_MM2,
) -> tuple[float, float]:
    """Retained annular step material after all finite end-envelope gaps."""
    if profile.teeth != SLEEVE.TEETH or profile.template != SLEEVE.CUTTER_TEMPLATE:
        raise ValueError("feed step envelope requires its declared stock master")
    outer = min(outer_radius_mm, profile.blank_radius_mm)
    if not (
        math.isfinite(inner_radius_mm)
        and math.isfinite(outer_radius_mm)
        and 0.0 <= inner_radius_mm <= outer
        and math.isfinite(station_mm)
        and math.isfinite(full_depth_mm)
        and station_mm >= full_depth_mm >= 0.0
    ):
        raise ValueError("invalid step annulus or end-envelope station")
    if inner_radius_mm == outer:
        return 0.0, 0.0
    lower_cut, upper_cut = cutter_end_section_area_bounds_mm2(
        profile,
        SLEEVE.CUTTER_DIA_MAX,
        outer_radius_mm=outer,
        inner_radius_mm=inner_radius_mm,
        offset_mm=station_mm - full_depth_mm,
        absolute_error_mm2=absolute_error_mm2 / profile.teeth,
    )
    annulus = math.pi * (outer * outer - inner_radius_mm * inner_radius_mm)
    padding = 256 * math.ulp(annulus)
    return (
        max(
            0.0,
            math.nextafter(annulus - profile.teeth * upper_cut - padding, -math.inf),
        ),
        min(
            annulus,
            math.nextafter(annulus - profile.teeth * lower_cut + padding, math.inf),
        ),
    )


for _profile in SLEEVE.manufactured_profiles():
    toothspace_gauge_contact_mm(_profile, SLEEVE.TOOTHSPACE_GAUGE_DIA_MM)

# A real form cutter leaves partial-depth gaps at the step. Use the sleeve
# owner's bounded end-envelope sections, never a full-depth ideal involute.
# Compare every printed setting/tip/step/full-depth corner on the common
# contact annulus; smaller step-minus-depth and inward tool translation can
# only remove more of that annulus.  The sleeve prints only its full depth's
# MIN and the run-out's MAX, past the step, so the deepest corner is full
# depth at the step itself: the whole form gap, whatever cutter cut it.
SEAT_AREA_BOUNDS = tuple(
    step_seat_area_bounds_mm2(
        HUB.SEAT_INNER_R,
        HUB.SEAT_CONTACT_R,
        profile=profile,
        station_mm=station,
        full_depth_mm=min(full_depth, station),
    )
    for profile in SLEEVE.manufactured_profiles()
    for station in (
        SLEEVE.FACE_WIDTH - SLEEVE.FACE_WIDTH_BAND,
        SLEEVE.FACE_WIDTH + SLEEVE.FACE_WIDTH_BAND,
    )
    for full_depth in (SLEEVE.FULL_DEPTH_MIN, SLEEVE.FULL_DEPTH_MAX)
)
SEAT_CONTACT_AREA_BOUNDS = (
    min(lower for lower, _upper in SEAT_AREA_BOUNDS),
    min(upper for _lower, upper in SEAT_AREA_BOUNDS),
)
SEAT_CONTACT_AREA = SEAT_CONTACT_AREA_BOUNDS[0]
if not 0.0 < SEAT_CONTACT_AREA <= SEAT_CONTACT_AREA_BOUNDS[1] <= HUB.SEAT_ANNULUS_AREA:
    raise AssertionError("the finite cutter leaves no bounded spigot seat")
SEAT_ISLAND_FRACTION = SEAT_CONTACT_AREA / HUB.SEAT_ANNULUS_AREA

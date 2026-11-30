"""Paper-feed law of the transgear train (SolidWorks-free).

Net platen feed per crank revolution with the selected crank and knob
removables mounted: chain tooth ratio (``pd_transgear_removable_spec``) x
knob-shaft pinion/disc reduction x feed-pinion reference pitch circumference on
the 32DP rack. Every stage corresponds to a mate in
``build_paper_drive_assembly``. This module also provides the paper/pen
anchors, accepted-source loaded geometry enclosures, and single-zero transfer
reporting (separate from total budget qualification).
"""

from __future__ import annotations

import math
import _paper_drive_placement as _placement
import _recording_geometry as _recording

import pd_rack_pinion_spec
import pd_transgear_feed_pinion_spec
import pd_transgear_knob_shaft_spec
import pd_transgear_removable_spec
import pd_support_bar_spec as bar
import pd_transgear_arm_geometry as arm
import pd_latch_hook_geometry as hook
import pd_transgear_pivot_spacer_spec as spacer
import pd_vn_transgear_latch_pin_spec as latch_pin
import pd_latch_hook_spec as hook_spec
from _printed_tolerance import angular_band_deg, edge_break_chamfer_mm
from _gear_quality import (
    rack_flank_constraint_deviation_mm,
    pinion_pitch_index_deviation_mm,
    rack_face_lead_deviation_mm,
    recording_paper_left_inset_deviation_mm,
    recording_paper_width_deviation_mm,
    recording_pen_x_deviation_mm,
    reducer_position_diameter_mm,
    toothspace_runout_tir_mm,
)

MM_PER_IN = 25.4

# A roller chain advances one tooth per link on both sprockets, so the ratio is
# the selected tooth ratio (not the #25 pitch-diameter ratio, since
# PD = p / sin(180/N) is nonlinear in N).
CHAIN_RATIO = (
    pd_transgear_removable_spec.CRANK_TEETH / pd_transgear_removable_spec.KNOB_TEETH
)  # knob turns per crank turn
GEAR_RATIO = pd_transgear_knob_shaft_spec.TEETH / pd_rack_pinion_spec.TEETH  # 15:150
FEED_PITCH_DIA = pd_transgear_feed_pinion_spec.PITCH_DIA
# Profile shift changes mounting distance, not the reference rolling pitch.
NET_RACK_TRAVEL_PER_CRANK_REV = CHAIN_RATIO * GEAR_RATIO * math.pi * FEED_PITCH_DIA
# Swapping the selected removables end for end multiplies the feed by the
# inverse chain ratio squared.
COARSE_FEED_RATIO = (1.0 / CHAIN_RATIO) ** 2


def _trig_range(angle_band: tuple[float, float], function) -> tuple[float, float]:
    low, high = angle_band
    values = [function(low), function(high)]
    for index in range(math.floor(2 * low / math.pi), math.ceil(2 * high / math.pi) + 1):
        angle = index * math.pi / 2.0
        if low <= angle <= high:
            values.append(function(angle))
    return min(values), max(values)


def _loaded_hanger_bounds() -> tuple[float, float, float]:
    """Seated-latch Jacobian bounds (Y, X, and any-two-state angle).

    Constrained by the shoulder circle and lower hook-hole bearing edge:
    y = P_y + (x_hook - P_x) * tan(theta) + g(theta). The oblique cylindrical
    pin's swept half-footprint derivative is bounded by
    r*sec(theta)*abs(tan(theta)) + t*sec(theta)**2/2 regardless of which strip
    face carries (crediting no friction or fixed bearing direction). Implicit
    differentiation gives theta_x = tan(theta)/D, theta_y = -1/D, with
    D = run*sec(theta)**2 + g'. Component gradient norms enclose the shoulder
    disk by the mean value theorem (geometric displacement enclosures only, not
    a force model or contact-carrier qualification).
    """
    clearance_low, clearance_high = arm.PIVOT_BORE_DIAMETRAL_CLEARANCE
    if not 0.0 < clearance_low <= clearance_high:
        raise ValueError("source pivot running clearance must be positive and ordered")
    radius = clearance_high / 2.0
    hx, hy = hook.PIN_AXIS_XY
    dx, dy = hx - _placement.PIVOT_XY[0], hy - _placement.PIVOT_XY[1]
    distance = math.hypot(dx, dy)
    # The hook's screw float, its formed band along the run and the ear's
    # bend change incidence across assemblies, though they do not float in
    # service once the pin hole is match-drilled.
    bend_lever = abs(arm.PIN_MACHINE_Z - hook.BAR_BACK_FACE_Z)
    mounting = (
        bar.HOLE_POSITION_BAND + hook_spec.POSITION_TOL + hook_spec.HEAD_FLOAT_MAX
        + hook.SHEET_T_PLUS
        + bend_lever * math.tan(math.radians(angular_band_deg(unit=hook_spec.UNIT)))
    )
    static = math.sqrt(2.0) * (
        mounting + hook_spec.FORMED_BAND + bar.HOLE_POSITION_BAND
    )
    uncertainty = radius + static
    if uncertainty >= distance or dx <= uncertainty:
        raise ValueError("accepted pivot circle cannot define a seated latch incidence")
    nominal = math.atan2(dy, dx)
    half_angle = math.asin(uncertainty / distance)
    angles = nominal - half_angle, nominal + half_angle
    sin_low, sin_high = _trig_range(angles, math.sin)
    cos_low, cos_high = _trig_range(angles, math.cos)
    if cos_low <= 0.0:
        raise ValueError("accepted latch incidence crosses a vertical pin")
    max_sine = max(abs(sin_low), abs(sin_high))
    max_tangent = max_sine / cos_low
    footprint_rate = (
        latch_pin.DIA_MAX / 2.0 * max_tangent / cos_low
        + hook.SHEET_T / (2.0 * cos_low**2)
    )
    # A tilted seated arm also shifts the latch trace in Z; the circular
    # hook-hole lower edge has |dy/dz| = |z|/sqrt(R^2 - z^2), evaluated at the
    # full accepted offset and latch lever.
    tilt = spacer.SEATED_FACE_TILT
    # The pin hole is match-drilled at the pin's marked axis: the drilled
    # position's .XX band, plus the as-built stack bands kept conservatively.
    z_offset = (
        abs(hook.PIN_HOLE_Z - arm.PIN_MACHINE_Z) + hook_spec.POSITION_TOL
        + bar.BAR_DEPTH_REACH + spacer.LENGTH_BAND + arm.THICKNESS_BAND
    )
    hole_radius = hook.PIN_HOLE_DIA / 2.0
    if z_offset >= hole_radius:
        raise ValueError("accepted latch trace has no finite lower-edge slope")
    edge_slope = z_offset / math.sqrt(hole_radius**2 - z_offset**2)
    footprint_rate += edge_slope * arm.TIP_STATION * math.tan(tilt)
    d_low = (dx - uncertainty) / cos_high**2 - footprint_rate
    d_high = (dx + uncertainty) / cos_low**2 + footprint_rate
    if d_low <= 0.0:
        raise ValueError("latch bearing derivative has no positive whole-domain bound")
    length = arm.PIN_STATION + reducer_position_diameter_mm() / 2.0
    gy_x = length * max_sine / d_low
    gy_y = max(abs(1.0 - length * cos_low / d_high),
               abs(1.0 - length * cos_high / d_low))
    gx_x = 1.0 + length * max_sine * max_tangent / d_low
    gx_y = length * max_sine / d_low
    y_change = clearance_high * math.hypot(gy_x, gy_y)
    x_change = clearance_high * math.hypot(gx_x, gx_y)
    angle_change = clearance_high * math.hypot(max_tangent, 1.0) / d_low
    return tuple(math.nextafter(value, math.inf) for value in (
        y_change, x_change, angle_change
    ))


def _rotating_stud_error_change_mm(angle_change: float) -> float:
    """Fixed S position, the pin's radial offset and spacer tilt rotate with
    the arm.  The pin's offset is the slip fit's: half the bond gap at the
    bore's front end plus the whole tilt's run-on
    (paper_drive_arm_registration.S_AXIS_RADIAL_OFFSET_MAX_MM)."""
    import paper_drive_arm_registration as registration

    projected_radius = registration.S_AXIS_RADIAL_OFFSET_MAX_MM
    position_radius = reducer_position_diameter_mm() / 2.0
    tilt = spacer.SEATED_FACE_TILT
    # The complete stud ends at the source groove + front land + dome.
    # Paying that longer lever also encloses the actual feed tooth mid-plane.
    import pd_transgear_pin_spec as pin

    lever = pin.LENGTH + arm.THICKNESS + arm.THICKNESS_BAND
    fixed_radius = position_radius + projected_radius + lever * math.tan(tilt)
    return 2.0 * fixed_radius * math.sin(min(math.pi, angle_change) / 2.0)


def feed_profilecentre_x_offset_band_mm() -> tuple[float, float]:
    """Absolute profile-centre X minus actual running-stud X at feed mid-plane.

    The feed gear sits inside the sleeve's running bore, so full accepted
    journal radial clearance bounds its local centre and tooth-space TIR
    contributes half TIR. In a machine-Z plane the transverse offset disk
    stretches by sec(theta), using full feed-axis tilt (spacer, projected-axis,
    and journal cock). Hanger/pivot motion moves the running axis itself and
    is not added here.
    """
    radius = (
        pd_transgear_feed_pinion_spec.BORE_DIAMETRAL_CLEARANCE[1]
        + toothspace_runout_tir_mm()
    ) / (2.0 * math.cos(reducer_axis_tilt_maxima_rad()[1]))
    radius = math.nextafter(radius, math.inf)
    return -radius, radius


def feed_running_axis_x_displacement_band_mm() -> tuple[float, float]:
    """Installed loaded stud axis to any seated loaded phase, at the feed plane."""
    _y_change, x_change, angle_change = _loaded_hanger_bounds()
    excursion = math.nextafter(
        x_change + _rotating_stud_error_change_mm(angle_change), math.inf
    )
    return -excursion, excursion


def recording_paper_sweep_bands_mm() -> dict[str, tuple[float, float]]:
    """Accepted full located recording sweep, including changing loaded stud X.

    Width, installed inset, and nib X are independently inspected. Because the
    nominal nib is offset from the running stud datum, its error includes
    accepted static support/S position and the full loaded axis excursion.
    """
    width = recording_paper_width_deviation_mm()
    inset = recording_paper_left_inset_deviation_mm()
    axis_low, axis_high = feed_running_axis_x_displacement_band_mm()
    static_axis = bar.HOLE_POSITION_BAND + reducer_position_diameter_mm() / 2.0
    pen = recording_pen_x_deviation_mm() + static_axis
    return {
        "paper_left_inset_band_mm": (
            _recording.RECORDING_PAPER_LEFT_INSET_MM - inset,
            _recording.RECORDING_PAPER_LEFT_INSET_MM + inset,
        ),
        "paper_width_band_mm": (
            _recording.RECORDING_PAPER_WIDTH_MM - width, _recording.RECORDING_PAPER_WIDTH_MM + width,
        ),
        "pen_x_from_running_axis_band_mm": (
            _recording.PEN_NIB_X_MM - pen - axis_high,
            _recording.PEN_NIB_X_MM + pen - axis_low,
        ),
    }


def feed_service_cocking_lateral_deviation_mm() -> float:
    """Full journal cocking across the accepted rack face.

    Two bore-end constraint disks limit relative axis slope to clearance/L.
    General edge breaks reduce bearing length; the oil cross-hole leaves the
    end contact rings intact. Normal Y skew converts to equivalent lateral
    constraint debit alongside direct X skew. Across the machine-Z face, the
    transverse axis-slope derivative is bounded by sec(theta)**2 times the
    relative angular excursion, using the full source feed-axis tilt.
    Rigid quasi-static kinematics (elastic compliance out of scope).
    """
    import pd_feed_rack_spec as rack

    edge = edge_break_chamfer_mm(unit=pd_transgear_feed_pinion_spec.UNIT)
    if not math.isfinite(edge) or edge < 0.0:
        raise ValueError("bore end edge loss must be finite and nonnegative")
    length = (
        pd_transgear_feed_pinion_spec.OVERALL_LENGTH
        - pd_transgear_feed_pinion_spec.STATION_TOL - 2.0 * edge
    )
    if length <= 0.0:
        raise ValueError("feed bore has no positive end-to-end contact span")
    slope = pd_transgear_feed_pinion_spec.BORE_DIAMETRAL_CLEARANCE[1] / length
    # Nominal X-intercept projection at PA; unknown actual rack normals are
    # handled by the full-carrier oracle and its working-point moment bound.
    normal_projection = 1.0 / math.cos(
        math.radians(pd_transgear_feed_pinion_spec.PRESSURE_ANGLE_DEG)
    )
    section_slope_factor = 1.0 / math.cos(reducer_axis_tilt_maxima_rad()[1])**2
    return math.nextafter(
        rack.PURCHASED_RACK_FACE_WIDTH_MAX_MM * slope * section_slope_factor * normal_projection,
        math.inf,
    )


def feed_section_constraint_excursion_mm() -> float:
    """Any-two-phase X-equivalent growth of the true tilted feed section."""
    radius = (
        max(profile.blank_radius_mm for profile
            in pd_transgear_feed_pinion_spec.manufactured_profiles())
        + toothspace_runout_tir_mm() / 2.0
    )
    growth = 1.0 / math.cos(reducer_axis_tilt_maxima_rad()[1]) - 1.0
    return math.nextafter(
        2.0 * radius * growth
        / math.cos(math.radians(pd_transgear_feed_pinion_spec.PRESSURE_ANGLE_DEG)),
        math.inf,
    )


def feed_lateral_deviation_terms_mm() -> dict[str, float]:
    """Incoming form plus independent mounted lead and service cock."""
    return {
        "rack_both_flank_full_form_constraints": rack_flank_constraint_deviation_mm(),
        "pinion_local_and_cumulative_index": pinion_pitch_index_deviation_mm(),
        "assembled_static_full_face_lead": rack_face_lead_deviation_mm(),
        "feed_service_cocking_across_face": feed_service_cocking_lateral_deviation_mm(),
        "feed_tilted_section_constraint_excursion": feed_section_constraint_excursion_mm(),
    }


def feed_lateral_deviation_mm() -> float:
    """Max relative offset between any two active constraints.

    Each receiving control is a max-relative range (never +/- coordinates),
    summed with the independent full-journal service-cock term. The finite rack
    window reserves this lateral offset beyond one pitch at each cut end.
    """
    return math.nextafter(math.fsum(feed_lateral_deviation_terms_mm().values()), math.inf)


def feed_rack_cut_end_section_maxima_mm() -> tuple[float, float]:
    """Actual cut-Y/cut-Z envelope of the bare purchased strip.

    Uses the purchased strip's maximum height and face width
    (``pd_feed_rack_spec``, #2694), with no backer or seam added (owner rulings
    2026-11-13, #2410).
    """
    import pd_feed_rack_spec as rack

    height = rack.PURCHASED_RACK_HEIGHT_MAX_MM
    depth = rack.PURCHASED_RACK_FACE_WIDTH_MAX_MM
    if not all(math.isfinite(value) and value > 0.0 for value in (height, depth)):
        raise ValueError("actual rack cut section has no finite positive envelope")
    return math.nextafter(height, math.inf), math.nextafter(depth, math.inf)


def reducer_working_z_band_mm() -> tuple[float, float]:
    """All actual axial working planes of the integral reducer pinion.

    Paying its full tooth face conservatively encloses every actual disc
    overlap plane, including fit-up m, cluster float and knob end float.
    The directly controlled rigid-seat normal change at K is extrapolated
    from the three critical witnesses; K is outside their triangle.
    """
    import paper_drive_arm_registration as registration

    front = registration.KNOB_F_MACHINE_Z_MM
    band = registration.KNOB_F_AXIAL_BAND_MM
    seat_height = math.nextafter(
        registration.gear_plane_k_loaded_normal_change_bound_mm(), math.inf
    )
    return (
        math.nextafter(front - band - seat_height, -math.inf),
        math.nextafter(
            front + band + seat_height + pd_transgear_knob_shaft_spec.FACE_WIDTH
            + pd_transgear_knob_shaft_spec.FACE_WIDTH_BAND,
            math.inf,
        ),
    )


def reducer_axis_tilt_maxima_rad() -> tuple[float, float]:
    """Driver/disc actual axis tilts through the full source working section.

    The journal end rings can seat oppositely; neither is constrained to the
    centre of its clearance circle. The arm's opposite face and loaded seat
    add real three-dimensional rotation, despite K travel being measured at
    one gear plane. Spacer faces set the common mounting-plane inclination.
    """
    import paper_drive_arm_registration as registration
    import pd_transgear_knob_bush_geometry as bush

    low_z, high_z = reducer_working_z_band_mm()
    if not (
        registration.ARM_FRONT_MACHINE_Z_MM - registration.S_PROJECTED_HEIGHT_MM
        <= low_z <= high_z <= registration.ARM_FRONT_MACHINE_Z_MM
        and registration.PLATE_MOUNT_MACHINE_Z_MM - registration.K_PROJECTED_HEIGHT_MM
        <= low_z <= high_z <= registration.PLATE_MOUNT_MACHINE_Z_MM
    ):
        raise ValueError("actual reducer working faces leave the printed S/K projected-axis zones")
    common = spacer.SEATED_FACE_TILT
    edge = edge_break_chamfer_mm(unit=pd_transgear_feed_pinion_spec.UNIT)
    feed_span = (
        pd_transgear_feed_pinion_spec.OVERALL_LENGTH
        - pd_transgear_feed_pinion_spec.STATION_TOL - 2.0 * edge
    )
    knob_clearance = (
        max(bush.BORE_DIA_LIMITS)
        - min(pd_transgear_knob_shaft_spec.JOURNAL_DIA_BAND)
    )
    if feed_span <= 0.0 or knob_clearance <= 0.0:
        raise ValueError("actual reducer journals have no positive contact span/clearance")
    driver = (
        common
        + math.atan(registration.ARM_OPPOSITE_FACE_PARALLELISM_MM / registration.ARM_SEAT_SPAN_MIN_MM)
        + math.atan(2.0 * registration.ARM_PLATE_LOADED_NORMAL_CHANGE_MAX_MM / registration.ARM_SEAT_SPAN_MIN_MM)
        + math.atan(registration.AXIS_PROJECTED_ZONE_DIAMETER_MM / registration.K_PROJECTED_HEIGHT_MM)
        + math.atan(knob_clearance / registration.KNOB_JOURNAL_CONTACT_SPAN_MIN_MM)
    )
    disc = (
        common
        + math.atan(registration.S_AXIS_ZONE_DIAMETER_MM / registration.S_PROJECTED_HEIGHT_MM)
        + math.atan(pd_transgear_feed_pinion_spec.BORE_DIAMETRAL_CLEARANCE[1] / feed_span)
    )
    if not all(math.isfinite(angle) and 0.0 < angle < math.pi / 6 for angle in (driver, disc)):
        raise ValueError("actual three-dimensional axis tilt cannot be projected uniquely")
    return math.nextafter(driver, math.inf), math.nextafter(disc, math.inf)

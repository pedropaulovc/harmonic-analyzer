r"""Coefficient-error budget -- sensitivity model of the crank -> pen chain.

Answers, with numbers, the question the tolerance policy poses: how much does a
deviation of each critical feature move the machine's *output* (a Fourier
coefficient, normalised to the greatest term as Michelson did), and therefore
which dimensional limits are justified by the whole-device benchmark in
``cad/docs/michelson-1898-trial-accuracy.md`` and which are not.

Three layers, all offline (no SolidWorks):

1. **Exact channel kinematics** -- eccentric + connecting rod + rocker (pin on an
   arc) + amplitude bar (foot on the R800 slide, top pin on the channel-lever
   arc) + channel lever, from the same spec constants the build reads. Gives the
   NOMINAL-design residual: gain versus station, harmonic distortion, the null
   station where a channel's fundamental vanishes.
2. **Linear sensitivities** -- d ln(gain)/d(feature) for every gain feature,
   checked against finite differences of layer 1, and the phase features.
3. **Monte Carlo** -- every feature in ``cad/config/error_budget.yaml`` drawn
   uniformly within its tolerance, per channel, through the calibrated readout
   (mean-line zero, k=0 scale) on the reference inputs; reported as mean
   absolute / RMS / worst coefficient error in % of the greatest term, per
   feature and combined, against the file's targets.

Plus the closed-form terms that are not part tolerances (knife hysteresis,
readout resolution, timebase) so the whole budget is on one page.

CLI::

    uv run python cad/scripts/error_budget.py            # the report
    uv run python cad/scripts/error_budget.py --json     # machine-readable
"""

from __future__ import annotations

import argparse
import functools
import json
import math
import sys
from dataclasses import asdict, astuple, dataclass, replace
from pathlib import Path
from typing import Any, Callable

import numpy as np
import yaml

import _channel_spring_seats as channel_seats
import _config
import ch_amplitude_bar_spec
import ch_channel_lever_spec
import ch_vn_channel_spring_installed_spec
import ch_vn_channel_spring_stock_geom as channel_stock
import ch_connecting_rod_spec
import sm_vn_counter_spring_spec
import dt_cylinder_gear_spec
import dt_cone_gear_spec
import dt_cone_gear_tl_phasing_comb_spec as phasing_comb
import cone_land_key
import cone_shaft_land_bands
import gear_seat_fit
import sh_vn_music_wire_lever_geom
import mg_magnifying_lever_geom
import mg_magnifying_wheel_geom
import mg_output_fixture_geom
import ms_stick_geom
import ms_stick_spec
import ms_stick_registration as registration
import paper_drive_geom
import _rocker_interface as rocker_interface
import _mg_wheel_rim_geometry
import mg_wheel_bar_geom
import sm_summing_lever_interface as sm_summing_lever_spec
import spring_mount_geom
import spring_force_model
from channel_frame_geom import (
    CAM_HOME_PHASE_DEG,
    CAM_SHAFT_XY,
    LEVER_FULCRUM_XY,
    ROCKER_PIVOT_XY,
)

BUDGET_YAML = _config.CONFIG_DIR / "error_budget.yaml"

CRANK_TURNS_PER_PERIOD = 80  # gear k turns k/80 rev per crank turn (ch. 29 gear law)

N_ELEMENTS = 20
K_MAX = 20  # coefficients k = 0..20 read at theta_k = k*pi/20


@dataclass(frozen=True)
class Nominal:
    """Channel geometry in mm unless noted.

    Lever radii are clamp stations, not wire arms: magnifier gain uses the
    signed groove-hook offset and the installed wire's three-dimensional lean.
    """

    ecc: float  # cam throw
    rod: float  # connecting-rod centre distance
    pin_x: float  # rod-pin hole along the arm from the pivot bore
    pin_y: float  # rod-pin hole above the pivot-bore centreline
    axis_dx: (
        float  # cam (drum) shaft axis from the rocker pivot, x (frame + bank/support/bracket stack, #849)
    )
    axis_dy: float  # ... y: a part tolerance moves the part, never this axis
    cam_home_deg: (
        float  # cam lobe direction off vertical at crank home
    )
    arc_r: float  # rocker slide radius
    arc_cy: float  # slide-arc centre above the pivot-bore centreline
    fulcrum_dx: float  # lever fulcrum, rocker frame
    fulcrum_dy: float
    bar_pin_arm: float  # lever: fulcrum -> amplitude-bar pin
    hook_arm: float  # lever: fulcrum -> spring hook
    bar_len: float  # amplitude bar: foot axis -> top pin (rigid)
    contact_dx: float  # foot axis -> notch-roof contact, bar frame (untilted)
    contact_dy: float
    spring_rate: float  # channel spring, N/mm
    counter_rate: float  # counter spring, N/mm
    spring_initial_tension: float  # channel catalog initial tension, N
    counter_initial_tension: float  # counter catalog initial tension, N
    sum_hole_x: float  # manufactured hook-row position relative to the knife, mm
    d_max: float  # amplitude-bar full-scale station

    # Output chain (summing lever -> magnifying lever -> wheel -> pen).
    # Clamp radii use conservative component operating bounds on plain stock;
    # minimum and built poses are CAD-gated by verify:kinematics (#748);
    # pen sees `wire_moment_arm`.
    lever_r_min: float  # conservative minimum knife -> clamp/bottom-rod axis
    lever_r_built: float  # unchanged model pose (KNIFE_LOCAL_X - CLAMP_LOCAL_X)
    lever_r_max: float  # conservative maximum before the free hemisphere
    hook_offset_x: float  # wire hook from clamp along rod (signed x, negative toward knife)

    wheel_ratio: float  # rim wire pitch radius / drum wire pitch radius
    pen_half: float  # pen physical half-stroke

    # Deviation-only axes (0 as designed): tangential hole offset in radians.
    hook_skew: float = 0.0


def nominal() -> Nominal:
    """As-designed inputs with conservative component operating travel.

    The built pose is unchanged. As-made fit-up may admit more travel, but
    neither nominal model travel nor inspected extra travel is capacity credit.
    """
    lever_band = mg_magnifying_lever_geom.operating_clamp_radius_band()
    return Nominal(
        ecc=dt_cylinder_gear_spec.ECCENTRICITY,
        rod=ch_connecting_rod_spec.CENTER_DISTANCE,
        pin_x=rocker_interface.ROD_HOLE_X,
        pin_y=rocker_interface.ROD_HOLE_Y - rocker_interface.PIVOT_MID_Y,
        axis_dx=CAM_SHAFT_XY[0] - ROCKER_PIVOT_XY[0],
        axis_dy=CAM_SHAFT_XY[1] - ROCKER_PIVOT_XY[1],
        cam_home_deg=CAM_HOME_PHASE_DEG,
        arc_r=rocker_interface.CURVE_RADIUS,
        arc_cy=rocker_interface.CENTER_Y - rocker_interface.PIVOT_MID_Y,
        fulcrum_dx=LEVER_FULCRUM_XY[0] - ROCKER_PIVOT_XY[0],
        fulcrum_dy=LEVER_FULCRUM_XY[1] - ROCKER_PIVOT_XY[1],
        bar_pin_arm=ch_channel_lever_spec.BAR_PIN_X,
        hook_arm=ch_channel_lever_spec.LEVER_SPRING_X,
        bar_len=ch_amplitude_bar_spec.TOP_PIN_Y,
        contact_dx=ch_amplitude_bar_spec.BAR_WIDTH / 2.0,
        contact_dy=ch_amplitude_bar_spec.BOTTOM_NOTCH_HEIGHT
        - float(_config.fit("cam_follower_contact", "contact_gap_mm")),
        spring_rate=ch_vn_channel_spring_installed_spec.SPRING_RATE_N_PER_MM,
        counter_rate=sm_vn_counter_spring_spec.SPRING_RATE_N_PER_MM,
        spring_initial_tension=ch_vn_channel_spring_installed_spec.INITIAL_TENSION_N,
        counter_initial_tension=sm_vn_counter_spring_spec.INITIAL_TENSION_N,
        sum_hole_x=sm_summing_lever_spec.HOLE_X,
        d_max=float(_config.machine("amplitude", "max_travel_mm")),
        lever_r_min=lever_band[0],
        lever_r_built=lever_band[1],
        lever_r_max=lever_band[2],
        hook_offset_x=mg_output_fixture_geom.HOOK_OFFSET_X,
        wheel_ratio=mg_magnifying_wheel_geom.WIRE_RATIO,
        pen_half=float(_config.machine("output", "pen_trace_half_mm")),
    )


# The knife axis in the machine frame sh_vn_music_wire_lever_geom solves wire 1 in: the
# magnifying lever's KnifeAxis lands on the summing chain's knife line
# (build_mg_magnifier_assembly asserts it), the axis spring_force_model takes
# its torques about, so a clamp at knife radius R sits at machine x KNIFE + R.
KNIFE_AXIS_XY = (spring_mount_geom.KNIFE[0], spring_mount_geom.KNIFE_CONTACT_Y)


def wire_rest_run(nom: Nominal, lever_r: float) -> tuple[np.ndarray, np.ndarray]:
    """Wire 1's straight rest run, (hook, drum end) in machine mm, with the clamp
    at knife radius ``lever_r``: the hook rides ``hook_offset_x`` from the clamp
    station at the as-built y/z. Resolve the drum end through the same
    drawing-free tangent function as the built wire; test_error_budget proves
    this reproduces WIRE_START/WIRE_END at ``lever_r_built``."""
    hook = np.array(
        [
            KNIFE_AXIS_XY[0] + lever_r + nom.hook_offset_x,
            sh_vn_music_wire_lever_geom.HOOK_Y,
            sh_vn_music_wire_lever_geom.HOOK_Z,
        ]
    )
    end = np.array(sh_vn_music_wire_lever_geom.tangent_end(float(hook[0]), float(hook[1])))
    return hook, end


def wire_moment_arm(nom: Nominal, lever_r: float) -> float:
    """Effective wire moment arm (mm) about the knife axis at clamp station
    ``lever_r``: the magnitude of the straight wire's length change per radian.
    A small lever rotation moves the hook perpendicular to its knife radius;
    only the component along the three-dimensional wire turns the drum.
    This is the knife-axis component of ``r cross u``, not the clamp station
    or the shortest distance between the skew knife and wire axes. The hook
    sits ``hook_offset_x`` toward the knife and below it, and the wire leans
    toward the wheel. It grows monotonically over the reachable clamp band
    (test_error_budget asserts so)."""
    hook, end = wire_rest_run(nom, lever_r)
    run = end - hook
    u = run / np.linalg.norm(run)
    rx, ry = hook[0] - KNIFE_AXIS_XY[0], hook[1] - KNIFE_AXIS_XY[1]
    return abs(float(rx * u[1] - ry * u[0]))


def clamp_radius_for_arm(nom: Nominal, arm: float) -> float:
    """The clamp's knife radius (mm) whose wire moment arm is ``arm``: the
    inverse of ``wire_moment_arm`` on the reachable band, by bisection."""
    lo, hi = nom.lever_r_min, nom.lever_r_max
    if not wire_moment_arm(nom, lo) <= arm <= wire_moment_arm(nom, hi):
        raise ValueError(f"wire moment arm {arm} mm is outside the clamp's band")
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if wire_moment_arm(nom, mid) < arm:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def pen_gain_per_arm_mm(nom: Nominal) -> float:
    """Pen travel per summed vertical hook lift per mm of wire moment arm at
    the loaded CAD setting.

    Pretension contributes geometric stiffness. Mean-line zero removes its
    constant torque, not the derivative of torque as the lever rotates.
    The output wheel then multiplies the wire's small-angle displacement.
    """
    channel = spring_force_model.channel_response(
        nom.sum_hole_x, nom.spring_rate, nom.spring_initial_tension
    )
    stiffness = (
        N_ELEMENTS * channel.stiffness_n_mm_per_rad
        + spring_force_model.counter_stiffness(
            nom.counter_rate, nom.counter_initial_tension
        )
    )
    if stiffness <= 0:
        raise ValueError("spring system has no stable rotational equilibrium")
    return channel.lift_torque_n * nom.wheel_ratio / stiffness


def pen_gain(nom: Nominal, lever_r: float) -> float:
    """Pen travel per summed vertical hook lift with the clamp at knife radius
    ``lever_r`` -- through the wire moment arm that station realises."""
    return pen_gain_per_arm_mm(nom) * wire_moment_arm(nom, lever_r)


# --------------------------------------------------------------------------
# Layer 1: exact channel kinematics (vectorised over the crank angle)
# --------------------------------------------------------------------------


def _bisect(
    f: Callable[[np.ndarray], np.ndarray],
    lo: float,
    hi: float,
    n: int | tuple[int, ...],
    iters: int = 50,
) -> np.ndarray:
    """Vectorised bisection of ``f`` on [lo, hi] for independent roots of shape ``n``.

    Every step is elementwise, so each root follows exactly the path it would
    alone: batching independent problems into one array changes no value.

    Moving ``lo`` only to a midpoint whose residual has the same sign as the
    lower end leaves that sign unchanged, so it is read once rather than
    re-tracked each step. The midpoints and kept ends are those of the plain
    update, bit for bit; only the redundant arrays are gone.
    """
    lo_a = np.full(n, lo)
    hi_a = np.full(n, hi)
    lo_negative = f(lo_a) < 0
    mid = np.empty(n)
    for _ in range(iters):
        np.add(lo_a, hi_a, out=mid)
        mid *= 0.5
        same = (f(mid) < 0) == lo_negative
        # putmask with a same-shape value array assigns exactly the masked
        # elements, like copyto(where=), at a third of the per-call cost.
        np.putmask(lo_a, same, mid)
        np.putmask(hi_a, ~same, mid)
    return 0.5 * (lo_a + hi_a)


def rocker_angle(theta: np.ndarray, nom: Nominal) -> np.ndarray:
    """Rocker rotation (rad, level = 0 at the top of stroke) versus cam angle.

    Machine hand, as channel_kinematics.arc_geometry: the rod pin sits on
    the rocker's -X (crank) side at (-pin_x, +pin_y) from the pivot, the
    amplitude bars ride the +X side. The cam shaft axis sits at
    (axis_dx, axis_dy) from the pivot (channel_frame_geom.CAM_SHAFT_XY --
    the drum x and the v2 drive height): a cam or rod-pin deviation moves the
    part and the rocker settles where the rod lets it, never the axis; a
    frame/bank/support/bracket x offset perturbs ``axis_dx`` as one
    machine-wide draw common to all 20 channels (#849). The
    lobe's excursion is the cam's own about that axis (x = -ecc sin about the
    lobe angle, build_cylinder_gear's lobe-up cosine home), starting
    ``cam_home_deg`` off vertical at crank home
    (channel_frame_geom.CAM_HOME_PHASE_DEG, build_ch_channel_assembly's
    RING_CENTER) -- and the pin
    rides its arc about the pivot. As designed the rod re-closes from the pin
    onto the lobe-up home centre (leaning channel_kinematics.ROD_LEAN_DEG,
    #749), so the nominal rocker is level at home.
    """
    p0 = np.array([-nom.pin_x, nom.pin_y])
    lobe = theta - math.radians(nom.cam_home_deg)
    cx = nom.axis_dx - nom.ecc * np.sin(lobe)
    cy = nom.axis_dy + nom.ecc * np.cos(lobe)

    def gap(tr: np.ndarray) -> np.ndarray:
        px = p0[0] * np.cos(tr) - p0[1] * np.sin(tr)
        py = p0[0] * np.sin(tr) + p0[1] * np.cos(tr)
        return np.hypot(px - cx, py - cy) - nom.rod

    return _bisect(gap, -0.4, 0.4, theta.size)


def _lever_pin_gap(
    kx: np.ndarray, ky: np.ndarray, beta: np.ndarray, nom: Nominal
) -> np.ndarray:
    """Distance error of the bar's top pin from the lever's bar-pin circle for a
    notch-roof contact at (kx, ky) and bar tilt ``beta`` (channel_kinematics
    .solve_state's residual, with the contact point as the anchor): the foot axis
    is the contact minus the rotated notch offset, the top pin ``bar_len`` up the
    tilted bar."""
    s, c = np.sin(beta), np.cos(beta)
    fx = kx - (nom.contact_dx * c - nom.contact_dy * s)
    fy = ky - (nom.contact_dx * s + nom.contact_dy * c)
    tx = fx + nom.bar_len * s
    ty = fy + nom.bar_len * c
    return np.hypot(tx - nom.fulcrum_dx, ty - nom.fulcrum_dy) - nom.bar_pin_arm


_TILT_LO, _TILT_HI = -0.4, 0.4
_TILT_STEPS = 12


def _lever_tilt(kx: np.ndarray, ky: np.ndarray, nom: Nominal) -> np.ndarray:
    """The bar tilt closing ``_lever_pin_gap`` for each contact (kx, ky).

    Safeguarded Newton on the same [-0.4, 0.4] bracket the bisection uses:
    every evaluation tightens the sign-change bracket exactly as a bisection
    step would, a Newton step is taken only when it lands inside the
    bracket, and the bracket midpoint is taken otherwise. The residual is the
    distance error of the top pin from the lever circle, so its derivative is
    the radial component of the pin's velocity. Twelve steps reach rounding
    level from the level-bar start (the bisection needed fifty evaluations of
    the same trigonometry). An element whose bracket holds no sign change, or
    whose residual is still above rounding level, is re-solved by the plain
    bisection, so the root found is always one the bisection brackets.
    """
    cdx, cdy, bar = nom.contact_dx, nom.contact_dy, nom.bar_len
    fdx, fdy, arm = nom.fulcrum_dx, nom.fulcrum_dy, nom.bar_pin_arm

    def residual(beta: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        s, c = np.sin(beta), np.cos(beta)
        ex = kx - (cdx * c - cdy * s) + bar * s - fdx
        ey = ky - (cdx * s + cdy * c) + bar * c - fdy
        h = np.hypot(ex, ey)
        dex = cdx * s + cdy * c + bar * c
        dey = cdy * s - cdx * c - bar * s
        return h - arm, (ex * dex + ey * dey) / h

    lo = np.full(kx.shape, _TILT_LO)
    hi = np.full(kx.shape, _TILT_HI)
    lo_negative = residual(lo)[0] < 0
    # Like the bisection, only the lower end's sign is read up front: the
    # residual is positive at both ends with the root where it dips below
    # zero, and the first evaluation (beta = 0, the bisection's own first
    # midpoint) finds the opposite sign and closes the bracket on that side.
    beta = np.zeros(kx.shape)
    with np.errstate(divide="ignore", invalid="ignore"):
        for _ in range(_TILT_STEPS):
            g, dg = residual(beta)
            same = (g < 0) == lo_negative
            np.putmask(lo, same, beta)
            np.putmask(hi, ~same, beta)
            step = beta - g / dg
            inside = (step >= lo) & (step <= hi)
            beta = np.where(inside, step, 0.5 * (lo + hi))
        g = residual(beta)[0]
    tolerance = 1e-11 * max(1.0, abs(arm))
    # hi only ever moves to a point whose residual has the opposite sign to
    # lo's, so a still-initial hi means no sign change was ever bracketed.
    unresolved = (hi == _TILT_HI) | ~(np.abs(g) <= tolerance)
    if unresolved.any():
        fallback = _bisect(
            lambda b: _lever_pin_gap(kx[unresolved], ky[unresolved], b, nom),
            _TILT_LO,
            _TILT_HI,
            int(unresolved.sum()),
        )
        beta[unresolved] = fallback
    return beta


def rest_contact(d: float, nom: Nominal) -> tuple[float, float]:
    """Where the bar's notch roof sits on the R800 arc at station ``d`` (foot-axis
    x from the pivot), arm level -- solve_state's rest pose: the contact rides
    the arc and the top pin the lever circle, the bar tilt closes the loop."""
    kx, ky = _rest_contacts(np.array([d], dtype=float), nom)
    return float(kx[0]), float(ky[0])


def _rest_contacts(d: np.ndarray, nom: Nominal) -> tuple[np.ndarray, np.ndarray]:
    """``rest_contact`` for every station in ``d`` at once (elementwise)."""

    def contact(beta: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        kx = d + nom.contact_dx * np.cos(beta) - nom.contact_dy * np.sin(beta)
        ky = nom.arc_cy - np.sqrt(nom.arc_r**2 - kx**2)
        return kx, ky

    def gap(beta: np.ndarray) -> np.ndarray:
        kx, ky = contact(beta)
        return _lever_pin_gap(kx, ky, beta, nom)

    beta = _bisect(gap, -0.4, 0.4, d.shape)
    return contact(beta)


def hook_displacement(theta: np.ndarray, d: float, nom: Nominal) -> np.ndarray:
    """Vertical displacement (mm) of the channel-spring hook on the lever for an
    amplitude bar at station ``d`` (signed foot-axis x from the pivot).

    The notch-roof contact point is fixed on the arm (the radial bar puts the
    spring load normal to the arc, so the foot does not slide) and rides the
    rocker's rotation; the rigid bar re-tilts so its top pin stays on the lever
    circle, and the hook follows the lever."""
    return _hook_displacement_at_rocker(theta, rocker_angle(theta, nom), d, nom)


def _hook_displacement_at_rocker(
    theta: np.ndarray, tr: np.ndarray, d: float, nom: Nominal
) -> np.ndarray:
    """Station-dependent hook motion using an already-solved rocker cycle."""
    k0x, k0y = rest_contact(d, nom)
    return _hook_from_contacts(tr, k0x, k0y, nom)


def _hook_from_contacts(tr: np.ndarray, k0x, k0y, nom: Nominal) -> np.ndarray:
    """Hook motion for the rest contact ``(k0x, k0y)`` riding the rocker
    cycle ``tr``."""
    return nom.hook_arm * np.sin(_lever_phi(tr, k0x, k0y, nom) + nom.hook_skew)


def _lever_phi(tr: np.ndarray, k0x, k0y, nom: Nominal) -> np.ndarray:
    """Lever tilt for the rest contact ``(k0x, k0y)`` riding the rocker cycle
    ``tr`` (``channel_kinematics.solve_state``'s ``lever_tilt``, in radians)."""
    kx = k0x * np.cos(tr) - k0y * np.sin(tr)
    ky = k0x * np.sin(tr) + k0y * np.cos(tr)
    beta = _lever_tilt(kx, ky, nom)
    s, c = np.sin(beta), np.cos(beta)
    tx = kx - (nom.contact_dx * c - nom.contact_dy * s) + nom.bar_len * s
    ty = ky - (nom.contact_dx * s + nom.contact_dy * c) + nom.bar_len * c
    return np.arctan2(ty - nom.fulcrum_dy, nom.fulcrum_dx - tx)


# A channel spring's catalogue length is its anchor-to-hole span less the seat
# take-up: both seats sit fixed distances along the spring's line from the
# anchor eye and the hole (_channel_spring_seats.channel_pose), and the length
# is measured inside hook to inside hook.
_CHANNEL_SEAT_TAKEUP_MM = (
    channel_seats._CHANNEL_LOWER_OFFSET
    + channel_seats._CHANNEL_UPPER_DROP
    - channel_stock.COIL_ID_MM
)


def _channel_spring_span(phi: np.ndarray, nom: Nominal) -> np.ndarray:
    """Anchor eye to lever spring hole (mm) at lever tilt ``phi``, the anchor
    seated on the summing lever at rest."""
    ax = spring_mount_geom.KNIFE[0] + nom.sum_hole_x - ROCKER_PIVOT_XY[0]
    ay = channel_seats.CHANNEL_ANCHOR_XY[1] - ROCKER_PIVOT_XY[1]
    hx = nom.fulcrum_dx - nom.hook_arm * np.cos(phi + nom.hook_skew)
    hy = nom.fulcrum_dy + nom.hook_arm * np.sin(phi + nom.hook_skew)
    return np.hypot(hx - ax, hy - ay)


def _channel_spring_lengths_at_rocker(tr: np.ndarray, d: float, nom: Nominal) -> np.ndarray:
    k0x, k0y = rest_contact(d, nom)
    return _channel_spring_span(_lever_phi(tr, k0x, k0y, nom), nom) - _CHANNEL_SEAT_TAKEUP_MM


def channel_spring_lengths(theta: np.ndarray, d: float, nom: Nominal) -> np.ndarray:
    """Catalogue length (inside hook to inside hook, mm) of the channel spring
    over the cam cycle ``theta`` for an amplitude bar at station ``d`` (#4668).

    The hole rides the lever as ``hook_displacement`` has it; the anchor stays
    seated (not backed out) on the summing lever at rest."""
    return _channel_spring_lengths_at_rocker(rocker_angle(theta, nom), d, nom)


def channel_spring_station_floor(
    nom: Nominal, back_out_mm: float = 0.0, samples: int = 720
) -> float:
    """The most negative station (mm) at which a channel spring stays at or
    above its catalogue free length over a whole crank turn, its anchor backed
    out ``back_out_mm`` (#4668).

    The CAD's stations run 0..d_max, where the spring never nears its free
    length; a negative station drops the hole as the cam turns, and past this
    floor the spring would go slack at the bottom of the stroke. Backing the
    anchor out lifts its eye along the tap's axis, which shortens the spring by
    at most the back-out; it is charged in full."""
    theta = np.linspace(0.0, 2.0 * math.pi, samples, endpoint=False)
    tr = rocker_angle(theta, nom)
    free = ch_vn_channel_spring_installed_spec.FREE_LENGTH_MM

    def slack(d: float) -> bool:
        return float(_channel_spring_lengths_at_rocker(tr, d, nom).min()) - back_out_mm < free

    lo, hi = -nom.d_max, 0.0
    if slack(hi):
        raise ValueError("the channel spring goes slack at station 0; there is no floor")
    if not slack(lo):
        return lo
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if slack(mid):
            lo = mid
        else:
            hi = mid
    return hi


# #2434 F13: an amplitude bar holds its station on the rocker's top edge by
# friction alone. The coefficient its oiled foot can count on is the static
# figure for lubricated steel on steel, Machinery's Handbook 31st ed., p. 173,
# Table 1 (from Bowden and Tabor, The Friction and Lubrication of Solids, 1950);
# the same page gives 0.8 for clean, dry steel. MHA-CH-01 and MHA-CH-06 are
# both oiled steel (their registry finishes).
OILED_STEEL_STATIC_FRICTION = 0.16


def station_hold_friction(
    nom: Nominal, step_mm: float = 1.0, samples: int = 720
) -> dict[str, float | bool]:
    """The friction coefficient an amplitude bar's foot needs to keep its
    station on the rocker's R800 top edge over a crank turn (#2434 F13).

    The bar is a two-force member: the lever's pin at its top, its notch roof
    on the arc at its foot, the channel spring loading it in compression, so
    the arc pushes on the foot along the line from the roof's contact to the
    top pin. At crank home that line is the arc's normal (the top pin sits at
    the arc's centre), so nothing drives the bar along the arm. As the cam
    lifts the rocker's bar side off level, the arc's centre swings off the pin
    and the line leans off the normal by about the rocker's angle; the foot
    holds while the tangent of that lean stays under the contact's static
    friction.
    The flat roof bridges the concave arc, so the line may pass through
    either of its corners: both are taken, at every station of the travel
    and every cam angle of a turn (``hook_displacement``'s poses: the contact
    rides the rocker, the bar re-tilts to keep its pin on the lever circle).
    Returns the worst coefficient, where it occurs, and whether a slip there
    would carry the bar outward, away from the pivot (it carries it inward:
    the lifted arm slopes up outward and the compressed bar slides down it)."""
    theta = np.arange(samples) * 2.0 * math.pi / samples
    tr = rocker_angle(theta, nom)[None, :]
    stations = _station_grid(nom, step_mm)
    k0x, k0y = (v[:, None] for v in _rest_contacts(stations, nom))
    c, s = np.cos(tr), np.sin(tr)
    kx = k0x * c - k0y * s
    ky = k0x * s + k0y * c
    beta = _lever_tilt(kx, ky, nom)
    sb, cb = np.sin(beta), np.cos(beta)
    tx = kx - (nom.contact_dx * cb - nom.contact_dy * sb) + nom.bar_len * sb
    ty = ky - (nom.contact_dx * sb + nom.contact_dy * cb) + nom.bar_len * cb
    ax, ay = -nom.arc_cy * s, nom.arc_cy * c  # the arc's centre rides the rocker
    worst = np.zeros_like(kx)
    for corner in (0.0, 2.0 * nom.contact_dx):  # the roof runs along the bar's x
        px, py = kx - corner * cb, ky - corner * sb
        fx, fy, nx, ny = tx - px, ty - py, ax - px, ay - py
        # the friction the arc must put on the foot along its outward tangent,
        # over the push along its normal: positive holds back an inward slip
        ratio = (fx * ny - fy * nx) / (fx * nx + fy * ny)
        worst = np.where(np.abs(ratio) > np.abs(worst), ratio, worst)
    at = np.unravel_index(int(np.argmax(np.abs(worst))), worst.shape)
    return {
        "coefficient": float(abs(worst[at])),
        "station_mm": float(stations[at[0]]),
        "cam_deg": float(math.degrees(theta[at[1]])),
        "rocker_deg": float(math.degrees(tr[0, at[1]])),
        "slips_outward": bool(worst[at] < 0.0),
        "static_friction": OILED_STEEL_STATIC_FRICTION,
    }


def linear_gain(nom: Nominal) -> float:
    """Ideal hook displacement per mm of station per unit cosine: the
    small-angle transfer (hook/bar-pin) * ecc / pin radius."""
    return (nom.hook_arm / nom.bar_pin_arm) * nom.ecc / math.hypot(nom.pin_x, nom.pin_y)


def harmonic_content(
    d: float, nom: Nominal, samples: int = 720, null: float = 0.0
) -> dict[str, float]:
    """DC, fundamental and 2nd/3rd harmonic of one channel's hook motion at
    station ``d``, in mm, plus the gain relative to the ideal linear transfer
    measured from the null station (``null``, where the fundamental vanishes)."""
    th = np.arange(samples) * 2.0 * math.pi / samples
    u = hook_displacement(th, d, nom)
    out: dict[str, float] = {"dc": float(u.mean())}
    for m in (1, 2, 3):
        a = 2.0 * float(np.mean(u * np.cos(m * th)))
        b = 2.0 * float(np.mean(u * np.sin(m * th)))
        out[f"c{m}"] = math.hypot(a, b)
        out[f"c{m}_cos"] = a
    ideal = linear_gain(nom) * (d - null)
    out["gain_vs_linear"] = out["c1_cos"] / ideal if ideal else float("nan")
    return out


def null_station(nom: Nominal) -> float:
    """Station (mm) at which a channel's fundamental vanishes -- where the
    measuring stick's zero belongs. Nonzero because the slide arc sits above the
    pivot centreline and the swing is one-sided."""
    th = np.arange(360) * 2.0 * math.pi / 360

    def c1(d: float) -> float:
        return 2.0 * float(np.mean(hook_displacement(th, d, nom) * np.cos(th)))

    lo, hi = -5.0, 5.0
    f_lo = c1(lo)
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        f_mid = c1(mid)
        if (f_mid < 0) == (f_lo < 0):
            lo, f_lo = mid, f_mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# --------------------------------------------------------------------------
# Readout: the coefficient a human reads off the trace
# --------------------------------------------------------------------------

THETA_K = np.arange(K_MAX + 1) * math.pi / N_ELEMENTS
HARMONICS = np.arange(1, N_ELEMENTS + 1)


def reference_inputs() -> dict[str, np.ndarray]:
    """Ordinates x_i (i = 1..20), 0 <= x <= 1. Station d_i = x_i * d_max.

    Signed ordinates are NOT realised as negative stations: the built CAD keeps
    every bar on the lifting side (build_channel_assembly rejects
    amplitude_mm < 0). A signed function is analysed by lifting it with a
    constant (its k >= 1 coefficients are invariant; k = 0 is corrected), so
    the signed +/-1 square input is the 1/0 pattern below."""
    i = HARMONICS.astype(float)
    return {
        "all_ones": np.ones(N_ELEMENTS),  # constant: only k=0 survives
        "rect_half": (i <= 10).astype(float),  # step at the half range
        "gaussian_a0p1": np.exp(-((0.1 * i) ** 2)),  # Michelson trial 2, x in elements
        "alternating": np.where(
            i % 2 == 0, 0.0, 1.0
        ),  # lifted +/-1 square: odd channels on
        "pair_1_20": np.where(
            (i == 1) | (i == 20), 1.0, 0.0
        ),  # sparse: two channels, no averaging
    }


def ideal_coefficients(x: np.ndarray) -> np.ndarray:
    """A_k = sum_i x_i cos(i theta_k), the 20-element rule the machine realises."""
    return np.cos(np.outer(THETA_K, HARMONICS)) @ x


PERIOD = np.arange(720) * 2.0 * math.pi / 720


def read_coefficients(
    readings_mm: np.ndarray, x_read: np.ndarray, kappa: np.ndarray
) -> np.ndarray:
    """Steps 3-4 of the shipped readout procedure, in the units the operator
    has: ``readings_mm`` are the pen readings r_k off the mean line at each
    theta_k, ``x_read`` the recorded read ordinates, ``kappa`` the table's
    c2/c1 at each bar's station. The k=0 reading is s*(S + C2) for the
    unknown pen scale s, with S = sum x_read and C2 = sum x_read*kappa both
    known ordinate-unit sums, so s = r_0/(S + C2) -- no internal trace unit.
    Returns O_k in ordinate units with the second-harmonic term removed; the
    caller subtracts the read-vs-set vector."""
    cos_2k = np.cos(2.0 * np.outer(THETA_K, HARMONICS))
    s = readings_mm[0] / float(np.sum(x_read) + np.sum(x_read * kappa))
    return readings_mm / s - cos_2k @ (x_read * kappa)


def coefficient_errors_pct(measured: np.ndarray, x: np.ndarray) -> np.ndarray:
    """e_k in % of the greatest ideal term (Michelson's normalisation)."""
    ideal = ideal_coefficients(x)
    return 100.0 * (measured - ideal) / np.max(np.abs(ideal))


def second_harmonic(u: np.ndarray, grid: np.ndarray) -> float:
    """c2 (cosine component, trace units) of one channel's one-cycle motion --
    the slider-crank distortion the readout correction subtracts."""
    return 2.0 * float(np.mean(u * np.cos(2.0 * grid)))


_READ_GRID = np.arange(1440) * 2.0 * math.pi / 1440


_READ_TABLES: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}
_CYCLE_TABLES: dict[tuple, "CycleTable"] = {}
_CYCLE_DERIVATIVES: dict[tuple, dict[str, "CycleTable"]] = {}

# Budget features that perturb channel kinematics (Nominal field moved radially):
# eccentricity sets c2/c1 ~ e/L and pin radius sets rocker nonlinearity, so the
# Monte Carlo samples linearised deviated cycles (`cycle_derivatives`).
# summing_hook_arm and spring_rate are pure gain scalars.
WAVEFORM_FIELDS = {
    "cam_eccentricity": "ecc",
    "rocker_rod_pin_radius": "pin_x",
    "lever_bar_pin_arm": "bar_pin_arm",
    "lever_spring_hook_arm": "hook_arm",
}


def feature_axes(nom: Nominal) -> dict[str, tuple[tuple[str, float], ...]]:
    """Per kinematic feature, the Nominal fields its +/-tolerance moves and the
    field units per mm of deviation. A hole held by a diametral POSITION zone
    (the rocker rod pin, the lever's bar pin and spring eye: zone = 2 x the
    budget's +/-tol) may sit off both radially AND tangentially, so those draw
    two axes -- the Monte Carlo samples the zone's bounding square, a superset
    of the disc. Tangential: the rod pin's ``pin_y``; on the lever, a hole
    offset of delta skews the hook direction from the bar-pin direction by
    delta/arm (``hook_skew``). The summing-lever spring hole's tangential
    (vertical) offset leaves its horizontal moment arm unchanged to first
    order, so ``summing_hook_arm`` stays one gain axis."""
    return {
        "cam_eccentricity": (("ecc", 1.0),),
        "rocker_rod_pin_radius": (("pin_x", 1.0), ("pin_y", 1.0)),
        "lever_bar_pin_arm": (
            ("bar_pin_arm", 1.0),
            ("hook_skew", -1.0 / nom.bar_pin_arm),
        ),
        "lever_spring_hook_arm": (("hook_arm", 1.0), ("hook_skew", 1.0 / nom.hook_arm)),
        "axis_dx": (("axis_dx", 1.0),),
    }


DERIVATIVE_FIELDS = (
    "ecc",
    "pin_x",
    "pin_y",
    "bar_pin_arm",
    "hook_arm",
    "hook_skew",
    "axis_dx",
)
# Kinematic features whose one machine-wide draw shifts all 20 channels alike
# (the drum shaft and rocker pivot shaft each span the whole bank, #849).
COMMON_WAVEFORM_FEATURES = frozenset({"axis_dx"})


@dataclass(frozen=True)
class CycleTable:
    """One channel's PHYSICAL hook cycle at every station a drawn machine can
    put a bar on (0.25 mm grid from the pivot zero, the travel stop appended
    when it is not on the grid, and ``STATION_MARGIN_MM`` of whole steps below
    the zero and past the stop), for
    vectorised lookup: ``cycles[s, a]`` is the hook displacement (mm) at
    station ``stations[s]`` and crank angle ``_READ_GRID[a]``; ``mean`` its
    per-period mean line; ``read`` the read ordinate (fundamental / full-scale
    fundamental); ``kappa`` c2/c1. The Monte Carlo perturbs THIS waveform --
    so a gain error scales the second harmonic and a phase error rotates it at
    twice the phase, and a kinematic deviation reshapes it -- then runs the
    shipped correction. A derivative table (``cycle_derivatives``) has the
    same layout with ``cycles``/``mean`` holding d(cycle)/d(field)."""

    stations: np.ndarray
    cycles: np.ndarray
    mean: np.ndarray
    read: np.ndarray
    kappa: np.ndarray

    def sample(self, d: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        """Bilinear lookup of the cycle at stations ``d`` and angles ``alpha``
        (rad, any real; periodic), broadcast together. Station brackets come
        from the station array itself (the last interval may be short)."""
        d, alpha = np.broadcast_arrays(d, alpha)
        return self._sample_with_brackets(self._sample_brackets(d, alpha))

    def _sample_brackets(
        self, d: np.ndarray, alpha: np.ndarray
    ) -> tuple[np.ndarray, ...]:
        """Lookup indices/fractions, leaving broadcastable station axes small.

        The station bracket is the flat offset of its row in the C-order
        (station, angle) table, so a lookup adds the angle index and gathers
        with one ``take`` per corner: the same elements as two-axis fancy
        indexing at a fraction of the cost."""
        st = self.stations
        s0 = np.clip(np.searchsorted(st, d, side="right") - 1, 0, len(st) - 2)
        sf = np.clip((d - st[s0]) / (st[s0 + 1] - st[s0]), 0.0, 1.0)
        n = self.cycles.shape[1]
        ai = (alpha % (2.0 * math.pi)) / (2.0 * math.pi) * n
        a_floor = ai.astype(int)
        a0 = a_floor % n
        af = ai - a_floor
        a1 = (a0 + 1) % n
        return s0 * n, sf, a0, af, a1

    def _sample_with_brackets(self, brackets: tuple[np.ndarray, ...]) -> np.ndarray:
        """Apply a per-call lookup shared by tables on the same grid."""
        row0, sf, a0, af, a1 = brackets
        row1 = row0 + self.cycles.shape[1]
        c = self.cycles
        top = np.take(c, row0 + a0) * (1.0 - af) + np.take(c, row0 + a1) * af
        bot = np.take(c, row1 + a0) * (1.0 - af) + np.take(c, row1 + a1) * af
        return top * (1.0 - sf) + bot * sf


def _station_grid(nom: Nominal, step_mm: float) -> np.ndarray:
    """The regular grid through the last multiple of ``step_mm`` NOT past the
    stop, then the stop itself (a short last interval when it is off-grid) --
    never a row beyond the configured travel."""
    n = math.floor(nom.d_max / step_mm + 1e-9)
    stations = np.arange(n + 1) * step_mm
    if not math.isclose(stations[-1], nom.d_max):
        stations = np.append(stations, nom.d_max)
    return stations


# How far a drawn machine's bar can stand off its set station: the ordinate
# terms (rocker_tip_land, stop_face_square, station_setting,
# graduation_position) add up to 0.61 mm. Nothing stops a bar at the pivot
# zero or at full scale -- the rocker's top edge runs on past both, and the
# stick sets a bar at zero like any other station (#4615) -- so the tables
# reach this far beyond both ends, and _channel_model refuses a draw past them.
STATION_MARGIN_MM = 1.0


def _table_grid(nom: Nominal, step_mm: float) -> np.ndarray:
    """``_station_grid`` with whole steps covering ``STATION_MARGIN_MM`` added
    below the pivot zero and past the stop."""
    n = math.ceil(STATION_MARGIN_MM / step_mm - 1e-9)
    return np.concatenate(
        [
            -step_mm * np.arange(n, 0, -1),
            _station_grid(nom, step_mm),
            nom.d_max + step_mm * np.arange(1, n + 1),
        ]
    )


def _cycles_at(stations: np.ndarray, nom: Nominal) -> np.ndarray:
    # Rocker motion depends only on crank angles and nominal, not bar station.
    # Vectorise rest-contact bisections across stations (bit-identical to single-
    # station solves, test_shared_table_rocker_matches_original_station_loop);
    # keep hook bisection per station to stay cache-resident.
    stations = np.asarray(stations, dtype=float)
    tr = rocker_angle(_READ_GRID, nom)
    k0x, k0y = _rest_contacts(stations, nom)
    return np.array(
        [
            _hook_from_contacts(tr, float(x), float(y), nom)
            for x, y in zip(k0x, k0y, strict=True)
        ]
    )


def cycle_table(nom: Nominal, step_mm: float = 0.25) -> CycleTable:
    """``CycleTable`` for ``nom``, cached (the same ~350 exact-kinematics
    solves ``read_table`` makes, kept whole instead of reduced to c1).

    Keyed on (nominal, step): a coarser grid is a DIFFERENT table, so a
    diagnostic asking for step 1.0 must not prime the budget's 0.25 grid."""
    key = (astuple(nom), step_mm)
    if key not in _CYCLE_TABLES:
        stations = _table_grid(nom, step_mm)
        cycles = _cycles_at(stations, nom)
        c1 = 2.0 * (cycles * np.cos(_READ_GRID)).mean(axis=1)
        c2 = 2.0 * (cycles * np.cos(2.0 * _READ_GRID)).mean(axis=1)
        # the stop's row (a grid row within isclose of d_max stands for it)
        full = int(np.argmin(np.abs(stations - nom.d_max)))
        _CYCLE_TABLES[key] = CycleTable(
            stations, cycles, cycles.mean(axis=1), c1 / c1[full], c2 / c1
        )
    return _CYCLE_TABLES[key]


def cycle_derivatives(nom: Nominal, step_mm: float = 0.25) -> dict[str, CycleTable]:
    """d(cycle)/d(field) per ``DERIVATIVE_FIELDS`` Nominal field, on
    ``cycle_table``'s grid, by central differences of the exact kinematics
    (h = 0.05 mm, or 0.05/arm rad for the skew; the tolerances are 0.025-0.15
    mm, so first order is exact to ~1e-6 of the cycle). ``read``/``kappa`` of
    a derivative table are unused (zeros). Keyed on (nominal, step), like
    ``cycle_table``."""
    key = (astuple(nom), step_mm)
    if key not in _CYCLE_DERIVATIVES:
        stations = _table_grid(nom, step_mm)
        out = {}
        for field in DERIVATIVE_FIELDS:
            h = 0.05 / nom.hook_arm if field == "hook_skew" else 0.05
            hi = _cycles_at(stations, replace(nom, **{field: getattr(nom, field) + h}))
            lo = _cycles_at(stations, replace(nom, **{field: getattr(nom, field) - h}))
            dc = (hi - lo) / (2.0 * h)
            zeros = np.zeros(len(stations))
            out[field] = CycleTable(stations, dc, dc.mean(axis=1), zeros, zeros)
        _CYCLE_DERIVATIVES[key] = out
    return _CYCLE_DERIVATIVES[key]


def read_table(nom: Nominal, step_mm: float = 0.25) -> tuple[np.ndarray, np.ndarray]:
    """(station, read ordinate) samples over ``cycle_table``'s stations, for
    vectorised lookup (``np.interp``) of the ordinate a bar at ANY reachable
    station contributes -- the Monte Carlo's physical baseline. Cached per
    nominal AND step, like ``cycle_table``: ~350 exact-kinematics solves once,
    not per draw."""
    key = (astuple(nom), step_mm)
    if key not in _READ_TABLES:
        t = cycle_table(nom, step_mm)
        _READ_TABLES[key] = (t.stations, t.read)
    return _READ_TABLES[key]


@dataclass(frozen=True)
class MagnifierSetup:
    """How one trial is fitted to the pen stroke: the ordinate scale the bars
    are set at (1 = the ordinate 1 is full-scale travel; < 1 = the operator
    scaled every ordinate down so the k=0 peak fits the stroke at the minimum
    magnification), the clamp's knife radius (its station on the rod), how
    much of the stroke the k=0 reading spans (< 1 only when the as-built
    station is not enough), the k=0 reading, and the wire moment arm the
    station realises (what the pen gain is proportional to)."""

    ordinate_scale: float
    lever_r: float
    stroke_fill: float
    k0_reading_mm: float
    wire_arm: float


class NominalTrial:
    """The NOMINAL machine (no tolerances) run through the shipped procedure
    on one ordinate vector, from the exact kinematics: every bar on the lifting
    side (station = x_i * d_max >= 0, the only poses the CAD builds), the pen
    trace summed from each channel's one-cycle hook motion, the readings taken
    off the trial's own mean line, then ``read_coefficients`` and the
    read-vs-set vector. One instance caches the per-station cycles."""

    def __init__(self, nom: Nominal) -> None:
        self.nom = nom
        self.grid = np.arange(1440) * 2.0 * math.pi / 1440
        self._cycle: dict[float, np.ndarray] = {}
        # Every station shares one rocker cycle: it depends on the grid and the
        # nominal alone, so solve it once instead of once per station.
        self._rocker = rocker_angle(self.grid, nom)
        self.f_full = self.fundamental(nom.d_max)

    def one_cycle(self, d: float) -> np.ndarray:
        if d not in self._cycle:
            self._cycle[d] = _hook_displacement_at_rocker(
                self.grid, self._rocker, d, self.nom
            )
        return self._cycle[d]

    def _prime(self, stations: np.ndarray) -> None:
        """Solve every uncached station's cycle, the rest contacts in one batch.

        A one-element rest-contact bisection is all per-call overhead; solving
        them together is elementwise, so each cycle equals ``one_cycle``'s."""
        missing = [
            d for d in dict.fromkeys(float(d) for d in stations) if d not in self._cycle
        ]
        if not missing:
            return
        k0x, k0y = _rest_contacts(np.array(missing), self.nom)
        for d, x, y in zip(missing, k0x, k0y, strict=True):
            self._cycle[d] = _hook_from_contacts(self._rocker, float(x), float(y), self.nom)

    def fundamental(self, d: float) -> float:
        return 2.0 * float(np.mean(self.one_cycle(d) * np.cos(self.grid)))

    def kappa(self, stations: np.ndarray) -> np.ndarray:
        """The table's c2/c1 at each bar's station."""
        self._prime(stations)
        return np.array(
            [
                second_harmonic(self.one_cycle(float(d)), self.grid)
                / self.fundamental(float(d))
                for d in stations
            ]
        )

    def x_read(self, stations: np.ndarray) -> np.ndarray:
        """The table's read ordinate at each bar's station (signed)."""
        self._prime(stations)
        return np.array([self.fundamental(float(d)) / self.f_full for d in stations])

    def trace(self, stations: np.ndarray, th: np.ndarray) -> np.ndarray:
        """The pen trace y(theta) (hook-displacement units) -- channel j runs
        j cycles per fundamental period."""
        self._prime(stations)
        y = np.zeros_like(th)
        for j, d in zip(HARMONICS, stations):
            y += np.interp(
                (j * th) % (2 * math.pi),
                self.grid,
                self.one_cycle(float(d)),
                period=2 * math.pi,
            )
        return y

    def readout(
        self,
        x: np.ndarray,
        *,
        theta_error: float = 0.0,
        null_lift: float | None = None,
        correct_second_harmonic: bool = True,
        calibrated_stick: bool = True,
        scale: float = 1.0,
    ) -> np.ndarray:
        """O_k in ordinate units through the procedure. ``theta_error`` (rad of
        fundamental angle) reads the pen at theta_k + error while every
        correction is still evaluated at theta_k -- the crank stopped off its
        index. ``null_lift`` (no calibrated stick: x_read = x + lift) and the
        two switches reproduce the report's correction cascade."""
        stations = scale * x * self.nom.d_max
        if calibrated_stick:
            x_read = self.x_read(stations) / scale
        else:
            x_read = x + (null_lift or 0.0) / scale
        kappa = self.kappa(stations) if correct_second_harmonic else np.zeros_like(x)
        zero = float(np.mean(self.trace(stations, PERIOD)))
        readings = self.trace(stations, THETA_K + theta_error) - zero
        measured = read_coefficients(readings, x_read, kappa)
        # what the operator subtracts: the known deviation of every channel's
        # read ordinate from its set ordinate: the null-lift vector (20*lift
        # at k=0, -lift at odd k) or, with a calibrated stick, the table's
        # full per-channel deviation vector.
        return measured - ideal_coefficients(x_read - x)

    def k0_hook_mm(self, stations: np.ndarray) -> float:
        """The k=0 (theta = 0) reading off the mean line, in summed hook
        displacement (mm) -- what ``pen_gain`` turns into pen travel. A
        magnitude: the CAD's hand reads a +X bar negative at the top of stroke
        (the sign convention the procedure absorbs)."""
        zero = float(np.mean(self.trace(stations, PERIOD)))
        return abs(float(self.trace(stations, THETA_K[:1])[0]) - zero)

    def peak_bars(self, stations: np.ndarray) -> float:
        """The k=0 (theta = 0) peak in full-scale-bar units, from the station
        table alone: sum_i x_read,i (1 + kappa_i) -- each bar's fundamental
        plus the second harmonic riding its crest. This is S + C_2 of the
        procedure's step 3, and what the operator can compute before cranking;
        ``k0_hook_mm`` is the same number from the trace (asserted equal in
        test_error_budget)."""
        x_read = self.x_read(stations)
        return float(np.sum(x_read * (1.0 + self.kappa(stations))))

    def ordinate_scale_for(self, x: np.ndarray, capacity: float) -> float:
        """The largest scale f in (0, 1] at which the bars set at f * x * d_max
        have peak_bars <= capacity -- the executable rule of READOUT.md step 1.
        Not proportional: the idle bars' read ordinate is a fixed lift, so
        S(f) + C_2(f) is affine in f, not linear."""
        if self.peak_bars(x * self.nom.d_max) <= capacity:
            return 1.0
        lo, hi = 0.0, 1.0
        for _ in range(50):
            mid = 0.5 * (lo + hi)
            if self.peak_bars(mid * x * self.nom.d_max) > capacity:
                hi = mid
            else:
                lo = mid
        return 0.5 * (lo + hi)

    def magnifier_setup(self, x: np.ndarray) -> MagnifierSetup:
        """Fit the trial to the pen: the k=0 reading must span the half-stroke
        (Michelson's normalisation to the greatest term, book p. 99: "scaled by
        adjusting the magnifying lever"). Solve the wire moment arm that does
        it and the clamp station that realises it (``clamp_radius_for_arm``);
        below the arm at the conservative operating minimum the operator
        instead scales every ordinate down (``ordinate_scale_for`` against the
        component's ordinate CAPACITY). Neither nominal travel nor extra
        as-made fit-up travel is credited. Above the arm at the as-built station
        the reading falls short of the stroke by ``stroke_fill``. Both the
        minimum and built stations are natively CAD-gated in ``verify:kinematics``."""
        nom = self.nom
        pen_per_bar = pen_gain_per_arm_mm(nom) * abs(self.f_full)  # per arm mm
        peak = self.peak_bars(x * nom.d_max)
        if peak <= 0.0:
            raise ValueError("k=0 reading is not positive; the input is not lifted")
        arm_req = nom.pen_half / (pen_per_bar * peak)
        arm_min = wire_moment_arm(nom, nom.lever_r_min)
        arm_built = wire_moment_arm(nom, nom.lever_r_built)
        if arm_req >= arm_built:
            return MagnifierSetup(
                1.0,
                nom.lever_r_built,
                arm_built / arm_req,
                pen_per_bar * arm_built * peak,
                arm_built,
            )
        if arm_req >= arm_min:
            return MagnifierSetup(
                1.0,
                clamp_radius_for_arm(nom, arm_req),
                1.0,
                pen_per_bar * arm_req * peak,
                arm_req,
            )
        capacity = nom.pen_half / (pen_per_bar * arm_min)
        f = self.ordinate_scale_for(x, capacity)
        return MagnifierSetup(
            f,
            nom.lever_r_min,
            1.0,
            pen_per_bar * arm_min * self.peak_bars(f * x * nom.d_max),
            arm_min,
        )


def nominal_design_errors(
    nom: Nominal,
    null_lift: float = 0.0,
    correct_second_harmonic: bool = False,
    calibrated_stick: bool = False,
) -> dict[str, dict[str, float]]:
    """Coefficient errors of the NOMINAL machine per reference input
    (``NominalTrial.readout``), at each stage of the correction cascade.

    A bar parked at the pivot zero still moves -- the null station lies at
    ``null_station()`` < 0, unreachable -- so every channel reads as ordinate
    (d_i - d0)/d_max: a COMMON lift of ``null_lift`` = -d0/d_max on every
    channel. Under the 20-element rule a lift reads N*lift at k=0 and -lift at
    every odd k; pass ``null_lift`` to subtract that known vector after the
    k=0 normalisation (the buildable form of "zero the stick at the null
    station"). ``correct_second_harmonic`` applies the readout correction of
    tolerance-policy.md: the operator subtracts sum_i x_i^read kappa_i cos(2 i
    theta_k) using the per-station kappa (= c2/c1) table -- the READ ordinate,
    since an idle bar's c2 is not zero (its c1 is the null lift, not 0).
    ``calibrated_stick`` graduates the stick from single-channel runs instead
    of a ruler (Michelson's "hand stamped, unevenly spaced" stick): each
    channel's fundamental is read as the ordinate the calibration table
    assigns its station, so the machine-hand gain curvature (-1.010 at the
    null to -1.025 at full scale) is removed."""
    trial = NominalTrial(nom)
    out: dict[str, dict[str, float]] = {}
    for name, x in reference_inputs().items():
        measured = trial.readout(
            x,
            null_lift=null_lift,
            correct_second_harmonic=correct_second_harmonic,
            calibrated_stick=calibrated_stick,
        )
        e = coefficient_errors_pct(measured, x)
        out[name] = {"mae": float(np.mean(np.abs(e))), "max": float(np.max(np.abs(e)))}
    return out


# --------------------------------------------------------------------------
# Layer 2: linear sensitivities
# --------------------------------------------------------------------------


def gain_sensitivities(nom: Nominal) -> dict[str, float]:
    """Calibrated channel-gain sensitivities: % per feature unit.

    Every channel shares the rotational stiffness denominator, which the
    calibration run removes. Differentiate the loaded lift-torque numerator,
    including line-angle and initial-tension effects, rather than treating a
    manufactured hole displacement as a perpendicular moment-arm displacement.
    """
    channel = spring_force_model.channel_response(
        nom.sum_hole_x, nom.spring_rate, nom.spring_initial_tension
    )
    r_pin = math.hypot(nom.pin_x, nom.pin_y)
    return {
        "cam_eccentricity": 100.0 / nom.ecc,
        "rocker_rod_pin_radius": -100.0 * nom.pin_x / r_pin**2,
        "lever_bar_pin_arm": -100.0 / nom.bar_pin_arm,
        "lever_spring_hook_arm": 100.0 / nom.hook_arm,
        "summing_hook_arm": 100.0 * channel.hole_gain_per_mm,
        "spring_rate": channel.rate_gain_per_fraction,  # % per %
        "spring_initial_tension": 100.0 * channel.initial_gain_per_n,  # % per N
    }


def finite_difference_check(
    nom: Nominal, d: float | None = None
) -> dict[str, tuple[float, float]]:
    """Analytic gain sensitivity vs central finite differences of the exact
    fundamental amplitude at station ``d``: (analytic, numeric) % per mm."""
    d = nom.d_max if d is None else d
    th = np.arange(360) * 2.0 * math.pi / 360

    def c1(n: Nominal) -> float:
        return 2.0 * float(np.mean(hook_displacement(th, d, n) * np.cos(th)))

    base = c1(nom)
    analytic = gain_sensitivities(nom)
    out = {}
    for key, field in WAVEFORM_FIELDS.items():
        h = 0.05
        hi = c1(replace(nom, **{field: getattr(nom, field) + h}))
        lo = c1(replace(nom, **{field: getattr(nom, field) - h}))
        out[key] = (analytic[key], 100.0 * (hi - lo) / (2.0 * h) / base)
    return out


# --------------------------------------------------------------------------
# Layer 3: Monte Carlo of the budget's tolerances
# --------------------------------------------------------------------------


def edge_break_mm() -> float:
    """The flank length the title block's edge break may take off the key's
    top corner: a C0.25 chamfer's leg is at most 0.25, and an R0.25 break
    sets back R*cot(a/2) <= R at the key's square corner."""
    row = _config.title_block("edge_break")
    return max(float(row["radius_mm"]), float(row["chamfer_max_mm"]))


def _key_levers(dia_band: tuple[float, float]) -> tuple[float, float, float]:
    """(shortest keyway lever, longest keyway lever, longest keyseat lever) on
    the keyed Ø9.525 land, mm, each measured along the key's centreline from
    the axis (cone_land_key): a turn of the gear or the key moves a flank
    contact by the angle times that coordinate. The gear's keyway flank bears
    on the key's flank up to the key's top, the key's on the keyseat's flank up
    to the land's surface. The shortest keyway lever is the key at its least
    height in the shallowest keyseat on the largest land, less the title
    block's edge break on the key's top corner; it must stay above the gear's
    largest bore, where the keyway flank starts."""
    edge_break = edge_break_mm()
    radius_lo = (cone_land_key.LAND_DIA_MM + min(dia_band)) / 2.0
    radius_hi = (cone_land_key.LAND_DIA_MM + max(dia_band)) / 2.0
    s_lo = cone_land_key.KEYSEAT_S_MM + min(cone_land_key.KEYSEAT_S_BAND)
    s_hi = cone_land_key.KEYSEAT_S_MM + max(cone_land_key.KEYSEAT_S_BAND)
    key_lo = cone_land_key.KEY_SIZE_MM + min(cone_land_key.KEY_STOCK_BAND)
    key_hi = cone_land_key.KEY_SIZE_MM + max(cone_land_key.KEY_STOCK_BAND)
    seat_w_lo = cone_land_key.KEYSEAT_WIDTH_MM + min(cone_land_key.KEYSEAT_WIDTH_BAND)
    short = (s_lo - radius_hi) + key_lo - edge_break
    bore_hi = (
        cone_land_key.LAND_DIA_MM + max(gear_seat_fit.seat_bore_band(dia_band))
    ) / 2.0
    if short <= bore_hi:
        raise ValueError(
            f"the {edge_break} edge break leaves no keyway lever on the "
            f"Ø{cone_land_key.LAND_DIA_MM:.4f} land: key top {short:.4f} under the bore {bore_hi:.4f}"
        )
    return (
        short,
        (s_hi - radius_lo) + key_hi,
        math.sqrt(radius_hi**2 - (seat_w_lo / 2.0) ** 2),
    )


def phase_profiles() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Phase radians = drawn deviation * per-channel scale + fixed residual.

    Cone gear T_i has T_i/120 of its phase at the 120T cylinder cam.  Owner
    decision C1 keyed (2026-11-09, PR #1992): the Ø9.525 land drives the 64T
    and T030..T120 through the MHA-DT-VN-71 key; T024 is bonded (LOCTITE 638)
    on the round land 2, T018 and T012 on MHA-DT-37's spigot and the spigot in
    the shaft, so no D-flat remains.  A keyway's side clearance c is split
    about the key, so cranking one way turns its gear by c / (2 lever), the
    lever the key's top (``_key_levers``) at the print's worst.  The keyed
    land's mean lag is proportional to i and only shifts the crank index, so
    the keyed gears carry no residual and only their keyways' scatter
    (``cone_key_play``); their teeth are indexed off the keyway
    (``cone_flat_clock``).  A bonded gear has no bore feature to index from:
    MHA-DT-00 sets its clock with a blade of the MHA-DT-03-TL-02 phasing comb
    in one of its tooth spaces (owner ruling 2026-11-10), T030's in its own,
    before the compound grabs, and it cures there with no play.  Its scatter
    (``cone_tip_bond_clock``) is its tooth space about that blade at its pitch
    circle, a pitch-arc length: the turn at the cone gear is that arc over its
    pitch radius, and at the cam T_i/120 of it, i.e. 1/(60 m) per mm on every
    bonded gear.  The comb seats on T030's phase-0 tooth, so T030's own clock
    carries into every bonded gear (``phase_draw_columns``): T030 turned by
    delta slides the comb by its pitch arc, which turns each bonded gear by
    the same arc, T030's delta * 30/120 at the cam on every one of them.
    """
    teeth = 6 * np.arange(1, N_ELEMENTS + 1)
    ratio = teeth / 120.0
    keyed = np.isin(teeth, dt_cone_gear_spec.KEYED_TEETH)
    if not np.all(keyed ^ np.isin(teeth, (6, *dt_cone_gear_spec.ROUND_BORE_TEETH))):
        raise ValueError("every cone gear is either keyed or bonded")
    short, _, _ = _key_levers(cone_shaft_land_bands.SECTION_DIA_BANDS[dt_cone_gear_spec.KEYED_LAND])
    key_levers = np.where(keyed, 2.0 * short, np.inf)
    pitch_radius = teeth * dt_cone_gear_spec.MODULE_MM / 2.0
    deg = math.pi / 180.0
    reference = phasing_comb.REFERENCE_TEETH / 120.0
    return {
        "cam_phase": (np.full(N_ELEMENTS, deg), np.zeros(N_ELEMENTS)),
        "mesh_lag_spread": (np.full(N_ELEMENTS, deg), np.zeros(N_ELEMENTS)),
        "cone_flat_clock": (
            np.where(keyed, ratio, reference) * deg,
            np.zeros(N_ELEMENTS),
        ),
        "cone_key_play": (ratio / key_levers, np.zeros(N_ELEMENTS)),
        "cone_tip_bond_clock": (
            np.where(keyed, 0.0, ratio / pitch_radius),
            np.zeros(N_ELEMENTS),
        ),
    }


def phase_draw_columns() -> dict[str, np.ndarray]:
    """Per phase feature drawn once for several channels, the draw column
    each channel reads: the bonded gears read T030's ``cone_flat_clock``, the
    phasing comb's reference (``phase_profiles``)."""
    teeth = 6 * np.arange(1, N_ELEMENTS + 1)
    bonded = np.isin(teeth, phasing_comb.BONDED_TEETH)
    if np.any(bonded == np.isin(teeth, dt_cone_gear_spec.KEYED_TEETH)):
        raise ValueError("the comb phases every bonded cone gear and no keyed one")
    reference = phasing_comb.REFERENCE_TEETH // 6 - 1
    return {"cone_flat_clock": np.where(bonded, reference, np.arange(N_ELEMENTS))}


def draw_feature(
    rng: np.random.Generator, tolerance: float, draws: int, n_axes: int
) -> np.ndarray:
    """One feature's deviations, uniform within +/-``tolerance``: draws x 20,
    or draws x 20 x axes for a position zone (``feature_axes``)."""
    size = (draws, N_ELEMENTS) if n_axes == 1 else (draws, N_ELEMENTS, n_axes)
    return rng.uniform(-tolerance, tolerance, size=size)


# The stick's ruled edge: one graduation per tenth of a division, 0 to 10.
STICK_TICK_COUNT = ms_stick_spec.RULED_EDGE_TICK_COUNT


def draw_budget_feature(
    rng: np.random.Generator,
    key: str,
    tolerance: float,
    draws: int,
    axes: dict[str, tuple[tuple[str, float], ...]],
) -> np.ndarray:
    """``draw_feature`` for budget feature ``key``: draws x 20 (x axes for a
    position zone), except ``graduation_position``, whose one stick carries a
    deviation per graduation (draws x ``STICK_TICK_COUNT``) that every bar set
    against that graduation shares."""
    if key == "graduation_position":
        return rng.uniform(-tolerance, tolerance, size=(draws, STICK_TICK_COUNT))
    return draw_feature(rng, tolerance, draws, len(axes.get(key, ((key, 1.0),))))


@functools.lru_cache(maxsize=None)
def stick_tick_bracket(station_mm: float) -> tuple[int, float]:
    """(graduation index below, fraction toward the next) of the stick reading
    that sets ``station_mm``: the stop interpolated between two graduations,
    or, for a bar at zero, standing on the zero graduation itself (READOUT.md
    step 1). Index 0 is the 0 tick, one per tenth of a division."""
    reading = (
        registration.ZERO_TICK_READING
        if station_mm == 0.0
        else registration.stick_reading(station_mm)
    )
    tenths = reading * ms_stick_geom.MINOR_PER_DIVISION
    below = min(int(math.floor(tenths + 1e-9)), STICK_TICK_COUNT - 2)
    return below, tenths - below


def load_budget(path: Path = BUDGET_YAML) -> dict[str, Any]:
    """The allocation config (cad/config/error_budget.yaml)."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _channel_model(
    x: np.ndarray,
    nom: Nominal,
    dev: dict[str, np.ndarray],
    sens: dict[str, float],
    scale: float = 1.0,
) -> np.ndarray:
    """A_k read from a machine whose channel i has gain g_i and phase phi_i
    built from the drawn deviations ``dev[feature]`` (draws x 20), applied to
    the PHYSICAL hook cycle of each bar at its station (``cycle_table``): the
    pen trace is sum_i g_i u_i(j_i theta + phi_i), so a gain error scales the
    channel's second harmonic with its fundamental and a phase error rotates
    it at twice the phase, and an idle bar's ~0.028 of motion is perturbed by
    that channel's own deviations too, not only by the nominal lift. The
    readings (off each draw's own mean line) then go through the SHIPPED
    correction -- s = r0/(S + C2), the nominal kappa table at the set
    stations, the read-vs-set vector -- exactly as ``NominalTrial.readout``,
    so whatever the fixed nominal correction cannot remove (delta * kappa,
    the rotated second harmonic) lands in the scatter. ``scale`` is the
    trial's ordinate scale (``MagnifierSetup``): the bars stand at
    scale * x * d_max, so a fixed setting error and a fixed idle lift are
    1/scale larger in the trial's own units. Every ordinate term moves a bar
    either way, at zero and at full scale too: nothing stops a bar at either
    end (#4615), so none leaves a mean for the operator to subtract and the
    table row is the set station's. Returns e_k in % FS, shape (draws, K_MAX+1)."""
    draws = next(iter(dev.values())).shape[0]
    log_g = np.zeros((draws, N_ELEMENTS))
    phi = np.zeros((draws, N_ELEMENTS))
    shape: dict[str, np.ndarray] = {}  # Nominal field -> draws x 20 deviation
    axes = feature_axes(nom)
    set_stations = scale * x * nom.d_max
    d = np.broadcast_to(set_stations, (draws, N_ELEMENTS)).copy()
    phases = phase_profiles()
    columns = phase_draw_columns()
    for key, v in dev.items():
        if key in axes:
            # the linearised deviated cycle: its gain AND its shape, per axis
            # (a one-axis feature may arrive as draws x 20). Features in
            # COMMON_WAVEFORM_FEATURES draw one offset per machine common to all
            # 20 channels, as stop_face_square does for stations.
            if key in COMMON_WAVEFORM_FEATURES:
                v = np.broadcast_to(v[:, :1, ...], v.shape)
            comps = v[..., None] if v.ndim == 2 else v
            for (field, per_mm), comp in zip(axes[key], np.moveaxis(comps, -1, 0)):
                shape[field] = shape.get(field, 0.0) + per_mm * comp
        elif key in sens:
            log_g += np.log1p(sens[key] / 100.0 * v)
        elif key in phases:
            per_unit, residual = phases[key]
            if key in columns:
                v = v[..., columns[key]]
            phi += v * per_unit + residual
        elif key == "rocker_tip_land":
            # #2434: the stop bears on the arm's outer tip land, so each
            # arm's land deviation along the stick moves its bar's every
            # station by the same amount; the table row is nominal.
            d = d + v
        elif key == "stop_face_square":
            # One stop sets every bar: a machine's draw, common to all 20.
            d = d + v[..., :1]
        elif key == "station_setting":
            d = d + v
        elif key == "graduation_position":
            # #4614: one stick sets every bar. A graduation deviating by v
            # away from the datum end (the 10 end, on the bar) stands the stop
            # v farther from the bar, so the bar sits v nearer the pivot; the
            # stop between two graduations carries their interpolated error,
            # and bars set at the same reading share it.
            brackets = [stick_tick_bracket(float(s)) for s in set_stations]
            below = np.array([b for b, _ in brackets])
            frac = np.array([w for _, w in brackets])
            d = d - ((1.0 - frac) * v[:, below] + frac * v[:, below + 1])
        else:
            raise KeyError(f"no model for feature {key}")
    g = np.exp(log_g)
    t = cycle_table(nom)
    if np.any(d < t.stations[0]) or np.any(d > t.stations[-1]):
        raise ValueError(
            f"a drawn station leaves the cycle table ({t.stations[0]:g} to "
            f"{t.stations[-1]:g} mm): widen STATION_MARGIN_MM"
        )
    # the operator's table row is the set station's (READOUT.md step 1)
    x_read = np.interp(set_stations, t.stations, t.read) / scale
    kappa = np.interp(set_stations, t.stations, t.kappa)
    tables = cycle_derivatives(nom)
    measured = _read_draws(
        x, t, g, phi, d, x_read, kappa, {f: (tables[f], v) for f, v in shape.items()}
    )
    # Nominal machine through the same sampler (g = 1, phi = 0, bars at set
    # stations): its residual is scored separately as nominal_residual_mae.
    base = _read_draws(
        x,
        t,
        np.ones((1, N_ELEMENTS)),
        np.zeros((1, N_ELEMENTS)),
        set_stations[None, :],
        x_read,
        kappa,
    )
    fs = np.max(np.abs(ideal_coefficients(x)))
    return 100.0 * (measured - base) / fs


def _read_draws(
    x: np.ndarray,
    t: CycleTable,
    g: np.ndarray,
    phi: np.ndarray,
    d: np.ndarray,
    x_read: np.ndarray,
    kappa: np.ndarray,
    shape: dict[str, tuple[CycleTable, np.ndarray]] | None = None,
) -> np.ndarray:
    """The shipped procedure on a batch of machines: pen readings from each
    channel's physical cycle at its drawn station ``d`` (draws x 20) -- the
    nominal cycle plus, per ``shape`` entry (a ``cycle_derivatives`` table and
    the draws x 20 deviations in that feature's unit), the table times the
    deviation --
    read at j_i theta_k + phi_i with gain g_i, off each draw's own mean line;
    then s = r0/(S + C2), the kappa correction and the read-vs-set vector with
    the operator's recorded ``x_read``/``kappa``. Returns O_k, shape (draws, K+1)."""
    alpha = HARMONICS[None, None, :] * THETA_K[None, :, None] + phi[:, None, :]
    # Station indices need no coefficient axis; all derivative tables use the
    # nominal grid, so the same brackets serve every perturbed waveform.
    brackets = t._sample_brackets(d[:, None, :], alpha)
    u = t._sample_with_brackets(brackets)  # draws,k,i
    mean = np.interp(d, t.stations, t.mean)
    for dt, v in (shape or {}).values():
        if dt.cycles.shape[1] != t.cycles.shape[1] or not np.array_equal(
            dt.stations, t.stations
        ):
            raise ValueError(
                "waveform derivatives must use the same station and angle grid"
            )
        u = u + v[:, None, :] * dt._sample_with_brackets(brackets)
        mean = mean + v * np.interp(d, dt.stations, dt.mean)
    r = np.einsum("di,dki->dk", g, u)
    zero = np.einsum("di,di->d", g, mean)
    readings = r - zero[:, None]
    s = readings[:, :1] / (np.sum(x_read) + np.sum(x_read * kappa))
    cos_2k = np.cos(2.0 * np.outer(THETA_K, HARMONICS))
    measured = readings / s - (cos_2k @ (x_read * kappa))[None, :]
    return measured - ideal_coefficients(x_read - x)[None, :]


def monte_carlo(
    budget: dict[str, Any], nom: Nominal, setups: dict[str, MagnifierSetup]
) -> dict[str, Any]:
    """Per-feature and combined coefficient-error statistics (% FS) with every
    critical feature drawn uniformly within its tolerance, per channel, on the
    budget's reference inputs through the calibrated readout, each input at the
    ordinate scale its ``MagnifierSetup`` fits to the pen."""
    mc = budget["monte_carlo"]
    rng = np.random.default_rng(int(mc["seed"]))
    draws = int(mc["draws"])
    if mc["distribution"] != "uniform":
        raise ValueError(
            f"unsupported Monte Carlo distribution: {mc['distribution']!r}"
        )
    feats = budget["critical_features"]
    sens = gain_sensitivities(nom)
    inputs = reference_inputs()
    names = list(budget["reference_inputs"])
    unknown = set(names) - set(inputs)
    if unknown:
        raise KeyError(
            f"reference_inputs not defined in error_budget.py: {sorted(unknown)}"
        )

    # `class: channel`: one part-deviation draw per machine shared across trials.
    # `class: stick`: likewise one draw per machine (its one measuring stick),
    # shared by every bar the stick sets (``draw_budget_feature``).
    # `class: setup`: re-drawn per trial (bars reset between trials) so pooled
    # worst coefficients see independent settings.
    for key, f in feats.items():
        if f["class"] not in ("channel", "stick", "setup"):
            raise ValueError(
                f"{key}: class must be channel, stick or setup, got {f['class']!r}"
            )

    axes = feature_axes(nom)

    def draw(key: str, f: dict[str, Any]) -> np.ndarray:
        return draw_budget_feature(rng, key, f["tolerance"], draws, axes)

    all_dev = {
        key: draw(key, f)
        if f["class"] != "setup"
        else {n: draw(key, f) for n in names}
        for key, f in feats.items()
    }

    def stats(dev: dict[str, Any]) -> dict[str, Any]:
        per_input = {}
        pooled = []
        for name in names:
            e = _channel_model(
                inputs[name],
                nom,
                {k: v[name] if isinstance(v, dict) else v for k, v in dev.items()},
                sens,
                setups[name].ordinate_scale,
            )
            per_input[name] = {
                "mae": float(np.mean(np.abs(e))),
                "rms": float(np.sqrt(np.mean(e * e))),
                "p99_max": float(np.percentile(np.max(np.abs(e), axis=1), 99)),
            }
            if name != "pair_1_20":
                pooled.append(e)
        e_all = np.concatenate(pooled, axis=1)
        return {
            "per_input": per_input,
            "mae": float(np.mean(np.abs(e_all))),
            "rms": float(np.sqrt(np.mean(e_all * e_all))),
            "p99_max": float(np.percentile(np.max(np.abs(e_all), axis=1), 99)),
        }

    per_feature = {key: stats({key: all_dev[key]}) for key in feats}
    # A linear allowable applies only to zero-centred deviations. A fixed
    # per-land phase residual survives even at zero clearance scatter; changing
    # the half-width alone cannot scale that effect proportionally.
    share = budget["allocation_share"]
    phases = phase_profiles()
    for key, s in per_feature.items():
        if key in phases and np.any(phases[key][1]):
            s["allowable_tolerance"] = None
            continue
        pair = s["per_input"]["pair_1_20"]["p99_max"]
        factor = min(share["mae_fs_pct"] / s["mae"], share["pair_p99_pct"] / pair)
        s["allowable_tolerance"] = feats[key]["tolerance"] * factor
    combined = stats(all_dev)
    return {"per_feature": per_feature, "combined": combined}


# --------------------------------------------------------------------------
# Closed-form terms that are not part tolerances
# --------------------------------------------------------------------------


def _minimum_pose_wire_estimate(nom: Nominal) -> dict[str, float]:
    """Offline diagnostic of wire 1's straight rest run at the conservative
    component minimum (``wire_rest_run`` at ``lever_r_min``) versus the wheel's
    pen-side faces. Companion to the native SolidWorks minimum-pose clearance
    and full-stroke articulation gate in ``verify:kinematics`` (#748)."""
    hook, end = wire_rest_run(nom, nom.lever_r_min)
    gaps = sh_vn_music_wire_lever_geom.run_gaps(hook, end)
    cx, cy = sh_vn_music_wire_lever_geom.WHEEL_X, mg_wheel_bar_geom.WHEEL_BAR_Y
    ts = np.linspace(0.0, 1.0, 2001)
    pts = hook[None, :] + ts[:, None] * (end - hook)[None, :]
    radial = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy)
    return {
        "hook_x_mm": float(hook[0]),
        "wire_length_mm": float(math.dist(hook, end)),
        "wire_arm_mm": wire_moment_arm(nom, nom.lever_r_min),
        "min_radial_to_wheel_axis_mm": float(np.min(radial)),
        "rim_outer_radius_mm": _mg_wheel_rim_geometry.RIM_OUTER_DIA / 2.0,
        # surface gaps to the pen-side faces the run passes (+ = clear)
        "rim_face_gap_mm": gaps["rim"],
        "spoke_face_gap_mm": gaps["spokes"],
        "boss_face_gap_mm": gaps["boss"],
        "drum_back_lane_gap_mm": gaps["drum_back"],
        "drum_front_lane_gap_mm": gaps["drum_front"],
        "note": "offline straight-run companion diagnostic; native clearance and full-stroke articulation are gated by verify:kinematics (min-pose:mg-magnifier:*)",
    }


def closed_form_terms(
    nom: Nominal, budget: dict[str, Any], setups: dict[str, MagnifierSetup]
) -> dict[str, Any]:
    """Error terms that are procedure or design-adjustment items, not part
    tolerances: knife hysteresis, strap lost motion, ordinate readout, timebase.
    Each is evaluated at the ``reserved`` assumptions of error_budget.yaml as a
    ``pct_fs`` (% of the greatest term, each reference input fitted to the pen
    by its ``MagnifierSetup``) so ``budget_closes`` can bound it."""
    res = budget["reserved"]
    u_fs = (
        linear_gain(nom) * nom.d_max
    )  # hook displacement of one channel at full station

    # Mean-line zero removes stationary spring torque, but knife rolling
    # resistance still depends on bank load. Evaluate every station vector with
    # the CAD counter-spring solver (reference vectors at trial ordinate scale;
    # configured CAD vector full-length regardless of active_count).
    inputs = reference_inputs()
    scored = list(budget["reference_inputs"])
    broad = [n for n in scored if n != "pair_1_20"]
    case_stations = {
        "configured_cad": np.asarray(_config.amplitudes(), dtype=float),
        **{
            name: setups[name].ordinate_scale * inputs[name] * nom.d_max
            for name in scored
        },
    }
    if any(stations.size != N_ELEMENTS for stations in case_stations.values()):
        raise ValueError("every spring-bank load case must contain all 20 channels")
    balances = {
        name: spring_mount_geom.solve_bank_balance(
            stations,
            channel_rate_n_per_mm=nom.spring_rate,
            channel_initial_tension_n=nom.spring_initial_tension,
            counter_rate_n_per_mm=nom.counter_rate,
            counter_initial_tension_n=nom.counter_initial_tension,
        )
        for name, stations in case_stations.items()
    }

    def balance_case(name: str) -> dict[str, Any]:
        balance = balances[name]
        pose = balance.counter_pose
        return {
            "kind": "configured CAD" if name == "configured_cad" else "scored reference",
            "stations_mm": list(balance.stations_mm),
            "channel_force_sum_N": balance.channel_force_sum_n,
            "channel_vertical_load_N": balance.channel_vertical_force_n,
            "channel_moment_N_mm": balance.channel_moment_n_mm,
            "counter_catalog_force_range_N": [
                balance.counter_minimum_force_n,
                balance.counter_maximum_force_n,
            ],
            "counter_catalog_moment_range_N_mm": [
                balance.counter_minimum_moment_n_mm,
                balance.counter_maximum_moment_n_mm,
            ],
            "static_balance": balance.static_balance,
            "counter_setting_inside_length_mm": (
                pose.length_mm if pose is not None else None
            ),
            "counter_force_N": balance.counter_force_n,
            "counter_moment_arm_mm": (
                -pose.moment_arm_mm if pose is not None else None
            ),
            "counter_vertical_load_N": balance.counter_vertical_force_n,
            "knife_vertical_load_N": balance.knife_vertical_load_n,
            "conservative_knife_load_N": balance.conservative_knife_load_n,
        }

    load_cases = {name: balance_case(name) for name in case_stations}
    worst_required_case = max(
        balances, key=lambda name: balances[name].channel_moment_n_mm
    )
    worst_required = balances[worst_required_case]
    feasible_knife_cases = [
        name
        for name, balance in balances.items()
        if balance.conservative_knife_load_n is not None
    ]
    worst_knife_case = (
        max(
            feasible_knife_cases,
            key=lambda name: balances[name].conservative_knife_load_n,
        )
        if feasible_knife_cases
        else None
    )
    worst_vertical_case = (
        max(
            feasible_knife_cases,
            key=lambda name: balances[name].knife_vertical_load_n,
        )
        if feasible_knife_cases
        else None
    )
    f_r = float(res["knife"]["rolling_resistance_mm"])
    # This transfer denominator remains the neutral-pose small-signal response.
    # It converts a case-specific stationary knife load into a stall displacement;
    # it is not a claim that the denominator is station-exact.
    channel_response = spring_force_model.channel_response(
        nom.sum_hole_x, nom.spring_rate, nom.spring_initial_tension
    )
    stall_one_per_input = {
        name: (
            100.0
            * balances[name].conservative_knife_load_n
            * f_r
            / (channel_response.lift_torque_n * u_fs)
            if balances[name].conservative_knife_load_n is not None
            else math.inf
        )
        for name in scored
    }
    # The stall is a fixed displacement.  In a trial's ordinate units it pays
    # 1/ordinate_scale, and scoring against the ideal greatest term pays
    # 1/sum(x).  Only the numerator's knife load varies by stationary case.
    knife_per_input = {
        name: stall_one_per_input[name]
        / (setups[name].ordinate_scale * float(np.sum(inputs[name])))
        for name in scored
    }
    worst_broad = max(broad, key=lambda name: knife_per_input[name])
    knife = {
        "load_cases": load_cases,
        "static_balance": all(balance.static_balance for balance in balances.values()),
        "unbalanced_cases": [
            name for name, balance in balances.items() if not balance.static_balance
        ],
        "worst_required_counter_case": worst_required_case,
        "worst_required_channel_moment_N_mm": worst_required.channel_moment_n_mm,
        "worst_required_counter_setting_inside_length_mm": (
            worst_required.counter_pose.length_mm
            if worst_required.counter_pose is not None
            else None
        ),
        "worst_required_counter_force_N": worst_required.counter_force_n,
        "maximum_conservative_knife_load_case": worst_knife_case,
        "maximum_conservative_knife_load_N": (
            balances[worst_knife_case].conservative_knife_load_n
            if worst_knife_case is not None
            else None
        ),
        "maximum_vertical_knife_load_case": worst_vertical_case,
        "maximum_vertical_knife_load_N": (
            balances[worst_vertical_case].knife_vertical_load_n
            if worst_vertical_case is not None
            else None
        ),
        "assumed_rolling_resistance_mm": f_r,
        "neutral_small_signal_lift_torque_N": channel_response.lift_torque_n,
        "neutral_small_signal_hook_displacement_mm": u_fs,
        "stall_pct_of_one_channel_fs_per_input": stall_one_per_input,
        "pct_fs_per_input": knife_per_input,
        "worst_broad_input": worst_broad,
        "pct_fs": knife_per_input[worst_broad],
        "note": "all 20 configured CAD stations and every scaled scored reference are statically balanced with catalog force and pose-dependent physical moment arms; knife stall uses each case's conservative sum of spring-force magnitudes (reported beside the smaller resolved vertical load) over the explicitly neutral small-signal transfer; rest/preload only -- no gravity, writing friction, dynamics, or full-crank sweep; match the channel set, zero by sliding the gooseneck, and verify measured force curves",
    }
    # Lost motion on load reversal: the strap's diametral clearance shifts the
    # rod by c when the ordinate changes sign (DC for a fixed-sign station).
    # Booked at the most the printed bands allow (MHA-CH-03 bore 1.213
    # +.005/0 on the MHA-DT-12 cam 1.205 0/-.002: .015), not the nominals'
    # .008.
    strap_c = ch_connecting_rod_spec.STRAP_DIAMETRAL_CLEARANCE[1]
    lost_motion = {
        "strap_clearance_mm": strap_c,
        "dc_step_pct_of_channel_amplitude": 100.0 * strap_c / nom.ecc,
        "note": "constant within a run (mean-line zero removes it) as long as a station keeps its sign",
    }
    # Ordinate readout: normalising by k=0 (s = r_0 / (S + C_2), r_0 =
    # stroke_fill * pen_half) gives each coefficient k two independent uniform
    # +/-delta reading errors: its own and the normaliser's scaled by a_k = r_k/r_0.
    # Scored as MAE E|delta_k - a_k delta_0| = delta * (1/2 + a_k^2/6) averaged
    # over k (k=0 error is 0), with worst single-coefficient bound delta*(1+|a_k|);
    # the pair gate draws every source jointly (`pair_joint_worst`).
    reading = float(res["readout"]["reading_uncertainty_mm"])
    trial = NominalTrial(nom)
    share = {}
    scale = {}
    for n in scored:
        x = inputs[n]
        f = setups[n].ordinate_scale
        stations = f * x * nom.d_max
        x_read_n = trial.x_read(stations) / f
        s_plus_c2 = float(np.sum(x_read_n) + np.sum(x_read_n * trial.kappa(stations)))
        zero = float(np.mean(trial.trace(stations, PERIOD)))
        raw = trial.trace(stations, THETA_K) - zero
        share[n] = raw / raw[0]
        scale[n] = (
            100.0
            * reading
            / (setups[n].stroke_fill * nom.pen_half)
            * s_plus_c2
            / float(np.sum(x))
        )
    mae_factor = {}
    for n in scored:
        f = 0.5 + share[n] ** 2 / 6.0
        f[0] = 0.0  # k=0 is normalised by itself
        mae_factor[n] = float(np.mean(f))
    mae = {n: scale[n] * mae_factor[n] for n in scored}
    worst_bound = {
        n: scale[n] * float(np.max(1.0 + np.abs(share[n][1:]))) for n in scored
    }
    readout = {
        "pen_half_stroke_mm": nom.pen_half,
        "assumed_reading_uncertainty_mm": reading,
        "ordinate_pct_fs_per_0p1mm_reading": 100.0 * 0.1 / nom.pen_half,
        "one_reading_pct_fs_per_input": scale,
        "normaliser_share_max_abs": {
            n: float(np.max(np.abs(share[n][1:]))) for n in scored
        },
        "normaliser_share_per_input": {n: share[n].tolist() for n in scored},
        "pct_fs_per_input": mae,
        "pct_fs_worst_coefficient_abs_bound": worst_bound,
        "pct_fs": max(mae[n] for n in broad),
        "note": "MAE over k of |own read - a_k * k=0 read|, uniform +/-reading each, a_k the physical r_k/r_0, one reading = reading/(fill x pen_half) x (S + C_2)/sum x; worst-coefficient ABSOLUTE bound reported, not gated -- the pair gate draws the sources jointly",
    }
    # Timebase: reading at theta_k + delta with crank-arm stop error +/-index_deg
    # (uniform; CRANK_TURNS_PER_PERIOD turns per fundamental period). Integrated
    # over delta on the physical trace (NominalTrial.readout) by 8-point
    # Gauss-Legendre quadrature (RMS % FS, worst input), alongside the ideal
    # slope -sum i x_i sin(i theta_k) and platen-abscissa reading alternative.
    index_deg = float(res["timebase"]["crank_index_deg"])
    rad_per_crank_turn = 2.0 * math.pi / CRANK_TURNS_PER_PERIOD
    rad_per_0p1mm = (
        0.1 / paper_drive_geom.NET_RACK_TRAVEL_PER_CRANK_REV * rad_per_crank_turn
    )
    rad_index = index_deg / 360.0 * rad_per_crank_turn
    nodes, weights = np.polynomial.legendre.leggauss(8)
    slope = {}
    physical = {}
    per_k = {}
    for name, x in inputs.items():
        fs = np.max(np.abs(ideal_coefficients(x)))
        s = -np.sin(np.outer(THETA_K, HARMONICS)) @ (x * HARMONICS)
        slope[name] = float(np.sqrt(np.mean(s * s)) / fs * 100.0)
        f = setups[name].ordinate_scale
        on_index = trial.readout(x, scale=f)
        sq = 0.0
        for node, w in zip(nodes, weights):
            off = trial.readout(x, theta_error=float(node) * rad_index, scale=f)
            sq += float(w) / 2.0 * float(np.mean((off - on_index) ** 2))
        physical[name] = 100.0 * math.sqrt(sq) / fs
        # per-coefficient slope at the index (central difference over a
        # thousandth of the band): how far a jointly-drawn index error moves
        # each coefficient, % FS per rad
        h = rad_index * 1e-3
        per_k[name] = (
            100.0
            / fs
            * (
                trial.readout(x, theta_error=h, scale=f)
                - trial.readout(x, theta_error=-h, scale=f)
            )
            / (2.0 * h)
        ).tolist()
    worst = max(scored, key=lambda n: physical[n])
    timebase = {
        "pct_fs_per_rad_rms_ideal_vector": slope,
        "pct_fs_physical_per_input": physical,
        "pct_fs_per_rad_physical_per_input": per_k,
        "crank_index_rad": rad_index,
        "platen_feed_mm_per_crank_turn": paper_drive_geom.NET_RACK_TRAVEL_PER_CRANK_REV,
        "pct_fs_worst_per_0p1mm_abscissa": slope[worst] * rad_per_0p1mm,
        "pct_fs_worst_per_0p1mm_abscissa_coarse_gears": slope[worst]
        * rad_per_0p1mm
        / paper_drive_geom.COARSE_FEED_RATIO,
        "assumed_crank_index_deg": index_deg,
        "worst_input": worst,
        "pct_fs_ideal_vector": slope[worst] * rad_index / math.sqrt(3.0),
        "pct_fs": physical[worst],
        "note": "RMS over k and a uniform +/-index band of the physical trace read off-index through the procedure, worst broad input; ideal-vector slope reported for comparison",
    }
    # Conservative component operating capacity: summed full-scale bars whose
    # k=0 peak fills half-stroke at min magnification (larger inputs scale down).
    # Gain uses wire moment arm, not clamp station radius; no credit for nominal
    # or fit-up travel. Both minimum and built poses are CAD-gated (#748).
    gain_min = pen_gain(nom, nom.lever_r_min)
    magnifier = {
        "lever_radius_min_mm": nom.lever_r_min,
        "lever_radius_built_mm": nom.lever_r_built,
        "lever_radius_max_mm": nom.lever_r_max,
        "hook_offset_x_mm": nom.hook_offset_x,
        "wire_arm_min_mm": wire_moment_arm(nom, nom.lever_r_min),
        "wire_arm_built_mm": wire_moment_arm(nom, nom.lever_r_built),
        "wire_arm_max_mm": wire_moment_arm(nom, nom.lever_r_max),
        "wheel_ratio": nom.wheel_ratio,
        "pen_mm_per_full_scale_bar_at_min": gain_min * abs(trial.f_full),
        "pen_mm_per_full_scale_bar_at_built": pen_gain(nom, nom.lever_r_built)
        * abs(trial.f_full),
        "ordinate_capacity_full_scale_bars": nom.pen_half
        / (gain_min * abs(trial.f_full)),
        "station_sum_capacity_mm": nom.pen_half
        / (gain_min * abs(trial.f_full))
        * nom.d_max,
        "per_input": {n: asdict(setups[n]) for n in scored},
        # Both lever_r_min (verify:kinematics min-pose:mg-magnifier:*) and
        # lever_r_built (build_mg_magnifier_assembly + chain:mg-magnifier:*)
        # are natively CAD-gated; any input outside [lever_r_min, lever_r_built]
        # is ungated and fails budget_closes.
        "inputs_at_ungated_pose": [
            n
            for n in scored
            if setups[n].lever_r < nom.lever_r_min - 1e-9
            or setups[n].lever_r > nom.lever_r_built + 1e-9
        ],
        "minimum_pose_cad_gated": True,  # verify:kinematics gates r_min over full +-stroke (#748)
        "minimum_pose_wire_estimate": _minimum_pose_wire_estimate(nom),
        "note": "capacity = full-scale bars whose k=0 peak fills the half-stroke at the conservative component operating minimum (operating_clamp_radius_band); nominal model travel and extra as-made fit-up travel receive no capacity credit; lever radii are clamp/bottom-rod-axis stations, gain runs on the wire moment arm (hook_offset_x, wire lean); minimum station is natively CAD-gated in verify:kinematics (min-pose:mg-magnifier:*, interference + bidirectional full stroke) alongside static rest clearance (verify:soundness) and the 0..1 deg live-chain sweep (chain:mg-magnifier:*) at the built station (#748)",
    }
    return {
        "knife": knife,
        "lost_motion": lost_motion,
        "readout": readout,
        "timebase": timebase,
        "mg-magnifier": magnifier,
    }


def pair_joint_worst(
    budget: dict[str, Any],
    nom: Nominal,
    setups: dict[str, MagnifierSetup],
    cf: dict[str, Any],
    pair: str = "pair_1_20",
) -> dict[str, Any]:
    """The sparse pair's worst-coefficient distribution with every error source
    drawn JOINTLY -- part scatter, the two readings each coefficient is built
    from, the knife's stall at each reading, and the crank-index error -- on
    top of the CAD machine's (deterministic, signed) residual.

    Combining per-source maxima instead (the RSS of each term's own worst
    coefficient) is not a percentile of anything: the reading term's RSS of
    two half-widths is neither a bound nor a quantile, and the sources' maxima
    fall at DIFFERENT k, so their RSS double-counts. It is reported beside
    this as the conservative envelope.

    GATED STATISTIC: the EXPECTED worst coefficient (mean over machines of
    max_k), because the benchmark it is compared with -- the largest single
    difference in Michelson's 1898 table -- is ONE machine's worst
    coefficient, not a high quantile of an ensemble. The quantiles and the
    fraction of machines whose worst coefficient would exceed the benchmark
    are reported, never hidden: a high quantile compared against an observed
    max is a category error in the strict direction, and an earlier version of
    this gate passed only because the reading term feeding it was understated
    (codex #742 round 30).

    Reading and stall errors ride the procedure's normalisation: coefficient k
    carries its own read and the k=0 read scaled by a_k = r_k/r_0
    (``normaliser_share_per_input``), so k=0 -- normalised by itself -- is
    error-free in both. The index error moves each coefficient by the physical
    per-k slope at the index (``pct_fs_per_rad_physical_per_input``)."""
    mc = budget["monte_carlo"]
    draws = int(mc["draws"])
    rng = np.random.default_rng(int(mc["seed"]) + 1)
    feats = budget["critical_features"]
    axes = feature_axes(nom)
    x = reference_inputs()[pair]
    scale = setups[pair].ordinate_scale
    dev = {}
    for key, f in feats.items():
        dev[key] = draw_budget_feature(rng, key, f["tolerance"], draws, axes)
    scatter = _channel_model(
        x,
        nom,
        dev,
        gain_sensitivities(nom),
        scale,
    )
    residual = coefficient_errors_pct(
        NominalTrial(nom).readout(
            x, correct_second_harmonic=True, calibrated_stick=True
        ),
        x,
    )
    a = np.asarray(cf["readout"]["normaliser_share_per_input"][pair])

    def normalised(half_width: float) -> np.ndarray:
        # one independent read per coefficient (k = 0..20), the k=0 read
        # shared as the normaliser
        u = rng.uniform(-1.0, 1.0, size=(draws, a.size))
        return half_width * (u - a[None, :] * u[:, :1])

    reading = normalised(cf["readout"]["one_reading_pct_fs_per_input"][pair])
    stall = normalised(cf["knife"]["pct_fs_per_input"][pair])
    index = (
        rng.uniform(
            -cf["timebase"]["crank_index_rad"],
            cf["timebase"]["crank_index_rad"],
            size=(draws, 1),
        )
        * np.asarray(cf["timebase"]["pct_fs_per_rad_physical_per_input"][pair])[None, :]
    )
    parts = {
        "scatter": scatter,
        "reading": reading,
        "stall": stall,
        "index": index,
    }
    total = residual[None, :] + sum(parts.values())

    worst = np.max(np.abs(total), axis=1)
    benchmark_max = float(budget["benchmark"]["max_fs_pct"])
    return {
        "expected_worst_coefficient": float(np.mean(worst)),
        "quantiles": {
            f"p{q}": float(np.percentile(worst, q)) for q in (50, 90, 95, 99)
        },
        "expected_worst_per_source": {
            k: float(np.mean(np.max(np.abs(v), axis=1))) for k, v in parts.items()
        },
        "p99_per_source": {
            k: float(np.percentile(np.max(np.abs(v), axis=1), 99))
            for k, v in parts.items()
        },
        "mae": float(np.mean(np.abs(total))),
        "fraction_over_benchmark_max": float(np.mean(worst > benchmark_max)),
        "benchmark_max_fs_pct": benchmark_max,
        "nominal_residual_max": float(np.max(np.abs(residual))),
        "draws": draws,
        "note": "part scatter, both reads, the stall at each read and the crank index drawn jointly on the CAD machine's residual; gated on the EXPECTED max over k (the benchmark is one machine's worst coefficient), quantiles reported",
    }


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def build_report(budget: dict[str, Any] | None = None) -> dict[str, Any]:
    """Every layer of the budget as one JSON-able dict (what the CLI prints and
    test_error_budget.py asserts on)."""
    budget = load_budget() if budget is None else budget
    fixture_deg = float(
        budget["reserved"]["nominal_residual_mae"]["fixture_common_cam_phase_deg"]
    )
    nom = nominal()
    d0 = null_station(nom)
    stations = [nom.d_max, nom.d_max / 2, nom.d_max / 4, 10.0]  # lifting side only
    trial = NominalTrial(nom)
    setups = {
        name: trial.magnifier_setup(reference_inputs()[name])
        for name in budget["reference_inputs"]
    }
    from mg_magnifying_bracket_arm_check import material_demand_report

    r = {
        "nominal": nom.__dict__,
        "mg_bracket_material_demand": material_demand_report(),
        "linear_gain_mm_per_mm": linear_gain(nom),
        "null_station_mm": d0,
        "harmonics": {f"{d:+.0f}": harmonic_content(d, nom, null=d0) for d in stations},
        "null_lift_ordinate": -d0 / nom.d_max,
        "station_setting_tolerance_mm": float(
            budget["critical_features"]["station_setting"]["tolerance"]
        ),
        "nominal_design_errors": {  # the correction cascade on the CAD machine
            "cam_home_deg": nom.cam_home_deg,
            "uncorrected": nominal_design_errors(nom),
            "null_lift_corrected": nominal_design_errors(
                nom, null_lift=-d0 / nom.d_max
            ),
            "null_lift_and_c2_corrected": nominal_design_errors(
                nom, null_lift=-d0 / nom.d_max, correct_second_harmonic=True
            ),
            "calibrated_stick_and_c2_corrected": nominal_design_errors(
                nom, correct_second_harmonic=True, calibrated_stick=True
            ),
        },
        # At crank home every cam lobe stands cam_home_deg off vertical
        # (CAM_HOME_PHASE_DEG is 0, #749). Any phase common to all 20 lobes
        # cannot be zeroed by crank index (channel i turns i* faster) or removed
        # by readout (sine-transform error h * sum x_i sin(i theta_k)).
        "cam_home_phase": {
            "deg": nom.cam_home_deg,
            # The cam turning fixture's phase common to all 20 lobes
            # (MHA-DT-12-TL-01, #2361): a common cam phase of that kind,
            # scored on top of the CAD's and accepted, not credited.
            "fixture_common_deg": fixture_deg,
            "residual_fixture_common": nominal_design_errors(
                replace(nom, cam_home_deg=nom.cam_home_deg + fixture_deg),
                correct_second_harmonic=True,
                calibrated_stick=True,
            ),
        },
        "gain_sensitivities": gain_sensitivities(nom),
        "finite_difference_check": finite_difference_check(nom),
        "station_hold": station_hold_friction(nom),
        "monte_carlo": monte_carlo(budget, nom, setups),
        "closed_form": (_cf := closed_form_terms(nom, budget, setups)),
        "pair_joint": pair_joint_worst(budget, nom, setups, _cf),
        "targets": budget["targets"],
        "benchmark": budget["benchmark"],
        "reserved_allowance": {
            k: float(v["allowance_pct"]) for k, v in budget["reserved"].items()
        },
    }
    r["closure"] = closure(r, budget)
    return r


def _print_report(r: dict[str, Any], budget: dict[str, Any]) -> None:
    """Human-readable rendering of ``build_report``."""
    p = print
    n = r["nominal"]
    p("# Coefficient-error budget (error_budget.py)")
    material = r["mg_bracket_material_demand"]
    p(
        f"MG bracket: {material['specified_material']}; calculated yield demand for factor three "
        f"{material['required_yield_for_factor_three_MPa']:.3f} MPa; "
        "UNVERIFIED yield and safety factor (no material strength data)."
    )
    p(
        f"nominal: ecc {n['ecc']:.3f}  rod {n['rod']:.2f}  pin ({n['pin_x']:.3f}, {n['pin_y']:.3f})  "
        f"bar-pin/hook {n['bar_pin_arm']:.1f}/{n['hook_arm']:.1f}  "
        f"spring {n['spring_rate']:.3f} N/mm  d_max {n['d_max']:.0f}"
    )
    p(
        f"linear gain: {r['linear_gain_mm_per_mm']:.5f} mm hook per mm station;  NULL station: {r['null_station_mm']:+.3f} mm"
        f" (unreachable) = a common lift of {r['null_lift_ordinate']:.4f} ordinate on every bar"
    )
    p("\n## 1. Nominal design (no tolerances) -- harmonic content of one channel")
    p(f"{'station':>8} {'gain/linear':>12} {'DC/c1':>8} {'c2/c1':>8} {'c3/c1':>8}")
    for d, h in r["harmonics"].items():
        p(
            f"{d:>8} {h['gain_vs_linear']:>12.4f} {h['dc'] / h['c1'] * 100:>+7.2f}% {h['c2'] / h['c1'] * 100:>7.3f}% {h['c3'] / h['c1'] * 100:>7.3f}%"
        )
    nde = r["nominal_design_errors"]
    p(
        "\ncoefficient error of the NOMINAL machine through the calibrated readout, % of greatest term"
        f" (cam home phase {nde['cam_home_deg']:g} deg):"
    )
    p(
        f"{'input':>16} {'uncorrected':>12} {'max':>6} {'+null lift':>11} {'max':>6} {'+c2':>8} {'max':>6} {'+cal stick':>11} {'max':>6}"
    )
    a, b, c3, c4 = (
        nde["uncorrected"],
        nde["null_lift_corrected"],
        nde["null_lift_and_c2_corrected"],
        nde["calibrated_stick_and_c2_corrected"],
    )
    for name in a:
        p(
            f"{name:>16} {a[name]['mae']:>12.3f} {a[name]['max']:>6.3f} {b[name]['mae']:>11.3f} {b[name]['max']:>6.3f} "
            f"{c3[name]['mae']:>8.3f} {c3[name]['max']:>6.3f} {c4[name]['mae']:>11.3f} {c4[name]['max']:>6.3f}"
        )
    p(
        "\n## 2. Gain sensitivities (% of channel gain per mm; spring: % per %)  [analytic | finite-difference]"
    )
    fd = r["finite_difference_check"]
    for key, s in r["gain_sensitivities"].items():
        chk = f"  | {fd[key][1]:+.3f}" if key in fd else ""
        p(f"  {key:<24} {s:+.3f}{chk}")
    p(
        "\n## 3. Monte Carlo -- error_budget.yaml tolerances, calibrated readout, % of greatest term"
    )
    feats = budget["critical_features"]
    share = budget["allocation_share"]
    p(
        f"{'feature':<24} {'+/- tol':>9} {'MAE':>7} {'RMS':>7} {'p99 max':>8} {'pair p99':>9} {'allowable':>10}"
        f"   (broad inputs pooled; allowable = alone at {share['mae_fs_pct']} MAE / {share['pair_p99_pct']} pair p99)"
    )
    mc = r["monte_carlo"]
    for key, s in mc["per_feature"].items():
        unit = feats[key].get("unit", "mm")
        allowable = s["allowable_tolerance"]
        allowable_text = f"{allowable:.3f}" if allowable is not None else "n/a"
        p(
            f"{key:<24} {feats[key]['tolerance']:>6.3f} {unit:<3}{s['mae']:>7.3f} {s['rms']:>7.3f} {s['p99_max']:>8.3f} "
            f"{s['per_input']['pair_1_20']['p99_max']:>9.3f} {allowable_text:>10}"
        )
    c = mc["combined"]
    p(
        f"{'ALL COMBINED':<24} {'':>9} {c['mae']:>7.3f} {c['rms']:>7.3f} {c['p99_max']:>8.3f}"
    )
    p("per input (combined):")
    for name, s in c["per_input"].items():
        p(
            f"  {name:<16} MAE {s['mae']:.3f}  RMS {s['rms']:.3f}  p99 max {s['p99_max']:.3f}"
        )
    t = r["targets"]
    p(
        f"targets: scatter MAE <= {t['scatter_mae_fs_pct']}  p99 max <= {t['scatter_p99_max_fs_pct']}  "
        f"pair expected worst <= {t['pair_consistency_max_fs_pct']}   (benchmark MAE {r['benchmark']['mae_fs_pct']}, max {r['benchmark']['max_fs_pct']})"
    )
    hold = r["station_hold"]
    p(
        f"\nstation hold (#2434 F13): the bar's foot needs friction {hold['coefficient']:.3f} "
        f"(station {hold['station_mm']:.0f} mm, rocker {hold['rocker_deg']:+.2f} deg, a slip carries it "
        f"{'outward' if hold['slips_outward'] else 'inward'}) against oiled steel's static "
        f"{hold['static_friction']:.2f}"
    )
    p("\n## 4. Terms that are not part tolerances")
    p(json.dumps(r["closed_form"], indent=2))
    p("\n## 5. Closure -- every term against the benchmark MAE")
    for k, v in r["closure"].items():
        if k == "pair_terms":
            continue
        p(f"  {k:<28} {v:.3f}")
    pt = r["closure"]["pair_terms"]
    pj = r["pair_joint"]
    p(
        f"  pair_1_20 worst coefficient (joint draw, {pj['draws']} machines): "
        f"expected {pj['expected_worst_coefficient']:.3f} vs "
        f"{t['pair_consistency_max_fs_pct']}"
        f"  [p50 {pj['quantiles']['p50']:.3f} p90 {pj['quantiles']['p90']:.3f} "
        f"p99 {pj['quantiles']['p99']:.3f}; "
        f"{100.0 * pj['fraction_over_benchmark_max']:.1f} % of machines over "
        f"{pj['benchmark_max_fs_pct']}]"
    )
    p(
        "    expected max per source: "
        + ", ".join(f"{k} {v:.3f}" for k, v in pj["expected_worst_per_source"].items())
        + f"; residual max {pt['nominal_residual_max']:.3f}"
    )
    p(
        f"    conservative envelope (RSS of each source's own worst) "
        f"{pt['envelope_rss_of_worst']:.3f}"
    )


def closure(r: dict[str, Any], budget: dict[str, Any]) -> dict[str, Any]:
    """Every reserved term (% FS) beside the scatter, and their total: the
    corrected nominal residual is systematic and adds; scatter, readout,
    timebase and knife are independent and combine root-sum-square."""
    cf = r["closed_form"]
    # the residual that survives every shipped correction, on the CAD machine
    nde = r["nominal_design_errors"]["calibrated_stick_and_c2_corrected"]
    home = r["cam_home_phase"]
    broad = [n for n in budget["reference_inputs"] if n != "pair_1_20"]
    terms = {
        "nominal_residual_mae": max(nde[n]["mae"] for n in broad),
        "nominal_residual_mae_fixture_common": max(
            home["residual_fixture_common"][n]["mae"] for n in broad
        ),
        "scatter_mae": r["monte_carlo"]["combined"]["mae"],
        "readout": cf["readout"]["pct_fs"],
        "timebase": cf["timebase"]["pct_fs"],
        "knife": cf["knife"]["pct_fs"],
    }
    rss = math.sqrt(
        sum(terms[k] ** 2 for k in ("scatter_mae", "readout", "timebase", "knife"))
    )
    terms["total_mae"] = terms["nominal_residual_mae"] + rss
    # Sparse two-channel trial is gated on its worst coefficient (benchmark 2%
    # max difference), combining scatter p99 and reserved terms evaluated on the
    # pair (residual max adds, rest RSS) so knife stall is not masked by scatter.
    pair = "pair_1_20"
    pair_terms = {
        "nominal_residual_max": nde[pair]["max"],
        "scatter_p99": r["monte_carlo"]["combined"]["per_input"][pair]["p99_max"],
        "readout_worst_coefficient": cf["readout"][
            "pct_fs_worst_coefficient_abs_bound"
        ][pair],
        "timebase": cf["timebase"]["pct_fs_physical_per_input"][pair],
        "knife": cf["knife"]["pct_fs_per_input"][pair],
    }
    pair_rss = math.sqrt(
        sum(
            pair_terms[k] ** 2
            for k in ("scatter_p99", "readout_worst_coefficient", "timebase", "knife")
        )
    )
    # The GATED number is the joint draw (every source together, p99 of the
    # worst coefficient); the RSS of each source's own worst coefficient is
    # reported beside it as the conservative envelope; it double-counts,
    # because the sources peak at different k, and the reading term's own
    # envelope is an absolute bound.
    pair_terms["envelope_rss_of_worst"] = pair_terms["nominal_residual_max"] + pair_rss
    pair_terms["expected_worst_per_source"] = r["pair_joint"][
        "expected_worst_per_source"
    ]
    pair_terms["quantiles"] = r["pair_joint"]["quantiles"]
    pair_terms["fraction_over_benchmark_max"] = r["pair_joint"][
        "fraction_over_benchmark_max"
    ]
    terms["pair_worst"] = r["pair_joint"]["expected_worst_coefficient"]
    terms["pair_terms"] = pair_terms
    return terms


def budget_closes(r: dict[str, Any]) -> list[str]:
    """Which limits the report violates (empty = budget closes): the Monte
    Carlo scatter targets, each reserved term's allowance, and the total
    against the benchmark MAE."""
    t, c = r["targets"], r["monte_carlo"]["combined"]
    bad = []
    if c["mae"] > t["scatter_mae_fs_pct"]:
        bad.append(f"scatter MAE {c['mae']:.3f} > {t['scatter_mae_fs_pct']}")
    if c["p99_max"] > t["scatter_p99_max_fs_pct"]:
        bad.append(
            f"scatter p99 max {c['p99_max']:.3f} > {t['scatter_p99_max_fs_pct']}"
        )
    cl, allow = r["closure"], r["reserved_allowance"]
    if cl["pair_worst"] > t["pair_consistency_max_fs_pct"]:
        pt = cl["pair_terms"]
        bad.append(
            f"pair expected worst coefficient {cl['pair_worst']:.3f} > "
            f"{t['pair_consistency_max_fs_pct']} (joint draw; per-source "
            + ", ".join(
                f"{k} {v:.3f}" for k, v in pt["expected_worst_per_source"].items()
            )
            + f"; residual max {pt['nominal_residual_max']:.3f}; "
            f"p99 {pt['quantiles']['p99']:.3f}; conservative envelope "
            f"{pt['envelope_rss_of_worst']:.3f})"
        )
    for k in ("nominal_residual_mae", "readout", "timebase", "knife"):
        if cl[k] > allow[k]:
            bad.append(f"{k} {cl[k]:.3f} > allowance {allow[k]}")
    knife = r["closed_form"]["knife"]
    for name in knife["unbalanced_cases"]:
        case = knife["load_cases"][name]
        lo, hi = case["counter_catalog_moment_range_N_mm"]
        bad.append(
            f"counter spring cannot balance {case['kind']} case {name}: "
            f"channel moment {case['channel_moment_N_mm']:.2f} N mm is outside "
            f"catalog counter moment {lo:.2f}..{hi:.2f} N mm; "
            "no catalog-valid counter setting"
        )
    mag = r["closed_form"]["mg-magnifier"]
    if not mag["minimum_pose_cad_gated"]:
        bad.append(
            "magnifier minimum pose is not CAD-gated; verify:kinematics must gate "
            f"the {mag['lever_radius_min_mm']:.3f} mm operating minimum"
        )
    elif mag["inputs_at_ungated_pose"]:
        bad.append(
            "magnifier input outside the CAD-gated operating band "
            f"[{mag['lever_radius_min_mm']:.3f}, {mag['lever_radius_built_mm']:.1f}] mm: "
            + ", ".join(
                f"{n} (clamp {mag['per_input'][n]['lever_r']:.2f} mm from the knife)"
                for n in mag["inputs_at_ungated_pose"]
            )
        )
    hold = r["station_hold"]
    if hold["coefficient"] >= hold["static_friction"]:
        bad.append(
            f"an amplitude bar's foot needs friction {hold['coefficient']:.3f} to hold "
            f"station {hold['station_mm']:.0f} mm, at or over oiled steel's static "
            f"{hold['static_friction']:.2f}: it walks along its rocker every turn"
        )
    if cl["total_mae"] > r["benchmark"]["mae_fs_pct"]:
        bad.append(
            f"total MAE {cl['total_mae']:.3f} > benchmark {r['benchmark']['mae_fs_pct']}"
        )
    return bad


STICK_DIVISION_MM = ms_stick_geom.DIVISION_SPACING  # the engraved scale


def calibration_table(
    nom: Nominal, step_mm: float = 4.0
) -> list[tuple[float, float, float]]:
    """(station mm, read ordinate, kappa) per station from the pivot zero to
    full scale: the ordinate -> stick-reading lookup and the second-harmonic
    table the operator uses. The stick is engraved linear
    (``STICK_DIVISION_MM`` per numbered division) but its zero is not at the
    pivot (``ms_stick_registration``); the table converts. ``read
    ordinate`` is the channel's fundamental as a fraction of a full-scale bar's
    (signed -- the machine-hand drive reads a +X bar negative, which the
    operator absorbs as a sign convention); ``kappa`` is c2/c1."""
    grid = np.arange(1440) * 2.0 * math.pi / 1440
    rows = []
    f_full = None
    stations = np.arange(0.0, nom.d_max + 1e-9, step_mm)
    if not math.isclose(stations[-1], nom.d_max):
        stations = np.append(stations, nom.d_max)  # the travel stop, always a row
    cycles = {float(d): hook_displacement(grid, float(d), nom) for d in stations}
    f_full = 2.0 * float(np.mean(cycles[nom.d_max] * np.cos(grid)))
    for d in stations:
        u = cycles[float(d)]
        c1 = 2.0 * float(np.mean(u * np.cos(grid)))
        c2 = 2.0 * float(np.mean(u * np.cos(2.0 * grid)))
        rows.append((float(d), c1 / f_full, c2 / c1))
    return rows


def readout_procedure(r: dict[str, Any]) -> str:
    """The operating/readout procedure the budget's residual assumes, as a
    self-contained Markdown document for the release bundle -- generated from
    the report's own numbers AND its own machine (``r["nominal"]``, the CAD
    one) so neither can drift from what check:budget proved."""
    nom = Nominal(**r["nominal"])
    cf = r["closed_form"]
    mag = cf["mg-magnifier"]
    # Human settings must never round the computed capacity upward. Keep the
    # report's exact capacity for the model; solve procedure examples against
    # the displayed, rounded-down limit.
    capacity_limit = math.floor(mag["ordinate_capacity_full_scale_bars"] * 100.0) / 100.0
    rows = calibration_table(nom)
    lift = r["null_lift_ordinate"]
    trial = NominalTrial(nom)
    ones = np.ones(N_ELEMENTS)
    scale_all = trial.ordinate_scale_for(ones, capacity_limit)
    naive_all = capacity_limit / trial.peak_bars(
        ones * nom.d_max
    )
    p_all = (
        trial.peak_bars(ones * nom.d_max),
        trial.peak_bars(naive_all * ones * nom.d_max),
    )
    p_min_full = (
        cf["readout"]["pen_half_stroke_mm"] / mag["pen_mm_per_full_scale_bar_at_built"]
    )  # the smallest peak the as-built cap can still bring to full stroke
    # The clamp-station table: the pen travel per bar follows the wire moment
    # arm, not the clamp's distance from the knife, so the operator reads the
    # station off this table instead of scaling the minimum radius by P.
    arm_min = wire_moment_arm(nom, nom.lever_r_min)
    stations = sorted(
        {nom.lever_r_min, nom.lever_r_built}
        | set(
            float(s)
            for s in np.arange(
                math.ceil(nom.lever_r_min / 10.0) * 10.0,
                nom.lever_r_built,
                10.0,
            )
        )
    )
    clamp_table = "\n".join(
        f"| {s:7.3f} | {wire_moment_arm(nom, s):6.1f} | "
        f"{mag['pen_mm_per_full_scale_bar_at_min'] * wire_moment_arm(nom, s) / arm_min:5.2f} | "
        f"{math.floor(mag['ordinate_capacity_full_scale_bars'] * arm_min / wire_moment_arm(nom, s) * 100.0) / 100.0:5.2f} |"
        for s in stations
    )
    scale_table = "\n".join(
        f"| {f:.3f} | {f * nom.d_max:6.2f} | {trial.peak_bars(f * ones * nom.d_max):6.2f} |"
        for f in sorted(
            {1.0, 0.75, 0.5, 0.4, 0.3, 0.25, scale_all, 0.2, 0.1, 0.0}, reverse=True
        )
    )
    tol = r["station_setting_tolerance_mm"]
    hold = r["station_hold"]
    # The stop reading that sets each station, Michelson's way with the stick
    # as drawn (#2434, delegated ruling 2026-11-17, no precedent, option 2,
    # owner review on #2144): it carries the 0 tick's offset from the pivot.
    table = "\n".join(
        f"| {d:6.1f} | {registration.stick_reading(d):6.3f} | {x:+.4f} | {k * 100:6.2f} % |"
        for d, x, k in rows
    )
    return f"""# Reading the analyzer -- operating and readout procedure

Generated by `cad/scripts/error_budget.py --procedure` from the model that
`check:budget` gates; the residual it credits (nominal design
{r["closure"]["nominal_residual_mae"]:.3f} % of the greatest term) is reached
only by following every step below. Coefficient $k$ is read at crank position
$\\theta_k = k\\pi/20$, i.e. after $2k$ turns of the {CRANK_TURNS_PER_PERIOD}-turn
period, with the crank stopped and its arm pointing straight down (the saved
pose), judged by eye; a digital angle gauge on the arm may be used if needed.
**Why there is arithmetic after the pen stops** -- and why every step of it is
Michelson's own procedure (1898, pp. 10-11: "the required coefficients are
then proportional to the ordinates erected at these divisions"; every
published table normalised to the greatest term) -- is explained in
`docs/device-operation.md` beside this file (`cad/docs/device-operation.md`
in the repository). Read that first if the steps below are a surprise: the machine draws a *curve of coefficients* whose scale is set by
the magnifier, so reading and normalising were always part of analysis.

At a glance (the station table below is the only data needed beyond the
readings):

```mermaid
flowchart LR
    t[("station table:<br/>d -> x_read, kappa")]
    s0["0. scale f: largest with<br/>P(f) = sum table(f x_i)(1+kappa) <= {capacity_limit:.2f}"] --> s1["1. set bar i to the linear<br/>station f x_i * {nom.d_max:.0f} mm"] --> s1b["record x_read,i =<br/>table ordinate / f"]
    t -.-> s1b
    s1b --> s2["2. crank one way; read r_k (mm)<br/>off the mean line at 2k turns"]
    s2 --> s3["3. s = r_0 / (S + C_2)<br/>O'_k = r_k / s"]
    s3 --> s4a["4a. subtract<br/>sum x_read kappa cos(2 i theta_k)"]
    t -.-> s4a
    s4a --> s4b["4b. subtract<br/>sum (x_read - x_set) cos(i theta_k)"]
    s4b --> s5["5. e_k = (O_k - C_k) / max|C|"]
```

## 1. Set the bars linearly; record what each one reads

Every station is the bar's distance from the rocker pivot axis
(`channels.rocker_pivot_xy_mm`), on the lifting side. Set bar $i$ to the
**linear station** $d_i = f\\,x_i \\cdot {nom.d_max:.0f}$ mm with the MHA-MS-00
measuring stick, Michelson's way (MHA-MS-00 steps 11-13A in ASSEMBLY.md):
clamp the stop at the table's **stick reading** for $d_i$ (interpolate between
rows), lay the stick graduations up on that bar's rocker arm with the stop's
end face against the arm's outer tip, and slide the bar out to the stick's
10 end. The stick reading already includes the
{registration.MEAN_OFFSET_MM:.2f} mm from the pivot to the stick's zero: the
stick's 0 tick does NOT sit at the pivot, so the reading is about
$(d_i + {registration.MEAN_OFFSET_MM:.2f})/{STICK_DIVISION_MM:.1f}$ divisions
on the engraved {STICK_DIVISION_MM:.2f} mm/division scale, and the column
holds the exact value (within {registration.OFFSET_SPREAD_MM:.2f} mm of that, as
the stick rides the arm's curved top edge). A bar at zero is the stop on the
{registration.ZERO_TICK_TEXT} tick. Read the stop to 1/5 minor division
(setting error +/-{tol:.2f} mm max per bar). Then look up,
in the table, the ordinate that station actually contributes (interpolate
between rows), **divide it by the trial's scale $f$** (below; $f = 1$ unless
the function had to be scaled down to fit the pen) and record the quotient as
the **read ordinate** $x^{{read}}_i$. Everything downstream -- $S$, $C_2$, the
corrections of step 4 -- uses $x^{{read}}_i$ in the function's OWN units, so
$f$ never appears again. The ordinate is NOT linear in station (the null lies
at {r["null_station_mm"]:+.2f} mm, below the pivot zero where no trial sets a
bar, and the slope of ordinate per
mm changes by
{100.0 * ((rows[-1][1] - rows[-2][1]) / (rows[1][1] - rows[0][1]) - 1.0):+.1f} %
from the pivot to full scale), so $x^{{read}}_i \\ne x_i$; the difference is
what step 4 subtracts. An idle bar's {rows[0][1]:+.4f} table ordinate becomes
${rows[0][1]:.4f}/f$ of the function's unit -- at $f = {scale_all:.3f}$ that is
{rows[0][1] / scale_all:+.4f}, which is why a scaled-down trial pays more for
its idle bars.

**Each bar holds its station by friction alone.** Over a turn the rocker
swings as far as {abs(hold["rocker_deg"]):.1f} deg from level, and the line from the
bar's foot to its top pin then leans off the rocker's top edge's normal: to
stay put, the foot needs a friction coefficient of {hold["coefficient"]:.3f}.
Oiled steel on steel holds about {hold["static_friction"]:.2f}, so the margin is
thin. Once, before the first trial, set one bar at half scale
({nom.d_max / 2.0:.0f} mm), crank one full {CRANK_TURNS_PER_PERIOD}-turn period,
then lay the stick on that arm again with the stop at the same reading: the
stop's end face must still bear on the arm's outer tip with the stick's 10 end
on the bar, no light between. A gap means the bar crept
{"outward" if hold["slips_outward"] else "inward"}: wipe the oil off every
rocker arm's top edge and every bar's foot notch (clean steel holds about 0.8)
and repeat the check.

**Bars at the ends of the scale are set like any other.** Nothing stops a
bar at the pivot or at {nom.d_max:.0f} mm: the rocker arm's top edge runs on
past both, and the stick sets a bar at zero (the stop on the
{registration.ZERO_TICK_TEXT} tick) exactly as it sets any other station. Its
setting error is therefore +/-{tol:.2f} mm either way, centred on the set
station, so record the table row of the set station itself:
**{rows[0][1]:+.4f}$/f$ for a bar at zero** and {rows[-1][1]:+.4f} for one at
{nom.d_max:.0f} mm. The budget's `station_setting` term scores that scatter.

| station (mm) | stick reading (div) | read ordinate $x^{{read}}$ | $\\kappa$ = c2/c1 |
|---:|---:|---:|---:|
{table}

A bar parked at 0 reads {rows[0][1]:+.4f}: idle channels are NOT zero. Sum the
read ordinates of all 20 bars; that sum is what the machine reports at $k=0$.
The sign is a convention of the machine-hand drive (a +X bar reads negative at
the top of stroke); the coefficients' signs follow it uniformly.

Signed functions: every bar stays on the lifting side, so add a constant $c$
to a signed input before setting the bars; its lift vector ($20c$ at $k=0$,
$-c$ at every odd $k$, $0$ at even $k$) is subtracted in step 4.

**Choose the ordinate scale for the pen first.** The pen's half-stroke is
{cf["readout"]["pen_half_stroke_mm"]:.0f} mm and the $k=0$ reading must span it
(step 3 divides everything by it). At the conservative component MINIMUM
setting -- {mag["lever_radius_min_mm"]:.3f} mm from the knife axis to the
clamp/bottom-rod axis -- one full-scale bar moves the pen
{mag["pen_mm_per_full_scale_bar_at_min"]:.2f} mm, so the trial's $k=0$ peak,
$P = \\sum_i t_i\\,(1 + \\kappa_i)$ with $t_i$ the TABLE ordinate at bar $i$'s
set station, undivided ($= f\\,(S + C_2)$ of step 3, in full-scale-bar units;
the pen sees table ordinates, the arithmetic sees them divided by $f$), may be
at most **{capacity_limit:.2f}** full-scale bars (the computed capacity rounded
**down** to two decimals). If the samples give $P > {capacity_limit:.2f}$
at full scale, set every bar at $f\\,x_i \\cdot {nom.d_max:.0f}$ mm with the
**largest $f$ for which $P(f) \\le {capacity_limit:.2f}$** --
evaluate $P(f)$ from the table at the scaled stations, NOT by proportion: an
idle bar keeps its {rows[0][1]:+.4f} read ordinate at any $f$, so $P(f)$ is
affine in $f$ (for 20 bars at 1, $P = {p_all[0]:.2f}$ at $f = 1$ and the solve
gives $f = {scale_all:.3f}$, where proportion would say
{capacity_limit / p_all[0]:.3f} and exceed the operating limit
by {100.0 * (p_all[1] / capacity_limit - 1.0):.0f} %).
$f$ is removed by the division in the read ordinates above, so step 3 sees
the function's own units. A broad input runs below full scale on this
machine (20 bars at 1: $f = {scale_all:.3f}$); the stick's +/-{tol:.2f} mm
then costs that much more of each ordinate, which is what the budget's
`station_setting` and `knife` terms carry. Then set the
clamp so the peak just fills the stroke. The pen travel per bar is NOT
proportional to the clamp's distance from the knife: the wire hooks the
output fixture {abs(nom.hook_offset_x):.1f} mm on the knife side of the clamp
and leans toward the wheel, so what the pen sees is the effective wire
moment arm -- {arm_min:.1f} mm at the conservative component minimum
({mag["lever_radius_min_mm"]:.3f} mm from the knife),
{wire_moment_arm(nom, nom.lever_r_built):.1f} mm at the as-built
{mag["lever_radius_built_mm"]:.0f} mm. Set the clamp at the station whose
last column matches the trial's $P$ (interpolate between rows), **never past
the built {mag["lever_radius_built_mm"]:.0f} mm** for this procedure, even though
the component-only upper bound is {mag["lever_radius_max_mm"]:.3f} mm
(the wheel's rim/drum wire pitch ratio is {mag["wheel_ratio"]:.2f}):

| clamp/bottom-rod axis from knife (mm) | wire arm (mm) | pen mm per full-scale bar | maximum $P$ (rounded down) |
|---:|---:|---:|---:|
{clamp_table}

A sparse
or small input with $P < {p_min_full:.2f}$ therefore cannot fill the stroke:
its $k=0$ reading is $r_0 = {mag["pen_mm_per_full_scale_bar_at_built"]:.2f}\\,P$ mm
and every reading error in step 3 is ${cf["readout"]["pen_half_stroke_mm"]:.0f}/r_0$ times larger; scale such an
input UP (multiply every ordinate by a constant, up to the capacity) before
setting the bars -- step 3 removes it like any $f$.

**Operating-band stations and shop fit-up.** These stations come from
`mg_magnifying_lever_geom.operating_clamp_radius_band()`, not the nominal model
travel helper. The full one-sided clamp envelope from the actual bottom-rod/tap
axis must remain inside finished stock and on cylindrical plain rod: clear of
the earliest accepted thread root/runout, bracket near face and free hemisphere.
Do not assume a centred half-depth envelope. The conservative minimum pose
({mag["lever_radius_min_mm"]:.3f} mm) is natively CAD-gated in
`verify:kinematics` for solid interference clearance and full bidirectional
(`+/-{cf["readout"]["pen_half_stroke_mm"]:.0f}` mm) stroke articulation
(`min-pose:mg-magnifier:*`), while the as-built pose
({mag["lever_radius_built_mm"]:.0f} mm) carries static rest interference checks
in `verify:soundness` plus the one-way `0..1 deg` WIRE-1 live-chain sweep
(`chain:mg-magnifier:*`). Before setting the clamp on hardware, the fitter still verifies
the as-made sliding bore clearance, actual runout/thread boundary, bracket
clearance and that the complete bore stays beyond the free hemisphere. Inspect
both faces with the clamp loose, then secure it without binding or entering
runout. As-made fit-up may admit more travel, but this procedure and the
published capacity do not credit it.

$P(f)$ for 20 bars set at $f$ (from the table; check your arithmetic against it):

| $f$ | station (mm) | $P(f)$ |
|---:|---:|---:|
{scale_table}

## 2. Run and read

Crank in ONE direction only (a reversal re-seats every mesh on the other flank).
Take the zero of each trial as the mean line of the trace over one full period.
Read the pen at each $\\theta_k$ to +/-{cf["readout"]["assumed_reading_uncertainty_mm"]:.3f} mm
(half the line width against the grid), the magnifier set as in step 1 so the
$k=0$ reading spans the {cf["readout"]["pen_half_stroke_mm"]:.0f} mm half-stroke
(or the $r_0$ it reaches at the {mag["lever_radius_built_mm"]:.0f} mm cap).

## 3. Normalise

Everything the operator has is in two units: pen readings $r_k$ in mm (off the
mean line, step 2) and read ordinates (step 1, already divided by $f$). From
step 1 form two sums, both in ordinate units:

- $S = \\sum_i x^{{read}}_i$ (what the machine sums at $k=0$),
- $C_2 = \\sum_i x^{{read}}_i\\,\\kappa_i$ (the second-harmonic total riding the
  $k=0$ reading; $\\kappa_i = c_2/c_1$ from the table at each bar's station --
  use the READ ordinate: an idle bar still moves, its term is
  $\\kappa \\cdot x^{{read}} = {rows[0][2] * rows[0][1]:+.4f}$, not zero).

The $k=0$ reading is $r_0 = s\\,(S + C_2)$ for the trial's pen scale $s$
(mm per ordinate unit, set by the magnifier), so

$$s = \\frac{{r_0}}{{S + C_2}}, \\qquad O'_k = \\frac{{r_k}}{{s}}$$

puts every reading in ordinate units (Michelson's normalisation to the
greatest term). Nothing in this step needs a unit the operator does not have.

## 4. Correct

Subtract from every $O'_k$, in ordinate units:

- the second-harmonic term $\\sum_i x^{{read}}_i\\,\\kappa_i \\cos(2 i \\theta_k)$
  (the connecting-rod distortion, 1.4-5 % of each channel's amplitude; at
  $k=0$ it equals $C_2$, so $O'_0 - C_2 = S$ exactly);
- the read-vs-set deviation vector $\\sum_i (x^{{read}}_i - x^{{set}}_i)\\cos(i\\theta_k)$
  with the recorded ($f$-divided) read ordinates of step 1 -- for an idle bar
  $x^{{read}} = {rows[0][1]:+.4f}/f$ against $x^{{set}} = 0$
  ({rows[0][1] / scale_all:+.4f} at the all-ones $f = {scale_all:.3f}$), so
  this is the null lift ($20\\ell$ at $k=0$, $-\\ell$ at odd $k$,
  $\\ell = {lift:.4f}$ at $f = 1$), all over $f$, plus the same for any lift
  constant $c$ from step 1.

The result is $O_k$. This is the arithmetic `check:budget` credits: the model's
`read_coefficients` computes exactly $r_k/s$ minus the second-harmonic term.

## 5. Report

$e_k = (O_k - C_k) / \\max_j |C_j|$ with $C_k$ computed by the same 20-sample
rule, $C_k = \\sum_i x_i \\cos(i k \\pi / 20)$, so quadrature error is never charged
to the hardware. Historical comparison: Michelson & Stratton 1898, about 0.7 %
mean absolute error of the greatest term.
"""


def _main() -> int:
    """CLI: print the report (or ``--json``); exit 1 if the budget does not close."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true", help="emit the report as JSON")
    ap.add_argument(
        "--procedure",
        type=Path,
        metavar="PATH",
        help="write the operating/readout procedure (Markdown) the residual assumes",
    )
    args = ap.parse_args()
    budget = load_budget()
    r = build_report(budget)
    if args.procedure:
        args.procedure.parent.mkdir(parents=True, exist_ok=True)
        args.procedure.write_text(readout_procedure(r), encoding="utf-8")
        print(f"wrote {args.procedure}")
        return 0 if not budget_closes(r) else 1
    if args.json:
        print(json.dumps(r, indent=2, default=float))
    else:
        _print_report(r, budget)
        bad = budget_closes(r)
        home = r["cam_home_phase"]
        print(
            f"ACCEPTED: cam fixture common phase {home['fixture_common_deg']:g} deg -- "
            "MHA-DT-12-TL-01 turns every cam lobe by the same angle, a common phase "
            "no crank index or procedure step removes: residual "
            f"{r['closure']['nominal_residual_mae_fixture_common']:.3f} % MAE, "
            "not credited (delegated ruling 2026-11-17, #2361)"
        )
        print("\nBUDGET:", "closes" if not bad else "; ".join(bad))
    return 0 if not budget_closes(r) else 1


if __name__ == "__main__":
    sys.exit(_main())

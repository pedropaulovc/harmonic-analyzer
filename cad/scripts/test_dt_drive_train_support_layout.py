"""Offline invariants for the recentered alignment-pinion support closure."""

from __future__ import annotations

import math

import pytest

import _fit_shaft_h
import _config
import _sprocket_seat_geometry as seat_geometry
import build_dt_drive_train_assembly as drive
import cone_pitch
import dt_pinion_cam_geometry
import pinion_rig_fitup as FITUP
import pinion_rig_layout as RIG
import pinion_rig_park_geometry
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _printed_tolerance import printed_band_mm
from _cone_axis_constants import MECHANISM_Z_SHIFT
from dt_pinion_pivot_block_geometry import BLOCK_EAST
from fr_rocker_arm_support_spec import SUPPORT_WORLD_X


def test_alignment_pinion_mesh_gap_stays_at_the_proven_axis() -> None:
    assert drive.APINION_Y == drive.Y_DRIVE
    assert math.isclose(
        drive.APINION_X - drive.X_DRUM,
        pinion_rig_park_geometry.TIP_DRUM120 + drive.TIP_APINION + drive.APINION_GAP,
        abs_tol=1e-9,
    )
    # U28's parked tip-circle air remains 2.2425 mm.  The standard-depth
    # roots no longer define the engaged stop: that independently follows
    # the pitch-circle sum plus the configured positive running extension.
    import _config

    pitch_sum = (
        (120 + pinion_rig_park_geometry.APINION_TEETH)
        / cone_pitch.DP_TRAIN
        * 25.4
        / 2.0
    )
    extension = float(
        _config.machine("alignment_pinion", "engaged_center_extension_mm")
    )
    assert math.isclose(drive.APINION_GAP, 2.2425, rel_tol=0.0, abs_tol=1e-9)
    assert extension > 0.0
    assert math.isclose(
        drive.ENGAGED_C2C, pitch_sum + extension, rel_tol=0.0, abs_tol=1e-9
    )


def test_support_rig_keeps_its_proven_outboard_topology() -> None:
    assert drive.X_DRUM < drive.APINION_X < drive.PIVOT_X < drive.LIFT_X
    assert drive.BLOCK_X > drive.APINION_X
    assert drive.LEVER_TILT_DEG == 10.0
    assert drive.HANDLE_TILT_DEG > 0.0

    # U28 datum B: the block origin is its pivot bore and the block is
    # asymmetric (BLOCK_EAST 14 toward the drum, BLOCK_WEST 26), so the near
    # edge is the east end, not BLOCK_X - BLOCK_WIDTH / 2.
    block_near_edge = drive.BLOCK_X - BLOCK_EAST
    cylinder_outboard_tip = drive.X_DRUM + pinion_rig_park_geometry.TIP_DRUM120
    assert block_near_edge - cylinder_outboard_tip >= 0.25


def test_lever_sweeps_from_photographed_park_to_cam_solved_engagement() -> None:
    assert -85.0 < drive.CAM_ENGAGE_ROTATION_DEG < -75.0
    assert -80.0 < drive.LEVER_ENGAGED_TILT_DEG < -65.0
    assert math.isclose(
        drive._engaged_cam_gap(drive.CAM_ENGAGE_ROTATION_DEG),
        0.0,
        abs_tol=1e-12,
    )
    assert drive.LEVER_ENGAGED_TILT_DEG < 0.0 < drive.LEVER_TILT_DEG


def test_rederived_cam_and_return_leaf_clearances_are_positive() -> None:
    # The design band the assembly itself asserts (0.10..0.25 of air).  The
    # derived value moved 0.150 -> 0.153 with the U28 re-lay (997f3534),
    # -> 0.161 with U27's line-to-line follower pin, 4.016 -> 4.000 (c9685fa0),
    # and -> 0.176 with the 5/32 drill-rod pin's .1563 (#290).
    assert 0.10 <= drive._PARK_GAP <= 0.25
    assert math.isclose(drive._PARK_GAP, 0.1756, abs_tol=5e-4)
    cam_authority = (drive.FPIN_DIA + drive.CAM_OD) / 2.0 - drive._D_ENG
    assert cam_authority >= 0.25
    assert drive.LIFT_Y - drive._CAM_SWEEP_R - drive.Y_BASE_TOP >= 0.25
    assert (
        math.hypot(
            drive.X_DRUM - drive.SPRING_CREST[0],
            drive.Y_DRIVE - drive.SPRING_CREST[1],
        )
        - drive.SPRING_T
        >= pinion_rig_park_geometry.TIP_DRUM120 + 0.25
    )
    assert drive._FPIN_TIP_S - drive._S_CAM >= 2.0


def test_return_spring_foot_is_outboard_east_of_the_strap_and_block() -> None:
    # 2026-09-24 re-derive: the foot no longer runs west under the lift rod
    # toward the rocker-arm support; it is screwed down east of the back strap
    # (machine east = -x), its pad clear of the back pivot block's east end.
    from dt_pinion_spring_geometry import PAD_LEN

    block_east_face = drive.PIVOT_X - BLOCK_EAST
    pad_west_edge = drive.SPRING_FOOT_END_X + PAD_LEN
    assert block_east_face - pad_west_edge >= 0.25
    assert drive.SPRING_FOOT_TAN_X < drive.PIVOT_X - drive.STRAP_R_END
    rocker_near_face = SUPPORT_WORLD_X - 31.75
    assert rocker_near_face - drive.SPRING_FOOT_TAN_X >= 0.25


def test_return_spring_preload_and_stress_hold_at_the_stock_corners() -> None:
    # #859 (Codex l4dOj; Main's rulings 1-4): the gates hold at the CORNERS of
    # the stock and formed bands, not at the nominal.  The leaf is formed to
    # the nominal inside profile, so a thicker strip shifts the contact face
    # into the flank by its excess.  Soft corner: thinnest, narrowest strip at
    # the formed band's low end, against the heavier (brass 8800) gravity.
    # Stiff corner: thickest strip at the band's high end, engaged.
    import dt_pinion_spring_geometry as leaf
    import dt_pinion_spring_spec as spring_spec
    import dt_pinion_spring_section as section
    from _fit_deviations import deviations
    from _printed_tolerance import printed_deviations

    parked, engaged = drive.SPRING_DEFLECTION
    assert parked == pytest.approx(leaf.PRESET)
    assert engaged - parked == pytest.approx(
        drive._spr_station[-1] * drive._PHI_ENG, rel=0.05
    )
    band = leaf.FORMED_BAND_MM
    t_lo, t_hi = (section.THICK + d for d in deviations(section.THICK_BAND))
    w_lo = section.WIDTH + printed_deviations(
        section.WIDTH, section.WIDTH_PLACES, unit=section.UNIT
    )[0]
    assert t_lo < section.THICK < t_hi and w_lo < section.WIDTH
    gravity = drive.SWING_GRAVITY_CORNER_NMM
    assert all(c >= n for c, n in zip(gravity, drive.SWING_GRAVITY_NMM, strict=True))
    # Codex #859 (PRRT_kwDOPHDy386mTao2): every formed band the print holds
    # independently is a corner of its own, recomputing the arm and station.
    # The flick's two (FlatLen, FreeKinkAngle) lie past the contact.
    assert set(leaf.FORMED_CONTACT_BANDS) | {"FlatLen", "FreeKinkAngle"} == set().union(
        *spring_spec.FORMED_DIMENSIONS.values()
    )
    assert len(leaf.FORMED_CORNERS) == 2 ** len(leaf.FORMED_CONTACT_BANDS)
    # The nominal formed profile IS the free shape (the installed one turned
    # PRESET_DEG about the bend centre): its crest face, arm and contact
    # station are the free crest circle's, exactly.  At 7.52 degrees they sit
    # ~0.5 up the blade and ~1.0 down the strap from the installed contact.
    nominal = leaf.formed_contact()
    free_contact = (
        leaf.FREE_KINK_C[0] - leaf.STRAP_N[0] * (leaf.R_KINK + section.THICK),
        leaf.FREE_KINK_C[1] - leaf.STRAP_N[1] * (leaf.R_KINK + section.THICK),
    )
    blade = (
        leaf.FREE_KINK_START[0] - leaf.FREE_BEND_EXIT[0],
        leaf.FREE_KINK_START[1] - leaf.FREE_BEND_EXIT[1],
    )
    up = (blade[0] / math.hypot(*blade), blade[1] / math.hypot(*blade))
    pivot = (leaf.PIVOT_LX, leaf.PIVOT_LY)
    assert nominal[0] == pytest.approx(leaf.PRESET, abs=1e-9)
    assert nominal[1] == pytest.approx(
        (free_contact[0] - leaf.FREE_BEND_EXIT[0]) * up[0]
        + (free_contact[1] - leaf.FREE_BEND_EXIT[1]) * up[1],
        abs=1e-9,
    )
    assert nominal[2] == pytest.approx(
        (free_contact[0] - pivot[0]) * leaf.STRAP_U[0]
        + (free_contact[1] - pivot[1]) * leaf.STRAP_U[1],
        abs=1e-9,
    )
    # A shorter free kink height shortens the arm by about as much.
    short = leaf.formed_contact({"FreeKinkV": -band})
    assert short[1] == pytest.approx(nominal[1] - band, abs=0.1)
    # The corners ride the installed nominal: no deviation at the nominal
    # strip is the swing's own deflection, arm and stations (Main, #859 T_ao2
    # restricted review).
    zero = {name: 0.0 for name in leaf.FORMED_CONTACT_BANDS}
    deflection0, arm0, stations0 = drive._spring_corner(zero, drive.SPRING_T)
    assert deflection0 == pytest.approx(drive.SPRING_DEFLECTION, abs=1e-12)
    assert arm0 == pytest.approx(leaf.BLADE_ARM, abs=1e-12)
    assert stations0 == pytest.approx(
        (drive._spr_station[0], drive._spr_station[-1]), abs=1e-12
    )
    soft_ratios = []
    stiff_factors = []
    for corner in leaf.FORMED_CORNERS:
        deflections, arm, stations = drive._spring_corner(corner, t_lo)
        soft_ratios.append(
            tuple(
                leaf.contact_force(deflection, t_lo, w_lo, arm) * station / moment
                for deflection, station, moment in zip(
                    deflections, stations, gravity, strict=True
                )
            )
        )
        stiff_deflections, stiff_arm, _ = drive._spring_corner(corner, t_hi)
        stiff_factors.append(
            leaf.YIELD_MPA / leaf.root_stress(stiff_deflections[1], t_hi, stiff_arm)
        )
    assert drive.SPRING_PRELOAD_RATIO == pytest.approx(
        tuple(min(ratios[pose] for ratios in soft_ratios) for pose in range(2)),
        rel=0.0,
        abs=1e-12,
    )
    assert drive.SPRING_STRESS_SF == pytest.approx(
        min(stiff_factors), rel=0.0, abs=1e-12
    )
    assert min(drive.SPRING_PRELOAD_RATIO) >= 1.5
    assert drive.SPRING_STRESS_SF >= 1.5
    # Positive control: the one-band gate this replaced read higher on both.
    for deflection, station, moment, walked in zip(
        drive.SPRING_DEFLECTION,
        (drive._spr_station[0], drive._spr_station[-1]),
        gravity,
        drive.SPRING_PRELOAD_RATIO,
        strict=True,
    ):
        soft = deflection - band + (t_lo - section.THICK)
        assert leaf.contact_force(soft, t_lo, w_lo) * station / moment > walked
    stiff = engaged + band + (t_hi - section.THICK)
    assert leaf.YIELD_MPA / leaf.root_stress(stiff, t_hi) > drive.SPRING_STRESS_SF


def test_swing_gravity_basis_is_the_current_parts() -> None:
    # Main (#859 restricted review, change 7): the gravity moments were
    # computed at SWING_GRAVITY_BASIS.  A part whose volume, governing
    # dimensions or material moved since fails here, naming the constants to
    # re-measure.
    from pathlib import Path

    from diagnostics.collect_dt_swing_gravity import (
        COUNTS,
        SourceSlices,
        dimension_fingerprint,
        source_environment,
    )
    import build_dt_alignment_pinion as drum
    import build_dt_pinion_arbor as arbor
    import build_dt_pinion_arbor_collar as collar
    import build_dt_pinion_bracket as strap
    import build_dt_pinion_cam_pin as cam_pin
    import build_dt_pinion_handle as handle
    import build_dt_pinion_pivot_shaft as shaft

    density = {"Brass": 8500.0, "Plain Carbon Steel": 7800.0}
    materials = {
        "dt-alignment-pinion": drum.MATERIAL,
        "dt-pinion-arbor": arbor.MATERIAL,
        "dt-pinion-pivot-shaft": shaft.MATERIAL,
        "dt-pinion-bracket": strap.MATERIAL,
        "dt-pinion-arbor-collar": collar.MATERIAL,
        "dt-pinion-handle": handle.MATERIAL,
        "dt-pinion-cam-pin": cam_pin.MATERIAL,
    }
    volumes = {
        "dt-pinion-arbor": arbor.V_TOTAL,
        "dt-pinion-pivot-shaft": shaft.V_SHAFT
        + 2.0 * shaft.V_CAP
        - 2.0 * shaft._pin_hole_removed(),
        "dt-pinion-arbor-collar": collar.V_COLLAR - collar.V_PIN_HOLE,
        "dt-pinion-handle": handle.V_ROD,
        "dt-pinion-cam-pin": cam_pin.V_PIN + cam_pin.V_CAP,
    }
    # Read the same authoritative spec declarations as the collector, while
    # comparing them to a frozen report snapshot, never to live config itself.
    root = Path(drive.__file__).resolve().parents[2]
    with source_environment(root):
        dimensions = dimension_fingerprint(SourceSlices(root))
    fingerprint = drive.SWING_GRAVITY_FINGERPRINT
    assert set(fingerprint) == set(dimensions)
    changed_fingerprint_fields = [
        f"{name}.fingerprint fields"
        for name in dimensions
        if set(fingerprint[name]) != set(dimensions[name])
    ]
    basis = drive.SWING_GRAVITY_BASIS
    assert set(basis) == set(materials) == set(COUNTS) == set(volumes) | set(dimensions)
    stale = [
        name
        for name, (count, _volume, rho) in basis.items()
        if count != COUNTS[name] or density[materials[name]] != rho
    ]
    stale += changed_fingerprint_fields
    stale += [
        name
        for name, volume in volumes.items()
        if not math.isclose(basis[name][1], volume, rel_tol=0.0, abs_tol=0.01)
    ]
    stale += [
        f"{name}.{dimension}"
        for name, current in dimensions.items()
        for dimension, value in current.items()
        if dimension not in fingerprint[name]
        or not math.isclose(
            value, fingerprint[name][dimension], rel_tol=0.0, abs_tol=1e-9
        )
    ]
    assert not stale, (
        f"{stale} moved since SWING_GRAVITY_BASIS: re-measure SWING_GRAVITY_NMM "
        "and SWING_GRAVITY_CORNER_NMM, then install the report's basis, mass "
        "and SWING_GRAVITY_FINGERPRINT together"
    )


def test_base_holes_follow_the_rederived_support() -> None:
    for derived, base in zip(drive._BLOCK_SCREW_XZ, drive.BASE_BLOCK_XZ, strict=True):
        assert math.dist(derived, base) < 1e-9
    for derived, base in zip(drive._FOOT_SCREW_XZ, drive.BASE_FOOT_XZ, strict=True):
        assert math.dist(derived, base) < 1e-9
    # Transferred pedestal seats now use the exact configured bank faces.
    for derived, base in zip(
        drive._PEDESTAL_SCREW_XZ, drive.BASE_PEDESTAL_XZ, strict=True
    ):
        assert math.dist(derived, base) < 1e-9


def test_native_base_seats_read_live_park_and_bank_datums(monkeypatch) -> None:
    import importlib
    import build_fr_harmonic_base as base
    import cylinder_bank_layout as bank
    import pinion_rig_park_geometry as park

    original = base.__dict__.copy()
    block_seats = base.BLOCK_SCREW_XZ
    foot_seats = base.FOOT_SCREW_XZ
    pedestal_seats = base.PEDESTAL_SCREW_XZ
    shift_x, shift_z = 0.5, 0.25
    # The actual builder's native Hole Wizard tuples must follow a changed
    # source datum, proving live derivation beyond agreeing with the snapshot.
    try:
        with monkeypatch.context() as patch:
            patch.setattr(park, "PIVOT_X", park.PIVOT_X + shift_x)
            patch.setattr(
                RIG, "BLOCK_SEAT_Z", tuple(z + shift_z for z in RIG.BLOCK_SEAT_Z)
            )
            patch.setattr(RIG, "SPRING_PAD_Z", RIG.SPRING_PAD_Z + shift_z)
            patch.setattr(
                bank, "FRONT_STRAP_INNER_Z", bank.FRONT_STRAP_INNER_Z + shift_z
            )
            patch.setattr(bank, "BACK_STRAP_INNER_Z", bank.BACK_STRAP_INNER_Z + shift_z)
            importlib.reload(base)
            for before, after in zip(
                (*block_seats, *foot_seats),
                (*base.BLOCK_SCREW_XZ, *base.FOOT_SCREW_XZ),
                strict=True,
            ):
                assert (
                    math.dist(after, (before[0] + shift_x, before[1] + shift_z)) < 1e-9
                )
            for before, after in zip(
                pedestal_seats, base.PEDESTAL_SCREW_XZ, strict=True
            ):
                assert math.dist(after, (before[0], before[1] + shift_z)) < 1e-9
    finally:
        base.__dict__.clear()
        base.__dict__.update(original)


def _world(origin, rows, local):
    return [origin[k] + sum(local[i] * rows[i][k] for i in range(3)) for k in range(3)]


def test_mha135_pin_holes_share_one_axis_at_the_drive_train_pose() -> None:
    # MHA-DT-30 is match-drilled through the lever hub and the lift rod at
    # assembly, so the model's two holes must be one line.  Each part cuts its
    # hole along its own local X (build_dt_pinion_lift_rod /
    # build_dt_pinion_lever "lever pin" axes); the rod is phased to the lever
    # to make them coincide.
    from dt_pinion_lever_geometry import PIN_HOLE_Z, ROD_PIN_HOLE_FROM_END

    rod_origin = [drive.LIFT_X, drive.LIFT_Y, drive.LIFT_ROD_Z0]
    lever_origin = [drive.LIFT_X, drive.LIFT_Y, drive.LEVER_Z]
    rod_point = _world(
        rod_origin, drive.LIFT_ROD_ROWS, [0.0, 0.0, ROD_PIN_HOLE_FROM_END]
    )
    lever_point = _world(lever_origin, drive.LEVER_ROWS, [0.0, 0.0, PIN_HOLE_Z])
    rod_dir = drive.LIFT_ROD_ROWS[0]
    lever_dir = drive.LEVER_ROWS[0]

    cross = [
        rod_dir[1] * lever_dir[2] - rod_dir[2] * lever_dir[1],
        rod_dir[2] * lever_dir[0] - rod_dir[0] * lever_dir[2],
        rod_dir[0] * lever_dir[1] - rod_dir[1] * lever_dir[0],
    ]
    assert math.hypot(*cross) < 1e-9
    assert all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(rod_point, lever_point))


def test_mha135_is_placed_on_the_shared_pin_axis_and_rides_the_rod() -> None:
    # MHA-DT-30 is a component as well as a mated joint: BDT inserts it with
    # the rod's phase at the rod's pin station (both holes' common point),
    # and locks it to the rod, so it joins the freed lift-rod spin family.
    from _assembly import allowed_free_stems
    from dt_pinion_lever_geometry import ROD_PIN_HOLE_FROM_END

    pin_point = [drive.LIFT_X, drive.LIFT_Y, drive.LIFT_ROD_Z0 + ROD_PIN_HOLE_FROM_END]
    rod_point = _world(
        [drive.LIFT_X, drive.LIFT_Y, drive.LIFT_ROD_Z0],
        drive.LIFT_ROD_ROWS,
        [0.0, 0.0, ROD_PIN_HOLE_FROM_END],
    )
    assert all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(pin_point, rod_point))
    free = allowed_free_stems("dt-drive-train")
    assert "dt-pinion-lever-pin" in free and "dt-pinion-lift-rod" in free


def test_mha135_is_shown_trimmed_flush_in_its_installed_configuration() -> None:
    # Codex #858 P2: the assembly shows MHA-DT-30 as assembly leaves it, trimmed
    # and peened flush with the hub, not the 16.0 overlength cut the part's
    # drawing prints.  The part carries both as configurations with one BOM
    # identity, and BDT places the installed one.

    import dt_pinion_lever_pin_geometry as pin
    from dt_pinion_lever_geometry import HUB_OD

    assert pin.INSTALLED_LEN == HUB_OD < pin.PIN_LEN
    assert drive.LEVER_PIN_INSTALLED_CONFIG == pin.INSTALLED_CONFIG


def test_rod_phase_leaves_the_cams_parked_ecc_down() -> None:
    # The rod carries LEVER_TILT_DEG of phase; the cams must not: their world
    # rows stay the identity the park-gap and engage solves assume, tied back
    # to the rod by the same angle, and the freed spin's rest dihedral moves
    # by exactly that phase.
    identity = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    assert drive.PINION_CAM_ROWS == identity
    assert math.isclose(drive.CAM_ROD_PHASE_DEG, drive.LEVER_TILT_DEG, abs_tol=1e-9)
    assert math.isclose(
        drive.LIFT_ROD_PARK_DEG, 90.0 + drive.LEVER_TILT_DEG, abs_tol=1e-9
    )
    assert math.isclose(drive._PARK_GAP, 0.1756, abs_tol=5e-4)


# Ruling (c) worst-case stack (user, 2026-09-24), under option E-a (Main,
# restricted review of #858).  Both straps are pinned to the torque shaft, so
# the strap / shaft / strap group slides between the blocks as one: its end
# play is the front-block gap P, any leaf .010 TO .020 within its tolerance
# (owner ruling 2026-11-24, audit part 2 C7), split between the front block
# gap g_f and the back block gap g_b (g_f + g_b = P).  The two drum-end gaps
# are frozen at the shim the shaft was drilled on, not a free share of P: the
# drum turns in DRUM_END_GAP of air, split between its ends.  The saved pose
# is the drilling set-up, g_b = 0 and the drum hard on the back strap.  Every
# quantity below is linear in the gaps, so the extremes sit at the vertices
# swept here.
#
# The lift rod floats axially.  Southward, the front cam collar stops on the
# front block's inner face; it is set there on a leaf of the same range.
# Northward, the lever hub does NOT bear on the front block (its bore takes 8
# of the rod's LEVER_SEAT_PROUD, leaving it at least the back collar's widest
# gap plus HUB_STOP_MARGIN off the block face at the worst stack, Codex #837),
# so the rod runs north until the back cam collar lands on the back block --
# at most the widest leaf of its range (user ruling P1-1, owner ruling C7) --
# and the hub never stops it.  Main 2026-09-24: keep that
# float, since every follower gate below holds at its true extremes.  The rod
# is set back-flush, so its travel is measured from there against the front
# block (pinion_rig_layout: the pose is the fit-up stack, Codex #854).
_P_MAX = RIG.FRONT_BLOCK_GAP[1]
_P_MIN = RIG.FRONT_BLOCK_GAP[0]
_AIR_MAX = RIG.DRUM_END_GAP[1]  # the drum's end play
_FEELER_BAND = RIG.FRONT_CAM_GAP  # front collar set gap to the block
# D's deviations off the model's .053 over its range (two leaves or the shank).
_D_DEVIATIONS = (
    RIG.RIG_SET_D_GAP[0] - RIG.RIG_SET_LEAF_D,
    RIG.RIG_SET_D_GAP[1] - RIG.RIG_SET_LEAF_D,
)
_LEAF_TOL = RIG.leaf_gap((0.0, 0.0))[1]  # one leaf's tolerance (dt_feeler_leaves)


def _hub_gap() -> float:
    """Lever hub to the front block, with the rod set back-flush."""
    import pinion_rig_layout as rig

    hub_north = drive.LEVER_Z + drive.LEVER_HUB_LEN / 2.0
    hub_gap = rig.FRONT_BLOCK_Z0 - hub_north
    assert hub_gap >= 0.25, hub_gap
    return hub_gap


def _back_collar_gap(end: int) -> float:
    """Back collar to back block as set: its back face on any leaf of its
    range (user ruling P1-1, owner ruling C7), 0 the least, 1 the widest.  No
    strap, collar-length or by-eye term reaches it."""
    return RIG.BACK_COLLAR_GAP[end]


def _strap_t_band() -> tuple[float, float]:
    from _printed_tolerance import printed_deviations
    from dt_pinion_bracket_geometry import THICKNESS_PLACES, UNIT

    lower, upper = printed_deviations(drive.STRAP_T, THICKNESS_PLACES, unit=UNIT)
    return (drive.STRAP_T + lower, drive.STRAP_T + upper)


def test_j19_keeps_its_full_face_at_the_worst_stack() -> None:
    # User ruling P1-2: with the cluster hard back and the drum hard on the
    # back strap, the drum's back end is set RIG_SET_LEAF_D off g19's back
    # face.  From there it can only advance: the leaf sets to its band, the
    # pinned cluster runs forward to the front block (g_b = P) and the drum
    # forward in its shimmed end play.  The strap is set past, never measured
    # through, so its thickness sweeps without effect.  j = 19 keeps its FULL
    # 3.0 face there, the old floor of 2.0 a fortiori.
    g19_front = drive.Z_DRUM0 + 19 * drive.Z_PITCH - drive.DRUM_FACE / 2.0
    g19_back = g19_front + drive.DRUM_FACE
    backs = [
        g19_back + RIG.RIG_SET_LEAF_D + d - g_b - a
        for _t in _strap_t_band()
        for d in _D_DEVIATIONS
        for g_b in (0.0, _P_MAX)
        for a in (0.0, _AIR_MAX)
    ]
    worst = min(min(back, g19_back) - g19_front for back in backs)
    assert worst >= 2.0, worst
    assert math.isclose(worst, drive.DRUM_FACE, abs_tol=1e-9)
    # The layout's named-term advance is this sweep, term for term, and the
    # assembly asserts it at import.
    assert math.isclose(
        min(backs),
        drive.APINION_Z_BACK - sum(RIG.DRUM_BACK_ADVANCE_STACK.values()),
        abs_tol=1e-9,
    )
    assert math.isclose(min(backs) - g19_back, drive.J19_FULL_FACE_MARGIN, abs_tol=1e-9)
    # D, the two plays and their tolerances are the owner's ranges (C7): j = 19
    # keeps its full face, its floor (RIG_MARGIN_SPARE, a planning margin, is
    # overridden here; owner ruling 2026-11-24 (C7): "Yes: ranges, longer
    # flats, no leaf miking.").
    import dt_feeler_leaves

    assert drive.J19_FULL_FACE_MARGIN >= 0.0
    assert math.isclose(
        drive.J19_FULL_FACE_MARGIN,
        RIG.RIG_SET_D_GAP[0] - RIG.FRONT_BLOCK_GAP[1] - RIG.DRUM_END_GAP[1],
        abs_tol=1e-9,
    )
    # 0.2588 before C7
    assert math.isclose(drive.J19_FULL_FACE_MARGIN, 0.1778, abs_tol=5e-4)
    assert RIG.RIG_SET_LEAVES == dt_feeler_leaves.leaf_stack(RIG.RIG_SET_LEAF_D)
    assert len(set(RIG.RIG_SET_LEAVES)) == len(RIG.RIG_SET_LEAVES) == 2
    assert RIG.RIG_SET_D_GAP == pytest.approx(
        (
            RIG.RIG_SET_D_RANGE[0] - 2 * dt_feeler_leaves.LEAF_TOLERANCE,
            RIG.RIG_SET_D_RANGE[1] + 2 * dt_feeler_leaves.LEAF_TOLERANCE,
        )
    )
    # j = 0 at the front: the drum's front end never uncovers gear 0, even
    # with the thickest leaf D and the shortest drum (the drum hard aft, the
    # pose), while g0 sits south by a long g0 -> g19 pitch stack (Codex #858,
    # PRRT_kwDOPHDy386mUjhU). The bank is preloaded, so no end play adds to
    # it (#948 ruling R, PR #1292).
    g0_front = drive.Z_DRUM0 - drive.DRUM_FACE / 2.0
    g0_south = sum(RIG.G0_FRONT_SOUTH_STACK.values())
    assert math.isclose(g0_south, 0.1762, abs_tol=1e-9)
    face_min = drive.APINION_DRUM_LEN - RIG.DRUM_LEN_BAND
    slack = min(
        (g0_front - g0_south - 1.0) - (g19_back + RIG.RIG_SET_LEAF_D + d - face_min)
        for d in _D_DEVIATIONS
    )
    assert slack >= RIG.RIG_MARGIN_SPARE, slack
    assert math.isclose(slack, drive.J0_SLACK_WORST, abs_tol=1e-9)
    # #1038 re-pitch: the 6.06 in drum (the former 5.64 + 19 x 0.5635 = 6.0615,
    # rounded down to the .01 in grid) gave up 0.0385 of the former 3.4051;
    # the inch leaf D and its booked stack error (#3042) took 0.1216 more, and
    # D's .065 upper end (owner ruling C7) 0.2048 more.
    assert math.isclose(slack, 3.0402, abs_tol=5e-4)
    # Positive control: without the bank terms the row reads 3.2164 on the 3.0
    # face.
    assert math.isclose(slack + g0_south, 3.2164, abs_tol=5e-4)


def test_rig_set_leaf_d_derives_the_shift_and_books_the_743_terms() -> None:
    # User ruling P1-2 (D primary, s derived): the drum's back end is set off
    # g19 directly, so neither the strap thickness nor g19's own station is a
    # term of either stack, and RIG_AFT_SHIFT is what the set-up leaves.
    for stack in (RIG.DRUM_BACK_ADVANCE_STACK, RIG.DRUM_FRONT_RETREAT_STACK):
        for name in stack:
            assert "MHA-DT-14" not in name and "strap" not in name.lower(), name
            assert "MHA-DT-12" not in name and "g19" not in name, name
    plays = sum(
        value for name, value in RIG.DRUM_BACK_ADVANCE_STACK.items() if "D," not in name
    )
    assert RIG.DRUM_BACK_ADVANCE_STACK["rig-set D, thinnest setting"] == pytest.approx(
        -_D_DEVIATIONS[0]
    )
    assert plays == pytest.approx(RIG.FRONT_BLOCK_GAP[1] + RIG.DRUM_END_GAP[1])
    assert RIG.RIG_SET_LEAF_D - sum(RIG.DRUM_BACK_ADVANCE_STACK.values()) >= 0.0
    assert math.isclose(
        RIG.BACK_STOP_Z,
        RIG.G19_BACK_FACE_Z + RIG.RIG_SET_LEAF_D + drive.STRAP_T,
        abs_tol=1e-12,
    )
    assert math.isclose(
        RIG.RIG_AFT_SHIFT,
        RIG.BACK_STOP_Z - RIG.U28_BACK_STOP_Z - MECHANISM_Z_SHIFT,
        abs_tol=1e-12,
    )
    assert not hasattr(RIG, "RIG_AFT_SHIFT_STEP")
    # Both consumers use the bank's live configured-grid datum.
    import cylinder_bank_layout as bank

    g19_back = drive.Z_DRUM0 + 19 * drive.Z_PITCH + drive.DRUM_FACE / 2.0
    assert math.isclose(RIG.G19_BACK_FACE_Z, bank.G19_BACK_FACE_Z, abs_tol=1e-12)
    assert math.isclose(RIG.G19_BACK_FACE_Z, g19_back, abs_tol=1e-9)
    # User ruling (E_b): the bank's own terms come from the #743 retention
    # design, booked by name in their own stack.
    # D follows ACTUAL g19 with the bank seated on its south datum. Absolute
    # datum and accepted full-stack errors cancel from this relative setting.
    assert RIG.DRUM_BACK_ADVANCE_OPEN_TERMS == ()
    # The bank's terms at the front are booked by name in their own stack,
    # never mixed into the rig's (Codex #858, PRRT_kwDOPHDy386mUjhU), and the
    # preloaded bank carries no end play among them.
    assert RIG.DRUM_FRONT_RETREAT_OPEN_TERMS == ()
    assert all(name.startswith("MHA-DT-12 ") for name in RIG.G0_FRONT_SOUTH_STACK)
    assert not any(
        "E_b" in name or "end play" in name for name in RIG.G0_FRONT_SOUTH_STACK
    )
    for stack in (RIG.DRUM_BACK_ADVANCE_STACK, RIG.DRUM_FRONT_RETREAT_STACK):
        assert not any("E_b" in name or "#743" in name for name in stack)


def test_rig_stations_follow_a_changed_bank_datum(monkeypatch) -> None:
    import importlib
    import cylinder_bank_layout as bank

    original = RIG.__dict__.copy()
    shift = 0.5
    stations = {
        name: getattr(RIG, name)
        for name in (
            "G19_BACK_FACE_Z",
            "BACK_STOP_Z",
            "DRUM_FRONT_Z",
            "DRUM_BACK_Z",
            "FRONT_BLOCK_Z0",
            "BACK_BLOCK_Z0",
            "TORQUE_SHAFT_Z0",
            "LIFT_ROD_Z0",
            "SPRING_PAD_Z",
            "RIG_AFT_SHIFT",
        )
    }
    seats = RIG.BLOCK_SEAT_Z
    lengths = (RIG.INNER_SPAN, RIG.TORQUE_SHAFT_LEN, RIG.LIFT_ROD_LEN)
    # Reload only the pure geometry consumer; no assembly or COM operation.
    # Restore the original bindings too: assembly/spec aliases may retain
    # tuples imported before this test reloads the shared geometry module.
    try:
        with monkeypatch.context() as patch:
            patch.setattr(bank, "G19_BACK_FACE_Z", bank.G19_BACK_FACE_Z + shift)
            importlib.reload(RIG)
            for name, before in stations.items():
                assert math.isclose(
                    getattr(RIG, name), before + shift, rel_tol=0.0, abs_tol=1e-9
                ), name
            for before, after in zip(seats, RIG.BLOCK_SEAT_Z, strict=True):
                assert math.isclose(after, before + shift, rel_tol=0.0, abs_tol=1e-9)
            for before, after in zip(
                lengths,
                (RIG.INNER_SPAN, RIG.TORQUE_SHAFT_LEN, RIG.LIFT_ROD_LEN),
                strict=True,
            ):
                assert math.isclose(after, before, rel_tol=0.0, abs_tol=1e-9)
    finally:
        RIG.__dict__.clear()
        RIG.__dict__.update(original)


def test_rig_aft_shift_is_the_one_rig_to_frame_move() -> None:
    # RIG_AFT_SHIFT (derived from leaf D, user ruling P1-2) moves every rig
    # station together, so the rig-internal margins cannot move; the
    # rig-to-frame ones it touches keep their floors.
    import dt_arbor_pedestal_spec as ped
    import fr_harmonic_base_spec as base
    from build_dt_cylinder_end_disc import DISC_DIA
    from ch_connecting_rod_spec import RING_OUTER_RADIUS
    from dt_cylinder_gear_spec import ECCENTRICITY

    assert math.isclose(
        RIG.BACK_STOP_Z,
        77.75 + RIG.RIG_AFT_SHIFT + MECHANISM_Z_SHIFT,
        abs_tol=1e-12,
    )
    # The enlarged south disc shares the drum's front-end z band. Its swept
    # tips must clear by the same floor and spare as the production gate.
    assert (
        drive.ENGAGED_C2C - drive.TIP_APINION - DISC_DIA / 2.0
        >= 0.25 + RIG.RIG_MARGIN_SPARE
    )
    assert (
        drive.ENGAGED_C2C - drive.TIP_APINION - (RING_OUTER_RADIUS + ECCENTRICITY)
        >= 1.0
    )
    # The back block now shares the north pedestal foot's z band; they stand
    # apart in x.
    block_east = drive.BLOCK_X - BLOCK_EAST
    assert block_east - (drive.X_DRUM + ped.FOOT_WIDTH / 2.0) >= 19.0
    # The grip keeps opening from the crank cluster.  Nominal floor re-pinned
    # for the P1-2 rig shift (12.5 -> 12.0: the rig sits 0.776 further south),
    # for the #1038 re-pitch (12.0 -> 8.5: the drum's front end moves 5.033
    # south, g19 +5.636 north less the 6.06 drum's +10.668, so 13.877 nominal
    # reads 8.844) and for owner ruling 2026-11-29 (#3902: the seat face went
    # 2.97 rearward toward the rod, 8.5 -> 5.9, nominal 5.970); the worst case
    # gates it (RIG_MARGINS' grip crossrod row, 4.039 vs 0.25).
    assert drive._GRIP_ROD_Z[0] - seat_geometry.SEAT_FACE_Z >= 5.9
    assert (
        drive.RIG_MARGINS["grip crossrod to the crank chain wheel"][0]
        >= 0.25 + RIG.RIG_MARGIN_SPARE
    )
    # The crossrod rides on its own .XX station off the head's rear face, so the
    # rod's travel books that station's band, not half the head length's.
    import dt_pinion_arbor_geometry as arbor

    assert (
        drive.GRIP_ROD_SOUTH_TRAVEL_STACK["MHA-DT-22 cross-hole station .XX"]
        == arbor.CROSS_HOLE_STATION_BAND
    )
    assert not any("head length" in k for k in drive.GRIP_ROD_SOUTH_TRAVEL_STACK)
    # 21.06 at the 11.5 head (afe7ea283): its crown sits 0.5 further forward.
    assert drive._GRIP_HEAD_Z[0] - (drive.CRANK_ARM_Z0 + drive.ARM_THICKNESS) >= 21.0
    # The base deck's north edge still stands far past the rod's reach.
    assert base.DECK_HALF_Z - RIG.BACK_BLOCK_OUTER_Z >= 25.0


def test_crank_collar_bears_on_the_boss_and_the_end_stands_proud(monkeypatch) -> None:
    """Worst case over the collar's functional bands: the T12 plate, seated on
    the collar, keeps air to the hub rear face.  Behind it (owner ruling D1,
    2026-10-15: no washer) the collar's rear face bears on the post boss's
    south face, within its two-place print; the shaft's end play is the 16T's
    feeler gap to the boss's north face, and the shaft end stands proud of the
    16T by the spec's stack, clear of the inclined cone stack."""
    import dt_crank_pinion_spec as pinion
    import dt_crankshaft_spec as cs
    import _sprocket_seat_geometry as removable

    seat_face_fwd = drive.CRANKSHAFT_Z0 + cs.SEAT_COLLAR + min(cs.SEAT_COLLAR_BAND)
    assert removable.SEAT_FACE_Z - removable.PLATE - drive.CRANK_HUB_REAR_Z == (
        pytest.approx(drive.CRANK_HUB_SPROCKET_AIR_CONTRACT)
    )
    assert seat_face_fwd - removable.PLATE - drive.CRANK_HUB_REAR_Z > 0.0
    # (1) The collar's rear face sits on the boss's south face.
    assert drive.CRANK_COLLAR_REAR_Z == drive.CRANK_COLLAR_Z1
    assert drive.CRANK_COLLAR_REAR_Z == pytest.approx(drive.CRANKSHAFT_Z0 + cs.COLLAR_REAR)
    assert 0.0 <= drive._POST_BOSS_SOUTH - drive.CRANK_COLLAR_REAR_Z < 0.01
    assert drive.CRANK_COLLAR_BOSS_AIR == pytest.approx(cs.COLLAR_BOSS_AIR)
    # (2) The end play is the 16T's feeler gap to the boss's north face.
    assert (
        pinion.SEAT_FEELER_MM - 1e-6
        <= drive.CRANK_SHAFT_END_PLAY
        < pinion.SEAT_GAP_MAX_MM
    )
    # (3) The modelled end stands proud of the 16T inside the spec's range,
    # the stack's nominal less the collar's model air.
    least, most = cs.SHAFT_END_PROUD_RANGE
    assert 0.0 <= least <= drive.CRANK_SHAFT_END_PROUD_NOMINAL_MODEL <= most
    assert drive.CRANK_SHAFT_END_PROUD_NOMINAL_MODEL == pytest.approx(
        cs.SHAFT_END_PROUD_NOMINAL
        - drive.CRANK_COLLAR_BOSS_AIR
        - (drive.CRANK_SHAFT_END_PLAY - pinion.SEAT_FEELER_MM),
        abs=1e-6,
    )
    assert drive._PINION_NORTH == pytest.approx(
        drive.PINION_Z0 + drive.PINION_OVERALL_LENGTH
    )
    # (4) The proud end's print-worst top keeps the radial floor to every
    # stacked cone gear; T120 and T114 pass nearest.
    assert drive.CRANK_SHAFT_END_Z_MAX >= drive.CRANKSHAFT_Z0 + cs.SHAFT_LENGTH - 1e-9
    assert {"T120", "T114"} <= set(drive.CRANK_SHAFT_END_CONE_NEAREST)
    nearest = min(drive.CRANK_SHAFT_END_CONE_NEAREST.values())
    assert drive.CRANK_SHAFT_END_NORTH_NEIGHBOUR.startswith("inclined cone gear T")
    air = drive.CRANK_SHAFT_END_NORTH_AIR_WORST
    assert air == pytest.approx(
        nearest - drive.T120_POSE_RADIAL - drive.CRANK_SHAFT_END_RADIUS_MAX
    )
    assert air >= drive.T120_TIP_RADIAL_FLOOR
    # Negative control: a collar standing off the boss is refused.
    with pytest.raises(AssertionError, match="off the post boss in the layout"):
        _drive_with(monkeypatch, cs, "COLLAR_BOSS_AIR", cs.COLLAR_BOSS_AIR + 0.5)
    monkeypatch.undo()
    # Negative control: a model off the spec's proud stack is refused.
    with pytest.raises(AssertionError, match="off the spec's proud stack"):
        _drive_with(
            monkeypatch, cs, "SHAFT_END_PROUD_NOMINAL", cs.SHAFT_END_PROUD_NOMINAL + 0.5
        )


def test_chain_shift_moves_the_crank_seat_hub_and_knob_seat_together(
    monkeypatch,
) -> None:
    """Owner ruling 2026-11-29 (#3902, operation video 2:07/3:35): the chain
    plane went .117 rearward on both shafts; the crank's spigot shortened into
    the boss and its hub grew .99 -> 1.10 to keep the wheel on its pins."""
    import build_pd_paper_drive_assembly as paper
    import dt_crank_hub_geometry as hub
    import dt_crankshaft_spec as cs
    import pd_transgear_drive_collar_spec as collar
    import _sprocket_seat_geometry as removable

    crank_seat = drive.CRANKSHAFT_Z0 + cs.SEAT_COLLAR
    # The knob side's seat is the MHA-PD-22 drive collar's fitted front face,
    # its fitted length (the REF .243 faced to fit; the model leaves 0.0169
    # air at its front) in front of the knob shaft's pinion front face.
    knob_seat = paper.KNOB_COLLAR_SEAT_Z
    assert crank_seat == pytest.approx(-151.33)
    assert knob_seat == pytest.approx(crank_seat)
    assert paper.KNOB_SHAFT_Z0 - paper.KNOB_COLLAR_FITTED_LENGTH == pytest.approx(knob_seat)
    assert (
        collar.LENGTH_FITTED_MIN <= paper.KNOB_COLLAR_FITTED_LENGTH <= collar.LENGTH_FITTED_MAX
    )
    assert paper.CHAIN_MID_Z == pytest.approx(crank_seat - removable.PLATE / 2.0)
    # The spigot runs from the seat face to the boss's south face (owner
    # ruling D1: no washer).
    assert drive.CRANK_COLLAR_Z1 == pytest.approx(drive._POST_BOSS_SOUTH, abs=0.0254)
    spigot = next(band for band in drive.CRANK_COLUMN_BANDS if band[3] == "crank seat spigot")
    assert spigot[:3] == pytest.approx((crank_seat, drive.CRANK_COLLAR_Z1, cs.SPIGOT_DIA))
    assert drive.CRANK_HUB_REAR_Z == pytest.approx(-183.0 + 1.10 * 25.4)
    assert drive.CHAIN_SPIGOT_AXIAL_AIR_WORST > 0.0
    # Negative control: the 2026-09-30 seat, 2.97 forward, drives the chain
    # into the longer hub's relief shoulder; the builder's own gate refuses it.
    with pytest.raises(AssertionError, match="relief shoulder air"):
        _drive_with(monkeypatch, removable, "SEAT_FACE_Z", removable.SEAT_FACE_Z - 2.97)
    monkeypatch.undo()
    # Negative control: a seat a hair rearward clears every air but leaves the
    # crankshaft's SeatCollar datum.
    with pytest.raises(AssertionError, match="SeatCollar datum"):
        _drive_with(monkeypatch, removable, "SEAT_FACE_Z", removable.SEAT_FACE_Z + 0.1)
    monkeypatch.undo()
    # Negative control: a hub 1.0 longer leaves the floated chain no air at
    # the relief shoulder; the builder's own gate refuses it before the
    # offline stacks.
    with pytest.raises(AssertionError, match="relief shoulder air"):
        _drive_with(monkeypatch, hub, "HUB_LENGTH", hub.HUB_LENGTH + 1.0)
    monkeypatch.undo()
    # Negative control: the hub/sprocket air off its 0.930 contract.
    from test_dt_drive_train_assembly_stack import _crank_hub_and_sprocket_seat

    monkeypatch.setattr(drive, "CRANK_HUB_SPROCKET_AIR", drive.CRANK_HUB_SPROCKET_AIR + 0.1)
    with pytest.raises(AssertionError, match="contracted"):
        _crank_hub_and_sprocket_seat(drive)


def _follower_stations() -> tuple[list[float], list[float]]:
    """Follower-pin stations from each collar's front face, at every vertex."""
    import itertools

    # c is the front collar's gap to the front block's inner face: 0 with the
    # rod hard south, up to the first north stop (back collar on the back
    # block, else the hub on the front block).  The back collar is set on its
    # leaf at c_set with the cluster hard back, its back face any leaf of its
    # range off the block and the pin on the strap's mid-plane t/2 inside it;
    # the strap then moves forward by g_b and the rod north by c - c_set.
    # The pinned cluster splits its end play P between the block gaps, so the
    # extremes are all of it at one block or the other (option E-a).
    front, back = [], []
    splits = [(p, 0.0) for p in (_P_MIN, _P_MAX)] + [(0.0, p) for p in (_P_MIN, _P_MAX)]
    for (g_f, g_b), t, c_set, end in itertools.product(
        splits,
        _strap_t_band(),
        _FEELER_BAND,
        (0, 1),
    ):
        gap = _back_collar_gap(end)
        # Owner ruling 2026-11-24 (C7): "Yes: ranges, longer flats, no leaf
        # miking.": the collar's own floor is the rod's end play.
        assert gap + _FEELER_BAND[0] >= RIG.LIFT_ROD_END_PLAY_MIN - 1e-9, end
        c_max = c_set + min(_hub_gap(), gap)
        set_station = dt_pinion_cam_geometry.CAM_LEN + gap - t / 2.0
        for c in (0.0, c_max):
            front.append(g_f + t / 2.0 - c)
            back.append(set_station - g_b - (c - c_set))
    return front, back


def test_follower_pins_stay_on_their_collars_at_the_worst_stack() -> None:
    front, back = _follower_stations()
    assert math.isclose(drive.CAM_PIN_STATION[0], drive.STRAP_T / 2.0)
    for stations in (front, back):
        assert min(stations) >= 1.0, stations
        assert max(stations) <= dt_pinion_cam_geometry.CAM_LEN - 1.0, stations
    # User ruling P1-1, owner ruling C7: on its range the back collar's gap
    # (the rod's north float) is at most .040 + .0005, and both pins keep
    # collar on either side (the by-eye set it replaced left 1.90 and 2.75;
    # #290's .XX strap band set the rest; 3.077 / 3.934 before C7's ranges).
    assert math.isclose(min(front), 2.896, abs_tol=5e-3)
    assert math.isclose(min(back), 3.780, abs_tol=5e-3)
    assert math.isclose(max(back), dt_pinion_cam_geometry.CAM_LEN - 2.896, abs_tol=5e-3)
    assert min(back) >= min(front)
    # North float at the widest setting: the back collar lands first.
    assert _back_collar_gap(1) < _hub_gap() - RIG.HUB_STOP_MARGIN
    # The model's back collar sits on its leaf, its pin BACK_CAM_PIN_STATION
    # into it at the nominal strap, and the collar lands on the block only as
    # the rod's north stop.
    assert math.isclose(
        drive.BLOCK_BACK_Z0 - (drive.CAM_Z0[1] + dt_pinion_cam_geometry.CAM_LEN),
        RIG.BACK_COLLAR_LEAF_F,
        abs_tol=1e-9,
    )
    assert drive.CAM_PIN_STATION[1] == RIG.BACK_CAM_PIN_STATION
    assert math.isclose(
        RIG.BACK_CAM_PIN_STATION,
        dt_pinion_cam_geometry.CAM_LEN + RIG.BACK_COLLAR_LEAF_F - drive.STRAP_T / 2.0,
        abs_tol=1e-9,
    )
    assert RIG.BACK_COLLAR_GAP == pytest.approx(
        (RIG.LARGE_LEAF_RANGE[0] - _LEAF_TOL, RIG.LARGE_LEAF_RANGE[1] + _LEAF_TOL),
        abs=1e-9,
    )
    assert RIG.LARGE_LEAF_RANGE[0] <= RIG.BACK_COLLAR_LEAF_F <= RIG.LARGE_LEAF_RANGE[1]
    assert RIG.LIFT_ROD_END_PLAY_MIN == pytest.approx(
        RIG.FRONT_CAM_GAP[0] + RIG.BACK_COLLAR_GAP[0]
    )
    assert RIG.LIFT_ROD_END_PLAY_MIN > 0.0
    assert not hasattr(RIG, "BACK_COLLAR_MIN_GAP")
    # The model front collar is flush with the strap's outer face, one feeler
    # off the block.
    assert math.isclose(
        drive.CAM_Z0[0] - (drive.BLOCK_FRONT_Z0 + drive.BLOCK_DEPTH),
        RIG.FRONT_BLOCK_FEELER,
        abs_tol=1e-9,
    )


# MHA-DT-17's and MHA-DT-19's body lengths carry the title-block .XX band
# (Main 2026-09-24: keep it loose; #290: the stacks read it, so .XX).  Both are
# set back-flush at fit-up, so the band lands at their front ends; the
# back-end envelope below still takes the whole band at the back as well, so
# either reference is covered.
_ROD_LEN_BAND = RIG.LENGTH_BAND


def _stack_vertices():
    """Every vertex of the fitted stack: (front block inner and outer faces,
    back strap thickness).

    Measured from the back block's outer face, where the shaft and rod are set
    flush: the back block's depth in its .XX band (Codex #854 P1), both straps
    and the drum in their .X bands, and the drum shim and the front-block gap
    over their ranges (owner ruling C7; Codex #837 P1) move the front block's
    inner face; its own .XX depth moves its outer face.  The back strap's own
    thickness also sets the back collar's gap, so it is carried separately.
    """
    import itertools

    t_lo, t_hi = _strap_t_band()
    d_block = (-RIG.BLOCK_DEPTH_BAND, RIG.BLOCK_DEPTH_BAND)
    inner_nominal = RIG.FRONT_BLOCK_Z0 + RIG.BLOCK_DEPTH
    d_shim = tuple(end - RIG.DRUM_END_SHIM for end in RIG.DRUM_END_GAP)
    for t_f, t_b, d_drum, d_air, d_feel, d_back, d_front in itertools.product(
        (t_lo, t_hi),
        (t_lo, t_hi),
        (-RIG.DRUM_LEN_BAND, RIG.DRUM_LEN_BAND),
        d_shim,
        tuple(end - RIG.FRONT_BLOCK_FEELER for end in RIG.FRONT_BLOCK_GAP),
        d_block,
        d_block,
    ):
        growth = (t_f - drive.STRAP_T) + (t_b - drive.STRAP_T) + d_drum + d_air + d_feel
        inner = inner_nominal - growth - d_back
        yield inner, inner - (RIG.BLOCK_DEPTH + d_front), t_b


def test_worst_stack_sizes_the_torque_shaft_and_the_lift_rod() -> None:
    # Codex #837 P1: the back-flush shaft and rod are fixed .X lengths, while
    # the front block swings with both straps, the drum and the feeler, plus
    # each block's .XX depth band (Codex #854 P1).  At the longest stack the
    # shortest shaft must still bear 9.5 of the block, and the shortest rod
    # must stand the lever hub's bore plus the back collar's largest gap (and a
    # margin) proud, so the hub never becomes the rod's north stop.  Before
    # this, the 182.0 shaft bore 7.0 and the 192.0 rod stood 6.75 proud,
    # 1.25 short of even bottoming in the 8-deep bore; the 184.5 / 195.9 that
    # followed left out the blocks' own depth band (8.99 of bearing).
    from _printed_tolerance import printed_deviations
    from dt_pinion_lever_geometry import BORE_DEPTH, BORE_DEPTH_PLACES, UNIT

    assert not hasattr(RIG, "STACK_BAND")  # the stacks name every term
    # #1038 re-pitch: both grow by the 6.06 drum's .42 in (7.29 / 7.73 before).
    assert (RIG.TORQUE_SHAFT_LEN, RIG.LIFT_ROD_LEN) == pytest.approx(
        (7.71 * 25.4, 8.15 * 25.4)
    )
    assert RIG.BACK_COLLAR_GAP[1] == pytest.approx(RIG.LARGE_LEAF_RANGE[1] + _LEAF_TOL)
    bearing_min = math.inf
    hub_margin_min = math.inf
    nominal_inner = RIG.FRONT_BLOCK_Z0 + RIG.BLOCK_DEPTH
    # The sweep's longest stack is the named-term budget's growth, term for
    # term: everything in it but the nominal and the shaft's own length and
    # flush setting.
    shaft_own = ("nominal", "MHA-DT-19 shaft length", "MHA-DT-19 rear end flush")
    growth = -sum(
        value
        for name, value in RIG.TORQUE_SHAFT_BEARING_STACK.items()
        if not name.startswith(shaft_own)
    )
    assert math.isclose(
        max(nominal_inner - inner for inner, _o, _t in _stack_vertices()),
        growth,
        abs_tol=1e-9,
    )
    flush = (-RIG.FLUSH_SET_ERROR, RIG.FLUSH_SET_ERROR)  # rear end past the face
    # The lever's printed bore-depth corners: the deepest seats the hub nearest
    # the front block (Codjiflo on #2106).
    bores = tuple(
        BORE_DEPTH + dev
        for dev in printed_deviations(BORE_DEPTH, BORE_DEPTH_PLACES, unit=UNIT)
    )
    for inner, outer, t_b in _stack_vertices():
        for dl in (-_ROD_LEN_BAND, _ROD_LEN_BAND):
            for f in flush:
                shaft_front = RIG.BACK_BLOCK_OUTER_Z + f - (RIG.TORQUE_SHAFT_LEN + dl)
                bearing = inner - max(shaft_front, outer)
                bearing_min = min(bearing_min, bearing)
            rod_front = RIG.BACK_BLOCK_OUTER_Z - (RIG.LIFT_ROD_LEN + dl)
            for bore in bores:
                hub_gap = outer - (rod_front + bore)
                for end in (0, 1):
                    margin = hub_gap - _back_collar_gap(end)
                    hub_margin_min = min(hub_margin_min, margin)
    assert bearing_min >= RIG.FRONT_BLOCK_MIN_BEARING + RIG.BLOCK_BEARING_MARGIN - 1e-9
    # The sweep's minimum is the layout's named-term budget, term for term.
    assert math.isclose(
        bearing_min, sum(RIG.TORQUE_SHAFT_BEARING_STACK.values()), abs_tol=1e-9
    )
    assert math.isclose(bearing_min, 10.008, abs_tol=5e-3)  # flush ±.005 (R23); 10.035 at ±.003, 10.114 before C7's ranges
    assert hub_margin_min >= RIG.HUB_STOP_MARGIN - 1e-9
    assert math.isclose(
        hub_margin_min,
        sum(RIG.LIFT_ROD_SEAT_STACK.values())
        - RIG.LEVER_SEAT_MIN
        + RIG.HUB_STOP_MARGIN,
        abs_tol=1e-9,
    )
    # The rod is sized by the seat (#290: the .XX length band left the lever's
    # air to the shaft far more than it needs), to the .01 in above it; the
    # seat's planning spare went with the owner's ranges (C7).
    assert math.isclose(hub_margin_min, 0.470, abs_tol=5e-3)  # 0.576 before C7
    assert (
        sum(RIG.lift_rod_seat_stack(RIG.LIFT_ROD_LEN - 0.254).values())
        < RIG.LEVER_SEAT_MIN
    )


def test_lever_station_clears_at_both_rod_extremes() -> None:
    # The lever rides the rod's front end, so its throw plane moves with the
    # rod's length band and float (north to the back collar's largest gap,
    # south to the front collar's widest feeler) and its own printed bands.
    # The torque shaft's front end moves south with its own band, the pinned
    # cluster's end play and its flush set (P2-3).  The rig sizes MHA-DT-17 so
    # the plane clears that front end, and the assembly logs the same row.
    north = RIG.LEVER_NORTH_TRAVEL_STACK
    assert north["MHA-DT-17 floated north to the back collar"] == RIG.BACK_COLLAR_GAP[1]
    shaft = RIG.SHAFT_FRONT_SOUTH_TRAVEL_STACK
    assert math.isclose(
        sum(shaft.values()), _ROD_LEN_BAND + _P_MAX + RIG.FLUSH_SET_ERROR
    )
    air = (drive.PIVOT_SHAFT_Z0 - sum(shaft.values())) - (
        drive._LEV_Z[1] + sum(north.values())
    )
    assert math.isclose(air, RIG.LEVER_TO_SHAFT_FRONT_WORST, abs_tol=1e-9)
    row = drive.RIG_MARGINS["lever throw plane to the torque shaft's front end"]
    assert math.isclose(row[0], air, abs_tol=1e-9)
    assert air >= RIG.LEVER_THROW_MIN_AIR + RIG.RIG_MARGIN_SPARE - 1e-9
    assert math.isclose(air, 2.261, abs_tol=5e-3)  # flush ±.005 (R23); 2.288 at ±.003, 2.469 before C7's ranges
    south = sum(RIG.LEVER_SOUTH_TRAVEL_STACK.values())
    assert drive._LEV_Z[0] - south >= drive._GRIP_HEAD_Z[1] + 0.25
    hub_lo = drive.LEVER_Z - drive.LEVER_HUB_LEN / 2.0 - drive.LEVER_CAP_SAG
    assert hub_lo - south >= drive._GRIP_ROD_Z[1] + 0.25


def test_lift_rod_length_band_clears_past_the_back_block() -> None:
    import dt_arbor_pedestal_spec as ped
    import fr_harmonic_base_spec as base
    import pinion_rig_layout as rig
    from dt_pinion_lift_rod_spec import CAP_SAG, ROD_DIA
    from fr_rocker_arm_support_spec import SUPPORT_HALF_MACHINE_Z, SUPPORT_WORLD_Z

    rod_r = ROD_DIA / 2.0
    # Longest rod, floated hard north: the back collar is its north stop,
    # never the hub (test_worst_stack_sizes_the_torque_shaft_and_the_lift_rod),
    # so the body ends the band plus the collar's largest gap past the block.
    # The SR crown stands CAP_SAG beyond that (Codex #855 P2), and the envelope
    # runs to the crown's apex.
    body_end = rig.BACK_BLOCK_OUTER_Z + _ROD_LEN_BAND + rig.BACK_COLLAR_GAP[1]
    assert math.isclose(body_end - rig.BACK_BLOCK_OUTER_Z, 1.283, abs_tol=5e-3)
    reach = body_end + CAP_SAG
    assert math.isclose(reach - rig.BACK_BLOCK_OUTER_Z, 2.472, abs_tol=5e-3)
    band = (rig.BACK_BLOCK_OUTER_Z, reach + 0.25)
    # Occupants of that z band near the rod axis (drive_train + frame):
    # the north arbor pedestal stands on the drum axis, well west of the rod.
    ped_z = drive.ARBOR_PED_NORTH_Z_BAND
    assert ped_z[0] < band[1] and ped_z[1] > band[0]  # it IS in the band
    assert (drive.LIFT_X - rod_r) - (drive.X_DRUM + ped.FOOT_WIDTH / 2.0) >= 25.0
    # The rocker-arm support ends short of the back block's outer face.
    assert SUPPORT_WORLD_Z + SUPPORT_HALF_MACHINE_Z < band[0]
    # The base deck lies under the rod; its north edge is far past the reach.
    assert drive.LIFT_Y - rod_r - drive.Y_BASE_TOP >= 5.0
    assert base.DECK_HALF_Z - band[1] >= 25.0
    # Nothing else in the pinion rig runs past the back block's outer face.
    assert math.isclose(
        drive.PIVOT_SHAFT_Z0 + rig.TORQUE_SHAFT_LEN,
        rig.BACK_BLOCK_OUTER_Z,
        abs_tol=1e-9,
    )


def test_pinned_torque_shaft_bears_the_back_block_at_the_worst_stack() -> None:
    # Option E-a (Main, Codex #858): pinned to the straps, the shaft rides the
    # cluster's end play.  Drilled flush with the back block's outer face with
    # the cluster at the back stop, it retreats up to P_MAX into that block
    # when the cluster runs forward to the front block, and the shallowest
    # accepted block is its printed depth less the .XX row.  It must still bear
    # the 1.5 D floor the front block keeps (drawing-guidelines.md rule 18 (thread engagement)).  The retired check read
    # the nominal depth only (10.25 - 0.35 = 9.90); at the printed worst case
    # the U28 block bore 9.39.  Main (#858, ruling 2): the flush setting it is
    # drilled at carries its own error, printed on MHA-DT-00's SHAFT DRILL SET.
    from _printed_tolerance import printed_band_mm
    from dt_pinion_pivot_block_geometry import BLOCK_DEPTH_PLACES, UNIT

    shallowest = drive.BLOCK_DEPTH - printed_band_mm(BLOCK_DEPTH_PLACES, unit=UNIT)
    bearing = shallowest - _P_MAX - RIG.FLUSH_SET_ERROR
    # Main (#858): a real margin, >= 0.5 over the floor, from geometry (the
    # .44 block), with every band kept; the 10.5 block left 0.04.
    assert bearing >= 9.5 + 0.5 - 1e-9, bearing
    assert RIG.BLOCK_BEARING_MARGIN == 0.5
    assert RIG.BACK_BLOCK_MIN_BEARING == RIG.FRONT_BLOCK_MIN_BEARING == 9.5
    # The layout's named-term stack is this sweep, term for term.
    assert math.isclose(
        sum(RIG.TORQUE_SHAFT_BACK_BEARING_STACK.values()), bearing, abs_tol=1e-9
    )
    assert math.isclose(bearing, 10.274, abs_tol=5e-3)  # flush ±.005 (R23); 10.301 at ±.003, 10.455 before C7's ranges
    # The drilling station: the shaft's back end flush with that outer face.
    assert math.isclose(
        drive.PIVOT_SHAFT_Z0 + RIG.TORQUE_SHAFT_LEN,
        RIG.BACK_BLOCK_OUTER_Z,
        abs_tol=1e-9,
    )


def test_torque_shaft_length_band_clears_both_ends() -> None:
    # MHA-DT-19 at the title-block .XX band (U27, #290), set back-flush: at the
    # shortest stack (both blocks thin, Codex #854 P1) the longest shaft's
    # body end stands 2.31 proud of the front block, and its SR crown beyond
    # that (Codex #837 P1).
    import dt_arbor_pedestal_spec as ped
    import dt_pinion_lever_geometry as lever
    import pinion_rig_layout as rig
    from dt_pinion_pivot_shaft_spec import CAP_SAG, SHAFT_DIA
    from fr_rocker_arm_support_spec import SUPPORT_HALF_MACHINE_Z, SUPPORT_WORLD_Z

    front_end = rig.BACK_BLOCK_OUTER_Z - rig.TORQUE_SHAFT_LEN - _ROD_LEN_BAND
    # The shortest stack mirrors the named-term long stack of the front
    # block's OUTER face (both blocks' depths, both straps, the drum: the lift
    # rod's budget less its nominal and the rod's own band), since every
    # nominal in it prints exactly, except the two gaps, whose owner ranges
    # (C7) sit unevenly about the model's leaves: those close by their
    # narrow side.
    gaps = ("MHA-DT-00 front block gap", "MHA-DT-19 drum end gap")
    shrink = (
        -sum(
            value
            for name, value in rig.LIFT_ROD_SEAT_STACK.items()
            if not name.startswith(("nominal", "MHA-DT-17", *gaps))
        )
        + (rig.FRONT_BLOCK_FEELER - rig.FRONT_BLOCK_GAP[0])
        + (rig.DRUM_END_SHIM - rig.DRUM_END_GAP[0])
    )
    shortest_outer = rig.FRONT_BLOCK_Z0 + shrink
    proud = shortest_outer - front_end
    assert math.isclose(proud, 2.311, abs_tol=5e-3)  # 2.283 before C7's ranges
    assert math.isclose(proud + CAP_SAG, 3.581, abs_tol=5e-3)
    assert math.isclose(
        max(outer for _i, outer, _t in _stack_vertices()), shortest_outer, abs_tol=1e-9
    )
    # Option E-a: pinned to the straps, the shaft rides the cluster's end play
    # from its back-flush drilling station to the front stop.
    assert math.isclose(proud + _P_MAX, 2.832, abs_tol=5e-3)  # 2.650 before C7
    assert math.isclose(proud + _P_MAX + CAP_SAG, 4.102, abs_tol=5e-3)
    # Its back end then sits P_MAX inside the back block, bearing
    # test_pinned_torque_shaft_bears_the_back_block_at_the_worst_stack.
    # South of the front block nothing stands on the shaft's axis at any z.
    # The nearest body is the MHA-DT-16 lever on the lift rod: its hub keeps
    # 8.97 radial clearance, and its arm points away from the shaft over the
    # whole throw.  (BDT's lever-plane gate compares z only, as a proxy.)
    shaft_r = SHAFT_DIA / 2.0
    rel = (drive.PIVOT_X - drive.LIFT_X, drive.PIVOT_Y - drive.LIFT_Y)
    hub_clear = math.hypot(*rel) - lever.HUB_OD / 2.0 - shaft_r
    assert math.isclose(hub_clear, 8.974, abs_tol=5e-3)
    arm_r = drive.LEVER_ROD_DIA / 2.0
    steps = 200
    for k in range(steps + 1):
        t = math.radians(
            drive.LEVER_TILT_DEG + drive.CAM_ENGAGE_ROTATION_DEG * k / steps
        )
        u = (-math.sin(t), math.cos(t))
        foot = min(max(rel[0] * u[0] + rel[1] * u[1], 0.0), drive.LEVER_LEN)
        gap = math.hypot(rel[0] - foot * u[0], rel[1] - foot * u[1])
        assert gap - arm_r - shaft_r >= 5.0, (k, gap)
    # The shortest shaft's bearing in the longest stack is swept in
    # test_worst_stack_sizes_the_torque_shaft_and_the_lift_rod.
    # Past the back block (the same band pushed north) nothing stands on the
    # shaft's axis: the north pedestal is well west, the rocker support ends
    # short of the block face, and the base deck lies under the shaft.
    assert (drive.PIVOT_X - shaft_r) - (drive.X_DRUM + ped.FOOT_WIDTH / 2.0) >= 25.0
    assert SUPPORT_WORLD_Z + SUPPORT_HALF_MACHINE_Z < rig.BACK_BLOCK_OUTER_Z
    assert drive.PIVOT_Y - shaft_r - drive.Y_BASE_TOP >= 5.0


def test_short_lift_rod_keeps_its_back_collar_and_bearing() -> None:
    import pinion_rig_layout as rig

    # Shortest rod, hard south (front collar on the front block, set at the
    # widest feeler): the back end's retreat from the back block's outer face.
    rod_end = rig.BACK_BLOCK_OUTER_Z - _ROD_LEN_BAND - (rig.FRONT_BLOCK_FEELER + 0.10)
    collar_back = drive.CAM_Z0[1] + dt_pinion_cam_geometry.CAM_LEN - (rig.FRONT_BLOCK_FEELER + 0.10)
    assert rod_end - collar_back >= 1.0
    # The rod still bears across most of the back block's bore.
    assert rod_end - drive.BLOCK_BACK_Z0 >= 2.0 / 3.0 * drive.BLOCK_DEPTH


# The cam's #2-56 set screw is tapped radially on its heavy side. Its station
# comes from the cam geometry; the follower pins' axial bands overlap it.
# The hole stays clear of the follower because it sits round the far side
# of the cam, not because of the axial offset. Sweep the whole engage throw
# with the strap swing, plus over-travel.
_CAM_OVERTRAVEL_DEG = 10.0
_HOLE_CONTACT_MARGIN_DEG = 45.0


def _hole_to_contact_deg(rotation_deg: float, swing: float) -> float:
    """Angle at the cam centre between the tapped hole and the follower contact."""
    import dt_pinion_cam_geometry as cam

    a = math.radians(rotation_deg)
    hole = (math.sin(a), -math.cos(a))  # heavy side: along the eccentricity
    centre = (drive.LIFT_X + cam.ECC * hole[0], drive.LIFT_Y + cam.ECC * hole[1])
    cs, sn = math.cos(swing), math.sin(swing)
    px, py = drive._FPIN_C[0] - drive.PIVOT_X, drive._FPIN_C[1] - drive.PIVOT_Y
    pin = (drive.PIVOT_X + px * cs - py * sn, drive.PIVOT_Y + px * sn + py * cs)
    nx, ny = drive._SPR_N
    n = (nx * cs - ny * sn, nx * sn + ny * cs)
    n_len = math.hypot(*n)
    n = (n[0] / n_len, n[1] / n_len)
    r = (pin[0] - centre[0], pin[1] - centre[1])
    t = r[0] * n[0] + r[1] * n[1]
    foot = (r[0] - t * n[0], r[1] - t * n[1])  # centre -> nearest pin-axis point
    foot_len = math.hypot(*foot)
    cos_gap = (hole[0] * foot[0] + hole[1] * foot[1]) / foot_len
    return math.degrees(math.acos(max(-1.0, min(1.0, cos_gap))))


def test_cam_set_screw_hole_stays_clear_of_the_follower() -> None:
    import dt_pinion_cam_geometry as cam

    # The axial bands DO overlap, so the angular gap is what keeps them apart.
    hole_band = (
        cam.SET_SCREW_Z - cam.SET_SCREW_MAJOR_DIA / 2.0,
        cam.SET_SCREW_Z + cam.SET_SCREW_MAJOR_DIA / 2.0,
    )
    for stations in _follower_stations():
        pin_band = (
            min(stations) - drive.FPIN_DIA / 2.0,
            max(stations) + drive.FPIN_DIA / 2.0,
        )
        assert pin_band[0] < hole_band[1] and pin_band[1] > hole_band[0]
    # Use the whole thread mouth, not the smaller pilot drill, for contact air.
    half = math.degrees(math.asin(cam.SET_SCREW_MAJOR_DIA / cam.CAM_OD))
    end = drive.CAM_ENGAGE_ROTATION_DEG - _CAM_OVERTRAVEL_DEG
    gaps = [
        _hole_to_contact_deg(end * i / 120, drive._PHI_ENG * j / 20)
        for i in range(121)
        for j in range(21)
    ]
    assert min(gaps) - half >= _HOLE_CONTACT_MARGIN_DEG, min(gaps)
    # The exact engage pose must keep the same physical angular air floor.
    engaged = _hole_to_contact_deg(drive.CAM_ENGAGE_ROTATION_DEG, drive._PHI_ENG)
    assert engaged - half >= _HOLE_CONTACT_MARGIN_DEG


def test_set_pin_holes_sit_at_the_physical_back_stop_straps() -> None:
    # Option E-a: MHA-DT-19's holes are match-drilled through the MHA-DT-14 cross
    # holes with the shaft back-flush and the cluster at the back stop.  Codex
    # #858 P1: the released part is the manufactured shaft, so its holes sit
    # under the HARDWARE strap mid-planes (back strap hard on the back block,
    # drum and front strap closed up behind it).  Codex #854/#858 P1 (Main):
    # that fit-up stack is also the saved pose, so both strap cross holes
    # share an axis with the shaft's holes in the assembly.
    import pinion_rig_layout as rig
    from dt_pinion_pivot_shaft_spec import (
        PIN_HOLE_BAND,
        PIN_HOLE_DIA,
        PIN_HOLE_Z,
        SHAFT_LEN,
    )

    t = drive.STRAP_T
    from_back = [SHAFT_LEN - z for z in PIN_HOLE_Z]  # (front, back)
    physical_back = drive.BLOCK_DEPTH + t / 2.0
    # Main (#858, ruling 3): drilled with the feeler as a shim at the drum's
    # front end, so the front strap stands the shim off the drum.
    physical_front = physical_back + t + rig.DRUM_LEN + rig.DRUM_END_SHIM
    assert math.isclose(from_back[1], physical_back, abs_tol=1e-9)
    assert math.isclose(from_back[1], 15.748, abs_tol=5e-3)
    assert math.isclose(from_back[0], physical_front, abs_tol=1e-9)
    # Against the pose: both strap mid-planes are the holes' stations.
    model_mid = [(o + i) / 2.0 for o, i in zip(rig.STRAP_Z_OUTER, rig.STRAP_Z_INNER)]
    world = [rig.TORQUE_SHAFT_Z0 + z for z in PIN_HOLE_Z]
    for hole, mid in zip(world, model_mid, strict=True):
        assert math.isclose(hole, mid, abs_tol=1e-9)
    # Each hole stays inside its strap's thickness at its band's maximum.
    hole_max = PIN_HOLE_DIA + PIN_HOLE_BAND[0]
    assert hole_max / 2.0 < t / 2.0
    # Both holes stay well inside the body, clear of the crown roots.
    assert min(PIN_HOLE_Z) >= 10.0
    assert max(PIN_HOLE_Z) <= SHAFT_LEN - 10.0


def test_set_pin_never_stands_proud_and_keeps_its_webs() -> None:
    # Option E-a: the pin's west end faces the MHA-DT-23 cam collar, whose air
    # to the strap foot is 0.38 at the printed worst case.  The longest pin
    # (B18.8.2 length +/-0.010 in) fits inside the narrowest strap foot (the
    # .XX end-cap radius at its minimum), so driven flush-or-below on the west
    # edge it is buried on the east edge too: it can never eat that air.
    import dt_vn_pinion_strap_pin_spec as pin

    assert pin.PIN_STANDARD == "ASME B18.8.2"
    assert (pin.PIN_DIA, pin.PIN_LEN) == (25.4 / 16.0, 25.4 / 2.0)
    # B18.8.2's recommended 1/16 hole is 0.062-0.065 in.
    assert 0.062 * 25.4 <= pin.HOLE_DIA
    assert pin.HOLE_MAX <= 0.065 * 25.4
    assert math.isclose(pin.PIN_CENTRED_SUB_FLUSH, 1.016, abs_tol=1e-9)
    # R7.5 prints .30 (7.62), less the .XX row (#290).
    assert math.isclose(pin.STRAP_FOOT_MIN_WIDTH, 2.0 * (0.290 * 25.4))
    assert pin.PIN_LEN + pin.PIN_LEN_BAND <= pin.STRAP_FOOT_MIN_WIDTH
    assert pin.PIN_BURIED_MARGIN >= 0.4
    # The drive's printed acceptance (Codex #858, PRRT_kwDOPHDy386mV2GL):
    # each end 0 to PIN_SUB_FLUSH_MAX below its strap edge.  The 0 is what
    # PIN_BURIED_MARGIN relies on; every foot/pin pair fits the window (the
    # longest pin in the narrowest foot shares PIN_BURIED_MARGIN, the
    # shortest in the widest PIN_DRIVE_SHARE_MAX); at the limit the far wall
    # still grips a pin diameter.
    # The inch sheet prints the maximum rounded down, never past it (#290).
    from dt_drive_train_assembly_sheet import inch_max_text

    step_line = FITUP.SHAFT_DRILL_STEP.split("\n")[-1]
    assert step_line == (
        f"DRIVE {FITUP.STRAP_PIN_NUMBER} PINS, BOTH ENDS 0 TO "
        f"{inch_max_text(pin.PIN_SUB_FLUSH_MAX, 3)} BELOW THE "
        f"{_config.parts('dt-pinion-bracket')['number']} EDGES."
    )
    printed = float(inch_max_text(pin.PIN_SUB_FLUSH_MAX, 3)) * 25.4
    assert pin.PIN_SUB_FLUSH_MAX - 0.0254 < printed <= pin.PIN_SUB_FLUSH_MAX
    assert pin.PIN_SUB_FLUSH_MAX == pytest.approx(2.8)
    assert 0.0 <= pin.PIN_BURIED_MARGIN <= 2.0 * pin.PIN_SUB_FLUSH_MAX
    assert pin.PIN_DRIVE_SHARE_MAX <= 2.0 * pin.PIN_SUB_FLUSH_MAX
    assert pin.PIN_WALL_ENGAGEMENT_WORST >= pin.PIN_DIA
    # One 0.1 step deeper would leave the far wall under a pin diameter.
    deeper = pin.PIN_SUB_FLUSH_MAX + 0.1
    assert (
        pin.PIN_LEN - pin.PIN_LEN_BAND - deeper - pin.PIVOT_BORE_MAX
    ) / 2.0 < pin.PIN_DIA
    # The bore allowance is MHA-DT-14's own printed band.
    import dt_pinion_bracket_spec

    assert pin.PIVOT_BORE_MAX == pytest.approx(
        dt_pinion_bracket_spec.PIVOT_BORE + dt_pinion_bracket_spec.PIVOT_BORE_BAND[0]
    )
    # Engagement in each strap wall past the pivot bore.
    assert pin.PIN_LEN / 2.0 - drive.STRAP_PIVOT_BORE / 2.0 >= 3.0
    # U27 webs: strap faces and follower seat at the .080 target (the far
    # strap face against the .XX-printed station, Codex #858 P2); the shaft
    # ligament at the implied zero's .XX offset (#290: .X is kept for features
    # no check reads) clears the .080 target, and a 0.25 V-block set-up too.
    assert math.isclose(pin.STRAP_FACE_WEB_WORST, 3.189, abs_tol=5e-4)
    assert pin.STRAP_FACE_WEB_WORST >= WALL_TARGET_MM
    assert pin.FOLLOWER_SEAT_LIGAMENT >= WALL_TARGET_MM
    assert math.isclose(pin.SHAFT_LIGAMENT_WORST, 2.085, abs_tol=5e-4)
    assert pin.SHAFT_LIGAMENT_WORST >= WALL_TARGET_MM
    assert pin.SHAFT_LIGAMENT_FLOOR == WALL_FLOOR_MM
    assert math.isclose(pin.SHAFT_LIGAMENT_QUARTER, 2.089, abs_tol=5e-4)
    # Where the 2.085 comes from (Codex #858, PRRT_kwDOPHDy386mTvki).  The
    # centred wall is (min shaft 6.32968 - max hole 1.651) / 2 = 2.339.  The
    # hole's centre sits on the pivot-axis line MHA-DT-14's flank view draws
    # (an implied zero, #1007 r1; Codex P1 on #1663), so it can run off the
    # shaft axis by the implied zero's grade (.XX, .010).
    shaft_min = pin.PIVOT_SHAFT_DIA + _fit_shaft_h.SHAFT_H[1]
    assert math.isclose(shaft_min, 6.32968, abs_tol=1e-9)
    assert math.isclose(pin.SHAFT_LIGAMENT_CENTRED, (6.32968 - 1.651) / 2.0)
    places = pin.IMPLIED_ZERO_PLACES
    assert places == 2
    offset = printed_band_mm(places, unit="in")
    assert math.isclose(offset, 0.254, abs_tol=1e-9)
    assert math.isclose(
        pin.SHAFT_LIGAMENT_WORST, pin.SHAFT_LIGAMENT_CENTRED - offset, abs_tol=1e-9
    )


def test_mha145_strap_pins_sit_in_both_strap_cross_holes() -> None:
    # Codex #858 P2: the two E-a set pins are components as well as a mated
    # tie.  BDT inserts MHA-DT-VN-63 once per strap (front first), each centred in
    # its strap's cross hole (the strap's local X line at CrossHoleCz =
    # StrapThickness / 2 through the pivot-bore axis) with the strap's rows,
    # and locks it to that strap, so it joins the freed pinion swing family.
    # Codex #858 P1: each pin is also coaxial with its MHA-DT-19 hole, because
    # the saved pose is the fit-up stack the holes are match-drilled in.
    from _assembly import allowed_free_stems
    from dt_pinion_bracket_geometry import THICKNESS
    from dt_pinion_pivot_shaft_spec import PIN_HOLE_Z

    assert len(drive.STRAP_PIN_Z) == 2
    strap_rows = drive.compose_rows(
        drive.ROT_Y_180, drive.rot_z_rows(drive.STRAP_LEAN_DEG)
    )
    strap_origin_z = (drive.RIG.STRAP_Z_INNER[0], drive.RIG.STRAP_Z_OUTER[1])
    for z0, z_pin in zip(strap_origin_z, drive.STRAP_PIN_Z, strict=True):
        hole = _world(
            [drive.PIVOT_X, drive.PIVOT_Y, z0], strap_rows, [0.0, 0.0, THICKNESS / 2.0]
        )
        pin_point = [drive.PIVOT_X, drive.PIVOT_Y, z_pin]
        assert all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(hole, pin_point))
    shaft_holes = [
        _world(
            [drive.PIVOT_X, drive.PIVOT_Y, drive.PIVOT_SHAFT_Z0],
            drive.TORQUE_SHAFT_ROWS,
            [0.0, 0.0, z],
        )[2]
        for z in PIN_HOLE_Z
    ]
    for z_hole, z_pin in zip(shaft_holes, drive.STRAP_PIN_Z, strict=True):
        assert math.isclose(z_hole, z_pin, abs_tol=1e-9)
    assert "dt-vn-pinion-strap-pin" in allowed_free_stems("dt-drive-train")


def test_mha145_is_mcmaster_98296a027_and_a_purchased_bom_line() -> None:
    # Main: MHA-DT-VN-63 carries a real SKU like its purchased siblings.  The part
    # is the stock 98296A027 recipe (1/16 x 1/2, 0.012 in wall, as installed)
    # at the nominal length; the spec proves the longest pin the band allows
    # is still buried (PIN_BURIED_MARGIN).  The registry row is the
    # drive-train BOM line, qty 2.
    import _config
    import build_dt_vn_pinion_strap_pin as part
    import dt_vn_pinion_strap_pin_spec as pin
    from _buildgraph import part_stems, references_of
    from _fastener_catalog import FASTENERS
    from _test_stock_recipes import discovered_recipes
    from diagnostics import diag_build_98296A027 as recipe

    assert part.SPEC is FASTENERS["dt-vn-pinion-strap-pin"]
    assert part.SPEC.skus == ("98296A027",)
    assert discovered_recipes()["98296A027"].module == "diagnostics.diag_build_98296A027"
    assert (recipe.PIN_OD, recipe.PIN_LEN) == (pin.PIN_DIA, pin.PIN_LEN)
    assert math.isclose(pin.WALL_T, 0.012 * 25.4)
    assert math.isclose(recipe.PIN_ID, pin.PIN_DIA - 2.0 * pin.WALL_T)
    assert pin.PIN_LEN + pin.PIN_LEN_BAND <= pin.STRAP_FOOT_MIN_WIDTH
    row = _config.parts("dt-vn-pinion-strap-pin")
    assert row["number"] == "MHA-DT-VN-63"
    # The BOM line counts the pins the drive train places (Codex #858): one
    # per strap cross hole, plus the R1a arbor-collar pin at COLLAR_PIN_Z.
    assert isinstance(drive.COLLAR_PIN_Z, float)
    assert int(row["quantity"]) == len(drive.STRAP_PIN_Z) + 1 == 3
    assert row["process"] == "purchased"
    assert tuple(row["supplier_skus"]) == ("98296A027",)
    assert row["stock_name"] == part.SPEC.stock_name
    assert "dt_vn_pinion_strap_pin" in part_stems()
    assert "dt_vn_pinion_strap_pin" in references_of("dt_drive_train")


def test_drive_train_reads_no_shaft_or_pin_drawing_contract() -> None:
    # Restricted review (Main): BDT imported pinion_pivot_shaft_spec for the
    # pin-hole stations, and through it pinion_strap_pin_spec, so rewording a
    # note on MHA-DT-19 re-keyed and fully rebuilt the drive train.  The stations
    # live in pinion_rig_layout; the specs re-export them.
    from pathlib import Path

    from _buildgraph import module_deps_of
    from dt_pinion_pivot_shaft_spec import PIN_HOLE_Z

    deps = {Path(p).stem for p in module_deps_of(Path(drive.__file__))}
    assert not deps & {"dt_pinion_pivot_shaft_spec", "dt_vn_pinion_strap_pin_spec"}, deps
    assert PIN_HOLE_Z == RIG.TORQUE_SHAFT_PIN_HOLE_Z


def test_mha145_pins_carry_no_interference_exemption() -> None:
    # Codex #858 P1: a straight pin cannot pass offset holes, so the gate must
    # never whitelist pin material inside the shaft.  Pin, strap hole and
    # shaft hole are the one 1/16 drill on one axis: line-to-line contact,
    # which the gate does not count.  The contracts therefore carry no strap
    # pin row and read neither the rig layout nor the pin spec.

    import _dt_drive_train_interference as ic

    pairs = ic.ALLOWED_PAIRS
    assert not [p for p in pairs if any(n.startswith("dt-vn-pinion-strap-pin") for n in p)]
    assert not [p for p in pairs if any(n.startswith("dt-pinion-bracket") for n in p)]


def test_torque_shaft_is_phased_to_the_straps_and_swings_with_them() -> None:
    # Option E-a: the shaft's pin-hole axis (local X) lies along the straps'
    # cross holes at the park lean, and verify:soundness admits the shaft into
    # the drive train's free swing family.
    from _assembly import allowed_free_stems
    from dt_pinion_pivot_shaft_spec import SHAFT_DIA

    strap_rows = drive.compose_rows(
        drive.ROT_Y_180, drive.rot_z_rows(drive.STRAP_LEAN_DEG)
    )
    dot = sum(a * b for a, b in zip(drive.TORQUE_SHAFT_ROWS[0], strap_rows[0]))
    assert math.isclose(abs(dot), 1.0, abs_tol=1e-12)
    assert drive.TORQUE_SHAFT_ROWS[2] == [0.0, 0.0, 1.0]
    assert "dt-pinion-pivot-shaft" in allowed_free_stems("dt-drive-train")
    # Fit audit F16: the strap bore is the .2510 reamer's size on the 1/4 in
    # shaft (.001 over nominal; the shaft is its gauge).
    assert drive.STRAP_PIVOT_BORE - SHAFT_DIA == pytest.approx(0.0254)


def test_drive_train_reads_no_arbor_drawing_contract() -> None:
    # Main (restricted review of #858): the drive train sizes the drum air and
    # the land margins from MHA-DT-22, so it must read the arbor GEOMETRY module,
    # never pinion_arbor_spec; a print-wording or precision edit there would
    # otherwise re-key the whole drive train.
    from pathlib import Path

    from _buildgraph import module_deps_of

    deps = {Path(dep).stem for dep in module_deps_of(Path(drive.__file__))}
    assert "dt_pinion_arbor_geometry" in deps
    assert "dt_pinion_arbor_spec" not in deps


def test_rig_anchors_are_named_not_literal() -> None:
    # Main (restricted review of #858): the back stop and the drum bond station
    # carry their derivations, not bare literals.
    import dt_pinion_arbor_geometry as arbor

    assert math.isclose(RIG.U28_BACK_STOP_Z, 88.0 - 10.25, abs_tol=1e-12)
    assert math.isclose(
        RIG.BACK_STOP_Z,
        RIG.U28_BACK_STOP_Z + RIG.RIG_AFT_SHIFT + MECHANISM_Z_SHIFT,
        abs_tol=1e-12,
    )
    assert math.isclose(
        arbor.DRUM_STATION_AS_BUILT,
        arbor.RELEASED_DRUM_FRONT_Z - arbor.RELEASED_ARBOR_ROOT_Z - arbor.HEAD_REAR_Z,
        abs_tol=1e-12,
    )
    # The drum front is a fixed arbor-local 60.0; the station follows the
    # head rear face (61.25 at the 10.5 head, 60.75 at 11.5, 60.66 at #290's
    # -0.66 inch-snapped face).
    assert math.isclose(arbor.DRUM_FRONT_Z_AS_BUILT, 60.0, abs_tol=1e-12)
    assert math.isclose(arbor.DRUM_STATION_AS_BUILT, 60.66, abs_tol=1e-12)


def test_spring_pad_east_west_placement_fits_the_preload_and_stress_window() -> None:
    # Codex #859 (review body, P1): the base seat is spotted through the pad,
    # so the pad's east-west station is where the fitter holds it.  An east
    # shift s cuts the crest's penetration by s cos(lean), a west one adds it.
    # The window is what the worst formed corners leave: east until the soft
    # corner reaches the 1.5x preload floor, west until the stiff corner
    # reaches the 1.5 stress floor.  Owner ruling 2026-11-20 (#1037, "B"):
    # the blade is re-formed with less preset so the window is centred on the
    # foot hole's station, about +/-0.67 mm, and the stop's stack fits it.
    from _external_thread_limits import shank_float_max_mm
    from _hole_spec import blind_cut_dia_mm
    from _printed_tolerance import drilled_oversize_mm, printed_deviations
    from dt_pinion_spring_section import SCREW_EAST_OF_PIVOT

    cos_lean = math.cos(math.radians(drive.STRAP_LEAN_DEG))
    east_room = []
    for dev in drive.SPR_FORMED_CORNERS:
        deflection, arm, stations = drive._spring_corner(dev, drive._SPR_T_LO)
        for pose in range(2):
            ratio = (
                drive.spr_contact_force(
                    deflection[pose], drive._SPR_T_LO, drive._SPR_W_LO, arm
                )
                * stations[pose]
                / drive.SWING_GRAVITY_CORNER_NMM[pose]
            )
            east_room.append(deflection[pose] * (1.0 - 1.5 / ratio) / cos_lean)
    west_room = []
    for dev in drive.SPR_FORMED_CORNERS:
        deflection, arm, _ = drive._spring_corner(dev, drive._SPR_T_HI)
        sf = drive.SPR_YIELD_MPA / drive.spr_root_stress(
            deflection[1], drive._SPR_T_HI, arm
        )
        west_room.append(deflection[1] * (sf / 1.5 - 1.0) / cos_lean)
    # Re-deriving the installed solid from the unchanged 52.319 mm FREE form
    # (#3778, owner ruling 2026-12-12, Q3 Option A; physical as-formed blade
    # root cantilever arm) lowers CONTACT_T from 23.0 to 22.543 mm, shifting
    # the #1037 window from ~0.67/0.67 to ~0.607 east / ~0.719 west.  #4713's
    # shorter, domed MHA-DT-22 lightened the swing (corner gravity moments
    # 15.08 / 25.64 N.mm, were 15.28 / 25.98), so the east room opened to
    # ~0.648.
    east = min(east_room)
    west = min(west_room)
    assert east == pytest.approx(0.6484, abs=0.005)
    assert west == pytest.approx(0.7192, abs=0.005)
    window = min(east, west)

    screw_float = shank_float_max_mm(
        blind_cut_dia_mm(drive.SPR_HOLE_SPEC) + drilled_oversize_mm(unit=drive.SPR_UNIT),
        drive.FSCREW_THREAD,
    )
    # Actual MHA-DT-00 step rig-located A (sheet 16 row spring-foot): prints
    # .79 in from the MHA-DT-19 axis at the inch title block's .XX (+/-.01 in =
    # +/-0.254 mm) row via printed_deviations (-0.188 / +0.320 mm from 20.0 mm,
    # deterministic +0.066 mm east rounding bias plus +/-0.254 mm band).
    # Evaluated on the after_setting RSS basis (tolerance-policy.md, owner
    # rulings 2026-11-11 and 2026-11-24; check register
    # cad/config/checks/test-dt-drive-train-support-layout.yaml):
    # - RSS: bias +/-0.066 + hypot(0.254, 0.33533) = 0.4867 mm east (<= 0.6484,
    #   +0.162 mm / +.0064 in margin) and 0.3547 mm west (<= 0.7192, +0.365 mm /
    #   +.0144 in margin).
    # - Plain arithmetic sum (reported beside RSS): east 0.6553 mm (+0.320 +
    #   0.33533), west 0.5233 mm (+0.188 + 0.33533).
    station_lo, station_hi = printed_deviations(SCREW_EAST_OF_PIVOT, 2, unit="in")
    station_east_bias = (station_hi + station_lo) / 2.0
    station_band = (station_hi - station_lo) / 2.0
    caliper_rss = math.hypot(station_band, screw_float)
    assert station_east_bias + caliper_rss <= east
    assert -station_east_bias + caliper_rss <= west

    # Legacy #1037 gage-leaf-against-MHA-DT-18-east-end stop stack
    # (after_setting basis, tolerance-policy.md owner rulings 2026-11-11 and
    # 2026-11-24: combine independent residuals by RSS, with the plain sum
    # beside it). RSS = 0.4209 mm (+0.228 mm / +.0090 in margin); plain sum =
    # 0.60203 mm (0.0127 + 0.254 + 0.33533) also stays under 0.6484 mm.
    placement = {
        "gage leaf tolerance": _LEAF_TOL,
        "MHA-DT-18 east end from its pivot bore, .XX": printed_deviations(
            BLOCK_EAST, 2, unit="in"
        )[1],
        "#4 screw float in the pad's clearance hole": screw_float,
    }
    assert math.hypot(*placement.values()) <= window
    assert sum(placement.values()) <= window


def test_spring_pad_books_its_printed_bands() -> None:
    # Main (restricted review of #858, P2-4): the pad reads the bands its sheet
    # prints, not a 0.51 literal.  Flush with the strip's aft edge (#859 option
    # (iv)), the pad's width band never reaches the edge the leaf sets.

    assert not hasattr(drive, "_SPR_PAD_WEST_X")  # z only: the leaf sets z
    assert math.isclose(
        drive._SPR_PAD_Z_HI,
        RIG.SPRING_PAD_AFT_Z + RIG.SPRING_PAD_LEAF - RIG.SPRING_PAD_GAP[0],
        abs_tol=1e-12,
    )


def test_spring_is_stationed_from_the_block_on_its_pad_leaf() -> None:
    # Main (restricted review of #858): MHA-DT-24's pad is set SPRING_PAD_LEAF
    # off the back block's inner face before its seat is transferred.  #859
    # option (iv) (Main, 2026-09-26): the pad is flush with the strip's aft
    # edge, so the leaf sets the strip's own edge.
    import dt_pinion_spring_geometry as geometry
    from dt_pinion_spring_section import PAD_WIDTH, WIDTH

    # Owner ruling C7: any one leaf .020 TO .040; the model's .026 is one of
    # them, and the thinnest keeps the pad's air (its floor; the planning
    # spare went with the ranges, owner ruling 2026-11-24 (C7): "Yes: ranges,
    # longer flats, no leaf miking.").
    assert RIG.LARGE_LEAF_RANGE[0] <= RIG.SPRING_PAD_LEAF <= RIG.LARGE_LEAF_RANGE[1]
    assert RIG.SPRING_PAD_GAP == pytest.approx(RIG.BACK_COLLAR_GAP)
    aft = RIG.BACK_BLOCK_Z0 - RIG.SPRING_PAD_LEAF
    assert math.isclose(RIG.SPRING_PAD_AFT_Z, aft, abs_tol=1e-12)
    assert math.isclose(RIG.SPRING_Z + WIDTH / 2.0, aft, abs_tol=1e-12)
    assert math.isclose(RIG.SPRING_PAD_Z + PAD_WIDTH / 2.0, aft, abs_tol=1e-12)
    # The part's pad sits PAD_Z local +z (machine forward, Ry(180)) of the
    # strip: the same offset the layout puts between the two mid-planes.
    assert math.isclose(RIG.SPRING_Z - RIG.SPRING_PAD_Z, geometry.PAD_Z, abs_tol=1e-12)
    assert math.isclose(drive.SPRING_Z, RIG.SPRING_Z, abs_tol=1e-12)
    inset = RIG.SPRING_Z - WIDTH / 2.0 - RIG.STRAP_Z_INNER[1]
    assert math.isclose(inset, RIG.SPRING_BLADE_INSET, abs_tol=1e-12)
    pad = RIG.SPRING_PAD_GAP[0]
    assert pad == pytest.approx(RIG.SPRING_PAD_TO_BLOCK_WORST, abs=1e-12)
    assert pad >= RIG.SPRING_PAD_MIN_AIR - 1e-9
    assert math.isclose(pad, 0.4953, abs_tol=5e-4)  # 0.5477 before C7


def test_spring_blade_on_flank_books_every_primitive_term() -> None:
    # Main (#859 ruling 4): the booked worst case is the sum of named
    # primitive terms, computed here from their sources and not from the
    # layout's formula.  The strip's front edge stands leaf + W forward of the
    # back block; the strap's inner face stands T forward of it.  Worst: the
    # thinnest strap, the leaf at its thickest setting, the widest strip.
    # #858's stack left the strip's width band out.
    from _printed_tolerance import printed_deviations
    from dt_pinion_bracket_geometry import THICKNESS, THICKNESS_PLACES
    from dt_pinion_bracket_geometry import UNIT as STRAP_UNIT
    from dt_pinion_spring_section import UNIT as SPRING_UNIT
    from dt_pinion_spring_section import WIDTH, WIDTH_PLACES

    terms = {
        "MHA-DT-14 strap thickness": THICKNESS,
        "MHA-DT-14 strap thickness .XX, thinnest": printed_deviations(
            THICKNESS, THICKNESS_PLACES, unit=STRAP_UNIT
        )[0],
        "spring pad leaf": -RIG.SPRING_PAD_LEAF,
        "spring pad leaf, widest of its range": -(
            RIG.SPRING_PAD_GAP[1] - RIG.SPRING_PAD_LEAF
        ),
        "MHA-DT-24 strip width": -WIDTH,
        "MHA-DT-24 strip width .XX, widest": -printed_deviations(
            WIDTH, WIDTH_PLACES, unit=SPRING_UNIT
        )[1],
    }
    assert RIG.SPRING_BLADE_ON_FLANK_WORST == pytest.approx(
        sum(terms.values()), abs=1e-12
    )
    assert RIG.SPRING_BLADE_ON_FLANK_WORST >= (
        RIG.SPRING_BLADE_MIN_ON_FLANK + RIG.RIG_MARGIN_SPARE - 1e-9
    )
    rows = drive.RIG_MARGINS
    assert rows["spring blade on the back strap flank"] == (
        RIG.SPRING_BLADE_ON_FLANK_WORST,
        RIG.SPRING_BLADE_MIN_ON_FLANK,
    )
    assert rows["spring foot pad to the back block"] == (
        RIG.SPRING_PAD_TO_BLOCK_WORST,
        RIG.SPRING_PAD_MIN_AIR,
    )


def _drive_with(monkeypatch, module, name: str, value):
    """A fresh execution of the drive-train module with one upstream value
    patched, then its offline stacks: the gate's own reaction is observed,
    not re-derived here."""
    import importlib.util

    from test_dt_drive_train_assembly_stack import STACKS

    monkeypatch.setattr(module, name, value)
    spec = importlib.util.spec_from_file_location("_drive_perturbed", drive.__file__)
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    for stack in STACKS:
        stack(fresh)
    return fresh


def test_spring_strip_clears_gear_j19_at_the_worst_fit_up() -> None:
    # Main (#859 restricted review, change 5): the axial gate against the
    # cylinder drum's last gear read the nominal pose.  The back block is
    # spotted with the strap between it and the drum, whose back end leaf D
    # stands off j = 19, and the pad is set its leaf off the block: the
    # thinnest D, the thinnest strap, the thickest pad leaf and the widest
    # strip each move the strip's front edge toward the gear.
    from _printed_tolerance import printed_deviations
    from dt_pinion_bracket_geometry import THICKNESS, THICKNESS_PLACES
    from dt_pinion_bracket_geometry import UNIT as STRAP_UNIT
    from dt_pinion_spring_section import UNIT as SPRING_UNIT
    from dt_pinion_spring_section import WIDTH, WIDTH_PLACES

    j19_back = drive.Z_DRUM0 + 19 * drive.Z_PITCH + drive.DRUM_FACE / 2.0
    terms = {
        "strip front edge, nominal": RIG.SPRING_Z - WIDTH / 2.0 - j19_back,
        "rig-set D, thinnest of its range": _D_DEVIATIONS[0],
        "MHA-DT-14 strap thickness .XX, thinnest": printed_deviations(
            THICKNESS, THICKNESS_PLACES, unit=STRAP_UNIT
        )[0],
        "spring pad leaf, widest of its range": -(
            RIG.SPRING_PAD_GAP[1] - RIG.SPRING_PAD_LEAF
        ),
        "MHA-DT-24 strip width .XX, widest": -printed_deviations(
            WIDTH, WIDTH_PLACES, unit=SPRING_UNIT
        )[1],
    }
    worst, floor = drive.RIG_MARGINS["spring strip to gear j = 19"]
    assert worst == pytest.approx(sum(terms.values()), abs=1e-9)
    assert floor == 0.25
    assert worst >= floor + RIG.RIG_MARGIN_SPARE


def test_spring_leaf_clears_the_lift_rod_envelope(monkeypatch) -> None:
    # Main (#859 restricted review, change 3): the re-derive deleted the
    # blade, foot and collar-sweep checks against the lift rod.  One live
    # gate replaces them: the leaf's westmost point, shifted by the formed
    # band and the screw's float in the pad hole, keeps 0.25 off the rod's
    # envelope (the collar's sweep about the rod axis).
    import dt_pinion_spring_geometry as leaf
    from _external_thread_limits import shank_float_max_mm
    from _hole_spec import blind_cut_dia_mm
    from _printed_tolerance import drilled_oversize_mm

    west = max(
        drive.SPRING_FOOT_TAN_X,
        drive.SPRING_BEND_EXIT[0] + drive.SPRING_T,
        drive.SPRING_KINK_START[0] + drive.SPRING_T,
        drive.SPRING_KINK_C[0] + leaf.R_KINK + drive.SPRING_T,
        drive.SPRING_FLAT_TIP[0] + drive.SPRING_T,
    )
    assert west >= drive.SPRING_CREST[0]  # the contact face is inside it
    shift = leaf.FORMED_BAND_MM + shank_float_max_mm(
        blind_cut_dia_mm(leaf.HOLE_SPEC) + drilled_oversize_mm(unit=leaf.UNIT),
        drive.FSCREW_THREAD,
    )
    envelope = drive.LIFT_X - (drive.CAM_ECC + drive.CAM_OD / 2.0)
    assert drive.SPRING_TO_LIFT_ROD == pytest.approx(envelope - west - shift)
    assert drive.SPRING_TO_LIFT_ROD >= 0.25
    # Fail-first: a formed band wide enough to carry the leaf onto the sweep
    # trips this gate, ahead of the preload gates that also read the band.
    reach = drive.SPRING_TO_LIFT_ROD + leaf.FORMED_BAND_MM
    with pytest.raises(AssertionError, match="lift rod's collar sweep"):
        _drive_with(monkeypatch, leaf, "FORMED_BAND_MM", reach)


def test_foot_screw_through_fit_books_both_strip_limits_and_preserves_floor_clearance(monkeypatch) -> None:
    from dataclasses import replace
    import fr_harmonic_base_fasteners as fasteners

    assert drive._SPR_T_LO < drive.SPRING_T < drive._SPR_T_HI
    assert len(drive.FOOT_SCREW_BASE_FITS) == len(drive.BASE_FOOT_XZ) == 1
    fit = drive.FOOT_SCREW_BASE_FITS[0]
    material = fasteners.through_seat_material(drive.BASE_FOOT_SEAT_SPEC, drive.BASE_FOOT_XZ[0])
    external_end = drive.FSCREW_SHANK_LEN - drive.FSCREW_LENGTH_SHORT_ALLOWANCE - drive._SPR_T_HI - drive.FSCREW_TIP_INCOMPLETE
    external_start = max(0.0, drive.FSCREW_FULL_THREAD_START_MAX - drive._SPR_T_LO)
    assert fit.full_thread_engagement_min_mm == pytest.approx(
        min(material.guaranteed_segments_mm[0][1], external_end)
        - max(material.guaranteed_segments_mm[0][0], external_start),
    )
    assert fit.clearance_min_mm == pytest.approx(
        material.deck_height_min_mm - (drive.FSCREW_SHANK_LEN - drive._SPR_T_LO),
    )
    assert fit.clearance_min_mm > 0.0
    # A floor between the nominal and thinnest-strip tip depths must fail.
    # This is a guard input mutation, not a changed production receiver.
    nominal_insert = drive.FSCREW_SHANK_LEN - drive.SPRING_T
    deepest_insert = drive.FSCREW_SHANK_LEN - drive._SPR_T_LO
    floor_height = (nominal_insert + deepest_insert) / 2.0
    original = fasteners.through_seat_material

    def raised_floor(seat, xz, **kwargs):
        actual = original(seat, xz, **kwargs)
        return replace(actual, deck_height_min_mm=floor_height) if seat is drive.BASE_FOOT_SEAT_SPEC else actual

    with pytest.raises(AssertionError, match="spring foot: screw tip reaches clearance floor"):
        _drive_with(monkeypatch, fasteners, "through_seat_material", raised_floor)


def test_every_fit_up_setting_is_a_gage_leaf_and_the_prints_name_it() -> None:
    # User rulings P1-1 / P1-2 and the spring pad: every setting is one leaf,
    # or D's pair, of the one purchased gage, and each print states its step.
    import draw_fr_harmonic_base as base_sheet
    import dt_drive_train_steps
    import dt_pinion_cam_spec

    import dt_feeler_leaves

    for name, leaf in FITUP.SINGLE_LEAF_SETTINGS.items():
        assert leaf in FITUP.FEELER_GAGE_LEAVES_MM, name
    assert FITUP.RIG_SET_LEAVES == dt_feeler_leaves.leaf_stack(FITUP.RIG_SET_LEAF_D)
    assert set(FITUP.RIG_SET_LEAVES) <= set(FITUP.FEELER_GAGE_LEAVES_MM)
    assert (
        RIG.LARGE_LEAF_RANGE[0] <= FITUP.BACK_COLLAR_LEAF_F <= RIG.LARGE_LEAF_RANGE[1]
    )
    assert FITUP.FRONT_COLLAR_LEAF == FITUP.FRONT_BLOCK_FEELER
    # The base's rig callouts cite this step on MHA-DT-00 by key (plate-r1
    # review: the procedure is the assembly's, not the base's).
    rig_set_ref = dt_drive_train_steps.step_ref("rig-set")
    for callout in (base_sheet.TRANSFER_BLOCK_CALLOUT, base_sheet.TRANSFER_SPRING_CALLOUT):
        assert f"AFTER {rig_set_ref};" in callout
    # The collars' set is an assembly step: nothing is cut, so MHA-DT-23's own
    # print stays free of it (drawing-guidelines.md rule 7 (notes: few, flagged, never a method), as MHA-DT-18 keeps its feeler).
    assert "LEAF" not in dt_pinion_cam_spec.DRAWING_NOTES
    # The prints give the inch range; the leaves are in sheet 15's table.
    assert (
        f"BACK MHA-DT-23 OFF THE BACK MHA-DT-18 ON {FITUP.ONE_LEAF_LARGE}"
        in FITUP.COLLAR_SET_STEP
    )
    assert (
        f"FRONT MHA-DT-23 OFF THE FRONT MHA-DT-18 ON {FITUP.ONE_LEAF_SMALL}"
        in FITUP.COLLAR_SET_STEP
    )
    assert FITUP.ONE_LEAF_SMALL == "ANY ONE LEAF .010 TO .020"
    assert FITUP.ONE_LEAF_LARGE == "ANY ONE LEAF .020 TO .040"
    # The fit-up module no longer claims MHA-DT-00 prints the feeler band.
    assert "MHA-DT-00 prints" not in (FITUP.__doc__ or "")


def test_the_rig_assembly_sequence_carries_each_part_step_verbatim() -> None:
    # #814 moved the drawing-guidelines.md rule 7 (notes: few, flagged, never a method) assembly notes off MHA-DT-25, MHA-DT-15, MHA-DT-22,
    # MHA-DT-01 and MHA-DT-30 into ASSEMBLY_STEP constants. The sequence imports
    # them (identity, not a retyped copy), bonds before RIG SET, pin last.
    # MHA-DT-33 and the front strap go on first: neither passes the Ø15 head
    # or a bonded drum (Codex #860, PRRT_kwDOPHDy386mTbe7).
    import dt_pinion_arbor_collar_spec
    import dt_pinion_arbor_spec
    import dt_pinion_cam_pin_spec
    import dt_pinion_handle_spec
    import dt_pinion_lever_pin_spec

    assert FITUP.ASSEMBLY_SEQUENCE == (
        dt_pinion_arbor_collar_spec.ASSEMBLY_STEP,
        dt_pinion_arbor_spec.ASSEMBLY_STEP,
        dt_pinion_handle_spec.ASSEMBLY_STEP,
        dt_pinion_cam_pin_spec.ASSEMBLY_STEP,
        FITUP.SHAFT_DRILL_STEP,
        FITUP.RIG_SET_STEP,
        FITUP.COLLAR_SET_STEP,
        dt_pinion_lever_pin_spec.ASSEMBLY_STEP,
    )
    collar = FITUP.ASSEMBLY_SEQUENCE[0]
    assert collar is dt_pinion_arbor_collar_spec.ASSEMBLY_STEP
    words = collar.replace(";", " ").replace(",", " ").split()
    assert {"MHA-DT-33", "MHA-DT-22", "MHA-DT-VN-63", "MHA-DT-14"} <= set(words)
    assert collar.startswith("BEFORE THE DRUM BOND:")
    assert FITUP.ASSEMBLY_SEQUENCE.index(collar) < FITUP.ASSEMBLY_SEQUENCE.index(
        dt_pinion_arbor_spec.ASSEMBLY_STEP
    )
    assert FITUP.ASSEMBLY_SEQUENCE[-1] is dt_pinion_lever_pin_spec.ASSEMBLY_STEP
    bonds = FITUP.ASSEMBLY_SEQUENCE[1:4]
    assert all("LOCTITE 638" in step for step in bonds)
    assert {"MHA-DT-22", "MHA-DT-01", "MHA-DT-15", "MHA-DT-25"} <= {
        word
        for step in bonds
        for word in step.replace(";", " ").replace(",", " ").split()
    }
    assert FITUP.ASSEMBLY_SEQUENCE.index(FITUP.RIG_SET_STEP) > 3
    # The pins freeze the strap spacing RIG SET measures the drum from.
    assert FITUP.ASSEMBLY_SEQUENCE.index(
        FITUP.SHAFT_DRILL_STEP
    ) < FITUP.ASSEMBLY_SEQUENCE.index(FITUP.RIG_SET_STEP)


def test_assembly_poses_print_once_on_their_rig_steps() -> None:
    # Main's re-ruling (2026-09-26): a drilling pose, drive or peen is
    # performed at assembly, so it prints on MHA-DT-00 where the fitter works,
    # and nowhere else; MHA-DT-19's, MHA-DT-16's and MHA-DT-17's pin-hole callouts
    # carry the hole specification.  MHA-DT-00 prints them from
    # pinion_rig_fitup (#1045), so no source but the owner spells them out.
    import importlib
    from pathlib import Path

    import _config
    import dt_pinion_lever_pin_spec

    steps = {
        "pinion_rig_fitup.SHAFT_DRILL_STEP": (
            FITUP.SHAFT_DRILL_STEP,
            (
                "REAR END FLUSH WITH THE MHA-DT-18 REAR FACE",
                "THE BACK MHA-DT-14 HARD ON THE BACK MHA-DT-18 INNER FACE",
                "PUSH MHA-DT-01 BACK, HARD ON THE BACK MHA-DT-14",
                "OFF THE MHA-DT-01 FRONT END ON A",
            ),
        ),
        "dt_pinion_lever_pin_spec.ASSEMBLY_STEP": (
            dt_pinion_lever_pin_spec.ASSEMBLY_STEP,
            ("GRIP PARKED", "INSERT MHA-DT-30", "PEEN FLUSH"),
        ),
    }
    scripts = Path(FITUP.__file__).resolve().parent
    paths = []
    for pattern in (
        "dt_pinion_*_spec.py",
        "draw_dt_pinion_*.py",
        "dt_vn_pinion_strap_pin_spec.py",
    ):
        matches = sorted(scripts.glob(pattern))
        assert matches, f"no pinion family modules match {pattern}"
        paths.extend(matches)
    modules = (FITUP, *(importlib.import_module(path.stem) for path in paths))
    # Every string a pinion sheet can print: module constants and the
    # drawings' dimension callouts.
    printable = [
        (f"{module.__name__}.{name}", value)
        for module in modules
        for name, value in vars(module).items()
        if isinstance(value, str)
    ] + [
        (f"{module.__name__}.DIMENSION_CALLOUTS[{key!r}]", value)
        for module in modules
        for key, value in getattr(module, "DIMENSION_CALLOUTS", {}).items()
    ]
    for owner, (step, phrases) in steps.items():
        for phrase in phrases:
            assert phrase in step, (owner, phrase)
            # No other printable string carries it (a module re-exporting
            # the step itself is the same object).
            strays = [
                name
                for name, value in printable
                if phrase in value and value is not step
            ]
            assert strays == [], (phrase, strays)
    for drawing, expected_prefix in (
        ("draw_dt_pinion_pivot_shaft", "MATCH-DRILL THRU AT ASSEMBLY"),
        ("draw_dt_pinion_lever", "#52 MATCH-DRILL THRU AT ASSEMBLY"),
        ("draw_dt_pinion_lift_rod", "#52 MATCH-DRILL THRU AT ASSEMBLY"),
    ):
        callout = importlib.import_module(drawing).DIMENSION_CALLOUTS["PinHoleDia"]
        assert callout.startswith(expected_prefix), (drawing, callout)
    # Owner ruling 2026-11-21 (Pedro): "Pinion bracket cross hole: match-drill
    # at assembly; fix the traveler and the sheet."  The straps arrive
    # undrilled: SHAFT DRILL SET drills each strap and the shaft together with
    # the named drill, and the strap's callout defers the hole to it.
    bracket = importlib.import_module("draw_dt_pinion_bracket")
    assert bracket.DIMENSION_CALLOUTS["CrossHoleDia"].startswith("MATCH-DRILL THRU")
    assert FITUP.SHAFT_DRILL_STEP.startswith(f"{FITUP.SHAFT_DRILL_NAME}: PUSH THE BACK")
    assert FITUP.STRAP_PIN_HOLE_DRILL == "1/16"
    assert FITUP.SHAFT_DRILL_STEP.split("\n")[-2] == (
        f"MATCH-DRILL {FITUP.STRAP_PIN_HOLE_DRILL} THRU EACH "
        f"{_config.parts('dt-pinion-bracket')['number']} AS PRINTED AND "
        f"{_config.parts('dt-pinion-pivot-shaft')['number']}."
    )
    # The steps' pin numbers are the registry's.
    assert FITUP.STRAP_PIN_NUMBER == _config.parts("dt-vn-pinion-strap-pin")["number"]
    assert (
        dt_pinion_lever_pin_spec.PIN_NUMBER == _config.parts("dt-pinion-lever-pin")["number"]
    )
    assert dt_pinion_lever_pin_spec.ASSEMBLY_STEP.startswith(
        f"{dt_pinion_lever_pin_spec.LEVER_PIN_SET_NAME}: MATCH-DRILL"
    )


def test_rig_margin_table_is_logged_at_build() -> None:
    # Main (restricted review of #858): log the margin table one line per row
    # in the task log in addition to asserting it at import.

    lines = drive.rig_margin_lines()
    assert len(lines) == len(drive.RIG_MARGINS)
    for name, line in zip(drive.RIG_MARGINS, lines, strict=True):
        assert line.startswith(name), line


def test_strap_pin_guard_reads_the_strap_parts_cross_holes() -> None:
    # Main (restricted review of #858): the lockstep guard compared two values
    # derived from the same rig stations, so it could never fire.  It now
    # takes each cross hole from the strap part (its placement and CROSS_HOLE_CZ)
    # and each shaft hole from the shaft part's own stations.
    from dt_pinion_bracket_geometry import CROSS_HOLE_CZ, THICKNESS

    assert math.isclose(CROSS_HOLE_CZ, THICKNESS / 2.0, abs_tol=1e-12)
    strap_rows = drive.compose_rows(
        drive.ROT_Y_180, drive.rot_z_rows(drive.STRAP_LEAN_DEG)
    )
    for z0, z_hole in zip(drive.STRAP_ORIGIN_Z, drive.STRAP_CROSS_HOLE_Z, strict=True):
        world = _world(
            [drive.PIVOT_X, drive.PIVOT_Y, z0], strap_rows, [0.0, 0.0, CROSS_HOLE_CZ]
        )
        assert math.isclose(world[2], z_hole, abs_tol=1e-9)

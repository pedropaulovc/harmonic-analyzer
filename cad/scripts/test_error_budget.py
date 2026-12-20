"""check:budget: the coefficient-error budget closes and stays tied to the CAD.

Pins the CONTRACT of cad/config/error_budget.yaml + error_budget.py instead of
its arithmetic: the linear sensitivities agree with the exact kinematics, the
readout procedure really cancels common-mode error, the second-harmonic
correction really removes the nominal-design residual, every toleranced nominal
still resolves to the spec constant the CAD builds from, the drawing limits
match the budget, and the Monte Carlo lands inside the targets. SolidWorks-free.
"""

from __future__ import annotations

import dataclasses
import importlib
import math

import numpy as np
import pytest

import _config
import error_budget as eb

NOMINAL_FIELD = {
    "cam_eccentricity": "ecc",
    "rocker_rod_pin_radius": "pin_x",
    "lever_bar_pin_arm": "bar_pin_arm",
    "lever_spring_hook_arm": "hook_arm",
    "summing_hook_arm": "sum_hole_x",
    "spring_rate": "spring_rate",
    "spring_initial_tension": "spring_initial_tension",
}


@pytest.fixture(scope="module")
def budget():
    """The allocation config under test."""
    return eb.load_budget()


@pytest.fixture(scope="module")
def nom(budget):
    """The machine the report models: the spec modules' inputs, the cam lobe
    vertical at crank home (#749)."""
    return eb.nominal()


@pytest.fixture(scope="module")
def report(budget):
    """One full model run, shared across the module."""
    return eb.build_report(budget)


def test_report_consumes_material_demand_without_inventing_a_generic_steel_allowable(report):
    material = report["mg_bracket_material_demand"]
    assert material["required_yield_for_factor_three_MPa"] > 0.0
    assert material["bending_stress_MPa"] > 0.0
    assert material["torsion_stress_MPa"] > 0.0
    assert material["verified_yield_MPa"] is None
    assert material["verified_yield_safety_factor"] is None
    assert material["status"].startswith("UNVERIFIED:")


def negative(budget: dict, **reserved: dict) -> dict:
    """A deliberately-broken budget for a failure-routing test, at a REDUCED
    draw count: these tests assert WHICH gate trips, not the value, and a full
    4000-draw report each would multiply the required check:budget gate's
    runtime by the number of negative cases."""
    out = {
        **budget,
        "monte_carlo": {**budget["monte_carlo"], "draws": 500},
    }
    if reserved:
        out["reserved"] = {
            k: {**budget["reserved"][k], **reserved.get(k, {})}
            for k in budget["reserved"]
        }
    return out


def _resolve(dotted: str) -> float:
    """``module.ATTR`` -> its value, for the yaml's ``nominal`` references."""
    module, attr = dotted.rsplit(".", 1)
    return float(getattr(importlib.import_module(module), attr))


def test_every_toleranced_nominal_is_the_cad_constant(budget, nom):
    """A feature's `nominal` must be the spec symbol the build reads, so the
    budget cannot silently drift from the geometry it tolerances."""
    for key, feat in budget["critical_features"].items():
        if feat["nominal"] is None:
            assert key in (
                "cam_phase", "axis_dx", "mesh_lag_spread", "cone_flat_clock",
                "cone_tip_bond_clock", "cone_key_play",
                "rocker_tip_land", "stop_face_square", "station_setting",
                "graduation_position",
            ), key
            continue
        assert key in NOMINAL_FIELD, f"{key}: no Nominal field mapped"
        assert _resolve(feat["nominal"]) == pytest.approx(
            getattr(nom, NOMINAL_FIELD[key])
        )


def test_analytic_gain_sensitivities_match_exact_kinematics(report):
    """The closed-form (small-angle) gain sensitivities agree with central
    differences of the exact fundamental amplitude to within the mechanism's
    own gain curvature (~3 % across the range in the machine-hand geometry)."""
    for key, (analytic, numeric) in report["finite_difference_check"].items():
        assert numeric == pytest.approx(analytic, rel=0.035), key


def test_calibrated_readout_cancels_common_spring_force_scaling(nom):
    """Scaling every channel's rate and initial tension together scales its
    loaded lift response uniformly, which the trial's k=0 calibration removes."""
    fraction = 0.01
    response = eb.spring_force_model.channel_response(
        nom.sum_hole_x, nom.spring_rate, nom.spring_initial_tension
    )
    scaled_response = eb.spring_force_model.channel_response(
        nom.sum_hole_x,
        nom.spring_rate * (1.0 + fraction),
        nom.spring_initial_tension * (1.0 + fraction),
    )
    assert scaled_response.lift_torque_n == pytest.approx(
        response.lift_torque_n * (1.0 + fraction), rel=1e-12
    )

    sens = eb.gain_sensitivities(nom)
    rate_change_pct = 100.0 * fraction
    initial_tension_change_n = nom.spring_initial_tension * fraction
    assert (
        sens["spring_rate"] * rate_change_pct
        + sens["spring_initial_tension"] * initial_tension_change_n
    ) == pytest.approx(100.0 * fraction, rel=1e-12)

    x = eb.reference_inputs()["gaussian_a0p1"]
    dev = {
        "spring_rate": np.full((1, eb.N_ELEMENTS), rate_change_pct),
        "spring_initial_tension": np.full((1, eb.N_ELEMENTS), initial_tension_change_n),
    }
    error = eb._channel_model(x, nom, dev, sens)
    assert np.max(np.abs(error)) < 1e-9


def test_loaded_anchor_geometry_sets_pen_gain_and_hole_sensitivity(nom):
    """Independent force-distance finite differences include initial-tension
    stiffness and distinguish the manufactured hole X from the loaded arm."""
    import channel_kinematics
    import ch_vn_channel_spring_stock_geom as channel_stock
    import sm_vn_counter_spring_stock_geom as counter_stock
    import spring_mount_geom as mounts

    knife = (mounts.KNIFE[0], mounts.KNIFE_CONTACT_Y)
    channel_hook = channel_kinematics.spring_hole_xy(0.0)
    channel_lower_offset = math.dist(
        mounts.CHANNEL_ANCHOR_XY, mounts.CHANNEL_NOMINAL_POSE.lower_eye_xy
    )
    channel_upper_offset = math.dist(
        channel_hook, mounts.CHANNEL_NOMINAL_POSE.upper_eye_xy
    )
    counter_pose = mounts.COUNTER_REFERENCE_POSE
    counter_lower_offset = math.dist(
        mounts.COUNTER_ANCHOR_XY, counter_pose.lower_eye_xy
    )
    screw_y = counter_pose.upper_eye_xy[1] + mounts.counter_upper_support_offset(
        counter_pose.axis_xy
    )

    def rotate_anchor(point, angle):
        x, y = point[0] - knife[0], point[1] - knife[1]
        return (
            knife[0] + x * math.cos(angle) - y * math.sin(angle),
            knife[1] + x * math.sin(angle) + y * math.cos(angle),
        )

    def channel_torque(*, angle=0.0, lift=0.0, hole_dx=0.0):
        anchor = rotate_anchor(
            (mounts.CHANNEL_ANCHOR_XY[0] + hole_dx, mounts.CHANNEL_ANCHOR_XY[1]),
            angle,
        )
        hook = (channel_hook[0], channel_hook[1] + lift)
        dx, dy = hook[0] - anchor[0], hook[1] - anchor[1]
        span = math.hypot(dx, dy)
        ux, uy = dx / span, dy / span
        length = (
            span
            - channel_lower_offset
            - channel_upper_offset
            + channel_stock.COIL_ID_MM
        )
        force = nom.spring_initial_tension + nom.spring_rate * (
            length - channel_stock.FREE_LENGTH_MM
        )
        arm = (anchor[0] - knife[0]) * uy - (anchor[1] - knife[1]) * ux
        return force * arm

    def counter_torque(angle):
        anchor = rotate_anchor(mounts.COUNTER_ANCHOR_XY, angle)
        hook_x = mounts.COUNTER_UPPER_EYE_X
        hook_y = counter_pose.upper_eye_xy[1]
        for _ in range(12):
            dx, dy = hook_x - anchor[0], hook_y - anchor[1]
            span = math.hypot(dx, dy)
            axis = (dx / span, dy / span)
            hook_y = screw_y - mounts.counter_upper_support_offset(axis)
        dx, dy = hook_x - anchor[0], hook_y - anchor[1]
        span = math.hypot(dx, dy)
        ux, uy = dx / span, dy / span
        length = span - counter_lower_offset + counter_stock.EYE_ID_MM
        force = nom.counter_initial_tension + nom.counter_rate * (
            length - counter_stock.FREE_LENGTH_MM
        )
        arm = (anchor[0] - knife[0]) * uy - (anchor[1] - knife[1]) * ux
        return force * arm

    angle_step = 1e-5
    channel_stiffness = -(
        channel_torque(angle=angle_step) - channel_torque(angle=-angle_step)
    ) / (2.0 * angle_step)
    counter_stiffness = -(counter_torque(angle_step) - counter_torque(-angle_step)) / (
        2.0 * angle_step
    )
    total_stiffness = eb.N_ELEMENTS * channel_stiffness + counter_stiffness

    lift_step = 1e-5

    def lift_torque_gain(hole_dx=0.0):
        return (
            channel_torque(lift=lift_step, hole_dx=hole_dx)
            - channel_torque(lift=-lift_step, hole_dx=hole_dx)
        ) / (2.0 * lift_step)

    expected_gain_per_lever_mm = lift_torque_gain() / total_stiffness
    actual_gain_per_lever_mm = eb.pen_gain(nom, nom.lever_r_built) / (
        eb.wire_moment_arm(nom, nom.lever_r_built) * nom.wheel_ratio
    )
    assert actual_gain_per_lever_mm == pytest.approx(
        expected_gain_per_lever_mm, rel=2e-6
    )

    hole_step = 1e-3
    expected_hole_sensitivity = (
        100.0
        * (lift_torque_gain(hole_step) - lift_torque_gain(-hole_step))
        / (2.0 * hole_step)
        / lift_torque_gain()
    )
    assert eb.gain_sensitivities(nom)["summing_hook_arm"] == pytest.approx(
        expected_hole_sensitivity, rel=2e-5
    )


def test_second_harmonic_correction_removes_the_nominal_residual(report):
    """The slider-crank distortion is the largest nominal term (>1 % of a
    channel's amplitude) and the readout correction takes the broad-input
    residual below 0.05 % MAE (the claim tolerance-policy.md rests on)."""
    h = report["harmonics"]["+88"]
    assert 0.010 < h["c2"] / h["c1"] < 0.020
    nde = report["nominal_design_errors"]
    for name in ("all_ones", "rect_half", "gaussian_a0p1"):
        assert nde["uncorrected"][name]["max"] > 1.0
        assert nde["calibrated_stick_and_c2_corrected"][name]["mae"] < 0.05
        assert nde["calibrated_stick_and_c2_corrected"][name]["max"] < 0.12


def test_null_station_is_unreachable_and_handled_as_a_lift(report, nom):
    """The notch-roof contact sits contact_dx off the foot axis and the slide arc
    above the pivot centreline, so a bar at the pivot zero still moves; the null
    station lies below the pivot zero, on the side the CAD cannot build, so it
    is handled as a known common lift on every channel, never as a negative
    station."""
    d0 = report["null_station_mm"]
    assert -nom.contact_dx - 1.0 < d0 < 0.0
    assert report["null_lift_ordinate"] == pytest.approx(-d0 / nom.d_max)
    # the lift alone (no c2 correction) removes the idle-bar error on the pair input
    nde = report["nominal_design_errors"]
    assert nde["uncorrected"]["pair_1_20"]["max"] > 5.0
    assert nde["null_lift_corrected"]["pair_1_20"]["max"] < 4.0
    assert (
        abs(eb.harmonic_content(d0, nom)["c1"]) < 1e-3 * eb.linear_gain(nom) * nom.d_max
    )


def test_budget_closes(report):
    """The Monte Carlo lands inside its targets, every reserved term inside its
    allowance, the total inside the benchmark MAE, and the two-channel worst
    coefficient inside its own benchmark."""
    assert eb.budget_closes(report) == []
    assert set(report["closure"]) == {
        "nominal_residual_mae",
        "scatter_mae",
        "readout",
        "timebase",
        "knife",
        "total_mae",
        "nominal_residual_mae_fixture_common",
        "pair_worst",
        "pair_terms",
    }


def test_bars_hold_their_stations_by_friction_on_the_oiled_arm(report, nom):
    """#2434 F13: the bar is a two-force member, so at crank home (its top
    pin at the arc's centre) the arc pushes its foot square to the arm and
    nothing drives it along; over a turn the line leans off the arc's normal
    by about the rocker's swing, and the foot needs that lean's tangent in
    static friction. Oiled steel's covers it; a smaller figure fails the
    gate."""
    home = eb.station_hold_friction(nom, samples=1)  # cam angle 0: crank home
    assert home["coefficient"] < 1e-3
    hold = report["station_hold"]
    swing = np.max(np.abs(eb.rocker_angle(np.arange(720) * math.pi / 360, nom)))
    assert hold["coefficient"] == pytest.approx(math.tan(swing), rel=0.05)
    assert hold["coefficient"] < eb.OILED_STEEL_STATIC_FRICTION
    # the lifted arm slopes up outward, so the compressed bar slides inward
    assert hold["rocker_deg"] > 0.0 and not hold["slips_outward"]
    bad = eb.budget_closes(
        {**report, "station_hold": {**hold, "static_friction": hold["coefficient"]}}
    )
    assert any("walks along its rocker" in b for b in bad), bad


def test_closure_fails_when_a_reserved_term_overruns(budget):
    """A reading uncertainty the CAD's pen stroke cannot carry must fail the
    gate through the readout allowance, not pass on scatter alone."""
    coarse = negative(budget, readout={"reading_uncertainty_mm": 0.3})
    bad = eb.budget_closes(eb.build_report(coarse))
    assert any(b.startswith("readout") for b in bad), bad


def test_sparse_pair_is_gated_on_the_jointly_drawn_worst_coefficient(budget, report):
    """The two-channel trial's 2 % criterion is a worst COEFFICIENT of one
    machine, so the model draws every source JOINTLY (scatter, both reads of
    each coefficient, the stall at each read, the crank index) on top of the
    machine's residual and gates the EXPECTED max over k (the statistic the
    benchmark actually is). The quantiles and the fraction of machines over the
    benchmark are reported, and the RSS of each source's own worst coefficient
    is kept beside it as the conservative (double-counting) envelope."""
    cl = report["closure"]
    pt = cl["pair_terms"]
    pj = report["pair_joint"]
    assert (
        pt["knife"] > cl["knife"]
    )  # the pair pays more for the stall than any broad input
    assert cl["pair_worst"] == pj["expected_worst_coefficient"]
    assert cl["pair_worst"] < budget["targets"]["pair_consistency_max_fs_pct"]
    assert not any(b.startswith("pair") for b in eb.budget_closes(report))
    # every source contributes, none dominates to the point of hiding another
    assert set(pj["expected_worst_per_source"]) == {
        "scatter",
        "reading",
        "stall",
        "index",
    }
    assert min(pj["expected_worst_per_source"].values()) > 0.0
    # a percentile of an ensemble is NOT the benchmark's statistic: the p99 is
    # above the expected max, and the exceedance fraction is published rather
    # than the gate silently passing on a mixed comparison
    q = pj["quantiles"]
    assert q["p50"] < q["p90"] < q["p99"]
    assert q["p99"] > pj["expected_worst_coefficient"]
    # published, not gated: with the honest ordinate terms about half the
    # machines exceed 2.0 (owner ruling 2026-12-19 on #4614/#4615 accepted it)
    assert 0.0 < pj["fraction_over_benchmark_max"] < 1.0
    assert pj["benchmark_max_fs_pct"] == report["benchmark"]["max_fs_pct"]
    # the envelope is the RSS of per-source worsts on top of the residual, and
    # it is conservative relative to the joint draw's own p90
    assert pt["envelope_rss_of_worst"] == pytest.approx(
        pt["nominal_residual_max"]
        + math.sqrt(
            pt["scatter_p99"] ** 2
            + pt["readout_worst_coefficient"] ** 2
            + pt["timebase"] ** 2
            + pt["knife"] ** 2
        )
    )
    assert pt["envelope_rss_of_worst"] > q["p90"]
    # the readout's reported worst coefficient is a real absolute bound
    # (delta(1 + |a_k|)), not an RSS of half-widths
    cf = report["closed_form"]["readout"]
    a = max(abs(v) for v in cf["normaliser_share_per_input"]["pair_1_20"][1:])
    assert pt["readout_worst_coefficient"] == pytest.approx(
        cf["one_reading_pct_fs_per_input"]["pair_1_20"] * (1.0 + a)
    )
    # and a duller knife still fails the pair gate
    sticky = negative(
        budget,
        knife={
            "rolling_resistance_mm": 3
            * budget["reserved"]["knife"]["rolling_resistance_mm"]
        },
    )
    bad = eb.budget_closes(eb.build_report(sticky))
    assert any(b.startswith("pair expected worst coefficient") for b in bad), bad


def test_nominal_consumes_operating_band_not_nominal_model_travel(budget, monkeypatch):
    """The nominal entry point must call the no-argument operating API."""
    lever = eb.mg_magnifying_lever_geom
    actual = lever.operating_clamp_radius_band()
    sentinel = (actual[0] + 1.25, actual[1], actual[2] - 2.0)
    calls = []

    def operating_band():
        calls.append(True)
        return sentinel

    def reject_nominal_band(*args, **kwargs):
        raise AssertionError("published capacity must not use nominal model travel")

    monkeypatch.setattr(lever, "operating_clamp_radius_band", operating_band)
    monkeypatch.setattr(lever, "clamp_radius_band", reject_nominal_band)
    machine = eb.nominal()
    assert (machine.lever_r_min, machine.lever_r_built, machine.lever_r_max) == sentinel
    assert len(calls) == 1


def test_report_and_setup_do_not_credit_optimistic_nominal_minimum(report, nom):
    """An input fitting nominal travel must still scale to component capacity."""
    import mg_magnifying_clamp_geom

    lever = eb.mg_magnifying_lever_geom
    operating = lever.operating_clamp_radius_band()
    model = lever.clamp_radius_band(mg_magnifying_clamp_geom.BLOCK_DEPTH)
    assert model[0] < operating[0] < operating[1] < operating[2] < model[2]
    assert operating[1] == model[1] == lever.KNIFE_LOCAL_X - lever.CLAMP_LOCAL_X
    mag = report["closed_form"]["mg-magnifier"]
    assert (
        mag["lever_radius_min_mm"],
        mag["lever_radius_built_mm"],
        mag["lever_radius_max_mm"],
    ) == operating
    assert (nom.lever_r_min, nom.lever_r_built, nom.lever_r_max) == operating

    trial = eb.NominalTrial(nom)
    pen_per_arm = eb.pen_gain_per_arm_mm(nom) * abs(trial.f_full)
    arm_operating = eb.wire_moment_arm(nom, operating[0])
    arm_model = eb.wire_moment_arm(nom, model[0])
    capacity = nom.pen_half / (pen_per_arm * arm_operating)
    optimistic_capacity = nom.pen_half / (pen_per_arm * arm_model)
    assert 0.0 < capacity < optimistic_capacity
    assert mag["ordinate_capacity_full_scale_bars"] == pytest.approx(capacity)
    assert mag["station_sum_capacity_mm"] == pytest.approx(capacity * nom.d_max)
    assert mag["pen_mm_per_full_scale_bar_at_min"] == pytest.approx(
        pen_per_arm * arm_operating
    )
    assert mag["pen_mm_per_full_scale_bar_at_built"] == pytest.approx(
        pen_per_arm * eb.wire_moment_arm(nom, model[1])
    )

    # Put a real table-derived input strictly between the two capacities. The
    # nominal helper would admit it unscaled; the published consumer must not.
    target_peak = 0.5 * (capacity + optimistic_capacity)
    ones = eb.reference_inputs()["all_ones"]
    input_scale = trial.ordinate_scale_for(ones, target_peak)
    assert 0.0 < input_scale < 1.0
    x = input_scale * ones
    assert trial.peak_bars(x * nom.d_max) == pytest.approx(target_peak, rel=1e-9)
    optimistic_nom = dataclasses.replace(
        nom, lever_r_min=model[0], lever_r_max=model[2]
    )
    optimistic = eb.NominalTrial(optimistic_nom).magnifier_setup(x)
    assert optimistic.ordinate_scale == 1.0
    assert model[0] < optimistic.lever_r < operating[0]
    setup = trial.magnifier_setup(x)
    assert 0.0 < setup.ordinate_scale < 1.0
    assert setup.lever_r == operating[0]
    assert setup.wire_arm == pytest.approx(arm_operating)
    scaled_peak = trial.peak_bars(setup.ordinate_scale * x * nom.d_max)
    assert scaled_peak == pytest.approx(capacity, rel=1e-9)
    assert setup.k0_reading_mm == pytest.approx(nom.pen_half, rel=1e-9)
    assert setup.stroke_fill == 1.0
    assert trial.peak_bars(1.001 * setup.ordinate_scale * x * nom.d_max) > capacity


def test_readout_procedure_publishes_operating_bounds_and_capacity(report, nom):
    """The fitter gets conservative stations and a rounded-down capacity."""
    mag = report["closed_form"]["mg-magnifier"]
    procedure = eb.readout_procedure(report)
    capacity = mag["ordinate_capacity_full_scale_bars"]
    limit = math.floor(capacity * 100.0) / 100.0
    assert limit <= capacity < limit + 0.01
    assert f"at most **{limit:.2f}** full-scale bars" in procedure
    assert f"component-only upper bound is {nom.lever_r_max:.3f} mm" in procedure
    table = procedure.split("| clamp/bottom-rod axis from knife (mm) |", 1)[1]
    rows = [
        [float(cell) for cell in line.strip("|").split("|")]
        for line in table.split("\n\n", 1)[0].splitlines()[2:]
    ]
    assert rows[0][0] == pytest.approx(nom.lever_r_min)
    assert rows[-1][0] == pytest.approx(nom.lever_r_built)
    arm_min = eb.wire_moment_arm(nom, nom.lever_r_min)
    for radius, _, _, published_capacity in rows:
        exact = capacity * arm_min / eb.wire_moment_arm(nom, radius)
        assert published_capacity <= exact
        assert exact - published_capacity < 0.01
    assert "as-made sliding bore clearance" in procedure
    assert "actual runout/thread boundary" in procedure
    assert "complete bore stays beyond the free hemisphere" in procedure
    assert "As-made fit-up may admit more travel" in procedure
    assert "natively CAD-gated in\n`verify:kinematics`" in procedure
    assert "min-pose:mg-magnifier:*" in procedure
    assert "chain:mg-magnifier:*" in procedure
    assert "verify:soundness" in procedure
    assert "waive_minimum_pose" not in procedure
    assert f"${report['closed_form']['readout']['pen_half_stroke_mm']:.0f}/r_0$" in procedure


def test_readout_stick_reading_carries_the_registration_offset(report, nom):
    """#2434 (delegated ruling 2026-11-17, option 2): the stick sets a bar
    Michelson's way, as drawn, so its zero is not at the pivot; READOUT's
    stick-reading column is the stop reading for each station, about
    (station + 2.7 mm)/14.2, and zero is the stop on the 0.2 tick."""
    import ms_stick_registration as registration

    procedure = eb.readout_procedure(report)
    assert "0 tick sits at the rocker pivot" not in procedure
    assert "stick's 0 tick does NOT sit at the pivot" in procedure
    assert f"stop on the\n{registration.ZERO_TICK_TEXT} tick" in procedure
    assert f"$(d_i + {registration.MEAN_OFFSET_MM:.2f})/14.2$" in procedure
    table = procedure.split("| station (mm) | stick reading (div) |", 1)[1]
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in table.split("\n\n", 1)[0].splitlines()[2:]
    ]
    assert float(rows[-1][0]) == pytest.approx(nom.d_max)
    for station, reading, *_ in rows:
        d, r = float(station), float(reading)
        assert r == pytest.approx(registration.stick_reading(d), abs=5e-4)
        assert 14.2 * r - d == pytest.approx(
            registration.MEAN_OFFSET_MM, abs=registration.OFFSET_SPREAD_MM + 0.01
        )
    assert float(rows[0][1]) == pytest.approx(float(registration.ZERO_TICK_TEXT), abs=0.005)


def test_magnifier_setup_fits_reference_inputs_to_reachable_stroke(report, nom):
    """Classify each reference input from its peak and conservative wire-arm
    capacities, not from which regimes a particular drum happened to realise.
    Scaling fills the stroke at the component operating minimum; a fitted input
    fills it inside the band; a short input stays at the built-station limit."""
    assert nom.lever_r_min < nom.lever_r_built <= nom.lever_r_max
    trial = eb.NominalTrial(nom)
    inputs = eb.reference_inputs()
    arm_min = eb.wire_moment_arm(nom, nom.lever_r_min)
    arm_built = eb.wire_moment_arm(nom, nom.lever_r_built)
    pen_per_bar = eb.pen_gain_per_arm_mm(nom) * abs(trial.f_full)
    capacity_min = nom.pen_half / (pen_per_bar * arm_min)
    capacity_built = nom.pen_half / (pen_per_bar * arm_built)
    assert 0.0 < capacity_built < capacity_min
    mag = report["closed_form"]["mg-magnifier"]
    assert mag["ordinate_capacity_full_scale_bars"] == pytest.approx(capacity_min)
    regimes = {}
    for name, setup in mag["per_input"].items():
        x = inputs[name]
        peak = trial.peak_bars(x * nom.d_max)
        arm_required = nom.pen_half / (pen_per_bar * peak)
        assert setup["k0_reading_mm"] == pytest.approx(
            nom.pen_half * setup["stroke_fill"], rel=1e-6
        )
        assert 0.0 < setup["stroke_fill"] <= 1.0
        assert nom.lever_r_min <= setup["lever_r"] <= nom.lever_r_built
        assert setup["wire_arm"] == pytest.approx(
            eb.wire_moment_arm(nom, setup["lever_r"]), abs=1e-9
        )
        if peak > capacity_min:
            regimes[name] = "scaled"
            assert setup["lever_r"] == nom.lever_r_min
            assert 0.0 < setup["ordinate_scale"] < 1.0
            assert setup["stroke_fill"] == 1.0
        elif peak <= capacity_built:
            regimes[name] = "short"
            assert setup["lever_r"] == nom.lever_r_built
            assert setup["ordinate_scale"] == 1.0
            assert setup["stroke_fill"] == pytest.approx(arm_built / arm_required)
            assert setup["k0_reading_mm"] <= nom.pen_half
        else:
            regimes[name] = "fitted"
            assert nom.lever_r_min <= setup["lever_r"] < nom.lever_r_built
            assert setup["lever_r"] == pytest.approx(
                eb.clamp_radius_for_arm(nom, arm_required), abs=1e-9
            )
            assert setup["wire_arm"] == pytest.approx(arm_required)
            assert setup["ordinate_scale"] == 1.0
            assert setup["stroke_fill"] == 1.0
        stations = setup["ordinate_scale"] * x * nom.d_max
        physical_peak = eb.pen_gain(nom, setup["lever_r"]) * trial.k0_hook_mm(stations)
        assert physical_peak == pytest.approx(setup["k0_reading_mm"], rel=1e-3)
        assert trial.peak_bars(stations) == pytest.approx(
            trial.k0_hook_mm(stations) / abs(trial.f_full), rel=1e-3
        )
    assert regimes["pair_1_20"] == "short"
    assert mag["per_input"]["pair_1_20"]["k0_reading_mm"] < nom.pen_half
    assert mag["per_input"]["pair_1_20"]["stroke_fill"] < 1.0
    assert regimes["all_ones"] == "scaled"


def test_magnifier_setup_fits_a_derived_interior_input(nom):
    """Construct a full-stroke input for an interior clamp, so the fitted
    branch remains exercised even when no reference input lands there."""
    trial = eb.NominalTrial(nom)
    target_radius = 0.5 * (nom.lever_r_min + nom.lever_r_built)
    target_arm = eb.wire_moment_arm(nom, target_radius)
    pen_per_bar = eb.pen_gain_per_arm_mm(nom) * abs(trial.f_full)
    target_capacity = nom.pen_half / (pen_per_bar * target_arm)
    ones = eb.reference_inputs()["all_ones"]
    scale = trial.ordinate_scale_for(ones, target_capacity)
    assert 0.0 < scale < 1.0
    x = scale * ones
    stations = x * nom.d_max
    table_peak = float(np.sum(trial.x_read(stations) * (1.0 + trial.kappa(stations))))
    assert table_peak == pytest.approx(target_capacity, rel=1e-9)
    setup = trial.magnifier_setup(x)
    assert nom.lever_r_min < setup.lever_r < nom.lever_r_built
    assert setup.lever_r == pytest.approx(target_radius, abs=1e-9)
    assert setup.wire_arm == pytest.approx(target_arm, abs=1e-9)
    assert setup.ordinate_scale == 1.0
    assert setup.stroke_fill == 1.0
    expected_peak = pen_per_bar * target_arm * table_peak
    assert expected_peak == pytest.approx(nom.pen_half, rel=1e-9)
    assert setup.k0_reading_mm == pytest.approx(expected_peak, rel=1e-9)
    gain = eb.pen_gain(nom, target_radius)
    assert gain == pytest.approx(eb.pen_gain_per_arm_mm(nom) * target_arm)
    assert gain * trial.k0_hook_mm(stations) == pytest.approx(expected_peak, rel=1e-3)


def test_scale_rule_solves_the_table_instead_of_scaling_by_proportion(report, nom):
    """The fitted scale is the greatest table scale that stays within capacity.
    A proportional estimate ignores the fixed idle-bar lift and overdrives the
    stroke."""
    cap = report["closed_form"]["mg-magnifier"]["ordinate_capacity_full_scale_bars"]
    trial = eb.NominalTrial(nom)
    for name, setup in report["closed_form"]["mg-magnifier"]["per_input"].items():
        x = eb.reference_inputs()[name]
        solved = trial.ordinate_scale_for(x, cap)
        assert solved == pytest.approx(setup["ordinate_scale"], abs=1e-9)
        if solved < 1.0:
            assert trial.peak_bars(solved * x * nom.d_max) == pytest.approx(
                cap, rel=1e-6
            )
            assert trial.peak_bars(min(1.0, 1.001 * solved) * x * nom.d_max) > cap

    ones = np.ones(eb.N_ELEMENTS)
    solved = trial.ordinate_scale_for(ones, cap)
    proportional = cap / trial.peak_bars(ones * nom.d_max)
    assert proportional > solved
    assert trial.peak_bars(proportional * ones * nom.d_max) > cap


def test_reduced_ordinate_scale_costs_setting_and_knife_proportionally(report, nom):
    """A fixed setting error and each case's fixed knife stall grow in ordinate
    units when the pen forces that input to a smaller physical station scale."""
    cf = report["closed_form"]
    mag, knife = cf["mg-magnifier"], cf["knife"]
    cap = mag["ordinate_capacity_full_scale_bars"]
    trial = eb.NominalTrial(nom)
    for name, s in mag["per_input"].items():
        if s["ordinate_scale"] < 1.0:
            x = eb.reference_inputs()[name]
            read_sum = float(np.sum(trial.x_read(s["ordinate_scale"] * x * nom.d_max)))
            assert s["ordinate_scale"] * float(np.sum(x)) < read_sum
            assert read_sum == pytest.approx(cap, rel=0.03)  # C_2 rides the k=0 peak
            assert knife["pct_fs_per_input"][name] == pytest.approx(
                knife["stall_pct_of_one_channel_fs_per_input"][name]
                / (s["ordinate_scale"] * float(np.sum(x)))
            )
    # bars at 0.5 (interior stations)
    x = np.full(eb.N_ELEMENTS, 0.5)
    sens = eb.gain_sensitivities(nom)
    rng = np.random.default_rng(1)
    dev = {"station_setting": rng.uniform(-0.25, 0.25, size=(400, eb.N_ELEMENTS))}
    full = eb._channel_model(x, nom, dev, sens, 1.0)
    f = mag["per_input"]["all_ones"]["ordinate_scale"]
    capped = eb._channel_model(x, nom, dev, sens, f)
    assert np.mean(np.abs(capped)) / np.mean(np.abs(full)) == pytest.approx(
        1.0 / f, rel=0.1
    )


def test_knife_load_cases_include_configured_and_scaled_reference_vectors(
    budget, report, nom
):
    """Every physical preload case is explicit and each scored stall uses its
    own station-dependent spring-bank load over the neutral transfer scale."""
    import spring_mount_geom as mounts

    knife = report["closed_form"]["knife"]
    cases = knife["load_cases"]

    inputs = eb.reference_inputs()
    loads = []
    for name in budget["reference_inputs"]:
        setup = report["closed_form"]["mg-magnifier"]["per_input"][name]
        stations = setup["ordinate_scale"] * inputs[name] * nom.d_max
        case = cases[name]
        poses = [mounts.channel_pose(float(station)) for station in stations]
        forces = [
            nom.spring_initial_tension
            + nom.spring_rate
            * (pose.length_mm - eb.ch_vn_channel_spring_installed_spec.FREE_LENGTH_MM)
            for pose in poses
        ]
        assert case["channel_moment_N_mm"] == pytest.approx(
            sum(
                force * pose.moment_arm_mm
                for force, pose in zip(forces, poses, strict=True)
            )
        )
        assert case["conservative_knife_load_N"] >= case["knife_vertical_load_N"]
        loads.append(case["conservative_knife_load_N"])
        expected_stall = (
            100.0
            * case["conservative_knife_load_N"]
            * knife["assumed_rolling_resistance_mm"]
            / (
                knife["neutral_small_signal_lift_torque_N"]
                * knife["neutral_small_signal_hook_displacement_mm"]
            )
        )
        assert knife["stall_pct_of_one_channel_fs_per_input"][name] == pytest.approx(
            expected_stall
        )

    assert len(set(round(load_n, 9) for load_n in loads)) > 1
    assert knife["worst_required_counter_case"] == max(
        cases, key=lambda name: cases[name]["channel_moment_N_mm"]
    )


def test_lift_vector_is_what_the_procedure_subtracts():
    """A common lift l reads 20*l at k=0 and -l at every ODD k under the machine's
    own 20-element rule, the vector the policy tells the operator to subtract.
    A k=0-only correction would leave l at every odd coefficient."""
    lift = 0.041
    lv = eb.ideal_coefficients(np.full(eb.N_ELEMENTS, lift))
    assert lv[0] == pytest.approx(eb.N_ELEMENTS * lift)
    assert np.allclose(lv[1::2], -lift)
    assert np.allclose(lv[2::2], 0.0, atol=1e-12)


def test_ordinate_terms_move_bars_at_both_ends_of_the_scale_both_ways(nom):
    """#4615: nothing stops a bar at the pivot or at full scale, so a setting
    or land deviation moves an idle bar and a full-scale bar either way:
    -tol and +tol read differently (not folded or clipped onto one side),
    and to first order oppositely. With no one-sided band there is no mean
    for the operator to subtract, so a zero deviation reads error-free."""
    x = eb.reference_inputs()["pair_1_20"]
    sens = eb.gain_sensitivities(nom)
    tol = 0.25
    for end in (x == 0.0, x == 1.0):
        for key in ("station_setting", "rocker_tip_land"):

            def read(offset: float) -> np.ndarray:
                v = np.where(end, offset, 0.0)[None, :]
                return eb._channel_model(x, nom, {key: v}, sens)[0]

            plus, minus = read(tol), read(-tol)
            assert np.max(np.abs(plus)) > 0.05
            assert minus == pytest.approx(-plus, rel=0.05, abs=2e-3)
            assert np.max(np.abs(read(0.0))) < 1e-9


def test_graduation_error_is_shared_by_every_bar_set_at_it(nom, budget):
    """#4614: one stick sets all 20 bars, so a deviation of the zero
    graduation (where every idle bar's stop stands) moves all 18 idle bars of
    the pair input alike, toward the pivot for a graduation off the datum
    end; the live bars' graduations are other ticks. The booked half-width is
    the station table's."""
    import ms_stick_spec

    x = eb.reference_inputs()["pair_1_20"]
    sens = eb.gain_sensitivities(nom)
    zero_tick, frac = eb.stick_tick_bracket(0.0)
    assert frac == pytest.approx(0.0, abs=1e-9)
    live_below, _ = eb.stick_tick_bracket(nom.d_max)
    assert zero_tick not in (live_below, live_below + 1)
    grad = np.zeros((1, eb.STICK_TICK_COUNT))
    grad[0, zero_tick] = 0.05
    land = np.where(x == 0.0, -0.05, 0.0)[None, :]
    np.testing.assert_allclose(
        eb._channel_model(x, nom, {"graduation_position": grad}, sens),
        eb._channel_model(x, nom, {"rocker_tip_land": land}, sens),
        atol=1e-12,
    )
    feat = budget["critical_features"]["graduation_position"]
    assert feat["tolerance"] == pytest.approx(
        ms_stick_spec.GRADUATION_POSITION_TOLERANCE_MM
    )
    assert feat["class"] == "stick"


def test_registration_terms_shift_stations_per_arm_and_common_to_the_stop(nom):
    """#2434: the arm's tip land moves its own bar's every station; the stop's
    end face moves every bar alike (one stop sets all 20), so its draw is one
    column per machine, whatever the other 19 columns hold."""
    x = eb.reference_inputs()["rect_half"]
    sens = eb.gain_sensitivities(nom)
    rng = np.random.default_rng(2434)
    v = rng.uniform(-0.05, 0.05, size=(3, eb.N_ELEMENTS))
    common = np.broadcast_to(v[:, :1], v.shape)

    def read(key: str, dev: np.ndarray) -> np.ndarray:
        return eb._channel_model(x, nom, {key: dev}, sens)

    assert np.array_equal(read("stop_face_square", v), read("rocker_tip_land", common))
    assert not np.allclose(read("rocker_tip_land", v), read("rocker_tip_land", common))
    budget = eb.load_budget()["critical_features"]
    assert budget["rocker_tip_land"]["class"] == budget["stop_face_square"]["class"] == "channel"
    # The fit-up check's .002 feeler is the booked half-width.
    import ms_measuring_stick_assembly_sheet as ms_sheet

    assert budget["stop_face_square"]["tolerance"] == pytest.approx(
        float(ms_sheet.STOP_FACE_FEELER) * 25.4)


def test_axis_dx_is_a_common_machine_draw_matching_exact_kinematics(nom):
    """#849: the drum-to-rocker x offset is shared by all 20 channels (one
    drum shaft and one rocker pivot shaft per machine), so _channel_model draws
    one offset per machine from column 0, and its linearised waveform error
    matches exact deviated kinematics."""
    x = eb.reference_inputs()["rect_half"]
    sens = eb.gain_sensitivities(nom)
    rng = np.random.default_rng(849)
    v = rng.uniform(-0.5, 0.5, size=(3, eb.N_ELEMENTS))
    common = np.broadcast_to(v[:, :1], v.shape)
    actual = eb._channel_model(x, nom, {"axis_dx": v}, sens)
    assert np.array_equal(
        actual, eb._channel_model(x, nom, {"axis_dx": common}, sens)
    )
    # Exact deviated kinematics for draw 0's single machine-wide offset.
    delta = float(v[0, 0])
    shifted = dataclasses.replace(nom, axis_dx=nom.axis_dx + delta)
    base_e = eb.coefficient_errors_pct(
        eb.NominalTrial(nom).readout(
            x, correct_second_harmonic=True, calibrated_stick=True
        ),
        x,
    )
    shifted_e = eb.coefficient_errors_pct(
        eb.NominalTrial(shifted).readout(
            x, correct_second_harmonic=True, calibrated_stick=True
        ),
        x,
    )
    assert np.max(np.abs(actual[0])) > 0.01
    assert actual[0] == pytest.approx(shifted_e - base_e, abs=5e-3)


def test_axis_dx_budget_matches_the_drum_support_and_bracket_stack(budget):
    """#849 (owner ruling 2026-12-12 + PM-30MV envelope): axis_dx books the
    bank-mean common-mode direct pedestal-to-bracket stack across channels
    0..19 (Check 4G pedestal X shift + 8U/9E linear front-to-back bank-mean
    Row 3 offset |(0 + (e_front - e_back))/2| <= BANK_X_LOCATE_BAND +
    pedestal V-drill mandrel bore radial play + back MHA-DT-02 BoreLateral +
    DT-00 Row 6 + CH-00 Row 6 + MHA-CH-08 BoreLateral + F-drill bore radial
    play over MHA-CH-05), rounded up to the thousandth."""
    from _printed_tolerance import printed_band_mm
    import ch_channel_assembly_sheet as ch_sheet
    import ch_pivot_bracket_spec as brk
    import ch_pivot_shaft_spec as pivot_shaft
    import draw_dt_drive_train_assembly as dt_drawing
    import dt_arbor_pedestal_spec as ped_spec
    import dt_cylinder_gear_shaft_spec as arbor_spec
    import dt_drive_train_acceptance_assembly_sheet as dt_acc

    feat = budget["critical_features"]["axis_dx"]
    assert feat["class"] == "channel"
    assert feat["quantity"] == "phase"
    ped_bore_lateral = printed_band_mm(
        ped_spec.DRAWING_PRECISION_BY_NAME["BoreLateral"], unit=ped_spec.UNIT
    )
    ped_mandrel_play = (
        (ped_spec.BORE_DIA + ped_spec.BORE_DIA_BAND[0]) - arbor_spec.SHAFT_DIA
    ) / 2.0
    brk_bore_lateral = printed_band_mm(2, unit=brk.UNIT)
    bore_radial_play = (brk.BORE_DIA + brk.DRILL_GROWTH - pivot_shaft.SHAFT_DIA) / 2.0
    worst = (
        dt_acc.PEDESTAL_X_TRIPWIRE_MM
        + dt_drawing.BANK_X_LOCATE_BAND
        + ped_mandrel_play
        + ped_bore_lateral
        + dt_drawing.BACK_BRACKET_X_LOCATE_BAND
        + ch_sheet.SOUTH_BRACKET_X_BAND_MM
        + brk_bore_lateral
        + bore_radial_play
    )
    assert worst <= feat["tolerance"] < worst + 0.002


def test_counter_spring_catalog_range_gates_every_station_case(
    budget, report, nom, monkeypatch
):
    """A counter capacity between neutral and a high configured bank must fail.

    The former neutral*20 gate passed this boundary; the physical station gate
    rejects the configured case instead of extrapolating a counter pose beyond
    the catalog range.
    """
    import sm_vn_counter_spring_stock_geom as counter_stock
    import spring_mount_geom as mounts

    neutral_stations = np.zeros(eb.N_ELEMENTS)
    loaded_stations = np.full(eb.N_ELEMENTS, nom.d_max)
    neutral = mounts.solve_bank_balance(
        neutral_stations,
        channel_rate_n_per_mm=nom.spring_rate,
        channel_initial_tension_n=nom.spring_initial_tension,
        counter_rate_n_per_mm=nom.counter_rate,
        counter_initial_tension_n=nom.counter_initial_tension,
    )
    loaded = mounts.solve_bank_balance(
        loaded_stations,
        channel_rate_n_per_mm=nom.spring_rate,
        channel_initial_tension_n=nom.spring_initial_tension,
        counter_rate_n_per_mm=nom.counter_rate,
        counter_initial_tension_n=nom.counter_initial_tension,
    )
    assert loaded.channel_moment_n_mm > neutral.channel_moment_n_mm

    max_pose = mounts.counter_pose(counter_stock.MAX_LENGTH_MM)
    boundary_moment = (neutral.channel_moment_n_mm + loaded.channel_moment_n_mm) / 2.0
    boundary_force = boundary_moment / -max_pose.moment_arm_mm
    boundary_rate = (boundary_force - nom.counter_initial_tension) / (
        counter_stock.MAX_LENGTH_MM - counter_stock.FREE_LENGTH_MM
    )
    boundary_nom = dataclasses.replace(nom, counter_rate=boundary_rate)

    old_neutral_force = (
        eb.N_ELEMENTS
        * mounts.channel_force_n(mounts.channel_pose(0.0).length_mm)
        * mounts.channel_pose(0.0).moment_arm_mm
        / -mounts.COUNTER_REFERENCE_POSE.moment_arm_mm
    )
    old_available_force = min(
        mounts.COUNTER_MAXIMUM_LOAD_N,
        nom.counter_initial_tension
        + boundary_rate * (counter_stock.MAX_LENGTH_MM - counter_stock.FREE_LENGTH_MM),
    )
    assert nom.counter_initial_tension <= old_neutral_force <= old_available_force

    monkeypatch.setattr(eb._config, "amplitudes", lambda: loaded_stations.tolist())
    trial = eb.NominalTrial(boundary_nom)
    setups = {
        name: trial.magnifier_setup(eb.reference_inputs()[name])
        for name in budget["reference_inputs"]
    }
    closed_form = eb.closed_form_terms(boundary_nom, budget, setups)
    knife = closed_form["knife"]
    assert knife["load_cases"]["configured_cad"]["static_balance"] is False
    assert (
        knife["load_cases"]["configured_cad"]["counter_setting_inside_length_mm"]
        is None
    )
    assert knife["static_balance"] is False
    assert "configured_cad" in knife["unbalanced_cases"]

    failed_report = {**report, "closed_form": closed_form}
    bad = eb.budget_closes(failed_report)
    assert any("configured_cad" in failure for failure in bad), bad


def test_cam_lobes_stand_vertical_at_crank_home(report, nom):
    """MHA-DT-12 cuts its cam lobe half a tooth pitch clockwise of the crest,
    so the drive train's tooth-in-gap lock leaves every lobe vertical at crank
    home (owner ruling 2026-11-20 on #749, "B"). A lobe on the crest would sit
    the lock's 1.5 deg off: a COMMON cam phase (channel i turns i x faster, so
    no crank index zeroes all 20) whose error h * sum x_i sin(i theta_k) no
    procedure step removes, ~6x the residual's allowance."""
    import channel_frame_geom
    import dt_cylinder_gear_phase_band

    lock = channel_frame_geom.CYLINDER_LOCK_PHASE_DEG
    assert lock == dt_cylinder_gear_phase_band.CAM_LOBE_OFFSET_DEG == 1.5
    # The channel recipes may not import the gear's phase band (its drawing
    # prose would re-key them), so the cam home is pinned to it here: moving
    # the lobe without moving the home fails.
    home = lock - dt_cylinder_gear_phase_band.CAM_LOBE_OFFSET_DEG
    assert channel_frame_geom.CAM_HOME_PHASE_DEG == home
    assert nom.cam_home_deg == channel_frame_geom.CAM_HOME_PHASE_DEG == 0.0
    assert report["nominal"]["cam_home_deg"] == report["cam_home_phase"]["deg"] == 0.0
    th = np.arange(360) * 2.0 * math.pi / 360

    def phase_deg(n):
        u = eb.hook_displacement(th, n.d_max, n)
        c1, s1 = 2 * np.mean(u * np.cos(th)), 2 * np.mean(u * np.sin(th))
        return math.degrees(math.atan2(-s1, -c1))  # the hook reads -cos (crank side)

    on_crest = dataclasses.replace(nom, cam_home_deg=lock)
    assert abs(phase_deg(nom)) < 0.02
    assert phase_deg(on_crest) == pytest.approx(lock, abs=0.02)
    # the analytic size of the leak on the crest: h * sum x sin(i theta_k)
    x = eb.reference_inputs()["all_ones"]
    leak = math.radians(lock) * (np.sin(np.outer(eb.THETA_K, eb.HARMONICS)) @ x)
    crest = eb.nominal_design_errors(
        on_crest, correct_second_harmonic=True, calibrated_stick=True
    )
    assert crest["all_ones"]["max"] == pytest.approx(
        100.0 * np.max(np.abs(leak)) / eb.N_ELEMENTS, rel=0.1
    )
    allowance = report["reserved_allowance"]["nominal_residual_mae"]
    broad = [n for n in crest if n != "pair_1_20"]
    assert max(crest[n]["mae"] for n in broad) > 5 * allowance
    assert report["closure"]["nominal_residual_mae"] < allowance
    assert report["closure"]["total_mae"] < report["benchmark"]["mae_fs_pct"]


def test_cam_fixture_common_phase_is_scored_and_not_credited(budget, report):
    """The cam turning fixture MHA-DT-12-TL-01 turns every lobe by the same
    angle (its hole stations, register and jaw line): a common cam phase,
    recorded under reserved.nominal_residual_mae and scored on top of the
    CAD's lobe-up home. Its leak is h * sum x_i sin(i theta_k) at that angle;
    the closure keeps crediting the CAD residual (delegated ruling 2026-11-17,
    #2361)."""
    import dt_cylinder_gear_tl_cam_fixture_spec as cam_fixture

    home = report["cam_home_phase"]
    deg = budget["reserved"]["nominal_residual_mae"]["fixture_common_cam_phase_deg"]
    assert home["fixture_common_deg"] == deg == 0.47
    assert cam_fixture.PHASE_FIXED_WORST_DEG <= deg
    x = eb.reference_inputs()["all_ones"]
    leak = math.radians(deg) * (np.sin(np.outer(eb.THETA_K, eb.HARMONICS)) @ x)
    assert home["residual_fixture_common"]["all_ones"]["max"] == pytest.approx(
        100.0 * np.max(np.abs(leak)) / eb.N_ELEMENTS, rel=0.1
    )
    cl = report["closure"]
    assert cl["nominal_residual_mae"] < cl["nominal_residual_mae_fixture_common"]


def test_cam_shaft_axis_is_fixed_by_the_frame_not_the_part(nom):
    """A cam or rod-pin deviation moves the part; the shaft axis stays where
    the frame holds it (CAD: X_DRUM / Y_DRIVE), so the rocker settles at a
    different rest angle instead of the axis following the part (Codex round
    28). As designed the rod re-closes from the pin onto the lobe-up home
    centre, so the nominal rocker is level at home."""
    import channel_frame_geom

    assert (nom.axis_dx, nom.axis_dy) == pytest.approx(
        tuple(
            c - p
            for c, p in zip(
                channel_frame_geom.CAM_SHAFT_XY, channel_frame_geom.ROCKER_PIVOT_XY
            )
        )
    )
    zero = np.array([0.0])
    assert abs(eb.rocker_angle(zero, nom)[0]) < 1e-4
    longer = dataclasses.replace(nom, rod=nom.rod + 0.5)
    assert eb.rocker_angle(zero, longer)[0] == pytest.approx(-0.5 / nom.pin_x, rel=0.05)
    assert (longer.axis_dx, longer.axis_dy) == (nom.axis_dx, nom.axis_dy)


def test_minimum_pose_is_cad_gated_without_waiver(budget, report, nom):
    """#748: both the conservative minimum pose and the built pose are natively
    CAD-gated in verify:kinematics, so error_budget.yaml carries no waiver,
    budget_closes passes without one, and ungated poses still fail unconditionally."""
    import copy
    import sh_vn_music_wire_lever_geom

    assert "waive_minimum_pose" not in budget["reserved"]["readout"]
    assert "minimum_pose_waived" not in report

    mag = report["closed_form"]["mg-magnifier"]
    assert mag["minimum_pose_cad_gated"] is True
    assert mag["inputs_at_ungated_pose"] == []
    broad = [n for n in budget["reference_inputs"] if n != "pair_1_20"]
    for name in broad:
        assert nom.lever_r_min - 1e-9 <= mag["per_input"][name]["lever_r"] < nom.lever_r_built
    assert mag["per_input"]["pair_1_20"]["lever_r"] == nom.lever_r_built
    assert eb.budget_closes(report) == []

    # Negative controls: turning off the CAD-gate flag or placing an input
    # outside [lever_r_min, lever_r_built] must fail budget_closes with no waiver.
    ungated_flag = copy.deepcopy(report)
    ungated_flag["closed_form"]["mg-magnifier"]["minimum_pose_cad_gated"] = False
    bad_flag = eb.budget_closes(ungated_flag)
    assert any(b.startswith("magnifier minimum pose is not CAD-gated") for b in bad_flag), bad_flag

    out_of_band = copy.deepcopy(report)
    out_of_band["closed_form"]["mg-magnifier"]["inputs_at_ungated_pose"] = ["all_ones"]
    bad_band = eb.budget_closes(out_of_band)
    assert any("outside the CAD-gated operating band" in b for b in bad_band), bad_band

    built = eb._minimum_pose_wire_estimate(
        dataclasses.replace(nom, lever_r_min=nom.lever_r_built)
    )
    assert built["hook_x_mm"] == pytest.approx(sh_vn_music_wire_lever_geom.HOOK_X)
    assert built["wire_length_mm"] == pytest.approx(sh_vn_music_wire_lever_geom.WIRE_LEN, abs=1e-3)
    assert built["wire_arm_mm"] == pytest.approx(mag["wire_arm_built_mm"])
    assert mag["minimum_pose_wire_estimate"]["hook_x_mm"] < sh_vn_music_wire_lever_geom.HOOK_X
    assert mag["minimum_pose_wire_estimate"]["wire_arm_mm"] == mag["wire_arm_min_mm"]


def test_pen_gain_runs_on_the_wire_moment_arm_not_the_clamp_station(nom):
    """The pen sees the wire's length change per knife-axis rotation, not the
    clamp's distance from the knife. The signed fixture offset and the real
    drum tangent determine that arm. Independent endpoint and finite-rotation
    calculations agree at minimum, built and maximum stations, while full-band
    monotonicity makes the setup's inverse solve well posed."""
    import sh_vn_music_wire_lever_geom
    import mg_output_fixture_geom
    import spring_mount_geom

    # the signed offset is the fixture's, and it points at the knife
    assert nom.hook_offset_x == mg_output_fixture_geom.HOOK_OFFSET_X
    assert nom.hook_offset_x < 0.0
    assert eb.KNIFE_AXIS_XY == (spring_mount_geom.KNIFE[0], spring_mount_geom.KNIFE_CONTACT_Y)
    assert eb.KNIFE_AXIS_XY[0] + nom.lever_r_built + nom.hook_offset_x == pytest.approx(
        sh_vn_music_wire_lever_geom.HOOK_X
    )
    hook, end = eb.wire_rest_run(nom, nom.lever_r_built)
    assert tuple(hook) == pytest.approx(sh_vn_music_wire_lever_geom.WIRE_START)
    assert tuple(end) == pytest.approx(sh_vn_music_wire_lever_geom.WIRE_END)

    # the arm at the built station, from the module's own endpoints
    start, stop = np.array(sh_vn_music_wire_lever_geom.WIRE_START), np.array(sh_vn_music_wire_lever_geom.WIRE_END)
    u = (stop - start) / np.linalg.norm(stop - start)
    rx = start[0] - eb.KNIFE_AXIS_XY[0]
    ry = start[1] - eb.KNIFE_AXIS_XY[1]
    arm_built = abs(rx * u[1] - ry * u[0])
    assert eb.wire_moment_arm(nom, nom.lever_r_built) == pytest.approx(arm_built)
    assert eb.pen_gain(nom, nom.lever_r_built) == pytest.approx(
        eb.pen_gain_per_arm_mm(nom) * arm_built
    )

    # Independently construct each instantaneous tangent run from CAD inputs.
    # Keep that drum endpoint FIXED while rotating the hook: re-solving the
    # tangent after rotation would measure a different path's derivative.
    for radius in (nom.lever_r_min, nom.lever_r_built, nom.lever_r_max):
        start = np.array(
            [
                eb.KNIFE_AXIS_XY[0] + radius + mg_output_fixture_geom.HOOK_OFFSET_X,
                sh_vn_music_wire_lever_geom.HOOK_Y,
                sh_vn_music_wire_lever_geom.HOOK_Z,
            ]
        )
        stop = np.array(sh_vn_music_wire_lever_geom.tangent_end(float(start[0]), float(start[1])))
        pivot = np.array([*eb.KNIFE_AXIS_XY, start[2]])
        radial = start - pivot
        direction = (stop - start) / np.linalg.norm(stop - start)
        endpoint_arm = abs(float(np.cross(radial, direction)[2]))
        arm = eb.wire_moment_arm(nom, radius)
        assert arm == pytest.approx(endpoint_arm, abs=1e-9)
        assert arm != pytest.approx(radius, rel=1e-6)
        assert eb.pen_gain(nom, radius) == pytest.approx(
            eb.pen_gain_per_arm_mm(nom) * endpoint_arm
        )
        for angle in (1e-5, 5e-6):
            cos_angle, sin_angle = math.cos(angle), math.sin(angle)
            hook_plus = pivot + np.array(
                [
                    cos_angle * radial[0] - sin_angle * radial[1],
                    sin_angle * radial[0] + cos_angle * radial[1],
                    radial[2],
                ]
            )
            hook_minus = pivot + np.array(
                [
                    cos_angle * radial[0] + sin_angle * radial[1],
                    -sin_angle * radial[0] + cos_angle * radial[1],
                    radial[2],
                ]
            )
            length_derivative = (
                np.linalg.norm(stop - hook_plus) - np.linalg.norm(stop - hook_minus)
            ) / (2.0 * angle)
            assert abs(length_derivative) == pytest.approx(endpoint_arm, rel=1e-6)
    arm_min = eb.wire_moment_arm(nom, nom.lever_r_min)
    arm_max = eb.wire_moment_arm(nom, nom.lever_r_max)
    # the offset's sign is load-bearing: at the clamp station (offset 0) the
    # built arm grows by more than the offset's size, seen along the wire's
    # horizontal run (the run drops ~6 deg to the drum on the pen-rod line, so
    # the XY arm carries that direction cosine)
    at_clamp = eb.wire_moment_arm(
        dataclasses.replace(nom, hook_offset_x=0.0), nom.lever_r_built
    )
    assert at_clamp - arm_built > -nom.hook_offset_x * math.hypot(u[0], u[1])
    flipped = eb.wire_moment_arm(
        dataclasses.replace(nom, hook_offset_x=-nom.hook_offset_x), nom.lever_r_min
    )
    assert flipped > arm_min

    # monotone over the reachable band, and the inverse solve is exact
    stations = np.linspace(nom.lever_r_min, nom.lever_r_max, 300)
    arms = np.array([eb.wire_moment_arm(nom, s) for s in stations])
    assert np.all(np.diff(arms) > 0.0)
    assert arms[0] == arm_min and arms[-1] == arm_max
    for s in (nom.lever_r_min, 0.5 * (nom.lever_r_min + nom.lever_r_built), nom.lever_r_max):
        assert eb.clamp_radius_for_arm(nom, eb.wire_moment_arm(nom, s)) == pytest.approx(
            s, abs=1e-9
        )
    with pytest.raises(ValueError):
        eb.clamp_radius_for_arm(nom, 0.5 * arm_min)


def test_rod_drive_is_on_the_crank_side(nom):
    """Machine hand: the rod pin sits at -X of the pivot (crank side) while the
    bars ride +X (build_ch_channel_assembly._arc_geometry's -X branch). A +X bar
    therefore reads NEGATIVE at the top of stroke (the lobe lifts the crank
    side), which the procedure absorbs as a sign convention."""
    h = eb.harmonic_content(nom.d_max, nom, null=eb.null_station(nom))
    assert h["c1_cos"] < 0
    assert -1.03 < h["gain_vs_linear"] < -1.0


def test_calibration_table_includes_the_travel_stop(nom):
    """Even a row step that does not divide the travel includes full scale."""
    rows = eb.calibration_table(nom)
    assert rows[0][0] == 0.0 and rows[-1][0] == nom.d_max
    # and when full scale is not a multiple of the row step, the travel stop
    # is still the last row (the bias paragraph quotes rows[-1] as full scale)
    odd = eb.calibration_table(nom, step_mm=5.0)
    assert odd[-1][0] == nom.d_max and odd[-2][0] == 85.0
    assert odd[-1][1:] == pytest.approx(rows[-1][1:])


def test_normalisation_uses_only_observable_units():
    """Step 3 of READOUT.md must be executable from what the operator has:
    pen readings in mm and the two ordinate-unit sums S and C2. A synthetic
    trial with a known pen scale, second harmonics and a lift must come back
    as the set ordinates exactly, with no internal trace unit entering."""
    rng = np.random.default_rng(7)
    x = rng.uniform(0.0, 1.0, eb.N_ELEMENTS)
    lift = 0.03
    x_read = x + lift
    kappa = rng.uniform(0.01, 0.06, eb.N_ELEMENTS)
    s = 3.7  # mm per ordinate unit, unknown to the procedure
    th = eb.THETA_K[:, None] * eb.HARMONICS[None, :]
    readings_mm = s * (np.cos(th) @ x_read + np.cos(2.0 * th) @ (x_read * kappa))
    measured = eb.read_coefficients(readings_mm, x_read, kappa)
    measured -= eb.ideal_coefficients(x_read - x)
    assert np.allclose(measured, eb.ideal_coefficients(x), atol=1e-12)


@pytest.mark.parametrize("name", ("all_ones", "rect_half", "alternating"))
def test_scaled_trial_needs_the_division_to_keep_step_4_a_small_known_vector(
    report, nom, name
):
    """On a trial the pen forced to scale f < 1, the operator sets bars at
    f x_i d_max, reads the pen, and looks up TABLE ordinates at those stations.
    READOUT.md says: divide each by f and use the quotient everywhere. Executed
    literally on each scaled broad trial that matches the model and recovers
    the unscaled coefficients. The raw table ordinates ALSO recover them on a
    perfect machine (the read-vs-set vector absorbs (f - 1) x), but that
    vector is then (1 - f) of the answer, computed from the answer (circular),
    and a real channel-gain error comes out understated by f. With the
    division the vector is the lift-sized known deviation the budget scores."""
    x = eb.reference_inputs()[name]
    f = report["closed_form"]["mg-magnifier"]["per_input"][name]["ordinate_scale"]
    assert 0.0 < f < 1.0
    trial = eb.NominalTrial(nom)
    stations = f * x * nom.d_max
    table = trial.x_read(stations)  # what the operator looks up
    kappa = trial.kappa(stations)
    zero = float(np.mean(trial.trace(stations, eb.PERIOD)))
    readings = trial.trace(stations, eb.THETA_K) - zero  # the pen, any scale
    ideal = eb.ideal_coefficients(x)
    fs = np.max(np.abs(ideal))

    def procedure(r, x_read):
        return eb.read_coefficients(r, x_read, kappa) - eb.ideal_coefficients(
            x_read - x
        )

    divided = procedure(readings, table / f)
    assert np.allclose(divided, trial.readout(x, scale=f), atol=1e-12)
    assert np.max(np.abs(divided - ideal)) / fs < 1e-3
    raw = procedure(readings, table)
    assert np.max(np.abs(raw - ideal)) / fs < 1e-3  # perfect machine: no tell
    # the correction vector step 4 subtracts, as a share of the answer
    small = np.max(np.abs(eb.ideal_coefficients(table / f - x))) / fs
    big = np.max(np.abs(eb.ideal_coefficients(table - x))) / fs
    assert small < big
    # a +1 % gain error on channel 1: the divided procedure reports it in
    # full, the raw one at f of it
    err = np.zeros(eb.N_ELEMENTS)
    err[0] = 0.01
    perturbed = np.zeros_like(readings)
    for j, d, g in zip(eb.HARMONICS, stations, 1.0 + err):
        cyc = trial.one_cycle(float(d))
        perturbed += g * np.interp(
            (j * eb.THETA_K) % (2 * math.pi), trial.grid, cyc, period=2 * math.pi
        )
    perturbed -= float(np.mean(trial.trace(stations, eb.PERIOD)))
    e_div = procedure(perturbed, table / f) - divided
    e_raw = procedure(perturbed, table) - raw
    assert np.max(np.abs(e_div)) > 0.5 * 0.01 * x[0]
    assert np.max(np.abs(e_raw)) / np.max(np.abs(e_div)) == pytest.approx(f, rel=0.05)


def test_timebase_is_scored_on_the_physical_trace(report, nom):
    """Reading off the crank index samples the REAL trace (calibrated
    ordinates, live idle bars, the CAD's 2nd/3rd harmonics) while the
    corrections stay at theta_k. On the broad inputs (now run at the reduced
    ordinate scale the pen forces, where the hook motion's 2nd/3rd harmonics
    are a larger share of the fundamental), the physical term sits a little
    ABOVE the ideal-vector proxy; on the sparse pair the proxy fails outright
    (the 18 idle bars' harmonics), so the gate must score the physical one."""
    tb = report["closed_form"]["timebase"]
    phys, ideal = tb["pct_fs_physical_per_input"], tb["pct_fs_per_rad_rms_ideal_vector"]
    rad_index = math.radians(tb["assumed_crank_index_deg"]) / eb.CRANK_TURNS_PER_PERIOD
    for name in ("all_ones", "alternating"):
        proxy = ideal[name] * rad_index / math.sqrt(3.0)
        assert proxy <= phys[name] < 1.15 * proxy, name
    assert phys["pair_1_20"] > 1.3 * ideal["pair_1_20"] * rad_index / math.sqrt(3.0)
    assert tb["pct_fs"] == phys[tb["worst_input"]]
    # and the mechanism: an off-index read of the nominal trial moves every
    # coefficient by the trace's slope there, an on-index read by nothing
    trial = eb.NominalTrial(nom)
    x = eb.reference_inputs()["all_ones"]
    assert np.allclose(trial.readout(x, theta_error=0.0), trial.readout(x))
    assert (
        np.max(np.abs(trial.readout(x, theta_error=rad_index) - trial.readout(x)))
        > 0.01
    )


def test_monte_carlo_perturbs_the_physical_waveform_not_a_cosine(nom):
    """A gain error delta on channel i scales its second harmonic with its
    fundamental, and the operator's FIXED nominal kappa correction cannot
    remove that: delta * kappa_i * x_i * cos(2 i theta_k) must survive in the
    scatter (Codex round 21). Decompose the model's response to +1.25 % on
    channel 1 into the fundamental term, the normaliser share and that
    residual; the three reproduce it to 1e-4 % FS, and without the residual
    the fit is 10x worse. A zero deviation scores exactly zero (the nominal
    residual is the closure's own term, not scatter)."""
    x = eb.reference_inputs()["all_ones"]
    trial = eb.NominalTrial(nom)
    f = trial.magnifier_setup(x).ordinate_scale
    t = eb.cycle_table(nom)
    st = f * x * nom.d_max
    kappa = np.interp(st, t.stations, t.kappa)
    xr = np.interp(st, t.stations, t.read) / f
    fs = np.max(np.abs(eb.ideal_coefficients(x)))
    sens = eb.gain_sensitivities(nom)
    delta = 0.0125
    dev = {"spring_rate": np.zeros((2, eb.N_ELEMENTS))}
    dev["spring_rate"][0, 0] = 100.0 * delta
    e = eb._channel_model(x, nom, dev, sens, f)
    assert np.max(np.abs(e[1])) < 1e-9  # the zero-deviation row
    e = e[0]
    th = eb.THETA_K
    cos_2 = np.cos(2.0 * np.outer(th, eb.HARMONICS))
    fund = 100.0 * delta * xr[0] * np.cos(th) / fs
    share = (eb.ideal_coefficients(xr) + cos_2 @ (xr * kappa)) / fs
    norm = delta * xr[0] * (1.0 + kappa[0]) / (np.sum(xr) + np.sum(xr * kappa))
    second = 100.0 * delta * xr[0] * kappa[0] * np.cos(2.0 * th) / fs
    fit = fund - 100.0 * norm * share + second
    assert np.max(np.abs(e - fit)) < 2e-4
    assert np.max(np.abs(e - (fund - 100.0 * norm * share))) > 5 * np.max(
        np.abs(e - fit)
    )
    assert np.max(np.abs(second)) > 1e-3


def test_kinematic_deviations_reshape_the_waveform_not_just_its_gain(nom):
    """A cam-eccentricity deviation changes c2/c1 (~ e/L) as well as the
    fundamental, so the operator's nominal kappa row is wrong for that
    channel; the Monte Carlo must sample the DEVIATED cycle for kinematic
    features (Codex round 25). The linearised table reproduces the exact
    deviated kinematics to 1e-6 of the stroke; a pure force-balance feature
    (summing hook arm) leaves the shape alone."""
    grid = eb._READ_GRID
    t = eb.cycle_table(nom)
    dv = eb.cycle_derivatives(nom)
    tol = 0.025
    exact = eb.hook_displacement(
        grid, 44.0, dataclasses.replace(nom, ecc=nom.ecc + tol)
    )
    linear = t.sample(44.0, grid) + tol * dv["ecc"].sample(44.0, grid)
    assert np.max(np.abs(exact - linear)) < 1e-6 * np.max(np.abs(exact))

    def kappa(u):
        return float(np.mean(u * np.cos(2 * grid)) / np.mean(u * np.cos(grid)))

    assert kappa(exact) != pytest.approx(kappa(t.sample(44.0, grid)), rel=1e-4)
    assert "summing_hook_arm" not in eb.WAVEFORM_FIELDS
    assert "summing_hook_arm" not in eb.feature_axes(nom)
    # through the model: an eccentricity draw on channel 1 must leave a
    # second-harmonic residual the fixed kappa correction cannot remove
    x = eb.reference_inputs()["all_ones"]
    f = eb.NominalTrial(nom).magnifier_setup(x).ordinate_scale
    sens = eb.gain_sensitivities(nom)
    dev = {"cam_eccentricity": np.zeros((1, eb.N_ELEMENTS))}
    dev["cam_eccentricity"][0, 0] = tol
    e = eb._channel_model(x, nom, dev, sens, f)[0]
    gain_only = {"spring_rate": np.zeros((1, eb.N_ELEMENTS))}
    gain_only["spring_rate"][0, 0] = 100.0 * (
        eb.hook_displacement(
            grid, f * nom.d_max, dataclasses.replace(nom, ecc=nom.ecc + tol)
        )
        @ np.cos(grid)
        / (eb.hook_displacement(grid, f * nom.d_max, nom) @ np.cos(grid))
        - 1.0
    )
    e_gain = eb._channel_model(x, nom, gain_only, sens, f)[0]
    assert np.max(np.abs(e)) > 0.01  # ~0.29 % gain on one of 20 channels
    assert np.max(np.abs(e - e_gain)) > 1e-4  # the shape term is there
    assert np.max(np.abs(e - e_gain)) < 0.1 * np.max(np.abs(e))  # and second order


def test_position_zones_draw_both_axes_through_the_kinematics(budget, nom):
    """A hole held by a diametral position zone may sit off tangentially as
    well as radially, so the rod pin, bar pin and spring eye draw TWO axes
    (the zone's bounding square), each through the exact kinematics: the
    linearised tangential tables match the exact deviated cycle, the tangential
    response is real and below the radial one (with the shaft axis fixed by
    the frame a radial pin offset also re-leans the rod, so the two are within
    a factor of ~4, not 30), and the Monte Carlo actually samples the second
    column."""
    grid = eb._READ_GRID
    t = eb.cycle_table(nom)
    dv = eb.cycle_derivatives(nom)
    axes = eb.feature_axes(nom)
    assert [f for f, _ in axes["rocker_rod_pin_radius"]] == ["pin_x", "pin_y"]
    assert [f for f, _ in axes["lever_bar_pin_arm"]] == ["bar_pin_arm", "hook_skew"]
    assert [f for f, _ in axes["lever_spring_hook_arm"]] == ["hook_arm", "hook_skew"]
    assert axes["lever_bar_pin_arm"][1][1] == pytest.approx(-1.0 / nom.bar_pin_arm)
    for field, h in (("pin_y", 0.1), ("hook_skew", 0.1 / nom.hook_arm)):
        exact = eb.hook_displacement(
            grid, 44.0, dataclasses.replace(nom, **{field: getattr(nom, field) + h})
        )
        linear = t.sample(44.0, grid) + h * dv[field].sample(44.0, grid)
        assert np.max(np.abs(exact - linear)) < 1e-6 * np.max(np.abs(exact))
    nominal_ac = t.sample(44.0, grid)
    nominal_ac = np.max(np.abs(nominal_ac - nominal_ac.mean()))

    def ac_gain(field, h):
        u = eb.hook_displacement(
            grid, 44.0, dataclasses.replace(nom, **{field: getattr(nom, field) + h})
        )
        return np.max(np.abs(u - u.mean())) / nominal_ac - 1.0

    radial = abs(ac_gain("pin_x", 0.1))
    tangential = abs(ac_gain("pin_y", 0.1))
    assert 0.0 < tangential < radial  # ~0.25x with the shaft axis fixed by the frame
    # the sampler: a tangential-only draw moves the reading, by less than the radial one
    x = eb.reference_inputs()["all_ones"]
    f = eb.NominalTrial(nom).magnifier_setup(x).ordinate_scale
    sens = eb.gain_sensitivities(nom)
    both = np.zeros((2, eb.N_ELEMENTS, 2))
    both[0, 0, 0] = 0.1  # radial on channel 1, draw 0
    both[1, 0, 1] = 0.1  # tangential on channel 1, draw 1
    e = eb._channel_model(x, nom, {"rocker_rod_pin_radius": both}, sens, f)
    assert np.max(np.abs(e[1])) > 1e-5
    assert np.max(np.abs(e[1])) < np.max(np.abs(e[0]))
    mc = eb.monte_carlo(
        {**budget, "monte_carlo": {**budget["monte_carlo"], "draws": 20}},
        nom,
        {
            n: eb.NominalTrial(nom).magnifier_setup(eb.reference_inputs()[n])
            for n in budget["reference_inputs"]
        },
    )
    assert mc["per_feature"]["rocker_rod_pin_radius"]["mae"] > 0


def test_cycle_table_always_ends_at_the_travel_stop(nom):
    """A full scale off the 0.25 mm grid gets the stop APPENDED (a short
    interval), never overwritten onto the last grid row, and the lookup
    brackets stations from the array, so a bar at the stop reads the exact
    full-scale cycle and one inside the short interval interpolates it. The
    table carries on STATION_MARGIN_MM past the stop and below the pivot zero,
    where a drawn bar may stand (#4615); the read ordinate is still 1 at the
    stop."""
    odd = dataclasses.replace(nom, d_max=88.1)
    t = eb.cycle_table(odd)

    def travel(table, d_max):
        return table.stations[(table.stations >= 0.0) & (table.stations <= d_max)]

    assert travel(t, 88.1)[-3:] == pytest.approx([87.75, 88.0, 88.1])
    assert t.stations[0] == pytest.approx(-eb.STATION_MARGIN_MM)
    assert t.stations[-1] == pytest.approx(88.1 + eb.STATION_MARGIN_MM)
    # and a stop just short of the next grid line never gets that line
    # (88.25) generated before it: the grid stops at 88.0, then 88.2
    over = eb.cycle_table(dataclasses.replace(nom, d_max=88.2))
    assert travel(over, 88.2)[-3:] == pytest.approx([87.75, 88.0, 88.2])
    assert np.all(np.diff(over.stations) > 0)
    on_grid = eb.cycle_table(nom).stations
    assert np.count_nonzero(on_grid == nom.d_max) == 1  # no duplicate row
    assert np.all(np.diff(on_grid) > 0)
    grid = eb._READ_GRID
    assert np.allclose(
        t.sample(88.1, grid), eb.hook_displacement(grid, 88.1, odd), atol=1e-12
    )
    stop = int(np.flatnonzero(t.stations == 88.1)[0])
    mid = t.sample(88.05, grid)
    assert np.allclose(mid, 0.5 * (t.cycles[stop - 1] + t.cycles[stop]), atol=1e-12)
    assert t.read[stop] == pytest.approx(1.0)
    assert np.allclose(
        t.sample(-0.5, grid), eb.hook_displacement(grid, -0.5, odd), atol=1e-12
    )
    # the cache is keyed on the STEP too: a coarse diagnostic grid must not be
    # handed back to a caller that asked for the budget's resolution
    coarse = eb.cycle_table(odd, 1.0)
    assert coarse is not eb.cycle_table(odd)
    assert len(coarse.stations) < len(t.stations)
    assert eb.read_table(odd, 1.0)[0].shape == coarse.stations.shape
    assert eb.read_table(odd)[0].shape == t.stations.shape


@pytest.mark.parametrize(
    "deviations",
    [
        {},
        {"ecc": 0.05, "pin_x": -0.05, "pin_y": 0.05},
        {
            "bar_pin_arm": 0.05,
            "hook_arm": -0.05,
            "hook_skew": 0.0005,
            "cam_home_deg": 1.5,
        },
    ],
)
def test_shared_table_rocker_matches_original_station_loop(nom, deviations):
    """Reusing a rocker solve preserves the original exact waveform formula."""
    machine = dataclasses.replace(
        nom,
        d_max=88.1,
        **{field: getattr(nom, field) + delta for field, delta in deviations.items()},
    )
    stations = np.array([0.0, 0.125, 44.0, 88.05, machine.d_max])
    grid = eb._READ_GRID
    grid_before, stations_before = grid.copy(), stations.copy()

    def original_hook(d):
        # Original scalar-station path: independently solve the rocker each
        # time, then evaluate the pre-extraction contact and lever equations.
        tr = eb.rocker_angle(grid, machine)
        k0x, k0y = eb.rest_contact(d, machine)
        kx = k0x * np.cos(tr) - k0y * np.sin(tr)
        ky = k0x * np.sin(tr) + k0y * np.cos(tr)
        # The tilt solver itself is pinned against the bisection by
        # test_lever_tilt_matches_the_bisection_to_rounding.
        beta = eb._lever_tilt(kx, ky, machine)
        s, c = np.sin(beta), np.cos(beta)
        tx = kx - (machine.contact_dx * c - machine.contact_dy * s) + machine.bar_len * s
        ty = ky - (machine.contact_dx * s + machine.contact_dy * c) + machine.bar_len * c
        phi = np.arctan2(ty - machine.fulcrum_dy, machine.fulcrum_dx - tx)
        return machine.hook_arm * np.sin(phi + machine.hook_skew)

    expected = np.array([original_hook(float(d)) for d in stations])
    np.testing.assert_array_equal(eb._cycles_at(stations, machine), expected)
    np.testing.assert_array_equal(
        np.array([eb.hook_displacement(grid, float(d), machine) for d in stations]),
        expected,
    )
    tr = eb.rocker_angle(grid, machine)
    tr_before = tr.copy()
    np.testing.assert_array_equal(
        eb._hook_displacement_at_rocker(grid, tr, float(stations[2]), machine),
        expected[2],
    )
    np.testing.assert_array_equal(tr, tr_before)
    np.testing.assert_array_equal(grid, grid_before)
    np.testing.assert_array_equal(stations, stations_before)


@pytest.mark.parametrize(
    "deviations",
    [
        {},
        {"ecc": 0.05, "pin_x": -0.05, "pin_y": 0.05},
        {"rod": 0.15, "bar_len": -0.15, "contact_dx": 0.1, "cam_home_deg": 1.5},
    ],
)
def test_lever_tilt_matches_the_bisection_to_rounding(nom, deviations):
    """The safeguarded Newton tilt is the root the fifty-step bisection
    brackets, to rounding: at every station from the pivot to the stop, over a
    whole crank cycle, on nominal and deviated machines."""
    machine = dataclasses.replace(
        nom, **{field: getattr(nom, field) + delta for field, delta in deviations.items()}
    )
    tr = eb.rocker_angle(eb._READ_GRID, machine)
    for d in np.linspace(0.0, machine.d_max, 25):
        k0x, k0y = eb.rest_contact(float(d), machine)
        kx = k0x * np.cos(tr) - k0y * np.sin(tr)
        ky = k0x * np.sin(tr) + k0y * np.cos(tr)
        bisected = eb._bisect(
            lambda b: eb._lever_pin_gap(kx, ky, b, machine), -0.4, 0.4, kx.size
        )
        np.testing.assert_allclose(
            eb._lever_tilt(kx, ky, machine), bisected, rtol=0.0, atol=1e-14
        )


def test_lever_tilt_falls_back_to_the_bisection_without_a_sign_change(nom):
    """A contact whose bracket never changes sign gets the bisection's answer
    (its end of the bracket), not an unconverged Newton iterate."""
    far = np.array([1.0e4])
    np.testing.assert_array_equal(
        eb._lever_tilt(far, far, nom),
        eb._bisect(lambda b: eb._lever_pin_gap(far, far, b, nom), -0.4, 0.4, 1),
    )


def test_shared_cycle_brackets_preserve_boundaries_and_do_not_mutate_tables():
    """Shared lookup matches an independent station-first scalar interpolator."""
    stations = np.array([0.0, 0.25, 0.5, 0.6])  # short final station interval
    cycles = np.arange(32, dtype=float).reshape(4, 8)
    cycles = cycles * np.array([1.0, -0.5, 2.0, -1.0])[:, None]
    derivative = cycles[:, ::-1] * 0.375 + np.array([2.0, -5.0, 3.0, 1.0])[:, None]
    zeros = np.zeros(len(stations))
    tables = (
        eb.CycleTable(stations, cycles, cycles.mean(axis=1), zeros, zeros),
        eb.CycleTable(
            stations.copy(), derivative, derivative.mean(axis=1), zeros, zeros
        ),
    )
    d = np.array([-0.1, 0.0, 0.125, 0.25, 0.4, 0.5, 0.55, 0.6, 0.9])[:, None, None]
    period = 2.0 * math.pi
    angles = np.array(
        [
            -2.0 * period - 0.1,
            -period,
            -math.pi / 4.0,
            0.0,
            math.pi / 4.0,
            3.0 * math.pi / 8.0,
            np.nextafter(period, 0.0),
            period,
            4.0 * period + 0.123,
        ]
    )
    alpha = angles[None, :, None] + np.array([-0.37, 0.0, 0.29])[None, None, :]
    inputs_before = (d.copy(), alpha.copy())
    arrays = [
        array
        for table in tables
        for array in (table.stations, table.cycles, table.mean, table.read, table.kappa)
    ]
    arrays_before = [array.copy() for array in arrays]
    brackets = tables[0]._sample_brackets(d, alpha)
    assert brackets[0].shape == d.shape
    assert brackets[1].shape == d.shape  # station work is not repeated per angle

    def oracle(table, station, angle):
        # Interpolate each angle column along the station axis first, including
        # np.interp's endpoint clamps; then wrap a final copy of angle zero.
        row = [
            np.interp(station, table.stations, column)
            for column in table.cycles.T
        ]
        grid = np.arange(len(row) + 1) * period / len(row)
        return np.interp(angle % period, grid, [*row, row[0]])

    full_d, full_alpha = np.broadcast_arrays(d, alpha)
    for table in tables:
        expected = np.empty(full_d.shape)
        for index in np.ndindex(expected.shape):
            expected[index] = oracle(table, full_d[index], full_alpha[index])
        shared = table._sample_with_brackets(brackets)
        np.testing.assert_allclose(shared, expected, rtol=0.0, atol=1e-12)
        np.testing.assert_array_equal(shared, table.sample(d, alpha))
        np.testing.assert_allclose(
            table.sample(0.55, angles),
            [oracle(table, 0.55, angle) for angle in angles],
            rtol=0.0,
            atol=1e-12,
        )
    for actual, before in zip((d, alpha), inputs_before):
        np.testing.assert_array_equal(actual, before)
    for actual, before in zip(arrays, arrays_before):
        np.testing.assert_array_equal(actual, before)


@pytest.mark.parametrize("different_grid", ["stations", "angles"])
def test_read_draws_rejects_derivative_tables_on_a_different_grid(different_grid):
    """A derivative cannot silently reuse indices for a different cycle grid."""
    stations = np.array([0.0, 0.25, 0.4])
    zeros = np.zeros(len(stations))
    t = eb.CycleTable(stations, np.ones((3, 8)), zeros, zeros, zeros)
    other_stations = stations.copy()
    if different_grid == "stations":
        other_stations[1] += 0.01
    columns = 9 if different_grid == "angles" else 8
    derivative = eb.CycleTable(
        other_stations, np.ones((3, columns)), zeros, zeros, zeros
    )
    x = np.ones(eb.N_ELEMENTS)
    gains = x[None, :]
    with pytest.raises(ValueError):
        eb._read_draws(
            x,
            t,
            gains,
            np.zeros_like(gains),
            np.full_like(gains, 0.2),
            x,
            np.zeros_like(x),
            {"ecc": (derivative, gains)},
        )


def test_idle_bars_are_physically_live_in_the_monte_carlo(nom):
    """A bar at the stick zero still moves (~0.028 of a full-scale bar), so a
    gain deviation on an IDLE channel must move the reading, since the nominal lift
    the operator subtracts does not know about that channel's own spring. On
    the two-channel input the 18 idle bars sum to ~0.5 of the 2.5 the machine
    reports at k=0, so a coherent +1.25 % on them rescales the two live bars
    through the normaliser by ~0.25 % FS, as large as the same deviation on
    the live bars themselves; a model that idles them at zero scores 0."""
    x = eb.reference_inputs()["pair_1_20"]
    sens = eb.gain_sensitivities(nom)
    idle = (x == 0.0)[None, :]
    on_idle = eb._channel_model(
        x, nom, {"spring_rate": np.where(idle, 1.25, 0.0)}, sens
    )[0]
    on_live = eb._channel_model(
        x, nom, {"spring_rate": np.where(idle, 0.0, 1.25)}, sens
    )[0]
    assert np.max(np.abs(on_idle)) > 0.1
    assert np.max(np.abs(on_idle)) == pytest.approx(np.max(np.abs(on_live)), rel=0.05)


def test_readout_term_counts_the_normalising_read(report):
    """Every coefficient is divided by the pen-read k=0 value, so its error
    carries that read too, scaled by the PHYSICAL r_k/r_0: an input whose k=20
    term nearly equals its k=0 (the lifted square; the second harmonic riding
    r_0 keeps the ratio just under 1) pays for it, all-ones (r_k/r_0 <= 0.05)
    barely. The reported worst single coefficient is the ABSOLUTE bound
    delta(1 + |a_k|) (both reads extreme and opposing), since an RSS of the
    two half-widths is neither a bound nor a quantile of their difference."""
    ro = report["closed_form"]["readout"]
    one = ro["one_reading_pct_fs_per_input"]
    mae = ro["pct_fs_per_input"]
    bound = ro["pct_fs_worst_coefficient_abs_bound"]
    assert 0.8 < ro["normaliser_share_max_abs"]["alternating"] < 1.0
    a_max = ro["normaliser_share_max_abs"]["alternating"]
    assert bound["alternating"] / one["alternating"] == pytest.approx(
        1.0 + a_max, rel=1e-6
    )
    assert bound["all_ones"] / one["all_ones"] == pytest.approx(1.0, abs=0.06)
    # MAE of |own - a * normaliser| for uniform reads: delta/2 at a=0, 2 delta/3 at a=1
    assert mae["all_ones"] / one["all_ones"] == pytest.approx(0.5 * 20 / 21, rel=0.01)
    assert mae["alternating"] > mae["all_ones"]
    assert mae["alternating"] / one["alternating"] < 2.0 / 3.0
    # the bound is above the MAE and above the joint draw's own reading term
    for name in one:
        assert bound[name] > mae[name]


def test_stick_division_is_the_configured_scale_the_builder_engraves():
    """Configured divisions and tick count preserve the engraved end margin."""
    import ms_stick_geom

    configured = float(eb._config.machine("amplitude", "stick_division_spacing_mm"))
    assert ms_stick_geom.DIVISION_SPACING == configured
    assert ms_stick_geom.DIVISION_COUNT == int(
        eb._config.machine("amplitude", "stick_division_count")
    )
    assert ms_stick_geom.MINOR_SPACING == configured / int(
        eb._config.machine("amplitude", "stick_minor_per_division")
    )
    assert eb.STICK_DIVISION_MM == configured
    # the engraved span follows the configured COUNT, so the last tick keeps
    # its end margin instead of running off a longer/shorter scale
    import ms_stick_spec as stick

    assert stick.SCALE_SPAN == (ms_stick_geom.DIVISION_COUNT - 1) * configured
    assert stick.SCALE_START_X == (
        stick.BODY_LENGTH - stick.SCALE_SPAN - stick.SCALE_END_MARGIN
    )


def test_reserved_terms_are_scored_on_the_worst_broad_input(report):
    """The gated readout and knife values must be the worst BROAD input, not
    the all-ones one nor the sparse pair (reported, not gated). The readout
    term converts one reading through s = r_0/(S + C_2): its per-input value
    is proportional to (S + C_2)/sum x, so the pair (whose 18 idle bars lift
    S well above sum x) reads highest and is excluded."""
    cf = report["closed_form"]
    knife, ro = cf["knife"], cf["readout"]
    assert knife["pct_fs"] == pytest.approx(
        max(v for n, v in knife["pct_fs_per_input"].items() if n != "pair_1_20")
    )
    assert knife["pct_fs_per_input"]["pair_1_20"] > knife["pct_fs"]
    assert ro["pct_fs"] == pytest.approx(
        max(v for n, v in ro["pct_fs_per_input"].items() if n != "pair_1_20")
    )
    assert ro["pct_fs_per_input"]["pair_1_20"] > ro["pct_fs"]


def test_reference_inputs_stay_on_the_lifting_side():
    """build_ch_channel_assembly rejects amplitude_mm < 0, so no reference input may
    put a bar at a negative station."""
    for name, x in eb.reference_inputs().items():
        assert np.all(x >= 0.0), name


def test_cone_phase_follows_gear_ratio_key_lever_and_bond_comb(budget):
    """Owner decision C1 keyed (2026-11-09, PR #1992): the keyed gears turn by
    half their keyway clearance over the key's lowest top less the edge break
    and are indexed off the keyway; the bonded T006..T024 carry no key play,
    only their tooth space's play about the phasing comb's blade, a pitch arc
    over each gear's pitch radius, and T030's keyway clock, which the comb
    seated on T030 carries into each as T030's cam phase.  No term carries a
    residual."""
    import cone_land_key
    import dt_cone_gear_spec
    import dt_cone_gear_tl_phasing_comb_spec as comb
    import cone_shaft_land_bands
    import gear_seat_fit

    profiles = eb.phase_profiles()
    assert set(profiles) == {
        "cam_phase", "mesh_lag_spread", "cone_flat_clock", "cone_key_play",
        "cone_tip_bond_clock",
    }
    clock = budget["critical_features"]["cone_flat_clock"]["tolerance"]
    key_play = budget["critical_features"]["cone_key_play"]["tolerance"]
    bond = budget["critical_features"]["cone_tip_bond_clock"]["tolerance"]
    # The keyway and the phase-0 tooth share the front view's drawn
    # centreline; the keyed sheets print the clock on the keyway's leader (owner ruling
    # 2026-11-30, option B: 1.15 deg, the kit's stack past the title block).
    import dt_cone_gear_callouts

    assert clock == dt_cone_gear_callouts.KEYWAY_CLOCK_DEG
    way_lo, way_hi = cone_land_key.KEYWAY_SIDE_CLEARANCE_MM
    assert key_play == pytest.approx((way_hi - way_lo) / 2.0)
    # The booked bound is the phasing comb's proved worst phase, rounded up
    # to the thousandth (owner ruling 2026-11-09: comb at shop rows).
    worst = max(comb.PHASE_ERROR_MM.values())
    assert worst <= bond < worst + 0.001
    edge_break = _config.title_block("edge_break")
    lever_loss = max(edge_break["radius_mm"], edge_break["chamfer_max_mm"])
    land_band = cone_shaft_land_bands.SECTION_DIA_BANDS[dt_cone_gear_spec.KEYED_LAND]
    land_upper, _ = land_band
    radius_hi = (cone_land_key.LAND_DIA_MM + land_upper) / 2.0
    s_nominal, size = cone_land_key.KEYSEAT_S_MM, cone_land_key.KEY_SIZE_MM
    _, s_lower = cone_land_key.KEYSEAT_S_BAND
    _, key_lower = cone_land_key.KEY_STOCK_BAND
    key_lever = (s_nominal + s_lower - radius_hi) + (size + key_lower) - lever_loss
    _, bore_upper = gear_seat_fit.seat_bore_band(land_band)
    assert key_lever > (cone_land_key.LAND_DIA_MM + bore_upper) / 2.0
    way_mean = (way_lo + way_hi) / 2.0
    key_per_unit, _ = profiles["cone_key_play"]
    bond_per_unit, _ = profiles["cone_tip_bond_clock"]
    for key, (_, residual) in profiles.items():
        assert not np.any(residual), key
    for index in range(eb.N_ELEMENTS):
        teeth = 6 * (index + 1)
        ratio = teeth / 120.0
        if teeth in dt_cone_gear_spec.KEYED_TEETH:
            assert profiles["cone_flat_clock"][0][index] * clock == pytest.approx(
                math.radians(clock) * ratio
            )
            assert bond_per_unit[index] == 0.0
            for clearance in (way_lo, way_hi):
                phase = (clearance - way_mean) * key_per_unit[index]
                expected = (clearance - way_mean) / (2.0 * key_lever) * ratio
                assert phase == pytest.approx(expected, abs=1e-12)
            continue
        assert profiles["cone_flat_clock"][0][index] * clock == pytest.approx(
            math.radians(clock) * comb.REFERENCE_TEETH / 120.0
        )
        assert eb.phase_draw_columns()["cone_flat_clock"][index] == (
            comb.REFERENCE_TEETH // 6 - 1
        )
        assert key_per_unit[index] == 0.0
        assert bond_per_unit[index] == pytest.approx(
            1.0 / (60.0 * dt_cone_gear_spec.MODULE_MM)
        )


def test_bonded_gears_turn_with_t030s_clock_draw(nom):
    """The phasing comb seats on T030's phase-0 tooth, so one T030 keyway
    clock draw turns T006..T030 alike, by T030's cam phase, and the bonded
    gears' own columns of that draw turn nothing (Codjiflo, PR #2459)."""
    x = np.zeros(eb.N_ELEMENTS)
    x[[0, 19]] = 1.0  # T006 (bonded) and T120 (keyed)
    sens = eb.gain_sensitivities(nom)

    def error(column: int) -> np.ndarray:
        clock = np.zeros((1, eb.N_ELEMENTS))
        clock[0, column] = 1.0
        return eb._channel_model(x, nom, {"cone_flat_clock": clock}, sens)

    assert np.max(np.abs(error(0))) < 1e-12
    t030 = error(4)
    t = eb.cycle_table(nom)
    stations = x * nom.d_max
    read = np.interp(stations, t.stations, t.read)
    kappa = np.interp(stations, t.stations, t.kappa)
    phi = np.zeros((1, eb.N_ELEMENTS))
    phi[0, :5] = math.radians(1.0) * 30.0 / 120.0
    gains = np.ones((1, eb.N_ELEMENTS))
    measured = eb._read_draws(x, t, gains, phi, stations[None, :], read, kappa)
    base = eb._read_draws(
        x, t, gains, np.zeros_like(phi), stations[None, :], read, kappa
    )
    expected = 100.0 * (measured - base) / np.max(np.abs(eb.ideal_coefficients(x)))
    assert np.max(np.abs(t030)) > 0.0
    assert t030 == pytest.approx(expected, abs=1e-9)


def test_bond_phase_propagates_through_physical_readout(nom):
    """A pair holding a bonded and a keyed gear retains the bonded gear's
    phasing-comb blade play through the physical readout."""
    x = np.zeros(eb.N_ELEMENTS)
    x[[0, 19]] = 1.0  # T006 (bonded) and T120 (keyed)
    bond = np.zeros((1, eb.N_ELEMENTS))
    bond[0, 0] = 0.0762
    dev = {"cone_tip_bond_clock": bond}
    actual = eb._channel_model(x, nom, dev, eb.gain_sensitivities(nom))
    t = eb.cycle_table(nom)
    stations = x * nom.d_max
    read = np.interp(stations, t.stations, t.read)
    kappa = np.interp(stations, t.stations, t.kappa)
    profiles = eb.phase_profiles()
    phi = sum(
        v * profiles[key][0] + profiles[key][1] for key, v in dev.items()
    )
    gains = np.ones((1, eb.N_ELEMENTS))
    measured = eb._read_draws(
        x, t, gains, phi, stations[None, :], read, kappa
    )
    base = eb._read_draws(
        x, t, gains, np.zeros_like(phi), stations[None, :], read, kappa
    )
    expected = 100.0 * (measured - base) / np.max(
        np.abs(eb.ideal_coefficients(x))
    )
    assert np.max(np.abs(actual)) > 0.0
    assert actual == pytest.approx(expected, abs=1e-9)


def test_drawing_limits_agree_with_the_budget(budget):
    """Manufacturing tolerance values and derived fit limits agree with the budget."""
    import ch_channel_lever_spec
    import dt_cylinder_gear_phase_band
    import dt_cylinder_gear_spec
    import dt_cylinder_gear_tl_cam_fixture_spec as cam_fixture
    import ch_rocker_arm_spec
    import sm_summing_lever_spec

    feats = budget["critical_features"]
    assert dt_cylinder_gear_spec.ECCENTRICITY_TOLERANCE_MM == pytest.approx(
        feats["cam_eccentricity"]["tolerance"]
    ), "cylinder-gear drawing carries a different eccentricity tolerance"
    assert dt_cylinder_gear_spec.CAM_PHASE_TOLERANCE_DEG == pytest.approx(
        feats["cam_phase"]["tolerance"]
    ), "cylinder-gear spec carries a different gear-to-gear cam-phase tolerance"
    # MHA-DT-12 prints NotchPhase wider than cam_phase: the cam turning
    # fixture holds each gear's own phase inside cam_phase (gear to gear) and
    # adds a phase common to all 20, which the reserved block records; the
    # print holds every gear's worst total (delegated ruling 2026-11-17, #2361).
    common = budget["reserved"]["nominal_residual_mae"]["fixture_common_cam_phase_deg"]
    band = dt_cylinder_gear_phase_band.NOTCH_PHASE_TOLERANCE_DEG
    assert cam_fixture.PHASE_PER_PART_WORST_DEG <= feats["cam_phase"]["tolerance"]
    assert cam_fixture.PHASE_FIXED_WORST_DEG <= common
    assert cam_fixture.PHASE_TOTAL_WORST_DEG <= band
    assert band <= feats["cam_phase"]["tolerance"] + common
    # every +/- arm tolerance is held by a diametral position zone of twice it
    for feature, spec_module, key in (
        ("summing_hook_arm", sm_summing_lever_spec, "spring-hole pattern position"),
        ("rocker_rod_pin_radius", ch_rocker_arm_spec, "rod-pin hole position"),
    ):
        zone = float(spec_module.GEOMETRIC_TOLERANCES_MM[key])
        assert zone == pytest.approx(2.0 * feats[feature]["tolerance"]), (
            f"{spec_module.__name__} {key!r} zone {zone} is not twice the budget's "
            f"+/-{feats[feature]['tolerance']} on {feature}"
        )
    # the channel lever prints its two arms as +/- locations from the fulcrum bore
    for feature, tolerance in (
        ("lever_bar_pin_arm", ch_channel_lever_spec.BAR_PIN_X_TOLERANCE),
        ("lever_spring_hook_arm", ch_channel_lever_spec.LEVER_SPRING_X_TOLERANCE),
    ):
        assert tolerance == pytest.approx(feats[feature]["tolerance"]), (
            f"channel lever {feature} prints +/-{tolerance}, the budget allocates "
            f"+/-{feats[feature]['tolerance']}"
        )
    backlash_lo, backlash_hi = eb._config.fit("gear_mesh", "backlash_mm")
    pitch_r = (
        eb.dt_cylinder_gear_spec.TEETH
        / (2.0 * eb.dt_cylinder_gear_spec.DIAMETRAL_PITCH)
        * 25.4
    )
    spread_deg = math.degrees((backlash_hi - backlash_lo) / 2.0 / pitch_r)
    assert budget["critical_features"]["mesh_lag_spread"]["tolerance"] == pytest.approx(
        spread_deg, abs=0.01
    )


def test_unsupported_distribution_fails_loud(budget, nom):
    """A distribution the model does not implement raises instead of sampling uniform."""
    bad = {**budget, "monte_carlo": {**budget["monte_carlo"], "distribution": "normal"}}
    trial = eb.NominalTrial(nom)
    setups = {
        n: trial.magnifier_setup(eb.reference_inputs()[n])
        for n in budget["reference_inputs"]
    }
    with pytest.raises(ValueError):
        eb.monte_carlo(bad, nom, setups)


def test_setup_class_deviations_are_redrawn_per_trial(budget, nom, monkeypatch):
    """`class: channel` is the machine's deviation (one draw shared by every
    trial); `class: setup` (station setting) is re-introduced each time the
    operator resets the bars. Two trials of the SAME input must therefore see
    identical channel-class errors draw for draw, and different setup-class
    ones; otherwise the pooled worst coefficient models one setting pattern
    reused across trials."""
    base = eb.reference_inputs()
    monkeypatch.setattr(
        eb, "reference_inputs", lambda: {**base, "twin": base["all_ones"]}
    )
    small = {
        **budget,
        "monte_carlo": {**budget["monte_carlo"], "draws": 50},
        "reference_inputs": ["all_ones", "twin", "pair_1_20"],
    }
    trial = eb.NominalTrial(nom)
    setups = {
        n: trial.magnifier_setup(eb.reference_inputs()[n])
        for n in small["reference_inputs"]
    }
    seen = {}

    real = eb._channel_model

    def spy(x, nom_, dev, sens, scale):
        seen.setdefault(len(seen), {k: v.copy() for k, v in dev.items()})
        return real(x, nom_, dev, sens, scale)

    monkeypatch.setattr(eb, "_channel_model", spy)
    eb.monte_carlo(small, nom, setups)
    channel = [
        k for k, f in small["critical_features"].items() if f["class"] == "channel"
    ][0]
    per_feature = [v for v in seen.values() if set(v) == {channel}]
    assert np.array_equal(
        per_feature[0][channel], per_feature[1][channel]
    )  # all_ones, twin
    setup = [v for v in seen.values() if set(v) == {"station_setting"}]
    assert not np.array_equal(setup[0]["station_setting"], setup[1]["station_setting"])
    bad = {
        **small,
        "critical_features": {
            **small["critical_features"],
            "station_setting": {
                **small["critical_features"]["station_setting"],
                "class": "operator",
            },
        },
    }
    with pytest.raises(ValueError):
        eb.monte_carlo(bad, nom, setups)

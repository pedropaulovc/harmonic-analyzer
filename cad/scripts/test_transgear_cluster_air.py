"""The disc cluster's stack and nut fit-up (#2124; owner ruling 2026-11-30,
#3902, design F): lengths, end float, recess and the two air stacks,
re-derived from their source specs."""

from __future__ import annotations

import math

import pytest

import build_pd_paper_drive_assembly as ASSEMBLY
import dt_feeler_leaves as LEAVES
import pd_cluster_air as AIR
import pd_rack_pinion_spec as DISC
import pd_transgear_disc_hub_spec as HUB
import pd_transgear_front_nut_spec as NUT
import pd_transgear_pin_spec as PIN
import pd_transgear_rear_bushing_spec as REAR_BUSHING
import pd_transgear_thrust_washer_spec as WASHER
import transgear_cluster_fit as FIT
from _printed_tolerance import printed_band_mm
from pd_cluster_stack_band import FIT_LENGTH_BAND_IN

FIT_LENGTHS = (FIT.PH, FIT.TR, FIT.FW, FIT.OL, FIT.TL, FIT.LHUB, FIT.LRB)
SETTING_SOURCES = (FIT.FLOAT_WINDOW_LABEL, "front nut tilt on the tail thread")


def _worst(chain, sign):
    return sum(s * nominal - sign * band for (_, nominal, band), s in chain)


def test_stack_lengths_print_their_bands():
    """The knob train and the lengths that set the recess, the disc's station
    or the airs print +/-.001: the rear bushing sets the disc's station
    (owner ruling 2026-11-30, #3902, design F). The
    MHA-PD-17 spigot length, whose title-block band the collar air still
    clears (delegated ruling D21, 2026-11-25), prints at the title block."""
    assert FIT_LENGTH_BAND_IN == pytest.approx(0.0254)  # .001 in
    for label, _, band in FIT_LENGTHS:
        assert band == pytest.approx(FIT_LENGTH_BAND_IN), label
    assert FIT.SP[2] == printed_band_mm(3, unit=HUB.UNIT)
    assert (FIT.HUB_LENGTH, FIT.REAR_BUSHING_LENGTH) == (
        pytest.approx(8.9916),  # .354: the hub ends at its Ø.54 step
        pytest.approx(5.5626),  # .219
    )
    assert HUB.HUB_LENGTH == FIT.HUB_LENGTH
    assert REAR_BUSHING.LENGTH == FIT.REAR_BUSHING_LENGTH
    assert REAR_BUSHING.LENGTH_BAND == FIT.LENGTH_BAND
    assert REAR_BUSHING.LENGTH_PLACES == 3
    assert not REAR_BUSHING.REFERENCE_DIMENSIONS
    assert HUB.HUB_LENGTH_PLACES == 3
    # The hub's one REF is its spigot diameter, turned to the MHA-PD-06 disc's
    # reamed bore (made to fit); its overall length prints its band.
    assert HUB.REFERENCE_DIMENSIONS == frozenset({"SpigotDia"})


def test_nut_window_sets_the_end_float_on_one_feeler_leaf_each_end():
    """The nut is run up to .008-.014 off the washer, cluster rearward; each
    end of the window is one leaf of the owned Pittsburgh set, and the disc's
    end float is the set gap plus the recess, never under the floor."""
    low, high = FIT.FLOAT_RANGE
    assert low == FIT.END_FLOAT_MIN == pytest.approx(0.008 * 25.4)
    assert high == pytest.approx(0.014 * 25.4)
    assert FIT.FLOAT_WINDOW == pytest.approx(high - low)
    for end in (low, high):
        assert round(end / LEAVES.MM_PER_IN, 4) in LEAVES.LEAVES_IN
    assert low <= FIT.FLOAT_MODEL < high
    assert FIT.END_FLOAT_RANGE == pytest.approx(
        (low + FIT.RECESS_RANGE[0], high + FIT.RECESS_RANGE[1])
    )
    assert FIT.END_FLOAT_RANGE[0] >= FIT.END_FLOAT_MIN
    assert FIT.END_FLOAT_MODEL == pytest.approx(FIT.FLOAT_MODEL + FIT.RECESS_NOMINAL)


def test_model_pose_is_cluster_rearward_with_the_set_gap():
    """The model hangs the cluster rearward: the rear bushing on the arm's
    front face, the sleeve on it, the washer on the nose, the model's gap,
    then the nut, the pin's domed tip proud of the nut's front face."""
    assert FIT.REAR_BUSHING_REAR_Z == FIT.ARM_FRONT_Z
    assert FIT.SLEEVE_REAR_Z == pytest.approx(FIT.ARM_FRONT_Z - FIT.REAR_BUSHING_LENGTH)
    assert FIT.WASHER_REAR_Z == FIT.NOSE_Z
    assert FIT.WASHER_FRONT_Z == pytest.approx(FIT.NOSE_Z - WASHER.THICKNESS)
    assert FIT.NUT_REAR_Z == pytest.approx(FIT.WASHER_FRONT_Z - FIT.FLOAT_MODEL)
    assert FIT.NUT_REAR_Z == pytest.approx(FIT.ARM_REAR_Z - FIT.NUT_REAR_STATION)
    lo, hi = FIT.NUT_REAR_STATION_RANGE
    assert lo <= FIT.NUT_REAR_STATION <= hi
    assert PIN.TIP_MACHINE_Z < FIT.NUT_REAR_Z - NUT.LENGTH
    assert ASSEMBLY.REAR_BUSHING_Z0 == FIT.REAR_BUSHING_REAR_Z
    assert ASSEMBLY.WASHER_Z0 == FIT.WASHER_REAR_Z
    assert ASSEMBLY.NUT_Z0 == FIT.NUT_REAR_Z


def test_hub_never_stands_proud_of_the_nose():
    least = _worst(FIT.RECESS_CHAIN, 1)
    assert FIT.RECESS_RANGE[0] == pytest.approx(least)
    assert least >= -1e-9


def test_mha_pd_00_feels_the_air_its_feeler_accepted_sources_close():
    """Owner rulings 2026-11-08 (#2144 items 3.2 and 4.1) and the MHA-PD-10
    step face route: the hub spigot end (⊥ .002 since #4372), the sleeve step
    face and MHA-PD-18's pin bore S print their frames, and their collar-air terms are accepted by
    MHA-PD-00's .004 feeler (re-face the step if short, which sets back a
    disc on a tilted S too). Delegated ruling 2026-11-30 (Main), #3902 (1):
    the locked nut's tilt and its feeler window are accepted the same way,
    the acceptance read after the nut is locked. The stack gate drops them;
    with them the air is under the floor, which is why the feeler check
    carries it."""
    import paper_drive_arm_registration as registration
    import pd_transgear_disc_hub_spec as hub

    assert hub.GEOMETRIC_TOLERANCES_IN["spigot end perpendicularity to bore"] == ".002"
    assert AIR.ASSEMBLY_ACCEPTED_COLLAR_SOURCES == {
        "sleeve step face perpendicularity",
        "hub spigot end perpendicularity",
        "pin S projected axis zone",
        *SETTING_SOURCES,
    }
    every = AIR.COLLAR_AIR_UNACCEPTED
    assert set(every.terms) - set(AIR.COLLAR_AIR.terms) == AIR.ASSEMBLY_ACCEPTED_COLLAR_SOURCES
    assert every.terms["hub spigot end perpendicularity"] == pytest.approx(
        AIR.SPIGOT_SLOPE * AIR.Q_FROM_DISC_AXIS
    )
    assert AIR.S_ZONE_TILT == pytest.approx(
        math.atan(registration.S_AXIS_ZONE_DIAMETER_MM / registration.S_PROJECTED_HEIGHT_MM)
    )
    assert every.terms["pin S projected axis zone"] == pytest.approx(
        AIR.S_ZONE_TILT * AIR.DISC_TILT_LEVER
    )
    assert every.terms[FIT.FLOAT_WINDOW_LABEL] == pytest.approx(FIT.FLOAT_WINDOW)
    assert every.terms["front nut tilt on the tail thread"] == pytest.approx(
        NUT.TILT_MAX * AIR.NUT_TILT_REACH
    )
    assert every.statistical_mm < AIR.COLLAR_AIR_MIN
    assert AIR.COLLAR_AIR.statistical_mm >= AIR.COLLAR_AIR_MIN
    assert AIR.COLLAR_AIR_MIN == pytest.approx(0.004 * 25.4)


def test_collar_air_is_the_statistical_stack():
    stack = AIR.COLLAR_AIR
    clearances = sum(
        v for k, v in stack.terms.items() if k in AIR.IN_SERVICE_CLEARANCES
    )
    tolerances = [v for k, v in stack.terms.items() if k in AIR.INDEPENDENT_TOLERANCES]
    assert len(tolerances) + sum(
        k in AIR.IN_SERVICE_CLEARANCES for k in stack.terms
    ) == len(stack.terms)
    expected = stack.nominal_mm - clearances - math.sqrt(sum(v * v for v in tolerances))
    assert stack.statistical_mm == pytest.approx(expected)
    assert stack.nominal_mm == pytest.approx(FIT.M_FWD_NOMINAL)
    assert stack.statistical_mm >= AIR.COLLAR_AIR_MIN
    # The study's caveats are budgeted, not left out: the gated stack charges
    # the first four, and the S zone stands in the every-source stack MHA-PD-00's
    # feeler accepts.
    for source in (
        "hub rock on the sleeve boss",
        "sleeve cocking on the pin",
        "knob journal tilt in the plate bore",
        "knob K projected axis zone",
    ):
        assert stack.terms[source] > 0.0, source
    assert AIR.COLLAR_AIR_UNACCEPTED.terms["pin S projected axis zone"] > 0.0
    for label, _, band in (term for term, _ in FIT.M_FWD_CHAIN):
        assert stack.terms[label] == band
    # Service motions add arithmetically; only made sizes and what a setting
    # leaves are RSS'd: the hub, clamped on the sleeve's flat by its set
    # screw, and the locked nut are residuals of settings (delegated ruling
    # 2026-11-30 (Main), #3902; tolerance-policy.md basis after_setting).
    assert "arm plate loaded-seat change" in AIR.IN_SERVICE_CLEARANCES
    for source in ("hub rock on the sleeve boss", *SETTING_SOURCES):
        assert source in AIR.INDEPENDENT_TOLERANCES, source
        assert source not in AIR.IN_SERVICE_CLEARANCES, source


def test_forward_stop_chain_pivots_on_the_washer():
    """Cluster forward, the hub's step face or the sleeve's nose meets the
    MHA-PD-30 washer on the locked nut; the disc pivots on its least broken
    contact, and the nut's tilt on the tail reaches the disc through the
    washer at its farthest contact."""
    brk = 0.254  # the inch title block's .010 break
    hub_face = (
        min(
            HUB.STEP_DIA - printed_band_mm(HUB.STEP_DIA_PLACES, unit=HUB.UNIT),
            WASHER.OD_MIN,
        )
        / 2.0
        - brk
    )
    nose = (FIT.SLEEVE.BOSS_DIA + min(FIT.SLEEVE.BOSS_DIA_BAND)) / 2.0 - brk
    assert AIR.HUB_FACE_STOP_R == pytest.approx(hub_face)
    assert AIR.NOSE_STOP_R == pytest.approx(nose)
    assert AIR.DISC_STOP_R == pytest.approx(min(HUB.SEAT_CONTACT_R, hub_face, nose))
    assert AIR.NUT_TILT_REACH == pytest.approx(max(hub_face, nose))
    assert AIR.COLLAR_AIR_UNACCEPTED.terms[
        "front nut tilt on the tail thread"
    ] == pytest.approx(NUT.TILT_MAX * max(hub_face, nose))


def test_platen_air_budgets_the_pin_zone_and_governs():
    platen = ASSEMBLY.PLATEN_AIR
    assert platen.terms["pin S projected axis zone"] > 0.0
    # Cluster rearward, the step stands off the arm's rear face by the arm,
    # the rear bushing and the tooth length: the nut and its window stand
    # forward of the cluster, in no part of this stack.
    assert dict(FIT.STEP_TERMS) == {
        label: band for label, _, band in (FIT.AT, FIT.LRB, FIT.TL)
    }
    for label, band in (*FIT.STEP_TERMS, (FIT.SP[0], FIT.SP[2])):
        assert platen.terms[label] == pytest.approx(band), label
    for absent in (FIT.OL[0], FIT.LHUB[0], *SETTING_SOURCES):
        assert absent not in platen.terms, absent
    # The hub's rock is a setting's residual, root-sum-squared (delegated
    # ruling 2026-11-30 (Main), #3902 (2)).
    assert platen.terms["hub rock on the sleeve boss"] > 0.0
    assert "hub rock on the sleeve boss" in AIR.INDEPENDENT_TOLERANCES
    assert platen.nominal_mm == pytest.approx(
        ASSEMBLY.PLATE_FRONT_Z - (FIT.DISC_FRONT_Z + DISC.FACE_WIDTH)
    )
    method = ASSEMBLY.CLUSTER_AIRS["method"]
    assert ASSEMBLY.DISC_PLATEN_AIR == pytest.approx(platen.air_mm(method))
    assert ASSEMBLY.DISC_PLATEN_AIR >= AIR.PLATEN_AIR_MIN
    assert ASSEMBLY.DISC_PLATEN_AIR_WORST == pytest.approx(platen.arithmetic_mm)
    assert ASSEMBLY.CLUSTER_AIRS["collar_air"] >= AIR.COLLAR_AIR_MIN


def test_the_air_register_cites_the_delegated_rulings():
    """checks/pd-cluster-air.yaml carries both floors on the after-setting
    basis and cites the delegated rulings 2026-11-30 (Main), #3902: the
    collar acceptance after the nut lock (1), the hub's rock as a residual
    and the platen-air acceptance on the .0015 leaf (2)."""
    from pathlib import Path

    import check_register

    path = Path(__file__).resolve().parents[1] / "config" / "checks" / "pd-cluster-air.yaml"
    entries = {entry.check: entry for entry in check_register.load_checks(path)}
    assert set(entries) == {"PLATEN_AIR_MIN", "COLLAR_AIR_MIN"}
    ruling = "delegated ruling 2026-11-30 (Main), #3902"
    for entry in entries.values():
        assert entry.kind == "gap" and entry.basis == "after_setting"
        assert ruling in entry.source, entry.check
    platen = entries["PLATEN_AIR_MIN"].source
    assert "hub's rock" in platen and ".002 leaf" in platen and ".0012 floor" in platen
    collar = entries["COLLAR_AIR_MIN"].source
    assert "follows the nut-lock step" in collar and "re-set toward .008" in collar


def test_air_stacks_reject_unclassified_or_negative_sources():
    with pytest.raises(ValueError):
        AIR.AirStack("probe", 1.0, {"unlisted source": 0.1}, 0.0)
    with pytest.raises(ValueError):
        AIR.AirStack("probe", 1.0, {"MHA-PD-20 spacer length": -0.1}, 0.0)
    shut = AIR.AirStack("probe", 0.05, {"MHA-PD-20 spacer length": 0.05}, 0.03)
    with pytest.raises(AssertionError):
        AIR.require_air(shut)


def test_hub_slides_forward_on_the_boss_by_the_end_float():
    slide = FIT.END_FLOAT_RANGE[1]
    sleeve_min = FIT.OL[1] - FIT.OL[2]
    tooth_max = FIT.TL[1] + FIT.TL[2]
    # #3902: the hub's set screw cups onto the sleeve's flat; slid forward
    # by the end float, its tap still lies over the flat, ahead of the
    # flat's end wall and behind the shortest sleeve's nose.
    tap_r = (HUB.SET_SCREW_TAP_MAJOR + HUB.SET_SCREW_TAP_MAJOR_ALLOWANCE) / 2.0
    assert HUB.SET_SCREW_FLAT_END_CLEARANCE_WORST > 0.0
    assert max(HUB.SET_SCREW_SLEEVE_Z_RANGE) + slide + tap_r < sleeve_min
    assert HUB.ROUND_ENGAGEMENT_MIN <= sleeve_min - tooth_max - slide
    assert HUB.ROCK_ANGLE_MAX == pytest.approx(
        HUB.BOSS_CLEARANCE / HUB.ROUND_ENGAGEMENT_MIN
    )


def test_disc_stays_in_full_mesh_with_the_15t_over_its_float():
    m_max = FIT.M_FWD_NOMINAL + FIT.M_FWD_BAND + FIT.END_FLOAT_RANGE[1]
    pinion_min = FIT.FW[1] - FIT.FW[2]
    assert pinion_min - m_max >= DISC.FACE_WIDTH_MAX

"""Offline contract: the amplitude bar's top notch straddles its channel lever,
and the BarPin member of MHA-SH-VN-58 is pressed into both notch cheeks and
runs in the lever, with every fit held at the worst case of its printed bands
(policy drawing-guidelines.md rule 17 (walls and webs)).

``sh_vn_pivot_pin_bar_spec`` reads only the two parts it joins and the
purchased pin; the restated floors and bands are pinned to their sources here.
"""

from __future__ import annotations

import math

import pytest

import _config
import ch_amplitude_bar_spec as bar
import sh_vn_pivot_pin_bar_spec as pin
import ch_channel_lever_spec as lever
import sh_vn_pivot_pin_spec as pin_family
import rocker_bank_layout as bank
from _hole_spec import NUMBER_DRILL_MM


def test_restated_floors_are_their_sources() -> None:
    drilled = _config.title_block("drilled_hole", unit=lever.UNIT)
    assert drilled["minus_in"] == 0.0
    assert drilled["plus_in"] * 25.4 == pytest.approx(pin.DRILLED_PLUS)
    assert pin.RUNNING_FLOOR == bank.RUNNING_FLOOR
    # The levers' hubs set the pitch the neighbour stack is judged at.
    assert lever.HUB_LENGTH == bank.PITCH
    assert pin.BAR_HOLE_DIA is bar.TOP_PIN_HOLE_DIA
    assert pin.BAR_HOLE_LIMITS is bar.TOP_PIN_HOLE_LIMITS
    # ANSI B4.1 FN2, 0-0.12 in: 0.2 to 0.85 thousandths of an inch.
    assert pin.PRESS_INTERFERENCE_MIN == pytest.approx(0.00508, abs=1e-6)
    assert pin.PRESS_INTERFERENCE_MAX == pytest.approx(0.02159, abs=1e-6)
    # The hole's offset prints at three places on the bar's inch sheet: .XXX.
    from _printed_tolerance import printed_band_mm
    import ch_amplitude_bar_notes as bar_notes

    places = bar_notes.DRAWING_PRECISION["TopPinProfile"]["TopPinX"]
    assert pin.HOLE_LOCATION_TOLERANCE == printed_band_mm(places, unit=bar.UNIT)
    assert pin.HOLE_LOCATION_TOLERANCE == pytest.approx(0.005 * 25.4)
    assert pin.BAR_STOCK_UNDERSIZE is bar.BAR_STOCK_UNDERSIZE
    # The roof budget's bands: the lever's height and the notch's depth and
    # the pin's drop, each at its own sheet's two places.
    import ch_channel_lever_notes as lever_notes

    lever_places = lever_notes.DRAWING_PRECISION["LeverOutline"]["BarHeight"]
    assert pin.LEVER_LINEAR_2PL == printed_band_mm(lever_places, unit=lever.UNIT)
    assert bar_notes.DRAWING_PRECISION["BarProfile"]["TopNotchHeight"] == 2
    assert bar_notes.DRAWING_PRECISION["TopPinProfile"]["TopPinDrop"] == 2
    assert pin.BAR_LINEAR_2PL == printed_band_mm(2, unit=bar.UNIT)


def test_the_pin_is_flush_with_the_bar_and_runs_in_the_lever() -> None:
    assert pin.PIN_INSTALLED_LENGTH == bar.BAR_WIDTH
    assert pin.PIN_END_PROUD_MAX == 0.0
    assert pin.PIN_DIA == pytest.approx(5.0 / 64.0 * 25.4)
    # The catalogue's 0/+.0002 in band over nominal.
    assert pin.PIN_DIA_LIMITS == pytest.approx((pin.PIN_DIA, pin.PIN_DIA + 0.00508))
    assert lever.BAR_PIN_HOLE_SPEC.size == "#47"
    assert NUMBER_DRILL_MM["#47"] == 1.994


def test_worst_case_joint_budget() -> None:
    b = pin.BUDGET
    # The press on the reamer's modelled cut (.0775-.0779, the ANALYSIS band:
    # owner ruling 2026-11-24, fit audit question 3 prints no band), inside
    # FN2 (the loosest pin still presses at FN2's minimum).
    assert b["interference_min"] == pytest.approx(0.005715, abs=1e-6)
    assert b["interference_max"] == pytest.approx(0.020955, abs=1e-6)
    assert 0.0 < b["interference_min"] < b["interference_max"]
    assert b["interference_min"] >= pin.PRESS_INTERFERENCE_MIN
    assert b["interference_max"] <= pin.PRESS_INTERFERENCE_MAX
    # Running fit in the lever's #47 hole.
    assert b["running_clearance_min"] == pytest.approx(0.004545, abs=1e-6)
    assert b["running_clearance_max"] == pytest.approx(0.111225, abs=1e-6)
    # Flush ends leave the #1038 top-notch gap untouched: at the .300 pitch,
    # on the .118 +.002/-.004 plate (D23),
    # 7.62 - 6.35 - (3.3274 - 2.8956) - 0.1016 - 0.1016.
    assert b["neighbour_clearance_min"] == pytest.approx(0.6350, abs=1e-6)
    assert b["neighbour_clearance_min"] >= pin.RUNNING_FLOOR
    # The .55 roof under the .37 lever (#3113; full depth at the pin) turned
    # the full relative swing.
    assert b["notch_roof_clearance_min"] == pytest.approx(1.7405, abs=1e-4)
    assert b["notch_roof_clearance_min"] >= pin.RUNNING_FLOOR
    # The far face, the offset at its long limit on the narrowest stock, at
    # the largest hole accepted (one the pin does not enter by hand: the
    # largest pin, .078325): .0788, printed .078 MIN, under the .080 target
    # and over the .060 floor (MHA-CH-01 RV-06).
    assert b["hole_face_wall_min"] == pytest.approx(0.0788375 * 25.4, abs=1e-6)
    assert pin.RULE12_WALL_FLOOR <= b["hole_face_wall_min"] < pin.RULE12_WALL_TARGET
    # Owner ruling 2026-11-28: a pin that enters by hand rejects the bar; no
    # bond gap is budgeted.
    assert not any(key.startswith("bond") for key in b)
    # The supplied 5/16 pin under the assumed +/-.010 length grade: the
    # shortest over the widest bar leaves .02625 to dress at each end.
    assert b["length_excess_min"] == pytest.approx(1.3335, abs=1e-6)
    assert b["dress_stock_per_end_min"] == pytest.approx(0.66675, abs=1e-6)
    # The longest pin over the narrowest bar: .0745 to file off.
    assert b["length_excess_max"] == pytest.approx(1.8923, abs=1e-6)


def test_the_cheeks_the_pin_presses_into_hold_the_approved_exception() -> None:
    """The printed ledge cheek holds the drawing-guidelines.md rule 17 (walls and webs) floor (.061, MHA-CH-01
    RV-05); the far cheek, derived from the widest notch on the narrowest
    stock, is the #1038 shortfall the owner approved at 1.17 mm MIN
    (2026-10-15). The pin fills the hole it presses into and changes neither."""
    import ch_amplitude_bar_notes as bar_notes

    b = pin.BUDGET
    assert b["tine_min_printed"] == pytest.approx(1.5494, abs=1e-6)
    assert b["tine_min_printed"] >= pin.RULE12_WALL_FLOOR
    assert b["tine_min_derived"] == pytest.approx(1.3208, abs=1e-6)
    assert b["tine_min_derived"] < pin.RULE12_WALL_FLOOR  # #1038, not this pin
    assert b["tine_min_derived"] >= bar_notes.CHEEK_WALL_APPROVED_MIN["top"]


def test_neighbour_stack_closes_the_inter_bar_gap_exactly() -> None:
    """The gap (pitch less the widest bar) holds the bar's float on its lever,
    both ledges' and both plate offsets' bands, both dressed pin ends and the
    neighbour clearance: nothing left out (#1038 option 2)."""
    b = pin.BUDGET
    notch_max = bar.TOP_NOTCH_WIDTH + bar.TOP_NOTCH_WIDTH_BAND[0]
    lever_min = lever.LEVER_THICKNESS + lever.LEVER_THICKNESS_BAND[1]
    assert bank.PITCH - (
        bar.BAR_WIDTH
        + (notch_max - lever_min)
        + 2.0 * bar.NOTCH_OFFSET_TOLERANCE_MM
        + 2.0 * lever.PLATE_OFFSET_TOLERANCE
        + 2.0 * pin.PIN_END_PROUD_MAX
    ) == pytest.approx(b["neighbour_clearance_min"])
    # 7.62 - 6.35 - (3.3274 - 2.8956) - 0.1016 - 0.1016 = 0.6350.
    assert (notch_max, lever_min) == pytest.approx((3.3274, 2.8956))


def _lever_bar_swing_deg() -> float:
    """|lever tilt - bar tilt| over one cam turn at bar stations 0..80 mm,
    the rocker's solved swing applied to its top-edge arc in either sense,
    with that edge at either limit of its profile zone (the low one swings
    farthest)."""
    import ch_connecting_rod_spec as rod
    import ch_rocker_arm_spec as rocker
    import channel_frame_geom as frame
    import channel_kinematics as ck
    import dt_cylinder_gear_spec as gear

    ox, oy = frame.ROCKER_PIVOT_XY
    arm, c2c = ck._ARM_ROD_LEVER, rod.CENTER_DISTANCE
    tilts = []
    for k in range(0, 360, 2):
        phase = math.radians(k)
        cx = frame.CAM_SHAFT_XY[0] + gear.ECCENTRICITY * math.sin(phase)
        cy = frame.CAM_SHAFT_XY[1] + gear.ECCENTRICITY * math.cos(phase)
        dx, dy = cx - ox, cy - oy
        d = math.hypot(dx, dy)
        a = (arm**2 - c2c**2 + d * d) / (2.0 * d)
        h = math.sqrt(arm**2 - a * a)
        px, py = ox + a * dx / d + h * dy / d, oy + a * dy / d - h * dx / d
        tilts.append(math.degrees(math.atan2(py - oy, ox - px)) - ck._ARM_LEVER_BETA_DEG)
    acx0, acy0 = ck.ARC["acx"], ck.ARC["acy"]
    worst = 0.0
    try:
        for edge in rocker.TOP_EDGE_BAND:
            for delta in {min(tilts), max(tilts), -min(tilts), -max(tilts), 0.0}:
                t = math.radians(delta)
                rx, ry = acx0 - ox, acy0 + edge - oy
                ck.ARC["acx"] = ox + rx * math.cos(t) - ry * math.sin(t)
                ck.ARC["acy"] = oy + rx * math.sin(t) + ry * math.cos(t)
                for station in range(0, 81, 10):
                    state = ck.solve_state(float(station))
                    worst = max(worst, abs(state["lever_tilt"] - state["bar_tilt"]))
    finally:
        ck.ARC["acx"], ck.ARC["acy"] = acx0, acy0
    return worst


def test_restated_lever_bar_swing_brackets_the_solved_loop() -> None:
    worst = _lever_bar_swing_deg()
    assert worst <= pin.LEVER_BAR_SWING_DEG <= worst + 0.05


def test_the_bar_notes_accepted_hole_literal_is_the_pin_specs() -> None:
    import ch_amplitude_bar_notes as notes

    assert notes.HOLE_ACCEPTED_MAX == pytest.approx(pin_family.HOLE_ACCEPTED_MAX, abs=1e-9)
    assert pin_family.HOLE_ACCEPTED_MAX == pin_family.PIN_DIA_LIMITS[1]


def test_the_assembly_press_allowance_is_this_joint() -> None:
    """_ch_channel_interference restates the modelled press as literals (the
    channel's table stays off the pin spec); they must be the nominal pin, the
    reamed hole and the two cheeks, and name channel j's pin with channel j's
    bar only."""
    import _ch_channel_interference as ic

    pin_dia, hole_dia, engaged = ic.BAR_PIVOT_PIN_PRESS
    assert pin_dia == pytest.approx(pin.PIN_DIA, abs=1e-9)
    assert hole_dia == bar.TOP_PIN_HOLE_DIA
    assert engaged == pytest.approx(bar.BAR_WIDTH - bar.TOP_NOTCH_WIDTH, abs=1e-9)
    # The rod pins' press pairs share the table and the pin identity
    # (test_sh_vn_pivot_pin_rod_fit holds the union to exactly the two pin
    # joints); channel n's BarPin is instance 2n, after its RodPin.
    pairs = {
        pair: limit
        for pair, limit in ic.ALLOWED_PAIRS.items()
        if any(name.startswith("ch-amplitude-bar-") for name in pair)
    }
    assert set(pairs) == {
        frozenset((f"sh-vn-pivot-pin-{2 * n}", f"ch-amplitude-bar-{n}"))
        for n in range(1, 21)
    }
    nominal = math.pi / 4.0 * (pin_dia**2 - hole_dia**2) * engaged
    assert all(limit == pytest.approx(1.10 * nominal) for limit in pairs.values())

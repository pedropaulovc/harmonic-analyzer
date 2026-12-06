"""The crank handle's traveler agrees with its model.

The handle is drilled and counterbored from the butt end, then turned with
the carriage DRO's zero on the counterbore's floor (Op 80), while the
drawing's stations read from the nose face: every station the plan types is
the drawing's, turned round from the floor, and the step table the picture
prints is the profile's own diameters. No SolidWorks: the drawing's
requirement manifest and the spec's arcs.
"""

from __future__ import annotations

import math
import re
import tomllib

import pytest

import _live_centre_tools as centre_tools
import _process_plans
import dt_crank_handle_spec as spec
import export_features

STEM = "dt_crank_handle"
PLAN_PATH = _process_plans.plan_path(STEM)
PLAN = tomllib.loads(PLAN_PATH.read_text(encoding="utf-8"))
P = PLAN["parameters"]
FEATURES = export_features.requirement_manifest(STEM)["features"]
IN = 25.4
SEAT = FEATURES["head_seat"]
DEPTH = FEATURES["counterbore"]["depth"]


def _dia_in(z: float) -> float:
    """The profile's diameter (in) at DRO z (in, from the counterbore's floor)."""
    x = spec.COUNTERBORE_FLOOR_X + z * IN
    return 2.0 * spec.profile_radius(min(max(x, spec.NOSE_X), spec.OAK_END_X)) / IN


def test_the_stations_are_the_drawings_turned_round_from_the_floor() -> None:
    grip = FEATURES["grip"]
    nose = SEAT["station_nominal"]
    assert P["nose_z_in"] * IN == pytest.approx(nose)
    assert P["waist_z_in"] * IN == pytest.approx(nose - grip["waist_station_nominal"])
    assert P["peak_z_in"] * IN == pytest.approx(nose - grip["peak_station_nominal"])
    # The blade leaves .010 on the nose; the bench sands it to the band.
    assert P["part_z_in"] - P["nose_z_in"] == pytest.approx(0.010)
    assert P["part_z_in"] * IN <= SEAT["station"][1] + 0.010 * IN + 1e-9


def test_the_piece_holds_the_handle_the_blade_and_the_grip() -> None:
    assert P["blank_length_in"] == pytest.approx(P["stickout_in"] + P["grip_in"])
    assert P["blank_x_in"] == P["blank_length_in"]
    assert P["blank_y_in"] == P["blank_z_in"] == P["square_in"]
    # The square cleans up to the roughed round, and the round covers the
    # profile's largest diameter.
    assert P["rough_dia_in"] < P["square_in"]
    assert P["rough_dia_in"] * IN > FEATURES["grip"]["peak_dia"][1]
    # The roughing runs past the blade's kerf and stops clear of the jaws
    # (the jaw fronts from the floor: the stickout less the facing and the
    # counterbore's depth).
    jaws = P["stickout_in"] - P["face_allowance_in"] - DEPTH[0] / IN
    assert P["part_z_in"] + P["blade_width_in"] < P["rough_end_z_in"] < jaws - 0.25


def test_the_step_table_is_the_profile_plus_the_stock() -> None:
    picture = (PLAN_PATH.parent / "diagrams" / "steps.svg").read_text(encoding="utf-8")
    number = r"([+\u2212])(\d*\.\d\d)"
    rows = [
        (float(a.replace("\u2212", "-") + b), float(c.replace("\u2212", "-") + d), float(e))
        for a, b, c, d, e in re.findall(number + " to " + number + r": Ø(\.\d\d)<", picture)
    ]
    band, over = P["step_band_in"], P["step_over_in"]
    butt = FEATURES["counterbore"]["depth_nominal"] / IN
    assert len(rows) == round((butt + P["nose_z_in"]) / band)
    for index, (start, end, dia) in enumerate(rows):
        assert start == pytest.approx(butt - index * band)
        assert end == pytest.approx(start - band)
        largest = max(_dia_in(start - band * k / 20) for k in range(21))
        # Each band stands the stock over the profile at its largest, rounded
        # up to the DRO's hundredth, and inside the roughed round.
        assert largest + over <= dia + 1e-9 < largest + over + 0.01
        assert dia < P["rough_dia_in"]
    assert rows[-1][1] == pytest.approx(-P["nose_z_in"])


def test_one_pecked_hole_reaches_past_the_parting_in_wood_only() -> None:
    (drill,) = [
        op
        for setup in PLAN["setups"]
        for op in setup["operations"]
        if op.get("drilling") == "twist_drill"
    ]
    dia = FEATURES["pivot_bore"]["nominal_dia"]
    assert drill["hole_depth_mm"] == pytest.approx(P["drill_depth_in"] * IN)
    # Its full diameter runs past the blade's far side at the deepest
    # counterbore and the longest nose-to-floor length.
    kerf_end = DEPTH[1] + SEAT["station"][1] + (P["part_z_in"] - P["nose_z_in"] + P["blade_width_in"]) * IN
    assert drill["hole_depth_mm"] > kerf_end
    # Owner ruling 2026-12-02 (Q41 a): past prechips' 10 diameters, allowed
    # in wood only by the wood turning config this plan renders with.
    wood = tomllib.loads(_process_plans.WOOD_TURNING_CONFIG.read_text(encoding="utf-8"))
    assert 10.0 < drill["hole_depth_mm"] / dia <= wood["pecking"]["max_ld"]
    assert _process_plans.turning_config(STEM) == _process_plans.WOOD_TURNING_CONFIG
    # Pecked a diameter or less, backing right out.
    assert drill["peck"] == {"step_mm": pytest.approx(P["drill_peck_in"] * IN), "retract": "full"}
    assert P["drill_peck_in"] * IN <= dia


def test_the_dead_centre_seats_in_the_hole_clear_of_the_counterbore_wall() -> None:
    # The 60° cone in Op 90's seat on the floor: at the counterbore's mouth
    # plane (its deepest) it is still inside the smallest counterbore.
    seat = FEATURES["pivot_bore"]["dia"][1] + 2.0 * P["seat_feed_in"] * IN * math.tan(math.radians(30.0))
    cone_at_mouth = seat + 2.0 * DEPTH[1] * math.tan(math.radians(30.0))
    assert cone_at_mouth < FEATURES["counterbore"]["dia"][0]


def test_the_centre_seat_is_inside_the_edge_break() -> None:
    # Op 90's No. 3 centre drill: its pilot enters the hole, its body is wider
    # than the hole's mouth, and the quill's feed past the touch leaves a 60°
    # seat whose two legs (the feed along the hole, the printed seat_leg_in
    # across the floor) stay inside the title block's .010 MAX chamfer with
    # .002 to spare for the touch and the scale.
    hole = FEATURES["pivot_bore"]["dia"]
    assert 7 / 64 * IN < hole[0] and hole[1] < 0.25 * IN
    across = P["seat_feed_in"] * math.tan(math.radians(30.0))
    assert across == pytest.approx(P["seat_leg_in"], abs=0.0005)
    assert max(P["seat_feed_in"], across) <= 0.010 - 0.002


def test_the_live_centre_would_meet_the_turning_so_the_dead_centre_stays() -> None:
    # The live centre of record (fixtures.live-centre-mt3), its point in the
    # hole's mouth on the floor. Its point fits: at the deepest counterbore's
    # mouth it is inside the smallest counterbore's wall.
    hole = FEATURES["pivot_bore"]["dia"]
    point = centre_tools.CENTRE.radius_at(DEPTH[1] / IN, hole[1] / IN)
    assert 2.0 * point < FEATURES["counterbore"]["dia"][0] / IN
    # Its nose stands just past the butt end: Op 100's passes from the butt
    # end (the sharp-nose tool's point on it, D past the floor, at the
    # turned round's radius) would reach it, at the most room any drilled
    # hole and counterbore depth leave. The profile's bands, smaller, reach
    # it further.
    room = max(
        centre_tools.room_in(centre_tools.SHARP_NOSE, depth / IN, P["rough_dia_in"] / 2, dia / IN)
        for depth in DEPTH
        for dia in hole
    )
    assert room < centre_tools.ROOM_IN

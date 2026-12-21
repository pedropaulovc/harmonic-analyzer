"""The crank handle's traveler agrees with its model.

The handle is drilled from its end, turned on a dead centre seated in the
hole's mouth on the end face, then counterbored (removing the seat) with the
carriage DRO's zero on the end face throughout, while the drawing's stations
read from the nose face: every station the plan types is the drawing's,
turned round from the end, and the step table the picture prints is the
profile's own diameters. No SolidWorks: the drawing's requirement manifest
and the spec's arcs.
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
END = FEATURES["end_face"]
FLOOR = FEATURES["counterbore_floor"]


def _dia_in(z: float) -> float:
    """The profile's diameter (in) at DRO z (in, from the end face)."""
    x = spec.OAK_END_X + z * IN
    return 2.0 * spec.profile_radius(min(max(x, spec.NOSE_X), spec.OAK_END_X)) / IN


def test_the_stations_are_the_drawings_turned_round_from_the_end() -> None:
    grip = FEATURES["grip"]
    overall = END["station_nominal"]
    assert P["nose_z_in"] * IN == pytest.approx(overall)
    assert P["waist_z_in"] * IN == pytest.approx(overall - grip["waist_station_nominal"])
    assert P["peak_z_in"] * IN == pytest.approx(overall - grip["peak_station_nominal"])
    # The blade leaves .010 on the nose; the bench sands it to the band.
    assert P["part_z_in"] - P["nose_z_in"] == pytest.approx(0.010)
    assert P["part_z_in"] * IN <= END["station"][1] + 0.010 * IN + 1e-9


def test_the_piece_holds_the_handle_the_blade_and_the_grip() -> None:
    assert P["blank_length_in"] == pytest.approx(P["stickout_in"] + P["grip_in"])
    assert P["blank_x_in"] == P["blank_length_in"]
    assert P["blank_y_in"] == P["blank_z_in"] == P["square_in"]
    # The square cleans up to the roughed round, and the round covers the
    # profile's largest diameter.
    assert P["rough_dia_in"] < P["square_in"]
    assert P["rough_dia_in"] * IN > FEATURES["grip"]["peak_dia"][1]
    # The roughing runs past the blade's kerf and stops clear of the jaws.
    jaws = P["stickout_in"] - P["face_allowance_in"]
    assert P["part_z_in"] + P["blade_width_in"] < P["rough_end_z_in"] < jaws - 0.25


def test_the_step_table_is_the_profile_plus_the_stock() -> None:
    picture = (PLAN_PATH.parent / "diagrams" / "steps.svg").read_text(encoding="utf-8")
    number = r"([+\u2212])(\d*\.\d\d)"
    rows = [
        (float(a.replace("\u2212", "-") + b), float(c.replace("\u2212", "-") + d), float(e))
        for a, b, c, d, e in re.findall(number + " to " + number + r": Ø(\.\d\d)<", picture)
    ]
    band, over = P["step_band_in"], P["step_over_in"]
    assert len(rows) == round(P["nose_z_in"] / band)
    for index, (start, end, dia) in enumerate(rows):
        assert start == pytest.approx(-index * band)
        assert end == pytest.approx(start - band)
        largest = max(_dia_in(start - band * k / 20) for k in range(21))
        # Each band stands the stock over the profile at its largest, rounded
        # up to the DRO's hundredth, and inside the roughed round.
        assert largest + over <= dia + 1e-9 < largest + over + 0.01
        assert dia < P["rough_dia_in"]
    assert rows[-1][1] == pytest.approx(-P["nose_z_in"])
    # The end's half, cut on the dead centre, runs to the swell.
    assert rows[P["swell_rows"] - 1][1] == pytest.approx(-P["peak_z_in"])


def test_one_pecked_hole_reaches_past_the_parting_in_wood_only() -> None:
    (drill,) = [
        op
        for setup in PLAN["setups"]
        for op in setup["operations"]
        if op.get("drilling") == "twist_drill"
    ]
    dia = FEATURES["pivot_bore"]["nominal_dia"]
    assert drill["hole_depth_mm"] == pytest.approx(P["drill_depth_in"] * IN)
    # Its full diameter runs past the blade's far side at the longest overall.
    kerf_end = END["station"][1] + (P["part_z_in"] - P["nose_z_in"] + P["blade_width_in"]) * IN
    assert drill["hole_depth_mm"] > kerf_end
    # Owner ruling 2026-12-02 (Q41 a): past prechips' 10 diameters, allowed
    # in wood only by the wood turning config this plan renders with.
    wood = tomllib.loads(_process_plans.WOOD_TURNING_CONFIG.read_text(encoding="utf-8"))
    assert 10.0 < drill["hole_depth_mm"] / dia <= wood["pecking"]["max_ld"]
    assert _process_plans.turning_config(STEM) == _process_plans.WOOD_TURNING_CONFIG
    # Pecked a diameter or less, backing right out.
    assert drill["peck"] == {"step_mm": pytest.approx(P["drill_peck_in"] * IN), "retract": "full"}
    assert P["drill_peck_in"] * IN <= dia


def test_the_dead_centre_seat_lies_in_the_oak_the_counterbore_removes() -> None:
    # The No. 3 centre drill: its pilot (7/64) enters the hole, its body (1/4)
    # is wider than the hole's mouth; the 60° countersink it leaves on the
    # end face stays inside the body and inside the smallest counterbore, and
    # less deep than the shallowest one.
    hole = FEATURES["pivot_bore"]["dia"]
    assert 7 / 64 * IN < hole[0] and hole[1] < 0.25 * IN
    seat = hole[1] + 2.0 * P["seat_feed_in"] * IN * math.tan(math.radians(30.0))
    assert seat < 0.25 * IN
    assert seat < FEATURES["counterbore"]["dia"][0]
    assert P["seat_feed_in"] * IN < FEATURES["counterbore"]["depth"][0]


def test_the_counterbore_depth_holds_the_nose_to_floor_length() -> None:
    # Every accepted D leaves an overall inside its band whose floor station
    # (the nose-to-floor length, which sets the end play) holds its band: the
    # bench rubs L to suit D.
    overall = END["station"]
    floor = FLOOR["station"]
    for depth_in in (P["depth_min_in"], P["depth_aim_in"], P["depth_max_in"]):
        d = depth_in * IN
        assert max(overall[0], floor[0] + d) <= min(overall[1], floor[1] + d) + 1e-9
    depth = FEATURES["counterbore"]["depth"]
    assert depth[0] <= P["depth_min_in"] * IN < P["depth_aim_in"] * IN < P["depth_max_in"] * IN <= depth[1]
    assert P["plunge_depth_in"] < P["depth_min_in"]


def test_the_live_centre_would_meet_the_turning_so_the_dead_centre_stays() -> None:
    # The live centre of record (fixtures.live-centre-mt3), its point in the
    # seat on the end face: its nose stands just past the end, wider than the
    # end's smallest diameter, where the sharp-nose tool and the file finish
    # the end's edge: no room at either drilled-hole limit.
    hole = FEATURES["pivot_bore"]["dia"]
    room = max(
        centre_tools.room_in(centre_tools.SHARP_NOSE, 0.0, END["dia"][0] / IN / 2, dia / IN)
        for dia in hole
    )
    assert room < centre_tools.ROOM_IN
    (tool,) = [t for t in PLAN["tools"] if t["id"] == "dead-centre"]
    assert tool["ref"] == "dead-centre-mt3"

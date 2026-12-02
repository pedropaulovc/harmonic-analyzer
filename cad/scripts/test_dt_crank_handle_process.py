"""The crank handle's traveler agrees with its model.

The handle is turned from the butt end (Z0) toward the chuck, while the
drawing's stations read from the tenon's end: every station the plan types is
the drawing's, turned round, and the step table the picture prints is the
profile's own diameters. No SolidWorks: the drawing's requirement manifest
and the spec's arcs.
"""

from __future__ import annotations

import math
import re
import tomllib

import pytest

import _process_plans
import dt_crank_handle_spec as spec
import export_features

STEM = "dt_crank_handle"
PLAN_PATH = _process_plans.plan_path(STEM)
PLAN = tomllib.loads(PLAN_PATH.read_text(encoding="utf-8"))
P = PLAN["parameters"]
FEATURES = export_features.requirement_manifest(STEM)["features"]
IN = 25.4
OVERALL = FEATURES["butt_end"]["station_nominal"]


def _radius(x: float) -> float:
    """The oak's profile radius (mm) at model x (mm), shoulder to butt end."""
    if x <= spec.WAIST_X:
        cx, cy = spec.FLARE_CENTER
        return cy - math.sqrt(max(spec.FLARE_R**2 - (x - cx) ** 2, 0.0))
    if x <= spec.INFLECTION_X:
        cx, cy = spec.S_CONCAVE_CENTER
        return cy - math.sqrt(max(spec.S_CONCAVE_R**2 - (x - cx) ** 2, 0.0))
    if x <= spec.PEAK_X:
        cx, cy = spec.S_CONVEX_CENTER
        return cy + math.sqrt(max(spec.S_CONVEX_R**2 - (x - cx) ** 2, 0.0))
    if x <= spec.DOME_END[0]:
        cx, cy = spec.DOME_CENTER
        return cy + math.sqrt(max(spec.DOME_R**2 - (x - cx) ** 2, 0.0))
    cx, cy = spec.END_ROUND_CENTER
    return cy + math.sqrt(max(spec.END_ROUND_R**2 - (x - cx) ** 2, 0.0))


def _dia_in(z: float) -> float:
    """The profile's diameter (in) z inches from the butt end."""
    return 2.0 * _radius(spec.OAK_END_X - z * IN) / IN


def test_the_stations_are_the_drawings_turned_round() -> None:
    grip, tenon = FEATURES["grip"], FEATURES["tenon"]
    assert P["part_z_in"] * IN == pytest.approx(OVERALL)
    assert P["shoulder_z_in"] * IN == pytest.approx(OVERALL - tenon["length_nominal"])
    assert P["waist_z_in"] * IN == pytest.approx(OVERALL - grip["waist_station_nominal"])
    assert P["peak_z_in"] * IN == pytest.approx(OVERALL - grip["peak_station_nominal"])
    # The tenon's place runs on past the tenon's end for the blade.
    assert P["tenon_end_z_in"] > P["part_z_in"] + 0.0625
    assert P["tenon_place_dia_in"] * IN > tenon["dia_ref"]


def test_the_piece_holds_the_handle_the_blade_and_the_grip() -> None:
    assert P["blank_length_in"] == pytest.approx(
        P["face_allowance_in"] + P["stickout_in"] + P["grip_in"]
    )
    assert P["blank_x_in"] == P["blank_length_in"]
    assert P["blank_y_in"] == P["blank_z_in"] == P["square_in"]
    # The square cleans up to the roughed round, and the round covers the
    # profile's largest diameter.
    assert P["rough_dia_in"] < P["square_in"]
    assert P["rough_dia_in"] * IN > FEATURES["grip"]["peak_dia"][1]
    # The roughing stops clear of the jaws, past the blade's kerf.
    assert P["part_z_in"] + 0.0625 < P["rough_end_z_in"] < P["stickout_in"] - 0.25


def test_the_step_table_is_the_profile_plus_the_stock() -> None:
    picture = (PLAN_PATH.parent / "diagrams" / "steps.svg").read_text(encoding="utf-8")
    rows = [
        (float(a), float(b), float(d))
        for a, b, d in re.findall(r">(\.\d\d|\d\.\d\d) to (\.\d\d|\d\.\d\d): Ø(\.\d\d)<", picture)
    ]
    band, over = P["step_band_in"], P["step_over_in"]
    assert len(rows) == round(P["shoulder_z_in"] / band)
    for index, (start, end, dia) in enumerate(rows):
        assert start == pytest.approx(index * band)
        assert end == pytest.approx((index + 1) * band)
        largest = max(_dia_in(start + (end - start) * k / 20) for k in range(21))
        # Each band stands the stock over the profile at its largest, rounded
        # up to the DRO's hundredth, and inside the roughed round.
        assert largest + over <= dia + 1e-9 < largest + over + 0.01
        assert dia < P["rough_dia_in"]


def test_the_bore_is_two_holes_that_meet_past_the_shoulder() -> None:
    depth = FEATURES["counterbore"]["depth_nominal"] / IN
    drills = [
        op
        for setup in PLAN["setups"]
        for op in setup["operations"]
        if op.get("drilling") == "twist_drill"
    ]
    first, second = drills
    dia = FEATURES["pivot_bore"]["nominal_dia"]
    assert first["hole_depth_mm"] == pytest.approx((P["drill_depth_in"] - depth) * IN)
    assert second["hole_depth_mm"] == pytest.approx(P["meet_depth_in"] * IN)
    # prechips' drill_pecking refuses a twist-drilled hole over 10 diameters.
    assert first["hole_depth_mm"] / dia <= 10.0
    # The first hole stops short of the shoulder (the tenon is turned solid),
    # and the second runs past its point, the drill's point included.
    point = dia / 2.0 / math.tan(math.radians(59.0)) / IN
    assert P["drill_depth_in"] < P["shoulder_z_in"]
    meet_from_butt = P["part_z_in"] - P["meet_depth_in"]
    assert meet_from_butt + point < P["drill_depth_in"] - point
    # They meet past the shoulder, inside the flare.
    assert P["part_z_in"] - P["drill_depth_in"] > FEATURES["tenon"]["length"][1] / IN
    # The spigot is shorter than the counterbore: the butt end seats on its
    # shoulder.
    assert P["spigot_length_in"] < depth

"""The gang arbor's plan agrees with its model.

``cad/process/dt_cylinder_gear_tl_gang_arbor/plan.toml`` cuts every station
from the thread end (Setup 2) and faces the grip end to the overall last
(Setup 3), so each station it prints is the spec's from the grip end less the
overall; the seat is turned to the twenty gears' real bores (note 1), the
tail centre to the drawing's mouth, and the threading tool backs out inside
the relief. All of it is read here from the spec and the drawing's
requirement manifest, with no SolidWorks.
"""

from __future__ import annotations

import math
import tomllib

import pytest

import _process_plans
import dt_cylinder_gear_tl_gang_arbor_spec as spec
import export_features

STEM = "dt_cylinder_gear_tl_gang_arbor"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
P = PLAN["parameters"]
FEATURES = export_features.requirement_manifest(STEM)["features"]
IN = 25.4


def test_the_stations_from_the_thread_end_are_the_specs() -> None:
    overall = spec.OVERALL_LENGTH / IN
    for key, grip_end_station in (
        ("shoulder_z_in", spec.SHOULDER_Z),
        ("seat_end_z_in", spec.SEAT_END_Z),
        ("pilot_end_z_in", spec.PILOT_END_Z),
        ("relief_z_in", spec.RELIEF_END_Z),
    ):
        assert P[key] == pytest.approx(overall - grip_end_station / IN, abs=5e-4), key
    # The groove's far side is the shoulder less its width; the part-off
    # leaves .02 past the grip end for Setup 3.
    assert P["groove_far_z_in"] == pytest.approx(P["shoulder_z_in"] - spec.SHOULDER_GROOVE_WIDTH / IN, abs=5e-4)
    assert P["part_z_in"] == pytest.approx(overall + P["face_allowance_in"], abs=5e-4)


def test_the_overall_aim_sits_inside_the_drawings_band() -> None:
    low, high = (v / IN for v in FEATURES["thread_end"]["overall"])
    assert low < P["overall_aim_min_in"] < P["overall_aim_max_in"] < high


def test_the_seat_is_held_to_note_1_by_its_play() -> None:
    """Op 80 steps the seat down from under the reamer's size until the
    tightest gear slides on (note 1's .000), then reads each gear's play on
    the seat against note 1's .001."""
    clearance = spec.SEAT_CLEARANCE_MM[1] / IN
    assert FEATURES["seat"]["clearance"] == pytest.approx([0.0, spec.SEAT_CLEARANCE_MM[1]], abs=1e-6)
    assert P["seat_play_max_in"] == pytest.approx(clearance, abs=1e-6)
    assert P["seat_play_max_mm"] == pytest.approx(spec.SEAT_CLEARANCE_MM[1], abs=1e-6)
    assert P["seat_aim_in"] * IN < spec.BORE_MIN_MM < P["seat_rough_in"] * IN
    # The finish stops its R.016 nose's chuck-side point inside the groove:
    # the nose's centre within .0015 of the groove's edge, its point short of
    # the shoulder.
    nose = 0.016
    assert P["seat_finish_z_in"] - nose >= P["groove_far_z_in"] - 0.0015
    assert P["seat_finish_z_in"] < P["shoulder_z_in"]


def test_the_centre_drills_mouth_is_the_drawings_upper_half() -> None:
    low, high = (v / IN for v in FEATURES["tail_centre"]["dia"])
    assert (low + high) / 2 <= P["centre_mouth_in"] <= high
    pilot = 3 / 64
    depth = pilot + (P["centre_mouth_in"] - pilot) / 2 / math.tan(math.radians(30))
    assert P["centre_quill_depth_in"] == pytest.approx(depth, abs=5e-4)


def test_the_threading_tool_backs_out_inside_the_relief() -> None:
    # The point at DRO Z-.595 runs .012 nearer the chuck at full depth; the
    # flank's .0127 more at the crest: both stay short of the pilot's end.
    point = P["thread_retract_start_in"] + 0.012
    assert P["relief_z_in"] < point < P["pilot_end_z_in"]
    assert P["thread_retract_clear_in"] + 0.012 + 0.0127 < P["pilot_end_z_in"]
    # The blade's two plunges span the relief, the second leaving the pilot.
    assert P["relief_second_z_in"] + P["blade_width_in"] <= P["pilot_end_z_in"] + 1e-6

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

import _live_centre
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


# Each tool's body toward the tailstock past its point, and its trailing
# edge's rise, from the shop's records: the AR's 3/8 holder under a 60° TCMT
# (insert-tcmt-21-51-hfp), the 5/16 threading bit's 60° point on its middle
# (threading-bits-lms-6685), the P1 blade square.
AR_WIDTH_IN, AR_RISE_DEG = 3 / 8, 30.0
BIT_WIDTH_IN, BIT_RISE_DEG = 5 / 32, 60.0


def test_the_ar_tools_cuts_at_the_thread_end_keep_the_dead_centre() -> None:
    """The AR tool's point on the faced end (Z0) in Ops 50, 60 and 80: its
    body, rising behind the point, reaches the live centre of record
    (fixtures.live-centre-mt3), so Ops 40-80 run on the dead centre; a
    smaller centre that clears it fails here."""
    centre = _live_centre.load()
    cuts = {
        "Op 50, the grip's pass from Z0": P["grip_aim_in"] / 2,
        "Ops 60 and 80, the passes from Z0 at the thread's major": P["thread_major_min_in"] / 2,
    }
    for op, radius in cuts.items():
        room = centre.tool_clearance_in(
            0.0, radius, AR_WIDTH_IN, AR_RISE_DEG, P["centre_mouth_in"]
        )
        assert room < 0.03, op


def test_the_relief_thread_and_part_off_clear_the_live_centre() -> None:
    """Ops 90-110 on the live centre of record, its point seated in the
    centre drill's mouth: each tool, from its point to its tailstock-side
    end, leaves it .03 or more; a larger centre that fouls one fails here."""
    centre = _live_centre.load()
    rim = P["thread_major_min_in"] / 2  # the thread end's rim at its least
    # 1/4-28 single-pointed at 29° on the compound: at full depth the point
    # runs depth × tan 29° nearer the chuck than the DRO.
    depth = 0.61343 / 28
    full = P["thread_start_z_in"] - depth * math.tan(math.radians(29))
    cuts = {
        "Op 90, the blade's chuck-side face on the rim": (0.0, rim, P["blade_width_in"], 0.0),
        "Op 100, the threading bit's dry run at the major": (
            P["thread_start_z_in"], rim, BIT_WIDTH_IN, BIT_RISE_DEG
        ),
        "Op 110, the threading bit at full depth": (full, rim - depth, BIT_WIDTH_IN, BIT_RISE_DEG),
    }
    for op, (point, radius, width, rise) in cuts.items():
        room = centre.tool_clearance_in(point, radius, width, rise, P["centre_mouth_in"])
        assert room >= 0.03, op

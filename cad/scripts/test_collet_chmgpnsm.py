"""The CH and MG rod travelers' collet grips are the lengths their plans make.

These rods join the lathe's rod collet session (owner ruling 2026-12-06,
audit Q-T2): an ER-32 collet grips true only on 2/3 of its length or more
(holders.er32-collets-maritool ``length_mm``). Each member setup states its
grip as ``s<N>_collet_grip_mm``; for a trial offcut that is the sawn length
less its facing and its stick-out, and the magnifying lever's Setup 3, which
holds only end A's .60, fills the collet with the trial offcut behind it.
The generic session test (test_rod_collet_session.py, #4164, which merges
first) checks each stated grip against the floor; this one checks that the
stated grips are what the plans saw, face and stick out.
"""

from __future__ import annotations

import tomllib

import pytest

import _process_plans
import _shop_equipment
import mg_wheel_axle_spec

IN = 25.4
COLLETS = _shop_equipment.load()["holders"]["er32-collets-maritool"]
FLOOR_MM = 2 / 3 * COLLETS["length_mm"]

# stem -> (trial offcut setup, ends faced .02 on the offcut before its grip).
TRIALS = {
    "ch_fulcrum_shaft": (3, 1),
    "ch_pivot_shaft": (3, 2),
    "mg_magnifying_lever": (6, 1),
    "mg_magnifying_vertical_rod": (3, 1),
}
FACE_IN = 0.02


def parameters(stem: str) -> dict:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))["parameters"]


@pytest.mark.parametrize("stem", sorted(TRIALS))
def test_the_trial_offcut_grip_is_its_sawn_length_less_facing_and_stickout(stem: str) -> None:
    number, faces = TRIALS[stem]
    p = parameters(stem)
    grip_in = p["trial_offcut_in"] - faces * FACE_IN - p["end_stickout_in"]
    assert p[f"s{number}_collet_grip_mm"] == pytest.approx(grip_in * IN, abs=0.01)


@pytest.mark.parametrize("stem", sorted(TRIALS))
def test_a_new_offcut_is_sawn_before_the_grip_falls_under_the_floor(stem: str) -> None:
    p = parameters(stem)
    assert p["trial_grip_min_in"] * IN >= FLOOR_MM
    # At least one retry's face-off (a dome's height plus .02) fits before it.
    number, _ = TRIALS[stem]
    assert p[f"s{number}_collet_grip_mm"] / IN - p["trial_grip_min_in"] >= p["dome_form_radius_in"] + FACE_IN


def test_the_lever_threads_on_end_a_and_the_offcut_behind_it() -> None:
    p = parameters("mg_magnifying_lever")
    assert p["s3_collet_grip_mm"] == pytest.approx(0.60 * IN)
    # The trial offcut fills the rest of the collet behind end A and is long
    # enough to: s3_slug_mm is its part inside the collet.
    assert p["s3_collet_grip_mm"] + p["s3_slug_mm"] == pytest.approx(COLLETS["length_mm"])
    assert p["trial_offcut_in"] * IN >= p["s3_slug_mm"]




def test_the_axle_grips_are_its_blank_and_its_shank_less_stickout() -> None:
    p = parameters("mg_wheel_axle")
    # Setup 2: the blank pulled tip_pull_in out of the nose still fills the collet.
    assert (p["blank_length_in"] - p["tip_pull_in"]) * IN >= COLLETS["length_mm"]
    assert p["s2_collet_grip_mm"] == COLLETS["length_mm"]
    # Setup 3: the shank (MHA-MG-07), the back end end_stickout_in out of the nose.
    shank_mm = mg_wheel_axle_spec.SHANK_LEN
    assert p["s3_collet_grip_mm"] == pytest.approx(shank_mm - p["end_stickout_in"] * IN, abs=0.01)

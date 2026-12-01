"""MHA-DT-VN-61's lathe hold never grips the screw's thread.

Owner 2026-11-30, on the post mount screw traveler: "won't Setup 1 damage the
screw thread?" The bought MSC 40923906 is threaded full length
(``_msc_40923906``), so there is no plain shank for the hardened 3-jaw: the
plan holds the screw by its own thread in a brass split bush tapped 1/4-20,
and the jaws grip the bush. These tests hold the plan to that and to the
geometry the AL's insert and the shop's stick-out limit need.
"""

from __future__ import annotations

import math
import tomllib

import pytest

import _process_plans
import _shop_equipment
from _msc_40923906 import (
    FILLISTER_SIZE,
    SUPPLIER_HEAD_HEIGHT,
    SUPPLIER_HEAD_OD,
    SUPPLIER_THREAD,
)

IN = 25.4
STEM = "dt_vn_post_mount_screw"
SHOP = _process_plans.load_shop()
EQUIPMENT = _shop_equipment.load()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
P = PLAN["parameters"]
TOOLS = {tool["id"]: tool["ref"] for tool in PLAN["tools"]}
_SAW, BUSH, HELD = PLAN["setups"]
# 1/4-20 UNC-2A (ASME B1.1): UNR minor .1876 (ref, max), pitch .2164-.2127.
THREAD_MINOR_MIN_IN = 0.1876 - (0.2164 - 0.2127)
# The AL's TCMT insert (1/4 IC), drawn to scale in diagrams/lathe.svg: its
# nose at the head's edge, its trailing edge at 30 deg to the axis, its
# chuck-side corner .375 back from the nose.
INSERT_REACH_IN = 0.375
TRAILING_EDGE_DEG = 30.0


def _tool_ops(setup: dict) -> list[str]:
    return [TOOLS[op["tool"]] for op in setup["operations"] if "tool" in op]


def test_the_screw_is_held_by_its_thread_in_a_tapped_bush_never_in_the_jaws() -> None:
    hold = HELD["lathe_hold"]
    assert hold["chuck"] == "chuck-3jaw-6"
    assert hold["grip_diameter_mm"] == "{{process.bush_dia_mm}}"
    assert "never touch the screw" in HELD["holding"]
    assert "plain shank" not in HELD["holding"]
    assert HELD["uses"] == ["bush"]
    assert TOOLS["bush"] == "dt-post-mount-screw-thread-bush"


def test_the_bush_is_tapped_to_the_screws_thread_on_the_spindle_axis() -> None:
    assert SUPPLIER_THREAD == "1/4-20 UNC"
    refs = _tool_ops(BUSH)
    drill, tap = "jig-drill-7", "jig-tap-1-4-20-plug"
    assert refs.index(drill) < refs.index(tap) < refs.index("junior-hacksaw")
    assert SHOP["tools"][tap]["tap_drill_mm"] == SHOP["tools"][drill]["diameter_mm"]
    assert "centre-dead" in BUSH["uses"]
    slit = [op for op in BUSH["operations"] if TOOLS.get(op.get("tool")) == "junior-hacksaw"]
    assert len(slit) == 1 and "opposite the nick" in slit[0]["instruction"]


def test_the_taps_full_thread_runs_out_of_the_bush() -> None:
    """The tap's mark, from the top of its lead, reaches past the bush's
    longest faced length: a taper's .50 lead on a 1.00 thread leaves .50 of
    full thread. The bush is faced to its band, so the saw sets neither."""
    assert P["bush_length_max_in"] < P["tap_mark_in"] <= 1.00 - 0.50
    assert P["bush_length_min_in"] <= P["bush_length_in"] <= P["bush_length_max_in"]
    assert P["bush_length_mm"] == pytest.approx(P["bush_length_in"] * IN)
    # The saw's ordinary +-1/16 still leaves stock to face to the band.
    assert P["bush_saw_in"] - 1 / 16 > P["bush_length_max_in"]
    gate = BUSH["operations"][0]
    assert "{{process.bush_length_min_in:.2dot}}" in gate["inspection"]
    taps = [op for op in BUSH["operations"] if op.get("tool") == "tap"]
    assert "stop" in taps[0]["inspection"] and "plug" in taps[0]["inspection"]


def test_the_bush_is_in_the_3jaws_range_and_cut_from_the_bar_on_hand() -> None:
    low, high = SHOP["workholding"]["chuck-3jaw-6"]["grip_range_mm"]
    assert low <= P["bush_dia_mm"] <= high
    assert P["bush_dia_mm"] == pytest.approx(P["bush_dia_in"] * IN)
    bar = EQUIPMENT["stock"]["c360-round-1-2"]
    assert bar["status"] == "on_hand" and bar["dia_in"] == [P["bush_dia_in"]]
    assert "C360 brass bar." in PLAN["stock"] and "stock_refs" not in PLAN
    assert P["bush_grip_in"] + P["bush_out_in"] == pytest.approx(P["bush_length_in"])
    assert P["bush_stickout_mm"] == pytest.approx(
        (P["bush_saw_in"] + 1 / 16 - P["bush_grip_in"]) * IN
    )
    # A steel plan: the AR skims the brass bush with the steel insert, at
    # hand rpm, so no setting names a second material.
    assert TOOLS["ar"] == "lathe-ar-tcmt-hfp"
    assert all("settings" not in op for op in BUSH["operations"])
    fixture = EQUIPMENT["fixtures"]["dt-post-mount-screw-thread-bush"]
    assert (fixture["status"], fixture["supply"]) == ("to_make", "shop_made")


def test_the_stickout_is_inside_three_thread_minors() -> None:
    """The least section out of the bush is the thread's minor, at the gap's
    largest with MSC's tallest head."""
    head_max_in = SUPPLIER_HEAD_HEIGHT.upper_in
    assert FILLISTER_SIZE[2] == pytest.approx(head_max_in * IN)
    assert P["stickout_mm"] == pytest.approx((P["head_gap_max_in"] + head_max_in) * IN)
    assert P["thread_minor_min_mm"] == pytest.approx(THREAD_MINOR_MIN_IN * IN)
    limit = SHOP["limits"]["stickout_ld_max"]
    assert P["stickout_mm"] <= limit * P["thread_minor_min_mm"]
    hold = HELD["lathe_hold"]
    assert hold["stickout_mm"] == "{{process.stickout_mm}}"
    assert hold["minimum_diameter_mm"] == "{{process.thread_minor_min_mm}}"


def test_the_al_insert_clears_the_bush_and_the_jaws() -> None:
    """At the gap's least and the shortest bush: the insert's chuck-side
    corner stays off the jaw fronts; at MSC's least head its trailing edge
    still passes over the bush's face."""
    head_radius_in = SUPPLIER_HEAD_OD.lower_in / 2.0
    nose_radius_in = head_radius_in - 0.010  # the nose just inside the edge
    assert P["head_gap_min_in"] <= P["head_gap_in"] <= P["head_gap_max_in"]
    shortest_out_in = P["bush_length_min_in"] - P["bush_grip_in"]
    assert P["head_gap_min_in"] + shortest_out_in > INSERT_REACH_IN
    edge_radius_in = nose_radius_in + P["head_gap_min_in"] * math.tan(
        math.radians(TRAILING_EDGE_DEG)
    )
    assert edge_radius_in > P["bush_dia_in"] / 2.0

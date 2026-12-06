"""The crank handle pivot screw's tail-end ops against the live centre of
record (``_live_centre``, from ``fixtures.live-centre-mt3``).

An op the plan keeps on the live centre leaves it at least ``ROOM_IN`` of
radial room over the tool's whole profile (``_live_centre_tools``); an op the
plan gives the dead centre leaves the live centre less. Each tool's reach and
radius come from the plan's parameters; the centre's sizes only from its
record. The screw's tip is the work's tail-end face (Z0).
"""

from __future__ import annotations

import tomllib

import pytest

import _live_centre_tools as tools
import _process_plans

IN = 25.4
STEM = "dt_crank_handle_pivot_screw"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
P = PLAN["parameters"]
MOUTH = P["centre_mouth_in"]


def _ops() -> dict[str, tuple[tools.Tool, float, float]]:
    """Setup 2's ops on the live centre (Ops 120-270): (tool, its point's
    reach past the tip, its point's least radius). The blade's point is its
    chuck-side face, its width toward the tip."""
    start = -P["seat_start_z_in"]
    width = P["blade_width_in"]
    head_r = P["head_dia_min_mm"] / IN / 2
    return {
        "Op 130: the head turned from short of the seat": (tools.AR, start, head_r),
        "Ops 150-160: the shoulder turned from short of the seat": (
            tools.AR,
            start,
            P["shoulder_dia_min_mm"] / IN / 2,
        ),
        "Op 180: the blade squares the under-head corner": (
            tools.BLADE,
            -P["under_head_z_in"],
            P["shoulder_dia_min_mm"] / IN / 2,
        ),
        "Op 210: the relief's first plunge on the seat face": (
            tools.BLADE,
            -P["seat_z_in"],
            P["lead_outer_dia_in"] / 2,
        ),
        "Ops 220-230: the relief's floor and lead": (
            tools.BLADE,
            -P["seat_z_in"] + P["relief_step_in"],
            P["relief_aim_dia_in"] / 2,
        ),
        "Op 260: the head's chamfer": (tools.BLADE, -P["head_chamfer_z_in"], head_r),
        "Op 270: the part-off to a core": (tools.BLADE, -P["part_off_z_in"] - width, 0.0),
    }


@pytest.mark.parametrize("op", sorted(_ops()))
def test_the_screws_turning_after_the_die_keeps_the_live_centre(op: str) -> None:
    tool, point, radius = _ops()[op]
    assert tools.room_in(tool, point, radius, MOUTH) >= tools.ROOM_IN


def test_the_thread_blank_is_turned_on_the_dead_centre() -> None:
    # Ops 50-60 start each pass at the tip, the AR tool's tailstock side then
    # past it where the live centre's nose is; the roughed blank's radius
    # leaves the most room of their passes.
    radius = P["thread_rough_dia_mm"] / IN / 2
    assert P["turn_start_z_mm"] == 0.0
    assert tools.room_in(tools.AR, 0.0, radius, MOUTH) < tools.ROOM_IN


def test_the_head_and_the_shoulder_start_over_the_thread() -> None:
    # Their passes start short of the seat, where the thread blank is, so
    # they cut air there; and every one of them starts at that station.
    assert 0 < P["seat_start_z_in"] < P["seat_z_in"]
    assert P["seat_start_z_mm"] == pytest.approx(-P["seat_start_z_in"] * IN, abs=1e-3)
    starts = [
        cut["start_z_mm"]
        for setup in PLAN["setups"]
        for op in setup.get("operations", [])
        for cut in op.get("turning_cuts", [])
        if cut["name"] in {"Head diameter", "Shoulder rough", "Shoulder finish"}
    ]
    assert starts == ["{{process.seat_start_z_mm}}"] * 3


def test_the_blades_touch_on_the_tip_is_made_with_the_quill_drawn_back() -> None:
    # At the tip, even at the thread blank's radius, the blade's tailstock
    # side reaches the live centre's point: Op 180's touch (which Ops 250-270
    # repeat) is made with the quill drawn back.
    radius = P["thread_aim_dia_mm"] / IN / 2
    assert tools.room_in(tools.BLADE, 0.0, radius, MOUTH) < tools.ROOM_IN
    corner = next(
        op
        for op in PLAN["setups"][1]["operations"]
        if op.get("instruction", "").startswith("Under-head corner")
    )
    assert "back the quill about 1/2 in" in corner["instruction"]

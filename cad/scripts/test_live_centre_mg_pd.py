"""The magnifying lever's and the wheel axle's tail-end ops against the live
centre of record (``_live_centre``, from ``fixtures.live-centre-mt3``).

An op the plan keeps on the live centre leaves it at least ``ROOM_IN`` of
radial room, at the tool's point and at its tailstock-side corner
(``_live_centre_tools``); an op the plan gives the dead centre leaves the live
centre less. Each tool's reach and radius come from the plan's parameters and
the part's features; the centre's sizes only from its record.
"""

from __future__ import annotations

import tomllib

import pytest

import _live_centre_tools as tools
import _process_plans
import export_features

IN = 25.4
# The .020 grooving tool, ground from a 1/4 HSS bit (tools.grooving-tool-020):
# its tip's square sides.
GROOVING = tools.Tool(width_in=0.02, rise_deg=0)


def _plan(stem: str) -> dict:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


LEVER = _plan("mg_magnifying_lever")["parameters"]
AXLE = _plan("mg_wheel_axle")["parameters"]
AXLE_STEP = export_features.requirement_manifest("mg_wheel_axle")["features"]["step"]


def _lever_ops() -> dict[str, tuple[tools.Tool, float, float]]:
    """Setup 3's ops on the live centre: (tool, its point's reach past the
    stub's end, its point's radius)."""
    stub = LEVER["stub_in"]
    pilot_r = LEVER["pilot_dia_in"] / 2
    shoulder = -LEVER["pilot_length_in"]
    return {
        "Op 60: the AR tool touched on the pilot's shoulder": (
            tools.AR,
            shoulder,
            pilot_r,
        ),
        "Op 60: the thread's length turned from the shoulder": (
            tools.AR,
            shoulder,
            LEVER["thread_major_min_in"] / 2,
        ),
        "Op 80: the bit touched on the stub's end at the pilot's rim": (
            tools.THREADING_BIT,
            0.0,
            pilot_r,
        ),
        "Op 110: the bit's passes from over the pilot": (
            tools.THREADING_BIT,
            LEVER["thread_start_z_in"] - stub,
            pilot_r,
        ),
        "Op 190: the blade's plunges over the stub": (
            tools.BLADE,
            0.1 - LEVER["stub_in"],
            LEVER["neck_dia_in"] / 2,
        ),
    }


@pytest.mark.parametrize("op", sorted(_lever_ops()))
def test_the_levers_setup_3_keeps_the_live_centre(op: str) -> None:
    tool, far, radius = _lever_ops()[op]
    assert tools.room_in(tool, far, radius, LEVER["centre_mouth_in"]) >= tools.ROOM_IN


def test_the_levers_ar_tool_is_never_touched_on_the_stubs_end() -> None:
    # At the stub's end the AR holder's tailstock side reaches the live
    # centre's nose: the touch is on the pilot's shoulder.
    pilot_r = LEVER["pilot_dia_in"] / 2
    assert (
        tools.room_in(tools.AR, 0.0, pilot_r, LEVER["centre_mouth_in"]) < tools.ROOM_IN
    )


def test_the_axles_turning_keeps_the_dead_centre() -> None:
    # Ops 50-60: the #4-40 blank turned from the stub with the AR tool, its
    # holder then reaching the live centre's nose.
    far = AXLE["turn_start_z_mm"] / IN - AXLE["tip_stub_in"]
    radius = AXLE_STEP["dia"][1] / IN / 2
    assert tools.room_in(tools.AR, far, radius, AXLE["centre_mouth_in"]) < tools.ROOM_IN

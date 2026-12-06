"""The magnifying vertical rod's traveler numbers agree with the joint and the shop.

``cad/process/mg_magnifying_vertical_rod/plan.toml`` types two numbers its
binder cannot read: the tip chamfer's Ø (the drawing's "TIP 45° CHAMFER TO
MINOR Ø", the #4-40 basic minor the clamp joint computes) and the cutoff
blade's width (its relief is one plunge of the P1 blade).
"""

from __future__ import annotations

import tomllib

import pytest

import _live_centre_tools as tools
import _process_plans
import _shop_equipment
import export_features
import mg_rod_clamp_joint

PLAN = tomllib.loads(
    _process_plans.plan_path("mg_magnifying_vertical_rod").read_text(encoding="utf-8")
)
PARAMETERS = PLAN["parameters"]


def test_the_tip_chamfer_runs_to_the_thread_basic_minor() -> None:
    minor_in = mg_rod_clamp_joint.THREAD_BASIC_MINOR / 25.4
    assert PARAMETERS["tip_chamfer_minor_in"] == round(minor_in, 3)


def test_the_relief_is_one_plunge_of_the_shops_cutoff_blade() -> None:
    blade = _shop_equipment.load()["tools"]["cutoff-blade-p1"]
    assert PARAMETERS["blade_width_in"] == blade["width_in"]


# The live centre of record (fixtures.live-centre-mt3) against the AR tool's
# point and tailstock-side corner (_live_centre_tools). Setup 2 keeps the dead
# centre: each pass of the #4-40 blank's turning, all it carries, starts just
# inside the stub's end, where the AR's holder would reach the live centre's
# nose.
STEP = export_features.requirement_manifest("mg_magnifying_vertical_rod")["features"]["step"]


@pytest.mark.parametrize(
    "allowance",
    [
        pytest.param(PARAMETERS["finish_allowance_in"], id="Op 80 rough"),
        pytest.param(0.0, id="Op 90 finish"),
    ],
)
def test_the_blanks_turning_keeps_the_dead_centre(allowance: float) -> None:
    far = PARAMETERS["turn_start_z_mm"] / 25.4 - PARAMETERS["tip_stub_in"]
    radius = STEP["dia"][1] / 25.4 / 2 + allowance
    assert tools.room_in(tools.AR, far, radius, PARAMETERS["centre_mouth_in"]) < tools.ROOM_IN

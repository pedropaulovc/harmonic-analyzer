"""The crankshaft's traveler and cross-hole program agree with its model.

The cross hole is drilled through the finished stub in the vise overhang,
stationed from the far end F; the drive-pin targets, the guard-banded
acceptance and the faced length land inside the drawing's bands, and the
plug pair gauges the drive-pin holes' band.
"""

from __future__ import annotations

import math
import tomllib

import pytest

import _cam_programs
import _live_centre_tools as centre_tools
import _process_plans
import export_features

STEM = "dt_crankshaft"
IN = 25.4


def _plan() -> dict:
    return tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))


def _features() -> dict:
    return export_features.requirement_manifest(STEM)


def test_the_program_drills_the_station_through_the_stub_into_air():
    plan = _plan()
    p = plan["parameters"]
    features = _features()
    ctx = _cam_programs.load_recipe(STEM).context(
        features, plan, _process_plans.load_shop(), "crankshaft.step"
    )
    f = features["features"]
    station = f["cross_hole"]["station_nominal"]
    centres = [k["centres"] for _p, check, k in ctx["expect"] if check == "holes"]
    assert centres == [[[round(-station, 3), 0.0]]] * 2
    bottoms = [k["z_bottom"] for _p, check, k in ctx["expect"] if check == "holes"]
    assert min(bottoms) < -f["hub_shaft"]["dia_ref"]
    # Its far limit still lies in the overhang, past the jaws' left face.
    assert f["cross_hole"]["station"][1] > p["jaw_left_from_f_mm"]


def test_the_faced_length_puts_the_rim_inside_its_band():
    p = _plan()["parameters"]
    f = _features()["features"]
    low, high = (v / IN for v in f["far_end"]["length"])
    dome = f["dome"]["height_nominal"] / IN
    assert p["dome_height_in"] == pytest.approx(dome, abs=1e-4)
    assert p["overall_min_in"] - dome == pytest.approx(low, abs=1e-4)
    assert p["overall_max_in"] - dome == pytest.approx(high, abs=1e-4)
    assert p["overall_min_in"] < p["overall_in"] < p["overall_max_in"]
    assert p["overall_min_mm"] == pytest.approx(p["overall_min_in"] * IN, abs=1e-3)
    assert p["overall_max_mm"] == pytest.approx(p["overall_max_in"] * IN, abs=1e-3)


def test_the_slug_guard_band_is_the_drawing_band_less_the_reading_uncertainty():
    p = _plan()["parameters"]
    f = _features()["features"]
    guard = p["pin_guard_in"] * IN
    uncertainty = p["pin_uncertainty_in"] * IN
    assert 0 < uncertainty < guard
    for name in ("drive_pin_1", "drive_pin_2"):
        low, high = f[name]["offset"]
        assert p["pin_x_mm"] - guard - uncertainty == pytest.approx(low, abs=1e-3)
        assert p["pin_x_mm"] + guard + uncertainty == pytest.approx(high, abs=1e-3)


def test_the_plug_pair_is_the_drive_pin_band():
    shop = _process_plans.load_shop()
    f = _features()["features"]
    low, high = shop["gauges"]["plug-gauges-0930-0935"]["range_mm"]
    assert low == pytest.approx(f["drive_pin_1"]["dia"][0], abs=1e-4)
    assert high == pytest.approx(f["drive_pin_1"]["dia"][1], abs=1e-4)


def test_the_slug_journal_window_is_one_light_pass_plus_the_micrometer():
    p = _plan()["parameters"]
    shop = _process_plans.load_shop()
    graduation = shop["gauges"]["micrometers"]["resolution_mm"] / IN
    light_pass_a_side = 0.0002
    window = p["slug_journal_under_max_in"]
    assert window == pytest.approx(2 * light_pass_a_side + graduation, abs=1e-6)
    assert p["slug_journal_under_max_mm"] == pytest.approx(window * IN, abs=1e-4)
    # The window alone never uses up the jig bore's clearance (Op 590).
    assert window < p["jig_clearance_max_in"]


# Machinery's Handbook drill thrust with prechips' drilling tables (steel 1018:
# Kd 24000; Table 10 Ff at .003 in/rev; Table 11 FT rows .0625 and .094 in;
# B 1.355, J .030, the rough wear factor 1.30).
_KD, _FF_003, _B, _J, _W = 24000.0, 0.010, 1.355, 0.030, 1.30
_FT_ROWS = ((0.0625, 0.110), (0.094, 0.151))
_E_PSI = 30.0e6


def _thrust_lbf(dia_in: float) -> float:
    (d0, f0), (d1, f1) = _FT_ROWS
    assert d0 <= dia_in <= d1
    ft = f0 + (f1 - f0) * (dia_in - d0) / (d1 - d0)
    return 2 * _KD * _FF_003 * ft * _B * _W + _KD * dia_in**2 * _J * _W


def test_the_jig_head_bends_under_the_drive_pin_thrust_less_than_the_offset_reading():
    p = _plan()["parameters"]
    tools = _process_plans.load_shop()["tools"]
    thrust = _thrust_lbf(tools["jig-drill-43"]["diameter_mm"] / IN)
    # The spot drill cuts only to its spot's diameter: it pushes less.
    assert _thrust_lbf(0.070) < thrust <= p["jig_thrust_lbf"]
    bore = tools["reamer-4385"]["diameter_mm"] / IN
    ei = _E_PSI * math.pi / 64 * (1.0**4 - bore**4)
    moment = p["jig_thrust_lbf"] * p["pin_x_mm"] / IN
    length = p["jig_head_out_in"]
    # Past the jig face to the spigot: the 1/8 spacer gap and the spigot.
    reach = p["parallel_thickness_mm"] / IN + p["slug_seat_z_in"] - p["slug_rear_z_in"]
    bend = moment * length**2 / (2 * ei) + moment * length / ei * reach
    assert bend <= p["jig_bend_max_in"] < p["pin_uncertainty_in"]


# The live centre of record (fixtures.live-centre-mt3) in F and in the slug's
# faced end, against each tool's whole profile (_live_centre_tools). Each
# tool's point: its reach past that end (negative: over the work) and its
# radius; the blade's point is its chuck-side face, its width toward F.
def _stations() -> dict:
    f = _features()["features"]
    return {
        "seat_step": f["seat_step"]["station"][0] / IN,
        "inboard_journal": f["inboard_journal"]["station"][0] / IN,
        "pinion_r": f["pinion_seat"]["dia_ref"] / IN / 2,
        "journal_r": f["outboard_journal"]["dia_ref"] / IN / 2,
        "hub_r": f["hub_shaft"]["dia_ref"] / IN / 2,
        "neck_r": f["neck_inboard"]["dia"][0] / IN / 2,
    }


def _live_ops() -> dict[str, tuple[centre_tools.Tool, float, float]]:
    p = _plan()["parameters"]
    s = _stations()
    width = p["blade_width_in"]
    # A fit diameter is turned to its mate's bore less up to .0023.
    fit = 0.0023 / 2
    return {
        "Op 150: the sharp-nose tool touched on F's rim": (
            centre_tools.SHARP_NOSE,
            0.0,
            s["pinion_r"] - fit,
        ),
        "Ops 150-160: the necks": (centre_tools.SHARP_NOSE, -s["seat_step"], s["neck_r"]),
        "Op 180: the faces that point at F": (
            centre_tools.SHARP_NOSE,
            -s["seat_step"],
            s["pinion_r"] - fit,
        ),
        "Ops 190-210: the steps and the faces that point at the chuck": (
            centre_tools.SHARP_NOSE,
            -s["inboard_journal"],
            s["neck_r"],
        ),
        "Op 300: the part-off": (centre_tools.BLADE, -p["part_z_in"] - width, 0.0),
        "Op 450: the sharp-nose tool touched on the slug's end": (
            centre_tools.SHARP_NOSE,
            0.0,
            s["journal_r"] - fit,
        ),
        "Ops 450-460: the slug's step and spigot face": (
            centre_tools.SHARP_NOSE,
            -p["slug_seat_z_in"],
            s["hub_r"] - fit,
        ),
        "Op 510: the slug's part-off": (centre_tools.BLADE, -p["slug_part_z_in"] - width, 0.0),
    }


@pytest.mark.parametrize("op", sorted(_live_ops()))
def test_the_sharp_nose_tools_ops_and_the_part_offs_keep_the_live_centre(op: str) -> None:
    tool, point, radius = _live_ops()[op]
    room = centre_tools.room_in(tool, point, radius, _plan()["parameters"]["centre_mouth_in"])
    assert room >= centre_tools.ROOM_IN


@pytest.mark.parametrize(
    "op",
    [
        "Op 50: the journals roughed from F",
        "Op 110: the journals finished from F",
        "Op 120: the pinion seat from F",
        "Op 440: the slug's journal from its end",
    ],
)
def test_the_ar_tools_passes_from_the_end_keep_the_dead_centre(op: str) -> None:
    # Each pass starts at the end, the AR tool's tailstock side then past it
    # where the live centre's nose is; each diameter's largest leaves the
    # most room.
    p = _plan()["parameters"]
    s = _stations()
    radius = {
        "Op 50: the journals roughed from F": p["journal_rough_in"] / 2,
        "Op 110: the journals finished from F": s["journal_r"],
        "Op 120: the pinion seat from F": s["pinion_r"],
        "Op 440: the slug's journal from its end": s["journal_r"],
    }[op]
    room = centre_tools.room_in(centre_tools.AR, 0.0, radius, p["centre_mouth_in"])
    assert room < centre_tools.ROOM_IN

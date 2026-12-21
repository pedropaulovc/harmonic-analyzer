"""The MHA-PD-23 transgear pin's lathe traveler agrees with its model.

``pd_transgear_pin`` is turned from 1/4 in bar on ``turned_shaft``: the tip end
out on a tailstock centre in a stub beyond the tip plane, the one-diameter
journal finish-turned, polished and tried in its mates and in the MHA-PD-18
arm it is bonded in, its #4-40 tail turned to the die's major, the tip dome
plunged with the centre in and the stub cut off at the tip's station, the
dome filed and the tail die-cut from the tailstock quill on the bar, then
turned round once in a split bush to face and dome the head. The adapter
binds the drawing module's bands; these tests hold the plan's own numbers
to them: the head's facing window, the stub and the stub cut, the polish
allowance, the tail's shoulder and the regrip stickout.
"""

from __future__ import annotations

import math
import tomllib

import pytest

import _live_centre_tools as centre_tools
import _process_plans
import export_features
import pd_transgear_pin_spec as spec

STEM = "pd_transgear_pin"
IN = 25.4


@pytest.fixture(scope="module")
def plan() -> dict:
    return tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def parameters(plan: dict) -> dict:
    return plan["parameters"]


@pytest.fixture(scope="module")
def features() -> dict:
    return export_features.requirement_manifest(STEM)["features"]


@pytest.fixture(scope="module")
def shop() -> dict:
    return _process_plans.load_shop()


def _cap(radius_in: float, dia_in: float) -> float:
    """A dome's height at its radius, ending full on a diameter."""
    return radius_in - math.sqrt(radius_in**2 - (dia_in / 2) ** 2)


def test_the_pin_is_enrolled_on_turned_shaft(plan: dict) -> None:
    assert STEM in _process_plans.TRAVELER_STEMS
    assert plan["cad"]["adapter"] == "turned_shaft"
    # The 1018 bar is the pin's; the brass is the split bush's (#3500).
    assert plan["stock_refs"] == ["1018-round-1-4", "c360-round-1-2"]


def test_the_arm_is_tried_on_the_shank_and_nothing_is_turned_to_a_reading(
    plan: dict, parameters: dict, features: dict
) -> None:
    """Owner ruling 2026-11-24, fit audit question 4: the pin is one
    diameter, bonded in the arm. No land, no ream reading, no Class X plugs:
    the arm's one limit is its .127 set pin, and the arm slides on by hand."""
    assert "step_land" not in features
    assert not [name for name in parameters if name.startswith("land_")]
    assert {tool["ref"] for tool in plan["tools"]} & {
        "plug-gauges-1260-1265",
        "plug-gauges-1261-1264",
    } == set()
    ops = [op for setup in plan["setups"] for op in setup["operations"]]
    text = " ".join(op["instruction"] + " " + op.get("inspection", "") for op in ops)
    assert "step_land" not in text and "plug" not in text.lower()
    assert "the .127 pin does not enter" in ops[0]["inspection"]
    trials = [
        op
        for op in ops
        if "the arm slides on by hand up to the seat" in op.get("inspection", "")
    ]
    # Tried once, on the finished pin at the bench (rule T9: never polished
    # again off the centre).
    assert len(trials) == 1


def test_the_head_window_holds_the_head_land_for_any_head_dia(
    parameters: dict, features: dict
) -> None:
    head = [d / IN for d in features["step_head"]["dia"]]
    # Filed between the radius gauges' two leaves: any radius they pass on any
    # head Ø in its band.
    leaves = [
        parameters[f"dome_datum_leaf_radius_{side}_in"] for side in ("min", "max")
    ]
    caps = [_cap(radius, d) for radius in leaves for d in head]
    land = [s / IN for s in features["shoulder"]["station"]]
    # Faced to the window, then domed: the head land lies in its band for a
    # head anywhere in its Ø band.
    assert parameters["head_face_min_in"] - max(caps) >= land[0] - 1e-9
    assert parameters["head_face_max_in"] - min(caps) <= land[1] + 1e-9
    assert parameters["head_face_min_in"] < parameters["head_face_max_in"]
    for end in ("min", "max"):
        assert parameters[f"head_face_{end}_mm"] == pytest.approx(
            parameters[f"head_face_{end}_in"] * IN
        )


def test_the_stub_carries_the_centre_and_is_cut_at_the_tip_station(
    plan: dict, parameters: dict, features: dict
) -> None:
    stub = parameters["centre_stub_in"]
    assert parameters["centre_stub_mm"] == pytest.approx(stub * IN)
    # The bar end faced .02 beyond the stub.
    assert parameters["face_allowance_in"] == pytest.approx(stub + 0.02)
    # The passes start in the stub, short of the centre's point.
    assert 0 < parameters["turn_start_z_mm"] < parameters["centre_stub_mm"]
    # The blade's DRO is set from the seat so Z0 is the tip's station; the
    # dome's steps are plunged there and the stub cut at Z0, no facing after
    # (the station prints .XX). The cut is read from the seat.
    assert "tip_cut_in" not in parameters
    ops = plan["setups"][0]["operations"]
    steps, cut, head, head_saw = ops[10], ops[11], ops[12], ops[13]
    assert steps["tool"] == cut["tool"] == head["tool"] == "blade"
    assert "-{{cad.far_end_station_in:.3dot}}" in steps["instruction"]
    for k in (1, 2, 3):
        assert f"{{{{cad.dome_far_step_{k}_end_z_mm:in.4dot}}}}" in steps["instruction"]
    assert "chuck-side face at Z0" in cut["instruction"]
    # Rule T9: no core is cut through under power, and no cut runs on the pin
    # once the centre is out: both ends are cut in with the centre in, the
    # head's core is sawn by hand with the centre still in, and the tip's
    # core at the bench, the stub in the vise.
    assert len(ops) == 14
    for op in (cut, head):
        assert "the centre still in" in op["instruction"]
    assert head_saw["tool"] == "hacksaw"
    assert "the centre still in" in head_saw["instruction"]
    blade = parameters["blade_width_in"]
    part_off = features["far_end"]["length_ref"] / IN + parameters["regrip_allowance_in"]
    assert parameters["head_cut_chuck_face_in"] == pytest.approx(part_off + blade, abs=1e-4)
    tip = plan["setups"][2]
    assert "lathe_hold" not in tip and tip["vise_hold"] == "other"
    tip_saw = tip["operations"][0]
    assert tip_saw["tool"] == "hacksaw"
    assert tip_saw["gauge_checks"] == [
        {"gauge": "calipers", "band_mm": "{{cad.far_end_station_band_mm}}"}
    ]
    tail = features["far_end"]["station_nominal"] - features["step"]["station_nominal"]
    assert parameters["tail_out_in"] == pytest.approx(tail / IN, abs=1e-3)
    assert parameters["tail_out_in"] < 1.0
    # The land is roughed short of the seat, which the sharp-nose tool faces.
    nominal = features["far_end"]["station_nominal"]
    assert parameters["seat_rough_z_mm"] == pytest.approx(-(nominal - 0.005 * IN))


def test_the_head_is_turned_past_the_part_off_kerf(
    parameters: dict, features: dict
) -> None:
    length = features["far_end"]["length_ref"]
    part_off = length + parameters["regrip_allowance_in"] * IN
    kerf_end = part_off + parameters["part_kerf_in"] * IN
    assert parameters["head_turn_end_z_mm"] < -kerf_end


def test_the_journal_is_polished_to_its_band_top_and_accepted_on_its_mates(
    plan: dict, parameters: dict, features: dict
) -> None:
    """Fit audit 2026-11-23: the journal is made to fit. The micrometer only
    steers the polish (never over the top of the shank's modelled band); the
    mates tried on the journal accept it, and the export binds no band: the
    REF, note 1's acceptance and the mates (prechips 0.11.94's fit by feel)."""
    outer = features["outer"]
    assert "dia" not in outer and "diametral_clearance" not in outer
    assert outer["fit_feel"] == "EACH TURNS FREE, NO SHAKE"
    high = outer["dia_ref"] / IN
    low = (spec.DIA + min(spec.DIA_BAND)) / IN
    assert parameters["polish_stop_in"] == pytest.approx(high)
    assert parameters["polish_dia_min_in"] > parameters["polish_stop_in"]
    # The polish takes off no more than .0004: the finish-turned window's top
    # over the stop (it was checked against the analysis band's bottom, which
    # fit audit owner question 5 moves from .1248 to .1245 without changing
    # the turning).
    assert (
        parameters["polish_dia_max_in"] - parameters["polish_stop_in"] <= 0.0004 + 1e-9
    )
    assert low < parameters["polish_stop_in"]
    for end in ("min", "max"):
        assert parameters[f"polish_dia_{end}_mm"] == pytest.approx(
            parameters[f"polish_dia_{end}_in"] * IN
        )
    text = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    for token in ("cad.outer_dia_min", "cad.outer_dia_max", "cad.outer_clearance_m"):
        assert token not in text, token
    steps = [
        op
        for setup in plan["setups"]
        for op in setup["operations"]
        if "turns free" in op.get("inspection", "")
    ]
    # Once, on the finished pin at the bench.
    assert len(steps) == 1
    for step in steps:
        assert "no shake" in step["inspection"]
        assert "{{cad.outer_mates}}" in step["instruction"]


def test_the_head_regrip_stands_within_the_shops_stickout(
    plan: dict, parameters: dict, features: dict, shop: dict
) -> None:
    """Head out in the split bush, inside 3 × the shank. The tip is not
    turned round: in the bush the Ø.112 tail would stand .33 out, over
    3 × its least major (.318), so its dome is stepped on the bar under the
    tailstock, and filed and die-cut at the bench, the bush in the vise
    (rule T9, traveler review 2026-12-01)."""
    ratio = shop["limits"]["stickout_ld_max"]
    head_dia = features["step_head"]["dia"][1] / IN
    radius = parameters["dome_datum_leaf_radius_min_in"]
    assert "step_land" not in features
    shank_dia = features["outer"]["dia_ref"]
    # Head out: the bush's front on the shank under the head, past the faced
    # head.
    out = parameters["regrip_stickout_datum_in"]
    assert parameters["head_face_max_in"] < out
    assert out <= ratio * (spec.DIA + min(spec.DIA_BAND)) / IN
    assert shank_dia == pytest.approx(spec.DIA)
    assert _cap(radius, head_dia) < parameters["head_face_max_in"]
    # No tip-out regrip: the tail out of the bush would break the rule.
    tail = features["step"]
    tail_out = (features["far_end"]["station_nominal"] - tail["station_nominal"]) / IN
    assert tail_out > ratio * tail["dia"][0] / IN
    assert "regrip_stickout_far_in" not in parameters
    bar = plan["setups"][0]
    assert bar["lathe_hold"]["support"] == "tailstock"
    assert [plan["setups"][i]["lathe_hold"]["support"] for i in (1, 3)] == [
        "none",
        "none",
    ]


def test_the_tail_is_turned_and_die_cut_with_the_owned_die(
    plan: dict, parameters: dict, features: dict
) -> None:
    """Owner ruling 2026-11-30, #3902, design F: the tail is turned to the
    die's major and cut #4-40 with the owned Drill America die in its stock,
    at the bench, the pin in the split bush in the vise (Setup 3; rule T9,
    traveler review 2026-12-01: run on the bar it stood 2.18 in out with no
    support), then tried in the MHA-PD-29 nut; the die's runout is the
    drawing's; no groove, ring or shim survives in the plan. The die runs
    in two operations (rule T12: one was eleven printed lines): to the
    shoulder, then turned over, its back face leading, to take the full
    thread to within the drawing's runout."""
    tools = {tool["id"]: tool["ref"] for tool in plan["tools"]}
    assert tools["die"] == "dies-zoro-wb7365521946"
    assert tools["die-stock"] == "die-stock-13-16"
    assert "groove" not in tools and "feelers" not in tools
    tip = plan["setups"][2]
    assert "die-stock" in tip["uses"]
    dies = [op for op in tip["operations"] if op.get("tool") == "die"]
    assert len(dies) == 2
    first, second = dies
    index = tip["operations"].index(first)
    assert tip["operations"][index + 1] is second
    assert "small square" in first["instruction"]
    assert "Turn the die over" in second["instruction"]
    assert "{{cad.thread_incomplete_max_in:.2dot}}" in second["instruction"]
    ops = [op for setup in plan["setups"] for op in setup["operations"]]
    assert [op for op in ops if op.get("tool") == "die"] == dies
    nut = tip["operations"][index + 2]
    assert "MHA-PD-29" in nut["instruction"]
    assert "{{cad.thread_incomplete_max_in:.2dot}}" in nut["inspection"]
    assert features["step"]["thread_incomplete_max"] == pytest.approx(0.04 * IN)
    # The shoulder the plan reads is the drawing's .XX station.
    station = features["step"]["station"]
    for end, value in zip(("min", "max"), station, strict=True):
        assert parameters[f"tail_shoulder_{end}_mm"] == pytest.approx(value)
        assert parameters[f"tail_shoulder_{end}_in"] * IN == pytest.approx(value)
    assert parameters["tail_shoulder_in"] * IN == pytest.approx(
        features["step"]["station_nominal"]
    )
    text = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    for retired in ("groove", "shim"):
        assert retired not in text, retired


def test_the_jaws_never_grip_the_shank(plan: dict, parameters: dict) -> None:
    """#3500: the 3-jaw closes no smaller than Ø.175 (owner's measurement
    2026-11-24, #3489), over the pin's Ø.125 shank. The jaws grip the 1/4 in
    bar, then a split bush of 1/2 in brass that closes on the shank."""
    least_grip_in = 0.175
    grips = [plan["setups"][i]["lathe_hold"]["grip_diameter_mm"] for i in (0, 1, 3)]
    assert grips == [
        "{{cad.stock_dia_mm}}",
        "{{process.bush_dia_mm}}",
        "{{process.bush_dia_mm}}",
    ]
    assert "lathe_hold" not in plan["setups"][2]
    assert "lathe_hold" not in plan["setups"][4]
    assert parameters["stock_dia_in"] > least_grip_in
    assert parameters["bush_dia_in"] > least_grip_in
    assert parameters["bush_dia_mm"] == pytest.approx(parameters["bush_dia_in"] * IN)
    assert parameters["bush_length_mm"] == pytest.approx(
        parameters["bush_length_in"] * IN
    )
    # Held on bush_grip_in, the rest out of the jaws.
    assert parameters["bush_stickout_mm"] == pytest.approx(
        (parameters["bush_length_in"] - parameters["bush_grip_in"]) * IN
    )
    text = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    assert "shim wrap" not in text


# The live centre of record (fixtures.live-centre-mt3) against each tool's
# point and tailstock-side corner (_live_centre_tools): Setup 1 runs on it.
def _live_centre_ops(
    parameters: dict, features: dict
) -> dict[str, tuple[centre_tools.Tool, float, float]]:
    """Setup 1's ops on the centre: (tool, its point's reach past the stub's
    end, its point's radius)."""
    stub = parameters["centre_stub_in"]
    start = parameters["turn_start_z_mm"] / IN - stub
    allowance = parameters["finish_allowance_in"]
    journal_r = (spec.DIA + min(spec.DIA_BAND)) / IN / 2
    tail_r = features["step"]["dia"][0] / IN / 2
    return {
        "Op 70: the journal roughed from the stub": (centre_tools.AR, start, journal_r + allowance),
        "Op 80: the head turned from the seat": (
            centre_tools.AR,
            parameters["seat_rough_z_mm"] / IN - stub,
            features["step_head"]["dia"][0] / IN / 2,
        ),
        "Op 120: the journal finished from the stub": (centre_tools.SHARP_NOSE, start, journal_r),
        "Op 150: the tail roughed from the stub": (
            centre_tools.SHARP_NOSE,
            start,
            tail_r + allowance,
        ),
        "Op 160: the tail finished from the stub": (centre_tools.SHARP_NOSE, start, tail_r),
        "Ops 180-190: the tip's dome steps and cut": (centre_tools.BLADE, -stub, 0.0),
        "Ops 200-210: the head's cut and saw": (
            centre_tools.BLADE,
            -parameters["head_cut_chuck_face_in"] - stub,
            0.0,
        ),
    }


@pytest.mark.parametrize(
    "op",
    [
        "Op 70: the journal roughed from the stub",
        "Op 80: the head turned from the seat",
        "Op 120: the journal finished from the stub",
        "Op 150: the tail roughed from the stub",
        "Op 160: the tail finished from the stub",
        "Ops 180-190: the tip's dome steps and cut",
        "Ops 200-210: the head's cut and saw",
    ],
)
def test_setup_1_keeps_the_live_centre(op: str, parameters: dict, features: dict) -> None:
    tool, far, radius = _live_centre_ops(parameters, features)[op]
    room = centre_tools.room_in(tool, far, radius, parameters["centre_mouth_in"])
    assert room >= centre_tools.ROOM_IN


def test_the_touches_on_the_faced_end_are_made_with_the_quill_drawn_back(
    plan: dict, parameters: dict
) -> None:
    # Op 60: at the faced end the AR's holder would reach the live centre's
    # nose; Op 100's sharp-nose touch there is made the same way.
    radius = parameters["stock_dia_in"] / 2
    room = centre_tools.room_in(centre_tools.AR, 0.0, radius, parameters["centre_mouth_in"])
    assert room < centre_tools.ROOM_IN
    ops = plan["setups"][0]["operations"]
    assert "Draw the quill back" in ops[3]["instruction"]
    assert "the quill drawn back" in ops[6]["instruction"]

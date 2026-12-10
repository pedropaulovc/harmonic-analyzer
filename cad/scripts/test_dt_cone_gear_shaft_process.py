"""The cone gear shaft's traveler and keyseat program agree with its model.

``cad/process/dt_cone_gear_shaft/cam.py`` writes the keyseat program itself;
its ``context`` runs here on the drawing's requirement manifest with no
FreeCAD and no SolidWorks, and refuses any plan number that disagrees with
the model, the shop or the holding. The posted program is stood in for by the
recipe's own lines under the grbl post's tool-change block, so every check
the recipe declares runs on it, and seeded faults show each check catches
what it guards. The lathe setups' stations are the drawing's lengths from the
collar's tip-side face.
"""

from __future__ import annotations

import copy
import math
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _live_centre_tools as centre_tools
import _process_plans
import cam_nc
import export_features

STEM = "dt_cone_gear_shaft"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "shaft.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """The program as the runtime posts it: the grbl preamble, an M6 block
    (M5, the operator's %msg, M6, M3), then its lines, the feeds in in/min."""
    jobs = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    lines_of = {op[0]: op[2] for job in ctx["jobs"] for op in job["ops"]}
    for name, keys in RECIPE.PROGRAMS:
        text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54"]
        for key in keys:
            job = jobs[key]
            number = ctx["numbers"][job["tool"]]
            text += [
                "M5",
                f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                f"M6 T{number}",
                f"M3 S{job['rpm']:g}",
            ]
            text += [
                line.format(feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}")
                for line in lines_of[key]
            ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.resume_after_tool_changes(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_reads_the_model_and_the_shop(context) -> None:
    assert context["numbers"] == {"em-keyseat": 1}
    assert [name for name, _keys in RECIPE.PROGRAMS] == ["dt-cone-gear-shaft-01-keyseat"]
    assert RECIPE.LOAD_FIRST_TOOL == ("dt-cone-gear-shaft-01-keyseat",)
    # The keyseat's floor gives S mid-band on land 1's nominal diameter, and
    # S stays in band on a land a thousandth under it (a sliding fit).
    f = FEATURES["features"]
    s_low, s_high = f["keyseat"]["s"]
    floor = PLAN["parameters"]["keyseat_floor_z_mm"]
    land = f["land_1"]["dia_ref"]
    assert floor + land == pytest.approx((s_low + s_high) / 2, abs=1e-3)
    assert s_low <= floor + land - 0.001 * IN <= s_high
    # The cutter is the keyseat's REF width.
    assert SHOP["tools"]["keyseat-endmill-1-16"]["diameter_mm"] == f["keyseat"]["width_ref"]


def test_the_keyseat_feed_is_the_tools_sourced_chip_load() -> None:
    tool = SHOP["tools"]["keyseat-endmill-1-16"]
    cut = next(
        cut
        for setup in PLAN["setups"]
        for op in setup.get("operations", ())
        for cut in op.get("milling_cuts", ())
        if cut["name"] == "keyseat"
    )
    chip = tool["maker_chip_load_mm_per_tooth"]["steel_1018"]
    feed = PLAN["parameters"]["keyseat_feed_mm_min"]
    assert feed == pytest.approx(chip * cut["flutes"] * cut["rpm"], abs=1e-3)
    assert cut["rpm"] == PLAN["parameters"]["keyseat_rpm"]


def test_the_lathe_stations_are_the_drawings_lengths() -> None:
    """Setup 3 cuts every station from end T: the stub, then the tip's and
    the step's distances from the collar's tip-side face; Setup 4 faces the
    stub off the tip's distance from the step."""
    p = PLAN["parameters"]
    f = FEATURES["features"]
    tip = f["tip_end"]["station_nominal"] / IN
    land = f["land_1"]["length_nominal"] / IN
    assert p["seat_z_in"] == pytest.approx(p["stub_in"] + tip, abs=5e-4)
    assert p["step_z_in"] == pytest.approx(p["stub_in"] + tip - land, abs=5e-4)
    assert p["tip_from_step_in"] == pytest.approx(tip - land, abs=5e-5)
    # The DRO's two stations give land 1 inside its band, and with the tip's
    # facing the tip inside its own.
    low, high = (v / IN for v in f["land_1"]["length"])
    assert low < p["seat_z_in"] - p["step_z_in"] < high
    low, high = (v / IN for v in f["tip_end"]["station"])
    assert low < p["seat_z_in"] - p["step_z_in"] + p["tip_from_step_in"] < high
    # Roughing stops the stated stock short of each face.
    assert p["rough_seat_z_in"] == pytest.approx(p["seat_z_in"] - p["rough_stock_in"])
    assert p["rough_step_z_in"] == pytest.approx(p["step_z_in"] - p["rough_stock_in"])
    # A land-1 pass on the follow rest drops its power feed .10 early and is
    # hand-fed to a stop with the fingers (a lead L ahead of the tool's
    # point) the stated clearance short of the roughed collar face.
    assert p["rest_stop_z_in"] == pytest.approx(p["rough_seat_z_in"] - p["rest_clear_in"])
    assert p["rest_feed_off_z_in"] == pytest.approx(p["rest_stop_z_in"] - 0.1)
    # The journal is roughed from clear of the thrust face's place to short
    # of the jaws, and the front end's place lies inside what was roughed.
    collar = f["collar"]["length_nominal"] / IN
    assert p["journal_start_z_in"] == pytest.approx(
        p["seat_z_in"] + collar + p["ar_start_clear_in"], abs=5e-4
    )
    # The AR tool's 60° insert (0° lead) plunged to the roughed journal runs
    # its trailing side back toward the collar: depth x cot 30°, and its
    # corner radius's (3 - sqrt 3). The start clears the thrust face's stock
    # by more than that.
    depth = (p["bar_dia_mm"] / IN - p["journal_rough_in"]) / 2
    nose = 1.0 / 64.0  # TCMT21.51's corner
    reach = depth / math.tan(math.radians(30.0)) + nose * (3.0 - math.sqrt(3.0))
    assert p["ar_start_clear_in"] - reach > p["thrust_stock_in"]
    # Setup 5 roughs that step to the thrust face's stock, read over the
    # collar.
    assert p["collar_rough_min_in"] < collar + p["thrust_stock_in"] < p["collar_rough_max_in"]
    assert p["collar_rough_min_in"] > f["collar"]["length"][1] / IN + p["journal_stop_in"]
    # Its passes stop the stated room short of the jaw fronts, by hand.
    assert p["journal_end_z_in"] == pytest.approx(p["stickout_in"] - p["jaw_clear_in"])
    assert p["journal_start_z_in"] < p["journal_feed_off_z_in"] < p["journal_end_z_in"]
    journal_high = f["journal"]["length"][1] / IN
    assert journal_high < p["front_z_in"] + p["blade_width_in"] < p["journal_pass_start_in"]
    assert p["journal_pass_start_in"] < p["journal_end_z_in"] - p["journal_start_z_in"] + p["ar_start_clear_in"]
    low, high = (v / IN for v in f["journal"]["length"])
    assert low < p["front_z_in"] < high
    # Setup 5's stick-out: the collar's seat from the jaws, the collar, the
    # roughed journal and the stub left of the piece.
    stub = p["blank_length_in"] - p["face_allowance_in"] - p["journal_end_z_in"]
    assert p["journal_stickout_in"] == pytest.approx(
        p["journal_gap_in"] + p["journal_end_z_in"] - p["seat_z_in"] + stub, abs=5e-3
    )
    assert p["journal_stickout_mm"] == pytest.approx(
        p["journal_stickout_in"] * IN, abs=1e-3
    )
    journal_hold = PLAN["setups"][4]["lathe_hold"]
    assert isinstance(journal_hold, dict)
    assert journal_hold["chuck"] == "chuck-4jaw-6"
    assert journal_hold["stickout_mm"] == "{{process.journal_stickout_mm}}"
    # X0's probe touch: the ball's centre on the collar's face, under its
    # broken rim.
    ball_centre = PLAN["parameters"]["probe_x_z_mm"] + 1.5875
    rim = (f["collar"]["dia_ref"] - f["land_1"]["dia_ref"]) / 2 - f["collar"]["edge_break_max"]
    assert 1.5875 < ball_centre < rim
    # The piece: faced, Setup 3's stick-out leaves about .50 in the jaws.
    assert p["blank_length_in"] - p["face_allowance_in"] - p["stickout_in"] >= 0.45
    # The socket: the reamer's full diameter reaches inside the depth band,
    # the drill's point stays in land 2.
    low, high = (v / IN for v in f["socket"]["depth"])
    # The miniature chucking reamer's 45° bevel: .005 to .010 long.
    for bevel in (0.005, 0.010):
        assert low < p["socket_ream_feed_in"] - bevel < high
    assert p["socket_drill_depth_in"] < f["land_2"]["length_nominal"] / IN
    assert p["socket_spot_in"] < low


def test_the_recipes_program_passes_every_check_it_declares(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {name for name, _keys in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("shaft_length_mm", 180.0, "shaft_length_mm"),
        ("keyseat_start_x_mm", 1.0, "keyseat_start_x_mm"),
        ("keyseat_floor_z_mm", -1.0, "keyseat_floor_z_mm"),
        ("keyseat_end_x_mm", 125.0, "keyseat_end_x_mm"),
        ("keyseat_level_count", 3, "keyseat_level_count"),
        ("keyseat_level_mm", 0.36, "keyseat_level_mm"),
        ("collar_gap_mm", 0.0, "collar_gap_mm"),
        ("front_overhang_mm", 46.0, "front_overhang_mm"),
        ("jaw_top_over_land_mm", 6.0, "jaw_top_over_land_mm"),
        ("em_projection_mm", 10.0, "em_projection_mm"),
        ("probe_y_mm", 4.7625, "probe_y_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _seed(ctx: dict, pick, change) -> dict:
    """``ctx`` with every keyseat line that ``pick`` accepts (one a level)
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = seeded["jobs"][0]["ops"][0][2]
    picked = [i for i, line in enumerate(lines) if pick(line)]
    assert picked
    for index in picked:
        lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("pick", "change", "check"),
    [
        # The keyseat's end run into the collar.
        (
            lambda line: line.startswith("G1 X1.270"),
            lambda line: line.replace("X1.270", "X0.500"),
            "keep_out",
        ),
        # The keyseat stopped short of its end.
        (
            lambda line: line.startswith("G1 X1.270"),
            lambda line: line.replace("X1.270", "X3.000"),
            "cleared",
        ),
        # The last level taken deeper than the floor.
        (
            lambda line: line.startswith("G1 Z-1.067"),
            lambda line: line.replace("Z-1.067", "Z-1.150"),
            "depth",
        ),
        # The way down rapided below land 1's top.
        (
            lambda line: line.startswith("G1 Z-0.178"),
            lambda line: "G0 Z-0.178",
            "rapid",
        ),
        # The cut pulled off the axis toward a jaw.
        (
            lambda line: line.startswith("G1 X1.270"),
            lambda line: "G1 X1.270 Y0.300 F{feed}",
            "keep_out",
        ),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(context, tmp_path, pick, change, check) -> None:
    seeded = _seed(context, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


# The live centre of record (fixtures.live-centre-mt3), against each tool's
# whole profile (_live_centre_tools). Each tool's point: its reach past the
# centred end (negative: over the work) and its radius.
def _gear_shaft_ops() -> dict[str, tuple[centre_tools.Tool, float, float]]:
    p = PLAN["parameters"]
    f = FEATURES["features"]
    land_1 = f["land_1"]["dia_ref"] / IN / 2
    land_2 = f["land_2"]["dia_ref"] / IN / 2
    # Setup 5: the stub's end stands past the journal Setup 3 roughed, which
    # ends journal_end_z_in from end T, past the collar.
    stub_end = p["journal_end_z_in"] - p["seat_z_in"] - f["collar"]["length"][1] / IN
    return {
        "Op 100/110: land 1 from the step": (centre_tools.AR, -p["rough_step_z_in"], land_1),
        # End T's rim is the stub Op 90 finished with land 2: its least
        # diameter, the mate's bore less the widest clearance.
        "Op 130: the sharp-nose tool touched on end T's rim": (
            centre_tools.SHARP_NOSE,
            0.0,
            (f["land_2"]["dia_ref"] - f["land_2"]["diametral_clearance"][1]) / IN / 2,
        ),
        "Op 130: land 1 and the collar's face": (centre_tools.SHARP_NOSE, -p["seat_z_in"], land_1),
        "Op 140: land 2 and the step": (centre_tools.SHARP_NOSE, -p["step_z_in"], land_2),
        "Op 230: the journal's passes": (
            centre_tools.AR,
            p["journal_pass_start_in"] - stub_end,
            f["journal"]["dia_ref"] / IN / 2,
        ),
        "Op 250: the front end's neck": (
            centre_tools.BLADE,
            p["front_z_in"] - stub_end,
            p["neck_dia_in"] / 2,
        ),
    }


@pytest.mark.parametrize("op", sorted(_gear_shaft_ops()))
def test_land_1_the_sharp_nose_tool_and_setup_5_keep_the_live_centre(op: str) -> None:
    tool, point, radius = _gear_shaft_ops()[op]
    mouth = PLAN["parameters"]["centre_mouth_in"]
    assert centre_tools.room_in(tool, point, radius, mouth) >= centre_tools.ROOM_IN


@pytest.mark.parametrize("radius_key", ["blank_x_in", "land_1_rough_in", "land_2_rough_in"])
def test_the_ar_tools_work_from_end_t_keeps_the_dead_centre(radius_key: str) -> None:
    # Op 60 touches the AR tool on end T's rim and roughs land 1 from Z0,
    # Op 70 roughs land 2 from Z0, and Op 90 finishes land 2 from Z0 under its
    # rough. At Z0 the tool's tailstock side reaches the live centre's nose at
    # each radius.
    p = PLAN["parameters"]
    room = centre_tools.room_in(centre_tools.AR, 0.0, p[radius_key] / 2, p["centre_mouth_in"])
    assert room < centre_tools.ROOM_IN

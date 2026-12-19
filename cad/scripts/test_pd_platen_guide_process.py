"""The platen guide's CAM recipe agrees with its model and plan.

``cad/process/pd_platen_guide/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features
the ``drilled_block`` adapter binds) with no FreeCAD, no SolidWorks and no
feature bundle, and refuses any plan number that disagrees with the model,
the shop or the holding. The posted programs are stood in for by the
recipe's own section lines under the grbl post's tool-change block, so every
check the recipe declares runs on them, and seeded faults show each check
catches what it guards.
"""

from __future__ import annotations

import copy
import re
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features

STEM = "pd_platen_guide"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "guide.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min; a tap stop's lines after its M6, ending with its M30."""
    sections = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    lines_of = {op[0]: op[2] for job in ctx["jobs"] for op in job["ops"]}
    for name, groups in RECIPE.PROGRAMS:
        text = [
            f"({name})",
            f"({ctx['comment']})",
            "(Begin preamble)",
            "G17 G90",
            "G20",
            "G54",
        ]
        keys = [group[0] if isinstance(group, tuple) else group for group in groups]
        for key in keys:
            if key in ctx["manual"]:
                manual = ctx["manual"][key]
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{manual['tool']} {manual['label']}, {manual['setting']}",
                    f"M6 T{manual['tool']}",
                    *manual["gcode"],
                ]
                continue
            job = sections[key]
            number = ctx["numbers"][job["tool"]]
            text += [
                "M5",
                f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                f"M6 T{number}",
                f"M3 S{job['rpm']:g}",
                *(
                    line.format(
                        feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}"
                    )
                    for line in lines_of[key]
                ),
            ]
        if not any(key in ctx["manual"] for key in keys):
            text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_numbers_the_tools_and_drills_all_nine_taps_from_one_zero(ctx) -> None:
    assert ctx["numbers"] == {"em-half": 1, "spot": 2, "drill-43": 3, "tap-guide": 4}
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)
    taps = sorted(
        (
            f
            for f in FEATURES["features"].values()
            if f.get("kind") == "threaded_hole" and "made_at" not in f
        ),
        key=lambda f: f["at"][0],
    )
    drilled = next(
        kwargs["centres"]
        for program, check, kwargs in ctx["expect"]
        if program == "pd-platen-guide-05-ends-drill@2" and check == "holes"
    )
    # X from the milled left end, Y down from the underside at the fixed jaw:
    # the front taps and the lock taps alike, all from the rear face.
    assert drilled == [[round(f["at"][0], 3), round(-f["at"][1], 3)] for f in taps]
    assert [f["tag"] for f in taps] == [f"A{k}" for k in range(1, 10)]
    stops = [ctx["manual"][f"tap_{k}"] for k in range(1, len(taps) + 1)]
    assert [stop["at"] for stop in stops] == drilled
    for stop, tap in zip(stops, taps):
        assert stop["tool"] == 4
        assert stop["gcode"][0] == "G53 G0 Z0.000" and stop["gcode"][-1] == "M30"
        assert f"HOLE {tap['tag']}" in stop["setting"]


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


def test_the_height_is_faced_last_on_the_stacks_its_holes_would_not_clear(ctx) -> None:
    names = [name for name, _ops in RECIPE.PROGRAMS]
    assert names.index("pd-platen-guide-05-ends-drill") < names.index("pd-platen-guide-15-height")
    stack = next(
        box
        for program, check, kwargs in ctx["expect"]
        if program == "pd-platen-guide-05-ends-drill@2" and check == "keep_out"
        for box in kwargs["boxes"]
        if box["name"] == "parallel under the rough top"
    )
    rough = PLAN["parameters"]["rough_height_mm"]
    assert stack["y"] == [-rough, -rough + PLAN["parameters"]["parallel_thickness_mm"]]


def test_squaring_sequence_uses_vise_rod_before_flat_parallel_clamping(ctx) -> None:
    # True 6-sided squaring: Setup 2 skims U (flat raw grip), Setup 3 puts
    # machined U on fixed jaw + vise rod on raw top to cut F square to U,
    # Setup 4 puts U down and machined F on fixed jaw + vise rod on raw rear
    # to cut rough top parallel to U and square to F; Setups 5-7 then grip
    # machined parallel faces flat.
    by_title = {setup["title"]: setup for setup in PLAN["setups"]}
    titles = [setup["title"] for setup in PLAN["setups"]]
    assert titles.index("Front face") < titles.index("Top face to the rough height")
    for title in ("Front face", "Top face to the rough height"):
        hold = by_title[title]["vise_hold"]
        assert hold["fixed_jaw_face"] == "machined", title
        assert hold["moving_jaw_face"] == "as_bought", title
        assert hold["moving_jaw_contact"] == "rod", title
    for program in ("pd-platen-guide-02-front", "pd-platen-guide-03-top"):
        boxes = [
            box["name"]
            for p, check, kwargs in ctx["expect"]
            if p == program and check == "keep_out"
            for box in kwargs["boxes"]
        ]
        assert "vise rod" in boxes, program
    diag_dir = _process_plans.plan_path(STEM).parent / "diagrams"
    for svg_name in ("front.svg", "top.svg"):
        svg_text = (diag_dir / svg_name).read_text(encoding="utf-8")
        assert 'class="part-rest"' in svg_text, svg_name


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("length_target_mm", 269.64, "length_target_mm"),
        ("depth_target_mm", 10.16, "depth_target_mm"),
        ("height_raw_max_mm", 9.0, "height_raw_max_mm"),
        ("blank_length_min_in", 10.66, "blank_length_min_mm"),
        ("right_end_station_mm", 271.164, "right_end_station_mm"),
        ("end_axial_doc_mm", 10.16, "end_axial_doc_mm"),
        ("drill_tip_height_mm", -1.0, "drill_tip_height_mm"),
        ("spot_dia_mm", 2.4, "under the #43"),
        ("lying_grip_mm", 7.5, "lying_grip_mm"),
        ("vise_rod_dia_mm", 8.0, "vise rod"),
        ("vise_overhang_mm", 55.48, "vise_overhang_mm"),
        ("tap_stack_max_mm", 279.4, "tap_stack_max_mm"),
        ("tap_wrench_reach_max_mm", 199.517, "tap_wrench_reach_max_mm"),
        ("parallel_thickness_mm", 5.5, "reaches the parallel"),
        ("rough_height_mm", 8.0, "reaches the parallel"),
        ("rough_height_mm", 8.9, "top_skim_min_mm"),
        ("rough_height_min_mm", 8.25, "least rough height"),
        ("stack_exit_clear_mm", 0.56, "stack_exit_clear_mm"),
        ("height_grip_mm", 6.5, "height_grip_mm"),
        ("height_jaw_clear_mm", 0.6, "height_jaw_clear_mm"),
        # The shim band the traveler prints: 26 ga's .0159 is not its floor.
        ("shim_thickness_min_mm", 0.4039, "shim_thickness_min_mm"),
        ("shim_thickness_max_mm", 0.9, "shim_thickness_max_mm"),
        ("depth_grip_mm", 6.5, "depth_grip_mm"),
        ("depth_jaw_air_mm", 3.2, "depth_jaw_air_mm"),
        # The work stop's rod: bearing under 1/8 in on the rail over the
        # thickest shim, a drop off the band, a clearance off the lowest cut.
        ("stop_rod_top_min_mm", 3.9, "bears"),
        ("stop_rod_drop_min_mm", 4.7, "stop_rod_drop_min_mm"),
        ("stop_rod_top_max_mm", 5.5, "stop_rod_drop_min_mm"),
        ("stop_clear_min_mm", 3.0, "stop_clear_min_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


@pytest.mark.parametrize(
    ("stack_in", "detail"),
    [
        # The bare 1-1/2 in parallels: the last level .0205 over the jaw tops.
        (1.5, "jaw-clearance floor"),
        # The 1-1/2 in parallels under the thinnest owned shim, 26 ga (.0159).
        (1.5 + 0.0159, "jaw-clearance floor"),
        # The sets' next height, 1-5/8 in: the jaws grip under 6 mm.
        (1.625, "vise_grip_min_mm"),
    ],
)
def test_the_height_stacks_clear_the_jaw_floor_and_still_grip(stack_in, detail) -> None:
    plan = copy.deepcopy(PLAN)
    p = plan["parameters"]
    p["height_stack_mm"] = stack_in * 25.4
    p["height_grip_mm"] = p["vise_jaw_height_mm"] - p["height_stack_mm"]
    p["height_jaw_clear_mm"] = p["height_target_mm"] - p["height_grip_mm"]
    with pytest.raises(ValueError, match=detail):
        _context(plan)


@pytest.mark.parametrize(
    ("stack_in", "detail"),
    [
        # The bare 1-1/2 in parallels: the last level .112 over the jaw tops.
        (1.5, "rule T-grip"),
        # The sets' next height, 1-5/8 in: the jaws grip under 6 mm.
        (1.625, "vise_grip_min_mm"),
    ],
)
def test_the_depth_stacks_leave_an_eighth_over_the_jaws_and_still_grip(stack_in, detail) -> None:
    plan = copy.deepcopy(PLAN)
    p = plan["parameters"]
    p["depth_stack_mm"] = stack_in * 25.4
    p["depth_grip_mm"] = p["vise_jaw_height_mm"] - p["depth_stack_mm"]
    p["depth_jaw_air_mm"] = p["depth_target_mm"] - p["depth_grip_mm"]
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_g54_keeps_setup_2s_zeros_through_the_g55_setups_and_the_stop_holds_x0(ctx) -> None:
    # Owner 2026-12-19: a setup that would overwrite G54 with another
    # reference runs in G55, and a parallel change is a G10, not a touch;
    # owner 2026-11-24: the work stop holds X0. Setup 2 zeros, then locks
    # the rod; Setups 3-4 (marked end at the right) zero only G55; Setups
    # 5-7, back in G54, take no touch-off.
    setups = {setup["id"]: setup for setup in PLAN["setups"]}
    underside = [op["id"] for op in setups["underside"]["operations"]]
    assert underside.index("probe-underside") < underside.index("set-stop-underside")
    touch = re.compile(r"Zero tab|Z zero|3D probe")
    for sid in ("front-face", "top-face-rough-height"):
        assert setups[sid]["zero"]["offset"] == "`G55`", sid
        text = " ".join(op.get("instruction_detailed", "") for op in setups[sid]["operations"])
        assert "G10 L20 P1" not in text, sid
        # The probe goes in by Measure tool in G54 (G54 Z carries its
        # length) before the G55 zeros, and the setter reference goes back
        # on G54 after them, where the file's M6 measures.
        assert text.index("Measure tool") < text.index("MDI `G55`"), sid
        tail = text[text.rindex("G10 L20 P2 Z") :]
        assert tail.index("MDI `G54`") < tail.index("Setter reference with current tool"), sid
    for sid, op_id in (
        ("rear-face-depth", "probe-rear"),
        ("ends-length-drill-tap", "probe-ends"),
        ("top-face-height", "probe-top-finish"),
    ):
        op = next(op for op in setups[sid]["operations"] if op["id"] == op_id)
        assert setups[sid]["zero"]["offset"] == "`G54`", sid
        assert not touch.search(op["instruction"] + op["instruction_detailed"]), sid
        assert "work stop" in op["instruction"], sid
    # The two G55 files select it before their first move (after the tool
    # change's resume line restates G54); every other file runs in G54.
    lines = {op[0]: op[2] for job in ctx["jobs"] for op in job["ops"]}
    for key, body in lines.items():
        assert (body[0] == "G55") == (key in RECIPE.WORK_OFFSETS), key
        assert "G55" not in body[1:], key
    # Every cutting file keeps out of the rod (drawn back in the ends file).
    rods = {
        program.partition("@")[0]
        for program, check, kwargs in ctx["expect"]
        if check == "keep_out"
        for box in kwargs["boxes"]
        if box["name"].startswith("work stop rod")
    }
    assert rods == {name for name, _ops in RECIPE.PROGRAMS if "-tap-" not in name}


def _lines(ctx: dict, key: str) -> list[str]:
    if key in ctx["manual"]:
        return ctx["manual"][key]["gcode"]
    return next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the first line of operation ``key`` (or of a tap stop)
    that ``pick`` accepts replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = _lines(seeded, key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        # The first face pass moved onto the rail's middle: a full-width slot.
        (
            "rear_face",
            lambda line: line.startswith("G0 X") and " Y" in line,
            lambda line: line.split(" Y")[0] + " Y-4.382",
            "face",
        ),
        # The left end's first pass dropped: the second takes both steps.
        (
            "ends",
            lambda line: line == "G0 X-7.765 Y8.890",
            lambda line: "G0 X-7.656 Y8.890",
            "passes",
        ),
        # A right-end pass run the other way (-Y, the rail on the cutter's
        # right under M3): climb, where the recipe declares conventional.
        (
            "ends",
            lambda line: line == "G1 Y8.890 F{feed}",
            lambda line: "G1 Y-30.000 F{feed}",
            "cut",
        ),
        # A hole drilled short of its exit.
        (
            "tap_drill",
            lambda line: line == "G1 Z-1.679 F{feed}",
            lambda line: "G1 Z0.500 F{feed}",
            "holes",
        ),
        # A peck's re-entry rapided past the depth already drilled.
        (
            "tap_drill",
            lambda line: line == "G0 Z8.158",
            lambda line: "G0 Z6.000",
            "rapid",
        ),
        # The middle hole (A5, over the parallel's length) moved onto the parallel.
        (
            "tap_drill",
            lambda line: line.startswith("G0 X134.823 "),
            lambda line: "G0 X134.823 Y-6.500",
            "keep_out",
        ),
        # The height's last level dropped under the shop's floor over the
        # jaw tops.
        (
            "top_face",
            lambda line: line == "G1 Z7.366 F{feed}",
            lambda line: "G1 Z6.500 F{feed}",
            "jaw_clearance",
        ),
        # The height's last level dropped into the jaws.
        (
            "top_face",
            lambda line: line == "G1 Z7.366 F{feed}",
            lambda line: "G1 Z5.500 F{feed}",
            "keep_out",
        ),
        # A tap stop that holds (M0) instead of ending Idle.
        ("tap_3", lambda line: line == "M30", lambda line: "M0", "tap_stop"),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(ctx, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}

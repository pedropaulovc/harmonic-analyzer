"""The knife mount's CAM recipe agrees with its model and plan.

``cad/process/sm_knife_mount/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features the
``drilled_block`` adapter binds) with no FreeCAD and no SolidWorks, and
refuses any plan number that disagrees with the model, the shop or the
holding. The posted programs are stood in for by the recipe's own section
lines under the grbl post's tool-change block (the tap file's under its own
M6, ending with its M30), so every check the recipe declares runs on them,
and seeded faults show each check catches what it guards.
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

STEM = "sm_knife_mount"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "block.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min; a tap stop's lines after its M6, ending with its M30."""
    jobs = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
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
        flat = not any(isinstance(group, tuple) for group in groups)
        sections = [groups] if flat else groups
        for keys in sections:
            first = keys[0]
            if first in ctx["manual"]:
                manual = ctx["manual"][first]
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{manual['tool']} {manual['label']}, {manual['setting']}",
                    f"M6 T{manual['tool']}",
                    *manual["gcode"],
                ]
                continue
            job = jobs[first]
            number = ctx["numbers"][job["tool"]]
            text += [
                "M5",
                f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                f"M6 T{number}",
                f"M3 S{job['rpm']:g}",
            ]
            for key in keys:
                text += [
                    line.format(
                        feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}"
                    )
                    for line in lines_of[key]
                ]
        if not any(keys[0] in ctx["manual"] for keys in sections):
            text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def _centres(ctx: dict, program: str) -> list:
    return next(
        kwargs["centres"]
        for name, check, kwargs in ctx["expect"]
        if name.startswith(program) and check == "holes"
    )


def test_context_numbers_the_tools_and_places_the_holes_from_the_model(context) -> None:
    assert context["numbers"] == {
        "em-half": 1,
        "spot": 2,
        "drill-30": 3,
        "drill-25": 4,
        "drill-31-64": 5,
        "reamer-4990": 6,
        "tap-guide": 7,
    }
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)
    f = FEATURES["features"]
    s_end = f["plus_x_side"]["plane"]["value"]
    front = f["front_face"]["plane"]["value"]
    top = f["top_seat"]["plane"]["value"]
    # sm-knife-mount-06-top-holes: X from S, Y back from F at the fixed jaw: B at .200 and .275, the
    # tap .300 BASIC beyond B.
    assert _centres(context, "sm-knife-mount-06-top-holes@1") == [
        [round(s_end - f[h]["at"][0], 3), round(f[h]["at"][2] - front, 3)]
        for h in ("dowel_hole", "stud_tap")
    ]
    b, tap = _centres(context, "sm-knife-mount-06-top-holes@1")
    assert b == [pytest.approx(0.200 * IN), pytest.approx(-0.275 * IN)]
    assert tap[0] - b[0] == pytest.approx(0.300 * IN)
    # sm-knife-mount-08-bore: X down from A, Y back from S: .824 BASIC from A, .300 from B.
    bore = f["knife_bore"]["at"]
    assert _centres(context, "sm-knife-mount-08-bore") == [
        [round(top - bore[1], 3), round(bore[0] - s_end, 3)]
    ]
    assert top - bore[1] == pytest.approx(0.824 * IN, abs=1e-3)
    # The tap file ends over the tap hole.
    assert context["manual"]["tap_stud"]["at"] == tap


def test_the_recipes_programs_pass_every_check_they_declare(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


def test_every_cut_runs_at_a_cited_4140_ht_setting() -> None:
    for setup in PLAN["setups"]:
        for op in setup["operations"]:
            if op.get("speed_kind") != "spindle":
                continue
            record = SHOP["settings"][op["settings"]]
            assert record["material"] == PLAN["material_key"] == "4140-ht-28-32-hrc"
            assert "rpm" not in op and "feed" not in op


def test_squaring_sequence_uses_vise_rod_before_flat_parallel_clamping(context) -> None:
    # True 6-sided squaring: Setup 2 skims K (flat raw grip), Setup 3 puts
    # machined K on fixed jaw + vise rod on raw F to cut U square to K,
    # Setup 4 puts K down and machined U on fixed jaw + vise rod on raw A
    # to cut F parallel to K and square to U; Setups 5-8 then grip machined
    # parallel faces flat.
    by_title = {setup["title"]: setup for setup in PLAN["setups"]}
    titles = [setup["title"] for setup in PLAN["setups"]]
    assert titles.index("Underside U") < titles.index("Front face F to the depth")
    for title in ("Underside U", "Front face F to the depth"):
        hold = by_title[title]["vise_hold"]
        assert hold["fixed_jaw_face"] == "machined", title
        assert hold["moving_jaw_face"] == "as_bought", title
        assert hold["moving_jaw_contact"] == "rod", title
    for program in ("sm-knife-mount-02-bottom", "sm-knife-mount-03-front"):
        boxes = [
            box["name"]
            for p, check, kwargs in context["expect"]
            if p == program and check == "keep_out"
            for box in kwargs["boxes"]
        ]
        assert "vise rod" in boxes, program
    # Setup 5 (S end) preserves square check on U without claiming both parallels pinned.
    s_end = by_title["S end"]
    assert "both parallels pinned" not in s_end["holding"].lower()
    assert s_end["operations"][0]["tool"] == "square"
    diag_dir = _process_plans.plan_path(STEM).parent / "diagrams"
    for svg_name in ("bottom.svg", "front.svg"):
        svg_text = (diag_dir / svg_name).read_text(encoding="utf-8")
        assert 'class="part-rest"' in svg_text, svg_name


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("front_top_max_mm", 16.0, "front_top_max_mm"),
        ("top_top_max_mm", 33.0, "top_top_max_mm"),
        ("end_top_max_mm", 27.0, "end_top_max_mm"),
        ("blank_thickness_min_in", 0.55, "thinnest bar"),
        ("blank_width_min_in", 1.17, "narrowest bar"),
        ("blank_length_min_in", 1.02, "shortest blank"),
        ("dowel_drill_tip_height_mm", 19.0, "dowel_drill_tip_height_mm"),
        ("tap_drill_tip_height_mm", 18.0, "tap_drill_tip_height_mm"),
        ("bore_drill_tip_height_mm", -3.0, "bore_drill_tip_height_mm"),
        ("bore_ream_tip_height_mm", -5.0, ".4990 reamer tip"),
        ("spot_dia_mm", 3.5, "not under the #30"),
        ("b_pin_step_mm", 0.0508, "bore_err_b_mm"),
        ("tap_x_mm", 12.0, "tap_x_mm"),
        ("bore_y_mm", 12.0, "bore_y_mm"),
        ("bore_from_a_max_mm", 20.701, "bore_from_a_max_mm"),
        ("bore_err_b_mm", 0.0369, "bore_err_b_mm"),
        ("tap_ref_x_mm", 6.35, "reference station"),
        ("bore_ream_feed_per_min_mm", 30.0, "bore_ream_feed_per_min_mm"),
        ("tap_from_b_min_mm", 7.5, "tap_from_b_min_mm"),
        ("tap_chamfer_max_mm", 2.0, "tap_chamfer_max_mm"),
        ("bore_parallelism_mm", 0.1, "bore_parallelism_mm"),
        ("broad_grip_mm", 6.8453, "broad_grip_mm"),
        ("edge_grip_mm", 20.0, "edge_grip_mm"),
        ("end_grip_mm", 19.5453, "end_grip_mm"),
        ("width_grip_mm", 22.7203, "width_grip_mm"),
        ("lying_grip_mm", 7.5, "lying_grip_mm"),
        ("vise_rod_dia_mm", 12.0, "vise rod"),
        ("tap_stack_max_mm", 272.0, "tap_stack_max_mm"),
        ("vise_bore_inset_mm", -60.0, "vise_bore_inset_mm"),
        # The work stop's rod: its underside below the parallels, its top over
        # Setup 5's jaw tops, its side over the fixed-jaw parallel, or past
        # the .550 depth's far edge.
        ("stop_rod_top_min_mm", 8.0, "stop rod"),
        ("stop_rod_top_max_mm", 23.0, "stop rod"),
        ("stop_rod_off_jaw_mm", 2.54, "stop rod"),
        ("stop_rod_off_jaw_mm", 5.5, "stop rod"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    if (
        key.startswith("blank_")
        and key.endswith("_in")
        and key[:-3] + "_mm" in PLAN["parameters"]
    ):
        # A blank band moves in both units, so the size check speaks.
        plan["parameters"][key[:-3] + "_mm"] = value * IN
    with pytest.raises(ValueError, match=detail):
        _context(plan)


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        # The broad faces on 1 in parallels: K and the .550 depth under the jaw tops.
        ({"broad_parallel_height_mm": 25.4, "broad_grip_mm": 19.5453}, "not above the jaw tops"),
        # The S end on 1/2 in parallels: the shortest blank's skimmed S under them.
        ({"end_parallel_height_mm": 12.7, "end_grip_mm": 32.2453}, "sm-knife-mount-04-s-end"),
        # Setup 7's parallels set the tap stack.
        ({"parallel_height_mm": 25.4, "edge_grip_mm": 19.5453}, "tap_stack_max_mm"),
    ],
)
def test_a_vise_hold_off_the_plans_parallels_is_refused(change, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"].update(change)
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_a_cut_at_the_wrong_material_setting_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    for setup in plan["setups"]:
        for op in setup["operations"]:
            if op.get("settings") == "endmill-ferrous-1-2-var-4fl-4140-ht-haas":
                op["settings"] = "endmill-ferrous-1-2-var-4fl-1018-cf-haas"
    with pytest.raises(ValueError, match="is not for 4140-ht-28-32-hrc"):
        _context(plan)


def _seed(ctx: dict, key: str, pick, change, last: bool = False) -> dict:
    """``ctx`` with the first (``last``: the last) line of operation ``key``
    that ``pick`` accepts replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    picked = [i for i, line in enumerate(lines) if pick(line)]
    index = picked[-1] if last else picked[0]
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        # The first front-face pass moved onto the block's middle: a full-width slot.
        (
            "front_face",
            lambda line: line.startswith("G0 X") and " Y" in line,
            lambda line: line.split(" Y")[0] + " Y-16.000",
            "face",
        ),
        # The top seat faced with the cutter plunging into the parallels.
        (
            "top_face",
            lambda line: line.startswith("G1 Z"),
            lambda line: "G1 Z-1.000 F{feed}",
            "keep_out",
        ),
        # Datum B's drill stopped short of its depth (its last peck).
        (
            "dowel_drill",
            lambda line: line.startswith("G1 Z"),
            lambda line: "G1 Z25.000 F{feed}",
            "holes",
        ),
        # The tap drill driven on through the block toward the parallels.
        (
            "tap_drill",
            lambda line: line.startswith("G1 Z"),
            lambda line: "G1 Z-1.000 F{feed}",
            "depth",
        ),
        # The 31/64 drill stopped above K.
        (
            "bore_drill",
            lambda line: line.startswith("G1 Z"),
            lambda line: "G1 Z0.500 F{feed}",
            "holes",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    context, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(context, key, pick, change, last=key in ("dowel_drill", "tap_drill"))
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


@pytest.mark.parametrize("key", ["bore_ream"])
def test_a_reamer_rapided_out_of_its_hole_is_caught(context, tmp_path, key) -> None:
    lines = next(op[2] for job in context["jobs"] for op in job["ops"] if op[0] == key)
    out_line = [line for line in lines if line.startswith("G1 Z")][-1]
    seeded = _seed(
        context,
        key,
        lambda line: line == out_line,
        lambda line: line.replace("G1", "G0").replace(" F{feed}", ""),
    )
    _post(seeded, tmp_path)
    assert "feed_out" in {finding.check for finding in _findings(seeded, tmp_path)}


def test_a_tap_file_that_lowers_the_guide_is_caught(context, tmp_path) -> None:
    seeded = copy.deepcopy(context)
    seeded["manual"]["tap_stud"]["gcode"].insert(2, "G0 Z5.000")
    _post(seeded, tmp_path)
    assert "tap_stop" in {finding.check for finding in _findings(seeded, tmp_path)}


def test_the_first_piece_takes_the_zeros_and_the_rest_go_against_the_work_stop() -> None:
    # Owner 2026-12-12 (on the sh_column_clamp sheet): a zero is taken again
    # only where its face moved; owner 2026-11-24: the work stop holds X0. A
    # setup that moves the stop sets it after its first piece's touch-offs;
    # Setups 3 and 4 keep Setup 2's rod and take no X0 touch; Setup 8 has no
    # stop and keeps the X0 probe on A (the bore is .824 BASIC from it).
    setups = {setup["id"]: setup for setup in PLAN["setups"]}
    touch = re.compile(r"Zero tab|Z zero")
    x_touch = re.compile(r"Zero tab X")

    def ops_where(setup_id: str, pattern: re.Pattern[str]) -> list[int]:
        return [
            i
            for i, op in enumerate(setups[setup_id]["operations"])
            if pattern.search(op.get("instruction_detailed", ""))
        ]

    def stops(setup_id: str) -> list[int]:
        operations = setups[setup_id]["operations"]
        return [i for i, op in enumerate(operations) if op.get("tool") == "work-stop"]

    for setup_id in ("back-face-k", "s-end", "n-end-width", "top-seat-a-height"):
        (stop,) = stops(setup_id)
        touches = ops_where(setup_id, touch)
        assert touches and max(touches) < stop, setup_id
        instruction = setups[setup_id]["operations"][stop]["instruction"]
        assert instruction.startswith(("First piece", "Blank 1")), setup_id
    for setup_id in ("underside-u", "front-face-f-depth"):
        assert not stops(setup_id) and not ops_where(setup_id, x_touch), setup_id
        assert "work stop stand from" in setups[setup_id]["datum"], setup_id
    assert not stops("knife-bore-drill-31")
    assert ops_where("knife-bore-drill-31", x_touch)

    # Every program but the bore's and the tap file keeps out of the rod, on
    # the side its X0 face names, with the plan's clearance over its top.
    ctx = _context()
    rods: dict[str, list[dict]] = {}
    for program, check, kwargs in ctx["expect"]:
        if check == "keep_out":
            rods.setdefault(program.partition("@")[0], []).extend(
                box for box in kwargs["boxes"] if box["name"] == "work stop rod"
            )
    assert {name for name, boxes in rods.items() if boxes} == {
        name for name, _ops in RECIPE.PROGRAMS
    } - {"sm-knife-mount-07-stud-tap", "sm-knife-mount-08-bore"}
    for name, boxes in rods.items():
        assert all((box["x"][0] == 0.0) == (name == "sm-knife-mount-05-width") for box in boxes), name


def test_a_parallel_change_moves_z0_by_its_nominal_step() -> None:
    # Owner ruling 2026-12-19: Z0 follows a parallel change by the nominal
    # height difference, written in with `G10` and no touch: Setup 7's 3/4 in
    # from Setup 6's 1 in, Setup 8's 1-1/2 in from Setup 7's 3/4 in.
    p = PLAN["parameters"]
    ops = {op["id"]: op for setup in PLAN["setups"] for op in setup.get("operations", ())}
    shift = re.compile(r"`G10 L20 P1 Z<the DRO Z ([+−]) (\.\d{4})>`")
    for op_id, before, after in (
        ("lower-z-top-seat", "width_parallel_height_mm", "parallel_height_mm"),
        ("raise-z-bore", "parallel_height_mm", "riser_height_mm"),
    ):
        sign, value = shift.search(ops[op_id]["instruction"]).groups()
        rise = (p[after] - p[before]) / IN
        # Taller parallels raise Z0: `− d`; shorter lower it: `+ d`.
        assert (sign == "−") == (rise > 0), op_id
        assert float(value) == pytest.approx(abs(rise), abs=5e-5), op_id
    for op_id in ("probe-top-seat", "probe-bore"):
        assert "Z zero" not in ops[op_id].get("instruction_detailed", ""), op_id
    # The setter reference after a Z0 shift needs a tool whose length Z0
    # reflects: Setup 6's end mill (still in) for Setup 7, for Setup 8 a
    # cutter loaded with Measure tool before the shift (the tap guide is in
    # after Setup 7, and the probe for the X0 pick goes in without one), and
    # for Setup 7's shift-back the #25 measured back in (its shank gauged the
    # tap drill's depth).
    for op_id in ("raise-z-bore", "load-tap-guide"):
        text = ops[op_id]["instruction"]
        assert re.search(r"console `M6 T\d`.*`G10 L20 P1 Z", text), op_id
    assert "end mill still in" in ops["lower-z-top-seat"]["instruction"]


def test_a_work_stop_rod_set_too_high_meets_the_depth_cut(tmp_path) -> None:
    # F at the .550 depth (Setup 4) is the lowest cut over the rod: a rod top
    # over the plan's band lies under it.
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["stop_rod_top_max_mm"] = 11.0
    high = _context(plan)
    _post(high, tmp_path)
    hits = [f for f in _findings(high, tmp_path) if f.check == "keep_out"]
    assert hits and all("work stop rod" in str(f) for f in hits)
    assert {f.program for f in hits} == {"sm-knife-mount-03-front.nc"}

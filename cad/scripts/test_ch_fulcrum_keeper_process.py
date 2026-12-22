"""The fulcrum keeper's CAM recipe agrees with its model and plan.

``cad/process/ch_fulcrum_keeper/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features the
``drilled_block`` adapter binds) with no FreeCAD and no SolidWorks, and
refuses any plan number that disagrees with the model, the shop or the
holding. The posted programs are stood in for by the recipe's own section
lines under the grbl post's tool-change block, so every check the recipe
declares runs on them, and seeded faults show each check catches what it
guards.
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

STEM = "ch_fulcrum_keeper"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "keeper.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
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


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {
        "em-half": 1,
        "spot": 2,
        "drill-41": 3,
        "drill-d": 4,
        "drill-f": 5,
        "drill-1-16": 6,
        "tap-guide": 7,
    }
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)
    centres = {
        program: kwargs["centres"]
        for program, check, kwargs in ctx["expect"]
        if check == "holes"
    }
    assert centres["ch-fulcrum-keeper-04-seat@2"] == [[11.938, -6.985]]
    assert centres["ch-fulcrum-keeper-05-crown-bore@3"] == [[-25.2, -6.985]]
    assert centres["ch-fulcrum-keeper-07-crown@1"] == [[-4.064, -6.985]]
    stop = ctx["manual"]["crown_tap"]
    assert stop["tool"] == 7 and stop["at"] == [-4.064, -6.985]
    assert stop["gcode"][0] == "G53 G0 Z0.000" and stop["gcode"][-1] == "M30"


def test_the_frames_turn_back_to_the_keepers_axes(ctx) -> None:
    frame = ctx["frames"]["seat"]
    d = [p - o for p, o in zip([7.874, 5.7658, 0.0], frame["origin"])]
    x, y, _z = (sum(a * b for a, b in zip(axis, d)) for axis in frame["axes"])
    assert (round(x, 3), round(y, 3)) == (11.938, -6.985)


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


def test_rule_t_grip_holds_every_vise_setup_but_the_argued_three(ctx, tmp_path) -> None:
    # Rule T-grip (owner 2026-12-12, cnc.toml [cnc.vise-grip]), read by
    # cam_nc's own report from the posted programs, the keep-out jaws and
    # each setup's vise_hold: Setups 2-4 stand on the owned parallel that
    # leaves the lowest cut at the jaws at least 1/8 in over the jaw tops
    # with the least such air. The plan's Grip note argues the three it
    # keeps (Setup 5's plumb check needs I above the jaws; Setups 6-7 have no
    # height that gives both the air and the grip), which GRIP_WAIVERS waives.
    _post(ctx, tmp_path)
    names = [name for name, _ops in RECIPE.PROGRAMS]
    report = cam_nc.grip_report(RECIPE.expectations(ctx), tmp_path, PLAN, SHOP, names)
    rows = {row["setup"]: row for row in report["setups"]}
    assert {index: row["status"] for index, row in rows.items()} == {
        2: cam_nc.GRIP_OK,
        3: cam_nc.GRIP_OK,
        4: cam_nc.GRIP_OK,
        5: "more grip available",
        6: "no owned parallel",
        7: "no owned parallel",
        8: cam_nc.GRIP_NO_CUT,
    }
    assert all("grip the part" in rows[index]["reason"] for index in (6, 7))
    # The recipe enforces the rule and waives exactly the argued setups.
    assert RECIPE.ENFORCE_GRIP and cam_nc.grip_findings(report, RECIPE.GRIP_WAIVERS) == []


def test_build_matches_freecad_cam_runtime_signatures(ctx) -> None:
    import ast
    import inspect

    runtime_path = Path(__file__).resolve().parent / "_freecad_cam_runtime.py"
    tree = ast.parse(runtime_path.read_text(encoding="utf-8"))
    signatures: dict[str, inspect.Signature] = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        args = node.args
        n_defaults = len(args.defaults)
        n_pos = len(args.args)
        params = [
            inspect.Parameter(
                arg.arg,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                default=(
                    inspect.Parameter.empty
                    if i < n_pos - n_defaults
                    else None
                ),
            )
            for i, arg in enumerate(args.args)
        ] + [
            inspect.Parameter(
                arg.arg,
                inspect.Parameter.KEYWORD_ONLY,
                default=(
                    inspect.Parameter.empty if default is None else None
                ),
            )
            for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True)
        ]
        signatures[node.name] = inspect.Signature(params)

    calls: list[str] = []

    class _FakeRuntime:
        def __getattr__(self, name: str):
            sig = signatures[name]

            def _call(*args, **kwargs):
                sig.bind(*args, **kwargs)
                calls.append(name)
                return f"{name}_result"

            return _call

    built = RECIPE.build(ctx, _FakeRuntime())
    assert "generate" in calls
    assert set(built["ops"]) == {
        group[0] if isinstance(group, tuple) else group
        for _name, groups in RECIPE.PROGRAMS
        for group in groups
    }


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("upright_top_max_mm", 35.0, "upright_top_max_mm"),
        ("blank_length_min_in", 1.27, "blank_length_min_mm"),
        ("west_level_mm", 18.0, "west_level_mm"),
        ("inner_level_mm", 19.0, "inner_level_mm"),
        ("foot_level_mm", 1.2, "foot_level_mm"),
        ("hold_tip_height_mm", 24.0, "hold_tip_height_mm"),
        ("bore_drill_past_mm", 1.0, "bore_tip_height_mm"),
        ("apex_drill_past_mm", 0.0, "apex_tip_height_mm"),
        ("arch_rough_woc_mm", 4.5, "arch_rough_woc_mm"),
        ("arch_past_mm", 0.5, "arch_depth_mm"),
        ("step_level_mm", 1.27, "step_level_mm"),
        ("lying_stepover_mm", 3.4, "lying_stepover_mm"),
        ("inner_stepover_mm", 3.4, "inner_stepover_mm"),
        ("width_stepover_mm", 3.4, "width_stepover_mm"),
        ("seat_stepover_mm", 3.4, "seat_stepover_mm"),
        ("vise_rod_dia_mm", 12.0, "vise rod"),
        ("half_mill_projection_mm", 10.0, "holder's face"),
        ("hold_spot_dia_mm", 2.6, "not under its drill"),
        ("apex_spot_dia_mm", 1.6, "under its drill"),
        ("tap_reach_min_mm", 7.0, "tap_reach_min_mm"),
        ("tap_stack_max_mm", 266.7, "tap_stack_max_mm"),
        ("lying_grip_mm", 7.5, "lying_grip_mm"),
        ("riser_height_mm", 30.0, "lying_grip_mm"),
        ("skim_grip_mm", 6.8453, "skim_grip_mm"),
        ("skim_parallel_height_mm", 38.1, "skim_grip_mm"),
        ("width_grip_mm", 13.1953, "width_grip_mm"),
        ("width_parallel_height_mm", 31.75, "width_grip_mm"),
        # The work stop's rod clears the parallels and the upright jaw tops,
        # and lies between Setup 4's inner parallels (its underside is below
        # their top there): a centre band nearer either parallel is refused.
        ("stop_rod_top_min_mm", 8.0, "stop rod"),
        ("stop_rod_top_max_mm", 20.0, "stop rod"),
        ("stop_rod_y_min_mm", 7.5, "inner parallels"),
        ("stop_rod_y_max_mm", 10.6, "inner parallels"),
        ("foot_hole_station_from_i_mm", 12.5, "foot_hole_station_from_i_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _lines(ctx: dict, key: str) -> list[str]:
    if key in ctx["manual"]:
        return ctx["manual"][key]["gcode"]
    return next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    seeded = copy.deepcopy(ctx)
    lines = _lines(seeded, key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        (
            "crown",
            lambda line: line.startswith("G2 X-25.200 Y6.350"),
            lambda line: "G3" + line[2:],
            "outline",
        ),
        (
            "crown",
            lambda line: line.startswith("G2 X-38.535"),
            lambda line: line.replace("X-38.535", "X-38.789"),
            "outline",
        ),
        (
            "step",
            lambda line: line == "G1 Z8.128 F{feed}",
            lambda line: "G1 Z8.382 F{feed}",
            "cleared",
        ),
        (
            "step",
            lambda line: line == "G0 X-12.116 Y-22.860",
            lambda line: "G0 X-12.624 Y-22.860",
            "passes",
        ),
        (
            "bore_open",
            lambda line: line.startswith("G1 Z"),
            lambda line: "G1 Z15.000 F{feed}",
            "holes",
        ),
        (
            "crown_drill",
            lambda line: line.startswith("G1 Z27.389"),
            lambda line: "G1 Z29.000 F{feed}",
            "holes",
        ),
        (
            "foot_drill",
            lambda line: line.startswith("G0 X11.938"),
            lambda line: "G0 X12.446 Y-6.985",
            "holes",
        ),
        (
            "crown_tap",
            lambda line: line == "M30",
            lambda line: "M0",
            "tap_stop",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(ctx, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


def _step_with(ctx: dict, change) -> dict:
    seeded = copy.deepcopy(ctx)
    lines = _lines(seeded, "step")
    lines[:] = change(lines)
    return seeded


def _wall_pass_reversed(lines: list[str]) -> list[str]:
    start = lines.index("G0 X-12.116 Y-22.860")
    body = [
        line.replace("Y-22.860", "Y0").replace("Y8.890", "Y-22.860").replace("Y0", "Y8.890")
        for line in lines[start:]
    ]
    return [*lines[:start], *body]


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        (
            lambda lines: [line.replace("X-12.624", "X-13.624") for line in lines],
            "radial > 0.508",
        ),
        (_wall_pass_reversed, "cuts conventional under M3, declared climb"),
        # A pass that ends over the part: the cutter turns in the cut.
        (
            lambda lines: [line.replace("G1 Y-22.860", "G1 Y-12.000") for line in lines],
            "radial > 3.810",
        ),
    ],
)
def test_the_step_turns_in_air_and_its_wall_pass_climbs_through_the_stock_left(
    ctx, tmp_path, change, detail
) -> None:
    seeded = _step_with(ctx, change)
    _post(seeded, tmp_path)
    found = [f for f in _findings(seeded, tmp_path) if f.check == "engagement"]
    assert any(detail in f.detail for f in found), found


def test_squaring_sequence_uses_vise_rod_and_plumbs_seat_setup(ctx) -> None:
    setups = PLAN["setups"]
    # Setup 3 (inner face I) and Setup 4 (width N) use the 1/8 in vise rod
    # against the moving jaw with a machined face flat on the fixed jaw.
    for index in (2, 3):
        vh = setups[index]["vise_hold"]
        assert vh["fixed_jaw_face"] == "machined"
        assert vh["moving_jaw_face"] == "as_bought"
        assert vh["moving_jaw_contact"] == "rod"
    keepout_names = {
        program: {box["name"] for box in kwargs["boxes"]}
        for program, check, kwargs in ctx["expect"]
        if check == "keep_out"
    }
    for program in ("ch-fulcrum-keeper-02-inner", "ch-fulcrum-keeper-03-width"):
        assert "vise rod" in keepout_names[program]

    # Setup 5 (seat) rests on a sawn end: never pins both parallels, plumbs
    # machined I against the 1-2-3 block with the .0015 feeler leaf first.
    seat_setup = setups[4]
    assert "both parallels pinned" not in seat_setup["holding"].lower()
    assert {"blocks-123", "feelers"} <= set(seat_setup["uses"])
    plumb_op = seat_setup["operations"][0]
    assert "1-2-3 block" in plumb_op["instruction"].lower()
    assert ".0015" in plumb_op["instruction"]
    assert plumb_op["diagram"]["file"] == "diagrams/square-check.svg"

    # Both vise-rod SVGs draw the 1/8 in vise rod with class="part-rest".
    diagrams = _process_plans.plan_path(STEM).parent / "diagrams"
    for svg_name in ("inner.svg", "width.svg"):
        text = (diagrams / svg_name).read_text(encoding="utf-8")
        assert 'class="part-rest"' in text
        assert 'class="stop-rod"' not in text


def test_blank_1_takes_the_zeros_and_blank_2_goes_against_the_work_stop() -> None:
    # Owner 2026-12-12 (on the sh_column_clamp sheet): a zero is taken again
    # only where its face moved; owner 2026-11-24: the work stop holds X0.
    # Each setup that moves the stop takes its zeros on blank 1 before it
    # sets the rod; a setup whose stop stands takes no touch-off at all.
    mill = [s for s in PLAN["setups"] if s.get("machine_ref") == "pm-30mv"]
    stop_stands = {"inner-face-i", "near-side-n-width", "foot-tip-l-step"}
    touch = re.compile(r"3D probe|Zero tab|Z zero|`G54` [XZ]0")
    for setup in mill:
        operations = setup["operations"]
        stops = [i for i, op in enumerate(operations) if op.get("tool") == "work-stop"]
        touches = [
            i
            for i, op in enumerate(operations)
            if touch.search(op["instruction"] + op.get("instruction_detailed", ""))
        ]
        if setup["id"] in stop_stands:
            assert not stops and not touches, setup["id"]
            assert "work stop stand from" in setup["datum"], setup["id"]
            continue
        (stop,) = stops
        assert touches and max(touches) < stop, setup["id"]
        assert "Blank 1" in operations[stop]["instruction"], setup["id"]

    # Every cutting program keeps out of the rod, on the side its X0 face
    # names, with the plan's clearance over the rod's highest top.
    ctx = _context()
    rods: dict[str, list[dict]] = {}
    for program, check, kwargs in ctx["expect"]:
        if check == "keep_out":
            rods.setdefault(program.partition("@")[0], []).extend(
                box for box in kwargs["boxes"] if box["name"] == "work stop rod"
            )
    assert set(rods) == {name for name, _ops in RECIPE.PROGRAMS} - {"ch-fulcrum-keeper-08-crown-tap"}
    assert all(rods.values())
    right = {
        "ch-fulcrum-keeper-05-crown-bore",
        "ch-fulcrum-keeper-06-step",
        "ch-fulcrum-keeper-07-crown",
    }
    for name, boxes in rods.items():
        assert all((box["x"][0] == 0.0) == (name in right) for box in boxes), name


def test_a_work_stop_rod_set_too_high_meets_the_foot_tip_cut(tmp_path) -> None:
    # The foot tip, faced to the .650 length over Setup 7's parallels, is the
    # lowest cut over the rod: a rod top over the plan's band lies under it.
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["stop_rod_top_max_mm"] = 11.6
    high = _context(plan)
    _post(high, tmp_path)
    hits = [f for f in _findings(high, tmp_path) if f.check == "keep_out"]
    assert hits and all("work stop rod" in str(f) for f in hits)
    assert {f.program for f in hits} == {"ch-fulcrum-keeper-06-step.nc"}

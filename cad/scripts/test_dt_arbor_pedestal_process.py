"""The arbor pedestal's CAM recipe agrees with its model and plan.

``cad/process/dt_arbor_pedestal/cam.py`` writes every path itself; its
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

STEM = "dt_arbor_pedestal"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "pedestal.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section (a FreeCAD Job: a group, or a program's flat keys) an M6 block
    (M5, the operator's %msg, M6, M3) and its operations' lines, the feeds in
    in/min; a tap stop's lines after its M6, ending with its M30."""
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


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {
        "em-half": 1,
        "spot": 2,
        "drill-15": 3,
        "drill-v": 4,
        "drill-43": 5,
        "tap-guide": 6,
        "em-slot": 7,
    }
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)
    # The tap stop stands over the hole dt-arbor-pedestal-05-top-apex drilled, in the same frame.
    apex_holes = next(
        kwargs["centres"]
        for program, check, kwargs in ctx["expect"]
        if program == "dt-arbor-pedestal-05-top-apex@2" and check == "holes"
    )
    stop = ctx["manual"]["tap_apex"]
    assert apex_holes == [stop["at"]]
    assert stop["tool"] == 6
    assert stop["gcode"][0] == "G53 G0 Z0.000" and stop["gcode"][-1] == "M30"


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("depth_top_mm", 29.0, "depth_top_mm"),
        ("upright_top_max_mm", 57.0, "upright_top_max_mm"),
        ("step_floor_mm", 12.0, "step_floor_mm"),
        ("step_station_mm", 5.08, "step_station_mm"),
        ("step_level_mm", 3.0, "does not divide"),
        ("outline_rough_level_mm", 4.0, "does not divide"),
        ("hold_tip_depth_mm", 6.0, "hold_tip_depth_mm"),
        ("bore_tip_height_mm", -2.0, "bore_tip_height_mm"),
        ("apex_tip_height_mm", 47.0, "apex_tip_height_mm"),
        ("bore_spot_dia_mm", 1.9, "between the pilot"),
        ("hold_spot_dia_mm", 4.7, "not under its drill"),
        ("tap_reach_max_mm", 15.5, "tap_reach_max_mm"),
        ("step_grip_mm", 11.0, "step_grip_mm"),
        # The 1-1/4 in parallels' grip Setups 2 and 3 stood on before rule T-grip.
        ("depth_grip_mm", 13.1953, "depth_grip_mm"),
        ("width_grip_mm", 13.1953, "width_grip_mm"),
        # Over Setup 3's 1 in parallels' grip, under Setup 2's.
        ("vise_rod_dia_mm", 20.0, "vise_rod_dia_mm"),
        ("far_face_stock_mm", 0.5, "depth_top_mm"),
        ("vise_foot_inset_mm", -60.0, "vise_foot_inset_mm"),
        ("vise_step_inset_mm", -50.1269, "vise_step_inset_mm"),
        ("tap_stack_max_mm", 249.428, "tap_stack_max_mm"),
        ("strap_net_width_mm", 14.3, "strap_net_width_mm"),
        ("step_prove_raise_mm", 25.4, "step_prove_raise_mm"),
        ("depth_top_min_mm", 29.21, "depth_top_min_mm"),
        ("step_floor_max_mm", 11.938, "step_floor_max_mm"),
        ("seat_grip_mm", 30.0, "seat_grip_mm"),
        ("seat_proud_max_mm", 35.0, "seat_proud_max_mm"),
        ("top_proud_mm", 32.0, "top_proud_mm"),
        ("strap_gap_mm", 4.0, "strap_gap_mm"),
        ("pad_grip_mm", 2.0828, "pad_grip_mm"),
        ("pad_reach_mm", 15.0, "pad_reach_mm"),
        # The work stop's rod: under the jaw tops, over Setup 3's parallels.
        ("stop_rod_top_min_mm", 12.0, "stop rod"),
        ("stop_rod_top_max_mm", 26.0, "stop rod"),
        ("vise_pad_inset_mm", -45.0469, "vise_pad_inset_mm"),
        ("pad_finish_min_mm", 4.191, "pad_finish_min_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_a_step_floor_below_the_jaw_tops_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    params = plan["parameters"]
    params["step_riser_height_mm"] = 31.75
    params["step_grip_mm"] = params["vise_jaw_height_mm"] - 31.75
    with pytest.raises(ValueError, match="not above the jaw tops"):
        _context(plan)


def _jaw() -> float:
    return PLAN["parameters"]["vise_jaw_height_mm"]


def test_rule_t_grip_holds_every_vise_setup_but_the_step(ctx, tmp_path) -> None:
    # Rule T-grip (owner 2026-12-12, cnc.toml [cnc.vise-grip]), read by
    # cam_nc's own report from the programs, the keep-out jaws and each
    # setup's vise_hold: every vise setup stands on the owned parallel that
    # leaves its lowest cut at the jaws at least 1/8 in over the jaw tops with
    # the least such air. Setup 5's step has no such height (1-1/2 in grips
    # under a third of the part), so the plan keeps its 1-3/8 in pair and
    # says why; GRIP_WAIVERS waives it alone.
    _post(ctx, tmp_path)
    names = [name for name, _ops in RECIPE.PROGRAMS]
    report = cam_nc.grip_report(RECIPE.expectations(ctx), tmp_path, PLAN, SHOP, names)
    step = 1 + next(
        i for i, s in enumerate(PLAN["setups"]) if s["id"] == "step-strap-arbor-bore"
    )
    rows = {row["setup"]: row for row in report["setups"]}
    assert rows[step]["status"] == "no owned parallel"
    assert "grip the part" in rows[step]["reason"]
    assert {
        index: row["status"]
        for index, row in rows.items()
        if index != step and row["status"] not in (cam_nc.GRIP_OK, cam_nc.GRIP_NO_CUT)
    } == {}
    assert RECIPE.ENFORCE_GRIP and cam_nc.grip_findings(report, RECIPE.GRIP_WAIVERS) == []


def test_the_rigidity_holds_are_the_plans(ctx) -> None:
    # Owner ruling 2026-11-29 (traveler rule T9): Setups 4 and 6 both stand
    # on the 6 in set's 1/2 in parallels (bridging the PM-6 vise's central
    # leadscrew channel), each cut at most 1 in above the jaw tops; Setup 8's
    # strap on the shop-made pad, which the outline's cutter keeps off.
    params = PLAN["parameters"]
    assert params["seat_parallel_height_mm"] == pytest.approx(0.5 * 25.4)
    assert params["parallel_height_mm"] == pytest.approx(0.5 * 25.4)
    assert params["seat_proud_max_mm"] <= 25.4
    assert params["top_proud_mm"] <= 25.4
    outline_boxes = next(
        kwargs["boxes"]
        for program, check, kwargs in ctx["expect"]
        if program == "dt-arbor-pedestal-08-outline" and check == "keep_out"
    )
    pad = next(box for box in outline_boxes if box["name"] == "pad")
    # Up to the strap's underside: the jaw tops plus the gap it fills.
    assert pad["z_top"] == pytest.approx(
        params["foot_grip_mm"] + params["strap_gap_mm"], abs=0.01
    )
    # The pad blank is gripped on its ends; the jaws stand above its face.
    pad_boxes = next(
        kwargs["boxes"]
        for program, check, kwargs in ctx["expect"]
        if program == "dt-arbor-pedestal-07-pad" and check == "keep_out"
    )
    assert {box["name"] for box in pad_boxes} == {"moving jaw", "fixed jaw"}
    assert all(box["z_top"] > 0 for box in pad_boxes)


def test_the_seat_on_taller_parallels_is_refused() -> None:
    # The next pair up in the 6 in set, 5/8 in, stands the faced seat over
    # 1 in above the jaw tops: Setup 4 stays on the 1/2 in pair.
    plan = copy.deepcopy(PLAN)
    params = plan["parameters"]
    rise = 15.875 - params["seat_parallel_height_mm"]
    params["seat_parallel_height_mm"] = 15.875
    params["seat_grip_mm"] = _jaw() - 15.875
    params["seat_proud_max_mm"] += rise
    with pytest.raises(ValueError, match="above the jaw tops, over"):
        _context(plan)


def test_squaring_order_and_vise_rod_keeps_faces_orthogonal(ctx) -> None:
    """Rule T22: Setup 2 faces near end N perpendicular to as-bought W with a
    1/8 in vise rod on raw E; Setup 3 puts machined N on the fixed jaw with
    the vise rod on raw F to cut E parallel to W; Setup 4 grips parallel W/E
    flat on 1/2 in parallels (bridging the leadscrew slot) and plumbs N
    square to the fixed-jaw top."""
    names = [name for name, _ops in RECIPE.PROGRAMS]
    assert names[:3] == [
        "dt-arbor-pedestal-01-depth",
        "dt-arbor-pedestal-02-width",
        "dt-arbor-pedestal-03-seat",
    ]
    s2, s3, s4 = PLAN["setups"][1], PLAN["setups"][2], PLAN["setups"][3]
    assert s2["vise_hold"]["fixed_jaw_face"] == "as_bought"
    assert s2["vise_hold"]["moving_jaw_contact"] == "rod"
    assert s3["vise_hold"]["fixed_jaw_face"] == "machined"
    assert s3["vise_hold"]["moving_jaw_contact"] == "rod"
    assert s4["vise_hold"]["moving_jaw_contact"] == "flat"
    assert {"square", "feeler"} <= set(s4["uses"])
    assert "tap it down onto the bed" not in s4["holding"].lower()
    assert "plumb" in s4["holding"].lower()

    rod_dia = PLAN["parameters"]["vise_rod_dia_mm"]
    for prog, across in (
        ("dt-arbor-pedestal-01-depth", PLAN["parameters"]["bar_x_max_mm"]),
        ("dt-arbor-pedestal-02-width", PLAN["parameters"]["depth_top_max_mm"]),
    ):
        boxes = next(
            kwargs["boxes"]
            for p_name, check, kwargs in ctx["expect"]
            if p_name == prog and check == "keep_out"
        )
        by_name = {b["name"]: b for b in boxes}
        assert "vise rod" in by_name, prog
        assert by_name["vise rod"]["y"][0] == pytest.approx(-across - rod_dia)
        assert by_name["moving jaw"]["y"][0] == pytest.approx(
            -across - rod_dia - RECIPE.JAW_DEPTH_MM
        )


def test_setup_6_jaws_across_the_bore_are_refused() -> None:
    plan = copy.deepcopy(PLAN)
    params = plan["parameters"]
    drop = params["parallel_height_mm"]
    params["parallel_height_mm"] = 0.0
    params["upright_grip_mm"] = _jaw() - params["parallel_height_mm"]
    params["top_proud_mm"] -= drop
    # The tap's stack stands on the parallels too (rounded down to .01 in).
    stack_in = (params["tap_stack_max_mm"] + drop) / 25.4
    params["tap_stack_max_mm"] = int(stack_in * 100 + 1e-9) / 100 * 25.4
    with pytest.raises(ValueError, match="reach the bore"):
        _context(plan)


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        # A pad reaching the flanks: the outline would cut it.
        ({"pad_length_max_mm": 45.0}, "reaches the outline"),
        # A short pad leaves the crown out past it more than 1 in.
        ({"pad_length_min_mm": 20.0, "pad_reach_mm": 30.292}, "past the pad, over"),
        # A pad band the measured gap does not fall in.
        ({"pad_thickness_min_mm": 4.5}, "not inside the pad's"),
        # A blank too short for the pad and its two saw cuts.
        ({"pad_blank_length_min_mm": 40.0}, "faced middle"),
    ],
)
def test_a_strap_pad_that_does_not_fit_is_refused(changes, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"].update(changes)
    with pytest.raises(ValueError, match=detail):
        _context(plan)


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
        # The width's first face pass moved onto the blank's middle: a slot.
        (
            "width",
            lambda line: line.startswith("G0 X") and " Y" in line,
            lambda line: line.split(" Y")[0] + " Y-15.000",
            "face",
        ),
        # A step pass run back along +Y: climb with M3.
        (
            "step",
            lambda line: line.startswith("G1 Y"),
            lambda line: "G1 Y60.000 F{feed}",
            "cut",
        ),
        # The step's last pass moved into the foot.
        (
            "step",
            lambda line: line.startswith("G0 X-11.430 "),
            lambda line: "G0 X-9.000 " + line.split(" ", 2)[2],
            "passes",
        ),
        # The bore drilled short of the strap's far side.
        (
            "bore_drill",
            lambda line: line == "G1 Z-3.877 F{feed}",
            lambda line: "G1 Z2.000 F{feed}",
            "holes",
        ),
        # The crown cut conventional (G3).
        (
            "outline",
            lambda line: line.startswith("G2 "),
            lambda line: "G3" + line[2:],
            "outline",
        ),
        # The finish pass's flank stepped .010 into the part.
        (
            "outline",
            lambda line: line.startswith("G1 X") and " Y" in line,
            lambda line: (
                f"G1 X{float(line.split()[1][1:]) - 0.254:.3f} " + line.split(" ", 2)[2]
            ),
            "outline",
        ),
        # A tap stop that holds (M0) instead of ending Idle.
        (
            "tap_apex",
            lambda line: line == "M30",
            lambda line: "M0",
            "tap_stop",
        ),
        # The pad's last levels sent toward the fixed jaw: the cutter, below
        # the jaw tops, cuts the jaw.
        (
            "pad",
            lambda line: line == "G1 Z1.252 F{feed}",
            lambda line: line + "\nG1 Y-5.000 F{feed}",
            "keep_out",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(ctx, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


def test_a_bounded_face_narrower_than_the_cutter_is_refused() -> None:
    assert RECIPE._between_stations((-12.7, 0.0), 6.35, 6.35) == [-6.35]
    with pytest.raises(ValueError, match="narrower than the cutter"):
        RECIPE._between_stations((-10.0, 0.0), 6.35, 6.35)


def test_blank_1_takes_the_zeros_and_blank_2_goes_against_the_work_stop() -> None:
    # Owner 2026-12-12 (on the sh_column_clamp sheet): a zero is taken again
    # only where its face moved; owner 2026-11-24: the work stop holds X0.
    # Setups 2, 4 and 5 take their zeros on blank 1 before setting the rod;
    # Setup 3 keeps Setup 2's rod and takes no touch-off at all.
    setups = {s["id"]: s for s in PLAN["setups"]}
    touch = re.compile(r"3D probe|Zero tab|Z zero|`G54` [XZ]0")
    for name in ("near-end-depth", "face-e-width", "seat-hold-down-hole", "step-strap-arbor-bore"):
        setup = setups[name]
        operations = setup["operations"]
        stops = [i for i, op in enumerate(operations) if op.get("tool") == "work-stop"]
        touches = [
            i
            for i, op in enumerate(operations)
            if touch.search(op["instruction"] + op.get("instruction_detailed", ""))
        ]
        if name == "face-e-width":
            assert not stops and not touches
            assert "work stop stand from" in setup["datum"]
            continue
        (stop,) = stops
        assert touches and max(touches) < stop, name
        assert "Blank 1" in operations[stop]["instruction"], name

    # Setups 2-5's programs keep out of the rod, on the side its X0 face
    # names, with the plan's clearance over the rod's highest top.
    ctx = _context()
    rods: dict[str, list[dict]] = {}
    for program, check, kwargs in ctx["expect"]:
        if check == "keep_out":
            rods.setdefault(program.partition("@")[0], []).extend(
                box for box in kwargs["boxes"] if box["name"] == "work stop rod"
            )
    held = {name: boxes for name, boxes in rods.items() if boxes}
    assert set(held) == {
        "dt-arbor-pedestal-01-depth",
        "dt-arbor-pedestal-02-width",
        "dt-arbor-pedestal-03-seat",
        "dt-arbor-pedestal-04-step-bore",
    }
    for name, boxes in held.items():
        left = name != "dt-arbor-pedestal-04-step-bore"
        assert all((box["x"][1] == 0.0) == left for box in boxes), name


def test_a_work_stop_rod_set_too_high_meets_the_near_end_cut(tmp_path) -> None:
    # The near end, faced to 1.160 over Setup 2's parallels, is the lowest
    # cut over the rod: a rod top over the plan's band lies under it.
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["stop_rod_top_max_mm"] = 23.5
    high = _context(plan)
    _post(high, tmp_path)
    hits = [f for f in _findings(high, tmp_path) if f.check == "keep_out"]
    assert hits and all("work stop rod" in str(f) for f in hits)
    assert {f.program for f in hits} == {"dt-arbor-pedestal-01-depth.nc"}

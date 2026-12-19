"""The pinion pivot block's CAM recipe agrees with its model and plan.

``cad/process/dt_pinion_pivot_block/cam.py`` writes every path itself; its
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

STEM = "dt_pinion_pivot_block"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "block.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min."""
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
        for group in groups:
            key = group[0] if isinstance(group, tuple) else group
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
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def _centres(ctx: dict, prefix: str) -> list:
    return next(
        kwargs["centres"]
        for program, check, kwargs in ctx["expect"]
        if program.startswith(prefix) and check == "holes"
    )


def test_context_numbers_the_tools_and_places_the_holes_from_the_model(context) -> None:
    assert context["numbers"] == {
        "em-half": 1,
        "spot": 2,
        "drill-9": 3,
        "drill-c": 4,
        "drill-f": 5,
        "reamer": 6,
    }
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)
    f = FEATURES["features"]
    # dt-pinion-pivot-block-05-front-bores: X from B, Y back from the west end at the fixed jaw.
    bottom, west = f["bottom_face"]["plane"]["value"], f["west_end"]["plane"]["value"]
    assert _centres(context, "dt-pinion-pivot-block-05-front-bores") == [
        [round(f[h]["at"][1] - bottom, 3), round(west - f[h]["at"][0], 3)]
        for h in ("pivot_bore", "lift_bore")
    ]
    # dt-pinion-pivot-block-03-top-holds: X from the back face, Y back from
    # finished east end E at the fixed jaw.
    east = f["east_end"]["plane"]["value"]
    assert _centres(context, "dt-pinion-pivot-block-03-top-holds") == [
        [round(f[h]["at"][2], 3), round(f[h]["at"][0] - east, 3)]
        for h in ("west_hold_down", "east_hold_down")
    ]


def test_the_recipes_programs_pass_every_check_they_declare(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("edge_top_max_mm", 27.0, "edge_top_max_mm"),
        ("upright_top_max_mm", 54.0, "upright_top_max_mm"),
        ("blank_length_min_in", 1.0, "shortest blank"),
        ("blank_width_min_in", 1.65, "narrowest bar"),
        ("hold_tip_height_mm", -2.0, "hold_tip_height_mm"),
        ("bore_tip_height_mm", -2.5, "bore_tip_height_mm"),
        ("lift_tip_height_mm", -2.5, "lift_tip_height_mm"),
        ("ream_tip_height_mm", -3.0, "reamer tip"),
        ("spot_dia_mm", 4.9, "between the pilot"),
        ("east_skim_mm", 1.27, "upright_top_max_mm"),
        ("hold_east_y_mm", -7.0, "hold_east_y_mm"),
        ("vise_rod_dia_mm", 20.0, "vise_rod_dia_mm"),
        ("upright_vise_rod_dia_mm", 3.175, "upright_vise_rod_dia_mm"),
        ("upright_rod_riser_height_mm", 41.275, "upright_rod_riser_height_mm"),
        ("inner_mid_spacer_mm", 36.0, "inner_mid_spacer_mm"),
        ("inner_mid_spacer_mm", 30.0, "reaches a parallel"),
        ("edge_grip_mm", 20.0, "edge_grip_mm"),
        ("lying_grip_mm", 7.5, "lying_grip_mm"),
        # The work stop's rod: under the jaw tops, on every left face, over
        # the 1 in parallels and clear of the fixed-jaw 1-1/2 in parallel.
        ("stop_rod_top_max_mm", 33.0, "stop rod"),
        ("stop_rod_top_min_mm", 29.0, "stop rod"),
        ("stop_rod_y_min_mm", 6.0, "stop rod"),
        ("stop_rod_y_max_mm", 22.0, "stop rod"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_squaring_order_vise_rod_and_spaced_parallel_clearance(context) -> None:
    """Rule T22: Setup 2 plumbs raw E before skimming B; Setup 3 puts machined
    B on the fixed jaw with a 3/16 in vise rod resting on a 1-1/8 in parallel
    against raw sawn top and plumbs K to cut E; Setup 4 puts machined E on the
    fixed jaw with the 1/8 in vise rod on raw W, captures the inner 1 in
    parallel between a flat 1/2 in parallel and a flat 1-3/8 in parallel (<=
    .030 play) so both #9 hold-down holes exit clear across its full bounded
    travel, and probes Z0 on the jaw-backed moving-jaw 1 in parallel; Setup 5
    grips parallel top/B flat and Setup 6 grips parallel W/E flat."""
    names = [name for name, _ops in RECIPE.PROGRAMS]
    assert names == [
        "dt-pinion-pivot-block-01-bottom",
        "dt-pinion-pivot-block-02-east-end",
        "dt-pinion-pivot-block-03-top-holds",
        "dt-pinion-pivot-block-04-width",
        "dt-pinion-pivot-block-05-front-bores",
    ]
    s2, s3, s4, s5, s6 = PLAN["setups"][1:6]
    assert {"square", "feelers"} <= set(s2["uses"])
    assert "tap the blank down onto both parallels" not in s2["holding"].lower()
    assert "plumb" in s2["holding"].lower()
    assert s3["vise_hold"]["fixed_jaw_face"] == "machined"
    assert s3["vise_hold"]["moving_jaw_contact"] == "rod"
    assert "1-1/8 in parallel" in s3["holding"].lower()
    assert "3/16 in" in s3["holding"].lower()
    assert {"square", "feelers"} <= set(s3["uses"])
    assert s4["vise_hold"]["fixed_jaw_face"] == "machined"
    assert s4["vise_hold"]["moving_jaw_contact"] == "rod"
    assert "1-3/8 in parallel" in s4["holding"].lower()
    assert "jaw-backed moving-jaw 1 in parallel" in s4["operations"][0]["instruction"].lower()
    assert s5["vise_hold"]["moving_jaw_contact"] == "flat"
    assert s6["vise_hold"]["moving_jaw_contact"] == "flat"

    rod_dia = PLAN["parameters"]["vise_rod_dia_mm"]
    upright_rod_dia = PLAN["parameters"]["upright_vise_rod_dia_mm"]
    for prog, across, rod_d in (
        ("dt-pinion-pivot-block-02-east-end", PLAN["parameters"]["edge_top_max_mm"], upright_rod_dia),
        ("dt-pinion-pivot-block-03-top-holds@0", PLAN["parameters"]["upright_top_max_mm"], rod_dia),
    ):
        boxes = next(
            kwargs["boxes"]
            for p_name, check, kwargs in context["expect"]
            if p_name == prog and check == "keep_out"
        )
        by_name = {b["name"]: b for b in boxes}
        assert "vise rod" in by_name, prog
        assert by_name["vise rod"]["y"][0] == pytest.approx(-across - rod_d)
        assert by_name["moving jaw"]["y"][0] == pytest.approx(
            -across - rod_d - RECIPE.JAW_DEPTH_MM
        )

    drill_boxes = next(
        kwargs["boxes"]
        for p_name, check, kwargs in context["expect"]
        if p_name == "dt-pinion-pivot-block-03-top-holds@2" and check == "keep_out"
    )
    by_name = {b["name"]: b for b in drill_boxes}
    assert "inner 1 in parallel" in by_name
    assert "flat 1/2 in spacer" in by_name
    assert "flat 1-3/8 in spacer" in by_name
    expected_inner_y_min = (
        -PLAN["parameters"]["upright_top_max_mm"]
        + PLAN["parameters"]["parallel_thickness_mm"]
        + PLAN["parameters"]["inner_mid_spacer_mm"]
    )
    assert by_name["inner 1 in parallel"]["y"] == pytest.approx([expected_inner_y_min, -12.7])
    assert by_name["flat 1/2 in spacer"]["z_top"] == pytest.approx(3.175 - 25.4)
    assert by_name["flat 1-3/8 in spacer"]["z_top"] == pytest.approx(3.175 - 25.4)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the first line of operation ``key`` that ``pick``
    accepts replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        # The first front-face pass moved onto the block's middle: a full-width slot.
        (
            "front_face",
            lambda line: line.startswith("G0 X") and " Y" in line,
            lambda line: line.split(" Y")[0] + " Y-20.000",
            "face",
        ),
        # A hold-down drilled short of its exit through B.
        (
            "hold_drill",
            lambda line: line == "G1 Z-2.496 F{feed}",
            lambda line: "G1 Z-1.000 F{feed}",
            "holes",
        ),
        # A hold-down peck re-entry rapided past the depth already drilled.
        (
            "hold_drill",
            lambda line: line == "G0 Z21.074",
            lambda line: "G0 Z15.000",
            "rapid",
        ),
        # The pivot bore's C drill stopped above the back face.
        (
            "bore_drill",
            lambda line: line == "G1 Z-2.847 F{feed}",
            lambda line: "G1 Z0.500 F{feed}",
            "holes",
        ),
        # The lift bore's F drill stopped above the back face.
        (
            "lift_drill",
            lambda line: line == "G1 Z-2.961 F{feed}",
            lambda line: "G1 Z0.500 F{feed}",
            "holes",
        ),
        # The reamer rapided out of a bore.
        (
            "bore_ream",
            lambda line: line == "G1 Z12.176 F{feed}",
            lambda line: "G0 Z12.176",
            "feed_out",
        ),
        # The west end faced with the cutter plunging into the jaws' parallels.
        (
            "west_end",
            lambda line: line.startswith("G1 Z"),
            lambda line: "G1 Z-1.000 F{feed}",
            "keep_out",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    context, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(context, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


def test_blank_1_sets_the_work_stop_after_its_touches_and_later_setups_take_no_x0() -> None:
    # Owner 2026-11-24: the work stop holds X0; 2026-12-12: a zero is taken
    # again only where its face moved; 2026-12-19: a Z0 change between
    # parallel sizes is a G10 of the nominal step. Setup 3 touches blank 1's
    # X0 on K before it locks the rod there; Setups 4-6 put their left face
    # against it and touch no X0; Setups 5 and 6 touch nothing.
    mill = {s["id"]: s for s in PLAN["setups"] if s.get("machine_ref") == "pm-30mv"}
    touch = re.compile(r"3D probe|Zero tab|Z zero")
    x_touch = re.compile(r"Zero tab X|`G54` X0")

    def text(op: dict) -> str:
        return op["instruction"] + op.get("instruction_detailed", "")

    def stops(setup: dict) -> list[int]:
        return [i for i, op in enumerate(setup["operations"]) if op.get("tool") == "work-stop"]

    assert not stops(mill["bottom-face-b"])
    east = mill["east-end"]["operations"]
    (stop,) = stops(mill["east-end"])
    touches = [i for i, op in enumerate(east) if touch.search(text(op))]
    assert touches and max(touches) < stop
    assert "Blank 1" in east[stop]["instruction"]
    for setup_id in ("top-face-height-drill", "west-end-width", "front-face-depth-drill"):
        setup = mill[setup_id]
        assert not stops(setup), setup_id
        assert "work-stop" in setup["uses"], setup_id
        assert "against the work stop's rod" in setup["holding"], setup_id
        assert not any(x_touch.search(text(op)) for op in setup["operations"]), setup_id
    for setup_id in ("west-end-width", "front-face-depth-drill"):
        operations = mill[setup_id]["operations"]
        assert not any(touch.search(text(op)) for op in operations), setup_id
        assert "G10 L20 P1 Z<the DRO Z" in operations[0]["instruction"], setup_id


def test_the_work_stop_rod_is_a_keep_out_left_of_x0_wherever_it_stands(context) -> None:
    rods: dict[str, list[dict]] = {}
    for program, check, kwargs in context["expect"]:
        if check == "keep_out":
            rods.setdefault(program.partition("@")[0], []).extend(
                box for box in kwargs["boxes"] if box["name"] == "work stop rod"
            )
    stands = {name for name, _ops in RECIPE.PROGRAMS} - {"dt-pinion-pivot-block-01-bottom"}
    assert {name for name, boxes in rods.items() if boxes} == stands
    for name in stands:
        assert all(box["x"][1] == 0.0 and box["x"][0] < 0.0 for box in rods[name]), name


def test_a_work_stop_rod_set_too_high_meets_the_front_face(tmp_path) -> None:
    # The front face, .440 over the 1-1/2 in parallels, is the lowest cut over
    # the rod: a rod top over the plan's band, still under the jaw tops, comes
    # nearer it than the plan's clearance.
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["stop_rod_top_max_mm"] = 32.2
    high = _context(plan)
    _post(high, tmp_path)
    hits = [f for f in _findings(high, tmp_path) if f.check == "keep_out"]
    assert hits and all("work stop rod" in str(f) for f in hits)
    assert {f.program for f in hits} == {"dt-pinion-pivot-block-05-front-bores.nc@0"}

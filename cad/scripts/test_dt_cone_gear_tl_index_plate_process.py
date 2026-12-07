"""The index plate's CAM recipe agrees with its model and plan.

``cad/process/dt_cone_gear_tl_index_plate/cam.py`` writes every path itself;
its ``context`` runs here on the drawing's requirement manifest with no
FreeCAD and no SolidWorks, and refuses any plan number that disagrees with
the model, the shop or the holding. The posted programs are stood in for by
the recipe's own lines under the grbl post's tool-change blocks, so every
check the recipe declares runs on them, and seeded faults show each check
catches what it guards.
"""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features

STEM = "dt_cone_gear_tl_index_plate"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "plate.step")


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
        text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54"]
        for (key,) in groups if isinstance(groups[0], tuple) else ((g,) for g in groups):
            job = sections[key]
            number = ctx["numbers"][job["tool"]]
            text += [
                "M5",
                f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                f"M6 T{number}",
                f"M3 S{job['rpm']:g}",
                *(
                    line.format(feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}")
                    for line in lines_of[key]
                ),
            ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.resume_after_tool_changes(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_drills_every_hole_the_model_has(context) -> None:
    assert context["numbers"] == {"spot": 1, "drill-31": 2, "drill-15-64": 3, "em-quarter": 4}
    holes = {
        (program, kwargs["z_bottom"]): len(kwargs["centres"])
        for program, check, kwargs in context["expect"]
        if check == "holes"
    }
    # 132 index holes, 3 screw holes and the bore's centre: all spotted; the
    # #31 drills the 132, the 15/64 the other four.
    assert sorted(holes.values()) == [4, 132, 136]
    outline = next(kwargs for _p, check, kwargs in context["expect"] if check == "outline")
    assert len(outline["tabs"]) == 4
    assert all(tab["thickness"] == PLAN["parameters"]["tab_thickness_max_mm"] for tab in outline["tabs"])


def test_the_recipes_programs_pass_every_check_they_declare(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {name for name, _groups in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("thickness_max_mm", 6.35, "thickness_max_mm"),
        ("spot_z_mm", -1.5, "spot_z_mm"),
        ("drill_31_tip_mm", -7.0, "drill_31_tip_mm"),
        ("cut_bottom_mm", -6.6, "cut_bottom_mm"),
        ("level_depth_mm", 3.0, "cut_bottom_mm"),
        ("cbore_floor_z_mm", -3.81, "cbore_floor_z_mm"),
        ("bore_aim_mm", 21.2, "outside its window"),
        ("bore_finish_r_mm", 7.3, "bore_finish_r_mm"),
        ("bore_rough_r1_mm", 6.5, "ring round the centre hole"),
        ("outline_path_r_mm", 53.0, "outline_path_r_mm"),
        ("tab_top_z_mm", -3.0, "tab_thickness|last level"),
        ("centre_x_mm", 58.0, "passes"),
        ("centre_x_mm", 70.0, "from the right end"),
        ("jaw_top_over_blank_max_mm", 1.0, "jaw_top_over_blank_max_mm"),
        ("spoil_width_max_mm", 127.5, "spoil plate"),
        ("em_projection_min_mm", 6.0, "collet"),
        ("drill_15_64_feed_per_min_mm", 100.0, "drill_15_64_feed_per_min_mm"),
        ("em_feed_per_min_mm", 300.0, "em_feed_per_min_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _seed(ctx: dict, op: str, pick, change) -> dict:
    """``ctx`` with the first line of operation ``op`` that ``pick`` accepts
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = next(o[2] for job in seeded["jobs"] for o in job["ops"] if o[0] == op)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("op", "pick", "change", "check"),
    [
        # An index hole drilled short of the spoil plate.
        ("index_holes", lambda line: line.startswith("G1 Z-8.020"), lambda line: line.replace("Z-8.020", "Z-5.000"), "holes"),
        # A counterbore gone round the climb way.
        ("bores", lambda line: line.startswith("G2 "), lambda line: line.replace("G2 ", "G3 "), "cut"),
        # The last level's hop taken under the tab's top: it cuts the tab.
        ("outline", lambda line: line.startswith("G1 Z-5.080"), lambda line: line.replace("Z-5.080", "Z-5.500"), "outline"),
        # The bore's round at size taken above the last level: its wall
        # uncut at the floor.
        ("bores", lambda line: line.startswith("G1 X70.853"), lambda line: line.replace("Z-6.858", "Z-6.000"), "cleared"),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(context, tmp_path, op, pick, change, check) -> None:
    seeded = _seed(context, op, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}

"""The nameplate's CAM recipe agrees with its model and plan.

``cad/process/fr_nameplate/cam.py`` writes its one file's paths itself (the
four holes and the outline); its ``context`` runs here on the drawing's
requirement manifest with no FreeCAD and no SolidWorks, and refuses any plan
number that disagrees with the model, the shop or the holding. The posted
program is stood in for by the recipe's own lines under the grbl post's
tool-change block, so every check the recipe declares runs on it, and seeded
faults show each check catches what it guards.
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

STEM = "fr_nameplate"
PROGRAM = "fr-nameplate-01-sheet"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "nameplate.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """The program as the runtime posts it: the grbl preamble, then an M6
    block (M5, the operator's %msg, M6, M3) and the section's lines, the
    feeds in in/min."""
    job = ctx["jobs"][0]
    number = ctx["numbers"][job["tool"]]
    text = [
        f"({PROGRAM})",
        f"({ctx['comment']})",
        "(Begin preamble)",
        "G17 G90",
        "G20",
        "G54",
        "M5",
        f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
        f"M6 T{number}",
        f"M3 S{job['rpm']:g}",
        *(
            line.format(feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}")
            for line in job["ops"][0][2]
        ),
        "M5",
        "G17 G90",
        "M2",
    ]
    (out / f"{PROGRAM}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.resume_after_tool_changes(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_accepts_the_plan_and_lays_the_plate_in_the_strip(context) -> None:
    assert context["numbers"] == {"em-sixteenth": 1}
    assert RECIPE.LOAD_FIRST_TOOL == (PROGRAM,)
    p = PLAN["parameters"]
    levels = context["levels"]
    assert len(levels) == p["level_count"]
    assert levels[-1] == pytest.approx(p["sheet_tip_z_mm"], abs=1e-3)
    # The plate and the cutter's path round it lie inside the strip.
    r = p["sheet_cutter_dia_mm"] / 2
    sx, sy = context["shift"][:2]
    xs = [x + sx for x, _y in context["outline"]]
    ys = [y + sy for _x, y in context["outline"]]
    assert min(xs) - 2 * r > 0.0
    assert max(xs) + 2 * r < p["blank_length_mm"]
    assert max(ys) + 2 * r < 0.0
    assert min(ys) - 2 * r > -p["blank_width_mm"]
    # The first plunge is inside its hole, clear of the wall.
    cx, cy = context["hole_centres"][0]
    fx, fy = context["first_plunge"]
    hole_r = FEATURES["features"]["hole_1"]["dia"][0] / 2
    assert ((fx - cx) ** 2 + (fy - cy) ** 2) ** 0.5 + r < hole_r


def test_the_holes_are_cut_inside_the_drawing_band() -> None:
    lo, hi = FEATURES["features"]["hole_1"]["dia"]
    assert lo < PLAN["parameters"]["hole_dia_target_mm"] < hi


def test_the_recipes_program_passes_every_check_it_declares(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {PROGRAM}
    total = times[PROGRAM].cutting + times[PROGRAM].air + times[PROGRAM].rapid
    assert round(total) <= PLAN["parameters"]["run_minutes"]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("sheet_cutter_dia_mm", 1.6),
        ("sheet_depth_mm", 2.0),
        ("level_depth_mm", 0.8),
        ("hole_dia_target_mm", 3.2),
        ("blank_front_margin_mm", 6.0),
        ("plate_bond_area_mm2", 4000.0),
        ("waste_bond_area_mm2", 4500.0),
        ("plunge_feed_mm_min", 60.0),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=key):
        _context(plan)


def test_an_upcut_end_mill_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    tool = next(t for t in plan["tools"] if t["id"] == "em-sixteenth")
    del tool["axial_direction"]
    with pytest.raises(ValueError, match="downcut"):
        _context(plan)


def _seed(ctx: dict, pick, change) -> dict:
    """``ctx`` with the first line that ``pick`` accepts replaced by
    ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = seeded["jobs"][0]["ops"][0][2]
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("pick", "change", "check"),
    [
        # The last level taken deeper into the spoil plate.
        (
            lambda line: line.startswith("G1 Z-0.102"),
            lambda line: line.replace("Z-0.102", "Z-0.400"),
            "depth",
        ),
        # The first plunge rapided into the strip.
        (
            lambda line: line.startswith("G1 Z1.304"),
            lambda line: "G0 Z1.304",
            "rapid",
        ),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(context, tmp_path, pick, change, check) -> None:
    seeded = _seed(context, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}

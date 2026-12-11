"""The fly-cutter bar's CAM recipe agrees with its model and plan.

``cad/process/dt_cone_tip_gear_tl_cutter_bar/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features
the bar's export binds) with no FreeCAD and no SolidWorks, and refuses any
plan number that disagrees with the model, the shop or the holding. The
posted program is stood in for by the recipe's own section lines under the
grbl post's tool-change block, so every check the recipe declares runs on
it, and seeded faults show each check catches what it guards.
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

STEM = "dt_cone_tip_gear_tl_cutter_bar"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
SHOP = _process_plans.load_shop()
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict = PLAN) -> dict:
    return RECIPE.context(FEATURES, plan, SHOP, "bar.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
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
            f"({ctx["comment"]})",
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
                f"%msg TOOL CHANGE: T{number} {ctx["names"][job["tool"]]}, SET SPINDLE TO {job["rpm"]:g} RPM",
                f"M6 T{number}",
                f"M3 S{job["rpm"]:g}",
                *(
                    line.format(feed=f"{job["feed"]:.3f}", plunge=f"{job["plunge"]:.3f}")
                    for line in lines_of[key]
                ),
            ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {"spot": 1, "drill-30": 2}
    assert ctx["manual"] == {}


def test_the_recipes_program_passes_every_check_it_declares(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("jaw_top_over_bar_mm", 12.0, "jaw_top_over_bar_mm"),
        ("drill_tip_mm", -10.0, "drill_tip_mm"),
        ("clamp_end_mm", 170.0, "clamp_end_mm"),
        ("spot_dia_mm", 3.0, "between the #30"),
        ("drill_peck_mm", 2.0, "over half the #30"),
        ("drill_projection_min_mm", 20.0, "drill_projection_min_mm"),
        ("parallel_thickness_mm", 9.525, "as wide as the bar"),
        # A parallel longer than the jaws: the spacer on its end is not gripped.
        ("parallel_length_mm", 165.1, "runs out past the jaws"),
        # A spacer reaching back along the parallel onto the bar.
        ("spacer_length_mm", 110.0, "runs into the bar"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _seed(ctx: dict, key: str, old: str, new: str) -> dict:
    """``ctx`` with the first line ``old`` of operation ``key`` replaced."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    assert old in lines, (key, old)
    lines[lines.index(old)] = new
    return seeded


@pytest.mark.parametrize(
    ("key", "old", "new", "check"),
    [
        # The #30 stopped inside the bar: no hole through.
        ("cross_drill", "G1 Z-11.506 F{feed}", "G1 Z-8.000 F{feed}", "holes"),
        # A peck re-entry rapided past the depth already drilled.
        ("cross_drill", "G0 Z-1.000", "G0 Z-2.500", "rapid"),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(
    ctx, tmp_path, key, old, new, check
) -> None:
    seeded = _seed(ctx, key, old, new)
    _post(seeded, tmp_path)
    assert {finding.check for finding in _findings(seeded, tmp_path)} >= {check}

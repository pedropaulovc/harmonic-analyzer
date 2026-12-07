"""The top frame's traveler and CAM recipe agree with its model.

``cad/process/fr_top_frame/plan.toml`` is a prechips ``flat_bar`` adapter
plan for nine pieces milled, welded and milled again as one frame; ``cam.py``
writes every path itself. Its ``context`` runs here on the drawing's
requirement manifest with no FreeCAD and no SolidWorks, and refuses any plan
number that disagrees with the model. The posted programs are stood in for by
the recipe's own section lines under the grbl post's tool-change block, so
every check the recipe declares runs on them, and seeded faults show the
checks catch what they guard.
"""

from __future__ import annotations

import copy
import math
import re
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features

STEM = "fr_top_frame"
SHOP = _process_plans.load_shop()
PLAN_TEXT = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
PLAN = tomllib.loads(PLAN_TEXT)
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "frame.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block and its operations' lines; a manual program is its
    own G-code."""
    jobs = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    lines_of = {op[0]: op[2] for job in ctx["jobs"] for op in job["ops"]}
    for name, sections in RECIPE.PROGRAMS:
        text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54"]
        if isinstance(sections[0], str):
            manual = ctx["manual"][sections[0]]
            text += ["M5", f"M6 T{manual['tool']}", *manual["gcode"]]
            (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, text)) + "\n", encoding="utf-8")
            continue
        previous = None
        for keys in sections:
            job = jobs[keys[0]]
            number = ctx["numbers"][job["tool"]]
            if previous != (number, job["rpm"]):
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                    f"M6 T{number}",
                    f"M3 S{job['rpm']:g}",
                ]
            previous = (number, job["rpm"])
            for key in keys:
                text += [
                    line.format(feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}") for line in lines_of[key]
                ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, text)) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path, program: str | None = None) -> list:
    checks = [check for check in RECIPE.expectations(ctx) if program is None or check[0].split("@")[0] == program]
    return cam_nc.verify(checks, out)


def test_plan_binds_the_frame_from_its_feature_export() -> None:
    assert PLAN["cad"] == {
        "file": f"../../out/features/{STEM}/features.toml",
        "adapter": "flat_bar",
        "part": "fr-top-frame",
    }
    assert set(re.findall(r"\{\{process\.(\w+)", PLAN_TEXT)) <= set(PLAN["parameters"])


def test_context_numbers_the_tools_in_the_plans_order(ctx) -> None:
    assert ctx["numbers"] == {tool: n for n, tool in enumerate(RECIPE.CAM_TOOLS, start=1)}
    assert set(RECIPE.CAM_TOOLS) <= {t["id"] for t in PLAN["tools"]}


def test_each_ops_first_tool_change_names_its_own_tool(ctx) -> None:
    """An op that prints `M6 T<n>` first names the recipe's number for the
    op's own tool: a renumbered tool list or a wrong number fails here."""
    for setup in PLAN["setups"]:
        for op in setup.get("operations", []):
            spans = [n for n in re.findall(r"`M6 T(\d+)`", op.get("instruction", "")) if n != "99"]
            if spans and op.get("tool") in ctx["numbers"]:
                assert int(spans[0]) == ctx["numbers"][op["tool"]], op["instruction"]


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("preweld_height_mm", 40.0),
        ("east_preweld_height_mm", 45.0),
        ("east_trim_mm", 4.0),
        ("slot_depth_mm", 11.0),
        ("set_axis_from_pre_weld_top_mm", 19.0),
    ],
)
def test_a_plan_number_off_the_model_is_refused(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=f"process.{key}"):
        _context(plan)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the last line of operation ``key`` that ``pick`` accepts
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    index = max(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


def _deepest_feed(ctx: dict, key: str) -> float:
    lines = next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)
    return min(float(m[1]) for line in lines if line.startswith("G1") for m in [re.search(r"Z(-?[\d.]+)", line)] if m)


@pytest.mark.parametrize(
    ("program", "key"),
    [
        # The knockout from the ream point stopped short of the meeting plane.
        ("fr-top-frame-17-under-rear", "knockout"),
        # The knockout from the top stopped short: the halves would not meet.
        ("fr-top-frame-19-top-rear", "ko_top_rear"),
        # The cross tap drill short of the far wall's thread depth.
        ("fr-top-frame-22-cross-rear", "tapdrill_rear"),
    ],
)
def test_a_short_hole_is_caught(ctx, tmp_path, program, key) -> None:
    deepest = _deepest_feed(ctx, key)
    seeded = _seed(
        ctx,
        key,
        lambda line: line.startswith("G1") and f"Z{deepest:.3f}" in line,
        lambda line: line.replace(f"Z{deepest:.3f}", f"Z{deepest + 2.0:.3f}"),
    )
    _post(seeded, tmp_path)
    assert "holes" in {finding.check for finding in _findings(seeded, tmp_path, program)}


def test_a_rapid_into_the_rail_tops_is_caught(ctx, tmp_path) -> None:
    deepest = _deepest_feed(ctx, "bars_face")
    seeded = _seed(
        ctx,
        "bars_face",
        lambda line: line.startswith("G1") and f"Z{deepest:.3f}" in line and "X" not in line and "Y" not in line,
        lambda line: "G0 " + line[3:],
    )
    _post(seeded, tmp_path)
    found = {finding.check for finding in _findings(seeded, tmp_path, "fr-top-frame-01-bars-top")}
    assert found & {"rapid", "rapids_clear"}, found


def test_the_knockout_halves_overlap_and_each_stays_a_twist_drill_hole(ctx) -> None:
    """File 17's half from the ream point and file 19's from the top pass
    each other, and neither is deeper than ten #51 diameters."""
    p = PLAN["parameters"]
    height = FEATURES["features"]["underside"]["grip_nominal"]
    ream_bottom_from_a = p["ream_depth_mm"] + p["ream_lead_mm"]
    d51 = next(t for t in PLAN["tools"] if t["id"] == "drill-51")["ref"]
    dia = SHOP["tools"][d51]["diameter_mm"]
    point = dia / 2 / math.tan(math.radians(59.0))  # a 118° point
    under_tip = _deepest_feed(ctx, "knockout")  # Z from the top face's rest plane
    top_tip = _deepest_feed(ctx, "ko_top_rear")  # Z from A
    fa = p["finish_allowance_mm"]
    under_full_from_top_face = under_tip + point - fa
    top_full_from_a = top_tip + point
    assert (height - top_full_from_a) - under_full_from_top_face >= 2 * p["half_overlap_mm"] - 1e-3
    assert (height - ream_bottom_from_a - under_full_from_top_face) / dia <= 10
    assert (height - top_full_from_a) / dia <= 10


def test_op_410_checks_the_j2_chamfers_the_corner_checks_charge() -> None:
    """The drawing's slot-wall R.25 MAX and tongue-root R.19 MAX meet the
    tongue's and the slot mouth's chamfers (fr_top_frame_corners C-01,
    C-02); the traveler breaks them and accepts each leg from the least the
    checks charge."""
    import fr_top_frame_corners as corners

    prep = next(
        setup for setup in PLAN["setups"] if setup.get("diagram", {}).get("file") == "diagrams/prep-file.svg"
    )
    chamfers = prep["operations"][0]
    least = sorted(check["band_mm"][0] for check in chamfers["gauge_checks"])
    assert least == pytest.approx(
        sorted((corners.SLOT_MOUTH_CHAMFER_MIN, corners.TONGUE_TOP_CHAMFER_MIN))
    )
    assert "tongues' top edges .20 × 45°" in chamfers["instruction"]
    assert "mouths .17 × 45°" in chamfers["instruction"]
    # The filing of every cutter corner to R.040 is gone with the drawing's
    # per-kind limits (Q68 (a)).
    assert not any("smooth file" in op.get("instruction", "") for op in prep["operations"])

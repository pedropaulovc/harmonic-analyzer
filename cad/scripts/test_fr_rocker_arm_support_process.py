"""The rocker arm support's traveler and CAM recipe agree with its model.

``cad/process/fr_rocker_arm_support/plan.toml`` is a prechips
``drilled_block`` adapter plan; ``cam.py`` writes every path itself. Its
``context`` runs here on the drawing's requirement manifest (the features the
adapter binds) with no FreeCAD and no SolidWorks, and refuses any plan number
that disagrees with the model, the shop or the holding. The posted programs
are stood in for by the recipe's own section lines under the grbl post's
tool-change block, so every check the recipe declares runs on them, and
seeded faults show the checks catch what they guard.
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

STEM = "fr_rocker_arm_support"
SHOP = _process_plans.load_shop()
PLAN_TEXT = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
PLAN = tomllib.loads(PLAN_TEXT)
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "support.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section (a FreeCAD Job) an M6 block (M5, the operator's %msg, M6, M3) and
    its operations' lines, the feeds in in/min; a section of the running tool
    at its speed carries on with no tool change."""
    jobs = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    lines_of = {op[0]: op[2] for job in ctx["jobs"] for op in job["ops"]}
    for name, sections in RECIPE.PROGRAMS:
        text = [
            f"({name})",
            f"({ctx['comment']})",
            "(Begin preamble)",
            "G17 G90",
            "G20",
            "G54",
        ]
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
                    line.format(
                        feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}"
                    )
                    for line in lines_of[key]
                ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text(
            "\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8"
        )


def _findings(ctx: dict, out: Path, program: str | None = None) -> list:
    checks = [
        check
        for check in RECIPE.expectations(ctx)
        if program is None or check[0].split("@")[0] == program
    ]
    return cam_nc.verify(checks, out)


def test_plan_binds_the_support_from_its_feature_export() -> None:
    assert PLAN["cad"] == {
        "file": f"../../out/features/{STEM}/features.toml",
        "adapter": "drilled_block",
        "part": "fr-rocker-arm-support",
    }
    assert set(re.findall(r"\{\{process\.(\w+)", PLAN_TEXT)) <= set(PLAN["parameters"])


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {
        "em-3-8": 1,
        "spot": 2,
        "drill-13-32": 3,
        "drill-5-16": 4,
        "chamfer": 5,
    }
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)
    plan_tools = {t["id"] for t in PLAN["tools"]}
    assert set(RECIPE.CAM_TOOLS) <= plan_tools


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


def test_every_clamping_stays_inside_the_mills_reach(ctx, tmp_path) -> None:
    """#4225: each placement's files and touches inside the spindle's Y
    reach on the table, and every file run in exactly one placement."""
    _post(ctx, tmp_path)
    travel = SHOP["machines"]["pm-30mv"]["travel_mm"]
    assert cam_nc.travel_findings(tmp_path, ctx["clampings"], travel) == []
    # The turned clampings stand the slab's far face 13.1 short of the
    # column's bracket: anything standing 4 mm farther back is refused.
    deeper = [{**c, "rear_mm": c["rear_mm"] + 4.0} for c in ctx["clampings"]]
    flagged = {f.program for f in cam_nc.travel_findings(tmp_path, deeper, travel) if f.check == "column"}
    assert flagged == {f"clamping {c['name']}" for c in ctx["clampings"] if "turned" in c["name"]}
    run = sorted(program for clamping in ctx["clampings"] for program in clamping["programs"])
    assert run == sorted(name for name, _ops in RECIPE.PROGRAMS)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("stock_top_mm", 38.0),
        ("em_plunge_feed_mm", 300.0),
        ("rough_level_mm", 3.0),
        ("rough_station_mm", 3.7),
        ("outline_depth_mm", 34.0),
        ("pocket_wall_depth_mm", 24.0),
        ("slant_station_mm", 2.6),
        ("chamfer_foot_wall_mm", 1.5),
        ("chamfer_top_wall_mm", 1.5),
        ("stud_tip_mm", -40.0),
        ("slab_strap_y_mm", 30.0),
        ("top_slab_y0_mm", 70.0),
        ("foot_slab_y0_mm", 70.0),
        ("wall_probe_y_mm", 50.0),
        ("top_half_y_min_mm", -40.0),
        ("foot_half_y_span_mm", 160.0),
        ("foot_half_column_gap_mm", 20.0),
        ("cavity_depth_mm", 13.0),
        ("foot_tip_mm", -9.0),
        ("tab_ligament_mm", 0.254),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=f"process.{key}"):
        _context(plan)


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        # Tabs low enough that side A's groove cuts them through.
        (
            {"tab_thickness_mm": 1.0, "tab_ligament_mm": -0.27},
            "cuts through the cavity tabs",
        ),
        # Setups 5 and 6's jacks moved in under the web (inside the pocket).
        ({"rim_jack_x_mm": 69.85, "rim_jack_y_mm": 63.5}, "not on the rim"),
        # The front jacks drawn back toward the middle: file 15's slot runs
        # past the rigidity screen in front of them.
        ({"front_jack_y_mm": 12.7}, "in front of its front supports"),
        # Side B's boss blocks widened over the stud holes.
        ({"boss_block_x_mm": 28.0}, "meets a block"),
        # The stud line pushed far enough back that its counterbore leaves the boss.
        ({"stud_y_mm": 37.5, "slab_strap_y_mm": 37.5}, "reaches past the boss"),
        # A wider bar: its back corners stand farther behind the corner jacks
        # than the rigidity screen allows (jacks on the rim always pass it).
        ({"bar_width_max_mm": 230.0}, "past its corner jacks"),
        # The chamfer mill so far out of the collet that under 2.5 diameters stay in it.
        ({"chamfer_projection_mm": 50.0}, "under 2.5 diameters"),
        # The chamfer mill so short out of the collet that the collet meets the slab.
        ({"chamfer_projection_mm": 30.0}, "the collet comes down to the stock's top"),
    ],
)
def test_the_holds_and_tool_screens_refuse_a_weak_setup(changes, match) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"].update(changes)
    with pytest.raises(ValueError, match=match):
        _context(plan)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the first line of operation ``key`` that ``pick``
    accepts replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("program", "key", "pick", "change", "check"),
    [
        # A corner arc of the pocket wall loop turned the wrong way (G2): the
        # cutter swings round through the wall.
        (
            "fr-rocker-arm-support-04-a-top-walls",
            "a1_walls",
            lambda line: line.startswith("G3 "),
            lambda line: "G2" + line[2:],
            "outline",
        ),
        # A foot hole's drill run into the west step clamp's lane.
        (
            "fr-rocker-arm-support-01-foot",
            "foot_drill",
            lambda line: line.startswith("G0 X"),
            lambda line: "G0 X-90.000 Y0.000",
            "keep_out",
        ),
        # A foot hole drilled short of the foot's inner face.
        (
            "fr-rocker-arm-support-01-foot",
            "foot_drill",
            lambda line: line.startswith("G1 Z-22.562"),
            lambda line: "G1 Z-15.000 F{feed}",
            "holes",
        ),
        # A stud hole's first peck rapided into the slab.
        (
            "fr-rocker-arm-support-02-studs",
            "stud_drill",
            lambda line: line.startswith("G1 Z31.877"),
            lambda line: "G0 Z31.877",
            "rapid",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, program, key, pick, change, check
) -> None:
    seeded = _seed(ctx, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path, program)}


def test_the_pocket_walls_cut_conventional_are_caught(ctx, tmp_path) -> None:
    """The wall loop run the other way round (mirrored across X0): the
    outline check judges every pass point by the spindle's turn."""
    seeded = copy.deepcopy(ctx)
    lines = next(
        op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == "a1_walls"
    )

    def mirror(line: str) -> str:
        if not re.match(r"G[123] X", line):
            return line
        line = re.sub(r"X(-?[\d.]+)", lambda m: f"X{-float(m[1]):.3f}", line)
        line = re.sub(r"I(-?[\d.]+)", lambda m: f"I{-float(m[1]):.3f}", line)
        return {"G2": "G3", "G3": "G2"}.get(line[:2], line[:2]) + line[2:]

    lines[:] = [mirror(line) for line in lines]
    _post(seeded, tmp_path)
    found = _findings(seeded, tmp_path, "fr-rocker-arm-support-04-a-top-walls")
    assert any(f.check == "cut" and "declared climb" in f.detail for f in found), found


@pytest.mark.parametrize(("key", "feature"), [("a1_walls", "pockets"), ("cavity", "cavity")])
def test_the_wall_loops_run_the_length_along_x_and_the_height_along_y(ctx, key, feature) -> None:
    """The pocket and the cavity are rectangles: the finish loop stands a
    cutter radius inside the length's walls along X and the height's along Y."""
    rec = FEATURES["features"][feature]
    r = PLAN["parameters"]["em_dia_mm"] / 2
    lines = next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)
    xs = [abs(float(v)) for line in lines if line.startswith("G") for v in re.findall(r"\bX(-?[\d.]+)", line)]
    ys = [abs(float(v)) for line in lines if line.startswith("G") for v in re.findall(r"\bY(-?[\d.]+)", line)]
    assert max(xs) == pytest.approx(rec["length_nominal"] / 2 - r, abs=1e-3)
    assert max(ys) == pytest.approx(rec["height_nominal"] / 2 - r, abs=1e-3)


def _saw_clearances(p: dict) -> dict[str, float]:
    """Setup 7: how far the jeweler's saw's arms pass the blocks under the
    rim (the plan's saw_* layout; the cavity and the outline from the feature
    export). A wall's arms (blade saw_blade_wall_mm inside it) run along it
    out over the next rim, past that rim's block saw_block_length_mm along
    it; past their own rim's block (saw_block_in_mm in from the outline) by
    the larger of the gap across the wall and the gap along it (the block
    lies across the rim's middle from the blade), along it where the cut
    through the tab ends: the blade starts past the tab's outer side and
    moves toward the rim's middle, ending at the tab's inner side, the arms'
    nearest to that block."""
    f = FEATURES["features"]
    walls = {
        "x": (f["cavity"]["length_nominal"] / 2, f["east_end"]["plane"]["value"]),
        "y": (f["cavity"]["height_nominal"] / 2, f["top_face"]["plane"]["value"]),
    }
    arm = p["saw_arm_mm"] / 2
    blade = p["tab_station_mm"] - p["tab_width_mm"] / 2
    far_end = p["saw_block_start_mm"] + p["saw_block_length_mm"]
    out = {}
    for axis, (half, outline) in walls.items():
        line = half - p["saw_blade_wall_mm"]
        out[f"{axis} walls' arms past the next block"] = line - arm - far_end
        across = outline - p["saw_block_in_mm"] - (line + arm)
        along = blade + p["saw_block_start_mm"] - arm
        out[f"{axis} walls' arms past their own block"] = max(across, along)
    return out


def test_the_saws_arms_clear_the_blocks_under_the_rim() -> None:
    p = PLAN["parameters"]
    clearances = _saw_clearances(p)
    assert min(clearances.values()) >= p["saw_clear_mm"], clearances
    # The end faces' blocks centred on their middles, as before the cavity
    # grew along X: the X walls' arms now reach over them beside the blade.
    centred = _saw_clearances({**p, "saw_block_start_mm": -p["saw_block_length_mm"] / 2})
    assert centred["x walls' arms past their own block"] < p["saw_clear_mm"], centred


def _path_z(nodes, x: float) -> float:
    """The lowest the path through ``nodes`` (along X) passes over ``x``."""
    zs = [
        a[2] + (b[2] - a[2]) * (x - a[0]) / (b[0] - a[0])
        for a, b in zip(nodes, nodes[1:])
        if min(a[0], b[0]) <= x <= max(a[0], b[0]) and a[0] != b[0]
    ]
    return min(zs)


@pytest.mark.parametrize(
    "zs",
    [
        # A wall rising in the second half-interval, then one falling in the first.
        [0.0, 0.0, 3.0, 3.0, 3.0, 0.0, 0.0],
        [3.0, 0.0, 0.0, 3.0, 0.0, 0.0, 3.0],
        # The slant's own fall, sample to sample, then a wall.
        [1.0, 0.9343, 0.8686, 0.8029, 5.0, 5.0],
    ],
)
def test_nodes_climb_before_a_wall_and_descend_after_it(zs) -> None:
    k = 0.131428
    points = [(0.5 * i, 0.0) for i in range(len(zs))]
    nodes = RECIPE._nodes(points, zs, k)
    for i in range(len(zs) - 1):
        z0, z1 = zs[i], zs[i + 1]
        for t in (0.01, 0.5, 0.99):
            z = _path_z(nodes, 0.5 * (i + t))
            if abs(z1 - z0) > k * 0.5 + 1e-6:
                assert z >= max(z0, z1) - 1e-9, (i, t, z)
            else:
                assert z >= min(z0, z1) - 1e-9, (i, t, z)


@pytest.mark.parametrize(
    ("program", "key"),
    [("fr-rocker-arm-support-06-a-foot-mill", "a2_rough"), ("fr-rocker-arm-support-12-b-foot-mill", "b2_rough")],
)
def test_a_strip_left_at_the_foot_wall_is_caught(ctx, tmp_path, program, key) -> None:
    """#4739: with the rough stopping at its last station, 2.2 mm short of the
    foot wall's allowance, the first floor pass takes the strip there about
    25 mm deep where its cut declares the finish allowance."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    wall_y = f"Y{82.55 - PLAN["parameters"]['finish_stock_mm'] - PLAN["parameters"]['em_dia_mm'] / 2 - RECIPE.WALL_GAP_MM:.3f}"
    station = PLAN["parameters"]["bar_width_max_mm"] / 2 - 7 * PLAN["parameters"]["rough_station_mm"]
    moved = [line.replace(wall_y, f"Y{station:.3f}") for line in lines]
    assert moved != lines
    lines[:] = moved
    _post(seeded, tmp_path)
    found = [f for f in _findings(seeded, tmp_path, program) if f.check == "engagement"]
    depths = [float(m.group(1)) for f in found if (m := re.search(r"meets ([\d.]+) deep", f.detail))]
    assert max(depths) > 20
    assert "cleared" in {f.check for f in _findings(seeded, tmp_path, program)}

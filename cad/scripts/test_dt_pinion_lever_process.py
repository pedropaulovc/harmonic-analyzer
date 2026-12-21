"""The pinion engage lever's CAM recipe agrees with its model and plan.

``cad/process/dt_pinion_lever/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features the
``flat_bar`` adapter binds) with no FreeCAD and no SolidWorks, and refuses
any plan number that disagrees with the model, the shop or the holding. The
posted programs are stood in for by the recipe's own section lines under the
grbl post's tool-change block, so every check the recipe declares runs on
them, and seeded faults show each check catches what it guards. The ball's
crown rings, which the flat-cutter keep-outs cannot judge, are checked here
against the crown's sphere; the seat's drill and reamer against the bore
that takes their ends away.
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

STEM = "dt_pinion_lever"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
# The posted coordinates' rounding (3 places).
TOL_MM = 0.003


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "lever.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min."""
    jobs = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    for name, groups in RECIPE.PROGRAMS:
        text = [
            f"({name})",
            f"({ctx['comment']})",
            "(Begin preamble)",
            "G17 G90",
            "G20",
            "G54",
        ]
        sections = [groups] if all(isinstance(key, str) for key in groups) else groups
        for keys in sections:
            job = jobs[keys[0]]
            number = ctx["numbers"][job["tool"]]
            text += [
                "M5",
                f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                f"M6 T{number}",
                f"M3 S{job['rpm']:g}",
            ]
            for key in keys:
                lines = next(op[2] for op in job["ops"] if op[0] == key)
                text += [
                    line.format(
                        feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}"
                    )
                    for line in lines
                ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text(
            "\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n",
            encoding="utf-8",
        )


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_accepts_the_plan_and_numbers_the_tools(context) -> None:
    assert context["numbers"] == {
        "ball": 1,
        "spot": 2,
        "drill-d": 3,
        "reamer": 4,
        "drill-f": 5,
        "em-hss": 6,
    }
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)


def test_the_recipes_programs_pass_every_check_they_declare(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


def _crown_moves(lines: list[str]) -> list[tuple[float, float]]:
    """(radius from the axis, Z) of the ball's centre-line tip along every
    feed move of a ring pass, sampled: the rings themselves stand at one
    radius, the moves between them run out, then down."""
    points = []
    x = z = None
    for line in lines:
        words = dict(re.findall(r"([XZI])(-?\d+\.\d+)", line))
        nx = float(words.get("X", x if x is not None else 0.0))
        nz = float(words.get("Z", z if z is not None else 0.0))
        if line.startswith("G1") and x is not None and z is not None:
            for k in range(11):
                t = k / 10
                points.append((abs(x + (nx - x) * t), z + (nz - z) * t))
        elif line.startswith("G3"):
            points.append((abs(nx), nz))
        x, z = nx, nz
    return points


@pytest.mark.parametrize("key", ["crown_rough", "crown_semi", "crown_finish"])
def test_the_ball_never_cuts_into_the_crown(context, key) -> None:
    """The ball's centre (its tip plus its radius) never comes nearer the
    crown's sphere centre than the sphere's radius plus the ball's, less the
    post's rounding: no ring and no move between rings gouges the dome."""
    g, rb = context["geometry"], context["cutters"]["rb"]
    crown_r = g["crown_r"]
    lines = next(op[2] for job in context["jobs"] for op in job["ops"] if op[0] == key)
    for rho, tip in _crown_moves(lines):
        centre = (rho, tip + rb)
        distance = math.hypot(centre[0], centre[1] + crown_r)
        # Past the rim the ball is beside the hub's O.D., off the sphere.
        if rho <= g["hub_r"] + rb:
            assert distance >= crown_r + rb - TOL_MM, (key, rho, tip)


def test_the_finishing_rings_leave_cusps_under_the_scallop(context) -> None:
    g, rb = context["geometry"], context["cutters"]["rb"]
    rings = [ring["a"] for ring in context["rings"]["crown_finish"]]
    assert rings[0] == 0.0
    assert rings[-1] == pytest.approx(math.asin(g["hub_r"] / g["crown_r"]))
    step = max(b - a for a, b in zip(rings, rings[1:], strict=False))
    assert (
        RECIPE.ball_cusp(rb, g["crown_r"], step)
        <= PLAN["parameters"]["scallop_max_mm"] + 1e-6
    )


def test_the_rod_on_the_seats_floor_puts_its_tip_at_the_drawings_station(
    context,
) -> None:
    """The reamer's full diameter stops on the hub's axis (the crest less the
    hub's radius): the rod's piece, as long as its station from the axis,
    stands with its tip there."""
    g, seat = context["geometry"], context["seat"]
    assert -seat["ream_z"] - g["hub_r"] == pytest.approx(g["floor_past"])
    lo, hi = FEATURES["features"]["grip_rod"]["length"]
    tip = PLAN["parameters"]["rod_piece_mm"] - g["floor_past"]
    assert lo <= tip <= hi


def test_the_seats_drill_and_reamer_end_inside_the_bore(context) -> None:
    """Everything the seat's tools cut past the floor lies inside the bore's
    least radius, so the bore leaves no groove in its wall opposite the rod."""
    g, seat, cutters = context["geometry"], context["seat"], context["cutters"]
    bore_r = g["bore_dia"][0] / 2
    corner_past = -seat["drill_corner"] - g["hub_r"]
    assert math.hypot(cutters["drill_d"] / 2, corner_past) < bore_r
    assert -seat["drill_tip"] - g["hub_r"] < bore_r
    # The reamer's lead stops short of the drill's full diameter.
    assert seat["ream_tip"] > seat["drill_corner"]


def test_the_reamed_seat_makes_the_bond_clearance_on_the_rod_as_supplied(
    context,
) -> None:
    g, p = context["geometry"], PLAN["parameters"]
    reamer = context["cutters"]["reamer"]
    lo, hi = g["bond_clearance"]
    assert lo <= reamer - p["rod_stock_max_mm"] + 1e-9
    assert reamer - p["rod_stock_min_mm"] <= hi + 1e-9
    # The D drill's hole under the reamer is too small for the rod to pass.
    assert context["cutters"]["drill_d"] < p["rod_stock_min_mm"]


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("seat_ream_z_mm", 6.0, "seat_ream_z_mm"),
        ("seat_drill_corner_mm", 7.6, "seat_drill_corner_mm"),
        ("crown_jaw_top_mm", 15.0, "crown_jaw_top_mm"),
        ("crown_low_z_mm", 2.5, "crown_low_z_mm"),
        ("dome_step_deg", 5.0, "dome_step_deg"),
        ("seat_jaw_top_mm", 4.0, "seat_jaw_top_mm"),
        ("bore_jaw_top_mm", 2.0, "bore_jaw_top_mm"),
        ("rod_piece_mm", 87.0, "rod_piece_mm"),
        ("bond_cure_h", 12, "drawing note 1 cures"),
        ("floor_dia_mm", 6.4, "floor_dia_mm"),
        ("drill_tip_mm", 7.6, "drill_tip_mm"),
        # A drill corner that far past the reamer reaches past the bore.
        ("seat_drill_past_ream_mm", 0.6, "D drill's corner"),
        # The bore setup's parallel under the barrel's crown.
        ("bore_parallel_from_axis_mm", 5.0, "parallel reaches under"),
        # A rod that thin is loose on the reamed seat.
        ("rod_stock_min_mm", 6.1, "bond's clearance"),
        # Jaws on a 1-1/4 in parallel stand over face B.
        ("bore_parallel_mm", 31.75, "over face B"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _seed(ctx: dict, key: str, pick, change, last: bool = False) -> dict:
    """``ctx`` with the first (or last) line of operation ``key`` that
    ``pick`` accepts replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    order = range(len(lines) - 1, -1, -1) if last else range(len(lines))
    index = next(i for i in order if pick(lines[i]))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("key", "pick", "change", "last", "check"),
    [
        # A crown ring run the other way round: a climb cut.
        (
            "crown_finish",
            lambda line: line.startswith("G3"),
            lambda line: "G2" + line[2:],
            True,
            "cut",
        ),
        # The last crown ring dropped past the rim, toward the jaws.
        (
            "crown_finish",
            lambda line: line.endswith("F{plunge}"),
            lambda line: "G1 Z-19.000 F{plunge}",
            True,
            "depth",
        ),
        # The seat spotted off its station.
        (
            "seat_spot",
            lambda line: line.startswith("G0 X"),
            lambda line: "G0 X9.000 Y0.000",
            False,
            "holes",
        ),
        # The reamer pulled out of the seat at a rapid.
        (
            "seat_ream",
            lambda line: line.startswith("G1 Z") and "F{feed}" in line,
            lambda line: "G0" + line[2:].replace(" F{feed}", ""),
            True,
            "feed_out",
        ),
        # The bore drilled past its point.
        (
            "bore_drill",
            lambda line: line.startswith("G1 Z"),
            lambda line: "G1 Z-8.200 F{feed}",
            False,
            "holes",
        ),
        # The bore's floor circle run the other way round: a climb cut.
        (
            "bore_floor",
            lambda line: line.startswith("G2"),
            lambda line: "G3" + line[2:],
            False,
            "cut",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    context, tmp_path, key, pick, change, last, check
) -> None:
    seeded = _seed(context, key, pick, change, last)
    _post(seeded, tmp_path)
    assert any(check in finding.check for finding in _findings(seeded, tmp_path))

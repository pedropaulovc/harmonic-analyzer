"""The channel lever's CAM recipe agrees with its model and plan.

``cad/process/ch_channel_lever/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features the
``flat_bar`` adapter binds) with no FreeCAD and no SolidWorks, and refuses
any plan number that disagrees with the model, the shop or the holding. The
posted programs are stood in for by the recipe's own section lines under the
grbl post's tool-change block, so every check the recipe declares runs on
them, and seeded faults show each check catches what it guards.
"""

from __future__ import annotations

import copy
import dataclasses
import math
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features

STEM = "ch_channel_lever"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "lever.step")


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
            f"({ctx['comment']})",
            "(Begin preamble)",
            "G17 G90",
            "G20",
            "G54",
        ]
        keys = [group[0] if isinstance(group, tuple) else group for group in groups]
        for index, key in enumerate(keys):
            job = sections[key]
            number = ctx["numbers"][job["tool"]]
            if index or name in RECIPE.LOAD_FIRST_TOOL:
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                    f"M6 T{number}",
                ]
            text += [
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


def _lines(ctx: dict, key: str) -> list[str]:
    return next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)


def test_context_numbers_the_tools_and_places_the_cuts(ctx) -> None:
    assert ctx["numbers"] == {
        "em-half": 1,
        "em-eighth": 2,
        "spot": 3,
        "drill-47": 4,
        "drill-21": 5,
        "drill-d": 6,
        "drill-f": 7,
    }
    holes = {
        program: (kwargs["centres"], kwargs["z_bottom"])
        for program, check, kwargs in ctx["expect"]
        if check == "holes"
    }
    # The bores on the hubs' centres a blank's width apart; the pin and spring
    # holes 5.000 and 6.892 in along each lever's centre line from its bore.
    # One centre-drill section spots all twelve (#4598): the bores on the
    # hub's face, the holes on the pocket's floor, each to its own depth.
    spots = holes["ch-channel-lever-03-bore@0"][0]
    assert [c[:2] for c in spots[:4]] == [
        [11.811, -12.7],
        [11.811, -38.1],
        [11.811, -63.5],
        [11.811, -88.9],
    ]
    assert [c[0] for c in spots[4:]] == [138.811] * 4 + [186.861] * 4
    assert {c[2] for c in spots[4:]} == {spots[4][2]} and spots[0][2] > spots[4][2]
    assert [c[0] for c in holes["ch-channel-lever-04-holes@0"][0]] == [138.811] * 4
    assert [c[0] for c in holes["ch-channel-lever-04-holes@1"][0]] == [186.861] * 4
    # The D and F drills' full diameters .5 mm into the spoil plate (fit
    # audit question 1, owner ruling 2026-11-24: F drilled, no reamer).
    assert holes["ch-channel-lever-03-bore@2"][1] == -2.461
    assert holes["ch-channel-lever-03-bore@1"][1] == -2.377
    # Six bar tabs per lever, .050 thick on the plate's near face, and the
    # hub's, as thick, on the spoil plate the hub reaches.
    outline = next(
        kw for p, c, kw in ctx["expect"] if p == "ch-channel-lever-06-outline" and c == "outline"
    )
    assert len(outline["tabs"]) == 24
    assert {(t["top"], t["floor"], t["thickness"]) for t in outline["tabs"]} == {
        (3.5814, 2.3114, 1.27)
    }
    hub = next(kw for p, c, kw in ctx["expect"] if p == "ch-channel-lever-07-hub" and c == "outline")
    assert [(t["top"], t["floor"], t["thickness"]) for t in hub["tabs"]] == [(1.27, 0.0, 1.27)] * 4


def test_two_tabs_are_milled_off_and_the_beam_hangs_on_the_other_five(ctx) -> None:
    """Owner ruling 2026-12-21 (#4729): two nonadjacent tabs between the end
    ones, cut last, never deeper than the outline; the setup's bending check
    counts only the tabs that stay."""
    assert [name for name, _ops in RECIPE.PROGRAMS][-1] == "ch-channel-lever-08-tabs"
    of = {
        p: kw for p, c, kw in ctx["expect"] if c == "outline"
    }
    outline, off = of["ch-channel-lever-06-outline"], of["ch-channel-lever-08-tabs"]
    p = PLAN["parameters"]
    milled = {p["tab_milled_1"], p["tab_milled_2"]}
    cut = [
        tab["name"]
        for tab in outline["tabs"]
        for e in off["elements"]
        if min(e["start"][0], e["end"][0]) < tab["x"][0]
        and tab["x"][1] < max(e["start"][0], e["end"][0])
        and tab["y"][0] < e["start"][1] < tab["y"][1]
    ]
    assert cut == [f"lever {k} {tab}" for k in (1, 2, 3, 4) for tab in ("top x20", "bottom x110")]
    levels = off["passes"][0]["levels"]
    assert levels[-1] == outline["passes"][0]["levels"][-1] > 0
    assert max(a - b for a, b in zip([p["tab_top_mm"], *levels], levels)) <= p["outline_level_max_mm"]
    (setup,) = [s for s in PLAN["setups"] if s["id"] == "side-a-tabs-off"]
    kept = [f"{{{{process.tab_station_{k}_mm}}}}" for k in range(1, 8) if k not in milled]
    assert setup["beam"]["clamps_mm"] == setup["beam"]["tabs"]["stations_mm"] == kept


@pytest.mark.parametrize("pair", [(1, 5), (2, 3), (2, 7), (5, 2)])
def test_a_tab_pair_that_leaves_an_end_or_a_double_gap_is_refused(pair) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"].update(tab_milled_1=pair[0], tab_milled_2=pair[1])
    with pytest.raises(ValueError, match="nonadjacent"):
        _context(plan)


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


def _stock_met(ctx: dict, out: Path) -> dict[str, tuple[float, float]]:
    """The deepest stock (mm) and the widest that each of side A's declared
    1/8 in cuts meets, by its plan name: 05 to 08 replayed in their order on
    one load, the blanks at the hubs' height less the slot exactly as 05's
    1/2 in end mill leaves it. In 06 to 08 a program's first level is what
    meets anything left standing; each later one follows its own lap one step
    down (the outline check proves the laps cover the path, tabs hopped), and
    a grid would only add the posted thousandths' slivers between two laps."""
    _post(ctx, out)
    p = PLAN["parameters"]
    r, r8 = p["face_cutter_dia_mm"] / 2, p["eighth_cutter_dia_mm"] / 2
    slot, clearing = _gcode.read_program(out / "ch-channel-lever-05-pocket-a.nc").tool_sections()
    floor = min(m.end[2] for m in slot.moves)
    path = [
        q for m in slot.cutting if m.start[2] == m.end[2] == floor
        for q in (m.start[:2], *(q[:2] for q in _gcode._xy_points(m, 0.25)))
    ]
    length, width, step = p["blank_length_max_mm"], p["blank_width_in"] * 25.4, 0.25
    tops = []
    for hub_y in (-width * (k + 0.5) for k in range(4)):
        near = [q for q in path if abs(q[1] - hub_y) < width / 2]
        for x0 in (k * step for k in range(int(length / step))):
            reach = [(max(abs(x - x0), abs(x - x0 - step)), abs(y - hub_y)) for x, y in near]
            half = max((dy + math.sqrt(r * r - dx * dx) for dx, dy in reach if dx < r), default=0.0)
            if half:
                tops.append({"x": [x0, x0 + step], "y": [hub_y - half, hub_y + half], "z_top": floor})
    programs = [clearing] + [
        _gcode.read_program(out / f"ch-channel-lever-{name}.nc") for name in ("06-outline", "07-hub", "08-tabs")
    ]
    moves = tuple(m for program in programs for m in program.moves)
    # A grid off the paths' own thousandths: no cell centre on a cut's edge.
    stock = [[0.013, length], [-4 * width - 0.017, 0.0], [-p["outline_through_mm"], p["hub_thickness_mm"]]]
    found = _gcode.engagements(dataclasses.replace(clearing, moves=moves), stock, r8, 0.1, tops)
    ends = [sum(len(q.moves) for q in programs[: k + 1]) for k in range(len(programs))]
    names = ("outline", "outline hub", "tabs off")
    levels = [
        next(kw for q, c, kw in ctx["expect"] if q == program.path.stem and c == "outline")["passes"][0]["levels"]
        for program in programs[1:]
    ]
    met: dict[str, tuple[float, float]] = {}
    ring_top = None
    clearing_from = math.inf
    for e in found:
        z = e.move.end[2]
        if abs(e.move.start[2] - z) > 1e-6:
            continue
        k = next(k for k, end in enumerate(ends) if e.index < end)
        if k == 0:
            ring_top = z if ring_top is None else ring_top
            if z > ring_top + 1e-3:
                # The hubs' own laps start over the rings' first level.
                clearing_from = min(clearing_from, e.index)
            round_hub = e.move.centre is not None and any(
                math.hypot(e.move.centre[0] - p["hub_from_end_mm"], e.move.centre[1] + width * (h + 0.5)) < 0.05
                for h in range(4)
            )
            name = "rings a" if e.index < clearing_from else "hub above web" if round_hub else "waste beside bar"
        elif abs(z - levels[k - 1][0]) < 5e-3:
            name = names[k - 1]
        else:
            continue
        deep, wide = met.get(name, (0.0, 0.0))
        # The bar's .02 mm corner arcs are too short for a width on this grid.
        met[name] = (max(deep, e.axial), max(wide, e.radial) if e.move.length > 1.0 else wide)
    for name, zs in zip(names, levels):
        deep, wide = met[name]
        met[name] = (max(deep, *(a - b for a, b in zip(zs, zs[1:]))), wide)
    return met


def test_each_1_8_pass_meets_no_more_than_its_declared_cut(ctx, tmp_path) -> None:
    def mm(value: float | str) -> float:
        return PLAN["parameters"][value.strip("{}").removeprefix("process.")] if isinstance(value, str) else value

    met = _stock_met(ctx, tmp_path)
    assert set(met) == {"rings a", "hub above web", "waste beside bar", "outline", "outline hub", "tabs off"}
    for setup in PLAN["setups"]:
        for op in setup.get("operations", []):
            for cut in op.get("milling_cuts", []):
                if cut["name"] in met:
                    deep, wide = met[cut["name"]]
                    # The posted four decimals of an inch, two at a time.
                    assert 0 < deep <= mm(cut["axial_doc_mm"]) + 0.004, cut["name"]
                    # A width is measured to within one 0.1 mm cell.
                    assert wide <= mm(cut["radial_woc_mm"]) + 0.1, cut["name"]


def test_waste_left_beside_the_bar_is_met_by_the_outline_and_caught(ctx, tmp_path) -> None:
    """#4750: with 05 stopping at the rings, as it did, 06's first level met
    the waste at the blanks' full height, .135 deep at a .043 declared cut."""
    seeded = copy.deepcopy(ctx)
    lines = _lines(seeded, "rings_a")
    plunges = [(i, float(line.split()[1][1:])) for i, line in enumerate(lines) if line.startswith("G1 Z")]
    # The clearing starts over the rings' first level, after their last.
    first = next(i for i, z in plunges if z > plunges[0][1])
    del lines[first - 3 :]
    assert _stock_met(seeded, tmp_path)["outline"][0] > 3.3
    assert "cleared" in {f.check for f in _findings(seeded, tmp_path)}


def test_a_hub_lap_through_the_hubs_tab_is_caught(ctx, tmp_path) -> None:
    """07 once ran every lap full circle: the hub's tab was cut away and the
    lever's end hung free."""
    seeded = copy.deepcopy(ctx)
    lines = _lines(seeded, "outline_hub")
    top = f"G1 Z{PLAN['parameters']['tab_thickness_mm']:.3f} F{{feed}}"
    for i, line in enumerate(lines):
        if line == top:
            lines[i] = next(q for q in reversed(lines[:i]) if q.startswith("G1 Z"))
    _post(seeded, tmp_path)
    assert "outline" in {f.check for f in _findings(seeded, tmp_path)}


def test_rule_t_grip_report_keeps_only_side_bs_thin_flat_exception(ctx, tmp_path) -> None:
    # Rule T-grip (owner 2026-12-12, cnc.toml [cnc.vise-grip]), read by
    # cam_nc's own report: Setup 2's facing of B passes .040 over the jaw
    # tops, and the 5/16 in flat cannot stand .125 over them with the vise's
    # 6 mm grip on any support (the plan's Holding note); nothing else mills
    # at the jaws, and its waiver (GRIP_WAIVERS) covers that one setup.
    _post(ctx, tmp_path)
    names = [name for name, _ops in RECIPE.PROGRAMS]
    report = cam_nc.grip_report(RECIPE.expectations(ctx), tmp_path, PLAN, SHOP, names)
    rows = {row["setup"]: row for row in report["setups"]}
    assert {index: row["status"] for index, row in rows.items()} == {
        2: "no owned parallel",
        3: cam_nc.GRIP_NO_CUT,
        4: cam_nc.GRIP_NO_CUT,
        5: cam_nc.GRIP_NO_CUT,
    }
    assert "grip the part" in rows[2]["reason"]
    # The recipe enforces the rule and waives exactly the argued setups.
    assert RECIPE.ENFORCE_GRIP and cam_nc.grip_findings(report, RECIPE.GRIP_WAIVERS) == []


def test_the_1_8_end_mill_leaves_the_roots_and_rounds_the_hubs_unchanged(ctx) -> None:
    """Owner ruling 2026-11-23, tool audit Q9: no 5/64 in cutter; the 1/8 in
    outline leaves the roots at its own R.0625 inside the printed .060-.070.
    The hub rounding is its own program on the same tool, with no tool
    change: each load runs two M6 fewer (T8 in, T2 back). One T3 load spots
    the bores and the holes (#4598): 11 in all."""
    names = [name for name, _ops in RECIPE.PROGRAMS]
    assert names[-3:] == ["ch-channel-lever-06-outline", "ch-channel-lever-07-hub", "ch-channel-lever-08-tabs"]
    assert RECIPE.LOAD_FIRST_TOOL == tuple(names[:-2])
    changes = {
        program: kwargs
        for program, check, kwargs in ctx["expect"]
        if check == "tool_changes"
    }
    assert changes["ch-channel-lever-06-outline"]["tools"] == [2]
    assert changes["ch-channel-lever-06-outline"]["loads_first"] is True
    for name in names[-2:]:
        assert changes[name]["tools"] == []
        assert changes[name]["loads_first"] is False
    assert sum(len(kwargs["tools"]) for kwargs in changes.values()) == 11
    band = FEATURES["features"]["outline"]["root_corner_r"]
    assert band == pytest.approx([0.060 * 25.4, 0.070 * 25.4])
    eighth = SHOP["tools"]["endmill-carbide-3fl-1-8"]["diameter_mm"] / 2
    assert band[0] < eighth < band[1]
    assert "em-5-64" not in {tool["id"] for tool in PLAN["tools"]}


def test_a_root_band_the_1_8_end_mill_cannot_leave_is_refused() -> None:
    features = copy.deepcopy(FEATURES)
    features["features"]["outline"]["root_corner_r"] = [0.9, 1.016]
    with pytest.raises(ValueError, match="outside the root corners' band"):
        RECIPE.context(features, PLAN, SHOP, "lever.step")


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"hub_thickness_mm": 7.62}, "hub_thickness_mm"),
        ({"pocket_b_floor_mm": 5.4}, "pocket_b_floor_mm"),
        ({"pocket_arc_deg": 30.0}, "pocket_arc_deg"),
        ({"tab_top_mm": 3.0734}, "tab_top_mm"),
        ({"tab_station_7_mm": 178.811}, "tab_station_7_mm"),
        ({"jaw_start_mm": 20.0}, "jaw_start_mm"),
        # The jaw-top band's ends: the grip floor, the faced hub's clearance
        # (the old 7.112 band end left 0.521 mm over the moving jaw, #3607),
        # and a faced plate's band reaching past them (.504 lifts the jaws to
        # .266).
        ({"jaw_top_min_mm": 5.9}, "shop's minimum"),
        ({"jaw_top_max_mm": 7.112}, "clear of the jaws' top"),
        (
            {
                "spoil_plate_thickness_min_mm": 12.8,
                "spoil_plate_thickness_max_mm": 13.616,
            },
            "outside the traveler's band",
        ),
        # The shop owns only the 6 in parallels (LMS 1232, owner ruling
        # 2026-12-10): a 15/16 in pair or a 1-9/16 in stack is refused.
        ({"parallel_height_mm": 23.8125}, "no pair of the 6 in parallels"),
        # An owned 7/8 in pair under the faced plate misses the support's height.
        ({"parallel_height_mm": 22.225}, "support_height_mm"),
        ({"facing_riser_height_mm": 39.6875}, "no pair of the 6 in parallels"),
        ({"edge_parallel_mm": 14.2875}, "no pair of the 6 in parallels"),
        # Facing on the 1-1/2 in pair: on the 1-5/8 the jaws grip under the
        # shop's minimum; on the 1-1/4 the faced top stands under the jaws;
        # and stock to face.
        (
            {"facing_riser_height_mm": 41.275},
            "on its parallels less than the shop's minimum",
        ),
        ({"facing_riser_height_mm": 31.75}, "stand clear over the jaws"),
        ({"spoil_plate_bought_mm": 13.3}, "nothing to face"),
        # The width op (rigidity, owner ruling 2026-11-29): the plate on edge
        # between 1-2-3 blocks on end on 1/2 in pairs. Blocks 3 in across
        # overfill the vise's opening; on the 7/8 pairs the jaws grip under a
        # third of a block; 3.5 in blocks reach the end mill's tip; 1.2 in
        # blocks clamp under a third of the plate; blocks on their 2 in side
        # leave the edge 1.5 in over them; 1.5 in blocks along X leave the
        # plate's ends 1.5 in past them.
        ({"edge_block_across_mm": 76.2}, "fit the vise's opening"),
        ({"edge_parallel_mm": 22.225}, "grip the edge blocks less"),
        ({"edge_block_height_mm": 88.9}, "pass clear over the edge blocks"),
        ({"edge_block_height_mm": 30.0}, "clamp less than the shop's fraction"),
        ({"edge_block_height_mm": 50.8}, "more than 1 in over the edge blocks"),
        ({"edge_block_along_mm": 38.1}, "more than 1 in past the edge blocks"),
        # The milled width: under the narrowest load, onto the moving parallel
        # on the widest.
        (
            {"spoil_plate_width_min_mm": 99.4, "spoil_plate_width_max_mm": 101.26},
            "grip the spoil plate",
        ),
        (
            {
                "spoil_plate_width_mm": 98.0,
                "spoil_plate_width_min_mm": 97.8,
                "spoil_plate_width_max_mm": 98.2,
            },
            "misses the moving parallel",
        ),
        ({"hub_from_end_mm": 8.0}, "end margins"),
        ({"spot_dia_mm": 2.0}, "under the #47"),
        ({"ring_half_angle_deg": 50}, "short of the bar-to-hub roots"),
        ({"ring_outer_radius_mm": 8.5}, "reach the slot arc"),
        ({"tab_bottom_2_x_mm": 140}, "taper's corner"),
        # The work stop's rod: wholly on the plate's end, under its top.
        ({"stop_rod_drop_min_mm": -1.0}, "stop rod"),
        ({"stop_rod_drop_max_mm": 4.0}, "stop rod"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(changes, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"].update(changes)
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _inches(mm: float) -> str:
    """``mm`` as the sheet prints inches to .01: .39, not 0.39."""
    return f"{round(mm / 25.4 + 1e-9, 2):.2f}".removeprefix("0")


def test_the_spoil_plate_edge_is_milled_between_blocks_on_parallels() -> None:
    """Rigidity (owner ruling 2026-11-29, rule T9): the width op stands the
    plate on edge on the vise bed between two 1-2-3 blocks a side, on end,
    each side's on a 1/2 in pair of the 6 in parallels (owner ruling
    2026-12-10: the two LMS 1232 sets, four of each height), so its milled
    edge stands .45 over their tops (on the shim pair it was milled 2.39 in
    over the jaws' grip). The hold's op prints the hold and those heights
    (owner 2026-11-29: the width op, a wall of text, is split into width,
    hold, touch and cut); the cut's picture draws every block and parallel
    in the supports' fill."""
    p = PLAN["parameters"]
    ops = PLAN["setups"][1]["operations"]
    (hold,) = [op for op in ops if "Set up to mill one long edge" in op["instruction"]]
    (op,) = [op for op in ops if op["instruction"].startswith("Mill one long edge")]
    text = hold["instruction"]
    assert "shim" not in text + op["instruction"]
    assert ops.index(op) == ops.index(hold) + 2
    assert p["edge_parallel_mm"] == pytest.approx(0.5 * 25.4)
    assert p["edge_block_height_mm"] == pytest.approx(3 * 25.4)
    assert (
        "a 1/2 in pair of the 6 in parallels at each jaw; on each pair two 1-2-3"
        " blocks on end (3 in up, 1 in across the jaws, 2 in along X)"
    ) in text
    assert "on the vise bed between the blocks" in text
    assert "its ends 1 in past the blocks" in text
    over = _inches(
        p["spoil_plate_width_mm"] - p["edge_parallel_mm"] - p["edge_block_height_mm"]
    )
    bought = _inches(
        p["spoil_plate_bought_width_mm"]
        - p["edge_parallel_mm"]
        - p["edge_block_height_mm"]
    )
    assert f"its top about {bought} over the blocks' tops ({over} once milled)" in text
    svg = (_process_plans.plan_path(STEM).parent / op["diagram"]["file"]).read_text(
        encoding="utf-8"
    )
    # The section: a block on two parallels at each jaw; the front view: the
    # two front blocks on their parallel.
    assert svg.count('class="fixture-support"') == 9


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the first line of operation ``key`` that ``pick`` accepts
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = _lines(seeded, key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        # A tab cut through: the hop's lift left at the level below it.
        (
            "outline",
            lambda line: line == "G1 Z3.581 F{feed}",
            lambda line: "G1 Z3.358 F{feed}",
            "outline",
        ),
        # A tab cut thin: the hop too low.
        (
            "outline",
            lambda line: line == "G1 Z3.581 F{feed}",
            lambda line: "G1 Z3.400 F{feed}",
            "outline",
        ),
        # The first blank's pocket floor left .012 high: the plate thick.
        (
            "pocket_b",
            lambda line: line == "G1 Z5.321 F{feed}",
            lambda line: "G1 Z5.621 F{feed}",
            "cleared",
        ),
        # A face row skipped: a strip of B left standing.
        (
            "face_b",
            lambda line: line.startswith("G1 Y-88.900"),
            lambda line: "G1 Y-82.550 F{feed}",
            "face",
        ),
        # The pin and spring holes spotted at the bores' depth: in the air
        # over the pocket's floor, one depth for the whole section (#4598).
        (
            "spots",
            lambda line: line == "G1 Z3.732 F{feed}",
            lambda line: "G1 Z6.043 F{feed}",
            "holes",
        ),
        # A bore's spot rapided to the pocket's R plane: into the hub's face.
        (
            "spots",
            lambda line: line == "G0 Z8.633",
            lambda line: "G0 Z6.321",
            "rapid",
        ),
        # The D drill stopped short of the plate.
        (
            "bore_drill",
            lambda line: line == "G1 Z-2.377 F{feed}",
            lambda line: "G1 Z0.500 F{feed}",
            "holes",
        ),
        # The F drill stopped short of the plate.
        (
            "bore_open",
            lambda line: line == "G1 Z-2.461 F{feed}",
            lambda line: "G1 Z0.500 F{feed}",
            "holes",
        ),
        # The first hub level cut at 5.000: a full-depth bite round the hub.
        (
            "outline_hub",
            lambda line: line.startswith("G1 Z"),
            lambda line: "G1 Z5.000 F{feed}",
            "outline",
        ),
        # A tab cut run on into the web's edge.
        (
            "tabs_off",
            lambda line: line.startswith("G1 X"),
            lambda line: "G1 X28.000 Y-9.000 F{feed}",
            "outline",
        ),
        # A tab cut run on along the bar, toward a tab that stays.
        (
            "tabs_off",
            lambda line: line.startswith("G1 X"),
            lambda line: line.replace("X28.", "X20."),
            "outline",
        ),
        # The last level deeper than the outline's floor.
        (
            "tabs_off",
            lambda line: line == "G1 Z2.057 F{feed}",
            lambda line: "G1 Z-0.500 F{feed}",
            "depth",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(ctx, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


def test_x0_is_touched_once_and_the_work_stop_holds_the_plate(tmp_path) -> None:
    # Owner 2026-12-12: a zero is taken again only where its face moved;
    # 2026-11-24: the work stop holds X0; 2026-12-19: fixed-jaw Y is
    # arithmetic. The unclamped plate is set on the rod before any blank,
    # every load pushes it back and is flushed to it, X0 is touched on the
    # first load only and side A takes no touch at all.
    side_b, side_a = PLAN["setups"][1:3]
    ids = [op["id"] for op in side_b["operations"]]
    (stop,) = [op for op in side_b["operations"] if op.get("tool") == "work-stop"]
    assert ids.index(stop["id"]) < ids.index("load-blanks-b-up") < ids.index("probe-x-side-b")
    x0 = side_b["operations"][ids.index("probe-x-side-b")]
    assert x0["instruction"].startswith("First load only")
    for setup, flush in ((side_b, "load-blanks-b-up"), (side_a, "flip-blanks-a-up")):
        (op,) = [op for op in setup["operations"] if op["id"] == flush]
        assert "onto the work stop's rod" in op["instruction"]
        assert op["gauge_checks"] == [{"gauge": "feeler-gauges", "nogo_mm": 0.0508}]
    for op in side_a["operations"]:
        text = op["instruction"] + op.get("instruction_detailed", "")
        assert "Zero tab" not in text and "Z zero" not in text, op["id"]

    # Every program keeps out of the rod; the faced B, the only cut over it,
    # meets a rod whose promised clearance is more than the cut leaves.
    ctx = _context()
    rods = {
        program.partition("@")[0]
        for program, check, kwargs in ctx["expect"]
        if check == "keep_out"
        for box in kwargs["boxes"]
        if box["name"] == "work stop rod"
    }
    assert rods == {name for name, _ops in RECIPE.PROGRAMS}
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["stop_clear_min_mm"] = 9.0
    high = _context(plan)
    _post(high, tmp_path)
    hits = [f for f in _findings(high, tmp_path) if f.check == "keep_out"]
    assert hits and all("work stop rod" in str(f) for f in hits)
    assert {f.program for f in hits} == {"ch-channel-lever-01-face-b.nc"}

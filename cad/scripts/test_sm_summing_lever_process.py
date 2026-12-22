"""The summing lever's plan and CAM recipe agree with its drawing.

``cad/process/sm_summing_lever/cam.py`` writes every program itself; its
``context`` runs here on the drawing's requirement manifest with no
FreeCAD and no SolidWorks (several minutes: the body's surfacing is read
from a height map, so the surfacing paths are built once per plan cut
setting and reused by every context built on them), and refuses any plan
number that disagrees with the
drawing. The posted programs are stood in for by the recipe's own lines under
the grbl post's tool-change blocks, so every check the recipe declares runs
on them, and seeded faults show the checks catch what they guard. The
surfacing paths, too many short moves for the as-machined report, are held
here against the height map they were cut from: no cutter below the body
anywhere it stands, the roughing allowance kept. The inserts' programs are
read back against the stub's drawing sizes.
"""

from __future__ import annotations

import copy
import dataclasses
import math
import re
import tomllib
from pathlib import Path

import numpy as np
import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features

STEM = "sm_summing_lever"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
F = FEATURES["features"]
IN = 25.4
# A posted coordinate is three places of a millimetre; the map is read on
# its own disc of samples.
GOUGE_TOL_MM = 0.01


def _context(plan: dict = PLAN) -> dict:
    return RECIPE.context(FEATURES, plan, SHOP, "cam.step")


@pytest.fixture(scope="module", autouse=True)
def _surfacing_built_once():
    """The roughing, finishing and rounding paths depend only on the body's
    geometry and the plan's cut settings, never on the numbers the refusal
    cases change, which ``context`` checks after building them (#4595: each
    such case cost a whole build). Each is built once per input and handed
    out as a copy, so a context that edits its paths edits only its own."""
    built: dict[tuple[str, str, str], object] = {}

    def once(name: str, build):
        def path(surface, s):
            key = (name, repr(surface.g), repr(sorted(s.items())))
            if key not in built:
                built[key] = build(surface, s)
            return copy.deepcopy(built[key])

        return path

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(RECIPE, "_surfacing", once("_surfacing", RECIPE._surfacing))
        yield


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path, override: dict[str, list[str]] | None = None) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min; a tap stop's block and lines as they stand."""
    sections = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    lines_of = {op[0]: op[2] for job in ctx["jobs"] for op in job["ops"]} | (
        override or {}
    )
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
        (out / f"{name}.nc").write_text(
            "\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8"
        )


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def _lines(ctx: dict, key: str) -> list[str]:
    return next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)


def _feed_points(lines: list[str]) -> np.ndarray:
    """(X, Y, Z) at the end of every feed move, the modal axes carried."""
    at = {"X": math.nan, "Y": math.nan, "Z": math.nan}
    points = []
    for line in lines:
        for axis, value in re.findall(r"([XYZ])(-?\d+\.\d+)", line):
            at[axis] = float(value)
        if line.startswith("G1"):
            points.append((at["X"], at["Y"], at["Z"]))
    return np.array(points)


def test_the_plan_is_an_enrolled_flat_bar_traveler_and_cam_stem() -> None:
    assert PLAN["revision"] != "placeholder"
    assert STEM in _process_plans.enrolled_stems()
    assert STEM in _cam_programs.CAM_STEMS
    assert PLAN["cad"]["adapter"] == "flat_bar"


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


def test_the_tools_are_numbered_as_the_plan_prints_them(ctx) -> None:
    assert ctx["numbers"] == {
        "em-half": 1,
        "em-quarter": 2,
        "ball-quarter": 3,
        "spot": 4,
        "drill-35": 5,
        "drill-24": 6,
        "em-3-8": 7,
        "tap-guide": 8,
    }
    texts = " ".join(
        op.get("instruction", "")
        for setup in PLAN["setups"]
        for op in setup.get("operations", ())
    )
    for tool, number in ctx["numbers"].items():
        if tool != "tap-guide":
            assert f"`M6 T{number}`" in texts or f"(T{number}," in texts, tool


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("faced_thickness_mm", 30.0),
        # The crests' R.60 ±.01 alone: a blank faced to it leaves the plate under .270.
        ("faced_thickness_min_mm", 30.226),
        ("faced_thickness_max_mm", 30.861),
        # VIEW G's .450 alone: the slot floor -07 cuts then sits too low for a nominal insert.
        ("c_min_mm", 11.43),
        # The drawing's .290 alone: the boss, .4744 over the plate, then runs past .76.
        ("plate_max_mm", 7.366),
        ("axis_below_top_mm", 15.0),
        ("slot_floor_below_top_mm", 20.0),
        ("slot_rough_floor_below_top_mm", 20.79625),
        ("floor_set_mm", 22.0),
        ("h_max_mm", 11.2),
        ("slot_e_middle_x_mm", 61.1),
        ("slot_f_middle_x_mm", -67.4),
        ("insert_length_mm", 47.5),
        # Setups 2-3's Z0 adds the jaw's top over their own parallels (rule T-grip).
        ("face_a_jaw_top_mm", 19.5453),
        ("face_b_jaw_top_mm", 29.0703),
    ],
)
def test_a_plan_number_off_the_drawing_is_refused(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=key):
        _context(plan)


@pytest.mark.parametrize(
    ("key", "sign"),
    [("a_rough", 1.0), ("a_finish", 1.0), ("b_rough", -1.0), ("b_finish", -1.0)],
)
def test_no_end_mill_path_stands_below_the_body(ctx, key, sign) -> None:
    """Every feed point of the surfacing end mills stands on or over the
    highest surface under the cutter (the rough's allowance kept over it)."""
    g, s = ctx["geometry"], ctx["s"]
    surface = RECIPE._Surface(g)
    # Read a hair inside the cutter: a wall it finishes stands at its radius.
    radius = (s["rough_dia"] if "rough" in key else s["finish_dia"]) / 2 - GOUGE_TOL_MM
    keep = s["allowance"] if "rough" in key else 0.0
    points = _feed_points(_lines(ctx, key))
    z_along, x_across, h = points[:, 0], sign * points[:, 1], points[:, 2] + g["top"]
    rest = RECIPE._flat_height(surface, x_across, z_along, radius)
    worst = float(np.min(h - (rest + keep)))
    assert worst > -GOUGE_TOL_MM, f"{key}: a feed point {-worst:.3f} mm into the body"


@pytest.mark.parametrize(("key", "sign"), [("a_round", 1.0), ("b_round", -1.0)])
def test_no_ball_tip_stands_below_the_body(ctx, key, sign) -> None:
    g = ctx["geometry"]
    surface = RECIPE._Surface(g)
    points = _feed_points(_lines(ctx, key))
    under = surface(sign * points[:, 1], points[:, 0])
    tip = points[:, 2] + g["top"]
    worst = float(np.min(np.where(np.isinf(under), np.inf, tip - under)))
    assert worst > -GOUGE_TOL_MM, f"{key}: the ball's tip {-worst:.3f} mm into the body"


def test_the_knife_slots_are_the_drawings(ctx) -> None:
    slots = F["knife_slots"]
    points = _feed_points(_lines(ctx, "a_slots"))
    top = ctx["geometry"]["top"]
    # Each slot's two walls: the 3/8 in end mill's two passes either side of
    # the pivot axis, its inner end, its floor.
    r = 3 / 8 * IN / 2
    ys = sorted({round(y, 3) for _x, y, z in points if abs(y) < 2.0})
    assert ys[-1] - ys[0] + 2 * r == pytest.approx(slots["width_nominal"], abs=0.002)
    assert sum(ys) == pytest.approx(0.0, abs=0.002)
    # -07 leaves the floor high; -39 and -40 cut it at the drawing's depth
    # (each Z0 then set to its insert, Setup 10).
    assert min(z for _x, y, z in points if abs(y) < 2.0) == pytest.approx(
        slots["floor_y"] - top + RECIPE.FLOOR_LEFT_MM, abs=0.001
    )
    for key, sign in (("floor_e", 1.0), ("floor_f", -1.0)):
        floor = _feed_points(_lines(ctx, key))
        assert min(floor[:, 2]) == pytest.approx(slots["floor_y"] - top, abs=0.001)
        assert all(sign * x > 0 for x in floor[:, 0])
    inner = [x for x, y, _z in points if abs(y) < 2.0]
    assert max(x for x in inner if x < 0) == pytest.approx(
        slots["minus_inner_z"] - r, abs=0.001
    ) or min(x for x in inner if x < 0) == pytest.approx(
        slots["minus_inner_z"] - r, abs=0.001
    )
    assert min(x for x in inner if x > 0) == pytest.approx(
        slots["plus_inner_z"] + r, abs=0.001
    )


def test_each_end_keeps_its_skin_until_the_bench(ctx) -> None:
    """Side B's slits stop the skin short of side A's: the body stays on its
    end blocks until the saw."""
    g = ctx["geometry"]
    slit_x = g["z_plus"] + 3 / 8 * IN / 2
    a = min(
        z for x, _y, z in _feed_points(_lines(ctx, "a_slots")) if abs(x - slit_x) < 0.01
    )
    b = min(
        z for x, _y, z in _feed_points(_lines(ctx, "b_ends")) if abs(x - slit_x) < 0.01
    )
    # Side A's slit bottom over the axis (model Y) less side B's.
    assert (g["top"] + a) + (g["top"] + b) == pytest.approx(
        RECIPE.END_SKIN_MM, abs=0.002
    )
    assert g["top"] + a < g["slot_floor"]


def test_the_stub_programs_cut_the_drawings_stub(ctx) -> None:
    slots, stubs = F["knife_slots"], F["knife_stubs"]
    r = 1 / 4 * IN / 2
    sides = sorted(
        {round(y, 3) for _x, y, _z in _feed_points(_lines(ctx, "stub_sides"))}
    )
    # The sides' two passes stand the stub's half-width plus the cutter's
    # radius either side of the ridge; the ridge the drawing's distance from W.
    assert (sides[-1] - sides[0]) / 2 - r == pytest.approx(
        stubs["ridge_from_side_nominal"], abs=0.001
    )
    assert (sides[-1] + sides[0]) / 2 == pytest.approx(
        -slots["ridge_from_wall_nominal"], abs=0.001
    )
    flank = _feed_points(_lines(ctx, "stub_top"))
    tips = flank[np.isclose(flank[:, 0], flank[:, 0].max())]
    # The ball's centre, a radius over each programmed tip, stands a radius
    # off the flank plane through the ridge.
    theta = math.radians(stubs["flank_to_side_deg"] - 90.0)
    ridge_y = -slots["ridge_from_wall_nominal"]
    ridge_z = max(tips[:, 2]) + r - r * math.cos(theta)
    for _x, y, z in tips:
        sign = 1.0 if y > ridge_y else -1.0
        distance = (sign * (y - ridge_y)) * math.sin(theta) + (
            z + r - ridge_z
        ) * math.cos(theta)
        assert distance == pytest.approx(r, abs=0.002)
    # -37's Z0 stands the nominal shank over S (Op 200), and the floor
    # programs cut the drawing's floor for the nominal h: the ridge, seated
    # on it, stands the drawing's height above datum C (the plate's top).
    top = ctx["geometry"]["top"]
    floor = min(z for _x, _y, z in _feed_points(_lines(ctx, "floor_e")))
    c = F["plate_top"]["above_axis_nominal"] - top
    seated_ridge = floor + ctx["geometry"]["shank"] + ridge_z
    assert seated_ridge - c == pytest.approx(stubs["ridge_above_c_nominal"], abs=0.0254)
    # -38 runs with S up and Z0 on S (Op 200): its ridge, read the same way,
    # leaves the drawing's height between the two ridges.
    under = _feed_points(_lines(ctx, "stub_bottom"))
    tips_b = under[np.isclose(under[:, 0], under[:, 0].min())]
    ridge_b = max(tips_b[:, 2]) + r - r * math.cos(theta)
    assert ctx["geometry"]["shank"] + ridge_z + ridge_b == pytest.approx(
        stubs["height_nominal"], abs=0.002
    )


def test_a_clamp_moved_into_the_rough_is_caught(ctx, tmp_path) -> None:
    moved = copy.deepcopy(ctx)
    for program, check, kwargs in moved["expect"]:
        if program.startswith("sm-summing-lever-03-") and check == "keep_out":
            box = next(b for b in kwargs["boxes"] if b["name"] == "E step clamp")
            box["x"][0] = 60.0
            box["y"] = [-30.0, 30.0]
    _post(moved, tmp_path)
    assert any(f.check == "keep_out" for f in _findings(moved, tmp_path))


def test_a_rapid_into_the_stock_is_caught(ctx, tmp_path) -> None:
    lines = list(_lines(ctx, "a_finish"))
    # A rapid across the bar from a feed point under the top.
    at = [k for k, line in enumerate(lines) if line.startswith("G1") and "Z-" in line][
        50
    ]
    lines.insert(at + 1, "G0 Y0.000")
    _post(ctx, tmp_path, {"a_finish": lines})
    assert any(f.check == "rapid" for f in _findings(ctx, tmp_path))


def test_insert_vise_setups_declare_balanced_holds_clear_of_cutters(ctx) -> None:
    """Setups 7 and 8 declare PM 6 in vise_hold tables; S7's centred single-blank
    holds stay inside -34..-36's existing sweep, and S8's twin balance stays clear
    of -37/-38's stub sweeps."""
    p = PLAN["parameters"]
    jaw_width = SHOP["workholding"]["vise-pm-6"]["jaw_width_mm"]
    cutter_r = 1 / 4 * IN / 2

    # Every PM-30MV mill-vise setup in this plan declares a vise_hold table/list.
    vise_setups = [
        setup
        for setup in PLAN["setups"]
        if setup.get("machine_ref") == "pm-30mv" and "/ vise" in setup.get("machine", "")
    ]
    assert len(vise_setups) == 4
    for setup in vise_setups:
        assert setup["vise_hold"] != "other"

    s7 = next(s for s in PLAN["setups"] if s["title"] == "Insert shanks square")
    s8 = next(s for s in PLAN["setups"] if s["title"] == "Knife stubs")
    assert isinstance(s7["vise_hold"], list) and len(s7["vise_hold"]) == 3
    assert isinstance(s8["vise_hold"], list) and len(s8["vise_hold"]) == 2

    # Setup 7: centred single blank (Holds 2-3) lies strictly within -34..-36's
    # full-width sweep even at max blank length, and is dead-centred on the jaws.
    inset = -p["insert_centred_inset_mm"]
    left_end = inset
    right_end_max = inset + p["insert_length_max_mm"]
    assert inset + p["insert_length_mm"] / 2 == pytest.approx(jaw_width / 2, abs=0.01)
    for key in ("flat_2", "flat_3", "flat_4"):
        xs = _feed_points(_lines(ctx, key))[:, 0]
        assert xs.min() + cutter_r < left_end
        assert right_end_max < xs.max() - cutter_r

    # Setup 8: overhang matches stub + 1/16 in gap, both holds declare twin_part,
    # and the mirrored balance insert at the opposite jaw end is far from the cutter.
    g = ctx["geometry"]
    expected_overhang = g["stub_length"] + RECIPE.STUB_JAW_GAP_MM
    assert p["stub_overhang_mm"] == pytest.approx(expected_overhang, abs=0.01)
    for hold in s8["vise_hold"]:
        assert hold["jaw_offset"] == "balanced"
        assert hold["balance"] == "twin_part"
    top_xs = _feed_points(_lines(ctx, "stub_sides"))[:, 0]
    twin_left_x = expected_overhang + jaw_width - (p["insert_length_max_mm"] - expected_overhang)
    assert top_xs.max() + cutter_r < twin_left_x - 100.0
    bot_xs = _feed_points(_lines(ctx, "stub_bottom"))[:, 0]
    assert bot_xs.min() - cutter_r > -twin_left_x + 100.0

    # Owned feeler gauge set (Pittsburgh 63665: .0015, .002, .0025, .003..026 by .001):
    # from the .0015 trigger up to the widest slot-band difference, some leaf is
    # within .0005 of the shanks' difference.
    owned_leaves_tenths = {15, 20, 25, *(k * 10 for k in range(3, 27))}
    max_diff_tenths = round((F["knife_slots"]["width"][1] - F["knife_slots"]["width"][0]) / IN * 10000) + 10
    for step in range(15, max_diff_tenths + 1, 5):
        assert min(abs(step - leaf) for leaf in owned_leaves_tenths) <= 5, f"diff .{step:04d} in has no owned leaf within .0005"


def _undeclared_moves(ctx: dict, out: Path) -> list[str]:
    """Each feed move of the 3/8 in end mill's table programs that meets more
    stock than every cut its operation declares, runs faster than the cuts
    that cover it, or goes straight down into stock (every descent is in the
    air). The stock is the longest and widest blank the gate passes, whole but
    for P, which Setup 4 has cut by the time side B is up; Setup 10's floors
    cut what Setup 4's slots left."""
    p, g = PLAN["parameters"], ctx["geometry"]
    middle = (g["z_minus"] + g["z_plus"]) / 2
    half = p["blank_length_max_mm"] / 2
    # P where Setup 4 sets it from the blank's width.
    edge = 1.75 * IN + (p["gate_width_max_mm"] - 5.125 * IN) / 2
    y = (edge - p["gate_width_max_mm"], edge)
    z = (-2 * g["crest_r"], 0.0)
    runs = {
        1: ["07-side-a-slots", "39-floor-e", "40-floor-f"],
        -1: ["32-side-b-ends"],
    }
    operations = [o for s in PLAN["setups"] for o in s.get("operations", [])]
    cell, found = 0.2, []
    for side, names in runs.items():
        moves, cuts = [], []
        for name in names:
            program = _gcode.read_program(out / f"sm-summing-lever-{name}.nc")
            operation = next(
                o for o in operations
                if f"un sm-summing-lever-{name}" in o.get("instruction", "") and o.get("milling_cuts")
            )
            declared = [
                (
                    c["name"],
                    RECIPE._cut(PLAN, c["name"], "axial_doc_mm"),
                    RECIPE._cut(PLAN, c["name"], "radial_woc_mm"),
                    RECIPE._setting(PLAN, SHOP, c["name"])[1]
                    if c["name"] != "x reference entry"
                    else PLAN["parameters"]["x_reference_entry_feed_per_min_mm"],
                )
                for c in operation["milling_cuts"]
            ]
            moves += program.moves
            cuts += [(name, declared)] * len(program.moves)
        joined = dataclasses.replace(program, moves=tuple(moves))
        stock = ((middle - half, middle + half), y if side > 0 else (-g["plate_w"], -y[0]), z)
        for e in _gcode.engagements(joined, stock, SHOP["tools"]["endmill-carbide-3fl-3-8"]["diameter_mm"] / 2, cell):
            if e.axial == 0.0:
                continue
            name, declared = cuts[e.index]
            plunge = math.dist(e.move.start[:2], e.move.end[:2]) < 1e-6
            if plunge or not any(
                e.axial <= axial + 0.05 and e.radial <= radial + cell and e.move.feed <= feed + 0.5
                for _cut, axial, radial, feed in declared
            ):
                found.append(
                    f"{name} Z{e.move.end[2]:.2f}: {e.axial:.2f} x {e.radial:.2f} at F{e.move.feed:.0f}"
                )
    return found


def test_the_slot_mill_meets_no_more_than_its_cuts_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _undeclared_moves(ctx, tmp_path) == []
    # The way in to the X reference at the side feed: nearly the cutter's
    # whole diameter, a level deep, at the feed of a .11 in side cut.
    lines = [line.replace("{plunge}", "{feed}") for line in _lines(ctx, "a_slots")]
    _post(ctx, tmp_path, {"a_slots": lines})
    found = _undeclared_moves(ctx, tmp_path)
    assert len(found) == 4 and all(f.startswith("07-side-a-slots") for f in found), found


def _overfed(ctx: dict, out: Path, side: str) -> list[str]:
    """What the posted rough, finish and round files of ``side`` meet, in
    order on the longest and widest blank the gate passes, past what the plan
    declares: more section than the operation's heaviest cut (at a slower
    feed, as much more), a rough move
    wider than its stepover over the full-width feed, or more than the
    finishing allowance straight down."""
    sign, g, p = (1.0 if side == "a" else -1.0), ctx["geometry"], PLAN["parameters"]
    middle, half = (g["z_minus"] + g["z_plus"]) / 2, p["blank_length_max_mm"] / 2
    edge = 1.75 * IN + (p["gate_width_max_mm"] - 5.125 * IN) / 2
    met = RECIPE._Met((edge - p["gate_width_max_mm"], edge), (middle - half, middle + half), 0.0)
    first = {"a": 3, "b": 8}[side]
    found = []
    for n, key in enumerate(("rough", "finish", "round")):
        name = f"{first + n:02d}-side-{side}-{key}"
        moves, feeds = [], []
        for m in _gcode.read_program(out / f"sm-summing-lever-{name}.nc").moves:
            kind = "R" if m.motion is _gcode.Motion.RAPID else "F"
            moves.append((kind, sign * m.end[1], m.end[0], m.end[2]))
            feeds.append(m.feed)
        cut = f"side {side} {key}"
        radius = RECIPE._cut(PLAN, cut, "cutter_dia_mm") / 2
        section = RECIPE._section(PLAN, f"{cut} full width")
        width = RECIPE._cut(PLAN, cut, "radial_woc_mm")
        full = RECIPE._setting(PLAN, SHOP, cut)[1]
        wide_feed = p["rough_full_width_feed_per_min_mm"]
        for index, at, length, deep, area, wide in met.run(moves, radius, ball=key == "round"):
            what = None
            if length == 0.0 and deep > ctx["s"]["allowance"] + 0.05:
                what = f"{deep:.2f} straight down"
            elif area * min(1.0, feeds[index] / full) > section * 1.1:
                what = f"{area:.1f} mm2 at F{feeds[index]:.0f}, over {section:.1f} at F{full:.0f}"
            elif key == "rough" and deep > RECIPE.LIGHT_MM and wide > width + 0.5 and feeds[index] > wide_feed + 0.5:
                what = f"{wide:.1f} wide at F{feeds[index]:.0f}"
            if what:
                found.append(f"{name} X{at[1]:.1f} Y{sign * at[0]:.1f} Z{at[2]:.2f}: {what}")
    return found


def test_the_surfacing_files_meet_no_more_than_their_cuts_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _overfed(ctx, tmp_path, "a") == []
    assert _overfed(ctx, tmp_path, "b") == []
    # As they were: the rough's first lines at the side-milling feed, and the
    # finish straight into the corners the rough's cutter leaves standing.
    finish = RECIPE._finish(RECIPE._Surface(ctx["geometry"]), ctx["s"]).gcode(1.0)
    rough = [line.replace("{plunge}", "{feed}") for line in _lines(ctx, "a_rough")]
    _post(ctx, tmp_path, {"a_rough": rough, "a_finish": finish})
    found = _overfed(ctx, tmp_path, "a")
    assert any("03-side-a-rough" in f and "wide at" in f for f in found), found
    assert any("04-side-a-finish" in f and "mm2 at" in f for f in found), found

"""The harmonic base's traveler and CAM recipe agree with its model.

``cad/process/fr_harmonic_base/plan.toml`` is a prechips ``drilled_block``
adapter plan for the welded base; ``cam.py`` writes every path itself. Its
``context`` runs here on the drawing's requirement manifest with no FreeCAD
and no SolidWorks, and refuses a plan number that disagrees with the model or
the shop. The posted programs are stood in for by the recipe's own section
lines under the grbl post's tool-change block (and its manual sections as
written), so every check the recipe declares runs on them, and seeded faults
show the checks catch what they guard.
"""

from __future__ import annotations

import copy
import re
import tomllib
from pathlib import Path

import numpy as np
import pytest

import _cam_fixtures
import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features

STEM = "fr_harmonic_base"
SHOP = _process_plans.load_shop()
PLAN_TEXT = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
PLAN = tomllib.loads(PLAN_TEXT)
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "base.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble; per Job
    section an M6 block (M5, %msg, M6, M3) unless its tool and speed are
    running, an M3 after a manual section of its tool; each manual section's
    own lines; the feeds in in/min."""
    jobs = {job["key"]: job for job in ctx["jobs"]}
    for name, sections in RECIPE.PROGRAMS:
        text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54"]
        previous = None
        manual_only = True
        for keys in [sections] if all(isinstance(k, str) for k in sections) else sections:
            key = keys[0]
            if key in ctx["manual"]:
                section = ctx["manual"][key]
                if previous is None or previous[0] != section["tool"]:
                    text += ["M5", f"%msg TOOL CHANGE: T{section['tool']} {section['label']}, {section['setting']}", f"M6 T{section['tool']}"]
                text += section["gcode"]
                previous = (section["tool"], None)
                continue
            manual_only = False
            job = jobs[key]
            number = ctx["numbers"][job["tool"]]
            if previous is None or previous[0] != number:
                text += ["M5", f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM", f"M6 T{number}"]
            if previous != (number, job["rpm"]):
                text.append(f"M3 S{job['rpm']:g}")
            previous = (number, job["rpm"])
            feeds = {word: f"{job[word]:.3f}" for word in ("feed", "plunge", "descent") if word in job}
            text += [line.format(**feeds) for line in job["lines"]]
        if not manual_only:
            text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path, program: str | None = None) -> list:
    checks = [check for check in RECIPE.expectations(ctx) if program is None or check[0].split("@")[0] == program]
    return cam_nc.verify(checks, out)


def test_plan_binds_the_base_from_its_feature_export() -> None:
    assert PLAN["cad"] == {
        "file": f"../../out/features/{STEM}/features.toml",
        "adapter": "drilled_block",
        "part": "fr-harmonic-base",
    }
    assert set(re.findall(r"\{\{process\.(\w+)", PLAN_TEXT)) <= set(PLAN["parameters"])


def test_setup_1_end_bar_saw_band_leaves_cleanup_and_crossbar_stock() -> None:
    """#4257: Op 20 saws the two end bars 11.45-11.58 in (±1/16 ordinary sawing,
    >= .025/end clean-up over 11.40, leaving ample stock from the 33 in bar for
    MHA-FR-02's 8-1/4 crossbar)."""
    p = PLAN["parameters"]
    lo_in = p["end_bar_saw_min_mm"] / 25.4
    hi_in = p["end_bar_saw_mm"] / 25.4
    fin_in = p["end_bar_length_mm"] / 25.4
    assert lo_in == pytest.approx(11.45)
    assert hi_in == pytest.approx(11.58)
    assert hi_in - lo_in >= 0.125  # full ±1/16 ordinary sawing window
    assert (lo_in - fin_in) / 2.0 >= 0.025 - 1e-9  # clean-up per end
    # 33 in shared bar less two max-sawn end bars and three 1/8 in kerfs still
    # leaves well over MHA-FR-02's 8-1/4 in crossbar.
    assert 33.0 - 2.0 * hi_in - 3.0 * 0.125 > 8.25
    op20 = PLAN["setups"][0]["operations"][1]
    assert op20["gauge_checks"][0] == {
        "gauge": "steel-rule-48",
        "band_mm": ["{{process.end_bar_saw_min_mm}}", "{{process.end_bar_saw_mm}}"],
    }
    import fr_harmonic_base_notes as notes

    assert notes.WELDMENT_ITEMS[1] == (
        "2",
        "2",
        "END BAR WITH BOSSES AND LUGS",
        "2 X 2-1/2 X 11.52",
    )


def test_setup_7_rib_checks_fit_inside_six_inch_calipers() -> None:
    """#4279: Op 180 checks both tacked ribs with the owned 6 in calipers
    (using a 3.000 in 1-2-3 block spacer for the 6.820 in cross-rib line)."""
    p = PLAN["parameters"]
    assert p["cross_rib_gap_mm"] == pytest.approx(p["cross_rib_line_mm"] - p["cross_rib_spacer_mm"])
    for nominal, lo, hi in (
        ("long_rib_line_mm", "long_rib_line_min_mm", "long_rib_line_max_mm"),
        ("cross_rib_gap_mm", "cross_rib_gap_min_mm", "cross_rib_gap_max_mm"),
    ):
        assert p[nominal] - p[lo] == pytest.approx(0.254)
        assert p[hi] - p[nominal] == pytest.approx(0.254)
    op180 = PLAN["setups"][6]["operations"][1]
    checks = op180["gauge_checks"]
    assert isinstance(checks, list) and len(checks) == 2
    caliper = SHOP["gauges"]["calipers"]
    lo_cal, hi_cal = caliper["range_mm"]
    for check, (lo_key, hi_key) in zip(
        checks,
        (
            ("long_rib_line_min_mm", "long_rib_line_max_mm"),
            ("cross_rib_gap_min_mm", "cross_rib_gap_max_mm"),
        ),
        strict=True,
    ):
        assert check["gauge"] == "calipers"
        assert check["band_mm"] == [f"{{{{process.{lo_key}}}}}", f"{{{{process.{hi_key}}}}}"]
        assert lo_cal <= p[lo_key] < p[hi_key] <= hi_cal
        assert p[hi_key] - p[lo_key] >= caliper["resolution_mm"]


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {
        "em-3-8": 1,
        "spot": 2,
        "drill-43": 3,
        "drill-7": 4,
        "chamfer": 5,
        "spotface-em": 6,
        "stub-4": 7,
        "drill-21": 8,
        "tap-guide": 9,
    }
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)
    # Every program the plan runs is the recipe's, and the plan names each.
    names = {name for name, _ops in RECIPE.PROGRAMS}
    assert set(re.findall(r"fr-harmonic-base-\d\d-[a-z0-9-]+[a-z0-9]", PLAN_TEXT)) <= names
    assert all(name in PLAN_TEXT for name in names)


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


END_BAR = "fr-harmonic-base-06-end-bar"
EQUIPMENT = Path(cam_nc.__file__).parents[1] / "config" / "shop-equipment"
CNC = tomllib.loads((EQUIPMENT / "cnc.toml").read_text(encoding="utf-8"))["cnc"]


def _is_fast(m: _gcode.Move) -> bool:
    return m.motion is _gcode.Motion.LINEAR and m.feed > PLAN["parameters"]["em_feed_mm"] + 1.0


def _joined_descents(program: _gcode.Program) -> list[tuple]:
    """The program's moves as (motion, start, end, centre, feed), a fast part
    of a descent joined to the slow part that continues it, at the latter's feed."""
    joined: list[tuple] = []
    start = None
    for m in program.moves:
        if _is_fast(m):
            assert start is None and m.start[:2] == m.end[:2] and m.end[2] < m.start[2], m
            start = m.start
            continue
        if start is not None:
            assert m.motion is _gcode.Motion.LINEAR and m.start[:2] == m.end[:2] == start[:2] and m.end[2] < m.start[2], m
        joined.append((m.motion, start or m.start, m.end, m.centre, m.feed))
        start = None
    assert start is None
    return joined


def _fast_descent_faults(program: _gcode.Program, solids: list[dict], *, faced: bool) -> list[str]:
    """Each fast part of a descent that could meet the end bar or its holding.

    The bar is a height field over the strip the share's columns enter from.
    ``faced``: it stands as far toward the operator as the first facing pass
    reaches, whatever its width, placement or zero error, and every pass is
    credited with the smallest cutter, short by the repeatability and by the
    whole finish stock (a cutter sprung off). Not ``faced``: the widest raw
    bar, true to Y0, and no pass along the face credited at all. The tool
    coming down is the largest shank or cutter, run out, off by the
    repeatability."""
    p = PLAN["parameters"]
    ref = next(t["ref"] for t in PLAN["tools"] if t["id"] == "em-3-8")
    shank = cam_nc.shank_clearance(PLAN, "em-3-8")
    holders = tomllib.loads((EQUIPMENT / "holders.toml").read_text(encoding="utf-8"))["holders"]
    stray = CNC["pm-30mv"]["repeatability_mm"]
    runout = holders["r8-collets-south-bend-sb1280"]["runout_tir_in"] * 25.4 / 2
    down = max(shank["shank_radius"], SHOP["tools"][ref]["diameter_mm"] / 2) + runout + stray
    cut = shank["radius"] - stray - (p["finish_wall_mm"] if faced else 0.0)

    level = [m for m in program.moves if m.motion is _gcode.Motion.LINEAR and m.start[2] == m.end[2] < 0.0]
    along = next(m for m in level if m.start[1] == m.end[1])
    front = along.end[1] - cut if faced else -p["bar_width_max_mm"]
    cell = 0.1
    xs = np.arange(-p["end_bar_share_half_mm"] - 5.0, p["end_bar_share_half_mm"] + 5.0, cell)
    ys = np.arange(front - 1.0, -p["end_bar_width_mm"] + 14.0, cell)
    height = np.where(ys >= front, 0.0, -np.inf)[None, :].repeat(len(xs), axis=0)

    def near(m: _gcode.Move, radius: float) -> tuple[tuple[slice, slice], np.ndarray]:
        (x0, x1), (y0, y1) = sorted((m.start[0], m.end[0])), sorted((m.start[1], m.end[1]))
        window = (slice(*np.searchsorted(xs, (x0 - radius, x1 + radius))), slice(*np.searchsorted(ys, (y0 - radius, y1 + radius))))
        dx = xs[window[0]][:, None] - np.clip(xs[window[0]], x0, x1)[:, None]
        dy = ys[window[1]] - np.clip(ys[window[1]], y0, y1)
        return window, np.hypot(dx, dy) <= radius

    faults: list[str] = []
    floors: dict[tuple[float, float], float] = {}
    for m in program.moves:
        if m.motion is _gcode.Motion.LINEAR and m.start[2] == m.end[2]:
            # A slanted pass (into a corner of the share) is credited nothing.
            if (m.start[1] == m.end[1] and not faced) or (m.start[0] != m.end[0] and m.start[1] != m.end[1]):
                continue
            window, disc = near(m, cut)
            height[window][disc] = np.minimum(height[window][disc], m.end[2])
            floors[m.start[:2]] = min(floors.get(m.start[:2], 0.0), m.end[2])
        if not _is_fast(m):
            continue
        where = f"line {m.line}: X{m.end[0]:.3f} Y{m.end[1]:.3f} to Z{m.end[2]:.3f}"
        if m.end[2] < floors.get(m.end[:2], 0.0) + p["descent_slow_mm"] - 0.01:
            faults.append(f"{where}: under {p['descent_slow_mm']} above the floor cut there")
        window, disc = near(m, down)
        # Off the strip there is bar beside and behind it, open air in front.
        if m.end[0] - down < xs[0] or m.end[0] + down > xs[-1] or m.end[1] + down > ys[-1]:
            faults.append(f"{where}: outside the strip the bar is cut in here")
        if (height[window][disc] > m.end[2]).any():
            faults.append(f"{where}: meets the bar")
        x, y = np.array([m.end[0]]), np.array([m.end[1]])
        for solid in solids:
            if solid["z"][1] > m.end[2] and _gcode._footprint_distance(solid, x, y)[0] <= _cam_fixtures.QUILL_COLLAR_RADIUS_MM:
                faults.append(f"{where}: under the spindle, {solid['name']}")
    return faults


def _end_bar_solids(ctx: dict) -> list[dict]:
    return next(kwargs["solids"] for name, check, kwargs in RECIPE.expectations(ctx) if (name, check) == (END_BAR, "fixtures"))


def test_the_end_bars_fast_descents_change_only_the_way_down(ctx, tmp_path, monkeypatch) -> None:
    """File 06 against the same recipe coming down at the cutting feed all the
    way: every cut, rapid, feed and direction is the same, and only the share
    columns' descents past a level already cut have a fast part."""
    _post(ctx, tmp_path)
    program = _gcode.read_program(tmp_path / f"{END_BAR}.nc")
    texts = {path.name: path.read_text(encoding="utf-8") for path in tmp_path.glob("*.nc")}
    monkeypatch.setattr(RECIPE.Path, "descend", lambda self, x, y, cut_to, z: self.plunge(x, y, z))
    _post(_context(), tmp_path)
    slow = _gcode.read_program(tmp_path / f"{END_BAR}.nc")

    assert _joined_descents(program) == _joined_descents(slow)
    assert not any(_is_fast(m) for m in slow.moves)
    assert {path.name for path in tmp_path.glob("*.nc") if path.read_text(encoding="utf-8") != texts[path.name]} == {f"{END_BAR}.nc"}
    fast = [m for m in program.moves if _is_fast(m)]
    assert fast and max(m.feed for m in fast) <= CNC["pm-30mv-controller"]["max_rate_mm_per_min"]["z"] + 0.1


@pytest.mark.parametrize("faced", [True, False], ids=["bar-anywhere-under-the-facing-pass", "widest-raw-bar-never-faced"])
def test_no_fast_descent_can_touch_the_end_bar_or_its_holding(ctx, tmp_path, faced) -> None:
    _post(ctx, tmp_path)
    assert _fast_descent_faults(_gcode.read_program(tmp_path / f"{END_BAR}.nc"), _end_bar_solids(ctx), faced=faced) == []


def _share_rough_contours(lines: list[str]) -> list[tuple[int, int]]:
    """Where each rough level's pass along the share's walls stands in the end
    bar's lines, first cut to last: every pass from its column but the finishes."""
    p = PLAN["parameters"]
    x = f"X{-(p['end_bar_share_half_mm'] - p['em_dia_mm'] / 2 - p['finish_wall_mm']):.4f} "
    starts = [
        i + 1 for i, line in enumerate(lines)
        if re.fullmatch(r"G1 Z-\S+ F\{feed\}", line) and any(x in back for back in lines[i - 3:i])
    ]
    return [(i, next(j for j in range(i, len(lines)) if lines[j].startswith("G0"))) for i in starts]


def _columns_only(lines: list[str]) -> list[str]:
    """Each rough level left as its columns cut it: its pass along the walls
    stops where it first meets a boss."""
    kept = list(lines)
    for start, stop in reversed(_share_rough_contours(lines)):
        del kept[start + 1:stop]
    return kept


def _corners_unreached(lines: list[str]) -> list[str]:
    """Each rough level's pass along the walls without its reaches into the
    corners: a move out to a point and straight back is dropped."""
    kept = list(lines)

    def end(line: str) -> list[str]:
        return re.findall(r"[XY]-?[\d.]+", line)

    for start, stop in reversed(_share_rough_contours(lines)):
        for i in range(stop - 1, start + 1, -1):
            if i < len(kept) and end(kept[i]) == end(kept[i - 2]):
                del kept[i - 1:i + 1]
    return kept


@pytest.mark.parametrize("fault", [_columns_only, _corners_unreached])
def test_stock_left_for_the_shares_finish_is_caught(ctx, tmp_path, fault) -> None:
    """#4749: the columns alone leave a piece beside each boss that the finish
    meets at nearly the cutter's width, 27.94 deep; at the allowance all
    round, each corner still stands across the cutter's front."""
    seeded = copy.deepcopy(ctx)
    job = next(job for job in seeded["jobs"] if job["key"] == "end_bar")
    assert len(_share_rough_contours(job["lines"])) == 13
    job["lines"] = fault(job["lines"])
    _post(seeded, tmp_path)
    found = [finding for finding in _findings(seeded, tmp_path, END_BAR) if finding.check == "engagement"]
    assert {z for z in ("Z-27.940", "Z-39.370") if any(z in f.detail and "radial" in f.detail for f in found)} == {"Z-27.940", "Z-39.370"}


def _top_level_fast(lines: list[str]) -> list[str]:
    """The first column of the top level dropped at the fast feed."""
    first = next(i for i, line in enumerate(lines) if line.endswith("F{descent}"))
    target = next(line for line in reversed(lines[:first]) if re.match(r"G1 Z-\S+ F\{feed\}$", line))
    index = lines.index(target, lines.index("G0 Z3.0000"))
    return [*lines[:index], target.replace("{feed}", "{descent}"), *lines[index + 1:]]


def _down_inside_the_bar(lines: list[str]) -> list[str]:
    """Every column entered 8 mm nearer the clamps: the end columns come down
    along the share's end walls."""
    out = f"Y{-(PLAN['parameters']['end_bar_width_mm'] + PLAN['parameters']['em_dia_mm'] / 2 + RECIPE.LEAD_MM):.4f}"
    return [line.replace(out, f"Y{float(out[1:]) + 8.0:.4f}") for line in lines]


def _slowed_late(lines: list[str]) -> list[str]:
    """Every fast part run to 1 mm under the last floor."""
    return [
        re.sub(r"Z(-?[\d.]+)", lambda z: f"Z{float(z[1]) - 2.0:.4f}", line) if line.endswith("F{descent}") else line
        for line in lines
    ]


@pytest.mark.parametrize(
    ("fault", "caught"),
    [
        (_top_level_fast, "above the floor cut there"),
        (_down_inside_the_bar, "meets the bar"),
        (_slowed_late, "above the floor cut there"),
    ],
)
def test_an_unsafe_fast_descent_is_caught(ctx, tmp_path, fault, caught) -> None:
    seeded = copy.deepcopy(ctx)
    job = next(job for job in seeded["jobs"] if job["key"] == "end_bar")
    changed = fault(job["lines"])
    assert changed != job["lines"]
    job["lines"] = changed
    _post(seeded, tmp_path)
    faults = _fast_descent_faults(_gcode.read_program(tmp_path / f"{END_BAR}.nc"), _end_bar_solids(ctx), faced=True)
    assert any(caught in fault for fault in faults)


def test_every_clamping_stays_inside_the_mills_reach(ctx, tmp_path) -> None:
    """#4225: each placement's files and touches inside the mill's travel and
    the spindle's Y reach on the table, clear of the column's bracket. The
    cross seats' plates stand beside the frame's ends; the layout they
    replace (each plate behind its upright, foot toward the column, its step
    clamps' heels 6.9 in behind the uprights) is refused."""
    _post(ctx, tmp_path)
    travel = SHOP["machines"]["pm-30mv"]["travel_mm"]
    assert cam_nc.travel_findings(tmp_path, ctx["clampings"], travel) == []
    (cross,) = [c for c in ctx["clampings"] if c["programs"] == ["fr-harmonic-base-20-cross"]]
    behind = cam_nc.travel_findings(tmp_path, [{**cross, "rear_mm": 6.9 * 25.4}], travel)
    assert [f.check for f in behind] == ["column"]
    # Its touches at the flange's ends count against the X travel: touches
    # 60 mm farther out at each end would not be reached.
    longer = {**cross, "reach": {**cross["reach"], "x": [x * (1 + 120 / 465) for x in cross["reach"]["x"]]}}
    assert [f.check for f in cam_nc.travel_findings(tmp_path, [longer], travel)] == ["travel"]


@pytest.mark.parametrize(
    ("key", "value", "match"),
    [
        # Plates set out past the table's ends.
        ("cross_strap_out_mm", 90.0, "past the table's ends"),
        # The uprights so far outboard the C-clamp loses the land.
        ("cross_plate_gap_mm", 12.7, "under 1/4 in"),
    ],
)
def test_a_cross_seat_holding_that_does_not_fit_is_refused(key, value, match) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    if key == "cross_plate_gap_mm":
        plan["parameters"]["cross_clamp_x_mm"] += value / 2 - PLAN["parameters"][key] / 2
    with pytest.raises(ValueError, match=match):
        _context(plan)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("c2_x_mm", 55.40),
        ("c4_x_mm", 90.6),
        ("cross_x_mm", 197.104),
        ("em_feed_mm", 500.0),
        ("deck_rough_mm", 51.0),
        ("flange_rough_mm", 13.0),
        ("end_bar_lug_mm", 26.416),
        ("lug_rise_mm", 20.0),
        ("lug_set_in_mm", 35.0),
        ("socket_helix_dia_mm", 20.0),
        ("socket_last_dia_mm", 25.7),
        ("plate_finish_depth_mm", 19.05),
        ("flange_half_mm", 145.0),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=f"process.{key}"):
        _context(plan)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the first line of section ``key`` that ``pick`` accepts
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    if key in seeded["manual"]:
        lines = seeded["manual"][key]["gcode"]
    else:
        lines = next(job["lines"] for job in seeded["jobs"] if job["key"] == key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("program", "key", "pick", "change", "check"),
    [
        # A C hole drilled short of the pocket ceiling.
        (
            "fr-harmonic-base-14-holes-a",
            "drill_a",
            lambda line: line.startswith("G1 Z35.0520"),
            lambda line: "G1 Z40.0000 F{feed}",
            "holes",
        ),
        # A socket's tube stop with the spindle still running.
        (
            "fr-harmonic-base-21-socket-a2",
            "A2_stop1",
            lambda line: line == "M5",
            lambda line: "(spindle left on)",
            "pauses",
        ),
        # A socket's tube stop left parked over the socket instead of 14.00 inboard.
        (
            "fr-harmonic-base-21-socket-a2",
            "A2_stop1",
            lambda line: line.startswith("G0 X"),
            lambda line: "G0 X0.0000 Y0.0000",
            "pauses",
        ),
        # A cross-screw tap drill run past its depth.
        (
            "fr-harmonic-base-20-cross",
            "tap_drill",
            lambda line: line.startswith("G1 Z-54.7880"),
            lambda line: "G1 Z-60.0000 F{feed}",
            "depth",
        ),
        # The #21 entering at its full feed, not half.
        (
            "fr-harmonic-base-20-cross",
            "tap_drill",
            lambda line: line.endswith("F{plunge}"),
            lambda line: line.replace("F{plunge}", "F{feed}"),
            "pecks",
        ),
        # The B1 tap stop left short of its hole.
        (
            "fr-harmonic-base-17-b1-tap",
            "tap_b1",
            lambda line: line.startswith("G0 X"),
            lambda line: "G0 X137.0000 Y15.0422",
            "tap_stop",
        ),
        # A finish row lifted and fed across above the deck.
        (
            "fr-harmonic-base-12-top-finish-far",
            "top_finish",
            lambda line: line.startswith("G1 Z50.8000"),
            lambda line: "G1 Z60.0000 F{feed}",
            "air_feed",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(ctx, tmp_path, program, key, pick, change, check) -> None:
    seeded = _seed(ctx, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path, program)}

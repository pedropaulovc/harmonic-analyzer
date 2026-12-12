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

import pytest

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
            text += [line.format(feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}") for line in job["lines"]]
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

"""The drive collar's CAM recipe agrees with its model and plan.

``cad/process/pd_transgear_drive_collar/cam.py`` writes every path itself;
its ``context`` runs here on the drawing's requirement manifest (the
features the collar's export binds) with no FreeCAD and no SolidWorks, and
refuses any plan number that disagrees with the model, the shop or the
holding. The posted program is stood in for by the recipe's own section
lines under the grbl post's tool-change block, so every check the recipe
declares runs on it, and seeded faults show each check catches what it
guards.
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
import stock_bom
import pd_transgear_drive_collar_spec as SPEC

STEM = "pd_transgear_drive_collar"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
SHOP = _process_plans.load_shop()
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _statuses() -> dict[str, str]:
    """Inventory key -> status of each item the plan's setups use, as the
    sheet's availability rows (prechips) and the stock list read them."""
    return stock_bom.plan_availability(
        PLAN,
        _process_plans.load_shop(),
        stock_bom._shop_equipment.load(),
        stock_bom.load_stock(),
        _process_plans.plan_path(STEM).parent,
    )


def _context(plan: dict = PLAN, shop: dict = SHOP) -> dict:
    return RECIPE.context(FEATURES, plan, shop, "cam.step")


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
        for (key,) in groups:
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
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {"spot-1": 1, "drill-43": 2, "reamer-0930": 3}
    assert RECIPE.LOAD_FIRST_TOOL == ("pd-transgear-drive-collar-01-holes",)


def test_the_plan_is_an_enrolled_traveler_and_cam_stem() -> None:
    assert PLAN["revision"] != "placeholder"
    assert STEM in _process_plans.enrolled_stems()
    assert STEM in _cam_programs.CAM_STEMS
    # The reamed holes are gauged by their own pins and the bore by single
    # pins of the .001 set; the AR's brass inserts (owner ruling 2026-11-29:
    # Haas TCGT-21.51 HAL), the sharp-nose tool for the undercut's R.004 MAX
    # corner, and the .0930 reamer are to buy; the .2510 reamer and the three
    # Class ZZ pin-gauge sets are on hand (received 2026-12-03; owner ruling
    # 2026-12-11, #3079). The finish's ISO VG 32 machine oil is to buy
    # (cad/process/shop/fluids.toml). The inventory holds each status.
    tools = {t["id"]: t for t in PLAN["tools"]}
    statuses = _statuses()
    to_order = {key for key, status in statuses.items() if status == "to_order"}
    assert to_order - set(PLAN.get("stock_refs", ())) == {
        "insert-tcgt-21-51-hal",
        "oil-iso-vg32",
        *(tools[i]["ref"] for i in ("reamer-0930", "sharp")),
    }
    assert statuses[tools["reamer-2510"]["ref"]] == "on_hand"
    assert statuses[tools["pin-gauges"]["ref"]] == "on_hand"
    assert not any(k.startswith("zz-") for k in tools)
    used = {
        check["gauge"]
        for setup in PLAN["setups"]
        for op in setup["operations"]
        if isinstance(op.get("gauge_checks"), list)
        for check in op["gauge_checks"]
        if "gauge" in check
    }
    assert not any(g.startswith("zz-pins") for g in used)


def test_the_recipes_program_passes_every_check_it_declares(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {"pd-transgear-drive-collar-01-holes"}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("seat_over_jaws_mm", 12.5, "seat_over_jaws_mm"),
        ("vise_jaw_height_mm", 50.0, "seat_over_jaws_mm"),
        ("parallel_height_mm", 40.0, "vise limits"),
        ("parallel_height_mm", 25.4, "seat_over_jaws_mm"),
        ("slug_in", 0.45, "slug_in"),
        ("spot_dia_mm", 2.4, "under the drill"),
        ("dowel_drill_tip_mm", -8.5, "dowel_drill_tip_mm"),
        ("drill_past_mm", 2.0, "dowel_drill_tip_mm"),
        ("dowel_ream_tip_mm", -7.0, "dowel_ream_tip_mm"),
        ("body_supply_in", 0.17, "body_min_in"),
        ("pilot_supply_in", 0.13, "pilot_supply_min_in"),
        ("pilot_supply_min_in", 0.13, "pilot_supply_min_in"),
        ("pilot_supply_max_in", 0.15, "part_off_in"),
        ("part_off_in", 0.45, "part_off_in"),
        ("peck_43_mm", 3.0, "peck"),
        ("tool_out_min_in", 0.6, "tool_out_min_in"),
        ("spot_out_min_in", 0.3, "spot_out_min_in"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _with_cut(plan: dict, name: str, key: str, value: float) -> dict:
    plan = copy.deepcopy(plan)
    for setup in plan["setups"]:
        for op in setup.get("operations", ()):
            for milling in op.get("milling_cuts", ()):
                if milling["name"] == name:
                    milling[key] = value
    return plan


def test_a_cut_off_its_shop_tool_or_setting_is_refused() -> None:
    with pytest.raises(ValueError, match="not its tool's"):
        _context(_with_cut(PLAN, "dowel drill", "cutter_dia_mm", 2.3))
    with pytest.raises(ValueError, match="not its setting's"):
        _context(_with_cut(PLAN, "dowel ream", "rpm", 2000))
    with pytest.raises(ValueError, match="not its setting's"):
        _context(_with_cut(PLAN, "spot", "rpm", 2000))


def test_a_reamer_off_its_printed_size_is_refused() -> None:
    shop = copy.deepcopy(SHOP)
    shop["tools"]["reamer-0930"] = {
        **shop["tools"]["reamer-0930"],
        "diameter_mm": 2.4,
    }
    with pytest.raises(ValueError, match="not the printed"):
        _context(PLAN, shop)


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
        # A dowel hole drilled off its station.
        ("dowel_drill", "G0 X7.000 Y0.000", "G0 X6.000 Y0.000", "holes"),
        # A dowel hole's #43 stopped short of the rear face.
        ("dowel_drill", "G1 Z-7.005 F{feed}", "G1 Z-4.000 F{feed}", "holes"),
        # A dowel hole moved in onto the pilot standing over the seat face.
        ("dowel_drill", "G0 X7.000 Y0.000", "G0 X5.000 Y0.000", "keep_out"),
        # The dowel reamer rapided out of its finished hole.
        ("dowel_ream", "G1 Z1.000 F{feed}", "G0 Z1.000", "feed_out"),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(
    ctx, tmp_path, key, old, new, check
) -> None:
    seeded = _seed(ctx, key, old, new)
    _post(seeded, tmp_path)
    assert {finding.check for finding in _findings(seeded, tmp_path)} >= {check}


def _lathe_setups() -> list[dict]:
    return [s for s in PLAN["setups"] if s["machine_kind"] == "lathe"]


def _lathe_ops() -> list[dict]:
    return _lathe_setups()[0]["operations"]


def test_the_lathe_reams_the_bore_in_the_chucking_that_turns_the_outside() -> None:
    # Owner ruling 2026-11-29 (#3902, operation video 2:07/3:35): the bore is
    # reamed .2510 through for MHA-PD-08's knurled press. The B drill and the
    # reamer run from the tailstock before the outside and the pilot are
    # turned in the same chucking, so the walls over the bore are the
    # print's; the mill only drills and reams the dowel holes.
    ops = _lathe_ops()
    tools = [op.get("tool") for op in ops]
    drill, ream = tools.index("drill-b"), tools.index("reamer-2510")
    turn = next(i for i, op in enumerate(ops) if op.get("cut_diameter_mm") == "{{cad.outer_dia_mm}}")
    assert tools.index("centre") < drill < ream < turn
    refs = {t["id"]: t["ref"] for t in PLAN["tools"]}
    assert SHOP["tools"][refs["reamer-2510"]]["diameter_mm"] == pytest.approx(SPEC.BORE_DIA)
    assert SHOP["tools"][refs["drill-b"]]["diameter_mm"] < SPEC.BORE_DIA
    p = PLAN["parameters"]
    kerf_end = p["part_off_in"] + p["part_kerf_in"]
    assert kerf_end < p["bore_ream_run_in"] < p["bore_drill_run_in"]
    assert ops[drill]["hole_depth_mm"] == pytest.approx(p["bore_drill_run_in"] * 25.4)
    assert [key for _name, groups in RECIPE.PROGRAMS for (key,) in groups] == [
        "spot",
        "dowel_drill",
        "dowel_ream",
    ]
    assert set(RECIPE.CAM_TOOLS) == {"spot-1", "drill-43", "reamer-0930"}


def test_the_dowels_are_drilled_with_the_collar_still_on_its_slug() -> None:
    # Farm run 20261130T103659311Z: prechips refused the collar alone in the
    # vise (vise_holding, a 3.67 mm grip under the shop's 6 mm). Setup 1
    # parts a slug off, the mill grips its uncut stub, and a second lathe
    # setup parts the collar off it.
    kinds = [s["machine_kind"] for s in PLAN["setups"]]
    assert kinds == ["lathe", "other", "lathe", "other"]
    p = PLAN["parameters"]
    slug_part, collar_part = _lathe_setups()[0]["operations"][-1], _lathe_setups()[1]["operations"][0]
    assert slug_part["tool"] == collar_part["tool"] == "cutoff"
    assert "Z-{{process.slug_in:.3dot}}" in slug_part["instruction"]
    assert "Z-{{process.part_off_in:.3dot}}" in collar_part["instruction"]
    # The vise's grip as prechips reads it: the jaws over the parallels.
    hold = PLAN["setups"][1]["vise_hold"]
    assert hold["part_height_mm"] == pytest.approx(p["slug_in"] * 25.4)
    grip = p["vise_jaw_height_mm"] - p["parallel_height_mm"]
    assert grip >= SHOP["limits"]["vise_grip_min_mm"]
    assert grip >= SHOP["limits"]["vise_grip_fraction_min"] * hold["part_height_mm"]
    # All of it on the uncut stub, under the turned outside.
    stub = (p["slug_in"] - p["outer_run_in"]) * 25.4
    assert grip < stub
    # The second chucking grips the stub behind the collar's kerf.
    stickout = p["partoff_stickout_mm"] / 25.4
    assert p["part_off_in"] + p["part_kerf_in"] < stickout < p["slug_in"]


def test_the_jaws_on_the_turned_outside_are_refused() -> None:
    plan = copy.deepcopy(PLAN)
    p = plan["parameters"]
    p["parallel_height_mm"] = 22.0
    p["seat_over_jaws_mm"] = 22.0 + (p["slug_in"] - p["pilot_supply_in"]) * 25.4 - p["vise_jaw_height_mm"]
    with pytest.raises(ValueError, match="reach the turned outside"):
        _context(plan)


def test_the_dowel_reamer_stays_above_the_drills_cone_in_the_stub() -> None:
    plan = copy.deepcopy(PLAN)
    p = plan["parameters"]
    p["ream_past_mm"] = 1.6
    p["dowel_ream_tip_mm"] = -(p["body_max_in"] * 25.4 + 1.6)
    p["dowel_ream_depth_mm"] = -p["dowel_ream_tip_mm"]
    with pytest.raises(ValueError, match="flat end goes past"):
        _context(plan)


def test_the_bench_reads_the_bore_and_holds_note_4s_walls() -> None:
    # The bore prints no band: the bench writes the largest pin passing for
    # MHA-PD-08's knurl. A bore the .252 pin does not pass keeps the walls
    # over it at note 4's floors on the least undercut floor and pilot; a
    # larger one is judged on that collar's own walls.
    text = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    assert "b .251 or under (the .252 pin does not pass)" in text
    assert ".249 pin" not in text
    refused = 0.252 * 25.4
    assert (min(SPEC.UNDERCUT_R_LIMITS) - refused / 2) / 25.4 >= SPEC.UNDERCUT_WALL_PRINTED / 25.4 - 1e-9
    assert SPEC.BORE_DIA + max(SPEC.BORE_DIA_BAND) < refused


def test_the_undercut_and_the_supply_lengths_follow_the_spec() -> None:
    p = PLAN["parameters"]
    assert p["undercut_width_in"] * 25.4 == pytest.approx(SPEC.UNDERCUT_WIDTH)
    assert p["body_min_in"] * 25.4 >= SPEC.BODY_BLANK_LENGTH_MIN
    assert p["pilot_supply_min_in"] * 25.4 >= SPEC.PILOT_BLANK_LENGTH_MIN
    assert p["part_off_in"] == pytest.approx(p["pilot_supply_in"] + p["body_supply_in"])
    sharp = next(op for op in _lathe_ops() if op.get("tool") == "sharp")
    assert "R.004 MAX" in sharp["instruction"] and "Ø.378" in sharp["instruction"]


def test_setup_2_models_the_parallel_gap() -> None:
    for setup in PLAN["setups"]:
        beam = setup.get("beam")
        if isinstance(beam, dict):
            assert beam.get("hold") != "solid"
    mill = PLAN["setups"][1]
    beam = mill["beam"]
    assert beam["axis"] == "y"
    assert beam["hold"] == "between"
    slug_dia = PLAN["parameters"]["bar_dia_in"] * 25.4
    assert beam["supports_mm"] == [
        pytest.approx(3.175),
        pytest.approx(slug_dia - 3.175),
    ]
    centre_y = slug_dia / 2
    for op in mill["operations"]:
        for cut in op.get("milling_cuts", ()):
            assert cut["stations_mm"] == [pytest.approx(centre_y)]

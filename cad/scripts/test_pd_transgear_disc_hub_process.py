"""The disc hub's CAM recipe agrees with its model and plan.

``cad/process/pd_transgear_disc_hub/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features
the hub's export binds) with no FreeCAD and no SolidWorks, and refuses any
plan number that disagrees with the model, the shop or the holding. The
posted programs are stood in for by the recipe's own section lines under the
grbl post's tool-change block, so every check the recipe declares runs on
them, and seeded faults show each check catches what it guards.
"""

from __future__ import annotations

import copy
import math
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features
import stock_bom

STEM = "pd_transgear_disc_hub"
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
    feeds in in/min; a tap stop's lines after its M6, ending with its M30."""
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
                f"(T{number} D={job['dia']:.3f} {ctx['names'][job['tool']]})",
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
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {
        "spot": 1,
        "drill-51": 2,
        "spot-1": 3,
        "drill-3-64": 4,
        "tap-guide": 5,
    }
    assert RECIPE.LOAD_FIRST_TOOL == (
        "pd-transgear-disc-hub-01-flange-holes",
        "pd-transgear-disc-hub-02-set-screw",
        "pd-transgear-disc-hub-03-set-screw-tap",
    )
    # The tap stop stands over the set-screw hole, .135 from the flange's
    # rear face on the step's top line.
    stop = ctx["manual"]["tap_stop"]
    assert stop["tool"] == 5 and stop["at"] == [3.429, 0.0]
    assert stop["gcode"][0] == "G53 G0 Z0.000" and stop["gcode"][-1] == "M30"


def test_the_plan_is_an_enrolled_traveler_and_cam_stem() -> None:
    assert PLAN["revision"] != "placeholder"
    assert STEM in _process_plans.enrolled_stems()
    assert STEM in _cam_programs.CAM_STEMS
    tools = {t["id"] for t in PLAN["tools"]}
    by_id = {t["id"]: t for t in PLAN["tools"]}
    to_order = {key for key, status in _statuses().items() if status == "to_order"}
    assert {by_id[i]["ref"] for i in ("sharp", "zz-3135")} <= to_order
    # The set-screw hole's drill, tap and guide are the shop's own.
    assert {by_id[i]["ref"] for i in ("drill-3-64", "tap-0-80", "tap-guide")}.isdisjoint(
        to_order
    )
    # The bore is the one Class ZZ check (owner ruling 2026-11-26: the ZZ
    # .3135 plus GO, the set's .314 minus NO-GO); nothing else takes one.
    assert {t["ref"] for t in PLAN["tools"] if "zz-pins" in t.get("ref", "")} == {
        "zz-pins-3135-3140"
    }
    assert "zz-0615" not in tools
    for index, setup in enumerate(PLAN["setups"]):
        if index == 1:  # Setup 2 reams and gauges the bore
            continue
        for op in setup["operations"]:
            words = f"{op.get('instruction', '')} {op.get('inspection', '')} {op.get('gauge_checks', '')}"
            for word in ("zz-pins", "GO pin", "NO-GO"):
                assert word not in words


def test_the_key_pin_and_its_chord_hole_are_gone() -> None:
    # Owner ruling 2026-11-29 (#3902, H2): the set screw drives the hub; the
    # MHA-PD-VN-69 key pin, its chord ream and knockout are retired (#3896).
    texts = {
        "plan": _process_plans.plan_path(STEM).read_text(encoding="utf-8"),
        "cam": Path(RECIPE.__file__).read_text(encoding="utf-8"),
    }
    for name, text in texts.items():
        for word in (
            "VN-69",
            "key pin",
            "chord",
            "pin_ream",
            "knockout",
            "reamer-0615",
            ".0615",
            "drill-56",
            "drill-53",
            "endmill",
        ):
            assert word not in text, (name, word)
    assert not (Path(RECIPE.__file__).parent / "diagrams" / "chord.svg").exists()
    assert [setup["title"] for setup in PLAN["setups"]][2:4] == [
        "Drill the three flange holes",
        "Drill and tap the set-screw hole",
    ]


def test_the_tap_is_clocked_from_the_flange_holes() -> None:
    # The sheet's VIEW A: the tap 90° from one flange hole, 30° from the
    # next. With the tap up, the hole 30° off the top stands at the circle's
    # radius × cos 240° across the jaws, and 1° of turn moves a pin in it by
    # the band.
    p = PLAN["parameters"]
    radius = FEATURES["features"]["flange_hole_1"]["bolt_circle_dia_nominal"] / 2
    assert p["orient_pin_y_mm"] == pytest.approx(radius * math.cos(math.radians(240)), abs=1e-3)
    assert p["orient_band_mm"] == pytest.approx(
        radius * (math.cos(math.radians(240)) - math.cos(math.radians(239))), abs=1e-4
    )
    orient = PLAN["setups"][3]["operations"][2]["instruction"]
    assert "30° off the top on the moving-jaw side" in orient


def test_the_bore_is_hand_reamed_with_the_owned_adjustable_set() -> None:
    # Coordinator 2026-11-25 (D19 as amended): the bore is made to fit, so no
    # fixed reamer is bought for it. Owner ruling 2026-11-26 gauges it to the
    # printed Ø.3135: the ZZ .3135 plus GO (MHA-PD-10's boss wall) and the
    # set's .314 minus NO-GO (the walls' WALL .060 MIN at .3140), held by the
    # traveler machinist exception TV-001. Traveler review 2026-12-01: the
    # bore is its own trial (no brass trial piece, no pins miked), reamed
    # under the GO and opened in .0001 steps, three under the NO-GO's least.
    text = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    assert "reamer-3135" not in text
    assert "trial piece" not in " ".join(
        op["instruction"] for setup in PLAN["setups"] for op in setup["operations"]
    )
    reamer = next(t for t in PLAN["tools"] if t["ref"] == "reamers-adjustable-lms-5948")
    assert "status" not in reamer
    ops = PLAN["setups"][1]["operations"]
    reams = [op for op in ops if op.get("tool") == reamer["id"]]
    assert len(reams) == 1
    ream = reams[0]
    assert (ream["speed_kind"], ream["feed"]) == ("other", "by hand, T-handle tap wrench")
    assert "settings" not in ream
    assert "the set's .314 minus NO-GO does not enter" in ream["inspection"]
    assert "the bore cannot be accepted" in ream["inspection"]
    # The ruling's GO and NO-GO, never an unprinted cad band.
    assert ream["gauge_checks"] == [
        {
            "gauge": "zz-pins-3135-3140",
            "band_mm": ["{{process.bore_go_mm}}", "{{process.bore_nogo_mm}}"],
        }
    ]
    assert PLAN["parameters"]["bore_go_mm"] == pytest.approx(0.3135 * 25.4)
    assert PLAN["parameters"]["bore_nogo_mm"] == pytest.approx(0.3140 * 25.4)
    assert _statuses()["zz-pins-3135-3140"] == "to_order"
    params = PLAN["parameters"]
    go_top, nogo_least = 0.3137, 0.3138
    assert params["ream_second_set_in"] < 0.3135
    assert params["ream_open_step_in"] <= (nogo_least - go_top) + 1e-9
    remedy = _process_plans.bind_ref_tokens(
        ops[ops.index(ream) + 1]["instruction"],
        _process_plans.ref_numbers(PLAN),
    )
    assert remedy.startswith("If the GO is refused in Op 130")
    assert "{{process.ream_open_step_in:.4dot}}" in remedy
    exceptions = (_process_plans.plan_path(STEM).parent / "machinist_exceptions.yaml").read_text(
        encoding="utf-8"
    )
    assert "ZZ .3135 plus pin as GO (already on the buy list)" in exceptions


def test_the_flange_face_is_set_from_the_miked_length_not_the_spigot_nominal() -> None:
    # Codjiflo #3592 r1: a fixed Z face spends the flange's band on the
    # Setup 1 shoulder's; Z-F (F = T less the flange's .060) keeps the
    # flange at size and F inside the spigot's .139-.149.
    sharp = next(op for op in PLAN["setups"][1]["operations"] if op.get("tool") == "sharp")
    assert "spigot_length_mm" not in sharp["instruction"]
    assert "less {{cad.flange_front_face_thickness_mm:in.3dot}}" in sharp["instruction"]
    assert sharp["instruction"].count("Z-F") == 2
    # Codjiflo #3592 r2: every outcome of the face and flange checks has an
    # action; a face short of Z-.139 is faced on, never scrapped.
    remedy = PLAN["setups"][1]["operations"][PLAN["setups"][1]["operations"].index(sharp) + 1]
    text = remedy["instruction"]
    assert "The face short of Z-{{cad.spigot_length_min_in:.3dot}} or the flange over" in text
    assert "never past Z-{{cad.spigot_length_max_in:.3dot}}" in text


def test_the_traveler_leaves_the_assembly_work_to_pd_00() -> None:
    last = PLAN["setups"][-1]["operations"][-1]
    assert "tool" not in last
    for step in ("MHA-PD-VN-73", "8D", "9G", "MHA-PD-10", "+Y", "(19)"):
        assert step in last["instruction"]


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("stickout_mm", 14.0, "stickout_mm"),
        ("part_off_in", 0.55, "part_off_in"),
        ("flange_front_z_mm", 7.6, "flange_front_z_mm"),
        ("regrip_out_mm", 6.5, "regrip_out_mm"),
        ("bar_use_in", 0.5, "bar_use_in"),
        ("flange_run_in", 0.4, "flange_run_in"),
        ("flange_parallel_gap_mm", 9.0, "flange_parallel_gap_mm"),
        ("parallel_thickness_mm", 6.35, "flange_parallel_gap_mm"),
        ("mandrel_dia_mm", 14.0, "flange_parallel_gap_mm"),
        ("mandrel_body_mm", 18.0, "mandrel_height_mm"),
        ("mandrel_height_mm", 30.0, "mandrel_height_mm"),
        ("mandrel_pilot_dia_max_mm", 7.9629, "the pilot does not enter the bore"),
        ("mandrel_pilot_dia_min_mm", 7.96, "not under the pilot's maximum"),
        ("flange_jaw_top_mm", -2.0, "flange_jaw_top_mm"),
        ("clamp_washer_max_mm", 3.0, "flange_clamp_top_mm"),
        ("flange_clamp_top_mm", 8.0, "flange_clamp_top_mm"),
        ("clamp_washer_od_mm", 9.0, "does not bear on the spigot's end"),
        ("clamp_head_dia_mm", 5.0, "does not cover the washer's hole"),
        ("clamp_washer_od_mm", 12.7, "reaches the clamp washer"),
        ("flange_clear_mm", 10.0, "flange_clear_mm"),
        ("flange_spot_dia_mm", 1.8, "under its drill"),
        ("flange_drill_tip_mm", -3.0, "flange_drill_tip_mm"),
        ("flange_drill_past_mm", 1.5, "flange_drill_tip_mm"),
        ("flange_tool_out_min_in", 0.6, "flange_tool_out_min_in"),
        ("cross_axis_height_mm", 6.0, "cross_axis_height_mm"),
        ("cross_jaw_top_mm", 6.0, "cross_jaw_top_mm"),
        # Setups 3 and 4 both stand on the 1 in parallels; Setup 3 reads them first.
        ("parallel_height_mm", 31.75, "flange_jaw_top_mm"),
        ("cross_overhang_mm", 4.0, "cross_overhang_mm"),
        ("r8_collet_gauge_mm", 10.0, "tap_stack_max_mm"),
        ("tap_stack_max_mm", 300.0, "tap_stack_max_mm"),
        ("tap_spot_dia_mm", 1.3, "under its drill"),
        ("tap_drill_tip_mm", -7.0, "tap_drill_tip_mm"),
        ("tap_tip_below_jaw_top_mm", 13.0, "tap_tip_below_jaw_top_mm"),
        ("peck_3_64_mm", 1.5, "peck_3_64_mm"),
        ("orient_pin_y_mm", 4.445, "orient_pin_y_mm"),
        ("orient_band_mm", 0.2, "orient_band_mm"),
        ("tap_tool_out_min_in", 0.6, "tap_tool_out_min_in"),
        ("tap_beam_station_mm", 6.0, "tap_beam_station_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_a_flange_drill_run_inside_the_jaw_floor_is_refused() -> None:
    # The 120° and 240° holes stand over the jaw tops: a run 3 mm longer past
    # the flange's front face, its tip restated to agree, brings the #51's
    # point inside the shop's jaw-clearance floor over them.
    plan = copy.deepcopy(PLAN)
    p = plan["parameters"]
    p["flange_drill_past_mm"] += 3.0
    p["flange_drill_tip_mm"] -= 3.0
    for op in plan["setups"][2]["operations"]:
        if op.get("tool") == "drill-51":
            op["hole_depth_mm"] += 3.0
    with pytest.raises(ValueError, match="point reaches the jaw tops"):
        _context(plan)


def test_setup_3_grips_the_flange_mandrel_not_the_short_step() -> None:
    # Design F (owner ruling 2026-11-30, #3902) ends the hub at its .150
    # base step: across it the jaws grip under the shop's least, so the vise
    # grips the shop-made mandrel (to make) and the hub sits on its seat.
    f = FEATURES["features"]
    step_out = f["flange_front_face"]["plane"]["value"] - f["front_face"]["plane"]["value"]
    limits = SHOP["limits"]
    assert step_out < limits["vise_grip_min_mm"]
    setup = PLAN["setups"][2]
    p = PLAN["parameters"]
    hold = setup["vise_hold"]
    assert hold["grips"] == "plate"
    assert hold["across_jaws_mm"] == hold["along_jaws_mm"] == "{{process.mandrel_dia_mm}}"
    assert hold["part_height_mm"] == "{{process.mandrel_height_mm}}"
    assert hold["parallel_height_mm"] == "{{process.parallel_height_mm}}"
    grip = p["vise_jaw_height_mm"] - p["parallel_height_mm"]
    assert grip >= limits["vise_grip_min_mm"]
    assert grip >= limits["vise_grip_fraction_min"] * p["mandrel_height_mm"]
    assert hold["overhang_mm"] == [
        pytest.approx((p["mandrel_dia_mm"] - p["vise_jaw_width_mm"]) / 2, abs=1e-3)
    ] * 2
    by_id = {t["id"]: t for t in PLAN["tools"]}
    assert "mandrel" in setup["uses"]
    key = by_id["mandrel"]["ref"]
    assert _statuses()[key] == "to_make"
    record = stock_bom._shop_equipment.load()["fixtures"][key]
    assert record["supply"] == "shop_made"
    # Its clamp screw and washer come from owned packs.
    hardware = stock_bom._shop_equipment.load()["hardware"]
    for owned in (
        "ch-rocker-arm-tl-vn-oblique-bracket-screw",
        "mg-vn-wheel-axle-back-washer",
    ):
        assert hardware[owned]["status"] == "on_hand"
        assert owned in record["purchase"]


def test_a_mandrel_that_lifts_the_jaws_or_the_washer_is_refused() -> None:
    # A shorter body, the jaw tops restated to agree, brings them up to the
    # hub's front face; a longer pilot, its height restated, stands up to
    # the spigot's end, so the washer would bear on the pilot.
    plan = copy.deepcopy(PLAN)
    p = plan["parameters"]
    p["mandrel_body_mm"] -= 1.0
    p["mandrel_height_mm"] -= 1.0
    p["flange_jaw_top_mm"] += 1.0
    with pytest.raises(ValueError, match="jaw tops reach the hub's front face"):
        _context(plan)
    plan = copy.deepcopy(PLAN)
    p = plan["parameters"]
    p["mandrel_pilot_length_mm"] += 1.5
    p["mandrel_height_mm"] += 1.5
    with pytest.raises(ValueError, match="the pilot stands up to the spigot's end"):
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
        _context(_with_cut(PLAN, "flange drill", "cutter_dia_mm", 1.8))
    with pytest.raises(ValueError, match="not its setting's"):
        _context(_with_cut(PLAN, "tap drill", "rpm", 2000))


def test_a_drill_off_its_hole_band_is_refused() -> None:
    shop = copy.deepcopy(SHOP)
    shop["tools"]["drill-3-64"] = {**shop["tools"]["drill-3-64"], "diameter_mm": 1.1}
    with pytest.raises(ValueError, match="outside its hole band"):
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
        # A flange hole drilled off its circle.
        ("flange_drill", "G0 X8.890 Y0.000", "G0 X8.500 Y0.000", "holes"),
        # A flange hole run down past its tip, toward the jaw tops.
        ("flange_drill", "G1 Z-2.435 F{feed}", "G1 Z-3.500 F{feed}", "depth"),
        # The 3/64 stopped short of the bore's axis.
        ("tap_drill", "G1 Z-7.216 F{feed}", "G1 Z-6.000 F{feed}", "holes"),
        # The 3/64 run on toward the bore's far wall.
        ("tap_drill", "G1 Z-7.216 F{feed}", "G1 Z-8.000 F{feed}", "depth"),
        # The set-screw hole moved into the fixed jaw.
        ("tap_drill", "G0 X3.429 Y0.000", "G0 X3.429 Y8.000", "keep_out"),
        # The set-screw hole moved into the flange.
        ("tap_drill", "G0 X3.429 Y0.000", "G0 X1.000 Y0.000", "keep_out"),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(
    ctx, tmp_path, key, old, new, check
) -> None:
    seeded = _seed(ctx, key, old, new)
    _post(seeded, tmp_path)
    assert {finding.check for finding in _findings(seeded, tmp_path)} >= {check}


def test_setup_3_models_the_flange_cantilever() -> None:
    for setup in PLAN["setups"]:
        beam = setup.get("beam")
        if isinstance(beam, dict):
            assert beam.get("hold") != "solid"
    flange = PLAN["setups"][2]
    beam = flange["beam"]
    assert beam["axis"] == "x"
    assert beam["hold"] == "cantilever"
    assert beam["vise_left"] == "other"
    mandrel_r = PLAN["parameters"]["mandrel_dia_mm"] / 2
    assert beam["clamp_mm"] == [0, pytest.approx(mandrel_r)]
    bolt_r = FEATURES["features"]["flange_hole_1"]["bolt_circle_dia_nominal"] / 2
    assert bolt_r > mandrel_r
    cuts = {
        cut["name"]: cut
        for op in flange["operations"]
        for cut in op.get("milling_cuts", ())
    }
    assert cuts["flange drill"]["phase"] == "finish"
    assert all(
        c["stations_mm"] == ["{{cad.flange_hole_1_x_mm}}"] for c in cuts.values()
    )

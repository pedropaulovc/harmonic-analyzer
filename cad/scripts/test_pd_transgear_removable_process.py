"""The removable sprockets' CAM recipe agrees with its model, plan and tooth form.

``cad/process/pd_transgear_removable/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest with no FreeCAD
and no SolidWorks, and refuses any plan number that disagrees with the
model, the shop or the holding. The recipe reads no tooth form: the plan's
gap-pin centres, tooth lands and the recipe's tooth counts and pattern turn
are held here to ``pd_transgear_removable_spec``. Each posted program is
stood in for by the recipe's own section lines under the grbl post's
tool-change block, so every check the recipe declares runs on it, and
seeded faults show each check catches what it guards.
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
import pd_transgear_removable_spec as SPEC

STEM = "pd_transgear_removable"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
SHOP = _process_plans.load_shop()
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4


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
        (out / f"{name}.nc").write_text(
            "\n".join(map(_gcode.to_inches, text)) + "\n", encoding="utf-8"
        )


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def _pin_centre(teeth: int, pin_dia: float) -> float:
    """The centre of a pin of ``pin_dia`` (over the seating curve's) bearing
    on both working curves of one ANSI B29.1 gap, from the wheel's axis."""
    g = SPEC.gap_geometry(teeth)
    radius = pin_dia / 2
    assert radius > g["seat_r"]
    x = g["working_cx"] - math.sqrt((g["working_r"] - radius) ** 2 - g["working_cy"] ** 2)
    # The contact lies on the working arc, between x and y.
    contact = math.atan2(-g["working_cy"], x - g["working_cx"])
    assert g["working_end"] <= contact <= g["seat_start"]
    return x


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {"endmill": 1, "drill-13-32": 2, "spot-1": 3, "drill-40": 4}
    assert [name for name, _ops in RECIPE.PROGRAMS] == [
        "pd-transgear-removable-01-t12-hub",
        "pd-transgear-removable-02-t12-holes",
        "pd-transgear-removable-03-t18-hub",
        "pd-transgear-removable-04-t18-holes",
        "pd-transgear-removable-05-t24-hub",
        "pd-transgear-removable-06-t24-holes",
        "pd-transgear-removable-07-bore-open",
    ]
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)


def test_the_plan_is_an_enrolled_traveler_and_cam_stem() -> None:
    assert PLAN["revision"] != "placeholder"
    assert STEM in _process_plans.enrolled_stems()
    assert STEM in _cam_programs.CAM_STEMS
    # The gap pins are shop-made from the owned 5/32 in O1 rod; the .001 pin
    # set and the finish's ISO VG 32 machine oil are to buy. The bought
    # wheels have no stock record (the stock list reads their SKUs).
    tools = {t["id"]: t for t in PLAN["tools"]}
    statuses = _statuses()
    assert statuses[tools["gap-pins"]["ref"]] == "to_make"
    assert {key for key, status in statuses.items() if status == "to_order"} == {
        "oil-iso-vg32",
        tools["pin-gauges"]["ref"],
    }
    assert "stock_refs" not in PLAN


def test_the_tooth_counts_and_blanks_are_the_specs() -> None:
    assert {name.upper(): teeth for name, teeth in RECIPE.WHEELS} == SPEC.TEETH
    for name in SPEC.BLANK_SKUS.values():
        assert name in PLAN["stock"]
    p = PLAN["parameters"]
    assert p["blank_x_in"] * IN >= SPEC.outside_dia(24)


def test_the_gap_pins_bear_on_the_flanks_and_stand_proud_of_the_tips() -> None:
    # A pin over the seating curve's diameter bears on both working curves
    # of its gap, so it centres itself there; it stands proud of the tooth
    # tips beside it, so the jaws meet the pins and never a tooth.
    p = PLAN["parameters"]
    pin = p["gap_pin_dia_mm"]
    assert pin == SHOP["tools"]["pd-transgear-removable-gap-pins"]["diameter_mm"]
    for name, teeth in RECIPE.WHEELS:
        centre = _pin_centre(teeth, pin)
        assert p[f"{name}_pin_centre_mm"] == pytest.approx(centre, abs=1e-3)
        assert p[f"{name}_over_pins_mm"] == pytest.approx(2 * centre + pin, abs=1e-3)
        jaw = centre + pin / 2
        g = SPEC.gap_geometry(teeth)
        # The tips either side of the gap, measured toward the jaw.
        tip_reach = g["ra"] * math.cos(g["corner_angle"])
        assert jaw - tip_reach > 0.75  # mm of air between a jaw and a tooth


def test_z0_is_probed_on_a_tooths_flat_land() -> None:
    # Between the tooth's root and its side chamfer, on the tooth nearest
    # +X once the pattern is turned to the gap pins.
    p = PLAN["parameters"]
    ball = SHOP["tools"]["touch-probe-3d"]["diameter_mm"]
    for name, teeth in RECIPE.WHEELS:
        x, y = p[f"{name}_land_x_in"] * IN, p[f"{name}_land_y_in"] * IN
        radius = math.hypot(x, y)
        inner = SPEC.bottom_dia(teeth) / 2
        outer = SPEC.outside_dia(teeth) / 2 - SPEC.CHAMFER_RADIAL
        assert inner + 0.4 < radius < outer - 0.4
        # On a tooth's centreline: a tooth every pitch from the turned +X.
        pitch = 2 * math.pi / teeth
        phase = (math.atan2(y, x) - RECIPE.pattern_turn(teeth)) / pitch
        assert phase == pytest.approx(round(phase), abs=2e-3)
        # The ball clears the hub beside it.
        assert radius - ball / 2 > p[f"{name}_hub_dia_mm"] / 2 + 1.0


def test_the_holes_stand_to_the_teeth_as_drawn(ctx) -> None:
    # The model: a tooth on +X, the pin holes on +/-Y. Turned so a gap lies
    # on the work's +Y (pin B), the holes lie on the model Y axis's image.
    for name, teeth in RECIPE.WHEELS:
        turn = RECIPE.pattern_turn(teeth)
        gap = math.pi / 2 - turn  # the model angle on the work's +Y
        k = (gap - math.pi / teeth) / (2 * math.pi / teeth)
        assert k == pytest.approx(round(k), abs=1e-9)
        assert 0 <= -turn < 2 * math.pi / teeth
        (ax, ay), (bx, by) = ctx["wheels"][name]["holes"]
        assert (ax, ay) == pytest.approx((-bx, -by))
        assert math.hypot(ax, ay) == pytest.approx(7.0, abs=2e-3)
        assert math.atan2(ay, ax) == pytest.approx(math.pi / 2 + turn, abs=1e-3)
    # T18's holes lie on the gap pins' line; T12's and T24's on two teeth.
    assert ctx["wheels"]["t18"]["holes"][0] == pytest.approx([0.0, 7.0])


def test_the_hub_circles_stay_inside_the_gap_pins_and_reach_the_bore(ctx) -> None:
    p = PLAN["parameters"]
    cutter_r = SHOP["tools"]["endmill-carbide-3fl-1-4"]["diameter_mm"] / 2
    for name, _teeth in RECIPE.WHEELS:
        wheel = ctx["wheels"][name]
        pin_inner = p[f"{name}_pin_centre_mm"] - p["gap_pin_dia_mm"] / 2
        assert wheel["radii"][0] + cutter_r <= pin_inner - p["pin_clear_mm"] + 2e-3
        assert wheel["radii"][-1] - cutter_r < p[f"{name}_bore_mm"] / 2
        assert wheel["radii"][0] + cutter_r > p[f"{name}_hub_dia_mm"] / 2
        steps = [a - b for a, b in zip(wheel["radii"], wheel["radii"][1:])]
        assert all(step == pytest.approx(p["hub_step_mm"], abs=2e-3) for step in steps)
        assert wheel["levels"][-1] == 0.0
        assert wheel["levels"][0] < p[f"{name}_hub_height_mm"] + p["hub_top_allow_in"] * IN
        drops = [a - b for a, b in zip(wheel["levels"], wheel["levels"][1:])]
        assert max(drops) <= p["hub_level_max_in"] * IN + 2e-3


def test_the_bore_is_drilled_inside_its_band_and_the_bands_hold_the_web() -> None:
    p = PLAN["parameters"]
    lo, hi = FEATURES["features"]["bore"]["dia"]
    # The drawing's 13/32 DRILL THRU: the drill sizes the bore, the mill
    # leaves it 1/64 to take.
    assert lo <= 13 / 32 * IN <= hi
    assert p["bore_mill_mm"] == pytest.approx(25 / 64 * IN, abs=1e-6)
    assert lo < p["bore_open_dia_mm"] < hi
    # Drawing note 4: the web left at the bore's and a hole's largest size
    # and the offset's low limit, as the sheet states it.
    hole = FEATURES["features"]["pin_hole_a"]
    web = hole["offset"][0] - hi / 2 - hole["dia"][1] / 2
    assert web / IN == pytest.approx(0.0187, abs=5e-5)
    assert ".0187" in _process_plans.plan_path(STEM).read_text(encoding="utf-8")


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("jaw_over_plate_mm", 2.0, "jaw_over_plate_mm"),
        ("parallel_stack_mm", 38.1, "jaw_over_plate_mm"),
        ("gap_pin_dia_mm", 3.175, "gap_pin_dia_mm"),
        ("gap_pin_over_plate_in", 0.5, "gap_pin_over_plate_in"),
        ("pin_touch_z_in", 0.06, "pin_touch_z_in"),
        ("t12_over_pins_mm", 30.5, "t12_over_pins_mm"),
        ("bore_floor_mm", -2.8, "bore_floor_mm"),
        ("drill_tip_mm", -3.5, "drill_tip_mm"),
        ("spot_dia_mm", 2.6, "under the drill"),
        ("bore_drill_allow_mm", 1.0, "bore_mill_mm"),
        ("bore_open_dia_mm", 10.5, "bore's band"),
        ("bore_rough_mm", 2.1, "roughing circle"),
        ("bore_drill_tip_mm", -5.0, "bore_drill_tip_mm"),
        ("bore_drill_out_min_in", 0.5, "bore_drill_out_min_in"),
        ("hub_first_woc_mm", 3.0, "hub_first_woc_mm"),
        ("hub_level_mm", 1.2, "hub_level_mm"),
        ("endmill_out_min_in", 0.4, "endmill_out_min_in"),
        ("drill_out_min_in", 0.5, "drill_out_min_in"),
        ("endmill_feed_per_min_mm", 300.0, "endmill_feed_per_min_mm"),
        ("bore_plunge_feed_mm", 400.0, "bore_plunge_feed_mm"),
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
        # A hub circle run clockwise: climb round the hub.
        (
            "t24_hub",
            "G3 X-18.940 Y0.000 I-18.940 J0.000 F{feed}",
            "G2 X-18.940 Y0.000 I-18.940 J0.000 F{feed}",
            "cut",
        ),
        # The T12 hub entered over gap pin B instead of beside the hub.
        ("t12_hub", "G0 X12.383 Y0.000", "G0 X0.000 Y12.000", "keep_out"),
        # A hub level rapided down beside the hub.
        ("t18_hub", "G1 Z9.144 F{feed}", "G0 Z9.144", "rapid"),
        # The bore's finish circle stopped short of its floor.
        ("t18_bore", "G1 Z-3.308 F{plunge}", "G1 Z-2.000 F{plunge}", "bounds"),
        # The 13/32 drill stopped with its lips inside the plate.
        ("t24_bore_drill", "G1 Z-6.408 F{feed}", "G1 Z-3.000 F{feed}", "holes"),
        # A pin hole drilled off the drawn pattern's line.
        ("t24_drill", "G0 X0.914 Y6.940", "G0 X0.000 Y7.000", "holes"),
        # A pin hole's #40 stopped inside the plate.
        ("t12_drill", "G1 Z-4.056 F{feed}", "G1 Z-2.000 F{feed}", "holes"),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, key, old, new, check
) -> None:
    seeded = _seed(ctx, key, old, new)
    _post(seeded, tmp_path)
    assert {finding.check for finding in _findings(seeded, tmp_path)} >= {check}


def test_the_route_is_one_mill_setup_and_the_bench() -> None:
    assert [s["machine_kind"] for s in PLAN["setups"]] == ["other", "other"]
    mill, bench = PLAN["setups"]
    assert mill["machine_ref"] == "pm-30mv"
    tools = [op.get("tool") for op in mill["operations"] if op.get("tool")]
    # The hub and the bore with the end mill, then the 13/32 drill in the
    # milled bore (never in the supplied one), then the spot and the #40.
    assert tools == ["endmill", "endmill", "drill-13-32", "spot-1", "drill-40"]
    read = next(op for op in bench["operations"] if op.get("tool") == "pin-gauges")
    assert {check["gauge"] for check in read["gauge_checks"]} == {"micrometers", "pin-gauges"}
    hold = mill["vise_hold"]
    p = PLAN["parameters"]
    assert hold["parallel_height_mm"] == "{{process.parallel_stack_mm}}"
    assert p["vise_jaw_height_mm"] == SHOP["workholding"]["vise-pm-6"]["jaw_height_mm"]
    assert p["vise_jaw_width_mm"] == SHOP["workholding"]["vise-pm-6"]["jaw_width_mm"]

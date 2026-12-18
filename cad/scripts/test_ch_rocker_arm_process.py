"""The rocker arm's traveler and CAM recipe agree with its model, its members
and its plan.

``cad/process/ch_rocker_arm/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features
the arm's export binds) with no FreeCAD and no SolidWorks, and refuses any
plan number that disagrees with the model, the shop or the holding. The
posted programs are stood in for by the recipe's own section lines under the
grbl post's tool-change block, so every check the recipe declares runs on
them, and seeded faults show each check catches what it guards. The plan's
members are the hub and strap travelers' products: the hub's land window and
supply length are theirs, and the bond moved here from the hub traveler.
"""

from __future__ import annotations

import copy
import itertools
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import _shop_equipment
import cam_nc
import ch_rocker_arm_spec
import ch_rocker_hub_fit
import ch_rocker_hub_land
import ch_rocker_hub_spec
import export_features

STEM = "ch_rocker_arm"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
HUB_PLAN = tomllib.loads(
    _process_plans.plan_path("ch_rocker_hub").read_text(encoding="utf-8")
)
SHOP = _process_plans.load_shop()
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4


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


def test_the_plan_is_an_enrolled_joined_hub_traveler_and_cam_stem() -> None:
    assert PLAN["revision"] != "placeholder"
    assert STEM in _process_plans.enrolled_stems()
    assert STEM in _cam_programs.CAM_STEMS
    assert PLAN["cad"]["adapter"] == "joined_hub"
    assert FEATURES["construction"] == "built_up_permitted"


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {"em-half": 1, "drill-f": 2, "spot": 3, "drill-47": 4}
    assert RECIPE.LOAD_FIRST_TOOL == (
        "ch-rocker-arm-01-first-end",
        "ch-rocker-arm-02-second-end-holes",
        "ch-rocker-arm-03-ref-holes",
    )


def test_the_members_are_the_hub_and_strap_travelers_products() -> None:
    p = PLAN["parameters"]
    # LAND_WINDOW is the land's deviation from the strap hole's reamer.
    hole = SHOP["tools"]["reamer-4000"]["diameter_mm"]
    land = (p["hub_land_min_in"] * IN - hole, p["hub_land_max_in"] * IN - hole)
    assert land == pytest.approx(ch_rocker_hub_land.LAND_WINDOW, abs=1e-6)
    assert (p["hub_land_min_in"], p["hub_land_max_in"]) == (
        HUB_PLAN["parameters"]["land_min_in"],
        HUB_PLAN["parameters"]["land_max_in"],
    )
    assert p["hub_supply_length_min_in"] * IN == pytest.approx(
        ch_rocker_hub_spec.SUPPLY_LENGTH_MIN
    )


def test_the_first_arm_checks_hold_the_drawings_position_zones() -> None:
    p = PLAN["parameters"]
    assert p["hub_pilot_bore_in"] * IN == pytest.approx(
        SHOP["tools"]["drill-d"]["diameter_mm"], abs=0.01
    )
    zones = ch_rocker_arm_spec.GEOMETRIC_TOLERANCES_IN
    # The bore's radial offset from the hub's outside, read on the mm DRO,
    # at most half the hub OD's position zone.
    half_zone_mm = float(zones["hub OD position to bore"]) / 2 * IN
    assert p["bore_offset_max_mm"] <= half_zone_mm
    assert p["bore_offset_max_mm"] > half_zone_mm - 0.01
    probe = _shop_equipment.load()["cnc"]["touch-probe"]
    assert p["probe_radius_mm"] == pytest.approx(probe["effective_tip_dia_mm"] / 2)
    bore = FEATURES["features"]["pivot_bore"]["dia"]
    assert [p["bore_dro_min_mm"], p["bore_dro_max_mm"]] == pytest.approx(bore)
    # The strap's mid-plane from end G: the hub's half within its zone.
    half = ch_rocker_arm_spec.HUB_LENGTH / 2 / IN
    zone = float(zones["strap position to hub"])
    assert p["strap_mid_min_in"] == pytest.approx(half - zone / 2, abs=5e-4)
    assert p["strap_mid_max_in"] == pytest.approx(half + zone / 2, abs=5e-4)


def test_the_bonded_pair_is_accepted_at_its_dry_fit_before_any_cut() -> None:
    p = PLAN["parameters"]
    clearance = (p["bond_clearance_min_in"] * IN, p["bond_clearance_max_in"] * IN)
    assert clearance == pytest.approx(ch_rocker_hub_fit.BOND_CLEARANCE, abs=1e-6)
    # The bond is this traveler's, on the bond saddles, before the mill loads
    # the joint; the hub traveler holds no bond.
    assert "saddles" not in {t["id"] for t in HUB_PLAN["tools"]}
    setups = PLAN["setups"]
    bond = next(
        i
        for i, setup in enumerate(setups)
        if any(op.get("tool") == "saddles" for op in setup["operations"])
    )
    # The saddles are made first (Setup 1, the only spindle work before the
    # bond), and no arm setup on the mill comes before the bond.
    makes = next(
        i
        for i, setup in enumerate(setups)
        if any(op.get("tool") == "em-half-hss" for op in setup["operations"])
    )
    assert makes < bond
    assert bond < min(
        i for i, setup in enumerate(setups) if "machine_ref" in setup and i != makes
    )
    # The dry fit reads the drawing's clearance; the conditional op after it
    # carries its stop.
    ops = setups[bond]["operations"]
    dry = next(
        i
        for i, op in enumerate(ops)
        if "{{process.bond_clearance_min_in" in op.get("inspection", "")
        and "{{process.bond_clearance_max_in" in op["inspection"]
    )
    remedy = ops[dry + 1]["instruction"]
    assert remedy.startswith("If the dry fit")
    assert "never bond a pair that failed the dry fit" in remedy


def test_a_bond_saddle_holds_every_hub_within_the_bonds_offset() -> None:
    p = PLAN["parameters"]
    t = ch_rocker_arm_spec.ARM_THICKNESS / IN
    low = (p["hub_supply_length_min_in"] - t) / 2
    high = (p["hub_supply_length_max_in"] - t) / 2
    depths = [p[f"saddle_depth_{k}_mm"] / IN for k in (1, 2, 3)]
    tol, pick = p["saddle_depth_tol_in"], p["saddle_pick_in"]
    # Every H in the supply band has a saddle within the pick, whatever
    # depth in its band each saddle was made to.
    worst = max(
        min(abs(depth - (low + (high - low) * i / 1000)) for depth in made)
        for made in itertools.product(*((d - tol, d + tol) for d in depths))
        for i in range(1001)
    )
    assert worst <= pick + 1e-9
    # The pick and the paper under the hub stay inside the offset the facing
    # depth (cam.py's face_depth_max_mm) is sized for.
    assert pick + p["bond_paper_in"] <= p["bond_offset_max_in"] + 1e-9
    # One rough level over the shallowest floor, then each floor: the slot
    # cuts state the rough level and the deepest finish.
    assert 0 < p["saddle_rough_mm"] < min(depths) * IN
    assert p["saddle_finish_max_mm"] == pytest.approx(
        max(depths) * IN - p["saddle_rough_mm"]
    )
    assert p["saddle_floor_min_mm"] == pytest.approx(
        p["saddle_height_mm"] - max(depths) * IN
    )
    cuts = {
        cut["name"]: cut
        for setup in PLAN["setups"]
        for op in setup["operations"]
        for cut in op.get("milling_cuts", ())
    }
    assert cuts["saddle slot"]["axial_doc_mm"] == "{{process.saddle_rough_mm}}"
    assert cuts["saddle floor"]["axial_doc_mm"] == "{{process.saddle_finish_max_mm}}"
    # The cutter at the deepest floor clears the vise's jaw tops.
    jaw = SHOP["workholding"]["vise-pm-6"]["jaw_height_mm"]
    jaw_top_below_top = p["saddle_parallel_height_mm"] + p["saddle_height_mm"] - jaw
    assert jaw_top_below_top - max(depths) * IN >= 2.0


def test_every_spindle_speed_rests_on_a_stop_or_the_face_setting() -> None:
    machines = (
        _process_plans.PROCESS_ROOT.parent
        / "config"
        / "shop-equipment"
        / "machines.toml"
    )
    step = tomllib.loads(machines.read_text(encoding="utf-8"))["machines"]["pm-30mv"][
        "spindle_speed_step_rpm"
    ]
    for setup in PLAN["setups"]:
        for op in setup.get("operations", ()):
            if "rpm" in op:
                stops = op["rpm"] / step
                assert stops == pytest.approx(round(stops), abs=0.01), op["rpm"]
            if op.get("settings"):
                assert op["settings"] == "endmill-ferrous-1-2-var-4fl-1018-cf-haas"


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {
        "ch-rocker-arm-01-first-end",
        "ch-rocker-arm-02-second-end-holes",
        "ch-rocker-arm-03-ref-holes",
    }


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("face_pass_y_mm", 5.5, "face_pass_y_mm"),
        ("face_pass_x_mm", 10.0, "face_pass_x_mm"),
        ("face_woc_mm", 7.0, "face_woc_mm"),
        ("strap_tip_x_mm", 140.0, "strap_tip_x_mm"),
        ("strap_depth_mm", 15.0, "strap_depth_mm"),
        ("block_inner_x_mm", 5.0, "clear the gap blocks"),
        ("block_outer_x_mm", 80.0, "3 in long"),
        ("ref_block_inner_x_mm", 25.0, "3 in long"),
        ("ref_block_outer_x_mm", 100.0, "3 in long"),
        ("ref_clamp_x_mm", 25.0, "widened gap blocks"),
        ("tip_block_x_mm", 133.5, "reaches the tip block"),
        ("tip_block_x_mm", 130.0, "between the right block"),
        ("traverse_z_mm", 30.0, "above the clamps"),
        ("bore_tip_z_mm", -6.0, "bore_tip_z_mm"),
        ("bore_drill_past_mm", 2.0, "bore_tip_z_mm"),
        ("rod_tip_z_mm", -3.0, "rod_tip_z_mm"),
        ("spot_dia_mm", 2.1, "under the #47"),
        ("hub_land_max_in", 0.4110, "hub band"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_a_cut_diameter_off_its_shop_tool_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    for setup in plan["setups"]:
        for op in setup.get("operations", ()):
            for milling in op.get("milling_cuts", ()):
                if milling["name"] == "rod drill":
                    milling["cutter_dia_mm"] = 2.1
    with pytest.raises(ValueError, match="not its tool's"):
        _context(plan)


def test_a_beam_span_off_the_hold_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    plan["setups"][3]["beam"]["supports_mm"] = [-12.7, 12.7]
    with pytest.raises(ValueError, match="beam supports"):
        _context(plan)


@pytest.mark.parametrize(
    ("ref", "dia", "detail"),
    [
        ("jig-drill-f", 6.35, "outside the bore band"),
        ("drill-47", 2.2, "outside the hole band"),
    ],
)
def test_a_drill_off_its_band_is_refused(ref, dia, detail) -> None:
    shop = copy.deepcopy(SHOP)
    shop["tools"][ref] = {**shop["tools"][ref], "diameter_mm": dia}
    with pytest.raises(ValueError, match=detail):
        _context(shop=shop)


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
        # The end faced below its height (into the strap's share of the length).
        ("face_first", "G1 Z2.286 F{feed}", "G1 Z2.000 F{feed}", "depth"),
        # Both passes on one side: the far half of the end left standing.
        ("face_second", "G1 Y-5.071", "G1 Y5.071", "face"),
        # The F drill stopped inside the hub.
        ("bore", "G1 Z-7.236 F{feed}", "G1 Z-4.000 F{feed}", "holes"),
        # The #47 off its BASIC place.
        ("rod_drill", "G0 X133.067 Y8.456", "G0 X130.000 Y8.456", "holes"),
        # The #47 moved onto the tip block.
        ("rod_drill", "G0 X133.067 Y8.456", "G0 X137.000 Y8.456", "keep_out"),
        # A low reference hole moved onto the widened gap block.
        ("ref_drill", "G0 X25.400 Y-2.794", "G0 X33.000 Y-2.794", "keep_out"),
        # A traverse to the #47 across the right clamp under its top (the
        # section's first X Y move runs at the tool-change height, so the
        # seed starts over X40 and crosses at Z20).
        ("rod_spot", "G0 Z45.000", "G0 Z20.000\nG0 X40.000 Y8.456", "keep_out"),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(
    ctx, tmp_path, key, old, new, check
) -> None:
    seeded = _seed(ctx, key, old, new)
    _post(seeded, tmp_path)
    assert {finding.check for finding in _findings(seeded, tmp_path)} >= {check}

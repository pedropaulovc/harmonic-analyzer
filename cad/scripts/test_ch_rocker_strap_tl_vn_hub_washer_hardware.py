"""Offline contracts for the MHA-CH-13-TL-VN-52 hub washer (McMaster 96659A104).

Owner ruling 2026-11-23 replaced the turned MHA-CH-13-TL-03 with an owned
#10 SAE washer; owner ruling 2026-12-11 dropped measurement/selection because
an unselected ASME B18.21.1 washer clears the programmed outline cutter by
0.367 mm >= 0.22 mm (with TL-01's hub hole at .XXX ±.005, FIR runout
eccentricity and fence-direction bottom-arc geometry). These checks pin the
unselected limits to the strap plan's hub keep-out and the mirrors to their
authorities.
"""

from __future__ import annotations

import math
import tomllib
from pathlib import Path

import pytest

import _config
import _shop_equipment
import _mcmaster_91255a267 as screw
import build_ch_rocker_strap_tl_vn_hub_washer as part
import ch_rocker_hub_land
import ch_rocker_strap_spec as strap
import ch_rocker_strap_tl_sub_plate_spec as plate
import ch_rocker_strap_tl_vn_hub_washer_spec as spec
import hardware_schedule
from _drawing_registry import DRAWINGS_BY_NAME
from _fastener_catalog import FASTENERS
from _mcmaster_96659a104 import DIMS
from _stock_recipe import recipe_declaration
from diagnostics import diag_build_96659A104 as recipe

STEM = "ch-rocker-strap-tl-vn-hub-washer"
IN = 25.4
SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parents[1]
PLAN = ROOT / "cad" / "process" / "ch_rocker_strap" / "plan.toml"


def _plan() -> dict:
    return tomllib.loads(PLAN.read_text(encoding="utf-8"))["parameters"]


def _shop_record() -> dict:
    return _shop_equipment.load()["fixtures"]["strap-hub-washer"]


def test_catalogue_row_is_the_registered_mcmaster_washer() -> None:
    row = _config.parts(STEM)
    stock = FASTENERS[STEM]
    assert part.SPEC is stock and part.PART_NAME == STEM == spec.PART_NAME
    assert stock.skus == tuple(row["supplier_skus"]) == (spec.SKU,) == ("96659A104",)
    assert stock.supplier == row["supplier"] == "McMaster-Carr"
    assert stock.stock_name == row["stock_name"]
    assert stock.material == row["material"]
    assert row["number"] == spec.PART_NUMBER == "MHA-CH-13-TL-VN-52"
    assert row["process"] == "purchased"
    assert int(row["quantity"]) == spec.QUANTITY == 1
    metadata = recipe_declaration(spec.SKU, recipe.build_96659A104)
    assert metadata.module == recipe.__name__
    assert metadata.threaded is False


def test_the_made_washer_is_gone_without_an_alias() -> None:
    """Owner ruling 2026-11-23: "The made washer, its drawing and its lathe
    traveler are deleted." """
    old = "ch_rocker_strap_tl_hub_washer"
    assert not list(SCRIPTS.glob(f"*{old}*"))
    assert not (ROOT / "cad" / "process" / old).exists()
    assert not (
        ROOT / "cad" / "config" / "parts" / f"{old.replace('_', '-')}.yaml"
    ).exists()
    assert old not in DRAWINGS_BY_NAME
    assert old.replace("_", "-") not in FASTENERS


def test_modelled_washer_is_the_catalogue_nominal() -> None:
    assert spec.OUTER_DIA == pytest.approx(0.500 * IN)
    assert spec.BORE_DIA == pytest.approx(0.219 * IN)
    assert spec.THICKNESS_MIN == pytest.approx(0.036 * IN)
    assert spec.THICKNESS_MAX == pytest.approx(0.065 * IN)
    assert spec.THICKNESS_MIN < spec.THICKNESS < spec.THICKNESS_MAX
    assert spec.washer_volume() == pytest.approx(
        math.pi / 4 * (DIMS.od**2 - DIMS.id**2) * DIMS.thickness
    )


def test_unselected_asme_limits_pass_the_screw() -> None:
    """Owner ruling 2026-12-11: standard unselected ASME B18.21.1 #10 SAE washer."""
    assert (spec.OD_MIN, spec.OD_MAX) == pytest.approx((0.495 * IN, 0.515 * IN))
    assert (spec.BORE_MIN, spec.BORE_MAX) == pytest.approx((0.214 * IN, 0.227 * IN))
    assert spec.BORE_MIN > screw.MAJOR_DIA


def test_mirrors_agree_with_their_authorities() -> None:
    plan = _plan()
    assert spec.PLAN_FLANGE_DIA == plan["bushing_flange_dia_mm"]
    assert spec.PLAN_CLEARANCE == plan["bushing_clearance_mm"]
    assert spec.PLAN_STACK_HEIGHT == plan["bushing_stack_height_mm"]
    assert spec.STRAP_HOLE_DIA_MAX == pytest.approx(
        strap.HOLE_DIA + ch_rocker_hub_land.STRAP_HOLE_PROVEN[0]
    )
    assert spec.PROGRAM_CUTTER_EDGE_MIN == pytest.approx(strap.BOTTOM_EDGE_BELOW_PIVOT)
    assert spec.BOTTOM_ARC_RADIUS == pytest.approx(strap.R_BOTTOM)
    assert spec.HUB_LOCATION_TOL == plate.HUB_LOCATION_TOL
    assert part.SKU == spec.SKU
    assert "washer_od_max_mm" not in plan
    assert "washer_bore_no_go_mm" not in plan
    record = _shop_record()
    assert "select_od_max_mm" not in record
    assert "select_bore_max_mm" not in record


def test_unselected_washer_clears_the_programmed_outline_cutter() -> None:
    """An unselected ASME B18.21.1 washer centred on the screw stays inside the
    plan's flange keep-out at .XXX (±.005) — and would break it at .XX (±.010)
    — and even pushed fully aside clears the programmed 7.746 mm finish cutter
    by 0.367 mm (.0145 in), over the owner's 0.22 mm floor."""
    play = (0.227 - 0.1840) / 2.0 * IN
    ecc = 0.013 / 2.0 * IN
    hub_tol = 0.005 * IN
    arc_offset = spec.BOTTOM_ARC_RADIUS - spec.PROGRAM_CUTTER_EDGE_MIN
    toward_cutter = math.hypot(arc_offset + hub_tol, hub_tol) - arc_offset
    assert spec.RADIAL_PLAY_MAX == pytest.approx(play)
    assert spec.ECCENTRICITY_MAX == pytest.approx(ecc)
    assert spec.SCREW_AXIS_ERROR_MAX == pytest.approx(hub_tol * math.sqrt(2.0))
    assert spec.SCREW_TOWARD_CUTTER_MAX == pytest.approx(toward_cutter)
    reach_c = 0.515 / 2.0 * IN + ecc + hub_tol * math.sqrt(2.0)
    assert spec.REACH_CENTRED_MAX == pytest.approx(reach_c)
    assert spec.REACH_CENTRED_MAX <= spec.PLAN_FLANGE_DIA / 2.0
    # Counterfactual: at .XX (±.010) a centred washer breaks the plan's keep-out.
    reach_c_xx = 0.515 / 2.0 * IN + ecc + 0.010 * IN * math.sqrt(2.0)
    assert reach_c_xx > spec.PLAN_FLANGE_DIA / 2.0
    reach_max = 0.515 / 2.0 * IN + ecc + toward_cutter + play
    assert spec.REACH_MAX == pytest.approx(reach_max)
    assert spec.WORST_CLEARANCE == pytest.approx(spec.PROGRAM_CUTTER_EDGE_MIN - spec.REACH_MAX)
    assert spec.WORST_CLEARANCE == pytest.approx(0.3673, abs=1e-3)
    assert spec.WORST_CLEARANCE >= spec.ACCEPTED_WORST_CLEARANCE
    text = PLAN.read_text(encoding="utf-8")
    assert "centred on the hub hole: its rim even all round the hole" in text
    assert "watch the first level pass outside the washer" in text


def test_the_washer_covers_the_hub_hole_with_slop_counted() -> None:
    assert spec.BEARING_LAND_CENTRED_MIN == pytest.approx((0.495 - 0.4010) / 2.0 * IN)
    assert spec.BEARING_LAND_CENTRED_MIN > 1.0
    assert spec.BEARING_LAND_MIN == pytest.approx(
        spec.BEARING_LAND_CENTRED_MIN
        - spec.RADIAL_PLAY_MAX
        - spec.ECCENTRICITY_MAX
        - spec.SCREW_AXIS_ERROR_MAX
    )
    assert 0.0 < spec.BEARING_LAND_MIN < spec.BEARING_LAND_CENTRED_MIN
    assert spec.HEAD_LAND_MIN > 0.5


def test_stack_stays_under_the_plans_hub_stack_height() -> None:
    assert spec.STACK_HEIGHT_MAX == pytest.approx((0.065 + 0.101) * IN)
    assert spec.STACK_HEIGHT_MAX <= _plan()["bushing_stack_height_mm"]


def test_stock_build_turns_the_recipe_axis_onto_part_z(monkeypatch) -> None:
    seen: dict = {}
    monkeypatch.setattr(part, "build_stock_fastener", lambda _a, **kw: seen.update(kw))
    part.build(None)
    (component,) = seen["components"]
    assert component.sku == spec.SKU
    assert component.author is recipe.build_96659A104
    assert component.transform.rotation_radians == pytest.approx(
        (math.pi / 2.0, 0.0, 0.0)
    )
    assert seen["material"] == part.SPEC.material
    assert seen["screw_axis_planes"] == ("Top Plane", "Right Plane")


def test_tier_one_schedule_row_and_no_sheet() -> None:
    # Standard hardware is its HARDWARE.md row, not a sheet (owner, #2886).
    row = hardware_schedule.SCHEDULE[STEM]
    assert row["standard"] == "ASME B18.21.1"
    assert row["designation"].startswith("#10 SAE plain washer")
    assert hardware_schedule.envelope_mm(row["envelope"]["OD"]) == pytest.approx(
        DIMS.od_max
    )
    assert hardware_schedule.envelope_mm(row["envelope"]["T"]) == pytest.approx(
        DIMS.thickness_max
    )
    assert all(
        sheet.part != STEM.replace("-", "_") for sheet in DRAWINGS_BY_NAME.values()
    )
    assert not (SCRIPTS / "draw_ch_rocker_strap_tl_vn_hub_washer.py").exists()

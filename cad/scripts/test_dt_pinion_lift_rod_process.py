"""The pinion lift rod's crown check and flat stations hold the drawing.

The drawing prints the far crown SR.19 at .XX (R.18-.20) and stations the
set-screw flats from its root. ``cad/process/dt_pinion_lift_rod/cam.py``
recomputes the radii the traveler's feeler check under the 3/16 leaf passes
and refuses any outside the drawing's band, refuses a crown height band whose
per-bar window the height gauge could tell apart, and refuses a program whose
flats, cut from the apex, would leave their root bands for some crown in it.
Its ``context`` runs here on the drawing's requirement manifest with no
FreeCAD and no SolidWorks.
"""

from __future__ import annotations

import copy
import tomllib

import pytest

import _cam_programs
import _process_plans
import export_features

STEM = "dt_pinion_lift_rod"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
SHOP = _process_plans.load_shop()
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict = PLAN, features: dict = FEATURES) -> dict:
    return RECIPE.context(features, plan, SHOP, "rod.step")


def test_context_accepts_the_plan() -> None:
    assert _context()["numbers"] == {"em-eighth": 1}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("crown_feeler_r_min_in", 0.1800, "crown_feeler_r_min_in"),
        ("crown_feeler_r_max_in", 0.2000, "crown_feeler_r_max_in"),
        ("crown_height_shift_in", 0.0003, "crown_height_shift_in"),
    ],
)
def test_a_feeler_radius_off_the_recipes_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_a_feeler_that_passes_a_radius_outside_the_band_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    p = plan["parameters"]
    # A .004 leaf at the middle passes up to about R.2006 on the Ø.2492 bar,
    # past R.20; the plan states that radius, so only the band check refuses.
    p["crown_feeler_middle_in"] = 0.004
    p["crown_feeler_r_max_in"] = 0.2006
    with pytest.raises(ValueError, match="outside the drawing"):
        _context(plan)


def test_a_height_gauge_fine_enough_to_read_one_bars_window_is_refused() -> None:
    # A .0005 graduation reads the .0004 window shift: the band must then be the bar's own.
    shop = copy.deepcopy(SHOP)
    shop["gauges"]["height-gauge"]["resolution_mm"] = 0.0005 * 25.4
    with pytest.raises(ValueError, match="half the height gauge's resolution"):
        RECIPE.context(FEATURES, PLAN, shop, "rod.step")


def test_a_feeler_too_thick_for_any_crown_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["crown_feeler_end_in"] = 0.2
    with pytest.raises(ValueError, match="no root in the radius bracket"):
        _context(plan)


def test_a_flat_station_band_the_crown_spread_breaks_is_refused() -> None:
    features = copy.deepcopy(FEATURES)
    low, high = features["features"]["flat_back"]["station"]
    # Narrowed below the crown heights' .0066 in spread.
    middle = (low + high) / 2
    features["features"]["flat_back"]["station"] = [middle - 0.05, middle + 0.05]
    with pytest.raises(ValueError, match="flat_back: cut"):
        _context(features=features)

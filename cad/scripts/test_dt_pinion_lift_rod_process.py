"""The pinion lift rod's apex-read windows hold the drawing's root bands.

The drawing stations the 8.15 body and both set-screw flats from the far
crown's root; the traveler reads them from the crown's apex. The crown check
passes any radius in the drawing's R.18-.20, so ``cad/process/dt_pinion_lift_rod/cam.py``
recomputes each apex window over every crown height that band allows on the
ground bar and refuses a plan window that would pass a part out of the
drawing. Its ``context`` runs here on the drawing's requirement manifest with
no FreeCAD and no SolidWorks.
"""

from __future__ import annotations

import copy
import math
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
IN = 25.4


def _context(plan: dict = PLAN) -> dict:
    return RECIPE.context(FEATURES, plan, SHOP, "rod.step")


def test_context_accepts_the_plan() -> None:
    assert _context()["numbers"] == {"em-eighth": 1}


@pytest.mark.parametrize(
    ("window", "feature", "band_key"),
    [
        ("apex_length", "far_end", "body_length"),
        ("flat_back_apex", "flat_back", "station"),
        ("flat_front_apex", "flat_front", "station"),
    ],
)
def test_every_apex_reading_in_its_window_holds_the_root_band(
    window, feature, band_key
) -> None:
    """A reading anywhere in the printed window, less any crown height the
    R.18-.20 check and the ground bar allow, lands in the drawing's band."""
    p = PLAN["parameters"]
    f = FEATURES["features"]
    low, high = (x / IN for x in f[feature][band_key])
    radii = [r / IN for r in f["far_end"]["radius"]]
    halves = [d / IN / 2 for d in f["outer"]["dia"]]
    heights = [r - math.sqrt(r * r - h * h) for r in radii for h in halves]
    for reading in (p[f"{window}_min_in"], p[f"{window}_max_in"]):
        for height in heights:
            assert low - 1e-9 <= reading - height <= high + 1e-9


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("apex_length_min_in", 8.188, "apex_length_min_in"),
        ("apex_length_max_in", 8.207, "apex_length_max_in"),
        ("apex_length_in", 8.198, "window's middle"),
        ("apex_length_min_mm", 207.975, "apex_length_min_mm"),
        ("flat_back_apex_max_in", 0.5777, "flat_back_apex_max_in"),
        ("flat_front_apex_min_in", 6.968, "flat_front_apex_min_in"),
        ("crown_height_min_in", 0.0477, "crown_height_min_in"),
    ],
)
def test_a_window_off_the_crown_band_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)

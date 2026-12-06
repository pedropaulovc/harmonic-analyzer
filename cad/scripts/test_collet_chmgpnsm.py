"""The CH and MG rod regrips in the ER-40 collet chuck name collets that hold
them, on a grip the collet holds true.

Owner ruling 2026-12-05 (audit Q-T2): a round regrip goes in the lathe's
ER-40 collet chuck (fixtures.collet-chuck-er40-d1-4), not the 3-jaw over a
shim wrap. Each collet of the set (holders.er40-collets-accusize-3350-0586,
``sizes_mm``) grips from 1 mm under its size to its size, so a diameter d
takes the collet S with S - 1 < d <= S, and the chuck's runout is set on a
minus pin in that collet. A collet grips true only on 2/3 of its length or
more (31 mm for ER-40): a short grip is filled out behind (the lever's trial
offcut), and the short one-off regrips (the axle spacer, the drum, the pen
adjust screw's head, the gooseneck end plug, .20-.40 in) stay on the 3-jaw,
where a turned filler slug would cost more than the collet saves.
"""

from __future__ import annotations

import tomllib

import pytest

import _process_plans
import _shop_equipment
import export_features

IN = 25.4
CHUCK = "collet-chuck-er40-d1-4"
SIZES = _shop_equipment.load()["holders"]["er40-collets-accusize-3350-0586"]["sizes_mm"]

# stem -> (setups in the collet, gripped feature, collet key, runout pin
# key). Each grips plain Ø.25 (or Ø3/16) rod, a band of one size.
REGRIPS = {
    "ch_fulcrum_shaft": ({2, 3, 4, 5}, "outer", "collet_mm", "runout_pin_in"),
    "ch_pivot_shaft": ({2, 3, 4, 5}, "outer", "collet_mm", "runout_pin_in"),
    "mg_magnifying_lever": ({2, 3, 6, 7}, "outer", "collet_mm", "runout_pin_in"),
    "mg_magnifying_vertical_rod": ({2, 3, 4}, "outer", "collet_mm", "runout_pin_in"),
    "mg_wheel_axle": ({2, 3}, "outer", "collet_mm", "runout_pin_in"),
}
# An ER-40 collet grips true only on 2/3 of its length or more (REGO-FIX ER
# manual): 31 mm.
GRIP_MIN_MM = 31.0
# Plans whose ball turner is set on a trial offcut held in the collet.
TRIAL_OFFCUTS = ["ch_fulcrum_shaft", "ch_pivot_shaft", "mg_magnifying_lever", "mg_magnifying_vertical_rod"]


def holds(size: int, dia_mm: float) -> bool:
    return size - 1 < dia_mm <= size


def plan(stem: str) -> dict:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


def band_mm(stem: str, feature: str) -> tuple[float, float]:
    f = export_features.requirement_manifest(stem)["features"][feature]
    if "dia" in f:
        low, high = f["dia"]
        return low, high
    return f["dia_ref"], f["dia_ref"]


@pytest.mark.parametrize("stem", sorted(REGRIPS))
def test_the_collet_setups_are_the_regrips(stem: str) -> None:
    setups = plan(stem)["setups"]
    held = {
        number
        for number, setup in enumerate(setups, 1)
        if isinstance(setup.get("lathe_hold"), dict) and setup["lathe_hold"]["chuck"] == CHUCK
    }
    assert held == REGRIPS[stem][0]
    for number in held:
        setup = setups[number - 1]
        assert {"collet-chuck", "collets"} <= set(setup["uses"]), number
        assert "shim" not in setup["holding"], number
        assert "3-jaw over" not in setup["holding"], number


@pytest.mark.parametrize("stem", sorted(REGRIPS))
def test_each_regrip_names_a_collet_that_holds_its_band(stem: str) -> None:
    numbers, feature, key, pin_key = REGRIPS[stem]
    document = plan(stem)
    p = document["parameters"]
    low, high = band_mm(stem, feature)
    size = p[key]
    assert size in SIZES
    assert holds(size, low) and holds(size, high), (low, high, size)
    for number in numbers:
        assert f"{{{{process.{key}:d}}}} mm collet" in document["setups"][number - 1]["holding"], number
    # The pin the chuck's runout is set on lies in the same collet.
    assert holds(size, p[pin_key] * IN), (size, p[pin_key])


@pytest.mark.parametrize("stem", TRIAL_OFFCUTS)
def test_the_trial_offcut_fills_the_collets_least_grip(stem: str) -> None:
    p = plan(stem)["parameters"]
    assert (p["trial_offcut_in"] - p["end_stickout_in"]) * IN >= GRIP_MIN_MM


def test_the_lever_threads_on_a_full_grip() -> None:
    # Setup 3 holds only .60 of end A; the trial offcut behind it fills the
    # rest of the collet's least grip.
    document = plan("mg_magnifying_lever")
    holding = document["setups"][2]["holding"]
    assert ".60 in (end A)" in holding and "trial offcut" in holding and "filler slug" in holding
    assert (0.60 + document["parameters"]["trial_offcut_in"]) * IN >= GRIP_MIN_MM


def test_the_axle_tip_end_is_gripped_on_its_blank() -> None:
    p = plan("mg_wheel_axle")["parameters"]
    assert (p["blank_length_in"] - p["tip_pull_in"]) * IN >= GRIP_MIN_MM


def test_a_band_outside_the_named_collet_is_caught() -> None:
    # Ø.25 (6.35 mm) is the 7 mm collet's, not the 6 mm's; Ø3/16 (4.76 mm)
    # the 5 mm's.
    assert holds(7, 6.35) and not holds(6, 6.35)
    assert holds(5, 4.7625) and not holds(4, 4.7625)
    # A grip below the 6 mm collet's floor is not its.
    assert not holds(7, 6.0)

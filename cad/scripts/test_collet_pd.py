"""The PD regrips in the ER-40 collet chuck name collets that hold them.

Owner ruling 2026-12-05 (audit Q-T2): a round regrip goes in the lathe's
ER-40 collet chuck (fixtures.collet-chuck-er40-d1-4), not the 3-jaw over a
shim wrap or the 4-jaw. Each collet of the set
(holders.er40-collets-accusize-3350-0586, ``sizes_mm``) grips from 1 mm
under its size to its size, so a diameter d takes the collet S with
S - 1 < d <= S. The gripped diameter's drawing band (the part's requirement
manifest) must lie in the collets the plan names; a band that straddles a
size names both and the reading that splits them. The chuck's runout is set
on a minus pin in a named collet, which must hold that pin too.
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

# stem -> {setup number: (gripped feature, collet key, smaller collet key or
# None, the largest reading the smaller takes or None, runout collet key,
# runout pin key)}.
REGRIPS = {
    "pd_transgear_disc_hub": {2: ("step", "collet_mm", None, None, "runout_collet_mm", "runout_pin_in")},
    "pd_transgear_knob_bush": {3: ("outer", "collet_mm", None, None, "runout_collet_mm", "runout_pin_in")},
    "pd_transgear_knob_cup": {
        2: ("outside", "collet_mm", "collet_small_mm", "collet_small_max_in", "runout_collet_mm", "runout_pin_in")
    },
    "pd_transgear_knob_thrust_ring": {
        2: ("outer", "collet_mm", "collet_small_mm", "collet_small_max_in", "runout_collet_mm", "runout_pin_in")
    },
    "pd_transgear_thumbnut": {2: ("outer", "collet_mm", None, None, "runout_collet_mm", "runout_pin_in")},
    "pd_transgear_knob_shaft": {
        6: ("tips", "s6_collet_mm", None, None, "s6_collet_mm", "s6_pin_in"),
        10: ("journal", "s10_collet_mm", None, None, "s10_collet_mm", "s10_pin_in"),
    },
}


def holds(size: int, dia_mm: float) -> bool:
    return size - 1 < dia_mm <= size


def band_mm(feature: dict) -> tuple[float, float]:
    """The gripped diameter's band; a reference size (the knob shaft's
    journal, turned to its bush) is its own band."""
    if "dia" in feature:
        low, high = feature["dia"]
        return low, high
    return feature["dia_ref"], feature["dia_ref"]


def plan(stem: str) -> dict:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


@pytest.mark.parametrize("stem", sorted(REGRIPS))
def test_the_collet_setups_are_the_regrips(stem: str) -> None:
    setups = plan(stem)["setups"]
    held = {
        number
        for number, setup in enumerate(setups, 1)
        if isinstance(setup.get("lathe_hold"), dict) and setup["lathe_hold"]["chuck"] == CHUCK
    }
    assert held == set(REGRIPS[stem])
    for number in held:
        setup = setups[number - 1]
        assert {"collet-chuck", "collets"} <= set(setup["uses"]), number
        assert "shim" not in setup["holding"], number


@pytest.mark.parametrize(
    ("stem", "number"), [(stem, number) for stem, setups in sorted(REGRIPS.items()) for number in setups]
)
def test_each_regrip_names_collets_that_hold_its_band(stem: str, number: int) -> None:
    feature, key, small_key, split_key, runout_key, pin_key = REGRIPS[stem][number]
    document = plan(stem)
    p = document["parameters"]
    setup = document["setups"][number - 1]
    low, high = band_mm(export_features.requirement_manifest(stem)["features"][feature])
    size = p[key]
    assert size in SIZES
    assert f"{{{{process.{key}:d}}}} mm collet" in setup["holding"]
    if small_key is None:
        assert holds(size, low) and holds(size, high), (low, high, size)
    else:
        small, split_mm = p[small_key], p[split_key] * IN
        assert small in SIZES and small == size - 1
        assert f"{{{{process.{small_key}:d}}}} mm" in setup["holding"]
        # The band straddles the smaller collet's size: the reading that
        # splits them goes to the smaller at or under it, the larger above.
        assert holds(small, low) and holds(size, high), (low, high, small, size)
        assert holds(small, split_mm) and holds(size, split_mm + 0.0001 * IN), split_mm
    # The pin the chuck's runout is set on lies in its collet, a size the
    # setup names.
    runout = p[runout_key]
    assert runout in SIZES
    assert holds(runout, p[pin_key] * IN), (runout, p[pin_key])


def test_a_band_outside_the_named_collet_is_caught() -> None:
    # The thumbnut's Ø.81 knurled head (20.32-20.83 mm) in the 20 mm collet:
    # its top is over 20.
    assert not holds(20, 20.828) and holds(21, 20.828)
    # The knob cup's .4330 split reading belongs to the 11 mm collet, .4331
    # to the 12 mm.
    assert holds(11, 0.4330 * IN) and not holds(11, 0.4331 * IN) and holds(12, 0.4331 * IN)


def test_the_chuck_is_a_workholding_and_a_tool() -> None:
    shop = _process_plans.load_shop()
    low, high = shop["workholding"][CHUCK]["grip_range_mm"]
    # The set's smallest collet grips from 1 mm under it, its largest to it.
    assert (low, high) == (min(SIZES) - 1, max(SIZES))
    assert CHUCK in shop["tools"]

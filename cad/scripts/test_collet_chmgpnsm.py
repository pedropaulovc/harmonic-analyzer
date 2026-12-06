"""The CH, MG, PN and SM regrips in the ER-40 collet chuck name collets that
hold them.

Owner ruling 2026-12-05 (audit Q-T2): a round regrip goes in the lathe's
ER-40 collet chuck (fixtures.collet-chuck-er40-d1-4), not the 3-jaw over a
shim wrap. Each collet of the set (holders.er40-collets-accusize-3350-0586,
``sizes_mm``) grips from 1 mm under its size to its size, so a diameter d
takes the collet S with S - 1 < d <= S. The gripped diameter's band (the
part's requirement manifest, or the band an earlier setup holds it to) must
lie in the collets the plan names; a band that straddles a size names both
and the reading that splits them. The chuck's runout is set on a minus pin in
a named collet, which must hold that pin too.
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

# stem -> (setups in the collet, gripped band, collet key, smaller collet
# key or None, the largest reading the smaller takes or None, runout collet
# key, runout pin key). The band is a manifest feature, or a pair of plan
# parameters (inches) when an earlier setup holds the grip tighter than the
# drawing: the pen adjust screw's head is accepted at Setup 1 only inside
# .245-.250, its .23-.25 drawing band straddling 6 mm.
REGRIPS = {
    "ch_fulcrum_shaft": ({2, 3, 4, 5}, "outer", "collet_mm", None, None, "collet_mm", "runout_pin_in"),
    "ch_pivot_shaft": ({2, 3, 4, 5}, "outer", "collet_mm", None, None, "collet_mm", "runout_pin_in"),
    "mg_magnifying_lever": ({2, 3, 6, 7}, "outer", "collet_mm", None, None, "collet_mm", "runout_pin_in"),
    "mg_magnifying_vertical_rod": ({2, 3, 4}, "outer", "collet_mm", None, None, "collet_mm", "runout_pin_in"),
    "mg_wheel_axle": ({2, 3}, "outer", "collet_mm", None, None, "collet_mm", "runout_pin_in"),
    "mg_wheel_axle_spacer": (
        {2},
        "outer",
        "collet_mm",
        "collet_small_mm",
        "collet_small_max_in",
        "runout_collet_mm",
        "runout_pin_in",
    ),
    "mg_wheel_drum": ({2}, "outer", "collet_mm", None, None, "runout_collet_mm", "runout_pin_in"),
    "pn_pen_adjust_screw": (
        {5},
        ("head_skim_min_in", "head_skim_max_in"),
        "collet_mm",
        None,
        None,
        "collet_mm",
        "runout_pin_in",
    ),
    "sm_gooseneck_end_plug": ({3}, "outer", "collet_mm", None, None, "collet_mm", "runout_pin_in"),
}


def holds(size: int, dia_mm: float) -> bool:
    return size - 1 < dia_mm <= size


def plan(stem: str) -> dict:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


def band_mm(stem: str, band: str | tuple[str, str], p: dict) -> tuple[float, float]:
    if isinstance(band, tuple):
        return p[band[0]] * IN, p[band[1]] * IN
    feature = export_features.requirement_manifest(stem)["features"][band]
    if "dia" in feature:
        low, high = feature["dia"]
        return low, high
    return feature["dia_ref"], feature["dia_ref"]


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
def test_each_regrip_names_collets_that_hold_its_band(stem: str) -> None:
    numbers, band, key, small_key, split_key, runout_key, pin_key = REGRIPS[stem]
    document = plan(stem)
    p = document["parameters"]
    low, high = band_mm(stem, band, p)
    size = p[key]
    assert size in SIZES
    for number in numbers:
        assert f"{{{{process.{key}:d}}}} mm collet" in document["setups"][number - 1]["holding"], number
    if small_key is None:
        assert holds(size, low) and holds(size, high), (low, high, size)
    else:
        small, split_mm = p[small_key], p[split_key] * IN
        assert small in SIZES and small == size - 1
        for number in numbers:
            assert f"{{{{process.{small_key}:d}}}} mm" in document["setups"][number - 1]["holding"], number
        # The band straddles the smaller collet's size: the reading that
        # splits them goes to the smaller at or under it, the larger above.
        assert holds(small, low) and holds(size, high), (low, high, small, size)
        assert holds(small, split_mm) and holds(size, split_mm + 0.001 * IN), split_mm
    # The pin the chuck's runout is set on lies in its collet.
    runout = p[runout_key]
    assert runout in SIZES
    assert holds(runout, p[pin_key] * IN), (runout, p[pin_key])


def test_a_band_outside_the_named_collet_is_caught() -> None:
    # The pen adjust screw head's drawing band, .23-.25 (5.84-6.35 mm),
    # straddles 6: no one collet holds it, which is why the plan grips the
    # .245-.250 its Setup 1 accepts.
    assert not (holds(7, 0.23 * IN) and holds(7, 0.25 * IN))
    assert holds(7, 0.245 * IN) and holds(7, 0.25 * IN)
    # The spacer's .433 split reading belongs to the 11 mm collet, .434 to
    # the 12 mm.
    assert holds(11, 0.433 * IN) and not holds(11, 0.434 * IN) and holds(12, 0.434 * IN)

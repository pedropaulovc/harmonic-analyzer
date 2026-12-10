"""gauge_choice: micrometers only where the calipers cannot judge the band."""

from __future__ import annotations

import re

import pytest

import _process_plans
import gauge_choice


def _check(where: str, gauge: str, low_in: float, high_in: float) -> dict:
    return {"where": where, "gauge": gauge, "band_mm": [low_in * 25.4, high_in * 25.4]}


@pytest.mark.parametrize(
    ("low", "high", "refused"),
    [
        (.430, .450, True),  # .020: the calipers' job
        (.245, .255, True),  # exactly .010, through mm round-off
        (.4980, .5070, False),  # .009: still the micrometer's
        (.3000, .3010, False),
    ],
)
def test_a_micrometer_band_of_ten_thou_or_wider_is_refused(low, high, refused):
    found = gauge_choice.findings("part", [_check("Op 30", "micrometers", low, high)], [])
    assert bool(found) is refused
    if refused:
        assert found[0].startswith("part Op 30: micrometers")


def test_wide_bands_on_other_gauges_pass():
    checks = [_check("Op 10", "calipers", .40, .42), _check("Setup 2", "pin-gauges", .1, .2)]
    assert gauge_choice.findings("part", checks, []) == []


def test_a_declaration_covers_its_plans_place_only():
    checks = [_check("Op 30", "micrometers", .975, 1.020), _check("Op 40", "micrometers", .43, .45)]
    declared = [
        {"plan": "part", "where": "Op 30", "reason": "spread within .0005"},
        {"plan": "other", "where": "Op 40", "reason": "another plan's op"},
    ]
    found = gauge_choice.findings("part", checks, declared)
    assert len(found) == 1 and found[0].startswith("part Op 40:")


def test_a_declaration_with_no_wide_micrometer_check_is_stale():
    checks = [_check("Op 30", "micrometers", .3000, .3010), _check("Op 40", "calipers", .43, .45)]
    declared = [
        {"plan": "part", "where": "Op 30", "reason": "narrow band"},
        {"plan": "part", "where": "Op 40", "reason": "now calipers"},
        {"plan": "part", "where": "Op 90", "reason": "op renumbered"},
    ]
    found = gauge_choice.findings("part", checks, declared)
    assert [line.split(":")[0] for line in found] == ["part Op 30", "part Op 40", "part Op 90"]
    assert all("delete the declaration" in line for line in found)


def test_a_plan_prechips_refused_is_a_finding_not_a_pass():
    declared = [{"plan": "part", "where": "Op 30", "reason": "spread within .0005"}]
    found = gauge_choice.findings("part", {"refused": "cad.features: expected the part's features"}, declared)
    assert len(found) == 1 and "cad.features" in found[0]


def test_every_declaration_names_an_enrolled_plan_a_place_and_a_reason_once():
    seen = set()
    for item in gauge_choice.load_declarations():
        assert item.keys() == {"plan", "where", "reason"}, item
        assert item["plan"] in _process_plans.TRAVELER_STEMS, item
        assert re.fullmatch(r"(Setup|Op) [1-9][0-9]*", item["where"]), item
        assert item["reason"].strip(), item
        assert (item["plan"], item["where"]) not in seen, item
        seen.add((item["plan"], item["where"]))


def test_prechips_01187_non_band_modes_screen_wide_micrometers_and_pass_others():
    checks = [
        {"where": "Op 10", "gauge": "dti", "max_mm": 0.0127},
        {"where": "Op 20", "gauge": "calipers", "min_mm": 100.584},
        {"where": "Op 30", "gauge": "pin-gauges-minus", "nogo_mm": 6.4008},
        {"where": "Op 40", "gauge": "micrometers", "offset_band_mm": [-0.05842, -0.0254], "nominal_mm": 9.525},
        {"where": "Op 50", "gauge": "micrometers", "band_width_mm": 0.1016, "nominal_mm": 12.7},
        {"where": "Op 60", "gauge": "micrometers", "max_mm": 12.7},
        {"where": "Op 70", "gauge": "micrometers", "min_mm": 2.8448},
        {"where": "Op 80", "gauge": "radius-gauges", "go_mm": 3.175},
    ]
    assert gauge_choice.findings("part", checks, []) == []

    wide = [
        {"where": "Op 90", "gauge": "micrometers", "offset_band_mm": [-0.254, 0.0]},
        {"where": "Op 100", "gauge": "micrometers", "band_width_mm": 0.3048},
        {"where": "Op 110", "gauge": "micrometers", "go_mm": 10.0, "nogo_mm": 10.254},
    ]
    found = gauge_choice.findings("part", wide, [])
    assert [line.split(":")[0] for line in found] == ["part Op 90", "part Op 100", "part Op 110"]

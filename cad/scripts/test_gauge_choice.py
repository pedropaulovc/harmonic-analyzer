"""gauge_choice: micrometers only where the calipers cannot judge the band."""

from __future__ import annotations

import pytest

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


def test_every_declaration_names_plan_place_and_reason():
    for item in gauge_choice.load_declarations():
        assert item.keys() == {"plan", "where", "reason"}, item
        assert item["where"].split(" ")[0] in {"Setup", "Op"}, item
        assert item["reason"].strip(), item

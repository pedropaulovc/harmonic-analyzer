"""gauge_choice: micrometers only where the calipers cannot judge the band."""

from __future__ import annotations

import re
import tomllib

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
    found = gauge_choice.findings("part", [_check("op.turn-od", "micrometers", low, high)], [])
    assert bool(found) is refused
    if refused:
        assert found[0].startswith("part op.turn-od: micrometers")


def test_wide_bands_on_other_gauges_pass():
    checks = [_check("op.face", "calipers", .40, .42), _check("setup.drill", "pin-gauges", .1, .2)]
    assert gauge_choice.findings("part", checks, []) == []


def test_a_declaration_covers_its_plans_place_only():
    checks = [_check("op.turn-od", "micrometers", .975, 1.020), _check("op.finish-od", "micrometers", .43, .45)]
    declared = [
        {"plan": "part", "where": "op.turn-od", "reason": "spread within .0005"},
        {"plan": "other", "where": "op.finish-od", "reason": "another plan's op"},
    ]
    found = gauge_choice.findings("part", checks, declared)
    assert len(found) == 1 and found[0].startswith("part op.finish-od:")


def test_a_declaration_with_no_wide_micrometer_check_is_stale():
    checks = [_check("op.turn-od", "micrometers", .3000, .3010), _check("op.finish-od", "calipers", .43, .45)]
    declared = [
        {"plan": "part", "where": "op.turn-od", "reason": "narrow band"},
        {"plan": "part", "where": "op.finish-od", "reason": "now calipers"},
        {"plan": "part", "where": "op.removed", "reason": "op removed"},
    ]
    found = gauge_choice.findings("part", checks, declared)
    assert [line.split(":")[0] for line in found] == ["part op.finish-od", "part op.removed", "part op.turn-od"]
    assert all("delete the declaration" in line for line in found)


def test_a_plan_prechips_refused_is_a_finding_not_a_pass():
    declared = [{"plan": "part", "where": "op.turn-od", "reason": "spread within .0005"}]
    found = gauge_choice.findings("part", {"refused": "cad.features: expected the part's features"}, declared)
    assert len(found) == 1 and "cad.features" in found[0]


def test_every_declaration_names_an_enrolled_plan_a_place_and_a_reason_once():
    seen = set()
    ref_cache: dict[str, dict[str, dict[str, int]]] = {}
    for item in gauge_choice.load_declarations():
        assert item.keys() == {"plan", "where", "reason"}, item
        stem = item["plan"]
        assert stem in _process_plans.TRAVELER_STEMS, item
        match = re.fullmatch(r"(setup|op)\.([a-z][a-z0-9]*(?:-[a-z0-9]+)*)", item["where"])
        assert match is not None, item
        if stem not in ref_cache:
            plan_doc = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
            ref_cache[stem] = _process_plans.ref_numbers(plan_doc)
        kind, ref_id = match.group(1), match.group(2)
        assert ref_id in ref_cache[stem][kind], f"{stem}: {item['where']} is not a declared {kind} id"
        assert item["reason"].strip(), item
        assert (stem, item["where"]) not in seen, item
        seen.add((stem, item["where"]))


def test_prechips_01187_non_band_modes_screen_wide_micrometers_and_pass_others():
    checks = [
        {"where": "op.a", "gauge": "dti", "max_mm": 0.0127},
        {"where": "op.b", "gauge": "calipers", "min_mm": 100.584},
        {"where": "op.c", "gauge": "pin-gauges-minus", "nogo_mm": 6.4008},
        {"where": "op.d", "gauge": "micrometers", "offset_band_mm": [-0.05842, -0.0254], "nominal_mm": 9.525},
        {"where": "op.e", "gauge": "micrometers", "band_width_mm": 0.1016, "nominal_mm": 12.7},
        {"where": "op.f", "gauge": "micrometers", "max_mm": 12.7},
        {"where": "op.g", "gauge": "micrometers", "min_mm": 2.8448},
        {"where": "op.h", "gauge": "radius-gauges", "go_mm": 3.175},
    ]
    assert gauge_choice.findings("part", checks, []) == []

    wide = [
        {"where": "op.i", "gauge": "micrometers", "offset_band_mm": [-0.254, 0.0]},
        {"where": "op.j", "gauge": "micrometers", "band_width_mm": 0.3048},
        {"where": "op.k", "gauge": "micrometers", "go_mm": 10.0, "nogo_mm": 10.254},
    ]
    found = gauge_choice.findings("part", wide, [])
    assert [line.split(":")[0] for line in found] == ["part op.i", "part op.j", "part op.k"]

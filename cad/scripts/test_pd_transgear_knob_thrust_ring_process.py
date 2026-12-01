"""MHA-PD-15's traveler holds the drawing's bore-mouth leg band.

prechips' turned_bush adapter binds a countersink's diameter and angle but
not its leg, so the plan's [parameters] carry the band's two ends (ruling
Q10, auto-selected after timeout 2026-12-01, owner may reverse): these
tests keep them in lockstep with the part spec and the exported feature.
"""

from __future__ import annotations

import tomllib

import pytest

import _process_plans
import pd_transgear_knob_thrust_ring_spec as spec

IN = 25.4
STEM = "pd_transgear_knob_thrust_ring"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
P = PLAN["parameters"]


def test_the_mouth_leg_band_is_the_specs() -> None:
    low, high = spec.BORE_MOUTH_CHAMFER_LIMITS
    assert P["mouth_leg_min_in"] == pytest.approx(low / IN, abs=5e-7)
    assert P["mouth_leg_max_in"] == pytest.approx(high / IN, abs=5e-7)


def test_the_mouth_check_reads_both_ends() -> None:
    raw = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    for key in ("mouth_leg_min_in", "mouth_leg_max_in"):
        assert raw.count(f"{{{{process.{key}:.3dot}}}}") >= 2

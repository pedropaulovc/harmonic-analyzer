"""Offline behaviour of the two-limit helper for a model cut at its minimum."""

from __future__ import annotations

import pytest

import _drawing_tolerances
import _minimum_limits_tolerance as at_minimum
from test_limit_tolerance import FakeDimension, FakeDisplay, FakeTolerance


def _set(monkeypatch, dimension, display=None, **overrides) -> FakeDisplay:
    display = display or FakeDisplay()
    seen: list[tuple[str, str]] = []

    def named(_adapter, feature, name):
        seen.append((feature, name))
        return display, dimension

    monkeypatch.setattr(at_minimum, "_named_dimension", named)
    monkeypatch.setattr(at_minimum, "_early_bound", lambda value, _interface: value)
    monkeypatch.setattr(_drawing_tolerances, "_early_bound", lambda value, _i: value)
    kwargs = {"limits": (0.127, 0.254), "places": 3, "display_unit": "in"}
    kwargs.update(overrides)
    at_minimum.set_limits_at_minimum(None, "Profile", "Chamfer", **kwargs)
    assert seen == [("Profile", "Chamfer")]
    return display


def test_the_band_rides_above_the_model_minimum(monkeypatch) -> None:
    dimension = FakeDimension(0.000127)
    display = _set(monkeypatch, dimension)
    assert dimension.Tolerance.Type == at_minimum.SW_TOL_LIMIT == 3
    assert (dimension.Tolerance.min, dimension.Tolerance.max) == pytest.approx(
        (0.0, 0.000127)
    )
    # .005/.010 print at three places.
    assert display.tol_places == 3


def test_rejects_a_model_nominal_off_the_minimum(monkeypatch) -> None:
    dimension = FakeDimension(0.0001905)
    with pytest.raises(RuntimeError, match="not the minimum"):
        _set(monkeypatch, dimension)
    assert dimension.Tolerance.Type == 0


def test_rejects_limits_that_do_not_increase(monkeypatch) -> None:
    with pytest.raises(ValueError, match="not increasing"):
        _set(monkeypatch, FakeDimension(0.000127), limits=(0.127, 0.127))


def test_rejects_refused_or_drifting_deviations(monkeypatch) -> None:
    with pytest.raises(RuntimeError, match="rejected"):
        _set(monkeypatch, FakeDimension(0.000127, FakeTolerance(accept=False)))
    with pytest.raises(RuntimeError, match="readback"):
        _set(monkeypatch, FakeDimension(0.000127, FakeTolerance(drift=1e-9)))


def test_rejects_places_that_round_a_printed_limit(monkeypatch) -> None:
    with pytest.raises(ValueError, match="would round"):
        _set(monkeypatch, FakeDimension(0.000127), places=2)


def test_rejects_places_that_do_not_persist(monkeypatch) -> None:
    with pytest.raises(RuntimeError, match="did not persist"):
        _set(monkeypatch, FakeDimension(0.000127), display=FakeDisplay(persist=False))

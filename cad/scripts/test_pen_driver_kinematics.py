"""Offline tests and positive control for verify:kinematics non-zero pen sweep (#890)."""

from __future__ import annotations

import math
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import pen_driver
import truth_model
import verify


_GLOBAL_REF = re.compile(r'"([^"]+)"')


def _eval_sw_expr(expr: str, env: dict[str, float]) -> float:
    """Evaluate a SolidWorks equation/global expression (cos in degrees)."""
    substituted = _GLOBAL_REF.sub(lambda match: repr(env[match.group(1)]), expr)
    return float(
        eval(
            substituted,
            {"__builtins__": {}},
            {"cos": lambda deg: math.cos(math.radians(deg))},
        )
    )


class _EquationResult:
    def __init__(self, value: float = 0.0) -> None:
        self.is_success = True
        self.error = ""
        self.data = {"value": value}


class _FakePenAdapter:
    """Evaluates the installed global-variable chain and travel-mate equation."""

    def __init__(self, *, base_mm: float = 100.0, factor: float = 1.0 / 25.4) -> None:
        self.base_mm = base_mm
        self.factor = factor
        self.base_doc = base_mm * factor
        self.global_exprs: dict[str, str] = {}
        self.global_order: list[str] = []
        self.equation: str | None = None
        self.mate_doc_value = self.base_doc
        self.discarded = False
        self.saved = False
        self.swApp = SimpleNamespace(CloseAllDocuments=lambda _save: None)
        self.currentModel = SimpleNamespace(
            Parameter=lambda name: (
                SimpleNamespace(Value=self.base_doc)
                if name == "D1@DRIVE_pen_travel"
                else None
            ),
            ForceRebuild3=lambda _top: self._recompute(),
            EditRebuild3=lambda: True,
        )

    def _attempt(self, fn: Any, *, default: Any = None) -> Any:
        return fn()

    def open_model(self, _path: str) -> _EquationResult:
        return _EquationResult()

    def set_global_variable(self, params: Any) -> _EquationResult:
        if params.name not in self.global_exprs:
            self.global_order.append(params.name)
        self.global_exprs[params.name] = params.expression
        env = self._eval_globals()
        return _EquationResult(env[params.name])

    def create_equation(self, params: Any) -> _EquationResult:
        self.equation = params.equation
        self._recompute()
        return _EquationResult()

    def _eval_globals(self) -> dict[str, float]:
        env: dict[str, float] = {}
        for name in self.global_order:
            env[name] = _eval_sw_expr(self.global_exprs[name], env)
        return env

    def _recompute(self) -> bool:
        if self.equation is None:
            return True
        env = self._eval_globals()
        _lhs, rhs = self.equation.split("=", 1)
        self.mate_doc_value = _eval_sw_expr(rhs, env)
        return True

    @property
    def tip_y_m(self) -> float:
        return (self.mate_doc_value / self.factor) / 1000.0


def _wire_motion_seat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, adapter: _FakePenAdapter
) -> list[float]:
    """Wire _verify_motion_one to run wholly against ``adapter`` offline."""
    sldasm = tmp_path / "pn-pen.SLDASM"
    sldasm.write_bytes(b"fake")
    checked_extremes: list[float] = []
    monkeypatch.setattr(verify, "OUT_SLDASM", tmp_path)
    monkeypatch.setattr(
        verify,
        "load_dof_manifest",
        lambda _name: [{"key": "pen_travel", "params": {"distance": adapter.base_mm}}],
    )
    monkeypatch.setattr(
        verify, "author_dof_drives", lambda _adapter, _specs: ["DRIVE_pen_travel"]
    )
    monkeypatch.setattr(
        verify, "component_names", lambda _adapter: ["pn-vn-pen-marker-1"]
    )
    monkeypatch.setattr(
        verify,
        "component_transform",
        lambda a, _marker: [0.0] * 10 + [a.tip_y_m, 0.0],
    )

    def _record_interference(a: _FakePenAdapter, **_kwargs: Any) -> None:
        checked_extremes.append(a.tip_y_m * 1000.0 - a.base_mm)

    monkeypatch.setattr(verify, "check_no_interference", _record_interference)
    monkeypatch.setattr(verify, "assert_components_fully_defined", lambda _a: None)

    def _discard(a: _FakePenAdapter) -> None:
        a.discarded = True

    monkeypatch.setattr(verify._seat_session, "discard_open_documents", _discard)
    return checked_extremes


def test_neutral_preset_sweeps_non_zero_square_transiently_and_discards(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#890: under the shipped neutral preset, verify:kinematics installs the
    square preset transiently, sweeps real +/-25 mm travel and discards unsaved."""
    assert not any(truth_model.coefficients("config"))
    preset_label, coeffs = verify._motion_sweep_coefficients()
    assert preset_label == "square"
    assert coeffs == truth_model.coefficients("square")

    adapter = _FakePenAdapter()
    checked_extremes = _wire_motion_seat(monkeypatch, tmp_path, adapter)
    report = verify.Report()
    verify._verify_motion_one(adapter, report)

    assert report.failed == []
    assert set(report.passed) == {
        "motion:pn-pen:non-zero-sweep",
        "motion:pn-pen:tip-traces-truth",
        "motion:pn-pen:stroke-interference-free",
        "motion:pn-pen:dof-fully-defined",
    }
    assert adapter.discarded is True
    # Stroke-extreme interference check exercises the actual +/-25 mm extremes.
    assert sorted(round(d, 4) for d in checked_extremes) == pytest.approx([-25.0, 25.0])


@pytest.mark.parametrize("dropped_link", [2, 6, 14, 20])
def test_positive_control_dropping_a_chain_link_fails_kinematics_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, dropped_link: int
) -> None:
    """#890 positive control: dropping any active harmonic link (harmonics
    19, 15, 7, 1 live at 1-based indices 2, 6, 14, 20 since harmonics() runs
    20..1) from the installed equation chain fails motion:pn-pen:tip-traces-truth."""
    real_chain_links = pen_driver.chain_links

    def _broken_chain_links(coeffs: list[float] | None = None) -> list[tuple[str, str]]:
        links = real_chain_links(coeffs)
        broken = []
        for index, (name, expr) in enumerate(links, start=1):
            if index == dropped_link:
                broken.append((name, "0" if index == 1 else f'"S{index - 1}"'))
            else:
                broken.append((name, expr))
        return broken

    monkeypatch.setattr(pen_driver, "chain_links", _broken_chain_links)
    adapter = _FakePenAdapter()
    _wire_motion_seat(monkeypatch, tmp_path, adapter)
    report = verify.Report()
    verify._verify_motion_one(adapter, report)

    failed_labels = {label for label, _msg in report.failed}
    assert "motion:pn-pen:tip-traces-truth" in failed_labels
    assert adapter.discarded is True


def test_vacuous_all_zero_sweep_fails_non_zero_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Guard against reverting to a vacuous all-zero sweep."""
    monkeypatch.setattr(
        verify,
        "_motion_sweep_coefficients",
        lambda: ("neutral", truth_model.coefficients("zeros")),
    )
    adapter = _FakePenAdapter()
    _wire_motion_seat(monkeypatch, tmp_path, adapter)
    report = verify.Report()
    verify._verify_motion_one(adapter, report)

    failed_labels = {label for label, _msg in report.failed}
    assert "motion:pn-pen:non-zero-sweep" in failed_labels
    assert adapter.discarded is True

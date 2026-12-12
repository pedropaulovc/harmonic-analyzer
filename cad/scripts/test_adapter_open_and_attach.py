"""Offline tests for #443 (configurable attach timeout) and #886 (OpenDoc6 spans/logs)."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import _telemetry
from solidworks_mcp.adapters import pywin32_adapter
from solidworks_mcp.adapters.pywin32_adapter import (
    _ComSessionCoordinator,
    _DEFAULT_ATTACH_TIMEOUT_S,
)
from solidworks_mcp.adapters.solidworks import assembly as sw_assembly
from solidworks_mcp.adapters.solidworks import io as sw_io
from solidworks_mcp.exceptions import SolidWorksMCPError


# --------------------------------------------------------------------------- #
# #443: configurable attach polling window in _ComSessionCoordinator          #
# --------------------------------------------------------------------------- #


def _coordinator(config: dict[str, object] | None = None) -> _ComSessionCoordinator:
    adapter = SimpleNamespace(config=config or {}, swApp=None)
    return _ComSessionCoordinator(adapter)  # type: ignore[arg-type]


def test_attach_timeout_defaults_to_60s_and_honors_env_and_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("HARMONIC_SW_ATTACH_TIMEOUT_S", raising=False)
    monkeypatch.delenv("SOLIDWORKS_ATTACH_TIMEOUT_S", raising=False)

    assert _coordinator()._attach_timeout_attempts() == _DEFAULT_ATTACH_TIMEOUT_S == 60

    monkeypatch.setenv("SOLIDWORKS_ATTACH_TIMEOUT_S", "95")
    assert _coordinator()._attach_timeout_attempts() == 95

    # HARMONIC_SW_ATTACH_TIMEOUT_S takes precedence over SOLIDWORKS_ATTACH_TIMEOUT_S.
    monkeypatch.setenv("HARMONIC_SW_ATTACH_TIMEOUT_S", "180")
    assert _coordinator()._attach_timeout_attempts() == 180

    # Explicit adapter config takes precedence over env vars.
    assert _coordinator({"attach_timeout_s": 240})._attach_timeout_attempts() == 240


@pytest.mark.parametrize("bad", ["0", "-10", "nan", "inf", "not-a-number"])
def test_attach_timeout_ignores_invalid_env_values_and_keeps_default(
    monkeypatch: pytest.MonkeyPatch, bad: str
) -> None:
    monkeypatch.setenv("HARMONIC_SW_ATTACH_TIMEOUT_S", bad)
    monkeypatch.delenv("SOLIDWORKS_ATTACH_TIMEOUT_S", raising=False)
    assert _coordinator()._attach_timeout_attempts() == _DEFAULT_ATTACH_TIMEOUT_S


def test_await_running_application_uses_configured_timeout_in_polls_and_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HARMONIC_SW_ATTACH_TIMEOUT_S", "4")
    monkeypatch.delenv("SOLIDWORKS_ATTACH_TIMEOUT_S", raising=False)
    monkeypatch.setattr(pywin32_adapter.time, "sleep", lambda _s: None)

    coord = _coordinator()
    polls = 0

    def never_attach() -> None:
        nonlocal polls
        polls += 1
        return None

    monkeypatch.setattr(coord, "_attach_to_running_application", never_attach)

    with pytest.raises(SolidWorksMCPError, match="within 4s"):
        coord._await_running_application()
    assert polls == 4


def test_poll_for_running_application_accepts_explicit_attempts_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HARMONIC_SW_ATTACH_TIMEOUT_S", "120")
    monkeypatch.setattr(pywin32_adapter.time, "sleep", lambda _s: None)

    coord = _coordinator()
    sentinel = object()
    calls = 0

    def attach_on_third() -> object | None:
        nonlocal calls
        calls += 1
        return sentinel if calls == 3 else None

    monkeypatch.setattr(coord, "_attach_to_running_application", attach_on_third)

    assert coord._poll_for_running_application(attempts=5) is sentinel
    assert calls == 3
    assert coord._adapter.swApp is sentinel


# --------------------------------------------------------------------------- #
# #886: OpenDoc6 spans and "opening <file>" logs in io.py and assembly.py     #
# --------------------------------------------------------------------------- #


class _FakeIOAdapter(sw_io.SolidWorksIOMixin):
    def __init__(self, sw_app: object) -> None:
        self.swApp = sw_app
        self.currentModel = None
        self.constants = {
            "swDocPART": 1,
            "swDocASSEMBLY": 2,
            "swDocDRAWING": 3,
        }

    def is_connected(self) -> bool:
        return True

    def _attempt(self, fn, default=None):
        try:
            return fn()
        except Exception:
            return default

    def _get_attr_or_call(self, obj, name: str):
        member = getattr(obj, name)
        return member() if callable(member) else member

    def _handle_com_operation(self, _op: str, fn):
        from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())


def test_open_model_emits_span_and_opening_log_around_opendoc6(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#886: SolidWorksIOMixin.open_model wraps OpenDoc6 in a file-named span and logs."""
    part_path = tmp_path / "mg-magnifier.SLDDRW"
    part_path.write_bytes(b"")

    spans: list[tuple[str, dict[str, object]]] = []
    infos: list[tuple[str, dict[str, object]]] = []
    op_during_open: list[str] = []

    real_span = _telemetry.span

    def record_span(name: str, /, **attrs):
        spans.append((name, attrs))
        return real_span(name, **attrs)

    monkeypatch.setattr(_telemetry, "span", record_span)
    monkeypatch.setattr(
        _telemetry, "info", lambda msg, **attrs: infos.append((msg, attrs))
    )
    monkeypatch.setattr(sw_io._sw_type_info, "early_bound", lambda obj, _iface: obj)

    fake_model = SimpleNamespace(
        GetTitle=lambda: "mg-magnifier.SLDDRW",
        GetActiveConfiguration=lambda: SimpleNamespace(GetName=lambda: "Default"),
        SummaryInfo=lambda _idx: "",
    )

    def fake_open_doc6(path, _doc_type, _opts, _cfg, _errs, _warns):
        assert os.path.abspath(path) == str(part_path.resolve())
        op_during_open.append(_telemetry.last_activity_op())
        return (fake_model, 0, 0)

    adapter = _FakeIOAdapter(SimpleNamespace(OpenDoc6=fake_open_doc6))
    result = adapter.open_model(str(part_path))

    assert result.is_success
    assert any(msg == "opening mg-magnifier.SLDDRW" for msg, _ in infos)
    assert any(name == "sw.open_doc mg-magnifier.SLDDRW" for name, _ in spans)
    assert op_during_open == ["span-start sw.open_doc mg-magnifier.SLDDRW"]


def test_preload_component_file_emits_span_and_opening_log_around_opendoc6(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#886: assembly._preload_component_file wraps OpenDoc6 in a file-named span and logs."""
    part_path = tmp_path / "ch-fulcrum-shaft.SLDPRT"
    part_path.write_bytes(b"")

    spans: list[tuple[str, dict[str, object]]] = []
    infos: list[tuple[str, dict[str, object]]] = []
    op_during_preload: list[str] = []

    real_span = _telemetry.span

    def record_span(name: str, /, **attrs):
        spans.append((name, attrs))
        return real_span(name, **attrs)

    monkeypatch.setattr(_telemetry, "span", record_span)
    monkeypatch.setattr(
        _telemetry, "info", lambda msg, **attrs: infos.append((msg, attrs))
    )

    def fake_open_doc6(path, _doc_type, _opts, _cfg, _errs, _warns):
        assert path == str(part_path)
        op_during_preload.append(_telemetry.last_activity_op())
        return (object(), 0, 0)

    app = SimpleNamespace(
        DocumentVisible=Mock(),
        OpenDoc6=fake_open_doc6,
        GetOpenDocumentByName=Mock(return_value=None),
    )
    adapter = SimpleNamespace(
        swApp=app,
        _attempt=lambda call, default=None: call(),
    )

    sw_assembly._preload_component_file(adapter, str(part_path))

    assert any(
        msg == "opening ch-fulcrum-shaft.SLDPRT" and attrs.get("preload") is True
        for msg, attrs in infos
    )
    assert any(name == "sw.preload_doc ch-fulcrum-shaft.SLDPRT" for name, _ in spans)
    assert op_during_preload == ["span-start sw.preload_doc ch-fulcrum-shaft.SLDPRT"]
    assert app.DocumentVisible.call_args_list == [((False, 1),), ((True, 1),)]

"""Offline contracts for disabling Link external dim text and guarding SetText."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

import _drawing_common
import _drawing_dimensions
from _drawing_types import DrawingLayout
from solidworks_mcp.adapters import sw_type_info


class _FakeDoc:
    def __init__(
        self,
        path: str,
        doc_type: int,
        *,
        dirty: bool = False,
        nxt: "_FakeDoc | None" = None,
    ) -> None:
        self._path = path
        self._type = doc_type
        self.dirty = dirty
        self._next = nxt

    def GetType(self) -> int:
        return self._type

    def GetSaveFlag(self) -> bool:
        return self.dirty

    def GetPathName(self) -> str:
        return self._path

    def GetTitle(self) -> str:
        return self._path

    def GetNext(self) -> "_FakeDoc | None":
        return self._next


class _FakeSwApp:
    def __init__(
        self,
        *,
        enabled: bool = True,
        run_ok: bool = True,
        first_doc: _FakeDoc | None = None,
    ) -> None:
        self.enabled = enabled
        self.run_ok = run_ok
        self.first_doc = first_doc
        self.commands_checked: list[int] = []
        self.commands_run: list[tuple[int, str]] = []

    def IsCommandEnabled(self, command_id: int) -> bool:
        self.commands_checked.append(command_id)
        return self.enabled

    def RunCommand(self, command_id: int, title: str) -> bool:
        self.commands_run.append((command_id, title))
        return self.run_ok

    def GetFirstDocument(self) -> _FakeDoc | None:
        return self.first_doc


def _passthrough_early_bound(obj: Any, *_args: Any, **_kwargs: Any) -> Any:
    return obj


class _FakePreferences:
    """IModelDocExtension's document preferences, optionally refusing to keep one."""

    def __init__(self, *, sticky: bool = True) -> None:
        self.values: dict[int, Any] = {45: 1, 46: 50, 527: False}
        self.sticky = sticky

    def GetUserPreferenceInteger(self, preference: int, _option: int) -> int:
        return self.values[preference]

    def GetUserPreferenceToggle(self, preference: int, _option: int) -> bool:
        return self.values[preference]

    def SetUserPreferenceInteger(self, preference: int, _option: int, value: int) -> bool:
        if self.sticky:
            self.values[preference] = value
        return True

    def SetUserPreferenceToggle(self, preference: int, _option: int, value: bool) -> bool:
        self.values[preference] = value
        return True


def test_every_new_drawing_pins_precise_curve_quality(monkeypatch) -> None:
    monkeypatch.setattr(_drawing_common, "_early_bound", _passthrough_early_bound)
    preferences = _FakePreferences()
    adapter = SimpleNamespace(currentModel=SimpleNamespace(Extension=preferences))

    _drawing_common._pin_precise_curve_quality(adapter)

    # Custom wireframe resolution at its finest setting, high curve quality on.
    assert preferences.values == {45: 2, 46: 100, 527: True}

    dropped = SimpleNamespace(
        currentModel=SimpleNamespace(Extension=_FakePreferences(sticky=False))
    )
    with pytest.raises(RuntimeError, match="did not persist"):
        _drawing_common._pin_precise_curve_quality(dropped)


def test_new_project_drawing_disables_link_external_dim_text(monkeypatch) -> None:
    events: list[str] = []
    sw = _FakeSwApp(enabled=True, run_ok=True)
    sheet = SimpleNamespace(SetScale=lambda *_a: True)
    preferences = _FakePreferences()
    draw = SimpleNamespace(
        EditSheet=lambda: events.append("EditSheet"),
        GetCurrentSheet=lambda: sheet,
        ViewZoomtofit2=lambda: events.append("Zoom"),
        ForceRebuild3=lambda _top: True,
        Extension=preferences,
        ActiveView=SimpleNamespace(GetVisibleBox=lambda: (0, 0, 1010, 598), Scale2=2.1),
    )

    def _run_command(cmd: int, title: str) -> bool:
        events.append(f"RunCommand:{cmd}:{title}")
        sw.commands_run.append((cmd, title))
        return True

    sw.RunCommand = _run_command  # type: ignore[method-assign]
    adapter = SimpleNamespace(
        swApp=sw,
        currentModel=draw,
        _get_attr_or_call=lambda obj, name: getattr(obj, name)(),
    )

    monkeypatch.setattr(_drawing_common, "_early_bound", _passthrough_early_bound)
    monkeypatch.setattr(sw_type_info, "early_bound_or_flag", _passthrough_early_bound)
    monkeypatch.setattr(_drawing_common, "new_drawing", lambda *_a, **_k: draw)
    monkeypatch.setattr(_drawing_common, "set_units_mm", lambda *_a, **_k: None)
    monkeypatch.setattr(
        _drawing_common, "_pin_dimension_text_and_leader_style", lambda *_a, **_k: None
    )
    monkeypatch.setattr(_drawing_common, "_pin_annotation_ink", lambda *_a, **_k: None)
    monkeypatch.setattr(_drawing_common, "assert_asme_b_sheet", lambda *_a, **_k: None)
    monkeypatch.setattr(_drawing_common, "rebuild_drawing", lambda *_a, **_k: None)

    out_draw, out_sheet = _drawing_common.new_project_drawing(
        adapter, layout=DrawingLayout.LANDSCAPE
    )

    assert out_draw is draw
    assert out_sheet is sheet
    assert sw.commands_checked == [_drawing_common._SW_CMD_LINK_EXTERNAL_DIM_TEXT]
    assert sw.commands_run == [(_drawing_common._SW_CMD_LINK_EXTERNAL_DIM_TEXT, "")]
    assert events.index("EditSheet") < events.index("RunCommand:636:")
    # Curve quality is the document's own and set by the shared creation path.
    assert preferences.values[46] == 100


def test_disable_external_dim_text_link_fails_when_command_disabled_or_refused(
    monkeypatch,
) -> None:
    monkeypatch.setattr(sw_type_info, "early_bound_or_flag", _passthrough_early_bound)

    disabled = SimpleNamespace(swApp=_FakeSwApp(enabled=False, run_ok=True))
    with pytest.raises(RuntimeError, match="636.*not enabled"):
        _drawing_common._disable_external_dim_text_link(disabled)

    refused = SimpleNamespace(swApp=_FakeSwApp(enabled=True, run_ok=False))
    with pytest.raises(RuntimeError, match="failed to disable Link external dim text"):
        _drawing_common._disable_external_dim_text_link(refused)


def _make_dim_harness(
    monkeypatch,
    *,
    dirty_model_on_settext: bool,
    model_type: int = 1,
    already_dirty: bool = False,
) -> tuple[Any, Any, Any, _FakeDoc, _FakeDoc]:
    drw_doc = _FakeDoc("ch-amplitude-bar.SLDDRW", doc_type=3, dirty=False)
    model_doc = _FakeDoc(
        "ch-amplitude-bar.SLDPRT",
        doc_type=model_type,
        dirty=already_dirty,
        nxt=drw_doc,
    )
    sw = _FakeSwApp(first_doc=model_doc)
    texts: dict[int, str] = {}
    tol_type = [0]

    def _set_text(part: int, value: str) -> None:
        if part == 0:
            texts[1] = value
        else:
            texts[part] = value
        # Drawing itself always becomes dirty on SetText; referenced model only
        # becomes dirty if Link external dim text is enabled.
        drw_doc.dirty = True
        if dirty_model_on_settext:
            model_doc.dirty = True

    def _set_tol(kind: int) -> bool:
        tol_type[0] = kind
        # SetToleranceType legitimately touches the model dimension.
        model_doc.dirty = True
        return True

    model_dim = SimpleNamespace(
        SetToleranceType=_set_tol,
        GetToleranceType=lambda: tol_type[0],
    )
    display = SimpleNamespace(
        SetText=_set_text,
        GetText=lambda part: texts.get(part, ""),
        GetDimension=lambda: model_dim,
    )
    annotation = SimpleNamespace(GetSpecificAnnotation=lambda: display)
    adapter = SimpleNamespace(
        swApp=sw,
        _attempt=lambda fn, default=None: fn(),
    )
    monkeypatch.setattr(sw_type_info, "early_bound_or_flag", _passthrough_early_bound)
    monkeypatch.setattr(_drawing_dimensions, "_early_bound", _passthrough_early_bound)
    monkeypatch.setattr(
        _drawing_dimensions, "dimension_name", lambda _adapter, _ann: "TopPinDia"
    )
    monkeypatch.setattr(
        _drawing_dimensions, "rebuild_drawing", lambda *_a, **_k: None
    )
    return adapter, annotation, display, model_doc, drw_doc


@pytest.mark.parametrize(
    "invoke",
    [
        lambda a, ann, _d: _drawing_dimensions.set_dimension_callouts(
            a, [ann], {"TopPinDia": "REAM THRU"}
        ),
        lambda a, ann, _d: _drawing_dimensions.set_dimension_text(
            a, [ann], {"TopPinDia": "M6x1"}
        ),
        lambda a, ann, _d: _drawing_dimensions.set_reference_dimension(
            a, ann, label="TopPinDia"
        ),
        lambda a, ann, _d: _drawing_dimensions.set_reference_dimensions(
            a, [ann], ["TopPinDia"]
        ),
        lambda a, ann, _d: _drawing_dimensions.set_dimension_suffixes(
            a, [ann], {"TopPinDia": " REAM"}
        ),
        lambda a, _ann, d: _drawing_dimensions.set_basic_dimension(
            a, d, label="TopPinDia"
        ),
    ],
    ids=[
        "set_dimension_callouts",
        "set_dimension_text",
        "set_reference_dimension",
        "set_reference_dimensions",
        "set_dimension_suffixes",
        "set_basic_dimension",
    ],
)
def test_settext_helpers_reject_model_write_through_and_pass_when_clean(
    monkeypatch, invoke
) -> None:
    # Clean model stays clean during SetText (drawing dirtying is allowed;
    # set_basic_dimension's subsequent SetToleranceType may dirty the model).
    adapter, ann, disp, _model, drw = _make_dim_harness(
        monkeypatch, dirty_model_on_settext=False
    )
    invoke(adapter, ann, disp)
    assert drw.dirty is True

    # Clean part/assembly flipping GetSaveFlag() False -> True during SetText fails loud.
    adapter_bad, ann_bad, disp_bad, _model_bad, _drw_bad = _make_dim_harness(
        monkeypatch, dirty_model_on_settext=True, model_type=2
    )
    with pytest.raises(RuntimeError, match="GetSaveFlag False -> True"):
        invoke(adapter_bad, ann_bad, disp_bad)


def test_guard_ignores_already_dirty_model_and_detects_looping_getnext(
    monkeypatch,
) -> None:
    adapter, ann, _disp, model, _drw = _make_dim_harness(
        monkeypatch, dirty_model_on_settext=True, already_dirty=True
    )
    _drawing_dimensions.set_dimension_callouts(
        adapter, [ann], {"TopPinDia": "REAM THRU"}
    )
    assert model.dirty is True

    loop = _FakeDoc("loop.SLDPRT", doc_type=1, dirty=False)
    loop._next = loop
    monkeypatch.setattr(_drawing_dimensions, "_MAX_RESIDENT_DOCS", 3)
    with pytest.raises(RuntimeError, match="GetNext never ended"):
        _drawing_dimensions._clean_resident_models(
            SimpleNamespace(swApp=_FakeSwApp(first_doc=loop))
        )

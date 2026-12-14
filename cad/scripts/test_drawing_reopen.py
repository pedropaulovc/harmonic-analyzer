"""Offline tests for ``_drawing_reopen`` (#4558)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _drawing_reopen as reopen  # noqa: E402
from _drawing_common import DrawingLayout, DrawingOutputs  # noqa: E402


class _FakeDoc:
    def __init__(self, title: str, *, doc_type: int = 1) -> None:
        self._title = title
        self._doc_type = doc_type
        self._next: _FakeDoc | None = None

    def GetTitle(self) -> str:
        return self._title

    def GetType(self) -> int:
        return self._doc_type

    def GetNext(self) -> _FakeDoc | None:
        return self._next


class _FakeApp:
    def __init__(
        self,
        active: list[_FakeDoc] | None = None,
        hidden: list[_FakeDoc] | None = None,
        *,
        stall_title: str | None = None,
        referenced_part_title: str | None = None,
    ) -> None:
        self.active = list(active or [])
        self.hidden = list(hidden or [])
        self.stall_title = stall_title
        self.referenced_part_title = referenced_part_title
        self.closed: list[str] = []
        self.close_all_called = False

    @property
    def ActiveDoc(self) -> _FakeDoc | None:
        return self.active[-1] if self.active else None

    @property
    def IActiveDoc2(self) -> _FakeDoc | None:
        # Mirrors win32com IDispatch behavior: IActiveDoc2 is write-only.
        raise RuntimeError("Unable to read write-only property.")

    def _all_docs(self) -> list[_FakeDoc]:
        docs = [*self.active, *self.hidden]
        for idx, doc in enumerate(docs):
            doc._next = docs[idx + 1] if idx + 1 < len(docs) else None
        return docs

    def GetFirstDocument(self) -> _FakeDoc | None:
        docs = self._all_docs()
        return docs[0] if docs else None

    def IsSame(self, first: object, second: object) -> int:
        # Mirrors SolidWorks COM: calling IsSame on a closed document disconnects.
        open_docs = (*self.active, *self.hidden)
        if first not in open_docs or second not in open_docs:
            raise RuntimeError("Object is not connected to server")
        return int(first is second)

    def CloseDoc(self, title: str) -> None:
        self.closed.append(title)
        if title == self.stall_title:
            return
        # Mirrors SolidWorks CloseDoc: a part referenced by an open drawing
        # stays loaded in memory until the drawing closes first.
        if title == self.referenced_part_title and any(
            doc.GetType() == 3 for doc in (*self.active, *self.hidden)
        ):
            return
        if self.active and self.active[-1].GetTitle() == title:
            self.active.pop()
            return
        for idx, doc in enumerate(self.hidden):
            if doc.GetTitle() == title:
                self.hidden.pop(idx)
                return

    def CloseAllDocuments(self, _include_unsaved: bool) -> bool:
        self.close_all_called = True
        return True


def _make_adapter(app: _FakeApp, *, open_fn=None) -> SimpleNamespace:
    def attempt(fn, default=None):
        try:
            return fn()
        except Exception:
            return default

    return SimpleNamespace(
        swApp=app,
        currentModel=object(),
        _attempt=attempt,
        open_model=open_fn or (lambda _path: SimpleNamespace(is_success=True)),
    )


def _outputs(tmp_path: Path) -> DrawingOutputs:
    return DrawingOutputs(
        slddrw=tmp_path / "part.SLDDRW",
        pdf=tmp_path / "part.pdf",
        png=tmp_path / "part.png",
    )


def test_reopen_happy_path_runs_finalize_once_and_cleans_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _FakeApp(
        active=[_FakeDoc("part.SLDPRT", doc_type=1), _FakeDoc("part - Sheet1", doc_type=3)],
        hidden=[_FakeDoc("helper.SLDPRT", doc_type=1)],
        referenced_part_title="part.SLDPRT",
    )
    events: list[str] = []
    adapter = _make_adapter(
        app,
        open_fn=lambda path: (
            events.append(f"open:{Path(path).name}"),
            SimpleNamespace(is_success=True),
        )[1],
    )
    outputs = _outputs(tmp_path)
    staging = tmp_path / ".part.reopen.SLDDRW"

    monkeypatch.setattr(reopen, "_early_bound", lambda obj, _iface: obj)
    monkeypatch.setattr(
        reopen, "rebuild_drawing", lambda _a, *, label: events.append(f"rebuild:{label}")
    )

    def fake_save(_a, path: str, **_kwargs):
        Path(path).write_bytes(b"staged")
        events.append(f"save:{Path(path).name}")
        return {"drawing": path}

    monkeypatch.setattr(reopen, "save_drawing", fake_save)
    monkeypatch.setattr(reopen, "check", lambda label, _res: events.append(f"check:{label}"))

    def fake_finalize(_a, out: DrawingOutputs, **kwargs):
        events.append(
            f"finalize:{out.slddrw.name}:notes={kwargs['redundant_note_substrings']}:"
            f"expected={kwargs['expected_redundant_notes']}:checks={len(kwargs['settled_checks'])}"
        )
        for fn in kwargs["settled_checks"]:
            fn()
        out.slddrw.write_bytes(b"final")
        return {"drawing": str(out.slddrw), "pdf": str(out.pdf), "png": str(out.png)}

    monkeypatch.setattr(reopen, "finalize_drawing", fake_finalize)

    result = reopen.reopen_and_finalize_drawing(
        adapter,
        outputs,
        pdf_title="Test",
        layout=DrawingLayout.LANDSCAPE,
        scale=(2, 1),
        redundant_note_substrings=("Tapped Hole",),
        expected_redundant_notes=1,
        prepare_reopened=lambda _a: (lambda: events.append("settled_check_ran"),),
    )

    assert result["drawing"] == str(outputs.slddrw)
    assert outputs.slddrw.read_bytes() == b"final"
    assert not staging.exists()
    assert app.closed == ["part - Sheet1", "part.SLDPRT", "helper.SLDPRT"]
    assert not app.close_all_called
    assert events == [
        "rebuild:settle part before reopen",
        "save:.part.reopen.SLDDRW",
        "open:.part.reopen.SLDDRW",
        "check:reopen saved part drawing",
        "finalize:part.SLDDRW:notes=('Tapped Hole',):expected=1:checks=1",
        "settled_check_ran",
    ]


def test_close_hidden_documents_closes_drawings_before_referenced_parts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _FakeApp(
        hidden=[
            _FakeDoc("part.SLDPRT", doc_type=1),
            _FakeDoc("part - Sheet1", doc_type=3),
        ],
        referenced_part_title="part.SLDPRT",
    )
    adapter = _make_adapter(app)
    monkeypatch.setattr(reopen, "_early_bound", lambda obj, _iface: obj)

    reopen.close_open_documents(adapter)
    assert app.closed == ["part - Sheet1", "part.SLDPRT"]
    assert not app.close_all_called


def test_reopen_preserves_primary_error_and_existing_output_when_cleanup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _FakeApp(active=[_FakeDoc("part - Sheet1", doc_type=3)])
    adapter = _make_adapter(app)
    outputs = _outputs(tmp_path)
    outputs.slddrw.write_bytes(b"previous-good-slddrw")
    staging = tmp_path / ".part.reopen.SLDDRW"

    monkeypatch.setattr(reopen, "_early_bound", lambda obj, _iface: obj)
    monkeypatch.setattr(reopen, "rebuild_drawing", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        reopen,
        "save_drawing",
        lambda _a, path, **_kw: (Path(path).write_bytes(b"staged"), {"drawing": path})[1],
    )
    monkeypatch.setattr(reopen, "check", lambda *_a: None)

    def fail_finalize(*_a, **_kw):
        app.active = [_FakeDoc("")]
        raise ValueError("primary finalize failure")

    monkeypatch.setattr(reopen, "finalize_drawing", fail_finalize)

    real_unlink = Path.unlink

    def locked_unlink(self: Path, missing_ok: bool = False) -> None:
        if self == staging:
            raise PermissionError("file locked by wedged seat")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", locked_unlink)

    with pytest.raises(ValueError, match="primary finalize failure") as exc_info:
        reopen.reopen_and_finalize_drawing(
            adapter, outputs, pdf_title="Test", layout=DrawingLayout.LANDSCAPE
        )

    assert any("reopen staging cleanup failed" in note for note in exc_info.value.__notes__)
    assert outputs.slddrw.read_bytes() == b"previous-good-slddrw"
    assert not app.close_all_called


def test_close_open_documents_refuses_empty_title_without_close_all() -> None:
    app = _FakeApp(active=[_FakeDoc("")])
    adapter = _make_adapter(app)
    with pytest.raises(RuntimeError, match="empty title"):
        reopen.close_open_documents(adapter)
    assert app.closed == []
    assert not app.close_all_called


def test_close_open_documents_detects_no_progress_without_close_all() -> None:
    app = _FakeApp(active=[_FakeDoc("stuck - Sheet1", doc_type=3)], stall_title="stuck - Sheet1")
    adapter = _make_adapter(app)
    with pytest.raises(RuntimeError, match="CloseDoc made no progress"):
        reopen.close_open_documents(adapter)
    assert app.closed == ["stuck - Sheet1"]
    assert not app.close_all_called


def test_close_open_documents_detects_hidden_no_progress_without_close_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _FakeApp(hidden=[_FakeDoc("stuck.SLDPRT", doc_type=1)], stall_title="stuck.SLDPRT")
    adapter = _make_adapter(app)
    monkeypatch.setattr(reopen, "_early_bound", lambda obj, _iface: obj)
    with pytest.raises(RuntimeError, match="CloseDoc made no progress"):
        reopen.close_open_documents(adapter)
    assert app.closed == ["stuck.SLDPRT"]
    assert not app.close_all_called

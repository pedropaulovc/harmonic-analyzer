"""Reopen a saved drawing from disk before finalizing PDF/PNG export (#4558).

SolidWorks computes slightly different section-view hatch boundary clipping
between initial ``CreateSectionViewAt5`` creation and deserializing the saved
``.SLDDRW`` via ``OpenDoc6``, while subsequent reopens match the first reopened
state identically. Saving only the ``.SLDDRW`` to a sibling staging file,
closing resident documents safely, reopening that staging file, and running
``finalize_drawing`` once produces deterministic post-open PDF/PNG artifacts
without altering material hatch patterns or re-keying unaffected drawings.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import save_drawing

from _check import check
from _com import _early_bound, _read_member
from _drawing_common import (
    DrawingLayout,
    DrawingOutputs,
    finalize_drawing,
    rebuild_drawing,
)
import _telemetry

_MAX_CLOSE_ITERATIONS = 50


def _list_resident_documents(app: Any) -> list[Any]:
    get_first = getattr(app, "GetFirstDocument", None)
    if not callable(get_first):
        return []
    docs: list[Any] = []
    doc = get_first()
    for _ in range(_MAX_CLOSE_ITERATIONS):
        if doc is None:
            return docs
        doc = _early_bound(doc, "IModelDoc2")
        docs.append(doc)
        doc = doc.GetNext()
    raise RuntimeError(
        f"GetFirstDocument/GetNext exceeded {_MAX_CLOSE_ITERATIONS} documents"
    )


def _close_title(
    app: Any,
    doc: Any,
    *,
    span_prefix: str,
    closed_titles: set[str],
) -> str:
    title = str(_read_member(doc, "GetTitle") or "")
    if not title:
        raise RuntimeError(
            "resident document has an empty title; refusing CloseDoc('')"
        )
    if title in closed_titles:
        raise RuntimeError(
            f"CloseDoc made no progress: {title!r} is still resident"
        )
    with _telemetry.span(f"{span_prefix} {title}", document=title):
        app.CloseDoc(title)
    closed_titles.add(title)
    return title


def close_open_documents(adapter: Any) -> None:
    """Close every resident document by title without calling CloseAllDocuments.

    Uses IDispatch-readable ``ISldWorks.ActiveDoc`` (``IActiveDoc2`` is
    write-only under win32com) and then walks ``GetFirstDocument``/``GetNext``
    closing drawings before assemblies before parts so referenced models are
    unloaded cleanly. Each ``CloseDoc`` runs inside a telemetry span and
    verifies strict progress rather than falling through to modal-prone
    ``CloseAllDocuments(True)``.
    """
    app = adapter.swApp
    closed_titles: set[str] = set()

    def read_active() -> Any:
        return adapter._attempt(
            lambda: _read_member(app, "ActiveDoc"), default=None
        )

    for _ in range(_MAX_CLOSE_ITERATIONS):
        doc = read_active()
        if doc is None:
            break
        title = _close_title(
            app, doc, span_prefix="drawing.reopen.close", closed_titles=closed_titles
        )
        after = read_active()
        if after is None:
            break
        # Never pass ``doc`` back into COM after CloseDoc: a closed IModelDoc2
        # disconnects from the server (CO_E_OBJNOTCONNECTED). Compare by title.
        after_title = str(_read_member(after, "GetTitle") or "")
        if after_title == title:
            raise RuntimeError(
                f"CloseDoc made no progress: {title!r} remained active after CloseDoc"
            )
    else:
        raise RuntimeError(
            f"CloseDoc exceeded {_MAX_CLOSE_ITERATIONS} iterations on active documents"
        )

    for _ in range(_MAX_CLOSE_ITERATIONS):
        residents = _list_resident_documents(app)
        if not residents:
            return
        # Close referencing parents (drawing=3, assembly=2) before parts (1):
        # CloseDoc on a referenced part keeps its model data loaded in memory.
        target = max(
            residents,
            key=lambda item: int(_read_member(item, "GetType") or 0),
        )
        title = _close_title(
            app,
            target,
            span_prefix="drawing.reopen.close_hidden",
            closed_titles=closed_titles,
        )
        remaining = _list_resident_documents(app)
        if len(remaining) >= len(residents):
            raise RuntimeError(
                f"CloseDoc made no progress: {title!r} remained open after CloseDoc"
            )
    raise RuntimeError(
        f"CloseDoc exceeded {_MAX_CLOSE_ITERATIONS} iterations on hidden documents"
    )


def reopen_and_finalize_drawing(
    adapter: Any,
    outputs: DrawingOutputs,
    *,
    pdf_title: str,
    layout: DrawingLayout,
    scale: tuple[float, float] = (1.0, 1.0),
    redundant_note_substrings: Sequence[str] = (),
    expected_redundant_notes: int | range = 0,
    prepare_reopened: Callable[[Any], Sequence[Callable[[], None]]] | None = None,
) -> dict[str, str]:
    """Save the authored sheet to a staging `.SLDDRW`, reopen it, and finalize once.

    ``outputs.slddrw`` is never moved or overwritten until the single
    ``finalize_drawing`` call on the reopened document succeeds. ``finally:``
    cleanup is guarded so secondary cleanup errors attach a note instead of
    masking a primary build failure.
    """
    stem = outputs.slddrw.stem
    staging = outputs.slddrw.with_name(f".{stem}.reopen.SLDDRW")
    primary_exc: BaseException | None = None
    try:
        rebuild_drawing(adapter, label=f"settle {stem} before reopen")
        with _telemetry.span("drawing.reopen.stage_save", stem=stem):
            save_drawing(adapter, str(staging))
        close_open_documents(adapter)
        check(f"reopen saved {stem} drawing", adapter.open_model(str(staging)))
        settled_checks = (
            tuple(prepare_reopened(adapter)) if prepare_reopened is not None else ()
        )
        return finalize_drawing(
            adapter,
            outputs,
            pdf_title=pdf_title,
            scale=scale,
            layout=layout,
            redundant_note_substrings=redundant_note_substrings,
            expected_redundant_notes=expected_redundant_notes,
            settled_checks=settled_checks,
        )
    except BaseException as exc:
        primary_exc = exc
        raise
    finally:
        if staging.exists():
            try:
                staging.unlink()
            except OSError as unlink_exc:
                try:
                    close_open_documents(adapter)
                    staging.unlink(missing_ok=True)
                except Exception as cleanup_exc:
                    if primary_exc is not None:
                        primary_exc.add_note(
                            f"reopen staging cleanup failed for {staging}: "
                            f"{cleanup_exc!r} (after {unlink_exc!r})"
                        )
                    else:
                        raise RuntimeError(
                            f"reopen staging cleanup failed for {staging}: "
                            f"{cleanup_exc!r} (after {unlink_exc!r})"
                        ) from cleanup_exc

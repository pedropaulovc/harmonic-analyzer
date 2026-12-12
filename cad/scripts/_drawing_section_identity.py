"""Plain drawing-section identity helpers shared across part and assembly drawings.

Kept separate from ``_drawing_balloons.py`` so single-part drawings that need to
re-resolve a section view across SOLIDWORKS rebuilds do not pull the assembly
ballooning and ray-pick closure into their file-granular recipe cache keys.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from _com import _early_bound


@dataclass(frozen=True)
class _SectionVisibilityIdentity:
    document_path: str
    document_title: str
    sheet_name: str
    view_name: str


def _section_views(model: Any, *, label: str):
    sheets = _early_bound(model, "IDrawingDoc").GetViews()
    if not isinstance(sheets, (tuple, list)):
        raise RuntimeError(f"{label}: drawing sheet inventory is unreadable")
    for sheet in sheets:
        if not isinstance(sheet, (tuple, list)) or not sheet:
            raise RuntimeError(f"{label}: drawing view inventory is unreadable")
        sheet_name = _early_bound(sheet[0], "IView").GetName2()
        if not isinstance(sheet_name, str) or not sheet_name:
            raise RuntimeError(f"{label}: drawing sheet has no stable name")
        for raw in sheet[1:]:
            candidate = _early_bound(raw, "IView")
            if int(candidate.Type) == 2:
                yield sheet_name, candidate


def _resolve_section_visibility_view(
    app: Any, identity: _SectionVisibilityIdentity, *, label: str
) -> tuple[Any, Any]:
    """Resolve fresh proxies, including unsaved drawings with an empty path."""
    documents = app.GetDocuments()
    if not isinstance(documents, (tuple, list)):
        raise RuntimeError(f"{label}: open document inventory is unreadable")
    matches = []
    for raw in documents:
        document = _early_bound(raw, "IModelDoc2")
        if int(document.GetType()) != 3:
            continue
        if (document.GetPathName(), document.GetTitle()) == (
            identity.document_path,
            identity.document_title,
        ):
            matches.append(document)
    if len(matches) != 1:
        raise RuntimeError(
            f"{label}: expected one current drawing for {identity!r}; found {len(matches)}"
        )
    document = matches[0]
    views = [
        candidate
        for sheet_name, candidate in _section_views(document, label=label)
        if sheet_name == identity.sheet_name and candidate.GetName2() == identity.view_name
    ]
    if len(views) != 1:
        raise RuntimeError(
            f"{label}: expected one current section for {identity!r}; found {len(views)}"
        )
    return document, views[0]


def _section_visibility_identity(
    app: Any, model: Any, view: Any, *, label: str
) -> _SectionVisibilityIdentity:
    """Prove a unique plain identity before a command can invalidate wrappers."""
    path, title, name = model.GetPathName(), model.GetTitle(), view.GetName2()
    if not isinstance(path, str) or any(
        not isinstance(value, str) or not value for value in (title, name)
    ):
        raise RuntimeError(f"{label}: drawing or section identity is unreadable")
    matches = []
    for sheet_name, candidate in _section_views(model, label=label):
        if candidate.GetName2() != name:
            continue
        comparison = app.IsSame(candidate, view)
        if type(comparison) is not int or comparison not in (0, 1):
            raise RuntimeError(
                f"{label}: section identity comparison is unreadable: {comparison!r}"
            )
        if comparison == 1:
            matches.append(_SectionVisibilityIdentity(path, title, sheet_name, name))
    if len(matches) != 1:
        raise RuntimeError(
            f"{label}: expected one native section identity; found {len(matches)}"
        )
    identity = matches[0]
    current_model, current_view = _resolve_section_visibility_view(
        app, identity, label=label
    )
    for current, expected in ((current_model, model), (current_view, view)):
        comparison = app.IsSame(current, expected)
        if type(comparison) is not int or comparison != 1:
            raise RuntimeError(
                f"{label}: section identity resolved to a different native object"
            )
    return identity

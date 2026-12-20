"""The sheet note that states a Hole Wizard pocket's band (#4643).

A Hole Wizard counterbore or countersink prints its diameter and depth in the
wizard's standard three-place form. By the title block three places read
``.XXX ±.005``, while every guard, the feature export and the traveler hold
those pockets to the ``.XX`` grade (``_wizard_pocket_band``; owner rulings
2026-11-25). The print says so itself: a sheet that carries such a callout
carries one note naming the band, the sheet's own ``.XX`` row (owner ruling
2026-12-19: a note on the sheet, not a title-block row).

The note is derived from the callouts the finished sheet carries: a pocket
variable that prints its own band, or prints at another place count, needs no
note and gets none.
"""

from __future__ import annotations

from typing import Any, Iterable

import _telemetry
from _com import _early_bound
from solidworks_mcp.adapters.solidworks.drawing import add_note

_TOL_NONE = 0  # swTolType_e.swTolNONE
# The wizard's standard place count, the one the title block reads as ±.005:
# set outright, or left at the callout's default (Precision reads -1).
_UNBANDED_PLACES = (3, -1)
# swDimensionTextParts_e definitions: prefix, suffix, callout above, below.
_DEFINITION_PARTS = (5, 6, 7, 8)
# Pocket length variables: the callout word and the size each prints. A
# countersink's angle (``hw-cskang``) is not a length and takes the title
# block's angular row.
_POCKET_VARIABLES = {
    "hw-cbdia": ("CBORE", "DIA"),
    "hw-cbdepth": ("CBORE", "DEPTH"),
    "hw-cskdia": ("CSK", "DIA"),
}


def wizard_pocket_note_text(variables: Iterable[str], band: str) -> str:
    """The note for a sheet whose unbanded pocket variables are ``variables``:
    it names exactly the sizes the sheet leaves to ``band``, the title block's
    ``.XX`` row as printed (``±.01``)."""
    sizes: dict[str, set[str]] = {}
    for name in variables:
        word, size = _POCKET_VARIABLES[name]
        sizes.setdefault(word, set()).add(size)
    if not sizes:
        raise ValueError("no Hole Wizard pocket variable to note")

    def sized(found: set[str]) -> str:
        return " AND ".join(size for size in ("DIA", "DEPTH") if size in found)

    words = sorted(sizes)
    if len({frozenset(found) for found in sizes.values()}) == 1:
        return f"{' / '.join(words)} {sized(sizes[words[0]])} {band}"
    return ", ".join(f"{word} {sized(sizes[word])}" for word in words) + f" {band}"


def _callout_variable(raw: Any) -> Any:
    """``ICalloutVariable`` late bound: the array holds the subtype's
    interface, which does not carry the base members by early binding."""
    from win32com.client.dynamic import Dispatch as dynamic_dispatch  # noqa: PLC0415

    return dynamic_dispatch(raw._oleobj_)


def unbanded_wizard_pockets(views: Iterable[Any]) -> list[tuple[str, str]]:
    """``(view name, variable)`` for every Hole Wizard pocket length that
    ``views`` print at three places with no band of its own."""
    found: list[tuple[str, str]] = []
    for raw_view in views:
        view = _early_bound(raw_view, "IView")
        stage = f"view {view.Name!r}: GetDisplayDimensions"
        try:
            for raw in view.GetDisplayDimensions() or ():
                stage = f"view {view.Name!r}: IsHoleCallout"
                display = _early_bound(raw, "IDisplayDimension")
                if not display.IsHoleCallout():
                    continue
                stage = f"view {view.Name!r}: callout definition text"
                printed = "\n".join(
                    str(display.GetText(part) or "") for part in _DEFINITION_PARTS
                )
                # A callout that prints no pocket size has no pocket to band;
                # a hand-written one (``<MOD-DIAM> REAM THRU``) has no wizard
                # variables at all and the read raises on it.
                if not any(f"<{name}>" in printed for name in _POCKET_VARIABLES):
                    continue
                seen: list[str] = []
                stage = f"view {view.Name!r}: GetHoleCalloutVariables ({printed!r})"
                for raw_variable in display.GetHoleCalloutVariables() or ():
                    variable = _callout_variable(raw_variable)
                    name = str(variable.VariableName)
                    stage = f"view {view.Name!r}: variable {name}"
                    if name not in _POCKET_VARIABLES or f"<{name}>" not in printed:
                        continue
                    length = _early_bound(raw_variable, "ICalloutLengthVariable")
                    band, places = int(variable.ToleranceType), int(length.Precision)
                    seen.append(f"{name}(tol {band}, {places} pl)")
                    if band == _TOL_NONE and places in _UNBANDED_PLACES:
                        found.append((str(view.Name), name))
                _telemetry.event(
                    "drawing.wizard_pocket_callout",
                    view=str(view.Name),
                    variables=";".join(seen),
                    definition=printed,
                )
        except Exception as error:
            error.add_note(f"Hole Wizard pocket read failed at {stage}")
            raise
    return found


@_telemetry.traced("drawing.wizard_pocket_note", label_param="sheet_name")
def note_wizard_pocket_band(
    adapter: Any,
    views: Iterable[Any],
    *,
    sheet_name: str,
    band: str,
    note_xy: tuple[float, float] | None,
) -> Any | None:
    """Add the band note to the active sheet when its callouts need one.

    ``band`` is the sheet's ``.XX`` row as its title block prints it;
    ``note_xy`` is the recipe's place for the note (sheet metres, its upper
    left). A sheet with unbanded pockets and no place, or a place and no
    unbanded pocket, fails: the note follows the callouts, never the recipe.
    """
    pockets = unbanded_wizard_pockets(views)
    _telemetry.annotate(
        pockets=len(pockets),
        variables=";".join(f"{view}:{name}" for view, name in pockets),
        placed=note_xy is not None,
    )
    if not pockets:
        if note_xy is not None:
            raise RuntimeError(
                f"sheet {sheet_name!r} has a Hole Wizard pocket note position but no "
                "counterbore or countersink callout printing an unbanded three-place size"
            )
        return None
    text = wizard_pocket_note_text((name for _view, name in pockets), band)
    if note_xy is None:
        raise RuntimeError(
            f"sheet {sheet_name!r} prints Hole Wizard pocket sizes at three places with "
            f"no band ({pockets!r}) and has no place for the note {text!r}: pass "
            "wizard_pocket_note_xy to finalize_drawing"
        )
    # The note belongs to the sheet, not to the last view a callout used.
    drawing = _early_bound(adapter.currentModel, "IDrawingDoc")
    drawing.ActivateView("")
    if drawing.ActiveDrawingView is not None:
        raise RuntimeError(
            f"sheet {sheet_name!r}: cannot leave view context to add the note {text!r}"
        )
    note = add_note(adapter, text, note_xy[0], note_xy[1])
    if note is None:
        raise RuntimeError(f"sheet {sheet_name!r}: failed to add the note {text!r}")
    # add_note only warns when the position does not take.
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    placed = annotation.GetPosition()
    if placed is None or max(abs(placed[0] - note_xy[0]), abs(placed[1] - note_xy[1])) > 1e-6:
        raise RuntimeError(
            f"sheet {sheet_name!r}: the note {text!r} is at {placed!r}, not {note_xy!r}"
        )
    return note

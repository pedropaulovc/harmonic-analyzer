"""Native AWS A2.4 weld symbols on drawing views.

Separate module so edits affect only the recipes that print a weldment.

``add_weld_symbol`` selects the joint's model edge (or a view sketch segment
drawn on a joint the single-body model merges away), inserts the native
``IWeldSymbol`` on it, sets each side's size, groove and contour, the
all-around flag and the tail, parks the symbol, and reads all of it back
after the rebuild: a symbol that lost a text or its leader fails the build.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import view_name
from solidworks_mcp.adapters.sw_type_info import constant

from _com import _early_bound
from _drawing_common import rebuild_drawing
import _telemetry

# swWeldSymbolContourTypes_e.
CONTOUR_NONE = 1
CONTOUR_FLAT = 2
# swWeldSymbolSymmetric_e.swWeldSymmetric: the same symbol both sides.
_SYMMETRIC = 1
# A one-sided symbol: the enum's 2 and 3 put ISO 2553's dashed
# identification line above or below the reference line, and a symbol the
# API inserts keeps one even under the ANSI base standard (farm runs
# 20261202T220956944Z and 20261204T214208304Z: the standard read back ANSI,
# the sheet printed the dashed line).  0, outside the enum, is the AWS form
# with no identification line; the symbol's readback records what it kept.
_NO_IDENTIFICATION_LINE = 0
# swWeldSymbolTextTypes_e: (left text, symbol) above and below the line.
_TEXT_INDEX = {True: (1, 2), False: (5, 6)}
# The ANSI weld library in gtol.sym is #AWLD; SolidWorks names a library
# symbol <LIB-NAME> in annotation text and the bare NAME in its weld
# dialog.  Each form is tried in turn and the one the symbol reads back
# stays (the API documents neither).
_SYMBOL_FORMS = ("<AWLD-{name}>", "{name}")


@dataclass(frozen=True)
class WeldSide:
    """One side of the reference line: ``size`` (the left text), the #AWLD
    ``groove`` name (FILL, GBVL, ...) and its contour."""

    size: str
    groove: str
    contour: int = CONTOUR_NONE


def _select(adapter: Any, view: Any, entity: Any, interface: str, *, label: str) -> None:
    draw = adapter.currentModel
    if not _early_bound(draw, "IDrawingDoc").ActivateView(view_name(adapter, view)):
        raise RuntimeError(f"{label}: failed to activate the view")
    draw.ClearSelection2(True)
    manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    data = manager.CreateSelectData()
    data.View = view
    if not bool(_early_bound(entity, interface).Select4(False, data)):
        raise RuntimeError(f"{label}: failed to select the joint's {interface}")
    if int(manager.GetSelectedObjectCount2(-1)) != 1:
        raise RuntimeError(f"{label}: the joint selection does not hold one entity")


def _set_side(symbol: Any, top: bool, side: WeldSide, *, label: str) -> str:
    """Set one side's texts; returns the symbol form the weld kept."""
    left_index, symbol_index = _TEXT_INDEX[top]
    tried = []
    for form in _SYMBOL_FORMS:
        text = form.format(name=side.groove)
        if not symbol.SetText(top, side.size, text, "", "", side.contour):
            tried.append(f"{text!r} refused")
            continue
        kept = (str(symbol.GetText(left_index) or ""), str(symbol.GetText(symbol_index) or ""))
        if kept == (side.size, text):
            return text
        tried.append(f"{text!r} read back {kept!r}")
    raise RuntimeError(f"{label}: no symbol form held the {side.groove} side: {tried}")


def _ansi_weld_standard(draw: Any, *, label: str) -> None:
    """Hold the drawing's base weld symbol standard at ANSI: under any other
    a one-sided symbol draws ISO 2553's dashed identification line, which an
    AWS A2.4 reader cannot place (machinist review, farm run
    20261202T220956944Z)."""
    extension = _early_bound(draw.Extension, "IModelDocExtension")
    preference = constant("swDetailingDimensionStandard")
    option = constant("swDetailingWeldSymbol")
    ansi = constant("swDetailingStandardANSI")
    before = int(extension.GetUserPreferenceInteger(preference, option))
    if before != ansi:
        if not extension.SetUserPreferenceInteger(preference, option, ansi):
            raise RuntimeError(f"{label}: the ANSI weld symbol standard was refused")
        if int(extension.GetUserPreferenceInteger(preference, option)) != ansi:
            raise RuntimeError(f"{label}: the weld symbol standard reads back non-ANSI")
    _telemetry.info(f"{label} weld symbol standard", before=before, ansi=ansi)


@_telemetry.traced("drawing.weld_symbol", label_param="label")
def add_weld_symbol(
    adapter: Any,
    view: Any,
    *,
    entity: Any,
    interface: str,
    symbol_xy: tuple[float, float],
    arrow_side: WeldSide,
    other_side: WeldSide | None,
    all_around: bool,
    tail: str,
    label: str,
) -> Any:
    """One weld symbol on ``entity`` (``interface`` ``IEntity`` for a model
    edge, ``ISketchSegment`` for a view sketch line), its reference line's
    near end at ``symbol_xy`` (sheet m).  ``other_side`` equal to
    ``arrow_side`` prints the symmetric both-sides symbol."""
    _select(adapter, view, entity, interface, label=label)
    draw = adapter.currentModel
    _ansi_weld_standard(draw, label=label)
    raw = draw.InsertWeldSymbol3()
    draw.ClearSelection2(True)
    if raw is None:
        raise RuntimeError(f"{label}: InsertWeldSymbol3 returned no symbol")
    symbol = _early_bound(raw, "IWeldSymbol")
    kept = {"arrow": _set_side(symbol, False, arrow_side, label=label)}
    symmetric_before = int(symbol.GetSymmetric())
    if other_side is not None:
        kept["other"] = _set_side(symbol, True, other_side, label=label)
        if other_side == arrow_side and not symbol.SetSymmetric(_SYMMETRIC):
            raise RuntimeError(f"{label}: the symmetric both-sides form was refused")
    else:
        kept["identification_line_cleared"] = bool(
            symbol.SetSymmetric(_NO_IDENTIFICATION_LINE)
        )
    if not symbol.SetPeripheral(all_around):
        raise RuntimeError(f"{label}: the all-around flag was refused")
    if not symbol.SetProcess(bool(tail), tail, False):
        raise RuntimeError(f"{label}: the tail {tail!r} was refused")
    annotation = _early_bound(symbol.GetAnnotation(), "IAnnotation")
    if not annotation.SetPosition2(symbol_xy[0], symbol_xy[1], 0.0):
        raise RuntimeError(f"{label}: failed to park the symbol at {symbol_xy}")
    rebuild_drawing(adapter, label=label)
    readback = {
        "arrow": (str(symbol.GetText(5) or ""), str(symbol.GetText(6) or "")),
        "other": (str(symbol.GetText(1) or ""), str(symbol.GetText(2) or "")),
        "tail": str(symbol.GetText(9) or ""),
        "all_around": bool(symbol.GetPeripheral()),
        "attached": bool(symbol.IsAttached()),
        "leaders": int(symbol.GetLeaderCount()),
        "entities": int(annotation.GetAttachedEntityCount3()),
        "position": tuple(float(value) for value in annotation.GetPosition() or ()),
        "symmetric": (symmetric_before, int(symbol.GetSymmetric())),
        "lines": int(symbol.GetLineCount()),
    }
    _telemetry.info(f"{label} weld symbol", kept=kept, readback=readback)
    expected_other = (
        (other_side.size, kept["other"]) if other_side is not None else ("", "")
    )
    if (
        readback["arrow"] != (arrow_side.size, kept["arrow"])
        or readback["other"] != expected_other
        or readback["tail"] != tail
        or readback["all_around"] != all_around
        or readback["leaders"] < 1
        or readback["entities"] != 1
    ):
        raise RuntimeError(f"{label}: the weld symbol reads back {readback!r}")
    return symbol

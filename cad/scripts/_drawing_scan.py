"""Drawing scene-probe zoom isolation and aggregate scan-span attributes.

Annotation picks share isolated zoom probes and scan-span attributes here
without coupling them to drawing export policy.
"""

from __future__ import annotations

import contextlib
from typing import Any, Iterator, Sequence

from solidworks_mcp.adapters.pywin32_adapter import null_callout

import _telemetry


def _span_scan_attrs(**attributes: float) -> None:
    """Attach aggregate scan counts to the CURRENT span.

    ``@traced`` owns the span, so there is no handle to set attributes on.
    A no-op when nothing is recording, so callers never guard.
    """
    span = _telemetry.trace.get_current_span()
    for key, value in attributes.items():
        span.set_attribute(key, value)


# The hit test's zoom window half-span. Fit to sheet, the pick aperture is a
# few pixels of a ~280 mm portrait sheet: millimetres wide, and wider on a
# 1024x640 seat window than on an 820-high one, so the same point returned
# another part's edge on swmaker000008 than on swmaker000004/6. Zoomed ~56x,
# the aperture is a few hundredths of a millimetre on every seat.
_HIT_ZOOM_HALF = 0.0025


# The zoom squares currently entered, outermost first: one drawing window per
# COM process. Leaving a nested zoom returns to the square around it.
_ZOOM_STACK: list[tuple[float, float, float]] = []


def _restore_zoom(draw: Any) -> None:
    if not _ZOOM_STACK:
        draw.ViewZoomtofit2()
        return
    x, y, half = _ZOOM_STACK[-1]
    draw.ViewZoomTo2(x - half, y - half, 0.0, x + half, y + half, 0.0)


@contextlib.contextmanager
def _zoomed_on(adapter: Any, centre: Sequence[float], half: float) -> Iterator[None]:
    """Zoom the drawing window onto a sheet square, then back to where it was.

    new_project_drawing fits the sheet so every other coordinate pick sees the
    zoom it was placed under; this restores that zoom on the way out (or the
    enclosing ``_zoomed_on`` square when nested: a zoomed pick or read inside
    a caller's own zoomed block must not drop the caller back to fit), also
    when the zoom call itself moved the view and then raised. A restore that
    fails after the body failed is noted on the body's error, which is the
    one raised.
    """
    draw = adapter.currentModel
    square = (float(centre[0]), float(centre[1]), float(half))
    entered = False
    try:
        draw.ViewZoomTo2(
            square[0] - half,
            square[1] - half,
            0.0,
            square[0] + half,
            square[1] + half,
            0.0,
        )
        _ZOOM_STACK.append(square)
        entered = True
        yield
    except BaseException as primary:
        if entered:
            _ZOOM_STACK.pop()
        try:
            _restore_zoom(draw)
        except Exception as restore:
            primary.add_note(f"restoring the fit zoom also failed: {restore!r}")
        raise
    _ZOOM_STACK.pop()
    _restore_zoom(draw)


@contextlib.contextmanager
def _at_fit(adapter: Any) -> Iterator[None]:
    """Show the fitted sheet, then return to the enclosing zoom square."""
    if not _ZOOM_STACK:
        yield
        return
    draw = adapter.currentModel
    draw.ViewZoomtofit2()
    try:
        yield
    finally:
        _restore_zoom(draw)


# A coordinate pick's zoom ladder (half-spans of the zoom square, metres).
# SelectByID2 at a sheet point is the window's hit test: its aperture is a
# few PIXELS, so fit to sheet it is millimetres of paper and scales with the
# seat's window size (#2708, #2722). Zoomed to the first rung a pixel is
# under 0.01 mm on any seat, and a point computed on the entity selects it
# whatever the window. A point only NEAR its entity misses there and takes
# the next rung, recorded as ``drawing.pick_widened`` so the caller can be
# found and given the entity or an exact point; ``None`` is the fitted sheet,
# the aperture every such pick ran under before.
_PICK_ZOOM_HALVES: tuple[float | None, ...] = (_HIT_ZOOM_HALF, 0.01, 0.04, None)


def select_at_sheet_point(
    adapter: Any,
    entity_type: str,
    xy: Sequence[float],
    *,
    append: bool = False,
    mark: int = 0,
    halves: Sequence[float | None] = _PICK_ZOOM_HALVES,
) -> bool:
    """Select the ``entity_type`` drawn at sheet point ``xy`` (metres).

    The hit test runs zoomed onto the point, tightest rung of ``halves``
    first, and the fit is restored before returning: the selection survives
    the zoom (the #1667 balloon hit test read its selection after the same
    restore), which is checked here. Returns False when no rung selects
    anything. A search that steps the point itself passes its own single
    rung, so a miss stays a miss.
    """
    draw = adapter.currentModel
    manager = draw.SelectionManager
    before = int(manager.GetSelectedObjectCount2(-1)) if append else 0
    x, y = float(xy[0]), float(xy[1])
    for rung, half in enumerate(halves):
        with _at_fit(adapter) if half is None else _zoomed_on(adapter, (x, y), half):
            selected = bool(
                draw.Extension.SelectByID2(
                    "", entity_type, x, y, 0.0, append, mark, null_callout(), 0
                )
            )
        if not selected:
            continue
        after = int(manager.GetSelectedObjectCount2(-1))
        if after <= before:
            raise RuntimeError(
                f"{entity_type.lower()} selected at sheet ({x:g}, {y:g}) did not "
                f"survive restoring the fit zoom: {before} -> {after} selected"
            )
        if rung:
            _telemetry.event(
                "drawing.pick_widened",
                entity_type=entity_type,
                sheet_mm=f"{x * 1000.0:.4f},{y * 1000.0:.4f}",
                rung=rung,
                half_mm=-1.0 if half is None else half * 1000.0,
            )
            _telemetry.debug(
                f"pick widened: {entity_type} at sheet ({x * 1000.0:.4f}, "
                f"{y * 1000.0:.4f}) mm selected only at rung {rung} "
                f"({'fit' if half is None else f'{half * 1000.0:g} mm half'})"
            )
        return True
    return False

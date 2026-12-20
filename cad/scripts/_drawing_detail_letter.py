"""Guarded placement of a detail circle's parent letter (#1422).

``IDetailCircle.SetLabelPosition`` returns nothing, so every sheet proved the
letter by reading it back after a rebuild, each with its own copy of the guard
and an error naming only the read-back. Twice in November the same
``drawing:ms_stick`` key failed that guard on one seat and passed on another,
and the logs could not say whether the request, the fence or the rebuild had
moved. This is the one guard: it records the request, the letter before and
after, and the native fence the letter belongs to on every placement, and it
places again when a rebuild moved the letter, a bounded number of times, before
failing closed at the same 1e-8 m tolerance.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from _com import _early_bound
from _drawing_common import rebuild_drawing
from _drawing_detail_crop import native_circle_geometry
import _telemetry

# Read-back tolerance (metres): the letter must stand where it was asked.
LETTER_TOLERANCE_M = 1e-8
# A rebuild that re-solves the parent's fence can carry the letter with it;
# placing again after that rebuild converges, and a letter still moving after
# this many placements is not going to settle.
_PLACEMENTS = 3


def _label_position(circle: Any) -> tuple[float, ...]:
    return tuple(float(value) for value in (circle.GetLabelPosition() or ()))


def _fence_text(adapter: Any, circle: Any) -> str:
    """The detail circle's own profile, for the record only.

    Sketch-space centre and radius of each profile segment that is a full
    circle; diagnostic, so an unreadable profile is reported, not raised.
    """

    def read() -> str:
        items = tuple(circle.GetProfileItems() or ())
        parts = []
        for item in items:
            centre, radius = native_circle_geometry(item, label="detail fence")
            parts.append(
                f"centre=({centre[0]:.9f},{centre[1]:.9f}) r={radius:.9f}"
            )
        return f"{len(items)} segment(s): " + "; ".join(parts)

    return str(adapter._attempt(read, default="unreadable"))


@_telemetry.traced("drawing.detail_letter", label_param="label")
def place_detail_letter(
    adapter: Any, circle: Any, xy: Sequence[float], *, label: str
) -> None:
    """Stand detail ``label``'s parent letter at sheet ``xy`` (metres).

    Sets the native label position, rebuilds, and reads it back; a letter the
    rebuild moved is placed again, at most :data:`_PLACEMENTS` times. Every
    placement is recorded as a ``drawing.detail_letter_placement`` event with
    the request, the positions before and after, and the fence. Raises when
    the letter does not stand within :data:`LETTER_TOLERANCE_M` of ``xy``.
    """
    circle = _early_bound(circle, "IDetailCircle")
    requested = (float(xy[0]), float(xy[1]))
    history: list[str] = []
    for placement in range(1, _PLACEMENTS + 1):
        before = _label_position(circle)
        circle.SetLabelPosition(*requested)  # VT_VOID: the read-back is the proof
        rebuild_drawing(adapter, label=f"place detail {label} parent letter")
        actual = _label_position(circle)
        settled = (
            len(actual) == 2
            and all(math.isfinite(value) for value in actual)
            and math.dist(actual, requested) <= LETTER_TOLERANCE_M
        )
        fence = _fence_text(adapter, circle)
        _telemetry.event(
            "drawing.detail_letter_placement",
            detail=label,
            placement=placement,
            settled=settled,
            requested_m=repr(requested),
            before_m=repr(before),
            after_m=repr(actual),
            fence=fence,
        )
        history.append(f"placement {placement}: {before!r} -> {actual!r}")
        _telemetry.debug(
            f"detail {label} letter placement {placement}: requested {requested!r} m, "
            f"before {before!r}, after rebuild {actual!r}, fence {fence}"
        )
        if settled:
            if placement > 1:
                _telemetry.warn(
                    f"detail {label} letter needed {placement} placements to stand "
                    f"at {requested!r} m: {'; '.join(history)}"
                )
            return
    raise RuntimeError(
        f"detail {label}: parent letter did not persist at requested "
        f"{requested!r} m after {_PLACEMENTS} placements ({'; '.join(history)}; "
        f"metres, sheet space); fence {fence}"
    )

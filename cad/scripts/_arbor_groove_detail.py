r"""Detail A of an arbor whose seat is too long to share the groove's crop.

MHA-DT-12-TL-04 (the gang arbor) carries a 2.92 seat whose end keeps the
title block's inside corner, so its detail A holds the shoulder's relief
groove alone: the kit arbors' ``_arbor_root_detail`` recipe (a second *Right
view at the detail's scale, dimensioned uncropped, then cropped to an exact
circle, its mark and label), its focus midway over ``span_z`` instead of
the shoulder-to-seat-end span, and only the groove's Ø, width and roots.
Kept beside that module so the kit arbors' sheets do not re-key.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from _arbor_root_detail import (
    CROP_MARGIN_MM,
    DETAIL_LETTER,
    DIA_RISE,
    LABEL_DROP,
    LABEL_RUN,
    LETTER_DROP,
    ROOTS_RUN,
    TEXT_GAP,
    WIDTH_DROP,
    WIDTH_RUN,
    RootDetail,
    _activate_view,
    _add_view_note,
    _crop,
    _exact_circle,
    _view_dimension_names,
    place_detail,
)
from _com import _early_bound
import _telemetry
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_projection import model_point_in_view, model_points_in_view

GROOVE_NAMES = ("ShoulderGrooveDia", "ShoulderGrooveWidth", "ShoulderGrooveR")
# The letter's note corner this far toward the tail of the mark's centre: the
# focus stands .01 in tailward of the shoulder, whose length dimension's
# extension line drops through the circle's foot, so the kit arbors' letter
# (half a gap off the centre) would sit on that line.
LETTER_RUN = 0.006

__all__ = ("GROOVE_NAMES", "GrooveDetail", "dimension_then_crop", "mark_and_label", "place_detail")


@dataclass(frozen=True)
class GrooveDetail(RootDetail):
    """Detail A over ``span_z`` (model mm stations along the axis)."""

    span_z: tuple[float, float] = (0.0, 0.0)

    @property
    def focus_z(self) -> float:
        return (self.span_z[0] + self.span_z[1]) / 2.0

    @property
    def radius_mm(self) -> float:
        half = (self.span_z[1] - self.span_z[0]) / 2.0
        return math.hypot(half, self.spec.SEAT_DIA / 2.0) + CROP_MARGIN_MM


def _detail_keep(
    adapter: Any, detail: GrooveDetail, view: Any
) -> dict[str, tuple[float, float]]:
    """The groove's three dimensions' text positions, as the kit arbors'."""
    spec = detail.spec
    groove_mid = spec.SHOULDER_Z + spec.SHOULDER_GROOVE_WIDTH / 2.0
    head, tail, top, groove = model_points_in_view(
        adapter,
        view,
        [
            (0.0, 0.0, 0.0),
            (0.0, 0.0, spec.ARBOR_END_Z / 1000.0),
            (0.0, spec.SEAT_DIA / 2000.0, detail.focus_z / 1000.0),
            (0.0, 0.0, groove_mid / 1000.0),
        ],
        label="arbor groove detail stations",
        names=["head", "tail", "top", "groove"],
    )
    if top[1] <= detail.center[1]:
        raise RuntimeError("the arbor groove detail does not draw model +Y up")
    outward = math.copysign(1.0, head[0] - tail[0])
    cx, cy = detail.center
    crop = detail.crop_radius
    return {
        "ShoulderGrooveDia": (groove[0] + outward * TEXT_GAP, cy + crop + DIA_RISE),
        "ShoulderGrooveWidth": (groove[0] - outward * WIDTH_RUN, cy - crop - WIDTH_DROP),
        "ShoulderGrooveR": (cx + outward * (crop + ROOTS_RUN), cy),
    }


@_telemetry.traced("arbor_groove_detail.dimensions")
def dimension_then_crop(adapter: Any, detail: GrooveDetail, view: Any) -> list[Any]:
    """Import and curate the groove's dimensions uncropped, then crop; any
    kept dimension the crop drops raises."""
    keep = _detail_keep(adapter, detail, view)
    if set(keep) != set(GROOVE_NAMES):
        raise AssertionError("the groove detail's layout and its dimensions disagree")
    annotations = curate_view_dimensions(
        adapter,
        view,
        keep=keep,
        view_label="arbor groove detail",
        dimensions_by_feature=detail.spec.DRAWING_DIMENSIONS,
    )
    _crop(adapter, detail, view)
    lost = sorted(set(keep) - set(_view_dimension_names(adapter, view)))
    if lost:
        raise RuntimeError(f"arbor groove detail lost {lost} to its crop")
    return annotations


@_telemetry.traced("arbor_groove_detail.mark_and_label")
def mark_and_label(
    adapter: Any,
    detail: GrooveDetail,
    view: Any,
    side: Any,
    sheet_scale: tuple[float, float],
) -> None:
    """The kit arbors' mark and label (``_arbor_root_detail.mark_and_label``),
    the letter under the circle LETTER_RUN toward the tail, clear of the
    shoulder's extension line."""
    _activate_view(adapter, side, label="side view")
    center = model_point_in_view(adapter, side, detail.focus_m, label="arbor detail mark")
    tail = model_point_in_view(
        adapter, side, (0.0, 0.0, detail.spec.ARBOR_END_Z / 1000.0), label="arbor tail"
    )
    toward_tail = math.copysign(1.0, tail[0] - center[0])
    mark_radius = detail.radius_mm * detail.side_scale / 1000.0
    circle = _exact_circle(adapter, side, center, mark_radius, label="arbor-detail mark")
    segment = _early_bound(circle, "ISketchSegment")
    segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
    if int(segment.Color) != 0:
        raise RuntimeError("arbor-detail mark circle colour did not persist")
    adapter.currentModel.ClearSelection2(True)
    adapter.currentModel.EditRebuild3()
    sheet = _early_bound(
        _early_bound(adapter.currentModel, "IDrawingDoc").GetCurrentSheet(), "ISheet"
    )
    if not sheet.SetScale(*sheet_scale, False, False):
        raise RuntimeError("failed to pin sheet scale before labelling the arbor detail")
    letter_xy = (center[0] + toward_tail * LETTER_RUN, center[1] - mark_radius - LETTER_DROP)
    label_xy = (
        detail.center[0] - LABEL_RUN,
        detail.center[1] - detail.crop_radius - LABEL_DROP,
    )
    for target, text, xy, label in (
        (view, detail.label_text, label_xy, "arbor-detail label"),
        (side, DETAIL_LETTER, letter_xy, "arbor-detail letter"),
    ):
        _add_view_note(adapter, target, text, xy, label=label)

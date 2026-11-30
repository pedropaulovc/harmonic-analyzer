r"""Live sheet-geometry collector for drawing recipes that place annotations.

Reads live view boxes, annotation extents, and rendered line/arc/text primitives
from an open SolidWorks drawing without activating sheets or waiting for PDF
export:

* ``IView::GetOutline``: view sheet-space bounding box in meters
  (``[xmin, ymin, xmax, ymax]``).
* ``IAnnotation::GetPosition``: sheet-space origin relative to lower-left
  (notes anchor upper-left, display dimensions at leader/text-box border,
  GD&T frames upper-left, surface finishes lower-left; matches ``SetPosition2``).
* ``INote::GetExtent``: exact note bounding box (6 doubles, lower-left and
  upper-right in sheet space; requires visible document).
* ``IAnnotation::GetDisplayData`` -> ``IDisplayData``: rendered lines
  (``GetLineCount``/``GetLineAtIndex3``:
  ``[color, lineType, lineStyle, lineWeight, startPt[3], endPt[3]]``), arcs
  (``GetArcCount``/``GetArcAtIndex2``), arrowheads, and text items
  (``GetTextCount`` / ``GetTextAtIndex`` / ``GetTextHeightAtIndex`` /
  ``GetTextPositionAtIndex`` / ``GetTextRefPositionAtIndex`` /
  ``GetTextAngleAtIndex``).
* ``ISheet::GetProperties2`` (``[paperSize, templateIn, scale1, scale2,
  firstAngle, width, height, sameCustomProp]``) and
  ``ISheet::GetZoneMargin(swZoneMargin_e)`` (e.g. 12.7 mm on tube-frame's
  portrait sheet).
* ``IDrawingDoc::GetViews``: array of arrays per sheet with the sheet itself as
  the first entry, allowing inactive-sheet traversal (``ISheet`` comes from
  ``IDrawingDoc::Sheet(name)`` since ``sheet_view.Sheet`` is empty).

Avoided APIs:
* ``IView::GetDimensionDisplayInfo5`` requires the active sheet/view and drops
  hole callouts.
* ``IView::GetFirstDisplayDimension5`` requires an active sheet
  (``GetFirstDisplayDimension6`` supports inactive sheets, but
  ``IView::GetAnnotations`` covers dimensions, notes, and GD&T in one pass).

``collect_document`` builds ``_layout_geometry.SheetGeometry`` instances used
by drawing recipes (cone pivot post, cone swing platform, pinion arbor) to
place text clear of dimension lines before export. Final sheet layout auditing
runs on exported PDFs in ``_layout_audit`` from ``finalize_drawing``
(cad/docs/drawing-layout-audit.md).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from _drawing_common import is_pictorial_orientation  # noqa: E402
from _drawing_types import DRAWING_TEMPLATES  # noqa: E402
from _layout_audit import (
    classify_segments as classify_callout_segments,  # noqa: E402
)
from _layout_geometry import (  # noqa: E402
    AnnotationGeometry,
    Box,
    DrawableRegion,
    Segment,
    SheetGeometry,
    ViewGeometry,
    calibrate_advance_ratio,
    estimate_text_box,
)
import _telemetry  # noqa: E402

# swAnnotationType_e (enums/swAnnotationType_e.md)
_ANNOT_DATUM = 2
_ANNOT_DATUM_TARGET = 3
_ANNOT_DIM = 4
_ANNOT_GTOL = 5
_ANNOT_NOTE = 6
_ANNOT_SFSYM = 7
_ANNOT_WELD = 8
_ANNOT_CUSTOM = 9
_ANNOT_BLOCK = 12
_ANNOT_TABLE = 14
_ANNOT_REVISION_CLOUD = 18

# Which annotation types carry text the audit must place.  Center marks (13),
# centerlines (15), cosmetic threads (1) and datum origins (16) carry no text
# box, and their ink is view geometry rather than annotation ink.
_TEXT_ANNOTATIONS = {
    _ANNOT_DATUM: "datum",
    _ANNOT_DATUM_TARGET: "datum-target",
    _ANNOT_DIM: "dim",
    _ANNOT_GTOL: "gtol",
    _ANNOT_NOTE: "note",
    _ANNOT_SFSYM: "surface-finish",
    _ANNOT_WELD: "weld",
    _ANNOT_CUSTOM: "custom-symbol",
    _ANNOT_BLOCK: "block",
    _ANNOT_REVISION_CLOUD: "revision-cloud",
}

# IDisplayData::GetLineAtIndex3 reports both leaders and extension lines as
# annotation geometry, so _classify_segments identifies leaders by topology
# (segments touching the annotation's text box).
_LEADER_ROLE = "leader"
_LINE_ROLE = "line"

# swDocumentTypes_e.swDocDRAWING
_SW_DOC_DRAWING = 3

# swAnnotationOwner_e.swAnnotationOwner_DrawingSheet (excludes template ink:
# frame, zone labels, and title-block notes).
_OWNER_DRAWING_SHEET = 1


def _attempt(adapter: Any, call, default=None):
    """Call ``adapter._attempt`` when available, else return ``default`` on error."""
    helper = getattr(adapter, "_attempt", None)
    if helper is not None:
        return helper(call, default)
    try:
        return call()
    except Exception:
        return default


def _get(adapter: Any, obj: Any, name: str, default=None):
    """Read a COM member that may be a property or a zero-arg method."""
    helper = getattr(adapter, "_get_attr_or_call", None)
    if helper is not None:
        return _attempt(adapter, lambda: helper(obj, name), default)

    def read():
        value = getattr(obj, name)
        return value() if callable(value) else value

    return _attempt(adapter, read, default)


def _floats(raw: Any) -> list[float]:
    return [float(value) for value in (raw or ())]


def _bind(obj: Any, interface: str) -> Any:
    """Early-bind ``obj`` to ``interface``, falling back to ``obj`` for test doubles.

    Required for COM dispatches because an ``IModelDoc2`` wrapper rejects
    ``IDrawingDoc::GetViews`` with ``AttributeError`` (and similarly for
    ``ISheet::GetProperties2`` and ``INote::GetExtent``).
    """
    if obj is None:
        return None
    try:
        from solidworks_mcp.adapters import sw_type_info

        return sw_type_info.early_bound_or_flag(obj, interface)
    except Exception:
        return obj


def _display_data(adapter: Any, annotation: Any) -> Any:
    """``IAnnotation::GetDisplayData`` -> ``IDisplayData``, or None.

    Every annotation type that renders primitives answers this
    (``types/IAnnotation/GetDisplayData.md``); PMI-only annotations do not.
    """
    return _bind(
        _attempt(adapter, lambda: annotation.GetDisplayData()), "IDisplayData"
    )


def _display_lines(adapter: Any, data: Any, dropped: list[int] | None = None) -> list[Segment]:
    """Return rendered line segments in sheet meters.

    ``GetLineAtIndex3`` returns ``[color, lineType, lineStyle, lineWeight,
    startPt[3], endPt[3]]``; ``GetLineAtIndex2`` omits ``lineStyle`` and
    ``lineWeight``, so coordinates are indexed from the end of the array.

    Zero-length records draw no ink and are dropped into ``dropped`` (since
    #906, linear dimensions on cone_pivot_post emit 15 degenerate ``(0,0,0)``
    records, verified in diag/cone-pivot-origin-probe fc2212cd6 / leaf run
    20260926T205141966Z).
    """
    count = int(_get(adapter, data, "GetLineCount", 0) or 0)
    segments: list[Segment] = []
    for index in range(count):
        raw = _attempt(adapter, lambda i=index: data.GetLineAtIndex3(i))
        if not raw:
            raw = _attempt(adapter, lambda i=index: data.GetLineAtIndex2(i))
        values = _floats(raw)
        if len(values) < 10:
            continue
        start = len(values) - 6
        segment = Segment(
            values[start],
            values[start + 1],
            values[start + 3],
            values[start + 4],
            _LINE_ROLE,
        )
        if segment.length == 0.0:
            if dropped is not None:
                dropped.append(index)
            continue
        segments.append(segment)
    return segments


def _display_arcs(adapter: Any, data: Any) -> list[Segment]:
    """Arc runs (radial leaders, reference parentheses) as start->end chords.

    ``GetArcAtIndex2`` -> ``[color, lineType, lineStyle, lineWeight,
    startPt[3], endPt[3], centerPt[3], rotationDir]``.  A chord under-reports a
    strongly curved leader's sweep, which is acceptable here: the audit's
    question is whether ink runs through a text box, and an annotation arc on a
    drawing is a shallow fillet or a parenthesis, never a half turn.
    """
    count = int(_get(adapter, data, "GetArcCount", 0) or 0)
    segments: list[Segment] = []
    for index in range(count):
        raw = _attempt(adapter, lambda i=index: data.GetArcAtIndex2(i))
        if not raw:
            raw = _attempt(adapter, lambda i=index: data.GetArcAtIndex(i))
        values = _floats(raw)
        if len(values) < 10:
            continue
        # Layouts differ by overload; the start/end pair always precedes the
        # centre, and the leading scalars are 4 (2 for the older overload).
        head = 4 if len(values) >= 17 else 1
        segments.append(
            Segment(
                values[head],
                values[head + 1],
                values[head + 3],
                values[head + 4],
                _LINE_ROLE,
            )
        )
    return segments


def _display_text_boxes(
    adapter: Any, data: Any, *, advance_ratio: float
) -> tuple[list[Box], list[tuple[str, float, tuple[float, float], int, float]]]:
    """Return estimated bounding boxes and raw samples for each display text item.

    ``GetTextPositionAtIndex`` returns coordinates in sheet space (verified on
    hole callouts); any box outside the sheet is dropped with a warning.
    SolidWorks exposes no rendered text-width API (see
    ``_layout_geometry.DEFAULT_ADVANCE_RATIO``).
    """
    count = int(_get(adapter, data, "GetTextCount", 0) or 0)
    boxes: list[Box] = []
    samples: list[tuple[str, float, tuple[float, float], int, float]] = []
    for index in range(count):
        text = str(_attempt(adapter, lambda i=index: data.GetTextAtIndex(i)) or "")
        height = float(
            _attempt(adapter, lambda i=index: data.GetTextHeightAtIndex(i), default=0.0)
            or 0.0
        )
        position = _floats(
            _attempt(adapter, lambda i=index: data.GetTextPositionAtIndex(i))
        )
        if not text.strip() or height <= 0 or len(position) < 2:
            continue
        reference = int(
            _attempt(
                adapter,
                lambda i=index: data.GetTextRefPositionAtIndex(i),
                default=0,
            )
            or 0
        )
        angle = float(
            _attempt(
                adapter, lambda i=index: data.GetTextAngleAtIndex(i), default=0.0
            )
            or 0.0
        )
        anchor = (position[0], position[1])
        box = estimate_text_box(
            text,
            anchor=anchor,
            height=height,
            reference=reference if 0 <= reference <= 5 else 0,
            angle=angle,
            advance_ratio=advance_ratio,
        )
        if box is not None:
            boxes.append(box)
            samples.append((text, height, anchor, reference, angle))
    return boxes, samples


def _classify_segments(
    segments: list[Segment], text_boxes: list[Box], *, hole_callout: bool = False
) -> list[Segment]:
    """Classify segments touching ``text_boxes`` as leaders.

    Hole callouts delegate to ``_layout_audit.classify_segments`` (all lines
    treated as leaders), since the attach line from the rim to the shelf need
    not touch the text box (MHA-DT-20 RD1, #902 case 2).
    """
    if hole_callout:
        return classify_callout_segments(
            "hole-callout", {"dim": {"hole_callout": True}}, segments, ()
        )
    if not text_boxes:
        return segments
    grown = [
        Box(box.xmin - 0.001, box.ymin - 0.001, box.xmax + 0.001, box.ymax + 0.001)
        for box in text_boxes
    ]
    classified = []
    for segment in segments:
        touches = any(
            box.xmin <= x <= box.xmax and box.ymin <= y <= box.ymax
            for box in grown
            for x, y in (
                (segment.x0, segment.y0),
                (segment.x1, segment.y1),
            )
        )
        classified.append(
            Segment(
                segment.x0,
                segment.y0,
                segment.x1,
                segment.y1,
                _LEADER_ROLE if touches else segment.role,
            )
        )
    return classified


def _registered_leader_segments(adapter: Any, annotation: Any) -> list[Segment]:
    """Collect leaders from ``GetLeaderPointsAtIndex`` (created via ``SetLeader3``).

    Consecutive x,y,z points form elbow and tail segments. Hole callouts and
    datum feature symbols report ``GetLeaderCount() == 0`` and deliver their
    leader lines through ``GetDisplayData``, so both sources are collected.
    """
    count = int(_get(adapter, annotation, "GetLeaderCount", 0) or 0)
    segments: list[Segment] = []
    for index in range(count):
        values = _floats(
            _attempt(adapter, lambda i=index: annotation.GetLeaderPointsAtIndex(i))
        )
        points = [
            (values[i], values[i + 1]) for i in range(0, max(len(values) - 2, 0), 3)
        ]
        for start, end in zip(points, points[1:]):
            segments.append(
                Segment(start[0], start[1], end[0], end[1], _LEADER_ROLE)
            )
    return segments


def _is_hole_callout(adapter: Any, annotation: Any) -> bool:
    """``IDisplayDimension::IsHoleCallout`` for a dimension annotation."""
    display = _bind(
        _attempt(adapter, lambda: annotation.GetSpecificAnnotation()), "IDisplayDimension"
    )
    return display is not None and bool(_get(adapter, display, "IsHoleCallout", False))


def _note_box(adapter: Any, annotation: Any) -> Box | None:
    """Return a note's exact sheet-space extent from ``INote::GetExtent``."""
    note = _bind(
        _attempt(adapter, lambda: annotation.GetSpecificAnnotation()), "INote"
    )
    if note is None:
        return None
    values = _floats(_get(adapter, note, "GetExtent"))
    if len(values) < 6:
        return None
    return Box(
        min(values[0], values[3]),
        min(values[1], values[4]),
        max(values[0], values[3]),
        max(values[1], values[4]),
    )


def _table_geometry(adapter: Any, table: Any) -> AnnotationGeometry | None:
    """Box a top-left anchored table from its column widths and visible row heights.

    Uses ``GetSplitInformation`` for horizontally split tables because
    ``RowCount`` still reports the full source table.
    """
    table = _bind(table, "ITableAnnotation")
    inner = _bind(_get(adapter, table, "GetAnnotation"), "IAnnotation")
    if inner is None:
        return None
    position = _floats(_get(adapter, inner, "GetPosition"))
    if len(position) < 2:
        return None
    label = str(_get(adapter, inner, "GetName", "") or "table")
    rows = int(_get(adapter, table, "RowCount", 0) or 0)
    columns = int(_get(adapter, table, "ColumnCount", 0) or 0)
    row_indices = list(range(rows))
    split = _attempt(adapter, lambda: table.GetSplitInformation(0, 0, 0, 0))
    if split and len(split) >= 5 and int(split[0]) == 1:
        _direction, _index, count, first, last = (int(value) for value in split[:5])
        if count > 1 and 0 <= first <= last < rows:
            row_indices = list(range(first, last + 1))
            if first > 0:
                row_indices.insert(0, 0)  # repeated heading on later pieces
    width = sum(
        float(_attempt(adapter, lambda i=i: table.GetColumnWidth(i), default=0.0) or 0.0)
        for i in range(columns)
    )
    height = sum(
        float(_attempt(adapter, lambda i=i: table.GetRowHeight(i), default=0.0) or 0.0)
        for i in row_indices
    )
    if width <= 0 or height <= 0:
        return None
    x, y = position[0], position[1]
    return AnnotationGeometry(
        label=label,
        kind="table",
        owner="sheet",
        text_boxes=(Box(x, y - height, x + width, y),),
        position=(x, y),
        exact=True,
    )


def _annotation_geometry(
    adapter: Any,
    annotation: Any,
    *,
    owner: str,
    advance_ratio: float,
    dropped: list[int] | None = None,
) -> tuple[AnnotationGeometry | None, list[tuple[str, float, Box]]]:
    """One annotation's text boxes and ink, plus any exact-box calibration
    sample. Zero-length display lines go to ``dropped`` (``_display_lines``)."""
    annotation = _bind(annotation, "IAnnotation")
    kind_code = int(_get(adapter, annotation, "GetType", 0) or 0)
    kind = _TEXT_ANNOTATIONS.get(kind_code)
    if kind is None:
        return None, []
    # Skip hidden annotations (2 = swAnnotationHalfHidden, 3 = swAnnotationHidden;
    # tube-frame has a hidden swSFSymbol at (0,0) that caused a bogus 18 mm border
    # breach). Keep 0 (unknown) since Visible does not reflect layer/suppression.
    if int(_get(adapter, annotation, "Visible", 1) or 1) in (2, 3):
        return None, []
    label = str(_get(adapter, annotation, "GetName", "") or f"annotation{kind_code}")
    position = _floats(_get(adapter, annotation, "GetPosition"))
    anchor = (position[0], position[1]) if len(position) >= 2 else None

    text_boxes: list[Box] = []
    samples: list[tuple[str, float, Box]] = []
    segments: list[Segment] = []

    data = _display_data(adapter, annotation)
    estimated: list[tuple[str, float, tuple[float, float], int, float]] = []
    if data is not None:
        segments.extend(_display_lines(adapter, data, dropped))
        segments.extend(_display_arcs(adapter, data))
        boxes, estimated = _display_text_boxes(
            adapter, data, advance_ratio=advance_ratio
        )
        text_boxes.extend(boxes)

    exact = False
    if kind_code == _ANNOT_NOTE:
        note_box = _note_box(adapter, annotation)
        if note_box is not None:
            # Exact note extent replaces the estimate and calibrates advance_ratio
            # (single-text notes only, since balloon extents include leaders).
            if len(estimated) == 1:
                samples.append((estimated[0][0], estimated[0][1], note_box))
            text_boxes = [note_box]
            exact = True

    if not text_boxes and anchor is not None:
        # No display text came back (a symbol-only annotation, or PMI).  Fall
        # back to the documented anchor so the annotation still participates in
        # the border and keep-out audits rather than vanishing from them.
        text_boxes = [Box(anchor[0], anchor[1], anchor[0], anchor[1])]

    segments = _classify_segments(
        segments,
        text_boxes,
        hole_callout=kind_code == _ANNOT_DIM and _is_hole_callout(adapter, annotation),
    )
    segments.extend(_registered_leader_segments(adapter, annotation))

    return (
        AnnotationGeometry(
            label=label,
            kind=kind,
            owner=owner,
            text_boxes=tuple(text_boxes),
            segments=tuple(segments),
            position=anchor,
            exact=exact,
        ),
        samples,
    )


def _view_geometry(adapter: Any, view: Any, name: str) -> ViewGeometry:
    outline = _floats(_get(adapter, view, "GetOutline"))
    scale = _floats(_get(adapter, view, "ScaleRatio"))
    orientation = str(_get(adapter, view, "GetOrientationName", "") or "")
    return ViewGeometry(
        name=name,
        outline=Box(*outline[:4]) if len(outline) >= 4 else None,
        scale=(scale[0], scale[1]) if len(scale) >= 2 else (1.0, 1.0),
        display_mode=int(_get(adapter, view, "GetDisplayMode2", -1) or -1),
        uses_parent_display=bool(
            _get(adapter, view, "GetUseParentDisplayMode", False)
        ),
        faceted_hlr=bool(_get(adapter, view, "GetFacettedHlrDisplay", False)),
        view_type=int(_get(adapter, view, "Type", -1) or -1),
        pictorial=is_pictorial_orientation(orientation),
    )


def _sheet_region(adapter: Any, sheet: Any, *, width: float, height: float):
    """The drawable region from ``ISheet::GetZoneMargin`` (swZoneMargin_e order)."""
    margins = {}
    for side, code in (("top", 0), ("bottom", 1), ("right", 2), ("left", 3)):
        value = _attempt(adapter, lambda c=code: sheet.GetZoneMargin(c))
        margins[side] = float(value) if value is not None else 0.0
    if not any(margins.values()):
        _telemetry.warn(
            "sheet declares no zone margins; auditing against the full sheet"
        )
        return DrawableRegion.whole_sheet(width, height)
    return DrawableRegion.from_margins(width, height, **margins)


def _keep_outs(width: float, height: float) -> tuple[tuple[str, Box], ...]:
    """The title-block keep-out for whichever checked-in template this sheet is.

    Matched by sheet size against ``_drawing_types.DRAWING_TEMPLATES``,
    so a sheet from a foreign template simply gets no keep-out instead of a
    fabricated one.
    """
    for template in DRAWING_TEMPLATES.values():
        if (
            abs(width - template.width_m) < 1e-6
            and abs(height - template.height_m) < 1e-6
        ):
            return (
                (
                    "title-block",
                    Box(
                        template.title_block_left_m,
                        0.0,
                        width,
                        template.title_block_top_m,
                    ),
                ),
            )
    _telemetry.warn(
        f"sheet {width:g} x {height:g} m matches no checked-in template; "
        "no title-block keep-out is audited"
    )
    return ()


@_telemetry.traced("layout.collect_sheet")
def collect_sheet(
    adapter: Any, drawing: Any, sheet_view: Any, views: list[Any]
) -> SheetGeometry:
    """Read one sheet's layout from the live document.

    ``sheet_view`` is the sheet's ``IView`` (first entry of its
    ``IDrawingDoc::GetViews`` row) and carries sheet-anchored notes and tables;
    ``views`` are its drawing views.
    """
    sheet_view = _bind(sheet_view, "IView")
    views = [_bind(view, "IView") for view in views]
    # sheet_view.Sheet is None on sheet views (measured on tube-frame), so
    # resolve ISheet via IDrawingDoc::Sheet(name), falling back to views[0].Sheet.
    name = str(_get(adapter, sheet_view, "Name", "") or "sheet")
    sheet = _bind(_attempt(adapter, lambda: drawing.Sheet(name)), "ISheet")
    if sheet is None and views:
        sheet = _bind(_get(adapter, views[0], "Sheet"), "ISheet")
    if sheet is None:
        raise RuntimeError(f"cannot reach the ISheet behind view {name!r}")
    name = str(_get(adapter, sheet, "GetName", "") or name)
    properties = _floats(_get(adapter, sheet, "GetProperties2"))
    if len(properties) < 7:
        properties = _floats(_get(adapter, sheet, "GetProperties"))
    if len(properties) < 7:
        raise RuntimeError(f"cannot read the size of sheet {name!r}")
    width, height = properties[5], properties[6]

    view_geometry = [
        _view_geometry(adapter, view, str(_get(adapter, view, "Name", "") or "view"))
        for view in views
    ]

    # Two passes: the first harvests exact note extents to calibrate the glyph
    # advance, the second boxes every annotation with the calibrated value.  A
    # sheet carrying no notes keeps the documented default.
    calibration: list[tuple[str, float, Box]] = []
    for view, geometry in [
        *zip(views, view_geometry),
        (sheet_view, None),
    ]:
        for annotation in _get(adapter, view, "GetAnnotations") or []:
            owner = geometry.name if geometry is not None else "sheet"
            _, samples = _annotation_geometry(
                adapter, annotation, owner=owner, advance_ratio=1.0
            )
            calibration.extend(samples)
    advance_ratio = calibrate_advance_ratio(calibration)

    annotations: list[AnnotationGeometry] = []
    seen_tables: dict[str, AnnotationGeometry] = {}
    dropped: list[int] = []
    for view, geometry in [
        *zip(views, view_geometry),
        (sheet_view, None),
    ]:
        owner = geometry.name if geometry is not None else "sheet"
        for annotation in _get(adapter, view, "GetAnnotations") or []:
            if geometry is None:
                # Keep only sheet-owned annotations (skip sheet-format frame,
                # zone labels, and title-block notes).
                owner_type = int(_get(adapter, annotation, "OwnerType", -1) or -1)
                if owner_type != _OWNER_DRAWING_SHEET:
                    continue
            item, _samples = _annotation_geometry(
                adapter,
                annotation,
                owner=owner,
                advance_ratio=advance_ratio,
                dropped=dropped,
            )
            if item is not None:
                annotations.append(item)
        for table in _get(adapter, view, "GetTableAnnotations") or []:
            item = _table_geometry(adapter, table)
            if item is not None:
                seen_tables[item.label] = item
    annotations.extend(seen_tables.values())
    # The zero-length display lines _display_lines dropped stay visible.
    _telemetry.annotate(sheet=name, degenerate_lines=len(dropped))
    if dropped:
        _telemetry.debug(f"layout {name}: {len(dropped)} zero-length display line(s) dropped, no ink")

    return SheetGeometry(
        name=name,
        width=width,
        height=height,
        region=_sheet_region(adapter, sheet, width=width, height=height),
        keep_outs=_keep_outs(width, height),
        views=tuple(view_geometry),
        annotations=tuple(annotations),
        advance_ratio=advance_ratio,
    )


def collect_document(adapter: Any) -> list[SheetGeometry]:
    """Every sheet of the drawing, without activating any of them.

    ``IDrawingDoc::GetViews`` returns one array per sheet whose first entry is
    the sheet itself (``types/IDrawingDoc/GetViews.md``); sheet order is
    undetermined, so sheets are reported in the order returned and identified
    by ``ISheet::GetName``.
    """
    model = getattr(adapter, "currentModel", None)
    if model is None:
        raise RuntimeError("no drawing document to audit")
    if int(_get(adapter, model, "GetType", 0) or 0) != _SW_DOC_DRAWING:
        raise RuntimeError("layout audit requires a drawing document")
    # Same dispatch, different interface view: ``GetViews`` is an
    # ``IDrawingDoc`` method, invisible through an ``IModelDoc2`` binding.
    drawing = _bind(model, "IDrawingDoc")
    rows = _get(adapter, drawing, "GetViews")
    if not rows:
        raise RuntimeError("drawing reports no sheets")
    sheets = []
    for row in rows:
        entries = list(row or ())
        if not entries:
            continue
        sheets.append(collect_sheet(adapter, drawing, entries[0], entries[1:]))
    return sheets


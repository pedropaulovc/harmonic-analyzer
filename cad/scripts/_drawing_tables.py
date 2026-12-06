"""Drawing hole tables, BOM tables and hole-group tags.

Hole-table and BOM recipes share native schedules and datum tags here, while
drawings without tables stay independent.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from math import isfinite
from pathlib import Path
from typing import Any, Iterator, Literal, Sequence

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.com_variant import bool_array, bstr_array, dispatch_array
from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import view_name

from _com import _early_bound
from _component_order import by_name
from _drawing_common import rebuild_drawing
from _drawing_selection import _activate_and_select_view, _select_edge
from _title_block_units import LENGTH_UNITS
import _telemetry

# Global row index, native file/member occurrence counts, released Number, QTY.
BomSnapshot = tuple[tuple[int, tuple[tuple[str, str, int], ...], str, str], ...]


def add_hole_group_tags(
    adapter: Any,
    view: Any,
    tag: str,
    *,
    edge_points: Sequence[tuple[float, float]],
    note_positions: Sequence[tuple[float, float]],
) -> list[Any]:
    """Put the same short arrowed group tag on every hole in a group.

    ``IAnnotation.SetAttachedEntities`` throws for multiple edges on a note in
    SolidWorks 2026.  One leadered note per hole is both supported and clearer:
    the nearby schedule owns the full specification while every individual hole
    visibly carries its group letter.
    """
    if not edge_points:
        raise ValueError("hole group tags require at least one edge")
    if len(edge_points) != len(note_positions):
        raise ValueError("hole edge and tag-position counts differ")
    draw = adapter.currentModel
    ddoc = _early_bound(
        draw, "IDrawingDoc"
    )  # IDrawingDoc view for drawing-only methods (same dispatch)
    name = view_name(adapter, view)
    if not ddoc.ActivateView(name):
        raise RuntimeError(f"failed to activate drawing view {name!r}")
    notes: list[Any] = []
    for edge_point, note_position in zip(edge_points, note_positions, strict=True):
        draw.ClearSelection2(True)
        edge = _select_edge(adapter, *edge_point, append=False)
        note = draw.InsertNote(tag)
        if note is None:
            raise RuntimeError(f"failed to insert hole group tag {tag!r}")
        note = _sw_type_info.early_bound_or_flag(note, "INote", "GetAnnotation")
        annotation = note.GetAnnotation()
        if annotation is None:
            raise RuntimeError(f"hole group tag has no annotation: {tag!r}")
        annotation = _sw_type_info.early_bound_or_flag(
            annotation,
            "IAnnotation",
            "GetAttachedEntityCount3",
            "SetAttachedEntities",
            "SetLeader3",
            "SetPosition2",
            "GetLeaderCount",
        )
        if int(annotation.GetAttachedEntityCount3()) != 1:
            if not annotation.SetAttachedEntities(dispatch_array([edge])):
                raise RuntimeError(f"failed to attach hole group tag {tag!r}")
        leader_status = annotation.SetLeader3(1, 0, True, False, False, False)
        if leader_status != 0:
            raise RuntimeError(
                f"failed to create hole-group tag leader: status={leader_status}"
            )
        if not annotation.SetPosition2(*note_position, 0.0):
            raise RuntimeError(f"failed to position hole group tag {tag!r}")
        rebuild_drawing(adapter, label="add_hole_group_tags")
        if (
            int(annotation.GetAttachedEntityCount3()) != 1
            or int(annotation.GetLeaderCount()) != 1
        ):
            raise RuntimeError(f"hole group tag {tag!r} lacks one attached arrow")
        notes.append(note)
    draw.ClearSelection2(True)
    return notes


def hole_table_template(adapter: Any) -> Path:
    executable = adapter._attempt(
        lambda: adapter.swApp.GetExecutablePath(), default=None
    )
    if not executable:
        raise RuntimeError("SolidWorks executable path is unavailable")
    install_root = Path(str(executable)).parent
    relative = Path("lang") / "english" / "standard hole table--letters.sldholtbt"
    candidates = (install_root / relative, install_root / "SOLIDWORKS" / relative)
    for template in candidates:
        if template.is_file():
            return template
    raise FileNotFoundError(
        "native hole-table template is missing; checked "
        + ", ".join(str(path) for path in candidates)
    )


@_telemetry.traced("drawing.theoretical_datum", label_param="label")
def create_view_theoretical_datum(
    adapter: Any,
    view: Any,
    *,
    point_xy: tuple[float, float],
    label: str,
) -> Any:
    """Create a view-owned datum point at a broken theoretical corner.

    ``point_xy`` is in view-local model metres.  A drawing view has no model
    vertex at a filleted or chamfered theoretical sharp, so this creates a
    retained user ``ISketchPoint`` in the view's drawing sketch.  Native tables
    can use that point as their origin while callers derive its coordinates
    from authoritative model dimensions.
    """
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    name = view_name(adapter, view)
    if not drawing.ActivateView(name):
        raise RuntimeError(f"failed to activate theoretical-datum view {name!r}")
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(sketch_manager.AddToDB)
    previous_display = bool(sketch_manager.DisplayWhenAdded)
    sketch_manager.AddToDB = True
    sketch_manager.DisplayWhenAdded = True
    try:
        point = sketch_manager.CreatePoint(point_xy[0], point_xy[1], 0.0)
    finally:
        sketch_manager.AddToDB = previous_add_to_db
        sketch_manager.DisplayWhenAdded = previous_display
    if point is None:
        raise RuntimeError(f"failed to create {label} theoretical datum point")
    point = _early_bound(point, "ISketchPoint")
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="create_view_theoretical_datum")
    return point


def insert_hole_table(
    adapter: Any,
    view: Any,
    *,
    datum_xy: tuple[float, float],
    hole_points: Sequence[tuple[float, float]],
    datum_entity: Any | None = None,
    datum_point: Any | None = None,
    datum_axes: tuple[Any, Any] | None = None,
    hole_entities: Sequence[Any] | None = None,
    expected_locations_mm: Sequence[tuple[float, float]] | None = None,
    anchor_xy: tuple[float, float],
    basic_locations: bool = True,
    label: str,
    starting_hole_tag: str = "A",
    unit: str = "mm",
    location_places: int | None = None,
    combine_same_size: bool = False,
    native_size: bool = False,
) -> Any:
    """Insert the model-associated TAG/X LOC/Y LOC/SIZE hole table on ``view``.

    ``datum_xy`` and ``hole_points`` pick the origin vertex and hole edges in
    sheet meters (or pass ``datum_entity``/``hole_entities`` to select
    topologically). Broken-corner parts can pass ``datum_axes=(x_edge, y_edge)``
    plus ``datum_point`` to reattach ``IDatumOrigin`` to a view-owned
    theoretical corner. Anchors top-left at ``anchor_xy``, validates headers and
    locations (in ``unit`` with optional ``location_places``), supports
    distinct ``starting_hole_tag`` families per table, and writes the SIZE
    column's diameters and depths at the drawing's hole precision (#4163).
    ``combine_same_size`` merges consecutive alike SIZE rows, as native
    ``CombineSameSize`` does, keeping one tag per hole. ``native_size`` keeps
    SOLIDWORKS' own SIZE column, for diagnostics of the native table only: on
    SOLIDWORKS 2027 SP0 it prints 2 places.
    """
    draw = adapter.currentModel
    ddoc = _early_bound(
        draw, "IDrawingDoc"
    )  # IDrawingDoc view for drawing-only methods (same dispatch)
    name = view_name(adapter, view)
    if not ddoc.ActivateView(name):
        raise RuntimeError(f"failed to activate hole-table view {name!r}")
    draw.ClearSelection2(True)
    if hole_entities is not None and len(hole_entities) != len(hole_points):
        raise ValueError(
            f"{label} supplied {len(hole_entities)} hole entities for "
            f"{len(hole_points)} hole points"
        )

    def _select_entity(entity: Any, *, append: bool, mark: int) -> bool:
        selection_manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
        selection_data = _early_bound(
            selection_manager.CreateSelectData(), "ISelectData"
        )
        selection_data.Mark = mark
        selectable = _early_bound(entity, "IEntity")
        return bool(selectable.Select4(append, selection_data))

    if datum_axes is not None and datum_entity is not None:
        raise ValueError(f"{label} supplied multiple initial datum sources")
    if datum_point is not None and datum_axes is None and datum_entity is None:
        raise ValueError(f"{label} datum point requires an initial datum source")
    if datum_axes is not None:
        x_axis, y_axis = datum_axes
        datum = _select_entity(x_axis, append=False, mark=4) and _select_entity(
            y_axis, append=True, mark=8
        )
    elif datum_entity is not None:
        datum = _select_entity(datum_entity, append=False, mark=1)
    else:
        datum = draw.Extension.SelectByID2(
            "", "VERTEX", datum_xy[0], datum_xy[1], 0.0, False, 1, null_callout(), 0
        )
    if not datum:
        raise RuntimeError(f"failed to select {label} hole-table datum origin")
    selections = (
        zip(hole_points, hole_entities, strict=True)
        if hole_entities is not None
        else ((point, None) for point in hole_points)
    )
    for (x, y), entity in selections:
        if entity is not None:
            selected = _select_entity(entity, append=True, mark=2)
        else:
            selected = draw.Extension.SelectByID2(
                "", "EDGE", x, y, 0.0, True, 2, null_callout(), 0
            )
        if not selected:
            raise RuntimeError(
                f"failed to select {label} hole-table edge at sheet ({x:g}, {y:g})"
            )
    hole_values = None if native_size else _selected_hole_values(draw, label=label)
    table = view.InsertHoleTable3(
        False,
        anchor_xy[0],
        anchor_xy[1],
        1,  # swBOMConfigurationAnchor_TopLeft
        starting_hole_tag,
        str(hole_table_template(adapter)),
        1,  # swHoleTableTagOrder_XY
        1,  # swHoleTable_AlphaNumericTags
        None,
    )
    draw.ClearSelection2(True)
    if table is None:
        raise RuntimeError(f"SolidWorks failed to create the {label} hole table")
    table = _sw_type_info.early_bound_or_flag(table, "IHoleTableAnnotation")
    feature = table.HoleTable
    if feature is None:
        raise RuntimeError("native hole table annotation has no feature")
    feature = _sw_type_info.early_bound_or_flag(feature, "IHoleTable")
    feature.CombineSameSize = False
    feature.CombineTags = False
    if location_places is not None:
        feature.SetHoleLocationPrecision(False, int(location_places))
        if int(feature.GetHoleLocationPrecision()) != int(location_places):
            raise RuntimeError(f"{label} hole-table location precision did not persist")
    if datum_point is not None:
        draw.ClearSelection2(True)
        selection_manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
        selection_data = _early_bound(
            selection_manager.CreateSelectData(), "ISelectData"
        )
        selection_data.View = view
        point = _early_bound(datum_point, "ISketchPoint")
        if not point.Select4(False, selection_data):
            raise RuntimeError(f"failed to select {label} theoretical datum point")
        origin = _early_bound(feature.DatumOrigin, "IDatumOrigin")
        if not origin.Reattach():
            raise RuntimeError(f"failed to reattach {label} hole-table datum")
        draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="_select_entity")
    table = _sw_type_info.early_bound(table, "ITableAnnotation")
    # Indexed COM properties such as Text2 are omitted by the late-bound
    # dispatch returned from IHoleTableAnnotation.  Wrap the same dispatch in
    # its generated early-bound interface before using the setter.
    if not _sw_type_info.is_early_bound(table, "ITableAnnotation"):
        raise RuntimeError("ITableAnnotation early-bound wrapper is unavailable")
    if basic_locations:
        for column, heading in ((1, "X LOC (BASIC)"), (2, "Y LOC (BASIC)")):
            if not table.IsCellTextEditable(0, column):
                raise RuntimeError(
                    f"native hole-table header column {column} is not editable"
                )
            table.SetText2(0, column, False, heading)
            applied_heading = str(table.DisplayedText2(0, column, False) or "")
            if applied_heading.upper() != heading:
                raise RuntimeError(
                    f"native hole-table header did not persist: {applied_heading!r}"
                )
        rebuild_drawing(adapter, label="_select_entity")
    rows = int(adapter._get_attr_or_call(table, "RowCount") or 0)
    columns = int(adapter._get_attr_or_call(table, "ColumnCount") or 0)
    contents = tuple(
        tuple(
            str(
                adapter._attempt(
                    lambda row=row, column=column: table.DisplayedText(row, column)
                )
                or ""
            )
            for column in range(columns)
        )
        for row in range(rows)
    )
    expected_rows = 1 + len(hole_points)
    if (rows, columns) != (expected_rows, 4):
        raise RuntimeError(
            f"native hole table is {rows}x{columns}, "
            f"expected {expected_rows}x4: {contents!r}"
        )
    header = contents[0]
    expected = (
        "TAG",
        "X LOC (BASIC)" if basic_locations else "X LOC",
        "Y LOC (BASIC)" if basic_locations else "Y LOC",
        "SIZE",
    )
    if tuple(value.upper() for value in header) != expected:
        raise RuntimeError(f"native hole-table header is unexpected: {header!r}")
    if expected_locations_mm is not None:
        _check_hole_table_locations(
            contents, expected_locations_mm, label=label, unit=unit
        )
    if hole_values is not None:
        _replace_size_column(
            draw,
            table,
            hole_values,
            combine_same_size=combine_same_size,
            unit=unit,
            label=label,
        )
    elif combine_same_size:
        raise ValueError(f"{label}: combine_same_size needs the written SIZE column")
    if bool(feature.CombineTags):
        raise RuntimeError(f"{label} hole table combined its tags")
    _telemetry.success(f"native hole table inserted: {rows - 1} holes, header={header}")
    return table


# SOLIDWORKS 2027 (sldworks 35.0) formats a hole table's SIZE cells at a
# precision it resolves lazily per Hole Wizard feature: reads of the same cell
# flip between the document's hole-dimension precision (.089, Ø1.004 ↧ .880)
# and 2 places (.09, Ø1.00 ↧ .88) from one rebuild to the next, and the
# exported PDF prints 2 places whatever the reads say. 2026 printed the
# document precision. No document, dual or location precision changes it, and
# the native cells refuse SetText2. Under the title block's DRILLED HOLES
# +.004/-0 a printed .09 excludes the .089 tap drill, so the native SIZE column
# is replaced by a written one: the native cell's text (thread designation,
# THRU ALL, symbols) with each diameter and depth restored to full precision
# from the hole feature's Hole Wizard data and dimensions (#4163; delegated
# ruling 2026-12-06 in drawing-simplicity-policy.md). Remove once a SOLIDWORKS
# 2027 service pack prints the native column at the document precision again.
_SIZE_VALUE = re.compile(r"(<MOD-DIAM>|<HOLE-DEPTH>)(\s*)(\d*\.\d+|\d+)?")
_SIZE_COLUMN = 3  # TAG, X LOC, Y LOC, SIZE
_SIZE_HEADING = "SIZE"
_INSERT_COLUMN_AFTER = 3  # swTableItemInsertPosition_After
_INSERT_COLUMN_DEFAULT_WIDTH = 0  # swInsertColumn_DefaultWidth
_TABLE_SIZE_CAN_CHANGE = 0  # swTableRowColChange_TableSizeCanChange


@dataclass(frozen=True)
class HoleValues:
    """Diameters and depths the selected holes' features carry, in mm."""

    diameters_mm: tuple[float, ...]
    depths_mm: tuple[float, ...]


# IWizardHoleFeatureData2 members per kind. A member that does not apply to a
# hole type reads zero or raises; the SIZE match below fails loud if no member
# of the row's kind carries the printed value.
_WIZARD_DIAMETERS = (
    "HoleDiameter",
    "ThruHoleDiameter",
    "TapDrillDiameter",
    "ThruTapDrillDiameter",
    "CounterBoreDiameter",
    "CounterSinkDiameter",
)
_WIZARD_DEPTHS = (
    "HoleDepth",
    "ThruHoleDepth",
    "TapDrillDepth",
    "ThruTapDrillDepth",
    "CounterBoreDepth",
    "ThreadDepth",
)


def _wizard_lengths_mm(data: Any, members: Sequence[str]) -> list[float]:
    lengths = []
    for member in members:
        try:
            value = float(getattr(data, member)) * 1000.0
        except Exception:  # noqa: BLE001 - not a member of this hole type
            continue
        if value > 0.0:
            lengths.append(value)
    return lengths


def _display_dimensions(feature: Any) -> Iterator[tuple[int, str, float]]:
    """Each display dimension ``feature`` reaches, including its sub-features'
    (``IFeature.GetFirstDisplayDimension`` walks both), as
    (``swDimensionType_e``, owning feature name, value mm)."""
    display = feature.GetFirstDisplayDimension()
    while display is not None:
        display = _early_bound(display, "IDisplayDimension")
        dimension = _early_bound(display.GetDimension2(0), "IDimension")
        # FullName is "<dimension>@<owning feature>@<document>".
        parts = str(dimension.FullName).split("@")
        owner = parts[1] if len(parts) > 2 else ""
        yield int(display.Type2), owner, float(dimension.SystemValue) * 1000.0
        display = feature.GetNextDisplayDimension(display)


def _feature_dimension_lengths_mm(feature: Any) -> tuple[list[float], list[float]]:
    """A non-wizard hole feature's diameters and depths from its dimensions, mm.

    Diameters come from the diameter and radial dimensions of the feature and
    its sketches; depths only from linear dimensions the feature itself owns,
    never its sketches' (hole-centre coordinates, plane offsets).
    """
    diameter_type = _sw_type_info.constant("swDiameterDimension")
    radial_type = _sw_type_info.constant("swRadialDimension")
    linear_type = _sw_type_info.constant("swLinearDimension")
    name = str(feature.Name)
    diameters: list[float] = []
    depths: list[float] = []
    for kind, owner, value in _display_dimensions(feature):
        if not value > 0.0:
            continue
        if kind == diameter_type:
            diameters.append(value)
        elif kind == radial_type:
            diameters.append(2.0 * value)
        elif kind == linear_type and owner == name:
            depths.append(value)
    return diameters, depths


def _selected_hole_values(draw: Any, *, label: str) -> HoleValues:
    """Diameters and depths of the holes selected (mark 2) for ``InsertHoleTable3``.

    Each hole's feature is the one owning a cylindrical face on its selected
    edge: a Hole Wizard feature contributes its wizard data only, and any
    other hole feature its dimensions (``_feature_dimension_lengths_mm``).
    """
    selection_manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    features: dict[str, Any] = {}
    count = int(selection_manager.GetSelectedObjectCount2(2))
    for index in range(1, count + 1):
        edge = _early_bound(selection_manager.GetSelectedObject6(index, 2), "IEdge")
        owners = []
        for face in edge.GetTwoAdjacentFaces2() or ():
            if face is None:
                continue
            face = _early_bound(face, "IFace2")
            if _early_bound(face.GetSurface(), "ISurface").IsCylinder():
                owners.append(_early_bound(face.GetFeature(), "IFeature"))
        if not owners:
            raise RuntimeError(
                f"{label} hole-table edge {index} bounds no cylindrical hole face"
            )
        for feature in owners:
            features[str(feature.Name)] = feature
    if not features:
        raise RuntimeError(f"{label} hole table has no selected hole edges")
    diameters: list[float] = []
    depths: list[float] = []
    sources = []
    for name, feature in features.items():
        kind = str(feature.GetTypeName2())
        if kind == "HoleWzd":
            definition = feature.GetDefinition()
            if definition is None:
                raise RuntimeError(f"{label} Hole Wizard feature {name} has no definition")
            data = _early_bound(definition, "IWizardHoleFeatureData2")
            feature_diameters = _wizard_lengths_mm(data, _WIZARD_DIAMETERS)
            feature_depths = _wizard_lengths_mm(data, _WIZARD_DEPTHS)
        else:
            feature_diameters, feature_depths = _feature_dimension_lengths_mm(feature)
        if not feature_diameters:
            raise RuntimeError(
                f"{label} hole feature {name} ({kind}) reads no diameter from its "
                "Hole Wizard data or dimensions"
            )
        diameters += feature_diameters
        depths += feature_depths
        sources.append(f"{name}({kind})")
    _telemetry.info(
        f"{label} hole-table SIZE sources {sorted(sources)!r}: "
        f"diameters {sorted({round(d, 4) for d in diameters})!r} mm, "
        f"depths {sorted({round(d, 4) for d in depths})!r} mm"
    )
    return HoleValues(tuple(diameters), tuple(depths))


def full_precision_size(
    cell: str, holes: HoleValues, *, unit: str, places: int
) -> str:
    """``cell`` with its diameters and depths printed at ``places`` decimals.

    Each value is the one of ``holes``' diameters (after ``<MOD-DIAM>``) or
    depths (after ``<HOLE-DEPTH>``) that rounds half-up to the printed value;
    none or several distinct ones at ``places`` is an error, never a guess.
    """
    if not 0 <= places <= 8:
        raise ValueError(f"hole-table SIZE precision {places} is not 0..8 places")
    scale = LENGTH_UNITS[unit]
    step = Decimal(1).scaleb(-places)

    def rounded(value_mm: float, quantum: Decimal) -> Decimal:
        # Half-up, as SOLIDWORKS prints (5/16 in = .3125 prints .313); the
        # 1e-9 rounding first absorbs float noise in the values and the scale.
        return Decimal(str(round(value_mm / scale, 9))).quantize(quantum, ROUND_HALF_UP)

    def exact(match: re.Match[str]) -> str:
        symbol, gap, printed = match.groups()
        if printed is None:
            raise ValueError(f"hole-table SIZE {symbol} in {cell!r} has no value")
        printed_value = Decimal(printed)
        quantum = Decimal(1).scaleb(printed_value.as_tuple().exponent)
        values = holes.diameters_mm if symbol == "<MOD-DIAM>" else holes.depths_mm
        candidates = {
            str(rounded(value, step))
            for value in values
            if rounded(value, quantum) == printed_value
        }
        if len(candidates) != 1:
            raise ValueError(
                f"hole-table SIZE {symbol}{printed} in {cell!r} matches "
                f"{sorted(candidates)!r} at {places} places ({unit})"
            )
        (text,) = candidates
        if unit == "in" and text.startswith("0."):
            text = text[1:]  # inch sheets suppress the leading zero
        return f"{symbol}{gap}{text}"

    if "<MOD-DIAM>" not in cell:
        raise ValueError(f"hole-table SIZE cell has no drill diameter: {cell!r}")
    return _SIZE_VALUE.sub(exact, cell)


def _replace_size_column(
    draw: Any,
    table: Any,
    holes: HoleValues,
    *,
    combine_same_size: bool,
    unit: str,
    label: str,
) -> None:
    """Swap the native SIZE column for one written at the hole precision.

    Same title, width, cell text format and row heights as the native column;
    with ``combine_same_size`` consecutive rows printing alike merge, as the
    native ``IHoleTable.CombineSameSize`` merges them. Only the printed
    diameters and depths change.
    """
    extension = _early_bound(draw.Extension, "IModelDocExtension")
    places = int(
        extension.GetUserPreferenceInteger(
            _sw_type_info.constant("swDetailingLinearDimPrecision"),
            _sw_type_info.constant("swDetailingHoleDimension"),
        )
    )
    rows = range(1, int(table.RowCount))
    texts = {
        row: full_precision_size(
            str(table.Text2(row, _SIZE_COLUMN, False) or ""),
            holes,
            unit=unit,
            places=places,
        )
        for row in rows
    }
    width = float(table.GetColumnWidth(_SIZE_COLUMN))
    heights = {row: float(table.GetRowHeight(row)) for row in range(int(table.RowCount))}
    formats = {
        row: (
            bool(table.GetCellUseDocTextFormat(row, _SIZE_COLUMN)),
            table.GetCellTextFormat(row, _SIZE_COLUMN),
        )
        for row in range(int(table.RowCount))
    }
    if table.DeleteColumn2(_SIZE_COLUMN, False) is not True:
        raise RuntimeError(f"{label} native hole-table SIZE column did not delete")
    if (
        table.InsertColumn2(
            _INSERT_COLUMN_AFTER,
            _SIZE_COLUMN - 1,
            _SIZE_HEADING,
            _INSERT_COLUMN_DEFAULT_WIDTH,
        )
        is not True
    ):
        raise RuntimeError(f"{label} hole table refused the written SIZE column")
    if int(table.ColumnCount) != 4:
        raise RuntimeError(
            f"{label} hole table has {int(table.ColumnCount)} columns after "
            "the SIZE swap"
        )
    if table.SetColumnTitle2(_SIZE_COLUMN, _SIZE_HEADING, False) is not True:
        raise RuntimeError(f"{label} written SIZE column title did not set")
    for row, (use_doc, text_format) in formats.items():
        if not table.SetCellTextFormat(row, _SIZE_COLUMN, use_doc, text_format):
            raise RuntimeError(f"{label} SIZE row {row} refused the native text format")
    runs = size_merge_runs(texts) if combine_same_size else []
    followers = {row for first, last in runs for row in range(first + 1, last + 1)}
    for row, text in texts.items():
        if row in followers:
            continue  # a merged run prints its first row's cell only
        table.SetText2(row, _SIZE_COLUMN, False, text)
        shown = str(table.Text2(row, _SIZE_COLUMN, False) or "")
        if shown != text:
            raise RuntimeError(
                f"{label} hole-table SIZE row {row} did not persist: "
                f"wrote {text!r}, reads {shown!r}"
            )
    for first, last in runs:
        if not table.MergeCells(first, _SIZE_COLUMN, last, _SIZE_COLUMN):
            raise RuntimeError(f"{label} SIZE rows {first}-{last} did not merge")
    merged = merged_rows(table, _SIZE_COLUMN)
    expected = {row for first, last in runs for row in range(first, last + 1)}
    # IsCellMerged may or may not report a run's first (anchor) row.
    if not followers <= merged <= expected:
        raise RuntimeError(
            f"{label} SIZE merged rows {sorted(merged)!r}, expected {sorted(expected)!r}"
        )
    for first, _last in runs:
        shown = str(table.Text2(first, _SIZE_COLUMN, False) or "")
        if shown != texts[first]:
            raise RuntimeError(
                f"{label} merged SIZE rows from {first} read {shown!r}, "
                f"wrote {texts[first]!r}"
            )
    actual = float(table.SetColumnWidth(_SIZE_COLUMN, width, _TABLE_SIZE_CAN_CHANGE))
    if abs(actual - width) > 1e-6:
        raise RuntimeError(f"{label} SIZE column width did not persist: {actual!r}")
    grown = {}
    for row, height in heights.items():
        before = float(table.GetRowHeight(row))
        if abs(before - height) > 1e-6:
            grown[row] = round(before * 1000.0, 3)
            table.SetRowHeight(row, height, _TABLE_SIZE_CAN_CHANGE)
        actual = float(table.GetRowHeight(row))
        if abs(actual - height) > 1e-6:
            raise RuntimeError(
                f"{label} hole-table row {row} is {actual * 1000.0:.3f} mm high, "
                f"native {height * 1000.0:.3f} mm"
            )
    _telemetry.info(
        f"{label} hole-table SIZE written at {places} places: "
        f"{[text.splitlines()[0] for text in texts.values()]!r}, merged {runs!r}, "
        f"rows restored to native height {grown!r} (mm before restore)"
    )


def size_merge_runs(texts: dict[int, str]) -> list[tuple[int, int]]:
    """Row spans CombineSameSize merges: consecutive rows printing alike."""
    runs: list[tuple[int, int]] = []
    run: list[int] = []
    for row in sorted(texts):
        if run and row == run[-1] + 1 and texts[row] == texts[run[0]]:
            run.append(row)
            continue
        if len(run) > 1:
            runs.append((run[0], run[-1]))
        run = [row]
    if len(run) > 1:
        runs.append((run[0], run[-1]))
    return runs


def merged_rows(table: Any, column: int) -> set[int]:
    """Body rows whose ``column`` cell is merged with another cell."""
    rows = set()
    for row in range(1, int(table.RowCount)):
        # WithRow/WithColumn are [in, out] ints: seed them, read the tuple back.
        state = table.IsCellMerged(row, column, 0, 0)
        if bool(state[0] if isinstance(state, tuple) else state):
            rows.add(row)
    return rows


def _check_hole_table_locations(
    contents: Sequence[Sequence[str]],
    expected_mm: Sequence[tuple[float, float]],
    *,
    label: str,
    unit: str = "mm",
    tol_mm: float = 0.02,
) -> None:
    """Match every printed X/Y LOC cell against an expected station, one-to-one.

    Catches mis-anchored origins that shift every coordinate while passing
    header/row-count checks. Matches stations as an unordered set (rows are
    tag-ordered) within ``tol_mm`` (2-decimal mm rounds up to 0.005 mm;
    3-decimal inch up to 0.0127 mm).
    """
    if len(expected_mm) != len(contents) - 1:
        raise RuntimeError(
            f"{label} hole table: {len(expected_mm)} expected locations for "
            f"{len(contents) - 1} rows"
        )
    scale = LENGTH_UNITS[unit]
    printed: list[tuple[float, float, str]] = []
    for row in contents[1:]:
        try:
            printed.append((float(row[1]) * scale, float(row[2]) * scale, row[0]))
        except ValueError as error:
            raise RuntimeError(
                f"{label} hole table: unparseable LOC cells in row {row!r}"
            ) from error
    unmatched = list(range(len(printed)))
    for ex, ey in expected_mm:
        hit = next(
            (
                index
                for index in unmatched
                if abs(printed[index][0] - ex) <= tol_mm
                and abs(printed[index][1] - ey) <= tol_mm
            ),
            None,
        )
        if hit is None:
            table_dump = ", ".join(f"{tag}({x:g}, {y:g})" for x, y, tag in printed)
            raise RuntimeError(
                f"{label} hole table: no printed row matches expected "
                f"({ex:g}, {ey:g}) mm within {tol_mm}; table: {table_dump}"
            )
        unmatched.remove(hit)
    _telemetry.success(
        f"{label} hole table locations verified: {len(expected_mm)} stations "
        f"within {tol_mm} mm"
    )


def bom_table_template(adapter: Any) -> Path:
    """Path to the install's standard BOM table template (``bom-standard.sldbomtbt``)."""
    executable = adapter._attempt(
        lambda: adapter.swApp.GetExecutablePath(), default=None
    )
    if not executable:
        raise RuntimeError("SolidWorks executable path is unavailable")
    install_root = Path(str(executable)).parent
    relative = Path("lang") / "english" / "bom-standard.sldbomtbt"
    candidates = (install_root / relative, install_root / "SOLIDWORKS" / relative)
    for template in candidates:
        if template.is_file():
            return template
    raise FileNotFoundError(
        "native BOM-table template is missing; checked "
        + ", ".join(str(path) for path in candidates)
    )


def _bom_identity_map(
    expected_components: Sequence[str], identity_aliases: dict[str, str] | None
) -> dict[str, str]:
    """Map every accepted BOM identity to one normalized component stem."""
    expected = {component.strip().lower() for component in expected_components}
    if len(expected) != len(expected_components):
        raise ValueError("BOM expected-component identities are not unique")
    identities = {component: component for component in expected}
    for alias, component in (identity_aliases or {}).items():
        normalized_alias = alias.strip().lower()
        normalized_component = component.strip().lower()
        if normalized_component not in expected:
            raise ValueError(
                f"BOM identity alias {alias!r} targets unknown component {component!r}"
            )
        existing = identities.get(normalized_alias)
        if existing is not None and existing != normalized_component:
            raise ValueError(
                f"BOM identity alias {alias!r} maps to both "
                f"{existing!r} and {normalized_component!r}"
            )
        identities[normalized_alias] = normalized_component
    return identities


@_telemetry.traced("drawing.bom_row_identities")
def bom_row_identities(
    table: Any,
    *,
    configuration: str,
    component_identities: dict[str, tuple[str, str | None]],
) -> dict[str, int]:
    """Associate logical rows through native components, never displayed Number.

    Members of a shared purchased file share a released Number while
    interchangeable occurrences of one member share a row. ``None`` permits any
    configuration of an unambiguous file family (e.g., grouped transgear wheels).
    """
    from _component_references import component_identity, member_configuration

    if not configuration:
        raise ValueError("a top-level BOM requires its assembly configuration")
    expected: dict[tuple[str, str | None], str] = {}
    for logical, (stem, member) in component_identities.items():
        identity = (
            stem.casefold(),
            member_configuration(member) if member is not None else None,
        )
        if identity in expected:
            raise ValueError(
                f"BOM rows {expected[identity]!r} and {logical!r} share {identity!r}"
            )
        expected[identity] = logical
    annotation = _sw_type_info.early_bound_or_flag(
        table, "IBomTableAnnotation", "GetComponents2"
    )
    row_count = int(table.RowCount)
    result: dict[str, int] = {}
    observed: dict[tuple[int, str, str], int] = {}
    row_count_after = -1
    try:
        for row in range(1, row_count):
            components = tuple(
                component
                for _, component in by_name(
                    annotation.GetComponents2(row, configuration)
                )
            )
            if not components:
                raise RuntimeError(f"BOM row {row} has no native component association")
            row_keys: set[str] = set()
            for component in components:
                stem, member = component_identity(component)
                native_key = (row, stem, member)
                if native_key in observed or len(observed) < 64:
                    observed[native_key] = observed.get(native_key, 0) + 1
                matches = {
                    logical
                    for (file_stem, member_name), logical in expected.items()
                    if file_stem == stem and member_name in (None, member)
                }
                if len(matches) != 1:
                    raise RuntimeError(
                        f"BOM row {row} component {(stem, member)!r} matches "
                        f"{sorted(matches)!r}; expected one logical member"
                    )
                row_keys.update(matches)
            if len(row_keys) != 1:
                raise RuntimeError(
                    f"BOM row {row} merged distinct members {sorted(row_keys)!r}"
                )
            logical = row_keys.pop()
            if logical in result:
                raise RuntimeError(f"BOM member {logical!r} appears in multiple rows")
            result[logical] = row
        row_count_after = int(table.RowCount)
        if row_count_after != row_count:
            raise RuntimeError(
                f"BOM row count changed while reading native associations: "
                f"{row_count} -> {row_count_after}"
            )
        missing = sorted(set(component_identities) - result.keys())
        if missing:
            raise RuntimeError(
                f"BOM native associations are missing members {missing!r}"
            )
    finally:
        _telemetry.annotate(
            configuration=configuration,
            rows_before=row_count,
            rows_after=row_count_after,
            expected_members=len(component_identities),
            observed_members=tuple(
                f"{row}:{stem[:96]}@{member[:96]}={count}"
                for (row, stem, member), count in observed.items()
            ),
        )
    return result


def _bom_visibility_offset(
    table: Any, kinds: Sequence[Any], declared: int, *, label: str
) -> tuple[int, int]:
    """Locate latent Quantity columns for deselected BOM configurations.

    A top-level BOM keeps one Quantity column per configuration in
    ``IBomFeature.GetConfigurations`` order. Only the selected configuration
    appears in the typed/title/text ``IncludeHidden`` index domain, while
    ``TotalColumnCount`` and 0-based ``ColumnHidden``/``SetColumnHidden`` count
    every deselected latent column too. Returns ``(typed_qty_index,
    preceding_latent_count)``.
    """
    annotation = _sw_type_info.early_bound_or_flag(
        table, "IBomTableAnnotation", "BomFeature"
    )
    feature = annotation.BomFeature
    if feature is None:
        raise RuntimeError(f"{label} BOM table has no BOM feature")
    feature = _sw_type_info.early_bound_or_flag(
        feature, "IBomFeature", "GetConfigurations"
    )
    names, visibility = feature.GetConfigurations(False, None)
    names = tuple(names or ())
    visibility = tuple(visibility or ())
    if (
        not names
        or any(type(name) is not str or not name for name in names)
        or len(set(names)) != len(names)
        or len(visibility) != len(names)
        or any(type(visible) is not bool for visible in visibility)
        or sum(visibility) != 1
    ):
        raise RuntimeError(
            f"{label} BOM column visibility needs exactly one selected "
            f"configuration: names={repr(names)[:256]}, "
            f"visibility={repr(visibility)[:128]}"
        )
    quantities = [index for index, kind in enumerate(kinds) if kind == 203]
    latent = declared - len(kinds)
    if len(quantities) != 1 or latent != len(names) - 1:
        raise RuntimeError(
            f"{label} BOM Quantity columns do not match its configurations: "
            f"typed Quantity indices {quantities}, {latent} latent columns, "
            f"{len(names)} configurations"
        )
    return quantities[0], visibility.index(True)


def _bom_typed_visibility(
    table: Any, physical_column: int, *, label: str
) -> tuple[int, int]:
    """Map a typed physical column; return it with the typed-prefix length."""
    if type(physical_column) is not int or physical_column < 0:
        raise ValueError(f"{label} BOM physical column must be a nonnegative integer")
    declared = int(table.TotalColumnCount)
    kinds: list[Any] = []
    for index in range(declared):
        kind = table.GetColumnType3(index, True)[0]
        if type(kind) is int and kind == -1:
            break
        kinds.append(kind)
    quantity, latent_before = _bom_visibility_offset(
        table, kinds, declared, label=label
    )
    return (
        physical_column + (latent_before if physical_column >= quantity else 0),
        len(kinds),
    )


def _bom_visibility_index(table: Any, physical_column: int, *, label: str) -> int:
    """Translate a typed physical column into the native visibility domain.

    Beyond-prefix indices are mapped for diagnostic reads only; mutate through
    :func:`_bom_mutable_visibility_index`.
    """
    return _bom_typed_visibility(table, physical_column, label=label)[0]


def _bom_mutable_visibility_index(
    table: Any, physical_column: int, *, label: str
) -> int:
    """The visibility slot of an existing typed column, safe to mutate.

    A beyond-prefix index can land on a deselected configuration's latent
    Quantity, which ``SetColumnHidden`` would materialize as a real column.
    """
    index, typed = _bom_typed_visibility(table, physical_column, label=label)
    if physical_column >= typed:
        raise ValueError(
            f"{label} BOM physical column {physical_column} is not one of its "
            f"{typed} typed columns"
        )
    return index


def _bom_column_hidden_at(
    table: Any, visibility_index: int, physical_column: int, *, label: str
) -> bool:
    hidden = table.ColumnHidden(visibility_index)
    if type(hidden) is not bool:
        raise RuntimeError(
            f"{label} BOM column visibility is not BOOL at physical index "
            f"{physical_column}"
        )
    return hidden


def _bom_column_hidden(table: Any, physical_column: int, *, label: str) -> bool:
    """Read the native visibility of a typed physical column."""
    index = _bom_visibility_index(table, physical_column, label=label)
    return _bom_column_hidden_at(table, index, physical_column, label=label)


def _set_bom_column_hidden(
    table: Any, physical_column: int, hidden: bool, *, label: str
) -> None:
    """Set visibility without changing physical typed/text or width indexing."""
    if type(physical_column) is not int or physical_column < 0:
        raise ValueError(f"{label} BOM physical column must be a nonnegative integer")
    if type(hidden) is not bool:
        raise ValueError(f"{label} BOM column hidden state must be BOOL")
    index = _bom_mutable_visibility_index(table, physical_column, label=label)
    table.SetColumnHidden(index, hidden)  # VT_VOID, not success.


def _bom_physical_columns(table: Any, *, label: str) -> tuple[tuple[int, bool], ...]:
    """Read the complete typed prefix, proving any advertised empty tail."""
    annotation = _sw_type_info.early_bound_or_flag(
        table, "IBomTableAnnotation", "GetColumnCustomProperty"
    )

    def unsupported(index: int, physical_type: Any) -> tuple[Any, ...]:
        visible_type = table.GetColumnType3(index, False)
        titles = (
            table.GetColumnTitle2(index, True),
            table.GetColumnTitle2(index, False),
        )
        headers = (
            table.DisplayedText2(0, index, True),
            table.DisplayedText2(0, index, False),
        )
        width = table.GetColumnWidth(index)
        hidden = _bom_column_hidden_at(table, visibility(index), index, label=label)
        binding = annotation.GetColumnCustomProperty(index)
        for kind, property_data, status in (physical_type, visible_type):
            if (
                type(kind) is not int
                or kind != -1
                or property_data is not None
                or type(status) is not int
                or status not in (0, 1)  # Observed Success / documented InvalidIndex.
            ):
                raise RuntimeError(
                    f"{label} BOM unsupported column type at physical index {index}"
                )
        if (
            titles != ("", "")
            or headers != ("", "")
            or type(width) is not float
            or width != 0.0
            or hidden is not False
            or binding != ""
        ):
            raise RuntimeError(
                f"{label} BOM nonempty unsupported column at physical index {index}"
            )
        return (physical_type, visible_type, titles, headers, width, hidden, binding)

    try:
        visible = int(table.ColumnCount)
        declared = int(table.TotalColumnCount)
        if not 1 <= visible <= declared <= 16:
            raise RuntimeError(
                f"{label} BOM physical column census bounds are {visible}/{declared}"
            )
        # Discover the whole typed prefix before reading visibility: latent
        # Quantity columns shift the visibility domain, not the typed one.
        typed_prefix: list[Any] = []
        typed_tail: list[tuple[int, Any]] = []
        in_tail = False
        for index in range(declared):
            physical_type = table.GetColumnType3(index, True)
            kind, _property_data, status = physical_type
            if type(kind) is int and kind == -1:
                typed_tail.append((index, physical_type))
                in_tail = True
                continue
            if (
                in_tail
                or type(kind) is not int
                or not (kind == 0 or 201 <= kind <= 211)
                or type(status) is not int
                or status != 0
            ):
                raise RuntimeError(
                    f"{label} BOM invalid typed column prefix at physical index {index}"
                )
            typed_prefix.append(physical_type)

        quantity, latent_before = _bom_visibility_offset(
            table, [physical_type[0] for physical_type in typed_prefix], declared,
            label=label,
        )

        def visibility(index: int) -> int:
            return index + (latent_before if index >= quantity else 0)

        physical: list[tuple[int, bool]] = []
        metadata: list[tuple[Any, Any, Any]] = []
        visible_index = 0
        for index, physical_type in enumerate(typed_prefix):
            kind, _property_data, _status = physical_type
            hidden = _bom_column_hidden_at(table, visibility(index), index, label=label)
            # The unversioned width accessor uses visible positions, not the
            # visibility domain. Hidden reads only prove a finite nonnegative
            # accessor result; they do not measure hidden width.
            width = table.GetColumnWidth(index if hidden else visible_index)
            if not hidden:
                visible_index += 1
            if (
                type(width) is not float
                or not isfinite(width)
                or width < 0.0
                or (not hidden and width == 0.0)
            ):
                raise RuntimeError(
                    f"{label} BOM invalid column visibility/width at physical index "
                    f"{index}: hidden={hidden!r} width={width!r} "
                    f"visibility_index={visibility(index)} ColumnCount={visible} "
                    f"TotalColumnCount={declared} kinds="
                    f"{[physical_type[0] for physical_type in typed_prefix]}"
                )
            physical.append((kind, hidden))
            metadata.append(
                (
                    physical_type,
                    table.GetColumnTitle2(index, True),
                    table.DisplayedText2(0, index, True),
                )
            )
        if not physical or sum(not hidden for _kind, hidden in physical) != visible:
            raise RuntimeError(
                f"{label} BOM typed column visibility count does not match {visible}"
            )
        # Advertised empty slots must match two independent beyond-count
        # controls in every accessor domain, including mapped visibility.
        control = unsupported(declared, table.GetColumnType3(declared, True))
        if control != unsupported(
            declared + 1, table.GetColumnType3(declared + 1, True)
        ):
            raise RuntimeError(f"{label} BOM unsupported column controls disagree")
        for index, physical_type in typed_tail:
            if unsupported(index, physical_type) != control:
                raise RuntimeError(
                    f"{label} BOM unsupported column tail disagrees at {index}"
                )
        visible_indices = [
            index for index, (_kind, hidden) in enumerate(physical) if not hidden
        ]
        for visible_index, physical_index in enumerate(visible_indices):
            visible_type = table.GetColumnType3(visible_index, False)
            kind, _property_data, status = visible_type
            projected = (
                visible_type,
                table.GetColumnTitle2(visible_index, False),
                table.DisplayedText2(0, visible_index, False),
            )
            if (
                type(kind) is not int
                or type(status) is not int
                or status != 0
                or projected != metadata[physical_index]
            ):
                observations = ""
                try:
                    columns = tuple(
                        (
                            index, visibility(index), kind, hidden,
                            repr(metadata[index][0])[:192],
                            str(metadata[index][1])[:96],
                            str(metadata[index][2])[:96],
                        )
                        for index, (kind, hidden) in enumerate(physical)
                    )
                    observations = (
                        f"; ColumnCount={visible}, TotalColumnCount={declared}; "
                        f"columns(physical,visibility_index,kind,hidden,type,title,header)"
                        f"={columns!r}; visible_read={repr(projected)[:512]}"
                    )
                except Exception:
                    pass  # Failure evidence must not replace the strict refusal.
                raise RuntimeError(
                    f"{label} BOM visible column projection disagrees at "
                    f"{visible_index} (physical {physical_index}){observations}"
                )
        return tuple(physical)
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError(f"{label} BOM physical column census read failed") from error


def _require_all_visible_bom(
    table: Any, *, label: str, stage: str
) -> tuple[tuple[int, bool], ...]:
    """Read-only precondition of a structural edit: no hidden rows or columns."""
    rows = int(table.RowCount)
    if int(table.TotalRowCount) != rows:
        raise RuntimeError(f"{label} BOM has hidden rows before {stage}")
    for row in range(rows):
        if table.RowHidden(row) is not False:
            raise RuntimeError(f"{label} BOM row {row} is not proven visible")
    physical = _bom_physical_columns(table, label=label)
    if any(hidden for _kind, hidden in physical):
        raise RuntimeError(f"{label} BOM starts with typed hidden columns")
    return physical


def _bind_bom_number_property(
    adapter: Any,
    table: Any,
    *,
    configuration: str,
    label: str,
) -> None:
    """Display associative Numbers without replacing the native grouping column."""
    physical = _require_all_visible_bom(table, label=label, stage="Number binding")
    headers = [
        str(table.DisplayedText2(0, column, True) or "").strip().upper()
        for column in range(int(table.ColumnCount))
    ]
    if "PART NUMBER" not in headers:
        raise RuntimeError(f"{label} BOM has no PART NUMBER column")
    column = headers.index("PART NUMBER")
    visible_columns = int(table.ColumnCount)
    if [index for index, (kind, _hidden) in enumerate(physical) if kind == 201] != [
        column
    ]:
        raise RuntimeError(f"{label} BOM has no unique native PART NUMBER column")
    # Keep the native grouping key intact and physically last. Only the new
    # user-defined column is bound to the released Number custom property.
    native_column = len(physical) - 1
    moved = physical[:column] + physical[column + 1 :] + (physical[column],)
    if column != native_column:
        result = table.MoveColumn(
            column,
            3,
            native_column,  # swTableItemInsertPosition_After
        )
        if not result:
            raise RuntimeError(f"{label} BOM native column could not be moved")
        if _bom_physical_columns(table, label=label) != moved:
            raise RuntimeError(f"{label} BOM column sequence changed during move")
    result = table.InsertColumn2(
        2,
        column,
        "PART NUMBER",
        0,  # Before; swInsertColumn_DefaultWidth
    )
    if not result:
        raise RuntimeError(f"{label} BOM Number column could not be inserted")
    inserted = _bom_physical_columns(table, label=label)
    if (
        len(inserted) != len(moved) + 1
        or inserted[column] != (204, False)
        or inserted != moved[:column] + (inserted[column],) + moved[column:]
    ):
        raise RuntimeError(f"{label} BOM column sequence changed during insertion")
    native_column = len(inserted) - 1
    annotation = _sw_type_info.early_bound_or_flag(
        table, "IBomTableAnnotation", "SetColumnCustomProperty"
    )
    # Bind the already-204 column while every real column is still visible.
    result = annotation.SetColumnCustomProperty(column, "Number")
    if result is not True:
        raise RuntimeError(
            f"{label} BOM Number property binding failed: {result!r}"
        )
    if str(annotation.GetColumnCustomProperty(column) or "") != "Number":
        raise RuntimeError(f"{label} BOM Number property binding did not persist")
    if _bom_physical_columns(table, label=label) != inserted:
        raise RuntimeError(f"{label} BOM column sequence changed during Number binding")
    _set_bom_column_hidden(table, native_column, True, label=label)
    retained = inserted[:-1] + ((201, True),)
    if _bom_physical_columns(table, label=label) != retained:
        raise RuntimeError(f"{label} BOM retained native column is not hidden")
    if not table.SetColumnTitle2(column, "PART NUMBER", True):
        raise RuntimeError(f"{label} BOM PART NUMBER header could not be restored")
    rebuild_drawing(adapter, label="bind_bom_number_property")
    if int(table.ColumnCount) != visible_columns:
        raise RuntimeError(f"{label} BOM visible column count changed")
    validate_bom_number_property(table, configuration=configuration, label=label)


def _bom_number_column(table: Any, *, label: str) -> int:
    """Rediscover physical columns after SKU insertion, splitting or rebuilding."""
    visible = int(table.ColumnCount)
    physical = _bom_physical_columns(table, label=label)
    if len(physical) != visible + 1:
        raise RuntimeError(
            f"{label} BOM retained native column count is {visible}/{len(physical)}"
        )
    native_columns: list[int] = []
    number_columns: list[int] = []
    for index, (kind, hidden) in enumerate(physical):
        if hidden is not (index == visible):
            raise RuntimeError(
                f"{label} BOM visible columns are not a contiguous prefix"
            )
        if int(kind) == 201:  # swBomTableColumnType_PartNumber
            native_columns.append(index)
        if (
            index < visible
            and str(table.DisplayedText2(0, index, True) or "").strip().upper()
            == "PART NUMBER"
        ):
            # The BOM property getter proves the binding, not this raw variant.
            if int(kind) != 204:
                raise RuntimeError(f"{label} BOM Number column type/property changed")
            number_columns.append(index)
    if native_columns != [len(physical) - 1]:
        raise RuntimeError(f"{label} BOM has no unique trailing native column")
    if len(number_columns) != 1:
        raise RuntimeError(f"{label} BOM has no unique PART NUMBER column")
    return number_columns[0]


def validate_bom_number_property(
    table: Any,
    *,
    configuration: str,
    label: str,
    expected_rows: int | None = None,
    row_indices: Sequence[int] | None = None,
    occurrence_quantities: bool = False,
) -> BomSnapshot:
    """Read-prove columns/rows and snapshot membership, Number and quantity.

    Split pieces supply global ``row_indices``, never local renumbering.
    ``occurrence_quantities`` is an explicit count-based assembly contract;
    bulk or length quantities must leave it disabled.
    """
    from _com import _early_bound
    from _component_references import component_identity

    row_count = int(table.RowCount)
    if row_count < 2 or (expected_rows is not None and row_count != expected_rows):
        raise RuntimeError(
            f"{label} BOM Number proof has {row_count} rows; "
            f"expected {expected_rows if expected_rows is not None else 'at least 2'}"
        )
    data_rows = tuple(range(1, row_count) if row_indices is None else row_indices)
    if (
        not data_rows
        or len(set(data_rows)) != len(data_rows)
        or any(type(row) is not int or row < 1 for row in data_rows)
    ):
        raise RuntimeError(f"{label} BOM Number proof has invalid data row indices")
    if row_indices is None and int(table.TotalRowCount) != row_count:
        raise RuntimeError(f"{label} BOM Number proof has hidden rows")
    hidden_rows: list[list[Any]] = []
    try:
        for row in (0, *data_rows):
            try:
                hidden = table.RowHidden(row)
            except Exception as error:
                hidden_rows.append([row, f"{type(error).__name__}: {error}"[:160]])
                raise
            hidden_rows.append([row, hidden])
            if hidden is not False:
                raise RuntimeError(f"{label} BOM row {row} is not proven visible")
    finally:
        if row_indices is not None:
            # The caller has already proved these global rows belong to this
            # split piece. Record native visibility evidence, never infer it
            # from a false result on an unchecked row index.
            try:
                proof = {
                    "configuration": configuration,
                    "rows": row_count,
                    "total_rows": int(table.TotalRowCount),
                    "global_rows": list(data_rows[:64]),
                    "hidden": hidden_rows[:65],
                    "truncated": len(data_rows) > 64,
                }
                payload = json.dumps(proof, separators=(",", ":"))
                _telemetry.annotate(bom_split_row_visibility=payload)
                _telemetry.info("drawing.bom_split_row_visibility " + payload)
            except Exception:
                pass  # Visibility diagnostics cannot replace the strict proof.
    column = _bom_number_column(table, label=label)
    annotation = _sw_type_info.early_bound_or_flag(
        table, "IBomTableAnnotation", "GetColumnCustomProperty", "GetComponents2"
    )
    if str(annotation.GetColumnCustomProperty(column) or "") != "Number":
        raise RuntimeError(f"{label} BOM Number property binding did not persist")
    # Rediscovery above proves the visible physical columns are a contiguous
    # prefix, including after SKU insertion; only then map visible indices.
    visible_physical = tuple(range(int(table.ColumnCount)))
    quantity_columns = [
        index
        for index in visible_physical
        if table.GetColumnType3(index, True)[0] == 203
        and str(table.DisplayedText2(0, index, True) or "")
        .strip()
        .upper()
        .startswith("QTY")
    ]
    if len(quantity_columns) != 1:
        raise RuntimeError(f"{label} BOM has no unique quantity column")
    quantity_column = quantity_columns[0]

    def visible_cell(row: int, physical_column: int, name: str) -> str:
        physical_text = str(
            table.DisplayedText2(row, physical_column, True) or ""
        )
        visible_text = str(
            table.DisplayedText2(
                row, visible_physical.index(physical_column), False
            )
            or ""
        )
        if visible_text != physical_text:
            raise RuntimeError(
                f"{label} BOM row {row}: visible {name} {visible_text!r} "
                f"does not match physical {name} {physical_text!r}"
            )
        return physical_text.strip()

    visible_cell(0, column, "Number header")
    visible_cell(0, quantity_column, "quantity header")
    snapshot: list[tuple[int, tuple[tuple[str, str, int], ...], str, str]] = []
    for row in data_rows:
        components = by_name(annotation.GetComponents2(row, configuration))
        if not components:
            raise RuntimeError(f"{label} BOM row {row} has no native components")
        numbers: set[str] = set()
        identities: dict[tuple[str, str], int] = {}
        for name, component in components:
            identity = component_identity(component)
            identities[identity] = identities.get(identity, 0) + 1
            native = component.GetModelDoc2()
            if native is None:
                raise RuntimeError(
                    f"{label} BOM row {row}: component document is not resolved"
                )
            native = _early_bound(native, "IModelDoc2")
            member = str(component.ReferencedConfiguration or "")
            # SOLIDWORKS uses a configuration property before its document
            # property. Read the actual member, including Simplified children.
            number = str(
                native.GetCustomInfoValue(member, "Number")
                or native.GetCustomInfoValue("", "Number")
                or ""
            ).strip()
            if not number:
                raise RuntimeError(
                    f"{label} BOM row {row}: {name!r} "
                    f"configuration {member!r} has no Number property"
                )
            numbers.add(number)
        displayed = visible_cell(row, column, "Number")
        if len(numbers) != 1 or displayed not in numbers:
            raise RuntimeError(
                f"{label} BOM row {row}: associative Number {displayed!r} "
                f"does not match native component Numbers {sorted(numbers)!r}"
            )
        quantity = visible_cell(row, quantity_column, "quantity")
        if occurrence_quantities:
            # Only the four count-based assembly consumers opt in. Bulk/length
            # quantities must not be inferred from the number of native objects.
            try:
                printed_count = int(quantity)
            except ValueError:
                printed_count = -1
            if printed_count != len(components):
                raise RuntimeError(
                    f"{label} BOM row {row}: native occurrence count "
                    f"{len(components)} does not match printed quantity {quantity!r}"
                )
        snapshot.append(
            (
                row,
                tuple(
                    sorted(
                        (stem, member, count)
                        for (stem, member), count in identities.items()
                    )
                ),
                displayed,
                quantity,
            )
        )
    if int(table.RowCount) != row_count:
        raise RuntimeError(f"{label} BOM rows changed during its Number proof")
    return tuple(snapshot)


@_telemetry.traced("drawing.bom_table", label_param="label")
def insert_bom_table(
    adapter: Any,
    view: Any,
    *,
    anchor_xy: tuple[float, float],
    expected_components: Sequence[str],
    descriptions: dict[str, str] | None = None,
    identity_aliases: dict[str, str] | None = None,
    component_identities: dict[str, tuple[str, str | None]] | None = None,
    part_number_property: Literal["Number"] | None = None,
    configuration_grouping: Literal["separate", "same-part", "same-name"] = "separate",
    configuration: str | None = None,
    label: str,
) -> Any:
    """Insert and validate a top-level parts BOM for an assembly drawing view.

    Uses ``IView.InsertBomTable6`` with ``bom-standard.sldbomtbt`` anchored
    top-left at ``anchor_xy`` (sheet meters) and verifies one row per
    ``expected_components`` entry. Use ``identity_aliases`` for displayed
    identity remapping, ``component_identities`` when Numbers repeat across
    configured members, ``part_number_property="Number"`` for an associative
    PART NUMBER column, and ``configuration`` to override the view's
    configuration before layout authoring. When ``descriptions`` is supplied,
    unlinks the template's ``$PRP:"Description"`` column first so cell writes
    stay in the drawing instead of mutating component models. Returns
    ``ITableAnnotation``.
    """
    grouping_values = {"separate": 1, "same-part": 2, "same-name": 3}
    if configuration_grouping not in grouping_values:
        raise ValueError(f"unsupported BOM grouping {configuration_grouping!r}")
    if component_identities is not None and set(component_identities) != set(
        expected_components
    ):
        raise ValueError("BOM native identities must cover exactly the expected rows")
    if part_number_property not in (None, "Number"):
        raise ValueError("only the released Number custom property is supported")
    if part_number_property is not None and component_identities is None:
        raise ValueError("an associative Number column requires native row identities")
    if configuration is not None and not configuration.strip():
        raise ValueError("an explicit BOM configuration must be nonempty")
    if descriptions:
        blank = sorted(
            key for key, text in descriptions.items()
            if not isinstance(text, str) or not text.strip()
        )
        if blank:
            raise ValueError(f"{label} BOM descriptions are blank for {blank}")
    _activate_and_select_view(adapter, view, label=label)
    draw = adapter.currentModel
    if configuration is None:
        configuration = str(
            adapter._get_attr_or_call(view, "ReferencedConfiguration") or "Default"
        )
    bom = view.InsertBomTable6(
        False,  # UseAnchorPoint=False -> place at the explicit X/Y below
        anchor_xy[0],
        anchor_xy[1],
        1,  # swBomConfigurationAnchorType_e.swBOMConfigurationAnchor_TopLeft
        2,  # swBomType_e.swBomType_TopLevelOnly
        "",  # Configuration: top-level BOMs bind configs via SetConfigurations
        str(bom_table_template(adapter)),
        False,  # Hidden
        0,  # swNumberingType_e.swNumberingType_None (non-indented BOM)
        False,  # DetailedCutList
        False,  # DissolvePartLevelRows
        configuration_grouping == "same-part",
    )
    draw.ClearSelection2(True)
    if bom is None:
        raise RuntimeError(f"SolidWorks failed to create the {label} BOM table")
    # Top-level membership is selected through IBomFeature, not the insertion
    # Configuration argument. Set every available configuration's visibility
    # explicitly, instead of relying on the drawing-creation selection.
    bom = _sw_type_info.early_bound_or_flag(bom, "IBomTableAnnotation", "BomFeature")
    feature = adapter._get_attr_or_call(bom, "BomFeature")
    if feature is None:
        raise RuntimeError(f"{label} BOM table has no BOM feature")
    feature = _sw_type_info.early_bound_or_flag(
        feature,
        "IBomFeature",
        "SetConfigurations",
        "GetConfigurations",
        "PartConfigurationGrouping",
        "DisplayAsOneItem",
    )
    names, _visibility = feature.GetConfigurations(False, None)
    names = tuple(names or ())
    if (
        not names
        or any(type(name) is not str or not name for name in names)
        or len(set(names)) != len(names)
        or configuration not in names
    ):
        raise RuntimeError(
            f"{label} BOM requested configuration {configuration!r} is not "
            f"uniquely available: {repr(names)[:512]}"
        )
    # Use the complete available-name/visibility contract, including explicit
    # false flags for every other configuration, before authoring any columns.
    if feature.SetConfigurations(
        False,
        bool_array([name == configuration for name in names]),
        bstr_array(names),
    ) is not True:
        raise RuntimeError(
            f"failed to bind {label} BOM table to configuration {configuration!r}"
        )
    settled_names, settled_visibility = feature.GetConfigurations(False, None)
    settled_names = tuple(settled_names or ())
    settled_visibility = tuple(settled_visibility or ())
    if (
        len(settled_names) != len(names)
        or any(type(name) is not str for name in settled_names)
        or set(settled_names) != set(names)
        or len(settled_visibility) != len(settled_names)
        or any(type(visible) is not bool for visible in settled_visibility)
        or any(
            visible is not (name == configuration)
            for name, visible in zip(settled_names, settled_visibility, strict=True)
        )
    ):
        raise RuntimeError(
            f"{label} BOM configuration selection did not persist for "
            f"{configuration!r}: names={repr(settled_names)[:512]}, "
            f"visibility={repr(settled_visibility)[:256]}"
        )
    _telemetry.annotate(
        bom_configuration_names=settled_names,
        bom_configuration_visibility=settled_visibility,
    )
    # swDisplay_ConfigurationWithSameName_AsOneItem=3 groups the internal BOM
    # names, not the displayed released Number custom property. Retain the
    # established setter order and materialize grouped rows before binding it.
    grouping_value = grouping_values[configuration_grouping]
    setattr(feature, "PartConfigurationGrouping", grouping_value)
    setattr(feature, "DisplayAsOneItem", configuration_grouping == "same-part")
    draw.ForceRebuild3(False)
    rebuild_drawing(adapter, label="insert_bom_table")
    table = _sw_type_info.early_bound(bom, "ITableAnnotation")
    if not _sw_type_info.is_early_bound(table, "ITableAnnotation"):
        raise RuntimeError("ITableAnnotation early-bound wrapper is unavailable")
    _telemetry.annotate(
        configuration=configuration,
        rows_before_number_binding=int(table.RowCount),
        expected_rows=1 + len(expected_components),
        grouping_requested=grouping_values[configuration_grouping],
    )
    if descriptions:
        # Structural edits only while every real column is still visible.
        headers = [
            str(table.DisplayedText2(0, index, True) or "").strip().upper()
            for index in range(int(table.ColumnCount))
        ]
        if headers.count("DESCRIPTION") != 1:
            raise RuntimeError(f"{label} BOM header has no unique DESCRIPTION: {headers!r}")
        _unlink_bom_description_column(
            adapter, table, headers.index("DESCRIPTION"), label=label
        )
    if part_number_property is not None:
        _bind_bom_number_property(
            adapter,
            table,
            configuration=configuration,
            label=label,
        )
    _telemetry.annotate(rows_after_number_binding=int(table.RowCount))
    actual_grouping = int(
        adapter._get_attr_or_call(feature, "PartConfigurationGrouping") or 0
    )
    actual_one_item = bool(adapter._get_attr_or_call(feature, "DisplayAsOneItem"))
    _telemetry.annotate(
        grouping_after_setup=actual_grouping,
        one_item_after_setup=actual_one_item,
    )
    if actual_grouping != grouping_value or actual_one_item != (
        configuration_grouping == "same-part"
    ):
        raise RuntimeError(
            f"{label} BOM configuration grouping did not persist: "
            f"grouping={actual_grouping}, one_item={actual_one_item}"
        )
    rows = int(table.RowCount)
    columns = int(table.ColumnCount)
    if int(table.TotalRowCount) != rows:
        raise RuntimeError(f"{label} BOM has hidden rows before cell readback")
    for row in range(rows):
        if table.RowHidden(row) is not False:
            raise RuntimeError(f"{label} BOM row {row} is not proven visible")
    contents = tuple(
        tuple(
            str(
                adapter._attempt(
                    lambda row=row, column=column: table.DisplayedText2(
                        row, column, True
                    )
                )
                or ""
            )
            for column in range(columns)
        )
        for row in range(rows)
    )
    expected_rows = 1 + len(expected_components)
    if rows != expected_rows or columns < 3:
        raise RuntimeError(
            f"{label} BOM table is {rows}x{columns}, expected {expected_rows} rows: "
            f"{contents!r}"
        )
    native_rows = (
        bom_row_identities(
            table,
            configuration=configuration,
            component_identities=component_identities,
        )
        if component_identities is not None
        else None
    )
    identities = (
        _bom_identity_map(expected_components, identity_aliases)
        if native_rows is None
        else {}
    )
    row_keys = (
        {row: logical.strip().lower() for logical, row in native_rows.items()}
        if native_rows is not None
        else {}
    )
    header = [cell.strip().upper() for cell in contents[0]]
    part_column = header.index("PART NUMBER") if "PART NUMBER" in header else None
    if native_rows is not None:
        observed = {logical.strip().lower() for logical in native_rows}
    elif part_column is None:
        observed = {cell.strip().lower() for row in contents[1:] for cell in row}
    else:
        observed = {
            identities.get(
                row[part_column].strip().lower(), row[part_column].strip().lower()
            )
            for row in contents[1:]
        }
    missing = sorted(
        component
        for component in expected_components
        if component.strip().lower() not in observed
    )
    if missing:
        raise RuntimeError(
            f"{label} BOM table is missing components {missing}: {contents!r}"
        )
    if descriptions:
        if "DESCRIPTION" not in header or "PART NUMBER" not in header:
            raise RuntimeError(
                f"{label} BOM header carries no DESCRIPTION/PART NUMBER: {header!r}"
            )
        description_column = header.index("DESCRIPTION")
        # Regeneration must not have restored the template's property link.
        _require_unlinked_bom_column(
            table, description_column, label=label, stage="before authoring"
        )
        part_column = header.index("PART NUMBER")
        remaining = {key.strip().lower(): text for key, text in descriptions.items()}
        described = 0
        for row in range(1, rows):
            part = (
                str(
                    adapter._attempt(
                        lambda r=row: table.DisplayedText2(r, part_column, True)
                    )
                    or ""
                )
                .strip()
                .lower()
            )
            text = remaining.pop(row_keys.get(row, identities.get(part, part)), None)
            if text is None:
                continue
            if not table.IsCellTextEditable(row, description_column):
                raise RuntimeError(
                    f"{label} BOM description cell {row} is not editable"
                )
            _set_bom_cell_text(
                table,
                row,
                description_column,
                text,
                label=f"{label} BOM description",
                configuration=configuration,
            )
            described += 1
        if remaining:
            raise RuntimeError(
                f"{label} BOM descriptions not applied (no matching row): "
                f"{sorted(remaining)}"
            )
        if described != rows - 1:
            raise RuntimeError(
                f"{label} plain BOM DESCRIPTION column left "
                f"{rows - 1 - described} of {rows - 1} rows blank"
            )
        rebuild_drawing(adapter, label="insert_bom_table")
        _require_unlinked_bom_column(
            table, description_column, label=label, stage="after authoring"
        )
    final_rows = int(table.RowCount)
    final_columns = int(table.ColumnCount)
    final_grouping = int(
        adapter._get_attr_or_call(feature, "PartConfigurationGrouping") or 0
    )
    final_one_item = bool(adapter._get_attr_or_call(feature, "DisplayAsOneItem"))
    _telemetry.annotate(
        rows_after=final_rows,
        grouping_after=final_grouping,
        one_item_after=final_one_item,
    )
    if (final_rows, final_columns) != (rows, columns):
        raise RuntimeError(
            f"{label} BOM dimensions changed during finalization: "
            f"{rows}x{columns} -> {final_rows}x{final_columns}"
        )
    if final_grouping != grouping_value or final_one_item != (
        configuration_grouping == "same-part"
    ):
        raise RuntimeError(
            f"{label} BOM configuration grouping changed during finalization: "
            f"grouping={final_grouping}, one_item={final_one_item}"
        )
    if descriptions and native_rows is not None:
        final_native_rows = bom_row_identities(
            table,
            configuration=configuration,
            component_identities=component_identities,
        )
        if final_native_rows != native_rows:
            raise RuntimeError(
                f"{label} BOM native associations changed during finalization: "
                f"{native_rows!r} -> {final_native_rows!r}"
            )
    if part_number_property is not None:
        validate_bom_number_property(
            table,
            configuration=configuration,
            label=label,
            expected_rows=expected_rows,
        )
    _telemetry.success(
        f"{label} BOM table inserted: {rows - 1} items, {columns} columns"
    )
    return table


def _set_bom_cell_text(
    table: Any,
    row: int,
    column: int,
    text: str,
    *,
    label: str,
    configuration: str | None = None,
) -> None:
    """Write and verify one physical BOM cell."""
    table.SetText2(row, column, True, text)
    applied = str(table.DisplayedText2(row, column, True) or "")
    if applied != text:
        error = RuntimeError(f"{label} did not persist: {applied!r} != {text!r}")
        error.add_note(
            f"row {row} after write: "
            f"{_bom_cell_evidence(table, row, column, configuration)}"
        )
        raise error


def _unlink_bom_description_column(
    adapter: Any, table: Any, column: int, *, label: str
) -> None:
    """Stop DESCRIPTION cell writes from writing back into component models.

    Native PD runs 20261023T190254133Z and 20261023T192129678Z: SetText2 on any
    property-bound cell (even one rebound to a nonexistent property) writes the
    text into the part's active configuration, dirtying an open model the drawing
    does not save. Clear the binding in place, to the inserted-column signature
    ``(204, '', 0)`` (native run 20261023T203233011Z), so the drawing owns its
    text; inserting/deleting columns moves the latent Quantity.
    """
    annotation = _sw_type_info.early_bound_or_flag(
        table, "IBomTableAnnotation", "GetColumnCustomProperty", "SetColumnCustomProperty"
    )
    before = _require_all_visible_bom(table, label=label, stage="DESCRIPTION unlink")
    rows = int(table.RowCount)
    if before[column] != (204, False) or not str(
        annotation.GetColumnCustomProperty(column) or ""
    ):
        raise RuntimeError(f"{label} BOM DESCRIPTION column is not property-linked")
    result = annotation.SetColumnCustomProperty(column, "")
    if result is not True:
        raise RuntimeError(f"{label} BOM DESCRIPTION unlink failed: {result!r}")
    _require_unlinked_bom_column(table, column, label=label, stage="after unlink")
    if _bom_physical_columns(table, label=label) != before or int(table.RowCount) != rows:
        raise RuntimeError(f"{label} BOM structure changed unlinking DESCRIPTION")
    if not table.SetColumnTitle2(column, "DESCRIPTION", True):
        raise RuntimeError(f"{label} BOM DESCRIPTION header could not be set")
    rebuild_drawing(adapter, label="unlink_bom_description_column")
    _require_unlinked_bom_column(table, column, label=label, stage="after rebuild")
    header = str(table.DisplayedText2(0, column, True) or "").strip().upper()
    if header != "DESCRIPTION":
        raise RuntimeError(f"{label} BOM DESCRIPTION header reads {header!r}")


def _require_unlinked_bom_column(
    table: Any, column: int, *, label: str, stage: str
) -> None:
    """Read back a property-less user column: getter ``''``, type ``(204, '', 0)``."""
    annotation = _sw_type_info.early_bound_or_flag(
        table, "IBomTableAnnotation", "GetColumnCustomProperty"
    )
    bound = str(annotation.GetColumnCustomProperty(column) or "")
    kind, property_data, status = table.GetColumnType3(column, True)
    if bound or (kind, property_data or "", status) != (204, "", 0):
        raise RuntimeError(
            f"{label} BOM DESCRIPTION column still reads property {bound!r}/"
            f"{property_data!r} {stage}"
        )


def _bom_cell_evidence(
    table: Any, row: int, column: int, configuration: str | None
) -> str:
    """Bounded read-only evidence for a refused cell write; never replaces it."""
    evidence: dict[str, Any] = {}

    def read(key: str, call: Any) -> Any:
        try:
            evidence[key] = call()
        except Exception as error:  # Evidence only: keep the original refusal.
            evidence[key] = f"{type(error).__name__}: {str(error)[:160]}"
        return evidence[key]

    def collect() -> None:
        read("shown", lambda: table.DisplayedText2(row, column, True))
        read("raw", lambda: table.Text2(row, column, True))
        read("type", lambda: table.GetColumnType3(column, True))
        annotation = _sw_type_info.early_bound_or_flag(
            table, "IBomTableAnnotation", "GetColumnCustomProperty", "GetComponents2"
        )
        read("property", lambda: annotation.GetColumnCustomProperty(column))
        components = read(
            "components",
            lambda: tuple(annotation.GetComponents2(row, configuration or "") or ())[:1],
        )
        for component in components if isinstance(components, tuple) else ():
            component = _early_bound(component, "IComponent2")
            member = read("member", lambda: str(component.ReferencedConfiguration))
            model = read("model", component.GetModelDoc2)
            if model is None or isinstance(model, str):
                continue
            model = _early_bound(model, "IModelDoc2")
            read("path", lambda: str(model.GetPathName())[-48:])
            read("read_only", model.IsOpenedReadOnly)
            read("dirty", model.GetSaveFlag)
            read("prp_file", lambda: model.GetCustomInfoValue("", "Description"))
            names = read(
                "configurations", lambda: tuple(model.GetConfigurationNames() or ())[:6]
            )
            for name in names if isinstance(names, tuple) else ():
                read(
                    f"prp[{name}]",
                    lambda name=name: model.GetCustomInfoValue(name, "Description"),
                )
            native = read("config", lambda: model.GetConfigurationByName(member))
            if native is not None and not isinstance(native, str):
                native = _early_bound(native, "IConfiguration")
                read("bom_description", lambda: str(native.Description))
                read("use_bom_description", lambda: native.UseDescriptionInBOM)

    try:
        collect()
    except Exception as error:  # Evidence only.
        evidence["evidence_error"] = f"{type(error).__name__}: {str(error)[:160]}"
    for key in ("components", "model", "config"):
        evidence.pop(key, None)
    return repr(evidence)[:1200]

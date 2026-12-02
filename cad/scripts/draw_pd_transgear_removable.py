r"""Create the manufacturing drawing for the removable #25 sprocket (MHA-PD-09).

One sheet for the three configurations: the main views draw the saved T24,
and the property-linked SPROCKET DATA block lists what differs between T12,
T18 and T24 (the tooth count and the diameters it sets).  The face view
(``*Front``) carries the bore, the two drive-pin holes and their locations;
the edge view (``*Top``, third-angle above it) carries the plate thickness
and the outside diameter, whose dimensions lie in the revolve sketch's Top
plane.  The supplied outside diameter is reference-only, not a turning
operation.  T12 and T18 each get a labelled edge view of their configuration
carrying the same model dimension, read back at that configuration's value.
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    curate_dimensions,
    dimension_name,
    place_view,
    view_name,
)

from _check import check
from _com import _early_bound
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_dimension_import import (
    _INSERT_DIMS_MARKED,
    curate_view_dimensions,
    delete_unnamed_imports,
)
from _drawing_dimensions import assert_imported_precision
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _session import run_build
import _telemetry
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import drilled_limits, limits
from _sprocket_seat_geometry import PIN_CIRCLE_RADIUS, PLATE
import pd_transgear_removable_callouts as callouts
from pd_transgear_removable_spec import (
    BORE_DIA,
    BORE_DRILL,
    DEFAULT_CONFIG,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    PIN_HOLE_DIA,
    PIN_HOLE_DRILL,
    PIN_LOCATION_TOL,
    TEETH,
    UNIT,
    outside_dia,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_transgear_removable"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
SLDDRW = OUTPUTS.slddrw
PDF = OUTPUTS.pdf
PNG = OUTPUTS.png

# The T24 is Ø2.05 over the tips: 2:1 draws it 4.1 wide and the Ø.098 pin
# holes .2 wide, with room for the pin-location chain beside the face view.
SHEET_SCALE = (2.0, 1.0)
VIEW_SCALE = (2, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1]
FRONT_CENTER = (0.110, 0.150)
# Third-angle top view: the plate seen edge-on, 5.6 tall, above the face view.
TOP_CENTER = (FRONT_CENTER[0], 0.228)
ISO_CENTER = (0.335, 0.150)
GEAR_DATA_XY = (0.225, 0.262)
MANUFACTURING_NOTES_XY = (0.018, 0.060)

# Pin center dimensions run from the bore axis in one vertical chain right of
# the teeth, with each text placed outside its hole (+Y above, -Y below) to
# clear the other arrow tail. The 2X pin-hole callout sits further right to
# keep its 23-char mate row inside the left border.
_PIN_CHAIN_X = FRONT_CENTER[0] + 0.070
FRONT_KEEP = {
    "BoreDiaDim": (FRONT_CENTER[0] + 0.070, FRONT_CENTER[1] - 0.060),
    "PinPosDia": (FRONT_CENTER[0] - 0.065, FRONT_CENTER[1] + 0.060),
    "PinPosY": (_PIN_CHAIN_X, FRONT_CENTER[1] + 0.040),
    "PinNegY": (_PIN_CHAIN_X, FRONT_CENTER[1] - 0.021),
}
# Outside diameter sits above the edge view; thickness sits to its right.
_TOP_EDGE_Y = TOP_CENTER[1] + PLATE * _S / 2000.0
TOP_KEEP = {
    "BlankDia": (TOP_CENTER[0], _TOP_EDGE_Y + 0.010),
    "BlankWidth": (TOP_CENTER[0] + 0.065, _TOP_EDGE_Y),
}
# Callout rows (DRILL THRU, 2X, pin mates, plate band reason) are authored on
# the part dimensions and imported verbatim; editing text here would write back
# to the part file.

# Face and edge views show T24. Face label sits below, flush with its left tip;
# edge label sits left of its left tip to stay clear of the 2X pin-hole callout.
MAIN_VIEW_LABEL = DEFAULT_CONFIG
_T24_TIP_X = FRONT_CENTER[0] - outside_dia(TEETH[DEFAULT_CONFIG]) * _S / 2000.0
FRONT_LABEL_XY = (
    _T24_TIP_X,
    FRONT_CENTER[1] - outside_dia(TEETH[DEFAULT_CONFIG]) * _S / 2000.0 - 0.010,
)
TOP_LABEL_XY = (_T24_TIP_X - 0.014, TOP_CENTER[1] + 0.002)

# T12 and T18 differ from the T24 only in their teeth, so each is drawn once
# more as a small edge view of its own configuration, carrying its outside
# diameter.  At 1:1 they stack in the free band between the pin-location
# chain and the isometric view, under SPROCKET DATA.
CONFIGURATION_VIEW_SCALE = (1, 1)
_CONFIGURATION_S = CONFIGURATION_VIEW_SCALE[0] / CONFIGURATION_VIEW_SCALE[1]
CONFIGURATION_VIEW_CENTERS = {
    "T12": (0.2525, 0.185),
    "T18": (0.2525, 0.135),
}
# Above each view, its outside diameter; below it, its label.
CONFIGURATION_DIMENSION_RISE = 0.008
CONFIGURATION_LABEL_DROP = 0.010


def configuration_keep(configuration: str) -> dict[str, tuple[float, float]]:
    """The one dimension a configuration view keeps, and where it prints."""
    x, y = CONFIGURATION_VIEW_CENTERS[configuration]
    edge = y + PLATE * _CONFIGURATION_S / 2000.0
    return {"BlankDia": (x, edge + CONFIGURATION_DIMENSION_RISE)}


def configuration_label(configuration: str) -> str:
    numerator, denominator = CONFIGURATION_VIEW_SCALE
    return f"{configuration}  SCALE {numerator:g}:{denominator:g}"


def configuration_label_xy(configuration: str) -> tuple[float, float]:
    """Upper-left of the label: under the view, flush with its left tip."""
    x, y = CONFIGURATION_VIEW_CENTERS[configuration]
    half_width = outside_dia(TEETH[configuration]) * _CONFIGURATION_S / 2000.0
    edge = y - PLATE * _CONFIGURATION_S / 2000.0
    return (x - half_width, edge - CONFIGURATION_LABEL_DROP)


def _configure_views(adapter: Any, configuration: str, views: tuple[Any, ...]) -> None:
    """Point views at one source configuration and read every one back."""
    bound_views = tuple(_early_bound(view, "IView") for view in views)
    for view in bound_views:
        view.ReferencedConfiguration = configuration
    rebuild_drawing(adapter, label=f"{configuration} view configuration")
    for view in bound_views:
        observed = str(view.ReferencedConfiguration)
        if observed != configuration:
            raise RuntimeError(
                f"view configuration readback {observed!r} != {configuration!r}"
            )


def _curate_repeated_dimensions(
    adapter: Any,
    view: Any,
    *,
    keep: dict[str, tuple[float, float]],
    view_label: str,
) -> list[Any]:
    """Import a model dimension the T24 views already print, into ``view``.

    ``InsertModelAnnotations3``'s ``DuplicateDims`` means *eliminate*
    duplicates when true, which would refuse the outside diameter the T24
    edge view already carries; each configuration view must print it again
    (the ``draw_cone_gear`` package pattern), so this passes false and
    curates only the returned objects.
    """
    declared = set().union(*DRAWING_DIMENSIONS.values())
    unknown = sorted(set(keep) - declared)
    if unknown:
        raise RuntimeError(f"{view_label} keeps undeclared dimensions: {unknown}")
    drawing = _early_bound(adapter.currentModel, "IModelDoc2")
    ddoc = _early_bound(drawing, "IDrawingDoc")
    name = view_name(adapter, view)
    if not bool(ddoc.ActivateView(name)):
        raise RuntimeError(f"failed to activate drawing view {name!r}")
    drawing.ClearSelection2(True)
    extension = _early_bound(drawing.Extension, "IModelDocExtension")
    if not bool(
        extension.SelectByID2(
            name, "DRAWINGVIEW", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
        )
    ):
        raise RuntimeError(f"failed to select drawing view {name!r}")
    result = adapter._attempt(
        lambda: ddoc.InsertModelAnnotations3(
            0,  # swImportModelItemsFromEntireModel
            _INSERT_DIMS_MARKED,
            False,  # selected view only
            False,  # allow the dimension the T24 edge view already prints
            True,  # include dimensions on construction/hidden features
            False,
        ),
        default=None,
    )
    drawing.ClearSelection2(True)
    if not result or isinstance(result, str):
        raise RuntimeError(f"{view_label} imported no marked model dimensions")
    annotations = delete_unnamed_imports(adapter, list(result))
    names = {dimension_name(adapter, annotation) for annotation in annotations}
    delete = tuple(sorted(name for name in names if name and name not in keep))
    curated = curate_dimensions(
        adapter, annotations, delete=delete, reposition=dict(keep)
    )
    present = {dimension_name(adapter, annotation) for annotation in curated}
    missing = sorted(set(keep) - present)
    if missing:
        raise RuntimeError(
            f"{view_label} is missing model dimensions {missing}; "
            f"available={sorted(present)}"
        )
    return curate_dimensions(adapter, curated, reposition=dict(keep))


_SPECIFY_CONFIGURATION = 3  # swInConfigurationOpts_e.swSpecifyConfiguration


def _assert_outside_diameter(
    adapter: Any, annotations: list[Any], configuration: str
) -> None:
    """Prove a view prints THIS configuration's outside diameter natively.

    One model dimension carries all three diameters; each view reads the one
    of its referenced configuration, at the part's places and reference-only.
    """
    found = [a for a in annotations if dimension_name(adapter, a) == "BlankDia"]
    if len(found) != 1:
        raise RuntimeError(
            f"{configuration}: expected one BlankDia on its view, found {len(found)}"
        )
    display = _early_bound(
        _early_bound(found[0], "IAnnotation").GetSpecificAnnotation(),
        "IDisplayDimension",
    )
    places = int(display.GetPrimaryPrecision2())
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    prefix, suffix = str(display.GetText(1) or ""), str(display.GetText(2) or "")
    tolerance_type = int(_early_bound(dimension.Tolerance, "IDimensionTolerance").Type)
    if (prefix, suffix) != ("(<MOD-DIAM>", ")") or tolerance_type != 0:
        raise RuntimeError(
            f"{configuration}: BlankDia must be reference-only and unbanded; "
            f"prefix={prefix!r}, suffix={suffix!r}, tolerance type={tolerance_type}"
        )
    values = dimension.GetSystemValue3(_SPECIFY_CONFIGURATION, configuration)
    if not isinstance(values, (list, tuple)) or len(values) != 1:
        raise RuntimeError(
            f"{configuration}: BlankDia value readback returned {values!r}"
        )
    measured_mm = abs(float(values[0])) * 1000.0
    expected_mm = outside_dia(TEETH[configuration])
    expected_places = DRAWING_PRECISION_BY_NAME["BlankDia"]
    if abs(measured_mm - expected_mm) > 1e-4 or places != expected_places:
        raise RuntimeError(
            f"{configuration}: sheet BlankDia reads {measured_mm:g} mm at {places} "
            f"places, expected {expected_mm:g} mm at {expected_places}"
        )
    _telemetry.success(
        f"{configuration}: sheet outside diameter {measured_mm:.{places}f} mm"
    )


def _activate_view(adapter: Any, view: Any, *, label: str) -> None:
    """Make ``view`` the active view (a note lands in the active view)."""
    name = view_name(adapter, view)
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(name):
        raise RuntimeError(f"failed to activate the {label} view {name!r}")


def _label_view(
    adapter: Any, view: Any, text: str, xy: tuple[float, float], *, label: str
) -> Any:
    """Title a view with its configuration (and a configuration view's scale).

    A model view has no native label the API can show, so the label is a note
    inserted while the view is ACTIVE: the view owns it and moves with it.
    Read back: the view carries that label exactly once.  Returns the note's
    annotation for :func:`_assert_labels_in_place`.
    """
    _activate_view(adapter, view, label=label)
    note = add_note(adapter, text, *xy)
    if note is None:
        raise RuntimeError(f"failed to add the {label} view label")
    owned = [
        str(_early_bound(owned_note, "INote").GetText() or "")
        for owned_note in (_early_bound(view, "IView").GetNotes() or ())
    ]
    if owned.count(text) != 1:
        raise RuntimeError(f"{label} view label did not land in its view: {owned!r}")
    return _early_bound(_early_bound(note, "INote").GetAnnotation(), "IAnnotation")


@_telemetry.traced("drawing.pd_transgear_removable.view_labels")
def _assert_labels_in_place(
    labels: list[tuple[Any, tuple[float, float], str]],
) -> None:
    """Each label's upper-left corner sits at its ``xy`` on the settled sheet.

    ``add_note`` returns the note even when its placement failed and it sat at
    the default insertion spot, and a later rebuild may move a view's notes.
    """
    for annotation, xy, label in labels:
        position = tuple(float(value) for value in (annotation.GetPosition() or ()))
        if len(position) != 3 or math.dist(position[:2], xy) > 1e-6:
            raise RuntimeError(
                f"{label} view label sits at {position!r}, not at {xy!r}"
            )


@_telemetry.traced("drawing.pd_transgear_removable.callouts")
def _assert_dimension_callouts(adapter: Any, annotations: list[Any]) -> None:
    """Every imported dimension prints the callout rows its part authored.

    The pin mates and the plate's chain float print nowhere else on the
    sheet, so a lost row must fail the drawing.  One pass over the
    annotations reads each named dimension's identity once.
    """
    lanes = {lane: callouts.callouts_by_name(lane) for lane in callouts.CALLOUTS}
    wanted = set().union(*lanes.values())
    displays: dict[str, list[Any]] = {name: [] for name in wanted}
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name in displays:
            displays[name].append(
                _early_bound(
                    _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(),
                    "IDisplayDimension",
                )
            )
    counts = {name: len(found) for name, found in displays.items() if len(found) != 1}
    if counts:
        raise RuntimeError(f"callout dimensions not printed exactly once: {counts!r}")
    printed = {
        (lane, name): str(displays[name][0].GetText(lane) or "")
        for lane, rows in lanes.items()
        for name in rows
    }
    wrong = {
        key: text
        for key, text in printed.items()
        if callouts.callout_rows(text) != callouts.callout_rows(lanes[key[0]][key[1]])
    }
    if wrong:
        raise RuntimeError(f"imported callouts differ from the part's: {wrong!r}")


# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_pd_transgear_removable: axis +Z through the origin, the supplied
# plate z = 0..PLATE, the drive-pin holes on +/-Y, a tooth on +X).  The
# plate's two faces are the supplied faces (the hub's side faced flush with
# its plate); their corners bound the saved T24's tips, which no model
# surface spans.  The bore and both pin holes are drilled (the title
# block's DRILLED HOLES row), each pin centre stationed from the bore's axis
# at the printed .2756 +/-.0009.  The declarations print nothing.
_SELF = "draw_pd_transgear_removable"
_SEAT = "_sprocket_seat_geometry"
_TIP_RADIUS = outside_dia(TEETH[DEFAULT_CONFIG]) / 2.0
_TIP_CORNERS = [
    [x, y, 0.0]
    for x in (-_TIP_RADIUS, _TIP_RADIUS)
    for y in (-_TIP_RADIUS, _TIP_RADIUS)
]
_PIN_STATIONS = (("pin_hole_a", 1.0, "PinPosY"), ("pin_hole_b", -1.0, "PinNegY"))
part_metadata(
    model_sources=((_SEAT, "PLATE"), "BORE_DIA", "PIN_HOLE_DIA", (_SEAT, "PIN_CIRCLE_RADIUS")),
    precision_sources=("DRAWING_PRECISION_BY_NAME",),
)
requirement(
    "plate_back",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("__frame__",)),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
        "corners": (_TIP_CORNERS, ((_SELF, "_TIP_CORNERS"), "outside_dia", "DEFAULT_CONFIG")),
    },
)
requirement(
    "plate_front",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), PLATE),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": PLATE}, ((_SEAT, "PLATE"),)),
        "outward": ([0.0, 0.0, 1.0], ((_SEAT, "PLATE"),)),
        "corners": (
            [[x, y, PLATE] for x, y, _z in _TIP_CORNERS],
            ((_SELF, "_TIP_CORNERS"), (_SEAT, "PLATE")),
        ),
    },
)
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(BORE_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, PLATE], ((_SEAT, "PLATE"),)),
        "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
        "dia": (
            drilled_limits(BORE_DIA, DRAWING_PRECISION_BY_NAME["BoreDiaDim"], unit=UNIT),
            ("BORE_DIA", "DRAWING_PRECISION_BY_NAME", "UNIT"),
        ),
        "nominal_dia": (BORE_DIA, ("BORE_DIA",)),
        "thru": (True, ("BORE_DRILL",)),
        "process": ("drill", ("BORE_DRILL",)),
    },
    precision={"dia": DRAWING_PRECISION_BY_NAME["BoreDiaDim"]},
)
for _name, _sign, _station in _PIN_STATIONS:
    requirement(
        _name,
        kind="hole",
        faces=(CylinderFace(PIN_HOLE_DIA, contains_y_mm=_sign * PIN_CIRCLE_RADIUS),),
        requirements=("dia", "offset"),
        fields={
            "at": ([0.0, _sign * PIN_CIRCLE_RADIUS, PLATE], ((_SEAT, "PIN_CIRCLE_RADIUS"), (_SEAT, "PLATE"))),
            "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
            "dia": (
                drilled_limits(
                    PIN_HOLE_DIA, DRAWING_PRECISION_BY_NAME["PinPosDia"], unit=UNIT
                ),
                ("PIN_HOLE_DIA", "DRAWING_PRECISION_BY_NAME", "UNIT"),
            ),
            "nominal_dia": (PIN_HOLE_DIA, ("PIN_HOLE_DIA",)),
            "thru": (True, ("PIN_HOLE_DRILL",)),
            "process": ("drill", ("PIN_HOLE_DRILL",)),
            "offset": (
                limits(
                    PIN_CIRCLE_RADIUS,
                    DRAWING_PRECISION_BY_NAME[_station],
                    (PIN_LOCATION_TOL, -PIN_LOCATION_TOL),
                    unit=UNIT,
                ),
                ((_SEAT, "PIN_CIRCLE_RADIUS"), "PIN_LOCATION_TOL", "UNIT"),
            ),
            "offset_nominal": (PIN_CIRCLE_RADIUS, ((_SEAT, "PIN_CIRCLE_RADIUS"),)),
            "offset_from": ("bore", ((_SELF, "FRONT_KEEP"),)),
            "offset_axis": ("y", ("__frame__",)),
        },
        precision={
            "dia": DRAWING_PRECISION_BY_NAME["PinPosDia"],
            "offset": DRAWING_PRECISION_BY_NAME[_station],
        },
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open transgear-removable source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Gear Data",
            "Manufacturing Notes",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Gear Data",
            "Manufacturing Notes",
        ),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Removable Chain Sprocket Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "removable ANSI #25 sprocket; T12 / T18 / T24; McMaster blank reworked",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    top = place_view(adapter, str(SOURCE), "*Top", *TOP_CENTER, scale=VIEW_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    _configure_views(adapter, DEFAULT_CONFIG, (front, top, iso))
    configuration_views = {
        configuration: place_view(
            adapter, str(SOURCE), "*Top", *center, scale=CONFIGURATION_VIEW_SCALE
        )
        for configuration, center in CONFIGURATION_VIEW_CENTERS.items()
    }
    for configuration, view in configuration_views.items():
        _configure_views(adapter, configuration, (view,))
    for view in (front, top, iso, *configuration_views.values()):
        set_hidden_lines_removed(adapter, view)

    face = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="face",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    edge = curate_view_dimensions(
        adapter,
        top,
        keep=TOP_KEEP,
        view_label="edge",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # The part authors the supplied OD's reference parentheses; each view
    # only proves it imported them.
    _assert_outside_diameter(adapter, edge, DEFAULT_CONFIG)
    annotations = [*face, *edge]
    # The T24 edge view imports first, so its import keeps eliminating
    # duplicates; each configuration view then prints the same dimension again.
    labels: list[tuple[Any, tuple[float, float], str]] = []
    for configuration, view in configuration_views.items():
        curated = _curate_repeated_dimensions(
            adapter,
            view,
            keep=configuration_keep(configuration),
            view_label=f"{configuration} edge",
        )
        _assert_outside_diameter(adapter, curated, configuration)
        annotations += curated
        xy = configuration_label_xy(configuration)
        text = configuration_label(configuration)
        note = _label_view(adapter, view, text, xy, label=configuration)
        labels.append((note, xy, configuration))
    for view, xy, label in (
        (front, FRONT_LABEL_XY, "face"),
        (top, TOP_LABEL_XY, "edge"),
    ):
        note = _label_view(adapter, view, MAIN_VIEW_LABEL, xy, label=label)
        labels.append((note, xy, label))
    # Decimal places and bands are part-authored; the sheet proves they
    # survived import.  Parenthesized supplied ODs claim no general tolerance.
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to the sprocket face view")

    # The property-linked blocks land in the active view: the T24 edge view,
    # as before the configuration views and their labels were added.
    _activate_view(adapter, top, label="edge")
    add_property_linked_note(adapter, "Gear Data", *GEAR_DATA_XY, char_height=0.0025)
    add_property_linked_note(
        adapter, "Manufacturing Notes", *MANUFACTURING_NOTES_XY, char_height=0.0025
    )
    # Verify callout rows and labels after the final settling rebuild.
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Removable Chain Sprocket Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        settled_checks=(
            lambda: _assert_dimension_callouts(adapter, annotations),
            lambda: _assert_labels_in_place(labels),
        ),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

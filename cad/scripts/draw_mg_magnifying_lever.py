r"""Native quarter-inch lever sheet with an enlarged flat-thread-end detail.

The sheet prints decimal inch; the as-bought rod's diameter is its REF stock
fraction. The independent model detail imports its dimensions before its
circular crop, as on MHA-MG-04. Native diameters/lengths/limits remain
associative. The model retains UNC-2A metadata; drawing instances defer the
default class to the title. Only the free end domes; its native model
dimension prints as the spherical reference (SR.125).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array, null_callout
from solidworks_mcp.adapters.solidworks.drawing import add_note, dimension_name, place_view

from _check import check
from _com import _early_bound
from _drawing_common import DrawingOutputs, finalize_drawing, new_project_drawing, read_required_properties, rebuild_drawing, stamp_drawing_summary, view_name
from _drawing_dimension_import import curate_view_dimensions, import_cosmetic_threads
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_finish import add_surface_finish
from _drawing_hidden_sketches import curate_view_dimensions as curate_hidden_dimensions
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_sphere import SphereFace
from _part_properties import part_drawing_unit
from _printed_limits import limits
from _supplier_dimensions import supplier_reference_dimension
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from _transgear_zone_line import require_placed, sketch_lines
from mg_lever_thread_joint import INCOMPLETE_THREAD_MAX, LEVER_UNIT, PITCH, ROD_DIA, ROD_LENGTH, THREAD_LENGTH, THREAD_ROOT_X
from mg_magnifying_lever_spec import DRAWING_DIMENSIONS, DRAWING_PRECISION, LEAD_CALLOUT, PRINT_THREAD_CALLOUT, ROD_BORE_CLEARANCE, ROD_DIA_FRACTION_DENOMINATOR, SCREW_SEAT_CALLOUT, SURFACE_FINISHES, THREAD_CALLOUT

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["mg_magnifying_lever"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(slddrw=SPEC.outputs["slddrw"], pdf=SPEC.outputs["pdf"], png=SPEC.outputs["png"])
SLDDRW, PDF, PNG = OUTPUTS.slddrw, OUTPUTS.pdf, OUTPUTS.png
SHEET_SCALE = (1, 1)
FRONT_CENTER = (0.115, 0.120)
ISO_CENTER = (0.350, 0.105)
ISO_SCALE = (1, 2)
DETAIL_CENTER = (0.310, 0.190)
DETAIL_SCALE = (3, 1)
DETAIL_FOCUS = (0.156, 0.0, 0.0)
DETAIL_RADIUS_MM = 12.5
# Three callout rows wrap BRACKET below its mate ID, placed under the rod on
# the callout's native attachment side so the leader does not cross the part.
# ThreadLength (.71) sits just above the threaded end.
DETAIL_KEEP = {"ThreadLength": (0.323, 0.209), "IncompleteLength": (0.381, 0.165)}
# Keep diameter witnesses left of the finish symbol and the qualifier above the
# screw-seat note. DomeR (SR.125) is its text center, placed right of the radial
# leader bend (3.5 mm off text) and left of the diameter line so the arrow lands
# on the dome clear of the left border.
FRONT_KEEP = {"OverallLength": (0.115, 0.088), "RodDia": (0.055, 0.166), "DomeR": (0.0416, 0.130)}
DETAIL_THREAD_NOTE_XY = (0.2760, 0.172)
# ASME Y14.6 simplified external thread, sketched in the view: a thin
# thread-limit line across the major diameter where ThreadLength's root
# witness leaves the rod, and thin minor-diameter lines from it to the tip.
# The HLR cosmetic thread printed neither (minor lines lie behind the rod's
# near surface). Model mm, from the same constants that build the part.
THREAD_MINOR_R = (ROD_DIA - 1.299038 * PITCH) / 2.0  # ASME B1.1 basic minor
THREAD_LINES_MM = (
    ((THREAD_ROOT_X, -ROD_DIA / 2.0), (THREAD_ROOT_X, ROD_DIA / 2.0)),
    ((THREAD_ROOT_X, THREAD_MINOR_R), (ROD_LENGTH, THREAD_MINOR_R)),
    ((THREAD_ROOT_X, -THREAD_MINOR_R), (ROD_LENGTH, -THREAD_MINOR_R)),
)
CALLOUTS = {"IncompleteLength": LEAD_CALLOUT}


def _inch(mm: float) -> str:
    return f"{mm / 25.4:.3f}".replace("0.", ".", 1)


# The stock fraction's callout names its standard fit in the clamp, the
# clearance as REF (rule 4).
ROD_DIA_CALLOUT = (
    "ROD STOCK\n"
    f"SLIDING FIT IN MHA-MG-02 CLAMP (CLEARANCE {_inch(ROD_BORE_CLEARANCE[0])}"
    f"-{_inch(ROD_BORE_CLEARANCE[1])})"
)

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame (axis +X, free hemisphere apex datum at x = 0, flat threaded end at
# x = ROD_LENGTH). Stock is 1/4 brass (REF), 1/4-20 UNC thread spans the last
# .71 single-point cut from the flat end, and dome is reference (SR.125).
_P = DRAWING_PRECISION
_SELF = "draw_mg_magnifying_lever"
_JOINT = "mg_lever_thread_joint"
_DOME_R = ROD_DIA / 2.0
part_metadata(
    model_sources=(
        (_JOINT, "ROD_DIA"),
        (_JOINT, "ROD_LENGTH"),
        (_JOINT, "THREAD_LENGTH"),
    ),
    precision_sources=("DRAWING_PRECISION",),
)
requirement(
    "datum_end",
    kind="dome",
    faces=(SphereFace(ROD_DIA, (_DOME_R, 0.0, 0.0)),),
    requirements=("plane", "radius_ref", "height_ref"),
    fields={
        "plane": (
            {"frame": "model", "axis": "x", "value": 0.0},
            ((_JOINT, "ROD_LENGTH"),),
        ),
        "outward": ([-1.0, 0.0, 0.0], ((_JOINT, "ROD_LENGTH"),)),
        "radius_ref": (_DOME_R, ((_JOINT, "ROD_DIA"), (_SELF, "FRONT_KEEP"))),
        "height_ref": (_DOME_R, ((_JOINT, "ROD_DIA"),)),
    },
    precision={"radius_ref": _P["RodProfile"]["DomeR"]},
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), ROD_LENGTH),),
    requirements=("length",),
    fields={
        "plane": (
            {"frame": "model", "axis": "x", "value": ROD_LENGTH},
            ((_JOINT, "ROD_LENGTH"),),
        ),
        "outward": ([1.0, 0.0, 0.0], ((_JOINT, "ROD_LENGTH"),)),
        "length": (
            limits(ROD_LENGTH, _P["RodProfile"]["OverallLength"], unit=LEVER_UNIT),
            ((_JOINT, "ROD_LENGTH"), (_JOINT, "LEVER_UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "length_nominal": (ROD_LENGTH, ((_JOINT, "ROD_LENGTH"),)),
        "length_from": ("datum_end", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"length": _P["RodProfile"]["OverallLength"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(ROD_DIA, contains_x_mm=50.0),),
    requirements=("stock", "thread", "thread_length", "thread_incomplete_max"),
    fields={
        "axis": ([1.0, 0.0, 0.0], ((_JOINT, "ROD_DIA"),)),
        "at": ([0.0, 0.0, 0.0], ((_JOINT, "ROD_DIA"),)),
        "span": ([_DOME_R, ROD_LENGTH], ((_JOINT, "ROD_DIA"), (_JOINT, "ROD_LENGTH"))),
        "dia_ref": (ROD_DIA, ((_JOINT, "ROD_DIA"), "ROD_DIA_FRACTION_DENOMINATOR")),
        "stock": ("ROD STOCK", ((_SELF, "ROD_DIA_CALLOUT"),)),
        "callout": (
            ROD_DIA_CALLOUT,
            ((_SELF, "ROD_DIA_CALLOUT"), "ROD_BORE_CLEARANCE"),
        ),
        "thread": (THREAD_CALLOUT.split("\n")[0], ("THREAD_CALLOUT",)),
        "thread_length": (
            limits(THREAD_LENGTH, _P["ThreadExtent"]["ThreadLength"], unit=LEVER_UNIT),
            ((_JOINT, "THREAD_LENGTH"), (_JOINT, "LEVER_UNIT"), (_SELF, "DETAIL_KEEP")),
        ),
        "thread_length_nominal": (THREAD_LENGTH, ((_JOINT, "THREAD_LENGTH"),)),
        "thread_end": ("far_end", ((_SELF, "DETAIL_KEEP"),)),
        "thread_process": ("single_point", ((_JOINT, "INCOMPLETE_THREAD_MAX"),)),
        "thread_incomplete_max": (
            INCOMPLETE_THREAD_MAX,
            ((_JOINT, "INCOMPLETE_THREAD_MAX"), "SINGLE_LIMITS", "LEAD_CALLOUT"),
        ),
    },
    precision={
        "dia_ref": _P["RodProfile"]["RodDia"],
        "thread_length": _P["ThreadExtent"]["ThreadLength"],
        "thread_incomplete_max": _P["ThreadExtent"]["IncompleteLength"],
    },
)


def _rod_stock_reference(adapter: Any, annotations: list[Any]) -> None:
    """The as-bought rod's diameter prints as its REF stock fraction."""
    matches = [item for item in annotations if dimension_name(adapter, item) == "RodDia"]
    if len(matches) != 1:
        raise RuntimeError(f"expected one RodDia dimension, found {len(matches)}")
    display = _early_bound(_early_bound(matches[0], "IAnnotation").GetSpecificAnnotation(), "IDisplayDimension")
    supplier_reference_dimension(
        adapter, display, label="lever rod stock diameter", units="in",
        precision=DRAWING_PRECISION["RodProfile"]["RodDia"], expected_mm=ROD_DIA,
        presentation="diameter", fraction_denominator=ROD_DIA_FRACTION_DENOMINATOR,
        callout=ROD_DIA_CALLOUT,
    )


THREAD_LINE_STYLE = 0  # swLineStyles_e.swLineCONTINUOUS
THREAD_LINE_WEIGHT = 0  # swLineWeights_e.swLW_THIN


@_telemetry.traced("lever.thread_lines", label_param="label")
def _sketch_thread_lines(adapter: Any, view: Any, *, label: str) -> None:
    """Sketch THREAD_LINES_MM into ``view`` as thin continuous lines, read
    back after the rebuild (the shared view-sketch line core)."""
    sheet_ends = {
        name: tuple(
            model_point_in_view(adapter, view, (x / 1000.0, y / 1000.0, 0.0), label=f"{label} thread line")
            for x, y in line
        )
        for name, line in zip(("limit", "upper minor", "lower minor"), THREAD_LINES_MM, strict=True)
    }
    font = {"style": THREAD_LINE_STYLE, "width": THREAD_LINE_WEIGHT, "label": f"lever {label} thread line"}
    sketched = sketch_lines(adapter, view, sheet_ends, **font)
    rebuild_drawing(adapter, label=f"sketch lever {label} thread lines")
    require_placed(adapter, sketched, **font, stage="rebuilt")


def _activate(adapter: Any, view: Any) -> None:
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(view_name(adapter, view)):
        raise RuntimeError("could not activate lever drawing view")
    adapter.currentModel.ClearSelection2(True)


def _note(adapter: Any, view: Any, text: str, xy: tuple[float, float]) -> None:
    _activate(adapter, view)
    if add_note(adapter, text, *xy) is None:
        raise RuntimeError(f"could not add lever note {text!r}")
    texts = [" ".join(str(_early_bound(found, "INote").GetText() or "").split()) for found in (_early_bound(view, "IView").GetNotes() or ())]
    if texts.count(" ".join(text.split())) != 1:
        raise RuntimeError(f"lever note is not owned by its view: {text!r}")


def _circle(adapter: Any, view: Any, center: tuple[float, float], radius: float, *, mark: bool = False) -> None:
    _activate(adapter, view)
    sketch = _early_bound(_early_bound(view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (center, (center[0] + radius, center[1])):
        point = _early_bound(utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint")
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    previous = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        circle = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous
    if circle is None:
        raise RuntimeError("could not create lever detail circle")
    if mark:
        segment = _early_bound(circle, "ISketchSegment")
        segment.Color = 0
        if int(segment.Color) != 0:
            raise RuntimeError("lever detail mark is not black")
        adapter.currentModel.ClearSelection2(True)
    elif not _early_bound(circle, "ISketchSegment").Select4(False, null_callout()):
        raise RuntimeError("could not select the authored lever crop circle")


def _detail(adapter: Any) -> tuple[Any, list[Any]]:
    view = _early_bound(place_view(adapter, str(SOURCE), "*Front", *DETAIL_CENTER, scale=DETAIL_SCALE), "IView")
    if tuple(float(value) for value in view.ScaleRatio) != DETAIL_SCALE:
        raise RuntimeError("lever thread detail lost its native scale")
    focus = model_point_in_view(adapter, view, DETAIL_FOCUS, label="lever thread focus")
    position = tuple(float(value) for value in view.Position)
    if not view.SetViewPosition(double_array([position[i] + DETAIL_CENTER[i] - focus[i] for i in range(2)]), False):
        raise RuntimeError("could not position lever thread detail")
    rebuild_drawing(adapter, label="position lever thread detail")
    if math.dist(model_point_in_view(adapter, view, DETAIL_FOCUS, label="positioned lever focus"), DETAIL_CENTER) > 0.00005:
        raise RuntimeError("lever thread detail focus shifted")
    set_hidden_lines_removed(adapter, view)
    annotations = curate_hidden_dimensions(adapter, view, keep=DETAIL_KEEP, view_label="lever thread-end detail", dimensions_by_feature=DRAWING_DIMENSIONS)
    _circle(adapter, view, DETAIL_CENTER, DETAIL_RADIUS_MM * DETAIL_SCALE[0] / 1000.0)
    status = int(view.Crop2(False, False, 1))
    adapter.currentModel.ClearSelection2(True)
    rebuild_drawing(adapter, label="crop lever thread detail")
    view.UpdateViewDisplayGeometry()
    if status != 1 or not bool(view.IsCropped()) or bool(view.CropViewJaggedOutline) or bool(view.CropViewNoOutline):
        raise RuntimeError(f"lever thread detail crop failed: {status}")
    fence = tuple(float(value) for value in view.GetDetailCircleInfo2())
    if len(fence) < 17 or not all(math.isfinite(value) for value in fence) or fence[0] != 1:
        raise RuntimeError(f"lever thread detail has an invalid native crop fence: {fence!r}")
    centre = fence[2:4]
    radius = math.dist(centre, fence[5:7])
    if (
        fence[11] != 3  # swLF_DETAIL
        or math.dist(centre, DETAIL_CENTER) > 0.00005
        or abs(radius - DETAIL_RADIUS_MM * DETAIL_SCALE[0] / 1000.0) > 0.00005
    ):
        raise RuntimeError(f"lever thread detail native crop fence moved: {fence!r}")
    names = {dimension_name(adapter, _early_bound(annotation, "IAnnotation")) for annotation in (view.GetAnnotations() or ())}
    if not set(DETAIL_KEEP) <= names:
        raise RuntimeError(f"lever thread detail crop lost dimensions: {set(DETAIL_KEEP) - names}")
    return view, annotations


_HIDDEN_THREAD_CALLOUT_LAYER = "COSMETIC-THREAD-CALLOUTS-HIDDEN"


def _ensure_hidden_thread_callout_layer(adapter: Any) -> str:
    """Create (or reuse) a non-visible, non-printable layer that persists across reopen."""
    draw = _early_bound(adapter.currentModel, "IModelDoc2")
    manager = _early_bound(draw.GetLayerManager(), "ILayerMgr")
    layer = manager.GetLayer(_HIDDEN_THREAD_CALLOUT_LAYER)
    if layer is None:
        if (
            int(
                manager.AddLayer(
                    _HIDDEN_THREAD_CALLOUT_LAYER,
                    "hidden duplicate cosmetic thread callouts",
                    0,
                    0,
                    0,
                )
            )
            != 1
        ):
            raise RuntimeError("failed to add hidden cosmetic-thread callout layer")
        layer = manager.GetLayer(_HIDDEN_THREAD_CALLOUT_LAYER)
    layer = _early_bound(layer, "ILayer")
    layer.Visible = False
    if bool(layer.Visible) or bool(layer.Printable):
        raise RuntimeError("hidden cosmetic-thread callout layer did not remain hidden")
    return _HIDDEN_THREAD_CALLOUT_LAYER


def _print_native_thread_callout(adapter: Any, view: Any) -> Any:
    """Verify ICThread's drawing INote arrived with the saved part's print text."""
    native = _early_bound(view, "IView")
    count = int(native.GetCThreadCount())
    thread = _early_bound(native.GetFirstCThread(), "ICThread")
    if count != 1 or thread is None or thread.GetNext() is not None:
        raise RuntimeError(f"lever Detail A needs one native cosmetic-thread seed, reported {count}")
    note = _early_bound(thread.ThreadCallout, "INote")
    if note is None:
        # Importing a cosmetic-thread instance need not insert its drawing
        # callout. Use the same native selection/creation path as the clamping
        # hardware sheet, never a detached replacement INote.
        thread_annotation = _early_bound(thread.GetAnnotation(), "IAnnotation")
        if thread_annotation is None or int(adapter.swApp.IsSame(thread_annotation, thread_annotation)) != 1:
            raise RuntimeError("lever Detail A cosmetic-thread annotation identity is unavailable")
        _activate(adapter, native)
        draw = _early_bound(adapter.currentModel, "IModelDoc2")
        drawing = _early_bound(draw, "IDrawingDoc")
        manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
        creation = {"callout_before": False, "requested": False}
        try:
            selected = thread_annotation.Select2(False, 0)
            selected_count = int(manager.GetSelectedObjectCount2(-1))
            kind = int(manager.GetSelectedObjectType3(1, -1)) if selected_count else 0
            picked = manager.GetSelectedObject6(1, -1) if selected_count else None
            picked_annotation = (
                _early_bound(_early_bound(picked, "ICThread").GetAnnotation(), "IAnnotation")
                if selected_count == 1 and kind == 39 and picked is not None else None
            )
            same = picked_annotation is not None and int(adapter.swApp.IsSame(picked_annotation, thread_annotation)) == 1
            creation.update(selection_count=selected_count, selection_type=kind, same_thread=same)
            if selected is not True or selected_count != 1 or kind != 39 or not same:  # swSelCTHREADS
                raise RuntimeError(f"lever Detail A cannot select its native cosmetic thread: {creation!r}")
            creation["requested"] = True
            _telemetry.info(f"lever native thread callout creation: {json.dumps(creation, sort_keys=True)}")
            drawing.InsertThreadCallout()  # VT_VOID; prove creation on the same ICThread below.
        finally:
            draw.ClearSelection2(True)
        rebuild_drawing(adapter, label="create native lever thread callout")
        native.UpdateViewDisplayGeometry()
        fresh = _early_bound(native.GetFirstCThread(), "ICThread")
        if (
            int(native.GetCThreadCount()) != 1 or fresh is None or fresh.GetNext() is not None
            or int(adapter.swApp.IsSame(_early_bound(fresh.GetAnnotation(), "IAnnotation"), thread_annotation)) != 1
        ):
            raise RuntimeError("lever Detail A cosmetic thread lost identity after callout insertion")
        thread = fresh
        note = _early_bound(thread.ThreadCallout, "INote")
        creation["callout_after"] = note is not None
        _telemetry.info(f"lever native thread callout creation: {json.dumps(creation, sort_keys=True)}")
    if note is None:
        raise RuntimeError("lever Detail A cosmetic thread has no native drawing callout note")
    # SolidWorks refreshes ICThread.ThreadCallout from the part's cosmetic
    # thread on reopen/EditRebuild3 (#4558), so Detail A must arrive already
    # carrying PRINT_THREAD_CALLOUT rather than overriding it via INote.SetText.
    original = str(note.GetText() or "")
    if original.replace("\r\n", "\n") != PRINT_THREAD_CALLOUT:
        raise RuntimeError(
            f"unexpected native lever thread callout: {original!r}; "
            f"expected saved part callout {PRINT_THREAD_CALLOUT!r}"
        )
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    owner = annotation.Owner
    owner_type = int(annotation.OwnerType)
    if owner_type not in (0, 1) or owner is None:  # swAnnotationOwner_DrawingView/Sheet
        raise RuntimeError("native lever thread callout is not owned by a drawing view or sheet")
    entities = tuple(annotation.GetAttachedEntities3() or ())
    entity_types = tuple(annotation.GetAttachedEntityTypes() or ())
    entity_count = int(annotation.GetAttachedEntityCount3())
    dangling = bool(annotation.IsDangling())
    if len(entities) != entity_count or len(entity_types) != entity_count:
        raise RuntimeError("native lever thread callout attachment census is incomplete")
    app = adapter.swApp
    for label, obj in (
        ("callout", note), ("owner", owner),
        *(("attachment", entity) for entity in entities),
    ):
        if int(app.IsSame(obj, obj)) != 1:
            raise RuntimeError(f"native lever {label} identity comparison unsupported")
    if owner_type == 0 and int(app.IsSame(owner, native)) != 1:
        raise RuntimeError("native lever thread callout belongs to another drawing view")
    if dangling:
        raise RuntimeError("native lever thread callout is dangling")
    return annotation


def _hide_other_thread_callouts(adapter: Any, view: Any) -> None:
    """Keep the native thread ink, with its one controlling callout in Detail A.

    Place non-controlling ICThread callout notes onto a hidden, non-printable
    layer instead of relying on IAnnotation.Visible alone, which SolidWorks
    resets when reopening and rebuilding the drawing (#4558).
    """
    native = _early_bound(view, "IView")
    count = int(native.GetCThreadCount())
    if count not in (0, 1):
        raise RuntimeError(f"lever noncontrolling thread inventory differs: {count}")
    hidden_layer = _ensure_hidden_thread_callout_layer(adapter)
    thread = native.GetFirstCThread()
    hidden_notes = 0
    for _index in range(count):
        if thread is None:
            raise RuntimeError("lever noncontrolling thread inventory is incomplete")
        thread = _early_bound(thread, "ICThread")
        note = _early_bound(thread.ThreadCallout, "INote")
        if note is not None:
            annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
            owner = annotation.Owner
            owner_type = annotation.OwnerType
            if (
                type(owner_type) is not int or owner_type not in (0, 1) or owner is None
                or (owner_type == 0 and adapter.swApp.IsSame(owner, native) != 1)
            ):
                raise RuntimeError("duplicate lever callout is not drawing-local")
            annotation.Layer = hidden_layer
            if str(annotation.Layer or "") != hidden_layer:
                raise RuntimeError("could not move duplicate lever thread callout to hidden layer")
            annotation.Visible = 3  # swAnnotationHidden; drawing-local only
            if annotation.Visible != 3:
                raise RuntimeError("could not hide duplicate lever thread callout")
            hidden_notes += 1
        thread = thread.GetNext()
    if thread is not None:
        raise RuntimeError("lever noncontrolling thread inventory exceeds its count")
    _telemetry.info(
        f"lever _hide_other_thread_callouts view={view_name(adapter, native)!r}: "
        f"cthreads={count}, hidden_notes={hidden_notes}"
    )



def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)
    check("open quarter-inch lever source", adapter.open_model(str(SOURCE)))
    read_required_properties(adapter.currentModel, ("Number", "Revision", "Title", "Material Specification", "Finish", "Quantity", "Iso View Note"), required=("Number", "Material Specification", "Finish", "Quantity", "Iso View Note"))
    drawing, _sheet = new_project_drawing(adapter, property_view=PART_STEM, scale=SHEET_SCALE, layout=SPEC.layout, unit=part_drawing_unit("mg-magnifying-lever"))
    stamp_drawing_summary(adapter, drawing, {0: "Magnifying Lever Rod Manufacturing Drawing", 1: "Harmonic Analyzer hobby-machinist book drawing", 2: "Harmonic Analyzer Project", 3: "quarter-inch brass lever; flat UNC-2A end; external thread runout", 4: "Generated from the project-owned ASME B drawing standard"})
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=SHEET_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    for view in (front, iso):
        set_hidden_lines_removed(adapter, view)
    # Import the small details first: the same RodProfile owns the full view.
    detail, detailed = _detail(adapter)
    full = curate_view_dimensions(adapter, front, keep=FRONT_KEEP, view_label="lever full length", dimensions_by_feature=DRAWING_DIMENSIONS)
    annotations = [*detailed, *full]
    assert_imported_precision(adapter, annotations, {name: places for names in DRAWING_PRECISION.values() for name, places in names.items()})
    set_dimension_callouts(adapter, annotations, CALLOUTS)
    _rod_stock_reference(adapter, annotations)
    seeds, instances = import_cosmetic_threads(adapter, detail)
    if (seeds, instances) != (1, 1):
        raise RuntimeError(f"lever thread detail needs one native external thread: {(seeds, instances)}")
    thread_note = _print_native_thread_callout(adapter, detail)
    if not thread_note.SetPosition2(*DETAIL_THREAD_NOTE_XY, 0.0):
        raise RuntimeError("could not position the native lever thread-detail callout")
    position = tuple(float(value) for value in thread_note.GetPosition())
    if len(position) != 3 or not all(math.isfinite(value) for value in position) or math.dist(position[:2], DETAIL_THREAD_NOTE_XY) > 0.00005:
        raise RuntimeError("native lever thread-detail callout moved")
    thread_note.Visible = 1  # swAnnotationVisible
    if thread_note.Visible != 1:
        raise RuntimeError("native lever thread-detail callout is not visible")
    _sketch_thread_lines(adapter, detail, label="Detail A")
    _sketch_thread_lines(adapter, front, label="front")
    seat_pick = model_point_in_view(adapter, front, (0.040, ROD_DIA / 4000.0, 0.0), label="whole-body screw seat finish")
    # Clear of the diameter callout's last row, so it does not read as a third.
    symbol = (seat_pick[0] - 0.010, FRONT_CENTER[1] + 0.0175)
    add_surface_finish(adapter, front, edge_xy=seat_pick, entity_type="FACE", symbol_xy=symbol, leader_attach_xy=seat_pick, control=surface_finish_by_key(SURFACE_FINISHES, "clamp_screw_seat"), label="lever clamp screw seat finish", char_height=0.0025)
    _note(adapter, front, SCREW_SEAT_CALLOUT, (symbol[0] - 0.0025, symbol[1] + 0.013))
    focus = model_point_in_view(adapter, front, DETAIL_FOCUS, label="parent thread-detail mark")
    _circle(adapter, front, focus, DETAIL_RADIUS_MM / 1000.0, mark=True)
    _note(adapter, front, "A", (focus[0] + 0.016, focus[1] + 0.016))
    _note(adapter, detail, "DETAIL A  SCALE 3:1", (0.277, 0.142))
    add_property_linked_note(adapter, "Iso View Note", 0.320, 0.071)
    seeds, instances = import_cosmetic_threads(adapter, iso)
    if (seeds, instances) != (1, 1):
        raise RuntimeError(f"lever isometric external thread missing: {(seeds, instances)}")
    for view in (front, iso):
        _hide_other_thread_callouts(adapter, view)
    if (
        thread_note.Visible != 1
        or str(thread_note.Layer or "") == _HIDDEN_THREAD_CALLOUT_LAYER
    ):
        raise RuntimeError("hiding other lever callouts hid the native detail authority")
    return finalize_drawing(adapter, OUTPUTS, pdf_title="Magnifying Lever Rod Manufacturing Drawing", scale=SHEET_SCALE, layout=SPEC.layout)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    parser.parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

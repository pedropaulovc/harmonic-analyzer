r"""Create the altered-item drawing for the MHA-DT-VN-61 cone pivot post mount screw.

MSC 40923906 is bought as 4 in stock and cut to length (ASME Y14.24 tier 3,
#2886): a Front view carrying the cut length -- the part's hidden
reference-sketch dimension, imported at its model-owned places -- and an
isometric, both 1:1. The Front lies on a horizontal axis, head left, as the
screw sits in the lathe (drawing-guidelines.md rule 11). No single length
suits every in-band post and plate (dt_vn_post_mount_screw_spec's U27 check),
so the length prints as a REFERENCE at CUT_LENGTH_MM, with no band and
'SEE NOTE 1' beneath it (rule 7): note 1 (CUT_LENGTH_NOTE) gives the cut end's
acceptance, flush to the spec band's allowance short of the MHA-DT-20
underside, and the engagement minimum as a plain fact (rule 20). The cut
end's break is the title block's general edge break; the sheet carries no
part-local break limit (Main's ruling on the run-7 sheet). The head's
under-head edge carries HEAD UNDERSIDE EDGE .006-.010 X 45° on a leader to
the chamfer's circle on the under-head face (owner ruling 2026-11-29
(Pedro), DT-05 counterbores option C; the band's .010 is the title block's
chamfer cap, printed by ruling Q10, auto-selected after timeout 2026-12-01,
owner may reverse; delegated ruling 2026-12-01, no precedent, owner review
#2144). The other note says the undimensioned purchased geometry is
reference; the stock rows name what it is made from.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_vn_post_mount_screw.py dt-vn-post-mount-screw
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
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
    stamp_drawing_summary,
)
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
import _drawing_hidden_sketches as hidden_sketches
from _drawing_leader_notes import add_attached_note
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gear_drawing_entities import visible_circle_edge
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _msc_40923906 import FILLISTER_SIZE, SUPPLIER_HEAD_OD, SUPPLIER_THREAD
from _part_properties import part_drawing_unit
from _drawing_view_display import set_hidden_lines_removed
from _purchased_fastener_drawing import _literal_note
from _session import run_build
import _telemetry
from dt_vn_post_mount_screw_notes import (
    CUT_LENGTH_CALLOUT as CUT_LENGTH_CALLOUT,
    CUT_LENGTH_NOTE as CUT_LENGTH_NOTE,
    CUT_LENGTH_NOTE_NUMBER as CUT_LENGTH_NOTE_NUMBER,
    DRAWING_NOTES as DRAWING_NOTES,
    SUPPLIED_STOCK_NOTE as SUPPLIED_STOCK_NOTE,
)
from dt_vn_post_mount_screw_spec import (
    CUT_LENGTH_DIMENSION,
    CUT_LENGTH_MM,
    CUT_LENGTH_SKETCH,
    DRAWING_PRECISION_BY_NAME,
    FRONT_VIEW_DIMENSIONS,
    HEAD_EDGE_CHAMFER,
    HEAD_EDGE_CHAMFER_CALLOUT,
    HEAD_EDGE_CHAMFER_LIMITS,
    HEAD_EDGE_CHAMFER_PLACES,
    SKU,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_vn_post_mount_screw"]
PART_STEM = SPEC.artifact_stem
SOURCE = SPEC.source
OUTPUTS = DrawingOutputs(**SPEC.outputs)
TITLE = "Cone Pivot Post Mount Screw — Altered Item Drawing"
DRAWING_SUMMARY = {
    0: TITLE,
    1: "Cut length and head edge chamfer of purchased screw stock",
    2: "Harmonic Analyzer Project",
    3: f"MHA-DT-VN-61; MSC Industrial Supply {SKU}",
    4: "Native dimension-driven cut length",
}

SHEET_SCALE = (1.0, 1.0)
# The screw lies head left in the turned Front (_lay_front_head_left): the
# under-head face (model y 0) and the cut end (model y -CUT_LENGTH_MM) sit
# on one horizontal line whose midpoint is FRONT_AXIS_MID; the head reaches
# ~6 mm further left.
FRONT_CENTER = (0.115, 0.190)
FRONT_AXIS_MID = (0.118, 0.190)
ISO_CENTER = (0.270, 0.185)
# The cut length reads below the shank, its text under the span's midpoint,
# its one word line beneath it, between its own extension lines.
FRONT_KEEP = {
    CUT_LENGTH_DIMENSION: (FRONT_AXIS_MID[0], FRONT_AXIS_MID[1] - 0.024),
}
DIMENSION_CALLOUTS = {CUT_LENGTH_DIMENSION: CUT_LENGTH_CALLOUT}

FRONT_PRECISION = {
    CUT_LENGTH_DIMENSION: DRAWING_PRECISION_BY_NAME[CUT_LENGTH_DIMENSION]
}
# Below the Front's cut-length callout, above the stock rows: note 1 first,
# then the general reference note.
CUT_LENGTH_NOTE_XY = (0.016, 0.122)
NOTES_XY = (0.016, 0.098)
STOCK_ROWS = (
    ("Supplier", 0.016, 0.060),
    ("Supplier SKUs", 0.080, 0.060),
    ("Stock Name", 0.016, 0.049),
)
# Third row of the lower-left purchased-part block: nominal thread and
# as-supplied stock length as REF, on the same 11 mm pitch as STOCK_ROWS.
STOCK_SPEC_XY = (0.016, 0.038)
# The turned Front's axis must read horizontal to within AXIS_TOL_M, and its
# midpoint land within MID_TOL_M of FRONT_AXIS_MID, in sheet metres.
AXIS_TOL_M = 1e-6
MID_TOL_M = 0.00005
# The head's under-head edge (rule 7: a short requirement written at its
# leader; rule 1: no detail view for a plain chamfer).  The leader lands on
# the chamfer's inner circle where it meets the under-head face, the edge the
# 1:1 Front shows edge-on as the under-head line, HEAD_EDGE_LANDING_INSET_MM
# in from its upper end (the model's chamfer is the band's .006).  The note
# stands up-right of the landing, over open sheet above the shank and left of
# the isometric, so its leader leaves the note's start down-left, clear of
# its letters (farm machinist review: up-left, the leader struck the 'H').
_HEAD_DIA = FILLISTER_SIZE[3]
_HEAD_H = FILLISTER_SIZE[2]
HEAD_EDGE_INNER_DIA_MM = _HEAD_DIA - 2.0 * HEAD_EDGE_CHAMFER
HEAD_EDGE_LANDING_INSET_MM = 0.3
HEAD_EDGE_NOTE_XY = (0.085, 0.228)


def _head_edge_note(adapter: Any, front: Any) -> Any:
    """HEAD_EDGE_CHAMFER_CALLOUT on one leader to the chamfer's inner circle."""
    reach_m = (HEAD_EDGE_INNER_DIA_MM / 2.0 - HEAD_EDGE_LANDING_INSET_MM) / 1000.0
    landing = max(
        model_points_in_view(
            adapter,
            front,
            ((reach_m, 0.0, 0.0), (-reach_m, 0.0, 0.0)),
            label="head underside edge landing",
        ),
        key=lambda point: point[1],
    )
    return add_attached_note(
        adapter,
        front,
        text=HEAD_EDGE_CHAMFER_CALLOUT,
        entity=visible_circle_edge(adapter, front, HEAD_EDGE_INNER_DIA_MM),
        note_xy=HEAD_EDGE_NOTE_XY,
        label="head underside edge",
        leader_attach_xy=landing,
    )


# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_dt_vn_post_mount_screw: axis +Y, head up, the under-head face at
# y = 0, the cut end at y = -CUT_LENGTH_MM).  The head is the bought one, its
# size MSC's (reference, least Ø.389 as supplied): the one shop feature on it
# is the under-head edge's chamfer, HEAD_EDGE_NOTE_XY's leader note, which
# rides on the head as the sizes of a feature do.  The cut end is cut to fit
# at MHA-DT-00 (note 1), its plane the modelled reference length.  The
# declarations print nothing.
_SELF = "draw_dt_vn_post_mount_screw"
_NOTES = "dt_vn_post_mount_screw_notes"
_MSC = "_msc_40923906"
part_metadata(
    model_sources=("CUT_LENGTH_MM", (_MSC, "FILLISTER_SIZE")),
    precision_sources=("HEAD_EDGE_CHAMFER_PLACES", "HEAD_EDGE_CHAMFER_CALLOUT"),
)
requirement(
    "cut_end",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), CUT_LENGTH_MM),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": -CUT_LENGTH_MM},
            ("CUT_LENGTH_MM", (_NOTES, "CUT_LENGTH_NOTE")),
        ),
        "outward": ([0.0, -1.0, 0.0], ("CUT_LENGTH_MM",)),
        "thread": (
            SUPPLIER_THREAD,
            ((_MSC, "SUPPLIER_THREAD"), (_NOTES, "SUPPLIED_STOCK_NOTE")),
        ),
        "stock": (SKU, ("SKU",)),
    },
)
requirement(
    "head",
    kind="outside_cylinder",
    faces=(CylinderFace(_HEAD_DIA),),
    requirements=("dia_ref", "chamfer"),
    fields={
        "at": ([0.0, 0.0, 0.0], ((_MSC, "FILLISTER_SIZE"),)),
        "axis": ([0.0, 1.0, 0.0], ((_MSC, "FILLISTER_SIZE"),)),
        "dia_ref": (_HEAD_DIA, ((_MSC, "FILLISTER_SIZE"),)),
        "dia_ref_min": (
            SUPPLIER_HEAD_OD.lower_in * 25.4,
            ((_MSC, "SUPPLIER_HEAD_OD"),),
        ),
        "length_nominal": (_HEAD_H, ((_MSC, "FILLISTER_SIZE"),)),
        "chamfer": (
            list(HEAD_EDGE_CHAMFER_LIMITS),
            ("HEAD_EDGE_CHAMFER_LIMITS", (_SELF, "HEAD_EDGE_NOTE_XY")),
        ),
        "chamfer_nominal": (HEAD_EDGE_CHAMFER, ("HEAD_EDGE_CHAMFER",)),
        "chamfer_callout": (
            HEAD_EDGE_CHAMFER_CALLOUT,
            ("HEAD_EDGE_CHAMFER_CALLOUT", (_SELF, "HEAD_EDGE_NOTE_XY")),
        ),
    },
    precision={"chamfer": HEAD_EDGE_CHAMFER_PLACES},
)


def activate_front_for_notes(adapter: Any, front: Any) -> None:
    """Make the Front the active view before the property-linked notes: a
    note lands in the ACTIVE view."""
    name = view_name(adapter, front)
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    if not ddoc.ActivateView(name):
        raise RuntimeError(f"failed to activate the Front view {name!r} for the notes")


def _lay_front_head_left(adapter: Any, front: Any) -> None:
    """Turn the finished Front so the screw lies on a horizontal axis, head
    left, as it reads in the lathe (rule 11). The turn is measured from the
    projected axis, under-head face to cut end, not assumed; then the axis
    midpoint is set on FRONT_AXIS_MID.
    """
    view = _early_bound(front, "IView")
    axis = ((0.0, 0.0, 0.0), (0.0, -CUT_LENGTH_MM / 1000.0, 0.0))
    label = "finished Front axis"
    head, tip = model_points_in_view(adapter, view, axis, label=label)
    view.Angle = float(view.Angle) - math.atan2(tip[1] - head[1], tip[0] - head[0])
    if not adapter.currentModel.EditRebuild3():
        raise RuntimeError("cannot rebuild the turned finished Front")
    view.UpdateViewDisplayGeometry()
    head, tip = model_points_in_view(adapter, view, axis, label=label)
    position = tuple(float(value) for value in view.Position)
    if not view.SetViewPosition(
        double_array(
            [
                position[index]
                + FRONT_AXIS_MID[index]
                - (head[index] + tip[index]) / 2.0
                for index in range(2)
            ]
        ),
        False,
    ):
        raise RuntimeError("cannot position the turned finished Front")
    if not adapter.currentModel.EditRebuild3():
        raise RuntimeError("cannot rebuild the positioned finished Front")
    view.UpdateViewDisplayGeometry()
    head, tip = model_points_in_view(adapter, view, axis, label=label)
    _telemetry.info(
        f"{label}: head_m={head!r} tip_m={tip!r} angle={float(view.Angle)!r}"
    )
    if (
        abs(tip[0] - head[0] - CUT_LENGTH_MM / 1000.0) > AXIS_TOL_M
        or abs(tip[1] - head[1]) > AXIS_TOL_M
        or math.dist(
            ((head[0] + tip[0]) / 2.0, (head[1] + tip[1]) / 2.0), FRONT_AXIS_MID
        )
        > MID_TOL_M
    ):
        raise RuntimeError(
            f"finished Front is not head-left on its axis: {head!r} -> {tip!r}"
        )


def _view_dimension_names(adapter: Any, view: Any) -> list[str]:
    return [
        dimension_name(adapter, _early_bound(item, "IAnnotation"))
        for item in (_early_bound(view, "IView").GetAnnotations() or ())
    ]


def _reference_cut_length(adapter: Any, annotations: list[Any]) -> None:
    """Re-read the imported cut length, then mark it reference.

    It must be the model's nominal and carry NO band (swTolNONE): a band
    would promise a fixed length the post and plate bands cannot honour.
    """
    for annotation in annotations:
        if dimension_name(adapter, annotation) != CUT_LENGTH_DIMENSION:
            continue
        display = _early_bound(
            _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(),
            "IDisplayDimension",
        )
        dimension = _early_bound(display.GetDimension2(0), "IDimension")
        if abs(float(dimension.SystemValue) - CUT_LENGTH_MM / 1000.0) > 1e-9:
            raise RuntimeError(
                f"cut length {float(dimension.SystemValue)!r} m is not the "
                f"modelled {CUT_LENGTH_MM} mm"
            )
        tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
        if int(tolerance.Type) != 0:  # swTolNONE
            raise RuntimeError("cut length carries a band; it must be reference")
        set_reference_dimension(adapter, annotation, label="cut length")
        return
    raise RuntimeError("Front view has no cut length to mark reference")


def _verify_finished_controls(
    adapter, front, installed_configuration, head_edge_note
) -> None:
    """Read the finished cut/fit control and the head edge note after final
    rebuild."""
    if (
        str(_early_bound(front, "IView").ReferencedConfiguration)
        != installed_configuration
    ):
        raise RuntimeError("finished view no longer references the installed solid")
    front_names = [name for name in _view_dimension_names(adapter, front) if name]
    if front_names != [CUT_LENGTH_DIMENSION]:
        raise RuntimeError("finished Front no longer carries only its cut length")
    annotations = [
        _early_bound(raw, "IAnnotation")
        for raw in (_early_bound(front, "IView").GetAnnotations() or ())
        if dimension_name(adapter, _early_bound(raw, "IAnnotation"))
        == CUT_LENGTH_DIMENSION
    ]
    if len(annotations) != 1:
        raise RuntimeError("finished sheet lost its one cut-to-fit reference length")
    assert_imported_precision(adapter, annotations, FRONT_PRECISION)
    display = _early_bound(annotations[0].GetSpecificAnnotation(), "IDisplayDimension")
    native = _early_bound(display.GetDimension2(0), "IDimension")
    if (
        str(native.FullName).split("@")[:2] != [CUT_LENGTH_DIMENSION, CUT_LENGTH_SKETCH]
        or abs(float(native.SystemValue) * 1000.0 - CUT_LENGTH_MM) > 1e-6
        or int(_early_bound(native.Tolerance, "IDimensionTolerance").Type) != 0
        or str(display.GetText(1) or "") != "("
        or str(display.GetText(2) or "") != ")"
        or str(display.GetText(4) or "") != CUT_LENGTH_CALLOUT
        or display.GetOverride()
        or not display.ShowDimensionValue
        or annotations[0].IsDangling()
        or not any(annotations[0].GetAttachedEntities3() or ())
    ):
        raise RuntimeError("finished cut-to-fit reference changed")
    head_edge = _early_bound(head_edge_note.GetAnnotation(), "IAnnotation")
    if (
        str(head_edge_note.GetText()) != HEAD_EDGE_CHAMFER_CALLOUT
        or head_edge.IsDangling()
        or int(head_edge.GetLeaderCount()) != 1
    ):
        raise RuntimeError("finished head underside edge note changed")


def _verify_literal_notes(cut_note: Any, stock_note: Any) -> None:
    """Confirm both literal notes keep their exact text after final rebuild."""
    if str(cut_note.GetText()).split() != CUT_LENGTH_NOTE.split():
        raise RuntimeError("finished cut-length note 1 changed")
    if str(stock_note.GetText()).split() != SUPPLIED_STOCK_NOTE.split():
        raise RuntimeError("finished supplied-stock note changed")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")
    check("open post mount screw", adapter.open_model(str(SOURCE)))
    installed_configuration = str(
        _early_bound(
            _early_bound(
                adapter.currentModel.ConfigurationManager, "IConfigurationManager"
            ).ActiveConfiguration,
            "IConfiguration",
        ).Name
    )
    required = (
        "Number",
        "Material Specification",
        "Finish",
        "Quantity",
        "Stock Name",
        "Supplier",
        "Supplier SKUs",
        "Manufacturing Notes",
    )
    read_required_properties(adapter.currentModel, required, required=required)
    draw, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(adapter, draw, DRAWING_SUMMARY)
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=SHEET_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=SHEET_SCALE)
    for view in (front, iso):
        set_hidden_lines_removed(adapter, view)
    _lay_front_head_left(adapter, front)

    # The cut length lives on a part-hidden reference sketch, so the Front
    # view takes the opt-in curation that shows it in this view only.
    annotations = hidden_sketches.curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="cut length",
        dimensions_by_feature=FRONT_VIEW_DIMENSIONS,
    )
    assert_imported_precision(adapter, annotations, FRONT_PRECISION)
    _reference_cut_length(adapter, annotations)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    head_edge_note = _head_edge_note(adapter, front)

    activate_front_for_notes(adapter, front)
    cut_note = _literal_note(adapter, CUT_LENGTH_NOTE, *CUT_LENGTH_NOTE_XY)
    if str(cut_note.GetText()).split() != CUT_LENGTH_NOTE.split():
        raise RuntimeError("cut-length note 1 did not keep its text")
    add_property_linked_note(
        adapter, "Manufacturing Notes", *NOTES_XY, char_height=0.003
    )
    for name, x, y in STOCK_ROWS:
        add_property_linked_note(adapter, name, x, y, char_height=0.003)
    stock_note = _literal_note(adapter, SUPPLIED_STOCK_NOTE, *STOCK_SPEC_XY)
    if str(stock_note.GetText()).split() != SUPPLIED_STOCK_NOTE.split():
        raise RuntimeError("supplied-stock note did not keep its text")
    set_hidden_lines_removed(adapter, front)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title=TITLE,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        settled_checks=(
            lambda: _verify_finished_controls(
                adapter, front, installed_configuration, head_edge_note
            ),
            lambda: _verify_literal_notes(cut_note, stock_note),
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

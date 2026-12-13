r"""Create the curated machinist drawing for the pinion strap torque shaft
(MHA-DT-19).

A plain 1/4 in steel shaft with a shallow spherical crown at each end, drawn
like the MHA-CH-05 pivot shaft: one 1:1 side view carries the diameter, the
body length, the overall length (reference) and the match-drilled pin holes,
a 5:1 detail carries the crown, and a 1:2 isometric stays clear of the title
block.

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_pinion_pivot_shaft.py dt-pinion-pivot-shaft
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    curate_dimensions,
    dimension_name,
    place_view,
    view_name,
)

import _config
from _check import check
from _com import _early_bound, _read_member
from _drawing_centerline import add_view_centerline
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    stamp_drawing_summary,
)
from _drawing_dimension_import import (
    _model_item_paths,
    _select_model_feature,
    curate_view_dimensions,
    delete_unnamed_imports,
)
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_edge_dimensions import assert_dimension_measures
from _drawing_finish import add_surface_finish
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _gtol_face_resolve import resolve_faces
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from dt_drive_train_steps import step_ref
from dt_pinion_pivot_shaft_spec import (
    CAP_RADIUS,
    CAP_SAG,
    CROWN_CALLOUT,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    OVERALL_LEN,
    PIN_HOLE_BAND,
    PIN_HOLE_DIA,
    PIN_HOLE_Z,
    SHAFT_DIA as SHAFT_DIA,
    SHAFT_DIA_BAND,
    SHAFT_LEN,
    SURFACE_FINISHES,
    UNIT,
)
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_sphere import SphereFace
from _printed_limits import limits


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_pinion_pivot_shaft"]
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

SHEET_SCALE = (1.0, 1.0)
# Side view (*Right): axis horizontal as turned in the lathe. Model -Z runs
# right, so the front end (part origin) is on the right and the body runs left.
# All dimensions live on a Right-plane sketch and import natively; no end view.
PROFILE_CENTER = (0.170, 0.192)
_MM = SHEET_SCALE[0] / 1000.0
# The view centres on the bar's bounding box, crowns included.
FRONT_END_X = PROFILE_CENTER[0] + (OVERALL_LEN / 2.0 - CAP_SAG) * _MM
FRONT_TIP_X = FRONT_END_X + CAP_SAG * _MM
BACK_END_X = FRONT_END_X - SHAFT_LEN * _MM
FRONT_PIN_X = FRONT_END_X - PIN_HOLE_Z[0] * _MM
BACK_PIN_X = FRONT_END_X - PIN_HOLE_Z[1] * _MM
SHAFT_LOWER_FLANK_Y = PROFILE_CENTER[1] - SHAFT_DIA * _MM / 2.0
SHAFT_UPPER_FLANK_Y = PROFILE_CENTER[1] + SHAFT_DIA * _MM / 2.0
# 1:2 isometric (1:1 runs ~190 mm and exceeds the band), below the profile
# between the notes and title block (x = 0.216).
ISO_CENTER = (0.150, 0.105)
ISO_SCALE = (1, 2)
ISO_NOTE_XY = (0.115, 0.077)

# O.D. keeps the bought ground bar's band (fit audit F22) and names its mate.
# MHA-DT-18 bores are reamed .2510 using this shaft as gauge (owner ruling
# 2026-11-24, fit audit question 12, option B), so clearance prints on that sheet.
_BLOCK = _config.parts("dt-pinion-pivot-block")
SHAFT_FIT_CALLOUT = (
    f"RUNS IN {_BLOCK['number']} "
    f"{str(_BLOCK['title']).upper().removeprefix('PINION ')} BORES"
)
# Spring-pin holes (+.0025/0 per ASME B18.8.2): callout names the 2X count,
# the two MHA-DT-14 straps (1 hole per strap, undrilled per owner ruling
# 2026-11-21), the locating assembly step (MHA-DT-00 STEP 16, SHAFT DRILL SET),
# and the pin as gauge (fit audit F15; drawing-guidelines rule 4 form 2).
STRAP_NUMBER = _config.parts("dt-pinion-bracket")["number"]
STRAP_PIN_NUMBER = _config.parts("dt-vn-pinion-strap-pin")["number"]
SHAFT_DRILL_STEP_KEY = "straps-pinned-to-torque-shaft"
SHAFT_DRILL_STEP = step_ref(SHAFT_DRILL_STEP_KEY)
PIN_HOLE_PREFIX = "2X "
PIN_HOLE_CALLOUT = "\n".join(
    (
        f"MATCH-DRILL THRU AT ASSEMBLY, 1 PER {STRAP_NUMBER} STRAP",
        f"LOCATE PER {SHAFT_DRILL_STEP}; {STRAP_PIN_NUMBER} MUST DRIVE",
    )
)
# Axial reference stations of the two match-drilled pin holes from the front
# cylindrical-body end (model origin z = 0, right dome rim): imported as
# unmarked native dimensions from PinHoleProfile and parenthesized as REF at
# the inch sheet's two-place default (never controlling; MHA-DT-00 STEP 16
# sets the actual stations while body length floats +/-.01).
PIN_HOLE_REF_FEATURE = "PinHoleProfile"
PIN_HOLE_REF_EXPECTED_MM = {
    "PinHoleFrontZ": PIN_HOLE_Z[0],
    "PinHoleBackZ": PIN_HOLE_Z[1],
}
PIN_HOLE_REF_PLACES = 2
PIN_HOLE_REF_KEEP = {
    # Baseline stack above the shaft from the right dome rim, shortest inside:
    # (.65) innermost left of its witness (clear of Ra 63), then (7.09), then
    # 7.71 CYLINDRICAL BODY, then (7.81) outermost.
    "PinHoleFrontZ": (FRONT_PIN_X - 0.016, 0.210),
    "PinHoleBackZ": ((BACK_PIN_X + FRONT_END_X) / 2.0, 0.224),
}
DIMENSION_CALLOUTS = {
    "ShaftDia": SHAFT_FIT_CALLOUT,
    # The overall (reference) runs tip to tip over it; this is the cylinder.
    "ShaftLength": "CYLINDRICAL BODY",
    "PinHoleDia": PIN_HOLE_CALLOUT,
}

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame (axis Z, cylindrical body z = 0..SHAFT_LEN, CAP_SAG crown at each
# end, z = 0 crown apex is the datum end). Body length and crown height use
# .XX; overall and sphere radius are REF. Spring-pin holes are match-drilled at
# assembly with no printed station.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_pinion_pivot_shaft"
_TIP_Z = (-CAP_SAG, SHAFT_LEN + CAP_SAG)
part_metadata(
    model_sources=("SHAFT_DIA", "SHAFT_LEN", "CAP_SAG"),
    precision_sources=("DRAWING_PRECISION_BY_NAME",),
)
_CROWN_FIELDS = {
    "radius_ref": (CAP_RADIUS, ("CAP_RADIUS",)),
    "height": (limits(CAP_SAG, _P["CapFrontSag"], unit=UNIT), ("CAP_SAG", "UNIT")),
    "height_nominal": (CAP_SAG, ("CAP_SAG",)),
    "callout": (CROWN_CALLOUT, ("CROWN_CALLOUT",)),
}
requirement(
    "datum_end",
    kind="dome",
    faces=(SphereFace(2.0 * CAP_RADIUS, (0.0, 0.0, _TIP_Z[0] + CAP_RADIUS)),),
    requirements=("height",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": _TIP_Z[0]}, ("CAP_SAG",)),
        "outward": ([0.0, 0.0, -1.0], ("CAP_SAG",)),
        **_CROWN_FIELDS,
    },
    precision={"height": _P["CapFrontSag"]},
)
requirement(
    "far_end",
    kind="dome",
    faces=(SphereFace(2.0 * CAP_RADIUS, (0.0, 0.0, _TIP_Z[1] - CAP_RADIUS)),),
    requirements=("height", "body_length"),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": _TIP_Z[1]},
            ("SHAFT_LEN", "CAP_SAG"),
        ),
        "outward": ([0.0, 0.0, 1.0], ("SHAFT_LEN",)),
        "length_ref": (OVERALL_LEN, ("OVERALL_LEN",)),
        "length_from": ("datum_end", ("OVERALL_LEN",)),
        "body_length": (
            limits(SHAFT_LEN, _P["ShaftLength"], unit=UNIT),
            ("SHAFT_LEN", "UNIT"),
        ),
        "body_length_nominal": (SHAFT_LEN, ("SHAFT_LEN",)),
        "body_length_callout": (
            DIMENSION_CALLOUTS["ShaftLength"],
            ((_SELF, "DIMENSION_CALLOUTS"),),
        ),
        **_CROWN_FIELDS,
    },
    precision={"height": _P["CapFrontSag"], "body_length": _P["ShaftLength"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(SHAFT_DIA),),
    requirements=("dia",),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("SHAFT_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("SHAFT_DIA",)),
        "span": ([0.0, SHAFT_LEN], ("SHAFT_LEN",)),
        "dia": (
            limits(SHAFT_DIA, _P["ShaftDia"], SHAFT_DIA_BAND, unit=UNIT),
            ("SHAFT_DIA", "SHAFT_DIA_BAND", "UNIT"),
        ),
        "dia_nominal": (SHAFT_DIA, ("SHAFT_DIA",)),
        "callout": (SHAFT_FIT_CALLOUT, ((_SELF, "SHAFT_FIT_CALLOUT"),)),
    },
    precision={"dia": _P["ShaftDia"]},
)
for _name, _z in zip(("cross_hole_front", "cross_hole_back"), PIN_HOLE_Z, strict=True):
    requirement(
        _name,
        kind="hole",
        faces=(CylinderFace(PIN_HOLE_DIA, contains_z_mm=_z),),
        requirements=("dia", "thru"),
        fields={
            "axis": ([1.0, 0.0, 0.0], ("PIN_HOLE_Z",)),
            "at": ([0.0, 0.0, _z], ("PIN_HOLE_Z",)),
            "dia": (
                limits(PIN_HOLE_DIA, _P["PinHoleDia"], PIN_HOLE_BAND, unit=UNIT),
                ("PIN_HOLE_DIA", "PIN_HOLE_BAND", "UNIT"),
            ),
            "nominal_dia": (PIN_HOLE_DIA, ("PIN_HOLE_DIA",)),
            "thru": (True, ((_SELF, "PIN_HOLE_CALLOUT"),)),
            "made_at": ("assembly", ((_SELF, "PIN_HOLE_CALLOUT"),)),
            "callout": (PIN_HOLE_CALLOUT, ((_SELF, "PIN_HOLE_CALLOUT"),)),
        },
        precision={"dia": _P["PinHoleDia"]},
    )

PROFILE_KEEP = {
    # Over the bar, stacked: the overall (reference) outermost, tip to tip,
    # the body length under it, end face to end face, over the REF pin stations.
    "OverallLength": (PROFILE_CENTER[0], 0.256),
    "ShaftLength": (PROFILE_CENTER[0], 0.241),
    # Right of the front end, outside the witness pair and above DETAIL A so
    # the ~90 mm fit callout clears both the pin-hole leader and the left border.
    "ShaftDia": (FRONT_END_X + 0.012, PROFILE_CENTER[1] - 0.012),
    # Set-pin holes show as solid circles in the side view; size and match-drill
    # callout sit below the shaft, left of the front hole so the leader leaves
    # the right end of the text block cleanly while REF stations sit above.
    "PinHoleDia": (PROFILE_CENTER[0] - 0.015, PROFILE_CENTER[1] - 0.032),
}

# DETAIL A (5:1): the 1.2 mm crown crowds the overall and body witnesses at 1:1,
# so a front-end detail dimensions it once for "BOTH ENDS". Fence centres just
# inside the end face covering apex and rim, placed right of the profile.
DETAIL_SCALE = (5, 1)
DETAIL_RADIUS_MM = 5.0
DETAIL_FENCE_Z_MM = 1.0
# Placed 60 mm below the bar so the journal fit lines clear above it and the
# detail label clears the title block below.
DETAIL_CENTER = (0.355, 0.140)
_DETAIL_MM = DETAIL_SCALE[0] / DETAIL_SCALE[1] / 1000.0
_DETAIL_FENCE_R = DETAIL_RADIUS_MM * _DETAIL_MM
if DETAIL_RADIUS_MM <= abs(
    -CAP_SAG - DETAIL_FENCE_Z_MM
) or DETAIL_RADIUS_MM <= math.hypot(DETAIL_FENCE_Z_MM, SHAFT_DIA / 2.0):
    raise AssertionError("DETAIL A's fence must take in the crown's apex and its rim")
# The label anchors at its top centre, under the crown's callout.
DETAIL_LABEL_XY = (DETAIL_CENTER[0], DETAIL_CENTER[1] - _DETAIL_FENCE_R - 0.032)
# Detail circle letter down-left of the front end, clear of the (.65) REF
# station above, the pin-hole leader to the left and ShaftDia to the right.
DETAIL_LETTER_XY = (FRONT_END_X - 0.005, PROFILE_CENTER[1] - 0.011)

# Place short-dimension callouts outside the witness pair; template dimension
# text averages ~2.75 mm per character.
CALLOUT_CHAR_WIDTH = 0.00275
CALLOUT_WITNESS_GAP = 0.003


def _detail_x(z_mm: float) -> float:
    """Sheet x of part station z in the detail: model -Z runs to the right."""
    return DETAIL_CENTER[0] + (DETAIL_FENCE_Z_MM - z_mm) * _DETAIL_MM


def _right_of_witness(witness_x: float, callout: str) -> float:
    """Text centre x that starts a callout CALLOUT_WITNESS_GAP right of a witness."""
    return witness_x + CALLOUT_WITNESS_GAP + len(callout) * CALLOUT_CHAR_WIDTH / 2.0


DETAIL_KEEP = {
    # Under the fence, right of the apex's witness: a short .X height the
    # "BOTH ENDS" callout makes a 2X statement.
    "CapFrontSag": (
        _right_of_witness(_detail_x(-CAP_SAG), CROWN_CALLOUT),
        DETAIL_CENTER[1] - _DETAIL_FENCE_R - 0.010,
    ),
    # Up-right of the fence: the leader drops onto the crown's arc.
    "CapFrontR": (
        DETAIL_CENTER[0] + _DETAIL_FENCE_R + 0.012,
        DETAIL_CENTER[1] + 0.022,
    ),
}

# Ra on the running journal: attach to the controlled cylindrical model face
# (a hit-tested flank silhouette can re-solve onto another face after insertion)
# with the leader on the upper flank between the back pin hole and body-length
# callout. Explicit char height avoids oversized template defaults (#1015).
FINISH_CHAR_HEIGHT = 0.0025
BEARING_FINISH_EDGE = (PROFILE_CENTER[0] - 0.055, SHAFT_UPPER_FLANK_Y)
BEARING_FINISH_SYMBOL = (BEARING_FINISH_EDGE[0], SHAFT_UPPER_FLANK_Y + 0.011)


def _bearing_face(view: Any) -> Any:
    """The body's one controlled cylindrical model face, for a FACE finish:
    resolved on the part ``view`` references, not hit-tested as a
    silhouette."""
    document = _early_bound(
        _early_bound(view, "IView").ReferencedDocument, "IModelDoc2"
    )
    control = surface_finish_by_key(SURFACE_FINISHES, "bearing")
    return resolve_faces(document, {control.key: control.face})[control.key]


def _front_end_detail(adapter: Any, profile: Any) -> Any:
    """A native 5:1 detail of the front end: its crown."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    parent = _early_bound(profile, "IView")
    if not drawing.ActivateView(view_name(adapter, profile)):
        raise RuntimeError("failed to activate the front-end detail's parent")
    draw.ClearSelection2(True)
    center = model_point_in_view(
        adapter,
        profile,
        (0.0, 0.0, DETAIL_FENCE_Z_MM / 1000.0),
        label="front-end detail centre",
    )
    radius = DETAIL_RADIUS_MM * SHEET_SCALE[0] / 1000.0
    sketch = _early_bound(parent.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (center, (center[0] + radius, center[1])):
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    if manager.CreateCircle(*points[0], *points[1]) is None:
        raise RuntimeError("failed to create the front-end detail fence")
    detail = drawing.CreateDetailViewAt4(
        *DETAIL_CENTER,
        0.0,
        0,  # swDetViewSTANDARD
        *DETAIL_SCALE,
        "A",
        1,  # swDetCircleCIRCLE
        True,
        False,
        False,
        5,
    )
    if detail is None:
        raise RuntimeError("failed to create the front-end detail")
    detail = _early_bound(detail, "IView")
    detail.ScaleRatio = double_array([float(value) for value in DETAIL_SCALE])
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    outline = tuple(float(value) for value in detail.GetOutline())
    position = tuple(float(value) for value in detail.Position)
    if len(outline) != 4 or len(position) != 2:
        raise RuntimeError("the front-end detail has invalid bounds")
    target = [
        position[axis] + DETAIL_CENTER[axis] - (outline[axis] + outline[axis + 2]) / 2.0
        for axis in range(2)
    ]
    if not detail.SetViewPosition(double_array(target), False):
        raise RuntimeError("failed to position the front-end detail")
    draw.EditRebuild3()
    notes = tuple(_read_member(detail, "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native detail label, found {len(notes)}")
    note = _early_bound(notes[0], "INote")
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    label_xyz = (*DETAIL_LABEL_XY, 0.0)
    if not annotation.SetPosition2(*label_xyz):
        raise RuntimeError("failed to position the front-end detail label")
    draw.EditRebuild3()
    actual = tuple(float(value) for value in _read_member(annotation, "GetPosition"))
    if math.dist(actual, label_xyz) > 1e-8:
        raise RuntimeError(f"the front-end detail label did not persist: {actual}")
    circles = tuple(_read_member(parent, "GetDetailCircles") or ())
    if len(circles) != 1:
        raise RuntimeError(
            f"expected one detail circle on the profile, found {len(circles)}"
        )
    circle = _early_bound(circles[0], "IDetailCircle")
    circle.SetLabelPosition(*DETAIL_LETTER_XY)
    draw.EditRebuild3()
    letter = tuple(float(value) for value in circle.GetLabelPosition())
    if len(letter) != 2 or math.dist(letter, DETAIL_LETTER_XY) > 1e-8:
        raise RuntimeError(f"the detail circle's letter did not persist: {letter}")
    return detail


_DIMENSION_TEXT_PREFIX = 1  # swDimensionTextParts_e.swDimensionTextPrefix
_INSERT_DIMS_NOT_MARKED = 0x80000  # swInsertAnnotation_e.swInsertDimensionsNotMarkedForDrawing


def _set_pin_hole_count_prefix(adapter: Any, annotations: list[Any]) -> None:
    """Write ``PIN_HOLE_PREFIX`` ahead of ``PinHoleDia``'s native Ø glyph."""
    matches = [
        annotation
        for annotation in annotations
        if dimension_name(adapter, annotation) == "PinHoleDia"
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"profile does not carry exactly one PinHoleDia, found {len(matches)}"
        )
    annotation = _early_bound(matches[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    native = str(display.GetText(_DIMENSION_TEXT_PREFIX) or "")
    if native.lstrip().startswith(PIN_HOLE_PREFIX.strip()):
        raise RuntimeError(f"PinHoleDia prefix {native!r} already carries 2X")
    prefix = PIN_HOLE_PREFIX + (native or "<MOD-DIAM>")
    display.SetText(_DIMENSION_TEXT_PREFIX, prefix)
    actual = str(display.GetText(_DIMENSION_TEXT_PREFIX) or "")
    if actual != prefix:
        raise RuntimeError(
            f"PinHoleDia prefix {prefix!r} did not persist, read {actual!r}"
        )


def _import_pin_hole_station_references(adapter: Any, profile: Any) -> None:
    """Import ``PinHoleFrontZ`` and ``PinHoleBackZ`` from ``PinHoleProfile`` as REF.

    Both sit on the Right-plane ``PinHoleProfile`` sketch (unmarked so the part
    never exports them as controlling features) and baseline-dimension both
    cross-holes from the front cylindrical-body dome rim (model z = 0).
    """
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    profile_name = view_name(adapter, profile)
    if not drawing.ActivateView(profile_name):
        raise RuntimeError(f"failed to activate {profile_name!r} for REF stations")
    draw.ClearSelection2(True)
    if not draw.Extension.SelectByID2(
        profile_name, "DRAWINGVIEW", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(f"failed to select drawing view {profile_name!r}")
    paths = _model_item_paths(adapter, profile)
    _select_model_feature(adapter, PIN_HOLE_REF_FEATURE, paths=paths)
    result = adapter._attempt(
        lambda: drawing.InsertModelAnnotations3(
            1,  # swImportModelItemsFromSelectedFeature
            _INSERT_DIMS_NOT_MARKED,
            False,
            True,
            True,
            False,
        )
    )
    draw.ClearSelection2(True)
    if not result or isinstance(result, str):
        raise RuntimeError(
            f"{PIN_HOLE_REF_FEATURE}: unmarked model-item import returned no dimensions"
        )
    named = [
        (dimension_name(adapter, ann), ann)
        for ann in (_early_bound(item, "IAnnotation") for item in result)
    ]
    imported = [ann for _, ann in named]
    if any(not name for name, _ in named):
        imported = delete_unnamed_imports(adapter, imported)
    names = {name for name, _ in named if name}
    delete = tuple(sorted(name for name in names if name not in PIN_HOLE_REF_KEEP))
    curated = curate_dimensions(
        adapter, imported, delete=delete, reposition=dict(PIN_HOLE_REF_KEEP)
    )
    present = {dimension_name(adapter, ann) for ann in curated}
    if present != set(PIN_HOLE_REF_KEEP):
        raise RuntimeError(
            f"expected REF pin-hole stations {sorted(PIN_HOLE_REF_KEEP)}, "
            f"found {sorted(present)} (imported={sorted(names)})"
        )
    curated = curate_dimensions(adapter, curated, reposition=dict(PIN_HOLE_REF_KEEP))
    extension = _early_bound(draw.Extension, "IModelDocExtension")
    for annotation in curated:
        name = dimension_name(adapter, annotation)
        expected_mm = PIN_HOLE_REF_EXPECTED_MM[name]
        display = _early_bound(
            _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(),
            "IDisplayDimension",
        )
        assert_dimension_measures(
            adapter, display, expected_mm=expected_mm, label=name, tolerance_mm=1e-4
        )
        set_reference_dimension(adapter, annotation, label=name)
        primary = int(display.GetPrimaryPrecision2())
        places = primary
        # swDimensionPrecisionSettings_e.swPrecisionFollowsDocumentSetting = -2:
        # read the drawing's linear-dimension default (swconst R2026x:
        # swDetailingLinearDimPrecision = 24, swDetailingLinearDimension = 206).
        if primary == -2:
            places = int(extension.GetUserPreferenceInteger(24, 206))
        if places != PIN_HOLE_REF_PLACES:
            raise RuntimeError(
                f"{name}: prints {places} places (primary {primary}), "
                f"expected {PIN_HOLE_REF_PLACES}"
            )


def _set_spherical_reference(adapter: Any, annotation: Any, *, label: str) -> None:
    """Print the crown's model radius as the ASME spherical reference ``(SR4.8)``.

    The radius is read-only: a spherical cap of the printed crown height on
    the toleranced diameter already fixes it. Whatever radius prefix the
    display carries is kept behind the ``(S``; the readback proves it stuck
    (the MHA-CH-05 pivot shaft's dome prints the same way).
    """
    annotation = _early_bound(annotation, "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    existing = str(display.GetText(1) or "")  # swDimensionTextPrefix
    prefix = "(S" + existing
    display.SetText(1, prefix)
    display.SetText(2, ")")  # swDimensionTextSuffix
    applied = (str(display.GetText(1) or ""), str(display.GetText(2) or ""))
    _telemetry.info(
        f"{label}: spherical reference prefix {existing!r} -> {applied[0]!r}, "
        f"suffix {applied[1]!r}"
    )
    if applied != (prefix, ")"):
        raise RuntimeError(
            f"failed to mark {label} as a spherical reference: {applied}"
        )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pinion-pivot-shaft source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
            "Iso View Note",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
            "Iso View Note",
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
            0: "Pinion Torque Shaft Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "pinion torque shaft; pivot shaft; turned steel",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    profile = place_view(adapter, str(SOURCE), "*Right", *PROFILE_CENTER, scale=(1, 1))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    for view in (profile, iso):
        set_hidden_lines_removed(adapter, view)

    profile_annotations = curate_view_dimensions(
        adapter,
        profile,
        keep=PROFILE_KEEP,
        view_label="profile",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    detail = _front_end_detail(adapter, profile)
    set_hidden_lines_removed(adapter, detail)
    detail_annotations = curate_view_dimensions(
        adapter,
        detail,
        keep=DETAIL_KEEP,
        view_label="front-end detail",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them.
    assert_imported_precision(
        adapter,
        [*profile_annotations, *detail_annotations],
        DRAWING_PRECISION_BY_NAME,
    )
    set_dimension_callouts(adapter, profile_annotations, DIMENSION_CALLOUTS)
    _set_pin_hole_count_prefix(adapter, profile_annotations)
    set_dimension_callouts(adapter, detail_annotations, {"CapFrontSag": CROWN_CALLOUT})
    _import_pin_hole_station_references(adapter, profile)
    # Overall length (body plus both crowns) is reference; plain "(189.4)"
    # because the diameter helper's "(<MOD-DIAM>" prefix inserts a Ø symbol.
    overall = [
        annotation
        for annotation in profile_annotations
        if dimension_name(adapter, annotation) == "OverallLength"
    ]
    if len(overall) != 1:
        raise RuntimeError("profile does not carry exactly one overall length")
    set_reference_dimension(adapter, overall[0], label="overall length")
    radius_annotations = [
        annotation
        for annotation in detail_annotations
        if dimension_name(adapter, annotation) == "CapFrontR"
    ]
    if len(radius_annotations) != 1:
        raise RuntimeError("front-end detail does not carry exactly one crown radius")
    _set_spherical_reference(
        adapter, radius_annotations[0], label="pinion pivot shaft crown radius"
    )

    # The axis says which pairs of lines are diameters and is what the shop
    # indicates the bar on. The face pick sits mid-body, clear of every
    # placed annotation.
    add_view_centerline(
        adapter,
        profile,
        face_xy=(PROFILE_CENTER[0] + 0.030, PROFILE_CENTER[1]),
        label="pinion pivot shaft axis centerline",
    )
    add_surface_finish(
        adapter,
        profile,
        entity=_bearing_face(profile),
        entity_type="FACE",
        leader_attach_xy=BEARING_FINISH_EDGE,
        symbol_xy=BEARING_FINISH_SYMBOL,
        control=surface_finish_by_key(SURFACE_FINISHES, "bearing"),
        label="pinion pivot bearing finish",
        char_height=FINISH_CHAR_HEIGHT,
    )

    # 0.020: a note is left-aligned on its anchor, so the ink starts here,
    # clear of the 12.7 mm zone margin.
    add_property_linked_note(adapter, "Manufacturing Notes", 0.020, 0.085)
    add_property_linked_note(adapter, "Iso View Note", *ISO_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Pinion Torque Shaft Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

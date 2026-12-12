r"""Create the curated machinist drawing for the cylinder-gear arbor."""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    delete_view,
    dimension_name,
    iter_views,
    place_view,
    view_name,
)

from _check import check
from _com import _early_bound
from _drawing_centerline import add_view_centerline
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
from _drawing_finish import add_surface_finish
from _drawing_leader_notes import add_attached_note
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_sphere import SphereFace
from _printed_limits import limits
from _paths import CAD_ROOT
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from cylinder_bank_layout import ARBOR_DOME_HEIGHT, ARBOR_LENGTH
from dt_cylinder_gear_shaft_notes import SHAFT_DIA_CALLOUT, SPOT_NOTE
from dt_cylinder_gear_shaft_spec import (
    DOME_CALLOUT,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    LENGTH_CALLOUT,
    SHAFT_DIA,
    SHAFT_RADIUS,
    SHAFT_DIA_BAND,
    SURFACE_FINISHES,
    UNIT,
)

# The model's spherical radius (build_dt_cylinder_gear_shaft.DOME_SPHERE_RADIUS):
# a cap of the dome height on the bar's radius.
DOME_SPHERE_RADIUS = (SHAFT_RADIUS**2 + ARBOR_DOME_HEIGHT**2) / (
    2.0 * ARBOR_DOME_HEIGHT
)

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_dt_cylinder_gear_shaft: axis +Y, the cylinder y 0..ARBOR_LENGTH, a
# dome ARBOR_DOME_HEIGHT past each end). The datum end is the y = 0 dome, its
# apex plane the end's plane. The bar is supplied uncut (DRAWING_NOTES: SUPPLY
# 7-1/2 LONG, its .X title-block band), and the length is cut to fit and both
# domes turned at assembly, so both ends carry made_at = "assembly" and the
# cylinder's length is the printed (6.9) reference. The set-screw spots are
# drilled at assembly and are not modelled. The declarations print nothing.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_cylinder_gear_shaft"
_LAYOUT = "cylinder_bank_layout"
_NOTES = "dt_cylinder_gear_shaft_notes"
SUPPLY_LENGTH = 7.5 * 25.4  # DRAWING_NOTES "SUPPLY 7-1/2 LONG"
_TIP_Z = (-ARBOR_DOME_HEIGHT, ARBOR_LENGTH + ARBOR_DOME_HEIGHT)
part_metadata(
    model_sources=("SHAFT_DIA", (_LAYOUT, "ARBOR_LENGTH")),
    precision_sources=("DRAWING_PRECISION_BY_NAME",),
)
_DOME_FIELDS = {
    "radius_ref": (DOME_SPHERE_RADIUS, ((_SELF, "DOME_SPHERE_RADIUS"),)),
    "height": (
        limits(ARBOR_DOME_HEIGHT, _P["DomeHeight"], unit=UNIT),
        ((_LAYOUT, "ARBOR_DOME_HEIGHT"), "UNIT"),
    ),
    "height_nominal": (ARBOR_DOME_HEIGHT, ((_LAYOUT, "ARBOR_DOME_HEIGHT"),)),
    "made_at": ("assembly", ((_NOTES, "DRAWING_NOTES"),)),
    "callout": (DOME_CALLOUT, ("DOME_CALLOUT",)),
}
requirement(
    "datum_end",
    kind="dome",
    faces=(
        SphereFace(
            2.0 * DOME_SPHERE_RADIUS,
            (0.0, _TIP_Z[0] + DOME_SPHERE_RADIUS, 0.0),
        ),
    ),
    requirements=("height",),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": _TIP_Z[0]},
            ((_LAYOUT, "ARBOR_DOME_HEIGHT"),),
        ),
        "outward": ([0.0, -1.0, 0.0], ((_LAYOUT, "ARBOR_DOME_HEIGHT"),)),
        **_DOME_FIELDS,
    },
    precision={"height": _P["DomeHeight"]},
)
requirement(
    "far_end",
    kind="dome",
    faces=(
        SphereFace(
            2.0 * DOME_SPHERE_RADIUS,
            (0.0, _TIP_Z[1] - DOME_SPHERE_RADIUS, 0.0),
        ),
    ),
    requirements=("height", "supply_length"),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": _TIP_Z[1]},
            ((_LAYOUT, "ARBOR_LENGTH"), (_LAYOUT, "ARBOR_DOME_HEIGHT")),
        ),
        "outward": ([0.0, 1.0, 0.0], ((_LAYOUT, "ARBOR_LENGTH"),)),
        "length_ref": (
            _TIP_Z[1] - _TIP_Z[0],
            ((_LAYOUT, "ARBOR_LENGTH"), (_LAYOUT, "ARBOR_DOME_HEIGHT")),
        ),
        "length_from": ("datum_end", ((_LAYOUT, "ARBOR_LENGTH"),)),
        "body_length_ref": (ARBOR_LENGTH, ((_LAYOUT, "ARBOR_LENGTH"),)),
        "supply_length": (
            limits(SUPPLY_LENGTH, 1, unit=UNIT),
            ((_SELF, "SUPPLY_LENGTH"), (_NOTES, "DRAWING_NOTES"), "UNIT"),
        ),
        "supply_length_nominal": (
            SUPPLY_LENGTH,
            ((_SELF, "SUPPLY_LENGTH"), (_NOTES, "DRAWING_NOTES")),
        ),
        "length_callout": (LENGTH_CALLOUT, ("LENGTH_CALLOUT",)),
        **_DOME_FIELDS,
    },
    precision={"height": _P["DomeHeight"], "supply_length": 1},
)
# The O.D. prints REF (bought ground stock), but the feature still carries a
# band because prechips requires a banded diameter on as_supplied_outer. The
# band is not printed on the sheet: it records the stock purchase requirement
# (3/8 in AISI 12L14 precision-ground round within +.0000/-.0008, McMaster
# 5227T252, issue #2346 owner ruling 2026-11-20 and issue #3561 owner ruling
# 2026-11-24 / 2026-12-11 A2, cad/config/shop-equipment/stock-to-order.toml).
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(SHAFT_DIA),),
    requirements=("dia",),
    fields={
        "axis": ([0.0, 1.0, 0.0], ("SHAFT_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("SHAFT_DIA",)),
        "span": ([0.0, ARBOR_LENGTH], ((_LAYOUT, "ARBOR_LENGTH"),)),
        "dia": (
            limits(SHAFT_DIA, _P["ShaftDia"], SHAFT_DIA_BAND, unit=UNIT),
            ("SHAFT_DIA", "SHAFT_DIA_BAND", "UNIT"),
        ),
        "dia_nominal": (SHAFT_DIA, ("SHAFT_DIA",)),
        "callout": (SHAFT_DIA_CALLOUT, ((_NOTES, "SHAFT_DIA_CALLOUT"),)),
    },
    precision={"dia": _P["ShaftDia"]},
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cylinder_gear_shaft"]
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
# Single orthographic view (drawing-guidelines.md rule 11 puts diameters on
# the side view, so no end view is needed). Model axis is +Y, so *Front is
# rotated -90 deg to put the axis horizontal as in the lathe.
PROFILE_CENTER = (0.140, 0.190)
PROFILE_ROTATION = -math.pi / 2.0  # model +Y (arbor axis) -> sheet +x
SHAFT_FLANK_Y = PROFILE_CENTER[1] + SHAFT_DIA * SHEET_SCALE[0] / 2000.0
# The view centres on the bar's bounding box, domes included, so the cylinder
# (ARBOR_LENGTH, the span over both straps) is centred too.
SHAFT_LEFT_X = PROFILE_CENTER[0] - ARBOR_LENGTH * SHEET_SCALE[0] / 2000.0
SHAFT_RIGHT_X = PROFILE_CENTER[0] + ARBOR_LENGTH * SHEET_SCALE[0] / 2000.0
# Isometric silhouette is tall and slender (~153 mm at 1:1), so render at 1:2
# with its own scale note.
ISO_CENTER = (0.330, 0.175)
ISO_SCALE = (1, 2)
# Circle sketch diameters only import into a view facing the circle, so
# import ShaftDia in a temporary *Top donor view, move it to the side view,
# and delete the donor.
DONOR_CENTER = (0.355, 0.248)
DONOR_KEEP = {"ShaftDia": (0.392, DONOR_CENTER[1])}
PROFILE_DIAMETERS = {"ShaftDia": (0.196, 0.222)}
# Short-span callouts sit outside the witness pair so witnesses stay clear of
# "BOTH ENDS". Template dimension text runs ~2.75 mm per character.
CALLOUT_CHAR_WIDTH = 0.00275
CALLOUT_WITNESS_GAP = 0.003
DOME_TIP_X = SHAFT_RIGHT_X + ARBOR_DOME_HEIGHT * SHEET_SCALE[0] / 1000.0
# The sphere's centre sits on the axis, inside the bar.
DOME_CENTRE_X = DOME_TIP_X - DOME_SPHERE_RADIUS * SHEET_SCALE[0] / 1000.0
# A radial leader runs from the sphere centre to the left end of the underline
# shoulder under "BOTH ENDS" (offset (-14.15, -5.5) mm from text position).
# Placing the shoulder at ~17 deg lands mid-way on the dome's ~35 deg lower arc.
RADIUS_SHOULDER_OFFSET = (-0.01415, -0.0055)
DOME_RADIUS_LEADER_DEG = 17.0
_SHOULDER_X = DOME_TIP_X + 0.020
_SHOULDER_Y = PROFILE_CENTER[1] - (_SHOULDER_X - DOME_CENTRE_X) * math.tan(
    math.radians(DOME_RADIUS_LEADER_DEG)
)

PROFILE_KEEP = {
    "Depth": (PROFILE_CENTER[0], 0.158),
    # Over the north (right-hand) dome, above the bar and right of the tip's
    # witness: a short .X height the "BOTH ENDS" callout makes a 2X statement.
    "DomeHeight": (
        DOME_TIP_X + CALLOUT_WITNESS_GAP + len(DOME_CALLOUT) * CALLOUT_CHAR_WIDTH / 2.0,
        0.206,
    ),
    # Right of the same dome, level with the bar's lower half: the leader
    # runs from the shoulder toward the sphere's centre.
    "DomeRadius": (
        _SHOULDER_X - RADIUS_SHOULDER_OFFSET[0],
        _SHOULDER_Y - RADIUS_SHOULDER_OFFSET[1],
    ),
}
# Ra on the running O.D. (20 cylinder gears and both pedestals). A cylindrical
# flank is a drawing silhouette rather than a model edge, so pick that entity
# type with a straight-up leader so the Ra symbol sits clear above the bar.
FINISH_EDGE = (SHAFT_LEFT_X + 0.038, SHAFT_FLANK_Y)
FINISH_SYMBOL = (FINISH_EDGE[0], 0.206)
# Match note text height; the template default rendered Ra ~8 mm tall.
FINISH_CHAR_HEIGHT = 0.0025
# Set-screw spot lands on the lower flank 5 mm in from the south end, right of
# the length witness; its two rows sit between the bar and the length callout.
SPOT_EDGE = (
    SHAFT_LEFT_X + 0.005,
    PROFILE_CENTER[1] - SHAFT_DIA * SHEET_SCALE[0] / 2000.0,
)
SPOT_NOTE_XY = (SHAFT_LEFT_X + 0.016, PROFILE_CENTER[1] - 0.012)


def _rotate_view(adapter: Any, view: Any, angle: float, *, label: str) -> None:
    """Rotate a placed drawing view about its center and verify it took."""
    ok = adapter._attempt(lambda: setattr(view, "Angle", float(angle)), default=False)
    if ok is False:
        raise RuntimeError(f"failed to rotate {label} drawing view")
    adapter.currentModel.EditRebuild3()
    applied = float(adapter._get_attr_or_call(view, "Angle") or 0.0)
    if abs(math.remainder(applied - angle, 2.0 * math.pi)) > 1e-6:
        raise RuntimeError(
            f"{label} view rotation did not take: {applied:g} rad, expected {angle:g}"
        )


def _move_dimension(
    adapter: Any,
    annotation: Any,
    target: Any,
    text_xy: tuple[float, float],
    *,
    source_view: Any,
) -> Any:
    """Move, never copy, a fitted model dimension and verify its new owner."""
    name = dimension_name(adapter, annotation)
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    if not ddoc.ActivateView(view_name(adapter, source_view)):
        raise RuntimeError(f"{name}: failed to activate source dimension view")
    draw.ClearSelection2(True)
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    selection_name = str(display.GetNameForSelection() or "")
    if not selection_name or not draw.Extension.SelectByID2(
        selection_name, "DIMENSION", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(
            f"failed to select model dimension {name}: {selection_name!r}"
        )
    ddoc.DragModelDimension(view_name(adapter, target), 2, text_xy[0], text_xy[1], 0.0)
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    annotations = [
        _early_bound(item, "IAnnotation")
        for item in (_early_bound(target, "IView").GetAnnotations() or ())
    ]
    matches = [item for item in annotations if dimension_name(adapter, item) == name]
    if len(matches) != 1:
        raise RuntimeError(f"{name}: native dimension did not move into target view")
    return matches[0]


def _set_spherical_reference(adapter: Any, annotation: Any, *, label: str) -> None:
    """Print the dome's model radius as the ASME spherical reference ``(SR.32)``.

    The radius is read-only: a spherical cap of the printed dome height on the
    toleranced diameter already fixes it. Whatever radius prefix the display
    carries is kept behind the ``(S``; the readback proves it stuck (the
    MHA-CH-05 pivot shaft's and MHA-DT-01 crankshaft's domes print the same
    way).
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

    check("open cylinder-gear-shaft source", adapter.open_model(str(SOURCE)))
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
            "Isometric View Note",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
            "Isometric View Note",
        ),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit("dt-cylinder-gear-shaft"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Cylinder Gear Shaft Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "cylinder gear shaft; stationary arbor; turned steel",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    profile = place_view(adapter, str(SOURCE), "*Front", *PROFILE_CENTER, scale=(1, 1))
    donor = place_view(adapter, str(SOURCE), "*Top", *DONOR_CENTER, scale=(1, 1))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    # Rotate before dimension import so Depth lands on the horizontal geometry.
    _rotate_view(adapter, profile, PROFILE_ROTATION, label="profile")
    for view in (profile, iso):
        set_hidden_lines_removed(adapter, view)

    # Donor first: its diameter must exist before it can be re-homed, and the
    # side view's own import then answers for nothing but the length.
    donor_annotations = curate_view_dimensions(
        adapter,
        donor,
        keep=DONOR_KEEP,
        view_label="diameter donor",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    profile_annotations = curate_view_dimensions(
        adapter,
        profile,
        keep=PROFILE_KEEP,
        view_label="profile",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    for annotation in donor_annotations:
        name = dimension_name(adapter, annotation)
        profile_annotations.append(
            _move_dimension(
                adapter,
                annotation,
                profile,
                PROFILE_DIAMETERS[name],
                source_view=donor,
            )
        )
    donor_name = view_name(adapter, donor)
    # The vendor helper currently casts void EditDelete() to false. Verify
    # deletion against the native sheet view collection, not that return value.
    delete_view(adapter, donor)
    if any(view_name(adapter, view) == donor_name for view in iter_views(adapter)):
        raise RuntimeError("failed to delete the empty diameter-donor view")
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them.
    assert_imported_precision(adapter, profile_annotations, DRAWING_PRECISION_BY_NAME)
    # U34b: the arbor is cut to fit between the installed pedestals, so the
    # modelled length prints as a reference value and the callout under it
    # states the requirement.
    length_annotations = [
        annotation
        for annotation in profile_annotations
        if dimension_name(adapter, annotation) == "Depth"
    ]
    if len(length_annotations) != 1:
        raise RuntimeError("profile view does not carry exactly one arbor length")
    set_reference_dimension(adapter, length_annotations[0], label="arbor length")
    set_dimension_callouts(adapter, length_annotations, {"Depth": LENGTH_CALLOUT})
    set_dimension_callouts(
        adapter,
        profile_annotations,
        {"DomeHeight": DOME_CALLOUT, "DomeRadius": DOME_CALLOUT},
    )
    radius_annotations = [
        annotation
        for annotation in profile_annotations
        if dimension_name(adapter, annotation) == "DomeRadius"
    ]
    if len(radius_annotations) != 1:
        raise RuntimeError("profile view does not carry exactly one dome radius")
    _set_spherical_reference(adapter, radius_annotations[0], label="arbor dome radius")
    # Callout above the value so the Ø dimension line below stays clear. The
    # O.D. is bought ground stock, printed as a reference with its stock line.
    shaft_annotations = [
        annotation
        for annotation in profile_annotations
        if dimension_name(adapter, annotation) == "ShaftDia"
    ]
    if len(shaft_annotations) != 1:
        raise RuntimeError("profile view does not carry exactly one arbor diameter")
    set_reference_dimension(
        adapter, shaft_annotations[0], label="arbor diameter", diameter=True
    )
    set_dimension_callouts(
        adapter, profile_annotations, {"ShaftDia": SHAFT_DIA_CALLOUT}, location="above"
    )

    # A bare rectangle does not say which pair of lines is the O.D.; the axis
    # does, and it is what the shop indicates the bar on.  The face pick sits
    # left of the diameter's witness line, clear of every placed annotation.
    add_view_centerline(
        adapter,
        profile,
        face_xy=(PROFILE_CENTER[0] - 0.040, PROFILE_CENTER[1]),
        label="arbor axis centerline",
    )
    add_surface_finish(
        adapter,
        profile,
        edge_xy=FINISH_EDGE,
        entity_type="SILHOUETTE",
        symbol_xy=FINISH_SYMBOL,
        control=surface_finish_by_key(SURFACE_FINISHES, "arbor_bearing"),
        label="arbor bearing finish",
        char_height=FINISH_CHAR_HEIGHT,
    )
    add_attached_note(
        adapter,
        profile,
        text=SPOT_NOTE,
        entity_xy=SPOT_EDGE,
        note_xy=SPOT_NOTE_XY,
        label="arbor set-screw spots",
        entity_type="SILHOUETTE",
    )

    # Left-aligned anchor at x=0.020 clears the 12.7 mm zone margin.
    add_property_linked_note(adapter, "Manufacturing Notes", 0.020, 0.085)
    add_property_linked_note(adapter, "Isometric View Note", 0.298, 0.118)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cylinder Gear Shaft Manufacturing Drawing",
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

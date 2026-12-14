r"""Manufacturing drawing of the cone gears' dividing-head index plate (MHA-DT-03-TL-01).

The sheet prints decimal inch (the part's ``drawing_unit: in``). The face
view (*Front, the counterbored face toward the index arm) at 3:2 carries the
plate diameter, the bore made to the head's hub, the three index circles' bolt-circle
diameters with their counts, the index-hole size once for all 132 holes, and
the mounting holes' size, counterbore and bolt circle. Every size is a model
dimension imported from the part; the counts, EQ SP, the counterbore and the
mates ride the native callout text. A centre mark with extended lines on the
bore gives the vertical centreline each pattern clocks to. The edge view
(*Right) gives the thickness; the shaded isometric sits top right.

The sizes come from the owner's measurements of the stock plate and the head
(#2157); the sheet states the index circles' web shortfall and the screw
counterbores' wall to the bore as plain facts (rule 20).
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

import _telemetry
import dt_cone_gear_tl_index_plate_spec as part
from dt_cone_gear_tl_index_plate_spec import GEOMETRIC_TOLERANCES_IN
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
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
)
from _drawing_gdt import add_feature_control_frame
from _drawing_leaders import set_near_side_diameter
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gear_drawing_entities import visible_circle_edge
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_torus import TorusFace
from _machinist_review_mode import MachinistReviewMode
from _native_axis_datum import add_native_axis_datum
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _session import run_build
from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    dimension_name,
    place_view,
    view_name,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cone_gear_tl_index_plate"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"], pdf=SPEC.outputs["pdf"], png=SPEC.outputs["png"]
)
SLDDRW, PDF, PNG = OUTPUTS.slddrw, OUTPUTS.pdf, OUTPUTS.png

# A Ø3.94 plate: 3:2 keeps the .120 holes and their .06 webs legible while the
# face view leaves room for callouts on both sides.
SHEET_SCALE = (3.0, 2.0)
VIEW_SCALE = (3, 2)
ISO_SCALE = (1, 2)
FACE_CENTER = (0.130, 0.150)
# Third-angle right view, level with the face view.
EDGE_CENTER = (0.300, FACE_CENTER[1])
ISO_CENTER = (0.380, 0.195)
ISO_NOTE_XY = (0.345, 0.150)
# The head's one full naming (RV-03): right of the edge view, above the title
# block (top y ~0.065), its two rows short of the right border.
HEAD_NOTE_XY = (0.315, 0.090)

# Dimension text positions (sheet metres, text centre). The rim is 75 mm
# from centre: index circle and hole callouts sit on the right between the
# face and edge views; plate, bore, and mounting sizes sit left and below.
_FX, _FY = FACE_CENTER
FACE_KEEP = {
    # Below the plate, right of the 3X EQ SP ON callout and left of the title
    # block; its near-side arrow lands on the rim's lower right.
    "PlateDia": (_FX + 0.045, _FY - 0.105),
    part.PRINTED_HOLE: (_FX + 0.110, _FY + 0.098),
    "Ring57Pcd": (_FX + 0.115, _FY + 0.050),
    "Ring51Pcd": (_FX + 0.115, _FY + 0.008),
    # Near-side leader lands at -12.8 deg, clear of the 51X and 3X callouts.
    "Ring24Pcd": (_FX + 0.110, _FY - 0.025),
    # Upper left, its counterbore line (.150 +.010/-.005) below the bore
    # callout's text: the strip left of the rim is too narrow for that line
    # (farm machinist review: past the border and onto the rim), and from
    # below the plate its leader struck datum A's box or crossed the 3X EQ SP
    # ON leader. From here it drops straight onto the upper-left counterbore.
    "MountHoleDia": (_FX - 0.0846, _FY + 0.080),
    # Above the plate so the leader drops onto the bore's upper left, clear of
    # datum A's leader on the lower left.
    "BoreDia": (_FX - 0.030, _FY + 0.100),
    "MountPcd": (_FX - 0.020, _FY - 0.100),
}
# Use single-arrow near-side leaders on concentric diameters to avoid a star
# of crossing diametral lines through the bore centre.
NEAR_SIDE_DIAMETERS = (
    "PlateDia",
    "Ring57Pcd",
    "Ring51Pcd",
    "Ring24Pcd",
    "BoreDia",
    "MountPcd",
)
# Above the edge view's top, clear of its witness lines.
EDGE_KEEP = {"PlateThick": (EDGE_CENTER[0], _FY + 0.090)}

# swCenterMarkStyle_e.swCenterMark_Single; swCenterMarkHandle_e Up/Left/Down/Right.
CENTER_MARK_SINGLE = 2
_CENTER_MARK_HANDLES = (0, 1, 2, 3)
# Each arm runs past the plate's rim (model metres beyond the bore's mark).
CENTRE_LINE_OVERRUN_MM = 3.0

# Owner ruling RV-02 (machinist_exceptions) accepts the BASIC hole circles
# and 132X position frame to datum A. Leader picks hole 20 on the 57-hole
# circle (45 deg off radial so no centre-mark arm sits under the pick); the
# frame sits below the 24-hole circle callout, left of the title block.
_POSITION_HOLE_DEG = 90.0 - 20 * 360.0 / 57
POSITION_FRAME_XY = (0.222, 0.088)

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in
# the spec's model frame: the plate's axis model Z through the origin, the
# back face (seats on the head) at Z0, the front face (the counterbores' side,
# toward the index arm) at Z = THICKNESS. Each index circle is one feature,
# its seed hole on +Y and every hole of the circle among its faces; the three
# mounting holes are one feature each, their counterbores one feature. The
# declarations print nothing. The sheet's one note (the head's naming) is its
# DRAWING_NOTES, which the feature manifest records.
DRAWING_NOTES = part.HEAD_NOTE
_SELF = "draw_dt_cone_gear_tl_index_plate"
_P = part.DRAWING_PRECISION_BY_NAME
_PRINTED = ("GLOBALS", "UNIT", (_SELF, "FACE_KEEP"))
part_metadata(
    model_sources=("__frame__", "GLOBALS"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
    datums={
        part.BORE_DATUM: (
            {"feature": "bore", "surface": "bore cylinder"},
            ("BORE_DATUM", (_SELF, "_position_index_holes")),
        )
    },
)
requirement(
    "back_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("__frame__",)),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
    },
)
# The thickness is the bar's as supplied (owner ruling 2026-11-25, option B).
requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), part.THICKNESS),),
    requirements=("thickness",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": part.THICKNESS},
            ("THICKNESS",),
        ),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
        "thickness": (
            limits(part.THICKNESS, _P["PlateThick"], unit=part.UNIT),
            ("THICKNESS", "UNIT", (_SELF, "EDGE_KEEP")),
        ),
        "thickness_nominal": (part.THICKNESS, ("THICKNESS",)),
        "thickness_from": ("back_face", ((_SELF, "EDGE_KEEP"),)),
        "supplied_thickness_band": (
            [
                part.THICKNESS - part.SUPPLIED_THICKNESS_BAND,
                part.THICKNESS + part.SUPPLIED_THICKNESS_BAND,
            ],
            ("THICKNESS", "SUPPLIED_THICKNESS_BAND"),
        ),
    },
    precision={"thickness": _P["PlateThick"]},
)
requirement(
    "outside",
    kind="outside_cylinder",
    faces=(CylinderFace(part.PLATE_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (limits(part.PLATE_DIA, _P["PlateDia"], unit=part.UNIT), ("PLATE_DIA", *_PRINTED)),
        "nominal_dia": (part.PLATE_DIA, ("PLATE_DIA",)),
        "length_nominal": (part.THICKNESS, ("THICKNESS",)),
    },
    precision={"dia": _P["PlateDia"]},
)
# Datum A: bored to the BS-0 head's plate hub, the hub the gauge (the sheet
# prints no band: it enters with no shake).
requirement(
    "bore",
    kind="bore",
    faces=(CylinderFace(part.BORE_DIA),),
    requirements=("dia_ref", "fit"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia_ref": (part.BORE_DIA, ("BORE_DIA", *_PRINTED)),
        "thru": (True, ("CALLOUTS_BELOW",)),
        "process": ("bore", ("CALLOUTS_BELOW",)),
        "mate": ("BS-0 head plate hub", ("HEAD", "CALLOUTS_BELOW")),
        "mate_dia_nominal": (part.HUB_DIA, ("HUB_DIA",)),
        "fit": ("hub enters, no shake", ("CALLOUTS_BELOW",)),
        "datum": (part.BORE_DATUM, ("BORE_DATUM", (_SELF, "_position_index_holes"))),
        "callout": (part.CALLOUTS_BELOW["BoreDia"], ("CALLOUTS_BELOW",)),
    },
    precision={"dia_ref": _P["BoreDia"]},
)


def _circle_centres(pcd_mm: float, count: int, seed_deg: float) -> list[tuple[float, float]]:
    """Model XY of ``count`` holes equally spaced on ``pcd_mm``, the first at
    ``seed_deg`` (the build's seed hole), anticlockwise."""
    return [
        (
            pcd_mm / 2.0 * math.cos(math.radians(seed_deg + 360.0 * k / count)),
            pcd_mm / 2.0 * math.sin(math.radians(seed_deg + 360.0 * k / count)),
        )
        for k in range(count)
    ]


# Each index circle: its seed hole on +Y, drilled #31 through from the front
# face, the DRILLED HOLES band, its BASIC circle and the position zone to A.
for _count in part.RING_COUNTS:
    _pcd = part.RING_PCDS[_count]
    requirement(
        f"holes_{_count}",
        kind="hole",
        faces=tuple(
            CylinderFace(part.INDEX_HOLE_DIA, contains_x_mm=_x, contains_y_mm=_y)
            for _x, _y in _circle_centres(_pcd, _count, 90.0)
        ),
        requirements=("dia", "position", "web_min"),
        fields={
            "at": ([0.0, _pcd / 2.0, part.THICKNESS], ("RING_PCDS", "THICKNESS")),
            "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
            "dia": (
                drilled_limits(part.INDEX_HOLE_DIA, part.INDEX_HOLE_PLACES, unit=part.UNIT),
                ("INDEX_HOLE_DIA", "INDEX_HOLE_PLACES", "UNIT", (_SELF, "FACE_KEEP")),
            ),
            "nominal_dia": (part.INDEX_HOLE_DIA, ("INDEX_HOLE_DIA",)),
            "thru": (True, ("CALLOUTS_BELOW",)),
            "process": ("drill", ("CALLOUTS_BELOW",)),
            "drill": (part.INDEX_HOLE_DRILL, ("INDEX_HOLE_DRILL", "CALLOUTS_BELOW")),
            "count": (_count, ("RING_COUNTS", "CALLOUTS_ABOVE")),
            "seed_deg": (90.0, ("__frame__",)),
            "circle_dia_nominal": (_pcd, ("RING_PCDS", "BASIC_DIMENSIONS")),
            "circle_dia_basic": (True, ("BASIC_DIMENSIONS",)),
            "position": (part.INDEX_POSITION, ("INDEX_POSITION", "GEOMETRIC_TOLERANCES_IN")),
            "position_datum": (
                part.BORE_DATUM,
                ("BORE_DATUM", (_SELF, "_position_index_holes")),
            ),
            "web_min": (part.WEB_MIN_PRINTED * part.INCH, ("WEB_MIN_PRINTED", "WEB_CALLOUT")),
            "mate": ("BS-0 head index pin", ("HEAD", "CALLOUTS_BELOW")),
            "callout": (
                part.CALLOUTS_BELOW[part.PRINTED_HOLE],
                ("CALLOUTS_BELOW", "PRINTED_HOLE"),
            ),
        },
        precision={"dia": part.INDEX_HOLE_PLACES, "circle_dia_nominal": _P[f"Ring{_count}Pcd"]},
    )
# The three mounting holes, 15/64 drilled through from the front face, on
# their bolt circle at the build's seed angle and the pattern's 120 steps.
_MOUNT_CENTRES = _circle_centres(part.MOUNT_PCD, part.MOUNT_COUNT, part.MOUNT_SEED_DEG)
for _index, (_x, _y) in enumerate(_MOUNT_CENTRES, 1):
    requirement(
        f"mount_hole_{_index}",
        kind="hole",
        faces=(CylinderFace(part.MOUNT_HOLE_DIA, contains_x_mm=_x, contains_y_mm=_y),),
        requirements=("dia", "bolt_circle_dia"),
        fields={
            "at": ([_x, _y, part.THICKNESS], ("MOUNT_PCD", "MOUNT_SEED_DEG", "THICKNESS")),
            "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
            "dia": (
                drilled_limits(part.MOUNT_HOLE_DIA, _P["MountHoleDia"], unit=part.UNIT),
                ("MOUNT_HOLE_DIA", *_PRINTED),
            ),
            "nominal_dia": (part.MOUNT_HOLE_DIA, ("MOUNT_HOLE_DIA",)),
            "thru": (True, ("CALLOUTS_BELOW",)),
            "process": ("drill", ("CALLOUTS_BELOW",)),
            "bolt_circle_dia": (
                limits(part.MOUNT_PCD, _P["MountPcd"], unit=part.UNIT),
                ("MOUNT_PCD", *_PRINTED),
            ),
            "bolt_circle_dia_nominal": (part.MOUNT_PCD, ("MOUNT_PCD",)),
            "angle_deg": (
                (part.MOUNT_SEED_DEG + 360.0 * (_index - 1) / part.MOUNT_COUNT) % 360.0,
                ("MOUNT_SEED_DEG", "MOUNT_COUNT"),
            ),
            "count": (part.MOUNT_COUNT, ("MOUNT_COUNT", "CALLOUTS_ABOVE")),
            "mate": ("BS-0 head screws", ("HEAD", "CALLOUTS_BELOW")),
        },
        precision={"dia": _P["MountHoleDia"], "bolt_circle_dia": _P["MountPcd"]},
    )
# Their counterbores from the front face: the wall, the floor and its corner.
requirement(
    "counterbores",
    kind="counterbore",
    faces=(
        CylinderFace(part.CBORE_DIA),
        PlanarFace((0.0, 0.0, 1.0), part.THICKNESS - part.CBORE_DEPTH),
        TorusFace(part.CBORE_DIA / 2.0 - part.CBORE_FLOOR_R, part.CBORE_FLOOR_R),
    ),
    requirements=("dia", "depth", "floor_r_max", "wall_min"),
    fields={
        "dia": (
            limits(part.CBORE_DIA, part.CBORE_PLACES, unit=part.UNIT),
            ("CBORE_DIA", "CBORE_PLACES", "CBORE_CALLOUT"),
        ),
        "nominal_dia": (part.CBORE_DIA, ("CBORE_DIA",)),
        "depth": (
            limits(
                part.CBORE_DEPTH,
                part.CBORE_DEPTH_PLACES,
                part.CBORE_DEPTH_DEVIATIONS,
                unit=part.UNIT,
            ),
            ("CBORE_DEPTH", "CBORE_DEPTH_DEVIATIONS", "CBORE_CALLOUT"),
        ),
        "depth_nominal": (part.CBORE_DEPTH, ("CBORE_DEPTH",)),
        "depth_from": ("front_face", ("CBORE_CALLOUT",)),
        "floor_r_max": (part.CBORE_FLOOR_R, ("CBORE_FLOOR_R", "CBORE_FLOOR_CALLOUT")),
        "wall_min": (
            part.CBORE_WALL_PRINTED * part.INCH,
            ("CBORE_WALL_PRINTED", "CBORE_WALL_CALLOUT"),
        ),
        "count": (part.MOUNT_COUNT, ("MOUNT_COUNT", "CALLOUTS_ABOVE")),
        "of": (
            [f"mount_hole_{k}" for k in range(1, part.MOUNT_COUNT + 1)],
            ("MOUNT_COUNT",),
        ),
        "callout": (part.CBORE_CALLOUT, ("CBORE_CALLOUT",)),
    },
    precision={"dia": part.CBORE_PLACES, "depth": part.CBORE_DEPTH_PLACES},
)


@_telemetry.traced("drawing.index_plate_bore_centre_mark")
def _centre_mark_bore(adapter: Any, view: Any) -> None:
    """Centre-mark the bore with lines extended past the rim: the vertical
    centreline that one hole of every pattern sits on (draw_dt_cone_gear's
    bore mark, with its arms shown)."""
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    name = view_name(adapter, view)
    if not ddoc.ActivateView(name):
        raise RuntimeError(f"failed to activate the face view {name!r}")
    draw.ClearSelection2(True)
    pick = model_point_in_view(
        adapter,
        view,
        (-part.BORE_DIA / 2000.0, 0.0, part.THICKNESS / 1000.0),
        label="bore rim -X point",
    )
    extension = _early_bound(draw.Extension, "IModelDocExtension")
    if not extension.SelectByID2(
        "", "EDGE", pick[0], pick[1], 0.0, False, 0, null_callout(), 0
    ):
        raise RuntimeError("failed to select the bore rim")
    mark = ddoc.InsertCenterMark3(CENTER_MARK_SINGLE, False, False)
    draw.ClearSelection2(True)
    if mark is None:
        raise RuntimeError("failed to centre-mark the bore")
    mark = _early_bound(mark, "ICenterMark")
    mark.UseDocDisplaySettings = False
    mark.ShowLines = True
    arm = (part.PLATE_DIA - part.BORE_DIA) / 2000.0 + CENTRE_LINE_OVERRUN_MM / 1000.0
    for handle in _CENTER_MARK_HANDLES:
        if not mark.SetExtendedLength(0, handle, arm):
            raise RuntimeError(f"bore centre mark arm {handle} did not extend")
    if bool(mark.UseDocDisplaySettings) or not bool(mark.ShowLines):
        raise RuntimeError("bore centre mark lost its extended lines")
    _telemetry.success(
        "bore centre mark arms: "
        + ", ".join(
            f"{float(mark.GetExtendedLength(0, h)):.4f}" for h in _CENTER_MARK_HANDLES
        )
    )


@_telemetry.traced("drawing.index_plate_position")
def _position_index_holes(adapter: Any, view: Any) -> None:
    """Datum A on the bore; every index hole's position zone to it."""
    add_native_axis_datum(
        adapter,
        view,
        entity=visible_circle_edge(adapter, view, part.BORE_DIA),
        source_path=SOURCE,
        radius_m=part.BORE_DIA / 2000.0,
        datum=part.BORE_DATUM,
        label="index plate bore axis",
        stability_tolerance_m=0.0001,
    )
    centre = math.radians(_POSITION_HOLE_DEG)
    rim = centre - math.pi / 4.0
    pcd_r = part.RING_PCDS[57] / 2.0
    hole_r = part.INDEX_HOLE_DIA / 2.0
    landing = model_point_in_view(
        adapter,
        view,
        (
            (pcd_r * math.cos(centre) + hole_r * math.cos(rim)) / 1000.0,
            (pcd_r * math.sin(centre) + hole_r * math.sin(rim)) / 1000.0,
            part.THICKNESS / 1000.0,
        ),
        label="57-hole circle hole 20 rim",
    )
    add_feature_control_frame(
        adapter,
        view,
        edge_xy=landing,
        frame_xy=POSITION_FRAME_XY,
        characteristic="position",
        tolerance=GEOMETRIC_TOLERANCES_IN["index-hole position"],
        datums=(part.BORE_DATUM,),
        diameter=True,
        quantity=f"{part.HOLE_COUNT}X",
        label="index-hole position",
    )


def _assert_basic_dimensions(
    adapter: Any, annotations: list[Any], names: frozenset[str]
) -> None:
    """Prove imported BASIC dimensions arrived BASIC from the saved part."""
    remaining = set(names)
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name not in remaining:
            continue
        display = _early_bound(
            _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(),
            "IDisplayDimension",
        )
        model_dimension = _early_bound(display.GetDimension2(0), "IDimension")
        if model_dimension is None or int(model_dimension.GetToleranceType()) != 1:
            raise RuntimeError(f"{name}: imported dimension is not BASIC on the saved part")
        below_text = str(display.GetText(4) or "")
        if below_text:
            raise RuntimeError(f"{name} BASIC dimension retained below-text {below_text!r}")
        remaining.remove(name)
    if remaining:
        raise RuntimeError(f"BASIC dimensions missing from sheet: {sorted(remaining)}")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source index plate missing: {SOURCE}")
    check("open index plate", adapter.open_model(str(SOURCE)))
    required = (
        "Number",
        "Material Specification",
        "Finish",
        "Quantity",
        "Isometric View Note",
    )
    read_required_properties(
        adapter.currentModel, ("Revision", "Title", *required), required=required
    )
    drawing, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part.UNIT,
    )
    stamp_drawing_summary(
        adapter,
        drawing,
        {
            0: "Cone Gear Dividing Head Index Plate Drawing",
            1: "Harmonic Analyzer shop tooling drawing",
            2: "Harmonic Analyzer Project",
            3: "BS-0 dividing head index plate; 57, 51 and 24 holes; MHA-DT-03-TL-01",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    face = place_view(adapter, str(SOURCE), "*Front", *FACE_CENTER, scale=VIEW_SCALE)
    edge = place_view(adapter, str(SOURCE), "*Right", *EDGE_CENTER, scale=VIEW_SCALE)
    # finalize_drawing shades the pictorial isometric with edges.
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    annotations: list[Any] = []
    for view, keep, label in (
        (face, FACE_KEEP, "face view"),
        (edge, EDGE_KEEP, "edge view"),
    ):
        set_hidden_lines_removed(adapter, view)
        annotations += curate_view_dimensions(
            adapter,
            view,
            keep=keep,
            view_label=label,
            dimensions_by_feature=part.DRAWING_DIMENSIONS,
        )
    set_hidden_lines_removed(adapter, iso)
    set_dimension_callouts(adapter, annotations, part.CALLOUTS_ABOVE, location="above")
    set_dimension_callouts(adapter, annotations, part.CALLOUTS_BELOW)
    assert_imported_precision(adapter, annotations, part.DRAWING_PRECISION_BY_NAME)
    _assert_basic_dimensions(adapter, annotations, part.BASIC_DIMENSIONS)
    for name in NEAR_SIDE_DIAMETERS:
        matches = [a for a in annotations if dimension_name(adapter, a) == name]
        if len(matches) != 1:
            raise RuntimeError(f"expected one {name} dimension, found {len(matches)}")
        set_near_side_diameter(matches[0], f"index plate {name}")
    rebuild_drawing(adapter, label="index plate near-side diameters")
    _centre_mark_bore(adapter, face)
    _position_index_holes(adapter, face)
    for view in (face, edge, iso):
        set_hidden_lines_removed(adapter, view)
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    add_note(adapter, part.HEAD_NOTE, *HEAD_NOTE_XY)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cone Gear Dividing Head Index Plate Drawing",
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

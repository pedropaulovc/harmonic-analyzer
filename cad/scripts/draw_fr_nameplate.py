r"""Create the curated machinist drawing for the etched brass nameplate (#628).

The SLDPRT remains authoritative.  This recipe supplies only the nameplate's
views, dimension layout, section and hole callout; sheet/template and export
behaviour lives in ``_drawing_common``.

One B sheet at 2:1: the decorated face (front) carries the outline's width
and height and each screw hole's station from its two adjacent edges; the
edge view (right) carries the plate thickness; section A-A, a short cut
across the left border and the start of the etched field, carries the
field's depth below the decorated face as its limits.  Every dimension is a
model dimension imported with the places the part authored (the outline's
and the depth's from the part's hidden reference sketches,
``fr_nameplate_drawing_spec``).  The outline and the etch resist are the
vendored DXF the release bundle carries
(``fr_nameplate_drawing_spec.MANUFACTURING_NOTES`` names it).
The base's seats are spotted through this plate at assembly, so no datums.

Run with SolidWorks open::

    uv run python cad\scripts\draw_fr_nameplate.py fr-nameplate
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    dimension_name,
    place_view,
    view_name,
)

from _check import check
from _com import _early_bound
import _config
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_edges import ViewEdges, scan_view_edges
from _drawing_hidden_sketches import curate_view_dimensions, part_sketches_shown
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _section_axis import position_section_caption
from _session import run_build
import _telemetry
from fr_nameplate_drawing_spec import (
    DIMENSION_PREFIXES,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    FIELD_DEPTH,
    FLOOR_MINIMUM_NOTE,
    SCREW_ENGAGEMENT_NOTE,
    SCREW_HOLE_DIA,
    SECTION_CALLOUTS,
    SECTION_FIELD_X,
    SECTION_REFERENCE,
    SECTION_Y,
)
from _part_properties import part_drawing_unit
from fr_nameplate_spec import PLATE_HEIGHT, PLATE_THICKNESS, PLATE_WIDTH, SCREW_XY
from fr_nameplate_drawing_spec import (
    FIELD_DEPTH_LIMITS,
    HOLE_EDGE_STATIONS,
    MANUFACTURING_NOTES,
    OUTLINE_DXF_NAME,
    UNIT,
)
from _dxf_text import read_lwpolylines
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _paths import REFERENCES_DIR
from _printed_limits import drilled_limits, limits

# --- Traveler feature declarations (export_features; prechips drilled_block) ---
# Plate-local frame: X along the 3.95 width, Y the 1.79 height from the
# outline's lower-left, the decorated face at Z0 and the sheet's back at
# -thickness. The outline is the release DXF's traced loop, already in
# plate-local mm: its vertices are the feature's polyline, which the CNC
# recipe profiles.
DRAWING_NOTES = MANUFACTURING_NOTES
_P = DRAWING_PRECISION_BY_NAME
_OUTLINE_TEXT = (REFERENCES_DIR / OUTLINE_DXF_NAME).read_text(encoding="ascii")
_OUTLINE_LOOP = read_lwpolylines(_OUTLINE_TEXT[_OUTLINE_TEXT.find("\nENTITIES\n") :])[0][0]


def _outline_walls() -> tuple[PlanarFace, ...]:
    """One wall per edge of the traced loop: its outward normal and offset."""
    ring = list(_OUTLINE_LOOP)
    edges = list(zip(ring, ring[1:] + ring[:1]))
    sign = 1.0 if sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in edges) > 0 else -1.0
    walls = []
    for (x0, y0), (x1, y1) in edges:
        length = math.hypot(x1 - x0, y1 - y0)
        if length == 0.0:  # the loop's closing vertex repeats its first
            continue
        nx, ny = sign * (y1 - y0) / length, -sign * (x1 - x0) / length
        walls.append(
            PlanarFace(
                (nx, ny, 0.0), nx * x0 + ny * y0, contains_x_mm=(x0 + x1) / 2.0,
                tolerance_mm=0.01,
            )
        )
    return tuple(walls)


part_metadata(
    model_sources=("PLATE_WIDTH", "PLATE_HEIGHT", "PLATE_THICKNESS"),
    precision_sources=(("fr_nameplate_drawing_spec", "DRAWING_PRECISION_BY_NAME"),),
)
requirement(
    "face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), 0.0),),
    requirements=("plane",),
    fields={"plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("PLATE_THICKNESS",))},
)
requirement(
    "back",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), PLATE_THICKNESS),),
    requirements=("plane", "thickness"),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": -PLATE_THICKNESS},
            ("PLATE_THICKNESS",),
        ),
        "thickness": (
            limits(PLATE_THICKNESS, _P["PlateThick"], unit=UNIT),
            ("PLATE_THICKNESS", "PLATE_THICKNESS_PRECISION"),
        ),
        "thickness_nominal": (PLATE_THICKNESS, ("PLATE_THICKNESS",)),
    },
    precision={"thickness": _P["PlateThick"]},
)
requirement(
    "outline",
    kind="profile",
    faces=_outline_walls(),
    requirements=("width", "height"),
    fields={
        "width": (limits(PLATE_WIDTH, _P["PlateWidth"], unit=UNIT), ("PLATE_WIDTH",)),
        "width_nominal": (PLATE_WIDTH, ("PLATE_WIDTH",)),
        "height": (limits(PLATE_HEIGHT, _P["PlateHeight"], unit=UNIT), ("PLATE_HEIGHT",)),
        "height_nominal": (PLATE_HEIGHT, ("PLATE_HEIGHT",)),
        "polyline": (
            [[round(x, 6), round(y, 6)] for x, y in _OUTLINE_LOOP],
            (("fr_nameplate_drawing_spec", "OUTLINE_DXF_NAME"),),
        ),
        "corners": (
            [[x, y, 0.0] for x in (0.0, PLATE_WIDTH) for y in (0.0, PLATE_HEIGHT)],
            ("PLATE_WIDTH", "PLATE_HEIGHT"),
        ),
    },
    precision={"width": _P["PlateWidth"], "height": _P["PlateHeight"]},
)
requirement(
    "field",
    kind="profile",
    faces=(PlanarFace((0.0, 0.0, 1.0), -FIELD_DEPTH),),
    requirements=("depth",),
    fields={
        "depth": (list(FIELD_DEPTH_LIMITS), (("fr_nameplate_drawing_spec", "FIELD_DEPTH_LIMITS"),)),
        "depth_nominal": (FIELD_DEPTH, (("fr_nameplate_drawing_spec", "FIELD_DEPTH"),)),
        "process": ("acid etched", (("fr_nameplate_drawing_spec", "MANUFACTURING_NOTES"),)),
    },
    precision={"depth": _P["FieldDepth"]},
)
for _n, (_hx, _hy) in enumerate(SCREW_XY, 1):
    requirement(
        f"hole_{_n}",
        kind="hole",
        faces=(CylinderFace(SCREW_HOLE_DIA, contains_x_mm=_hx, contains_y_mm=_hy),),
        requirements=("dia", "thru", "edge_x", "edge_y"),
        fields={
            "at": ([_hx, _hy, 0.0], ("SCREW_XY",)),
            "axis": ([0.0, 0.0, -1.0], ("SCREW_XY",)),
            "dia": (
                drilled_limits(SCREW_HOLE_DIA, 3, unit=UNIT),
                (("fr_nameplate_drawing_spec", "SCREW_HOLE_DIA"),),
            ),
            "nominal_dia": (SCREW_HOLE_DIA, (("fr_nameplate_drawing_spec", "SCREW_HOLE_DIA"),)),
            "process": ("drill", (("fr_nameplate_drawing_spec", "SCREW_HOLE_DIA"),)),
            "thru": (True, ("PLATE_THICKNESS",)),
            "edge_x": (
                limits(HOLE_EDGE_STATIONS["left"], _P["S0X"], unit=UNIT),
                (("fr_nameplate_drawing_spec", "HOLE_EDGE_STATIONS"),),
            ),
            "edge_x_nominal": (
                HOLE_EDGE_STATIONS["left"],
                (("fr_nameplate_drawing_spec", "HOLE_EDGE_STATIONS"),),
            ),
            "edge_y": (
                limits(HOLE_EDGE_STATIONS["bottom"], _P["S0Z"], unit=UNIT),
                (("fr_nameplate_drawing_spec", "HOLE_EDGE_STATIONS"),),
            ),
            "edge_y_nominal": (
                HOLE_EDGE_STATIONS["bottom"],
                (("fr_nameplate_drawing_spec", "HOLE_EDGE_STATIONS"),),
            ),
        },
        precision={"dia": 3, "edge_x": _P["S0X"], "edge_y": _P["S0Z"]},
    )

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["fr_nameplate"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)

SHEET_SCALE = (2.0, 1.0)
VIEW_SCALE = (2, 1)
ISO_SCALE = (1, 1)
SECTION_SCALE = (8, 1)
SECTION_LABEL = "A"
_M_PER_MM = SHEET_SCALE[0] / SHEET_SCALE[1] / 1000.0

# Sheet layout (m). At 2:1 the face spans 200.7 x 90.9 mm (x 0.050..0.251,
# y 0.125..0.215). Third-angle: .063 edge view sits right, isometric top-right,
# removed section A-A bottom-right above the title block, notes bottom-left.
FRONT_CENTER = (0.150, 0.170)
RIGHT_CENTER = (0.276, 0.170)
ISO_CENTER = (0.366, 0.222)
ISO_NOTE_XY = (0.330, 0.183)
NOTES_XY = (0.030, 0.085)
# Stated worst-case minimums (fr-nameplate RV-05, RV-03) sit below the DXF
# notes in the bottom-left, referencing the screw and receiver drawing numbers.
_SCREW_NUMBER = _config.parts("sh-vn-brass-fillister-screw")["number"]
_BASE_NUMBER = _config.parts("fr-harmonic-base")["number"]
MINIMUM_NOTES = "\n".join(
    (FLOOR_MINIMUM_NOTE, f"{_SCREW_NUMBER} {SCREW_ENGAGEMENT_NOTE} IN {_BASE_NUMBER}")
)
MINIMUM_NOTES_XY = (0.030, 0.066)
# The thickness is stock with no band of its own, so it carries no reason.
# The field depth names its feature only (SECTION_CALLOUTS): its limits are
# the owner's etch depth (fr-nameplate RV-07).
SECTION_CENTER = (0.350, 0.115)
# The native caption's top centre, clear below the crop.
SECTION_CAPTION_XY = (0.288, 0.089)


def _front_xy(x_mm: float, y_mm: float) -> tuple[float, float]:
    """Sheet point of a plate-face point in the front view (2:1, bbox-centred)."""
    return (
        FRONT_CENTER[0] + (x_mm - PLATE_WIDTH / 2.0) * _M_PER_MM,
        FRONT_CENTER[1] + (y_mm - PLATE_HEIGHT / 2.0) * _M_PER_MM,
    )


_LEFT, _BOTTOM = _front_xy(0.0, 0.0)
_RIGHT, _TOP = _front_xy(PLATE_WIDTH, PLATE_HEIGHT)

# The hole callout hangs on the top-left hole (SCREW_XY runs bottom-left,
# bottom-right, top-left, top-right) and rises to its text above the plate.
TOP_LEFT = SCREW_XY[2]
HOLE_R = SCREW_HOLE_DIA / 2.0

# Front view model dimensions: S0X/S0Z locate the bottom-left hole from the
# lower-left corner; FaceReference gives plate width/height and 2X right/top
# hole stations. Edge view carries plate thickness with text placed left of the
# left arrow tail (the 3.2 mm width is too narrow for centered digits).
FRONT_KEEP = {
    "S0X": (_LEFT + 0.025, _BOTTOM - 0.012),
    "S0Z": (_LEFT - 0.010, _BOTTOM + 0.018),
    "PlateWidth": (FRONT_CENTER[0], _BOTTOM - 0.022),
    # Offset left so its line clears both "2X" station texts.
    "PlateHeight": (_LEFT - 0.029, FRONT_CENTER[1]),
    "RightHoleStation": (_RIGHT - 0.022, _BOTTOM - 0.012),
    "TopHoleStation": (_LEFT - 0.010, _TOP - 0.024),
}
RIGHT_KEEP = {"PlateThick": (RIGHT_CENTER[0] - 0.016, _TOP + 0.012)}
HOLE_CALLOUT_XY = (_LEFT + 0.045, _TOP + 0.021)
# The native Hole Wizard diameter prints .XXX (.120), like the pilot's.
HOLE_CALLOUT_PRECISION = {"hw-diam": 3}
# Fit-up route under the hole size row: MHA-FR-01 #4-40 taps are spotted
# through this plate at assembly (owner-ratified fr-harmonic-base RV-01).
HOLE_CALLOUT_ROUTE = f"{_BASE_NUMBER} TAPS SPOTTED THROUGH AT ASSEMBLY"


def _hole_rim_edge(edges: ViewEdges, hole: tuple[float, float]) -> Any:
    """The visible rim circle of ``hole`` in the face view, picked by entity.

    A coordinate pick on the rim took a head-mark slot edge instead (r1 leaf,
    worker 10, 2026-10-14: AddHoleCallout2 refused the EngravingCut line), so
    the callout's edge is the scanned circle of the hole's own radius and
    centre; of its face and back rims, the decorated-face one (highest z).
    """
    rims = [
        item
        for item in edges.circles
        if abs(item.circle[6] - HOLE_R) < 0.01
        and math.dist(item.circle[:2], hole) < 0.02
    ]
    if not rims:
        raise RuntimeError(
            f"no visible r={HOLE_R:g} rim at {hole} in the {edges.label!r} scan; "
            f"{len(edges.circles)} circles: "
            + "; ".join(
                f"({item.circle[0]:.3f}, {item.circle[1]:.3f}, "
                f"{item.circle[2]:.3f}) r={item.circle[6]:.3f}"
                for item in edges.circles
            )
        )
    return max(rims, key=lambda item: item.circle[2]).edge


# Partial section A-A at SECTION_Y (between CHICAGO and the scroll ornament):
# starts SECTION_OVERRUN outside the left edge so the arrow and letter clear
# the plate, and ends SECTION_FIELD_RUN into the etched field. Removed section
# is cropped to SECTION_CROP (raised border x 0..3.60 and etched field) and
# carries SectionReference's FieldDepth above the cut.
SECTION_OVERRUN = 3.0
SECTION_FIELD_RUN = 2.0
SECTION_CROP = ((-0.6, 0.6), (8.0, -(PLATE_THICKNESS + 0.6)))
SECTION_X_START = -SECTION_OVERRUN
SECTION_X_END = SECTION_CROP[1][0] + SECTION_FIELD_RUN
_SECTION_CROP_CENTER = (
    (SECTION_CROP[0][0] + SECTION_CROP[1][0]) / 2.0,
    (SECTION_CROP[0][1] + SECTION_CROP[1][1]) / 2.0,
)
_SECTION_M_PER_MM = SECTION_SCALE[0] / SECTION_SCALE[1] / 1000.0
# Thin long-break line (single Z at mid-thickness) marks the cropped right edge
# across the cut from field floor to back face, overrunning by _SECTION_BREAK_OVERRUN.
_SECTION_BREAK_X = SECTION_CROP[1][0]
_SECTION_BREAK_OVERRUN = 0.35
_SECTION_BREAK_MID = -(FIELD_DEPTH + PLATE_THICKNESS) / 2.0
SECTION_BREAK = (
    (_SECTION_BREAK_X, -FIELD_DEPTH + _SECTION_BREAK_OVERRUN),
    (_SECTION_BREAK_X, _SECTION_BREAK_MID + 0.3),
    (_SECTION_BREAK_X + 0.25, _SECTION_BREAK_MID + 0.15),
    (_SECTION_BREAK_X - 0.25, _SECTION_BREAK_MID - 0.15),
    (_SECTION_BREAK_X, _SECTION_BREAK_MID - 0.3),
    (_SECTION_BREAK_X, -PLATE_THICKNESS - _SECTION_BREAK_OVERRUN),
)


def _section_xy(x_mm: float, z_mm: float) -> tuple[float, float]:
    """Sheet point of a cut-plane point (plate x, z) in section A-A."""
    return (
        SECTION_CENTER[0] + (x_mm - _SECTION_CROP_CENTER[0]) * _SECTION_M_PER_MM,
        SECTION_CENTER[1] + (z_mm - _SECTION_CROP_CENTER[1]) * _SECTION_M_PER_MM,
    )


# SectionReference's depth on its dimension line from the face, its block
# (the two limits and the callout row) above its leader shelf at the face.
SECTION_KEEP = {"FieldDepth": _section_xy(SECTION_FIELD_X, 1.7)}


def _mm_to_m(point: tuple[float, ...]) -> tuple[float, ...]:
    return tuple(value / 1000.0 for value in point)


def _set_prefix(display: Any, prefix: str, *, label: str) -> None:
    """Write a native dimension prefix and read it back."""
    display = _early_bound(display, "IDisplayDimension")
    display.SetText(1, prefix)  # swDimensionTextPrefix
    if str(display.GetText(1) or "") != prefix:
        raise RuntimeError(f"{label}: dimension prefix {prefix!r} did not persist")


def _append_hole_callout_row(display: Any, row: str, *, label: str) -> None:
    """Add ``row`` under a native hole callout's format text, keeping its
    Hole Wizard variables live: the row joins the prefix DEFINITION (5), the
    compartment add_native_hole_callout's process prefix also writes."""
    display = _early_bound(display, "IDisplayDimension")
    existing = str(display.GetText(5) or "")  # swDimensionTextPrefixDefinition
    if not existing.strip() or row in existing:
        raise RuntimeError(f"{label}: hole callout format text {existing!r} cannot take {row!r}")
    definition = f"{existing.rstrip()}\n{row}"
    display.SetText(1, definition)  # swDimensionTextPrefix
    if str(display.GetText(5) or "") != definition:
        raise RuntimeError(f"{label}: hole callout row did not persist: {display.GetText(5)!r}")


def _set_dimension_prefixes(
    adapter: Any, annotations: list[Any], prefixes: dict[str, str]
) -> None:
    """Write a native prefix on named imported dimensions and read it back."""
    remaining = dict(prefixes)
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        prefix = remaining.pop(name, None)
        if prefix is None:
            continue
        _set_prefix(annotation.GetSpecificAnnotation(), prefix, label=name)
    if remaining:
        raise RuntimeError(f"dimension prefixes not applied: {sorted(remaining)}")


def _orient_section(adapter: Any, view: Any) -> None:
    """Cut faces only, plate X to the right and the decorated face (+Z) up."""
    view = _early_bound(view, "IView")
    section = _early_bound(view.GetSection(), "IDrSection")
    section.SetDisplayOnlySurfaceCut(True)
    rebuild_drawing(adapter, label="section A-A cut surface")
    if not section.GetDisplayOnlySurfaceCut() or not section.GetPartialSection():
        raise RuntimeError("section A-A must be a removed, cut-surface-only section")

    def axes() -> tuple[tuple[float, float], tuple[float, float]]:
        origin, east, up = model_points_in_view(
            adapter,
            view,
            [(0.0, 0.0, 0.0), (0.001, 0.0, 0.0), (0.0, 0.0, 0.001)],
            label="section A-A orientation",
        )
        return (
            (east[0] - origin[0], east[1] - origin[1]),
            (up[0] - origin[0], up[1] - origin[1]),
        )

    horizontal, vertical = axes()
    if horizontal[0] * vertical[1] - horizontal[1] * vertical[0] < 0.0:
        reversed_cut = not bool(section.GetReversedCutDirection())
        section.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label="section A-A cut direction")
        if bool(section.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("section A-A cut direction did not persist")
        horizontal, vertical = axes()
    view.Angle = float(view.Angle) - math.atan2(horizontal[1], horizontal[0])
    rebuild_drawing(adapter, label="section A-A angle")
    horizontal, vertical = axes()
    if (
        horizontal[0] <= 0.0
        or abs(horizontal[1]) > 1e-8
        or vertical[1] <= 0.0
        or abs(vertical[0]) > 1e-8
    ):
        raise RuntimeError(
            f"section A-A orientation did not persist: {horizontal=}, {vertical=}"
        )


def _crop_section(adapter: Any, view: Any) -> None:
    """Crop A-A to SECTION_CROP: the border and the etched field's start.

    The partial cut spans the short cutting line (about 104 mm at 8:1); the
    fence is a rectangle sketched in the section's own sketch round the
    projected crop corners (``draw_fr_rocker_arm_support._crop_view_b_to_rail``'s
    sequence), with no crop outline, so the cut face simply stops on the field.
    """
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    view = _early_bound(view, "IView")
    rebuild_drawing(adapter, label="section A-A before crop")
    sheet_corners = model_points_in_view(
        adapter,
        view,
        [_mm_to_m((x, SECTION_Y, z)) for x, z in SECTION_CROP],
        label="section A-A crop corners",
    )
    if not ddoc.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate section A-A for its crop")
    draw.ClearSelection2(True)
    before = tuple(float(value) for value in view.GetOutline())
    sketch = _early_bound(view.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    corners = []
    for x, y in sheet_corners:
        point = _early_bound(
            math_utility.CreatePoint(double_array([float(x), float(y), 0.0])),
            "IMathPoint",
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        corners.append(tuple(float(value) for value in projected.ArrayData))
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    segments = tuple(
        sketch_manager.CreateCornerRectangle(*corners[0], *corners[1]) or ()
    )
    if len(segments) != 4:
        raise RuntimeError(f"section A-A crop fence has {len(segments)} segments")
    for segment in segments:
        if not _early_bound(segment, "ISketchSegment").Select4(True, None):
            raise RuntimeError("failed to select the section A-A crop fence")
    # Crop2(jagged, no outline, intensity) returns swCropViewErrors_e; 1 is
    # NoError.
    status = int(view.Crop2(False, True, 0))
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="section A-A crop")
    view.UpdateViewDisplayGeometry()
    outline = tuple(float(value) for value in view.GetOutline())
    _telemetry.info(
        f"section A-A Crop2 status {status}: outline {before!r} -> {outline!r}, "
        f"fence corners {sheet_corners!r}"
    )
    # SolidWorks pads the cropped outline past the crop fence; verify the shrink.
    width = (SECTION_CROP[1][0] - SECTION_CROP[0][0]) * _SECTION_M_PER_MM
    if (
        status != 1
        or not bool(view.IsCropped())
        or outline[2] - outline[0] > width + 0.025
        or outline[2] - outline[0] >= before[2] - before[0]
    ):
        raise RuntimeError(
            f"section A-A did not crop to {width * 1000.0:.1f} mm: status {status}, "
            f"outline {before!r} -> {outline!r}"
        )


def _sketch_section_break(adapter: Any, view: Any) -> None:
    """Draw SECTION_BREAK into A-A's own sketch as thin lines.

    Projected like the crop fence (model point -> sheet -> the view sketch's
    ModelToSketchTransform). AddToDB keeps sketch inference from snapping the
    short Z segments onto the cut face's edges.
    """
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    view = _early_bound(view, "IView")
    sheet_points = model_points_in_view(
        adapter,
        view,
        [_mm_to_m((x, SECTION_Y, z)) for x, z in SECTION_BREAK],
        label="section A-A break line",
    )
    if not ddoc.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate section A-A for its break line")
    draw.ClearSelection2(True)
    sketch = _early_bound(view.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in sheet_points:
        point = _early_bound(
            math_utility.CreatePoint(double_array([float(x), float(y), 0.0])),
            "IMathPoint",
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    try:
        for index in range(len(points) - 1):
            if sketch_manager.CreateLine(*points[index], *points[index + 1]) is None:
                raise RuntimeError(f"section A-A break line segment {index} failed")
    finally:
        sketch_manager.AddToDB = previous_add_to_db
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="section A-A break line")


def _place_crop_on_center(adapter: Any, view: Any) -> None:
    """Move A-A so the crop's centre (a cut-plane point) lands on SECTION_CENTER.

    Placed by a projected model point, not the outline, so every text
    position ``_section_xy`` derives holds whatever margin the outline adds.
    """
    view = _early_bound(view, "IView")
    point = _mm_to_m((_SECTION_CROP_CENTER[0], SECTION_Y, _SECTION_CROP_CENTER[1]))
    for _attempt in range(3):
        (center,) = model_points_in_view(
            adapter, view, [point], label="section A-A crop centre"
        )
        if math.dist(center, SECTION_CENTER) < 1e-5:
            return
        position = tuple(float(value) for value in view.Position)
        moved = [
            position[axis] + SECTION_CENTER[axis] - center[axis] for axis in range(2)
        ]
        if not view.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to position section A-A")
        rebuild_drawing(adapter, label="place section A-A")
    raise RuntimeError(f"section A-A crop centre did not settle on {SECTION_CENTER!r}")


def _section(adapter: Any, front: Any) -> Any:
    """Section A-A across the plate, cropped to the left border and field."""
    line = model_points_in_view(
        adapter,
        front,
        [
            _mm_to_m((SECTION_X_START, SECTION_Y, 0.0)),
            _mm_to_m((SECTION_X_END, SECTION_Y, 0.0)),
        ],
        label="section A-A line",
    )
    view = create_section_view(
        adapter,
        front,
        line_start=line[0],
        line_end=line[1],
        view_xy=SECTION_CENTER,
        section_label=SECTION_LABEL,
        scale=SECTION_SCALE,
        partial=True,
        label="nameplate etched field depth",
    )
    view = _early_bound(view, "IView")
    view.UseParentScale = False
    view.ScaleRatio = double_array([float(value) for value in SECTION_SCALE])
    _orient_section(adapter, view)
    set_hidden_lines_removed(adapter, view)
    ratio = tuple(float(value) for value in view.ScaleRatio)
    if bool(view.UseParentScale) or ratio != tuple(float(v) for v in SECTION_SCALE):
        raise RuntimeError(f"section A-A must keep its own {SECTION_SCALE} scale")
    _crop_section(adapter, view)
    _place_crop_on_center(adapter, view)
    _sketch_section_break(adapter, view)
    position_section_caption(
        adapter, view, SECTION_CAPTION_XY, label="nameplate section A-A"
    )
    return view


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open nameplate source", adapter.open_model(str(SOURCE)))
    source_model = adapter.currentModel
    properties = (
        "Number",
        "Revision",
        "Title",
        "Material Specification",
        "Finish",
        "Quantity",
        "Manufacturing Notes",
        "Isometric View Note",
    )
    read_required_properties(
        source_model,
        properties,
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
        unit=part_drawing_unit("fr-nameplate"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Nameplate Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "etched brass nameplate; manufacturing drawing",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # Explicit per-view scale prevents auto-scaling that shifts coordinate picks.
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=VIEW_SCALE)
    right = place_view(adapter, str(SOURCE), "*Right", *RIGHT_CENTER, scale=VIEW_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    for view in (front, right, iso):
        set_hidden_lines_removed(adapter, view)

    # Decimal places are authored on the part; verify import preserved them.
    annotations = [
        *curate_view_dimensions(
            adapter,
            front,
            keep=FRONT_KEEP,
            view_label="front",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
        *curate_view_dimensions(
            adapter,
            right,
            keep=RIGHT_KEEP,
            view_label="right",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
    ]
    _set_dimension_prefixes(adapter, annotations, DIMENSION_PREFIXES)

    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to front view")
    # The native callout alone, 4X Ø.120 THRU: size first, its process the
    # title block's DRILLED HOLES row (rule 26: no process word ahead of it).
    holes = add_native_hole_callout(
        adapter,
        front,
        edge=_hole_rim_edge(scan_view_edges(front, label="front"), TOP_LEFT),
        callout_xy=HOLE_CALLOUT_XY,
        label="nameplate screw holes",
    )
    set_hole_callout_precision(
        holes, HOLE_CALLOUT_PRECISION, label="nameplate screw holes"
    )
    _append_hole_callout_row(holes, HOLE_CALLOUT_ROUTE, label="nameplate screw holes")

    # SectionReference lies in A-A's cutting plane, saved hidden: a derived
    # view takes it from the part as it stands when it is cut and selects it
    # through its base view, so the section is cut and curated while the part
    # shows it (the pen v-block's recipe).
    with part_sketches_shown(
        adapter,
        source_model,
        (SECTION_REFERENCE,),
        label="section A-A references",
        base_view=front,
    ):
        section = _section(adapter, front)
        depths = curate_view_dimensions(
            adapter,
            section,
            keep=SECTION_KEEP,
            view_label="section A-A",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        )
    annotations += depths
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, depths, SECTION_CALLOUTS)

    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)
    # Named exceptions: fr-nameplate RV-05 (floor) and RV-03 (screw thread).
    if add_note(adapter, MINIMUM_NOTES, *MINIMUM_NOTES_XY) is None:
        raise RuntimeError("failed to place the stated-minimum notes")
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    _telemetry.info("nameplate drawing views, dimensions and notes placed")

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Nameplate Manufacturing Drawing",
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

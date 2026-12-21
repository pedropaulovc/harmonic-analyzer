r"""Create the curated machinist drawing for the platen guide lock plate.

The SLDPRT remains authoritative.  This recipe supplies only the guide-lock
views, dimension layout and hole callout;
sheet/template and export behavior lives in ``_drawing_common``.
Dimension import and curation live in ``_drawing_dimension_import``.

The sheet runs at 4:1 in decimal inch (#290; the plate is .89 x .45, cut from
1/16 sheet whose thickness prints as a fraction REF, its four corners
rounded); the isometric carries an explicit 2:1 override so it stays
clear of the title block.  A flat plate needs only the face view (front), one
thickness view (right) and the iso.
No frames and no datums (drawing-guidelines.md rule 5 (avoid excessive GD&T)): the screw holes locate by +/-
coordinates from the plate's corner, authored on the part.

Run with SolidWorks open::

    uv run python cad\scripts\draw_pd_guide_lock.py pd-guide-lock
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import (
    auto_center_marks,
    dimension_name,
    place_view,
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
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _imported_limits import assert_imported_limits
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _hole_spec import blind_cut_dia_mm
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _session import run_build
import _telemetry
from pd_guide_lock_spec import (
    CORNER_R,
    CORNER_R_LIMITS,
    DRAWING_PRECISION_BY_NAME,
    HOLE_LOCATION_PLACES,
    HOLE_SPEC,
    HOLE_WALL_TEXT,
    HOLE_XY,
    LOCK_HEIGHT,
    LOCK_STOCK_CALLOUT,
    LOCK_THICK,
    LOCK_THICK_DEVIATIONS,
    LOCK_WIDTH,
    UNIT,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_guide_lock"]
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

SHEET_SCALE = (4.0, 1.0)

# Sheet layout (metres): 22.6 x 11.4 plate face at 4:1 is 90 x 45.7 mm
# (x 0.105..0.195, y 0.152..0.198). Third-angle right view sits past the hole
# callout, isometric top-right; group centred between border and title block.
FRONT_CENTER = (0.150, 0.175)
RIGHT_CENTER = (0.280, 0.175)
ISO_CENTER = (0.355, 0.225)
ISO_NOTE_XY = (0.330, 0.185)


def _sheet_x(model_x_mm: float) -> float:
    """Sheet X of a model-X point in the front view (4:1, bbox-centred)."""
    return FRONT_CENTER[0] + (model_x_mm - LOCK_WIDTH / 2.0) * SHEET_SCALE[0] / 1000.0


def _sheet_y(model_y_mm: float) -> float:
    """Sheet Y of a model-Y point in the front view (4:1, bbox-centred)."""
    return FRONT_CENTER[1] + (model_y_mm - LOCK_HEIGHT / 2.0) * SHEET_SCALE[0] / 1000.0


# Handy picks derived from the layout above.
LEFT_EDGE_X = _sheet_x(0.0)
RIGHT_EDGE_X = _sheet_x(LOCK_WIDTH)
BOTTOM_EDGE_Y = _sheet_y(0.0)
HOLE_R_SHEET = blind_cut_dia_mm(HOLE_SPEC) * SHEET_SCALE[0] / 2000.0
HOLE_Y_SHEET = _sheet_y(HOLE_XY[0][1])
HOLE_1_X_SHEET = _sheet_x(HOLE_XY[0][0])
HOLE_2_X_SHEET = _sheet_x(HOLE_XY[1][0])

# swAnnotationType_e.swCenterMarkSym; swCenterMarkHandle_e Left=1, Right=3.
# The drawing template auto-marks both holes on view placement (extending
# CENTRE_MARK_LINE_BASE_MM past each rim in model space), so auto_center_marks
# runs only when the view has none (#913). To connect the two in-line Ø .125
# holes with one continuous horizontal centerline (drawing-guidelines.md rule
# 26, sharing 2X .155), extend hole 1's right arm and hole 2's left arm to
# meet at the hole-row midpoint.
_CENTER_MARK_ANNOTATION = 13
_CENTER_MARK_HANDLE_LEFT = 1
_CENTER_MARK_HANDLE_RIGHT = 3
CENTRE_MARK_LINE_BASE_MM = 2.5
HOLE_ROW_INNER_EXT_MM = (
    (HOLE_XY[1][0] - HOLE_XY[0][0] - blind_cut_dia_mm(HOLE_SPEC)) / 2.0
    - CENTRE_MARK_LINE_BASE_MM
)

# Surviving marked dimensions (parametric name -> sheet XY): Width sits below
# the front view under the two hole Xs; Hole1Y sits left at x = 68 mm with
# Height outboard; 4X CornerR sits off the top-right arc; Depth sits above and
# right of the edge-on right view. SolidWorks centres multi-row blocks on the
# anchor with the shelf ~8.3 mm below and top ~7.3 mm above, so the hole-X
# blocks stagger vertically between the plate and Width. Lower dimensions track
# BOTTOM_EDGE_Y to follow the plate height (.45 since .29 rails, owner ruling
# 2026-11-01).
FRONT_KEEP = {
    "Width": (FRONT_CENTER[0], BOTTOM_EDGE_Y - 0.0302),
    "Height": (0.057, FRONT_CENTER[1]),
    "Hole1X": (0.086, BOTTOM_EDGE_Y - 0.0104),
    "Hole2X": (0.142, BOTTOM_EDGE_Y - 0.0164),
    "Hole1Y": (0.068, BOTTOM_EDGE_Y - 0.0142),
    "CornerR": (0.215, 0.211),
}
# Placed right of the edge-on view's extension lines and left of the isometric,
# leaving room for the widened REF stock callout.
RIGHT_KEEP = {"Depth": (RIGHT_CENTER[0] + 0.036, 0.209)}
# Hole1Y covers both holes; CornerR covers all four corners. A custom prefix
# replaces SolidWorks' automatic "R", so CornerR includes it explicitly.
DIMENSION_PREFIXES = {"Hole1Y": "2X ", "CornerR": "4X R"}
DIMENSION_CALLOUTS = {"Depth": LOCK_STOCK_CALLOUT}
# 1/16 stock thickness prints as fraction plus decimal REF (#290); the supplier
# band governs without printing.
THICKNESS_DIMENSION = "Depth"
THICKNESS_PREFIX = "1/16 ("
THICKNESS_SUFFIX = ") REF"
# The 1/8 drill's Ø prints .XXX, as every native Hole Wizard length.
HOLE_CALLOUT_PRECISION = {"hw-diam": HOLE_LOCATION_PLACES}
# Bent leader elbows at the text's left end into hole 2's upper-right quadrant;
# text sits between the plate's right edge and the right view.
HOLE_CALLOUT_XY = (0.230, 0.185)
# Rewrite native through extent to DRILL THRU.
HOLE_EXTENT_TEXT = "DRILL THRU"
# Hole coordinates print at title-block .XXX; the pattern callout names the
# assembly transfer from the platen guide's #4-40 taps (MHA-PD-00; delegated
# ruling 2026-11-07, no precedent; owner review #2144) and states the finished
# edge wall (pd-guide-lock.yaml RV-01). Kept to two lines (<= 23 chars each) to
# fit between the front and right views.
GUIDE_NUMBER = _config.parts("pd-platen-guide")["number"]
HOLE_CALLOUT_BELOW = "\n".join((f"TRANSFER FROM {GUIDE_NUMBER}", HOLE_WALL_TEXT))

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame (plate corner at origin, width +X, height +Y from guide-side edge,
# extruded +Z). Width, height, and corner radius use .XX; thickness is 1/16
# stock REF; screw holes are transferred and drilled at assembly (size + route).
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_guide_lock"
_HOLE_DIA = blind_cut_dia_mm(HOLE_SPEC)
part_metadata(
    model_sources=("LOCK_WIDTH", "LOCK_HEIGHT", "LOCK_THICK"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "back_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={"plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("LOCK_THICK",))},
)
requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), LOCK_THICK),),
    requirements=("thickness",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": LOCK_THICK}, ("LOCK_THICK",)),
        "thickness": (
            limits(LOCK_THICK, _P["Depth"], LOCK_THICK_DEVIATIONS),
            ("LOCK_THICK", "LOCK_THICK_DEVIATIONS", (_SELF, "RIGHT_KEEP")),
        ),
        "thickness_nominal": (LOCK_THICK, ("LOCK_THICK",)),
        "thickness_from": ("back_face", ((_SELF, "RIGHT_KEEP"),)),
        "dimension_type": ("reference", ((_SELF, "THICKNESS_SUFFIX"),)),
        "callout": (LOCK_STOCK_CALLOUT, ("LOCK_STOCK_CALLOUT",)),
    },
    precision={"thickness": _P["Depth"]},
)
requirement(
    "left_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={"plane": ({"frame": "model", "axis": "x", "value": 0.0}, ("LOCK_WIDTH",))},
)
requirement(
    "right_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), LOCK_WIDTH),),
    requirements=("width",),
    fields={
        "plane": ({"frame": "model", "axis": "x", "value": LOCK_WIDTH}, ("LOCK_WIDTH",)),
        "width": (
            limits(LOCK_WIDTH, _P["Width"], unit=UNIT),
            ("LOCK_WIDTH", "UNIT", (_SELF, "FRONT_KEEP")),
        ),
        "width_nominal": (LOCK_WIDTH, ("LOCK_WIDTH",)),
        "width_from": ("left_end", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"width": _P["Width"]},
)
requirement(
    "guide_edge",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={"plane": ({"frame": "model", "axis": "y", "value": 0.0}, ("LOCK_HEIGHT",))},
)
requirement(
    "far_edge",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), LOCK_HEIGHT),),
    requirements=("height",),
    fields={
        "plane": ({"frame": "model", "axis": "y", "value": LOCK_HEIGHT}, ("LOCK_HEIGHT",)),
        "height": (
            limits(LOCK_HEIGHT, _P["Height"], unit=UNIT),
            ("LOCK_HEIGHT", "UNIT", (_SELF, "FRONT_KEEP")),
        ),
        "height_nominal": (LOCK_HEIGHT, ("LOCK_HEIGHT",)),
        "height_from": ("guide_edge", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"height": _P["Height"]},
)
requirement(
    "corners",
    kind="profile",
    faces=(CylinderFace(2.0 * CORNER_R),),
    requirements=("radius",),
    fields={
        "radius": (
            list(CORNER_R_LIMITS),
            ("CORNER_R_LIMITS", (_SELF, "FRONT_KEEP")),
        ),
        "radius_nominal": (CORNER_R, ("CORNER_R",)),
        "count": (4, ((_SELF, "DIMENSION_PREFIXES"),)),
    },
    precision={"radius": _P["CornerR"]},
)
requirement(
    "screw_holes",
    kind="hole",
    faces=(CylinderFace(_HOLE_DIA),),
    requirements=("dia", "thru"),
    fields={
        "at": ([HOLE_XY[0][0], HOLE_XY[0][1], LOCK_THICK], ("HOLE_XY", "LOCK_THICK")),
        "axis": ([0.0, 0.0, -1.0], ("LOCK_THICK",)),
        "dia": (
            drilled_limits(_HOLE_DIA, HOLE_LOCATION_PLACES, unit=UNIT),
            ("HOLE_SPEC", "HOLE_LOCATION_PLACES", "UNIT"),
        ),
        "nominal_dia": (_HOLE_DIA, ("HOLE_SPEC",)),
        "thru": (True, ((_SELF, "HOLE_EXTENT_TEXT"),)),
        "count": (len(HOLE_XY), ("HOLE_XY",)),
        "made_at": ("assembly", ((_SELF, "HOLE_CALLOUT_BELOW"),)),
        "callout": (HOLE_CALLOUT_BELOW, ((_SELF, "HOLE_CALLOUT_BELOW"),)),
    },
    precision={"dia": HOLE_LOCATION_PLACES},
)


def _set_dimension_prefixes(
    adapter: Any, annotations: list[Any], prefixes: dict[str, str]
) -> None:
    """Write a native prefix on named imported dimensions and read it back."""
    remaining = dict(prefixes)
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        prefix = remaining.pop(dimension_name(adapter, annotation), None)
        if prefix is None:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.SetText(1, prefix)  # swDimensionTextPrefix
        if str(display.GetText(1) or "") != prefix:
            raise RuntimeError(f"dimension prefix {prefix!r} did not persist")
    if remaining:
        raise RuntimeError(f"dimension prefixes not applied: {sorted(remaining)}")


def _thickness_reference(adapter: Any, annotations: list[Any]) -> None:
    """Print the 1/16 sheet's thickness as its stock fraction with the
    native value in parentheses, REF (the transgear arm's stock idiom)."""
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        if dimension_name(adapter, annotation) != THICKNESS_DIMENSION:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        dimension = _early_bound(display.GetDimension2(0), "IDimension")
        if abs(float(dimension.SystemValue) - LOCK_THICK / 1000.0) > 1e-9:
            raise RuntimeError(
                f"guide-lock thickness {float(dimension.SystemValue)!r} m "
                f"is not the sheet's {LOCK_THICK} mm"
            )
        display.SetText(1, THICKNESS_PREFIX)  # swDimensionTextPrefix
        display.SetText(2, THICKNESS_SUFFIX)  # swDimensionTextSuffix
        readback = (str(display.GetText(1) or ""), str(display.GetText(2) or ""))
        if readback != (THICKNESS_PREFIX, THICKNESS_SUFFIX):
            raise RuntimeError(
                f"guide-lock thickness text did not persist: {readback!r}"
            )
        return
    raise RuntimeError("guide-lock sheet thickness was not imported")


def hole_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """Swap the one native through extent for DRILL THRU and write the rows
    below it.

    The plain through-hole format is ``<MOD-DIAM> <hw-diam> <hw-thru>``
    (draw_fr_top_frame._hanger_hole_callout_definitions); the size stays the
    Hole Wizard variable, so the printed order is size, process, depth.
    swDimensionTextCalloutBelowDefinition (8) carries the words.
    """
    native = "\n".join(definitions.values())
    if (
        set(definitions) != {5, 6, 7, 8}
        or native.count("<hw-diam>") != 1
        or native.count("<hw-thru>") != 1
        or any(token in native for token in ("<hw-thruholedia>", "<HOLE-SPOT>", "<HOLE-SINK>"))
    ):
        raise RuntimeError(f"unexpected native guide-lock hole callout: {definitions!r}")
    updated = {
        part: text.replace("<hw-thru>", HOLE_EXTENT_TEXT)
        for part, text in definitions.items()
    }
    below = updated[8].replace("\r", "").rstrip()
    updated[8] = f"{below}\n{HOLE_CALLOUT_BELOW}" if below else HOLE_CALLOUT_BELOW
    return updated


@_telemetry.traced("drawing.hole_callout_definitions")
def _set_hole_callout(display: Any) -> None:
    """Edit only native definition fields and require their exact readback."""
    display = _early_bound(display, "IDisplayDimension")
    definitions = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    updated = hole_callout_definitions(definitions)
    for definition, writable in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition] != definitions[definition].replace("\r", ""):
            display.SetText(writable, updated[definition])
    persisted = {
        part: str(display.GetText(part) or "").replace("\r", "") for part in (5, 6, 7, 8)
    }
    resolved = "\n".join(str(display.GetText(part) or "") for part in (1, 2, 3, 4))
    if persisted != {part: text.replace("\r", "") for part, text in updated.items()} or (
        resolved.count(HOLE_EXTENT_TEXT) != 1
    ):
        raise RuntimeError(
            "guide-lock hole callout definitions did not persist: "
            f"{persisted!r}, resolved {resolved!r}"
        )


def _center_mark_count(view: Any) -> int:
    """The view's centre-mark annotations (a bare view answers None)."""
    return len(
        _early_bound(view, "IView").GetAnnotationsByType(_CENTER_MARK_ANNOTATION) or ()
    )


@_telemetry.traced("drawing.guide_lock_hole_row_centerline")
def _connect_hole_row_centerline(adapter: Any, front: Any) -> None:
    """Extend the two screw-hole centre marks' inner horizontal arms to meet
    at the row midpoint, forming one continuous horizontal centreline across
    both in-line Ø .125 holes (rule 26: holes in line share a drawn centreline).
    """
    marks: list[tuple[tuple[float, float], Any]] = []
    raw = _early_bound(front, "IView").GetFirstCenterMark2()
    while raw is not None:
        mark = _early_bound(raw, "ICenterMark")
        position = _early_bound(mark.GetAnnotation(), "IAnnotation").GetPosition()
        if position is None:
            raise RuntimeError("front-view centre mark has no annotation position")
        marks.append(((float(position[0]), float(position[1])), mark))
        raw = mark.GetNext()
    if len(marks) != len(HOLE_XY):
        raise RuntimeError(
            f"front view: expected {len(HOLE_XY)} screw-hole centre marks, "
            f"found {len(marks)}"
        )
    marks.sort(key=lambda item: item[0][0])
    match_tol = HOLE_R_SHEET + 0.003
    ext_m = HOLE_ROW_INNER_EXT_MM / 1000.0
    targets = (
        ("left hole", HOLE_1_X_SHEET, _CENTER_MARK_HANDLE_RIGHT),
        ("right hole", HOLE_2_X_SHEET, _CENTER_MARK_HANDLE_LEFT),
    )
    for ((px, py), mark), (label, expected_x, handle) in zip(
        marks, targets, strict=True
    ):
        if math.hypot(px - expected_x, py - HOLE_Y_SHEET) > match_tol:
            raise RuntimeError(
                f"{label} centre mark at ({px:.4f}, {py:.4f}) does not match "
                f"expected hole ({expected_x:.4f}, {HOLE_Y_SHEET:.4f})"
            )
        mark.UseDocDisplaySettings = False
        mark.ShowLines = True
        if not mark.SetExtendedLength(0, handle, ext_m):
            raise RuntimeError(
                f"{label} centre mark inner arm ({handle}) did not extend"
            )
        actual = float(mark.GetExtendedLength(0, handle))
        if (
            bool(mark.UseDocDisplaySettings)
            or not bool(mark.ShowLines)
            or abs(actual - ext_m) > 1e-6
        ):
            raise RuntimeError(
                f"{label} centre mark inner arm did not persist: "
                f"use_doc={bool(mark.UseDocDisplaySettings)}, "
                f"show_lines={bool(mark.ShowLines)}, ext={actual:.6f} m"
            )
    rebuild_drawing(adapter, label="guide-lock hole-row centreline")
    _telemetry.success(
        f"guide-lock hole-row centreline connected (inner ext {HOLE_ROW_INNER_EXT_MM:.4f} mm)"
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open guide-lock source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Isometric View Note",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Isometric View Note",
        ),
    )
    drawing_model, sheet = new_project_drawing(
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
            0: "Guide Lock Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "guide lock; manufacturing drawing; 1/8 drill screw holes",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    # Explicit per-view scale: omitting it lets SolidWorks auto-scale and shift picks.
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(4, 1))
    right = place_view(adapter, str(SOURCE), "*Right", *RIGHT_CENTER, scale=(4, 1))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(2, 1))
    # The through holes are fully defined by their callout; the strip seen
    # edge-on needs no hidden bores.
    for view in (front, right, iso):
        set_hidden_lines_removed(adapter, view)
    # Hide corner-fillet tangent edges on the edge-on view so they do not read
    # as steps across the sheet thickness.
    right.SetDisplayTangentEdges2(0)  # swTangentEdgesHidden
    if int(right.GetDisplayTangentEdges2()) != 0:
        raise RuntimeError("failed to hide the right view's tangent edges")
    right.UpdateViewDisplayGeometry()

    # Precision is authored on the part; verify import preserved it. Hole
    # locations use title-block .XXX, thickness prints as stock fraction REF,
    # and hole size is added as a Hole Wizard callout below.
    annotations = [
        *curate_view_dimensions(adapter, front, keep=FRONT_KEEP, view_label="front"),
        *curate_view_dimensions(adapter, right, keep=RIGHT_KEEP, view_label="right"),
    ]
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    assert_imported_limits(
        adapter, annotations, {"CornerR": CORNER_R_LIMITS}, DRAWING_PRECISION_BY_NAME
    )
    _set_dimension_prefixes(adapter, annotations, DIMENSION_PREFIXES)
    _thickness_reference(adapter, annotations)
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS, location="above")

    if _center_mark_count(front) == 0 and not auto_center_marks(
        adapter, front, holes=True, size=0.0025
    ):
        raise RuntimeError("failed to add ASME center marks to front view")
    _connect_hole_row_centerline(adapter, front)

    hole_callout = add_native_hole_callout(
        adapter,
        front,
        edge_xy=(
            HOLE_2_X_SHEET + 0.6 * HOLE_R_SHEET,
            HOLE_Y_SHEET + 0.8 * HOLE_R_SHEET,
        ),
        callout_xy=HOLE_CALLOUT_XY,
        label="guide-lock screw holes",
    )
    _set_hole_callout(hole_callout)
    set_hole_callout_precision(
        hole_callout, HOLE_CALLOUT_PRECISION, label="guide-lock screw holes"
    )
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Guide Lock Manufacturing Drawing",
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

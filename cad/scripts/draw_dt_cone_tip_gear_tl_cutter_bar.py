r"""Manufacturing drawing of the DT6-FORM1 fly-cutter bar (MHA-DT-37-TL-02).

Issue #2358: one sheet at 2:1, laid as the bar sits in the lathe (rule 11):
the front view with its axis horizontal, the faced, tapped cutting end on the
right, carrying the bar's Ø and length; the top view above it with the drilled
cross hole end-on and its station from that end; the end view of the cutting
end projected right of the front view with the #4-40 tap's native callout,
both rows running INTO CROSS HOLE (no depth: the tap breaks into it); and the
isometric.  Every number is the part's own
(``dt_cone_tip_gear_tl_cutter_bar_spec``), imported from the model.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from typing import Any, Callable

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    dimension_name,
    place_view,
    remove_notes_matching,
)

import _telemetry
import dt_cone_tip_gear_tl_cutter_bar_spec as part
from _check import check
from _com import _early_bound
from _drawing_centerline import add_view_centerline
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    stamp_drawing_summary,
)
from _drawing_dimension_import import import_cosmetic_threads
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _session import run_build

# --- Requirement declarations (cad/out/features/dt_cone_tip_gear_tl_cutter_bar)
# Seat-free requirement metadata for the traveler (adapter drilled_block), in
# the model frame: the bar's axis +Y from the cutting end face (y = 0) to the
# collet end, the cross hole along X through the axis.  Each band is the
# printed dimension's: its places at the title block's grade, the #30 cross
# hole and the tap drill the DRILLED HOLES row.  The declarations print
# nothing.
_P = part.DRAWING_PRECISION_BY_NAME
_SPEC = "dt_cone_tip_gear_tl_cutter_bar_spec"
_FRAME = ("build_dt_cone_tip_gear_tl_cutter_bar", "__frame__")


def _plane(value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": "y", "value": value}


part_metadata(
    model_sources=(_FRAME, (_SPEC, "BAR_DIA"), (_SPEC, "BAR_LENGTH")),
    precision_sources=(
        (_SPEC, "DRAWING_PRECISION"),
        (_SPEC, "HOLE_CALLOUT_PRECISION"),
    ),
)
# The two faced ends: the cutting end (the tap's and the cross hole's datum)
# and the collet end, BarLength apart.
requirement(
    "cutting_end",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={"plane": (_plane(0.0), (_FRAME,))},
)
requirement(
    "collet_end",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), part.BAR_LENGTH),),
    requirements=("plane",),
    fields={"plane": (_plane(part.BAR_LENGTH), (_FRAME, (_SPEC, "BAR_LENGTH")))},
)
# The 3/8 cold-finished round as supplied (BarDia, STOCK OK), its length
# between the faced ends (BarLength, .XX).
requirement(
    "bar",
    kind="outside_cylinder",
    faces=(CylinderFace(part.BAR_DIA),),
    requirements=("length",),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ([0.0, 1.0, 0.0], (_FRAME,)),
        "dia_ref": (part.BAR_DIA, ((_SPEC, "BAR_DIA"),)),
        "stock_form": (
            part.DIMENSION_CALLOUTS["BarDia"],
            ((_SPEC, "DIMENSION_CALLOUTS"),),
        ),
        "length": (
            limits(part.BAR_LENGTH, _P["BarLength"], unit=part.UNIT),
            ((_SPEC, "BAR_LENGTH"), (_SPEC, "UNIT"), (_SPEC, "DRAWING_PRECISION")),
        ),
        "length_nominal": (part.BAR_LENGTH, ((_SPEC, "BAR_LENGTH"),)),
    },
    precision={"length": _P["BarLength"]},
)
# The bit's cross hole: #30 drill through (CrossHoleDia, the DRILLED HOLES
# row), on the axis at CrossHoleStation (.XX) from the cutting end.
requirement(
    "cross_hole",
    kind="hole",
    faces=(CylinderFace(part.CROSS_HOLE_DIA),),
    requirements=("dia", "thru", "station"),
    fields={
        "at": (
            [part.BAR_RADIUS, part.CROSS_HOLE_STATION, 0.0],
            (_FRAME, (_SPEC, "BAR_RADIUS"), (_SPEC, "CROSS_HOLE_STATION")),
        ),
        "axis": ([-1.0, 0.0, 0.0], (_FRAME,)),
        "dia": (list(part.CROSS_HOLE_LIMITS), ((_SPEC, "CROSS_HOLE_LIMITS"),)),
        "nominal_dia": (part.CROSS_HOLE_DIA, ((_SPEC, "CROSS_HOLE_DIA"),)),
        "thru": (True, ((_SPEC, "DIMENSION_CALLOUTS"),)),
        "process": ("drill", ((_SPEC, "DIMENSION_CALLOUTS"),)),
        "drill": (part.CROSS_HOLE_DRILL, ((_SPEC, "CROSS_HOLE_DRILL"),)),
        "station": (
            limits(part.CROSS_HOLE_STATION, _P["CrossHoleStation"], unit=part.UNIT),
            (
                (_SPEC, "CROSS_HOLE_STATION"),
                (_SPEC, "UNIT"),
                (_SPEC, "DRAWING_PRECISION"),
            ),
        ),
        "station_nominal": (
            part.CROSS_HOLE_STATION,
            ((_SPEC, "CROSS_HOLE_STATION"),),
        ),
        "station_from": ("cutting_end", ((_SPEC, "CROSS_HOLE_STATION"),)),
    },
    precision={"dia": part.CROSS_HOLE_PLACES, "station": _P["CrossHoleStation"]},
)
# The set screw's #4-40 tap up the axis from the cutting end, drill and full
# thread both run into the cross hole (the native up-to-next callout).
requirement(
    "set_screw_tap",
    kind="threaded_hole",
    faces=(CylinderFace(part.TAP_DRILL_DIA),),
    requirements=("thread", "dia"),
    fields={
        "at": ([0.0, 0.0, 0.0], (_FRAME,)),
        "axis": ([0.0, 1.0, 0.0], (_FRAME,)),
        "thread": (
            f"{part.SET_SCREW_HOLE_SPEC.size} UNC-"
            f"{part.SET_SCREW_HOLE_SPEC.thread_class}",
            ((_SPEC, "SET_SCREW_HOLE_SPEC"),),
        ),
        "dia": (
            drilled_limits(
                part.TAP_DRILL_DIA, part.HOLE_CALLOUT_PRECISION, unit=part.UNIT
            ),
            (
                (_SPEC, "TAP_DRILL_DIA"),
                (_SPEC, "UNIT"),
                (_SPEC, "HOLE_CALLOUT_PRECISION"),
            ),
        ),
        "nominal_dia": (part.TAP_DRILL_DIA, ((_SPEC, "TAP_DRILL_DIA"),)),
        "process": ("drill", ((_SPEC, "SET_SCREW_HOLE_SPEC"),)),
        "into": ("cross_hole", ((_SPEC, "SET_SCREW_HOLE_SPEC"),)),
        "thread_depth_ref": (part.TAP_LENGTH, ((_SPEC, "TAP_LENGTH"),)),
    },
    precision={"dia": part.HOLE_CALLOUT_PRECISION},
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cone_tip_gear_tl_cutter_bar"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"], pdf=SPEC.outputs["pdf"], png=SPEC.outputs["png"]
)
SLDDRW, PDF, PNG = OUTPUTS.slddrw, OUTPUTS.pdf, OUTPUTS.png

# A Ø.375 x 2.50 bar: 2:1 prints it 127 mm long and the .089 tap drill 4.5 mm.
SHEET_SCALE = (2.0, 1.0)
VIEW_SCALE = (2, 1)
RATIO = VIEW_SCALE[0] / VIEW_SCALE[1]
_S = RATIO / 1000.0
# Cutting-end center (model origin) per view. Views are rotated so model +Y
# (toward collet end) points left: *Front (+X up), *Right above it (-Z up),
# *Bottom right of front (+X up, -Z right), and isometric in the upper right.
FRONT_ORIGIN = (0.200, 0.110)
TOP_ORIGIN = (FRONT_ORIGIN[0], 0.190)
END_ORIGIN = (0.260, FRONT_ORIGIN[1])
# (model direction, sheet direction) pairs each turned view must show.
VIEW_TURNS = {
    "*Front": (((0.0, 1.0, 0.0), (-1.0, 0.0)), ((1.0, 0.0, 0.0), (0.0, 1.0))),
    "*Right": (((0.0, 1.0, 0.0), (-1.0, 0.0)), ((0.0, 0.0, -1.0), (0.0, 1.0))),
    "*Bottom": (((1.0, 0.0, 0.0), (0.0, 1.0)), ((0.0, 0.0, -1.0), (1.0, 0.0))),
}
ISO_CENTER = (0.320, 0.200)
ISO_SCALE = VIEW_SCALE
# The isometric prints at the sheet scale, so its label carries no scale. The
# 2.50 bar at 2:1 reaches down to about y .143: the label sits under its end.
ISO_NOTE = "ISOMETRIC VIEW"
ISO_NOTE_XY = (0.302, 0.132)
_R = part.BAR_RADIUS

# Front view: BarDia above the bar at 0.6 length from cutting end, length below.
# Top view: cross-hole callout upper-left and its station above, clear of BarDia.
FRONT_KEEP = {
    "BarDia": (
        FRONT_ORIGIN[0] - part.BAR_LENGTH * 0.6 * _S,
        FRONT_ORIGIN[1] + (_R + 10.0) * _S,
    ),
    "BarLength": (
        FRONT_ORIGIN[0] - part.BAR_LENGTH * 0.5 * _S,
        FRONT_ORIGIN[1] - (_R + 8.0) * _S,
    ),
}
TOP_KEEP = {
    "CrossHoleDia": (
        TOP_ORIGIN[0] - (part.CROSS_HOLE_STATION + 32.0) * _S,
        TOP_ORIGIN[1] + (_R + 17.0) * _S,
    ),
    "CrossHoleStation": (
        TOP_ORIGIN[0] - part.CROSS_HOLE_STATION / 2.0 * _S,
        TOP_ORIGIN[1] + (_R + 6.0) * _S,
    ),
}
# Mid-body cylindrical face picks for the bar's longitudinal axis centerlines:
# clear of the cross hole (.34 from the right end) and every placed annotation.
_AXIS_FACE_DX = part.BAR_LENGTH * 0.5 * _S
FRONT_AXIS_FACE_XY = (FRONT_ORIGIN[0] - _AXIS_FACE_DX, FRONT_ORIGIN[1])
TOP_AXIS_FACE_XY = (TOP_ORIGIN[0] - _AXIS_FACE_DX, TOP_ORIGIN[1])
_TAP_R = part.TAP_DRILL_DIA / 2.0 * _S
TAP_EDGE_XY = (END_ORIGIN[0] + _TAP_R, END_ORIGIN[1])
# Center the two-line callout ("Ø.089 DRILL INTO CROSS HOLE", ~70 mm wide)
# below-right of the end-view circle and above the title block so only the
# leader crosses the outline.
TAP_CALLOUT_XY = (END_ORIGIN[0] + (_R + 22.0) * _S, END_ORIGIN[1] - (_R + 6.0) * _S)
TAP_PRECISION = {"hw-tapdrldia": part.HOLE_CALLOUT_PRECISION}
DRILL_PROCESS = "DRILL"
# Native <hw-thru> extents name the cross hole this tap breaks into.
TAP_END = "INTO CROSS HOLE"
_THRU_TOKEN = "<hw-thru>"
_THREAD_CLASS = re.compile(r"\s*(?:-\s*)?<hw-threadclass>\s*", re.IGNORECASE)


def sheet_dimension_names() -> set[str]:
    return set().union(*part.DRAWING_DIMENSIONS.values())


if {*FRONT_KEEP, *TOP_KEEP} != sheet_dimension_names():
    raise AssertionError("every marked bar dimension prints once, in one view")


def tap_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """Rewrite the native up-to-next tap callout's definition parts (5..8) to
    the standard form, size then process then extent (draw_pn_pen_v_block):
    DRILL after the tap drill's Ø, both ``<hw-thru>`` extents become INTO
    CROSS HOLE, and the thread class goes (the title block states it)."""
    if set(definitions) != {5, 6, 7, 8}:
        raise RuntimeError(f"unexpected tap callout parts: {definitions!r}")
    joined = "\n".join(definitions.values())
    if joined.count(_THRU_TOKEN) != 2 or joined.count("<hw-tapdrldia>") != 1:
        raise RuntimeError(f"tap callout is not one up-to-next tap: {definitions!r}")
    if DRILL_PROCESS in joined or "depth>" in joined.lower():
        raise RuntimeError(f"tap callout already carries its rows: {definitions!r}")
    updated = {
        key: text.replace(
            "<hw-tapdrldia>", f"<hw-tapdrldia> {DRILL_PROCESS}", 1
        ).replace(_THRU_TOKEN, TAP_END)
        for key, text in definitions.items()
    }
    thread_parts = [
        key for key, text in updated.items() if "<hw-threadclass>" in text.lower()
    ]
    if len(thread_parts) != 1:
        raise RuntimeError(f"tap thread line is not in one callout part: {updated!r}")
    key = thread_parts[0]
    updated[key] = re.sub(r" {2,}", " ", _THREAD_CLASS.sub(" ", updated[key])).rstrip()
    return updated


def _rewrite_callout_definitions(
    display: Any, rewrite: Callable[[dict[int, str]], dict[int, str]]
) -> dict[int, str]:
    """Write a native hole callout's rewritten definitions, prove they
    persisted and return the resolved text parts."""
    native = _early_bound(display, "IDisplayDimension")
    definitions = {key: str(native.GetText(key) or "") for key in (5, 6, 7, 8)}
    updated = rewrite(definitions)
    for definition_part, writable_part in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition_part] != definitions[definition_part]:
            native.SetText(writable_part, updated[definition_part])
    persisted = {key: str(native.GetText(key) or "") for key in (5, 6, 7, 8)}
    if persisted != updated:
        raise RuntimeError(f"callout definitions did not persist: {persisted!r}")
    return {key: str(native.GetText(key) or "") for key in (1, 2, 3, 4)}


def _place_point(
    adapter: Any,
    view: Any,
    point_mm: tuple[float, float, float],
    target: tuple[float, float],
    *,
    label: str,
) -> None:
    """Move ``view`` so the model point lands on ``target`` (sheet m)."""
    view = _early_bound(view, "IView")
    point = tuple(value / 1000.0 for value in point_mm)
    here = model_point_in_view(adapter, view, point, label=label)
    position = tuple(float(value) for value in view.Position)
    moved = [position[i] + target[i] - here[i] for i in range(2)]
    if not view.SetViewPosition(double_array(moved), False):
        raise RuntimeError(f"failed to move the {label}")
    rebuild_drawing(adapter, label=f"place {label}")
    here = model_point_in_view(adapter, view, point, label=label)
    if math.dist(here, target) > 1e-4:
        raise RuntimeError(f"{label}: point sits at {here!r}, not {target!r}")


def _sheet_direction(
    adapter: Any, view: Any, direction: tuple[float, float, float], *, label: str
) -> tuple[float, float]:
    """The unit sheet direction ``view`` prints a model direction in."""
    tail, head = model_points_in_view(
        adapter,
        view,
        ((0.0, 0.0, 0.0), tuple(value / 1000.0 for value in direction)),
        label=label,
    )
    dx, dy = head[0] - tail[0], head[1] - tail[1]
    length = math.hypot(dx, dy)
    if length < 1e-9:
        raise RuntimeError(f"{label}: model direction {direction!r} is end-on")
    return dx / length, dy / length


def _turn_view(adapter: Any, view: Any, name: str) -> None:
    """Turn ``view`` in the sheet so its VIEW_TURNS directions read as asked
    (draw_dt_crank_hub's turned side view; the carrier section's angle from
    the read-back direction), and prove both."""
    label = f"fly-cutter bar {name} view"
    native = _early_bound(view, "IView")
    (model_dir, sheet_dir), (check_dir, check_sheet) = VIEW_TURNS[name]
    here = _sheet_direction(adapter, view, model_dir, label=label)
    native.Angle = (
        float(native.Angle)
        + math.atan2(sheet_dir[1], sheet_dir[0])
        - math.atan2(here[1], here[0])
    ) % (2.0 * math.pi)
    rebuild_drawing(adapter, label=f"turn {label}")
    for direction, wanted in ((model_dir, sheet_dir), (check_dir, check_sheet)):
        read = _sheet_direction(adapter, view, direction, label=label)
        if math.dist(read, wanted) > 1e-6:
            raise RuntimeError(
                f"{label}: model {direction!r} prints toward {read!r}, not {wanted!r}"
            )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source fly-cutter bar missing: {SOURCE}")
    check("open fly-cutter bar", adapter.open_model(str(SOURCE)))
    required = ("Number", "Material Specification", "Finish", "Quantity")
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
            0: "Cone Tip Gear Fly Cutter Bar Drawing",
            1: "Harmonic Analyzer shop tooling drawing",
            2: "Harmonic Analyzer Project",
            3: "fly-cutter bar for the DT6-FORM1 bit; MHA-DT-37-TL-02",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_ORIGIN, scale=VIEW_SCALE)
    top = place_view(adapter, str(SOURCE), "*Right", *TOP_ORIGIN, scale=VIEW_SCALE)
    end = place_view(adapter, str(SOURCE), "*Bottom", *END_ORIGIN, scale=VIEW_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    origin = (0.0, 0.0, 0.0)
    for view, name, target, label in (
        (front, "*Front", FRONT_ORIGIN, "front view"),
        (top, "*Right", TOP_ORIGIN, "top view"),
        (end, "*Bottom", END_ORIGIN, "end view"),
    ):
        _turn_view(adapter, view, name)
        _place_point(adapter, view, origin, target, label=label)
    # Include the iso view (see draw_pn_pen_rod): new views start as Shaded With
    # Edges, making finalize_drawing's SetDisplayMode4 a no-op that leaves draft
    # cosmetic threads; switching to HLR first forces a real mode transition.
    for view in (front, top, end, iso):
        set_hidden_lines_removed(adapter, view)

    annotations: list[Any] = []
    for view, keep, label in (
        (front, FRONT_KEEP, "front view"),
        (top, TOP_KEEP, "top view"),
    ):
        annotations += curate_view_dimensions(
            adapter,
            view,
            keep=keep,
            view_label=label,
            dimensions_by_feature=part.DRAWING_DIMENSIONS,
        )
    printed = {dimension_name(adapter, annotation) for annotation in annotations}
    if printed != sheet_dimension_names():
        raise RuntimeError(
            f"sheet prints {sorted(printed)}, the part marks {sorted(sheet_dimension_names())}"
        )
    assert_imported_precision(adapter, annotations, part.DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(adapter, annotations, part.DIMENSION_CALLOUTS)

    # Set-screw tap in the end view: native callout formatted as Ø DRILL INTO
    # CROSS HOLE over the thread INTO CROSS HOLE.
    adapter.currentModel.GraphicsRedraw2()
    tap_callout = add_native_hole_callout(
        adapter,
        end,
        edge_xy=TAP_EDGE_XY,
        callout_xy=TAP_CALLOUT_XY,
        label="set-screw tap",
    )
    resolved = _rewrite_callout_definitions(tap_callout, tap_callout_definitions)
    joined = "\n".join(resolved.values())
    if (
        joined.count(DRILL_PROCESS) != 1
        or joined.count(TAP_END) != 2
        or "2B" in joined
        or "THRU" in joined
    ):
        raise RuntimeError(f"set-screw tap callout text did not resolve: {resolved!r}")
    set_hole_callout_precision(tap_callout, TAP_PRECISION, label="set-screw tap")
    # Longitudinal cylinder-axis centerlines in both side views (rules 1, 10,
    # 11, 26): the top-view axis passes through the cross-hole centermark to
    # establish the on-axis cross hole, and the front-view axis marks the
    # turned bar's centerline.
    for view, face_xy, label in (
        (front, FRONT_AXIS_FACE_XY, "fly-cutter bar front axis centerline"),
        (top, TOP_AXIS_FACE_XY, "fly-cutter bar top axis centerline"),
    ):
        add_view_centerline(adapter, view, face_xy=face_xy, label=label)
    for view in (front, top, end):
        set_hidden_lines_removed(adapter, view)

    drawing.ClearSelection2(True)
    _early_bound(drawing, "IDrawingDoc").EditSheet()
    if add_note(adapter, ISO_NOTE, *ISO_NOTE_XY) is None:
        raise RuntimeError("failed to add the fly-cutter bar's isometric scale note")
    # Materialize the iso cosmetic thread before final note cleanup so any
    # auto-added "#4-40 Tapped Hole" label is present and removed now instead of
    # appearing on save (the tap is already called out natively).
    import_cosmetic_threads(adapter, iso)
    removed_tap_labels = remove_notes_matching(adapter, "Tapped Hole")
    _telemetry.info(f"removed {removed_tap_labels} automatic tapped-hole label(s)")
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cone Tip Gear Fly Cutter Bar Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        # Keep the sweep so any label regenerated after cleanup fails the check.
        redundant_note_substrings=("Tapped Hole",),
        expected_redundant_notes=0,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

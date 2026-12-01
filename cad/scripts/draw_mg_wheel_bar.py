r"""Create the curated machinist drawing for the magnifying-wheel bar.

A .43 x .374 steel bar, 9.2 long (decimal-inch sheet), carrying the wheel axle
and the pen-hanger strap.
The FRONT view (1:1) shows the bar length, section height, bore row drop,
drilled 3/16 axle bore and 2x #8 clamp-screw clearance holes. DETAIL A (3:1,
lower left) enlarges the left hanger end to show the 2x #4-40 UNC THRU tapped
holes (.185 from left end, .400 pitch) and the 2x 1/16 x .25 blind alignment
pin holes (match-drilled through MHA-PN-02 at assembly; REF stations/drops).

Run with SolidWorks open::

    uv run python cad\scripts\draw_mg_wheel_bar.py mg-wheel-bar
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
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
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    remove_notes_matching,
    stamp_drawing_summary,
)
from _drawing_detail_projection import settle_detail_projection
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision, set_reference_dimension
from _drawing_edges import scan_view_edges
import _drawing_hidden_sketches as hidden_sketches
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _drawing_projection import model_point_in_view
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _section_axis import position_section_caption
from _session import run_build
import _telemetry
from _column_clamp_interface import BAR_DEPTH
import mg_wheel_bar_callouts as callouts
from mg_wheel_bar_spec import (
    AXLE_BORE_DIA,
    AXLE_BORE_LIMITS,
    AXLE_BORE_STATION,
    AXLE_BORE_X,
    BAR_DEPTH_BAND,
    BAR_LENGTH,
    BAR_SIDE,
    BAR_TOP_ABOVE_ROW,
    BORE_ROW_FROM_TOP,
    CLAMP_HOLE_DIA,
    CLAMP_HOLE_X,
    CLAMP_STATIONS,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    HANGER_PIN_DRILL,
    HANGER_PIN_DROPS,
    HANGER_PIN_HOLE_DEPTH,
    HANGER_PIN_HOLE_DEPTH_PLACES,
    HANGER_PIN_HOLE_DIA,
    HANGER_PIN_HOLE_PLACES,
    HANGER_PIN_STATION,
    HANGER_PIN_X,
    HANGER_PIN_YS,
    HANGER_SCREW_PITCH,
    HANGER_SCREW_STATIONS,
    HANGER_SCREW_X,
    HANGER_TAP_DRILL_DIA,
    HANGER_TAP_SPEC,
    LEFT_END_X,
    PIN_REFERENCE_DIMENSIONS,
    TOL_TYPE_LIMIT,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["mg_wheel_bar"]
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
DETAIL_SCALE = (3, 1)
# Front view raised so the lower-left field cleanly holds 3:1 Detail A of the
# hanger end (2x #4-40 taps + 2x 1/16 blind pin holes) with DETAIL A / SCALE
# well above the bottom border, and the notes clear of the isometric view.
FRONT_CENTER = (0.175, 0.196)
RIGHT_CENTER = (0.340, 0.196)
ISO_CENTER = (0.368, 0.120)
DETAIL_CENTER = (0.130, 0.106)
DETAIL_MODEL_CENTER_MM = (HANGER_PIN_X, BAR_TOP_ABOVE_ROW - BAR_SIDE / 2.0, 0.0)
# R 12.2 mm puts both free-end corners (11.20 mm from centre) and both taps
# cleanly inside the Detail A boundary with >= 1.0 mm model margin.
DETAIL_RADIUS_MM = 12.2

_HALF_LEN = BAR_LENGTH * SHEET_SCALE[0] / 2000.0
# Principal view is *Back (looking onto the -Z front face where pn-pen-hanger
# mounts and the blind pin holes enter as visible solid geometry), so model -X
# (the hanger end, LEFT_END_X = -117) sits on the RIGHT of the view and model
# +X (the clamped end) sits on the LEFT.
LEFT_END = FRONT_CENTER[0] + _HALF_LEN
RIGHT_END = FRONT_CENTER[0] - _HALF_LEN
AXLE_BORE_SHEET_X = FRONT_CENTER[0] - AXLE_BORE_X * SHEET_SCALE[0] / 1000.0
_BAR_BOTTOM = FRONT_CENTER[1] - BAR_SIDE * SHEET_SCALE[1] / 2000.0
_BAR_TOP = FRONT_CENTER[1] + BAR_SIDE * SHEET_SCALE[1] / 2000.0


def _sheet_x(model_x: float) -> float:
    return FRONT_CENTER[0] - model_x * SHEET_SCALE[0] / 1000.0


def _detail_xy(model_x: float, model_y: float) -> tuple[float, float]:
    scale = DETAIL_SCALE[0] / DETAIL_SCALE[1]
    return (
        DETAIL_CENTER[0] - (model_x - DETAIL_MODEL_CENTER_MM[0]) * scale / 1000.0,
        DETAIL_CENTER[1] + (model_y - DETAIL_MODEL_CENTER_MM[1]) * scale / 1000.0,
    )


_DETAIL_BAR_BOTTOM = _detail_xy(HANGER_PIN_X, BAR_TOP_ABOVE_ROW - BAR_SIDE)[1]
_DETAIL_BAR_TOP = _detail_xy(HANGER_PIN_X, BAR_TOP_ABOVE_ROW)[1]
_DETAIL_LEFT_END = _detail_xy(LEFT_END_X, 0.0)[0]
_DETAIL_TAP1_X = _detail_xy(HANGER_SCREW_X[0], 0.0)[0]
_DETAIL_TAP2_X = _detail_xy(HANGER_SCREW_X[1], 0.0)[0]
_DETAIL_PIN_X = _detail_xy(HANGER_PIN_X, 0.0)[0]

# Baseline stations stacked shortest-first under the front view (9 mm rows),
# overall length outermost. Side and ClampRowFromTop sit on sheet LEFT off
# RIGHT_END (model +X), where their model sketch geometry lives.
FRONT_KEEP = {
    "AxleBoreStation": ((LEFT_END + AXLE_BORE_SHEET_X) / 2.0, _BAR_BOTTOM - 0.012),
    "ClampStation1": (LEFT_END - 0.082, _BAR_BOTTOM - 0.021),
    "ClampStation2": (LEFT_END - 0.152, _BAR_BOTTOM - 0.030),
    "Length": (FRONT_CENTER[0], _BAR_BOTTOM - 0.039),
    "Side": (RIGHT_END - 0.032, _BAR_BOTTOM - 0.012),
    "ClampRowFromTop": (RIGHT_END - 0.018, _BAR_TOP + 0.014),
    "AxleBoreDia": (AXLE_BORE_SHEET_X + 0.020, FRONT_CENTER[1] + 0.052),
}
DETAIL_KEEP = {
    # Below Detail A (circle bottom at 0.0694): baseline stations from the right
    # (free) end stacked shortest-first (.185, (.385), .585) at 10 mm pitch;
    # DETAIL A caption sits below the lowest row, well above the bottom border.
    "HangerStation1": ((_DETAIL_LEFT_END + _DETAIL_TAP1_X) / 2.0, _DETAIL_BAR_BOTTOM - 0.0256),
    "HangerPinStation": (_DETAIL_TAP1_X - 0.002, _DETAIL_BAR_BOTTOM - 0.0356),
    "HangerStation2": ((_DETAIL_PIN_X + _DETAIL_TAP2_X) / 2.0, _DETAIL_BAR_BOTTOM - 0.0456),
    # Right of Detail A (off the free end): REF pin drops from top face ((.125), (.295)).
    "HangerPinTopDrop1": (_DETAIL_LEFT_END + 0.020, _DETAIL_BAR_TOP + 0.006),
    "HangerPinTopDrop2": (_DETAIL_LEFT_END + 0.030, _DETAIL_BAR_BOTTOM - 0.002),
}
DETAIL_CAPTION_XY = (DETAIL_CENTER[0], _DETAIL_BAR_BOTTOM - 0.0586)
RIGHT_KEEP = {
    "BarDepth": (
        RIGHT_CENTER[0] + BAR_DEPTH / 2000.0 + 0.034,
        RIGHT_CENTER[1] - BAR_SIDE / 2000.0 - 0.014,
    ),
}
# Native Hole Wizard callouts: 2X #4-40 UNC THRU tap callout above/left of
# Detail A, 2X 1/16 x .25 blind pin callout left of Detail A, and 2X #8 clamp
# clearance callout above the front view.
HANGER_TAP_CALLOUT_XY = (0.056, 0.138)
HANGER_PIN_CALLOUT_XY = (0.056, 0.098)
CLAMP_CALLOUT_XY = (_sheet_x(CLAMP_HOLE_X[0]) - 0.010, FRONT_CENTER[1] + 0.028)
HOLE_CALLOUT_PRECISION = {"hw-diam": 3}
TAP_CALLOUT_PRECISION = {"hw-tapdrldia": 3}
_TAP_DRILL_VARIABLES = ("hw-tapdrldia", "hw-thrutapdrldia")
PIN_CALLOUT_PRECISION = {
    "hw-diam": HANGER_PIN_HOLE_PLACES,
    "hw-depth": HANGER_PIN_HOLE_DEPTH_PLACES,
}

SCREW_LINE_NOTE = callouts.SCREW_LINE_NOTE
PIN_HOLE_NOTE = callouts.PIN_HOLE_NOTE
DRAWING_NOTES = callouts.DRAWING_NOTES
NOTES_XY = (0.204, 0.112)

DRILL_EXTENT = "DRILL <hw-thru>"
DRILL_PROCESS = "DRILL"
_TAP_DRILL_TOKENS = ("<hw-tapdrldia>", "<hw-thrutapdrldia>")
_NATIVE_COUNT = re.compile(r"<NUM_INST>\s*X\s*")
_THREAD_CLASS = re.compile(r"\s*(?:-\s*)?<hw-threadclass>\s*", re.IGNORECASE)

DRAWING_PRECISION_BY_NAME = {
    name: places
    for names in DRAWING_PRECISION.values()
    for name, places in names.items()
}

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md).
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_mg_wheel_bar"
_GEOM = "mg_wheel_bar_geom"
_FRAME = (
    (_GEOM, "LEFT_END_X"),
    (_GEOM, "BAR_TOP_ABOVE_ROW"),
    ("_column_clamp_interface", "BAR_DEPTH"),
)
_TOP_Y = BAR_TOP_ABOVE_ROW
_BOTTOM_Y = BAR_TOP_ABOVE_ROW - BAR_SIDE
_FRONT_Z = -BAR_DEPTH / 2.0
_INTO_FRONT = (0.0, 0.0, 1.0)


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    model_sources=(*_FRAME, (_GEOM, "BAR_LENGTH"), (_GEOM, "BAR_SIDE")),
    precision_sources=("DRAWING_PRECISION", (_SELF, "DRAWING_PRECISION_BY_NAME")),
)
requirement(
    "left_end",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), -LEFT_END_X),),
    requirements=("plane",),
    fields={"plane": (_plane("x", LEFT_END_X), _FRAME)},
)
requirement(
    "right_end",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), -LEFT_END_X),),
    requirements=("length",),
    fields={
        "plane": (_plane("x", -LEFT_END_X), (*_FRAME, (_GEOM, "BAR_LENGTH"))),
        "length": (
            limits(BAR_LENGTH, _P["Length"], unit=UNIT),
            ((_GEOM, "BAR_LENGTH"), (_GEOM, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "length_nominal": (BAR_LENGTH, ((_GEOM, "BAR_LENGTH"),)),
        "length_from": ("left_end", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"length": _P["Length"]},
)
requirement(
    "top_face",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), _TOP_Y),),
    requirements=("plane",),
    fields={"plane": (_plane("y", _TOP_Y), _FRAME)},
)
requirement(
    "bottom_face",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), -_BOTTOM_Y),),
    requirements=("height",),
    fields={
        "plane": (_plane("y", _BOTTOM_Y), (*_FRAME, (_GEOM, "BAR_SIDE"))),
        "height": (
            limits(BAR_SIDE, _P["Side"], unit=UNIT),
            ((_GEOM, "BAR_SIDE"), (_GEOM, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "height_nominal": (BAR_SIDE, ((_GEOM, "BAR_SIDE"),)),
        "height_from": ("top_face", ((_SELF, "FRONT_KEEP"),)),
    },
    precision={"height": _P["Side"]},
)
requirement(
    "front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -_FRONT_Z),),
    requirements=("plane",),
    fields={"plane": (_plane("z", _FRONT_Z), _FRAME)},
)
requirement(
    "back_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), -_FRONT_Z),),
    requirements=("depth",),
    fields={
        "plane": (_plane("z", -_FRONT_Z), _FRAME),
        "depth": (
            limits(BAR_DEPTH, _P["BarDepth"], BAR_DEPTH_BAND),
            (
                ("_column_clamp_interface", "BAR_DEPTH"),
                (_GEOM, "BAR_DEPTH_BAND"),
                (_SELF, "RIGHT_KEEP"),
            ),
        ),
        "depth_nominal": (BAR_DEPTH, (("_column_clamp_interface", "BAR_DEPTH"),)),
        "depth_from": ("front_face", ((_SELF, "RIGHT_KEEP"),)),
        "callout": (
            callouts.BAR_DEPTH_CALLOUT,
            (("mg_wheel_bar_callouts", "BAR_DEPTH_CALLOUT"),),
        ),
    },
    precision={"depth": _P["BarDepth"]},
)
_ROW = (
    limits(BORE_ROW_FROM_TOP, _P["ClampRowFromTop"], unit=UNIT),
    ("BORE_ROW_FROM_TOP", (_GEOM, "UNIT"), (_SELF, "FRONT_KEEP")),
)
_ROW_FIELDS: dict[str, Any] = {
    "height": _ROW,
    "height_nominal": (BORE_ROW_FROM_TOP, ("BORE_ROW_FROM_TOP",)),
    "height_from": ("top_face", ((_SELF, "FRONT_KEEP"),)),
}
requirement(
    "axle_bore",
    kind="hole",
    faces=(CylinderFace(AXLE_BORE_DIA),),
    requirements=("dia", "thru", "process", "station", "height"),
    fields={
        "at": ([AXLE_BORE_X, 0.0, _FRONT_Z], ((_GEOM, "AXLE_BORE_X"), *_FRAME)),
        "axis": (_INTO_FRONT, _FRAME),
        "dia": (
            list(AXLE_BORE_LIMITS),
            (("mg_wheel_bar_axle_bore", "AXLE_BORE_LIMITS"), (_SELF, "FRONT_KEEP")),
        ),
        "nominal_dia": (AXLE_BORE_DIA, ((_GEOM, "AXLE_BORE_DIA"),)),
        "thru": (True, (("mg_wheel_bar_callouts", "AXLE_BORE_CALLOUT"),)),
        "process": ("drill", ((_GEOM, "AXLE_BORE_DRILL"),)),
        "callout": (
            callouts.AXLE_BORE_CALLOUT,
            (("mg_wheel_bar_callouts", "AXLE_BORE_CALLOUT"),),
        ),
        "station": (
            limits(AXLE_BORE_STATION, _P["AxleBoreStation"], unit=UNIT),
            ("AXLE_BORE_STATION", (_GEOM, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "station_nominal": (AXLE_BORE_STATION, ("AXLE_BORE_STATION",)),
        "station_from": ("left_end", ((_SELF, "FRONT_KEEP"),)),
        **_ROW_FIELDS,
    },
    precision={
        "dia": _P["AxleBoreDia"],
        "station": _P["AxleBoreStation"],
        "height": _P["ClampRowFromTop"],
    },
)
# 2X #4-40 UNC-2B THRU pen-hanger taps on the bore row: baseline stations
# .185 +/-.005 and .585 +/-.005 from left end.
for _index, (_x, _station, _dim_name) in enumerate(
    zip(
        HANGER_SCREW_X,
        HANGER_SCREW_STATIONS,
        ("HangerStation1", "HangerStation2"),
        strict=True,
    ),
    1,
):
    requirement(
        f"hanger_tap_{_index}",
        kind="threaded_hole",
        faces=(CylinderFace(HANGER_TAP_DRILL_DIA, contains_x_mm=_x),),
        requirements=("thread", "dia", "thru", "station", "height"),
        fields={
            "at": ([_x, 0.0, _FRONT_Z], ((_GEOM, "HANGER_SCREW_X"), *_FRAME)),
            "axis": (_INTO_FRONT, _FRAME),
            "thread": (
                f"{HANGER_TAP_SPEC.size} UNC-{HANGER_TAP_SPEC.thread_class}",
                ((_GEOM, "HANGER_TAP_SPEC"),),
            ),
            "dia": (
                drilled_limits(
                    HANGER_TAP_DRILL_DIA, TAP_CALLOUT_PRECISION["hw-tapdrldia"], unit=UNIT
                ),
                ((_GEOM, "HANGER_TAP_DRILL_DIA"), (_GEOM, "UNIT"), (_SELF, "TAP_CALLOUT_PRECISION")),
            ),
            "nominal_dia": (HANGER_TAP_DRILL_DIA, ((_GEOM, "HANGER_TAP_DRILL_DIA"),)),
            "thru": (True, ((_GEOM, "HANGER_TAP_SPEC"),)),
            "station": (
                limits(_station, _P[_dim_name], unit=UNIT),
                ((_GEOM, "HANGER_SCREW_STATIONS"), (_GEOM, "UNIT"), (_SELF, "DETAIL_KEEP")),
            ),
            "station_nominal": (_station, ((_GEOM, "HANGER_SCREW_STATIONS"),)),
            "station_from": ("left_end", ((_SELF, "DETAIL_KEEP"),)),
            **_ROW_FIELDS,
        },
        precision={
            "dia": TAP_CALLOUT_PRECISION["hw-tapdrldia"],
            "station": _P[_dim_name],
            "height": _P["ClampRowFromTop"],
        },
    )
# 2X 1/16 x .25 blind alignment pin holes: native Hole Wizard feature,
# match-drilled through MHA-PN-02 at assembly; MHA-PN-08 pins bonded with
# LOCTITE 638 (Note 2).
for _index, (_y, _drop, _drop_name) in enumerate(
    zip(
        HANGER_PIN_YS,
        HANGER_PIN_DROPS,
        ("HangerPinTopDrop1", "HangerPinTopDrop2"),
        strict=True,
    ),
    1,
):
    requirement(
        f"hanger_pin_{_index}",
        kind="hole",
        faces=(CylinderFace(HANGER_PIN_HOLE_DIA, contains_y_mm=_y),),
        requirements=("dia", "depth", "process"),
        fields={
            "at": (
                [HANGER_PIN_X, _y, _FRONT_Z],
                ((_GEOM, "HANGER_PIN_X"), (_GEOM, "HANGER_PIN_YS"), *_FRAME),
            ),
            "axis": (_INTO_FRONT, _FRAME),
            "dia": (
                drilled_limits(
                    HANGER_PIN_HOLE_DIA, PIN_CALLOUT_PRECISION["hw-diam"], unit=UNIT
                ),
                ((_GEOM, "HANGER_PIN_HOLE_DIA"), (_GEOM, "UNIT"), (_SELF, "PIN_CALLOUT_PRECISION")),
            ),
            "nominal_dia": (HANGER_PIN_HOLE_DIA, ((_GEOM, "HANGER_PIN_HOLE_DIA"),)),
            "process": ("drill", ((_GEOM, "HANGER_PIN_SPEC"),)),
            "drill": (HANGER_PIN_DRILL, ((_GEOM, "HANGER_PIN_DRILL"),)),
            "depth": (
                limits(
                    HANGER_PIN_HOLE_DEPTH, PIN_CALLOUT_PRECISION["hw-depth"], unit=UNIT
                ),
                (
                    (_GEOM, "HANGER_PIN_HOLE_DEPTH"),
                    (_GEOM, "UNIT"),
                    (_SELF, "PIN_CALLOUT_PRECISION"),
                ),
            ),
            "depth_nominal": (HANGER_PIN_HOLE_DEPTH, ((_GEOM, "HANGER_PIN_HOLE_DEPTH"),)),
            "station_ref": (HANGER_PIN_STATION, ((_GEOM, "HANGER_PIN_STATION"), (_SELF, "DETAIL_KEEP"))),
            "station_ref_from": ("left_end", ((_SELF, "DETAIL_KEEP"),)),
            "height_ref": (_drop, ((_GEOM, "HANGER_PIN_DROPS"), (_SELF, "DETAIL_KEEP"))),
            "height_ref_from": ("top_face", ((_SELF, "DETAIL_KEEP"),)),
            "made_at": ("assembly", ((_SELF, "PIN_HOLE_NOTE"),)),
            "transfer": (PIN_HOLE_NOTE, ((_SELF, "PIN_HOLE_NOTE"),)),
            "callout": (
                callouts.HANGER_PIN_CALLOUT,
                (("mg_wheel_bar_callouts", "HANGER_PIN_CALLOUT"),),
            ),
        },
        precision={
            "dia": PIN_CALLOUT_PRECISION["hw-diam"],
            "depth": PIN_CALLOUT_PRECISION["hw-depth"],
            "station_ref": _P["HangerPinStation"],
            "height_ref": _P[_drop_name],
        },
    )
for _index, (_x, _station) in enumerate(zip(CLAMP_HOLE_X, CLAMP_STATIONS, strict=True), 1):
    _name = f"ClampStation{_index}"
    requirement(
        f"clamp_hole_{_index}",
        kind="hole",
        faces=(CylinderFace(CLAMP_HOLE_DIA, contains_x_mm=_x),),
        requirements=("dia", "thru", "station", "height"),
        fields={
            "at": ([_x, 0.0, _FRONT_Z], ((_GEOM, "CLAMP_HOLE_X"), *_FRAME)),
            "axis": (_INTO_FRONT, _FRAME),
            "dia": (
                drilled_limits(CLAMP_HOLE_DIA, HOLE_CALLOUT_PRECISION["hw-diam"], unit=UNIT),
                ((_GEOM, "CLAMP_HOLE_DIA"), (_GEOM, "UNIT"), (_SELF, "HOLE_CALLOUT_PRECISION")),
            ),
            "nominal_dia": (CLAMP_HOLE_DIA, ((_GEOM, "CLAMP_HOLE_DIA"),)),
            "thru": (True, ((_SELF, "DRILL_EXTENT"),)),
            "process": ("drill", ((_SELF, "DRILL_EXTENT"),)),
            "callout": (
                callouts.CLAMP_HOLE_CALLOUT,
                (("mg_wheel_bar_callouts", "CLAMP_HOLE_CALLOUT"),),
            ),
            "note": (SCREW_LINE_NOTE, ((_SELF, "SCREW_LINE_NOTE"),)),
            "station": (
                limits(_station, _P[_name], unit=UNIT),
                ((_GEOM, "CLAMP_STATIONS"), (_GEOM, "UNIT"), "CLAMP_POSITION_BAND", (_SELF, "FRONT_KEEP")),
            ),
            "station_nominal": (_station, ((_GEOM, "CLAMP_STATIONS"),)),
            "station_from": ("left_end", ((_SELF, "FRONT_KEEP"),)),
            **_ROW_FIELDS,
        },
        precision={
            "dia": HOLE_CALLOUT_PRECISION["hw-diam"],
            "station": _P[_name],
            "height": _P["ClampRowFromTop"],
        },
    )


def tap_callout_definitions(
    definitions: dict[int, str], *, count: str = "2X"
) -> dict[int, str]:
    """Format a native THRU tap callout's definition parts (5..8): DRILL after
    the drill's Ø, title-block thread class omitted, count opening first row."""
    if set(definitions) != {5, 6, 7, 8}:
        raise RuntimeError(f"unexpected tap callout parts: {definitions!r}")
    joined = "\n".join(definitions.values())
    drills = [token for token in _TAP_DRILL_TOKENS if token in joined]
    if len(drills) != 1 or joined.count(drills[0]) != 1:
        raise RuntimeError(f"tap callout has no single drill size: {definitions!r}")
    if DRILL_PROCESS in joined:
        raise RuntimeError(f"tap callout already carries its rows: {definitions!r}")
    (drill,) = drills
    updated = {
        key: text.replace(drill, f"{drill} {DRILL_PROCESS}", 1)
        for key, text in definitions.items()
    }
    thread_parts = [
        key for key, text in updated.items() if "<hw-threadclass>" in text.lower()
    ]
    if len(thread_parts) != 1:
        raise RuntimeError(f"tap thread line is not in one callout part: {updated!r}")
    tkey = thread_parts[0]
    updated[tkey] = re.sub(r" {2,}", " ", _THREAD_CLASS.sub(" ", updated[tkey])).rstrip()
    owners = [key for key, text in updated.items() if _NATIVE_COUNT.search(text)]
    if len(owners) > 1:
        raise RuntimeError(f"tap callout carries more than one count: {updated!r}")
    for owner in owners:
        updated[owner] = _NATIVE_COUNT.sub("", updated[owner], count=1)
    first = next(key for key in (5, 6, 7, 8) if updated[key].strip())
    updated[first] = f"{count} {updated[first].lstrip()}"
    return updated


@_telemetry.traced("drawing.mg_wheel_bar.format_tap_callout", label_param="label")
def _format_tap_callout(display: Any, *, label: str) -> None:
    display = _early_bound(display, "IDisplayDimension")
    definitions = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    updated = tap_callout_definitions(definitions, count="2X")
    for definition, writable in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition] != definitions[definition]:
            display.SetText(writable, updated[definition])
    persisted = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    resolved = "\n".join(str(display.GetText(part) or "") for part in (1, 2, 3, 4))
    if persisted != updated or resolved.count("DRILL") != 1:
        raise RuntimeError(
            f"{label}: tap callout did not persist: {persisted!r}, resolved {resolved!r}"
        )


def _set_tap_drill_precision(display: Any, *, label: str) -> None:
    """Print the tap callout's drill diameter at three places using whichever
    native variable (hw-tapdrldia or hw-thrutapdrldia) the feature exposes."""
    native = _early_bound(display, "IDisplayDimension")
    definition = "\n".join(str(native.GetText(part) or "") for part in (5, 6, 7, 8))
    names = [name for name in _TAP_DRILL_VARIABLES if f"<{name}>" in definition]
    if len(names) != 1:
        raise RuntimeError(f"{label}: no single tap drill variable in {definition!r}")
    set_hole_callout_precision(
        display, {names[0]: TAP_CALLOUT_PRECISION["hw-tapdrldia"]}, label=label
    )


@_telemetry.traced("drawing.mg_wheel_bar.part_authored_text")
def _assert_part_authored_text(adapter: Any, annotations: list[Any]) -> None:
    wanted = callouts.authored_by_name()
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
        raise RuntimeError(f"authored dimensions not printed exactly once: {counts!r}")
    printed = {
        (name, lane): str(displays[name][0].GetText(lane) or "")
        for name, lanes in wanted.items()
        for lane in lanes
    }
    wrong = {
        key: text
        for key, text in printed.items()
        if callouts.callout_rows(text) != callouts.callout_rows(wanted[key[0]][key[1]])
    }
    if wrong:
        raise RuntimeError(
            f"imported dimension text differs from the part's: {wrong!r}"
        )


@_telemetry.traced("drawing.mg_wheel_bar.axle_bore_limits")
def _assert_axle_bore_limits(adapter: Any, annotations: list[Any]) -> None:
    """The axle bore's Ø imported as its part's LIMIT pair (mg_wheel_bar_spec.
    AXLE_BORE_LIMITS, build_mg_wheel_bar._axle_bore_limits) at its places:
    a lost type or precision would print a bare Ø.1875 on the title block's
    drilled row under a callout that states the LIMIT's clearance."""
    name = "AxleBoreDia"
    displays = [
        _early_bound(
            _early_bound(annotation, "IAnnotation").GetSpecificAnnotation(),
            "IDisplayDimension",
        )
        for annotation in annotations
        if dimension_name(adapter, annotation) == name
    ]
    if len(displays) != 1:
        raise RuntimeError(f"{name} printed {len(displays)} times, not once")
    display = displays[0]
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    value = float(dimension.SystemValue)
    read = (
        value + float(tolerance.GetMinValue()),
        value + float(tolerance.GetMaxValue()),
    )
    places = DRAWING_PRECISION["AxleBoreProfile"][name]
    if (
        int(tolerance.Type) != TOL_TYPE_LIMIT
        or not all(
            math.isclose(got, want / 1000.0, abs_tol=1e-9)
            for got, want in zip(read, AXLE_BORE_LIMITS, strict=True)
        )
        or int(display.GetPrimaryTolPrecision2()) != places
    ):
        raise RuntimeError(
            f"{name} lost its part's LIMIT: type {int(tolerance.Type)}, "
            f"{read!r} m, tolerance places {int(display.GetPrimaryTolPrecision2())}"
        )


@_telemetry.traced("drawing.mg_wheel_bar.hole_callout_below", label_param="label")
def _add_below_rows(display: Any, rows: str, *, label: str) -> None:
    display = _early_bound(display, "IDisplayDimension")
    definitions = {part: str(display.GetText(part) or "") for part in (5, 6, 7)}
    below = str(display.GetText(8) or "").rstrip()
    updated = f"{below}\n{rows}" if below else rows
    display.SetText(callouts.CALLOUT_BELOW, updated)
    definition = callouts.callout_rows(str(display.GetText(8) or ""))
    resolved = callouts.callout_rows(str(display.GetText(callouts.CALLOUT_BELOW) or ""))
    appended = callouts.callout_rows(rows)
    if (
        definition != callouts.callout_rows(updated)
        or resolved[-len(appended) :] != appended
        or any(
            str(display.GetText(part) or "") != text
            for part, text in definitions.items()
        )
    ):
        raise RuntimeError(
            f"{label}: callout rows or native definitions did not persist: "
            f"definition={definition!r} resolved={resolved!r}"
        )


@_telemetry.traced("drawing.mg_wheel_bar.drill_extent", label_param="label")
def _drill_after_size(display: Any, *, label: str) -> None:
    display = _early_bound(display, "IDisplayDimension")
    definitions = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    native = "\n".join(definitions.values())
    if (
        native.count("<hw-diam>") != 1
        or native.count("<hw-thru>") != 1
        or "DRILL" in native
        or native.index("<hw-diam>") > native.index("<hw-thru>")
    ):
        raise RuntimeError(f"{label}: unexpected native hole callout {definitions!r}")
    updated = {
        part: text.replace("<hw-thru>", DRILL_EXTENT) for part, text in definitions.items()
    }
    for definition, writable in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition] != definitions[definition]:
            display.SetText(writable, updated[definition])
    persisted = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    resolved = "\n".join(str(display.GetText(part) or "") for part in (1, 2, 3, 4))
    if persisted != updated or resolved.count("DRILL") != 1:
        raise RuntimeError(
            f"{label}: drill extent did not persist: {persisted!r}, resolved {resolved!r}"
        )


@_telemetry.traced("drawing.mg_wheel_bar.blind_drill_callout", label_param="label")
def _format_blind_drill_callout(display: Any, *, drill_label: str, label: str) -> None:
    """Insert ``<drill_label> DRILL`` after ``<hw-diam>`` on a native blind
    Hole Wizard callout while preserving ``<HOLE-DEPTH> <hw-depth>`` natively."""
    display = _early_bound(display, "IDisplayDimension")
    definitions = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    native = "\n".join(definitions.values())
    if (
        native.count("<hw-diam>") != 1
        or native.count("<hw-depth>") != 1
        or "DRILL" in native
    ):
        raise RuntimeError(f"{label}: unexpected blind drill callout {definitions!r}")
    process = f"{drill_label} {DRILL_PROCESS}"
    updated = {
        part: text.replace("<hw-diam>", f"<hw-diam>\n{process}")
        for part, text in definitions.items()
    }
    for definition, writable in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition] != definitions[definition]:
            display.SetText(writable, updated[definition])
    persisted = {part: str(display.GetText(part) or "") for part in (5, 6, 7, 8)}
    resolved = "\n".join(str(display.GetText(part) or "") for part in (1, 2, 3, 4))
    if persisted != updated or resolved.count(process) != 1:
        raise RuntimeError(
            f"{label}: blind drill callout did not persist: {persisted!r}, resolved {resolved!r}"
        )


def _create_detail_view(
    adapter: Any,
    parent_view: Any,
    *,
    model_center_mm: tuple[float, float, float],
    radius_mm: float,
    view_xy: tuple[float, float],
    detail_label: str,
    scale: tuple[int, int],
    label: str,
) -> Any:
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    sketch_manager = _early_bound(draw.SketchManager, "ISketchManager")
    if not ddoc.ActivateView(view_name(adapter, parent_view)):
        raise RuntimeError(f"failed to activate detail parent view ({label})")
    draw.ClearSelection2(True)
    center_m = tuple(value / 1000.0 for value in model_center_mm)
    rim_m = (center_m[0] + radius_mm / 1000.0, center_m[1], center_m[2])
    sheet = [
        model_point_in_view(adapter, parent_view, point, label=f"{label} {name}")
        for name, point in (("centre", center_m), ("rim", rim_m))
    ]
    sketch = _early_bound(_early_bound(parent_view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    math_utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in sheet:
        point = _early_bound(
            math_utility.CreatePoint(double_array([float(x), float(y), 0.0])),
            "IMathPoint",
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    previous_add_to_db = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    try:
        circle = sketch_manager.CreateCircle(*points[0], *points[1])
    finally:
        sketch_manager.AddToDB = previous_add_to_db
    if circle is None:
        raise RuntimeError(f"failed to sketch the detail circle ({label})")
    selection_manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    selection_data = selection_manager.CreateSelectData()
    selection_data.View = parent_view
    selectable = _sw_type_info.early_bound_or_flag(circle, "ISketchSegment", "Select4")
    if not selectable.Select4(False, selection_data):
        raise RuntimeError(f"failed to select the detail circle ({label})")
    detail = ddoc.CreateDetailViewAt4(
        float(view_xy[0]),
        float(view_xy[1]),
        0.0,
        0,  # swDetViewSTANDARD
        float(scale[0]),
        float(scale[1]),
        detail_label,
        1,  # swDetCircleCIRCLE
        True,  # FullOutline
        False,  # JaggedOutline
        False,  # NoOutline
        5,
    )
    draw.ClearSelection2(True)
    if detail is None:
        raise RuntimeError(f"CreateDetailViewAt4 returned no view ({label})")
    detail = _sw_type_info.early_bound_or_flag(
        detail, "IView", "SetViewPosition", "Position"
    )
    rebuild_drawing(adapter, label=f"create detail view {detail_label}")
    landed = view_xy
    for _attempt in range(4):
        outline = tuple(float(v) for v in detail.GetOutline())
        landed = ((outline[0] + outline[2]) / 2.0, (outline[1] + outline[3]) / 2.0)
        anchor = tuple(float(v) for v in detail.Position)
        if max(abs(landed[0] - view_xy[0]), abs(landed[1] - view_xy[1])) < 0.0002:
            break
        moved = (
            anchor[0] + view_xy[0] - landed[0],
            anchor[1] + view_xy[1] - landed[1],
        )
        if not detail.SetViewPosition(double_array(list(moved)), False):
            raise RuntimeError(f"failed to position the detail view ({label})")
        rebuild_drawing(adapter, label=f"place detail view {detail_label}")
    else:
        raise RuntimeError(
            f"detail {detail_label} outline centre stayed at {landed}, requested {view_xy}"
        )
    settle_detail_projection(
        adapter,
        detail,
        center_m,
        ink_xy=landed,
        tolerance_xy=(0.0005, 0.0005),
        label=f"detail {detail_label}",
    )
    return detail


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open wheel-bar source", adapter.open_model(str(SOURCE)))
    part_model = adapter.currentModel
    read_required_properties(
        part_model,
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
            0: "Wheel Bar Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "wheel bar; steel support bar; drilled axle bore; tapped and clearance holes",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    # *Back looks onto the model's -Z (bar front) face where pn-pen-hanger
    # mounts and the blind 1/16 pin holes enter as visible solid circles.
    front = place_view(adapter, str(SOURCE), "*Back", *FRONT_CENTER, scale=(1, 1))
    right = place_view(adapter, str(SOURCE), "*Left", *RIGHT_CENTER, scale=(1, 1))
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 2))
    set_hidden_lines_removed(adapter, iso)
    set_hidden_lines_removed(adapter, front)
    set_hidden_lines_removed(adapter, right)

    front_annotations = hidden_sketches.curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    right_annotations = curate_view_dimensions(
        adapter,
        right,
        keep=RIGHT_KEEP,
        view_label="right",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    with hidden_sketches.part_sketches_shown(
        adapter,
        part_model,
        ("BoreRowReference",),
        label="hanger detail",
        base_view=front,
    ):
        detail = _create_detail_view(
            adapter,
            front,
            model_center_mm=DETAIL_MODEL_CENTER_MM,
            radius_mm=DETAIL_RADIUS_MM,
            view_xy=DETAIL_CENTER,
            detail_label="A",
            scale=DETAIL_SCALE,
            label="hanger end detail A",
        )
        set_hidden_lines_removed(adapter, detail)
        detail_annotations = hidden_sketches.curate_view_dimensions(
            adapter,
            detail,
            keep=DETAIL_KEEP,
            view_label="detail A",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        )
    position_section_caption(adapter, detail, DETAIL_CAPTION_XY, label="detail A")

    for annotation in detail_annotations:
        name = dimension_name(adapter, annotation)
        if name in PIN_REFERENCE_DIMENSIONS:
            set_reference_dimension(adapter, annotation, label=f"pin ref {name}")

    annotations = [*front_annotations, *right_annotations, *detail_annotations]
    _assert_part_authored_text(adapter, annotations)
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    _assert_axle_bore_limits(adapter, annotations)
    if not auto_center_marks(adapter, front, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to wheel-bar front view")
    if not auto_center_marks(adapter, detail, holes=True, size=0.0020):
        raise RuntimeError("failed to add ASME center marks to wheel-bar detail A")

    # Native Hole Wizard callout for 2X #4-40 UNC THRU hanger taps on Detail A
    # (visible face is z = -BAR_DEPTH / 2.0 on *Back).
    detail_edges = scan_view_edges(detail, label="wheel-bar detail A")
    hanger_tap_rim = detail_edges.circle_at(
        (HANGER_SCREW_X[1], 0.0, -BAR_DEPTH / 2.0),
        HANGER_TAP_DRILL_DIA / 2.0,
        axis=(0.0, 0.0, 1.0),
        label="pen-hanger tap rim",
        radius_tol_mm=0.025,
    ).edge
    tap_callout = add_native_hole_callout(
        adapter,
        detail,
        edge=hanger_tap_rim,
        callout_xy=HANGER_TAP_CALLOUT_XY,
        label="pen-hanger tapped holes",
    )
    _format_tap_callout(tap_callout, label="pen-hanger tapped holes")
    _set_tap_drill_precision(tap_callout, label="pen-hanger tapped holes")
    _add_below_rows(
        tap_callout, callouts.HANGER_TAP_CALLOUT, label="pen-hanger tapped holes"
    )

    # Native Hole Wizard callout for 2X 1/16 x .25 blind alignment pin holes on
    # Detail A (owns both Ø.0625 and ↧ .25 natively from the model).
    hanger_pin_rim = detail_edges.circle_at(
        (HANGER_PIN_X, HANGER_PIN_YS[1], -BAR_DEPTH / 2.0),
        HANGER_PIN_HOLE_DIA / 2.0,
        axis=(0.0, 0.0, 1.0),
        label="pen-hanger alignment pin rim",
        radius_tol_mm=0.025,
    ).edge
    pin_callout = add_native_hole_callout(
        adapter,
        detail,
        edge=hanger_pin_rim,
        callout_xy=HANGER_PIN_CALLOUT_XY,
        label="pen-hanger alignment pin holes",
    )
    _format_blind_drill_callout(
        pin_callout,
        drill_label=HANGER_PIN_DRILL,
        label="pen-hanger alignment pin holes",
    )
    set_hole_callout_precision(
        pin_callout, PIN_CALLOUT_PRECISION, label="pen-hanger alignment pin holes"
    )
    _add_below_rows(
        pin_callout, callouts.HANGER_PIN_CALLOUT, label="pen-hanger alignment pin holes"
    )

    # Native Hole Wizard callout for 2X #8 clamp clearance holes on Front view.
    front_edges = scan_view_edges(front, label="wheel-bar front")
    clamp_rim = front_edges.circle_at(
        (CLAMP_HOLE_X[0], 0.0, -BAR_DEPTH / 2.0),
        CLAMP_HOLE_DIA / 2.0,
        axis=(0.0, 0.0, 1.0),
        label="first clamp hole rim",
        radius_tol_mm=0.025,
    ).edge
    clamp_callout = add_native_hole_callout(
        adapter,
        front,
        edge=clamp_rim,
        callout_xy=CLAMP_CALLOUT_XY,
        label="column-clamp clearance holes",
    )
    _drill_after_size(clamp_callout, label="column-clamp clearance holes")
    set_hole_callout_precision(
        clamp_callout, HOLE_CALLOUT_PRECISION, label="column-clamp clearance holes"
    )
    _add_below_rows(
        clamp_callout, callouts.CLAMP_HOLE_CALLOUT, label="column-clamp clearance holes"
    )

    add_property_linked_note(adapter, "Isometric View Note", 0.346, 0.148)
    drawing = _early_bound(adapter.currentModel, "IDrawingDoc")
    drawing.ActivateView("")
    if drawing.ActiveDrawingView is not None:
        raise RuntimeError("cannot leave view context for the sheet notes")
    # mg-wheel-bar RV-08 (SCREW_LINE_NOTE) + Note 2 (PIN_HOLE_NOTE).
    if add_note(adapter, DRAWING_NOTES, *NOTES_XY) is None:
        raise RuntimeError("sheet notes: InsertNote failed")

    removed_tap_labels = remove_notes_matching(adapter, "Tapped Hole")
    _telemetry.info(f"removed {removed_tap_labels} automatic tapped-hole label(s)")
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Wheel Bar Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        redundant_note_substrings=("Tapped Hole",),
        expected_redundant_notes=0,
        settled_checks=(lambda: _assert_axle_bore_limits(adapter, annotations),),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

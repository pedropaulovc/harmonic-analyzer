r"""Create the manufacturing drawing for the transgear thrust washer (MHA-PD-30).

A turned steel washer: Ø.45 O.D., .06 thick, a #30 drilled bore.  The end
view (``*Front``, looking along -Z at the nut face) carries the O.D. and the
bore's native hole callout, each on a near-side leader that stops at its
own rim (no line through the centre, so the two never cross); the edge view
(``*Top`` turned a quarter turn, as it sits in the lathe, model +Z to
paper-left) carries the thickness and both faces' thrust finishes.  The
sheet prints decimal inch (the part's ``drawing_unit``); the model keeps its
millimetre nominals.

Run with SolidWorks open::

    uv run python cad\scripts\draw_pd_transgear_thrust_washer.py pd-transgear-thrust-washer
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import dimension_name, place_view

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
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision
from _drawing_finish import add_surface_finish
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_leaders import set_near_side_diameter
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gear_drawing_entities import visible_circle_edge
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _hole_spec import drill_process
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from pd_transgear_thrust_washer_spec import (
    BORE_DIA,
    BORE_PLACES,
    BORE_SPEC,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    ISOMETRIC_VIEW_SCALE,
    OD,
    SURFACE_FINISHES,
    THICKNESS,
    UNIT,
    WALL_WORST,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_transgear_thrust_washer"]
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

# A Ø11.4 x 1.5 washer: 5:1 keeps the thickness and both finishes legible.
SHEET_SCALE = (5.0, 1.0)
VIEW_SCALE = (5, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1] / 1000.0  # model mm -> sheet m
PROFILE_ANGLE = -math.pi / 2.0
PROFILE_CENTER = (0.200, 0.170)
END_CENTER = (0.090, PROFILE_CENTER[1])
ISO_CENTER = (0.330, 0.190)

_PROFILE_NOSE_X = PROFILE_CENTER[0] + THICKNESS * _S / 2.0  # z 0, right end
_PROFILE_NUT_X = PROFILE_CENTER[0] - THICKNESS * _S / 2.0  # z THICKNESS, left
_PROFILE_TOP = PROFILE_CENTER[1] + OD * _S / 2.0
_PROFILE_BOTTOM = PROFILE_CENTER[1] - OD * _S / 2.0

END_KEEP = {"WasherOd": (END_CENTER[0] + 0.040, END_CENTER[1] + 0.045)}
PROFILE_KEEP = {"WasherThickness": (PROFILE_CENTER[0] + 0.020, _PROFILE_BOTTOM - 0.020)}
BORE_CALLOUT_XY = (END_CENTER[0] - 0.045, END_CENTER[1] - 0.045)
# The #30 prints its exact decimal, .1285 (rule 3).
BORE_CALLOUT_PRECISION = {"hw-diam": BORE_PLACES}

# Each face picked on its edge below the axis; the nut face's symbol left of
# the profile, the nose face's right of it.
_FACE_PICK_DOWN = PROFILE_CENTER[1] - (BORE_DIA + OD) / 4.0 * _S
FACE_FINISHES = {
    "nut_face": (
        (_PROFILE_NUT_X, _FACE_PICK_DOWN),
        (_PROFILE_NUT_X - 0.035, _PROFILE_TOP + 0.010),
    ),
    "nose_face": (
        (_PROFILE_NOSE_X, _FACE_PICK_DOWN),
        (_PROFILE_NOSE_X + 0.008, _PROFILE_BOTTOM + 0.004),
    ),
}
FINISH_CHAR_HEIGHT = 0.0025
ISO_NOTE_XY = (0.305, 0.145)

# Feature-export declarations in the part frame (extruded along +Z; nose
# face at z = 0 the datum, nut face at z = THICKNESS).  O.D. and thickness
# .XX, the bore the DRILLED HOLES row.
DRAWING_NOTES = ""
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_transgear_thrust_washer"
part_metadata(
    model_sources=("THICKNESS", "OD", "BORE_DIA"),
    precision_sources=("DRAWING_PRECISION_BY_NAME",),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("THICKNESS",)),
        "outward": ([0.0, 0.0, -1.0], ("THICKNESS",)),
    },
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), THICKNESS),),
    requirements=("length",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": THICKNESS}, ("THICKNESS",)),
        "outward": ([0.0, 0.0, 1.0], ("THICKNESS",)),
        "length": (
            limits(THICKNESS, _P["WasherThickness"], unit=UNIT),
            ("THICKNESS", "UNIT", (_SELF, "PROFILE_KEEP")),
        ),
        "length_nominal": (THICKNESS, ("THICKNESS",)),
        "length_from": ("datum_end", ((_SELF, "PROFILE_KEEP"),)),
    },
    precision={"length": _P["WasherThickness"]},
)
requirement(
    "outer",
    kind="diameter",
    faces=(CylinderFace(OD),),
    requirements=("dia",),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("OD",)),
        "at": ([0.0, 0.0, 0.0], ("OD",)),
        "span": ([0.0, THICKNESS], ("THICKNESS",)),
        "dia": (
            limits(OD, _P["WasherOd"], unit=UNIT),
            ("OD", "UNIT", (_SELF, "END_KEEP")),
        ),
        "dia_nominal": (OD, ("OD",)),
    },
    precision={"dia": _P["WasherOd"]},
)
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(BORE_DIA),),
    requirements=("dia", "thru"),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("BORE_DIA",)),
        "at": ([0.0, 0.0, 0.0], ("BORE_DIA",)),
        "span": ([0.0, THICKNESS], ("THICKNESS",)),
        "dia": (
            drilled_limits(BORE_DIA, BORE_PLACES, unit=UNIT),
            ("BORE_DIA", "UNIT", (_SELF, "BORE_CALLOUT_XY")),
        ),
        "nominal_dia": (BORE_DIA, ("BORE_DIA",)),
        "thru": (True, ("BORE_SPEC",)),
        "process": ("drill", ("BORE_SPEC",)),
        "wall_min": (
            WALL_WORST,
            ("WALL_WORST",),
        ),
    },
    precision={"dia": BORE_PLACES},
)


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open transgear-thrust-washer source", adapter.open_model(str(SOURCE)))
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
            0: "Transgear Thrust Washer Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "transgear cluster thrust washer; turned steel",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    end = place_view(adapter, str(SOURCE), "*Front", *END_CENTER, scale=VIEW_SCALE)
    profile = place_view(adapter, str(SOURCE), "*Top", *PROFILE_CENTER, scale=VIEW_SCALE)
    native_profile = _early_bound(profile, "IView")
    native_profile.Angle = PROFILE_ANGLE
    if (
        abs(math.remainder(float(native_profile.Angle) - PROFILE_ANGLE, 2.0 * math.pi))
        > 1e-9
    ):
        raise RuntimeError("failed to lay the washer edge view horizontal")
    drawing_model.EditRebuild3()
    iso = place_view(
        adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISOMETRIC_VIEW_SCALE
    )
    for view in (end, profile, iso):
        set_hidden_lines_removed(adapter, view)

    end_annotations = curate_view_dimensions(
        adapter,
        end,
        keep=END_KEEP,
        view_label="washer end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    profile_annotations = curate_view_dimensions(
        adapter,
        profile,
        keep=PROFILE_KEEP,
        view_label="washer edge",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*end_annotations, *profile_annotations]
    if {dimension_name(adapter, item) for item in annotations} != set(END_KEEP) | set(
        PROFILE_KEEP
    ):
        raise RuntimeError("the washer sheet did not import every marked dimension")
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    od_dimensions = [
        item for item in end_annotations if dimension_name(adapter, item) == "WasherOd"
    ]
    if len(od_dimensions) != 1:
        raise RuntimeError(f"expected one washer WasherOd, found {len(od_dimensions)}")
    set_near_side_diameter(od_dimensions[0], "washer O.D. near-side leader")
    add_view_centerline(
        adapter,
        profile,
        face_xy=(PROFILE_CENTER[0], PROFILE_CENTER[1] + OD * _S / 4.0),
        label="thrust washer axis centerline",
    )

    bore_callout = add_native_hole_callout(
        adapter,
        end,
        edge=visible_circle_edge(adapter, end, BORE_DIA),
        callout_xy=BORE_CALLOUT_XY,
        label="washer bore",
        process=drill_process(BORE_SPEC),
    )
    set_hole_callout_precision(bore_callout, BORE_CALLOUT_PRECISION, label="washer bore")
    # The drill's leader comes in from outside and stops on the bore's near
    # rim, clear of the O.D.'s leader on the far quadrant.
    set_near_side_diameter(
        _early_bound(bore_callout, "IDisplayDimension").GetAnnotation(),
        "washer bore near-side leader",
    )
    rebuild_drawing(adapter, label="washer near-side leaders")

    for key, label in (
        ("nut_face", "washer nut face finish"),
        ("nose_face", "washer nose face finish"),
    ):
        pick, symbol = FACE_FINISHES[key]
        add_surface_finish(
            adapter,
            profile,
            edge_xy=pick,
            symbol_xy=symbol,
            control=surface_finish_by_key(SURFACE_FINISHES, key),
            label=label,
            char_height=FINISH_CHAR_HEIGHT,
        )

    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Transgear Thrust Washer Manufacturing Drawing",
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

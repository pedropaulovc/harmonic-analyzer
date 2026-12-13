r"""Create the machinist drawing for MHA-DT-39, the cone tip end screw.

A stock McMaster 91794A559 slotted fillister screw with one shop operation:
the 1/16 pivot hole drilled concentric in its threaded end (owner decision C1
keyed, 2026-11-09; owner ruling 2026-11-24, fit audit question 11).  The
MHA-DT-34 ferrule's layout: the end view, looking at the threaded end,
carries the hole's centre mark, the cutting plane and the hole's
untoleranced diameter with the drill and the depth, the fit and
its mate and the wall to the thread root below it (drawing-guidelines.md
rules 4, 7, 12, 20, 26; dt_cone_tip_block's dowel-hole form); the
longitudinal section A-A shows the hole on cut edges (rule 9).  Note 1 names
the stock; everything else is the supplier's (reference).

Run with SolidWorks open::

    uv run python cad\scripts\draw_dt_cone_tip_end_screw.py dt-cone-tip-end-screw
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    place_view,
)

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
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _mcmaster_91794a559 import SKU, THREAD, THREAD_CLASS
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _section_axis import create_section_axis_centerline, position_section_caption
from _session import run_build
import _telemetry
from dt_cone_tip_end_screw_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    END_HOLE_CALLOUT,
    END_HOLE_DEPTH,
    END_HOLE_DIA,
    END_HOLE_DRILL,
    END_HOLE_WALL_PRINTED_IN,
    HEAD_DIA,
    HEAD_H,
    HEAD_RADIUS,
    ISOMETRIC_VIEW_SCALE,
    OVERALL_LENGTH,
    PIVOT_NUMBER,
    SHANK_LEN,
    STOCK_NOTE,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cone_tip_end_screw"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)

# 21.9 long over a Ø10.5 head at 4:1 reads 88 x 42 on the sheet.
SHEET_SCALE = (4.0, 1.0)
VIEW_SCALE = (4, 1)
# End view offset right so the hole callout fits on its left at mid-height.
END_CENTER = (0.110, 0.165)
SECTION_CENTER = (0.215, 0.165)
ISO_CENTER = (0.365, 0.215)
CAPTION_XY = (0.200, 0.110)
# Isometric label directly under the pictorial.
ISO_NOTE_POS = (0.340, 0.176)
NOTES_XY = (0.030, 0.085)

_S = VIEW_SCALE[0] / VIEW_SCALE[1] / 1000.0  # model mm -> sheet m
HEAD_R = HEAD_RADIUS * _S
# Section lays the axis horizontal, centered on the screw length; arrows point
# right, so the threaded end facing the end view is on the right edge.
TIP_X = SECTION_CENTER[0] + (OVERALL_LENGTH / 2.0) * _S
HOLE_FLOOR_X = TIP_X - END_HOLE_DEPTH * _S
if not SECTION_CENTER[0] < HOLE_FLOOR_X < TIP_X:
    raise AssertionError("MHA-DT-39 hole lies outside its section's right half")

# Hole diameter and depth callout are imported in the end view (facing the rim)
# and placed left at mid-height so the leader clears the cutting-line arrows
# and letters. The model dimension prints the 4-place drill size cleanly
# (native cut-extrude hole callouts truncated to 2 places). Section is unannotated.
END_KEEP = {"EndHoleDia": (0.047, 0.172)}
CALLOUT_HALF_WIDTH = 0.0305
DIMENSION_CALLOUTS = {"EndHoleDia": END_HOLE_CALLOUT}
# The end view looks at the threaded end along model +Y: its vertical runs
# along model Z, so a vertical cut through the centre is the Right plane.
CUT_START = (END_CENTER[0], END_CENTER[1] - HEAD_R - 0.006)
CUT_END = (END_CENTER[0], END_CENTER[1] + HEAD_R + 0.006)

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md) in the stock fillister frame (axis +Y, head up,
# under-head at y = 0, TipFace at y = -SHANK_LEN). Shop feature: 1/16" drilled
# hole from TipFace (4-place drill size, .XX depth, floored MIN wall to thread
# root). Undimensioned stock head is declared as catalog reference for lathe
# workholding.
DRAWING_NOTES = STOCK_NOTE
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_cone_tip_end_screw"
_STOCK = "_mcmaster_91794a559"
part_metadata(
    model_sources=((_STOCK, "SHANK_LEN"), (_STOCK, "HEAD_DIA"), "END_HOLE_DIA"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "tip_face",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), SHANK_LEN),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "y", "value": -SHANK_LEN},
            ((_STOCK, "SHANK_LEN"),),
        ),
        "outward": ([0.0, -1.0, 0.0], ((_STOCK, "SHANK_LEN"),)),
        "thread": (
            f"{THREAD} UNF-{THREAD_CLASS}",
            ((_STOCK, "THREAD"), (_STOCK, "THREAD_CLASS"), "STOCK_NOTE"),
        ),
        "stock": (SKU, ((_STOCK, "SKU"), "STOCK_NOTE")),
    },
)
requirement(
    "head",
    kind="outside_cylinder",
    faces=(CylinderFace(HEAD_DIA),),
    requirements=("dia_ref",),
    fields={
        "at": ([0.0, 0.0, 0.0], ((_STOCK, "HEAD_H"),)),
        "axis": ([0.0, 1.0, 0.0], ((_STOCK, "HEAD_H"),)),
        "dia_ref": (HEAD_DIA, ((_STOCK, "HEAD_DIA"), "STOCK_NOTE")),
        "length_nominal": (HEAD_H, ((_STOCK, "HEAD_H"),)),
    },
)
requirement(
    "end_hole",
    kind="hole",
    faces=(CylinderFace(END_HOLE_DIA),),
    requirements=("dia", "depth", "wall_min"),
    fields={
        "at": ([0.0, -SHANK_LEN, 0.0], ((_STOCK, "SHANK_LEN"),)),
        "axis": ([0.0, 1.0, 0.0], ((_STOCK, "SHANK_LEN"),)),
        "dia": (
            drilled_limits(END_HOLE_DIA, _P["EndHoleDia"], unit=UNIT),
            ("END_HOLE_DIA", "END_HOLE_BAND", "UNIT", (_SELF, "END_KEEP")),
        ),
        "nominal_dia": (END_HOLE_DIA, ("END_HOLE_DIA",)),
        "depth": (
            limits(END_HOLE_DEPTH, _P["EndHoleDepth"], unit=UNIT),
            ("END_HOLE_DEPTH", "UNIT", "END_HOLE_CALLOUT"),
        ),
        "depth_nominal": (END_HOLE_DEPTH, ("END_HOLE_DEPTH",)),
        "process": ("drill", ("END_HOLE_CALLOUT",)),
        "drill": (END_HOLE_DRILL, ("END_HOLE_CALLOUT",)),
        "mate": (PIVOT_NUMBER, ("END_HOLE_CALLOUT", "STOCK_NOTE")),
        "wall_min": (
            END_HOLE_WALL_PRINTED_IN * 25.4,
            ("END_HOLE_WALL_PRINTED_IN", "END_HOLE_CALLOUT"),
        ),
        "callout": (
            END_HOLE_CALLOUT.replace("<HOLE-DEPTH>", "\u21a7"),
            ("END_HOLE_CALLOUT", (_SELF, "DIMENSION_CALLOUTS")),
        ),
    },
    precision={"dia": _P["EndHoleDia"], "depth": _P["EndHoleDepth"]},
)


def _set_connected_section_lines(drawing_model: Any) -> None:
    """One whole cutting-plane line joins each pair of section arrows.

    swDetailingSectionViewLineStyleDisplay (542) = StandardWithConnector (0),
    as in draw_fr_rocker_arm_support and draw_dt_cone_swing_platform
    (rule 9: arrows standing alone are not a cutting plane).
    """
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    if not extension.SetUserPreferenceInteger(542, 0, 0):
        raise RuntimeError("failed to set connected section cutting line")
    if extension.GetUserPreferenceInteger(542, 0) != 0:
        raise RuntimeError("section cutting-line style did not persist")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open cone-tip-end-screw source", adapter.open_model(str(SOURCE)))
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
        unit=UNIT,
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Cone Tip End Screw Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "cone tip end screw; McMaster 91794A559 with a drilled pivot hole",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    _set_connected_section_lines(drawing_model)
    end = place_view(adapter, str(SOURCE), "*Bottom", *END_CENTER, scale=VIEW_SCALE)
    section = create_section_view(
        adapter,
        end,
        line_start=CUT_START,
        line_end=CUT_END,
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="end screw longitudinal section",
    )
    position_section_caption(adapter, section, CAPTION_XY, label="end screw")
    iso = place_view(
        adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISOMETRIC_VIEW_SCALE
    )
    for view in (end, section, iso):
        set_hidden_lines_removed(adapter, view)

    annotations = curate_view_dimensions(
        adapter,
        end,
        keep=END_KEEP,
        view_label="end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # Decimal places are authored on the part; verify import preserved them.
    assert_imported_precision(
        adapter,
        annotations,
        {name: DRAWING_PRECISION_BY_NAME[name] for name in END_KEEP},
    )
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS, location="below")
    rebuild_drawing(adapter, label="MHA-DT-39 dimensions")
    if not auto_center_marks(adapter, end, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to the end screw end view")
    create_section_axis_centerline(
        adapter, section, length_mm=OVERALL_LENGTH, label="end screw axis"
    )

    if add_note(adapter, STOCK_NOTE, *NOTES_XY) is None:
        raise RuntimeError("failed to add the end screw's stock note")
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_POS)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cone Tip End Screw Manufacturing Drawing",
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

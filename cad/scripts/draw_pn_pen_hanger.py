r"""Create the curated machinist drawing for the pen hanger (MHA-PN-02).

The SLDPRT remains authoritative.  This recipe supplies the hanger's views,
the placement of its imported model dimensions, the native 2x #4-clearance
Hole Wizard callout, the 2x #52 assembly pin-hole callout, the slots' shared
centreline and the property-linked notes; sheet/template and export behavior
lives in ``_drawing_common``.

The pen hanger is a tapered 1/8 in 1018 CF steel strap (.76 -> .48 wide,
6.38 tall) with ONE single bent U-shaped .063 in C260 brass sheet-metal guide
bracket (R.06 inside 90 deg bends, .48 wide, .97 reach, 1.69 outer span)
bonded face-to-face onto the strap front, both slots cut in line after the
24 h cure.  Views on Sheet 1:
- Front (``*Back``, 1:1): overall strap outline, slots' shared centreline,
  Section A-A cut line and Detail B circle.
- Right side (``*Left``, 1:1, third-angle projected right of Front): upper
  flange drop, flange reach and Detail C circle on the upper 90 deg bend.
- Detail B (3:1): top mounting pattern — 2x #4 free-fit (#29) clearance holes
  (.179 and .579 baseline from corner, .197 drop) and 2x alignment pin holes
  (.379 baseline, .125/.295 drops, .XXX +/-.005; 1/16 pilot thru in Setup 2,
  match-drilled into MHA-MG-08 and opened to #52 at assembly, SEE NOTE 3).
- Detail C (2:1): upper U-guide bend — (.063) SHEET (SEE NOTE 1)
  and 2X R.06 inside bend radius.
- Section A-A (2:1): upper flange slot — (.201) REF clearance on MHA-PN-04
  (SEE NOTE 2), .14 arm, .48 width, .42 depth, 2X R.08 MAX corners and
  (.125) 1/8 CF FLAT strap thickness.
- Shaded Isometric (1:1) on the far right.

Run with SolidWorks open::

    uv run python cad\scripts\draw_pn_pen_hanger.py pn-pen-hanger
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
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
    stamp_drawing_summary,
)
from _drawing_detail_projection import settle_detail_projection
from _drawing_dimension_import import curate_view_dimensions
import _drawing_hidden_sketches as hidden_sketches
from _drawing_dimensions import (
    assert_imported_precision,
    offset_dimension_text,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view, model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _named_views import octant_view_name
from _paths import CAD_ROOT
from _section_axis import position_section_caption
from _session import run_build
import _telemetry
from pn_pen_hanger_spec import (
    ARM_WIDTH,
    DIMENSION_CALLOUTS,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION_BY_NAME,
    FLAT_BAR_T_RANGE,
    GUIDE_BEND_R_IN,
    GUIDE_BEND_R_OUT,
    GUIDE_OUTER_SPAN,
    GUIDE_PLATE_WIDTH,
    GUIDE_PLATE_YS,
    GUIDE_SHEET_T,
    GUIDE_SHEET_T_RANGE,
    ISOMETRIC_OCTANT,
    ISOMETRIC_VIEW_NOTE,
    PIN_DROPS,
    PIN_FROM_PLUS_X_CORNER,
    PIN_HOLE_CALLOUT,
    PIN_HOLE_DIA,
    PIN_HOLES_XY,
    PIN_PILOT_DIA,
    PIN_X,
    PLATE_FRONT_Z,
    PLATE_REACH,
    REFERENCE_DIMENSIONS,
    SCREW_FROM_PLUS_X_CORNER,
    SCREW_HOLE_CALLOUT_BELOW,
    SCREW_HOLE_DIA,
    SCREW_HOLES_XY,
    SCREW_Y,
    SLOT_BOTTOM,
    SLOT_BOTTOM_Z,
    SLOT_CORNER_R,
    SLOT_DEPTH,
    SLOT_FIT_FEELER,
    SLOT_WIDTH,
    SLOT_WIDTH_LIMITS,
    STRAP_BOT_X,
    STRAP_BOT_Y,
    STRAP_OUTLINE,
    STRAP_T,
    STRAP_TOP_X,
    STRAP_Z,
    UNIT,
    UPPER_PLATE_DROP,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pn_pen_hanger"]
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
FRONT_SCALE = (1, 1)
SIDE_SCALE = (1, 1)
DETAIL_B_SCALE = (3, 1)
DETAIL_C_SCALE = (2, 1)
SECTION_SCALE = (2, 1)
ISO_SCALE = (1, 1)

_FRONT_M_PER_MM = FRONT_SCALE[0] / FRONT_SCALE[1] / 1000.0
_SIDE_M_PER_MM = SIDE_SCALE[0] / SIDE_SCALE[1] / 1000.0
_DETAIL_B_M_PER_MM = DETAIL_B_SCALE[0] / DETAIL_B_SCALE[1] / 1000.0
_DETAIL_C_M_PER_MM = DETAIL_C_SCALE[0] / DETAIL_C_SCALE[1] / 1000.0
_SECTION_M_PER_MM = SECTION_SCALE[0] / SECTION_SCALE[1] / 1000.0

# Model extents (local mm).
_X = (min(STRAP_TOP_X[0], STRAP_BOT_X[0]), max(STRAP_TOP_X[1], GUIDE_PLATE_WIDTH / 2.0))
_Y = (STRAP_BOT_Y, 0.0)
_Z = (PLATE_FRONT_Z, STRAP_Z[1])
_CX = (_X[0] + _X[1]) / 2.0
_CY = (_Y[0] + _Y[1]) / 2.0
_CZ = (_Z[0] + _Z[1]) / 2.0
_HALF_PLATE = GUIDE_PLATE_WIDTH / 2.0


def _strap_x_at(y_mm: float) -> tuple[float, float]:
    """The tapered strap's (left, right) edges (local x) at local height y."""
    t = y_mm / STRAP_BOT_Y
    return (
        STRAP_TOP_X[0] + (STRAP_BOT_X[0] - STRAP_TOP_X[0]) * t,
        STRAP_TOP_X[1] + (STRAP_BOT_X[1] - STRAP_TOP_X[1]) * t,
    )


_UPPER_TOP_Y = -UPPER_PLATE_DROP

# Section A-A: horizontal cutting plane just above the upper flange, looking
# down (-y) onto its U-slot.
SECTION_ABOVE_PLATE = 0.8
SECTION_Y = _UPPER_TOP_Y + SECTION_ABOVE_PLATE
_STRAP_CUT_X = _strap_x_at(SECTION_Y)
_SECTION_X = (min(_STRAP_CUT_X[0], -_HALF_PLATE), max(_STRAP_CUT_X[1], _HALF_PLATE))
_SECTION_Z = (PLATE_FRONT_Z, STRAP_Z[1])
_SX = (_SECTION_X[0] + _SECTION_X[1]) / 2.0
_SZ = (_SECTION_Z[0] + _SECTION_Z[1]) / 2.0
SECTION_LINE_OVERRUN = 3.2
SECTION_LINE_MODEL_MM = (
    (_SECTION_X[1] + SECTION_LINE_OVERRUN, SECTION_Y, 0.0),
    (_SECTION_X[0] - SECTION_LINE_OVERRUN, SECTION_Y, 0.0),
)

# Detail B (3:1): top mounting end (2x #29 clearance holes + 2x #52 pin holes).
# Centred slightly above the screw row with R 11.8 mm so both +X and -X top
# datum corners (10.64 and 10.66 mm away) fall cleanly inside the crop circle.
DETAIL_B_ANCHOR_MM = (PIN_X, -4.5, STRAP_Z[0])
DETAIL_B_RADIUS_MM = 11.8

# Detail C (2:1): upper U-guide 90 deg bend (sheet thickness + R.06 inside bend).
DETAIL_C_ANCHOR_MM = (
    0.0,
    -(UPPER_PLATE_DROP + GUIDE_BEND_R_OUT),
    STRAP_Z[0] - GUIDE_BEND_R_OUT,
)
DETAIL_C_RADIUS_MM = 8.0

# Sheet layout (metres, B-size 431.8 x 279.4 mm).
FRONT_CENTER = (0.058, 0.165)
SIDE_CENTER = (0.118, 0.165)
DETAIL_B_CENTER = (0.254, 0.204)
DETAIL_B_CAPTION_XY = (0.256, 0.161)
DETAIL_C_CENTER = (0.312, 0.140)
SECTION_CENTER = (0.164, 0.122)
ISO_CENTER = (0.382, 0.172)
ISO_NOTE_XY = (ISO_CENTER[0] - len(ISOMETRIC_VIEW_NOTE) * 0.0025 / 2.0, 0.082)
NOTES_XY = (0.016, 0.044)

# Callout target coordinates (Detail B, 3:1).
SCREW_CALLOUT_XY = (0.326, 0.234)
PIN_CALLOUT_XY = (0.320, 0.192)

# Native Hole Wizard Ø variable of the 2x #29 (.136) clearance callout.
SCREW_HOLE_CALLOUT_PRECISION = {"hw-diam": 3}
SCREW_HOLE_PROCESS = "DRILL"
_SCREW_HOLE_DIAMETER = "<hw-diam>"
_DEFINITION_TO_WRITABLE = {5: 1, 6: 2, 7: 3, 8: 4}


def _fx(model_x_mm: float) -> float:
    # *Back looks along +z at the strap front: model +x prints LEFT.
    return FRONT_CENTER[0] - (model_x_mm - _CX) * _FRONT_M_PER_MM


def _fy(model_y_mm: float) -> float:
    return FRONT_CENTER[1] + (model_y_mm - _CY) * _FRONT_M_PER_MM


def _sz_side(model_z_mm: float) -> float:
    # *Left looks along +x from -x: model +z (strap back) prints RIGHT.
    return SIDE_CENTER[0] + (model_z_mm - _CZ) * _SIDE_M_PER_MM


def _sy_side(model_y_mm: float) -> float:
    return SIDE_CENTER[1] + (model_y_mm - _CY) * _SIDE_M_PER_MM


def _bx(model_x_mm: float) -> float:
    # Detail B is derived from *Back: model +x prints LEFT.
    return DETAIL_B_CENTER[0] - (model_x_mm - DETAIL_B_ANCHOR_MM[0]) * _DETAIL_B_M_PER_MM


def _by(model_y_mm: float) -> float:
    return DETAIL_B_CENTER[1] + (model_y_mm - DETAIL_B_ANCHOR_MM[1]) * _DETAIL_B_M_PER_MM


def _cz_det(model_z_mm: float) -> float:
    # Detail C is derived from *Left: model +z prints RIGHT.
    return DETAIL_C_CENTER[0] + (model_z_mm - DETAIL_C_ANCHOR_MM[2]) * _DETAIL_C_M_PER_MM


def _cy_det(model_y_mm: float) -> float:
    return DETAIL_C_CENTER[1] + (model_y_mm - DETAIL_C_ANCHOR_MM[1]) * _DETAIL_C_M_PER_MM


def _ax(model_x_mm: float) -> float:
    # Section A-A looks down (-y) with strap back up: model +x prints LEFT.
    return SECTION_CENTER[0] - (model_x_mm - _SX) * _SECTION_M_PER_MM


def _az(model_z_mm: float) -> float:
    return SECTION_CENTER[1] + (model_z_mm - _SZ) * _SECTION_M_PER_MM


FRONT_KEEP = {
    "StrapTopRun": (_fx((STRAP_TOP_X[0] + STRAP_TOP_X[1]) / 2.0), _fy(0.0) + 0.011),
    "StrapRise": (_fx(_X[1]) - 0.022, _fy(_CY)),
    "StrapBotWidth": (_fx(0.0), _fy(STRAP_BOT_Y) - 0.009),
    "StrapTaperDx": (
        _fx(STRAP_TOP_X[0]) + 0.009,
        _fy(STRAP_BOT_Y) - 0.017,
    ),
}

SIDE_KEEP = {
    "UpperPlateDrop": (_sz_side(0.0) + 0.012, _sy_side(_UPPER_TOP_Y / 2.0)),
    "PlateReach": (
        _sz_side((STRAP_Z[0] + PLATE_FRONT_Z) / 2.0),
        _sy_side(STRAP_BOT_Y) - 0.009,
    ),
}

_DETAIL_B_TOP = DETAIL_B_CENTER[1] + DETAIL_B_RADIUS_MM * _DETAIL_B_M_PER_MM
DETAIL_B_KEEP = {
    # All three horizontal baseline stations sit above the Detail B boundary
    # circle so no arc crosses text or arrowheads (rule 14).
    "ScrewX1": (_bx((STRAP_TOP_X[1] + SCREW_HOLES_XY[1][0]) / 2.0), _DETAIL_B_TOP + 0.005),
    "PinX": (_bx((STRAP_TOP_X[1] + PIN_X) / 2.0), _DETAIL_B_TOP + 0.013),
    "ScrewX2": (_bx((STRAP_TOP_X[1] + SCREW_HOLES_XY[0][0]) / 2.0), _DETAIL_B_TOP + 0.021),
    "Pin1Y": (_bx(STRAP_TOP_X[1]) - 0.012, _by(-PIN_DROPS[0] / 2.0)),
    "ScrewY": (_bx(STRAP_TOP_X[1]) - 0.025, _by(SCREW_Y / 2.0)),
    "Pin2Y": (_bx(STRAP_TOP_X[1]) - 0.039, _by(-PIN_DROPS[1] / 2.0)),
    "PinHoleDia": PIN_CALLOUT_XY,
}

DETAIL_C_KEEP = {
    "PlateThick": (
        _cz_det(STRAP_Z[0] - GUIDE_BEND_R_OUT),
        _cy_det(_UPPER_TOP_Y - GUIDE_SHEET_T / 2.0),
    ),
    "GuideBendRIn": (
        _cz_det(STRAP_Z[0] - GUIDE_BEND_R_OUT) - 0.024,
        _cy_det(_UPPER_TOP_Y - GUIDE_BEND_R_OUT - 3.5),
    ),
}
_PLATE_THICK_TEXT_HALF_WIDTH = 0.020
PLATE_THICK_TEXT_XY = (
    _cz_det(STRAP_Z[0]) + 0.024,
    _cy_det(_UPPER_TOP_Y) + 0.010,
)

_PLATE_FRONT_SHEET_Y = _az(PLATE_FRONT_Z)
SECTION_ROW_Y = {
    "SlotWidth": _PLATE_FRONT_SHEET_Y - 0.0065,
    "ArmWidth": _PLATE_FRONT_SHEET_Y - 0.0155,
    "PlateWidth": _PLATE_FRONT_SHEET_Y - 0.0245,
}
_VALUE_ABOVE_LINE = 0.0027
_BANDED_VALUE_ABOVE_LINE = 0.005
SECTION_KEEP = {
    "SlotWidth": (_ax(0.0), SECTION_ROW_Y["SlotWidth"] + _BANDED_VALUE_ABOVE_LINE),
    "ArmWidth": (
        _ax(_HALF_PLATE) - 0.006,
        SECTION_ROW_Y["ArmWidth"] + _VALUE_ABOVE_LINE,
    ),
    "PlateWidth": (_ax(0.0), SECTION_ROW_Y["PlateWidth"] + _VALUE_ABOVE_LINE),
    "SlotDepth": (
        _ax(_HALF_PLATE) - 0.010,
        _az((PLATE_FRONT_Z + SLOT_BOTTOM_Z) / 2.0),
    ),
    "StrapThick": (_ax(_SECTION_X[0]) + 0.008, _az((STRAP_Z[0] + STRAP_Z[1]) / 2.0)),
    "SlotCornerR": (_ax(-_HALF_PLATE) + 0.019, _az(SLOT_BOTTOM_Z) + 0.012),
}
_SLOT_TEXT_HALF_WIDTH = 0.0375
SLOT_WIDTH_TEXT_XY = (
    _ax(_SECTION_X[0]) + 0.004 + _SLOT_TEXT_HALF_WIDTH,
    SECTION_ROW_Y["SlotWidth"] - 0.004,
)
_STRAP_THICK_TEXT_HALF_WIDTH = 0.015
STRAP_THICK_TEXT_XY = (
    SECTION_KEEP["StrapThick"][0] + 0.004 + _STRAP_THICK_TEXT_HALF_WIDTH,
    SECTION_KEEP["StrapThick"][1],
)
SECTION_CAPTION_XY = (SECTION_CENTER[0], SECTION_ROW_Y["PlateWidth"] - 0.010)

CENTERLINE_OVERSHOOT_MM = 3.0 / (FRONT_SCALE[0] / FRONT_SCALE[1])
CENTERLINE_Y_MM = (
    GUIDE_PLATE_YS[0] - CENTERLINE_OVERSHOOT_MM,
    _UPPER_TOP_Y + CENTERLINE_OVERSHOOT_MM,
)
_SW_LINE_CENTER = 4  # swLineStyles_e.swLineCENTER


def _create_section(adapter: Any, front: Any) -> Any:
    """Section A-A just above the upper flange, looking down onto its slot."""
    line = [
        model_point_in_view(
            adapter,
            front,
            tuple(value / 1000.0 for value in point),
            label="section A-A cutting line",
        )
        for point in SECTION_LINE_MODEL_MM
    ]
    section = create_section_view(
        adapter,
        front,
        line_start=line[0],
        line_end=line[1],
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=SECTION_SCALE,
        label="upper guide flange section",
    )
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    if bool(cut.GetDisplayOnlySurfaceCut()):
        cut.SetDisplayOnlySurfaceCut(False)
        rebuild_drawing(adapter, label="hanger section shows the flange below")
        if bool(cut.GetDisplayOnlySurfaceCut()):
            raise RuntimeError("hanger section A-A hides the flange beyond the cut")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if not math.isclose(ratio[0] / ratio[1], SECTION_SCALE[0] / SECTION_SCALE[1]):
        raise RuntimeError(f"hanger section A-A scale did not persist: {ratio}")
    _orient_section(adapter, native, cut)
    set_hidden_lines_removed(adapter, section)
    _centre_section(adapter, native)
    return section


def _section_axes(
    adapter: Any, native: Any
) -> tuple[tuple[float, float], tuple[float, float]]:
    native.UpdateViewDisplayGeometry()
    origin, minus_x, plus_z = model_points_in_view(
        adapter,
        native,
        (
            (0.0, SECTION_Y / 1000.0, 0.0),
            (-0.001, SECTION_Y / 1000.0, 0.0),
            (0.0, SECTION_Y / 1000.0, 0.001),
        ),
        label="hanger section A-A axes",
        names=("origin", "minus x", "plus z"),
    )
    return (
        (minus_x[0] - origin[0], minus_x[1] - origin[1]),
        (plus_z[0] - origin[0], plus_z[1] - origin[1]),
    )


def _orient_section(adapter: Any, native: Any, cut: Any) -> None:
    right, up = _section_axes(adapter, native)
    if right[0] * up[1] - right[1] * up[0] < 0.0:
        reversed_cut = not bool(cut.GetReversedCutDirection())
        cut.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label="hanger section reversed")
        if bool(cut.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("hanger section A-A cut direction did not persist")
        right, up = _section_axes(adapter, native)
    native.Angle = float(native.Angle) - math.atan2(right[1], right[0])
    rebuild_drawing(adapter, label="hanger section turned")
    right, up = _section_axes(adapter, native)
    tolerance = 1e-7
    if (
        right[0] <= 0.0
        or abs(right[1]) > tolerance
        or up[1] <= 0.0
        or abs(up[0]) > tolerance
    ):
        raise RuntimeError(
            f"hanger section A-A is not looking down on the U: {right=}, {up=}"
        )


def _centre_section(adapter: Any, native: Any) -> None:
    anchor = (_SX / 1000.0, SECTION_Y / 1000.0, _SZ / 1000.0)
    for attempt in range(4):
        native.UpdateViewDisplayGeometry()
        projected = model_point_in_view(
            adapter, native, anchor, label=f"hanger section A-A centre, pass {attempt}"
        )
        if math.dist(projected, SECTION_CENTER) <= 1e-4:
            break
        position = tuple(float(value) for value in native.Position)
        moved = [
            position[axis] + SECTION_CENTER[axis] - projected[axis] for axis in (0, 1)
        ]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to re-centre hanger section A-A")
        rebuild_drawing(adapter, label="hanger section re-centred")
    settle_detail_projection(
        adapter,
        native,
        anchor,
        ink_xy=SECTION_CENTER,
        tolerance_xy=(0.0005, 0.0005),
        label="hanger section A-A",
    )


def _create_detail_view(
    adapter: Any,
    parent: Any,
    *,
    anchor_mm: tuple[float, float, float],
    radius_mm: float,
    parent_m_per_mm: float,
    center_xy: tuple[float, float],
    scale: tuple[int, int],
    letter: str,
    label: str,
) -> Any:
    """Create a scaled circular detail view and settle its projection."""
    model = adapter.currentModel
    drawing = _early_bound(model, "IDrawingDoc")
    parent_native = _early_bound(parent, "IView")
    parent_native.UpdateViewDisplayGeometry()
    anchor_m = tuple(v / 1000.0 for v in anchor_mm)
    cx, cy = model_point_in_view(adapter, parent, anchor_m, label=f"{label} centre")
    if not drawing.ActivateView(view_name(adapter, parent)):
        raise RuntimeError(f"failed to activate parent view for {label}")
    model.ClearSelection2(True)
    sketch = _early_bound(parent_native.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    r_m = radius_mm * parent_m_per_mm
    pts = []
    for sx, sy in ((cx, cy), (cx + r_m, cy)):
        pt = _early_bound(
            utility.CreatePoint(double_array([sx, sy, 0.0])), "IMathPoint"
        ).MultiplyTransform(transform)
        pts.append(tuple(_early_bound(pt, "IMathPoint").ArrayData))
    mgr = _early_bound(model.SketchManager, "ISketchManager")
    prev = bool(mgr.AddToDB)
    mgr.AddToDB = True
    try:
        circle = mgr.CreateCircle(*pts[0], *pts[1])
    finally:
        mgr.AddToDB = prev
    if circle is None:
        raise RuntimeError(f"failed to sketch detail circle for {label}")
    selection_manager = _early_bound(model.SelectionManager, "ISelectionMgr")
    selection_data = selection_manager.CreateSelectData()
    selection_data.View = parent_native
    seg = _sw_type_info.early_bound_or_flag(circle, "ISketchSegment", "Select4")
    if not seg.Select4(False, selection_data):
        raise RuntimeError(f"failed to select detail circle for {label}")
    detail = drawing.CreateDetailViewAt4(
        float(center_xy[0]),
        float(center_xy[1]),
        0.0,
        0,  # swDetViewStyle_e.swDetViewSTANDARD
        float(scale[0]),
        float(scale[1]),
        letter,
        1,  # swDetCircleShowType_e.swDetCircleCIRCLE
        True,  # FullOutline
        False,  # JaggedOutline
        False,  # NoOutline
        5,
    )
    model.ClearSelection2(True)
    if detail is None:
        raise RuntimeError(f"CreateDetailViewAt4 failed for {label}")
    set_hidden_lines_removed(adapter, detail)
    detail_native = _sw_type_info.early_bound_or_flag(
        detail, "IView", "SetViewPosition", "Position"
    )
    rebuild_drawing(adapter, label=f"create detail view {letter}")
    landed = center_xy
    for _attempt in range(4):
        outline = tuple(float(v) for v in detail_native.GetOutline())
        landed = ((outline[0] + outline[2]) / 2.0, (outline[1] + outline[3]) / 2.0)
        anchor = tuple(float(v) for v in detail_native.Position)
        if max(abs(landed[0] - center_xy[0]), abs(landed[1] - center_xy[1])) < 0.0002:
            break
        moved = (
            anchor[0] + center_xy[0] - landed[0],
            anchor[1] + center_xy[1] - landed[1],
        )
        if not detail_native.SetViewPosition(double_array(list(moved)), False):
            raise RuntimeError(f"failed to position detail view ({label})")
        rebuild_drawing(adapter, label=f"place detail view {letter}")
    else:
        raise RuntimeError(
            f"detail {letter} outline centre stayed at {landed}, requested {center_xy}"
        )
    settle_detail_projection(
        adapter,
        detail_native,
        anchor_m,
        ink_xy=landed,
        tolerance_xy=(0.0005, 0.0005),
        label=label,
    )
    return detail


def _add_slot_centerline(adapter: Any, front: Any) -> None:
    """Draw the centreline both slots share through the front view."""
    native = _early_bound(front, "IView")
    native.UpdateViewDisplayGeometry()
    ends = [
        model_point_in_view(
            adapter,
            front,
            (0.0, y / 1000.0, 0.0),
            label=f"front view slot centreline at y {y:g}",
        )
        for y in CENTERLINE_Y_MM
    ]
    length = (CENTERLINE_Y_MM[1] - CENTERLINE_Y_MM[0]) * _FRONT_M_PER_MM
    expected_x = _fx(0.0)
    if (
        abs(ends[0][0] - ends[1][0]) > 1e-6
        or abs((ends[1][1] - ends[0][1]) - length) > 1e-6
        or abs(ends[0][0] - expected_x) > 1e-4
    ):
        raise RuntimeError(f"front view slot centreline projects as {ends!r}")
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, front)):
        raise RuntimeError("failed to activate front view for slot centreline")
    draw.ClearSelection2(True)
    sketch = _early_bound(native.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = [
        tuple(
            _early_bound(
                _early_bound(
                    utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
                ).MultiplyTransform(transform),
                "IMathPoint",
            ).ArrayData
        )
        for x, y in ends
    ]
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        centerline = manager.CreateCenterLine(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if centerline is None:
        raise RuntimeError("failed to create the slots' centreline in the front view")
    _assert_centreline_placed(adapter, centerline, points)
    # A view sketch line otherwise prints in the under-defined sketch blue.
    segment = _early_bound(centerline, "ISketchSegment")
    segment.Color = 0  # COLORREF black
    segment.Style = _SW_LINE_CENTER
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="front view slot centreline")
    if int(segment.Color) != 0 or int(segment.Style) != _SW_LINE_CENTER:
        raise RuntimeError(
            "slot centreline did not keep black centreline font: "
            f"color={int(segment.Color)}, style={int(segment.Style)}"
        )
    _assert_centreline_placed(adapter, centerline, points)
    _telemetry.info(
        f"front view slot centreline drawn {ends[0]!r} -> {ends[1]!r} "
        f"(view sketch {points[0]!r} -> {points[1]!r})"
    )


def _assert_centreline_placed(
    adapter: Any, segment: Any, points: list[tuple[float, ...]]
) -> None:
    """Fail when the centreline's endpoints are not where they were authored
    (draw_pn_pen_v_block ``_assert_centreline_placed``)."""
    line = _early_bound(segment, "ISketchLine")
    for expected, accessor in zip(points, ("GetStartPoint2", "GetEndPoint2")):
        point = _early_bound(adapter._get_attr_or_call(line, accessor), "ISketchPoint")
        actual = [
            float(adapter._get_attr_or_call(point, axis)) for axis in ("X", "Y", "Z")
        ]
        drift = max(abs(a - b) for a, b in zip(actual, expected))
        if drift > 1e-9:
            raise RuntimeError(
                f"slot centreline {accessor[3:-6].lower()} point sits "
                f"{drift * 1000.0:.4g} mm from where it was authored "
                f"({actual} instead of {list(expected)})"
            )


def screw_hole_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """Put DRILL after the screw hole's native diameter variable."""
    if set(definitions) != set(_DEFINITION_TO_WRITABLE):
        raise RuntimeError(f"unexpected screw-hole callout parts: {definitions!r}")
    joined = "\n".join(definitions.values())
    if joined.count(_SCREW_HOLE_DIAMETER) != 1 or SCREW_HOLE_PROCESS in joined:
        raise RuntimeError(
            f"screw-hole callout lacks one bare diameter: {definitions!r}"
        )
    return {
        part: text.replace(
            _SCREW_HOLE_DIAMETER, f"{_SCREW_HOLE_DIAMETER} {SCREW_HOLE_PROCESS}"
        )
        for part, text in definitions.items()
    }


def _set_screw_hole_callout_text(display: Any) -> None:
    """Write the size-first definitions and mating-tap row, prove persistence."""
    native = _early_bound(display, "IDisplayDimension")
    definitions = {
        part: str(native.GetText(part) or "") for part in _DEFINITION_TO_WRITABLE
    }
    updated = screw_hole_callout_definitions(definitions)
    updated[8] = (
        f"{updated[8]}\n{SCREW_HOLE_CALLOUT_BELOW}"
        if updated[8]
        else SCREW_HOLE_CALLOUT_BELOW
    )
    for definition_part, writable_part in _DEFINITION_TO_WRITABLE.items():
        if updated[definition_part] != definitions[definition_part]:
            native.SetText(writable_part, updated[definition_part])
    persisted = {
        part: str(native.GetText(part) or "") for part in _DEFINITION_TO_WRITABLE
    }
    resolved = "\n".join(
        str(native.GetText(part) or "") for part in _DEFINITION_TO_WRITABLE.values()
    )
    if (
        persisted != updated
        or resolved.count(f" {SCREW_HOLE_PROCESS}") != 1
        or resolved.lstrip().startswith(SCREW_HOLE_PROCESS)
        or SCREW_HOLE_CALLOUT_BELOW not in resolved
    ):
        raise RuntimeError(
            "screw-hole callout text did not persist size first: "
            f"definitions={persisted!r}, resolved={resolved!r}"
        )
    _telemetry.info(f"hanger screw-hole callout: {resolved!r}")


# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md).
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pn_pen_hanger"
_UNIT = "UNIT"
_FRAME = "__frame__"


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


def _edge_normal(
    start: tuple[float, float], end: tuple[float, float]
) -> tuple[float, float, float]:
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    return (dy / length, -dx / length, 0.0)


_LEFT_N = _edge_normal(STRAP_OUTLINE[1], STRAP_OUTLINE[2])
_RIGHT_N = _edge_normal(STRAP_OUTLINE[3], STRAP_OUTLINE[0])
_TOP_RUN = STRAP_TOP_X[1] - STRAP_TOP_X[0]
_TAPER_DX = STRAP_BOT_X[0] - STRAP_TOP_X[0]
_BOT_WIDTH = STRAP_BOT_X[1] - STRAP_BOT_X[0]
_SCREW_Y_ABS = abs(SCREW_Y)
_SLOT_HALF = SLOT_WIDTH / 2.0

part_metadata(
    fields={"material.thickness": (STRAP_T, ("STRAP_T", "FLAT_BAR_T"))},
    model_sources=("__frame__", "STRAP_OUTLINE", "STRAP_Z"),
    precision_sources=(
        "DRAWING_PRECISION",
        "DRAWING_PRECISION_BY_NAME",
        (_SELF, "SCREW_HOLE_CALLOUT_PRECISION"),
    ),
)
requirement(
    "strap_back",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), 0.0),),
    requirements=("plane",),
    fields={"plane": (_plane("z", STRAP_Z[1]), (_FRAME, "STRAP_Z"))},
)
requirement(
    "strap_front",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), STRAP_T),),
    requirements=("thickness_as_supplied",),
    fields={
        "plane": (_plane("z", STRAP_Z[0]), (_FRAME, "STRAP_Z")),
        "thickness_as_supplied": (
            STRAP_T,
            ("STRAP_T", "FLAT_BAR_T", "REFERENCE_DIMENSIONS"),
        ),
        "thickness_band_mm": (list(FLAT_BAR_T_RANGE), ("FLAT_BAR_T_RANGE",)),
        "thickness_from": ("strap_back", ((_SELF, "SECTION_KEEP"),)),
        "callout": (DIMENSION_CALLOUTS["StrapThick"], ("DIMENSION_CALLOUTS",)),
    },
)
requirement(
    "top_end",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), 0.0),),
    requirements=("top_run",),
    fields={
        "plane": (_plane("y", 0.0), (_FRAME, "STRAP_OUTLINE")),
        "top_run": (
            limits(_TOP_RUN, _P["StrapTopRun"], unit=UNIT),
            ("STRAP_TOP_X", _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "top_run_nominal": (_TOP_RUN, ("STRAP_TOP_X",)),
    },
    precision={"top_run": _P["StrapTopRun"]},
)
requirement(
    "foot",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), -STRAP_BOT_Y),),
    requirements=("rise", "bottom_width"),
    fields={
        "plane": (_plane("y", STRAP_BOT_Y), (_FRAME, "STRAP_RISE")),
        "rise": (
            limits(-STRAP_BOT_Y, _P["StrapRise"], unit=UNIT),
            ("STRAP_RISE", _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "rise_nominal": (-STRAP_BOT_Y, ("STRAP_RISE",)),
        "rise_from": ("top_end", ((_SELF, "FRONT_KEEP"),)),
        "bottom_width": (
            limits(_BOT_WIDTH, _P["StrapBotWidth"], unit=UNIT),
            ("STRAP_BOT_X", _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "bottom_width_nominal": (_BOT_WIDTH, ("STRAP_BOT_X",)),
        "note": (
            " ".join(line.strip() for line in DRAWING_NOTES.splitlines()[0:2]),
            ("DRAWING_NOTES",),
        ),
    },
    precision={"rise": _P["StrapRise"], "bottom_width": _P["StrapBotWidth"]},
)
requirement(
    "strap_edges",
    kind="profile",
    faces=(
        PlanarFace(
            _LEFT_N, sum(a * b for a, b in zip(_LEFT_N, (*STRAP_OUTLINE[1], 0.0)))
        ),
        PlanarFace(
            _RIGHT_N, sum(a * b for a, b in zip(_RIGHT_N, (*STRAP_OUTLINE[0], 0.0)))
        ),
    ),
    requirements=("taper_dx",),
    fields={
        "taper_dx": (
            limits(_TAPER_DX, _P["StrapTaperDx"], unit=UNIT),
            ("STRAP_TOP_X", "STRAP_BOT_X", _UNIT, (_SELF, "FRONT_KEEP")),
        ),
        "taper_dx_nominal": (_TAPER_DX, ("STRAP_TOP_X", "STRAP_BOT_X")),
        "inner_top_at": ([STRAP_TOP_X[0], 0.0, 0.0], ("STRAP_OUTLINE",)),
        "inner_foot_at": ([STRAP_BOT_X[0], STRAP_BOT_Y, 0.0], ("STRAP_OUTLINE",)),
        "outer_top_at": ([STRAP_TOP_X[1], 0.0, 0.0], ("STRAP_OUTLINE",)),
        "outer_foot_at": ([STRAP_BOT_X[1], STRAP_BOT_Y, 0.0], ("STRAP_OUTLINE",)),
        "extent_x": ([STRAP_TOP_X[0], STRAP_TOP_X[1]], ("STRAP_OUTLINE",)),
        "extent_y": ([STRAP_BOT_Y, 0.0], ("STRAP_OUTLINE",)),
    },
    precision={"taper_dx": _P["StrapTaperDx"]},
)
# 2x #29 (Ø.136) clearance through holes for MHA-SH-VN-52, both baseline-
# dimensioned from the strap's +X top corner (.179 and .579, .XXX +/-.005).
for _idx, (_sx, _sy) in enumerate(SCREW_HOLES_XY, 1):
    # SCREW_HOLES_XY[0] is Screw 1 (-X, .579 = ScrewX2); SCREW_HOLES_XY[1] is Screw 2 (+X, .179 = ScrewX1).
    _dist_from_corner = (
        SCREW_FROM_PLUS_X_CORNER[1] if _idx == 1 else SCREW_FROM_PLUS_X_CORNER[0]
    )
    _dim_key = "ScrewX2" if _idx == 1 else "ScrewX1"
    requirement(
        f"screw_hole_{_idx}",
        kind="hole",
        faces=(CylinderFace(SCREW_HOLE_DIA, contains_x_mm=_sx, contains_y_mm=_sy),),
        requirements=("dia", "thru", "process", "x_from_corner", "drop"),
        fields={
            "at": ([_sx, _sy, 0.0], ("SCREW_HOLES_XY",)),
            "axis": ((0.0, 0.0, -1.0), (_FRAME,)),
            "dia": (
                drilled_limits(
                    SCREW_HOLE_DIA, SCREW_HOLE_CALLOUT_PRECISION["hw-diam"], unit=UNIT
                ),
                ("SCREW_HOLE_DIA", _UNIT, (_SELF, "SCREW_HOLE_CALLOUT_PRECISION")),
            ),
            "nominal_dia": (SCREW_HOLE_DIA, ("SCREW_HOLE_DIA",)),
            "thru": (True, ((_SELF, "SCREW_CALLOUT_XY"),)),
            "process": ("drill", ((_SELF, "SCREW_HOLE_PROCESS"),)),
            "callout": (SCREW_HOLE_CALLOUT_BELOW, ("SCREW_HOLE_CALLOUT_BELOW",)),
            "x_from_corner": (
                limits(_dist_from_corner, _P[_dim_key], unit=UNIT),
                ("SCREW_FROM_PLUS_X_CORNER", _UNIT, (_SELF, "DETAIL_B_KEEP")),
            ),
            "drop": (
                limits(_SCREW_Y_ABS, _P["ScrewY"], unit=UNIT),
                ("SCREW_Y", _UNIT, (_SELF, "DETAIL_B_KEEP")),
            ),
            "drop_from": ("top_end", ((_SELF, "DETAIL_B_KEEP"),)),
        },
        precision={
            "dia": SCREW_HOLE_CALLOUT_PRECISION["hw-diam"],
            "x_from_corner": _P[_dim_key],
            "drop": _P["ScrewY"],
        },
    )
# 2x alignment pin holes: CNC-drilled 1/16 pilot thru in Setup 2 at the
# toleranced .XXX (+/-.005) stations (.379, .125/.295) so the strap serves as
# the match-drill guide for MHA-MG-08, then opened to #52 (Ø.0635) at assembly.
for _idx, ((_px, _py), _drop) in enumerate(zip(PIN_HOLES_XY, PIN_DROPS, strict=True), 1):
    _drop_key = f"Pin{_idx}Y"
    requirement(
        f"pin_hole_{_idx}",
        kind="hole",
        faces=(CylinderFace(PIN_HOLE_DIA, contains_x_mm=_px, contains_y_mm=_py),),
        requirements=(
            "dia",
            "pilot_dia",
            "thru",
            "process",
            "x_from_corner",
            "drop",
            "final_dia_made_at",
        ),
        fields={
            "at": ([_px, _py, 0.0], ("PIN_HOLES_XY",)),
            "axis": ((0.0, 0.0, -1.0), (_FRAME,)),
            "dia": (
                drilled_limits(PIN_HOLE_DIA, _P["PinHoleDia"], unit=UNIT),
                ("PIN_HOLE_DIA", _UNIT, (_SELF, "DETAIL_B_KEEP")),
            ),
            "nominal_dia": (PIN_HOLE_DIA, ("PIN_HOLE_DIA",)),
            "pilot_dia": (
                drilled_limits(PIN_PILOT_DIA, 4, unit=UNIT),
                ("PIN_PILOT_DIA", _UNIT, "DRAWING_NOTES", "PIN_NOTE"),
            ),
            "pilot_nominal_dia": (PIN_PILOT_DIA, ("PIN_PILOT_DIA",)),
            "thru": (True, ("PIN_HOLE_CALLOUT",)),
            "process": ("drill", ("PIN_HOLE_CALLOUT",)),
            "x_from_corner": (
                limits(PIN_FROM_PLUS_X_CORNER, _P["PinX"], unit=UNIT),
                ("PIN_FROM_PLUS_X_CORNER", _UNIT, (_SELF, "DETAIL_B_KEEP")),
            ),
            "drop": (
                limits(_drop, _P[_drop_key], unit=UNIT),
                ("PIN_DROPS", _UNIT, (_SELF, "DETAIL_B_KEEP")),
            ),
            "drop_from": ("top_end", ((_SELF, "DETAIL_B_KEEP"),)),
            "final_dia_made_at": ("assembly", ("DRAWING_NOTES", "PIN_NOTE")),
            "callout": (PIN_HOLE_CALLOUT, ("PIN_HOLE_CALLOUT",)),
        },
        precision={
            "dia": _P["PinHoleDia"],
            "pilot_dia": 4,
            "x_from_corner": _P["PinX"],
            "drop": _P[_drop_key],
        },
    )
# One-piece bent .063 C260 brass U-guide bracket bonded to the strap front.
requirement(
    "guide_plates",
    kind="profile",
    faces=(
        PlanarFace((-1.0, 0.0, 0.0), GUIDE_PLATE_WIDTH / 2.0),
        PlanarFace((1.0, 0.0, 0.0), GUIDE_PLATE_WIDTH / 2.0),
        PlanarFace((0.0, 0.0, -1.0), -PLATE_FRONT_Z),
        PlanarFace((0.0, 0.0, -1.0), STRAP_T + GUIDE_SHEET_T),
        PlanarFace((0.0, 1.0, 0.0), -UPPER_PLATE_DROP),
        PlanarFace((0.0, -1.0, 0.0), UPPER_PLATE_DROP + GUIDE_SHEET_T),
        PlanarFace((0.0, 1.0, 0.0), STRAP_BOT_Y + GUIDE_SHEET_T),
        CylinderFace(2.0 * GUIDE_BEND_R_IN),
        CylinderFace(2.0 * GUIDE_BEND_R_OUT),
    ),
    requirements=(
        "width",
        "reach",
        "upper_drop",
        "bend_radius_in",
        "thickness_as_supplied",
    ),
    fields={
        "width": (
            limits(GUIDE_PLATE_WIDTH, _P["PlateWidth"], unit=UNIT),
            ("GUIDE_PLATE_WIDTH", _UNIT, (_SELF, "SECTION_KEEP")),
        ),
        "width_nominal": (GUIDE_PLATE_WIDTH, ("GUIDE_PLATE_WIDTH",)),
        "reach": (
            limits(PLATE_REACH, _P["PlateReach"], unit=UNIT),
            ("PLATE_REACH", _UNIT, (_SELF, "SIDE_KEEP")),
        ),
        "reach_nominal": (PLATE_REACH, ("PLATE_REACH",)),
        "reach_from": ("strap_front", ((_SELF, "SIDE_KEEP"),)),
        "upper_drop": (
            limits(UPPER_PLATE_DROP, _P["UpperPlateDrop"], unit=UNIT),
            ("UPPER_PLATE_DROP", _UNIT, (_SELF, "SIDE_KEEP")),
        ),
        "upper_drop_nominal": (UPPER_PLATE_DROP, ("UPPER_PLATE_DROP",)),
        "upper_drop_from": ("top_end", ((_SELF, "SIDE_KEEP"),)),
        "outer_span_nominal": (GUIDE_OUTER_SPAN, ("GUIDE_OUTER_SPAN",)),
        "bend_radius_in": (
            limits(GUIDE_BEND_R_IN, _P["GuideBendRIn"], unit=UNIT),
            ("GUIDE_BEND_R_IN", _UNIT, (_SELF, "DETAIL_C_KEEP")),
        ),
        "bend_radius_in_nominal": (GUIDE_BEND_R_IN, ("GUIDE_BEND_R_IN",)),
        "thickness_as_supplied": (
            GUIDE_SHEET_T,
            ("GUIDE_SHEET_T", "REFERENCE_DIMENSIONS"),
        ),
        "sheet_thickness_band_mm": (
            list(GUIDE_SHEET_T_RANGE),
            ("GUIDE_SHEET_T_RANGE",),
        ),
        "plate_ys": (list(GUIDE_PLATE_YS), ("GUIDE_PLATE_YS",)),
        "bond": (
            " ".join(line.strip() for line in DRAWING_NOTES.splitlines()[:2]),
            ("DRAWING_NOTES", "BOND_NOTE"),
        ),
        "callout": (DIMENSION_CALLOUTS["PlateThick"], ("DIMENSION_CALLOUTS",)),
        "extent_z": ([PLATE_FRONT_Z, STRAP_Z[0]], ("PLATE_FRONT_Z", "STRAP_Z")),
    },
    precision={
        "width": _P["PlateWidth"],
        "reach": _P["PlateReach"],
        "upper_drop": _P["UpperPlateDrop"],
        "bend_radius_in": _P["GuideBendRIn"],
    },
)
# Both aligned slots cut in line through the two U-guide flanges after 24 h cure.
requirement(
    "slots",
    kind="slot",
    faces=(
        PlanarFace((1.0, 0.0, 0.0), -_SLOT_HALF),
        PlanarFace((-1.0, 0.0, 0.0), -_SLOT_HALF),
        PlanarFace((0.0, 0.0, -1.0), SLOT_BOTTOM),
        CylinderFace(2.0 * SLOT_CORNER_R),
    ),
    requirements=("width", "depth", "arm_width", "corner_r_max"),
    fields={
        "width": (
            [round(limit, 12) for limit in SLOT_WIDTH_LIMITS],
            ("SLOT_WIDTH", "SLOT_WIDTH_LIMITS", (_SELF, "SECTION_KEEP")),
        ),
        "width_nominal": (SLOT_WIDTH, ("SLOT_WIDTH",)),
        "fit_feeler": (SLOT_FIT_FEELER, ("SLOT_FIT_FEELER", "DIMENSION_CALLOUTS")),
        "depth": (
            limits(SLOT_DEPTH, _P["SlotDepth"], unit=UNIT),
            ("SLOT_DEPTH", _UNIT, (_SELF, "SECTION_KEEP")),
        ),
        "depth_nominal": (SLOT_DEPTH, ("SLOT_DEPTH",)),
        "depth_from": ("guide_plates", ((_SELF, "SECTION_KEEP"),)),
        "arm_width": (
            limits(ARM_WIDTH, _P["ArmWidth"], unit=UNIT),
            ("ARM_WIDTH", _UNIT, (_SELF, "SECTION_KEEP")),
        ),
        "arm_width_nominal": (ARM_WIDTH, ("ARM_WIDTH",)),
        "corner_r_max": (SLOT_CORNER_R, ("SLOT_CORNER_R", "SLOT_CORNER_R_BAND")),
        "centre_x": (0.0, ("GUIDE_PLATE_WIDTH", "ARM_WIDTH")),
        "callout": (DIMENSION_CALLOUTS["SlotWidth"], ("DIMENSION_CALLOUTS",)),
        "corner_callout": (DIMENSION_CALLOUTS["SlotCornerR"], ("DIMENSION_CALLOUTS",)),
        "after_bond": (
            DRAWING_NOTES.splitlines()[2].strip(),
            ("DRAWING_NOTES", "SLOTS_NOTE"),
        ),
    },
    precision={
        "width": _P["SlotWidth"],
        "depth": _P["SlotDepth"],
        "arm_width": _P["ArmWidth"],
    },
)


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pen-hanger source", adapter.open_model(str(SOURCE)))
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
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Pen Hanger Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "pen hanger; tapered strap; bent U-guide brass bracket; 2 screws and 2 alignment pins",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    front = place_view(adapter, str(SOURCE), "*Back", *FRONT_CENTER, scale=FRONT_SCALE)
    set_hidden_lines_removed(adapter, front)
    side = place_view(adapter, str(SOURCE), "*Left", *SIDE_CENTER, scale=SIDE_SCALE)
    set_hidden_lines_removed(adapter, side)
    with hidden_sketches.part_sketches_shown(
        adapter,
        part_model,
        ("HolePatternReference",),
        label="top mounting hole pattern detail B",
        base_view=front,
    ):
        detail_b = _create_detail_view(
            adapter,
            front,
            anchor_mm=DETAIL_B_ANCHOR_MM,
            radius_mm=DETAIL_B_RADIUS_MM,
            parent_m_per_mm=_FRONT_M_PER_MM,
            center_xy=DETAIL_B_CENTER,
            scale=DETAIL_B_SCALE,
            letter="B",
            label="top mounting hole pattern detail B",
        )
        detail_b_annotations = hidden_sketches.curate_view_dimensions(
            adapter,
            detail_b,
            keep=DETAIL_B_KEEP,
            view_label="detail B",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        )
    position_section_caption(
        adapter, detail_b, DETAIL_B_CAPTION_XY, label="hanger detail B"
    )
    detail_c = _create_detail_view(
        adapter,
        side,
        anchor_mm=DETAIL_C_ANCHOR_MM,
        radius_mm=DETAIL_C_RADIUS_MM,
        parent_m_per_mm=_SIDE_M_PER_MM,
        center_xy=DETAIL_C_CENTER,
        scale=DETAIL_C_SCALE,
        letter="C",
        label="upper U-guide bend detail C",
    )
    section = _create_section(adapter, front)
    position_section_caption(
        adapter, section, SECTION_CAPTION_XY, label="hanger section A-A"
    )
    iso = place_view(
        adapter,
        str(SOURCE),
        octant_view_name(*ISOMETRIC_OCTANT),
        *ISO_CENTER,
        scale=ISO_SCALE,
    )
    set_hidden_lines_removed(adapter, iso)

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
            side,
            keep=SIDE_KEEP,
            view_label="right side",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
        *detail_b_annotations,
        *curate_view_dimensions(
            adapter,
            detail_c,
            keep=DETAIL_C_KEEP,
            view_label="detail C",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
        *curate_view_dimensions(
            adapter,
            section,
            keep=SECTION_KEEP,
            view_label="section A-A",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
    ]
    offset_dimension_text(
        adapter,
        annotations,
        {
            "SlotWidth": SLOT_WIDTH_TEXT_XY,
            "StrapThick": STRAP_THICK_TEXT_XY,
            "PlateThick": PLATE_THICK_TEXT_XY,
        },
    )
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    references = [
        (dimension_name(adapter, item), item)
        for item in annotations
        if dimension_name(adapter, item) in REFERENCE_DIMENSIONS
    ]
    if sorted(name for name, _ in references) != sorted(REFERENCE_DIMENSIONS):
        raise RuntimeError(
            f"expected one native reference dimension each: {sorted(REFERENCE_DIMENSIONS)}"
        )
    for name, item in references:
        set_reference_dimension(adapter, item, label=f"{name} reference")
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    _add_slot_centerline(adapter, front)
    if not auto_center_marks(adapter, detail_b, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks in Detail B")

    # Attach native Hole Wizard callout to Screw 1 (-X, sheet-right rim) in Detail B.
    screw_callout = add_native_hole_callout(
        adapter,
        detail_b,
        edge_xy=(
            _bx(SCREW_HOLES_XY[0][0] - SCREW_HOLE_DIA / 2.0),
            _by(SCREW_HOLES_XY[0][1]),
        ),
        callout_xy=SCREW_CALLOUT_XY,
        label="hanger-screw clearance holes",
    )
    _set_screw_hole_callout_text(screw_callout)
    set_hole_callout_precision(
        screw_callout,
        SCREW_HOLE_CALLOUT_PRECISION,
        label="hanger-screw clearance holes",
    )

    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Pen Hanger Manufacturing Drawing",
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

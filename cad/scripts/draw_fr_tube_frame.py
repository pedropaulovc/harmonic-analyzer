r"""Create the curated machinist drawing for the tube-frame column.

The SLDPRT remains authoritative. This recipe supplies the regular open tube's
orthographic views, diameter/cut-length/cross-hole dimensions, the top-end
chamfer dimension, and their fit-up callouts;
sheet/template and export behavior lives in ``_drawing_common``.
Dimension import and curation live in ``_drawing_dimension_import``.

The tube axis runs along +Y, so the length view is the ``*Front`` orientation
and the chamfered end view is ``*Top``, aligned above it in third-angle
projection. The portrait sheet uses the long axis for the 40.109 in cut
length at 1:5; the end view carries a 2:1 override. The isometric is pictorial only.

Run with SolidWorks open::

    uv run python cad\scripts\draw_fr_tube_frame.py fr-tube-frame
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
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
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_edge_dimensions import add_edge_dimension, assert_dimension_measures
from _drawing_edges import (
    face_silhouettes_through,
    scan_view_edges,
    visible_view_entities,
)
from _drawing_leader_notes import add_leader_note
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed, set_hidden_lines_visible
from _gtol_cone import ConeFace
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _session import run_build
import _telemetry
import fr_frame_assembly_steps as _frame_steps
from fr_tube_frame_spec import (
    COLUMN_LENGTH,
    CROSS_HOLE_DIAMETER,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    END_CHAMFER,
    LENGTH_SUPPLY_CALLOUT,
    LOWER_CROSS_HOLE_Y,
    OUTER_DIA,
    UPPER_CROSS_HOLE_Y,
)
from fr_tube_frame_spec import (
    DRAWING_PRECISION_BY_NAME as _P,
    SUPPLY_LENGTH_MIN,
    UNIT,
    WALL_THICKNESS,
)
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import drilled_limits, limits

# --- Traveler feature declarations (export_features; prechips formed_blank) ---
# The column is the supplied DOM length: its bottom end is deburred and
# chamfered by its traveler; the top end is cut, chamfered and both cross
# holes drilled at MHA-FR-00 (note 2 and the hole callout).
part_metadata(
    model_sources=("OUTER_DIA", "COLUMN_LENGTH"),
    precision_sources=("DRAWING_PRECISION_BY_NAME",),
)
requirement(
    "blank",
    kind="blank",
    faces=(CylinderFace(OUTER_DIA),),
    requirements=("section", "od", "wall", "developed_length"),
    fields={
        "section": ("tube", ("OUTER_DIA", "WALL_THICKNESS")),
        "od": (OUTER_DIA, ("OUTER_DIA",)),
        "wall": (WALL_THICKNESS, ("WALL_THICKNESS",)),
        "developed_length": (
            SUPPLY_LENGTH_MIN,
            ("SUPPLY_LENGTH_MIN", "LENGTH_SUPPLY_CALLOUT"),
        ),
        "length_ref": (COLUMN_LENGTH, ("COLUMN_LENGTH",)),
    },
    precision={"developed_length": 2, "length_ref": _P["Length"]},
)
requirement(
    "bottom_end",
    kind="face",
    faces=(PlanarFace((0.0, -1.0, 0.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "y", "value": 0.0}, ("COLUMN_LENGTH",)),
    },
)
requirement(
    "end_chamfers",
    kind="profile",
    faces=(ConeFace(45.0),),
    requirements=("leg",),
    fields={
        "leg": (
            limits(END_CHAMFER, _P["EndChamfer"], unit=UNIT),
            ("END_CHAMFER", "UNIT"),
        ),
        "leg_nominal": (END_CHAMFER, ("END_CHAMFER",)),
    },
    precision={"leg": _P["EndChamfer"]},
)
requirement(
    "cross_holes",
    kind="hole",
    faces=(CylinderFace(CROSS_HOLE_DIAMETER),),
    requirements=("dia", "made_at"),
    fields={
        "at": ([0.0, LOWER_CROSS_HOLE_Y, OUTER_DIA / 2.0], ("LOWER_CROSS_HOLE_Y",)),
        "axis": ([0.0, 0.0, -1.0], ("LOWER_CROSS_HOLE_Y",)),
        "dia": (
            drilled_limits(CROSS_HOLE_DIAMETER, _P["CrossHoleDia"], unit=UNIT),
            ("CROSS_HOLE_DIAMETER", "UNIT"),
        ),
        "nominal_dia": (CROSS_HOLE_DIAMETER, ("CROSS_HOLE_DIAMETER",)),
        "made_at": ("assembly", ("CROSS_HOLE_CALLOUT",)),
    },
    precision={"dia": _P["CrossHoleDia"]},
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["fr_tube_frame"]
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

SHEET_SCALE = (1.0, 5.0)  # 1:5 whole sheet (40.109 in cut tube)
END_VIEW_SCALE = 2.0
ISO_VIEW_SCALE = (1, 10)
# The length view is the principal view at the sheet's 1:5. The 2:1 end view
# is not a projection at that scale, so it is VIEW A (rule 9): labelled under
# itself, named by a letter arrow looking down on the length view's top end,
# and moved left of the length view's axis so that arrow has room under it.
LENGTH_CENTER = (0.110, 0.220)
END_CENTER = (0.060, 0.372)
ISO_CENTER = (0.220, 0.280)
_TUBE_TOP_Y = LENGTH_CENTER[1] + COLUMN_LENGTH / 10000.0
_TUBE_BOTTOM_Y = LENGTH_CENTER[1] - COLUMN_LENGTH / 10000.0
UPPER_CROSS_HOLE_FROM_TOP = COLUMN_LENGTH - UPPER_CROSS_HOLE_Y
# Reference axial distances for the two transferred cross holes, nested inside
# Length's witness pair on the left of the tube (rule 4 form 2, rule 10).
STATION_REF_X = LENGTH_CENTER[0] - 0.022
UPPER_STATION_REF_XY = (
    STATION_REF_X,
    _TUBE_TOP_Y - UPPER_CROSS_HOLE_FROM_TOP / 5000.0 - 0.010,
)
LOWER_STATION_REF_XY = (
    STATION_REF_X,
    _TUBE_BOTTOM_Y + LOWER_CROSS_HOLE_Y / 5000.0 + 0.010,
)
_END_VIEW_RADIUS = OUTER_DIA / 2.0 * END_VIEW_SCALE / 1000.0
VIEW_A_CAPTION = "VIEW A\nSCALE 2:1"
# The caption's upper-left, under the end view's centre marks (they reach
# about 4.7 mm past the circle).
VIEW_A_CAPTION_XY = (END_CENTER[0] - 0.012, END_CENTER[1] - _END_VIEW_RADIUS - 0.008)
# The letter matches draw_fr_rocker_arm_support's VIEW B arrow (5 mm, square
# above its tip). The tip sits on the top face just left of the axis, so the
# chamfer dimension's leader, which leaves the right flank, stays clear.
VIEW_LETTER_HEIGHT = 0.005
_VIEW_A_TIP = (LENGTH_CENTER[0] - 0.0015, _TUBE_TOP_Y)
VIEW_A_ARROW = (
    (_VIEW_A_TIP[0] - 0.36 * VIEW_LETTER_HEIGHT, _TUBE_TOP_Y + 0.013),
    _VIEW_A_TIP,
)

# Numbered notes (rule 7): each callout links its note by SEE NOTE n, so the
# callouts stay within two lines of words. Note 1 names the two sockets fitted
# to this tube's OD (rule 4: the sockets are made last and print the acceptance
# on MHA-FR-01 and MHA-FR-02; this sheet prints no acceptance of its own).
# Note 2 states the cut length's fit-up at assembly (rule 19): the top end is
# trimmed to the cap stack. Note 3 names each cross hole's socket pilot owner
# and MHA-FR-00 transfer/drill steps (rule 4 form 2).
_BASE_ROW = _config.parts("fr-harmonic-base")
_TOP_ROW = _config.parts("fr-top-frame")
_FRAME_DRAWING = _frame_steps.DRAWING_NUMBER
_LOWER_MARK_STEP = _frame_steps.step_number(_frame_steps.LOWER_HOLES_MARKED_KEY)
_LOWER_DRILL_STEP = _frame_steps.step_number(_frame_steps.LOWER_HOLES_DRILLED_KEY)
_UPPER_MARK_STEP = _frame_steps.step_number("upper-holes-marked")
_UPPER_DRILL_STEP = _frame_steps.step_number("upper-holes-drilled")
OD_FIT_NOTE_NUMBER = 1
LENGTH_FIT_NOTE_NUMBER = 2
CROSS_HOLE_NOTE_NUMBER = 3
OD_REFERENCE_SUFFIX = f")\nSEE NOTE {OD_FIT_NOTE_NUMBER}"
LENGTH_FIT_CALLOUT = f"SEE NOTE {LENGTH_FIT_NOTE_NUMBER}"
NOTES = "\n".join(
    (
        f"{OD_FIT_NOTE_NUMBER}. MATCHED FIT: {_BASE_ROW['number']} "
        f"{str(_BASE_ROW['title']).upper()} AND",
        f"    {_TOP_ROW['number']} TOP FRAME SOCKETS ARE FITTED TO THIS OD.",
        f"{LENGTH_FIT_NOTE_NUMBER}. CUT TOP END AT {_FRAME_DRAWING} ASSEMBLY: "
        f"{_config.parts('fr-vn-tube-frame-cap')['number']} FULLY ON ITS",
        f"    INSIDE SEAT, ITS SKIRT CLEAR OF THE {_TOP_ROW['number']} RECESS FLOOR.",
        f"{CROSS_HOLE_NOTE_NUMBER}. TRANSFER LOWER FROM {_BASE_ROW['number']} "
        f"SOCKET CLEARANCE HOLE ({_FRAME_DRAWING} STEPS {_LOWER_MARK_STEP}, "
        f"{_LOWER_DRILL_STEP});",
        f"    UPPER FROM {_TOP_ROW['number']} SOCKET CLEARANCE HOLE "
        f"(STEPS {_UPPER_MARK_STEP}, {_UPPER_DRILL_STEP}).",
    )
)
# The sheet's notes as the feature manifest reads them (export_features).
DRAWING_NOTES = NOTES
# Upper-left of the note block: under the length view and the cross-hole
# callout, above the title block (top 65.8 mm).
NOTES_XY = (0.020, 0.103)

# Per-view survivors of the marked-dimension import.
END_KEEP: dict[str, tuple[float, float]] = {}
# The cut length parks left of the tube; the cross-hole callout stands right
# of it at the lower station. REF distances from each tube end nest inside the
# cut length on the left (_add_cross_hole_station_references); the assembly
# sockets own the true hole locations (CROSS_HOLE_MATES / note 3).
LENGTH_KEEP = {
    "Length": (LENGTH_CENTER[0] - 0.050, LENGTH_CENTER[1]),
    "CrossHoleDia": (
        LENGTH_CENTER[0] + 0.085,
        LENGTH_CENTER[1] - COLUMN_LENGTH / 10000.0 + LOWER_CROSS_HOLE_Y / 5000.0,
    ),
}
# The cross holes' one callout (rule 26: count and size, then process, then
# depth), naming the locating assembly and linked note on the line under it
# (rule 4 form 2, rule 7).
CROSS_HOLE_PREFIX = "2X <MOD-DIAM>"
CROSS_HOLE_SUFFIX = " THRU BOTH WALLS; TRANSFER AT ASSEMBLY"
CROSS_HOLE_MATES = f"LOCATE PER {_FRAME_DRAWING}; SEE NOTE {CROSS_HOLE_NOTE_NUMBER}"
# The end breaks' size is a native chamfer dimension (``AddChamferDim``) whose
# leader lands on the chamfer itself. The part's ``EndChamfer`` is a linear
# distance: imported, it drew opposed arrows on the top face's extension well
# right of the tube and named no edge (machinist review 5bca52e r2/r3).
# ``AddChamferDim`` ignores its text point (run 20261027T080236834Z: asked
# for x 200 mm, it centred the 103.6 mm block at x 141.6 over the end view,
# four text-on-view/line audit findings), so the text is set after insertion
# by ``SetPosition2``, which places the block's centre at x and the cap line
# at y with the value line's shoulder 5.6 mm under it. Centred at x 198 mm
# the block (146..250 mm) clears the end view's outline (x <= 141 mm); the
# shoulder at 333 mm stays 4.8 mm over the isometric's outline (328.2 mm).
CHAMFER_TEXT_XY = (0.198, 0.3386)
_CHAMFER_POSITION_TOLERANCE_M = 0.001
# The chamfer dimension prints the part-authored break places (two, .XX) and
# a whole-degree angle: ".02 X 45°".
CHAMFER_PLACES = DRAWING_PRECISION_BY_NAME["EndChamfer"]
IMPORTED_PRECISION = {
    name: places
    for name, places in DRAWING_PRECISION_BY_NAME.items()
    if name != "EndChamfer"
}
_CHAMFER_DIMENSION = 10  # swDimensionType_e.swChamferDimension
# swDetailingChamferDimLeaderTextStyle_e.swDetailChamferDimDistAng
_CHAMFER_TEXT_DIST_ANG = 2
_CHAMFER_LENGTH = 0  # IDisplayDimension.ChamferPrecision index: length
_CHAMFER_ANGLE = 1  # IDisplayDimension.ChamferPrecision index: angle
# One break size at both ends (fr_tube_frame_spec.END_CHAMFER): the top
# end's is the cap's lead-in, the bottom end's clears MHA-FR-01's socket
# floor corner. One dimension at the top end; the edges it names ride over
# the value.
CHAMFER_EDGE_CALLOUT = "BOTH ENDS OD"
# The cut length is set at assembly: the supply size rides above the (40.109)
# reference and SEE NOTE 2 below it (rule 19), so the requirement is flagged
# on the length itself.
ABOVE_CALLOUTS = {"Length": LENGTH_SUPPLY_CALLOUT}
BELOW_CALLOUTS = {"Length": LENGTH_FIT_CALLOUT}
_CALLOUT_ABOVE = 3  # swDimensionTextParts_e.swDimensionTextCalloutAbove
_CALLOUT_BELOW = 4  # swDimensionTextParts_e.swDimensionTextCalloutBelow
_LEADER_LINE_NONE = 3  # swLeaderLineVisibility_e.swLeaderLineNone

# Precision (non-faceted) HLR/HLV still draws its curves at the drawing's
# Image Quality wireframe resolution: the 2:1 end view's circles printed as
# ~40-sided polygons (machinist review, two rounds; the HLR loop alone did not
# change it). draw_fr_top_frame pins the same three document options.
_CURVE_QUALITY = (
    ("swImageQualityWireframe", "swWireframeImageQualityCustom"),
    ("swImageQualityWireframeValue", 100),
)
_CURVE_QUALITY_HIGH = "swImageQualityWireframeHighCurveQuality"


def _set_precise_curve_quality(adapter: Any) -> None:
    """Pin this drawing's curve resolution before any view computes geometry."""
    extension = _early_bound(adapter.currentModel.Extension, "IModelDocExtension")
    option = _sw_type_info.constant("swDetailingNoOptionSpecified")
    settings = tuple(
        (
            _sw_type_info.constant(name),
            value if isinstance(value, int) else _sw_type_info.constant(value),
        )
        for name, value in _CURVE_QUALITY
    )
    high = _sw_type_info.constant(_CURVE_QUALITY_HIGH)
    for preference, value in settings:
        if not extension.SetUserPreferenceInteger(preference, option, value):
            raise RuntimeError("failed to set tube drawing curve resolution")
    if not extension.SetUserPreferenceToggle(high, option, True):
        raise RuntimeError("failed to improve tube drawing curve quality")
    readback = tuple(
        int(extension.GetUserPreferenceInteger(preference, option))
        for preference, _value in settings
    )
    if readback != tuple(value for _preference, value in settings) or not bool(
        extension.GetUserPreferenceToggle(high, option)
    ):
        raise RuntimeError(f"tube drawing curve quality did not persist: {readback!r}")




@_telemetry.traced("drawing.outer_diameter")
def _add_outer_diameter_reference(
    adapter: Any,
    view: Any,
    *,
    text_xy: tuple[float, float],
) -> Any:
    """Dimension the full-OD circle at the top chamfer's cylindrical shoulder."""
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    name = view_name(adapter, view)
    if not ddoc.ActivateView(name):
        raise RuntimeError(f"failed to activate OD reference view {name!r}")
    # Select the model edge, not a sheet-coordinate hit within the pick aperture
    # of the smaller top rim. The full OD survives at the chamfer's lower edge.
    center = (0.0, (COLUMN_LENGTH - END_CHAMFER) / 1000.0, 0.0)
    radius = OUTER_DIA / 2000.0
    matches = []
    for raw in visible_view_entities(view, 1, label="tube top full-OD shoulder"):
        edge = _early_bound(raw, "IEdge")
        curve = _early_bound(edge.GetCurve(), "ICurve")
        if not curve.IsCircle():
            continue
        values = tuple(float(value) for value in curve.CircleParams)
        if abs(values[6] - radius) > 1e-7:
            continue
        if any(abs(values[index] - center[index]) > 1e-7 for index in range(3)):
            continue
        if abs(abs(values[4]) - 1.0) > 1e-7:
            continue
        matches.append(edge)
    if len(matches) != 1:
        raise RuntimeError(
            f"expected one tube top full-OD shoulder edge, found {len(matches)}"
        )
    draw.ClearSelection2(True)
    if not view.SelectEntity(matches[0], False):
        raise RuntimeError("failed to select tube top full-OD shoulder edge")
    display = draw.AddDiameterDimension2(text_xy[0], text_xy[1], 0.0)
    draw.ClearSelection2(True)
    if display is None:
        raise RuntimeError("failed to add OD reference dimension")
    native = _early_bound(display, "IDisplayDimension")
    measured_mm = float(
        _early_bound(native.GetDimension2(0), "IDimension").SystemValue
    ) * 1000.0
    if abs(measured_mm - OUTER_DIA) > 1e-5:
        raise RuntimeError(
            f"tube OD reference measured {measured_mm:g}, expected {OUTER_DIA:g} mm"
        )
    display = _sw_type_info.early_bound_or_flag(
        display,
        "IDisplayDimension",
        "GetAnnotation",
        "SetText",
        "GetText",
        "SetSecondArrow",
        "GetUseDocSecondArrow",
        "GetSecondArrow",
        "SetBrokenLeader2",
        "GetUseDocBrokenLeader",
        "GetBrokenLeader2",
    )
    adapter._attempt(lambda: setattr(display, "Diametric", True))
    if not bool(adapter._attempt(lambda: display.Diametric)):
        raise RuntimeError("OD reference dimension is not diametric")
    adapter._attempt(lambda: setattr(display, "ArrowSide", 1))
    if int(adapter._attempt(lambda: display.ArrowSide)) != 1:
        raise RuntimeError("OD reference did not retain its outside arrow")
    display.SetSecondArrow(False, False)
    if bool(display.GetUseDocSecondArrow()) or bool(display.GetSecondArrow()):
        raise RuntimeError("OD reference retained its opposite-side arrow")
    adapter._attempt(lambda: setattr(display, "SolidLeader", False))
    if display.SetBrokenLeader2(False, 2) != 0:
        raise RuntimeError("failed to apply broken horizontal OD leader")
    if bool(display.GetUseDocBrokenLeader()) or int(display.GetBrokenLeader2()) != 2:
        raise RuntimeError("OD broken leader style did not persist")
    annotation = display.GetAnnotation()
    if annotation is None:
        raise RuntimeError("OD reference dimension has no annotation")
    display = set_reference_dimension(
        adapter,
        annotation,
        label="outer diameter reference",
        diameter=True,
    )
    display.SetText(2, OD_REFERENCE_SUFFIX)
    if str(display.GetText(2) or "").replace("\r\n", "\n") != OD_REFERENCE_SUFFIX:
        raise RuntimeError("OD reference note link did not persist")
    draw.EditRebuild3()
    return annotation


@_telemetry.traced("drawing.top_chamfer")
def _add_top_chamfer_dimension(
    adapter: Any,
    view: Any,
    *,
    text_xy: tuple[float, float],
    callout_above: str,
) -> Any:
    """Dimension the top-end OD break with a native chamfer dimension.

    In the length view the 45-degree break is the cone face's silhouette on
    the +X flank (sheet right), resolved from its model face and a projected
    point on the line it draws. Its lead-in is the top end face's outer rim,
    the circular edge the chamfer leaves at the top, seen edge-on as the end
    line. The OD flank cannot serve: farm leaves 20261027T073053Z and
    20261027T075752Z read every one of the view's 4 silhouettes as the cone's
    (two coincident per flank) and its 5 visible edges as 3 circles plus 2
    cross-hole curves, so no selectable entity draws the OD flank. Both picks
    are selected as objects, so no seat hit-test is involved. Returns the
    settled check that re-proves the dimension after the final rebuild.
    """
    radius = OUTER_DIA / 2.0
    chamfer_mid = model_point_in_view(
        adapter,
        view,
        (
            (radius - END_CHAMFER / 2.0) / 1000.0,
            (COLUMN_LENGTH - END_CHAMFER / 2.0) / 1000.0,
            0.0,
        ),
        label="tube top chamfer flank point",
    )
    chamfer = face_silhouettes_through(
        adapter,
        view,
        {"chamfer": (ConeFace(45.0), chamfer_mid)},
        label="tube top chamfer",
    )["chamfer"]
    lead_in = (
        scan_view_edges(view, label="tube top end rim")
        .circle_at(
            (0.0, COLUMN_LENGTH, 0.0),
            radius - END_CHAMFER,
            axis=(0.0, 1.0, 0.0),
            label="tube top end rim",
        )
        .edge
    )
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    name = view_name(adapter, view)
    if not ddoc.ActivateView(name):
        raise RuntimeError(f"failed to activate top chamfer view {name!r}")
    draw.ClearSelection2(True)
    manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    data = manager.CreateSelectData()
    data.View = view
    # Chamfered edge first, then its lead-in (SOLIDWORKS chamfer-dimension order).
    chamfer = _sw_type_info.early_bound_or_flag(chamfer, "ISilhouetteEdge", "Select2")
    if not bool(chamfer.Select2(False, data)):
        raise RuntimeError("failed to select the tube top chamfer silhouette")
    if not bool(_early_bound(lead_in, "IEntity").Select4(True, data)):
        raise RuntimeError("failed to select the tube top end rim edge")
    selected = int(manager.GetSelectedObjectCount2(-1))
    if selected != 2:
        raise RuntimeError(
            f"tube top chamfer selection holds {selected} entities, not 2"
        )
    display = ddoc.AddChamferDim(text_xy[0], text_xy[1], 0.0)
    draw.ClearSelection2(True)
    if display is None:
        raise RuntimeError("failed to add the tube top chamfer dimension")
    display = _early_bound(display, "IDisplayDimension")
    display.ChamferTextStyle = _CHAMFER_TEXT_DIST_ANG
    display.SetChamferPrecision(_CHAMFER_LENGTH, CHAMFER_PLACES)
    display.SetChamferPrecision(_CHAMFER_ANGLE, 0)
    display.ShowParenthesis = False
    display.SetText(1, "")
    display.SetText(2, "")
    display.SetText(3, callout_above)
    display.SetText(4, "")
    annotation = _early_bound(display.GetAnnotation(), "IAnnotation")
    if annotation is None:
        raise RuntimeError("tube top chamfer dimension has no annotation")
    if not annotation.SetPosition2(text_xy[0], text_xy[1], 0.0):
        raise RuntimeError("failed to position the tube top chamfer text")

    def settled() -> None:
        if bool(annotation.IsDangling()):
            raise RuntimeError("tube top chamfer dimension is dangling")
        native = _early_bound(display.GetDimension2(0), "IDimension")
        values = tuple(native.GetSystemChamferValues(0.0, 0.0) or ())
        if len(values) != 3 or not bool(values[0]):
            raise RuntimeError(f"tube top chamfer reads no chamfer values: {values!r}")
        length_mm, angle_deg = float(values[1]) * 1000.0, math.degrees(float(values[2]))
        if abs(length_mm - END_CHAMFER) > 1e-5 or abs(angle_deg - 45.0) > 1e-6:
            raise RuntimeError(
                f"tube top chamfer measures {length_mm:g} mm x {angle_deg:g} deg, "
                f"expected {END_CHAMFER:g} mm x 45 deg"
            )
        lanes = {part: str(display.GetText(part) or "") for part in (1, 2, 3, 4)}
        if (
            int(display.Type2) != _CHAMFER_DIMENSION
            or int(display.ChamferTextStyle) != _CHAMFER_TEXT_DIST_ANG
            or int(display.ChamferPrecision(_CHAMFER_LENGTH)) != CHAMFER_PLACES
            or int(display.ChamferPrecision(_CHAMFER_ANGLE)) != 0
            or bool(display.ShowParenthesis)
            or lanes != {1: "", 2: "", 3: callout_above, 4: ""}
        ):
            raise RuntimeError(
                "tube top chamfer dimension style/lanes did not persist: "
                f"type={display.Type2}, style={display.ChamferTextStyle}, "
                f"places=({display.ChamferPrecision(_CHAMFER_LENGTH)}, "
                f"{display.ChamferPrecision(_CHAMFER_ANGLE)}), lanes={lanes!r}"
            )
        placed = tuple(float(value) for value in (annotation.GetPosition() or ()))
        if (
            len(placed) < 2
            or math.dist(placed[:2], text_xy) > _CHAMFER_POSITION_TOLERANCE_M
        ):
            raise RuntimeError(
                f"tube top chamfer text moved: {placed!r}, requested {text_xy!r}"
            )

    settled()
    return settled


def _cross_hole_rim_edge(edges: Any, station_y_mm: float, *, label: str) -> Any:
    """Return the visible +Z outer-wall mouth edge of the cross hole at ``station_y_mm``."""
    hole_radius_m = CROSS_HOLE_DIAMETER / 2000.0
    outer_radius_m = OUTER_DIA / 2000.0
    matches: list[Any] = []
    for item in edges.edges:
        if item.circle is not None or item.line is not None:
            continue
        edge = _early_bound(item.edge, "IEdge")
        faces = edge.GetTwoAdjacentFaces2() or ()
        if len(faces) != 2 or any(face is None for face in faces):
            continue
        hole_cyl = None
        has_outer = False
        for face in faces:
            surface = _early_bound(_early_bound(face, "IFace2").GetSurface(), "ISurface")
            if not surface.IsCylinder():
                continue
            params = tuple(float(value) for value in surface.CylinderParams)
            radius_m = params[6]
            if abs(radius_m - hole_radius_m) < 1e-6:
                hole_cyl = params
            elif abs(radius_m - outer_radius_m) < 1e-6:
                has_outer = True
        if hole_cyl is None or not has_outer:
            continue
        if abs(hole_cyl[1] * 1000.0 - station_y_mm) > 1e-3:
            continue
        # IEdge::GetCurve must precede GetCurveParams2 so SolidWorks populates the curve.
        if edge.GetCurve() is None:
            continue
        curve_params = edge.GetCurveParams2()
        if not curve_params or len(curve_params) < 6 or float(curve_params[2]) <= 0.0:
            continue
        matches.append(edge)
    if len(matches) != 1:
        raise RuntimeError(
            f"expected one visible +Z cross-hole rim for {label} at y={station_y_mm:g} mm, "
            f"found {len(matches)}"
        )
    return matches[0]


@_telemetry.traced("drawing.cross_hole_station_references")
def _add_cross_hole_station_references(adapter: Any, length: Any) -> None:
    """Add REF vertical distances from each tube end to its cross-hole axis."""
    edges = scan_view_edges(length, label="tube length cross-hole references")
    rim_radius = OUTER_DIA / 2.0 - END_CHAMFER
    top_rim = edges.circle_at(
        (0.0, COLUMN_LENGTH, 0.0),
        rim_radius,
        axis=(0.0, 1.0, 0.0),
        label="tube top end rim",
    ).edge
    bottom_rim = edges.circle_at(
        (0.0, 0.0, 0.0),
        rim_radius,
        axis=(0.0, 1.0, 0.0),
        label="tube bottom end rim",
    ).edge
    specs = (
        (
            "upper cross-hole reference from top end",
            top_rim,
            _cross_hole_rim_edge(edges, UPPER_CROSS_HOLE_Y, label="upper cross hole"),
            UPPER_CROSS_HOLE_FROM_TOP,
            UPPER_STATION_REF_XY,
            (LENGTH_CENTER[0], _TUBE_TOP_Y),
            (LENGTH_CENTER[0], _TUBE_TOP_Y - UPPER_CROSS_HOLE_FROM_TOP / 5000.0),
        ),
        (
            "lower cross-hole reference from bottom end",
            bottom_rim,
            _cross_hole_rim_edge(edges, LOWER_CROSS_HOLE_Y, label="lower cross hole"),
            LOWER_CROSS_HOLE_Y,
            LOWER_STATION_REF_XY,
            (LENGTH_CENTER[0], _TUBE_BOTTOM_Y),
            (LENGTH_CENTER[0], _TUBE_BOTTOM_Y + LOWER_CROSS_HOLE_Y / 5000.0),
        ),
    )
    for label, end_edge, hole_edge, expected_mm, text_xy, p0, p1 in specs:
        display = add_edge_dimension(
            adapter,
            length,
            p0=p0,
            p1=p1,
            text_xy=text_xy,
            label=label,
            orientation="vertical",
            entities=(end_edge, hole_edge),
        )
        assert_dimension_measures(
            adapter,
            display,
            expected_mm=expected_mm,
            label=label,
            entities=(end_edge, hole_edge),
            tolerance_mm=1e-3,
        )
        annotation = _early_bound(display, "IDisplayDimension").GetAnnotation()
        if annotation is None:
            raise RuntimeError(f"{label} has no native annotation")
        set_reference_dimension(adapter, annotation, label=label)


def _add_view_a_arrow(adapter: Any, length: Any) -> None:
    """The letter arrow on the length view's top end that names VIEW A."""
    text_xy, tip_xy = VIEW_A_ARROW
    note = add_leader_note(
        adapter,
        "A",
        text_xy=text_xy,
        attach_xy=tip_xy,
        view=length,
        label="view A viewing arrow",
    )
    # add_note leaves text at the document height; size the letter here and
    # prove the leader tip did not move with it.
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    text_format = annotation.GetTextFormat(0)
    if text_format is None:
        raise RuntimeError("view A arrow note has no text format")
    text_format.CharHeight = VIEW_LETTER_HEIGHT
    if not annotation.SetTextFormat(0, False, text_format):
        raise RuntimeError("failed to size the view A arrow letter")
    rebuild_drawing(adapter, label="view A arrow letter")
    points = list(annotation.GetLeaderPointsAtIndex(0) or ())
    if len(points) < 6 or math.dist((points[-3], points[-2]), tip_xy) > 0.001:
        raise RuntimeError("view A arrow tip moved when its letter was sized")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open tube-frame source", adapter.open_model(str(SOURCE)))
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
    _set_precise_curve_quality(adapter)
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Tube Frame Column Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "tube frame; column; steel tube; polished",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    length = place_view(adapter, str(SOURCE), "*Front", *LENGTH_CENTER, scale=(1, 5))
    end = place_view(adapter, str(SOURCE), "*Top", *END_CENTER, scale=(2, 1))
    iso = place_view(
        adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_VIEW_SCALE
    )
    # The length view shows both stations as visible circles, so dashed bore
    # lines there would say nothing (MR r2): hidden lines removed, BEFORE the
    # chamfer dimension is attached to its silhouettes, so no later display
    # change regenerates them under it. The end view joins them (PR #1436
    # invariant; machinist review: its circles printed as draft polygons):
    # a precision-quality mode set right after placement, before its OD
    # reference and centre marks; it ends with hidden lines visible below.
    for view in (iso, length, end):
        set_hidden_lines_removed(adapter, view)

    curate_view_dimensions(
        adapter,
        end,
        keep=END_KEEP,
        view_label="end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    outer_diameter = _add_outer_diameter_reference(
        adapter,
        end,
        text_xy=(END_CENTER[0] + 0.090, END_CENTER[1] + 0.020),
    )
    length_annotations = curate_view_dimensions(
        adapter,
        length,
        keep=LENGTH_KEEP,
        view_label="length",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    dimensions = [outer_diameter, *length_annotations]
    set_dimension_callouts(adapter, dimensions, ABOVE_CALLOUTS, location="above")
    set_dimension_callouts(adapter, dimensions, BELOW_CALLOUTS, location="below")
    hole_text = model_point_in_view(
        adapter,
        length,
        (0.0, LOWER_CROSS_HOLE_Y / 1000.0, 0.0),
        label="lower cross-hole source sketch centre",
    )
    for annotation in length_annotations:
        if dimension_name(adapter, annotation) != "CrossHoleDia":
            continue
        display = adapter._attempt(lambda a=annotation: a.GetSpecificAnnotation())
        if display is None:
            raise RuntimeError("dimension callout has no display annotation")
        display = _sw_type_info.early_bound_or_flag(
            display, "IDisplayDimension", "SetText", "GetText"
        )
        # One callout for both stations: count and size, process, depth on
        # the value line, each station's mate on the line under it (rule 26).
        lanes = {
            1: CROSS_HOLE_PREFIX,
            2: CROSS_HOLE_SUFFIX,
            _CALLOUT_ABOVE: "",
            _CALLOUT_BELOW: CROSS_HOLE_MATES,
        }
        for part, text in lanes.items():
            display.SetText(part, text)
        applied = {part: str(display.GetText(part) or "") for part in lanes}
        if applied != lanes:
            raise RuntimeError(f"cross-hole callout lanes did not persist: {applied!r}")
        display = _early_bound(display, "IDisplayDimension")
        hole_dimension = _early_bound(display.GetDimension2(0), "IDimension")
        if "CrossHoleProfile" not in str(hole_dimension.FullName):
            raise RuntimeError("cross-hole callout lost its source sketch association")
        measured_mm = float(hole_dimension.SystemValue) * 1000.0
        if abs(measured_mm - CROSS_HOLE_DIAMETER) > 1e-5:
            raise RuntimeError(
                f"cross-hole callout measured {measured_mm:g}, expected {CROSS_HOLE_DIAMETER:g}"
            )
        display.DisplayAsLinear = False
        display.Diametric = True
        display.ArrowSide = 1
        display.SetSecondArrow(False, False)
        display.SolidLeader = False
        if display.SetBrokenLeader2(False, 2) != 0:
            raise RuntimeError("failed to apply broken horizontal cross-hole leader")
        if (
            bool(display.SolidLeader)
            or bool(display.GetUseDocBrokenLeader())
            or int(display.GetBrokenLeader2()) != 2
            or bool(display.GetUseDocSecondArrow())
            or bool(display.GetSecondArrow())
        ):
            raise RuntimeError("cross-hole leader style did not persist")
        if bool(display.DisplayAsLinear) or not bool(display.Diametric):
            raise RuntimeError("cross-hole callout did not retain diametric presentation")
        # A diametric callout hangs on its own leader, so SOLIDWORKS also drew
        # the dimension LEADER-LINE pair from the hole straight past the text
        # (a 93 mm diagonal run measured through IAnnotation::GetDisplayData)
        # on top of the broken leader's horizontal shoulder. Hiding the leader
        # lines leaves exactly the shoulder run and its arrow at the hole;
        # ``OffsetText`` is not available on radial/diametric dimensions, and
        # ``ArcExtensionLineOrOppositeSide`` is already False here.
        display.LeaderVisibility = _LEADER_LINE_NONE
        if int(display.LeaderVisibility) != _LEADER_LINE_NONE:
            raise RuntimeError("cross-hole callout kept its dimension leader line")
        # ``curate_view_dimensions`` already placed the text at the station
        # ``LENGTH_KEEP`` derives arithmetically; prove that station is the
        # projected source-sketch centre instead of moving the text again.
        placed = tuple(
            float(value) for value in (_early_bound(annotation, "IAnnotation").GetPosition() or ())
        )
        if len(placed) < 2:
            raise RuntimeError(
                f"cross-hole callout has no position read-back: {placed!r}"
            )
        if abs(placed[1] - hole_text[1]) > 1e-6:
            raise RuntimeError(
                "cross-hole callout is not aligned with its source station: "
                f"{placed[1] * 1000.0:g} vs {hole_text[1] * 1000.0:g} mm"
            )
    # The part authored these places (tube_frame_spec.DRAWING_PRECISION); this
    # sheet only proves they survived the import. A silent fallback to the
    # drawing document's places would print the 40.109 cut length at the
    # wrong grid and ask for a band the match-cut note explicitly refuses.
    assert_imported_precision(adapter, dimensions, IMPORTED_PRECISION)
    references = [
        annotation
        for annotation in dimensions
        if dimension_name(adapter, annotation) == "Length"
    ]
    if len(references) != 1:
        raise RuntimeError(
            f"expected one Length reference dimension, got {len(references)}"
        )
    display = set_reference_dimension(
        adapter,
        references[0],
        label="Length reference",
    )
    # The supply minimum and the cut-to-fit stack are the only place the
    # sheet states them; a dropped SetText must fail the sheet.
    lanes = {
        part: str(display.GetText(part) or "").replace("\r\n", "\n")
        for part in (_CALLOUT_ABOVE, _CALLOUT_BELOW)
    }
    if lanes != {
        _CALLOUT_ABOVE: LENGTH_SUPPLY_CALLOUT,
        _CALLOUT_BELOW: LENGTH_FIT_CALLOUT,
    }:
        raise RuntimeError(f"length supply/cut-to-fit callouts did not persist: {lanes!r}")
    # The chamfer prints its size alone: the cap's seating is the assembly's
    # check, not this part's (rule 7).
    chamfer_settled = _add_top_chamfer_dimension(
        adapter, length, text_xy=CHAMFER_TEXT_XY, callout_above=CHAMFER_EDGE_CALLOUT
    )
    _add_cross_hole_station_references(adapter, length)
    if not auto_center_marks(adapter, end, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to the annulus end view")

    if add_note(adapter, VIEW_A_CAPTION, *VIEW_A_CAPTION_XY) is None:
        raise RuntimeError("failed to caption VIEW A")
    _add_view_a_arrow(adapter, length)
    add_property_linked_note(adapter, "Isometric View Note", 0.175, 0.215)
    if add_note(adapter, NOTES, *NOTES_XY) is None:
        raise RuntimeError("failed to add the tube's numbered notes")
    # The end view's hidden lines carry the cross-hole through both walls
    # (rule 9).
    set_hidden_lines_visible(adapter, end)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Tube Frame Column Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        settled_checks=(chamfer_settled,),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

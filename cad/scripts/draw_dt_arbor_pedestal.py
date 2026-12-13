r"""Create the curated machinist drawing for the cylinder-arbor pedestal."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable
from math import atan, degrees, pi, radians, sqrt
from typing import Any, Literal

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    auto_center_marks,
    dimension_name,
    place_view,
    view_name,
)

import _config
from _check import check
from _com import _early_bound
from _drawing_annotation_extent import place_callout_clear, require_clear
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
    set_arc_endpoints_to_center,
    set_arc_endpoints_to_max,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_edges import visible_view_entities
from _drawing_edge_dimensions import add_edge_dimension
from _drawing_finish import add_surface_finish
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_projection import model_point_in_view
from _part_properties import part_drawing_unit
from _drawing_registry import DRAWINGS_BY_NAME
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _drawing_view_display import set_hidden_lines_removed
from _hole_spec import blind_cut_dia_mm
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _session import run_build
from _printed_limits import drilled_limits, limits
from _surface_finish import surface_finish_by_key
import _telemetry
from dt_arbor_pedestal_spec import (
    BORE_DIA,
    BORE_DIA_BAND as BORE_DIA_BAND,
    BORE_HEIGHT,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    DRAWING_REFERENCE_PRECISION,
    FOOT_DEPTH,
    FOOT_HEIGHT,
    FOOT_MID_Z,
    FOOT_NEAR_Z,
    FOOT_WIDTH,
    HOLE_CALLOUT_PRECISION,
    SCREW_HOLE_DIA,
    SCREW_Z,
    SET_SCREW_HOLE_SPEC,
    SET_SCREW_Z,
    STRAP_INNER_Z,
    STRAP_ROOT_Z,
    STRAP_T,
    SURFACE_FINISHES,
    TAPER_TANGENT_X,
    TAPER_TANGENT_Y,
    TOP_RADIUS,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_arbor_pedestal"]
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

SHEET_SCALE = (3.0, 2.0)  # 2.18 in tall; 3:2 fits front, plan, right side and iso cleanly
_S = SHEET_SCALE[0] / SHEET_SCALE[1] / 1000.0  # sheet meters per model mm

# Model y spans 0 (foot seat) to 55.37 (dome top). Third-angle layout: plan
# aligned above elevation, right-side profile aligned east of elevation, shaded
# iso upper right. Elevation sits high enough that the projected right-side
# view and its .20 foot-height lane clear the title block while leaving two
# dimension lanes above the plan under the top border.
_PART_MID_Y = (
    BORE_HEIGHT + TOP_RADIUS
) / 2.0  # foot 0 .. dome top (bore + dome radius)
FRONT_CENTER = (0.112, 0.125)
TOP_CENTER = (FRONT_CENTER[0], 0.218)
RIGHT_CENTER = (0.268, FRONT_CENTER[1])
ISO_CENTER = (0.362, 0.182)


def _front_y(model_y: float) -> float:
    """Sheet Y of a model-Y point in the front view (foot seat at model y=0)."""
    return FRONT_CENTER[1] + (model_y - _PART_MID_Y) * _S


def _top_y(model_z: float) -> float:
    """Sheet Y of a model-Z station in the plan view.

    A ``*Top`` view placed above the elevation projects model +Z downward, so
    the foot's far face (+Z, where the strap is flush) is the plan's BOTTOM
    edge and the exposed hold-down ledge is at the top. The view is centred on
    its bounding box, and the foot runs -20..+8 about the part origin, so the
    sheet centre is the foot's mid-depth, not model z 0.
    """
    return TOP_CENTER[1] - (model_z - FOOT_MID_Z) * _S


# Lanes for the two lateral locations: below the seat in the elevation (the
# bore's centreline extends down through the part, crossing no other
# dimension's extension line), and just above the plan, inside the foot-width
# lane.
BORE_LATERAL_XY = (FRONT_CENTER[0] - FOOT_WIDTH / 4.0 * _S, _front_y(0.0) - 0.010)
HOLE_LATERAL_XY = (TOP_CENTER[0] - FOOT_WIDTH / 4.0 * _S, _top_y(FOOT_NEAR_Z) + 0.008)

# Elevation carries heights off the foot seat and the bore; projected right
# side shows the upright/foot L-profile in solid lines and carries FootHt; plan
# carries the foot rectangle, strap band, and hold-down hole. Left lanes nest
# outward from the seat datum (journal axis, then overall ref).
FRONT_KEEP = {
    "BoreHeight": (FRONT_CENTER[0] - 0.038, _front_y(BORE_HEIGHT / 2.0)),
    # East of the elevation with clearance for the ~81 mm widest callout row
    # ("ARBOR MHA-DT-13 ENTERS BY HAND,") off the tapered flank and left of the
    # projected right-side view.
    "BoreDia": (FRONT_CENTER[0] + 0.068, _front_y(BORE_HEIGHT) - 0.006),
    "BoreLateral": BORE_LATERAL_XY,
    # Crown: the model's radius (_show_crown_radius), up and right of the dome.
    "DomeRadius": (0.172, _front_y(BORE_HEIGHT + TOP_RADIUS) + 0.010),
}
RIGHT_KEEP = {
    # East of the projected right-side view: the foot ledge runs outboard to the
    # right in *Right, so both the foot top and seat are solid horizontal edges
    # (rule 9: never dimension to a hidden edge on the front view).
    "FootHt": (
        RIGHT_CENTER[0] + FOOT_DEPTH * _S / 2.0 + 0.014,
        _front_y(FOOT_HEIGHT / 2.0),
    ),
}
TOP_KEEP = {
    # Above the plan, outside the hole lateral lane, so the apex tap leader
    # leaving downward does not cross the width dimension line.
    "Width": (TOP_CENTER[0], _top_y(FOOT_NEAR_Z) + 0.017),
    # Outer right lane, outboard of the strap band and set-screw station
    # nested inside it. On the left its far-face witness was the line the apex
    # tap callout's leader had to cross.
    "Depth": (TOP_CENTER[0] + 0.058, TOP_CENTER[1]),
    # Both plan depths work off the foot's far face (flush with the strap) so
    # the Z chain runs from a single edge.
    "HoldDownLocation": (
        TOP_CENTER[0] - 0.032,
        _top_y((STRAP_INNER_Z + SCREW_Z) / 2.0),
    ),
    # Right lanes, nested off the same far face: the apex set-screw tap's
    # station (#743) inside, the strap band outside it.
    "SetScrewLocation": (
        TOP_CENTER[0] + 0.028,
        _top_y((STRAP_INNER_Z + SET_SCREW_Z) / 2.0),
    ),
    "StrapDepth": (
        TOP_CENTER[0] + 0.044,
        _top_y((STRAP_INNER_Z + STRAP_ROOT_Z) / 2.0),
    ),
    "HoleLateral": HOLE_LATERAL_XY,
}
# X dimensions reference the foot's west side face in both views so the shop
# shares one touch-off datum rather than the symmetry axis.

# Arbor MHA-DT-13 enters by hand and is clamped by the apex screw (nothing
# turns in the bore), so it is drilled V (.377) with no band (fit audit F01).
ARBOR_NUMBER = str(_config.parts("dt-cylinder-gear-shaft")["number"])
SET_SCREW_NUMBER = str(_config.parts("sh-vn-arbor-set-screw")["number"])
DIMENSION_CALLOUTS = {
    "BoreDia": (
        f"V DRILL THRU\nARBOR {ARBOR_NUMBER} ENTERS BY HAND,\n"
        f"CLAMPED BY {SET_SCREW_NUMBER}"
    ),
}
CROWN_CALLOUT = "SIDES TANGENT"
# Flanks run straight from the .20 foot top tangent to the R.43 crown. A driven
# reference angle from seat to east flank (just over 90 deg) gives the taper
# explicitly off the seat datum.
_FLANK_RUN_PER_RISE = (FOOT_WIDTH / 2.0 - TAPER_TANGENT_X) / (
    TAPER_TANGENT_Y - FOOT_HEIGHT
)
FLANK_ANGLE_DEG = 90.0 + degrees(atan(_FLANK_RUN_PER_RISE))
_FLANK_PICK_Y = 25.4  # model mm, mid-flank
SEAT_ANGLE_PICK = (FRONT_CENTER[0] + (FOOT_WIDTH / 2.0 - 2.0) * _S, _front_y(0.0))
FLANK_ANGLE_PICK = (
    FRONT_CENTER[0]
    + (FOOT_WIDTH / 2.0 - (_FLANK_PICK_Y - FOOT_HEIGHT) * _FLANK_RUN_PER_RISE) * _S,
    _front_y(_FLANK_PICK_Y),
)
# East of the elevation, below the bore callout block: the arc sweeps from the
# seat's extension up to the flank.
FLANK_ANGLE_XY = (
    FRONT_CENTER[0] + FOOT_WIDTH * _S / 2.0 + 0.022,
    _front_y(FOOT_HEIGHT) + 0.018,
)
# Owner ruling 2026-11-20 (#2372): allow parallel sides as an option (1.47 deg
# draft is cosmetic on bar stock). Parallel sides stay tangent to R.43 so no
# printed dimension changes.
FLANK_ANGLE_CALLOUT = "PARALLEL\nSIDES OK"
# Apex tap stops at the arbor bore (MHA-SH-VN-54 spot is drilled through this
# hole at fit-up). Rewrite both native ``<hw-thru>`` extents to TO BORE and
# drop the thread class (covered by title block). Keep text concise so it stays
# inside the border.
SET_SCREW_PROCESS = "TAP"
# Hole Wizard drill sizes print .XXX on the inch sheet, by native variable.
HOLD_DOWN_PRECISION = {"hw-diam": HOLE_CALLOUT_PRECISION}
# Order: size, process (DRILL), then extent.
HOLD_DOWN_PROCESS = "DRILL"
_HOLD_DOWN_DIAMETER = "<hw-diam>"
SET_SCREW_PRECISION = {"hw-tapdrldia": HOLE_CALLOUT_PRECISION}
SET_SCREW_EXTENT = "TO BORE"
_THREAD_CLASS = re.compile(r"\s*(?:-\s*)?<hw-threadclass>\s*", re.IGNORECASE)
# The overall height's lane, left of the elevation.
OVERALL_HEIGHT_XY = (FRONT_CENTER[0] - 0.052, FRONT_CENTER[1])
# Tap callout sits between crown apex and plan, left of the hole so its leader
# clears the right-hand strap/set-screw lanes and its bottom row clears the
# elevation's padded outline.
_CROWN_APEX_Y = _front_y(BORE_HEIGHT + TOP_RADIUS)
_PLAN_FAR_Y = _top_y(STRAP_INNER_Z)
SET_SCREW_CALLOUT_XY = (TOP_CENTER[0] - 0.056, _CROWN_APEX_Y + 0.015)
# Hold-down callout (text centre, ~50 mm wide) sits left of the plan above the
# hole-station lane, leader dropping to the upper-west rim clear of Width above.
_HOLD_DOWN_RIM = SCREW_HOLE_DIA / 2.0 * _S * sqrt(0.5)
HOLD_DOWN_EDGE_XY = (TOP_CENTER[0] - _HOLD_DOWN_RIM, _top_y(SCREW_Z) + _HOLD_DOWN_RIM)
HOLD_DOWN_CALLOUT_XY = (TOP_CENTER[0] - 0.055, _top_y(FOOT_NEAR_Z) - 0.004)
# Shared plan centreline (part-frame mm) spanning the full foot depth across
# both the hold-down hole and the apex 4-40 tap on the foot's mid-width so the
# .47 lateral visibly locates both holes (rule 26).
_PLAN_CENTRELINE_OVERRUN_MM = 1.5
PLAN_HOLE_CENTRELINE_MM = (
    (0.0, BORE_HEIGHT + TOP_RADIUS, FOOT_NEAR_Z - _PLAN_CENTRELINE_OVERRUN_MM),
    (0.0, BORE_HEIGHT + TOP_RADIUS, STRAP_INNER_Z + _PLAN_CENTRELINE_OVERRUN_MM),
)

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in the
# part frame: origin on foot seat, X centred on .94 width, +Y up strap to crown,
# Z along arbor (far face flush with strap inner face at STRAP_INNER_Z, ledge
# toward -Z to FOOT_NEAR_Z). Arbor bore/crown run along Z at BORE_HEIGHT;
# hold-down and apex tap along Y at X = 0. Bands follow printed precision rows
# and DRILLED HOLES; Z runs off far face, X off west side face.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_arbor_pedestal"
_HALF_WIDTH = FOOT_WIDTH / 2.0
_HOLD_DOWN_STATION = STRAP_INNER_Z - SCREW_Z
_SET_SCREW_STATION = STRAP_INNER_Z - SET_SCREW_Z
_TAP_DRILL_DIA = blind_cut_dia_mm(SET_SCREW_HOLE_SPEC)
_TOP_KEEP = ((_SELF, "TOP_KEEP"),)
_FRONT_KEEP = ((_SELF, "FRONT_KEEP"),)
_RIGHT_KEEP = ((_SELF, "RIGHT_KEEP"),)
_SEAT_FINISH = surface_finish_by_key(SURFACE_FINISHES, "foot_seat")


def _plane(axis: str, value: float) -> dict[str, Any]:
    return {"frame": "model", "axis": axis, "value": value}


part_metadata(
    model_sources=(
        "FOOT_WIDTH",
        "FOOT_HEIGHT",
        "STRAP_INNER_Z",
        "FOOT_NEAR_Z",
        "BORE_HEIGHT",
    ),
    precision_sources=(
        "DRAWING_PRECISION",
        "DRAWING_PRECISION_BY_NAME",
        "DRAWING_REFERENCE_PRECISION",
        "HOLE_CALLOUT_PRECISION",
        (_SELF, "HOLD_DOWN_PRECISION"),
        (_SELF, "SET_SCREW_PRECISION"),
    ),
)
# The foot seat on harmonic-base: the datum the height chain runs from, the
# one face the Ra 125 flag says must be cut.
requirement(
    "foot_seat",
    kind="face",
    faces=(_SEAT_FINISH.face,),
    requirements=("plane", "finish_ra"),
    fields={
        "plane": (_plane("y", 0.0), ("__frame__", "SURFACE_FINISHES")),
        "finish_ra": (_SEAT_FINISH.roughness_um, ("SURFACE_FINISHES",)),
    },
    precision={"finish_ra": 1},
)
# The hold-down ledge's top: the foot height .20 off the seat (RIGHT_KEEP
# "FootHt").
requirement(
    "foot_top",
    kind="face",
    faces=(PlanarFace((0.0, 1.0, 0.0), FOOT_HEIGHT),),
    requirements=("height",),
    fields={
        "plane": (_plane("y", FOOT_HEIGHT), ("FOOT_HEIGHT",)),
        "height": (
            limits(FOOT_HEIGHT, _P["FootHt"], unit=UNIT),
            ("FOOT_HEIGHT", "UNIT", *_RIGHT_KEEP),
        ),
        "height_nominal": (FOOT_HEIGHT, ("FOOT_HEIGHT",)),
        "height_from": ("foot_seat", _RIGHT_KEEP),
    },
    precision={"height": _P["FootHt"]},
)
# The far face: the foot's +Z end and the strap's inner face, one plane. The
# plan's Z chain (foot depth, strap depth, hold-down and tap stations) runs
# from it.
requirement(
    "far_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), STRAP_INNER_Z),),
    requirements=("plane",),
    fields={"plane": (_plane("z", STRAP_INNER_Z), ("STRAP_INNER_Z",))},
)
# The ledge's outboard end: the foot depth 1.10 (TOP_KEEP "Depth").
requirement(
    "near_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -FOOT_NEAR_Z),),
    requirements=("depth",),
    fields={
        "plane": (_plane("z", FOOT_NEAR_Z), ("FOOT_NEAR_Z",)),
        "depth": (
            limits(FOOT_DEPTH, _P["Depth"], unit=UNIT),
            ("FOOT_DEPTH", "UNIT", *_TOP_KEEP),
        ),
        "depth_nominal": (FOOT_DEPTH, ("FOOT_DEPTH",)),
        "depth_from": ("far_face", _TOP_KEEP),
    },
    precision={"depth": _P["Depth"]},
)
# The strap's outer face, where the ledge starts: the strap depth .40
# (TOP_KEEP "StrapDepth", its hidden reference sketch).
requirement(
    "strap_outer_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -STRAP_ROOT_Z),),
    requirements=("depth",),
    fields={
        "plane": (_plane("z", STRAP_ROOT_Z), ("STRAP_ROOT_Z",)),
        "depth": (
            limits(STRAP_T, _P["StrapDepth"], unit=UNIT),
            ("STRAP_T", "UNIT", "REFERENCE_SKETCHES", *_TOP_KEEP),
        ),
        "depth_nominal": (STRAP_T, ("STRAP_T",)),
        "depth_from": ("far_face", _TOP_KEEP),
    },
    precision={"depth": _P["StrapDepth"]},
)
# The foot's side faces: the west one is the X origin both laterals run from
# (rule 10); the east one closes the width .94 (TOP_KEEP "Width").
requirement(
    "west_side",
    kind="face",
    faces=(PlanarFace((-1.0, 0.0, 0.0), _HALF_WIDTH),),
    requirements=("plane",),
    fields={"plane": (_plane("x", -_HALF_WIDTH), ("__frame__", "FOOT_WIDTH"))},
)
requirement(
    "east_side",
    kind="face",
    faces=(PlanarFace((1.0, 0.0, 0.0), _HALF_WIDTH),),
    requirements=("width",),
    fields={
        "plane": (_plane("x", _HALF_WIDTH), ("__frame__", "FOOT_WIDTH")),
        "width": (
            limits(FOOT_WIDTH, _P["Width"], unit=UNIT),
            ("FOOT_WIDTH", "UNIT", *_TOP_KEEP),
        ),
        "width_nominal": (FOOT_WIDTH, ("FOOT_WIDTH",)),
        "width_from": ("west_side", _TOP_KEEP),
    },
    precision={"width": _P["Width"]},
)
# The two tapered flanks: straight from the foot top at the foot's full width
# up to tangency with the crown (CROWN_CALLOUT), the east one's lean off the
# seat printed as the (91.47 deg) reference with the owner's PARALLEL SIDES OK
# beneath it (_add_flank_angle, FLANK_ANGLE_CALLOUT): sides parallel and
# tangent to the crown are as good, standing TOP_RADIUS off the X = 0 centre.
# No band prints on either; the .94, .20, 1.75 and R.43 fix them.
_FLANK_NORMAL_SCALE = 1.0 / sqrt(1.0 + _FLANK_RUN_PER_RISE**2)
_FLANK_NORMALS = tuple(
    (_sign * _FLANK_NORMAL_SCALE, _FLANK_RUN_PER_RISE * _FLANK_NORMAL_SCALE, 0.0)
    for _sign in (1.0, -1.0)
)
_FLANK_OFFSET = (_HALF_WIDTH + _FLANK_RUN_PER_RISE * FOOT_HEIGHT) * _FLANK_NORMAL_SCALE
_FLANK_GEOMETRY = (
    "FOOT_WIDTH",
    "FOOT_HEIGHT",
    "TAPER_TANGENT_X",
    "TAPER_TANGENT_Y",
    (_SELF, "_FLANK_RUN_PER_RISE"),
)
requirement(
    "flanks",
    kind="tapered_side",
    faces=tuple(PlanarFace(normal, _FLANK_OFFSET) for normal in _FLANK_NORMALS),
    requirements=("angle_ref_deg", "parallel_sides_ok"),
    fields={
        "normals": ([list(normal) for normal in _FLANK_NORMALS], _FLANK_GEOMETRY),
        "angle_ref_deg": (
            FLANK_ANGLE_DEG,
            ((_SELF, "FLANK_ANGLE_DEG"), (_SELF, "_add_flank_angle")),
        ),
        "dimension_type": ("reference", ((_SELF, "_add_flank_angle"),)),
        "angle_from": ("foot_seat", ((_SELF, "_add_flank_angle"),)),
        "root_half_width_nominal": (_HALF_WIDTH, ("FOOT_WIDTH",)),
        "root_height_nominal": (FOOT_HEIGHT, ("FOOT_HEIGHT",)),
        "tangent_half_width_nominal": (TAPER_TANGENT_X, ("TAPER_TANGENT_X",)),
        "tangent_height_nominal": (TAPER_TANGENT_Y, ("TAPER_TANGENT_Y",)),
        "tangent_to": ("crown", ((_SELF, "CROWN_CALLOUT"),)),
        "parallel_sides_ok": (True, ((_SELF, "FLANK_ANGLE_CALLOUT"),)),
        "parallel_half_width_nominal": (
            TOP_RADIUS,
            ("TOP_RADIUS", (_SELF, "FLANK_ANGLE_CALLOUT"), (_SELF, "CROWN_CALLOUT")),
        ),
        "callout": (FLANK_ANGLE_CALLOUT, ((_SELF, "FLANK_ANGLE_CALLOUT"),)),
    },
)
# The arched top: R.43 (FRONT_KEEP "DomeRadius", SIDES TANGENT) on the bore's
# centre, across the strap depth from the far face; the (2.18) overall height
# to its apex is a reference (_set_reference_precision).
requirement(
    "crown",
    kind="arc",
    faces=(CylinderFace(2.0 * TOP_RADIUS),),
    requirements=("radius",),
    fields={
        "center": ([0.0, BORE_HEIGHT, STRAP_INNER_Z], ("BORE_HEIGHT", "STRAP_INNER_Z")),
        "axis": ((0.0, 0.0, -1.0), ("__frame__", "STRAP_T")),
        "apex": ((0.0, 1.0, 0.0), ("__frame__",)),
        "radius": (
            limits(TOP_RADIUS, _P["DomeRadius"], unit=UNIT),
            ("TOP_RADIUS", "UNIT", *_FRONT_KEEP),
        ),
        "radius_nominal": (TOP_RADIUS, ("TOP_RADIUS",)),
        "concentric_with": ("arbor_bore", ((_SELF, "_show_crown_radius"),)),
        "callout": (CROWN_CALLOUT, ((_SELF, "CROWN_CALLOUT"),)),
        "overall_height_ref": (
            BORE_HEIGHT + TOP_RADIUS,
            (
                "BORE_HEIGHT",
                "TOP_RADIUS",
                (_SELF, "OVERALL_HEIGHT_XY"),
                (_SELF, "_set_reference_precision"),
            ),
        ),
    },
    precision={
        "radius": _P["DomeRadius"],
        "overall_height_ref": DRAWING_REFERENCE_PRECISION["overall height"],
    },
)
# The drilled arbor bore through the strap: Ø.377 V DRILL THRU, ARBOR
# MHA-DT-13 ENTERS BY HAND, CLAMPED BY MHA-SH-VN-54 (fit audit F01, whose
# MHA-DT-VN-64 is that screw's prior number; FRONT_KEEP "BoreDia",
# DIMENSION_CALLOUTS), no roughness symbol (a clamp seat, rule 6); its axis
# 1.75 off the seat (FRONT_KEEP "BoreHeight") and .47 off the west side
# (BoreLateral, under the elevation).
requirement(
    "arbor_bore",
    kind="hole",
    faces=(CylinderFace(BORE_DIA, contains_y_mm=BORE_HEIGHT),),
    requirements=("dia", "thru", "process", "mates", "height", "lateral"),
    fields={
        "at": ([0.0, BORE_HEIGHT, STRAP_INNER_Z], ("BORE_HEIGHT", "STRAP_INNER_Z")),
        "axis": ((0.0, 0.0, -1.0), ("__frame__", "STRAP_T")),
        "dia": (
            drilled_limits(BORE_DIA, _P["BoreDia"], unit=UNIT),
            ("BORE_DIA", "BORE_DIA_BAND", "UNIT", *_FRONT_KEEP),
        ),
        "nominal_dia": (BORE_DIA, ("BORE_DIA",)),
        "thru": (True, ((_SELF, "DIMENSION_CALLOUTS"),)),
        "process": ("drill", ((_SELF, "DIMENSION_CALLOUTS"),)),
        "drill": ("V", ((_SELF, "DIMENSION_CALLOUTS"),)),
        "callout": (DIMENSION_CALLOUTS["BoreDia"], ((_SELF, "DIMENSION_CALLOUTS"),)),
        "mates": (ARBOR_NUMBER, ((_SELF, "ARBOR_NUMBER"),)),
        "height": (
            limits(BORE_HEIGHT, _P["BoreHeight"], unit=UNIT),
            ("BORE_HEIGHT", "UNIT", *_FRONT_KEEP),
        ),
        "height_nominal": (BORE_HEIGHT, ("BORE_HEIGHT",)),
        "height_from": ("foot_seat", _FRONT_KEEP),
        "lateral": (
            limits(_HALF_WIDTH, _P["BoreLateral"], unit=UNIT),
            ("FOOT_WIDTH", "UNIT", "REFERENCE_SKETCHES", *_FRONT_KEEP),
        ),
        "lateral_nominal": (_HALF_WIDTH, ("FOOT_WIDTH",)),
        "lateral_from": ("west_side", _FRONT_KEEP),
    },
    precision={
        "dia": _P["BoreDia"],
        "height": _P["BoreHeight"],
        "lateral": _P["BoreLateral"],
    },
)
# The #8 close-clearance hold-down hole through the ledge, drilled from the
# seat in the model: its native callout (Ø.180 DRILL THRU ALL), .75 off the
# far face (TOP_KEEP "HoldDownLocation") and .47 off the west side
# (HoleLateral).
_HOLE_LATERAL = (
    limits(_HALF_WIDTH, _P["HoleLateral"], unit=UNIT),
    ("FOOT_WIDTH", "UNIT", "REFERENCE_SKETCHES", *_TOP_KEEP),
)
_HOLD_DOWN_CALLOUT = ("SCREW_HOLE_SPEC", (_SELF, "hold_down_callout_definitions"))
requirement(
    "hold_down_hole",
    kind="hole",
    faces=(CylinderFace(SCREW_HOLE_DIA),),
    requirements=("dia", "thru", "station", "lateral"),
    fields={
        "at": ([0.0, 0.0, SCREW_Z], ("SCREW_Z",)),
        "axis": ((0.0, 1.0, 0.0), ("SCREW_HOLE_SPEC",)),
        "dia": (
            drilled_limits(SCREW_HOLE_DIA, HOLD_DOWN_PRECISION["hw-diam"], unit=UNIT),
            ("SCREW_HOLE_DIA", "UNIT", (_SELF, "HOLD_DOWN_PRECISION")),
        ),
        "nominal_dia": (SCREW_HOLE_DIA, ("SCREW_HOLE_DIA", "SCREW_HOLE_SPEC")),
        "thru": (True, _HOLD_DOWN_CALLOUT),
        "process": ("drill", ((_SELF, "HOLD_DOWN_PROCESS"),)),
        "station": (
            limits(_HOLD_DOWN_STATION, _P["HoldDownLocation"], unit=UNIT),
            ("SCREW_Z", "STRAP_INNER_Z", "UNIT", "REFERENCE_SKETCHES", *_TOP_KEEP),
        ),
        "station_nominal": (_HOLD_DOWN_STATION, ("SCREW_Z", "STRAP_INNER_Z")),
        "station_from": ("far_face", _TOP_KEEP),
        "lateral": _HOLE_LATERAL,
        "lateral_nominal": (_HALF_WIDTH, ("FOOT_WIDTH",)),
        "lateral_from": ("west_side", _TOP_KEEP),
    },
    precision={
        "dia": HOLD_DOWN_PRECISION["hw-diam"],
        "station": _P["HoldDownLocation"],
        "lateral": _P["HoleLateral"],
    },
)
# The #4-40 apex tap, down through the crown at the strap's mid-depth and
# stopped at the arbor bore: its native callout (Ø.089 TO BORE / TAP 4-40 UNC
# TO BORE), .20 off the far face (TOP_KEEP "SetScrewLocation"), and on the
# hold-down's .47 by the one plan centreline the two holes share
# (PLAN_HOLE_CENTRELINE_MM).
_TAP_CALLOUT = ("SET_SCREW_HOLE_SPEC", (_SELF, "set_screw_callout_definitions"))
requirement(
    "apex_tap",
    kind="threaded_hole",
    faces=(CylinderFace(_TAP_DRILL_DIA),),
    requirements=("thread", "dia", "into", "station", "lateral"),
    fields={
        "at": (
            [0.0, BORE_HEIGHT + TOP_RADIUS, SET_SCREW_Z],
            ("BORE_HEIGHT", "TOP_RADIUS", "SET_SCREW_Z"),
        ),
        "axis": ((0.0, -1.0, 0.0), ("SET_SCREW_HOLE_SPEC",)),
        "thread": (
            f"{SET_SCREW_HOLE_SPEC.size} UNC-{SET_SCREW_HOLE_SPEC.thread_class}",
            _TAP_CALLOUT,
        ),
        "dia": (
            drilled_limits(
                _TAP_DRILL_DIA, SET_SCREW_PRECISION["hw-tapdrldia"], unit=UNIT
            ),
            (
                "SET_SCREW_HOLE_SPEC",
                ("_hole_spec", "TAP_DRILL_MM"),
                "UNIT",
                (_SELF, "SET_SCREW_PRECISION"),
            ),
        ),
        "nominal_dia": (
            _TAP_DRILL_DIA,
            ("SET_SCREW_HOLE_SPEC", ("_hole_spec", "TAP_DRILL_MM")),
        ),
        "into": ("arbor_bore", (*_TAP_CALLOUT, (_SELF, "SET_SCREW_EXTENT"))),
        "callout_extent": (SET_SCREW_EXTENT, ((_SELF, "SET_SCREW_EXTENT"),)),
        "station": (
            limits(_SET_SCREW_STATION, _P["SetScrewLocation"], unit=UNIT),
            ("SET_SCREW_Z", "STRAP_INNER_Z", "UNIT", "REFERENCE_SKETCHES", *_TOP_KEEP),
        ),
        "station_nominal": (_SET_SCREW_STATION, ("SET_SCREW_Z", "STRAP_INNER_Z")),
        "station_from": ("far_face", _TOP_KEEP),
        "lateral": (
            _HOLE_LATERAL[0],
            (*_HOLE_LATERAL[1], (_SELF, "PLAN_HOLE_CENTRELINE_MM")),
        ),
        "lateral_nominal": (_HALF_WIDTH, ("FOOT_WIDTH",)),
        "lateral_from": ("west_side", ((_SELF, "PLAN_HOLE_CENTRELINE_MM"),)),
    },
    precision={
        "dia": SET_SCREW_PRECISION["hw-tapdrldia"],
        "station": _P["SetScrewLocation"],
        "lateral": _P["HoleLateral"],
    },
)

# Half the ink of a drawn line: the 0.25 mm line weight.
_LINE_HALF_M = 0.000125


def _line_box(x0: float, y0: float, x1: float, y1: float) -> tuple[float, ...]:
    """A drawn horizontal or vertical line as the box its ink covers."""
    return (
        min(x0, x1) - _LINE_HALF_M,
        min(y0, y1) - _LINE_HALF_M,
        max(x0, x1) + _LINE_HALF_M,
        max(y0, y1) + _LINE_HALF_M,
    )


def set_screw_callout_below() -> dict[str, tuple[float, ...]]:
    """The elevation ink under the apex tap callout's band: its text must
    clear it from above (place_callout_clear's ``below``)."""
    overall_x = OVERALL_HEIGHT_XY[0]
    return {
        "crown apex and its overall-height extension line": _line_box(
            overall_x, _CROWN_APEX_Y, FRONT_CENTER[0], _CROWN_APEX_Y
        ),
        "overall height dimension line": _line_box(
            overall_x, _front_y(0.0), overall_x, _CROWN_APEX_Y
        ),
    }


def set_screw_callout_beside() -> dict[str, tuple[float, ...]]:
    """The plan's left lane over the band: the text clears it from the
    right, and the leader must not cross it (place_callout_clear's
    ``beside``). The far face is split at the plan's west edge: the leader has
    to cross the face itself to reach the hole, but not the extension line
    the hold-down lane draws off it."""
    plan_west = TOP_CENTER[0] - FOOT_WIDTH / 2.0 * _S
    lane_x = TOP_KEEP["HoldDownLocation"][0]
    return {
        "plan far-face extension line": _line_box(
            lane_x, _PLAN_FAR_Y, plan_west, _PLAN_FAR_Y
        ),
        "hold-down location dimension line": _line_box(
            lane_x, _PLAN_FAR_Y, lane_x, _top_y(SCREW_Z)
        ),
    }


def set_screw_callout_above() -> dict[str, tuple[float, ...]]:
    """The plan's far face over the band: the text stays under it."""
    return {
        "plan far face": _line_box(
            TOP_CENTER[0] - FOOT_WIDTH / 2.0 * _S,
            _PLAN_FAR_Y,
            TOP_CENTER[0] + FOOT_WIDTH / 2.0 * _S,
            _PLAN_FAR_Y,
        ),
    }


def _set_reference_precision(display: Any, label: str) -> None:
    """Give a SHEET-derived dimension its PART-authored decimal places.

    drawing-simplicity-policy.md `How the repository implements the guidelines` puts display precision on the model, and every imported
    dimension here is read back by ``assert_imported_precision``. The strap
    band, the hold-down station and both lateral locations are owned by the
    part's hidden reference sketches, and the crown radius is the dome's own
    diameter printed radial (#810 Codex l4afp). What is left is the
    parenthesised overall height, a band-free restatement. Its places are
    still specification, so they come from the spec, never a literal.
    """
    places = DRAWING_REFERENCE_PRECISION[label]
    display = _early_bound(display, "IDisplayDimension")
    # -1: swDimensionPrecisionSettings_e do-not-change for dual/tolerance
    # places. Keep the subscript literal so _drawing_contract sees the spec lookup.
    display.SetPrecision3(DRAWING_REFERENCE_PRECISION[label], -1, -1, -1)
    applied = int(display.GetPrimaryPrecision2())
    if applied != places:
        raise RuntimeError(
            f"{label}: sheet dimension prints {applied} decimal places, not {places}"
        )


@_telemetry.traced("drawing.arbor.front_entity_scan")
def _front_entities(adapter: Any, view: Any) -> tuple[Any, Any, Any]:
    """Return the foot-seat, crown and east-flank entities."""
    foot_candidates: list[tuple[float, Any]] = []
    circle_candidates: list[tuple[float, float, Any]] = []
    flank_ends = (
        (FOOT_WIDTH / 2.0, FOOT_HEIGHT),
        (TAPER_TANGENT_X, TAPER_TANGENT_Y),
    )

    def _at(point: tuple[float, ...], target: tuple[float, float]) -> bool:
        return abs(point[0] - target[0]) <= 0.01 and abs(point[1] - target[1]) <= 0.01

    flank_edges: list[Any] = []
    for raw_edge in visible_view_entities(view, 1, label="pedestal front edges"):
        edge = _early_bound(raw_edge, "IEdge")
        curve = edge.GetCurve()
        if curve is not None:
            curve = _early_bound(curve, "ICurve")
            if curve.IsCircle():
                params = tuple(float(value) * 1000.0 for value in curve.CircleParams)
                circle_candidates.append((params[6], params[1], edge))
        start = edge.GetStartVertex()
        end = edge.GetEndVertex()
        if start is None or end is None:
            continue
        start = _early_bound(start, "IVertex")
        end = _early_bound(end, "IVertex")
        p0 = tuple(float(value) * 1000.0 for value in start.GetPoint())
        p1 = tuple(float(value) * 1000.0 for value in end.GetPoint())
        if abs(p0[1]) <= 0.01 and abs(p1[1]) <= 0.01:
            foot_candidates.append((abs(p1[0] - p0[0]), edge))
        if any(
            _at(p0, first) and _at(p1, second)
            for first, second in (flank_ends, flank_ends[::-1])
        ):
            flank_edges.append(edge)
    if not foot_candidates:
        raise RuntimeError("front view has no model edge on the foot-seat plane")
    foot_span, foot_edge = max(foot_candidates, key=lambda item: item[0])
    if foot_span < FOOT_WIDTH - 0.1:
        raise RuntimeError(f"foot-seat edge span is only {foot_span:.3f} mm")
    if not circle_candidates:
        raise RuntimeError("front view has no circular model edges")
    dome_radius, dome_height, dome_edge = min(
        circle_candidates,
        key=lambda item: abs(item[0] - TOP_RADIUS) + abs(item[1] - BORE_HEIGHT),
    )
    if abs(dome_radius - TOP_RADIUS) > 0.01 or abs(dome_height - BORE_HEIGHT) > 0.01:
        raise RuntimeError("front view has no circular dome edge")
    if not flank_edges:
        raise RuntimeError("front view has no east flank edge")
    return foot_edge, dome_edge, flank_edges[0]


_ARROWS_OUTSIDE = 1  # swDimensionArrowsSide_e.swDimArrowsOutside


@_telemetry.traced("drawing.crown_radius")
def _show_crown_radius(adapter: Any, annotations: list[Any]) -> None:
    """Dress the model's crown radius (DomeRadius, part-owned places).

    The dome is a full-circle boss in the model, but only its upper arc
    survives on the part, and a print gives an arc a radius -- so the PART
    dimensions it as one (#810 Codex l4afp, drawing-simplicity-policy.md `How the repository implements the guidelines`). The sheet must not
    flip a model diameter radial instead: that keeps the value and re-reads it
    as a radius, and v37 printed an R22 crown on this R11 part.
    """
    for raw_annotation in annotations:
        annotation = _early_bound(raw_annotation, "IAnnotation")
        if dimension_name(adapter, annotation) != "DomeRadius":
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        if bool(display.Diametric):
            raise RuntimeError("the imported crown dimension is not radial")
        # Label flank tangency (words only; reference flank angle prints lean).
        display.SetText(4, CROWN_CALLOUT)
        # The leader runs from the text toward the crown centre; with the
        # default "extend to the opposite side" it kept going through the bore
        # and crossed the Ø9.55 dimension at the centre. Stop it at the arc.
        display.ArcExtensionLineOrOppositeSide = False
        # Arrow outside the arc (swDimArrowsOutside) so the leader terminates at
        # the crown instead of running through the bore to the centre.
        display.ArrowSide = _ARROWS_OUTSIDE
        if (
            bool(display.Diametric)
            or str(display.GetText(4) or "") != CROWN_CALLOUT
            or bool(display.ArcExtensionLineOrOppositeSide)
            or int(display.ArrowSide) != _ARROWS_OUTSIDE
        ):
            raise RuntimeError("crown radius display did not persist")
        _telemetry.info(f"crown radius: DomeRadius text {display.GetText(1)!r}")
        return
    raise RuntimeError("front view has no imported DomeRadius to show as the crown")


@_telemetry.traced("drawing.set_screw_callout_clear")
def _prove_set_screw_callout_clear(adapter: Any, display: Any) -> None:
    """Place the apex tap callout from its read-back ink and prove it: inside
    the zone frame, its text clear of the crown apex, the overall height, both
    left lanes and the plan, and its leader off every line but the plan face
    it has to cross (v37: 22.6 mm past the frame, over the (61.72) and the
    elevation)."""
    annotation = _early_bound(display, "IDisplayDimension").GetAnnotation()
    ink = place_callout_clear(
        adapter,
        annotation,
        label="apex set-screw tap",
        below=set_screw_callout_below(),
        beside=set_screw_callout_beside(),
    )
    # place_callout_clear only moves up and right; the plan above the band
    # is proven separately so a move can never push the text into it.
    require_clear(ink.label, ink.text, set_screw_callout_above())


def set_screw_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """Rewrite the native tap callout's definition parts (5..8).

    Both ``<hw-thru>`` extents become TO BORE and the thread class goes (the
    title block states it). Every Hole Wizard size variable stays.
    """
    if set(definitions) != {5, 6, 7, 8}:
        raise RuntimeError(f"unexpected tap callout parts: {definitions!r}")
    if "\n".join(definitions.values()).count("<hw-thru>") != 2:
        raise RuntimeError(f"tap callout lacks its two native extents: {definitions!r}")
    updated = {
        part: text.replace("<hw-thru>", SET_SCREW_EXTENT)
        for part, text in definitions.items()
    }
    thread_parts = [
        part for part, text in updated.items() if "<hw-threadclass>" in text.lower()
    ]
    if len(thread_parts) != 1:
        raise RuntimeError(f"tap thread line is not in one callout part: {updated!r}")
    part = thread_parts[0]
    updated[part] = re.sub(
        r" {2,}", " ", _THREAD_CLASS.sub(" ", updated[part])
    ).rstrip()
    return updated


def hold_down_callout_definitions(definitions: dict[int, str]) -> dict[int, str]:
    """Put DRILL after the hold-down hole's one native diameter variable."""
    if set(definitions) != {5, 6, 7, 8}:
        raise RuntimeError(f"unexpected hold-down callout parts: {definitions!r}")
    joined = "\n".join(definitions.values())
    if joined.count(_HOLD_DOWN_DIAMETER) != 1 or HOLD_DOWN_PROCESS in joined:
        raise RuntimeError(f"hold-down callout lacks one bare diameter: {definitions!r}")
    return {
        part: text.replace(
            _HOLD_DOWN_DIAMETER, f"{_HOLD_DOWN_DIAMETER} {HOLD_DOWN_PROCESS}"
        )
        for part, text in definitions.items()
    }


def _rewrite_callout_definitions(
    display: Any, rewrite: Callable[[dict[int, str]], dict[int, str]]
) -> dict[int, str]:
    """Write a native hole callout's rewritten definitions, prove they
    persisted and return the resolved text parts."""
    native = _early_bound(display, "IDisplayDimension")
    definitions = {part: str(native.GetText(part) or "") for part in (5, 6, 7, 8)}
    updated = rewrite(definitions)
    for definition_part, writable_part in ((5, 1), (6, 2), (7, 3), (8, 4)):
        if updated[definition_part] != definitions[definition_part]:
            native.SetText(writable_part, updated[definition_part])
    persisted = {part: str(native.GetText(part) or "") for part in (5, 6, 7, 8)}
    if persisted != updated:
        raise RuntimeError(f"callout definitions did not persist: {persisted!r}")
    return {part: str(native.GetText(part) or "") for part in (1, 2, 3, 4)}


@_telemetry.traced("drawing.arbor.tap_callout_text")
def _set_tap_callout_text(display: Any) -> None:
    """Write the rewritten tap definitions and prove they resolved."""
    resolved = _rewrite_callout_definitions(display, set_screw_callout_definitions)
    joined = "\n".join(resolved.values())
    if joined.count(SET_SCREW_EXTENT) != 2 or "2B" in joined:
        raise RuntimeError(f"apex tap callout text did not resolve: {resolved!r}")
    _telemetry.info(f"apex tap callout: {resolved!r}")


@_telemetry.traced("drawing.arbor.hold_down_callout_text")
def _set_hold_down_callout_text(display: Any) -> None:
    """Write the size-first hold-down definitions and prove they resolved."""
    resolved = _rewrite_callout_definitions(display, hold_down_callout_definitions)
    joined = "\n".join(resolved.values())
    if joined.count(f" {HOLD_DOWN_PROCESS}") != 1 or joined.lstrip().startswith(
        HOLD_DOWN_PROCESS
    ):
        raise RuntimeError(f"hold-down callout text did not resolve: {resolved!r}")
    _telemetry.info(f"hold-down callout: {resolved!r}")


@_telemetry.traced("drawing.diameter_second_arrow", label_param="label")
def _disable_diameter_second_arrow(
    adapter: Any,
    annotations: list[Any],
    *,
    dimension: str,
    label: str,
) -> None:
    """Remove a diameter dimension's optional arrow across the far side."""
    for raw_annotation in annotations:
        annotation = _early_bound(raw_annotation, "IAnnotation")
        if dimension_name(adapter, annotation) != dimension:
            continue
        display = annotation.GetSpecificAnnotation()
        if display is None:
            raise RuntimeError(f"dimension {dimension!r} has no display annotation")
        display = _early_bound(display, "IDisplayDimension")
        display.SetSecondArrow(False, False)
        if bool(display.GetUseDocSecondArrow()) or bool(display.GetSecondArrow()):
            raise RuntimeError(f"failed to disable {label} far-side arrow")
        adapter.currentModel.GraphicsRedraw2()
        return
    raise RuntimeError(f"dimension {dimension!r} not found for {label}")


@_telemetry.traced("drawing.entity_dimension", label_param="label")
def _add_entity_dimension(
    adapter: Any,
    view: Any,
    entity0: Any,
    entity1: Any,
    *,
    orientation: str,
    position: tuple[float, float],
    label: str,
    arc_endpoint: Literal["center", "max"] | None = None,
) -> Any:
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, view)):
        raise RuntimeError(f"failed to activate view for {label}")
    draw.ClearSelection2(True)
    selection_manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    for append, raw_entity in ((False, entity0), (True, entity1)):
        selection_data = selection_manager.CreateSelectData()
        selection_data.View = view
        entity = _early_bound(raw_entity, "IEntity")
        if not entity.Select4(append, selection_data):
            raise RuntimeError(f"failed to select {label} entity")
    if orientation == "horizontal":
        display = draw.AddHorizontalDimension2(*position, 0.0)
    elif orientation == "vertical":
        display = draw.AddVerticalDimension2(*position, 0.0)
    else:
        raise ValueError(f"unsupported entity-dimension orientation: {orientation}")
    draw.ClearSelection2(True)
    if display is None:
        raise RuntimeError(f"failed to create {label} dimension")
    if arc_endpoint == "center":
        set_arc_endpoints_to_center(adapter, display, label=label)
    elif arc_endpoint == "max":
        set_arc_endpoints_to_max(adapter, display, label=label)
    elif arc_endpoint is not None:
        raise ValueError(f"unsupported arc endpoint: {arc_endpoint}")
    return display


@_telemetry.traced("drawing.arbor.flank_angle")
def _add_flank_angle(adapter: Any, view: Any, seat: Any, flank: Any) -> Any:
    """Print the east flank's angle off the seat as a reference dimension."""
    display = _early_bound(
        add_edge_dimension(
            adapter,
            view,
            p0=SEAT_ANGLE_PICK,
            p1=FLANK_ANGLE_PICK,
            text_xy=FLANK_ANGLE_XY,
            label="flank angle",
            orientation="angular",
            entity_types=("EDGE", "EDGE"),
            entities=(seat, flank),
        ),
        "IDisplayDimension",
    )
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    expected = radians(FLANK_ANGLE_DEG)
    actual = abs(float(dimension.SystemValue))
    # Measured on the closed side (inside the part) it reads the supplement;
    # flip it to the open side the text stands in.
    if abs(actual - expected) > 1e-5:
        if abs((pi - actual) - expected) > 1e-5 or not display.SupplementaryAngle():
            raise RuntimeError(
                f"flank angle measured {degrees(actual):.4f} deg, "
                f"expected {FLANK_ANGLE_DEG:.4f} deg"
            )
        actual = abs(float(dimension.SystemValue))
        if abs(actual - expected) > 1e-5:
            raise RuntimeError(
                f"flank angle reads {degrees(actual):.4f} deg after flipping, "
                f"expected {FLANK_ANGLE_DEG:.4f} deg"
            )
    set_reference_dimension(adapter, display.GetAnnotation(), label="flank angle")
    display.SetText(4, FLANK_ANGLE_CALLOUT)  # swDimensionTextCalloutBelow
    if str(display.GetText(4) or "") != FLANK_ANGLE_CALLOUT:
        raise RuntimeError("flank angle: parallel-sides option text did not persist")
    return display


@_telemetry.traced("drawing.arbor.plan_hole_centreline")
def _add_plan_hole_centreline(adapter: Any, view: Any) -> None:
    """One black plan-sketch centreline through both plan holes' centres.

    draw_dt_pinion_spring._hole_axis_centerline's recipe: the part-mm ends are
    projected to the sheet, taken into the view sketch's frame, placed direct
    to the database (an inferred end snaps onto the centre marks) and read
    back.
    """
    label = "plan hole centreline"
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, view)):
        raise RuntimeError(f"failed to activate the plan for the {label}")
    draw.ClearSelection2(True)
    sketch = _early_bound(_early_bound(view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for end in PLAN_HOLE_CENTRELINE_MM:
        x, y = model_point_in_view(
            adapter, view, tuple(value / 1000.0 for value in end), label=f"{label} end"
        )
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        segment = manager.CreateCenterLine(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if segment is None:
        raise RuntimeError(f"failed to create the {label}")
    line = _early_bound(segment, "ISketchLine")
    for expected, accessor in zip(
        points, ("GetStartPoint2", "GetEndPoint2"), strict=True
    ):
        placed = _early_bound(adapter._get_attr_or_call(line, accessor), "ISketchPoint")
        actual = [float(adapter._get_attr_or_call(placed, axis)) for axis in "XYZ"]
        drift = max(abs(a - b) for a, b in zip(actual, expected, strict=True))
        if drift > 1e-9:
            raise RuntimeError(
                f"{label} {accessor[3:-6].lower()} point sits "
                f"{drift * 1000.0:.4g} mm from where it was authored"
            )
    segment = _early_bound(segment, "ISketchSegment")
    segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
    if int(segment.Color) != 0:
        raise RuntimeError(f"{label} colour did not persist")
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label=label)


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open arbor-pedestal source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material",
            "Material Specification",
            "Finish",
            "Quantity",
        ),
        required=(
            "Number",
            "Material",
            "Material Specification",
            "Finish",
            "Quantity",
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
            0: "Cylinder-Arbor Pedestal Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "arbor pedestal; ferrous stock or casting; arbor clamp bore",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=SHEET_SCALE)
    top = place_view(adapter, str(SOURCE), "*Top", *TOP_CENTER, scale=SHEET_SCALE)
    right = place_view(adapter, str(SOURCE), "*Right", *RIGHT_CENTER, scale=SHEET_SCALE)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=SHEET_SCALE)
    # None of the orthographic views needs hidden lines: the elevation shows
    # the arbor bore in true circle, the right-side view shows the upright/foot
    # L-profile in solid lines, and the hold-down and apex holes carry native
    # callouts on the plan, so dashed outlines would only add clutter.
    for view in (front, top, right, iso):
        set_hidden_lines_removed(adapter, view)

    # The strap band, hold-down station and lateral locations are owned by
    # reference sketches the part saves blanked (arbor_pedestal_spec
    # REFERENCE_SKETCHES); the hidden-owner curate shows each in the one view
    # that dimensions it.
    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    top_annotations = curate_view_dimensions(
        adapter,
        top,
        keep=TOP_KEEP,
        view_label="top",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    right_annotations = curate_view_dimensions(
        adapter,
        right,
        keep=RIGHT_KEEP,
        view_label="right",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    imported_annotations = [*front_annotations, *top_annotations, *right_annotations]
    set_dimension_callouts(adapter, imported_annotations, DIMENSION_CALLOUTS)
    for view, label in ((front, "front"), (top, "plan"), (right, "right")):
        view.SetDisplayTangentEdges2(0)
        if int(view.GetDisplayTangentEdges2()) != 0:
            raise RuntimeError(f"failed to hide {label}-view tangent edges")
        view.UpdateViewDisplayGeometry()
    _disable_diameter_second_arrow(
        adapter,
        front_annotations,
        dimension="BoreDia",
        label="arbor bore",
    )
    for view, label in ((front, "front"), (top, "plan")):
        if not auto_center_marks(adapter, view, holes=True, size=0.0025):
            raise RuntimeError(f"failed to add ASME center marks to {label} view")

    foot_entity, dome_entity, flank_entity = _front_entities(adapter, front)
    # Under the seat's east half, between the bore lateral's witness at the
    # centreline and the foot-height lane east of the elevation: the leader
    # drops from the seat's right quarter and the roughness text hangs right
    # of the vee, short of the foot height's lower arrow.
    add_surface_finish(
        adapter,
        front,
        symbol_xy=(FRONT_CENTER[0] + 0.017, _front_y(0.0) - 0.011),
        control=surface_finish_by_key(SURFACE_FINISHES, "foot_seat"),
        label="foot seat finish",
        char_height=0.0025,
        entity=foot_entity,
        leader_attach_xy=(FRONT_CENTER[0] + FOOT_WIDTH * _S / 4.0, _front_y(0.0)),
    )
    overall = _add_entity_dimension(
        adapter,
        front,
        foot_entity,
        dome_entity,
        orientation="vertical",
        position=OVERALL_HEIGHT_XY,
        label="overall height",
        arc_endpoint="max",
    )
    set_reference_dimension(
        adapter,
        _early_bound(overall, "IDisplayDimension").GetAnnotation(),
        label="overall height",
    )
    _set_reference_precision(overall, "overall height")
    _show_crown_radius(adapter, front_annotations)
    _add_flank_angle(adapter, front, foot_entity, flank_entity)
    adapter.currentModel.GraphicsRedraw2()
    hold_down_callout = add_native_hole_callout(
        adapter,
        top,
        edge_xy=HOLD_DOWN_EDGE_XY,
        callout_xy=HOLD_DOWN_CALLOUT_XY,
        label="flange hold-down hole",
    )
    _set_hold_down_callout_text(hold_down_callout)
    set_hole_callout_precision(
        hold_down_callout, HOLD_DOWN_PRECISION, label="flange hold-down hole"
    )
    # Apex set-screw tap (#743): the plan sees it end-on at the crown apex.
    # Its callout sits in the band between the crown apex and the plan
    # (SET_SCREW_CALLOUT_XY); the read-back ink proves it there.
    _tap_r = blind_cut_dia_mm(SET_SCREW_HOLE_SPEC) / 2.0 * _S
    tap_callout = add_native_hole_callout(
        adapter,
        top,
        edge_xy=(TOP_CENTER[0] - _tap_r, _top_y(SET_SCREW_Z)),
        callout_xy=SET_SCREW_CALLOUT_XY,
        label="apex set-screw tap",
        process=SET_SCREW_PROCESS,
    )
    _set_tap_callout_text(tap_callout)
    set_hole_callout_precision(
        tap_callout, SET_SCREW_PRECISION, label="apex set-screw tap"
    )
    _prove_set_screw_callout_clear(adapter, tap_callout)
    _add_plan_hole_centreline(adapter, top)
    # Re-assert the display mode now the last annotation has landed: an
    # annotation attached after placement can leave a view's edge set
    # unregenerated, and only a real mode change rebuilds it.
    for view in (front, top, right):
        set_hidden_lines_removed(adapter, view)
    # Verify part-authored decimal places survived import (not overwritten by
    # sheet default).
    assert_imported_precision(adapter, imported_annotations, DRAWING_PRECISION_BY_NAME)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Cylinder-Arbor Pedestal Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        # Strip SolidWorks' auto-inserted "#4-40 Tapped Hole" note; the native
        # hole callout already covers it.
        redundant_note_substrings=("Tapped Hole",),
        expected_redundant_notes=1,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

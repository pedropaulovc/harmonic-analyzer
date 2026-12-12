r"""Create the curated machinist drawing for the magnifying wheel.

A Ø100 steel spider machined from bar: six tapered spokes, a grooved rim, a Ø30 boss with
the Ø.499 drum spigot, a reamed axle bore and two wire-tie holes.  Decimal-inch
sheet (#290); the hub stations and rim keep their millimetre nominals.  The wheel
axis is local +Z, so the FRONT view is the face (rim, spokes, fillets, bore,
ties) and SECTION A-A, cut along the face's horizontal centreline through the
0 and 180 deg spokes (the model's Top plane) and turned a quarter turn to lie
like the lathe holds it, is the hub profile, the rim's Ø, the groove and the
axial widths in solid lines (drawing-guidelines.md rule 9 (show internal
shape in solid lines; a spoked part is cut through a spoke)).  Every size
rides the part's marked dimensions; only the rim's axial width is added on
the sheet.  The rim's Ø and
the spokes' back-face offset come from a hidden reference sketch in A-A's plane,
shown in the part while A-A is cut (_drawing_hidden_sketches).  TIE 2,
radial inside the rim, shows in a broken-out window on the face
(TIE2_WINDOW).  TIE 1's #50 counter-drill, on the drum side out of the face's
sight, prints on removed partial section B-B through TIE 1 at 2:1
(TIE1_SECTION_*).  The bore's and the spigot's matched fits are numbered notes
their own callouts link by "SEE NOTE n" (drawing-guidelines.md rule 7
(notes: few, flagged, never a method)), and the running bore carries the
part-owned roughness its fit needs (drawing-guidelines.md rule 6 (roughness
symbols only where a surface runs, slides or locates)).  A-A's cutting plane
carries the spokes' clocking on the face, and a drawn centreline the groove,
web and rim's shared plane on A-A (drawing-guidelines.md rule 26).

Run with SolidWorks open::

    uv run python cad\scripts\draw_mg_magnifying_wheel.py mg-magnifying-wheel
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

import _config
import _drawing_hidden_sketches
import _telemetry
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
    offset_dimension_text,
    set_dimension_callouts,
    set_reference_dimension,
    set_reference_dimensions,
)
from _drawing_edge_dimensions import add_edge_dimension, assert_dimension_measures
from _drawing_edges import ViewEdges, scan_view_edges
from _drawing_finish import add_surface_finish
from _drawing_leaders import (
    assert_leaders_clear,
    dimension_segments,
    leader_crossings,
    leader_segments,
    section_line_segments,
    set_near_side_diameter,
)
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gear_drawing_entities import visible_circle_edge
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_torus import TorusFace
from _layout_geometry import Box, estimate_text_box
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _printed_tolerance import angular_band_deg
from _paths import CAD_ROOT
from _machinist_review_mode import MachinistReviewMode
from _section_axis import position_section_caption
from _session import run_build
from _surface_finish import surface_finish_by_key
from _transgear_zone_line import (
    CENTER_LINE_STYLE,
    CENTER_LINE_WEIGHT,
    require_placed,
    sheet_to_sketch,
    sketch_lines,
)
import mg_magnifying_wheel_geom as _geom
import mg_magnifying_wheel_spec as _spec
import mg_wheel_group as _group
from _mg_wheel_rim_geometry import RIM_AXIAL, RIM_INNER_DIA, RIM_OUTER_DIA
from mg_magnifying_wheel_geom import (
    HUB_BACK_Z,
    HUB_FRONT_Z,
    HUB_STEP_Z,
    SPOKE_ROOT_WIDTH,
    SPOKE_TIP_WIDTH,
    SPOKE_X0,
    TIE1_CDRILL_DEPTH,
    TIE1_X,
    TIE1_Y,
)
from mg_magnifying_wheel_spec import (
    BORE_DIA,
    BORE_FIT_NOTE,
    DIAMETER_REFERENCE,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    DRAWING_REFERENCE_PRECISION,
    GROOVE_BOTTOM_DIA,
    GROOVE_SEAT_NOTE,
    HUB_DIA,
    HUB_FILLET_PRINTED,
    HUB_FILLET_R,
    REFERENCE_DIMENSIONS,
    RIM_FILLET_PRINTED,
    RIM_FILLET_R,
    SPIGOT_DIA,
    SPIGOT_FIT_NOTE,
    SPOKE_AXIAL,
    SPOKE_PITCH_DEG,
    SURFACE_FINISHES,
    TIE1_CLOCK_DEG,
    TIE1_R,
    TIE2_CLOCK_DEG,
    TIE2_FROM_SPOKE_DEG,
    TIE_HOLE_DIA,
    clock_to_local_deg,
    fillet,
)
from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    dimension_name,
    place_view,
    view_name,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["mg_magnifying_wheel"]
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

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_mg_magnifying_wheel: Z the wheel's axis through the origin, the
# origin on the rim's and spokes' mid-plane, which is the groove's plane; the
# back face at z = HUB_BACK_Z, the boss and its spigot toward -Z; the seed
# spoke on +X).  Every band is the title block's row for the places the
# spec gives its dimension; the two tie drills take the drilled-holes row.
# The bore's "dia" is the spec's analysis band (the reamer's size to the
# largest finished bore), bound for the traveler adapter only: the sheet
# prints the reamer's size and the axle as its gauge.  The spigot is a
# reference size turned to the drum's bore at the clearance note 2 prints.
# The declarations print nothing.
_SELF = "draw_mg_magnifying_wheel"
_G = "mg_magnifying_wheel_geom"
_RG = "_mg_wheel_rim_geometry"
_REQ_PLACES = {
    name: places
    for names in DRAWING_PRECISION.values()
    for name, places in names.items()
}
_UNIT = _geom.UNIT
_HUB_LEN = _geom.HUB_LEN
_SPIGOT_LEN = _geom.SPIGOT_LEN
_BOSS_LEN = round(_HUB_LEN - _SPIGOT_LEN, 6)
_RIM_HALF = RIM_AXIAL / 2.0
_RIM_WIDTH_PLACES = DRAWING_REFERENCE_PRECISION["rim axial width"]
_GROOVE_CENTRE_R = GROOVE_BOTTOM_DIA / 2.0 + _spec.GROOVE_R
_TIE2_LOCAL = math.radians(clock_to_local_deg(TIE2_CLOCK_DEG))
_TIE2_MID_R = (RIM_INNER_DIA + GROOVE_BOTTOM_DIA) / 4.0
_TIE2_MID = (_TIE2_MID_R * math.cos(_TIE2_LOCAL), _TIE2_MID_R * math.sin(_TIE2_LOCAL))
part_metadata(
    model_sources=(
        (_G, "HUB_BACK_Z"),
        (_G, "HUB_STEP_Z"),
        (_G, "HUB_FRONT_Z"),
        (_RG, "RIM_AXIAL"),
    ),
    precision_sources=("DRAWING_PRECISION", "DRAWING_REFERENCE_PRECISION"),
)
requirement(
    "back_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), HUB_BACK_Z),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": HUB_BACK_Z},
            ((_G, "HUB_BACK_Z"),),
        ),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
    },
)
requirement(
    "spigot_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -HUB_FRONT_Z),),
    requirements=("length",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": HUB_FRONT_Z},
            ((_G, "HUB_FRONT_Z"),),
        ),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
        "length": (
            limits(_HUB_LEN, _REQ_PLACES["HubLength"], unit=_UNIT),
            (
                (_G, "HUB_LEN"),
                (_G, "HUB_LEN_PLACES"),
                (_G, "UNIT"),
                "DRAWING_PRECISION",
            ),
        ),
        "length_nominal": (_HUB_LEN, ((_G, "HUB_LEN"),)),
        "length_from": ("back_face", ("DRAWING_DIMENSIONS",)),
    },
    precision={"length": _REQ_PLACES["HubLength"]},
)
requirement(
    "boss_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), -HUB_STEP_Z),),
    requirements=("station",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": HUB_STEP_Z},
            ((_G, "HUB_STEP_Z"),),
        ),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
        "station": (
            limits(_SPIGOT_LEN, _REQ_PLACES["SpigotLength"], unit=_UNIT),
            (
                (_G, "SPIGOT_LEN"),
                (_G, "SPIGOT_LEN_PLACES"),
                (_G, "UNIT"),
                "DRAWING_PRECISION",
            ),
        ),
        "station_nominal": (_SPIGOT_LEN, ((_G, "SPIGOT_LEN"),)),
        "station_from": ("spigot_face", ("DRAWING_DIMENSIONS",)),
    },
    precision={"station": _REQ_PLACES["SpigotLength"]},
)
requirement(
    "rim_back_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), _RIM_HALF),),
    requirements=("plane",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": _RIM_HALF},
            ((_RG, "RIM_AXIAL"),),
        ),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
    },
)
requirement(
    "rim_front_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), _RIM_HALF),),
    requirements=("width",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": -_RIM_HALF},
            ((_RG, "RIM_AXIAL"),),
        ),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
        "width": (
            limits(RIM_AXIAL, _RIM_WIDTH_PLACES, unit=_UNIT),
            ((_RG, "RIM_AXIAL"), (_G, "UNIT"), "DRAWING_REFERENCE_PRECISION"),
        ),
        "width_nominal": (RIM_AXIAL, ((_RG, "RIM_AXIAL"),)),
        "width_from": ("rim_back_face", ("DRAWING_REFERENCE_PRECISION",)),
    },
    precision={"width": _RIM_WIDTH_PLACES},
)
requirement(
    "spokes",
    kind="web",
    faces=(
        PlanarFace((0.0, 0.0, 1.0), SPOKE_AXIAL / 2.0),
        PlanarFace((0.0, 0.0, -1.0), SPOKE_AXIAL / 2.0),
    ),
    requirements=("station", "thickness", "root_width", "tip_width", "pitch_deg"),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": SPOKE_AXIAL / 2.0},
            ((_G, "SPOKE_AXIAL"),),
        ),
        "outward": ([0.0, 0.0, 1.0], ("__frame__",)),
        "station": (
            limits(_spec.SPOKE_FACE_OFFSET, _REQ_PLACES["SpokeFaceOffset"], unit=_UNIT),
            ("SPOKE_FACE_OFFSET", (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "station_nominal": (_spec.SPOKE_FACE_OFFSET, ("SPOKE_FACE_OFFSET",)),
        "station_from": ("rim_back_face", ("DRAWING_DIMENSIONS",)),
        "thickness": (
            limits(SPOKE_AXIAL, _REQ_PLACES["SpokeAxial"], unit=_UNIT),
            ((_G, "SPOKE_AXIAL"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "thickness_nominal": (SPOKE_AXIAL, ((_G, "SPOKE_AXIAL"),)),
        "root_width": (
            limits(SPOKE_ROOT_WIDTH, _REQ_PLACES["SpokeRootWidth"], unit=_UNIT),
            ((_G, "SPOKE_ROOT_WIDTH"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "root_width_nominal": (SPOKE_ROOT_WIDTH, ((_G, "SPOKE_ROOT_WIDTH"),)),
        "tip_width": (
            limits(SPOKE_TIP_WIDTH, _REQ_PLACES["SpokeTipWidth"], unit=_UNIT),
            ((_G, "SPOKE_TIP_WIDTH"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "tip_width_nominal": (SPOKE_TIP_WIDTH, ((_G, "SPOKE_TIP_WIDTH"),)),
        "count": (_geom.SPOKE_COUNT, ((_G, "SPOKE_COUNT"),)),
        "pitch_deg": (SPOKE_PITCH_DEG, ("SPOKE_PITCH_DEG",)),
    },
    precision={
        "station": _REQ_PLACES["SpokeFaceOffset"],
        "thickness": _REQ_PLACES["SpokeAxial"],
        "root_width": _REQ_PLACES["SpokeRootWidth"],
        "tip_width": _REQ_PLACES["SpokeTipWidth"],
        "pitch_deg": _REQ_PLACES["SpokePitch"],
    },
)
requirement(
    "hub_fillets",
    kind="fillet",
    faces=(CylinderFace(2.0 * HUB_FILLET_R),),
    requirements=("radius",),
    fields={
        "radius": (
            limits(HUB_FILLET_R, _REQ_PLACES["HubFilletR"], unit=_UNIT),
            ((_G, "HUB_FILLET_R"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "radius_nominal": (HUB_FILLET_R, ((_G, "HUB_FILLET_R"),)),
        "count": (2 * _geom.SPOKE_COUNT, ((_G, "SPOKE_COUNT"),)),
    },
    precision={"radius": _REQ_PLACES["HubFilletR"]},
)
requirement(
    "rim_fillets",
    kind="fillet",
    faces=(CylinderFace(2.0 * RIM_FILLET_R),),
    requirements=("radius",),
    fields={
        "radius": (
            limits(RIM_FILLET_R, _REQ_PLACES["RimFilletR"], unit=_UNIT),
            ((_G, "RIM_FILLET_R"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "radius_nominal": (RIM_FILLET_R, ((_G, "RIM_FILLET_R"),)),
        "count": (2 * _geom.SPOKE_COUNT, ((_G, "SPOKE_COUNT"),)),
    },
    precision={"radius": _REQ_PLACES["RimFilletR"]},
)
requirement(
    "rim",
    kind="outside_cylinder",
    faces=(CylinderFace(RIM_OUTER_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, -_RIM_HALF], ((_RG, "RIM_AXIAL"),)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            limits(RIM_OUTER_DIA, _REQ_PLACES["RimOuterDiaDim"], unit=_UNIT),
            ((_RG, "RIM_OUTER_DIA"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "nominal_dia": (RIM_OUTER_DIA, ((_RG, "RIM_OUTER_DIA"),)),
        "length_nominal": (RIM_AXIAL, ((_RG, "RIM_AXIAL"),)),
    },
    precision={"dia": _REQ_PLACES["RimOuterDiaDim"]},
)
requirement(
    "rim_bore",
    kind="bore",
    faces=(CylinderFace(RIM_INNER_DIA),),
    requirements=("dia",),
    fields={
        "dia": (
            limits(RIM_INNER_DIA, _REQ_PLACES["RimInnerDiaDim"], unit=_UNIT),
            ((_RG, "RIM_INNER_DIA"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "nominal_dia": (RIM_INNER_DIA, ((_RG, "RIM_INNER_DIA"),)),
    },
    precision={"dia": _REQ_PLACES["RimInnerDiaDim"]},
)
requirement(
    "groove",
    kind="groove",
    faces=(TorusFace(_GROOVE_CENTRE_R, _spec.GROOVE_R),),
    requirements=("bottom_dia", "radius", "station"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "bottom_dia": (
            limits(GROOVE_BOTTOM_DIA, _REQ_PLACES["GrooveBottomDia"], unit=_UNIT),
            ((_RG, "GROOVE_BOTTOM_DIA"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "bottom_dia_nominal": (GROOVE_BOTTOM_DIA, ((_RG, "GROOVE_BOTTOM_DIA"),)),
        "radius": (
            limits(_spec.GROOVE_R, _REQ_PLACES["GrooveR"], unit=_UNIT),
            ((_RG, "GROOVE_R"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "radius_nominal": (_spec.GROOVE_R, ((_RG, "GROOVE_R"),)),
        # The groove's plane from the rim's back face (GrooveFaceOffset, .16;
        # HubFrontZ prints as reference (.61) to avoid a closed axial loop).
        "station": (
            limits(_spec.GROOVE_FACE_OFFSET, _REQ_PLACES["GrooveFaceOffset"], unit=_UNIT),
            ("GROOVE_FACE_OFFSET", (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "station_nominal": (_spec.GROOVE_FACE_OFFSET, ("GROOVE_FACE_OFFSET",)),
        "station_from": ("rim_back_face", ("DRAWING_DIMENSIONS",)),
        "mate": (_spec.WIRE_NUMBER, ("WIRE_NUMBER", "DRAWING_NOTES")),
    },
    precision={
        "bottom_dia": _REQ_PLACES["GrooveBottomDia"],
        "radius": _REQ_PLACES["GrooveR"],
        "station": _REQ_PLACES["GrooveFaceOffset"],
    },
)
requirement(
    "boss",
    kind="outside_cylinder",
    faces=(CylinderFace(HUB_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, HUB_STEP_Z], ((_G, "HUB_STEP_Z"),)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            limits(HUB_DIA, _REQ_PLACES["HubDia"], unit=_UNIT),
            ((_G, "HUB_DIA"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "nominal_dia": (HUB_DIA, ((_G, "HUB_DIA"),)),
        "length_nominal": (_BOSS_LEN, ((_G, "HUB_LEN"), (_G, "SPIGOT_LEN"))),
    },
    precision={"dia": _REQ_PLACES["HubDia"]},
)
requirement(
    "spigot",
    kind="outside_cylinder",
    faces=(CylinderFace(SPIGOT_DIA),),
    requirements=("diametral_clearance", "root_radius_max"),
    fields={
        "at": ([0.0, 0.0, HUB_FRONT_Z], ((_G, "HUB_FRONT_Z"),)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia_ref": (SPIGOT_DIA, ((_G, "SPIGOT_DIA"), "REFERENCE_DIMENSIONS")),
        "diametral_clearance": (
            list(_geom.DRUM_BOND_CLEARANCE),
            ((_G, "DRUM_BOND_CLEARANCE"), "DRAWING_NOTES"),
        ),
        "root_radius_max": (
            _geom.SPIGOT_ROOT_R_MAX,
            ((_G, "SPIGOT_ROOT_R_MAX"), "SPIGOT_ROOT_SUFFIX"),
        ),
        "length_nominal": (_SPIGOT_LEN, ((_G, "SPIGOT_LEN"),)),
        "mate": (_spec.DRUM_NUMBER, ("DRUM_NUMBER", "DRAWING_NOTES")),
    },
    precision={"dia_ref": _REQ_PLACES["SpigotDia"]},
)
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(BORE_DIA),),
    requirements=("dia", "process", "finish_ra"),
    fields={
        "at": ([0.0, 0.0, HUB_BACK_Z], ((_G, "HUB_BACK_Z"),)),
        "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
        "dia": (
            [BORE_DIA, _group.WHEEL_BORE_MAX],
            ((_G, "BORE_DIA"), ("mg_wheel_group", "WHEEL_BORE_MAX")),
        ),
        "nominal_dia": (BORE_DIA, ((_G, "BORE_DIA"),)),
        # REAM THRU prints in the bore's callout, the Ra on its symbol.
        "thru": (True, ((_SELF, "BORE_CALLOUT"),)),
        "process": ("ream", ((_SELF, "BORE_CALLOUT"),)),
        "finish_ra": (_spec.SURFACE_FINISHES[0].roughness_um, ("SURFACE_FINISHES",)),
        "mate": (_spec.AXLE_NUMBER, ("AXLE_NUMBER", "DRAWING_NOTES")),
    },
    precision={"dia": _REQ_PLACES["BoreDiaDim"]},
)
requirement(
    "tie1",
    kind="hole",
    faces=(CylinderFace(TIE_HOLE_DIA, contains_z_mm=HUB_BACK_Z - 0.5),),
    requirements=("dia", "station_x", "station_y"),
    fields={
        "at": (
            [TIE1_X, TIE1_Y, HUB_STEP_Z],
            ((_G, "TIE1_X"), (_G, "TIE1_Y"), (_G, "HUB_STEP_Z")),
        ),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            drilled_limits(TIE_HOLE_DIA, _REQ_PLACES["Tie1HoleDia"], unit=_UNIT),
            ((_G, "TIE_HOLE_DIA"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "nominal_dia": (TIE_HOLE_DIA, ((_G, "TIE_HOLE_DIA"),)),
        "thru": (True, ((_SELF, "TIE1_CALLOUT"),)),
        "process": ("drill", ((_SELF, "TIE1_CALLOUT"),)),
        "station_x": (
            limits(TIE1_X, _REQ_PLACES["Tie1X"], unit=_UNIT),
            ((_G, "TIE1_X"), (_G, "TIE1_PLACES"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "station_x_nominal": (TIE1_X, ((_G, "TIE1_X"),)),
        "station_x_from": ("bore", ("DRAWING_DIMENSIONS",)),
        "station_x_axis": ("x", ("DRAWING_DIMENSIONS",)),
        "station_y": (
            limits(TIE1_Y, _REQ_PLACES["Tie1Y"], unit=_UNIT),
            ((_G, "TIE1_Y"), (_G, "TIE1_PLACES"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "station_y_nominal": (TIE1_Y, ((_G, "TIE1_Y"),)),
        "station_y_from": ("bore", ("DRAWING_DIMENSIONS",)),
        "station_y_axis": ("y", ("DRAWING_DIMENSIONS",)),
    },
    precision={
        "dia": _REQ_PLACES["Tie1HoleDia"],
        "station_x": _REQ_PLACES["Tie1X"],
        "station_y": _REQ_PLACES["Tie1Y"],
    },
)
requirement(
    "tie1_counter_drill",
    kind="hole",
    faces=(CylinderFace(_geom.TIE1_CDRILL_DIA),),
    requirements=("dia", "depth"),
    fields={
        "at": (
            [TIE1_X, TIE1_Y, HUB_STEP_Z],
            ((_G, "TIE1_X"), (_G, "TIE1_Y"), (_G, "HUB_STEP_Z")),
        ),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            drilled_limits(
                _geom.TIE1_CDRILL_DIA, _REQ_PLACES["Tie1CdrillDia"], unit=_UNIT
            ),
            ((_G, "TIE1_CDRILL_DIA"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "nominal_dia": (_geom.TIE1_CDRILL_DIA, ((_G, "TIE1_CDRILL_DIA"),)),
        "depth": (
            limits(TIE1_CDRILL_DEPTH, _REQ_PLACES["Tie1CdrillDepth"], unit=_UNIT),
            (
                (_G, "TIE1_CDRILL_DEPTH"),
                (_G, "TIE1_CDRILL_DEPTH_PLACES"),
                (_G, "UNIT"),
                "DRAWING_PRECISION",
            ),
        ),
        "depth_nominal": (TIE1_CDRILL_DEPTH, ((_G, "TIE1_CDRILL_DEPTH"),)),
        "process": ("drill", ((_SELF, "TIE1_SECTION_SUFFIX"),)),
    },
    precision={
        "dia": _REQ_PLACES["Tie1CdrillDia"],
        "depth": _REQ_PLACES["Tie1CdrillDepth"],
    },
)
# TIE 2 runs radially, square to no model axis: a kind the traveler adapter
# binds by its bands alone.
requirement(
    "tie2",
    kind="radial_hole",
    faces=(
        CylinderFace(
            TIE_HOLE_DIA, contains_x_mm=_TIE2_MID[0], contains_y_mm=_TIE2_MID[1]
        ),
    ),
    requirements=("dia", "from_spoke_deg"),
    fields={
        "dia": (
            drilled_limits(TIE_HOLE_DIA, _REQ_PLACES["Tie2HoleDia"], unit=_UNIT),
            ((_G, "TIE_HOLE_DIA"), (_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "nominal_dia": (TIE_HOLE_DIA, ((_G, "TIE_HOLE_DIA"),)),
        "thru": (True, ((_SELF, "TIE2_CALLOUT"),)),
        "process": ("drill", ((_SELF, "TIE2_CALLOUT"),)),
        "from_spoke_deg": (TIE2_FROM_SPOKE_DEG, ("TIE2_FROM_SPOKE_DEG",)),
        "from_spoke_tol_deg": (
            angular_band_deg(unit=_UNIT),
            ((_G, "UNIT"), "DRAWING_PRECISION"),
        ),
        "clock_local_deg": (
            clock_to_local_deg(TIE2_CLOCK_DEG),
            ((_G, "TIE2_CLOCK_DEG"), (_G, "clock_to_local_deg")),
        ),
    },
    precision={
        "dia": _REQ_PLACES["Tie2HoleDia"],
        "from_spoke_deg": _REQ_PLACES["Tie2Clock"],
    },
)

SHEET_SCALE = (1.0, 1.0)
# Face view sits left so section A-A's rim diameters clear the face's right
# callouts while TIE 1's Y and the bore block still clear the left border.
FRONT_CENTER = (0.100, 0.150)
# Section A-A sits unaligned, 15 mm above the face axis, leaving room for its
# tall SECTION A-A caption between the hub axial rows and the title block.
SECTION_CENTER = (0.255, 0.165)
# Isometric sits ISO_CLEAR right of section Ø texts and above the spigot
# length callout row.
ISO_CENTER = (0.372, 0.200)
ISO_CLEAR = 0.005

_RIM_R = RIM_OUTER_DIA * SHEET_SCALE[0] / 2000.0
# HubFrontZ's extension line terminates on the lower groove bottom inside the
# notch so the .61 visibly locates the groove rather than a rim face.
_GROOVE_BOTTOM_R = GROOVE_BOTTOM_DIA * SHEET_SCALE[0] / 2000.0
# Cutting line spans the face view along the horizontal centreline (through
# bore and 0/180 deg spokes), extending past the OD clear of tip-width lines.
SECTION_LINE_OVERRUN = 0.008
SECTION_LINE_LANDING = (0.0, _RIM_R + SECTION_LINE_OVERRUN + 0.005)
SECTION_CAPTION_XY = (SECTION_CENTER[0], 0.088)
# Rotation label centred under the caption (top-left anchored, ~2.6 mm/char).
ROTATION_NOTE_TOP = SECTION_CAPTION_XY[1] - 0.009
ROTATION_NOTE_CHAR = 0.0026
_SECTION_PLACEMENT_TOL = 1e-5

# TIE 1's #50 counter-drill from the drum face (owner ruling #2406) is hidden
# on the face view, so its Ø and depth print associatively on removed partial
# section B-B (parallel to A-A, 2:1 unturned, drum face up; rule 26). The
# cutting line runs left-to-right along TIE 1's row from outside the spigot
# into the 300-360 window so SolidWorks points its arrows downward, away from
# A-A. Placed at y=99 mm under the isometric, clearing both iso and title block.
TIE1_SECTION_SCALE = (2, 1)
TIE1_SECTION_CENTER = (0.380, 0.099)
_BOSS_EDGE_X = math.sqrt((HUB_DIA / 2.0) ** 2 - TIE1_Y**2)
TIE1_SECTION_LINE_MM = (
    (math.sqrt((SPIGOT_DIA / 2.0) ** 2 - TIE1_Y**2) + 0.5, TIE1_Y),
    (22.0, TIE1_Y),
)
# The slab B-B shows: the line's bore-side end to the boss's O.D., the boss's
# back face to its front (drum) face (model mm, x and z at y = TIE1_Y).
_TIE1_SLAB_MM = tuple(
    (x, TIE1_Y, z)
    for x in (TIE1_SECTION_LINE_MM[0][0], _BOSS_EDGE_X)
    for z in (HUB_STEP_Z, HUB_BACK_Z)
)
# Text points (model mm): Ø 6.8 mm above the drum face (clears both the depth
# arrow beside it and its own extension lines); depth 3 mm past the boss O.D.,
# midway down the counter-drill.
TIE1_SECTION_TEXT_MM = {
    "Tie1CdrillDia": (TIE1_X, TIE1_Y, HUB_STEP_Z - 6.8),
    "Tie1CdrillDepth": (
        _BOSS_EDGE_X + 3.0,
        TIE1_Y,
        HUB_STEP_Z + TIE1_CDRILL_DEPTH / 2.0,
    ),
}
TIE1_SECTION_SUFFIX = (
    " #50 DRILL <HOLE-DEPTH> "
    + f"({TIE1_CDRILL_DEPTH / 25.4:.2f})".replace("(0.", "(.")
)
TIE1_SECTION_CENTRELINE = {
    "tie 1 axis": (
        (TIE1_X, TIE1_Y, HUB_STEP_Z - 1.0),
        (TIE1_X, TIE1_Y, HUB_BACK_Z + 1.0),
    )
}
# Caption top sits this far below the lowest of the slab and the Ø line.
_TIE1_CAPTION_GAP = 0.004
_TIE1_DIA_BLOCK_BELOW = 0.00175

DRAWING_PRECISION_BY_NAME = {
    name: digits
    for names in DRAWING_PRECISION.values()
    for name, digits in names.items()
}

# Face view (1:1 XY, sheet x = model x). Every text and finish symbol sits
# outside the rim silhouette (rule 14), with no crossing leaders. The bore Ø
# uses a single near-side arrow, rim Øs print on A-A (rule 11), and all face
# leaders clear A-A's horizontal cutting line (y = 0, arrows pointing up).
# Dimension position is text-block mid-height above the leader shoulder
# (2.8 mm for one line, 5.6 mm for two).
_TEXT_LINE = 0.0056
# A leadered Ø callout's shoulder starts this far (mm) left of its point, and
# its stacked tolerance tops out this far over it.
_CALLOUT_SHOULDER_LEFT = 15.3
_CALLOUT_ABOVE = 6.3


def _face(x_mm: float, y_mm: float) -> tuple[float, float]:
    """A model XY point (mm) on the sheet (m)."""
    return (
        FRONT_CENTER[0] + x_mm * SHEET_SCALE[0] / 1000.0,
        FRONT_CENTER[1] + y_mm * SHEET_SCALE[0] / 1000.0,
    )


def _polar(origin_mm: tuple[float, float], bearing_deg: float, reach_mm: float):
    """The model point ``reach_mm`` from ``origin_mm`` along ``bearing_deg``."""
    bearing = math.radians(bearing_deg)
    return (
        origin_mm[0] + reach_mm * math.cos(bearing),
        origin_mm[1] + reach_mm * math.sin(bearing),
    )


def _over(attach_mm: tuple[float, float], lines: int) -> tuple[float, float]:
    """The text point whose ``lines``-line block stands on ``attach_mm``."""
    x, y = _face(*attach_mm)
    return (x, y + lines * _TEXT_LINE / 2.0)


def _printed_fillet(
    circle_r: float, fillet_r: float, outside: bool, printed: tuple[int, int]
) -> tuple[tuple[float, float], tuple[float, float]]:
    """The centre (model mm) of the fillet whose R the face view prints (the
    builder's first pick, mg_magnifying_wheel_spec.HUB_FILLET_PRINTED), and its
    arc's two end bearings (deg) from that centre."""
    seed = fillet(circle_r, fillet_r, outside)
    spoke, side = printed
    turn = math.radians(spoke * SPOKE_PITCH_DEG)

    def place(point: tuple[float, float]) -> tuple[float, float]:
        x, y = point[0], side * point[1]
        return (
            x * math.cos(turn) - y * math.sin(turn),
            x * math.sin(turn) + y * math.cos(turn),
        )

    centre = place(seed["centre"])
    ends = tuple(
        math.degrees(math.atan2(end[1] - centre[1], end[0] - centre[0]))
        for end in (place(seed["on_side"]), place(seed["on_circle"]))
    )
    return centre, ends


_HUB_FILLET = _printed_fillet(HUB_DIA / 2.0, HUB_FILLET_R, True, HUB_FILLET_PRINTED)
_RIM_FILLET = _printed_fillet(
    RIM_INNER_DIA / 2.0, RIM_FILLET_R, False, RIM_FILLET_PRINTED
)
_TIE1 = _polar((0.0, 0.0), clock_to_local_deg(TIE1_CLOCK_DEG), TIE1_R)
# TIE 2's clock is the driven angle from the 180 deg spoke centreline (on A-A)
# to the radial hole axis (223 deg), vertex on the bore axis (rule 10). Text
# sits _TIE2_CLOCK_TEXT_R out on the bisector, clear of the rim and TIE 1's Y.
_TIE2_OUTWARD = clock_to_local_deg(TIE2_CLOCK_DEG) % 360.0
_TIE2_CLOCK_SECTOR = (_TIE2_OUTWARD - TIE2_FROM_SPOKE_DEG, _TIE2_OUTWARD)
_TIE2_CLOCK_TEXT_R = 64.0
# Broken-out section cuts the rim at the wheel mid-plane so TIE 2's Ø and
# clock land on cut walls rather than hidden lines (rule 9). Window (s, t) mm
# runs along the hole axis past the OD and stays narrow so clock legs stay off hatch.
_TIE2_ALONG = (
    math.cos(math.radians(_TIE2_OUTWARD)),
    math.sin(math.radians(_TIE2_OUTWARD)),
)
_TIE2_ACROSS = (-_TIE2_ALONG[1], _TIE2_ALONG[0])
TIE2_WINDOW = (
    (43.4, 0.0),
    (44.2, -0.95),
    (47.0, -1.0),
    (50.2, -0.9),
    (51.0, 0.0),
    (50.2, 1.9),
    (47.0, 2.1),
    (44.2, 1.9),
)
# The face view looks at the hub's back face, the part's nearest, so the
# window's depth reaches the mid-plane from it; measured from the rim's own
# face instead it stops HUB_BACK_Z - RIM_AXIAL / 2 short, well inside TIE 2.
_TIE2_WINDOW_DEPTH = HUB_BACK_Z


def tie2_window_point(s: float, t: float) -> tuple[float, float]:
    """Model (x, y) mm of the TIE 2 window point (s, t)."""
    return (
        s * _TIE2_ALONG[0] + t * _TIE2_ACROSS[0],
        s * _TIE2_ALONG[1] + t * _TIE2_ACROSS[1],
    )


# Radius text centre's offset from its leader's shoulder end (mm): half the
# two-line block ("R.12" over "12X") plus the leader's run-in.  SolidWorks
# underlines the block and runs the leader from the underline's end nearer
# the arc's centre, along the ray from that centre: each text therefore
# stands on the far side of its shoulder end from its arc's centre (a text
# between the two takes the leader from its other end: 2026-12-02, the rim
# R's text left of a shoulder right of its centre put the arrow 35 deg off
# the arc), and each shoulder end sits on a ray intersecting its fillet arc.
_RADIUS_TEXT_PAST_SHOULDER = 7.0


def _out_to(
    centre: tuple[float, float], bearing_deg: float, radius: float
) -> tuple[float, float]:
    """Where the ray from ``centre`` along ``bearing_deg`` reaches ``radius``
    from the wheel's axis (model mm)."""
    bearing = math.radians(bearing_deg)
    along = centre[0] * math.cos(bearing) + centre[1] * math.sin(bearing)
    reach = -along + math.sqrt(along**2 - centre[0] ** 2 - centre[1] ** 2 + radius**2)
    return _polar(centre, bearing_deg, reach)


# Both fillet R callouts sit above A-A with outside arrows from the material
# side (an inside arrow from the opposite side lands on the undrawn near side
# of the fillet circle). Hub fillet leader exits right at 10 deg above the
# spoke widths to a shoulder right of the wheel; rim fillet leader exits
# parallel to the 60 deg spoke pitch line (6.7 mm right of it) to a shoulder
# above the wheel.
_HUB_FILLET_LEADER = 10.0
_HUB_FILLET_SHOULDER = _out_to(
    _HUB_FILLET[0], _HUB_FILLET_LEADER, RIM_OUTER_DIA / 2.0 + 6.0
)
_RIM_FILLET_LEADER = 60.0
_RIM_FILLET_SHOULDER = _out_to(
    _RIM_FILLET[0], _RIM_FILLET_LEADER, RIM_OUTER_DIA / 2.0 + 8.0
)
# Mates named by drawing number on tight bands and tie holes (rule 4).
AXLE_NUMBER = str(_config.parts("mg-wheel-axle")["number"])
DRUM_NUMBER = str(_config.parts("mg-wheel-drum")["number"])
WIRE_NUMBER = str(_config.parts("sh-vn-music-wire")["number"])
# Plain tie-hole callouts (rule 26, at most two lines under process per rule 7).
# TIE 1's #50 counter-drill from the drum face is defined once on section B-B
# (linked via B-B's cutting line) so the front view does not defer a depth.
TIE1_CALLOUT = "#60 DRILL THRU\nWIRE TIE HOLE"
TIE2_CALLOUT = "DRILL THRU\nRADIAL WIRE TIE HOLE\nFROM GROOVE BOTTOM"
# Each side of a centred tie block past the DRILL THRU line's half-width
# (capitals about 2.6 mm a character; each text token prints one glyph), mm.
_TIE_BLOCK_WIDEN = (
    (
        max(
            len(line.replace("<MOD-DIAM>", "Ø").replace("<HOLE-DEPTH>", "v"))
            for line in TIE1_CALLOUT.splitlines()
        )
        - len("DRILL THRU")
    )
    * 2.6
    / 2.0
)


# The bore's matched fit is note BORE_FIT_NOTE (mg_magnifying_wheel_spec):
# its callout keeps the process and the link, so the block stays narrow left
# of the wheel.
BORE_CALLOUT = f"REAM THRU\nSEE NOTE {BORE_FIT_NOTE}"
# Bore block sits left of the wheel on a shoulder 38 mm above the axis, over
# the bore finish symbol, so the leader exits on a 145 deg ray through the
# 120-180 window (widest line sets width at ~2.45 mm/char).
_BORE_SHOULDER_Y = 38.0
_BORE_LEADER_BEARING = 145.0
_BORE_BLOCK_HALF = max(len(line) for line in BORE_CALLOUT.splitlines()) * 2.45 / 2.0
_BORE_BLOCK_X = (
    _BORE_SHOULDER_Y / math.tan(math.radians(_BORE_LEADER_BEARING)) - _BORE_BLOCK_HALF
)
FRONT_KEEP = {
    # Near-side, one arrow: the bore up-left through the 120-180 window to
    # its block's shoulder (stacked Ø plus its callout lines).
    "BoreDiaDim": _over(
        (_BORE_BLOCK_X, _BORE_SHOULDER_Y), 2 + len(BORE_CALLOUT.splitlines())
    ),
    # Each fillet R on its own fillet, its text right of its shoulder end
    # (_HUB_FILLET_SHOULDER right of the wheel, _RIM_FILLET_SHOULDER above
    # it): both arcs' centres lie left of their shoulders.
    "HubFilletR": _over(
        (_HUB_FILLET_SHOULDER[0] + _RADIUS_TEXT_PAST_SHOULDER, _HUB_FILLET_SHOULDER[1]),
        2,
    ),
    "RimFilletR": _over(
        (_RIM_FILLET_SHOULDER[0] + _RADIUS_TEXT_PAST_SHOULDER, _RIM_FILLET_SHOULDER[1]),
        2,
    ),
    # The spoke pattern's 6X 60° between the 60 and 120 deg spokes'
    # centrelines, above the wheel: the one-line value centres half a text
    # line under 30 mm past the OD.
    "SpokePitch": _face(0.0, RIM_OUTER_DIA / 2.0 + 30.0 - _TEXT_LINE * 500.0),
    # Each spoke width's line beside its own end: the root's inside the hub
    # fillets' feet, its text off on a leader (SPOKE_ROOT_TEXT_XY); the
    # tip's outside the rim, its text below the line beside the OD, so
    # neither's extension lines reach the other's line.
    "SpokeRootWidth": _face(SPOKE_X0 + 4.5, 0.0),
    "SpokeTipWidth": _over((RIM_OUTER_DIA / 2.0 + 3.0, -22.0), 2),
    # TIE 1 coordinates from bore centre: Y left of the rim below the A-A arrow
    # (5.6 mm span), X below the wheel between TIE 2's block and the bore line.
    "Tie1Y": _face(-(RIM_OUTER_DIA / 2.0 + 26.0), _TIE1[1] - 5.4),
    "Tie1X": _face(-9.0, -RIM_OUTER_DIA / 2.0 - 16.0),
    # Tie Ø callouts hang outside the rim (shoulder 7.3 mm under point). TIE 1
    # sits below the OD, shoulder 20 mm right of bore centre (widened for "#60
    # DRILL THRU") so the leader exits down-right away from Tie1X and clear of A-A.
    "Tie1HoleDia": _face(
        20.0 + _CALLOUT_SHOULDER_LEFT + _TIE_BLOCK_WIDEN,
        -RIM_OUTER_DIA / 2.0
        - 3.2
        - _CALLOUT_ABOVE
        - _TEXT_LINE * 1000.0 * len(TIE1_CALLOUT.splitlines()) / 2.0,
    ),
    "Tie2Clock": _face(
        *_polar((0.0, 0.0), sum(_TIE2_CLOCK_SECTOR) / 2.0, _TIE2_CLOCK_TEXT_R)
    ),
    # TIE 2's Ø is a linear width across the radial hole: place the block
    # 23.6 mm off the axis away from the clock (81.5 mm out) so it clears both
    # extension lines, Tie1X, and the notes below.
    "Tie2HoleDia": _face(
        *_polar(_polar((0.0, 0.0), _TIE2_OUTWARD, 81.5), _TIE2_OUTWARD + 90.0, 23.6)
    ),
}
# Spoke root text hangs on an OffsetText leader down-right across the 300-360
# window to the left end of the callout line, below SpokeTipWidth and outside
# the OD between TIE 1's block and A-A.
_ROOT_CALLOUT = "6X ROOT"
SPOKE_ROOT_TEXT_XY = _face(
    RIM_OUTER_DIA / 2.0 + 3.0 + len(_ROOT_CALLOUT) * 2.45 / 2.0,
    -36.0 + _TEXT_LINE * 1000.0,
)
# Near-side leaders: no segment of these comes nearer the axis than half the
# circle's radius, and each ends on its own circle (sheet metres; a reading
# outside the band means the ink is not in sheet space).
NEAR_SIDE_DIAMETERS = {
    "BoreDiaDim": BORE_DIA,
}
# TIE 1's Ø takes one arrow on the rim nearest its block, down-right of the
# hole, and no line through the centre.  Every face leader near A-A's line
# is proven off it, each landing on its own feature's radius from the axis.
TIE1_NEAR_SIDE = "Tie1HoleDia"
_BORE_LANDING = (0.8 * BORE_DIA / 2000.0, 1.2 * BORE_DIA / 2000.0)
FACE_LEADER_LANDINGS = {
    "BoreDiaDim": _BORE_LANDING,
    "BoreFinish": _BORE_LANDING,
    TIE1_NEAR_SIDE: (
        (TIE1_R - TIE_HOLE_DIA) / 1000.0,
        (TIE1_R + TIE_HOLE_DIA) / 1000.0,
    ),
    "SectionLine": SECTION_LINE_LANDING,
}
# The template centre-marks each hole as the view is placed, so an explicit
# AutoInsertCenterMarks2 would print a second, identical mark.  Each mark
# keeps its cross only: extended lines run along the axes through the bore's
# Ø text and every window's dimension.  The face view is 1:1, so the mark's
# model-length arm is its sheet length.
CENTRE_MARK_ARM = 0.0025
_CENTER_MARK_ANNOTATION = 13  # swAnnotationType_e.swCenterMarkSym
_MARK_ON_HOLE = 0.0005
# Section A-A looks along +Y; _orient_section turns it so sheet right =
# model -Z (pen/spigot side) and model +X (seed spoke) is up, centring the
# section on the part's axial extent.
_SIDE_MID_Z = (HUB_BACK_Z + HUB_FRONT_Z) / 2.0


def _section_x(z_mm: float) -> float:
    """The section's sheet x (m) of the model plane at ``z_mm``."""
    return SECTION_CENTER[0] + (_SIDE_MID_Z - z_mm) * SHEET_SCALE[0] / 1000.0


# A dimension text's width per character.
_TEXT_CHAR = 0.00245
# Text kept this far off any extension line it does not own, past the half
# text height inside which the audit gates a crossing (DIM_CROSSING_TEXT_HEIGHTS).
_TEXT_OFF_LINE = 0.004


def _beside(face_x: float, side: int, chars: int, y: float) -> tuple[float, float]:
    """A ``chars``-wide text centred ``side`` (-1 left, +1 right) of ``face_x``."""
    return (face_x + side * (_TEXT_OFF_LINE + chars * _TEXT_CHAR / 2.0), y)


# Section text points: text inside extension lines breaks the dimension line;
# text outside hangs off the line end. A one-line point sits _ONE_LINE_UP
# above its line, a stacked tolerance _STACK_UP above.
_ONE_LINE_UP = 0.0028
_STACK_UP = 0.0045
# Measured text half-widths: the boss Ø's value, centred on its line, and
# the groove bottom's block ("PEN-WIRE SEAT").
_HUB_DIA_TEXT_HALF = 0.0098
_GROOVE_BLOCK_HALF = 0.0165
# Diameters stack outward left of A-A (smallest nearest) so no extension
# lines cross and none enter the isometric (rule 11). Boss Ø, rim bore Ø, and
# rim OD break their own lines between witnesses (keeping rim OD attached to
# A-A rather than floating near the front view); groove bottom Ø sits between
# hub and rim bore.
_HUB_DIA_X = _section_x(HUB_BACK_Z) - _TEXT_OFF_LINE - _HUB_DIA_TEXT_HALF
_RIM_BORE_DIA_X = _HUB_DIA_X - _HUB_DIA_TEXT_HALF - _TEXT_OFF_LINE
_GROOVE_DIA_X = _RIM_BORE_DIA_X - _TEXT_OFF_LINE - _GROOVE_BLOCK_HALF
_RIM_OD_DIA_X = _GROOVE_DIA_X - _GROOVE_BLOCK_HALF - _TEXT_OFF_LINE
# Keep dimension lines off the hatched 0/180 deg spokes (owner review
# 2026-11-07). Above the rim, four rows stack left of the rim back face,
# smallest span nearest: spoke face offset (.08), spoke thickness (.16),
# groove-centre offset from rim back face (.16, #3538), and rim width (.31),
# with spoke witnesses anchored at the rim bore.
_SPOKE_FACE_ROW = SECTION_CENTER[1] + _RIM_R + 0.006
_SPOKE_ROW = _SPOKE_FACE_ROW + 0.0055
_GROOVE_FACE_ROW = _SPOKE_ROW + 0.0055
_RIM_WIDTH_ROW = _GROOVE_FACE_ROW + 0.0055
SPOKE_FACE_TEXT_XY = _beside(
    _section_x(RIM_AXIAL / 2.0), -1, 3, _SPOKE_FACE_ROW + _ONE_LINE_UP
)
GROOVE_FACE_TEXT_XY = _beside(
    _section_x(RIM_AXIAL / 2.0), -1, 3, _GROOVE_FACE_ROW + _ONE_LINE_UP
)
# The spigot Ø's dimension line, 7.2 mm past the spigot end.
_SPIGOT_DIM_X = _section_x(HUB_FRONT_Z) + 0.0072
# Three hub axial rows below the rim, all from the faced spigot end (rule 11)
# with text outside each span: spigot length (.354, keeps drum recessed),
# shared web/groove centre plane (.61, witness on WEB_CENTRELINES), and
# overall (.772 ±.004, axle locknut stack) above the A-A caption. Spigot and
# overall carry CALLOUTS_ABOVE (lifting the text centre by _ABOVE_UP); both
# right-hand dims force arrows inside so tails clear adjacent witnesses.
_ABOVE_UP = _TEXT_LINE / 2.0
_HUB_ROWS = tuple(
    SECTION_CENTER[1] - _RIM_R - drop for drop in (0.0050, 0.0184, 0.0238)
)
# The spigot length's three places keep the drum under the spigot face
# (mg_magnifying_wheel_geom.DRUM_RECESS): its callout names the drum.
SPIGOT_LENGTH_CALLOUT = f"DRUM {DRUM_NUMBER} NOT PROUD"
# The overall sets the axle's locknut stack (mg_wheel_group): the callout
# names the stack and the axle by number on one short line, so its dimension
# line stops short of TIE 1's block.
HUB_LENGTH_CALLOUT = f"{AXLE_NUMBER} LOCKNUT STACK"
# The groove's two three-place sizes seat the pen wire (mg_magnifying_wheel_spec
# GROOVE_WIDTH_MIN, GROOVE_DEPTH_MIN): both link the one numbered note that
# names it (drawing-guidelines.md rule 4: a mate serving several features
# is named once, in one flagged note linked to the features).
GROOVE_CALLOUT = f"SEE NOTE {GROOVE_SEAT_NOTE}"
# .61 is the groove's axial location from the spigot face to the shared
# groove/rim/spoke mid-plane. One continuous centreline (WEB_CENTRELINES)
# spans both grooves to the .61 extension line, so GrooveR carries only its
# note link (rule 26: locate with a dimension, not prose).
# ".61" is centred this many chars (+ margin) right of the spigot face.
_PLANE_VALUE_CHARS = 3
# Capitals print wider than _TEXT_CHAR (about 2.6 mm a character), so a
# callout's span is estimated two characters wide.
_CALLOUT_MARGIN_CHARS = 2
# The drum callout is the one long all-capitals line, about 3.02 mm a
# character: its span is estimated at that pitch so it clears the spigot
# face's shared extension line.
_DRUM_CALLOUT_CHAR = 0.00302
# Keep SpokePitch arrows inside so the 60 deg arrow tail clears rim OD text.
ARROWS_INSIDE = ("SpigotLength", "HubFrontZ", "SpokePitch")
_DIM_ARROWS_INSIDE = 0  # swDimensionArrowsSide_e.swDimArrowsInside
SECTION_KEEP = {
    "HubDia": (_HUB_DIA_X, SECTION_CENTER[1]),
    "GrooveBottomDia": (_GROOVE_DIA_X, SECTION_CENTER[1] + 0.030),
    # Right of the view only the spigot's Ø, its line 7.2 mm past the spigot
    # end; its text hangs off that line on a leader (SPIGOT_TEXT_XY).
    "SpigotDia": (
        _SPIGOT_DIM_X,
        SECTION_CENTER[1] - SPIGOT_DIA / 2000.0 - 0.012 + _TEXT_LINE / 2.0,
    ),
    # Its ".16" centred three characters off the rim's back face.
    "SpokeAxial": _beside(
        _section_x(RIM_AXIAL / 2.0), -1, 3, _SPOKE_ROW + _ONE_LINE_UP
    ),
    "SpigotLength": _beside(
        _section_x(HUB_FRONT_Z),
        1,
        math.ceil(len(SPIGOT_LENGTH_CALLOUT) * _DRUM_CALLOUT_CHAR / _TEXT_CHAR)
        + _CALLOUT_MARGIN_CHARS,
        _HUB_ROWS[0] + _ONE_LINE_UP + _ABOVE_UP,
    ),
    "HubFrontZ": _beside(
        _section_x(HUB_FRONT_Z),
        1,
        _PLANE_VALUE_CHARS + _CALLOUT_MARGIN_CHARS,
        _HUB_ROWS[1] + _ONE_LINE_UP,
    ),
    "HubLength": _beside(
        _section_x(HUB_BACK_Z),
        -1,
        len(HUB_LENGTH_CALLOUT) + _CALLOUT_MARGIN_CHARS,
        _HUB_ROWS[2] + _ONE_LINE_UP + _ABOVE_UP,
    ),
    # The groove's R up right, its leader down-left onto the groove at 35
    # deg, right of the axial rows' line ends, under its note link.
    "GrooveR": (
        SECTION_CENTER[0] + 0.0344,
        SECTION_CENTER[1] + 0.0701 - (_STACK_UP - _ONE_LINE_UP),
    ),
    # The spigot's root radius (R.004 MAX) on the upper root, where the
    # spigot leaves the boss face: its text up and right in the air over the
    # spigot, its leader down-left onto the arc, clear of the spigot Ø's
    # extension line (along the spigot's top, to its right) and of the hub's
    # axial rows (all under the view).
    "SpigotRootR": (
        _section_x(HUB_STEP_Z) + 0.012,
        SECTION_CENTER[1] + SPIGOT_DIA / 2000.0 + 0.012,
    ),
}
# The spigot's two-line block ("(Ø.499)" over its note link) hangs on an
# OffsetText leader (SpokeRootWidth's) right of its dimension line, level
# with the axis, so neither the spigot's outline nor the dimension line
# crosses it (drawing-guidelines.md rule 14): ISO_CLEAR off the isometric,
# proven at build (_assert_text_off_iso).
SPIGOT_TEXT_XY = (
    _SPIGOT_DIM_X + 0.008 + len(f"SEE NOTE {SPIGOT_FIT_NOTE}") * 0.0026 / 2.0,
    SECTION_CENTER[1],
)
# The rim's two Ø and the spokes' back face, imported from the hidden
# DIAMETER_REFERENCE sketch in A-A's plane (mg_magnifying_wheel_spec): the
# rim bore's Ø between its extension lines under the hub; the rim OD's, an
# overall size printed bare (drawing-guidelines.md rule 7: no reason on an
# overall size), between its own at the hub's height, clear of the groove
# bottom's line to its right and the front view to its left; the back
# face's on its row above the rim (SPOKE_FACE_TEXT_XY).
SECTION_DIAMETER_KEEP = {
    "RimInnerDiaDim": (_RIM_BORE_DIA_X, SECTION_CENTER[1] - 0.030),
    "RimOuterDiaDim": (_RIM_OD_DIA_X, SECTION_CENTER[1]),
    "SpokeFaceOffset": SPOKE_FACE_TEXT_XY,
    "GrooveFaceOffset": GROOVE_FACE_TEXT_XY,
}


# Matched fits (rule 4): bore and spigot Ø print as reference nominals linked
# to notes naming the fit and mate (bore reamed for axle, spigot pressed into
# drum). Groove sizes link their shared note; tie holes follow rule 26.
DIMENSION_CALLOUTS = {
    "BoreDiaDim": BORE_CALLOUT,
    "SpigotDia": f"SEE NOTE {SPIGOT_FIT_NOTE}",
    "GrooveBottomDia": GROOVE_CALLOUT,
    "GrooveR": GROOVE_CALLOUT,
    "SpokeRootWidth": _ROOT_CALLOUT,
    "SpokeTipWidth": "6X TIP",
    "HubFilletR": "12X",
    "RimFilletR": "12X",
    "Tie1HoleDia": TIE1_CALLOUT,
    "Tie2HoleDia": TIE2_CALLOUT,
}
# Each axial length's callout sits over its value.
CALLOUTS_ABOVE = {
    "SpigotLength": SPIGOT_LENGTH_CALLOUT,
    "HubLength": HUB_LENGTH_CALLOUT,
}
# SOLIDWORKS drops a multi-line callout above a value from the print
# (draw_dt_cone_gear).
if any("\n" in text for text in CALLOUTS_ABOVE.values()):
    raise AssertionError("an above-callout with a line break does not print")
# The notes, top-left anchored, under the two tie blocks and left of the
# title block.
NOTES_XY = (0.020, 0.062)
# Shared groove/web/rim mid-plane (z = 0, dimensioned by HubFrontZ) drawn as
# one centreline across A-A extending CENTRELINE_OVERRUN (mm) past the OD at
# each groove (rule 26).
CENTRELINE_OVERRUN = 2.0
_CENTRELINE_REACH = RIM_OUTER_DIA / 2.0 + CENTRELINE_OVERRUN
WEB_CENTRELINES = {
    "web": ((_CENTRELINE_REACH, 0.0, 0.0), (-_CENTRELINE_REACH, 0.0, 0.0)),
}

# Rim axial width spans the cut-face lines at z = +/-RIM_AXIAL/2 over the
# seed spoke, picked as native entities at their midpoints (A-A's edge scan
# omits the edge-on OD corner circles, and the groove splits the OD).
_RIM_SIDE_Y = (RIM_INNER_DIA / 2.0 + RIM_OUTER_DIA / 2.0) / 2.0
_RIM_SIDE_POINTS = tuple(
    (_RIM_SIDE_Y, 0.0, z) for z in (RIM_AXIAL / 2.0, -RIM_AXIAL / 2.0)
)
# A failed section pick names every scanned edge passing this near its point.
_PICK_INVENTORY_MM = 6.0
# Bore finish symbol sits outside the OD left of the wheel under the bore
# block, leader landing clear between the bore Ø leader and the A-A arrow.
_BORE_FINISH_BEARING = 158.0
BORE_FINISH_SYMBOL = _face(
    *_polar((0.0, 0.0), _BORE_FINISH_BEARING, RIM_OUTER_DIA / 2.0 + 21.2)
)
_BORE_FINISH_POINT = (*_polar((0.0, 0.0), _BORE_FINISH_BEARING, BORE_DIA / 2.0), 0.0)
FINISH_CHAR_HEIGHT = 0.0025
# The two fillet R's print one arrow outside their arc, the leader stopping
# there (draw_dt_arbor_pedestal's crown): no arc extension, no line on to
# the centre.  Each rebuilt arrow tip must lie on its fillet's arc within
# FILLET_TIP_TOL (m) of its radius and FILLET_SPAN_TOL (deg) of its span.
_ARROWS_OUTSIDE = 1  # swDimArrowsOutside
FILLET_TIP_TOL = 0.0002
FILLET_SPAN_TOL = 1.0
PRINTED_FILLETS = {
    "HubFilletR": (_HUB_FILLET, HUB_FILLET_R),
    "RimFilletR": (_RIM_FILLET, RIM_FILLET_R),
}


def _near_side_diameters(
    adapter: Any, annotations: list[Any], *, axis: tuple[float, float]
) -> None:
    """One arrow on each face-view diameter's near rim, proven off the face."""
    named = {
        dimension_name(adapter, annotation): annotation for annotation in annotations
    }
    for name in (*NEAR_SIDE_DIAMETERS, TIE1_NEAR_SIDE):
        set_near_side_diameter(named[name], f"wheel {name}")
    rebuild_drawing(adapter, label="wheel near-side diameters")
    radii = {
        name: diameter * SHEET_SCALE[0] / 2000.0
        for name, diameter in NEAR_SIDE_DIAMETERS.items()
    }
    assert_leaders_clear(
        {name: dimension_segments(named[name]) for name in NEAR_SIDE_DIAMETERS},
        centre=axis,
        keep_out={name: radius / 2.0 for name, radius in radii.items()},
        lands_within={
            name: (0.8 * radius, 1.2 * radius) for name, radius in radii.items()
        },
        label="wheel near-side diameters",
    )


def _trim_centre_marks(
    adapter: Any, view: Any, holes: dict[str, tuple[float, float]]
) -> None:
    """Keep the template's centre marks as bare crosses, one per hole, and
    fail on a second mark at any hole or a mark at no hole."""
    marks = [
        _early_bound(annotation, "IAnnotation")
        for annotation in _early_bound(view, "IView").GetAnnotationsByType(
            _CENTER_MARK_ANNOTATION
        )
        or ()
    ]
    for annotation in marks:
        mark = _early_bound(annotation.GetSpecificAnnotation(), "ICenterMark")
        mark.UseDocDisplaySettings = False
        mark.ShowLines = False
        mark.Size = CENTRE_MARK_ARM
    rebuild_drawing(adapter, label="trim wheel centre marks")
    marked = []
    for annotation in marks:
        mark = _early_bound(annotation.GetSpecificAnnotation(), "ICenterMark")
        if bool(mark.UseDocDisplaySettings) or bool(mark.ShowLines):
            raise RuntimeError("a wheel centre mark kept its extended lines")
        data = _early_bound(annotation.GetDisplayData(), "IDisplayData")
        lines = [
            tuple(float(value) for value in data.GetLineAtIndex2(index))
            for index in range(int(data.GetLineCount()))
        ]
        if not lines:
            raise RuntimeError("a wheel centre mark draws no line")
        xs = [value for line in lines for value in (line[4], line[7])]
        ys = [value for line in lines for value in (line[5], line[8])]
        centre = ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
        marked.append(
            next(
                (
                    name
                    for name, hole in holes.items()
                    if math.dist(hole, centre) <= _MARK_ON_HOLE
                ),
                f"no hole at {centre}",
            )
        )
    if (
        marked.count("bore") != 1
        or marked.count("tie 1") > 1
        or set(marked) - set(holes)
    ):
        raise RuntimeError(f"expected one centre mark per wheel hole, found {marked}")
    _telemetry.info(f"wheel centre marks: {sorted(marked)}")


def _assert_text_off_iso(adapter: Any, annotations: list[Any], iso: Any) -> None:
    """Fail when any dimension's text block comes within ISO_CLEAR of the
    isometric's outline.  Every text item a dimension draws (value, stacked tolerance,
    callout lines) is boxed by the layout audit's estimator, as
    draw_dt_cone_gear_shaft does: no API returns a text's width."""
    iso_box = Box(*(float(value) for value in _early_bound(iso, "IView").GetOutline()))
    nearest = math.inf
    crowding = []
    for annotation in annotations:
        annotation = _early_bound(annotation, "IAnnotation")
        label = dimension_name(adapter, annotation) or "unnamed dimension"
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        data = _early_bound(display.GetDisplayData(), "IDisplayData")
        for index in range(int(data.GetTextCount())):
            anchor = [float(value) for value in data.GetTextPositionAtIndex(index)]
            reference = int(data.GetTextRefPositionAtIndex(index))
            box = estimate_text_box(
                str(data.GetTextAtIndex(index) or ""),
                anchor=(anchor[0], anchor[1]),
                height=float(data.GetTextHeightAtIndex(index)),
                reference=reference if 0 <= reference <= 5 else 0,
                angle=float(data.GetTextAngleAtIndex(index)),
            )
            if box is None:
                continue
            gap = box.gap(iso_box)
            nearest = min(nearest, gap)
            if gap < ISO_CLEAR:
                crowding.append(f"{label} {box.format_mm()}")
    if crowding:
        raise RuntimeError(
            f"dimension text within {ISO_CLEAR * 1000:.0f} mm of the isometric "
            f"{iso_box.format_mm()}: {crowding}"
        )
    _telemetry.info(
        f"wheel dimension text clears the isometric {iso_box.format_mm()} by "
        f"{nearest * 1000:.1f} mm"
    )


def _handedness(
    back: tuple[float, float], front: tuple[float, float], top: tuple[float, float]
) -> float:
    """Positive when back -> spigot end -> rim top turn counter-clockwise on
    the sheet: a turn keeps the sign, a reversed cut (a mirror) flips it."""
    return (front[0] - back[0]) * (top[1] - back[1]) - (front[1] - back[1]) * (
        top[0] - back[0]
    )


def _orient_section(adapter: Any, section: Any) -> str:
    """Lay section A-A as SECTION_KEEP draws it and return its rotation label.

    The section stands as projected off the face's horizontal cutting line,
    the wheel's axis upright; it must lie across, the hub's back face left of
    the spigot and the seed spoke (+X) up, the back face on the axis at
    (_section_x(HUB_BACK_Z), SECTION_CENTER[1]).  A turn keeps the
    handedness of (back face, spigot end, rim top) and reversing the cut
    (looking from the other side of the plane) mirrors it, so the cut is
    reversed when the handedness is wrong and the view is then turned until
    +X stands up.  The label names the turn as read back on the sheet
    (drawing-guidelines.md rule 9: a rotated view says so), never from
    IView.Angle's sign.  The view is then moved by its projection, not its
    outline: the hub stands off the rim's mid-plane, so the outline's centre
    is not a hub face.
    """
    native = _early_bound(section, "IView")

    def read() -> list[tuple[float, float]]:
        return model_points_in_view(
            adapter,
            native,
            (
                (0.0, 0.0, HUB_BACK_Z / 1000.0),
                (0.0, 0.0, HUB_FRONT_Z / 1000.0),
                (RIM_OUTER_DIA / 2000.0, 0.0, HUB_BACK_Z / 1000.0),
            ),
            label="wheel section orientation",
            names=("hub back face", "spigot end", "rim top"),
        )

    def laid(points: list[tuple[float, float]]) -> bool:
        back, front, top = points
        return (
            back[0] < front[0]
            and top[1] > back[1]
            and abs(top[0] - back[0]) <= _SECTION_PLACEMENT_TOL
        )

    points = read()
    if _handedness(*points) < 0.0:
        cut = _early_bound(native.GetSection(), "IDrSection")
        reversed_cut = not bool(cut.GetReversedCutDirection())
        cut.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label="wheel section reversed")
        if bool(cut.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("wheel section cut direction did not persist")
        points = read()
        if _handedness(*points) < 0.0:
            raise RuntimeError(f"wheel section A-A stayed mirrored: {points}")
    back, _front, top = points
    projected = math.atan2(top[1] - back[1], top[0] - back[0])
    turn = math.remainder(math.pi / 2.0 - projected, 2.0 * math.pi)
    if abs(abs(turn) - math.pi / 2.0) > 1e-6:
        raise RuntimeError(
            f"wheel section A-A projects +X at {math.degrees(projected):.3f} deg, "
            "not across the sheet"
        )
    start = float(native.Angle)
    for sign in (1.0, -1.0):
        native.Angle = start + sign * turn
        rebuild_drawing(adapter, label=f"wheel section turned ({sign:+g})")
        points = read()
        if laid(points):
            break
    else:
        raise RuntimeError(
            f"wheel section A-A is not back face left, +X up after turning "
            f"{math.degrees(turn):+.1f} deg either way: {points}"
        )
    label = f"ROTATED 90 DEG {'CCW' if turn > 0.0 else 'CW'}"
    back, front, top = points
    target = (_section_x(HUB_BACK_Z), SECTION_CENTER[1])
    for attempt in range(4):
        if math.dist(back, target) <= _SECTION_PLACEMENT_TOL:
            break
        position = tuple(float(value) for value in native.Position)
        moved = [position[axis] + target[axis] - back[axis] for axis in (0, 1)]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to move wheel section A-A")
        rebuild_drawing(adapter, label=f"wheel section placed, pass {attempt}")
        back, front, top = read()
    else:
        raise RuntimeError(
            f"wheel section A-A back face stayed at {back}, requested {target}"
        )
    _telemetry.info(
        f"wheel section: {label}, angle={float(native.Angle):.6f} rad, "
        f"back={back}, spigot end={front}, rim top={top}"
    )
    return label


def _metres(point_mm: tuple[float, ...]) -> tuple[float, ...]:
    return tuple(value / 1000.0 for value in point_mm)


def tie1_section_line_ends(
    ends: tuple[tuple[float, float], tuple[float, float]],
) -> tuple[tuple[float, float], tuple[float, float]]:
    """B-B's cutting-line ends on the sheet, the left one first: drawn left
    to right, its arrows point down, away from A-A's line above it."""
    left, right = sorted(ends, key=lambda point: point[0])
    return left, right


@_telemetry.traced("wheel.tie1_section_place")
def _place_tie1_section(
    adapter: Any, view: Any
) -> tuple[bool, tuple[float, float, float, float]]:
    """Move B-B by its projection until its slab's centre stands at
    TIE1_SECTION_CENTER; return whether the drum face stands above the slab
    and the slab's sheet box (left, bottom, right, top).  Fails unless TIE 1's
    axis stands upright, as SECTION B-B is drawn unturned."""
    native = _early_bound(view, "IView")
    points = (
        (TIE1_X, TIE1_Y, HUB_STEP_Z),
        (TIE1_X, TIE1_Y, HUB_BACK_Z),
        *_TIE1_SLAB_MM,
    )
    names = ("mouth", "back face", *(f"slab {i}" for i in range(len(_TIE1_SLAB_MM))))

    def read() -> tuple[Any, Any, list[float], list[float]]:
        mouth, back, *corners = model_points_in_view(
            adapter,
            native,
            tuple(_metres(point) for point in points),
            label="wheel section B-B placement",
            names=names,
        )
        return mouth, back, [p[0] for p in corners], [p[1] for p in corners]

    mouth, back, xs, ys = read()
    if abs(mouth[0] - back[0]) > _SECTION_PLACEMENT_TOL:
        raise RuntimeError(
            f"wheel section B-B: TIE 1's axis is not upright (mouth {mouth}, "
            f"back face {back})"
        )
    for attempt in range(4):
        centre = ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
        if math.dist(centre, TIE1_SECTION_CENTER) <= _SECTION_PLACEMENT_TOL:
            break
        position = tuple(float(value) for value in native.Position)
        moved = [
            position[axis] + TIE1_SECTION_CENTER[axis] - centre[axis] for axis in (0, 1)
        ]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to move wheel section B-B")
        rebuild_drawing(adapter, label=f"wheel section B-B placed, pass {attempt}")
        mouth, back, xs, ys = read()
    else:
        raise RuntimeError(
            f"wheel section B-B slab centre stayed at {centre}, requested "
            f"{TIE1_SECTION_CENTER}"
        )
    _telemetry.info(
        f"wheel section B-B: mouth={mouth}, back face={back}, slab x "
        f"{min(xs):.4f}..{max(xs):.4f}, y {min(ys):.4f}..{max(ys):.4f}"
    )
    return mouth[1] > back[1], (min(xs), min(ys), max(xs), max(ys))


@_telemetry.traced("wheel.tie1_section")
def _add_tie1_section(adapter: Any, front: Any) -> list[Any]:
    """Removed partial section B-B through TIE 1 (TIE1_SECTION_*): the cut
    face alone at 2:1, the #50 counter-drill's Ø and depth from the drum face
    imported from Tie1CdrillProfile, the Ø reading the whole callout
    (TIE1_SECTION_SUFFIX), TIE 1's axis as a centreline and the native
    caption under it all.  Returns its dimension annotations."""
    ends = model_points_in_view(
        adapter,
        front,
        tuple((x / 1000.0, y / 1000.0, 0.0) for x, y in TIE1_SECTION_LINE_MM),
        label="wheel section B-B line",
        names=("bore side", "window side"),
    )
    start, end = tie1_section_line_ends((ends[0], ends[1]))
    section = create_section_view(
        adapter,
        front,
        line_start=start,
        line_end=end,
        view_xy=TIE1_SECTION_CENTER,
        section_label="B",
        scale=TIE1_SECTION_SCALE,
        partial=True,
        label="wheel section B-B",
    )
    native = _early_bound(section, "IView")
    cut = _early_bound(native.GetSection(), "IDrSection")
    # R2026x declares SetDisplayOnlySurfaceCut as a void setter; only its
    # dedicated bool getter may be truth-tested (draw_dt_cone_gear_shaft).
    cut.SetDisplayOnlySurfaceCut(True)
    rebuild_drawing(adapter, label="wheel section B-B cut face")
    ratio = tuple(float(value) for value in native.ScaleRatio)
    if (
        not bool(cut.GetDisplayOnlySurfaceCut())
        or not bool(cut.GetPartialSection())
        or not math.isclose(
            ratio[0] / ratio[1], TIE1_SECTION_SCALE[0] / TIE1_SECTION_SCALE[1]
        )
    ):
        raise RuntimeError(
            f"wheel section B-B is not a partial cut face at 2:1: {ratio}"
        )
    set_hidden_lines_removed(adapter, section)
    face_up, (left, bottom, right, _top) = _place_tie1_section(adapter, native)
    keep = dict(
        zip(
            TIE1_SECTION_TEXT_MM,
            model_points_in_view(
                adapter,
                native,
                tuple(_metres(point) for point in TIE1_SECTION_TEXT_MM.values()),
                label="wheel section B-B text",
                names=tuple(TIE1_SECTION_TEXT_MM),
            ),
            strict=True,
        )
    )
    annotations = _drawing_hidden_sketches.curate_view_dimensions(
        adapter,
        section,
        keep=keep,
        view_label="section B-B",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    (diameter,) = [
        annotation
        for annotation in annotations
        if dimension_name(adapter, annotation) == "Tie1CdrillDia"
    ]
    display = _early_bound(
        _early_bound(diameter, "IAnnotation").GetSpecificAnnotation(),
        "IDisplayDimension",
    )
    display.SetText(2, TIE1_SECTION_SUFFIX)  # swDimensionTextSuffix
    if str(display.GetText(2) or "") != TIE1_SECTION_SUFFIX:
        raise RuntimeError(
            f"wheel section B-B: Ø suffix did not persist: {display.GetText(2)!r}"
        )
    _add_centrelines(
        adapter, section, TIE1_SECTION_CENTRELINE, label="wheel section B-B centreline"
    )
    lowest = (
        bottom
        if face_up
        else min(bottom, keep["Tie1CdrillDia"][1] - _TIE1_DIA_BLOCK_BELOW)
    )
    position_section_caption(
        adapter,
        section,
        ((left + right) / 2.0, lowest - _TIE1_CAPTION_GAP),
        label="wheel B-B",
    )
    return annotations


def _set_arrows_inside(adapter: Any, annotations: list[Any]) -> None:
    """Stand each ARROWS_INSIDE dimension's arrows inside its extension lines,
    as draw_dt_cone_tip_block's _set_arrow_sides."""
    remaining = set(ARROWS_INSIDE)
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        if name not in remaining:
            continue
        remaining.discard(name)
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.ArrowSide = _DIM_ARROWS_INSIDE
        if int(display.ArrowSide) != _DIM_ARROWS_INSIDE:
            raise RuntimeError(f"{name} did not keep its arrows inside")
    if remaining:
        raise RuntimeError(f"no dimension to set arrows inside: {sorted(remaining)}")


def _fillet_tip(
    display: Any,
    name: str,
    centre: tuple[float, float],
    ends: tuple[float, float],
    radius: float,
) -> tuple[tuple[float, float], float, bool]:
    """``name``'s rebuilt arrow tip, its bearing (deg) from the fillet's sheet
    ``centre``, and whether it lies on the fillet's arc (FILLET_TIP_TOL,
    FILLET_SPAN_TOL)."""
    raw = display.GetDisplayData()
    if raw is None:
        raise RuntimeError(f"{name} has no rebuilt display data")
    data = _early_bound(raw, "IDisplayData")
    if int(data.GetArrowHeadCount()) != 1:
        raise RuntimeError(f"{name} must draw exactly one radial arrow")
    arrow = tuple(float(v) for v in data.GetArrowHeadAtIndex2(0))
    if len(arrow) != 12 or not all(math.isfinite(v) for v in arrow):
        raise RuntimeError(f"{name} has incomplete arrow-head coordinates")
    tip = (arrow[0], arrow[1])
    off = (tip[0] - centre[0], tip[1] - centre[1])
    bearing = math.degrees(math.atan2(off[1], off[0]))
    span = (ends[1] - ends[0] + 180.0) % 360.0 - 180.0
    mid = ends[0] + span / 2.0
    swing = abs((bearing - mid + 180.0) % 360.0 - 180.0)
    on_arc = (
        abs(math.hypot(*off) - radius / 1000.0) <= FILLET_TIP_TOL
        and swing <= abs(span) / 2.0 + FILLET_SPAN_TOL
    )
    return tip, bearing, on_arc


def _dress_fillet_radii(adapter: Any, annotations: list[Any]) -> None:
    """Print each PRINTED_FILLETS R with one arrow outside its arc and the
    leader stopping on it (_ARROWS_OUTSIDE), read back."""
    remaining = set(PRINTED_FILLETS)
    for raw in annotations:
        annotation = _early_bound(raw, "IAnnotation")
        name = dimension_name(adapter, annotation)
        if name not in remaining:
            continue
        remaining.discard(name)
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.ArcExtensionLineOrOppositeSide = False
        display.ArrowSide = _ARROWS_OUTSIDE
        display.SolidLeader = False
        if (
            bool(display.Diametric)
            or bool(display.ArcExtensionLineOrOppositeSide)
            or int(display.ArrowSide) != _ARROWS_OUTSIDE
            or bool(display.SolidLeader)
        ):
            raise RuntimeError(f"{name} did not keep its radial leader style")
    if remaining:
        raise RuntimeError(f"no fillet radius to dress: {sorted(remaining)}")


# Section A-A shows only hatch on its cut faces (drawing-guidelines.md rule
# 9).  Two model dimensions' extension lines rise from inside the hub: the
# spokes' thickness from the seed spoke's root corner, whose lines start
# instead where the cut spoke meets the rim bore and rise through the rim
# to their row above it; and the web's centre plane from the origin, whose
# line starts the document gap past the rim's OD instead, under the groove
# the plane locates.
_SPOKE_WITNESS_START = SECTION_CENTER[1] + RIM_INNER_DIA * SHEET_SCALE[0] / 2000.0


def _rising_witness_start(annotation: Any, x: float, label: str) -> float:
    """The lowest sheet y of ``annotation``'s vertical extension line at
    sheet ``x``: where a line rising to its dimension line starts."""
    starts = [
        min(a[1], b[1])
        for a, b in dimension_segments(annotation)
        if abs(a[0] - x) < 1e-4 and abs(b[0] - x) < 1e-4 and abs(a[1] - b[1]) > 1e-6
    ]
    if not starts:
        raise RuntimeError(f"{label}: no extension line at x={x:.4f} m")
    return min(starts)


def _start_spoke_witnesses(adapter: Any, spoke: Any) -> None:
    """Start SpokeAxial's two extension lines at the spoke's junction with the
    rim bore (_SPOKE_WITNESS_START) by their witness gaps, read back."""
    display = _early_bound(spoke.GetSpecificAnnotation(), "IDisplayDimension")
    xs = tuple(_section_x(z) for z in (SPOKE_AXIAL / 2.0, -SPOKE_AXIAL / 2.0))
    before = [_rising_witness_start(spoke, x, "SpokeAxial") for x in xs]
    if abs(before[0] - before[1]) > 1e-5:
        raise RuntimeError(f"SpokeAxial's extension lines start apart: {before}")
    rise = _SPOKE_WITNESS_START - before[0]
    if rise <= 0.0:
        _telemetry.info(
            f"SpokeAxial: extension lines already start at y={before[0]:.5f} m"
        )
        return
    for index in (0, 1):
        ok, _use_doc, old_gap = display.GetWitnessLineGap(index, False, 0.0)
        if ok is not True:
            raise RuntimeError(f"SpokeAxial witness {index} gap could not be read")
        if display.SetWitnessLineGap(index, False, float(old_gap) + rise) is not True:
            raise RuntimeError(f"SpokeAxial witness {index} gap was refused")
    rebuild_drawing(adapter, label="spoke thickness witness gaps")
    after = [_rising_witness_start(spoke, x, "SpokeAxial") for x in xs]
    if any(abs(start - _SPOKE_WITNESS_START) > 1e-5 for start in after):
        raise RuntimeError(
            f"SpokeAxial's extension lines start at {after}, not at the rim bore "
            f"y={_SPOKE_WITNESS_START:.5f} m"
        )
    _telemetry.info(
        f"SpokeAxial: extension lines start at the rim bore y={after[0]:.5f} m "
        f"(were {before[0]:.5f})"
    )


@_telemetry.traced("wheel.section_witnesses")
def _set_section_witnesses(adapter: Any, annotations: list[Any]) -> None:
    """Keep SpokeAxial's extension lines off A-A's cut faces and run
    HubFrontZ's centre-plane line up into the lower groove to its bottom,
    read back."""
    named = {
        dimension_name(adapter, annotation): _early_bound(annotation, "IAnnotation")
        for annotation in annotations
    }
    missing = {"SpokeAxial", "HubFrontZ"} - set(named)
    if missing:
        raise RuntimeError(f"no section dimension to set: {sorted(missing)}")
    _start_spoke_witnesses(adapter, named["SpokeAxial"])
    plane = named["HubFrontZ"]
    display = _early_bound(plane.GetSpecificAnnotation(), "IDisplayDimension")
    plane_x = _section_x(0.0)

    def plane_witness_start() -> float:
        tops = [
            max(a[1], b[1])
            for a, b in dimension_segments(plane)
            if abs(a[0] - plane_x) < 1e-4
            and abs(b[0] - plane_x) < 1e-4
            and abs(a[1] - b[1]) > 1e-6
        ]
        if not tops:
            raise RuntimeError(f"HubFrontZ: no extension line at x={plane_x:.4f} m")
        return max(tops)

    before = plane_witness_start()
    # Which index is the plane's is SOLIDWORKS' to state: try each, keep the
    # one that moves the plane's line, restore the other.
    for index in (0, 1):
        ok, use_doc, old_gap = display.GetWitnessLineGap(index, False, 0.0)
        if ok is not True:
            raise RuntimeError(f"HubFrontZ witness {index} gap could not be read")
        target = SECTION_CENTER[1] - _GROOVE_BOTTOM_R
        gap = float(old_gap) + before - target
        if display.SetWitnessLineGap(index, False, gap) is not True:
            raise RuntimeError(f"HubFrontZ witness {index} gap was refused")
        rebuild_drawing(adapter, label=f"web centre witness {index} gap")
        start = plane_witness_start()
        if abs(start - target) < 1e-5:
            _telemetry.info(
                f"HubFrontZ: centre-plane witness {index} starts at y={start:.5f} m "
                f"(was {before:.5f}), gap {gap * 1000.0:.2f} mm"
            )
            return
        if display.SetWitnessLineGap(index, bool(use_doc), float(old_gap)) is not True:
            raise RuntimeError(f"HubFrontZ witness {index} gap could not be restored")
        rebuild_drawing(adapter, label=f"web centre witness {index} gap restored")
    raise RuntimeError(
        f"HubFrontZ: no witness gap moved the centre-plane line from y={before:.5f} m"
    )


@_telemetry.traced("wheel.break_out_tie2")
def _break_out_tie2(adapter: Any, front: Any) -> None:
    """Cut TIE2_WINDOW out of the face view to the mid-plane, read back."""
    draw = adapter.currentModel
    ddoc = _early_bound(draw, "IDrawingDoc")
    native = _early_bound(front, "IView")
    sheet = model_points_in_view(
        adapter,
        front,
        tuple(
            (*(value / 1000.0 for value in tie2_window_point(s, t)), 0.0)
            for s, t in TIE2_WINDOW
        ),
        label="TIE 2 window",
    )
    if not ddoc.ActivateView(view_name(adapter, front)):
        raise RuntimeError("failed to activate the face view for TIE 2's window")
    draw.ClearSelection2(True)
    points = sheet_to_sketch(adapter, front, [*sheet, sheet[0]])
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        spline = manager.CreateSpline(
            double_array([value for point in points for value in point[:3]])
        )
    finally:
        manager.AddToDB = previous
    if spline is None:
        raise RuntimeError("failed to sketch TIE 2's window")
    selection = _early_bound(draw.SelectionManager, "ISelectionMgr")
    data = selection.CreateSelectData()
    data.View = native
    if not _early_bound(spline, "ISketchSegment").Select4(False, data):
        raise RuntimeError("failed to select TIE 2's window")
    if ddoc.CreateBreakOutSection(_TIE2_WINDOW_DEPTH / 1000.0) is not True:
        raise RuntimeError("TIE 2's broken-out section was refused")
    draw.ClearSelection2(True)
    rebuild_drawing(adapter, label="TIE 2 broken-out window")
    count = int(native.GetBreakOutSectionCount())
    if count != 1:
        raise RuntimeError(f"face view holds {count} broken-out sections, not 1")
    _telemetry.info(
        f"TIE 2 window cut {_TIE2_WINDOW_DEPTH:g} mm deep from the hub's back face"
    )


@_telemetry.traced("wheel.centrelines", label_param="label")
def _add_centrelines(
    adapter: Any,
    view: Any,
    ends_mm: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]],
    *,
    label: str,
) -> None:
    """Draw each of ``ends_mm`` (model mm) as a thin black centreline in
    ``view``'s sketch (_transgear_zone_line's direct-to-database lines), its
    font and ends read back after the rebuild."""
    keys = tuple(ends_mm)
    sheet = model_points_in_view(
        adapter,
        view,
        tuple(
            tuple(value / 1000.0 for value in end)
            for key in keys
            for end in ends_mm[key]
        ),
        label=label,
        names=tuple(f"{key} {end}" for key in keys for end in ("start", "end")),
    )
    lines = sketch_lines(
        adapter,
        view,
        {
            key: (sheet[2 * index], sheet[2 * index + 1])
            for index, key in enumerate(keys)
        },
        style=CENTER_LINE_STYLE,
        width=CENTER_LINE_WEIGHT,
        label=label,
    )
    rebuild_drawing(adapter, label=label)
    require_placed(
        adapter,
        lines,
        style=CENTER_LINE_STYLE,
        width=CENTER_LINE_WEIGHT,
        label=label,
        stage="rebuilt",
    )


def _width_dimension_lines(
    annotation: Any, axis_y: float, half_widths: tuple[float, ...]
) -> list[Any]:
    """A vertical width's ink less its extension lines: the horizontal strokes
    at the measured levels (``half_widths`` mm off ``axis_y``), which a leader
    may cross (drawing-guidelines.md rule 14)."""
    levels = [axis_y + half / 1000.0 for half in half_widths]
    return [
        segment
        for segment in dimension_segments(annotation)
        if not (
            abs(segment[0][1] - segment[1][1]) < 1e-6
            and any(abs(segment[0][1] - level) < 0.0003 for level in levels)
        )
    ]


def _assert_fillet_radii(
    adapter: Any,
    front: Any,
    annotations: list[Any],
    bore_finish: Any,
    *,
    axis: tuple[float, float],
) -> None:
    """Fail unless each printed fillet R's arrow tip lies on its own fillet's
    arc and its leader crosses no other leader, dimension line or the A-A
    line."""
    named = {
        dimension_name(adapter, annotation): annotation for annotation in annotations
    }
    centres = model_points_in_view(
        adapter,
        front,
        tuple(
            (centre[0] / 1000.0, centre[1] / 1000.0, 0.0)
            for (centre, _ends), _r in PRINTED_FILLETS.values()
        ),
        label="printed fillet centres",
        names=tuple(PRINTED_FILLETS),
    )
    for (name, ((_c, ends), radius)), centre in zip(
        PRINTED_FILLETS.items(), centres, strict=True
    ):
        display = _early_bound(
            _early_bound(named[name], "IAnnotation").GetSpecificAnnotation(),
            "IDisplayDimension",
        )
        tip, bearing, on_arc = _fillet_tip(display, name, centre, ends, radius)
        if not on_arc:
            raise RuntimeError(
                f"{name}'s arrow tip {tip} is not on its fillet's arc (centre "
                f"{centre}, R {radius}, arc {ends[0]:.1f}..{ends[1]:.1f} deg, tip "
                f"at {bearing:.1f} deg)"
            )
        _telemetry.info(f"{name}: arrow tip {tip} on its fillet at {bearing:.1f} deg")
    groups = {name: dimension_segments(named[name]) for name in PRINTED_FILLETS}
    groups["SpokeRootWidth"] = _width_dimension_lines(
        named["SpokeRootWidth"],
        axis[1],
        (SPOKE_ROOT_WIDTH / 2.0, -SPOKE_ROOT_WIDTH / 2.0),
    )
    groups["SpokeTipWidth"] = _width_dimension_lines(
        named["SpokeTipWidth"], axis[1], (SPOKE_TIP_WIDTH / 2.0, -SPOKE_TIP_WIDTH / 2.0)
    )
    groups["Tie1Y"] = _width_dimension_lines(named["Tie1Y"], axis[1], (0.0, _TIE1[1]))
    for name in (*NEAR_SIDE_DIAMETERS, TIE1_NEAR_SIDE):
        groups[name] = dimension_segments(named[name])
    groups["BoreFinish"] = leader_segments(bore_finish.GetAnnotation())
    groups["SectionLine"] = section_line_segments(adapter, front)
    crossed = [
        pair for pair in leader_crossings(groups) if set(pair) & set(PRINTED_FILLETS)
    ]
    if crossed:
        raise RuntimeError(f"wheel fillet R leaders cross: {crossed}")


def _assert_face_leaders_clear(
    adapter: Any,
    front: Any,
    annotations: list[Any],
    bore_finish: Any,
    *,
    axis: tuple[float, float],
) -> None:
    """Fail unless the face's leaders, the bore finish's and the A-A cutting
    line cross none of each other (drawing-guidelines.md rule 14 (keep text off the part)), each landing on its own
    feature."""
    named = {
        dimension_name(adapter, annotation): annotation for annotation in annotations
    }
    groups = {
        name: dimension_segments(named[name])
        for name in (*NEAR_SIDE_DIAMETERS, TIE1_NEAR_SIDE)
    }
    groups["BoreFinish"] = leader_segments(bore_finish.GetAnnotation())
    groups["SectionLine"] = section_line_segments(adapter, front)
    assert_leaders_clear(
        groups,
        centre=axis,
        keep_out={},
        lands_within=FACE_LEADER_LANDINGS,
        label="wheel face leaders vs A-A",
    )


def _mm(values: Any) -> str:
    return "(" + ", ".join(f"{value:.3f}" for value in values) + ")"


def _edge_inventory(edges: ViewEdges, point_mm: tuple[float, float, float]) -> str:
    """Every scanned line and circle passing within _PICK_INVENTORY_MM of
    ``point_mm`` (model mm; a circle by its full curve), so a missed section
    pick names what the scan does hold there."""
    rows = []
    for item in edges.edges:
        if item.line is not None:
            start, end = item.line
            vector = [b - a for a, b in zip(start, end)]
            length_sq = sum(value * value for value in vector)
            t = 0.0
            if length_sq > 0.0:
                along = sum((p - a) * v for p, a, v in zip(point_mm, start, vector))
                t = min(1.0, max(0.0, along / length_sq))
            reach = math.dist(point_mm, [a + t * v for a, v in zip(start, vector)])
            text = f"line {_mm(start)}-{_mm(end)}"
        elif item.circle is not None:
            cx, cy, cz, nx, ny, nz, radius = item.circle
            offset = [p - c for p, c in zip(point_mm, (cx, cy, cz))]
            height = sum(o * n for o, n in zip(offset, (nx, ny, nz)))
            in_plane = math.sqrt(max(sum(o * o for o in offset) - height**2, 0.0))
            reach = math.hypot(height, in_plane - radius)
            text = f"circle c={_mm((cx, cy, cz))} n={_mm((nx, ny, nz))} r={radius:.3f}"
        else:
            continue
        if reach <= _PICK_INVENTORY_MM:
            rows.append(f"{text} {reach:.2f} off")
    return (
        f"{len(rows)} of {len(edges.edges)} scanned edges within "
        f"{_PICK_INVENTORY_MM:g} mm of {_mm(point_mm)}: {'; '.join(rows) or 'none'}"
    )


def _line_through(
    edges: ViewEdges, point_mm: tuple[float, float, float], *, label: str
) -> Any:
    """The section's cut-face line through ``point_mm``, its edge inventory
    on a miss."""
    try:
        return edges.exact_line_through(point_mm, label=label).edge
    except RuntimeError as error:
        raise RuntimeError(f"{error}; {_edge_inventory(edges, point_mm)}") from error


def _pass_through_places(display: Any, label: str) -> None:
    """Give a sheet-added dimension the places the spec owns for it
    (DRAWING_REFERENCE_PRECISION), so it prints the value the spec's walls
    are proved against."""
    display.SetPrecision3(DRAWING_REFERENCE_PRECISION[label], -1, -1, -1)
    places = DRAWING_REFERENCE_PRECISION[label]
    if int(display.GetPrimaryPrecision2()) != places:
        raise RuntimeError(f"{label}: {places} decimal places did not persist")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open magnifying-wheel source", adapter.open_model(str(SOURCE)))
    source_model = adapter.currentModel
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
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
            0: "Magnifying Wheel Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "magnifying wheel; steel spider; six spokes",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(adapter, str(SOURCE), "*Front", *FRONT_CENTER, scale=(1, 1))
    # A-A is cut and curated while the rim diameter reference sketch is shown
    # on the part; the spoke reference stays hidden here and is shown only for
    # the face view's curate.
    with _drawing_hidden_sketches.part_sketches_shown(
        adapter,
        source_model,
        (DIAMETER_REFERENCE,),
        label="section A-A diameter reference",
        base_view=front,
    ):
        # Drawn left to right, the line's arrows point up: A-A looks along +Y.
        section = create_section_view(
            adapter,
            front,
            line_start=(
                FRONT_CENTER[0] - _RIM_R - SECTION_LINE_OVERRUN,
                FRONT_CENTER[1],
            ),
            line_end=(
                FRONT_CENTER[0] + _RIM_R + SECTION_LINE_OVERRUN,
                FRONT_CENTER[1],
            ),
            view_xy=SECTION_CENTER,
            section_label="A",
            scale=(1, 1),
            label="wheel section A-A",
        )
        rotation = _orient_section(adapter, section)
        # drawing-guidelines.md rule 9 (show internal shape in solid lines):
        # a section shows no hidden lines.
        set_hidden_lines_removed(adapter, section)
        section_annotations = _drawing_hidden_sketches.curate_view_dimensions(
            adapter,
            section,
            keep={**SECTION_KEEP, **SECTION_DIAMETER_KEEP},
            view_label="section",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        )
    position_section_caption(adapter, section, SECTION_CAPTION_XY, label="wheel")
    # The turn prints under the caption (drawing-guidelines.md rule 9: a
    # rotated view says so), centred on it; the caption prints no scale, the
    # section being drawn at the sheet's.
    if (
        add_note(
            adapter,
            rotation,
            SECTION_CAPTION_XY[0] - len(rotation) * ROTATION_NOTE_CHAR / 2.0,
            ROTATION_NOTE_TOP,
        )
        is None
    ):
        raise RuntimeError(f"failed to label section A-A {rotation}")
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 1))
    # The face view needs no hidden lines once the section carries the hub.
    for view in (front, iso):
        set_hidden_lines_removed(adapter, view)
    tie1_section_annotations = _add_tie1_section(adapter, front)

    annotations = [
        *_drawing_hidden_sketches.curate_view_dimensions(
            adapter,
            front,
            keep=FRONT_KEEP,
            view_label="front",
            dimensions_by_feature=DRAWING_DIMENSIONS,
        ),
        *section_annotations,
    ]
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them.
    assert_imported_precision(
        adapter,
        [*annotations, *tie1_section_annotations],
        DRAWING_PRECISION_BY_NAME,
    )
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    # The matched fits' Ø are reference diameters ("(Ø.499)", "(Ø.1885)");
    # HubFrontZ is a linear reference ("(.61)", no Ø symbol).
    _linear_refs = {"HubFrontZ"}
    set_reference_dimensions(adapter, annotations, REFERENCE_DIMENSIONS - _linear_refs)
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        if name in _linear_refs:
            set_reference_dimension(adapter, annotation, label=name, diameter=False)
    set_dimension_callouts(adapter, annotations, CALLOUTS_ABOVE, location="above")
    offset_dimension_text(
        adapter,
        annotations,
        {"SpokeRootWidth": SPOKE_ROOT_TEXT_XY, "SpigotDia": SPIGOT_TEXT_XY},
    )
    _set_arrows_inside(adapter, annotations)
    _dress_fillet_radii(adapter, annotations)
    _set_section_witnesses(adapter, annotations)
    axis, tie1, bore_landing = model_points_in_view(
        adapter,
        front,
        (
            (0.0, 0.0, 0.0),
            (_TIE1[0] / 1000.0, _TIE1[1] / 1000.0, 0.0),
            tuple(value / 1000.0 for value in _BORE_FINISH_POINT),
        ),
        label="wheel hole centres",
        names=("bore", "tie 1", "bore finish landing"),
    )
    _near_side_diameters(adapter, annotations, axis=axis)
    _trim_centre_marks(adapter, front, {"bore": axis, "tie 1": tie1})

    # Rule 6: surface finish only on running/sliding/locating surfaces. Bore
    # is a running fit (authored on part); pressed spigot and register step
    # take no symbol.
    bore_finish = add_surface_finish(
        adapter,
        front,
        edge_entity=visible_circle_edge(adapter, front, BORE_DIA),
        symbol_xy=BORE_FINISH_SYMBOL,
        control=surface_finish_by_key(SURFACE_FINISHES, "mg_wheel_bore"),
        label="wheel bore finish",
        leader_attach_xy=bore_landing,
        char_height=FINISH_CHAR_HEIGHT,
    )
    _assert_face_leaders_clear(adapter, front, annotations, bore_finish, axis=axis)
    _assert_fillet_radii(adapter, front, annotations, bore_finish, axis=axis)
    _break_out_tie2(adapter, front)

    # The rim's axial width across the section between its side faces' cut
    # lines (_RIM_SIDE_POINTS), its text left of the rim's back face on its
    # own row (above).  Each line is selected as a native entity: a
    # coordinate hit-test finds no edge.
    section_edges = scan_view_edges(section, label="wheel section edges")
    rim_sides = tuple(
        _line_through(section_edges, point, label=f"rim side cut line z={point[2]:+g}")
        for point in _RIM_SIDE_POINTS
    )
    rim_back, rim_front = model_points_in_view(
        adapter,
        section,
        tuple(tuple(value / 1000.0 for value in point) for point in _RIM_SIDE_POINTS),
        label="wheel section picks",
        names=("rim back side", "rim front side"),
    )
    rim_width = add_edge_dimension(
        adapter,
        section,
        p0=rim_back,
        p1=rim_front,
        text_xy=_beside(
            _section_x(RIM_AXIAL / 2.0), -1, 4, _RIM_WIDTH_ROW + _ONE_LINE_UP
        ),
        label="rim axial width",
        orientation="horizontal",
        entities=rim_sides,
    )
    assert_dimension_measures(
        adapter,
        rim_width,
        expected_mm=RIM_AXIAL,
        label="rim axial width",
        entities=rim_sides,
    )
    _pass_through_places(
        _early_bound(rim_width, "IDisplayDimension"), "rim axial width"
    )
    _add_centrelines(adapter, section, WEB_CENTRELINES, label="wheel web centreline")
    rebuild_drawing(adapter, label="wheel dimension layout")
    _assert_text_off_iso(
        adapter,
        [
            *annotations,
            _early_bound(rim_width, "IDisplayDimension").GetAnnotation(),
            *tie1_section_annotations,
        ],
        iso,
    )

    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Magnifying Wheel Manufacturing Drawing",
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

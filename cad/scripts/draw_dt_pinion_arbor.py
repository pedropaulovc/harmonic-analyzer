r"""Create the integral MHA-DT-22 pinion-arbor manufacturing drawing."""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    delete_view,
    dimension_name,
    iter_views,
    place_view,
    view_name,
)

from _check import check
from _com import _early_bound, _read_member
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
from _drawing_finish import add_surface_finish
from _drawing_hidden_sketches import (
    curate_view_dimensions as curate_hidden_owner_dimensions,
)
from _drawing_leader_notes import add_attached_note
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_selection import _select_view_entity
from _drawing_view_display import set_hidden_lines_removed
from _gtol_cylinder import CylinderFace
from _gtol_face_resolve import resolve_faces
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from diagnostics.drawing_layout_audit import collect_document
from _feature_requirements import part_metadata, requirement
from _gtol_planar import PlanarFace
from _gtol_sphere import SphereFace
from _printed_limits import limits
from dt_pinion_arbor_pin_spec import (
    PIN_HOLE_DIA as _PIN_HOLE_DIA,
    PIN_HOLE_DIA_BAND as _PIN_HOLE_DIA_BAND,
    PIN_NUMBER as _PIN_NUMBER,
)
from dt_pinion_arbor_geometry import (
    BACK_CAP_R,
    BACK_CAP_SAG,
    BACK_JOURNAL_FROM_HEAD_REAR,
    BACK_RIM_FROM_HEAD_REAR,
    BOND_RELIEF_BACK_FROM_HEAD_REAR,
    BOND_RELIEF_DIA,
    BOND_RELIEF_FROM_HEAD_REAR,
    CROSS_HOLE_DIA,
    CROSS_HOLE_DIA_BAND,
    CROSS_HOLE_STATION,
    FRONT_JOURNAL_END_FROM_HEAD_REAR,
    FRONT_JOURNAL_FROM_HEAD_REAR,
    HEAD_CAP_R,
    HEAD_DIA,
    HEAD_LEN,
    NECK_DIA,
    NECK_END_Z,
    NECK_LEN,
    PIN_STATION_FROM_HEAD_REAR,
    SUPPLY_LEN,
    UNIT,
)
from dt_pinion_arbor_spec import (
    BACK_JOURNAL_Z,
    BOND_RELIEF_LEN,
    BOND_RELIEF_Z,
    BOND_ZONE_DIA_Z,
    CROSSROD_NUMBER,
    DRUM_NUMBER,
    FRONT_JOURNAL_Z,
    HEAD_CAP_SAG,
    HEAD_CENTER_Z,
    HEAD_FRONT_Z,
    HEAD_REAR_Z,
    JOURNAL_DIA_BAND,
    JOURNAL_LEN,
    OVERALL_LEN,
    PIN_Z,
    RETAINING_COMPOUND,
    SHAFT_DIA,
    SHAFT_DIA_BAND,
    SHAFT_LEN,
    STRAP_NUMBER,
    SURFACE_FINISHES,
)
from dt_pinion_arbor_notes import (
    BACK_BOND_DIA_Z,
    COLLAR_SPAN_DIA_Z,
    BOND_ZONE_WITNESS_LEN,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    SPAN_WITNESS_LEN,
)
from dt_pinion_arbor_collar_spec import (
    BORE as COLLAR_BORE,
    BORE_BAND as COLLAR_BORE_BAND,
    COLLAR_NUMBER,
)
from dt_pinion_arbor_geometry import (
    BOND_FIT_CLEARANCE,
    CROSSROD_MAX_CLEARANCE,
    CROSSROD_MIN_CLEARANCE,
    JOURNAL_FIT_CLEARANCE,
)


def _inch(value_mm: float) -> str:
    return f"{value_mm / 25.4:.4f}".lstrip("0")


# Journals are made to fit (owner ruling 2026-11-24, fit audit Q12; option A
# ruling 2026-11-25): size prints REF and note 1 states acceptance (.001-.003
# clearance in both MHA-DT-14 strap bores and the sliding MHA-DT-01 drum).
JOURNAL_CLEARANCE = JOURNAL_FIT_CLEARANCE
JOURNAL_CALLOUT = "SEE NOTE 1"
# Drum bond lands (#2360) are made to fit the 5/16 drilled MHA-DT-01 bore
# (owner ruling 2026-11-24, fit audit Q13): size prints REF, note 3 states
# acceptance. The collar span is made to fit MHA-DT-33 (size REF, note 2).
# COLLAR_CLEARANCE is analysis data, not printed.
COLLAR_CLEARANCE = (
    COLLAR_BORE + COLLAR_BORE_BAND[1] - (SHAFT_DIA + SHAFT_DIA_BAND[0]),
    COLLAR_BORE + COLLAR_BORE_BAND[0] - (SHAFT_DIA + SHAFT_DIA_BAND[1]),
)
# Both bond lands reference note 3 so the LOCTITE grade and clearance stay in
# one place rather than crowding the back land's narrow pocket.
BOND_CALLOUT = "SEE NOTE 3"
# The collar span's block is a narrow "(Ø.3125)" over the front journal tag's
# two-row "SEE / NOTE n", so it fits between the pin hole and the neck.
SPAN_CALLOUT = "SEE\nNOTE 2"
# Bonded joints state diametral clearance on the sheet (rule 23): bond lands
# via note 3 (BOND_FIT_CLEARANCE), and head cross bore via callout (.2510
# reamed with no band, fit audit F14, clearance .0010-.0035 for Loctite 638).
BOND_CLEARANCE = BOND_FIT_CLEARANCE
CROSSROD_CLEARANCE = (CROSSROD_MIN_CLEARANCE, CROSSROD_MAX_CLEARANCE)
CROSS_HOLE_CALLOUT = (
    f"REAM THRU; {CROSSROD_NUMBER} ROD ENTERS BY HAND;\n"
    f"BOND {RETAINING_COMPOUND}, CLEARANCE "
    f"{_inch(CROSSROD_CLEARANCE[0])}-{_inch(CROSSROD_CLEARANCE[1])}"
)
# Notes block ending ~14 mm left of the title block (x=0.216); a leadered
# SPAN_TAGS tag identifies the front journal, the second span of the 2X
# journal callout, on the view.
# #4713: the back end is cut to fit and domed at assembly, as MHA-DT-13's
# ends (dt_cylinder_gear_shaft_notes: the supply note, its link on the length
# and dome callouts): note 4 carries the supply length, the dome root's
# (8.82) REF carries the cut-to-fit rule, and it and the SR.27 link note 4.
SUPPLY_NOTE_NUMBER = 4
SUPPLY_NOTE_LINK = f"SEE NOTE {SUPPLY_NOTE_NUMBER}"
LENGTH_CALLOUT = (
    f"CUT TO FIT: DOME ROOT AT BACK\n{STRAP_NUMBER} OUTER FACE, {SUPPLY_NOTE_LINK}"
)
DOME_CALLOUT = SUPPLY_NOTE_LINK
SHEET_NOTES = (
    f"1. JOURNALS (2X): TURN LAST TO THE MEASURED {STRAP_NUMBER} STRAP BORES,\n"
    f"   CLEARANCE {_inch(JOURNAL_CLEARANCE[0])}-{_inch(JOURNAL_CLEARANCE[1])}; "
    f"{DRUM_NUMBER} DRUM SLIDES OVER BOTH.\n"
    f"2. SPAN: TURN TO {COLLAR_NUMBER} COLLAR BORE: SLIDES ON BY HAND.\n"
    f"3. LANDS: TURN TO {DRUM_NUMBER} DRUM, {RETAINING_COMPOUND}, CLEARANCE "
    f"{_inch(BOND_CLEARANCE[0])}-{_inch(BOND_CLEARANCE[1])}.\n"
    f"{SUPPLY_NOTE_NUMBER}. SUPPLY {SUPPLY_LEN / 25.4:.2f} MIN LONG; "
    "CUT TO FIT AND DOME AT ASSEMBLY."
)
# Under the property-linked inside-corner note (top-left at y 0.060).
NOTES_XY = (0.020, 0.052)

# #2378: MHA-DT-22's 1/16 spring-pin hole is match-drilled at assembly through
# MHA-DT-33's pre-drilled guide hole (MHA-DT-00 step 11A) instead of pre-drilling
# both parts to +/-.005. Kept to two word lines (rule 7); the pin drive-fit
# acceptance lives on MHA-DT-00 step 11. Kept in the drawing module so
# dt_pinion_arbor_pin_spec (imported by build_dt_pinion_arbor) stays unchanged.
_PIN_HOLE_CALLOUT = (
    f"1/16 MATCH-DRILL THRU\nAT ASSEMBLY IN {COLLAR_NUMBER}"
)

# Feature-export declarations in model frame (+Z turning axis, head toward -Z,
# stations from head rear face z = HEAD_REAR_Z, cross holes along model Y).
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_pinion_arbor"
_GEOM = "dt_pinion_arbor_geometry"
_PINSPEC = "dt_pinion_arbor_pin_spec"
_FRAME = ("build_dt_pinion_arbor", "__frame__")
_REAR = ((_GEOM, "HEAD_REAR_Z"),)
# The sheet's unit and printed places every printed band reads.
_PRINT = ((_GEOM, "UNIT"), ("dt_pinion_arbor_notes", "DRAWING_PRECISION_BY_NAME"))
_HEAD_CAP_CENTER_Z = HEAD_FRONT_Z - HEAD_CAP_SAG + HEAD_CAP_R
_BACK_CAP_CENTER_Z = SHAFT_LEN + BACK_CAP_SAG - BACK_CAP_R


def _xx(value: float, name: str) -> list[float]:
    """``value``'s printed limits at the places the sheet prints ``name`` at."""
    return limits(value, _P[name], unit=UNIT)


part_metadata(
    model_sources=(
        _FRAME,
        (_GEOM, "SHAFT_DIA"),
        (_GEOM, "SHAFT_LEN"),
        (_GEOM, "HEAD_REAR_Z"),
        (_GEOM, "HEAD_FRONT_Z"),
    ),
    precision_sources=(("dt_pinion_arbor_notes", "DRAWING_PRECISION_BY_NAME"),),
)
requirement(
    "head_rear",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), HEAD_REAR_Z),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": HEAD_REAR_Z}, _REAR),
        "outward": ([0.0, 0.0, 1.0], (_FRAME,)),
    },
)
requirement(
    "head",
    kind="outside_cylinder",
    faces=(CylinderFace(HEAD_DIA),),
    requirements=("dia", "length"),
    fields={
        "at": ([0.0, 0.0, HEAD_REAR_Z], _REAR),
        "axis": ([0.0, 0.0, -1.0], (_FRAME,)),
        "dia": (_xx(HEAD_DIA, "HeadDia"), ((_GEOM, "HEAD_DIA"), *_PRINT)),
        "nominal_dia": (HEAD_DIA, ((_GEOM, "HEAD_DIA"),)),
        "length": (_xx(HEAD_LEN, "HeadLen"), ((_GEOM, "HEAD_LEN"), *_PRINT)),
        "length_nominal": (HEAD_LEN, ((_GEOM, "HEAD_LEN"),)),
    },
    precision={"dia": _P["HeadDia"], "length": _P["HeadLen"]},
)
requirement(
    "head_crown",
    kind="arc",
    faces=(SphereFace(2.0 * HEAD_CAP_R, (0.0, 0.0, _HEAD_CAP_CENTER_Z)),),
    requirements=("radius",),
    fields={
        "center": (
            [0.0, 0.0, _HEAD_CAP_CENTER_Z],
            ((_GEOM, "HEAD_FRONT_Z"), (_GEOM, "HEAD_CAP_R"), (_GEOM, "HEAD_CAP_SAG")),
        ),
        "axis": ([1.0, 0.0, 0.0], (_FRAME,)),
        "apex": ([0.0, 0.0, -1.0], (_FRAME,)),
        "radius": (_xx(HEAD_CAP_R, "HeadCapR"), ((_GEOM, "HEAD_CAP_R"), *_PRINT)),
        "radius_nominal": (HEAD_CAP_R, ((_GEOM, "HEAD_CAP_R"),)),
        "height_ref": (HEAD_CAP_SAG, ((_GEOM, "HEAD_CAP_SAG"),)),
    },
    precision={"radius": _P["HeadCapR"]},
)
requirement(
    "neck",
    kind="outside_cylinder",
    faces=(CylinderFace(NECK_DIA),),
    requirements=("dia", "length"),
    fields={
        "at": ([0.0, 0.0, HEAD_REAR_Z], _REAR),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (_xx(NECK_DIA, "NeckDia"), ((_GEOM, "NECK_DIA"), *_PRINT)),
        "nominal_dia": (NECK_DIA, ((_GEOM, "NECK_DIA"),)),
        "length": (_xx(NECK_LEN, "NeckLen"), ((_GEOM, "NECK_LEN"), *_PRINT)),
        "length_nominal": (NECK_LEN, ((_GEOM, "NECK_LEN"),)),
    },
    precision={"dia": _P["NeckDia"], "length": _P["NeckLen"]},
)
# The non-journal, non-bond-land Ø5/16 span (the collar span, note 2, made
# to fit MHA-DT-33). ``dia`` holds the analysis band (SHAFT_DIA_BAND) for the
# traveler; bond-land clearance data (note 3) is recorded here too.
requirement(
    "shaft",
    kind="outside_cylinder",
    faces=(CylinderFace(SHAFT_DIA, contains_z_mm=COLLAR_SPAN_DIA_Z),),
    requirements=("dia", "collar_acceptance"),
    fields={
        "at": ([0.0, 0.0, NECK_END_Z], ((_GEOM, "NECK_END_Z"),)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (
            limits(SHAFT_DIA, _P["BondZoneDia"], SHAFT_DIA_BAND, unit=UNIT),
            ((_GEOM, "SHAFT_DIA"), (_GEOM, "SHAFT_DIA_BAND"), *_PRINT),
        ),
        "nominal_dia": (SHAFT_DIA, ((_GEOM, "SHAFT_DIA"),)),
        "length_nominal": (
            SHAFT_LEN - NECK_END_Z,
            ((_GEOM, "SHAFT_LEN"), (_GEOM, "NECK_END_Z")),
        ),
        "collar_clearance": (list(COLLAR_CLEARANCE), ((_SELF, "COLLAR_CLEARANCE"),)),
        "collar_mates": (COLLAR_NUMBER, (("dt_pinion_arbor_collar_spec", "COLLAR_NUMBER"),)),
        "collar_acceptance": (
            SHEET_NOTES.split("\n2. ")[1].split("\n")[0],
            ((_SELF, "SHEET_NOTES"),),
        ),
        "bond_clearance": (list(BOND_CLEARANCE), ((_SELF, "BOND_CLEARANCE"),)),
        "bond_mates": (DRUM_NUMBER, (("dt_pinion_arbor_spec", "DRUM_NUMBER"),)),
    },
    precision={"dia": _P["BondZoneDia"]},
)
# Journals: made-to-fit acceptance in MHA-DT-14 strap bores (note 1); ``dia``
# holds the modeled analysis band, stations at .XX from head rear face.  The
# back land runs out at the cut-to-fit dome root (#4713, back_crown).
requirement(
    "front_journal",
    kind="journal",
    faces=(surface_finish_by_key(SURFACE_FINISHES, "front_journal").face,),
    requirements=("diametral_clearance", "station", "end_station", "finish_ra"),
    fields={
        "at": ([0.0, 0.0, FRONT_JOURNAL_Z], ((_GEOM, "FRONT_JOURNAL_Z"),)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (
            limits(SHAFT_DIA, _P["BackJournalDia"], JOURNAL_DIA_BAND, unit=UNIT),
            ((_GEOM, "SHAFT_DIA"), (_GEOM, "JOURNAL_DIA_BAND"), *_PRINT),
        ),
        "nominal_dia": (SHAFT_DIA, ((_GEOM, "SHAFT_DIA"),)),
        "station": (
            _xx(FRONT_JOURNAL_FROM_HEAD_REAR, "FrontJournalFromHeadRear"),
            ((_GEOM, "FRONT_JOURNAL_FROM_HEAD_REAR"), *_PRINT),
        ),
        "station_nominal": (
            FRONT_JOURNAL_FROM_HEAD_REAR,
            ((_GEOM, "FRONT_JOURNAL_FROM_HEAD_REAR"),),
        ),
        "station_from": ("head_rear", _REAR),
        "end_station": (
            _xx(FRONT_JOURNAL_END_FROM_HEAD_REAR, "FrontJournalEndFromHeadRear"),
            ((_GEOM, "FRONT_JOURNAL_END_FROM_HEAD_REAR"), *_PRINT),
        ),
        "end_station_nominal": (
            FRONT_JOURNAL_END_FROM_HEAD_REAR,
            ((_GEOM, "FRONT_JOURNAL_END_FROM_HEAD_REAR"),),
        ),
        "finish_ra": (
            surface_finish_by_key(SURFACE_FINISHES, "front_journal").roughness_um,
            (("dt_pinion_arbor_spec", "SURFACE_FINISHES"),),
        ),
        "diametral_clearance": (list(JOURNAL_CLEARANCE), ((_SELF, "JOURNAL_CLEARANCE"),)),
        "mates": (STRAP_NUMBER, (("dt_pinion_arbor_spec", "STRAP_NUMBER"),)),
    },
    precision={
        "dia": _P["BackJournalDia"],
        "station": _P["FrontJournalFromHeadRear"],
        "end_station": _P["FrontJournalEndFromHeadRear"],
        "finish_ra": 1,
    },
)
requirement(
    "back_journal",
    kind="journal",
    faces=(surface_finish_by_key(SURFACE_FINISHES, "back_journal").face,),
    requirements=("diametral_clearance", "station", "finish_ra"),
    fields={
        "at": ([0.0, 0.0, BACK_JOURNAL_Z], ((_GEOM, "BACK_JOURNAL_Z"),)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (
            limits(SHAFT_DIA, _P["BackJournalDia"], JOURNAL_DIA_BAND, unit=UNIT),
            ((_GEOM, "SHAFT_DIA"), (_GEOM, "JOURNAL_DIA_BAND"), *_PRINT),
        ),
        "nominal_dia": (SHAFT_DIA, ((_GEOM, "SHAFT_DIA"),)),
        "station": (
            _xx(BACK_JOURNAL_FROM_HEAD_REAR, "BackJournalFromHeadRear"),
            ((_GEOM, "BACK_JOURNAL_FROM_HEAD_REAR"), *_PRINT),
        ),
        "station_nominal": (
            BACK_JOURNAL_FROM_HEAD_REAR,
            ((_GEOM, "BACK_JOURNAL_FROM_HEAD_REAR"),),
        ),
        "station_from": ("head_rear", _REAR),
        "runs_out_at": ("back_crown", ((_GEOM, "SHAFT_LEN"),)),
        "end_station_ref": (BACK_RIM_FROM_HEAD_REAR, ((_GEOM, "BACK_RIM_FROM_HEAD_REAR"),)),
        "finish_ra": (
            surface_finish_by_key(SURFACE_FINISHES, "back_journal").roughness_um,
            (("dt_pinion_arbor_spec", "SURFACE_FINISHES"),),
        ),
        "diametral_clearance": (list(JOURNAL_CLEARANCE), ((_SELF, "JOURNAL_CLEARANCE"),)),
        "mates": (STRAP_NUMBER, (("dt_pinion_arbor_spec", "STRAP_NUMBER"),)),
    },
    precision={
        "dia": _P["BackJournalDia"],
        "station": _P["BackJournalFromHeadRear"],
        "finish_ra": 1,
    },
)
requirement(
    "bond_relief",
    kind="relief",
    faces=(CylinderFace(BOND_RELIEF_DIA),),
    requirements=("dia", "station", "end_station"),
    fields={
        "at": ([0.0, 0.0, BOND_RELIEF_Z], ((_GEOM, "BOND_RELIEF_Z"),)),
        "axis": ([0.0, 0.0, 1.0], (_FRAME,)),
        "dia": (_xx(BOND_RELIEF_DIA, "BondReliefDia"), ((_GEOM, "BOND_RELIEF_DIA"), *_PRINT)),
        "nominal_dia": (BOND_RELIEF_DIA, ((_GEOM, "BOND_RELIEF_DIA"),)),
        "station": (
            _xx(BOND_RELIEF_FROM_HEAD_REAR, "BondReliefFromHeadRear"),
            ((_GEOM, "BOND_RELIEF_FROM_HEAD_REAR"), *_PRINT),
        ),
        "station_nominal": (BOND_RELIEF_FROM_HEAD_REAR, ((_GEOM, "BOND_RELIEF_FROM_HEAD_REAR"),)),
        "station_from": ("head_rear", _REAR),
        "end_station": (
            _xx(BOND_RELIEF_BACK_FROM_HEAD_REAR, "BondReliefBackFromHeadRear"),
            ((_GEOM, "BOND_RELIEF_BACK_FROM_HEAD_REAR"), *_PRINT),
        ),
        "end_station_nominal": (
            BOND_RELIEF_BACK_FROM_HEAD_REAR,
            ((_GEOM, "BOND_RELIEF_BACK_FROM_HEAD_REAR"),),
        ),
    },
    precision={
        "dia": _P["BondReliefDia"],
        "station": _P["BondReliefFromHeadRear"],
        "end_station": _P["BondReliefBackFromHeadRear"],
    },
)
# The SR.27 back dome (#4713): turned at assembly once the back end is cut to
# fit, its root at the back MHA-DT-14's outer face.  The root's station from
# the head rear face prints as a REF; the supply length is note 4's.
requirement(
    "back_crown",
    kind="arc",
    faces=(SphereFace(2.0 * BACK_CAP_R, (0.0, 0.0, _BACK_CAP_CENTER_Z)),),
    requirements=("radius", "supply_length_min"),
    fields={
        "center": (
            [0.0, 0.0, _BACK_CAP_CENTER_Z],
            ((_GEOM, "SHAFT_LEN"), (_GEOM, "BACK_CAP_R"), (_GEOM, "BACK_CAP_SAG")),
        ),
        "axis": ([1.0, 0.0, 0.0], (_FRAME,)),
        "apex": ([0.0, 0.0, 1.0], (_FRAME,)),
        "radius": (_xx(BACK_CAP_R, "BackCapR"), ((_GEOM, "BACK_CAP_R"), *_PRINT)),
        "radius_nominal": (BACK_CAP_R, ((_GEOM, "BACK_CAP_R"),)),
        "height_ref": (BACK_CAP_SAG, ((_GEOM, "BACK_CAP_SAG"),)),
        "rim_station_ref": (BACK_RIM_FROM_HEAD_REAR, ((_GEOM, "BACK_RIM_FROM_HEAD_REAR"),)),
        "rim_station_from": ("head_rear", _REAR),
        "supply_length_min": (
            SUPPLY_LEN,
            ((_GEOM, "SUPPLY_LEN"), (_SELF, "SHEET_NOTES")),
        ),
        "made_at": ("assembly", ((_SELF, "SHEET_NOTES"),)),
        "length_callout": (LENGTH_CALLOUT, ((_SELF, "LENGTH_CALLOUT"),)),
        "callout": (DOME_CALLOUT, ((_SELF, "DOME_CALLOUT"),)),
        "overall_ref": (OVERALL_LEN, ((_GEOM, "OVERALL_LEN"),)),
    },
    precision={"radius": _P["BackCapR"], "supply_length_min": 2},
)
# Reamed head crossrod bore along model Y (.2510 reamer, no band, fit audit
# F14; bonded to MHA-DT-15 with clearance on callout). ``dia`` holds the
# reamer's analysis band for the traveler.
requirement(
    "cross_hole",
    kind="hole",
    faces=(CylinderFace(CROSS_HOLE_DIA),),
    requirements=("dia", "thru", "process", "mates", "bond_clearance", "station"),
    fields={
        "at": (
            [0.0, -HEAD_DIA / 2.0, HEAD_CENTER_Z],
            ((_GEOM, "HEAD_CENTER_Z"), (_GEOM, "HEAD_DIA")),
        ),
        "axis": ([0.0, 1.0, 0.0], (_FRAME, ("build_dt_pinion_arbor", "build"))),
        "dia": (
            limits(CROSS_HOLE_DIA, _P["CrossHoleDia"], CROSS_HOLE_DIA_BAND, unit=UNIT),
            ((_GEOM, "CROSS_HOLE_DIA"), (_GEOM, "CROSS_HOLE_DIA_BAND"), *_PRINT),
        ),
        "nominal_dia": (CROSS_HOLE_DIA, ((_GEOM, "CROSS_HOLE_DIA"),)),
        "thru": (True, ((_SELF, "CROSS_HOLE_CALLOUT"),)),
        "process": ("ream", ((_SELF, "CROSS_HOLE_CALLOUT"),)),
        "callout": (CROSS_HOLE_CALLOUT, ((_SELF, "CROSS_HOLE_CALLOUT"),)),
        "mates": (CROSSROD_NUMBER, (("dt_pinion_arbor_spec", "CROSSROD_NUMBER"),)),
        "bond_clearance": (
            list(CROSSROD_CLEARANCE),
            ((_SELF, "CROSSROD_CLEARANCE"), (_SELF, "CROSS_HOLE_CALLOUT")),
        ),
        "station": (
            _xx(CROSS_HOLE_STATION, "CrossHoleFromHeadRear"),
            ((_GEOM, "CROSS_HOLE_STATION"), *_PRINT),
        ),
        "station_nominal": (CROSS_HOLE_STATION, ((_GEOM, "CROSS_HOLE_STATION"),)),
        "station_from": ("head_rear", _REAR),
    },
    precision={"dia": _P["CrossHoleDia"], "station": _P["CrossHoleFromHeadRear"]},
)
# The MHA-DT-33 collar's 1/16 spring-pin hole, on the crossrod's axis so one
# hold serves both cross holes.
requirement(
    "pin_hole",
    kind="hole",
    faces=(CylinderFace(_PIN_HOLE_DIA),),
    requirements=("dia", "thru", "station"),
    fields={
        "at": ([0.0, -SHAFT_DIA / 2.0, PIN_Z], ((_GEOM, "PIN_Z"), (_GEOM, "SHAFT_DIA"))),
        "axis": ([0.0, 1.0, 0.0], (_FRAME, ("build_dt_pinion_arbor", "build"))),
        "dia": (
            limits(_PIN_HOLE_DIA, _P["PinHoleDia"], _PIN_HOLE_DIA_BAND, unit=UNIT),
            ((_PINSPEC, "PIN_HOLE_DIA"), (_PINSPEC, "PIN_HOLE_DIA_BAND"), *_PRINT),
        ),
        "nominal_dia": (_PIN_HOLE_DIA, ((_PINSPEC, "PIN_HOLE_DIA"),)),
        "thru": (True, ((_SELF, "_PIN_HOLE_CALLOUT"),)),
        "process": ("drill", ((_SELF, "_PIN_HOLE_CALLOUT"),)),
        "made_at": ("assembly", ((_SELF, "_PIN_HOLE_CALLOUT"),)),
        "callout": (_PIN_HOLE_CALLOUT, ((_SELF, "_PIN_HOLE_CALLOUT"),)),
        "mates": (_PIN_NUMBER, ((_PINSPEC, "PIN_NUMBER"),)),
        "station": (
            _xx(PIN_STATION_FROM_HEAD_REAR, "PinStationFromHeadRear"),
            ((_GEOM, "PIN_STATION_FROM_HEAD_REAR"), *_PRINT),
        ),
        "station_nominal": (
            PIN_STATION_FROM_HEAD_REAR,
            ((_GEOM, "PIN_STATION_FROM_HEAD_REAR"),),
        ),
        "station_from": ("head_rear", _REAR),
    },
    precision={"dia": _P["PinHoleDia"], "station": _P["PinStationFromHeadRear"]},
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_pinion_arbor"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"], pdf=SPEC.outputs["pdf"], png=SPEC.outputs["png"]
)
SLDDRW, PDF, PNG = OUTPUTS.slddrw, OUTPUTS.pdf, OUTPUTS.png
SHEET_SCALE = (1.0, 1.0)
# #1038 re-pitch: shifted left by 5.334 mm so the head end and detail A fence
# stay fixed while the longer shaft extends further left.  #4713: shifted
# right by half the 13.41 mm the cut-to-fit back end shortened the arbor
# (253.868 -> 240.461 overall), so the head end and detail A stay put again.
PRINCIPAL_CENTER = (0.201374, 0.170)
ISO_CENTER = (0.365, 0.225)
DETAIL_CENTER = (0.165, 0.235)
DETAIL_SCALE = (2, 1)
DETAIL_RADIUS_MM = 15.0
DETAIL_RATIO = DETAIL_SCALE[0] / DETAIL_SCALE[1]
# Detail A's crop circle on the sheet: the 15 mm fence round the head centre,
# enlarged 2:1.
DETAIL_CROP_RADIUS = DETAIL_RATIO * DETAIL_RADIUS_MM / 1000.0
# Detail A is a cropped 2:1 *Top model view (not a native detail view, which
# refused dimension moves and feature imports on this arbor), turned to match
# the profile, centered on DETAIL_CENTER, and cropped by a sketch circle.
DETAIL_LETTER = "A"
# A model view has no native label the API can show, so the label is a note
# the view owns, in the native detail label's words.
DETAIL_LABEL_TEXT = (
    f"DETAIL {DETAIL_LETTER}\nSCALE {DETAIL_SCALE[0]} : {DETAIL_SCALE[1]}"
)
# The label sits centred under the crop circle, its top edge this far below
# it: clear of the HeadLen text that rides the circle's lower edge.
DETAIL_LABEL_DROP = 0.012
DETAIL_LABEL_XY = (
    DETAIL_CENTER[0],
    DETAIL_CENTER[1] - DETAIL_CROP_RADIUS - DETAIL_LABEL_DROP,
)
# Half-width of the 32 mm detail label used for neighbor clearance checks.
DETAIL_LABEL_HALF_WIDTH = 0.017
# "A" label sits on the profile axis just right of the detail fence circle.
DETAIL_LETTER_OFFSET = (DETAIL_RADIUS_MM / 1000.0 + 0.006, 0.0)
# swCropViewErrors_e.swCropViewErrors_NoError
CROP_NO_ERROR = 1
# Deterministic short-break cut across the neck in Detail A (#2715, #3400).
# SolidWorks' jagged Crop2 outline randomises its polyline on every build,
# breaking PDF determinism and machinist-review caching.  Instead we crop
# outline-free (CropViewJaggedOutline=False, CropViewNoOutline=True) at the
# neck's cut station and sketch a fixed deterministic zigzag break polyline
# between the cut top and bottom neck edges, so nothing crosses the Ø.41,
# (.12) or HeadLen lines and the neck cut never reads as a domed end.
DETAIL_NECK_HALF_H_M = DETAIL_RATIO * NECK_DIA / 2000.0
DETAIL_BREAK_AMPLITUDE_M = 0.0008  # 1.6 mm peak-to-peak zigzag inside the crop
DETAIL_BREAK_SEGMENTS = 6
DETAIL_BREAK_X = (
    DETAIL_CENTER[0]
    - (DETAIL_CROP_RADIUS**2 - DETAIL_NECK_HALF_H_M**2) ** 0.5
    - DETAIL_BREAK_AMPLITUDE_M
)
# The head centre must land within 0.1 mm of DETAIL_CENTER after the move
# (draw_post_mount_screw's tip-view tolerance).
DETAIL_POSITION_TOL_M = 1e-4
# The detail's model axis must run the profile's way on the sheet.
DETAIL_AXIS_MIN_DOT = 0.999
# A note that lands more than this off its centring target did not move.
NOTE_CENTRING_TOL_M = 0.001
NOTE_CENTRING_PASSES = 2
# The head diameter lives in an end-on Front-plane profile sketch, so the
# end-on donor imports it and it moves onto the 1:1 profile.  The Ø5/16 is
# dimensioned on the profile itself, from the bond zone's flank.  The neck
# diameter is imported straight into detail A (see DETAIL_KEEP).
DONOR_KEEP = {
    "HeadDia": (0.030, 0.215),
}
# 1:1 profile with head right: model z -> sheet x. Journal ends print as
# stations from the head rear face below the shaft; 2X journal diameter and
# both Ra symbols sit above. View anchor sits 0.625 mm aft of crown-to-crown
# midpoint to match SolidWorks' extent centering (#1685).
MODEL_Z_AT_SHEET_ORIGIN_X = HEAD_FRONT_Z - HEAD_CAP_SAG + OVERALL_LEN / 2.0 + 0.625


def _sheet_x(model_z: float) -> float:
    return PRINCIPAL_CENTER[0] - (model_z - MODEL_Z_AT_SHEET_ORIGIN_X) / 1000.0


# Back journal Ra symbol sits above the land's head-side end (under the raised
# back journal diameter) so its leader clears the lower station witnesses.
RA_ARROW_FROM_HEAD_END = 2.0
RA_SYMBOL_OFFSET = 0.0033
RA_SHOULDER = RA_SYMBOL_OFFSET + RA_ARROW_FROM_HEAD_END / 1000.0
# #1038 delegated ruling (a): front journal crown end prints as a 2.61 station
# below the shaft, so the front Ra symbol sits above the land at the same
# height as the back one, clear of the collar-pin leader and bond-zone line.
FRONT_RA_ARROW_FROM_CROWN_END = 2.0
FRONT_RA_ARROW_Z = FRONT_JOURNAL_Z + JOURNAL_LEN - FRONT_RA_ARROW_FROM_CROWN_END
FRONT_RA_XY = (_sheet_x(FRONT_RA_ARROW_Z) + RA_SYMBOL_OFFSET, 0.179)
BACK_RA_XY = (
    _sheet_x(BACK_JOURNAL_Z + RA_ARROW_FROM_HEAD_END) + RA_SHOULDER,
    0.179,
)
# Rendered extent of Ra 1.6 symbol about insertion point (left, right, top).
RA_SYMBOL_EXTENT = (-0.0019, 0.0151, 0.0062)
FLANK_SIGN = {"lower": -1.0, "upper": 1.0}
# A leadered SEE NOTE tag identifies the second span of the 2X journal
# diameter (the front journal) in its open pocket below the shaft; leader
# lands just right of the text so it attaches cleanly on the right side.
# key -> (landing z, text, top-left xy).
SPAN_TAG_ROW_WIDTH = 0.0147  # "NOTE n", six capitals at ~2.45 mm
SPAN_TAG_TOP_Y = 0.158
SPAN_TAG_HEIGHT = 0.0112  # two rows, 5.6 mm apart
SPAN_TAG_INSET = 0.002
SPAN_TAG_LEADER_GAP = 0.001


def _model_z(sheet_x: float) -> float:
    """Model z of a profile sheet x (the inverse of _sheet_x)."""
    return MODEL_Z_AT_SHEET_ORIGIN_X - (sheet_x - PRINCIPAL_CENTER[0]) * 1000.0


def _span_tag(crown_side_z: float, text: str) -> tuple[float, str, tuple[float, float]]:
    left = _sheet_x(crown_side_z) + SPAN_TAG_INSET
    landing_x = left + SPAN_TAG_ROW_WIDTH + SPAN_TAG_LEADER_GAP
    return (_model_z(landing_x), text, (left, SPAN_TAG_TOP_Y))


SPAN_TAGS = {
    "front_journal": _span_tag(FRONT_JOURNAL_Z + JOURNAL_LEN, "SEE\nNOTE 1"),
}
# Back journal's 2X diameter (#1038) is measured at a short witness inset from
# the land's crown end, now the dome root (#4713), line 1 mm off so extensions
# stay short; text hangs right of the line. Covers both journals since the
# front journal pocket is too tight.
JOURNAL_DIA_POINT_FROM_CROWN_END = 2.0
JOURNAL_DIA_LINE_OFFSET = 0.001
BACK_JOURNAL_DIA_POINT_X = _sheet_x(SHAFT_LEN - JOURNAL_DIA_POINT_FROM_CROWN_END)
# Back journal diameter sits above the shaft (clear of the lower witnesses;
# nothing else rises from the back end), high enough for the back Ra symbol
# beneath it.
BACK_JOURNAL_TEXT_X = BACK_JOURNAL_DIA_POINT_X + JOURNAL_DIA_LINE_OFFSET
BACK_JOURNAL_DIA_Y = 0.1953
# Callout text metrics (m): 5.6 mm line pitch, ~2.75 mm char width; each added
# line grows a centered block by 2.8 mm top and bottom.
CALLOUT_LINE_PITCH = 0.0056
CALLOUT_CHAR_ADVANCE = 0.00275


def _callout_width(callout: str) -> float:
    """Estimated width of a callout's widest line."""
    return CALLOUT_CHAR_ADVANCE * max(
        len(line.replace("<MOD-DIAM>", "Ø ")) for line in callout.split("\n")
    )


def _diameter_block_size(callout: str) -> tuple[float, float]:
    """(width, height) of a two-place Ø value under ``callout``'s lines."""
    width, height = DIAMETER_BLOCK_SIZE
    lines = callout.count("\n")
    return (max(width, _callout_width(callout)), height + CALLOUT_LINE_PITCH * lines)


# Left-hung diameter text overhangs its dimension line by 1 mm.
JOURNAL_DIA_TEXT_OVERHANG = 0.001
# Front bond-land diameter (#1038) sits above the shaft, text hung left of its
# line between detail A's label and the front journal, with arrows inside so
# tails stay out of the lower station rows.
BOND_ZONE_LINE_X = _sheet_x(BOND_ZONE_DIA_Z) - JOURNAL_DIA_LINE_OFFSET
BOND_ZONE_TEXT_XY = (BOND_ZONE_LINE_X, 0.1865)
# Width of a four-place Ø value row (m), wider than the SEE NOTE 3 row below.
DIA_VALUE_ROW_WIDTH = 0.0313
BOND_ZONE_BLOCK_LEFT_X = BOND_ZONE_LINE_X - DIA_VALUE_ROW_WIDTH
# Back bond-land diameter hangs below the shaft between the 6.80 and 8.25
# witnesses, text hung left of its line, arrows inside.
BACK_BOND_LINE_X = _sheet_x(BACK_BOND_DIA_Z) - JOURNAL_DIA_LINE_OFFSET
BACK_BOND_TEXT_XY = (BACK_BOND_LINE_X, 0.1545)
# The collar span's diameter hangs below the shaft, text right of its line
# (SolidWorks hangs a diameter's text on the side of its line away from the
# measured point: rounds 4 and 5 of fan-out dt-fab-3, the bond lands'
# left-hung and the back land's right-hung blocks), head side of the collar
# pin hole and short of the neck-end witness.  #4713: the back stub that
# carried its 2X diameter went with the cut-to-fit back end; the REF
# "(Ø.3125)" over "SEE / NOTE 2" block, ~20 mm, fits where round 4's banded
# 32 mm one did not.
COLLAR_SPAN_LINE_X = _sheet_x(COLLAR_SPAN_DIA_Z) + JOURNAL_DIA_LINE_OFFSET
COLLAR_SPAN_TEXT_XY = (COLLAR_SPAN_LINE_X, 0.1545)
# Reference sketches for the bond zone, back bond land and collar span end on
# short construction witnesses on the lower Ø5/16 outline. Recolor them black
# in the view so gray construction ink does not read as a break in the
# silhouette. Drum station sketch stays hidden (UNPRINTED_DIMENSIONS).
REFERENCE_WITNESS_COLOR = 0  # COLORREF black, the outline's colour.
REFERENCE_WITNESSES = {
    "BondZoneReference": (BOND_ZONE_DIA_Z, BOND_ZONE_DIA_Z + BOND_ZONE_WITNESS_LEN),
    "BackBondReference": (BACK_BOND_DIA_Z, BACK_BOND_DIA_Z + BOND_ZONE_WITNESS_LEN),
    "CollarSpanReference": (COLLAR_SPAN_DIA_Z, COLLAR_SPAN_DIA_Z + SPAN_WITNESS_LEN),
}
# Back-dome height reference (.05) hangs below the back end, its witnesses on
# the dome root's and apex's own (the (8.82) and overall rows'), text left of
# the root and under the SR.27 and its note link, so nothing rises beside the
# 2X journal diameter's line 2 mm inside the root.
BACK_RIM_X = _sheet_x(SHAFT_LEN)
BACK_CAP_SAG_TEXT_XY = (BACK_RIM_X - 0.0253, 0.120)
SW_SEL_EXT_SKETCH_SEGS = 24  # swSelectType_e.swSelEXTSKETCHSEGS
REFERENCE_WITNESS_LEN_TOL = 0.01  # mm; the witnesses are fully defined sketch lengths
# Raster check threshold: verify the black silhouette stays unbroken over each
# recolored witness (gray construction ink reads ~107-128 vs black 0).
OUTLINE_DARK_MAX = 60
OUTLINE_CORE_ROWS = 2
OUTLINE_SEARCH_ROWS = 6
# Rendered width and height of a two-place diameter callout block (m).
DIAMETER_BLOCK_SIZE = (0.027, 0.014)
# Collar pin hole callout (1/16 DRILL THRU under title-block DRILLED HOLES, no
# own band; drive fit per fit audit F15). Positioned from widest-line width so
# the leader bend sits PIN_HOLE_LEADER_RUN left of the hole, sloping cleanly
# clear of the 38.0 witness and detail A's view box.
PIN_HOLE_CALLOUT = _PIN_HOLE_CALLOUT
PIN_HOLE_CALLOUT_ADVANCE = 0.00267
PIN_HOLE_CALLOUT_CENTRE_DX = 0.00075
PIN_HOLE_LEADER_ARROW_DX = -0.0004
PIN_HOLE_LEADER_RUN = 0.0085
# The widest row sets the underline.
PIN_HOLE_CALLOUT_WIDTH = PIN_HOLE_CALLOUT_ADVANCE * max(
    len(row) for row in PIN_HOLE_CALLOUT.splitlines()
)
PIN_HOLE_CALLOUT_X = (
    _sheet_x(PIN_Z)
    + PIN_HOLE_LEADER_ARROW_DX
    - PIN_HOLE_LEADER_RUN
    - PIN_HOLE_CALLOUT_WIDTH / 2.0
    - PIN_HOLE_CALLOUT_CENTRE_DX
)
# Force arrows inside on spans where outside tails would crowd adjacent lines.
ARROWS_INSIDE = (
    "PinStationFromHeadRear",
    "BondZoneDia",
    "BackBondDia",
    "CollarSpanDia",
    # Keep BondReliefDia arrows inside (#2360, #2613) so tails stay clear of
    # station rows; the two 3.6 mm arrowheads meet nose-to-nose across 7.1 mm.
    "BondReliefDia",
)
# Bond relief (#2360): both shoulder stations run from the head rear face
# below the shaft (#1038 delegated ruling (b)). BondReliefDia hangs below the
# shaft from a 1 mm witness on the relief floor (#2613), clear of both
# shoulder witnesses.
RELIEF_BACK_STATION_TEXT_XY = (0.160, 0.115)
RELIEF_STATION_TEXT_XY = (0.228, 0.1213)
RELIEF_FRONT_X = _sheet_x(BOND_RELIEF_Z)
RELIEF_BACK_X = _sheet_x(BOND_RELIEF_Z + BOND_RELIEF_LEN)
RELIEF_DIA_TEXT_EXTENT = (-0.0131, 0.0143)
RELIEF_DIA_POINT_FROM_FRONT = 14.5
RELIEF_DIA_LINE_OFFSET = RELIEF_DIA_POINT_FROM_FRONT / 1000.0 + JOURNAL_DIA_LINE_OFFSET
RELIEF_DIA_XY = (RELIEF_FRONT_X - RELIEF_DIA_LINE_OFFSET, 0.127)
PRINCIPAL_KEEP = {
    # #1038 delegated ruling (a): front journal crown-end station below shaft.
    "FrontJournalEndFromHeadRear": (0.273, 0.1306),
    "BondZoneDia": BOND_ZONE_TEXT_XY,
    "BackBondDia": BACK_BOND_TEXT_XY,
    "CollarSpanDia": COLLAR_SPAN_TEXT_XY,
    "BackJournalDia": (BACK_JOURNAL_TEXT_X, BACK_JOURNAL_DIA_Y),
    "BondReliefFromHeadRear": RELIEF_STATION_TEXT_XY,
    "BondReliefBackFromHeadRear": RELIEF_BACK_STATION_TEXT_XY,
    "BondReliefDia": RELIEF_DIA_XY,
    # y 0.140: its dimension line at ~0.1372, the top row under the shaft;
    # its head-end witness stops at ~0.1362, over the 2.61 row's text.
    "FrontJournalFromHeadRear": (0.283, 0.140),
    "BackJournalFromHeadRear": (0.160, 0.1087),
    # Right of the overall-length witness at the front crown apex (x 0.3215).
    "NeckLen": (0.340, 0.100),
    # #4713: the cut-to-fit dome root's (8.82) REF, its one-row callout under
    # it, left of the overall's text so the two never stack.
    "BackRimFromHeadRear": (0.150, 0.095),
    # Under the (8.82)'s two-row cut-to-fit callout, above the notes block.
    "OverallLen": (0.205, 0.074),
    "BackCapSagDim": BACK_CAP_SAG_TEXT_XY,
    # Radial leader down-left from the back dome, below the shaft axis and
    # clear of the (.05) height reference above it and the overall witnesses.
    "BackCapR": (BACK_RIM_X - 0.0353, 0.140),
    # Collar pin station and hole callout sit above the shaft (clear of lower
    # station spans); 2-row pin callout sits at y=0.2255 between detail A's
    # (.12) below and the cross-hole callout shoulder above.
    "PinStationFromHeadRear": (0.288, 0.207),
    "PinHoleDia": (PIN_HOLE_CALLOUT_X, 0.2255),
}
# Detail A neck diameter: line at x=0.140 keeps both witnesses inside the crop
# circle on the neck; text rides above-left of the circle.
NECK_DIA_XY = (0.140, 0.2575)
# Cross-hole station in detail A (#1685): text sits left of the head rear-face
# witness with 2.5 mm clearance.
CROSS_HOLE_STATION_TEXT_RIGHT = 0.0128
DETAIL_REAR_FACE_X = (
    DETAIL_CENTER[0] + DETAIL_RATIO * (HEAD_CENTER_Z - HEAD_REAR_Z) / 1000.0
)
CROSS_HOLE_STATION_TEXT_XY = (
    DETAIL_REAR_FACE_X - 0.0025 - CROSS_HOLE_STATION_TEXT_RIGHT,
    0.2163,
)
# Dimensions imported directly into detail A before any other view imports,
# since SolidWorks will not re-import a model dimension already on the sheet.
DETAIL_KEEP = {
    "HeadLen": (0.165, 0.201),
    # Aimed below the crown top corner so the arrow lands on the arc itself,
    # clear of CrossHoleDia and its leader.
    "HeadCapR": (0.205, 0.257),
    "HeadCapSagDim": (0.205, 0.210),
    # CrossHoleDia centered at x=0.269 above the hole, clear of SR.43 on the
    # left, the isometric note on the right, top border, and pin callout below.
    "CrossHoleDia": (0.269, 0.2533),
    # The hole's station rides under the head, its text left of the
    # rear-face witness and clear of the neck above and the head length below.
    "CrossHoleFromHeadRear": CROSS_HOLE_STATION_TEXT_XY,
    "NeckDia": NECK_DIA_XY,
}
# HeadDia sits inside detail A's fence between crown apex and fence circle so
# its witnesses stay inside the circle, with text above.
DIAMETER_POSITIONS = {
    "HeadDia": (0.32385, 0.192),
}
# NeckDia has no conflict-free lane on the 1:1 profile between the collar-pin
# witness and detail A's fence, so it prints in detail A (Main's ruling).
NECK_DIA_TEXT_BOX_FROM_POSITION = (-0.0156, 0.0115, -0.0028, 0.0007)


def _detail_x(model_z: float) -> float:
    """Sheet x of a model station inside detail A (head centre at its centre)."""
    return DETAIL_CENTER[0] + DETAIL_RATIO * (
        _sheet_x(model_z) - _sheet_x(HEAD_CENTER_Z)
    )


DIMENSION_CALLOUTS = {
    "CrossHoleDia": CROSS_HOLE_CALLOUT,
    "BackJournalDia": JOURNAL_CALLOUT,
    "BondZoneDia": BOND_CALLOUT,
    "BackBondDia": BOND_CALLOUT,
    "CollarSpanDia": SPAN_CALLOUT,
    "BackRimFromHeadRear": LENGTH_CALLOUT,
    "BackCapR": DOME_CALLOUT,
    "PinHoleDia": PIN_HOLE_CALLOUT,
}
# Printed in parentheses as references (dimension name -> native label).
# Rule 7: a length carries its value and band only, so none of these (nor
# the stations) carries words, but for the cut-to-fit dome root's link to
# note 4 (the dt_cylinder_gear_shaft precedent: its REF length carries its
# CUT TO FIT callout).  The drum station (2.40) no longer prints: it ends on
# no feature of this part and is MHA-DT-00's drum-station setting
# (dt_drum_station_setting_spec), an assembly instruction here.
REFERENCE_LENGTHS = {
    "HeadCapSagDim": "front-crown height reference",
    "BackCapSagDim": "back-dome height reference",
    "BackRimFromHeadRear": "cut-to-fit dome root reference",
    "OverallLen": "overall length reference",
}
# DrumStationFromHeadRear is an assembly setting (MHA-DT-00), not imported on
# this sheet; its sketch stays hidden and precision readback excludes it.
UNPRINTED_DIMENSIONS = frozenset({"DrumStationFromHeadRear"})
PRINTED_PRECISION_BY_NAME = {
    name: places
    for name, places in DRAWING_PRECISION_BY_NAME.items()
    if name not in UNPRINTED_DIMENSIONS
}
# The turning axis runs the full part and this far past each crown.
AXIS_OVERSHOOT_MM = 3.0
# Each land's Ra symbol hangs off its upper flank over the land, clear of the
# split-line rings at the land ends.
JOURNAL_FINISHES = {
    "front_journal": (FRONT_RA_ARROW_Z, FRONT_RA_XY, "upper"),
    "back_journal": (BACK_JOURNAL_Z + RA_ARROW_FROM_HEAD_END, BACK_RA_XY, "upper"),
}


def _arbor_faces(view: Any) -> dict[str, Any]:
    """The Ra-controlled land faces, resolved in one traversal of the part the
    view references.

    Each key is exactly one model face (:func:`_gtol_face_resolve.resolve_faces`,
    as the part build's own PMI pass resolved it): a land's face is the one its
    part-owned control (``SURFACE_FINISHES``) names.  The front journal's face
    carries both its Ra symbol and its SPAN_TAGS tag (#2637: one lookup, not
    one per caller).
    """
    document = _early_bound(
        _early_bound(view, "IView").ReferencedDocument, "IModelDoc2"
    )
    return resolve_faces(
        document,
        {key: surface_finish_by_key(SURFACE_FINISHES, key).face for key in JOURNAL_FINISHES},
    )


def _flank_landing(
    adapter: Any, view: Any, station_z: float, flank: str, *, label: str
) -> tuple[float, float]:
    """Sheet point on the shaft's ``flank`` outline at model ``station_z``."""
    land_x, axis_y = model_point_in_view(
        adapter, view, (0.0, 0.0, station_z / 1000.0), label=label
    )
    return (land_x, axis_y + FLANK_SIGN[flank] * SHAFT_DIA / 2000.0)


def _journal_finish_picks(
    adapter: Any, view: Any, faces: dict[str, Any]
) -> dict[str, tuple[Any, tuple[float, float], tuple[float, float]]]:
    """Each land's Ra target: ``(controlled face, landing, symbol_xy)``.

    The landing is the land's station on its flank; the face comes from
    :func:`_arbor_faces` and is attached as a FACE at that landing.  Neither a
    hit test nor a silhouette sweep: SelectByID2 at the front land's flank
    (0.25355, 0.166) missed on swmaker00000a@10 and hit on swmaker000004@4
    with the same key, and on the first cold v39 build (farm run
    20261002T180658288Z) the silhouette sweep returned only the land's UPPER
    flank, y=174 mm, so the lower-flank landing had no silhouette to take.
    The face spans both flanks; the leader-landing readback still pins the
    flank.
    """
    return {
        key: (
            faces[key],
            _flank_landing(
                adapter, view, station_z, flank, label=f"arbor {key} finish station"
            ),
            symbol_xy,
        )
        for key, (station_z, symbol_xy, flank) in JOURNAL_FINISHES.items()
    }


def _span_tag_picks(
    adapter: Any, view: Any, faces: dict[str, Any]
) -> dict[str, tuple[Any, tuple[float, float], str, tuple[float, float]]]:
    """Each SPAN_TAGS target: ``(span face, lower-flank landing, text, xy)``,
    the faces from :func:`_arbor_faces` (the front journal's is its Ra
    control's)."""
    return {
        key: (
            faces[key],
            _flank_landing(
                adapter, view, station_z, "lower", label=f"arbor {key} tag station"
            ),
            text,
            note_xy,
        )
        for key, (station_z, text, note_xy) in SPAN_TAGS.items()
    }


def _move_dimension(
    adapter: Any,
    annotation: Any,
    target: Any,
    text_xy: tuple[float, float],
    *,
    source_view: Any,
) -> Any:
    """Move a native model dimension and verify its new drawing-view owner."""
    name = dimension_name(adapter, annotation)
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, source_view)):
        raise RuntimeError(f"{name}: failed to activate source dimension view")
    draw.ClearSelection2(True)
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    selection_name = str(display.GetNameForSelection() or "")
    if not selection_name or not draw.Extension.SelectByID2(
        selection_name,
        "DIMENSION",
        0.0,
        0.0,
        0.0,
        False,
        0,
        null_callout(),
        0,
    ):
        raise RuntimeError(f"failed to select model dimension {name}: {selection_name!r}")
    drawing.DragModelDimension(view_name(adapter, target), 2, text_xy[0], text_xy[1], 0.0)
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    matches = [
        _early_bound(item, "IAnnotation")
        for item in (_early_bound(target, "IView").GetAnnotations() or ())
        if dimension_name(adapter, _early_bound(item, "IAnnotation")) == name
    ]
    if len(matches) != 1:
        raise RuntimeError(f"{name}: native dimension did not move into target view")
    return matches[0]


def _activate_view(adapter: Any, view: Any, *, label: str) -> str:
    """Make ``view`` the active view (sketch entities and notes land in it)."""
    name = view_name(adapter, view)
    if not _early_bound(adapter.currentModel, "IDrawingDoc").ActivateView(name):
        raise RuntimeError(f"failed to activate the {label} {name!r}")
    adapter.currentModel.ClearSelection2(True)
    return name


def _sketch_circle(
    adapter: Any,
    view: Any,
    center: tuple[float, float],
    radius: float,
    *,
    label: str,
    add_to_db: bool = False,
) -> Any:
    """Sketch a circle in the ACTIVE ``view``'s own sketch from sheet points.

    The sheet points go through the view sketch's ModelToSketchTransform (the
    recipe the native detail fence and draw_crank_arm's crop already used), so
    the circle lands where the sheet says whatever the view's scale.  Without
    ``add_to_db`` the new circle is left SELECTED, which is what Crop2
    consumes.
    """
    sketch = _early_bound(_early_bound(view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in (center, (center[0] + radius, center[1])):
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = add_to_db
    try:
        circle = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if circle is None:
        raise RuntimeError(f"failed to sketch the {label} circle")
    return circle


def _mark_detail_on_profile(adapter: Any, principal: Any) -> tuple[float, float]:
    """Circle detail A's region on the profile: the 15 mm fence round the head.

    It is the circle the native detail was cut from, now a plain view-sketch
    circle drawn direct to the database (no screen-space inference) in the
    outline's black.  It is drawn before the turning axis so nothing of the
    view's own sketch is near it.  Returns its sheet centre.
    """
    _activate_view(adapter, principal, label="integral-arbor profile")
    center = model_point_in_view(
        adapter,
        principal,
        (0.0, 0.0, HEAD_CENTER_Z / 1000.0),
        label="integral-arbor detail mark centre",
    )
    circle = _sketch_circle(
        adapter,
        principal,
        center,
        DETAIL_RADIUS_MM / 1000.0,
        label="detail-A mark",
        add_to_db=True,
    )
    segment = _early_bound(circle, "ISketchSegment")
    segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
    if int(segment.Color) != 0:
        raise RuntimeError("detail-A mark circle colour did not persist")
    adapter.currentModel.ClearSelection2(True)
    adapter.currentModel.EditRebuild3()
    _telemetry.info(
        f"pinion-arbor: detail-A mark circle R{DETAIL_RADIUS_MM:g} mm at sheet "
        f"({center[0] * 1000:.1f}, {center[1] * 1000:.1f}) mm on the profile"
    )
    return center


def _axis_on_sheet(
    adapter: Any, view: Any, *, label: str
) -> tuple[tuple[float, float], float]:
    """The turning axis's unit direction on the sheet in ``view``, and the
    sheet length one overall part length spans there."""
    ends = [
        model_point_in_view(adapter, view, (0.0, 0.0, z / 1000.0), label=label)
        for z in (HEAD_CENTER_Z, HEAD_CENTER_Z + OVERALL_LEN)
    ]
    dx, dy = ends[1][0] - ends[0][0], ends[1][1] - ends[0][1]
    return _unit(dx, dy), math.hypot(dx, dy)


def _detail_break_points(
    center: tuple[float, float],
) -> tuple[tuple[float, float], ...]:
    """Deterministic sheet-space vertices for Detail A's neck break polyline.

    Starts and ends on the cut bottom and top neck edges at ``break_x``, with
    every interior vertex at ``break_x`` or ``break_x + 2 * amplitude`` so the
    entire break line sits inside the outline-free crop rectangle.
    """
    break_x = (
        center[0]
        - (DETAIL_CROP_RADIUS**2 - DETAIL_NECK_HALF_H_M**2) ** 0.5
        - DETAIL_BREAK_AMPLITUDE_M
    )
    y0 = center[1] - DETAIL_NECK_HALF_H_M
    y1 = center[1] + DETAIL_NECK_HALF_H_M
    span = y1 - y0
    width = 2.0 * DETAIL_BREAK_AMPLITUDE_M
    return tuple(
        (
            break_x + (width if i % 2 == 1 else 0.0),
            y0 + span * i / DETAIL_BREAK_SEGMENTS,
        )
        for i in range(DETAIL_BREAK_SEGMENTS + 1)
    )


def _sheet_to_view_sketch(
    adapter: Any, view: Any, sheet_points: list[tuple[float, float]]
) -> list[tuple[float, float, float]]:
    """Map 2D sheet points (m) into ``view``'s own sketch coordinates."""
    sketch = _early_bound(_early_bound(view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    mapped: list[tuple[float, float, float]] = []
    for x, y in sheet_points:
        point = _early_bound(
            utility.CreatePoint(double_array([float(x), float(y), 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        coords = tuple(float(value) for value in projected.ArrayData)
        mapped.append((coords[0], coords[1], coords[2]))
    return mapped


def _sketch_crop_rectangle(
    adapter: Any,
    view: Any,
    corner1: tuple[float, float],
    corner2: tuple[float, float],
    *,
    label: str,
) -> tuple[Any, ...]:
    """Sketch and select a closed crop rectangle in the ACTIVE ``view``."""
    corners = _sheet_to_view_sketch(adapter, view, [corner1, corner2])
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        segments = tuple(manager.CreateCornerRectangle(*corners[0], *corners[1]) or ())
    finally:
        manager.AddToDB = previous_add_to_db
    if len(segments) != 4:
        raise RuntimeError(f"{label}: crop rectangle has {len(segments)} segments, not 4")
    for segment in segments:
        if not _early_bound(segment, "ISketchSegment").Select4(True, None):
            raise RuntimeError(f"{label}: failed to select crop rectangle segment")
    return segments


def _sketch_break_polyline(
    adapter: Any,
    view: Any,
    center: tuple[float, float],
    *,
    label: str,
) -> tuple[Any, ...]:
    """Sketch Detail A's deterministic neck break polyline in the ACTIVE view."""
    points = _sheet_to_view_sketch(adapter, view, list(_detail_break_points(center)))
    manager = _early_bound(adapter.currentModel.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    created: list[Any] = []
    try:
        for start, end in zip(points, points[1:], strict=False):
            segment = manager.CreateLine(*start, *end)
            if segment is None:
                raise RuntimeError(f"{label}: CreateLine returned None")
            bound = _early_bound(segment, "ISketchSegment")
            bound.Color = 0  # COLORREF black, not under-defined sketch blue.
            if int(bound.Color) != 0:
                raise RuntimeError(f"{label}: break line colour did not persist")
            created.append(bound)
    finally:
        manager.AddToDB = previous_add_to_db
    return tuple(created)


def _cropped_head_view(adapter: Any, principal: Any) -> Any:
    """Detail A: a standalone 2:1 *Top model view cropped to the head.

    Sequence (the MHA-DT-VN-61 tip view, diag/mha142-bisect b6552f13b, and
    draw_crank_arm's merged top-view crop): place *Top at 2:1 and turn it like
    the profile (IView.Angle -90 deg); prove the model axis runs the profile's
    way at twice its scale; move it so the head centre lands on DETAIL_CENTER
    (ModelToViewTransform, SetViewPosition); ActivateView; sketch a
    deterministic crop rectangle in the view's own sketch and call
    ``IView.Crop2(False, True, 0)`` (outline-free, non-jagged so SolidWorks
    never randomises the break line across builds, #2715/#3400); verify
    IsCropped and boundary properties; then sketch the fixed deterministic
    break polyline across the cut neck edges.
    """
    draw = adapter.currentModel
    view = _early_bound(
        place_view(adapter, str(SOURCE), "*Top", *DETAIL_CENTER, scale=DETAIL_SCALE),
        "IView",
    )
    ratio = tuple(float(value) for value in view.ScaleRatio)
    if ratio != tuple(float(value) for value in DETAIL_SCALE):
        raise RuntimeError(f"detail-A view scale {ratio!r}, expected {DETAIL_SCALE!r}")
    view.Angle = float(_early_bound(principal, "IView").Angle)
    draw.EditRebuild3()
    if abs(math.remainder(float(view.Angle) + math.pi / 2.0, 2.0 * math.pi)) > 1e-9:
        raise RuntimeError("failed to turn detail A like the integral-arbor profile")
    profile_axis, profile_span = _axis_on_sheet(
        adapter, principal, label="profile axis"
    )
    detail_axis, detail_span = _axis_on_sheet(adapter, view, label="detail-A axis")
    dot = profile_axis[0] * detail_axis[0] + profile_axis[1] * detail_axis[1]
    if (
        dot < DETAIL_AXIS_MIN_DOT
        or abs(detail_span / profile_span - DETAIL_RATIO) > 0.01
    ):
        raise RuntimeError(
            f"detail A does not show the profile at {DETAIL_RATIO:g}x: axis "
            f"{detail_axis!r} vs profile {profile_axis!r} (dot {dot:.4f}), span "
            f"ratio {detail_span / profile_span:.4f}"
        )
    head = (0.0, 0.0, HEAD_CENTER_Z / 1000.0)
    center = model_point_in_view(adapter, view, head, label="detail-A head centre")
    position = tuple(float(value) for value in view.Position)
    target = [position[axis] + DETAIL_CENTER[axis] - center[axis] for axis in range(2)]
    if not view.SetViewPosition(double_array(target), False):
        raise RuntimeError("failed to move detail A onto its sheet position")
    draw.EditRebuild3()
    center = model_point_in_view(adapter, view, head, label="detail-A head centre")
    if math.dist(center, DETAIL_CENTER) > DETAIL_POSITION_TOL_M:
        raise RuntimeError(
            f"detail-A head centre sits at {center!r}, not {DETAIL_CENTER!r}"
        )
    uncropped = tuple(float(value) for value in view.GetOutline())
    name = _activate_view(adapter, view, label="detail-A view")
    break_pts = _detail_break_points(center)
    break_x = break_pts[0][0]
    _sketch_crop_rectangle(
        adapter,
        view,
        (break_x, center[1] - DETAIL_CROP_RADIUS),
        (center[0] + DETAIL_CROP_RADIUS, center[1] + DETAIL_CROP_RADIUS),
        label="detail-A crop",
    )
    status = int(view.Crop2(False, True, 0))
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    view.UpdateViewDisplayGeometry()
    cropped = bool(view.IsCropped())
    outline = tuple(float(value) for value in view.GetOutline())
    _telemetry.info(
        f"pinion-arbor: detail A {name!r} {ratio[0]:g}:{ratio[1]:g}, Crop2 status "
        f"{status}, IsCropped {cropped}, outline "
        f"{tuple(round(value * 1000, 1) for value in outline)} mm",
        crop_status=status,
        cropped=cropped,
    )
    if status != CROP_NO_ERROR or not cropped:
        raise RuntimeError(
            f"detail A is not cropped: Crop2 status {status}, IsCropped {cropped}"
        )
    # The uncropped 2:1 view spans the whole ~466 mm arbor and the crop about
    # 60 mm, so a crop that took at least halves the width (GetOutline's
    # margin round a cropped view is unmeasured, so no tighter bound).
    if (
        len(outline) != 4
        or len(uncropped) != 4
        or outline[2] - outline[0] > (uncropped[2] - uncropped[0]) / 2.0
    ):
        raise RuntimeError(
            f"detail-A crop did not take: outline {outline!r}, before {uncropped!r}"
        )
    boundary = (
        bool(view.CropViewJaggedOutline),
        bool(view.CropViewNoOutline),
    )
    if boundary != (False, True):
        raise RuntimeError(
            f"detail A's crop boundary is not deterministic outline-free: "
            f"jagged, no-outline {boundary!r}"
        )
    _activate_view(adapter, view, label="detail-A break")
    _sketch_break_polyline(adapter, view, center, label="detail-A break")
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    return view


def _radius_leader_outside(adapter: Any, annotations: list[Any], name: str) -> None:
    """Put a radius's arrow outside its arc, with no line on to its centre.

    Drawn from the arc's centre, the SR10.9 leader ran through the Ø6 cross
    hole and its centre mark (Main's F2 on pc-r6).  The arrow outside alone
    (swDimArrowsOutside) kept that line: pc-r8 drew it solid from the arrow
    to the centre, through the hole.  With the solid leader off as well, the
    leader reaches the crown from its text and stops there.
    """
    matches = [
        annotation
        for annotation in annotations
        if dimension_name(adapter, annotation) == name
    ]
    if len(matches) != 1:
        raise RuntimeError(f"expected one {name} dimension, found {len(matches)}")
    annotation = _early_bound(matches[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    display.ArrowSide = 1  # swDimArrowsOutside
    if int(display.ArrowSide) != 1:
        raise RuntimeError(f"{name} did not keep its arrow outside the arc")
    display.SolidLeader = False
    if bool(display.SolidLeader):
        raise RuntimeError(f"{name} still draws its solid leader to the centre")


def _arrows_inside(adapter: Any, annotations: list[Any], name: str) -> None:
    """Draw a linear dimension's arrows inside its witnesses, read back."""
    matches = [
        annotation
        for annotation in annotations
        if dimension_name(adapter, annotation) == name
    ]
    if len(matches) != 1:
        raise RuntimeError(f"expected one {name} dimension, found {len(matches)}")
    annotation = _early_bound(matches[0], "IAnnotation")
    display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
    display.ArrowSide = 0  # swDimArrowsInside
    if int(display.ArrowSide) != 0:
        raise RuntimeError(f"{name} did not keep its arrows inside its witnesses")


def _plain_text(text: str) -> str:
    """A note's words with its line breaks and spacing folded to single spaces."""
    return " ".join(str(text).split())


def _is_note_text(found: str, text: str) -> bool:
    """Whether a read-back note text is ``text``.

    A one-line note must read back whole.  A multi-line note is recognised by
    its first line: how INote.GetText returns the later lines of a
    multi-line note has never been read on a seat in this repo.
    """
    lines = text.split("\n")
    if len(lines) == 1:
        return found == _plain_text(text)
    return found.startswith(_plain_text(lines[0]))


def _note_texts(view: Any) -> list[str]:
    return [
        _plain_text(_early_bound(note, "INote").GetText() or "")
        for note in (_early_bound(view, "IView").GetNotes() or ())
    ]


def _note_box(note: Any, *, label: str) -> tuple[float, float, float, float]:
    """``INote.GetExtent``'s lower-left and upper-right corners, sheet metres."""
    values = tuple(float(value) for value in (note.GetExtent() or ()))
    if len(values) != 6 or not all(map(math.isfinite, values)):
        raise RuntimeError(f"{label}: invalid note extent {values!r}")
    box = (values[0], values[1], values[3], values[4])
    if box[0] >= box[2] or box[1] >= box[3]:
        raise RuntimeError(f"{label}: empty note extent {values!r}")
    return box


def _note_centring_error(
    box: tuple[float, float, float, float],
    center_x: float,
    top: float | None,
    center_y: float | None,
) -> tuple[float, float]:
    """How far a note's extent sits from its target: its horizontal centre
    against ``center_x``, and its top edge against ``top`` or else its
    vertical centre against ``center_y``."""
    error_x = (box[0] + box[2]) / 2.0 - center_x
    if top is not None:
        return error_x, box[3] - top
    if center_y is None:
        raise ValueError("a centred note needs a top edge or a centre height")
    return error_x, (box[1] + box[3]) / 2.0 - center_y


def _centred_view_note(
    adapter: Any,
    view: Any,
    text: str,
    *,
    center_x: float,
    top: float | None = None,
    center_y: float | None = None,
    label: str,
) -> tuple[float, float, float, float]:
    """Insert a note owned by ``view``, centred on ``center_x`` by its extent.

    A note lands in the ACTIVE view (pms857-diag-9eca), so the view is
    activated first.  The note is placed, its rendered extent read
    (INote.GetExtent) and moved by the centring error (the purchased-part
    caption recipe); ``top`` pins its top edge, ``center_y`` its middle.
    Returns the final extent.
    """
    _activate_view(adapter, view, label=label)
    y = top if top is not None else center_y
    note = add_note(adapter, text, center_x, y)
    if note is None:
        raise RuntimeError(f"failed to add the {label} note")
    note = _early_bound(note, "INote")
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    box = _note_box(note, label=label)
    # A second pass absorbs an anchor that does not move one-for-one with
    # the extent; the read-back below fails loud if neither pass landed it.
    for _ in range(NOTE_CENTRING_PASSES):
        error_x, error_y = _note_centring_error(box, center_x, top, center_y)
        if max(abs(error_x), abs(error_y)) <= NOTE_CENTRING_TOL_M / 10.0:
            break
        position = tuple(
            float(value) for value in _read_member(annotation, "GetPosition")
        )
        if not annotation.SetPosition2(
            position[0] - error_x, position[1] - error_y, 0.0
        ):
            raise RuntimeError(f"failed to centre the {label} note")
        adapter.currentModel.EditRebuild3()
        box = _note_box(note, label=label)
    error_x, error_y = _note_centring_error(box, center_x, top, center_y)
    _telemetry.info(
        f"pinion-arbor: {label} note {text!r} extent "
        f"({box[0] * 1000:.1f}, {box[1] * 1000:.1f})-({box[2] * 1000:.1f}, "
        f"{box[3] * 1000:.1f}) mm",
        label=label,
    )
    if max(abs(error_x), abs(error_y)) > NOTE_CENTRING_TOL_M:
        raise RuntimeError(
            f"{label} note did not centre: off by ({error_x * 1000:.2f}, "
            f"{error_y * 1000:.2f}) mm"
        )
    texts = _note_texts(view)
    if sum(_is_note_text(found, text) for found in texts) != 1:
        raise RuntimeError(
            f"{label} note did not land in its view: its notes are {texts!r}"
        )
    return box


def _label_detail(
    adapter: Any, detail: Any, principal: Any, mark: tuple[float, float]
) -> None:
    """Label detail A under its crop circle and letter its mark on the profile."""
    drawing = _early_bound(adapter.currentModel, "IDrawingDoc")
    sheet = _early_bound(drawing.GetCurrentSheet(), "ISheet")
    if not sheet.SetScale(*SHEET_SCALE, False, False):
        raise RuntimeError(
            "failed to pin sheet scale before placing the detail-A label"
        )
    box = _centred_view_note(
        adapter,
        detail,
        DETAIL_LABEL_TEXT,
        center_x=DETAIL_LABEL_XY[0],
        top=DETAIL_LABEL_XY[1],
        label="detail-A label",
    )
    if (box[2] - box[0]) / 2.0 > DETAIL_LABEL_HALF_WIDTH:
        _telemetry.warn(
            f"pinion-arbor: detail-A label is {(box[2] - box[0]) * 1000:.1f} mm wide, "
            f"past the {2 * DETAIL_LABEL_HALF_WIDTH * 1000:.0f} mm its neighbours "
            "were placed against"
        )
    _centred_view_note(
        adapter,
        principal,
        DETAIL_LETTER,
        center_x=mark[0] + DETAIL_LETTER_OFFSET[0],
        center_y=mark[1] + DETAIL_LETTER_OFFSET[1],
        label="detail-A letter",
    )


def _add_turning_axis(adapter: Any, view: Any) -> None:
    """Draw one centreline over the whole turned axis.

    The journal split lines cut the Ø5/16 cylinder into five faces, so a
    face-derived ``InsertCenterLine2`` would cover a single zone.  The axis is
    instead a view-sketch centreline between two model points on it, created
    direct-to-database so screen-space inference cannot snap an end onto the
    crown apex.
    """
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate the integral-arbor profile for its axis")
    draw.ClearSelection2(True)
    sketch = _early_bound(_early_bound(view, "IView").GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    front_z = HEAD_FRONT_Z - HEAD_CAP_SAG - AXIS_OVERSHOOT_MM
    points = []
    for z in (front_z, front_z + OVERALL_LEN + 2.0 * AXIS_OVERSHOOT_MM):
        x, y = model_point_in_view(
            adapter, view, (0.0, 0.0, z / 1000.0), label="integral-arbor axis end"
        )
        point = _early_bound(utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint")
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
        raise RuntimeError("failed to create the integral-arbor turning axis")
    segment = _early_bound(segment, "ISketchSegment")
    segment.Color = 0  # COLORREF black, not the under-defined sketch blue.
    if int(segment.Color) != 0:
        raise RuntimeError("integral-arbor turning axis colour did not persist")
    draw.ClearSelection2(True)
    draw.EditRebuild3()


def _reference_witness_in_view(view: Any, sketch_name: str, length_mm: float) -> Any:
    """The drawing-view instance of one reference sketch's flank witness.

    Chosen on the model -- the named sketch's one construction segment of the
    witness's length -- then mapped into ``view``.  A point pick at the
    witness's midpoint twice resolved to BackRimReference's 227.5 line on the
    same flank (w8 at 437c56d4c, w7 at 7f7fc1717), and the user ruled that a
    fragile pick selects the model entity instead.
    """
    native = _early_bound(view, "IView")
    model = native.ReferencedDocument
    if model is None:
        raise RuntimeError(f"{sketch_name}: the profile view references no model")
    feature = _early_bound(model, "IPartDoc").FeatureByName(sketch_name)
    if feature is None:
        raise RuntimeError(f"{sketch_name}: no such feature in the arbor model")
    sketch = _early_bound(_early_bound(feature, "IFeature").GetSpecificFeature2(), "ISketch")
    matches = []
    for raw in sketch.GetSketchSegments() or ():
        segment = _early_bound(raw, "ISketchSegment")
        length = float(segment.GetLength()) * 1000.0
        construction = bool(segment.ConstructionGeometry)
        if construction and abs(length - length_mm) <= REFERENCE_WITNESS_LEN_TOL:
            matches.append(segment)
    if len(matches) != 1:
        raise RuntimeError(
            f"{sketch_name}: {len(matches)} construction segments are "
            f"{length_mm:.3f} mm long; the witness must be exactly one"
        )
    in_view = native.GetCorresponding(matches[0])
    if in_view is None:
        raise RuntimeError(f"{sketch_name}: the witness has no instance in the profile view")
    return _early_bound(in_view, "ISketchSegment")


def _blacken_reference_witnesses(
    adapter: Any, view: Any
) -> dict[str, tuple[tuple[float, float], tuple[float, float]]]:
    """Draw each reference sketch's flank witness in the outline's black.

    Returns each witness's sheet endpoints for the exported-raster check.
    """
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate the integral-arbor profile for its witnesses")
    flank_x = SHAFT_DIA / 2000.0
    spans = {}
    for sketch_name, (z0, z1) in REFERENCE_WITNESSES.items():
        ends = tuple(
            model_point_in_view(
                adapter, view, (flank_x, 0.0, z / 1000.0), label=f"{sketch_name} witness end"
            )
            for z in (z0, z1)
        )
        mid = ((ends[0][0] + ends[1][0]) / 2.0, (ends[0][1] + ends[1][1]) / 2.0)
        expected = z1 - z0
        witness = _reference_witness_in_view(view, sketch_name, expected)
        draw.ClearSelection2(True)
        selection = _early_bound(draw.SelectionManager, "ISelectionMgr")
        selection_data = selection.CreateSelectData()
        selection_data.View = view
        if not witness.Select4(False, selection_data):
            raise RuntimeError(f"failed to select the {sketch_name} flank witness")
        kind = int(selection.GetSelectedObjectType3(1, -1))
        if kind != SW_SEL_EXT_SKETCH_SEGS:
            raise RuntimeError(f"{sketch_name} witness pick resolved to type {kind}")
        segment = _early_bound(selection.GetSelectedObject6(1, -1), "ISketchSegment")
        # Verify selected segment by length rather than sketch name: ISketch
        # is not an IFeature dispatch, so reading Name on it returns garbage.
        name = str(segment.GetName())
        length = float(segment.GetLength()) * 1000.0
        construction = bool(segment.ConstructionGeometry)
        if abs(length - expected) > REFERENCE_WITNESS_LEN_TOL or not construction:
            raise RuntimeError(
                f"{sketch_name} witness pick resolved to {name} "
                f"({length:.3f} mm, want {expected:.3f}; construction={construction})"
            )
        drawing.SetLineColor(REFERENCE_WITNESS_COLOR)
        draw.ClearSelection2(True)
        spans[sketch_name] = ends
        _telemetry.info(
            f"pinion-arbor: {sketch_name} flank witness drawn black at sheet "
            f"({mid[0] * 1000:.1f}, {mid[1] * 1000:.1f}) mm",
            sketch=sketch_name,
        )
    draw.EditRebuild3()
    return spans


def _broken_outline_columns(
    raster: Any,
    spans: dict[str, tuple[tuple[float, float], tuple[float, float]]],
    sheet_size: tuple[float, float],
) -> dict[str, list[int]]:
    """Return, per witness, the raster columns where the outline is not dark."""
    gray = raster.convert("L")
    scale = gray.width / sheet_size[0]
    broken = {}
    for name, ((x0, y), (x1, _)) in spans.items():
        row = round((sheet_size[1] - y) * scale)
        rows = range(row - OUTLINE_SEARCH_ROWS, row + OUTLINE_SEARCH_ROWS + 1)
        columns = range(round(min(x0, x1) * scale), round(max(x0, x1) * scale) + 1)
        broken[name] = [
            column
            for column in columns
            if sum(gray.getpixel((column, r)) <= OUTLINE_DARK_MAX for r in rows)
            < OUTLINE_CORE_ROWS
        ]
    return {name: columns for name, columns in broken.items() if columns}


def _assert_outline_unbroken(
    png: Any,
    spans: dict[str, tuple[tuple[float, float], tuple[float, float]]],
    sheet_size: tuple[float, float],
) -> None:
    from PIL import Image

    with Image.open(png) as raster:
        broken = _broken_outline_columns(raster, spans, sheet_size)
    if broken:
        detail = "; ".join(
            f"{name}: {len(columns)} column(s) from x={columns[0]} px"
            for name, columns in broken.items()
        )
        raise RuntimeError(f"pinion-arbor: Ø5/16 outline broken over reference witness: {detail}")
    _telemetry.info(
        f"pinion-arbor: Ø5/16 outline unbroken over {len(spans)} reference witnesses",
        witnesses=len(spans),
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open pinion-arbor source", adapter.open_model(str(SOURCE)))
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
        unit=part_drawing_unit("dt-pinion-arbor"),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Integral Pinion Arbor Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "integral arbor and grip head; reamed, bonded crossrod hole",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    donor = place_view(adapter, str(SOURCE), "*Front", 0.030, 0.180, scale=(2, 1))
    # Looking along model Y presents the reamed cross-hole as a true
    # circle while retaining the entire turned profile in one horizontal view.
    principal = place_view(
        adapter, str(SOURCE), "*Top", *PRINCIPAL_CENTER, scale=SHEET_SCALE
    )
    native_principal = _early_bound(principal, "IView")
    native_principal.Angle = -math.pi / 2.0
    if abs(math.remainder(float(native_principal.Angle) + math.pi / 2.0, 2.0 * math.pi)) > 1e-9:
        raise RuntimeError("failed to orient the integral arbor horizontally")
    drawing_model.EditRebuild3()
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=(1, 2))
    for view in (donor, principal, iso):
        set_hidden_lines_removed(adapter, view)

    mark_center = _mark_detail_on_profile(adapter, principal)
    detail = _cropped_head_view(adapter, principal)
    set_hidden_lines_removed(adapter, detail)
    _early_bound(detail, "IView").UpdateViewDisplayGeometry()
    # Import detail A first, feature by feature, so the donor's whole-model
    # import does not steal NeckDia and CrossHoleDia. Show hidden reference
    # sketch owners for the hole station.
    detail_annotations = curate_hidden_owner_dimensions(
        adapter,
        detail,
        keep=DETAIL_KEEP,
        view_label="integral-arbor head detail",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    donor_annotations = curate_view_dimensions(
        adapter, donor, keep=DONOR_KEEP, view_label="diameter donor"
    )
    # The profile prints every reference-sketch dimension but the cross-hole
    # station, which detail A took above.  The part saves those sketches
    # hidden (#880), so this projected view shows them per view and imports
    # feature by feature (_drawing_hidden_sketches).  The donor dimensions
    # none of them, so it needs none shown.
    principal_annotations = curate_hidden_owner_dimensions(
        adapter,
        principal,
        keep=PRINCIPAL_KEEP,
        view_label="integral-arbor profile",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    for label, kept in (
        ("detail", detail_annotations),
        ("donor", donor_annotations),
        ("principal", principal_annotations),
    ):
        names = sorted(dimension_name(adapter, annotation) for annotation in kept)
        _telemetry.info(
            f"pinion-arbor {label} view kept {len(kept)} imported dimensions: {names}",
            view=label,
            kept=len(kept),
            names=",".join(names),
        )
    # The donor's diameters move onto the 1:1 profile, a model view (the
    # HeadDia move every build has made); none moves into detail A.
    moved_diameters = []
    moves = []
    for annotation in donor_annotations:
        name = dimension_name(adapter, annotation)
        text_xy = DIAMETER_POSITIONS[name]
        moved_diameters.append(
            _move_dimension(adapter, annotation, principal, text_xy, source_view=donor)
        )
        moves.append(
            f"{name} -> principal ({text_xy[0] * 1000:.1f}, {text_xy[1] * 1000:.1f}) mm"
        )
    principal_count = len(_early_bound(principal, "IView").GetAnnotations() or ())
    detail_count = len(_early_bound(detail, "IView").GetAnnotations() or ())
    _telemetry.info(
        f"pinion-arbor moved {len(moved_diameters)} diameters off the donor: "
        f"{'; '.join(moves)}; principal now carries {principal_count} "
        f"annotations, detail {detail_count}",
        moved=len(moved_diameters),
        moves="; ".join(moves),
        principal_annotations=principal_count,
        detail_annotations=detail_count,
    )
    donor_name = view_name(adapter, donor)
    delete_view(adapter, donor)
    if any(view_name(adapter, view) == donor_name for view in iter_views(adapter)):
        raise RuntimeError("failed to delete the empty diameter donor view")
    annotations = [
        *moved_diameters,
        *principal_annotations,
        *detail_annotations,
    ]
    set_dimension_callouts(adapter, annotations, DIMENSION_CALLOUTS)
    _radius_leader_outside(adapter, detail_annotations, "HeadCapR")
    for name in ARROWS_INSIDE:
        _arrows_inside(adapter, principal_annotations, name)
    assert_imported_precision(adapter, annotations, PRINTED_PRECISION_BY_NAME)
    for name, label in REFERENCE_LENGTHS.items():
        matches = [
            annotation
            for annotation in annotations
            if dimension_name(adapter, annotation) == name
        ]
        if len(matches) != 1:
            raise RuntimeError(f"expected one {label}")
        set_reference_dimension(adapter, matches[0], label=label)

    if not auto_center_marks(adapter, detail, holes=True, size=0.0025):
        raise RuntimeError("failed to add center mark to the detailed grip cross-hole")
    _add_turning_axis(adapter, principal)
    witness_spans = _blacken_reference_witnesses(adapter, principal)
    faces = _arbor_faces(principal)
    finishes = _journal_finish_picks(adapter, principal, faces)
    for key, (face, landing, symbol_xy) in finishes.items():
        add_surface_finish(
            adapter,
            principal,
            entity=face,
            leader_attach_xy=landing,
            symbol_xy=symbol_xy,
            control=surface_finish_by_key(SURFACE_FINISHES, key),
            label=f"arbor {key} finish",
            entity_type="FACE",
            char_height=0.0025,
        )
    tags = _span_tag_picks(adapter, principal, faces)
    for key, (face, landing, text, note_xy) in tags.items():
        # Part faces are not IsSame to drawing-view selections, so re-select
        # the face directly in the view before attaching the tag.
        view_face = _select_view_entity(
            adapter, principal, "FACE", None, label=f"arbor {key} tag", entity=face
        )
        add_attached_note(
            adapter,
            principal,
            text=text,
            entity=face,
            attached_to=view_face,
            entity_type="FACE",
            leader_attach_xy=landing,
            note_xy=note_xy,
            label=f"arbor {key} tag",
        )
    add_property_linked_note(adapter, "Manufacturing Notes", 0.020, 0.060)
    if add_note(adapter, SHEET_NOTES, *NOTES_XY) is None:
        raise RuntimeError("failed to add the pinion arbor's numbered notes")
    add_property_linked_note(adapter, "Isometric View Note", 0.335, 0.255)
    _label_detail(adapter, detail, principal, mark_center)
    rebuild_drawing(adapter, label="pinion arbor detail fence")
    sheets = collect_document(adapter)
    fence_center = model_point_in_view(
        adapter,
        principal,
        (0.0, 0.0, HEAD_CENTER_Z / 1000.0),
        label="integral-arbor detail fence centre",
    )
    far_on_axis = model_point_in_view(
        adapter,
        principal,
        (0.0, 0.0, (HEAD_CENTER_Z + OVERALL_LEN) / 1000.0),
        label="integral-arbor axis direction",
    )
    arrows = _dimension_arrows(adapter, principal)
    # The tips ride the message text, not only an attribute: a farm leaf's
    # task.log and the fleet workspace carry the text alone.
    directions = ", ".join(
        f"{name} tip ({tx * 1000:.1f}, {ty * 1000:.1f}) mm dir ({dx:.3f}, {dy:.3f})"
        for name, ((tx, ty), (dx, dy)) in sorted(arrows.items())
    )
    _telemetry.info(
        f"pinion-arbor: {len(arrows)} profile dimensions carry a readable "
        f"arrowhead: {directions}",
        arrows=len(arrows),
        directions=directions,
    )
    _assert_witnesses_clear_of_detail_fence(
        _view_dimensions(sheets, view_name(adapter, principal)),
        center=fence_center,
        radius=DETAIL_RADIUS_MM / 1000.0,
        arrows=arrows,
        axis=_unit(far_on_axis[0] - fence_center[0], far_on_axis[1] - fence_center[1]),
    )
    # Every dimension in detail A answers to its crop circle with the same
    # classifier: a witness stays on the part inside the circle unless it is
    # a station witness (HeadLen, the (3.0) crown height, measured along the
    # axis), and only a dimension line may leave for its text.  NeckDia,
    # measured across the axis, must keep both witnesses inside.
    detail_name = view_name(adapter, detail)
    detail_dimensions = _view_dimensions(sheets, detail_name)
    detail_arrows = _dimension_arrows(adapter, detail)
    for annotation in detail_dimensions:
        boxes = " ".join(box.format_mm() for box in annotation.text_boxes) or "(no text)"
        runs = " ".join(segment.format_mm() for segment in annotation.segments)
        arrow = detail_arrows.get(annotation.label)
        tip = (
            "no readable arrowhead"
            if arrow is None
            else f"arrow tip ({arrow[0][0] * 1000:.1f}, {arrow[0][1] * 1000:.1f}) mm "
            f"dir ({arrow[1][0]:.3f}, {arrow[1][1]:.3f})"
        )
        _telemetry.info(
            f"pinion-arbor: detail-A {annotation.label} text {boxes}; runs {runs}; {tip}",
            label=annotation.label,
        )
    audited = sorted(annotation.label for annotation in detail_dimensions)
    if audited != sorted(DETAIL_KEEP):
        raise RuntimeError(
            f"pinion-arbor: the layout audit reads detail A's dimensions as "
            f"{audited}, expected {sorted(DETAIL_KEEP)}"
        )
    detail_axis, _span = _axis_on_sheet(adapter, detail, label="detail-A audit axis")
    _assert_witnesses_clear_of_detail_fence(
        detail_dimensions,
        center=DETAIL_CENTER,
        radius=DETAIL_CROP_RADIUS,
        arrows=detail_arrows,
        axis=detail_axis,
    )

    sheet = _early_bound(
        _early_bound(adapter.currentModel, "IDrawingDoc").GetCurrentSheet(), "ISheet"
    )
    properties = tuple(float(value) for value in sheet.GetProperties2())
    sheet_size = (properties[5], properties[6])
    outputs = finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Integral Pinion Arbor Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
    )
    _assert_outline_unbroken(PNG, witness_spans, sheet_size)
    return outputs


FENCE_TOL_M = 0.0002
# A run within this angle of its dimension's measured direction is that
# dimension's line; within this angle of the perpendicular, an extension line.
# Anything between is neither and is judged like an extension line.
DIRECTION_TOL_RAD = math.radians(5.0)
# An arrowhead's tip lies on its own dimension line, or on its extension past
# a run that stops at the arrow's base.
ARROW_ON_LINE_TOL_M = 0.0005
ARROW_REACH_M = 0.005
# swAnnotationType_e.swDisplayDimension
_SW_DISPLAY_DIMENSION = 4

Arrow = tuple[tuple[float, float], tuple[float, float]]


def _unit(dx: float, dy: float) -> tuple[float, float]:
    length = math.hypot(dx, dy)
    if length == 0.0:
        raise ValueError("a direction needs a non-zero vector")
    return dx / length, dy / length


def _dimension_arrows(adapter: Any, view: Any) -> dict[str, Arrow]:
    """Each dimension's first arrowhead on ``view``: its tip and unit direction.

    ``IDisplayData`` labels no run as extension or dimension line, and
    ``IDimension::DimensionLineDirection`` answers feature dimensions only,
    while this sheet mixes feature and sketch dimensions.  An arrowhead, the
    one signal every dimension carries, points along its own
    dimension line (``IDisplayData::GetArrowHeadAtIndex2``: tip[3], dir[3],
    ...), so it names the dimension's measured direction on the sheet.
    """
    arrows = {}
    for item in _early_bound(view, "IView").GetAnnotations() or ():
        annotation = _early_bound(item, "IAnnotation")
        if int(annotation.GetType()) != _SW_DISPLAY_DIMENSION:
            continue
        data = annotation.GetDisplayData()
        if data is None:
            continue
        data = _early_bound(data, "IDisplayData")
        for index in range(int(data.GetArrowHeadCount() or 0)):
            values = [float(value) for value in (data.GetArrowHeadAtIndex2(index) or ())]
            if len(values) < 6 or math.hypot(values[3], values[4]) < 1e-9:
                continue
            arrows[str(annotation.GetName())] = (
                (values[0], values[1]),
                _unit(values[3], values[4]),
            )
            break
    return arrows


def _segment_kind(segment: Any, measured: tuple[float, float]) -> str:
    """Classify one straight run against its own dimension's measured direction."""
    direction = _unit(segment.x1 - segment.x0, segment.y1 - segment.y0)
    along = abs(direction[0] * measured[0] + direction[1] * measured[1])
    if along >= math.cos(DIRECTION_TOL_RAD):
        return "dimension-line"
    if along <= math.sin(DIRECTION_TOL_RAD):
        return "extension-line"
    return "oblique"


def _on_line_through(point: tuple[float, float], segment: Any) -> bool:
    """``point`` lies on ``segment``'s line, within an arrow's reach of its ends."""
    direction = _unit(segment.x1 - segment.x0, segment.y1 - segment.y0)
    dx, dy = point[0] - segment.x0, point[1] - segment.y0
    along = dx * direction[0] + dy * direction[1]
    across = abs(dx * direction[1] - dy * direction[0])
    return (
        across <= ARROW_ON_LINE_TOL_M
        and -ARROW_REACH_M <= along <= segment.length + ARROW_REACH_M
    )


def _measured_direction(annotation: Any, arrow: Arrow | None) -> tuple[float, float] | None:
    """The arrowhead's direction, once its tip is proven to sit on its own line."""
    if arrow is None:
        return None
    tip, measured = arrow
    on_own_line = any(
        _segment_kind(segment, measured) == "dimension-line"
        and _on_line_through(tip, segment)
        for segment in annotation.segments
        if segment.length > 0.0
    )
    if not on_own_line:
        raise RuntimeError(
            f"{annotation.label!r}: arrowhead at ({tip[0] * 1000:.1f},"
            f"{tip[1] * 1000:.1f})mm lies on none of its own parallel runs; "
            "its measured direction is unreadable"
        )
    return measured


def _assert_witnesses_clear_of_detail_fence(
    annotations: list[Any],
    *,
    center: tuple[float, float],
    radius: float,
    arrows: dict[str, Arrow],
    axis: tuple[float, float],
) -> None:
    """No extension line may run out through the detail-A fence on the profile.

    The head sits inside the fence, so every head dimension starts inside it.
    Each crossing run is judged against ITS OWN dimension (Main's ruling on
    run 492a7be5).  The dimension line, parallel to the measured direction,
    may cross the fence to reach its text, as any line may cross a line.  An
    extension line, perpendicular to it, may leave only as a station witness,
    belonging to a dimension measured along the turning axis, which drops to
    the station stack.  Anything else leaving the circle (the Ø15.0 witnesses
    did, with the "A" label between them) reads as part of the detail callout.
    A dimension with no readable arrowhead is judged as all extension lines.
    """
    offenders = []
    for annotation in annotations:
        crossing = []
        for segment in annotation.segments:
            if segment.role != "line":
                continue
            ends = ((segment.x0, segment.y0), (segment.x1, segment.y1))
            far = max(math.dist(end, center) for end in ends)
            near = _segment_distance(center, ends)
            if near < radius - FENCE_TOL_M and far > radius + FENCE_TOL_M:
                crossing.append(segment)
        if not crossing:
            continue
        measured = _measured_direction(annotation, arrows.get(annotation.label))
        axial = measured is not None and abs(
            measured[0] * axis[0] + measured[1] * axis[1]
        ) >= math.cos(DIRECTION_TOL_RAD)
        for segment in crossing:
            kind = "extension-line" if measured is None else _segment_kind(segment, measured)
            if kind == "dimension-line":
                continue
            if kind == "extension-line" and axial:
                continue
            offenders.append(
                f"{annotation.label!r} {kind} "
                f"({segment.x0 * 1000:.1f},{segment.y0 * 1000:.1f})-"
                f"({segment.x1 * 1000:.1f},{segment.y1 * 1000:.1f})mm"
            )
    if offenders:
        raise RuntimeError(
            f"pinion-arbor: {len(offenders)} extension line(s) cross the detail-A "
            "fence:\n  " + "\n  ".join(offenders)
        )
    _telemetry.success("pinion-arbor: no extension line crosses the detail-A fence")


def _view_dimensions(sheets: list[Any], owner: str) -> list[Any]:
    """The layout audit's dimensions owned by the view named ``owner``."""
    return [
        annotation
        for sheet in sheets
        for annotation in sheet.annotations
        if annotation.owner == owner and annotation.kind == "dim"
    ]


def _segment_distance(
    point: tuple[float, float],
    ends: tuple[tuple[float, float], tuple[float, float]],
) -> float:
    (x0, y0), (x1, y1) = ends
    dx, dy = x1 - x0, y1 - y0
    span = dx * dx + dy * dy
    if span == 0.0:
        return math.dist(point, (x0, y0))
    t = max(0.0, min(1.0, ((point[0] - x0) * dx + (point[1] - y0) * dy) / span))
    return math.dist(point, (x0 + t * dx, y0 + t * dy))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

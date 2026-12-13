r"""Create the manufacturing drawing for the transgear front nut (MHA-PD-29).

A turned brass pin-spanner nut: Ø.45 x .22, a .04 x 20° front bevel, #4-40
UNC tapped through, 2X Ø1/16 spanner holes on a Ø.28 circle in the front
face and a radial #0-80 tap for its set screw .100 from the rear face.  The
profile lies as it sits in the lathe (axis horizontal): the ``*Top`` view
turned a quarter turn, so model +Z runs LEFT and the rear face (z 0) is the
profile's right end, the bevelled front face its left end; the set screw's
tap on +Y faces the reader there.  The end view to its left (third angle,
looking along -Z from the +Z end, ``*Front`` turned the same quarter turn so
it projects from the profile) shows the front face: the tapped bore, and
the spanner holes on its vertical centreline, 90° from the set screw's tap
(+Y, the side facing the profile).  The rear face carries its thrust finish.
Each wall the nut knowingly holds under the .060 floor is stated as a plain fact
(drawing-guidelines.md rule 20), the set screw's under its callout, the
spanner holes' three in note 1 their callout flags: the owner's Ø1/16
holes on Ø.28 in a Ø.45 nut (owner ruling 2026-11-30, #3902, design F;
the walls are delegated ruling 2026-11-30 (Main), #3902, kind-minor
exceptions RV-01..RV-04 in cad/config/parts/pd-transgear-front-nut.yaml).
The spot for the set screw's cup is drilled at assembly (MHA-PD-00), not
on this sheet.  The sheet prints decimal inch (the part's
``drawing_unit``); the model keeps its millimetre nominals.

Run with SolidWorks open::

    uv run python cad\scripts\draw_pd_transgear_front_nut.py pd-transgear-front-nut
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    dimension_name,
    place_view,
    view_name,
)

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
from _drawing_dimensions import assert_imported_precision
from _drawing_finish import add_surface_finish
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_hole_callout import add_native_hole_callout, set_hole_callout_precision
from _drawing_leaders import set_near_side_diameter
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gear_drawing_entities import visible_circle_edge
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _hole_callout_thread_class import omit_title_block_thread_class
from _hole_spec import drill_process
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import drilled_limits, limits
from _printed_tolerance import angular_band_deg
from _session import run_build
from _surface_finish import surface_finish_by_key
import _telemetry
from pd_transgear_front_nut_spec import (
    BEVEL_ANGLE_DEG,
    BEVEL_AXIAL,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    FACE_DIA,
    ISOMETRIC_VIEW_SCALE,
    LENGTH,
    SET_SCREW_WALL_TEXT,
    SPANNER_WALL_TEXT,
    OD,
    SET_SCREW_AZIMUTH_DEG,
    SET_SCREW_STATION,
    SET_SCREW_TAP_DRILL,
    SET_SCREW_TAP_DRILL_DIA,
    SET_SCREW_TAP_PLACES,
    SET_SCREW_TAP_SPEC,
    SET_SCREW_THREAD,
    SET_SCREW_TAP_TO_BEVEL_WORST,
    SPANNER_CIRCLE_DIA,
    SPANNER_HOLE_ANGLES_DEG,
    SPANNER_HOLE_DEPTH,
    SPANNER_HOLE_DEPTH_PLACES,
    SPANNER_HOLE_DIA,
    SPANNER_HOLE_LIP_WORST,
    SPANNER_HOLE_PLACES,
    SPANNER_HOLE_SPEC,
    SPANNER_HOLE_TO_OD_WORST,
    SPANNER_HOLE_TO_THREAD_WORST,
    SURFACE_FINISHES,
    TAP_DRILL_DIA,
    TAP_SPEC,
    THREAD,
    UNIT,
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_transgear_front_nut"]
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

# A Ø11.4 x 5.6 nut: 5:1 keeps the four profile sizes, the three callouts and
# their wall rows legible on the landscape sheet.
SHEET_SCALE = (5.0, 1.0)
VIEW_SCALE = (5, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1] / 1000.0  # model mm -> sheet m
# The *Top view turned -90 degrees: model +Z runs to paper-left.
PROFILE_ANGLE = -math.pi / 2.0
PROFILE_CENTER = (0.210, 0.170)
# Third angle: the end view seen from the +Z end sits left of the profile on
# its axis, turned with it so it projects from it: both read model -X up,
# and the end view's right side (+Y, the set screw's tap) faces the
# profile's reader.  Run 20261130T233409731Z left the *Front unturned
# (+X right): its spanner holes then sat on the horizontal centreline that
# the profile projects the tap onto, while the iso shows the tap 90° from
# them, as the model cuts it (build: holes on ±X, tap on +Y).
END_ANGLE = PROFILE_ANGLE
END_CENTER = (0.085, PROFILE_CENTER[1])
ISO_CENTER = (0.345, 0.200)


def profile_x(z_mm: float) -> float:
    """Sheet x of model station ``z_mm`` on the lathe-wise profile."""
    return PROFILE_CENTER[0] - (z_mm - LENGTH / 2.0) * _S


_PROFILE_REAR_X = profile_x(0.0)
_PROFILE_FRONT_X = profile_x(LENGTH)
_PROFILE_TOP = PROFILE_CENTER[1] + OD * _S / 2.0
_PROFILE_BOTTOM = PROFILE_CENTER[1] - OD * _S / 2.0
# The bevel's foot on the top edge, where its angle to the O.D. line has its
# vertex (the part's driving angle, bevel to O.D.).  The angle's text sits
# on the bisector of the wedge between the bevel and the O.D. line run on
# ahead of the front face, so the sheet reads the bevel's own angle, not its
# supplement.
_BEVEL_FOOT_X = profile_x(LENGTH - BEVEL_AXIAL)
_BEVEL_ANGLE_TEXT_R = 0.018
_BEVEL_HALF = math.radians(BEVEL_ANGLE_DEG / 2.0)

# The profile carries every turned size and the set screw's station: the
# length and station under it, the O.D. right of the rear face, the bevel's
# leg above its corner and its angle ahead of the front face.  The O.D.
# stands past the rear-face finish's method row ("THRUST ON MHA-PD-30"):
# at 20 mm out (run 20261130T215040293Z) its dimension line ran through
# that row, whose 2.5 mm text reached 41.2 mm right of the symbol.  It
# stands past the set screw's callout too, which sits between its
# extension lines (SET_SCREW_CALLOUT_XY).
PROFILE_KEEP = {
    "NutLength": (PROFILE_CENTER[0], _PROFILE_BOTTOM - 0.022),
    "SetScrewStation": (
        (_PROFILE_REAR_X + profile_x(SET_SCREW_STATION)) / 2.0,
        _PROFILE_BOTTOM - 0.010,
    ),
    "NutOd": (_PROFILE_REAR_X + 0.085, PROFILE_CENTER[1]),
    # The .04 bevel leg is only 5.08 mm wide at 5:1 — narrower than the text —
    # so offset the text onto a clean horizontal shoulder right of the bevel's
    # foot extension line and outside arrowhead (rule 14).
    "BevelAxial": (
        _BEVEL_FOOT_X + 0.014,
        _PROFILE_TOP + 0.012,
    ),
    "BevelAngle": (
        _BEVEL_FOOT_X - _BEVEL_ANGLE_TEXT_R * math.cos(_BEVEL_HALF),
        _PROFILE_TOP - _BEVEL_ANGLE_TEXT_R * math.sin(_BEVEL_HALF),
    ),
}
# The spanner circle on the end view, up and right of its centre: its
# diameter line runs at about 50°, clear of the two holes on the vertical
# centreline and of the #4-40 leader's upper-left quadrant.
END_KEEP = {"SpannerCircle": (END_CENTER[0] + 0.032, END_CENTER[1] + 0.040)}


# Rule 20: each wall under the .060 floor stated as a plain fact, at the
# value the owner exception quotes (the spec's MINOR_EXCEPTIONS and wall
# texts), which the worst case never falls under: the set screw's under its
# callout, the spanner holes' three in numbered note 1, which their callout
# flags (rule 7: a callout carries at most two rows of words under its size
# line; run 20261130T233409731Z's carried all three).
SET_SCREW_CALLOUT_BELOW = f"THRU INTO THREAD\n{SET_SCREW_WALL_TEXT}"
SPANNER_WALL_NOTE_NUMBER = 1
SPANNER_CALLOUT_BELOW = f"SEE NOTE {SPANNER_WALL_NOTE_NUMBER}"
_SPANNER_WALLS = SPANNER_WALL_TEXT.splitlines()
SPANNER_WALL_NOTE = "\n".join(
    (
        f"{SPANNER_WALL_NOTE_NUMBER}. 2X SPANNER HOLES: {_SPANNER_WALLS[0]},",
        *(f"   {wall}," for wall in _SPANNER_WALLS[1:-1]),
        f"   {_SPANNER_WALLS[-1]}.",
    )
)

THREAD_CALLOUT_XY = (END_CENTER[0] - 0.040, END_CENTER[1] + 0.050)
# The spanner holes stand on the turned end view's vertical centreline (+X
# down).  The callout takes the lower hole, picked on its bottom rim (the
# diameter tie-break picks the -X hole, the upper one, whose leader would
# cross the whole face), and sits below-right of it under the O.D.
SPANNER_EDGE_XY = (
    END_CENTER[0],
    END_CENTER[1] - (SPANNER_CIRCLE_DIA + SPANNER_HOLE_DIA) / 2.0 * _S,
)
SPANNER_CALLOUT_XY = (END_CENTER[0] + 0.0455, END_CENTER[1] - 0.042)
# The set screw's callout stands right of the rear face between the O.D.'s
# extension lines, its leader leaving the tap's rim for the nearest edge,
# the rear face.  Run 20261130T233409731Z's, above the profile, crossed the
# O.D.'s upper extension line and ran 25.6 mm over the part.
SET_SCREW_CALLOUT_XY = (_PROFILE_REAR_X + 0.038, PROFILE_CENTER[1] + 0.017)
# Native Hole Wizard length variables: the #43 prints .XXX (the DRILLED
# HOLES row); the 1/16 and the 3/64 print their exact decimals, .0625 and
# .0469 (rule 3; run 20261130T233409731Z printed the rounded .063 and .05),
# the spanner depth .XX.
TAP_CALLOUT_PRECISION = {"hw-thrutapdrldia": 3}
SPANNER_CALLOUT_PRECISION = {
    "hw-diam": SPANNER_HOLE_PLACES,
    "hw-depth": SPANNER_HOLE_DEPTH_PLACES,
}
# Rule 26: size first, then process, then depth.  Each named drill follows
# its exact decimal in parentheses (``2X Ø.0625 (1/16 DRILL) ↧ .09``,
# ``Ø.0469 (3/64 DRILL) THRU``); run 20261130T233409731Z's prefix put
# ``1/16 DRILL 2X`` ahead of the size.
SPANNER_DRILL_TEXT = f"({drill_process(SPANNER_HOLE_SPEC)})"
SET_SCREW_DRILL_TEXT = f"({SET_SCREW_TAP_DRILL} DRILL)"
# A tap's drill size is <hw-tapdrldia>, or <hw-thrutapdrldia> on a THRU tap
# (draw_dt_crank_arm); the set screw's runs up to the next face.
_TAP_DRILL_VARIABLES = ("hw-tapdrldia", "hw-thrutapdrldia")
# SolidWorks pins its own "<size> Tapped Hole" note beside each tap's native
# callout, which already states the thread: run 20261130T215040293Z printed
# '#4-40 Tapped Hole' across the end view's outline and centre mark and
# '#0-80 Tapped Hole' across the O.D. dimension line.  The final sweep
# deletes both, one per tap.
TAPPED_HOLE_NOTE = "Tapped Hole"
TAPPED_HOLE_NOTES = 2

# The rear face's thrust finish: picked on its edge below the axis, the
# symbol stood far enough right of the rear face (+18 mm) for the ~6.35 mm
# bent-leader shoulder plus a clear ~33° arrowed run onto the face, while its
# method row stays well left of the O.D. text and below the set-screw callout.
# At +6 mm the bent shoulder reached the vertical rear edge and buried the
# arrowhead vertically along it.
REAR_FACE_PICK = (
    _PROFILE_REAR_X,
    PROFILE_CENTER[1] - (TAP_DRILL_DIA + OD) / 4.0 * _S,
)
REAR_FACE_SYMBOL = (_PROFILE_REAR_X + 0.018, _PROFILE_BOTTOM + 0.004)
FINISH_CHAR_HEIGHT = 0.0025
ISO_NOTE_XY = (0.320, 0.150)

# Feature-export declarations (cad/docs/pipeline/features-travelers.md) in
# the part frame (revolved about +Z; rear face at z = 0 is the length datum,
# front face at z = LENGTH).  Turned sizes use .XX, the bevel's angle the
# angular row; the tap drills and the spanner holes the DRILLED HOLES row.
# The sheet's one note is the spanner holes' walls, under the name
# export_features reads a drawing's notes by.
DRAWING_NOTES = SPANNER_WALL_NOTE
# Top-left of the note: under the end view and its spanner callout, inside
# the left border, clear of the title block.
NOTES_XY = (0.016, 0.085)
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_transgear_front_nut"
part_metadata(
    model_sources=("LENGTH", "OD", "TAP_DRILL_DIA", "BEVEL_AXIAL", "BEVEL_ANGLE_DEG"),
    precision_sources=("DRAWING_PRECISION_BY_NAME",),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("LENGTH",)),
        "outward": ([0.0, 0.0, -1.0], ("LENGTH",)),
        "mate": ("MHA-PD-30", ("REAR_FACE_TARGET",)),
    },
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), LENGTH),),
    requirements=("length",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": LENGTH}, ("LENGTH",)),
        "outward": ([0.0, 0.0, 1.0], ("LENGTH",)),
        "length": (
            limits(LENGTH, _P["NutLength"], unit=UNIT),
            ("LENGTH", "UNIT", (_SELF, "PROFILE_KEEP")),
        ),
        "length_nominal": (LENGTH, ("LENGTH",)),
        "length_from": ("datum_end", ((_SELF, "PROFILE_KEEP"),)),
    },
    precision={"length": _P["NutLength"]},
)
# The turned O.D., an outside cylinder from the rear face to the bevel's
# foot (the drilled_block adapter's turned outside, as the disc hub's and
# the drive collar's), so the traveler binds the nut's envelope from it.
requirement(
    "outer",
    kind="outside_cylinder",
    faces=(CylinderFace(OD),),
    requirements=("dia",),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("OD",)),
        "at": ([0.0, 0.0, 0.0], ("OD",)),
        "span": ([0.0, LENGTH - BEVEL_AXIAL], ("LENGTH", "BEVEL_AXIAL")),
        "dia": (
            limits(OD, _P["NutOd"], unit=UNIT),
            ("OD", "UNIT", (_SELF, "PROFILE_KEEP")),
        ),
        "nominal_dia": (OD, ("OD",)),
        "length_nominal": (LENGTH - BEVEL_AXIAL, ("LENGTH", "BEVEL_AXIAL")),
    },
    precision={"dia": _P["NutOd"]},
)
requirement(
    "bevel",
    kind="chamfer",
    faces=(ConeFace(BEVEL_ANGLE_DEG),),
    requirements=("leg", "angle_deg"),
    fields={
        "leg": (
            limits(BEVEL_AXIAL, _P["BevelAxial"], unit=UNIT),
            ("BEVEL_AXIAL", "UNIT", (_SELF, "PROFILE_KEEP")),
        ),
        "leg_nominal": (BEVEL_AXIAL, ("BEVEL_AXIAL",)),
        "angle_deg": (
            limits(
                BEVEL_ANGLE_DEG,
                _P["BevelAngle"],
                (angular_band_deg(unit=UNIT), -angular_band_deg(unit=UNIT)),
            ),
            ("BEVEL_ANGLE_DEG", "UNIT", (_SELF, "PROFILE_KEEP")),
        ),
        "angle_nominal": (BEVEL_ANGLE_DEG, ("BEVEL_ANGLE_DEG",)),
        "face_dia": (FACE_DIA, ("FACE_DIA",)),
        "edge_of": ("outer", ((_SELF, "PROFILE_KEEP"),)),
        "at_end": ("far_end", ((_SELF, "PROFILE_KEEP"),)),
    },
    precision={"leg": _P["BevelAxial"], "angle_deg": _P["BevelAngle"]},
)
requirement(
    "tap",
    kind="threaded_hole",
    faces=(CylinderFace(TAP_DRILL_DIA),),
    requirements=("thread", "dia", "thru"),
    fields={
        "axis": ([0.0, 0.0, 1.0], ("TAP_SPEC",)),
        "at": ([0.0, 0.0, 0.0], ("TAP_SPEC",)),
        "span": ([0.0, LENGTH], ("LENGTH",)),
        "thread": (f"{THREAD} UNC-2B", ("THREAD", "TAP_SPEC")),
        "dia": (
            drilled_limits(TAP_DRILL_DIA, 3, unit=UNIT),
            ("TAP_DRILL_DIA", "UNIT", (_SELF, "THREAD_CALLOUT_XY")),
        ),
        "nominal_dia": (TAP_DRILL_DIA, ("TAP_DRILL_DIA",)),
        "thru": (True, ("TAP_SPEC",)),
        "mate": ("MHA-PD-23", ("THREAD",)),
        "callout": (f"{THREAD} UNC THRU ALL", ("THREAD", (_SELF, "THREAD_CALLOUT_XY"))),
    },
    precision={"dia": 3},
)
# The two spanner holes, blind in the front face on local ±X, the shop-made
# pin spanner's pins (two Ø1/16 on .28 centres).  Their three walls under
# the floor are stated in note 1, which their callout flags (rule 20).
for _index, _angle in enumerate(SPANNER_HOLE_ANGLES_DEG, 1):
    _x = SPANNER_CIRCLE_DIA / 2.0 * math.cos(math.radians(_angle))
    requirement(
        f"spanner_hole_{_index}",
        kind="hole",
        faces=(CylinderFace(SPANNER_HOLE_DIA, contains_x_mm=_x),),
        requirements=("dia", "depth", "bolt_circle_dia"),
        fields={
            "at": ([_x, 0.0, LENGTH], ("SPANNER_CIRCLE_DIA", "SPANNER_HOLE_ANGLES_DEG")),
            "axis": ([0.0, 0.0, -1.0], ("SPANNER_HOLE_SPEC",)),
            "dia": (
                drilled_limits(SPANNER_HOLE_DIA, SPANNER_HOLE_PLACES, unit=UNIT),
                (
                    "SPANNER_HOLE_DIA",
                    "SPANNER_HOLE_PLACES",
                    "UNIT",
                    (_SELF, "SPANNER_CALLOUT_XY"),
                ),
            ),
            "nominal_dia": (SPANNER_HOLE_DIA, ("SPANNER_HOLE_DIA",)),
            "depth": (
                limits(SPANNER_HOLE_DEPTH, SPANNER_HOLE_DEPTH_PLACES, unit=UNIT),
                ("SPANNER_HOLE_DEPTH", "UNIT", (_SELF, "SPANNER_CALLOUT_PRECISION")),
            ),
            "process": ("drill", ("SPANNER_HOLE_SPEC",)),
            "bolt_circle_dia": (
                limits(SPANNER_CIRCLE_DIA, _P["SpannerCircle"], unit=UNIT),
                ("SPANNER_CIRCLE_DIA", "UNIT", (_SELF, "END_KEEP")),
            ),
            "bolt_circle_dia_nominal": (SPANNER_CIRCLE_DIA, ("SPANNER_CIRCLE_DIA",)),
            "angle_deg": (_angle, ("SPANNER_HOLE_ANGLES_DEG",)),
            "count": (len(SPANNER_HOLE_ANGLES_DEG), ("SPANNER_HOLE_ANGLES_DEG",)),
            "od_wall_min": (
                SPANNER_HOLE_TO_OD_WORST,
                ("SPANNER_HOLE_TO_OD_WORST", "SPANNER_WALL_TEXT", (_SELF, "DRAWING_NOTES")),
            ),
            "lip_wall_min": (
                SPANNER_HOLE_LIP_WORST,
                ("SPANNER_HOLE_LIP_WORST", "SPANNER_WALL_TEXT", (_SELF, "DRAWING_NOTES")),
            ),
            "thread_wall_min": (
                SPANNER_HOLE_TO_THREAD_WORST,
                (
                    "SPANNER_HOLE_TO_THREAD_WORST",
                    "SPANNER_WALL_TEXT",
                    (_SELF, "DRAWING_NOTES"),
                ),
            ),
        },
        precision={"dia": SPANNER_HOLE_PLACES, "bolt_circle_dia": _P["SpannerCircle"]},
    )
# The set screw's #0-80 tap: radial on +Y through the wall into the thread,
# at its station from the rear face; its wall to the bevel's foot stated
# under it.
requirement(
    "set_screw_tap",
    kind="threaded_hole",
    faces=(CylinderFace(SET_SCREW_TAP_DRILL_DIA),),
    requirements=("thread", "dia", "station"),
    fields={
        "at": (
            [0.0, OD / 2.0, SET_SCREW_STATION],
            ("OD", "SET_SCREW_STATION", "SET_SCREW_AZIMUTH_DEG"),
        ),
        "axis": ([0.0, -1.0, 0.0], ("SET_SCREW_AZIMUTH_DEG",)),
        "thread": (f"{SET_SCREW_THREAD} UNF-2B", ("SET_SCREW_THREAD", "SET_SCREW_TAP_SPEC")),
        "dia": (
            drilled_limits(SET_SCREW_TAP_DRILL_DIA, SET_SCREW_TAP_PLACES, unit=UNIT),
            (
                "SET_SCREW_TAP_DRILL_DIA",
                "SET_SCREW_TAP_PLACES",
                "UNIT",
                (_SELF, "SET_SCREW_CALLOUT_XY"),
            ),
        ),
        "nominal_dia": (SET_SCREW_TAP_DRILL_DIA, ("SET_SCREW_TAP_DRILL_DIA",)),
        "into": ("tap", ((_SELF, "SET_SCREW_CALLOUT_BELOW"),)),
        "station": (
            limits(SET_SCREW_STATION, _P["SetScrewStation"], unit=UNIT),
            ("SET_SCREW_STATION", "UNIT", (_SELF, "PROFILE_KEEP")),
        ),
        "station_nominal": (SET_SCREW_STATION, ("SET_SCREW_STATION",)),
        "station_from": ("datum_end", ((_SELF, "PROFILE_KEEP"),)),
        "angle_deg": (SET_SCREW_AZIMUTH_DEG, ("SET_SCREW_AZIMUTH_DEG",)),
        "wall_min": (
            SET_SCREW_TAP_TO_BEVEL_WORST,
            ("SET_SCREW_TAP_TO_BEVEL_WORST", "SET_SCREW_WALL_TEXT"),
        ),
    },
    precision={"dia": SET_SCREW_TAP_PLACES, "station": _P["SetScrewStation"]},
)


# IDisplayDimension text definitions (5..8) and the parts SetText writes them
# through (1..4); 8 is the CalloutBelow definition.
_HOLE_CALLOUT_DEFINITION_PARTS = ((5, 1), (6, 2), (7, 3), (8, 4))
_CALLOUT_BELOW_DEFINITION = 8


def _set_callout_below(display: Any, text: str, *, label: str) -> None:
    """Write ``text`` as a native hole callout's last rows (its CalloutBelow
    definition), leaving the size and depth rows associative."""
    native = _early_bound(display, "IDisplayDimension")
    if str(native.GetText(_CALLOUT_BELOW_DEFINITION) or "").strip():
        raise RuntimeError(f"{label}: the callout already prints below")
    native.SetText(4, text)  # swDimensionTextCalloutBelow
    if str(native.GetText(_CALLOUT_BELOW_DEFINITION) or "").rstrip() != text:
        raise RuntimeError(f"{label}: the callout's rows below did not persist")


def drill_after_size(
    definitions: dict[int, str], variable: str, drill_text: str
) -> dict[int, str]:
    """Rule 26: put ``drill_text`` right after the callout's one native
    ``<variable>`` size, so the row reads size, process, then depth."""
    token = f"<{variable}>"
    joined = "\n".join(definitions.values())
    if joined.count(token) != 1 or drill_text in joined:
        raise RuntimeError(f"callout lacks one bare {token}: {definitions!r}")
    return {
        part: text.replace(token, f"{token} {drill_text}")
        for part, text in definitions.items()
    }


def _name_drill_after_size(
    display: Any, variable: str, drill_text: str, *, label: str
) -> None:
    """Write :func:`drill_after_size` into a native callout's definitions,
    keeping every Hole Wizard variable, and prove it resolved."""
    native = _early_bound(display, "IDisplayDimension")
    definitions = {
        definition: str(native.GetText(definition) or "")
        for definition, _part in _HOLE_CALLOUT_DEFINITION_PARTS
    }
    updated = drill_after_size(definitions, variable, drill_text)
    for definition, part in _HOLE_CALLOUT_DEFINITION_PARTS:
        if updated[definition] != definitions[definition]:
            native.SetText(part, updated[definition])
    persisted = {
        definition: str(native.GetText(definition) or "")
        for definition, _part in _HOLE_CALLOUT_DEFINITION_PARTS
    }
    resolved = "\n".join(
        str(native.GetText(part) or "") for _definition, part in _HOLE_CALLOUT_DEFINITION_PARTS
    )
    if (
        persisted != updated
        or resolved.count(drill_text) != 1
        or resolved.lstrip().startswith(drill_text)
    ):
        raise RuntimeError(
            f"{label}: the drill did not persist after its size: "
            f"definitions={persisted!r}, resolved={resolved!r}"
        )
    _telemetry.info(f"{label}: {resolved!r}")


def _tap_drill_variable(display: Any, label: str) -> str:
    """The one native drill-size variable a tap callout carries."""
    native = _early_bound(display, "IDisplayDimension")
    definition = "\n".join(
        str(native.GetText(definition) or "")
        for definition, _part in _HOLE_CALLOUT_DEFINITION_PARTS
    )
    names = [name for name in _TAP_DRILL_VARIABLES if f"<{name}>" in definition]
    if len(names) != 1:
        raise RuntimeError(f"{label}: no single tap drill variable in {definition!r}")
    return names[0]


def _assert_native_thread(display: Any, thread: str, series: str, label: str) -> None:
    """Read the real Hole Wizard callout; never substitute typed text."""
    display = _early_bound(display, "IDisplayDimension")
    texts = [display.GetText(part) for part in (1, 2, 3, 4)]
    if any(not isinstance(text, str) for text in texts):
        raise RuntimeError(f"{label}: invalid native callout readback")
    resolved = "".join(texts).replace(" ", "").replace("#", "").upper()
    if thread.replace("#", "") not in resolved or series not in resolved:
        raise RuntimeError(f"{label}: native callout lacks the source thread: {texts!r}")


def _omit_thread_class(display: Any, spec: Any, label: str) -> None:
    """Rule 2: the title block's THREADS row owns class 2B."""
    if spec.thread_class != "2B":
        raise RuntimeError(f"{label}: only the title block's class 2B may be omitted")
    omit_title_block_thread_class(display, label=label)
    native = _early_bound(display, "IDisplayDimension")
    resolved = [str(native.GetText(part) or "") for part in (1, 2, 3, 4)]
    if any(spec.thread_class in text for text in resolved):
        raise RuntimeError(f"{label}: the callout still prints its class: {resolved!r}")


# swCenterMarkStyle_e.swCenterMark_Single
CENTER_MARK_SINGLE = 2


def _mark_axis(adapter: Any, view: Any) -> None:
    """One centre mark on the tapped bore, picked on its left rim."""
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    if not drawing.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate the nut end view")
    draw.ClearSelection2(True)
    if not draw.Extension.SelectByID2(
        "",
        "EDGE",
        END_CENTER[0] - TAP_DRILL_DIA * _S / 2.0,
        END_CENTER[1],
        0.0,
        False,
        0,
        null_callout(),
        0,
    ):
        raise RuntimeError("failed to select the nut's tapped bore circle")
    mark = drawing.InsertCenterMark3(CENTER_MARK_SINGLE, False, False)
    draw.ClearSelection2(True)
    if mark is None:
        raise RuntimeError("failed to centre-mark the nut's tapped bore")


def _use_iso_1302_2002_surface_finish(drawing_model: Any) -> None:
    """Use ISO 1302:2002 (aligned with ASME Y14.36-2018) for surface-texture
    symbols so SolidWorks omits the ISO 21920-1 profile dash above the triangle."""
    extension = _early_bound(drawing_model.Extension, "IModelDocExtension")
    preference = _sw_type_info.constant("swDetailingSFSymbolStandard")
    option = _sw_type_info.constant("swDetailingNoOptionSpecified")
    standard = _sw_type_info.constant("swDetailingSFSymbolStandard_1302_2002")
    if not extension.SetUserPreferenceInteger(preference, option, standard):
        raise RuntimeError("failed to set ISO 1302:2002 surface-finish standard")
    if int(extension.GetUserPreferenceInteger(preference, option)) != standard:
        raise RuntimeError("ISO 1302:2002 surface-finish standard did not persist")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open transgear-front-nut source", adapter.open_model(str(SOURCE)))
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
    _use_iso_1302_2002_surface_finish(drawing_model)
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Transgear Front Nut Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "transgear cluster front pin-spanner nut; turned brass",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    end = place_view(adapter, str(SOURCE), "*Front", *END_CENTER, scale=VIEW_SCALE)
    profile = place_view(adapter, str(SOURCE), "*Top", *PROFILE_CENTER, scale=VIEW_SCALE)
    for view, angle, label in (
        (end, END_ANGLE, "the nut end view"),
        (profile, PROFILE_ANGLE, "the nut profile"),
    ):
        native_view = _early_bound(view, "IView")
        native_view.Angle = angle
        if abs(math.remainder(float(native_view.Angle) - angle, 2.0 * math.pi)) > 1e-9:
            raise RuntimeError(f"failed to turn {label} a quarter turn")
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
        view_label="nut end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    profile_annotations = curate_view_dimensions(
        adapter,
        profile,
        keep=PROFILE_KEEP,
        view_label="nut profile",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*end_annotations, *profile_annotations]
    if {dimension_name(adapter, item) for item in annotations} != set(
        END_KEEP
    ) | set(PROFILE_KEEP):
        raise RuntimeError("the nut sheet did not import every marked dimension")
    # Decimal places (and so the general-tolerance row each claims) are
    # authored on the part; the sheet only proves the import kept them.
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    _mark_axis(adapter, end)
    add_view_centerline(
        adapter,
        profile,
        face_xy=(PROFILE_CENTER[0], PROFILE_CENTER[1] + OD * _S / 4.0),
        label="front nut axis centerline",
    )

    thread_callout = add_native_hole_callout(
        adapter,
        end,
        edge=visible_circle_edge(adapter, end, TAP_DRILL_DIA),
        callout_xy=THREAD_CALLOUT_XY,
        label=f"nut {THREAD} through thread",
    )
    _assert_native_thread(thread_callout, THREAD, "UNC", "nut #4-40 tap")
    _omit_thread_class(thread_callout, TAP_SPEC, "nut #4-40 tap")
    set_hole_callout_precision(
        thread_callout, TAP_CALLOUT_PRECISION, label="nut #4-40 tap"
    )
    # Run 20261130T233409731Z: the tap's leader ran through the bore to its
    # centre, across the Ø.28's dimension line.  It now comes in from
    # outside and stops on the bore's near rim (the washer's bore form).
    set_near_side_diameter(
        _early_bound(thread_callout, "IDisplayDimension").GetAnnotation(),
        "nut #4-40 tap near-side leader",
    )

    spanner_callout = add_native_hole_callout(
        adapter,
        end,
        edge_xy=SPANNER_EDGE_XY,
        callout_xy=SPANNER_CALLOUT_XY,
        label="nut spanner holes",
    )
    set_hole_callout_precision(
        spanner_callout, SPANNER_CALLOUT_PRECISION, label="nut spanner holes"
    )
    _name_drill_after_size(
        spanner_callout, "hw-diam", SPANNER_DRILL_TEXT, label="nut spanner holes"
    )
    _set_callout_below(spanner_callout, SPANNER_CALLOUT_BELOW, label="nut spanner holes")

    # The radial tap faces the reader on the profile: picked on its rim at
    # the axis line, a radius ahead of its station.
    set_screw_callout = add_native_hole_callout(
        adapter,
        profile,
        edge_xy=(
            profile_x(SET_SCREW_STATION + SET_SCREW_TAP_DRILL_DIA / 2.0),
            PROFILE_CENTER[1],
        ),
        callout_xy=SET_SCREW_CALLOUT_XY,
        label="nut set-screw tap",
    )
    _assert_native_thread(set_screw_callout, SET_SCREW_THREAD, "UNF", "nut #0-80 tap")
    _omit_thread_class(set_screw_callout, SET_SCREW_TAP_SPEC, "nut #0-80 tap")
    set_screw_drill = _tap_drill_variable(set_screw_callout, "nut #0-80 tap")
    set_hole_callout_precision(
        set_screw_callout, {set_screw_drill: SET_SCREW_TAP_PLACES}, label="nut #0-80 tap"
    )
    _name_drill_after_size(
        set_screw_callout, set_screw_drill, SET_SCREW_DRILL_TEXT, label="nut #0-80 tap"
    )
    _set_callout_below(
        set_screw_callout, SET_SCREW_CALLOUT_BELOW, label="nut set-screw tap"
    )
    if add_note(adapter, DRAWING_NOTES, *NOTES_XY) is None:
        raise RuntimeError("failed to add the nut's spanner-hole wall note")
    rebuild_drawing(adapter, label="nut callouts, leaders and note")

    add_surface_finish(
        adapter,
        profile,
        edge_xy=REAR_FACE_PICK,
        leader_attach_xy=REAR_FACE_PICK,
        symbol_xy=REAR_FACE_SYMBOL,
        control=surface_finish_by_key(SURFACE_FINISHES, "washer_face"),
        label="nut rear face finish",
        char_height=FINISH_CHAR_HEIGHT,
    )

    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Transgear Front Nut Manufacturing Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        redundant_note_substrings=(TAPPED_HOLE_NOTE,),
        expected_redundant_notes=TAPPED_HOLE_NOTES,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

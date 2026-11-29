r"""Create the manufacturing drawing for the transgear drive collar (MHA-PD-22).

The end view shows the round bore, the two axial drive holes and the flat
pin's hole.  An axial section through the flat pin's hole shows that blind
ream, the turned diameters and the fitted body/pilot lengths.  The saved
body dimension is REF; its linked assembly step faces the actual rear
reaction face on F.
No roughness symbol is added to these clamp faces (drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates)).
"""

from __future__ import annotations

import argparse
import math
import sys
import textwrap
from typing import Any

from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
    auto_center_marks,
    dimension_name,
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
from _drawing_edge_dimensions import add_edge_dimension
from _drawing_notes import add_property_linked_note, property_link
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _gtol_torus import TorusFace
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _part_properties import part_drawing_unit
from _printed_limits import drilled_limits, limits
from _section_axis import position_section_caption
from _session import run_build
import _config
import _telemetry
from pd_paper_drive_assembly_steps import step_ref
from pd_transgear_drive_collar_spec import (
    BODY_BLANK_LENGTH_MIN,
    BODY_SUPPLY_NOTE,
    BORE_CALLOUT,
    BORE_CORE_CLEARANCE,
    BORE_DIA,
    DOWEL_NUMBER,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION_BY_NAME,
    DRAWING_REFERENCE_PRECISION,
    DRIVE_PIN_COLLAR_RIM_WORST,
    FLAT_PIN_CENTRE,
    FLAT_PIN_CENTRE_TOL,
    FLAT_PIN_FLOOR,
    FLAT_PIN_FLOOR_LIMITS,
    FLAT_PIN_HOLE_BAND,
    FLAT_PIN_HOLE_CALLOUT,
    FLAT_PIN_HOLE_DEPTH_REF,
    FLAT_PIN_HOLE_DIA,
    FLAT_PIN_HOLE_SUFFIX,
    FLAT_PIN_NUMBER,
    FLAT_PIN_WEB_WORST,
    LENGTH,
    LENGTH_FITTED_MAX,
    LENGTH_FITTED_MIN,
    OD,
    OD_BAND,
    OVERALL_LENGTH,
    PILOT_BLANK_LENGTH_MIN,
    PILOT_DIA,
    PILOT_DIA_BAND,
    PILOT_LENGTH,
    PILOT_LENGTH_FITTED_MAX,
    PILOT_LENGTH_FITTED_MIN,
    PILOT_SUPPLY_NOTE,
    PIN_CIRCLE_RADIUS,
    PIN_HOLE_BAND,
    PIN_HOLE_CALLOUT,
    PIN_HOLE_DIA,
    PIN_CENTRE_SHIFT_MAX,
    REAR_BREAK,
    REAR_BREAK_CALLOUT,
    REAR_BREAK_LIMITS,
    REAR_BREAK_SUFFIX,
    SHAFT_NUMBER,
    SPROCKET_NUMBER,
    TRIAL_NOTE,
    UNDERCUT_CORNER_R_MAX,
    UNDERCUT_DIA,
    UNDERCUT_R_LIMITS,
    UNDERCUT_WIDTH,
    UNDERCUT_WIDTH_PLACES,
    UNIT,
)

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["pd_transgear_drive_collar"]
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

# 4:1 exposes the .0615 flat-pin ream in section and both axial dowel holes.
SHEET_SCALE = (4.0, 1.0)
VIEW_SCALE = (4, 1)
_S = SHEET_SCALE[0] / SHEET_SCALE[1]
# 5 mm left of the sheet's middle-left: the section's flat-pin size block,
# its 26-character mate row ending at its dimension line by the rear face,
# needs that room clear of the end view's outline.
END_CENTER = (0.095, 0.165)
SIDE_CENTER = (0.235, END_CENTER[1])
# Right of the section, clear of the outside diameter's mate callout.
ISO_CENTER = (0.380, END_CENTER[1])
ISO_SCALE = (2, 1)
HALF_OD = OD * _S / 2000.0
HALF_PILOT = PILOT_DIA * _S / 2000.0
PIN_R = PIN_CIRCLE_RADIUS * _S / 1000.0
# The section is turned to the same frame as *Right: rear left, pilot right,
# +Y up. Its ink is centred on the full turned body's bounding box.
_SEAT_X = SIDE_CENTER[0] + (LENGTH - PILOT_LENGTH) * _S / 2000.0
_REAR_X = _SEAT_X - LENGTH * _S / 1000.0
_PILOT_X = _SEAT_X + PILOT_LENGTH * _S / 1000.0
# SolidWorks draws a diameter's leader from the shoulder under its last
# callout line THROUGH the circle's centre to the far rim (farm run
# 20261009T224545531Z: the bore's leader from above crossed the upper pin
# hole, and the pin's from below crossed the bore). So each text stands where
# that whole line is clear: the bore's up and right of the end view, above
# section line A's arrow, its mate lines hanging toward the bore; the
# dimensioned (+Y) pin hole's up and left of that hole, outside the part.
# Each pin location reads left of the view, its text toward the outer witness
# so its note link stays between the witnesses and clear of the rim. The -Y
# text's top line stands clear under the axis, where the +Y dimension line
# starts (run 20261031T205208603Z: that line struck it).  The bore's leader
# from up and right leaves the bore lower left, clear of the flat pin's hole
# straight below the axis.
_BORE_TEXT_HALF = 0.017
_PIN_TEXT_HALF = 0.022
END_KEEP = {
    "BoreDia": (END_CENTER[0] + 0.048 + _BORE_TEXT_HALF, END_CENTER[1] + 0.063),
    "PinPosDia": (END_CENTER[0] - 0.018 - _PIN_TEXT_HALF, END_CENTER[1] + 0.061),
    "PinPosY": (END_CENTER[0] - HALF_OD - 0.025, END_CENTER[1] + PIN_R * 0.65),
    "PinNegY": (END_CENTER[0] - HALF_OD - 0.025, END_CENTER[1] - PIN_R * 0.35 - 0.006),
}
# SolidWorks put "SECTION A-A / SCALE 4:1" just under the section, where the
# fitted-length row's dimension line (about 11 mm under the view, under its
# two-line text) ran through "SECTION" (machinist review of bcdc09b35): the
# caption, top-centre anchored, now stands 25 mm under the view, clear of
# that line and above the notes block. The two
# fitted lengths share one row just under the section, each with only a
# pointer to its sheet note: the pilot's text right of its short span, the
# body's left of the rear witness, which struck it inside its own span
# (baseline run 20261031T145011192Z). The overall reference reads above
# the section. Both diameters read right of the pilot face, each mate
# callout clear of the other.
#
# The flat pin's ream lies below the axis.  Its floor station reads on its
# own row between the section and the fitted-length row (both drop 6 mm to
# make room), its witnesses running down from the seat-face origin and the
# floor; its text stands outside left of that 9 mm span, between the floor's
# and the rear face's witnesses (run 20261111T212425353Z: centred in the span
# it reached the seat-face witness).  Its size reads left of the rear face,
# its process and REF depth after the value and two mate rows under it, the
# whole block ending at its dimension line
# (SOLIDWORKS sets a vertical dimension's outside text there, run
# 20261111T234324465Z), clear of the end view; that line stands 2 mm short of
# where the size's witnesses start, room for the 26-character mate row.  The
# centre's span crosses the size's, so the centre's dimension line stands in
# the 4 mm between the rear face and where the size's witnesses start (the ream's
# sketch runs 1 mm past the face): neither crosses the other's witness (run
# 20261111T212425353Z: the line struck the size's).  Its text reads outside
# its span above the axis, under the rear break's witnesses.
#
# The rear mouth's break leg reads on one line, its angle as the suffix, up
# and left of the +Y mouth, its two mate rows under it, the block ending at
# its dimension line as it rises in air left of the rear face, under the
# overall reference's row and clear of its rear witness; that line's lower
# arrow runs down past its span, so it stands 4 mm clear of the centre's
# text (run 20261111T234324465Z: the arrow touched ".118").
_LENGTH_ROW_Y = SIDE_CENTER[1] - HALF_OD - 0.012
SECTION_CAPTION_XY = (SIDE_CENTER[0], SIDE_CENTER[1] - HALF_OD - 0.025)
_FLAT_PIN_Y = SIDE_CENTER[1] - FLAT_PIN_CENTRE * _S / 1000.0
_BORE_EDGE_Y = SIDE_CENTER[1] + BORE_DIA * _S / 2000.0
_FLAT_PIN_FLOOR_X = _SEAT_X - FLAT_PIN_FLOOR * _S / 1000.0
# The ream's sketch line ends 1 mm (build_pd_transgear_drive_collar._OVERRUN)
# past the rear face, where the size's witnesses start.
_REAM_RUN_X = _REAR_X - 1.0 * _S / 1000.0
SIDE_KEEP = {
    "PilotLength": (_PILOT_X + 0.019, _LENGTH_ROW_Y),
    "CollarLength": (_REAR_X - 0.018, _LENGTH_ROW_Y),
    # 22 mm above the axis: round 1's OD text on the axis line ran into the
    # pilot's "CLEARS BORE" beside it; raised, it reads between the OD's
    # upper extension line and the pilot block's top.  Its rows start right
    # of the end of the pilot's upper extension line (machinist review r3
    # of d2c6f37: at +69 mm that line ran into the "C" of "CLEARS").
    "CollarDia": (_PILOT_X + 0.078, SIDE_CENTER[1] + 0.022),
    # The pilot's Ø stands 16 mm farther out than the undercut's (owner
    # ruling (Pedro), 2026-11-29, option A), so the undercut's Ø.360 reads
    # on its own line between the pilot's front face and the pilot's
    # three-row block: Ø.360 spans x 0.258..0.272, the block from 0.276.
    "PilotDia": (_PILOT_X + 0.038, SIDE_CENTER[1]),
    "UndercutDia": (_PILOT_X + 0.012, SIDE_CENTER[1]),
    "FlatPinFloor": ((_REAR_X + _FLAT_PIN_FLOOR_X) / 2.0, SIDE_CENTER[1] - HALF_OD - 0.005),
    "FlatPinCentre": (_REAR_X - 0.0025, SIDE_CENTER[1] + 0.006),
    # The block centres on its text point: its size row stands under the
    # ream's lower witness (run 20261117T122426763Z, centred 3.5 mm higher
    # with no row over the value: that witness struck "(.163)").
    "FlatPinDia": (_REAR_X - 0.007, _FLAT_PIN_Y - 0.0095),
    "RearBreak": (_REAR_X - 0.029, _BORE_EDGE_Y + 0.015),
}
OVERALL_TEXT_XY = ((_REAR_X + _SEAT_X) / 2.0, SIDE_CENTER[1] + HALF_OD + 0.010)
# Physical annular end-face picks, inside the pilot and clear of the bore.
# The rear-face bore edge is air, not a length witness.
_OVERALL_PICK_Y = SIDE_CENTER[1] + PILOT_DIA * 3.0 * _S / 8000.0
OVERALL_PICKS = ((_PILOT_X, _OVERALL_PICK_Y), (_REAR_X, _OVERALL_PICK_Y))
# DETAIL B: the pilot-root undercut where the MHA-PD-09 wheel seats (owner
# ruling (Pedro), 2026-11-29, option A).  At 4:1 the undercut is 6 mm wide
# and its seat corner's R.005 half a millimetre, so its width and that
# corner print on their model dimensions in a 10:1 native detail of the +Y
# root (draw_dt_crank_handle_pivot_screw's relief detail: the relief's Ø on
# the side view, its lead in the detail); the undercut's Ø prints on the
# section (SIDE_KEEP "UndercutDia"), its diameter line running through the
# axis, which no detail of the root takes in.
DETAIL_LETTER = "B"
DETAIL_SCALE = (10, 1)
_DS = DETAIL_SCALE[0] / DETAIL_SCALE[1] / 1000.0
# (model station z, radius): mid-undercut, 0.2 mm over its floor.  The
# fence takes in the seat face's corner, the floor, the step to the pilot
# and the seat face's foot (the root arc's tangent point), so both of the
# width's points and the corner's arc lie inside and import into the detail.
DETAIL_FOCUS_MM = (-UNDERCUT_WIDTH / 2.0, UNDERCUT_DIA / 2.0 + 0.2)
DETAIL_RADIUS_MM = 1.5
_FENCE_MARGIN_MM = 0.3
_UNDERCUT_CORNERS_MM = (
    (0.0, UNDERCUT_DIA / 2.0),
    (0.0, UNDERCUT_DIA / 2.0 + UNDERCUT_CORNER_R_MAX),
    (-UNDERCUT_WIDTH, UNDERCUT_DIA / 2.0),
    (-UNDERCUT_WIDTH, PILOT_DIA / 2.0),
)
if any(
    math.dist(DETAIL_FOCUS_MM, point) > DETAIL_RADIUS_MM - _FENCE_MARGIN_MM
    for point in _UNDERCUT_CORNERS_MM
):
    raise AssertionError("detail B's fence must take in the undercut's corners")
# Upper right, the sheet's open field: over the O.D.'s callout block (top
# y 0.197) and its upper witness, right of the overall's row, under the top
# border (0.267); its label hangs 4 mm under the circle (y 0.214) and the
# isometric's caption stays far below (y 0.125).
DETAIL_CENTER = (0.370, 0.233)
DETAIL_CROP_RADIUS = DETAIL_RADIUS_MM * _DS
DETAIL_LABEL_XY = (DETAIL_CENTER[0], DETAIL_CENTER[1] - DETAIL_CROP_RADIUS - 0.004)
# The circle's letter on the section: in the air over the pilot, right of
# the collar's seat face and left of the overall's pilot witness.
DETAIL_LETTER_XY = (_SEAT_X + 0.0055, SIDE_CENTER[1] + HALF_PILOT + 0.010)


def _detail_xy(model_z_mm: float, radius_mm: float) -> tuple[float, float]:
    """Sheet point of a model point in detail B (as the section: +Z left)."""
    return (
        DETAIL_CENTER[0] + (DETAIL_FOCUS_MM[0] - model_z_mm) * _DS,
        DETAIL_CENTER[1] + (radius_mm - DETAIL_FOCUS_MM[1]) * _DS,
    )


# In detail B (as the section: the body left of the seat face, the pilot
# right, open air above the floor and over the pilot): the width's line
# 8 mm over the pilot, its ".06" centred between its two witnesses (15 mm
# apart); the seat corner's "R.005 MAX" wholly outside the circle on its
# right (Codjiflo r2 on #3838: inside, the circle struck its "R"), between
# it and the right border, 5 mm over the pilot, its leader running left
# into the detail and down through the undercut's air onto the corner.
_PILOT_TOP_IN_DETAIL = _detail_xy(0.0, PILOT_DIA / 2.0)[1]
DETAIL_KEEP = {
    "UndercutWidth": (DETAIL_CENTER[0], _PILOT_TOP_IN_DETAIL + 0.008),
    "UndercutCornerR": (
        DETAIL_CENTER[0] + DETAIL_CROP_RADIUS + 0.016,
        _PILOT_TOP_IN_DETAIL + 0.005,
    ),
}


# The pilot is supplied long and faced at assembly, and the body's rear face
# is faced on F; each fitted band and its assembly step is a numbered sheet
# note, continuing the part's note 1, and its length points at it.
FIT_STEP_KEY = "pilot-faced-to-fit"
BODY_FIT_STEP_KEY = "collar-rear-faced-to-fit"
_NOTE_WIDTH = 70


def _numbered(number: int, text: str) -> str:
    return "\n".join(
        textwrap.wrap(
            f"{number}. {text}",
            width=_NOTE_WIDTH,
            subsequent_indent="   ",
            break_on_hyphens=False,
        )
    )


# The part's own notes come first (Manufacturing Notes); the drawing's
# fitted-length notes continue their numbering.
PILOT_NOTE = len(DRAWING_NOTES.splitlines()) + 1
BODY_NOTE = PILOT_NOTE + 1
FIT_NOTES = "\n".join(
    (
        _numbered(PILOT_NOTE, f"{PILOT_SUPPLY_NOTE}, PER {step_ref(FIT_STEP_KEY)}."),
        _numbered(BODY_NOTE, f"{BODY_SUPPLY_NOTE}, PER {step_ref(BODY_FIT_STEP_KEY)}."),
    )
)
# The #25 chain the O.D. clears, by its drawing number (rule 4).
CHAIN_NUMBER = _config.parts("sh-vn-chain-link")["number"]
# The flat pin's block hangs left of its own dimension line and SOLIDWORKS
# sets the widest row's last glyph against that line: run
# 20261117T123054105Z put the ")" of "(.163)" on its arrowhead.  Two trailing
# spaces on every row stop the ink short of it, as draw_ch_fulcrum_shaft and
# draw_dt_crank_drive_gear do.
_INK_AIR = "  "
_FLAT_PIN_ROWS = "\n".join(
    f"{row}{_INK_AIR}" for row in FLAT_PIN_HOLE_CALLOUT.splitlines()
)
# Rule 7: a callout carries its size and process lines plus at most two lines
# of words, and a location dimension carries only its value and its note
# link.  The dowel pattern names the dowel and the fit once, on its 2X
# callout; general note REAM_NOTE, which both ream callouts link, makes the
# pins the reamed holes' gauges and note TRIAL_NOTE, which both REF offsets
# link, the wheels their acceptance.  Each mate is named by drawing number:
# the drilled bore's shaft, whose D-core is turned to it, the flat pin
# pressed in its ream for good, and the rear break clearing the shaft's root
# corner.  No callout prints why its size is tight: that is the necessity
# registry's (cad/config/necessity/pd-transgear-drive-collar.yaml).
DIMENSION_CALLOUTS_BELOW = {
    "BoreDia": BORE_CALLOUT,
    "PinPosDia": PIN_HOLE_CALLOUT,
    "PinPosY": f"SEE NOTE {TRIAL_NOTE}",
    "PinNegY": f"SEE NOTE {TRIAL_NOTE}",
    "PilotDia": f"CLEARS BORE\nOF {SPROCKET_NUMBER}",
    "CollarDia": f"CLEARS CHAIN {CHAIN_NUMBER}\nON 12-TOOTH {SPROCKET_NUMBER}",
    "PilotLength": f"SEE NOTE {PILOT_NOTE}",
    "CollarLength": f"SEE NOTE {BODY_NOTE}",
    "FlatPinDia": _FLAT_PIN_ROWS,
    "RearBreak": REAR_BREAK_CALLOUT,
}
DIMENSION_SUFFIXES = {
    "RearBreak": REAR_BREAK_SUFFIX,
    "FlatPinDia": f"{FLAT_PIN_HOLE_SUFFIX}{_INK_AIR}",
    # The seat corner's single limit (rule 16): the model value is the MAX.
    "UndercutCornerR": " MAX",
}

ISO_NOTE_XY = (ISO_CENTER[0] - 0.030, ISO_CENTER[1] - 0.040)
# The part's note, then the drawing's two fitted-length notes, in one
# block; the actual fit procedure is linked to its assembly step.
NOTES_XY = (0.016, 0.085)
NOTES_TEXT = f"{property_link('Manufacturing Notes')}\n{FIT_NOTES}"

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_pd_transgear_drive_collar: axis +Z through the origin, rearward; the
# seat face at z = 0, the body to the fitted rear face at z = LENGTH, the
# pilot to z = -PILOT_LENGTH).  The body and the pilot are supplied long and
# faced to fit at assembly (the two fitted-length notes): each end face
# carries its supply minimum, the fitted band its note prints and the note.
# The bore's and the three reamed holes' "dia" and the dowels' "offset" are
# the spec's ANALYSIS bands (what the drill and the reamers are taken to cut
# and the scatter about the REF targets), bound for the traveler adapter
# only: the sheet prints none of them, and the acceptances are the mates
# (notes REAM_NOTE and TRIAL_NOTE, the bore's callout).  The 2X dowel reams
# run through the body beside the pilot, entered here from the seat face;
# the flat pin's ream is blind from the rear face, its floor stationed from
# the seat face (.08, the controlling dimension; the (.163) depth is its
# REF from the nominal fitted rear face).  The rear bore mouth's break is cut
# at assembly through the pressed pin (MHA-PD-00 step 31), never by the
# part's traveler; the front mouth takes the title block's edge break.  The
# declarations print nothing.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_pd_transgear_drive_collar"
_PIN = "pd_vn_transgear_collar_flat_pin_spec"
part_metadata(
    model_sources=("LENGTH", "OD", "PILOT_DIA", "PILOT_LENGTH", "BORE_DIA"),
    precision_sources=("DRAWING_PRECISION_BY_NAME",),
)
requirement(
    "seat_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("__frame__",)),
        "outward": ([0.0, 0.0, -1.0], ("__frame__",)),
    },
)
requirement(
    "pilot_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), PILOT_LENGTH),),
    requirements=("supply_length_min", "fitted_length"),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": -PILOT_LENGTH},
            ("PILOT_LENGTH",),
        ),
        "outward": ([0.0, 0.0, -1.0], ("PILOT_LENGTH",)),
        "supply_length_min": (
            PILOT_BLANK_LENGTH_MIN,
            ("PILOT_BLANK_LENGTH_MIN", "PILOT_SUPPLY_NOTE"),
        ),
        "fitted_length": (
            [PILOT_LENGTH_FITTED_MIN, PILOT_LENGTH_FITTED_MAX],
            ("PILOT_LENGTH_FITTED_MIN", "PILOT_LENGTH_FITTED_MAX", "PILOT_SUPPLY_NOTE"),
        ),
        "fitted_length_nominal": (PILOT_LENGTH, ("PILOT_LENGTH",)),
        "fitted_length_from": ("seat_face", ((_SELF, "SIDE_KEEP"),)),
        "faced_at": ("assembly", ((_SELF, "FIT_NOTES"),)),
        "callout": (
            DIMENSION_CALLOUTS_BELOW["PilotLength"],
            ((_SELF, "DIMENSION_CALLOUTS_BELOW"),),
        ),
        "note": (FIT_NOTES.split(f"\n{BODY_NOTE}. ")[0], ((_SELF, "FIT_NOTES"),)),
    },
    precision={"fitted_length": _P["PilotLength"]},
)
requirement(
    "rear_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), LENGTH),),
    requirements=("supply_length_min", "fitted_length"),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": LENGTH}, ("LENGTH",)),
        "outward": ([0.0, 0.0, 1.0], ("LENGTH",)),
        "supply_length_min": (
            BODY_BLANK_LENGTH_MIN,
            ("BODY_BLANK_LENGTH_MIN", "BODY_SUPPLY_NOTE"),
        ),
        "fitted_length": (
            [LENGTH_FITTED_MIN, LENGTH_FITTED_MAX],
            ("LENGTH_FITTED_MIN", "LENGTH_FITTED_MAX", "BODY_SUPPLY_NOTE"),
        ),
        "fitted_length_nominal": (LENGTH, ("LENGTH",)),
        "fitted_length_from": ("seat_face", ((_SELF, "SIDE_KEEP"),)),
        "faced_at": ("assembly", ((_SELF, "FIT_NOTES"),)),
        "callout": (
            DIMENSION_CALLOUTS_BELOW["CollarLength"],
            ((_SELF, "DIMENSION_CALLOUTS_BELOW"),),
        ),
        "note": (
            f"{BODY_NOTE}. " + FIT_NOTES.split(f"\n{BODY_NOTE}. ")[1],
            ((_SELF, "FIT_NOTES"),),
        ),
    },
    precision={"fitted_length": _P["CollarLength"]},
)
requirement(
    "outer",
    kind="outside_cylinder",
    faces=(CylinderFace(OD),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            limits(OD, _P["CollarDia"], OD_BAND, unit=UNIT),
            ("OD", "OD_BAND", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (OD, ("OD",)),
        "length_nominal": (LENGTH, ("LENGTH",)),
        "callout": (
            DIMENSION_CALLOUTS_BELOW["CollarDia"],
            ((_SELF, "DIMENSION_CALLOUTS_BELOW"),),
        ),
    },
    precision={"dia": _P["CollarDia"]},
)
requirement(
    "pilot",
    kind="outside_cylinder",
    faces=(CylinderFace(PILOT_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
        "dia": (
            limits(PILOT_DIA, _P["PilotDia"], PILOT_DIA_BAND, unit=UNIT),
            ("PILOT_DIA", "PILOT_DIA_BAND", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "nominal_dia": (PILOT_DIA, ("PILOT_DIA",)),
        "length_nominal": (PILOT_LENGTH, ("PILOT_LENGTH",)),
        "callout": (
            DIMENSION_CALLOUTS_BELOW["PilotDia"],
            ((_SELF, "DIMENSION_CALLOUTS_BELOW"),),
        ),
    },
    precision={"dia": _P["PilotDia"]},
)
# The pilot-root undercut (owner ruling (Pedro), 2026-11-29, option A): its
# floor Ø.360 at the .XXX row on the section (SIDE_KEEP "UndercutDia"), .06
# wide from the seat face at the .XX row and its seat corner R.005 MAX in
# detail B (DETAIL_KEEP), each on its model dimension.
requirement(
    "pilot_undercut",
    kind="groove",
    faces=(
        CylinderFace(UNDERCUT_DIA),
        TorusFace(UNDERCUT_DIA / 2.0 + UNDERCUT_CORNER_R_MAX, UNDERCUT_CORNER_R_MAX),
        # The step wall that ends the undercut, facing the seat face.
        PlanarFace((0.0, 0.0, 1.0), -UNDERCUT_WIDTH),
    ),
    requirements=("dia", "width", "corner_radius_max"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("__frame__",)),
        "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
        "dia": (
            [2.0 * value for value in UNDERCUT_R_LIMITS],
            ("UNDERCUT_R_LIMITS", (_SELF, "SIDE_KEEP")),
        ),
        "dia_nominal": (UNDERCUT_DIA, ("UNDERCUT_DIA", (_SELF, "SIDE_KEEP"))),
        "width": (
            limits(UNDERCUT_WIDTH, UNDERCUT_WIDTH_PLACES, unit=UNIT),
            ("UNDERCUT_WIDTH", "UNIT", (_SELF, "DETAIL_KEEP")),
        ),
        # No "width_from": prechips reads a `<K>_from` as the distance from
        # the feature's "at" (the seat face, where the undercut starts) to
        # the reference, so seat_face would read 0 (gap proof
        # 20261129T215027663Z); the step wall's own face carries the width,
        # as on mg_wheel_axle's relief.
        "width_nominal": (UNDERCUT_WIDTH, ("UNDERCUT_WIDTH",)),
        "corner_radius_max": (
            UNDERCUT_CORNER_R_MAX,
            ("UNDERCUT_CORNER_R_MAX", (_SELF, "DETAIL_KEEP"), (_SELF, "DIMENSION_SUFFIXES")),
        ),
        "corner_at": ("seat_face", ((_SELF, "DETAIL_KEEP"),)),
        "mate": (SPROCKET_NUMBER, ("SPROCKET_NUMBER",)),
    },
    precision={
        "dia": _P["UndercutDia"],
        "width": _P["UndercutWidth"],
        "corner_radius_max": _P["UndercutCornerR"],
    },
)
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(BORE_DIA),),
    requirements=("dia",),
    fields={
        "at": ([0.0, 0.0, -PILOT_LENGTH], ("PILOT_LENGTH",)),
        "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
        "dia": (
            drilled_limits(BORE_DIA, _P["BoreDia"], unit=UNIT),
            ("BORE_DIA", "BORE_DIA_BAND", "UNIT", (_SELF, "END_KEEP")),
        ),
        "nominal_dia": (BORE_DIA, ("BORE_DIA",)),
        "thru": (True, ("BORE_CALLOUT",)),
        "process": ("drill", ("BORE_CALLOUT",)),
        "mate": (SHAFT_NUMBER, ("SHAFT_NUMBER", "BORE_CALLOUT")),
        "diametral_clearance": (list(BORE_CORE_CLEARANCE), ("BORE_CORE_CLEARANCE",)),
        "callout": (BORE_CALLOUT, ("BORE_CALLOUT",)),
    },
    precision={"dia": _P["BoreDia"]},
)
# The 2X dowel reams on the +Y and -Y radius lines, each centre stationed
# from the bore's axis (the sheet's PinPosY and PinNegY), through the body.
for _name, _sign, _station in (
    ("dowel_a", 1.0, "PinPosY"),
    ("dowel_b", -1.0, "PinNegY"),
):
    requirement(
        _name,
        kind="hole",
        faces=(CylinderFace(PIN_HOLE_DIA, contains_y_mm=_sign * PIN_CIRCLE_RADIUS),),
        requirements=("dia", "offset"),
        fields={
            "at": ([0.0, _sign * PIN_CIRCLE_RADIUS, 0.0], ("PIN_CIRCLE_RADIUS",)),
            "axis": ([0.0, 0.0, 1.0], ("__frame__",)),
            "dia": (
                limits(PIN_HOLE_DIA, _P["PinPosDia"], PIN_HOLE_BAND, unit=UNIT),
                ("PIN_HOLE_DIA", "PIN_HOLE_BAND", "UNIT", (_SELF, "END_KEEP")),
            ),
            "nominal_dia": (PIN_HOLE_DIA, ("PIN_HOLE_DIA",)),
            "thru": (True, ((_SELF, "DIMENSION_CALLOUTS_BELOW"),)),
            "process": ("ream", ((_SELF, "DIMENSION_CALLOUTS_BELOW"),)),
            "offset": (
                limits(
                    PIN_CIRCLE_RADIUS,
                    _P[_station],
                    (PIN_CENTRE_SHIFT_MAX, -PIN_CENTRE_SHIFT_MAX),
                    unit=UNIT,
                ),
                ("PIN_CIRCLE_RADIUS", "PIN_CENTRE_SHIFT_MAX", "UNIT", (_SELF, "END_KEEP")),
            ),
            "offset_nominal": (PIN_CIRCLE_RADIUS, ("PIN_CIRCLE_RADIUS",)),
            "offset_from": ("bore", ((_SELF, "END_KEEP"),)),
            "offset_axis": ("y", ((_SELF, "END_KEEP"),)),
            "mate": (
                DOWEL_NUMBER,
                ("DOWEL_NUMBER", (_SELF, "DIMENSION_CALLOUTS_BELOW")),
            ),
            "wall_min": (DRIVE_PIN_COLLAR_RIM_WORST, ("DRIVE_PIN_COLLAR_RIM_WORST",)),
            "callout": (
                DIMENSION_CALLOUTS_BELOW["PinPosDia"],
                ((_SELF, "DIMENSION_CALLOUTS_BELOW"),),
            ),
        },
        precision={"dia": _P["PinPosDia"], "offset": _P[_station]},
    )
requirement(
    "flat_pin_hole",
    kind="hole",
    faces=(CylinderFace(FLAT_PIN_HOLE_DIA),),
    requirements=("dia", "depth", "centre"),
    fields={
        "at": ([0.0, -FLAT_PIN_CENTRE, LENGTH], ("FLAT_PIN_CENTRE", "LENGTH")),
        "axis": ([0.0, 0.0, -1.0], ("__frame__",)),
        "dia": (
            limits(FLAT_PIN_HOLE_DIA, _P["FlatPinDia"], FLAT_PIN_HOLE_BAND, unit=UNIT),
            (
                (_PIN, "PRESS_HOLE_DIA"),
                (_PIN, "PRESS_HOLE_BAND"),
                "UNIT",
                (_SELF, "SIDE_KEEP"),
            ),
        ),
        "nominal_dia": (FLAT_PIN_HOLE_DIA, ((_PIN, "PRESS_HOLE_DIA"),)),
        # From the nominal fitted rear face down to the floor's band: the
        # (.163) REF; the floor's own station (flat_pin_floor) controls.
        "depth": (
            [LENGTH - max(FLAT_PIN_FLOOR_LIMITS), LENGTH - min(FLAT_PIN_FLOOR_LIMITS)],
            ("LENGTH", "FLAT_PIN_FLOOR_LIMITS"),
        ),
        "depth_nominal": (FLAT_PIN_HOLE_DEPTH_REF, ("FLAT_PIN_HOLE_DEPTH_REF",)),
        "process": ("ream", ("FLAT_PIN_HOLE_SUFFIX",)),
        "centre": (
            limits(
                FLAT_PIN_CENTRE,
                _P["FlatPinCentre"],
                (FLAT_PIN_CENTRE_TOL, -FLAT_PIN_CENTRE_TOL),
                unit=UNIT,
            ),
            ("FLAT_PIN_CENTRE", "FLAT_PIN_CENTRE_TOL", "UNIT", (_SELF, "SIDE_KEEP")),
        ),
        "centre_nominal": (FLAT_PIN_CENTRE, ("FLAT_PIN_CENTRE",)),
        "centre_from": ("bore", ((_SELF, "SIDE_KEEP"),)),
        "centre_axis": ("y", ((_SELF, "SIDE_KEEP"),)),
        "mate": (FLAT_PIN_NUMBER, ("FLAT_PIN_NUMBER", "FLAT_PIN_HOLE_CALLOUT")),
        "web_min": (FLAT_PIN_WEB_WORST, ("FLAT_PIN_WEB_WORST",)),
        "callout": (
            f"REAM \u21a7 {FLAT_PIN_HOLE_SUFFIX.split('<HOLE-DEPTH>')[1].strip()}\n"
            f"{FLAT_PIN_HOLE_CALLOUT}",
            ("FLAT_PIN_HOLE_SUFFIX", "FLAT_PIN_HOLE_CALLOUT"),
        ),
    },
    precision={"dia": _P["FlatPinDia"], "depth": 3, "centre": _P["FlatPinCentre"]},
)
# The flat pin ream's full-diameter floor, its .08 station from the seat face.
requirement(
    "flat_pin_floor",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), FLAT_PIN_FLOOR),),
    requirements=("station",),
    fields={
        "plane": (
            {"frame": "model", "axis": "z", "value": FLAT_PIN_FLOOR},
            ("FLAT_PIN_FLOOR",),
        ),
        "outward": ([0.0, 0.0, 1.0], ("FLAT_PIN_FLOOR",)),
        "station": (
            list(FLAT_PIN_FLOOR_LIMITS),
            ("FLAT_PIN_FLOOR_LIMITS", (_SELF, "SIDE_KEEP")),
        ),
        "station_nominal": (FLAT_PIN_FLOOR, ("FLAT_PIN_FLOOR",)),
        "station_from": ("seat_face", ((_SELF, "SIDE_KEEP"),)),
        "floor_of": ("flat_pin_hole", ("FLAT_PIN_FLOOR",)),
    },
    precision={"station": _P["FlatPinFloor"]},
)
requirement(
    "rear_break",
    kind="chamfer",
    faces=(ConeFace(45.0),),
    requirements=("leg",),
    fields={
        "leg": (list(REAR_BREAK_LIMITS), ("REAR_BREAK_LIMITS", (_SELF, "SIDE_KEEP"))),
        "leg_nominal": (REAR_BREAK, ("REAR_BREAK",)),
        "angle_deg": (45.0, ("REAR_BREAK_SUFFIX",)),
        "edge_of": ("bore", ("REAR_BREAK",)),
        "at_end": ("rear_face", ("REAR_BREAK",)),
        "made_at": ("assembly", ("REAR_BREAK",)),
        "callout": (REAR_BREAK_CALLOUT, ("REAR_BREAK_CALLOUT",)),
    },
    precision={"leg": _P["RearBreak"]},
)


@_telemetry.traced("drive_collar.undercut_detail")
def _undercut_detail(adapter: Any, side: Any) -> Any:
    """Native detail B of the section (draw_dt_crank_handle_pivot_screw's
    _side_detail): fence, scale, outline, label and letter each read back."""
    name = f"detail {DETAIL_LETTER}"
    draw = adapter.currentModel
    drawing = _early_bound(draw, "IDrawingDoc")
    parent = _early_bound(side, "IView")
    if not drawing.ActivateView(view_name(adapter, side)):
        raise RuntimeError(f"failed to activate {name}'s parent section")
    draw.ClearSelection2(True)
    # The profile lies on the Right plane: model (x, y, z) = (0, radius, station).
    center = model_point_in_view(
        adapter,
        side,
        (0.0, DETAIL_FOCUS_MM[1] / 1000.0, DETAIL_FOCUS_MM[0] / 1000.0),
        label=f"{name} fence centre",
    )
    sheet_xy = [center[:2], (center[0] + DETAIL_RADIUS_MM * _S / 1000.0, center[1])]
    sketch = _early_bound(parent.GetSketch(), "ISketch")
    transform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    points = []
    for x, y in sheet_xy:
        point = _early_bound(
            utility.CreatePoint(double_array([x, y, 0.0])), "IMathPoint"
        )
        projected = _early_bound(point.MultiplyTransform(transform), "IMathPoint")
        points.append(tuple(float(value) for value in projected.ArrayData))
    # Straight to the database: an inferred circle snaps onto nearby edges.
    manager = _early_bound(draw.SketchManager, "ISketchManager")
    previous_add_to_db = bool(manager.AddToDB)
    manager.AddToDB = True
    try:
        fence = manager.CreateCircle(*points[0], *points[1])
    finally:
        manager.AddToDB = previous_add_to_db
    if fence is None:
        raise RuntimeError(f"failed to create {name}'s fence")
    arc = _early_bound(fence, "ISketchArc")
    placed = _early_bound(arc.GetCenterPoint2(), "ISketchPoint")
    placed_centre = [float(adapter._get_attr_or_call(placed, axis)) for axis in "XY"]
    if math.dist(placed_centre, points[0][:2]) > 1e-9 or not math.isclose(
        float(arc.GetRadius()), math.dist(points[0][:2], points[1][:2]), abs_tol=1e-9
    ):
        raise RuntimeError(f"{name}'s fence moved from where it was placed")
    draw.ClearSelection2(True)
    if not _early_bound(fence, "ISketchSegment").Select4(False, None):
        raise RuntimeError(f"failed to select {name}'s fence")
    detail = drawing.CreateDetailViewAt4(
        *DETAIL_CENTER,
        0.0,
        0,  # swDetViewSTANDARD
        *DETAIL_SCALE,
        DETAIL_LETTER,
        1,  # swDetCircleCIRCLE
        True,
        False,
        False,
        5,
    )
    if detail is None:
        raise RuntimeError(f"CreateDetailViewAt4 returned no {name}")
    detail = _early_bound(detail, "IView")
    detail.ScaleRatio = double_array([float(value) for value in DETAIL_SCALE])
    draw.ClearSelection2(True)
    draw.EditRebuild3()
    ratio = tuple(float(value) for value in detail.ScaleRatio)
    if len(ratio) != 2 or not math.isclose(
        ratio[0] / ratio[1], DETAIL_SCALE[0] / DETAIL_SCALE[1]
    ):
        raise RuntimeError(f"{name} scale {ratio!r}, expected {DETAIL_SCALE!r}")
    outline = tuple(float(value) for value in detail.GetOutline())
    position = tuple(float(value) for value in detail.Position)
    if len(outline) != 4 or len(position) != 2:
        raise RuntimeError(f"{name} has invalid bounds")
    span = 2.0 * DETAIL_CROP_RADIUS
    if min(outline[2] - outline[0], outline[3] - outline[1]) < 0.95 * span:
        raise RuntimeError(f"{name} is smaller than its fence: {outline}")
    target = [
        position[axis] + DETAIL_CENTER[axis] - (outline[axis] + outline[axis + 2]) / 2.0
        for axis in range(2)
    ]
    if not detail.SetViewPosition(double_array(target), False):
        raise RuntimeError(f"failed to position {name}")
    draw.EditRebuild3()
    notes = tuple(_read_member(detail, "GetNotes") or ())
    if len(notes) != 1:
        raise RuntimeError(f"expected one native {name} label, found {len(notes)}")
    note = _early_bound(notes[0], "INote")
    annotation = _early_bound(_read_member(note, "GetAnnotation"), "IAnnotation")
    label_xyz = (*DETAIL_LABEL_XY, 0.0)
    if not annotation.SetPosition2(*label_xyz):
        raise RuntimeError(f"failed to position {name}'s label")
    draw.EditRebuild3()
    actual = tuple(float(value) for value in _read_member(annotation, "GetPosition"))
    if math.dist(actual, label_xyz) > 1e-8:
        raise RuntimeError(f"{name}'s label position did not persist: {actual}")
    circles = [
        _early_bound(raw, "IDetailCircle")
        for raw in (_read_member(parent, "GetDetailCircles") or ())
    ]
    mine = [circle for circle in circles if str(circle.GetLabel()) == DETAIL_LETTER]
    if len(mine) != 1:
        raise RuntimeError(
            f"expected one {name} circle on the section, found "
            f"{[str(circle.GetLabel()) for circle in circles]}"
        )
    mine[0].SetLabelPosition(*DETAIL_LETTER_XY)
    draw.EditRebuild3()
    letter = tuple(float(value) for value in mine[0].GetLabelPosition())
    if len(letter) != 2 or math.dist(letter, DETAIL_LETTER_XY) > 1e-8:
        raise RuntimeError(f"{name}'s letter did not persist: {letter}")
    return detail


def _assert_detail_projection(adapter: Any, detail: Any) -> None:
    """DETAIL_KEEP is laid out on ``_detail_xy``: prove detail B projects the
    undercut's seat corner there, so its two dimensions land where planned."""
    corner = (0.0, UNDERCUT_DIA / 2.0)
    actual = model_point_in_view(
        adapter,
        detail,
        (0.0, corner[1] / 1000.0, corner[0] / 1000.0),
        label="undercut seat corner",
    )
    expected = _detail_xy(*corner)
    if math.dist(actual[:2], expected) > 0.0005:
        raise RuntimeError(f"detail B projects the seat corner at {actual}, not {expected}")


def _set_dimension_suffixes(
    adapter: Any, annotations: list[Any], suffixes: dict[str, str]
) -> None:
    """Append each named dimension's suffix to its value on the same line
    (draw_dt_crankshaft's).  ``SetText`` reports nothing, so each suffix is
    read back."""
    remaining = dict(suffixes)
    for annotation in annotations:
        name = dimension_name(adapter, annotation)
        text = remaining.pop(name, None)
        if text is None:
            continue
        display = _early_bound(annotation.GetSpecificAnnotation(), "IDisplayDimension")
        display.SetText(2, text)  # swDimensionTextSuffix
        applied = str(display.GetText(2) or "")
        if applied.replace("\r", "") != text:
            raise RuntimeError(f"{name}: suffix did not persist: {applied!r}")
    if remaining:
        raise RuntimeError(f"dimension suffixes not applied: {sorted(remaining)}")



def _section_frame(adapter: Any, view: Any) -> tuple[tuple[float, float], ...]:
    origin = model_point_in_view(adapter, view, (0.0, 0.0, 0.0), label="collar seat")
    rear = model_point_in_view(
        adapter, view, (0.0, 0.0, LENGTH / 1000.0), label="collar rear F reaction"
    )
    north = model_point_in_view(adapter, view, (0.0, 0.001, 0.0), label="collar +Y")
    return origin, (rear[0] - origin[0], rear[1] - origin[1]), (
        north[0] - origin[0], north[1] - origin[1]
    )


def _orient_section(adapter: Any, view: Any) -> None:
    native = _early_bound(view, "IView")
    cut = native.GetSection()
    if cut is None:
        raise RuntimeError("collar section has no native cutting direction")
    cut = _early_bound(cut, "IDrSection")
    _, rear, north = _section_frame(adapter, native)
    if rear[0] * north[1] - rear[1] * north[0] > 0.0:
        reversed_cut = cut.GetReversedCutDirection() is not True
        cut.SetReversedCutDirection(reversed_cut)  # VT_VOID; read back.
        rebuild_drawing(adapter, label="collar section cut reversed")
        if cut.GetReversedCutDirection() is not reversed_cut:
            raise RuntimeError("collar section cutting direction did not persist")
        _, rear, north = _section_frame(adapter, native)
    native.Angle = float(native.Angle) + math.pi - math.atan2(rear[1], rear[0])
    rebuild_drawing(adapter, label="collar section axis across")
    _, rear, north = _section_frame(adapter, native)
    if rear[0] >= 0.0 or abs(rear[1]) > 1e-8 or north[1] <= 0.0 or abs(north[0]) > 1e-8:
        raise RuntimeError(f"collar section has the wrong physical frame: {rear=}, {north=}")
    outline = tuple(float(v) for v in native.GetOutline())
    position = tuple(float(v) for v in native.Position)
    centre = ((outline[0] + outline[2]) / 2.0, (outline[1] + outline[3]) / 2.0)
    moved = [position[i] + SIDE_CENTER[i] - centre[i] for i in (0, 1)]
    if native.SetViewPosition(double_array(moved), False) is not True:
        raise RuntimeError("collar section could not be centred")
    rebuild_drawing(adapter, label="collar section centred")
    seat, _, _ = _section_frame(adapter, native)
    if math.dist(seat, (_SEAT_X, SIDE_CENTER[1])) > 1e-5:
        raise RuntimeError(f"collar section seat {seat} does not match the source frame")


def _overall_reference(adapter: Any, side: Any) -> None:
    """The unbanded overall, pilot front face to actual rear face (drawing-guidelines.md rule 10 (dimension from a real feature))."""
    label = "drive-collar overall length reference"
    display = add_edge_dimension(
        adapter,
        side,
        p0=OVERALL_PICKS[0],
        p1=OVERALL_PICKS[1],
        text_xy=OVERALL_TEXT_XY,
        label=label,
        orientation="horizontal",
    )
    display = _early_bound(display, "IDisplayDimension")
    dimension = display.GetDimension2(0)
    if dimension is None:
        raise RuntimeError(f"{label} has no native dimension")
    dimension = _early_bound(dimension, "IDimension")
    measured_mm = abs(float(dimension.SystemValue) * 1000.0)
    if abs(measured_mm - OVERALL_LENGTH) > 1e-4:
        raise RuntimeError(
            f"{label} measured {measured_mm:g}, expected {OVERALL_LENGTH:g}"
        )
    annotation = display.GetAnnotation()
    if annotation is None:
        raise RuntimeError(f"{label} has no native annotation")
    set_reference_dimension(adapter, annotation, label=label)
    status = display.SetPrecision3(DRAWING_REFERENCE_PRECISION, -1, -1, -1)
    if int(status) != 0:
        raise RuntimeError(f"{label} precision setter failed with {status}")
    if int(display.GetPrimaryPrecision2()) != DRAWING_REFERENCE_PRECISION:
        raise RuntimeError(f"{label} precision did not persist")


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open drive collar source", adapter.open_model(str(SOURCE)))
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
        adapter, property_view=PART_STEM, scale=SHEET_SCALE, layout=SPEC.layout,
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Transgear Drive Collar Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "transgear drive collar; round bore, pressed flat pin; fitted rear reaction face",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    end = place_view(adapter, str(SOURCE), "*Back", *END_CENTER, scale=VIEW_SCALE)
    side = create_section_view(
        adapter, end,
        line_start=(END_CENTER[0], END_CENTER[1] - HALF_OD - 0.005),
        line_end=(END_CENTER[0], END_CENTER[1] + HALF_OD + 0.005),
        view_xy=SIDE_CENTER, section_label="A", scale=VIEW_SCALE,
        label="collar axial flat-pin section",
    )
    _orient_section(adapter, side)
    position_section_caption(
        adapter, side, SECTION_CAPTION_XY, label="collar section A-A"
    )
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=ISO_SCALE)
    for view in (end, side, iso):
        set_hidden_lines_removed(adapter, view)
    detail = _undercut_detail(adapter, side)
    set_hidden_lines_removed(adapter, detail)
    _assert_detail_projection(adapter, detail)
    # Detail B takes its dimensions first: a dimension its parent section has
    # imported is never imported again (draw_dt_crank_handle_pivot_screw).
    detail_annotations = curate_view_dimensions(
        adapter,
        detail,
        keep=DETAIL_KEEP,
        view_label="undercut detail",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    end_annotations = curate_view_dimensions(
        adapter,
        end,
        keep=END_KEEP,
        view_label="end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    side_annotations = curate_view_dimensions(
        adapter,
        side,
        keep=SIDE_KEEP,
        view_label="side",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*end_annotations, *side_annotations, *detail_annotations]
    # Decimal places (and so the general-tolerance row each dimension claims)
    # are authored on the part; the sheet only proves the import kept them.
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(
        adapter, annotations, DIMENSION_CALLOUTS_BELOW, location="below"
    )
    _set_dimension_suffixes(adapter, annotations, DIMENSION_SUFFIXES)
    _overall_reference(adapter, side)
    if not auto_center_marks(adapter, end, holes=True, size=0.0025):
        raise RuntimeError("failed to add ASME center marks to the collar end view")
    if add_note(adapter, NOTES_TEXT, *NOTES_XY) is None:
        raise RuntimeError("failed to add the collar's numbered sheet notes")
    add_property_linked_note(adapter, "Isometric View Note", *ISO_NOTE_XY)

    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Transgear Drive Collar Manufacturing Drawing",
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

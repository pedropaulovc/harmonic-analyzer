r"""Create the curated manufacturing drawing for the crank-drive gear (64T).

Recreated under ``cad/docs/drawing-guidelines.md``. The sheet is a
face view, a longitudinal centre section through the keyway and an isometric
of a toothed disc with straight teeth inclined to its axis and a round bore
keyed on local +X, and six native model dimensions -- outside diameter,
four-place face width, round bore diameter, keyway width and T, and
south-entry chamfer -- plus the gear-data block drawing-guidelines.md rule 7 (notes: few, flagged, never a method) keeps
for the crossed-axis tooth system and one numbered note, the keyed bore's
matched fit, that the bore and keyway dimensions link.

No datums, no feature control frames: a gear slipped onto a shaft land is not
on the GD&T allowlist (drawing-guidelines.md rule 5 (avoid excessive GD&T)), and the retired end-face perpendicularity
and tooth-tip runout frames said nothing a hobby shop could hold that the bore
and blank limits do not already imply. The one roughness symbol is drawing-guidelines.md rule 6 (roughness symbols only where a surface runs, slides or locates)'s
running-surface case: the bore is a size-toleranced fit and a fit lives on the
peaks too. The decimal places are the PART's
(``crank_drive_gear_spec.DRAWING_PRECISION``, applied natively by
``build_crank_drive_gear``); this script only reads them back off the sheet.

Drawn 3:2 so the face view's 64 teeth read as teeth on the B sheet. The
sheet prints decimal inch (the part's ``drawing_unit: in``).
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.pywin32_adapter import null_callout
from solidworks_mcp.adapters.solidworks.drawing import (
    add_note,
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
from _drawing_dimensions import (
    assert_imported_precision,
    set_dimension_callouts,
    set_reference_dimension,
)
from _drawing_hidden_sketches import curate_view_dimensions
from _drawing_leaders import (
    assert_leaders_clear,
    dimension_segments,
    section_line_segments,
    set_near_side_diameter,
)
from _drawing_notes import add_property_linked_note
from _drawing_projection import model_point_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sections import create_section_view
from _drawing_view_display import set_hidden_lines_removed
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _session import run_build
import _telemetry
import dt_crank_drive_gear_spec as _spec
from _feature_requirements import part_metadata, requirement
from _gtol_cylinder import CylinderFace
from _gtol_planar import PlanarFace
from _printed_limits import limits
from _printed_tolerance import angular_band_deg
from dt_crank_drive_gear_notes import GEAR_DATA, KEY_MATE_NUMBER, SHAFT_MATE_NUMBER
from dt_crank_drive_gear_spec import (
    BORE_DIA,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    FACE_WIDTH,
    OUTSIDE_DIA,
    inch_text,
)

# Feature-export declarations (cad/docs/pipeline/features-travelers.md), in
# the model frame: the gear's axis +Z, z = 0 the south (chamfered, collar)
# face, the keyway on +X. The teeth are B-spline flanks no selector names, so
# the gear data the traveler cuts and checks to rides on the tip cylinder.
_P = DRAWING_PRECISION_BY_NAME
_PRINT = ("UNIT", "DRAWING_PRECISION_BY_NAME")
_BORE_MODEL_DIA = BORE_DIA + min(_spec.BORE_DIA_BAND)
_ANGULAR_BAND_DEG = angular_band_deg(unit=_spec.UNIT)
_INCLINATION_PRINTED = round(_spec.TOOTH_INCLINATION_DEG, _spec.TOOTH_INCLINATION_PLACES)
_KEYWAY_T_LIMITS = limits(
    _spec.KEYWAY_T, _P["KeywayT"], _spec.KEYWAY_T_BAND, unit=_spec.UNIT
)

part_metadata(
    model_sources=("FACE_WIDTH", "OUTSIDE_DIA", "BORE_DIA", "KEYWAY_TOP_OFFSET"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "south_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("FACE_WIDTH",)),
        "outward": ([0.0, 0.0, -1.0], ("FACE_WIDTH",)),
    },
)
requirement(
    "north_face",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), FACE_WIDTH),),
    requirements=("width",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": FACE_WIDTH}, ("FACE_WIDTH",)),
        "outward": ([0.0, 0.0, 1.0], ("FACE_WIDTH",)),
        "width": (
            limits(FACE_WIDTH, _P["FaceWidth"], _spec.FACE_WIDTH_BAND, unit=_spec.UNIT),
            ("FACE_WIDTH", "FACE_WIDTH_BAND", *_PRINT),
        ),
        "width_nominal": (FACE_WIDTH, ("FACE_WIDTH",)),
        "width_from": ("south_face", ("FACE_WIDTH",)),
    },
    precision={"width": _P["FaceWidth"]},
)
requirement(
    "tips",
    kind="outside_cylinder",
    faces=(CylinderFace(OUTSIDE_DIA),),
    requirements=("dia", "span", "runout_max", "inclination_deg", "crossing"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("FACE_WIDTH",)),
        "axis": ([0.0, 0.0, 1.0], ("FACE_WIDTH",)),
        "dia": (
            limits(
                OUTSIDE_DIA,
                _P["OutsideDia"],
                (_spec.OUTSIDE_DIA_TOLERANCE_MM, -_spec.OUTSIDE_DIA_TOLERANCE_MM),
                unit=_spec.UNIT,
            ),
            ("OUTSIDE_DIA", "OUTSIDE_DIA_TOLERANCE_MM", *_PRINT),
        ),
        "nominal_dia": (OUTSIDE_DIA, ("OUTSIDE_DIA",)),
        "length_nominal": (FACE_WIDTH, ("FACE_WIDTH",)),
        # Gear data (dt_crank_drive_gear_notes.GEAR_DATA): the accepted base
        # tangent span, normal to the teeth, over ``span_teeth`` teeth.
        "span": (
            list(_spec.BASE_TANGENT_SPAN_LIMITS_MM),
            ("BASE_TANGENT_SPAN_LIMITS_MM",),
        ),
        "span_teeth": (_spec.BASE_TANGENT_SPAN_TEETH, ("BASE_TANGENT_SPAN_TEETH",)),
        "runout_max": (_spec.TOOTH_RUNOUT_TIR_MM, ("TOOTH_RUNOUT_TIR_MM",)),
        "teeth": (_spec.TEETH, ("TEETH",)),
        "cutter_dp": (_spec.CUTTER_DIAMETRAL_PITCH, ("CUTTER_DIAMETRAL_PITCH",)),
        "cutter_number": (_spec.CUTTER_NUMBER, ("CUTTER_NUMBER",)),
        # GEAR DATA TOOTH LINE and the cutter plane's crossing station: both
        # governed by the title block's angular and .XX rows (no REF).
        "inclination_deg": (
            [
                round(_INCLINATION_PRINTED - _ANGULAR_BAND_DEG, 12),
                round(_INCLINATION_PRINTED + _ANGULAR_BAND_DEG, 12),
            ],
            ("TOOTH_INCLINATION_DEG", "TOOTH_INCLINATION_PLACES", "UNIT"),
        ),
        "inclination_nominal_deg": (_spec.TOOTH_INCLINATION_DEG, ("TOOTH_INCLINATION_DEG",)),
        "hand": (_spec.TOOTH_HAND, ("TOOTH_HAND",)),
        "plunge_ref_mm": (_spec.TOOL_PLUNGE_MM, ("TOOL_PLUNGE_MM",)),
        "crossing": (
            limits(_spec.TOOTH_SPACE_CROSSING, _spec.TOOTH_SPACE_CROSSING_PLACES, unit=_spec.UNIT),
            ("TOOTH_SPACE_CROSSING", "TOOTH_SPACE_CROSSING_PLACES", "UNIT"),
        ),
        "crossing_nominal_mm": (_spec.TOOTH_SPACE_CROSSING, ("TOOTH_SPACE_CROSSING",)),
        # The face the station is measured from: not a `_from` key, which
        # would claim a station of the tips' own (an outside has none along
        # its axis; prechips refuses it).
        "crossing_face": ("south_face", ("TOOTH_SPACE_CROSSING",)),
        "root_dia_ref_mm": (_spec.ROOT_DIA, ("ROOT_DIA",)),
    },
    precision={
        "dia": _P["OutsideDia"],
        "span": _spec.BASE_TANGENT_SPAN_PLACES,
        "inclination_deg": _spec.TOOTH_INCLINATION_PLACES,
        "crossing": _spec.TOOTH_SPACE_CROSSING_PLACES,
    },
)
# Ø.3760 REAM THRU prints no band (note 1: MHA-DT-04's land is turned to
# it); ``dia`` is the reamer's size to the fit's widest bore.
requirement(
    "bore",
    kind="hole",
    faces=(CylinderFace(_BORE_MODEL_DIA),),
    requirements=("dia", "thru", "chamfer"),
    fields={
        "at": ([0.0, 0.0, 0.0], ("BORE_DIA",)),
        "axis": ([0.0, 0.0, 1.0], ("BORE_DIA",)),
        "dia": (
            [BORE_DIA + min(_spec.BORE_DIA_BAND), BORE_DIA + max(_spec.BORE_DIA_BAND)],
            ("BORE_DIA", "BORE_DIA_BAND"),
        ),
        "nominal_dia": (_BORE_MODEL_DIA, ("BORE_DIA", "BORE_DIA_BAND")),
        "thru": (True, (("draw_dt_crank_drive_gear", "BORE_CALLOUT"),)),
        "process": ("ream", (("draw_dt_crank_drive_gear", "BORE_CALLOUT"),)),
        # The south entry's .06 X 45° chamfer, a field of the bore it breaks.
        "chamfer": (
            [_spec.BORE_SOUTH_CHAMFER_MIN, _spec.BORE_SOUTH_CHAMFER_MAX],
            ("BORE_SOUTH_CHAMFER_MIN", "BORE_SOUTH_CHAMFER_MAX"),
        ),
        "chamfer_nominal": (_spec.BORE_SOUTH_CHAMFER, ("BORE_SOUTH_CHAMFER",)),
    },
    precision={"dia": _P["BoreDia"], "chamfer": _P["BoreSouthChamferSize"]},
)
requirement(
    "keyway",
    kind="keyway",
    faces=(
        PlanarFace((0.0, 1.0, 0.0), -_spec.KEYWAY_WIDTH / 2.0),
        PlanarFace((0.0, -1.0, 0.0), -_spec.KEYWAY_WIDTH / 2.0),
        # The keyway's top as built: its depth from the modelled (reamed) bore.
        PlanarFace((-1.0, 0.0, 0.0), -(_spec.KEYWAY_T - _BORE_MODEL_DIA / 2.0)),
    ),
    requirements=("t",),
    fields={
        "t": (_KEYWAY_T_LIMITS, ("KEYWAY_T", "KEYWAY_T_BAND", *_PRINT)),
        "t_nominal": (_spec.KEYWAY_T, ("KEYWAY_T",)),
        "width_ref_mm": (_spec.KEYWAY_WIDTH, ("KEYWAY_WIDTH",)),
    },
    precision={"t": _P["KeywayT"]},
)


# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_crank_drive_gear"]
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

FRONT_VIEW_ORIENTATION = "*Back"
FRONT_VIEW_ANGLE = -math.pi / 2.0
SHEET_SCALE = (3.0, 2.0)
VIEW_SCALE = (3, 2)
FRONT_CENTER = (0.153, 0.138)
SECTION_CENTER = (0.302, 0.138)
ISO_CENTER = (0.371, 0.148)
GEAR_DATA_POS = (0.016, 0.262)
# Property-linked gear data block hangs down from GEAR_DATA_POS at 3.50 mm/row
# (including the tooth-edge row); the only separate note is NOTES_XY.
GEAR_DATA_LINE_PITCH = 0.0035
GEAR_DATA_BOTTOM = GEAR_DATA_POS[1] - len(GEAR_DATA.splitlines()) * GEAR_DATA_LINE_PITCH

# Half the printed tooth-tip circle, in sheet metres: the face view's silhouette
# radius and the section's half-height, which every dimension is placed clear
# of.
HALF_OD = OUTSIDE_DIA * VIEW_SCALE[0] / (VIEW_SCALE[1] * 2000.0)
# Half the printed face width (section half-width) for offline overlap checks.
FACE_WIDTH_HALF = FACE_WIDTH * VIEW_SCALE[0] / (VIEW_SCALE[1] * 2000.0)

# End view (*Back turned -90 deg: chamfered south face toward viewer, keyway on
# local +X at 12 o'clock): bore diameter lower-left, keyway width mid-left
# (below GEAR DATA and above BoreDia; bridges symmetrically across the 12
# o'clock slot), keyway T right of teeth, tip diameter upper-right (naming the
# mesh mate, clear of gear data and face width).
TIP_DIA_CALLOUT = "FIXED-CENTRE MESH\nWITH MHA-DT-10"
# Keyway T sits in the lane right of the tooth tips, clearing both the padded
# front view and the padded section, well above the bore south chamfer callout.
FRONT_KEEP = {
    "OutsideDia": (FRONT_CENTER[0] + 0.043, FRONT_CENTER[1] + 0.074),
    "BoreDia": (FRONT_CENTER[0] - 0.096, FRONT_CENTER[1] - 0.055),
    "KeywayT": (FRONT_CENTER[0] + 0.080, FRONT_CENTER[1] + 0.035),
    "KeywayWidth": (FRONT_CENTER[0] - 0.096, FRONT_CENTER[1] + 0.023),
}
# Vertical centre section A-A through the 12 o'clock keyway and 6 o'clock bore
# wall (arrows pointing left) replaces a plain side view: SolidWorks only
# imports the internal BoreSouthChamferSize into a section plane containing the
# keyway (+X cut; +Y cuts and standard side views omit it). Placed directly to
# the right of the face view in unrotated third-angle projection, the keyway
# sits at the top of the bore and the chamfered south face sits on the left.
# 10 mm overrun keeps the bottom "A" label (printed above its arrow stem) clear
# of the lower gear tooth tips.
SECTION_LINE_OVERRUN = 0.010
# Native caption top center, under the section and above the title block.
SECTION_CAPTION_XY = (SECTION_CENTER[0], 0.079)
# Native caption fields: name and letter only (section uses sheet scale 3:2).
SECTION_CAPTION_TEXT = "<VLNAME> <VLLABEL>"
# Face width extends past the south witness line so witnesses do not cross text;
# chamfer leg runs left off the south face into the lane under keyway T.
SECTION_KEEP = {
    "FaceWidth": (SECTION_CENTER[0] - 0.042, SECTION_CENTER[1] + HALF_OD + 0.016),
    "BoreSouthChamferSize": (SECTION_CENTER[0] - 0.030, SECTION_CENTER[1] - 0.024),
}
# Face width (+/-.001) sets the solid cone-gear stack (dt_cone_gear_stack).
# Placed below the value because SolidWorks' above-text lane failed to wrap/print.
FACE_WIDTH_CALLOUT = "SETS CONE GEAR STACK\nON MHA-DT-04"

# Bore is reamed with the owned .3760 over reamer (fit audit 2026-11-23,
# MHA-DT-07.bore; no printed band); keyway width is a 1/16 A broach reference
# gauged by MHA-DT-VN-71; keyway T keeps cone_land_key's band (register N-03).
# Note 1 names the fit once: MHA-DT-04's land is turned last to this reamed bore.
# Necessity rationale lives in cad/config/necessity/dt-crank-drive-gear.yaml.
# SHAFT_MATE_NAME lives here (outside crank_drive_gear_notes / part cache key).
SHAFT_MATE_NAME = "CONE GEAR SHAFT"
KEY_MATE_NAME = "KEY"
BORE_FIT_NOTE_NUMBER = 1
# Land is identified by diameter (matching draw_dt_cone_gear._land_text);
# MHA-DT-04 note 1 carries full acceptance for turning the land to these bores.
# Keep lines <= 51 chars to stay left of keyway width text above.
BORE_FIT_NOTE = "\n".join(
    (
        f"{BORE_FIT_NOTE_NUMBER}. SLIDING FIT: {SHAFT_MATE_NAME} {SHAFT_MATE_NUMBER}",
        f"   \u00d8{inch_text(BORE_DIA, 4)} LAND IS TURNED TO THIS BORE;",
        f"   {KEY_MATE_NAME} {KEY_MATE_NUMBER} SLIDES IN THE KEYWAY, NO ROCK.",
    )
)
# The sheet's numbered notes, in one block (rule 7: at most four short
# lines), top-left anchored at the lower left: under the round bore's
# callout, left of the title block (x 0.216), inside the border.
SHEET_NOTES = BORE_FIT_NOTE
# The sheet's notes for the feature manifest (export_features._notes_module).
DRAWING_NOTES = SHEET_NOTES
NOTES_XY = (0.016, 0.060)
BORE_CALLOUT = f"REAM THRU\nSEE NOTE {BORE_FIT_NOTE_NUMBER}"
# Keyway width (reference) and T print value and note flag only, matching
# draw_dt_cone_gear; T reads directly from its keyway-top and far-bore witnesses.
REFERENCE_DIMENSIONS = ("KeywayWidth",)
KEYWAY_WIDTH_CALLOUT = f"SEE NOTE {BORE_FIT_NOTE_NUMBER}"
KEYWAY_T_CALLOUT = f"SEE NOTE {BORE_FIT_NOTE_NUMBER}"
DIMENSION_CALLOUTS = {
    "OutsideDia": TIP_DIA_CALLOUT,
    "BoreDia": BORE_CALLOUT,
    "KeywayWidth": KEYWAY_WIDTH_CALLOUT,
    "KeywayT": KEYWAY_T_CALLOUT,
    "FaceWidth": FACE_WIDTH_CALLOUT,
    # 45° chamfer leg under .XX title-block band. Two trailing spaces per line
    # keep the widest row clear of SolidWorks' 1 mm extension-line overrun.
    "BoreSouthChamferSize": (
        " X 45\N{DEGREE SIGN}  \nCLEARS COLLAR ROOT  \nOF MHA-DT-04  "
    ),
}

# The tip diameter lands on its near (upper right) rim and the round
# diameter on the lower left of the circular bore wall.
BORE_SHEET_RADIUS = BORE_DIA * VIEW_SCALE[0] / (VIEW_SCALE[1] * 2000.0)
# Past the bore's own radius, only the leaders that land on it arrive.
TIP_DIA_KEEP_OUT = 2.0 * BORE_SHEET_RADIUS
# Expected leader endpoint radius from gear center (sheet m): tip on tip circle,
# bore on bore rim. Values outside these bands indicate non-sheet-meter units.
TIP_DIA_LANDING = (0.8 * HALF_OD, 1.2 * HALF_OD)
BORE_LANDING = (0.5 * BORE_SHEET_RADIUS, 1.5 * BORE_SHEET_RADIUS)
# The cutting line's strokes end past the tooth tips.
SECTION_LINE_LANDING = (0.0, HALF_OD + SECTION_LINE_OVERRUN + 0.005)


def _hide_tangent_edges(view: Any, label: str) -> None:
    """Drop a view's tangent edges, and prove they went.

    On 64 inclined teeth every flank-to-tip and flank-to-root transition
    projects as its own line, so an edge-on view of the rim arrives as a
    stripe field of 128 lines -- ink that carries no fact the gear data does
    not state, and that no dimension can be placed on top of. The isometric
    keeps its tangent edges: there the teeth are the thing being shown.
    """
    view.SetDisplayTangentEdges2(0)
    if int(view.GetDisplayTangentEdges2()) != 0:
        raise RuntimeError(f"failed to hide {label}-view tangent edges")
    view.UpdateViewDisplayGeometry()


def _position_section_caption(adapter: Any, view: Any) -> None:
    """Drop the A-A caption's scale and move it under the section.

    The caption keeps its native name and letter fields; the section is at
    the sheet's scale and in unrotated third-angle projection, so no scale or
    rotation note prints.
    """
    candidates = []
    for raw_note in _early_bound(view, "IView").GetNotes() or ():
        note = _early_bound(raw_note, "INote")
        linked_text = str(note.PropertyLinkedText or "")
        if all(token in linked_text for token in ("<VLNAME>", "<VLLABEL>")):
            candidates.append(note)
    if len(candidates) != 1:
        raise RuntimeError(f"expected one native linked section caption, found {len(candidates)}")
    note = candidates[0]
    note.PropertyLinkedText = SECTION_CAPTION_TEXT
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    if not annotation.SetPosition2(*SECTION_CAPTION_XY, 0.0):
        raise RuntimeError("failed to position the 64T section caption")
    rebuild_drawing(adapter, label="position 64T section caption")
    position = tuple(float(value) for value in annotation.GetPosition())
    if math.dist(position[:2], SECTION_CAPTION_XY) > 1e-6:
        raise RuntimeError("64T section caption position did not persist")
    if str(note.PropertyLinkedText or "") != SECTION_CAPTION_TEXT:
        raise RuntimeError("64T section caption did not keep name-and-letter fields only")


def _orient_front_view(adapter: Any, view: Any) -> None:
    """Turn the *Back face view -90 deg so the +X keyway sits at 12 o'clock.

    Looking at the chamfered south face (z = 0), *Back maps +X left and +Y up.
    Rotating -90 deg (CW) places +X (keyway) at 12 o'clock and +Y at 3 o'clock,
    so a vertical cutting plane through 12 and 6 o'clock with arrows pointing
    left projects an unrotated third-angle SECTION A-A directly to the right.
    """
    native = _early_bound(view, "IView")
    native.Angle = FRONT_VIEW_ANGLE
    if abs(math.remainder(float(native.Angle) - FRONT_VIEW_ANGLE, 2.0 * math.pi)) > 1e-9:
        raise RuntimeError(
            f"failed to rotate 64T face view to {FRONT_VIEW_ANGLE:.6f} rad "
            f"(read back {float(native.Angle):.6f})"
        )
    rebuild_drawing(adapter, label="orient 64T front view")
    origin = model_point_in_view(adapter, native, (0.0, 0.0, 0.0), label="64T front origin")
    keyway_pt = model_point_in_view(adapter, native, (0.001, 0.0, 0.0), label="64T front +X")
    y_pt = model_point_in_view(adapter, native, (0.0, 0.001, 0.0), label="64T front +Y")
    keyway = (keyway_pt[0] - origin[0], keyway_pt[1] - origin[1])
    y_axis = (y_pt[0] - origin[0], y_pt[1] - origin[1])
    if keyway[1] <= 0.0 or abs(keyway[0]) > 1e-8:
        raise RuntimeError(f"64T face view did not place keyway (+X) at 12 o'clock: {keyway=}")
    if y_axis[0] <= 0.0 or abs(y_axis[1]) > 1e-8:
        raise RuntimeError(f"64T face view did not place +Y at 3 o'clock: {y_axis=}")
    _telemetry.info(
        f"64T front view oriented: orientation={FRONT_VIEW_ORIENTATION}, "
        f"angle={float(native.Angle):.6f} rad, keyway={keyway}, y_axis={y_axis}"
    )


def _section_axes(adapter: Any, view: Any) -> tuple[tuple[float, float], tuple[float, float]]:
    """Sheet directions of the gear axis (+Z) and the keyway's direction (+X)."""
    origin = model_point_in_view(adapter, view, (0.0, 0.0, 0.0), label="64T section origin")
    axes = []
    for xyz, name in (((0.0, 0.0, 0.001), "gear axis"), ((0.001, 0.0, 0.0), "keyway direction")):
        point = model_point_in_view(adapter, view, xyz, label=f"64T section {name}")
        axes.append((point[0] - origin[0], point[1] - origin[1]))
    return axes[0], axes[1]


def _centre_section(adapter: Any, section: Any) -> None:
    """Land the disc's mid-thickness on its axis on SECTION_CENTER; a
    section's Position is its cut-plane origin, not its outline's centre
    (draw_pd_rack_pinion ``_centre_section``)."""
    native = _early_bound(section, "IView")
    anchor = (0.0, 0.0, FACE_WIDTH / 2000.0)
    for attempt in range(4):
        native.UpdateViewDisplayGeometry()
        projected = model_point_in_view(
            adapter, native, anchor, label=f"64T section A-A centre, pass {attempt}"
        )
        if math.dist(projected, SECTION_CENTER) <= 1e-4:
            _telemetry.info(
                f"64T section centred: mid-face at {projected}, target={SECTION_CENTER}"
            )
            return
        position = tuple(float(value) for value in native.Position)
        moved = [position[axis] + SECTION_CENTER[axis] - projected[axis] for axis in (0, 1)]
        if not native.SetViewPosition(double_array(moved), False):
            raise RuntimeError("failed to re-centre 64T section A-A")
        rebuild_drawing(adapter, label="re-centre 64T section")
    native.UpdateViewDisplayGeometry()
    projected = model_point_in_view(
        adapter, native, anchor, label="64T section A-A centre, final readback"
    )
    if math.dist(projected, SECTION_CENTER) > 1e-4:
        raise RuntimeError(
            f"64T section A-A centre stands at {projected}, not {SECTION_CENTER}"
        )
    _telemetry.info(
        f"64T section centred: mid-face at {projected}, target={SECTION_CENTER}"
    )


def _orient_section_view(adapter: Any, view: Any) -> None:
    """Align vertical cut A-A in unrotated third-angle projection (arrows left).

    With the keyway at 12 o'clock and the chamfered south face (z = 0) facing
    the viewer on the front view, a vertical cut with arrows pointing left
    places the keyway (+X) at the top and the chamfered south face on the left
    (+Z rightward) with no rotation relative to third-angle projection.
    """
    native = _early_bound(view, "IView")
    section = _early_bound(native.GetSection(), "IDrSection")
    axis, keyway = _section_axes(adapter, native)
    _telemetry.info(
        f"64T section initial: angle={float(native.Angle):.6f} rad, "
        f"reversed={bool(section.GetReversedCutDirection())}, axis={axis}, keyway={keyway}"
    )
    if axis[0] * keyway[1] - axis[1] * keyway[0] < 0.0:
        reversed_cut = not bool(section.GetReversedCutDirection())
        section.SetReversedCutDirection(reversed_cut)
        rebuild_drawing(adapter, label="reverse 64T section")
        if bool(section.GetReversedCutDirection()) != reversed_cut:
            raise RuntimeError("64T section cutting direction did not persist")
        axis, keyway = _section_axes(adapter, native)
    # If SolidWorks projected the unaligned child from the unrotated *Back
    # frame instead of the rotated parent sheet frame, align it once to match
    # true unrotated third-angle projection (+Z right, +X up).
    turn = math.atan2(axis[1], axis[0])
    if abs(turn) > 1e-8:
        native.Angle = float(native.Angle) - turn
        rebuild_drawing(adapter, label="align 64T section to third-angle projection")
        axis, keyway = _section_axes(adapter, native)
    if axis[0] <= 0.0 or abs(axis[1]) > 1e-8 or keyway[1] <= 0.0 or abs(keyway[0]) > 1e-8:
        raise RuntimeError(
            f"64T section did not align unrotated (+Z right, +X up): {axis=}, {keyway=}"
        )
    _centre_section(adapter, native)
    arrows = tuple(float(v) for v in (section.GetArrowInfo() or ()))
    if len(arrows) != 12:
        raise RuntimeError(f"expected 12 section arrow values, got {len(arrows)}")
    for idx, (s, e) in enumerate(((0, 3), (6, 9)), start=1):
        dx = arrows[e] - arrows[s]
        dy = arrows[e + 1] - arrows[s + 1]
        if dx >= 0.0 or abs(dy) > 1e-6:
            raise RuntimeError(
                f"64T section arrow {idx} does not point left: dx={dx:.6f}, dy={dy:.6f}"
            )
    _telemetry.info(
        f"64T section aligned: angle={float(native.Angle):.6f} rad, "
        f"reversed={bool(section.GetReversedCutDirection())}, arrows={arrows}"
    )


def _named(adapter: Any, annotations: list[Any], name: str) -> Any:
    matches = [a for a in annotations if dimension_name(adapter, a) == name]
    if len(matches) != 1:
        raise RuntimeError(f"expected one {name} dimension, found {len(matches)}")
    return matches[0]


def _add_bore_arc_center_mark(adapter: Any, view: Any) -> None:
    """Mark the bore axis on its 9 o'clock (-Y) circular arc, clear of both the
    12 o'clock keyway and the vertical A-A cutting line."""
    draw = adapter.currentModel
    drawing_doc = _sw_type_info.early_bound_or_flag(
        draw, "IDrawingDoc", "ActivateView", "InsertCenterMark3"
    )
    if not drawing_doc.ActivateView(view_name(adapter, view)):
        raise RuntimeError("failed to activate 64T front view for bore centre")
    draw.ClearSelection2(True)
    if not draw.Extension.SelectByID2(
        "", "EDGE", FRONT_CENTER[0] - BORE_SHEET_RADIUS, FRONT_CENTER[1], 0.0,
        False, 0, null_callout(), 0,
    ):
        raise RuntimeError("failed to select the round side of the keyed bore")
    center_mark = drawing_doc.InsertCenterMark3(2, False, False)
    draw.ClearSelection2(True)
    if center_mark is None:
        raise RuntimeError("failed to mark the keyed bore axis")


def _bore_leaders_clear(adapter: Any, front: Any, annotations: list[Any]) -> None:
    """Fail unless no two face-view leaders cross and none but the keyway width
    dimension (which spans the 12 o'clock slot symmetrically) touches the
    vertical A-A cutting line."""
    tip = _named(adapter, annotations, "OutsideDia")
    set_near_side_diameter(tip, "tip diameter")
    # Use a single near-side arrow on the lower-left bore rim so the dimension
    # line stays left of the vertical A-A cutting line.
    bore = _named(adapter, annotations, "BoreDia")
    set_near_side_diameter(bore, "bore diameter")
    rebuild_drawing(adapter, label="tip and bore diameter near-side leaders")
    tip_segments = dimension_segments(tip)
    bore_segments = dimension_segments(bore)
    t_segments = dimension_segments(_named(adapter, annotations, "KeywayT"))
    width_segments = dimension_segments(_named(adapter, annotations, "KeywayWidth"))
    assert_leaders_clear(
        {
            "OutsideDia": tip_segments,
            "BoreDia": bore_segments,
            "KeywayT": t_segments,
            "KeywayWidth": width_segments,
        },
        centre=FRONT_CENTER,
        keep_out={"OutsideDia": TIP_DIA_KEEP_OUT},
        lands_within={
            "OutsideDia": TIP_DIA_LANDING,
            "BoreDia": BORE_LANDING,
            "KeywayT": BORE_LANDING,
            "KeywayWidth": BORE_LANDING,
        },
        label="crank drive gear bore",
    )
    # KeywayWidth bridges symmetrically across the 12 o'clock slot (its
    # horizontal dimension bar spans x = FRONT_CENTER[0]); every other leader
    # stays completely clear of the vertical A-A cutting line.
    assert_leaders_clear(
        {
            "OutsideDia": tip_segments,
            "BoreDia": bore_segments,
            "KeywayT": t_segments,
            "SectionLine": section_line_segments(adapter, front),
        },
        centre=FRONT_CENTER,
        keep_out={},
        lands_within={
            "OutsideDia": TIP_DIA_LANDING,
            "BoreDia": BORE_LANDING,
            "KeywayT": BORE_LANDING,
            "SectionLine": SECTION_LINE_LANDING,
        },
        label="crank drive gear leaders vs A-A",
    )


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open crank-drive-gear source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Gear Data",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Gear Data",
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
            0: "Crank-Drive Gear Manufacturing Drawing",
            1: "Harmonic Analyzer hobby-machinist book drawing",
            2: "Harmonic Analyzer Project",
            3: "crank-drive gear; steel; 64T straight, inclined",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )
    front = place_view(
        adapter, str(SOURCE), FRONT_VIEW_ORIENTATION, *FRONT_CENTER, scale=VIEW_SCALE
    )
    _orient_front_view(adapter, front)
    section = create_section_view(
        adapter,
        front,
        line_start=(FRONT_CENTER[0], FRONT_CENTER[1] - HALF_OD - SECTION_LINE_OVERRUN),
        line_end=(FRONT_CENTER[0], FRONT_CENTER[1] + HALF_OD + SECTION_LINE_OVERRUN),
        view_xy=SECTION_CENTER,
        section_label="A",
        scale=VIEW_SCALE,
        label="64T longitudinal centre section",
    )
    _orient_section_view(adapter, section)
    _position_section_caption(adapter, section)
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    # The bore profile is a circular arc closed by the keyway; the keyed
    # shape is explicit in the face view and the section needs no hidden edges.
    for view in (front, section, iso):
        set_hidden_lines_removed(adapter, view)
    _hide_tangent_edges(front, "front")
    _hide_tangent_edges(section, "section")

    front_annotations = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="front",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    section_annotations = curate_view_dimensions(
        adapter,
        section,
        keep=SECTION_KEEP,
        view_label="section",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    # Every callout reads below its value.
    set_dimension_callouts(
        adapter, front_annotations,
        {name: DIMENSION_CALLOUTS[name] for name in FRONT_KEEP if name in DIMENSION_CALLOUTS},
    )
    set_dimension_callouts(
        adapter, section_annotations,
        {name: DIMENSION_CALLOUTS[name] for name in SECTION_KEEP},
    )
    for name in REFERENCE_DIMENSIONS:
        set_reference_dimension(
            adapter, _named(adapter, front_annotations, name), label=f"64T {name}"
        )
    assert_imported_precision(
        adapter, front_annotations + section_annotations, DRAWING_PRECISION_BY_NAME
    )
    _add_bore_arc_center_mark(adapter, front)
    # No roughness symbol: the keyed bore is a gear seat, not a running surface
    # (drawing-guidelines.md rule 6; dt_crank_drive_gear_spec.SURFACE_FINISHES).
    _bore_leaders_clear(adapter, front, front_annotations)

    add_property_linked_note(adapter, "Gear Data", *GEAR_DATA_POS, char_height=0.0025)
    if add_note(adapter, SHEET_NOTES, *NOTES_XY) is None:
        raise RuntimeError("failed to add the 64T's numbered notes")
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Crank-Drive Gear Manufacturing Drawing",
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

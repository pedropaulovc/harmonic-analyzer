r"""Reproduction script: knife bearing support (book ch. 18, pp. 42-43).

Hardened-steel bearing block that suspends the summing lever's knife edge from
the top-frame casting's integral crossbar. Clamped to the crossbar underside by
an MHA-SM-VN-52 #10-24 plain hex bolt (through a washer on the crossbar's faced
top into a bottoming tap in the block top) and located by one MHA-SM-VN-53 dowel
pressed into the crossbar and slipping into the block's round hole, datum B
(owner ruling 2026-10-24, T+H3). Per owner ruling 2026-11-08 (Pedro), #2144
item 11.3 (scheme S1), one dowel and the bolt hang the block and its yaw about
the dowel is set at MHA-SM-00 with a gauge bar through both mounts' bores.

Design (user direction 2026-06-17; refs: ch30-p003, bore.png, ch18 pp. 42-43;
2026-09-02 user re-read): unpainted heat-treated steel block with a circular
bore around the lever's 8.080 x 10.268 hexagonal pivot trunnion so only the top
vertex ridge contacts the upper bore wall while all other facets clear. Per
owner ruling 2026-11-23 (tool audit Q13, no 12 mm reamer), the bore is
Ø.4985 +.0015/0 (rather than the book's Ø.472, #290), giving ~0.99 upper and
~1.97 lower shoulder clearance. Built once and placed twice (front/back at
|z| ~ 87).

Layout (part-local): origin at the knife-edge contact line (machine
(15, 984.827, +-87)), local Z along bore/trunnion axis, +Y up, +X across. Bore
centre sits R_BORE - TOP_CLEAR below the origin. Block top seats flush against
the top-frame underside (top_frame_plane, 39.358): #10-24 bottoming tap
(.375 +/-.005 full thread, .438 drill) on bore centreline leaves >= .080 web
over the bore crown at worst case (Ø3.924 charged pilot); blind #30 dowel slip
hole (datum B) sits .300 +X of the tap axis in the 1.00-wide block.

The named "knife axis" is the contact ridge line at the part origin; the
assembly mates ``Axis3@sm-summing-lever`` coincident to it so the lever rocks
about the knife edge.

Dimensions: cad/DIMENSIONS.md ch. 18 (bore/clearance low confidence; tune vs
ch30 parity).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_sm_knife_mount.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_color, apply_material
from _document_units import apply_package_model_units
from _part_properties import part_drawing_unit
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _drill_point_cut import cut_drill_point, drill_point_volume
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    blank_reference_sketches,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_chains import define_rectilinear_chain
from _sketch_circle import define_circle
from sm_summing_lever_interface import HEX_H, HEX_W
from _fit_deviations import deviations
from _holes import (
    blind_hole_volume_mm3,
    find_planar_face,
    wizard_holes,
)
from _drawing_precision import apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_tolerances import (
    set_dimension_bilateral_tolerance,
    set_dimension_symmetric_tolerance,
)
from _part_pmi import author_part_pmi
from sm_knife_mount_spec import (
    BLK_HALF_X,
    BORE_DIA_BAND,
    BORE_DIA_PLACES,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    HOLE_ROW_FACE_DISTANCE,
    HOLE_ROW_FACE_PLACES,
    HOLE_ROW_FACE_TOL,
    ISOMETRIC_VIEW_NOTE,
    PIN_HOLE_DEPTH,
    PIN_HOLE_DIA,
    PIN_HOLE_X,
    STUD_TAP_DIA,
    STUD_TAP_DRILL_DEPTH,
    STUD_TAP_SPEC,
    STUD_THREAD,
    SUPPORT_Z_THICK,
    SURFACE_FINISHES,
    UNIT,
)
import sm_knife_mount_spec
from top_frame_plane import KNIFE_Y, TOP_FRAME_UNDERSIDE_Y

import _telemetry

PART_NAME = "sm-knife-mount"
# Unpainted heat-treated steel block (ch18 p.42, 2026-09-02 user re-read).
MATERIAL = "Plain Carbon Steel"
HARDENED_STEEL = (0.30, 0.30, 0.31)  # dark heat-treated grey, unpainted

# --- knife-edge geometry (synced with the lever's hex trunnion) ------------
RIDGE_Y = HEX_H / 2.0  # hex top vertex above pivot/cylinder centreline (5.134)

# --- bore: top-edge contact only around the 8.080 x 10.268 hex trunnion ----
# Ø.4985 bore (owner ruling 2026-11-23, tool audit Q13; ~0.99 upper and ~1.97
# lower shoulder clearance).
R_BORE = sm_knife_mount_spec.R_BORE
# Top vertex clearance below the bore crown; sets bore centre BASIC height
# under top seat on the inch grid (14.866 - 0.26735 + 6.33095 = 20.9296, .824).
TOP_CLEAR = 0.26735
# Bore centre below origin so only the upper wall approaches the ridge.
BORE_CY = TOP_CLEAR - R_BORE  # -6.0636 (bore crown at local y +TOP_CLEAR)

# --- block body (clamped to the crossbar) ----------------------------------
# SUPPORT_Z_THICK (.55) and BLK_HALF_X (1.00 across) come from the spec
# (owner ruling 2026-11-08 (Pedro), #2144 item 11.3).
# Keeps 1.17 block height under Ø.4985 bore (owner ruling 2026-11-23, Q13).
WALL = 2.45745  # nominal material below the bore
BLK_BOT = BORE_CY - R_BORE - WALL  # -14.852

# Top seat clamps flush to the faced top-frame casting underside (Ra 3.2,
# user ruling 2026-10-12) via the #10-24 hanger bolt (build_sm_summing_assembly).
# KNIFE_Y is machine Y of the pivot centreline (spring_mount_geom.KNIFE).
CASTING_UNDERSIDE_Y = TOP_FRAME_UNDERSIDE_Y  # faced underside (integral crossbar)
MOUNT_GAP = 0.0  # seat clamped to the faced underside by the #10-24 bolt
CONTACT_Y = KNIFE_Y + RIDGE_Y  # machine y of the knife-edge contact line (984.8272)
BLK_TOP = CASTING_UNDERSIDE_Y - CONTACT_Y - MOUNT_GAP  # local top (14.866)
if abs(BLK_TOP - sm_knife_mount_spec.BLK_TOP) > 0.005:
    raise AssertionError(
        f"knife-mount BLK_TOP {BLK_TOP:.4f} != spec {sm_knife_mount_spec.BLK_TOP}"
    )
if (
    abs(BORE_CY - sm_knife_mount_spec.BORE_CY) > 1e-9
    or abs(BLK_BOT - sm_knife_mount_spec.BLK_BOT) > 1e-9
):
    raise AssertionError(
        f"knife-mount bore centre {BORE_CY:.4f} / bottom {BLK_BOT:.4f} != spec"
    )
# The bore centre's BASIC height under the datum-A top seat, exactly as
# modelled: 14.866 + 6.0636 = 20.9296 (.824).  The sheet prints it
# (draw_sm_knife_mount) at the places that carry it unrounded.
BORE_CENTRE_DEPTH = BLK_TOP - BORE_CY
# The spec judges the tap's web at its mirror; re-judge it here at the
# derived top (2.100: the charged pilot envelope, Ø3.924, not the accepted
# Ø3.8989, at the sharpest accepted point, 117 deg).
_TAP_WEB_WORST = sm_knife_mount_spec.tap_web_worst(
    BLK_TOP,
    sm_knife_mount_spec.STUD_TAP_DRILL_DEPTH,
    sm_knife_mount_spec.STUD_TAP_DIA,
)
if _TAP_WEB_WORST < sm_knife_mount_spec.STUD_TAP_WEB_MIN:
    raise AssertionError(
        f"knife-mount tap point leaves {_TAP_WEB_WORST:.3f} over the bore crown"
    )

THROUGH_CUT_DEPTH = SUPPORT_Z_THICK + 4.0  # > the block thickness, both directions

# --- the MHA-SM-VN-53 slip seat: blind, to a drill point, in the top seat ---
_R_PIN = PIN_HOLE_DIA / 2.0
V_PIN = math.pi * _R_PIN**2 * PIN_HOLE_DEPTH
V_PIN_POINT = drill_point_volume(_R_PIN)


def cut_pin_hole_point(adapter) -> None:
    """Cut the slip hole's 118° drill point under its full diameter.

    Owner decision 2026-11-19 (#3124, item 4): ends in a drill point rather than
    a flat bottom since nothing seats on the floor. Half-section sketched on the
    Front plane (z = 0, sketch u/v = model X/Y) and revolved about B's axis.
    """
    label = "dowel slip-hole drill point"
    check(f"create_sketch {label}", adapter.create_sketch("Front"))
    cut_drill_point(
        adapter,
        label=label,
        floor_centre=(PIN_HOLE_X, BLK_TOP - PIN_HOLE_DEPTH),
        radius=_R_PIN,
        wall_sign=1,
        tip_sign=-1,
        profile_name="PinHolePointProfile",
        feature_name="PinHolePoint",
    )

# B's row from the front face (model +Z) prints from a hidden reference line
# (the build_ch_channel_lever PlateOffsetReference pattern; no metal): on the
# Top plane (sketch u = model X, v = -model Z) along datum B's axis, from the
# axis (v = 0) to the front face (v = -SUPPORT_Z_THICK / 2).  The block is a
# mid-plane extrude, so the value is driven from its own global, and the
# line's dimension carries the spec's band and places natively.
HOLE_ROW_SKETCH = "HoleRowReference"
_HOLE_ROW_START = (PIN_HOLE_X, 0.0)
_HOLE_ROW_END = (PIN_HOLE_X, -HOLE_ROW_FACE_DISTANCE)


def _volume(adapter) -> float:
    res = adapter.get_mass_properties()
    return res.data.volume if res.is_success else float("nan")


def _mass(adapter) -> tuple[float, list[float]]:
    res = adapter.get_mass_properties()
    if not res.is_success:
        raise RuntimeError(f"knife-mount mass properties failed: {res.error}")
    return float(res.data.volume), [float(c) for c in res.data.center_of_mass]


@_telemetry.traced("part.knife_mount.hole_row_reference")
def hole_row_reference(adapter) -> list[tuple[str, str]]:
    """Sketch the datum-B axis -> front-face reference line; return its drives."""
    check(f"create_sketch {HOLE_ROW_SKETCH}", adapter.create_sketch("Top"))
    # Direct-to-DB: the line runs along B's axis line through the slip seat,
    # so creation-time inference would over-define the sketch.
    set_sketch_direct_db(adapter, True)
    line = check(
        f"{HOLE_ROW_SKETCH} line",
        adapter.add_line(
            _HOLE_ROW_START[0], _HOLE_ROW_START[1], _HOLE_ROW_END[0], _HOLE_ROW_END[1]
        ),
    )
    set_sketch_direct_db(adapter, False)
    # ConstructionGeometry is declared on ISketchSegment, not the ISketchLine
    # the registry binds.
    segment = _early_bound(adapter._sketch_entities[line], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{line} did not take the construction flag")
    check(
        f"{HOLE_ROW_SKETCH} vertical",
        adapter.add_sketch_constraint(line, None, "vertical"),
    )
    dimension_between(
        adapter,
        f"{line}.start",
        f"{line}.end",
        "vertical_distance",
        HOLE_ROW_FACE_DISTANCE,
        HOLE_ROW_SKETCH,
    )
    anchor_point_to_origin(
        adapter, f"{line}.start", *_HOLE_ROW_START, HOLE_ROW_SKETCH
    )
    ensure_fully_defined(adapter, f"{HOLE_ROW_SKETCH} sketch")
    check(f"exit_sketch {HOLE_ROW_SKETCH}", adapter.exit_sketch())
    name_last_feature(adapter, HOLE_ROW_SKETCH)
    full = name_dimensions(adapter, HOLE_ROW_SKETCH, ["HoleRowFace", "HoleRowAnchorX"])
    dimension = _early_bound(adapter.currentModel.Parameter(full[0]), "IDimension")
    measured = float(dimension.SystemValue) * 1000.0
    if abs(measured - HOLE_ROW_FACE_DISTANCE) > 1e-6:
        raise RuntimeError(
            f"{full[0]} measures {measured:g} mm, expected {HOLE_ROW_FACE_DISTANCE:g} mm"
        )
    return list(zip(full, ('"SupportZThick" / 2', '"PinHoleX"'), strict=True))


def _open_top_seat_sketch(
    adapter, stations_x: tuple[float, ...], on_seat: int
) -> tuple[list[tuple[float, float]], bool]:
    """Open a sketch on the top seat and map dowel-line points into sketch (u, v).

    Uses a face sketch (same pattern as build_pd_transgear_arm._open_end_face_sketch)
    so blind depth anchors on the seat face. Maps points via ModelToSketchTransform
    because SolidWorks chooses the face sketch axes. First ``on_seat`` stations pick
    the face; returns mapped (u, v) points and whether sketch normal points +Y (out).
    """
    import pythoncom
    from win32com.client import VARIANT

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    centres = [(x, BLK_TOP, 0.0) for x in stations_x]
    face = find_planar_face(
        model, (0.0, 1.0, 0.0), [list(c) for c in centres[:on_seat]]
    )
    model.ClearSelection2(True)
    if not _early_bound(face, "IEntity").Select2(False, 0):
        raise RuntimeError("dowel hole: top seat Select2 failed")
    adapter.currentSketchManager = model.SketchManager
    adapter._reset_sketch_entity_registry()
    model.SketchManager.InsertSketch(True)
    active = adapter.currentModel.GetActiveSketch2()
    if active is None:
        raise RuntimeError("dowel hole: no active sketch on the top seat")
    adapter.currentSketch = active
    adapter._sketch_count += 1
    adapter._last_sketch_name = str(active.Name)
    sketch = _early_bound(active, "ISketch")
    math_util = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    xform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")

    def to_sketch(model_mm: tuple[float, float, float]) -> tuple[float, ...]:
        point = math_util.CreatePoint(
            VARIANT(
                pythoncom.VT_ARRAY | pythoncom.VT_R8, [c / 1000.0 for c in model_mm]
            )
        )
        mapped = _early_bound(
            _early_bound(point, "IMathPoint").MultiplyTransform(xform), "IMathPoint"
        )
        return tuple(c * 1000.0 for c in mapped.ArrayData)

    mapped: list[tuple[float, float]] = []
    for centre in centres:
        u, v, w = to_sketch(centre)
        if abs(w) > 1e-4:
            raise RuntimeError(f"dowel-line point is {w:g} mm off the top-seat sketch")
        mapped.append((u, v))
    w_out = to_sketch((PIN_HOLE_X, BLK_TOP + 1.0, 0.0))[2]
    if abs(abs(w_out) - 1.0) > 1e-4:
        raise RuntimeError(f"top-seat sketch normal is not along Y (w {w_out:g})")
    return mapped, w_out > 0.0


def _volume(adapter) -> float:
    res = adapter.get_mass_properties()
    return res.data.volume if res.is_success else float("nan")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (``mm`` suffix required: inch document parses bare numbers
    # in inches). BoreCy and BlkBot are derived equations of the primitives.
    set_global(adapter, "RBore", f"{R_BORE}mm")
    set_global(adapter, "TopClear", f"{TOP_CLEAR}mm")
    set_global(adapter, "SupportZThick", f"{SUPPORT_Z_THICK}mm")
    set_global(adapter, "BlkHalfX", f"{BLK_HALF_X}mm")
    set_global(adapter, "Wall", f"{WALL}mm")
    set_global(adapter, "BlkTop", f"{BLK_TOP}mm")
    set_global(adapter, "PinHoleX", f"{PIN_HOLE_X}mm")
    set_global(adapter, "PinHoleDia", f"{PIN_HOLE_DIA}mm")
    set_global(adapter, "PinHoleDepth", f"{PIN_HOLE_DEPTH}mm")
    set_global(adapter, "BoreCy", '"TopClear" - "RBore"')
    set_global(adapter, "BlkBot", '"BoreCy" - "RBore" - "Wall"')

    # Collected drive equations, applied in one batch after full model rebuild.
    drive_jobs: list[tuple[str, str]] = []

    # 1. Bearing block: asymmetric Front-plane rectangle, mid-plane extrude along Z.
    # Anchor at (BlkHalfX, BlkBot) puts BlockHeight on the -X face where the
    # drawing prints it, keeping extension lines clear of the bore position-frame
    # leader (layout audit leader-crosses-line, MHA-SM-02).
    block_dims = SketchDims()
    check("create_sketch block", adapter.create_sketch("Front"))
    block_rect = [
        (BLK_HALF_X, BLK_BOT),
        (-BLK_HALF_X, BLK_BOT),
        (-BLK_HALF_X, BLK_TOP),
        (BLK_HALF_X, BLK_TOP),
    ]
    block = add_line_chain(adapter, block_rect)
    define_rectilinear_chain(
        adapter,
        block,
        block_rect,
        label="block",
        dims=block_dims,
        names=["BlockWidth", "BlockHeight", "BlockAnchorX", "BlockAnchorZ"],
        drives=[
            '2 * "BlkHalfX"',
            '"BlkTop" - "BlkBot"',
            '"BlkHalfX"',
            '-"BlkBot"',
        ],
    )
    ensure_fully_defined(adapter, "block sketch")
    check("exit_sketch block", adapter.exit_sketch())
    name_last_feature(adapter, "BlockProfile")
    drive_jobs += block_dims.apply(adapter, "BlockProfile")
    check(
        "extrude block",
        adapter.create_extrusion(
            ExtrusionParameters(depth=SUPPORT_Z_THICK, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Block")
    expected = 2.0 * BLK_HALF_X * (BLK_TOP - BLK_BOT) * SUPPORT_Z_THICK
    vol = _volume(adapter)
    _telemetry.info(f"volume after block: {vol:.1f} mm^3 (analytic {expected:.1f})")
    if abs(vol - expected) > 0.005 * expected:
        raise RuntimeError(f"block volume {vol:.1f} != {expected:.1f}")

    # 2. Circular bore through the block (the trunnion rides inside; only the
    #    hex top vertex nears the upper inner wall). Centred TOP_CLEAR below the
    #    ridge so the rest of the hex clears. On the Y-axis (x 0): only the
    #    centre-Z + diameter are dims (the X is a relation).
    bore_dims = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        BORE_CY,
        R_BORE,
        "knife bore",
        dims=bore_dims,
        names=("BoreCx", "BoreCz", "BoreDia"),
        drives=(None, '-"BoreCy"', '2 * "RBore"'),
    )
    ensure_fully_defined(adapter, "bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    name_last_feature(adapter, "BoreProfile")
    drive_jobs += bore_dims.apply(adapter, "BoreProfile")
    check(
        "cut knife bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=THROUGH_CUT_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "KnifeBore")
    expected -= math.pi * R_BORE**2 * SUPPORT_Z_THICK
    vol = _volume(adapter)
    _telemetry.info(f"volume after bore: {vol:.1f} mm^3 (analytic {expected:.1f})")
    if abs(vol - expected) > 0.01 * expected:
        raise RuntimeError(f"bore volume {vol:.1f} != {expected:.1f}")

    # Sanity: hex must fit the bore with only the top vertex near the wall.
    hex_top = 0.0  # ridge = origin
    gap_top = (BORE_CY + R_BORE) - hex_top
    if not 0.0 < gap_top < 0.5:
        raise RuntimeError(f"top-edge gap {gap_top:.3f} mm out of (0, 0.5)")
    # widest hex point (shoulder at +-HEX_W/2, y = -RIDGE_Y +- HEX_H/4) must
    # clear the bore wall.
    for sy in (-RIDGE_Y + HEX_H / 4.0, -RIDGE_Y - HEX_H / 4.0):
        d = math.hypot(HEX_W / 2.0, sy - BORE_CY)
        if d > R_BORE - 0.5:
            raise RuntimeError(
                f"hex shoulder {d:.3f} mm too close to Ø{2 * R_BORE} bore"
            )

    # Hanger-bolt tap: native Hole Wizard #10-24 bottoming tap on top centreline
    # (origin-axis relations, no placement dims). Charged pilot stops _TAP_WEB_WORST
    # (2.100) above the bore crown.
    wizard_holes(
        adapter,
        STUD_TAP_SPEC,
        [[0.0, BLK_TOP, 0.0]],
        (0.0, 1.0, 0.0),
        f"knife-hanger bolt tapped hole ({STUD_THREAD})",
        name="StudTap",
        # Omit expect_dia_mm: blind hole definitions read 0.0 for diameter on
        # this seat (through-hole check only); volume check below verifies cut.
    )
    expected -= blind_hole_volume_mm3(STUD_TAP_DIA, STUD_TAP_DRILL_DEPTH)
    vol = _volume(adapter)
    _telemetry.info(f"volume after stud tap: {vol:.1f} mm^3 (analytic {expected:.1f})")
    if abs(vol - expected) > 0.01 * expected:
        raise RuntimeError(f"stud tap volume {vol:.1f} != {expected:.1f}")

    # MHA-SM-VN-53 slip seat (owner rulings 2026-10-24 T+H3, 2026-11-08 #2144
    # item 11.3, 2026-11-19 #3124 item 4): blind round hole at +PIN_HOLE_X
    # (datum B) cut-extruded to full-diameter depth, then 118° drill point.
    # Second point at -PIN_HOLE_X only orients the face sketch axes.
    before, com_before = _mass(adapter)
    pin = SketchDims()
    (b_uv, ref_uv), normal_out = _open_top_seat_sketch(
        adapter, (PIN_HOLE_X, -PIN_HOLE_X), on_seat=2
    )
    along_u = abs(ref_uv[0] - b_uv[0]) > abs(ref_uv[1] - b_uv[1])

    # The seat's sketch axes carry model x on one axis and z (= 0) on the
    # other: snap B's across coordinate to zero.
    across = b_uv[1] if along_u else b_uv[0]
    if abs(across) > 1e-4:
        raise RuntimeError(f"datum-B hole centre mapped {across:g} mm off the dowel line")
    b_uv = (b_uv[0], 0.0) if along_u else (0.0, b_uv[1])
    define_circle(
        adapter,
        *b_uv,
        _R_PIN,
        f"datum-B slip hole x {PIN_HOLE_X:+.3f}",
        dims=pin,
        names=("PinHoleX", "PinHoleX", "PinHoleDia"),
        drives=('"PinHoleX"', '"PinHoleX"', '"PinHoleDia"'),
    )
    ensure_fully_defined(adapter, "dowel slip-hole sketch")
    check("exit_sketch dowel slip hole", adapter.exit_sketch())
    name_last_feature(adapter, "PinHoleProfile")
    drive_jobs += pin.apply(adapter, "PinHoleProfile")
    # A cut runs opposite the sketch normal unless reversed.
    check(
        "cut dowel slip hole",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=PIN_HOLE_DEPTH, reverse_direction=not normal_out)
        ),
    )
    name_last_feature(adapter, "PinHole")
    drive_jobs += [
        (name_dimensions(adapter, "PinHole", ["PinHoleDepth"])[0], '"PinHoleDepth"')
    ]
    expected -= V_PIN
    after, com_after = _mass(adapter)
    if abs((before - after) - V_PIN) > 0.02 * V_PIN:
        raise RuntimeError(
            f"dowel slip hole removed {before - after:.2f} mm^3, expected "
            f"{V_PIN:.2f}: the hole misplaced or cut the wrong way"
        )
    # The hole (+X) removes metal from the top, so the centre of mass moves
    # -X (a mirrored sketch moves it +X) and drops.
    if com_after[0] >= com_before[0] or com_after[1] >= com_before[1]:
        raise RuntimeError(
            "dowel slip hole is not the +X hole cut down from the top seat (COM "
            f"{com_before[0]:.4f}, {com_before[1]:.4f} -> "
            f"{com_after[0]:.4f}, {com_after[1]:.4f})"
        )
    _telemetry.success(
        f"dowel slip hole (top-seat sketch B {b_uv}) removed "
        f"{before - after:.2f} mm^3 (analytic {V_PIN:.2f})"
    )
    cut_pin_hole_point(adapter)
    expected -= V_PIN_POINT
    vol = _volume(adapter)
    if abs((after - vol) - V_PIN_POINT) > 0.02 * V_PIN_POINT:
        raise RuntimeError(
            f"dowel slip-hole drill point removed {after - vol:.3f} mm^3, expected "
            f"{V_PIN_POINT:.3f}"
        )
    drive_jobs += hole_row_reference(adapter)

    # Named axis = the knife-edge contact ridge line (part origin, along Z). The
    # assembly mates Axis3@sm-summing-lever (the hex ridge) coincident to it.
    name_bore_axis(adapter, "Top Plane", 0.0, "Right Plane", 0.0, "knife axis")

    # Apply deferred drive equations after full rebuild, then verify volume stays unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven knife mount (equations neutral)", expected, 0.01 * expected
    )
    # Saved shown, the reference line would print in every assembly render.
    blank_reference_sketches(adapter, (HOLE_ROW_SKETCH,))

    apply_material(adapter, MATERIAL)
    # Heat-treated dark grey, unpainted (ch18 p.42).
    apply_color(adapter, HARDENED_STEEL)
    report_mass_properties(adapter)

    # Datum B's Ø is a #30 drill (owner ruling 2026-11-24, fit audit OQ19):
    # no native band, the title block's DRILLED HOLES row accepts it.
    # B's row from the front face: the .XX band, printed at the row's three
    # places (.275 +/-.010), on the reference line's own dimension.
    set_dimension_symmetric_tolerance(
        adapter,
        HOLE_ROW_SKETCH,
        "HoleRowFace",
        HOLE_ROW_FACE_TOL,
        places=HOLE_ROW_FACE_PLACES,
        display_unit=UNIT,
    )
    # The bored knife bore's +.0015/0 band (sm_knife_mount_spec.BORE_DIA_BAND),
    # printed at its four places: Ø.4985 +.0015/.0000 THRU.
    set_dimension_bilateral_tolerance(
        adapter,
        "BoreProfile",
        "BoreDia",
        *deviations(BORE_DIA_BAND),
        places=BORE_DIA_PLACES,
        display_unit=UNIT,
    )
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    # Manufacturing drawing support: mark exactly the print's dimensions and
    # stamp the make-critical title-block properties.
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {"Isometric View Note": ISOMETRIC_VIEW_NOTE},
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

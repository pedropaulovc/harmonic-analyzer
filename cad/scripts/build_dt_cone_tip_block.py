r"""Build the cone tip block (book ch. 12, p. 18; video 4/4 stills).

Adjuster-support block at the thin end of the cone shaft, mounted on the swing
platform beside the pivot. Carries the 1/4-28 slotted fillister end screw
(MHA-DT-39) threaded from the north face; the screw end bears on T006's brass
bushing and sets shaft end play (owner decision C1 keyed, 2026-11-09, PR #1992).

Dimensions from the p.18 top-down and v4_t00393 still; ``ADJUSTER_AXIS_HEIGHT +
PLATE_T`` equals the drive height above base top (asserted in
``build_dt_drive_train_assembly``). Per user ruling (2026-09-29,
eight-views-4.png lower right), this is a straight prism with one #4-40 blind
foot tap (``FootBore``) offset ``FOOT_TAP_OFFSET_X`` from the adjuster axis.

Layout: stands on Top centred on origin, adjuster axis along Z at
``y = ADJUSTER_AXIS_HEIGHT``. Emits named ``adjuster axis`` (end screw mate)
and ``dowel axis`` (MHA-DT-VN-69 bonded locating dowel; rule-23 retention,
owner ruling 2026-11-07, MHA-DT-00 rubric sample, PR #2248).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_cone_tip_block.py
"""

from __future__ import annotations

import math
import sys

from _appearance import PANEL_BLACK, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _document_units import apply_package_model_units
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _part_properties import part_drawing_unit
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
)
from _sketch_circle import define_circle
from _sketch_rectangle import define_centered_rectangle
from _drawing_precision import apply_drawing_precision
from _drawing_tolerances import set_dimension_bilateral_tolerance
from _fit_deviations import deviations
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from dt_cone_tip_block_spec import (
    ADJUSTER_BORE_SPEC,
    ADJUSTER_BORE_DIA,
    ADJUSTER_CSK,
    ADJUSTER_AXIS_HEIGHT,
    BLOCK_HEIGHT,
    BLOCK_WIDTH_BAND,
    BLOCK_WIDTH_PLACES,
    BLOCK_X,
    BLOCK_Z,
    DOWEL_FROM_TAP,
    DOWEL_HOLE_DEPTH,
    DOWEL_HOLE_DIA,
    DOWEL_X,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    FOOT_BORE_DIA,
    FOOT_BORE_SPEC,
    FOOT_TAP_OFFSET_X,
    FOOT_TAP_X,
    FOOT_TAP_Z,
    MIN_WEB_MM,
    PASSAGE_CENTER_DATUM,
    PINCH_CLEARANCE_DIA,
    PINCH_BORE_SPEC,
    PINCH_BORE_DIA,
    PINCH_CLEARANCE_SPEC,
    PINCH_DEPTH_CENTER,
    PINCH_HEIGHT,
    PINCH_RISE,
    PINCH_Z,
    SLIT_DEPTH,
    SLIT_W,
    SURFACE_FINISHES,
    UNIT,
    WORST_SCREW_ENVELOPE_GAP_MM,
    WORST_SLIT_MOUTH_WEB_MM,
    WORST_TOP_LIGAMENT_MM,
)
from _holes import blind_hole_volume_mm3, wizard_holes
from _part_pmi import author_part_pmi
from _visibility import blank_reference_geometry

PART_NAME = "dt-cone-tip-block"
MATERIAL = "Plain Carbon Steel"  # black-finished steel, like the platform it rides

# The points-only sketches that carry the drawing's location dimensions
# (_author_reference_dimension); hidden in the part before save.
REFERENCE_SKETCHES = (
    "PassageCenterReference",
    "AxisHeightReference",
    "PinchDepthReference",
    "PinchHeightReference",
    "FootTapXReference",
    "FootTapZReference",
    "DowelXReference",
)

# Envelope and feature parameters come from dt_cone_tip_block_spec (shared with
# the drawing). Adjuster + pinch lock (item 5, v4_t00471 / 7:49): native 1/4-28
# through tap (drawing-guidelines.md rule 18 E11/W1) plus McMaster 91794A112
# #4-40 pinch screw (normal #4 clearance in near jaw, #4-40 UNC-2B in far jaw).
PINCH_BORE_Y = PINCH_HEIGHT
# The side face PassageCenter and FootTapX measure from (sketch x on the
# Front and Top planes, both +X to the right).
DATUM_FACE_X = {"-X": -BLOCK_X / 2.0, "+X": BLOCK_X / 2.0}[PASSAGE_CENTER_DATUM]

# The print-level guards in the spec include every applicable tolerance band.
# These nominal checks catch a model/feature drift before the native build.
if PINCH_BORE_Y - PINCH_BORE_DIA / 2.0 < ADJUSTER_AXIS_HEIGHT + ADJUSTER_BORE_DIA / 2.0:
    raise AssertionError("pinch tap-drill clips the adjuster tap-drill")
if BLOCK_HEIGHT - PINCH_BORE_Y - PINCH_CLEARANCE_DIA / 2.0 < MIN_WEB_MM:
    raise AssertionError("pinch clearance leaves too little nominal top wall")
if round(WORST_SLIT_MOUTH_WEB_MM, 6) < MIN_WEB_MM or WORST_SCREW_ENVELOPE_GAP_MM <= 0.0:
    raise AssertionError("approved pinch-to-adjuster web no longer closes")
if round(WORST_TOP_LIGAMENT_MM, 6) < MIN_WEB_MM:
    raise AssertionError("approved worst-case top ligament no longer closes")
if BLOCK_HEIGHT - SLIT_DEPTH > PINCH_BORE_Y - PINCH_BORE_DIA / 2.0:
    raise AssertionError("top slit does not cross the pinch bore")


def _slit_removed() -> float:
    """Slit volume net of the already-void through tap drill and the two
    countersinks where they rise into the slit (each a 45-degree triangle of
    side ADJUSTER_CSK across the slit width at the top of the bore)."""
    r_cb = ADJUSTER_BORE_DIA / 2.0
    y_cb, y_bot = ADJUSTER_AXIS_HEIGHT, BLOCK_HEIGHT - SLIT_DEPTH
    x_half = SLIT_W / 2.0

    def a_void(r: float) -> float:
        """In-slit void area of a concentric circle of radius r at bore height:
        integral over |x| < min(x_half, r) of (circle top - max(slit bottom,
        circle bottom)), Simpson."""
        if r <= 0.0:
            return 0.0
        lim = min(x_half, r)
        h = lim / 200.0
        xs = [-lim + k * h for k in range(401)]

        def f(x: float) -> float:
            s = math.sqrt(max(r * r - x * x, 0.0))
            return max((y_cb + s) - max(y_bot, y_cb - s), 0.0)

        simpson = f(xs[0]) + f(xs[-1]) + 4.0 * sum(f(x) for x in xs[1:-1:2]) \
            + 2.0 * sum(f(x) for x in xs[2:-1:2])
        return simpson * h / 3.0

    v = SLIT_W * BLOCK_Z * SLIT_DEPTH
    v -= a_void(r_cb) * BLOCK_Z  # the through tap drill is already void
    v -= 2.0 * SLIT_W * ADJUSTER_CSK**2 / 2.0
    return v

def _add_reference_point(adapter, uv: tuple[float, float], label: str) -> str:
    """One sketch point straight into the sketch DB (no inference snap),
    registered for the adapter's dimension refs."""
    sketch_manager = _early_bound(adapter.currentSketchManager, "ISketchManager")
    previous = bool(sketch_manager.AddToDB)
    sketch_manager.AddToDB = True
    try:
        point = sketch_manager.CreatePoint(uv[0] / 1000.0, uv[1] / 1000.0, 0.0)
    finally:
        sketch_manager.AddToDB = previous
    if point is None:
        raise RuntimeError(f"cannot create the {label} reference point")
    return adapter._register_sketch_entity("Point", point)


def _author_reference_dimension(
    adapter,
    *,
    plane: str,
    start: tuple[float, float],
    end: tuple[float, float],
    orientation: str,
    dimension_type: str,
    value_mm: float,
    feature_name: str,
    dimension_name: str,
    drive_expression: str,
) -> None:
    """Create a two-point reference sketch with one driving dimension. Uses
    points instead of a construction line because lines under a face edge
    printed grey over the object outline when unhidden on the sheet (machinist
    review of cd1153854; #1688)."""
    check(
        f"create_sketch {feature_name}",
        adapter.create_sketch(plane),
    )
    first = _add_reference_point(adapter, start, f"{feature_name} start")
    second = _add_reference_point(adapter, end, f"{feature_name} end")
    check(
        f"{feature_name} {orientation}",
        adapter.add_sketch_constraint(first, second, f"{orientation}_points"),
    )
    dimension_between(
        adapter,
        first,
        second,
        dimension_type,
        value_mm,
        feature_name,
    )
    anchor_point_to_origin(
        adapter,
        first,
        *start,
        feature_name,
    )
    ensure_fully_defined(adapter, f"{feature_name} sketch")
    check(f"exit_sketch {feature_name}", adapter.exit_sketch())
    name_last_feature(adapter, feature_name)
    full_name = name_dimensions(
        adapter, feature_name, [dimension_name]
    )[0]
    drive_dimension(adapter, full_name, drive_expression)
    force_rebuild(adapter)


def _blank_reference_sketches(adapter, sketches: tuple[str, ...]) -> None:
    """Hide unabsorbed reference sketches so assemblies do not render them
    (8929d954); drawings still import their dimensions."""
    part_doc = _early_bound(adapter.currentModel, "IPartDoc")
    for sketch in sketches:
        blank_sketch(adapter, sketch)
        feature = _early_bound(part_doc.FeatureByName(sketch), "IFeature")
        state = int(feature.Visible)
        if state != 1:  # swVisibilityStateHide
            raise RuntimeError(f"{sketch} still visible after BlankSketch (state {state})")

def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (mm suffixes required in this inch document; adjuster
    # and pinch tap diameters come from Hole Wizard ANSI-inch tables).
    set_global(adapter, "BlockX", f"{BLOCK_X}mm")
    set_global(adapter, "BlockZ", f"{BLOCK_Z}mm")
    set_global(adapter, "BlockHeight", f"{BLOCK_HEIGHT}mm")
    set_global(adapter, "AdjusterAxisHeight", f"{ADJUSTER_AXIS_HEIGHT}mm")
    set_global(adapter, "SlitW", f"{SLIT_W}mm")
    set_global(adapter, "SlitDepth", f"{SLIT_DEPTH}mm")
    set_global(adapter, "PinchRise", f"{PINCH_RISE}mm")
    set_global(adapter, "PassageCenter", '"BlockX" / 2')
    set_global(adapter, "PinchDepthCenter", f"{PINCH_DEPTH_CENTER}mm")
    set_global(adapter, "FootTapOffsetX", f"{FOOT_TAP_OFFSET_X}mm")
    set_global(adapter, "FootTapX", '"BlockX" / 2 + "FootTapOffsetX"')
    set_global(adapter, "FootTapZ", '"BlockZ" / 2')
    # Rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample, PR
    # #2248): the locating dowel's station and drilled hole.
    set_global(adapter, "DowelFromTap", f"{DOWEL_FROM_TAP}mm")
    set_global(adapter, "DowelHoleDia", f"{DOWEL_HOLE_DIA}mm")
    set_global(adapter, "DowelHoleDepth", f"{DOWEL_HOLE_DEPTH}mm")
    set_global(
        adapter, "PinchBoreY", '"AdjusterAxisHeight" + "PinchRise"'
    )

    drive_jobs: list[tuple[str, str]] = []

    # Origin-centred rectangular footprint on the Top plane.
    block = SketchDims()
    check("create_sketch block", adapter.create_sketch("Top"))
    define_centered_rectangle(
        adapter, BLOCK_X / 2.0, BLOCK_Z / 2.0, "block", dims=block,
        name_width="Width", drive_width='"BlockX"',
        name_depth="Depth", drive_depth='"BlockZ"',
    )
    ensure_fully_defined(adapter, "block sketch")
    check("exit_sketch block", adapter.exit_sketch())
    name_last_feature(adapter, "BlockProfile")
    drive_jobs += block.apply(adapter, "BlockProfile")
    check(
        "extrude block",
        adapter.create_extrusion(ExtrusionParameters(depth=BLOCK_HEIGHT)),
    )
    name_last_feature(adapter, "Block")
    # Name the extrude depth so block height can be marked for the drawing.
    block_depth_dim = name_dimensions(adapter, "Block", ["BlockHt"])
    drive_jobs += [(block_depth_dim[0], '"BlockHeight"')]
    v_block = BLOCK_X * BLOCK_Z * BLOCK_HEIGHT
    volume = volume_check(adapter, "block", v_block, 0.005 * v_block)

    # Adjuster thread (v4_t00471 / 7:49; drawing-guidelines.md rule 18 E11/W1):
    # native Hole Wizard 1/4-28 through tap on the cone axis, drilled before
    # the slit so its removed volume is a clean cylinder.
    adjuster_cut = wizard_holes(
        adapter, ADJUSTER_BORE_SPEC,
        [[0.0, ADJUSTER_AXIS_HEIGHT, BLOCK_Z / 2.0]],
        (0.0, 0.0, 1.0),
        f"adjuster tapped hole ({ADJUSTER_BORE_SPEC.size} through)",
        name="AdjusterBore",
        placement_dims=[((None, None), ("CbZ", '"AdjusterAxisHeight"'))],
    )
    drive_jobs += adjuster_cut.placement_drive_jobs
    r_cb = ADJUSTER_BORE_DIA / 2.0
    v_cb = math.pi * r_cb**2 * BLOCK_Z
    volume = volume_check(adapter, "adjuster bore", volume - v_cb, 0.03 * v_cb)

    # 90-degree countersink on both mouths: a 45-degree break of ADJUSTER_CSK
    # on each tap-drill edge, so the first full thread starts under it.
    check(
        "countersink adjuster mouths",
        adapter.add_chamfer(
            ADJUSTER_CSK,
            [
                [r_cb, ADJUSTER_AXIS_HEIGHT, z_face]
                for z_face in (-BLOCK_Z / 2.0, BLOCK_Z / 2.0)
            ],
        ),
    )
    name_last_feature(adapter, "AdjusterCountersinks")
    v_csk = 2.0 * math.pi * ADJUSTER_CSK**2 * (r_cb + ADJUSTER_CSK / 3.0)
    volume = volume_check(
        adapter, "adjuster countersinks", volume - v_csk, 0.03 * v_csk + 0.05
    )

    # Top slit + perpendicular pinch screw: the 1.2-wide slit runs below the
    # cross-bore so the exact McMaster 91794A112 #4-40 screw can squeeze the
    # two jaws around the adjuster thread.
    check("create_plane BlockTop", adapter.create_plane(
        CreatePlaneParameters(mode="offset", base_plane="Top Plane",
                              offset=BLOCK_HEIGHT)))
    name_last_feature(adapter, "BlockTop")
    slit = SketchDims()
    check("create_sketch slit", adapter.create_sketch("BlockTop"))
    define_centered_rectangle(
        adapter, SLIT_W / 2.0, BLOCK_Z / 2.0 + 1.0, "slit", dims=slit,
        name_width="SlitW", drive_width='"SlitW"',
        name_depth="SlitSpan", drive_depth=None,
    )
    ensure_fully_defined(adapter, "slit sketch")
    check("exit_sketch slit", adapter.exit_sketch())
    name_last_feature(adapter, "SlitProfile")
    drive_jobs += slit.apply(adapter, "SlitProfile")
    check("cut slit", adapter.create_cut_extrude(
        ExtrusionParameters(depth=SLIT_DEPTH)))  # default cut dir = down into the block
    name_last_feature(adapter, "TopSlit")
    blank_reference_geometry(adapter, (("BlockTop", "PLANE"),))
    slit_depth_dim = name_dimensions(adapter, "TopSlit", ["SlitDepth"])[0]
    drive_jobs.append((slit_depth_dim, '"SlitDepth"'))
    volume = volume_check(
        adapter, "top slit", volume - _slit_removed(), 0.02 * _slit_removed()
    )

    # Pinch screw cross-bore along X from +X face: #4-40 tap through both jaws
    # (material length BLOCK_X - SLIT_W), then normal #4 clearance through the
    # +X near jaw. When PINCH_Z == 0 (#2726), omit the z dim since _holes
    # cannot dimension zero distance and use a vertical relation to origin.
    pinch_cz = (
        (None, None)
        if abs(PINCH_Z) < 1e-12
        else ("PinchCz", '"PinchDepthCenter" - "BlockZ" / 2')
    )
    pinch_placement = [(pinch_cz, ("PinchZ", '"PinchBoreY"'))]
    pinch_cut = wizard_holes(
        adapter, PINCH_BORE_SPEC,
        [[BLOCK_X / 2.0, PINCH_BORE_Y, PINCH_Z]],
        (1.0, 0.0, 0.0),
        f"pinch tapped hole ({PINCH_BORE_SPEC.size})",
        name="PinchBore",
        placement_dims=pinch_placement,
    )
    drive_jobs += pinch_cut.placement_drive_jobs
    v_pinch = math.pi * (PINCH_BORE_DIA / 2.0) ** 2 * (BLOCK_X - SLIT_W)
    volume = volume_check(adapter, "pinch bore", volume - v_pinch, 0.05 * v_pinch)

    pinch_clearance = wizard_holes(
        adapter, PINCH_CLEARANCE_SPEC,
        [[BLOCK_X / 2.0, PINCH_BORE_Y, PINCH_Z]],
        (1.0, 0.0, 0.0),
        f"pinch near-jaw clearance ({PINCH_CLEARANCE_SPEC.size} normal)",
        name="PinchClearance",
        expect_dia_mm=PINCH_CLEARANCE_DIA,
        placement_dims=pinch_placement,
    )
    drive_jobs += pinch_clearance.placement_drive_jobs
    near_jaw = (BLOCK_X - SLIT_W) / 2.0
    v_clearance = math.pi * (
        (PINCH_CLEARANCE_DIA / 2.0) ** 2 - (PINCH_BORE_DIA / 2.0) ** 2
    ) * near_jaw
    volume = volume_check(
        adapter, "pinch clearance", volume - v_clearance, 0.08 * v_clearance
    )

    # Hold-down (user ruling 2026-09-29): one native #4-40 blind tap up into
    # the foot for the socket head cap screw rising from the swing platform's
    # underside counterbore, FOOT_TAP_OFFSET_X off the adjuster axis like the
    # platform's hole off the cone line.  The hole fixes the block's station,
    # so its two locations print .XXX (the reference dimensions below).
    if (FOOT_TAP_X, FOOT_TAP_Z) != (BLOCK_X / 2.0 + FOOT_TAP_OFFSET_X, BLOCK_Z / 2.0):
        raise AssertionError("the foot tap is modelled off the -X face and north face")
    foot_cut = wizard_holes(
        adapter, FOOT_BORE_SPEC,
        [[FOOT_TAP_OFFSET_X, 0.0, 0.0]],
        (0.0, -1.0, 0.0),
        f"foot hold-down tapped hole ({FOOT_BORE_SPEC.size} blind)",
        name="FootBore",
        # Unsigned: the point keeps its authored side of the adjuster axis.
        placement_dims=[(("FootTapCx", '"BlockX" / 2 - "FootTapX"'), (None, None))],
    )
    drive_jobs += foot_cut.placement_drive_jobs
    v_foot = blind_hole_volume_mm3(FOOT_BORE_DIA, FOOT_BORE_SPEC.depth_mm)
    volume = volume_check(adapter, "foot tap", volume - v_foot, 0.03 * v_foot)

    # Locating dowel (rule-23 retention, owner ruling 2026-11-07, MHA-DT-00
    # rubric sample, PR #2248): 1/16 hole cut up (+Y) from Top into the foot,
    # match-drilled through MHA-DT-20 at step end-play-set for bonded MHA-DT-VN-69.
    dowel = SketchDims()
    check("create_sketch dowel ream", adapter.create_sketch("Top"))
    define_circle(
        adapter,
        FOOT_TAP_OFFSET_X + DOWEL_FROM_TAP,
        0.0,
        DOWEL_HOLE_DIA / 2.0,
        "dowel ream",
        dims=dowel,
        names=("DowelCx", None, "DowelHoleDia"),
        drives=('"FootTapOffsetX" + "DowelFromTap"', None, '"DowelHoleDia"'),
    )
    ensure_fully_defined(adapter, "dowel ream sketch")
    check("exit_sketch dowel ream", adapter.exit_sketch())
    name_last_feature(adapter, "DowelProfile")
    drive_jobs += dowel.apply(adapter, "DowelProfile")
    check(
        "cut dowel ream",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=DOWEL_HOLE_DEPTH, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "DowelHole")
    dowel_depth_dim = name_dimensions(adapter, "DowelHole", ["DowelDepth"])[0]
    drive_jobs.append((dowel_depth_dim, '"DowelHoleDepth"'))
    v_dowel = math.pi * (DOWEL_HOLE_DIA / 2.0) ** 2 * DOWEL_HOLE_DEPTH
    volume = volume_check(adapter, "dowel ream", volume - v_dowel, 0.03 * v_dowel)

    # Named axes for view-independent assembly mates: adjuster (end screw),
    # pinch (pinch screw along X), and dowel (vertical, MHA-DT-VN-69).
    name_bore_axis(
        adapter, "Top Plane", ADJUSTER_AXIS_HEIGHT, "Right Plane", 0.0,
        "adjuster axis", drive_a='"AdjusterAxisHeight"', drive_jobs=drive_jobs,
    )
    name_bore_axis(
        adapter, "Top Plane", PINCH_BORE_Y, "Front Plane", PINCH_Z, "pinch axis",
        drive_a='"PinchBoreY"', drive_b='"PinchDepthCenter" - "BlockZ" / 2',
        drive_jobs=drive_jobs,
    )
    name_bore_axis(
        adapter, "Front Plane", 0.0, "Right Plane", FOOT_TAP_OFFSET_X + DOWEL_FROM_TAP,
        "dowel axis", drive_b='"FootTapOffsetX" + "DowelFromTap"', drive_jobs=drive_jobs,
    )
    name_last_feature(adapter, "dowel axis")

    # Apply the deferred drive equations after the model + reference axes exist,
    # then re-check: every equation evaluates to the value just built, so geometry
    # must not move.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(adapter, "driven block (equations neutral)", volume, 0.01 * v_cb)

    # Model-owned functional interfaces: points-only reference dimensions carry
    # every centre location that a machinist must set from a finished face.
    # r3 (Main, 2026-09-25): the axis locates from the -X face (the far jaw's;
    # PASSAGE_CENTER_DATUM), so the width's band falls on the pinch head's side.
    _author_reference_dimension(
        adapter,
        plane="Front",
        start=(DATUM_FACE_X, ADJUSTER_AXIS_HEIGHT),
        end=(0.0, ADJUSTER_AXIS_HEIGHT),
        orientation="horizontal",
        dimension_type="horizontal_distance",
        value_mm=BLOCK_X / 2.0,
        feature_name="PassageCenterReference",
        dimension_name="PassageCenter",
        drive_expression='"PassageCenter"',
    )
    # E11/W1: adjuster axis height from the foot.
    _author_reference_dimension(
        adapter,
        plane="Front",
        start=(-BLOCK_X / 2.0, 0.0),
        end=(-BLOCK_X / 2.0, ADJUSTER_AXIS_HEIGHT),
        orientation="vertical",
        dimension_type="vertical_distance",
        value_mm=ADJUSTER_AXIS_HEIGHT,
        feature_name="AxisHeightReference",
        dimension_name="AxisHeight",
        drive_expression='"AdjusterAxisHeight"',
    )
    _author_reference_dimension(
        adapter,
        plane="Right",
        start=(-BLOCK_Z / 2.0, PINCH_BORE_Y),
        end=(-PINCH_Z, PINCH_BORE_Y),
        orientation="horizontal",
        dimension_type="horizontal_distance",
        value_mm=PINCH_DEPTH_CENTER,
        feature_name="PinchDepthReference",
        dimension_name="PinchDepthCenter",
        drive_expression='"PinchDepthCenter"',
    )
    # Pinch height from the foot along the south-face edge (Right sketch +x is
    # south). Keeping both points on the edge avoids stray diagonals across the
    # view when unhidden (_drawing_hidden_sketches r21; machinist review cc7f631ab).
    _author_reference_dimension(
        adapter,
        plane="Right",
        start=(BLOCK_Z / 2.0, 0.0),
        end=(BLOCK_Z / 2.0, PINCH_BORE_Y),
        orientation="vertical",
        dimension_type="vertical_distance",
        value_mm=PINCH_BORE_Y,
        feature_name="PinchHeightReference",
        dimension_name="PinchHeight",
        drive_expression='"PinchBoreY"',
    )
    # The foot tap from the -X face (the PassageCenter datum) and from the
    # north face (the face the pivot screw's head gap is measured to).  The
    # Top plane reads the model's +Z (north) as sketch -y.
    _author_reference_dimension(
        adapter,
        plane="Top",
        start=(DATUM_FACE_X, 0.0),
        end=(FOOT_TAP_OFFSET_X, 0.0),
        orientation="horizontal",
        dimension_type="horizontal_distance",
        value_mm=FOOT_TAP_X,
        feature_name="FootTapXReference",
        dimension_name="FootTapX",
        drive_expression='"FootTapX"',
    )
    _author_reference_dimension(
        adapter,
        plane="Top",
        start=(FOOT_TAP_OFFSET_X, -BLOCK_Z / 2.0),
        end=(FOOT_TAP_OFFSET_X, 0.0),
        orientation="vertical",
        dimension_type="vertical_distance",
        value_mm=FOOT_TAP_Z,
        feature_name="FootTapZReference",
        dimension_name="FootTapZ",
        drive_expression='"FootTapZ"',
    )
    # Locating dowel station from the -X datum (rule-23 retention, owner ruling
    # 2026-11-07, MHA-DT-00 rubric sample, PR #2248; machinist review round 6 #9).
    # Prints as a reference with no band since the hole is match-drilled from MHA-DT-20.
    _author_reference_dimension(
        adapter,
        plane="Top",
        start=(DATUM_FACE_X, 0.0),
        end=(FOOT_TAP_OFFSET_X + DOWEL_FROM_TAP, 0.0),
        orientation="horizontal",
        dimension_type="horizontal_distance",
        value_mm=DOWEL_X,
        feature_name="DowelXReference",
        dimension_name="DowelX",
        drive_expression='"FootTapX" + "DowelFromTap"',
    )
    # The width may only come in from its nominal (the +X face's containment
    # over the plate's west edge, dt_cone_tip_block_spec.BLOCK_WIDTH_BAND).
    set_dimension_bilateral_tolerance(
        adapter,
        "BlockProfile",
        "Width",
        *deviations(BLOCK_WIDTH_BAND),
        places=BLOCK_WIDTH_PLACES,
        display_unit=UNIT,
    )
    # Model-owned places are applied only after the reference sketches exist.
    apply_drawing_precision(adapter, DRAWING_PRECISION)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, PANEL_BLACK)
    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    _blank_reference_sketches(adapter, REFERENCE_SKETCHES)
    apply_drawing_properties(adapter, PART_NAME)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Reproduction script: rocker arm (book ch. 14, pp. 26-29; 20 used).

Bright machined/oiled steel strap (owner ruling 2026-12-13, #4540 / PR #4549
Option A) that see-saws on its pivot shaft atop the tapered support castings,
with two photo-matched low #47 through reference holes flanking the pivot hub.
The FRONT PROFILE is two concentric arcs of DIFFERENT arc length (a tapered
curved strap), per the ch.30 back-view sketch:

  * Top edge  = concave-up arc, book R = 800 mm (= amplitude-bar length, the
    book's nonlinearity rationale), arc length 11.5" (292.1 mm).
  * Bottom edge = concentric arc, book R = 816 mm (top + 16 mm depth), arc
    length 10.5" (266.7 mm).
  * Because the two arcs subtend DIFFERENT angles on their radii, the end faces
    are NOT radial -- they slant inward, so the strap TAPERS toward each tip
    (the "square ends" of the sketch are approximate; a shorter lower edge below
    a longer upper edge is only possible with inward-tapering ends).
  * Each tip has a 0.22" (5.588 mm) face PERPENDICULAR to the top edge (a radial
    segment, the sketch's 90deg right-angle mark), cut into the front profile --
    not a 3D chamfer feature.
  * The model is that book outline with every edge at the middle of its print
    zone (owner ruling 2026-11-08, #2144 item 10.3): R799.746 / R815.746 about
    the same centre, the lands and tapers .010 into the material
    (ch_rocker_arm_spec._mid_zone_outline).

The perpendicular top-to-bottom DEPTH stays 16 mm (p.29 end-face callout); the
plate THICKNESS (Z) is the p.27 callout's 2.5 mm on the inch grid, .098.

Mid-pivot SEESAW, symmetric about the pivot. The 11.5" top span was measured
manually from the ch.30 back view (supersedes the p.29 broadside photo-scaled
4.5"/9" read and the indirect M6.3 "80 mm bar travel + 8 mm margin" = 88); the
10.5" bottom arc + 0.22" perpendicular tip face come from the same ch.30 sketch.
The connecting rod pins at +127.37 on the +X side, just inboard of the rod-side
tip and LOW in the strap (5.3 above the bottom edge, ch14 fan photo) -- solved
plumb above the cam lobe at the drive train's 1.5 deg lock, with the arm LEVEL (ch30
photos + GT rocker-corner triangulation + the ch14 end views' flat 0-crank tip
row; supersedes M6.3's "1 inch from the pivot", which was tied to the pre-ch30
arbor-47.5 layout). The amplitude bar rides the top edge either side of the
pivot (ch. 15: the bar "can slide completely off the rocker").

This supersedes the legacy `oscilating-arms` part (no surviving source). M2's
rod-at-tip reading is thus partially vindicated; its asymmetric 100/70 profile
stays refuted (the strap is a symmetric mid-pivot seesaw).

Dimensions: cad/DIMENSIONS.md "Chapter 14" - annotated thickness/depth, stated
curvature, ch.30 back-view arc lengths + perpendicular tip face (med).

Layout: pivot at the origin, arm along X (+X = connecting-rod side), arc center
816 mm above, extruded mid-plane in Z; holes cut through Z. The pivot hole
centre sits at local (0, 8) - assembly scripts must offset placements
accordingly.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_ch_rocker_arm.py
"""

from __future__ import annotations

import math
import sys

from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _document_units import apply_package_model_units
from _hole_spec import blind_cut_dia_mm
from _holes import SharedCoordinate, wizard_holes
from _part_properties import part_drawing_unit
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_dimension_insert import add_angular_reference_dimension
from _drawing_prefix import set_dimension_prefix
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import set_dimension_basic_tolerance, set_dimension_symmetric_tolerance
from _fit_deviations import deviations
from _part_pmi import author_part_pmi
from _saved_part_guard import require_saved_drawing_properties
from ch_rocker_arm_notes import DRAWING_NOTES, ISOMETRIC_VIEW_NOTE, RIGHT_VIEW_NOTE
from ch_rocker_arm_notes import HUB_ROOT_PREFIX, HUB_ROOT_R_BAND, HUB_ROOT_R_TOL_TYPE
from ch_rocker_arm_notes import DRAWING_DIMENSIONS, DRAWING_PRECISION, REF_HOLE_Y_PREFIX
from ch_rocker_arm_notes import TOP_EDGE_CHAMFER
from _rocker_interface import (
    ARM_DEPTH,
    CENTER_Y,
    CURVE_RADIUS,
    PIVOT_MID_Y,
    R_BOTTOM,
    ROD_HOLE_X,
    ROD_HOLE_Y,
)
from ch_rocker_arm_spec import (
    ARM_THICKNESS as SPEC_ARM_THICKNESS,
    ARM_THICKNESS_BAND,
    HUB_DIA,
    HUB_LENGTH,
    HUB_LENGTH_BAND,
    HUB_ROOT_RADIUS_MAX,
    PIVOT_HOLE_DIA,
    REF_HOLE_BELOW_PIVOT,
    REF_HOLE_SPEC,
    REF_HOLE_X,
    REF_HOLE_Y,
    ROD_HOLE_SPEC,
    BOT_ARC_LEN,
    TIP_FACE,
    TOP_ARC_LEN,
    SURFACE_FINISHES,
    TOP_EDGE_ABOVE_PIVOT,
    UNIT,
)

PART_NAME = "ch-rocker-arm"
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring
# Profile and tip-land nominals governed by the two arc-system surface-profile
# frames are authored BASIC on the source part so SLDDRW reopen retains their
# frames without mutating the part in memory (#4558).
BASIC_DIMENSIONS: tuple[tuple[str, str], ...] = (
    ("StrapProfile", "TopRadius"),
    ("StrapProfile", "BottomRadius"),
    ("StrapProfile", "RodTipLen"),
    ("StrapProfile", "TipLandAngle"),
    ("TopEdgeReference", "TopAbovePivot"),
    ("BottomEdgeReference", "BottomBelowPivot"),
)

ARM_THICKNESS = 2.4892  # .098; ch14: p.27 photo callout 2.5 mm (plate thickness, Z)
# The hub is shorter than the station pitch (#3114): the arms float on the
# pivot shaft, each located by its own connecting rod (ch_rocker_arm_spec).
HUB_PROUD = (HUB_LENGTH - ARM_THICKNESS) / 2.0  # 2.286, .090 each face
if ARM_THICKNESS != SPEC_ARM_THICKNESS:
    raise AssertionError("ch_rocker_arm_spec.ARM_THICKNESS drifted from the build")
# The lower arc's midpoint below the pivot axis: ArmDepth under the top edge.
BOTTOM_EDGE_BELOW_PIVOT = ARM_DEPTH - TOP_EDGE_ABOVE_PIVOT  # 7.746, .305
# The rod-pin native drill identity is part-owned by ch_rocker_arm_spec.
# The interface's rod-pin position follows the bottom-arc end (132.76): solved
# so the pin sat DIRECTLY ABOVE the cam lobe at the drive train's lock
# (machine X is DRUM_X + ECC*sin(1.5 deg); the lobe has since been cut on
# the tooth space so it stands up, and the rod leans 0.082 deg instead, #749)
# with the pivot at the seesaw mid-span (+72.9) and the arm
# LEVEL -- the ch30 photos show every connecting rod hanging PLUMB from the arm
# tip onto its cam, the ch14 end views show the 0-crank tip row dead level, and
# the GT rocker-corner triangulation puts the rod-side arm end at machine x -60
# (bottom-arc end predicts -59.9 at the level pose). Supersedes 127.49, the
# same plumb solve at the pre-ROM-fit lobe-down phase (ring x 54.78), and
# M6.3's 25.4 ("1 inch from the pivot", pre-ch30 arbor-47.5 layout).
# ROD_HOLE_ABOVE_BOTTOM preserves the old 15.302534 world/local Y
# after the X re-anchor moves along the curved bottom edge. This keeps the
# unchanged-length rod plumb and the neutral arm level.
THROUGH_CUT_DEPTH = 20.0  # mid-plane total; > thickness

# Arc centre sits CENTER_Y above the frame origin (the book bottom edge): the
# bottom edge is the mid-zone R815.746 arc, the top edge the concentric
# R799.746 arc through (0, 16.254).
R_TOP = CURVE_RADIUS
if abs(CENTER_Y - PIVOT_MID_Y - R_TOP - TOP_EDGE_ABOVE_PIVOT) > 1e-9:
    raise AssertionError("the CenterY equation must rebuild the modelled centre")

# Half-angle each arc subtends (arc_len / 2 / radius); the two differ, which is
# what tapers the ends. Endpoint coords: on the circle centred at (0, CENTER_Y).
_ALPHA_TOP = (TOP_ARC_LEN / 2.0) / R_TOP
_ALPHA_BOT = (BOT_ARC_LEN / 2.0) / R_BOTTOM
TOP_END_X = R_TOP * math.sin(_ALPHA_TOP)
TOP_END_Y = CENTER_Y - R_TOP * math.cos(_ALPHA_TOP)
BOT_END_X = R_BOTTOM * math.sin(_ALPHA_BOT)
BOT_END_Y = CENTER_Y - R_BOTTOM * math.cos(_ALPHA_BOT)

# Each tip has a short face PERPENDICULAR to the top edge (the sketch's 90deg
# right-angle mark): a radial segment (perpendicular to the arc = along the
# radius) of length TIP_FACE, running from the top-arc endpoint outward (away
# from the centre) to where the tapered end face begins. Outward radial unit at
# the +X top endpoint = (endpoint - centre)/R_TOP.
_RAD_X = TOP_END_X / R_TOP  # = sin(alpha_top)
_RAD_Y = (TOP_END_Y - CENTER_Y) / R_TOP  # = -cos(alpha_top)
ROD_TIP_X = TOP_END_X + TIP_FACE * _RAD_X
ROD_TIP_Y = TOP_END_Y + TIP_FACE * _RAD_Y


def _as_construction(adapter, entity_id: str) -> None:
    """Flag a registered sketch line as construction geometry.

    ``ConstructionGeometry`` is declared on the base ISketchSegment, not the
    derived ISketchLine the entity registry binds -- rebind before the set
    (build_dt_crank_arm's helper).
    """
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _tip_land_angle_reference(adapter, rod_tip_line: str, dims: SketchDims) -> None:
    """Measure the real +X radial land from vertical in StrapProfile.

    The land is already constrained through the common arc centre. Only a
    construction ray is added: its root follows the land's top endpoint,
    while vertical plus a length dimension fully define its free endpoint.
    The angular dimension is driven, so neither the solid outline nor the
    existing profile dimensions acquire another driving constraint.
    """
    set_sketch_direct_db(adapter, True)
    vertical = check(
        "tip land vertical reference",
        adapter.add_line(
            TOP_END_X, TOP_END_Y, TOP_END_X, TOP_END_Y - TIP_FACE
        ),
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, vertical)
    check(
        "tip land vertical reference root",
        adapter.add_sketch_constraint(
            f"{vertical}.start", f"{rod_tip_line}.start", "coincident"
        ),
    )
    check(
        "tip land vertical reference direction",
        adapter.add_sketch_constraint(vertical, None, "vertical"),
    )
    dimension_between(
        adapter,
        f"{vertical}.start",
        f"{vertical}.end",
        "vertical_distance",
        TIP_FACE,
        "tip land vertical reference length",
    )
    dims.record("TipLandVerticalLength", '"TipFaceLen"')
    # Place text in the acute downward wedge; AddSpecificDimension measures
    # the selected real land and reference ray, never a numeric text override.
    add_angular_reference_dimension(
        adapter,
        vertical,
        rod_tip_line,
        (
            TOP_END_X + 2.0 * TIP_FACE * math.sin(_ALPHA_TOP / 2.0),
            TOP_END_Y - 2.0 * TIP_FACE * math.cos(_ALPHA_TOP / 2.0),
        ),
        "tip land from vertical",
        expected_degrees=math.degrees(_ALPHA_TOP),
    )
    dims.record("TipLandAngle")


# The hub-to-strap root fillet (Opus #1020 r2 C2): one full circle on each
# strap face, a concave corner of section (1 - pi/4) R^2 whose centroid sits
# R (10 - 3 pi) / (12 - 3 pi) out from the hub wall (Pappus).
_HUB_ROOT_SECTION = (1.0 - math.pi / 4.0) * HUB_ROOT_RADIUS_MAX**2
_HUB_ROOT_CENTROID_R = HUB_DIA / 2.0 + HUB_ROOT_RADIUS_MAX * (10.0 - 3.0 * math.pi) / (
    12.0 - 3.0 * math.pi
)
V_HUB_ROOT = 2.0 * 2.0 * math.pi * _HUB_ROOT_CENTROID_R * _HUB_ROOT_SECTION
# Both top-arc chamfers: each a c x c / 2 triangle swept along the top arc,
# its centroid c / 3 outside R_TOP (the material lies outside the top arc).
V_TOP_EDGE_CHAMFER = (
    2.0 * TOP_EDGE_CHAMFER**2 / 2.0 * 2.0 * _ALPHA_TOP * (R_TOP + TOP_EDGE_CHAMFER / 3.0)
)


def _hub_root_radius_max_limit(adapter) -> None:
    """HubRootRadius as the single limit "R.008 MAX" carrying the band's
    deviations (build_ch_pivot_bracket._corner_radius_max_limit's recipe)."""
    lower, upper = deviations(HUB_ROOT_R_BAND)
    _, dimension = _named_dimension(adapter, "HubRoot", "HubRootRadius")
    label = "HubRootRadius@HubRoot"
    value = float(dimension.SystemValue)
    if not math.isclose(value, HUB_ROOT_RADIUS_MAX / 1000.0, abs_tol=1e-9):
        raise RuntimeError(
            f"{label}: nominal {value * 1000.0:.7f} is not the band's max {HUB_ROOT_RADIUS_MAX}"
        )
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = HUB_ROOT_R_TOL_TYPE
    if not tolerance.SetValues(lower / 1000.0, upper / 1000.0):
        raise RuntimeError(f"{label}: SetValues rejected {lower:+g}/{upper:+g} mm")
    if (
        int(tolerance.Type) != HUB_ROOT_R_TOL_TYPE
        or not math.isclose(
            float(tolerance.GetMinValue()), lower / 1000.0, abs_tol=1e-12
        )
        or not math.isclose(
            float(tolerance.GetMaxValue()), upper / 1000.0, abs_tol=1e-12
        )
    ):
        raise RuntimeError(f"{label}: MAX-limit tolerance readback changed")


def _strap_area() -> float:
    """Cross-section area of the tapered strap (two arcs + two perpendicular tip
    faces + two tapered end faces) by shoelace over a densely-sampled boundary --
    exact enough for the volume gate, and correct for the non-annular shape the
    differing arc lengths + tip faces produce.

    Boundary order: bottom arc rod->tail, tail end face (up to tail_tip), tail
    tip face (the transition into the top arc's first point = tail_t), top arc
    tail->rod, rod tip face (rod_t -> rod_tip), then the wrap rod_tip -> rod_b is
    the rod end face."""
    n = 200
    pts: list[tuple[float, float]] = []
    for i in range(n + 1):  # bottom arc, rod (+alpha) -> tail (-alpha)
        a = _ALPHA_BOT - 2.0 * _ALPHA_BOT * i / n
        pts.append((R_BOTTOM * math.sin(a), CENTER_Y - R_BOTTOM * math.cos(a)))
    pts.append((-ROD_TIP_X, ROD_TIP_Y))  # tail end face: tail_b -> tail_tip
    for i in range(n + 1):  # top arc, tail (-alpha) -> rod (+alpha)
        a = -_ALPHA_TOP + 2.0 * _ALPHA_TOP * i / n
        pts.append((R_TOP * math.sin(a), CENTER_Y - R_TOP * math.cos(a)))
    pts.append((ROD_TIP_X, ROD_TIP_Y))  # rod tip face: rod_t -> rod_tip
    area = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs: named globals in the equation manager that drive every
    # sketch dimension below. A GUI fine-tune edits THESE (Tools > Equations) --
    # e.g. TopEndX or CurveRadius -- never an auto "D3@Sketch1". The mm suffix is
    # load-bearing: this is an INCH document and the equation manager evaluates
    # BARE numbers in document units, so an unsuffixed "800" would read as 800
    # inches and blow the part up 25.4x. The derived globals RTop/RBottom/CenterY
    # (concentric arc radii + shared centre height) are equations of the
    # primitives, so the two arcs stay concentric and ArmDepth-apart.
    #
    # TopEndX/BottomEndX are each arc's endpoint x = R*sin(arclen / 2 / R),
    # computed HERE in Python (not as an SW equation): the tip x IS the editable
    # knob. Trig lives in the equation manager unreliably -- a live
    # sin("arclen"/2/"R") re-evaluates on rebuild to a geometry-breaking value
    # (radians-vs-degrees + length/length dimensionality), so the arc length is a
    # Python constant (TOP_ARC_LEN / BOT_ARC_LEN, = 11.5" / 10.5") folded into the
    # tip x here. To re-cut to a different arc length, edit those constants.
    set_global(adapter, "CurveRadius", f"{CURVE_RADIUS}mm")
    set_global(adapter, "ArmDepth", f"{ARM_DEPTH}mm")
    set_global(adapter, "ArmThickness", f"{ARM_THICKNESS}mm")
    set_global(adapter, "TipFaceLen", f"{TIP_FACE}mm")
    set_global(adapter, "PivotHoleDia", f"{PIVOT_HOLE_DIA}mm")
    set_global(adapter, "HubDia", f"{HUB_DIA}mm")
    set_global(adapter, "HubLength", f"{HUB_LENGTH}mm")
    set_global(adapter, "HubRootR", f"{HUB_ROOT_RADIUS_MAX}mm")
    set_global(adapter, "TopEdgeChamfer", f"{TOP_EDGE_CHAMFER}mm")
    set_global(adapter, "RodHoleX", f"{ROD_HOLE_X}mm")
    set_global(adapter, "RefHoleX", f"{REF_HOLE_X}mm")
    set_global(adapter, "RefHoleY", f"{REF_HOLE_Y}mm")
    # (The old RodHoleDia/RodHoleX knobs are gone: the rod pin hole is now a native
    # Hole Wizard #47 feature whose diameter comes from the drill standard; its
    # location rides the ROD_HOLE_X/ROD_HOLE_Y module constants that the channel
    # assembly imports.)
    set_global(adapter, "ThroughCutDepth", f"{THROUGH_CUT_DEPTH}mm")
    # The top edge's height over the pivot axis is the print's controlled
    # value (ch_rocker_arm_spec.TOP_EDGE_BAND), so the arcs' shared centre is
    # derived from it: the pivot (ArmDepth / 2), up to the top edge, up RTop.
    set_global(adapter, "TopAbovePivot", f"{TOP_EDGE_ABOVE_PIVOT}mm")
    set_global(adapter, "RTop", '"CurveRadius"')
    set_global(adapter, "RBottom", '"CurveRadius" + "ArmDepth"')
    set_global(
        adapter, "CenterY", '"ArmDepth" / 2 + "TopAbovePivot" + "CurveRadius"'
    )
    set_global(adapter, "TopEndX", f"{TOP_END_X}mm")
    set_global(adapter, "BottomEndX", f"{BOT_END_X}mm")

    # Each sketch DECLARES its dim names + drive equations as it records them; the
    # drive equations are collected here and applied in one deferred batch at the
    # end (every equation target must resolve against the finished model).
    drive_jobs: list[tuple[str, str]] = []

    tail_b = (-BOT_END_X, BOT_END_Y)
    rod_b = (BOT_END_X, BOT_END_Y)
    tail_t = (-TOP_END_X, TOP_END_Y)
    rod_t = (TOP_END_X, TOP_END_Y)
    rod_tip = (ROD_TIP_X, ROD_TIP_Y)
    tail_tip = (-ROD_TIP_X, ROD_TIP_Y)

    strap = SketchDims()
    check("create_sketch strap", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    entities = [
        check(
            "strap bottom arc",
            adapter.add_arc(0.0, CENTER_Y, *tail_b, *rod_b),
        ),
        check(
            "strap top arc",
            adapter.add_arc(0.0, CENTER_Y, *tail_t, *rod_t),
        ),
        # Rod tip: a short radial face (rod_t -> rod_tip) square to the top edge,
        # then the tapered end face down to the bottom arc (rod_tip -> rod_b).
        check("strap rod tip", adapter.add_line(*rod_t, *rod_tip)),
        check("strap rod end", adapter.add_line(*rod_tip, *rod_b)),
        check("strap tail tip", adapter.add_line(*tail_t, *tail_tip)),
        check("strap tail end", adapter.add_line(*tail_tip, *tail_b)),
    ]
    set_sketch_direct_db(adapter, False)
    bottom_arc, top_arc, rod_tip_line, _rod_end, tail_tip_line, _tail_end = entities
    # Two concentric arcs (top RTop, bottom RBottom), each tip a short face square to
    # the top edge, then a tapered end face down to the bottom arc. The top arc
    # (11.5" arc-len) and bottom arc (10.5") subtend DIFFERENT angles on their
    # radii, so the end faces slant inward (the profile tapers). The tip faces are
    # PERPENDICULAR to the top edge: each is made radial by a coincident relation
    # pinning the top arc's CENTRE onto the tip line (a line through the centre is
    # along the radius = normal to the arc), then a linear length dim = TipFaceLen.
    # Dim EMISSION ORDER (record each as its display dim is created): the centre's
    # vertical_distance (x on-axis, so anchor_point_to_origin emits ONE dim =
    # CenterY), bottom radius, top radius, bottom-tail x, bottom-rod x, top-tail x,
    # top-rod x, rod-tip length, tail-tip length -- NINE outline display dims.
    # The vertical construction ray and its driven angle follow those dims.
    # The ``coincident`` concentric + the two radial relations are not dims.
    anchor_point_to_origin(
        adapter, f"{bottom_arc}.center", 0.0, CENTER_Y, "arc centre"
    )
    # CenterY is at +y, so the unsigned vertical_distance drives positive.
    strap.record("CenterY", '"CenterY"')
    check(
        "concentric arcs",
        adapter.add_sketch_constraint(
            f"{top_arc}.center", f"{bottom_arc}.center", "coincident"
        ),
    )
    check(
        "bottom radius",
        adapter.add_sketch_dimension(bottom_arc, None, "radial", R_BOTTOM),
    )
    strap.record("BottomRadius", '"RBottom"')
    check(
        "top radius",
        adapter.add_sketch_dimension(top_arc, None, "radial", R_TOP),
    )
    strap.record("TopRadius", '"RTop"')
    # Endpoint x dims: horizontal_distance shows the MAGNITUDE, so each drives
    # POSITIVE against its arc's endpoint global (both tips share one magnitude ->
    # symmetric seesaw).
    check(
        "bottom tail x",
        adapter.add_sketch_dimension(
            f"{bottom_arc}.start", "origin", "horizontal_distance", BOT_END_X
        ),
    )
    strap.record("BottomTailX", '"BottomEndX"')
    check(
        "bottom rod x",
        adapter.add_sketch_dimension(
            f"{bottom_arc}.end", "origin", "horizontal_distance", BOT_END_X
        ),
    )
    strap.record("BottomRodX", '"BottomEndX"')
    check(
        "top tail x",
        adapter.add_sketch_dimension(
            f"{top_arc}.start", "origin", "horizontal_distance", TOP_END_X
        ),
    )
    strap.record("TopTailX", '"TopEndX"')
    check(
        "top rod x",
        adapter.add_sketch_dimension(
            f"{top_arc}.end", "origin", "horizontal_distance", TOP_END_X
        ),
    )
    strap.record("TopRodX", '"TopEndX"')
    # Tip faces square to the top edge: pin the top arc's centre onto each tip
    # line (=> the line is radial => perpendicular to the arc), then a length dim.
    check(
        "rod tip radial",
        adapter.add_sketch_constraint(
            f"{top_arc}.center", rod_tip_line, "coincident"
        ),
    )
    check(
        "rod tip length",
        adapter.add_sketch_dimension(rod_tip_line, None, "linear", TIP_FACE),
    )
    strap.record("RodTipLen", '"TipFaceLen"')
    check(
        "tail tip radial",
        adapter.add_sketch_constraint(
            f"{top_arc}.center", tail_tip_line, "coincident"
        ),
    )
    check(
        "tail tip length",
        adapter.add_sketch_dimension(tail_tip_line, None, "linear", TIP_FACE),
    )
    strap.record("TailTipLen", '"TipFaceLen"')
    _tip_land_angle_reference(adapter, rod_tip_line, strap)
    ensure_fully_defined(adapter, "strap sketch")
    check("exit_sketch strap", adapter.exit_sketch())
    name_last_feature(adapter, "StrapProfile")
    drive_jobs += strap.apply(adapter, "StrapProfile")
    check(
        "extrude strap",
        adapter.create_extrusion(
            ExtrusionParameters(depth=ARM_THICKNESS, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Strap")
    # The strap thickness prints natively at three places (ARM_THICKNESS_BAND,
    # Main ruling 2026-10 option b): each inter-arm gap holds one tine of each
    # neighbouring rod fork. Named so the drawing selects it by name.
    strap_thickness_dim = name_dimensions(adapter, "Strap", ["StrapThickness"])
    drive_jobs.append((strap_thickness_dim[0], '"ArmThickness"'))
    v_strap = _strap_area() * ARM_THICKNESS
    volume_check(adapter, "strap", v_strap, 0.01 * v_strap)

    # Integral pivot hub (2026-09-02, ch14 p.28): a Ø.400 boss coaxial with the
    # pivot bore, HUB_LENGTH long mid-plane, so it stands HUB_PROUD of each
    # strap face. It is shorter than the station pitch (#3114): its end faces
    # only bound how close the floating neighbour arms can come. The
    # circle (r 5 about (0, ArmDepth/2)) lies inside the 16-deep strap, so the
    # boss only ADDS the two proud discs. Cut BEFORE the pivot hole so the bore
    # runs through hub + strap.
    hub = SketchDims()
    check("create_sketch hub", adapter.create_sketch("Front"))
    define_circle(
        adapter, 0.0, PIVOT_MID_Y, HUB_DIA / 2.0, "hub",
        dims=hub,
        names=("HubX", "HubZ", "HubDia"),
        drives=(None, '"ArmDepth" / 2', '"HubDia"'),
    )
    ensure_fully_defined(adapter, "hub sketch")
    check("exit_sketch hub", adapter.exit_sketch())
    name_last_feature(adapter, "HubProfile")
    drive_jobs += hub.apply(adapter, "HubProfile")
    check(
        "extrude hub",
        adapter.create_extrusion(
            ExtrusionParameters(depth=HUB_LENGTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Hub")
    hub_length_dim = name_dimensions(adapter, "Hub", ["HubLength"])
    drive_jobs.append((hub_length_dim[0], '"HubLength"'))
    v_hub = math.pi * (HUB_DIA / 2.0) ** 2 * (HUB_LENGTH - ARM_THICKNESS)
    v_hub_measured = volume_check(
        adapter, "strap + hub", v_strap + v_hub, 0.01 * v_strap
    )

    # Hub-to-strap root (Opus #1020 r2 C2, drawing-guidelines rule 16): the
    # circle where the hub meets each strap face, filleted AT the largest
    # radius the MHA-CH-01 foot cheeks clear (test_rocker_bank_layout), the
    # radius the print gives as a single MAX limit.
    check(
        "fillet hub roots",
        adapter.add_fillet(
            HUB_ROOT_RADIUS_MAX,
            [
                [HUB_DIA / 2.0, PIVOT_MID_Y, ARM_THICKNESS / 2.0],
                [HUB_DIA / 2.0, PIVOT_MID_Y, -ARM_THICKNESS / 2.0],
            ],
            propagate=False,
        ),
    )
    name_last_feature(adapter, "HubRoot")
    hub_root_dim = name_dimensions(adapter, "HubRoot", ["HubRootRadius"])
    drive_jobs.append((hub_root_dim[0], '"HubRootR"'))
    v_hub += V_HUB_ROOT
    volume_check(
        adapter, "hub root fillets", v_hub_measured + V_HUB_ROOT, 0.1 * V_HUB_ROOT
    )

    # Pivot pin hole on the axis (x 0), mid-depth. On-axis centre: define_circle
    # records only the centre-Z dim (the X is a relation) + the diameter -- TWO
    # dims, so the "X" name/drive slot is ignored. The centre sits at
    # PIVOT_MID_Y = ArmDepth/2 (positive), so its unsigned dim drives positive.
    pivot = SketchDims()
    check("create_sketch pivot hole", adapter.create_sketch("Front"))
    define_circle(
        adapter, 0.0, PIVOT_MID_Y, PIVOT_HOLE_DIA / 2.0, "pivot hole",
        dims=pivot,
        names=("PivotX", "PivotZ", "PivotDia"),
        drives=(None, '"ArmDepth" / 2', '"PivotHoleDia"'),
    )
    ensure_fully_defined(adapter, "pivot hole sketch")
    check("exit_sketch pivot hole", adapter.exit_sketch())
    name_last_feature(adapter, "PivotHoleProfile")
    drive_jobs += pivot.apply(adapter, "PivotHoleProfile")
    check(
        "cut pivot hole",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=THROUGH_CUT_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "PivotHole")
    # Named axis through the pivot bore (Axis1): assembly mates select it by
    # NAME (Right ∩ Top+8), view-independent -- an internal bore wall never
    # selects by screen-projected point. See _bore_axis.name_bore_axis.
    name_bore_axis(
        adapter, "Right Plane", 0.0, "Top Plane", PIVOT_MID_Y, "pivot bore"
    )

    # REFERENCE sketch (drawing-simplicity-policy.md `How the repository implements the guidelines`, Codex #936 PRRT_kwDOPHDy386mV3AO): the
    # sheet prints the top edge's height over the pivot axis with a bilateral
    # band, yet no strap dimension carries it (the arcs are placed by their
    # shared centre). A construction line on the mirror axis, from the pivot
    # centre to the top edge: its foot's height is the pivot's (ArmDepth / 2),
    # and its length IS the printed value, the global CenterY is derived from.
    # Direct-to-DB keeps inference from adding relations the explicit ones
    # below would over-define.
    top_ref = SketchDims()
    check("create_sketch top edge reference", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    top_line = check(
        "top edge reference line",
        adapter.add_line(
            0.0, PIVOT_MID_Y, 0.0, PIVOT_MID_Y + TOP_EDGE_ABOVE_PIVOT
        ),
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, top_line)
    check(
        "top edge reference vertical",
        adapter.add_sketch_constraint(top_line, None, "vertical"),
    )
    # Dimensions in creation order; SketchDims renames them by that order.
    anchor_point_to_origin(
        adapter, f"{top_line}.start", 0.0, PIVOT_MID_Y, "top edge reference foot"
    )
    top_ref.record("PivotY", '"ArmDepth" / 2')
    dimension_between(
        adapter,
        f"{top_line}.start",
        f"{top_line}.end",
        "vertical_distance",
        TOP_EDGE_ABOVE_PIVOT,
        "top edge above the pivot",
    )
    top_ref.record("TopAbovePivot", '"TopAbovePivot"')
    ensure_fully_defined(adapter, "top edge reference sketch")
    check("exit_sketch top edge reference", adapter.exit_sketch())
    name_last_feature(adapter, "TopEdgeReference")
    drive_jobs += top_ref.apply(adapter, "TopEdgeReference")

    # REFERENCE sketch for the lower arc, the top one's mirror: the sheet
    # locates the lower arc by its own BASIC from A down the mirror axis
    # (drawing-guidelines rule 26: a location is a dimension, not words), no
    # "concentric" prose. A construction line from the pivot centre down to
    # the lower arc's midpoint, .254 above the frame origin.
    bottom_ref = SketchDims()
    check("create_sketch bottom edge reference", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    bottom_line = check(
        "bottom edge reference line",
        adapter.add_line(0.0, PIVOT_MID_Y, 0.0, PIVOT_MID_Y - BOTTOM_EDGE_BELOW_PIVOT),
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, bottom_line)
    check(
        "bottom edge reference vertical",
        adapter.add_sketch_constraint(bottom_line, None, "vertical"),
    )
    anchor_point_to_origin(
        adapter, f"{bottom_line}.start", 0.0, PIVOT_MID_Y, "bottom edge reference foot"
    )
    bottom_ref.record("PivotY", '"ArmDepth" / 2')
    dimension_between(
        adapter,
        f"{bottom_line}.start",
        f"{bottom_line}.end",
        "vertical_distance",
        BOTTOM_EDGE_BELOW_PIVOT,
        "bottom edge below the pivot",
    )
    # The lower arc's midpoint sits ArmDepth below the top edge.
    bottom_ref.record("BottomBelowPivot", '"ArmDepth" - "TopAbovePivot"')
    ensure_fully_defined(adapter, "bottom edge reference sketch")
    check("exit_sketch bottom edge reference", adapter.exit_sketch())
    name_last_feature(adapter, "BottomEdgeReference")
    drive_jobs += bottom_ref.apply(adapter, "BottomEdgeReference")

    # REFERENCE sketch for the two photo-matched low #47 reference holes
    # (owner ruling 2026-12-13, #4540 / PR #4549 Option A): carries the three
    # routine two-place (.XX +/-.01) coordinates from the pivot bore axis
    # (1.00 left, 1.00 right, 2X .11 below A) as part-owned marked dimensions
    # so the drawing imports them at authored 2-decimal precision without any
    # render-time precision override.
    ref_hole_ref = SketchDims()
    check("create_sketch ref hole reference", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    pivot_drop = check(
        "ref hole reference vertical drop",
        adapter.add_line(0.0, PIVOT_MID_Y, 0.0, REF_HOLE_Y),
    )
    left_arm = check(
        "ref hole reference left arm",
        adapter.add_line(0.0, REF_HOLE_Y, -REF_HOLE_X, REF_HOLE_Y),
    )
    right_arm = check(
        "ref hole reference right arm",
        adapter.add_line(0.0, REF_HOLE_Y, REF_HOLE_X, REF_HOLE_Y),
    )
    set_sketch_direct_db(adapter, False)
    for seg in (pivot_drop, left_arm, right_arm):
        _as_construction(adapter, seg)
    check(
        "ref hole reference drop vertical",
        adapter.add_sketch_constraint(pivot_drop, None, "vertical"),
    )
    check(
        "ref hole reference left horizontal",
        adapter.add_sketch_constraint(left_arm, None, "horizontal"),
    )
    check(
        "ref hole reference right horizontal",
        adapter.add_sketch_constraint(right_arm, None, "horizontal"),
    )
    check(
        "ref hole reference left root",
        adapter.add_sketch_constraint(
            f"{left_arm}.start", f"{pivot_drop}.end", "coincident"
        ),
    )
    check(
        "ref hole reference right root",
        adapter.add_sketch_constraint(
            f"{right_arm}.start", f"{pivot_drop}.end", "coincident"
        ),
    )
    anchor_point_to_origin(
        adapter, f"{pivot_drop}.start", 0.0, PIVOT_MID_Y, "ref hole reference pivot"
    )
    ref_hole_ref.record("PivotY", '"ArmDepth" / 2')
    dimension_between(
        adapter,
        f"{pivot_drop}.start",
        f"{pivot_drop}.end",
        "vertical_distance",
        REF_HOLE_BELOW_PIVOT,
        "ref holes below pivot",
    )
    ref_hole_ref.record("RefHoleBelowPivot", '"ArmDepth" / 2 - "RefHoleY"')
    dimension_between(
        adapter,
        f"{left_arm}.start",
        f"{left_arm}.end",
        "horizontal_distance",
        REF_HOLE_X,
        "left ref hole x",
    )
    ref_hole_ref.record("RefHoleLeftX", '"RefHoleX"')
    dimension_between(
        adapter,
        f"{right_arm}.start",
        f"{right_arm}.end",
        "horizontal_distance",
        REF_HOLE_X,
        "right ref hole x",
    )
    ref_hole_ref.record("RefHoleRightX", '"RefHoleX"')
    ensure_fully_defined(adapter, "ref hole reference sketch")
    check("exit_sketch ref hole reference", adapter.exit_sketch())
    name_last_feature(adapter, "RefHoleReference")
    drive_jobs += ref_hole_ref.apply(adapter, "RefHoleReference")

    # Connecting-rod pin hole near the rod-side tip, low in the strap.
    rod_cut = wizard_holes(
        adapter,
        ROD_HOLE_SPEC,
        [[ROD_HOLE_X, ROD_HOLE_Y, ARM_THICKNESS / 2.0]],
        (0.0, 0.0, 1.0),
        f"rod pin hole ({ROD_HOLE_SPEC.size})",
        name="RodHole",
        expect_dia_mm=blind_cut_dia_mm(ROD_HOLE_SPEC),
        placement_dims=[(("RodPinX", '"RodHoleX"'), (None, None))],
    )
    drive_jobs += rod_cut.placement_drive_jobs
    # Two photo-matched low through reference holes flanking the pivot hub
    # (owner ruling 2026-12-13, #4540 / PR #4549 Option A): same #47 drill as
    # RodHole, one 2-point Hole Wizard feature so the drawing prints a native
    # 2X Ø.0785 THRU ALL callout.
    ref_cut = wizard_holes(
        adapter,
        REF_HOLE_SPEC,
        [
            [-REF_HOLE_X, REF_HOLE_Y, ARM_THICKNESS / 2.0],
            [REF_HOLE_X, REF_HOLE_Y, ARM_THICKNESS / 2.0],
        ],
        (0.0, 0.0, 1.0),
        f"reference holes ({REF_HOLE_SPEC.size})",
        name="RefHoles",
        expect_dia_mm=blind_cut_dia_mm(REF_HOLE_SPEC),
        placement_dims=[
            (("RefHoleLeftCutX", '"RefHoleX"'), ("RefHoleCutY", '"RefHoleY"')),
            (("RefHoleRightCutX", '"RefHoleX"'), SharedCoordinate(0)),
        ],
    )
    drive_jobs += ref_cut.placement_drive_jobs
    # Named axis through the rod-pin bore (Axis2 = (Right+ROD_HOLE_X) ∩ (Top+hole_y)).
    name_bore_axis(
        adapter,
        "Right Plane",
        ROD_HOLE_X,
        "Top Plane",
        ROD_HOLE_Y,
        "rod bore",
        drive_a='"RodHoleX"',
        drive_jobs=drive_jobs,
    )
    # Named axis on the top-edge arc CENTRE (Axis3 = Right ∩ Top+816, a
    # free-space datum 808 above the pivot bore, along Z like the bores). The
    # channel assembly holds the amplitude bar's foot axis at its as-solved
    # radius from this line (the J5 foot-on-arc coupling), so swinging the
    # rocker drives the bar + channel lever. Tied to "CenterY" so a GUI edit
    # of the arc radius/depth moves the coupling with it.
    name_bore_axis(
        adapter, "Right Plane", 0.0, "Top Plane", CENTER_Y, "arc centre",
        drive_b='"CenterY"', drive_jobs=drive_jobs,
    )

    # The pivot bore runs the full hub length; the rod and ref bores only the strap.
    rod_dia = blind_cut_dia_mm(ROD_HOLE_SPEC)
    ref_dia = blind_cut_dia_mm(REF_HOLE_SPEC)
    v_pivot = math.pi * (PIVOT_HOLE_DIA / 2.0) ** 2 * HUB_LENGTH
    v_rod = math.pi * (rod_dia / 2.0) ** 2 * ARM_THICKNESS
    v_ref = 2.0 * math.pi * (ref_dia / 2.0) ** 2 * ARM_THICKNESS
    # The tip faces are cut into the SKETCH profile (not a 3D chamfer feature), so
    # _strap_area already accounts for them: the bored-strap volume is tight.
    v_bored = volume_check(
        adapter,
        "bored strap + hub",
        v_strap + v_hub - v_pivot - v_rod - v_ref,
        0.01 * v_strap,
    )

    # The top-arc edges, both strap faces, .02 X 45° (owner audit 2026-11-29,
    # inside-corner seats; ch_rocker_arm_notes.TOP_EDGE_CHAMFER): the
    # MHA-CH-01 foot notch's roof seats on this edge clear of its R.005 MAX
    # roots. Each edge is picked on the mirror axis, where the hub stands
    # well below it.
    top_y = PIVOT_MID_Y + TOP_EDGE_ABOVE_PIVOT
    check(
        "chamfer top-arc edges",
        adapter.add_chamfer(
            TOP_EDGE_CHAMFER,
            [
                [0.0, top_y, ARM_THICKNESS / 2.0],
                [0.0, top_y, -ARM_THICKNESS / 2.0],
            ],
        ),
    )
    name_last_feature(adapter, "TopEdgeChamfer")
    chamfer_dim = name_dimensions(adapter, "TopEdgeChamfer", ["TopEdgeChamferSize"])
    drive_jobs.append((chamfer_dim[0], '"TopEdgeChamfer"'))
    v_measured = volume_check(
        adapter,
        "top-arc edge chamfers",
        v_bored - V_TOP_EDGE_CHAMFER,
        0.05 * V_TOP_EDGE_CHAMFER + 1.0,
    )

    # Apply the deferred drive equations now -- after the whole model + a rebuild
    # exists, so every target resolves. Each equation evaluates to the value just
    # built, so the geometry must not move -- the re-check below (tight, vs the
    # MEASURED pre-drive volume) is the proof.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven rocker-arm (equations neutral)", v_measured, 0.005 * v_strap
    )

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)

    # Manufacturing drawing support: mark exactly the print's dimensions (the
    # drawing recipe imports the marked set and must find every one of these),
    # and stamp the make-critical title-block properties.
    # The strap is centred (mid-plane extrude) and its band symmetric, so it
    # prints +/- at three places.
    strap_lower, strap_upper = deviations(ARM_THICKNESS_BAND)
    if strap_lower != -strap_upper:
        raise AssertionError("ch_rocker_arm_spec.ARM_THICKNESS_BAND must be symmetric")
    set_dimension_symmetric_tolerance(
        adapter, "Strap", "StrapThickness", strap_upper, display_unit=UNIT
    )
    # The hub length's band is symmetric (#3114: the arms float, so no stack
    # sums it): it prints +/- at three places, like the strap.
    hub_lower, hub_upper = deviations(HUB_LENGTH_BAND)
    if hub_lower != -hub_upper:
        raise AssertionError("ch_rocker_arm_spec.HUB_LENGTH_BAND must be symmetric")
    set_dimension_symmetric_tolerance(
        adapter, "Hub", "HubLength", hub_upper, display_unit=UNIT
    )
    # Profile and tip-land nominals are BASIC, governed by the sheet's two
    # arc-system surface-profile frames (authored on the part so SLDDRW reopen
    # never reverts them to untoleranced or bilateral text, #4558).
    for feature_name, dim_name in BASIC_DIMENSIONS:
        set_dimension_basic_tolerance(adapter, feature_name, dim_name)
    # The hub roots print as the single limit "2X R.008 MAX": both strap faces.
    _hub_root_radius_max_limit(adapter)
    set_dimension_prefix(adapter, "HubRoot", "HubRootRadius", HUB_ROOT_PREFIX)
    # Both low reference holes share the same vertical drop below pivot A: 2X .11.
    set_dimension_prefix(
        adapter, "RefHoleReference", "RefHoleBelowPivot", REF_HOLE_Y_PREFIX
    )
    # The F-drilled pivot bore prints .257 at the title block's DRILLED HOLES
    # row (owner ruling 2026-11-24, fit audit question 1): no native band.
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": DRAWING_NOTES,
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
            "Right View Note": RIGHT_VIEW_NOTE,
        },
    )
    # The reference sketch owns a printed dimension but no geometry: hide it
    # so no assembly instance renders it (#880). The drawing shows it in its
    # view through _drawing_hidden_sketches to import its dimension.
    blank_sketch(adapter, "TopEdgeReference")
    blank_sketch(adapter, "BottomEdgeReference")
    blank_sketch(adapter, "RefHoleReference")
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(
        adapter,
        (
            "Number", "Material Specification", "Finish", "Quantity",
            "Manufacturing Notes", "Isometric View Note", "Right View Note",
        ),
    )
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

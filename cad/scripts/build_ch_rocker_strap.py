r"""Reproduction script: rocker strap (MHA-CH-13; 20 used, one per rocker arm).

Flat 1018 strap for the built-up rocker arm MHA-CH-06
(``ch_rocker_arm_notes.BUILT_UP_PERMISSION_NOTE``). Shares ``build_ch_rocker_arm``'s
outline (R31.5 top arc, concentric bottom arc, radial tip lands, tapered end
faces) at finished thickness, with the Ø.400 reamed hole for the bonded
MHA-CH-12 hub (``ch_rocker_hub_fit``), the two #47 reference holes either side
of it and the #47 rod-pin hole near the +X tip, all drilled before joining
(``ch_rocker_strap_spec``).

Layout: MHA-CH-06 frame (origin at bottom-arc midpoint, +X rod side, hub hole
at PIVOT_MID_Y), extruded mid-plane in Z. A single ``StrapProfile`` sketch
holds both the outline and hole so every printed dimension originates from the
hole centre: a mirror-axis construction line carries top/bottom edge heights
and arc centres, each arc carries its own radius (bottom driven from top plus
heights), and tip-land corners and taper feet are dimensioned from the hole
centre.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_ch_rocker_strap.py
"""

from __future__ import annotations

import math
import sys

from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _drawing_dimension_insert import add_angular_reference_dimension
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import apply_drawing_precision
from _drawing_prefix import set_dimension_prefix
from _drawing_tolerances import (
    set_dimension_bilateral_tolerance,
    set_dimension_symmetric_tolerance,
)
from _feature_tree import name_last_feature
from _fit_deviations import deviations
from _hole_spec import blind_cut_dia_mm
from _holes import SharedCoordinate, wizard_holes
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _saved_part_guard import require_saved_drawing_properties
from _session import run_build
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_reference_sketches,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from ch_rocker_arm_notes import TOP_EDGE_CHAMFER
from ch_rocker_arm_spec import (
    _ALPHA_TOP,
    REF_HOLE_BELOW_PIVOT,
    REF_HOLE_SPEC,
    REF_HOLE_X,
    REF_HOLE_Y,
    ROD_HOLE_SPEC,
)
from ch_rocker_strap_notes import (
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    DRAWING_PRECISION_BY_NAME,
    ISOMETRIC_VIEW_NOTE,
    REF_HOLE_BELOW_PREFIX,
    TIP_LAND_PREFIX,
)
from ch_rocker_strap_spec import (
    ARM_DEPTH,
    ARM_THICKNESS,
    ARM_THICKNESS_BAND,
    BOT_END_X,
    BOT_END_Y,
    BOTTOM_EDGE_BAND,
    BOTTOM_EDGE_BELOW_PIVOT,
    CENTER_Y,
    CURVE_RADIUS,
    HOLE_DIA,
    PIVOT_MID_Y,
    R_BOTTOM,
    R_TOP,
    ROD_HOLE_ABOVE_PIVOT,
    ROD_HOLE_LOCATION_BAND,
    ROD_HOLE_X,
    ROD_HOLE_Y,
    ROD_TIP_X,
    ROD_TIP_Y,
    TIP_FACE,
    TOP_EDGE_ABOVE_PIVOT,
    TOP_EDGE_BAND,
    TOP_END_X,
    TOP_END_Y,
    UNIT,
    strap_area,
)

PART_NAME = "ch-rocker-strap"
MATERIAL = "Plain Carbon Steel"  # AISI 1018 flat
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)

V_STRAP = (strap_area() - math.pi * (HOLE_DIA / 2.0) ** 2) * ARM_THICKNESS
# Both top-arc chamfers (build_ch_rocker_arm.V_TOP_EDGE_CHAMFER): each a
# c x c / 2 triangle swept along the top arc, its centroid c / 3 outside R_TOP.
V_TOP_EDGE_CHAMFER = (
    2.0 * TOP_EDGE_CHAMFER**2 / 2.0 * 2.0 * _ALPHA_TOP * (R_TOP + TOP_EDGE_CHAMFER / 3.0)
)
V_HOLES_47 = 3.0 * math.pi / 4.0 * blind_cut_dia_mm(REF_HOLE_SPEC) ** 2 * ARM_THICKNESS


def _as_construction(adapter, entity_id: str) -> None:
    """Flag a registered sketch line as construction geometry (the setter is
    on ISketchSegment, not the ISketchLine the registry binds)."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _tip_land_angle_reference(adapter, rod_tip_line: str, dims: SketchDims) -> None:
    """Measure the +X radial land angle from vertical (``build_ch_rocker_arm``
    construction). Because "RADIAL" alone named an off-sheet centre (r4
    machinist review), a vertical construction ray at the land's top end carries
    a driven angular dimension without adding a driving constraint to the
    outline."""
    set_sketch_direct_db(adapter, True)
    vertical = check(
        "tip land vertical reference",
        adapter.add_line(TOP_END_X, TOP_END_Y, TOP_END_X, TOP_END_Y - TIP_FACE),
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
    # Text in the acute downward wedge: the measured land and ray, never a
    # numeric text override.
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


def _holes_47(adapter, drive_jobs: list[tuple[str, str]], volume: float) -> float:
    """MHA-CH-06's three #47 holes (its two reference holes and its rod-pin
    hole), one 3-point Hole Wizard feature placed from the part's origin, and
    the construction sketch that owns their printed coordinates from the hub
    hole's centre (HoleReference)."""
    if REF_HOLE_SPEC != ROD_HOLE_SPEC:
        raise AssertionError("the three #47 holes no longer share one drill")
    cut = wizard_holes(
        adapter,
        REF_HOLE_SPEC,
        [
            [-REF_HOLE_X, REF_HOLE_Y, ARM_THICKNESS / 2.0],
            [REF_HOLE_X, REF_HOLE_Y, ARM_THICKNESS / 2.0],
            [ROD_HOLE_X, ROD_HOLE_Y, ARM_THICKNESS / 2.0],
        ],
        (0.0, 0.0, 1.0),
        f"#47 holes ({REF_HOLE_SPEC.size})",
        name="Holes47",
        expect_dia_mm=blind_cut_dia_mm(REF_HOLE_SPEC),
        placement_dims=[
            (("RefHoleLeftCutX", '"RefHoleX"'), ("RefHoleCutY", '"RefHoleY"')),
            (("RefHoleRightCutX", '"RefHoleX"'), SharedCoordinate(0)),
            (
                ("RodHoleCutX", '"RodHoleX"'),
                ("RodHoleCutY", '"ArmDepth" / 2 + "RodHoleAboveHub"'),
            ),
        ],
    )
    drive_jobs += cut.placement_drive_jobs
    volume = volume_check(adapter, "#47 holes", volume - V_HOLES_47, 0.05 * V_HOLES_47)

    dims = SketchDims()
    check("create_sketch hole reference", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    drop, left, right, run, rise = (
        check(f"hole reference {label}", adapter.add_line(*points))
        for label, points in (
            ("drop", (0.0, PIVOT_MID_Y, 0.0, REF_HOLE_Y)),
            ("left", (0.0, REF_HOLE_Y, -REF_HOLE_X, REF_HOLE_Y)),
            ("right", (0.0, REF_HOLE_Y, REF_HOLE_X, REF_HOLE_Y)),
            ("rod run", (0.0, PIVOT_MID_Y, ROD_HOLE_X, PIVOT_MID_Y)),
            ("rod rise", (ROD_HOLE_X, PIVOT_MID_Y, ROD_HOLE_X, ROD_HOLE_Y)),
        )
    )
    set_sketch_direct_db(adapter, False)
    for line, direction in (
        (drop, "vertical"),
        (left, "horizontal"),
        (right, "horizontal"),
        (run, "horizontal"),
        (rise, "vertical"),
    ):
        _as_construction(adapter, line)
        check(
            f"hole reference {line} {direction}",
            adapter.add_sketch_constraint(line, None, direction),
        )
    for line, root in (
        (left, f"{drop}.end"),
        (right, f"{drop}.end"),
        (run, f"{drop}.start"),
        (rise, f"{run}.end"),
    ):
        check(
            f"hole reference {line} root",
            adapter.add_sketch_constraint(f"{line}.start", root, "coincident"),
        )
    anchor_point_to_origin(
        adapter, f"{drop}.start", 0.0, PIVOT_MID_Y, "hole reference hub hole"
    )
    dims.record("HubHoleY", '"ArmDepth" / 2')
    for line, direction, length, name, drive in (
        (
            drop,
            "vertical_distance",
            REF_HOLE_BELOW_PIVOT,
            "RefHoleBelowHub",
            '"ArmDepth" / 2 - "RefHoleY"',
        ),
        (left, "horizontal_distance", REF_HOLE_X, "RefHoleLeftX", '"RefHoleX"'),
        (right, "horizontal_distance", REF_HOLE_X, "RefHoleRightX", '"RefHoleX"'),
        (run, "horizontal_distance", ROD_HOLE_X, "RodHoleX", '"RodHoleX"'),
        (
            rise,
            "vertical_distance",
            ROD_HOLE_ABOVE_PIVOT,
            "RodHoleAboveHub",
            '"RodHoleAboveHub"',
        ),
    ):
        dimension_between(
            adapter, f"{line}.start", f"{line}.end", direction, length, name
        )
        dims.record(name, drive)
    ensure_fully_defined(adapter, "hole reference sketch")
    check("exit_sketch hole reference", adapter.exit_sketch())
    name_last_feature(adapter, "HoleReference")
    drive_jobs += dims.apply(adapter, "HoleReference")
    return volume


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (Tools > Equations); mm suffix required in an inch
    # document. Tip and taper offsets are precomputed from ch_rocker_arm_spec
    # because live sin() calls in the equation manager mis-evaluate on rebuild.
    set_global(adapter, "CurveRadius", f"{CURVE_RADIUS}mm")
    set_global(adapter, "ArmDepth", f"{ARM_DEPTH}mm")
    set_global(adapter, "ArmThickness", f"{ARM_THICKNESS}mm")
    set_global(adapter, "TipFaceLen", f"{TIP_FACE}mm")
    set_global(adapter, "HoleDia", f"{HOLE_DIA}mm")
    set_global(adapter, "TopAbovePivot", f"{TOP_EDGE_ABOVE_PIVOT}mm")
    set_global(adapter, "BottomBelowPivot", f"{BOTTOM_EDGE_BELOW_PIVOT}mm")
    set_global(adapter, "TipX", f"{ROD_TIP_X}mm")
    set_global(adapter, "BottomEndX", f"{BOT_END_X}mm")
    set_global(adapter, "TopEdgeChamfer", f"{TOP_EDGE_CHAMFER}mm")
    set_global(adapter, "RefHoleX", f"{REF_HOLE_X}mm")
    set_global(adapter, "RefHoleY", f"{REF_HOLE_Y}mm")
    set_global(adapter, "RodHoleX", f"{ROD_HOLE_X}mm")
    set_global(adapter, "RodHoleAboveHub", f"{ROD_HOLE_ABOVE_PIVOT}mm")
    set_global(adapter, "RTop", '"CurveRadius"')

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
        # Seed the centre 2 mm below the top arc's: coincident centres merge
        # into one sketch point, making BottomRadius driven so Equations rejects
        # it (r1 farm). BottomBelowPivot and BottomRadius solve it back onto the
        # shared centre.
        check(
            "strap bottom arc",
            adapter.add_arc(0.0, CENTER_Y - 2.0, *tail_b, *rod_b),
        ),
        check(
            "strap top arc",
            adapter.add_arc(0.0, CENTER_Y, *tail_t, *rod_t),
        ),
        # Each tip: a short radial land square to the top edge, then the
        # tapered end face down to the bottom arc (build_ch_rocker_arm).
        check("strap rod tip", adapter.add_line(*rod_t, *rod_tip)),
        check("strap rod end", adapter.add_line(*rod_tip, *rod_b)),
        check("strap tail tip", adapter.add_line(*tail_t, *tail_tip)),
        check("strap tail end", adapter.add_line(*tail_tip, *tail_b)),
        # The mirror axis from the bottom edge, through the hole's centre, to
        # the top edge: its two parts are the edges' printed heights.
        check(
            "edge reference centerline",
            adapter.add_centerline(
                0.0, PIVOT_MID_Y - BOTTOM_EDGE_BELOW_PIVOT, 0.0, PIVOT_MID_Y + TOP_EDGE_ABOVE_PIVOT
            ),
        ),
    ]
    set_sketch_direct_db(adapter, False)
    bottom_arc, top_arc, rod_tip_line, _rod_end, tail_tip_line, _tail_end, axis = (
        entities
    )
    # Dimension emission order (for SketchDims): hole Y and Ø, top/bottom edge
    # offsets, top/bottom radii, taper-foot and tip-corner X offsets, then both
    # land lengths.
    hole = define_circle(
        adapter,
        0.0,
        PIVOT_MID_Y,
        HOLE_DIA / 2.0,
        "hub hole",
        dims=strap,
        names=(None, "HoleY", "HoleDia"),
        drives=(None, '"ArmDepth" / 2', '"HoleDia"'),
    )
    hole_centre = f"{hole}.center"
    check(
        "mirror axis vertical",
        adapter.add_sketch_constraint(axis, None, "vertical"),
    )
    check(
        "hole centre on the mirror axis",
        adapter.add_sketch_constraint(hole_centre, axis, "coincident"),
    )
    check(
        "mirror axis foot on the bottom edge",
        adapter.add_sketch_constraint(f"{axis}.start", bottom_arc, "coincident"),
    )
    check(
        "mirror axis head on the top edge",
        adapter.add_sketch_constraint(f"{axis}.end", top_arc, "coincident"),
    )
    for arc, label in ((top_arc, "top"), (bottom_arc, "bottom")):
        check(
            f"{label} arc centre on the mirror axis",
            adapter.add_sketch_constraint(f"{arc}.center", axis, "coincident"),
        )
    dimension_between(
        adapter,
        hole_centre,
        f"{axis}.end",
        "vertical_distance",
        TOP_EDGE_ABOVE_PIVOT,
        "top edge above the hole",
    )
    strap.record("TopAbovePivot", '"TopAbovePivot"')
    dimension_between(
        adapter,
        f"{axis}.start",
        hole_centre,
        "vertical_distance",
        BOTTOM_EDGE_BELOW_PIVOT,
        "bottom edge below the hole",
    )
    strap.record("BottomBelowPivot", '"BottomBelowPivot"')
    check(
        "top radius",
        adapter.add_sketch_dimension(top_arc, None, "radial", R_TOP),
    )
    strap.record("TopRadius", '"RTop"')
    # The bottom arc's own radius, so the sheet prints it instead of a
    # "concentric" sentence (rule 26): the top radius and both heights put
    # its centre on the top arc's.
    check(
        "bottom radius",
        adapter.add_sketch_dimension(bottom_arc, None, "radial", R_BOTTOM),
    )
    strap.record("BottomRadius", '"RTop" + "TopAbovePivot" + "BottomBelowPivot"')
    # Horizontal offsets from the hole centre are unsigned magnitudes, so each
    # drives positive against its shared global.
    for ref, name, value, expr in (
        (f"{bottom_arc}.start", "BottomTailX", BOT_END_X, '"BottomEndX"'),
        (f"{bottom_arc}.end", "BottomRodX", BOT_END_X, '"BottomEndX"'),
        (f"{tail_tip_line}.end", "TailTipX", ROD_TIP_X, '"TipX"'),
        (f"{rod_tip_line}.end", "RodTipX", ROD_TIP_X, '"TipX"'),
    ):
        dimension_between(
            adapter, ref, hole_centre, "horizontal_distance", value, f"strap {name}"
        )
        strap.record(name, expr)
    # Tip lands square to the top edge: the top arc's centre on each land
    # line (=> radial => normal to the arc), then its length.
    for line, name in ((rod_tip_line, "RodTipLen"), (tail_tip_line, "TailTipLen")):
        check(
            f"{name} radial",
            adapter.add_sketch_constraint(
                f"{top_arc}.center", line, "coincident"
            ),
        )
        check(
            f"{name} length",
            adapter.add_sketch_dimension(line, None, "linear", TIP_FACE),
        )
        strap.record(name, '"TipFaceLen"')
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
    thickness_dim = name_dimensions(adapter, "Strap", ["StrapThickness"])
    drive_jobs.append((thickness_dim[0], '"ArmThickness"'))
    v_flat = volume_check(adapter, "strap", V_STRAP, 0.01 * V_STRAP)

    # The top-arc edges, both faces, .02 X 45° as MHA-CH-06's
    # (ch_rocker_arm_notes.TOP_EDGE_CHAMFER, owner audit 2026-11-29): the
    # MHA-CH-01 foot notch's roof seats on this edge clear of its R.005 MAX
    # roots. Each edge is picked on the mirror axis, over the hub hole.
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
        v_flat - V_TOP_EDGE_CHAMFER,
        0.05 * V_TOP_EDGE_CHAMFER + 1.0,
    )

    v_measured = _holes_47(adapter, drive_jobs, v_measured)

    # Axis1: the hub hole's axis (Right Plane x Top Plane + PIVOT_MID_Y).
    name_bore_axis(
        adapter, "Right Plane", 0.0, "Top Plane", PIVOT_MID_Y, "hub hole"
    )

    # Deferred drive equations; each evaluates to the value just built, so the
    # volume must not move.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven strap (equations neutral)", v_measured, 0.005 * V_STRAP
    )

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)

    # Native bands: the thickness (the finished part's, the faces are not cut
    # again) and the arc-system zone's bilateral band on the top edge's height
    # over the hole and the bottom edge's under it. The hub hole prints the
    # .4000 reamer's size with no band (owner ruling 2026-11-24, fit audit
    # question 2: the hub is turned to it).
    strap_lower, strap_upper = deviations(ARM_THICKNESS_BAND)
    if strap_lower != -strap_upper:
        raise AssertionError("ch_rocker_arm_spec.ARM_THICKNESS_BAND must be symmetric")
    set_dimension_symmetric_tolerance(
        adapter, "Strap", "StrapThickness", strap_upper, display_unit=UNIT
    )
    set_dimension_bilateral_tolerance(
        adapter,
        "StrapProfile",
        "TopAbovePivot",
        *deviations(TOP_EDGE_BAND),
        # Y14.5 inch: the tolerance carries the nominal's places (.325 +/-.010).
        places=DRAWING_PRECISION_BY_NAME["TopAbovePivot"],
        display_unit=UNIT,
    )
    set_dimension_bilateral_tolerance(
        adapter,
        "StrapProfile",
        "BottomBelowPivot",
        *deviations(BOTTOM_EDGE_BAND),
        # Y14.5 inch: the tolerance carries the nominal's places (.305 +/-.010).
        places=DRAWING_PRECISION_BY_NAME["BottomBelowPivot"],
        display_unit=UNIT,
    )
    set_dimension_prefix(adapter, "StrapProfile", "RodTipLen", TIP_LAND_PREFIX)
    set_dimension_prefix(
        adapter, "HoleReference", "RefHoleBelowHub", REF_HOLE_BELOW_PREFIX
    )
    rod_lower, rod_upper = deviations(ROD_HOLE_LOCATION_BAND)
    if rod_lower != -rod_upper:
        raise AssertionError("ROD_HOLE_LOCATION_BAND must be symmetric")
    set_dimension_symmetric_tolerance(
        adapter,
        "HoleReference",
        "RodHoleX",
        rod_upper,
        places=DRAWING_PRECISION_BY_NAME["RodHoleX"],
        display_unit=UNIT,
    )
    set_dimension_symmetric_tolerance(
        adapter,
        "HoleReference",
        "RodHoleAboveHub",
        rod_upper,
        places=DRAWING_PRECISION_BY_NAME["RodHoleAboveHub"],
        display_unit=UNIT,
    )
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_properties(
        adapter, PART_NAME, {"Isometric View Note": ISOMETRIC_VIEW_NOTE}
    )
    # Construction-only: the drawing shows it in its front view.
    blank_reference_sketches(adapter, ("HoleReference",))
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

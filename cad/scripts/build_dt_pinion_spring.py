r"""Build the pinion return spring (book ch. 25; 1 used).

17-7 PH stainless leaf spring holding the alignment-pinion drum disengaged
(p. 68-69 img01/img03/img04; video v4_pinion_013/018/019). Screwed to the base
east of the back swing strap (per dt-pinion-spring-rederive-20260924; img01's
far-left screw is the drum/east side), its blade leans west to bear on the
strap's east flank ~22.5 mm above the pivot (~5.5 mm below the arbor).

Layout: Front-plane sketch placed in the assembly at base top 50.8 with Ry(180)
so part-local +x points machine east (mid-plane z-extrude makes the z flip
neutral). The inside-surface path runs from the free tip down (2.0 mm flat,
R_KINK x 25 deg crest, blade leaning BLADE_LEAN_DEG west of vertical, R_BEND
bend, and FOOT_LEN foot heading east) so the one-sided thin wall builds right
of travel (west of blade, under foot). A screw pad (PAD_WIDTH x PAD_LEN) with a
PAD_RELIEF_R MAX corner fillet extends from the foot end.

Models the installed parked shape (O2), re-derived from the 52.319 mm free form
(#3778) so both forms share the same mid-surface developed length; the hidden
``FreeForm`` sketch carries the formed free shape (``PRESET_DEG`` less foot
bend, ``dt_pinion_spring_geometry``).
Dimensions: ``cad/config/dimensions.yaml`` "Chapter 25".

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_pinion_spring.py
"""

from __future__ import annotations

import math
import sys

import _telemetry
from _appearance import apply_material
from _check import check
from _com import _early_bound, _read_member
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _holes import blind_cut_dia_mm, wizard_holes
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_tolerances import set_dimension_symmetric_tolerance
from _saved_part_guard import require_saved_drawing_properties
from _document_units import apply_package_model_units
from _part_properties import part_drawing_unit
from dt_pinion_spring_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    FLAT_LEN,
    FOOT_LEN as FOOT_LEN,
    FORMED_BANDED_DIMENSIONS,
    FORMED_TOLERANCE_MM,
    FREE_FORM_SKETCH,
    ISOMETRIC_VIEW_NOTE,
    PAD_RELIEF_DIMENSION,
    PAD_RELIEF_FEATURE,
    PAD_RELIEF_R,
    PAD_RELIEF_TOL_TYPE,
    PAD_WIDTH,
    PAD_Z,
    R_BEND,
    R_KINK,
    THICK,
    UNIT,
    WIDTH,
)
from dt_pinion_spring_geometry import (
    BEND_CX,
    BEND_CY,
    BEND_EXIT,
    FLAT_TIP,
    FOOT_END,
    FOOT_FROM_HOLE,
    FOOT_TAN,
    FOOT_Y,
    FREE_BEND_EXIT,
    FREE_FLAT_TIP,
    FREE_KINK_ANGLE_BISECTOR,
    FREE_KINK_C,
    FREE_KINK_EXIT,
    FREE_KINK_START,
    FREE_KINK_VERTEX,
    HOLE_DIA as HOLE_DIA,
    HOLE_FROM_END,
    HOLE_SPEC,
    KINK_ANGLE_BISECTOR,
    KINK_C,
    KINK_EXIT,
    KINK_INCLUDED_DEG,
    KINK_START,
    KINK_VERTEX,
    PAD_RELIEF_VOLUME,
    PAD_VOLUME,
    PAD_WING_FROM_HOLE,
    PAD_WING_LEN,
    VOLUME,
)

PART_NAME = "dt-pinion-spring"
# #859 rulings 3-4: 17-7 PH Condition C stainless (registry specifies stock;
# SolidWorks library uses "AISI 304" as a density stand-in, 7.81 vs 8.0 g/cc).
MATERIAL = "AISI 304"

# Nominals come from dt_pinion_spring_spec (shared with the drawing): FOOT_LEN
# heads east clear of the strap/lift rod (bend located by FOOT_FROM_HOLE), and
# FLAT_LEN turns back east clear of the strap.

_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Manufacturing Notes",
    "Isometric View Note",
)


def _pad_relief_max_limit(adapter) -> None:
    """PadReliefR as a single MAX limit, sharp up to the nominal
    (build_pn_pen_rod._shoulder_fillet_max_limit's recipe): the native type
    prints the nominal, so the nominal is the limit."""
    _, dimension = _named_dimension(adapter, PAD_RELIEF_FEATURE, PAD_RELIEF_DIMENSION)
    label = f"{PAD_RELIEF_DIMENSION}@{PAD_RELIEF_FEATURE}"
    value = float(dimension.SystemValue)
    if not math.isclose(value, PAD_RELIEF_R / 1000.0, abs_tol=1e-9):
        raise RuntimeError(
            f"{label}: nominal {value * 1000.0:.7f} is not the limit {PAD_RELIEF_R}"
        )
    lower, upper = -PAD_RELIEF_R / 1000.0, 0.0
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = PAD_RELIEF_TOL_TYPE
    if not tolerance.SetValues(lower, upper):
        raise RuntimeError(f"{label}: SetValues rejected {lower:+g}/{upper:+g} m")
    if (
        int(tolerance.Type) != PAD_RELIEF_TOL_TYPE
        or not math.isclose(float(tolerance.GetMinValue()), lower, abs_tol=1e-12)
        or not math.isclose(float(tolerance.GetMaxValue()), upper, abs_tol=1e-12)
    ):
        raise RuntimeError(f"{label}: MAX-limit tolerance readback changed")
    _telemetry.success(f"{label}: single limit {PAD_RELIEF_R:g} MAX")


def _extreme_mm(adapter, direction: tuple[float, float, float], axis: int) -> float:
    """The solid's extreme coordinate (mm) along ``direction`` on ``axis``.

    ``IBody2::GetExtremePoint`` is exact (``GetBodyBox`` is approximate); the
    early-bound wrapper returns (ok, x, y, z) in metres.
    """
    doc = _early_bound(adapter.currentModel, "IPartDoc")
    bodies = adapter._attempt(lambda: doc.GetBodies2(0, False)) or []
    if len(bodies) != 1:
        raise RuntimeError(f"spring: expected one solid body, found {len(bodies)}")
    body = _early_bound(bodies[0], "IBody2")
    res = adapter._attempt(lambda: body.GetExtremePoint(*direction), default=None)
    if not res or len(res) < 4:
        raise RuntimeError("spring: GetExtremePoint failed")
    return float(res[1 + axis]) * 1000.0


INSTALLED_PATH = {
    "flat_tip": FLAT_TIP,
    "kink_exit": KINK_EXIT,
    "kink_c": KINK_C,
    "kink_start": KINK_START,
    "bend_exit": BEND_EXIT,
    "bend_c": (BEND_CX, BEND_CY),
    "foot_tan": FOOT_TAN,
    "foot_end": FOOT_END,
    "kink_vertex": KINK_VERTEX,
    "kink_bisector": KINK_ANGLE_BISECTOR,
}
FREE_PATH = {
    **INSTALLED_PATH,
    "flat_tip": FREE_FLAT_TIP,
    "kink_exit": FREE_KINK_EXIT,
    "kink_c": FREE_KINK_C,
    "kink_start": FREE_KINK_START,
    "bend_exit": FREE_BEND_EXIT,
    "kink_vertex": FREE_KINK_VERTEX,
    "kink_bisector": FREE_KINK_ANGLE_BISECTOR,
}
# The kink angle's text point in the sketch, this far down the lower acute
# wedge's bisector from the vertex (mm): placed there, the r3/r7/r8 leaves
# read the 155 deg included angle.
KINK_ANGLE_TEXT_MM = 4.0
# The construction stub that carries the hole's axis in the profile and pad
# sketches (mm): collinear with the foot, or the pad's forward edge, east of
# the axis, so it lies under an edge the sheet already draws.
HOLE_AXIS_STUB = 0.5


def _as_construction(adapter, entity_id: str) -> None:
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _driving_kink_angle(adapter, blade: str, flat: str, pts, label: str) -> None:
    """Create a driving 155 deg included angular dimension between blade and flat.

    Places text along the acute bisector below ``KINK_VERTEX`` in model metres
    (Front sketch matches model coordinates). SolidWorks measures the 155 deg
    included angle here (spring r3/r6/r7/r8: neither ``SupplementaryAngle`` nor
    re-placement via ``IAnnotation.Select3`` yields the 25 deg sweep), so the
    included angle is kept as the driving control; the drawing adjusts the arc
    wedge if needed (``draw_dt_pinion_spring._assert_kink_angle_wedge``).
    """
    from solidworks_mcp.adapters import sw_type_info as _sw_type_info
    from solidworks_mcp.adapters.solidworks.sketch import _select_sketch_entities

    vertex, bisector = pts["kink_vertex"], pts["kink_bisector"]
    text_x = vertex[0] + KINK_ANGLE_TEXT_MM * bisector[0]
    text_y = vertex[1] + KINK_ANGLE_TEXT_MM * bisector[1]
    model = adapter.currentModel
    model.ClearSelection2(True)
    _select_sketch_entities(adapter, [blade, flat], 0)
    extension = _sw_type_info.early_bound_or_flag(
        model.Extension, "IModelDocExtension", "AddSpecificDimension"
    )
    display, status = extension.AddSpecificDimension(
        text_x / 1000.0,
        text_y / 1000.0,
        0.0,
        3,  # swDimensionType_e.swAngularDimension
        0,
    )
    model.ClearSelection2(True)
    if display is None:
        raise RuntimeError(f"{label}: AddSpecificDimension(angular) failed ({status})")
    display = _early_bound(display, "IDisplayDimension")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    expected = math.radians(KINK_INCLUDED_DEG)
    measured = abs(float(_read_member(dimension, "SystemValue")))
    if abs(measured - expected) > 1e-8:
        raise RuntimeError(
            f"{label}: angular dimension measured {math.degrees(measured):.6f} deg, "
            f"expected {KINK_INCLUDED_DEG:g} deg"
        )
    dimension.DrivenState = 2  # swDimensionDrivenState_e.swDimensionDriving
    state = int(_read_member(dimension, "DrivenState"))
    value = abs(float(_read_member(dimension, "SystemValue")))
    if state != 2 or abs(value - expected) > 1e-8:
        raise RuntimeError(
            f"{label}: angular dimension is not a driving {KINK_INCLUDED_DEG:g} deg "
            f"(DrivenState {state}, {math.degrees(value):.6f} deg)"
        )
    _telemetry.success(f"driving {label}: {KINK_INCLUDED_DEG:g} deg")


def _formed_path(
    adapter, pts: dict[str, tuple[float, float]], *, prefix: str, construction: bool
) -> SketchDims:
    """Sketch the strip's inside-surface path in the open Front sketch, traced
    from free tip down (flat -> kink -> blade -> bend -> foot) so the thin wall
    lands right of travel (west of blade, under foot). Inference is disabled
    because foot endpoints sit near the origin; ``add_arc`` sweeps CCW.
    ``prefix`` prefixes dimension names; ``construction=True`` flags all
    segments as construction geometry (used for ``FreeForm``).
    """
    dims = SketchDims()
    set_sketch_direct_db(adapter, True)
    flat = check(
        f"{prefix}flat line",
        adapter.add_line(*pts["flat_tip"], *pts["kink_exit"]),
    )
    kink = check(
        f"{prefix}kink arc",
        adapter.add_arc(*pts["kink_c"], *pts["kink_exit"], *pts["kink_start"]),
    )
    blade = check(
        f"{prefix}blade line",
        adapter.add_line(*pts["kink_start"], *pts["bend_exit"]),
    )
    bend = check(
        f"{prefix}bend arc",
        adapter.add_arc(*pts["bend_c"], *pts["bend_exit"], *pts["foot_tan"]),
    )
    foot = check(
        f"{prefix}foot line",
        adapter.add_line(*pts["foot_tan"], *pts["foot_end"]),
    )
    # The hole's axis on the foot's surface: a construction stub collinear
    # with the foot, east from the axis, under the foot's own edge on the
    # sheet.  The bend and the kink start are located from it (the screw).
    foot_end, kink_start = pts["foot_end"], pts["kink_start"]
    hole_x = foot_end[0] - HOLE_FROM_END
    hole_axis = check(
        f"{prefix}hole axis stub",
        adapter.add_line(
            hole_x, foot_end[1], hole_x + HOLE_AXIS_STUB, foot_end[1]
        ),
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, hole_axis)
    if construction:
        for entity in (flat, kink, blade, bend, foot):
            _as_construction(adapter, entity)

    # Constrain shape (horizontal foot, tangent arcs) and baseline the bend and
    # kink start from the screw-hole axis stub (drawing-guidelines.md rule 10).
    check(
        f"{prefix}foot horizontal",
        adapter.add_sketch_constraint(foot, None, "horizontal"),
    )
    for label, first, second in (
        ("bend tangent foot", bend, foot),
        ("bend tangent blade", bend, blade),
        ("kink tangent blade", kink, blade),
        ("kink tangent flat", kink, flat),
    ):
        check(
            f"{prefix}{label}",
            adapter.add_sketch_constraint(first, second, "tangent"),
        )

    anchor_point_to_origin(adapter, f"{foot}.end", *foot_end, "foot end")
    dims.record(f"{prefix}FootEndX")
    dims.record(f"{prefix}FootEndY")
    check(
        f"{prefix}hole axis on the foot",
        adapter.add_sketch_constraint(hole_axis, foot, "collinear"),
    )
    dimension_between(
        adapter,
        f"{foot}.end",
        f"{hole_axis}.start",
        "horizontal_distance",
        HOLE_FROM_END,
        "hole axis from the free end",
    )
    dims.record(f"{prefix}HoleAxisX", '"HoleFromEnd"')
    check(
        f"{prefix}hole axis stub length",
        adapter.add_sketch_dimension(hole_axis, None, "linear", HOLE_AXIS_STUB),
    )
    dims.record(f"{prefix}HoleAxisStub")
    dimension_between(
        adapter,
        f"{hole_axis}.start",
        f"{foot}.start",
        "horizontal_distance",
        FOOT_FROM_HOLE,
        "bend tangent from the hole axis",
    )
    dims.record(f"{prefix}FootLen", '"BendFromHole"')
    check(
        f"{prefix}bend radius",
        adapter.add_sketch_dimension(bend, None, "radial", R_BEND),
    )
    dims.record(f"{prefix}BendR", '"BendRadius"')
    dimension_between(
        adapter,
        f"{hole_axis}.start",
        f"{blade}.start",
        "horizontal_distance",
        hole_x - kink_start[0],
        "kink start from the hole axis",
    )
    dims.record(f"{prefix}KinkH")
    dimension_between(
        adapter,
        f"{foot}.end",
        f"{blade}.start",
        "vertical_distance",
        kink_start[1] - foot_end[1],
        "kink start above the foot",
    )
    dims.record(f"{prefix}KinkV")
    check(
        f"{prefix}kink radius",
        adapter.add_sketch_dimension(kink, None, "radial", R_KINK),
    )
    dims.record(f"{prefix}KinkR", '"KinkRadius"')
    check(
        f"{prefix}flat length",
        adapter.add_sketch_dimension(flat, None, "linear", FLAT_LEN),
    )
    dims.record(f"{prefix}FlatLen", '"FlatLength"')
    _driving_kink_angle(adapter, blade, flat, pts, f"{prefix}kink angle")
    dims.record(f"{prefix}KinkAngle", '"KinkIncludedAngle"')
    return dims


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (mm suffixes required in this inch document).
    # Blade-tilt endpoint dims stay literal because the equation manager
    # rejects several trig bindings (probed 2026-07-02).
    set_global(adapter, "HoleFromEnd", f"{HOLE_FROM_END}mm")
    set_global(adapter, "BendFromHole", f"{FOOT_FROM_HOLE}mm")
    set_global(adapter, "BendRadius", f"{R_BEND}mm")
    set_global(adapter, "KinkRadius", f"{R_KINK}mm")
    set_global(adapter, "FlatLength", f"{FLAT_LEN}mm")
    set_global(adapter, "StripThickness", f"{THICK}mm")
    set_global(adapter, "StripWidth", f"{WIDTH}mm")
    set_global(adapter, "PadWidth", f"{PAD_WIDTH}mm")
    set_global(adapter, "WingFromHole", f"{PAD_WING_FROM_HOLE}mm")
    set_global(adapter, "PadReliefRadius", f"{PAD_RELIEF_R}mm")
    set_global(adapter, "KinkIncludedAngle", f"{KINK_INCLUDED_DEG}deg")

    # Open inside-surface path, traced from the free tip down (_formed_path).
    check("create_sketch spring", adapter.create_sketch("Front"))
    spring = _formed_path(adapter, INSTALLED_PATH, prefix="", construction=False)

    ensure_fully_defined(adapter, "spring sketch")
    check("exit_sketch spring", adapter.exit_sketch())
    name_last_feature(adapter, "SpringProfile")
    drive_jobs = spring.apply(adapter, "SpringProfile")

    # Thin mid-plane extrude: depth is total width, wall builds right of travel.
    check(
        "extrude spring",
        adapter.create_extrusion(
            ExtrusionParameters(
                depth=WIDTH,
                both_directions=True,
                thin_feature=True,
                thin_thickness=THICK,
            )
        ),
    )
    name_last_feature(adapter, "Spring")
    drive_jobs += [
        (name_dimensions(adapter, "Spring", ["StripWidth"])[0], '"StripWidth"')
    ]
    volume = volume_check(adapter, "spring", VOLUME, 0.01 * VOLUME)
    # Blade side: with the wall west of the path the crest's outer face is the
    # part's westmost point; on the wrong side it would read THICK further east
    # and every contact number would be off by the strip.
    west = _extreme_mm(adapter, (-1.0, 0.0, 0.0), axis=0)
    want = KINK_C[0] - (R_KINK + THICK)
    if abs(west - want) > 0.05:
        raise RuntimeError(
            f"spring wall on the wrong side: westmost x {west:.3f}, want {want:.3f}"
        )
    _telemetry.success(f"spring wall west of the blade: westmost x {west:.3f}")

    # Screw pad wing flush with the aft edge (local -z = Top sketch v = +W/2;
    # machine +z after Ry(180)), extruded up THICK from y=0 to merge with the
    # foot (volume gate catches a wrong-side merge). PadLen locates the wing
    # edge from a forward-edge hole-axis stub so the hole tolerance does not
    # narrow the web to the bend.
    pad = SketchDims()
    check("create_sketch pad", adapter.create_sketch("Top"))
    x0 = FOOT_END[0]
    pad_pts = [
        (x0, WIDTH / 2.0 - PAD_WIDTH),
        (x0 - PAD_WING_LEN, WIDTH / 2.0 - PAD_WIDTH),
        (x0 - PAD_WING_LEN, WIDTH / 2.0),
        (x0, WIDTH / 2.0),
    ]
    pad_lines = add_line_chain(adapter, pad_pts)
    hole_x = x0 - HOLE_FROM_END
    fwd = pad_pts[0][1]
    set_sketch_direct_db(adapter, True)
    pad_axis = check(
        "pad hole axis stub",
        adapter.add_line(hole_x, fwd, hole_x + HOLE_AXIS_STUB, fwd),
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, pad_axis)
    for line, direction in zip(
        pad_lines, ("horizontal", "vertical", "horizontal", "vertical"), strict=True
    ):
        check(
            f"pad {direction} {line}",
            adapter.add_sketch_constraint(line, None, direction),
        )
    check(
        "pad hole axis on the forward edge",
        adapter.add_sketch_constraint(pad_axis, pad_lines[0], "collinear"),
    )
    dimension_between(
        adapter,
        f"{pad_lines[1]}.start",
        f"{pad_lines[1]}.end",
        "vertical_distance",
        PAD_WIDTH,
        "pad width",
    )
    pad.record("PadWidth", '"PadWidth"')
    dimension_between(
        adapter,
        f"{pad_lines[0]}.start",
        f"{pad_axis}.start",
        "horizontal_distance",
        HOLE_FROM_END,
        "pad hole axis from the free end",
    )
    pad.record("PadHoleAxisX", '"HoleFromEnd"')
    check(
        "pad hole axis stub length",
        adapter.add_sketch_dimension(pad_axis, None, "linear", HOLE_AXIS_STUB),
    )
    pad.record("PadHoleAxisStub")
    dimension_between(
        adapter,
        f"{pad_axis}.start",
        f"{pad_lines[0]}.end",
        "horizontal_distance",
        PAD_WING_FROM_HOLE,
        "wing edge from the hole axis",
    )
    pad.record("PadLen", '"WingFromHole"')
    anchor_point_to_origin(adapter, f"{pad_lines[3]}.start", *pad_pts[3], "pad")
    pad.record("PadEndX")
    pad.record("PadEdgeZ", '"StripWidth" / 2')
    ensure_fully_defined(adapter, "pad sketch")
    check("exit_sketch pad", adapter.exit_sketch())
    name_last_feature(adapter, "PadProfile")
    drive_jobs += pad.apply(adapter, "PadProfile")
    check(
        "extrude pad",
        adapter.create_extrusion(ExtrusionParameters(depth=THICK)),
    )
    name_last_feature(adapter, "Pad")
    drive_jobs += [(name_dimensions(adapter, "Pad", ["PadThk"])[0], '"StripThickness"')]
    volume += PAD_VOLUME
    padded = volume_check(adapter, "pad", volume, 0.02 * PAD_VOLUME)

    # Inside-corner bend relief fillet (PAD_RELIEF_R); concave spandrel adds
    # volume (verified below against the measured step).
    check(
        "fillet pad relief",
        adapter.add_fillet(
            PAD_RELIEF_R,
            [[x0 - PAD_WING_LEN, THICK / 2.0, WIDTH / 2.0]],
            propagate=False,
        ),
    )
    name_last_feature(adapter, "PadRelief")
    drive_jobs += [
        (name_dimensions(adapter, "PadRelief", ["PadReliefR"])[0], '"PadReliefRadius"')
    ]
    volume += PAD_RELIEF_VOLUME
    volume_check(
        adapter, "pad relief", padded + PAD_RELIEF_VOLUME, 0.5 * PAD_RELIEF_VOLUME
    )

    # Foot screw hole (PR7 item 11): Hole Wizard #4 clearance drilled from the
    # underside (-Y normal disambiguates from the top face within 1.0 mm).
    screw_dia = blind_cut_dia_mm(HOLE_SPEC)
    wizard_holes(
        adapter,
        HOLE_SPEC,
        [[FOOT_END[0] - HOLE_FROM_END, FOOT_Y, PAD_Z]],
        (0.0, -1.0, 0.0),
        "foot screw hole (#4 clearance)",
        name="FootHole",
    )
    v_hole = math.pi * (screw_dia / 2.0) ** 2 * THICK
    volume -= v_hole
    volume_check(adapter, "foot hole", volume, 0.05 * v_hole)

    # O2 (Main, 2026-09-24) and #3778: hidden construction sketch of the
    # unmounted 52.319 mm free shape (PRESET_DEG further toward the strap),
    # shown as a phantom on the drawing via _drawing_hidden_sketches.
    check("create_sketch free form", adapter.create_sketch("Front"))
    free = _formed_path(adapter, FREE_PATH, prefix="Free", construction=True)
    ensure_fully_defined(adapter, "free-form sketch")
    check("exit_sketch free form", adapter.exit_sketch())
    name_last_feature(adapter, FREE_FORM_SKETCH)
    drive_jobs += free.apply(adapter, FREE_FORM_SKETCH)

    # Deferred drive equations, then re-check neutrality (each evaluates to
    # the as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven spring (equations neutral)", volume, 0.01 * VOLUME
    )

    # Manufacturing drawing support: the formed features that set the crest's
    # preload carry the one formed band, the rest of the profile and the
    # blank's cut features ride the title-block .XX row, and the pad's bend
    # relief a single MAX limit. The part authors the decimal places and the
    # drawing reads them back.
    for feature_name, dimension_names in FORMED_BANDED_DIMENSIONS.items():
        for name in sorted(dimension_names):
            set_dimension_symmetric_tolerance(
                adapter, feature_name, name, FORMED_TOLERANCE_MM, display_unit=UNIT
            )
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    _pad_relief_max_limit(adapter)

    # Hidden so no assembly instance renders it; the drawing shows it per view.
    blank_sketch(adapter, FREE_FORM_SKETCH)
    part_doc = _early_bound(adapter.currentModel, "IPartDoc")
    feature = _early_bound(part_doc.FeatureByName(FREE_FORM_SKETCH), "IFeature")
    if int(feature.Visible) != 1:  # swVisibilityStateHide
        raise RuntimeError(f"{FREE_FORM_SKETCH} still visible after BlankSketch")

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": DRAWING_NOTES,
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

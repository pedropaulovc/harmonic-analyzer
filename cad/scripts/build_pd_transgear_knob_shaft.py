r"""Build the integral finite-stock 48DP pinion knob shaft MHA-PD-08.

The pure source owns the actual stock-form master (``CUTTER_NUMBER``,
``TEETH`` teeth), printed-span-inverted tool setting, contact-critical
blank, D-core, conventional front neck, #8-32 stud, 6g6 running journal
and the journal's rear #2-56 blind tap (a native Hole Wizard feature) for
the MHA-PD-VN-71 cup screw. F and the chain stations are unchanged. Exact finite
gaps run straight at full depth through the whole face width; the stock
disk runs out in air over the neck, D-core and journal, so no generated-
profile shift, endcut or flat end-mill slot is modelled.

Driven tangent-span carriers use the same physical finite
contact curves. The running-journal datum and source-approved core controls
are saved on the native part. Local D-flat normal is -Y; the assembly owns
clocking of the complete collar/wheel/dowel stack to the phased shaft.

Every physical volume gate reads the actual single native solid. Authored
contracts and static binding audits are not a substitute for the final
source-SHA supervised farm build and drawing receipt.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_knob_shaft.py
"""

from __future__ import annotations

import math
import sys
from typing import Any

from _appearance import apply_material
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import _feature_by_name, name_last_feature
from _part_checks import report_mass_properties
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
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import set_dimension_bilateral_tolerance, set_dimension_symmetric_tolerance
from _drawing_prefix import set_dimension_prefix
from _simplified_part import save_simplified_part
from _sketch_circle import define_circle
from _document_units import apply_package_model_units
from _fit_deviations import deviations
from _gear import ToothedDisc
from _part_pmi import author_part_pmi
from _part_properties import part_drawing_unit
from _holes import blind_hole_volume_mm3, wizard_holes
from _visibility import blank_reference_geometry
from paper_drive_stock_native import (
    apply_span_limits,
    author_span,
    measure_one_solid_body_volume,
    pattern_stock_feature,
    placed_ground_curve,
    suppress_dimension_input,
)
from pd_transgear_knob_shaft_spec import (
    CORE_DIA,
    CORE_FLAT_FROM_AXIS,
    CORE_FRONT_FROM_F,
    CORE_ACTIVE_LENGTH,
    CORE_FLAT_CUT_END_Z,
    CORE_FLAT_TOOL_END_RADIUS,
    CORE_FLAT_TOOL_END_RADIUS_TOL_TYPE,
    CORE_FLAT_CUT_END_TOL_TYPE,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    FACE_WIDTH,
    FACE_WIDTH_BAND,
    FRONT_RELIEF_DIA,
    FRONT_RELIEF_DIA_BAND,
    FRONT_RELIEF_DIA_TOL_TYPE,
    FRONT_RELIEF_WIDTH,
    FRONT_CORNER_RADIUS,
    FRONT_CORNER_RADIUS_TOL_TYPE,
    GEOMETRIC_CONTROLS,
    JOURNAL_CORNER_RADIUS_MAX,
    JOURNAL_CORNER_RADIUS_TOL_TYPE,
    JOURNAL_DIA,
    JOURNAL_LENGTH,
    OUTSIDE_DIA_BAND,
    OUTSIDE_DIA,
    OVERALL_LENGTH,
    PINION_REAR_Z,
    PLAIN_CORE,
    PART_DATUMS,
    REAR_CHAMFER,
    REAR_CHAMFER_VOLUME,
    REAR_END_Z,
    REAR_TAP_DRILL_DEPTH,
    REAR_TAP_DRILL_DIA,
    REAR_TAP_SPEC,
    RELIEF_DIA,
    ROOT_DIA_MIN,
    ROOT_DIA_TOL_TYPE,
    ROOT_PREFIX,
    SPAN_DEVIATIONS,
    SPAN_NOMINAL,
    SPAN_PLACES,
    SPAN_PREFIX,
    SPAN_TEETH,
    STOCK_PROFILE,
    SURFACE_FINISHES,
    TEETH,
    THREAD_BLANK_DIA,
    THREAD_END_Z,
    TIP_CHAMFER,
    TIP_STATION,
    TIP_Z,
    TOOTH_SPACE_CALLOUT,
    TOOTH_SPACE_CALLOUT_PROPERTY,
    UNIT,
    expected_volume_bounds_mm3,
)

PART_NAME = "pd-transgear-knob-shaft"
MATERIAL = "Plain Carbon Steel"  # contract §1.1: steel, made

_R_CORE = CORE_DIA / 2.0
_R_RELIEF = RELIEF_DIA / 2.0
_R_BLANK = THREAD_BLANK_DIA / 2.0
_R_JOURNAL = JOURNAL_DIA / 2.0
_R_NECK = FRONT_RELIEF_DIA / 2.0

# Actual nominal quarter-tori, not an approximate shoulder-volume allowance.
V_FRONT_CORNERS = 2.0 * math.pi * (
    (2.0 - math.pi / 2.0) * _R_NECK * FRONT_CORNER_RADIUS**2
    + (5.0 / 3.0 - math.pi / 2.0) * FRONT_CORNER_RADIUS**3
)
V_STUD = (
    math.pi * _R_NECK**2 * FRONT_RELIEF_WIDTH
    + math.pi * _R_CORE**2 * CORE_ACTIVE_LENGTH
    + V_FRONT_CORNERS
    + math.pi * _R_RELIEF**2 * (PLAIN_CORE - CORE_FRONT_FROM_F)
    + math.pi * _R_BLANK**2 * (TIP_STATION - PLAIN_CORE)
    - math.pi * TIP_CHAMFER**2 * (_R_BLANK - TIP_CHAMFER / 3.0)
)
# The journal with its sketched .015 X 45° rear chamfer and its root's
# quarter-torus at the pinion's rear face.
V_JOURNAL_ROOT = 2.0 * math.pi * (
    (1.0 - math.pi / 4.0) * _R_JOURNAL * JOURNAL_CORNER_RADIUS_MAX**2
    + (5.0 / 6.0 - math.pi / 4.0) * JOURNAL_CORNER_RADIUS_MAX**3
)
V_JOURNAL = (
    math.pi * _R_JOURNAL**2 * JOURNAL_LENGTH - REAR_CHAMFER_VOLUME + V_JOURNAL_ROOT
)




def _create_sketch(adapter: Any, plane: str, label: str) -> None:
    check(f"create_sketch {label}", adapter.create_sketch(plane))
    suppress_dimension_input(adapter)


def _native_volume_check(
    adapter: Any, label: str, lower: float, upper: float, allowance: float
) -> float:
    """A paid interval on one true native solid, never an adapter fallback."""
    if not (
        all(math.isfinite(value) for value in (lower, upper, allowance))
        and 0.0 < lower <= upper
        and allowance >= 0.0
    ):
        raise ValueError(f"{label}: invalid native volume bounds")
    expected = (lower + upper) / 2.0
    actual = measure_one_solid_body_volume(adapter)
    tolerance = (upper - lower) / 2.0 + allowance
    if abs(actual - expected) > tolerance:
        raise RuntimeError(
            f"{label}: native solid {actual:.9f} mm^3 outside "
            f"{lower:.9f}..{upper:.9f} with paid allowance {allowance:.9f}"
        )
    return actual


def _straight_stock_gaps(
    adapter: Any, drive_jobs: list[tuple[str, str]]
) -> ToothedDisc:
    """The actual blank and exact straight finite pass through the whole face."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    radius = STOCK_PROFILE.blank_radius_mm
    blank_volume = math.pi * radius**2 * FACE_WIDTH
    _create_sketch(adapter, "Front", "gear blank")
    define_circle(adapter, 0.0, 0.0, radius, "knob stock blank")
    ensure_fully_defined(adapter, "knob stock blank")
    check("exit_sketch gear blank", adapter.exit_sketch())
    name_last_feature(adapter, "GearBlankProfile")
    drive_jobs.append(
        (name_dimensions(adapter, "GearBlankProfile", ["BlankDia"])[0], '"OutsideDia"')
    )
    check(
        "extrude native stock blank",
        adapter.create_extrusion(
            ExtrusionParameters(
                depth=FACE_WIDTH,
                end_condition="Blind",
                reverse_direction=False,
                both_directions=False,
            )
        ),
    )
    name_last_feature(adapter, "GearBlank")
    drive_jobs.append(
        (name_dimensions(adapter, "GearBlank", ["FaceWidth"])[0], '"FaceWidth"')
    )
    _native_volume_check(
        adapter, "stock blank", blank_volume, blank_volume, 0.005 * blank_volume
    )

    _create_sketch(adapter, "Front", "finite straight stock gap")
    # Main's cut_tooth_gap order (flanks first), FIXed as created.
    segments = STOCK_PROFILE.cut_order_native_segments(clearance_radius_mm=radius + 1.0)
    curves = [placed_ground_curve(adapter, segment, math.pi / TEETH) for segment in segments]
    ensure_fully_defined(
        adapter,
        "finite straight stock gap",
        fix_entities=curves,
        allow_fix_escalation=True,
    )
    check("exit_sketch straight stock gap", adapter.exit_sketch())
    name_last_feature(adapter, "StraightToothProfile")
    check(
        "cut actual finite stock gap",
        adapter.create_cut_extrude(ExtrusionParameters(depth=FACE_WIDTH)),
    )
    name_last_feature(adapter, "StraightToothGap")
    drive_jobs.append(
        (name_dimensions(adapter, "StraightToothGap", ["StraightCutDepth"])[0], '"FaceWidth"')
    )
    one_gap = STOCK_PROFILE.gap_area_mm2 * FACE_WIDTH
    area_error = STOCK_PROFILE.gap_area_error_bound_mm2 * FACE_WIDTH
    _native_volume_check(
        adapter, "finite stock gap seed",
        blank_volume - one_gap - area_error,
        blank_volume - one_gap + area_error,
        1.0,
    )
    pattern = pattern_stock_feature(adapter, "StraightToothGap", TEETH, "StraightToothPattern")
    expected = blank_volume - TEETH * one_gap
    volume = _native_volume_check(
        adapter, f"finite {TEETH}-gap straight pattern",
        expected - TEETH * area_error, expected + TEETH * area_error, 0.01 * expected,
    )
    return ToothedDisc(volume, ("StraightToothGap", pattern))


def _native_arc(adapter: Any, label: str, *points: float) -> str:
    """Exact CCW circular geometry; dispatch absence is not truthiness."""
    raw_manager = adapter.currentSketchManager
    if raw_manager is None:
        raise RuntimeError(f"{label}: no native sketch manager")
    manager = _early_bound(raw_manager, "ISketchManager")
    cx, cy, sx, sy, ex, ey = (value / 1000.0 for value in points)
    arc = manager.CreateArc(cx, cy, 0.0, sx, sy, 0.0, ex, ey, 0.0, 1)
    if arc is None:
        raise RuntimeError(f"{label}: CreateArc returned no native circular segment")
    return adapter._register_sketch_entity("Arc", arc)




def _as_construction(adapter: Any, line: str) -> None:
    raw = adapter._sketch_entities[line]
    if raw is None:
        raise RuntimeError(f"{line}: no native construction segment")
    segment = _early_bound(raw, "ISketchSegment")
    segment.ConstructionGeometry = True
    if segment.ConstructionGeometry is not True:
        raise RuntimeError(f"{line}: failed to become construction geometry")


def _stud_profile(adapter: Any) -> list[tuple[str, str]]:
    """The revolve in front of F.  Right sketch (u, v) maps to model (-Z, Y),
    so the stud (model z < 0) lies at positive u."""
    profile = SketchDims()
    _create_sketch(adapter, "Right", "stud")
    set_sketch_direct_db(adapter, True)
    axis = check(
        "stud axis centerline", adapter.add_centerline(0.0, 0.0, TIP_STATION, 0.0)
    )
    # Two real tangent quarter-circle neck corners are part of the turned
    # profile. Their exact revolution is the pure source's quarter-tori.
    radius = FRONT_CORNER_RADIUS
    (front_face,) = add_line_chain(
        adapter, [(0.0, 0.0), (0.0, _R_NECK + radius)], close=False
    )
    front_corner = _native_arc(
        adapter, "front neck corner",
        radius, _R_NECK + radius, 0.0, _R_NECK + radius, radius, _R_NECK,
    )
    (neck_floor,) = add_line_chain(
        adapter,
        [(radius, _R_NECK), (FRONT_RELIEF_WIDTH - radius, _R_NECK)],
        close=False,
    )
    core_corner = _native_arc(
        adapter, "core neck corner",
        FRONT_RELIEF_WIDTH - radius, _R_NECK + radius,
        FRONT_RELIEF_WIDTH - radius, _R_NECK,
        FRONT_RELIEF_WIDTH, _R_NECK + radius,
    )
    (
        neck_step, core, core_step, relief, thread_end,
        blank, chamfer, tip_face, axis_edge,
    ) = add_line_chain(
        adapter,
        [
            (FRONT_RELIEF_WIDTH, _R_NECK + radius),
            (FRONT_RELIEF_WIDTH, _R_CORE),
            (CORE_FRONT_FROM_F, _R_CORE),
            (CORE_FRONT_FROM_F, _R_RELIEF),
            (PLAIN_CORE, _R_RELIEF),
            (PLAIN_CORE, _R_BLANK),
            (TIP_STATION - TIP_CHAMFER, _R_BLANK),
            (TIP_STATION, _R_BLANK - TIP_CHAMFER),
            (TIP_STATION, 0.0),
            (0.0, 0.0),
        ],
        close=False,
    )
    outside = check(
        "tooth-tip blank witness",
        adapter.add_line(0.0, OUTSIDE_DIA / 2.0, -FACE_WIDTH, OUTSIDE_DIA / 2.0),
    )
    # Construction witness for the controlled overall length: from the tip
    # face's top corner back to the rear end face's station.
    overall = check(
        "overall-length witness",
        adapter.add_line(
            TIP_STATION,
            _R_BLANK - TIP_CHAMFER,
            -REAR_END_Z,
            _R_BLANK - TIP_CHAMFER,
        ),
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, outside)
    _as_construction(adapter, overall)
    for line, relation in (
        (front_face, "vertical"),
        (neck_floor, "horizontal"),
        (neck_step, "vertical"),
        (core, "horizontal"),
        (core_step, "vertical"),
        (relief, "horizontal"),
        (thread_end, "vertical"),
        (blank, "horizontal"),
        (tip_face, "vertical"),
        (axis_edge, "horizontal"),
        (outside, "horizontal"),
        (overall, "horizontal"),
    ):
        check(
            f"stud profile {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    for first, second in (
        (front_face, front_corner), (front_corner, neck_floor),
        (neck_floor, core_corner), (core_corner, neck_step),
    ):
        check(
            "tangent physical neck corner",
            adapter.add_sketch_constraint(first, second, "tangent"),
        )
    check(
        "equal physical neck radii",
        adapter.add_sketch_constraint(front_corner, core_corner, "equal"),
    )
    check(
        "dimension physical front corner",
        adapter.add_sketch_dimension(front_corner, None, "radial", FRONT_CORNER_RADIUS),
    )
    profile.record("FrontCornerRadius", '"FrontCornerRadius"')
    check(
        "tip witness starts at F",
        adapter.add_sketch_constraint(
            f"{outside}.start", "origin", "vertical_points"
        ),
    )
    check(
        "overall witness starts at the tip face",
        adapter.add_sketch_constraint(
            f"{overall}.start", f"{chamfer}.end", "coincident"
        ),
    )
    anchor_point_to_origin(
        adapter, f"{front_face}.start", 0.0, 0.0, "stud profile at F"
    )
    dimension_between(
        adapter,
        f"{tip_face}.end",
        "origin",
        "horizontal_distance",
        TIP_STATION,
        "stud TipStation",
    )
    profile.record("TipStation", '"TipStation"')
    dimension_between(
        adapter,
        f"{chamfer}.start",
        f"{chamfer}.end",
        "horizontal_distance",
        TIP_CHAMFER,
        "stud TipChamfer",
    )
    profile.record("TipChamfer", '"TipChamfer"')
    dimension_between(
        adapter,
        f"{chamfer}.start",
        f"{chamfer}.end",
        "vertical_distance",
        TIP_CHAMFER,
        "stud tip chamfer rise",
    )
    profile.record("TipChamferRise", '"TipChamfer"')
    # The stud chucking's lengths run from its faced tip (rule 11): F
    # (TipStation, above), the core's front and the thread's end.  The neck's
    # width is its groove's own size beside F.
    for name, line, value, expr in (
        ("CoreFromTip", core_step, TIP_STATION - CORE_FRONT_FROM_F, '"TipStation" - "CoreFront"'),
        ("ThreadEndFromTip", thread_end, TIP_STATION - PLAIN_CORE, '"TipStation" - "PlainCore"'),
    ):
        dimension_between(
            adapter,
            f"{line}.start",
            f"{tip_face}.end",
            "horizontal_distance",
            value,
            f"stud {name}",
        )
        profile.record(name, expr)
    dimension_between(
        adapter,
        f"{neck_step}.start",
        "origin",
        "horizontal_distance",
        FRONT_RELIEF_WIDTH,
        "stud FrontReliefWidth",
    )
    profile.record("FrontReliefWidth", '"FrontReliefWidth"')
    dimension_between(
        adapter,
        f"{outside}.start",
        f"{outside}.end",
        "horizontal_distance",
        FACE_WIDTH,
        "tooth-tip witness span",
    )
    profile.record("BlankSpan", '"FaceWidth"')
    dimension_between(
        adapter,
        f"{overall}.start",
        f"{overall}.end",
        "horizontal_distance",
        OVERALL_LENGTH,
        "overall-length witness span",
    )
    profile.record("OverallLength", '"TipStation" + "FaceWidth" + "JournalLength"')
    for name, target, xy in (
        ("CoreDia", core, ((FRONT_RELIEF_WIDTH + CORE_FRONT_FROM_F) / 2.0, _R_CORE + 5.0)),
        ("FrontReliefDia", neck_floor, (FRONT_RELIEF_WIDTH / 2.0, _R_NECK + 5.0)),
        ("ReliefDia", relief, ((CORE_FRONT_FROM_F + PLAIN_CORE) / 2.0, _R_RELIEF + 5.0)),
        (
            "ThreadBlankDia",
            blank,
            ((PLAIN_CORE + TIP_STATION) / 2.0, _R_BLANK + 5.0),
        ),
        (
            "OutsideDia",
            f"{outside}.start",
            (-FACE_WIDTH / 2.0, OUTSIDE_DIA / 2.0 + 5.0),
        ),
    ):
        add_diametric_linear_dimension(adapter, axis, target, xy, name)
        profile.record(name, f'"{name}"')
    ensure_fully_defined(adapter, "stud sketch")
    check("exit_sketch stud", adapter.exit_sketch())
    name_last_feature(adapter, "StudProfile")
    jobs = profile.apply(adapter, "StudProfile")
    _revolve_profile(adapter, "stud", "Stud")
    return jobs


def _revolve_profile(adapter: Any, label: str, feature: str) -> None:
    """Main's adapter revolve about the just-closed sketch's one centerline."""
    from solidworks_mcp.adapters.base import RevolveParameters

    check(
        f"revolve {label}",
        adapter.create_revolve(RevolveParameters(angle=360.0)),
    )
    name_last_feature(adapter, feature)


def _cut_core_flat(
    adapter: Any, drive_jobs: list[tuple[str, str]], volume: float
) -> float:
    """Mill the local -Y D face; the signed physical tool end stays before F."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    end = -CORE_FLAT_CUT_END_Z
    radius = CORE_FLAT_TOOL_END_RADIUS
    floor = -CORE_FLAT_FROM_AXIS
    bottom = -CORE_DIA  # closure is wholly outside the turned body
    dims = SketchDims()
    _create_sketch(adapter, "Right", "D core flat")
    set_sketch_direct_db(adapter, True)
    bottom_edge, core_end, flat = add_line_chain(
        adapter,
        [(end, bottom), (CORE_FRONT_FROM_F, bottom),
         (CORE_FRONT_FROM_F, floor), (end + radius, floor)],
        close=False,
    )
    corner = _native_arc(
        adapter, "signed physical flat-tool end",
        end + radius, floor - radius, end + radius, floor, end, floor - radius,
    )
    (tool_end,) = add_line_chain(
        adapter, [(end, floor - radius), (end, bottom)], close=False
    )
    set_sketch_direct_db(adapter, False)
    for segment, relation in (
        (bottom_edge, "horizontal"), (core_end, "vertical"),
        (flat, "horizontal"), (tool_end, "vertical"),
    ):
        check(
            f"flat profile {relation}",
            adapter.add_sketch_constraint(segment, None, relation),
        )
    for segment in (flat, tool_end):
        check(
            "tangent physical flat-tool corner",
            adapter.add_sketch_constraint(segment, corner, "tangent"),
        )
    dimension_between(
        adapter, f"{flat}.start", "origin", "vertical_distance",
        CORE_FLAT_FROM_AXIS, "actual D flat plane",
    )
    dims.record("FlatToAxis", '"CoreFlat"')
    dimension_between(
        adapter, f"{core_end}.start", "origin", "horizontal_distance",
        CORE_FRONT_FROM_F, "flat front shoulder station",
    )
    dims.record("FlatCoreFront", '"CoreFront"')
    # Anchored at the tool end's lower tangent point, not its far closure
    # corner, so Detail B's fence holds both of FlatEnd's references.
    dimension_between(
        adapter, f"{tool_end}.start", "origin", "horizontal_distance",
        end, "signed physical tool end station",
    )
    dims.record("FlatEnd", '"FlatEnd"')
    dimension_between(
        adapter, f"{bottom_edge}.start", "origin", "vertical_distance",
        -bottom, "flat closure outside body",
    )
    dims.record("FlatClosure", '"CoreDia"')
    check(
        "actual physical flat-tool corner radius",
        adapter.add_sketch_dimension(corner, None, "radial", radius),
    )
    dims.record("FlatToolRadius")
    ensure_fully_defined(adapter, "physical D-flat tool profile")
    check("exit_sketch D core flat", adapter.exit_sketch())
    name_last_feature(adapter, "CoreFlatProfile")
    drive_jobs.extend(dims.apply(adapter, "CoreFlatProfile"))
    check(
        "cut actual solid D core",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=CORE_DIA, both_directions=True)
        ),
    )
    name_last_feature(adapter, "CoreFlat")
    r = CORE_DIA / 2.0
    h = CORE_FLAT_FROM_AXIS
    removed = (r**2 * math.acos(h / r) - h * math.sqrt(r**2 - h**2)) * CORE_ACTIVE_LENGTH
    return _native_volume_check(
        adapter, "actual D circular-segment removal", volume - removed, volume - removed,
        0.005 * removed,
    )


# The flat's printed distance from the axis rides a hidden Front-plane
# reference sketch (drawing-simplicity-policy.md's reference-sketch
# allowance) so it prints in the end view from the tip, where the flat shows
# true.  CoreFlatProfile's own FlatToAxis lies in the Right plane and prints
# only in the side view, where the flat stands edge-on beside the thread
# (machinist review r7: its line ran over the #8-32 thread, level with the
# thread's lower edge).  One construction line runs along the flat from
# under the axis to a witness station 0.85 of the half-chord out on model
# -X, which the tip-end view shows on the right.
_FLAT_HALF_CHORD = math.sqrt(_R_CORE**2 - CORE_FLAT_FROM_AXIS**2)
FLAT_WITNESS_STATION = 0.85 * _FLAT_HALF_CHORD


def _flat_end_view_reference(adapter: Any) -> list[tuple[str, str]]:
    """The printed FlatToAxis, driven by the same ``CoreFlat`` global as the cut."""
    dims = SketchDims()
    floor = -CORE_FLAT_FROM_AXIS
    _create_sketch(adapter, "Front", "D flat end-view reference")
    set_sketch_direct_db(adapter, True)
    flat = check(
        "D flat reference line",
        adapter.add_centerline(-FLAT_WITNESS_STATION, floor, 0.0, floor),
    )
    set_sketch_direct_db(adapter, False)
    check(
        "D flat reference horizontal",
        adapter.add_sketch_constraint(flat, None, "horizontal"),
    )
    check(
        "D flat reference under the axis",
        adapter.add_sketch_constraint(f"{flat}.end", "origin", "vertical_points"),
    )
    dimension_between(
        adapter,
        f"{flat}.start",
        "origin",
        "horizontal_distance",
        FLAT_WITNESS_STATION,
        "D flat witness station",
    )
    dims.record("FlatWitnessStation")
    dimension_between(
        adapter,
        f"{flat}.start",
        "origin",
        "vertical_distance",
        CORE_FLAT_FROM_AXIS,
        "printed D flat from axis",
    )
    dims.record("FlatToAxis", '"CoreFlat"')
    ensure_fully_defined(adapter, "D flat end-view reference")
    check("exit_sketch D flat end-view reference", adapter.exit_sketch())
    name_last_feature(adapter, "CoreFlatReference")
    jobs = dims.apply(adapter, "CoreFlatReference")
    # Saved hidden so no part image or assembly renders it (#880); the
    # drawing shows it in its tip-end view only (_drawing_hidden_sketches).
    blank_reference_sketches(adapter, ("CoreFlatReference",))
    return jobs


def _root_profile(adapter: Any) -> list[tuple[str, str]]:
    """The root envelope's MIN as a construction circle on F (Front plane).

    The straight gaps run through the whole face, so the view from the tip
    shows their floors at F, and a Front-plane diameter imports there (the
    feed pinion's RootProfile).  Construction only: the volume is unchanged.
    """
    dims = SketchDims()
    _create_sketch(adapter, "Front", "root minimum")
    circle = define_circle(
        adapter,
        0.0,
        0.0,
        ROOT_DIA_MIN / 2.0,
        "root minimum",
        dims=dims,
        names=(None, None, "RootDia"),
        drives=(None, None, '"RootDia"'),
    )
    _as_construction(adapter, circle)
    ensure_fully_defined(adapter, "root sketch")
    check("exit_sketch root", adapter.exit_sketch())
    name_last_feature(adapter, "RootProfile")
    jobs = dims.apply(adapter, "RootProfile")
    # A standalone sketch saves shown and renders in every assembly; the
    # drawing still imports its dimension from the hidden sketch.
    blank_reference_sketches(adapter, ("RootProfile",))
    return jobs


def _apply_single_limit(
    adapter: Any, feature: str, name: str, limit: float, tolerance_type: int
) -> None:
    """Leave a dimension that prints as a single MAX or MIN with no native
    tolerance: the modelled value IS the limit and the sheet sets the limit
    word as its suffix (swTolMAX / swTolMIN print a lowercase "max." /
    "min."; build_pd_transgear_knob_bush._shoulder_root_max_limit)."""
    _, dimension = _named_dimension(adapter, feature, name)
    if not math.isclose(float(dimension.SystemValue) * 1000.0, limit, abs_tol=1e-6):
        raise RuntimeError(f"{name}: the modelled value is not the printed limit")
    raw_tolerance = dimension.Tolerance
    if raw_tolerance is None:
        raise RuntimeError(f"{name}: no native tolerance")
    tolerance = _early_bound(raw_tolerance, "IDimensionTolerance")
    tolerance.Type = tolerance_type
    if int(tolerance.Type) != tolerance_type:
        raise RuntimeError(f"{name}: single-limit tolerance type readback changed")


def _apply_root_min(adapter: Any) -> None:
    """RootDia is its MIN: the circle IS the limit and no deviation is
    authored."""
    _apply_single_limit(adapter, "RootProfile", "RootDia", ROOT_DIA_MIN, ROOT_DIA_TOL_TYPE)


def _apply_native_limits(
    adapter: Any, feature: str, name: str, nominal: float,
    band: tuple[float, float], tolerance_type: int,
) -> None:
    """Print an actual driving feature dimension as lower/upper LIMITS."""
    lower, upper = deviations(band)
    set_dimension_bilateral_tolerance(adapter, feature, name, lower, upper, display_unit=UNIT)
    _, dimension = _named_dimension(adapter, feature, name)
    if not math.isclose(float(dimension.SystemValue) * 1000.0, nominal, abs_tol=1e-6):
        raise RuntimeError(f"{name}: actual controlled feature nominal changed")
    raw_tolerance = dimension.Tolerance
    if raw_tolerance is None:
        raise RuntimeError(f"{name}: no native tolerance")
    tolerance = _early_bound(raw_tolerance, "IDimensionTolerance")
    tolerance.Type = tolerance_type
    if int(tolerance.Type) != tolerance_type or not (
        math.isclose(float(tolerance.GetMinValue()) * 1000.0, lower, abs_tol=1e-9)
        and math.isclose(float(tolerance.GetMaxValue()) * 1000.0, upper, abs_tol=1e-9)
    ):
        raise RuntimeError(f"{name}: native LIMITS readback changed")


def _apply_neck_and_flat_limits(adapter: Any) -> None:
    _apply_native_limits(
        adapter,
        "StudProfile",
        "FrontReliefDia",
        FRONT_RELIEF_DIA,
        FRONT_RELIEF_DIA_BAND,
        FRONT_RELIEF_DIA_TOL_TYPE,
    )
    _apply_single_limit(
        adapter, "StudProfile", "FrontCornerRadius", FRONT_CORNER_RADIUS,
        FRONT_CORNER_RADIUS_TOL_TYPE,
    )
    _apply_single_limit(
        adapter, "JournalProfile", "JournalCornerRadius", JOURNAL_CORNER_RADIUS_MAX,
        JOURNAL_CORNER_RADIUS_TOL_TYPE,
    )
    _apply_single_limit(
        adapter, "CoreFlatProfile", "FlatEnd", -CORE_FLAT_CUT_END_Z,
        CORE_FLAT_CUT_END_TOL_TYPE,
    )
    _apply_single_limit(
        adapter, "CoreFlatProfile", "FlatToolRadius", CORE_FLAT_TOOL_END_RADIUS,
        CORE_FLAT_TOOL_END_RADIUS_TOL_TYPE,
    )


def _journal_profile(adapter: Any) -> list[tuple[str, str]]:
    """The source-owned 6g6 journal behind the actual rear tooth ends, its
    root at the pinion's rear face a tangent arc at R.004 MAX (the thrust
    ring's seat) and its rear edge chamfered .015 X 45° in the sketch, as the
    stud's TipChamfer is; its axial leg (RearChamferSize) is marked and
    prints under the rear end."""
    profile = SketchDims()
    _create_sketch(adapter, "Right", "journal")
    set_sketch_direct_db(adapter, True)
    axis = check(
        "journal axis centerline",
        adapter.add_centerline(-PINION_REAR_Z, 0.0, -REAR_END_Z, 0.0),
    )
    corner = JOURNAL_CORNER_RADIUS_MAX
    shoulder_top = (-PINION_REAR_Z, _R_JOURNAL + corner)
    journal_start = (-(PINION_REAR_Z + corner), _R_JOURNAL)
    (shoulder,) = add_line_chain(
        adapter, [(-PINION_REAR_Z, 0.0), shoulder_top], close=False
    )
    # CCW from the journal (270 deg) to the rear tooth face (360 deg).
    root = _native_arc(
        adapter, "journal root corner",
        -(PINION_REAR_Z + corner), _R_JOURNAL + corner, *journal_start, *shoulder_top,
    )
    points = [
        journal_start,
        (-(REAR_END_Z - REAR_CHAMFER), _R_JOURNAL),
        (-REAR_END_Z, _R_JOURNAL - REAR_CHAMFER),
        (-REAR_END_Z, 0.0),
        (-PINION_REAR_Z, 0.0),
    ]
    journal, chamfer, rear_face, axis_edge = add_line_chain(adapter, points, close=False)
    set_sketch_direct_db(adapter, False)
    for line, relation in (
        (shoulder, "vertical"),
        (journal, "horizontal"),
        (rear_face, "vertical"),
        (axis_edge, "horizontal"),
    ):
        check(
            f"journal {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    for first, second in ((shoulder, root), (root, journal)):
        check(
            "tangent physical journal root",
            adapter.add_sketch_constraint(first, second, "tangent"),
        )
    anchor_point_to_origin(
        adapter, f"{shoulder}.start", -PINION_REAR_Z, 0.0, "journal at the rear teeth"
    )
    profile.record("ProfileStart", '"FaceWidth"')
    check(
        "dimension physical journal root",
        adapter.add_sketch_dimension(root, None, "radial", corner),
    )
    profile.record("JournalCornerRadius", '"JournalCornerRadius"')
    # The journal's length from the rear tooth face to the rear FACE, past
    # the chamfer.
    dimension_between(
        adapter,
        f"{shoulder}.end",
        f"{rear_face}.start",
        "horizontal_distance",
        JOURNAL_LENGTH,
        "journal JournalLength",
    )
    profile.record("JournalLength", '"JournalLength"')
    add_diametric_linear_dimension(
        adapter,
        axis,
        journal,
        (-(PINION_REAR_Z + REAR_END_Z) / 2.0, _R_JOURNAL + 5.0),
        "JournalDia",
    )
    profile.record("JournalDia", '"JournalDia"')
    # The chamfer's axial leg; its radial leg equals it by equation: 45
    # degrees.
    dimension_between(
        adapter,
        f"{chamfer}.start",
        f"{chamfer}.end",
        "horizontal_distance",
        REAR_CHAMFER,
        "journal RearChamferSize",
    )
    profile.record("RearChamferSize", '"RearChamferSize"')
    dimension_between(
        adapter,
        f"{chamfer}.start",
        f"{chamfer}.end",
        "vertical_distance",
        REAR_CHAMFER,
        "journal rear chamfer rise",
    )
    profile.record("RearChamferRise", '"RearChamferSize"')
    ensure_fully_defined(adapter, "journal sketch")
    check("exit_sketch journal", adapter.exit_sketch())
    name_last_feature(adapter, "JournalProfile")
    jobs = profile.apply(adapter, "JournalProfile")
    _revolve_profile(adapter, "journal", "Journal")
    return jobs




def build(adapter: Any) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    # Linear globals retain an explicit mm suffix in the inch source model.
    # The finite tooth master is literal source geometry, not an editable x.
    for name, value in (
        ("FaceWidth", FACE_WIDTH),
        ("OutsideDia", OUTSIDE_DIA),
        ("RootDia", ROOT_DIA_MIN),
        ("CoreDia", CORE_DIA),
        ("CoreFront", CORE_FRONT_FROM_F),
        ("FrontReliefDia", FRONT_RELIEF_DIA),
        ("FrontReliefWidth", FRONT_RELIEF_WIDTH),
        ("FrontCornerRadius", FRONT_CORNER_RADIUS),
        ("JournalCornerRadius", JOURNAL_CORNER_RADIUS_MAX),
        ("CoreFlat", CORE_FLAT_FROM_AXIS),
        ("FlatEnd", -CORE_FLAT_CUT_END_Z),
        ("ReliefDia", RELIEF_DIA),
        ("PlainCore", PLAIN_CORE),
        ("ThreadBlankDia", THREAD_BLANK_DIA),
        ("TipStation", TIP_STATION),
        ("TipChamfer", TIP_CHAMFER),
        ("JournalDia", JOURNAL_DIA),
        ("JournalLength", JOURNAL_LENGTH),
        ("RearChamferSize", REAR_CHAMFER),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []
    disc = _straight_stock_gaps(adapter, drive_jobs)
    volume = disc.volume
    _feature_by_name(adapter, "Axis1")  # retained assembly mate axis

    drive_jobs += _stud_profile(adapter)
    volume = _native_volume_check(
        adapter, "actual neck core relief and stud", volume + V_STUD, volume + V_STUD,
        0.005 * V_STUD,
    )
    volume = _cut_core_flat(adapter, drive_jobs, volume)

    drive_jobs += _journal_profile(adapter)
    volume = _native_volume_check(
        adapter, "actual running journal", volume + V_JOURNAL, volume + V_JOURNAL,
        0.005 * V_JOURNAL,
    )

    # The rear #2-56 tap on the axis, from the rear face inward (its outward
    # normal is +Z): the native Hole Wizard drill, thread and depths the
    # drawing's callout reads.
    tap = wizard_holes(
        adapter,
        REAR_TAP_SPEC,
        [[0.0, 0.0, REAR_END_Z]],
        (0.0, 0.0, 1.0),
        f"knob shaft rear ({REAR_TAP_SPEC.size} blind)",
        name="RearTap",
        expect_dia_mm=REAR_TAP_DRILL_DIA,
        placement_dims=[((None, None), (None, None))],
    )
    if abs(tap.depth_mm - REAR_TAP_DRILL_DEPTH) > 0.005:
        raise RuntimeError(
            f"knob shaft rear tap drill depth {tap.depth_mm:.3f} != "
            f"{REAR_TAP_DRILL_DEPTH:.3f} mm"
        )
    drive_jobs += tap.placement_drive_jobs
    v_tap = blind_hole_volume_mm3(tap.hole_dia_mm, tap.depth_mm)
    volume = _native_volume_check(
        adapter, "rear blind tap", volume - v_tap, volume - v_tap, 0.02 * v_tap,
    )

    # Both cutter terminals are genuinely empty by the pure envelope proofs:
    # the run-out clears the neck and D-core at F and the journal at the rear.
    author_span(adapter, STOCK_PROFILE, SPAN_TEETH, places=SPAN_PLACES, unit=UNIT)
    drive_jobs += _flat_end_view_reference(adapter)
    drive_jobs += _root_profile(adapter)

    stations = (
        ("PinionRear", PINION_REAR_Z, '"FaceWidth"'),
        ("RearFace", REAR_END_Z, '"FaceWidth" + "JournalLength"'),
        ("ThreadEnd", THREAD_END_Z, '"PlainCore"'),
        ("StudTip", TIP_Z, '"TipStation"'),
    )
    for plane, offset, expr in stations:
        check(
            f"create_plane {plane}",
            adapter.create_plane(
                CreatePlaneParameters(mode="offset", base_plane="Front Plane", offset=offset)
            ),
        )
        name_last_feature(adapter, plane)
        drive_jobs.append((name_dimensions(adapter, plane, [f"{plane}Offset"])[0], expr))
    blank_reference_geometry(adapter, tuple((plane, "PLANE") for plane, _, _ in stations))

    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    _native_volume_check(
        adapter, "neutral source equations", volume, volume, 0.005 * V_JOURNAL
    )
    lower_volume, upper_volume = expected_volume_bounds_mm3()
    _native_volume_check(
        adapter, "complete finite-stock shaft source oracle",
        lower_volume, upper_volume, 0.005 * V_JOURNAL,
    )

    # The 15T's face width: a disc-cluster stack term at the cluster's band.
    set_dimension_symmetric_tolerance(
        adapter, "GearBlank", "FaceWidth", FACE_WIDTH_BAND, display_unit=UNIT
    )
    # The D-core and its flat are made to fit MHA-PD-22 (sheet note 2): both
    # print as REF, so neither carries a native band (the spec's
    # CORE_DIA_BAND and CORE_FLAT_BAND are analysis numbers).
    set_dimension_bilateral_tolerance(
        adapter, "StudProfile", "OutsideDia", *deviations(OUTSIDE_DIA_BAND), display_unit=UNIT
    )
    _apply_neck_and_flat_limits(adapter)
    apply_span_limits(
        adapter, nominal_mm=SPAN_NOMINAL, deviations=SPAN_DEVIATIONS,
        places=SPAN_PLACES, prefix=SPAN_PREFIX, unit=UNIT,
    )
    _apply_root_min(adapter)
    set_dimension_prefix(adapter, "RootProfile", "RootDia", ROOT_PREFIX)

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_part_pmi(
        adapter, datums=PART_DATUMS, controls=GEOMETRIC_CONTROLS,
        surface_finishes=SURFACE_FINISHES,
    )
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {TOOTH_SPACE_CALLOUT_PROPERTY: TOOTH_SPACE_CALLOUT},
    )
    return save_simplified_part(adapter, PART_NAME, disc.tooth_features)


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Reproduction script: translational-gearing feed-pinion sleeve (book ch. 23).

The independent feed stage has 12 teeth and a finite standard 32DP PA20
stock #8 master translated rigidly, not a generated profile shift. The
teeth mesh the matching platen rack and are integral with the rear end of
one turned steel sleeve (MHA-PD-10), running on the MHA-PD-23 pin's 1/8
shank. Ahead of the teeth, the Ø.313 boss carries the brass hub and drives
it through its D-flat; the hub's spigot seats on the step.  The part builds
in an inch document (#290); the model keeps millimetre globals.

Layout: origin at the sleeve's rear face, +Z toward the machine front.
The actual finite gap is cut straight only to FULL_DEPTH. Behind that
station, a revolved finite ground-form cutter envelope leaves partial-depth
gaps to the step; neither an ideal full-face tooth nor a flat run-out slot
stands in for the physical cutting envelope. The bore, flat and oil hole
retain their station owners. A driven span between genuine finite-flank
contacts carries the tooth-thickness inspection limits. Datums: ``Front Plane``
is the rear face (``RearFace``);
``GearFace`` (the step face the hub seats on) and ``FlatEndFace`` are offset
planes; ``Axis1`` is the tooth pattern's Top x Right axis.  The flat's
distance from the axis prints from the hidden ``FlatReference`` sketch on the
Front plane, in the nose view where the flat shows as a chord.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_feed_pinion.py
"""

from __future__ import annotations

import math
import sys
from typing import Any

import _telemetry
from _appearance import apply_material
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import _feature_by_name, name_last_feature
from _part_checks import report_mass_properties
from _part_properties import part_drawing_unit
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
from _sketch_circle import define_circle
from _drawing_precision import (
    _named_dimension,
    _named_dimensions,
    apply_drawing_precision,
)
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_tolerances import (
    _set_tolerance_precision,
    set_dimension_bilateral_tolerance,
    set_dimension_symmetric_tolerance,
)
from _simplified_part import save_simplified_part
from _gear import ToothedDisc, pattern_about_z
from _holes import cross_hole_volume_mm3
from _part_pmi import author_part_pmi
from _visibility import blank_reference_geometry
from paper_drive_stock_native import (
    apply_span_limits,
    author_cutter_endcut,
    author_span,
    measure_one_solid_body_volume,
    check_one_solid_body_volume,
    pattern_stock_feature,
    placed_ground_curve,
    suppress_dimension_input,
)
from pd_transgear_feed_pinion_spec import (
    BORE_DIA,
    BOSS_DIA,
    BOSS_ROOT_RADIUS_DEVIATIONS,
    BOSS_ROOT_RADIUS_MAX,
    BOSS_ROOT_RADIUS_PLACES,
    BOSS_ROOT_RADIUS_TOL_TYPE,
    CUTTER_DIA_MAX,
    CUTTER_RUNOUT_DEVIATIONS,
    CUTTER_RUNOUT_MAX,
    CUTTER_RUNOUT_PLACES,
    CUTTER_RUNOUT_TOL_TYPE,
    DIAMETRAL_PITCH,
    DRAWING_NOTES,
    FACE_WIDTH,
    FACE_WIDTH_BAND,
    FLAT_END_STATION,
    FLAT_TO_AXIS,
    FLAT_END_DEVIATIONS,
    FLAT_END_MIN,
    FLAT_END_PLACES,
    FLAT_END_TOL_TYPE,
    FULL_DEPTH,
    FULL_DEPTH_DEVIATIONS,
    FULL_DEPTH_PLACES,
    FULL_DEPTH_TOL_TYPE,
    GAP_FLOOR_WITNESS_Y,
    OUTSIDE_DIA,
    OUTSIDE_DIA_DEVIATIONS,
    OUTSIDE_DIA_PLACES,
    OVERALL_LENGTH,
    OVERALL_LENGTH_BAND,
    PRESSURE_ANGLE_DEG,  # noqa: F401 - the drawing test reads it off the part
    SPAN_DEVIATIONS,
    SPAN_NOMINAL,
    SPAN_PLACES,
    SPAN_PREFIX,
    SPAN_TEETH,
    STOCK_PROFILE,
    ROOT_DIA_DEVIATIONS,
    ROOT_DIA_MIN,
    ROOT_DIA_PLACES,
    ROOT_DIA_TOL_TYPE,
    SURFACE_FINISHES,
    TEETH,
    TOOTH_SPACE_CALLOUT_PROPERTY,
    TOOTH_SPACE_INSPECTION_PHASE_RAD,
    UNIT,
)
from pd_transgear_feed_pinion_stock_checks import endcut_volume_bounds_mm3
import pd_transgear_feed_pinion_callouts as callouts
from pd_rack_pinion_spec import inch_text
from pd_transgear_disc_hub_spec import OIL_HOLE_DIA, OIL_HOLE_SLEEVE_Z

DRAWING_DIMENSIONS = callouts.DRAWING_DIMENSIONS
DRAWING_PRECISION = callouts.DRAWING_PRECISION

PART_NAME = "pd-transgear-feed-pinion"
MATERIAL = "Plain Carbon Steel"  # contract §2.3: steel, made

# TEETH (12, the 4/4 video narration: "this gear has twelve teeth") comes from
# the spec; DP and PA match the catalog-sized rack.
DP = DIAMETRAL_PITCH

# Solid volumes the gates expect (mm^3).
# The boss with its root's quarter-torus at the step (R.004 MAX, the hub
# spigot's seat): pi * integral of [(r+R-sqrt(R^2-u^2))^2 - r^2] du, u=0..R.
V_BOSS_ROOT = 2.0 * math.pi * (
    (1.0 - math.pi / 4.0) * (BOSS_DIA / 2.0) * BOSS_ROOT_RADIUS_MAX**2
    + (5.0 / 6.0 - math.pi / 4.0) * BOSS_ROOT_RADIUS_MAX**3
)
V_BOSS = (
    math.pi * (BOSS_DIA / 2.0) ** 2 * (OVERALL_LENGTH - FACE_WIDTH) + V_BOSS_ROOT
)
V_BORE = math.pi * (BORE_DIA / 2.0) ** 2 * OVERALL_LENGTH
# One wall only (+Y): half the through cross-drill of the boss less the bore's.
V_OIL_HOLE = (
    cross_hole_volume_mm3(OIL_HOLE_DIA, BOSS_DIA)
    - cross_hole_volume_mm3(OIL_HOLE_DIA, BORE_DIA)
) / 2.0
_R_BOSS = BOSS_DIA / 2.0
# The D-flat: the boss's circular segment beyond the flat plane, nose to its
# end wall (the bore, .063 off the axis, stays under the .141 flat).
V_FLAT = (
    _R_BOSS**2 * math.acos(FLAT_TO_AXIS / _R_BOSS)
    - FLAT_TO_AXIS * math.sqrt(_R_BOSS**2 - FLAT_TO_AXIS**2)
) * (OVERALL_LENGTH - FLAT_END_STATION)
# The flat's printed distance from the axis rides a hidden Front-plane
# reference sketch (drawing-simplicity-policy.md's reference-sketch
# allowance; build_pd_transgear_knob_shaft's CoreFlatReference) so it prints
# in the nose view, where the flat shows as a chord: FlatProfile's own line
# lies in the Right plane, where the flat stands edge-on (r8 machinist
# review: no view showed the flat as a chord).  One construction line runs
# along the flat from under the axis to a witness 0.85 of the half-chord out
# on model +X, the nose view's right, the side its dimension stands.
_FLAT_HALF_CHORD = math.sqrt(_R_BOSS**2 - FLAT_TO_AXIS**2)
FLAT_WITNESS_STATION = 0.85 * _FLAT_HALF_CHORD

# These later cuts do not overlap the end-envelope oracle's stock bodies.
if OIL_HOLE_SLEEVE_Z - OIL_HOLE_DIA / 2.0 <= CUTTER_RUNOUT_MAX:
    raise AssertionError("oil hole overlaps the finite cutter end envelope")
if FLAT_END_STATION <= CUTTER_RUNOUT_MAX:
    raise AssertionError("D-flat overlaps the finite cutter end envelope")
if BORE_DIA / 2.0 >= STOCK_PROFILE.root_radius_min_mm:
    raise AssertionError("bore overlaps the finite cutter end envelope")


def _straight_stock_gaps(
    adapter: Any, drive_jobs: list[tuple[str, str]]
) -> ToothedDisc:
    """Full native blank, exact finite straight pass only to FULL_DEPTH."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    radius = STOCK_PROFILE.blank_radius_mm
    blank_volume = math.pi * radius * radius * FACE_WIDTH
    check("create_sketch gear blank", adapter.create_sketch("Front"))
    suppress_dimension_input(adapter)
    define_circle(adapter, 0.0, 0.0, radius, "feed gear blank")
    ensure_fully_defined(adapter, "feed gear blank")
    check("exit_sketch gear blank", adapter.exit_sketch())
    check(
        "extrude full gear blank",
        adapter.create_extrusion(
            ExtrusionParameters(
                depth=FACE_WIDTH,
                end_condition="Blind",
                reverse_direction=False,
                both_directions=False,
            )
        ),
    )
    check_one_solid_body_volume(adapter, "feed gear blank", blank_volume, 0.005 * blank_volume)

    check("create_sketch finite straight gap", adapter.create_sketch("Front"))
    suppress_dimension_input(adapter)
    # Main's cut_tooth_gap order (flanks first), FIXed as created.
    segments = STOCK_PROFILE.cut_order_native_segments(clearance_radius_mm=radius + 1.0)
    curves = [
        placed_ground_curve(adapter, segment, TOOTH_SPACE_INSPECTION_PHASE_RAD)
        for segment in segments
    ]
    ensure_fully_defined(
        adapter, "finite straight gap", fix_entities=curves, allow_fix_escalation=True
    )
    check("exit_sketch finite straight gap", adapter.exit_sketch())
    check("cut finite straight gap", adapter.create_cut_extrude(ExtrusionParameters(depth=FULL_DEPTH)))
    name_last_feature(adapter, "StraightToothGap")
    drive_jobs.append(
        (name_dimensions(adapter, "StraightToothGap", ["StraightCutDepth"])[0], '"FullDepth"')
    )
    one_gap = STOCK_PROFILE.gap_area_mm2 * FULL_DEPTH
    check_one_solid_body_volume(adapter, "finite straight gap", blank_volume - one_gap, 1.0)
    pattern_about_z(adapter, "StraightToothGap", TEETH, radius, FULL_DEPTH / 2.0)
    name_last_feature(adapter, "StraightToothPattern")
    expected = blank_volume - TEETH * one_gap
    volume = check_one_solid_body_volume(adapter, "finite straight tooth pattern", expected, 0.01 * expected)
    return ToothedDisc(volume, ("StraightToothGap", "StraightToothPattern"))


def _stock_cutter_endcut(
    adapter: Any, drive_jobs: list[tuple[str, str]]
) -> tuple[float, tuple[str, str]]:
    """Gate the common authentic cutter end against the owned partial-cut oracle."""
    volume = measure_one_solid_body_volume(adapter)
    features = author_cutter_endcut(
        adapter, STOCK_PROFILE, CUTTER_DIA_MAX, FULL_DEPTH,
        rotate_rad=TOOTH_SPACE_INSPECTION_PHASE_RAD,
    )
    drive_jobs.append(
        (name_dimensions(adapter, features.plane, ["ToolEndStation"])[0], '"FullDepth"')
    )
    lower_volume, upper_volume = endcut_volume_bounds_mm3()
    removed = (lower_volume + upper_volume) / 2.0
    uncertainty = (upper_volume - lower_volume) / 2.0
    if lower_volume <= uncertainty:
        raise AssertionError("finite cutter endcut is unresolved above its volume error")
    check_one_solid_body_volume(
        adapter, "finite cutter endcut", volume - removed, uncertainty + 0.01 * removed
    )
    pattern_stock_feature(adapter, features.cut, TEETH, "ToolEndPattern")
    expected = volume - TEETH * removed
    volume = check_one_solid_body_volume(
        adapter, "finite cutter end pattern", expected, TEETH * (uncertainty + 0.01 * removed)
    )
    return volume, (features.cut, "ToolEndPattern")


def _cut_flat(
    adapter: Any, drive_jobs: list[tuple[str, str]], volume: float
) -> float:
    """Cut the D-flat on -Y and return the gated volume.

    Sketched on the Right plane (local x -> model -Z, local y -> model Y), the
    section's plane, where the flat shows edge-on: a rectangle whose upper
    edge is the flat, from its end wall to 1 mm past the nose, and whose
    lower edge stands 1 mm clear of the boss.  The end wall is placed from
    the origin (the rear face), the section printing it, and the flat from a
    construction axis line that ends with it past the nose, driven by the
    ``FlatToAxis`` global the printed ``FlatReference`` shares.  The cut is mid-plane
    across the sketch plane, 1 mm clear of the boss either side (a
    through-all cut here ran one way only), so the wall is square across the
    boss.  The wall stops nothing (the hub's flat starts clear ahead of it),
    so the end mill's corner radius is not modelled."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    dims = SketchDims()
    reach = BOSS_DIA / 2.0 + 1.0
    overrun = OVERALL_LENGTH + 1.0
    check("create_sketch flat", adapter.create_sketch("Right"))
    suppress_dimension_input(adapter)
    set_sketch_direct_db(adapter, True)
    corners = [
        (-FLAT_END_STATION, -FLAT_TO_AXIS),
        (-overrun, -FLAT_TO_AXIS),
        (-overrun, -reach),
        (-FLAT_END_STATION, -reach),
    ]
    flat, front, floor, rear = add_line_chain(adapter, corners)
    (axis,) = add_line_chain(adapter, [(0.0, 0.0), (-overrun, 0.0)], close=False)
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, axis)
    for edge, direction in (
        (flat, "horizontal"),
        (front, "vertical"),
        (floor, "horizontal"),
        (rear, "vertical"),
        (axis, "horizontal"),
    ):
        check(
            f"flat {direction} {edge}",
            adapter.add_sketch_constraint(edge, None, direction),
        )
    check(
        "flat axis line starts at the origin",
        adapter.add_sketch_constraint(f"{axis}.start", "origin", "coincident"),
    )
    check(
        "flat axis line ends under the flat's front end",
        adapter.add_sketch_constraint(
            f"{axis}.end", f"{flat}.end", "vertical_points"
        ),
    )
    dimension_between(
        adapter,
        f"{flat}.start",
        "origin",
        "horizontal_distance",
        FLAT_END_STATION,
        "flat's end wall",
    )
    dims.record("FlatEnd", '"FlatEnd"')
    dimension_between(
        adapter,
        f"{flat}.end",
        f"{axis}.end",
        "vertical_distance",
        FLAT_TO_AXIS,
        "flat from the axis",
    )
    dims.record("FlatHeight", '"FlatToAxis"')
    dimension_between(
        adapter,
        f"{flat}.start",
        f"{flat}.end",
        "horizontal_distance",
        overrun - FLAT_END_STATION,
        "flat runs past the nose",
    )
    dims.record("FlatOverrun", '"OverallLength" - "FlatEnd" + 1mm')
    dimension_between(
        adapter,
        f"{rear}.start",
        f"{rear}.end",
        "vertical_distance",
        reach - FLAT_TO_AXIS,
        "flat cut clears the boss",
    )
    dims.record("FlatReach", '"BossDia" / 2 - "FlatToAxis" + 1mm')
    ensure_fully_defined(adapter, "flat sketch")
    check("exit_sketch flat", adapter.exit_sketch())
    name_last_feature(adapter, "FlatProfile")
    drive_jobs += dims.apply(adapter, "FlatProfile")
    check(
        "cut flat",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=2.0 * reach, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Flat")
    drive_jobs.append(
        (name_dimensions(adapter, "Flat", ["FlatCutWidth"])[0], '"BossDia" + 2mm')
    )
    return check_one_solid_body_volume(adapter, "D-flat", volume - V_FLAT, 0.01 * V_FLAT)


def _flat_reference(adapter: Any) -> list[tuple[str, str]]:
    """The printed FlatToAxis, driven by the same ``FlatToAxis`` global as
    the cut, on the hidden ``FlatReference`` Front-plane sketch."""
    dims = SketchDims()
    floor = -FLAT_TO_AXIS
    check("create_sketch flat reference", adapter.create_sketch("Front"))
    suppress_dimension_input(adapter)
    set_sketch_direct_db(adapter, True)
    flat = check(
        "flat reference line",
        adapter.add_centerline(FLAT_WITNESS_STATION, floor, 0.0, floor),
    )
    set_sketch_direct_db(adapter, False)
    check(
        "flat reference horizontal",
        adapter.add_sketch_constraint(flat, None, "horizontal"),
    )
    check(
        "flat reference under the axis",
        adapter.add_sketch_constraint(f"{flat}.end", "origin", "vertical_points"),
    )
    dimension_between(
        adapter,
        f"{flat}.start",
        "origin",
        "horizontal_distance",
        FLAT_WITNESS_STATION,
        "flat witness station",
    )
    dims.record("FlatWitnessStation")
    dimension_between(
        adapter,
        f"{flat}.start",
        "origin",
        "vertical_distance",
        FLAT_TO_AXIS,
        "printed flat from the axis",
    )
    dims.record("FlatToAxis", '"FlatToAxis"')
    ensure_fully_defined(adapter, "flat reference")
    check("exit_sketch flat reference", adapter.exit_sketch())
    name_last_feature(adapter, "FlatReference")
    jobs = dims.apply(adapter, "FlatReference")
    # Saved hidden so no part image or assembly renders it (#880); the
    # drawing shows it in its nose view only (_drawing_hidden_sketches).
    blank_reference_sketches(adapter, ("FlatReference",))
    return jobs


def _as_construction(adapter, line: str) -> None:
    segment = _early_bound(adapter._sketch_entities[line], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{line}: failed to become construction geometry")


def _single_limit(
    adapter,
    feature: str,
    name: str,
    nominal: float,
    limit_deviations: tuple[float, float],
    tol_type: int,
    printed: str,
    *,
    limit_places: int | None = None,
) -> None:
    """A dimension as a MIN or MAX limit, or with ``limit_places`` a LIMIT
    pair.  SolidWorks prints a MIN or MAX as its nominal then the limit word,
    so the nominal is the limit's value at the sheet's places; the deviations
    stay on the native tolerance as the model's record of the band.  A LIMIT
    prints the nominal plus each deviation at the tolerance's places."""
    lower, upper = limit_deviations
    display, dimension = _named_dimension(adapter, feature, name)
    label = f"{name}@{feature}"
    # Source globals use the repository's 1e-9 m neutral-readback convention;
    # an inch-document round-trip must not be tested at exact bit equality.
    if not math.isclose(float(dimension.SystemValue), nominal / 1000.0, abs_tol=1e-9):
        raise RuntimeError(
            f"{label}: nominal {float(dimension.SystemValue) * 1000.0:.7f} is not "
            f"the modelled {nominal:.7f}"
        )
    raw_tolerance = dimension.Tolerance
    if raw_tolerance is None:
        raise RuntimeError(f"{label}: native dimension has no tolerance")
    tolerance = _early_bound(raw_tolerance, "IDimensionTolerance")
    tolerance.Type = tol_type
    if tolerance.SetValues(lower / 1000.0, upper / 1000.0) is not True:
        raise RuntimeError(f"{label}: SetValues rejected {lower:+g}/{upper:+g} mm")
    if (
        int(tolerance.Type) != tol_type
        or not math.isclose(
            float(tolerance.GetMinValue()), lower / 1000.0, abs_tol=1e-12
        )
        or not math.isclose(
            float(tolerance.GetMaxValue()), upper / 1000.0, abs_tol=1e-12
        )
    ):
        raise RuntimeError(f"{label}: single-limit tolerance readback changed")
    if limit_places is not None:
        _set_tolerance_precision(
            display, limit_deviations, display_unit=UNIT, label=label, places=limit_places
        )
    _telemetry.success(f"{label}: limit {printed}")


def _root_profile(adapter, drive_jobs: list[tuple[str, str]]) -> None:
    """The root's MIN as a construction circle on the rear face (Front plane).

    The section B-B plane passes through teeth, so it shows no root; the
    rear-face view shows the full-depth gaps' floors, and a Front-plane
    diameter imports there.  Construction only: the volume is unchanged.
    """
    dims = SketchDims()
    check("create_sketch root", adapter.create_sketch("Front"))
    suppress_dimension_input(adapter)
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
    drive_jobs += dims.apply(adapter, "RootProfile")
    # A standalone sketch saves shown and renders in every assembly; the
    # drawing still imports its dimension from the hidden sketch.
    blank_reference_sketches(adapter, ("RootProfile",))


@_telemetry.traced("part.dimension_text")
def _author_dimension_text(adapter) -> None:
    """Write every authored text lane on its source dimension, read it back.

    The drawing only reads these lanes: set from the sheet they would write
    through to this part outside its recipe (#1942).
    """
    for feature, by_name in callouts.authored_text().items():
        displays = _named_dimensions(adapter, feature, set(by_name))
        for name, lanes in by_name.items():
            display = _early_bound(displays[name][0], "IDisplayDimension")
            for lane, text in lanes.items():
                # SetText is void in the native API; the read-back is the result.
                display.SetText(lane, text)
                printed = str(display.GetText(lane) or "")
                if callouts.callout_rows(printed) != callouts.callout_rows(text):
                    raise RuntimeError(
                        f"{name}@{feature}: text lane {lane} did not persist: "
                        f"{printed!r}"
                    )


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CreatePlaneParameters,
        ExtrusionParameters,
        RevolveParameters,
    )

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations): every length carries the load-bearing
    # mm suffix (INCH document). TEETH/DP stay module constants -- the tooth
    # finite stock profile and integer pattern are authored from the spec.
    for name, value in (
        ("FaceWidth", FACE_WIDTH),
        ("OutsideDia", OUTSIDE_DIA),
        ("RootDia", ROOT_DIA_MIN),
        ("BoreDia", BORE_DIA),
        ("BossDia", BOSS_DIA),
        ("BossRootRadius", BOSS_ROOT_RADIUS_MAX),
        ("FlatToAxis", FLAT_TO_AXIS),
        ("FlatEnd", FLAT_END_STATION),
        ("OverallLength", OVERALL_LENGTH),
        ("OilHoleDia", OIL_HOLE_DIA),
        ("OilHoleZ", OIL_HOLE_SLEEVE_Z),
        ("FullDepth", FULL_DEPTH),
        ("CutterRunoutMax", CUTTER_RUNOUT_MAX),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Preserve the full gear blank's face-width owner, but cut the finite
    # stock gaps straight only over the rack's actual full-depth window.
    disc = _straight_stock_gaps(adapter, drive_jobs)
    volume = disc.volume
    # The tooth pattern's Top x Right axis is the part's first reference axis:
    # the sleeve axis every mate uses.
    _feature_by_name(adapter, "Axis1")

    _feature_by_name(adapter, "Boss-Extrude1").Name = "GearBlank"
    _telemetry.success("feature 'Boss-Extrude1' -> 'GearBlank'")
    drive_jobs += [
        (name_dimensions(adapter, "GearBlank", ["FaceWidth"])[0], '"FaceWidth"')
    ]
    _feature_by_name(adapter, "Sketch1").Name = "GearBlankProfile"
    _telemetry.success("feature 'Sketch1' -> 'GearBlankProfile'")
    drive_jobs += [
        (
            name_dimensions(adapter, "GearBlankProfile", ["OutsideDia"])[0],
            '"OutsideDia"',
        )
    ]

    # The boss: a revolve of a half-profile on the Right plane (local x ->
    # model -Z, local y -> model Y), so its diameter prints beside its length
    # on the section (drawing-guidelines.md rule 11 (turned parts read like the lathe)). The profile starts AT the tooth face, clear of
    # the relieved gap floors (crank pinion #906): the one step, its root a
    # tangent arc at R.004 MAX where the hub's spigot seats.
    # Construction witnesses carry the tip and bore diameters.
    profile = SketchDims()
    check("create_sketch sleeve", adapter.create_sketch("Right"))
    suppress_dimension_input(adapter)
    set_sketch_direct_db(adapter, True)
    axis = check(
        "sleeve axis centerline",
        adapter.add_centerline(-FACE_WIDTH, 0.0, -OVERALL_LENGTH, 0.0),
    )
    corner = BOSS_ROOT_RADIUS_MAX
    step_top = (-FACE_WIDTH, BOSS_DIA / 2.0 + corner)
    boss_start = (-(FACE_WIDTH + corner), BOSS_DIA / 2.0)
    (step,) = add_line_chain(adapter, [(-FACE_WIDTH, 0.0), step_top], close=False)
    # CCW from the boss (270 deg) to the step face (360 deg).
    root = check(
        "boss root corner arc",
        adapter.add_arc(
            -(FACE_WIDTH + corner),
            BOSS_DIA / 2.0 + corner,
            boss_start[0],
            boss_start[1],
            step_top[0],
            step_top[1],
        ),
    )
    boss, nose, axis_edge = add_line_chain(
        adapter,
        [
            boss_start,
            (-OVERALL_LENGTH, BOSS_DIA / 2.0),
            (-OVERALL_LENGTH, 0.0),
            (-FACE_WIDTH, 0.0),
        ],
        close=False,
    )
    lines = [step, boss, nose, axis_edge]
    outside_ref = check(
        "outside-diameter witness",
        adapter.add_line(0.0, OUTSIDE_DIA / 2.0, -FACE_WIDTH, OUTSIDE_DIA / 2.0),
    )
    bore_ref = check(
        "bore-diameter witness",
        adapter.add_line(0.0, BORE_DIA / 2.0, -OVERALL_LENGTH, BORE_DIA / 2.0),
    )
    # R9-67: the cutter's full-depth station and run-out limit, from the rear
    # face along the floor of the gap that faces an outside view in the
    # section's direction (GAP_FLOOR_WITNESS_Y), so each baseline dimension
    # rises from the floor whose straight pass and run-out it bounds.
    floor_v = GAP_FLOOR_WITNESS_Y
    runout_ref = check(
        "run-out-limit witness",
        adapter.add_line(0.0, floor_v, -CUTTER_RUNOUT_MAX, floor_v),
    )
    full_depth_ref = check(
        "full-depth witness",
        adapter.add_line(0.0, floor_v, -FULL_DEPTH, floor_v),
    )
    # Match-drilled oil hole's centerline on +Y (boss wall) so section B-B
    # imports its station from the rear face as an associative REF dimension.
    oil_hole_ref = check(
        "oil-hole-station witness",
        adapter.add_line(
            -OIL_HOLE_SLEEVE_Z, BORE_DIA / 2.0, -OIL_HOLE_SLEEVE_Z, BOSS_DIA / 2.0
        ),
    )
    set_sketch_direct_db(adapter, False)
    for line in (outside_ref, bore_ref, runout_ref, full_depth_ref, oil_hole_ref):
        _as_construction(adapter, line)
    for line, direction in (
        (step, "vertical"),
        (boss, "horizontal"),
        (nose, "vertical"),
        (axis_edge, "horizontal"),
    ):
        check(
            f"sleeve {direction} {line}",
            adapter.add_sketch_constraint(line, None, direction),
        )
    for first, second in ((step, root), (root, boss)):
        check(
            "tangent boss root corner",
            adapter.add_sketch_constraint(first, second, "tangent"),
        )
    for label, line, end_point in (
        ("outside-diameter witness", outside_ref, f"{lines[0]}.start"),
        ("bore-diameter witness", bore_ref, f"{lines[2]}.end"),
    ):
        check(
            f"{label} horizontal",
            adapter.add_sketch_constraint(line, None, "horizontal"),
        )
        check(
            f"{label} starts at the rear face",
            adapter.add_sketch_constraint(
                f"{line}.start", "origin", "vertical_points"
            ),
        )
        check(
            f"{label} ends at its feature's end",
            adapter.add_sketch_constraint(
                f"{line}.end", end_point, "vertical_points"
            ),
        )
    anchor_point_to_origin(
        adapter, f"{lines[0]}.start", -FACE_WIDTH, 0.0, "sleeve profile anchor"
    )
    profile.record("ProfileStart", '"FaceWidth"')
    dimension_between(
        adapter,
        f"{lines[1]}.end",
        "origin",
        "horizontal_distance",
        OVERALL_LENGTH,
        "OverallLength",
    )
    profile.record("OverallLength", '"OverallLength"')
    check(
        "dimension boss root corner",
        adapter.add_sketch_dimension(root, None, "radial", corner),
    )
    profile.record("BossRootRadius", '"BossRootRadius"')
    for name, target, xy in (
        (
            "BossDia",
            lines[1],
            (-(FACE_WIDTH + OVERALL_LENGTH) / 2.0, BOSS_DIA / 2.0 + 5.0),
        ),
        (
            "OutsideDia",
            f"{outside_ref}.start",
            (-FACE_WIDTH / 2.0, OUTSIDE_DIA / 2.0 + 5.0),
        ),
        ("BoreDia", f"{bore_ref}.start", (-OVERALL_LENGTH / 2.0, BORE_DIA / 2.0 + 3.0)),
    ):
        add_diametric_linear_dimension(adapter, axis, target, xy, name)
        profile.record(name, f'"{name}"')
    for label, line in (
        ("run-out-limit witness", runout_ref),
        ("full-depth witness", full_depth_ref),
    ):
        check(
            f"{label} horizontal",
            adapter.add_sketch_constraint(line, None, "horizontal"),
        )
    check(
        "full-depth witness starts on the run-out witness",
        adapter.add_sketch_constraint(
            f"{full_depth_ref}.start", f"{runout_ref}.start", "coincident"
        ),
    )
    anchor_point_to_origin(
        adapter, f"{runout_ref}.start", 0.0, floor_v, "witnesses on the gap floor"
    )
    profile.record(
        "WitnessDrop", f'"RootDia" * {-GAP_FLOOR_WITNESS_Y / ROOT_DIA_MIN:.12f}'
    )
    dimension_between(
        adapter,
        f"{full_depth_ref}.end",
        "origin",
        "horizontal_distance",
        FULL_DEPTH,
        "FullDepth",
    )
    profile.record("FullDepth", '"FullDepth"')
    dimension_between(
        adapter,
        f"{runout_ref}.end",
        "origin",
        "horizontal_distance",
        CUTTER_RUNOUT_MAX,
        "CutterRunout",
    )
    profile.record("CutterRunout", '"CutterRunoutMax"')
    check(
        "oil-hole-station witness vertical",
        adapter.add_sketch_constraint(oil_hole_ref, None, "vertical"),
    )
    check(
        "oil-hole-station witness starts on bore",
        adapter.add_sketch_constraint(
            f"{oil_hole_ref}.start", f"{bore_ref}.end", "horizontal_points"
        ),
    )
    check(
        "oil-hole-station witness ends on boss",
        adapter.add_sketch_constraint(
            f"{oil_hole_ref}.end", f"{lines[1]}.end", "horizontal_points"
        ),
    )
    dimension_between(
        adapter,
        f"{oil_hole_ref}.end",
        f"{outside_ref}.start",
        "horizontal_distance",
        OIL_HOLE_SLEEVE_Z,
        "OilHoleStation",
    )
    profile.record("OilHoleStation", '"OilHoleZ"')
    ensure_fully_defined(adapter, "sleeve sketch")
    check("exit_sketch sleeve", adapter.exit_sketch())
    name_last_feature(adapter, "SleeveProfile")
    drive_jobs += profile.apply(adapter, "SleeveProfile")
    volume = measure_one_solid_body_volume(adapter)
    check(
        "revolve sleeve", adapter.create_revolve(RevolveParameters(angle=360.0))
    )
    name_last_feature(adapter, "Sleeve")
    volume = check_one_solid_body_volume(adapter, "boss", volume + V_BOSS, 0.01 * V_BOSS)

    volume, end_features = _stock_cutter_endcut(adapter, drive_jobs)
    author_span(adapter, STOCK_PROFILE, SPAN_TEETH, places=SPAN_PLACES, unit=UNIT)
    _root_profile(adapter, drive_jobs)

    # Bore through (centre 0,0): define_circle emits only the diameter dim.
    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    suppress_dimension_input(adapter)
    define_circle(
        adapter,
        0.0,
        0.0,
        BORE_DIA / 2.0,
        "bore",
        dims=bore,
        names=("BoreCx", "BoreCz", "BoreDia"),
        drives=(None, None, '"BoreDia"'),
    )
    ensure_fully_defined(adapter, "bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    name_last_feature(adapter, "BoreProfile")
    drive_jobs += bore.apply(adapter, "BoreProfile")
    check(
        "cut bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=OVERALL_LENGTH + 2.0)
        ),
    )
    name_last_feature(adapter, "Bore")
    volume = check_one_solid_body_volume(adapter, "bore", volume - V_BORE, 0.01 * V_BORE)

    # Oil hole (R9-8): the hub's #57 on +Y through the boss wall at
    # OIL_HOLE_SLEEVE_Z (.814, the hub's set-screw station), where the hub's
    # own hole lands; match-drilled through both at assembly. Top plane
    # sketch (u, v) = model (X, -Z); a reversed cut runs +Y, one wall.
    oil = SketchDims()
    check("create_sketch oil hole", adapter.create_sketch("Top"))
    suppress_dimension_input(adapter)
    define_circle(
        adapter,
        0.0,
        -OIL_HOLE_SLEEVE_Z,
        OIL_HOLE_DIA / 2.0,
        "oil hole",
        dims=oil,
        names=("OilHoleX", "OilHoleZ", "OilHoleDia"),
        drives=(None, '"OilHoleZ"', '"OilHoleDia"'),
    )
    ensure_fully_defined(adapter, "oil hole sketch")
    check("exit_sketch oil hole", adapter.exit_sketch())
    name_last_feature(adapter, "OilHoleProfile")
    drive_jobs += oil.apply(adapter, "OilHoleProfile")
    check(
        "cut oil hole",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=BOSS_DIA, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "OilHole")
    drive_jobs.append(
        (name_dimensions(adapter, "OilHole", ["OilHoleDepth"])[0], '"BossDia"')
    )
    volume = check_one_solid_body_volume(
        adapter, "oil hole", volume - V_OIL_HOLE, 0.05 * V_OIL_HOLE
    )

    # The D-flat on -Y, opposite the oil hole: the hub drives through it.
    volume = _cut_flat(adapter, drive_jobs, volume)
    drive_jobs += _flat_reference(adapter)

    # Mate datums: the gear face and the flat's end wall (the hub's rear
    # stop, the disc's front face), each driven by the station it sits at;
    # the rear face is the Front Plane.
    for plane, offset, expr in (
        ("GearFace", FACE_WIDTH, '"FaceWidth"'),
        ("FlatEndFace", FLAT_END_STATION, '"FlatEnd"'),
    ):
        check(
            f"create_plane {plane}",
            adapter.create_plane(
                CreatePlaneParameters(
                    mode="offset", base_plane="Front Plane", offset=offset
                )
            ),
        )
        name_last_feature(adapter, plane)
        drive_jobs.append(
            (name_dimensions(adapter, plane, [f"{plane}Offset"])[0], expr)
        )
    blank_reference_geometry(adapter, (("GearFace", "PLANE"), ("FlatEndFace", "PLANE")))

    # Deferred drive equations, then re-check neutrality (each evaluates to the
    # as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    force_rebuild(adapter)
    check_one_solid_body_volume(
        adapter, "driven feed-pinion sleeve (equations neutral)", volume, 0.01 * V_BORE
    )

    # Bands (pd_transgear_feed_pinion_spec), printed in inches: the reamed
    # bore, the boss's SHAFT_H under the hub's bore, the flat's ±.002 under
    # the hub's set screw's cup, the standard tip class, the root as a physical
    # MIN floor, the flat's end wall as LIMITS between the step and the hub's
    # flat; the cutter's full depth as a MIN (it covers the rack) and its
    # run-out as a MAX limit (R9-67).  The tooth length and the overall are
    # disc-cluster stack terms at the cluster's band.
    _single_limit(
        adapter,
        "FlatProfile",
        "FlatEnd",
        FLAT_END_STATION,
        FLAT_END_DEVIATIONS,
        FLAT_END_TOL_TYPE,
        f"{inch_text(FLAT_END_STATION, FLAT_END_PLACES)}/"
        f"{inch_text(FLAT_END_MIN, FLAT_END_PLACES)}",
        limit_places=FLAT_END_PLACES,
    )
    set_dimension_symmetric_tolerance(
        adapter, "SleeveProfile", "OverallLength", OVERALL_LENGTH_BAND, display_unit=UNIT
    )
    set_dimension_symmetric_tolerance(
        adapter, "GearBlank", "FaceWidth", FACE_WIDTH_BAND, display_unit=UNIT
    )
    # The bore and the boss print no band (fit audit 2026-11-23): the bore is
    # the reamer's size and MHA-PD-23 is turned to it; the boss is turned to
    # the MHA-PD-17 hub's bore. The boss's callout carries its acceptance;
    # the bore's carries none, its pair's one acceptance is MHA-PD-23's
    # note 1 (rule 4, form 2; Codjiflo r2 on #3492). The flat's FlatToAxis
    # prints .141 bare under the title block's .XXX row, its .136 least that
    # of the former .138 ±.002 (rules 4 and 17; Main, 2026-12-06; precedent
    # D8 (2026-11-24); see #2144).
    set_dimension_bilateral_tolerance(
        adapter,
        "SleeveProfile",
        "OutsideDia",
        *OUTSIDE_DIA_DEVIATIONS,
        places=OUTSIDE_DIA_PLACES,
        display_unit=UNIT,
    )
    _single_limit(
        adapter,
        "RootProfile",
        "RootDia",
        ROOT_DIA_MIN,
        ROOT_DIA_DEVIATIONS,
        ROOT_DIA_TOL_TYPE,
        f"{inch_text(ROOT_DIA_MIN, ROOT_DIA_PLACES)} MIN",
    )
    _single_limit(
        adapter,
        "SleeveProfile",
        "CutterRunout",
        CUTTER_RUNOUT_MAX,
        CUTTER_RUNOUT_DEVIATIONS,
        CUTTER_RUNOUT_TOL_TYPE,
        f"{inch_text(CUTTER_RUNOUT_MAX, CUTTER_RUNOUT_PLACES)} MAX",
    )
    _single_limit(
        adapter,
        "SleeveProfile",
        "BossRootRadius",
        BOSS_ROOT_RADIUS_MAX,
        BOSS_ROOT_RADIUS_DEVIATIONS,
        BOSS_ROOT_RADIUS_TOL_TYPE,
        f"R{inch_text(BOSS_ROOT_RADIUS_MAX, BOSS_ROOT_RADIUS_PLACES)} MAX",
    )
    _single_limit(
        adapter,
        "SleeveProfile",
        "FullDepth",
        FULL_DEPTH,
        FULL_DEPTH_DEVIATIONS,
        FULL_DEPTH_TOL_TYPE,
        f"{inch_text(FULL_DEPTH, FULL_DEPTH_PLACES)} MIN",
    )
    apply_span_limits(
        adapter, nominal_mm=SPAN_NOMINAL, deviations=SPAN_DEVIATIONS,
        places=SPAN_PLACES, prefix=SPAN_PREFIX, unit=UNIT,
    )
    # Every mate, stack and station name prints at its own callout, authored
    # here (pd_transgear_feed_pinion_callouts).
    _author_dimension_text(adapter)

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)

    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    # Radial toothspace runout and calibrated all-space/wrap index are
    # distinct controls, saved together on the actual source toothpattern.
    # The GEAR DATA block is the drawing's own note: its span row cites the
    # MHA-PD-00 step that sets the mesh (draw_pd_transgear_feed_pinion).
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": DRAWING_NOTES,
            TOOTH_SPACE_CALLOUT_PROPERTY: callouts.TOOTH_SPACE_CALLOUT,
        },
    )
    return save_simplified_part(
        adapter, PART_NAME, disc.tooth_features + end_features
    )


if __name__ == "__main__":
    sys.exit(run_build(build))

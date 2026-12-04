r"""Build the 16T crank pinion (book ch. 11/12, pp. 16, 19, 20).

Meshes the 64T crank-drive gear (`build_dt_crank_drive_gear.py`) for the 4:1
crank-to-cone reduction (p. 16), using normal 24DP PA20 teeth from the finite
stock #7/14T master. A plain hub boss (ch12 p.19 page002_img02 / img06) takes a
match-drilled 1/8 in radial retention pin (`dt_crank_pinion_spec`).

Dimensions: `cad/config/dimensions.yaml` ch12 crank-drive gear row and
Appendix C #9. Teeth span 11.6 mm (past the 64T's 6.6472 mm face) with the
south face against MHA-DT-05, at the full tip diameter over their length
(owner ruling 2026-12-04, Q61 a: no turned band).

Layout: gear axis = Z, teeth z = 0..FACE_WIDTH, boss z = FACE_WIDTH..OVERALL_LENGTH,
pin at FACE_WIDTH + BOSS_LENGTH / 2 (W15).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_crank_pinion.py
"""

from __future__ import annotations

import math
import sys

import _telemetry
from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import _feature_by_name, name_last_feature
from _part_checks import bbox_extent_check, report_mass_properties
from _part_properties import part_drawing_unit
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import set_dimension_symmetric_tolerance
from _simplified_part import save_simplified_part
from _fit_deviations import deviations
from _gear import build_stock_form_gear, volume_check
from _holes import cross_hole_volume_mm3, wizard_hole_on_cylinder
from _gtol_cylinder import CylinderFace
from _gtol_face_resolve import resolve_faces
from _part_pmi import author_part_pmi
from _visibility import blank_reference_geometry
from dt_crank_pinion_notes import DRAWING_NOTES, GEAR_DATA
from dt_crank_pinion_spec import (
    BORE_DIA,
    BORE_DIA_BAND,
    BOSS_DIA,
    BOSS_LENGTH,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    FACE_WIDTH,
    OUTSIDE_DIA,
    OVERALL_LENGTH,
    PIN_DIA,
    PIN_HOLE_SPEC,
    PIN_FROM_BOSS_END,
    PIN_FROM_BOSS_END_PLACES,
    PIN_FROM_BOSS_END_TOL,
    PIN_STATION,
    SHOULDER_RADIUS,
    SHOULDER_RADIUS_BAND,
    SHOULDER_RADIUS_TOL_TYPE,
    SURFACE_FINISHES,
    STOCK_PROFILE,
    UNIT,
)

PART_NAME = "dt-crank-pinion"
MATERIAL = "Plain Carbon Steel"  # steel like its mate (p.19/20)

# Modeled at the .3135 reamed bore size (D19 adjustable reamer set) over
# crankshaft seat Ø.3125; prints with no band (fit audit 2026-11-23, MHA-DT-10.bore).
BORE_DIAMETER = BORE_DIA + min(BORE_DIA_BAND)

# Direct B-rep presence gate for the hub boss (#906 diag v3, d6ca08eb7): a boss
# revolve coincident with gap-floor root arcs vanished without error on rebuild,
# so verify the outboard cylinder directly (1 um geometry-presence check).
BOSS_GATE_TOL_MM = 1e-3
BOSS_GATE_FACE = CylinderFace(
    BOSS_DIA,
    contains_z_mm=(FACE_WIDTH + OVERALL_LENGTH) / 2.0,
    tolerance_mm=BOSS_GATE_TOL_MM,
)


def _shoulder_radius_max_limit(adapter) -> None:
    """ShoulderRadius as a MAX single limit carrying the band's deviations
    (build_pn_pen_rod._shoulder_fillet_max_limit's recipe)."""
    lower, upper = deviations(SHOULDER_RADIUS_BAND)
    _, dimension = _named_dimension(adapter, "BossProfile", "ShoulderRadius")
    label = "ShoulderRadius@BossProfile"
    value = float(dimension.SystemValue)
    if not math.isclose(value, SHOULDER_RADIUS / 1000.0, abs_tol=1e-9):
        raise RuntimeError(
            f"{label}: nominal {value * 1000.0:.7f} is not the band's max "
            f"{SHOULDER_RADIUS}"
        )
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = SHOULDER_RADIUS_TOL_TYPE
    if not tolerance.SetValues(lower / 1000.0, upper / 1000.0):
        raise RuntimeError(f"{label}: SetValues rejected {lower:+g}/{upper:+g} mm")
    if (
        int(tolerance.Type) != SHOULDER_RADIUS_TOL_TYPE
        or not math.isclose(
            float(tolerance.GetMinValue()), lower / 1000.0, abs_tol=1e-12
        )
        or not math.isclose(
            float(tolerance.GetMaxValue()), upper / 1000.0, abs_tol=1e-12
        )
    ):
        raise RuntimeError(f"{label}: MAX-limit tolerance readback changed")
    _telemetry.success(f"{label}: single limit {SHOULDER_RADIUS:g} MAX")


def assert_boss_present(adapter, label: str) -> None:
    """Fail loud unless the solid still reaches OVERALL_LENGTH along the axis
    and carries exactly one boss-radius cylinder outboard of the teeth."""
    with _telemetry.span("pinion.boss_gate", label=label):
        bbox_extent_check(
            adapter, f"{label} overall length", "z", OVERALL_LENGTH,
            tol=BOSS_GATE_TOL_MM,
        )
        resolve_faces(adapter.currentModel, {f"{label} hub boss": BOSS_GATE_FACE})
        _telemetry.success(f"{label}: hub boss present")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CreatePlaneParameters,
        ExtrusionParameters,
        RevolveParameters,
    )

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (mm suffixes required in this inch document). Tooth count
    # and finite cutter form come from STOCK_PROFILE.
    set_global(adapter, "FaceWidth", f"{FACE_WIDTH}mm")
    set_global(adapter, "OutsideDia", f"{OUTSIDE_DIA}mm")
    set_global(adapter, "BoreDia", f"{BORE_DIAMETER}mm")
    set_global(adapter, "BossDia", f"{BOSS_DIA}mm")
    set_global(adapter, "BossLength", f"{BOSS_LENGTH}mm")
    set_global(adapter, "ShoulderRadius", f"{SHOULDER_RADIUS}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Cut the declared finite #7/14T stock form; no actual-N involute fallback,
    # artificial root-circle closure, or independent angular tooth widening.
    disc = build_stock_form_gear(adapter, STOCK_PROFILE, FACE_WIDTH)
    volume = disc.volume

    # Rename the blank features left under adapter defaults so FaceWidth and
    # OutsideDia print as native model dimensions (drawing-simplicity-policy.md).
    # Driving both also guards the rename via the equation-neutral volume gate.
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

    # Hub boss (ch12 p.19): revolved half-profile on Right (local x -> model -Z)
    # so boss diameter and overall length import natively into the side view
    # (drawing-guidelines.md rule 11). Profile starts at the tooth face: running
    # it through the toothed length made it coincide with gap-floor root arcs,
    # causing SolidWorks to drop the boss without error on ForceRebuild3 (#906
    # diag v3, d6ca08eb7).
    boss = SketchDims()
    check("create_sketch boss", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    boss_axis = check(
        "boss axis centerline",
        adapter.add_centerline(-FACE_WIDTH, 0.0, -OVERALL_LENGTH, 0.0),
    )
    # Include the shoulder radius as a tangent arc in the revolve profile
    # instead of a fillet feature (avoids the #906 root-arc coincidence).
    rho = SHOULDER_RADIUS
    (boss_face,) = add_line_chain(
        adapter, [(-FACE_WIDTH, 0.0), (-FACE_WIDTH, BOSS_DIA / 2.0 + rho)], close=False
    )
    shoulder_arc = check(
        "boss shoulder radius arc",
        adapter.add_arc(
            -(FACE_WIDTH + rho), BOSS_DIA / 2.0 + rho,
            -(FACE_WIDTH + rho), BOSS_DIA / 2.0,
            -FACE_WIDTH, BOSS_DIA / 2.0 + rho,
        ),
    )
    boss_rest = add_line_chain(
        adapter,
        [
            (-(FACE_WIDTH + rho), BOSS_DIA / 2.0),
            (-OVERALL_LENGTH, BOSS_DIA / 2.0),
            (-OVERALL_LENGTH, 0.0),
            (-FACE_WIDTH, 0.0),
        ],
        close=False,
    )
    boss_lines = [boss_face, *boss_rest]
    # Construction witnesses on Right so OutsideDia and BoreDia import beside
    # their axial extents in the side view (drawing-simplicity-policy.md).
    outside_ref = check(
        "outside-diameter reference line",
        adapter.add_line(0.0, OUTSIDE_DIA / 2.0, -FACE_WIDTH, OUTSIDE_DIA / 2.0),
    )
    bore_ref = check(
        "bore-diameter reference line",
        adapter.add_line(0.0, BORE_DIAMETER / 2.0, -OVERALL_LENGTH, BORE_DIAMETER / 2.0),
    )
    # Lower-outline construction witnesses carry the axial lengths so extension
    # lines run down from the lower corners instead of crossing hatch/bore
    # (machinist review r1 of #1652). Pin station measures from the north boss
    # face; pin_ref carries its reference diameter.
    lower_pts = [
        (0.0, -OUTSIDE_DIA / 2.0),
        (-FACE_WIDTH, -OUTSIDE_DIA / 2.0),
        (-FACE_WIDTH, -BOSS_DIA / 2.0),
        (-PIN_STATION, -BOSS_DIA / 2.0),
        (-OVERALL_LENGTH, -BOSS_DIA / 2.0),
    ]
    lower = add_line_chain(adapter, lower_pts, close=False)
    pin_ref = check(
        "pin-hole reference circle",
        adapter.add_circle(-PIN_STATION, 0.0, PIN_DIA / 2.0),
    )
    set_sketch_direct_db(adapter, False)
    for entity in (outside_ref, bore_ref, *lower, pin_ref):
        segment = _early_bound(adapter._sketch_entities[entity], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"{entity}: failed to become construction geometry")
    for i, line in enumerate(lower):
        (_, y1), (_, y2) = lower_pts[i], lower_pts[i + 1]
        direction = "horizontal" if y1 == y2 else "vertical"
        check(
            f"lower witness {direction} {line}",
            adapter.add_sketch_constraint(line, None, direction),
        )
    for line, direction in zip(
        boss_lines, ("vertical", "horizontal", "vertical", "horizontal"), strict=True
    ):
        check(
            f"boss {direction} {line}",
            adapter.add_sketch_constraint(line, None, direction),
        )
    for first, second in ((boss_face, shoulder_arc), (shoulder_arc, boss_lines[1])):
        check(
            "tangent boss shoulder radius",
            adapter.add_sketch_constraint(first, second, "tangent"),
        )
    for label, line in (
        ("outside-diameter reference", outside_ref),
        ("bore-diameter reference", bore_ref),
    ):
        check(
            f"{label} horizontal",
            adapter.add_sketch_constraint(line, None, "horizontal"),
        )
        check(
            f"{label} starts at faced end",
            adapter.add_sketch_constraint(
                f"{line}.start", "origin", "vertical_points"
            ),
        )
    check(
        "bore-diameter reference ends at boss end",
        adapter.add_sketch_constraint(
            f"{bore_ref}.end", f"{boss_lines[2]}.end", "vertical_points"
        ),
    )
    boss_outline = boss_lines[1]
    # The boss end rides the lower witness's end, so the overall length
    # below the view drives the revolve.
    check(
        "boss end over the lower witness end",
        adapter.add_sketch_constraint(
            f"{boss_lines[2]}.start", f"{lower[3]}.end", "vertical_points"
        ),
    )
    anchor_point_to_origin(
        adapter, f"{lower[0]}.start", 0.0, -OUTSIDE_DIA / 2.0, "lower witness start"
    )
    boss.record(None, '"OutsideDia" / 2')
    for label, point, value in (("FaceWidth", f"{lower[0]}.end", FACE_WIDTH),):
        dimension_between(
            adapter, f"{lower[0]}.start", point, "horizontal_distance", value,
            f"lower witness {label}",
        )
        boss.record(label, f'"{label}"')
    dimension_between(
        adapter,
        f"{lower[1]}.start",
        f"{lower[1]}.end",
        "vertical_distance",
        (OUTSIDE_DIA - BOSS_DIA) / 2.0,
        "lower witness step to the boss",
    )
    boss.record(None, '("OutsideDia" - "BossDia") / 2')
    dimension_between(
        adapter,
        f"{lower[0]}.start",
        f"{lower[3]}.end",
        "horizontal_distance",
        OVERALL_LENGTH,
        "boss OverallLength",
    )
    boss.record("OverallLength", '"FaceWidth" + "BossLength"')
    dimension_between(
        adapter,
        f"{lower[3]}.start",
        f"{lower[3]}.end",
        "horizontal_distance",
        BOSS_LENGTH - PIN_FROM_BOSS_END,
        "pin station from the boss end",
    )
    boss.record("PinFromBossEnd", '"BossLength" / 2')
    check(
        "pin-hole reference on the axis",
        adapter.add_sketch_constraint(
            f"{pin_ref}.center", "origin", "horizontal_points"
        ),
    )
    check(
        "pin-hole reference over the pin station",
        adapter.add_sketch_constraint(
            f"{pin_ref}.center", f"{lower[2]}.end", "vertical_points"
        ),
    )
    check(
        "pin-hole reference diameter",
        adapter.add_sketch_dimension(pin_ref, None, "diameter", PIN_DIA),
    )
    boss.record("PinHoleDia", None)
    add_diametric_linear_dimension(
        adapter,
        boss_axis,
        boss_outline,
        (-OVERALL_LENGTH / 2.0, BOSS_DIA / 2.0 + 5.0),
        "BossDia",
    )
    boss.record("BossDia", '"BossDia"')
    # Span stops at the tooth face to clarify which cylinder OutsideDia belongs
    # to; stays unnamed and unmarked (definition-only).
    dimension_between(
        adapter,
        f"{outside_ref}.start",
        f"{outside_ref}.end",
        "horizontal_distance",
        FACE_WIDTH,
        "outside-diameter reference span",
    )
    boss.record(None, None)
    add_diametric_linear_dimension(
        adapter,
        boss_axis,
        f"{outside_ref}.start",
        (-FACE_WIDTH / 2.0, OUTSIDE_DIA / 2.0 + 5.0),
        "OutsideDia",
    )
    boss.record("OutsideDia", '"OutsideDia"')
    add_diametric_linear_dimension(
        adapter,
        boss_axis,
        f"{bore_ref}.start",
        (-OVERALL_LENGTH / 2.0, BORE_DIAMETER / 2.0 + 3.0),
        "BoreDia",
    )
    boss.record("BoreDia", '"BoreDia"')
    check(
        "boss shoulder radius",
        adapter.add_sketch_dimension(shoulder_arc, None, "radial", rho),
    )
    boss.record("ShoulderRadius", '"ShoulderRadius"')
    # The profile's start sits on the axis at the tooth face: one alignment
    # relation plus one distance, driven by FaceWidth.
    anchor_point_to_origin(
        adapter, f"{boss_lines[0]}.start", -FACE_WIDTH, 0.0, "boss anchor"
    )
    boss.record("BossStart", '"FaceWidth"')
    ensure_fully_defined(adapter, "boss sketch")
    check("exit_sketch boss", adapter.exit_sketch())
    name_last_feature(adapter, "BossProfile")
    drive_jobs += boss.apply(adapter, "BossProfile")
    check(
        "revolve boss", adapter.create_revolve(RevolveParameters(angle=360.0))
    )
    name_last_feature(adapter, "Boss")
    # The shoulder arc adds its spandrel ring: area rho^2 (1 - pi/4), centroid
    # rho (10 - 3 pi) / (3 (4 - pi)) out from the boss, revolved (Pappus).
    spandrel = rho**2 * (1.0 - math.pi / 4.0)
    spandrel_r = BOSS_DIA / 2.0 + rho * (10.0 - 3.0 * math.pi) / (3.0 * (4.0 - math.pi))
    v_boss = (
        math.pi * (BOSS_DIA / 2.0) ** 2 * BOSS_LENGTH
        + 2.0 * math.pi * spandrel_r * spandrel
    )
    volume = volume_check(adapter, "hub boss", volume + v_boss, 0.01 * v_boss)

    # On-axis through bore (define_circle emits only the diameter dimension).
    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    define_circle(
        adapter, 0.0, 0.0, BORE_DIAMETER / 2.0, "bore", dims=bore,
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
    v_bore = math.pi * (BORE_DIAMETER / 2.0) ** 2 * OVERALL_LENGTH
    volume = volume_check(adapter, "bore", volume - v_bore, 0.01 * v_bore)

    # Named bore/central axis for view-independent assembly mate
    # selection (M6 mated-DOF drive train). Stays Axis2: the cross-hole comes
    # after it and creates no axis of its own.
    name_bore_axis(adapter, "Top Plane", 0.0, "Right Plane", 0.0, "bore axis")

    # Retention-pin cross-hole (dt_crank_pinion_spec): a native 1/8 in drill
    # radially through the boss wall on local -X at the boss's mid-length,
    # through-all so it exits the far wall too (the pin is flush both sides).
    # The station rides an offset plane whose distance is the printed
    # PinStation dimension; the Top plane pins the azimuth. Match-drilled at
    # assembly with the crankshaft, whose own hole carries the mesh clocking.
    check(
        "create_plane PinStationPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=PIN_STATION
            )
        ),
    )
    name_last_feature(adapter, "PinStationPlane")
    drive_jobs += [
        (
            name_dimensions(adapter, "PinStationPlane", ["PinStation"])[0],
            '"FaceWidth" + "BossLength" / 2',
        )
    ]
    wizard_hole_on_cylinder(
        adapter,
        PIN_HOLE_SPEC,
        [-BOSS_DIA / 2.0, 0.0, PIN_STATION],
        "retention-pin cross-hole",
        name="PinHole",
        point_planes=("PinStationPlane", "Top Plane"),
    )
    # Two boss walls = the full-cylinder cross-drill minus the bore's share.
    v_pin_hole = cross_hole_volume_mm3(PIN_DIA, BOSS_DIA) - cross_hole_volume_mm3(
        PIN_DIA, BORE_DIAMETER
    )
    volume = volume_check(
        adapter, "retention-pin cross-hole", volume - v_pin_hole, 0.02 * v_pin_hole
    )
    blank_reference_geometry(adapter, (("PinStationPlane", "PLANE"),))

    # Deferred drive equations, then re-check neutrality (each evaluates to the
    # as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    # Second rebuild tests the #906 silent boss-disappearance mode.
    force_rebuild(adapter)
    assert_boss_present(adapter, "driven crank pinion")
    # Explicit bands (mm, printed in inches via UNIT): PinFromBossEnd and
    # ShoulderRadius MAX. Bore (.3135 reamer, MHA-DT-11 turned to fit),
    # OutsideDia (.XXX), FaceWidth (.XX per machinist review r1,
    # 20261124T110807008Z), and BossDia use title-block/reamer rules (fit audit
    # 2026-11-23: MHA-DT-10.bore, .outside_dia).
    set_dimension_symmetric_tolerance(
        adapter,
        "BossProfile",
        "PinFromBossEnd",
        PIN_FROM_BOSS_END_TOL,
        places=PIN_FROM_BOSS_END_PLACES,
        display_unit=UNIT,
    )
    # The tooth-face shoulder: sharp up to its printed R MAX (dt_crank_pinion_spec).
    _shoulder_radius_max_limit(adapter)
    volume_check(
        adapter, "driven crank pinion (equations neutral)", volume, 0.01 * v_bore
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)

    # Mark manufacturing dimensions, apply part-owned decimal places
    # (drawing-simplicity-policy.md), and write title-block/gear-data properties.
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {"Gear Data": GEAR_DATA, "Manufacturing Notes": DRAWING_NOTES},
    )
    assert_boss_present(adapter, "crank pinion before save")
    return save_simplified_part(adapter, PART_NAME, disc.tooth_features)


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Build MHA-DT-02 cylinder-arbor pedestal (book ch. 13 / video 4).

Black-finished ferrous pedestal clamping one end of the stationary cylinder
arbor (two per machine; the north one is turned 180 deg about Y). Gears spin
freely on the arbor (dimensions.yaml ch. 13 "M6.2 keyway refutation"). Still
``t00393`` / keyframe ``v4_pinion_008`` (video 4) show a low rectangular foot
flange carrying a thin tapered strap up to a semicircular dome around the
clamp bore, here milled from 1018 bar.

Layout: foot flange on Top plane, centered on X; tapered strap rises +Y flush
with the foot's +Z (inner) face so the foot forms an L extending toward -Z
(PR7 review, ``v4_pinion_008``). Strap spans local z = -2..+8; U34c extended
the outboard foot ledge to z = -20..-2 for one #8 close-clearance hold-down
hole (ch. 12 p. 18 img09). Dome and clamp bore run along Z at y = BORE_HEIGHT.
The strap profile combines a trapezoid and a full-circle boss (per
``build_ch_connecting_rod``).

Dimensions: ``cad/config/dimensions.yaml`` ch. 13 "Drive supports".

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_arbor_pedestal.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_color, apply_material
from _check import check
from _com import _early_bound, _read_member
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _extrude import extrude_at_offset
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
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
from _sketch_chains import define_rectilinear_chain
from _sketch_circle import define_circle
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _part_pmi import author_part_pmi
from dt_arbor_pedestal_spec import (
    BORE_DIA,
    BORE_HEIGHT,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    FOOT_DEPTH,
    FOOT_HEIGHT,
    FOOT_NEAR_Z,
    FOOT_WIDTH,
    REFERENCE_SKETCHES,
    SCREW_HOLE_DIA,
    SCREW_HOLE_SPEC,
    SCREW_Z,
    SET_SCREW_HOLE_SPEC,
    SET_SCREW_Z,
    STRAP_INNER_Z,
    STRAP_ROOT_Z,
    STRAP_T,
    SURFACE_FINISHES,
    TAPER_TANGENT_X,
    TAPER_TANGENT_Y,
    TOP_RADIUS,
)
from _hole_spec import blind_cut_dia_mm
from _visibility import blank_reference_geometry
from _holes import (
    DIAMETER_TOLERANCE_MM,
    cross_hole_volume_mm3,
    wizard_hole_on_cylinder,
    wizard_holes,
)
import _telemetry

PART_NAME = "dt-arbor-pedestal"
MATERIAL = "Plain Carbon Steel"  # AISI 1018 bar (#4696 Q-D); see _appearance.apply_material
CAD_APPEARANCE = (0.28, 0.28, 0.30)  # neutral charcoal keeps drawing edges legible

# Geometry comes from dt_arbor_pedestal_spec (shared with the drawing).
# STRAP_T spans local z = STRAP_ROOT_Z..STRAP_INNER_Z (inner face at +8).
# The -Z ledge carries a #8 close-clearance hole for MHA-DT-VN-62 (#8-32 x 3/4
# fillister, McMaster 90280A197), transfer-punched into the base at assembly.
# SCREW_Z: ledge hole center, .75 from strap inner face.
# SET_SCREW_Z: #4-40 radial crown tap for MHA-DT-VN-64 (#743), .20 from inner face.

BORE_RADIUS = BORE_DIA / 2.0

# Dome sketch equations: bore-axis center and crown radius (dimensioned as a
# radius directly so the drawing does not need to convert a diameter).
DOME_DRIVES = {"DomeCy": '"BoreHeight"', "DomeRadius": '"TopRadius"'}

# Five drawing-reference lines (dt_arbor_pedestal_spec.REFERENCE_SKETCHES):
# (sketch, plane, dimension, start, end, orientation, value, drives).
# Top-plane sketch y is machine -Z; Front-plane y is machine +Y. Each line lies
# on the part outline starting from a real feature (drawing-guidelines.md rule 10).
# ``drives`` binds the value dimension and start-point origin anchors in creation order.
REFERENCE_LINES = (
    (
        "StrapDepthReference",
        "Top",
        "StrapDepth",
        (FOOT_WIDTH / 2.0, -STRAP_ROOT_Z),
        (FOOT_WIDTH / 2.0, -STRAP_INNER_Z),
        "vertical",
        STRAP_T,
        ('"StrapThickness"', '"FootWidth" / 2', '"StrapThickness" - "StrapInnerZ"'),
    ),
    (
        "HoldDownReference",
        "Top",
        "HoldDownLocation",
        (-FOOT_WIDTH / 2.0, -STRAP_INNER_Z),
        (-FOOT_WIDTH / 2.0, -SCREW_Z),
        "vertical",
        STRAP_INNER_Z - SCREW_Z,
        ('"StrapInnerZ" + "ScrewZ"', '"FootWidth" / 2', '"StrapInnerZ"'),
    ),
    (
        "HoleLateralReference",
        "Top",
        "HoleLateral",
        (-FOOT_WIDTH / 2.0, -FOOT_NEAR_Z),
        (0.0, -FOOT_NEAR_Z),
        "horizontal",
        FOOT_WIDTH / 2.0,
        ('"FootWidth" / 2', '"FootWidth" / 2', '"FootDepth" - "StrapInnerZ"'),
    ),
    (
        "BoreLateralReference",
        "Front",
        "BoreLateral",
        (-FOOT_WIDTH / 2.0, 0.0),
        (0.0, 0.0),
        "horizontal",
        FOOT_WIDTH / 2.0,
        ('"FootWidth" / 2', '"FootWidth" / 2'),
    ),
    (
        "SetScrewReference",
        "Top",
        "SetScrewLocation",
        (FOOT_WIDTH / 2.0, -STRAP_INNER_Z),
        (FOOT_WIDTH / 2.0, -SET_SCREW_Z),
        "vertical",
        STRAP_INNER_Z - SET_SCREW_Z,
        ('"StrapInnerZ" - "SetScrewZ"', '"FootWidth" / 2', '"StrapInnerZ"'),
    ),
)
if tuple(row[0] for row in REFERENCE_LINES) != REFERENCE_SKETCHES:
    raise AssertionError("REFERENCE_LINES and REFERENCE_SKETCHES disagree")


def _as_construction(adapter, entity_id: str) -> None:
    """Flag a registered sketch line as construction geometry via ISketchSegment."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _reference_line(
    adapter, sketch, plane, dimension, start, end, orientation, value, drives
) -> list[tuple[str, str]]:
    """Build one blanked reference-line sketch whose driving dimension is ``value``."""
    check(f"create_sketch {sketch}", adapter.create_sketch(plane))
    # Direct-to-DB: the line lies on an outline station and runs along a
    # sketch axis direction, so creation-time inference would snap in the
    # relations added below and over-define the sketch.
    set_sketch_direct_db(adapter, True)
    line = check(f"{sketch} line", adapter.add_line(*start, *end))
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, line)
    check(
        f"{sketch} {orientation}",
        adapter.add_sketch_constraint(line, None, orientation),
    )
    dimension_between(
        adapter, f"{line}.start", f"{line}.end", f"{orientation}_distance", value, sketch
    )
    anchor_point_to_origin(adapter, f"{line}.start", *start, sketch)
    ensure_fully_defined(adapter, f"{sketch} sketch")
    check(f"exit_sketch {sketch}", adapter.exit_sketch())
    name_last_feature(adapter, sketch)
    names = [dimension, *(f"{dimension}Anchor{i}" for i in range(1, len(drives)))]
    full = name_dimensions(adapter, sketch, names)
    measured = float(
        _early_bound(adapter.currentModel.Parameter(full[0]), "IDimension").SystemValue
    ) * 1000.0
    if abs(measured - value) > 1e-6:
        raise RuntimeError(f"{full[0]} measures {measured:g} mm, expected {value:g} mm")
    return list(zip(full, drives, strict=True))


@_telemetry.traced("appearance.hide_reference_sketches")
def _hide_reference_sketches(adapter) -> None:
    """Blank the drawing-reference sketches and prove each one reads hidden."""
    for name in REFERENCE_SKETCHES:
        blank_sketch(adapter, name)
    part = _early_bound(adapter.currentModel, "IPartDoc")
    shown = {
        name: visible
        for name in REFERENCE_SKETCHES
        # swVisibilityState_e: 1 hidden
        if (visible := int(_read_member(part.FeatureByName(name), "Visible"))) != 1
    }
    if shown:
        raise RuntimeError(f"reference sketches still visible after blanking: {shown}")
    _telemetry.event(
        "part.reference_sketches_hidden",
        sketches=", ".join(REFERENCE_SKETCHES),
        count=len(REFERENCE_SKETCHES),
    )


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Global variables (Tools > Equations). Keep the mm suffix because the
    # document is in inches. FootHeight and StrapThickness remain declared as
    # globals alongside the sketch-driven parameters.
    set_global(adapter, "FootWidth", f"{FOOT_WIDTH}mm")
    set_global(adapter, "FootDepth", f"{FOOT_DEPTH}mm")
    set_global(adapter, "StrapInnerZ", f"{STRAP_INNER_Z}mm")
    set_global(adapter, "FootHeight", f"{FOOT_HEIGHT}mm")
    set_global(adapter, "StrapThickness", f"{STRAP_T}mm")
    set_global(adapter, "TopRadius", f"{TOP_RADIUS}mm")
    set_global(adapter, "BoreDia", f"{BORE_DIA}mm")
    set_global(adapter, "BoreHeight", f"{BORE_HEIGHT}mm")
    set_global(adapter, "TangentX", f"{TAPER_TANGENT_X}mm")
    set_global(adapter, "TangentY", f"{TAPER_TANGENT_Y}mm")
    set_global(adapter, "ScrewZ", f"{-SCREW_Z}mm")
    set_global(adapter, "SetScrewZ", f"{SET_SCREW_Z}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Foot flange on the Top plane (sketch y = global -Z): X-centred, its far
    # edge on the strap inner face (z +8) and running FOOT_DEPTH outboard, so
    # the rectangle is anchored at its inner-west corner rather than centred.
    foot = SketchDims()
    check("create_sketch foot", adapter.create_sketch("Top"))
    half_width = FOOT_WIDTH / 2.0
    foot_points = [
        (-half_width, -STRAP_INNER_Z),
        (half_width, -STRAP_INNER_Z),
        (half_width, -FOOT_NEAR_Z),
        (-half_width, -FOOT_NEAR_Z),
    ]
    foot_lines = add_line_chain(adapter, foot_points)
    define_rectilinear_chain(
        adapter,
        foot_lines,
        foot_points,
        label="foot",
        dims=foot,
        names=["Width", "Depth", "FootWest", "FootInner"],
        drives=['"FootWidth"', '"FootDepth"', '"FootWidth" / 2', '"StrapInnerZ"'],
    )
    ensure_fully_defined(adapter, "foot sketch")
    check("exit_sketch foot", adapter.exit_sketch())
    name_last_feature(adapter, "FootProfile")
    drive_jobs += foot.apply(adapter, "FootProfile")
    check(
        "extrude foot",
        adapter.create_extrusion(ExtrusionParameters(depth=FOOT_HEIGHT)),
    )
    name_last_feature(adapter, "Foot")
    # Name the extrude depth so foot flange height can be marked for the drawing.
    foot_ht_dim = name_dimensions(adapter, "Foot", ["FootHt"])
    drive_jobs += [(foot_ht_dim[0], '"FootHeight"')]
    v_foot = FOOT_WIDTH * FOOT_DEPTH * FOOT_HEIGHT
    volume = volume_check(adapter, "foot", v_foot, 0.005 * v_foot)

    # True tangent strap: the sides start flush with the foot and meet the
    # concentric crown without a tolerance-sized step or visual kink.
    half_root = FOOT_WIDTH / 2.0
    half_tangent = TAPER_TANGENT_X
    tangent_y = TAPER_TANGENT_Y
    strap_rise = tangent_y - FOOT_HEIGHT
    strap = SketchDims()
    check("create_sketch strap", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    bottom = check(
        "strap bottom",
        adapter.add_line(-half_root, FOOT_HEIGHT, half_root, FOOT_HEIGHT),
    )
    check(
        "strap flank right",
        adapter.add_line(half_root, FOOT_HEIGHT, half_tangent, tangent_y),
    )
    top = check(
        "strap tangent chord",
        adapter.add_line(half_tangent, tangent_y, -half_tangent, tangent_y),
    )
    check(
        "strap flank left",
        adapter.add_line(-half_tangent, tangent_y, -half_root, FOOT_HEIGHT),
    )
    set_sketch_direct_db(adapter, False)
    for ent in (bottom, top):
        check(
            "strap horizontal",
            adapter.add_sketch_constraint(ent, None, "horizontal"),
        )
    check(
        "dimension strap root width",
        adapter.add_sketch_dimension(bottom, None, "linear", FOOT_WIDTH),
    )
    strap.record("StrapRootWidth", '"FootWidth"')
    anchor_point_to_origin(
        adapter, f"{bottom}.start", -half_root, FOOT_HEIGHT, "strap root corner"
    )
    strap.record("RootCornerX", '"FootWidth" / 2')
    strap.record("RootCornerY", '"FootHeight"')
    check(
        "dimension strap tangent chord",
        adapter.add_sketch_dimension(top, None, "linear", 2.0 * half_tangent),
    )
    strap.record("StrapTangentChord", '"TangentX" * 2')
    check(
        "dimension strap rise",
        adapter.add_sketch_dimension(
            f"{top}.start", f"{bottom}.end", "vertical_distance", strap_rise
        ),
    )
    strap.record("StrapRise", '"TangentY" - "FootHeight"')
    check(
        "dimension tangent point x",
        adapter.add_sketch_dimension(
            f"{top}.start", "origin", "horizontal_distance", half_tangent
        ),
    )
    strap.record("TangentX", '"TangentX"')
    ensure_fully_defined(adapter, "strap sketch")
    check("exit_sketch strap", adapter.exit_sketch())
    name_last_feature(adapter, "StrapProfile")
    drive_jobs += strap.apply(adapter, "StrapProfile")
    # Offset extrusion puts the strap flush with the foot's +Z face (L profile).
    extrude_at_offset(adapter, STRAP_T, STRAP_ROOT_Z)
    name_last_feature(adapter, "Strap")
    a_strap = (FOOT_WIDTH + 2.0 * half_tangent) / 2.0 * strap_rise
    v_strap = a_strap * STRAP_T
    volume = volume_check(adapter, "strap", volume + v_strap, 0.005 * v_strap)

    # Dome: a full circle boss centred on the bore station. The tangent strap
    # already contains the circle below its tangent chord, so the union adds
    # only the circular cap above that chord.
    # The crown prints as the radius it is, so the model dimensions it as one:
    # a diameter the sheet flips radial keeps its value and re-reads it as a
    # radius (v37 MHA-DT-02 printed R22 on an R11 part).
    dome = SketchDims()
    check("create_sketch dome", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        BORE_HEIGHT,
        TOP_RADIUS,
        "dome",
        dims=dome,
        names=("DomeX", "DomeCy", "DomeRadius"),
        drives=(None, DOME_DRIVES["DomeCy"], DOME_DRIVES["DomeRadius"]),
        size_dimension="radius",
    )
    ensure_fully_defined(adapter, "dome sketch")
    check("exit_sketch dome", adapter.exit_sketch())
    name_last_feature(adapter, "DomeProfile")
    drive_jobs += dome.apply(adapter, "DomeProfile")
    extrude_at_offset(adapter, STRAP_T, STRAP_ROOT_Z)
    name_last_feature(adapter, "Dome")
    chord_offset = tangent_y - BORE_HEIGHT
    cap_area = TOP_RADIUS**2 * math.acos(chord_offset / TOP_RADIUS) - (
        chord_offset * math.sqrt(TOP_RADIUS**2 - chord_offset**2)
    )
    v_dome = cap_area * STRAP_T
    volume = volume_check(adapter, "dome", volume + v_dome, 0.005 * v_dome)

    # Arbor clamp bore along Z at the drive height, through the strap. On-axis
    # in X (x 0): only the bore-height centre dim + the diameter are display
    # dims, so the "X" slot is ignored.
    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        BORE_HEIGHT,
        BORE_RADIUS,
        "bore",
        dims=bore,
        names=("BoreX", "BoreHeight", "BoreDia"),
        drives=(None, '"BoreHeight"', '"BoreDia"'),
    )
    ensure_fully_defined(adapter, "bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    name_last_feature(adapter, "BoreProfile")
    drive_jobs += bore.apply(adapter, "BoreProfile")
    check(
        "cut bore",
        adapter.create_cut_extrude(
            # Mid-plane cut depth spanning well past the offset strap band.
            ExtrusionParameters(depth=2.0 * FOOT_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Bore")
    v_bore = math.pi * BORE_RADIUS**2 * STRAP_T
    volume = volume_check(adapter, "bore", volume - v_bore, 0.01 * v_bore)

    # Flange hold-down hole (U34c): Hole Wizard #8 close-clearance through hole
    # on the -Z ledge at (0, SCREW_Z) from the flat foot bottom (y = 0) for the
    # MHA-DT-VN-62 fillister screw.
    screw_cut = wizard_holes(
        adapter,
        SCREW_HOLE_SPEC,
        [[0.0, 0.0, SCREW_Z]],
        (0.0, -1.0, 0.0),
        "flange hold-down hole (#8 close clearance)",
        name="ScrewHole",
        placement_dims=[((None, None), ("ScrewZ", '"ScrewZ"'))],
    )
    # Match wizard_holes' own tolerance band (see _holes).
    if abs(screw_cut.hole_dia_mm - SCREW_HOLE_DIA) > DIAMETER_TOLERANCE_MM:
        raise RuntimeError(
            f"flange hold-down hole cut Ø{screw_cut.hole_dia_mm:.4f} != "
            f"part-owned spec Ø{SCREW_HOLE_DIA}; wizard_holes should have forced "
            f"it to within {DIAMETER_TOLERANCE_MM} mm"
        )
    drive_jobs += screw_cut.placement_drive_jobs
    v_hole = math.pi * (SCREW_HOLE_DIA / 2.0) ** 2 * FOOT_HEIGHT
    volume = volume_check(adapter, "screw hole", volume - v_hole, 0.02 * v_hole)

    # Apex set-screw tap (#743, user ruling Q3): radial #4-40 tapped hole down
    # through the crown at strap mid-depth, stopped at the arbor bore.
    check(
        "create_plane SetScrewStationPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=SET_SCREW_Z
            )
        ),
    )
    name_last_feature(adapter, "SetScrewStationPlane")
    station_dim = name_dimensions(adapter, "SetScrewStationPlane", ["SetScrewZ"])
    drive_jobs += [(station_dim[0], '"SetScrewZ"')]
    wizard_hole_on_cylinder(
        adapter,
        SET_SCREW_HOLE_SPEC,
        [0.0, BORE_HEIGHT + TOP_RADIUS, SET_SCREW_Z],
        "apex set-screw tap (#4-40)",
        name="SetScrewTap",
        point_planes=("SetScrewStationPlane", "Right Plane"),
    )
    blank_reference_geometry(adapter, (("SetScrewStationPlane", "PLANE"),))
    # The tap drill removes the crown wall between the crown and the bore:
    # half of each perpendicular cross-hole volume, crown minus bore.
    tap_dia = blind_cut_dia_mm(SET_SCREW_HOLE_SPEC)
    v_tap = (
        cross_hole_volume_mm3(tap_dia, 2.0 * TOP_RADIUS)
        - cross_hole_volume_mm3(tap_dia, BORE_DIA)
    ) / 2.0
    volume = volume_check(adapter, "apex set-screw tap", volume - v_tap, 0.03 * v_tap)
    v_final = volume

    for row in REFERENCE_LINES:
        drive_jobs += _reference_line(adapter, *row)

    # Apply deferred equations and verify volume is unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven pedestal (equations neutral)", v_final, 0.01 * v_bore
    )
    _hide_reference_sketches(adapter)
    # Author decimal-place tolerances on the part (drawing-simplicity-policy.md).
    apply_drawing_precision(adapter, DRAWING_PRECISION)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, CAD_APPEARANCE)
    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(adapter, PART_NAME)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

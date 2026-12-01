r"""Build MHA-PD-22, the transgear drive collar (contract §1.2, round 10).

A brass collar reamed .2510 through and pressed on MHA-PD-08's straight
knurl, which alone carries the drive torque (owner ruling 2026-11-29 (#3902,
operation video 2:07/3:35)).  Its rear face reacts on the actual gear front F;
the body is supplied long and faced before the press.  The pilot seats the
thumbnut while the removable T24 floats 0.05..0.15 under it.  Both
dimensions and fitted acceptance live in ``pd_transgear_drive_collar_spec``.

Layout: axis local +Z (machine +Z, rearward), origin on the front (seat)
face, the Front Plane; the body runs z 0..LENGTH, the pilot in front of it.

* ``Axis1``: the bore axis (Top Plane x Right Plane), made first so the
  assembly mates always find it by that name.
* ``Body``: the turned Ø.689 body, the Ø.398 pilot and its root undercut.
* ``Bore``: the reamed bore through both; both mouths take the title
  block's edge break, so none is modelled.
* ``PinHoles``: the two drive-pin holes on local ±Y, cut from ``RearFace``
  through the body.

Datums: ``RearFace`` (z LENGTH), ``PilotFront`` (z -PILOT_LENGTH),
``DrivePinAxis1`` (+Y) and ``DrivePinAxis2`` (-Y), all hidden.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_drive_collar.py
"""

from __future__ import annotations

import math
import sys

import _telemetry
from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_tolerances import set_dimension_bilateral_tolerance
from _document_units import apply_package_model_units
from _fit_deviations import deviations
from _part_properties import part_drawing_unit
from _gtol_planar import PlanarFace
from _gtol_face_resolve import resolve_faces
from _visibility import blank_reference_geometry
from pd_transgear_drive_collar_spec import (
    BORE_DIA,
    BORE_PIN_WALL_WORST,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    DRIVE_PIN_COLLAR_RIM_WORST,
    ISOMETRIC_VIEW_NOTE,
    KNURL_TORQUE_CAPACITY_NMM,
    LENGTH,
    OD,
    OD_BAND,
    PILOT_DIA,
    PILOT_LENGTH,
    PILOT_WALL_WORST,
    PIN_CIRCLE_RADIUS,
    PIN_HOLE_DEPTH,
    PIN_HOLE_DIA,
    PIN_REAR_INSET_WORST,
    UNDERCUT_CORNER_R_MAX,
    UNDERCUT_DIA,
    UNDERCUT_WALL_WORST,
    UNDERCUT_WIDTH,
    UNIT,
)

PART_NAME = "pd-transgear-drive-collar"
MATERIAL = "Brass"  # C36000 free-machining brass (the registry row names it)

OD_R = OD / 2.0
PILOT_R = PILOT_DIA / 2.0
BORE_R = BORE_DIA / 2.0
PIN_HOLE_R = PIN_HOLE_DIA / 2.0
UNDERCUT_R = UNDERCUT_DIA / 2.0
# How far the through cuts run past the part into air.
_OVERRUN = 1.0


V_COLLAR = math.pi * OD_R**2 * LENGTH
V_PILOT = math.pi * PILOT_R**2 * PILOT_LENGTH
# The pilot-root undercut's ring, less its seat-face corner's quarter-torus
# (pi * integral of [(r+R-sqrt(R^2-u^2))^2 - r^2] du, u=0..R, on the floor's
# radius), which stays metal.
V_UNDERCUT = math.pi * (PILOT_R**2 - UNDERCUT_R**2) * UNDERCUT_WIDTH - 2.0 * math.pi * (
    (1.0 - math.pi / 4.0) * UNDERCUT_R * UNDERCUT_CORNER_R_MAX**2
    + (5.0 / 6.0 - math.pi / 4.0) * UNDERCUT_CORNER_R_MAX**3
)
V_BORE = math.pi * BORE_R**2 * (LENGTH + PILOT_LENGTH)
V_PIN_HOLES = 2.0 * math.pi * PIN_HOLE_R**2 * PIN_HOLE_DEPTH
V_TOTAL = V_COLLAR + V_PILOT - V_UNDERCUT - V_BORE - V_PIN_HOLES


def _reamed_bore(adapter) -> list[tuple[str, str]]:
    """The reamed bore's circle on the seat face, centred on the axis."""
    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        0.0,
        BORE_R,
        "collar bore",
        dims=bore,
        names=(None, None, "BoreDia"),
        drives=(None, None, '"BoreDia"'),
    )
    ensure_fully_defined(adapter, "bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    name_last_feature(adapter, "BoreProfile")
    return bore.apply(adapter, "BoreProfile")


def _reference(adapter, feature: str, name: str, nominal: float, what: str) -> None:
    """Save a nominal as REF (parenthesized), never an independent size
    acceptance: a length fitted at assembly, or a CNC target accepted by the
    mate's trial."""
    display, dimension = _named_dimension(adapter, feature, name)
    if abs(float(dimension.SystemValue) * 1000.0 - nominal) > 1e-6:
        raise RuntimeError(f"collar {name} reference does not match the {what}")
    tolerance = dimension.Tolerance
    if tolerance is None or int(tolerance.Type) != 0:
        raise RuntimeError(f"collar {name} has an independent size band")
    display.SetText(1, "(")
    display.SetText(2, ")")
    if (display.GetText(1), display.GetText(2)) != ("(", ")"):
        raise RuntimeError(f"collar {name} reference text did not persist")


def _fitted_length_reference(adapter, name: str, nominal: float) -> None:
    """Save a fitted nominal as REF, never an independent size acceptance."""
    _reference(adapter, "BodyProfile", name, nominal, "fitted nominal")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CreatePlaneParameters,
        ExtrusionParameters,
        RevolveParameters,
    )

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    # The mm suffix is load-bearing: the equation manager reads bare numbers in
    # document units (see build_dt_crankshaft).
    for name, value in (
        ("CollarDia", OD),
        ("CollarLength", LENGTH),
        ("PilotDia", PILOT_DIA),
        ("PilotLength", PILOT_LENGTH),
        ("UndercutDia", UNDERCUT_DIA),
        ("UndercutWidth", UNDERCUT_WIDTH),
        ("UndercutCornerR", UNDERCUT_CORNER_R_MAX),
        ("BoreDia", BORE_DIA),
        ("PinCircleRadius", PIN_CIRCLE_RADIUS),
        ("PinHoleDia", PIN_HOLE_DIA),
    ):
        set_global(adapter, name, f"{value}mm")

    # The bore axis before any other reference geometry, so it is Axis1.
    bore_axis = name_bore_axis(
        adapter, "Top Plane", 0.0, "Right Plane", 0.0, "collar bore axis"
    )
    if bore_axis != "Axis1":
        raise RuntimeError(f"the collar's bore axis is {bore_axis!r}, not Axis1")

    drive_jobs: list[tuple[str, str]] = []

    # --- Body and pilot: one stepped profile revolved about the axis -----------
    # Right sketch (u, v) maps to model (-Z, Y), the plane the *Right side view
    # looks at, so the turned diameters and both lengths print there (policy
    # drawing-guidelines.md rule 11 (turned parts read like the lathe)).  The seat face is u = 0; the body runs to the rear face at
    # u = -LENGTH, the pilot to its front face at u = +PILOT_LENGTH.  Both
    # lengths run from the seat face, the datum the T24 seats on.  A profile
    # turned the wrong way fails the volume gate and the planes' rebuild.
    # The pilot's root is undercut from the seat face to u = UNDERCUT_WIDTH,
    # its floor's corner at the seat face a tangent arc at R.004 MAX (the
    # MHA-PD-09 wheel's seat; owner ruling 2026-11-29 (#3902) 1/4-20 stud),
    # its step back up to the pilot sharp.
    body = SketchDims()
    check("create_sketch body profile", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    axis = check(
        "body axis centerline",
        adapter.add_centerline(-LENGTH, 0.0, PILOT_LENGTH, 0.0),
    )
    corner = UNDERCUT_CORNER_R_MAX
    rear_face, collar, seat_face = add_line_chain(
        adapter,
        [(-LENGTH, 0.0), (-LENGTH, OD_R), (0.0, OD_R), (0.0, UNDERCUT_R + corner)],
        close=False,
    )
    # CCW from the seat face (180 deg) to the undercut's floor (270 deg).
    root = check(
        "undercut root corner arc",
        adapter.add_arc(
            corner, UNDERCUT_R + corner, 0.0, UNDERCUT_R + corner, corner, UNDERCUT_R
        ),
    )
    floor, step, pilot, pilot_front, axis_edge = add_line_chain(
        adapter,
        [
            (corner, UNDERCUT_R),
            (UNDERCUT_WIDTH, UNDERCUT_R),
            (UNDERCUT_WIDTH, PILOT_R),
            (PILOT_LENGTH, PILOT_R),
            (PILOT_LENGTH, 0.0),
            (-LENGTH, 0.0),
        ],
        close=False,
    )
    set_sketch_direct_db(adapter, False)
    for line, relation in (
        (rear_face, "vertical"),
        (collar, "horizontal"),
        (seat_face, "vertical"),
        (floor, "horizontal"),
        (step, "vertical"),
        (pilot, "horizontal"),
        (pilot_front, "vertical"),
        (axis_edge, "horizontal"),
    ):
        check(
            f"body profile {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    for first, second in ((seat_face, root), (root, floor)):
        check(
            "tangent undercut root corner",
            adapter.add_sketch_constraint(first, second, "tangent"),
        )
    check(
        "body axis on the origin",
        adapter.add_sketch_constraint(
            f"{axis_edge}.end", "origin", "horizontal_points"
        ),
    )
    check(
        "seat face on the origin",
        adapter.add_sketch_constraint(
            f"{seat_face}.start", "origin", "vertical_points"
        ),
    )
    for name, line, u_mid, radius in (
        ("CollarDia", collar, -LENGTH / 2.0, OD_R),
        ("PilotDia", pilot, (UNDERCUT_WIDTH + PILOT_LENGTH) / 2.0, PILOT_R),
        ("UndercutDia", floor, UNDERCUT_WIDTH / 2.0, UNDERCUT_R),
    ):
        add_diametric_linear_dimension(
            adapter, axis, line, (u_mid, radius + 4.0), name
        )
        body.record(name, f'"{name}"')
    # The undercut's width runs from the seat face's foot (its root arc's
    # tangent point), not its top at the O.D., so both its points lie inside
    # detail B's fence and SolidWorks imports it there (farm run
    # 20261129T182321553Z: from the seat face's top it would not).
    for name, start, end, value in (
        ("CollarLength", f"{seat_face}.start", f"{rear_face}.end", LENGTH),
        ("PilotLength", f"{seat_face}.start", f"{pilot_front}.start", PILOT_LENGTH),
        ("UndercutWidth", f"{seat_face}.end", f"{step}.start", UNDERCUT_WIDTH),
    ):
        dimension_between(
            adapter, start, end, "horizontal_distance", value, f"body {name}"
        )
        body.record(name, f'"{name}"')
    check(
        "dimension undercut root corner",
        adapter.add_sketch_dimension(root, None, "radial", corner),
    )
    body.record("UndercutCornerR", '"UndercutCornerR"')
    ensure_fully_defined(adapter, "body profile sketch")
    check("exit_sketch body profile", adapter.exit_sketch())
    name_last_feature(adapter, "BodyProfile")
    drive_jobs += body.apply(adapter, "BodyProfile")
    check("revolve body", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Body")
    volume = volume_check(
        adapter, "collar body and undercut pilot", V_COLLAR + V_PILOT - V_UNDERCUT,
        0.005 * V_COLLAR,
    )

    # --- Reamed bore through pilot and body -----------------------------------
    drive_jobs += _reamed_bore(adapter)
    check(
        "cut bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(
                depth=2.0 * (LENGTH + PILOT_LENGTH + _OVERRUN), both_directions=True
            )
        ),
    )
    name_last_feature(adapter, "Bore")
    volume = volume_check(adapter, "bore", volume - V_BORE, 0.01 * V_BORE)

    # --- Datum planes -------------------------------------------------------------
    stations = (
        ("RearFace", LENGTH, '"CollarLength"'),
        ("PilotFront", -PILOT_LENGTH, '"PilotLength"'),
    )
    for plane, offset, expression in stations:
        check(
            f"create_plane {plane} (Front Plane {offset:+g})",
            adapter.create_plane(
                CreatePlaneParameters(
                    mode="offset", base_plane="Front Plane", offset=offset
                )
            ),
        )
        name_last_feature(adapter, plane)
        offset_dim = name_dimensions(adapter, plane, [f"{plane}Offset"])
        drive_jobs.append((offset_dim[0], expression))
    blank_reference_geometry(adapter, tuple((p, "PLANE") for p, _, _ in stations))


    # --- Drive-pin holes, reamed through ------------------------------------------
    # Sketched on RearFace (a Front-parallel sketch reads (x, y) = (X, Y)) and
    # cut toward the seat face, the cut's default opposite the sketch normal;
    # the overrun breaks out into the air beside the pilot (the holes' inner
    # edge r 5.81 clears the pilot's largest r 5.12).
    holes = SketchDims()
    check("create_sketch pin holes", adapter.create_sketch("RearFace"))
    for label, y in (("PinPos", PIN_CIRCLE_RADIUS), ("PinNeg", -PIN_CIRCLE_RADIUS)):
        define_circle(
            adapter,
            0.0,
            y,
            PIN_HOLE_R,
            f"drive-pin hole {label}",
            dims=holes,
            names=(None, f"{label}Y", f"{label}Dia"),
            drives=(None, '"PinCircleRadius"', '"PinHoleDia"'),
        )
    ensure_fully_defined(adapter, "pin-hole sketch")
    check("exit_sketch pin holes", adapter.exit_sketch())
    name_last_feature(adapter, "PinHoleProfile")
    drive_jobs += holes.apply(adapter, "PinHoleProfile")
    check(
        "cut pin holes",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=PIN_HOLE_DEPTH + _OVERRUN)
        ),
    )
    name_last_feature(adapter, "PinHoles")
    volume = volume_check(
        adapter, "drive-pin holes", volume - V_PIN_HOLES, 0.05 * V_PIN_HOLES
    )

    # The pins' axes: DrivePinAxis1 on local +Y, DrivePinAxis2 opposite.
    for axis_name, y in (
        ("DrivePinAxis1", PIN_CIRCLE_RADIUS),
        ("DrivePinAxis2", -PIN_CIRCLE_RADIUS),
    ):
        name_bore_axis(
            adapter,
            "Right Plane",
            0.0,
            "Top Plane",
            y,
            axis_name,
            drive_b='"PinCircleRadius"',
            drive_jobs=drive_jobs,
        )
        name_last_feature(adapter, axis_name)

    # Deferred drive equations, then re-check neutrality (each evaluates to the
    # as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dimension, expression in drive_jobs:
        drive_dimension(adapter, dimension, expression)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven collar (equations neutral)", V_TOTAL, 0.005 * V_TOTAL
    )
    _telemetry.info(
        f"drive collar walls (worst case): pin hole to rim "
        f"{DRIVE_PIN_COLLAR_RIM_WORST:.3f}, pilot over bore {PILOT_WALL_WORST:.3f}, "
        f"undercut over bore {UNDERCUT_WALL_WORST:.3f}, bore to pin hole "
        f"{BORE_PIN_WALL_WORST:.3f}; pressed pin end {PIN_REAR_INSET_WORST:.4f} min "
        f"inside the rear face; knurled press holds {KNURL_TORQUE_CAPACITY_NMM:.0f} N mm"
    )

    # Source-owned controls.  Body and pilot lengths are fitted at assembly
    # and remain REF on part and drawing.  The reamed bore and the two reamed
    # pin holes print their reamers' sizes with no band (the bore's knurl is
    # turned to it, the dowels are the pin holes' gauges, sheet note
    # REAM_NOTE): none carries a native band.  The two drive-pin offsets are
    # REF targets (below), accepted by the wheels' trial (sheet note
    # TRIAL_NOTE).
    set_dimension_bilateral_tolerance(
        adapter, "BodyProfile", "CollarDia", *deviations(OD_BAND), display_unit=UNIT
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    _fitted_length_reference(adapter, "CollarLength", LENGTH)
    _fitted_length_reference(adapter, "PilotLength", PILOT_LENGTH)
    _reference(adapter, "PinHoleProfile", "PinPosY", PIN_CIRCLE_RADIUS, "target")
    _reference(adapter, "PinHoleProfile", "PinNegY", PIN_CIRCLE_RADIUS, "target")
    resolve_faces(
        adapter.currentModel,
        {
            "collar actual rear reaction face": PlanarFace((0.0, 0.0, 1.0), LENGTH, tolerance_mm=1e-5),
        },
    )
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": DRAWING_NOTES,
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

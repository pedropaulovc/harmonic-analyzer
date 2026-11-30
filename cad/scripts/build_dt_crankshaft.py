r"""Build crankshaft MHA-DT-11 with its integral domed nose.

The cylindrical shaft starts at local y=0 where MHA-DT-06 and through-hub
MHA-DT-31 finish flush; the same-diameter spherical dome projects toward -Y so
the crank withdraws through the hub bore once taper pin MHA-DT-09 is pulled
(preserving the 8-mm face shift and bearing interfaces). Behind the hub, an
integral collar spigot seats removable sprocket MHA-PD-09, driven by two
MHA-DT-VN-67 dowels in blind reamed holes (ch. 23; ``dt_crankshaft_spec``).
Near the far end, a 1/8 in straight-pin cross-hole keys the 16T pinion hub
(ch12 p.19 page002_img02; ``dt_crank_pinion_spec``), clocked from -X toward -Z
so it aligns with the pinion's -X hole when assembled at ``rot_z(-seed)``.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_crankshaft.py
"""

from __future__ import annotations

import math
import sys

import _telemetry
from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound, _read_member
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import _feature_by_name, name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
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
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import set_dimension_bilateral_tolerance, set_dimension_symmetric_tolerance
from _fit_deviations import deviations
from _hole_spec import blind_cut_dia_mm
from _holes import cross_hole_volume_mm3, wizard_hole_on_cylinder, wizard_holes
from _part_pmi import author_part_pmi
from _visibility import blank_reference_geometry
from dt_crank_pinion_spec import (
    CRANKSHAFT_PIN_HOLE_PROCESS,
    PIN_CLOCKING_DEG as PINION_PIN_CLOCKING_DEG,
    PIN_DIA as PINION_PIN_DIA,
    PIN_HOLE_SPEC as PINION_PIN_HOLE_SPEC,
)
from dt_crankshaft_spec import (
    COLLAR_LENGTH,
    COLLAR_REAR,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    DRIVE_PIN_CIRCLE_RADIUS,
    DRIVE_PIN_DEPTH,
    DRIVE_PIN_DEPTH_TOL,
    DRIVE_PIN_FLOOR,
    DRIVE_PIN_HOLE_DIA,
    DRIVE_PIN_KNOCKOUT_DIA,
    DRIVE_PIN_KNOCKOUT_LENGTH,
    DRIVE_PIN_KNOCKOUT_SPEC,
    DRIVE_PIN_OFFSET_TOL,
    DRIVE_PIN_SPIGOT_RIM,
    DRIVE_PIN_SPIGOT_RIM_WORST,
    FIDUCIAL_MODEL_DEPTH,
    FIDUCIAL_MODEL_DIA,
    HOLE_CALLOUT_PRECISION,
    ISOMETRIC_VIEW_NOTE,
    JOURNAL_DIA,
    JOURNAL_START,
    JOURNAL_LENGTH,
    RELIEF_DIA,
    RELIEF_START,
    RELIEF_LENGTH,
    PINION_PIN_STATION_Y,
    PIN_HOLE_SPEC,
    PIN_HOLE_HEIGHT,
    PINION_SEAT_DIA,
    NECK_DIA_PLACES,
    NECK_DIA_TOL,
    SEAT_COLLAR,
    SEAT_STEP,
    SHAFT_DIA,
    SHAFT_DOME_HEIGHT,
    SHAFT_FIDUCIAL_RADIUS,
    SEAT_PINION,
    SHAFT_LENGTH,
    SHAFT_LENGTH_BAND,
    SPIGOT_DIA,
    SPIGOT_DIA_BAND,
    SURFACE_FINISHES,
    UNIT,
)
from crank_native_acceptance import assert_signed_circle_center

PART_NAME = "dt-crankshaft"
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring

# Dimensions live in dt_crankshaft_spec and dt_crank_hub_geometry. The collar
# reaches the post boss south face, the shaft north end stands proud of the 16T
# (owner ruling D1, SHAFT_END_PROUD_RANGE), and MHA-DT-09 crosses the hub behind
# the arm. Pinion pin station measures from SeatPinion (machine z = CRANKSHAFT_Z0 + y).

DOME_R = SHAFT_DIA / 2.0
DOME_SPHERE_R = (DOME_R**2 + SHAFT_DOME_HEIGHT**2) / (2.0 * SHAFT_DOME_HEIGHT)
V_DOME = (
    math.pi
    * SHAFT_DOME_HEIGHT**2
    * (3.0 * DOME_SPHERE_R - SHAFT_DOME_HEIGHT)
    / 3.0
)
_FIDUCIAL_AXIS = SHAFT_FIDUCIAL_RADIUS / math.sqrt(2.0)
FIDUCIAL_MODEL_X = -_FIDUCIAL_AXIS
FIDUCIAL_MODEL_Z = -_FIDUCIAL_AXIS
FIDUCIAL_SURFACE_Y = DOME_SPHERE_R - SHAFT_DOME_HEIGHT - math.sqrt(
    DOME_SPHERE_R**2 - SHAFT_FIDUCIAL_RADIUS**2
)


def _plane_normal(adapter, name: str) -> tuple[float, float, float]:
    """A reference plane's unit normal in model coordinates, read back from
    ``IRefPlane::Transform`` (the transform that takes the canonical Front-
    aligned plane to the actual one; its third rotation row is the normal)."""
    feature = _early_bound(_feature_by_name(adapter, name), "IFeature")
    plane = _early_bound(feature.GetSpecificFeature2(), "IRefPlane")
    data = [
        float(v) for v in _read_member(_read_member(plane, "Transform"), "ArrayData")
    ]
    return (data[6], data[7], data[8])


def _delete_feature(adapter, name: str, kind: str) -> None:
    """Select a feature by name and delete it (blank_sketch's Select2 recipe
    plus ``DeleteSelection2``, the channel assembly's delete path)."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = adapter.currentModel
    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(
        name, kind, 0, 0, 0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(f"cannot select {name!r} for deletion")
    if not model.Extension.DeleteSelection2(0):
        raise RuntimeError(f"DeleteSelection2 refused {name!r}")
    model.ClearSelection2(True)


def _angled_plane_containing(
    adapter,
    name: str,
    *,
    base_plane: str,
    pivot_axis: str,
    angle_deg: float,
    direction: tuple[float, float, float],
) -> None:
    """Build the angled plane through ``pivot_axis`` containing ``direction``.

    ``InsertRefPlane`` has two solutions per angle magnitude with undocumented
    sign convention; try ``+angle_deg``, verify its normal is perpendicular to
    ``direction``, and otherwise delete it and build ``-angle_deg``.
    """
    from solidworks_mcp.adapters.base import CreatePlaneParameters

    for attempt, signed in enumerate((angle_deg, -angle_deg)):
        check(
            f"create_plane {name} ({signed:+.4f} deg about {pivot_axis})",
            adapter.create_plane(
                CreatePlaneParameters(
                    mode="angle",
                    base_plane=base_plane,
                    angle=signed,
                    pivot_axis=pivot_axis,
                )
            ),
        )
        name_last_feature(adapter, name)
        normal = _plane_normal(adapter, name)
        off_plane = abs(sum(n * d for n, d in zip(normal, direction, strict=True)))
        _telemetry.info(
            f"{name}: attempt {attempt + 1} normal {normal}, |n.d| = {off_plane:.3e}"
        )
        if off_plane < 1e-6:
            return
        _delete_feature(adapter, name, "PLANE")
    raise RuntimeError(f"{name}: neither angled-plane solution contains {direction}")


# Far-end stations the drawing prints (drawing-guidelines.md rule 11 (turned parts read like the lathe)), each drawn on the
# StationReference sketch from its dome-root station and driven by the same
# globals as the feature it locates.
_STATIONS = {
    "PinionSeatStation": SEAT_STEP,
    "JournalInboardStation": JOURNAL_START + JOURNAL_LENGTH,
    "ReliefInboardStation": RELIEF_START + RELIEF_LENGTH,
    "ReliefOutboardStation": RELIEF_START,
    "JournalOutboardStation": JOURNAL_START,
    "CollarRearStation": COLLAR_REAR,
    "CollarSeatStation": SEAT_COLLAR,
    "PinHoleStation": PIN_HOLE_HEIGHT,
}
_STATION_DRIVES = {
    "PinionSeatStation": '"ShaftLength" - "PinionSeatStep"',
    "JournalInboardStation": '"ShaftLength" - "JournalStart" - "JournalLength"',
    "ReliefInboardStation": '"ShaftLength" - "ReliefStart" - "ReliefLength"',
    "ReliefOutboardStation": '"ShaftLength" - "ReliefStart"',
    "JournalOutboardStation": '"ShaftLength" - "JournalStart"',
    "CollarRearStation": '"ShaftLength" - "SeatCollar" - "CollarLength"',
    "CollarSeatStation": '"ShaftLength" - "SeatCollar"',
    "PinHoleStation": '"ShaftLength" - "PinHoleHeight"',
}


def _cut_annulus_inboard(
    adapter,
    name: str,
    *,
    start: float,
    start_global: str,
    turned_dia: float,
    inner_dia: float,
    inner_global: str,
    length: float,
    length_expr: str,
    drive_jobs: list[tuple[str, str]],
    witness_dim: str | None = None,
) -> float:
    """Turn a ``turned_dia`` section down to ``inner_dia`` inboard of ``start``.

    Cuts the annulus from ``<name>StartPlane`` using ``reverse_direction=True``
    since mid-body blind cuts default back toward Top
    (``memory/solidworks-modeling-pitfalls.md``). If ``witness_dim`` is given,
    adds a construction circle at ``turned_dia`` (driven by ``"ShaftDia"``) so
    the drawing can import the bare-land diameter onto that shoulder. Returns
    removed volume.
    """
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    plane = f"{name}StartPlane"
    check(
        f"create_plane {plane}",
        adapter.create_plane(
            CreatePlaneParameters(mode="offset", base_plane="Top Plane", offset=start)
        ),
    )
    name_last_feature(adapter, plane)
    start_dim = name_dimensions(adapter, plane, [start_global])
    drive_jobs += [(start_dim[0], f'"{start_global}"')]
    dims = SketchDims()
    check(f"create_sketch {name}", adapter.create_sketch(plane))
    define_circle(
        adapter, 0.0, 0.0, inner_dia / 2.0, f"{name} turned circle",
        dims=dims,
        names=(f"{name}Cx", f"{name}Cz", f"{name}DiaDim"),
        drives=(None, None, f'"{inner_global}"'),
    )
    define_circle(
        adapter, 0.0, 0.0, turned_dia / 2.0 + 1.0, f"{name} clearance circle",
        dims=dims,
        names=(f"{name}OuterCx", f"{name}OuterCz", f"{name}OuterDia"),
    )
    if witness_dim is not None:
        witness = define_circle(
            adapter, 0.0, 0.0, turned_dia / 2.0, f"{name} core witness circle",
            dims=dims,
            names=(None, None, witness_dim),
            drives=(None, None, '"ShaftDia"'),
        )
        segment = _early_bound(adapter._sketch_entities[witness], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"{name} core witness did not take construction flag")
    ensure_fully_defined(adapter, f"{name} sketch")
    check(f"exit_sketch {name}", adapter.exit_sketch())
    name_last_feature(adapter, f"{name}Profile")
    drive_jobs += dims.apply(adapter, f"{name}Profile")
    check(
        f"cut {name}",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=length, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, name)
    length_dim = name_dimensions(adapter, name, [f"{name}Length"])
    drive_jobs += [(length_dim[0], length_expr)]
    return math.pi * ((turned_dia / 2.0) ** 2 - (inner_dia / 2.0) ** 2) * length


def _collar_section(
    adapter,
    name: str,
    *,
    plane: str,
    station: float,
    station_expr: str,
    dia: float,
    dia_global: str,
    length: float,
    length_name: str,
    length_expr: str,
    drive_jobs: list[tuple[str, str]],
) -> float:
    """Extrude a Ø ``dia`` collar section inboard from a new datum at its front face.

    The Top-parallel datum ``plane`` at ``station`` is the section's own
    sketch plane, so the diameter the drawing drags onto the profile has its
    extension lines start on this section's silhouette.  The profile is
    ``<name>Profile`` with ``<name>DiaDim``; the blind extrude ``name``
    carries ``length_name``.  Returns the volume added over the shaft.
    """
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    check(
        f"create_plane {plane}",
        adapter.create_plane(
            CreatePlaneParameters(mode="offset", base_plane="Top Plane", offset=station)
        ),
    )
    name_last_feature(adapter, plane)
    plane_dim = name_dimensions(adapter, plane, [f"{plane}Offset"])
    drive_jobs += [(plane_dim[0], station_expr)]
    dims = SketchDims()
    check(f"create_sketch {name}", adapter.create_sketch(plane))
    define_circle(
        adapter,
        0.0,
        0.0,
        dia / 2.0,
        f"{name} circle",
        dims=dims,
        names=(f"{name}Cx", f"{name}Cz", f"{name}DiaDim"),
        drives=(None, None, f'"{dia_global}"'),
    )
    ensure_fully_defined(adapter, f"{name} sketch")
    check(f"exit_sketch {name}", adapter.exit_sketch())
    name_last_feature(adapter, f"{name}Profile")
    drive_jobs += dims.apply(adapter, f"{name}Profile")
    check(
        f"extrude {name}",
        adapter.create_extrusion(ExtrusionParameters(depth=length)),
    )
    name_last_feature(adapter, name)
    length_dim = name_dimensions(adapter, name, [length_name])
    drive_jobs += [(length_dim[0], length_expr)]
    return math.pi * ((dia / 2.0) ** 2 - (SHAFT_DIA / 2.0) ** 2) * length


def _volume(adapter) -> float:
    result = adapter.get_mass_properties()
    return result.data.volume if result.is_success else float("nan")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CreatePlaneParameters,
        ExtrusionParameters,
        RevolveParameters,
    )

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (mm suffixes required in this inch document).
    set_global(adapter, "ShaftDia", f"{SHAFT_DIA}mm")
    set_global(adapter, "ShaftLength", f"{SHAFT_LENGTH}mm")
    set_global(adapter, "JournalDia", f"{JOURNAL_DIA}mm")
    set_global(adapter, "JournalStart", f"{JOURNAL_START}mm")
    set_global(adapter, "JournalLength", f"{JOURNAL_LENGTH}mm")
    set_global(adapter, "ReliefDia", f"{RELIEF_DIA}mm")
    set_global(adapter, "ReliefStart", f"{RELIEF_START}mm")
    set_global(adapter, "ReliefLength", f"{RELIEF_LENGTH}mm")
    set_global(adapter, "PinionSeatDia", f"{PINION_SEAT_DIA}mm")
    set_global(adapter, "PinionSeatStep", f"{SEAT_STEP}mm")
    set_global(adapter, "PinHoleHeight", f"{PIN_HOLE_HEIGHT}mm")
    set_global(adapter, "PinionPinStation", f"{PINION_PIN_STATION_Y}mm")
    set_global(adapter, "PinionPinDia", f"{PINION_PIN_DIA}mm")
    set_global(adapter, "DomeHeight", f"{SHAFT_DOME_HEIGHT}mm")
    set_global(adapter, "FiducialDia", f"{FIDUCIAL_MODEL_DIA}mm")
    set_global(adapter, "FiducialDepth", f"{FIDUCIAL_MODEL_DEPTH}mm")
    # Sketch distance dimensions are unsigned magnitudes; the seeded point
    # coordinates below retain the witness's quadrant.
    set_global(adapter, "FiducialX", f"{abs(FIDUCIAL_MODEL_X)}mm")
    set_global(adapter, "FiducialZ", f"{abs(FIDUCIAL_MODEL_Z)}mm")
    set_global(adapter, "SeatCollar", f"{SEAT_COLLAR}mm")
    set_global(adapter, "CollarLength", f"{COLLAR_LENGTH}mm")
    set_global(adapter, "SpigotDia", f"{SPIGOT_DIA}mm")
    set_global(adapter, "DrivePinCircleRadius", f"{DRIVE_PIN_CIRCLE_RADIUS}mm")
    set_global(adapter, "DrivePinHoleDia", f"{DRIVE_PIN_HOLE_DIA}mm")
    set_global(adapter, "DrivePinDepth", f"{DRIVE_PIN_DEPTH}mm")

    drive_jobs: list[tuple[str, str]] = []

    # On-axis shaft circle (define_circle emits only the diameter dimension).
    shaft = SketchDims()
    check("create_sketch shaft", adapter.create_sketch("Top"))
    define_circle(
        adapter,
        0.0,
        0.0,
        SHAFT_DIA / 2.0,
        "shaft circle",
        dims=shaft,
        names=("ShaftCx", "ShaftCz", "ShaftDiaDim"),
        drives=(None, None, '"ShaftDia"'),
    )
    ensure_fully_defined(adapter, "shaft sketch")
    check("exit_sketch shaft", adapter.exit_sketch())
    name_last_feature(adapter, "ShaftProfile")
    drive_jobs += shaft.apply(adapter, "ShaftProfile")
    check(
        "extrude shaft",
        adapter.create_extrusion(ExtrusionParameters(depth=SHAFT_LENGTH)),
    )
    name_last_feature(adapter, "Shaft")
    depth_dim = name_dimensions(adapter, "Shaft", ["Depth"])
    drive_jobs += [(depth_dim[0], '"ShaftLength"')]
    v_shaft = math.pi * (SHAFT_DIA / 2.0) ** 2 * SHAFT_LENGTH
    volume_check(adapter, "shaft", v_shaft, 0.005 * v_shaft)

    # Integral same-diameter spherical dome on the outboard end.  Its base is
    # exactly the shaft cylinder, so no mushroom head or removable cap can trap
    # the crank behind the through hub.
    dome = SketchDims()
    check("create_sketch shaft dome", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    dome_axis = check(
        "dome axis",
        adapter.add_centerline(0.0, -SHAFT_DOME_HEIGHT, 0.0, 0.0),
    )
    dome_base = check(
        "dome base", adapter.add_line(0.0, 0.0, DOME_R, 0.0)
    )
    dome_arc = check(
        "dome arc",
        adapter.add_arc(
            0.0,
            DOME_SPHERE_R - SHAFT_DOME_HEIGHT,
            0.0,
            -SHAFT_DOME_HEIGHT,
            DOME_R,
            0.0,
        ),
    )
    dome_close = check(
        "dome closure",
        adapter.add_line(0.0, -SHAFT_DOME_HEIGHT, 0.0, 0.0),
    )
    set_sketch_direct_db(adapter, False)
    for label, first, second in (
        ("base-arc", f"{dome_base}.end", f"{dome_arc}.end"),
        ("arc-close", f"{dome_arc}.start", f"{dome_close}.start"),
        ("close-base", f"{dome_close}.end", f"{dome_base}.start"),
        ("axis start", f"{dome_axis}.start", f"{dome_arc}.start"),
        ("axis end", f"{dome_axis}.end", f"{dome_base}.start"),
    ):
        check(label, adapter.add_sketch_constraint(first, second, "coincident"))
    for label, entity, relation in (
        ("dome base", dome_base, "horizontal"),
        ("dome closure", dome_close, "vertical"),
        ("dome axis", dome_axis, "vertical"),
    ):
        check(label, adapter.add_sketch_constraint(entity, None, relation))
    anchor_point_to_origin(
        adapter, f"{dome_base}.start", 0.0, 0.0, "dome base"
    )
    check(
        "dome base radius",
        adapter.add_sketch_dimension(dome_base, None, "linear", DOME_R),
    )
    dome.record("DomeBaseR", '"ShaftDia" / 2')
    check(
        "dome height",
        adapter.add_sketch_dimension(
            f"{dome_arc}.start", "origin", "vertical_distance", SHAFT_DOME_HEIGHT
        ),
    )
    dome.record("DomeHeight", '"DomeHeight"')
    check(
        "dome sphere radius",
        adapter.add_sketch_dimension(dome_arc, None, "radial", DOME_SPHERE_R),
    )
    dome.record(
        "DomeSphereR",
        '("ShaftDia" / 2 * "ShaftDia" / 2 + "DomeHeight" * "DomeHeight") '
        '/ (2 * "DomeHeight")',
    )
    ensure_fully_defined(adapter, "shaft dome profile")
    check("exit_sketch shaft dome", adapter.exit_sketch())
    name_last_feature(adapter, "ShaftDomeProfile")
    drive_jobs += dome.apply(adapter, "ShaftDomeProfile")
    check(
        "revolve shaft dome",
        adapter.create_revolve(RevolveParameters(angle=360.0)),
    )
    name_last_feature(adapter, "ShaftDome")
    volume_check(
        adapter,
        "shaft with integral dome",
        v_shaft + V_DOME,
        0.005 * (v_shaft + V_DOME),
    )

    # Simple punched alignment witness on the dome, angularly aligned with the
    # arm witness.  The shallow cut is visual-only and never dimensioned.
    check(
        "create_plane ShaftFiducialPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset",
                base_plane="Top Plane",
                offset=FIDUCIAL_SURFACE_Y,
            )
        ),
    )
    name_last_feature(adapter, "ShaftFiducialPlane")
    fiducial = SketchDims()
    check(
        "create_sketch shaft fiducial",
        adapter.create_sketch("ShaftFiducialPlane"),
    )
    define_circle(
        adapter,
        FIDUCIAL_MODEL_X,
        -FIDUCIAL_MODEL_Z,
        FIDUCIAL_MODEL_DIA / 2.0,
        "shaft punch witness",
        dims=fiducial,
        names=("FiducialX", "FiducialZ", "FiducialDia"),
        drives=('"FiducialX"', '"FiducialZ"', '"FiducialDia"'),
    )
    ensure_fully_defined(adapter, "shaft fiducial sketch")
    check("exit_sketch shaft fiducial", adapter.exit_sketch())
    name_last_feature(adapter, "ShaftFiducialProfile")
    drive_jobs += fiducial.apply(adapter, "ShaftFiducialProfile")
    check(
        "cut shaft fiducial",
        adapter.create_cut_extrude(
            ExtrusionParameters(
                depth=2.0 * FIDUCIAL_MODEL_DEPTH,
                both_directions=True,
            )
        ),
    )
    name_last_feature(adapter, "PunchedFiducial")
    v_shaft_nose = _volume(adapter)

    # Integral journal: the original concentric extrusion and middle relief,
    # retaining the later rebuild-neutrality, signed witness and visibility gates.
    check(
        "create_plane JournalStartPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Top Plane", offset=JOURNAL_START
            )
        ),
    )
    name_last_feature(adapter, "JournalStartPlane")
    start_dim = name_dimensions(adapter, "JournalStartPlane", ["JournalStart"])
    drive_jobs += [(start_dim[0], '"JournalStart"')]
    journal = SketchDims()
    check("create_sketch bearing journal", adapter.create_sketch("JournalStartPlane"))
    define_circle(
        adapter, 0.0, 0.0, JOURNAL_DIA / 2.0, "bearing journal circle",
        dims=journal,
        names=("JournalCx", "JournalCz", "JournalDiaDim"),
        drives=(None, None, '"JournalDia"'),
    )
    ensure_fully_defined(adapter, "bearing journal sketch")
    check("exit_sketch bearing journal", adapter.exit_sketch())
    name_last_feature(adapter, "JournalProfile")
    drive_jobs += journal.apply(adapter, "JournalProfile")
    check(
        "extrude bearing journal",
        adapter.create_extrusion(ExtrusionParameters(depth=JOURNAL_LENGTH)),
    )
    name_last_feature(adapter, "Journal")
    journal_depth_dim = name_dimensions(adapter, "Journal", ["JournalLength"])
    drive_jobs += [(journal_depth_dim[0], '"JournalLength"')]
    v_with_seat = v_shaft_nose + math.pi * (
        (JOURNAL_DIA / 2.0) ** 2 - (SHAFT_DIA / 2.0) ** 2
    ) * JOURNAL_LENGTH
    volume_check(
        adapter, "shaft + bearing journal", v_with_seat, 0.005 * v_with_seat
    )
    v_with_seat -= _cut_annulus_inboard(
        adapter,
        "Relief",
        start=RELIEF_START,
        start_global="ReliefStart",
        turned_dia=JOURNAL_DIA,
        inner_dia=RELIEF_DIA,
        inner_global="ReliefDia",
        length=RELIEF_LENGTH,
        length_expr='"ReliefLength"',
        drive_jobs=drive_jobs,
    )
    volume_check(adapter, "journal relief", v_with_seat, 0.005 * v_with_seat)
    # Ø9.0 pinion seat (ruling (b)) from the seat step to the far end; profile
    # also carries NeckDiaDim (Ø9.5) for the bare inboard neck.
    v_with_seat -= _cut_annulus_inboard(
        adapter,
        "PinionSeat",
        start=SEAT_STEP,
        start_global="PinionSeatStep",
        turned_dia=SHAFT_DIA,
        inner_dia=PINION_SEAT_DIA,
        inner_global="PinionSeatDia",
        length=SHAFT_LENGTH - SEAT_STEP,
        length_expr='"ShaftLength" - "PinionSeatStep"',
        drive_jobs=drive_jobs,
        witness_dim="NeckDiaDim",
    )
    volume_check(
        adapter, "pinion seat step", v_with_seat, 0.005 * v_with_seat
    )

    check(
        "create_plane PinHoleStationPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Top Plane", offset=PIN_HOLE_HEIGHT
            )
        ),
    )
    name_last_feature(adapter, "PinHoleStationPlane")
    pin_station_dim = name_dimensions(
        adapter, "PinHoleStationPlane", ["PinHoleHeight"]
    )
    drive_jobs += [(pin_station_dim[0], '"PinHoleHeight"')]

    # Tapered MHA-DT-09 cross-hole through the shaft and MHA-DT-31 rear barrel.
    # It sits behind the arm at the shared station plane; Front Plane fixes the
    # radial clocking while the host face follows ShaftDia.
    pin_hole_dia = blind_cut_dia_mm(PIN_HOLE_SPEC)
    wizard_hole_on_cylinder(
        adapter,
        PIN_HOLE_SPEC,
        [-SHAFT_DIA / 2.0, PIN_HOLE_HEIGHT, 0.0],
        "tapered-pin cross-hole",
        name="PinHole",
        point_planes=("PinHoleStationPlane", "Front Plane"),
    )
    # Perpendicular cylinder-cylinder intersection volume.
    v_pin = cross_hole_volume_mm3(pin_hole_dia, SHAFT_DIA)
    v_final = v_with_seat - v_pin
    volume_check(adapter, "shaft + pin hole", v_final, 0.02 * v_pin)

    # Named shaft axis (Axis1, local +Y) for concentric pedestal and crank/pinion
    # mates (M6). Created before the pinion-pin hole so the clocking plane can
    # pivot on it.
    shaft_axis = name_bore_axis(
        adapter, "Front Plane", 0.0, "Right Plane", 0.0, "shaft axis"
    )

    # Pinion retention-pin cross-hole (ch12 p.19; dt_crank_pinion_spec; print
    # callout "MATCH DRILL WITH THE PINION"): 1/8 in through the pinion seat.
    # Because the assembly seats the pinion rot_z(-seed) (hole on local -X) and
    # this shaft ROT_X_POS90 (local z = machine -y), the entry direction is
    # (-cos s, 0, -sin s). _angled_plane_containing verifies the plane normal
    # because InsertRefPlane has two solutions per angle.
    check(
        "create_plane PinionPinStationPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Top Plane", offset=PINION_PIN_STATION_Y
            )
        ),
    )
    name_last_feature(adapter, "PinionPinStationPlane")
    pinion_station_dim = name_dimensions(
        adapter, "PinionPinStationPlane", ["PinionPinStation"]
    )
    drive_jobs += [(pinion_station_dim[0], '"PinionPinStation"')]
    clocking = math.radians(PINION_PIN_CLOCKING_DEG)
    entry_dir = (-math.cos(clocking), 0.0, -math.sin(clocking))
    _angled_plane_containing(
        adapter,
        "PinionPinClockingPlane",
        base_plane="Front Plane",
        pivot_axis=shaft_axis,
        angle_deg=PINION_PIN_CLOCKING_DEG,
        direction=entry_dir,
    )
    wizard_hole_on_cylinder(
        adapter,
        PINION_PIN_HOLE_SPEC,
        [
            PINION_SEAT_DIA / 2.0 * entry_dir[0],
            PINION_PIN_STATION_Y,
            PINION_SEAT_DIA / 2.0 * entry_dir[2],
        ],
        "pinion retention-pin cross-hole",
        name="PinionPinHole",
        point_planes=("PinionPinStationPlane", "PinionPinClockingPlane"),
    )
    v_pinion_pin = cross_hole_volume_mm3(PINION_PIN_DIA, PINION_SEAT_DIA)
    v_final -= v_pinion_pin
    volume_check(adapter, "shaft + pinion pin hole", v_final, 0.02 * v_pinion_pin)

    # ch. 23 seat collar, integral with the shaft (CONTRACT-crank): one seat
    # spigot, whose face on the SeatCollar datum is the removable sprocket's
    # seat, which the #25 plates wrapping the T12 pass over, and whose
    # CollarRear face bears on the post boss.
    v_final += _collar_section(
        adapter,
        "Spigot",
        plane="SeatCollar",
        station=SEAT_COLLAR,
        station_expr='"SeatCollar"',
        dia=SPIGOT_DIA,
        dia_global="SpigotDia",
        length=COLLAR_LENGTH,
        length_name="SpigotLength",
        length_expr='"CollarLength"',
        drive_jobs=drive_jobs,
    )
    volume_check(adapter, "shaft + seat collar", v_final, 0.005 * v_final)

    # Two blind flat-bottomed holes on SeatCollar for pressed MHA-DT-VN-67
    # dowels at local +Z (#1) and -Z (#2) (Top-parallel sketch: (u, v) = (x, -z)).
    # Mid-body cuts default toward Top (into air), so reverse_direction=True.
    pins = SketchDims()
    check("create_sketch drive-pin holes", adapter.create_sketch("SeatCollar"))
    for index, sketch_v in (
        (1, -DRIVE_PIN_CIRCLE_RADIUS),
        (2, DRIVE_PIN_CIRCLE_RADIUS),
    ):
        define_circle(
            adapter,
            0.0,
            sketch_v,
            DRIVE_PIN_HOLE_DIA / 2.0,
            f"drive-pin hole {index}",
            dims=pins,
            names=(None, f"DrivePinOffset{index}", f"DrivePinHoleDia{index}"),
            drives=(None, '"DrivePinCircleRadius"', '"DrivePinHoleDia"'),
        )
    ensure_fully_defined(adapter, "drive-pin hole sketch")
    check("exit_sketch drive-pin holes", adapter.exit_sketch())
    name_last_feature(adapter, "DrivePinProfile")
    drive_jobs += pins.apply(adapter, "DrivePinProfile")
    check(
        "cut drive-pin holes",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=DRIVE_PIN_DEPTH, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "DrivePinHoles")
    pin_depth_dim = name_dimensions(adapter, "DrivePinHoles", ["DrivePinDepth"])
    drive_jobs += [(pin_depth_dim[0], '"DrivePinDepth"')]
    v_pin_holes = 2.0 * math.pi * (DRIVE_PIN_HOLE_DIA / 2.0) ** 2 * DRIVE_PIN_DEPTH
    v_final -= v_pin_holes
    volume_check(
        adapter, "seat collar drive-pin holes", v_final, 0.05 * v_pin_holes
    )
    _telemetry.info(
        f"seat spigot rim (floor 1.5): drive-pin hole to the Ø{SPIGOT_DIA:g}"
        f" spigot {DRIVE_PIN_SPIGOT_RIM:.2f} nominal,"
        f" {DRIVE_PIN_SPIGOT_RIM_WORST:.2f} at the printed worst case"
    )
    # Single #54 Hole Wizard knockout feature drilled through from CollarRear
    # on each pin axis (+Y face sketch reads (x, z) as model (X, +/-Z)).
    knockout = wizard_holes(
        adapter,
        DRIVE_PIN_KNOCKOUT_SPEC,
        [
            [0.0, COLLAR_REAR, DRIVE_PIN_CIRCLE_RADIUS],
            [0.0, COLLAR_REAR, -DRIVE_PIN_CIRCLE_RADIUS],
        ],
        (0.0, 1.0, 0.0),
        "drive-pin knockout holes (#54 drill)",
        name="DrivePinKnockouts",
        expect_dia_mm=DRIVE_PIN_KNOCKOUT_DIA,
        placement_dims=[
            ((None, None), ("DrivePinKnockoutOffset1", '"DrivePinCircleRadius"')),
            # Vertical-distance dimensions are unsigned; the authored point
            # retains the -Z side.
            ((None, None), ("DrivePinKnockoutOffset2", '"DrivePinCircleRadius"')),
        ],
    )
    drive_jobs += knockout.placement_drive_jobs
    v_knockouts = (
        2.0 * math.pi * (DRIVE_PIN_KNOCKOUT_DIA / 2.0) ** 2 * DRIVE_PIN_KNOCKOUT_LENGTH
    )
    v_final -= v_knockouts
    volume_check(
        adapter, "seat collar drive-pin knockouts", v_final, 0.05 * v_knockouts
    )
    for plane, station, expr in (
        ("CollarRear", COLLAR_REAR, '"SeatCollar" + "CollarLength"'),
        ("DrivePinFloor", DRIVE_PIN_FLOOR, '"SeatCollar" + "DrivePinDepth"'),
    ):
        check(
            f"create_plane {plane} (Top Plane + {station:g})",
            adapter.create_plane(
                CreatePlaneParameters(
                    mode="offset", base_plane="Top Plane", offset=station
                )
            ),
        )
        name_last_feature(adapter, plane)
        plane_dim = name_dimensions(adapter, plane, [f"{plane}Offset"])
        drive_jobs += [(plane_dim[0], expr)]
    # The pins' axes for the drive-train mates: DrivePinAxis1 on local +Z
    # (machine -Y once placed), DrivePinAxis2 opposite; created after the
    # shaft's Axis1 so that name stays put.
    for axis_name, z in (
        ("DrivePinAxis1", DRIVE_PIN_CIRCLE_RADIUS),
        ("DrivePinAxis2", -DRIVE_PIN_CIRCLE_RADIUS),
    ):
        name_bore_axis(
            adapter,
            "Right Plane",
            0.0,
            "Front Plane",
            z,
            axis_name,
            drive_b='"DrivePinCircleRadius"',
            drive_jobs=drive_jobs,
        )
        name_last_feature(adapter, axis_name)

    # Drawing-only station reference on the Right plane (u, v -> -Z, Y; u < 0
    # prints up in the rotated *Right view). Baselines all axial stations from
    # the far faced end (drawing-guidelines.md rule 11; drawing-simplicity-policy.md)
    # on the shaft axis under the centreline, plus a dome-radius arc.
    stations = SketchDims()
    check("create_sketch station reference", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    overall_line = check(
        "overall reference line",
        adapter.add_line(0.0, -SHAFT_DOME_HEIGHT, 0.0, SHAFT_LENGTH),
    )
    station_lines = {}
    for name, station in _STATIONS.items():
        station_lines[name] = check(
            f"{name} reference line",
            adapter.add_line(0.0, SHAFT_LENGTH, 0.0, station),
        )
    # Counter-clockwise from the dome root corner down to the tip.
    dome_arc = check(
        "dome radius reference arc",
        adapter.add_arc(
            0.0,
            DOME_SPHERE_R - SHAFT_DOME_HEIGHT,
            -DOME_R,
            0.0,
            0.0,
            -SHAFT_DOME_HEIGHT,
        ),
    )
    # The 16T retention-pin cross-hole's size: a witness across the hole's
    # span along the axis, on the seat's printed-up silhouette (no ink), so its
    # REF Ø prints natively over the hole (a Hole Wizard callout cannot bind
    # the clocked hole's saddle rim).
    pin_witness = check(
        "pinion pin-hole reference line",
        adapter.add_line(
            -PINION_SEAT_DIA / 2.0,
            PINION_PIN_STATION_Y - PINION_PIN_DIA / 2.0,
            -PINION_SEAT_DIA / 2.0,
            PINION_PIN_STATION_Y + PINION_PIN_DIA / 2.0,
        ),
    )
    set_sketch_direct_db(adapter, False)
    for entity in (overall_line, *station_lines.values(), dome_arc, pin_witness):
        segment = _early_bound(adapter._sketch_entities[entity], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"station reference {entity} did not take construction flag")
    check(
        "overall reference vertical",
        adapter.add_sketch_constraint(overall_line, None, "vertical"),
    )
    for name, line in station_lines.items():
        check(
            f"{name} reference vertical",
            adapter.add_sketch_constraint(line, None, "vertical"),
        )
        check(
            f"{name} reference starts at the far end",
            adapter.add_sketch_constraint(
                f"{line}.start", f"{overall_line}.end", "coincident"
            ),
        )
    check(
        "dome radius reference ends at the tip",
        adapter.add_sketch_constraint(
            f"{dome_arc}.end", f"{overall_line}.start", "coincident"
        ),
    )
    check(
        "dome radius reference centre on the axis",
        adapter.add_sketch_constraint(f"{dome_arc}.center", "origin", "vertical_points"),
    )
    check(
        "dome radius reference starts at the dome root",
        adapter.add_sketch_constraint(f"{dome_arc}.start", "origin", "horizontal_points"),
    )
    check(
        "pinion pin-hole reference vertical",
        adapter.add_sketch_constraint(pin_witness, None, "vertical"),
    )
    # Dimensions in creation order; SketchDims renames them by that order.
    # Every anchor is named so its drive equation is applied (an unnamed
    # record drives nothing): the references follow the globals they restate.
    anchor_point_to_origin(
        adapter, f"{overall_line}.start", 0.0, -SHAFT_DOME_HEIGHT, "dome tip reference"
    )
    stations.record("DomeTipReference", '"DomeHeight"')
    dimension_between(
        adapter,
        f"{overall_line}.start",
        f"{overall_line}.end",
        "vertical_distance",
        SHAFT_LENGTH + SHAFT_DOME_HEIGHT,
        "overall length reference",
    )
    stations.record("OverallLength", '"ShaftLength" + "DomeHeight"')
    for name, line in station_lines.items():
        dimension_between(
            adapter,
            f"{line}.start",
            f"{line}.end",
            "vertical_distance",
            SHAFT_LENGTH - _STATIONS[name],
            f"{name} reference",
        )
        stations.record(name, _STATION_DRIVES[name])
    check(
        "dome radius reference",
        adapter.add_sketch_dimension(dome_arc, None, "radial", DOME_SPHERE_R),
    )
    stations.record(
        "DomeSphereRadius",
        '("ShaftDia" / 2 * "ShaftDia" / 2 + "DomeHeight" * "DomeHeight") '
        '/ (2 * "DomeHeight")',
    )
    anchor_point_to_origin(
        adapter,
        f"{pin_witness}.start",
        -PINION_SEAT_DIA / 2.0,
        PINION_PIN_STATION_Y - PINION_PIN_DIA / 2.0,
        "pinion pin-hole reference start",
    )
    stations.record("PinionPinWitnessRadius", '"PinionSeatDia" / 2')
    stations.record("PinionPinWitnessStart", '"PinionPinStation" - "PinionPinDia" / 2')
    dimension_between(
        adapter,
        f"{pin_witness}.start",
        f"{pin_witness}.end",
        "vertical_distance",
        PINION_PIN_DIA,
        "pinion pin-hole reference",
    )
    stations.record("PinionPinHoleDia", '"PinionPinDia"')
    ensure_fully_defined(adapter, "station reference sketch")
    check("exit_sketch station reference", adapter.exit_sketch())
    name_last_feature(adapter, "StationReference")
    drive_jobs += stations.apply(adapter, "StationReference")

    # Apply the deferred drive equations after the whole model + a rebuild
    # exists, then re-check neutrality (each equation evaluates to the as-built
    # value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    assert_signed_circle_center(
        adapter,
        "ShaftFiducialProfile",
        label="MHA-DT-11 punched fiducial",
        expected_sketch_xy_mm=(FIDUCIAL_MODEL_X, -FIDUCIAL_MODEL_Z),
        expected_model_xyz_mm=(
            FIDUCIAL_MODEL_X,
            FIDUCIAL_SURFACE_Y,
            FIDUCIAL_MODEL_Z,
        ),
    )
    # Shank, 2X journals, and 16T seat print as REF turned to their mates with
    # no band (fit audit 2026-11-23: MHA-DT-31.bore__MHA-DT-11.hub_shaft,
    # MHA-DT-11.journals, MHA-DT-10.bore__MHA-DT-11.pinion_seat).
    # Bare necks (2X): .375 at +/-.010.
    set_dimension_symmetric_tolerance(
        adapter, "PinionSeatProfile", "NeckDiaDim", NECK_DIA_TOL,
        places=NECK_DIA_PLACES, display_unit=UNIT,
    )
    # Unilateral shaft length band (SHAFT_LENGTH_BAND, hub clearance).
    set_dimension_bilateral_tolerance(
        adapter, "Shaft", "Depth", *deviations(SHAFT_LENGTH_BAND), display_unit=UNIT
    )
    # Collar functional bands (drawing-guidelines.md rule 4): spigot OD and
    # drive-pin hole offset/depth. Drive-pin diameters print .0930 reamer size
    # with no band (fit audit 2026-11-23, MHA-DT-11.drive_pin_holes); far-end
    # collar stations use the title-block .XXX grade (#2314).
    set_dimension_bilateral_tolerance(
        adapter, "SpigotProfile", "SpigotDiaDim", *deviations(SPIGOT_DIA_BAND), display_unit=UNIT
    )
    for index in (1, 2):
        set_dimension_symmetric_tolerance(
            adapter, "DrivePinProfile", f"DrivePinOffset{index}", DRIVE_PIN_OFFSET_TOL,
            display_unit=UNIT,
        )
    set_dimension_symmetric_tolerance(
        adapter, "DrivePinHoles", "DrivePinDepth", DRIVE_PIN_DEPTH_TOL, display_unit=UNIT
    )
    volume_check(adapter, "driven crankshaft (equations neutral)", v_final, 50.0)

    # The 16T's seat datum.  The through hub seats at the shaft's Top/origin
    # plane; the wheel's seat datums were made with the collar.
    check(
        f"create_plane SeatPinion (Top Plane, +{SEAT_PINION:.3f})",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset",
                base_plane="Top Plane",
                offset=SEAT_PINION,
            )
        ),
    )
    name_last_feature(adapter, "SeatPinion")
    # Every surviving plane (the rejected clocking attempt was deleted); the
    # seat datums stay selectable by name for the drive-train mates.
    blank_reference_geometry(
        adapter,
        tuple(
            (name, "PLANE")
            for name in (
                "ShaftFiducialPlane",
                "JournalStartPlane",
                "ReliefStartPlane",
                "PinionSeatStartPlane",
                "PinHoleStationPlane",
                "PinionPinStationPlane",
                "PinionPinClockingPlane",
                "SeatCollar",
                "CollarRear",
                "DrivePinFloor",
                "SeatPinion",
            )
        ),
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    # The drive-pin holes print through their native callout, which reads the
    # cut's own size and depth dimensions at these places.
    apply_drawing_precision(adapter, HOLE_CALLOUT_PRECISION)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": DRAWING_NOTES,
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
            # dt_crank_pinion_spec owns the PinionPinHole callout prefix so the two
            # prints of one matched fit can never disagree.
            "Pinion Pin Hole Process": CRANKSHAFT_PIN_HOLE_PROCESS,
        },
    )
    # Hide StationReference so assemblies do not render it (#880); drawings
    # unhide it per view via _drawing_hidden_sketches.
    blank_sketch(adapter, "StationReference")
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

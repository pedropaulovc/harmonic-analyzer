r"""Build the v2 cone pivot post and integrated crank pedestal.

Retains the harvested v2 diameters, cone-axis, foot, and mounting datums
(snapped to the inch print grid, #290), while growing the body from the
original 86 mm ch30 eight-view height to ``BLOCK_HEIGHT``
(``dt_cone_pivot_post_spec`` / ``dt_post_mount_stack``) so the raised 24DP
crank boss stays inside the host outline.

Part frame: body stands on Top at y=0, crank bore runs along +Z, and the cone
journal is yawed by the cone-line incline about Y. Installation rotates the
casting Ry(180) so the +Z crank boss faces machine -Z (ch30 p004). Emits
named mate references: ``ConeShaftNormal``, ``journal axis``, ``swing pivot``,
``mount east``, and ``mount west``.

Run only with SolidWorks already open::

    uv run python cad\scripts\build_dt_cone_pivot_post.py
"""

from __future__ import annotations

import math
import sys
from typing import Any

import _telemetry
from _appearance import CASTING_GREEN, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _part_properties import part_drawing_unit
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    blank_reference_sketches,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import (
    set_dimension_basic_tolerance,
    set_dimension_bilateral_tolerance,
)
from _fit_deviations import deviations
from _holes import HoleSpec, wizard_holes
from _named_views import octant_rotation
from _part_pmi import author_part_pmi
from solidworks_mcp.adapters.com_variant import double_array
from dt_cone_pivot_post_spec import (
    ATTACHMENT_CBORE_DEPTH,
    ATTACHMENT_CBORE_DIA,
    ATTACHMENT_SPACING,
    ATTACHMENT_THRU_DIA,
    ATTACHMENT_X,
    BASIC_DIMENSIONS,
    BLOCK_HEIGHT,
    BODY_DIA,
    BORE_DIA,
    BORE_HEIGHT,
    CONE_AXIS_VIEW,
    CONE_BOSS_DIA,
    CONE_BOSS_LENGTH,
    CONE_BOSS_NORTH_STATION,
    CRANK_ABOVE_CONE,
    CRANK_ABOVE_CONE_BAND,
    CRANK_BORE_DIA,
    CRANK_BORE_HEIGHT,
    CRANK_BOSS_DIA,
    CRANK_BOSS_END_Z,
    CRANK_BOSS_LENGTH,
    CRANK_BOSS_NEAR_Z,
    CRANK_BOSS_START_Z,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    GEOMETRIC_CONTROLS,
    HARVESTED_VOLUME_MM3,
    HEAD_BASE_Y,
    HEAD_DIA,
    HEAD_HEIGHT,
    INCLINE_DEG,
    JOURNAL_REFERENCE_LENGTH,
    JOURNAL_REFERENCE_X,
    JOURNAL_REFERENCE_Z,
    PART_DATUMS,
    JOURNAL_RIM_BREAK,
    SURFACE_FINISHES,
    UNIT,
)

PART_NAME = "dt-cone-pivot-post"
# Dimension-carrying reference sketches, saved hidden (#880); each drawing view
# unhides only the sketch it dimensions (_drawing_hidden_sketches), plus the
# parent elevation for Section A-A.
REFERENCE_SKETCHES = (
    "JournalPlanReference",
    "CrankBossStationReference",
    "ConeBossStationReference",
    "BoreSpacingReference",
)
# Short north ray for ConeBossStationReference incline; stays inside the cone bore gap in Section A-A.
CONE_STATION_REFERENCE_LENGTH = 2.0
MATERIAL = "Gray Cast Iron"

ATTACHMENT_HOLE_SPEC = HoleSpec(
    "counterbore_fillister",
    "1/4",
    overrides_mm={
        "HoleDiameter": ATTACHMENT_THRU_DIA,
        "CounterBoreDiameter": ATTACHMENT_CBORE_DIA,
        "CounterBoreDepth": ATTACHMENT_CBORE_DEPTH,
    },
)

# North boss end (thrust-collar bearing face, #914) in the part frame: journal
# axis runs through (0, BORE_HEIGHT, 0) along (sin I, 0, cos I) with mid-plane
# pads spanning +/-CONE_BOSS_LENGTH/2 from ConeShaftNormal, so the north annulus
# faces -(sin I, 0, cos I) between the pad OD and journal rim chamfer.
_INCLINE_RAD = math.radians(INCLINE_DEG)
BOSS_NORTH_NORMAL = (-math.sin(_INCLINE_RAD), 0.0, -math.cos(_INCLINE_RAD))
BOSS_NORTH_CENTRE = tuple(
    base + CONE_BOSS_LENGTH / 2.0 * n
    for base, n in zip((0.0, BORE_HEIGHT, 0.0), BOSS_NORTH_NORMAL)
)
BOSS_NORTH_AREA = (
    math.pi / 4.0 * (CONE_BOSS_DIA**2 - (BORE_DIA + 2.0 * JOURNAL_RIM_BREAK) ** 2)
)
# Match tolerances for the north annulus; the nearest other planar face (crank
# boss north face, normal to z) is 0.024 off square.
_FACE_SQUARE_TOL = 1e-9
_FACE_PLANE_TOL_MM = 1e-3
_FACE_AREA_TOL_MM2 = 0.01

BODY_RADIUS = BODY_DIA / 2.0
HEAD_RADIUS = HEAD_DIA / 2.0
BORE_RADIUS = BORE_DIA / 2.0
CRANK_BORE_RADIUS = CRANK_BORE_DIA / 2.0
CRANK_BOSS_RADIUS = CRANK_BOSS_DIA / 2.0
CONE_BOSS_RADIUS = CONE_BOSS_DIA / 2.0


def _simpson(f: Any, a: float, b: float, n: int = 4000) -> float:
    h = (b - a) / n
    s = f(a) + f(b) + sum((4.0 if k % 2 else 2.0) * f(a + k * h) for k in range(1, n))
    return s * h / 3.0


def _disc_column_integral(radius: float, column: Any) -> float:
    """``∫ 2*sqrt(r²-x²) * column(x) dx`` over ``|x| <= r``.

    The volume of a cylinder feature clipped by a second surface is the disc
    integral of the clipped column length; ``x = r sin t`` removes the
    square-root end-point singularity so Simpson converges (error < 1e-4 mm³
    at n=4000, checked against a 400k-point trapezoid).
    """
    return _simpson(
        lambda t: 2.0 * radius**2 * math.cos(t) ** 2 * column(radius * math.sin(t)),
        -math.pi / 2.0,
        math.pi / 2.0,
    )


def _head_surface_z(x: float) -> float:
    """|z| of the head cylinder; the spec guards nominal boss containment."""
    return math.sqrt(HEAD_RADIUS**2 - x * x)


# Per-feature analytic volumes (mm³) checked after each feature to localize
# wrong-way cuts immediately. Their sum matches HARVESTED_VOLUME_MM3 below.
MAIN_BODY_MM3 = math.pi * BODY_RADIUS**2 * BLOCK_HEIGHT
HEAD_SHELL_MM3 = math.pi * (HEAD_RADIUS**2 - BODY_RADIUS**2) * HEAD_HEIGHT
# Crank boss: CRANK_BOSS_DIA cylinder from z = CRANK_BOSS_START_Z to
# CRANK_BOSS_END_Z minus overlap inside the head (at each x, head spans |z| <= s(x)).
CRANK_BOSS_OUTSIDE_HEAD_MM3 = (
    math.pi * CRANK_BOSS_RADIUS** 2 * CRANK_BOSS_LENGTH
    - _disc_column_integral(
        CRANK_BOSS_RADIUS,
        lambda x: _head_surface_z(x) + min(-CRANK_BOSS_START_Z, _head_surface_z(x)),
    )
)
# Crank bore: full cylinder through solid material from station to boss end.
CRANK_BORE_MM3 = math.pi * CRANK_BORE_RADIUS**2 * CRANK_BOSS_LENGTH
# Cone pads: mid-plane cylinder of length CONE_BOSS_LENGTH yawed about Y through
# the post axis; body clips each column to |t| <= sqrt(R² - p²) regardless of yaw.
CONE_PADS_OUTSIDE_BODY_MM3 = (
    math.pi * CONE_BOSS_RADIUS** 2 * CONE_BOSS_LENGTH
    - _disc_column_integral(
        CONE_BOSS_RADIUS, lambda p: 2.0 * math.sqrt(BODY_RADIUS**2 - p * p)
    )
)
CONE_BORE_MM3 = math.pi * BORE_RADIUS**2 * CONE_BOSS_LENGTH
# Journal rim breaks: a 45-degree chamfer of JOURNAL_RIM_BREAK legs on each
# rim, its triangle (centroid BORE_RADIUS + leg/3 off the axis) revolved
# about the bore axis.  Each rim is picked by the point straight above the
# axis at its boss end.
JOURNAL_RIM_BREAKS_MM3 = (
    2.0 * math.pi * JOURNAL_RIM_BREAK**2 * (BORE_RADIUS + JOURNAL_RIM_BREAK / 3.0)
)
_CONE_AXIS_DIR = (-BOSS_NORTH_NORMAL[0], 0.0, -BOSS_NORTH_NORMAL[2])
JOURNAL_RIM_POINTS = tuple(
    [
        side * CONE_BOSS_LENGTH / 2.0 * _CONE_AXIS_DIR[0],
        BORE_HEIGHT + BORE_RADIUS,
        side * CONE_BOSS_LENGTH / 2.0 * _CONE_AXIS_DIR[2],
    ]
    for side in (-1.0, 1.0)
)
# Mounting holes: two through drills plus two counterbores; they clear the
# crank bore (|x| <= 5.72 against a hole edge at 9.87) and, drilled last, are
# not re-filled by any boss.
ATTACHMENT_HOLES_MM3 = 2.0 * (
    math.pi * (ATTACHMENT_THRU_DIA / 2.0) ** 2 * (BLOCK_HEIGHT - ATTACHMENT_CBORE_DEPTH)
    + math.pi * (ATTACHMENT_CBORE_DIA / 2.0) ** 2 * ATTACHMENT_CBORE_DEPTH
)
_ANALYTIC_FINAL_MM3 = (
    MAIN_BODY_MM3
    + HEAD_SHELL_MM3
    + CRANK_BOSS_OUTSIDE_HEAD_MM3
    - CRANK_BORE_MM3
    + CONE_PADS_OUTSIDE_BODY_MM3
    - CONE_BORE_MM3
    - JOURNAL_RIM_BREAKS_MM3
    - ATTACHMENT_HOLES_MM3
)
if abs(_ANALYTIC_FINAL_MM3 - HARVESTED_VOLUME_MM3) > 0.01:
    raise AssertionError(
        f"HARVESTED_VOLUME_MM3 {HARVESTED_VOLUME_MM3} differs from the "
        f"independent per-feature analytic sum {_ANALYTIC_FINAL_MM3:.4f}"
    )


def _transpose_rotation(rotation: tuple[float, ...]) -> tuple[float, ...]:
    return tuple(
        rotation[column + 3 * row]
        for column in range(3)
        for row in range(3)
    )


def _rotations_close(
    left: tuple[float, ...],
    right: tuple[float, ...],
    tolerance: float,
) -> bool:
    return len(left) == len(right) and max(
        abs(a - b) for a, b in zip(left, right, strict=True)
    ) <= tolerance


def _name_cone_axis_view(adapter: Any) -> None:
    """Persist the true-shape journal view used by the manufacturing drawing."""
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    extension = _early_bound(model.Extension, "IModelDocExtension")
    utility = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")

    built_in = tuple(float(value) for value in model.GetStandardViewRotation(7))
    row_isometric = octant_rotation(1, 1, 1)
    if _rotations_close(built_in, row_isometric, 1e-3):
        store = lambda rotation: rotation  # noqa: E731
    elif _rotations_close(built_in, _transpose_rotation(row_isometric), 1e-3):
        store = _transpose_rotation
    else:
        raise RuntimeError(
            f"*Isometric rotation {built_in!r} establishes no known convention"
        )

    incline = math.radians(INCLINE_DEG)
    sine = math.sin(incline)
    cosine = math.cos(incline)
    # View X is the cone-axis-normal direction in the model X-Z plane, view Y
    # is model +Y, and view Z points along the journal axis at the observer.
    row_rotation = (
        cosine,
        0.0,
        -sine,
        0.0,
        1.0,
        0.0,
        sine,
        0.0,
        cosine,
    )
    rotation = store(row_rotation)
    transform = utility.CreateTransform(
        double_array([*rotation, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0])
    )
    if transform is None:
        raise RuntimeError("failed to create cone-axis view transform")
    view = _early_bound(model.ActiveView, "IModelView")
    view.Orientation3 = transform
    model.NameView(CONE_AXIS_VIEW)
    readback = tuple(
        float(value)
        for value in (extension.GetNamedViewRotation(CONE_AXIS_VIEW) or ())
    )
    if not _rotations_close(readback, rotation, 1e-6):
        raise RuntimeError(
            f"cone-axis named view read back {readback!r}, expected {rotation!r}"
        )
    model.ShowNamedView2("*Isometric", 7)
    _telemetry.info(
        f"cone-axis named view {CONE_AXIS_VIEW!r}: rotation={readback!r}"
    )


def build(adapter: Any) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CreatePlaneParameters,
        ExtrusionParameters,
    )

    check("create_part", adapter.create_part())
    # IPS before any global, sketch or feature (#290).
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Name the vertical axis directly so assembly mates do not depend on Axis<N> order.
    name_bore_axis(
        adapter, "Front Plane", 0.0, "Right Plane", 0.0, "swing pivot"
    )
    name_last_feature(adapter, "swing pivot")
    check(
        "create ConeShaftNormal",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="angle",
                base_plane="Front Plane",
                # Harvested v2 plane has ReverseDirection=true; negative angle selects it.
                angle=-INCLINE_DEG,
                pivot_axis="swing pivot",
            )
        ),
    )
    name_last_feature(adapter, "ConeShaftNormal")

    # Explicit mm suffixes are required because this document uses inch units.
    globals_mm = {
        "MainBodyDia": BODY_DIA,
        "MainBodyHeight": BLOCK_HEIGHT,
        "HeadDia": HEAD_DIA,
        "HeadHeight": HEAD_HEIGHT,
        "CrankBossDia": CRANK_BOSS_DIA,
        "CrankBoreDia": CRANK_BORE_DIA,
        "ConeBossDia": CONE_BOSS_DIA,
        "JournalBoreDia": BORE_DIA,
        "JournalAxisY": BORE_HEIGHT,
        "CrankAboveCone": CRANK_ABOVE_CONE,
        "MountSpacing": ATTACHMENT_SPACING,
        "MountThruDia": ATTACHMENT_THRU_DIA,
        "MountCboreDia": ATTACHMENT_CBORE_DIA,
        "MountCboreDepth": ATTACHMENT_CBORE_DEPTH,
        # Drives both CrankInterfacePlane and the print's plan-station ray.
        "CrankBossNearZ": CRANK_BOSS_NEAR_Z,
        # Drives both the cone-boss extrude and Section A-A's half-length station ray.
        "ConeBossLength": CONE_BOSS_LENGTH,
        # Drives both journal rim chamfers (printed as a Section A-A leader note).
        "JournalRimBreak": JOURNAL_RIM_BREAK,
    }
    for name, value in globals_mm.items():
        set_global(adapter, name, f"{value}mm")
    set_global(adapter, "ConeIncline", f"{INCLINE_DEG}deg")
    # Locate the crank axis from the cone axis (U31) so the 16T:64T mesh spacing
    # is the independent parameter.
    set_global(adapter, "CrankAxisY", '"JournalAxisY" + "CrankAboveCone"')

    drive_jobs: list[tuple[str, str]] = []

    # 1. Main BODY_DIA body, from the unchanged foot to BLOCK_HEIGHT.
    main = SketchDims()
    check("create sketch MainBodyProfile", adapter.create_sketch("Top"))
    define_circle(
        adapter,
        0.0,
        0.0,
        BODY_RADIUS,
        "main body",
        dims=main,
        names=("MainBodyCx", "MainBodyCz", "MainBodyDia"),
        drives=(None, None, '"MainBodyDia"'),
    )
    ensure_fully_defined(adapter, "MainBodyProfile")
    check("exit sketch MainBodyProfile", adapter.exit_sketch())
    name_last_feature(adapter, "MainBodyProfile")
    drive_jobs += main.apply(adapter, "MainBodyProfile")
    check(
        "extrude MainBody",
        adapter.create_extrusion(ExtrusionParameters(depth=BLOCK_HEIGHT)),
    )
    name_last_feature(adapter, "MainBody")
    main_depth = name_dimensions(adapter, "MainBody", ["MainBodyHt"])
    drive_jobs.append((main_depth[0], '"MainBodyHeight"'))
    body_volume = MAIN_BODY_MM3
    volume_check(adapter, "v2 main body", body_volume, 0.001 * body_volume)

    # 2. HEAD_DIA head (dt_cone_pivot_post_spec) over HEAD_BASE_Y..BLOCK_HEIGHT.
    check(
        "create HeadBasePlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Top Plane", offset=HEAD_BASE_Y
            )
        ),
    )
    name_last_feature(adapter, "HeadBasePlane")
    drive_jobs.append(("D1@HeadBasePlane", '"MainBodyHeight" - "HeadHeight"'))
    head = SketchDims()
    check(
        "create sketch HeadProfile", adapter.create_sketch("HeadBasePlane")
    )
    define_circle(
        adapter,
        0.0,
        0.0,
        HEAD_RADIUS,
        "head",
        dims=head,
        names=("HeadCx", "HeadCz", "HeadDia"),
        drives=(None, None, '"HeadDia"'),
    )
    ensure_fully_defined(adapter, "HeadProfile")
    check("exit sketch HeadProfile", adapter.exit_sketch())
    name_last_feature(adapter, "HeadProfile")
    drive_jobs += head.apply(adapter, "HeadProfile")
    check(
        "extrude Head",
        adapter.create_extrusion(ExtrusionParameters(depth=HEAD_HEIGHT)),
    )
    name_last_feature(adapter, "Head")
    head_depth = name_dimensions(adapter, "Head", ["HeadHt"])
    drive_jobs.append((head_depth[0], '"HeadHeight"'))
    head_volume = body_volume + HEAD_SHELL_MM3
    volume_check(adapter, "v2 head", head_volume, 0.001 * head_volume)

    # 3. Straight crank boss along +Z from CrankInterfacePlane, then the bore.
    check(
        "create CrankInterfacePlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset",
                base_plane="Front Plane",
                offset=CRANK_BOSS_START_Z,
            )
        ),
    )
    name_last_feature(adapter, "CrankInterfacePlane")
    # SolidWorks stores a -Z offset as a positive distance with the plane
    # reversed, so drive it with the positive CrankBossNearZ global (a sign
    # slip shifts the boss by 42.75 mm).
    drive_jobs.append(("D1@CrankInterfacePlane", '"CrankBossNearZ"'))
    crank_boss = SketchDims()
    check(
        "create sketch CrankBossProfile",
        adapter.create_sketch("CrankInterfacePlane"),
    )
    define_circle(
        adapter,
        0.0,
        CRANK_BORE_HEIGHT,
        CRANK_BOSS_DIA / 2.0,
        "crank boss",
        dims=crank_boss,
        names=("CrankBossX", "CrankAxisY", "CrankBossDia"),
        drives=(None, '"CrankAxisY"', '"CrankBossDia"'),
    )
    ensure_fully_defined(adapter, "CrankBossProfile")
    check("exit sketch CrankBossProfile", adapter.exit_sketch())
    name_last_feature(adapter, "CrankBossProfile")
    drive_jobs += crank_boss.apply(adapter, "CrankBossProfile")
    check(
        "extrude CrankSprocketBoss",
        adapter.create_extrusion(ExtrusionParameters(depth=CRANK_BOSS_LENGTH)),
    )
    name_last_feature(adapter, "CrankSprocketBoss")
    name_dimensions(adapter, "CrankSprocketBoss", ["CrankBossLen"])
    volume = head_volume + CRANK_BOSS_OUTSIDE_HEAD_MM3
    volume_check(adapter, "v2 crank boss", volume, 0.001 * volume)

    # Explicitly reverse the cut into the boss (+Z) instead of relying on
    # SolidWorks auto-flipping an empty cut toward material (same pattern as
    # build_fr_top_frame's SetScrewPocket).
    crank_bore = SketchDims()
    check(
        "create sketch CrankBoreProfile",
        adapter.create_sketch("CrankInterfacePlane"),
    )
    define_circle(
        adapter,
        0.0,
        CRANK_BORE_HEIGHT,
        CRANK_BORE_RADIUS,
        "crank bore",
        dims=crank_bore,
        names=("CrankBoreX", "CrankBoreY", "CrankBoreDia"),
        drives=(None, '"CrankAxisY"', '"CrankBoreDia"'),
    )
    ensure_fully_defined(adapter, "CrankBoreProfile")
    check("exit sketch CrankBoreProfile", adapter.exit_sketch())
    name_last_feature(adapter, "CrankBoreProfile")
    drive_jobs += crank_bore.apply(adapter, "CrankBoreProfile")
    check(
        "cut CrankBore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=CRANK_BOSS_LENGTH, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "CrankBore")
    volume -= CRANK_BORE_MM3
    volume_check(adapter, "v2 crank bore", volume, 0.001 * volume)

    # 4. O17.2 pads and O12.2808 journal on the inclined v2 axis, mid-plane
    # extruded from ConeShaftNormal (avoid an on-axis revolve here, which causes
    # downstream Boolean failures on this casting geometry).
    cone_boss = SketchDims()
    check(
        "create sketch ConeBossProfile",
        adapter.create_sketch("ConeShaftNormal"),
    )
    define_circle(
        adapter,
        -BORE_HEIGHT,
        0.0,
        CONE_BOSS_DIA / 2.0,
        "inclined cone boss",
        dims=cone_boss,
        names=("JournalAxisY", "ConeBossY", "ConeBossDia"),
        # ConeShaftNormal's local X axis points down the model's -Y axis.
        # The horizontal distance is unsigned; the authored point retains the
        # negative side that places the bore at world Y=+JournalAxisY.
        drives=('"JournalAxisY"', None, '"ConeBossDia"'),
    )
    ensure_fully_defined(adapter, "ConeBossProfile")
    check("exit sketch ConeBossProfile", adapter.exit_sketch())
    name_last_feature(adapter, "ConeBossProfile")
    drive_jobs += cone_boss.apply(adapter, "ConeBossProfile")
    check(
        "extrude ConeShaftBoss",
        adapter.create_extrusion(
            ExtrusionParameters(depth=CONE_BOSS_LENGTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "ConeShaftBoss")
    boss_length = name_dimensions(adapter, "ConeShaftBoss", ["ConeBossLen"])
    drive_jobs.append((boss_length[0], '"ConeBossLength"'))
    volume += CONE_PADS_OUTSIDE_BODY_MM3
    volume_check(adapter, "v2 cone pads", volume, 0.001 * volume)

    journal_bore = SketchDims()
    check(
        "create sketch JournalBoreProfile",
        adapter.create_sketch("ConeShaftNormal"),
    )
    define_circle(
        adapter,
        -BORE_HEIGHT,
        0.0,
        BORE_RADIUS,
        "inclined journal bore",
        dims=journal_bore,
        names=("JournalAxisY", "JournalBoreY", "JournalBoreDia"),
        drives=('"JournalAxisY"', None, '"JournalBoreDia"'),
    )
    ensure_fully_defined(adapter, "JournalBoreProfile")
    check("exit sketch JournalBoreProfile", adapter.exit_sketch())
    name_last_feature(adapter, "JournalBoreProfile")
    drive_jobs += journal_bore.apply(adapter, "JournalBoreProfile")
    check(
        "cut ConeShaftBore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=CONE_BOSS_LENGTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "ConeShaftBore")
    # The bore runs boss face to boss face: its depth follows the boss's
    # length global, so a longer boss cannot leave a skin across the bore
    # (Codex P2 on #1642).
    bore_length = name_dimensions(adapter, "ConeShaftBore", ["ConeBoreLen"])
    drive_jobs.append((bore_length[0], '"ConeBossLength"'))
    volume -= CONE_BORE_MM3
    volume_check(adapter, "v2 cone bore", volume, 0.001 * volume)

    # 4b. Journal rim chamfers (dt_cone_pivot_post_spec.JOURNAL_RIM_BREAK),
    # bounding MHA-DT-04's bearing length and north collar thrust ring.
    check(
        "chamfer journal rims",
        adapter.add_chamfer(
            JOURNAL_RIM_BREAK, [list(point) for point in JOURNAL_RIM_POINTS]
        ),
    )
    name_last_feature(adapter, "JournalRimChamfer")
    rim_chamfer = name_dimensions(
        adapter, "JournalRimChamfer", ["JournalRimChamferLeg"]
    )
    drive_jobs.append((rim_chamfer[0], '"JournalRimBreak"'))
    volume -= JOURNAL_RIM_BREAKS_MM3
    volume_check(adapter, "v2 journal rim breaks", volume, 0.001 * volume)

    # 5. Two ANSI-inch 1/4 fillister counterbores in the top face (single Hole
    # Wizard feature). Must be drilled last because the Ø21.93 crank boss
    # overlaps both Ø7.14 thru holes; all transverse bosses stop below the top
    # face so it stays one +Y planar face.
    attachment_cut = wizard_holes(
        adapter,
        ATTACHMENT_HOLE_SPEC,
        [
            [ATTACHMENT_X, BLOCK_HEIGHT, 0.0],
            [-ATTACHMENT_X, BLOCK_HEIGHT, 0.0],
        ],
        (0.0, 1.0, 0.0),
        "mounting counterbores (1/4 fillister)",
        name="AttachmentScrewHoles",
        expect_dia_mm=ATTACHMENT_THRU_DIA,
        placement_dims=[
            (("MountWestX", '"MountSpacing" / 2'), (None, None)),
            # Horizontal-distance dimensions are unsigned; the authored point
            # retains the east/west side.
            (("MountEastX", '"MountSpacing" / 2'), (None, None)),
        ],
    )
    drive_jobs += attachment_cut.placement_drive_jobs
    volume -= ATTACHMENT_HOLES_MM3
    volume_check(adapter, "v2 mounting holes", volume, 0.001 * volume)

    # 6. Journal-plan reference sketch (Top plane, saved hidden and unhidden
    # in the drawing plan view): two construction centrelines carry the crank
    # and cone-journal axis directions so the plan incline is model-owned
    # (drawing-simplicity-policy.md).
    plan = SketchDims()
    check(
        "create sketch JournalPlanReference",
        adapter.create_sketch("Top"),
    )
    set_sketch_direct_db(adapter, True)
    # Top-plane sketch X = model +X, sketch Y = model -Z. Both rays start at
    # the origin so they enclose a single wedge; crossing lines caused
    # SolidWorks to report the 167.48 deg supplement regardless of text point
    # (AddSpecificDimension interprets text coordinates in model space).
    crank_axis_line = check(
        "crank axis reference ray",
        adapter.add_centerline(0.0, 0.0, 0.0, -CRANK_BOSS_END_Z),
    )
    journal_axis_line = check(
        "journal axis reference ray",
        adapter.add_centerline(
            0.0, 0.0, JOURNAL_REFERENCE_X, -JOURNAL_REFERENCE_Z
        ),
    )
    set_sketch_direct_db(adapter, False)
    check(
        "crank axis ray vertical",
        adapter.add_sketch_constraint(crank_axis_line, None, "vertical"),
    )
    for line, label in (
        (crank_axis_line, "crank axis ray"),
        (journal_axis_line, "journal axis ray"),
    ):
        check(
            f"{label} rooted on the post axis",
            adapter.add_sketch_constraint(
                f"{line}.start", "origin", "coincident"
            ),
        )
    check(
        "crank boss far face station",
        adapter.add_sketch_dimension(
            f"{crank_axis_line}.end", "origin", "vertical_distance", CRANK_BOSS_END_Z
        ),
    )
    plan.record("CrankBossFarZ")
    check(
        "journal reference ray length",
        adapter.add_sketch_dimension(
            journal_axis_line, None, "linear", JOURNAL_REFERENCE_LENGTH
        ),
    )
    plan.record("JournalRefLen")
    # Driving angular dimension linked to ConeIncline, with text placed on the
    # acute-wedge bisector in model coordinates (Top sketch y = model -Z; z=0
    # lands outside the wedge and yields the 167.48 deg supplement).
    _add_driving_plan_incline(
        adapter,
        journal_axis_line,
        crank_axis_line,
        "journal plan incline",
        expected_degrees=INCLINE_DEG,
    )
    plan.record("InclineAngle", '"ConeIncline"')
    ensure_fully_defined(adapter, "JournalPlanReference")
    check("exit sketch JournalPlanReference", adapter.exit_sketch())
    name_last_feature(adapter, "JournalPlanReference")
    drive_jobs += plan.apply(adapter, "JournalPlanReference")

    # 6b. Crank-boss north-face station sketch (Top plane, saved hidden):
    # kept separate from JournalPlanReference so views importing only the
    # station do not expose undimensioned plan rays (MHA-DT-05 sheet 2;
    # _drawing_hidden_sketches, r21).
    station = SketchDims()
    check(
        "create sketch CrankBossStationReference",
        adapter.create_sketch("Top"),
    )
    # Authored without inference, as the plan rays are, so the explicit
    # relations below are the only ones.
    set_sketch_direct_db(adapter, True)
    station_line = check(
        "crank boss north face reference ray",
        adapter.add_centerline(0.0, 0.0, 0.0, CRANK_BOSS_NEAR_Z),
    )
    set_sketch_direct_db(adapter, False)
    check(
        "station ray vertical",
        adapter.add_sketch_constraint(station_line, None, "vertical"),
    )
    check(
        "station ray rooted on the post axis",
        adapter.add_sketch_constraint(
            f"{station_line}.start", "origin", "coincident"
        ),
    )
    check(
        "crank boss near face station",
        adapter.add_sketch_dimension(
            f"{station_line}.end",
            "origin",
            "vertical_distance",
            CRANK_BOSS_NEAR_Z,
        ),
    )
    station.record("CrankBossStartZ", '"CrankBossNearZ"')
    ensure_fully_defined(adapter, "CrankBossStationReference")
    check("exit sketch CrankBossStationReference", adapter.exit_sketch())
    name_last_feature(adapter, "CrankBossStationReference")
    drive_jobs += station.apply(adapter, "CrankBossStationReference")

    # 6c. Cone-boss north-face station sketch on ConeAxisPlane (Section A-A
    # cutting plane, saved hidden): carries the post-axis-to-collar-face
    # station (MHA-DT-04) and incline angle using two origin-rooted rays.
    check(
        "create ConeAxisPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Top Plane", offset=BORE_HEIGHT
            )
        ),
    )
    name_last_feature(adapter, "ConeAxisPlane")
    drive_jobs.append(("D1@ConeAxisPlane", '"JournalAxisY"'))
    cone_station = SketchDims()
    check(
        "create sketch ConeBossStationReference",
        adapter.create_sketch("ConeAxisPlane"),
    )
    incline = math.radians(INCLINE_DEG)
    set_sketch_direct_db(adapter, True)
    # Sketch X is model +X and sketch Y model -Z, as on Top: the north face
    # centre is at model (-sin i, -cos i) * L/2 in (X, Z).
    cone_station_line = check(
        "cone boss north face reference ray",
        adapter.add_centerline(
            0.0,
            0.0,
            -CONE_BOSS_NORTH_STATION * math.sin(incline),
            CONE_BOSS_NORTH_STATION * math.cos(incline),
        ),
    )
    north_line = check(
        "cone station north reference ray",
        adapter.add_centerline(0.0, 0.0, 0.0, CONE_STATION_REFERENCE_LENGTH),
    )
    set_sketch_direct_db(adapter, False)
    check(
        "cone station north ray vertical",
        adapter.add_sketch_constraint(north_line, None, "vertical"),
    )
    for line, label in (
        (cone_station_line, "cone boss station ray"),
        (north_line, "cone station north ray"),
    ):
        check(
            f"{label} rooted on the post axis",
            adapter.add_sketch_constraint(
                f"{line}.start", "origin", "coincident"
            ),
        )
    check(
        "cone station north ray length",
        adapter.add_sketch_dimension(
            north_line, None, "linear", CONE_STATION_REFERENCE_LENGTH
        ),
    )
    cone_station.record("ConeStationRefLen")
    check(
        "cone boss north face station",
        adapter.add_sketch_dimension(
            cone_station_line, None, "linear", CONE_BOSS_NORTH_STATION
        ),
    )
    cone_station.record("ConeBossNorthZ", '"ConeBossLength" / 2')
    _add_driving_plan_incline(
        adapter,
        cone_station_line,
        north_line,
        "cone station incline",
        expected_degrees=INCLINE_DEG,
        toward_north=True,
    )
    cone_station.record("ConeStationIncline", '"ConeIncline"')
    ensure_fully_defined(adapter, "ConeBossStationReference")
    check("exit sketch ConeBossStationReference", adapter.exit_sketch())
    name_last_feature(adapter, "ConeBossStationReference")
    drive_jobs += cone_station.apply(adapter, "ConeBossStationReference")

    # 7. Bore-spacing reference sketch on ConeShaftNormal (local X = model -Y):
    # construction centreline from cone-bore centre to crank-bore centre carrying
    # the CrankAboveCone mesh band for the cone-axis view.
    spacing = SketchDims()
    check(
        "create sketch BoreSpacingReference",
        adapter.create_sketch("ConeShaftNormal"),
    )
    set_sketch_direct_db(adapter, True)
    spacing_line = check(
        "cone-to-crank bore spacing centreline",
        adapter.add_centerline(-BORE_HEIGHT, 0.0, -CRANK_BORE_HEIGHT, 0.0),
    )
    set_sketch_direct_db(adapter, False)
    check(
        "bore spacing line along the post axis",
        adapter.add_sketch_constraint(spacing_line, None, "horizontal"),
    )
    # A point pair takes HORIZPOINTS: swConstraintType_HORIZONTAL applies only
    # to lines, and on a point and the origin it was accepted without holding
    # the point (r6 farm: the sketch stayed under-defined).
    check(
        "bore spacing line rooted on the post axis",
        adapter.add_sketch_constraint(
            f"{spacing_line}.start", "origin", "horizontal_points"
        ),
    )
    check(
        "cone bore centre height",
        adapter.add_sketch_dimension(
            f"{spacing_line}.start", "origin", "horizontal_distance", BORE_HEIGHT
        ),
    )
    spacing.record("SpacingConeY", '"JournalAxisY"')
    check(
        "crank above cone spacing",
        adapter.add_sketch_dimension(
            spacing_line, None, "linear", CRANK_ABOVE_CONE
        ),
    )
    spacing.record("CrankAboveCone", '"CrankAboveCone"')
    ensure_fully_defined(adapter, "BoreSpacingReference")
    check("exit sketch BoreSpacingReference", adapter.exit_sketch())
    name_last_feature(adapter, "BoreSpacingReference")
    drive_jobs += spacing.apply(adapter, "BoreSpacingReference")

    # Apply all neutral equations only after every referenced dimension exists.
    force_rebuild(adapter)
    for dimension, expression in drive_jobs:
        drive_dimension(adapter, dimension, expression)
    force_rebuild(adapter)
    volume_check(
        adapter,
        "v2 harvested final",
        HARVESTED_VOLUME_MM3,
        0.001 * HARVESTED_VOLUME_MM3,
    )
    # Explicit tolerance bands: CrankAboveCone carries the 16T:64T mesh band
    # (dt_cone_pivot_post_spec.CRANK_ABOVE_CONE_BAND). Both bores print the
    # .4385 reamer size with no band since MHA-DT-11 and MHA-DT-04 journals are
    # turned to fit (fit audit 2026-11-23 F02). Collar face station (owner
    # ruling 2026-11-24, audit part 2 C9) and all other cast/mount dimensions
    # use title-block general tolerances.
    set_dimension_bilateral_tolerance(
        adapter,
        "BoreSpacingReference",
        "CrankAboveCone",
        *deviations(CRANK_ABOVE_CONE_BAND),
        display_unit=UNIT,
    )
    # Name-selected assembly references: journal axis from its cylindrical face,
    # vertical axes from plane intersections (screen-projection independent).
    _create_feature_cylinder_axis(
        adapter,
        "ConeShaftBoss",
        CONE_BOSS_DIA / 2.0,
        "journal axis",
    )
    for label, x in (("mount west", ATTACHMENT_X), ("mount east", -ATTACHMENT_X)):
        name_bore_axis(
            adapter, "Front Plane", 0.0, "Right Plane", x, label
        )
        name_last_feature(adapter, label)
    _create_face_plane(
        adapter,
        BOSS_NORTH_NORMAL,
        BOSS_NORTH_CENTRE,
        BOSS_NORTH_AREA,
        "BossNorth",
    )

    apply_material(adapter, MATERIAL)
    apply_color(adapter, CASTING_GREEN)
    _name_cone_axis_view(adapter)
    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    # Author BASIC locators on the saved part so SLDDRW reopen retains their
    # frames without mutating the part in memory (#4558).
    basic_authored: set[str] = set()
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        for dim_name in sorted(dimension_names & BASIC_DIMENSIONS):
            set_dimension_basic_tolerance(adapter, feature_name, dim_name)
            basic_authored.add(dim_name)
    if basic_authored != set(BASIC_DIMENSIONS):
        raise RuntimeError(
            f"unmatched BASIC dimensions: {sorted(set(BASIC_DIMENSIONS) - basic_authored)}"
        )
    # Decimal places select the title-block general band and are owned by the part.
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_part_pmi(
        adapter,
        datums=PART_DATUMS,
        controls=GEOMETRIC_CONTROLS,
        surface_finishes=SURFACE_FINISHES,
    )
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {"Manufacturing Notes": DRAWING_NOTES},
    )
    _blank_reference_geometry(
        adapter,
        (
            ("ConeShaftNormal", "PLANE"),
            ("HeadBasePlane", "PLANE"),
            ("CrankInterfacePlane", "PLANE"),
            # Auto-named planes from name_bore_axis for the mount axes;
            # SolidWorks numbers them after the four planes above (ConeAxisPlane
            # is the fourth) regardless of renames.
            ("Plane5", "PLANE"),
            ("Plane6", "PLANE"),
            ("BossNorth", "PLANE"),
            ("ConeAxisPlane", "PLANE"),
            ("swing pivot", "AXIS"),
            ("journal axis", "AXIS"),
            ("mount west", "AXIS"),
            ("mount east", "AXIS"),
        ),
    )
    blank_reference_sketches(adapter, REFERENCE_SKETCHES)
    return save_part_and_images(adapter, PART_NAME)


@_telemetry.traced("dim.driving_plan_incline", label_param="label")
def _add_driving_plan_incline(
    adapter: Any,
    journal_line: str,
    crank_line: str,
    label: str,
    *,
    expected_degrees: float,
    toward_north: bool = False,
) -> None:
    """Create a driving acute angular dimension between two origin-rooted rays.

    Selects both rays as segments (selecting one segment plus its vertex never
    yields an angular control; see ``diag_mcmaster_lib``). Places the text point
    on the acute bisector at 20 mm from the origin, passing sketch y in both the
    y and -z slots so it lands inside the wedge whether SolidWorks reads sketch
    or model space. Verifies the acute value before switching to driving so a
    supplement cannot swing the ray.
    """
    from solidworks_mcp.adapters import sw_type_info as _sw_type_info
    from solidworks_mcp.adapters.solidworks.sketch import _select_sketch_entities

    text_radius_m = 0.020
    half = math.radians(expected_degrees / 2.0)
    side = -1.0 if toward_north else 1.0
    text_x = side * text_radius_m * math.sin(half)
    text_y = -side * text_radius_m * math.cos(half)
    model = adapter.currentModel
    model.ClearSelection2(True)
    _select_sketch_entities(adapter, [journal_line, crank_line], 0)
    extension = _sw_type_info.early_bound_or_flag(
        model.Extension, "IModelDocExtension", "AddSpecificDimension"
    )
    display, status = extension.AddSpecificDimension(
        text_x,
        text_y,
        -text_y,
        3,  # swDimensionType_e.swAngularDimension
        0,
    )
    model.ClearSelection2(True)
    if display is None:
        raise RuntimeError(f"{label}: AddSpecificDimension(angular) failed ({status})")
    display = _early_bound(display, "IDisplayDimension")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    expected_rad = math.radians(expected_degrees)
    actual_rad = abs(float(dimension.SystemValue))
    if abs(actual_rad - expected_rad) > 1e-8:
        raise RuntimeError(
            f"{label}: angular dimension measured {math.degrees(actual_rad):.6f} "
            f"deg, expected {expected_degrees:.6f} deg"
        )
    dimension.DrivenState = 2  # swDimensionDrivenState_e.swDimensionDriving
    if int(dimension.DrivenState) != 2:
        raise RuntimeError(f"{label}: angular dimension did not become driving")
    _telemetry.success(f"driving plan incline {label}: {expected_degrees:.4f} deg")


@_telemetry.traced("reference.axis_from_feature_cylinder", label_param="label")
def _create_feature_cylinder_axis(
    adapter: Any,
    feature_name: str,
    radius_mm: float,
    label: str,
) -> None:
    """Create an axis from an exact feature-owned cylindrical face.

    Coordinate picks are view-dependent and selected ``MainBody`` in the
    generated post even when the point lay on the small inclined pad. Walking
    only ``ConeShaftBoss``'s created faces makes the ownership explicit and
    costs four surface reads instead of scanning the part's complete B-rep.
    """
    from solidworks_mcp.adapters import sw_type_info

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    part = sw_type_info.early_bound_doc(adapter.currentModel)
    feature = part.FeatureByName(feature_name)
    if feature is None:
        raise RuntimeError(f"axis {label}: feature {feature_name!r} not found")
    feature = _early_bound(feature, "IFeature")
    candidates: list[tuple[float, Any]] = []
    for face in feature.GetFaces() or []:
        face = _early_bound(face, "IFace2")
        surface = _early_bound(face.GetSurface(), "ISurface")
        if not surface.IsCylinder():
            continue
        parameters = tuple(float(value) for value in surface.CylinderParams)
        if abs(parameters[6] * 1000.0 - radius_mm) > 0.001:
            continue
        candidates.append((float(face.GetArea()), face))
    if not candidates:
        raise RuntimeError(
            f"axis {label}: {feature_name!r} has no cylinder at r={radius_mm:g} mm"
        )

    face = max(candidates, key=lambda row: row[0])[1]
    model.ClearSelection2(True)
    selectable = _early_bound(face, "IEntity")
    if not selectable.Select2(False, 0):
        raise RuntimeError(f"axis {label}: exact cylindrical face selection failed")
    if not model.InsertAxis2(True):
        raise RuntimeError(f"axis {label}: InsertAxis2 failed")
    model.ClearSelection2(True)
    name_last_feature(adapter, label)
    _telemetry.success(
        f"axis {label} from {feature_name} r={radius_mm:g} mm "
        f"({len(candidates)} candidate face(s))"
    )


def _planar_faces_on(
    faces: Any, normal: tuple[float, ...], point_mm: tuple[float, ...]
) -> list[Any]:
    """The planar faces whose outward normal is ``normal`` and whose plane
    passes through ``point_mm`` (part frame).  A non-planar face reads a zero
    ``Normal``, so it never matches."""
    matches = []
    for face in faces:
        face = _early_bound(face, "IFace2")
        face_normal = [float(v) for v in face.Normal]
        if sum(a * b for a, b in zip(face_normal, normal)) < 1.0 - _FACE_SQUARE_TOL:
            continue
        surface = _early_bound(face.GetSurface(), "ISurface")
        root = [float(v) * 1000.0 for v in surface.PlaneParams[3:6]]
        offset = sum((r - p) * n for r, p, n in zip(root, point_mm, normal))
        if abs(offset) > _FACE_PLANE_TOL_MM:
            continue
        matches.append(face)
    return matches


@_telemetry.traced("ref.face_plane", label_param="label")
def _create_face_plane(
    adapter: Any,
    normal: tuple[float, ...],
    point_mm: tuple[float, ...],
    area_mm2: float,
    label: str,
) -> None:
    """Name a reference plane coincident with the one planar face that has
    this outward normal through this point, after checking the face whole by
    its area.

    The assembly mates the plane by name.  A coordinate pick on the face is
    view-dependent: in the drive train it selected the shaft collar's OD,
    0.33 mm off the pick point, on one seat and the face on another (#916).
    """
    from solidworks_mcp.adapters import sw_type_info

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    part = sw_type_info.early_bound_doc(adapter.currentModel)
    faces = [
        face
        for body in part.GetBodies2(0, False) or []  # swSolidBody
        for face in _early_bound(body, "IBody2").GetFaces() or []
    ]
    matches = _planar_faces_on(faces, normal, point_mm)
    if len(matches) != 1:
        raise RuntimeError(
            f"plane {label}: {len(matches)} planar faces face {normal} through "
            f"{point_mm} mm among {len(faces)}, expected exactly one"
        )
    face = matches[0]
    area = float(face.GetArea()) * 1e6
    if abs(area - area_mm2) > _FACE_AREA_TOL_MM2:
        raise RuntimeError(
            f"plane {label}: the face reads {area:.3f} mm^2, not the whole "
            f"{area_mm2:.3f} mm^2"
        )
    model.ClearSelection2(True)
    if not _early_bound(face, "IEntity").Select2(False, 0):
        raise RuntimeError(f"plane {label}: face selection failed")
    feature_manager = _early_bound(model.FeatureManager, "IFeatureManager")
    # swRefPlaneReferenceConstraint_Coincident = 4
    if feature_manager.InsertRefPlane(4, 0.0, 0, 0.0, 0, 0.0) is None:
        raise RuntimeError(f"plane {label}: InsertRefPlane failed")
    model.ClearSelection2(True)
    name_last_feature(adapter, label)
    _telemetry.success(
        f"plane {label} on the {area:.3f} mm^2 face through {point_mm} "
        f"facing {normal} ({len(faces)} faces walked)"
    )


@_telemetry.traced("appearance.hide_reference_geometry")
def _blank_reference_geometry(
    adapter: Any, references: tuple[tuple[str, str], ...]
) -> None:
    """Keep mating references selectable but out of the saved part render."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = adapter.currentModel
    model.ClearSelection2(True)
    for index, (name, kind) in enumerate(references):
        selected = model.Extension.SelectByID2(
            name,
            kind,
            0,
            0,
            0,
            index > 0,
            0,
            null_callout(),
            0,
        )
        if not selected:
            raise RuntimeError(f"cannot select {name!r} to hide reference geometry")
    model.BlankRefGeom()
    model.ClearSelection2(True)
    _telemetry.success(f"blanked {len(references)} reference entities")


if __name__ == "__main__":
    sys.exit(run_build(build))

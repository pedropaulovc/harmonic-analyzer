r"""Reproduction script: transgear front nut (MHA-PD-29; R9-68; 1 used).

The brass pin-spanner nut on the MHA-PD-23 pin's #4-40 tail that sets the
disc cluster's end float (``pd_transgear_front_nut_spec``; owner ruling
2026-11-30, #3902, design F).  It is run up to the feeler gap off the
MHA-PD-30 washer and locked by a radial MHA-PD-VN-73 set screw, whose spot
on the tail is drilled at assembly (MHA-PD-00), not here.

Layout:
* ``NutProfile``: one Top-plane half-section ((u, v) = model (X, -Z))
  revolved about the axis: rear face on the Front Plane (z = 0), the O.D.,
  the front bevel as a cone (its axial leg and its angle to the axis), the
  front face at z = LENGTH.
* ``ThreadBore``: native Hole Wizard #4-40 UNC-2B tapped through from the
  rear face.
* ``SpannerDrills``: native Hole Wizard Ø1/16 blind holes on local ±X in the
  front face; ``SpannerHoles`` is the hidden reference sketch on the
  ``FrontFace`` plane whose construction circle prints the spanner circle.
* ``SetScrewThread``: native Hole Wizard #0-80 tap, radial on local +Y
  through the wall into the thread, at ``SetScrewStationPlane``;
  ``SetScrewTap`` is the hidden reference sketch that prints its station
  from the rear face.
* ``Axis1`` (Top Plane x Right Plane) is the nut's axis.  #290: the part
  saves in inch units (the row's ``drawing_unit``).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_front_nut.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import apply_drawing_precision
from _feature_tree import name_last_feature
from _holes import (
    blind_hole_volume_mm3,
    cross_hole_volume_mm3,
    wizard_hole_on_cylinder,
    wizard_holes,
)
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _part_pmi import author_part_pmi
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _saved_part_guard import require_saved_drawing_properties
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
from _visibility import blank_reference_geometry
from pd_transgear_front_nut_spec import (
    BEVEL_ANGLE_DEG,
    BEVEL_AXIAL,
    BEVEL_RADIAL,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    FACE_DIA,
    ISOMETRIC_VIEW_NOTE,
    LENGTH,
    OD,
    SET_SCREW_STATION,
    SET_SCREW_TAP_DRILL_DIA,
    SET_SCREW_TAP_SPEC,
    SPANNER_CIRCLE_DIA,
    SPANNER_HOLE_DEPTH,
    SPANNER_HOLE_DIA,
    SPANNER_HOLE_SPEC,
    SURFACE_FINISHES,
    TAP_DRILL_DIA,
    TAP_SPEC,
)

PART_NAME = "pd-transgear-front-nut"
MATERIAL = "Brass"  # C36000 free-machining brass (the registry row names it)
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)
# The hidden, dimension-carrying reference sketches (the printed spanner
# circle and the set screw's station; the Hole Wizard's placement sketches
# carry no printable dimension).
REFERENCE_SKETCHES = ("SpannerHoles", "SetScrewTap")

OD_R = OD / 2.0
FACE_R = FACE_DIA / 2.0
TAP_R = TAP_DRILL_DIA / 2.0
SPANNER_R = SPANNER_CIRCLE_DIA / 2.0
_BEVEL_FOOT_V = -(LENGTH - BEVEL_AXIAL)
_FRONT_V = -LENGTH
_STATION_V = -SET_SCREW_STATION

V_CYLINDER = math.pi * OD_R**2 * LENGTH
# The bevel: a right triangle of legs BEVEL_AXIAL x BEVEL_RADIAL revolved at
# its centroid, R - radial/3 (Pappus).
V_BEVEL = math.pi * BEVEL_AXIAL * BEVEL_RADIAL * (OD_R - BEVEL_RADIAL / 3.0)
V_BODY = V_CYLINDER - V_BEVEL
V_THREAD = math.pi * TAP_R**2 * LENGTH
V_SPANNER = 2.0 * blind_hole_volume_mm3(SPANNER_HOLE_DIA, SPANNER_HOLE_DEPTH)
# One wall of a radial drill across the tube: half the cross hole through the
# O.D. less half the one through the tapped bore.
V_SET_SCREW = (
    cross_hole_volume_mm3(SET_SCREW_TAP_DRILL_DIA, OD)
    - cross_hole_volume_mm3(SET_SCREW_TAP_DRILL_DIA, TAP_DRILL_DIA)
) / 2.0
V_TOTAL = V_BODY - V_THREAD - V_SPANNER - V_SET_SCREW


def _as_construction(adapter, entity_id: str) -> None:
    """Make a registered sketch segment construction-only and prove the flag."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _profile(adapter) -> list[tuple[str, str]]:
    """The turned half-section, revolved: rear face, O.D., bevel cone, front
    face, closed down the axis.  Returns its deferred drive jobs."""
    from solidworks_mcp.adapters.base import RevolveParameters

    profile = SketchDims()
    check("create_sketch nut profile", adapter.create_sketch("Top"))
    set_sketch_direct_db(adapter, True)
    axis = check("nut axis", adapter.add_centerline(0.0, 0.0, 0.0, _FRONT_V))
    points = [
        (0.0, 0.0),
        (OD_R, 0.0),
        (OD_R, _BEVEL_FOOT_V),
        (FACE_R, _FRONT_V),
        (0.0, _FRONT_V),
    ]
    lines = add_line_chain(adapter, points)
    set_sketch_direct_db(adapter, False)
    rear, outside, bevel, front, closure = lines
    for line, relation in (
        (rear, "horizontal"),
        (outside, "vertical"),
        (front, "horizontal"),
        (closure, "vertical"),
        (axis, "vertical"),
    ):
        check(
            f"nut profile {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    check(
        "rear face centre on the origin",
        adapter.add_sketch_constraint(f"{rear}.start", "origin", "coincident"),
    )
    add_diametric_linear_dimension(
        adapter, axis, outside, (OD_R + 4.0, _BEVEL_FOOT_V / 2.0), "NutOd"
    )
    profile.record("NutOd", '"NutOd"')
    # The overall, rear face's outer corner to the front face's outer corner
    # (where the drawing's extension lines rise).
    dimension_between(
        adapter,
        f"{outside}.start",
        f"{front}.start",
        "vertical_distance",
        LENGTH,
        "nut length",
    )
    profile.record("NutLength", '"NutLength"')
    dimension_between(
        adapter,
        f"{bevel}.start",
        f"{bevel}.end",
        "vertical_distance",
        BEVEL_AXIAL,
        "bevel axial leg",
    )
    profile.record("BevelAxial", '"BevelAxial"')
    check(
        "bevel angle to the axis",
        adapter.add_sketch_dimension(bevel, axis, "angular", BEVEL_ANGLE_DEG),
    )
    profile.record("BevelAngle", '"BevelAngle"')
    ensure_fully_defined(adapter, "nut profile")
    check("exit_sketch nut profile", adapter.exit_sketch())
    name_last_feature(adapter, "NutProfile")
    jobs = profile.apply(adapter, "NutProfile")
    check("revolve nut", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Nut")
    return jobs


def _spanner_circle_reference(adapter) -> list[tuple[str, str]]:
    """The hidden ``SpannerHoles`` sketch on the front face: one construction
    circle on the axis whose diameter is the printed spanner circle."""
    sketch = REFERENCE_SKETCHES[0]
    dims = SketchDims()
    check(f"create_sketch {sketch}", adapter.create_sketch("FrontFace"))
    circle = define_circle(
        adapter,
        0.0,
        0.0,
        SPANNER_R,
        "spanner circle",
        dims=dims,
        names=(None, None, "SpannerCircle"),
        drives=(None, None, '"SpannerCircle"'),
    )
    _as_construction(adapter, circle)
    ensure_fully_defined(adapter, f"{sketch} sketch")
    check(f"exit_sketch {sketch}", adapter.exit_sketch())
    name_last_feature(adapter, sketch)
    return dims.apply(adapter, sketch)


def _set_screw_station_reference(adapter) -> list[tuple[str, str]]:
    """The hidden ``SetScrewTap`` sketch on the Top plane: one construction
    line on the O.D. from the rear face (the Front Plane) to the radial tap's
    axis, whose driving dimension is the printed station."""
    sketch = REFERENCE_SKETCHES[1]
    start, end = (OD_R, 0.0), (OD_R, _STATION_V)
    check(f"create_sketch {sketch}", adapter.create_sketch("Top"))
    set_sketch_direct_db(adapter, True)
    line = check(f"{sketch} line", adapter.add_line(*start, *end))
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, line)
    check(f"{sketch} vertical", adapter.add_sketch_constraint(line, None, "vertical"))
    dimension_between(
        adapter,
        f"{line}.start",
        f"{line}.end",
        "vertical_distance",
        SET_SCREW_STATION,
        "set-screw station from the rear face",
    )
    anchor_point_to_origin(
        adapter, f"{line}.start", *start, "set-screw station datum at the rear face"
    )
    ensure_fully_defined(adapter, f"{sketch} sketch")
    check(f"exit_sketch {sketch}", adapter.exit_sketch())
    name_last_feature(adapter, sketch)
    full = name_dimensions(adapter, sketch, ["SetScrewStation", "SetScrewStationAnchor"])
    return list(zip(full, ('"SetScrewStation"', '"NutOd" / 2'), strict=True))


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations).  The mm suffix is load-bearing: this
    # is an INCH document and the equation manager reads bare numbers in
    # document units.
    for name, value in (
        ("NutOd", OD),
        ("NutLength", LENGTH),
        ("BevelAxial", BEVEL_AXIAL),
        ("SpannerCircle", SPANNER_CIRCLE_DIA),
        ("SetScrewStation", SET_SCREW_STATION),
    ):
        set_global(adapter, name, f"{value}mm")
    set_global(adapter, "BevelAngle", f"{BEVEL_ANGLE_DEG}deg")

    drive_jobs: list[tuple[str, str]] = []
    drive_jobs += _profile(adapter)
    volume = volume_check(adapter, "turned nut", V_BODY, 0.005 * V_BODY)
    bbox_extent_check(adapter, "nut length", "z", LENGTH)
    bbox_extent_check(adapter, "nut O.D.", "x", OD)

    axis = name_bore_axis(adapter, "Top Plane", 0.0, "Right Plane", 0.0, "nut axis")
    if axis != "Axis1":
        raise RuntimeError(f"nut axis came back {axis!r}, not Axis1")

    # #4-40 UNC-2B through, from the rear face, while both end faces are
    # still whole: the removed volume is the plain tap-drill cylinder.
    thread = wizard_holes(
        adapter,
        TAP_SPEC,
        [[0.0, 0.0, 0.0]],
        (0.0, 0.0, -1.0),
        f"nut thread ({TAP_SPEC.size} through)",
        name="ThreadBore",
        expect_dia_mm=TAP_DRILL_DIA,
        placement_dims=[((None, None), (None, None))],
    )
    drive_jobs += thread.placement_drive_jobs
    volume = volume_check(adapter, "tapped through", volume - V_THREAD, 0.02 * V_THREAD)

    # The front face's plane, driven by the length, carries the spanner
    # circle's reference sketch.
    check(
        "create_plane FrontFace (Front Plane + NutLength)",
        adapter.create_plane(
            CreatePlaneParameters(mode="offset", base_plane="Front Plane", offset=LENGTH)
        ),
    )
    name_last_feature(adapter, "FrontFace")
    blank_reference_geometry(adapter, (("FrontFace", "PLANE"),))
    drive_jobs.append(
        (name_dimensions(adapter, "FrontFace", ["FrontFaceOffset"])[0], '"NutLength"')
    )

    # 2X Ø1/16 spanner holes, blind from the front face on local ±X, each
    # centre driven from the one spanner-circle global.
    half = '"SpannerCircle" / 2'
    spanner = wizard_holes(
        adapter,
        SPANNER_HOLE_SPEC,
        [[SPANNER_R, 0.0, LENGTH], [-SPANNER_R, 0.0, LENGTH]],
        (0.0, 0.0, 1.0),
        f"spanner holes ({SPANNER_HOLE_SPEC.size} blind)",
        name="SpannerDrills",
        expect_dia_mm=SPANNER_HOLE_DIA,
        placement_dims=[
            (("SpannerX1", half), (None, None)),
            (("SpannerX2", half), (None, None)),
        ],
    )
    drive_jobs += spanner.placement_drive_jobs
    volume = volume_check(
        adapter, "spanner holes", volume - V_SPANNER, 0.03 * V_SPANNER + 0.05
    )
    drive_jobs += _spanner_circle_reference(adapter)

    # The #0-80 set-screw tap: radial on local +Y through the wall into the
    # thread, its station on an offset plane from the rear face.
    check(
        "create_plane SetScrewStationPlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=SET_SCREW_STATION
            )
        ),
    )
    name_last_feature(adapter, "SetScrewStationPlane")
    blank_reference_geometry(adapter, (("SetScrewStationPlane", "PLANE"),))
    drive_jobs.append(
        (
            name_dimensions(adapter, "SetScrewStationPlane", ["SetScrewStationOffset"])[0],
            '"SetScrewStation"',
        )
    )
    wizard_hole_on_cylinder(
        adapter,
        SET_SCREW_TAP_SPEC,
        [0.0, OD_R, SET_SCREW_STATION],
        f"set-screw tap ({SET_SCREW_TAP_SPEC.size} radial)",
        name="SetScrewThread",
        point_planes=("SetScrewStationPlane", "Right Plane"),
    )
    volume = volume_check(
        adapter, "set-screw tap", volume - V_SET_SCREW, 0.1 * V_SET_SCREW + 0.05
    )
    drive_jobs += _set_screw_station_reference(adapter)
    blank_reference_sketches(adapter, REFERENCE_SKETCHES)

    # Deferred drive equations, then re-check neutrality.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven nut (equations neutral)", V_TOTAL, 0.01 * V_TOTAL
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # Every printed size takes its title-block row: no model band.
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    # The rear face, resolved by outward normal and offset.
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter, PART_NAME, {"Isometric View Note": ISOMETRIC_VIEW_NOTE}
    )
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Reproduction script: magnifying-wheel drum (MHA-MG-10; 1 used).

The brass ring the lever wire wraps (book ch. 21, p.53 shows the wheel's brass
hub drum): bonded on the wheel's Ø.500 spigot up to the boss, its front face
never proud of the spigot's (``mg_magnifying_wheel_geom.DRUM_RECESS``). Its
wire-centre radius sets the wheel's magnification (``mg_wheel_drum_geom``).
Both bore mouths carry one native 45 deg chamfer, .005 MIN, so the boss end
clears the spigot's root radius and the drum seats flat.

Layout: a Right-plane half section (the axis along model Z, the faces at
+/-DRUM_LEN/2) revolved about the axis, so the drum's own mid-plane is the
Front plane and its sizes are sketch dimensions in the plane section A-A
cuts (drawing-guidelines.md rule 11: turned diameters on the side view; the
ch_fulcrum_shaft recipe); the assembly places it at the wheel's
``DRUM_SEATED_MID_Z``, hard against the boss.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_mg_wheel_drum.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import SketchDims, add_line_chain, ensure_fully_defined, set_sketch_direct_db
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import apply_drawing_precision
from _minimum_limits_tolerance import set_limits_at_minimum
from _part_pmi import author_part_pmi
from mg_wheel_drum_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    DRUM_BORE,
    DRUM_BORE_CHAMFER,
    DRUM_BORE_CHAMFER_LIMITS,
    DRUM_LEN,
    DRUM_OD,
    SURFACE_FINISHES,
    UNIT,
)

PART_NAME = "mg-wheel-drum"
MATERIAL = "Brass"  # C36000 free-machining brass bar

V_RING = math.pi * ((DRUM_OD / 2.0) ** 2 - (DRUM_BORE / 2.0) ** 2) * DRUM_LEN
# Each 45 deg bore-mouth chamfer: a triangle of leg c revolved at its centroid,
# c/3 outside the bore.
V_CHAMFERS = (
    2.0 * math.pi * DRUM_BORE_CHAMFER**2 * (DRUM_BORE / 2.0 + DRUM_BORE_CHAMFER / 3.0)
)


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import RevolveParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations). The mm suffix is load-bearing -- this
    # is an INCH document and the equation manager reads BARE numbers in
    # document units.
    set_global(adapter, "DrumOd", f"{DRUM_OD}mm")
    set_global(adapter, "DrumBore", f"{DRUM_BORE}mm")
    set_global(adapter, "DrumLen", f"{DRUM_LEN}mm")
    set_global(adapter, "BoreChamferSize", f"{DRUM_BORE_CHAMFER}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Half section in the Right plane (sketch u along model Z, v along +Y):
    # the axis centreline centred on the origin, the faced ends tied to its
    # ends, the O.D. and bore lines dimensioned as diameters off it.
    profile = SketchDims()
    half = DRUM_LEN / 2.0
    outer_r, bore_r = DRUM_OD / 2.0, DRUM_BORE / 2.0
    check("create_sketch drum profile", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    axis = check("drum axis centerline", adapter.add_centerline(-half, 0.0, half, 0.0))
    near_face, outer, far_face, bore = add_line_chain(
        adapter,
        [(-half, bore_r), (-half, outer_r), (half, outer_r), (half, bore_r)],
    )
    set_sketch_direct_db(adapter, False)
    for label, entity, relation in (
        ("axis", axis, "horizontal"),
        ("near face", near_face, "vertical"),
        ("O.D.", outer, "horizontal"),
        ("far face", far_face, "vertical"),
        ("bore", bore, "horizontal"),
    ):
        check(
            f"drum {label} {relation}",
            adapter.add_sketch_constraint(entity, None, relation),
        )
    check(
        "drum centred on the origin",
        adapter.add_sketch_constraint("origin", axis, "midpoint"),
    )
    for face, end, tag in ((near_face, "start", "near"), (far_face, "end", "far")):
        check(
            f"drum {tag} face at the axis end",
            adapter.add_sketch_constraint(
                f"{face}.{end}", f"{axis}.{end}", "vertical_points"
            ),
        )
    # Dimensions in creation order.
    check("drum length", adapter.add_sketch_dimension(outer, None, "linear", DRUM_LEN))
    profile.record("DrumLen", '"DrumLen"')
    add_diametric_linear_dimension(adapter, axis, outer, (0.0, outer_r + 2.0), "DrumOd")
    profile.record("DrumOd", '"DrumOd"')
    add_diametric_linear_dimension(adapter, axis, bore, (0.0, bore_r - 0.5), "DrumBore")
    profile.record("DrumBore", '"DrumBore"')
    ensure_fully_defined(adapter, "drum profile sketch")
    check("exit_sketch drum profile", adapter.exit_sketch())
    name_last_feature(adapter, "DrumProfile")
    drive_jobs += profile.apply(adapter, "DrumProfile")
    check("revolve drum", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Drum")
    ring = volume_check(adapter, "drum", V_RING, 0.005 * V_RING)
    # Both bore mouths in one native 45 deg chamfer (build_dt_cone_tip_bushing's
    # O.D. breaks: one pick on each mouth's edge).
    check(
        "chamfer both bore mouths",
        adapter.add_chamfer(
            DRUM_BORE_CHAMFER,
            [
                [DRUM_BORE / 2.0, 0.0, -DRUM_LEN / 2.0],
                [DRUM_BORE / 2.0, 0.0, DRUM_LEN / 2.0],
            ],
        ),
    )
    name_last_feature(adapter, "BoreChamfer")
    chamfer_dim = name_dimensions(adapter, "BoreChamfer", ["BoreChamferSize"])
    drive_jobs.append((chamfer_dim[0], '"BoreChamferSize"'))
    # The two mouths remove their analytic volume from the ring just built.
    chamfered = volume_check(
        adapter, "chamfered drum", ring - V_CHAMFERS, 0.1 * V_CHAMFERS
    )

    # Axis1: the drum axis, model Z (Top Plane x Right Plane); the assembly
    # mates it coaxial with the wheel.
    name_bore_axis(adapter, "Top Plane", 0.0, "Right Plane", 0.0, "drum axis")

    # Deferred drive equations, then re-check neutrality.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter,
        "driven drum (equations neutral)",
        chamfered,
        0.1 * V_CHAMFERS,
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # The O.D. and the length take the title block's .XX and .XXX rows
    # (DRAWING_PRECISION); the 1/2 drilled bore carries no band of its own:
    # its DRILL THRU callout takes the title block's DRILLED HOLES row
    # (mg_wheel_drum_geom.DRUM_BORE_BAND, an analysis band).
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    # The mouth chamfer, cut at its minimum, prints its two limits .005-.010:
    # the minimum clears the spigot's root, the maximum is the title block's
    # edge-break chamfer (mg_wheel_drum_geom; ruling Q10, auto-selected after
    # timeout 2026-12-01, owner may reverse; delegated ruling 2026-12-01, no precedent, owner review #2144).
    set_limits_at_minimum(
        adapter,
        "BoreChamfer",
        "BoreChamferSize",
        limits=DRUM_BORE_CHAMFER_LIMITS,
        places=DRAWING_PRECISION["BoreChamfer"]["BoreChamferSize"],
        display_unit=UNIT,
    )
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(adapter, PART_NAME)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

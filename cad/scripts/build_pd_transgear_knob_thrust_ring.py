r"""Reproduction script: transgear knob thrust ring (MHA-PD-15; ch. 23; 1 used).

The loose brass ring clears the Ø.249 rear journal between the pinion's rear
face and the MHA-PD-28 bush's hub face. Its source-owned length and
both actual running faces retain the existing opposing axial stack.

Layout: one Right-plane half section (O.D., bore, length) revolved about
the model Y axis (build_dt_cone_tip_bushing's pattern), so the front face (on
the pinion) is the Top Plane (y = 0) and the rear face (on the bush hub) is
y = LENGTH, and every profile dimension lies in section A-A's cutting plane.
``Axis1`` is the ring axis (Front Plane ∩ Right Plane); the paper-drive
assembly mates it to the knob shaft's axis and the Top Plane to the pinion's
rear face.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_knob_thrust_ring.py
"""

from __future__ import annotations

import math
import sys

import _telemetry
from _appearance import apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_tolerances import set_dimension_symmetric_tolerance
from _feature_tree import name_last_feature
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _minimum_limits_tolerance import set_limits_at_minimum
from _part_pmi import author_part_pmi
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from pd_transgear_knob_thrust_ring_spec import (
    BORE_MOUTH_CHAMFER,
    BORE_MOUTH_CHAMFER_LIMITS,
    DIMENSION_CALLOUTS,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    ID,
    LENGTH,
    LENGTH_TOL,
    OD,
    SURFACE_FINISHES,
    UNIT,
)

PART_NAME = "pd-transgear-knob-thrust-ring"
MATERIAL = "Brass"  # C36000 free-machining brass (the registry row names it)

V_RING = math.pi * ((OD / 2.0) ** 2 - (ID / 2.0) ** 2) * LENGTH
# Both bore mouths' 45° chamfers, each a ring of leg c on the bore radius.
V_MOUTHS = 2.0 * math.pi * BORE_MOUTH_CHAMFER**2 * (ID / 2.0 + BORE_MOUTH_CHAMFER / 3.0)


@_telemetry.traced("dim.pd_transgear_knob_thrust_ring_callouts")
def _author_dimension_callouts(adapter) -> None:
    """Persist the sheet's callout rows on the source dimensions.

    The drawing imports them and only reads them back: text set from the
    drawing writes through to the built part (fleet issue #1942).
    """
    for feature, callouts in DIMENSION_CALLOUTS.items():
        for name, text in callouts.items():
            display, _dimension = _named_dimension(adapter, feature, name)
            # swDimensionTextCalloutBelow; the native value stays visible.
            display.SetText(4, text)
            if str(display.GetText(4) or "").replace("\r\n", "\n") != text:
                raise RuntimeError(f"{name}@{feature}: callout did not persist")


def _profile(adapter) -> list[tuple[str, str]]:
    """Right-plane half section revolved about the Y axis: front face -> O.D.
    -> rear face -> bore.  Right sketch (u, v) maps to model (-Z, Y): the
    section's cutting plane, so the O.D., the bore and the length import into
    section A-A.  Returns the deferred drive equations."""
    from solidworks_mcp.adapters.base import RevolveParameters

    od_r = OD / 2.0
    bore_r = ID / 2.0
    profile = SketchDims()
    check("create_sketch ring profile", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    axis = check("ring axis centerline", adapter.add_centerline(0.0, 0.0, 0.0, LENGTH))
    front_face, outer, rear_face, bore = add_line_chain(
        adapter,
        [(bore_r, 0.0), (od_r, 0.0), (od_r, LENGTH), (bore_r, LENGTH)],
    )
    set_sketch_direct_db(adapter, False)
    check("axis vertical", adapter.add_sketch_constraint(axis, None, "vertical"))
    for label, entity, relation in (
        ("front face", front_face, "horizontal"),
        ("O.D.", outer, "vertical"),
        ("rear face", rear_face, "horizontal"),
        ("bore", bore, "vertical"),
    ):
        check(
            f"ring {label} {relation}",
            adapter.add_sketch_constraint(entity, None, relation),
        )
    check(
        "axis starts at the origin",
        adapter.add_sketch_constraint(f"{axis}.start", "origin", "coincident"),
    )
    check(
        "front face on the Top Plane",
        adapter.add_sketch_constraint(
            f"{front_face}.start", "origin", "horizontal_points"
        ),
    )
    # Dimensions in creation order.
    check("axis length", adapter.add_sketch_dimension(axis, None, "linear", LENGTH))
    profile.record("AxisLength", '"RingLength"')
    check("ring length", adapter.add_sketch_dimension(outer, None, "linear", LENGTH))
    profile.record("RingLength", '"RingLength"')
    add_diametric_linear_dimension(
        adapter, axis, outer, (od_r + 2.0, LENGTH / 2.0), "RingOd"
    )
    profile.record("RingOd", '"RingOd"')
    add_diametric_linear_dimension(
        adapter, axis, bore, (bore_r - 0.5, LENGTH / 2.0), "BoreDia"
    )
    profile.record("BoreDia", '"BoreDia"')
    ensure_fully_defined(adapter, "ring profile sketch")
    check("exit_sketch ring profile", adapter.exit_sketch())
    name_last_feature(adapter, "RingProfile")
    drive_jobs = profile.apply(adapter, "RingProfile")
    check("revolve ring", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Ring")
    return drive_jobs


def build(adapter) -> dict[str, str]:
    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations). The mm suffix is load-bearing -- this
    # is an INCH document and the equation manager reads BARE numbers in
    # document units.
    set_global(adapter, "RingOd", f"{OD}mm")
    set_global(adapter, "RingLength", f"{LENGTH}mm")
    set_global(adapter, "BoreDia", f"{ID}mm")
    set_global(adapter, "BoreMouthChamfer", f"{BORE_MOUTH_CHAMFER}mm")

    drive_jobs = _profile(adapter)
    volume_check(adapter, "ring", V_RING, 0.005 * V_RING)
    bbox_extent_check(adapter, "ring length", "y", LENGTH)
    bbox_extent_check(adapter, "ring O.D.", "x", OD)

    # Both bore mouths chamfered at the printed minimum (.006 MIN X 45°), each
    # picked on the bore's circular edge in its face; the feature's leg is the
    # dimension section A-A prints (build_dt_cone_tip_bushing's EndChamfer).
    check(
        "chamfer both bore mouths",
        adapter.add_chamfer(
            BORE_MOUTH_CHAMFER, [[ID / 2.0, 0.0, 0.0], [ID / 2.0, LENGTH, 0.0]]
        ),
    )
    name_last_feature(adapter, "BoreMouths")
    chamfer_dim = name_dimensions(adapter, "BoreMouths", ["BoreMouthChamfer"])
    drive_jobs.append((chamfer_dim[0], '"BoreMouthChamfer"'))
    volume_check(adapter, "ring with chamfered mouths", V_RING - V_MOUTHS, 0.1 * V_MOUTHS)

    # The mate axis: the first reference axis, so it is Axis1.
    axis = name_bore_axis(
        adapter, "Front Plane", 0.0, "Right Plane", 0.0, "ring axis"
    )
    if axis != "Axis1":
        raise RuntimeError(f"ring axis came back {axis!r}, not Axis1")

    # Deferred drive equations, then re-check neutrality.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven ring (equations neutral)", V_RING - V_MOUTHS, 0.005 * V_RING
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # The bore carries no band of its own: its DRILL THRU callout takes the
    # title block's DRILLED HOLES row (spec ID_BAND).
    # The forward stop of the knob's end float: its explicit band.
    set_dimension_symmetric_tolerance(
        adapter, "RingProfile", "RingLength", LENGTH_TOL, display_unit=UNIT
    )
    # Both bore mouths, cut at the minimum that clears MHA-PD-08's root,
    # print their two limits .006-.010, the title block's break the maximum
    # (ruling Q10, auto-selected after timeout 2026-12-01, owner may reverse; delegated ruling 2026-12-01, no precedent, owner review #2144).
    set_limits_at_minimum(
        adapter, "BoreMouths", "BoreMouthChamfer",
        limits=BORE_MOUTH_CHAMFER_LIMITS,
        places=DRAWING_PRECISION["BoreMouths"]["BoreMouthChamfer"],
        display_unit=UNIT,
    )
    _author_dimension_callouts(adapter)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    # Both thrust faces, resolved by outward normal and offset: a ring
    # extruded -Y would have no +Y face at y = LENGTH and refuse here.
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(adapter, PART_NAME)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

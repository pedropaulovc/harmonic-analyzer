r"""Reproduction script: transgear knob thrust ring (MHA-PD-15; ch. 23; 1 used).

The loose brass ring clears the Ø.249 rear journal between the pinion's rear
face and the MHA-PD-28 bush's hub face. Its source-owned length and
both actual running faces retain the existing opposing axial stack.

Layout: Top-plane annulus at the origin (O.D., bore) extruded +Y by the
length, so the front face (on the pinion) is the Top Plane (y = 0) and the rear
face (on the bush hub) is y = LENGTH.  ``Axis1`` is the ring axis (Front
Plane ∩ Right Plane); the paper-drive assembly mates it to the knob shaft's
axis and the Top Plane to the pinion's rear face.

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
from _feature_tree import name_last_feature
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import SketchDims, ensure_fully_defined
from _sketch_circle import define_circle
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _document_units import apply_package_model_units
from _drawing_tolerances import set_dimension_symmetric_tolerance
from _part_pmi import author_part_pmi
from _part_properties import part_drawing_unit
from pd_transgear_knob_thrust_ring_spec import (
    BORE_MOUTH_CHAMFER,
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


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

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

    drive_jobs: list[tuple[str, str]] = []

    # Annulus: O.D. + bore in ONE Top-plane sketch (both on-axis circles ->
    # only the two diameter dims emit), extruded once along the plane's +Y.
    ring = SketchDims()
    check("create_sketch ring", adapter.create_sketch("Top"))
    define_circle(
        adapter,
        0.0,
        0.0,
        OD / 2.0,
        "ring OD",
        dims=ring,
        names=("OdCx", "OdCz", "RingOd"),
        drives=(None, None, '"RingOd"'),
    )
    define_circle(
        adapter,
        0.0,
        0.0,
        ID / 2.0,
        "journal bore",
        dims=ring,
        names=("BoreCx", "BoreCz", "BoreDia"),
        drives=(None, None, '"BoreDia"'),
    )
    ensure_fully_defined(adapter, "ring sketch")
    check("exit_sketch ring", adapter.exit_sketch())
    name_last_feature(adapter, "RingProfile")
    drive_jobs += ring.apply(adapter, "RingProfile")
    check(
        "extrude ring",
        adapter.create_extrusion(ExtrusionParameters(depth=LENGTH)),
    )
    name_last_feature(adapter, "Ring")
    ring_depth = name_dimensions(adapter, "Ring", ["RingLength"])
    drive_jobs.append((ring_depth[0], '"RingLength"'))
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
        adapter, "Ring", "RingLength", LENGTH_TOL, display_unit=UNIT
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

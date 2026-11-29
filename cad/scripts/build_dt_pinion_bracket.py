r"""Build the pinion swing bracket (book ch. 25; 2 used).

Polished-steel strap carrying one end of the alignment-pinion drum (p. 68
close-ups): rounded-end flat bar with a Ø6.35 pivot bore
(``build_dt_pinion_pivot_shaft.py``), a Ø8 arbor bore
(``build_dt_pinion_arbor.py``), and a blind Ø4 follower-pin seat in the west
edge just above the pivot (PR8, page001_img01; ``build_dt_pinion_cam_pin.py``,
``build_dt_pinion_cam.py``).

Layout: pivot bore at origin, arbor bore at (0, C2C), thickness z = 0..THICKNESS.
The blind follower seat enters the -X straight flank at (y = -PIN_DROP,
z = THICKNESS/2) to depth PIN_SEAT (PIN_DROP is negative, placing the seat
above the pivot clear of both cap arcs). In the assembly, Ry(180) maps local
-x to machine west and puts the origin on the north face.

Dimensions: ``cad/config/dimensions.yaml`` "Chapter 25".

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_pinion_bracket.py
"""

from __future__ import annotations

import math
import sys
from typing import Any

from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import set_dimension_bilateral_tolerance
from _fit_deviations import deviations
from _part_pmi import author_part_pmi
from _saved_part_guard import require_saved_drawing_properties
from _visibility import blank_reference_geometry
from dt_pinion_bracket_geometry import (
    ARBOR_BORE,
    C2C,
    CROSS_HOLE_CZ,
    PIN_BORE,
    PIN_DROP,
    PIN_SEAT,
    PIVOT_BORE,
    R_END,
    THICKNESS,
    WIDTH,
)
from dt_pinion_bracket_spec import (
    CROSS_HOLE_BAND,
    CROSS_HOLE_DIA,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    PIN_SEAT_DIA_BAND,
    SURFACE_FINISHES,
    UNIT,
)

import _telemetry


def _flank_face(model: Any, point_mm: tuple[float, float, float]) -> Any:
    """Return the planar -X flank face whose bounds contain ``point_mm``."""
    body = (_early_bound(model, "IPartDoc").GetBodies2(0, False) or [None])[0]
    body = _early_bound(body, "IBody2")
    for face in body.GetFaces() or []:
        face = _early_bound(face, "IFace2")
        normal = tuple(face.Normal)
        if normal[0] > -0.99:
            continue
        box = [v * 1000.0 for v in face.GetBox()]
        if abs(box[0] - point_mm[0]) > 1e-3:
            continue
        if box[1] <= point_mm[1] <= box[4] and box[2] <= point_mm[2] <= box[5]:
            return face
    raise RuntimeError(f"no planar -X flank face contains {point_mm}")


def _open_flank_sketch(
    adapter: Any, point_mm: tuple[float, float, float]
) -> tuple[float, float, bool]:
    """Open a sketch on the -X flank face and map ``point_mm`` into it.

    Returns ``(u, v, normal_out)`` where ``normal_out`` is True when the sketch
    normal points along -X (``IFeatureManager.FeatureCut4`` cuts opposite the
    sketch normal by default). Sketching on the real flank face anchors the
    blind depth dimension to the entry edge in Section B-B; axes are read via
    ``ModelToSketchTransform``.
    """
    import pythoncom
    from win32com.client import VARIANT

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    face = _flank_face(model, point_mm)
    model.ClearSelection2(True)
    if not _early_bound(face, "IEntity").Select2(False, 0):
        raise RuntimeError("pin seat: flank face Select2 failed")
    adapter.currentSketchManager = model.SketchManager
    adapter._reset_sketch_entity_registry()
    model.SketchManager.InsertSketch(True)
    active = adapter.currentModel.GetActiveSketch2()
    if active is None:
        raise RuntimeError("pin seat: no active sketch on the flank face")
    # Mirror the adapter's create_sketch bookkeeping so exit_sketch and the
    # cut resolve this sketch as the profile.
    adapter.currentSketch = active
    adapter._sketch_count += 1
    adapter._last_sketch_name = str(active.Name)
    sketch = _early_bound(active, "ISketch")
    math_util = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    xform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")

    def to_sketch(model_mm: tuple[float, float, float]) -> tuple[float, ...]:
        point = math_util.CreatePoint(
            VARIANT(
                pythoncom.VT_ARRAY | pythoncom.VT_R8, [c / 1000.0 for c in model_mm]
            )
        )
        mapped = _early_bound(
            _early_bound(point, "IMathPoint").MultiplyTransform(xform), "IMathPoint"
        )
        return tuple(c * 1000.0 for c in mapped.ArrayData)

    u, v, w = to_sketch(point_mm)
    if abs(w) > 1e-4:
        raise RuntimeError(f"pin seat centre is {w:g} mm off the flank sketch")
    w_out = to_sketch((point_mm[0] - 1.0, point_mm[1], point_mm[2]))[2]
    if abs(abs(w_out) - 1.0) > 1e-4:
        raise RuntimeError(f"flank sketch normal is not along X (w {w_out:g})")
    return u, v, w_out > 0.0


PART_NAME = "dt-pinion-bracket"
MATERIAL = "Plain Carbon Steel"  # p.68: bright steel strap
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Manufacturing Notes",
)


def _pin_bore_removed() -> float:
    """Material removed by the blind edge bore: for each (dy, dz) point of
    the bore disc the removed length runs from the cap arc surface
    x = -sqrt(R_END^2 - y^2) east to the bore bottom x = -(R_END - PIN_SEAT).
    z drops out (the disc's z-chord scales it); Simpson over dy."""
    r = PIN_BORE / 2.0
    bottom = -(R_END - PIN_SEAT)  # -5
    n = 2000
    h = 2.0 * r / n

    def f(dy: float) -> float:
        y = -PIN_DROP + dy
        chord = 2.0 * math.sqrt(max(r * r - dy * dy, 0.0))
        surface = _edge_x(y)
        return chord * max(bottom - surface, 0.0)

    total = f(-r) + f(r)
    for i in range(1, n):
        total += (4.0 if i % 2 else 2.0) * f(-r + i * h)
    return total * h / 3.0




def _cross_hole_removed() -> float:
    """Material the set-pin cross hole takes out of the strap foot.

    The hole runs along X through the pivot-bore axis (y 0), centred on the
    thickness, so it cuts two walls: for each (dy, dz) point of its disc the
    removed length runs from the pivot bore x = sqrt(rb^2 - dy^2) out to the
    strap edge on each side (the straight flank above y 0, the end-cap arc
    below).  z drops out (the disc's z-chord scales it); Simpson over dy."""
    r = CROSS_HOLE_DIA / 2.0
    rb = PIVOT_BORE / 2.0
    n = 2000
    h = 2.0 * r / n

    def f(dy: float) -> float:
        chord = 2.0 * math.sqrt(max(r * r - dy * dy, 0.0))
        wall = -_edge_x(dy) - math.sqrt(max(rb * rb - dy * dy, 0.0))
        return chord * 2.0 * max(wall, 0.0)

    total = f(-r) + f(r)
    for i in range(1, n):
        total += (4.0 if i % 2 else 2.0) * f(-r + i * h)
    return total * h / 3.0


def _edge_x(y: float) -> float:
    """The strap's -X edge at *y*: the straight flank between the two bores,
    else the end-cap arc about the nearer bore centre."""
    if 0.0 <= y <= C2C:
        return -R_END
    off = min(abs(y), abs(y - C2C))
    return -math.sqrt(max(R_END**2 - off * off, 0.0))




def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (mm suffixes required in this inch document).
    set_global(adapter, "StrapWidth", f"{WIDTH}mm")
    set_global(adapter, "C2C", f"{C2C}mm")
    set_global(adapter, "StrapThickness", f"{THICKNESS}mm")
    set_global(adapter, "PivotBore", f"{PIVOT_BORE}mm")
    set_global(adapter, "ArborBore", f"{ARBOR_BORE}mm")
    set_global(adapter, "PinBore", f"{PIN_BORE}mm")
    set_global(adapter, "PinDrop", f"{PIN_DROP}mm")
    set_global(adapter, "PinSeatDepth", f"{PIN_SEAT}mm")
    set_global(adapter, "CrossHoleDia", f"{CROSS_HOLE_DIA}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Outer rounded-bar profile and both bores in one sketch (direct-to-DB so
    # bottom cap endpoints do not snap to origin).
    strap = SketchDims()
    check("create_sketch strap", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    bottom_cap = check(
        "add bottom cap arc",
        adapter.add_arc(0.0, 0.0, -R_END, 0.0, R_END, 0.0),
    )
    check("add right edge", adapter.add_line(R_END, 0.0, R_END, C2C))
    top_cap = check(
        "add top cap arc",
        adapter.add_arc(0.0, C2C, R_END, C2C, -R_END, C2C),
    )
    check("add left edge", adapter.add_line(-R_END, C2C, -R_END, 0.0))
    # Pivot bore on the origin (only its diameter recorded); arbor bore on the +Y
    # axis (x 0): one centre dim (the rise, driven by the positive C2C) + diameter.
    define_circle(
        adapter,
        0.0,
        0.0,
        PIVOT_BORE / 2.0,
        "pivot bore",
        dims=strap,
        names=("PivotBoreCx", "PivotBoreCz", "PivotBoreDia"),
        drives=(None, None, '"PivotBore"'),
    )
    arbor_bore = define_circle(
        adapter,
        0.0,
        C2C,
        ARBOR_BORE / 2.0,
        "arbor bore",
        dims=strap,
        names=("ArborBoreCx", "ArborBoreCz", "ArborBoreDia"),
        drives=(None, '"C2C"', '"ArborBore"'),
    )
    set_sketch_direct_db(adapter, False)
    # Cap arcs need 5 constraints (centre, radius, and horizontal alignment of
    # both endpoints); side edges inherit endpoints merged at creation.
    check(
        "anchor bottom cap centre",
        adapter.add_sketch_constraint(
            f"{bottom_cap}.center", "origin", "coincident"
        ),
    )
    check(
        "bottom cap radius",
        adapter.add_sketch_dimension(bottom_cap, None, "radial", R_END),
    )
    strap.record("BottomCapRadius", '"StrapWidth" / 2')
    # Constrain top cap concentric with arbor_bore: SolidWorks rejects equation
    # bindings on a point-to-origin distance dim for the arc centre (probed
    # 2026-07-02), whereas the bore circle accepts "C2C".
    check(
        "top cap centre concentric with arbor bore",
        adapter.add_sketch_constraint(
            f"{top_cap}.center", f"{arbor_bore}.center", "coincident"
        ),
    )
    check(
        "top cap radius",
        adapter.add_sketch_dimension(top_cap, None, "radial", R_END),
    )
    strap.record("TopCapRadius", '"StrapWidth" / 2')
    for cap, end in (
        (bottom_cap, "start"),
        (bottom_cap, "end"),
        (top_cap, "start"),
        (top_cap, "end"),
    ):
        check(
            f"cap {end} level",
            adapter.add_sketch_constraint(
                f"{cap}.{end}", f"{cap}.center", "horizontal_points"
            ),
        )
    ensure_fully_defined(adapter, "strap sketch")
    check("exit_sketch strap", adapter.exit_sketch())
    name_last_feature(adapter, "StrapProfile")
    drive_jobs += strap.apply(adapter, "StrapProfile")
    check(
        "extrude strap",
        adapter.create_extrusion(ExtrusionParameters(depth=THICKNESS)),
    )
    name_last_feature(adapter, "Strap")
    depth_dim = name_dimensions(adapter, "Strap", ["Depth"])
    drive_jobs += [(depth_dim[0], '"StrapThickness"')]
    area = (
        WIDTH * C2C
        + math.pi * R_END**2
        - math.pi * (PIVOT_BORE / 2.0) ** 2
        - math.pi * (ARBOR_BORE / 2.0) ** 2
    )
    expected = area * THICKNESS
    volume_check(adapter, "strap", expected, 0.005 * expected)


    # Blind cam-pin seat (PR8): Ø4 into the -X flank face at (y = -PIN_DROP,
    # z = THICKNESS/2) to depth PIN_SEAT. Sketch sits on the face so the depth
    # anchors on the entry edge; both removed volume and +X COM shift are
    # verified because the strap is x-symmetric before this cut.
    v_bore = _pin_bore_removed()
    res = adapter.get_mass_properties()
    vol_before = res.data.volume
    com_before = res.data.center_of_mass
    com_before_x = com_before[0] * 1000.0 if com_before is not None else None
    seat = SketchDims()
    u, v, normal_out = _open_flank_sketch(
        adapter, (-R_END, -PIN_DROP, THICKNESS / 2.0)
    )
    # The face's sketch axes may carry model z or model y; name and drive each
    # unsigned centre offset by the model axis it measures.
    if abs(abs(u) - THICKNESS / 2.0) < 1e-4 and abs(abs(v) - abs(PIN_DROP)) < 1e-4:
        names = ("PinSeatCz", "PinSeatCy", "PinSeatDia")
        drives = ('"StrapThickness" / 2', 'abs("PinDrop")', '"PinBore"')
    elif abs(abs(v) - THICKNESS / 2.0) < 1e-4 and abs(abs(u) - abs(PIN_DROP)) < 1e-4:
        names = ("PinSeatCy", "PinSeatCz", "PinSeatDia")
        drives = ('abs("PinDrop")', '"StrapThickness" / 2', '"PinBore"')
    else:
        raise RuntimeError(
            f"pin seat centre mapped to unexpected sketch ({u:g}, {v:g})"
        )
    _telemetry.debug(f"pin seat flank sketch centre ({u:+g}, {v:+g})")
    define_circle(
        adapter,
        u,
        v,
        PIN_BORE / 2.0,
        "pin seat",
        dims=seat,
        names=names,
        # PinSeatCy is unsigned; PinDrop is negative (above pivot), so drive abs().
        drives=drives,
    )
    ensure_fully_defined(adapter, "pin seat sketch")
    check("exit_sketch pin seat", adapter.exit_sketch())
    name_last_feature(adapter, "PinSeatProfile")
    drive_jobs += seat.apply(adapter, "PinSeatProfile")
    cut = adapter.create_cut_extrude(
        ExtrusionParameters(depth=PIN_SEAT, reverse_direction=not normal_out)
    )
    if not cut.is_success:
        raise RuntimeError(f"pin seat cut failed: {cut.error}")
    res = adapter.get_mass_properties()
    removed = vol_before - res.data.volume
    if abs(removed - v_bore) > 0.02 * v_bore + 0.5:
        raise RuntimeError(
            f"pin seat cut removed {removed:.1f} mm^3, expected {v_bore:.1f} "
            "-- circle misplaced/resized or wrong side"
        )
    com = res.data.center_of_mass
    com_x = com[0] * 1000.0 if com is not None else None
    if com_x is None or com_before_x is None or com_x <= com_before_x + 0.005:
        raise RuntimeError(
            f"pin seat landed on the wrong edge (COM x {com_before_x} -> {com_x}) -- "
            "the -x seat must move the COM farther +x"
        )
    _telemetry.success(
        f"pin seat (flank face, sketch {u:+g}, {v:+g}) removed "
        f"{removed:.1f} mm^3 (analytic {v_bore:.1f}), COM x {com_x:+.3f}"
    )
    name_last_feature(adapter, "PinSeat")
    seat_depth_dim = name_dimensions(adapter, "PinSeat", ["PinSeatDepth"])
    drive_jobs += [(seat_depth_dim[0], '"PinSeatDepth"')]
    expected -= v_bore
    volume_check(adapter, "strap with pin seat", expected, 0.005 * expected)

    # Option E-a set-pin cross hole (dt_vn_pinion_strap_pin_spec) along X
    # through the pivot-bore axis at mid-thickness, sketched on Right (u = -z)
    # and cut mid-plane. Gated at 5% of the hole's two-wall analytic volume.
    v_cross = _cross_hole_removed()
    res = adapter.get_mass_properties()
    vol_before = res.data.volume
    cross = SketchDims()
    check("create_sketch cross hole", adapter.create_sketch("Right"))
    define_circle(
        adapter,
        -CROSS_HOLE_CZ,
        0.0,
        CROSS_HOLE_DIA / 2.0,
        "cross hole",
        dims=cross,
        names=("CrossHoleCz", "CrossHoleCy", "CrossHoleDia"),
        drives=('"StrapThickness" / 2', None, '"CrossHoleDia"'),
    )
    ensure_fully_defined(adapter, "cross hole sketch")
    check("exit_sketch cross hole", adapter.exit_sketch())
    name_last_feature(adapter, "CrossHoleProfile")
    drive_jobs += cross.apply(adapter, "CrossHoleProfile")
    cut = adapter.create_cut_extrude(
        ExtrusionParameters(depth=2.0 * WIDTH, both_directions=True)
    )
    if not cut.is_success:
        raise RuntimeError(f"cross hole cut failed: {cut.error}")
    name_last_feature(adapter, "CrossHole")
    res = adapter.get_mass_properties()
    removed = vol_before - res.data.volume
    if abs(removed - v_cross) > 0.05 * v_cross:
        raise RuntimeError(
            f"cross hole removed {removed:.2f} mm^3, expected {v_cross:.2f} "
            "-- circle misplaced/resized or the cut missed a wall"
        )
    _telemetry.success(
        f"cross hole removed {removed:.2f} mm^3 (analytic {v_cross:.2f})"
    )
    expected -= v_cross

    # Named bore axes for drive-train mates: pivot bore (Axis1) on the torque
    # shaft, arbor bore (Axis2) journaling the pinion.
    pivot_axis = name_bore_axis(
        adapter, "Right Plane", 0.0, "Top Plane", 0.0, "pivot bore"
    )
    arbor_axis = name_bore_axis(
        adapter, "Right Plane", 0.0, "Top Plane", C2C, "arbor bore"
    )
    # Pin seat axis (along X): Front @ mid-thickness x Top @ -PIN_DROP. The
    # follower pin mates coaxial to this in the assembly, riding the swing.
    pin_seat_axis = name_bore_axis(
        adapter, "Front Plane", THICKNESS / 2.0, "Top Plane", -PIN_DROP, "pin seat"
    )

    # Deferred drive equations, then re-check neutrality (each evaluates to the
    # as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven strap (equations neutral)", expected, 0.005 * expected
    )

    # Explicit bands (mm, printed in inches via UNIT): follower seat and cross
    # hole only; pivot/arbor bores print reamer/drill size bare (fit audit F16
    # and question 12). Remaining features use title-block decimal grades.
    set_dimension_bilateral_tolerance(
        adapter,
        "PinSeatProfile",
        "PinSeatDia",
        *deviations(PIN_SEAT_DIA_BAND),
        display_unit=UNIT,
    )
    set_dimension_bilateral_tolerance(
        adapter,
        "CrossHoleProfile",
        "CrossHoleDia",
        *deviations(CROSS_HOLE_BAND),
        display_unit=UNIT,
    )
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    # Part owns decimal places (drawing-simplicity-policy.md).
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)
    apply_drawing_properties(adapter, PART_NAME, {"Manufacturing Notes": DRAWING_NOTES})
    blank_reference_geometry(
        adapter,
        (
            # name_bore_axis's offset planes: the arbor's Top + C2C, then the
            # pin seat's Front + mid-thickness and Top + seat height.
            ("Plane1", "PLANE"),
            ("Plane2", "PLANE"),
            ("Plane3", "PLANE"),
            (pivot_axis, "AXIS"),
            (arbor_axis, "AXIS"),
            (pin_seat_axis, "AXIS"),
        ),
    )
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))
